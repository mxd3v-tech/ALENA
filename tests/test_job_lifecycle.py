import errno
import threading
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from checker import accounts, db, job_store, memory_store
from tests.test_regressions import web, _user


class JobLifecycleTests(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.reports = self.root / 'reports'
        self.reports.mkdir()
        self.enterContext(patch.object(web, 'REPORTS_DIR', self.reports))
        self.enterContext(patch.object(web, 'jobs', {}))
        self.enterContext(patch.object(db, 'DB_ENABLED', False))
        self.enterContext(patch.object(job_store, 'STORE_DIR', self.root / 'jobs'))
        self.enterContext(patch.object(job_store, 'STORE_PATH', self.root / 'jobs.json'))
        self.enterContext(patch.object(accounts, 'USERS_PATH', self.root / 'users.json'))
        self.enterContext(patch.object(memory_store, 'STORE_PATH', self.root / 'fingerprints.json'))
        self.upload = self.root / 'upload'
        self.upload.mkdir()
        (self.upload / 'work.pdf').touch()

    def launch(self):
        return web._launch(str(self.upload), 0.6, _user(), use_memory=False)

    def completed(self, jid='abcde', owner='teacher'):
        data = {'owner': owner, 'status': 'done'}
        job_store.save(jid, data)
        web.jobs[jid] = data
        path = self.reports / f'{jid}.html'
        path.write_text(jid)
        memory_store.add_reports([{'filename': jid + '.pdf'}], jid, owner)
        return path

    def test_bulk_clear_rolls_back_history_reports_live_jobs_and_fingerprints(self):
        first = self.completed()
        second = self.completed('fedcb', 'colleague')
        original = job_store.load_all()
        fingerprints = memory_store.load_store()
        clear_store = memory_store.clear_store

        def fail_after_clear(owner):
            clear_store(owner)
            self.assertFalse(first.exists())
            self.assertIsNone(job_store.get('abcde'))
            raise OSError('disk full')

        for owner in ('teacher', None):
            with (self.subTest(owner=owner), web.app.test_request_context(),
                  patch.object(memory_store, 'clear_store', side_effect=fail_after_clear),
                  self.assertRaises(OSError)):
                web._clear_jobs(owner, 'own' if owner else 'all')
            self.assertEqual(job_store.load_all(), original)
            self.assertEqual(web.jobs, original)
            self.assertEqual(memory_store.load_store(), fingerprints)
            self.assertEqual(first.read_text(), 'abcde')
            self.assertEqual(second.read_text(), 'fedcb')
            self.assertFalse(list(self.reports.glob('.alena-restore-*')))

        with web.app.test_request_context():
            self.assertEqual(web._clear_jobs('teacher', 'own').json['cleared'], 1)
        self.assertFalse(first.exists())
        self.assertTrue(second.exists())
        self.assertEqual(set(web.jobs), {'fedcb'})
        self.assertEqual(set(job_store.load_all()), {'fedcb'})
        self.assertFalse(memory_store.load_store('teacher'))
        self.assertTrue(memory_store.load_store('colleague'))

    def test_single_delete_rolls_back_on_failure_and_preserves_fingerprints_on_success(self):
        report = self.completed()
        fingerprints = memory_store.load_store()
        delete = job_store.delete

        def fail_after_delete(jid):
            self.assertTrue(web.jobs_lock.locked())
            self.assertTrue(delete(jid))
            raise OSError('disk full')

        with web.app.test_request_context():
            web.g.user = _user()
            with patch.object(job_store, 'delete', side_effect=fail_after_delete), self.assertRaises(OSError):
                web._delete_job('abcde')
            self.assertEqual(job_store.get('abcde'), web.jobs['abcde'])
            self.assertEqual(report.read_text(), 'abcde')
            self.assertTrue(web._delete_job('abcde').json['ok'])
        self.assertIsNone(job_store.get('abcde'))
        self.assertNotIn('abcde', web.jobs)
        self.assertFalse(report.exists())
        self.assertEqual(memory_store.load_store(), fingerprints)

    def test_failed_second_report_move_restores_the_first_file(self):
        first = self.completed()
        second = self.completed('fedcb')
        original = Path.replace
        moved = []

        def replace(path, dest):
            if path.parent == self.reports and path.suffix == '.html':
                if moved:
                    raise OSError('permission denied')
                moved.append(path)
            return original(path, dest)

        with (web.app.test_request_context(), patch.object(Path, 'replace', replace),
              self.assertRaisesRegex(OSError, 'permission denied')):
            web._clear_jobs('teacher', 'own')
        self.assertEqual(len(moved), 1)
        self.assertEqual(job_store.load_all(), web.jobs)
        self.assertEqual(first.read_text(), 'abcde')
        self.assertEqual(second.read_text(), 'fedcb')
        self.assertEqual(len(memory_store.load_store()), 2)

    def test_initial_write_failure_releases_upload_and_live_state(self):
        with (patch.object(job_store.jsonstore, 'write_json',
                           side_effect=OSError(errno.ENOSPC, 'disk full')),
              patch.object(threading.Thread, 'start') as start):
            job_id, error, status = self.launch()
        self.assertIsNone(job_id)
        self.assertTrue(error)
        self.assertEqual(status, 500)
        start.assert_not_called()
        self.assertFalse(self.upload.exists())
        self.assertFalse(web.jobs)
        self.assertFalse(job_store.load_all())

    def test_failed_thread_start_releases_id_and_upload(self):
        with patch.object(threading.Thread, 'start', side_effect=RuntimeError('thread limit')):
            self.assertEqual(self.launch()[2], 500)
        self.assertFalse(self.upload.exists())
        self.assertFalse(web.jobs)
        self.assertFalse(job_store.load_all())

    def test_collision_preserves_existing_record_and_orphan_report(self):
        existing, orphan, fresh = 'aaaaa', 'bbbbb', 'ccccc'
        old = {'owner': 'another', 'status': 'done'}
        job_store.save(existing, old)
        report = self.reports / f'{orphan}.html'
        report.write_text('earlier report')
        with (patch.object(web.uuid, 'uuid4', side_effect=[
                SimpleNamespace(hex=key.ljust(32, '0')) for key in (existing, orphan, fresh)]),
              patch.object(threading.Thread, 'start')):
            self.assertEqual(self.launch(), (fresh, None, 200))
        self.assertEqual(job_store.get(existing), old)
        self.assertIsNone(job_store.get(orphan))
        self.assertEqual(report.read_text(), 'earlier report')
        self.assertEqual(job_store.get(fresh)['owner'], 'teacher')
        self.assertEqual(list(web.jobs), [fresh])

    def test_retained_fingerprint_keeps_an_old_id_reserved(self):
        memory_store.add_reports([{'filename': 'past.pdf'}], 'abcde', 'teacher')
        with (patch.object(web.uuid, 'uuid4', side_effect=[
                SimpleNamespace(hex='abcde'), SimpleNamespace(hex='fedcb')]),
              patch.object(threading.Thread, 'start')):
            self.assertEqual(self.launch(), ('fedcb', None, 200))
        self.assertIsNone(job_store.get('abcde'))
        self.assertTrue(memory_store.references_job('abcde'))

    def test_error_is_evicted_and_readable_from_storage(self):
        with patch.object(threading.Thread, 'start'):
            job_id, _, _ = self.launch()
        with patch.object(web, '_collect_docs', side_effect=ValueError('broken')):
            web._process_job(job_id, str(self.upload), 0.6, 'teacher')
        self.assertNotIn(job_id, web.jobs)
        self.assertEqual(web._find_job(job_id)['status'], 'error')
        self.assertFalse(self.upload.exists())

    def test_cancel_accepted_while_rendering_discards_result(self):
        with patch.object(threading.Thread, 'start'):
            job_id, _, _ = self.launch()
        rendering, resume = threading.Event(), threading.Event()

        def render(*args, **kwargs):
            rendering.set()
            if not resume.wait(5):
                raise RuntimeError('test renderer timed out')
            return '<html>ready</html>'

        work = {'path': 'work.pdf', 'filename': 'work.pdf', 'full_text': 'text'}
        with (patch.object(web, 'extract_report', return_value=work),
              patch.object(web, 'check_gost', return_value=[]),
              patch.object(web, 'generate_html_report', side_effect=render),
              patch.object(accounts, 'user_by_api_key', return_value=_user(use_api=True))):
            worker = threading.Thread(target=web._process_job,
                                      args=(job_id, str(self.upload), 0.6, 'teacher'),
                                      kwargs={'use_memory': False})
            worker.start()
            try:
                self.assertTrue(rendering.wait(5))
                client = web.app.test_client()
                url = f'/api/v1/jobs/{job_id}/cancel'
                response = client.post(url, headers={'X-API-Key': 'test'})
                self.assertEqual(response.status_code, 200)
                self.assertTrue(response.json['ok'])
            finally:
                resume.set()
                worker.join(5)
            self.assertFalse(worker.is_alive())
            self.assertEqual(client.post(url, headers={'X-API-Key': 'test'}).status_code, 409)

        self.assertNotIn(job_id, web.jobs)
        self.assertEqual(job_store.get(job_id)['status'], 'cancelled')
        self.assertFalse(memory_store.load_store())
        self.assertFalse(list(self.reports.iterdir()))
        self.assertFalse(self.upload.exists())
