"""Reset a staff login from cPanel's non-interactive Execute Python Script UI.

Run with ``--list`` to show usernames, then pass one username to reset it.
The script generates a one-time temporary password and prints it to the
execution result. It uses the hosting database and secret from BUKU_* env vars.
"""
import argparse
import secrets
import sqlite3
import string
import sys
from contextlib import closing

from werkzeug.security import generate_password_hash

from access_authorization import password_cipher
from app import create_app
from database_backend import connect as connect_database


def temporary_password(length=20):
    alphabet = string.ascii_letters + string.digits + "!@#$%_-"
    while True:
        value = ''.join(secrets.choice(alphabet) for _ in range(length))
        if (any(char.islower() for char in value) and any(char.isupper() for char in value)
                and any(char.isdigit() for char in value) and any(char in "!@#$%_-" for char in value)):
            return value


def main(argv=None):
    parser = argparse.ArgumentParser(description='Daftar atau reset sandi akun Data Akun dan Otorisasi')
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument('--list', action='store_true', help='Tampilkan username dan status, tanpa mengubah data')
    action.add_argument('--reset-user', metavar='USERNAME', help='Reset sandi akun staf yang dipilih')
    args = parser.parse_args(argv)

    try:
        app = create_app({'TESTING': True, 'EMAIL_WORKER_ENABLED': False})
        database = app.config['DATABASE']
        secret_key = app.config['SECRET_KEY']
        with closing(connect_database(database)) as db:
            if isinstance(db, sqlite3.Connection):
                db.row_factory = sqlite3.Row
            if args.list:
                rows = db.execute('''SELECT user_name, status FROM access_authorizations
                    WHERE user_name <> '' ORDER BY lower(user_name)''').fetchall()
                if not rows:
                    print('Tidak ada username pada Data Akun dan Otorisasi.')
                else:
                    print('Username | Status')
                    for row in rows:
                        print(f"{row['user_name']} | {row['status']}")
                return 0

            row = db.execute('''SELECT id, user_name, status FROM access_authorizations
                WHERE lower(user_name)=lower(?)''', (args.reset_user.strip(),)).fetchone()
            if row is None:
                print('Username tidak ditemukan. Jalankan --list untuk melihat username akun.')
                return 2
            if row['status'] != 'Aktif':
                print('Akun berstatus Nonaktif. Aktifkan akun melalui menu Data Akun dan Otorisasi terlebih dahulu.')
                return 2
            password = temporary_password()
            encrypted = password_cipher(secret_key).encrypt(password.encode('utf-8')).decode('ascii')
            with db:
                db.execute('''UPDATE access_authorizations SET password_hash=?, password_encrypted=?
                    WHERE id=?''', (generate_password_hash(password), encrypted, row['id']))
                db.execute('DELETE FROM login_attempts')
            print('Reset berhasil. Catat sandi sementara ini sekarang; sandi tidak akan ditampilkan lagi.')
            print(f"Username: {row['user_name']}")
            print(f'Password sementara: {password}')
            print('Segera masuk dan ganti sandi melalui Data Akun dan Otorisasi.')
            return 0
    except Exception as exc:
        print(f'Gagal menjalankan reset: {type(exc).__name__}: {exc}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
