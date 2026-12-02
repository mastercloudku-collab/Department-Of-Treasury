import hashlib
import io
import os
import runpy
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
from unittest.mock import MagicMock

from openpyxl import load_workbook

ROOT = Path(__file__).resolve().parents[1]


class CPanelPassengerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.database = str(Path(self.temp.name) / 'data' / 'buku.sqlite3')
        self.environment = {key: value for key, value in os.environ.items() if not key.startswith('BUKU_')}
        self.environment.update(BUKU_SECRET_KEY='cpanel-test-secret-' + 'x' * 48,
                                BUKU_DATABASE=self.database, BUKU_LIVE_RELOAD='1')

    def tearDown(self):
        self.temp.cleanup()

    def load(self, **overrides):
        with patch.dict(os.environ, {**self.environment, **overrides}, clear=True):
            app = runpy.run_path(str(ROOT / 'passenger_wsgi.py'))['application']
            app.config['TESTING'] = True
            return app

    def test_passenger_forces_production_and_disables_development_reload(self):
        app = self.load(BUKU_ENV='local')
        self.assertTrue(app.config['PRODUCTION'])
        self.assertTrue(app.config['SESSION_COOKIE_SECURE'])
        self.assertFalse(app.config['LIVE_RELOAD'])
        self.assertTrue(app.config['AUTH_REQUIRED'])
        client = app.test_client()
        self.assertEqual(client.get('/healthz', base_url='https://mastercloud.biz.id').json, {'status': 'ok'})
        self.assertEqual(client.get('/__dev/revision', base_url='https://mastercloud.biz.id').status_code, 404)
        response = app.test_client().get('/login', base_url='https://mastercloud.biz.id')
        self.assertEqual(response.status_code, 200)
        self.assertIn('Secure;', response.headers['Set-Cookie'])

    def test_passenger_requires_a_real_secret(self):
        for secret in ('', 'short'):
            with self.assertRaises(RuntimeError):
                self.load(BUKU_SECRET_KEY=secret)

    def test_authenticated_template_download_with_native_file_wrapper(self):
        app = self.load()
        password_hash = 'isolated-owner-test-hash'
        with closing(sqlite3.connect(self.database)) as db, db:
            db.execute('INSERT INTO users(id, username, password_hash) VALUES(1, ?, ?)',
                       ('owner', password_hash))
        client = app.test_client()
        with client.session_transaction(base_url='https://mastercloud.biz.id') as session:
            session['user_id'] = 1
            session['auth_version'] = hashlib.sha256(password_hash.encode()).hexdigest()
        def native_wrapper(stream, block_size=8192):
            stream.fileno()
            return iter(lambda: stream.read(block_size), b'')
        response = client.get('/database/fbl5n_open_item/download.xlsx?template=1',
                              base_url='https://mastercloud.biz.id',
                              environ_overrides={'wsgi.file_wrapper': native_wrapper})
        self.assertEqual(response.status_code, 200)
        self.assertIn('Template_FBL5N_OPEN_ITEM.xlsx', response.headers['Content-Disposition'])
        workbook = load_workbook(io.BytesIO(response.data))
        self.assertEqual(workbook.sheetnames, ['Data', 'Petunjuk'])
        workbook.close()

    def test_passenger_requires_explicit_database_configuration(self):
        with self.assertRaisesRegex(RuntimeError, 'BUKU_DATABASE wajib diatur'):
            self.load(BUKU_DATABASE='')

    def test_urls_respect_passenger_subdirectory_mount(self):
        client = self.load().test_client()
        response = client.get('/login', base_url='https://mastercloud.biz.id', environ_overrides={'SCRIPT_NAME': '/akuntansi'})
        html = response.get_data(as_text=True)
        self.assertIn('/akuntansi/static/styles.css', html)
        self.assertIn('/akuntansi/static/login-factory.png', html)
        self.assertIn('/akuntansi/login/visual/factory', html)
        response = client.get('/', base_url='https://mastercloud.biz.id', environ_overrides={'SCRIPT_NAME': '/akuntansi'})
        self.assertEqual(response.location, '/akuntansi/login')

    def test_login_images_are_public_and_have_application_fallback(self):
        client = self.load().test_client()
        images = {'factory': 'login-factory.png', 'control-room': 'login-control-room.png',
                  'night': 'login-night.png', 'port': 'maskot bangun pelabuhan.png',
                  'finance': 'maskot analisi keuangan.png', 'team': 'maskot dengan perempuan.png',
                  'bridge': 'maskot bangun jembatan.png'}
        for key, filename in images.items():
            with self.subTest(image=key):
                expected = (ROOT / 'static' / filename).read_bytes()
                for path in ('/static/' + filename, '/login/visual/' + key):
                    with client.get(path, base_url='https://mastercloud.biz.id') as response:
                        self.assertEqual(response.status_code, 200)
                        self.assertEqual(response.mimetype, 'image/png')
                        self.assertEqual(response.data, expected)
        self.assertEqual(client.get('/login/visual/unknown', base_url='https://mastercloud.biz.id').status_code, 404)
        self.assertEqual(client.get('/login/visual/app.py', base_url='https://mastercloud.biz.id').status_code, 404)

    def test_restart_retains_database_and_uses_correct_template_directory(self):
        self.load()
        with closing(sqlite3.connect(self.database)) as db:
            with db:
                db.execute("INSERT INTO transactions(date,description,type,category,amount) VALUES('2026-10-15','Data cPanel','income','Penjualan',10000)")
        app = self.load()
        self.assertEqual(app.root_path, str(ROOT))
        self.assertEqual(app.test_client().get('/login', base_url='https://mastercloud.biz.id').status_code, 200)
        with closing(sqlite3.connect(self.database)) as db:
            self.assertEqual(db.execute('SELECT amount FROM transactions').fetchone()[0], 10000)

    def test_target_domain_is_allowed_and_other_hosts_are_rejected(self):
        app = self.load()
        self.assertEqual(app.config['TRUSTED_HOSTS'], ['mastercloud.biz.id'])
        client = app.test_client()
        self.assertEqual(client.get('/login', base_url='https://mastercloud.biz.id').status_code, 200)
        self.assertEqual(client.get('/login', base_url='https://other.example').status_code, 400)


class CPanelMariaDBConfigurationTests(unittest.TestCase):
    def test_socket_url_password_encoding_and_connection_timeout(self):
        from database_backend import connect
        with patch('pymysql.connect') as driver:
            connection = connect('mysql://cpanel_user:pa%40ss@localhost/cpanel_db?unix_socket=%2Fvar%2Frun%2Fmysqld.sock', timeout=3)
            options = driver.call_args.kwargs
            self.assertEqual(options['unix_socket'], '/var/run/mysqld.sock')
            self.assertEqual(options['password'], 'pa@ss')
            self.assertEqual(options['charset'], 'utf8mb4')
            self.assertEqual(options['connect_timeout'], 3)
            connection.close()

    def test_mariadb_hosting_check_does_not_require_postgres_driver(self):
        from scripts import check_cpanel
        database = MagicMock()
        database.execute.return_value.fetchone.side_effect = [
            (1,), ('11.4.13-MariaDB', 'utf8mb4', 'utf8mb4')]
        with patch.dict(os.environ, {'BUKU_DATABASE': 'mysql://test@localhost/test'}), \
                patch('sys.argv', ['check_cpanel.py']), \
                patch.object(check_cpanel, 'connect_database', return_value=database), \
                patch.object(check_cpanel.importlib.metadata, 'version', return_value='test') as versions, \
                patch('builtins.print'):
            check_cpanel.main()
        requested = [call.args[0] for call in versions.call_args_list]
        self.assertIn('PyMySQL', requested)
        self.assertNotIn('psycopg', requested)

    def test_cpanel_requirements_match_shared_versions(self):
        base = set((ROOT / 'requirements.txt').read_text(encoding='utf-8').splitlines())
        cpanel = {line for line in (ROOT / 'requirements-cpanel.txt').read_text(encoding='utf-8').splitlines()
                  if line and not line.startswith('#')}
        self.assertEqual(cpanel, {line for line in base if not line.startswith(('psycopg', 'waitress'))})


if __name__ == '__main__':
    unittest.main()
