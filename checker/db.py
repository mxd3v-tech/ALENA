"""PostgreSQL persistence for fingerprints and job history.

Active only when DATABASE_URL is set; otherwise the app falls back to the JSON
file store (see checker/memory_store.py). Uses psycopg 3 with a small
connection pool and plain SQL, no ORM. psycopg is imported lazily so the
fallback path works without the package installed.
"""
import os
import threading
from contextlib import contextmanager
from contextvars import ContextVar

DATABASE_URL = os.environ.get('DATABASE_URL', '')
DB_ENABLED = bool(DATABASE_URL)

_pool = None
_pool_lock = threading.Lock()

# Схема таблиц. Отсюда же её берёт выгрузка дампа (checker/sqlmigrate.py),
# поэтому список публичный.
SCHEMA = [
    """
    CREATE TABLE IF NOT EXISTS fingerprints (
        entry_key       TEXT PRIMARY KEY,
        key_base        TEXT NOT NULL,
        version         INTEGER NOT NULL,
        filename        TEXT,
        student         JSONB,
        normalized_text TEXT,
        text_hash       TEXT,
        image_data      JSONB,
        pages_count     INTEGER,
        job_id          TEXT,
        added_at        TEXT
    )
    """,
    "CREATE INDEX IF NOT EXISTS fingerprints_key_base_idx ON fingerprints (key_base)",
    "CREATE INDEX IF NOT EXISTS fingerprints_job_id_idx ON fingerprints (job_id)",
    "ALTER TABLE fingerprints ADD COLUMN IF NOT EXISTS text_hash TEXT",
    # Fingerprints and jobs belong to the teacher who ran the check: every
    # teacher has an isolated base and an isolated history.
    "ALTER TABLE fingerprints ADD COLUMN IF NOT EXISTS owner TEXT",
    "CREATE INDEX IF NOT EXISTS fingerprints_owner_idx ON fingerprints (owner)",
    # Отпечатки остаются в разделе даже после удаления проверки из истории.
    "ALTER TABLE fingerprints ADD COLUMN IF NOT EXISTS section_id TEXT",
    "CREATE INDEX IF NOT EXISTS fingerprints_section_idx ON fingerprints (section_id)",
    """
    CREATE TABLE IF NOT EXISTS sections (
        section_id TEXT PRIMARY KEY,
        owner      TEXT NOT NULL,
        name       TEXT NOT NULL,
        parent_id  TEXT NOT NULL DEFAULT ''
    )
    """,
    "CREATE INDEX IF NOT EXISTS sections_owner_idx ON sections (owner)",
    "ALTER TABLE sections ADD COLUMN IF NOT EXISTS team_id TEXT NOT NULL DEFAULT ''",
    "CREATE INDEX IF NOT EXISTS sections_team_idx ON sections (team_id)",
    """
    CREATE TABLE IF NOT EXISTS jobs (
        job_id     TEXT PRIMARY KEY,
        data       JSONB NOT NULL,
        created_at TIMESTAMPTZ NOT NULL DEFAULT now()
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS users (
        login         TEXT PRIMARY KEY,
        fio           TEXT NOT NULL,
        email         TEXT,
        role          TEXT NOT NULL,
        state         TEXT NOT NULL,
        password_hash TEXT NOT NULL,
        perms         JSONB NOT NULL DEFAULT '{}'::jsonb,
        api_key       TEXT,
        must_change   BOOLEAN NOT NULL DEFAULT false,
        created_at    TEXT,
        last_login    TEXT,
        fail_count    INTEGER NOT NULL DEFAULT 0,
        locked_until  TEXT
    )
    """,
    # Дата последней смены пароля – по ней считается срок его действия
    # (настройка pw_expire_days). У записей, заведённых раньше, пусто:
    # отсчёт для них идёт от даты создания.
    "ALTER TABLE users ADD COLUMN IF NOT EXISTS pw_changed_at TEXT",
    "ALTER TABLE users ADD COLUMN IF NOT EXISTS account_id TEXT",
    "ALTER TABLE users ADD COLUMN IF NOT EXISTS session_version TEXT",
    "ALTER TABLE users ADD COLUMN IF NOT EXISTS seen_release TEXT",
    """
    CREATE TABLE IF NOT EXISTS login_events (
        id     BIGSERIAL PRIMARY KEY,
        ts     TEXT NOT NULL,
        login  TEXT,
        ok     BOOLEAN NOT NULL,
        ip     TEXT,
        ua     TEXT,
        reason TEXT
    )
    """,
    "CREATE INDEX IF NOT EXISTS login_events_id_idx ON login_events (id DESC)",
    """
    CREATE TABLE IF NOT EXISTS settings (
        key   TEXT PRIMARY KEY,
        value JSONB NOT NULL
    )
    """,
    # Группы преподавателей: состав лежит в самой группе, а не в учётной
    # записи, поэтому преподаватель состоит в скольких угодно группах и
    # таблица users не меняется (см. checker/teams.py).
    """
    CREATE TABLE IF NOT EXISTS teams (
        team_id    TEXT PRIMARY KEY,
        name       TEXT NOT NULL,
        members    JSONB NOT NULL DEFAULT '[]'::jsonb,
        created_at TEXT
    )
    """,
    # Existing groups shared their entire archive. New groups set sharing explicitly.
    "ALTER TABLE teams ADD COLUMN IF NOT EXISTS sharing TEXT NOT NULL DEFAULT 'all'",
    "ALTER TABLE teams ADD COLUMN IF NOT EXISTS managers JSONB NOT NULL DEFAULT '[]'::jsonb",
]


def _get_pool():
    """Open the pool and create the schema on first use (thread-safe)."""
    global _pool
    if _pool is None:
        with _pool_lock:
            if _pool is None:
                from psycopg_pool import ConnectionPool
                pool = ConnectionPool(DATABASE_URL, min_size=1, max_size=8,
                                      open=False, kwargs={'autocommit': False})
                pool.open()
                # Пока PostgreSQL поднимается (восстановление после
                # нештатной остановки), connection() упадёт по таймауту.
                # Пул тогда закрываем: иначе он остаётся жить со своими
                # фоновыми потоками переподключения, а следующий запрос
                # откроет ещё один.
                try:
                    with pool.connection() as conn, conn.cursor() as cur:
                        for stmt in SCHEMA:
                            cur.execute(stmt)
                except BaseException:
                    pool.close()
                    raise
                _pool = pool
    return _pool


_active_connection = ContextVar('alena_transaction', default=None)


@contextmanager
def _conn():
    conn = _active_connection.get()
    if conn is None:
        with _get_pool().connection() as conn:
            yield conn
    else:
        yield conn


@contextmanager
def transaction(snapshot=False):
    with _conn() as conn:
        if _active_connection.get() is not None:
            yield conn
            return
        with conn.transaction():
            if snapshot:
                conn.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
            token = _active_connection.set(conn)
            try:
                yield conn
            finally:
                _active_connection.reset(token)


# Fingerprints

def fp_references_job(job_id: str) -> bool:
    with _conn() as conn:
        return conn.execute('SELECT 1 FROM fingerprints WHERE job_id = %s LIMIT 1',
                            (job_id,)).fetchone() is not None


def fp_load_all(owners=None, *, keys=None, section_ids=None, include_sections=()) -> dict:
    """All fingerprints, or only those belonging to the given owners.

    `owners` – список логинов: у преподавателя в группе видимая база это его
    собственные отпечатки плюс отпечатки коллег по группам, а не один владелец.
    """
    store = {}
    sql = ("SELECT entry_key, key_base, version, filename, student, "
           "normalized_text, text_hash, image_data, pages_count, job_id, added_at, owner, section_id "
           "FROM fingerprints")
    filters, params = [], []
    if owners is not None:
        if not owners and not include_sections:
            return store
        owner_filter = "owner = ANY(%s)"
        params.append(list(owners))
        if include_sections:
            owner_filter = f"({owner_filter} OR section_id = ANY(%s))"
            params.append(list(include_sections))
        filters.append(owner_filter)
    if keys is not None:
        filters.append("entry_key = ANY(%s)")
        params.append(list(keys))
    if section_ids is not None:
        filters.append("section_id = ANY(%s)")
        params.append(list(section_ids))
    if filters:
        sql += " WHERE " + " AND ".join(filters)
    with _conn() as conn, conn.cursor() as cur:
        cur.execute(sql, params)
        for (entry_key, key_base, version, filename, student, normalized_text,
             text_hash, image_data, pages_count, job_id, added_at,
             row_owner, section_id) in cur.fetchall():
            store[entry_key] = {
                'key_base':        key_base,
                'version':         version,
                'filename':        filename or '',
                'student':         student or {},
                'normalized_text': normalized_text or '',
                'text_hash':       text_hash or '',
                'image_data':      image_data or [],
                'pages_count':     pages_count or 0,
                'job_id':          job_id or '',
                'added_at':        added_at or '',
                'owner':           row_owner or '',
            }
            if section_id:
                store[entry_key]['section_id'] = section_id
    return store


def fp_upsert_many(store: dict) -> None:
    if not store:
        return
    from psycopg.types.json import Json
    with _conn() as conn, conn.cursor() as cur:
        for entry_key, v in store.items():
            cur.execute(
                """
                INSERT INTO fingerprints
                  (entry_key, key_base, version, filename, student,
                   normalized_text, text_hash, image_data, pages_count, job_id,
                   added_at, owner, section_id)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (entry_key) DO UPDATE SET
                  key_base        = EXCLUDED.key_base,
                  version         = EXCLUDED.version,
                  filename        = EXCLUDED.filename,
                  student         = EXCLUDED.student,
                  normalized_text = EXCLUDED.normalized_text,
                  text_hash       = EXCLUDED.text_hash,
                  image_data      = EXCLUDED.image_data,
                  pages_count     = EXCLUDED.pages_count,
                  job_id          = EXCLUDED.job_id,
                  added_at        = EXCLUDED.added_at,
                  owner           = EXCLUDED.owner,
                  section_id      = EXCLUDED.section_id
                """,
                (entry_key, v.get('key_base', ''), v.get('version', 1),
                 v.get('filename', ''), Json(v.get('student', {})),
                  v.get('normalized_text', ''), v.get('text_hash', ''),
                  Json(v.get('image_data', [])),
                 v.get('pages_count', 0), v.get('job_id', ''),
                 v.get('added_at', ''), v.get('owner', ''), v.get('section_id')),
            )


def fp_insert_batch(prepared: list) -> list:
    """Allocate all versions and insert the batch in one transaction.

    Imports and deletions also write this table. This lock serializes those
    writers with version allocation while ordinary SELECTs remain available.
    """
    from psycopg.types.json import Json
    bases = list({key_base for key_base, _ in prepared})
    with _conn() as conn, conn.cursor() as cur:
        cur.execute("LOCK TABLE fingerprints IN SHARE ROW EXCLUSIVE MODE")
        cur.execute("SELECT key_base, MAX(version) FROM fingerprints "
                    "WHERE key_base = ANY(%s) GROUP BY key_base", (bases,))
        latest = dict(cur.fetchall())
        records = []
        versions = []
        for key_base, entry in prepared:
            version = latest.get(key_base, 0) + 1
            latest[key_base] = version
            versions.append(version)
            records.append((
                f'{key_base}|v{version}', key_base, version, entry['filename'],
                Json(entry['student']), entry['normalized_text'], entry['text_hash'],
                Json(entry['image_data']), entry['pages_count'], entry['job_id'],
                entry['added_at'], entry['owner'], entry.get('section_id'),
            ))
        cur.executemany("""
            INSERT INTO fingerprints
              (entry_key, key_base, version, filename, student, normalized_text,
               text_hash, image_data, pages_count, job_id, added_at, owner, section_id)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        """, records)
    return versions


def fp_move(owner, section_id, *, job_id):
    with _conn() as conn:
        conn.execute("UPDATE fingerprints SET section_id = %s WHERE owner = %s AND job_id = %s",
                     (section_id or None, owner, job_id))


def fp_unfile(section_ids, owners=None):
    with _conn() as conn:
        sql = "UPDATE fingerprints SET section_id = NULL WHERE section_id = ANY(%s)"
        if owners is None:
            conn.execute(sql, (list(section_ids),))
        else:
            conn.execute(sql + " AND owner = ANY(%s)", (list(section_ids), list(owners)))


def section_counts(section_ids, login):
    """Avoid reading reports, texts and thumbnails to render the catalog."""
    with _conn() as conn:
        checks = dict(conn.execute("""
            SELECT data->>'section_id', count(*) FROM jobs
            WHERE data->>'owner' = %s AND data->>'section_id' = ANY(%s) GROUP BY 1
        """, (login, list(section_ids))).fetchall())
        prints = dict(conn.execute("""
            SELECT section_id, count(*) FROM fingerprints
            WHERE section_id = ANY(%s) GROUP BY 1
        """, (list(section_ids),)).fetchall())
    return checks, prints


def fp_clear(owner=None) -> int:
    """Wipe the fingerprint base – all of it, or one owner's slice."""
    with _conn() as conn, conn.cursor() as cur:
        if owner is None:
            cur.execute("SELECT count(*) FROM fingerprints")
            n = cur.fetchone()[0]
            cur.execute("DELETE FROM fingerprints")
        else:
            cur.execute("SELECT count(*) FROM fingerprints WHERE owner = %s", (owner,))
            n = cur.fetchone()[0]
            cur.execute("DELETE FROM fingerprints WHERE owner = %s", (owner,))
    return n


def fp_delete(entry_key: str) -> bool:
    with _conn() as conn, conn.cursor() as cur:
        cur.execute("DELETE FROM fingerprints WHERE entry_key = %s", (entry_key,))
        return cur.rowcount > 0


# Job history

def jobs_create(job_id: str, data: dict) -> bool:
    from psycopg.types.json import Json
    with _conn() as conn, conn.cursor() as cur:
        cur.execute(
            "INSERT INTO jobs (job_id, data) VALUES (%s, %s) ON CONFLICT (job_id) DO NOTHING",
            (job_id, Json(data)),
        )
        return cur.rowcount == 1


def jobs_save(job_id: str, data: dict) -> None:
    from psycopg.types.json import Json
    with _conn() as conn, conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO jobs (job_id, data) VALUES (%s, %s)
            ON CONFLICT (job_id) DO UPDATE SET data = EXCLUDED.data
            """,
            (job_id, Json(data)),
        )


def jobs_load_all(owner=None, *, section_ids=None) -> dict:
    """Fetch summaries only for the selected history."""
    out = {}
    sql = "SELECT job_id, data FROM jobs"
    filters, params = [], []
    if owner is not None:
        filters.append("data->>'owner' = %s")
        params.append(owner)
    if section_ids is not None:
        filters.append("COALESCE(data->>'section_id', '') = ANY(%s)")
        params.append(list(section_ids))
    if filters:
        sql += " WHERE " + " AND ".join(filters)
    sql += " ORDER BY created_at"
    with _conn() as conn, conn.cursor() as cur:
        cur.execute(sql, params)
        for job_id, data in cur.fetchall():
            out[job_id] = data
    return out


def jobs_count(owner=None) -> int:
    """How many checks are in the history – without fetching them."""
    sql = "SELECT count(*) FROM jobs"
    params = ()
    if owner is not None:
        sql += " WHERE data->>'owner' = %s"
        params = (owner,)
    with _conn() as conn, conn.cursor() as cur:
        cur.execute(sql, params)
        return cur.fetchone()[0]


def job_owners() -> dict:
    with _conn() as conn, conn.cursor() as cur:
        cur.execute("SELECT job_id, data->>'owner' FROM jobs")
        return dict(cur.fetchall())


def jobs_get(job_id: str):
    with _conn() as conn, conn.cursor() as cur:
        cur.execute("SELECT data FROM jobs WHERE job_id = %s", (job_id,))
        row = cur.fetchone()
        return row[0] if row else None


def jobs_clear(owner=None) -> None:
    with _conn() as conn, conn.cursor() as cur:
        if owner is None:
            cur.execute("DELETE FROM jobs")
        else:
            cur.execute("DELETE FROM jobs WHERE data->>'owner' = %s", (owner,))


def jobs_delete(job_id: str) -> bool:
    with _conn() as conn, conn.cursor() as cur:
        cur.execute("DELETE FROM jobs WHERE job_id = %s", (job_id,))
        return cur.rowcount > 0


# Accounts, login journal and system settings

USER_COLS = ('login', 'fio', 'email', 'role', 'state', 'password_hash',
              'perms', 'api_key', 'must_change', 'created_at', 'pw_changed_at',
              'last_login', 'fail_count', 'locked_until', 'account_id', 'seen_release',
              'session_version')


def users_load_all() -> dict:
    out = {}
    with _conn() as conn, conn.cursor() as cur:
        cur.execute(f"SELECT {', '.join(USER_COLS)} FROM users")
        for row in cur.fetchall():
            rec = dict(zip(USER_COLS, row))
            rec['perms'] = rec['perms'] or {}
            out[rec['login']] = rec
    return out


def _save_user_row(cur, user: dict, *, new: bool = False) -> bool:
    from psycopg.types.json import Json
    if new:
        conflict = 'DO NOTHING'
    else:
        assign = ', '.join(f'{c} = EXCLUDED.{c}' for c in USER_COLS if c != 'login')
        conflict = f'DO UPDATE SET {assign}'
    values = [Json(user.get(c) or {}) if c == 'perms' else user.get(c)
              for c in USER_COLS]
    cur.execute(
        f"INSERT INTO users ({', '.join(USER_COLS)}) "
        f"VALUES ({', '.join(['%s'] * len(USER_COLS))}) "
        f"ON CONFLICT (login) {conflict}",
        values,
    )
    return cur.rowcount > 0


def users_save(user: dict, *, new: bool = False) -> bool:
    with _conn() as conn, conn.cursor() as cur:
        return _save_user_row(cur, user, new=new)


@contextmanager
def users_edit(login: str):
    with _conn() as conn, conn.cursor() as cur:
        # Take the writer table lock before any row lock, in the same order
        # as a migration. A later lock upgrade could deadlock with restore.
        cur.execute("LOCK TABLE users IN ROW EXCLUSIVE MODE")
        cur.execute(f"SELECT {', '.join(USER_COLS)} FROM users "
                    "WHERE login = %s FOR UPDATE", (login,))
        row = cur.fetchone()
        user = dict(zip(USER_COLS, row)) if row else None
        before = user.copy() if user else None
        yield user
        if user != before:
            _save_user_row(cur, user)


def users_login_in_history(login: str) -> bool:
    with _conn() as conn, conn.cursor() as cur:
        cur.execute("""
            SELECT EXISTS (SELECT FROM jobs WHERE data->>'owner' = %s)
                OR EXISTS (SELECT FROM fingerprints WHERE owner = %s)
                OR EXISTS (SELECT FROM sections WHERE owner = %s)
                OR EXISTS (SELECT FROM teams WHERE members ? %s)
                OR EXISTS (SELECT FROM login_events WHERE login = %s
                           AND reason IS DISTINCT FROM 'учётной записи не существует')
            """, (login, login, login, login, login))
        return cur.fetchone()[0]


def users_delete(login: str) -> bool:
    with _conn() as conn, conn.cursor() as cur:
        cur.execute("DELETE FROM users WHERE login = %s", (login,))
        return cur.rowcount > 0


SECTION_COLS = ('section_id', 'owner', 'name', 'parent_id', 'team_id')


def sections_load_all(owner=None, team_ids=()):
    sql = "SELECT section_id, owner, name, parent_id, team_id FROM sections"
    with _conn() as conn:
        rows = (conn.execute(sql) if owner is None
                else conn.execute(sql + " WHERE owner = %s OR team_id = ANY(%s)",
                                  (owner, list(team_ids))))
        return {row[0]: dict(zip(SECTION_COLS, row)) for row in rows}


def sections_save(records, *, replace=False):
    with _conn() as conn, conn.cursor() as cur:
        if replace:
            cur.execute("DELETE FROM sections")
        cur.executemany("""
            INSERT INTO sections (section_id, owner, name, parent_id, team_id)
            VALUES (%s, %s, %s, %s, %s)
            ON CONFLICT (section_id) DO UPDATE SET name = EXCLUDED.name
            WHERE sections.owner = EXCLUDED.owner AND sections.team_id = EXCLUDED.team_id
        """, [tuple(row[c] for c in SECTION_COLS) for row in records])


def sections_delete(section_id):
    with _conn() as conn:
        conn.execute("DELETE FROM sections WHERE section_id = %s", (section_id,))


TEAM_COLS = ('team_id', 'name', 'members', 'created_at', 'sharing', 'managers')


def teams_load_all() -> dict:
    out = {}
    with _conn() as conn, conn.cursor() as cur:
        cur.execute(f"SELECT {', '.join(TEAM_COLS)} FROM teams")
        for row in cur.fetchall():
            rec = dict(zip(TEAM_COLS, row))
            rec['members'] = rec['members'] or []
            out[rec['team_id']] = rec
    return out


def teams_save(team: dict) -> None:
    from psycopg.types.json import Json
    with _conn() as conn, conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO teams (team_id, name, members, created_at, sharing, managers)
            VALUES (%s, %s, %s, %s, %s, %s)
            ON CONFLICT (team_id) DO UPDATE SET
              name       = EXCLUDED.name,
              members    = EXCLUDED.members,
              created_at = EXCLUDED.created_at,
              sharing    = EXCLUDED.sharing,
              managers   = EXCLUDED.managers
            """,
            (team.get('team_id'), team.get('name', ''),
             Json(team.get('members') or []), team.get('created_at', ''),
             team.get('sharing', 'all'), Json(team.get('managers', []))),
        )


def teams_delete(team_id: str) -> bool:
    with _conn() as conn, conn.cursor() as cur:
        cur.execute("DELETE FROM teams WHERE team_id = %s", (team_id,))
        return cur.rowcount > 0


def log_add(event: dict) -> None:
    with _conn() as conn, conn.cursor() as cur:
        cur.execute(
            "INSERT INTO login_events (ts, login, ok, ip, ua, reason) "
            "VALUES (%s, %s, %s, %s, %s, %s)",
            (event.get('ts', ''), event.get('login', ''), bool(event.get('ok')),
             event.get('ip', ''), event.get('ua', ''), event.get('reason', '')),
        )


def log_clear() -> None:
    with _conn() as conn, conn.cursor() as cur:
        cur.execute("DELETE FROM login_events")


def log_recent(limit: int = 200, login=None) -> list:
    sql = "SELECT ts, login, ok, ip, ua, reason FROM login_events"
    params: tuple = ()
    if login is not None:
        sql += " WHERE login = %s"
        params = (login,)
    sql += " ORDER BY id DESC"
    if limit is not None:
        sql += " LIMIT %s"
        params += (limit,)
    with _conn() as conn, conn.cursor() as cur:
        cur.execute(sql, params)
        return [{'ts': ts, 'login': lg, 'ok': ok, 'ip': ip, 'ua': ua,
                 'reason': reason or ''}
                for ts, lg, ok, ip, ua, reason in cur.fetchall()]


def settings_load() -> dict:
    with _conn() as conn, conn.cursor() as cur:
        cur.execute("SELECT value FROM settings WHERE key = 'app'")
        row = cur.fetchone()
        return row[0] if row else {}


def settings_save(value: dict) -> None:
    from psycopg.types.json import Json
    with _conn() as conn, conn.cursor() as cur:
        cur.execute(
            "INSERT INTO settings (key, value) VALUES ('app', %s) "
            "ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value",
            (Json(value),),
        )
