"""Document master links resolve at read, save and PDF generation time."""
import io
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from pypdf import PdfReader

from app import create_app
from billing_documents import KINDS, PRESENTATION_KINDS


class DocumentDirectoryTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.config = {
            'TESTING': True, 'AUTH_REQUIRED': False, 'SECRET_KEY': 'document-directory-test',
            'DATABASE': str(Path(self.temporary.name) / 'documents.sqlite3'),
        }
        self.app = create_app(self.config)
        self.client = self.app.test_client()
        self.client.get('/billing-documents/directory')
        with self.client.session_transaction() as session:
            self.csrf = session['csrf']

    def tearDown(self):
        self.temporary.cleanup()

    def state(self, kind='bap'):
        response = self.client.get('/billing-documents/data', query_string={'kind': kind})
        self.assertEqual(response.status_code, 200, response.data[:300])
        return response.json

    def sheet(self, kind):
        return self.client.get(f'/company-directory/{kind}/data').json

    def save_sheet(self, kind, rows):
        response = self.client.post(f'/company-directory/{kind}/save', data={
            'csrf': self.csrf, 'revision': self.sheet(kind)['revision'],
            'rows': json.dumps(rows),
        })
        self.assertEqual(response.status_code, 200, response.data[:300])
        return response.json

    def post(self, fields, kind='bap', action='save', **overrides):
        data = {'csrf': self.csrf, 'kind': kind, 'revision': self.state(kind)['revision'],
                'fields': json.dumps(fields)}
        data.update(overrides)
        return self.client.post(f'/billing-documents/{action}', data=data)

    def seed_directory(self):
        company = self.save_sheet('perusahaan', [{'id': None, 'values': {
            'group': 'WIKA GROUP', 'nama_customer': 'PT CUSTOMER MASTER',
            'alamat': 'Jalan Customer 10\nJakarta', 'nama_project': 'PROYEK MASTER',
            'alamat_project': 'Lokasi Proyek Master', 'status_project': 'Aktif',
        }}])['rows'][0]
        employees = self.save_sheet('karyawan', [
            {'id': None, 'values': {
                'group': 'SIG', 'nama_customer': 'PT SEMEN INDONESIA',
                'nama': 'PENGIRIM MASTER', 'jabatan': 'JABATAN PENGIRIM MASTER',
                'alamat': 'Jalan Perusahaan Master', 'no_tlf': '081001',
                'email': 'pengirim@example.test',
            }},
            {'id': None, 'values': {
                'group': ' wika  group ', 'nama_customer': 'pt customer master',
                'nama': 'PENERIMA MASTER', 'jabatan': 'JABATAN PENERIMA MASTER',
                'no_tlf': '081002', 'email': 'penerima@example.test',
            }},
        ])['rows']
        return company, *employees

    def fields(self, rows=None, kind='bap'):
        fields = self.state(kind)['fields']
        fields.update(nomor_surat='DOCUMENT-001', tanggal_surat='2026-10-20',
                      penerima='MANUAL CUSTOMER', pengirim='MANUAL SENDER',
                      jabatan_pengirim='MANUAL POSITION')
        if rows:
            company, sender, recipient = rows
            fields.update(selected_company_id=str(company['id']),
                          selected_sender_employee_id=str(sender['id']),
                          selected_recipient_employee_id=str(recipient['id']))
        return fields

    def seed_invoice(self):
        response = self.client.post('/po-direct-selling/save', data={
            'csrf': self.csrf,
            'revision': self.client.get('/po-direct-selling/data').json['revision'],
            'rows': json.dumps([{'id': None, 'values': {
                'soldto': '30001', 'nomor_spb_po': 'PO-MASTER-001',
                'volume_po': '100', 'harga_satuan': '100000',
            }}]),
        })
        self.assertEqual(response.status_code, 200, response.data[:300])
        response = self.client.post('/invoices/save', data={
            'csrf': self.csrf,
            'revision': self.client.get('/invoices/data').json['revision'],
            'rows': json.dumps([{'id': None, 'values': {
                'soldto': '30001', 'spb': 'PO-MASTER-001', 'invoice': 'INV-MASTER-001',
                'nomor_surat_npo': 'NPO-MASTER-001', 'quantity': '10',
            }}]),
        })
        self.assertEqual(response.status_code, 200, response.data[:300])
        return str(response.json['rows'][0]['id'])

    def pdf_text(self, response):
        self.assertEqual(response.status_code, 200, response.data[:300])
        self.assertEqual(response.mimetype, 'application/pdf')
        return ' '.join('\n'.join(page.extract_text() for page in
                                  PdfReader(io.BytesIO(response.data)).pages).split())

    def test_catalog_returns_both_sheets_and_revisions_without_inventing_rows(self):
        initial = self.client.get('/billing-documents/directory').json
        self.assertEqual(initial, {'companies': [], 'employees': [], 'banks': [], 'taxes': [],
                                   'revisions': {'perusahaan': 1, 'karyawan': 1, 'bank': 1, 'perpajakan': 1}})
        company, sender, recipient = self.seed_directory()
        catalog = self.client.get('/billing-documents/directory').json
        self.assertEqual(catalog['companies'], [company])
        self.assertEqual(catalog['employees'], [sender, recipient])
        self.assertEqual(catalog['revisions'], {'perusahaan': 2, 'karyawan': 2, 'bank': 1, 'perpajakan': 1})
        directory = self.state()['directory']
        self.assertEqual(directory['selection'], {
            'company': None, 'sender_employee': None, 'recipient_employee': None,
            'confirmation_employee': None, 'recipient_contact_employee': None})
        self.assertEqual(directory['errors'], [])
        self.assertEqual(directory['bound_fields'], [])

    def test_invoice_one_payment_uses_live_bank_and_rejects_deleted_account(self):
        rows = self.seed_directory()
        bank = self.save_sheet('bank', [{'id': None, 'values': {
            'nama_perusahaan': 'PT Pemilik Rekening', 'nama_bank': 'BANK MASTER',
            'no_rekening': '000123456789'}}])['rows'][0]
        fields = self.fields(rows)
        fields.update(selected_invoice_id=self.seed_invoice(), selected_bank_id=str(bank['id']),
                      rekening_pembayaran='NOMOR PALSU')
        self.assertEqual(self.post(fields, 'e_invoice_1').status_code, 200)
        state = self.state('e_invoice_1')
        self.assertIn('000123456789', state['resolved_fields']['rekening_pembayaran'])
        self.assertNotIn('NOMOR PALSU', state['resolved_fields']['rekening_pembayaran'])
        text = self.pdf_text(self.post(fields, 'e_invoice_1', 'pdf'))
        self.assertIn('000123456789', text)
        self.assertIn('PT Pemilik Rekening', text)
        bank['values']['no_rekening'] = '000999888777'
        self.save_sheet('bank', [bank])
        self.assertIn('000999888777', self.state('e_invoice_1')['resolved_fields']['rekening_pembayaran'])
        self.assertIn('000999888777', self.pdf_text(self.post(fields, 'e_invoice_1', 'pdf')))
        self.save_sheet('bank', [])
        self.assertEqual(self.state('e_invoice_1')['resolved_fields']['rekening_pembayaran'], '')
        self.assertEqual(self.post(fields, 'e_invoice_1', 'pdf').status_code, 400)

    def test_invoice_one_multiple_bank_accounts_are_grouped_and_saved(self):
        rows = self.seed_directory()
        banks = self.save_sheet('bank', [{'id': None, 'values': {
            'nama_perusahaan': 'PT Semen Indonesia (Persero) Tbk.',
            'nama_bank': name, 'no_rekening': number}} for name, number in (
                ('Bank Mandiri Cabang Gresik', '0001400066614000'),
                ('Bank BNI Cabang Veteran Gresik', '44536018'))])['rows']
        fields = self.fields(rows)
        fields.update(selected_invoice_id=self.seed_invoice(),
                      selected_bank_ids=json.dumps([str(bank['id']) for bank in banks]),
                      rekening_pembayaran='PALSU')
        self.assertEqual(self.post(fields, 'e_invoice_1').status_code, 200)
        state = self.state('e_invoice_1')
        expected = ('Rekening a/n. PT Semen Indonesia (Persero) Tbk.\n'
                    '- Bank Mandiri : 0001400066614000\n'
                    '- Bank BNI : 44536018')
        self.assertEqual(state['resolved_fields']['rekening_pembayaran'], expected)
        text = self.pdf_text(self.post(fields, 'e_invoice_1', 'pdf'))
        self.assertIn('0001400066614000', text)
        self.assertIn('44536018', text)
        fields['selected_bank_ids'] = '["1","1"]'
        self.assertEqual(self.post(fields, 'e_invoice_1').status_code, 400)

    def test_invoices_use_live_tax_address_from_tax_master(self):
        rows = self.seed_directory()
        rows[0]['values']['alamat_pajak'] = 'ALAMAT PERUSAHAAN SALAH'
        self.save_sheet('perusahaan', [rows[0]])
        tax = self.save_sheet('perpajakan', [{'id': None, 'values': {
            'nama_perusahaan': 'PT PERPAJAKAN', 'npwp': '000123',
            'alamat_npwp': 'ALAMAT NPWP RESMI', 'alamat_nitku_idtku': 'ALAMAT NITKU RESMI'}}])['rows'][0]
        fields = self.fields(rows)
        fields.update(selected_invoice_id=self.seed_invoice(), alamat='ALAMAT MANUAL PALSU')
        for kind in ('e_invoice_1', 'e_invoice_2'):
            for address_type, address in (('npwp', 'ALAMAT NPWP RESMI'), ('nitku', 'ALAMAT NITKU RESMI')):
                fields['selected_tax_address'] = str(tax['id']) + ':' + address_type
                self.assertEqual(self.post(fields, kind).status_code, 200)
                self.assertEqual(self.state(kind)['resolved_fields']['alamat'], address)
                text = self.pdf_text(self.post(fields, kind, 'pdf'))
                self.assertIn(address, text)
                self.assertNotIn('ALAMAT PERUSAHAAN SALAH', text)
                self.assertNotIn('ALAMAT MANUAL PALSU', text)
                self.assertEqual(self.state(kind)['resolved_fields']['penerima'], 'PT CUSTOMER MASTER')
        tax['values']['alamat_nitku_idtku'] = 'ALAMAT NITKU TERBARU'
        self.save_sheet('perpajakan', [tax])
        self.assertEqual(self.state('e_invoice_1')['resolved_fields']['alamat'], 'ALAMAT NITKU TERBARU')
        self.assertEqual(self.post(fields, 'bap').status_code, 200)
        self.assertEqual(self.state('bap')['resolved_fields']['alamat'], 'Jalan Customer 10\nJakarta')

    def test_tax_address_selection_is_independent_and_deleted_source_blocks_pdf(self):
        rows = self.seed_directory()
        tax = self.save_sheet('perpajakan', [{'id': None, 'values': {
            'nama_perusahaan': 'PT PAJAK LAIN', 'alamat_npwp': 'ALAMAT TERPISAH'}}])['rows'][0]
        fields = self.fields(rows)
        fields.update(selected_invoice_id=self.seed_invoice(), selected_tax_address=str(tax['id']) + ':npwp')
        self.assertEqual(self.post(fields, 'e_invoice_1').status_code, 200)
        self.assertEqual(self.state('e_invoice_1')['resolved_fields']['penerima'], 'PT CUSTOMER MASTER')
        self.assertEqual(self.state('e_invoice_1')['resolved_fields']['alamat'], 'ALAMAT TERPISAH')
        self.save_sheet('perpajakan', [])
        self.assertEqual(self.post(fields, 'e_invoice_1', 'pdf').status_code, 400)
        self.assertEqual(self.state('e_invoice_1')['resolved_fields']['alamat'], '')
        fields['selected_tax_address'] = '1:unknown'
        self.assertEqual(self.post(fields, 'e_invoice_1').status_code, 400)

    def test_legacy_manual_draft_keeps_text_and_adds_optional_empty_links(self):
        legacy = {'penerima': 'LEGACY CUSTOMER', 'pengirim': 'LEGACY SENDER',
                  'jabatan_pengirim': 'LEGACY POSITION', 'nomor_surat': 'LEGACY-001',
                  'tanggal_surat': '2026-10-20'}
        with closing(sqlite3.connect(self.config['DATABASE'])) as db:
            with db:
                db.execute('INSERT INTO billing_document_drafts VALUES(?,?,?)',
                           ('bap', 7, json.dumps(legacy)))
        state = self.state()
        self.assertEqual(state['revision'], 7)
        for key, value in legacy.items():
            self.assertEqual(state['resolved_fields'][key], value)
        for key in ('selected_company_id', 'selected_sender_employee_id',
                    'selected_recipient_employee_id'):
            self.assertEqual(state['fields'][key], '')
        response = self.post(state['fields'])
        self.assertEqual(response.status_code, 200, response.data[:300])
        self.assertEqual(response.json['revision'], 8)

    def test_all_eight_kinds_bind_company_and_employee_fields_and_discard_spoofed_text(self):
        rows = self.seed_directory()
        expected = {
            'penerima': 'PT CUSTOMER MASTER', 'alamat': 'Jalan Customer 10\nJakarta',
            'nama_proyek': 'PROYEK MASTER', 'alamat_proyek': 'Lokasi Proyek Master',
            'lokasi_serah_terima': 'Lokasi Proyek Master',
            'pengirim': 'PENGIRIM MASTER', 'jabatan_pengirim': 'JABATAN PENGIRIM MASTER',
            'alamat_perusahaan': 'Jalan Perusahaan Master',
            'kontak_konfirmasi': 'JABATAN PENGIRIM MASTER – PT SEMEN INDONESIA\nu.p. PENGIRIM MASTER (HP: 081001)',
            'nama_konfirmasi': 'PENGIRIM MASTER',
            'jabatan_konfirmasi': 'JABATAN PENGIRIM MASTER',
            'perusahaan_konfirmasi': 'PT SEMEN INDONESIA',
            'telepon_konfirmasi': '081001', 'email_konfirmasi': 'pengirim@example.test',
            'nama_penerima': 'PENERIMA MASTER', 'jabatan_penerima': 'JABATAN PENERIMA MASTER',
            'kontak_penerima': 'PENERIMA MASTER - 081002',
        }
        for kind in (*KINDS, *PRESENTATION_KINDS):
            with self.subTest(kind=kind):
                fields = self.fields(rows, kind)
                fields.update({field: 'FORGED MASTER VALUE' for field in expected})
                response = self.post(fields, kind)
                self.assertEqual(response.status_code, 200, response.data[:300])
                state = response.json
                current_expected = dict(expected)
                if kind in ('e_invoice_1', 'e_invoice_2'):
                    for key in ('nama_penerima', 'jabatan_penerima', 'kontak_penerima', 'alamat_perusahaan'):
                        current_expected.pop(key)
                    current_expected['alamat'] = ''  # Invoice recipient address comes from the selected tax record.
                self.assertEqual(set(state['directory']['bound_fields']), set(current_expected))
                for field, value in current_expected.items():
                    self.assertEqual(state['fields'][field], value, field)
                    self.assertEqual(state['resolved_fields'][field], value, field)
                self.assertEqual(state['directory']['selection']['sender_employee'], rows[1])

    def test_live_master_changes_update_all_states_and_pdf_without_resaving_drafts(self):
        rows = self.seed_directory()
        fields = self.fields(rows)
        fields['selected_invoice_id'] = self.seed_invoice()
        kinds = (*KINDS, *PRESENTATION_KINDS)
        for kind in kinds:
            self.assertEqual(self.post(fields, kind).status_code, 200)
        saved = {kind: self.state(kind) for kind in kinds}
        company = self.sheet('perusahaan')['rows'][0]
        company['values'].update(nama_project='PROYEK MASTER TERBARU',
                                  alamat='ALAMAT MASTER TERBARU')
        self.save_sheet('perusahaan', [company])
        employees = self.sheet('karyawan')['rows']
        employees[0]['values'].update(nama='PENGIRIM MASTER TERBARU')
        self.save_sheet('karyawan', employees)
        for kind in kinds:
            with self.subTest(kind=kind):
                current = self.state(kind)
                self.assertEqual(current['fields'], saved[kind]['fields'])
                self.assertEqual(current['revision'], saved[kind]['revision'])
                self.assertEqual(current['resolved_fields']['pengirim'], 'PENGIRIM MASTER TERBARU')
                self.assertEqual(current['resolved_fields']['nama_proyek'], 'PROYEK MASTER TERBARU')
                text = self.pdf_text(self.post(fields, kind, 'pdf'))
                self.assertIn('PENGIRIM MASTER TERBARU', text)
                self.assertIn('PT CUSTOMER MASTER', text)

    def test_deleted_company_or_employee_blanks_bound_fields_and_blocks_save_and_pdf(self):
        rows = self.seed_directory()
        fields = self.fields(rows)
        self.assertEqual(self.post(fields).status_code, 200)
        for role, sheet_kind, index, bound in (
                ('company', 'perusahaan', 0, 'penerima'),
                ('sender_employee', 'karyawan', 0, 'pengirim'),
                ('recipient_employee', 'karyawan', 1, 'nama_penerima')):
            with self.subTest(role=role):
                # Restore original row IDs after each case so every role exercises
                # the same stable saved links without changing the saved draft.
                with closing(sqlite3.connect(self.config['DATABASE'])) as db:
                    row = rows[0] if sheet_kind == 'perusahaan' else rows[index + 1]
                    original = db.execute('SELECT * FROM company_directory_rows WHERE id=?',
                                          (row['id'],)).fetchone()
                    with db:
                        db.execute('DELETE FROM company_directory_rows WHERE id=?', (row['id'],))
                broken = self.state()
                self.assertIsNone(broken['directory']['selection'][role])
                self.assertEqual(broken['resolved_fields'][bound], '')
                self.assertTrue(broken['directory']['errors'])
                for action in ('save', 'pdf'):
                    response = self.post(fields, action=action)
                    self.assertEqual(response.status_code, 400, response.data[:300])
                    self.assertIn('tidak tersedia', response.json['error'])
                with closing(sqlite3.connect(self.config['DATABASE'])) as db:
                    with db:
                        db.execute('INSERT INTO company_directory_rows VALUES(?,?,?,?)', original)

    def test_selected_ids_are_strict_and_invalid_requests_are_atomic(self):
        fields = self.fields()
        initial = self.state()
        for field in ('selected_company_id', 'selected_sender_employee_id',
                      'selected_recipient_employee_id'):
            for invalid in ('0', '-1', '01', '1.0', '1e2', '١',
                            str(2**63), True, [], {}):
                with self.subTest(field=field, invalid=invalid):
                    response = self.post(dict(fields, **{field: invalid}))
                    self.assertEqual(response.status_code, 400, response.data[:300])
                    self.assertEqual(self.state(), initial)

    def test_recipient_and_sender_may_belong_to_external_companies_and_groups(self):
        rows = self.seed_directory()
        fields = self.fields(rows)
        # Mixed case and repeated whitespace are already present in the receiver.
        self.assertEqual(self.post(fields).status_code, 200)
        for changed in ({'nama_customer': 'DIFFERENT CUSTOMER'}, {'group': 'DIFFERENT GROUP'}):
            employees = self.sheet('karyawan')['rows']
            employees[1]['values'].update(changed)
            self.save_sheet('karyawan', employees)
            current = self.state()
            self.assertFalse(current['directory']['errors'])
            self.assertEqual(current['resolved_fields']['nama_penerima'], employees[1]['values']['nama'])
            self.assertEqual(current['resolved_fields']['jabatan_penerima'], employees[1]['values']['jabatan'])
            self.assertEqual(self.post(fields).status_code, 200)
            employees[1] = rows[2]
            self.save_sheet('karyawan', employees)
        # Incomplete manually entered employee identity remains selectable.
        employees = self.sheet('karyawan')['rows']
        employees[1]['values'].update(nama_customer='', group='')
        self.save_sheet('karyawan', employees)
        self.assertEqual(self.post(fields).status_code, 200)

    def test_presentation_drafts_are_independent_and_generate_without_an_invoice(self):
        rows = self.seed_directory()
        for kind, title in PRESENTATION_KINDS.items():
            fields = self.fields(rows, kind)
            fields.update(nomor_surat='NUMBER-' + kind, nomor_skbdn='SKBDN-001',
                          nama_bank='BANK MASTER TEST', alamat_bank='Jalan Bank Uji')
            response = self.post(fields, kind)
            self.assertEqual(response.status_code, 200, response.data[:300])
            text = self.pdf_text(self.post(fields, kind, 'pdf'))
            self.assertIn('NUMBER-' + kind, text)
            self.assertIn('PT CUSTOMER MASTER', text)
            self.assertIn('BANK MASTER TEST', text)
            missing = self.post(dict(fields, selected_invoice_id='9223372036854775807'), kind)
            self.assertEqual(missing.status_code, 400)
        self.assertEqual(self.state('bap')['revision'], 1)
        for kind in PRESENTATION_KINDS:
            self.assertEqual(self.state(kind)['fields']['nomor_surat'], 'NUMBER-' + kind)

    def test_empty_authoritative_fields_cannot_be_replaced_with_manual_required_text(self):
        rows = self.seed_directory()
        fields = self.fields(rows, 'dokumen_presentasi_bank')
        employees = self.sheet('karyawan')['rows']
        employees[0]['values'].update(nama='', jabatan='')
        self.save_sheet('karyawan', employees)
        response = self.post(fields, 'dokumen_presentasi_bank', 'pdf')
        self.assertEqual(response.status_code, 400)
        self.assertIn('Nama penandatangan', response.json['error'])
        self.assertIn('Jabatan penandatangan', response.json['error'])

    def test_long_presentation_notes_paginate_without_losing_last_lines(self):
        rows = self.seed_directory()
        for kind in PRESENTATION_KINDS:
            with self.subTest(kind=kind):
                fields = self.fields(rows, kind)
                fields['catatan'] = ('Catatan pemeriksaan.\n' * 85
                                     + 'AKHIR-CATATAN-PRESENTASI-UTUH')
                response = self.post(fields, kind, 'pdf')
                self.assertEqual(response.status_code, 200, response.data[:300])
                reader = PdfReader(io.BytesIO(response.data))
                self.assertGreater(len(reader.pages), 1)
                text = '\n'.join(page.extract_text() for page in reader.pages)
                self.assertIn('AKHIR-CATATAN-PRESENTASI-UTUH', text)
                self.assertIn('PENGIRIM MASTER', text)
                for page in reader.pages:
                    self.assertIn('PT Semen Indonesia', page.extract_text())

    def test_maximum_master_cells_and_multiline_text_survive_save_roundtrip(self):
        rows = self.seed_directory()
        company = self.sheet('perusahaan')['rows'][0]
        company['values'].update(nama_customer='客' * 498 + '\n終',
                                  nama_project='P' * 498 + '\nZ',
                                  alamat_project='A' * 498 + '\nZ')
        self.save_sheet('perusahaan', [company])
        employees = self.sheet('karyawan')['rows']
        for employee in employees:
            employee['values'].update(nama='N' * 498 + '\nZ', jabatan='J' * 498 + '\nZ',
                                       no_tlf='T' * 500, email='E' * 500,
                                       nama_customer='', group='')
        self.save_sheet('karyawan', employees)
        fields = self.fields(rows)
        first = self.post(fields)
        self.assertEqual(first.status_code, 200, first.data[:300])
        self.assertGreater(len(first.json['fields']['kontak_konfirmasi']), 1500)
        self.assertIn(employees[0]['values']['jabatan'], first.json['fields']['kontak_konfirmasi'])
        self.assertIn(employees[0]['values']['no_tlf'], first.json['fields']['kontak_konfirmasi'])
        self.assertIn(employees[0]['values']['no_tlf'], first.json['fields']['kontak_penerima'])
        self.assertNotIn(employees[0]['values']['jabatan'], first.json['fields']['kontak_penerima'])
        self.assertEqual(first.json['fields']['penerima'], company['values']['nama_customer'])
        again = self.post(first.json['fields'])
        self.assertEqual(again.status_code, 200, again.data[:300])
        self.assertEqual(again.json['fields'], first.json['fields'])

    def test_new_directory_and_presentation_endpoints_keep_authentication_and_csrf(self):
        protected = create_app({**self.config, 'AUTH_REQUIRED': True}).test_client()
        for path in ('/billing-documents/directory',
                     '/billing-documents/data?kind=dokumen_presentasi_bank'):
            response = protected.get(path)
            self.assertEqual(response.status_code, 303)
            self.assertIn('/login', response.headers['Location'])
        fields = self.fields(kind='dokumen_presentasi_bank')
        before = self.state('dokumen_presentasi_bank')
        for action in ('save', 'pdf'):
            response = self.post(fields, 'dokumen_presentasi_bank', action, csrf='invalid')
            self.assertEqual(response.status_code, 400)
        self.assertEqual(self.state('dokumen_presentasi_bank'), before)
        self.assertEqual(self.client.get('/billing-documents/data?kind=unknown').status_code, 400)


if __name__ == '__main__':
    unittest.main()
