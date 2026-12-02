"""Meeting schedule and minutes storage."""
from io import BytesIO
import re
import zipfile
from datetime import datetime

from flask import abort, flash, jsonify, redirect, request, send_file, url_for


MAX_MEETING_FILE_BYTES = 200 * 1024 * 1024
MAX_MEETING_BUNDLE_BYTES = 500 * 1024 * 1024
MEETING_MIME_EXTENSIONS = {
    'image/png': 'png', 'image/jpeg': 'jpg', 'image/webp': 'webp',
    'video/webm': 'webm', 'video/mp4': 'mp4',
}


def init_meeting_tables(db):
    db.execute('''CREATE TABLE IF NOT EXISTS meetings (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        title TEXT NOT NULL,
        scheduled_at DATETIME NOT NULL,
        participants TEXT NOT NULL DEFAULT '',
        location TEXT NOT NULL DEFAULT '',
        agenda TEXT NOT NULL DEFAULT '',
        minutes TEXT NOT NULL DEFAULT '',
        status TEXT NOT NULL DEFAULT 'Terjadwal',
        created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
        updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP)''')
    db.execute('CREATE INDEX IF NOT EXISTS meetings_schedule ON meetings(scheduled_at, id)')
    db.execute('''CREATE TABLE IF NOT EXISTS meeting_files (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        title TEXT NOT NULL,
        kind TEXT NOT NULL,
        filename TEXT NOT NULL,
        mimetype TEXT NOT NULL,
        size_bytes BIGINT NOT NULL,
        width INTEGER NOT NULL,
        height INTEGER NOT NULL,
        captured_at TEXT NOT NULL,
        file_data LONGBLOB NOT NULL,
        created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP)''')
    db.execute('CREATE INDEX IF NOT EXISTS meeting_files_created ON meeting_files(created_at, id)')


def make_meeting_view(db):
    rows = db.execute('''SELECT id,title,scheduled_at,participants,location,agenda,minutes,status
        FROM meetings ORDER BY scheduled_at DESC,id DESC''').fetchall()
    meetings = []
    for row in rows:
        item = dict((key, row[key]) for key in row.keys())
        if hasattr(item['scheduled_at'], 'strftime'):
            item['scheduled_at'] = item['scheduled_at'].strftime('%Y-%m-%d %H:%M')
        meetings.append(item)
    return meetings


def make_meeting_file_view(db):
    rows = db.execute('''SELECT id,title,kind,filename,mimetype,size_bytes,width,height,captured_at,created_at
        FROM meeting_files ORDER BY captured_at DESC,id DESC''').fetchall()
    result = []
    for row in rows:
        item = dict((key, row[key]) for key in row.keys())
        item['size_label'] = _format_size(item['size_bytes'])
        item['date_key'] = str(item['captured_at'])[:10]
        result.append(item)
    return result


def _format_size(size):
    size = int(size or 0)
    if size >= 1024 * 1024:
        return f'{size / (1024 * 1024):,.1f} MB'
    return f'{max(1, size // 1024)} KB'


def _valid_media_signature(mimetype, data):
    if mimetype == 'image/png':
        return data.startswith(b'\x89PNG\r\n\x1a\n')
    if mimetype == 'image/jpeg':
        return data.startswith(b'\xff\xd8\xff')
    if mimetype == 'image/webp':
        return len(data) >= 12 and data[:4] == b'RIFF' and data[8:12] == b'WEBP'
    if mimetype == 'video/webm':
        return data.startswith(b'\x1aE\xdf\xa3')
    if mimetype == 'video/mp4':
        return len(data) >= 8 and data[4:8] == b'ftyp'
    return False


def register_meetings(app, get_db):
    @app.post('/meetings')
    def meeting_save():
        meeting_id = request.form.get('meeting_id', '').strip()
        title = request.form.get('title', '').strip()
        scheduled_at = request.form.get('scheduled_at', '').strip()
        participants = request.form.get('participants', '').strip()
        location = request.form.get('location', '').strip()
        agenda = request.form.get('agenda', '').strip()
        minutes = request.form.get('minutes', '').strip()
        status = request.form.get('status', 'Terjadwal').strip()
        try:
            if not title or len(title) > 180:
                raise ValueError('Judul meeting wajib diisi (maksimal 180 karakter).')
            if len(participants) > 2000 or len(location) > 500 or len(agenda) > 5000 or len(minutes) > 20000:
                raise ValueError('Ada isian yang melewati batas karakter.')
            try:
                parsed = datetime.strptime(scheduled_at, '%Y-%m-%dT%H:%M')
            except ValueError as error:
                raise ValueError('Tanggal dan waktu meeting tidak valid.') from error
            scheduled_at = parsed.strftime('%Y-%m-%d %H:%M')
            if status not in {'Terjadwal', 'Selesai', 'Dibatalkan'}:
                raise ValueError('Status meeting tidak valid.')
            db = get_db()
            if meeting_id:
                if not meeting_id.isdigit():
                    abort(400)
                with db:
                    result = db.execute('''UPDATE meetings SET title=?,scheduled_at=?,participants=?,location=?,
                        agenda=?,minutes=?,status=?,updated_at=CURRENT_TIMESTAMP WHERE id=?''',
                        (title, scheduled_at, participants, location, agenda, minutes, status, int(meeting_id)))
                if not result.rowcount:
                    abort(404)
                flash('Jadwal dan notulen meeting berhasil diperbarui.', 'success')
            else:
                with db:
                    db.execute('''INSERT INTO meetings(title,scheduled_at,participants,location,agenda,minutes,status)
                        VALUES (?,?,?,?,?,?,?)''', (title, scheduled_at, participants, location, agenda, minutes, status))
                flash('Jadwal meeting berhasil dibuat.', 'success')
        except ValueError as error:
            flash(str(error), 'error')
        return redirect(url_for('index', page='meetings'), code=303)

    @app.post('/meetings/<int:meeting_id>/delete')
    def meeting_delete(meeting_id):
        with get_db() as db:
            result = db.execute('DELETE FROM meetings WHERE id=?', (meeting_id,))
        if not result.rowcount:
            abort(404)
        flash('Meeting berhasil dihapus.', 'success')
        return redirect(url_for('index', page='meetings'), code=303)

    @app.post('/meetings/files')
    def meeting_file_save():
        title = request.form.get('title', '').strip()[:180]
        kind = request.form.get('kind', '').strip()
        mimetype = request.form.get('mimetype', '').strip().lower()
        captured_at = request.form.get('captured_at', '').strip()
        try:
            width, height = int(request.form.get('width', '0')), int(request.form.get('height', '0'))
        except ValueError:
            abort(400, description='Resolusi file tidak valid.')
        upload = request.files.get('file')
        if kind not in {'screenshot', 'recording'} or mimetype not in MEETING_MIME_EXTENSIONS:
            abort(400, description='Jenis atau format media tidak didukung.')
        if not upload or not title or not 1 <= width <= 8192 or not 1 <= height <= 8192:
            abort(400, description='Nama file, resolusi, atau file media belum lengkap.')
        try:
            timestamp = datetime.fromisoformat(captured_at.replace('Z', '+00:00'))
        except ValueError:
            abort(400, description='Waktu pengambilan file tidak valid.')
        if timestamp.tzinfo is None:
            abort(400, description='Waktu pengambilan file harus menyertakan zona waktu.')
        data = upload.stream.read(MAX_MEETING_FILE_BYTES + 1)
        if not data or len(data) > MAX_MEETING_FILE_BYTES:
            abort(413 if len(data) > MAX_MEETING_FILE_BYTES else 400,
                  description='File kosong atau lebih besar dari batas 200 MB.')
        if not _valid_media_signature(mimetype, data):
            abort(400, description='Isi file tidak cocok dengan format media yang dipilih.')
        extension = MEETING_MIME_EXTENSIONS[mimetype]
        safe_title = re.sub(r'[^A-Za-z0-9._ -]+', '', title).strip(' .')[:120] or 'meeting-media'
        filename = f'{safe_title}.{extension}'
        with get_db() as db:
            cursor = db.execute('''INSERT INTO meeting_files
                (title,kind,filename,mimetype,size_bytes,width,height,captured_at,file_data)
                VALUES (?,?,?,?,?,?,?,?,?)''',
                (title, kind, filename, mimetype, len(data), width, height,
                 timestamp.isoformat(timespec='seconds'), data))
        return jsonify(ok=True, id=cursor.lastrowid), 201

    def media_response(file_id, as_attachment):
        row = get_db().execute('''SELECT filename,mimetype,file_data FROM meeting_files WHERE id=?''',
                               (file_id,)).fetchone()
        if row is None:
            abort(404)
        response = send_file(BytesIO(row['file_data']), mimetype=row['mimetype'],
                             as_attachment=as_attachment, download_name=row['filename'],
                             conditional=True, max_age=0)
        response.headers['X-Content-Type-Options'] = 'nosniff'
        return response

    @app.get('/meetings/files/<int:file_id>/view')
    def meeting_file_view(file_id):
        return media_response(file_id, False)

    @app.get('/meetings/files/<int:file_id>/download')
    def meeting_file_download(file_id):
        return media_response(file_id, True)

    @app.post('/meetings/files/download')
    def meeting_files_download():
        raw_ids = request.form.getlist('id')
        if not raw_ids or len(raw_ids) > 100 or any(not value.isdigit() for value in raw_ids):
            abort(400, description='Pilih 1 sampai 100 file untuk diunduh.')
        ids = list(dict.fromkeys(int(value) for value in raw_ids))
        placeholders = ','.join('?' for _ in ids)
        rows = get_db().execute(f'''SELECT id,filename,size_bytes FROM meeting_files
            WHERE id IN ({placeholders}) ORDER BY captured_at DESC,id DESC''', ids).fetchall()
        if len(rows) != len(ids):
            abort(404, description='Satu atau beberapa file tidak ditemukan.')
        if sum(int(row['size_bytes']) for row in rows) > MAX_MEETING_BUNDLE_BYTES:
            abort(413, description='Total file pilihan melebihi batas 500 MB.')
        archive = BytesIO()
        with zipfile.ZipFile(archive, 'w', compression=zipfile.ZIP_STORED) as bundle:
            for row in rows:
                media = get_db().execute('SELECT file_data FROM meeting_files WHERE id=?', (row['id'],)).fetchone()
                bundle.writestr(f"{row['id']}-{row['filename']}", media['file_data'])
        archive.seek(0)
        return send_file(archive, mimetype='application/zip', as_attachment=True,
                         download_name='meeting-media.zip', max_age=0)

    @app.post('/meetings/files/delete')
    def meeting_files_delete():
        raw_ids = request.form.getlist('id')
        if not raw_ids or len(raw_ids) > 100 or any(not value.isdigit() for value in raw_ids):
            abort(400, description='Pilih 1 sampai 100 file untuk dihapus.')
        ids = list(dict.fromkeys(int(value) for value in raw_ids))
        placeholders = ','.join('?' for _ in ids)
        with get_db() as db:
            result = db.execute(f'DELETE FROM meeting_files WHERE id IN ({placeholders})', ids)
        return jsonify(ok=True, deleted=result.rowcount), 200
