"""Warning destinations identify the same rows as their reports, across pages."""
import hashlib
import io
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from openpyxl import load_workbook
from werkzeug.datastructures import MultiDict
from werkzeug.security import generate_password_hash

from app import create_app
from ds_customer_dashboard import make_customer_dashboard
from ds_receipts import make_receipts, receipt_parameters
from ds_trend_report import _monthly_source


class DataQualityTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.database = str(Path(temporary.name) / 'quality.sqlite3')
        self.app = create_app({'TESTING': True, 'AUTH_REQUIRED': False,
                               'DATABASE': self.database, 'SECRET_KEY': 'data-quality-tests'})
        self.client = self.app.test_client()
        self.client.get('/')
        with self.client.session_transaction() as session:
            self.csrf = session['csrf']
        self.columns = ['Tanggal Penarikan SAP', 'Document Type', 'Amount in local currency', 'Document Number', 'Text']
        self.ids = {}
        with closing(sqlite3.connect(self.database)) as db, db:
            db.execute("UPDATE data_sets SET columns_json=? WHERE dataset='fbl5n_all_item'", (json.dumps(self.columns),))
            for index in range(55):
                self.insert(db, f'BAD-{index:02}', '2026-10-01', 'RV', 'invalid')
            self.insert(db, 'BAD-DATE', 'invalid', 'DZ', 'invalid')
            self.insert(db, 'OTHER-TYPE', '2025-01-01', 'DR', 'invalid')
            self.insert(db, 'EMPTY-TYPE', 'invalid', '', 'invalid')
            self.insert(db, 'VALID', '2026-10-01', 'RV', 100)
            self.insert(db, 'ZERO', '2026-10-01', 'RV', 0)
            self.insert(db, 'PRIOR-PAYMENT', '2025-02-01', 'DZ', 'invalid')
            self.insert(db, 'CURRENT-PAYMENT', '2026-10-01', 'DZ', 'invalid')
            db.execute("UPDATE data_sets SET columns_json=? WHERE dataset='fbl5n_open_item'", (json.dumps(self.columns),))
            db.execute('INSERT INTO data_items(dataset,values_json) VALUES (?,?)',
                       ('fbl5n_open_item', json.dumps(['2025-12-31', 'RV', 'bad', 'OPEN', ''])))

    def insert(self, db, document, date, kind, amount):
        result = db.execute('INSERT INTO data_items(dataset,values_json) VALUES (?,?)',
                            ('fbl5n_all_item', json.dumps([date, kind, amount, document, 'invalid keyword in text'])))
        self.ids[document] = result.lastrowid

    def selection(self, **filters):
        response = self.client.get('/database/fbl5n_all_item/selection', query_string={'data_issue': 'customer', **filters})
        self.assertEqual(response.status_code, 200)
        return response.json

    def test_warning_and_filtered_rows_match_without_using_text_search(self):
        with closing(sqlite3.connect(self.database)) as db:
            report = make_customer_dashboard(db, MultiDict({'customer_year': '2026'}))
        selection = self.selection()
        self.assertEqual(selection['count'], report['invalid_date'] + report['invalid_amount'])
        self.assertEqual(selection['count'], 59)
        identifiers = {row['id'] for row in selection['selection']}
        self.assertNotIn(self.ids['VALID'], identifiers)
        self.assertNotIn(self.ids['ZERO'], identifiers)
        self.assertNotIn(self.ids['EMPTY-TYPE'], identifiers)
        html = self.client.get('/?page=dashboard_customer&customer_year=2026').get_data(as_text=True)
        self.assertIn('data_issue=customer#data-quality-summary', html)
        self.assertIn('Periksa data', html)

    def test_pagination_export_and_search_keep_the_diagnostic_filter(self):
        html = self.client.get('/?page=fbl5n_all_item&data_issue=customer&p=2').get_data(as_text=True)
        self.assertIn('Halaman 2 dari 2', html)
        self.assertIn('data-cell-problem', html)
        self.assertIn('data_issue=customer', html)
        response = self.client.get('/database/fbl5n_all_item/download.xlsx?data_issue=customer')
        book = load_workbook(io.BytesIO(response.data))
        try:
            self.assertEqual(book.active.max_row, 60)
            documents = {row[3] for row in book.active.iter_rows(min_row=2, values_only=True)}
            self.assertNotIn('VALID', documents)
            self.assertIn('BAD-DATE', documents)
        finally:
            book.close()
        self.assertEqual(self.selection(q='CURRENT-PAYMENT')['count'], 1)
        self.assertEqual(self.selection(data_issue='customer_date')['count'], 1)
        self.assertEqual(self.selection(data_issue='customer_amount')['count'], 58)

    def test_edit_targets_problem_field_and_fixed_row_leaves_the_list(self):
        identifier = self.ids['CURRENT-PAYMENT']
        html = self.client.get('/?page=fbl5n_all_item&data_issue=customer').get_data(as_text=True)
        self.assertIn('#data-field-2', html)
        edit = self.client.get(f'/?page=fbl5n_all_item&data_issue=customer&edit={identifier}').get_data(as_text=True)
        self.assertIn('data-field-problem', edit)
        with closing(sqlite3.connect(self.database)) as db:
            revision = db.execute("SELECT revision FROM data_sets WHERE dataset='fbl5n_all_item'").fetchone()[0]
        values = ['2026-10-01', 'DZ', '-1000', 'CURRENT-PAYMENT', 'invalid keyword in text']
        response = self.client.post(f'/database/fbl5n_all_item/{identifier}/edit', data={
            'csrf': self.csrf, 'schema_revision': revision, 'version': '1', 'data_issue': 'customer',
            **{f'field_{index}': value for index, value in enumerate(values)}})
        self.assertEqual(response.status_code, 303)
        self.assertIn('data_issue=customer', response.location)
        self.assertEqual(self.selection()['count'], 58)
        self.assertNotIn(identifier, {row['id'] for row in self.selection()['selection']})

    def test_trend_and_receipts_use_their_own_document_and_year_rules(self):
        with closing(sqlite3.connect(self.database)) as db:
            trend = _monthly_source(db)
            receipt = make_receipts(db, receipt_parameters(MultiDict({'year': '2026'})))
        self.assertEqual(self.selection(data_issue='trend')['count'], trend['invalid_date'] + trend['invalid_amount'])
        filtered = self.selection(data_issue='receipts', issue_year='2026', issue_type=['AB', 'DZ', 'DA'])
        self.assertEqual(filtered['count'], receipt['invalid_date'] + receipt['invalid_amount'])
        self.assertEqual(filtered['count'], 2)
        response = self.client.get('/database/fbl5n_open_item/selection?data_issue=open_amount')
        self.assertEqual(response.json['count'], 1)

    def test_invalid_diagnostics_do_not_change_scope_or_bypass_access(self):
        for path in ('/?page=fbl5n_all_item&data_issue=unknown', '/?page=soldto_customer&data_issue=customer',
                     '/?page=fbl5n_all_item&data_issue=receipts',
                     '/?page=fbl5n_all_item&data_issue=receipts&issue_year=2026&issue_type=RV'):
            self.assertEqual(self.client.get(path).status_code, 400, path)
        password = generate_password_hash('test-password-123')
        with closing(sqlite3.connect(self.database)) as db, db:
            db.execute('''INSERT INTO access_authorizations(otorisasi,akses,user_name,password_hash,menus_json)
                VALUES ('STAFF','TERTENTU (Centang Menu)','staff',?,?)''', (password, json.dumps(['dashboard_customer'])))
        self.app.config['AUTH_REQUIRED'] = True
        with self.client.session_transaction() as session:
            session.update(user_id=1, auth_source='authorization', auth_version=hashlib.sha256(password.encode()).hexdigest())
        html = self.client.get('/?page=dashboard_customer&customer_year=2026').get_data(as_text=True)
        self.assertNotIn('data_issue=customer', html)
        self.assertEqual(self.client.get('/?page=fbl5n_all_item&data_issue=customer').status_code, 403)


if __name__ == '__main__':
    unittest.main()
