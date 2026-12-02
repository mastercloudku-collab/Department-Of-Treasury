"""Invoice spreadsheet calculations, atomic persistence and Excel interchange.

Every case uses a temporary database; production invoices are never changed.
"""
import io
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from decimal import Decimal
from pathlib import Path

from openpyxl import load_workbook

from app import create_app


def invoice_row(**overrides):
    values = {
        'nomor_surat_npo': '007518/KU.02.02/SPT/50057381/2000/09.2026',
        'soldto': '30520', 'tpp_fp': '12 Jul 26',
        'invoice': '018/INV/WITON CILEGON/SI.SMN/100530351/07.2026',
        'spb': 'KU.08.02/WB.48.0433/2026',
        'faktur_pajak': '04002600275162045', 'bulan_release': 'Jul 26',
        'quantity': '485.29', 'sisa_quantity': '14.71',
        'harga_jual': '363967500', 'harga_per_ton': '',
    }
    values.update(overrides)
    return {'id': None, 'values': values}


class InvoiceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.config = {
            'TESTING': True, 'SECRET_KEY': 'invoices-test-secret',
            'AUTH_REQUIRED': False,
            'DATABASE': str(Path(self.temp.name) / 'invoices.sqlite3'),
        }
        self.app = create_app(self.config)
        self.client = self.app.test_client()
        self.client.get('/')
        with self.client.session_transaction() as session:
            self.csrf = session['csrf']

    def tearDown(self):
        self.temp.cleanup()

    def state(self, client=None):
        response = (client or self.client).get('/invoices/data')
        self.assertEqual(response.status_code, 200, response.get_data(as_text=True))
        return response.json

    def save(self, rows, revision=None, csrf=None):
        return self.client.post('/invoices/save', data={
            'csrf': self.csrf if csrf is None else csrf,
            'revision': self.state()['revision'] if revision is None else revision,
            'rows': json.dumps(rows),
        })

    def save_ok(self, rows, **kwargs):
        response = self.save(rows, **kwargs)
        self.assertEqual(response.status_code, 200, response.get_data(as_text=True))
        return self.state()

    def assert_decimal(self, actual, expected):
        self.assertEqual(Decimal(str(actual)), Decimal(str(expected)))

    def assert_money(self, values, expected):
        for field, amount in expected.items():
            with self.subTest(field=field):
                self.assert_decimal(values[field], amount)

    def workbook(self, path='/invoices/template.xlsx'):
        response = self.client.get(path)
        self.assertEqual(response.status_code, 200)
        self.assertIn('.xlsx', response.headers['Content-Disposition'])
        return load_workbook(io.BytesIO(response.data))

    @staticmethod
    def workbook_bytes(workbook):
        output = io.BytesIO()
        workbook.save(output)
        workbook.close()
        output.seek(0)
        return output

    def import_file(self, file, revision=None, filename='tagihan.xlsx', csrf=None):
        return self.client.post('/invoices/import', data={
            'csrf': self.csrf if csrf is None else csrf,
            'revision': self.state()['revision'] if revision is None else revision,
            'excel_file': (file, filename),
        })

    def test_navigation_and_empty_sheet(self):
        response = self.client.get('/?page=input_data_tagihan')
        self.assertEqual(response.status_code, 200)
        html = response.get_data(as_text=True)
        self.assertIn('Input Data Tagihan', html)
        self.assertIn('Dokumen Tagihan', html)
        for identifier in ('invoice-sheet', 'invoice-body', 'invoice-add-row',
                           'invoice-save', 'invoice-status', 'invoice-total'):
            self.assertIn(f'id="{identifier}"', html)
        self.assertEqual(self.state()['rows'], [])

    def test_screenshot_formula_values_match_exactly(self):
        state = self.save_ok([invoice_row()])
        expected = {
            'harga_jual': '363967500', 'dpp': '333636875',
            'ppn': '40036425', 'pph': '5459512.50',
            'nilai_piutang': '404003925', 'tagihan_wapu': '328177362.50',
            'tagihan_wapu_ppn': '368213787.50',
        }
        self.assert_money(state['rows'][0]['computed'], expected)
        self.assert_money(state['totals'], expected)
        self.assert_decimal(state['totals']['quantity'], '485.29')
        self.assert_decimal(state['totals']['sisa_quantity'], '0')
        self.assertEqual(state['rows'][0]['values']['sisa_quantity'], '')
        self.assertEqual(state['rows'][0]['values']['faktur_pajak'], '04002600275162045')

    def test_optional_unit_price_and_totals_use_decimal_arithmetic(self):
        state = self.save_ok([
            invoice_row(),
            invoice_row(invoice='SECOND', quantity='2.5', sisa_quantity='0.3',
                        harga_jual='999', harga_per_ton='120000'),
        ])
        self.assert_money(state['rows'][1]['computed'], {
            'harga_jual': '300000', 'dpp': '275000', 'ppn': '33000',
            'pph': '4500', 'nilai_piutang': '333000',
            'tagihan_wapu': '270500', 'tagihan_wapu_ppn': '303500',
        })
        self.assert_money(state['totals'], {
            'harga_jual': '364267500', 'dpp': '333911875',
            'ppn': '40069425', 'pph': '5464012.50',
            'nilai_piutang': '404336925', 'tagihan_wapu': '328447862.50',
            'tagihan_wapu_ppn': '368517287.50',
        })
        self.assert_decimal(state['totals']['quantity'], '487.79')
        self.assert_decimal(state['totals']['sisa_quantity'], '0')
        self.assertTrue(all(row['values']['sisa_quantity'] == '' for row in state['rows']))

    def test_totals_round_after_summing_unrounded_calculations(self):
        state = self.save_ok([invoice_row(harga_jual='0.06') for _ in range(3)])
        self.assert_decimal(state['rows'][0]['computed']['dpp'], '0.06')
        self.assert_decimal(state['rows'][0]['computed']['ppn'], '0.01')
        self.assert_decimal(state['totals']['dpp'], '0.17')
        self.assert_decimal(state['totals']['ppn'], '0.02')

    def test_exact_half_cent_rounding_for_recurring_division_and_totals(self):
        state = self.save_ok([invoice_row(harga_jual='0.5')])
        self.assert_decimal(state['rows'][0]['computed']['ppn'], '0.06')
        state = self.save_ok([invoice_row(harga_jual='3')])
        self.assert_decimal(state['rows'][0]['computed']['tagihan_wapu'], '2.71')
        self.assert_decimal(state['rows'][0]['computed']['tagihan_wapu_ppn'], '3.04')
        state = self.save_ok([invoice_row(harga_jual='1') for _ in range(3)])
        self.assert_decimal(state['totals']['tagihan_wapu'], '2.71')

    def test_snapshot_edit_delete_and_restart_preserve_row_ids(self):
        initial = self.state()
        saved = self.save_ok([invoice_row(), invoice_row(invoice='SECOND')])
        self.assertEqual(saved['revision'], initial['revision'] + 1)
        first, second = saved['rows']
        first['values']['harga_jual'] = '1200000'
        edited = self.save_ok([first, second])
        self.assertEqual([row['id'] for row in edited['rows']], [first['id'], second['id']])
        self.assert_decimal(edited['rows'][0]['computed']['ppn'], '132000')
        remaining = self.save_ok([edited['rows'][1]])
        self.assertEqual([row['id'] for row in remaining['rows']], [second['id']])
        restarted = create_app(self.config).test_client()
        self.assertEqual(self.state(restarted), remaining)
        self.assertEqual(self.save_ok([])['rows'], [])

    def test_stale_snapshot_does_not_overwrite_a_newer_save(self):
        state = self.save_ok([invoice_row()])
        stale_revision = state['revision']
        state['rows'][0]['values']['invoice'] = 'UPDATED'
        current = self.save_ok(state['rows'])
        response = self.save([], revision=stale_revision)
        self.assertEqual(response.status_code, 409)
        self.assertEqual(self.state(), current)

    def test_invalid_snapshots_never_save_partial_rows(self):
        original = self.save_ok([invoice_row()])
        bad_rows = [
            [invoice_row(invoice='VALID'), invoice_row(harga_jual='-1')],
            [invoice_row(quantity='NaN')],
            [invoice_row(harga_per_ton='Infinity')],
            [invoice_row(harga_jual='1000000000000001')],
            [invoice_row(quantity='0.1234567')],
            [invoice_row() for _ in range(501)],
            {'rows': []},
        ]
        for rows in bad_rows:
            with self.subTest(example=str(rows)[:100]):
                self.assertEqual(self.save(rows).status_code, 400)
                self.assertEqual(self.state(), original)
        duplicate = [original['rows'][0], original['rows'][0]]
        self.assertEqual(self.save(duplicate).status_code, 400)
        self.assertEqual(self.state(), original)

    def test_blank_new_rows_are_not_persisted_and_other_modules_stay_empty(self):
        self.assertEqual(self.save_ok([{'id': None, 'values': {}}])['rows'], [])
        self.save_ok([invoice_row()])
        with closing(sqlite3.connect(self.config['DATABASE'])) as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM invoice_rows').fetchone()[0], 1)
            self.assertEqual(db.execute('SELECT COUNT(*) FROM transactions').fetchone()[0], 0)
            self.assertEqual(db.execute('SELECT COUNT(*) FROM data_items').fetchone()[0], 0)

    def test_excel_export_import_roundtrip_appends_and_preserves_codes(self):
        original = self.save_ok([
            invoice_row(), invoice_row(invoice='SECOND', quantity='2.5', harga_per_ton='120000'),
        ])
        response = self.client.get('/invoices/download.xlsx')
        self.assertEqual(response.status_code, 200)
        workbook = load_workbook(io.BytesIO(response.data))
        sheet = workbook.active
        self.assertEqual(sheet.max_column, 21)
        self.assertEqual(sheet['E2'].value, original['rows'][0]['values']['nomor_surat_npo'])
        self.assertEqual(sheet['J2'].value, '04002600275162045')
        self.assertEqual(sheet['J2'].data_type, 's')
        workbook.close()
        imported = self.import_file(io.BytesIO(response.data))
        self.assertEqual(imported.status_code, 200, imported.get_data(as_text=True))
        rows = self.state()['rows']
        self.assertEqual(len(rows), 4)
        for before, after in zip(original['rows'], rows[2:]):
            for field, value in before['values'].items():
                if field == 'harga_jual' and before['values']['harga_per_ton']:
                    continue  # Excel carries the effective sale when unit price supplies it.
                self.assertEqual(value, after['values'][field])
            self.assertEqual(before['computed'], after['computed'])

    def test_excel_template_accepts_manual_entries_and_ignores_computed_cells(self):
        workbook = self.workbook()
        sheet = workbook.active
        self.assertEqual(sheet.max_column, 21)
        sheet.append([1, '', '', '', '000123', '0030520', '12 Jul 26', 'MANUAL', 'SPB-1',
                      '04002600275162045', 'Jul 26', 485.29, 14.71, 363967500,
                      1, 1, 1, 1, 1, 1, None])
        response = self.import_file(self.workbook_bytes(workbook))
        self.assertEqual(response.status_code, 200, response.get_data(as_text=True))
        row = self.state()['rows'][0]
        self.assertEqual(row['values']['nomor_surat_npo'], '000123')
        self.assertEqual(row['values']['soldto'], '0030520')
        self.assert_decimal(row['computed']['dpp'], '333636875')

    def test_excel_invalid_file_and_stale_import_preserve_existing_data(self):
        original = self.save_ok([invoice_row()])
        workbook = self.workbook()
        sheet = workbook.active
        sheet.append([1, '', '', '', 'VALID', '', '', '', '', '', '', 1, 0, 100])
        sheet.append([2, '', '', '', 'INVALID', '', '', '', '', '', '', -1, 0, 100])
        bad = self.import_file(self.workbook_bytes(workbook))
        self.assertEqual(bad.status_code, 400)
        self.assertEqual(self.state(), original)
        bad = self.import_file(io.BytesIO(b'not an Excel file'))
        self.assertEqual(bad.status_code, 400)
        self.assertEqual(self.state(), original)
        exported = self.client.get('/invoices/download.xlsx').data
        stale_revision = original['revision']
        current = self.save_ok(original['rows'])
        stale = self.import_file(io.BytesIO(exported), revision=stale_revision)
        self.assertEqual(stale.status_code, 409)
        self.assertEqual(self.state(), current)

    def test_csrf_and_login_protect_all_invoice_actions(self):
        original = self.save_ok([invoice_row()])
        for csrf in ('', 'invalid'):
            self.assertEqual(self.save([], csrf=csrf).status_code, 400)
            result = self.import_file(io.BytesIO(b'not needed'), csrf=csrf)
            self.assertEqual(result.status_code, 400)
        self.assertEqual(self.state(), original)
        anonymous = create_app({**self.config, 'AUTH_REQUIRED': True}).test_client()
        anonymous.get('/login')
        with anonymous.session_transaction() as session:
            csrf = session['csrf']
        requests = (
            ('get', '/?page=input_data_tagihan', None),
            ('get', '/invoices/data', None),
            ('get', '/invoices/download.xlsx', None),
            ('get', '/invoices/template.xlsx', None),
            ('post', '/invoices/save', {'csrf': csrf, 'revision': 0, 'rows': '[]'}),
            ('post', '/invoices/import', {'csrf': csrf}),
        )
        for method, path, data in requests:
            with self.subTest(method=method, path=path):
                response = getattr(anonymous, method)(path, data=data)
                self.assertEqual(response.status_code, 303)
                self.assertTrue(response.headers['Location'].endswith('/login'))
        self.assertEqual(self.state(), original)


if __name__ == '__main__':
    unittest.main()
