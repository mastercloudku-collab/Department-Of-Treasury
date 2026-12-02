"""CRUD for the access authorization register."""
import json
import re
from base64 import urlsafe_b64encode
from hashlib import sha256

from cryptography.fernet import Fernet, InvalidToken
from flask import abort, flash, g, jsonify, redirect, request, url_for
from werkzeug.security import generate_password_hash


ACCESS_LEVELS = ('All Menu', 'TERTENTU (Centang Menu)', 'HANYA MELIHAT')
FIELDS = ('otorisasi', 'nama', 'no_pegawai', 'jabatan', 'no_hp', 'perusahaan')
MAX_TEXT = 200


def password_cipher(secret_key):
    key = sha256(b'access-password-reveal-v1\0' + secret_key.encode('utf-8')).digest()
    return Fernet(urlsafe_b64encode(key))


def init_access_authorization_tables(db):
    db.execute('''CREATE TABLE IF NOT EXISTS access_authorizations (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        otorisasi TEXT NOT NULL,
        nama TEXT NOT NULL DEFAULT '',
        no_pegawai TEXT NOT NULL DEFAULT '',
        jabatan TEXT NOT NULL DEFAULT '',
        no_hp TEXT NOT NULL DEFAULT '',
        perusahaan TEXT NOT NULL DEFAULT '',
        akses TEXT NOT NULL,
        menus_json TEXT NOT NULL DEFAULT '[]',
        CHECK(akses IN ('All Menu', 'TERTENTU (Centang Menu)', 'HANYA MELIHAT'))
    )''')
    columns = {row[1] for row in db.execute('PRAGMA table_info(access_authorizations)')}
    if 'user_name' not in columns:
        db.execute("ALTER TABLE access_authorizations ADD COLUMN user_name VARCHAR(50) NOT NULL DEFAULT ''")
    if 'password_hash' not in columns:
        db.execute("ALTER TABLE access_authorizations ADD COLUMN password_hash TEXT NOT NULL DEFAULT ''")
    if 'password_encrypted' not in columns:
        db.execute("ALTER TABLE access_authorizations ADD COLUMN password_encrypted TEXT NOT NULL DEFAULT ''")
    if 'status' not in columns:
        db.execute("ALTER TABLE access_authorizations ADD COLUMN status TEXT NOT NULL DEFAULT 'Aktif'")
    if getattr(db, 'is_mariadb', False):
        # MariaDB has no partial expression indexes. NULL permits multiple legacy
        # rows without a login, while nonempty usernames stay case-insensitive.
        if 'user_name_key' not in columns:
            db.execute("ALTER TABLE access_authorizations ADD COLUMN user_name_key VARCHAR(50) "
                       "GENERATED ALWAYS AS (NULLIF(LOWER(user_name), '')) PERSISTENT")
        db.execute('''CREATE UNIQUE INDEX IF NOT EXISTS access_authorizations_user_unique
            ON access_authorizations(user_name_key)''')
    else:
        db.execute('''CREATE UNIQUE INDEX IF NOT EXISTS access_authorizations_user_unique
            ON access_authorizations(lower(user_name)) WHERE user_name <> '' ''')


def make_authorization_view(db, edit_id=None):
    stored_rows = db.execute('SELECT * FROM access_authorizations ORDER BY id').fetchall()
    rows = []
    for stored in stored_rows:
        row = dict(stored)
        row['has_password'] = bool(row.pop('password_hash', ''))
        row['has_encrypted_password'] = bool(row.pop('password_encrypted', ''))
        try:
            row['menus'] = json.loads(row.pop('menus_json'))
        except (ValueError, TypeError):
            row['menus'] = []
        rows.append(row)
    editing = next((row for row in rows if row['id'] == edit_id), None)
    return {'rows': rows, 'editing': editing}


def register_access_authorization(app, get_db, menu_options):
    valid_menus = {key for key, _ in menu_options}

    @app.post('/access-authorization/save')
    def access_authorization_save():
        raw_id = request.form.get('id', '').strip()
        if raw_id and not re.fullmatch(r'[1-9][0-9]{0,18}', raw_id):
            abort(400)
        values = {field: request.form.get(field, '').strip() for field in FIELDS}
        if values['otorisasi'] == '__lainnya__':
            values['otorisasi'] = request.form.get('otorisasi_lainnya', '').strip()
        access = request.form.get('akses', '')
        username = request.form.get('user_name', '').strip()
        password = request.form.get('password', '')
        status = request.form.get('status', '')
        try:
            menus = json.loads(request.form.get('menus', '[]'))
        except (ValueError, TypeError):
            menus = None
        if (not values['otorisasi'] or any(len(value) > MAX_TEXT for value in values.values())
                or not re.fullmatch(r'[A-Za-z0-9_.-]{3,50}', username)
                or status not in ('Aktif', 'Nonaktif')
                or (password and not 12 <= len(password) <= 128)
                or access not in ACCESS_LEVELS or not isinstance(menus, list)
                or any(not isinstance(menu, str) or menu not in valid_menus for menu in menus)):
            flash('Periksa data otorisasi, user, kata sandi (minimal 12 karakter), dan status.', 'error')
            return redirect(url_for('index', page='otorisasi_akses'), code=303)
        if access != ACCESS_LEVELS[1]:
            menus = []
        db = get_db()
        cipher = password_cipher(app.config['SECRET_KEY'])
        with db:
            legacy_user = db.execute('SELECT id FROM users WHERE lower(username)=lower(?)', (username,)).fetchone()
            duplicate = db.execute('''SELECT id FROM access_authorizations
                WHERE lower(user_name)=lower(?) AND id<>?''', (username, int(raw_id) if raw_id else -1)).fetchone()
            if legacy_user or duplicate:
                flash('User sudah dipakai. Gunakan nama user lain.', 'error')
                return redirect(url_for('index', page='otorisasi_akses'), code=303)
            if raw_id:
                existing = db.execute('SELECT password_hash, password_encrypted FROM access_authorizations WHERE id=?', (int(raw_id),)).fetchone()
                if existing is None:
                    abort(404)
                if not password and not existing['password_hash']:
                    flash('Masukkan kata sandi minimal 12 karakter untuk akun ini.', 'error')
                    return redirect(url_for('index', page='otorisasi_akses', edit=int(raw_id)), code=303)
                password_hash = generate_password_hash(password) if password else existing['password_hash']
                password_encrypted = cipher.encrypt(password.encode('utf-8')).decode('ascii') if password else existing['password_encrypted']
                result = db.execute('''UPDATE access_authorizations SET otorisasi=?, nama=?, no_pegawai=?,
                    jabatan=?, no_hp=?, perusahaan=?, akses=?, menus_json=?, user_name=?, password_hash=?,
                    password_encrypted=?, status=?
                    WHERE id=?''', (*values.values(), access, json.dumps(menus, ensure_ascii=False), username,
                                     password_hash, password_encrypted, status, int(raw_id)))
                if result.rowcount != 1:
                    abort(404)
                message = 'Data otorisasi berhasil diperbarui.'
            else:
                if not 12 <= len(password) <= 128:
                    flash('Kata sandi wajib diisi, minimal 12 dan maksimal 128 karakter.', 'error')
                    return redirect(url_for('index', page='otorisasi_akses'), code=303)
                db.execute('''INSERT INTO access_authorizations
                    (otorisasi, nama, no_pegawai, jabatan, no_hp, perusahaan, akses, menus_json,
                     user_name, password_hash, password_encrypted, status)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)''',
                    (*values.values(), access, json.dumps(menus, ensure_ascii=False), username,
                     generate_password_hash(password), cipher.encrypt(password.encode('utf-8')).decode('ascii'), status))
                message = 'Data otorisasi berhasil ditambahkan.'
        flash(message, 'success')
        return redirect(url_for('index', page='otorisasi_akses'), code=303)

    @app.post('/access-authorization/<int:record_id>/delete')
    def access_authorization_delete(record_id):
        with get_db() as db:
            result = db.execute('DELETE FROM access_authorizations WHERE id=?', (record_id,))
            if result.rowcount != 1:
                abort(404)
            db.execute('DELETE FROM device_credentials WHERE account=?', (f'authorization:{record_id}',))
            db.execute('DELETE FROM login_account_security WHERE source=? AND account_id=?',
                       ('authorization', record_id))
        flash('Data otorisasi berhasil dihapus.', 'success')
        return redirect(url_for('index', page='otorisasi_akses'), code=303)

    @app.post('/access-authorization/<int:record_id>/password')
    def access_authorization_password(record_id):
        if not getattr(g, 'access_admin', False):
            abort(403)
        record = get_db().execute('SELECT password_encrypted FROM access_authorizations WHERE id=?', (record_id,)).fetchone()
        if record is None:
            abort(404)
        if not record['password_encrypted']:
            return jsonify(error='Kata sandi lama hanya tersimpan sebagai hash. Atur kata sandi baru untuk dapat melihatnya.'), 409
        try:
            password = password_cipher(app.config['SECRET_KEY']).decrypt(record['password_encrypted'].encode('ascii')).decode('utf-8')
        except (InvalidToken, UnicodeError):
            return jsonify(error='Kata sandi tidak dapat dibuka. Periksa BUKU_SECRET_KEY aplikasi.'), 409
        return jsonify(password=password)
