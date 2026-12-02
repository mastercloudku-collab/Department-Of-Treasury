"""Shared checks for copying SQLite data into a fresh server database."""
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path


STARTUP_TABLES = {'data_sets', 'company_directory_sheets', 'invoice_sheet',
                  'po_ds_sheet', 'security_scan_state', 'invoice_balance_sheet',
                  'invoice_sheet_wika'}


def startup_rows(create_app):
    """Only untouched application defaults may be replaced during migration."""
    with tempfile.TemporaryDirectory() as temporary:
        database = str(Path(temporary) / 'defaults.sqlite3')
        create_app({'DATABASE': database, 'SECRET_KEY': 'migration-defaults-only',
                    'TESTING': True, 'PRODUCTION': False, 'AUTH_REQUIRED': False,
                    'EMAIL_WORKER_ENABLED': False})
        with closing(sqlite3.connect(database)) as db:
            return {table: {tuple(row) for row in db.execute('SELECT * FROM ' + table)}
                    for table in STARTUP_TABLES}


def check_empty_target(target, tables, quote, defaults):
    occupied = []
    for table in sorted(tables):
        if table in defaults:
            rows = {tuple(row) for row in target.execute('SELECT * FROM ' + quote(table))}
            if rows and rows != defaults[table]:
                occupied.append(table)
        elif target.execute('SELECT 1 FROM ' + quote(table) + ' LIMIT 1').fetchone():
            occupied.append(table)
    if occupied:
        raise ValueError('Database tujuan harus kosong. Tabel berisi data: ' + ', '.join(occupied))
