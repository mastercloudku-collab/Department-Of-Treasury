"""Company and employee manual worksheets use isolated temporary databases."""
import io
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from openpyxl import load_workbook
from werkzeug.security import generate_password_hash

from app import create_app
from company_directory import DIRECTORY_COLUMNS, MAX_DIRECTORY_ROWS, init_directory_tables


def directory_row(**values):
    return {'id': None, 'values': values}


class CompanyDirectoryTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.config = {
            'TESTING': True, 'SECRET_KEY': 'directory-tests', 'AUTH_REQUIRED': False,
            'DATABASE': str(Path(self.temporary.name) / 'directory.sqlite3'),
        }
        self.app = create_app(self.config)
        self.client = self.app.test_client()
        self.client.get('/company-directory/perusahaan/data')
        with self.client.session_transaction() as session:
            self.csrf = session['csrf']

    def tearDown(self):
        self.temporary.cleanup()

    def state(self, kind='perusahaan', client=None):
        response = (client or self.client).get(f'/company-directory/{kind}/data')
        self.assertEqual(response.status_code, 200, response.get_data(as_text=True))
        return response.json

    def save(self, rows, kind='perusahaan', revision=None, csrf=None):
        return self.client.post(f'/company-directory/{kind}/save', data={
            'csrf': self.csrf if csrf is None else csrf,
            'revision': self.state(kind)['revision'] if revision is None else revision,
            'rows': json.dumps(rows),
        })

    def save_ok(self, rows, kind='perusahaan', **kwargs):
        response = self.save(rows, kind, **kwargs)
        self.assertEqual(response.status_code, 200, response.get_data(as_text=True))
        self.assertEqual(response.json, self.state(kind))
        return response.json

    def test_new_sheets_are_empty_and_initialization_is_idempotent(self):
        for kind in DIRECTORY_COLUMNS:
            with self.subTest(kind=kind):
                self.assertEqual(self.state(kind), {'revision': 1, 'rows': []})
        first = self.save_ok([directory_row(nama_customer='Customer Uji')])
        reopened = create_app(self.config).test_client()
        self.assertEqual(self.state(client=reopened), first)
        self.assertEqual(self.state('karyawan', reopened), {'revision': 1, 'rows': []})

    def test_both_kinds_persist_partial_drafts_and_exact_text(self):
        company = self.save_ok([
            directory_row(group=' Grup Uji ', nama_customer='PT Contoh', alamat='Jakarta\nLantai 2'),
            directory_row(), directory_row(group='   '),
        ])
        employee = self.save_ok([
            directory_row(nama='Nama Uji', no_pegawai='000123', no_tlf='08123450000',
                          email='draft@contoh.test', status_bekerja='Aktif'),
        ], 'karyawan')
        self.assertEqual(len(company['rows']), 1)
        self.assertEqual(company['rows'][0]['values']['group'], ' Grup Uji ')
        self.assertEqual(company['rows'][0]['values']['alamat'], 'Jakarta\nLantai 2')
        self.assertEqual(company['rows'][0]['values']['nama_project'], '')
        self.assertEqual(employee['rows'][0]['values']['no_pegawai'], '000123')
        self.assertEqual(employee['rows'][0]['values']['no_tlf'], '08123450000')
        self.assertNotEqual(company['rows'][0]['id'], employee['rows'][0]['id'])
        reopened = create_app(self.config).test_client()
        self.assertEqual(self.state('perusahaan', reopened), company)
        self.assertEqual(self.state('karyawan', reopened), employee)

    def test_edit_reorder_delete_and_clear_preserve_existing_ids(self):
        for kind in DIRECTORY_COLUMNS:
            with self.subTest(kind=kind):
                field = DIRECTORY_COLUMNS[kind][0][0]
                initial = self.save_ok([
                    directory_row(**{field: 'Pertama'}), directory_row(**{field: 'Kedua'}),
                    directory_row(**{field: 'Ketiga'}),
                ], kind)
                first, second, third = initial['rows']
                third['values'][field] = 'Diubah'
                first['values'] = {}
                saved = self.save_ok([third, first, directory_row(**{field: 'Baru'})], kind)
                self.assertEqual(saved['revision'], initial['revision'] + 1)
                self.assertEqual([row['id'] for row in saved['rows'][:2]],
                                 [third['id'], first['id']])
                self.assertNotIn(second['id'], [row['id'] for row in saved['rows']])
                self.assertEqual(saved['rows'][0]['values'][field], 'Diubah')
                self.assertTrue(all(value == '' for value in saved['rows'][1]['values'].values()))
                self.assertEqual(self.save_ok([], kind)['rows'], [])

    def test_revisions_and_row_ids_are_isolated_between_sheets(self):
        company = self.save_ok([directory_row(group='Perusahaan')])
        employee = self.save_ok([directory_row(nama='Karyawan')], 'karyawan')
        company = self.save_ok(company['rows'])
        self.assertEqual(self.state('karyawan'), employee)
        response = self.save(company['rows'], 'karyawan')
        self.assertEqual(response.status_code, 400)
        self.assertIn('error', response.json)
        self.assertEqual(self.state(), company)
        self.assertEqual(self.state('karyawan'), employee)

    def test_stale_save_returns_conflict_and_preserves_current_sheet(self):
        original = self.save_ok([directory_row(group='Versi lama')])
        current = self.save_ok([directory_row(group='Versi baru')])
        response = self.save(original['rows'], revision=original['revision'])
        self.assertEqual(response.status_code, 409)
        self.assertIn('error', response.json)
        self.assertEqual(self.state(), current)

    def test_unknown_or_duplicate_row_ids_do_not_partially_edit_or_delete(self):
        original = self.save_ok([directory_row(group='Pertama'), directory_row(group='Kedua')])
        changed = json.loads(json.dumps(original['rows'][0]))
        changed['values']['group'] = 'Perubahan ditolak'
        for invalid in (
            {'id': 999999, 'values': {'group': 'ID asing'}},
            changed,
            {'id': True, 'values': {}},
            {'id': '1', 'values': {}},
            {'id': 9223372036854775808, 'values': {}},
        ):
            with self.subTest(invalid=invalid):
                response = self.save([changed, invalid])
                self.assertEqual(response.status_code, 400)
                self.assertIn('error', response.json)
                self.assertEqual(self.state(), original)

    def test_invalid_payloads_are_rejected_without_changing_sheet(self):
        original = self.save_ok([directory_row(group='Tetap')])
        invalid_rows = (
            {}, [None], [{'values': []}], [directory_row(group=None)],
            [directory_row(group=123)], [directory_row(group=True)],
            [directory_row(group='x' * 501)], [directory_row(group='bad\x00text')],
            [directory_row(group='bad\ud800text')], [directory_row(group='bad\ufffftext')],
            [directory_row(tidak_dikenal='kolom')],
            [directory_row() for _ in range(MAX_DIRECTORY_ROWS + 1)],
        )
        for index, rows in enumerate(invalid_rows):
            with self.subTest(index=index):
                response = self.save(rows)
                self.assertEqual(response.status_code, 400)
                self.assertIn('error', response.json)
                self.assertEqual(self.state(), original)
        response = self.client.post('/company-directory/perusahaan/save', data={
            'csrf': self.csrf, 'revision': original['revision'], 'rows': '[invalid',
        })
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.state(), original)

    def test_invalid_revision_is_rejected(self):
        for revision in ('', '0', '-1', '1.0', 'nan', '9' * 20):
            with self.subTest(revision=revision):
                response = self.save([], revision=revision)
                self.assertEqual(response.status_code, 400)
                self.assertIn('error', response.json)
                self.assertEqual(self.state(), {'revision': 1, 'rows': []})

    def test_row_and_cell_limits_accept_their_boundaries(self):
        saved = self.save_ok([
            directory_row(group='x' * 500) for _ in range(MAX_DIRECTORY_ROWS)
        ])
        self.assertEqual(len(saved['rows']), MAX_DIRECTORY_ROWS)
        self.assertEqual(saved['rows'][-1]['values']['group'], 'x' * 500)

    def test_excel_exports_literal_text_and_leading_zeros(self):
        self.save_ok([directory_row(
            group='=1+1', nama_customer='+SUM(A1:A2)', alamat='-12', nama='@SUM(A1:A2)',
            no_pegawai='000123', no_tlf='08123450000', email='contoh@uji.test',
        )], 'karyawan')
        response = self.client.get('/company-directory/karyawan/excel')
        self.assertEqual(response.status_code, 200)
        self.assertIn('data-karyawan.xlsx', response.headers['Content-Disposition'])
        workbook = load_workbook(io.BytesIO(response.data), data_only=False)
        try:
            sheet = workbook.active
            self.assertEqual([cell.value for cell in sheet[1]],
                             ['No.', *(label for _, label in DIRECTORY_COLUMNS['karyawan'])])
            self.assertEqual(sheet['A2'].value, 1)
            for coordinate, value in (
                ('B2', '=1+1'), ('C2', '+SUM(A1:A2)'), ('D2', '-12'),
                ('E2', '@SUM(A1:A2)'), ('F2', '000123'), ('H2', '08123450000'),
            ):
                with self.subTest(coordinate=coordinate):
                    self.assertEqual(sheet[coordinate].value, value)
                    self.assertEqual(sheet[coordinate].data_type, 's')
                    self.assertEqual(sheet[coordinate].number_format, '@')
        finally:
            workbook.close()
        empty_export = self.client.get('/company-directory/perusahaan/excel')
        self.assertEqual(empty_export.status_code, 200)

    def test_login_and_session_csrf_protect_both_sheets_and_exports(self):
        originals = {kind: self.save_ok([directory_row(**{DIRECTORY_COLUMNS[kind][0][0]: kind})], kind)
                     for kind in DIRECTORY_COLUMNS}
        for kind in DIRECTORY_COLUMNS:
            for token in ('', 'invalid'):
                with self.subTest(kind=kind, csrf=token):
                    self.assertEqual(self.save([], kind, csrf=token).status_code, 400)

        secured = create_app({**self.config, 'AUTH_REQUIRED': True})
        with closing(sqlite3.connect(self.config['DATABASE'])) as db, db:
            db.execute('INSERT INTO users(id, username, password_hash) VALUES(1, ?, ?)',
                       ('pemilik', generate_password_hash('directory-test-password')))
        anonymous = secured.test_client()
        with patch('app.new_captcha_code', return_value='ACDEFG'):
            anonymous.get('/login')
        with anonymous.session_transaction() as session:
            anonymous_csrf = session['csrf']
            challenge = session['login_captcha']['id']
        for kind in DIRECTORY_COLUMNS:
            paths = (
                ('get', f'/company-directory/{kind}/data', None),
                ('get', f'/company-directory/{kind}/excel', None),
                ('post', f'/company-directory/{kind}/save', {
                    'csrf': anonymous_csrf, 'revision': originals[kind]['revision'], 'rows': '[]',
                }),
            )
            for method, path, data in paths:
                with self.subTest(method=method, path=path):
                    response = getattr(anonymous, method)(path, data=data)
                    self.assertEqual(response.status_code, 303)
                    self.assertTrue(response.headers['Location'].endswith('/login'))
        response = anonymous.post('/login', data={
            'csrf': anonymous_csrf, 'username': 'pemilik', 'password': 'directory-test-password',
            'captcha_id': challenge, 'captcha_answer': 'ACDEFG',
        })
        self.assertEqual(response.status_code, 303)
        for kind in DIRECTORY_COLUMNS:
            self.assertEqual(self.state(kind, anonymous), originals[kind])
            response = anonymous.post(f'/company-directory/{kind}/save', data={
                'csrf': self.csrf, 'revision': originals[kind]['revision'], 'rows': '[]',
            })
            self.assertEqual(response.status_code, 400)
            self.assertEqual(self.state(kind, anonymous), originals[kind])

    def test_unknown_sheet_cannot_read_save_or_export(self):
        for suffix in ('data', 'excel'):
            self.assertEqual(self.client.get(f'/company-directory/unknown/{suffix}').status_code, 404)
        response = self.client.post('/company-directory/unknown/save', data={
            'csrf': self.csrf, 'revision': 1, 'rows': '[]',
        })
        self.assertEqual(response.status_code, 404)

    def test_bank_data_export_print_and_leading_zeros(self):
        saved = self.save_ok([directory_row(nama_perusahaan='PT Contoh', nama_bank='Bank Uji',
            no_rekening='000123456789', alamat_1='Jakarta', alamat_2='Lantai 2',
            no_tlf='02100123', email='bank@example.test')], 'bank')
        self.assertEqual(saved['rows'][0]['values']['no_rekening'], '000123456789')
        self.assertEqual(self.state()['rows'], [])
        html = self.client.get('/?page=database_bank').get_data(as_text=True)
        self.assertIn('Lembar Data Bank', html)
        self.assertIn('No. Rekening', html)
        printed = self.client.get('/company-directory/bank/print')
        self.assertEqual(printed.status_code, 200)
        self.assertIn('000123456789', printed.get_data(as_text=True))
        workbook = load_workbook(io.BytesIO(self.client.get('/company-directory/bank/excel').data))
        try:
            self.assertEqual(workbook.active.title, 'Bank')
            self.assertEqual(workbook.active['D2'].value, '000123456789')
            self.assertEqual(workbook.active.max_column, 8)
        finally:
            workbook.close()

    def test_legacy_sheet_migration_preserves_rows_ids_and_revisions(self):
        with closing(sqlite3.connect(':memory:')) as db, db:
            db.execute("CREATE TABLE company_directory_sheets (kind TEXT PRIMARY KEY CHECK(kind IN ('perusahaan', 'karyawan')), revision INTEGER NOT NULL)")
            db.execute("INSERT INTO company_directory_sheets VALUES ('perusahaan', 7)")
            db.execute('CREATE TABLE company_directory_rows (id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT REFERENCES company_directory_sheets(kind), position INTEGER NOT NULL, values_json TEXT NOT NULL)')
            db.execute("INSERT INTO company_directory_rows VALUES (42, 'perusahaan', 1, '{}')")
            init_directory_tables(db)
            init_directory_tables(db)
            self.assertEqual(db.execute("SELECT revision FROM company_directory_sheets WHERE kind='perusahaan'").fetchone()[0], 7)
            self.assertEqual(db.execute('SELECT id FROM company_directory_rows').fetchone()[0], 42)
            self.assertEqual(db.execute("SELECT revision FROM company_directory_sheets WHERE kind='bank'").fetchone()[0], 1)
            self.assertEqual(db.execute('PRAGMA foreign_key_check').fetchall(), [])

    def test_tax_sheet_keeps_identifiers_and_exports_and_prints_all_columns(self):
        values = {'nama_perusahaan': 'PT Pajak Uji', 'npwp': '0012345678901234',
                  'alamat_npwp': 'Jl. Pajak 1', 'no_nitku_idtku': '0012345678901234000001',
                  'alamat_nitku_idtku': 'Jl. Cabang 2', 'status': 'Aktif'}
        saved = self.save_ok([directory_row(**values)], 'perpajakan')
        self.assertEqual(saved['rows'][0]['values'], values)
        html = self.client.get('/?page=database_perpajakan').get_data(as_text=True)
        self.assertIn('Lembar Data Perpajakan', html)
        self.assertIn('No. NITKU / IDTKU', html)
        workbook = load_workbook(io.BytesIO(self.client.get('/company-directory/perpajakan/excel').data))
        try:
            self.assertEqual(workbook.active.title, 'Perpajakan')
            self.assertEqual(workbook.active.max_column, 7)
            self.assertEqual(workbook.active['C2'].value, values['npwp'])
            self.assertEqual(workbook.active['E2'].value, values['no_nitku_idtku'])
            self.assertEqual(workbook.active['E2'].data_type, 's')
        finally:
            workbook.close()
        printed = self.client.get('/company-directory/perpajakan/print')
        self.assertEqual(printed.status_code, 200)
        self.assertIn(values['no_nitku_idtku'], printed.get_data(as_text=True))
        self.assertEqual(self.state('bank')['rows'], [])

    def test_bank_schema_migrates_to_support_tax_sheet_without_data_loss(self):
        with closing(sqlite3.connect(':memory:')) as db, db:
            db.execute("CREATE TABLE company_directory_sheets (kind TEXT PRIMARY KEY CHECK(kind IN ('perusahaan', 'karyawan', 'bank')), revision INTEGER NOT NULL)")
            db.execute("INSERT INTO company_directory_sheets VALUES ('bank', 9)")
            db.execute('CREATE TABLE company_directory_rows (id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT REFERENCES company_directory_sheets(kind), position INTEGER NOT NULL, values_json TEXT NOT NULL)')
            db.execute('INSERT INTO company_directory_rows VALUES (77, ?, 1, ?)',
                       ('bank', json.dumps({'no_rekening': '0001234'})))
            init_directory_tables(db)
            init_directory_tables(db)
            self.assertEqual(db.execute("SELECT revision FROM company_directory_sheets WHERE kind='bank'").fetchone()[0], 9)
            self.assertEqual(db.execute('SELECT id, values_json FROM company_directory_rows').fetchone(),
                             (77, json.dumps({'no_rekening': '0001234'})))
            self.assertEqual(db.execute("SELECT revision FROM company_directory_sheets WHERE kind='perpajakan'").fetchone()[0], 1)
            self.assertEqual(db.execute('PRAGMA foreign_key_check').fetchall(), [])


if __name__ == '__main__':
    unittest.main()
