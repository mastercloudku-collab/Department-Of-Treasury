"""Release month labels stay consistent in document fields and downloaded PDFs."""
import io
import json
import tempfile
import unittest
from pathlib import Path

from pypdf import PdfReader

from app import create_app
from billing_documents import KINDS, PRESENTATION_KINDS
from document_periods import format_document_period


class DocumentPeriodFormattingTests(unittest.TestCase):
    def test_indonesian_and_english_month_aliases_expand_to_full_indonesian_months(self):
        for month, label in (
                ('Jan', 'Januari'), ('February', 'Februari'), ('Mar', 'Maret'),
                ('Apr', 'April'), ('May', 'Mei'), ('Jun', 'Juni'), ('July', 'Juli'),
                ('Aug', 'Agustus'), ('Sept', 'September'), ('Oct', 'Oktober'),
                ('Nov', 'November'), ('Dec', 'Desember')):
            with self.subTest(month=month):
                self.assertEqual(format_document_period(month + '-26'), label + ' 2026')
        for value in ('Okt-26', 'Oktober 2026', 'OKT / 2026', 'oct. 26', '2026-10'):
            with self.subTest(value=value):
                self.assertEqual(format_document_period(value), 'Oktober 2026')
        self.assertEqual(format_document_period('Des-00'), 'Desember 2000')
        self.assertEqual(format_document_period('Jan-99'), 'Januari 2099')
        self.assertEqual(format_document_period('Oct-1999'), 'Oktober 1999')

    def test_unknown_ambiguous_and_multiline_periods_are_preserved_verbatim(self):
        for value in ('', '  Triwulan IV 2026  ', 'Okt-Nov 2026', '2026-10-21',
                      '10/11/26', '2026-00', '2026-13', '0000-10', 'Okt-0000',
                      'Okt-6', 'Okt-20260', 'Bukanbulan-26', 'Oktober',
                      'Periode pertama\nPeriode kedua\nPeriode ketiga'):
            with self.subTest(value=value):
                self.assertEqual(format_document_period(value), value)


class DocumentPeriodIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.app = create_app({
            'TESTING': True, 'AUTH_REQUIRED': False, 'SECRET_KEY': 'document-period-test',
            'DATABASE': str(Path(self.temporary.name) / 'periods.sqlite3'),
        })
        self.client = self.app.test_client()
        self.client.get('/')
        with self.client.session_transaction() as session:
            self.csrf = session['csrf']
        self.save_rows('/po-direct-selling', [{'id': None, 'values': {
            'soldto': '30350', 'nomor_spb_po': 'PO-PERIOD-001', 'volume_po': '1000',
            'harga_satuan': '750000', 'jenis_material': 'SEMEN CURAH',
        }}])
        saved = self.save_rows('/invoices', [{'id': None, 'values': {
            'nomor_surat_npo': 'NPO-PERIOD-001', 'invoice': 'INV-PERIOD-001',
            'soldto': '30350', 'spb': 'PO-PERIOD-001', 'quantity': '70',
            'bulan_release': 'Okt-26',
        }}])
        self.invoice_id = str(saved['rows'][0]['id'])

    def tearDown(self):
        self.temporary.cleanup()

    def save_rows(self, endpoint, rows):
        response = self.client.post(endpoint + '/save', data={
            'csrf': self.csrf, 'revision': self.client.get(endpoint + '/data').json['revision'],
            'rows': json.dumps(rows),
        })
        self.assertEqual(response.status_code, 200, response.data[:300])
        return response.json

    def state(self, kind):
        response = self.client.get('/billing-documents/data', query_string={'kind': kind})
        self.assertEqual(response.status_code, 200, response.data[:300])
        return response.json

    def post_document(self, kind, action='save', fields=None):
        state = self.state(kind)
        if fields is None:
            fields = {**state['fields'], 'selected_invoice_id': self.invoice_id,
                      'nomor_surat': 'MANUAL-DOCUMENT-001', 'tanggal_surat': '2026-10-21',
                      'penerima': 'PT PENERIMA PERIODE', 'pengirim': 'PENGIRIM PERIODE',
                      'jabatan_pengirim': 'KEPALA UNIT'}
        response = self.client.post('/billing-documents/' + action, data={
            'csrf': self.csrf, 'kind': kind, 'revision': state['revision'],
            'fields': json.dumps(fields),
        })
        self.assertEqual(response.status_code, 200, response.data[:300])
        return response

    def test_source_month_has_separate_display_label_and_never_changes_the_worksheet(self):
        original = self.client.get('/invoices/data').json
        for kind in ('surat_pengantar', 'e_invoice_1', 'e_invoice_2'):
            with self.subTest(kind=kind):
                fields = {**self.state(kind)['fields'], 'selected_invoice_id': self.invoice_id,
                          'periode': 'FORGED-PERIOD'}
                saved = self.post_document(kind, fields=fields).json
                self.assertEqual(saved['fields']['periode'], 'FORGED-PERIOD')
                self.assertEqual(saved['resolved_fields']['periode'], 'Oktober 2026')
                self.assertEqual(saved['selected_invoice']['bulan_release'], 'Okt-26')
                self.assertEqual(saved['selected_invoice']['periode_display'], 'Oktober 2026')
                self.assertEqual(saved['invoices'][0]['periode_display'], 'Oktober 2026')
                self.assertEqual(self.state(kind)['resolved_fields']['periode'], 'Oktober 2026')
        self.assertEqual(self.client.get('/invoices/data').json, original)

    def test_all_document_pdf_periods_expand_source_month_without_changing_source_data(self):
        original = self.client.get('/invoices/data').json
        for kind in (*KINDS, *PRESENTATION_KINDS):
            with self.subTest(kind=kind):
                response = self.post_document(kind, action='pdf')
                text = ' '.join(' '.join(page.extract_text().split()) for page in
                                PdfReader(io.BytesIO(response.data)).pages)
                self.assertIn('Oktober 2026', text)
                self.assertNotIn('Okt-26', text)
        self.assertEqual(self.client.get('/invoices/data').json, original)

    def test_live_release_month_changes_update_display_without_resaving_document(self):
        kinds = ('surat_pengantar', 'e_invoice_1', 'e_invoice_2')
        saved = {kind: self.post_document(kind).json for kind in kinds}
        rows = self.client.get('/invoices/data').json['rows']
        rows[0]['values']['bulan_release'] = 'Nov-26'
        self.save_rows('/invoices', rows)
        for kind in kinds:
            with self.subTest(kind=kind):
                state = self.state(kind)
                self.assertEqual(state['revision'], saved[kind]['revision'])
                self.assertEqual(state['fields'], saved[kind]['fields'])
                self.assertEqual(state['resolved_fields']['periode'], 'November 2026')
                self.assertEqual(state['selected_invoice']['bulan_release'], 'Nov-26')

    def test_manual_periods_remain_exact_in_editable_documents_and_their_pdfs(self):
        for kind in ('bap', 'bastb', 'lampiran_bastb', *PRESENTATION_KINDS):
            with self.subTest(kind=kind):
                fields = {**self.state(kind)['fields'], 'selected_invoice_id': self.invoice_id,
                          'nomor_surat': 'MANUAL-PERIOD-001', 'tanggal_surat': '2026-10-21',
                          'penerima': 'PT PENERIMA PERIODE', 'pengirim': 'PENGIRIM PERIODE',
                          'jabatan_pengirim': 'KEPALA UNIT', 'periode': 'Okt-26'}
                saved = self.post_document(kind, fields=fields).json
                self.assertEqual(saved['fields']['periode'], 'Okt-26')
                self.assertEqual(saved['resolved_fields']['periode'], 'Okt-26')
                response = self.post_document(kind, action='pdf', fields=saved['fields'])
                text = ' '.join(' '.join(page.extract_text().split()) for page in
                                PdfReader(io.BytesIO(response.data)).pages)
                self.assertIn('Periode Okt-26', text)
                self.assertNotIn('Periode Oktober 2026', text)


if __name__ == '__main__':
    unittest.main()
