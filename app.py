"""
АЛЁНА – Автоматический Ловец Ёрничества, Небрежности и Аутентичности.

Flask web application for autonomous student report checking.

Accounts come in two roles. A teacher is isolated by default: own checks, own
fingerprint base, borrowing searched only inside that base. An administrator
manages accounts and system settings and may be allowed to see everything.

Группы преподавателей открывают доступ к разделам и отпечаткам.
История и HTML-отчёты сохраняют отдельные права доступа.

Run locally:
    python app.py

Run with Docker:
    docker compose up --build

Run on server (production):
    gunicorn --workers=1 --threads=8 --timeout=300 -b 0.0.0.0:5000 app:app

Один рабочий процесс – не экономия, а требование: частичные загрузки и состояние
идущих проверок лежат в памяти процесса. Со вторым воркером куски одной партии
попадают в разные процессы и загрузка обрывается «Загрузка не найдена».
Параллелизм даёт --threads. То же значение стоит в Dockerfile.
"""

import csv
import errno
import hashlib
import io
import json
import os
import re
import secrets
import time
import uuid
import zipfile
import tempfile
import shutil
import threading
from contextlib import contextmanager, nullcontext
from http.client import HTTPException as HTTPClientError
from functools import wraps
from pathlib import Path
from datetime import datetime, timedelta

from flask import (Flask, Blueprint, Request, request, jsonify, render_template,
                   send_file, abort, send_from_directory, session,
                   redirect, url_for, g, flash)
from werkzeug.exceptions import HTTPException
from werkzeug.middleware.proxy_fix import ProxyFix

try:
    from weasyprint import HTML as WeasyHTML
    WEASYPRINT_OK = True
except Exception:
    WEASYPRINT_OK = False

from checker import (accounts, branding, convert, db, gost_7097, grading, job_store,
                     releases, sections, sqlmigrate, summary as summary_mod, teams)
from checker.extractor        import extract_report
from checker.gost             import check_gost, GOST_CHECKS, ALL_CODES, FLAW_TEXT, STANDARD
from checker.job_store        import JOB_ID_RE
from checker.text_plagiarism  import check_text_plagiarism, has_comparable_text, normalize_text
from checker.image_plagiarism import check_image_plagiarism
from checker.reporter         import (REPORT_CSP, generate_html_report,
                                      archived_report_controls, pdf_resource_fetcher)


APP_TITLE = branding.APP_TITLE
APP_FULL_NAME = branding.APP_FULL_NAME


def _trusted_proxy_count() -> int:
    raw = os.environ.get('AU_TRUSTED_PROXY_COUNT', '').strip() or '0'
    try:
        count = int(raw)
    except ValueError as exc:
        raise RuntimeError(
            'AU_TRUSTED_PROXY_COUNT must be a non-negative integer'
        ) from exc
    if count < 0:
        raise RuntimeError(
            'AU_TRUSTED_PROXY_COUNT must be a non-negative integer'
        )
    return count


class _AppRequest(Request):
    def _admin_import(self):
        user = getattr(g, 'user', None)
        return (self.endpoint == 'migration_import' and user
                and user.get('role') == 'admin' and not user.get('must_change'))

    @property
    def max_content_length(self):
        # A backup can outgrow the size of a single job upload.
        if self._admin_import():
            return None
        return super().max_content_length

    def _get_file_stream(self, total_content_length, content_type,
                         filename=None, content_length=None):
        if self._admin_import():
            return tempfile.TemporaryFile(mode='w+b', dir=TMP_ROOT)
        return super()._get_file_stream(total_content_length, content_type,
                                        filename, content_length)


TRUSTED_PROXY_COUNT = _trusted_proxy_count()
app = Flask(__name__)
app.request_class = _AppRequest
app.wsgi_app = ProxyFix(
    app.wsgi_app,
    x_for=TRUSTED_PROXY_COUNT,
    x_proto=0,
    x_host=0,
    x_port=0,
    x_prefix=0,
)

# Предел одного запроса. Партия отчётов приходит кусками, поэтому её общий
# объём этим не ограничен – см. UPLOAD_MAX_TOTAL.
app.config['MAX_CONTENT_LENGTH'] = 600 * 1024 * 1024

# Без SECRET_KEY из окружения ключ рождается случайным на каждый запуск: сессии
# переживут только этот процесс, зато подделать их нельзя. Прежнее значение по
# умолчанию было одинаковым у всех установок – с ним чужая cookie принималась
# как своя.
_secret = os.environ.get('SECRET_KEY', '').strip()
if not _secret or _secret in ('dev-secret-change-in-production',
                              'change-this-to-a-random-string'):
    _secret = secrets.token_hex(32)
    print('  ВНИМАНИЕ: SECRET_KEY не задан – сессии сбросятся при перезапуске. '
          'Задайте его в .env для рабочей установки.')
app.config['SECRET_KEY'] = _secret

app.config.update(
    SESSION_COOKIE_HTTPONLY=True,       # cookie недоступна скриптам страницы
    SESSION_COOKIE_SAMESITE='Lax',      # не уходит по запросам с чужих сайтов
    # За TLS поставьте AU_HTTPS=1 в окружении процесса.
    SESSION_COOKIE_SECURE=os.environ.get('AU_HTTPS', '').strip() in ('1', 'true', 'yes'),
    PERMANENT_SESSION_LIFETIME=timedelta(hours=12),
    MAX_FORM_MEMORY_SIZE=2 * 1024 * 1024,
)

REPORTS_DIR = job_store.REPORTS_DIR
REPORTS_DIR.mkdir(exist_ok=True)

# Форматы работ. DOCX, ODT и DOC перед разбором приводятся к PDF, поэтому
# дальше первого шага проверки разница между ними не доходит.
DOC_EXTS = ('.pdf',) + convert.SOURCE_EXTS
UPLOAD_EXTS = DOC_EXTS + ('.zip',)
UPLOAD_EXTS_TEXT = 'PDF, DOCX, ODT, DOC и ZIP'


def _mb_text(mb: int) -> str:
    """«800 МБ» или «5 ГБ» – как удобнее читать преподавателю."""
    if mb < 1024:
        return f'{mb} МБ'
    return f"{f'{mb / 1024:.1f}'.rstrip('0').rstrip('.')} ГБ"


def _mb_env(name: str, default: int) -> int:
    try:
        return max(1, int(os.environ.get(name, '').strip() or default))
    except ValueError:
        return default


# Курс целиком – это гигабайты. Один запрос столько не тянет: nginx, таймауты и
# память рвутся раньше, поэтому браузер шлёт партию кусками, а здесь ограничен
# её суммарный объём.
UPLOAD_MAX_MB = _mb_env('AU_MAX_UPLOAD_MB', 5120)   # 5 ГБ
UPLOAD_MAX_TOTAL = UPLOAD_MAX_MB * 1024 * 1024
UPLOAD_CHUNK = 16 * 1024 * 1024      # рекомендуемый браузеру размер куска
UPLOAD_TTL = 6 * 3600                # брошенная загрузка живёт не дольше

# Где держать принятые файлы и распакованные PDF. По умолчанию системный temp,
# но на многих серверах это tmpfs в оперативной памяти – партия на гигабайты
# положит машину. AU_TMP_DIR переводит её на обычный диск.
TMP_ROOT = os.environ.get('AU_TMP_DIR', '').strip() or None
if TMP_ROOT:
    Path(TMP_ROOT).mkdir(parents=True, exist_ok=True)

ZIP_MAX_TOTAL = UPLOAD_MAX_TOTAL * 2  # предел распаковки: архив-бомба не съест диск
ZIP_MAX_FILES = 5000

# Приставки временных каталогов. Собственные, а не общие up_/rc_: уборка чужого
# мусора из системного /tmp – не наше дело, а прежние приставки могли совпасть
# с чужими.
TMP_PREFIX_UPLOAD = 'alena_up_'
TMP_PREFIX_JOB    = 'alena_rc_'

jobs: dict = {}
jobs_lock = threading.Lock()

# Идущая проверка отмечается в хранилище каждые JOB_BEAT_EVERY секунд. Молчание
# дольше JOB_STALE_AFTER значит, что процесс с её потоком не жив.
JOB_BEAT_EVERY = 15
JOB_STALE_AFTER = 90

# Частичные загрузки: id → каталог, владелец, объём. Ключ выдаётся сервером и
# проверяется по владельцу – чужую партию не дополнить.
uploads: dict = {}
uploads_lock = threading.Lock()


# ────────────────────  Ссылки на статику  ────────────────────

def _stamp(path: Path) -> str:
    """Короткая метка редакции файла – время правки и размер."""
    try:
        st = path.stat()
    except OSError:
        return '0'
    return f'{int(st.st_mtime):x}{st.st_size:x}'


def _asset(filename: str) -> str:
    """Ссылка на файл из static/ с меткой его редакции.

    Метка меняется вместе с файлом, поэтому каждый выпуск программы получает
    свой адрес стилей и скрипта. Это и позволяет отдавать их с годовым кэшем
    (см. _security_headers): браузер не переспрашивает про них на каждом
    переходе и при этом никогда не покажет вчерашнее оформление.
    """
    return url_for('static', filename=filename,
                   v=_stamp(Path(app.static_folder) / filename))


def _logo_url() -> str:
    """То же самое для логотипа – он лежит рядом с app.py, не в static/."""
    return url_for('logo', v=_stamp(Path(app.root_path) / 'au_logo.png'))


@app.context_processor
def inject_globals():
    """Every template gets the current account and the branding."""
    return {
        'user':          getattr(g, 'user', None),
        'app_title':     APP_TITLE,
        'app_full_name': APP_FULL_NAME,
        'current_release': releases.CHANGELOG[0],
        'brand':         branding,
        'csrf_token':    _csrf_token,
        'ROLES':         accounts.ROLES,
        'STATES':        accounts.STATES,
        'can':           accounts.can,
        'asset':         _asset,
        'logo_url':      _logo_url,
        'checks_count':  _checks_count,
    }


def _mark_if_stale(job_id: str, data: dict, _locked: bool = False) -> dict:
    """Пометить ошибкой проверку, которую никто не ведёт.

    Признак – не факт перезапуска, а молчание: поток проверки отмечается в
    хранилище каждые JOB_BEAT_EVERY секунд, и если отметки нет дольше
    JOB_STALE_AFTER, процесс с этим потоком умер (кончилась память, сервер
    перезапустили, случился сбой). Раньше все идущие проверки списывались при
    старте процесса – и второй рабочий процесс gunicorn, поднявшись, гасил
    живую проверку соседа сообщением о перезагрузке, которой не было.
    """
    if data.get('status') != 'processing':
        return data
    try:
        quiet = time.time() - float(data.get('beat') or 0)
    except (TypeError, ValueError):
        quiet = JOB_STALE_AFTER + 1
    if quiet < JOB_STALE_AFTER:
        return data

    original = data
    data = dict(
        original,
        status='error',
        step=('Проверка оборвалась: процесс проверки остановлен. Чаще всего '
              'серверу не хватило памяти на большой партии – попробуйте '
              'разделить её на части. Последний шаг: '
              f'«{data.get("step") or "неизвестен"}».'),
        error='job thread gone: no heartbeat',
    )
    try:
        if _locked:
            job_store.save(job_id, data)
        else:
            # Bulk clear uses the same lock around delete. A delayed stale-job
            # save must not recreate a record after that delete completes.
            with jobs_lock:
                latest = job_store.get(job_id)
                if latest is None:
                    return data
                if latest != original:
                    return latest
                job_store.save(job_id, data)
    except Exception:
        pass
    return data


def _recover_stale_jobs():
    """Проверки, чей поток не пережил остановку процесса, при старте помечаются
    ошибкой – иначе они висят «выполняется» вечно и их нельзя даже удалить.

    Молчащие меньше JOB_STALE_AFTER не трогаем: их мог вести соседний процесс.
    """
    try:
        for jid, data in job_store.load_all().items():
            _mark_if_stale(jid, data)
    except Exception:
        pass  # storage not reachable yet; stale rows stay until the next boot


def _purge_expired():
    """Drop checks older than the retention period set by the administrator."""
    try:
        days = int(accounts.get_settings().get('retention_days', 0))
        with jobs_lock:
            ids = job_store.expired(days)
            if ids:
                _remove_jobs_locked(ids)
    except Exception:
        app.logger.exception('Не удалось удалить просроченные проверки')


def _migrate_legacy_ownership():
    """Data written before per-teacher isolation has no owner. Hand it to the
    first administrator, rewriting fingerprint keys into the owner-scoped form,
    so an existing installation keeps its base and history after the upgrade."""
    from checker.memory_store import load_store, save_store, delete_entry

    admin = next((u for u in accounts.load_users().values()
                  if u.get('role') == 'admin'), None)
    if admin is None:
        return
    login = admin['login']

    store = load_store()
    legacy = {k: v for k, v in store.items() if not v.get('owner')}
    if legacy:
        migrated = {}
        for entry in legacy.values():
            entry['owner'] = login
            entry['key_base'] = f"{login}|{entry.get('key_base', '')}"
            migrated[f"{entry['key_base']}|v{entry.get('version', 1)}"] = entry
        save_store(migrated)
        for key in legacy:
            delete_entry(key)

    for jid, data in job_store.load_all().items():
        if not data.get('owner'):
            data['owner'] = login
            data['owner_fio'] = admin.get('fio', login)
            job_store.save(jid, data)


GOST_SCHEMA = 5   # version 5 stores an empty selection explicitly
WEIGHT_CODES = ALL_CODES + gost_7097.WEIGHT_CODES


def _default_gost(conf):
    codes = conf.get('default_gost', ALL_CODES)
    if not codes and conf.get('gost_schema') != GOST_SCHEMA:
        return ALL_CODES  # older settings used [] as shorthand for all checks
    return codes


def _criteria_context(conf):
    """Keep the administrator's defaults and the launch form in sync."""
    weights = grading.clean_weights(conf.get('gost_weights'), WEIGHT_CODES)
    return dict(
        gost_checks=GOST_CHECKS,
        enabled_codes=_default_gost(conf),
        ord_checks=gost_7097.GOST_CHECKS,
        ord_label=gost_7097.STANDARD_LABEL,
        ord_status=gost_7097.STATUS,
        ord_enabled_codes=conf.get('default_ord', gost_7097.ALL_CODES),
        ord_advisory_codes=gost_7097.ADVISORY_CODES,
        ord_document_types=gost_7097.CHECK_DOCUMENT_TYPES,
        document_types=gost_7097.DOCUMENT_TYPES,
        weights={c: weights.get(c, grading.DEFAULT_WEIGHT) for c in WEIGHT_CODES},
        scale=grading.clean_scale(conf.get('grade_scale')),
    )


def _migrate_settings():
    conf = accounts.get_settings()
    version = conf.get('gost_schema')
    if version != GOST_SCHEMA:
        # Schema 4 already uses today's criterion codes. Earlier schemas do not.
        codes = _default_gost(conf) if version == 4 else ALL_CODES
        accounts.save_settings({'gost_schema': GOST_SCHEMA, 'default_gost': codes})


def _purge_temp_dirs(older_than: float = 24 * 3600):
    """Убрать временные каталоги загрузок и проверок, брошенные перезапуском.

    Порог в сутки: идущую проверку соседнего процесса задеть нельзя, а гигабайты
    от оборванных загрузок за неделю забьют диск. Приставки свои – в общем /tmp
    под `up_`/`rc_` мог лежать и чужой каталог.
    """
    now = time.time()
    root = Path(TMP_ROOT or tempfile.gettempdir())
    for prefix in (TMP_PREFIX_UPLOAD, TMP_PREFIX_JOB):
        for item in root.glob(f'{prefix}*'):
            try:
                if item.is_dir() and now - item.stat().st_mtime > older_than:
                    shutil.rmtree(item, ignore_errors=True)
            except OSError:
                pass


def _startup():
    from checker.memory_store import migrate_anonymous_versions
    sqlmigrate.recover_json()
    accounts.bootstrap()
    for directory in REPORTS_DIR.glob('.alena-restore-*'):
        if directory.is_dir() and not directory.is_symlink():
            _finish_report_cleanup(directory)
    for directory in REPORTS_DIR.glob('.alena-discard-*'):
        if directory.is_dir() and not directory.is_symlink():
            shutil.rmtree(directory, ignore_errors=True)
    _migrate_settings()
    _migrate_legacy_ownership()
    migrate_anonymous_versions()
    _recover_stale_jobs()
    _purge_expired()
    _purge_temp_dirs()


# ─────────────────────────  Защита запросов  ─────────────────────────

SAFE_METHODS = {'GET', 'HEAD', 'OPTIONS'}


def _csrf_token() -> str:
    """Токен сессии для форм. Шаблоны получают его как csrf_token()."""
    token = session.get('csrf')
    if not token:
        token = secrets.token_urlsafe(32)
        session['csrf'] = token
    return token


def _csrf_ok() -> bool:
    sent = (request.form.get('csrf_token')
            or request.headers.get('X-CSRF-Token', ''))
    stored = session.get('csrf', '')
    return bool(sent and stored and secrets.compare_digest(sent, stored))


def _csrf_protect():
    """Меняющий данные запрос принимается только со своим токеном.

    Исключение – вызовы API по ключу: заголовок X-API-Key браузер сам к чужому
    запросу не добавит, подделать такой вызов с постороннего сайта нельзя.
    """
    if request.method in SAFE_METHODS:
        return None
    if request.path.startswith('/api/'):
        if request.routing_exception is not None:
            return None
        if request.headers.get('X-API-Key'):
            return None
        # With no browser session there is nothing for CSRF to protect; let the
        # API authentication layer return its documented JSON 401.
        if not session.get('login'):
            return None
    if _csrf_ok():
        return None
    if _wants_json():
        return jsonify({'error': 'Сессия устарела – обновите страницу '
                                 'и повторите действие.'}), 403
    return render_template('error.html', code=403,
                           message='Сессия устарела или запрос пришёл со '
                                   'стороннего сайта. Обновите страницу и '
                                   'повторите действие.'), 403


@app.after_request
def _security_headers(response):
    """Заголовки, которые закрывают типовые атаки на страницу."""
    response.headers.setdefault('X-Content-Type-Options', 'nosniff')
    response.headers.setdefault('Referrer-Policy', 'same-origin')
    response.headers.setdefault('X-Frame-Options', 'DENY')
    response.headers.setdefault(
        'Content-Security-Policy',
        # 'unsafe-inline' нужен: разметка страниц и сам отчёт держат стили и
        # небольшие скрипты внутри. Всё остальное – только со своего адреса,
        # никаких внешних загрузок и встраивания в чужие рамки.
        "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; "
        "script-src 'self' 'unsafe-inline'; font-src 'self' data:; "
        "connect-src 'self'; form-action 'self'; base-uri 'none'; "
        "object-src 'none'; frame-ancestors 'none'")
    # Состояние проверок кэшировать нельзя: по вернувшемуся из кэша ответу
    # страница показала бы давно законченную проверку как идущую.
    if request.path.startswith(('/api/', '/status/', '/jobs')):
        response.headers.setdefault('Cache-Control', 'no-store')
    elif request.endpoint in ('static', 'logo'):
        # Стили, скрипт, шрифты и логотип меняются только с выпуском
        # программы. Flask по умолчанию помечает их 'no-cache', и браузер
        # переспрашивал про каждый из них на каждом переходе: десяток
        # обращений к серверу подряд, из-за которых страница успевала
        # мелькнуть без оформления.
        if request.args.get('v'):
            # В ссылке есть метка редакции (см. _asset): этот адрес
            # принадлежит только текущей версии файла и не устареет.
            response.headers['Cache-Control'] = \
                'public, max-age=31536000, immutable'
        else:
            # Шрифты запрашивает сам app.css по относительной ссылке, без
            # метки. Месяц – достаточно долго, чтобы не тревожить сервер, и
            # достаточно коротко, чтобы заменённый файл разошёлся сам;
            # переименование файла обновляет его сразу.
            response.headers['Cache-Control'] = 'public, max-age=2592000'
    return response


def _safe_next(raw: str) -> str:
    """Куда вернуть после входа. Только свой сайт: со ссылкой вида
    ?next=https://чужой.сайт вход превратился бы в удобный трамплин."""
    if not raw:
        return url_for('index')
    if raw.startswith('//') or '\\' in raw or ':' in raw.split('/')[0]:
        return url_for('index')
    return raw if raw.startswith('/') else url_for('index')


def _int_field(form, name: str, default: int, low: int, high: int) -> int:
    """Целое из формы, зажатое в допустимые границы. Буквы вместо числа больше
    не роняют сохранение настроек с ошибкой 500."""
    try:
        value = int(float(form.get(name, default)))
    except (TypeError, ValueError, OverflowError):
        return default
    return max(low, min(high, value))


def _float_field(form, name: str, default: float, low: float, high: float) -> float:
    """Дробное из формы, зажатое в границы.

    Порог заимствования приходит из формы и из API, и его никто не проверял:
    «abc» и пустая строка роняли запуск проверки пятисоткой, «inf» – переполнением
    при округлении, а «-5» и «99» тихо запускали проверку с бессмысленным
    порогом в −500 % и 9900 %.
    """
    raw = form.get(name, default)
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return default
    if value != value or value in (float('inf'), float('-inf')):   # NaN, ±inf
        return default
    return max(low, min(high, value))


# ─────────────────────────  Authentication  ─────────────────────────

@app.before_request
def _load_user():
    g.user = accounts.get_user(session.get('login', ''))
    if session.get('login') and (g.user is None or g.user['state'] == 'blocked'
                                 or not session.get('account_id')
                                 or session['account_id'] != g.user.get('account_id')
                                 or not session.get('session_version')
                                 or session['session_version'] != g.user.get('session_version')):
        session.clear()
        g.user = None


app.before_request(_csrf_protect)


def _client_ip() -> str:
    return request.remote_addr or ''


def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if g.user is None:
            if _wants_json():
                return jsonify({'error': 'Сессия завершена. Обновите страницу и войдите снова.'}), 401
            # Относительный путь, а не request.url: возврат после входа
            # разрешён только внутрь этого сайта (см. _safe_next).
            return redirect(url_for('login', next=request.full_path.rstrip('?')))
        if g.user.get('must_change') and request.endpoint not in ('change_password', 'logout', 'static'):
            if _wants_json():
                return jsonify({'error': 'Обновите страницу и смените пароль для продолжения.'}), 403
            return redirect(url_for('change_password'))
        return f(*args, **kwargs)
    return decorated


def permission_required(flag: str):
    """Guard a route behind one permission flag."""
    def wrapper(f):
        @wraps(f)
        @login_required
        def decorated(*args, **kwargs):
            if not accounts.can(g.user, flag):
                return _deny('Недостаточно прав для этого действия.')
            return f(*args, **kwargs)
        return decorated
    return wrapper


def admin_required(f):
    @wraps(f)
    @login_required
    def decorated(*args, **kwargs):
        if g.user.get('role') != 'admin':
            return _deny('Раздел доступен только администратору.')
        return f(*args, **kwargs)
    return decorated


def _wants_json() -> bool:
    """Ждёт ли вызывающий JSON, а не страницу.

    Страницы шлют формы, скрипт страницы – fetch/XHR с заголовком токена.
    Раньше признаком был только Accept: application/json, а fetch по умолчанию
    шлёт «*/*» – и на отказ скрипт получал HTML-страницу ошибки, спотыкался на
    res.json() и показывал общее «не удалось» вместо настоящей причины.
    """
    return (request.path.startswith('/api/')
            or request.is_json
            or 'X-CSRF-Token' in request.headers
            or request.headers.get('X-Requested-With') == 'XMLHttpRequest'
            or 'application/json' in request.headers.get('Accept', ''))


def _deny(message: str):
    if _wants_json():
        return jsonify({'error': message}), 403
    abort(403, description=message)


def _start_session(user, version):
    session.clear()
    session['login'] = user['login']
    session['account_id'] = user['account_id']
    session['session_version'] = version
    session.permanent = True


@app.route('/login', methods=['GET', 'POST'])
def login():
    if g.user is not None:
        return redirect(url_for('index'))
    error = None
    username = ''
    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        password = request.form.get('password', '')
        user, error = accounts.authenticate(
            username, password, _client_ip(),
            request.headers.get('User-Agent', ''))
        if user is not None:
            _start_session(user, user['session_version'])
            if user.get('must_change'):
                return redirect(url_for('change_password'))
            return redirect(_safe_next(request.form.get('next', '')))
    return render_template('login.html', error=error, username=username,
                           next=request.args.get('next', ''))


@app.route('/logout', methods=['POST'])
def logout():
    session.clear()
    return redirect(url_for('login'))


@app.route('/password', methods=['GET', 'POST'])
@login_required
def change_password():
    """Forced first-login change, and the ordinary self-service change."""
    error = None
    if request.method == 'POST':
        current = request.form.get('current', '')
        fresh   = request.form.get('password', '')
        repeat  = request.form.get('repeat', '')
        if fresh != repeat:
            error = 'Новый пароль и повтор не совпадают'
        else:
            error = accounts.password_problem(fresh)
        if not error:
            try:
                version = accounts.set_password(g.user['login'], fresh, current=current,
                                                expected_version=session['session_version'])
            except ValueError as exc:
                error = str(exc)
            else:
                if version:
                    _start_session(g.user, version)
                    flash('Пароль изменён')
                    return redirect(url_for('index'))
                error = 'Текущий пароль введён неверно'
    return render_template('password.html', error=error,
                           forced=bool(g.user.get('must_change')))


# ─────────────────────────  API authentication  ─────────────────────────

def _api_user():
    """The account behind an /api/v1 call: session cookie or X-API-Key."""
    key = request.headers.get('X-API-Key', '')
    if key:
        user = accounts.user_by_api_key(key)
        if user and user.get('state') != 'blocked' and accounts.can(user, 'use_api'):
            return user
        # An explicit key never falls back to an ambient browser session: the
        # request must act as the account whose credential it supplied.
        return None
    if g.user is not None and not g.user.get('must_change'):
        return g.user
    return None


def api_auth_required(f):
    """Like login_required, but returns JSON 401 instead of redirecting."""
    @wraps(f)
    def decorated(*args, **kwargs):
        user = _api_user()
        if user is None:
            return jsonify({
                'error': 'Не авторизовано: передайте заголовок X-API-Key '
                         'или войдите в сессию.'
            }), 401
        g.user = user
        return f(*args, **kwargs)
    return decorated


@app.errorhandler(403)
def forbidden(exc):
    if request.path.startswith('/api/'):
        return jsonify({'error': exc.description, 'status': 403}), 403
    return render_template('error.html', code=403,
                           message=exc.description), 403


@app.errorhandler(413)
def too_large(exc):
    """Тело запроса больше предела. Загрузка идёт из скрипта – отвечаем JSON,
    иначе на странице просто оборвётся связь без объяснения."""
    limit = app.config['MAX_CONTENT_LENGTH'] // (1024 * 1024)
    text = f'Запрос больше {limit} МБ – уменьшите порцию файлов'
    if request.path.startswith('/api/') or request.path.startswith('/upload'):
        return jsonify({'error': text, 'status': 413}), 413
    return render_template('error.html', code=413, message=text), 413


@app.route('/health')
def health():
    return jsonify({'ok': True})


@app.route('/au_logo.png')
def logo():
    return send_from_directory('.', 'au_logo.png', mimetype='image/png')


# ─────────────────────────  Ownership  ─────────────────────────

def _sees_all(user) -> bool:
    return accounts.can(user, 'see_all')


def _scope(user):
    """Owner filter for storage queries: None means 'everything'."""
    return None if _sees_all(user) else user['login']


def _checks_count() -> int:
    """Сколько проверок видит текущая запись – число для значка в меню.

    Значок стоит в общем каркасе страницы, то есть считать приходится на
    каждой. Поэтому число берётся у хранилища отдельным подсчётом, а не
    чтением всей истории: разбирать каждую проверку целиком ради одного
    числа слишком дорого. В пределах запроса считаем один раз.
    """
    user = getattr(g, 'user', None)
    if not user:
        return 0
    if 'checks_count' not in g:
        try:
            g.checks_count = job_store.count(_scope(user))
        except Exception:
            # История недоступна – это не повод ронять страницу целиком.
            g.checks_count = 0
    return g.checks_count


def _may_view(job: dict, user) -> bool:
    return _sees_all(user) or job.get('owner', '') == user['login']


def _owns_job(job: dict, user) -> bool:
    return job.get('owner', '') == user['login']


def _may_delete(job: dict, user) -> bool:
    if _owns_job(job, user):
        return accounts.can(user, 'delete_own')
    return (user.get('role') == 'admin'
            and accounts.can(user, 'delete_all'))


def _login_confirmation_matches(user: dict, raw) -> bool:
    confirmed = str(raw or '').strip().encode('utf-8')
    expected = str(user.get('login') or '').encode('utf-8')
    return bool(confirmed and expected
                and secrets.compare_digest(confirmed, expected))


def _processing_job_ids_locked(owner=None, records=None) -> list:
    """Processing checks targeted by a bulk operation; jobs_lock is held."""
    processing = set()
    if records is None:
        records = job_store.load_all(owner)
    for jid, data in records.items():
        current = _mark_if_stale(jid, data, _locked=True)
        records[jid] = current
        if current.get('status') == 'processing':
            processing.add(jid)
    processing.update(
        jid for jid, data in jobs.items()
        if data.get('status') == 'processing'
        and (owner is None or data.get('owner', '') == owner)
    )
    return sorted(processing)


def _public_job(job: dict) -> dict:
    """Job state without the heavy inline report HTML.

    Ключи с подчёркиванием – служебные отметки времени для троттлинга записи,
    наружу они не идут.
    """
    data = {k: v for k, v in job.items()
            if k != 'report_html' and not k.startswith('_')}
    data.setdefault('mode', 'full')
    data.setdefault('standard', STANDARD)
    data.setdefault('standard_label', gost_7097.STANDARD_LABEL
                    if data['standard'] == gost_7097.STANDARD else f'ГОСТ {STANDARD}')
    data.setdefault('save_memory', data['standard'] == STANDARD)
    summary = data.get('summary')
    if summary and 'groups' not in summary:
        labels = [summary.get('group'), *(s.get('group') for s in summary.get('students', []))]
        groups = sorted({g for g in labels if isinstance(g, str) and g and g != '–'})
        summary = data['summary'] = dict(summary, groups=groups)
    # Earlier digests recorded zero for a batch with no enabled criteria.
    # A measured zero has failed checks; preserve it, also when old rows
    # contain too little information to distinguish the two cases.
    if summary and summary.get('gost') == 0 and summary.get('students'):
        rows = summary['students']
        if all(s.get('error') or (s.get('gost') == 0 and s.get('fails') == [])
               for s in rows):
            data['summary'] = dict(summary, gost=None, clean=0,
                                   students=[dict(s, gost=None) for s in rows])
    return data


def _find_job(job_id: str, *, _locked=False):
    """Live in-memory state if the job is running, else the stored record."""
    # id проверки уходит в имя файла отчёта – принимаем только тот вид, в
    # котором сами его выдаём, чтобы «../» из адреса никуда не привёл.
    if not JOB_ID_RE.fullmatch(job_id or ''):
        return None
    with nullcontext() if _locked else jobs_lock:
        job = jobs.get(job_id)
        if job is not None:
            return _public_job(job)
    stored = job_store.get(job_id)
    return None if stored is None else _public_job(_mark_if_stale(job_id, stored, _locked))


def _all_jobs(user, *, section_ids=None):
    scope = _scope(user)
    merged = {jid: _public_job(_mark_if_stale(jid, data))
              for jid, data in job_store.load_all(scope, section_ids=section_ids).items()}
    with jobs_lock:
        for jid, j in jobs.items():
            if ((scope is None or j.get('owner', '') == scope)
                    and (section_ids is None or (j.get('section_id') or '') in section_ids)):
                merged[jid] = _public_job(j)
    return merged


def _can_edit_sections(team=None):
    if team and g.user['role'] == 'admin':
        return True
    return accounts.can(g.user, 'run_checks') and (
        team is None or g.user['login'] in team['managers'])


def _section_context(access=None):
    access = access or sections.Access(g.user['login'])
    selected = request.args.get('section_id', '')
    if selected and selected not in access.catalog:
        abort(404, description='Раздел не найден.')
    groups = sorted(access.groups.values(), key=lambda t: t['name'].casefold())
    return dict(section_options=access.options(), selected_section=selected,
                section_label=access.label(selected) if selected else '',
                section_team=access.catalog[selected]['team_id'] if selected else '',
                section_groups=groups, editable_groups=[t for t in groups if _can_edit_sections(t)],
                shares_all=any(access.groups[tid]['sharing'] == 'all' for tid in access.memberships),
                section_name_max=sections.NAME_MAX)


def _section_labels(rows, owner, access=None):
    """Resolve current names only on output. Reports retain the name at launch."""
    for row in rows:
        sid = row.get('section_id')
        if not sid:
            continue
        if access is None:
            access = sections.Access(owner, see_all=owner is None)
        if sid in access.catalog:
            row['section_label'] = access.label(sid)
            row['section_parent_id'] = access.catalog[sid]['parent_id']


def _list_jobs():
    sid = request.args.get('section_id')
    access = None
    ids = None if sid is None else {''}
    if sid:
        access = sections.Access(g.user['login'])
        if sid not in access.catalog:
            return jsonify(error='Раздел не найден.'), 404
        ids = sections.scope(access.catalog, sid)
    records = _all_jobs(g.user, section_ids=ids)
    _section_labels(records.values(), _scope(g.user), access)
    return jsonify(records)


# ─────────────────────────  Pages  ─────────────────────────

@app.route('/')
@login_required
def index():
    return render_template('checks.html', page='checks', flaw_text=FLAW_TEXT | gost_7097.FLAW_TEXT,
                           **_section_context())


@app.route('/sections')
@login_required
def section_catalog():
    login = g.user['login']
    with sqlmigrate.transaction(snapshot=True):
        access = sections.Access(login, manage_groups=g.user['role'] == 'admin')
        context = _section_context(access)
        groups = context['section_groups']
        tid = request.args.get('team_id', '')
        shared = bool(tid) or request.args.get('tab') == 'groups'
        if shared and not tid and groups:
            tid = groups[0]['team_id']
        if tid and tid not in access.groups:
            abort(404, description='Группа не найдена.')
        team = access.groups.get(tid)
        rows = [item for item in context['section_options']
                if item['team_id'] == tid and (not shared or team is not None)]
        checks, prints = access.counts(tid) if rows else ({}, {})
    children = {}
    for item in rows:
        children.setdefault(item['parent_id'], []).append(item)
    context['section_options'] = rows
    return render_template('sections.html', page='sections', **context, children=children,
                           group_tab=shared, team=team, checks=checks, prints=prints,
                           editable=(not shared or team is not None) and _can_edit_sections(team),
                           member=not shared or tid in access.memberships)


@app.route('/overview')
@login_required
def overview():
    stats = _overview_stats(g.user)
    return render_template('overview.html', page='overview', **stats)


@app.route('/new')
@permission_required('run_checks')
def new_check():
    conf = accounts.get_settings()
    return render_template('new.html', page='new', **_criteria_context(conf), **_section_context(),
                           upload_max_mb=UPLOAD_MAX_MB,
                           upload_max_text=_mb_text(UPLOAD_MAX_MB),
                           threshold=grading.as_percent(float(conf.get('default_threshold', 0.6))))


def _base_entries():
    from checker.memory_store import get_summary
    with sqlmigrate.transaction(snapshot=True):
        access = sections.Access(g.user['login'], see_all=_sees_all(g.user))
        entries = get_summary(access.archive())
    _section_labels(entries, _scope(g.user), access)
    return entries


@app.route('/base')
@login_required
def base_page():
    entries = _base_entries()
    fio_by_login = {lg: u.get('fio', lg) for lg, u in accounts.load_users().items()}
    for e in entries:
        e['owner_fio'] = fio_by_login.get(e.get('owner', ''), e.get('owner', ''))
    my_teams = teams.teams_of(g.user['login'])
    return render_template('reports_base.html', page='base', entries=entries,
                           sees_all=_sees_all(g.user),
                           my_teams=my_teams,
                           # Столбец с преподавателем нужен там, где записи
                           # могут быть не только свои.
                           show_owner=_sees_all(g.user) or bool(my_teams))


@app.route('/base/export')
@login_required
def base_export():
    """Download the fingerprint base: a spreadsheet of what is stored, or a
    full JSON dump that can be carried to another instance."""
    stamp = datetime.now().strftime('%d.%m.%Y')

    if request.args.get('format') == 'json':
        with sqlmigrate.transaction(snapshot=True):
            access = sections.Access(g.user['login'], see_all=_sees_all(g.user))
            store = access.archive()
            catalog = access.catalog
            owners = {g.user['login']} | {e['owner'] for e in store.values() if e.get('owner')}
            used = {row['section_id'] for row in store.values() if row.get('section_id')}
            used |= {catalog[key]['parent_id'] for key in used}
            users = accounts.load_users(include_deleted=True)
            owner_ids = {login: users[login]['account_id']
                         for login in {entry.get('owner') for entry in store.values()}
                         if login and users.get(login, {}).get('account_id')}
        payload = json.dumps({
            'exported_at': datetime.now().strftime('%d.%m.%Y %H:%M'),
            'exported_by': g.user['login'],
            'scope':       'all' if access.see_all else ', '.join(sorted(owners)),
            'count':       len(store),
            'owner_ids':   owner_ids,
            'sections':    [catalog[key] for key in sorted(used) if key],
            'entries':     store,
        }, ensure_ascii=False, indent=2)
        return send_file(
            io.BytesIO(payload.encode('utf-8')),
            mimetype='application/json',
            as_attachment=True,
            download_name=f'alena-base-{stamp}.json',
        )

    fio_by_login = {lg: u.get('fio', lg) for lg, u in accounts.load_users().items()}
    buf = io.StringIO()
    # Semicolons and a BOM: what Excel with Russian locale opens without a
    # column-splitting dialog.
    writer = csv.writer(buf, delimiter=';', lineterminator='\r\n')
    writer.writerow(['Студент', 'Группа', 'Файл', 'Версия', 'Страниц',
                     'Рисунков', 'Добавлен', 'Проверка', 'Преподаватель', 'Раздел'])
    for e in _base_entries():
        writer.writerow(_csv_row([
            e['student'].get('name', ''), e['student'].get('group', ''),
            e['filename'], e['version'], e['pages_count'], e['image_count'],
            e['added_at'], e['job_id'],
            fio_by_login.get(e.get('owner', ''), e.get('owner', '')),
            e.get('section_label', ''),
        ]))
    return send_file(
        io.BytesIO(b'\xef\xbb\xbf' + buf.getvalue().encode('utf-8')),
        mimetype='text/csv',
        as_attachment=True,
        download_name=f'alena-base-{stamp}.csv',
    )


def _csv_row(values: list) -> list:
    """Обезвредить ячейки, которые Excel примет за формулу.

    Имя файла вида `=cmd|...` из чужой работы иначе выполнится у того, кто
    откроет выгрузку. Апостроф в начале превращает такую ячейку в текст.
    """
    return [f"'{v}" if isinstance(v, str) and v[:1] in ('=', '+', '-', '@')
            else v for v in values]


@app.route('/profile')
@login_required
def profile():
    return render_template('profile.html', page='profile',
                           events=accounts.recent_logins(20, g.user['login']))


@app.route('/admin/users')
@admin_required
def admin_users():
    users = sorted(accounts.load_users().values(),
                   key=lambda u: (u['role'] != 'admin', u.get('fio', '')))
    counts = {}
    for data in job_store.load_all().values():
        owner = data.get('owner', '')
        counts[owner] = counts.get(owner, 0) + 1
    for u in users:
        u['checks_count'] = counts.get(u['login'], 0)
    return render_template(
        'users.html', page='users', users=users,
        permissions=accounts.PERMISSIONS,
        # Политика паролей – нижняя граница: при включённой настройке галочку
        # «сменить при первом входе» снять нельзя.
        force_change=bool(accounts.get_settings().get('pw_require_change_first')))


@app.route('/admin/log')
@admin_required
def admin_log():
    only_fail = request.args.get('filter') == 'fail'
    events = accounts.recent_logins(300)
    if only_fail:
        events = [e for e in events if not e.get('ok')]
    fio_by_login = {lg: u.get('fio', lg) for lg, u in accounts.load_users().items()}
    for e in events:
        e['fio'] = fio_by_login.get(e.get('login', ''), '')
    return render_template('log.html', page='log', events=events,
                           only_fail=only_fail)


@app.post('/changelog/<version>/seen')
@login_required
def release_seen(version):
    if version != releases.APP_VERSION:
        abort(409)
    if not accounts.mark_release_seen(g.user['login'], g.user['account_id'], version):
        abort(403)
    return jsonify(ok=True)


@app.get('/changelog')
@login_required
def changelog():
    return render_template('changelog.html', releases=releases.CHANGELOG)


@app.post('/admin/settings/check-update')
@admin_required
def admin_check_update():
    try:
        return jsonify(releases.check_update())
    except (OSError, HTTPClientError, ValueError):
        return jsonify(error='Не удалось проверить версию на GitHub. Попробуйте позже.'), 502


@app.route('/admin/settings', methods=['GET', 'POST'])
@admin_required
def admin_settings():
    if request.method == 'POST':
        form = request.form
        settings = {
            'default_threshold':       _int_field(form, 'threshold', 60, 10, 90) / 100,
            'gost_weights':            _parse_weights_form(form),
            'grade_scale':             grading.clean_scale(form.get('grade_scale')),
            'retention_days':          _int_field(form, 'retention_days', 0, 0, 3650),
            'pw_min_len':              _int_field(form, 'pw_min_len', 10, 6, 64),
            'pw_require_change_first': form.get('pw_require_change_first') == 'on',
            'pw_expire_days':          _int_field(form, 'pw_expire_days', 0, 0, 1095),
            'lock_after_fails':        _int_field(form, 'lock_after_fails', 5, 0, 20),
            'lock_minutes':            _int_field(form, 'lock_minutes', 15, 1, 1440),
        }
        raw_gost = (','.join(form.getlist('gost_item')) if 'gost_item' in form
                    else form.get('gost'))
        if raw_gost is not None:
            settings.update(default_gost=_parse_enabled_checks(raw_gost), gost_schema=GOST_SCHEMA)
        if 'ord_item' in form:
            settings['default_ord'] = _parse_enabled_checks(
                ','.join(form.getlist('ord_item')), gost_7097.ALL_CODES)
        accounts.save_settings(settings)
        flash('Настройки сохранены')
        return redirect(url_for('admin_settings'))

    conf = accounts.get_settings()
    from checker.memory_store import load_store
    reports_size = sum(p.stat().st_size for p in REPORTS_DIR.glob('*.html'))
    health = [
        ('База данных',
         'PostgreSQL' if db.DB_ENABLED else 'JSON-файлы в папке memory/',
         'ok', 'Подключена' if db.DB_ENABLED else 'Локальное хранилище'),
        ('Хранилище отчётов',
         f'{len(list(REPORTS_DIR.glob("*.html")))} отчётов · {reports_size / 1048576:.1f} МБ',
         'ok', 'Норма'),
        ('Экспорт в PDF', 'WeasyPrint',
         'ok' if WEASYPRINT_OK else 'warn',
         'Доступен' if WEASYPRINT_OK else 'Не установлен'),
        ('База отпечатков', f'{len(load_store())} записей', 'ok', 'Норма'),
    ]
    return render_template('settings.html', page='settings', conf=conf,
                           **_criteria_context(conf), health=health)


@app.route('/admin/migration')
@admin_required
def admin_migration():
    return render_template('migration.html', page='migration',
                           counts=sqlmigrate.counts(),
                           db_enabled=db.DB_ENABLED,
                           reports_count=len(list(REPORTS_DIR.glob('*.html'))))


@app.route('/admin/migration/export')
@admin_required
def migration_export():
    """Весь состав базы одним файлом .sql – схема, данные, порядок вставки."""
    output = tempfile.TemporaryFile(mode='w+b', dir=TMP_ROOT)
    try:
        writer = io.TextIOWrapper(output, encoding='utf-8', newline='\n')
        try:
            sqlmigrate.write_dump(writer)
        finally:
            writer.detach()
        output.seek(0)
        stamp = datetime.now().strftime('%d.%m.%Y')
        accounts.record_event(g.user['login'], True, _client_ip(),
                              request.headers.get('User-Agent', ''),
                              'выгрузка базы в SQL')
        # The WSGI file wrapper closes the temporary file after the download.
        return send_file(output, mimetype='application/sql', as_attachment=True,
                         download_name=f'alena-db-{stamp}.sql')
    except BaseException:
        output.close()
        raise


def _fingerprint_rows(stream, confirmed_owners=''):
    """Read the envelope written by /base/export?format=json."""
    def unique_fields(pairs):
        fields = dict(pairs)
        if len(fields) != len(pairs):
            raise ValueError('Повторяющийся ключ в файле JSON')
        return fields

    payload = json.load(stream, object_pairs_hook=unique_fields)
    if not isinstance(payload, dict) or not isinstance(payload.get('entries'), dict):
        raise ValueError('Ожидается JSON, выгруженный со страницы базы отпечатков')
    entries = payload['entries']
    owner_ids = payload.get('owner_ids', {})
    if not isinstance(owner_ids, dict) or not all(
            isinstance(aid, str) and re.fullmatch('[0-9a-f]{32}', aid)
            for aid in owner_ids.values()):
        raise ValueError('Некорректные идентификаторы владельцев отпечатков')
    if type(payload.get('count')) is not int or payload['count'] != len(entries):
        raise ValueError('Количество отпечатков расходится с заголовком выгрузки')
    if not isinstance(payload.get('sections', []), list):
        raise ValueError('Некорректный список разделов.')
    rows = []
    for key, entry in entries.items():
        if not key or not isinstance(entry, dict):
            raise ValueError('Некорректная запись в выгрузке отпечатков')
        if not entry.get('owner'):
            raise ValueError('В отпечатке не указан логин владельца')
        rows.append(dict(entry, entry_key=key))
    # Confirmation comes exclusively from the importing administrator.
    return {'fingerprints': rows, 'sections': payload.get('sections', []), 'owner_ids': owner_ids,
            'confirmed_owners': set(confirmed_owners.replace(',', ' ').split())}


def _report_owners(records=None):
    """Bind the HTML to this exact record, even on older jobs without a file hash."""
    users = accounts.load_users(include_deleted=True)
    if records is None:
        records = job_store.load_all()
    bindings = {}
    for jid, data in records.items():
        owner = data.get('owner', '')
        digest = hashlib.sha256(json.dumps(data, sort_keys=True, ensure_ascii=False,
                                           separators=(',', ':')).encode()).hexdigest()
        bindings[jid] = [owner, users.get(owner, {}).get('account_id'), digest]
    return bindings


def _stage_removed_reports(directory, previous, current, replace):
    # Move files on the same filesystem. Until the storage commit, they can
    # all be put back even if a later file operation fails.
    removed = {}
    for report in REPORTS_DIR.glob('*.html'):
        jid = report.stem
        if not JOB_ID_RE.fullmatch(jid):
            continue
        if ((replace and jid not in current) or
                (jid in current and previous.get(jid) != current[jid])):
            removed[jid] = previous.get(jid)
    _stage_reports(directory, removed)


def _stage_reports(directory, removed):
    if removed:
        (directory / 'owners.json').write_text(json.dumps(removed), encoding='utf-8')
        for jid in removed:
            name = f'{jid}.html'
            (REPORTS_DIR / name).replace(directory / name)


def _stage_deleted_reports(directory, records):
    present = {jid: data for jid, data in records.items()
               if JOB_ID_RE.fullmatch(jid) and (REPORTS_DIR / f'{jid}.html').is_file()}
    if present:
        _stage_reports(directory, _report_owners(present))


def _finish_report_cleanup(directory, *, rollback=False):
    # After a process restart the current database identifies which side of
    # the storage commit won. Only files still owned by their original
    # account can return to the served directory.
    manifest = directory / 'owners.json'
    staged = list(directory.glob('*.html'))
    if staged:
        previous = json.loads(manifest.read_text(encoding='utf-8'))
        current = {} if rollback else _report_owners()
        for report in staged:
            jid = report.stem
            if not JOB_ID_RE.fullmatch(jid):
                raise ValueError('Неверное имя резервного файла отчёта')
            old = previous.get(jid)
            # Manifests written before record digests have only the two owner fields.
            binding = current.get(jid)
            matches = old and binding and (old == binding or old == binding[:2])
            dest = REPORTS_DIR / report.name
            if rollback or (matches and not dest.exists()):
                report.replace(dest)
    _discard_reports(directory)


def _discard_reports(directory):
    # Rename before collection so interrupted cleanup cannot leave staged
    # reports without a manifest in a directory considered for rollback.
    garbage = directory.with_name(directory.name.replace('.alena-restore-', '.alena-discard-'))
    try:
        directory.replace(garbage)
    except OSError:
        app.logger.exception('Не удалось завершить очистку каталога отчётов')
    else:
        shutil.rmtree(garbage, ignore_errors=True)


@contextmanager
def _report_transaction():
    """The caller holds jobs_lock through storage commit and live-cache updates."""
    directory = Path(tempfile.mkdtemp(prefix='.alena-restore-', dir=REPORTS_DIR))
    try:
        with sqlmigrate.transaction():
            yield directory
    except BaseException:
        _finish_report_cleanup(directory, rollback=True)
        raise
    _discard_reports(directory)


def _restore_database(rows, replace, active):
    with _report_transaction() as directory:
        previous = _report_owners()
        stats = sqlmigrate.restore(rows, replace=replace, protected_job_ids=active,
                                   keep_login=g.user['login'])
        _stage_removed_reports(directory, previous, _report_owners(), replace)
    return stats


@app.route('/admin/migration/import', methods=['POST'])
@admin_required
def migration_import():
    """Загрузка дампа. Файл разбирается, а не выполняется: в базу попадают
    только строки известных таблиц (см. checker/sqlmigrate.py)."""
    replace = request.form.get('replace') == 'on'
    if replace:
        if not accounts.can(g.user, 'delete_all'):
            flash('Полная замена требует права удалять данные всех преподавателей')
            return redirect(url_for('admin_migration'))
        if not _login_confirmation_matches(
                g.user, request.form.get('confirm_login')):
            flash('Для полной замены введите свой логин точно как в профиле')
            return redirect(url_for('admin_migration'))
    upload = request.files.get('dump')
    if upload is None or not upload.filename:
        flash('Выберите SQL-дамп или JSON с отпечатками')
        return redirect(url_for('admin_migration'))
    ext = Path(upload.filename).suffix.lower()
    if ext not in ('.sql', '.json'):
        flash('Выберите SQL-дамп или JSON с отпечатками')
        return redirect(url_for('admin_migration'))
    if ext == '.json' and replace:
        flash('JSON содержит только отпечатки. Для полной замены нужен SQL-дамп.')
        return redirect(url_for('admin_migration'))

    try:
        if ext == '.json':
            rows = _fingerprint_rows(upload.stream, request.form.get('confirm_owners', ''))
            if rows['fingerprints']:
                with sqlmigrate.staged_rows(rows) as staged, jobs_lock:
                    stats = sqlmigrate.restore(staged, keep_login=g.user['login'])
            else:
                stats = dict.fromkeys(sqlmigrate.TABLES, 0)
        else:
            with sqlmigrate.staged_rows(upload.stream, replace=replace) as rows, jobs_lock:
                active = _processing_job_ids_locked()
                if replace and active:
                    flash('Полная замена невозможна, пока выполняются проверки')
                    return redirect(url_for('admin_migration'))
                stats = _restore_database(rows, replace, active)
                for jid in list(jobs):
                    if jobs[jid].get('status') != 'processing':
                        del jobs[jid]
    except Exception as exc:
        flash(f'Дамп не загружен: {exc}')
        return redirect(url_for('admin_migration'))

    accounts.record_event(g.user['login'], True, _client_ip(),
                          request.headers.get('User-Agent', ''),
                          'загрузка базы из ' + ext[1:].upper())
    flash('Дамп загружен. Учётных записей: {users}, проверок: {jobs}, '
          'отпечатков: {fingerprints}, записей журнала: {login_events}, '
          'групп преподавателей: {teams}, разделов: {sections}.'
          .format(**stats))
    return redirect(url_for('admin_migration'))


def _overview_stats(user) -> dict:
    """Aggregates for the dashboard, scoped to what the account may see."""
    records = _all_jobs(user)
    done = [d for d in records.values() if d.get('status') == 'done']
    summaries = [d['summary'] for d in done if d.get('summary')]

    files = sum(d.get('done_files', d.get('total', 0) if d.get('status') == 'done' else 0)
                for d in records.values())
    gost_values = [s['gost'] for s in summaries if s.get('gost') is not None]
    grade_values = [s['grade'] for s in summaries if s.get('grade') is not None]
    compared = [d['summary'] for d in done if d.get('summary') and d.get('mode') != 'gost_only']
    flagged = sum(s['matches_total'] if s.get('matches_total') is not None else len(s.get('matches', []))
                  for s in compared) if compared else None
    clean = sum(s.get('clean', 0) for s in summaries)
    scored = sum(st.get('gost') is not None for s in summaries for st in s.get('students', []))

    fails: dict = {}
    for s in summaries:
        for code, count in s.get('fail_counts', []):
            fails[code] = fails.get(code, 0) + count
    names = {c[0]: c[1] for c in GOST_CHECKS} | gost_7097.CHECK_NAMES
    top = sorted(fails.items(), key=lambda kv: -kv[1])[:6]
    top_violations = [
        {'code': c, 'name': names.get(c, c), 'count': n,
         'pct': round(n / scored * 100) if scored else 0}
        for c, n in top
    ]

    by_day: dict = {}
    for d in records.values():
        created = job_store.parse_created_at(d.get('created_at'))
        if created is not None:
            day = created.strftime('%d.%m.%Y')
            by_day[day] = by_day.get(day, 0) + 1
    series = sorted(by_day.items(),
                    key=lambda kv: datetime.strptime(kv[0], '%d.%m.%Y'))[-30:]

    recent = sorted(records.items(),
                    key=lambda kv: (job_store.parse_created_at(
                        kv[1].get('created_at')) or datetime.min),
                    reverse=True)[:8]
    return {
        'total_checks':   len(records),
        'total_files':    files,
        'avg_gost':       round(sum(gost_values) / len(gost_values)) if gost_values else None,
        'avg_grade':      (round(sum(grade_values) / len(grade_values))
                           if grade_values else None),
        'flagged':        flagged,
        'clean_pct':      round(clean / scored * 100) if scored else 0,
        'clean':          clean,
        'scored':         scored,
        'top_violations': top_violations,
        'series':         series,
        'recent':         [dict(data, job_id=jid, has_report=bool(
                              data.get('status') == 'done' and JOB_ID_RE.fullmatch(jid)
                              and (REPORTS_DIR / f'{jid}.html').is_file()))
                           for jid, data in recent],
        'teachers':       len({d.get('owner') for d in records.values() if d.get('owner')}),
    }


# ─────────────────────────  Shared job helpers  ─────────────────────────

def _parse_enabled_checks(raw, codes=ALL_CODES):
    """Translate the form's `gost` value into a list of check codes.

    raw is None when the field is absent (legacy clients / API) -> None means
    "all checks". A comma-separated string -> only those (valid) codes, order
    preserved as in GOST_CHECKS.
    """
    if raw is None:
        return None
    picked = {c.strip().upper() for c in raw.split(',') if c.strip()}
    return [c for c in codes if c in picked]


def _parse_weights_form(form) -> dict:
    """Веса критериев из полей `weight_S1`, `weight_F2`… настроек."""
    return grading.clean_weights(
        {code: form.get(f'weight_{code}') for code in WEIGHT_CODES
         if form.get(f'weight_{code}') is not None}, WEIGHT_CODES)


def _grade_params(form, codes=ALL_CODES) -> tuple:
    """(weights, scale) для запускаемой проверки.

    Форма может прислать свои – «S1:100,F2:40». Чего нет в запросе, берётся из
    системных настроек, поэтому старые клиенты и API без параметров считают по
    администраторским весам.
    """
    conf = accounts.get_settings()
    weights = grading.clean_weights(form.get('weights'), codes) \
        or grading.clean_weights(conf.get('gost_weights'), codes)
    scale = grading.clean_scale(form.get('scale') or conf.get('grade_scale'))
    return weights, scale


def _flag(form, field, default=False) -> bool:
    value = form.get(field)
    if value is None:
        return default
    value = value.strip().lower()
    if value in ('0', 'false', 'no', 'off'):
        return False
    if value in ('1', 'true', 'yes', 'on'):
        return True
    abort(400, description=f'Параметр {field} должен быть равен 0 или 1.')


def _check_options(form) -> dict:
    mode = form.get('mode', 'full')
    if mode not in ('full', 'gost_only'):
        abort(400, description='Неизвестный режим проверки. Выберите full или gost_only.')
    standard = form.get('standard', STANDARD)
    if standard not in (STANDARD, gost_7097.STANDARD):
        abort(400, description=f'Неизвестный стандарт. Выберите {STANDARD} или {gost_7097.STANDARD}.')
    administrative = standard == gost_7097.STANDARD
    document_type = form.get('document_type', 'generic')
    long_term = _flag(form, 'long_term')
    if document_type not in gost_7097.DOCUMENT_TYPES:
        abort(400, description='Неизвестный вид документа.')
    if not administrative and (document_type != 'generic' or long_term):
        abort(400, description='Вид документа и срок хранения применимы только к ГОСТ Р 7.0.97-2025.')

    codes = gost_7097.applicable_codes(document_type) if administrative else ALL_CODES
    enabled = _parse_enabled_checks(form.get('gost'), codes)
    if mode == 'gost_only' and enabled == []:
        abort(400, description='Выберите хотя бы один применимый критерий ГОСТ.')
    weight_codes = [c for c in codes if c in WEIGHT_CODES]
    weights, scale = _grade_params(form, weight_codes)
    return {
        'section_id': form.get('section_id', ''),
        'comparison_scope': form.get('comparison_scope'),
        'standard': standard,
        'document_type': document_type,
        'long_term': long_term,
        'save_memory': _flag(form, 'save_memory', default=not administrative),
        'threshold': (_float_field(form, 'threshold', 0.6, 0.0, 1.0)
                      if mode == 'full' else None),
        'use_memory': mode == 'full' and _parse_use_memory(form.get('use_memory')),
        'enabled_checks': enabled,
        'weights': weights,
        'scale': scale,
    }


# Предел длины имени файла. Файловые системы меряют его в байтах, а не в
# буквах: 255 байт на ext4. Кириллическая буква занимает два байта, арабская
# или китайская – три, так что «безопасные» 180 букв превращались в 400 байт и
# запись падала с «File name too long». Оставляем запас на приписку _N, которой
# разводятся одинаковые имена внутри архива.
NAME_MAX_BYTES = 200


def _fit_name(name: str, limit: int = NAME_MAX_BYTES) -> str:
    """Укоротить имя до limit байт, сохранив расширение.

    Расширение обязано уцелеть: по нему отбираются работы и по нему же решается,
    нужна ли файлу конвертация. Обрезанное «в лоб» имя выпадало из проверки
    вместе с работой студента.
    """
    if len(name.encode('utf-8')) <= limit:
        return name
    stem, dot, tail = name.rpartition('.')
    ext = dot + tail if dot else ''
    # Метка по полному имени. Две работы из Moodle различаются иногда только
    # хвостом имени; без метки они после обрезки совпали бы, и вторая дописалась
    # бы в первую вместо своего файла.
    mark = '_' + hashlib.sha1(name.encode('utf-8')).hexdigest()[:6]
    room = max(limit - len((mark + ext).encode('utf-8')), 0)
    # Режем по байтам и отбрасываем разрубленную пополам букву.
    cut = (stem or name).encode('utf-8')[:room].decode('utf-8', 'ignore').strip()
    return (cut or 'file') + mark + ext


def _safe_upload_name(raw: str):
    r"""Имя загружаемого файла, пригодное для записи на диск.

    Кириллицу оставляем – из имени файла берутся фамилия и группа. Убираем
    путь, служебные символы и всё, что не работа и не архив.

    Обратный слэш режется наравне с прямым: на Linux это допустимый символ
    имени, и `a\..\..\x.pdf` проходило бы целиком – безвредно здесь, но на
    файловой системе Windows это выход из каталога.
    """
    name = (raw or '').replace('\\', '/')
    name = Path(name).name.replace('\x00', '').strip()
    if not name or name.startswith('.') or name in ('..', '.'):
        return None
    if not name.lower().endswith(UPLOAD_EXTS):
        return None
    return _fit_name(name)


def _unique_name(dest_dir: str, name: str) -> str:
    """Имя, которое ещё не занято в каталоге задания.

    Две работы с одинаковым именем файла – обычное дело: выгрузка из Moodle
    раскладывает их по папкам студентов, а на сервер приходят одни basename.
    Без разведения имён вторая работа молча записывалась поверх первой и
    выпадала из проверки.
    """
    stem, dot, tail = name.rpartition('.')
    ext = dot + tail if dot else ''
    stem = stem or name
    candidate = name
    n = 1
    while os.path.exists(os.path.join(dest_dir, candidate)):
        n += 1
        candidate = _fit_name(f'{stem}_{n}{ext}')
    return candidate


def _zip_name(info: zipfile.ZipInfo) -> str:
    """Имя записи архива в читаемом виде.

    Архив без флага UTF-8 zipfile разбирает как cp437 – русские и арабские
    фамилии превращаются в мусор вроде «Ð˜Ð²Ð°Ð½Ð¾Ð²». Возвращаем байты назад
    и читаем их как UTF-8: так собирают архивы Moodle и большинство архиваторов.
    """
    if info.flag_bits & 0x800:
        return info.filename
    try:
        return info.filename.encode('cp437').decode('utf-8')
    except (UnicodeEncodeError, UnicodeDecodeError):
        return info.filename


def _doc_entries(zf: zipfile.ZipFile) -> list:
    """Записи архива с работами по его оглавлению, без распаковки."""
    entries = []
    for info in zf.infolist():
        if info.is_dir():
            continue
        name = _safe_upload_name(_zip_name(info))
        if name is None or not name.lower().endswith(DOC_EXTS):
            continue
        entries.append(info)
    return entries


class _BatchLimitError(ValueError):
    """The combined document count or unpacked size exceeds a batch limit."""


def _prepare_batch(tmp_dir: str, *, unpack_for: str = None) -> int:
    """Count loose and archived documents. In the worker, also unpack them."""
    inputs = [p for p in Path(tmp_dir).iterdir() if p.is_file()]
    loose = [p for p in inputs if p.suffix.lower() in DOC_EXTS]
    archives = sorted(p for p in inputs if p.suffix.lower() == '.zip')
    count = len(loose)
    size = sum(p.stat().st_size for p in loose)

    def check_limits():
        if count > ZIP_MAX_FILES:
            raise _BatchLimitError(f'В партии больше {ZIP_MAX_FILES} работ')
        if size > ZIP_MAX_TOTAL:
            limit = _mb_text(ZIP_MAX_TOTAL // (1024 * 1024))
            raise _BatchLimitError(f'Объём работ после распаковки превышает {limit}')

    check_limits()
    for k, archive in enumerate(archives):
        with zipfile.ZipFile(archive) as zf:
            entries = _doc_entries(zf)
            count += len(entries)
            size += sum(info.file_size for info in entries)
            check_limits()
            if unpack_for is None:
                continue
            for i, info in enumerate(entries, 1):
                name = _safe_upload_name(_zip_name(info))
                target = Path(tmp_dir) / _unique_name(tmp_dir, name)
                with zf.open(info) as src, target.open('xb') as out:
                    shutil.copyfileobj(src, out, 256 * 1024)
                _tick(unpack_for, 0, 2, round((k + i / len(entries)) * 100),
                      len(archives) * 100, f'Распаковка {archive.name[:50]}: {i} из {len(entries)}…')
        archive.unlink()
    return count


def _parse_use_memory(raw) -> bool:
    """Form field `use_memory`: absent (legacy clients) means True."""
    if raw is None:
        return True
    return raw.strip().lower() not in ('0', 'false', 'no', 'off')


def _with_upload(view):
    """Serialize part, finish and cancel for one owner's upload."""
    @wraps(view)
    def guarded():
        uid = request.form.get('upload_id')
        missing = 'Загрузка не найдена или устарела – начните заново'
        with uploads_lock:
            slot = uploads.get(uid)
        if slot is None:
            return jsonify({'error': missing}), 404
        if slot['owner'] != g.user['login']:
            return jsonify({'error': 'Загрузка принадлежит другой учётной записи'}), 403
        with slot['lock']:
            # A previous request may have closed or expired it while we waited.
            with uploads_lock:
                if uploads.get(uid) is not slot:
                    return jsonify({'error': missing}), 404
            slot['at'] = time.monotonic()
            return view(uid, slot)
    return guarded


def _sweep_uploads():
    """Remove expired slots. An in-flight part keeps its directory until it finishes."""
    now = time.monotonic()
    stale = []
    with uploads_lock:
        for uid, slot in list(uploads.items()):
            if not slot['lock'].acquire(blocking=False):
                continue
            try:
                if now - slot['at'] > UPLOAD_TTL:
                    stale.append(uploads.pop(uid))
            finally:
                slot['lock'].release()
    for slot in stale:
        shutil.rmtree(slot['dir'], ignore_errors=True)


def _uploaded_size(file):
    # Werkzeug spools multipart files into seekable streams before dispatch.
    size = file.stream.seek(0, os.SEEK_END)
    file.stream.seek(0)
    return size


def _upload_limit_message():
    return f'Объём партии больше допустимых {UPLOAD_MAX_MB} МБ'


def _start_job(uploaded, threshold: float | None, owner, **options):
    """Принять файлы одним запросом и запустить проверку.

    Лимит партии считается по принятым файлам без заголовков multipart.
    """
    if not uploaded or all(f.filename == '' for f in uploaded):
        return None, 'Файлы не выбраны', 400

    tmp_dir = tempfile.mkdtemp(prefix=TMP_PREFIX_JOB, dir=TMP_ROOT)
    total = 0
    try:
        for f in uploaded:
            name = _safe_upload_name(f.filename)
            if name is None:
                continue
            total += _uploaded_size(f)
            if total > UPLOAD_MAX_TOTAL:
                shutil.rmtree(tmp_dir, ignore_errors=True)
                return None, _upload_limit_message(), 413
            # Имя разводится, а не перезаписывается: два файла с одинаковым
            # basename – это две разные работы, а не одна.
            f.save(os.path.join(tmp_dir, _unique_name(tmp_dir, name)))
    except Exception as e:
        shutil.rmtree(tmp_dir, ignore_errors=True)
        return None, f'Ошибка при загрузке: {e}', 500

    return _launch(tmp_dir, threshold, owner, **options)


def _launch(tmp_dir: str, threshold: float | None, owner, enabled_checks=None,
            use_memory=True, weights=None, scale=grading.DEFAULT_SCALE, *,
            standard=STANDARD, document_type='generic', long_term=False, save_memory=None,
            section_id='', comparison_scope=None):
    """Пересчитать принятые файлы и запустить поток проверки.

    enabled_checks: list of GOST check codes to evaluate, or None for all.
    threshold: None for a GOST-only check. Zero is a valid comparison threshold.
    use_memory: when False, skip comparison against stored fingerprints.
    save_memory: independently controls adding this batch to the archive.
    weights/scale: «процент использования» каждого критерия и шкала оценки.
    Захватываются в момент запуска – оценка не должна меняться задним числом.

    Returns (job_id, error_message, http_status). On success error_message is
    None; on failure job_id is None.

    Запрос завершается сразу после подсчёта работ: распаковка архива идёт уже в
    фоновом потоке. Иначе на большой партии браузер минутами ждал ответа, не
    зная ни числа работ, ни того, что происходит.
    """
    from checker.memory_store import references_job

    try:
        expected = _prepare_batch(tmp_dir)
    except _BatchLimitError as e:
        shutil.rmtree(tmp_dir, ignore_errors=True)
        return None, str(e), 413
    except zipfile.BadZipFile:
        shutil.rmtree(tmp_dir, ignore_errors=True)
        return None, 'Архив повреждён или это не ZIP', 400
    except Exception as e:
        shutil.rmtree(tmp_dir, ignore_errors=True)
        return None, f'Ошибка при загрузке: {e}', 500

    if not expected:
        shutil.rmtree(tmp_dir, ignore_errors=True)
        return None, 'Работы не найдены в загруженных данных ' \
                     '(принимаются PDF, DOCX, ODT, DOC)', 400

    if comparison_scope is None:
        comparison_scope = 'section' if section_id else 'all'
    if (comparison_scope not in ('section', 'course', 'all', 'batch')
            or (not section_id and comparison_scope in ('section', 'course'))):
        shutil.rmtree(tmp_dir, ignore_errors=True)
        return None, 'Неизвестная область поиска или не выбран раздел.', 400
    if threshold is None or not use_memory:
        comparison_scope = 'batch'
    use_memory = comparison_scope != 'batch'
    administrative = standard == gost_7097.STANDARD
    label = (gost_7097.standard_label(document_type, long_term) if administrative
             else f'ГОСТ {standard}')
    job = {
        'status':     'processing',
        'progress':   0,
        'step':       f'Файлы приняты: {expected} шт. Подготовка…',
        'total':      expected,
        'done_files': 0,
        'mode':       'gost_only' if threshold is None else 'full',
        'use_memory': threshold is not None and use_memory,
        'comparison_scope': comparison_scope if threshold is not None else None,
        'standard':   standard,
        'standard_label': label,
        'document_type': document_type if administrative else None,
        'long_term':  long_term,
        'save_memory': not administrative if save_memory is None else save_memory,
        'text_pairs': None if threshold is None else 0,
        'img_pairs':  None if threshold is None else 0,
        'created_at': datetime.now().strftime('%d.%m.%Y %H:%M'),
        'beat':       time.time(),
        'owner':      owner['login'],
        'owner_fio':  owner.get('fio', owner['login']),
        'threshold':  grading.as_percent(threshold) if threshold is not None else None,
        'summary':    None,
        'error':      None,
    }
    try:
        with jobs_lock:
            # A section may have been removed while the browser sent the files.
            # Never silently widen a requested comparison to the whole archive.
            if section_id:
                access = sections.Access(owner['login'])
                if section_id not in access.catalog:
                    shutil.rmtree(tmp_dir, ignore_errors=True)
                    return None, 'Раздел не найден. Выберите другой раздел.', 400
                job.update(section_id=section_id, section_at_run=access.label(section_id))
            for _ in range(8):
                job_id = uuid.uuid4().hex[:5]
                if (job_id in jobs or (REPORTS_DIR / f'{job_id}.html').exists()
                        or references_job(job_id)):
                    continue
                if job_store.create(job_id, job):
                    break
            else:
                raise RuntimeError('Не удалось выделить номер проверки')
            jobs[job_id] = job
            try:
                threading.Thread(
                    target=_process_job,
                    args=(job_id, tmp_dir, threshold, owner['login'],
                          enabled_checks, use_memory, weights or {},
                          grading.clean_scale(scale)),
                    daemon=True,
                ).start()
            except Exception:
                del jobs[job_id]
                job_store.delete(job_id)
                raise
    except Exception as exc:
        shutil.rmtree(tmp_dir, ignore_errors=True)
        return None, _error_text(exc, 'Запуск проверки'), 500

    return job_id, None, 200


def _job_status(job_id: str):
    job = _find_job(job_id)
    if job is None:
        abort(404)
    if not _may_view(job, g.user):
        return _deny('Эта проверка принадлежит другому преподавателю.')
    _section_labels([job], job.get('owner'))
    return jsonify(job)


def _job_report(job_id: str, *, pdf=False):
    # Authorize and open the same revision. A concurrent restore can move the
    # path after this point, but cannot change the open file descriptor.
    with jobs_lock:
        job = _find_job(job_id, _locked=True)
        if job is None:
            abort(404)
        if not _may_view(job, g.user):
            return _deny('Эта проверка принадлежит другому преподавателю.')
        report_path = REPORTS_DIR / f'{job_id}.html'
        if job.get('status', 'done') != 'done' or not report_path.is_file():
            abort(404)
        supplement = b'' if pdf else archived_report_controls(report_path)
        file = report_path.open('rb')
    try:
        if expected := job.get('report_sha256'):
            if hashlib.file_digest(file, 'sha256').hexdigest() != expected:
                abort(409, description='HTML-отчёт не соответствует сохранённой проверке.')
            file.seek(0)
        if pdf:
            with file:
                if not WEASYPRINT_OK:
                    return jsonify({'error': 'WeasyPrint не установлен на сервере'}), 501
                html_content = file.read().decode('utf-8')
            return _render_pdf(job_id, html_content)
        if not supplement:
            response = send_file(file, mimetype='text/html')
        else:
            def expanded_report():
                with file:
                    yield from iter(lambda: file.read(64 * 1024), b'')
                yield supplement

            response = app.response_class(expanded_report(), mimetype='text/html')
            response.call_on_close(file.close)
    except BaseException:
        file.close()
        raise
    response.headers['Content-Security-Policy'] = REPORT_CSP
    return response


def _job_export(job_id: str):
    """Convert the saved HTML report to PDF via WeasyPrint and return it."""
    return _job_report(job_id, pdf=True)


def _render_pdf(job_id, html_content):
    pdf_bytes = WeasyHTML(
        string=html_content,
        base_url=str(REPORTS_DIR.absolute()),
        url_fetcher=pdf_resource_fetcher(),
    ).write_pdf()

    return send_file(
        io.BytesIO(pdf_bytes),
        mimetype='application/pdf',
        as_attachment=True,
        download_name=f'report_{job_id}.pdf',
    )


def _clear_jobs(owner, scope: str):
    """Delete one owner's data, or all data after separate authorization."""
    from checker.memory_store import clear_store
    # Keep launches and worker updates outside the whole destructive window.
    # `_launch()` registers a job under the same lock, so a new check either
    # exists before this check and blocks clearing, or starts after it finishes.
    with jobs_lock:
        records = job_store.load_all(owner)
        processing = _processing_job_ids_locked(owner, records)
        if processing:
            return jsonify({
                'error': 'Нельзя очистить данные, пока выполняются проверки. '
                         'Дождитесь завершения или остановите их.',
                'processing': len(processing),
            }), 409
        with _report_transaction() as directory:
            _stage_deleted_reports(directory, records)
            ids = job_store.clear(owner)
            cleared_store = clear_store(owner)
        for jid in ids:
            jobs.pop(jid, None)
    return jsonify({'ok': True, 'scope': scope, 'cleared': len(ids),
                    'cleared_store': cleared_store})


def _clear_own():
    if not accounts.can(g.user, 'delete_own'):
        return _deny('Нет права удалять свои проверки.')
    return _clear_jobs(g.user['login'], 'own')


def _clear_everything(confirm_login: str):
    if (g.user.get('role') != 'admin'
            or not accounts.can(g.user, 'delete_all')):
        return _deny('Глобальная очистка доступна только администратору '
                     'с правом удалять данные всех преподавателей.')
    if not _login_confirmation_matches(g.user, confirm_login):
        return jsonify({'error': 'Для глобальной очистки введите свой логин '
                                 'точно так, как он указан в профиле.'}), 400
    return _clear_jobs(None, 'all')


def _confirmation_login() -> str:
    data = request.get_json(silent=True)
    if isinstance(data, dict) and 'confirm_login' in data:
        return data.get('confirm_login', '')
    return request.form.get('confirm_login', '')


def _cancel_job(job_id: str):
    """Остановить идущую проверку по просьбе владельца.

    Отметка ставится в память процесса: поток проверки видит её в ближайшей
    точке остановки (см. _tick) и сворачивается сам. Убить поток снаружи нечем,
    да и не нужно – отпущенный по-хорошему, он успевает стереть временный
    каталог с принятыми файлами.
    """
    job = _find_job(job_id)
    if job is None:
        abort(404)
    if not _owns_job(job, g.user):
        return _deny('Эта проверка принадлежит другому преподавателю.')
    if job.get('status') != 'processing':
        return jsonify({'error': 'Проверка уже завершена – прерывать нечего.'}), 409

    with jobs_lock:
        live = jobs.get(job_id)
        if live is None:
            return jsonify({'error': 'Проверка уже завершилась или выполняется '
                                      'в другом процессе сервера.'}), 409
        if live.get('status') != 'processing':
            return jsonify({'error': 'Проверка уже завершена – прерывать нечего.'}), 409
        if not _owns_job(live, g.user):
            return _deny('Эта проверка принадлежит другому преподавателю.')
        live['_cancel'] = True
        live['step'] = 'Останавливаем проверку…'
    return jsonify({'ok': True})


def _remove_jobs_locked(ids):
    """Remove only history and HTML, preserving the independent fingerprint base."""
    with _report_transaction() as directory:
        records = {jid: job_store.get(jid) for jid in ids}
        _stage_deleted_reports(directory, records)
        for jid in ids:
            if not job_store.delete(jid):
                raise RuntimeError(f'Проверка {jid} не найдена при удалении')
    for jid in ids:
        jobs.pop(jid, None)


def _delete_job(job_id: str):
    """Delete a single check from history: in-memory state, stored record and
    the saved HTML report. Fingerprints in the student base are kept – they are
    managed separately via /memory."""
    with jobs_lock:
        job = _find_job(job_id, _locked=True)
        if job is None:
            abort(404)
        if not _may_delete(job, g.user):
            return _deny('Нет права удалять эту проверку.')
        if job.get('status') == 'processing':
            return jsonify({'error': 'Проверка ещё выполняется – дождитесь '
                                     'завершения или ошибки.'}), 409
        _remove_jobs_locked([job_id])
    return jsonify({'ok': True})


def _memory_summary():
    return jsonify(_base_entries())


def _memory_delete(key: str):
    from checker.memory_store import load_store, delete_entry
    if not key:
        return jsonify({'error': 'Ключ не указан'}), 400
    if not accounts.can(g.user, 'manage_base'):
        return _deny('Нет права удалять записи из базы отпечатков.')
    entry = load_store().get(key)
    if entry is None:
        abort(404)
    # Общая группа и see_all дают чтение, но не изменение. Чужую запись может
    # удалить только администратор с отдельным глобальным правом.
    if entry.get('owner', '') != g.user['login']:
        if (g.user.get('role') != 'admin'
                or not accounts.can(g.user, 'delete_all')):
            return _deny('Эта запись принадлежит другому преподавателю.')
    if not delete_entry(key):
        abort(404)
    return jsonify({'ok': True})


# ─────────────────────────  UI actions  ─────────────────────────

@app.route('/upload', methods=['POST'])
@permission_required('run_checks')
def upload():
    job_id, error, status_code = _start_job(
        request.files.getlist('files'), owner=g.user, **_check_options(request.form))
    if error:
        return jsonify({'error': error}), status_code
    return jsonify({'job_id': job_id})


@app.route('/upload/start', methods=['POST'])
@permission_required('run_checks')
def upload_start():
    """Открыть частичную загрузку.

    Партия за курс – это гигабайты, одним запросом столько не проходит:
    упирается в лимит nginx и в таймаут. Браузер берёт отсюда номер загрузки и
    досылает файлы кусками.
    """
    _sweep_uploads()
    with uploads_lock:
        upload_id = uuid.uuid4().hex[:16]
        while upload_id in uploads:
            upload_id = uuid.uuid4().hex[:16]
        uploads[upload_id] = {
            'dir':   tempfile.mkdtemp(prefix=TMP_PREFIX_UPLOAD, dir=TMP_ROOT),
            'owner': g.user['login'],
            'bytes': 0,
            'lock':  threading.Lock(),
            'at':    time.monotonic(),
            # ключ файла в партии → имя, под которым он лёг на диск
            'files': {},
        }
    return jsonify({
        'upload_id':  upload_id,
        'chunk_size': UPLOAD_CHUNK,
        'max_bytes':  UPLOAD_MAX_TOTAL,
    })


@app.route('/upload/part', methods=['POST'])
@permission_required('run_checks')
@_with_upload
def upload_part(upload_id, slot):
    """Принять диапазон байтов, сверив ранее записанную часть при повторе."""
    name = _safe_upload_name(request.form.get('name'))
    if name is None:
        return jsonify({'error': f'Принимаются {UPLOAD_EXTS_TEXT}'}), 400
    chunk = request.files.get('chunk')
    if chunk is None:
        return jsonify({'error': 'Кусок файла не передан'}), 400

    # Номер файла в партии присылает браузер: по одному имени два файла не
    # различить, и раньше второй «отчет.pdf» попадал в ветку «повтор после
    # обрыва» – сервер отвечал успехом, а работа терялась. Старые клиенты и
    # прямые вызовы номера не шлют: для них ключ – по-прежнему имя.
    key = (request.form.get('idx') or '').strip() or name
    stored = slot['files'].get(key)
    new_file = stored is None
    if new_file:
        stored = _unique_name(slot['dir'], name)
    dest = Path(slot['dir']) / stored
    have = 0 if new_file else dest.stat().st_size
    try:
        offset = int(request.form.get('offset', have))
        if offset < 0:
            raise ValueError
    except ValueError:
        return jsonify({'error': 'Некорректное смещение куска'}), 400
    if offset > have:
        return jsonify({'error': 'Кусок пришёл не по порядку – начните заново',
                        'have': have}), 409

    size = _uploaded_size(chunk)
    overlap = min(size, have - offset)
    added = size - overlap
    if slot['bytes'] + added > UPLOAD_MAX_TOTAL:
        return jsonify({'error': _upload_limit_message()}), 413

    try:
        with dest.open('x+b' if new_file else 'r+b') as out:
            out.seek(offset)
            remaining = overlap
            while remaining:
                block = min(remaining, 256 * 1024)
                if out.read(block) != chunk.stream.read(block):
                    return jsonify({'error': 'Повторный кусок отличается от записанного',
                                    'have': have}), 409
                remaining -= block
            if added:
                shutil.copyfileobj(chunk.stream, out, 256 * 1024)
        if added and dest.stat().st_size != have + added:
            raise OSError('Неполная запись куска')
    except OSError:
        # Even an error on close can follow a partial write. Restore the last
        # committed length before another request can append or finish.
        try:
            if new_file:
                dest.unlink(missing_ok=True)
            else:
                os.truncate(dest, have)
        except OSError:
            with uploads_lock:
                uploads.pop(upload_id)
            shutil.rmtree(slot['dir'], ignore_errors=True)
        return jsonify({'error': 'Не удалось записать кусок загрузки'}), 500

    slot['files'][key] = stored
    slot['bytes'] += added
    slot['at'] = time.monotonic()
    return jsonify({'ok': True, 'bytes': slot['bytes'], 'repeat': not new_file and not added})


@app.route('/upload/finish', methods=['POST'])
@permission_required('run_checks')
@_with_upload
def upload_finish(upload_id, slot):
    """Закрыть загрузку и запустить проверку по собранным файлам."""
    options = _check_options(request.form)
    with uploads_lock:
        del uploads[upload_id]
    job_id, error, status_code = _launch(slot['dir'], owner=g.user, **options)
    if error:
        return jsonify({'error': error}), status_code
    return jsonify({'job_id': job_id})


@app.route('/upload/cancel', methods=['POST'])
@permission_required('run_checks')
@_with_upload
def upload_cancel(upload_id, slot):
    """Отменить загрузку – вкладку закрыли или связь оборвалась."""
    with uploads_lock:
        del uploads[upload_id]
    shutil.rmtree(slot['dir'], ignore_errors=True)
    return jsonify({'ok': True})


@app.route('/status/<job_id>')
@login_required
def status(job_id):
    return _job_status(job_id)


@app.route('/report/<job_id>')
@login_required
def report(job_id):
    return _job_report(job_id)


@app.route('/export/<job_id>')
@login_required
def export_pdf(job_id):
    return _job_export(job_id)


@app.route('/jobs/clear', methods=['POST'])
@permission_required('delete_own')
def clear_jobs():
    return _clear_own()


@app.route('/jobs/clear/all', methods=['POST'])
@admin_required
def clear_all_jobs():
    return _clear_everything(_confirmation_login())


@app.route('/jobs/<job_id>/delete', methods=['POST'])
@login_required
def delete_job(job_id):
    return _delete_job(job_id)


@app.route('/jobs/<job_id>/cancel', methods=['POST'])
@login_required
def cancel_job(job_id):
    return _cancel_job(job_id)


@app.route('/memory')
@login_required
def memory_list():
    return _memory_summary()


@app.route('/memory/delete', methods=['POST'])
@login_required
def memory_delete():
    data = request.get_json(silent=True) or {}
    return _memory_delete(data.get('key', ''))


@app.route('/jobs')
@login_required
def list_jobs():
    return _list_jobs()


@app.route('/jobs/active')
@login_required
def list_active_jobs():
    """Незаконченные проверки этой учётной записи, новые сверху.

    Нужны странице «Новая проверка»: её открывают заново – перезагрузили,
    вернулись с другой вкладки – и она должна снова показать идущую проверку,
    а не пустую форму. Чужие сюда не попадают даже у записи с правом видеть
    всё: это «мои идущие», а не «все идущие».
    """
    mine = [dict(job_id=jid, **data)
            for jid, data in _all_jobs(g.user).items()
            if data.get('status') == 'processing'
            and data.get('owner', '') == g.user['login']]
    mine.sort(key=lambda data: (job_store.parse_created_at(
        data.get('created_at')) or datetime.min), reverse=True)
    _section_labels(mine, g.user['login'])
    return jsonify(mine)


# ─────────────────────────  Account management  ─────────────────────────

def _must_change(form) -> bool:
    """Требовать ли смену пароля при первом входе.

    Настройка «Требовать смену пароля при первом входе» – нижняя граница:
    администратор может её ужесточить для отдельной записи, но не ослабить.
    Раньше настройка сохранялась и не читалась никем, то есть не делала ничего.
    """
    return (form.get('must_change') == 'on'
            or bool(accounts.get_settings().get('pw_require_change_first')))


@app.route('/admin/users/create', methods=['POST'])
@admin_required
def user_create():
    """Учётная запись заводится сразу с рабочим паролем: администратор
    задаёт его вместе с ФИО и передаёт лично. Временных паролей нет – не
    остаётся окна, когда в систему можно войти по строке из общей переписки."""
    form = request.form
    login_name = form.get('login', '').strip().lower()
    fio = form.get('fio', '').strip()
    password = form.get('password', '')
    repeat = form.get('repeat', '')

    if not login_name or not fio:
        flash('Укажите логин и ФИО')
    elif not re.fullmatch(r'[a-z0-9._-]{3,32}', login_name):
        flash('Логин: латиница, цифры, точка, дефис и подчёркивание, 3–32 символа')
    elif accounts.get_user(login_name) is not None:
        flash(f'Логин {login_name} уже занят')
    elif password != repeat:
        flash('Пароль и повтор не совпадают')
    elif accounts.password_problem(password):
        flash(accounts.password_problem(password))
    else:
        try:
            accounts.create_user(
                login=login_name, fio=fio, password=password,
                role=form.get('role', 'teacher'), email=form.get('email', '').strip(),
                must_change=_must_change(form))
        except accounts.LoginUnavailable as exc:
            flash(str(exc))
        else:
            flash(f'Учётная запись {login_name} создана – сообщите пароль лично.')
    return redirect(url_for('admin_users'))


@app.route('/admin/users/<login_name>/perms', methods=['POST'])
@admin_required
def user_perms(login_name):
    user = accounts.get_user(login_name)
    if user is None:
        abort(404)
    role = request.form.get('role', user['role'])
    if user['login'] == g.user['login'] and role != 'admin':
        flash('Нельзя снять с себя роль администратора')
        return redirect(url_for('admin_users'))
    perms = {flag: request.form.get(f'perm_{flag}') == 'on'
             for flag, _ in accounts.PERMISSIONS}
    if role != 'admin':
        perms['delete_all'] = False
    if not accounts.set_permissions(login_name, role, perms):
        abort(404)
    flash(f'Права обновлены: {user["fio"]}')
    return redirect(url_for('admin_users'))


@app.route('/admin/users/<login_name>/password', methods=['POST'])
@admin_required
def user_reset_password(login_name):
    """Новый пароль задаёт администратор – тем же способом, что и при
    создании записи."""
    user = accounts.get_user(login_name)
    if user is None:
        abort(404)
    password = request.form.get('password', '')
    problem = (accounts.password_problem(password)
               or ('Пароль и повтор не совпадают'
                   if password != request.form.get('repeat', '') else ''))
    if problem:
        flash(f'{user["fio"]}: {problem}')
    else:
        if not accounts.set_password(login_name, password,
                                     must_change=_must_change(request.form)):
            abort(404)
        flash(f'Пароль для {user["fio"]} изменён – сообщите его лично.')
    return redirect(url_for('admin_users'))


@app.route('/admin/users/<login_name>/state', methods=['POST'])
@admin_required
def user_state(login_name):
    user = accounts.get_user(login_name)
    if user is None:
        abort(404)
    if user['login'] == g.user['login']:
        flash('Нельзя заблокировать собственную учётную запись')
        return redirect(url_for('admin_users'))
    blocking = accounts.toggle_blocked(login_name)
    if blocking is None:
        abort(404)
    flash(f'{user["fio"]}: {"заблокирован" if blocking else "разблокирован"}')
    return redirect(url_for('admin_users'))


@app.route('/admin/users/<login_name>/apikey', methods=['POST'])
@admin_required
def user_apikey(login_name):
    user = accounts.get_user(login_name)
    if user is None:
        abort(404)
    key = accounts.issue_api_key(login_name)
    if not key:
        abort(404)
    flash(f'Ключ API для {user["fio"]}: {key} – сохраните, второй раз он не покажется')
    return redirect(url_for('admin_users'))


@app.route('/admin/users/<login_name>/delete', methods=['POST'])
@admin_required
def user_delete(login_name):
    if login_name == g.user['login']:
        flash('Нельзя удалить собственную учётную запись')
        return redirect(url_for('admin_users'))
    with jobs_lock, sqlmigrate.transaction():
        if accounts.delete_user(login_name):
            affected = {t['team_id'] for t in teams.teams_of(login_name)}
            if affected:
                ids = {sid for sid, row in sections.load().items() if row['team_id'] in affected}
                _unfile_sections_locked(ids, {login_name})
                teams.drop_member(login_name)
            flash('Учётная запись удалена. Логин закреплён за её архивом.')
    return redirect(url_for('admin_users'))


# ─────────────────────────  Teacher groups  ─────────────────────────

def _team_fields(default_sharing):
    known = set(accounts.load_users())
    members = list(dict.fromkeys(lg for lg in request.form.getlist('members') if lg in known))
    managers = [lg for lg in members if lg in request.form.getlist('managers')]
    sharing = request.form.get('sharing', default_sharing)
    if sharing not in ('sections', 'all'):
        abort(400, description='Неизвестный режим обмена отпечатками.')
    return dict(members=members, managers=managers, sharing=sharing)


def _team_sections(team_id):
    return {sid for sid, row in sections.load().items() if row['team_id'] == team_id}


@app.get('/admin/teams/search')
@admin_required
def team_search():
    """Return a short list of display names for the membership picker."""
    def normalize(text):
        return text.casefold().replace('ё', 'е')

    terms = normalize(request.args.get('q', '').strip()[:120]).split()
    matches = []
    if terms:
        for login, user in accounts.load_users().items():
            fio = user.get('fio') or login
            text = normalize(f'{fio} {login}')
            if all(word in text for word in terms):
                matches.append({'login': login, 'fio': fio})
        matches.sort(key=lambda u: (normalize(u['login']) != terms[0],
                                    normalize(u['fio']), u['login']))
    response = jsonify(users=matches[:10], more=len(matches) > 10)
    response.headers['Cache-Control'] = 'no-store'
    return response


@app.route('/admin/teams')
@admin_required
def admin_teams():
    """Группы преподавателей: общая база отпечатков на несколько записей."""
    users = accounts.load_users()

    from checker.memory_store import load_store
    prints_by_owner = {}
    prints_by_team = {}
    catalog = sections.load()
    for entry in load_store().values():
        login = entry.get('owner', '')
        prints_by_owner[login] = prints_by_owner.get(login, 0) + 1
        tid = catalog.get(entry.get('section_id'), {}).get('team_id')
        if tid:
            prints_by_team[tid] = prints_by_team.get(tid, 0) + 1

    rows = sorted(teams.load_teams().values(), key=lambda t: t.get('name', ''))
    for team in rows:
        members = team.get('members') or []
        team['member_list'] = [
            {'login': lg, 'fio': users.get(lg, {}).get('fio') or lg,
             'prints': prints_by_owner.get(lg, 0)} for lg in members]
        team['prints'] = (sum(prints_by_owner.get(lg, 0) for lg in members)
                          if team['sharing'] == 'all' else prints_by_team.get(team['team_id'], 0))
        team['courses'] = sorted(row['name'] for row in catalog.values()
                                 if row['team_id'] == team['team_id'] and not row['parent_id'])

    return render_template('teams.html', page='teams', teams=rows)


@app.route('/admin/teams/create', methods=['POST'])
@admin_required
def team_create():
    name = request.form.get('name', '').strip()
    if not name:
        flash('Укажите название группы')
    else:
        with jobs_lock:
            team = teams.create_team(name, **_team_fields('sections'))
        flash(f'Группа «{team["name"]}» создана. '
              f'Участников: {len(team["members"])}.')
    return redirect(url_for('admin_teams'))


@app.route('/admin/teams/<team_id>/save', methods=['POST'])
@admin_required
def team_save(team_id):
    name = request.form.get('name', '').strip()
    if not name:
        flash('Название группы не может быть пустым')
        return redirect(url_for('admin_teams'))
    with jobs_lock, sqlmigrate.transaction():
        team = teams.get_team(team_id)
        if team is None:
            abort(404)
        changes = _team_fields(team['sharing'])
        leaving = set(team['members']) - set(changes['members'])
        if leaving:
            _unfile_sections_locked(_team_sections(team_id), leaving)
        team.update(name=name[:teams.NAME_MAX], **changes)
        teams.save_team(team)
    flash(f'Группа «{team["name"]}» сохранена. '
          f'Участников: {len(team["members"])}.')
    return redirect(url_for('admin_teams'))


@app.route('/admin/teams/<team_id>/delete', methods=['POST'])
@admin_required
def team_delete(team_id):
    with jobs_lock, sqlmigrate.transaction():
        team = teams.get_team(team_id)
        if team is None:
            abort(404)
        ids = _team_sections(team_id)
        _unfile_sections_locked(ids)
        for sid in ids:
            sections.delete(sid)
        teams.delete_team(team_id)
    flash(f'Группа «{team.get("name", "")}» распущена. '
          f'Отпечатки участников остались у их владельцев.')
    return redirect(url_for('admin_teams'))


# ─────────────────────────  Processing  ─────────────────────────

SAVE_EVERY = 1.0    # как часто состояние уходит в хранилище, секунд
TICK_EVERY = 0.4    # как часто пересчитывается процент внутри этапа, секунд


class JobCancelled(Exception):
    """Проверку прервал преподаватель – это не сбой, а решение."""


_CANCELLED_STEP = ('Проверка прервана преподавателем. Отчёт и отпечатки '
                   'не сохранены.')


def _update(job_id: str, _force: bool = False, **kwargs):
    """Обновить состояние проверки.

    В памяти пишем всегда – страница берёт статус оттуда. На диск (или в
    PostgreSQL) сбрасываем не чаще раза в секунду: на партии из сотни отчётов
    прогресс меняется сотни раз, и писать файл проверки на каждый шаг дороже
    самой проверки. Смена статуса сохраняется немедленно – по ней восстанавливают
    историю после перезапуска.
    """
    with jobs_lock:
        job = jobs.get(job_id)
        if job is not None:
            if job.get('_cancel'):
                if kwargs.get('status') == 'error':
                    kwargs = {'status': 'cancelled', 'step': _CANCELLED_STEP}
                elif 'status' not in kwargs and not _force:
                    raise JobCancelled
            job.update(kwargs)
            now = time.monotonic()
            if (_force or 'status' in kwargs
                    or now - job.get('_saved_at', 0.0) >= SAVE_EVERY):
                job['_saved_at'] = now
                # Отметка «проверка жива»: по ней отличают идущую проверку от
                # брошенной вместе с умершим процессом (см. _mark_if_stale).
                job['beat'] = time.time()
                # Save under the same lock used by bulk clear. Otherwise a
                # delayed snapshot could be written after clear and resurrect
                # a job that the operation had just removed.
                job_store.save(job_id, _public_job(job))


def _stop_point(job_id: str):
    """Прерваться, если преподаватель попросил остановить проверку.

    Ставится между этапами – там, где _tick не вызывается и до следующего
    сообщения о ходе могут пройти минуты.
    """
    with jobs_lock:
        if (jobs.get(job_id) or {}).get('_cancel'):
            raise JobCancelled


def _tick(job_id: str, lo: int, hi: int, done: int, total: int, step: str):
    """Процент внутри длинного этапа: lo…hi пропорционально done/total.

    Без этого полоса замирает на одном значении на всё время сравнения пар –
    на большой партии это минуты, и проверка выглядит зависшей.

    Здесь же точка остановки внутри длинных циклов: отметку об отмене смотрим
    на каждом шаге, не считаясь с троттлингом, иначе «Прервать» отзывалось бы
    через полсекунды после нажатия только по случайности.
    """
    now = time.monotonic()
    with jobs_lock:
        job = jobs.get(job_id)
        if job is None:
            return
        if job.get('_cancel'):
            raise JobCancelled
        if done < total and now - job.get('_ticked_at', 0.0) < TICK_EVERY:
            return
        job['_ticked_at'] = now
    share = done / total if total else 1.0
    _update(job_id, progress=int(lo + (hi - lo) * min(share, 1.0)), step=step)


def _beat(job_id: str, stop: threading.Event):
    """Отмечать в хранилище, что проверка ещё идёт.

    Между шагами бывают долгие паузы – сборка отчёта на сотне работ занимает
    минуты и не обновляет ни процент, ни надпись. Без отметки такую проверку
    сочли бы брошенной и погасили ошибкой.
    """
    while not stop.wait(JOB_BEAT_EVERY):
        _update(job_id, _force=True)


def _collect_docs(job_id: str, tmp_dir: str) -> tuple:
    """Распаковать архивы, привести DOCX/ODT/DOC к PDF и собрать список работ.

    Возвращает (пути к PDF, {путь: имя загруженного файла}, [(путь, причина)]).

    Имена нужны отдельно: после конвертации работа лежит под своим именем с
    расширением .pdf, а в отчёте и в ведомости должно стоять «Иванов.docx».
    Третьим списком идут работы, которые прочитать не удалось, – они попадают
    в отчёт карточкой с ошибкой и не пропадают из ведомости молча.

    Живёт в потоке проверки, а не в обработчике запроса: на архиве в сотни
    работ распаковка и конвертация занимают минуты, и всё это время браузер не
    получал бы даже номера проверки.
    """
    _prepare_batch(tmp_dir, unpack_for=job_id)

    # Список составляется до конвертации: её результаты ложатся сюда же, и
    # обход после неё вернул бы каждый переведённый документ вторым разом.
    found = sorted((p for p in Path(tmp_dir).rglob('*')
                    if p.is_file() and p.suffix.lower() in DOC_EXTS),
                   key=lambda p: p.name.lower())
    origins = {str(p): p.name for p in found}
    ready   = [p for p in found if p.suffix.lower() == '.pdf']
    sources = [p for p in found if p.suffix.lower() != '.pdf']
    paths   = [str(p) for p in ready]

    if not sources:
        return paths, origins, []

    if not convert.available():
        # Одной строкой на всю партию: иначе о том, что конвертера нет,
        # сообщала бы каждая работа по очереди.
        _update(job_id, step=f'{convert.NO_CONVERTER}. '
                             f'Не принято работ: {len(sources)}')
        return paths, origins, [(str(p), convert.NO_CONVERTER) for p in sources]

    failures = []
    # Имя результата разводим заранее: «Иванов.docx» и «Иванов.pdf» из одной
    # партии иначе дали бы одинаковый путь после конвертации, а путь служит
    # ключом работы в матрицах сравнения и сводке отчёта.
    used = {p.stem for p in ready}
    for i, src in enumerate(sources):
        _tick(job_id, 2, 4, i, len(sources),
              f'Конвертация {i+1} из {len(sources)}: {src.name[:60]}…')
        stem, k = src.stem, 1
        while stem in used:
            k += 1
            stem = f'{src.stem}_{k}'
        used.add(stem)
        try:
            out = convert.to_pdf(str(src), tmp_dir, stem)
        except convert.ConversionError as e:
            failures.append((str(src), str(e)))
            continue
        origins[out] = src.name
        paths.append(out)

    paths.sort(key=lambda p: origins[p].lower())
    return paths, origins, failures


# Сбои, о которых стоит сказать по-человечески: преподаватель видит эту строку
# вместо отчёта, и «[Errno 36] File name too long» ему ничего не объясняет.
_OS_REASON = {
    errno.ENAMETOOLONG: 'слишком длинное имя файла',
    errno.ENOSPC:       'на сервере кончилось место на диске',
    errno.EACCES:       'серверу не хватило прав на временный каталог',
    errno.EMFILE:       'на сервере кончились свободные файловые дескрипторы',
}


def _error_text(exc: Exception, step: str) -> str:
    """Сообщение об обрыве проверки. Подробности остаются в поле error."""
    if isinstance(exc, MemoryError):
        reason = ('серверу не хватило памяти на этой партии – попробуйте '
                  'разделить её на части')
    elif isinstance(exc, OSError) and exc.errno in _OS_REASON:
        reason = _OS_REASON[exc.errno]
    else:
        reason = f'{type(exc).__name__}: {exc}'
    tail = f' Последний шаг: «{step}».' if step else ''
    return f'Проверка прервана: {reason}.{tail}'


def _publish_job(job_id, owner, html, reports, completed):
    """Publish the result and fingerprints as one storage transaction."""
    from checker.memory_store import add_reports

    target = REPORTS_DIR / f'{job_id}.html'
    out = tempfile.NamedTemporaryFile(dir=REPORTS_DIR, suffix='.tmp', delete=False)
    staged = Path(out.name)
    published = False
    try:
        with out:
            content = html.encode('utf-8')
            out.write(content)
            completed['report_sha256'] = hashlib.sha256(content).hexdigest()
            del content
        with jobs_lock:
            job = jobs[job_id]
            if job.get('_cancel'):
                raise JobCancelled
            completed['beat'] = time.time()
            with sqlmigrate.transaction():
                if job.get('save_memory', True):
                    add_reports(reports, job_id, owner, section_id=job.get('section_id', ''))
                job_store.save(job_id, dict(_public_job(job), **completed))
                staged.replace(target)
                published = True
            job.update(completed)
    except BaseException:
        if published:
            target.unlink(missing_ok=True)
        raise
    finally:
        staged.unlink(missing_ok=True)


def _compare_reports(job_id: str, reports: list, historical: list, threshold: float) -> tuple:
    """Compare newly submitted works with each other and the selected archive."""
    _stop_point(job_id)
    n = len(reports)
    pairs_count = n * (n - 1) // 2 + n * len(historical)
    _update(job_id, progress=52, step=f'Анализ текста ({pairs_count} пар, вкл. базу)…')
    batch = reports + historical
    text_plag = check_text_plagiarism(
        batch, threshold=threshold,
        on_progress=lambda done, total: _tick(
            job_id, 52, 75, done, total, f'Анализ текста: {done} из {total} пар…'))
    flagged = len(text_plag['pairs'])
    _update(job_id, progress=75, text_pairs=flagged,
            step=f'Текст: {flagged} подозрительных пар')

    _stop_point(job_id)
    total_imgs = sum(len(r.get('images', [])) for r in reports)
    _update(job_id, progress=76, step=f'Анализ изображений ({total_imgs} шт.)…')
    img_plag = check_image_plagiarism(
        batch, on_progress=lambda done, total: _tick(
            job_id, 76, 88, done, total, f'Анализ изображений: {done} из {total} пар…'))
    _update(job_id, img_pairs=sum(not p.get('ui_review') for p in img_plag['pairs']))
    return text_plag, img_plag


def _process_job(job_id: str, tmp_dir: str, threshold: float | None,
                 owner: str, enabled_checks=None, use_memory=True,
                 weights=None, scale=grading.DEFAULT_SCALE):
    with jobs_lock:
        live_job = jobs[job_id]
    stop_beat = threading.Event()
    try:
        threading.Thread(target=_beat, args=(job_id, stop_beat), daemon=True).start()
        from checker.memory_store import to_virtual_report

        # 0. Unpack what was uploaded and bring every format to PDF.
        pdf_paths, origins, failures = _collect_docs(job_id, tmp_dir)
        n = len(pdf_paths) + len(failures)
        if not n:
            _update(job_id, status='error', progress=0,
                    step='Ошибка: работы не найдены в загруженных данных '
                         '(принимаются PDF, DOCX, ODT, DOC)')
            return
        _update(job_id, progress=4, total=n, step=f'К проверке принято работ: {n}')

        # 1. A full check snapshots the visible base before extracting this batch.
        compare = threshold is not None
        store = {}
        if compare and use_memory:
            with sqlmigrate.transaction(snapshot=True):
                sid = live_job.get('section_id', '')
                scope = live_job.get('comparison_scope')
                store = sections.Access(owner).archive('' if scope == 'all' else sid,
                                                       course=scope == 'course')
            _update(job_id, progress=5, step=f'База загружена: {len(store)} записей')
        elif compare:
            _update(job_id, progress=5, step='Сравнение с базой отключено')

        # 2. Extract
        _stop_point(job_id)
        administrative = live_job.get('standard') == gost_7097.STANDARD
        standard_label = live_job.get('standard_label', f'ГОСТ {STANDARD}')
        reports = []
        extract_end, gost_end = (44, 52) if compare else (70, 88)
        for i, path in enumerate(pdf_paths):
            _tick(job_id, 5, extract_end, i, n,
                  f'Извлечение {i+1} из {n}: {origins.get(path, "")[:60]}…')
            reports.append(extract_report(path, origins.get(path, ''), administrative=administrative))
            _update(job_id, done_files=i + 1)
        # Непрочитанные работы идут дальше наравне с прочитанными: карточка с
        # ошибкой в отчёте нужна ровно затем, чтобы работа не исчезла из
        # ведомости незаметно для преподавателя.
        for path, reason in failures:
            reports.append(extract_report(path, origins.get(path, ''), reason,
                                          administrative=administrative))
        _update(job_id, progress=extract_end, step='Извлечение завершено', done_files=n)

        # Keep failed files in the roster, but never score or compare them.
        saveable = [r for r in reports if not r.get('error')]
        no_text = {r['path'] for r in saveable
                   if not has_comparable_text(normalize_text(r['full_text']))}
        manual_count = 0
        for i, r in enumerate(reports):
            _tick(job_id, extract_end, gost_end, i, n,
                  f'Проверка {standard_label}: {i+1} из {n}…')
            # Для сравнения нужно 30 слов, для проверки короткого письма
            # достаточно извлекаемого текста. Номера на скане не считаем.
            unreadable = r['path'] in no_text
            if administrative:
                unreadable = not gost_7097.has_text(r['full_text'])
                r.update(standard=gost_7097.STANDARD, standard_label=standard_label,
                         format_unreadable=unreadable)
            if r.get('error') or unreadable:
                r['gost_results'] = []
                if not r.get('error'):
                    manual_count += 1
            elif administrative:
                r['gost_results'] = gost_7097.check_gost(
                    r, enabled_checks, live_job['document_type'], live_job['long_term'])
            else:
                r['gost_results'] = check_gost(r, enabled_checks)

        historical = [to_virtual_report(k, v) for k, v in store.items()]
        if compare:
            if use_memory:
                _update(job_id, step=f'Сравниваем с базой: {len(historical)} записей')
            text_plag, img_plag = _compare_reports(job_id, saveable, historical, threshold)
        else:
            text_plag = {'no_text': sorted(no_text)}
            img_plag = {}

        # Publish the report together with any requested fingerprints.
        _stop_point(job_id)
        _update(job_id, progress=88, step='Генерация HTML-отчёта…')
        html = generate_html_report(
            reports, historical, text_plag, img_plag, threshold, job_id=job_id,
            weights=weights, scale=scale, section_label=live_job.get('section_at_run', '')
        )
        archive = live_job.get('save_memory', True)
        _update(job_id, progress=95, step=('Сохранение отпечатков в базу…' if archive
                                          else 'Сохранение отчёта…'))
        failed = n - len(saveable)
        not_read = f' Не удалось прочитать: {failed}.' if failed else ''
        manual = f' Недостаточно текста: {manual_count}.' if manual_count else ''
        saved = (f'сохранено в базу: {len(saveable)}.' if archive
                 else 'сохранение в базу заимствований отключено.')
        completed = dict(
            status='done', progress=100,
            summary=summary_mod.build(reports, historical, text_plag,
                                      img_plag, threshold, weights, scale),
            step=f'Готово! Прочитано {len(saveable)} из {n}, {saved}{not_read}{manual}',
        )
        _publish_job(job_id, owner, html, saveable, completed)

    except JobCancelled:
        _update(job_id, status='cancelled', step=_CANCELLED_STEP)

    except Exception as exc:
        import traceback
        with jobs_lock:
            last_step = (jobs.get(job_id) or {}).get('step', '')
        _update(job_id,
                status='error',
                step=_error_text(exc, last_step),
                error=traceback.format_exc())
    finally:
        stop_beat.set()
        with jobs_lock:
            if jobs.get(job_id) is live_job:
                del jobs[job_id]
        shutil.rmtree(tmp_dir, ignore_errors=True)


# ─────────────────────────  REST API  ─────────────────────────

api = Blueprint('api', __name__, url_prefix='/api/v1')


@app.errorhandler(HTTPException)
def http_error(exc):
    if exc.code == 409 and request.path.startswith('/admin/'):
        return render_template('error.html', code=409, message=exc.description), 409
    if (request.path not in ('/upload', '/upload/finish', '/api/v1')
            and not request.path.startswith('/api/v1/')):
        return exc
    response = exc.get_response()  # Includes Allow for method errors.
    response.set_data(app.json.dumps({'error': exc.description, 'status': exc.code}))
    response.content_type = 'application/json'
    return response


@api.route('/health')
def api_health():
    return jsonify({'ok': True, 'weasyprint': WEASYPRINT_OK, 'db': db.DB_ENABLED})


@api.get('/sections')
@api_auth_required
def api_sections():
    return jsonify(sections.Access(g.user['login']).options())


@api.get('/section-groups')
@api_auth_required
def api_section_groups():
    groups = teams.teams_of(g.user['login'])
    return jsonify([dict(team_id=t['team_id'], name=t['name'], sharing=t['sharing'],
                         can_edit=_can_edit_sections(t)) for t in groups])


def _section_fields():
    body = request.get_json(silent=True) if request.is_json else request.form
    if not isinstance(body, dict):
        abort(400, description='Ожидаются поля раздела.')
    return body


def _editable_sections(section_id=None, team_id=None, parent_id=''):
    access = sections.Access(g.user['login'], manage_groups=g.user['role'] == 'admin')
    if section_id:
        if section_id not in access.catalog:
            abort(404, description='Раздел не найден.')
        original = access.catalog[section_id]['team_id']
        if team_id is not None and team_id != original:
            abort(400, description='При переименовании нельзя изменить группу.')
        team_id = original
    elif team_id is None and isinstance(parent_id, str) and parent_id in access.catalog:
        team_id = access.catalog[parent_id]['team_id']
    if team_id is not None and not isinstance(team_id, str):
        abort(400, description='Некорректная группа.')
    if team_id and team_id not in access.groups:
        abort(404, description='Группа не найдена.')
    if not _can_edit_sections(access.groups.get(team_id)):
        abort(403, description='Нет права управлять этими разделами.')
    return access, team_id or ''


@api.post('/sections')
@api.patch('/sections/<section_id>')
@api_auth_required
@login_required
def api_edit_section(section_id=None):
    form = _section_fields()
    parent = form.get('parent_id', '')
    with jobs_lock:
        access, tid = _editable_sections(section_id, form.get('team_id'), parent)
        try:
            item = sections.edit(access, form.get('name'), parent, section_id, tid)
        except ValueError as exc:
            abort(400, description=str(exc))
    return jsonify(item), 200 if section_id else 201


def _set_section_locked(records, target):
    """Update job locations inside the caller's transaction, keeping reports intact."""
    for jid, record in records.items():
        if jobs.get(jid, {}).get('status') == 'processing':
            abort(409, description='Дождитесь завершения проверки.')
        record = _mark_if_stale(jid, record, _locked=True)
        if record.get('status') == 'processing':
            abort(409, description='Дождитесь завершения проверки.')
        if target:
            record['section_id'] = target
        else:
            record.pop('section_id', None)
        job_store.save(jid, record)
        jobs.pop(jid, None)


def _unfile_sections_locked(ids, owners=None):
    """Also unfile retained fingerprints when a member leaves or a section disappears."""
    from checker.memory_store import unfile
    if not ids or (owners is not None and not owners):
        return
    records = job_store.load_all(section_ids=ids)
    if owners is not None:
        records = {jid: j for jid, j in records.items() if j.get('owner') in owners}
    _set_section_locked(records, '')
    unfile(ids, owners)


@api.delete('/sections/<section_id>')
@api_auth_required
@login_required
def api_delete_section(section_id):
    with jobs_lock, sqlmigrate.transaction():
        access, _ = _editable_sections(section_id)
        if len(sections.scope(access.catalog, section_id)) > 1:
            abort(409, description='Сначала удалите вложенные разделы. Проверки сохранятся.')
        _unfile_sections_locked({section_id})
        sections.delete(section_id)
    return jsonify(ok=True)


@api.patch('/jobs/<job_id>/section')
@api_auth_required
@permission_required('run_checks')
def api_move_job(job_id):
    from checker.memory_store import move
    owner = g.user['login']
    target = _section_fields().get('section_id')
    if not isinstance(target, str):
        abort(400, description='Укажите section_id или пустую строку для снятия раздела.')
    with jobs_lock:
        record = job_store.get(job_id) if JOB_ID_RE.fullmatch(job_id) else None
        if not record or not _owns_job(record, g.user):
            abort(404, description='Проверка не найдена.')
        if target and target not in sections.Access(owner).catalog:
            abort(404, description='Раздел не найден.')
        with sqlmigrate.transaction():
            _set_section_locked({job_id: record}, target)
            move(owner, target, job_id=job_id)
    return jsonify(ok=True)


@api.route('/jobs', methods=['POST'])
@api_auth_required
def api_create_job():
    """Start a check. Multipart form: files=<pdf|docx|odt|doc|zip>… ,
    mode=full|gost_only (optional; default full), threshold=0.0-1.0,
    standard=7.32-2017|7.0.97-2025 (default 7.32-2017),
    document_type=generic|letter|order|protocol|act|certificate, long_term=0|1,
    save_memory=0|1 (default 0 for 7.0.97-2025, 1 for 7.32-2017),
    gost=<comma-separated check codes> (optional; omit for all checks),
    section_id=<id>, comparison_scope=section|course|all|batch,
    use_memory=0|1 (optional; 0 skips comparison against the stored base),
    weights=<S1:100,F2:40> (optional; per-criterion weight for the recommended
    grade), scale=<2..100> (optional; grade scale, 100 = percent)."""
    if not accounts.can(g.user, 'run_checks'):
        return jsonify({'error': 'Нет права запускать проверки'}), 403
    job_id, error, status_code = _start_job(
        request.files.getlist('files'), owner=g.user, **_check_options(request.form))
    if error:
        return jsonify({'error': error}), status_code
    return jsonify({
        'job_id': job_id,
        'status': 'processing',
        'links': {
            'self':   f'/api/v1/jobs/{job_id}',
            'report': f'/api/v1/jobs/{job_id}/report',
            'export': f'/api/v1/jobs/{job_id}/export',
        },
    }), 201


@api.route('/jobs', methods=['GET'])
@api_auth_required
def api_list_jobs():
    return _list_jobs()


@api.route('/jobs', methods=['DELETE'])
@api_auth_required
def api_clear_jobs():
    scope = request.args.get('scope')
    if scope not in ('own', 'all'):
        return jsonify({'error': 'Укажите обязательный параметр scope=own|all'}), 400
    if scope == 'own':
        return _clear_own()
    return _clear_everything(request.args.get('confirm_login', ''))


@api.route('/jobs/<job_id>', methods=['GET'])
@api_auth_required
def api_job_status(job_id):
    return _job_status(job_id)


@api.route('/jobs/<job_id>', methods=['DELETE'])
@api_auth_required
def api_delete_job(job_id):
    return _delete_job(job_id)


@api.route('/jobs/<job_id>/cancel', methods=['POST'])
@api_auth_required
def api_cancel_job(job_id):
    return _cancel_job(job_id)


@api.route('/jobs/<job_id>/report', methods=['GET'])
@api_auth_required
def api_job_report(job_id):
    return _job_report(job_id)


@api.route('/jobs/<job_id>/export', methods=['GET'])
@api_auth_required
def api_job_export(job_id):
    return _job_export(job_id)


@api.route('/memory', methods=['GET'])
@api_auth_required
def api_memory_list():
    return _memory_summary()


@api.route('/memory/<path:key>', methods=['DELETE'])
@api_auth_required
def api_memory_delete(key):
    return _memory_delete(key)


app.register_blueprint(api)
_startup()


if __name__ == '__main__':
    import sys
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 5000
    print(f'  Сервер запущен: http://localhost:{port}')
    app.run(host='0.0.0.0', port=port, debug=False, threaded=True)
