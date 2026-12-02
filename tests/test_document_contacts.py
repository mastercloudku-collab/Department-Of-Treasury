"""Reusable place lists and independent, live employee contact roles."""
import io
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from pypdf import PdfReader

from app import create_app
from document_directory import confirmation_employee_contact, recipient_employee_contact


class DocumentContactTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.config = {
            'TESTING': True, 'AUTH_REQUIRED': False, 'SECRET_KEY': 'document-contact-test',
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
            'csrf': self.csrf, 'revision': self.sheet(kind)['revision'], 'rows': json.dumps(rows),
        })
        self.assertEqual(response.status_code, 200, response.data[:300])
        return response.json['rows']

    def post(self, fields, kind='bap', action='save'):
        return self.client.post(f'/billing-documents/{action}', data={
            'csrf': self.csrf, 'kind': kind, 'revision': self.state(kind)['revision'],
            'fields': json.dumps(fields),
        })

    def seed(self):
        company = self.save_sheet('perusahaan', [{'id': None, 'values': {
            'group': 'CUSTOMER', 'nama_customer': 'PT CUSTOMER', 'alamat': 'Jakarta',
        }}])[0]
        employees = self.save_sheet('karyawan', [
            {'id': None, 'values': {
                'group': 'SIG', 'nama_customer': 'PT SEMEN INDONESIA',
                'nama': 'SIGNER UTAMA', 'jabatan': 'DIREKTUR PENANDATANGAN', 'no_tlf': '081001',
            }},
            {'id': None, 'values': {
                'group': 'CUSTOMER', 'nama_customer': 'PT CUSTOMER',
                'nama': 'SIGNER CUSTOMER', 'jabatan': 'DIREKTUR CUSTOMER', 'no_tlf': '081002',
            }},
            {'id': None, 'values': {
                'group': 'SIG', 'nama_customer': 'PT SEMEN INDONESIA',
                'nama': 'NIMAS KONFIRMASI', 'jabatan': 'Commercial Finance 2',
                'no_tlf': '081230399969', 'email': 'nimas@example.test',
            }},
            {'id': None, 'values': {
                'group': ' customer ', 'nama_customer': 'pt customer',
                'nama': 'ADMIN PENERIMA', 'jabatan': 'ADMIN TAGIHAN', 'no_tlf': '081004',
                'email': 'admin@example.test',
            }},
        ])
        fields = self.state()['fields']
        fields.update(nomor_surat='DOC-001', tanggal_surat='2026-10-20',
                      selected_company_id=str(company['id']),
                      selected_sender_employee_id=str(employees[0]['id']),
                      selected_recipient_employee_id=str(employees[1]['id']),
                      confirmation_contact_mode='employee',
                      selected_confirmation_employee_id=str(employees[2]['id']),
                      recipient_contact_mode='employee',
                      selected_recipient_contact_employee_id=str(employees[3]['id']))
        return company, employees, fields

    def seed_invoice(self):
        response = self.client.post('/po-direct-selling/save', data={
            'csrf': self.csrf,
            'revision': self.client.get('/po-direct-selling/data').json['revision'],
            'rows': json.dumps([{'id': None, 'values': {
                'soldto': '30001', 'nomor_spb_po': 'PO-CONTACT-001',
                'volume_po': '100', 'harga_satuan': '100000',
            }}]),
        })
        self.assertEqual(response.status_code, 200, response.data[:300])
        response = self.client.post('/invoices/save', data={
            'csrf': self.csrf,
            'revision': self.client.get('/invoices/data').json['revision'],
            'rows': json.dumps([{'id': None, 'values': {
                'soldto': '30001', 'spb': 'PO-CONTACT-001', 'invoice': 'INV-CONTACT-001',
                'nomor_surat_npo': 'NPO-CONTACT-001', 'quantity': '10',
            }}]),
        })
        self.assertEqual(response.status_code, 200, response.data[:300])
        return str(response.json['rows'][0]['id'])

    def test_confirmation_contact_updates_live_without_changing_either_signer(self):
        company, employees, fields = self.seed()
        fields.update(selected_invoice_id=self.seed_invoice(),
                      kontak_konfirmasi='SPOOFED CONTACT', nama_konfirmasi='SPOOFED NAME',
                      jabatan_konfirmasi='SPOOFED JOB')
        response = self.post(fields, 'surat_pengantar')
        self.assertEqual(response.status_code, 200, response.data[:300])
        saved = response.json
        self.assertEqual(saved['fields']['pengirim'], 'SIGNER UTAMA')
        self.assertEqual(saved['fields']['jabatan_pengirim'], 'DIREKTUR PENANDATANGAN')
        self.assertEqual(saved['fields']['nama_penerima'], 'SIGNER CUSTOMER')
        self.assertEqual(saved['fields']['nama_konfirmasi'], 'NIMAS KONFIRMASI')
        self.assertEqual(saved['fields']['jabatan_konfirmasi'], 'Commercial Finance 2')
        self.assertEqual(saved['fields']['kontak_konfirmasi'],
                         'Commercial Finance 2 – PT SEMEN INDONESIA\n'
                         'u.p. NIMAS KONFIRMASI (HP: 081230399969)')
        self.assertEqual(saved['fields']['email_konfirmasi'], 'nimas@example.test')
        self.assertEqual(saved['directory']['selection']['confirmation_employee'], employees[2])
        employees[2]['values'].update(nama='NIMAS TERBARU', jabatan='FINANCE TERBARU',
                                       no_tlf='081299999999')
        self.save_sheet('karyawan', employees)
        live = self.state('surat_pengantar')
        self.assertEqual(live['fields'], saved['fields'])
        self.assertEqual(live['revision'], saved['revision'])
        self.assertEqual(live['resolved_fields']['nama_konfirmasi'], 'NIMAS TERBARU')
        self.assertEqual(live['resolved_fields']['pengirim'], 'SIGNER UTAMA')
        pdf = self.post(saved['fields'], 'surat_pengantar', 'pdf')
        self.assertEqual(pdf.status_code, 200, pdf.data[:300])
        pages = PdfReader(io.BytesIO(pdf.data)).pages
        self.assertEqual(len(pages), 2)
        page_two = ' '.join(pages[1].extract_text().split())
        for value in ('NIMAS TERBARU', 'FINANCE TERBARU', '081299999999',
                      'SIGNER UTAMA', 'DIREKTUR PENANDATANGAN'):
            self.assertIn(value, page_two)
        self.assertNotIn('SPOOFED', page_two)
        self.assertNotIn('NIMAS KONFIRMASI', page_two)
        again = self.post(saved['fields'], 'surat_pengantar')
        self.assertEqual(again.status_code, 200, again.data[:300])
        self.assertEqual(again.json['fields']['nama_konfirmasi'], 'NIMAS TERBARU')

    def test_recipient_contact_is_independent_of_receiver_signer_and_renders_in_pdf(self):
        company, employees, fields = self.seed()
        fields['kontak_penerima'] = 'SPOOFED RECIPIENT CONTACT'
        saved = self.post(fields, 'dokumen_presentasi_bank')
        self.assertEqual(saved.status_code, 200, saved.data[:300])
        self.assertEqual(saved.json['fields']['nama_penerima'], 'SIGNER CUSTOMER')
        self.assertEqual(saved.json['fields']['jabatan_penerima'], 'DIREKTUR CUSTOMER')
        self.assertEqual(saved.json['fields']['kontak_penerima'],
                         'ADMIN PENERIMA - 081004')
        employees[3]['values'].update(nama='ADMIN TERBARU', jabatan='KEPALA ADMIN', no_tlf='089999')
        self.save_sheet('karyawan', employees)
        live = self.state('dokumen_presentasi_bank')
        self.assertEqual(live['resolved_fields']['kontak_penerima'],
                         'ADMIN TERBARU - 089999')
        self.assertEqual(live['resolved_fields']['nama_penerima'], 'SIGNER CUSTOMER')
        pdf = self.post(saved.json['fields'], 'dokumen_presentasi_bank', 'pdf')
        self.assertEqual(pdf.status_code, 200, pdf.data[:300])
        text = '\n'.join(page.extract_text() for page in PdfReader(io.BytesIO(pdf.data)).pages)
        self.assertIn('ADMIN TERBARU', text)
        self.assertIn('089999', text)
        self.assertNotIn('KEPALA ADMIN', text)
        self.assertIn('SIGNER CUSTOMER', text)
        self.assertIn('DIREKTUR CUSTOMER', text)
        self.assertNotIn('admin@example.test', text)

    def test_old_linked_draft_defaults_to_existing_sender_and_recipient_contacts(self):
        company, employees, fields = self.seed()
        for key in ('confirmation_contact_mode', 'recipient_contact_mode',
                    'selected_confirmation_employee_id', 'selected_recipient_contact_employee_id'):
            fields.pop(key)
        with closing(sqlite3.connect(self.config['DATABASE'])) as db:
            with db:
                db.execute('INSERT INTO billing_document_drafts VALUES(?,?,?)',
                           ('bap', 7, json.dumps(fields)))
        state = self.state()
        self.assertEqual(state['fields']['confirmation_contact_mode'], 'sender')
        self.assertEqual(state['fields']['recipient_contact_mode'], 'recipient')
        self.assertEqual(state['resolved_fields']['kontak_konfirmasi'],
                         'DIREKTUR PENANDATANGAN – PT SEMEN INDONESIA\n'
                         'u.p. SIGNER UTAMA (HP: 081001)')
        self.assertEqual(state['resolved_fields']['kontak_penerima'],
                         'SIGNER CUSTOMER - 081002')
        self.assertEqual(state['resolved_fields']['nama_konfirmasi'], 'SIGNER UTAMA')
        self.assertEqual(self.post(state['fields']).status_code, 200)

    def test_manual_contact_modes_keep_text_while_signers_stay_bound(self):
        company, employees, fields = self.seed()
        fields.update(confirmation_contact_mode='manual', selected_confirmation_employee_id='',
                      recipient_contact_mode='manual', selected_recipient_contact_employee_id='',
                      kontak_konfirmasi='MANUAL CONFIRMATION\n081123', nama_konfirmasi='MANUAL NAME',
                      kontak_penerima='MANUAL RECIPIENT')
        saved = self.post(fields)
        self.assertEqual(saved.status_code, 200, saved.data[:300])
        for key in ('kontak_konfirmasi', 'nama_konfirmasi', 'kontak_penerima'):
            self.assertEqual(saved.json['fields'][key], fields[key])
            self.assertNotIn(key, saved.json['directory']['bound_fields'])
        self.assertEqual(saved.json['fields']['pengirim'], 'SIGNER UTAMA')
        self.assertEqual(saved.json['fields']['nama_penerima'], 'SIGNER CUSTOMER')

    def test_contact_ids_and_modes_reject_incompatible_or_invalid_values_atomically(self):
        company, employees, fields = self.seed()
        initial = self.state()
        for key in ('selected_confirmation_employee_id', 'selected_recipient_contact_employee_id'):
            for invalid in ('0', '-1', '01', '1.0', '1e2', '١', str(2**63), True, [], {}):
                with self.subTest(key=key, invalid=invalid):
                    response = self.post({**fields, key: invalid})
                    self.assertEqual(response.status_code, 400, response.data[:300])
        for mode, selected, inherited in (
                ('confirmation_contact_mode', 'selected_confirmation_employee_id', 'sender'),
                ('recipient_contact_mode', 'selected_recipient_contact_employee_id', 'recipient')):
            for change in ({mode: 'unknown'}, {mode: ''}, {mode: inherited},
                           {mode: 'manual'}, {selected: ''}):
                with self.subTest(change=change):
                    self.assertEqual(self.post({**fields, **change}).status_code, 400)
        self.assertEqual(self.state(), initial)

    def test_deleted_independent_contacts_blank_only_their_fields_and_block_save_and_pdf(self):
        company, employees, fields = self.seed()
        self.assertEqual(self.post(fields).status_code, 200)
        for employee_index, role, blank_field in (
                (2, 'confirmation_employee', 'kontak_konfirmasi'),
                (3, 'recipient_contact_employee', 'kontak_penerima')):
            with self.subTest(role=role):
                with closing(sqlite3.connect(self.config['DATABASE'])) as db:
                    original = db.execute('SELECT * FROM company_directory_rows WHERE id=?',
                                          (employees[employee_index]['id'],)).fetchone()
                    with db:
                        db.execute('DELETE FROM company_directory_rows WHERE id=?',
                                   (employees[employee_index]['id'],))
                state = self.state()
                self.assertEqual(state['resolved_fields'][blank_field], '')
                self.assertIsNone(state['directory']['selection'][role])
                self.assertIn(role, state['directory']['role_errors'])
                self.assertEqual(state['resolved_fields']['pengirim'], 'SIGNER UTAMA')
                self.assertEqual(state['resolved_fields']['nama_penerima'], 'SIGNER CUSTOMER')
                if role == 'confirmation_employee':
                    for key in ('nama_konfirmasi', 'jabatan_konfirmasi', 'perusahaan_konfirmasi',
                                'telepon_konfirmasi', 'email_konfirmasi'):
                        self.assertEqual(state['resolved_fields'][key], '')
                for action in ('save', 'pdf'):
                    response = self.post(fields, action=action)
                    self.assertEqual(response.status_code, 400, response.data[:300])
                    self.assertIn('tidak tersedia', response.json['error'])
                with closing(sqlite3.connect(self.config['DATABASE'])) as db:
                    with db:
                        db.execute('INSERT INTO company_directory_rows VALUES(?,?,?,?)', original)

    def test_independent_recipient_contact_accepts_other_company_without_changing_signers(self):
        company, employees, fields = self.seed()
        kind = 'dokumen_presentasi_bank'
        self.assertEqual(self.post(fields, kind).status_code, 200)
        for change in ({'group': 'OTHER GROUP'}, {'nama_customer': 'OTHER COMPANY'},
                       {'group': 'OTHER GROUP', 'nama_customer': 'OTHER COMPANY'}):
            with self.subTest(change=change):
                changed = self.sheet('karyawan')['rows']
                changed[3]['values'].update(change)
                self.save_sheet('karyawan', changed)
                contact = ' - '.join(changed[3]['values'][key]
                                     for key in ('nama', 'no_tlf') if changed[3]['values'][key])
                state = self.state(kind)
                self.assertEqual(state['resolved_fields']['kontak_penerima'], contact)
                self.assertEqual(state['resolved_fields']['penerima'], 'PT CUSTOMER')
                self.assertEqual(state['resolved_fields']['pengirim'], 'SIGNER UTAMA')
                self.assertEqual(state['resolved_fields']['nama_penerima'], 'SIGNER CUSTOMER')
                self.assertEqual(state['resolved_fields']['jabatan_penerima'], 'DIREKTUR CUSTOMER')
                self.assertNotIn('recipient_contact_employee', state['directory']['role_errors'])
                saved = self.post(fields, kind)
                self.assertEqual(saved.status_code, 200, saved.data[:300])
                self.assertEqual(saved.json['fields']['kontak_penerima'], contact)
                self.assertEqual(saved.json['fields']['selected_company_id'], str(company['id']))
                self.assertEqual(saved.json['fields']['penerima'], 'PT CUSTOMER')
                self.assertEqual(saved.json['fields']['pengirim'], 'SIGNER UTAMA')
                self.assertEqual(saved.json['fields']['nama_penerima'], 'SIGNER CUSTOMER')
                pdf = self.post(saved.json['fields'], kind, 'pdf')
                self.assertEqual(pdf.status_code, 200, pdf.data[:300])
                text = ' '.join(' '.join(page.extract_text().split())
                                for page in PdfReader(io.BytesIO(pdf.data)).pages)
                self.assertIn(contact, text)
                self.save_sheet('karyawan', employees)

    def test_full_size_multiline_employee_cells_round_trip_with_formatted_contact(self):
        company, employees, fields = self.seed()
        for key in ('nama', 'jabatan', 'nama_customer', 'no_tlf', 'email'):
            employees[2]['values'][key] = key[0].upper() * 498 + '\nZ'
        self.save_sheet('karyawan', employees)
        first = self.post(fields)
        self.assertEqual(first.status_code, 200, first.data[:300])
        self.assertEqual(len(first.json['fields']['kontak_konfirmasi']), 2016)
        self.assertEqual(first.json['fields']['nama_konfirmasi'], employees[2]['values']['nama'])
        self.assertEqual(first.json['fields']['email_konfirmasi'], employees[2]['values']['email'])
        again = self.post(first.json['fields'])
        self.assertEqual(again.status_code, 200, again.data[:300])
        self.assertEqual(again.json['fields'], first.json['fields'])

    def test_sparse_confirmation_contacts_omit_missing_labels_and_delimiters(self):
        self.assertEqual(confirmation_employee_contact({}), '')
        self.assertEqual(confirmation_employee_contact({'nama': '  Nimas  '}), 'u.p. Nimas')
        self.assertEqual(confirmation_employee_contact({'jabatan': ' Finance ', 'no_tlf': ' 0812 '}),
                         'Finance\n(HP: 0812)')
        self.assertEqual(confirmation_employee_contact({'nama_customer': 'SIG', 'email': ' a@b.test '}),
                         'SIG')
        self.assertEqual(confirmation_employee_contact({'email': ' a@b.test '}), '')

    def test_recipient_contact_uses_only_name_and_phone_regardless_of_company(self):
        company, employees, fields = self.seed()
        for mode, index in (('recipient', 1), ('employee', 3)):
            with self.subTest(mode=mode):
                employees[index]['values']['nama_customer'] = '  '
                self.save_sheet('karyawan', employees)
                fields.update(recipient_contact_mode=mode,
                              selected_recipient_contact_employee_id=(str(employees[3]['id'])
                                                                     if mode == 'employee' else ''))
                saved = self.post(fields)
                self.assertEqual(saved.status_code, 200, saved.data[:300])
                values = employees[index]['values']
                self.assertEqual(saved.json['fields']['kontak_penerima'],
                                 f"{values['nama']} - {values['no_tlf']}")
                self.assertEqual(saved.json['fields']['nama_penerima'], 'SIGNER CUSTOMER')

    def test_full_size_recipient_fields_save_and_round_trip_without_truncation(self):
        company, employees, fields = self.seed()
        for key in ('nama', 'no_tlf'):
            employees[3]['values'][key] = key[0].upper() * 498 + '\nZ'
        self.save_sheet('karyawan', employees)
        saved = self.post(fields)
        self.assertEqual(saved.status_code, 200, saved.data[:300])
        contact = saved.json['fields']['kontak_penerima']
        self.assertEqual(len(contact), 1003)
        self.assertEqual(contact, ' - '.join(employees[3]['values'][key]
                                            for key in ('nama', 'no_tlf')))
        again = self.post(saved.json['fields'])
        self.assertEqual(again.status_code, 200, again.data[:300])
        self.assertEqual(again.json['fields']['kontak_penerima'], contact)

    def test_sparse_recipient_contacts_include_only_name_and_phone(self):
        self.assertEqual(recipient_employee_contact({}), '')
        self.assertEqual(recipient_employee_contact({'nama': '  JULIET  '}), 'JULIET')
        self.assertEqual(recipient_employee_contact({'nama': 'JULIET', 'jabatan': ' KEPALA PROYEK ',
                                                     'no_tlf': ' 0812 '}), 'JULIET - 0812')
        self.assertEqual(recipient_employee_contact({'nama_customer': 'PT CUSTOMER'}, 'PT CUSTOMER'), '')
        self.assertEqual(recipient_employee_contact({'no_tlf': ' 0813 '}), '0813')

    def test_custom_places_persist_across_app_instances_and_deduplicate_unicode_case(self):
        initial = self.client.get('/billing-documents/places').json
        self.assertIn('GRESIK', initial['places'])
        for name in ('  Kota Baru  ', 'kota baru', 'ＫＯＴＡ　ＢＡＲＵ', 'gresik'):
            response = self.client.post('/billing-documents/places', data={
                'csrf': self.csrf, 'name': name,
            })
            self.assertEqual(response.status_code, 200, response.data[:300])
            self.assertEqual(response.json['places'].count('Kota Baru'), 1)
        restarted = create_app(self.config).test_client().get('/billing-documents/places').json
        self.assertEqual(restarted['places'], [*initial['places'], 'Kota Baru'])
        with closing(sqlite3.connect(self.config['DATABASE'])) as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM company_directory_rows').fetchone()[0], 0)

    def test_places_include_legacy_draft_cities_without_case_duplicates(self):
        with closing(sqlite3.connect(self.config['DATABASE'])) as db:
            with db:
                for kind, place in (('bap', 'KOTA LAMA'), ('bastb', 'kota lama'),
                                    ('e_invoice_2', 'ＧＲＥＳＩＫ')):
                    db.execute('INSERT INTO billing_document_drafts VALUES(?,?,?)',
                               (kind, 1, json.dumps({'tempat_surat': place})))
        places = self.client.get('/billing-documents/places').json['places']
        self.assertEqual(places.count('KOTA LAMA'), 1)
        self.assertNotIn('kota lama', places)
        self.assertNotIn('ＧＲＥＳＩＫ', places)
        self.assertEqual(places.count('GRESIK'), 1)

    def test_places_validate_input_and_apply_authentication_and_csrf(self):
        before = self.client.get('/billing-documents/places').json
        for name in ('', '  ', 'X' * 201, 'GRESIK\nJAKARTA', '\nGRESIK', 'A\x00B', 'A\tB'):
            response = self.client.post('/billing-documents/places', data={
                'csrf': self.csrf, 'name': name,
            })
            self.assertEqual(response.status_code, 400, response.data[:300])
        response = self.client.post('/billing-documents/places', data={'csrf': 'bad', 'name': 'TEST'})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.client.get('/billing-documents/places').json, before)
        protected = create_app({**self.config, 'AUTH_REQUIRED': True}).test_client()
        response = protected.get('/billing-documents/places')
        self.assertEqual(response.status_code, 303)
        self.assertIn('/login', response.headers['Location'])
        with protected.session_transaction() as session:
            csrf = session['csrf']
        response = protected.post('/billing-documents/places', data={'csrf': csrf, 'name': 'TEST'})
        self.assertEqual(response.status_code, 303)
        self.assertIn('/login', response.headers['Location'])
        self.assertEqual(self.client.get('/billing-documents/places').json, before)


if __name__ == '__main__':
    unittest.main()
