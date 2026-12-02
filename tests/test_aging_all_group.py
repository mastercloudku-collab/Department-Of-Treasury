"""Aging downloads must preserve filtered amounts as numeric Excel cells."""
import io
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from openpyxl import load_workbook
from pypdf import PdfReader

from app import create_app


class AgingExportTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.database = str(Path(self.temp.name) / 'aging.sqlite3')
        self.config = {'TESTING': True, 'DATABASE': self.database,
                       'SECRET_KEY': 'aging-export-test', 'AUTH_REQUIRED': False}
        self.app = create_app(self.config)
        self.client = self.app.test_client()
        columns = ['Customer', 'Group', 'Name 2', 'Amount in local currency',
                   'Arrears after net due date', 'Clearing Document']
        with sqlite3.connect(self.database) as db:
            db.execute('UPDATE data_sets SET columns_json=? WHERE dataset=?',
                       (json.dumps(columns), 'fbl5n_open_item'))
            for row in (
                    ['001', 'Alpha', '=1+1', 1000.25, 0, '2026-10-01'],
                    ['001', 'Alpha', '=1+1', -200, 45, '2026-10-02'],
                    ['002', 'Beta', 'Customer B', 3000, 136, '2026-10-03'],
                    ['003', 'Alpha', 'Customer C', 500, 366, '2026-09-01']):
                db.execute('INSERT INTO data_items(dataset, values_json) VALUES(?,?)',
                           ('fbl5n_open_item', json.dumps(row)))

    def download(self, query=None):
        response = self.client.get('/aging-all-group/download.xlsx', query_string=query)
        self.assertEqual(response.status_code, 200)
        self.assertIn('AGING_ALL_GROUP.xlsx', response.headers['Content-Disposition'])
        workbook = load_workbook(io.BytesIO(response.data))
        self.addCleanup(workbook.close)
        return workbook

    def test_filtered_workbook_has_numeric_amounts_subtotals_and_literal_names(self):
        workbook = self.download({'month': '10', 'year': '2026', 'group': 'Alpha',
                                  'name': '=1+1', 'soldto': '001'})
        sheet = workbook.active
        self.assertEqual(sheet.max_row, 4)
        self.assertEqual(sheet['B2'].value, '=1+1')
        self.assertEqual(sheet['B2'].data_type, 's')
        self.assertEqual([sheet.cell(2, col).value for col in range(3, 9)],
                         [800.25, 1000.25, -200, 0, 0, 0])
        self.assertEqual(sheet['C2'].data_type, 'n')
        self.assertEqual(sheet['C3'].value, 800.25)
        self.assertEqual(sheet['C4'].value, 800.25)
        self.assertNotIn('Rp', sheet['C2'].number_format)
        self.assertEqual(sheet['A1'].alignment.horizontal, 'center')
        self.assertEqual(workbook['Filter Laporan']['B5'].value, 'Alpha')

    def test_multiple_selected_months_and_groups_are_exported(self):
        workbook = self.download([('month', '9'), ('month', '10'),
                                  ('group', 'Alpha'), ('group', 'Beta')])
        sheet = workbook.active
        self.assertEqual(sheet.cell(sheet.max_row, 1).value, 'Grand Total')
        self.assertEqual(sheet.cell(sheet.max_row, 3).value, 4300.25)
        self.assertEqual(sheet.cell(sheet.max_row, 7).value, 3000)
        self.assertEqual(sheet.cell(sheet.max_row, 8).value, 500)

    def test_empty_export_keeps_headers_and_invalid_filters_are_rejected(self):
        sheet = self.download({'group': 'Missing'}).active
        self.assertEqual(sheet.max_row, 1)
        self.assertEqual(sheet['C1'].value, '.TOTAL')
        self.assertEqual(self.client.get('/aging-all-group/download.xlsx?month=13').status_code, 400)

    def test_html_and_pdf_amounts_have_no_rupiah_prefix(self):
        html = self.client.get('/?page=aging_all_group&month=10&group=Alpha').get_data(as_text=True)
        self.assertIn('800,25', html)
        self.assertNotIn('Rp ', html)
        self.assertIn('Unduh Excel', html)
        self.assertIn('Rupiah (IDR)', html)
        response = self.client.get('/aging-all-group/download.pdf?month=10&group=Alpha')
        self.assertEqual(response.status_code, 200)
        text = '\n'.join(page.extract_text() for page in PdfReader(io.BytesIO(response.data)).pages)
        self.assertIn('800,25', text)
        self.assertNotIn('Rp ', text)

    def test_download_requires_login(self):
        config = dict(self.config, AUTH_REQUIRED=True)
        response = create_app(config).test_client().get('/aging-all-group/download.xlsx')
        self.assertEqual(response.status_code, 303)
        self.assertEqual(response.location, '/login')


if __name__ == '__main__':
    unittest.main()
