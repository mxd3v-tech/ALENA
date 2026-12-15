"""Личные разделы, область сравнения и сохранность старых проверок."""

import io
import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from checker import accounts, job_store, memory_store, sections, sqlmigrate, teams
from tests.test_check_modes import submission
from tests.test_regressions import _user, web


class SectionTests(unittest.TestCase):
    headers = {'X-CSRF-Token': 'test'}

    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.multiple(web, REPORTS_DIR=root, TMP_ROOT=str(root), jobs={}, uploads={}))
        self.enterContext(patch.multiple(accounts, USERS_PATH=root / 'users.json',
                                         LOG_PATH=root / 'log.json', CONF_PATH=root / 'settings.json'))
        self.enterContext(patch.multiple(job_store, STORE_DIR=root / 'jobs',
                                         STORE_PATH=root / 'jobs.json'))
        self.enterContext(patch.object(memory_store, 'STORE_PATH', root / 'store.json'))
        self.enterContext(patch.object(teams, 'STORE_PATH', root / 'teams.json'))
        self.client = self.teacher('anna')
        self.other = self.teacher('boris')

    def teacher(self, login, **perms):
        user = dict(_user(login, use_api=True, **perms), account_id=login[0] * 32,
                    api_key='key-' + login, password_hash='hash', fail_count=0)
        accounts.save_user(user)
        client = web.app.test_client()
        with client.session_transaction() as session:
            session.update(login=login, account_id=user['account_id'], csrf='test',
                           session_version=user['session_version'])
        return client

    def create(self, name, parent='', client=None):
        res = (client or self.client).post('/api/v1/sections', headers=self.headers,
                                           json={'name': name, 'parent_id': parent})
        self.assertEqual(res.status_code, 201, res.json)
        return res.json['section_id']

    def finish(self, response):
        self.assertIn(response.status_code, (200, 201), response.json)
        jid = response.json['job_id']
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            with web.jobs_lock:
                if jid not in web.jobs:
                    break
            time.sleep(.01)
        job = job_store.get(jid)
        self.assertEqual(job['status'], 'done', job.get('error'))
        return jid, job

    def test_create_and_filter_two_levels_including_legacy_jobs(self):
        course = self.create('  Базы   данных ')
        lab = self.create('Задание 1', course)
        self.create('Задание 1', self.create('Алгоритмы'))
        self.create('Личное', client=self.other)
        for data in ({'name': ' '}, {'name': ['x']}, {'name': 'x' * (sections.NAME_MAX + 1)},
                     {'name': 'базы ДАННЫХ'}, {'name': 'Задание 1', 'parent_id': course},
                     {'name': 'Тема', 'parent_id': lab}, {'name': 'Тема', 'parent_id': {}}):
            with self.subTest(data=data):
                result = self.client.post('/api/v1/sections', json=data, headers=self.headers)
                self.assertEqual(result.status_code, 400, result.json)
        self.assertEqual([row['label'] for row in self.client.get('/api/v1/sections').json],
                         ['Алгоритмы', 'Алгоритмы / Задание 1', 'Базы данных', 'Базы данных / Задание 1'])
        job_store.save('abc01', {'owner': 'anna', 'status': 'done'})
        job_store.save('abc02', {'owner': 'anna', 'status': 'done', 'section_id': course})
        job_store.save('abc03', {'owner': 'anna', 'status': 'done', 'section_id': lab})
        for path in ('/jobs', '/api/v1/jobs'):
            self.assertEqual(len(self.client.get(path).json), 3)
            self.assertEqual(set(self.client.get(path + '?section_id=').json), {'abc01'})
            self.assertEqual(set(self.client.get(path + '?section_id=' + lab).json), {'abc03'})
            self.assertEqual(set(self.client.get(path + '?section_id=' + course).json),
                             {'abc02', 'abc03'})
        for path in ('/', '/new'):
            page = self.client.get(path + '?section_id=' + lab).get_data(as_text=True)
            self.assertIn('selected>Базы данных / Задание 1', page)
            self.assertNotIn('Личное', page)

    def test_archive_comparison_limits_text_and_images_to_one_assignment_or_course(self):
        course = self.create('Сети')
        first = self.create('ЛР <1>', course)
        second = self.create('ЛР 2', course)
        unrelated = self.create('Другая дисциплина')
        colleague = self.create('Сети', client=self.other)
        teams.create_team('Группа', ['anna', 'boris'])
        pdf = submission(' '.join(f'example{i}' for i in range(80)))

        def check(name, section, **options):
            res = self.client.post('/api/v1/jobs', headers={
                'X-API-Key': 'key-boris' if section == colleague else 'key-anna',
            }, data=dict(files=(io.BytesIO(pdf), name + '.pdf'), section_id=section, **options))
            return self.finish(res)

        check('Иванов Иван Иванович', first, mode='gost_only')
        check('Волков Иван Иванович', colleague)
        check('Орлов Иван Иванович', unrelated)
        _, isolated = check('Петров Пётр Петрович', second)
        self.assertEqual((isolated['text_pairs'], isolated['img_pairs']), (0, 0))
        for section, expected in ((first, 1), (course, 2), ('', 4)):
            with self.subTest(section=section):
                jid, result = check('Сидоров Лев Петрович', section, save_memory='0')
                self.assertEqual((result['text_pairs'], result['img_pairs']), (expected, expected))
                if section == first:
                    with self.client.get('/report/' + jid) as response:
                        self.assertIn('Сети / ЛР &lt;1&gt;', response.get_data(as_text=True))
        _, disabled = check('Сидоров Лев Петрович', first, use_memory='0', save_memory='0')
        self.assertEqual((disabled['text_pairs'], disabled['img_pairs']), (0, 0))
        self.assertEqual(len(memory_store.load_store()), 4)

    def test_upload_in_parts_revalidates_section_after_transfer(self):
        def upload():
            uid = self.client.post('/upload/start', headers=self.headers).json['upload_id']
            part = self.client.post('/upload/part', headers=self.headers, data={
                'upload_id': uid, 'idx': '0', 'name': 'file.pdf', 'offset': '0',
                'chunk': (io.BytesIO(submission('example')), 'part')})
            self.assertEqual(part.status_code, 200)
            return {'upload_id': uid, 'section_id': sid}

        sid = self.create('Контрольная')
        _, job = self.finish(self.client.post('/upload/finish', data=upload(), headers=self.headers))
        self.assertEqual(job['section_id'], sid)
        data = upload()
        self.assertEqual(self.client.delete('/api/v1/sections/' + sid, headers=self.headers).status_code, 200)
        result = self.client.post('/upload/finish', data=data, headers=self.headers)
        self.assertEqual(result.status_code, 400)
        self.assertFalse(web.uploads)
        self.assertEqual(job_store.count(), 1)

    def test_only_the_owner_can_assign_or_edit_even_with_see_all(self):
        private = self.create('Курс Анны')
        job_store.save('abc01', {'owner': 'anna', 'section_id': private, 'status': 'done'})
        reader = self.teacher('carol', see_all=True)
        other = self.create('Свой курс', client=reader)
        self.assertIn('abc01', reader.get('/jobs').json)
        self.assertEqual(reader.get('/jobs?section_id=' + private).status_code, 404)
        self.assertEqual(reader.get('/new?section_id=' + private).status_code, 404)
        url = '/api/v1/sections/' + private
        self.assertEqual(reader.patch(url, headers=self.headers, json={'name': 'other'}).status_code, 404)
        self.assertEqual(reader.delete(url, headers=self.headers).status_code, 404)
        self.assertEqual(reader.post('/api/v1/sections', headers=self.headers,
                                     json={'name': 'Тема', 'parent_id': private}).status_code, 400)
        for client, target in [(reader, other), (self.client, other)]:
            res = client.patch('/api/v1/jobs/abc01/section', headers=self.headers,
                               json={'section_id': target})
            self.assertEqual(res.status_code, 404)
        for url in ('/upload', '/api/v1/jobs'):
            res = reader.post(url, headers=self.headers, data={
                'section_id': private, 'files': (io.BytesIO(b'pdf'), 'example.pdf')})
            self.assertEqual(res.status_code, 400)
        self.assertEqual(self.client.post('/api/v1/sections', json={'name': 'no token'}).status_code, 403)
        restricted = self.teacher('anna', run_checks=False)
        self.assertNotIn('id="section-create"', restricted.get('/').get_data(as_text=True))
        self.assertEqual(restricted.delete('/api/v1/sections/' + private, headers=self.headers).status_code, 403)
        self.assertEqual(restricted.get('/jobs?section_id=' + private).json['abc01']['section_label'],
                         'Курс Анны')
        self.assertEqual(job_store.count(), 1)

    def test_reorganizing_keeps_original_html_and_retained_fingerprints(self):
        course = self.create('Физика')
        lab = self.create('Оптика', course)
        jid, _ = self.finish(self.client.post('/upload', headers=self.headers, data={
            'section_id': lab, 'files': (io.BytesIO(submission('example')), 'work.pdf')}))
        with self.client.get('/report/' + jid) as res:
            report = res.data
        self.assertEqual(self.client.delete('/api/v1/sections/' + course, headers=self.headers).status_code, 409)
        self.client.patch('/api/v1/sections/' + course, headers=self.headers, json={'name': 'Физика 1'})
        status = self.client.get('/status/' + jid).json
        self.assertEqual(status['section_label'], 'Физика 1 / Оптика')
        self.assertEqual(status['section_at_run'], 'Физика / Оптика')
        for target in ('', course, lab):
            res = self.client.patch(f'/api/v1/jobs/{jid}/section', headers=self.headers,
                                    json={'section_id': target})
            self.assertEqual(res.status_code, 200)
            self.assertEqual(self.client.get('/api/v1/memory').json[0]['section_id'], target)
            self.assertEqual(job_store.get(jid).get('section_id', ''), target)
            with self.client.get('/report/' + jid) as res:
                self.assertEqual(res.data, report)
        self.assertEqual(self.client.post(f'/jobs/{jid}/delete', headers=self.headers).status_code, 200)
        self.assertEqual(len(memory_store.load_store('anna', section_ids=[lab])), 1)
        self.assertEqual(self.client.delete('/api/v1/sections/' + lab, headers=self.headers).status_code, 200)
        self.assertEqual(self.client.get('/api/v1/memory').json[0]['section_id'], '')

    def test_sql_round_trip_and_foreign_references(self):
        course = self.create('Сети')
        lab = self.create('Практика', course)
        empty = self.create('Раздел без работ')
        job_store.save('abc01', {'owner': 'anna', 'status': 'done', 'section_id': lab})
        memory_store.add_reports([{'filename': 'work.pdf'}], 'abc01', 'anna', section_id=lab)
        before = sections.load()
        backup = sqlmigrate.dump()
        self.assertEqual(sqlmigrate.restore_file(backup)['sections'], 0)
        # Restore revokes existing browser sessions.
        res = self.client.delete('/api/v1/sections/' + lab, headers={'X-API-Key': 'key-anna'})
        self.assertEqual(res.status_code, 200)
        sections.delete(empty)
        sqlmigrate.restore_file(backup, replace=True)
        self.assertEqual(sections.load(), before)
        self.assertEqual(job_store.get('abc01')['section_id'], lab)
        self.assertEqual(len(memory_store.load_store('anna', section_ids=[lab])), 1)
        for table in ('jobs', 'fingerprints', 'sections'):
            with self.subTest(table=table):
                rows = sqlmigrate.parse(backup)
                if table == 'jobs':
                    rows['jobs'][0]['data']['owner'] = 'boris'
                elif table == 'fingerprints':
                    rows['fingerprints'][0]['section_id'] = '0' * 32
                else:
                    next(row for row in rows['sections'] if row['section_id'] == course)['owner'] = 'boris'
                with self.assertRaises(ValueError):
                    sqlmigrate.restore(rows, replace=True)
                self.assertEqual(sections.load(), before)
                self.assertEqual(job_store.get('abc01')['owner'], 'anna')

    def test_full_restore_accepts_pre_sections_sql_and_unfiles_legacy_history(self):
        job_store.save('abc01', {'owner': 'anna', 'status': 'done'})
        text, meta = sqlmigrate.dump().split('-- ALENA rows ')
        counts = json.loads(meta.splitlines()[0])
        del counts['sections']
        legacy = (text.replace('DELETE FROM sections;', '') +
                  '-- ALENA rows ' + json.dumps(counts) + '\nCOMMIT;\n')
        self.create('Поздний раздел')
        sqlmigrate.restore_file(legacy, replace=True)
        self.assertEqual(sections.load(), {})
        self.assertEqual(job_store.get('abc01'), {'owner': 'anna', 'status': 'done'})

    def test_move_or_removal_is_blocked_while_active_and_rolls_back_on_failure(self):
        sid = self.create('Проверяем')
        job = {'owner': 'anna', 'status': 'processing', 'section_id': sid, 'beat': time.time()}
        job_store.save('abc01', job)
        section = '/api/v1/sections/' + sid
        res = self.client.patch('/api/v1/jobs/abc01/section', headers=self.headers, json={'section_id': ''})
        self.assertEqual(res.status_code, 409)
        self.assertEqual(self.client.delete(section, headers=self.headers).status_code, 409)
        self.assertEqual(self.client.get('/jobs/active').json[0]['section_label'], 'Проверяем')
        job_store.save('abc01', dict(job, status='done'))
        memory_store.add_reports([{'filename': 'report.pdf'}], 'abc01', 'anna', section_id=sid)
        with (patch.dict(web.app.config, TESTING=True), patch.object(sections, 'delete', side_effect=OSError),
              self.assertRaises(OSError)):
            self.client.delete(section, headers=self.headers)
        self.assertEqual(job_store.get('abc01')['section_id'], sid)
        self.assertEqual(len(memory_store.load_store('anna', section_ids=[sid])), 1)
        self.assertIn(sid, sections.load())

    def test_group_export_keeps_own_hierarchy_and_hides_colleagues_sections(self):
        teams.create_team('Общий архив', ['anna', 'boris'])
        course = self.create('Сети')
        lab = self.create('Практика', course)
        self.create('Пустой', course)
        personal = self.create('Чужой курс', client=self.other)
        for owner, sid in [('anna', lab), ('boris', personal)]:
            memory_store.add_reports([{'filename': 'work.pdf'}], 'abc01', owner, section_id=sid)
        for url in ('/base', '/base/export?format=csv', '/memory', '/api/v1/memory'):
            with self.client.get(url) as res:
                body = str(res.json) if res.is_json else res.get_data(as_text=True)
                self.assertIn('Сети / Практика', body)
                self.assertNotIn('Чужой курс', body)
                self.assertNotIn(personal, body)
        with self.client.get('/base/export?format=json') as res:
            raw = res.data
            self.assertEqual(res.json['count'], 2)
            self.assertEqual({row['section_id'] for row in res.json['sections']}, {course, lab})
            self.assertNotIn(personal.encode(), raw)
        rows = web._fingerprint_rows(io.BytesIO(raw))
        self.assertEqual(sqlmigrate.restore(rows)['fingerprints'], 0)
        self.assertEqual(len(memory_store.load_store('boris', section_ids=[personal])), 1)
        memory_store.clear_store('anna')
        sections.delete(lab)
        self.assertEqual(sqlmigrate.restore(rows)['fingerprints'], 1)
        self.assertEqual(sections.load()[lab]['parent_id'], course)
        self.assertEqual(len(memory_store.load_store('anna', section_ids=[lab])), 1)
