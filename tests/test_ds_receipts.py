"""Monthly receipt calculations and customer forecasts use isolated databases."""
import io
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from decimal import Decimal
from pathlib import Path

from openpyxl import load_workbook
from pypdf import PdfReader
from werkzeug.datastructures import MultiDict

from app import create_app
from database_items import ALL_ITEM_COLUMNS
from ds_receipts import make_receipts, receipt_parameters


class DSReceiptTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.database = str(Path(self.temp.name) / 'receipts.sqlite3')
        self.config = {'TESTING': True, 'DATABASE': self.database,
                       'SECRET_KEY': 'ds-receipt-tests', 'AUTH_REQUIRED': False}
        self.app = create_app(self.config)
        self.client = self.app.test_client()
        self.client.get('/')
        with self.client.session_transaction() as session:
            self.csrf = session['csrf']
        self.source = [
            ('0001', 'DZ', -1000, '2026-01-05'),
            ('1', 'AB', 100, '2026-01-06'),
            ('2', 'DA', -2000.25, '2026-02-05'),
            ('1', 'RV', 500000, '2026-01-06'),
            ('3', 'DZ', -300, '2026-12-01'),
            ('1', 'DZ', -99999, '2025-01-01'),
            ('1', 'DZ', -999, 'invalid'),
            ('1', 'DZ', 'invalid', '2026-03-01'),
        ]
        with closing(sqlite3.connect(self.database)) as db:
            with db:
                for customer, kind, amount, extraction in self.source:
                    values = {'Customer': customer, 'Name 1': 'Raw Customer ' + customer,
                              'Document Type': kind, 'Amount in local currency': amount,
                              'Amount in doc. curr.': 99999999,
                              'Tanggal Penarikan SAP': extraction,
                              'Posting Date': '2026-01-15', 'Document Date': '2026-04-01',
                              'Clearing Document': '2026-05-01', 'Document currency': 'IDR'}
                    db.execute('INSERT INTO data_items(dataset,values_json) VALUES(?,?)',
                               ('fbl5n_all_item', json.dumps([values.get(column, '') for column in ALL_ITEM_COLUMNS])))
                for values in [['1', '', 'Project A', 'ADHI BETON', 'ADHI', 'Aktif'],
                               ['00002', '', 'Project B', 'ADHI BETON', 'ADHI', 'Aktif']]:
                    db.execute('INSERT INTO data_items(dataset,values_json) VALUES(?,?)',
                               ('soldto_customer', json.dumps(values)))
        self.query = {'year': '2026', 'forecast_month': '8'}

    def report(self, **overrides):
        with closing(sqlite3.connect(self.database)) as db:
            return make_receipts(db, receipt_parameters(MultiDict({**self.query, **overrides})))

    def add_action(self, amount='10000000', customer='1', year='2026', month='Agustus'):
        with closing(sqlite3.connect(self.database)) as db:
            columns, revision = db.execute("SELECT columns_json,revision FROM data_sets WHERE dataset='action_prognose'").fetchone()
        values = {'TAHUN': year, 'BULAN': month, 'CUSTOMER': customer, 'PROGNOSE': amount}
        data = {'csrf': self.csrf, 'schema_revision': revision}
        data.update({f'field_{index}': values.get(column, '') for index, column in enumerate(json.loads(columns))})
        return self.client.post('/database/action_prognose/add', data=data)

    def test_net_receipts_by_extraction_month_name2_and_default_document_types(self):
        view = self.report()
        self.assertEqual(view['params']['date_basis'], 'extraction')
        self.assertEqual(view['date_label'], 'Tanggal Penarikan SAP')
        self.assertEqual([row['customer'] for row in view['rows']], ['ADHI BETON', 'Raw Customer 3'])
        self.assertEqual(view['rows'][0]['values'][:2], [900, Decimal('2000.25')])
        self.assertEqual(view['totals'][11], 300)
        self.assertEqual(sum(view['totals']), Decimal('3200.25'))
        self.assertEqual(view['included_count'], 4)
        self.assertEqual(view['invalid_date'], 1)
        self.assertEqual(view['invalid_amount'], 1)
        self.assertIsNone(view['forecast_total'])
        self.assertEqual(view['forecast_label'], 'AGS 2026')
        self.assertNotIn('Rp', ''.join(view['total_amounts']))

    def test_date_basis_sign_customer_year_and_type_filters(self):
        source = self.report(amount_mode='source')
        self.assertEqual(source['totals'][0], -900)
        for basis in ('extraction', 'posting', 'document', 'clearing'):
            with self.subTest(date_basis=basis):
                view = self.report(date_basis=basis)
                self.assertEqual(view['params']['date_basis'], 'extraction')
                self.assertEqual(view['totals'], self.report()['totals'])
        only_dz = self.report(document_type=['DZ'], types_set='1', customer='ADHI BETON')
        self.assertEqual(only_dz['totals'][0], 1000)
        self.assertEqual(sum(self.report(year='2025')['totals']), 99999)
        self.assertEqual(sum(self.report(types_set='1')['totals']), 0)

    def test_all_twelve_columns_use_extraction_month_and_changes_move_the_amount(self):
        with closing(sqlite3.connect(self.database)) as db:
            with db:
                db.execute("DELETE FROM data_items WHERE dataset='fbl5n_all_item'")
                for month in range(1, 13):
                    for amount in (-100 * month, month):
                        values = {'Customer': '1', 'Document Type': 'DZ',
                                  'Tanggal Penarikan SAP': f'2026-{month:02}-15',
                                  'Posting Date': '2026-01-15',
                                  'Amount in local currency': amount}
                        record = db.execute('INSERT INTO data_items(dataset,values_json) VALUES(?,?)',
                                            ('fbl5n_all_item', json.dumps([values.get(column, '') for column in ALL_ITEM_COLUMNS])))
                        if month == 1 and amount == -100:
                            january_id = record.lastrowid
        view = self.report()
        self.assertEqual(view['totals'], [Decimal(99 * month) for month in range(1, 13)])
        self.assertEqual(view['rows'][0]['values'], view['totals'])
        self.assertEqual(view['included_count'], 24)
        self.assertEqual(sum(view['totals']), 7722)
        with closing(sqlite3.connect(self.database)) as db:
            with db:
                row = json.loads(db.execute('SELECT values_json FROM data_items WHERE id=?', (january_id,)).fetchone()[0])
                row[ALL_ITEM_COLUMNS.index('Tanggal Penarikan SAP')] = '2026-10-31'
                db.execute('UPDATE data_items SET values_json=?,version=version+1 WHERE id=?', (json.dumps(row), january_id))
        updated = self.report()
        self.assertEqual(updated['totals'][0], -1)
        self.assertEqual(updated['totals'][9], 1090)
        self.assertEqual(sum(updated['totals']), sum(view['totals']))
        self.assertNotEqual(updated['source_version'], view['source_version'])

    def test_missing_extraction_date_never_uses_posting_date(self):
        with closing(sqlite3.connect(self.database)) as db:
            with db:
                row_id, raw = db.execute("SELECT id,values_json FROM data_items WHERE dataset='fbl5n_all_item' ORDER BY id LIMIT 1").fetchone()
                values = json.loads(raw)
                values[ALL_ITEM_COLUMNS.index('Tanggal Penarikan SAP')] = ''
                db.execute('UPDATE data_items SET values_json=? WHERE id=?', (json.dumps(values), row_id))
        view = self.report()
        self.assertEqual(view['totals'][0], -100)
        self.assertEqual(view['invalid_date'], 2)
        self.assertEqual(sum(view['totals']), Decimal('2200.25'))

    def test_action_forecasts_follow_month_and_year_without_changing_receipts(self):
        original = self.report()['totals']
        self.assertEqual(self.add_action('10.000.000,25').status_code, 303)
        view = self.report()
        self.assertEqual(view['forecast_total'], Decimal('10000000.25'))
        self.assertEqual(view['totals'], original)
        self.assertIsNone(self.report(forecast_month='9')['forecast_total'])
        self.assertIsNone(self.report(year='2025')['forecast_total'])
        # Legacy manual forecasts no longer override Action & Prognose.
        with closing(sqlite3.connect(self.database)) as db, db:
            db.execute("INSERT INTO ds_receipt_forecasts VALUES(2026,8,'ADHI BETON','99999999',1)")
        self.assertEqual(self.report()['forecast_total'], Decimal('10000000.25'))

    def test_action_forecasts_aggregate_customer_mapping_and_keep_forecast_only_customers(self):
        for customer, amount in [('1', '50'), ('00002', '25'), ('99', '100')]:
            self.add_action(amount, customer=customer)
        view = self.report()
        forecasts = {row['customer']: row['forecast'] for row in view['rows']}
        self.assertEqual(forecasts['ADHI BETON'], 75)
        self.assertEqual(forecasts['99'], 100)
        self.assertEqual(view['forecast_total'], 175)
        self.assertEqual(self.report(customer='ADHI BETON')['forecast_total'], 75)

    def test_invalid_action_amount_and_filter_values_are_rejected(self):
        self.add_action('not a number')
        self.assertIsNone(self.report()['forecast_total'])
        self.add_action('0')
        self.assertEqual(self.report()['forecast_total'], 0)
        for query in ({'year': 'invalid'}, {'forecast_month': '13'}, {'date_basis': 'unknown'},
                      {'amount_mode': 'absolute'}, {'document_type': 'RV'}):
            response = self.client.get('/', query_string={'page': 'penerimaan_transaksi_ds', **query})
            self.assertEqual(response.status_code, 400)

    def test_exports_keep_months_numeric_forecasts_and_applied_rules(self):
        self.add_action('10000000')
        response = self.client.get('/ds-receipts/download.xlsx', query_string=self.query)
        self.assertEqual(response.status_code, 200)
        book = load_workbook(io.BytesIO(response.data))
        self.addCleanup(book.close)
        sheet = book.active
        self.assertIn('2026', sheet['A1'].value)
        self.assertEqual(sheet['O3'].value, 'PROGNOSE\nAGS 2026')
        self.assertEqual(sheet['N3'].value, 'TOTAL SETAHUN')
        self.assertEqual(sheet['N5'].value, 2900.25)
        self.assertEqual(sheet['B5'].value, 900)
        self.assertEqual(sheet['C5'].value, 2000.25)
        self.assertEqual(sheet['O5'].value, 10000000)
        self.assertEqual(sheet['O5'].data_type, 'n')
        self.assertEqual(sheet['O7'].value, 10000000)
        self.assertEqual(sheet['A7'].value, 'Grand Total')
        self.assertEqual(sheet['O5'].fill.fgColor.rgb[-6:], 'FFC000')
        self.assertEqual(sheet['M7'].value, 300)
        self.assertIn('Tanggal Penarikan SAP', [row[1].value for row in book['Acuan Laporan'] if len(row) > 1])
        response = self.client.get('/ds-receipts/download.pdf', query_string=self.query)
        self.assertEqual(response.status_code, 200)
        text = '\n'.join(page.extract_text() for page in PdfReader(io.BytesIO(response.data)).pages)
        self.assertIn('ADHI BETON', text)
        self.assertIn('PROGNOSE', text)
        self.assertIn('10.000.000', text)
        self.assertIn('Tanggal Penarikan SAP', text)

    def test_source_and_forecast_versions_change_with_edits(self):
        before = self.report()['source_version']
        self.add_action('100')
        self.assertNotEqual(before, self.report()['source_version'])
        before = self.report()['source_version']
        with closing(sqlite3.connect(self.database)) as db:
            with db:
                db.execute('UPDATE data_items SET version=version+1 WHERE dataset=?', ('soldto_customer',))
        self.assertNotEqual(before, self.report()['source_version'])

    def test_empty_report_exports_and_authentication(self):
        with closing(sqlite3.connect(self.database)) as db:
            with db:
                db.execute('DELETE FROM data_items')
        self.assertEqual(self.client.get('/?page=penerimaan_transaksi_ds').status_code, 200)
        self.assertEqual(self.report()['rows'], [])
        self.assertEqual(self.client.get('/ds-receipts/download.xlsx').status_code, 200)
        self.assertEqual(self.client.get('/ds-receipts/download.pdf').status_code, 200)
        authenticated = create_app(dict(self.config, AUTH_REQUIRED=True)).test_client()
        self.assertEqual(authenticated.get('/?page=penerimaan_transaksi_ds').status_code, 303)
        self.assertEqual(authenticated.get('/ds-receipts/download.xlsx').status_code, 303)
        self.assertEqual(self.client.post('/ds-receipts/forecasts', data={}).status_code, 404)


if __name__ == '__main__':
    unittest.main()
