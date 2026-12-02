import hashlib
import sqlite3
import tempfile
import time
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from werkzeug.security import generate_password_hash

import kpi_monthly
from app import create_app
from document_branding import logo_image
from log_cache import LOG_LIMIT


class LogCacheTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.database = Path(self.temporary.name) / 'business.sqlite3'
        self.app = create_app({'TESTING': True, 'SECRET_KEY': 'maintenance-test',
                               'DATABASE': str(self.database), 'AUTH_REQUIRED': False})
        self.client = self.app.test_client()
        self.maintenance = self.app.extensions['log_cache']
        self.client.get('/?page=log_cache')
        with self.client.session_transaction() as session:
            self.csrf = session['csrf']

    def tearDown(self):
        self.temporary.cleanup()

    def logs(self):
        with closing(self.maintenance.connect()) as db:
            return [dict(row) for row in db.execute('SELECT * FROM activity_log ORDER BY id')]

    def test_history_uses_safe_routes_and_never_payloads_or_query_strings(self):
        self.client.get('/?page=transactions&q=private-search')
        self.client.post('/login', data={'csrf': self.csrf, 'username': 'private-user',
                                         'password': 'private-password', 'token': 'secret-token'})
        self.client.get('/unknown-secret-path?token=hidden')
        records = self.logs()
        self.assertEqual([row['target'] for row in records], ['Transaksi', '/login', 'Alamat tidak dikenal'])
        self.assertEqual(records[-1]['status'], 404)
        serialized = str(records)
        for secret in ('private-search', 'private-user', 'private-password', 'secret-token', 'unknown-secret-path'):
            self.assertNotIn(secret, serialized)
        self.assertIn(b'404', self.client.get('/?page=log_cache&log_filter=errors').data)

    def test_polling_assets_and_view_refresh_do_not_fill_history(self):
        for path in ('/healthz', '/?page=log_cache', '/static/log-cache.css'):
            response = self.client.get(path)
            response.close()
        self.assertEqual(self.logs(), [])

    def test_retention_limits_count_and_age(self):
        now = int(time.time())
        with closing(self.maintenance.connect()) as db:
            with db:
                db.executemany('''INSERT INTO activity_log
                    (occurred,actor,method,target,status,duration_ms) VALUES (?,?,?,?,?,?)''',
                               [(now, 'Owner', 'GET', 'Dashboard', 200, 1)] * (LOG_LIMIT + 10))
                db.execute('''INSERT INTO activity_log
                    (occurred,actor,method,target,status,duration_ms) VALUES (?,?,?,?,?,?)''',
                           (now - 31 * 86400, 'Owner', 'GET', 'Old entry', 200, 1))
        self.client.get('/?page=transactions')
        self.assertEqual(len(self.logs()), LOG_LIMIT)
        self.assertNotIn('Old entry', str(self.logs()))
        self.assertEqual(len(self.maintenance.view()['records']), 100)
        self.assertEqual(self.maintenance.view(account='legacy:Owner', page=2)['page'], 2)

    def test_account_filter_distinguishes_roles_and_failed_logins(self):
        password = 'audit-test-password'
        password_hash = generate_password_hash(password)
        with closing(sqlite3.connect(self.database)) as db, db:
            db.execute('INSERT INTO users VALUES (1,?,?)', ('audit-owner', password_hash))
            db.execute('''INSERT INTO access_authorizations(otorisasi,akses,user_name,password_hash)
                        VALUES ('STAFF','All Menu',?,?)''', ('audit-staff', password_hash))
        self.app.config['AUTH_REQUIRED'] = True

        def login(username, supplied_password):
            with patch('app.new_captcha_code', return_value='ACDEFG'):
                self.client.get('/login')
            with self.client.session_transaction() as session:
                form = {'csrf': session['csrf'], 'captcha_id': session['login_captcha']['id'],
                        'captcha_answer': 'ACDEFG', 'username': username, 'password': supplied_password}
            return self.client.post('/login', data=form)

        self.assertEqual(login('audit-staff', 'mistyped-password').status_code, 200)
        self.assertEqual(login('audit-staff', password).status_code, 303)
        self.client.get('/?page=transactions')
        with self.client.session_transaction() as session:
            csrf = session['csrf']
        self.client.post('/logout', data={'csrf': csrf})
        self.assertEqual(login('audit-owner', password).status_code, 303)

        staff = self.maintenance.view(account='authorization:1')['records']
        self.assertEqual([row['event'] for row in staff], ['logout', 'open', 'login', 'login_failed'])
        self.assertEqual(staff[1]['target'], 'Transaksi')
        self.assertEqual(self.maintenance.view('errors', 'authorization:1')['matched'], 1)
        self.assertEqual(self.maintenance.view('access', 'authorization:1')['matched'], 3)
        response = self.client.get('/?page=log_cache&log_account=authorization:1&log_filter=access')
        self.assertIn(b'audit-staff', response.data)
        self.assertIn(b'Berhasil masuk', response.data)
        self.assertNotIn(b'mistyped-password', str(self.logs()).encode())

    def test_existing_log_schema_is_upgraded_without_losing_records(self):
        legacy_database = Path(self.temporary.name) / 'legacy.sqlite3'
        with closing(sqlite3.connect(legacy_database.with_suffix('.activity.sqlite3'))) as db, db:
            db.execute('''CREATE TABLE activity_log (id INTEGER PRIMARY KEY, occurred INTEGER NOT NULL,
                actor TEXT NOT NULL, method TEXT NOT NULL, target TEXT NOT NULL, status INTEGER NOT NULL,
                duration_ms INTEGER NOT NULL)''')
            db.execute('INSERT INTO activity_log VALUES (1, ?, ?, ?, ?, ?, ?)',
                       (int(time.time()), 'old-account', 'GET', 'Dashboard', 200, 1))
        upgraded = create_app({'TESTING': True, 'SECRET_KEY': 'legacy-log',
                               'DATABASE': str(legacy_database), 'AUTH_REQUIRED': False})
        records = upgraded.extensions['log_cache'].view(account='legacy:old-account')['records']
        self.assertEqual([row['target'] for row in records], ['Dashboard'])

    def test_clear_releases_real_caches_and_preserves_data_files_and_session(self):
        with closing(sqlite3.connect(self.database)) as db:
            with db:
                db.execute('''INSERT INTO transactions(date,description,type,category,amount)
                    VALUES ('2026-11-04','Keep this','income','Penjualan',1234)''')
        document = Path(self.temporary.name) / 'uploaded.pdf'
        document.write_bytes(b'keep document')
        logo_image()
        with kpi_monthly._SOURCE_DATA_LOCK:
            previous = kpi_monthly._SOURCE_DATA_CACHE
            kpi_monthly._SOURCE_DATA_CACHE = ('test', ({}, {}, {}, []))
        try:
            response = self.client.post('/maintenance/cache/clear', data={'csrf': self.csrf})
            self.assertEqual(response.status_code, 303)
            self.assertEqual(response.headers['Clear-Site-Data'], '"cache"')
            self.assertEqual(kpi_monthly.source_cache_entries(), 0)
            self.assertEqual(logo_image.cache_info().currsize, 0)
            self.assertEqual(len(self.app.jinja_env.cache), 0)
        finally:
            with kpi_monthly._SOURCE_DATA_LOCK:
                kpi_monthly._SOURCE_DATA_CACHE = previous
        with self.client.session_transaction() as session:
            self.assertEqual(session['csrf'], self.csrf)
        with closing(sqlite3.connect(self.database)) as db:
            self.assertEqual(db.execute('SELECT description,amount FROM transactions').fetchall(), [('Keep this', 1234)])
        self.assertEqual(document.read_bytes(), b'keep document')
        self.assertIn('Bersihkan cache aplikasi', self.logs()[-1]['target'])

    def test_delete_history_keeps_cleanup_record_and_continues_recording(self):
        self.client.get('/?page=transactions')
        self.client.get('/?page=journal')
        response = self.client.post('/maintenance/logs/clear', data={'csrf': self.csrf})
        self.assertEqual(response.status_code, 303)
        self.assertEqual([row['target'] for row in self.logs()], ['Hapus riwayat log'])
        self.client.get('/?page=reports')
        self.assertEqual(len(self.logs()), 2)

    def test_clear_requires_post_and_csrf(self):
        for path in ('/maintenance/cache/clear', '/maintenance/logs/clear'):
            self.assertEqual(self.client.get(path).status_code, 405)
            self.assertEqual(self.client.post(path, data={'csrf': 'wrong'}).status_code, 400)

    def test_admin_owner_and_super_admin_access_and_other_users_denied(self):
        password_hash = generate_password_hash('test-password-123')
        with closing(sqlite3.connect(self.database)) as db:
            with db:
                db.execute('INSERT INTO users VALUES (1,?,?)', ('Owner', password_hash))
                for role in ('STAFF', 'SUPER ADMIN'):
                    db.execute('''INSERT INTO access_authorizations(otorisasi,akses,user_name,password_hash)
                        VALUES (?,'All Menu',?,?)''', (role, role, password_hash))
        self.app.config['AUTH_REQUIRED'] = True
        self.assertEqual(self.app.test_client().get('/?page=log_cache').status_code, 303)
        for source, user_id, allowed in (('owner', 1, True), ('authorization', 1, False), ('authorization', 2, True)):
            with self.client.session_transaction() as session:
                session['user_id'] = user_id
                session['auth_source'] = source
                session['auth_version'] = hashlib.sha256(password_hash.encode()).hexdigest()
            response = self.client.get('/?page=log_cache')
            self.assertEqual(response.status_code, 200 if allowed else 403)
            for path in ('/maintenance/cache/clear', '/maintenance/logs/clear'):
                self.assertEqual(self.client.post(path, data={'csrf': self.csrf}).status_code, 303 if allowed else 403)
            html = self.client.get('/?page=transactions').get_data(as_text=True)
            self.assertEqual('class="nav-title">Log &amp; Cache</span>' in html, allowed)

    def test_logging_failure_does_not_break_transaction_save(self):
        with patch.object(self.maintenance, 'connect', side_effect=sqlite3.OperationalError('busy')):
            response = self.client.post('/transactions', data={
                'csrf': self.csrf, 'date': '2026-11-04', 'description': 'Still saved',
                'type': 'income', 'category': 'Penjualan', 'amount': '99'})
        self.assertEqual(response.status_code, 303)
        with closing(sqlite3.connect(self.database)) as db:
            self.assertEqual(db.execute('SELECT amount FROM transactions').fetchone()[0], 99)


if __name__ == '__main__':
    unittest.main()
