import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from werkzeug.security import generate_password_hash
from app import create_app


class DeploymentSecurityTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.database = str(Path(self.temp.name) / 'buku.sqlite3')
        self.config = {'TESTING': True, 'DATABASE': self.database, 'SECRET_KEY': 'x' * 64,
                       'AUTH_REQUIRED': True, 'SETUP_TOKEN': 'setup-token-for-tests'}
        self.app = create_app(self.config)
        self.client = self.app.test_client()

    def tearDown(self):
        self.temp.cleanup()

    def token(self):
        self.client.get('/login')
        with self.client.session_transaction() as session:
            return session['csrf']

    def setup(self, **overrides):
        data = {'csrf': self.token(), 'setup_token': 'setup-token-for-tests', 'username': 'pemilik',
                'password': 'test-password-1234', 'confirm_password': 'test-password-1234'}
        data.update(overrides)
        return self.client.post('/setup', data=data)

    def login(self, **overrides):
        with patch('app.new_captcha_code', return_value='ABCDEF'):
            csrf = self.token()
        with self.client.session_transaction() as session:
            challenge = session.get('login_captcha', {}).get('id', '')
        data = {'csrf': csrf, 'username': 'pemilik', 'password': 'test-password-1234',
                'captcha_id': challenge, 'captcha_answer': 'ABCDEF'}
        data.update(overrides)
        return self.client.post('/login', data=data)

    def test_anonymous_cannot_read_pages_or_export(self):
        for path in ('/', '/?page=reports', '/?page=journal', '/export.csv'):
            response = self.client.get(path)
            self.assertEqual(response.status_code, 303)
            self.assertEqual(response.location, '/login')
        self.assertEqual(self.client.get('/healthz').json, {'status': 'ok'})

    def test_anonymous_cannot_write_even_with_valid_csrf(self):
        response = self.client.post('/transactions', data={'csrf': self.token()})
        self.assertEqual(response.status_code, 303)
        self.assertEqual(response.location, '/login')

    def test_setup_requires_token_strong_password_and_only_runs_once(self):
        self.assertEqual(self.client.post('/setup', data={'csrf': '🦊'}).status_code, 400)
        self.assertIn('Token penyiapan tidak sesuai', self.setup(setup_token='🦊').get_data(as_text=True))
        self.assertIn('Token penyiapan tidak sesuai', self.setup(setup_token='wrong').get_data(as_text=True))
        self.assertIn('12–128', self.setup(password='short', confirm_password='short').get_data(as_text=True))
        self.assertIn('Konfirmasi', self.setup(confirm_password='other').get_data(as_text=True))
        self.assertEqual(self.setup().status_code, 303)
        self.assertEqual(self.client.get('/setup').status_code, 404)
        self.assertEqual(self.setup(username='attacker').status_code, 404)
        with closing(sqlite3.connect(self.database)) as db:
            username, stored_hash = db.execute('SELECT username, password_hash FROM users').fetchone()
            self.assertEqual(username, 'pemilik')
            self.assertNotEqual(stored_hash, 'test-password-1234')

    def test_login_rotates_csrf_logout_ends_session(self):
        self.setup()
        old = self.token()
        self.assertEqual(self.login().status_code, 303)
        self.assertEqual(self.client.get('/').status_code, 200)
        with self.client.session_transaction() as session:
            new = session['csrf']
            self.assertNotEqual(new, old)
        self.assertEqual(self.client.post('/logout', data={'csrf': old}).status_code, 400)
        self.assertEqual(self.client.post('/logout', data={'csrf': new}).status_code, 303)
        self.assertEqual(self.client.get('/').location, '/login')

    def test_login_requires_valid_fresh_captcha_before_password_check(self):
        self.setup()
        with patch('app.check_password_hash') as check:
            for answer in ('', 'WRONG1'):
                response = self.login(captcha_answer=answer)
                self.assertEqual(response.status_code, 400)
                self.assertIn(b'Kode CAPTCHA salah', response.data)
                self.assertIn(b'data:image/png;base64,', response.data)
            check.assert_not_called()
        with patch('app.new_captcha_code', return_value='ABCDEF'):
            csrf = self.token()
        with self.client.session_transaction() as session:
            challenge = session['login_captcha']['id']
        cookie = self.client.get_cookie('session').value
        data = {'csrf': csrf, 'captcha_id': challenge, 'captcha_answer': 'abcdef',
                'username': 'pemilik', 'password': 'mistyped'}
        self.assertIn(b'kata sandi tidak sesuai', self.client.post('/login', data=data).data)
        self.client.set_cookie('session', cookie)
        self.assertEqual(self.client.post('/login', data=data).status_code, 400)

    def test_login_rejects_expired_captcha(self):
        self.setup()
        with patch('app.new_captcha_code', return_value='ABCDEF'):
            csrf = self.token()
        with self.client.session_transaction() as session:
            challenge = session['login_captcha']['id']
        with closing(sqlite3.connect(self.database)) as db, db:
            db.execute('UPDATE login_captchas SET expires = 0 WHERE challenge = ?', (challenge,))
        response = self.client.post('/login', data={'csrf': csrf, 'captcha_id': challenge,
                                                   'captcha_answer': 'ABCDEF'})
        self.assertEqual(response.status_code, 400)

    def test_password_reset_invalidates_existing_session(self):
        self.setup()
        self.login()
        with closing(sqlite3.connect(self.database)) as db:
            with db:
                db.execute('UPDATE users SET password_hash=?', (generate_password_hash('new-password-5678'),))
        self.assertEqual(self.client.get('/').location, '/login')

    def test_login_throttled_with_retry_header(self):
        self.setup()
        for _ in range(10):
            response = self.login(password='incorrect')
        self.assertEqual(response.status_code, 429)
        self.assertEqual(response.headers['Retry-After'], '900')

    def test_security_headers_and_no_cache(self):
        response = self.client.get('/login')
        self.assertEqual(response.headers['X-Frame-Options'], 'DENY')
        self.assertIn("script-src 'self'", response.headers['Content-Security-Policy'])
        self.assertIn('no-store', response.headers['Cache-Control'])

    def test_production_refuses_weak_secret_or_disabled_auth(self):
        for changes in ({'SECRET_KEY': 'short'}, {'AUTH_REQUIRED': False}):
            with self.assertRaises(RuntimeError):
                create_app({**self.config, 'PRODUCTION': True, **changes})

    def test_secure_cookies_and_hsts_in_production(self):
        app = create_app({**self.config, 'PRODUCTION': True, 'SESSION_COOKIE_SECURE': True})
        response = app.test_client().get('/login', base_url='https://buku.example')
        self.assertIn('Secure;', response.headers['Set-Cookie'])
        self.assertIn('HttpOnly;', response.headers['Set-Cookie'])
        self.assertEqual(response.headers['Strict-Transport-Security'], 'max-age=31536000')

    def test_existing_transactions_survive_schema_upgrade(self):
        with closing(sqlite3.connect(self.database)) as db:
            with db:
                db.execute("INSERT INTO transactions(date,description,type,category,amount) VALUES('2026-10-15','Data lama','income','Penjualan',750000)")
        create_app(self.config)
        with closing(sqlite3.connect(self.database)) as db:
            self.assertEqual(db.execute('SELECT amount FROM transactions').fetchone()[0], 750000)

    def test_trusted_host_validation(self):
        with patch.dict('os.environ', {'BUKU_TRUSTED_HOSTS': 'buku.example'}):
            app = create_app(self.config)
        self.assertEqual(app.test_client().get('/healthz', base_url='http://attacker.example').status_code, 400)
        self.assertEqual(app.test_client().get('/healthz', base_url='http://buku.example').status_code, 200)

    def test_development_reload_enabled_only_when_requested_locally(self):
        self.assertEqual(self.client.get('/__dev/revision').status_code, 404)
        self.assertNotIn(b'dev-reload.js', self.client.get('/login').data)
        with patch.dict('os.environ', {'BUKU_LIVE_RELOAD': '1', 'BUKU_DEV_REVISION': 'test-revision'}):
            app = create_app(self.config)
        client = app.test_client()
        self.assertEqual(client.get('/__dev/revision').json, {'revision': 'test-revision'})
        self.assertIn(b'dev-reload.js', client.get('/login').data)
        self.assertIn('no-store', client.get('/__dev/revision').headers['Cache-Control'])

    def test_production_does_not_expose_development_reload(self):
        with patch.dict('os.environ', {'BUKU_LIVE_RELOAD': '1'}):
            app = create_app({**self.config, 'PRODUCTION': True})
        client = app.test_client()
        self.assertEqual(client.get('/__dev/revision').status_code, 404)
        self.assertNotIn(b'dev-reload.js', client.get('/login').data)

    def test_local_first_run_can_create_owner_and_enter_dashboard(self):
        self.app = create_app({**self.config, 'SETUP_TOKEN': ''})
        self.client = self.app.test_client()
        self.assertEqual(self.client.get('/login').location, '/setup')
        form = self.client.get('/setup')
        self.assertEqual(form.status_code, 200)
        self.assertNotIn(b'name="setup_token"', form.data)
        self.assertEqual(self.client.post('/setup', data={'username': 'pemilik'}).status_code, 400)
        self.assertEqual(self.setup(setup_token='').status_code, 303)
        self.assertEqual(self.login().status_code, 303)
        self.assertIn('Ringkasan Direct Selling', self.client.get('/').get_data(as_text=True))
        self.assertEqual(self.client.get('/setup').status_code, 404)

    def test_local_first_run_blocks_remote_devices_and_public_hostnames(self):
        client = create_app({**self.config, 'SETUP_TOKEN': ''}).test_client()
        self.assertEqual(client.get('/setup', environ_overrides={'REMOTE_ADDR': '192.168.1.20'}).status_code, 404)
        self.assertEqual(client.get('/setup', base_url='https://mastercloud.biz.id').status_code, 404)
        self.assertEqual(client.get('/login', environ_overrides={'REMOTE_ADDR': '192.168.1.20'}).status_code, 200)

    def test_production_first_run_still_requires_setup_token(self):
        client = create_app({**self.config, 'SETUP_TOKEN': '', 'PRODUCTION': True}).test_client()
        self.assertEqual(client.get('/setup').status_code, 404)
        response = client.get('/login')
        self.assertEqual(response.status_code, 200)
        self.assertNotIn(b'action="/setup"', response.data)

    def test_proxy_does_not_enable_local_first_run(self):
        with patch.dict('os.environ', {'BUKU_PROXY_HOPS': '1'}):
            client = create_app({**self.config, 'SETUP_TOKEN': ''}).test_client()
        self.assertEqual(client.get('/setup').status_code, 404)


if __name__ == '__main__':
    unittest.main()
