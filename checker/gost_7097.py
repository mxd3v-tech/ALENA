"""ГОСТ Р 7.0.97-2025. Проверки организационно-распорядительных документов.

Наблюдения по косвенным признакам, рекомендации и пункты без достаточных
данных помечены advisory. Их показываем отдельно и не учитываем в оценке.
"""
import re
from collections import Counter
from datetime import date
from itertools import pairwise
from statistics import median

from .gost import PT_PER_MM, Check

STANDARD = '7.0.97-2025'
STATUS = 'beta'
STANDARD_LABEL = f'ГОСТ Р {STANDARD} ({STATUS})'

DOCUMENT_TYPES = {
    'generic': 'Другой документ',
    'letter': 'Письмо',
    'order': 'Приказ',
    'protocol': 'Протокол',
    'act': 'Акт',
    'certificate': 'Справка',
}

CHECK_DOCUMENT_TYPES = {
    'D2': ['order', 'protocol', 'act', 'certificate'],
    'D5': ['letter', 'order', 'protocol'],
    'D13': ['letter', 'order', 'protocol', 'act', 'certificate'],
}

GOST_CHECKS = [
    ('D1', 'Дата документа', 'structure',
     'День месяца пишут двумя цифрами в обоих вариантах записи даты — '
     '05.06.2024 и 05 июня 2024 г. (п. 5.10).'),
    ('D2', 'Наименование вида документа', 'structure',
     'Ищем в начале документа название выбранного вида. В служебном письме '
     'его не указывают (п. 5.9).'),
    ('D3', 'Регистрационный номер', 'structure',
     'Ищем номер с цифровым или буквенно-цифровым индексом рядом с датой '
     'или в начале строки (п. 5.11).'),
    ('D4', 'Расшифровка подписи', 'structure',
     'Ищем инициалы и фамилию в конце документа или отметку об электронной '
     'подписи. Подлинность подписи проверяют отдельно (пп. 5.22, 5.23).'),
    ('D5', 'Признаки выбранного вида', 'structure',
     'Для письма ищем адресата справа вверху, для приказа и протокола '
     'проверяем характерные формы глаголов (пп. 5.15, 5.18).'),
    ('D6', 'Формат листа', 'format',
     'Проверяем каждый лист по размерам бланков А4 или А5 в обеих '
     'ориентациях. Для бланка резолюции возможен А6 (п. 6.1).'),
    ('D7', 'Минимальные поля', 'format',
     'По видимым границам текста. Слева минимум 20 мм (30 мм при хранении свыше '
     '10 лет), справа 10 мм, сверху и снизу 20 мм (п. 6.1).'),
    ('D8', 'Нумерация страниц', 'format',
     'Со второй страницы ищем номер по центру верхнего поля в 10 мм от края. '
     'Учитываем порядок номеров (п. 3.2).'),
    ('D9', 'Размер шрифта', 'format',
     'Сравниваем преобладающий кегль с рекомендуемыми 12, 13 и 14 пт. '
     'Правила выбора шрифта устанавливает организация (п. 3.3).'),
    ('D10', 'Абзацный отступ', 'format',
     'Ориентировочно сравниваем начало абзаца и следующей строки. '
     'Ожидаемый отступ 1,25 см (п. 3.4).'),
    ('D11', 'Межстрочный интервал', 'format',
     'Оцениваем расстояние между строками основного текста. Обычно требуется '
     '1–1,5 интервала, при издании с уменьшением масштаба — два (п. 3.4).'),
    ('D12', 'Выравнивание по ширине', 'format',
     'Сопоставляем правые края длинных строк внутри абзацев. '
     'Проверка по PDF приблизительная (п. 3.5).'),
    ('D13', 'Расположение реквизитов бланка', 'format',
     'Ориентир для письма — угловой бланк, для приказа, протокола, акта и справки — '
     'продольный. ГОСТ допускает оба варианта письма (рис. В.2 и В.3). '
     'Сверьте с образцом организации.'),
]
ALL_CODES = [c[0] for c in GOST_CHECKS]
CHECK_NAMES = {c[0]: c[1] for c in GOST_CHECKS}
ADVISORY_CODES = {'D3', 'D4', 'D5', 'D9', 'D10', 'D11', 'D12', 'D13'}
WEIGHT_CODES = [code for code in ALL_CODES if code not in ADVISORY_CODES]
FLAW_TEXT = {
    'D1': 'Проверьте запись даты документа',
    'D2': 'Не найдено наименование выбранного вида документа',
    'D3': 'Проверьте регистрационный номер документа',
    'D4': 'Проверьте расшифровку подписи',
    'D5': 'Проверьте реквизиты и форму изложения текста',
    'D6': 'Размер листа отличается от форматов А4 и А5',
    'D7': 'Текст заходит в обязательные поля документа',
    'D8': 'Проверьте нумерацию и расположение номеров страниц',
    'D9': 'Сверьте размер шрифта с правилами организации',
    'D10': 'Проверьте абзацный отступ',
    'D11': 'Проверьте межстрочный интервал',
    'D12': 'Проверьте выравнивание текста по ширине',
    'D13': 'Сверьте расположение реквизитов с образцом бланка организации',
}


def standard_label(document_type: str, long_term: bool = False) -> str:
    label = f'{STANDARD_LABEL} · {DOCUMENT_TYPES[document_type]}'
    if long_term:
        label += ' · хранение свыше 10 лет'
    return label


def applicable_codes(document_type: str) -> list:
    """До чтения файла известны только ограничения по виду документа."""
    return [code for code in ALL_CODES
            if code not in CHECK_DOCUMENT_TYPES or document_type in CHECK_DOCUMENT_TYPES[code]]


def has_text(text: str) -> bool:
    """Номера страниц и подстановки PDFMiner вместо букв не образуют текст."""
    if '(cid:' in text:
        text = re.sub(r'\(cid:\d+\)', '', text)
    return any(c.isalpha() for c in text)


def _result(code, passed, details, *, manual=False):
    advisory = code in ADVISORY_CODES or manual
    flaw = f'Проверьте вручную «{CHECK_NAMES[code]}»' if manual else FLAW_TEXT[code]
    result = Check(code, CHECK_NAMES[code], passed, details,
                   'warning' if advisory else 'error',
                   '' if passed else flaw).to_dict()
    if advisory:
        result['advisory'] = True
    return result


# Дату бланка нужно отличать от ссылок «На № … от …» и дат в основном тексте.
# Захватываем также типичные неверные варианты, чтобы сообщить об ошибке.
_MONTHS = 'января февраля марта апреля мая июня июля августа сентября октября ноября декабря'.split()
_DATE = re.compile(
    r'(?<!\w)(\d{1,2}[./-]\d{1,2}[./-](?:\d{4}|\d{2})|\d{4}[./-]\d{1,2}[./-]\d{1,2}|'
    r'\d{1,2}\s+(?:' + '|'.join(_MONTHS) + r')\s+\d{4}(?:\s*г\.?)?)(?!\w)', re.I)
_NUMBER = re.compile(r'(?:№|\bN)\s*[А-ЯЁA-Z./-]*\d', re.I)
_DOCUMENT_PREFIX = re.compile(r'(?:(?:приказ|протокол|акт|справка)\s*)?'
                              r'(?:(?:№|N)\s*[\w./-]+\s*)?'
                              r'(?:от|дата(?: документа)?\s*:?)?', re.I)


def _valid_date(candidate):
    numeric = re.fullmatch(r'(\d{2})\.(\d{2})\.(\d{4})', candidate)
    verbal = re.fullmatch(r'(\d{2})\s+([а-я]+)\s+(\d{4})\s+г\.', candidate.lower())
    if numeric:
        day, month, year = map(int, numeric.groups())
    elif verbal:
        day, name, year = verbal.groups()
        day, month, year = int(day), _MONTHS.index(name) + 1, int(year)
    else:
        return False
    try:
        date(year, month, day)
    except ValueError:
        return False
    return True


def _date(header):
    for line in header:
        found = _DATE.search(line)
        if not found:
            continue
        prefix = line[:found.start()].strip()
        if not _DOCUMENT_PREFIX.fullmatch(prefix):
            continue
        value = found[0]
        if _valid_date(value):
            return _result('D1', True, f'Дата документа {value} (п. 5.10).')
        return _result('D1', False, f'Проверьте дату «{value}». День записывают двумя '
                       'цифрами в обоих вариантах по п. 5.10 — 05.06.2024 или 05 июня 2024 г.')
    return _result('D1', False, 'Дата документа не распознана. Проверьте её по п. 5.10.',
                   manual=True)


def _name_pattern(document_type):
    # Разрядка заголовка иногда превращается в пробелы между буквами.
    return re.compile(r'^' + r'\s*'.join(DOCUMENT_TYPES[document_type]) + r'\b', re.I)


def _document_name(header, document_type):
    name = DOCUMENT_TYPES[document_type]
    pattern = _name_pattern(document_type)
    passed = any(pattern.match(line) for line in header)
    if passed:
        return _result('D2', True, f'Найдено наименование «{name}» (п. 5.9).')
    return _result('D2', False, f'На первой странице не найдено наименование «{name}» '
                   '(п. 5.9). Проверьте также выбранный вид документа.', manual=not header)


def _registration(header):
    for line in header:
        without_date = _DATE.sub('', line)
        number = _NUMBER.search(without_date)
        if number and _DOCUMENT_PREFIX.fullmatch(without_date[:number.start()].strip()):
            return _result('D3', True, 'В начале документа есть признаки номера (п. 5.11).')
    return _result('D3', False, 'Номер не распознан. Проверьте регистрационный индекс (п. 5.11).')


def _signature(text):
    end = text[-1200:]
    if re.search(r'документ\s+подписан\s+электронной\s+подписью', end, re.I):
        return _result('D4', True, 'Есть текст отметки об электронной подписи (п. 5.23). '
                       'Состав отметки и подлинность подписи проверьте отдельно.')
    # Отсекаем обращения и упоминания в тексте по концу строки.
    if re.search(r'\b[А-ЯЁ]\.[А-ЯЁ]\.[^\S\n]+[А-ЯЁ][а-яёА-ЯЁ-]+[ \t]*$', end, re.M):
        return _result('D4', True, 'Найдены инициалы перед фамилией (п. 5.22). '
                       'Проверьте должность и саму подпись.')
    return _result('D4', False, 'Проверьте расшифровку в виде «И.О. Фамилия» или отметку '
                   'об электронной подписи (пп. 5.22, 5.23).')


def _type_features(text, document_type, first):
    if document_type == 'letter':
        width, height = first.get('page_w'), first.get('page_h')
        if width and height:
            for line in first.get('lines', []):
                if (line['x0'] >= width * 0.45 and line['top'] < height * 0.45
                        and re.search(r'[а-яё]{3,}', line['text'], re.I)):
                    return _result('D5', True, 'Справа вверху найден возможный адресат. '
                                   'Сверьте реквизит с п. 5.15.')
        return _result('D5', False, 'Проверьте адресата в правой части письма (п. 5.15).')
    verbs = (('приказываю', 'приказываем') if document_type == 'order'
             else ('слушали', 'выступили', 'постановили', 'решили'))
    for verb in verbs:
        if re.search(r'\b' + r'[ \t]*'.join(verb) + r'\b', text, re.I):
            return _result('D5', True, f'Найдена форма «{verb}» (п. 5.18).')
    return _result('D5', False, 'Сверьте форму изложения с п. 5.18. '
                   'Примеры — ' + ', '.join(verbs) + '.')


def _paper(pages, document_type):
    uncertain = None
    for page in pages:
        if not page.get('page_w') or not page.get('page_h'):
            uncertain = 'Размеры части листов не определены.'
            continue
        w, h = sorted((page['page_w'] / PT_PER_MM, page['page_h'] / PT_PER_MM))
        # До 1 мм на округление размеров при записи в PDF.
        if any(abs(w - x) <= 1 and abs(h - y) <= 1 for x, y in ((210, 297), (148, 210))):
            continue
        if document_type == 'generic' and abs(w - 105) <= 1 and abs(h - 148) <= 1:
            uncertain = 'Бланк А6 допустим для резолюции. Уточните вид документа (п. 6.1).'
            continue
        return _result('D6', False, f'Лист {page["page"]} имеет размер {w:.1f} × {h:.1f} мм. '
                       'Ожидается А4 или А5 (п. 6.1).')
    if uncertain or not pages:
        return _result('D6', False, uncertain or 'Нет данных о размере листа.', manual=True)
    return _result('D6', True, 'Размеры листов соответствуют А4 или А5 (п. 6.1).')


def _margins(pages, long_term):
    left_limit = 30 if long_term else 20
    limits = (left_limit, 10, 20, 20)
    labels = ('слева', 'справа', 'сверху', 'снизу')
    uncertain = None
    for page in pages:
        bounds = page.get('margins')
        if not bounds:
            uncertain = 'Не на всех страницах видны границы текста.'
            continue
        left = bounds['x0'] / PT_PER_MM
        right = (bounds['page_w'] - bounds['x1']) / PT_PER_MM
        top = bounds['top'] / PT_PER_MM
        bottom = (bounds['page_h'] - bounds['bottom']) / PT_PER_MM
        # В PDF нет настройки двусторонней печати. Возможные зеркальные
        # поля на чётных страницах не должны приводить к потере баллов.
        if page['page'] % 2 == 0 and 9 <= left < left_limit - 1 and right >= left_limit - 1:
            left, right = right, left
            uncertain = 'Возможны зеркальные поля. Проверьте двустороннюю печать (п. 3.2).'
        # Координаты относятся к видимым символам. Оставляем допуск 1 мм
        # по горизонтали и 2 мм по вертикали из-за метрик шрифта.
        errors = [f'{label} {actual:.1f} мм при минимуме {limit} мм'
                  for label, actual, limit, tolerance in zip(
                      labels, (left, right, top, bottom), limits, (1, 1, 2, 2))
                  if actual < limit - tolerance]
        if errors:
            return _result('D7', False, f'Стр. {page["page"]} (п. 6.1) — ' + ', '.join(errors))
    if uncertain or not pages:
        return _result('D7', False, uncertain or 'Не удалось измерить поля.', manual=True)
    return _result('D7', True, 'По границам текста поля достаточны. '
                   f'Минимум слева {left_limit} мм, справа 10 мм, сверху и снизу 20 мм (п. 6.1).')


def _numbering(pages):
    uncertain = False
    for page in pages:
        lines, width, n = page.get('lines'), page.get('page_w'), page['page']
        if not lines or not width:
            uncertain = True
            continue
        # Отсчитываем от верхней границы цифры. Погрешность в 3 мм по
        # вертикали учитывает метрики шрифта, 5 мм по горизонтали — поля.
        numbers = [line for line in lines if line['text'].strip() == str(n)]
        if n == 1:
            if any(line['top'] < 17 * PT_PER_MM
                   or line['bottom'] > page['page_h'] - 17 * PT_PER_MM for line in numbers):
                return _result('D8', False, 'На первой странице напечатан номер (п. 3.2).')
            continue
        if not any(abs(line['top'] / PT_PER_MM - 10) <= 3
                   and abs(line['x0'] + line['x1'] - width) / 2 <= 5.1 * PT_PER_MM
                   for line in numbers):
            return _result('D8', False, f'На стр. {n} не найден номер «{n}» по центру '
                           'верхнего поля в 10 мм от края листа (п. 3.2).')
    if uncertain:
        return _result('D8', False, 'Не удалось определить положение номеров '
                       'на всех страницах (п. 3.2).', manual=True)
    return _result('D8', True, 'Номера идут по порядку со второй страницы '
                   'по центру верхнего поля (п. 3.2).')


def _font(pages):
    counts = Counter()
    for page in pages:
        for (_, size), count in page.get('fonts', {}).get('body', {}).items():
            counts[size] += count
    if not counts:
        return _result('D9', False, 'Недостаточно данных о кегле основного текста.')
    size = counts.most_common(1)[0][0]
    return _result('D9', any(abs(size - pt) <= 0.3 for pt in (12, 13, 14)),
                   f'Преобладает кегль {size:g} пт. Рекомендованы 12, 13 или 14 пт. '
                   'Сверьте с правилами организации (п. 3.3).')


# Окончание абзаца и подпись могут быть набраны тем же шрифтом и через
# тот же интервал, что и основной текст. Отступ по ним измерять нельзя.
_END_SENTENCE = re.compile(r'[.!?…:][»”")]*\s*$')
_SIGNATURE_LINE = re.compile(r'\b[А-ЯЁ]\.\s*[А-ЯЁ]\.\s*(?:[А-ЯЁ][а-яёА-ЯЁ-]+)?\s*$')


def _layout(pages):
    """По PDF неизвестны стили абзацев. Берём только похожие на сплошной
    текст строки одной высоты, за которыми идёт продолжение абзаца."""
    indents, spacing, edges = [], [], []
    for page in pages:
        width = page.get('page_w')
        if not width:
            continue
        lines = page.get('lines', [])
        for i, (line, following) in enumerate(pairwise(lines)):
            height = line['bottom'] - line['top']
            if (height <= 0 or line['x1'] - line['x0'] < 0.55 * width
                    or following['x0'] > 0.25 * width
                    or len(line['text'].split()) < 4 or len(following['text'].split()) < 2
                    or _END_SENTENCE.search(line['text'])
                    or _SIGNATURE_LINE.search(line['text'])
                    or _SIGNATURE_LINE.search(following['text'])
                    or abs(following['bottom'] - following['top'] - height) > 0.2 * height):
                continue
            step = (following['top'] - line['top']) / height
            if not 0.8 <= step <= 2.7:
                continue
            offset = (line['x0'] - following['x0']) / PT_PER_MM
            if offset < -2:
                continue
            if (i == 0 or lines[i - 1]['x1'] - lines[i - 1]['x0'] < 0.55 * width
                    or _END_SENTENCE.search(lines[i - 1]['text'])
                    or line['top'] - lines[i - 1]['top'] > 1.4 * step * height):
                indents.append(offset)
            # У типичных шрифтов одинарный интервал около 1,2 кегля.
            spacing.append(step / 1.2)
            edges.append((width - line['x1']) / PT_PER_MM)
    return indents, spacing, edges


def _typography(pages):
    indents, spacing, edges = _layout(pages)
    indent = median(indents) if indents else None
    interval = median(spacing) if spacing else None
    unknown = 'Недостаточно строк для оценки по PDF. Проверьте вручную.'
    yield _result('D10', indent is not None and abs(indent - 12.5) <= 2,
                  f'Оценка отступа {indent:.1f} мм. Ожидается 12,5 мм (п. 3.4).'
                  if indent is not None else unknown)
    yield _result('D11', interval is not None and 0.85 <= interval <= 1.65,
                  f'Оценка интервала {interval:.1f}. Обычно требуется 1–1,5, '
                  'при издании с уменьшением масштаба — 2 (п. 3.4).' if interval else unknown)
    if len(edges) < 3:
        yield _result('D12', False, unknown)
    else:
        center = median(edges)
        aligned = sum(abs(x - center) <= 2 for x in edges)
        yield _result('D12', aligned >= len(edges) * 0.8,
                      f'Близкий правый край у {aligned} из {len(edges)} длинных строк. '
                      'Проверьте выравнивание по ширине (п. 3.5).')


_SENDER = re.compile(
    r'\b(?:ООО|[ПНОЗ]?АО|ИП|ФГБУ|министерство|администрация|департамент|комитет|'
    r'учреждение|общество|университет|ИНН|КПП|ОГРН|ОКПО|тел(?:ефон)?|факс)\b|@|www\.', re.I)


def _letterhead_layout(first, document_type):
    """Определяем зону реквизитов автора на первом листе по схемам Б.1 и Б.2."""
    width, height = first.get('page_w'), first.get('page_h')
    if not width or not height or first.get('page', 1) != 1:
        return None
    heading = None if document_type == 'letter' else _name_pattern(document_type)
    starts, ends, centers = [], [], []
    identified = False
    for line in first.get('lines') or []:
        if any(line.get(key) is None for key in ('x0', 'x1', 'top')):
            return None
        if line['top'] > min(90 * PT_PER_MM, height / 3):
            break
        text = line['text'].strip()
        is_heading = heading and heading.match(text)
        left, right = line['x0'] / width, line['x1'] / width
        # Адресат и гриф утверждения справа не входят в блок автора.
        center = (left + right) / 2
        if left >= 0.48 and center > 0.56 and not is_heading:
            continue
        # Дата и номер бывают слева даже у продольного письма.
        if _DATE.match(text) or _NUMBER.match(text) or re.match(r'^(?:На\s*№|_+)', text, re.I):
            break
        if not has_text(text):
            continue
        if re.match(r'^Уважаем', text, re.I) or _END_SENTENCE.search(text):
            break
        # Строка длиннее 12 см с запасом 5 мм (п. 3.5) может объединять
        # две колонки. Не используем её как признак продольного бланка.
        if line['x1'] - line['x0'] > 125 * PT_PER_MM:
            if identified:
                break
            continue
        starts.append(left)
        ends.append(right)
        centers.append(center)
        if is_heading:
            # Само по себе название вида документа не указывает на бланк.
            identified = len(starts) > 1
            break
        if not heading and _SENDER.search(text):
            identified = True

    if not identified:
        return None

    # Границы зон ориентировочные (п. 6.3). Внутри зоны возможны как
    # центрированные, так и начинающиеся от общего левого края строки (п. 6.5).
    if max(ends) <= 0.53 and max(centers) <= 0.39:
        return 'угловой'
    if min(centers) >= 0.42 and max(centers) <= 0.60:
        return 'продольный'
    if max(starts) - min(starts) <= 0.025 and 0.20 <= min(starts) <= 0.35 and max(ends) >= 0.60:
        return 'продольный'
    return None


def _letterhead(first, document_type):
    layout = _letterhead_layout(first, document_type)
    expected = 'угловой' if document_type == 'letter' else 'продольный'
    if layout:
        figure = 'Б.1' if layout == 'угловой' else 'Б.2'
        finding = f'По расположению реквизитов распознан {layout} бланк (рис. {figure}).'
        if layout == expected:
            return _result('D13', True, finding)
    else:
        finding = 'По реквизитам первого листа не удалось определить вариант бланка.'
    note = ('ГОСТ допускает оба варианта письма (рис. В.2 и В.3). '
            if document_type == 'letter' else '')
    return _result('D13', False, f'{finding} В этой проверке ориентир — {expected} бланк. '
                   f'{note}Сверьте с образцом организации (п. 6.6).')


def check_gost(report: dict, enabled=None, document_type='generic', long_term=False) -> list:
    """Вернуть выбранные применимые критерии, в том числе для коротких писем."""
    by_page = report.get('text_by_page') or []
    text = report.get('full_text') or '\n'.join(by_page)
    if report.get('error') or not text.strip():
        return []
    pages = report.get('pages') or []
    first = by_page[0] if by_page else text
    header = [s.strip() for s in first[:2000].splitlines() if s.strip()][:20]
    selected = set(applicable_codes(document_type))
    if enabled is not None:
        selected.intersection_update(enabled)

    checks = {
        'D1': lambda: _date(header),
        'D2': lambda: _document_name(header, document_type),
        'D3': lambda: _registration(header),
        'D4': lambda: _signature(text),
        'D5': lambda: _type_features(text, document_type, pages[0] if pages else {}),
        'D6': lambda: _paper(pages, document_type),
        'D7': lambda: _margins(pages, long_term),
        'D8': lambda: _numbering(pages),
        'D9': lambda: _font(pages),
    }
    if len(pages) <= 1:
        selected.discard('D8')
    results = [run() for code, run in checks.items() if code in selected]
    if selected & {'D10', 'D11', 'D12'}:
        results.extend(c for c in _typography(pages) if c['code'] in selected)
    if 'D13' in selected:
        results.append(_letterhead(pages[0] if pages else {}, document_type))
    return results
