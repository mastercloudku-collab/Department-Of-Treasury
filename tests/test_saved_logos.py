"""Saved logo lifecycle and PDF reuse, using an isolated SQLite database."""
import io
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from PIL import Image
from pypdf import PdfReader
from reportlab.pdfgen import canvas

from app import create_app


def image_bytes(color=(0, 100, 0, 180), format='PNG'):
    output = io.BytesIO()
    image = Image.new('RGBA', (100, 40), color)
    if format in ('JPEG', 'GIF'):
        image = image.convert('RGB')
    image.save(output, format=format)
    return output.getvalue()


def pdf_bytes():
    output = io.BytesIO()
    drawing = canvas.Canvas(output, pagesize=(612, 792))
    for number in (1, 2):
        drawing.drawString(40, 740, f'Original page {number}')
        drawing.showPage()
    drawing.save()
    return output.getvalue()


class SavedLogoTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.config = {'TESTING': True, 'SECRET_KEY': 'saved-logos-test',
                       'AUTH_REQUIRED': False,
                       'DATABASE': str(Path(self.temp.name) / 'test.sqlite3')}
        self.app = create_app(self.config)
        self.client = self.app.test_client()
        self.client.get('/?page=logo')
        with self.client.session_transaction() as session:
            self.csrf = session['csrf']
        self.image = image_bytes()

    def tearDown(self):
        self.temp.cleanup()

    def save(self, data=None, filename='company-logo.png', **updates):
        form = {'csrf': self.csrf,
                'image': (io.BytesIO(self.image if data is None else data), filename),
                'name': 'Company logo'}
        form.update(updates)
        return self.client.post('/specimens/logos', data=form)

    def saved(self, **updates):
        result = self.save(**updates)
        self.assertIn(result.status_code, (200, 201), result.get_data(as_text=True))
        self.assertIs(result.json['created'], True)
        return result.json['logo']

    def logos(self):
        result = self.client.get('/specimens/logos')
        self.assertEqual(result.status_code, 200)
        return result.json['logos']

    def export(self, logo_id, **updates):
        data = {'csrf': self.csrf, 'kind': 'logo', 'logo_id': str(logo_id),
                'x': '10', 'y': '15', 'width': '20', 'number': '2',
                'pdf': (io.BytesIO(pdf_bytes()), 'original.pdf')}
        data.update(updates)
        return self.client.post('/specimens/pdf', data=data)

    def test_library_appears_only_on_logo_page(self):
        logo_page = self.client.get('/?page=logo').data
        for identifier in ('logo-library', 'logo-save', 'logo-name', 'logo-list',
                           'logo-library-status', 'logo-library-empty', 'logo-selected'):
            self.assertIn(f'id="{identifier}"'.encode(), logo_page)
        self.assertIn(b'name="logo_id"', logo_page)
        for kind in ('signature', 'stamp'):
            result = self.client.get('/?page=' + kind)
            self.assertNotIn(b'id="logo-library"', result.data)

    def test_save_list_and_serve_original_png(self):
        self.assertEqual(self.logos(), [])
        logo = self.saved()
        self.assertIsInstance(logo['id'], int)
        self.assertEqual(logo['name'], 'Company logo')
        self.assertEqual(self.logos(), [logo])
        result = self.client.get(logo['url'])
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.mimetype, 'image/png')
        self.assertEqual(result.data, self.image)

    def test_jpeg_is_supported(self):
        data = image_bytes(format='JPEG')
        logo = self.saved(data=data, filename='company.jpg')
        result = self.client.get(logo['url'])
        self.assertEqual(result.mimetype, 'image/jpeg')
        self.assertEqual(result.data, data)

    def test_saved_logos_survive_app_restart(self):
        logo = self.saved()
        restarted = create_app(self.config).test_client()
        self.assertEqual(restarted.get('/specimens/logos').json['logos'], [logo])
        self.assertEqual(restarted.get(logo['url']).data, self.image)
        with closing(sqlite3.connect(self.config['DATABASE'])) as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM specimen_logos').fetchone()[0], 1)

    def test_exact_duplicates_reuse_existing_record(self):
        first = self.saved()
        duplicate = self.save(filename='renamed.png', name='Another name')
        self.assertEqual(duplicate.status_code, 200)
        self.assertIs(duplicate.json['created'], False)
        self.assertEqual(duplicate.json['logo']['id'], first['id'])
        self.assertEqual(len(self.logos()), 1)

    def test_different_images_with_same_name_are_kept(self):
        first = self.saved()
        second = self.saved(data=image_bytes(color=(180, 20, 20, 255)))
        self.assertNotEqual(first['id'], second['id'])
        self.assertEqual({logo['id'] for logo in self.logos()}, {first['id'], second['id']})

    def test_blank_name_falls_back_to_filename(self):
        logo = self.saved(filename='logo-perusahaan.png', name='   ')
        self.assertTrue(logo['name'].strip())
        self.assertIn('logo-perusahaan', logo['name'])
        self.assertLessEqual(len(logo['name']), 120)

    def test_invalid_uploads_are_rejected_without_saving(self):
        invalid = ((b'not an image', 'logo.png'),
                   (image_bytes(format='GIF'), 'logo.gif'),
                   (self.image + b'x' * (2 * 1024 * 1024), 'large.png'))
        for data, filename in invalid:
            with self.subTest(filename=filename):
                self.assertEqual(self.save(data=data, filename=filename).status_code, 400)
        self.assertEqual(self.client.post('/specimens/logos', data={'csrf': self.csrf}).status_code, 400)
        self.assertEqual(self.save(name='x' * 121).status_code, 400)
        self.assertEqual(self.logos(), [])

    def test_csrf_required_for_save_and_delete(self):
        for token in ('', 'invalid-token'):
            with self.subTest(token=token):
                self.assertEqual(self.save(csrf=token).status_code, 400)
        self.assertEqual(self.logos(), [])
        logo = self.saved()
        for token in ('', 'invalid-token'):
            result = self.client.post(f"/specimens/logos/{logo['id']}/delete", data={'csrf': token})
            self.assertEqual(result.status_code, 400)
        self.assertEqual(self.client.get(logo['url']).data, self.image)

    def test_delete_removes_only_selected_logo(self):
        first = self.saved()
        second = self.saved(data=image_bytes(color=(180, 20, 20, 255)), name='Second logo')
        result = self.client.post(f"/specimens/logos/{first['id']}/delete", data={'csrf': self.csrf})
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.json, {'deleted': first['id']})
        self.assertEqual(self.client.get(first['url']).status_code, 404)
        self.assertEqual(self.logos(), [second])
        self.assertEqual(self.client.get(second['url']).status_code, 200)

    def test_missing_records_return_404(self):
        self.assertEqual(self.client.get('/specimens/logos/99999/image').status_code, 404)
        result = self.client.post('/specimens/logos/99999/delete', data={'csrf': self.csrf})
        self.assertEqual(result.status_code, 404)
        self.assertEqual(self.export(99999).status_code, 404)

    def test_reuse_saved_logo_without_upload_for_selected_page(self):
        logo = self.saved()
        result = self.export(logo['id'])
        self.assertEqual(result.status_code, 200, result.get_data(as_text=True) if result.status_code != 200 else '')
        self.assertEqual(result.mimetype, 'application/pdf')
        pdf = PdfReader(io.BytesIO(result.data))
        self.assertEqual(len(pdf.pages), 2)
        self.assertIn('Original page 1', pdf.pages[0].extract_text())
        self.assertIn('Original page 2', pdf.pages[1].extract_text())
        self.assertEqual(len(pdf.pages[0].images), 0)
        self.assertEqual(len(pdf.pages[1].images), 1)

    def test_saved_logo_takes_priority_over_uploaded_image(self):
        logo = self.saved()
        result = self.export(logo['id'], image=(io.BytesIO(b'invalid upload'), 'invalid.png'))
        self.assertEqual(result.status_code, 200)
        pdf = PdfReader(io.BytesIO(result.data))
        self.assertEqual(pdf.pages[1].images[0].image.size, (100, 40))

    def test_saved_logo_cannot_be_used_for_other_specimen_kinds(self):
        logo = self.saved()
        for kind in ('signature', 'stamp'):
            with self.subTest(kind=kind):
                self.assertEqual(self.export(logo['id'], kind=kind).status_code, 400)
        self.assertEqual(self.export('not-an-id').status_code, 400)

    def test_anonymous_requests_require_login(self):
        logo = self.saved()
        config = {**self.config, 'AUTH_REQUIRED': True}
        anonymous = create_app(config).test_client()
        anonymous.get('/login')
        with anonymous.session_transaction() as session:
            csrf = session['csrf']
        requests = (
            ('get', '/specimens/logos', None),
            ('get', logo['url'], None),
            ('post', '/specimens/logos', {'csrf': csrf, 'image': (io.BytesIO(self.image), 'logo.png')}),
            ('post', f"/specimens/logos/{logo['id']}/delete", {'csrf': csrf}),
            ('post', '/specimens/pdf', {'csrf': csrf, 'kind': 'logo', 'logo_id': str(logo['id'])}),
        )
        for method, path, data in requests:
            with self.subTest(method=method, path=path):
                result = getattr(anonymous, method)(path, data=data)
                self.assertEqual(result.status_code, 303)
                self.assertTrue(result.headers['Location'].endswith('/login'))
        self.assertEqual(self.logos(), [logo])


if __name__ == '__main__':
    unittest.main()
