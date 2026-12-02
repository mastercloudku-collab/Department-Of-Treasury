"""Editable PO Direct Selling worksheet with exact calculations and storage."""
import io
import json
import math
import re
from datetime import date, datetime
from decimal import Decimal, localcontext
from fractions import Fraction

from flask import abort, g, render_template, request, send_file, url_for
from openpyxl import Workbook
from openpyxl.comments import Comment
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation
from pypdf import PdfReader

from database_items import read_excel
from invoice_items import (MAX_AMOUNT, canonical, excel_number, header_key,
                           money, normalize_wapu_status, parse_number, parse_revision,
                           soldto_customer_options, wapu_status_label)
from po_balances import (balance_state, normalize_po, read_snapshot,
                         sheet_values, tolerance_quantity, validate_po_capacity, validate_po_pricing)


INPUT_FIELDS = (
    'group', 'name_customer',
    'soldto', 'project', 'wapu_status', 'tanggal_input_jaminan', 'tanggal_spb_po', 'nomor_spb_po',
    'top', 'jenis_material', 'spesifikasi', 'volume_po', 'harga_satuan',
)
TEXT_FIELDS = INPUT_FIELDS[:-2]
DATE_FIELDS = ('tanggal_input_jaminan', 'tanggal_spb_po')
NUMERIC_FIELDS = INPUT_FIELDS[-2:]
MONEY_FIELDS = ('harga_jual', 'dpp', 'ppn', 'nilai_total_spb')
QUANTITY_FIELDS = ('quantity_terpakai', 'sisa_po', 'sisa_qty_toleransi')
MAX_ROWS = 500
HEADERS = (
    'No', 'GROUP', 'NAME 2', 'SOLDTO', 'Project', 'WAPU/NON WAPU', 'TANGGAL INPUT JAMINAN', 'TANGGAL SPB/PO', 'NOMOR SPB/PO',
    'TOP', 'JENIS MATERIAL/BARANG', 'SPESIFIKASI', 'VOLUME PO (TON)',
    'Toleransi Qty (%)', 'Qty Toleransi (TON)', 'HARGA SATUAN',
    'HARGA JUAL', 'DPP', 'PPN 12%', 'NILAI TOTAL SPB',
    'Quantity Terpakai (TON)', 'Sisa PO (TON)', 'Sisa Qty Toleransi (TON)',
)
FIELD_LABELS = dict(zip(INPUT_FIELDS, (*HEADERS[1:13], HEADERS[15])))
INPUT_HEADERS = {**FIELD_LABELS, 'toleransi_qty': HEADERS[13]}
MONTHS = {
    'januari': 1, 'jan': 1, 'februari': 2, 'feb': 2, 'pebruari': 2,
    'maret': 3, 'mar': 3, 'april': 4, 'apr': 4, 'mei': 5,
    'juni': 6, 'jun': 6, 'juli': 7, 'jul': 7,
    'agustus': 8, 'agu': 8, 'ags': 8, 'agt': 8,
    'september': 9, 'sep': 9, 'sept': 9,
    'oktober': 10, 'okt': 10, 'november': 11, 'nov': 11,
    'desember': 12, 'des': 12,
}


def init_po_tables(db):
    db.execute('''CREATE TABLE IF NOT EXISTS po_ds_sheet (
        id INTEGER PRIMARY KEY CHECK(id=1), revision INTEGER NOT NULL DEFAULT 1)''')
    db.execute('INSERT OR IGNORE INTO po_ds_sheet(id,revision) VALUES(1,1)')
    db.execute('''CREATE TABLE IF NOT EXISTS po_ds_rows (
        id INTEGER PRIMARY KEY AUTOINCREMENT, position INTEGER NOT NULL,
        values_json TEXT NOT NULL)''')
    db.execute('''CREATE TABLE IF NOT EXISTS po_ds_attachments (
        row_id BIGINT PRIMARY KEY, filename VARCHAR(255) NOT NULL, data BLOB NOT NULL,
        FOREIGN KEY (row_id) REFERENCES po_ds_rows(id) ON DELETE CASCADE)''')


def normalize_date(value, label='Tanggal', imported=False):
    """Keep browser values ISO; also accept Excel dates and Indonesian dates."""
    if value is None or value == '':
        return ''
    try:
        if imported and isinstance(value, (datetime, date)):
            return value.date().isoformat() if isinstance(value, datetime) else value.isoformat()
        if not isinstance(value, str):
            raise ValueError()
        raw = value.strip()
        if not raw:
            return ''
        if re.fullmatch(r'\d{4}-\d{2}-\d{2}', raw):
            return date.fromisoformat(raw).isoformat()
        if imported:
            if re.fullmatch(r'\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?', raw):
                return datetime.fromisoformat(raw).date().isoformat()
            match = re.fullmatch(r'(\d{1,2})\s*([A-Za-z]+)\.?\s*(\d{4})', raw)
            if match:
                day, month, year = match.groups()
                return date(int(year), MONTHS[month.casefold()], int(day)).isoformat()
            match = re.fullmatch(r'(\d{1,2})[/-](\d{1,2})[/-](\d{4})', raw)
            if match:
                day, month, year = map(int, match.groups())
                return date(year, month, day).isoformat()
    except (ValueError, KeyError, OverflowError):
        pass
    raise ValueError(f'{label} tidak valid. Gunakan tanggal YYYY-MM-DD, misalnya 2026-05-10.')


def parse_excel_number(value, label='Angka', maximum=MAX_AMOUNT):
    """Excel text uses Indonesian grouping; numeric cells keep their magnitude."""
    if isinstance(value, str):
        raw = value.strip()
        currency = bool(re.match(r'^Rp\.?\s*', raw, re.IGNORECASE))
        if currency:
            raw = re.sub(r'^Rp\.?\s*', '', raw, count=1, flags=re.IGNORECASE)
        # Unlike canonical API numbers, Excel text such as 750.000 means 750000.
        if ',' not in raw and re.fullmatch(r'\d{1,3}(?:\.\d{3})+', raw):
            raw = raw.replace('.', '')
        value = raw
    return parse_number(value, label, maximum)


def normalize_values(values, row_number, imported=False):
    if not isinstance(values, dict):
        raise ValueError(f'Baris {row_number}: isi sel tidak valid.')
    result = {}
    for field in TEXT_FIELDS:
        value = values.get(field, '')
        label = f'Baris {row_number}, {FIELD_LABELS[field]}'
        if field in DATE_FIELDS:
            result[field] = normalize_date(value, label, imported)
            continue
        if value is None:
            value = ''
        if not isinstance(value, (str, int, float)) or isinstance(value, bool):
            raise ValueError(f'{label} harus berupa teks.')
        if isinstance(value, float) and not math.isfinite(value):
            raise ValueError(f'{label} tidak valid.')
        value = str(value).strip()
        if field == 'wapu_status':
            try:
                value = normalize_wapu_status(value)
            except ValueError as error:
                raise ValueError(f'{label}: {error}') from error
        if field == 'top' and value and not re.fullmatch(r'[0-9]{1,9}', value):
            raise ValueError(f'{label} harus berupa angka bulat, maksimal 9 digit.')
        if len(value) > 500 or re.search(r'[\x00-\x08\x0b\x0c\x0e-\x1f]', value):
            raise ValueError(f'{label} maksimal 500 karakter tanpa karakter kontrol.')
        result[field] = value
    parse = parse_excel_number if imported else parse_number
    for field in NUMERIC_FIELDS:
        result[field] = canonical(parse(values.get(field, ''), f'Baris {row_number}, {FIELD_LABELS[field]}'))
    result['toleransi_qty'] = canonical(parse(values.get('toleransi_qty', ''),
                                             f'Baris {row_number}, Toleransi Qty (%)', Decimal(100)))
    calculate(result)
    return result


def calculate(values):
    with localcontext() as context:
        context.prec = 60
        sale = Decimal(values['volume_po'] or '0') * Decimal(values['harga_satuan'] or '0')
        if sale > MAX_AMOUNT:
            raise ValueError('Harga Jual hasil Volume PO × Harga Satuan melebihi batas 1.000.000.000.000.000.')
        exact_sale = Fraction(sale)
        return {field: exact_sale * Fraction(factor, 600)
                for field, factor in zip(MONEY_FIELDS, (600, 550, 66, 666))}


def align_project(values, source_rows):
    """Fill a unique project for known Soldto codes; let users choose ambiguities."""
    def key(value):
        return ' '.join(str(value or '').split()).casefold()

    soldto = key(values.get('soldto'))
    projects = {key(row['project']): row['project'] for row in source_rows
                if soldto and key(row['soldto']) == soldto and row['project']
                and all(not key(values.get(field)) or key(row[field]) == key(values[field])
                        for field in ('group', 'name_customer'))}
    if projects:
        current = key(values.get('project'))
        values['project'] = projects.get(current, next(iter(projects.values())) if len(projects) == 1 else '')
    else:
        values.setdefault('project', '')


def align_soldto(values, source_rows):
    """Fill a unique Soldto code for a known project and customer mapping."""
    def key(value):
        return ' '.join(str(value or '').split()).casefold()

    project = key(values.get('project'))
    soldtos = {key(row['soldto']): row['soldto'] for row in source_rows
               if project and key(row['project']) == project and row['soldto']
               and all(not key(values.get(field)) or key(row[field]) == key(values[field])
                       for field in ('group', 'name_customer'))}
    if not soldtos:
        return
    current = key(values.get('soldto'))
    if current in soldtos:
        values['soldto'] = soldtos[current]
    elif len(soldtos) == 1:
        values['soldto'] = next(iter(soldtos.values()))
    else:
        values['soldto'] = ''


def make_state(db):
    with read_snapshot(db):
        return _make_state(db)


def _make_state(db):
    attachments = {row['row_id']: row['filename']
                   for row in db.execute('SELECT row_id,filename FROM po_ds_attachments')}
    records = db.execute('''SELECT sheet.revision, entry.id, entry.values_json
        FROM po_ds_sheet AS sheet LEFT JOIN po_ds_rows AS entry ON 1=1
        WHERE sheet.id=1 ORDER BY entry.position,entry.id''').fetchall()
    revision = records[0]['revision']
    related = balance_state(db)
    balances = {balance['key']: balance for balance in related['po_balances']}
    customer_options = soldto_customer_options(db)
    rows = []
    totals = {**dict.fromkeys((*NUMERIC_FIELDS, *QUANTITY_FIELDS), Decimal(0)),
              **dict.fromkeys(MONEY_FIELDS, Fraction(0))}
    with localcontext() as context:
        context.prec = 60
        for record in records:
            if record['id'] is None:
                continue
            values = json.loads(record['values_json'])
            values.setdefault('wapu_status', '')
            align_project(values, customer_options['rows'])
            align_soldto(values, customer_options['rows'])
            computed = calculate(values)
            balance = balances.get(normalize_po(values.get('nomor_spb_po')))
            tolerance = canonical(tolerance_quantity(values))
            balance_computed = ({field: balance[field] for field in QUANTITY_FIELDS}
                                if balance else {'quantity_terpakai': '0',
                                                 'sisa_qty_toleransi': tolerance,
                                                 'sisa_po': values['volume_po'] or '0'})
            rows.append({'id': record['id'], 'values': values,
                         'attachment': attachments.get(record['id']),
                         'computed': {**{field: money(value) for field, value in computed.items()},
                                      'qty_toleransi': tolerance if values.get('toleransi_qty') and values.get('volume_po') else '',
                                      **balance_computed}})
            for field in NUMERIC_FIELDS:
                totals[field] += Decimal(values[field] or '0')
            for field, value in computed.items():
                totals[field] += value
            if not balance:
                totals['sisa_po'] += Decimal(values['volume_po'] or '0')
                totals['sisa_qty_toleransi'] += Decimal(tolerance)
        for balance in related['po_balances']:
            for field in QUANTITY_FIELDS:
                totals[field] += Decimal(balance[field])
    return {'revision': revision, 'invoice_revision': related['invoice_revision'],
            'soldto_options': customer_options,
            'po_balances': related['po_balances'], 'rows': rows,
            'totals': {field: canonical(value) if field in (*NUMERIC_FIELDS, *QUANTITY_FIELDS) else money(value)
                       for field, value in totals.items()}}


def import_rows(payload, filename):
    headers, source_rows, _ = read_excel(payload, filename)
    expected = [header_key(header) for header in HEADERS]
    aliases = {
        'no': ('nomor',), 'soldto': ('soldtoparty',),
        'tanggalinputjaminan': ('tglinputjaminan',), 'tanggalspbpo': ('tglspbpo',),
        'nomorspbpo': ('nospbpo',), 'jenismaterialbarang': ('jenismaterial', 'material'),
        'volumepoton': ('volumepo', 'volume'), 'ppn12': ('ppn',),
    }
    replacements = {alias: key for key, names in aliases.items() for alias in names}
    normalized = [replacements.get(header_key(header), header_key(header)) for header in headers]
    accepted = []
    previous = expected[:-1]
    for layout, balance_columns in ((expected, 3), (previous, 2),
                                    ([key for key in previous if key not in ('toleransiqty', 'qtytoleransiton')], 2)):
        for include_top in (True, False):
            columns = [key for key in layout if include_top or key != 'top']
            for start in (0, 1):
                for end in (len(columns), len(columns) - balance_columns, len(columns) - balance_columns - 4):
                    layout_slice = columns[start:end]
                    accepted.append(layout_slice)
                    accepted.append([key for key in layout_slice if key not in ('group', 'name2')])
    accepted.extend([[key for key in layout if key != 'wapunonwapu'] for layout in accepted.copy()])
    accepted.extend([[key for key in layout if key != 'project'] for layout in accepted.copy()])
    if normalized not in accepted:
        raise ValueError('Header Excel tidak sesuai. Gunakan Template Excel dengan urutan kolom yang sama; kolom No dan kolom hasil hitung boleh dihilangkan. Format lama 13 kolom tetap diterima.')
    positions = {key: index for index, key in enumerate(normalized)}
    result = []
    for index, row in enumerate(source_rows, 2):
        if header_key(row[0]) in ('total', 'jumlah', 'grandtotal'):
            continue
        values = {field: row[positions[key]] if key in positions else ''
                  for field, label in INPUT_HEADERS.items() for key in (header_key(label),)}
        for column in range(16, 20):
            key = expected[column]
            if key in positions:
                parse_excel_number(row[positions[key]], f'Baris Excel {index}, {HEADERS[column]}', MAX_AMOUNT * 2)
        normalized_values = normalize_values(values, index, imported=True)
        if any(normalized_values.values()):
            result.append(normalized_values)
        if len(result) > MAX_ROWS:
            raise ValueError('Maksimal 500 baris PO Direct Selling. Pecah file menjadi beberapa bagian.')
    if not result:
        raise ValueError('Excel belum berisi baris PO Direct Selling. Isi minimal satu baris data.')
    return result


def _po_pdf_key(value):
    return re.sub(r'[^a-z0-9]', '', str(value or '').casefold())


def _po_pdf_date(text):
    match = re.search(r'\b(\d{1,2})\s+(JAN|FEB|MAR|APR|MAY|JUN|JUL|AUG|SEP|OCT|NOV|DEC)[A-Z]*\s+(\d{4})\b',
                      text, re.IGNORECASE)
    if not match:
        return ''
    day, month, year = match.groups()
    month_number = {'JAN': 1, 'FEB': 2, 'MAR': 3, 'APR': 4, 'MAY': 5, 'JUN': 6,
                    'JUL': 7, 'AUG': 8, 'SEP': 9, 'OCT': 10, 'NOV': 11, 'DEC': 12}[month.upper()]
    try:
        return date(int(year), month_number, int(day)).isoformat()
    except ValueError:
        return ''


def parse_po_pdf(payload, source_rows=()):
    if len(payload) > 10 * 1024 * 1024:
        raise ValueError('Ukuran PDF PO maksimal 10 MB.')
    if not payload.startswith(b'%PDF-'):
        raise ValueError('File bukan PDF yang valid.')
    try:
        reader = PdfReader(io.BytesIO(payload), strict=False)
        if reader.is_encrypted:
            raise ValueError('PDF PO terkunci. Unggah PDF tanpa kata sandi.')
        if not 1 <= len(reader.pages) <= 50:
            raise ValueError('PDF PO harus berisi 1 sampai 50 halaman.')
        text = '\n'.join(page.extract_text(extraction_mode='layout') or '' for page in reader.pages)
    except ValueError:
        raise
    except Exception as error:
        raise ValueError('PDF PO tidak dapat dibaca. Periksa file lalu unggah kembali.') from error
    if not text.strip():
        raise ValueError('PDF PO tidak memiliki teks yang dapat dibaca. PDF hasil pindai perlu OCR terlebih dahulu.')

    document_number = re.search(r'\bNo\.\s*(KU\.[A-Z0-9./-]+)', text, re.IGNORECASE)
    company = re.search(r'\b(PT\.?\s+WIJAYA\s+KARYA\s+BETON\s+Tbk\.?)', text, re.IGNORECASE)
    delivery_line = re.search(r'Pesanan\s+dikirim\s+ke\s*([^\n]+)', text, re.IGNORECASE)
    delivery = ' '.join(delivery_line.group(1).split()).strip(' ,') if delivery_line else ''
    project_match = re.search(r'(?:Batching\s+Plant|Project)\s+([^,()]+)', delivery, re.IGNORECASE)
    project_hint = project_match.group(1).strip() if project_match else ''
    date_value = _po_pdf_date(text)
    top_match = re.search(r'\b(\d{1,3})\s+hari\s+kerja\b', text, re.IGNORECASE)
    tolerance_match = re.search(r'Toleransi\s+Quantity\s*\+/-\s*(\d{1,3})\s*%', text, re.IGNORECASE)
    status = ('NON WAPU' if re.search(r'\bNON[\s-]*WAPU\b', text, re.IGNORECASE)
              else 'WAPU' if re.search(r'\bWAPU\b', text, re.IGNORECASE) else '')

    material_pattern = re.compile(
        r'^\s*(\d{1,3})\s{2,}(.+?)\s{2,}(.+?)\s{2,}'
        r'([\d.,]+)\s{2,}([A-Za-z]+)\s{2,}([\d.,]+)\s{2,}([\d.,]+)\s*$')
    material_rows = []
    for line in text.splitlines():
        match = material_pattern.fullmatch(line)
        if match:
            material_rows.append(match.groups())
    if not material_rows:
        raise ValueError('Baris material tidak ditemukan. Gunakan PDF PO dengan tabel No, Jenis Material, Spesifikasi, Volume, Satuan, Harga, dan Total Harga.')
    if len(material_rows) > MAX_ROWS:
        raise ValueError(f'PDF PO memuat lebih dari {MAX_ROWS} baris material.')

    customer_name = company.group(1).strip() if company else ''
    customer_key = _po_pdf_key(customer_name)
    delivery_key = _po_pdf_key(delivery)
    customer_aliases = {'wijayakaryabeton': ('wikabeton',)}
    customer_rows = [source for source in source_rows if source.get('name_customer') and (
        _po_pdf_key(source['name_customer']) in customer_key or
        any(alias in _po_pdf_key(source['name_customer'])
            for company_key, aliases in customer_aliases.items()
            if company_key in customer_key for alias in aliases))]
    matching_source_rows = [source for source in customer_rows
                            if source.get('project') and _po_pdf_key(source['project']) in delivery_key]
    mapping_keys = {tuple(source.get(field, '') for field in ('group', 'name_customer', 'soldto', 'project'))
                    for source in matching_source_rows}
    mapped = matching_source_rows[0] if len(mapping_keys) == 1 and matching_source_rows else {}
    groups = {source.get('group', '') for source in customer_rows if source.get('group')}
    customers = {source.get('name_customer', '') for source in customer_rows if source.get('name_customer')}
    group = mapped.get('group', next(iter(groups)) if len(groups) == 1 else '')
    name_customer = mapped.get('name_customer', next(iter(customers)) if len(customers) == 1 else customer_name)
    soldto = mapped.get('soldto', '')
    project = mapped.get('project', project_hint)
    date_input = date_value
    top = top_match.group(1) if top_match else ''
    tolerance = tolerance_match.group(1) if tolerance_match else ''
    result = []
    for index, (number, material, specification, quantity_raw, unit, price_raw, total_raw) in enumerate(material_rows, 1):
        try:
            quantity = parse_excel_number(quantity_raw, f'Volume PO baris {number}')
            price = parse_excel_number(price_raw, f'Harga Satuan baris {number}')
            total = parse_excel_number(total_raw, f'Total Harga baris {number}')
        except ValueError as error:
            raise ValueError(f'Nominal material baris {number} tidak terbaca: {error}') from error
        unit_key = unit.strip().casefold()
        if unit_key in ('kg', 'kgs', 'kgm', 'kilogram'):
            quantity /= Decimal(1000)
            price *= Decimal(1000)
        elif unit_key not in ('ton', 'tons', 'mt', 'tonne', 'tonnes'):
            raise ValueError(f'Satuan "{unit}" pada material baris {number} belum didukung. Gunakan Kg atau Ton.')
        if quantity <= 0 or price < 0 or abs(quantity * price - total) > Decimal('1'):
            raise ValueError(f'Volume × harga satuan pada material baris {number} tidak sama dengan Total Harga PDF. Periksa satuan atau format nominal.')
        values = {
            'group': group,
            'name_customer': name_customer,
            'soldto': soldto,
            'project': project,
            'wapu_status': status,
            'tanggal_input_jaminan': '',
            'tanggal_spb_po': date_input,
            'nomor_spb_po': document_number.group(1).strip() if document_number else '',
            'top': top,
            'jenis_material': material.strip(),
            'spesifikasi': specification.strip(),
            'volume_po': canonical(quantity),
            'toleransi_qty': tolerance,
            'harga_satuan': canonical(price),
        }
        result.append(normalize_values(values, index, imported=True))
    return result


def create_workbook(state, template=False):
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = 'PO Direct Selling'
    sheet.append(HEADERS)
    sheet.freeze_panes = 'M2'
    sheet.row_dimensions[1].height = 48
    sheet.sheet_view.zoomScale = 85
    border = Border(bottom=Side(style='thin', color='C7D9D3'))
    for column in range(1, len(HEADERS) + 1):
        cell = sheet.cell(1, column)
        cell.data_type = 's'
        cell.fill = PatternFill('solid', fgColor='155E50')
        cell.font = Font(bold=True, color='FFFFFF')
        cell.alignment = Alignment(horizontal='center', vertical='center', wrap_text=True)
        sheet.column_dimensions[get_column_letter(column)].width = 7 if column == 1 else 38 if column in (5, 9) else 22
    hints = {
        3: 'Isi tanggal Excel atau YYYY-MM-DD, misalnya 2026-05-10.',
        4: 'Isi tanggal Excel atau YYYY-MM-DD, misalnya 2026-05-10.',
        8: 'Volume PO dalam ton. Maksimal 6 angka di belakang desimal.',
        9: 'Harga per ton. Maksimal 6 angka di belakang desimal.',
        10: 'Harga Jual = Volume PO × Harga Satuan.',
        11: 'DPP = Harga Jual × 11 / 12.',
        12: 'PPN = DPP × 12%.',
        13: 'Nilai Total SPB = Harga Jual + PPN.',
        14: 'Jumlah seluruh Quantity tagihan dengan Nomor SPB/PO yang sama. Dihitung otomatis; nilai unggahan diabaikan.',
        15: 'Total Volume PO dikurangi Quantity Terpakai untuk Nomor SPB/PO yang sama. Volume PO asli tetap tersimpan. Nilai unggahan diabaikan.',
    }
    for column, hint in hints.items():
        sheet.cell(1, column + 4 + (column >= 8) + 2 * (column >= 9)).comment = Comment(hint, 'SIG')
    records = [] if template else state['rows']
    for record_index, record in enumerate(records, 1):
        values, computed = record['values'], record['computed']
        row = [record_index]
        for field in TEXT_FIELDS:
            value = values.get(field, '')
            if field == 'wapu_status':
                value = wapu_status_label(value)
            if field == 'top':
                row.append(int(value) if value else None)
            else:
                row.append(date.fromisoformat(value) if field in DATE_FIELDS and value else value)
        row.extend(excel_number(Decimal(values[field])) if values[field] else None for field in NUMERIC_FIELDS)
        row[13:13] = [excel_number(Decimal(value)) if value else None
                    for value in (values.get('toleransi_qty'), computed['qty_toleransi'])]
        row.extend(excel_number(Decimal(computed[field])) for field in MONEY_FIELDS)
        row.extend(excel_number(Decimal(computed[field])) for field in QUANTITY_FIELDS)
        sheet.append(row)
        for column in (2, 3, 4, 5, 6, 9, 11, 12):
            sheet.cell(record_index + 1, column).data_type = 's'
    data_end = 101 if template else max(2, len(records) + 1)
    status_choices = DataValidation(type='list', formula1='"WAPU - 1,NONWAPU - 0"', allow_blank=True)
    status_choices.errorTitle = 'Status tidak valid'
    status_choices.error = 'Pilih WAPU - 1 atau NONWAPU - 0.'
    status_choices.showErrorMessage = True
    sheet.add_data_validation(status_choices)
    status_choices.add(f'F2:F{data_end}')
    for row in sheet.iter_rows(min_row=2, max_row=data_end, max_col=len(HEADERS)):
        for cell in row:
            cell.border = border
            cell.alignment = Alignment(vertical='top')
            cell.number_format = ('@' if cell.column in (2, 3, 4, 5, 6, 9, 11, 12) else
                                  '0' if cell.column == 10 else
                                  'dd mmm yyyy' if cell.column in (7, 8) else
                                  '#,##0.##############' if cell.column in (13, 14, 15, 16, 21, 22, 23) else '#,##0.00')
            if cell.column == 15 or cell.column >= 17:
                cell.fill = PatternFill('solid', fgColor='F0F6F3')
    sheet.auto_filter.ref = f'A1:W{data_end}'
    if records:
        totals = state['totals']
        sheet.append(['TOTAL', *([None] * 11), excel_number(Decimal(totals['volume_po'])),
                      None, None, *(excel_number(Decimal(totals[field]))
                                    for field in ('harga_satuan', *MONEY_FIELDS, *QUANTITY_FIELDS))])
        for cell in sheet[sheet.max_row]:
            cell.font = Font(bold=True, color='155E50')
            cell.fill = PatternFill('solid', fgColor='E1EEE8')
            cell.number_format = '#,##0.##############' if cell.column in (13, 16, 21, 22, 23) else '#,##0.00'
    help_sheet = workbook.create_sheet('Petunjuk')
    for line in (
        ('Input', 'Isi kolom pelanggan, SOLDTO, Project, tanggal, dan data PO sampai HARGA SATUAN; kolom hasil dan saldo PO dihitung ulang oleh aplikasi.'),
        ('Kode', 'Isi kode sebagai teks agar nol di depan tetap utuh.'),
        ('Tanggal', 'Gunakan tanggal Excel, YYYY-MM-DD, atau tanggal Indonesia seperti 10 Mei 2026.'),
        ('Angka', 'Isi angka Excel atau teks angka Indonesia, misalnya 1.235.000 atau 500,25. Maksimal 6 angka desimal.'),
        ('Harga Jual', hints[10]), ('DPP', hints[11]), ('PPN', hints[12]), ('Nilai Total SPB', hints[13]),
        ('Quantity Terpakai', hints[14]), ('Sisa PO', hints[15]),
        ('Rumus Excel', 'Unggah nilai saja: salin rumus lalu gunakan Paste Values. Ekspor aplikasi sudah berupa nilai.'),
        ('Import', 'Upload menambahkan data, maksimal 500 baris total. Upload ulang dapat menambahkan duplikat.'),
        ('Total', 'Total dijumlahkan dari hasil hitung sebelum pembulatan setiap baris. Harga Satuan juga dijumlahkan.'),
    ):
        help_sheet.append(line)
    help_sheet.column_dimensions['A'].width = 20
    help_sheet.column_dimensions['B'].width = 110
    for row in help_sheet:
        row[0].font = Font(bold=True, color='155E50')
        row[1].alignment = Alignment(wrap_text=True, vertical='top')
        help_sheet.row_dimensions[row[0].row].height = 32
    buffer = io.BytesIO()
    workbook.save(buffer)
    workbook.close()
    buffer.seek(0)
    return buffer


class PODirectSelling:
    def __init__(self, app, get_db):
        self.get_db = get_db
        for path, endpoint, view, methods in (
            ('/po-direct-selling/data', 'po_data', self.data, ['GET']),
            ('/po-direct-selling/save', 'po_save', self.save, ['POST']),
            ('/po-direct-selling/import', 'po_import', self.upload, ['POST']),
            ('/po-direct-selling/preview-pdf', 'po_pdf_preview', self.preview_pdf, ['POST']),
            ('/po-direct-selling/import-pdf', 'po_pdf_import', self.import_pdf, ['POST']),
            ('/po-direct-selling/download.xlsx', 'po_excel', self.excel, ['GET']),
            ('/po-direct-selling/template.xlsx', 'po_template', self.template, ['GET']),
            ('/po-direct-selling/attachment/<int:row_id>', 'po_attachment', self.attachment, ['GET', 'POST']),
        ):
            app.add_url_rule(path, endpoint, view, methods=methods)

    def data(self):
        return make_state(self.get_db())

    def attachment(self, row_id):
        db = self.get_db()
        if request.method in ('GET', 'HEAD'):
            row = db.execute('SELECT filename,data FROM po_ds_attachments WHERE row_id=?', (row_id,)).fetchone()
            if row is None:
                abort(404)
            data = bytes(row['data'])
            mode = request.args.get('mode')
            preview_type = next((mime for signature, mime in (
                (b'%PDF-', 'application/pdf'), (b'\x89PNG\r\n\x1a\n', 'image/png'),
                (b'\xff\xd8\xff', 'image/jpeg'), (b'GIF87a', 'image/gif'), (b'GIF89a', 'image/gif'),
            ) if data.startswith(signature)), None)
            if data.startswith(b'RIFF') and data[8:12] == b'WEBP':
                preview_type = 'image/webp'
            if mode in ('view', 'print') and preview_type != 'application/pdf':
                return render_template('po_attachment.html', filename=row['filename'],
                                       image_url=url_for('po_attachment', row_id=row_id, mode='image')
                                       if preview_type else None,
                                       download_url=url_for('po_attachment', row_id=row_id),
                                       auto_print=mode == 'print')
            inline = (mode in ('view', 'print') and preview_type == 'application/pdf' or
                      mode == 'image' and bool(preview_type and preview_type.startswith('image/')))
            response = send_file(io.BytesIO(data), mimetype=preview_type if inline else 'application/octet-stream',
                                 as_attachment=not inline, download_name=row['filename'])
            response.headers['Cache-Control'] = 'private, no-store'
            response.headers['X-Content-Type-Options'] = 'nosniff'
            return response
        if g.read_only:
            abort(403)
        upload = request.files.get('attachment')
        if upload is None or not upload.filename:
            return {'error': 'Pilih file bukti terlebih dahulu.'}, 400
        filename = re.sub(r'[\x00-\x1f\x7f]', '', re.split(r'[/\\]', upload.filename)[-1]).strip()[:255]
        filename = filename if filename not in ('', '.', '..') else 'bukti-po'
        limit = 10 * 1024 * 1024
        data = upload.read(limit + 1)
        if len(data) > limit:
            return {'error': 'Ukuran file bukti maksimal 10 MB.'}, 400
        try:
            db.execute('BEGIN IMMEDIATE')
            db.execute('UPDATE po_ds_sheet SET revision=revision WHERE id=1')
            if not db.execute('SELECT id FROM po_ds_rows WHERE id=?', (row_id,)).fetchone():
                db.rollback()
                return {'error': 'Baris PO sudah tidak tersedia. Muat ulang data.'}, 404
            db.execute('DELETE FROM po_ds_attachments WHERE row_id=?', (row_id,))
            db.execute('INSERT INTO po_ds_attachments(row_id,filename,data) VALUES(?,?,?)',
                       (row_id, filename, data))
            db.commit()
        except Exception:
            db.rollback()
            raise
        return {'attachment': filename}

    def _write(self, revision, incoming, append=False, invoice_revision=None):
        db = self.get_db()
        try:
            db.execute('BEGIN IMMEDIATE')
            current = db.execute('SELECT revision FROM po_ds_sheet WHERE id=1').fetchone()[0]
            if current != revision:
                db.rollback()
                return {'error': 'Data telah berubah di tab atau pengguna lain. Muat ulang data sebelum menyimpan; perubahan lokal masih ada.'}, 409
            current_invoice = db.execute('SELECT revision FROM invoice_balance_sheet WHERE id=1').fetchone()[0]
            if invoice_revision is not None and current_invoice != invoice_revision:
                db.rollback()
                return {'error': 'Data tagihan telah berubah. Muat ulang data sebelum menyimpan agar Sisa PO sesuai; perubahan lokal masih ada.'}, 409
            existing = {row['id'] for row in db.execute('SELECT id FROM po_ds_rows')}
            source_rows = soldto_customer_options(db)['rows']
            for row in incoming:
                values = row if append else row['values']
                align_project(values, source_rows)
                align_soldto(values, source_rows)
            candidates = (sheet_values(db, 'po_ds_rows') + incoming if append else
                          [row['values'] for row in incoming])
            validate_po_capacity(db, candidates)
            validate_po_pricing(db, candidates)
            if append:
                if len(existing) + len(incoming) > MAX_ROWS:
                    raise ValueError('Maksimal 500 baris PO Direct Selling total. Hapus baris atau kurangi file yang diunggah.')
                position = db.execute('SELECT COALESCE(MAX(position),-1)+1 FROM po_ds_rows').fetchone()[0]
                for values in incoming:
                    db.execute('INSERT INTO po_ds_rows(position,values_json) VALUES(?,?)',
                               (position, json.dumps(values, ensure_ascii=False)))
                    position += 1
            else:
                incoming_ids = {row['id'] for row in incoming if row['id'] is not None}
                if not incoming_ids <= existing:
                    raise ValueError('Ada baris yang sudah tidak tersedia. Muat ulang data sebelum menyimpan.')
                for row_id in existing - incoming_ids:
                    db.execute('DELETE FROM po_ds_attachments WHERE row_id=?', (row_id,))
                    db.execute('DELETE FROM po_ds_rows WHERE id=?', (row_id,))
                for position, row in enumerate(incoming):
                    encoded = json.dumps(row['values'], ensure_ascii=False)
                    if row['id'] is None:
                        db.execute('INSERT INTO po_ds_rows(position,values_json) VALUES(?,?)', (position, encoded))
                    else:
                        db.execute('UPDATE po_ds_rows SET position=?,values_json=? WHERE id=?',
                                   (position, encoded, row['id']))
            db.execute('UPDATE po_ds_sheet SET revision=revision+1 WHERE id=1')
            result = make_state(db)
            db.commit()
            return result
        except Exception:
            db.rollback()
            raise

    def save(self):
        try:
            revision = parse_revision(request.form.get('revision'))
            invoice_revision = (parse_revision(request.form.get('invoice_revision'))
                                if 'invoice_revision' in request.form else None)
            raw = request.form.get('rows', '')
            if len(raw) > 5 * 1024 * 1024:
                raise ValueError('Data terlalu besar. Maksimal 500 baris PO Direct Selling.')
            try:
                source = json.loads(raw)
            except (ValueError, RecursionError) as error:
                raise ValueError('Data tabel tidak valid. Muat ulang halaman lalu coba lagi.') from error
            if not isinstance(source, list) or len(source) > MAX_ROWS:
                raise ValueError('Data harus berupa tabel dengan maksimal 500 baris.')
            incoming, seen = [], set()
            for index, row in enumerate(source, 1):
                if not isinstance(row, dict) or 'values' not in row:
                    raise ValueError(f'Baris {index} tidak valid.')
                row_id = row.get('id')
                if row_id is not None:
                    if type(row_id) is not int or row_id < 1 or row_id in seen:
                        raise ValueError(f'ID baris {index} tidak valid atau berulang.')
                    seen.add(row_id)
                values = normalize_values(row['values'], index)
                if row_id is not None or any(values.values()):
                    incoming.append({'id': row_id, 'values': values})
            return self._write(revision, incoming, invoice_revision=invoice_revision)
        except ValueError as error:
            return {'error': str(error)}, 400

    def upload(self):
        try:
            revision = parse_revision(request.form.get('revision'))
            invoice_revision = (parse_revision(request.form.get('invoice_revision'))
                                if 'invoice_revision' in request.form else None)
            upload = request.files.get('excel_file')
            if upload is None or not upload.filename:
                raise ValueError('Pilih file Excel .xlsx atau .xls terlebih dahulu.')
            incoming = import_rows(upload.read(10 * 1024 * 1024 + 1), upload.filename)
            return self._write(revision, incoming, append=True, invoice_revision=invoice_revision)
        except ValueError as error:
            return {'error': str(error)}, 400

    def _pdf_rows(self):
        if g.read_only:
            abort(403)
        upload = request.files.get('pdf_file')
        if upload is None or not upload.filename:
            raise ValueError('Pilih file PDF PO terlebih dahulu.')
        filename = re.split(r'[/\\]', upload.filename)[-1]
        if not filename.casefold().endswith('.pdf'):
            raise ValueError('Gunakan file dengan format PDF.')
        payload = upload.read(10 * 1024 * 1024 + 1)
        if len(payload) > 10 * 1024 * 1024:
            raise ValueError('Ukuran PDF PO maksimal 10 MB.')
        source_rows = soldto_customer_options(self.get_db())['rows']
        return parse_po_pdf(payload, source_rows)

    def preview_pdf(self):
        try:
            return {'rows': [{'values': values} for values in self._pdf_rows()]}
        except ValueError as error:
            return {'error': str(error)}, 400

    def import_pdf(self):
        try:
            revision = parse_revision(request.form.get('revision'))
            invoice_revision = (parse_revision(request.form.get('invoice_revision'))
                                if 'invoice_revision' in request.form else None)
            return self._write(revision, self._pdf_rows(), append=True,
                               invoice_revision=invoice_revision)
        except ValueError as error:
            return {'error': str(error)}, 400

    def excel(self):
        return send_file(create_workbook(make_state(self.get_db())), as_attachment=True,
                         download_name='po-direct-selling.xlsx',
                         mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')

    def template(self):
        return send_file(create_workbook({'rows': []}, template=True), as_attachment=True,
                         download_name='template-po-direct-selling.xlsx',
                         mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
