"""Editable FAQ assistant with text and file attachments stored in SQLite."""
import io
import json
import re
import unicodedata
from pathlib import Path
from zipfile import BadZipFile

from flask import abort, flash, g, jsonify, redirect, request, send_file, session, url_for
from PIL import Image, UnidentifiedImageError
from werkzeug.utils import secure_filename
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils.exceptions import InvalidFileException


ALLOWED_EXTENSIONS = {'.png', '.jpg', '.jpeg', '.webp', '.gif', '.pdf', '.doc', '.docx',
                      '.xls', '.xlsx', '.ppt', '.pptx', '.txt', '.csv'}
INLINE_IMAGE_TYPES = {'image/png', 'image/jpeg', 'image/webp', 'image/gif'}
MAX_ATTACHMENT_SIZE = 8 * 1024 * 1024
MAX_ATTACHMENTS = 5


def init_chatbot_tables(db):
    db.execute('''CREATE TABLE IF NOT EXISTS chatbot_entries (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        question TEXT NOT NULL,
        answer TEXT NOT NULL DEFAULT '',
        keywords TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)''')
    db.execute('''CREATE TABLE IF NOT EXISTS chatbot_entry_groups (
        entry_id INTEGER PRIMARY KEY REFERENCES chatbot_entries(id) ON DELETE CASCADE,
        group_name TEXT NOT NULL DEFAULT '')''')
    db.execute('''CREATE TABLE IF NOT EXISTS chatbot_attachments (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        entry_id INTEGER NOT NULL REFERENCES chatbot_entries(id) ON DELETE CASCADE,
        filename TEXT NOT NULL,
        mimetype TEXT NOT NULL,
        size INTEGER NOT NULL,
        data BLOB NOT NULL,
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)''')
    db.execute('CREATE INDEX IF NOT EXISTS chatbot_attachments_entry ON chatbot_attachments(entry_id)')
    db.execute('''CREATE TABLE IF NOT EXISTS chatbot_usage (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_key TEXT NOT NULL,
        username TEXT NOT NULL,
        event_type TEXT NOT NULL CHECK(event_type IN ('access', 'question')),
        question TEXT NOT NULL DEFAULT '',
        result TEXT NOT NULL DEFAULT '',
        answer_count INTEGER NOT NULL DEFAULT 0,
        matched_entry_ids TEXT NOT NULL DEFAULT '[]',
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)''')
    # Timestamp strings fit in 32 characters. MariaDB needs a prefix for TEXT indexes.
    created_at_index = 'created_at(32)' if getattr(db, 'is_mariadb', False) else 'created_at'
    db.execute(f'CREATE INDEX IF NOT EXISTS chatbot_usage_recent ON chatbot_usage({created_at_index}, id)')
    db.execute('PRAGMA foreign_keys=ON')


def _attachments(db, entry_id):
    return [dict(row) for row in db.execute(
        'SELECT id, filename, mimetype, size FROM chatbot_attachments WHERE entry_id=? ORDER BY id',
        (entry_id,)).fetchall()]


def _save_group(db, entry_id, group_name):
    db.execute('DELETE FROM chatbot_entry_groups WHERE entry_id=?', (entry_id,))
    if group_name:
        db.execute('INSERT INTO chatbot_entry_groups(entry_id,group_name) VALUES (?,?)',
                   (entry_id, group_name))


def make_chatbot_view(db, edit_id=None):
    entries = []
    for row in db.execute('''SELECT e.id, e.question, e.answer, e.keywords, e.created_at,
            COALESCE(g.group_name, '') AS group_name
            FROM chatbot_entries e LEFT JOIN chatbot_entry_groups g ON g.entry_id=e.id
            ORDER BY e.updated_at DESC, e.id DESC'''):
        entry = dict(row)
        entry['attachments'] = _attachments(db, entry['id'])
        entries.append(entry)
    editing = next((entry for entry in entries if entry['id'] == edit_id), None)
    if edit_id is not None and editing is None:
        abort(404)
    totals = db.execute('''SELECT
        COALESCE(SUM(CASE WHEN event_type='access' THEN 1 ELSE 0 END), 0) AS accesses,
        COALESCE(SUM(CASE WHEN event_type='question' AND result='answered' THEN 1 ELSE 0 END), 0) AS answered,
        COALESCE(SUM(CASE WHEN event_type='question' AND result='unanswered' THEN 1 ELSE 0 END), 0) AS unanswered
        FROM chatbot_usage''').fetchone()
    by_user = [dict(row) for row in db.execute('''SELECT user_key, username,
        SUM(CASE WHEN event_type='access' THEN 1 ELSE 0 END) AS accesses,
        SUM(CASE WHEN event_type='question' AND result='answered' THEN 1 ELSE 0 END) AS answered,
        SUM(CASE WHEN event_type='question' AND result='unanswered' THEN 1 ELSE 0 END) AS unanswered,
        MAX(created_at) AS last_seen
        FROM chatbot_usage GROUP BY user_key, username ORDER BY accesses DESC, last_seen DESC LIMIT 100''').fetchall()]
    recent_usage = [dict(row) for row in db.execute('''SELECT username, event_type, question,
        result, answer_count, created_at FROM chatbot_usage ORDER BY id DESC LIMIT 100''').fetchall()]
    return {'entries': entries, 'editing': editing,
            'analytics': {'accesses': int(totals['accesses'] or 0),
                          'answered': int(totals['answered'] or 0),
                          'unanswered': int(totals['unanswered'] or 0),
                          'by_user': by_user, 'recent': recent_usage}}


def _record_usage(db, event_type, question='', result='', answer_count=0, matched_ids=()):
    user = getattr(g, 'user', None)
    source = session.get('auth_source', 'owner')
    user_id = session.get('user_id')
    username = (user['username'] if user is not None and 'username' in user.keys()
                else 'Pengguna lokal' if user_id else 'Pengguna')
    user_key = f'{source}:{user_id}' if user_id is not None else f'{source}:{username}'
    with db:
        db.execute('''INSERT INTO chatbot_usage
            (user_key, username, event_type, question, result, answer_count, matched_entry_ids)
            VALUES (?, ?, ?, ?, ?, ?, ?)''',
            (user_key, username, event_type, question, result, answer_count,
             json.dumps(list(matched_ids), separators=(',', ':'))))


def _normalise(text):
    text = unicodedata.normalize('NFKC', text or '').casefold()
    return ' '.join(re.findall(r'[\w]+', text, flags=re.UNICODE))


def _tokens(text):
    return {word for word in re.findall(r'[\w]+', _normalise(text), flags=re.UNICODE) if len(word) > 1}


def _answer_matches(db, question):
    normalized = _normalise(question)
    words = _tokens(question)
    if not normalized or not words:
        return []
    scored = []
    rows = db.execute('''SELECT e.id,e.question,e.answer,e.keywords,COALESCE(g.group_name,'') AS group_name
        FROM chatbot_entries e LEFT JOIN chatbot_entry_groups g ON g.entry_id=e.id''').fetchall()
    for row in rows:
        candidate = dict(row)
        normalized_question = _normalise(candidate['question'])
        match_text = candidate['question'] + ' ' + candidate['keywords'] + ' ' + candidate['group_name']
        candidate_words = _tokens(match_text)
        overlap = len(words & candidate_words)
        score = overlap / len(words)
        if normalized == normalized_question:
            score = 1.0
        elif normalized_question and (normalized in normalized_question or normalized_question in normalized):
            score = max(score, .85)
        if score >= .34:
            candidate['score'] = score
            candidate['attachments'] = _attachments(db, candidate['id'])
            scored.append(candidate)
    scored.sort(key=lambda item: (item['score'], item['id']), reverse=True)
    best = scored[:3]
    for result in best:
        for attachment in result['attachments']:
            attachment['url'] = url_for('chatbot_attachment', attachment_id=attachment['id'])
    return best


def _read_uploads(files):
    uploads = [item for item in files if item and item.filename]
    if len(uploads) > MAX_ATTACHMENTS:
        raise ValueError(f'Maksimal {MAX_ATTACHMENTS} lampiran untuk satu jawaban.')
    result = []
    for upload in uploads:
        filename = secure_filename(Path(upload.filename).name)
        suffix = Path(filename).suffix.lower()
        if not filename or suffix not in ALLOWED_EXTENSIONS:
            raise ValueError('Jenis file tidak didukung. Gunakan gambar, PDF, Office, TXT, atau CSV.')
        data = upload.read(MAX_ATTACHMENT_SIZE + 1)
        if not data or len(data) > MAX_ATTACHMENT_SIZE:
            raise ValueError('Ukuran setiap lampiran maksimal 8 MB dan file tidak boleh kosong.')
        mimetype = upload.mimetype or 'application/octet-stream'
        if suffix in {'.png', '.jpg', '.jpeg', '.webp', '.gif'}:
            try:
                with Image.open(io.BytesIO(data)) as image:
                    image.verify()
                with Image.open(io.BytesIO(data)) as image:
                    mimetype = Image.MIME.get(image.format, mimetype)
            except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError):
                raise ValueError(f'File {filename} bukan gambar yang valid.') from None
        else:
            mimetype = {
                '.pdf': 'application/pdf', '.doc': 'application/msword',
                '.docx': 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
                '.xls': 'application/vnd.ms-excel',
                '.xlsx': 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
                '.ppt': 'application/vnd.ms-powerpoint',
                '.pptx': 'application/vnd.openxmlformats-officedocument.presentationml.presentation',
                '.txt': 'text/plain', '.csv': 'text/csv',
            }[suffix]
        result.append((filename, mimetype, len(data), data))
    return result


def register_chatbot(app, get_db):
    @app.get('/chatbot/template.xlsx')
    def chatbot_template_download():
        db = get_db()
        workbook = Workbook()
        sheet = workbook.active
        sheet.title = 'Database Chat Bot'
        headers = ['Tanggal Update', 'Group', 'Pertanyaan', 'Kata kunci pencarian', 'Jawaban', 'File Upload']
        sheet.append(headers)
        for cell in sheet[1]:
            cell.font = Font(bold=True, color='FFFFFF')
            cell.fill = PatternFill('solid', fgColor='174D83')
            cell.alignment = Alignment(vertical='center')
        for row in db.execute('''SELECT e.updated_at, COALESCE(g.group_name, '') AS group_name,
                e.question, e.keywords, e.answer,
                GROUP_CONCAT(a.filename, '; ') AS filenames
                FROM chatbot_entries e
                LEFT JOIN chatbot_entry_groups g ON g.entry_id=e.id
                LEFT JOIN chatbot_attachments a ON a.entry_id=e.id
                GROUP BY e.id, g.group_name ORDER BY e.updated_at DESC, e.id DESC'''):
            sheet.append([row['updated_at'], row['group_name'], row['question'], row['keywords'],
                          row['answer'], row['filenames'] or ''])
        for column, width in {'A': 22, 'B': 26, 'C': 38, 'D': 38, 'E': 70, 'F': 48}.items():
            sheet.column_dimensions[column].width = width
        sheet.freeze_panes = 'A2'
        sheet.auto_filter.ref = sheet.dimensions
        guide = workbook.create_sheet('Panduan')
        guide.append(['Panduan unggah database Chat Bot'])
        guide.append(['Isi Group, Pertanyaan, Kata kunci pencarian, dan Jawaban. Tanggal Update bersifat informasi.'])
        guide.append(['Baris dengan pertanyaan yang sudah ada akan memperbarui data; pertanyaan baru akan ditambahkan.'])
        guide.append(['File Upload bersifat opsional. Jika digunakan, isi nama file lampiran dan pisahkan beberapa nama dengan titik koma.'])
        guide.append(['Lampiran yang ingin disimpan perlu dipilih juga pada kolom Lampiran saat unggah. Maksimal 5 file per jawaban.'])
        guide.column_dimensions['A'].width = 110
        output = io.BytesIO()
        workbook.save(output)
        output.seek(0)
        return send_file(output, as_attachment=True, download_name='Template_Database_Chat_Bot.xlsx',
                         mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')

    @app.post('/chatbot/template/import')
    def chatbot_template_import():
        workbook_file = request.files.get('workbook')
        if not workbook_file or not workbook_file.filename or Path(workbook_file.filename).suffix.lower() != '.xlsx':
            flash('Pilih file template Excel .xlsx yang akan diunggah.', 'error')
            return redirect(url_for('index', page='chatbot'), code=303)
        try:
            upload_files = _read_uploads(request.files.getlist('attachments'))
            attachment_map = {item[0].casefold(): item for item in upload_files}
            if len(attachment_map) != len(upload_files):
                raise ValueError('Nama file lampiran harus berbeda agar dapat dicocokkan dengan kolom File Upload.')
            workbook = load_workbook(workbook_file, read_only=True, data_only=True)
            sheet = workbook['Database Chat Bot'] if 'Database Chat Bot' in workbook.sheetnames else workbook.active
            header = [str(value or '').strip().casefold() for value in next(sheet.iter_rows(min_row=1, max_row=1, values_only=True))]
            required = {'group', 'pertanyaan', 'kata kunci pencarian', 'jawaban'}
            if not required.issubset(header):
                raise ValueError('Kolom template tidak sesuai. Unduh template terbaru lalu isi kembali.')
            positions = {name: header.index(name) for name in header if name}
            records = []
            for row_number, values in enumerate(sheet.iter_rows(min_row=2, values_only=True), start=2):
                question = str(values[positions['pertanyaan']] or '').strip() if positions['pertanyaan'] < len(values) else ''
                group_name = str(values[positions['group']] or '').strip() if positions['group'] < len(values) else ''
                keywords = str(values[positions['kata kunci pencarian']] or '').strip() if positions['kata kunci pencarian'] < len(values) else ''
                answer = str(values[positions['jawaban']] or '').strip() if positions['jawaban'] < len(values) else ''
                files_cell = values[positions['file upload']] if 'file upload' in positions and positions['file upload'] < len(values) else ''
                filenames = [secure_filename(Path(name.strip()).name).casefold() for name in str(files_cell or '').split(';') if name.strip()]
                if not question and not group_name and not keywords and not answer and not filenames:
                    continue
                if not question or len(group_name) > 120 or len(question) > 300 or len(keywords) > 1000 or len(answer) > 12000:
                    raise ValueError(f'Periksa baris {row_number}: pertanyaan wajib diisi; batas Group 120, pertanyaan 300, kata kunci 1.000, jawaban 12.000 karakter.')
                if len(filenames) > MAX_ATTACHMENTS:
                    raise ValueError(f'Baris {row_number}: maksimal {MAX_ATTACHMENTS} lampiran untuk satu jawaban.')
                # File Upload is optional; only persist listed files that were actually selected.
                records.append((question, group_name, keywords, answer,
                                [attachment_map[name] for name in filenames if name in attachment_map]))
            workbook.close()
            if not records:
                raise ValueError('Template tidak berisi baris pertanyaan dan jawaban.')
            if len(records) > 1000:
                raise ValueError('Maksimal 1.000 baris dapat diimpor sekali unggah.')
            db = get_db()
            added = updated = attached = 0
            with db:
                for question, group_name, keywords, answer, files in records:
                    existing = db.execute('SELECT id FROM chatbot_entries WHERE lower(question)=lower(?)', (question,)).fetchone()
                    if existing:
                        entry_id = existing['id']
                        db.execute('''UPDATE chatbot_entries SET question=?, keywords=?, answer=?,
                            updated_at=CURRENT_TIMESTAMP WHERE id=?''', (question, keywords, answer, entry_id))
                        updated += 1
                    else:
                        cursor = db.execute('INSERT INTO chatbot_entries(question,answer,keywords) VALUES (?,?,?)',
                                            (question, answer, keywords))
                        entry_id = cursor.lastrowid
                        added += 1
                    _save_group(db, entry_id, group_name)
                    if files:
                        db.executemany('''INSERT INTO chatbot_attachments(entry_id,filename,mimetype,size,data)
                            VALUES (?,?,?,?,?)''', [(entry_id, filename, mimetype, size, data)
                                                    for filename, mimetype, size, data in files])
                        attached += len(files)
            flash(f'Impor berhasil: {added} jawaban ditambahkan, {updated} diperbarui, {attached} lampiran disimpan.', 'success')
        except (ValueError, OSError, KeyError, TypeError, BadZipFile, InvalidFileException) as error:
            flash(str(error) or 'File Excel tidak dapat dibaca.', 'error')
        return redirect(url_for('index', page='chatbot'), code=303)

    @app.post('/chatbot/access')
    def chatbot_track_access():
        _record_usage(get_db(), 'access')
        return '', 204

    @app.get('/chatbot/ask')
    def chatbot_ask():
        question = request.args.get('q', '').strip()
        if len(question) > 500:
            abort(400, description='Pertanyaan maksimal 500 karakter.')
        db = get_db()
        answers = _answer_matches(db, question)
        _record_usage(db, 'question', question, 'answered' if answers else 'unanswered',
                      len(answers), (item['id'] for item in answers))
        return jsonify(question=question, answers=answers, fallback=not answers)

    @app.post('/chatbot/entries')
    def chatbot_save_entry():
        entry_id = request.form.get('entry_id', '').strip()
        group_name = request.form.get('group_name', '').strip()
        question = request.form.get('question', '').strip()
        answer = request.form.get('answer', '').strip()
        keywords = request.form.get('keywords', '').strip()
        try:
            if not question or len(group_name) > 120 or len(question) > 300 or len(answer) > 12000 or len(keywords) > 1000:
                raise ValueError('Isi Group (maks. 120 karakter), pertanyaan (maks. 300), kata kunci (maks. 1.000), dan jawaban (maks. 12.000) dengan benar.')
            uploads = _read_uploads(request.files.getlist('attachments'))
            db = get_db()
            if not answer and not uploads and not entry_id:
                raise ValueError('Isi jawaban atau lampirkan foto/file.')
            updated = bool(entry_id)
            if entry_id:
                if not entry_id.isdigit():
                    abort(400)
                exists = db.execute('SELECT 1 FROM chatbot_entries WHERE id=?', (int(entry_id),)).fetchone()
                if not exists:
                    abort(404)
                saved_id = int(entry_id)
                with db:
                    db.execute('''UPDATE chatbot_entries SET question=?,answer=?,keywords=?,
                        updated_at=CURRENT_TIMESTAMP WHERE id=?''', (question, answer, keywords, saved_id))
            else:
                with db:
                    cursor = db.execute('INSERT INTO chatbot_entries(question,answer,keywords) VALUES (?,?,?)',
                                        (question, answer, keywords))
                saved_id = cursor.lastrowid
                with db:
                    _save_group(db, saved_id, group_name)
            if updated:
                with db:
                    _save_group(db, saved_id, group_name)
            if uploads:
                with db:
                    db.executemany('''INSERT INTO chatbot_attachments(entry_id,filename,mimetype,size,data)
                        VALUES (?,?,?,?,?)''', [(saved_id, *item) for item in uploads])
            flash('Jawaban bot berhasil diperbarui.' if updated else 'Pertanyaan dan jawaban berhasil ditambahkan ke database bot.', 'success')
        except ValueError as error:
            flash(str(error), 'error')
            return redirect(url_for('index', page='chatbot', edit=entry_id or None), code=303)
        return redirect(url_for('index', page='chatbot'), code=303)

    @app.post('/chatbot/entries/<int:entry_id>/delete')
    def chatbot_delete_entry(entry_id):
        db = get_db()
        with db:
            db.execute('DELETE FROM chatbot_attachments WHERE entry_id=?', (entry_id,))
            cursor = db.execute('DELETE FROM chatbot_entries WHERE id=?', (entry_id,))
        if not cursor.rowcount:
            abort(404)
        flash('Pertanyaan dan jawabannya berhasil dihapus.', 'success')
        return redirect(url_for('index', page='chatbot'), code=303)

    @app.post('/chatbot/attachments/<int:attachment_id>/delete')
    def chatbot_delete_attachment(attachment_id):
        db = get_db()
        row = db.execute('SELECT entry_id FROM chatbot_attachments WHERE id=?', (attachment_id,)).fetchone()
        if row is None:
            abort(404)
        with db:
            db.execute('DELETE FROM chatbot_attachments WHERE id=?', (attachment_id,))
            db.execute('UPDATE chatbot_entries SET updated_at=CURRENT_TIMESTAMP WHERE id=?', (row['entry_id'],))
        return redirect(url_for('index', page='chatbot', edit=row['entry_id']), code=303)

    @app.get('/chatbot/attachments/<int:attachment_id>')
    def chatbot_attachment(attachment_id):
        row = get_db().execute('SELECT filename,mimetype,data FROM chatbot_attachments WHERE id=?',
                               (attachment_id,)).fetchone()
        if row is None:
            abort(404)
        inline = row['mimetype'] in INLINE_IMAGE_TYPES
        response = send_file(io.BytesIO(row['data']), mimetype=row['mimetype'],
                             as_attachment=not inline, download_name=row['filename'],
                             conditional=False, max_age=0)
        response.headers['X-Content-Type-Options'] = 'nosniff'
        response.headers['Cache-Control'] = 'private, no-store'
        return response
