"""Manual company and employee worksheets stored independently in SQLite."""
import io
import json
import re

from flask import abort, render_template, request, send_file
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter


DIRECTORY_COLUMNS = {
    'perpajakan': (
        ('nama_perusahaan', 'Nama Perusahaan'),
        ('npwp', 'NPWP'),
        ('alamat_npwp', 'Alamat NPWP'),
        ('no_nitku_idtku', 'No. NITKU / IDTKU'),
        ('alamat_nitku_idtku', 'Alamat NITKU / IDTKU'),
        ('status', 'Status'),
    ),
    'bank': (
        ('nama_perusahaan', 'Nama Perusahaan'),
        ('nama_bank', 'Nama bank'),
        ('no_rekening', 'No. Rekening'),
        ('alamat_1', 'Alamat 1'),
        ('alamat_2', 'Alamat 2'),
        ('no_tlf', 'No. Tlf'),
        ('email', 'Email'),
    ),
    'perusahaan': (
        ('group', 'Group'),
        ('nama_customer', 'Nama Customer'),
        ('alamat', 'Alamat'),
        ('alamat_pajak', 'Alamat Pajak'),
        ('nama_project', 'Nama Project'),
        ('alamat_project', 'Alamat Project'),
        ('status_project', 'Status Project'),
    ),
    'karyawan': (
        ('group', 'Group'),
        ('nama_customer', 'Nama Customer'),
        ('alamat', 'Alamat'),
        ('nama', 'Nama'),
        ('no_pegawai', 'No. Pegawai'),
        ('jabatan', 'Jabatan'),
        ('no_tlf', 'No. Tlf'),
        ('email', 'Email'),
        ('status_bekerja', 'Status Bekerja'),
        ('status_esign', 'Status E-sign'),
        ('spesimen', 'Spesimen'),
    ),
}
MAX_DIRECTORY_ROWS = 1000
MAX_CELL_LENGTH = 500
INVALID_TEXT = re.compile(r'[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]')


def init_directory_tables(db):
    """Create empty sheets without populating user data or changing revisions."""
    db.execute('''CREATE TABLE IF NOT EXISTS company_directory_sheets (
        kind VARCHAR(255) PRIMARY KEY CHECK(kind IN ('perusahaan', 'karyawan', 'bank', 'perpajakan')),
        revision INTEGER NOT NULL DEFAULT 1 CHECK(revision >= 1))''')
    schema = db.execute("SELECT sql FROM sqlite_master WHERE name='company_directory_sheets'").fetchone()[0]
    if "'perpajakan'" not in schema:
        # Rebuild only the parent sheet table; row IDs, references and revisions stay intact.
        db.execute('''CREATE TABLE company_directory_sheets_new (
            kind VARCHAR(255) PRIMARY KEY CHECK(kind IN ('perusahaan', 'karyawan', 'bank', 'perpajakan')),
            revision INTEGER NOT NULL DEFAULT 1 CHECK(revision >= 1))''')
        db.execute('INSERT INTO company_directory_sheets_new SELECT * FROM company_directory_sheets')
        db.execute('DROP TABLE company_directory_sheets')
        db.execute('ALTER TABLE company_directory_sheets_new RENAME TO company_directory_sheets')
    db.executemany('''INSERT OR IGNORE INTO company_directory_sheets(kind, revision)
        VALUES (?, 1)''', [(kind,) for kind in DIRECTORY_COLUMNS])
    db.execute('''CREATE TABLE IF NOT EXISTS company_directory_rows (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        kind VARCHAR(255) NOT NULL REFERENCES company_directory_sheets(kind),
        position INTEGER NOT NULL,
        values_json TEXT NOT NULL)''')
    db.execute('''CREATE INDEX IF NOT EXISTS company_directory_rows_order
        ON company_directory_rows(kind, position, id)''')


def directory_state(db, kind):
    """Read the revision and its rows together in a single SQLite snapshot."""
    records = db.execute('''SELECT sheet.revision, entry.id, entry.values_json
        FROM company_directory_sheets AS sheet
        LEFT JOIN company_directory_rows AS entry ON entry.kind=sheet.kind
        WHERE sheet.kind=? ORDER BY entry.position, entry.id''', (kind,)).fetchall()
    return {
        'revision': records[0][0],
        'rows': [{'id': record[1], 'values': {
                    **dict.fromkeys((field for field, _ in DIRECTORY_COLUMNS[kind]), ''),
                    **json.loads(record[2])}}
                 for record in records if record[1] is not None],
    }


def parse_directory_rows(raw, kind):
    try:
        rows = json.loads(raw)
    except (ValueError, TypeError, RecursionError) as error:
        raise ValueError('Isi tabel tidak valid. Muat ulang halaman lalu coba lagi.') from error
    if not isinstance(rows, list):
        raise ValueError('Isi tabel harus berupa daftar baris.')
    if len(rows) > MAX_DIRECTORY_ROWS:
        raise ValueError(f'Tabel maksimal {MAX_DIRECTORY_ROWS:,} baris.'.replace(',', '.'))

    result, seen = [], set()
    columns = DIRECTORY_COLUMNS[kind]
    allowed_fields = {field for field, _ in columns}
    for number, row in enumerate(rows, 1):
        if not isinstance(row, dict) or not isinstance(row.get('values'), dict):
            raise ValueError(f'Baris {number}: isi sel tidak valid.')
        row_id = row.get('id')
        if row_id is not None:
            if type(row_id) is not int or not 1 <= row_id <= 9223372036854775807:
                raise ValueError(f'Baris {number}: ID baris tidak valid.')
            if row_id in seen:
                raise ValueError(f'Baris {number}: ID baris tercantum lebih dari sekali.')
            seen.add(row_id)
        if set(row['values']) - allowed_fields:
            raise ValueError(f'Baris {number}: kolom tidak dikenal.')

        values = {}
        for field, label in columns:
            value = row['values'].get(field, '')
            if not isinstance(value, str):
                raise ValueError(f'Baris {number}, {label} harus berupa teks.')
            if len(value) > MAX_CELL_LENGTH or INVALID_TEXT.search(value):
                raise ValueError(
                    f'Baris {number}, {label} maksimal {MAX_CELL_LENGTH} karakter tanpa karakter kontrol.')
            values[field] = value
        if row_id is not None or any(value.strip() for value in values.values()):
            result.append({'id': row_id, 'values': values})
    return result


class DirectoryConflict(ValueError):
    """A worksheet changed after the caller read it."""


def register_company_directory(app, get_db):
    """Register routes protected by the application's global login and CSRF hooks."""
    def require_kind(kind):
        if kind not in DIRECTORY_COLUMNS:
            abort(404)

    @app.get('/company-directory/<kind>/data')
    def directory_data(kind):
        require_kind(kind)
        return directory_state(get_db(), kind)

    @app.post('/company-directory/<kind>/save')
    def directory_save(kind):
        require_kind(kind)
        try:
            revision = request.form.get('revision', '')
            if not re.fullmatch(r'[1-9][0-9]{0,18}', revision):
                raise ValueError('Versi tabel tidak valid. Muat ulang halaman lalu coba lagi.')
            revision = int(revision)
            rows = parse_directory_rows(request.form.get('rows'), kind)
        except ValueError as error:
            return {'error': str(error)}, 400

        db = get_db()
        try:
            # Acquire the write lock before comparing versions or row ownership.
            # A rejected request rolls back the entire sheet, including deletions.
            with db:
                db.execute('BEGIN IMMEDIATE')
                current = db.execute('''SELECT revision FROM company_directory_sheets
                    WHERE kind=?''', (kind,)).fetchone()[0]
                if revision != current:
                    raise DirectoryConflict(
                        'Data telah berubah di tab lain. Muat ulang tabel sebelum menyimpan kembali.')
                existing = {record[0] for record in db.execute(
                    'SELECT id FROM company_directory_rows WHERE kind=?', (kind,))}
                retained = {row['id'] for row in rows if row['id'] is not None}
                if not retained <= existing:
                    raise ValueError('ID baris tidak ditemukan pada tabel ini. Muat ulang halaman.')
                db.executemany('DELETE FROM company_directory_rows WHERE kind=? AND id=?',
                               [(kind, row_id) for row_id in existing - retained])
                for position, row in enumerate(rows, 1):
                    values_json = json.dumps(row['values'], ensure_ascii=False)
                    if row['id'] is None:
                        db.execute('''INSERT INTO company_directory_rows(kind, position, values_json)
                            VALUES (?, ?, ?)''', (kind, position, values_json))
                    else:
                        db.execute('''UPDATE company_directory_rows SET position=?, values_json=?
                            WHERE kind=? AND id=?''', (position, values_json, kind, row['id']))
                db.execute('''UPDATE company_directory_sheets SET revision=revision+1
                    WHERE kind=?''', (kind,))
                saved = directory_state(db, kind)
        except DirectoryConflict as error:
            return {'error': str(error)}, 409
        except ValueError as error:
            return {'error': str(error)}, 400
        return saved

    @app.get('/company-directory/<kind>/excel')
    def directory_excel(kind):
        require_kind(kind)
        state = directory_state(get_db(), kind)
        workbook = Workbook()
        worksheet = workbook.active
        worksheet.title = {'perusahaan': 'Perusahaan', 'karyawan': 'Karyawan', 'bank': 'Bank',
                           'perpajakan': 'Perpajakan'}[kind]
        worksheet.append(['No.', *(label for _, label in DIRECTORY_COLUMNS[kind])])
        for number, row in enumerate(state['rows'], 1):
            worksheet.append([number])
            for index, (field, _) in enumerate(DIRECTORY_COLUMNS[kind], 2):
                cell = worksheet.cell(number + 1, index, row['values'][field])
                # Explicit strings prevent formula execution while preserving
                # phones, employee numbers, and every manually entered prefix.
                cell.data_type = 's'
                cell.number_format = '@'
                cell.alignment = Alignment(vertical='top', wrap_text=True)
        for cell in worksheet[1]:
            cell.fill = PatternFill('solid', fgColor='E8EFEB')
            cell.font = Font(bold=True, color='24463D')
        worksheet.freeze_panes = 'B2'
        worksheet.auto_filter.ref = worksheet.dimensions
        worksheet.column_dimensions['A'].width = 7
        for index, (_, label) in enumerate(DIRECTORY_COLUMNS[kind], 2):
            worksheet.column_dimensions[get_column_letter(index)].width = max(20, len(label) + 4)
        output = io.BytesIO()
        workbook.save(output)
        workbook.close()
        output.seek(0)
        return send_file(
            output,
            mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
            as_attachment=True, download_name=f'data-{kind}.xlsx')

    @app.get('/company-directory/<kind>/print')
    def directory_print(kind):
        require_kind(kind)
        return render_template('directory_print.html', title={
            'perusahaan': 'Data Perusahaan', 'karyawan': 'Data Karyawan', 'bank': 'Data Bank',
            'perpajakan': 'Data Perpajakan'}[kind],
            columns=DIRECTORY_COLUMNS[kind], state=directory_state(get_db(), kind))
