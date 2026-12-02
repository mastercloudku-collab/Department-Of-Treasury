import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from werkzeug.security import check_password_hash

import reset_access_password as reset_script
from access_authorization import password_cipher


class ResetAccessPasswordTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / 'hosting.sqlite3'
        self.secret = 'test-secret-' + 'x' * 48
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute('''CREATE TABLE access_authorizations (
                id INTEGER PRIMARY KEY, user_name TEXT, status TEXT,
                password_hash TEXT, password_encrypted TEXT)''')
            db.execute('CREATE TABLE login_attempts (id INTEGER, ip TEXT, occurred INTEGER)')
            db.execute("INSERT INTO access_authorizations VALUES(1,'petugas','Aktif','','')")
            db.execute("INSERT INTO access_authorizations VALUES(2,'nonaktif','Nonaktif','','')")
            db.execute("INSERT INTO login_attempts VALUES(1,'127.0.0.1',123)")

    def run_script(self, *args):
        fake_app = SimpleNamespace(config={'DATABASE': str(self.path), 'SECRET_KEY': self.secret})
        with patch.object(reset_script, 'create_app', return_value=fake_app):
            return reset_script.main(list(args))

    def test_list_only_displays_authorization_usernames(self):
        with patch('builtins.print') as output:
            self.assertEqual(self.run_script('--list'), 0)
        lines = [call.args[0] for call in output.call_args_list]
        self.assertTrue(any('petugas | Aktif' in line for line in lines))
        self.assertTrue(any('nonaktif | Nonaktif' in line for line in lines))
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(db.execute("SELECT password_hash FROM access_authorizations WHERE id=1").fetchone()[0], '')

    def test_reset_changes_hash_encrypted_password_and_clears_throttle(self):
        with patch('builtins.print') as output:
            self.assertEqual(self.run_script('--reset-user', 'PETUGAS'), 0)
        lines = [call.args[0] for call in output.call_args_list]
        password = next(line.split(': ', 1)[1] for line in lines if line.startswith('Password sementara: '))
        with closing(sqlite3.connect(self.path)) as db:
            password_hash, encrypted = db.execute(
                'SELECT password_hash,password_encrypted FROM access_authorizations WHERE id=1').fetchone()
            self.assertTrue(check_password_hash(password_hash, password))
            self.assertEqual(password_cipher(self.secret).decrypt(encrypted.encode()).decode(), password)
            self.assertEqual(db.execute('SELECT COUNT(*) FROM login_attempts').fetchone()[0], 0)
            self.assertEqual(db.execute("SELECT status FROM access_authorizations WHERE id=2").fetchone()[0], 'Nonaktif')

    def test_reset_rejects_missing_and_inactive_users(self):
        with patch('builtins.print'):
            self.assertEqual(self.run_script('--reset-user', 'missing'), 2)
            self.assertEqual(self.run_script('--reset-user', 'nonaktif'), 2)


if __name__ == '__main__':
    unittest.main()
