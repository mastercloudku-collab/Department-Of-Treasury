"""ALL ITEM lists and exports share the same four column filters."""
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
from database_items import ALL_ITEM_COLUMNS


class AllItemFilterTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.database = str(Path(self.temp.name) / 'all-item.sqlite3')
        self.app = create_app({'TESTING': True, 'DATABASE': self.database,
                               'SECRET_KEY': 'all-item-filters', 'AUTH_REQUIRED': False})
        self.client = self.app.test_client()
        self.client.get('/')
        with self.client.session_transaction() as session:
            self.csrf = session['csrf']
        self.filters = {'company_code': '7900', 'customer': '000302',
                        'name1': 'PT Uji & Beton', 'document_type': 'RV'}
        rows = [('7900', '000302', 'PT Uji & Beton', 'RV', f'MATCH-{i:03}') for i in range(60)]
        rows += [('7901', '000302', 'PT Uji & Beton', 'RV', 'OTHER-COMPANY'),
                 ('7900', '000303', 'PT Lain', 'DR', 'OTHER-CUSTOMER'),
                 ('7900', '000304', None, 'RV', 'EMPTY-NAME'),
                 ('07900', '000302', 'PT Uji & Beton', 'RV', 'LEADING-ZERO')]
        self.ids = {}
        with closing(sqlite3.connect(self.database)) as db:
            with db:
                for company, customer, name, kind, document in rows:
                    values = {'Company Code': company, 'Customer': customer, 'Name 1': name,
                              'Document Type': kind, 'Document Number': document}
                    record = db.execute('INSERT INTO data_items(dataset,values_json) VALUES(?,?)',
                                        ('fbl5n_all_item', json.dumps([values.get(column, '') for column in ALL_ITEM_COLUMNS])))
                    self.ids[document] = record.lastrowid
                db.execute('INSERT INTO data_items(dataset,values_json) VALUES(?,?)',
                           ('fbl5n_open_item', json.dumps(['9999', 'OPEN-ONLY'])))

    def selection(self, filters=None):
        response = self.client.get('/database/fbl5n_all_item/selection', query_string=filters)
        self.assertEqual(response.status_code, 200)
        return response.json

    def test_lists_and_pagination_use_only_all_item_data(self):
        html = self.client.get('/', query_string={'page': 'fbl5n_all_item', 'p': 2, **self.filters}).get_data(as_text=True)
        self.assertIn('aria-label="Filter FBL5N ALL ITEM"', html)
        self.assertEqual(html.count('class="data-filter-picker"'), 6)
        self.assertNotIn('name="clearing_document"', html)
        self.assertIn('value="000303"', html)
        self.assertNotIn('value="9999"', html)
        self.assertNotIn('OPEN-ONLY', html)
        self.assertIn('PT Uji &amp; Beton', html)
        self.assertIn('60 hasil', html)
        self.assertIn('Halaman 2 dari 2', html)
        self.assertIn('customer=000302', html)

    def test_multi_choice_intersection_empty_values_and_leading_zeros(self):
        self.assertEqual(self.selection(self.filters)['count'], 60)
        self.assertEqual(self.selection({'company_code': '07900'})['count'], 1)
        self.assertEqual(self.selection({'customer': '302'})['count'], 0)
        self.assertEqual(self.selection({'name1': ''})['count'], 1)
        query = MultiDict([('company_code', '7900'), ('company_code', '7901'),
                           ('customer', '000302'), ('document_type', 'RV')])
        self.assertEqual(self.selection(query)['count'], 61)
        self.assertEqual(self.selection({**self.filters, 'q': 'MATCH-00'})['count'], 10)

    def test_excel_pdf_and_bulk_selection_follow_four_filters(self):
        response = self.client.get('/database/fbl5n_all_item/download.xlsx', query_string=self.filters)
        workbook = load_workbook(io.BytesIO(response.data))
        self.addCleanup(workbook.close)
        rows = list(workbook.active.values)
        self.assertEqual(list(rows[0]), ALL_ITEM_COLUMNS)
        self.assertEqual(len(rows), 61)
        document_column = ALL_ITEM_COLUMNS.index('Document Number')
        self.assertEqual({row[document_column] for row in rows[1:]}, {f'MATCH-{i:03}' for i in range(60)})
        response = self.client.get('/database/fbl5n_all_item/print.pdf', query_string=self.filters)
        self.assertEqual(response.status_code, 200)
        text = '\n'.join(page.extract_text() for page in PdfReader(io.BytesIO(response.data)).pages)
        self.assertIn('MATCH-000', text)
        self.assertIn('MATCH-059', text)
        self.assertNotIn('OTHER-COMPANY', text)
        selection = self.selection(self.filters)
        form = {'csrf': self.csrf, 'schema_revision': selection['schema_revision'], **self.filters,
                'selection': json.dumps(selection['selection'])}
        response = self.client.post('/database/fbl5n_all_item/selection/export.xlsx', data=form)
        self.assertEqual(response.status_code, 200)
        book = load_workbook(io.BytesIO(response.data))
        self.assertEqual(book.active.max_row, 61)
        book.close()
        form['selection'] = json.dumps(selection['selection'] + [{'id': self.ids['OTHER-COMPANY'], 'version': 1}])
        for action in ('export.xlsx', 'delete'):
            self.assertEqual(self.client.post('/database/fbl5n_all_item/selection/' + action, data=form).status_code, 409)
        self.assertEqual(self.selection()['count'], 64)


if __name__ == '__main__':
    unittest.main()
