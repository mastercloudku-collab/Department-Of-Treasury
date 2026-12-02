"""Copy all SQLite application tables into an initialized, empty MariaDB database."""
import argparse
import sqlite3
import sys
from contextlib import closing
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from database_backend import connect, is_mariadb
from scripts.sqlite_migration import STARTUP_TABLES, check_empty_target, startup_rows


def quote(name):
    return '`' + name.replace('`', '``') + '`'


def main():
    parser = argparse.ArgumentParser(description='Migrasikan data aplikasi SQLite ke MariaDB')
    parser.add_argument('source', help='Path ke file SQLite sumber, misalnya instance/buku.sqlite3')
    args = parser.parse_args()
    source_path = Path(args.source).expanduser().resolve()
    if not source_path.is_file():
        parser.error('File SQLite sumber tidak ditemukan.')

    import os
    destination = os.environ.get('BUKU_DATABASE', '')
    if not is_mariadb(destination):
        parser.error('Atur BUKU_DATABASE ke URL mysql://... MariaDB tujuan sebelum menjalankan migrasi.')

    from app import create_app
    defaults = startup_rows(create_app)
    create_app({'DATABASE': destination, 'SECRET_KEY': 'migration-schema-initialization-only', 'PRODUCTION': False, 'TESTING': True,
                'AUTH_REQUIRED': False, 'EMAIL_WORKER_ENABLED': False})

    with closing(sqlite3.connect(source_path.as_uri() + '?mode=ro', uri=True)) as source, \
            closing(connect(destination)) as target:
        source.execute('BEGIN')
        target_tables = {row[0] for row in target.execute('SHOW TABLES')}
        source_tables = [row[0] for row in source.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
        missing = sorted(set(source_tables) - target_tables)
        if missing:
            parser.error('Tabel sumber belum tersedia di MariaDB. Jalankan aplikasi sekali untuk membuat skema: ' + ', '.join(missing))
        if not target_tables:
            parser.error('Database MariaDB belum memiliki skema aplikasi. Jalankan aplikasi sekali, lalu ulangi migrasi.')
        try:
            check_empty_target(target, target_tables, quote, defaults)
        except ValueError as exc:
            parser.error(str(exc))

        copied = 0
        try:
            target.execute('SET FOREIGN_KEY_CHECKS=0')
            for table in sorted(target_tables & STARTUP_TABLES):
                target.execute('DELETE FROM ' + quote(table))
            for table in source_tables:
                source_cursor = source.execute('SELECT * FROM ' + quote(table))
                columns = [column[1] for column in source.execute('PRAGMA table_info(' + quote(table) + ')')]
                if not columns:
                    continue
                sql = ('INSERT INTO ' + quote(table) + ' (' + ','.join(map(quote, columns)) +
                       ') VALUES (' + ','.join('?' for _ in columns) + ')')
                while True:
                    rows = source_cursor.fetchmany(250)
                    if not rows:
                        break
                    target.executemany(sql, rows)
                    copied += len(rows)
            target.execute('SET FOREIGN_KEY_CHECKS=1')
            target.commit()
        except Exception:
            target.rollback()
            try:
                target.execute('SET FOREIGN_KEY_CHECKS=1')
            except Exception:
                pass
            raise
    print(f'Migrasi selesai: {copied} baris dari {len(source_tables)} tabel.')


if __name__ == '__main__':
    main()
