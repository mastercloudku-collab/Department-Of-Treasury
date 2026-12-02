"""Reusable document places, stored separately from the current draft."""
import json
import re
import unicodedata

from flask import request

from po_balances import read_snapshot


SUGGESTED_PLACES = (
    'GRESIK', 'JAKARTA', 'SURABAYA', 'TUBAN', 'REMBANG', 'CILEGON', 'PADANG',
    'MAKASSAR', 'BANDUNG', 'SEMARANG', 'MEDAN', 'YOGYAKARTA', 'BALIKPAPAN',
    'PALEMBANG', 'DENPASAR',
)


def init_document_picklists(db):
    db.execute('''CREATE TABLE IF NOT EXISTS billing_document_places (
        name_key TEXT PRIMARY KEY, name TEXT NOT NULL)''')


def place_key(value):
    return re.sub(r'\s+', ' ', unicodedata.normalize('NFKC', value)).strip().casefold()


def validate_place(value):
    if not isinstance(value, str) or any(unicodedata.category(char).startswith('C') for char in value):
        raise ValueError('Nama kota harus berupa teks tanpa baris baru atau karakter kontrol.')
    value = value.strip()
    if not 1 <= len(value) <= 200:
        raise ValueError('Nama kota harus diisi, maksimal 200 karakter.')
    return value


def document_places(db):
    """Include older manual places while retaining the first displayed spelling."""
    with read_snapshot(db):
        values = [*SUGGESTED_PLACES]
        values.extend(row['name'] for row in db.execute(
            'SELECT name FROM billing_document_places ORDER BY name_key'))
        for row in db.execute('SELECT fields_json FROM billing_document_drafts ORDER BY kind'):
            value = json.loads(row['fields_json']).get('tempat_surat', '')
            if isinstance(value, str) and value.strip():
                try:
                    values.append(validate_place(value))
                except ValueError:
                    # Legacy drafts may contain text unsuitable for a city choice.
                    continue
        seen, places = set(), []
        for value in values:
            key = place_key(value)
            if key not in seen:
                seen.add(key)
                places.append(value)
        return {'places': places}


def register_document_picklists(app, get_db):
    """Use the same global authentication and CSRF hooks as document drafts."""
    @app.get('/billing-documents/places')
    def billing_document_places():
        return document_places(get_db())

    @app.post('/billing-documents/places')
    def billing_document_place_save():
        try:
            name = validate_place(request.form.get('name', ''))
        except ValueError as error:
            return {'error': str(error)}, 400
        db = get_db()
        with db:
            db.execute('BEGIN IMMEDIATE')
            db.execute('INSERT OR IGNORE INTO billing_document_places(name_key,name) VALUES(?,?)',
                       (place_key(name), name))
            return document_places(db)
