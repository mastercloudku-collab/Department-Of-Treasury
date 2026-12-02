"""Invoice allocations against PO volume, using isolated SQLite databases."""
import copy
import io
import json
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

from openpyxl import load_workbook

from app import create_app


PO_NUMBER = 'KU.08.02/WB-4B.0745/2025'
OTHER_PO = 'KU.08.02/WB-4B.0834/2025'


def po_row(number=PO_NUMBER, volume='1000'):
    return {'id': None, 'values': {
        'soldto': '30350', 'tanggal_input_jaminan': '2026-05-10',
        'tanggal_spb_po': '2026-05-10', 'nomor_spb_po': number,
        'jenis_material': 'SEMEN CURAH', 'spesifikasi': 'TYPE 1',
        'volume_po': volume, 'harga_satuan': '750000',
    }}


def invoice_row(quantity='70', number=PO_NUMBER, **overrides):
    values = {
        'nomor_surat_npo': 'NPO-1', 'soldto': '30350',
        'tpp_fp': '10 Mei 26', 'invoice': 'INV-1', 'spb': number,
        'faktur_pajak': '04002600275162045', 'bulan_release': 'Mei 26',
        'quantity': quantity, 'sisa_quantity': '123456',
        'harga_jual': '52500000', 'harga_per_ton': '',
    }
    values.update(overrides)
    return {'id': None, 'values': values}


def number_key(value):
    return ''.join(value.split()).casefold()


class POBalanceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.config = {
            'TESTING': True, 'SECRET_KEY': 'po-balance-test-secret',
            'AUTH_REQUIRED': False,
            'DATABASE': str(Path(self.temp.name) / 'balances.sqlite3'),
        }
        self.app = create_app(self.config)
        self.client = self.app.test_client()
        self.client.get('/')
        with self.client.session_transaction() as session:
            self.csrf = session['csrf']

    def tearDown(self):
        self.temp.cleanup()

    def state(self, module='invoices', client=None):
        response = (client or self.client).get(f'/{module}/data')
        self.assertEqual(response.status_code, 200, response.get_data(as_text=True))
        return response.json

    def save(self, module, rows, **overrides):
        own = self.state(module)
        other = 'po-direct-selling' if module == 'invoices' else 'invoices'
        data = {
            'csrf': self.csrf, 'revision': own['revision'],
            'rows': json.dumps(rows),
            'po_revision' if module == 'invoices' else 'invoice_revision':
                self.state(other)['revision'],
        }
        data.update(overrides)
        return self.client.post(f'/{module}/save', data=data)

    def save_ok(self, module, rows, **overrides):
        response = self.save(module, rows, **overrides)
        self.assertEqual(response.status_code, 200, response.get_data(as_text=True))
        return self.state(module)

    def po(self, rows=None):
        return self.save_ok('po-direct-selling', [po_row()] if rows is None else rows)

    def invoices(self, rows):
        return self.save_ok('invoices', rows)

    def assert_decimal(self, value, expected):
        self.assertEqual(Decimal(str(value)), Decimal(str(expected)))

    def assert_balance(self, volume='1000', used='70', remaining='930', number=PO_NUMBER):
        invoices = self.state()
        purchase_orders = self.state('po-direct-selling')
        for state in (invoices, purchase_orders):
            balances = [balance for balance in state['po_balances']
                        if number_key(balance['number']) == number_key(number)]
            self.assertEqual(len(balances), 1, state['po_balances'])
            balance = balances[0]
            self.assert_decimal(balance['volume_po'], volume)
            self.assert_decimal(balance['quantity_terpakai'], used)
            self.assert_decimal(balance['sisa_po'], remaining)
        for row in invoices['rows']:
            if number_key(row['values']['spb']) == number_key(number):
                self.assertEqual(row['po_status'], 'matched')
                self.assert_decimal(row['values']['sisa_quantity'], remaining)
        for row in purchase_orders['rows']:
            if number_key(row['values']['nomor_spb_po']) == number_key(number):
                self.assert_decimal(row['computed']['quantity_terpakai'], used)
                self.assert_decimal(row['computed']['sisa_po'], remaining)

    def workbook(self, path):
        response = self.client.get(path)
        self.assertEqual(response.status_code, 200)
        return load_workbook(io.BytesIO(response.data))

    def import_book(self, module, workbook, **overrides):
        output = io.BytesIO()
        workbook.save(output)
        workbook.close()
        output.seek(0)
        other = 'po-direct-selling' if module == 'invoices' else 'invoices'
        data = {
            'csrf': self.csrf, 'revision': self.state(module)['revision'],
            'po_revision' if module == 'invoices' else 'invoice_revision':
                self.state(other)['revision'],
            'excel_file': (output, 'balances.xlsx'),
        }
        data.update(overrides)
        return self.client.post(f'/{module}/import', data=data)

    def test_save_edit_delete_and_restart_recalculate_from_original_po(self):
        self.po()
        saved = self.invoices([invoice_row()])
        self.assert_balance()
        saved = self.invoices([saved['rows'][0], invoice_row('30', invoice='INV-2')])
        self.assert_balance(used='100', remaining='900')
        saved['rows'][0]['values']['quantity'] = '50'
        saved = self.invoices(saved['rows'])
        self.assert_balance(used='80', remaining='920')
        self.invoices([saved['rows'][0]])
        self.assert_balance(used='50', remaining='950')
        self.assert_decimal(self.state('po-direct-selling')['rows'][0]['values']['volume_po'], '1000')
        restarted = create_app(self.config).test_client()
        self.assertEqual(self.state(client=restarted), self.state())
        self.assertEqual(self.state('po-direct-selling', restarted), self.state('po-direct-selling'))
        self.invoices([])
        self.assert_balance(used='0', remaining='1000')

    def test_changing_invoice_po_restores_previous_and_reduces_new_po(self):
        self.po([po_row(), po_row(OTHER_PO, '500')])
        saved = self.invoices([invoice_row(), invoice_row('20', OTHER_PO)])
        saved['rows'][0]['values']['spb'] = OTHER_PO
        self.invoices(saved['rows'])
        self.assert_balance(used='0', remaining='1000')
        self.assert_balance(volume='500', used='90', remaining='410', number=OTHER_PO)

    def test_balances_ignore_case_and_whitespace_but_preserve_punctuation(self):
        self.po()
        self.invoices([
            invoice_row('70', ' ku.08.02 / wb-4b.0745 /2025 '),
            invoice_row('9000', 'KU.08.02/WB4B.0745/2025', invoice='UNMATCHED'),
        ])
        self.assert_balance()
        unmatched = self.state()['rows'][1]
        self.assertEqual(unmatched['po_status'], 'unmatched')
        self.assertEqual(unmatched['values']['sisa_quantity'], '')

    def test_duplicate_po_and_invoice_rows_count_unique_remaining_once(self):
        self.po([po_row(volume='600'), po_row(' ku.08.02 /wb-4b.0745/2025 ', '400'),
                 po_row(OTHER_PO, '500')])
        invoices = self.invoices([invoice_row('70'), invoice_row('30', invoice='INV-2')])
        self.assert_balance(used='100', remaining='900')
        self.assert_decimal(invoices['totals']['sisa_quantity'], '900')
        po = self.state('po-direct-selling')
        self.assert_decimal(po['totals']['quantity_terpakai'], '100')
        self.assert_decimal(po['totals']['sisa_po'], '1400')

    def test_fractional_quantities_use_exact_decimal_balances(self):
        self.po([po_row(volume='0.3')])
        saved = self.invoices([invoice_row('0.1'), invoice_row('0.2', invoice='INV-2')])
        self.assert_balance(volume='0.3', used='0.3', remaining='0')
        self.assert_decimal(saved['totals']['sisa_quantity'], '0')

    def test_remaining_is_derived_and_cannot_be_forged_by_save(self):
        self.po()
        saved = self.invoices([invoice_row(sisa_quantity='999999999')])
        self.assert_decimal(saved['rows'][0]['values']['sisa_quantity'], '930')
        self.assert_decimal(saved['totals']['sisa_quantity'], '930')
        self.assert_balance()

    def test_unmatched_and_missing_po_remain_editable_without_fake_balances(self):
        saved = self.invoices([invoice_row(number='OLD-PO'), invoice_row('10', '', invoice='NO-PO')])
        self.assertEqual([row['po_status'] for row in saved['rows']], ['unmatched', 'missing'])
        self.assertEqual([row['values']['sisa_quantity'] for row in saved['rows']], ['', ''])
        self.assert_decimal(saved['totals']['sisa_quantity'], '0')
        self.assertEqual(saved['po_balances'], [])
        self.po([po_row('OLD-PO', '100')])
        self.assert_balance(volume='100', used='70', remaining='30', number='OLD-PO')

    def test_overdraw_invoice_save_is_atomic_and_keeps_both_revisions(self):
        self.po()
        saved = self.invoices([invoice_row()])
        before_po = self.state('po-direct-selling')
        response = self.save('invoices', [saved['rows'][0], invoice_row('931', invoice='TOO-MUCH')])
        self.assertEqual(response.status_code, 400, response.get_data(as_text=True))
        self.assertEqual(self.state(), saved)
        self.assertEqual(self.state('po-direct-selling'), before_po)
        self.assert_balance()

    def test_po_cannot_reduce_below_used_or_remove_or_rename_used_group(self):
        saved_po = self.po()
        self.invoices([invoice_row()])
        before_invoice = self.state()
        before_po = self.state('po-direct-selling')
        lower = copy.deepcopy(saved_po['rows'])
        lower[0]['values']['volume_po'] = '69'
        renamed = copy.deepcopy(saved_po['rows'])
        renamed[0]['values']['nomor_spb_po'] = OTHER_PO
        for rows in (lower, renamed, []):
            with self.subTest(rows=rows):
                response = self.save('po-direct-selling', rows)
                self.assertEqual(response.status_code, 400, response.get_data(as_text=True))
                self.assertEqual(self.state('po-direct-selling'), before_po)
                self.assertEqual(self.state(), before_invoice)
        equal = copy.deepcopy(saved_po['rows'])
        equal[0]['values']['volume_po'] = '70'
        self.po(equal)
        self.assert_balance(volume='70', used='70', remaining='0')

    def test_duplicate_po_can_be_consolidated_without_changing_usage(self):
        self.po([po_row(volume='600'), po_row(volume='400')])
        self.invoices([invoice_row('700')])
        rows = self.state('po-direct-selling')['rows']
        rows[0]['values']['volume_po'] = '1000'
        self.po([rows[0]])
        self.assert_balance(used='700', remaining='300')

    def test_cross_revision_tokens_reject_stale_save_without_lost_updates(self):
        self.po()
        invoice_snapshot = self.state()
        po_snapshot = self.state('po-direct-selling')
        po_snapshot['rows'][0]['values']['volume_po'] = '1200'
        self.po(po_snapshot['rows'])
        response = self.save('invoices', [invoice_row()], po_revision=invoice_snapshot['po_revision'])
        self.assertEqual(response.status_code, 409, response.get_data(as_text=True))
        self.assertEqual(self.state()['rows'], [])
        fresh_po = self.state('po-direct-selling')
        self.invoices([invoice_row()])
        response = self.save('po-direct-selling', fresh_po['rows'],
                             invoice_revision=fresh_po['invoice_revision'])
        self.assertEqual(response.status_code, 409, response.get_data(as_text=True))
        self.assert_balance(volume='1200', used='70', remaining='1130')

    def test_excel_remaining_and_po_exports_match_live_balances(self):
        self.po()
        self.invoices([invoice_row(), invoice_row('30', invoice='INV-2')])
        invoices = self.workbook('/invoices/download.xlsx')
        self.assert_decimal(invoices.active['M2'].value, '900')
        self.assert_decimal(invoices.active['M3'].value, '900')
        self.assert_decimal(invoices.active['M4'].value, '900')
        invoices.close()
        po = self.workbook('/po-direct-selling/download.xlsx')
        self.assertEqual(po.active.max_column, 15)
        self.assert_decimal(po.active['H2'].value, '1000')
        self.assert_decimal(po.active['N2'].value, '100')
        self.assert_decimal(po.active['O2'].value, '900')
        po.close()

    def test_excel_import_ignores_stale_manual_remaining_and_updates_usage(self):
        self.po()
        workbook = self.workbook('/invoices/template.xlsx')
        workbook.active.append([1, '', '', '', 'NPO-1', '30350', '10 Mei 26', 'INV-1', PO_NUMBER,
                                '04002600275162045', 'Mei 26', 70, 999999, 52500000])
        result = self.import_book('invoices', workbook)
        self.assertEqual(result.status_code, 200, result.get_data(as_text=True))
        self.assert_balance()
        workbook = self.workbook('/invoices/template.xlsx')
        workbook.active.append([2, '', '', '', 'NPO-2', '30350', '', 'INV-2', PO_NUMBER, '', '', 931, 0, 1])
        original = self.state()
        result = self.import_book('invoices', workbook)
        self.assertEqual(result.status_code, 400, result.get_data(as_text=True))
        self.assertEqual(self.state(), original)

    def test_old_13_column_po_import_and_15_column_derived_values_are_supported(self):
        workbook = self.workbook('/po-direct-selling/template.xlsx')
        workbook.active.delete_cols(14, 2)
        workbook.active.append([1, '30350', '2026-05-10', '2026-05-10', PO_NUMBER,
                                'SEMEN CURAH', 'TYPE 1', 1000, 750000, 1, 1, 1, 1])
        result = self.import_book('po-direct-selling', workbook)
        self.assertEqual(result.status_code, 200, result.get_data(as_text=True))
        self.invoices([invoice_row()])
        self.assert_balance()
        workbook = self.workbook('/po-direct-selling/template.xlsx')
        workbook.active.append([2, '30350', '', '', OTHER_PO, '', '', 500, 750000,
                                1, 1, 1, 1, 999999, -999999])
        result = self.import_book('po-direct-selling', workbook)
        self.assertEqual(result.status_code, 200, result.get_data(as_text=True))
        self.assert_balance()
        self.assert_balance(volume='500', used='0', remaining='500', number=OTHER_PO)

    def test_cross_revision_tokens_reject_stale_excel_imports(self):
        self.po()
        initial_invoice = self.state()
        initial_po = self.state('po-direct-selling')
        self.po(initial_po['rows'])
        invoice_book = self.workbook('/invoices/template.xlsx')
        invoice_book.active.append([1, '', '', '', 'INV-1', PO_NUMBER, '', '', 70, 0, 1])
        result = self.import_book('invoices', invoice_book, po_revision=initial_invoice['po_revision'])
        self.assertEqual(result.status_code, 409, result.get_data(as_text=True))
        self.invoices([invoice_row()])
        po_book = self.workbook('/po-direct-selling/template.xlsx')
        po_book.active.append([1, '', '', '', OTHER_PO, '', '', 500, 1])
        result = self.import_book('po-direct-selling', po_book,
                                  invoice_revision=initial_po['invoice_revision'])
        self.assertEqual(result.status_code, 409, result.get_data(as_text=True))
        self.assertEqual(len(self.state('po-direct-selling')['rows']), 1)
        self.assert_balance()

    def test_csrf_and_authentication_protect_allocation_updates(self):
        self.po()
        self.invoices([invoice_row()])
        before_invoice = self.state()
        before_po = self.state('po-direct-selling')
        for module in ('invoices', 'po-direct-selling'):
            result = self.save(module, [], csrf='invalid')
            self.assertEqual(result.status_code, 400)
        self.assertEqual(self.state(), before_invoice)
        self.assertEqual(self.state('po-direct-selling'), before_po)
        anonymous = create_app({**self.config, 'AUTH_REQUIRED': True}).test_client()
        anonymous.get('/login')
        with anonymous.session_transaction() as session:
            csrf = session['csrf']
        for module in ('invoices', 'po-direct-selling'):
            self.assertEqual(anonymous.get(f'/{module}/data').status_code, 303)
            self.assertEqual(anonymous.get(f'/{module}/download.xlsx').status_code, 303)
            self.assertEqual(anonymous.post(f'/{module}/save', data={
                'csrf': csrf, 'revision': 0, 'rows': '[]',
            }).status_code, 303)
        self.assert_balance()


if __name__ == '__main__':
    unittest.main()
