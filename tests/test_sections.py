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
        teams.create_team('Группа', ['anna', 'boris'], sharing='all')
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
        teams.create_team('Общий архив', ['anna', 'boris'], sharing='all')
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

    def group(self, name='Кафедра', **kwargs):
        return teams.create_team(name, ['anna', 'boris'], managers=['anna'], **kwargs)['team_id']

    def shared(self, team_id, name, parent='', client=None):
        res = (client or self.client).post('/api/v1/sections', headers=self.headers,
                                          json=dict(name=name, parent_id=parent, team_id=team_id))
        self.assertEqual(res.status_code, 201, res.json)
        self.assertEqual((res.json['owner'], res.json['team_id']), ('', team_id))
        return res.json['section_id']

    def test_group_picker_renders_only_members_and_looks_up_other_users_on_demand(self):
        admin = self.teacher('carol', role='admin')
        accounts.save_user(dict(accounts.get_user('boris'), fio='Борис Семёнов'))
        tid = teams.create_team('Кафедра', ['anna'], managers=['anna'])['team_id']
        html = admin.get('/admin/teams').get_data(as_text=True)
        self.assertIn('id="member-search-new"', html)
        self.assertIn(f'id="member-search-{tid}"', html)
        self.assertIn('type="hidden" name="members" value="anna"', html)
        self.assertRegex(html, r'name="managers" value="anna"[^>]+checked')
        self.assertNotIn('Борис Семёнов', html)
        self.assertNotIn('boris', html)

        url = '/admin/teams/search'
        headers = {'Accept': 'application/json'}
        self.assertEqual(web.app.test_client().get(url, headers=headers).status_code, 401)
        self.assertEqual(self.client.get(url, headers=headers).status_code, 403)
        empty = dict(users=[], more=False)
        for q in ('', '   ', 'нет совпадений'):
            self.assertEqual(admin.get(url, query_string={'q': q}).json, empty)
        for q in ('СЕМЕН боР', '  bOrI  ', 'семён BORIS'):
            result = admin.get(url, query_string={'q': q})
            self.assertEqual(result.json, dict(users=[dict(login='boris', fio='Борис Семёнов')], more=False))
            self.assertTrue(result.cache_control.no_store)
        accounts.delete_user('boris')
        self.assertEqual(admin.get(url + '?q=boris').json, empty)

    def test_group_picker_limits_matches_and_prioritizes_an_exact_login(self):
        admin = self.teacher('carol', role='admin')
        for i in range(12):
            self.teacher(f'aanna{i}')
        result = admin.get('/admin/teams/search?q=ANNA').json
        self.assertTrue(result['more'])
        self.assertEqual(len(result['users']), 10)
        self.assertEqual(result['users'][0]['login'], 'anna')

    def test_group_management_and_course_membership_are_separate(self):
        admin = self.teacher('carol', role='admin', run_checks=False)
        outsider = self.teacher('dave', see_all=True)
        create = '/admin/teams/create'
        response = admin.post(create, headers=self.headers, data=dict(
            name='Рабочая', members=['anna', 'boris'], managers=['anna', 'dave']))
        self.assertEqual(response.status_code, 302)
        [team] = teams.load_teams().values()
        tid = team['team_id']
        self.assertEqual(team['sharing'], 'sections')
        self.assertEqual(team['managers'], ['anna'])
        self.assertTrue(self.client.get('/api/v1/section-groups').json[0]['can_edit'])
        self.assertFalse(self.other.get('/api/v1/section-groups').json[0]['can_edit'])
        course = self.shared(tid, 'Сети', client=admin)
        task = self.create('ЛР 1', course)
        self.assertEqual(sections.load()[task]['team_id'], tid)
        personal = self.create('Сети')
        self.assertEqual(len(self.other.get('/api/v1/sections').json), 2)
        self.assertEqual(outsider.get('/api/v1/sections').json, [])
        self.assertEqual(admin.get('/new?section_id=' + task).status_code, 403)
        self.assertEqual(outsider.get('/new?section_id=' + task).status_code, 404)
        for client, expected in [(self.other, 403), (outsider, 404)]:
            url = '/api/v1/sections'
            self.assertEqual(client.post(url, headers=self.headers,
                                         json=dict(name='x', team_id=tid)).status_code, expected)
            self.assertEqual(client.patch(url + '/' + task, headers=self.headers,
                                          json={'name': 'y'}).status_code, expected)
            self.assertEqual(client.delete(url + '/' + task, headers=self.headers).status_code, expected)
        for parent, target in [(personal, tid), (course, ''), (course, self.group('Другие')), (task, tid)]:
            res = self.client.post('/api/v1/sections', headers=self.headers,
                                   json=dict(name='bad', team_id=target, parent_id=parent))
            self.assertEqual(res.status_code, 400)
        for client in (admin, self.client, self.other):
            text = client.get('/sections?team_id=' + tid).get_data(as_text=True)
            self.assertIn('ЛР 1', text)
            self.assertEqual('data-rename-section=' in text, client is not self.other)
            self.assertEqual('/new?section_id=' + task in text, client is not admin)
        self.assertIn('Сети', admin.get('/admin/teams').get_data(as_text=True))
        self.assertEqual(outsider.get('/sections?team_id=' + tid).status_code, 404)
        self.assertNotIn('id="section-create"', self.client.get('/').get_data(as_text=True))
        self.assertIn('id="section-create"', self.client.get('/sections').get_data(as_text=True))

    def test_assignment_course_archive_and_batch_are_independent_of_filing(self):
        tid = self.group()
        course = self.shared(tid, 'Базы данных')
        first = self.shared(tid, 'Таблицы', course)
        second = self.shared(tid, 'Запросы', course)
        other_course = self.shared(tid, 'Сети')
        private = self.create('Личное', client=self.other)
        pdf = submission(' '.join(f'exercise{i}' for i in range(90)))

        def run(client, student, sid, **params):
            return self.finish(client.post('/api/v1/jobs', headers=self.headers, data={
                'section_id': sid, 'files': (io.BytesIO(pdf), student + '.pdf'), **params}))

        jid, _ = run(self.other, 'Иванов Иван Иванович', first, mode='gost_only')
        run(self.other, 'Волков Иван Иванович', second)
        run(self.other, 'Орлов Иван Иванович', other_course)
        run(self.other, 'Петров Пётр Петрович', private)
        self.assertEqual(self.client.get('/api/v1/jobs?section_id=' + course).json, {})
        self.assertEqual(self.client.get('/report/' + jid).status_code, 403)
        self.assertEqual(self.client.get('/api/v1/jobs/' + jid).status_code, 403)
        self.assertEqual(len(self.client.get('/api/v1/memory').json), 3)
        self.assertEqual(sections.Access('anna').counts(tid)[1][course], 2)
        for choice, count in [('section', 1), ('course', 2), ('all', 3), ('batch', 0)]:
            _, result = run(self.client, 'Сидоров Лев Петрович', first,
                            comparison_scope=choice, save_memory='0')
            self.assertEqual((result['text_pairs'], result['img_pairs']), (count, count))
            self.assertEqual(result['section_id'], first)
            self.assertEqual(result['comparison_scope'], choice)
        _, result = run(self.client, 'Сидоров Лев Петрович', first, comparison_scope='all', use_memory='0')
        self.assertFalse(result['use_memory'])
        self.assertEqual(result['section_at_run'], 'Кафедра / Базы данных / Таблицы')
        self.assertEqual(len(memory_store.load_store('anna', section_ids=[first])), 1)
        for choice, sid in [('course', ''), ('section', ''), ('other', first)]:
            res = self.client.post('/upload', headers=self.headers, data={
                'section_id': sid, 'files': (io.BytesIO(pdf), 'a.pdf'), 'comparison_scope': choice})
            self.assertEqual(res.status_code, 400)

    def test_restricted_exports_and_overlapping_groups(self):
        tid = self.group()
        sid = self.shared(tid, 'Общее')
        own = self.create('Чужая дисциплина', client=self.other)
        hidden_team = teams.create_team('Другая кафедра', ['boris'], managers=['boris'])
        foreign = self.shared(hidden_team['team_id'], 'Скрытый курс', client=self.other)
        for i, section in enumerate((sid, own, foreign, '')):
            memory_store.add_reports([{'filename': f'file{i}.pdf'}], 'abc0' + str(i),
                                     'boris', section_id=section)
        for url in ('/base', '/base/export?format=csv', '/memory', '/api/v1/memory'):
            with self.client.get(url) as res:
                body = str(res.json) if res.is_json else res.get_data(as_text=True)
                self.assertIn('Кафедра / Общее', body)
                self.assertIn('file0.pdf', body)
                self.assertNotIn('file1.pdf', body)
                self.assertNotIn('file2.pdf', body)
                self.assertNotIn('file3.pdf', body)
        with self.client.get('/base/export?format=json') as res:
            self.assertEqual(res.json['count'], 1)
            self.assertEqual([s['section_id'] for s in res.json['sections']], [sid])
            self.assertNotIn(own.encode(), res.data)
            rows = web._fingerprint_rows(io.BytesIO(res.data))
        self.assertEqual(sqlmigrate.restore(rows)['fingerprints'], 0)
        self.group('Старая группа', sharing='all')
        with self.client.get('/base/export?format=json') as res:
            self.assertEqual(res.json['count'], 4)
            self.assertNotIn(foreign.encode(), res.data)
            self.assertNotIn(own.encode(), res.data)
            self.assertNotIn(hidden_team['team_id'].encode(), res.data)
            self.assertEqual([s['section_id'] for s in res.json['sections']], [sid])
        self.assertEqual(len(sections.Access('anna').archive(sid)), 1)

    def test_removal_of_member_and_group_keeps_checks_and_retained_fingerprints(self):
        admin = self.teacher('carol', role='admin')
        tid = self.group()
        course = self.shared(tid, 'Курс')
        sid = self.shared(tid, 'Практика', course)
        for i, owner in enumerate(('anna', 'boris')):
            jid = 'abc0' + str(i)
            job_store.save(jid, dict(owner=owner, section_id=sid, section_at_run='Практика', status='done'))
            memory_store.add_reports([{'filename': 'work.pdf'}], jid, owner, section_id=sid)
        memory_store.add_reports([{'filename': 'old.pdf'}], 'abc02', 'boris', section_id=course)
        url = '/admin/teams/' + tid
        form = dict(name='Кафедра', members=['anna'], managers=['anna'], sharing='sections')
        job_store.save('abc03', dict(owner='boris', section_id=sid, status='processing', beat=time.time()))
        for action in ('save', 'delete'):
            res = admin.post(url + '/' + action, data=form, headers=self.headers)
            self.assertEqual(res.status_code, 409)
            self.assertEqual(job_store.get('abc01')['section_id'], sid)
            self.assertIn('boris', teams.get_team(tid)['members'])
        job_store.delete('abc03')
        self.assertEqual(admin.post(url + '/save', data=form, headers=self.headers).status_code, 302)
        self.assertEqual(job_store.get('abc00')['section_id'], sid)
        self.assertNotIn('section_id', job_store.get('abc01'))
        self.assertEqual(job_store.get('abc01')['section_at_run'], 'Практика')
        self.assertEqual(len(self.other.get('/api/v1/memory').json), 2)
        self.assertEqual(len(self.client.get('/api/v1/memory').json), 1)
        self.assertEqual(self.other.get('/new?section_id=' + sid).status_code, 404)
        self.assertEqual(admin.post(url + '/delete', headers=self.headers).status_code, 302)
        self.assertEqual(sections.load(), {})
        self.assertEqual(teams.load_teams(), {})
        self.assertEqual(job_store.count(), 2)
        self.assertEqual(len(memory_store.load_store()), 3)
        self.assertTrue(all('section_id' not in e for e in memory_store.load_store().values()))

    def test_move_into_group_and_delete_section_keeps_other_owners(self):
        tid = self.group()
        sid = self.shared(tid, 'Курс')
        job_store.save('abc01', dict(owner='boris', status='done'))
        memory_store.add_reports([{'filename': 'b.pdf'}], 'abc01', 'boris')
        move = '/api/v1/jobs/abc01/section'
        self.assertEqual(self.client.patch(move, json={'section_id': sid}, headers=self.headers).status_code, 404)
        self.assertEqual(self.other.patch(move, json={'section_id': sid}, headers=self.headers).status_code, 200)
        self.assertEqual(len(self.client.get('/memory').json), 1)
        self.assertEqual(self.client.delete('/api/v1/sections/' + sid, headers=self.headers).status_code, 200)
        self.assertEqual(self.client.get('/memory').json, [])
        self.assertEqual(job_store.get('abc01')['owner'], 'boris')
        self.assertNotIn('section_id', job_store.get('abc01'))
        self.assertEqual(len(memory_store.load_store('boris')), 1)

    def test_group_backup_validates_owners_and_legacy_defaults(self):
        tid = self.group()
        sid = self.shared(tid, 'Курс')
        self.create('Личный')
        job_store.save('abc00', dict(owner='boris', status='done', section_id=sid))
        memory_store.add_reports([{'filename': 'test.pdf'}], 'abc00', 'boris', section_id=sid)
        backup = sqlmigrate.dump()
        self.assertEqual(sqlmigrate.restore_file(backup, replace=True)['sections'], 2)
        self.assertEqual(teams.get_team(tid)['managers'], ['anna'])
        self.assertEqual(teams.get_team(tid)['sharing'], 'sections')
        self.assertEqual(job_store.get('abc00')['section_id'], sid)
        for invalid in ('membership', 'manager', 'unknown', 'both'):
            rows = sqlmigrate.parse(backup)
            if invalid == 'membership':
                rows['teams'][0]['members'].remove('boris')
            elif invalid == 'manager':
                rows['teams'][0]['managers'].append('missing')
            elif invalid == 'unknown':
                rows['sections'][0]['team_id'] = 'unknown'
            else:
                next(r for r in rows['sections'] if r['section_id'] == sid)['owner'] = 'anna'
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                sqlmigrate.restore(rows, replace=True)
        legacy = sqlmigrate.parse(backup)
        legacy['teams'][0].pop('sharing')
        legacy['teams'][0].pop('managers')
        for section in legacy['sections']:
            section.pop('team_id')
            if section['section_id'] == sid:
                section['owner'] = 'boris'
        sqlmigrate.restore(legacy, replace=True)
        self.assertEqual(teams.get_team(tid)['sharing'], 'all')
        self.assertEqual(len(sections.Access('anna').archive()), 1)
        self.assertEqual(sections.load('boris')[sid]['team_id'], '')

    def test_changing_sharing_and_removing_a_user_rechecks_access(self):
        admin = self.teacher('carol', role='admin')
        tid = self.group()
        sid = self.shared(tid, 'Сети')
        job_store.save('abc01', dict(owner='boris', section_id=sid, status='done'))
        memory_store.add_reports([{'filename': 'shared.pdf'}], 'abc01', 'boris', section_id=sid)
        memory_store.add_reports([{'filename': 'private.pdf'}], 'abc02', 'boris')
        for sharing, count in [('all', 2), ('sections', 1)]:
            form = dict(name='Сети', members=['anna', 'boris'], managers=['boris'], sharing=sharing)
            url = f'/admin/teams/{tid}/save'
            self.assertEqual(admin.post(url, data=form, headers=self.headers).status_code, 302)
            self.assertEqual(len(self.client.get('/memory').json), count)
            self.assertEqual(len(sections.Access('anna').archive()), count)
            self.assertEqual(len(sections.Access('anna').archive(sid)), 1)
        self.assertEqual(self.client.delete('/api/v1/sections/' + sid, headers=self.headers).status_code, 403)
        self.assertEqual(admin.post('/admin/users/boris/delete', headers=self.headers).status_code, 302)
        self.assertEqual(teams.get_team(tid)['managers'], [])
        self.assertEqual(self.client.get('/memory').json, [])
        self.assertNotIn('section_id', job_store.get('abc01'))
        self.assertEqual(len(memory_store.load_store('boris')), 2)
        self.assertTrue(all('section_id' not in e for e in memory_store.load_store('boris').values()))

    def test_partial_upload_cannot_file_after_membership_is_revoked(self):
        admin = self.teacher('carol', role='admin')
        tid = self.group()
        sid = self.shared(tid, 'Сети')
        uid = self.other.post('/upload/start', headers=self.headers).json['upload_id']
        res = self.other.post('/upload/part', headers=self.headers, data={
            'upload_id': uid, 'idx': '0', 'name': 'work.pdf', 'offset': '0',
            'chunk': (io.BytesIO(submission('example')), 'part')})
        self.assertEqual(res.status_code, 200)
        admin.post(f'/admin/teams/{tid}/save', headers=self.headers,
                   data=dict(name='Кафедра', members=['anna'], managers=['anna']))
        res = self.other.post('/upload/finish', headers=self.headers,
                              data=dict(upload_id=uid, section_id=sid, comparison_scope='all'))
        self.assertEqual(res.status_code, 400)
        self.assertFalse(web.uploads)
        self.assertEqual(job_store.count(), 0)
        self.assertEqual(memory_store.load_store(), {})

    def test_merge_cannot_orphan_retained_group_fingerprints(self):
        tid = self.group()
        sid = self.shared(tid, 'Сети')
        memory_store.add_reports([{'filename': 'old.pdf'}], 'abc01', 'boris', section_id=sid)
        update = dict(teams.get_team(tid), name='Новое название')
        sqlmigrate.restore({'teams': [update]})
        self.assertEqual(teams.get_team(tid)['name'], 'Новое название')
        update['members'] = ['anna']
        with self.assertRaises(ValueError):
            sqlmigrate.restore({'teams': [update]})
        self.assertIn('boris', teams.get_team(tid)['members'])
        self.assertEqual(len(sections.Access('anna').archive(sid)), 1)
