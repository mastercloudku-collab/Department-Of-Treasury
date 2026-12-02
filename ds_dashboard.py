"""Direct Selling summaries from the two imported FBL5N datasets.

Open Item is the stock of outstanding receivables. All Item supplies clearing
activity; neither dataset is added to the other. Monetary arithmetic remains
Decimal until JSON serialization, and currencies are never combined.
"""
import json
import re
import unicodedata
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP, localcontext

from flask import abort, g, request, url_for
from werkzeug.datastructures import MultiDict

from po_balances import read_snapshot


DATASETS = ('fbl5n_open_item', 'fbl5n_all_item')
LABELS = {'fbl5n_open_item': 'FBL5N Open Item', 'fbl5n_all_item': 'FBL5N All Item'}
PAYMENT_TYPES = frozenset({'AB', 'DZ', 'DA'})
UNKNOWN = 'UNKNOWN'
ZERO = Decimal(0)
MAX_TARGET = Decimal('1000000000000000')
ALIASES = {
    'local_amount': ('Amount in Local Currency', 'Amount in loc.curr.', 'Amount in local curr.',
                     'Amt in Loc. Cur.', 'Local Amount', 'LC Amount', 'Nilai Mata Uang Lokal',
                     'Jumlah Mata Uang Lokal', 'Nominal Lokal', 'DMBTR'),
    'local_currency': ('Local Currency', 'Local Crcy', 'Local Curr.', 'LC Currency',
                       'Mata Uang Lokal', 'HWAER'),
    'document_amount': ('Amount in Document Currency', 'Amount in doc. curr.',
                        'Amt in Doc. Cur.', 'Document Amount', 'Nilai Mata Uang Dokumen',
                        'Jumlah Mata Uang Dokumen', 'WRBTR'),
    'document_currency': ('Document Currency', 'Document Crcy', 'Doc. Currency',
                          'Mata Uang Dokumen', 'Currency', 'Crcy', 'WAERS'),
    'amount': ('Nominal', 'Amount', 'Jumlah', 'Nilai', 'Nilai Piutang', 'Saldo', 'Balance'),
    'currency': ('Currency', 'Mata Uang', 'Crcy', 'Document Currency', 'WAERS'),
    'customer': ('Customer', 'Customer Number', 'Customer Code', 'Kode Pelanggan',
                 'Nomor Pelanggan', 'Pelanggan', 'Sold To', 'Soldto', 'KUNNR'),
    'customer_name': ('Customer Name', 'Name 1', 'Name1', 'Nama Pelanggan', 'Nama Customer',
                      'Nama', 'NAME1'),
    'document_number': ('Document Number', 'Nomor Dokumen', 'No Dokumen', 'No. Dokumen',
                        'Accounting Document', 'BELNR'),
    'posting_date': ('Posting Date', 'Tanggal Posting', 'Tanggal Pembukuan', 'BUDAT', 'Tanggal'),
    'extraction_date': ('Tanggal Penarikan SAP',),
    'document_type': ('Document Type', 'Doc Type', 'Jenis Dokumen', 'BLART'),
    'due_date': ('Net Due Date', 'Net due date', 'Due Date', 'Baseline Payment Date',
                 'Baseline Payment Dte', 'Tanggal Jatuh Tempo', 'Jatuh Tempo',
                 'Tanggal Jatuh', 'FAEDT'),
    'arrears': ('Arrears', 'Arrears after net due date', 'Days in Arrears', 'Arrears Days'),
    'clearing_date': ('Clearing Date', 'Tanggal Clearing', 'Tanggal Pelunasan',
                      'Tanggal Kliring', 'AUGDT'),
    'clearing_document': ('Clearing Document', 'Clearing Doc.', 'Clearing Doc',
                          'Dokumen Clearing', 'Nomor Dokumen Clearing', 'AUGBL'),
    'status': ('Status', 'Clearing Status', 'Status Pelunasan', 'Status Pembayaran', 'Item Status'),
}
AGING = (('current', 'CURRENT'), ('1_45', '1 - 45'), ('46_135', '46 - 135'),
         ('136_365', '136 - 365'), ('over_365', '>365'), ('unknown', 'Jatuh tempo tidak tersedia'))
CLEARED_STATUSES = {'cleared', 'clear', 'lunas', 'sudah lunas', 'sudah clearing', 'closed',
                    'paid', 'settled', 'terbayar', 'selesai', 'c', 'sudah kliring'}
OPEN_STATUSES = {'open', 'open item', 'outstanding', 'belum lunas', 'belum clearing',
                 'unpaid', 'terbuka', 'o', 'belum dibayar'}


def init_ds_dashboard_tables(db):
    db.execute('''CREATE TABLE IF NOT EXISTS ds_targets (
        period VARCHAR(7) NOT NULL, currency VARCHAR(16) NOT NULL,
        amount TEXT, revision INTEGER NOT NULL DEFAULT 1,
        PRIMARY KEY(period,currency))''')


def _normalized(value):
    value = unicodedata.normalize('NFKC', str(value or '')).casefold()
    return re.sub(r'[^a-z0-9]', '', value)


def _text(value):
    return '' if value is None else str(value).strip()


def _index(columns, aliases):
    lookup = {_normalized(column): index for index, column in enumerate(columns)}
    return next((lookup[_normalized(alias)] for alias in aliases if _normalized(alias) in lookup), None)


def _cell(values, index):
    if index is None:
        return None
    if isinstance(values, list) and index < len(values):
        return values[index]
    return None


def parse_amount(value):
    """Read JSON numbers, decimal text, or Indonesian formatted amounts.

    Numeric JSON preserves its decimal spelling. Text uses comma as its decimal
    separator and accepts grouped dots, spaces, trailing minus, and parentheses.
    A lone dot followed by one or two digits is accepted as a decimal separator.
    Invalid and empty cells return None rather than inventing a zero amount.
    """
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float, Decimal)):
        raw = str(value)
    else:
        raw = unicodedata.normalize('NFKC', str(value)).strip()
        if not raw:
            return None
        raw = re.sub(r'^(?:Rp\.?|IDR)\s*', '', raw, flags=re.I)
        negative = False
        if raw.startswith('(') and raw.endswith(')'):
            negative, raw = True, raw[1:-1].strip()
        if raw.endswith('-'):
            if negative:
                return None
            negative, raw = True, raw[:-1].strip()
        raw = re.sub(r'\s+', '', raw)
        if not raw or (negative and raw.startswith(('-', '+'))):
            return None
        if ',' in raw and '.' in raw:
            if raw.rfind(',') > raw.rfind('.'):
                if not re.fullmatch(r'[+-]?\d{1,3}(?:\.\d{3})+,\d+', raw):
                    return None
                raw = raw.replace('.', '').replace(',', '.')
            else:
                if not re.fullmatch(r'[+-]?\d{1,3}(?:,\d{3})+\.\d+', raw):
                    return None
                raw = raw.replace(',', '')
        elif ',' in raw:
            if not re.fullmatch(r'[+-]?\d+,\d+', raw):
                return None
            raw = raw.replace(',', '.')
        elif re.fullmatch(r'[+-]?\d{1,3}(?:\.\d{3})+', raw):
            raw = raw.replace('.', '')
        if negative:
            raw = '-' + raw
    if len(raw) > 100 or not re.fullmatch(r'[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?', raw):
        return None
    try:
        amount = Decimal(raw)
    except InvalidOperation:
        return None
    if not amount.is_finite() or abs(amount) > Decimal('1e30') or amount.as_tuple().exponent < -12:
        return None
    return amount


def _money(amount):
    if amount is None:
        return None
    rounded = amount.quantize(Decimal('.01'), rounding=ROUND_HALF_UP)
    if not rounded:
        rounded = abs(rounded)
    return format(rounded, '.2f')


def _date(value):
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    raw = _text(value)
    if not raw:
        return None
    if re.match(r'^\d{4}-\d\d-\d\d(?:[T ]|$)', raw):
        try:
            return date.fromisoformat(raw[:10])
        except ValueError:
            return None
    for fmt in ('%d.%m.%Y', '%d/%m/%Y', '%d-%m-%Y', '%Y/%m/%d', '%Y%m%d'):
        try:
            return datetime.strptime(raw, fmt).date()
        except ValueError:
            continue
    return None


def _currency(value):
    currency = unicodedata.normalize('NFKC', _text(value)).upper()
    if currency in ('RP', 'RP.', 'RUPIAH'):
        return 'IDR'
    return currency or UNKNOWN


def _cleared(status, document):
    raw_status = re.sub(r'\s+', ' ', _text(status).casefold())
    raw_document = _text(document)
    has_document = bool(raw_document and raw_document not in ('0', '0000000000', '-', '—'))
    recognized = raw_status in CLEARED_STATUSES or raw_status in OPEN_STATUSES
    # A real clearing document is direct evidence, even if a stale status says Open.
    if has_document or raw_status in CLEARED_STATUSES:
        return 'cleared', has_document and raw_status in OPEN_STATUSES
    return ('open' if raw_status in OPEN_STATUSES else 'unknown'), not recognized and bool(raw_status)


def _source(db, dataset):
    layout = db.execute('SELECT columns_json,revision FROM data_sets WHERE dataset=?', (dataset,)).fetchone()
    columns = json.loads(layout[0]) if layout else []
    records = [(row[0], json.loads(row[1])) for row in db.execute(
        'SELECT id,values_json FROM data_items WHERE dataset=? ORDER BY id', (dataset,))]
    indexes = {key: _index(columns, aliases) for key, aliases in ALIASES.items()}
    candidates = [(basis, indexes[amount_key], indexes[currency_key]) for basis, amount_key, currency_key in (
        ('local', 'local_amount', 'local_currency'),
        ('document', 'document_amount', 'document_currency'),
        ('generic', 'amount', 'currency')) if indexes[amount_key] is not None]
    # Prefer a usable amount/currency pair. A local amount without a local unit
    # cannot override a document amount with its explicit document currency.
    selected = next((item for item in candidates if item[2] is not None and any(
        parse_amount(_cell(values, item[1])) is not None for _, values in records)), None)
    if selected is None:
        selected = next((item for item in candidates if any(
            parse_amount(_cell(values, item[1])) is not None for _, values in records)), None)
    if selected is None:
        selected = next((item for item in candidates if item[2] is not None), candidates[0] if candidates else None)
    basis, amount_index, currency_index = selected or ('unavailable', None, None)
    quality = {key: 0 for key in ('invalid_amount', 'missing_amount', 'missing_currency',
                                  'invalid_due_date', 'missing_due_date', 'invalid_clearing_date',
                                  'missing_clearing_date', 'status_conflict', 'unclassified_status',
                                  'invalid_extraction_date', 'missing_extraction_date')}
    parsed = []
    for item_id, values in records:
        raw_amount = _cell(values, amount_index)
        amount = parse_amount(raw_amount)
        if amount is None:
            quality['missing_amount' if not _text(raw_amount) else 'invalid_amount'] += 1
        currency = _currency(_cell(values, currency_index))
        if currency == UNKNOWN:
            quality['missing_currency'] += 1
        due_raw, clearing_raw = _cell(values, indexes['due_date']), _cell(values, indexes['clearing_date'])
        due, clearing = _date(due_raw), _date(clearing_raw)
        status, _ = _cleared(_cell(values, indexes['status']), _cell(values, indexes['clearing_document']))
        document_type = _text(_cell(values, indexes['document_type'])).upper()
        extraction_raw = _cell(values, indexes['extraction_date'])
        extraction_date = _date(extraction_raw)
        if dataset == DATASETS[0]:
            status = 'open'
            if due is None:
                quality['missing_due_date' if not _text(due_raw) else 'invalid_due_date'] += 1
        elif (indexes['extraction_date'] is not None
              and document_type in PAYMENT_TYPES | {'RV'} and extraction_date is None):
            quality['missing_extraction_date' if not _text(extraction_raw) else 'invalid_extraction_date'] += 1
        issues = []
        if amount is None:
            issues.append('amount')
        if currency == UNKNOWN:
            issues.append('currency')
        if dataset == DATASETS[0] and due is None:
            issues.append('due_date')
        if dataset == DATASETS[1]:
            if (indexes['extraction_date'] is not None
                    and document_type in PAYMENT_TYPES | {'RV'} and extraction_date is None):
                issues.append('extraction_date')
        customer = _text(_cell(values, indexes['customer']))
        name = _text(_cell(values, indexes['customer_name']))
        parsed.append({'dataset': dataset, 'id': item_id, 'customer': customer,
                       'customer_name': name, 'document_number': _text(_cell(values, indexes['document_number'])),
                       'posting_date': _text(_cell(values, indexes['posting_date'])),
                       'extraction_date': extraction_date.isoformat() if extraction_date else '',
                       'document_type': document_type,
                       'due_date': due.isoformat() if due else _text(due_raw),
                       'clearing_date': clearing.isoformat() if clearing else _text(clearing_raw),
                       'status': status, 'currency': currency, '_amount': amount,
                       '_due': due, '_clearing': clearing, '_extraction': extraction_date,
                       '_issues': issues})
    metadata = {'dataset': dataset, 'label': LABELS[dataset], 'rows': len(records),
                'revision': layout[1] if layout else None, 'columns': columns, 'basis': basis,
                'amount_column': columns[amount_index] if amount_index is not None else None,
                'currency_column': columns[currency_index] if currency_index is not None else None,
                'extraction_ready': indexes['extraction_date'] is not None,
                'document_type_ready': indexes['document_type'] is not None,
                'ready': amount_index is not None, 'amount_ready': amount_index is not None,
                'quality': quality}
    return metadata, parsed


def _today():
    return datetime.now(timezone(timedelta(hours=7))).date()


def _parameters(values):
    today = _today()
    period = values.get('period', '') or today.strftime('%Y-%m')
    as_of_text = values.get('as_of', '') or today.isoformat()
    if not re.fullmatch(r'\d{4}-\d\d', period):
        abort(400, description='Periode harus berformat YYYY-MM.')
    try:
        date.fromisoformat(period + '-01')
        as_of = date.fromisoformat(as_of_text)
    except ValueError:
        abort(400, description='Periode atau tanggal acuan tidak valid.')
    try:
        page, page_size = int(values.get('page', '1')), int(values.get('page_size', '50'))
    except ValueError:
        abort(400, description='Nomor halaman tidak valid.')
    if page < 1 or page_size not in (25, 50, 100, 200):
        abort(400, description='Ukuran halaman harus 25, 50, 100, atau 200.')
    source = values.get('source', '')
    if source and source not in DATASETS:
        abort(400, description='Sumber laporan tidak valid.')
    return {'period': period, 'as_of': as_of, 'currency': values.get('currency', ''),
            'group': values.get('group', '').strip()[:150],
            'customer': values.get('customer', '').strip()[:100],
            'customer_movement_year': values.get('customer_movement_year', '').strip()[:4],
            'customer_movement_group': values.get('customer_movement_group', '').strip()[:150],
            'customer_movement_name2s': [value.strip()[:150] for value in values.getlist('customer_movement_name2')[:500]],
            'customer_movement_name2_mode': values.get('customer_movement_name2_mode', 'all'),
            'payment_rank_years': [value.strip()[:4] for value in values.getlist('payment_rank_year')[:100]],
            'payment_rank_year_mode': values.get('payment_rank_year_mode', 'all'),
            'payment_rank_months': [value.strip()[:2] for value in values.getlist('payment_rank_month')[:24]],
            'payment_rank_month_mode': values.get('payment_rank_month_mode', 'all'),
            'payment_rank_groups': [value.strip()[:150] for value in values.getlist('payment_rank_group')[:500]],
            'payment_rank_group_mode': values.get('payment_rank_group_mode', 'all'),
            'payment_rank_name2s': [value.strip()[:150] for value in values.getlist('payment_rank_name2')[:500]],
            'payment_rank_name2_mode': values.get('payment_rank_name2_mode', 'all'),
            'page': page, 'page_size': page_size, 'q': values.get('q', '').strip()[:200], 'source': source}


def _warnings(sources, actionable=False):
    warnings = []
    for source in sources:
        label, quality = source['label'], source['quality']
        def add(message, issue=None):
            warnings.append({'message': message, 'dataset': source['dataset'],
                             'issue': 'dashboard_' + issue if issue else None})
        if not source['amount_ready']:
            add(f'{label}: kolom nominal belum dikenali. Unggah laporan dengan kolom nominal yang sesuai.')
        if source['amount_ready'] and not source['currency_column']:
            add(f'{label}: kolom mata uang tidak tersedia; nominal berada di kelompok Tanpa mata uang.')
        invalid = quality['invalid_amount'] + quality['missing_amount']
        if invalid:
            add(f'{label}: {invalid} baris tanpa nominal valid tidak masuk penjumlahan.', 'amount')
        if quality['missing_currency']:
            add(f'{label}: {quality["missing_currency"]} baris tanpa mata uang dipisahkan dari mata uang lainnya.', 'currency')
        if source['dataset'] == DATASETS[0]:
            missing = quality['invalid_due_date'] + quality['missing_due_date']
            if missing:
                add(f'{label}: {missing} baris tanpa jatuh tempo valid berada di kelompok umur tidak tersedia.', 'due_date')
        else:
            if not source['extraction_ready']:
                add(f'{label}: kolom Tanggal Penarikan SAP belum tersedia; periode transaksi tidak dapat ditentukan.')
            if not source['document_type_ready']:
                add(f'{label}: kolom Document Type belum tersedia; jenis transaksi tidak dapat dipisahkan.')
            missing = quality['invalid_extraction_date'] + quality['missing_extraction_date']
            if missing:
                add(f'{label}: {missing} baris AB/DZ/DA/RV tanpa Tanggal Penarikan SAP valid tidak masuk perhitungan periode.', 'extraction_date')
    return warnings if actionable else [warning['message'] for warning in warnings]


def make_dashboard(db, params):
    """Calculate both source summaries and the saved target in one snapshot."""
    with read_snapshot(db), localcontext() as context:
        context.prec = 60
        sources_and_rows = [_source(db, dataset) for dataset in DATASETS]
        sources = [source for source, _ in sources_and_rows]
        all_rows = [row for _, rows in sources_and_rows for row in rows]
        currency_set = {row['currency'] for row in all_rows}
        currency_set.update(row[0] for row in db.execute('SELECT DISTINCT currency FROM ds_targets'))
        if not currency_set:
            currency_set.add('IDR')
        currency_codes = sorted(currency_set, key=lambda value: (value == UNKNOWN, value))
        requested = params['currency']
        currency = requested.upper() if requested else ('IDR' if 'IDR' in currency_set else currency_codes[0])
        if currency not in currency_set:
            abort(400, description='Mata uang tidak tersedia pada data sumber atau target tersimpan.')
        selected = [row for row in all_rows if row['currency'] == currency]
        open_rows = [row for row in selected if row['dataset'] == DATASETS[0]]
        all_item_rows = [row for row in selected if row['dataset'] == DATASETS[1]]
        valid_open = [row for row in open_rows if row['_amount'] is not None]
        valid_all = [row for row in all_item_rows if row['_amount'] is not None]
        open_ready = sources[0]['amount_ready'] and (not open_rows or bool(valid_open))
        all_ready = sources[1]['amount_ready'] and (not all_item_rows or bool(valid_all))
        positive_open = [row for row in valid_open if row['_amount'] > 0]
        # ALL ITEM period totals follow Document Type and Tanggal Penarikan SAP.
        # Clearing Document, Status, and Clearing Date are optional source fields.
        realization_ready = (all_ready and sources[1]['extraction_ready']
                             and sources[1]['document_type_ready'])
        # Reuse the established SAP extraction-month mapping: RV is Release,
        # while every other document type is Payment with the sign reversed.
        from ds_customer_dashboard import make_customer_dashboard
        mutation = make_customer_dashboard(db, MultiDict([('customer_year', params['period'][:4])]))
        trend = [{'period': row['period'], 'label': row['month'],
                  'release': _money(row['release']) if row['release'] is not None else None,
                  'payment': _money(row['payment']) if row['payment'] is not None else None,
                  'previous_release': _money(row['previous_release']) if row['previous_release'] is not None else None,
                  'previous_payment': _money(row['previous_payment']) if row['previous_payment'] is not None else None}
                 for row in mutation['rows']]
        from ds_customer_dashboard import make_customer_dashboard
        movement_args = [
            ('customer_year', params['customer_movement_year'] or params['period'][:4]),
            ('group', params['customer_movement_group']),
            ('customer_name2_mode', params['customer_movement_name2_mode']),
            ('payment_rank_year_mode', params['payment_rank_year_mode']),
            ('payment_rank_month_mode', params['payment_rank_month_mode']),
            ('payment_rank_group_mode', params['payment_rank_group_mode']),
            ('payment_rank_name2_mode', params['payment_rank_name2_mode']),
            ('currency', currency)]
        movement_args.extend(('customer_name2', value)
                             for value in params['customer_movement_name2s'])
        movement_args.extend(('payment_rank_year', value) for value in params['payment_rank_years'])
        movement_args.extend(('payment_rank_month', value) for value in params['payment_rank_months'])
        movement_args.extend(('payment_rank_group', value) for value in params['payment_rank_groups'])
        movement_args.extend(('payment_rank_name2', value) for value in params['payment_rank_name2s'])
        customer_movement_view = make_customer_dashboard(db, MultiDict(movement_args))
        customer_movement = {
            'year': customer_movement_view['year'],
            'years': customer_movement_view['years'],
            'groups': customer_movement_view['group_options'],
            'group': (customer_movement_view['selected_groups'][0]
                      if customer_movement_view['selected_groups'] else ''),
            'customers': customer_movement_view['name2_options'],
            'name2s': customer_movement_view['selected_name2s'],
            'name2_mode': customer_movement_view['selected_name2_mode'],
            'payments': customer_movement_view['payment_ranking'],
            'releases': customer_movement_view['release_ranking'],
            'payment_rank_years': customer_movement_view['payment_rank_years'],
            'payment_rank_months': customer_movement_view['payment_rank_months'],
            'payment_rank_groups': customer_movement_view['payment_rank_groups'],
            'payment_rank_name2s': customer_movement_view['payment_rank_name2s'],
            'payment_rank_modes': customer_movement_view['payment_rank_modes'],
            'opening': _money(customer_movement_view['opening']),
            'rows': customer_movement_view['chart']['rows'],
            'ready': customer_movement_view['ready'],
        }
        period_payment_rows = [row for row in all_item_rows
                               if row['document_type'] in PAYMENT_TYPES
                               and row['_extraction'] is not None
                               and row['_extraction'].strftime('%Y-%m') == params['period']]
        realized_rows = [row for row in period_payment_rows if row['_amount'] is not None]
        realization = -sum((row['_amount'] for row in realized_rows), ZERO)
        overdue = [row for row in positive_open if row['_due'] is not None and row['_due'] < params['as_of']]
        from aging_all_group import _customer_key, _soldto_lookup
        soldto_lookup = _soldto_lookup(db)

        receivable_totals = {}
        receivable_labels = {}
        rank_modes = customer_movement_view['payment_rank_modes']
        rank_groups = set(customer_movement_view['payment_rank_groups'])
        rank_name2s = set(customer_movement_view['payment_rank_name2s'])
        for row in positive_open:
            mapped = soldto_lookup.get(_customer_key(row['customer']), {})
            group = mapped.get('group') or 'Tanpa Group'
            if rank_modes['group'] == 'selected' and group not in rank_groups:
                continue
            name2 = mapped.get('name2') or row['customer_name'] or row['customer'] or 'Name 2 tidak tersedia'
            normalized_name2 = ' '.join(name2.split()).casefold()
            if rank_modes['name2'] == 'selected' and normalized_name2 not in rank_name2s:
                continue
            receivable_labels.setdefault(normalized_name2, name2)
            receivable_totals[normalized_name2] = receivable_totals.get(normalized_name2, ZERO) + row['_amount']
        receivable_ranking = [
            {'name2': key, 'label': receivable_labels[key], 'open_debit': _money(receivable_totals[key])}
            for key in sorted(receivable_totals,
                              key=lambda item: (-receivable_totals[item], receivable_labels[item].casefold()))
            if receivable_totals[key] > 0]
        receivable_ranking_ready = open_ready
        customer_movement['receivables'] = receivable_ranking
        customer_movement['receivables_ready'] = receivable_ranking_ready

        def customer_group(row):
            mapped = soldto_lookup.get(_customer_key(row['customer']), {})
            return mapped.get('group') or 'Tanpa Group'

        from ds_ar_direct_selling import make_ar_direct_selling
        ytd_rollforward = make_ar_direct_selling(
            db, {'ar_period': params['period'], 'currency': currency})
        group_totals_output = [
            {'group': item['group'],
             'opening': _money(item['opening'])
             if item['opening'] is not None and ytd_rollforward['open_ready'] else None,
             'receivable': _money(item['receivable'])
             if item['receivable'] is not None and ytd_rollforward['open_ready'] else None,
             'payment': _money(item['payment']) if ytd_rollforward['flow_ready'] else None,
             'invoice': _money(item['invoice']) if ytd_rollforward['flow_ready'] else None}
            for item in ytd_rollforward['ytd_group_totals']]

        def customer_identity(row):
            code = _customer_key(row['customer'])
            if code:
                return code
            name = _customer_key(row['customer_name'])
            return f'name:{name}' if name else ''

        group_values = sorted({customer_group(row) for row in open_rows}, key=str.casefold)
        selected_group = params.get('group', '')
        if selected_group not in group_values:
            selected_group = ''
        customer_values = {}
        for row in open_rows:
            customer_key = customer_identity(row)
            if not customer_key or (selected_group and customer_group(row) != selected_group):
                continue
            mapped = soldto_lookup.get(_customer_key(row['customer']), {})
            name = mapped.get('name2') or row['customer_name']
            label = (f'{name} ({row["customer"]})' if name and row['customer'] and name != row['customer']
                     else row['customer'] or name)
            customer_values.setdefault(customer_key, label)
        customer_options = [{'value': key, 'label': label} for key, label in
                            sorted(customer_values.items(), key=lambda item: item[1].casefold())]
        selected_customer = params.get('customer', '')
        if selected_customer not in customer_values:
            selected_customer = ''
        aging_rows = [row for row in open_rows
                      if (not selected_group or customer_group(row) == selected_group)
                      and (not selected_customer or customer_identity(row) == selected_customer)]
        aging_valid_rows = [row for row in aging_rows if row['_amount'] is not None]
        aging_open_ready = sources[0]['amount_ready'] and (not aging_rows or bool(aging_valid_rows))
        aging_positive_open = [row for row in aging_valid_rows if row['_amount'] > 0]
        aging_credit = sum((row['_amount'] for row in aging_valid_rows if row['_amount'] < 0), ZERO)
        metrics = {
            'open_net': _money(sum((row['_amount'] for row in valid_open), ZERO)) if open_ready else None,
            'open_debit': _money(sum((row['_amount'] for row in positive_open), ZERO)) if open_ready else None,
            'open_credit': _money(sum((row['_amount'] for row in valid_open if row['_amount'] < 0), ZERO)) if open_ready else None,
            'overdue_debit': _money(sum((row['_amount'] for row in overdue), ZERO)) if open_ready else None,
            'open_count': len(open_rows), 'all_count': len(all_item_rows),
            'cleared_count': len(period_payment_rows) if realization_ready else None,
            'realization': _money(realization) if realization_ready else None,
            'cleared_debit': _money(realization) if realization_ready else None,
            'realization_count': len(period_payment_rows) if realization_ready else None,
            'target_percent': None,
        }
        aging = {key: {'key': key, 'label': label, '_amount': ZERO, 'count': 0} for key, label in AGING}
        for row in aging_positive_open:
            age = (params['as_of'] - row['_due']).days if row['_due'] is not None else None
            key = ('unknown' if age is None else 'current' if age <= 0 else '1_45' if age <= 45
                   else '46_135' if age <= 135 else '136_365' if age <= 365 else 'over_365')
            aging[key]['_amount'] += row['_amount']
            aging[key]['count'] += 1
        aging_total_amount = sum((bucket['_amount'] for bucket in aging.values()), ZERO)
        aging_total_count = sum(bucket['count'] for bucket in aging.values())
        aging_output = [{'key': 'total', 'label': 'TOTAL', 'count': aging_total_count,
                         'amount': _money(aging_total_amount) if aging_open_ready else None}]
        aging_output.extend({'key': bucket['key'], 'label': bucket['label'], 'count': bucket['count'],
                             'amount': _money(bucket['_amount']) if aging_open_ready else None}
                            for bucket in aging.values())
        customers = {}
        for row in valid_open + realized_rows:
            key = row['customer'] or ('name:' + row['customer_name'] if row['customer_name'] else 'unknown')
            customer = customers.setdefault(key, {'customer': row['customer'], 'customer_name': row['customer_name'],
                                                  'open_net': ZERO, 'open_debit': ZERO,
                                                  'overdue_debit': ZERO, 'realization': ZERO,
                                                  'open_count': 0, 'realization_count': 0})
            if not customer['customer_name'] and row['customer_name']:
                customer['customer_name'] = row['customer_name']
            if row['dataset'] == DATASETS[0]:
                customer['open_net'] += row['_amount']
                customer['open_count'] += 1
                if row['_amount'] > 0:
                    customer['open_debit'] += row['_amount']
                    if row['_due'] is not None and row['_due'] < params['as_of']:
                        customer['overdue_debit'] += row['_amount']
            else:
                customer['realization'] -= row['_amount']
                customer['realization_count'] += 1
        customer_list = sorted(customers.values(), key=lambda row: (-row['open_debit'], -row['realization'], row['customer']))
        q = params['q'].casefold()
        if q:
            customer_list = [row for row in customer_list if q in (row['customer'] + ' ' + row['customer_name']).casefold()]
        customer_output = []
        for customer in customer_list[:10]:
            item = dict(customer)
            for field in ('open_net', 'open_debit', 'overdue_debit', 'realization'):
                item[field] = _money(item[field]) if (realization_ready if field == 'realization' else open_ready) else None
            customer_output.append(item)
        customer_chart_rows = {}
        for field in ('open_debit', 'overdue_debit', 'realization'):
            ranked = sorted(customer_list, key=lambda row: (-row[field], row['customer']))
            for customer in ranked[:10]:
                key = customer['customer'] or ('name:' + customer['customer_name'] if customer['customer_name'] else 'unknown')
                if key in customer_chart_rows:
                    continue
                item = dict(customer)
                for amount_field in ('open_net', 'open_debit', 'overdue_debit', 'realization'):
                    item[amount_field] = _money(item[amount_field]) if (
                        realization_ready if amount_field == 'realization' else open_ready) else None
                customer_chart_rows[key] = item
        saved = db.execute('SELECT amount,revision FROM ds_targets WHERE period=? AND currency=?',
                           (params['period'], currency)).fetchone()
        target_amount = Decimal(saved[0]) if saved and saved[0] is not None else None
        target = {'amount': _money(target_amount), 'revision': saved[1] if saved else 0,
                  'period': params['period'], 'currency': currency}
        if target_amount is not None and target_amount > 0 and realization_ready:
            metrics['target_percent'] = _money(realization / target_amount * 100)
        report_rows = selected
        if params['source']:
            report_rows = [row for row in report_rows if row['dataset'] == params['source']]
        if q:
            report_rows = [row for row in report_rows if q in ' '.join(
                _text(row[field]) for field in ('customer', 'customer_name', 'document_number')).casefold()]
        total = len(report_rows)
        pages = max(1, (total + params['page_size'] - 1) // params['page_size'])
        page = min(params['page'], pages)
        start = (page - 1) * params['page_size']
        serialized_rows = []
        for row in report_rows[start:start + params['page_size']]:
            item = {key: value for key, value in row.items() if not key.startswith('_')}
            item['amount'] = _money(row['_amount'])
            serialized_rows.append(item)
        warning_details = _warnings(sources, actionable=True)
        excluded = len(all_rows) - len(selected)
        if excluded:
            warning_details.append({'message': f'{excluded} baris dalam mata uang lain tidak masuk KPI {currency}. Pilih mata uang untuk melihat kelompok lainnya.',
                                    'action': 'currency'})
        return {'period': params['period'], 'as_of': params['as_of'].isoformat(), 'currency': currency,
                'currencies': [{'code': code, 'label': 'Tanpa mata uang' if code == UNKNOWN else code,
                                'count': sum(row['currency'] == code for row in all_rows)} for code in currency_codes],
                'other_currency_rows': excluded, 'target': target, 'metrics': metrics,
                'aging': aging_output, 'aging_credit': _money(aging_credit) if aging_open_ready else None,
                'aging_filters': {'groups': [{'value': value, 'label': value} for value in group_values],
                                  'customers': customer_options, 'group': selected_group,
                                  'customer': selected_customer},
                'trend': trend, 'group_totals': group_totals_output,
                'group_totals_period': params['period'],
                'group_period_options': ytd_rollforward['periods'],
                'customer_movement': customer_movement,
                'customers': customer_output, 'customer_chart': list(customer_chart_rows.values()),
                'customer_total': len(customer_list), 'sources': sources,
                'warnings': [warning['message'] for warning in warning_details], 'warning_details': warning_details,
                'report': {'rows': serialized_rows, 'total': total, 'page': page,
                           'page_size': params['page_size'], 'pages': pages, 'q': params['q'], 'source': params['source']},
                'notes': [
                    'Piutang terbuka bersumber dari Open Item; item dan clearing bersumber dari All Item. Kedua sumber tidak dijumlahkan bersama.',
                    'Umur piutang dan piutang lewat jatuh tempo hanya memakai debit positif Open Item. Piutang neto tetap memperhitungkan kredit negatif.',
                    'Payment & Clearing adalah nominal AB + DZ + DA dari All Item dengan tanda dibalik, dikelompokkan berdasarkan Tanggal Penarikan SAP. Clearing Document, Status, dan Clearing Date tidak dipakai sebagai acuan periode.',
                    'Target dan persentase pencapaian berlaku untuk seluruh pelanggan pada periode dan mata uang pilihan. Pencarian dan filter sumber hanya membatasi rincian laporan.',
                    'Tanggal acuan menentukan umur piutang dari snapshot Open Item yang diunggah; tidak merekonstruksi saldo historis SAP.',
                ]}


def register_ds_dashboard(app, get_db):
    def warning_links(data):
        for warning in data['warning_details']:
            dataset = warning.get('dataset')
            if dataset and dataset in g.allowed_pages:
                warning['url'] = url_for('index', page=dataset, data_issue=warning['issue'],
                                         _anchor='data-quality-summary' if warning['issue'] else 'upload-title')
        return data

    @app.get('/ds-dashboard/data')
    def ds_dashboard_data():
        params = _parameters(request.args)
        data = make_dashboard(get_db(), params)
        if request.args.get('include_kpi_achievement') == '1':
            try:
                from database_kpi_report import report_state as kpi_report_state
                year, month = (int(part) for part in data['period'].split('-', 1))
                data['kpi_achievement'] = kpi_report_state(get_db(), year, month)['report']['main']
            except (KeyError, TypeError, ValueError):
                data['kpi_achievement'] = []
        return warning_links(data)

    @app.post('/ds-dashboard/target')
    def ds_dashboard_target():
        params = _parameters(request.form)
        raw_target = request.form.get('target', '').strip()
        amount = parse_amount(raw_target) if raw_target else None
        if raw_target and (amount is None or amount < 0 or amount > MAX_TARGET):
            abort(400, description='Target harus angka 0–1.000.000.000.000.000, atau kosong untuk menghapus target.')
        if amount is not None and amount != amount.quantize(Decimal('.01')):
            abort(400, description='Target maksimal dua angka desimal.')
        try:
            revision = int(request.form.get('revision', ''))
        except ValueError:
            abort(400, description='Revisi target tidak valid. Muat ulang dashboard.')
        if revision < 0:
            abort(400, description='Revisi target tidak valid. Muat ulang dashboard.')
        db = get_db()
        try:
            db.execute('BEGIN IMMEDIATE')
            # Resolve the currency under the same lock as the target write.
            current = make_dashboard(db, params)
            currency = current['currency']
            saved = current['target']
            if saved['revision'] != revision:
                abort(409, description='Target diubah dari tab lain. Muat ulang dashboard sebelum menyimpan.')
            next_revision = revision + 1
            db.execute('''INSERT INTO ds_targets(period,currency,amount,revision) VALUES(?,?,?,?)
                ON CONFLICT(period,currency) DO UPDATE SET amount=excluded.amount,revision=excluded.revision''',
                       (params['period'], currency, _money(amount), next_revision))
            result = make_dashboard(db, {**params, 'currency': currency})
            db.commit()
            return warning_links(result)
        except Exception:
            db.rollback()
            raise
