"""Project mapping and Excel compatibility use isolated customer and PO data."""
import io
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from openpyxl import Workbook, load_workbook

from app import create_app
from po_direct_selling import HEADERS, import_rows


class POProjectTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.database = str(Path(self.temp.name) / 'projects.sqlite3')
        self.app = create_app({'TESTING': True, 'AUTH_REQUIRED': False,
                               'SECRET_KEY': 'project-test', 'DATABASE': self.database})
        self.client = self.app.test_client()
        self.client.get('/')
        with self.client.session_transaction() as session:
            self.csrf = session['csrf']
        with closing(sqlite3.connect(self.database)) as db, db:
            db.execute("UPDATE data_sets SET columns_json=? WHERE dataset='soldto_customer'",
                       (json.dumps(['Group', 'Name 2', 'Customer', 'Project']),))
            for values in [('G', 'Customer', '001', 'Project One'),
                           ('G', 'Customer', '002', 'Project Two'),
                           ('G', 'Customer', '002', 'Project Three')]:
                db.execute('INSERT INTO data_items(dataset,values_json) VALUES(?,?)',
                           ('soldto_customer', json.dumps(values)))

    def save(self, soldto, project='', wapu_status=''):
        state = self.client.get('/po-direct-selling/data').json
        response = self.client.post('/po-direct-selling/save', data={
            'csrf': self.csrf, 'revision': state['revision'],
            'rows': json.dumps([{'id': None, 'values': {
                'soldto': soldto, 'project': project, 'wapu_status': wapu_status, 'nomor_spb_po': 'PO-001',
                'volume_po': '100', 'harga_satuan': '1000', 'toleransi_qty': '5',
                'tanggal_input_jaminan': '2026-05-10', 'top': '60'}}])})
        self.assertEqual(response.status_code, 200, response.get_data(as_text=True))
        return response.json

    def test_unique_project_is_filled_and_persisted(self):
        state = self.save('001')
        self.assertEqual(state['rows'][0]['values']['project'], 'Project One')
        with closing(sqlite3.connect(self.database)) as db:
            saved = json.loads(db.execute('SELECT values_json FROM po_ds_rows').fetchone()[0])
        self.assertEqual(saved['project'], 'Project One')
        self.assertEqual(self.client.get('/po-direct-selling/data').json, state)

    def test_multiple_projects_require_matching_choice(self):
        self.assertEqual(self.save('002')['rows'][0]['values']['project'], '')
        self.assertEqual(self.save('002', 'Project Three')['rows'][0]['values']['project'], 'Project Three')
        self.assertEqual(self.save('002', 'Project One')['rows'][0]['values']['project'], '')

    def test_existing_rows_without_project_are_resolved(self):
        with closing(sqlite3.connect(self.database)) as db, db:
            db.execute('INSERT INTO po_ds_rows(position,values_json) VALUES(0,?)',
                       (json.dumps({'soldto': '001', 'volume_po': '100', 'harga_satuan': '1000'}),))
        self.assertEqual(self.client.get('/po-direct-selling/data').json['rows'][0]['values']['project'],
                         'Project One')

    def test_excel_round_trip_and_previous_layout(self):
        state = self.save('001', wapu_status='NON WAPU')
        payload = self.client.get('/po-direct-selling/download.xlsx').data
        book = load_workbook(io.BytesIO(payload))
        sheet = book.active
        self.assertEqual(sheet.max_column, 23)
        self.assertEqual([cell.value for cell in sheet[1]], list(HEADERS))
        self.assertEqual(sheet['D2'].value, '001')
        self.assertEqual(sheet['E2'].value, 'Project One')
        self.assertEqual(sheet['E2'].data_type, 's')
        self.assertEqual(sheet['F2'].value, 'NONWAPU - 0')
        self.assertEqual(sheet['G2'].value.isoformat()[:10], '2026-05-10')
        self.assertEqual(sheet['M2'].value, 100)
        self.assertEqual(sheet['N2'].value, 5)
        self.assertEqual(sheet['O2'].value, 5)
        self.assertEqual(sheet['Q2'].value, 100000)
        self.assertEqual(sheet['M3'].value, 100)
        self.assertEqual(sheet.freeze_panes, 'M2')
        self.assertEqual(sheet.auto_filter.ref, 'A1:W2')
        self.assertEqual(import_rows(payload, 'po.xlsx')[0], state['rows'][0]['values'])
        sheet.delete_cols(6)
        previous_payload = io.BytesIO()
        book.save(previous_payload)
        previous = import_rows(previous_payload.getvalue(), 'with-project.xlsx')[0]
        self.assertEqual(previous['wapu_status'], '')
        self.assertEqual(previous['project'], 'Project One')
        sheet.delete_cols(5)
        old_payload = io.BytesIO()
        book.save(old_payload)
        book.close()
        imported = import_rows(old_payload.getvalue(), 'previous.xlsx')[0]
        self.assertEqual(imported['project'], '')
        self.assertEqual(imported['soldto'], '001')
        self.assertEqual(imported['tanggal_input_jaminan'], '2026-05-10')
        self.assertEqual(imported['volume_po'], '100')

    def test_wapu_choices_are_normalized_saved_and_reloaded(self):
        for value, expected in [('wapu', 'WAPU'), ('non-wapu', 'NON WAPU'), ('', ''),
                                (0, 'NON WAPU'), (1, 'WAPU'),
                                ('NONWAPU - 0', 'NON WAPU'), ('WAPU - 1', 'WAPU')]:
            with self.subTest(value=value):
                state = self.save('001', wapu_status=value)
                self.assertEqual(state['rows'][0]['values']['wapu_status'], expected)
                self.assertEqual(self.client.get('/po-direct-selling/data').json, state)
                with closing(sqlite3.connect(self.database)) as db:
                    saved = json.loads(db.execute('SELECT values_json FROM po_ds_rows').fetchone()[0])
                self.assertEqual(saved['wapu_status'], expected)

    def test_invalid_wapu_status_preserves_saved_data(self):
        before = self.save('001', wapu_status='WAPU')
        response = self.client.post('/po-direct-selling/save', data={
            'csrf': self.csrf, 'revision': before['revision'],
            'rows': json.dumps([{'id': None, 'values': {'wapu_status': 'INVALID'}}])})
        self.assertEqual(response.status_code, 400)
        self.assertIn('WAPU - 1 atau NONWAPU - 0', response.json['error'])
        self.assertEqual(self.client.get('/po-direct-selling/data').json, before)

    def test_invoice_wapu_save_excel_roundtrip_and_previous_layout(self):
        from invoice_items import HEADERS as INVOICE_HEADERS, import_rows as import_invoices

        self.save('001')
        before = self.client.get('/invoices/data').json
        response = self.client.post('/invoices/save', data={
            'csrf': self.csrf, 'revision': before['revision'],
            'rows': json.dumps([{'id': None, 'values': {
                'project': 'Project One', 'wapu_status': 'non-wapu', 'soldto': '001',
                'spb': 'PO-001', 'quantity': '10'}}])})
        self.assertEqual(response.status_code, 200, response.get_data(as_text=True))
        state = response.json
        self.assertEqual(state['rows'][0]['values']['wapu_status'], 'NON WAPU')
        self.assertEqual(self.client.get('/invoices/data').json, state)
        self.assertEqual(state['rows'][0]['computed']['harga_jual'], '10000.00')
        payload = self.client.get('/invoices/download.xlsx').data
        book = load_workbook(io.BytesIO(payload))
        sheet = book.active
        self.assertEqual([cell.value for cell in sheet[1]], list(INVOICE_HEADERS))
        self.assertEqual(sheet['D2'].value, 'Project One')
        self.assertEqual(sheet['E2'].value, 'NONWAPU - 0')
        self.assertEqual(sheet['M2'].value, 10)
        self.assertEqual(sheet['O2'].value, 10000)
        self.assertEqual(import_invoices(payload, 'invoice.xlsx')[0]['wapu_status'], 'NON WAPU')
        sheet.delete_cols(5)
        old_payload = io.BytesIO()
        book.save(old_payload)
        book.close()
        old = import_invoices(old_payload.getvalue(), 'old-invoice.xlsx')[0]
        self.assertEqual(old['wapu_status'], '')
        self.assertEqual(old['project'], 'Project One')
        self.assertEqual(old['quantity'], '10')
        invalid = self.client.post('/invoices/save', data={
            'csrf': self.csrf, 'revision': state['revision'],
            'rows': json.dumps([{'id': None, 'values': {'wapu_status': 'INVALID'}}])})
        self.assertEqual(invalid.status_code, 400)
        self.assertEqual(self.client.get('/invoices/data').json, state)

    def test_wapu_switch_controls_pph_totals_and_dependent_amounts(self):
        from invoice_items import calculate, import_rows as import_invoices

        self.save('001')
        state = self.client.get('/invoices/data').json
        rows = [{'id': None, 'values': {'spb': 'PO-001', 'quantity': '10', 'wapu_status': flag}}
                for flag in (0, 1)]
        response = self.client.post('/invoices/save', data={
            'csrf': self.csrf, 'revision': state['revision'], 'rows': json.dumps(rows)})
        self.assertEqual(response.status_code, 200, response.get_data(as_text=True))
        state = response.json
        self.assertEqual(state['rows'][0]['computed']['pph'], '0.00')
        self.assertEqual(state['rows'][1]['computed']['pph'], '150.00')
        self.assertEqual(state['totals']['pph'], '150.00')
        self.assertEqual(state['rows'][0]['computed']['tagihan_wapu'], '9166.67')
        self.assertEqual(state['rows'][1]['computed']['tagihan_wapu'], '9016.67')
        self.assertEqual(state['rows'][0]['computed']['tagihan_wapu_ppn'], '11100.00')
        self.assertEqual(state['rows'][1]['computed']['tagihan_wapu_ppn'], '10950.00')
        self.assertEqual(state['totals']['tagihan_wapu_ppn'], '22050.00')
        self.assertEqual(state['rows'][0]['computed']['tagihan_wapu_dpp_ppn'], '10266.67')
        self.assertEqual(state['rows'][1]['computed']['tagihan_wapu_dpp_ppn'], '10116.67')
        self.assertEqual(state['totals']['tagihan_wapu_dpp_ppn'], '20383.33')
        self.assertEqual(self.client.get('/invoices/data').json, state)
        payload = self.client.get('/invoices/download.xlsx').data
        book = load_workbook(io.BytesIO(payload))
        self.assertEqual(book.active['E2'].value, 'NONWAPU - 0')
        self.assertEqual(book.active['E3'].value, 'WAPU - 1')
        self.assertEqual(book.active['R2'].value, 0)
        self.assertEqual(book.active['R3'].value, 150)
        self.assertEqual(book.active['R4'].value, 150)
        self.assertEqual(book.active['T1'].value, 'NILAI PIUTANG (TAGIHAN)')
        self.assertEqual(book.active['T2'].value, 11100)
        self.assertEqual(book.active['T3'].value, 10950)
        self.assertEqual(book.active['T4'].value, 22050)
        self.assertEqual(book.active['U1'].value, 'Tagihan WAPU (DPP-PPH)')
        self.assertEqual(book.active['U2'].value, 9166.67)
        self.assertEqual(book.active['U3'].value, 9016.67)
        self.assertEqual(book.active['U4'].value, 18183.33)
        self.assertEqual(book.active['V1'].value, 'Tagihan WAPU (DPP+PPN-PPH)')
        self.assertEqual(book.active['V2'].value, 10266.67)
        self.assertEqual(book.active['V3'].value, 10116.67)
        self.assertEqual(book.active['V4'].value, 20383.33)
        self.assertEqual(book.active['W2'].value, 1000)
        self.assertIn('WAPU - 1,NONWAPU - 0', str(book.active.data_validations))
        book.active['E2'] = 0
        book.active['E3'] = 1
        book.active.delete_cols(22)
        # Historical exports retain the previous name of this computed column.
        book.active['T1'] = 'Tagihan WAPU (DPP+PPN-PPH)'
        for excel_row in range(1, 5):
            left, right = book.active.cell(excel_row, 20), book.active.cell(excel_row, 21)
            left.value, right.value = right.value, left.value
        numeric_payload = io.BytesIO()
        book.save(numeric_payload)
        book.close()
        imported = import_invoices(numeric_payload.getvalue(), 'numeric-status.xlsx')
        self.assertEqual([row['wapu_status'] for row in imported], ['NON WAPU', 'WAPU'])
        self.assertEqual([calculate(row)['pph'] for row in imported], [0, 150])
        self.assertEqual([calculate(row)['tagihan_wapu_ppn'] for row in imported], [11100, 10950])
        state['rows'][0]['values']['wapu_status'] = 'WAPU - 1'
        updated = self.client.post('/invoices/save', data={
            'csrf': self.csrf, 'revision': state['revision'], 'rows': json.dumps(state['rows'])})
        self.assertEqual(updated.status_code, 200, updated.get_data(as_text=True))
        self.assertEqual(updated.json['totals']['pph'], '300.00')
        self.assertEqual(updated.json['totals']['tagihan_wapu_ppn'], '21900.00')

    def test_original_excel_layout_is_accepted(self):
        book = Workbook()
        book.active.append(['No', 'SOLDTO', 'TANGGAL INPUT JAMINAN', 'TANGGAL SPB/PO',
                            'NOMOR SPB/PO', 'JENIS MATERIAL/BARANG', 'SPESIFIKASI',
                            'VOLUME PO (TON)', 'HARGA SATUAN', 'HARGA JUAL', 'DPP',
                            'PPN 12%', 'NILAI TOTAL SPB'])
        book.active.append([1, '001', '2026-05-10', '', 'PO-OLD', 'SEMEN', '', 100, 1000])
        output = io.BytesIO()
        book.save(output)
        book.close()
        imported = import_rows(output.getvalue(), 'old.xlsx')[0]
        self.assertEqual(imported['soldto'], '001')
        self.assertEqual(imported['project'], '')
        self.assertEqual(imported['volume_po'], '100')


if __name__ == '__main__':
    unittest.main()
