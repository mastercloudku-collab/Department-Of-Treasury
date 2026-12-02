"""Optional integration checks against disposable MariaDB/PostgreSQL databases.

Set BUKU_TEST_MARIADB_URL / BUKU_TEST_POSTGRES_URL to a local test server account
that can create databases. Only generated review_test_* databases are removed.
"""
import json
import os
import sqlite3
import tempfile
import unittest
import uuid
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit, urlunsplit

from app import ALL_PAGES, create_app
from database_backend import connect, dump_mariadb
from scripts import migrate_sqlite_to_mariadb as mariadb
from scripts import migrate_sqlite_to_postgres as postgres
from scripts.verify_sqlite_to_mariadb import verify


class ServerDatabaseChecks:
    def setUp(self):
        self.admin_url = os.environ[self.environment_key]
        self.name = 'review_test_' + uuid.uuid4().hex
        parsed = urlsplit(self.admin_url)
        self.url = urlunsplit(parsed._replace(path='/' + self.name))
        with closing(connect(self.admin_url)) as db:
            if getattr(db, 'is_postgres', False):
                db.raw.autocommit = True
            db.execute('CREATE DATABASE ' + self.migration.quote(self.name))
            db.commit()
        self.addCleanup(self.drop_database)
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)

    def drop_database(self):
        with closing(connect(self.admin_url)) as db:
            # PostgreSQL CREATE/DROP DATABASE cannot run inside a transaction.
            if getattr(db, 'is_postgres', False):
                db.raw.autocommit = True
            db.execute('DROP DATABASE ' + self.migration.quote(self.name))
            db.commit()

    def make_app(self, database=None):
        return create_app({'DATABASE': database or self.url, 'TESTING': True,
                           'AUTH_REQUIRED': False, 'SECRET_KEY': 'isolated-server-tests',
                           'PRODUCTION': False, 'EMAIL_WORKER_ENABLED': False})

    def test_all_pages_search_filters_unique_logins_and_restart(self):
        app = self.make_app()
        client = app.test_client()
        for page in ALL_PAGES:
            with self.subTest(page=page):
                self.assertEqual(client.get('/', query_string={'page': page}).status_code, 200)
        with closing(connect(self.url)) as db:
            columns = ['Customer', 'Document Number', 'Amount in local currency',
                       'Local Currency', 'Tanggal Penarikan SAP', 'Document Type']
            db.execute("UPDATE data_sets SET columns_json=? WHERE dataset='fbl5n_all_item'", (json.dumps(columns),))
            record = db.execute("INSERT INTO data_items(dataset,values_json) VALUES('fbl5n_all_item',?)",
                                (json.dumps(['000123', 'DOC-TEST', -12500, 'IDR', '2026-11-11', 'DZ']),))
            self.assertIsInstance(record.lastrowid, int)
            db.execute("INSERT INTO ds_targets(period,currency,amount) VALUES('2026-11','IDR','25000')")
            for _ in range(2):
                db.execute("INSERT INTO access_authorizations(otorisasi,akses) VALUES('STAFF','HANYA MELIHAT')")
            db.execute("INSERT INTO access_authorizations(otorisasi,akses,user_name) "
                       "VALUES('STAFF','HANYA MELIHAT','TestUser')")
            db.commit()
            with self.assertRaises(sqlite3.IntegrityError):
                db.execute("INSERT INTO access_authorizations(otorisasi,akses,user_name) "
                           "VALUES('STAFF','HANYA MELIHAT','testuser')")
            db.rollback()
            if self.migration is mariadb:
                backup = Path(self.temp.name) / 'backup.sql'
                dump_mariadb(db, backup)
                inserts = [line for line in backup.read_text(encoding='utf-8').splitlines()
                           if line.startswith('INSERT INTO `access_authorizations`')]
                self.assertTrue(inserts)
                self.assertTrue(all('`user_name_key`' not in line for line in inserts))
                self.assertNotIn('CONVERT(0x USING', backup.read_text(encoding='utf-8'))
                # Execute the actual backup SQL to catch import errors that a
                # string comparison cannot detect (empty text/generated fields).
                with db.raw.cursor() as restore:
                    for statement in backup.read_text(encoding='utf-8').split(';'):
                        if statement.strip():
                            restore.execute(statement)
                self.assertEqual(db.execute('SELECT COUNT(*) FROM access_authorizations').fetchone()[0], 3)
        self.assertIn('DOC-TEST', client.get('/?page=fbl5n_all_item&q=doc-test').get_data(as_text=True))
        self.assertEqual(client.get('/ds-dashboard/data?period=2026-11&currency=IDR').json['metrics']['realization'], '12500.00')
        self.assertEqual(client.get('/?page=penerimaan_transaksi_ds').status_code, 200)
        self.assertEqual(self.make_app().test_client().get('/?page=log_cache').status_code, 200)

    def test_sqlite_migration_preserves_rows_blobs_and_generated_ids(self):
        source = Path(self.temp.name) / 'source.sqlite3'
        self.make_app(str(source))
        with closing(sqlite3.connect(source)) as db, db:
            db.execute("INSERT INTO transactions(id,date,description,type,category,amount) "
                       "VALUES(37,'2026-11-11','Copied','income','Penjualan',12345)")
            db.execute("INSERT INTO data_items(id,dataset,values_json) VALUES(99,'soldto_customer','[\"0001\"]')")
            db.execute("INSERT INTO action_prognose_evidence(item_id,filename,content) VALUES(99,'proof.pdf',?)",
                       (b'\x00\xffmigration',))
            db.execute('UPDATE invoice_sheet SET revision=7')
        with patch.dict(os.environ, {'BUKU_DATABASE': self.url}), \
                patch('sys.argv', [self.migration.__file__, str(source)]), patch('builtins.print'):
            self.migration.main()
        if self.migration is mariadb:
            self.assertTrue(verify(source, self.url)['all_source_rows_match'])
        with closing(sqlite3.connect(source)) as src, closing(connect(self.url)) as dst:
            tables = [row[0] for row in src.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")]
            for table in tables:
                columns = [row[1] for row in src.execute('PRAGMA table_info(' + self.migration.quote(table) + ')')]
                sql = ('SELECT ' + ','.join(map(self.migration.quote, columns)) +
                       ' FROM ' + self.migration.quote(table))
                with self.subTest(table=table):
                    self.assertEqual({tuple(row) for row in src.execute(sql)},
                                     {tuple(row) for row in dst.execute(sql)})
            row = dst.execute("INSERT INTO transactions(date,description,type,category,amount) "
                              "VALUES('2026-11-11','Next ID','income','Penjualan',1)")
            self.assertGreater(row.lastrowid, 37)
            dst.commit()


@unittest.skipUnless(os.environ.get('BUKU_TEST_MARIADB_URL'), 'No isolated MariaDB test server configured')
class MariaDBIntegrationTests(ServerDatabaseChecks, unittest.TestCase):
    environment_key = 'BUKU_TEST_MARIADB_URL'
    migration = mariadb


@unittest.skipUnless(os.environ.get('BUKU_TEST_POSTGRES_URL'), 'No isolated PostgreSQL test server configured')
class PostgresIntegrationTests(ServerDatabaseChecks, unittest.TestCase):
    environment_key = 'BUKU_TEST_POSTGRES_URL'
    migration = postgres


if __name__ == '__main__':
    unittest.main()
