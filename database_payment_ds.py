"""Manual, Excel-style payment register for Direct Selling."""
import json
import re
import unicodedata
from datetime import date
from decimal import Decimal, InvalidOperation
from io import BytesIO

from flask import abort, flash, g, redirect, request, send_file, url_for
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from ds_dashboard import ALIASES, _cell, _index, _source, _text


PAYMENT_TYPES = ('TT', 'SKBDN', 'SCF', 'KMK', 'BG')
PAYMENT_COLUMNS = (
    ('updated_date', 'Tanggal Update'),
    ('group_name', 'Group'),
    ('name2', 'Name 2'),
    ('project', 'Project'),
    ('customer', 'Customer'),
    ('payment_date', 'Tanggal payment'),
    ('nominal', 'Nominal'),
    ('description', 'Keterangan'),
    ('payment_type', 'Type Payment'),
)
MAX_ROWS_PER_SAVE = 2000
MAX_TEXT_LENGTH = 2000
MULTI_VALUE_FIELDS = ('group_name', 'name2', 'project', 'customer')


def init_payment_database_tables(db):
    db.execute('''CREATE TABLE IF NOT EXISTS database_payment_ds (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        updated_date TEXT NOT NULL DEFAULT '',
        group_name TEXT NOT NULL DEFAULT '',
        name2 TEXT NOT NULL DEFAULT '',
        project TEXT NOT NULL DEFAULT '',
        customer TEXT NOT NULL DEFAULT '',
        payment_date TEXT NOT NULL DEFAULT '',
        nominal TEXT NOT NULL DEFAULT '',
        description TEXT NOT NULL DEFAULT '',
        payment_type TEXT NOT NULL DEFAULT '',
        version INTEGER NOT NULL DEFAULT 1,
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    )''')


def make_payment_database_rows(db):
    rows = db.execute('''SELECT id, updated_date, group_name, name2, project, customer,
        payment_date, nominal, description, payment_type, version
        FROM database_payment_ds ORDER BY id''').fetchall()
    output = []
    for record in rows:
        row = dict(record)
        for field in MULTI_VALUE_FIELDS:
            row[field] = parse_multi_values(row[field])
        output.append(row)
    return output


def parse_multi_values(value):
    """Read new JSON lists and older single-value strings alike."""
    try:
        parsed = json.loads(value or '')
    except (TypeError, ValueError):
        parsed = value
    if isinstance(parsed, list):
        return list(dict.fromkeys(str(item).strip() for item in parsed if str(item).strip()))
    return [str(parsed).strip()] if parsed is not None and str(parsed).strip() else []


PAYMENT_SOURCE_FIELDS = {
    'group_name': ('Group', 'Customer Group'),
    'name2': ('Name 2', 'Name2'),
    'project': ('Project', 'Project Name', 'Nama Project', 'Nama Proyek', 'Proyek'),
    'customer': ('Customer', 'Customer/Soldto', 'Soldto', 'Sold To',
                 'Customer Number', 'Customer Code', 'Kode Pelanggan', 'KUNNR'),
}


def make_payment_database_options(db):
    """Build unique dropdown values from the Data Soldto Customer source table."""
    empty = {field: [] for field in PAYMENT_SOURCE_FIELDS}
    empty['rows'] = []
    schema = db.execute('SELECT columns_json FROM data_sets WHERE dataset=?',
                        ('soldto_customer',)).fetchone()
    if not schema:
        return empty
    columns = json.loads(schema['columns_json'])

    def normalize(value):
        return re.sub(r'[^a-z0-9]', '', str(value).casefold())

    indexes = {normalize(column): index for index, column in enumerate(columns)}
    selected = {
        field: next((indexes[normalize(alias)] for alias in aliases
                     if normalize(alias) in indexes), None)
        for field, aliases in PAYMENT_SOURCE_FIELDS.items()
    }
    values = {field: {} for field in PAYMENT_SOURCE_FIELDS}
    source_rows = []
    if not any(index is not None for index in selected.values()):
        return empty
    records = db.execute('SELECT values_json FROM data_items WHERE dataset=? ORDER BY id',
                         ('soldto_customer',)).fetchall()
    for record in records:
        try:
            row = json.loads(record['values_json'])
        except (TypeError, ValueError):
            continue
        if not isinstance(row, list):
            continue
        source_row = {}
        for field, index in selected.items():
            if index is None or index >= len(row) or row[index] is None:
                source_row[field] = ''
                continue
            value = re.sub(r'\s+', ' ', str(row[index])).strip()
            source_row[field] = value
            if value:
                values[field].setdefault(value.casefold(), value)
        if any(source_row.values()):
            source_rows.append(source_row)
    result = {field: sorted(items.values(), key=str.casefold) for field, items in values.items()}
    unique_rows = {}
    for row in source_rows:
        key = tuple(row[field].casefold() for field in PAYMENT_SOURCE_FIELDS)
        unique_rows.setdefault(key, row)
    result['rows'] = list(unique_rows.values())
    return result


def make_payment_database_summary(db, query_args):
    """Summarize a group's recorded payments against the latest FBL5N Open Item."""
    def key(value):
        normalized = unicodedata.normalize('NFKC', str(value or '')).strip()
        return re.sub(r'\s+', ' ', normalized).casefold()

    def amount_label(value):
        value = Decimal(value or 0)
        places = 0 if value == value.to_integral_value() else 2
        return f'{value:,.{places}f}'.replace(',', '\0').replace('.', ',').replace('\0', '.')

    options = make_payment_database_options(db)
    payment_rows = make_payment_database_rows(db)
    groups = {item for row in payment_rows for item in row['group_name'] if item}
    groups.update(item for item in options.get('group_name', []) if item)
    group_labels = sorted(groups, key=str.casefold)
    requested_group = str(query_args.get('payment_group', '') or '').strip()
    selected_group = next((value for value in group_labels if key(value) == key(requested_group)), '')
    years = sorted({row['payment_date'][:4] for row in payment_rows
                    if re.fullmatch(r'\d{4}-\d{2}-\d{2}', row['payment_date'])}, reverse=True)
    requested_year = str(query_args.get('payment_year', '') or '').strip()
    selected_year = requested_year if requested_year in years else ''

    payments_by_type = {kind: Decimal(0) for kind in PAYMENT_TYPES}
    payment_total = Decimal(0)
    matching_payments = 0
    for row in payment_rows:
        if selected_group and not any(key(value) == key(selected_group) for value in row['group_name']):
            continue
        if selected_year and not row['payment_date'].startswith(selected_year):
            continue
        try:
            value = Decimal(row['nominal'] or '0')
        except InvalidOperation:
            continue
        if not value.is_finite():
            continue
        payment_total += value
        kind = row['payment_type'] if row['payment_type'] in payments_by_type else 'Belum dipilih'
        payments_by_type[kind] = payments_by_type.get(kind, Decimal(0)) + value
        if value:
            matching_payments += 1

    # Resolve FBL5N customer codes to their group using the same Soldto source
    # used by the aging report, then use only the newest extraction date.
    soldto = {}
    soldto_layout = db.execute('SELECT columns_json FROM data_sets WHERE dataset=?',
                               ('soldto_customer',)).fetchone()
    if soldto_layout:
        soldto_columns = json.loads(soldto_layout[0])
        customer_index = _index(soldto_columns, ALIASES['customer'])
        group_index = _index(soldto_columns, ('Group', 'Customer Group', 'Group Name', 'Customer Group Name'))
        if customer_index is not None:
            for raw in db.execute('SELECT values_json FROM data_items WHERE dataset=?', ('soldto_customer',)):
                values = json.loads(raw[0])
                customer = _text(_cell(values, customer_index))
                group_name = _text(_cell(values, group_index))
                if customer and group_name:
                    customer_key = re.sub(r'\s+', '', customer).casefold()
                    if customer_key.isdigit():
                        customer_key = customer_key.lstrip('0') or '0'
                    soldto[customer_key] = group_name

    source, open_rows = _source(db, 'fbl5n_open_item')
    columns = source.get('columns', [])
    extraction_index = _index(columns, ALIASES['extraction_date'])
    amount_index = _index(columns, (source.get('amount_column') or '',))
    currency_index = _index(columns, (source.get('currency_column') or '',))
    customer_index = _index(columns, ALIASES['customer'])
    raw_open = {row[0]: json.loads(row[1]) for row in db.execute(
        'SELECT id,values_json FROM data_items WHERE dataset=?', ('fbl5n_open_item',))}
    extraction_values = [item.get('extraction_date') or
                         _text(_cell(raw_open.get(item['id'], []), extraction_index)) for item in open_rows]
    latest_extraction = max((value for value in extraction_values if value), default='')
    open_total = Decimal(0)
    currencies = set()
    matched_open_rows = 0
    for item, extraction in zip(open_rows, extraction_values):
        if latest_extraction and extraction != latest_extraction:
            continue
        customer = _text(_cell(raw_open.get(item['id'], []), customer_index))
        customer_key = re.sub(r'\s+', '', customer).casefold()
        if customer_key.isdigit():
            customer_key = customer_key.lstrip('0') or '0'
        row_group = soldto.get(customer_key, '')
        if not selected_group or key(row_group) != key(selected_group):
            continue
        currency = _text(_cell(raw_open.get(item['id'], []), currency_index)).upper()
        currencies.add(currency or 'Tidak diketahui')
        # Payment register nominal is in IDR. Never mix other currencies into it.
        if currency not in ('IDR', 'RP', 'RUPIAH'):
            continue
        value = item.get('_amount')
        if value is not None:
            open_total += value
            matched_open_rows += 1

    remainder = open_total - payment_total
    maximum = max(payments_by_type.values(), default=Decimal(0))
    type_rows = [{'type': kind, 'amount_label': amount_label(value),
                  'width': min(100, round(float(value / maximum * 100), 1)) if maximum > 0 else 0}
                 for kind, value in payments_by_type.items()]
    return {
        'groups': group_labels, 'selected_group': selected_group, 'years': years,
        'selected_year': selected_year,
        'payment_total_label': amount_label(payment_total),
        'open_total_label': amount_label(open_total),
        'remainder_label': amount_label(remainder),
        'payment_total': float(payment_total), 'open_total': float(open_total),
        'remainder': float(remainder), 'types': type_rows,
        'payment_count': matching_payments, 'open_count': matched_open_rows,
        'latest_extraction': latest_extraction,
        'open_ready': bool(source.get('ready')) and amount_index is not None,
        'has_idr': 'IDR' in currencies or 'RP' in currencies or 'RUPIAH' in currencies,
        'other_currencies': sorted(currency for currency in currencies
                                   if currency not in ('IDR', 'RP', 'RUPIAH')),
    }


def parse_nominal(value):
    raw = value.strip().replace('Rp', '').replace('rp', '').replace(' ', '')
    if not raw:
        return ''
    if ',' in raw and '.' in raw:
        raw = raw.replace('.', '').replace(',', '.') if raw.rfind(',') > raw.rfind('.') else raw.replace(',', '')
    elif ',' in raw:
        raw = raw.replace(',', '.')
    try:
        amount = Decimal(raw)
        if not amount.is_finite() or abs(amount) > Decimal('1000000000000000'):
            raise InvalidOperation
    except (InvalidOperation, ValueError) as error:
        raise ValueError('Nominal harus berupa angka yang valid.') from error
    return format(amount, 'f')


def safe_excel_text(value):
    text = str(value or '')
    if text.lstrip().startswith(('=', '+', '-', '@', '\t', '\r', '\n')):
        return "'" + text
    return text


def register_payment_database(app, get_db):
    def require_access(write=False):
        if 'database_payment_ds' not in getattr(g, 'allowed_pages', set()):
            abort(403, description='Akun ini tidak memiliki akses ke Data Base Payment DS.')
        if write and getattr(g, 'read_only', False):
            abort(403, description='Akses hanya melihat. Perubahan data tidak diizinkan.')

    @app.post('/database/payment-ds/save')
    def payment_database_save():
        require_access(write=True)
        db = get_db()
        field_names = [field for field, _ in PAYMENT_COLUMNS]
        ids = request.form.getlist('row_id')
        versions = request.form.getlist('version')
        values = {field: request.form.getlist(field) for field in field_names}
        count = max([len(ids), len(versions), *(len(items) for items in values.values())], default=0)
        if count > MAX_ROWS_PER_SAVE:
            flash(f'Maksimal {MAX_ROWS_PER_SAVE} baris dapat disimpan sekaligus.', 'error')
            return redirect(url_for('index', page='database_payment_ds'), code=303)

        rows = []
        try:
            for index in range(count):
                row = {field: (values[field][index].strip() if index < len(values[field]) else '')
                       for field in field_names}
                for field in MULTI_VALUE_FIELDS:
                    selections = parse_multi_values(row[field])
                    if any(len(value) > MAX_TEXT_LENGTH for value in selections):
                        raise ValueError(f'{dict(PAYMENT_COLUMNS)[field]} maksimal {MAX_TEXT_LENGTH} karakter per pilihan.')
                    row[field] = json.dumps(selections, ensure_ascii=False)
                for field, label in PAYMENT_COLUMNS:
                    if field not in MULTI_VALUE_FIELDS and len(row[field]) > MAX_TEXT_LENGTH:
                        raise ValueError(f'{label} maksimal {MAX_TEXT_LENGTH} karakter.')
                for field in ('updated_date', 'payment_date'):
                    if row[field]:
                        try:
                            row[field] = date.fromisoformat(row[field]).isoformat()
                        except ValueError as error:
                            raise ValueError(f'{dict(PAYMENT_COLUMNS)[field]} harus berupa tanggal yang valid.') from error
                row['nominal'] = parse_nominal(row['nominal'])
                if row['payment_type'] and row['payment_type'] not in PAYMENT_TYPES:
                    raise ValueError('Type Payment harus TT, SKBDN, SCF, KMK, atau BG.')
                has_selections = any(parse_multi_values(row[field]) for field in MULTI_VALUE_FIELDS)
                has_other_values = any(value for field, value in row.items()
                                       if field not in MULTI_VALUE_FIELDS)
                if has_selections or has_other_values:
                    rows.append((ids[index].strip() if index < len(ids) else '',
                                 versions[index].strip() if index < len(versions) else '', row))

            deleted_ids = []
            deleted_versions = request.form.getlist('delete_version')
            for index, raw_id in enumerate(request.form.getlist('delete_id')):
                try:
                    deleted_ids.append((int(raw_id), int(deleted_versions[index])))
                except ValueError as error:
                    raise ValueError('ID baris yang dihapus tidak valid.') from error
                except IndexError as error:
                    raise ValueError('Versi data yang dihapus tidak tersedia. Muat ulang halaman.') from error

            with db:
                db.execute('BEGIN IMMEDIATE')
                for record_id, version in deleted_ids:
                    result = db.execute('DELETE FROM database_payment_ds WHERE id=? AND version=?',
                                        (record_id, version))
                    if not result.rowcount:
                        abort(409, description='Data telah berubah di sesi lain. Muat ulang halaman sebelum menghapus.')
                field_sql = ','.join(field_names)
                placeholders = ','.join('?' for _ in field_names)
                for record_id, version, row in rows:
                    row_values = [row[field] for field in field_names]
                    if record_id:
                        result = db.execute(
                            f'UPDATE database_payment_ds SET {field_sql.replace(",", "=?,")}=?, '
                            'version=version+1,updated_at=CURRENT_TIMESTAMP WHERE id=? AND version=?',
                            (*row_values, int(record_id), int(version or 0)))
                        if not result.rowcount:
                            abort(409, description='Data telah berubah di sesi lain. Muat ulang halaman sebelum menyimpan.')
                    else:
                        db.execute(f'INSERT INTO database_payment_ds({field_sql}) VALUES({placeholders})', row_values)
            flash('Perubahan Data Base Payment DS berhasil disimpan.', 'success')
        except ValueError as error:
            flash(str(error), 'error')
        return redirect(url_for('index', page='database_payment_ds'), code=303)

    @app.get('/database/payment-ds/download.xlsx')
    def payment_database_download():
        require_access()
        workbook = Workbook()
        sheet = workbook.active
        sheet.title = 'Payment DS'
        headers = ['No.', *(label for _, label in PAYMENT_COLUMNS)]
        sheet.append(headers)
        for cell in sheet[1]:
            cell.font = Font(bold=True, color='FFFFFF')
            cell.fill = PatternFill('solid', fgColor='155E50')
            cell.alignment = Alignment(vertical='center')
        for index, row in enumerate(make_payment_database_rows(get_db()), start=1):
            values = []
            for field, _ in PAYMENT_COLUMNS:
                value = row[field]
                if field in MULTI_VALUE_FIELDS:
                    value = ', '.join(parse_multi_values(value))
                    value = safe_excel_text(value)
                elif field in ('updated_date', 'payment_date') and value:
                    try:
                        value = date.fromisoformat(value)
                    except ValueError:
                        value = safe_excel_text(value)
                elif field == 'nominal' and value:
                    value = float(Decimal(value))
                else:
                    value = safe_excel_text(value)
                values.append(value)
            sheet.append([index, *values])
            sheet.cell(index + 1, 2).number_format = 'dd/mm/yyyy'
            sheet.cell(index + 1, 7).number_format = 'dd/mm/yyyy'
            sheet.cell(index + 1, 8).number_format = '#,##0.00;[Red]-#,##0.00'
        widths = (8, 18, 22, 24, 26, 28, 20, 18, 40, 18)
        for index, width in enumerate(widths, start=1):
            sheet.column_dimensions[get_column_letter(index)].width = width
        sheet.freeze_panes = 'A2'
        sheet.auto_filter.ref = sheet.dimensions
        sheet.row_dimensions[1].height = 24
        output = BytesIO()
        workbook.save(output)
        output.seek(0)
        return send_file(output, mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
                         as_attachment=True, download_name='Data_Base_Payment_DS.xlsx')
