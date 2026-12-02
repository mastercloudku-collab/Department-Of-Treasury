"""Editable invoice worksheet with exact calculations and separate storage."""
import io
import json
import math
import re
from decimal import Decimal, InvalidOperation, localcontext
from fractions import Fraction

from flask import request, send_file
from openpyxl import Workbook
from openpyxl.comments import Comment
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

from database_items import display, filter_column, read_excel
from po_balances import (balance_state, normalize_po, po_groups, read_snapshot,
                         sheet_values, validate_invoice_capacity)


INPUT_FIELDS = (
    'group', 'name_customer', 'project', 'wapu_status', 'nomor_surat_npo', 'soldto', 'tpp_fp', 'invoice', 'spb',
    'no_referensi', 'faktur_pajak', 'bulan_release', 'quantity', 'sisa_quantity', 'harga_jual', 'harga_per_ton',
)
TEXT_FIELDS = INPUT_FIELDS[:12]
NUMERIC_FIELDS = INPUT_FIELDS[12:]
MONEY_FIELDS = ('harga_jual', 'dpp', 'ppn', 'pph', 'nilai_piutang',
                'tagihan_wapu', 'tagihan_wapu_ppn', 'tagihan_wapu_dpp_ppn')
DISPLAY_MONEY_FIELDS = (*MONEY_FIELDS[:5], 'tagihan_wapu_ppn', 'tagihan_wapu', 'tagihan_wapu_dpp_ppn')
MAX_ROWS = 500
MAX_AMOUNT = Decimal('1000000000000000')
SIX_PLACES = Decimal('0.000001')
PO_ALLOCATION_FIELD = 'po_allocations'
WORKSPACE_TABLES = {
    'default': ('invoice_sheet', 'invoice_rows'),
    'wika': ('invoice_sheet_wika', 'invoice_rows_wika'),
}
HEADERS = (
    'No', 'GROUP', 'NAME 2', 'PROJECT', 'WAPU/NON WAPU', 'Nomor Surat/NPO', 'SOLDTO', 'TPP/FP', 'No Kwitansi / Invoice',
    'Nomor SPB', 'No Referensi', 'Nomor Faktur Pajak', 'Bulan Release', 'Quantity (TON)',
    'Sisa Quantity (TON)', 'Harga Jual', 'DPP', 'PPN 12%', 'PPH 1.5%',
    'Nilai Piutang (SAP)', 'NILAI PIUTANG (TAGIHAN)',
    'Tagihan WAPU (DPP-PPH)', 'Tagihan WAPU (DPP+PPN-PPH)', 'Harga per ton',
)
PRE_REFERENCE_HEADERS = tuple(header for header in HEADERS if header != 'No Referensi')
PREVIOUS_HEADERS = tuple(header for header in PRE_REFERENCE_HEADERS if header != 'WAPU/NON WAPU')
PREVIOUS_COMBINED_HEADERS = ('No', 'GROUP / NAME CUSTOMER / PROJECT', *PRE_REFERENCE_HEADERS[5:])
LEGACY_HEADERS = ('No', *PRE_REFERENCE_HEADERS[5:])
FIELD_LABELS = {field: HEADERS[index + 1] for index, field in enumerate(TEXT_FIELDS)}
FIELD_LABELS.update(dict(zip(NUMERIC_FIELDS, (
    HEADERS[1 + len(TEXT_FIELDS)], HEADERS[2 + len(TEXT_FIELDS)],
    HEADERS[3 + len(TEXT_FIELDS)], HEADERS[-1]))))


def init_invoice_tables(db):
    db.execute('''CREATE TABLE IF NOT EXISTS invoice_sheet (
        id INTEGER PRIMARY KEY CHECK(id=1), revision INTEGER NOT NULL DEFAULT 1)''')
    db.execute('INSERT OR IGNORE INTO invoice_sheet(id,revision) VALUES(1,1)')
    db.execute('''CREATE TABLE IF NOT EXISTS invoice_rows (
        id INTEGER PRIMARY KEY AUTOINCREMENT, position INTEGER NOT NULL,
        values_json TEXT NOT NULL)''')
    db.execute('''CREATE TABLE IF NOT EXISTS invoice_balance_sheet (
        id INTEGER PRIMARY KEY CHECK(id=1), revision INTEGER NOT NULL DEFAULT 1)''')
    db.execute('INSERT OR IGNORE INTO invoice_balance_sheet(id,revision) VALUES(1,1)')
    db.execute('''CREATE TABLE IF NOT EXISTS invoice_sheet_wika (
        id INTEGER PRIMARY KEY CHECK(id=1), revision INTEGER NOT NULL DEFAULT 1)''')
    db.execute('INSERT OR IGNORE INTO invoice_sheet_wika(id,revision) VALUES(1,1)')
    db.execute('''CREATE TABLE IF NOT EXISTS invoice_rows_wika (
        id INTEGER PRIMARY KEY AUTOINCREMENT, position INTEGER NOT NULL,
        values_json TEXT NOT NULL)''')


def invoice_workspace(value):
    if value not in WORKSPACE_TABLES:
        raise ValueError('Ruang kerja tagihan tidak valid.')
    return value


def parse_number(value, label='Angka', maximum=MAX_AMOUNT):
    """Accept canonical decimals and Indonesian grouped comma decimals."""
    if value is None or value == '':
        return None
    if isinstance(value, bool) or not isinstance(value, (str, int, float, Decimal)):
        raise ValueError(f'{label} harus berupa angka.')
    if isinstance(value, float) and not math.isfinite(value):
        raise ValueError(f'{label} harus berupa angka hingga.')
    raw = str(value).strip()
    if not raw:
        return None
    if len(raw) > 80:
        raise ValueError(f'{label} terlalu panjang.')
    if isinstance(value, str):
        if ',' in raw:
            if not re.fullmatch(r'(?:\d+|\d{1,3}(?:\.\d{3})+),\d+', raw):
                raise ValueError(f'Format {label} tidak valid. Contoh: 1.234,56 atau 1234.56.')
            raw = raw.replace('.', '').replace(',', '.')
        elif raw.count('.') > 1:
            if not re.fullmatch(r'\d{1,3}(?:\.\d{3})+', raw):
                raise ValueError(f'Format {label} tidak valid.')
            raw = raw.replace('.', '')
        elif not re.fullmatch(r'\d+(?:\.\d+)?', raw):
            raise ValueError(f'{label} harus berupa angka positif atau nol, tanpa simbol mata uang.')
    try:
        number = Decimal(raw)
    except InvalidOperation as error:
        raise ValueError(f'{label} harus berupa angka.') from error
    if not number.is_finite() or number < 0 or number > maximum:
        raise ValueError(f'{label} harus antara 0 dan {maximum:,.0f}.')
    with localcontext() as context:
        context.prec = 60
        if number != number.quantize(SIX_PLACES):
            raise ValueError(f'{label} maksimal 6 angka di belakang desimal.')
    return number


def canonical(number):
    if number is None:
        return ''
    return format(number, 'f').rstrip('0').rstrip('.') if '.' in format(number, 'f') else format(number, 'f')


def money(number):
    exact = Fraction(number)
    cents, remainder = divmod(abs(exact.numerator) * 100, exact.denominator)
    if remainder * 2 >= exact.denominator:
        cents += 1
    sign = '-' if exact < 0 and cents else ''
    return f'{sign}{cents // 100}.{cents % 100:02d}'


def normalize_wapu_status(value):
    normalized = ' '.join(str(value if value is not None else '').upper().replace('-', ' ').split())
    aliases = {'': '', '1': 'WAPU', 'WAPU': 'WAPU', 'WAPU 1': 'WAPU',
               '0': 'NON WAPU', 'NONWAPU': 'NON WAPU', 'NON WAPU': 'NON WAPU',
               'NONWAPU 0': 'NON WAPU', 'NON WAPU 0': 'NON WAPU'}
    if normalized not in aliases:
        raise ValueError('WAPU/NON WAPU harus WAPU - 1 atau NONWAPU - 0.')
    return aliases[normalized]


def wapu_status_label(value):
    return {'WAPU': 'WAPU - 1', 'NON WAPU': 'NONWAPU - 0', '': ''}[normalize_wapu_status(value)]


def normalize_values(values, row_number, defer_pricing=False):
    if not isinstance(values, dict):
        raise ValueError(f'Baris {row_number}: isi sel tidak valid.')
    result = {}
    for field in TEXT_FIELDS:
        value = values.get(field, '')
        if value is None:
            value = ''
        if not isinstance(value, (str, int, float)) or isinstance(value, bool):
            raise ValueError(f'Baris {row_number}, {FIELD_LABELS[field]} harus berupa teks.')
        if isinstance(value, float) and not math.isfinite(value):
            raise ValueError(f'Baris {row_number}, {FIELD_LABELS[field]} tidak valid.')
        value = str(value).strip()
        if field == 'no_referensi':
            value = '\n'.join(part.strip() for part in re.split(r'[\t\r\n]+', value) if part.strip())
        if field == 'wapu_status':
            try:
                value = normalize_wapu_status(value)
            except ValueError as error:
                raise ValueError(f'Baris {row_number}, {error}') from error
        maximum = 20000 if field == 'no_referensi' else 500
        if len(value) > maximum or re.search(r'[\x00-\x08\x0b\x0c\x0e-\x1f]', value):
            raise ValueError(f'Baris {row_number}, {FIELD_LABELS[field]} maksimal {maximum} karakter tanpa karakter kontrol.')
        result[field] = value
    for field in NUMERIC_FIELDS:
        if field == 'sisa_quantity':
            result[field] = ''  # The remaining PO volume is always derived.
            continue
        if defer_pricing and field in ('harga_jual', 'harga_per_ton'):
            # Resolve the authoritative PO inside the write transaction first.
            # Even malformed client prices must not affect a matched invoice.
            result[field] = values.get(field, '')
            continue
        result[field] = canonical(parse_number(values.get(field, ''), f'Baris {row_number}, {FIELD_LABELS[field]}'))
    allocations = values.get(PO_ALLOCATION_FIELD)
    if allocations not in (None, ''):
        if not isinstance(allocations, list) or not allocations:
            raise ValueError(f'Baris {row_number}: rincian PO tidak valid.')
        normalized_allocations, seen, total = [], set(), Decimal(0)
        for allocation in allocations:
            if not isinstance(allocation, dict):
                raise ValueError(f'Baris {row_number}: rincian PO tidak valid.')
            number = str(allocation.get('number', '')).strip()
            key = normalize_po(number)
            quantity = canonical(parse_number(allocation.get('quantity', ''),
                                              f'Baris {row_number}, Quantity PO'))
            if not key or not quantity or key in seen:
                raise ValueError(f'Baris {row_number}: nomor dan Quantity setiap PO harus unik dan terisi.')
            seen.add(key)
            total += Decimal(quantity)
            normalized_allocations.append({'number': number, 'quantity': quantity})
        if total != Decimal(result['quantity'] or '0'):
            raise ValueError(f'Baris {row_number}: total Quantity rincian PO harus sama dengan Quantity tagihan.')
        result['spb'] = ', '.join(item['number'] for item in normalized_allocations)
        result[PO_ALLOCATION_FIELD] = normalized_allocations
    if not defer_pricing:
        calculate(result)  # Reject an excessive quantity x price before persisting any row.
    return result


def calculated_from_sale(values, sale):
    if sale > MAX_AMOUNT:
        raise ValueError('Harga Jual melebihi batas 1.000.000.000.000.000.')
    exact_sale = Fraction(sale)
    pph_factor = 0 if normalize_wapu_status(values.get('wapu_status')) == 'NON WAPU' else 9
    factors = (600, 550, 66, pph_factor, 666, 550 - pph_factor,
               666 - pph_factor, 616 - pph_factor)
    return {field: exact_sale * Fraction(factor, 600)
            for field, factor in zip(MONEY_FIELDS, factors)}


def source_pricing(values, group):
    """Apply a matched PO unit price without rounding the calculation source."""
    result = dict(values)
    result['harga_per_ton'] = group['harga_satuan']
    computed = calculate(result)
    result['harga_jual'] = money(computed['harga_jual'])
    return result, computed


def allocation_pricing(values, groups, row_number):
    """Price a combined invoice row from each selected PO allocation."""
    result = dict(values)
    sale = Decimal(0)
    with localcontext() as context:
        context.prec = 60
        for allocation in result.get(PO_ALLOCATION_FIELD, []):
            group = groups.get(normalize_po(allocation['number']))
            if not group or group['pricing_status'] != 'ready':
                raise ValueError(f"Baris {row_number}: Harga Satuan untuk PO {allocation['number']} belum lengkap atau berbeda. Perbaiki di Monitoring PO.")
            sale += Decimal(allocation['quantity']) * Decimal(group['harga_satuan'])
    result['harga_per_ton'] = ''
    result['harga_jual'] = money(sale)
    return result, calculated_from_sale(result, sale)


def resolve_pricing(values, groups, row_number):
    """Validate deferred fields only after the PO source is known under lock."""
    result = dict(values)
    historical_money = result.pop('_import_money', ())
    if result.get(PO_ALLOCATION_FIELD):
        return allocation_pricing(result, groups, row_number)[0]
    group = groups.get(normalize_po(result.get('spb')))
    if group:
        if group['pricing_status'] == 'ready':
            return source_pricing(result, group)[0]
        if Decimal(result['quantity'] or '0') > 0:
            problem = ('berbeda pada beberapa baris' if group['pricing_status'] == 'conflict'
                       else 'belum lengkap')
            raise ValueError(
                f"Baris {row_number}: Harga Satuan untuk PO {group['number']} {problem}. "
                'Perbaiki Harga Satuan di Monitoring PO Direct Selling sebelum menyimpan tagihan.')
        # An unpriced zero-quantity draft has no financial amount yet.
        result['harga_jual'] = result['harga_per_ton'] = ''
        return result
    # Retain the old manual API for historical unmatched rows. The worksheet
    # never edits these prices; matching a PO later replaces them dynamically.
    for field in ('harga_jual', 'harga_per_ton'):
        result[field] = canonical(parse_number(result.get(field, ''),
                                               f'Baris {row_number}, {FIELD_LABELS[field]}'))
    for label, value in historical_money:
        parse_number(value, label, MAX_AMOUNT * 2)
    calculate(result)
    return result


def calculate(values):
    with localcontext() as context:
        context.prec = 60
        quantity = Decimal(values['quantity'] or '0')
        if values['harga_per_ton']:
            sale = quantity * Decimal(values['harga_per_ton'])
        else:
            sale = Decimal(values['harga_jual'] or '0')
        if sale > MAX_AMOUNT:
            raise ValueError('Harga Jual hasil Quantity × Harga per ton melebihi batas 1.000.000.000.000.000.')
        return calculated_from_sale(values, sale)


def soldto_customer_options(db):
    schema = db.execute('SELECT columns_json FROM data_sets WHERE dataset=?',
                        ('soldto_customer',)).fetchone()
    if schema is None:
        return {'group': [], 'name_customer': [], 'project': [], 'soldto': [], 'rows': []}
    columns = json.loads(schema[0])
    group_index = filter_column(columns, ('Group', 'Customer Group', 'Group Name'))
    name_index = filter_column(columns, ('Name 2', 'Name2', 'Name Customer', 'Customer Name',
                                         'Nama Customer', 'Name 1', 'Name1'))
    project_index = filter_column(columns, ('Project', 'Project Name', 'Nama Project', 'Nama Proyek', 'Proyek'))
    soldto_index = filter_column(columns, ('Customer', 'Customer/Soldto', 'Soldto', 'Sold To',
                                           'Customer Number', 'Customer Code', 'Kode Pelanggan', 'KUNNR'))
    result = {'group': [], 'name_customer': [], 'project': [], 'soldto': []}
    seen = {field: set() for field in result}
    source_rows = {}
    for record, in db.execute('SELECT values_json FROM data_items WHERE dataset=? ORDER BY id',
                               ('soldto_customer',)):
        values = json.loads(record)
        source_row = {}
        for field, column_index in zip(result, (group_index, name_index, project_index, soldto_index)):
            raw_value = display(values[column_index]) if column_index is not None and column_index < len(values) else ''
            value = ' '.join(raw_value.replace('\xa0', ' ').split())
            source_row[field] = value
            if value and value not in seen[field]:
                seen[field].add(value)
                result[field].append({'value': value, 'label': value})
        if any(source_row.values()):
            key = tuple(source_row[field].casefold() for field in result)
            source_rows.setdefault(key, source_row)
    result['rows'] = list(source_rows.values())
    return result


def make_state(db, workspace='default'):
    with read_snapshot(db):
        return _make_state(db, invoice_workspace(workspace))


def _make_state(db, workspace='default'):
    # One SELECT keeps the revision and its rows in the same SQLite read snapshot.
    sheet_table, rows_table = WORKSPACE_TABLES[invoice_workspace(workspace)]
    records = db.execute(f'''SELECT sheet.revision, entry.id, entry.values_json
        FROM {sheet_table} AS sheet LEFT JOIN {rows_table} AS entry ON 1=1
        WHERE sheet.id=1 ORDER BY entry.position,entry.id''').fetchall()
    revision = records[0]['revision']
    related = balance_state(db)
    balances = {balance['key']: balance for balance in related['po_balances']}
    rows = []
    referenced = set()
    totals = {'quantity': Decimal(0), 'sisa_quantity': Decimal(0),
              **dict.fromkeys(MONEY_FIELDS, Fraction(0))}
    with localcontext() as context:
        context.prec = 60
        for record in records:
            if record['id'] is None:
                continue
            saved_values = json.loads(record['values_json'])
            old_details = saved_values.pop('soldto_details', '')
            values = {**dict.fromkeys(INPUT_FIELDS, ''), **saved_values}
            if old_details and not any(values[field] for field in ('group', 'name_customer', 'project')):
                parts = str(old_details).split(' | ', 2)
                for field, value in zip(('group', 'name_customer', 'project'), parts):
                    values[field] = value
            allocations = values.get(PO_ALLOCATION_FIELD)
            if isinstance(allocations, list) and allocations:
                allocation_balances = [balances.get(normalize_po(item.get('number')))
                                       for item in allocations if isinstance(item, dict)]
                matched = len(allocation_balances) == len(allocations) and all(allocation_balances)
                values['sisa_quantity'] = (canonical(sum((Decimal(balance['sisa_po'])
                    for balance in allocation_balances), Decimal(0))) if matched else '')
                pricing_status = ('ready' if matched and all(balance['pricing_status'] == 'ready'
                                  for balance in allocation_balances) else 'unmatched')
                if pricing_status == 'ready':
                    values, computed = allocation_pricing(values, balances, record['id'])
                elif matched:
                    values['harga_jual'] = values['harga_per_ton'] = ''
                    computed = dict.fromkeys(MONEY_FIELDS, Fraction(0))
                else:
                    computed = calculate(values)
                allocation_keys = [normalize_po(item.get('number')) for item in allocations
                                   if isinstance(item, dict)]
            else:
                key = normalize_po(values.get('spb'))
                balance = balances.get(key)
                values['sisa_quantity'] = balance['sisa_po'] if balance else ''
                pricing_status = (balance['pricing_status'] if balance else
                                  'unmatched' if key else 'missing')
                if pricing_status == 'ready':
                    values, computed = source_pricing(values, balance)
                elif balance:
                    values['harga_jual'] = values['harga_per_ton'] = ''
                    computed = dict.fromkeys(MONEY_FIELDS, Fraction(0))
                else:
                    computed = calculate(values)
                allocation_keys = [key] if balance else []
            rows.append({'id': record['id'], 'values': values,
                         'po_status': 'matched' if balance else 'unmatched' if key else 'missing',
                         'pricing_status': pricing_status,
                         'computed': {field: money(value) for field, value in computed.items()}})
            totals['quantity'] += Decimal(values['quantity'] or '0')
            for allocation_key in allocation_keys:
                if allocation_key not in referenced and allocation_key in balances:
                    totals['sisa_quantity'] += Decimal(balances[allocation_key]['sisa_po'])
                    referenced.add(allocation_key)
            for field, value in computed.items():
                totals[field] += value
    return {'revision': revision, 'po_revision': related['po_revision'],
            'po_balances': related['po_balances'], 'rows': rows,
            'soldto_options': soldto_customer_options(db),
            'totals': {field: canonical(value) if field in ('quantity', 'sisa_quantity') else money(value)
                       for field, value in totals.items()}}


def parse_revision(value):
    if not isinstance(value, str) or not re.fullmatch(r'\d{1,12}', value):
        raise ValueError('Versi data tidak valid. Muat ulang data sebelum menyimpan.')
    return int(value)


def header_key(value):
    return re.sub(r'[^a-z0-9]', '', str(value).casefold())


def import_rows(payload, filename, defer_pricing=False):
    headers, source_rows, _ = read_excel(payload, filename, max_cell_length=20000)
    normalized = [header_key(header) for header in headers]
    expected = [header_key(header) for header in HEADERS]
    aliases = {
        'noreferensi': ('nomorreferensi', 'reference', 'referensi'),
        'nokwitansiinvoice': ('nomorkwitansiinvoice', 'nokwitansiinvoce', 'invoice'),
        'nomorsuratnpo': ('nomorsuratpo', 'nomersuratnpo'),
        'name2': ('namecustomer',),
        'quantityton': ('quantity',), 'sisaquantityton': ('sisaquantity',),
        'ppn12': ('ppn',), 'pph15': ('pph',), 'nilaipiutangsap': ('nilaipiutang',),
    }
    replacements = {alias: key for key, names in aliases.items() for alias in names}
    normalized = [replacements.get(key, key) for key in normalized]
    if 'nilaipiutangtagihan' not in normalized:
        normalized = ['nilaipiutangtagihan' if key == 'tagihanwapudppppnpph' else key
                      for key in normalized]
    combined_expected = [header_key(header) for header in PREVIOUS_COMBINED_HEADERS]
    legacy_expected = [header_key(header) for header in LEGACY_HEADERS]
    accepted_headers = {tuple(layout) for headerset in (expected, [header_key(header) for header in PREVIOUS_HEADERS], combined_expected, legacy_expected)
                        for layout in (headerset, headerset[:-1], headerset[1:], headerset[1:-1])}
    accepted_headers.update(tuple(key for key in layout if key != 'tagihanwapudppppnpph')
                            for layout in list(accepted_headers))
    accepted_headers.update(tuple(key for key in layout if key != 'noreferensi')
                            for layout in list(accepted_headers))
    # Earlier exports put Tagihan WAPU before Nilai Piutang (Tagihan).
    for layout in list(accepted_headers):
        if 'tagihanwapudpppph' in layout and 'nilaipiutangtagihan' in layout:
            previous = list(layout)
            left, right = previous.index('tagihanwapudpppph'), previous.index('nilaipiutangtagihan')
            previous[left], previous[right] = previous[right], previous[left]
            accepted_headers.add(tuple(previous))
    if tuple(normalized) not in accepted_headers:
        raise ValueError('Header Excel tidak sesuai. Gunakan Template Excel dengan urutan kolom yang sama; kolom No dan Harga per ton boleh dihilangkan.')
    positions = {key: index for index, key in enumerate(normalized)}
    field_headers = {field: expected[index + 1] for index, field in enumerate(TEXT_FIELDS)}
    numeric_start = 1 + len(TEXT_FIELDS)
    field_headers.update({
        'quantity': expected[numeric_start],
        'sisa_quantity': expected[numeric_start + 1],
        'harga_jual': expected[numeric_start + 2],
        'harga_per_ton': expected[-1],
    })
    imported_money_headers = expected[numeric_start + 3:-1]
    result = []
    for index, row in enumerate(source_rows, 2):
        if header_key(row[0]) in ('total', 'jumlah', 'grandtotal'):
            continue
        values = {field: row[positions[key]] if key in positions else ''
                  for field, key in field_headers.items()}
        combined_key = header_key('GROUP / NAME CUSTOMER / PROJECT')
        if combined_key in positions:
            for field, value in zip(('group', 'name_customer', 'project'),
                                    str(row[positions[combined_key]] or '').split(' | ', 2)):
                values[field] = value
        historical_money = []
        # Matched rows ignore all financial input, including legacy computed
        # columns. Defer unmatched validation until the transaction resolves PO.
        for key in imported_money_headers:
            if key in positions:
                label = f'Baris Excel {index}, {HEADERS[expected.index(key)]}'
                if defer_pricing:
                    historical_money.append((label, row[positions[key]]))
                else:
                    parse_number(row[positions[key]], label, MAX_AMOUNT * 2)
        normalized_values = normalize_values(values, index, defer_pricing=defer_pricing)
        if any(normalized_values.values()):
            if defer_pricing:
                normalized_values['_import_money'] = historical_money
            result.append(normalized_values)
        if len(result) > MAX_ROWS:
            raise ValueError('Maksimal 500 baris tagihan. Pecah file menjadi beberapa bagian.')
    if not result:
        raise ValueError('Excel belum berisi baris tagihan. Isi minimal satu baris data.')
    return result


def create_workbook(state, template=False):
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = 'Data Tagihan'
    sheet.append(HEADERS)
    sheet.freeze_panes = 'N2'
    sheet.row_dimensions[1].height = 48
    sheet.sheet_view.zoomScale = 85
    border = Border(bottom=Side(style='thin', color='C7D9D3'))
    for index, title in enumerate(HEADERS, 1):
        cell = sheet.cell(1, index)
        cell.data_type = 's'
        cell.fill = PatternFill('solid', fgColor='155E50')
        cell.font = Font(bold=True, color='FFFFFF')
        cell.alignment = Alignment(horizontal='center', vertical='center', wrap_text=True)
        sheet.column_dimensions[get_column_letter(index)].width = (
        7 if index == 1 else 32 if title == 'No Referensi' else 24 if index in (2, 3, 4) else 38 if index in (6, 9, 10) else 19)
    reference_column = HEADERS.index('No Referensi') + 1
    sheet.cell(1, reference_column).comment = Comment('Satu nomor per baris. Tempel daftar nomor sebagai teks agar nol di depan tetap utuh.', 'SIG')
    hints = {
        12: 'Quantity tagihan dalam ton.',
        13: 'Otomatis: Volume PO dikurangi total Quantity tagihan untuk Nomor SPB/PO yang sama. Nilai unggahan diabaikan.',
        14: 'Otomatis: Quantity dikali Harga Satuan dari Monitoring PO Direct Selling, berdasarkan Nomor SPB/PO.',
        15: 'DPP = Harga Jual dikali 11 / 12.', 16: 'PPN = DPP dikali 12%.',
        17: 'PPH = 0 untuk NONWAPU - 0; Harga Jual dikali 1,5% untuk WAPU - 1. Status kosong mengikuti perhitungan lama.', 18: 'Nilai Piutang = Harga Jual + PPN.',
        19: 'Nilai Piutang (Tagihan) = Nilai Piutang (SAP) - PPH 1,5%.', 20: 'Tagihan WAPU = DPP - PPH.',
        21: 'Tagihan WAPU = DPP + PPN - PPH.',
        22: 'Otomatis dari Harga Satuan di Monitoring PO Direct Selling, berdasarkan Nomor SPB/PO.',
    }
    for column, hint in hints.items():
        sheet.cell(1, column + 2).comment = Comment(hint, 'SIG')
    for record_index, record in enumerate(state['rows'] if not template else [], 1):
        values, computed = record['values'], record['computed']
        row = [record_index, *(wapu_status_label(values.get(field, '')) if field == 'wapu_status'
                              else values[field] for field in TEXT_FIELDS)]
        row.extend(excel_number(Decimal(values[field])) if values[field] else None for field in ('quantity', 'sisa_quantity'))
        # Matched money always comes from the current PO source, including when
        # an old stored manual sale differs. Legacy unmatched values survive.
        sale_source = (Decimal(computed['harga_jual']) if record.get('po_status') == 'matched' or values['harga_per_ton']
                       else Decimal(values['harga_jual'] or '0'))
        row.extend(excel_number(sale_source if field == 'harga_jual'
                                else Decimal(computed[field])) for field in DISPLAY_MONEY_FIELDS)
        row.append(excel_number(Decimal(values['harga_per_ton'])) if values['harga_per_ton'] else None)
        sheet.append(row)
        for column in range(2, 2 + len(TEXT_FIELDS)):
            sheet.cell(record_index + 1, column).data_type = 's'
    data_end = max(2, len(state['rows']) + 1) if not template else 101
    status_choices = DataValidation(type='list', formula1='"WAPU - 1,NONWAPU - 0"', allow_blank=True)
    status_choices.showErrorMessage = True
    status_choices.error = 'Pilih WAPU - 1 atau NONWAPU - 0.'
    sheet.add_data_validation(status_choices)
    status_choices.add(f'E2:E{data_end}')
    text_end = 1 + len(TEXT_FIELDS)
    numeric_columns = (text_end + 1, text_end + 2, len(HEADERS))
    for row in sheet.iter_rows(min_row=2, max_row=data_end, max_col=len(HEADERS)):
        for cell in row:
            cell.border = border
            cell.alignment = Alignment(vertical='top', wrap_text=cell.column == reference_column)
            cell.number_format = ('@' if 2 <= cell.column <= text_end else
                                  '#,##0.######' if cell.column in numeric_columns else '#,##0.00')
            if cell.column >= 10:
                cell.fill = PatternFill('solid', fgColor='F0F6F3')
    sheet.auto_filter.ref = f'A1:{get_column_letter(len(HEADERS))}{data_end}'
    if not template and state['rows']:
        totals = state['totals']
        total_row = ['TOTAL', *([None] * len(TEXT_FIELDS)), excel_number(Decimal(totals['quantity'])), excel_number(Decimal(totals['sisa_quantity']))]
        total_row.extend(excel_number(Decimal(totals[field])) for field in DISPLAY_MONEY_FIELDS)
        sheet.append(total_row)
        for cell in sheet[sheet.max_row]:
            cell.font = Font(bold=True, color='155E50')
            cell.fill = PatternFill('solid', fgColor='E1EEE8')
            cell.number_format = ('#,##0.######' if cell.column in (text_end + 1, text_end + 2)
                                  else '#,##0.00')
    help_sheet = workbook.create_sheet('Petunjuk')
    for line in (
        ('Input', 'Isi nomor dan kode sebagai teks supaya nol di depan tetap utuh.'),
        ('Angka', 'Isi Quantity tanpa simbol mata uang, maksimal 6 angka desimal. Harga per ton diambil otomatis dari Monitoring PO Direct Selling.'),
        ('Group / Name 2 / Project', 'Pilih nilai masing-masing kolom dari Data Soldto Customer atau ketik manual.'),
        ('Harga Jual', hints[14]),
        ('Harga per ton', hints[22]),
        ('Perhitungan', 'DPP, PPN, PPH, Nilai Piutang, dan Tagihan WAPU dihitung ulang oleh aplikasi sesuai rumus header.'),
        ('Sisa Quantity', hints[13]),
        ('Rumus Excel', 'Unggah nilai saja: salin rumus lalu gunakan Paste Values. Ekspor aplikasi sudah berupa nilai.'),
        ('Import', 'Upload menambahkan data, maksimal 500 baris total. Upload ulang dapat menambahkan duplikat.'),
        ('Total', 'Total dijumlahkan dari hasil hitung sebelum pembulatan setiap baris.'),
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


def excel_number(value):
    """Use numeric cells normally; preserve inputs beyond Excel's 15-digit precision as text."""
    if len(value.normalize().as_tuple().digits) > 15:
        return canonical(value)
    return float(value)


class InvoiceItems:
    def __init__(self, app, get_db):
        self.get_db = get_db
        for path, endpoint, view, methods in (
            ('/invoices/data', 'invoice_data', self.data, ['GET']),
            ('/invoices/save', 'invoice_save', self.save, ['POST']),
            ('/invoices/import', 'invoice_import', self.upload, ['POST']),
            ('/invoices/download.xlsx', 'invoice_excel', self.excel, ['GET']),
            ('/invoices/template.xlsx', 'invoice_template', self.template, ['GET']),
        ):
            app.add_url_rule(path, endpoint, view, methods=methods)

    def data(self):
        try:
            return make_state(self.get_db(), invoice_workspace(request.args.get('workspace', 'default')))
        except ValueError as error:
            return {'error': str(error)}, 400

    def _write(self, revision, incoming, append=False, po_revision=None, workspace='default'):
        workspace = invoice_workspace(workspace)
        sheet_table, rows_table = WORKSPACE_TABLES[workspace]
        db = self.get_db()
        try:
            db.execute('BEGIN IMMEDIATE')
            current = db.execute(f'SELECT revision FROM {sheet_table} WHERE id=1').fetchone()[0]
            if current != revision:
                db.rollback()
                return {'error': 'Data telah berubah di tab atau pengguna lain. Muat ulang data sebelum menyimpan; perubahan lokal masih ada.'}, 409
            current_po = db.execute('SELECT revision FROM po_ds_sheet WHERE id=1').fetchone()[0]
            if po_revision is not None and current_po != po_revision:
                db.rollback()
                return {'error': 'Data PO telah berubah. Muat ulang data sebelum menyimpan agar Sisa PO dan harga sesuai; perubahan lokal masih ada.'}, 409
            groups = po_groups(sheet_values(db, 'po_ds_rows'))
            if append:
                incoming = [resolve_pricing(values, groups, index)
                            for index, values in enumerate(incoming, 1)]
            else:
                incoming = [{**row, 'values': resolve_pricing(row['values'], groups, index)}
                            for index, row in enumerate(incoming, 1)]
            existing = {row['id'] for row in db.execute(f'SELECT id FROM {rows_table}')}
            current_rows = sheet_values(db, rows_table)
            candidates = current_rows + incoming if append else [row['values'] for row in incoming]
            validate_invoice_capacity(db, candidates, workspace=workspace)
            if append:
                if len(existing) + len(incoming) > MAX_ROWS:
                    raise ValueError('Maksimal 500 baris tagihan total. Hapus baris atau kurangi file yang diunggah.')
                position = db.execute(f'SELECT COALESCE(MAX(position),-1)+1 FROM {rows_table}').fetchone()[0]
                for values in incoming:
                    db.execute(f'INSERT INTO {rows_table}(position,values_json) VALUES(?,?)',
                               (position, json.dumps(values, ensure_ascii=False)))
                    position += 1
            else:
                incoming_ids = {row['id'] for row in incoming if row['id'] is not None}
                if not incoming_ids <= existing:
                    raise ValueError('Ada baris yang sudah tidak tersedia. Muat ulang data sebelum menyimpan.')
                for row_id in existing - incoming_ids:
                    db.execute(f'DELETE FROM {rows_table} WHERE id=?', (row_id,))
                for position, row in enumerate(incoming):
                    encoded = json.dumps(row['values'], ensure_ascii=False)
                    if row['id'] is None:
                        db.execute(f'INSERT INTO {rows_table}(position,values_json) VALUES(?,?)', (position, encoded))
                    else:
                        db.execute(f'UPDATE {rows_table} SET position=?,values_json=? WHERE id=?',
                                   (position, encoded, row['id']))
            db.execute(f'UPDATE {sheet_table} SET revision=revision+1 WHERE id=1')
            db.execute('UPDATE invoice_balance_sheet SET revision=revision+1 WHERE id=1')
            result = make_state(db, workspace)
            db.commit()
            return result
        except Exception:
            db.rollback()
            raise

    def save(self):
        try:
            workspace = invoice_workspace(request.form.get('workspace', 'default'))
            revision = parse_revision(request.form.get('revision'))
            po_revision = (parse_revision(request.form.get('po_revision'))
                           if 'po_revision' in request.form else None)
            raw = request.form.get('rows', '')
            if len(raw) > 5 * 1024 * 1024:
                raise ValueError('Data terlalu besar. Maksimal 500 baris tagihan.')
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
                values = normalize_values(row['values'], index, defer_pricing=True)
                if row_id is not None or any(values.values()):
                    incoming.append({'id': row_id, 'values': values})
            return self._write(revision, incoming, po_revision=po_revision, workspace=workspace)
        except ValueError as error:
            return {'error': str(error)}, 400

    def upload(self):
        try:
            workspace = invoice_workspace(request.form.get('workspace', 'default'))
            revision = parse_revision(request.form.get('revision'))
            po_revision = (parse_revision(request.form.get('po_revision'))
                           if 'po_revision' in request.form else None)
            upload = request.files.get('excel_file')
            if upload is None or not upload.filename:
                raise ValueError('Pilih file Excel .xlsx atau .xls terlebih dahulu.')
            incoming = import_rows(upload.read(10 * 1024 * 1024 + 1), upload.filename,
                                   defer_pricing=True)
            return self._write(revision, incoming, append=True, po_revision=po_revision, workspace=workspace)
        except ValueError as error:
            return {'error': str(error)}, 400

    def excel(self):
        try:
            workspace = invoice_workspace(request.args.get('workspace', 'default'))
        except ValueError as error:
            return {'error': str(error)}, 400
        return send_file(create_workbook(make_state(self.get_db(), workspace)), as_attachment=True,
                         download_name='data-tagihan-pt-wijaya-karya.xlsx' if workspace == 'wika' else 'data-tagihan.xlsx',
                         mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')

    def template(self):
        try:
            workspace = invoice_workspace(request.args.get('workspace', 'default'))
        except ValueError as error:
            return {'error': str(error)}, 400
        return send_file(create_workbook({'rows': []}, template=True), as_attachment=True,
                         download_name='template-data-tagihan-pt-wijaya-karya.xlsx' if workspace == 'wika' else 'template-data-tagihan.xlsx',
                         mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
