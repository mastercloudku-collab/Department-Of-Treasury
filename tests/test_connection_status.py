import hashlib
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from werkzeug.security import generate_password_hash

from app import create_app
from connection_status import PROBE_BYTES


class ConnectionStatusTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.database = str(Path(self.temporary.name) / 'connection.sqlite3')
        self.app = create_app({'TESTING': True, 'DATABASE': self.database,
                               'SECRET_KEY': 'connection-test', 'AUTH_REQUIRED': False})
        self.client = self.app.test_client()

    def test_probes_are_small_fixed_and_not_cacheable_or_compressible(self):
        ping = self.client.get('/connection/ping')
        self.assertEqual(ping.json, {'status': 'ok', 'probe': 'sig-connection-v1'})
        self.assertIn('no-store', ping.headers['Cache-Control'])
        download = self.client.get('/connection/download?size=999999999')
        self.assertEqual(download.data, PROBE_BYTES)
        self.assertEqual(len(download.data), 128 * 1024)
        self.assertEqual(download.headers['Content-Length'], str(128 * 1024))
        self.assertEqual(download.headers['X-Connection-Probe'], 'sig-connection-v1')
        self.assertEqual(download.headers['Content-Encoding'], 'identity')
        self.assertIn('no-transform', download.headers['Cache-Control'])
        self.assertIn('no-store', download.headers['Cache-Control'])
        self.assertEqual(self.client.get('/connection/download').data, PROBE_BYTES)

    def test_probes_do_not_fill_activity_log_or_modify_business_data(self):
        with closing(sqlite3.connect(self.database)) as db:
            with db:
                db.execute('''INSERT INTO transactions(date,description,type,category,amount)
                    VALUES ('2026-11-04','Preserved','income','Penjualan',123)''')
        for _ in range(4):
            self.client.get('/connection/ping')
            self.client.get('/connection/download')
        with closing(self.app.extensions['log_cache'].connect()) as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM activity_log').fetchone()[0], 0)
        with closing(sqlite3.connect(self.database)) as db:
            self.assertEqual(db.execute('SELECT description,amount FROM transactions').fetchall(), [('Preserved', 123)])

    def test_both_probes_require_login_when_application_requires_login(self):
        self.app.config['AUTH_REQUIRED'] = True
        for path in ('/connection/ping', '/connection/download'):
            response = self.client.get(path)
            self.assertEqual(response.status_code, 303)
            self.assertEqual(response.location, '/login')
        password_hash = generate_password_hash('connection-test-password')
        with closing(sqlite3.connect(self.database)) as db:
            with db:
                db.execute('INSERT INTO users VALUES (1,?,?)', ('Owner', password_hash))
        with self.client.session_transaction() as session:
            session['user_id'] = 1
            session['auth_source'] = 'owner'
            session['auth_version'] = hashlib.sha256(password_hash.encode()).hexdigest()
        self.assertEqual(self.client.get('/connection/ping').status_code, 200)
        self.assertEqual(self.client.get('/connection/download').status_code, 200)

    def test_indicator_uses_mounted_urls_and_local_assets(self):
        response = self.client.get('/', environ_overrides={'SCRIPT_NAME': '/finance'})
        html = response.get_data(as_text=True)
        self.assertIn('data-ping-url="/finance/connection/ping"', html)
        self.assertIn('data-download-url="/finance/connection/download"', html)
        self.assertIn('/finance/static/connection-status.js', html)
        asset = self.client.get('/static/connection-status.js')
        self.assertEqual(asset.status_code, 200)
        asset.close()


if __name__ == '__main__':
    unittest.main()
