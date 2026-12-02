"""Check dependencies and the configured database in the cPanel virtualenv."""
import argparse
import importlib.metadata
import os
import sqlite3
import sys
import tempfile
from contextlib import closing
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from database_backend import connect as connect_database, is_mariadb, is_postgres, is_server_database
from scripts.check_assets import MANIFEST, validate_assets, verify_manifest


def main():
    parser = argparse.ArgumentParser(description='Periksa kesiapan Python hosting cPanel')
    parser.add_argument('--wsgi', action='store_true', help='Juga impor Passenger (environment produksi harus sudah diatur)')
    parser.add_argument('--assets-only', action='store_true', help='Hanya periksa gambar/aset hasil ekstraksi, tanpa koneksi database')
    args = parser.parse_args()
    if sys.version_info < (3, 10):
        parser.error('Diperlukan Python 3.10 atau lebih baru.')
    print(f'Python {sys.version.split()[0]}: OK')
    try:
        assets = validate_assets(ROOT)
        if (ROOT / MANIFEST).is_file():
            verify_manifest(ROOT, assets)
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    print(f'Gambar dan aset static: OK ({len(assets)} file)')
    if args.assets_only:
        return
    configured_database = os.environ.get('BUKU_DATABASE', str(ROOT / 'instance' / 'buku.sqlite3'))
    packages = ['Flask', 'Werkzeug', 'Jinja2', 'openpyxl', 'xlrd', 'defusedxml',
                'reportlab', 'Pillow', 'pypdf', 'cryptography', 'webauthn']
    if is_mariadb(configured_database):
        packages.append('PyMySQL')
    elif is_postgres(configured_database):
        packages.append('psycopg')
    for package in packages:
        try:
            version = importlib.metadata.version(package)
        except importlib.metadata.PackageNotFoundError:
            parser.error(f'{package} belum dipasang. Aktifkan virtualenv dan pasang requirements.txt.')
        print(f'{package} {version}: OK')
    if is_server_database(configured_database):
        try:
            with closing(connect_database(configured_database)) as db:
                if db.execute('SELECT 1').fetchone()[0] != 1:
                    parser.error('Database server tidak mengembalikan hasil koneksi yang benar.')
                if is_mariadb(configured_database):
                    version, client_charset, connection_charset = db.execute(
                        'SELECT VERSION(), @@character_set_client, @@character_set_connection').fetchone()
                    print(f'Server {version}: OK')
                    if client_charset != 'utf8mb4' or connection_charset != 'utf8mb4':
                        parser.error('Koneksi aplikasi harus menggunakan utf8mb4.')
                    print('Karakter koneksi aplikasi utf8mb4: OK (terpisah dari default charset server)')
        except Exception as exc:
            parser.error(f'Koneksi database gagal: {exc}')
        print('Koneksi database server: OK')
    else:
        database = Path(configured_database)
        database.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix='buku-check-', dir=database.parent) as temporary:
            with closing(sqlite3.connect(Path(temporary) / 'probe.sqlite3')) as db:
                mode = db.execute('PRAGMA journal_mode=WAL').fetchone()[0]
                if mode.lower() != 'wal':
                    parser.error('Penyimpanan hosting tidak mengaktifkan SQLite WAL.')
                with db:
                    db.execute('CREATE TABLE probe (value INTEGER)')
                    db.execute('INSERT INTO probe VALUES (1)')
                if db.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
                    parser.error('Pemeriksaan integritas SQLite gagal.')
        print('Direktori data dapat ditulis dan SQLite WAL tersedia: OK')
        print('Pemeriksaan ini tidak menjamin locking pada filesystem jaringan; konfirmasikan ke hosting.')
    if args.wsgi:
        sys.path.insert(0, str(ROOT))
        import passenger_wsgi
        app = passenger_wsgi.application
        if not app.config['PRODUCTION'] or not app.config['SESSION_COOKIE_SECURE']:
            parser.error('Passenger harus menjalankan konfigurasi produksi.')
        print('Entry point passenger_wsgi:application, produksi dan cookie Secure: OK')


if __name__ == '__main__':
    main()
