"""ALL ITEM bulk deletion must use SAP extraction dates and require a preview."""
import hashlib
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from werkzeug.security import generate_password_hash

from app import create_app


DATASET = 'fbl5n_all_item'
PATH = '/database/fbl5n_all_item/sap-date/delete'


class SAPDateDeleteTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.database = str(Path(temporary.name) / 'delete.sqlite3')
        self.app = create_app({'TESTING': True, 'DATABASE': self.database,
                               'AUTH_REQUIRED': False, 'SECRET_KEY': 'sap-date-delete-tests'})
        self.client = self.app.test_client()
        self.client.get('/')
        with self.client.session_transaction() as session:
            self.csrf = session['csrf']
        self.columns = ['Document Number', 'Clearing Document', 'Tanggal Penarikan SAP', 'Customer']
        with closing(sqlite3.connect(self.database)) as db, db:
            db.execute('UPDATE data_sets SET columns_json=? WHERE dataset=?', (json.dumps(self.columns), DATASET))
            for index in range(55):
                self.insert(db, [f'INV-{index:03}', '2026-09-30', '2026-10-31', '001'])
            self.insert(db, ['FORMATTED', '2026-09-30', '31/10/2026', '002'])
            self.insert(db, ['TIME', '2026-09-30', '2026-10-31T08:30:00', '002'])
            self.insert(db, ['KEEP-CLEARING', '2026-10-31', '2026-11-01', '003'])
            self.insert(db, ['KEEP-BLANK', '2026-10-31', '', '003'])
            self.insert(db, ['KEEP-INVALID', '2026-10-31', 'not a date', '003'])
            db.execute('INSERT INTO data_items(dataset,values_json) VALUES(?,?)',
                       ('fbl5n_open_item', json.dumps(['OPEN', '', '2026-10-31'])))

    @staticmethod
    def insert(db, values):
        db.execute('INSERT INTO data_items(dataset,values_json) VALUES(?,?)', (DATASET, json.dumps(values)))

    def records(self, dataset=DATASET):
        with closing(sqlite3.connect(self.database)) as db:
            return db.execute('SELECT id,values_json FROM data_items WHERE dataset=? ORDER BY id', (dataset,)).fetchall()

    def delete(self, **overrides):
        return self.client.post(PATH, data={
            'csrf': self.csrf, 'sap_date': '2026-10-31', 'expected_count': '57', **overrides}, follow_redirects=True)

    def test_preview_uses_extraction_date_across_all_rows_and_filters(self):
        original = self.records()
        html = self.client.get('/', query_string={
            'page': DATASET, 'q': 'KEEP', 'customer': '003', 'sap_delete_date': '2026-10-31',
        }).get_data(as_text=True)
        self.assertIn('Hapus berdasarkan Tanggal Penarikan SAP', html)
        self.assertIn('<select id="sap-delete-date" name="sap_delete_date"', html)
        self.assertIn('31-Oct-2026 · 57 baris', html)
        self.assertIn('01-Nov-2026 · 1 baris', html)
        self.assertNotIn('value="2026-09-30"', html)
        self.assertIn('57 baris cocok dengan tanggal 2026-10-31', html)
        self.assertIn('name="expected_count" value="57"', html)
        self.assertEqual(self.records(), original)

    def test_delete_matches_only_sap_dates_and_keeps_other_datasets(self):
        open_before = self.records('fbl5n_open_item')
        response = self.delete()
        self.assertIn('57 baris dengan Tanggal Penarikan SAP 2026-10-31 berhasil dihapus', response.get_data(as_text=True))
        remaining = [json.loads(row[1])[0] for row in self.records()]
        self.assertEqual(remaining, ['KEEP-CLEARING', 'KEEP-BLANK', 'KEEP-INVALID'])
        self.assertEqual(self.records('fbl5n_open_item'), open_before)

    def test_stale_preview_and_repeated_delete_are_safe(self):
        with closing(sqlite3.connect(self.database)) as db, db:
            self.insert(db, ['LATE', '', '2026-10-31', '004'])
        before = self.records()
        response = self.delete()
        self.assertIn('berubah dari 57 menjadi 58', response.get_data(as_text=True))
        self.assertEqual(self.records(), before)
        self.delete(expected_count='58')
        remaining = self.records()
        self.delete(expected_count='58')
        self.assertEqual(self.records(), remaining)

    def test_invalid_dates_missing_preview_and_missing_column_do_not_delete(self):
        before = self.records()
        for changes in ({'sap_date': ''}, {'sap_date': '2026-02-30'}, {'sap_date': '31/10/2026'},
                        {'expected_count': ''}, {'expected_count': '0'}, {'expected_count': '-1'},
                        {'expected_count': '1 OR 1=1'}):
            self.delete(**changes)
            self.assertEqual(self.records(), before, changes)
        with closing(sqlite3.connect(self.database)) as db, db:
            db.execute('UPDATE data_sets SET columns_json=? WHERE dataset=?',
                       (json.dumps(['Document Number', 'Clearing Document']), DATASET))
        self.assertIn('Kolom Tanggal Penarikan SAP tidak ditemukan', self.delete().get_data(as_text=True))
        self.assertEqual(self.records(), before)

    def test_post_csrf_login_and_menu_permission_are_required(self):
        before = self.records()
        self.assertEqual(self.client.get(PATH).status_code, 405)
        self.assertEqual(self.client.post(PATH, data={'sap_date': '2026-10-31'}).status_code, 400)
        password_hash = generate_password_hash('test-password-123')
        with closing(sqlite3.connect(self.database)) as db, db:
            db.execute('''INSERT INTO access_authorizations(otorisasi,akses,user_name,password_hash,menus_json)
                VALUES ('STAFF','TERTENTU (Centang Menu)','staff',?,?)''',
                       (password_hash, json.dumps(['fbl5n_open_item'])))
        self.app.config['AUTH_REQUIRED'] = True
        self.assertEqual(self.client.post(PATH, data={'csrf': self.csrf}).status_code, 303)
        with self.client.session_transaction() as session:
            session.update(user_id=1, auth_source='authorization',
                           auth_version=hashlib.sha256(password_hash.encode()).hexdigest())
        self.assertEqual(self.client.post(PATH, data={'csrf': self.csrf, 'page': 'fbl5n_open_item'}).status_code, 403)
        with closing(sqlite3.connect(self.database)) as db, db:
            db.execute("UPDATE access_authorizations SET akses='HANYA MELIHAT'")
        self.assertEqual(self.client.post(PATH, data={'csrf': self.csrf}).status_code, 403)
        html = self.client.get('/?page=fbl5n_all_item&sap_delete_date=2026-10-31').get_data(as_text=True)
        self.assertNotIn('action="' + PATH + '"', html)
        self.assertEqual(self.records(), before)
        with closing(sqlite3.connect(self.database)) as db, db:
            db.execute("UPDATE access_authorizations SET akses='TERTENTU (Centang Menu)',menus_json=?",
                       (json.dumps([DATASET]),))
        self.delete()
        self.assertEqual(len(self.records()), 3)

    def test_open_item_clearing_deletion_keeps_its_original_column_and_route(self):
        before = self.records()
        with closing(sqlite3.connect(self.database)) as db, db:
            db.execute('UPDATE data_sets SET columns_json=? WHERE dataset=?',
                       (json.dumps(self.columns), 'fbl5n_open_item'))
            db.execute('UPDATE data_items SET values_json=? WHERE dataset=?',
                       (json.dumps(['OPEN', '2026-09-30', '2026-10-31', '001']), 'fbl5n_open_item'))
        response = self.client.post('/database/fbl5n_open_item/clearing-date/delete', data={
            'csrf': self.csrf, 'clearing_date': '2026-09-30', 'expected_count': '1'}, follow_redirects=True)
        self.assertIn('1 baris dengan Clearing Document 2026-09-30 berhasil dihapus', response.get_data(as_text=True))
        self.assertEqual(self.records('fbl5n_open_item'), [])
        self.assertEqual(self.records(), before)


if __name__ == '__main__':
    unittest.main()
