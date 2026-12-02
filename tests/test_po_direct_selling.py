"""Direct Selling PO calculations, atomic storage and Excel interchange.

All cases write to isolated temporary SQLite databases.
"""
import io
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

from openpyxl import load_workbook

from app import create_app


def po_row(**overrides):
    values = {
        'soldto': '30350',
        'tanggal_input_jaminan': '2026-05-10',
        'tanggal_spb_po': '2026-05-10',
        'nomor_spb_po': 'KU.08.02/WB-4B.0745/2025',
        'jenis_material': 'SEMEN CURAH',
        'spesifikasi': 'TYPE 1',
        'volume_po': '500',
        'harga_satuan': '1235000',
    }
    values.update(overrides)
    return {'id': None, 'values': values}


class PODirectSellingTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.config = {
            'TESTING': True, 'SECRET_KEY': 'po-test-secret',
            'AUTH_REQUIRED': False,
            'DATABASE': str(Path(self.temp.name) / 'po.sqlite3'),
        }
        self.app = create_app(self.config)
        self.client = self.app.test_client()
        self.client.get('/')
        with self.client.session_transaction() as session:
            self.csrf = session['csrf']

    def tearDown(self):
        self.temp.cleanup()

    def state(self, client=None):
        response = (client or self.client).get('/po-direct-selling/data')
        self.assertEqual(response.status_code, 200, response.get_data(as_text=True))
        return response.json

    def save(self, rows, revision=None, csrf=None):
        return self.client.post('/po-direct-selling/save', data={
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

    def assert_money(self, actual, expected):
        for field, amount in expected.items():
            with self.subTest(field=field):
                self.assert_decimal(actual[field], amount)

    def workbook(self, path='/po-direct-selling/template.xlsx'):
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

    def import_file(self, file, revision=None, filename='po.xlsx', csrf=None):
        return self.client.post('/po-direct-selling/import', data={
            'csrf': self.csrf if csrf is None else csrf,
            'revision': self.state()['revision'] if revision is None else revision,
            'excel_file': (file, filename),
        })

    def test_navigation_and_empty_sheet(self):
        response = self.client.get('/?page=po_direct_selling')
        self.assertEqual(response.status_code, 200)
        html = response.get_data(as_text=True)
        self.assertIn('PO Direct Selling', html)
        self.assertIn('Monitoring', html)
        for identifier in ('po-sheet', 'po-body', 'po-add-row', 'po-save',
                           'po-status', 'po-total', 'po-import-file', 'po-download'):
            self.assertIn(f'id="{identifier}"', html)
        self.assertEqual(self.state()['rows'], [])

    def test_screenshot_rows_and_totals_match_exactly(self):
        state = self.save_ok([
            po_row(),
            po_row(nomor_spb_po='KU.08.02/WB-4B.0834/2025',
                   volume_po='1000', harga_satuan='750000'),
            po_row(nomor_spb_po='KU.08.02/WB-4B.0874/2025',
                   volume_po='860', harga_satuan='750000'),
        ])
        expected_rows = (
            {'harga_jual': '617500000', 'dpp': '566041666.67',
             'ppn': '67925000', 'nilai_total_spb': '685425000'},
            {'harga_jual': '750000000', 'dpp': '687500000',
             'ppn': '82500000', 'nilai_total_spb': '832500000'},
            {'harga_jual': '645000000', 'dpp': '591250000',
             'ppn': '70950000', 'nilai_total_spb': '715950000'},
        )
        for row, expected in zip(state['rows'], expected_rows):
            self.assert_money(row['computed'], expected)
        self.assert_money(state['totals'], {
            'volume_po': '2360', 'harga_satuan': '2735000',
            'harga_jual': '2012500000', 'dpp': '1844791666.67',
            'ppn': '221375000', 'nilai_total_spb': '2233875000',
        })

    def test_fractional_volume_half_cent_and_aggregate_rounding(self):
        state = self.save_ok([po_row(volume_po='0.000001', harga_satuan='500000')])
        self.assert_money(state['rows'][0]['computed'], {
            'harga_jual': '0.50', 'dpp': '0.46',
            'ppn': '0.06', 'nilai_total_spb': '0.56',
        })
        state = self.save_ok([po_row(volume_po='1', harga_satuan='0.06') for _ in range(3)])
        self.assert_money(state['rows'][0]['computed'], {'dpp': '0.06', 'ppn': '0.01'})
        self.assert_money(state['totals'], {
            'harga_jual': '0.18', 'dpp': '0.17',
            'ppn': '0.02', 'nilai_total_spb': '0.20',
        })

    def test_snapshot_edit_delete_and_restart_preserve_row_ids(self):
        initial = self.state()
        saved = self.save_ok([po_row(), po_row(nomor_spb_po='SECOND')])
        self.assertEqual(saved['revision'], initial['revision'] + 1)
        first, second = saved['rows']
        first['values']['volume_po'] = '2.5'
        first['values']['harga_satuan'] = '120000'
        edited = self.save_ok([first, second])
        self.assertEqual([row['id'] for row in edited['rows']], [first['id'], second['id']])
        self.assert_money(edited['rows'][0]['computed'], {
            'harga_jual': '300000', 'dpp': '275000',
            'ppn': '33000', 'nilai_total_spb': '333000',
        })
        remaining = self.save_ok([edited['rows'][1]])
        self.assertEqual([row['id'] for row in remaining['rows']], [second['id']])
        restarted = create_app(self.config).test_client()
        self.assertEqual(self.state(restarted), remaining)
        self.assertEqual(self.save_ok([])['rows'], [])

    def test_stale_snapshot_cannot_overwrite_newer_rows(self):
        saved = self.save_ok([po_row()])
        stale_revision = saved['revision']
        saved['rows'][0]['values']['nomor_spb_po'] = 'EDITED'
        current = self.save_ok(saved['rows'])
        response = self.save([], revision=stale_revision)
        self.assertEqual(response.status_code, 409)
        self.assertEqual(self.state(), current)

    def test_invalid_snapshot_is_atomic(self):
        original = self.save_ok([po_row()])
        bad_snapshots = (
            [po_row(nomor_spb_po='VALID'), po_row(volume_po='-1')],
            [po_row(volume_po='NaN')], [po_row(harga_satuan='Infinity')],
            [po_row(harga_satuan='-1')], [po_row(volume_po='0.1234567')],
            [po_row(tanggal_spb_po='2026-02-30')],
            [po_row(tanggal_input_jaminan='not a date')],
            [po_row() for _ in range(501)], {'rows': []},
            [original['rows'][0], original['rows'][0]],
        )
        for rows in bad_snapshots:
            with self.subTest(example=str(rows)[:100]):
                self.assertEqual(self.save(rows).status_code, 400)
                self.assertEqual(self.state(), original)

    def test_blank_rows_and_isolation_from_existing_modules(self):
        self.assertEqual(self.save_ok([{'id': None, 'values': {}}])['rows'], [])
        self.save_ok([po_row()])
        with closing(sqlite3.connect(self.config['DATABASE'])) as db:
            for table in ('invoice_rows', 'data_items', 'transactions'):
                with self.subTest(table=table):
                    self.assertEqual(db.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0], 0)

    def test_excel_export_import_roundtrip_appends_and_preserves_codes_and_dates(self):
        original = self.save_ok([
            po_row(soldto='0030350', nomor_spb_po='0000745'),
            po_row(nomor_spb_po='SECOND', volume_po='2.5', harga_satuan='120000'),
        ])
        response = self.client.get('/po-direct-selling/download.xlsx')
        self.assertEqual(response.status_code, 200)
        workbook = load_workbook(io.BytesIO(response.data))
        sheet = workbook.active
        self.assertEqual(sheet.max_column, 15)
        self.assertEqual(sheet['B2'].value, '0030350')
        self.assertEqual(sheet['B2'].data_type, 's')
        self.assertEqual(sheet['E2'].value, '0000745')
        self.assertEqual(sheet['E2'].data_type, 's')
        exported_date = sheet['C2'].value
        self.assertEqual(exported_date.isoformat()[:10] if isinstance(exported_date, (date, datetime))
                         else str(exported_date), '2026-05-10')
        workbook.close()
        imported = self.import_file(io.BytesIO(response.data))
        self.assertEqual(imported.status_code, 200, imported.get_data(as_text=True))
        rows = self.state()['rows']
        self.assertEqual(len(rows), 4)
        for before, after in zip(original['rows'], rows[2:]):
            self.assertEqual(before['values'], after['values'])
            for field in ('harga_jual', 'dpp', 'ppn', 'nilai_total_spb'):
                self.assertEqual(before['computed'][field], after['computed'][field])
            self.assert_decimal(after['computed']['quantity_terpakai'], '0')
            self.assert_decimal(after['computed']['sisa_po'],
                                Decimal(before['values']['volume_po']) * 2)

    def test_excel_template_accepts_real_dates_and_indonesian_dates(self):
        workbook = self.workbook()
        sheet = workbook.active
        self.assertEqual(sheet.max_column, 15)
        sheet.append([1, '0030350', datetime(2026, 5, 10), '10 Mei 2026',
                      '0000745', 'SEMEN CURAH', 'TYPE 1', 500, 1235000,
                      1, 1, 1, 1])
        response = self.import_file(self.workbook_bytes(workbook))
        self.assertEqual(response.status_code, 200, response.get_data(as_text=True))
        row = self.state()['rows'][0]
        self.assertEqual(row['values']['soldto'], '0030350')
        self.assertEqual(row['values']['nomor_spb_po'], '0000745')
        self.assertEqual(row['values']['tanggal_input_jaminan'], '2026-05-10')
        self.assertEqual(row['values']['tanggal_spb_po'], '2026-05-10')
        self.assert_money(row['computed'], {
            'harga_jual': '617500000', 'dpp': '566041666.67',
            'ppn': '67925000', 'nilai_total_spb': '685425000',
        })

    def test_invalid_excel_and_stale_import_preserve_existing_data(self):
        original = self.save_ok([po_row()])
        workbook = self.workbook()
        sheet = workbook.active
        sheet.append([1, '30350', '2026-05-10', '2026-05-10', 'VALID', '', '', 1, 100])
        sheet.append([2, '30350', '2026-05-10', '2026-05-10', 'INVALID', '', '', -1, 100])
        result = self.import_file(self.workbook_bytes(workbook))
        self.assertEqual(result.status_code, 400)
        self.assertEqual(self.state(), original)
        result = self.import_file(io.BytesIO(b'not an Excel file'))
        self.assertEqual(result.status_code, 400)
        self.assertEqual(self.state(), original)
        exported = self.client.get('/po-direct-selling/download.xlsx').data
        current = self.save_ok(original['rows'])
        result = self.import_file(io.BytesIO(exported), revision=original['revision'])
        self.assertEqual(result.status_code, 409)
        self.assertEqual(self.state(), current)

    def test_csrf_and_login_protect_all_actions(self):
        original = self.save_ok([po_row()])
        for csrf in ('', 'invalid'):
            self.assertEqual(self.save([], csrf=csrf).status_code, 400)
            response = self.import_file(io.BytesIO(b'not needed'), csrf=csrf)
            self.assertEqual(response.status_code, 400)
        self.assertEqual(self.state(), original)
        anonymous = create_app({**self.config, 'AUTH_REQUIRED': True}).test_client()
        anonymous.get('/login')
        with anonymous.session_transaction() as session:
            csrf = session['csrf']
        requests = (
            ('get', '/?page=po_direct_selling', None),
            ('get', '/po-direct-selling/data', None),
            ('get', '/po-direct-selling/download.xlsx', None),
            ('get', '/po-direct-selling/template.xlsx', None),
            ('post', '/po-direct-selling/save', {'csrf': csrf, 'revision': 0, 'rows': '[]'}),
            ('post', '/po-direct-selling/import', {'csrf': csrf}),
        )
        for method, path, data in requests:
            with self.subTest(method=method, path=path):
                response = getattr(anonymous, method)(path, data=data)
                self.assertEqual(response.status_code, 303)
                self.assertTrue(response.headers['Location'].endswith('/login'))
        self.assertEqual(self.state(), original)


if __name__ == '__main__':
    unittest.main()
