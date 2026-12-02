"""Multi-file uploads preserve snapshot dates and commit all files together."""
import io
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from openpyxl import Workbook
from app import create_app


class MultiExcelUploadTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.database = str(Path(temporary.name) / 'uploads.sqlite3')
        self.app = create_app({'TESTING': True, 'DATABASE': self.database,
                               'SECRET_KEY': 'multi-upload-test', 'AUTH_REQUIRED': False})
        self.client = self.app.test_client()
        self.client.get('/')
        with self.client.session_transaction() as session:
            self.csrf = session['csrf']

    def excel(self, headers, rows, name):
        workbook = Workbook()
        workbook.active.append(headers)
        for row in rows:
            workbook.active.append(row)
        output = io.BytesIO()
        workbook.save(output)
        workbook.close()
        output.seek(0)
        return output, name

    def upload(self, files, dataset='fbl5n_open_item', **fields):
        return self.client.post(f'/database/{dataset}/upload', data={
            'csrf': self.csrf, 'excel_file': files, **fields}, content_type='multipart/form-data')

    def stored(self, dataset='fbl5n_open_item'):
        with closing(sqlite3.connect(self.database)) as db:
            schema = db.execute('SELECT columns_json, revision FROM data_sets WHERE dataset=?', (dataset,)).fetchone()
            rows = db.execute('SELECT values_json FROM data_items WHERE dataset=? ORDER BY id', (dataset,)).fetchall()
        return schema, [json.loads(row[0]) for row in rows]

    def files(self):
        return [self.excel(['Tanggal Penarikan SAP', 'Document Number'], [['2026-09-30', '001']], 'september.xlsx'),
                self.excel(['Document Number', 'Tanggal Penarikan SAP'], [['002', '2026-10-31']], 'oktober.xlsx')]

    def test_two_files_preserve_dates_and_reorder_columns(self):
        response = self.upload(self.files())
        self.assertEqual(response.status_code, 303)
        self.assertEqual(self.stored()[1], [['2026-09-30', '001'], ['2026-10-31', '002']])
        html = self.client.get(response.location).get_data(as_text=True)
        self.assertIn('2 baris berhasil ditambahkan dari 2 file Excel', html)
        self.assertIn('multiple required', html)

    def test_header_mismatch_rolls_back_rows_and_schema(self):
        before = self.stored()
        files = self.files()[:1] + [self.excel(['Different'], [['x']], 'berbeda.xlsx')]
        response = self.upload(files, snapshot_date='2026-10-31')
        self.assertEqual(self.stored(), before)
        self.assertIn('berbeda.xlsx', self.client.get(response.location).get_data(as_text=True))

    def test_invalid_later_file_preserves_existing_data(self):
        self.upload(self.files()[:1])
        before = self.stored()
        response = self.upload(self.files() + [(io.BytesIO(b'broken'), 'rusak.xlsx')])
        self.assertEqual(self.stored(), before)
        self.assertIn('rusak.xlsx', self.client.get(response.location).get_data(as_text=True))

    def test_fallback_snapshot_date_applies_to_every_file(self):
        files = [self.excel(['Document Number'], [[code]], code + '.xlsx') for code in ('A', 'B')]
        self.upload(files, snapshot_date='2026-10-31')
        self.assertEqual(self.stored()[1], [['2026-10-31', 'A'], ['2026-10-31', 'B']])

    def test_invalid_snapshot_in_later_file_rejects_entire_batch(self):
        files = self.files()[:1] + [self.excel(['Tanggal Penarikan SAP', 'Document Number'],
                                             [['2026-02-30', 'bad']], 'tanggal-salah.xlsx')]
        before = self.stored()
        self.upload(files)
        self.assertEqual(self.stored(), before)

    def test_too_many_files_and_csrf_are_rejected(self):
        files = [self.excel(['Document Number'], [[str(i)]], f'{i}.xlsx') for i in range(11)]
        response = self.upload(files, snapshot_date='2026-10-31')
        self.assertEqual(self.stored()[1], [])
        self.assertIn('Maksimal 10 file', self.client.get(response.location).get_data(as_text=True))
        self.assertEqual(self.upload(self.files(), csrf='wrong').status_code, 400)
        self.assertEqual(self.stored()[1], [])

    def test_batch_request_limit_is_independent_of_other_routes(self):
        self.app.config['MAX_CONTENT_LENGTH'] = 1024
        self.assertEqual(self.upload(self.files()).status_code, 303)
        self.assertEqual(len(self.stored()[1]), 2)
        response = self.client.post('/transactions', data={'csrf': self.csrf, 'description': 'x' * 2048})
        self.assertEqual(response.status_code, 413)

    def test_all_item_multiple_files_preserve_dates_and_column_order(self):
        dataset = 'fbl5n_all_item'
        files = [self.excel(['Company Code', 'Document Number', 'Tanggal Penarikan SAP'],
                            [['7900', '001', '2026-09-30']], 'september.xlsx'),
                 self.excel(['Tanggal Penarikan SAP', 'Document Number', 'Company Code'],
                            [['2026-10-31', '002', '7901']], 'oktober.xlsx')]
        response = self.upload(files, dataset=dataset)
        self.assertEqual(response.status_code, 303)
        schema, rows = self.stored(dataset)
        self.assertEqual(json.loads(schema[0]), ['Tanggal Penarikan SAP', 'Company Code', 'Document Number'])
        self.assertEqual(rows, [['2026-09-30', '7900', '001'], ['2026-10-31', '7901', '002']])
        self.assertEqual(self.stored()[1], [])

    def test_all_item_header_mismatch_rolls_back_entire_batch(self):
        dataset = 'fbl5n_all_item'
        self.upload(self.files()[:1], dataset=dataset)
        before = self.stored(dataset)
        files = self.files() + [self.excel(['Different'], [['x']], 'berbeda.xlsx')]
        response = self.upload(files, dataset=dataset)
        self.assertEqual(self.stored(dataset), before)
        self.assertIn('berbeda.xlsx', self.client.get(response.location).get_data(as_text=True))

    def test_all_item_corrupt_file_rejects_entire_batch(self):
        before = self.stored('fbl5n_all_item')
        self.upload(self.files() + [(io.BytesIO(b'broken'), 'rusak.xlsx')], dataset='fbl5n_all_item')
        self.assertEqual(self.stored('fbl5n_all_item'), before)


if __name__ == '__main__':
    unittest.main()
