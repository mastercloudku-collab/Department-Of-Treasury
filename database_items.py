"""Excel-backed data tables, isolated from the cash-accounting ledger."""
import io
import json
import math
import re
import threading
import time as time_module
import unicodedata
from datetime import date, datetime, time
from decimal import Decimal, InvalidOperation
from pathlib import Path
from urllib.parse import urlencode
from zipfile import ZipFile

from flask import Response, abort, flash, jsonify, redirect, request, send_file, url_for
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.comments import Comment
from openpyxl.utils import get_column_letter
from xlrd import XL_CELL_BOOLEAN, XL_CELL_DATE, XL_CELL_ERROR, XL_CELL_NUMBER, open_workbook, xldate_as_datetime
from werkzeug.utils import secure_filename
from data_quality import quality_filters, quality_view
from document_periods import MONTH_ALIASES, MONTH_NAMES

DEFAULT_COLUMNS = ['Nomor Dokumen', 'Tanggal', 'Pelanggan', 'Keterangan', 'Nominal']
OPEN_ITEM_COLUMNS = [
    'Company Code', 'Customer', 'Customer Name', 'Document Number', 'Fiscal Year',
    'Document Type', 'Document Date', 'Posting Date', 'Reference', 'Assignment',
    'Text', 'Net Due Date', 'Days in Arrears', 'Amount in Document Currency',
    'Document Currency', 'Amount in Local Currency', 'Local Currency',
]
OPEN_ITEM_AGING_COLUMNS = ('Current', '1-45', '46-135', '136-365', '> 365', 'Total', 'Jatuh tempo')
OPEN_ITEM_SOLDTO_COLUMNS = ('TRIGGER', 'Project', 'NAME 2', 'GROUP')
OPEN_ITEM_ARREARS_ALIASES = ('Arrears after net due date', 'Days in Arrears', 'Arrears Days')
OPEN_ITEM_LOCAL_AMOUNT_ALIASES = ('Amount in local currency', 'Amount in Local Currency',
                                  'Amount in loc.curr.', 'Amt in loc.curr.', 'Local Amount', 'DMBTR')
ALL_ITEM_COLUMNS = [
    'Tanggal Penarikan SAP', 'Company Code', 'Customer', 'Name 1', 'Assignment', 'Document Number',
    'Invoice reference', 'Baseline Payment Dte', 'Document Type', 'Clearing Document',
    'Clearing Fiscal Year', 'Posting Date', 'Document Date', 'Net due date',
    'Arrears after net due date', 'Document currency', 'Amount in doc. curr.',
    'Amount in local currency', 'User Name', 'Text', 'Terms of Payment',
    'G/L Account', 'Material', 'Material Description',
]
KPI_PENERIMAAN_COLUMNS = [
    'Tanggal Penarikan', 'Company Code', 'Cust', 'Name 1', 'Assignment', 'Document Number',
    'Invoice reference', 'Baseline Payment Dte', 'Document Type', 'Clearing Document',
    'Clearing Fiscal Year', 'Posting Date', 'Document Date', 'Net due date',
    'Arrears after net due date', 'Document currency', 'Amount in doc. curr.',
    'Amount in local currency', 'User Name', 'Text', 'Terms of Payment',
    'G/L Account', 'Material', 'Material Description',
]
KPI_PENERIMAAN_BULANAN_DETAIL_COLUMNS = ['Tanggal Penarikan SAP', *KPI_PENERIMAAN_COLUMNS[1:]]
KPI_PENERIMAAN_BULANAN_MONTH_COLUMNS = [
    'DES 25', 'JAN 26', 'FEB 26', 'MAR 26', 'APR 26', 'MEI 26',
    'JUN 26', 'JUL 26', 'AGS 26', 'SEP 26', 'OKT 26', 'NOV 26', 'DES 26',
]
KPI_PENERIMAAN_BULANAN_COMPARISON_COLUMNS = [
    'DES - JAN', 'JAN - FEB', 'FEB - MAR', 'MAR - APR', 'APR - MEI', 'MEI - JUN',
    'JUN - JUL', 'JUL - AGS', 'AGS - SEP', 'SEP - OKT', 'OKT - NOV', 'NOV - DES',
]
KPI_PENERIMAAN_BULANAN_COLUMNS = [
    *KPI_PENERIMAAN_BULANAN_DETAIL_COLUMNS, 'TRIGGER',
    *KPI_PENERIMAAN_BULANAN_MONTH_COLUMNS, *KPI_PENERIMAAN_BULANAN_COMPARISON_COLUMNS,
]
KPI_PENERIMAAN_BULANAN_VALUES = frozenset([
    'TRIGGER', *KPI_PENERIMAAN_BULANAN_COMPARISON_COLUMNS,
])
LEGACY_ALL_ITEM_COLUMNS = OPEN_ITEM_COLUMNS + ['Status', 'Clearing Document', 'Clearing Date']
TEMPLATE_COLUMNS = {
    'salin_text_dokumen_bank': ['Tanggal Scanner', 'Kode', 'Name', 'Text'],
    'bank_mandiri_presentasi': [
        'Tanggal Presentasi', 'Nilai', 'Terbilang', 'Draft At', 'Bank / Alamat', 'Drawee',
        'Document Credit Number/SKBDN', 'Date Of Issue', 'Currenct Code, Amount', 'No. Invoice',
        'Tanggal Invoice', 'Nama Barang', 'Beneficary', 'Approve', 'Cabang', 'No. Rekeking',
        'Dokumen', 'Kwintansi', 'BAP', 'BASTB', 'Extra Copy',
    ],
    'ics_register': [
        'Tanggal Pajak', 'Tagihan', 'No. NDO', 'Alamat 1', 'Provinsi', 'Jenis',
        'Uraian', 'Harga Jual', 'Ket PPn', 'PPn', 'Ket PPh', 'PPH', 'Total',
        'Jatuh Tempo', 'Approved', 'Jabatan', 'Nama 1', 'No. HP Pengirim',
        'Unit Kerja', 'Nama 2', 'No. Hp Penerima', 'PT.', 'Alamat 2',
        'Tgl Pengiriman Fisik / SoftFile Dokumen', 'KETERANGAN TAMBAHAN',
    ],
    'ics_alamat': [
        'TAGIHAN', 'Alamat 1', 'PROVINSI', 'JENIS', 'KET PPn 11%', 'KET PPh 22',
        'APPROVED', 'JABATAN', 'NAMA', 'No. HP PENGIRIM', 'UNIT KERJA', 'PT.', 'Alamat 2',
    ],
    'buat_nomor_surat': [
        'No.', 'Description', 'Type', 'Kode Company', 'Work Unit', 'Classification',
        'Title', 'Date', 'To', 'Other Info',
    ],
    'database_nomor_surat': [
        'No.', 'Tanggal Update', 'Nama', 'Description', 'Type', 'Kode Company', 'Kode Unit',
        'Work Unit', 'Kode Class', 'Classification', 'Title', 'Date', 'To', 'Other Info',
    ],
    'fbl5n_open_item': ['Tanggal Penarikan SAP', *OPEN_ITEM_COLUMNS],
    'fbl5n_all_item': ALL_ITEM_COLUMNS,
    'database_kpi_penerimaan': KPI_PENERIMAAN_COLUMNS,
    'database_kpi_penerimaan_bulanan': KPI_PENERIMAAN_BULANAN_COLUMNS,
    'soldto_customer': ['Customer', 'Name 1', 'Project', 'Name 2', 'Group', 'Status Soldto'],
    'action_prognose': ['TAHUN', 'BULAN', 'GRUP', 'CUSTOMER', 'ACTION', 'PROGNOSE', 'EVIDEN'],
    'routing_tanda_tangan': [
        'Jenis Dokumen', 'Group', 'Customer', 'Soldto', 'Project',
        'Nama Pengirim', 'Jabatan Pengirim', 'No. Hp Pengirim', 'Email Pengirim', 'Alamat Pengirim',
        *[f'{field} Optional {group}' for group in range(1, 11)
          for field in ('Nama', 'Jabatan', 'No. Hp', 'Email', 'Alamat')],
    ],
}
SNAPSHOT_DATE_ALIASES = ('Tanggal Penarikan SAP', 'Tanggal Penarikan', 'Snapshot Date', 'Tanggal Snapshot')
DATE_DELETE_FIELDS = {
    'fbl5n_open_item': {'label': 'Clearing Document', 'field': 'clearing_date',
                        'query': 'clearing_delete_date', 'endpoint': 'data_clearing_date_delete',
                        'input_id': 'clearing-delete-date'},
    'fbl5n_all_item': {'label': 'Tanggal Penarikan SAP', 'field': 'sap_date',
                       'query': 'sap_delete_date', 'endpoint': 'data_sap_date_delete',
                       'input_id': 'sap-delete-date'},
}
MAX_FILE_BYTES = 10 * 1024 * 1024
MAX_UPLOAD_FILES = 10
MAX_COLUMNS = 60
MAX_IMPORT_ROWS = 10000
MAX_CELL_LENGTH = 2000
MAX_PDF_ROWS = 2000
MAX_BANK_SCAN_PAGES = 20
PAGE_SIZE = 50
MAX_SELECTION_ROWS = 10000
MONTH_ABBR = ('Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec')
_FONT_LOCK = threading.Lock()
_BANK_OCR_LOCK = threading.Lock()
_BANK_OCR_ENGINE = None
_BANK_SCAN_PROGRESS_LOCK = threading.Lock()
_BANK_SCAN_PROGRESS = {}


def update_bank_scan_progress(scan_id, stage, percent, message, current=0, total=0):
    if not scan_id:
        return
    now = time_module.monotonic()
    with _BANK_SCAN_PROGRESS_LOCK:
        for key, value in list(_BANK_SCAN_PROGRESS.items()):
            if now - value['updated'] > 1800:
                _BANK_SCAN_PROGRESS.pop(key, None)
        if len(_BANK_SCAN_PROGRESS) >= 100 and scan_id not in _BANK_SCAN_PROGRESS:
            oldest = min(_BANK_SCAN_PROGRESS, key=lambda key: _BANK_SCAN_PROGRESS[key]['updated'])
            _BANK_SCAN_PROGRESS.pop(oldest, None)
        previous = _BANK_SCAN_PROGRESS.get(scan_id, {})
        percent = previous.get('percent', 0) if percent is None else percent
        progress = {'stage': stage, 'percent': max(0, min(100, int(percent))),
                    'message': message, 'current': current, 'total': total, 'updated': now}
        _BANK_SCAN_PROGRESS[scan_id] = progress
OPEN_ITEM_FILTERS = (
    ('company_code', 'Company Code', ('Company Code', 'BUKRS')),
    ('customer', 'Customer/Soldto', ('Customer', 'Customer/Soldto', 'Soldto', 'Sold To',
                                    'Customer Number', 'Customer Code', 'Kode Pelanggan', 'KUNNR')),
    ('name1', 'Name 1', ('Name 1', 'Name1', 'Customer Name', 'Nama Customer', 'Nama Pelanggan')),
    ('group', 'Group', ('__soldto_customer_group__',)),
    ('document_type', 'Document Type', ('Document Type', 'Doc Type', 'Jenis Dokumen', 'BLART')),
    ('clearing_document', 'Clearing Document', ('Clearing Document', 'Clearing Doc.',
                                               'Dokumen Clearing', 'AUGBL')),
    ('sap_withdrawal_date', 'Tanggal Penarikan SAP', ('Tanggal Penarikan SAP',)),
)
DATASET_FILTERS = {
    'fbl5n_open_item': OPEN_ITEM_FILTERS,
    'fbl5n_all_item': OPEN_ITEM_FILTERS[:5] + (
        ('sap_withdrawal_date', 'Tanggal Penarikan SAP', ('Tanggal Penarikan SAP',)),
    ),
}
KPI_PENERIMAAN_FILTER_FIELDS = (
    ('company_code', 'Company Code', ('Company Code', 'BUKRS')),
    ('customer', 'Customer', ('Customer', 'Cust', 'Customer/Soldto', 'Customer Code')),
    ('name1', 'Name 1', ('Name 1', 'Name1')),
    ('invoice_reference', 'Invoice reference', ('Invoice reference', 'Invoice Reference')),
    ('document_type', 'Document Type', ('Document Type', 'Doc Type', 'BLART')),
    ('local_amount', 'Amount in local currency', ('Amount in local currency', 'Amount in Local Currency',
                                                  'Amount in loc.curr.', 'Amt in loc.curr.', 'DMBTR')),
    ('trigger', 'Trigger', ('Trigger',)),
)
KPI_MONTH_LABELS = ('JAN', 'FEB', 'MAR', 'APR', 'MEI', 'JUN', 'JUL', 'AGS', 'SEP', 'OKT', 'NOV', 'DES')


def filter_column(columns, aliases):
    normalize = lambda value: re.sub(r'[^a-z0-9]', '', value.casefold())
    indexes = {normalize(column): index for index, column in enumerate(columns)}
    return next((indexes[normalize(alias)] for alias in aliases if normalize(alias) in indexes), None)


def parse_bank_text_rows(lines):
    """Parse OCR text where each bank field starts with a code such as ``B5:``."""
    cleaned = [re.sub(r'\s+', ' ', str(line)).strip() for line in lines if str(line).strip()]
    starts = []
    for index, line in enumerate(cleaned):
        match = re.match(r'^\s*(?:\d+\s+)?((?:[A-Z]\d{1,3}[A-Z]?|\d{2,3}[A-Z]?))(?=\s|:|$)\s*:?\s*(.*)$',
                         line, re.IGNORECASE)
        if match:
            starts.append((index, match.group(1).upper(), match.group(2)))
    rows = []
    for offset, (start, code, remainder) in enumerate(starts):
        end = starts[offset + 1][0] if offset + 1 < len(starts) else min(len(cleaned), start + 5)
        body = ' '.join([remainder, *cleaned[start + 1:end]]).strip()
        body = re.sub(r'\b(?:Name|Text)\s*[:=]?\s*', ' ', body, flags=re.IGNORECASE)
        body = re.sub(r'\s+', ' ', body).strip(' :;|')
        token = re.search(r'(?=[A-Z0-9]*[A-Z])(?=[A-Z0-9]*\d)[A-Z0-9]{10,}', body, re.IGNORECASE)
        if not token:
            continue
        name = body[:token.start()].strip(' :;|=-')
        value = token.group(0)
        # Drop any OCR material after the extracted field value.
        if name and len(name) <= 200 and len(value) <= MAX_CELL_LENGTH:
            rows.append([code, name, value])
    unique = []
    seen = set()
    for row in rows:
        key = tuple(value.casefold() for value in row)
        if key not in seen:
            unique.append(row)
            seen.add(key)
    return unique


def bank_text_field_codes(lines):
    pattern = re.compile(r'(?<![A-Z0-9])(?:[A-Z]\d{1,3}[A-Z]?|\d{2,3}[A-Z]?)(?![A-Z0-9])',
                         re.IGNORECASE)
    return [match.group(0).upper() for line in lines for match in pattern.finditer(str(line))]


def kpi_penerimaan_trigger(columns, values):
    invoice_reference_index = filter_column(columns, ('Invoice reference', 'Invoice Reference'))
    document_date_index = filter_column(columns, ('Document Date',))
    if invoice_reference_index is None or document_date_index is None:
        return ''

    def value_part(index):
        value = display(values[index]) if index < len(values) else ''
        parsed = parse_date(value)
        return parsed.isoformat() if parsed else value

    return value_part(invoice_reference_index) + value_part(document_date_index)


def with_kpi_penerimaan_trigger(columns, rows):
    output_columns = list(columns)
    material_index = filter_column(output_columns, ('Material Description', 'Material desc.'))
    trigger_index = (material_index + 1) if material_index is not None else len(output_columns)
    output_columns.insert(trigger_index, 'Trigger')

    def output_rows():
        for row in rows:
            values = list(row)
            values.insert(trigger_index, kpi_penerimaan_trigger(columns, values))
            yield values

    return output_columns, output_rows()


def kpi_penerimaan_trigger_formula(columns, row_number):
    invoice_reference_index = filter_column(columns, ('Invoice reference', 'Invoice Reference'))
    document_date_index = filter_column(columns, ('Document Date',))
    if invoice_reference_index is None or document_date_index is None:
        return None

    def value_expression(index):
        ref = f'{get_column_letter(index + 1)}{row_number}'
        return f'IF({ref}="","",IFERROR(TEXT({ref},"yyyy-mm-dd"),{ref}))'

    return '=' + value_expression(invoice_reference_index) + '&' + value_expression(document_date_index)


def open_item_aging_values(columns, values):
    """Calculate the requested local-currency aging buckets for one Open Item row."""
    arrears_index = filter_column(columns, OPEN_ITEM_ARREARS_ALIASES)
    amount_index = filter_column(columns, OPEN_ITEM_LOCAL_AMOUNT_ALIASES)
    if (arrears_index is None or amount_index is None or
            arrears_index >= len(values) or amount_index >= len(values)):
        return [None] * len(OPEN_ITEM_AGING_COLUMNS)
    arrears = parse_amount(values[arrears_index])
    amount = parse_amount(values[amount_index])
    if arrears is None or amount is None:
        return [None] * len(OPEN_ITEM_AGING_COLUMNS)
    buckets = [
        amount if arrears < 1 else Decimal(0),
        amount if 0 < arrears < 46 else Decimal(0),
        amount if 45 < arrears < 136 else Decimal(0),
        amount if 135 < arrears < 366 else Decimal(0),
        amount if arrears > 365 else Decimal(0),
    ]
    return [*buckets, sum(buckets, Decimal(0)), buckets[3] + buckets[4]]


def open_item_aging_formulas(columns, row_number):
    """Build Excel formulas for the seven Open Item aging columns."""
    arrears_index = filter_column(columns, OPEN_ITEM_ARREARS_ALIASES)
    amount_index = filter_column(columns, OPEN_ITEM_LOCAL_AMOUNT_ALIASES)
    if arrears_index is None or amount_index is None:
        return [None] * len(OPEN_ITEM_AGING_COLUMNS)
    arrears_ref = f'{get_column_letter(arrears_index + 1)}{row_number}'
    amount_ref = f'{get_column_letter(amount_index + 1)}{row_number}'
    bucket_start = len(columns) + 1
    refs = [f'{get_column_letter(bucket_start + index)}{row_number}' for index in range(5)]
    return [
        f'=IFERROR(IF({arrears_ref}<1,{amount_ref},0),0)',
        f'=IFERROR(IF(AND({arrears_ref}>0,{arrears_ref}<46),{amount_ref},0),0)',
        f'=IFERROR(IF(AND({arrears_ref}>45,{arrears_ref}<136),{amount_ref},0),0)',
        f'=IFERROR(IF(AND({arrears_ref}>135,{arrears_ref}<366),{amount_ref},0),0)',
        f'=IFERROR(IF({arrears_ref}>365,{amount_ref},0),0)',
        f'=SUM({refs[0]}:{refs[-1]})',
        f'=SUM({refs[3]}:{refs[4]})',
    ]


def filter_expression(index, db=None):
    """Match the same text used by display(), preserving codes and empty cells."""
    path = f"'$[{index}]'"
    if getattr(db, 'is_postgres', False):
        value = f"(values_json::jsonb)->>{index}"
        kind = f"jsonb_typeof((values_json::jsonb)->{index})"
        return (f"CASE {kind} WHEN 'boolean' THEN UPPER({value}) "
                f"WHEN 'null' THEN '' ELSE COALESCE({value}, '') END")
    if getattr(db, 'is_mariadb', False):
        value = f"JSON_UNQUOTE(JSON_EXTRACT(values_json, {path}))"
        kind = f"JSON_TYPE(JSON_EXTRACT(values_json, {path}))"
        return (f"CASE {kind} WHEN 'BOOLEAN' THEN IF({value}='true','TRUE','FALSE') "
                f"WHEN 'NULL' THEN '' ELSE COALESCE({value}, '') END")
    return (f"CASE json_type(values_json, {path}) WHEN 'true' THEN 'TRUE' "
            f"WHEN 'false' THEN 'FALSE' ELSE COALESCE(CAST(json_extract(values_json, {path}) AS TEXT), '') END")


def customer_filter_key(value):
    value = re.sub(r'\s+', '', unicodedata.normalize('NFKC', value).strip()).casefold()
    if value.isdigit():
        return value.lstrip('0') or '0'
    return value


class SelectionError(ValueError):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


class FormulaCell:
    def __init__(self, formula):
        self.formula = formula


def sap_date_layout(columns):
    """Place the extraction date first, beside the UI row number; None adds a blank cell."""
    normalized = [re.sub(r'[^a-z0-9]', '', name.casefold()) for name in columns]
    if 'companycode' not in normalized:
        return list(columns), list(range(len(columns)))
    date_index = normalized.index('tanggalpenarikansap') if 'tanggalpenarikansap' in normalized else None
    positions = [index for index in range(len(columns)) if index != date_index]
    positions.insert(0, date_index)
    return (['Tanggal Penarikan SAP' if index == date_index else columns[index] for index in positions], positions)


def sap_date_values(values, positions):
    return [values[index] if index is not None and index < len(values) else '' for index in positions]


def migrate_sap_date(db):
    dataset = 'fbl5n_all_item'
    schema = db.execute('SELECT columns_json FROM data_sets WHERE dataset=?', (dataset,)).fetchone()
    if schema is None:
        return
    columns = json.loads(schema[0])
    updated, positions = sap_date_layout(columns)
    if columns == updated:
        return
    records = db.execute('SELECT id,values_json FROM data_items WHERE dataset=?', (dataset,)).fetchall()
    changes = []
    for record in records:
        values = json.loads(record[1])
        if not isinstance(values, list) or len(values) > len(columns):
            raise ValueError('Data ALL ITEM tidak sesuai kolom tersimpan; pembaruan dibatalkan.')
        changes.append((json.dumps(sap_date_values(values, positions), ensure_ascii=False), record[0]))
    db.executemany('''UPDATE data_items SET values_json=?,version=version+1,updated_at=CURRENT_TIMESTAMP
        WHERE id=? AND dataset='fbl5n_all_item' ''', changes)
    db.execute('UPDATE data_sets SET columns_json=?,revision=revision+1 WHERE dataset=?',
               (json.dumps(updated, ensure_ascii=False), dataset))


def migrate_all_item_columns(db):
    """Align older ALL ITEM headers and values with the current SAP template."""
    dataset = 'fbl5n_all_item'
    schema = db.execute('SELECT columns_json FROM data_sets WHERE dataset=?', (dataset,)).fetchone()
    if schema is None:
        return
    columns = json.loads(schema[0])
    arrears_index = filter_column(columns, ('Arrears after net due date',))
    legacy_arrears_index = filter_column(columns, ('Arrears', 'Days in Arrears', 'Arrears Days'))
    currency_index = filter_column(columns, ('Document currency', 'Document Currency'))
    legacy_currency_index = filter_column(columns, ('Currency',))
    if legacy_arrears_index is None and legacy_currency_index is None:
        return

    updated = []
    for index, name in enumerate(columns):
        if index == legacy_arrears_index:
            if arrears_index is not None:
                continue
            updated.append('Arrears after net due date')
        elif index == legacy_currency_index:
            if currency_index is not None:
                continue
            updated.append('Document currency')
        else:
            updated.append(name)
    if not any(name.casefold() in ('currency', 'document currency') for name in updated) and legacy_currency_index is None:
        currency_insert = filter_column(updated, ('Amount in doc. curr.',))
        updated.insert(currency_insert if currency_insert is not None else len(updated), 'Document currency')

    records = db.execute('SELECT id,values_json FROM data_items WHERE dataset=?', (dataset,)).fetchall()
    changes = []
    for record_id, raw_values in records:
        values = json.loads(raw_values)
        if not isinstance(values, list) or len(values) > len(columns):
            raise ValueError('Data ALL ITEM tidak sesuai kolom tersimpan; pembaruan dibatalkan.')
        old_values = {name.casefold(): values[index] if index < len(values) else ''
                      for index, name in enumerate(columns)}
        currency_value = (old_values.get('document currency') or old_values.get('currency') or '')
        arrears_value = (old_values.get('arrears after net due date') if arrears_index is not None
                         else old_values.get('arrears', old_values.get('days in arrears',
                                                                      old_values.get('arrears days', ''))))
        migrated = []
        for name in updated:
            key = name.casefold()
            if key in ('currency', 'document currency'):
                migrated.append(currency_value)
            elif key in ('arrears', 'arrears after net due date'):
                migrated.append(arrears_value)
            else:
                migrated.append(old_values.get(key, ''))
        changes.append((json.dumps(migrated, ensure_ascii=False), record_id))
    db.executemany('''UPDATE data_items SET values_json=?,version=version+1,updated_at=CURRENT_TIMESTAMP
        WHERE id=? AND dataset='fbl5n_all_item' ''', changes)
    if columns != updated:
        db.execute('UPDATE data_sets SET columns_json=?,revision=revision+1 WHERE dataset=?',
                   (json.dumps(updated, ensure_ascii=False), dataset))


def normalize_all_item_upload(headers, rows):
    """Accept both current headers and the immediately previous ALL ITEM template."""
    headers = list(headers)
    rows = [list(row) for row in rows]
    arrears_index = filter_column(headers, ('Arrears after net due date',))
    old_arrears_index = filter_column(headers, ('Arrears', 'Days in Arrears', 'Arrears Days'))
    if old_arrears_index is not None:
        if arrears_index is None:
            headers[old_arrears_index] = 'Arrears after net due date'
        else:
            headers, rows = _drop_upload_column(headers, rows, old_arrears_index)

    currency_index = filter_column(headers, ('Document currency', 'Document Currency'))
    document_currency_index = filter_column(headers, ('Currency',))
    if document_currency_index is not None:
        if currency_index is None:
            headers[document_currency_index] = 'Document currency'
        else:
            for row in rows:
                while len(row) <= max(currency_index, document_currency_index):
                    row.append('')
                if row[currency_index] in ('', None):
                    row[currency_index] = row[document_currency_index]
            headers, rows = _drop_upload_column(headers, rows, document_currency_index)
    return headers, rows


def _drop_upload_column(headers, rows, index):
    return ([name for position, name in enumerate(headers) if position != index],
            [[value for position, value in enumerate(row) if position != index] for row in rows])


def migrate_open_item_snapshot_date(db):
    """Add a snapshot date column without discarding existing Open Item values."""
    dataset = 'fbl5n_open_item'
    schema = db.execute('SELECT columns_json FROM data_sets WHERE dataset=?', (dataset,)).fetchone()
    if schema is None:
        return
    columns = json.loads(schema[0])
    if filter_column(columns, SNAPSHOT_DATE_ALIASES) is not None:
        return
    updated = ['Tanggal Penarikan SAP', *columns]
    records = db.execute('SELECT id,values_json FROM data_items WHERE dataset=?', (dataset,)).fetchall()
    changes = []
    for record in records:
        values = json.loads(record[1])
        if not isinstance(values, list) or len(values) > len(columns):
            raise ValueError('Data OPEN ITEM tidak sesuai kolom tersimpan; pembaruan dibatalkan.')
        values.insert(0, '')
        changes.append((json.dumps(values, ensure_ascii=False), record[0]))
    db.executemany('''UPDATE data_items SET values_json=?,version=version+1,updated_at=CURRENT_TIMESTAMP
        WHERE id=? AND dataset='fbl5n_open_item' ''', changes)
    db.execute('UPDATE data_sets SET columns_json=?,revision=revision+1 WHERE dataset=?',
               (json.dumps(updated, ensure_ascii=False), dataset))


def migrate_bank_text_scanner_date(db):
    """Prepend scan date to existing bank text rows without dropping their contents."""
    dataset = 'salin_text_dokumen_bank'
    schema = db.execute('SELECT columns_json FROM data_sets WHERE dataset=?', (dataset,)).fetchone()
    if schema is None:
        return
    columns = json.loads(schema[0])
    if 'Tanggal Scanner' in columns:
        return
    updated = ['Tanggal Scanner', *columns]
    records = db.execute('SELECT id,values_json FROM data_items WHERE dataset=?', (dataset,)).fetchall()
    changes = []
    for record in records:
        values = json.loads(record[1])
        if not isinstance(values, list) or len(values) > len(columns):
            raise ValueError('Data Salin Text Dokumen Bank tidak sesuai kolom tersimpan; pembaruan dibatalkan.')
        changes.append((json.dumps(['', *values], ensure_ascii=False), record[0]))
    db.executemany('''UPDATE data_items SET values_json=?,version=version+1,updated_at=CURRENT_TIMESTAMP
        WHERE id=? AND dataset=?''', [(value, item_id, dataset) for value, item_id in changes])
    db.execute('UPDATE data_sets SET columns_json=?,revision=revision+1 WHERE dataset=?',
               (json.dumps(updated, ensure_ascii=False), dataset))


def init_tables(db, datasets):
    db.execute('''CREATE TABLE IF NOT EXISTS data_sets (
        dataset VARCHAR(255) PRIMARY KEY, columns_json TEXT NOT NULL, revision INTEGER NOT NULL DEFAULT 1)''')
    db.execute('''CREATE TABLE IF NOT EXISTS data_items (
        id INTEGER PRIMARY KEY AUTOINCREMENT, dataset VARCHAR(255) NOT NULL,
        values_json TEXT NOT NULL, version INTEGER NOT NULL DEFAULT 1,
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY(dataset) REFERENCES data_sets(dataset))''')
    db.execute('CREATE INDEX IF NOT EXISTS data_items_dataset ON data_items(dataset, id)')
    db.execute('''CREATE TABLE IF NOT EXISTS action_prognose_evidence (
        item_id INTEGER PRIMARY KEY,
        filename TEXT NOT NULL,
        content BLOB NOT NULL,
        FOREIGN KEY(item_id) REFERENCES data_items(id) ON DELETE CASCADE
    )''')
    for dataset in datasets:
        db.execute('INSERT OR IGNORE INTO data_sets(dataset,columns_json) VALUES(?,?)',
                   (dataset, json.dumps(TEMPLATE_COLUMNS.get(dataset, DEFAULT_COLUMNS), ensure_ascii=False)))
        # Upgrade only untouched, empty starter tables; uploaded layouts and records stay intact.
        if dataset in TEMPLATE_COLUMNS:
            row = db.execute('SELECT columns_json FROM data_sets WHERE dataset=?', (dataset,)).fetchone()
            old_columns = json.loads(row[0])
            if (old_columns == DEFAULT_COLUMNS or
                    dataset == 'fbl5n_open_item' and old_columns == OPEN_ITEM_COLUMNS or
                    dataset == 'fbl5n_all_item' and old_columns == LEGACY_ALL_ITEM_COLUMNS):
                db.execute('''UPDATE data_sets SET columns_json=?, revision=revision+1
                    WHERE dataset=? AND NOT EXISTS(SELECT 1 FROM data_items WHERE dataset=?)''',
                    (json.dumps(TEMPLATE_COLUMNS[dataset], ensure_ascii=False), dataset, dataset))
    if 'buat_nomor_surat' in datasets:
        migrate_letter_number_columns(db)
    if 'database_nomor_surat' in datasets:
        migrate_nomor_surat_columns(db)
    if 'ics_alamat' in datasets:
        migrate_ics_alamat_columns(db)
    if 'ics_register' in datasets:
        migrate_ics_register_columns(db)
    if 'fbl5n_all_item' in datasets:
        migrate_sap_date(db)
        migrate_all_item_columns(db)
    if 'fbl5n_open_item' in datasets:
        migrate_open_item_snapshot_date(db)
    if 'salin_text_dokumen_bank' in datasets:
        migrate_bank_text_scanner_date(db)
    if 'database_kpi_penerimaan_bulanan' in datasets:
        migrate_kpi_monthly_bulan(db)
    if 'routing_tanda_tangan' in datasets:
        migrate_signature_routing_columns(db)


def migrate_signature_routing_columns(db):
    dataset = 'routing_tanda_tangan'
    row = db.execute('SELECT columns_json FROM data_sets WHERE dataset=?', (dataset,)).fetchone()
    if row is None:
        return
    old_columns = json.loads(row[0])
    target_columns = TEMPLATE_COLUMNS[dataset]
    if old_columns == target_columns:
        return
    if old_columns[:10] != target_columns[:10] or any(name not in target_columns for name in old_columns):
        return
    rows = db.execute('SELECT id, values_json FROM data_items WHERE dataset=?', (dataset,)).fetchall()
    old_indexes = {name: index for index, name in enumerate(old_columns)}
    for item in rows:
        values = json.loads(item['values_json'])
        upgraded = [values[old_indexes[name]] if name in old_indexes and old_indexes[name] < len(values) else ''
                    for name in target_columns]
        db.execute('UPDATE data_items SET values_json=?, version=version+1, updated_at=CURRENT_TIMESTAMP WHERE id=?',
                   (json.dumps(upgraded, ensure_ascii=False), item['id']))
    db.execute('UPDATE data_sets SET columns_json=?, revision=revision+1 WHERE dataset=?',
               (json.dumps(target_columns, ensure_ascii=False), dataset))


def migrate_letter_number_columns(db):
    dataset = 'buat_nomor_surat'
    row = db.execute('SELECT columns_json FROM data_sets WHERE dataset=?', (dataset,)).fetchone()
    if row is None:
        return
    target = TEMPLATE_COLUMNS[dataset]
    old_columns = json.loads(row[0])
    if old_columns == target:
        return
    records = db.execute('SELECT id,values_json FROM data_items WHERE dataset=?', (dataset,)).fetchall()
    changes = []
    for record in records:
        old_values = json.loads(record[1])
        old_data = {column: old_values[index] for index, column in enumerate(old_columns)
                    if index < len(old_values)}
        values = [old_data.get(column, '') for column in target]
        changes.append((json.dumps(values, ensure_ascii=False), record[0]))
    if changes:
        db.executemany('UPDATE data_items SET values_json=?,version=version+1,updated_at=CURRENT_TIMESTAMP WHERE id=?',
                       changes)
    db.execute('UPDATE data_sets SET columns_json=?,revision=revision+1 WHERE dataset=?',
               (json.dumps(target, ensure_ascii=False), dataset))


def migrate_nomor_surat_columns(db):
    dataset = 'database_nomor_surat'
    row = db.execute('SELECT columns_json FROM data_sets WHERE dataset=?', (dataset,)).fetchone()
    if row is None:
        return
    columns = json.loads(row[0])
    if 'Kode Company' in columns:
        return
    insert_at = columns.index('Kode Unit') if 'Kode Unit' in columns else (
        columns.index('Type') + 1 if 'Type' in columns else len(columns))
    updated = [*columns[:insert_at], 'Kode Company', *columns[insert_at:]]
    db.execute('UPDATE data_sets SET columns_json=?,revision=revision+1 WHERE dataset=?',
               (json.dumps(updated, ensure_ascii=False), dataset))
    records = db.execute('SELECT id,values_json FROM data_items WHERE dataset=?', (dataset,)).fetchall()
    changes = []
    for record in records:
        values = json.loads(record[1])
        values.insert(insert_at, '')
        changes.append((json.dumps(values, ensure_ascii=False), record[0]))
    if changes:
        db.executemany('''UPDATE data_items SET values_json=?,version=version+1,
            updated_at=CURRENT_TIMESTAMP WHERE id=?''', changes)


def migrate_ics_alamat_columns(db):
    dataset = 'ics_alamat'
    row = db.execute('SELECT columns_json FROM data_sets WHERE dataset=?', (dataset,)).fetchone()
    if row is None:
        return
    columns = json.loads(row[0])
    address_indexes = [index for index, name in enumerate(columns)
                       if str(name).strip().casefold() == 'alamat']
    if len(address_indexes) < 2:
        return
    columns[address_indexes[0]] = 'Alamat 1'
    columns[address_indexes[1]] = 'Alamat 2'
    db.execute('UPDATE data_sets SET columns_json=?,revision=revision+1 WHERE dataset=?',
               (json.dumps(columns, ensure_ascii=False), dataset))


def unique_duplicate_headers(headers):
    totals = {}
    for name in headers:
        key = str(name).strip().casefold()
        totals[key] = totals.get(key, 0) + 1
    reserved = {str(name).strip().casefold() for name in headers
                if totals[str(name).strip().casefold()] == 1}
    occurrences, used, result = {}, set(), []
    for name in headers:
        key = str(name).strip().casefold()
        if totals[key] > 1:
            occurrences[key] = occurrences.get(key, 0) + 1
            suffix = occurrences[key]
            candidate = f'{str(name).strip()} {suffix}'
            while candidate.casefold() in used or candidate.casefold() in reserved:
                suffix += 1
                candidate = f'{str(name).strip()} {suffix}'
            occurrences[key] = suffix
        else:
            candidate = str(name).strip()
        used.add(candidate.casefold())
        result.append(candidate)
    return result


def migrate_ics_register_columns(db):
    dataset = 'ics_register'
    row = db.execute('SELECT columns_json FROM data_sets WHERE dataset=?', (dataset,)).fetchone()
    if row is None:
        return
    old_columns = json.loads(row[0])
    no_indexes = [index for index, name in enumerate(old_columns)
                  if str(name).strip().casefold() == 'no']
    source_columns = [name for index, name in enumerate(old_columns) if index not in no_indexes]
    normalized_columns = unique_duplicate_headers(source_columns)
    target_columns = TEMPLATE_COLUMNS[dataset]
    if normalized_columns == target_columns and not no_indexes:
        return

    records = db.execute('SELECT id,values_json FROM data_items WHERE dataset=?', (dataset,)).fetchall()
    changes = []
    for record in records:
        old_values = json.loads(record[1])
        source_values = [value for index, value in enumerate(old_values) if index not in no_indexes]
        values_by_name = {str(name).strip().casefold(): source_values[index]
                          for index, name in enumerate(normalized_columns)
                          if index < len(source_values)}
        values = [values_by_name.get(str(name).strip().casefold(), '') for name in target_columns]
        changes.append((json.dumps(values, ensure_ascii=False), record[0]))
    if changes:
        db.executemany('UPDATE data_items SET values_json=?,version=version+1,updated_at=CURRENT_TIMESTAMP WHERE id=?',
                       changes)
    db.execute('UPDATE data_sets SET columns_json=?,revision=revision+1 WHERE dataset=?',
               (json.dumps(target_columns, ensure_ascii=False), dataset))


def migrate_kpi_monthly_bulan(db):
    """Expand the old monthly worksheet while preserving its editable values."""
    dataset = 'database_kpi_penerimaan_bulanan'
    unique_month_columns = list(dict.fromkeys(KPI_PENERIMAAN_BULANAN_MONTH_COLUMNS))
    old_columns = ['TRIGGER', *unique_month_columns,
                   *KPI_PENERIMAAN_BULANAN_COMPARISON_COLUMNS]
    old_columns_with_bulan = ['BULAN', *old_columns]
    previous_detail_columns = KPI_PENERIMAAN_COLUMNS[1:]
    previous_expanded_columns = [*previous_detail_columns, 'TRIGGER',
                                 *unique_month_columns, *KPI_PENERIMAAN_BULANAN_COMPARISON_COLUMNS]
    previous_duplicate_month_columns = []
    for name in unique_month_columns:
        previous_duplicate_month_columns.append(name)
        if name == 'OKT 26':
            previous_duplicate_month_columns.append(name)
    previous_duplicate_expanded_columns = [*previous_detail_columns, 'TRIGGER',
                                           *previous_duplicate_month_columns,
                                           *KPI_PENERIMAAN_BULANAN_COMPARISON_COLUMNS]
    schema = db.execute('SELECT columns_json FROM data_sets WHERE dataset=?', (dataset,)).fetchone()
    if schema is None:
        return
    stored_columns = json.loads(schema[0])
    if stored_columns == KPI_PENERIMAAN_BULANAN_COLUMNS:
        return
    if stored_columns not in (old_columns, old_columns_with_bulan, previous_expanded_columns,
                              previous_duplicate_expanded_columns):
        return
    records = db.execute('SELECT id,values_json FROM data_items WHERE dataset=?', (dataset,)).fetchall()
    changes = []
    for record in records:
        values = json.loads(record[1])
        if not isinstance(values, list) or len(values) > len(stored_columns):
            raise ValueError('Data Monitoring KPI Penerimaan tidak sesuai kolom tersimpan; pembaruan dibatalkan.')
        old_values = {name: values[index] for index, name in enumerate(stored_columns)
                      if index < len(values)}
        new_values = [''] * len(KPI_PENERIMAAN_BULANAN_COLUMNS)
        for index, name in enumerate(KPI_PENERIMAAN_BULANAN_COLUMNS):
            if name in old_values and (name == 'TRIGGER' or name in KPI_PENERIMAAN_BULANAN_COMPARISON_COLUMNS):
                new_values[index] = old_values[name]
        changes.append((json.dumps(new_values, ensure_ascii=False), record[0]))
    db.executemany('''UPDATE data_items SET values_json=?,version=version+1,updated_at=CURRENT_TIMESTAMP
        WHERE id=? AND dataset='database_kpi_penerimaan_bulanan' ''', changes)
    db.execute('UPDATE data_sets SET columns_json=?,revision=revision+1 WHERE dataset=?',
               (json.dumps(KPI_PENERIMAAN_BULANAN_COLUMNS, ensure_ascii=False), dataset))


def create_excel_template(dataset, columns):
    """Blank upload sheet first, followed by instructions that are never imported."""
    columns = list(columns)
    if dataset == 'database_kpi_penerimaan' and filter_column(columns, ('Trigger',)) is None:
        material_index = filter_column(columns, ('Material Description', 'Material desc.'))
        columns.insert(material_index + 1 if material_index is not None else len(columns), 'Trigger')
    is_open_item = dataset == 'fbl5n_open_item'
    base_columns = columns
    if is_open_item:
        columns = [*base_columns, *OPEN_ITEM_AGING_COLUMNS]
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = 'Data'
    sheet.append(columns)
    sheet.freeze_panes = 'A2'
    sheet.auto_filter.ref = f'A1:{get_column_letter(len(columns))}101'
    for index, name in enumerate(columns, 1):
        header = sheet.cell(1, index)
        header.data_type = 's'
        header.font = Font(bold=True, color='FFFFFF')
        header.fill = PatternFill('solid', fgColor='155E50')
        sheet.column_dimensions[get_column_letter(index)].width = min(38, max(20, len(name) + 3))
        if name in ('Fiscal Year', 'Days in Arrears', 'Clearing Fiscal Year', 'Arrears', 'Arrears after net due date'):
            number_format, hint = '0', 'Isi angka bulat.'
        elif is_open_item and name in OPEN_ITEM_AGING_COLUMNS:
            number_format, hint = '#,##0.00;[Red]-#,##0.00;0', 'Bucket aging dihitung otomatis dari Arrears after net due date dan Amount in local currency.'
        elif is_date_column(name):
            number_format, hint = 'dd-mmm-yyyy', 'Isi tanggal Excel, ditampilkan sebagai DD-MMM-YYYY.'
        elif is_amount_column(name):
            number_format, hint = '#,##0.00;[Red]-#,##0.00', 'Isi angka, tanpa simbol mata uang. Gunakan Paste Values untuk hasil rumus.'
        else:
            number_format, hint = '@', 'Isi sebagai teks agar kode dan nol di depan tetap utuh.'
        if dataset == 'fbl5n_all_item' and name in ('Currency', 'Document currency'):
            hint = 'Isi sesuai kolom Document currency pada laporan SAP.'
        if name == 'Status':
            hint = 'Isi Open atau Cleared sesuai laporan sumber. Status tidak dihitung otomatis.'
        sheet.column_dimensions[get_column_letter(index)].number_format = number_format
        header.comment = Comment(hint, 'SIG — Department Of Treasury')
        for row in range(2, 102):
            cell = sheet.cell(row, index)
            cell.number_format = number_format
            if is_open_item and name in OPEN_ITEM_AGING_COLUMNS:
                formula = open_item_aging_formulas(base_columns, row)[OPEN_ITEM_AGING_COLUMNS.index(name)]
                if formula:
                    cell.value = formula
            elif dataset == 'database_kpi_penerimaan' and name == 'Trigger':
                formula = kpi_penerimaan_trigger_formula(base_columns, row)
                if formula:
                    cell.value = formula
    help_sheet = workbook.create_sheet('Petunjuk')
    instructions = [
        ('Template', dataset.upper().replace('_', ' ')),
        ('Cara mengisi', 'Isi sheet Data mulai baris 2. Jangan ubah header jika tabel sudah memiliki data.'),
        ('Kolom', 'Template awal aplikasi memakai kolom umum laporan pelanggan. Layout ekspor SAP dapat berbeda.'),
        ('Kode', 'Kolom kode berformat teks untuk mempertahankan nol awal. Saat menempel data gunakan Paste Values.'),
        ('Tanggal', 'Gunakan tanggal Excel atau teks YYYY-MM-DD.'),
        ('Nominal', 'Gunakan angka tanpa simbol mata uang. Nominal negatif diperbolehkan.'),
        ('Rumus', 'Rumus Excel tidak diimpor. Salin hasilnya dengan Paste Values.'),
        ('Upload', 'Maksimal 10 MB / 10.000 baris. Sheet Data dibaca; sheet Petunjuk diabaikan.'),
        ('Data lama', 'Upload menambahkan baris. Upload ulang file yang sama akan menambahkan duplikat.'),
    ]
    if dataset == 'database_kpi_penerimaan':
        instructions[2] = ('Kolom', 'Gunakan susunan kolom KPI Penerimaan pada sheet Data. Nomor No. dibuat otomatis pada tabel aplikasi.')
        instructions.append(('Trigger', 'Formula menggabungkan Invoice reference dan Document Date. Aplikasi menghitung ulang nilai saat upload.'))
    if dataset == 'fbl5n_all_item':
        instructions[2] = ('Kolom', 'Gunakan susunan kolom FBL5N ALL ITEM pada sheet Data dan pertahankan semua header.')
        instructions.append(('Clearing', 'Isi Clearing Document dan informasi clearing lainnya sesuai kolom tabel dan laporan sumber; boleh kosong bila tidak tersedia.'))
        instructions.append(('Arrears after net due date', 'Isi jumlah hari keterlambatan sesuai laporan SAP.'))
        instructions.append(('Document currency', 'Isi sesuai kolom Document currency pada laporan SAP.'))
        if 'Tanggal Penarikan SAP' in columns:
            instructions.append(('Tanggal Penarikan SAP', 'Isi tanggal pengambilan data dari SAP. Kolom pertama pada template ini tampil di samping nomor urut pada aplikasi, sebelum Company Code. Data lama dibiarkan kosong jika tanggalnya belum diketahui.'))
    if dataset == 'fbl5n_open_item':
        instructions.append(('Open item', 'Isi item terbuka sesuai tanggal acuan laporan sumber. Aplikasi tidak menghitung status SAP otomatis.'))
        instructions.append(('Bucket aging', 'Kolom Current, 1-45, 46-135, 136-365, > 365, Total, dan Jatuh tempo dihitung otomatis dari Arrears after net due date serta Amount in local currency. Saat upload, aplikasi menghitung ulang kolom-kolom tersebut.'))
    for row in instructions:
        help_sheet.append(row)
    help_sheet.column_dimensions['A'].width = 20
    help_sheet.column_dimensions['B'].width = 105
    from openpyxl.styles import Alignment
    for row in help_sheet:
        row[0].font = Font(bold=True, color='155E50')
        row[1].alignment = Alignment(wrap_text=True, vertical='top')
        help_sheet.row_dimensions[row[0].row].height = 32
    buffer = io.BytesIO()
    workbook.save(buffer)
    workbook.close()
    buffer.seek(0)
    return buffer


def display(value):
    if value is None:
        return ''
    if isinstance(value, bool):
        return 'TRUE' if value else 'FALSE'
    return str(value)


def is_date_column(name):
    text = str(name)
    normalized = re.sub(r'[^a-z0-9]+', '', text.casefold())
    return bool(re.search(r'\bdate\b', text, re.IGNORECASE) or 'tanggal' in normalized
                or normalized.startswith('tgl')
                or normalized.endswith(('dte', 'dt')))


def is_amount_column(name):
    normalized = re.sub(r'[^a-z0-9]+', '', str(name).casefold())
    aging_columns = {re.sub(r'[^a-z0-9]+', '', column.casefold()) for column in OPEN_ITEM_AGING_COLUMNS}
    return normalized in aging_columns or bool(re.search(r'\b(amount|amt|nominal|prognose)\b', str(name), re.IGNORECASE))


def parse_date(value):
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if not isinstance(value, str) or not value.strip():
        return None
    value = value.strip()
    try:
        return datetime.fromisoformat(value.replace('Z', '+00:00')).date()
    except ValueError:
        pass
    for date_format in ('%d/%m/%Y', '%d-%m-%Y', '%d.%m.%Y', '%Y/%m/%d', '%Y%m%d'):
        try:
            return datetime.strptime(value, date_format).date()
        except ValueError:
            continue
    return None


def parse_amount(value):
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, Decimal):
        amount = value
    elif isinstance(value, (int, float)):
        if isinstance(value, float) and not math.isfinite(value):
            return None
        amount = Decimal(str(value))
    elif isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        negative = text.startswith('(') and text.endswith(')')
        if negative:
            text = text[1:-1].strip()
        text = re.sub(r'^(?:rp\.?|[a-z]{3})\s*', '', text, flags=re.IGNORECASE)
        text = re.sub(r'\s*(?:rp\.?|[a-z]{3})$', '', text, flags=re.IGNORECASE)
        number = text.replace('\u00a0', '').replace(' ', '')
        if not re.fullmatch(r'[+-]?\d[\d.,]*', number):
            return None
        if ',' in number and '.' in number:
            if number.rfind(',') > number.rfind('.'):
                number = number.replace('.', '').replace(',', '.')
            else:
                number = number.replace(',', '')
        elif ',' in number:
            places = len(number.rsplit(',', 1)[-1])
            number = number.replace(',', '.') if places in (1, 2) else number.replace(',', '')
        elif '.' in number and len(number.rsplit('.', 1)[-1]) == 3:
            number = number.replace('.', '')
        try:
            amount = Decimal(number)
            if negative:
                amount = -abs(amount)
        except InvalidOperation:
            return None
    else:
        return None
    return amount if amount.is_finite() else None


def parse_ics_date(text):
    """Read numeric dates and older Register ICS dates with a written month."""
    parsed = parse_date(text)
    if parsed is not None:
        return parsed
    named = re.fullmatch(r'(?:[a-z]+,?\s+)?(\d{1,2})\s+([a-z]+)\.?\s+(\d{4})', text.casefold())
    if named:
        day, month_name, year = named.groups()
        month = MONTH_ALIASES.get(month_name)
        if month is not None:
            return parse_date(f'{year}-{month:02d}-{int(day):02d}')
    return None


def format_ics_due_date(value):
    text = display(value).strip()
    parsed = parse_ics_date(text)
    return parsed.strftime('%d/%m/%Y') if parsed else text or '?'


def format_ics_approval_date(value):
    text = display(value).strip()
    parsed = parse_ics_date(text)
    if parsed:
        text = f'{parsed.day} {MONTH_NAMES[parsed.month - 1]} {parsed.year}'
    return text or '__________________'


def is_rupiah_dash(text):
    return re.fullmatch(r'(?:rp\.?|idr)?\s*[-−–—]', text.strip(), re.IGNORECASE) is not None


def amount_words_id(value):
    """Return an Indonesian rupiah spelling for a numeric amount."""
    amount = parse_amount(value)
    if amount is None:
        text = display(value)
        return '-' if is_rupiah_dash(text) else text or 'Nol rupiah'

    words = ('nol', 'satu', 'dua', 'tiga', 'empat', 'lima', 'enam',
             'tujuh', 'delapan', 'sembilan', 'sepuluh', 'sebelas')

    def under_thousand(number):
        if number < 12:
            return words[number]
        if number < 20:
            return under_thousand(number - 10) + ' belas'
        if number < 100:
            tens, remainder = divmod(number, 10)
            return words[tens] + ' puluh' + ((' ' + under_thousand(remainder)) if remainder else '')
        hundreds, remainder = divmod(number, 100)
        lead = 'seratus' if hundreds == 1 else words[hundreds] + ' ratus'
        return lead + ((' ' + under_thousand(remainder)) if remainder else '')

    def integer_words(number):
        if number == 0:
            return 'nol'
        parts = []
        for scale, label in ((10**15, ' kuadriliun'), (10**12, ' triliun'), (10**9, ' miliar'),
                             (10**6, ' juta'), (10**3, ' ribu'), (1, '')):
            group, number = divmod(number, scale)
            if not group:
                continue
            if scale == 10**3 and group == 1:
                parts.append('seribu')
            else:
                parts.append(under_thousand(group) + label)
        return ' '.join(parts)

    negative = amount < 0
    amount = abs(amount).quantize(Decimal('0.01'))
    whole = int(amount)
    cents = int((amount - whole) * 100)
    result = integer_words(whole).title() + ' Rupiah'
    if cents:
        result += ' ' + integer_words(cents).title() + ' Sen'
    return ('Minus ' if negative else '') + result


def format_idr(value):
    amount = parse_amount(value)
    if amount is None:
        text = display(value)
        return '-' if is_rupiah_dash(text) else text or '?'
    amount = amount.quantize(Decimal('0.01'))
    sign = '-' if amount < 0 else ''
    whole, fraction = f'{abs(amount):.2f}'.split('.')
    grouped = f'{int(whole):,}'.replace(',', '.')
    return f'{sign}{grouped},{fraction}'


def format_ics_invoice_address(address, province):
    """Include province details once, even if Alamat 1 already contains them."""
    address = display(address).strip()
    province = display(province).strip()
    if not address:
        return province or '?'
    address_words = ' ' + ' '.join(re.findall(r'\w+', address.casefold())) + ' '
    province_words = ' '.join(re.findall(r'\w+', province.casefold()))
    if not province_words or f' {province_words} ' in address_words:
        return address

    province_with_postcode = re.fullmatch(r'(.+) ([0-9]{5})', province_words)
    if province_with_postcode:
        name, postcode = province_with_postcode.groups()
        if f' {name} ' in address_words:
            return address if re.search(r'\b[0-9]{5}\b', address_words) else f'{address} {postcode}'
    return f'{address}\n{province}'


def currency_for_amount(column, columns, values):
    name = re.sub(r'[^a-z0-9]+', '', str(column).casefold())
    aging_names = {re.sub(r'[^a-z0-9]+', '', item.casefold()) for item in OPEN_ITEM_AGING_COLUMNS}
    kind = ('local' if name in aging_names or 'local' in name or 'loc' in name
            else 'document' if 'document' in name or 'doc' in name else '')
    candidates = []
    for index, other in enumerate(columns):
        normalized = re.sub(r'[^a-z0-9]+', '', str(other).casefold())
        is_currency = 'currency' in normalized or normalized.endswith('curr') or normalized == 'curr'
        matches_kind = (kind == 'local' and ('local' in normalized or normalized.startswith('loc'))
                        or kind == 'document' and ('document' in normalized or normalized.startswith('doc')))
        if is_currency and (matches_kind or not kind):
            candidates.append(index)
    code = next((display(values[index]).strip().upper() for index in candidates
                 if index < len(values) and display(values[index]).strip()), '')
    if not code or code in ('IDR', 'RP', 'RUPIAH'):
        return 'Rp'
    return code if re.fullmatch(r'[A-Z]{3}', code) else 'Rp'


def formatted_amount(value, currency='Rp'):
    amount = parse_amount(value)
    if amount is None:
        return display(value)
    places = 0 if amount == amount.to_integral_value() else max(2, min(6, -amount.normalize().as_tuple().exponent))
    formatted = f'{abs(amount):,.{places}f}'.replace(',', '\0').replace('.', ',').replace('\0', '.')
    prefix = currency + ' ' if currency else ''
    return ('− ' if amount < 0 else '') + prefix + formatted


def data_cell_display(value, column, columns, values, show_currency=True):
    if is_date_column(column):
        parsed = parse_date(value)
        return f'{parsed.day:02d}-{MONTH_ABBR[parsed.month - 1]}-{parsed.year:04d}' if parsed else display(value)
    if is_amount_column(column):
        currency = '' if str(column).strip().casefold() == 'prognose' or not show_currency else currency_for_amount(column, columns, values)
        return formatted_amount(value, currency)
    return display(value)


def ics_register_cell_display(value, column, columns, values):
    if str(column).strip().casefold() in {'harga jual', 'ppn', 'pph', 'total'}:
        return '-' if is_rupiah_dash(display(value)) else formatted_amount(value, currency='')
    return data_cell_display(value, column, columns, values)


def excel_export_value(value, column, columns, row):
    if is_date_column(column):
        parsed = parse_date(value)
        if parsed:
            return datetime.combine(parsed, time.min), 'dd-mmm-yyyy'
    if is_amount_column(column):
        amount = parse_amount(value)
        if amount is not None:
            if str(column).strip().casefold() == 'prognose':
                return int(amount) if amount == amount.to_integral_value() else float(amount), '#,##0.##;[Red]-#,##0.##;0'
            currency = currency_for_amount(column, columns, row)
            number_format = f'"{currency}" #,##0.00;[Red]-"{currency}" #,##0.00;"{currency}" 0.00'
            return int(amount) if amount == amount.to_integral_value() else float(amount), number_format
    return value, None


def cell_value(value, number_format='', max_length=MAX_CELL_LENGTH):
    if value is None:
        return ''
    if isinstance(value, datetime):
        value = value.date().isoformat() if value.time() == time(0) else value.isoformat(sep=' ', timespec='seconds')
    elif isinstance(value, (date, time)):
        value = value.isoformat()
    elif isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError('Angka pada Excel harus bernilai hingga, bukan NaN/Infinity.')
        if value.is_integer():
            value = int(value)
    if isinstance(value, int) and not isinstance(value, bool) and re.fullmatch(r'0{2,}', number_format or ''):
        value = str(value).zfill(len(number_format))
    if not isinstance(value, (str, int, float, bool)):
        value = str(value)
    if isinstance(value, str) and (len(value) > max_length or re.search(r'[\x00-\x08\x0b\x0c\x0e-\x1f]', value)):
        limit_label = f'{max_length:,}'.replace(',', '.')
        raise ValueError(f'Isi sel maksimal {limit_label} karakter dan tidak boleh berisi karakter kontrol.')
    return value


def read_excel(payload, filename, allowed_formula_columns=(), *, max_cell_length=MAX_CELL_LENGTH,
               allow_duplicate_headers=False):
    """Read the first populated worksheet; validate all rows before any write."""
    if not payload or len(payload) > MAX_FILE_BYTES:
        raise ValueError('Pilih file Excel dengan ukuran maksimal 10 MB.')
    suffix = Path(filename).suffix.lower()
    workbook = None
    try:
        if suffix == '.xlsx':
            with ZipFile(io.BytesIO(payload)) as archive:
                entries = archive.infolist()
                if len(entries) > 2000 or sum(entry.file_size for entry in entries) > 50 * 1024 * 1024:
                    raise ValueError('Ukuran isi workbook terlalu besar. Pecah menjadi file lebih kecil.')
                if any(entry.file_size > 1024 * 1024 and entry.file_size > max(1, entry.compress_size) * 300 for entry in entries):
                    raise ValueError('Workbook terlalu terkompresi. Simpan ulang file Excel terlebih dahulu.')
            workbook = load_workbook(io.BytesIO(payload), read_only=True, data_only=False, keep_links=False)

            def sheets():
                for sheet in workbook.worksheets[:20]:
                    sheet.reset_dimensions()
                    def values(sheet=sheet):
                        for cells in sheet.iter_rows():
                            yield [FormulaCell(cell.value) if cell.data_type == 'f'
                                   else cell_value(cell.value, cell.number_format, max_cell_length) for cell in cells]
                    yield sheet.title, values()
        elif suffix == '.xls':
            workbook = open_workbook(file_contents=payload, on_demand=True, formatting_info=True, logfile=io.StringIO())

            def sheets():
                for index in range(min(workbook.nsheets, 20)):
                    sheet = workbook.sheet_by_index(index)
                    if sheet.ncols > MAX_COLUMNS:
                        raise ValueError('Excel maksimal 60 kolom.')
                    def values(sheet=sheet):
                        for row in range(min(sheet.nrows, MAX_IMPORT_ROWS * 2 + 501)):
                            result = []
                            for cell in sheet.row(row):
                                value = cell.value
                                if cell.ctype == XL_CELL_DATE:
                                    value = xldate_as_datetime(value, workbook.datemode)
                                elif cell.ctype == XL_CELL_BOOLEAN:
                                    value = bool(value)
                                elif cell.ctype == XL_CELL_ERROR:
                                    value = '#ERROR'
                                number_format = ''
                                if cell.ctype == XL_CELL_NUMBER:
                                    number_format = workbook.format_map[workbook.xf_list[cell.xf_index].format_key].format_str
                                result.append(cell_value(value, number_format, max_cell_length))
                            yield result
                    yield sheet.name, values()
        else:
            raise ValueError('Format yang didukung adalah .xlsx dan .xls.')
        for sheet_name, iterator in sheets():
            header = None
            for index, row in enumerate(iterator):
                if any(value != '' for value in row):
                    while row and row[-1] == '':
                        row.pop()
                    header = [display(value).strip() for value in row]
                    break
                if index >= 499:
                    break
            if header is None:
                continue
            if not 1 <= len(header) <= MAX_COLUMNS or any(not name or len(name) > 100 for name in header):
                raise ValueError('Baris header harus berisi 1–60 nama kolom, masing-masing 1–100 karakter.')
            if len({name.casefold() for name in header}) != len(header):
                if allow_duplicate_headers:
                    header = unique_duplicate_headers(header)
                else:
                    raise ValueError('Nama kolom pada header tidak boleh berulang.')
            rows = []
            for scanned, row in enumerate(iterator):
                if scanned >= MAX_IMPORT_ROWS * 2:
                    raise ValueError('Terlalu banyak baris kosong atau data. Pecah workbook menjadi file lebih kecil.')
                if any(value != '' for value in row[len(header):]):
                    raise ValueError('Ada data di luar kolom header. Lengkapi nama kolom terlebih dahulu.')
                row = (row[:len(header)] + [''] * len(header))[:len(header)]
                for column_index, value in enumerate(row):
                    if isinstance(value, FormulaCell):
                        if header[column_index].casefold() not in {name.casefold() for name in allowed_formula_columns}:
                            raise ValueError('File berisi rumus. Salin sebagai nilai (Paste Values) sebelum diunggah.')
                        row[column_index] = ''
                if not any(value != '' for value in row):
                    continue
                rows.append(row)
                if len(rows) > MAX_IMPORT_ROWS:
                    raise ValueError('Maksimal 10.000 baris per upload. Pecah file menjadi beberapa bagian.')
            if not rows:
                raise ValueError('Excel hanya berisi header; isi minimal satu baris data.')
            return header, rows, sheet_name
        raise ValueError('Tidak ditemukan sheet berisi data.')
    except ValueError:
        raise
    except Exception as error:
        raise ValueError('File Excel tidak dapat dibaca. Pastikan format benar, tidak rusak, dan tidak diproteksi sandi.') from error
    finally:
        if workbook is not None:
            if suffix == '.xlsx':
                workbook.close()
            else:
                workbook.release_resources()


class DatabaseItems:
    def __init__(self, app, get_db, datasets):
        self.get_db, self.datasets = get_db, datasets
        app.jinja_env.filters['cell_display'] = display
        app.jinja_env.filters['data_cell_display'] = data_cell_display
        app.jinja_env.filters['ics_register_cell_display'] = ics_register_cell_display
        app.jinja_env.filters['terbilang_id'] = amount_words_id
        app.jinja_env.filters['format_idr'] = format_idr
        app.jinja_env.filters['ics_invoice_address'] = format_ics_invoice_address
        app.jinja_env.filters['ics_due_date'] = format_ics_due_date
        app.jinja_env.filters['ics_approval_date'] = format_ics_approval_date
        for path, endpoint, view, methods in [
            ('/database/<dataset>/scan-pdf', 'data_bank_text_scan', self.scan_bank_text_pdf, ['POST']),
            ('/database/<dataset>/scan-pdf/progress/<scan_id>', 'data_bank_text_scan_progress', self.bank_text_scan_progress, ['GET']),
            ('/database/<dataset>/upload', 'data_upload', self.upload, ['POST']),
            ('/database/<dataset>/add', 'data_add', self.add, ['POST']),
            ('/database/<dataset>/<int:item_id>/edit', 'data_edit', self.edit, ['POST']),
            ('/database/<dataset>/<int:item_id>/delete', 'data_delete', self.delete, ['POST']),
            ('/database/<dataset>/download.xlsx', 'data_excel', self.excel, ['GET']),
            ('/database/action_prognose/<int:item_id>/evidence', 'action_prognose_evidence_upload', self.evidence_upload, ['POST']),
            ('/database/action_prognose/<int:item_id>/evidence/download', 'action_prognose_evidence_download', self.evidence_download, ['GET']),
            ('/database/<dataset>/print.pdf', 'data_pdf', self.pdf, ['GET']),
            ('/database/<dataset>/selection', 'data_selection', self.selection, ['GET']),
            ('/database/<dataset>/selection/export.xlsx', 'data_selection_excel', self.selection_excel, ['POST']),
            ('/database/<dataset>/selection/export.pdf', 'data_selection_pdf', self.selection_pdf, ['POST']),
            ('/database/<dataset>/selection/delete', 'data_selection_delete', self.selection_delete, ['POST']),
            ('/database/fbl5n_open_item/clearing-date/delete', 'data_clearing_date_delete', self.clearing_date_delete, ['POST']),
            ('/database/fbl5n_all_item/sap-date/delete', 'data_sap_date_delete', self.sap_date_delete, ['POST']),
        ]:
            app.add_url_rule(path, endpoint, view, methods=methods)

    def bank_text_scan_progress(self, dataset, scan_id):
        if dataset != 'salin_text_dokumen_bank' or len(scan_id) > 80:
            abort(404)
        with _BANK_SCAN_PROGRESS_LOCK:
            progress = _BANK_SCAN_PROGRESS.get(scan_id)
        if progress is None:
            progress = {'stage': 'waiting', 'percent': 1, 'message': 'Menyiapkan pemindaian PDF...',
                        'current': 0, 'total': 0}
        else:
            progress = {key: value for key, value in progress.items() if key != 'updated'}
        return jsonify(progress=progress)

    def scan_bank_text_pdf(self, dataset):
        """Extract bank text rows from digital or scanned PDFs and store them locally."""
        if dataset != 'salin_text_dokumen_bank':
            abort(404)
        scan_id = request.form.get('scan_id', '').strip()[:80]

        def fail_upload(message):
            update_bank_scan_progress(scan_id, 'error', 0, message)
            flash(message, 'error')
            return self.back(dataset)

        update_bank_scan_progress(scan_id, 'receiving', 22, 'Menerima file PDF...')
        self.schema(dataset)
        file = request.files.get('pdf_file')
        if not file or not file.filename:
            return fail_upload('Pilih file PDF terlebih dahulu.')
        content = file.stream.read(MAX_FILE_BYTES + 1)
        if len(content) > MAX_FILE_BYTES:
            return fail_upload('Ukuran PDF maksimal 10 MB.')
        if not content.startswith(b'%PDF-'):
            return fail_upload('File yang dipilih bukan PDF yang valid.')
        try:
            import numpy as np
            import pypdfium2 as pdfium
            from rapidocr import RapidOCR
            from pypdf import PdfReader

            reader = PdfReader(io.BytesIO(content), strict=False)
            if len(reader.pages) > MAX_BANK_SCAN_PAGES:
                raise ValueError(f'PDF maksimal {MAX_BANK_SCAN_PAGES} halaman.')
            page_count = len(reader.pages)
            update_bank_scan_progress(scan_id, 'reading', 25,
                                      f'Membaca teks PDF ({page_count} halaman)...', 0, page_count)
            text_lines = []
            for page_number, page in enumerate(reader.pages, 1):
                page_text = (page.extract_text() or '').strip()
                if page_text:
                    text_lines.extend(page_text.splitlines())
                update_bank_scan_progress(scan_id, 'reading',
                                          25 + int(15 * page_number / max(page_count, 1)),
                                          f'Membaca teks halaman {page_number} dari {page_count}...',
                                          page_number, page_count)
            rows = parse_bank_text_rows(text_lines)
            expected_codes = bank_text_field_codes(text_lines)
            update_bank_scan_progress(scan_id, 'matching', 42,
                                      'Mencocokkan kode, nama field, dan teks...', 0, page_count)
            if not rows or not text_lines or len(rows) < len(expected_codes):
                update_bank_scan_progress(scan_id, 'loading_ocr', 45,
                                          'Menyiapkan mesin pembaca halaman PDF...', 0, page_count)
                global _BANK_OCR_ENGINE
                with _BANK_OCR_LOCK:
                    if _BANK_OCR_ENGINE is None:
                        _BANK_OCR_ENGINE = RapidOCR()
                    engine = _BANK_OCR_ENGINE
                update_bank_scan_progress(scan_id, 'scanning', 50,
                                          f'Memindai {page_count} halaman PDF...', 0, page_count)
                ocr_lines = []
                with pdfium.PdfDocument(content) as rendered_pdf:
                    for page_number in range(page_count):
                        bitmap = rendered_pdf[page_number].render(scale=240 / 72)
                        image = np.asarray(bitmap.to_pil().convert('RGB'))
                        result = engine(image)
                        if result and result.boxes is not None:
                            words = sorted(zip(result.boxes, result.txts),
                                           key=lambda item: (float(item[0][:, 1].mean()),
                                                             float(item[0][:, 0].mean())))
                            page_lines = []
                            for box, text in words:
                                if not text or not text.strip():
                                    continue
                                y = float(box[:, 1].mean())
                                match = next((line for line in reversed(page_lines)
                                              if abs(line['y'] - y) <= 14), None)
                                if match is None:
                                    page_lines.append({'y': y, 'parts': [(float(box[:, 0].mean()), text.strip())]})
                                else:
                                    match['parts'].append((float(box[:, 0].mean()), text.strip()))
                            ocr_lines.extend(' '.join(text for _, text in sorted(line['parts']))
                                             for line in sorted(page_lines, key=lambda line: line['y']))
                        current_page = page_number + 1
                        update_bank_scan_progress(
                            scan_id, 'scanning', 50 + int(38 * current_page / max(page_count, 1)),
                            f'Memindai halaman {current_page} dari {page_count}...', current_page, page_count)
                ocr_rows = parse_bank_text_rows(ocr_lines)
                if len(ocr_rows) > len(rows):
                    rows = ocr_rows
            if not rows:
                return fail_upload('PDF terbaca, tetapi baris Kode/Name/Text tidak ditemukan. Pastikan kode field berada di awal baris, misalnya B5: atau 32A.')
            db = self.get_db()
            scan_date = date.today().isoformat()
            stored_rows = [[scan_date, *row] for row in rows]
            update_bank_scan_progress(scan_id, 'saving', 90, f'Menyimpan {len(rows)} field hasil pemindaian...',
                                      len(rows), len(rows))
            with db:
                db.execute('BEGIN IMMEDIATE')
                existing = {tuple(str(value or '').strip().casefold() for value in json.loads(row[0])[1:4])
                            for row in db.execute('SELECT values_json FROM data_items WHERE dataset=?', (dataset,))}
                new_rows = [row for row in stored_rows
                            if tuple(str(value or '').strip().casefold() for value in row[1:4]) not in existing]
                if new_rows:
                    db.executemany('INSERT INTO data_items(dataset,values_json) VALUES(?,?)',
                                   [(dataset, json.dumps(row, ensure_ascii=False)) for row in new_rows])
            duplicates = len(rows) - len(new_rows)
            message = f'{len(new_rows)} baris hasil pemindaian PDF berhasil ditambahkan.'
            if duplicates:
                message += f' {duplicates} baris duplikat dilewati.'
            update_bank_scan_progress(scan_id, 'complete', 100, message, len(rows), len(rows))
            flash(message, 'success')
        except ValueError as error:
            update_bank_scan_progress(scan_id, 'error', None, str(error))
            flash(str(error), 'error')
        except Exception as error:
            # Keep internal PDF/OCR details out of the page while giving actionable setup guidance.
            if error.__class__.__module__.startswith(('rapidocr', 'onnxruntime', 'pypdfium2')) or isinstance(error, ImportError):
                message = 'Mesin PDF/OCR belum siap. Jalankan instalasi dependensi aplikasi dari requirements.txt lalu coba lagi.'
            else:
                message = 'PDF tidak dapat dibaca. Pastikan file tidak rusak atau terkunci kata sandi.'
            update_bank_scan_progress(scan_id, 'error', None, message)
            flash(message, 'error')
        return self.back(dataset)

    def letter_number_sources(self):
        schema = self.get_db().execute(
            'SELECT columns_json FROM data_sets WHERE dataset=?', ('database_nomor_surat',)
        ).fetchone()
        if not schema:
            return []
        columns = json.loads(schema['columns_json'])
        sources = []
        seen_descriptions = set()
        for row in self.get_db().execute(
                'SELECT id,values_json FROM data_items WHERE dataset=? ORDER BY id DESC',
                ('database_nomor_surat',)):
            values = json.loads(row['values_json'])
            fields = {column: display(values[index]) for index, column in enumerate(columns)
                      if index < len(values)}
            description = fields.get('Description', '').strip()
            if not description or description.casefold() in seen_descriptions:
                continue
            seen_descriptions.add(description.casefold())
            sources.append({'id': row['id'], 'fields': fields})
        return sources

    def letter_number_options(self):
        sources = self.letter_number_sources()
        result = {}
        for code_column, name_column in (('Kode Unit', 'Work Unit'),
                                         ('Kode Class', 'Classification')):
            pairs = {}
            for source in sources:
                fields = source['fields']
                name = fields.get(name_column, '').strip()
                if not name:
                    continue
                code = fields.get(code_column, '').strip()
                pairs[(code, name)] = {'value': name,
                                       'label': f'{code} - {name}' if code else name}
            result[name_column] = sorted(pairs.values(), key=lambda option: option['label'].casefold())
        return result

    def ics_register_source_view(self, selected_id=None):
        schema = self.get_db().execute(
            'SELECT columns_json FROM data_sets WHERE dataset=?', ('ics_register',)
        ).fetchone()
        if not schema:
            return {'records': [], 'selected': None}
        columns = json.loads(schema[0])
        address_entries = []
        address_schema = self.get_db().execute(
            'SELECT columns_json FROM data_sets WHERE dataset=?', ('ics_alamat',)
        ).fetchone()
        if address_schema:
            address_columns = json.loads(address_schema[0])

            def address_column_index(name):
                return next((i for i, column in enumerate(address_columns)
                             if str(column).strip().casefold() == name.casefold()), None)

            tagihan_index = address_column_index('TAGIHAN')
            address_index = address_column_index('Alamat 1')
            province_index = address_column_index('PROVINSI')
            if tagihan_index is not None and address_index is not None:
                for address_row in self.get_db().execute(
                        'SELECT values_json FROM data_items WHERE dataset=? ORDER BY id DESC',
                        ('ics_alamat',)):
                    address_values = json.loads(address_row[0])
                    if max(tagihan_index, address_index) >= len(address_values):
                        continue
                    party = re.sub(r'[^a-z0-9]+', '',
                                   display(address_values[tagihan_index]).casefold())
                    if party.startswith('pt'):
                        party = party[2:]
                    if party:
                        address_entries.append({
                            'party': party,
                            'address': display(address_values[address_index]),
                            'province': display(address_values[province_index])
                            if province_index is not None and province_index < len(address_values) else '',
                        })
        records = []
        for row in self.get_db().execute(
                'SELECT id,values_json FROM data_items WHERE dataset=? ORDER BY id DESC LIMIT 1000',
                ('ics_register',)):
            values = json.loads(row[1])
            fields = {column: display(values[index]) for index, column in enumerate(columns)
                      if index < len(values)}
            party = re.sub(r'[^a-z0-9]+', '', fields.get('Tagihan', '').casefold())
            if party.startswith('pt'):
                party = party[2:]
            match = next((entry for entry in address_entries if entry['party'] == party), None)
            if match is None and party:
                candidates = [entry for entry in address_entries
                              if min(len(entry['party']), len(party)) >= 8
                              and (entry['party'].startswith(party) or party.startswith(entry['party']))]
                match = max(candidates, key=lambda entry: min(len(entry['party']), len(party)),
                            default=None)
            if match:
                fields['Alamat 1'] = match['address']
                fields['Provinsi'] = match['province']
            label = ' · '.join(value for value in (
                fields.get('No. NDO', ''), fields.get('Tagihan', ''), fields.get('Nama 1', '')) if value)
            records.append({'id': row[0], 'fields': fields, 'label': label or f'Baris {row[0]}'})
        raw_selected_ids = selected_id if isinstance(selected_id, (list, tuple, set)) else ([selected_id] if selected_id is not None else [])
        selected_ids = set()
        for value in raw_selected_ids:
            try:
                selected_ids.add(int(value))
            except (TypeError, ValueError):
                continue
        selected_records = [record for record in records if record['id'] in selected_ids][:3]
        if not selected_records and not selected_ids and records:
            selected_records = [records[0]]
        selected = selected_records[0] if selected_records else None
        return {'records': records, 'selected': selected, 'selected_records': selected_records}

    def next_letter_number(self, db, current_value, issue_date):
        parsed_issue_date = parse_date(issue_date)
        issue_year = parsed_issue_date.year if parsed_issue_date else None
        date_index = None
        try:
            date_index = self.schema('buat_nomor_surat')[0].index('Date')
        except ValueError:
            pass
        highest = 0
        for row in db.execute('SELECT values_json FROM data_items WHERE dataset=?',
                              ('buat_nomor_surat',)).fetchall():
            try:
                values = json.loads(row[0])
                if issue_year is not None and date_index is not None:
                    record_date = parse_date(values[date_index] if date_index < len(values) else '')
                    if not record_date or record_date.year != issue_year:
                        continue
                prefix = str(values[0] or '').split('/', 1)[0].strip()
                if prefix.isdigit():
                    highest = max(highest, int(prefix))
            except (IndexError, TypeError, ValueError):
                continue
        if highest >= 999999:
            raise ValueError('Nomor urut sudah mencapai 999999. Tidak dapat membuat nomor tujuh digit.')
        tail = str(current_value or '').split('/', 1)
        suffix = '/' + tail[1] if len(tail) == 2 and tail[1] else ''
        return f'{highest + 1:06d}{suffix}'

    def schema(self, dataset):
        if dataset not in self.datasets:
            abort(404)
        row = self.get_db().execute('SELECT * FROM data_sets WHERE dataset=?', (dataset,)).fetchone()
        return json.loads(row['columns_json']), row['revision']

    def search_all(self, search, limit=100, allowed_datasets=None):
        """Find matching rows across all Excel-style database pages."""
        search = search.strip()[:120]
        if not search:
            return {'rows': [], 'total': 0, 'truncated': False}
        escaped = search.replace('!', '!!').replace('%', '!%').replace('_', '!_')
        pattern = f'%{escaped}%'
        db = self.get_db()
        results, total = [], 0
        for dataset, title in self.datasets.items():
            if allowed_datasets is not None and dataset not in allowed_datasets:
                continue
            schema = db.execute('SELECT columns_json FROM data_sets WHERE dataset=?', (dataset,)).fetchone()
            if schema is None:
                continue
            columns = json.loads(schema['columns_json'])
            total += db.execute("SELECT COUNT(*) FROM data_items WHERE dataset=? AND values_json COLLATE NOCASE LIKE ? ESCAPE '!'",
                                (dataset, pattern)).fetchone()[0]
            remaining = limit - len(results)
            if remaining <= 0:
                continue
            rows = db.execute('''SELECT id,values_json FROM data_items
                WHERE dataset=? AND values_json COLLATE NOCASE LIKE ? ESCAPE '!'
                ORDER BY id DESC LIMIT ?''', (dataset, pattern, remaining)).fetchall()
            for row in rows:
                values = json.loads(row['values_json'])
                matched = [(column, display(values[index])) for index, column in enumerate(columns)
                           if index < len(values) and search.casefold() in display(values[index]).casefold()]
                results.append({'id': row['id'], 'dataset': dataset, 'title': title,
                                'matches': matched[:4]})
        return {'rows': results, 'total': total, 'truncated': total > len(results)}

    def item(self, dataset, item_id):
        row = self.get_db().execute('SELECT * FROM data_items WHERE id=? AND dataset=?', (item_id, dataset)).fetchone()
        if row is None:
            abort(404)
        return {'id': row['id'], 'values': json.loads(row['values_json']), 'version': row['version']}

    def filter_values(self, dataset, source=None):
        if source is None:
            source = request.form if request.method == 'POST' else request.args
        result = {}
        result.update(quality_filters(dataset, source))
        for name, _, _ in DATASET_FILTERS.get(dataset, ()):
            values = sorted(set(source.getlist(name)))
            if len(values) > MAX_IMPORT_ROWS or any(len(value) > MAX_CELL_LENGTH for value in values):
                abort(400)
            if values:
                result[name] = values
        if dataset == 'database_kpi_penerimaan':
            state = self.kpi_filter_state(source)
            if state['month']:
                result['kpi_month'] = [state['month']]
            if state['field']:
                result['kpi_filter_field'] = [state['field']]
            if state['values']:
                result['kpi_filter_values'] = state['values']
            if state['search']:
                result['kpi_filter_search'] = [state['search']]
        return result

    def kpi_filter_state(self, source=None):
        if source is None:
            source = request.form if request.method == 'POST' else request.args
        month = source.get('kpi_month', '').strip()
        if month and (not re.fullmatch(r'\d{4}-(0[1-9]|1[0-2])', month)):
            abort(400)
        field = source.get('kpi_filter_field', '').strip()
        valid_fields = {key for key, _, _ in KPI_PENERIMAAN_FILTER_FIELDS}
        if field and field not in valid_fields:
            abort(400)
        values = sorted(set(source.getlist('kpi_filter_values')))
        search = source.get('kpi_filter_search', '').strip()[:120]
        if len(values) > MAX_IMPORT_ROWS or any(len(value) > MAX_CELL_LENGTH for value in values):
            abort(400)
        if not field:
            values, search = [], ''
        return {'month': month, 'field': field, 'values': values, 'search': search}

    def kpi_filter_context(self, columns, state):
        date_index = filter_column(columns, ('Tanggal Penarikan SAP', 'Tanggal Penarikan',
                                              'Snapshot Date', 'Tanggal Snapshot'))
        field_options = []
        for key, label, aliases in KPI_PENERIMAAN_FILTER_FIELDS:
            index = filter_column(columns, aliases)
            if key == 'trigger':
                index = 0 if filter_column(columns, ('Invoice reference', 'Invoice Reference')) is not None and \
                    filter_column(columns, ('Document Date',)) is not None else None
            if index is not None:
                field_options.append({'value': key, 'label': label})
        field_indexes = {key: filter_column(columns, aliases)
                         for key, _, aliases in KPI_PENERIMAAN_FILTER_FIELDS}
        if 'trigger' in {option['value'] for option in field_options}:
            field_indexes['trigger'] = None
        available_field_keys = {option['value'] for option in field_options}
        default_field = 'name1' if 'name1' in available_field_keys else next(iter(available_field_keys), '')
        active_field = state['field'] or default_field

        month_values = set()
        value_labels = {}
        records = self.get_db().execute('SELECT values_json FROM data_items WHERE dataset=?',
                                        ('database_kpi_penerimaan',)).fetchall()
        selected_month = tuple(map(int, state['month'].split('-'))) if state['month'] else None
        for record in records:
            values = json.loads(record[0])
            parsed_date = parse_date(values[date_index]) if date_index is not None and date_index < len(values) else None
            month_key = (parsed_date.year, parsed_date.month) if parsed_date else None
            if month_key:
                month_values.add(month_key)
            if selected_month and month_key != selected_month:
                continue
            field = active_field
            if not field:
                continue
            if field == 'trigger':
                value = kpi_penerimaan_trigger(columns, values)
                label = value
            else:
                index = field_indexes.get(field)
                if index is None or index >= len(values):
                    continue
                value = display(values[index])
                label = data_cell_display(values[index], columns[index], columns, values)
            if value:
                value_labels.setdefault(value, label)
        month_options = [
            {'value': f'{year:04d}-{month:02d}',
             'label': f'{KPI_MONTH_LABELS[month - 1]} {year % 100:02d}'}
            for year, month in sorted(month_values)
        ]
        selected_values = set(state['values'])
        for value in selected_values:
            value_labels.setdefault(value, value + ' (tidak tersedia)')
        options = [{'value': value, 'label': label}
                   for value, label in sorted(value_labels.items(),
                                             key=lambda item: item[1].casefold())]
        return {'months': month_options, 'fields': field_options, 'values': options,
                'selected_month': state['month'], 'selected_field': active_field,
                'selected_values': selected_values, 'search': state['search']}

    def soldto_group_data(self):
        """Return Group options and their Customer codes from Data Soldto Customer."""
        db = self.get_db()
        schema = db.execute('SELECT columns_json FROM data_sets WHERE dataset=?', ('soldto_customer',)).fetchone()
        if schema is None:
            return set(), {}, False
        columns = json.loads(schema[0])
        customer_index = filter_column(columns, ('Customer', 'Customer/Soldto', 'Soldto', 'Sold To',
                                                  'Customer Number', 'Customer Code', 'Kode Pelanggan', 'KUNNR'))
        group_index = filter_column(columns, ('Group', 'Customer Group', 'Group Name', 'Customer Group Name'))
        if customer_index is None or group_index is None:
            return set(), {}, False

        def raw_text(values, index):
            value = values[index] if index < len(values) else None
            if value is True:
                return 'TRUE'
            if value is False:
                return 'FALSE'
            return '' if value is None else str(value)

        groups, customers_by_group = set(), {}
        for raw, in db.execute('SELECT values_json FROM data_items WHERE dataset=?', ('soldto_customer',)):
            values = json.loads(raw)
            customer = raw_text(values, customer_index)
            group = raw_text(values, group_index)
            groups.add(group)
            customers_by_group.setdefault(group, set()).add(customer)
        return groups, customers_by_group, True

    def soldto_customer_lookup(self):
        """Return Project, Name 2, and Group values keyed by Soldto customer code."""
        db = self.get_db()
        schema = db.execute('SELECT columns_json FROM data_sets WHERE dataset=?',
                            ('soldto_customer',)).fetchone()
        if schema is None:
            return {}
        columns = json.loads(schema[0])
        customer_index = filter_column(columns, ('Customer', 'Customer/Soldto', 'Soldto', 'Sold To',
                                                  'Customer Number', 'Customer Code', 'Kode Pelanggan', 'KUNNR'))
        project_index = filter_column(columns, ('Project', 'Project Name', 'Nama Project', 'Nama Proyek', 'Proyek'))
        name2_index = filter_column(columns, ('Name 2', 'Name2', 'Customer Name 2', 'Nama 2'))
        group_index = filter_column(columns, ('Group', 'Customer Group', 'Group Name', 'Customer Group Name'))
        if customer_index is None:
            return {}

        result = {}
        for record in db.execute('SELECT values_json FROM data_items WHERE dataset=? ORDER BY id',
                                 ('soldto_customer',)):
            values = json.loads(record[0])
            customer = values[customer_index] if customer_index < len(values) else ''
            key = customer_filter_key(display(customer))
            if key:
                result[key] = {
                    'project': display(values[project_index]) if project_index is not None and project_index < len(values) else '',
                    'name2': display(values[name2_index]) if name2_index is not None and name2_index < len(values) else '',
                    'group': display(values[group_index]) if group_index is not None and group_index < len(values) else '',
                }
        return result

    def filter_options(self, dataset, columns, selected):
        filters = []
        for name, label, aliases in DATASET_FILTERS.get(dataset, ()):
            if dataset in ('fbl5n_open_item', 'fbl5n_all_item') and name == 'group':
                values, _, available = self.soldto_group_data()
                index = 0 if available else None
            else:
                index = filter_column(columns, aliases)
                values = set()
            if index is not None and not (dataset in ('fbl5n_open_item', 'fbl5n_all_item') and name == 'group'):
                db = self.get_db()
                values = {row[0] for row in db.execute(
                    'SELECT DISTINCT ' + filter_expression(index, db) + ' FROM data_items WHERE dataset=?',
                    (dataset,))}
            chosen = selected.get(name, [])
            options = []
            for value in sorted(values | set(chosen), key=lambda value: (value != '', value.casefold())):
                shown = data_cell_display(value, columns[index], columns, []) if index is not None else value
                options.append({'value': value, 'label': shown if value != '' else '(Kosong)',
                                'missing': value not in values})
            filters.append({'name': name, 'label': label, 'selected': chosen,
                            'options': options, 'available': index is not None})
        return filters

    def query(self, dataset, search):
        conditions = ['dataset=?', 'instr(lower(values_json), lower(?)) > 0']
        params = [dataset, search]
        filters = self.filter_values(dataset)
        quality = quality_view(self.get_db(), dataset, filters)
        if quality is not None:
            conditions.append('id IN (SELECT CAST(value AS INTEGER) FROM json_each(?))')
            params.append(json.dumps(list(quality['rows'])))
        if filters:
            columns, _ = self.schema(dataset)
            for name, _, aliases in DATASET_FILTERS.get(dataset, ()):
                if name not in filters:
                    continue
                if dataset in ('fbl5n_open_item', 'fbl5n_all_item') and name == 'group':
                    customer_index = filter_column(columns, ('Customer', 'Customer/Soldto', 'Soldto', 'Sold To',
                                                               'Customer Number', 'Customer Code', 'Kode Pelanggan', 'KUNNR'))
                    _, customers_by_group, _ = self.soldto_group_data()
                    group_keys = {customer_filter_key(code) for group in filters[name]
                                  for code in customers_by_group.get(group, set())}
                    db = self.get_db()
                    source_codes = (row[0] for row in db.execute(
                        'SELECT DISTINCT ' + filter_expression(customer_index, db) +
                        ' FROM data_items WHERE dataset=?', (dataset,))) if customer_index is not None else ()
                    codes = sorted({code for code in source_codes if customer_filter_key(code) in group_keys})
                    if customer_index is None or not codes:
                        conditions.append('0')
                    else:
                        conditions.append(filter_expression(customer_index, self.get_db()) + ' IN (SELECT value FROM json_each(?))')
                        params.append(json.dumps(codes, ensure_ascii=False))
                    continue
                index = filter_column(columns, aliases)
                if index is None:
                    conditions.append('0')
                else:
                    conditions.append(filter_expression(index, self.get_db()) + ' IN (SELECT value FROM json_each(?))')
                    params.append(json.dumps(filters[name], ensure_ascii=False))
        if dataset == 'database_kpi_penerimaan':
            state = self.kpi_filter_state()
            columns, _ = self.schema(dataset)
            field_config = next((item for item in KPI_PENERIMAAN_FILTER_FIELDS
                                 if item[0] == state['field']), None)
            field_index = filter_column(columns, field_config[2]) if field_config else None
            date_index = filter_column(columns, ('Tanggal Penarikan SAP', 'Tanggal Penarikan',
                                                  'Snapshot Date', 'Tanggal Snapshot'))
            is_trigger = state['field'] == 'trigger'
            if state['month'] or is_trigger:
                selected_month = tuple(map(int, state['month'].split('-'))) if state['month'] else None
                records = self.get_db().execute('SELECT id,values_json FROM data_items WHERE dataset=?',
                                                (dataset,)).fetchall()
                matching_ids = []
                for record in records:
                    values = json.loads(record['values_json'])
                    if selected_month:
                        parsed_date = (parse_date(values[date_index])
                                       if date_index is not None and date_index < len(values) else None)
                        if not parsed_date or (parsed_date.year, parsed_date.month) != selected_month:
                            continue
                    if is_trigger:
                        trigger = kpi_penerimaan_trigger(columns, values)
                        if state['values'] and trigger not in state['values']:
                            continue
                        if state['search'] and state['search'].casefold() not in trigger.casefold():
                            continue
                    matching_ids.append(record['id'])
                if matching_ids:
                    conditions.append('id IN (SELECT CAST(value AS INTEGER) FROM json_each(?))')
                    params.append(json.dumps(matching_ids))
                else:
                    conditions.append('0')
            elif state['field'] and field_index is None:
                conditions.append('0')

            if state['field'] and not is_trigger:
                expression = filter_expression(field_index, self.get_db()) if field_index is not None else None
                if state['values']:
                    if expression:
                        conditions.append(expression + ' IN (SELECT value FROM json_each(?))')
                        params.append(json.dumps(state['values'], ensure_ascii=False))
                    else:
                        conditions.append('0')
                if state['search']:
                    if expression:
                        escaped = state['search'].replace('!', '!!').replace('%', '!%').replace('_', '!_')
                        conditions.append(expression + " COLLATE NOCASE LIKE ? ESCAPE '!'")
                        params.append(f'%{escaped}%')
                    else:
                        conditions.append('0')
        return ' AND '.join(conditions), tuple(params)

    def context(self, dataset, search):
        columns, revision = self.schema(dataset)
        db = self.get_db()
        filters = self.filter_values(dataset)
        quality = quality_view(db, dataset, filters)
        where, params = self.query(dataset, search)
        count = db.execute('SELECT COUNT(*) FROM data_items WHERE ' + where, params).fetchone()[0]
        total = db.execute('SELECT COUNT(*) FROM data_items WHERE dataset=?', (dataset,)).fetchone()[0]
        page_count = max(1, math.ceil(count / PAGE_SIZE))
        number = min(page_count, max(1, request.args.get('p', 1, type=int)))
        records = db.execute('SELECT * FROM data_items WHERE ' + where + ' ORDER BY id DESC LIMIT ? OFFSET ?',
                             (*params, PAGE_SIZE, (number - 1) * PAGE_SIZE)).fetchall()
        edit_id = request.args.get('edit', type=int)
        item = self.item(dataset, edit_id) if edit_id is not None else None
        delete_config = DATE_DELETE_FIELDS.get(dataset)
        delete_date = ''
        delete_count = None
        delete_dates = {}
        delete_index = filter_column(columns, (delete_config['label'],)) if delete_config else None
        if delete_config and delete_index is not None:
            for row in db.execute('SELECT values_json FROM data_items WHERE dataset=?', (dataset,)):
                values = json.loads(row['values_json'])
                parsed = parse_date(values[delete_index]) if delete_index < len(values) else None
                if parsed is not None:
                    key = parsed.isoformat()
                    delete_dates[key] = delete_dates.get(key, 0) + 1
            raw_date = request.args.get(delete_config['query'], '').strip()
            if re.fullmatch(r'\d{4}-\d{2}-\d{2}', raw_date):
                try:
                    selected_date = date.fromisoformat(raw_date)
                except ValueError:
                    selected_date = None
                if selected_date is not None:
                    delete_date = selected_date.isoformat()
                    delete_count = delete_dates.get(delete_date, 0)
        manual_customer_options = []
        manual_group_options = []
        if dataset == 'action_prognose':
            groups, customers_by_group, available = self.soldto_group_data()
            if available:
                manual_group_options = sorted(groups, key=str.casefold)
                manual_customer_options = [
                    {'value': customer, 'label': f'{customer} · {group}'}
                    for group in sorted(customers_by_group, key=str.casefold)
                    for customer in sorted(customers_by_group[group], key=str.casefold)
                ]
        material_description_index = (filter_column(columns, ('Material Description', 'Material desc.'))
                                       if dataset in ('fbl5n_open_item', 'fbl5n_all_item', 'database_kpi_penerimaan') else None)
        has_soldto_columns = material_description_index is not None and dataset in ('fbl5n_open_item', 'fbl5n_all_item')
        soldto_column_names = (OPEN_ITEM_SOLDTO_COLUMNS if dataset == 'fbl5n_open_item'
                               else OPEN_ITEM_SOLDTO_COLUMNS[1:])
        soldto_lookup = self.soldto_customer_lookup() if has_soldto_columns else {}
        table_columns = list(columns)
        if has_soldto_columns:
            table_columns[material_description_index + 1:material_description_index + 1] = soldto_column_names
        elif dataset == 'database_kpi_penerimaan':
            trigger_index = (material_description_index + 1 if material_description_index is not None
                             else len(table_columns))
            table_columns.insert(trigger_index, 'Trigger')
        if dataset == 'fbl5n_open_item':
            table_columns.extend(OPEN_ITEM_AGING_COLUMNS)
        display_rows = []
        for record in records:
            values = json.loads(record['values_json'])
            table_values = list(values)
            if has_soldto_columns:
                customer_index = filter_column(columns, ('Customer', 'Customer/Soldto', 'Soldto', 'Sold To',
                                                          'Customer Number', 'Customer Code', 'Kode Pelanggan', 'KUNNR'))
                customer = display(values[customer_index]) if customer_index is not None and customer_index < len(values) else ''
                mapped = soldto_lookup.get(customer_filter_key(customer), {})
                soldto_values = [mapped.get('project', ''), mapped.get('name2', ''), mapped.get('group', '')]
                if dataset == 'fbl5n_open_item':
                    baseline_index = filter_column(columns, ('Baseline Payment Dte', 'Baseline Payment Date',
                                                             'Baseline Date', 'Bline Date'))
                    due_index = filter_column(columns, ('Net Due Date', 'Net due date', 'Due Date'))
                    baseline = display(values[baseline_index]) if baseline_index is not None and baseline_index < len(values) else ''
                    due = display(values[due_index]) if due_index is not None and due_index < len(values) else ''
                    baseline_date, due_date = parse_date(baseline), parse_date(due)
                    trigger = (f'{baseline_date.isoformat() if baseline_date else baseline}'
                               f'{due_date.isoformat() if due_date else due}') if baseline and due else ''
                    soldto_values.insert(0, trigger)
                table_values[material_description_index + 1:material_description_index + 1] = soldto_values
            elif dataset == 'database_kpi_penerimaan':
                trigger_index = (material_description_index + 1 if material_description_index is not None
                                 else len(table_values))
                table_values.insert(trigger_index, kpi_penerimaan_trigger(columns, values))
            if dataset == 'fbl5n_open_item':
                table_values.extend(open_item_aging_values(columns, values))
            display_rows.append({'id': record['id'], 'values': values,
                                 'issue': quality['rows'].get(record['id']) if quality else None,
                                 'table_values': table_values, 'version': record['version']})
        kpi_filter = None
        filters_active = bool(filters)
        if dataset == 'database_kpi_penerimaan':
            kpi_filter_state = self.kpi_filter_state()
            kpi_filter = self.kpi_filter_context(columns, kpi_filter_state)
            filters_active = bool(
                kpi_filter_state['month'] or kpi_filter_state['values'] or kpi_filter_state['search'] or
                any(not name.startswith('kpi_') for name in filters)
            )
        return {'columns': columns, 'revision': revision, 'count': count, 'total': total,
                'quality': quality,
                'issue_form': quality['rows'].get(edit_id) if quality else None,
                'table_columns': table_columns,
                'filters': self.filter_options(dataset, columns, filters),
                'filter_values': filters, 'filter_query': urlencode(filters, doseq=True),
                'filters_active': filters_active,
                'kpi_filter': kpi_filter,
                'number': number, 'page_count': page_count,
                'rows': display_rows,
                'form': item or {'values': [''] * len(columns)},
                'show_form': item is not None or bool(request.args.get('add')), 'editing': item is not None,
                'date_delete_config': delete_config,
                'date_delete_available': delete_index is not None,
                'date_delete_date': delete_date,
                'date_delete_count': delete_count,
                'date_delete_dates': [
                    {'value': key, 'label': date.fromisoformat(key).strftime('%d-%b-%Y'), 'count': value}
                    for key, value in sorted(delete_dates.items(), reverse=True)],
                'manual_customer_options': manual_customer_options,
                'manual_group_options': manual_group_options}

    def back(self, dataset):
        source = request.form if request.method == 'POST' else request.args
        return redirect(url_for('index', page=dataset, q=source.get('q', '')[:120],
                                **self.filter_values(dataset, source)), code=303)

    def read_upload(self, dataset, file):
        headers, rows, sheet = read_excel(
            file.stream.read(MAX_FILE_BYTES + 1), file.filename,
            allowed_formula_columns=(OPEN_ITEM_AGING_COLUMNS if dataset == 'fbl5n_open_item'
                                     else ('Trigger',) if dataset == 'database_kpi_penerimaan' else ()),
            allow_duplicate_headers=dataset in ('ics_register', 'ics_alamat'),
        )
        if dataset == 'fbl5n_open_item':
            derived = {name.casefold() for name in OPEN_ITEM_AGING_COLUMNS}
            keep = [index for index, name in enumerate(headers) if name.casefold() not in derived]
            headers = [headers[index] for index in keep]
            rows = [[row[index] for index in keep] for row in rows]
            snapshot_index = filter_column(headers, SNAPSHOT_DATE_ALIASES)
            snapshot_text = request.form.get('snapshot_date', '').strip()
            snapshot_date = None
            if snapshot_text:
                try:
                    snapshot_date = date.fromisoformat(snapshot_text)
                except ValueError as error:
                    raise ValueError('Tanggal snapshot harus berupa tanggal yang valid.') from error
            if snapshot_index is None:
                if snapshot_date is None:
                    raise ValueError('Isi tanggal snapshot atau gunakan template dengan kolom Tanggal Penarikan SAP.')
                headers.insert(0, 'Tanggal Penarikan SAP')
                rows = [[snapshot_date.isoformat(), *row] for row in rows]
                snapshot_index = 0
            else:
                for row_number, values in enumerate(rows, 2):
                    while len(values) <= snapshot_index:
                        values.append('')
                    parsed_snapshot = parse_date(values[snapshot_index]) if values[snapshot_index] else snapshot_date
                    if parsed_snapshot is None:
                        raise ValueError(f'Baris {row_number}: tanggal snapshot tidak valid atau kosong.')
                    values[snapshot_index] = parsed_snapshot.isoformat()
        if dataset == 'database_kpi_penerimaan':
            trigger_indexes = [index for index, name in enumerate(headers)
                               if name.casefold() == 'trigger']
            if trigger_indexes:
                keep = [index for index in range(len(headers)) if index not in trigger_indexes]
                headers = [headers[index] for index in keep]
                rows = [[row[index] for index in keep] for row in rows]
        if dataset == 'fbl5n_all_item':
            headers, rows = normalize_all_item_upload(headers, rows)
            updated_headers, positions = sap_date_layout(headers)
            if updated_headers != headers:
                rows = [sap_date_values(row, positions) for row in rows]
                headers = updated_headers
        return headers, rows, sheet

    def upload(self, dataset):
        self.schema(dataset)
        files = request.files.getlist('excel_file')
        try:
            if not files or any(not file.filename for file in files):
                raise ValueError('Pilih file Excel terlebih dahulu.')
            if len(files) > MAX_UPLOAD_FILES:
                raise ValueError(f'Maksimal {MAX_UPLOAD_FILES} file Excel sekali upload.')
            prepared = []
            for file in files:
                try:
                    prepared.append(self.read_upload(dataset, file))
                except ValueError as error:
                    raise ValueError(f'{file.filename}: {error}') from error
            db = self.get_db()
            total_rows = 0
            with db:
                db.execute('BEGIN IMMEDIATE')
                for file, (headers, rows, sheet) in zip(files, prepared):
                    current, _ = self.schema(dataset)
                    populated = db.execute('SELECT 1 FROM data_items WHERE dataset=? LIMIT 1', (dataset,)).fetchone()
                    if populated:
                        incoming = {name.casefold(): index for index, name in enumerate(headers)}
                        if set(incoming) != {name.casefold() for name in current}:
                            raise ValueError(f'{file.filename}: Header berbeda dengan data tersimpan. Gunakan kolom yang sama seperti file Download Excel.')
                        rows = [[row[incoming[name.casefold()]] for name in current] for row in rows]
                    elif current != headers:
                        db.execute('UPDATE data_sets SET columns_json=?, revision=revision+1 WHERE dataset=?',
                                   (json.dumps(headers, ensure_ascii=False), dataset))
                    db.executemany('INSERT INTO data_items(dataset,values_json) VALUES(?,?)',
                                   [(dataset, json.dumps(row, ensure_ascii=False, allow_nan=False)) for row in rows])
                    total_rows += len(rows)
            if len(files) == 1:
                flash(f'{total_rows:,} baris berhasil ditambahkan dari sheet {prepared[0][2]}.', 'success')
            else:
                flash(f'{total_rows:,} baris berhasil ditambahkan dari {len(files)} file Excel.', 'success')
        except ValueError as error:
            flash(f'{error} Tidak ada data dari upload ini yang disimpan.', 'error')
        return self.back(dataset)

    def form_values(self, columns, original=None, field_prefix='field_', row_index=None,
                    allow_empty=False):
        values = []
        for index, column in enumerate(columns):
            field_name = f'{field_prefix}{index}' if row_index is None else f'{field_prefix}{row_index}_{index}'
            value = request.form.get(field_name, '').strip()
            value = cell_value(value)
            previous = original[index] if original and index < len(original) else ''
            if value and is_amount_column(column):
                amount = parse_amount(value)
                if amount is None:
                    raise ValueError(f'{column} harus berupa angka. Contoh: 1000000000.')
                value = cell_value(int(amount) if amount == amount.to_integral_value() else float(amount))
            elif value and isinstance(previous, bool):
                if value.upper() not in ('TRUE', 'FALSE'):
                    raise ValueError(f'{column} harus TRUE atau FALSE.')
                value = value.upper() == 'TRUE'
            elif value and isinstance(previous, (int, float)) and not isinstance(previous, bool):
                try:
                    decimal = Decimal(value)
                    if not decimal.is_finite():
                        raise ValueError()
                    value = cell_value(int(decimal) if decimal == decimal.to_integral_value() else float(decimal))
                except (ValueError, InvalidOperation, OverflowError) as error:
                    raise ValueError(f'{column} harus berupa angka dengan tanda desimal titik.') from error
            values.append(value)
        if not any(value != '' for value in values):
            if allow_empty:
                return None
            raise ValueError('Isi minimal satu kolom data.')
        return values

    def check_revision(self, revision):
        if request.form.get('schema_revision', type=int) != revision:
            abort(409)

    def add(self, dataset):
        self.schema(dataset)
        db = self.get_db()
        try:
            with db:
                db.execute('BEGIN IMMEDIATE')
                columns, revision = self.schema(dataset)
                self.check_revision(revision)
                manual_count = request.form.get('manual_row_count', type=int) if dataset == 'action_prognose' else None
                if manual_count is not None:
                    if not 1 <= manual_count <= 100:
                        raise ValueError('Jumlah baris manual harus antara 1 dan 100.')
                    values_list = [self.form_values(columns, field_prefix='manual_field_',
                                                    row_index=row_index, allow_empty=True)
                                   for row_index in range(manual_count)]
                    values_list = [values for values in values_list if values is not None]
                    if not values_list:
                        raise ValueError('Isi minimal satu baris Action & Prognose.')
                    db.executemany('INSERT INTO data_items(dataset,values_json) VALUES(?,?)',
                                   [(dataset, json.dumps(values, ensure_ascii=False))
                                    for values in values_list])
                    added_count = len(values_list)
                else:
                    values = self.form_values(columns)
                    if dataset == 'buat_nomor_surat':
                        number_index = columns.index('No.') if 'No.' in columns else None
                        if number_index is not None:
                            date_value = values[columns.index('Date')] if 'Date' in columns else ''
                            values[number_index] = self.next_letter_number(db, values[number_index], date_value)
                        required = ('Description', 'Type', 'Work Unit', 'Classification', 'Title', 'Date', 'To')
                        missing = [name for name in required
                                   if name in columns and not str(values[columns.index(name)] or '').strip()]
                        if missing:
                            raise ValueError('Lengkapi kolom wajib: ' + ', '.join(missing) + '.')
                        if 'Date' in columns and not parse_date(values[columns.index('Date')]):
                            raise ValueError('Tanggal surat harus diisi dengan tanggal yang valid.')
                    db.execute('INSERT INTO data_items(dataset,values_json) VALUES(?,?)',
                               (dataset, json.dumps(values, ensure_ascii=False)))
                    added_count = 1
            flash(f'{added_count} data berhasil ditambahkan.', 'success')
        except ValueError as error:
            flash(str(error), 'error')
        return self.back(dataset)

    def edit(self, dataset, item_id):
        self.schema(dataset)
        db = self.get_db()
        try:
            with db:
                db.execute('BEGIN IMMEDIATE')
                columns, revision = self.schema(dataset)
                item = self.item(dataset, item_id)
                self.check_revision(revision)
                values = self.form_values(columns, item['values'])
                if dataset == 'buat_nomor_surat':
                    required = ('Description', 'Type', 'Work Unit', 'Classification', 'Title', 'Date', 'To')
                    missing = [name for name in required
                               if name in columns and not str(values[columns.index(name)] or '').strip()]
                    if missing:
                        raise ValueError('Lengkapi kolom wajib: ' + ', '.join(missing) + '.')
                    if 'Date' in columns and not parse_date(values[columns.index('Date')]):
                        raise ValueError('Tanggal surat harus diisi dengan tanggal yang valid.')
                result = db.execute('UPDATE data_items SET values_json=?,version=version+1,updated_at=CURRENT_TIMESTAMP '
                                    'WHERE id=? AND dataset=? AND version=?',
                                    (json.dumps(values, ensure_ascii=False), item_id, dataset, request.form.get('version', type=int)))
                if not result.rowcount:
                    abort(409)
            flash('Perubahan data berhasil disimpan.', 'success')
        except ValueError as error:
            flash(str(error), 'error')
        return self.back(dataset)

    def delete(self, dataset, item_id):
        self.schema(dataset)
        db = self.get_db()
        with db:
            self.item(dataset, item_id)
            result = db.execute('DELETE FROM data_items WHERE id=? AND dataset=? AND version=?',
                                (item_id, dataset, request.form.get('version', type=int)))
            if not result.rowcount:
                abort(409)
            if dataset == 'action_prognose':
                db.execute('DELETE FROM action_prognose_evidence WHERE item_id=?', (item_id,))
        flash('Data berhasil dihapus.', 'success')
        return self.back(dataset)

    def evidence_upload(self, item_id):
        dataset = 'action_prognose'
        columns, _ = self.schema(dataset)
        file = request.files.get('evidence_file')
        filename = secure_filename(file.filename or '') if file else ''
        content = file.stream.read(MAX_FILE_BYTES + 1) if file and filename else b''
        if not filename:
            flash('Pilih file evidence terlebih dahulu.', 'error')
            return redirect(url_for('index', page=dataset), code=303)
        if len(content) > MAX_FILE_BYTES:
            flash('Ukuran file evidence maksimal 10 MB.', 'error')
            return redirect(url_for('index', page=dataset), code=303)
        if not content:
            flash('File evidence kosong atau tidak dapat dibaca.', 'error')
            return redirect(url_for('index', page=dataset), code=303)
        db = self.get_db()
        with db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute('SELECT values_json FROM data_items WHERE id=? AND dataset=?',
                             (item_id, dataset)).fetchone()
            if row is None:
                abort(404)
            values = json.loads(row['values_json'])
            evidence_index = next((index for index, name in enumerate(columns)
                                   if name.casefold() == 'eviden'), None)
            if evidence_index is None:
                abort(409)
            while len(values) < len(columns):
                values.append('')
            values[evidence_index] = filename
            db.execute('''INSERT INTO action_prognose_evidence(item_id,filename,content) VALUES(?,?,?)
                ON CONFLICT(item_id) DO UPDATE SET filename=excluded.filename,content=excluded.content''',
                (item_id, filename[:255], content))
            db.execute('''UPDATE data_items SET values_json=?,version=version+1,updated_at=CURRENT_TIMESTAMP
                WHERE id=? AND dataset=?''', (json.dumps(values, ensure_ascii=False), item_id, dataset))
        flash('File evidence berhasil diunggah.', 'success')
        return redirect(url_for('index', page=dataset), code=303)

    def evidence_download(self, item_id):
        record = self.get_db().execute('''SELECT evidence.filename,evidence.content
            FROM action_prognose_evidence AS evidence
            JOIN data_items AS item ON item.id=evidence.item_id
            WHERE item.id=? AND item.dataset='action_prognose' ''', (item_id,)).fetchone()
        if record is None:
            abort(404)
        return send_file(io.BytesIO(record['content']), mimetype='application/octet-stream',
                         as_attachment=True, download_name=record['filename'])

    def export_rows(self, dataset):
        self.schema(dataset)
        search = request.args.get('q', '').strip()[:120]
        where, params = self.query(dataset, search)
        rows = self.get_db().execute('SELECT values_json FROM data_items WHERE ' + where + ' ORDER BY id DESC', params)
        return search, (json.loads(row['values_json']) for row in rows)

    def selection(self, dataset):
        self.schema(dataset)
        db = self.get_db()
        owns_transaction = not db.in_transaction
        try:
            if owns_transaction:
                db.execute('BEGIN')
            _, revision = self.schema(dataset)
            where, params = self.query(dataset, request.args.get('q', '').strip()[:120])
            records = db.execute('SELECT id,version FROM data_items WHERE ' + where + ' ORDER BY id DESC LIMIT ?',
                                 (*params, MAX_SELECTION_ROWS + 1)).fetchall()
            if len(records) > MAX_SELECTION_ROWS:
                return jsonify(error='Pilihan maksimal 10.000 baris. Gunakan pencarian untuk membatasi hasil.'), 400
            selection = [{'id': record['id'], 'version': record['version']} for record in records]
            return jsonify(schema_revision=revision, selection=selection, count=len(selection))
        finally:
            if owns_transaction:
                db.rollback()

    def parse_selection(self):
        raw = request.form.get('selection', '')
        if len(raw) > 1024 * 1024:
            raise SelectionError('Pilihan maksimal 10.000 baris.')
        try:
            selection = json.loads(raw)
        except (ValueError, TypeError) as error:
            raise SelectionError('Daftar pilihan tidak valid. Pilih kembali baris data.') from error
        if not isinstance(selection, list) or not 1 <= len(selection) <= MAX_SELECTION_ROWS:
            raise SelectionError('Pilih 1 sampai 10.000 baris data terlebih dahulu.')
        versions = {}
        for item in selection:
            if (not isinstance(item, dict) or set(item) != {'id', 'version'}
                    or any(type(item[key]) is not int or not 1 <= item[key] <= 9223372036854775807
                           for key in ('id', 'version')) or item['id'] in versions):
                raise SelectionError('Daftar pilihan tidak valid atau berisi baris berulang.')
            versions[item['id']] = item['version']
        return versions

    def selected_rows(self, dataset, versions):
        """Call within a read snapshot or write lock; validate every row before use."""
        columns, revision = self.schema(dataset)
        raw_revision = request.form.get('schema_revision', '')
        if not re.fullmatch(r'[0-9]{1,19}', raw_revision) or int(raw_revision) != revision:
            raise SelectionError('Kolom data telah berubah. Muat ulang halaman dan pilih kembali baris.', 409)
        search = request.form.get('q', '').strip()[:120]
        where, params = self.query(dataset, search)
        db, rows = self.get_db(), []
        identifiers = list(versions)
        # Keep SQL variable counts compatible with SQLite installations capped at 999.
        for offset in range(0, len(identifiers), 500):
            chunk = identifiers[offset:offset + 500]
            placeholders = ','.join('?' for _ in chunk)
            records = db.execute('SELECT id,version,values_json FROM data_items WHERE ' + where +
                                 f' AND id IN ({placeholders})', (*params, *chunk)).fetchall()
            if len(records) != len(chunk) or any(record['version'] != versions[record['id']] for record in records):
                raise SelectionError('Data pilihan telah berubah atau dihapus. Muat ulang halaman dan pilih kembali baris.', 409)
            rows.extend(records)
        rows.sort(key=lambda record: record['id'], reverse=True)
        return columns, [json.loads(record['values_json']) for record in rows], search

    def selection_export(self, dataset, pdf=False):
        self.schema(dataset)
        db = self.get_db()
        owns_transaction = not db.in_transaction
        try:
            versions = self.parse_selection()
            if pdf and len(versions) > MAX_PDF_ROWS:
                raise SelectionError('PDF maksimal 2.000 baris. Kurangi pilihan atau gunakan Download Excel pilihan.')
            if owns_transaction:
                db.execute('BEGIN')
            columns, rows, search = self.selected_rows(dataset, versions)
        except SelectionError as error:
            return jsonify(error=str(error)), error.status
        finally:
            if owns_transaction:
                db.rollback()
        if dataset == 'database_kpi_penerimaan':
            columns, rows = with_kpi_penerimaan_trigger(columns, rows)
        if pdf:
            return send_file(create_pdf(self.datasets[dataset] + ' — Pilihan', columns, rows, search),
                             as_attachment=True, download_name=dataset + '_pilihan.pdf', mimetype='application/pdf')
        return send_file(create_excel(columns, rows), as_attachment=True, download_name=dataset + '_pilihan.xlsx',
                         mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')

    def selection_excel(self, dataset):
        return self.selection_export(dataset)

    def selection_pdf(self, dataset):
        return self.selection_export(dataset, pdf=True)

    def selection_delete(self, dataset):
        self.schema(dataset)
        try:
            versions = self.parse_selection()
            db = self.get_db()
            with db:
                db.execute('BEGIN IMMEDIATE')
                self.selected_rows(dataset, versions)
                if dataset == 'action_prognose':
                    identifiers = list(versions)
                    for offset in range(0, len(identifiers), 500):
                        chunk = identifiers[offset:offset + 500]
                        placeholders = ','.join('?' for _ in chunk)
                        db.execute(f'DELETE FROM action_prognose_evidence WHERE item_id IN ({placeholders})', chunk)
                db.executemany('DELETE FROM data_items WHERE dataset=? AND id=? AND version=?',
                               [(dataset, identifier, version) for identifier, version in versions.items()])
            return jsonify(deleted=len(versions))
        except SelectionError as error:
            return jsonify(error=str(error)), error.status

    def clearing_date_delete(self):
        return self.delete_by_date('fbl5n_open_item')

    def sap_date_delete(self):
        return self.delete_by_date('fbl5n_all_item')

    def delete_by_date(self, dataset):
        config = DATE_DELETE_FIELDS[dataset]
        label = config['label']
        columns, _ = self.schema(dataset)
        if filter_column(columns, (label,)) is None:
            flash(f'Kolom {label} tidak ditemukan. Data tidak dihapus.', 'error')
            return redirect(url_for('index', page=dataset), code=303)

        raw_date = request.form.get(config['field'], '').strip()
        if not re.fullmatch(r'\d{4}-\d{2}-\d{2}', raw_date):
            flash(f'Pilih tanggal yang valid pada kolom {label}. Data tidak dihapus.', 'error')
            return redirect(url_for('index', page=dataset), code=303)
        try:
            selected_date = date.fromisoformat(raw_date)
        except ValueError:
            flash(f'Pilih tanggal yang valid pada kolom {label}. Data tidak dihapus.', 'error')
            return redirect(url_for('index', page=dataset), code=303)

        raw_expected = request.form.get('expected_count', '')
        if not re.fullmatch(r'[1-9][0-9]{0,8}', raw_expected):
            flash('Pratinjau jumlah baris terlebih dahulu sebelum menghapus.', 'error')
            return redirect(url_for('index', page=dataset, **{config['query']: selected_date.isoformat()}), code=303)
        expected_count = int(raw_expected)
        db = self.get_db()
        with db:
            db.execute('BEGIN IMMEDIATE')
            current_columns, _ = self.schema(dataset)
            current_index = filter_column(current_columns, (label,))
            if current_index is None:
                flash(f'Kolom {label} berubah. Data tidak dihapus.', 'error')
                return redirect(url_for('index', page=dataset), code=303)
            rows = db.execute('SELECT id,values_json FROM data_items WHERE dataset=?', (dataset,))
            matching_ids = []
            for row in rows:
                values = json.loads(row['values_json'])
                if current_index < len(values) and parse_date(values[current_index]) == selected_date:
                    matching_ids.append(row['id'])
            if len(matching_ids) != expected_count:
                flash(f'Jumlah data tanggal {selected_date.isoformat()} berubah dari {expected_count:,} menjadi {len(matching_ids):,}. Periksa pratinjau sebelum menghapus.', 'error')
                return redirect(url_for('index', page=dataset, **{config['query']: selected_date.isoformat()}), code=303)
            for offset in range(0, len(matching_ids), 500):
                chunk = matching_ids[offset:offset + 500]
                placeholders = ','.join('?' for _ in chunk)
                db.execute(f'DELETE FROM data_items WHERE dataset=? AND id IN ({placeholders})', (dataset, *chunk))
        flash(f'{len(matching_ids):,} baris dengan {label} {selected_date.isoformat()} berhasil dihapus.', 'success')
        return redirect(url_for('index', page=dataset, **{config['query']: selected_date.isoformat()}), code=303)

    def excel(self, dataset):
        columns, _ = self.schema(dataset)
        if request.args.get('template') == '1':
            # KPI templates always use the canonical SAP column order so the
            # Trigger formula points to Invoice reference and Document Date,
            # even when an older/custom schema is saved in the database.
            if dataset == 'database_kpi_penerimaan':
                columns = KPI_PENERIMAAN_COLUMNS
            # Templates are small, generated workbooks. Send their bytes directly:
            # some hosting file wrappers require fileno(), which BytesIO lacks.
            with create_excel_template(dataset, columns) as workbook:
                response = Response(workbook.getvalue(),
                                    mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
            response.headers.set('Content-Disposition', 'attachment',
                                 filename='Template_' + dataset.upper() + '.xlsx')
            return response
        if dataset == 'database_kpi_penerimaan_bulanan':
            from kpi_monthly import worksheet_export_rows
            return send_file(create_excel(columns, worksheet_export_rows(self.get_db())), as_attachment=True,
                             download_name=dataset + '.xlsx',
                             mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
        _, rows = self.export_rows(dataset)
        if dataset == 'fbl5n_open_item':
            base_columns = columns
            columns = [*base_columns, *OPEN_ITEM_AGING_COLUMNS]
            rows = ([*row, *open_item_aging_values(base_columns, row)] for row in rows)
        elif dataset == 'database_kpi_penerimaan':
            columns, rows = with_kpi_penerimaan_trigger(columns, rows)
        return send_file(create_excel(columns, rows), as_attachment=True, download_name=dataset + '.xlsx',
                         mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')

    def pdf(self, dataset):
        columns, _ = self.schema(dataset)
        search, iterator = self.export_rows(dataset)
        rows = []
        for row in iterator:
            rows.append(row)
            if len(rows) > MAX_PDF_ROWS:
                flash('PDF maksimal 2.000 baris. Gunakan pencarian untuk membatasi hasil; Excel tetap memuat seluruh hasil.', 'error')
                return redirect(url_for('index', page=dataset, q=search), code=303)
        if dataset == 'database_kpi_penerimaan':
            columns, rows = with_kpi_penerimaan_trigger(columns, rows)
        buffer = create_pdf(self.datasets[dataset], columns, rows, search)
        return send_file(buffer, mimetype='application/pdf', as_attachment=False, download_name=dataset + '.pdf')


def create_excel(columns, rows):
        workbook = Workbook(write_only=True)
        sheet = workbook.create_sheet('Data')
        from openpyxl.cell import WriteOnlyCell
        def cells(values, header=False):
            result = []
            for index, value in enumerate(values):
                number_format = None
                if not header and index < len(columns):
                    value, number_format = excel_export_value(value, columns[index], columns, values)
                    if (columns == KPI_PENERIMAAN_BULANAN_COLUMNS and
                            isinstance(value, (int, float)) and not isinstance(value, bool) and
                            (columns[index] in ('Arrears after net due date', 'Amount in doc. curr.',
                                                'Amount in local currency') or
                             columns[index] in KPI_PENERIMAAN_BULANAN_MONTH_COLUMNS or
                             columns[index] in KPI_PENERIMAAN_BULANAN_COMPARISON_COLUMNS)):
                        number_format = '#,##0.##;[Red]-#,##0.##;0'
                cell = WriteOnlyCell(sheet, value=value)
                if isinstance(value, str):
                    cell.data_type = 's'  # Treat formula-like text as literal data.
                if number_format:
                    cell.number_format = number_format
                if header:
                    cell.font = Font(bold=True, color='FFFFFF')
                    cell.fill = PatternFill('solid', fgColor='155E50')
                result.append(cell)
            return result
        sheet.freeze_panes = 'A2'
        from openpyxl.utils import get_column_letter
        for index, name in enumerate(columns, 1):
            sheet.column_dimensions[get_column_letter(index)].width = min(40, max(18, len(name) + 4))
        sheet.append(cells(columns, header=True))
        for row in rows:
            sheet.append(cells(row))
        buffer = io.BytesIO()
        workbook.save(buffer)
        buffer.seek(0)
        workbook.close()
        return buffer


def create_pdf(title, columns, rows, search='', show_currency=True):
    """Paginate vertically and split wide tables into readable column groups."""
    import reportlab
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.pdfgen.canvas import Canvas
    with _FONT_LOCK:
        if 'BukuVera' not in pdfmetrics.getRegisteredFontNames():
            pdfmetrics.registerFont(TTFont('BukuVera', str(Path(reportlab.__file__).parent / 'fonts' / 'Vera.ttf')))
    font, font_size, leading, padding = 'BukuVera', 7, 10, 5
    width, height = landscape(A4)
    left, right, bottom = 32, width - 32, 40
    buffer = io.BytesIO()
    canvas = Canvas(buffer, pagesize=(width, height), pageCompression=1)
    canvas.setTitle(title)
    canvas.setAuthor('SIG — Department Of Treasury')
    def wrap(value, usable_width):
        lines = []
        for text in display(value).splitlines() or ['']:
            if not text:
                lines.append('')
            while text:
                cut = min(len(text), max(1, int(usable_width / (font_size * .55))))
                while cut > 1 and pdfmetrics.stringWidth(text[:cut], font, font_size) > usable_width:
                    cut -= 1
                space = text.rfind(' ', 0, cut + 1) if cut < len(text) else -1
                if space > cut // 2:
                    cut = space
                lines.append(text[:cut])
                text = text[cut:].lstrip()
        return lines or ['']
    groups = [list(range(min(8, len(columns))))]
    for start in range(8, len(columns), 7):
        groups.append([0] + list(range(start, min(start + 7, len(columns)))))
    page_number = 0
    for group_number, indexes in enumerate(groups, 1):
        column_width = (right - left) / len(indexes)
        headers = [wrap(columns[index], column_width - padding * 2) for index in indexes]
        header_height = max(map(len, headers)) * leading + padding * 2
        def new_page():
            nonlocal page_number
            if page_number:
                canvas.showPage()
            page_number += 1
            canvas.setFillColor(colors.HexColor('#155e50'))
            canvas.setFont(font, 15)
            canvas.drawString(left, height - 38, title)
            canvas.setFont(font, 8)
            canvas.setFillColor(colors.HexColor('#61756b'))
            info = f'{len(rows)} baris | Bagian kolom {group_number}/{len(groups)}'
            canvas.drawString(left, height - 55, info)
            if search:
                canvas.drawString(left, height - 68, 'Pencarian: ' + search)
            y = height - (82 if search else 72)
            canvas.setFillColor(colors.HexColor('#155e50'))
            canvas.rect(left, y - header_height, right - left, header_height, fill=1, stroke=0)
            canvas.setFont(font, font_size)
            canvas.setFillColor(colors.white)
            for col, lines in enumerate(headers):
                for line, text in enumerate(lines):
                    canvas.drawString(left + col * column_width + padding, y - padding - font_size - line * leading, text)
            canvas.setFillColor(colors.HexColor('#839389'))
            canvas.setFont(font, 8)
            canvas.drawRightString(right, 22, f'Halaman {page_number}')
            return y - header_height
        y = new_page()
        if not rows:
            canvas.setFillColor(colors.HexColor('#61756b'))
            canvas.drawString(left, y - 22, 'Belum ada data.')
        for row_index, row in enumerate(rows):
            cells = [wrap(data_cell_display(row[index], columns[index], columns, row,
                                            show_currency=show_currency), column_width - padding * 2)
                     for index in indexes]
            offset, count = 0, max(map(len, cells))
            while offset < count:
                available = int((y - bottom - padding * 2) / leading)
                if available < 1:
                    y = new_page()
                    continue
                take = min(count - offset, available)
                row_height = take * leading + padding * 2
                canvas.setFillColor(colors.HexColor('#f3f7f4' if row_index % 2 == 0 else '#ffffff'))
                canvas.rect(left, y - row_height, right - left, row_height, fill=1, stroke=0)
                canvas.setStrokeColor(colors.HexColor('#dce6df'))
                canvas.setLineWidth(.3)
                canvas.line(left, y - row_height, right, y - row_height)
                canvas.setFillColor(colors.HexColor('#243b35'))
                canvas.setFont(font, font_size)
                for col, lines in enumerate(cells):
                    for line, text in enumerate(lines[offset:offset + take]):
                        canvas.drawString(left + col * column_width + padding, y - padding - font_size - line * leading, text)
                y -= row_height
                offset += take
    canvas.save()
    buffer.seek(0)
    return buffer
