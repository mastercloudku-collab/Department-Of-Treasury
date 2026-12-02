"""Dashboard warning links select exactly the classified source rows."""
import hashlib
import io
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from openpyxl import load_workbook
from werkzeug.security import generate_password_hash

from app import create_app


class DashboardNoticeTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.database = str(Path(temporary.name) / 'notices.sqlite3')
        self.app = create_app({'TESTING': True, 'AUTH_REQUIRED': False,
                               'DATABASE': self.database, 'SECRET_KEY': 'dashboard-notices'})
        self.client = self.app.test_client()
        self.client.get('/')
        with self.client.session_transaction() as session:
            self.csrf = session['csrf']
        self.columns = ['Customer', 'Document Number', 'Amount in Local Currency', 'Local Currency',
                        'Net Due Date', 'Clearing Date', 'Status', 'Clearing Document',
                        'Tanggal Penarikan SAP', 'Document Type']
        self.ids = {}
        with closing(sqlite3.connect(self.database)) as db, db:
            for dataset in ('fbl5n_open_item', 'fbl5n_all_item'):
                db.execute('UPDATE data_sets SET columns_json=? WHERE dataset=?', (json.dumps(self.columns), dataset))
            for document, amount, currency, due, cleared, status, clearing_document in (
                ('UNKNOWN', 20, 'IDR', '', '', '?', ''),
                ('CLEARED-BAD', 100, 'IDR', '', 'invalid', 'cleared', ''),
                ('CONFLICT', 30, 'IDR', '', '2026-11-02', 'open', '12345'),
                ('OK', 50, 'IDR', '', '2026-11-02', 'cleared', ''),
                ('BAD-AMOUNT', 'invalid', 'IDR', '', '', 'open', ''),
                ('NO-CURRENCY', 10, '', '', '', 'open', ''),
            ):
                values = ['001', document, amount, currency, due, cleared, status, clearing_document,
                          'invalid' if document == 'CLEARED-BAD' else '2026-11-02', 'DZ']
                self.ids[document] = db.execute('INSERT INTO data_items(dataset,values_json) VALUES(?,?)',
                                              ('fbl5n_all_item', json.dumps(values))).lastrowid
            for document, amount, currency, due in (
                ('OPEN-BAD', 'invalid', 'IDR', 'invalid'),
                ('OPEN-OK', 50, 'IDR', '2026-10-01'),
                ('OPEN-USD', 10, 'USD', '2026-10-01'),
            ):
                self.ids[document] = db.execute('INSERT INTO data_items(dataset,values_json) VALUES(?,?)',
                    ('fbl5n_open_item', json.dumps(['001', document, amount, currency, due, '', 'open', '']))).lastrowid

    def dashboard(self):
        response = self.client.get('/ds-dashboard/data?period=2026-11&currency=IDR')
        self.assertEqual(response.status_code, 200)
        return response.json

    def test_warning_links_match_source_rows_and_export(self):
        data = self.dashboard()
        self.assertEqual(data['warnings'], [item['message'] for item in data['warning_details']])
        expected = {('fbl5n_all_item', 'extraction_date'): ['CLEARED-BAD'],
                    ('fbl5n_all_item', 'amount'): ['BAD-AMOUNT'],
                    ('fbl5n_all_item', 'currency'): ['NO-CURRENCY'],
                    ('fbl5n_open_item', 'amount'): ['OPEN-BAD'],
                    ('fbl5n_open_item', 'due_date'): ['OPEN-BAD']}
        for warning in data['warning_details']:
            if warning.get('action') == 'currency':
                self.assertNotIn('url', warning)
                continue
            params = parse_qs(urlsplit(warning['url']).query)
            self.assertEqual(params['page'], [warning['dataset']])
            issue = warning['issue'].removeprefix('dashboard_')
            response = self.client.get(f"/database/{warning['dataset']}/selection",
                                       query_string={'data_issue': warning['issue']})
            self.assertEqual(response.status_code, 200)
            self.assertEqual({row['id'] for row in response.json['selection']},
                             {self.ids[document] for document in expected[warning['dataset'], issue]})
            self.assertEqual(self.client.get(warning['url']).status_code, 200)
        response = self.client.get('/database/fbl5n_all_item/download.xlsx?data_issue=dashboard_extraction_date')
        book = load_workbook(io.BytesIO(response.data))
        try:
            self.assertEqual(book.active.max_row, 2)
            self.assertEqual(book.active.cell(2, 2).value, 'CLEARED-BAD')
        finally:
            book.close()

    def test_edit_focuses_extraction_date_and_fixed_row_leaves_results(self):
        identifier = self.ids['CLEARED-BAD']
        path = f'/?page=fbl5n_all_item&data_issue=dashboard_extraction_date&edit={identifier}'
        html = self.client.get(path).get_data(as_text=True)
        self.assertIn('id="data-field-8"', html)
        self.assertIn('data-field-problem', html)
        with closing(sqlite3.connect(self.database)) as db:
            revision = db.execute("SELECT revision FROM data_sets WHERE dataset='fbl5n_all_item'").fetchone()[0]
        values = ['001', 'CLEARED-BAD', '100', 'IDR', '', 'invalid', 'cleared', '', '2026-11-03', 'DZ']
        response = self.client.post(f'/database/fbl5n_all_item/{identifier}/edit', data={
            'csrf': self.csrf, 'schema_revision': revision, 'version': '1',
            'data_issue': 'dashboard_extraction_date',
            **{f'field_{index}': value for index, value in enumerate(values)}})
        self.assertEqual(response.status_code, 303)
        self.assertIn('data_issue=dashboard_extraction_date', response.location)
        self.assertEqual(self.client.get('/database/fbl5n_all_item/selection?data_issue=dashboard_extraction_date').json['count'], 0)

    def test_diagnostics_follow_document_amount_when_local_amount_is_unusable(self):
        columns = self.columns + ['Amount in Document Currency', 'Document Currency']
        with closing(sqlite3.connect(self.database)) as db, db:
            db.execute("UPDATE data_sets SET columns_json=? WHERE dataset='fbl5n_all_item'", (json.dumps(columns),))
            for identifier, raw in db.execute("SELECT id,values_json FROM data_items WHERE dataset='fbl5n_all_item'").fetchall():
                values = json.loads(raw)
                values[2] = 'invalid'
                values.extend(['invalid' if identifier == self.ids['BAD-AMOUNT'] else 10,
                               '' if identifier == self.ids['NO-CURRENCY'] else 'USD'])
                db.execute('UPDATE data_items SET values_json=? WHERE id=?', (json.dumps(values), identifier))
        data = self.dashboard()
        self.assertEqual(data['sources'][1]['basis'], 'document')
        response = self.client.get('/database/fbl5n_all_item/selection?data_issue=dashboard_amount')
        self.assertEqual([row['id'] for row in response.json['selection']], [self.ids['BAD-AMOUNT']])
        html = self.client.get('/?page=fbl5n_all_item&data_issue=dashboard_amount').get_data(as_text=True)
        self.assertIn('#data-field-10', html)

    def test_missing_columns_open_upload_and_target_save_keeps_links(self):
        saved = self.client.post('/ds-dashboard/target', data={
            'csrf': self.csrf, 'period': '2026-11', 'currency': 'IDR', 'target': '100', 'revision': '0'})
        self.assertEqual(saved.status_code, 200)
        self.assertTrue(all('url' in row for row in saved.json['warning_details'] if row.get('dataset')))
        with closing(sqlite3.connect(self.database)) as db, db:
            db.execute("UPDATE data_sets SET columns_json='[]' WHERE dataset='fbl5n_all_item'")
        warnings = self.dashboard()['warning_details']
        missing = [row for row in warnings if row.get('dataset') == 'fbl5n_all_item' and row.get('issue') is None]
        self.assertTrue(missing)
        self.assertTrue(all(row['url'].endswith('#upload-title') for row in missing))

    def test_diagnostic_validation_and_menu_permissions(self):
        for dataset, issue in (('soldto_customer', 'amount'), ('fbl5n_open_item', 'status'),
                               ('fbl5n_all_item', 'due_date'), ('fbl5n_all_item', 'unknown')):
            self.assertEqual(self.client.get(f'/?page={dataset}&data_issue=dashboard_{issue}').status_code, 400)
        password = generate_password_hash('test-password-123')
        with closing(sqlite3.connect(self.database)) as db, db:
            db.execute('''INSERT INTO access_authorizations(otorisasi,akses,user_name,password_hash,menus_json)
                VALUES ('STAFF','TERTENTU (Centang Menu)','staff',?,?)''',
                (password, json.dumps(['dashboard_kpi_ds'])))
        self.app.config['AUTH_REQUIRED'] = True
        with self.client.session_transaction() as session:
            session.update(user_id=1, auth_source='authorization', auth_version=hashlib.sha256(password.encode()).hexdigest())
        self.assertTrue(all('url' not in row for row in self.dashboard()['warning_details']))
        self.assertEqual(self.client.get('/?page=fbl5n_all_item&data_issue=dashboard_status').status_code, 403)


if __name__ == '__main__':
    unittest.main()
