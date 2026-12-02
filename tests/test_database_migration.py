"""Migration regressions use temporary SQLite files, never business data."""
import os
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import MagicMock, patch

from app import create_app
from database_backend import PostgresConnection, _RowsCursor
from scripts import migrate_sqlite_to_mariadb as mariadb
from scripts import migrate_sqlite_to_postgres as postgres


class SQLiteTarget:
    """Run the copy/rollback logic against an actual transactional database."""
    def __init__(self, path, fail_copy=False):
        self.db = sqlite3.connect(path)
        self.fail_copy = fail_copy

    def execute(self, sql, parameters=()):
        if sql == 'SHOW TABLES' or 'information_schema.tables' in sql:
            return self.db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")
        if 'information_schema.columns' in sql:
            return _RowsCursor([], ('sequence',))
        if sql.startswith('SET FOREIGN_KEY_CHECKS='):
            return _RowsCursor([], ())
        return self.db.execute(sql, parameters)

    def executemany(self, sql, rows):
        if self.fail_copy:
            # Fail after a real write to verify that deletion AND insertion roll back.
            self.db.executemany(sql, rows[:1])
            raise sqlite3.IntegrityError('simulated copy failure')
        return self.db.executemany(sql, rows)

    def commit(self):
        self.db.commit()

    def rollback(self):
        self.db.rollback()

    def close(self):
        self.db.close()


class DatabaseMigrationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.source = Path(self.temp.name) / 'source.sqlite3'
        self.target = Path(self.temp.name) / 'target.sqlite3'
        for path in (self.source, self.target):
            self.make_app({'DATABASE': str(path)})
        with closing(sqlite3.connect(self.source)) as db, db:
            db.execute("INSERT INTO transactions(date,description,type,category,amount) "
                       "VALUES('2026-11-11','Migration test','income','Penjualan',12345)")
            db.execute("INSERT INTO data_items(dataset,values_json) VALUES('soldto_customer','[\"000123\",\"Test\"]')")
            db.execute("UPDATE invoice_sheet SET revision=7")

    def tearDown(self):
        self.temp.cleanup()

    @staticmethod
    def make_app(config):
        return create_app({**config, 'SECRET_KEY': 'migration-test', 'TESTING': True,
                           'PRODUCTION': False, 'AUTH_REQUIRED': False, 'EMAIL_WORKER_ENABLED': False})

    def snapshot(self, path):
        with closing(sqlite3.connect(path)) as db:
            tables = [row[0] for row in db.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")]
            return {table: {tuple(row) for row in db.execute('SELECT * FROM "' + table + '"')}
                    for table in tables}

    def migrate(self, module, fail_copy=False):
        destination = ('mysql' if module is mariadb else 'postgresql') + '://test@localhost/migration'

        def initialize(config):
            if config['DATABASE'] == destination:
                config = {**config, 'DATABASE': str(self.target)}
            return self.make_app(config)

        with patch.dict(os.environ, {'BUKU_DATABASE': destination}), \
                patch('app.create_app', side_effect=initialize), \
                patch.object(module, 'connect', side_effect=lambda _: SQLiteTarget(self.target, fail_copy)), \
                patch('sys.argv', [module.__file__, str(self.source)]), patch('builtins.print'):
            module.main()

    def test_both_migrations_replace_only_default_rows_and_copy_all_data(self):
        for module in (mariadb, postgres):
            with self.subTest(backend=module.__name__):
                self.target.unlink()
                self.make_app({'DATABASE': str(self.target)})
                source_before = self.snapshot(self.source)
                self.migrate(module)
                self.assertEqual(self.snapshot(self.target), source_before)
                self.assertEqual(self.snapshot(self.source), source_before)

    def test_failure_restores_starter_rows_and_discards_partial_copy(self):
        for module in (mariadb, postgres):
            with self.subTest(backend=module.__name__):
                before = self.snapshot(self.target)
                with self.assertRaisesRegex(sqlite3.IntegrityError, 'simulated copy failure'):
                    self.migrate(module, fail_copy=True)
                self.assertEqual(self.snapshot(self.target), before)

    def test_existing_business_data_or_modified_defaults_are_rejected(self):
        for statement in ("UPDATE invoice_sheet SET revision=9",
                          "INSERT INTO transactions(date,description,type,category,amount) "
                          "VALUES('2026-11-11','Existing data','income','Penjualan',1)"):
            self.target.unlink()
            self.make_app({'DATABASE': str(self.target)})
            with closing(sqlite3.connect(self.target)) as db, db:
                db.execute(statement)
            before = self.snapshot(self.target)
            for module in (mariadb, postgres):
                with self.subTest(statement=statement, backend=module.__name__), patch('sys.stderr'):
                    with self.assertRaises(SystemExit):
                        self.migrate(module)
                    self.assertEqual(self.snapshot(self.target), before)

    def test_sequence_reset_skips_tables_without_id_and_handles_empty_tables(self):
        target = MagicMock()
        target.execute.return_value.fetchone.side_effect = [None, ('items_id_seq',), (40,), ('empty_id_seq',), (None,)]
        postgres.reset_sequences(target, ['natural_keys', 'items', 'empty'])
        sql_calls = [call.args for call in target.execute.call_args_list]
        self.assertIn(('SELECT setval(%s::regclass, %s, true)', ('items_id_seq', 40)), sql_calls)
        self.assertIn(('SELECT setval(%s::regclass, 1, false)', ('empty_id_seq',)), sql_calls)
        self.assertNotIn(('SELECT MAX(id) FROM "natural_keys"',), sql_calls)


class PostgresInsertIDTests(unittest.TestCase):
    def test_natural_key_insert_never_requests_a_missing_id_sequence(self):
        connection = PostgresConnection.__new__(PostgresConnection)
        connection.raw = MagicMock()
        cursor = connection.raw.cursor.return_value
        cursor.fetchone.return_value = None
        self.assertIsNone(connection._last_insert_id('INSERT INTO data_sets(dataset,columns_json) VALUES (%s,%s)', ()))
        self.assertIn('information_schema.columns', cursor.execute.call_args.args[0])
        self.assertEqual(cursor.execute.call_count, 1)

    def test_generated_id_is_returned_for_serial_tables(self):
        connection = PostgresConnection.__new__(PostgresConnection)
        connection.raw = MagicMock()
        connection.raw.cursor.return_value.fetchone.side_effect = [('items_id_seq',), (42,)]
        self.assertEqual(connection._last_insert_id('INSERT INTO items(value) VALUES (%s)', ('test',)), 42)


if __name__ == '__main__':
    unittest.main()
