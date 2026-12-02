"""Editable monthly KPI worksheet backed by the existing database dataset."""
import hashlib
import json
import re
import threading
from decimal import Decimal

from flask import request, send_file

from company_directory import INVALID_TEXT
from database_items import (KPI_PENERIMAAN_BULANAN_COLUMNS, KPI_PENERIMAAN_BULANAN_DETAIL_COLUMNS,
                            KPI_PENERIMAAN_BULANAN_MONTH_COLUMNS, create_pdf, display, filter_column,
                            kpi_penerimaan_trigger, parse_amount, parse_date)

DATASET = 'database_kpi_penerimaan_bulanan'
COLUMNS = [(str(index), name) for index, name in enumerate(KPI_PENERIMAAN_BULANAN_COLUMNS)]
DETAIL_COUNT = len(KPI_PENERIMAAN_BULANAN_DETAIL_COLUMNS)
TRIGGER_INDEX = DETAIL_COUNT
MONTH_START = TRIGGER_INDEX + 1
MONTH_END = MONTH_START + len(KPI_PENERIMAAN_BULANAN_MONTH_COLUMNS)
MONTH_FIELDS = frozenset(str(index) for index in range(MONTH_START, MONTH_END))
DETAIL_FIELDS = frozenset(str(index) for index in range(DETAIL_COUNT))
COMPARISON_FIELDS = frozenset(str(index) for index in range(MONTH_END, len(COLUMNS)))
DERIVED_FIELDS = DETAIL_FIELDS | MONTH_FIELDS | COMPARISON_FIELDS
NUMERIC_DETAIL_FIELDS = frozenset(
    str(index) for index, name in enumerate(KPI_PENERIMAAN_BULANAN_DETAIL_COLUMNS)
    if name in ('Arrears after net due date', 'Amount in doc. curr.', 'Amount in local currency')
)
MONTHS = {'JAN': 1, 'FEB': 2, 'MAR': 3, 'APR': 4, 'MEI': 5, 'JUN': 6,
          'JUL': 7, 'AGS': 8, 'SEP': 9, 'OKT': 10, 'NOV': 11, 'DES': 12}
MONTH_CODES = {number: code for code, number in MONTHS.items()}
LETTERS = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ'
_SOURCE_DATA_LOCK = threading.Lock()
_SOURCE_DATA_CACHE = None


def source_cache_entries(clear=False):
    """Inspect or release the derived worksheet lookup under its existing lock."""
    global _SOURCE_DATA_CACHE
    with _SOURCE_DATA_LOCK:
        count = int(_SOURCE_DATA_CACHE is not None)
        if clear:
            _SOURCE_DATA_CACHE = None
        return count


def excel_column_name(number):
    label = ''
    while number:
        number, remainder = divmod(number - 1, 26)
        label = LETTERS[remainder] + label
    return label


COLUMN_LETTERS = [excel_column_name(index + 2) for index in range(len(COLUMNS))]


def month_key(label):
    match = re.fullmatch(r'(JAN|FEB|MAR|APR|MEI|JUN|JUL|AGS|SEP|OKT|NOV|DES) (\d{2})', label)
    if not match:
        return None
    return (2000 + int(match.group(2)), MONTHS[match.group(1)])


def source_data(db):
    """Build detail and exact-month lookups keyed by the source Trigger."""
    global _SOURCE_DATA_CACHE
    schema = db.execute('SELECT columns_json,revision FROM data_sets WHERE dataset=?',
                        ('database_kpi_penerimaan',)).fetchone()
    if schema is None:
        return {}, {}, {}, []
    stats = db.execute('''SELECT COUNT(*),COALESCE(MAX(id),0),COALESCE(SUM(version),0),
                          COALESCE(MAX(updated_at),'') FROM data_items WHERE dataset=?''',
                       ('database_kpi_penerimaan',)).fetchone()
    database_path = db.execute('PRAGMA database_list').fetchone()[2]
    database_identity = database_path or id(db)
    cache_key = (database_identity, schema[0], schema[1], *stats)
    with _SOURCE_DATA_LOCK:
        if _SOURCE_DATA_CACHE and _SOURCE_DATA_CACHE[0] == cache_key:
            return _SOURCE_DATA_CACHE[1]
        result = _build_source_data(db, schema[0])
        _SOURCE_DATA_CACHE = (cache_key, result)
        return result


def _build_source_data(db, columns_json):
    columns = json.loads(columns_json)
    trigger_index = filter_column(columns, ('Trigger',))
    date_index = filter_column(columns, ('Tanggal Penarikan SAP', 'Tanggal Penarikan',
                                         'Snapshot Date', 'Tanggal Snapshot'))
    amount_index = filter_column(columns, ('Amount in local currency', 'Amount in Local Currency',
                                           'Amount in loc.curr.', 'Amt in loc.curr.', 'Local Amount', 'DMBTR'))
    totals = {}
    details = {}
    month_dates = {}
    available_months = {}
    detail_indexes = [
        filter_column(columns, ('Tanggal Penarikan SAP', 'Tanggal Penarikan'))
        if name == 'Tanggal Penarikan SAP' else filter_column(columns, (name,))
        for name in KPI_PENERIMAAN_BULANAN_DETAIL_COLUMNS
    ]
    records = db.execute('SELECT values_json FROM data_items WHERE dataset=? ORDER BY id',
                          ('database_kpi_penerimaan',)).fetchall()
    for record in records:
        values = json.loads(record[0])
        snapshot = parse_date(values[date_index]) if date_index is not None and date_index < len(values) else None
        if snapshot:
            month = (snapshot.year, snapshot.month)
            available_months.setdefault(month, f'{MONTH_CODES[snapshot.month]} {snapshot.year % 100:02d}')
        trigger = (display(values[trigger_index]).strip()
                   if trigger_index is not None and trigger_index < len(values) else '')
        if not trigger:
            trigger = kpi_penerimaan_trigger(columns, values).strip()
        if not trigger:
            continue
        details.setdefault(trigger, [display(values[index]) if index is not None and index < len(values) else ''
                                     for index in detail_indexes])
        amount = parse_amount(values[amount_index]) if amount_index is not None and amount_index < len(values) else None
        if snapshot:
            key = (trigger, month)
            month_dates.setdefault(key, snapshot.isoformat())
            if amount_index is not None:
                totals.setdefault(key, amount if amount is not None else Decimal(0))
    month_options = [{'value': f'{year:04d}-{month:02d}', 'label': label}
                     for (year, month), label in sorted(available_months.items())]
    return totals, details, month_dates, month_options


def source_month_rows(db, year_month):
    """Return every distinct source Trigger with a snapshot in the selected month."""
    totals, details, month_dates, month_options = source_data(db)
    triggers = []
    seen = set()
    dates_by_trigger = {}
    for (trigger, month) in month_dates:
        dates_by_trigger.setdefault(trigger, {})[f'{month[0]:04d}-{month[1]:02d}'] = month_dates[(trigger, month)]
        if month == year_month and trigger not in seen:
            seen.add(trigger)
            triggers.append(trigger)

    rows = []
    for trigger in triggers:
        values = [''] * len(COLUMNS)
        values[TRIGGER_INDEX] = trigger
        values = calculated_values(values, totals, details)
        dates = dates_by_trigger.get(trigger, {})
        rows.append({'values': {field: display(values[index])
                               for index, (field, _) in enumerate(COLUMNS)},
                     'month_dates': dates})
    label = next((item['label'] for item in month_options
                  if item['value'] == f'{year_month[0]:04d}-{year_month[1]:02d}'), '')
    return {'month': label, 'rows': rows, 'total': len(rows)}


def number_text(value):
    if value == value.to_integral_value():
        return str(int(value))
    return format(value.normalize(), 'f')


def calculated_values(values, totals, details):
    """Refresh source detail and monthly amounts from the source KPI dataset."""
    values = list(values)
    values += [''] * (len(COLUMNS) - len(values))
    trigger = display(values[TRIGGER_INDEX]).strip()
    for index, value in enumerate(details.get(trigger, [''] * DETAIL_COUNT)):
        values[index] = value
    for index in range(MONTH_START, MONTH_END):
        key = month_key(COLUMNS[index][1])
        amount = totals.get((trigger, key), Decimal(0))
        values[index] = number_text(amount) if key else ''
    for offset, index in enumerate(range(MONTH_END, len(COLUMNS))):
        previous = parse_amount(values[MONTH_START + offset]) or Decimal(0)
        current = parse_amount(values[MONTH_START + offset + 1]) or Decimal(0)
        values[index] = number_text(previous - current)
    return values


def worksheet_state(db):
    records = db.execute('SELECT id, values_json, version FROM data_items WHERE dataset=? ORDER BY id',
                         (DATASET,)).fetchall()
    schema = db.execute('SELECT columns_json, revision FROM data_sets WHERE dataset=?', (DATASET,)).fetchone()
    source_schema = db.execute('SELECT columns_json FROM data_sets WHERE dataset=?',
                               ('database_kpi_penerimaan',)).fetchone()
    source_records = db.execute('SELECT id,values_json,version FROM data_items WHERE dataset=? ORDER BY id',
                                ('database_kpi_penerimaan',)).fetchall()
    token = json.dumps([list(schema), [list(row) for row in records],
                        list(source_schema) if source_schema else [], [list(row) for row in source_records]])
    totals, details, month_dates, month_options = source_data(db)
    rows = []
    dates_by_trigger = {}
    for (trigger, (year, month)), value in month_dates.items():
        dates_by_trigger.setdefault(trigger, {})[f'{year:04d}-{month:02d}'] = value
    for row in records:
        values = calculated_values(json.loads(row[1]), totals, details)
        trigger = display(values[TRIGGER_INDEX]).strip()
        dates = dates_by_trigger.get(trigger, {})
        rows.append({'id': row[0], 'values': {field: display(values[index])
                     for index, (field, _) in enumerate(COLUMNS)}, 'month_dates': dates})
    return {'revision': int(hashlib.sha256(token.encode()).hexdigest()[:12], 16),
            'available_months': month_options, 'rows': rows}


def worksheet_export_rows(db):
    totals, details, _, _ = source_data(db)
    records = db.execute('SELECT values_json FROM data_items WHERE dataset=? ORDER BY id DESC', (DATASET,))
    rows = []
    for record in records:
        values = calculated_values(json.loads(record[0]), totals, details)
        for field in NUMERIC_DETAIL_FIELDS | MONTH_FIELDS | COMPARISON_FIELDS:
            index = int(field)
            if values[index] != '':
                amount = parse_amount(values[index])
                if amount is not None:
                    values[index] = int(amount) if amount == amount.to_integral_value() else float(amount)
        rows.append(values)
    return rows


def register_kpi_monthly(app, get_db):
    @app.get('/database/kpi-monthly/data')
    def kpi_monthly_data():
        return worksheet_state(get_db())

    @app.get('/database/kpi-monthly/source')
    def kpi_monthly_source():
        match = re.fullmatch(r'(\d{4})-(\d{2})', request.args.get('month', ''))
        if not match or not 1 <= int(match.group(2)) <= 12:
            return {'error': 'Pilih bulan sumber yang valid.'}, 400
        return source_month_rows(get_db(), (int(match.group(1)), int(match.group(2))))

    @app.post('/database/kpi-monthly/pdf')
    def kpi_monthly_pdf():
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict) or not isinstance(payload.get('rows'), list):
            return {'error': 'Data untuk PDF tidak valid.'}, 400
        rows = payload['rows']
        if len(rows) > 10000:
            return {'error': 'PDF mendukung maksimum 10.000 baris.'}, 400
        parsed_rows = []
        for row_number, row in enumerate(rows, 1):
            if not isinstance(row, list) or len(row) != len(COLUMNS):
                return {'error': f'Format baris {row_number} untuk PDF tidak valid.'}, 400
            if any(not isinstance(value, str) or len(value) > 2000 for value in row):
                return {'error': f'Isi baris {row_number} untuk PDF tidak valid.'}, 400
            parsed_rows.append(row)
        title = 'Monitoring KPI Penerimaan'
        period = payload.get('period', '')
        if isinstance(period, str) and period and len(period) <= 32:
            title = f'{title} — {period}'
        search = payload.get('search', '')
        if not isinstance(search, str):
            search = ''
        buffer = create_pdf(title, [label for _, label in COLUMNS], parsed_rows,
                            search[:300], show_currency=False)
        return send_file(buffer, mimetype='application/pdf', as_attachment=False,
                         download_name='monitoring-kpi-penerimaan.pdf')

    @app.post('/database/kpi-monthly/save')
    def kpi_monthly_save():
        try:
            revision = int(request.form.get('revision', ''))
            rows = json.loads(request.form.get('rows', ''))
            if not isinstance(rows, list) or len(rows) > 1000:
                raise ValueError('Maksimum 1.000 baris per tabel.')
            parsed, seen = [], set()
            for number, row in enumerate(rows, 1):
                if not isinstance(row, dict) or not isinstance(row.get('values'), dict):
                    raise ValueError('Isi tabel tidak valid.')
                row_id = row.get('id')
                if row_id is not None:
                    if type(row_id) is not int or row_id < 1 or row_id in seen:
                        raise ValueError('ID baris tidak valid atau duplikat.')
                    seen.add(row_id)
                if set(row['values']) - {field for field, _ in COLUMNS}:
                    raise ValueError('Kolom tidak dikenal.')
                values = []
                for index, (field, label) in enumerate(COLUMNS):
                    value = row['values'].get(field, '')
                    if not isinstance(value, str) or len(value) > 500 or INVALID_TEXT.search(value):
                        raise ValueError(f'Baris {number}, {label}: isi maksimal 500 karakter.')
                    value = value.strip()
                    if field in DERIVED_FIELDS:
                        # Detail, monthly amounts, and comparisons are calculated by the server.
                        value = ''
                    values.append(value)
                if row_id is not None or any(value != '' for value in values):
                    parsed.append((row_id, values))
        except (ValueError, TypeError, OverflowError) as error:
            return {'error': str(error) or 'Isi tabel tidak valid.'}, 400
        db = get_db()
        with db:
            db.execute('BEGIN IMMEDIATE')
            state = worksheet_state(db)
            if revision != state['revision']:
                return {'error': 'Data berubah di tab lain. Muat ulang sebelum menyimpan.'}, 409
            existing = {row['id'] for row in state['rows']}
            if not seen <= existing:
                return {'error': 'ID baris tidak ditemukan pada tabel ini.'}, 400
            for row_id in existing - seen:
                db.execute('DELETE FROM data_items WHERE dataset=? AND id=?', (DATASET, row_id))
            for row_id, values in parsed:
                raw = json.dumps(values, ensure_ascii=False, allow_nan=False)
                if row_id is None:
                    db.execute('INSERT INTO data_items(dataset,values_json) VALUES(?,?)', (DATASET, raw))
                else:
                    db.execute('UPDATE data_items SET values_json=?,version=version+1,updated_at=CURRENT_TIMESTAMP '
                               'WHERE dataset=? AND id=?', (raw, DATASET, row_id))
            return worksheet_state(db)
