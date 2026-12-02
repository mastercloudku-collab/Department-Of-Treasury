"""Local, temporary PDF editing tools for the workspace."""
import difflib
import io
import json
import math
import re
import warnings
import zipfile
from decimal import Decimal, InvalidOperation

from flask import Response, abort, jsonify, request, send_file
from openpyxl import Workbook
from PIL import Image, ImageOps, UnidentifiedImageError
from pypdf import PdfReader, PdfWriter
from pypdf.errors import PdfReadError
from pypdf.generic import RectangleObject
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas
from werkzeug.exceptions import HTTPException

try:
    import pymupdf as fitz
except ImportError:
    fitz = None


MAX_PDF_BYTES = 10 * 1024 * 1024
MAX_PAGES = 200
MAX_SCREENING_UPLOAD_BYTES = 122 * 1024 * 1024
SCREENING_UPLOAD_FIELDS = {
    'fakturpajak': 'pdf', 'lampiranfakturbarang': 'pdf_compare',
    'rekapfakturbarang': 'source_rekap_faktur_barang', 'invoice': 'source_invoice',
    'suratpengantar': 'source_surat_pengantar', 'pospb': 'source_po_spb',
    'fakturbarang': 'source_faktur_barang', 'bap': 'source_bap', 'baop': 'source_baop',
    'bastb': 'source_bastb', 'rekapspj': 'source_rekap_spj', 'lampiranbastb': 'source_lampiran_bastb',
}


def _screening_source_key(value):
    return re.sub(r'[^a-z0-9]', '', str(value or '').casefold())


def _screening_source_search_key(value):
    key = _screening_source_key(value)
    if key in SCREENING_UPLOAD_FIELDS:
        return key
    return next((source for source in SCREENING_UPLOAD_FIELDS if source in key), key)


def _read_pdf(upload, password=''):
    if upload is None:
        abort(400, description='Pilih file PDF terlebih dahulu.')
    data = upload.read(MAX_PDF_BYTES + 1)
    if len(data) > MAX_PDF_BYTES:
        abort(400, description='Ukuran setiap PDF maksimal 10 MB.')
    if not data.startswith(b'%PDF-'):
        abort(400, description='File yang dipilih bukan PDF yang valid.')
    try:
        reader = PdfReader(io.BytesIO(data), strict=False)
        if reader.is_encrypted:
            if not password or not reader.decrypt(password):
                abort(400, description='PDF terkunci. Masukkan kata sandi yang benar.')
        if not 1 <= len(reader.pages) <= MAX_PAGES:
            abort(400, description='PDF harus memiliki 1 sampai 200 halaman.')
    except HTTPException:
        raise
    except (PdfReadError, ValueError, TypeError, OSError, KeyError, IndexError):
        abort(400, description='PDF tidak dapat dibuka. Periksa file atau kata sandinya.')
    return reader


def _page_numbers(value, count, allow_blank=False):
    raw = (value or '').strip()
    if not raw and allow_blank:
        return list(range(count))
    if not raw:
        abort(400, description='Isi nomor halaman, misalnya 1-3,5.')
    selected = []
    for token in raw.split(','):
        token = token.strip()
        match = re.fullmatch(r'(\d+)(?:\s*-\s*(\d+))?', token)
        if not match:
            abort(400, description='Format halaman tidak valid. Gunakan contoh 1-3,5.')
        first = int(match.group(1))
        last = int(match.group(2) or first)
        if first < 1 or last < first or last > count:
            abort(400, description=f'Nomor halaman harus berada di antara 1 dan {count}.')
        selected.extend(range(first - 1, last))
    if len(selected) != len(set(selected)):
        abort(400, description='Nomor halaman tidak boleh berulang.')
    return selected


def _writer_for(reader, indices=None):
    writer = PdfWriter()
    pages = range(len(reader.pages)) if indices is None else indices
    for index in pages:
        writer.add_page(reader.pages[index])
    if reader.metadata:
        metadata = {str(key): str(value) for key, value in reader.metadata.items()
                    if key and value is not None and str(key).startswith('/')}
        if metadata:
            writer.add_metadata(metadata)
    return writer


def _pdf_response(writer, filename='hasil-edit-pdf.pdf'):
    output = io.BytesIO()
    writer.write(output)
    return Response(output.getvalue(), mimetype='application/pdf', headers={
        'Content-Disposition': f'attachment; filename="{filename}"'})


def _overlay(page, draw):
    if page.rotation:
        page.transfer_rotation_to_content()
    box = page.mediabox
    width, height = float(box.width), float(box.height)
    if width <= 0 or height <= 0:
        abort(400, description='Ukuran halaman PDF tidak valid.')
    layer = io.BytesIO()
    sheet = canvas.Canvas(layer, pagesize=(width, height), pageCompression=1)
    draw(sheet, width, height)
    sheet.save()
    overlay_page = PdfReader(io.BytesIO(layer.getvalue())).pages[0]
    page.merge_transformed_page(overlay_page, (1, 0, 0, 1, float(box.left), float(box.bottom)))


def _download_text(text, filename, mime='text/plain; charset=utf-8'):
    return Response(text, mimetype=mime, headers={
        'Content-Disposition': f'attachment; filename="{filename}"'})


def _split_groups(raw, count):
    groups = [part.strip() for part in (raw or '').split(';') if part.strip()]
    if not groups or len(groups) > 50:
        abort(400, description='Pisahkan halaman per file dengan titik koma, contoh 1-2;3-5.')
    return [_page_numbers(group, count) for group in groups]


def _image_pdf(uploads):
    if not uploads or len(uploads) > 50:
        abort(400, description='Pilih 1 sampai 50 gambar JPG/PNG.')
    output = io.BytesIO()
    sheet = canvas.Canvas(output, pagesize=A4, pageCompression=1)
    for upload in uploads:
        data = upload.read(5 * 1024 * 1024 + 1)
        if len(data) > 5 * 1024 * 1024:
            abort(400, description='Ukuran setiap gambar maksimal 5 MB.')
        try:
            with warnings.catch_warnings():
                warnings.simplefilter('error', Image.DecompressionBombWarning)
                original = Image.open(io.BytesIO(data))
                if original.width * original.height > 16_000_000:
                    abort(400, description='Gambar maksimal 16 juta piksel.')
                original.load()
                image = ImageOps.exif_transpose(original).convert('RGB')
        except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError,
                Image.DecompressionBombWarning):
            abort(400, description='Gambar tidak dapat dibuka. Gunakan JPG atau PNG yang valid.')
        page_size = landscape(A4) if image.width > image.height else A4
        page_width, page_height = page_size
        sheet.setPageSize(page_size)
        scale = min((page_width - 36) / image.width, (page_height - 36) / image.height)
        draw_width, draw_height = image.width * scale, image.height * scale
        sheet.drawImage(ImageReader(image), (page_width - draw_width) / 2,
                        (page_height - draw_height) / 2, draw_width, draw_height,
                        preserveAspectRatio=True, anchor='c')
        sheet.showPage()
    sheet.save()
    output.seek(0)
    return Response(output.getvalue(), mimetype='application/pdf', headers={
        'Content-Disposition': 'attachment; filename="gambar-ke-pdf.pdf"'})


def _screening_label_alternatives(label):
    return [part.strip() for part in label.split('/') if part.strip()]


def _screening_label_match_is_exact(line, label, start, boundaries):
    for boundary in boundaries:
        if len(boundary) <= len(label):
            continue
        offset = boundary.find(label)
        if offset < 0:
            continue
        boundary_start = start - offset
        if boundary_start >= 0 and line[boundary_start:boundary_start + len(boundary)] == boundary:
            return False
    return True


def _normalise_screening_value(raw):
    value = re.sub(r'\s+', ' ', raw).strip().casefold()
    number = re.fullmatch(r'(?:rp\.?\s*)?(-?\d[\d.,]*\d|-?\d)', value, re.IGNORECASE)
    if not number:
        return value
    raw_number = number.group(1)
    if not any(separator in raw_number for separator in '.,'):
        return raw_number
    if ',' in raw_number and '.' in raw_number:
        normalized = raw_number.replace('.', '').replace(',', '.')
    elif ',' in raw_number:
        tail = raw_number.rsplit(',', 1)[1]
        normalized = raw_number.replace(',', '.') if len(tail) <= 2 else raw_number.replace(',', '')
    else:
        tail = raw_number.rsplit('.', 1)[1]
        normalized = raw_number.replace('.', '') if len(tail) == 3 else raw_number
    try:
        return format(Decimal(normalized).normalize(), 'f')
    except InvalidOperation:
        return value


def _screening_number_values(text, prefer_last=False):
    pattern = re.compile(r'(?<![\w])(?:Rp\.?\s*)?(-?\d+(?:[.,]\d+)*)(?:,-)?(?![\d.,]|\s*%)', re.IGNORECASE)
    matches = list(pattern.finditer(text))
    def has_currency(match):
        return (match.group(0).lstrip().casefold().startswith('rp') or
                re.search(r'\bRp\b[^\d]{0,32}$', text[max(0, match.start() - 36):match.start()], re.IGNORECASE))
    currency_matches = [match for match in matches if has_currency(match)]
    selected = currency_matches or matches
    selected = selected[-1:] if prefer_last else selected[:1]
    values = []
    for match in selected:
        raw = match.group(0).strip()
        if raw.endswith(',-'):
            raw = raw[:-2].rstrip()
        display = raw if raw.lstrip().casefold().startswith('rp') or not has_currency(match) else f'Rp {raw}'
        values.append((_normalise_screening_value(raw), display))
    return values


def _screening_values(text, label, boundaries=(), numeric_only=False, prefer_last=False,
                      allow_adjacent_numeric=False):
    lines = text.splitlines()
    values = []
    alternatives = _screening_label_alternatives(label)
    boundary_alternatives = sorted({alternative.casefold()
                                    for boundary in boundaries
                                    for alternative in _screening_label_alternatives(boundary)},
                                   key=len, reverse=True)
    for alternative in alternatives:
        for index, line in enumerate(lines):
            folded_line = line.casefold()
            search_from = 0
            start = -1
            while True:
                candidate_start = folded_line.find(alternative.casefold(), search_from)
                if candidate_start < 0:
                    break
                search_from = candidate_start + len(alternative)
                if _screening_label_match_is_exact(
                        folded_line, alternative.casefold(), candidate_start, boundary_alternatives):
                    start = candidate_start
                    break
            if start < 0:
                continue
            value_start = start + len(alternative)
            value_end = len(line)
            for boundary in boundary_alternatives:
                if boundary == alternative.casefold():
                    continue
                next_label = folded_line.find(boundary, value_start)
                if next_label >= 0:
                    value_end = min(value_end, next_label)
            raw = line[value_start:value_end].strip(' \t:=-–—')
            if numeric_only:
                numeric_values = _screening_number_values(raw, prefer_last=prefer_last)
                if not numeric_values and allow_adjacent_numeric:
                    following = []
                    for candidate in lines[index + 1:index + 5]:
                        folded_candidate = candidate.casefold()
                        if any(boundary in folded_candidate for boundary in boundary_alternatives):
                            break
                        following.append(candidate)
                    numeric_values = _screening_number_values('\n'.join([raw, *following]), prefer_last=prefer_last)
                values.extend(numeric_values)
                continue
            if not raw:
                raw = next((candidate.strip() for candidate in lines[index + 1:index + 3]
                            if candidate.strip() and not any(boundary in candidate.casefold()
                                                             for boundary in boundary_alternatives)), '')
            if raw:
                raw = re.sub(r'\s+', ' ', raw).strip(' \t:;')
                values.append((_normalise_screening_value(raw), raw))
    return values


def _screening_text(reader):
    return '\n'.join(page.extract_text(extraction_mode='layout') or '' for page in reader.pages)


def _screen_documents(uploads, raw_rules):
    try:
        rules = json.loads(raw_rules)
    except (ValueError, TypeError):
        abort(400, description='Aturan screening tidak valid. Simpan ulang aturan lalu coba lagi.')
    if not isinstance(rules, list) or not 1 <= len(rules) <= 100:
        abort(400, description='Tambahkan 1 sampai 100 aturan screening yang valid.')
    if any(not isinstance(rule, list) or len(rule) != 6 for rule in rules):
        abort(400, description='Format aturan screening tidak valid.')
    rules = [rule for rule in rules if any(str(value).strip() for value in rule)]
    if not rules:
        abort(400, description='Isi minimal satu aturan screening.')
    source_uploads = {key: uploads.get(field) for key, field in SCREENING_UPLOAD_FIELDS.items()}
    source_uploads = {key: upload for key, upload in source_uploads.items() if upload and upload.filename}
    for upload in source_uploads.values():
        if upload and upload.filename:
            upload.stream.seek(0, 2)
            size = upload.stream.tell()
            upload.stream.seek(0)
            if size > MAX_PDF_BYTES:
                abort(400, description='Ukuran setiap PDF maksimal 10 MB.')
    text_by_file = {}

    def text_for_file(field_name, upload):
        if field_name not in text_by_file:
            text = _screening_text(_read_pdf(upload))
            if not text.strip():
                text_by_file[field_name] = ''
            else:
                text_by_file[field_name] = text
        return text_by_file[field_name]

    def text_for_source(source_name):
        source_key = _screening_source_search_key(source_name)
        upload = source_uploads.get(source_key)
        if not upload:
            return None
        text = text_for_file(SCREENING_UPLOAD_FIELDS[source_key], upload)
        if not text:
            abort(400, description=f'PDF sumber "{source_name}" tidak memiliki teks yang dapat dibaca. PDF hasil pindai memerlukan OCR.')
        return source_key, text

    results = []
    for index, rule in enumerate(rules, 1):
        left_label, right_label = str(rule[1]).strip()[:120], str(rule[4]).strip()[:120]
        if not left_label or not right_label:
            abort(400, description=f'Isi label pada kedua dokumen untuk aturan baris {index}.')
        left_source = text_for_source(rule[0])
        right_source = text_for_source(rule[3])
        if not left_source or not right_source:
            continue
        left_source_key, left_text = left_source
        right_source_key, right_text = right_source
        left_boundaries = [str(item[1]).strip()[:120] for item in rules
                           if _screening_source_key(item[0]) == left_source_key and str(item[1]).strip()]
        right_boundaries = [str(item[4]).strip()[:120] for item in rules
                            if _screening_source_key(item[3]) == right_source_key and str(item[4]).strip()]
        left_values = _screening_values(left_text, left_label, left_boundaries)
        numeric_left = any(term in str(rule[2]).casefold() for term in ('nilai', 'nominal', 'jumlah', 'angka', 'amount', 'total'))
        numeric_right = any(term in str(rule[5]).casefold() for term in ('nilai', 'nominal', 'jumlah', 'angka', 'amount', 'total'))
        if numeric_left:
            left_values = _screening_values(
                left_text, left_label, left_boundaries, numeric_only=True,
                allow_adjacent_numeric=left_source_key != 'fakturpajak')
        right_values = _screening_values(
            right_text, right_label, right_boundaries, numeric_only=numeric_right,
            prefer_last='sub total per distributor' in right_label.casefold(),
            allow_adjacent_numeric=right_source_key != 'fakturpajak')
        left_numbers = {value for value, _ in left_values}
        right_numbers = {value for value, _ in right_values}
        shared_numbers = left_numbers & right_numbers
        status = ('missing' if not left_values or not right_values else
                  'match' if shared_numbers else 'mismatch')
        match_percent = (round(len(shared_numbers) / len(left_numbers | right_numbers) * 100, 2)
                         if left_numbers and right_numbers else 0)
        left_display_values = {}
        right_display_values = {}
        for value, raw in left_values:
            left_display_values.setdefault(value, raw)
        for value, raw in right_values:
            right_display_values.setdefault(value, raw)
        left_display = ', '.join(left_display_values.values()) or '—'
        right_display = ', '.join(right_display_values.values()) or '—'
        results.append({'number': index, 'name': str(rule[0]).strip() or 'Aturan',
                        'left_source': str(rule[0]).strip() or 'Dokumen 1',
                        'right_source': str(rule[3]).strip() or 'Dokumen 2', 'status': status,
                        'left_label': left_label, 'left_value': left_display,
                        'right_label': right_label, 'right_value': right_display,
                        'match_percent': match_percent})
    if not results:
        abort(400, description='Tidak ada aturan yang sumber PDF-nya ditemukan. Unggah dokumen sesuai sumber yang dipilih pada aturan.')
    return jsonify({'results': results})


def register_pdf_editor(app):
    @app.get('/pdf-editor/document-screening-template.xlsx')
    def document_screening_template():
        workbook = Workbook()
        sheet = workbook.active
        sheet.title = 'Document Screening'
        sheet.append(['No.', 'Jenis', 'Text yang di screening (PDF 1)', 'Yang dicocokkan adalah',
                      'Di Cocokan dengan', 'Text yang di screening (PDF 2)', 'Yang dicocokkan adalah'])
        for row in ((1, 'Faktur Pajak', 'Harga Jual / Penggantian / Uang Muka / Termin', 'nilainya pada baris label',
                     'Lampiran faktur barang', 'Sub Total Per Distributor', 'nilainya'),
                    (2, 'Faktur Pajak', 'Dasar Pengenaan Pajak', 'nilainya', 'Lampiran faktur barang', 'DPP', 'nilainya'),
                    (3, 'Faktur Pajak', 'Jumlah PPN (Pajak Pertambahan Nilai)', 'nilainya',
                     'Lampiran faktur barang', 'Pajak Pertambahan Nilai 12%', 'nilainya'),
                    (4, 'Faktur Pajak', 'Harga Jual / Penggantian / Uang Muka / Termin', 'nilainya pada baris label',
                     'Rekap Faktur Barang', 'Grand Total', 'nilainya'),
                    (5, 'Faktur Pajak', 'Dasar Pengenaan Pajak', 'nilainya', 'Rekap Faktur Barang', 'DPP', 'nilainya'),
                    (6, 'Faktur Pajak', 'Jumlah PPN (Pajak Pertambahan Nilai)', 'nilainya',
                     'Rekap Faktur Barang', 'PPN 12 %', 'nilainya'),
                    (7, 'Invoice', 'HARGA JUAL', 'nilainya', 'Faktur Pajak',
                     'Harga Jual / Penggantian / Uang Muka / Termin', 'nilainya pada baris label'),
                    (8, 'Invoice', 'DPP', 'nilainya', 'Faktur Pajak', 'Dasar Pengenaan Pajak', 'nilainya'),
                    (9, 'Invoice', 'PPN 12%', 'nilainya', 'Faktur Pajak',
                     'Jumlah PPN (Pajak Pertambahan Nilai)', 'nilainya'),
                    (10, 'Surat Pengantar', 'Nilai Tagihan', 'nilainya', 'Invoice',
                     'Terbilang', 'nilainya')):
            sheet.append(row)
        sheet.freeze_panes = 'A2'
        for column, width in enumerate((8, 22, 46, 24, 28, 38, 24), 1):
            sheet.column_dimensions[chr(64 + column)].width = width
        output = io.BytesIO()
        workbook.save(output)
        output.seek(0)
        return send_file(output, as_attachment=True, download_name='Template_Document_Screening.xlsx',
                         mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')

    @app.post('/pdf-editor/process')
    def pdf_editor_process():
        request.max_content_length = MAX_SCREENING_UPLOAD_BYTES
        action = request.form.get('action', '')
        if action == 'image_to_pdf':
            return _image_pdf(request.files.getlist('images'))

        if action == 'document_screening':
            return _screen_documents(request.files,
                                     request.form.get('screening_rules', ''))

        if action == 'edit_text':
            if fitz is None:
                abort(503, description='Editor teks PDF belum siap. Pasang PyMuPDF pada virtualenv aplikasi.')
            upload = request.files.get('pdf')
            if upload is None:
                abort(400, description='Pilih file PDF terlebih dahulu.')
            data = upload.read(MAX_PDF_BYTES + 1)
            if len(data) > MAX_PDF_BYTES:
                abort(400, description='Ukuran PDF maksimal 10 MB.')
            old_text = request.form.get('find_text', '').strip()
            replacement = request.form.get('replacement', '')[:500]
            if not data.startswith(b'%PDF-') or not old_text or len(old_text) > 200:
                abort(400, description='Pilih PDF yang valid dan isi teks yang akan dihapus atau diganti (maks. 200 karakter).')
            try:
                document = fitz.open(stream=data, filetype='pdf')
                if document.is_encrypted or not 1 <= document.page_count <= MAX_PAGES:
                    abort(400, description='PDF terkunci atau jumlah halaman tidak didukung.')
                raw_location = request.form.get('edit_location', '').strip()
                matches = []
                if raw_location:
                    try:
                        location = json.loads(raw_location)
                        page_index = location['page']
                        coordinates = location['rect']
                        if (not isinstance(page_index, int) or isinstance(page_index, bool) or
                                not 0 <= page_index < document.page_count or
                                not isinstance(coordinates, list) or len(coordinates) != 4 or
                                not all(isinstance(value, (int, float)) and math.isfinite(value) for value in coordinates)):
                            raise ValueError
                        page = document[page_index]
                        rect = fitz.Rect(coordinates) * page.transformation_matrix
                        rect &= page.rect
                        if rect.is_empty or rect.width < 1 or rect.height < 1:
                            abort(400, description='Teks di lokasi yang dipilih tidak dapat diedit. Pilih teks lain.')
                        nearby = page.search_for(old_text)
                        if nearby:
                            rect = min(nearby, key=lambda candidate:
                                       (candidate.x0 - rect.x0) ** 2 + (candidate.y0 - rect.y0) ** 2)
                        matches.append((page, rect))
                    except HTTPException:
                        raise
                    except (KeyError, TypeError, ValueError, json.JSONDecodeError):
                        abort(400, description='Lokasi teks tidak valid. Pilih ulang teks pada pratinjau.')
                else:
                    for page in document:
                        for rect in page.search_for(old_text):
                            matches.append((page, rect))
                if not matches:
                    abort(400, description='Teks tidak ditemukan. Pastikan PDF memiliki teks yang bisa dipilih.')
                for page, rect in matches:
                    page.add_redact_annot(rect, fill=False)
                for page in document:
                    page.apply_redactions(images=0, graphics=0)
                if replacement:
                    for page, rect in matches:
                        remaining = page.insert_textbox(rect, replacement,
                                                        fontsize=max(6, min(12, rect.height * .75)), color=(0, 0, 0))
                        if remaining < 0:
                            abort(400, description='Teks pengganti tidak muat di lokasi ini. Gunakan teks yang lebih pendek.')
                output = io.BytesIO(document.tobytes(garbage=4, deflate=True))
                document.close()
                return send_file(output, as_attachment=True, download_name='pdf-edit-text.pdf', mimetype='application/pdf')
            except HTTPException:
                raise
            except Exception:
                abort(400, description='Teks PDF ini tidak dapat diedit dengan aman. File asli tidak diubah.')

        password = request.form.get('password', '')[:256]
        if action == 'merge':
            primary = request.files.get('pdf')
            following = request.files.getlist('pdfs')
            uploads = ([primary, *following] if primary and primary.filename else following)
            uploads = [upload for upload in uploads if upload and upload.filename]
            if not 2 <= len(uploads) <= 10:
                abort(400, description='Gabungkan 2 sampai 10 file PDF sekaligus.')
            writer = PdfWriter()
            for upload in uploads:
                other = _read_pdf(upload)
                writer.append_pages_from_reader(other)
            return _pdf_response(writer, 'gabungan-pdf.pdf')

        reader = _read_pdf(request.files.get('pdf'), password)
        page_count = len(reader.pages)

        if action == 'split':
            groups = _split_groups(request.form.get('groups'), page_count)
            archive = io.BytesIO()
            with zipfile.ZipFile(archive, 'w', compression=zipfile.ZIP_DEFLATED) as bundle:
                for index, pages in enumerate(groups, start=1):
                    bundle.writestr(f'bagian-{index}.pdf', _pdf_response(_writer_for(reader, pages)).get_data())
            return Response(archive.getvalue(), mimetype='application/zip', headers={
                'Content-Disposition': 'attachment; filename="pdf-terpisah.zip"'})

        if action in ('delete_pages', 'extract_pages', 'organize'):
            selected = _page_numbers(request.form.get('pages'), page_count)
            if action == 'delete_pages':
                selected_set = set(selected)
                kept = [index for index in range(page_count) if index not in selected_set]
                if not kept:
                    abort(400, description='PDF tidak boleh kosong. Sisakan minimal satu halaman.')
                selected = kept
            elif action == 'organize' and (len(selected) != page_count or set(selected) != set(range(page_count))):
                abort(400, description='Atur PDF harus mencantumkan semua halaman tepat satu kali.')
            return _pdf_response(_writer_for(reader, selected), {
                'delete_pages': 'halaman-dihapus.pdf', 'extract_pages': 'halaman-diekstrak.pdf',
                'organize': 'halaman-diatur.pdf'}[action])

        if action == 'rotate':
            pages = _page_numbers(request.form.get('pages'), page_count, allow_blank=True)
            degrees = request.form.get('degrees', '90')
            if degrees not in ('90', '180', '270'):
                abort(400, description='Pilih rotasi 90, 180, atau 270 derajat.')
            writer = _writer_for(reader)
            for index in pages:
                writer.pages[index].rotate(int(degrees))
            return _pdf_response(writer, 'pdf-diputar.pdf')

        if action == 'page_numbers':
            start = request.form.get('start', '1')
            if not start.isdecimal() or not 1 <= int(start) <= 999999:
                abort(400, description='Nomor awal harus antara 1 dan 999999.')
            writer = _writer_for(reader)
            for index, page in enumerate(writer.pages):
                _overlay(page, lambda sheet, width, height, number=int(start) + index:
                         (sheet.setFont('Helvetica', 10), sheet.drawCentredString(width / 2, 18, str(number))))
            return _pdf_response(writer, 'pdf-dengan-nomor-halaman.pdf')

        if action == 'watermark':
            text = request.form.get('text', '').strip()[:120]
            try:
                opacity = float(request.form.get('opacity', '.2'))
                angle = float(request.form.get('angle', '45'))
            except ValueError:
                abort(400, description='Transparansi atau sudut tanda air tidak valid.')
            if not text or not 0.05 <= opacity <= 0.8 or not -180 <= angle <= 180:
                abort(400, description='Isi tanda air, transparansi 0,05–0,8, dan sudut -180–180 derajat.')
            writer = _writer_for(reader)
            def draw_watermark(sheet, width, height):
                sheet.saveState()
                sheet.setFillAlpha(opacity)
                sheet.setFillColorRGB(.35, .35, .35)
                sheet.setFont('Helvetica-Bold', max(18, min(48, width / 12)))
                sheet.translate(width / 2, height / 2)
                sheet.rotate(angle)
                sheet.drawCentredString(0, 0, text)
                sheet.restoreState()
            for page in writer.pages:
                _overlay(page, draw_watermark)
            return _pdf_response(writer, 'pdf-dengan-tanda-air.pdf')

        if action == 'crop':
            pages = _page_numbers(request.form.get('pages'), page_count, allow_blank=True)
            try:
                margins = [float(request.form.get(name, '0')) * 72 / 25.4
                           for name in ('left', 'top', 'right', 'bottom')]
            except ValueError:
                abort(400, description='Margin potong harus berupa angka milimeter.')
            if any(value < 0 or value > 500 for value in margins):
                abort(400, description='Margin potong harus antara 0 dan 500 mm.')
            writer = _writer_for(reader)
            left_margin, top_margin, right_margin, bottom_margin = margins
            for index in pages:
                page = writer.pages[index]
                box = page.cropbox
                left, bottom, right, top = map(float, (box.left, box.bottom, box.right, box.top))
                bounds = (left + left_margin, bottom + bottom_margin,
                          right - right_margin, top - top_margin)
                if bounds[0] >= bounds[2] or bounds[1] >= bounds[3]:
                    abort(400, description='Margin terlalu besar dan menyisakan area halaman kosong.')
                page.cropbox = RectangleObject(bounds)
            return _pdf_response(writer, 'pdf-dipotong.pdf')

        if action == 'add_text':
            text = request.form.get('text', '').strip()[:500]
            page_raw = request.form.get('page', '1')
            try:
                x = float(request.form.get('x', '50'))
                y = float(request.form.get('y', '50'))
                size = float(request.form.get('size', '12'))
            except ValueError:
                abort(400, description='Posisi dan ukuran teks harus berupa angka.')
            if not text or not page_raw.isdecimal() or not 1 <= int(page_raw) <= page_count or not (0 <= x <= 100 and 0 <= y <= 100 and 6 <= size <= 72):
                abort(400, description='Periksa teks, halaman, posisi 0–100%, dan ukuran 6–72 pt.')
            writer = _writer_for(reader)
            def draw_text(sheet, width, height):
                sheet.setFillColorRGB(0, 0, 0)
                sheet.setFont('Helvetica', size)
                text_y = height * (1 - y / 100)
                for line in text.splitlines()[:12]:
                    sheet.drawString(width * x / 100, text_y, line[:120])
                    text_y -= size * 1.35
            _overlay(writer.pages[int(page_raw) - 1], draw_text)
            return _pdf_response(writer, 'pdf-dengan-teks.pdf')

        if action == 'fill_form':
            try:
                fields = json.loads(request.form.get('form_values', '{}'))
            except (ValueError, TypeError):
                abort(400, description='Isian formulir PDF tidak valid.')
            available = reader.get_fields() or {}
            if not available:
                abort(400, description='PDF ini tidak memiliki field formulir yang dapat diisi.')
            if not isinstance(fields, dict) or not fields or len(fields) > 200 or any(key not in available for key in fields):
                abort(400, description='Pilih field formulir PDF yang tersedia dan isi nilainya.')
            writer = PdfWriter(clone_from=reader)
            for page in writer.pages:
                writer.update_page_form_field_values(page, fields, auto_regenerate=False)
            return _pdf_response(writer, 'formulir-pdf-terisi.pdf')

        if action == 'protect':
            user_password = request.form.get('user_password', '')
            owner_password = request.form.get('owner_password', '')
            if not 8 <= len(user_password) <= 256 or not 8 <= len(owner_password) <= 256:
                abort(400, description='Kata sandi pengguna dan pemilik harus berisi 8–256 karakter.')
            writer = _writer_for(reader)
            writer.encrypt(user_password=user_password, owner_password=owner_password, algorithm='AES-256')
            return _pdf_response(writer, 'pdf-terkunci.pdf')

        if action == 'unlock':
            if not password:
                abort(400, description='Masukkan kata sandi PDF yang akan dibuka.')
            return _pdf_response(_writer_for(reader), 'pdf-tanpa-kata-sandi.pdf')

        if action == 'compress':
            writer = PdfWriter(clone_from=reader)
            for page in writer.pages:
                page.compress_content_streams(level=9)
            writer.compress_identical_objects(remove_identicals=True, remove_orphans=True)
            return _pdf_response(writer, 'pdf-terkompres.pdf')

        if action == 'repair':
            return _pdf_response(_writer_for(reader), 'pdf-diperbaiki.pdf')

        if action == 'pdf_to_markdown':
            sections = []
            for index, page in enumerate(reader.pages, start=1):
                sections.append(f'# Halaman {index}\n\n{page.extract_text() or ""}'.rstrip())
            return _download_text('\n\n'.join(sections) + '\n', 'pdf-ke-markdown.md', 'text/markdown; charset=utf-8')

        if action == 'compare':
            other = _read_pdf(request.files.get('pdf_compare'))
            left_text = '\n'.join(page.extract_text() or '' for page in reader.pages).splitlines()
            right_text = '\n'.join(page.extract_text() or '' for page in other.pages).splitlines()
            difference = list(difflib.unified_diff(left_text, right_text, fromfile='PDF 1', tofile='PDF 2', lineterm=''))
            if not difference:
                return Response('Tidak ditemukan perbedaan teks yang terbaca.', mimetype='text/plain; charset=utf-8')
            return Response('\n'.join(difference[:10000]), mimetype='text/plain; charset=utf-8')

        abort(400, description='Fitur PDF tidak dikenal.')

    @app.post('/pdf-editor/form-fields')
    def pdf_editor_form_fields():
        reader = _read_pdf(request.files.get('pdf'), request.form.get('password', '')[:256])
        fields = reader.get_fields() or {}
        return jsonify({'fields': [{'name': name, 'type': str(field.get('/FT', '')),
                                   'value': str(field.get('/V', '') or '')[:500]}
                                  for name, field in fields.items()]})
