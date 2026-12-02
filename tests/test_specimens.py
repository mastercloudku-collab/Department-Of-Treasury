import io
import tempfile
import unittest
from pathlib import Path

from PIL import Image
from pypdf import PdfReader, PdfWriter
from reportlab.pdfgen import canvas
from app import create_app


class SpecimenTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.client = create_app({'TESTING': True, 'SECRET_KEY': 'test', 'AUTH_REQUIRED': False,
                                  'DATABASE': str(Path(self.temp.name) / 'test.db')}).test_client()
        self.client.get('/')
        with self.client.session_transaction() as session:
            self.csrf = session['csrf']

    def tearDown(self):
        self.temp.cleanup()

    def submit(self, **updates):
        pdf = io.BytesIO()
        c = canvas.Canvas(pdf)
        for i in range(2):
            c.drawString(40, 800, f'Original page {i + 1}')
            c.showPage()
        c.save()
        image = io.BytesIO()
        Image.new('RGBA', (100, 40), (0, 100, 0, 160)).save(image, format='PNG')
        data = {'csrf': self.csrf, 'kind': 'signature', 'x': '65', 'y': '70', 'width': '20',
                'number': '2', 'pdf': (io.BytesIO(pdf.getvalue()), 'test.pdf'),
                'image': (io.BytesIO(image.getvalue()), 'sign.png')}
        data.update(updates)
        return self.client.post('/specimens/pdf', data=data)

    def test_navigation(self):
        for kind in ('signature', 'stamp', 'logo'):
            result = self.client.get('/?page=' + kind)
            self.assertEqual(result.status_code, 200)
            self.assertIn(b'Bubuhkan Spesimen', result.data)
            self.assertIn(b'id="specimen-form"', result.data)

    def test_selected_page_preserves_original_text_and_other_page(self):
        result = self.submit()
        self.assertEqual(result.status_code, 200)
        pdf = PdfReader(io.BytesIO(result.data))
        self.assertEqual(len(pdf.pages), 2)
        self.assertIn('Original page 2', pdf.pages[1].extract_text())
        self.assertEqual(len(pdf.pages[0].images), 0)
        self.assertEqual(len(pdf.pages[1].images), 1)

    def test_all_pages(self):
        result = self.submit(all_pages='1', kind='stamp')
        self.assertEqual(result.status_code, 200)
        self.assertTrue(all(len(p.images) == 1 for p in PdfReader(io.BytesIO(result.data)).pages))

    def test_invalid_requests(self):
        for changes in ({'csrf': ''}, {'number': '3'}, {'x': 'nan'}, {'x': '99'},
                        {'kind': 'bad'}, {'pdf': (io.BytesIO(b'not pdf'), 'test.pdf')},
                        {'image': (io.BytesIO(b'not image'), 'sign.png')}):
            self.assertEqual(self.submit(**changes).status_code, 400)

    def test_rotated_page(self):
        pdf = io.BytesIO()
        writer = PdfWriter()
        writer.add_blank_page(600, 800).rotate(90)
        writer.write(pdf)
        result = self.submit(pdf=(io.BytesIO(pdf.getvalue()), 'rotated.pdf'), number='1')
        self.assertEqual(result.status_code, 200)
        page = PdfReader(io.BytesIO(result.data)).pages[0]
        self.assertEqual(page.rotation, 0)
        self.assertEqual(len(page.images), 1)

    def test_jpeg_orientation_matches_browser_preview(self):
        image = Image.new('RGB', (100, 40), (0, 100, 0))
        exif = Image.Exif()
        exif[274] = 6
        output = io.BytesIO()
        image.save(output, 'JPEG', exif=exif)
        result = self.submit(image=(io.BytesIO(output.getvalue()), 'phone.jpg'), x='10', y='10')
        self.assertEqual(result.status_code, 200)
        specimen = PdfReader(io.BytesIO(result.data)).pages[1].images[0].image
        self.assertEqual(specimen.size, (40, 100))

    def test_negative_crop_origin_is_preserved(self):
        from pypdf.generic import RectangleObject
        writer = PdfWriter()
        page = writer.add_blank_page(600, 800)
        page.mediabox = RectangleObject((-100, -100, 500, 700))
        page.cropbox = RectangleObject((-80, -70, 480, 670))
        source = io.BytesIO()
        writer.write(source)
        result = self.submit(pdf=(io.BytesIO(source.getvalue()), 'crop.pdf'), number='1', x='0', y='0')
        self.assertEqual(result.status_code, 200)
        page = PdfReader(io.BytesIO(result.data)).pages[0]
        self.assertEqual(tuple(page.cropbox), (-80, -70, 480, 670))
        self.assertEqual(len(page.images), 1)
        transforms = [tuple(operands) for operands, operator in page.get_contents().operations if operator == b'cm']
        self.assertIn((1, 0, 0, 1, -80, -70), transforms)


if __name__ == '__main__':
    unittest.main()
