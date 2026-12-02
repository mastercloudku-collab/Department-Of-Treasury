"""Billing document drafts and letters use isolated, authoritative source data."""
import io
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from decimal import Decimal
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from pypdf import PdfReader

from app import create_app


KINDS = {
    'surat_pengantar': 'Surat Pengantar',
    'e_invoice_1': 'E - Invoice ( WIJAYA KARYA BETON )',
    'e_invoice_2': 'E -  Invoice ( ADHI PERSADA BETON )',
    'bap': 'BAP (KARYA LOGISTIK NUSANTARA)',
    'bastb': 'BASTB',
    'lampiran_bastb': 'Lampiran BASTB',
}
PO_NUMBER = 'KU.08.02/WB-4B.0745/2025'
FIELD_KEYS = {
    'selected_confirmation_employee_id', 'selected_recipient_contact_employee_id',
    'confirmation_contact_mode', 'recipient_contact_mode',
    'nama_konfirmasi', 'jabatan_konfirmasi', 'perusahaan_konfirmasi',
    'telepon_konfirmasi', 'email_konfirmasi',
    'selected_company_id', 'selected_sender_employee_id', 'selected_recipient_employee_id',
    'selected_recipient_employee_ids',
    'selected_tax_company_id', 'selected_tax_address', 'selected_bank_id', 'selected_bank_ids',
    'nama_bank', 'alamat_bank', 'nomor_skbdn', 'alamat_proyek',
    'selected_invoice_id', 'selected_invoice_ids', 'pembulatan_nominal',
    'nomor_surat', 'tanggal_surat', 'periode', 'perihal',
    'penerima', 'alamat', 'kontak_penerima', 'pengirim', 'jabatan_pengirim',
    'kontak_konfirmasi', 'catatan',
    'tanggal_jatuh_tempo', 'termin_pembayaran_hari', 'termin_pembayaran_hari_manual',
    'nomor_kontrak', 'lokasi_serah_terima',
    'tanggal_serah_terima', 'nama_penerima', 'jabatan_penerima', 'judul_bap',
    'uraian_bap',
    'nama_proyek', 'rekening_pembayaran', 'alamat_perusahaan', 'tempat_surat',
    'lampiran_tambahan', 'ketentuan_surat',
}
MONEY = {
    'harga_jual': '52500000', 'dpp': '48125000', 'ppn': '5775000',
    'pph': '787500', 'nilai_piutang': '58275000',
    'tagihan_wapu': '47337500', 'tagihan_wapu_ppn': '57487500',
    'tagihan_wapu_dpp_ppn': '53112500',
}


class NavigationParser(HTMLParser):
    """Inspect sidebar links without depending on indentation or card markup."""
    def __init__(self):
        super().__init__()
        self.in_nav = False
        self.links = []
        self.groups = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == 'nav' and attrs.get('aria-label') == 'Navigasi utama':
            self.in_nav = True
        if self.in_nav and tag == 'a':
            self.links.append(attrs)
        if self.in_nav and tag == 'details':
            self.groups.append(attrs)

    def handle_endtag(self, tag):
        if tag == 'nav':
            self.in_nav = False


class BillingDocumentTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.config = {
            'TESTING': True, 'AUTH_REQUIRED': False,
            'SECRET_KEY': 'billing-documents-test',
            'DATABASE': str(Path(self.temporary.name) / 'billing.sqlite3'),
        }
        self.app = create_app(self.config)
        self.client = self.app.test_client()
        self.client.get('/')
        with self.client.session_transaction() as session:
            self.csrf = session['csrf']

    def tearDown(self):
        self.temporary.cleanup()

    def state(self, kind='surat_pengantar', client=None):
        response = (client or self.client).get('/billing-documents/data',
                                             query_string={'kind': kind})
        self.assertEqual(response.status_code, 200, response.get_data(as_text=True))
        return response.json

    def post(self, action='save', kind='surat_pengantar', fields=None,
             revision=None, **overrides):
        data = {
            'csrf': self.csrf, 'kind': kind,
            'revision': self.state(kind)['revision'] if revision is None else revision,
            'fields': json.dumps(fields if fields is not None else self.state(kind)['fields']),
        }
        data.update(overrides)
        return self.client.post(f'/billing-documents/{action}', data=data)

    def seed_invoice(self):
        response = self.client.post('/po-direct-selling/save', data={
            'csrf': self.csrf,
            'revision': self.client.get('/po-direct-selling/data').json['revision'],
            'rows': json.dumps([{'id': None, 'values': {
                'soldto': '30350', 'nomor_spb_po': PO_NUMBER, 'volume_po': '1000',
                'harga_satuan': '750000', 'jenis_material': 'SEMEN CURAH',
                'spesifikasi': 'TYPE 1',
            }}]),
        })
        self.assertEqual(response.status_code, 200, response.data[:300])
        response = self.client.post('/invoices/save', data={
            'csrf': self.csrf,
            'revision': self.client.get('/invoices/data').json['revision'],
            'rows': json.dumps([{'id': None, 'values': {
                'nomor_surat_npo': 'NPO-DOCUMENT-001', 'soldto': '30350',
                'invoice': 'INV-DOCUMENT-001', 'spb': PO_NUMBER,
                'faktur_pajak': '04002600275162045', 'bulan_release': 'Oktober 2026',
                'quantity': '70', 'harga_jual': '1', 'harga_per_ton': '1',
            }}]),
        })
        self.assertEqual(response.status_code, 200, response.data[:300])
        return response.json['rows'][0]['id']

    def letter_fields(self, invoice_id=None):
        fields = dict(self.state()['fields'])
        fields.update({
            'selected_invoice_id': str(self.seed_invoice() if invoice_id is None else invoice_id),
            'nomor_surat': 'SP-DOCUMENT-001', 'tanggal_surat': '2026-10-14',
            'periode': 'Oktober 2026',
            'perihal': 'Penyampaian Tagihan Digital (E-Invoice)',
            'penerima': 'PT PENERIMA UJI', 'alamat': 'Jalan Contoh 10\nCilegon',
            'kontak_penerima': 'Bapak Penerima', 'pengirim': 'PENGIRIM UJI',
            'jabatan_pengirim': 'SM of Commercial Finance 2',
            'kontak_konfirmasi': 'Unit Commercial Finance 2, 081234567890',
            'catatan': 'Lampiran telah diperiksa.',
            'tanggal_jatuh_tempo': '2026-11-14', 'nomor_kontrak': 'KONTRAK-UJI-001',
            'lokasi_serah_terima': 'Gudang Cilegon', 'tanggal_serah_terima': '2026-10-12',
            'nama_penerima': 'PENERIMA BARANG UJI', 'jabatan_penerima': 'Kepala Gudang',
            'judul_bap': 'BAP PENYELESAIAN PENYERAHAN',
            'uraian_bap': 'Pemeriksaan jumlah barang telah dilakukan.\nKondisi barang sesuai pesanan.',
            'nama_proyek': 'PROYEK PEMBANGUNAN UJI',
            'rekening_pembayaran': 'Bank Uji\nNomor rekening: 1234567890',
            'alamat_perusahaan': 'Jalan Perusahaan Uji 1\nJakarta',
            'tempat_surat': 'Gresik',
        })
        return fields

    def pdf(self, fields, revision=None, kind='surat_pengantar'):
        response = self.post('pdf', kind=kind, fields=fields, revision=revision)
        self.assertEqual(response.status_code, 200, response.data[:300])
        self.assertEqual(response.mimetype, 'application/pdf')
        self.assertIn('.pdf', response.headers['Content-Disposition'])
        return PdfReader(io.BytesIO(response.data))

    def invoice_three_fields(self):
        fields = self.letter_fields()
        invoice_state = self.client.get('/invoices/data').json
        invoice_state['rows'][0]['values']['tpp_fp'] = '2026-10-14'
        response = self.client.post('/invoices/save', data={
            'csrf': self.csrf, 'revision': invoice_state['revision'],
            'rows': json.dumps(invoice_state['rows'])})
        self.assertEqual(response.status_code, 200, response.data[:300])
        return fields

    def test_invoice_three_is_available_with_invoice_two_features_and_separate_draft(self):
        fields = self.invoice_three_fields()
        original_two = self.state('e_invoice_2')['fields']
        fields.update(catatan='Catatan khusus invoice tiga', pembulatan_nominal='up',
                      nomor_surat='FORGED', tanggal_surat='2000-01-01')
        result = self.post(kind='e_invoice_3', fields=fields)
        self.assertEqual(result.status_code, 200, result.data[:300])
        self.assertEqual(self.state('e_invoice_3')['fields']['catatan'], fields['catatan'])
        self.assertEqual(self.state('e_invoice_2')['fields'], original_two)
        self.assertEqual(result.json['resolved_fields']['nomor_surat'], 'INV-DOCUMENT-001')
        self.assertEqual(result.json['resolved_fields']['tanggal_surat'], '2026-10-14')
        self.assertEqual(result.json['selected_invoice']['amount_options'],
                         self.state('e_invoice_2')['selected_invoice']['amount_options'])
        html = self.client.get('/?page=e_invoice_3').get_data(as_text=True)
        self.assertIn('id="billing-ndo-select"', html)
        self.assertIn('id="billing-rounding"', html)
        self.assertIn('billing-invoice-three-paper', html)
        self.assertNotIn('billing-invoice-signature-logo', html)
        for action in ('save', 'view', 'print', 'pdf'):
            self.assertIn(f'id="billing-document-{action}"', html)
        hub = self.client.get('/?page=dokumen_tagihan').get_data(as_text=True)
        self.assertIn('page=e_invoice_3', hub)

    def test_invoice_three_combines_multiple_sources_and_deduplicates_repeated_text(self):
        self.seed_invoice()
        state = self.client.get('/invoices/data').json
        first = state['rows'][0]
        first['values']['tpp_fp'] = '2026-10-14'
        second_values = dict(first['values'], quantity='30', harga_jual='', harga_per_ton='')
        second = {'id': None, 'values': second_values}
        saved = self.client.post('/invoices/save', data={
            'csrf': self.csrf, 'revision': state['revision'],
            'rows': json.dumps([first, second]),
        })
        self.assertEqual(saved.status_code, 200, saved.data[:300])
        source_ids = [str(row['id']) for row in saved.json['rows']]
        fields = self.letter_fields(source_ids[0])
        fields['selected_invoice_ids'] = json.dumps(source_ids)
        result = self.post(kind='e_invoice_3', fields=fields)
        self.assertEqual(result.status_code, 200, result.data[:300])
        invoice = result.json['selected_invoice']
        self.assertEqual(Decimal(invoice['quantity']), Decimal('100'))
        self.assertEqual(invoice['invoice'], 'INV-DOCUMENT-001')
        self.assertEqual(invoice['nomor_surat_npo'], 'NPO-DOCUMENT-001')
        self.assertEqual(Decimal(invoice['harga_jual']), Decimal('75000000'))
        reader = self.pdf(fields, kind='e_invoice_3')
        text = reader.pages[0].extract_text()
        self.assertEqual(text.count('NPO-DOCUMENT-001'), 1)
        self.assertIn('100', text)

    def test_invoice_three_pdf_is_a4_and_has_only_header_artwork(self):
        from unittest.mock import patch
        from document_branding import draw_letterhead_logo
        fields = self.invoice_three_fields()
        with patch('invoice_three.draw_letterhead_logo', wraps=draw_letterhead_logo) as logo:
            reader = self.pdf(fields, kind='e_invoice_3')
        self.assertEqual(logo.call_count, 1)
        self.assertEqual(len(reader.pages), 1)
        self.assertAlmostEqual(float(reader.pages[0].mediabox.width), 595.2756, places=2)
        self.assertAlmostEqual(float(reader.pages[0].mediabox.height), 841.8898, places=2)
        text = reader.pages[0].extract_text()
        for value in ('INVOICE', 'DESKRIPSI', 'SATUAN', 'HARGA SATUAN', 'INV-DOCUMENT-001',
                      'PT PENERIMA UJI', 'Terbilang', 'Jatuh Tempo Pembayaran', 'PENGIRIM UJI'):
            self.assertIn(value, text)
        self.assertNotIn('meterai', text.lower())

    def test_invoice_three_rejects_missing_source_date_and_overflow(self):
        fields = self.letter_fields()
        response = self.post('pdf', kind='e_invoice_3', fields=fields)
        self.assertEqual(response.status_code, 400)
        self.assertIn('TPP/FP', response.json['error'])
        fields = self.invoice_three_fields()
        fields['catatan'] = 'catatan panjang ' * 100
        response = self.post('pdf', kind='e_invoice_3', fields=fields)
        self.assertEqual(response.status_code, 400)
        self.assertIn('E - INVOICE (KARYA LOGISTIK NUSANTARA)', response.json['error'])

    def test_six_unique_navigation_pages_preserve_parent_and_active_state(self):
        for kind in KINDS:
            with self.subTest(kind=kind):
                response = self.client.get('/', query_string={'page': kind})
                self.assertEqual(response.status_code, 200)
                html = response.get_data(as_text=True)
                self.assertIn('id="billing-document-workspace"', html)
                parser = NavigationParser()
                parser.feed(html)
                for target in KINDS:
                    matching = [link for link in parser.links if
                                parse_qs(urlparse(link.get('href', '')).query).get('page') == [target]]
                    self.assertEqual(len(matching), 1, (kind, target))
                active = [link for link in parser.links if link.get('aria-current') == 'page']
                self.assertEqual(len(active), 1)
                self.assertEqual(parse_qs(urlparse(active[0]['href']).query)['page'], [kind])
                for group in ('documents-nav', 'invoice-nav'):
                    self.assertTrue(any(group in attrs.get('class', '').split() and 'open' in attrs
                                        for attrs in parser.groups), group)

    def test_empty_document_has_no_invented_invoice_or_recipient(self):
        for kind in KINDS:
            with self.subTest(kind=kind):
                state = self.state(kind)
                self.assertEqual(state['kind'], kind)
                self.assertEqual(set(state['fields']), FIELD_KEYS)
                self.assertEqual(state['fields']['selected_invoice_id'], '')
                self.assertEqual(state['fields']['penerima'], '')
                self.assertEqual(state['fields']['pengirim'], '')
                self.assertEqual(state['invoices'], [])
                self.assertIsNone(state['selected_invoice'])

    def test_draft_save_persists_after_restart_and_is_independent_per_kind(self):
        for index, kind in enumerate(KINDS, 1):
            fields = self.state(kind)['fields']
            fields.update(nomor_surat=f'DRAFT-{index}', catatan=f'Catatan {kind}',
                          nomor_kontrak=f'KONTRAK-{index}', uraian_bap=f'Uraian {kind}')
            response = self.post(kind=kind, fields=fields)
            self.assertEqual(response.status_code, 200, response.data[:300])
            self.assertGreater(response.json['revision'], 1)
        client = create_app(self.config).test_client()
        for index, kind in enumerate(KINDS, 1):
            state = self.state(kind, client)
            self.assertEqual(state['fields']['nomor_surat'], f'DRAFT-{index}')
            self.assertEqual(state['fields']['catatan'], f'Catatan {kind}')
            self.assertEqual(state['fields']['nomor_kontrak'], f'KONTRAK-{index}')
            self.assertEqual(state['fields']['uraian_bap'], f'Uraian {kind}')

    def test_revision_conflict_protects_draft_and_pdf(self):
        fields = self.letter_fields()
        old_revision = self.state()['revision']
        response = self.post(fields=fields, revision=old_revision)
        self.assertEqual(response.status_code, 200, response.data[:300])
        saved = self.state()
        stale = dict(fields, nomor_surat='OVERWRITTEN')
        for action in ('save', 'pdf'):
            with self.subTest(action=action):
                response = self.post(action, fields=stale, revision=old_revision)
                self.assertEqual(response.status_code, 409, response.data[:300])
                self.assertEqual(self.state(), saved)

    def test_invalid_fields_are_atomic_and_all_writes_require_csrf(self):
        initial = self.state()
        for change in ({'tanggal_surat': '2026-02-30'},
                       {'tanggal_jatuh_tempo': '2026-13-01'},
                       {'tanggal_surat': '9999-12-31', 'termin_pembayaran_hari': '30'},
                       {'tanggal_serah_terima': '2026-02-30'},
                       {'selected_invoice_id': 'not-an-id'},
                       {'penerima': ['invalid']}, {'catatan': 'x' * 100000},
                       {'lampiran_tambahan': '\n'.join(f'Lampiran {i}' for i in range(6))},
                       {'lampiran_tambahan': 'x' * 201}):
            fields = dict(initial['fields'], **change)
            with self.subTest(change=list(change)):
                response = self.post(fields=fields)
                self.assertEqual(response.status_code, 400, response.data[:300])
                self.assertEqual(self.state(), initial)
        for action in ('save', 'pdf'):
            response = self.post(action, fields=initial['fields'], csrf='invalid')
            self.assertEqual(response.status_code, 400)
        for payload in ('[]', 'null', '{broken'):
            response = self.client.post('/billing-documents/save', data={
                'csrf': self.csrf, 'kind': 'surat_pengantar',
                'revision': initial['revision'], 'fields': payload,
            })
            self.assertEqual(response.status_code, 400)

    def test_unknown_kind_is_rejected_instead_of_writing_other_documents(self):
        initial = self.state()
        self.assertIn(self.client.get('/billing-documents/data?kind=unknown').status_code,
                      (400, 404))
        for action in ('save', 'pdf'):
            response = self.client.post('/billing-documents/' + action, data={
                'csrf': self.csrf, 'kind': 'unknown', 'revision': initial['revision'],
                'fields': json.dumps(initial['fields']),
            })
            self.assertIn(response.status_code, (400, 404))
        self.assertEqual(self.state(), initial)

    def test_selected_invoice_and_pdf_use_authoritative_values(self):
        fields = self.letter_fields()
        source_before = self.client.get('/invoices/data').json
        po_before = self.client.get('/po-direct-selling/data').json
        forged = dict(fields, harga_jual='999999999', nilai_piutang='999999999', quantity='999')
        self.assertEqual(self.post(fields=forged).status_code, 400)
        response = self.post(fields=fields)
        self.assertEqual(response.status_code, 200, response.data[:300])
        selected = response.json['selected_invoice']
        self.assertEqual(selected['invoice'], 'INV-DOCUMENT-001')
        self.assertEqual(selected['spb'], PO_NUMBER)
        self.assertEqual(Decimal(selected['quantity']), Decimal('70'))
        self.assertEqual(Decimal(selected['harga_jual']), Decimal('52500000'))
        self.assertEqual(Decimal(selected['nilai_piutang']), Decimal('58275000'))
        reader = self.pdf(response.json['fields'])
        text = '\n'.join(page.extract_text() for page in reader.pages)
        for value in ('INV-DOCUMENT-001', PO_NUMBER, 'NPO-DOCUMENT-001',
                      'PT PENERIMA UJI', 'PENGIRIM UJI', '58.275.000'):
            self.assertIn(value, text)
        self.assertNotIn('999.999.999', text)
        self.assertNotIn('018/INV/WITON', text)
        self.assertEqual(self.client.get('/invoices/data').json, source_before)
        self.assertEqual(self.client.get('/po-direct-selling/data').json, po_before)

    def test_two_a4_letter_pages_include_confirmation_and_entered_details(self):
        fields = self.letter_fields()
        reader = self.pdf(fields)
        self.assertEqual(len(reader.pages), 2)
        for page in reader.pages:
            self.assertAlmostEqual(float(page.mediabox.width), 595.276, places=2)
            self.assertAlmostEqual(float(page.mediabox.height), 841.890, places=2)
            footer = ' '.join(page.extract_text().split())
            for text in ('PT Semen Indonesia (Persero) Tbk.', 'South Quarter Tower A',
                         'Jakarta Selatan 12430', '+62 21 5261174-5',
                         '+62 21 5261176', 'www.sig.id'):
                self.assertIn(text, footer)
        first, second = (page.extract_text() for page in reader.pages)
        self.assertIn('Dokumen Tagihan', first)
        self.assertIn('Batas Waktu Konfirmasi', second)
        self.assertIn('15 (lima belas) hari kalender', second)
        self.assertIn('PENGIRIM UJI', second)
        self.assertIn('SM of Commercial Finance 2', second)
        self.assertIn('081234567890', second)

    def test_additional_cover_terms_are_saved_and_rendered_in_pdf(self):
        fields = self.letter_fields()
        fields['ketentuan_surat'] = json.dumps([
            {'judul': 'Transformasi Digital', 'isi': 'Isi yang sudah diedit.'},
            {'judul': 'Dokumen Pendukung', 'isi': 'Lampirkan dokumen pendukung sesuai kebutuhan.'},
            {'judul': 'Konfirmasi Tambahan', 'isi': 'Hubungi petugas apabila terdapat perbedaan data.'},
        ])
        saved = self.post(fields=fields)
        self.assertEqual(saved.status_code, 200, saved.data[:300])
        terms = json.loads(saved.json['fields']['ketentuan_surat'])
        self.assertEqual([term['judul'] for term in terms],
                         ['Transformasi Digital', 'Dokumen Pendukung', 'Konfirmasi Tambahan'])
        first = ' '.join(self.pdf(saved.json['fields']).pages[0].extract_text().split())
        self.assertIn('1. Transformasi Digital', first)
        self.assertIn('2. Dokumen Pendukung', first)
        self.assertIn('3. Konfirmasi Tambahan', first)
        self.assertNotIn('Keabsahan Verifikasi', first)
        self.assertIn('Hubungi petugas apabila terdapat perbedaan data.', first)

    def test_empty_saved_cover_terms_restore_original_four_rows(self):
        fields = self.letter_fields()
        fields['ketentuan_surat'] = '[]'
        saved = self.post(fields=fields)
        self.assertEqual(saved.status_code, 200, saved.data[:300])
        restored = self.state()['fields']['ketentuan_surat']
        terms = json.loads(restored)
        self.assertEqual([term['judul'] for term in terms], [
            'Transformasi Digital', 'Keabsahan Verifikasi & E-Sign',
            'Bukti Potong PPh', 'Validasi Dokumen'])

    def test_cover_matches_project_intro_and_three_source_backed_bullet_rows(self):
        fields = self.letter_fields()
        reader = self.pdf(fields)
        first = ' '.join(reader.pages[0].extract_text().split())
        selected = self.post(fields=fields).json['selected_invoice']
        self.assertIn('dokumen tagihan Pengadaan Semen PROYEK PEMBANGUNAN UJI '
                      '( Soldto: 30350) dengan rincian sebagai berikut:', first)
        self.assertIn('Invoice No. INV-DOCUMENT-001', first)
        self.assertIn('Rp. 58.275.000,00 ( ' + selected['cover_terbilang'] + ')', first)
        self.assertIn('Nilai sudah termasuk PPN 12%.', first)
        self.assertEqual(first.count('•'), 3)
        self.assertNotIn('Quantity', first)
        self.assertNotIn('Nilai Tagihan (SAP)', first)
        self.assertNotIn('PPN: ', first)
        self.assertNotIn('CHANDRA ASRI', first)
        self.assertNotIn('30520', first)

    def test_cover_without_project_uses_available_source_without_sample_project(self):
        fields = self.letter_fields()
        fields['nama_proyek'] = ''
        first = ' '.join(self.pdf(fields).pages[0].extract_text().split())
        self.assertIn('dokumen tagihan Pengadaan Semen ( Soldto: 30350) '
                      'dengan rincian sebagai berikut:', first)
        self.assertNotIn('PROYEK', first)

    def test_cover_shows_project_period_without_company_heading_and_prints_manual_attachments(self):
        from billing_documents import wrap_cover_address
        fields = self.letter_fields()
        address = ('Mobile Concrete Service I, Jl. Surya Madya III, Kav I-34 '
                   'Kawasan Industri Surya Cipta Karawang Timur 41363')
        fields.update(penerima='PT. WIJAYA KARYA BETON', nama_proyek='PROYEK CHANDRA ASRI (CILEGON)',
                      alamat=address, lampiran_tambahan='Sertifikat barang tambahan\nBerita acara manual')
        address_lines = wrap_cover_address(address).splitlines()
        self.assertEqual(address_lines, [
            'Mobile Concrete Service I,',
            'Jl. Surya Madya III, Kav I-34',
            'Kawasan Industri Surya Cipta Karawang Timur 41363',
        ])
        first = ' '.join(self.pdf(fields).pages[0].extract_text().split())
        self.assertIn('PROYEK CHANDRA ASRI (CILEGON) - Periode Oktober 2026', first)
        self.assertNotIn('PT. WIJAYA KARYA BETON (PROYEK', first)
        self.assertIn('PT. WIJAYA KARYA BETON', first)
        self.assertIn('Sertifikat barang tambahan', first)
        self.assertIn('Berita acara manual', first)
        for line in address_lines:
            self.assertIn(line, first)

    def test_cover_preserves_fractional_rupiah_and_its_source_words(self):
        fields = self.letter_fields()
        po = self.client.get('/po-direct-selling/data').json
        po['rows'][0]['values']['harga_satuan'] = '0.123456'
        response = self.client.post('/po-direct-selling/save', data={
            'csrf': self.csrf, 'revision': po['revision'], 'rows': json.dumps(po['rows']),
        })
        self.assertEqual(response.status_code, 200, response.data[:300])
        selected = self.post(fields=fields).json['selected_invoice']
        self.assertEqual(Decimal(selected['nilai_piutang']), Decimal('9.59'))
        first = ' '.join(self.pdf(fields).pages[0].extract_text().split())
        self.assertIn('Rp. 10,00 ( Sepuluh Rupiah)', first)

    def test_cover_amount_rounds_to_nearest_whole_rupiah(self):
        from billing_documents import cover_amount, terbilang_rupiah, whole_rupiah
        cases = {
            '0': 'Rp. 0,00', '58275000': 'Rp. 58.275.000,00',
            '58275000.00': 'Rp. 58.275.000,00', '58275000.50': 'Rp. 58.275.001,00',
            '58275000.49': 'Rp. 58.275.000,00', '9.595': 'Rp. 10,00',
            '160083.92': 'Rp. 160.084,00',
        }
        for value, expected in cases.items():
            with self.subTest(value=value):
                self.assertEqual(cover_amount(value), expected)
        self.assertEqual(
            terbilang_rupiah(whole_rupiah('160083.92'), include_sen=False),
            'Seratus Enam Puluh Ribu Delapan Puluh Empat Rupiah')

    def test_cover_rejects_oversized_text_before_clipping_content(self):
        fields = self.letter_fields()
        fields['alamat'] = ('Alamat penerima panjang\n' * 60)[:1490]
        response = self.post('pdf', fields=fields)
        self.assertEqual(response.status_code, 400, response.data[:300])
        self.assertIn('terlalu panjang', response.json['error'])

    def test_source_price_edit_reprices_letter_without_editing_saved_draft(self):
        fields = self.letter_fields()
        self.assertEqual(self.post(fields=fields).status_code, 200)
        draft = self.state()
        po = self.client.get('/po-direct-selling/data').json
        po['rows'][0]['values']['harga_satuan'] = '800000'
        response = self.client.post('/po-direct-selling/save', data={
            'csrf': self.csrf, 'revision': po['revision'], 'rows': json.dumps(po['rows']),
        })
        self.assertEqual(response.status_code, 200, response.data[:300])
        updated = self.state()
        self.assertEqual(updated['revision'], draft['revision'])
        self.assertEqual(updated['fields'], draft['fields'])
        self.assertEqual(Decimal(updated['selected_invoice']['harga_jual']), Decimal('56000000'))
        text = '\n'.join(page.extract_text() for page in self.pdf(fields).pages)
        self.assertIn('62.160.000', text)
        self.assertNotIn('58.275.000', text)

    def test_missing_and_deleted_invoice_selection_cannot_create_letter(self):
        fields = self.letter_fields()
        response = self.post(fields=fields)
        self.assertEqual(response.status_code, 200, response.data[:300])
        missing = dict(fields, selected_invoice_id='999999999')
        self.assertEqual(self.post(fields=missing).status_code, 400)
        invoices = self.client.get('/invoices/data').json
        response = self.client.post('/invoices/save', data={
            'csrf': self.csrf, 'revision': invoices['revision'], 'rows': '[]',
        })
        self.assertEqual(response.status_code, 200, response.data[:300])
        self.assertIsNone(self.state()['selected_invoice'])
        self.assertEqual(self.post('pdf', fields=fields).status_code, 400)
        self.assertEqual(self.post(fields=fields).status_code, 400)

    def test_pdf_requires_letter_details_and_ready_source_without_affecting_draft(self):
        fields = self.letter_fields()
        initial = self.state()
        for field in ('selected_invoice_id', 'tanggal_surat',
                      'penerima', 'pengirim', 'jabatan_pengirim'):
            with self.subTest(field=field):
                self.assertEqual(self.post('pdf', fields=dict(fields, **{field: ''})).status_code, 400)
                self.assertEqual(self.state(), initial)

    def test_unmatched_or_zero_quantity_invoice_cannot_generate_letter(self):
        fields = self.letter_fields()
        for quantity, number in (('70', 'PO-UNAVAILABLE'), ('0', PO_NUMBER)):
            with self.subTest(quantity=quantity, number=number):
                invoices = self.client.get('/invoices/data').json
                invoices['rows'][0]['values'].update(quantity=quantity, spb=number)
                response = self.client.post('/invoices/save', data={
                    'csrf': self.csrf, 'revision': invoices['revision'],
                    'rows': json.dumps(invoices['rows']),
                })
                self.assertEqual(response.status_code, 200, response.data[:300])
                # The source still exists, so drafts remain saveable for later completion.
                self.assertEqual(self.post(fields=fields).status_code, 200)
                for kind in KINDS:
                    self.assertEqual(self.post('pdf', kind=kind, fields=fields).status_code, 400)

    def test_all_five_templates_generate_distinct_a4_documents_from_same_source(self):
        fields = self.letter_fields()
        invoice_before = self.client.get('/invoices/data').json
        po_before = self.client.get('/po-direct-selling/data').json
        titles = {
            'e_invoice_1': 'INVOICE', 'e_invoice_2': 'E-INVOICE 2',
            'bap': fields['judul_bap'],
            'bastb': 'BERITA ACARA SERAH TERIMA BARANG',
            'lampiran_bastb': 'LAMPIRAN BASTB',
        }
        texts = {}
        for kind, title in titles.items():
            with self.subTest(kind=kind):
                draft_before = self.state(kind)
                response = self.post('save', kind=kind, fields=fields)
                self.assertEqual(response.status_code, 200, response.data[:300])
                selected = response.json['selected_invoice']
                for key, expected in MONEY.items():
                    self.assertEqual(Decimal(selected[key]), Decimal(expected), key)
                self.assertEqual(Decimal(selected['harga_per_ton']), Decimal('750000'))
                saved = self.state(kind)
                reader = self.pdf(fields, kind=kind)
                self.assertGreaterEqual(len(reader.pages), 1)
                for page in reader.pages:
                    self.assertAlmostEqual(float(page.mediabox.width), 595.276, places=2)
                    self.assertAlmostEqual(float(page.mediabox.height), 841.890, places=2)
                text = ' '.join('\n'.join(page.extract_text() for page in reader.pages).split())
                for value in (title, 'INV-DOCUMENT-001', PO_NUMBER,
                              'PT PENERIMA UJI', 'PENGIRIM UJI', '58.275.000'):
                    self.assertIn(value, text)
                texts[kind] = text
                self.assertEqual(self.state(kind), saved)
                self.assertGreater(saved['revision'], draft_before['revision'])
                if kind in ('e_invoice_1', 'lampiran_bastb'):
                    self.assertEqual(len(reader.pages), 1, 'Ordinary details and signatures should fit together.')
        self.assertEqual(len(set(texts.values())), len(titles))
        self.assertEqual(self.client.get('/invoices/data').json, invoice_before)
        self.assertEqual(self.client.get('/po-direct-selling/data').json, po_before)

    def test_pdf_numbers_required_by_kind_and_invoice_fallback(self):
        fields = self.letter_fields()
        fields['nomor_surat'] = ''
        for kind in KINDS:
            with self.subTest(kind=kind):
                if kind in ('surat_pengantar', 'e_invoice_1', 'e_invoice_2'):
                    text = '\n'.join(page.extract_text() for page in self.pdf(fields, kind=kind).pages)
                    self.assertIn('INV-DOCUMENT-001', text)
                else:
                    self.assertEqual(self.post('pdf', kind=kind, fields=fields).status_code, 400)
        fields['nomor_surat'] = 'DOCUMENT-001'
        for kind in KINDS:
            for required in ('selected_invoice_id', 'tanggal_surat', 'penerima',
                             'pengirim', 'jabatan_pengirim'):
                with self.subTest(kind=kind, required=required):
                    response = self.post('pdf', kind=kind,
                                         fields=dict(fields, **{required: ''}))
                    self.assertEqual(response.status_code, 400, response.data[:300])

    def test_all_new_templates_follow_source_price_changes_and_reject_money_overrides(self):
        fields = self.letter_fields()
        for kind in KINDS:
            self.assertEqual(self.post(kind=kind, fields=fields).status_code, 200)
        drafts = {kind: self.state(kind) for kind in KINDS}
        po = self.client.get('/po-direct-selling/data').json
        po['rows'][0]['values']['harga_satuan'] = '800000'
        response = self.client.post('/po-direct-selling/save', data={
            'csrf': self.csrf, 'revision': po['revision'], 'rows': json.dumps(po['rows']),
        })
        self.assertEqual(response.status_code, 200, response.data[:300])
        for kind in KINDS:
            with self.subTest(kind=kind):
                updated = self.state(kind)
                self.assertEqual(updated['fields'], drafts[kind]['fields'])
                self.assertEqual(updated['revision'], drafts[kind]['revision'])
                self.assertEqual(Decimal(updated['selected_invoice']['harga_jual']), Decimal('56000000'))
                self.assertEqual(Decimal(updated['selected_invoice']['nilai_piutang']), Decimal('62160000'))
                forged = dict(fields, dpp='999999999', nilai_piutang='999999999')
                self.assertEqual(self.post('pdf', kind=kind, fields=forged).status_code, 400)
                reader = self.pdf(fields, kind=kind)
                text = '\n'.join(page.extract_text() for page in reader.pages)
                self.assertIn('62.160.000', text)
                self.assertNotIn('52.500.000', text)
                self.assertNotIn('58.275.000', text)

    def test_receiver_details_and_multiline_bap_are_preserved_in_generated_pdfs(self):
        fields = self.letter_fields()
        for kind in ('bap', 'bastb', 'lampiran_bastb'):
            with self.subTest(kind=kind):
                text = ' '.join('\n'.join(page.extract_text() for page in self.pdf(fields, kind=kind).pages).split())
                for value in ('PENERIMA BARANG UJI', 'Kepala Gudang'):
                    self.assertIn(value, text)
        text = '\n'.join(page.extract_text() for page in self.pdf(fields, kind='bap').pages)
        self.assertIn('Pemeriksaan jumlah barang telah dilakukan.', text)
        self.assertIn('Kondisi barang sesuai pesanan.', text)

    def test_long_bap_paginates_and_keeps_last_lines_with_repeated_company_footer(self):
        fields = self.letter_fields()
        fields['uraian_bap'] = ('Pemeriksaan barang sesuai kontrak. ' * 65)[:1950] + '\nAKHIR-URAIAN-UTUH'
        fields['catatan'] = ('Catatan pemeriksaan barang dan penerimaan. ' * 60)[:1950] + '\nAKHIR-CATATAN-UTUH'
        reader = self.pdf(fields, kind='bap')
        self.assertGreaterEqual(len(reader.pages), 2)
        text = '\n'.join(page.extract_text() for page in reader.pages)
        self.assertIn('AKHIR-URAIAN-UTUH', text)
        self.assertIn('AKHIR-CATATAN-UTUH', text)
        for page in reader.pages:
            self.assertIn('PT Semen Indonesia', page.extract_text())

    def test_legacy_draft_gets_new_defaults_and_remains_editable_after_restart(self):
        fields = self.letter_fields()
        old_keys = {'selected_invoice_id', 'nomor_surat', 'tanggal_surat', 'periode',
                    'perihal', 'penerima', 'alamat', 'kontak_penerima', 'pengirim',
                    'jabatan_pengirim', 'kontak_konfirmasi', 'catatan'}
        legacy = {key: value for key, value in fields.items() if key in old_keys}
        with closing(sqlite3.connect(self.config['DATABASE'])) as db:
            with db:
                db.execute('INSERT INTO billing_document_drafts(kind,revision,fields_json) VALUES(?,?,?)',
                           ('bap', 7, json.dumps(legacy)))
        client = create_app(self.config).test_client()
        current = self.state('bap', client)
        self.assertEqual(current['revision'], 7)
        self.assertEqual(set(current['fields']), FIELD_KEYS)
        for key, value in legacy.items():
            self.assertEqual(current['fields'][key], value)
        self.assertEqual(current['fields']['judul_bap'], 'BAP')
        response = self.post(kind='bap', fields=current['fields'], revision=7)
        self.assertEqual(response.status_code, 200, response.data[:300])
        self.assertEqual(response.json['revision'], 8)
        self.pdf(response.json['fields'], kind='bap')

    def test_long_source_cells_flow_or_return_clear_validation_error(self):
        fields = self.letter_fields()
        invoices = self.client.get('/invoices/data').json
        invoices['rows'][0]['values']['invoice'] = 'I' * 460 + 'INVOICE-END'
        response = self.client.post('/invoices/save', data={
            'csrf': self.csrf, 'revision': invoices['revision'],
            'rows': json.dumps(invoices['rows']),
        })
        self.assertEqual(response.status_code, 200, response.data[:300])
        po = self.client.get('/po-direct-selling/data').json
        po['rows'][0]['values'].update(jenis_material='M' * 460 + 'MATERIAL-END',
                                      spesifikasi='S' * 460 + 'SPEC-END')
        response = self.client.post('/po-direct-selling/save', data={
            'csrf': self.csrf, 'revision': po['revision'], 'rows': json.dumps(po['rows']),
        })
        self.assertEqual(response.status_code, 200, response.data[:300])
        response = self.post('pdf', kind='lampiran_bastb', fields=fields)
        self.assertIn(response.status_code, (200, 400), response.data[:300])
        if response.status_code == 200:
            reader = PdfReader(io.BytesIO(response.data))
            # Long unbroken references may wrap inside a word in narrow table cells.
            text = ''.join(''.join(page.extract_text() for page in reader.pages).split())
            for marker in ('INVOICE-END', 'MATERIAL-END', 'SPEC-END'):
                self.assertIn(marker, text)
        else:
            self.assertTrue(response.json['error'])

    def test_invoice_pdfs_preserve_six_decimal_source_unit_price_and_round_totals(self):
        fields = self.letter_fields()
        po = self.client.get('/po-direct-selling/data').json
        po['rows'][0]['values']['harga_satuan'] = '0.123456'
        response = self.client.post('/po-direct-selling/save', data={
            'csrf': self.csrf, 'revision': po['revision'], 'rows': json.dumps(po['rows']),
        })
        self.assertEqual(response.status_code, 200, response.data[:300])
        expected = {
            'harga_jual': '8.64', 'dpp': '7.92', 'ppn': '0.95', 'pph': '0.13',
            'nilai_piutang': '9.59', 'tagihan_wapu': '7.79', 'tagihan_wapu_ppn': '8.74',
        }
        for kind in ('e_invoice_1', 'e_invoice_2'):
            with self.subTest(kind=kind):
                saved = self.post(kind=kind, fields=fields)
                self.assertEqual(saved.status_code, 200, saved.data[:300])
                selected = saved.json['selected_invoice']
                self.assertEqual(Decimal(selected['harga_per_ton']), Decimal('0.123456'))
                for key, amount in expected.items():
                    self.assertEqual(Decimal(selected[key]), Decimal(amount), key)
                text = ' '.join('\n'.join(page.extract_text() for page in self.pdf(fields, kind=kind).pages).split())
                if kind == 'e_invoice_2':
                    self.assertIn('0,123456', text)
                amounts = ['8,64', '7,92', '0,95', '9,59']
                if kind == 'e_invoice_2':
                    amounts.append('0,13')
                for amount in amounts:
                    self.assertIn(amount, text)

    def test_cover_and_invoices_resolve_number_period_and_words_from_selected_source(self):
        fields = self.letter_fields()
        fields.update(nomor_surat='FORGED-DOCUMENT-NUMBER', periode='FORGED-PERIOD')
        words = 'Lima Puluh Delapan Juta Dua Ratus Tujuh Puluh Lima Ribu Rupiah Nol Sen'
        for kind in ('surat_pengantar', 'e_invoice_1', 'e_invoice_2'):
            with self.subTest(kind=kind):
                response = self.post(kind=kind, fields=fields)
                self.assertEqual(response.status_code, 200, response.data[:300])
                state = response.json
                self.assertEqual(state['fields']['nomor_surat'], 'FORGED-DOCUMENT-NUMBER')
                self.assertEqual(state['fields']['periode'], 'FORGED-PERIOD')
                self.assertEqual(state['resolved_fields']['nomor_surat'],
                                 'NPO-DOCUMENT-001' if kind == 'surat_pengantar' else 'INV-DOCUMENT-001')
                self.assertEqual(state['resolved_fields']['periode'], 'Oktober 2026')
                self.assertEqual(state['terbilang'], words)
                self.assertEqual(state['selected_invoice']['terbilang'], words)
                self.assertEqual(state['invoices'][0]['terbilang'], words)
                text = ' '.join('\n'.join(page.extract_text() for page in self.pdf(fields, kind=kind).pages).split())
                self.assertNotIn('FORGED-DOCUMENT-NUMBER', text)
                self.assertNotIn('FORGED-PERIOD', text)
                self.assertIn('Oktober 2026', text)
                self.assertIn('NPO-DOCUMENT-001' if kind == 'surat_pengantar' else 'INV-DOCUMENT-001', text)
                self.assertEqual(self.post('pdf', kind=kind,
                                           fields=dict(fields, terbilang='FORGED-WORDS')).status_code, 400)

    def test_edits_in_input_tagihan_update_all_three_documents_without_saving_drafts(self):
        fields = self.letter_fields()
        kinds = ('surat_pengantar', 'e_invoice_1', 'e_invoice_2')
        for kind in kinds:
            self.assertEqual(self.post(kind=kind, fields=fields).status_code, 200)
        drafts = {kind: self.state(kind) for kind in kinds}
        invoices = self.client.get('/invoices/data').json
        invoices['rows'][0]['values'].update(nomor_surat_npo='NPO-UPDATED-002',
                                           invoice='INV-UPDATED-002', bulan_release='November 2026',
                                           faktur_pajak='FAKTUR-UPDATED-002', quantity='35')
        response = self.client.post('/invoices/save', data={
            'csrf': self.csrf, 'revision': invoices['revision'], 'rows': json.dumps(invoices['rows']),
        })
        self.assertEqual(response.status_code, 200, response.data[:300])
        for kind in kinds:
            with self.subTest(kind=kind):
                updated = self.state(kind)
                self.assertEqual(updated['fields'], drafts[kind]['fields'])
                self.assertEqual(updated['revision'], drafts[kind]['revision'])
                self.assertEqual(updated['resolved_fields']['periode'], 'November 2026')
                expected_number = 'NPO-UPDATED-002' if kind == 'surat_pengantar' else 'INV-UPDATED-002'
                self.assertEqual(updated['resolved_fields']['nomor_surat'], expected_number)
                self.assertEqual(Decimal(updated['selected_invoice']['nilai_piutang']), Decimal('29137500'))
                text = ' '.join('\n'.join(page.extract_text() for page in self.pdf(fields, kind=kind).pages).split())
                self.assertIn(expected_number, text)
                self.assertIn('INV-UPDATED-002', text)
                self.assertIn('November 2026', text)
                self.assertIn('29.137.500', text)
                self.assertNotIn('INV-DOCUMENT-001', text)
                self.assertNotIn('58.275.000', text)

    def test_required_source_numbers_never_fall_back_to_manual_fields(self):
        fields = self.letter_fields()
        invoices = self.client.get('/invoices/data').json
        invoices['rows'][0]['values'].update(nomor_surat_npo='', bulan_release='')
        response = self.client.post('/invoices/save', data={
            'csrf': self.csrf, 'revision': invoices['revision'], 'rows': json.dumps(invoices['rows']),
        })
        self.assertEqual(response.status_code, 200, response.data[:300])
        state = self.post(kind='surat_pengantar', fields=fields).json
        self.assertEqual(state['resolved_fields']['nomor_surat'], '')
        self.assertEqual(state['resolved_fields']['periode'], '')
        response = self.post('pdf', fields=fields)
        self.assertEqual(response.status_code, 400)
        self.assertIn('Input Data Tagihan', response.json['error'])
        invoices = self.client.get('/invoices/data').json
        invoices['rows'][0]['values']['invoice'] = ''
        response = self.client.post('/invoices/save', data={
            'csrf': self.csrf, 'revision': invoices['revision'], 'rows': json.dumps(invoices['rows']),
        })
        self.assertEqual(response.status_code, 200, response.data[:300])
        for kind in ('e_invoice_1', 'e_invoice_2'):
            with self.subTest(kind=kind):
                state = self.post(kind=kind, fields=fields).json
                self.assertEqual(state['resolved_fields']['nomor_surat'], '')
                self.assertEqual(state['resolved_fields']['periode'], '')
                self.assertEqual(self.post('pdf', kind=kind, fields=fields).status_code, 400)

    def test_without_selection_source_number_and_period_resolve_to_blank(self):
        for kind in ('surat_pengantar', 'e_invoice_1', 'e_invoice_2'):
            fields = self.state(kind)['fields']
            fields.update(nomor_surat='OLD-MANUAL-NUMBER', periode='OLD-MANUAL-PERIOD')
            response = self.post(kind=kind, fields=fields)
            self.assertEqual(response.status_code, 200, response.data[:300])
            self.assertEqual(response.json['resolved_fields']['nomor_surat'], '')
            self.assertEqual(response.json['resolved_fields']['periode'], '')
            self.assertEqual(response.json['terbilang'], '')

    def test_terbilang_uses_half_up_decimal_rounding_and_indonesian_large_groups(self):
        from billing_documents import terbilang_rupiah
        cases = {
            '0': 'Nol Rupiah Nol Sen', '0.004': 'Nol Rupiah Nol Sen', '0.005': 'Nol Rupiah Satu Sen',
            '11': 'Sebelas Rupiah Nol Sen', '12': 'Dua Belas Rupiah Nol Sen', '100': 'Seratus Rupiah Nol Sen',
            '101': 'Seratus Satu Rupiah Nol Sen', '999.995': 'Seribu Rupiah Nol Sen',
            '1001': 'Seribu Satu Rupiah Nol Sen', '1000000': 'Satu Juta Rupiah Nol Sen',
            '1000000000': 'Satu Miliar Rupiah Nol Sen', '1000000000000': 'Satu Triliun Rupiah Nol Sen',
            '1000000000000000': 'Satu Kuadriliun Rupiah Nol Sen',
            '160083.92': 'Seratus Enam Puluh Ribu Delapan Puluh Tiga Rupiah Sembilan Puluh Dua Sen',
            '1234567.89': 'Satu Juta Dua Ratus Tiga Puluh Empat Ribu Lima Ratus Enam Puluh Tujuh Rupiah Delapan Puluh Sembilan Sen',
        }
        for value, expected in cases.items():
            with self.subTest(value=value):
                self.assertEqual(terbilang_rupiah(value), expected)

    def test_invoice_one_matches_a4_invoice_sections_and_four_source_amounts(self):
        fields = self.letter_fields()
        reader = self.pdf(fields, kind='e_invoice_1')
        self.assertEqual(len(reader.pages), 1)
        text = ' '.join(reader.pages[0].extract_text().split())
        for label in ('INVOICE', 'URAIAN', 'JUMLAH', 'Terbilang', 'Rekening', 'CATATAN', 'SOLDTO'):
            self.assertIn(label, text)
        for value in ('INV-DOCUMENT-001', PO_NUMBER, 'Oktober 2026',
                      'PROYEK PEMBANGUNAN UJI', 'Bank Uji', '1234567890',
                      '52.500.000', '48.125.000', '5.775.000', '58.275.000'):
            self.assertIn(value, text)
        self.assertNotIn('PPh', text)
        self.assertNotIn('WAPU', text)
        self.assertIn('Diterima dari :', text)
        self.assertNotIn('www.sig.id', text)

    def test_pdf_margin_controls_extend_to_other_billing_documents(self):
        fields = self.invoice_three_fields()
        kinds = ('e_invoice_1', 'e_invoice_2', 'e_invoice_3', 'bap', 'baop', 'bastb', 'lampiran_bastb')
        for kind in kinds:
            with self.subTest(kind=kind):
                html = self.client.get(f'/?page={kind}')
                self.assertIn(b'id="billing-pdf-layout"', html.data)
                original = self.pdf(fields, kind=kind)
                response = self.post('pdf', kind=kind, fields=fields, pdf_margin_left='8',
                                     pdf_margin_right='5', pdf_margin_footer='3', pdf_center_vertical='1')
                self.assertEqual(response.status_code, 200, response.data[:300])
                updated = PdfReader(io.BytesIO(response.data))
                self.assertEqual(len(original.pages), len(updated.pages))
                for before, after in zip(original.pages, updated.pages):
                    self.assertEqual(before.mediabox, after.mediabox)
                    self.assertNotEqual(before.get_contents().get_data(), after.get_contents().get_data())
                    self.assertEqual(before.extract_text(), after.extract_text())

    def test_cover_pdf_margin_controls_apply_to_download(self):
        fields = self.letter_fields()
        options = dict(pdf_margin_left='20', pdf_margin_right='10', pdf_margin_top='30',
                       pdf_margin_bottom='25', pdf_margin_header='8', pdf_margin_footer='1')
        response = self.post('pdf', fields=fields, **options)
        self.assertEqual(response.status_code, 200)
        pages = PdfReader(io.BytesIO(response.data)).pages
        self.assertEqual(len(pages), 2)
        page = pages[0]
        margin_origins = []

        def capture(text, matrix, *_):
            if text.strip() == 'Ketentuan Administrasi, Digitalisasi dan Keabsahan Dokumen':
                margin_origins.append(matrix[4])

        page.extract_text(visitor_text=capture)
        self.assertTrue(any(abs(x - 20 * 72 / 25.4) < 0.1 for x in margin_origins))
        centered = self.post('pdf', fields=fields, pdf_center_horizontal='1',
                             pdf_center_vertical='1', **options)
        self.assertEqual(centered.status_code, 200)
        centered_pages = PdfReader(io.BytesIO(centered.data)).pages
        self.assertEqual(len(centered_pages), 2)
        self.assertIn('Batas Waktu Konfirmasi', centered_pages[1].extract_text())
        self.assertEqual(self.post('pdf', fields=fields, pdf_margin_left='-1').status_code, 400)

    def test_cover_download_name_uses_release_period_and_source_details(self):
        fields = self.letter_fields()
        fields['tanggal_surat'] = '2026-09-14'
        response = self.post('pdf', kind='surat_pengantar', fields=fields)
        self.assertEqual(response.status_code, 200)
        self.assertIn(
            '202610_30350_PO_KU_08_02_WB_4B_0745_2025_DOKUMEN_TAGIHAN_'
            'PT_PENERIMA_UJI_PROYEK_PEMBANGUNAN_UJI.pdf',
            response.headers['Content-Disposition'],
        )

    def test_invoice_one_download_name_uses_release_period_and_source_details(self):
        fields = self.letter_fields()
        fields['tanggal_surat'] = '2026-09-14'
        response = self.post('pdf', kind='e_invoice_1', fields=fields)
        self.assertEqual(response.status_code, 200)
        self.assertIn(
            '202610_30350_DRAFT_INVOICE_PO_SPB_NO_KU_08_02_WB_4B_0745_2025_'
            'PT_PENERIMA_UJI_PROYEK_PEMBANGUNAN_UJI.pdf',
            response.headers['Content-Disposition'],
        )

    def test_invoice_one_reports_oversized_text_as_validation_error(self):
        fields = self.letter_fields()
        fields.update(penerima=('Penerima yang sangat panjang\n' * 30)[:990],
                      alamat=('Alamat penerima panjang\n' * 60)[:1490],
                      rekening_pembayaran=('Informasi rekening panjang\n' * 60)[:1490])
        response = self.post('pdf', kind='e_invoice_1', fields=fields)
        self.assertEqual(response.status_code, 400, response.data[:300])
        self.assertTrue(response.json['error'])

    def test_invoice_one_rejects_combined_description_overflow_before_amount_rows(self):
        fields = self.letter_fields()
        fields.update(nama_proyek='M' * 105)
        invoices = self.client.get('/invoices/data').json
        invoices['rows'][0]['values']['bulan_release'] = 'Periode pertama\nPeriode kedua\nPeriode ketiga'
        response = self.client.post('/invoices/save', data={
            'csrf': self.csrf, 'revision': invoices['revision'], 'rows': json.dumps(invoices['rows']),
        })
        self.assertEqual(response.status_code, 200, response.data[:300])
        response = self.post('pdf', kind='e_invoice_1', fields=fields)
        self.assertEqual(response.status_code, 400, response.data[:300])
        self.assertIn('Uraian', response.json['error'])


if __name__ == '__main__':
    unittest.main()
