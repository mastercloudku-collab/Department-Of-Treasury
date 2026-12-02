"""Administrative commands; passwords are entered with hidden prompts."""
import argparse
import getpass
import re
import secrets
import sqlite3
from contextlib import closing
from pathlib import Path

from werkzeug.security import generate_password_hash
from app import create_app
from database_backend import connect as connect_database, dump_mariadb, dump_postgres, is_mariadb, is_postgres


def main():
    parser = argparse.ArgumentParser(description='Pengelolaan Buku Akuntansi')
    commands = parser.add_subparsers(dest='command', required=True)
    admin = commands.add_parser('admin', help='Buat atau ganti akun pemilik (prompt tersembunyi)')
    admin.add_argument('--reset', action='store_true', help='Ganti akun pemilik yang sudah ada')
    backup = commands.add_parser('backup', help='Cadangkan database saat server tetap berjalan')
    backup.add_argument('destination', help='Nama file cadangan baru')
    commands.add_parser('secrets', help='Cetak secret baru untuk diatur di hosting atau .env')
    dispatch = commands.add_parser('email-dispatch', help='Proses email jatuh tempo sekali (untuk cron)')
    dispatch.add_argument('--limit', type=int, default=10, help='Maksimal email per pemanggilan, 1–100')
    commands.add_parser('email-worker', help='Jalankan pengiriman email terjadwal terus-menerus')
    args = parser.parse_args()
    if args.command == 'secrets':
        print('BUKU_SECRET_KEY=' + secrets.token_hex(32))
        print('BUKU_SETUP_TOKEN=' + secrets.token_urlsafe(32))
        return
    app = create_app({'EMAIL_WORKER_ENABLED': False})
    if args.command in {'email-dispatch', 'email-worker'}:
        from email_reminders import process_due_emails, run_email_worker
        if args.command == 'email-dispatch':
            if not 1 <= args.limit <= 100:
                parser.error('--limit harus 1 sampai 100.')
            print(f'{process_due_emails(app, args.limit)} pengiriman diproses. Lihat status di menu E-Email.')
        else:
            print('Worker email aktif. Tekan Ctrl+C untuk berhenti.')
            try:
                run_email_worker(app)
            except KeyboardInterrupt:
                pass
        return
    with closing(connect_database(app.config['DATABASE'])) as db:
        if args.command == 'backup':
            destination = Path(args.destination).resolve()
            if destination.exists():
                parser.error('File tujuan sudah ada. Gunakan nama file baru.')
            destination.parent.mkdir(parents=True, exist_ok=True)
            if is_mariadb(app.config['DATABASE']):
                try:
                    dump_mariadb(db, destination)
                except Exception as exc:
                    destination.unlink(missing_ok=True)
                    parser.error(f'Cadangan MariaDB gagal: {exc}')
            elif is_postgres(app.config['DATABASE']):
                try:
                    dump_postgres(app.config['DATABASE'], destination)
                except Exception as exc:
                    destination.unlink(missing_ok=True)
                    parser.error(f'Cadangan PostgreSQL gagal: {exc}')
            else:
                if destination == Path(app.config['DATABASE']).resolve():
                    parser.error('File tujuan tidak boleh sama dengan database aktif.')
                with destination.open('xb'):
                    pass
                with closing(sqlite3.connect(destination)) as target:
                    db.backup(target)
            print('Cadangan dibuat: ' + str(destination))
            return
        exists = db.execute('SELECT 1 FROM users').fetchone()
        if exists and not args.reset:
            parser.error('Akun sudah ada. Gunakan --reset untuk mengganti akun.')
        username = input('Nama pengguna (3–50 karakter): ').strip()
        if not re.fullmatch(r'[A-Za-z0-9_.-]{3,50}', username):
            parser.error('Nama pengguna hanya boleh berisi huruf, angka, titik, garis bawah, atau tanda minus.')
        password = getpass.getpass('Kata sandi (12–128 karakter): ')
        if not 12 <= len(password) <= 128:
            parser.error('Panjang kata sandi harus 12–128 karakter.')
        if password != getpass.getpass('Ulangi kata sandi: '):
            parser.error('Konfirmasi kata sandi tidak sama.')
        with db:
            db.execute('INSERT INTO users (id, username, password_hash) VALUES (1, ?, ?) '
                       'ON CONFLICT(id) DO UPDATE SET username=excluded.username, password_hash=excluded.password_hash',
                       (username, generate_password_hash(password)))
            db.execute('DELETE FROM login_attempts')
        print('Akun pemilik berhasil disimpan.')
        if exists:
            print('Sesi login sebelumnya otomatis tidak berlaku setelah kata sandi diganti.')


if __name__ == '__main__':
    main()
