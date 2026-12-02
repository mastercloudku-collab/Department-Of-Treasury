import hashlib
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from werkzeug.security import generate_password_hash

from app import create_app
from storage_monitor import MIB


class StorageMonitorTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.database = Path(self.temporary.name) / 'business.sqlite3'
        self.app = create_app({'TESTING': True, 'AUTH_REQUIRED': False, 'SECRET_KEY': 'storage-test',
                               'DATABASE': str(self.database)})
        self.client = self.app.test_client()
        self.monitor = self.app.extensions['storage_monitor']
        self.client.get('/?page=log_cache')
        with self.client.session_transaction() as session:
            self.csrf = session['csrf']

    def test_capacity_warnings_and_supporting_file_sizes(self):
        for percent, expected in ((60, 'healthy'), (80, 'warning'), (90, 'critical')):
            disk = SimpleNamespace(total=100 * 1024 * MIB, used=percent * 1024 * MIB,
                                   free=(100-percent) * 1024 * MIB)
            self.monitor.invalidate()
            with patch('storage_monitor.shutil.disk_usage', return_value=disk):
                result = self.client.get('/storage/status')
            self.assertEqual(result.status_code, 200)
            self.assertEqual(result.json['percent'], percent)
            self.assertEqual(result.json['state'], expected)
            self.assertNotIn(str(self.database), str(result.json))
        fake = Path(self.temporary.name) / 'size.sqlite3'
        for suffix, length in (('', 100), ('-wal', 20), ('-shm', 10), ('-journal', 5)):
            Path(str(fake) + suffix).write_bytes(b'x' * length)
        self.assertEqual(self.monitor.database_bytes(fake), 135)
        self.monitor.invalidate()
        with patch('storage_monitor.shutil.disk_usage', return_value=SimpleNamespace(total=1000*MIB, used=940*MIB, free=60*MIB)):
            self.assertEqual(self.monitor.snapshot()['state'], 'critical')

    def test_sampling_is_cached_and_does_not_fill_activity_history(self):
        self.monitor.invalidate()
        disk = SimpleNamespace(total=1000*MIB, used=500*MIB, free=500*MIB)
        with patch('storage_monitor.shutil.disk_usage', return_value=disk) as usage:
            for _ in range(4):
                self.assertEqual(self.client.get('/storage/status').status_code, 200)
            self.assertEqual(usage.call_count, 1)
            self.client.get('/storage/status?refresh=1')
            self.assertEqual(usage.call_count, 2)
        with closing(self.app.extensions['log_cache'].connect()) as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM activity_log').fetchone()[0], 0)

    def test_missing_capacity_is_explicit_and_maintenance_page_remains_available(self):
        self.monitor.invalidate()
        with patch('storage_monitor.shutil.disk_usage', side_effect=OSError('unavailable')):
            self.assertEqual(self.client.get('/storage/status').status_code, 503)
            response = self.client.get('/?page=log_cache')
        self.assertEqual(response.status_code, 200)
        self.assertIn('Kapasitas disk belum dapat diperiksa', response.get_data(as_text=True))

    def test_compaction_reclaims_deleted_space_and_preserves_live_rows(self):
        with closing(sqlite3.connect(self.database)) as db:
            with db:
                db.execute('CREATE TABLE storage_fixture(id INTEGER PRIMARY KEY, content BLOB)')
                db.executemany('INSERT INTO storage_fixture VALUES (?,?)', [(i, b'keep' * (256*1024)) for i in (1,2,3)])
                db.execute('DELETE FROM storage_fixture WHERE id > 1')
                db.execute("INSERT INTO transactions(date,description,type,category,amount) VALUES ('2026-11-04','Keep','income','Penjualan',100)")
            db.execute('PRAGMA wal_checkpoint(TRUNCATE)')
        before = self.monitor.database_bytes(self.database)
        response = self.client.post('/maintenance/storage/compact', data={'csrf': self.csrf})
        self.assertEqual(response.status_code, 303)
        self.assertLess(self.monitor.database_bytes(self.database), before)
        with closing(sqlite3.connect(self.database)) as db:
            self.assertEqual(db.execute('SELECT id,length(content) FROM storage_fixture').fetchall(), [(1, 1024*1024)])
            self.assertEqual(db.execute('SELECT description,amount FROM transactions').fetchall(), [('Keep',100)])
            self.assertEqual(db.execute('PRAGMA integrity_check').fetchone()[0], 'ok')
        result = self.client.get('/storage/status').json
        self.assertGreater(result['last_cleanup']['freed_bytes'], MIB)

    def test_compaction_refuses_insufficient_space_and_requires_csrf_post(self):
        self.assertEqual(self.client.get('/maintenance/storage/compact').status_code, 405)
        self.assertEqual(self.client.post('/maintenance/storage/compact').status_code, 400)
        before = self.database.read_bytes()
        with patch('storage_monitor.shutil.disk_usage', return_value=SimpleNamespace(total=1000*MIB, used=1000*MIB, free=0)):
            response = self.client.post('/maintenance/storage/compact', data={'csrf': self.csrf}, follow_redirects=True)
        self.assertIn('ruang sementara tidak cukup', response.get_data(as_text=True))
        self.assertEqual(self.database.read_bytes(), before)

    def test_login_is_required_and_staff_cannot_compact(self):
        self.app.config['AUTH_REQUIRED'] = True
        self.assertEqual(self.app.test_client().get('/storage/status').status_code, 303)
        password_hash = generate_password_hash('storage-test-password')
        with closing(sqlite3.connect(self.database)) as db:
            with db:
                db.execute("INSERT INTO access_authorizations(otorisasi,akses,user_name,password_hash) VALUES ('STAFF','All Menu','staff',?)", (password_hash,))
        with self.client.session_transaction() as session:
            session['user_id'] = 1
            session['auth_source'] = 'authorization'
            session['auth_version'] = hashlib.sha256(password_hash.encode()).hexdigest()
        self.assertEqual(self.client.get('/storage/status').status_code, 200)
        self.assertEqual(self.client.post('/maintenance/storage/compact', data={'csrf': self.csrf}).status_code, 403)

    def test_log_cleanup_reports_real_disk_reduction(self):
        with closing(self.app.extensions['log_cache'].connect()) as db:
            with db:
                db.executemany('INSERT INTO activity_log(occurred,actor,method,target,status,duration_ms) VALUES (0,?,\'GET\',?,200,1)',
                               [('Owner'*20, 'Old activity'*15)] * 1000)
        self.client.post('/maintenance/logs/clear', data={'csrf': self.csrf})
        result = self.client.get('/storage/status').json['last_cleanup']
        self.assertEqual(result['kind'], 'Penghapusan log')
        self.assertGreater(result['freed_bytes'], 0)
        self.assertEqual(result['freed_bytes'], result['before_bytes'] - result['after_bytes'])


if __name__ == '__main__':
    unittest.main()
