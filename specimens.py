"""Place specimen images on PDFs and manage saved stamp and logo libraries."""
import hashlib
import io
import math
import warnings

from flask import Response, abort, request, url_for
from PIL import Image, ImageOps, UnidentifiedImageError
from pypdf import PdfReader, PdfWriter, Transformation
from pypdf.errors import PdfReadError
from pypdf.generic import RectangleObject
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas


IMAGE_ERRORS = (ValueError, TypeError, UnidentifiedImageError, OSError,
                Image.DecompressionBombError, Image.DecompressionBombWarning, OverflowError)


def init_specimens(db):
    db.execute('''CREATE TABLE IF NOT EXISTS specimen_logos (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL CHECK(length(name) BETWEEN 1 AND 120),
        content BLOB NOT NULL CHECK(length(content) BETWEEN 1 AND 2097152),
        mime TEXT NOT NULL CHECK(mime IN ('image/png', 'image/jpeg')),
        sha256 TEXT NOT NULL UNIQUE)''')
    db.execute('''CREATE TABLE IF NOT EXISTS specimen_stamps (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL CHECK(length(name) BETWEEN 1 AND 120),
        content BLOB NOT NULL CHECK(length(content) BETWEEN 1 AND 2097152),
        mime TEXT NOT NULL CHECK(mime IN ('image/png', 'image/jpeg')),
        sha256 TEXT NOT NULL UNIQUE)''')


def read_specimen(data):
    if not data or len(data) > 2 * 1024 * 1024:
        raise ValueError('Gambar maksimal 2 MB.')
    with warnings.catch_warnings():
        warnings.simplefilter('error', Image.DecompressionBombWarning)
        with Image.open(io.BytesIO(data)) as original:
            if original.format not in ('PNG', 'JPEG') or original.width * original.height > 16_000_000:
                raise ValueError('Gambar harus PNG/JPG maksimal 16 juta piksel.')
            original.load()
            mime = 'image/png' if original.format == 'PNG' else 'image/jpeg'
            return ImageOps.exif_transpose(original).convert('RGBA'), mime


def register_specimens(app, kinds, get_db):
    def logo_record(logo_id, include_content=False):
        columns = '*' if include_content else 'id, name'
        row = get_db().execute(f'SELECT {columns} FROM specimen_logos WHERE id = ?', (logo_id,)).fetchone()
        if row is None:
            abort(404, description='Logo tidak ditemukan. Muat ulang koleksi logo.')
        return row

    def describe_logo(row):
        return {'id': row['id'], 'name': row['name'], 'url': url_for('specimen_logo_image', logo_id=row['id'])}

    @app.get('/specimens/logos')
    def specimen_logos():
        rows = get_db().execute('SELECT id, name FROM specimen_logos ORDER BY id DESC').fetchall()
        return {'logos': [describe_logo(row) for row in rows]}

    @app.post('/specimens/logos')
    def save_specimen_logo():
        upload = request.files.get('image')
        if not upload:
            abort(400, description='Pilih gambar PNG/JPG untuk disimpan.')
        content = upload.read()
        try:
            _, mime = read_specimen(content)
        except IMAGE_ERRORS:
            abort(400, description='Logo harus gambar PNG/JPG maksimal 2 MB dan 16 juta piksel.')
        name = request.form.get('name', '').strip()
        if len(name) > 120:
            abort(400, description='Nama logo maksimal 120 karakter.')
        if not name:
            filename = (upload.filename or 'Logo').replace('\\', '/').rsplit('/', 1)[-1]
            name = (filename.rsplit('.', 1)[0].strip() or 'Logo')[:120]
        digest = hashlib.sha256(content).hexdigest()
        db = get_db()
        with db:
            result = db.execute('INSERT OR IGNORE INTO specimen_logos (name, content, mime, sha256) VALUES (?, ?, ?, ?)',
                                (name, content, mime, digest))
            created = result.rowcount == 1
            row = db.execute('SELECT id, name FROM specimen_logos WHERE sha256 = ?', (digest,)).fetchone()
        return {'logo': describe_logo(row), 'created': created}

    @app.get('/specimens/logos/<int:logo_id>/image')
    def specimen_logo_image(logo_id):
        row = logo_record(logo_id, include_content=True)
        return Response(row['content'], mimetype=row['mime'])

    @app.post('/specimens/logos/<int:logo_id>/delete')
    def delete_specimen_logo(logo_id):
        db = get_db()
        with db:
            result = db.execute('DELETE FROM specimen_logos WHERE id = ?', (logo_id,))
            if not result.rowcount:
                abort(404, description='Logo sudah dihapus atau tidak ditemukan.')
        return {'deleted': logo_id}

    def stamp_record(stamp_id, include_content=False):
        columns = '*' if include_content else 'id, name'
        row = get_db().execute(f'SELECT {columns} FROM specimen_stamps WHERE id = ?', (stamp_id,)).fetchone()
        if row is None:
            abort(404, description='Stempel tidak ditemukan. Muat ulang koleksi stempel.')
        return row

    def describe_stamp(row):
        return {'id': row['id'], 'name': row['name'],
                'url': url_for('specimen_stamp_image', stamp_id=row['id'])}

    @app.get('/specimens/stamps')
    def specimen_stamps():
        rows = get_db().execute('SELECT id, name FROM specimen_stamps ORDER BY id DESC').fetchall()
        return {'stamps': [describe_stamp(row) for row in rows]}

    @app.post('/specimens/stamps')
    def save_specimen_stamp():
        upload = request.files.get('image')
        if not upload:
            abort(400, description='Pilih gambar PNG/JPG untuk disimpan.')
        content = upload.read()
        try:
            _, mime = read_specimen(content)
        except IMAGE_ERRORS:
            abort(400, description='Stempel harus gambar PNG/JPG maksimal 2 MB dan 16 juta piksel.')
        name = request.form.get('name', '').strip()
        if len(name) > 120:
            abort(400, description='Nama stempel maksimal 120 karakter.')
        if not name:
            filename = (upload.filename or 'Stempel').replace('\\', '/').rsplit('/', 1)[-1]
            name = (filename.rsplit('.', 1)[0].strip() or 'Stempel')[:120]
        digest = hashlib.sha256(content).hexdigest()
        db = get_db()
        with db:
            result = db.execute('INSERT OR IGNORE INTO specimen_stamps (name, content, mime, sha256) VALUES (?, ?, ?, ?)',
                                (name, content, mime, digest))
            created = result.rowcount == 1
            row = db.execute('SELECT id, name FROM specimen_stamps WHERE sha256 = ?', (digest,)).fetchone()
        return {'stamp': describe_stamp(row), 'created': created}

    @app.get('/specimens/stamps/<int:stamp_id>/image')
    def specimen_stamp_image(stamp_id):
        row = stamp_record(stamp_id, include_content=True)
        return Response(row['content'], mimetype=row['mime'])

    @app.post('/specimens/stamps/<int:stamp_id>/delete')
    def delete_specimen_stamp(stamp_id):
        db = get_db()
        with db:
            result = db.execute('DELETE FROM specimen_stamps WHERE id = ?', (stamp_id,))
            if not result.rowcount:
                abort(404, description='Stempel sudah dihapus atau tidak ditemukan.')
        return {'deleted': stamp_id}

    @app.post('/specimens/pdf')
    def specimen_pdf():
        kind = request.form.get('kind')
        if kind not in kinds:
            abort(400, description='Jenis spesimen tidak valid.')
        pdf = request.files.get('pdf')
        image = request.files.get('image')
        logo_id = request.form.get('logo_id', '')
        stamp_id = request.form.get('stamp_id', '')
        if logo_id:
            if kind != 'logo' or not logo_id.isascii() or not logo_id.isdecimal() or len(logo_id) > 18:
                abort(400, description='Pilihan logo tidak valid.')
            image_bytes = logo_record(int(logo_id), include_content=True)['content']
        elif stamp_id:
            if kind != 'stamp' or not stamp_id.isascii() or not stamp_id.isdecimal() or len(stamp_id) > 18:
                abort(400, description='Pilihan stempel tidak valid.')
            image_bytes = stamp_record(int(stamp_id), include_content=True)['content']
        elif image:
            image_bytes = image.read()
        else:
            image_bytes = b''
        if not pdf or not image_bytes:
            abort(400, description='Pilih PDF dan gambar spesimen PNG/JPG.')
        pdf_bytes = pdf.read()
        if len(pdf_bytes) > 10 * 1024 * 1024 or len(image_bytes) > 2 * 1024 * 1024:
            abort(400, description='Batas PDF 10 MB dan gambar 2 MB.')
        if not pdf_bytes.startswith(b'%PDF-'):
            abort(400, description='Dokumen harus berformat PDF.')
        try:
            x, y, width = (float(request.form.get(key, '')) for key in ('x', 'y', 'width'))
            number = int(request.form.get('number', '1'))
            if not all(math.isfinite(v) for v in (x, y, width)) or not (0 <= x < 100 and 0 <= y < 100 and 1 <= width <= 100):
                raise ValueError()
            specimen, _ = read_specimen(image_bytes)
            reader = PdfReader(io.BytesIO(pdf_bytes))
            if reader.is_encrypted:
                abort(400, description='Gunakan PDF tanpa kata sandi.')
            if not 1 <= len(reader.pages) <= 200 or not 1 <= number <= len(reader.pages):
                abort(400, description='Nomor halaman tidak tersedia atau PDF melebihi 200 halaman.')
            writer = PdfWriter(clone_from=reader)
            for index, page in enumerate(writer.pages):
                if request.form.get('all_pages') == '1' or index == number - 1:
                    if page.rotation:
                        page.transfer_rotation_to_content()
                    # Match PDF.js / browser viewers: render the intersection of
                    # CropBox and MediaBox, falling back to MediaBox when disjoint.
                    crop, media = page.cropbox, page.mediabox
                    bounds = (max(crop.left, media.left), max(crop.bottom, media.bottom),
                              min(crop.right, media.right), min(crop.top, media.top))
                    box = RectangleObject(bounds) if bounds[0] < bounds[2] and bounds[1] < bounds[3] else media
                    pw, ph = float(box.width), float(box.height)
                    iw = pw * width / 100
                    ih = iw * specimen.height / specimen.width
                    left, top = pw * x / 100, ph * y / 100
                    if left + iw > pw + .01 or top + ih > ph + .01:
                        abort(400, description='Spesimen melewati batas halaman. Kurangi ukuran atau ubah posisi.')
                    overlay = io.BytesIO()
                    drawing = canvas.Canvas(overlay, pagesize=(pw, ph))
                    drawing.drawImage(ImageReader(specimen), left, ph - top - ih,
                                      width=iw, height=ih, mask='auto')
                    drawing.save()
                    page.merge_transformed_page(PdfReader(io.BytesIO(overlay.getvalue())).pages[0],
                                                Transformation().translate(float(box.left), float(box.bottom)))
            output = io.BytesIO()
            writer.write(output)
        except (ValueError, TypeError, PdfReadError, UnidentifiedImageError, OSError,
                Image.DecompressionBombError, Image.DecompressionBombWarning, OverflowError):
            abort(400, description='PDF/gambar tidak dapat dibaca atau pengaturan tidak valid. Periksa file dan isian.')
        return Response(output.getvalue(), mimetype='application/pdf', headers={
            'Content-Disposition': 'attachment; filename="dokumen-spesimen.pdf"'})
