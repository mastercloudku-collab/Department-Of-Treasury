import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import manage
from app import create_app
from werkzeug.security import check_password_hash


class ManagementTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.database = Path(self.temp.name) / 'live.sqlite3'
        self.app = create_app({'TESTING': True, 'DATABASE': str(self.database), 'SECRET_KEY': 'test-key'})

    def tearDown(self):
        self.temp.cleanup()

    def test_live_backup_contains_committed_data_and_does_not_overwrite(self):
        with closing(sqlite3.connect(self.database)) as db:
            with db:
                db.execute("INSERT INTO transactions(date,description,type,category,amount) VALUES('2026-10-15','Backup uji','income','Penjualan',12345)")
            destination = Path(self.temp.name) / 'backup.sqlite3'
            with patch('manage.create_app', return_value=self.app), patch('sys.argv', ['manage.py', 'backup', str(destination)]), patch('builtins.print'):
                manage.main()
                with closing(sqlite3.connect(destination)) as backup:
                    self.assertEqual(backup.execute('PRAGMA integrity_check').fetchone()[0], 'ok')
                    self.assertEqual(backup.execute('SELECT amount FROM transactions').fetchone()[0], 12345)
                with self.assertRaises(SystemExit), patch('sys.stderr'):
                    manage.main()

    def test_admin_creation_and_reset_hash_password(self):
        with patch('manage.create_app', return_value=self.app), patch('sys.argv', ['manage.py', 'admin']), \
                patch('builtins.input', return_value='owner'), patch('manage.getpass.getpass', return_value='owner-password-12345'), patch('builtins.print'):
            manage.main()
            with self.assertRaises(SystemExit), patch('sys.stderr'):
                manage.main()
            with patch('sys.argv', ['manage.py', 'admin', '--reset']), patch('manage.getpass.getpass', return_value='changed-password-12345'):
                manage.main()
        with closing(sqlite3.connect(self.database)) as db:
            row = db.execute('SELECT username,password_hash FROM users').fetchone()
            self.assertEqual(row[0], 'owner')
            self.assertTrue(check_password_hash(row[1], 'changed-password-12345'))
            self.assertFalse(check_password_hash(row[1], 'owner-password-12345'))


if __name__ == '__main__':
    unittest.main()
