"""Read-only comparison of a SQLite snapshot and its MariaDB migration."""
import argparse
import hashlib
import json
import os
import sqlite3
import sys
from contextlib import closing
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from database_backend import connect, is_mariadb


def quote(name):
    return '`' + name.replace('`', '``') + '`'


def row_hash(row, columns, dates):
    values = []
    for column, value in zip(columns, row):
        if value is not None and column in dates:
            value = (value if isinstance(value, datetime)
                     else datetime.fromisoformat(str(value))).isoformat()
        if isinstance(value, memoryview):
            value = bytes(value)
        values.append(value)
    return hashlib.sha256(repr(tuple(values)).encode('utf-8')).digest()


def verify(source_path, destination):
    source_path = Path(source_path).expanduser().resolve()
    if not source_path.is_file():
        raise ValueError('File SQLite sumber tidak ditemukan.')
    if not is_mariadb(destination):
        raise ValueError('Atur BUKU_DATABASE ke URL mysql://... MariaDB tujuan.')
    counts = {}
    with closing(sqlite3.connect(source_path.as_uri() + '?mode=ro', uri=True)) as source, \
            closing(connect(destination)) as target:
        source.execute('BEGIN')
        tables = [row[0] for row in source.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
        target_tables = {row[0] for row in target.execute('SHOW TABLES')}
        missing = sorted(set(tables) - target_tables)
        if missing:
            raise ValueError('Tabel tujuan belum tersedia: ' + ', '.join(missing))
        for table in tables:
            columns = [row[1] for row in source.execute('PRAGMA table_info(' + quote(table) + ')')]
            with target.raw.cursor() as cursor:
                cursor.execute('SHOW COLUMNS FROM ' + quote(table))
                dates = {row['Field'] for row in cursor.fetchall()
                         if row['Type'].lower().startswith(('datetime', 'timestamp'))}
            sql = 'SELECT ' + ','.join(map(quote, columns)) + ' FROM ' + quote(table)
            expected = sorted(row_hash(row, columns, dates) for row in source.execute(sql))
            actual = sorted(row_hash(row, columns, dates) for row in target.execute(sql))
            if expected != actual:
                raise ValueError(f'Isi tabel {table} berbeda (SQLite {len(expected)} baris, MariaDB {len(actual)} baris).')
            counts[table] = len(actual)
    return {'tables': len(counts), 'rows': sum(counts.values()),
            'table_counts': counts, 'all_source_rows_match': True}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', help='Snapshot SQLite yang dipakai saat migrasi')
    parser.add_argument('--report', help='Simpan hasil JSON ke file privat')
    args = parser.parse_args()
    try:
        result = verify(args.source, os.environ.get('BUKU_DATABASE', ''))
    except (ValueError, sqlite3.Error) as exc:
        parser.error(str(exc))
    if args.report:
        Path(args.report).write_text(json.dumps(result, indent=2), encoding='utf-8')
    print(f"Verifikasi lulus: {result['rows']} baris dari {result['tables']} tabel cocok. Tidak ada data diubah.")


if __name__ == '__main__':
    main()
