"""Copy all application tables from SQLite to an initialized, empty PostgreSQL database."""
import argparse
import sqlite3
import sys
from contextlib import closing
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from database_backend import connect, is_postgres
from scripts.sqlite_migration import STARTUP_TABLES, check_empty_target, startup_rows


def quote(name):
    return '"' + name.replace('"', '""') + '"'


def source_order(source, tables):
    dependencies = {table: set() for table in tables}
    for table in tables:
        for relation in source.execute('PRAGMA foreign_key_list(' + quote(table) + ')'):
            referenced = relation[2]
            if referenced in dependencies and referenced != table:
                dependencies[table].add(referenced)
    ordered = []
    while dependencies:
        ready = sorted(table for table, refs in dependencies.items() if not refs)
        if not ready:
            raise ValueError('Relasi foreign key melingkar tidak dapat diurutkan: ' + ', '.join(sorted(dependencies)))
        for table in ready:
            ordered.append(table)
            dependencies.pop(table)
        for refs in dependencies.values():
            refs.difference_update(ready)
    return ordered


def reset_sequences(target, tables):
    for table in tables:
        row = target.execute(
            'SELECT pg_get_serial_sequence(table_name, column_name) '
            'FROM information_schema.columns WHERE table_schema=current_schema() '
            "AND table_name=? AND column_name='id'", (table,)).fetchone()
        sequence = row[0] if row else None
        if not sequence:
            continue
        maximum = target.execute('SELECT MAX(id) FROM ' + quote(table)).fetchone()[0]
        if maximum is None:
            target.execute('SELECT setval(%s::regclass, 1, false)', (sequence,))
        else:
            target.execute('SELECT setval(%s::regclass, %s, true)', (sequence, maximum))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', help='Path ke file SQLite sumber, misalnya instance/buku.sqlite3')
    args = parser.parse_args()
    source_path = Path(args.source).expanduser().resolve()
    if not source_path.is_file():
        parser.error('File SQLite sumber tidak ditemukan.')

    import os
    destination = os.environ.get('BUKU_DATABASE', '')
    if not is_postgres(destination):
        parser.error('Atur BUKU_DATABASE ke URL postgresql://... sebelum menjalankan migrasi.')

    from app import create_app
    defaults = startup_rows(create_app)
    create_app({'DATABASE': destination, 'SECRET_KEY': 'sqlite-migration-schema-only-secret',
                'PRODUCTION': False, 'TESTING': True, 'AUTH_REQUIRED': False, 'EMAIL_WORKER_ENABLED': False})

    with closing(sqlite3.connect(source_path.as_uri() + '?mode=ro', uri=True)) as source, closing(connect(destination)) as target:
        source.execute('BEGIN')
        tables = [row[0] for row in source.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
        target_tables = {row[0] for row in target.execute(
            "SELECT table_name FROM information_schema.tables "
            "WHERE table_schema=current_schema() AND table_type='BASE TABLE'")}
        missing = sorted(set(tables) - target_tables)
        if missing:
            parser.error('Skema aplikasi belum dibuat di PostgreSQL. Jalankan aplikasi sekali, lalu ulangi migrasi: ' + ', '.join(missing))
        if not target_tables:
            parser.error('Database PostgreSQL belum memiliki skema aplikasi. Jalankan aplikasi sekali, lalu ulangi migrasi.')
        try:
            check_empty_target(target, target_tables, quote, defaults)
        except ValueError as exc:
            parser.error(str(exc))

        copied = 0
        try:
            for table in sorted(target_tables & STARTUP_TABLES):
                target.execute('DELETE FROM ' + quote(table))
            for table in source_order(source, tables):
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
            reset_sequences(target, target_tables)
            target.commit()
        except Exception:
            target.rollback()
            raise
    print(f'Migrasi selesai: {copied} baris dari {len(tables)} tabel.')


if __name__ == '__main__':
    main()
