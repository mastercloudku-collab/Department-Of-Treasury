import io
import json
import tempfile
import unittest
from pathlib import Path

from reportlab.pdfgen import canvas

from app import create_app


def make_pdf(text):
    output = io.BytesIO()
    page = canvas.Canvas(output)
    for index, line in enumerate(text.splitlines()):
        page.drawString(72, 720 - index * 18, line)
    page.save()
    output.seek(0)
    return output


def make_two_row_pdf(label, amount, other_amount):
    output = io.BytesIO()
    page = canvas.Canvas(output)
    page.drawString(60, 700, label)
    page.drawRightString(480, 700, amount)
    page.drawString(60, 680, 'DPP')
    page.drawRightString(480, 680, other_amount)
    page.save()
    output.seek(0)
    return output


class DocumentScreeningTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.app = create_app({'TESTING': True, 'DATABASE': str(Path(self.temp.name) / 'test.sqlite3'),
                               'SECRET_KEY': 'screening-test', 'AUTH_REQUIRED': False})
        self.client = self.app.test_client()
        self.client.get('/')
        with self.client.session_transaction() as session:
            self.csrf = session['csrf']

    def tearDown(self):
        self.temp.cleanup()

    def test_screening_compares_tax_value_with_attachment(self):
        response = self.client.post('/pdf-editor/process', data={
            'csrf': self.csrf,
            'action': 'document_screening',
            'screening_rules': json.dumps([
                ['Faktur Pajak', 'Dasar Pengenaan Pajak', 'nilainya',
                 'Lampiran faktur barang', 'DPP', 'nilainya']
            ]),
            'pdf': (make_pdf('Dasar Pengenaan Pajak Rp 1.000.000,00'), 'pajak.pdf'),
            'pdf_compare': (make_pdf('DPP Rp 1000000'), 'lampiran.pdf'),
        }, content_type='multipart/form-data')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json['results'][0]['status'], 'match')
        self.assertEqual(response.json['results'][0]['match_percent'], 100)
        self.assertIn('1.000.000', response.json['results'][0]['left_value'])

    def test_screening_reports_different_values(self):
        response = self.client.post('/pdf-editor/process', data={
            'csrf': self.csrf,
            'action': 'document_screening',
            'screening_rules': json.dumps([
                ['Faktur Pajak', 'Dasar Pengenaan Pajak', 'nilainya',
                 'Lampiran faktur barang', 'DPP', 'nilainya']
            ]),
            'pdf': (make_pdf('Dasar Pengenaan Pajak Rp 1.000.000,00'), 'pajak.pdf'),
            'pdf_compare': (make_pdf('DPP Rp 900.000,00'), 'lampiran.pdf'),
        }, content_type='multipart/form-data')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json['results'][0]['status'], 'mismatch')
        self.assertLess(response.json['results'][0]['match_percent'], 100)
        self.assertLess(response.json['results'][0]['match_percent'], 100)

    def test_screening_compares_whole_text_codes_not_just_embedded_numbers(self):
        response = self.client.post('/pdf-editor/process', data={
            'csrf': self.csrf,
            'action': 'document_screening',
            'screening_rules': json.dumps([
                ['Kontrak', 'Nomor Kontrak', 'nomornya',
                 'Berita Acara', 'Nomor Perjanjian', 'nomornya']
            ]),
            'pdf': (make_pdf('Nomor Kontrak: CN-001-AB'), 'kontrak.pdf'),
            'pdf_compare': (make_pdf('Nomor Perjanjian: XY-001-AB'), 'berita-acara.pdf'),
        }, content_type='multipart/form-data')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json['results'][0]['status'], 'mismatch')

    def test_pdf_editor_shows_screening_report_table(self):
        response = self.client.get('/?page=edit_pdf')

        self.assertEqual(response.status_code, 200)
        html = response.get_data(as_text=True)
        self.assertIn('pdf-tool-screening-results', html)
        self.assertIn('pdf-editor.js?v=48', html)

    def test_screening_ignores_empty_rule_rows(self):
        response = self.client.post('/pdf-editor/process', data={
            'csrf': self.csrf,
            'action': 'document_screening',
            'screening_rules': json.dumps([
                ['Faktur Pajak', 'Dasar Pengenaan Pajak', 'nilainya',
                 'Lampiran faktur barang', 'DPP', 'nilainya'],
                ['', '', '', '', '', ''],
            ]),
            'pdf': (make_pdf('Dasar Pengenaan Pajak Rp 1.000.000,00'), 'pajak.pdf'),
            'pdf_compare': (make_pdf('DPP Rp 1000000'), 'lampiran.pdf'),
        }, content_type='multipart/form-data')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json['results'][0]['status'], 'match')

    def test_screening_finds_money_after_an_intermediate_field_label(self):
        response = self.client.post('/pdf-editor/process', data={
            'csrf': self.csrf,
            'action': 'document_screening',
            'screening_rules': json.dumps([
                ['Faktur Pajak', 'Harga Jual / Penggantian / Uang Muka / Termin', 'nilai harga jual',
                 'Lampiran faktur barang', 'Sub Total Per Distributor', 'nilai Sub Total Per Distributor'],
                ['Faktur Pajak', 'DPP', 'nilai DPP', 'Lampiran faktur barang', 'DPP', 'nilai DPP'],
            ]),
            'pdf': (make_pdf('Harga Jual / Penggantian / Uang Muka / Termin: 1,25\nyang telah diterima, (Rp), 28.075.800,00\nDPP Rp 28.075.800,00'), 'pajak.pdf'),
            'pdf_compare': (make_pdf('Sub Total Per Distributor: 25,64\nDPP\nRp 28.075.800,00'), 'lampiran.pdf'),
        }, content_type='multipart/form-data')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json['results'][0]['status'], 'match')
        self.assertEqual(response.json['results'][0]['left_value'], 'Rp 28.075.800,00')
        self.assertEqual(response.json['results'][0]['right_value'], 'Rp 28.075.800,00')

    def test_screening_does_not_match_amounts_from_a_neighboring_field(self):
        response = self.client.post('/pdf-editor/process', data={
            'csrf': self.csrf,
            'action': 'document_screening',
            'screening_rules': json.dumps([
                ['Faktur Pajak', 'Harga Jual', 'nilai harga jual',
                 'Lampiran faktur barang', 'Sub Total Per Distributor', 'nilai sub total'],
                ['Faktur Pajak', 'DPP', 'nilai DPP', 'Lampiran faktur barang', 'DPP', 'nilai DPP'],
            ]),
            'pdf': (make_two_row_pdf('Harga Jual', 'Rp 1.000,00', 'Rp 99.000,00'), 'pajak.pdf'),
            'pdf_compare': (make_two_row_pdf('Sub Total Per Distributor', 'Rp 2.000,00', 'Rp 99.000,00'), 'lampiran.pdf'),
        }, content_type='multipart/form-data')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json['results'][0]['status'], 'mismatch')


if __name__ == '__main__':
    unittest.main()
