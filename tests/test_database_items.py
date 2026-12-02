import io
import json
import sqlite3
import tempfile
import unittest
from unittest.mock import Mock
from contextlib import closing
from datetime import datetime
from pathlib import Path

from openpyxl import Workbook, load_workbook
from pypdf import PdfReader
import xlwt

from app import create_app
from database_items import ALL_ITEM_COLUMNS, OPEN_ITEM_AGING_COLUMNS, DEFAULT_COLUMNS, LEGACY_ALL_ITEM_COLUMNS, TEMPLATE_COLUMNS, read_excel

DATASET = 'fbl5n_all_item'
OTHER = 'fbl5n_open_item'


class DatabaseItemsTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.database = str(Path(self.temp.name) / 'data.sqlite3')
        self.config = {'TESTING': True, 'DATABASE': self.database, 'SECRET_KEY': 'test-key', 'AUTH_REQUIRED': False}
        self.app = create_app(self.config)
        self.client = self.app.test_client()
        self.client.get('/')
        with self.client.session_transaction() as session:
            self.csrf = session['csrf']

    def tearDown(self):
        self.temp.cleanup()

    def excel_file(self, headers, rows, formatted=False):
        workbook = Workbook()
        sheet = workbook.active
        sheet.append(headers)
        for row in rows:
            sheet.append(row)
        if formatted:
            sheet['A2'].number_format = '00000'
        output = io.BytesIO()
        workbook.save(output)
        output.seek(0)
        return output

    def upload(self, headers=None, rows=None, dataset=DATASET, file=None, filename='data.xlsx', **options):
        return self.client.post(f'/database/{dataset}/upload', data={
            'csrf': self.csrf, 'snapshot_date': '2026-10-22', 'excel_file': (file or self.excel_file(headers, rows), filename)},
            content_type='multipart/form-data', **options)

    def schema(self, dataset=DATASET):
        with closing(sqlite3.connect(self.database)) as db:
            row = db.execute('SELECT columns_json,revision FROM data_sets WHERE dataset=?', (dataset,)).fetchone()
            return json.loads(row[0]), row[1]

    def records(self, dataset=DATASET):
        with closing(sqlite3.connect(self.database)) as db:
            rows = db.execute('SELECT id,values_json,version FROM data_items WHERE dataset=? ORDER BY id', (dataset,)).fetchall()
            return [{'id': row[0], 'values': json.loads(row[1]), 'version': row[2]} for row in rows]

    def add(self, values, dataset=DATASET, revision=None):
        data = {'csrf': self.csrf, 'schema_revision': revision or self.schema(dataset)[1]}
        data.update({f'field_{index}': value for index, value in enumerate(values)})
        return self.client.post(f'/database/{dataset}/add', data=data)

    def test_xlsx_import_preserves_headers_codes_dates_numbers_and_isolation(self):
        response = self.upload(['Dokumen', 'Tanggal', 'Amount', 'Aktif'],
                               [[12, datetime(2026, 10, 15), 12345.5, True]])
        self.assertEqual(response.status_code, 303)
        self.assertEqual(self.schema()[0], ['Dokumen', 'Tanggal', 'Amount', 'Aktif'])
        self.assertEqual(self.records()[0]['values'], [12, '2026-10-15', 12345.5, True])
        self.assertEqual(self.records(OTHER), [])
        with closing(sqlite3.connect(self.database)) as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM transactions').fetchone()[0], 0)

    def test_ics_upload_disambiguates_duplicate_headers(self):
        workbook = self.excel_file(['Nama', 'Alamat', 'Alamat'], [['Kontak Uji', 'Alamat A', 'Alamat B']])
        headers, rows, _ = read_excel(workbook.getvalue(), 'ics.xlsx', allow_duplicate_headers=True)
        self.assertEqual(headers, ['Nama', 'Alamat 1', 'Alamat 2'])
        self.assertEqual(rows, [['Kontak Uji', 'Alamat A', 'Alamat B']])

    def test_edit_older_short_row_after_schema_gains_a_column(self):
        dataset = 'soldto_customer'
        with closing(sqlite3.connect(self.database)) as db, db:
            db.execute('UPDATE data_sets SET columns_json=?,revision=revision+1 WHERE dataset=?',
                       (json.dumps(['Kode', 'Aktif', 'Amount', 'Catatan']), dataset))
            identifier = db.execute('INSERT INTO data_items(dataset,values_json) VALUES(?,?)',
                                    (dataset, json.dumps(['0001', True, 100]))).lastrowid
        response = self.client.post(f'/database/{dataset}/{identifier}/edit', data={
            'csrf': self.csrf, 'schema_revision': self.schema(dataset)[1], 'version': '1',
            'field_0': '0002', 'field_1': 'FALSE', 'field_2': '2500,50', 'field_3': 'Kolom baru'})
        self.assertEqual(response.status_code, 303)
        saved = self.records(dataset)[0]
        self.assertEqual(saved['values'], ['0002', False, 2500.5, 'Kolom baru'])
        self.assertEqual(saved['version'], 2)

    def test_number_format_preserves_leading_zero_identifier(self):
        self.upload(file=self.excel_file(['Kode', 'Amount'], [[12, 0]], formatted=True))
        self.assertEqual(self.records()[0]['values'], ['00012', 0])

    def test_legacy_xls_import(self):
        workbook = xlwt.Workbook()
        sheet = workbook.add_sheet('Laporan')
        for column, value in enumerate(['Dokumen', 'Tanggal', 'Amount']):
            sheet.write(0, column, value)
        sheet.write(1, 0, '00007')
        sheet.write(1, 1, datetime(2026, 10, 15), xlwt.easyxf(num_format_str='YYYY-MM-DD'))
        sheet.write(1, 2, 17500.25)
        output = io.BytesIO()
        workbook.save(output)
        output.seek(0)
        self.assertEqual(self.upload(file=output, filename='legacy.xls').status_code, 303)
        self.assertEqual(self.records()[0]['values'], ['00007', '2026-10-15', 17500.25])

    def test_append_maps_reordered_headers_and_rejects_mismatched_columns(self):
        self.upload(['Kode', 'Amount'], [['A', 10]])
        self.upload(['amount', 'kode'], [[20, 'B']])
        self.assertEqual(self.records()[1]['values'], ['B', 20])
        self.upload(['Kode', 'Baru'], [['C', 'bad']])
        self.assertEqual(len(self.records()), 2)
        self.assertEqual(self.schema()[0], ['Kode', 'Amount'])

    def test_bad_workbooks_never_save_partial_data(self):
        for headers, rows in [(['Kode', 'Kode'], [['A', 'B']]),
                              (['Kode', 'Amount'], [['A', 1], ['B', '=1+1']]),
                              (['Kode'], [['A'], ['x' * 2001]]),
                              ([f'Kolom {i}' for i in range(61)], [['x'] * 61]),
                              (['Kode', '', 'Amount'], [['A', 'B', 1]]),
                              (['Kode'], [])]:
            self.upload(headers, rows)
            self.assertEqual(self.records(), [])
        self.upload(file=io.BytesIO(b'not an excel file'), filename='bad.xlsx')
        self.upload(file=io.BytesIO(b'not an excel file'), filename='bad.csv')
        self.assertEqual(self.records(), [])

    def test_add_edit_delete_with_versions_and_dataset_boundaries(self):
        self.upload(['Kode', 'Amount'], [['A', 100]])
        self.assertEqual(self.add(['B', '250']).status_code, 303)
        row = self.records()[0]
        form = {'csrf': self.csrf, 'schema_revision': self.schema()[1], 'version': row['version'],
                'field_0': 'A updated', 'field_1': '150.5'}
        self.assertEqual(self.client.post(f'/database/{OTHER}/{row["id"]}/edit', data=form).status_code, 404)
        self.assertEqual(self.client.post(f'/database/{DATASET}/{row["id"]}/edit', data=form).status_code, 303)
        self.assertEqual(self.records()[0]['values'], ['A updated', 150.5])
        self.assertEqual(self.client.post(f'/database/{DATASET}/{row["id"]}/edit', data=form).status_code, 409)
        deletion = {'csrf': self.csrf, 'version': 2}
        self.assertEqual(self.client.post(f'/database/{OTHER}/{row["id"]}/delete', data=deletion).status_code, 404)
        self.assertEqual(self.client.post(f'/database/{DATASET}/{row["id"]}/delete', data={'csrf': self.csrf, 'version': 1}).status_code, 409)
        self.assertEqual(self.client.post(f'/database/{DATASET}/{row["id"]}/delete', data=deletion).status_code, 303)
        self.assertEqual(len(self.records()), 1)

    def test_stale_form_rejected_after_header_change_and_empty_rows_not_saved(self):
        revision = self.schema()[1]
        self.assertEqual(self.add(['', '', '', '', '']).status_code, 303)
        self.assertEqual(self.records(), [])
        self.upload(['Kode'], [['A']])
        self.assertEqual(self.add(['B'], revision=revision).status_code, 409)
        self.assertEqual(len(self.records()), 1)

    def test_download_contains_all_filtered_pages_and_safe_literal_strings(self):
        self.upload(['Kode', 'Amount'], [[f'kode-{i:03}', i] for i in range(65)])
        self.add(['=HYPERLINK("https://example.com")', '0'])
        response = self.client.get(f'/database/{DATASET}/download.xlsx')
        self.assertEqual(response.status_code, 200)
        workbook = load_workbook(io.BytesIO(response.data))
        self.assertEqual(workbook.active.max_row, 67)
        self.assertEqual(workbook.active['A2'].data_type, 's')
        self.assertTrue(workbook.active['A2'].value.startswith('='))
        workbook.close()
        filtered = self.client.get(f'/database/{DATASET}/download.xlsx?q=kode-00')
        workbook = load_workbook(io.BytesIO(filtered.data))
        self.assertEqual(workbook.active.max_row, 11)
        workbook.close()
        html = self.client.get(f'/?page={DATASET}&p=2').get_data(as_text=True)
        self.assertIn('Halaman 2 dari 2', html)
        template = self.client.get(f'/database/{DATASET}/download.xlsx?template=1')
        workbook = load_workbook(io.BytesIO(template.data))
        self.assertEqual([row for row in workbook.active.values if any(value is not None for value in row)], [('Kode', 'Amount')])
        workbook.close()

    def test_templates_roundtrip_codes_dates_amounts_without_instruction_rows(self):
        for dataset in (OTHER, DATASET):
            with self.subTest(dataset=dataset):
                response = self.client.get(f'/database/{dataset}/download.xlsx?template=1')
                self.assertEqual(response.status_code, 200)
                self.assertIn('Template_' + dataset.upper() + '.xlsx', response.headers['Content-Disposition'])
                workbook = load_workbook(io.BytesIO(response.data))
                sheet = workbook['Data']
                headers = [cell.value for cell in sheet[1]]
                self.assertEqual(headers, [*TEMPLATE_COLUMNS[dataset], *(OPEN_ITEM_AGING_COLUMNS if dataset == OTHER else ())])
                self.assertIn('Petunjuk', workbook.sheetnames)
                values = {'Company Code': '0010', 'Customer': '00000123', 'Document Number': '0000000123',
                          'Tanggal Penarikan SAP': datetime(2026, 10, 22),
                          'Document Date': datetime(2026, 10, 15), 'Amount in Document Currency': -1500.75,
                          'Amount in doc. curr.': -1500.75, 'Amount in local currency': -1500.75,
                          'Document Currency': 'IDR', 'Document currency': 'IDR',
                          'Status': 'Cleared', 'Clearing Document': '0000000456',
                          'Clearing Date': datetime(2026, 10, 16)}
                for index, name in enumerate(headers, 1):
                    if name in values:
                        sheet.cell(2, index, values[name])
                output = io.BytesIO()
                workbook.save(output)
                workbook.close()
                output.seek(0)
                self.assertEqual(self.upload(dataset=dataset, file=output).status_code, 303)
                rows = self.records(dataset)
                self.assertEqual(len(rows), 1)
                record = dict(zip(headers, rows[0]['values']))
                self.assertEqual(record['Customer'], '00000123')
                self.assertEqual(record['Document Number'], '0000000123')
                self.assertEqual(record['Document Date'], '2026-10-15')
                if dataset == DATASET:
                    self.assertEqual(record['Tanggal Penarikan SAP'], '2026-10-22')
                amount_column = 'Amount in doc. curr.' if dataset == DATASET else 'Amount in Document Currency'
                self.assertEqual(record[amount_column], -1500.75)

    def test_all_item_template_has_requested_order_and_appropriate_formats(self):
        expected = [
            'Tanggal Penarikan SAP', 'Company Code', 'Customer', 'Name 1', 'Assignment', 'Document Number',
            'Invoice reference', 'Baseline Payment Dte', 'Document Type', 'Clearing Document',
            'Clearing Fiscal Year', 'Posting Date', 'Document Date', 'Net due date',
            'Arrears after net due date', 'Document currency', 'Amount in doc. curr.',
            'Amount in local currency', 'User Name', 'Text', 'Terms of Payment',
            'G/L Account', 'Material', 'Material Description',
        ]
        response = self.client.get(f'/database/{DATASET}/download.xlsx?template=1')
        workbook = load_workbook(io.BytesIO(response.data))
        self.addCleanup(workbook.close)
        sheet = workbook['Data']
        self.assertEqual([cell.value for cell in sheet[1]], expected)
        self.assertEqual(self.schema()[0], expected)
        for address in ('B2', 'C2', 'F2', 'J2', 'V2', 'W2'):
            self.assertEqual(sheet[address].number_format, '@', address)
        for address in ('A2', 'H2', 'L2', 'M2', 'N2'):
            self.assertEqual(sheet[address].number_format, 'dd-mmm-yyyy', address)
        for address in ('K2', 'O2'):
            self.assertEqual(sheet[address].number_format, '0', address)
        for address in ('Q2', 'R2'):
            self.assertIn('#,##0.00', sheet[address].number_format)
        guidance = '\n'.join(str(cell.value or '') for row in workbook['Petunjuk'] for cell in row)
        self.assertNotIn('Isi Status, Clearing Document, dan Clearing Date', guidance)

    def test_generated_templates_work_with_hosting_wrapper_requiring_real_files(self):
        def real_file_wrapper(stream, block_size=8192):
            stream.fileno()  # Native wrappers can reject BytesIO with UnsupportedOperation.
            return iter(lambda: stream.read(block_size), b'')

        wrapper = Mock(side_effect=real_file_wrapper)
        for dataset in TEMPLATE_COLUMNS:
            with self.subTest(dataset=dataset):
                response = self.client.get(f'/database/{dataset}/download.xlsx?template=1',
                                           environ_overrides={'wsgi.file_wrapper': wrapper})
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.mimetype, 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
                self.assertEqual(response.content_length, len(response.data))
                self.assertIn('attachment;', response.headers['Content-Disposition'])
                self.assertIn('Template_' + dataset.upper() + '.xlsx', response.headers['Content-Disposition'])
                self.assertIn('no-store', response.headers['Cache-Control'])
                workbook = load_workbook(io.BytesIO(response.data))
                self.assertIn('Data', workbook.sheetnames)
                self.assertIn('Petunjuk', workbook.sheetnames)
                workbook.close()
        wrapper.assert_not_called()

    def test_legacy_all_item_upgrade_preserves_values_while_adding_date(self):
        open_schema = self.schema(OTHER)
        with closing(sqlite3.connect(self.database)) as db:
            with db:
                db.execute('UPDATE data_sets SET columns_json=? WHERE dataset=?',
                           (json.dumps(LEGACY_ALL_ITEM_COLUMNS), DATASET))
        revision = self.schema()[1]
        create_app(self.config)
        self.assertEqual(self.schema(), (ALL_ITEM_COLUMNS, revision + 1))
        self.assertEqual(self.schema(OTHER), open_schema)
        with closing(sqlite3.connect(self.database)) as db:
            with db:
                db.execute('UPDATE data_sets SET columns_json=? WHERE dataset=?',
                           (json.dumps(LEGACY_ALL_ITEM_COLUMNS), DATASET))
                values = ['existing'] + [''] * (len(LEGACY_ALL_ITEM_COLUMNS) - 1)
                db.execute('INSERT INTO data_items(dataset,values_json) VALUES(?,?)',
                           (DATASET, json.dumps(values)))
        schema = self.schema()
        records = self.records()
        create_app(self.config)
        migrated_columns = ['Tanggal Penarikan SAP', *schema[0]]
        migrated_columns = [
            'Arrears after net due date' if name in ('Days in Arrears', 'Arrears Days') else name
            for name in migrated_columns
        ]
        self.assertEqual(self.schema(), (migrated_columns, schema[1] + 2))
        migrated = self.records()
        self.assertEqual(migrated[0]['id'], records[0]['id'])
        self.assertEqual(migrated[0]['values'], ['', *values])
        self.assertEqual(migrated[0]['version'], records[0]['version'] + 2)
        schema = self.schema()
        create_app(self.config)
        self.assertEqual(self.schema(), schema)
        self.assertEqual(self.records(), migrated)

    def test_template_upgrade_preserves_existing_data_and_custom_empty_layout(self):
        with closing(sqlite3.connect(self.database)) as db:
            db.execute('UPDATE data_sets SET columns_json=? WHERE dataset=?', (json.dumps(DEFAULT_COLUMNS), OTHER))
            db.execute('UPDATE data_sets SET columns_json=? WHERE dataset=?', (json.dumps(['Custom']), DATASET))
            db.commit()
        revision = self.schema(OTHER)[1]
        create_app(self.config)
        self.assertEqual(self.schema(OTHER), (TEMPLATE_COLUMNS[OTHER], revision + 1))
        self.assertEqual(self.schema()[0], ['Custom'])
        self.upload(DEFAULT_COLUMNS, [['001', '2026-10-15', 'A', 'Existing', 100]], dataset=OTHER)
        create_app(self.config)
        self.assertEqual(self.schema(OTHER)[0], ['Tanggal Penarikan SAP', *DEFAULT_COLUMNS])
        self.assertEqual(self.records(OTHER)[0]['values'][:2], ['2026-10-22', '001'])

    def test_sap_date_migration_preserves_old_values_and_existing_date(self):
        old_columns = [name for name in ALL_ITEM_COLUMNS if name != 'Tanggal Penarikan SAP']
        values = {'Company Code': 7900, 'Customer': '000302', 'Document Number': '000123',
                  'Posting Date': '2026-01-15', 'Document Type': 'DZ',
                  'Amount in local currency': -1500.75, 'Text': True}
        for date_position in (None, 1, len(old_columns)):
            with self.subTest(date_position=date_position):
                columns = list(old_columns)
                if date_position is not None:
                    columns.insert(date_position, 'Tanggal Penarikan SAP')
                original = {**values, 'Tanggal Penarikan SAP': '2026-10-22' if date_position is not None else ''}
                with closing(sqlite3.connect(self.database)) as db:
                    with db:
                        db.execute('DELETE FROM data_items WHERE dataset=?', (DATASET,))
                        db.execute('UPDATE data_sets SET columns_json=? WHERE dataset=?',
                                   (json.dumps(columns), DATASET))
                        db.execute('INSERT INTO data_items(dataset,values_json) VALUES(?,?)',
                                   (DATASET, json.dumps([original.get(name, '') for name in columns])))
                revision = self.schema()[1]
                before = self.records()[0]
                create_app(self.config)
                self.assertEqual(self.schema(), (ALL_ITEM_COLUMNS, revision + 1))
                after = self.records()[0]
                self.assertEqual(after['id'], before['id'])
                self.assertEqual(after['version'], before['version'] + 1)
                self.assertEqual(dict(zip(ALL_ITEM_COLUMNS, after['values'])),
                                 {name: original.get(name, '') for name in ALL_ITEM_COLUMNS})
                self.assertEqual(self.add([''] * len(ALL_ITEM_COLUMNS), revision=revision).status_code, 409)

    def test_old_sap_upload_adds_blank_date_and_new_template_keeps_date(self):
        old_columns = [name for name in ALL_ITEM_COLUMNS if name != 'Tanggal Penarikan SAP']
        values = {'Company Code': '7900', 'Customer': '000302', 'Document Number': '0000123',
                  'Posting Date': '2026-01-15', 'Amount in local currency': -1234.5}
        row = [values.get(name, '') for name in old_columns]
        for _ in range(2):
            self.assertEqual(self.upload(old_columns, [row]).status_code, 303)
        self.assertEqual(self.schema()[0], ALL_ITEM_COLUMNS)
        for record in self.records():
            mapped = dict(zip(ALL_ITEM_COLUMNS, record['values']))
            self.assertEqual(mapped['Tanggal Penarikan SAP'], '')
            for name, value in values.items():
                self.assertEqual(mapped[name], value)
        values['Tanggal Penarikan SAP'] = datetime(2026, 10, 22)
        self.assertEqual(self.upload(ALL_ITEM_COLUMNS, [[values.get(name, '') for name in ALL_ITEM_COLUMNS]]).status_code, 303)
        self.assertEqual(dict(zip(ALL_ITEM_COLUMNS, self.records()[-1]['values']))['Tanggal Penarikan SAP'], '2026-10-22')

    def test_pdf_contains_filtered_data_and_all_wide_columns(self):
        headers = [f'Kolom-{i}' for i in range(12)]
        self.upload(headers, [['MATCH'] + [f'value-{i}' for i in range(1, 12)], ['OTHER'] * 12])
        response = self.client.get(f'/database/{DATASET}/print.pdf?q=MATCH')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.mimetype, 'application/pdf')
        self.assertTrue(response.data.startswith(b'%PDF-'))
        pdf = PdfReader(io.BytesIO(response.data))
        text = '\n'.join(page.extract_text() for page in pdf.pages)
        self.assertGreaterEqual(len(pdf.pages), 2)
        self.assertIn('Kolom-11', text)
        self.assertIn('value-11', text)
        self.assertNotIn('OTHER', text)
        self.assertIn('MATCH', text)

    def test_pdf_long_cells_and_multiple_pages_keep_last_row(self):
        self.upload(['Kode', 'Uraian'], [[f'DOK-{i:03}', 'Keterangan panjang ' * 100] for i in range(25)])
        response = self.client.get(f'/database/{DATASET}/print.pdf')
        pdf = PdfReader(io.BytesIO(response.data))
        self.assertGreater(len(pdf.pages), 1)
        self.assertIn('DOK-000', '\n'.join(page.extract_text() for page in pdf.pages))

    def test_csrf_auth_and_upload_limit(self):
        self.assertEqual(self.client.post(f'/database/{DATASET}/add', data={}).status_code, 400)
        response = self.client.post(f'/database/{DATASET}/upload', data={
            'csrf': self.csrf, 'snapshot_date': '2026-10-22', 'excel_file': (io.BytesIO(b'x' * (10 * 1024 * 1024 + 1)), 'huge.xlsx')},
            content_type='multipart/form-data')
        self.assertEqual(response.status_code, 303)
        response.request.input_stream.close()
        response.close()
        self.assertEqual(self.records(), [])
        client = create_app({**self.config, 'AUTH_REQUIRED': True}).test_client()
        for extension in ('download.xlsx', 'print.pdf'):
            self.assertEqual(client.get(f'/database/{DATASET}/{extension}').status_code, 303)
        self.assertEqual(self.client.get('/database/unknown/download.xlsx').status_code, 404)

    def test_existing_rows_survive_restart(self):
        self.upload(['Kode'], [['persisted']])
        create_app(self.config)
        self.assertEqual(self.records()[0]['values'], ['persisted'])

    def test_first_populated_sheet_and_row_limit(self):
        workbook = Workbook()
        sheet = workbook.create_sheet('Sheet kedua')
        sheet.append(['Kode'])
        sheet.append(['Sheet berisi data'])
        output = io.BytesIO()
        workbook.save(output)
        output.seek(0)
        self.upload(file=output)
        self.assertEqual(self.records()[0]['values'], ['Sheet berisi data'])
        self.upload(['Kode'], [[str(i)] for i in range(10001)])
        self.assertEqual(len(self.records()), 1)

    def test_pdf_limit_returns_message_while_excel_keeps_all_rows(self):
        self.upload(['Kode'], [[f'data-{i}'] for i in range(2001)])
        response = self.client.get(f'/database/{DATASET}/print.pdf', follow_redirects=True)
        self.assertIn('PDF maksimal 2.000 baris', response.get_data(as_text=True))
        excel = self.client.get(f'/database/{DATASET}/download.xlsx')
        workbook = load_workbook(io.BytesIO(excel.data), read_only=True)
        self.assertEqual(sum(1 for _ in workbook.active.rows), 2002)
        workbook.close()


if __name__ == '__main__':
    unittest.main()
