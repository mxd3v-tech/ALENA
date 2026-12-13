"""Марка продукта в одном месте: расшифровка названия, команда, логотип.

Одни и те же строки нужны интерфейсу, экранам входа и сгенерированному
отчёту. Раньше они были переписаны в трёх шаблонах и расходились при правках,
поэтому теперь берутся отсюда.
"""

import base64
from functools import cache
from pathlib import Path

from checker.releases import APP_VERSION as APP_VERSION

APP_TITLE = 'АЛЁНА'

# Расшифровка идёт построчно: буква – слово. Иначе, читая подряд, аббревиатуру
# не собрать, а именно она объясняет название.
ACRONYM = [
    ('А', 'Автоматический'),
    ('Л', 'Ловец'),
    ('Ё', 'Ёрничества'),
    ('Н', 'Небрежности'),
    ('А', 'Аутентичности'),
]

APP_FULL_NAME = 'Автоматический Ловец Ёрничества, Небрежности и Аутентичности'
APP_TAGLINE = 'Проверка студенческих отчётов'

TEAM = '#au_team'

LOGO_PATH = Path(__file__).parent.parent / 'au_logo.png'
DARK_LOGO_PATH = LOGO_PATH.parent / 'static' / 'au_logo-dark.svg'


@cache
def logo_data_uri(*, dark: bool = False) -> str:
    """Логотип строкой data: – отчёт остаётся одним самодостаточным файлом,
    его можно переслать почтой и открыть без сети."""
    path, mime = (DARK_LOGO_PATH, 'image/svg+xml') if dark else (LOGO_PATH, 'image/png')
    try:
        raw = path.read_bytes()
    except OSError:
        return ''
    return f'data:{mime};base64,' + base64.b64encode(raw).decode('ascii')
