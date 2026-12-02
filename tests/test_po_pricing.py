"""Invoice prices follow the matching Monitoring PO, with exact tax amounts.

Each case uses its own SQLite database and never changes production records.
"""
import copy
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


PO_NUMBER = 'KU.08.02/WB-4B.0745/2025'
OTHER_PO = 'KU.08.02/WB-4B.0834/2025'
MONEY_FIELDS = ('harga_jual', 'dpp', 'ppn', 'pph', 'nilai_piutang',
                'tagihan_wapu', 'tagihan_wapu_ppn')


def po_row(number=PO_NUMBER, volume='1000', price='750000'):
    return {'id': None, 'values': {
        'soldto': '30350', 'nomor_spb_po': number, 'volume_po': volume,
        'harga_satuan': price, 'jenis_material': 'SEMEN CURAH',
        'spesifikasi': 'TYPE 1', 'tanggal_input_jaminan': '2026-05-10',
        'tanggal_spb_po': '2026-05-10',
    }}


def invoice_row(quantity='70', number=PO_NUMBER, **overrides):
    values = {
        'nomor_surat_npo': 'NPO-0001', 'soldto': '30350', 'invoice': 'INV-0001',
        'spb': number, 'faktur_pajak': '04002600275162045',
        'tpp_fp': '10 Mei 26', 'bulan_release': 'Mei 26', 'quantity': quantity,
        'sisa_quantity': '', 'harga_jual': '', 'harga_per_ton': '',
    }
    values.update(overrides)
    return {'id': None, 'values': values}


class POPricingTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.config = {
            'DATABASE': str(Path(self.temporary.name) / 'po-pricing.sqlite3'),
            'SECRET_KEY': 'po-pricing-test', 'TESTING': True,
            'AUTH_REQUIRED': False,
        }
        self.app = create_app(self.config)
        self.client = self.app.test_client()
        self.client.get('/')
        with self.client.session_transaction() as session:
            self.csrf = session['csrf']

    def tearDown(self):
        self.temporary.cleanup()

    def state(self, module='invoices', client=None):
        response = (client or self.client).get(f'/{module}/data')
        self.assertEqual(response.status_code, 200, response.get_data(as_text=True))
        return response.json

    def save(self, module, rows, **overrides):
        other = 'po-direct-selling' if module == 'invoices' else 'invoices'
        data = {
            'csrf': self.csrf, 'revision': self.state(module)['revision'],
            'rows': json.dumps(rows),
            'po_revision' if module == 'invoices' else 'invoice_revision':
                self.state(other)['revision'],
        }
        data.update(overrides)
        return self.client.post(f'/{module}/save', data=data)

    def save_ok(self, module, rows, **overrides):
        response = self.save(module, rows, **overrides)
        self.assertEqual(response.status_code, 200, response.get_data(as_text=True))
        return response.json

    def po(self, rows=None):
        return self.save_ok('po-direct-selling', rows if rows is not None else [po_row()])

    def invoices(self, rows):
        return self.save_ok('invoices', rows)

    def assert_decimal(self, actual, expected):
        self.assertEqual(Decimal(str(actual)), Decimal(str(expected)))

    def assert_money(self, record, expected):
        for field, amount in zip(MONEY_FIELDS, expected):
            with self.subTest(field=field):
                self.assert_decimal(record[field], amount)

    def workbook(self, path):
        response = self.client.get(path)
        self.assertEqual(response.status_code, 200, response.data[:300])
        return load_workbook(io.BytesIO(response.data))

    def import_invoice(self, workbook, **overrides):
        payload = io.BytesIO()
        workbook.save(payload)
        workbook.close()
        payload.seek(0)
        data = {
            'csrf': self.csrf, 'revision': self.state()['revision'],
            'po_revision': self.state('po-direct-selling')['revision'],
            'excel_file': (payload, 'po-pricing.xlsx'),
        }
        data.update(overrides)
        return self.client.post('/invoices/import', data=data)

    def test_quantity_uses_source_unit_price_and_all_seven_exact_amounts(self):
        self.po()
        state = self.invoices([invoice_row()])
        row = state['rows'][0]
        self.assertEqual(row['po_status'], 'matched')
        self.assertEqual(row['pricing_status'], 'ready')
        self.assert_decimal(row['values']['harga_per_ton'], '750000')
        expected = ('52500000', '48125000', '5775000', '787500',
                    '58275000', '47337500', '57487500')
        self.assert_money(row['computed'], expected)
        self.assert_money(state['totals'], expected)
        self.assert_decimal(row['values']['sisa_quantity'], '930')
        balance = state['po_balances'][0]
        self.assertEqual(balance['pricing_status'], 'ready')
        self.assert_decimal(balance['harga_satuan'], '750000')
        # The invoice consumes 70 tons, rather than charging the whole 1,000-ton PO.
        self.assertNotEqual(row['computed']['harga_jual'],
                            self.state('po-direct-selling')['rows'][0]['computed']['harga_jual'])

    def test_edit_quantity_and_switch_po_reprice_without_manual_money(self):
        self.po([po_row(), po_row(OTHER_PO, price='800000')])
        state = self.invoices([invoice_row()])
        state['rows'][0]['values']['quantity'] = '30'
        state = self.invoices(state['rows'])
        self.assert_decimal(state['rows'][0]['computed']['harga_jual'], '22500000')
        state['rows'][0]['values'].update(quantity='70', spb=OTHER_PO)
        state = self.invoices(state['rows'])
        self.assert_decimal(state['rows'][0]['computed']['harga_jual'], '56000000')
        self.assert_decimal(state['rows'][0]['values']['harga_per_ton'], '800000')
        balances = {row['number']: row for row in state['po_balances']}
        self.assert_decimal(balances[PO_NUMBER]['quantity_terpakai'], '0')
        self.assert_decimal(balances[OTHER_PO]['quantity_terpakai'], '70')

    def test_save_ignores_forged_price_and_derived_fields_even_invalid_strings(self):
        self.po()
        forged = invoice_row(harga_jual='NOT A NUMBER', harga_per_ton='Infinity',
                             sisa_quantity='NaN', **{field: '-INVALID' for field in MONEY_FIELDS[1:]})
        forged['computed'] = {field: '9999999999999999' for field in MONEY_FIELDS}
        state = self.invoices([forged])
        self.assert_decimal(state['rows'][0]['computed']['harga_jual'], '52500000')
        self.assert_decimal(state['rows'][0]['computed']['dpp'], '48125000')
        self.assert_decimal(state['rows'][0]['values']['harga_per_ton'], '750000')
        self.assert_decimal(state['rows'][0]['values']['sisa_quantity'], '930')

    def test_excel_import_ignores_forged_pricing_and_uses_source(self):
        self.po()
        workbook = self.workbook('/invoices/template.xlsx')
        workbook.active.append([
            1, '', '', '', '', 'NPO-0001', '30350', '10 Mei 26', 'IMPORTED', PO_NUMBER,
            '04002600275162045', 'Mei 26', 70, 'BAD BALANCE',
            *(['INVALID MONEY'] * 8), 'INVALID UNIT PRICE',
        ])
        response = self.import_invoice(workbook)
        self.assertEqual(response.status_code, 200, response.get_data(as_text=True))
        state = self.state()
        self.assert_money(state['rows'][0]['computed'],
                          ('52500000', '48125000', '5775000', '787500',
                           '58275000', '47337500', '57487500'))
        self.assertEqual(state['rows'][0]['values']['invoice'], 'IMPORTED')

    def test_po_price_edit_reprices_get_restart_and_excel_without_invoice_save(self):
        purchase_orders = self.po()
        original = self.invoices([invoice_row()])
        original_invoice_id = original['rows'][0]['id']
        purchase_orders['rows'][0]['values']['harga_satuan'] = '800000'
        self.po(purchase_orders['rows'])
        state = self.state()
        self.assertEqual(state['revision'], original['revision'])
        self.assertEqual(state['rows'][0]['id'], original_invoice_id)
        self.assertNotEqual(state['po_revision'], original['po_revision'])
        self.assert_money(state['rows'][0]['computed'],
                          ('56000000', '51333333.33', '6160000', '840000',
                           '62160000', '50493333.33', '61320000'))
        self.assert_decimal(state['rows'][0]['values']['harga_per_ton'], '800000')
        self.assertEqual(self.state(client=create_app(self.config).test_client()), state)
        workbook = self.workbook('/invoices/download.xlsx')
        for column, field in enumerate((*MONEY_FIELDS[:5], 'tagihan_wapu_ppn', 'tagihan_wapu'), 15):
            self.assert_decimal(workbook.active.cell(2, column).value,
                                state['rows'][0]['computed'][field])
            self.assert_decimal(workbook.active.cell(3, column).value, state['totals'][field])
        self.assert_decimal(workbook.active['W2'].value, '800000')
        workbook.close()

    def test_po_matching_normalizes_case_and_spacing_with_same_price_duplicates(self):
        self.po([po_row(volume='600'),
                 po_row(' ku.08.02 / wb-4b.0745 / 2025 ', '400', '750000.000')])
        state = self.invoices([invoice_row(number=' KU.08.02 / WB-4B.0745 /2025 ')])
        self.assertEqual(len(state['po_balances']), 1)
        self.assertEqual(state['po_balances'][0]['pricing_status'], 'ready')
        self.assert_decimal(state['rows'][0]['computed']['harga_jual'], '52500000')
        self.assert_decimal(state['rows'][0]['values']['sisa_quantity'], '930')

    def test_conflicting_or_missing_source_price_rejects_positive_invoice_atomically(self):
        for rows, status in (([po_row(), po_row(price='800000')], 'conflict'),
                             ([po_row(price='')], 'missing'),
                             ([po_row(), po_row(price='')], 'missing')):
            with self.subTest(status=status, rows=rows):
                self.po(rows)
                before = self.state()
                before_po = self.state('po-direct-selling')
                self.assertEqual(before['po_balances'][0]['pricing_status'], status)
                response = self.save('invoices', [invoice_row()])
                self.assertEqual(response.status_code, 400, response.get_data(as_text=True))
                self.assertEqual(self.state(), before)
                self.assertEqual(self.state('po-direct-selling'), before_po)

    def test_used_po_cannot_lose_or_conflict_its_price_but_can_be_consolidated(self):
        purchase_orders = self.po([po_row(volume='600'), po_row(volume='400')])
        invoices = self.invoices([invoice_row()])
        purchase_orders = self.state('po-direct-selling')
        for new_price in ('', '800000'):
            changed = copy.deepcopy(purchase_orders['rows'])
            changed[1]['values']['harga_satuan'] = new_price
            response = self.save('po-direct-selling', changed)
            self.assertEqual(response.status_code, 400, response.get_data(as_text=True))
            self.assertEqual(self.state('po-direct-selling'), purchase_orders)
            self.assertEqual(self.state(), invoices)
        consolidated = copy.deepcopy(purchase_orders['rows'][:1])
        consolidated[0]['values']['volume_po'] = '1000'
        consolidated[0]['values']['harga_satuan'] = '800000'
        self.po(consolidated)
        self.assert_decimal(self.state()['rows'][0]['computed']['harga_jual'], '56000000')

    def test_legacy_ambiguous_used_po_can_be_saved_stably_then_repaired(self):
        self.po([po_row(volume='600'), po_row(volume='400')])
        self.invoices([invoice_row()])
        # Simulate an older database with conflicting duplicates, predating this guard.
        with closing(sqlite3.connect(self.config['DATABASE'])) as db, db:
            record = db.execute('SELECT id,values_json FROM po_ds_rows ORDER BY position LIMIT 1 OFFSET 1').fetchone()
            values = json.loads(record[1])
            values['harga_satuan'] = '800000'
            db.execute('UPDATE po_ds_rows SET values_json=? WHERE id=?',
                       (json.dumps(values), record[0]))
        state = self.state('po-direct-selling')
        self.assertEqual(state['po_balances'][0]['pricing_status'], 'conflict')
        invoice = self.state()['rows'][0]
        self.assertEqual(invoice['values']['harga_per_ton'], '')
        self.assertEqual(invoice['values']['harga_jual'], '')
        self.assert_money(invoice['computed'], ('0',) * 7)
        workbook = self.workbook('/invoices/download.xlsx')
        self.assertIsNone(workbook.active['W2'].value)
        workbook.close()
        self.po(state['rows'])
        repaired = self.state('po-direct-selling')['rows']
        for row in repaired:
            row['values']['harga_satuan'] = '900000'
        self.po(repaired)
        self.assertEqual(self.state()['rows'][0]['pricing_status'], 'ready')
        self.assert_decimal(self.state()['rows'][0]['computed']['harga_jual'], '63000000')

    def test_explicit_zero_is_valid_source_price_and_overrides_manual_amount(self):
        self.po([po_row(price='0')])
        state = self.invoices([invoice_row(harga_jual='999999', harga_per_ton='888888')])
        self.assertEqual(state['po_balances'][0]['pricing_status'], 'ready')
        self.assertEqual(state['rows'][0]['pricing_status'], 'ready')
        self.assert_decimal(state['rows'][0]['values']['harga_per_ton'], '0')
        self.assert_money(state['rows'][0]['computed'], ('0',) * 7)

    def test_decimal_unit_price_preserves_half_cent_rounding_and_exact_totals(self):
        self.po([po_row(price='0.1')])
        state = self.invoices([invoice_row('0.5')])
        self.assert_money(state['rows'][0]['computed'],
                          ('0.05', '0.05', '0.01', '0', '0.06', '0.05', '0.05'))
        state = self.invoices([invoice_row('0.6', invoice=f'FRACTION-{index}')
                               for index in range(3)])
        self.assert_decimal(state['rows'][0]['computed']['dpp'], '0.06')
        self.assert_decimal(state['totals']['harga_jual'], '0.18')
        self.assert_decimal(state['totals']['dpp'], '0.17')
        self.assert_decimal(state['totals']['tagihan_wapu'], '0.16')

    def test_source_price_revision_rejects_stale_invoice_save_and_import(self):
        purchase_orders = self.po()
        original = self.invoices([invoice_row()])
        purchase_orders['rows'][0]['values']['harga_satuan'] = '800000'
        self.po(purchase_orders['rows'])
        current = self.state()
        stale = self.save('invoices', original['rows'], po_revision=original['po_revision'])
        self.assertEqual(stale.status_code, 409, stale.get_data(as_text=True))
        workbook = self.workbook('/invoices/template.xlsx')
        workbook.active.append([1, '', '', '', '', 'STALE', PO_NUMBER, '', '', 1])
        stale = self.import_invoice(workbook, po_revision=original['po_revision'])
        self.assertEqual(stale.status_code, 409, stale.get_data(as_text=True))
        self.assertEqual(self.state(), current)

    def test_unmatched_legacy_manual_amounts_remain_until_matching_po_exists(self):
        saved = self.invoices([invoice_row(number='LEGACY-PO', harga_jual='123456')])
        self.assertEqual(saved['rows'][0]['po_status'], 'unmatched')
        self.assertEqual(saved['rows'][0]['values']['harga_jual'], '123456')
        self.assert_decimal(saved['rows'][0]['computed']['harga_jual'], '123456')
        self.po([po_row('LEGACY-PO', price='750000')])
        repriced = self.state()
        self.assertEqual(repriced['revision'], saved['revision'])
        self.assert_decimal(repriced['rows'][0]['computed']['harga_jual'], '52500000')


if __name__ == '__main__':
    unittest.main()
