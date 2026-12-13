"""Рекомендуемая оценка за оформление и готовый отзыв студенту.

У каждого критерия есть «процент использования» – 0…100. Веса критериев,
выбранных для конкретной проверки, приводятся к сумме 100, и оценка равна доле
этой сотни, которую работа набрала пройденными критериями. При нулевой сумме
все выбранные критерии учитываются поровну.
"""

from decimal import Decimal

from .gost import ALL_CODES, CHECK_NAMES, FLAW_TEXT

DEFAULT_WEIGHT = 100    # изначально все критерии равнозначны
DEFAULT_SCALE = 100     # 100 – оценка в процентах; иначе шкала в баллах


def as_percent(fraction: float) -> int | float:
    """Keep the configured decimal precision (e.g. 0.29 → 29)."""
    pct = float(Decimal(str(fraction)) * 100)
    return int(pct) if pct.is_integer() else pct


def similarity_percent(similarity: float, threshold: float) -> int | float:
    """Compact display, retaining precision if rounding crosses the cutoff."""
    pct = round(similarity * 100.0, 1)
    if (similarity > 0 and pct == 0) or (pct / 100 >= threshold) != (similarity >= threshold):
        return as_percent(similarity)
    return int(pct) if pct.is_integer() else pct


def clean_weights(raw, allowed_codes=ALL_CODES) -> dict:
    """Веса из формы, JSON или API → {код: 0…100}. Мусор отбрасывается."""
    if not raw:
        return {}
    if isinstance(raw, str):
        pairs = []
        for chunk in raw.replace(';', ',').split(','):
            if ':' in chunk:
                code, _, value = chunk.partition(':')
                pairs.append((code, value))
        raw = dict(pairs)
    out = {}
    if not isinstance(raw, dict):
        return out
    for code, value in raw.items():
        code = str(code).strip().upper()
        if code not in allowed_codes:
            continue
        try:
            out[code] = max(0, min(100, int(round(float(value)))))
        except (TypeError, ValueError, OverflowError):
            continue
    return out


def clean_scale(raw) -> int:
    """Шкала оценки: целое 2…100. Значение вне диапазона → проценты."""
    try:
        scale = int(round(float(raw)))
    except (TypeError, ValueError, OverflowError):
        return DEFAULT_SCALE
    return scale if 2 <= scale <= 100 else DEFAULT_SCALE


def shares(weights: dict, codes) -> dict:
    """Нормированные веса: {код: процент}, в сумме 100 по выбранным критериям."""
    codes = list(codes)
    if not codes:
        return {}
    raw = {c: max(0, min(100, int((weights or {}).get(c, DEFAULT_WEIGHT))))
           for c in codes}
    total = sum(raw.values())
    if total == 0:
        # Все веса обнулены – вырожденный случай; считаем критерии равными,
        # иначе оценка была бы неопределённой при любом результате проверки.
        return {c: 100 / len(codes) for c in codes}
    return {c: v * 100 / total for c, v in raw.items()}


def as_score(pct, scale: int = DEFAULT_SCALE):
    """Процент → балл выбранной шкалы. При шкале 100 балл не нужен."""
    if pct is None or scale == DEFAULT_SCALE:
        return None
    return round(pct * scale / 100, 1)


def applicable_results(report: dict, no_text: bool) -> list:
    """Короткое письмо может быть пригодно для ГОСТ даже без сравнения текста."""
    if report.get('error') or report.get('format_unreadable', no_text):
        return []
    return report.get('gost_results') or []


def scored_results(results: list) -> list:
    """Рекомендации и непроверяемые параметры не меняют ни балл, ни долю ГОСТ."""
    return [c for c in results or [] if not c.get('advisory')]


def grade(gost_results: list, weights: dict = None,
          scale: int = DEFAULT_SCALE) -> dict:
    """Рекомендуемая оценка за оформление одной работы.

    pct   – 0…100, доля веса пройденных критериев;
    score – та же оценка в баллах шкалы (None, когда шкала – проценты);
    lost  – что именно стоило баллов, от самого дорогого критерия к дешёвому.
    """
    results = scored_results(gost_results)
    codes = [c['code'] for c in results]
    share = shares(weights, codes)

    earned = sum(share.get(c['code'], 0) for c in results if c.get('passed'))
    lost = [
        {'code': c['code'],
         'name': c.get('name') or CHECK_NAMES.get(c['code'], c['code']),
         'weight': round(share.get(c['code'], 0), 1)}
        for c in results if not c.get('passed')
    ]
    lost.sort(key=lambda x: -x['weight'])

    pct = round(earned) if results else None
    return {
        'pct':      pct,
        'score':    as_score(pct, scale),
        'scale':    scale,
        'lost':     lost,
        'criteria': len(results),
    }


def flaws(gost_results: list, *, advisory: bool = False) -> list:
    """Непройденные критерии как замечания: [{code, text, details}].

    Порядок сохраняется – он совпадает с порядком критериев в ГОСТ-таблице,
    так что отзыв читается сверху вниз: сперва структура, потом оформление.
    """
    out = []
    for c in gost_results or []:
        if c.get('passed') or bool(c.get('advisory')) != advisory:
            continue
        code = c.get('code', '')
        out.append({
            'code':    code,
            # Критерий, проваленный не единственным возможным способом, сам
            # называет замечание: у S6 «главы не обнаружены» и «точка после
            # номера» – разные претензии под одним кодом.
            'text':    (c.get('flaw') or FLAW_TEXT.get(code)
                        or c.get('name') or code),
            'details': (c.get('details') or '').strip(),
        })
    return out


def assessment(report: dict, no_text: bool, compare: bool, weights: dict,
               scale: int) -> dict:
    """Общие для истории и отчёта результаты проверки оформления."""
    unreadable = report.get('format_unreadable', no_text)
    results = applicable_results(report, no_text)
    mark = None if unreadable else grade(results, weights, scale)
    total = mark['criteria'] if mark else 0
    failed = flaws(results)
    fields = {
        'no_text': unreadable,
        'gost': round((total - len(failed)) / total * 100) if total else None,
        'fails': [f['code'] for f in failed],
        'flaws': failed,
        'grade': mark,
    }
    if 'format_unreadable' in report or total != len(results):
        fields.update(
            short_text=compare and no_text and not unreadable,
            recommendations=flaws(results, advisory=True),
            advisory_only=bool(results) and not total,
        )
    return fields


def feedback_lines(student: dict, threshold_pct: float = None,
                   details: bool = False) -> list:
    """Строки готового отзыва по одной записи `students` из summary."""
    if student.get('error'):
        return [f'Файл не удалось прочитать: {student["error"]}']

    lines = []
    for flaw in student.get('flaws', []):
        line = flaw['text']
        if details and flaw.get('details'):
            line += f' ({flaw["details"]})'
        lines.append(line)

    for recommendation in student.get('recommendations', []):
        note = 'без оценки'
        if details and recommendation.get('details'):
            note += f', {recommendation["details"]}'
        lines.append(f'{recommendation["text"]} ({note})')

    if student.get('no_text'):
        if threshold_pct is None:
            lines.append('Текст из файла не извлекается в достаточном объёме. '
                         'Проверьте оформление и выставьте оценку вручную.')
        else:
            lines.append('Текст из файла не извлекается в достаточном объёме. '
                         'Проверьте текст и оформление вручную. '
                         'Извлечённые изображения участвуют в сравнении.')
    elif student.get('short_text') and threshold_pct is not None:
        lines.append('Текста недостаточно для сравнения на заимствования.')

    plag = student.get('plag')
    if (plag is not None and threshold_pct is not None
            and student.get('plag_flagged', plag >= threshold_pct)):
        lines.append(f'Совпадение с другой работой – {plag}% '
                     f'(допустимый порог {threshold_pct}%)')
    return lines


def feedback_text(student: dict, threshold_pct: float = None,
                  details: bool = False, bullet: str = '• ') -> str:
    """Готовый к вставке отзыв: заголовок, перечень замечаний, оценка."""
    lines = feedback_lines(student, threshold_pct, details)
    head = student.get('fio') or 'Работа'
    if student.get('group'):
        head += f', {student["group"]}'

    if not lines and student.get('advisory_only'):
        body = 'Проверены только рекомендации. Оценка не выставляется.'
    elif not lines:
        body = ('ГОСТ не проверялся.' if 'gost' in student and student['gost'] is None
                else 'Замечаний по оформлению нет.')
    else:
        title = ('Результаты проверки' if student.get('recommendations') or student.get('short_text')
                 else 'Замечания по оформлению:')
        body = title + '\n' + '\n'.join(bullet + l for l in lines)

    g = {} if student.get('no_text') else (student.get('grade') or {})
    tail = ''
    if g.get('pct') is not None:
        tail = f'\n\nРекомендуемая оценка за оформление: {g["pct"]}%'
        if g.get('score') is not None:
            tail += f' ({g["score"]:g} из {g["scale"]})'
    return f'{head}\n\n{body}{tail}'
