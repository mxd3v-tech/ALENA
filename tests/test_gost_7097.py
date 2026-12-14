"""ГОСТ Р 7.0.97-2025. Проверяем данные после разбора PDF, без офисного пакета."""
import unittest

from checker import gost_7097 as ord_gost
from checker.gost import PT_PER_MM as MM
from checker.gost_7097 import check_gost

from .fixtures import margins

ORDER = ('АО «Пример»\nПРИКАЗ\n29.02.2024 № 12-к\nО проведении семинара\n'
         'ПРИКАЗЫВАЮ\nПровести семинар в пятницу.\nДиректор И.О. Фамилия')


def line(text, x0, x1, top):
    return {'text': text, 'x0': x0 * MM, 'x1': x1 * MM,
            'top': top * MM, 'bottom': (top + 4) * MM}


def page(n=1):
    body = 'В этом абзаце есть несколько достаточно длинных строк'
    lines = [line(body, 32.5 if i == 0 else 20, 200, 30 + 6 * i) for i in range(4)]
    if n > 1:
        lines.insert(0, line(str(n), 104, 106, 10))
    return {'page': n, 'page_w': 210 * MM, 'page_h': 297 * MM,
            'lines': lines, 'margins': margins(n, left=20, right=10),
            'fonts': {'body': {('DejaVu Serif', 13): 300}}}


def checks(text=ORDER, pages=None, kind='order', **kwargs):
    report = {'text_by_page': [text], 'pages': pages if pages is not None else [page()]}
    return {c['code']: c for c in check_gost(report, document_type=kind, **kwargs)}


class CheckSelectionTests(unittest.TestCase):
    def test_complete_order(self):
        first = page()
        first['lines'][:0] = [line('АО «Пример»', 94, 126, 20), line('ПРИКАЗ', 99, 121, 25)]
        results = checks(pages=[first, page(2)])
        self.assertEqual(list(results), ord_gost.ALL_CODES)
        self.assertEqual(set(ord_gost.FLAW_TEXT), set(results))
        self.assertEqual({code for code, c in results.items() if c.get('advisory')},
                         ord_gost.ADVISORY_CODES)
        for code, check in results.items():
            self.assertEqual(check['name'], ord_gost.CHECK_NAMES[code])
            self.assertTrue(check['passed'], check['details'])


class LetterheadTests(unittest.TestCase):
    def result(self, kind, *rows):
        first = page()
        first['lines'] = list(rows)
        result = checks(kind=kind, pages=[first], enabled=['D13'])['D13']
        self.assertTrue(result['advisory'])
        self.assertEqual(result['severity'], 'warning')
        return result

    def test_letter_uses_sender_zone_not_recipient_or_date(self):
        recipient = line('Директору АО «Пример»', 114, 175, 35)
        date = line('01.02.2026 № 5', 20, 72, 50)
        corner = self.result('letter', line('ООО «Маяк»', 42, 78, 20),
                             line('Тел. +7 (495) 000-00-00', 24, 96, 27), recipient,
                             line('И.И. Иванову', 110, 137, 40), date)
        self.assertTrue(corner['passed'])
        self.assertIn('угловой', corner['details'])
        centered = self.result('letter', line('ООО «Маяк»', 92, 128, 20),
                               line('info@example.org', 80, 140, 27), recipient, date)
        self.assertFalse(centered['passed'])
        self.assertIn('продольный', centered['details'])
        self.assertIn('угловой', centered['details'])
        self.assertIn('В.3', centered['details'])

    def test_longitudinal_template_for_each_specific_document(self):
        for kind in ('order', 'protocol', 'act', 'certificate'):
            with self.subTest(kind=kind):
                title = ' '.join(ord_gost.DOCUMENT_TYPES[kind].upper())
                author = line('АО «Пример»', 90, 130, 20)
                result = self.result(kind, author, line(title, 95, 125, 35))
                self.assertTrue(result['passed'])
                self.assertIn('продольный', result['details'])
                result = self.result(kind, line('АО «Пример»', 20, 60, 20), line(title, 20, 50, 35))
                self.assertFalse(result['passed'])
                self.assertIn('угловой', result['details'])

    def test_left_aligned_lines_in_longitudinal_zone(self):
        result = self.result('order', line('Открытое акционерное общество «Пример»', 50, 164, 20),
                             line('ПРИКАЗ', 50, 70, 35))
        self.assertTrue(result['passed'])

    def test_long_line_alone_does_not_determine_layout(self):
        long_line = line('Федеральное государственное бюджетное учреждение', 30, 180, 20)
        title = line('ПРИКАЗ', 95, 125, 35)
        self.assertFalse(self.result('order', long_line, title)['passed'])
        self.assertTrue(self.result('order', long_line, line('«Пример»', 90, 130, 26), title)['passed'])

    def test_insufficient_or_conflicting_evidence(self):
        for kind, rows in (
            ('letter', [{'text': 'ООО «Пример»'}]),
            ('letter', [line('Директору АО «Пример»', 114, 175, 25),
                        line('01.02.2026 № 5', 20, 72, 35)]),
            ('letter', [line('Уважаемые коллеги!', 20, 80, 30),
                        line('ООО «Пример» просит Вас', 20, 95, 42)]),
            ('letter', [line('ООО «Пример» извещает Вас о переносе встречи.', 20, 104, 35)]),
            ('order', [line('ПРИКАЗ', 95, 125, 20)]),
            ('order', [line('АО «Пример»', 20, 60, 20), line('ПРИКАЗ', 95, 125, 35)]),
            ('order', [line('АО «Пример»', 90, 130, 115), line('ПРИКАЗ', 95, 125, 130)]),
        ):
            with self.subTest(rows=rows):
                result = self.result(kind, *rows)
                self.assertFalse(result['passed'])
                self.assertIn('не удалось определить', result['details'])

    def test_only_first_page_and_named_types(self):
        second = page(2)
        second['lines'] = [line('ООО «Маяк»', 20, 60, 25), line('ИНН 1234567890', 20, 60, 30)]
        for pages in ([], [page(), second], [second]):
            result = checks(kind='letter', pages=pages, enabled=['D13'])['D13']
            self.assertFalse(result['passed'])
            self.assertTrue(result['advisory'])
        self.assertEqual(checks(kind='generic', enabled=['D13']), {})
        self.assertNotIn('D13', ord_gost.WEIGHT_CODES)
