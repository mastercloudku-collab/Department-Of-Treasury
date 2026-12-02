"""Column filters must scope pagination, exports and bulk selections identically."""
import io
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from openpyxl import load_workbook
from pypdf import PdfReader
from werkzeug.datastructures import MultiDict

from app import create_app


class OpenItemFilterTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.database = str(Path(self.temp.name) / 'filters.sqlite3')
        self.app = create_app({'TESTING': True, 'DATABASE': self.database,
                               'SECRET_KEY': 'open-item-filters', 'AUTH_REQUIRED': False})
        self.client = self.app.test_client()
        self.client.get('/')
        with self.client.session_transaction() as session:
            self.csrf = session['csrf']
        self.columns = ['Company Code', 'Customer', 'Name 1', 'Document Type',
                        'Clearing Document', 'Document Number', 'Note']
        self.filters = {'company_code': '7900', 'customer': '000302', 'name1': 'VARIA & BETON PT',
                        'document_type': 'RV', 'clearing_document': '2026-09-30'}
        rows = [['7900', '000302', 'VARIA & BETON PT', 'RV', '2026-09-30', f'MATCH-{i:03}', '']
                for i in range(60)]
        rows += [
            ['7900', '000303', 'PROJECT B', 'DR', '2026-10-01', 'OTHER-1',
             '7900 000302 VARIA & BETON PT RV 2026-09-30'],
            ['7901', '000302', 'VARIA & BETON PT', 'RV', '2026-09-30', 'OTHER-2', ''],
            [7900, '000304', None, 'RV', '', 'BLANK', ''],
            ['07900', '000302', 'VARIA & BETON PT', 'RV', '2026-09-30', 'LEADING', ''],
        ]
        self.ids = {}
        with closing(sqlite3.connect(self.database)) as db:
            with db:
                db.execute('UPDATE data_sets SET columns_json=?, revision=revision+1 WHERE dataset=?',
                           (json.dumps(self.columns), 'fbl5n_open_item'))
                for row in rows:
                    record = db.execute('INSERT INTO data_items(dataset,values_json) VALUES(?,?)',
                                        ('fbl5n_open_item', json.dumps(row)))
                    self.ids[row[5]] = record.lastrowid

    def selection(self, query=None):
        response = self.client.get('/database/fbl5n_open_item/selection', query_string=query)
        self.assertEqual(response.status_code, 200)
        return response.json

    def workbook_rows(self, query=None, response=None):
        response = response or self.client.get('/database/fbl5n_open_item/download.xlsx', query_string=query)
        self.assertEqual(response.status_code, 200)
        workbook = load_workbook(io.BytesIO(response.data))
        try:
            return list(workbook.active.values)
        finally:
            workbook.close()

    def selection_form(self, selection, filters=None):
        form = {'csrf': self.csrf, 'schema_revision': '2', 'selection': json.dumps(selection)}
        form.update(filters or self.filters)
        return form

    def test_combined_filters_scope_exact_columns_and_all_pages(self):
        selected = self.selection(self.filters)
        self.assertEqual(selected['count'], 60)
        rows = self.workbook_rows(self.filters)
        self.assertEqual(len(rows), 61)
        self.assertEqual({row[5] for row in rows[1:]}, {f'MATCH-{i:03}' for i in range(60)})
        html = self.client.get('/', query_string={'page': 'fbl5n_open_item', 'p': 2, **self.filters}).get_data(as_text=True)
        self.assertIn('60 hasil', html)
        self.assertIn('Halaman 2 dari 2', html)
        self.assertIn('company_code=7900', html)
        self.assertIn('customer=000302', html)
        response = self.client.get('/database/fbl5n_open_item/print.pdf', query_string=self.filters)
        self.assertEqual(response.status_code, 200)
        text = '\n'.join(page.extract_text() for page in PdfReader(io.BytesIO(response.data)).pages)
        self.assertIn('MATCH-000', text)
        self.assertIn('MATCH-059', text)
        self.assertNotIn('OTHER-1', text)
        self.assertNotIn('OTHER-2', text)

    def test_multiple_choices_search_blanks_and_leading_zero_codes(self):
        query = MultiDict([('company_code', '7901'), ('company_code', '07900')])
        self.assertEqual(self.selection(query)['count'], 2)
        self.assertEqual(self.selection({'company_code': '7900'})['count'], 62)
        self.assertEqual(self.selection({'company_code': '07900'})['count'], 1)
        self.assertEqual(self.selection({'name1': '', 'clearing_document': ''})['count'], 1)
        self.assertEqual(self.selection({**self.filters, 'q': 'MATCH-00'})['count'], 10)
        self.assertEqual(self.selection({'customer': '302'})['count'], 0)
        self.assertEqual(self.selection({'company_code': "7900') OR 1=1 --"})['count'], 0)

    def test_options_cover_all_data_and_escape_names(self):
        html = self.client.get('/', query_string={'page': 'fbl5n_open_item', **self.filters}).get_data(as_text=True)
        self.assertIn('Customer/Soldto', html)
        self.assertIn('VARIA &amp; BETON PT', html)
        self.assertIn('value="000303"', html)
        self.assertIn('value="07900"', html)
        self.assertIn('value="2026-10-01"', html)
        self.assertIn('value="000302" checked', html)
        self.assertIn('(Kosong)', html)

    def test_clearing_date_list_uses_all_rows_and_preserves_preview(self):
        html = self.client.get('/', query_string={
            'page': 'fbl5n_open_item', 'customer': '000303',
            'clearing_delete_date': '2026-09-30',
        }).get_data(as_text=True)
        self.assertIn('<select id="clearing-delete-date"', html)
        self.assertNotIn('id="clearing-delete-date" type="date"', html)
        self.assertIn('30-Sep-2026 · 62 baris', html)
        self.assertIn('01-Oct-2026 · 1 baris', html)
        self.assertIn('value="2026-09-30" selected', html)
        self.assertIn('62 baris cocok dengan tanggal 2026-09-30', html)

    def test_sap_date_filter_scopes_results_exports_and_selection(self):
        with closing(sqlite3.connect(self.database)) as db:
            with db:
                db.execute('UPDATE data_sets SET columns_json=? WHERE dataset=?',
                           (json.dumps(self.columns + ['Tanggal Penarikan SAP']), 'fbl5n_open_item'))
                for identifier, raw in db.execute(
                        'SELECT id,values_json FROM data_items WHERE dataset=?', ('fbl5n_open_item',)).fetchall():
                    values = json.loads(raw)
                    sap_date = '2026-10-31' if values[5].startswith('MATCH-') else '2026-09-30'
                    db.execute('UPDATE data_items SET values_json=? WHERE id=?',
                               (json.dumps(values + [sap_date]), identifier))
        filters = {**self.filters, 'sap_withdrawal_date': '2026-10-31'}
        self.assertEqual(self.selection(filters)['count'], 60)
        self.assertEqual(len(self.workbook_rows(filters)), 61)
        self.assertEqual(self.selection({**filters, 'sap_withdrawal_date': '2026-09-30'})['count'], 0)
        self.assertEqual(self.selection(MultiDict([
            ('sap_withdrawal_date', '2026-10-31'), ('sap_withdrawal_date', '2026-09-30')]))['count'], 64)
        html = self.client.get('/', query_string={'page': 'fbl5n_open_item', 'p': 2, **filters}).get_data(as_text=True)
        self.assertIn('name="sap_withdrawal_date" value="2026-10-31" checked', html)
        self.assertIn('sap_withdrawal_date=2026-10-31', html)
        self.assertIn('Halaman 2 dari 2', html)
        pdf = self.client.get('/database/fbl5n_open_item/print.pdf', query_string=filters)
        self.assertEqual(pdf.status_code, 200)
        text = '\n'.join(page.extract_text() for page in PdfReader(io.BytesIO(pdf.data)).pages)
        self.assertIn('MATCH-059', text)
        self.assertNotIn('OTHER-1', text)

    def test_bulk_selection_export_and_delete_cannot_include_rows_outside_filters(self):
        selection = self.selection(self.filters)['selection']
        response = self.client.post('/database/fbl5n_open_item/selection/export.xlsx',
                                    data=self.selection_form(selection))
        self.assertEqual(len(self.workbook_rows(response=response)), 61)
        outside = [{'id': self.ids['OTHER-2'], 'version': 1}]
        for action in ('export.xlsx', 'delete'):
            response = self.client.post('/database/fbl5n_open_item/selection/' + action,
                                        data=self.selection_form(selection + outside))
            self.assertEqual(response.status_code, 409)
        self.assertEqual(self.selection()['count'], 64)

    def test_aliases_missing_columns_and_stale_values(self):
        with closing(sqlite3.connect(self.database)) as db:
            with db:
                columns = ['BUKRS', 'Customer/Soldto', 'Customer Name', 'Doc Type',
                           'Clearing Doc.', 'Document Number', 'Note']
                db.execute('UPDATE data_sets SET columns_json=? WHERE dataset=?',
                           (json.dumps(columns), 'fbl5n_open_item'))
        self.assertEqual(self.selection(self.filters)['count'], 60)
        self.assertEqual(self.selection({'customer': 'stale-customer'})['count'], 0)
        with closing(sqlite3.connect(self.database)) as db:
            with db:
                columns[0] = 'Other Column'
                db.execute('UPDATE data_sets SET columns_json=? WHERE dataset=?',
                           (json.dumps(columns), 'fbl5n_open_item'))
        self.assertEqual(self.selection({'company_code': '7900'})['count'], 0)
        html = self.client.get('/?page=fbl5n_open_item').get_data(as_text=True)
        self.assertIn('Kolom belum tersedia', html)

    def test_edit_redirect_keeps_active_filters(self):
        data = {'csrf': self.csrf, 'schema_revision': '2', 'version': '1', **self.filters}
        values = ['7900', '000302', 'VARIA & BETON PT', 'RV', '2026-09-30', 'MATCH-000', 'Updated']
        data.update({f'field_{index}': value for index, value in enumerate(values)})
        response = self.client.post(f'/database/fbl5n_open_item/{self.ids["MATCH-000"]}/edit', data=data)
        self.assertEqual(response.status_code, 303)
        self.assertIn('company_code=7900', response.location)
        self.assertIn('customer=000302', response.location)
        self.assertIn('document_type=RV', response.location)
        self.assertEqual(self.selection(self.filters)['count'], 60)


if __name__ == '__main__':
    unittest.main()
