"""Customer/project aging uses each FBL5N amount once and shares export filters."""
import io
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing, contextmanager
from decimal import Decimal
from pathlib import Path

from openpyxl import load_workbook
from pypdf import PdfReader
from werkzeug.datastructures import MultiDict

from aging_all_group import BUCKETS, make_aging_all_group, make_aging_customer_project
from app import create_app


class CustomerProjectAgingTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.database = str(Path(self.temp.name) / 'customer-project.sqlite3')
        self.config = {'TESTING': True, 'DATABASE': self.database,
                       'SECRET_KEY': 'customer-project-test', 'AUTH_REQUIRED': False}
        self.app = create_app(self.config)
        self.client = self.app.test_client()
        columns = ['Customer', 'Name 2', 'Project', 'Amount in local currency',
                   'Arrears after net due date', 'Clearing Document']
        rows = [['00001', 'Wrong name', 'Wrong project', amount, days, '2026-10-01']
                for amount, days in zip(range(10, 100, 10), (-1, 0, 1, 45, 46, 135, 136, 365, 366))]
        rows += [
            ['2', 'Wrong name', 'Wrong project', 2000.5, 50, '2026-10-01'],
            ['3', '', '', -100, 400, '2026-10-01'],
            ['4', 'Raw Customer', 'Raw Project', 50, 0, '2026-10-01'],
            ['5', '', '', 25, 0, '2026-09-01'],
            ['1', '', '', 9999, 0, '2025-10-01'],
        ]
        with self.connection() as db:
            db.execute('UPDATE data_sets SET columns_json=? WHERE dataset=?',
                       (json.dumps(columns), 'fbl5n_open_item'))
            self.insert_rows(db, 'fbl5n_open_item', rows)
            self.insert_rows(db, 'soldto_customer', [
                ['1', '', 'Jalan Tol', 'ACME', 'Group A', 'Aktif'],
                ['00002', '', 'Pelabuhan', 'ACME', 'Group A', 'Aktif'],
                ['3', '', 'Jalan Tol', 'Beta', 'Group B', 'Aktif'],
            ])

    def insert_rows(self, db, dataset, rows):
        db.executemany('INSERT INTO data_items(dataset, values_json) VALUES(?,?)',
                       [(dataset, json.dumps(row)) for row in rows])

    @contextmanager
    def connection(self):
        with closing(sqlite3.connect(self.database)) as db:
            with db:
                yield db

    def report(self, **filters):
        with self.connection() as db:
            return make_aging_customer_project(db, MultiDict(filters or {'year': '2026'}))

    def test_mapping_bucket_boundaries_and_totals_match_original_report(self):
        report = self.report()
        rows = report['rows']
        first = rows[0]
        self.assertEqual((first['group'], first['name2']), ('ACME', 'Jalan Tol'))
        self.assertEqual([first['amount_values'][key] for key in BUCKETS],
                         [450, 30, 70, 110, 150, 90])
        self.assertEqual(rows[1]['name2'], 'Pelabuhan')
        self.assertEqual(rows[2]['group'], 'ACME Total')
        self.assertEqual(rows[2]['amount_values']['total'], Decimal('2450.5'))
        self.assertEqual(rows[-1]['amount_values']['total'], Decimal('2425.5'))
        with self.connection() as db:
            original = make_aging_all_group(db, {'year': '2026'})
        self.assertEqual(rows[-1]['amount_values'], original['rows'][-1]['amount_values'])
        for row in rows:
            self.assertEqual(row['amount_values']['total'],
                             sum(row['amount_values'][key] for key in BUCKETS[1:]))

    def test_fallback_and_missing_mapping_keep_source_amounts(self):
        report = self.report()
        details = [row for row in report['rows'] if row['kind'] == 'detail']
        self.assertTrue(any(row['group'] == 'Raw Customer' and row['name2'] == 'Raw Project'
                            and row['amount_values']['total'] == 50 for row in details))
        self.assertTrue(any(row['group'] == 'Tanpa Name 2' and row['name2'] == 'Tanpa Project'
                            and row['amount_values']['total'] == 25 for row in details))

    def test_customer_project_period_soldto_and_multiple_filters(self):
        report = self.report(group='ACME', name='Jalan Tol', month='10', year='2026', soldto='00001')
        self.assertEqual(report['included_count'], 9)
        self.assertEqual(report['rows'][-1]['amount_values']['total'], 450)
        with self.connection() as db:
            report = make_aging_customer_project(db, MultiDict([
                ('group', 'ACME'), ('group', 'Beta'), ('name', 'Jalan Tol'),
                ('year', '2026'), ('month', '9'), ('month', '10')]))
        self.assertEqual(report['rows'][-1]['amount_values']['total'], 350)
        self.assertEqual(self.report(group='ACME', name='Missing')['rows'], [])

    def test_excel_and_pdf_match_filtered_customer_project_rows(self):
        query = {'group': 'ACME', 'name': 'Jalan Tol', 'year': '2026'}
        response = self.client.get('/aging-customer-project/download.xlsx', query_string=query)
        self.assertEqual(response.status_code, 200)
        self.assertIn('AGING_CUSTOMER_PROJECT.xlsx', response.headers['Content-Disposition'])
        workbook = load_workbook(io.BytesIO(response.data))
        self.addCleanup(workbook.close)
        sheet = workbook.active
        self.assertEqual(sheet.title, 'AGING CUSTOMER & PROJECT')
        self.assertEqual([cell.value for cell in sheet[1]],
                         ['NAME2', 'PROJECT', 'TOTAL', 'CURRENT', '0 - 45', '46-135', '136-365', '>365'])
        self.assertEqual(sheet['A2'].value, 'ACME')
        self.assertEqual(sheet['B2'].value, 'Jalan Tol')
        self.assertEqual(sheet['C2'].data_type, 'n')
        self.assertEqual(sheet['C4'].value, 450)
        response = self.client.get('/aging-customer-project/download.pdf', query_string=query)
        self.assertEqual(response.status_code, 200)
        text = '\n'.join(page.extract_text() for page in PdfReader(io.BytesIO(response.data)).pages)
        self.assertIn('AGING CUSTOMER & PROJECT', text)
        self.assertIn('NAME2', text)
        self.assertIn('PROJECT', text)
        self.assertIn('Jalan Tol', text)
        self.assertNotIn('Rp ', text)

    def test_empty_page_exports_and_authentication(self):
        with self.connection() as db:
            db.execute('DELETE FROM data_items')
        response = self.client.get('/?page=aging_customer_project')
        self.assertEqual(response.status_code, 200)
        self.assertIn(b'Belum ada data FBL5N OPEN ITEM', response.data)
        for suffix in ('xlsx', 'pdf'):
            path = '/aging-customer-project/download.' + suffix
            self.assertEqual(self.client.get(path).status_code, 200)
            self.assertEqual(self.client.get(path + '?year=invalid').status_code, 400)
            response = create_app(dict(self.config, AUTH_REQUIRED=True)).test_client().get(path)
            self.assertEqual(response.status_code, 303)
            self.assertEqual(response.location, '/login')

    def test_soldto_updates_change_source_version_and_grouping(self):
        before = self.report()
        with self.connection() as db:
            db.execute('''UPDATE data_items SET values_json=?, version=version+1 WHERE dataset=? AND id=(
                SELECT MIN(id) FROM data_items WHERE dataset=?)''',
                (json.dumps(['1', '', 'Jalan Baru', 'ACME', 'Group A', 'Aktif']),
                 'soldto_customer', 'soldto_customer'))
        after = self.report()
        self.assertNotEqual(before['source_version'], after['source_version'])
        self.assertTrue(any(row['name2'] == 'Jalan Baru' for row in after['rows']))


if __name__ == '__main__':
    unittest.main()
