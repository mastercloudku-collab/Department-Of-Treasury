"""Shared PO balances and unit prices; independent of worksheet modules."""
import json
import re
import unicodedata
from contextlib import contextmanager
from decimal import Decimal, InvalidOperation, localcontext


def normalize_po(number):
    """Ignore case and spacing, while keeping meaningful PO punctuation."""
    return re.sub(r'\s+', '', unicodedata.normalize('NFKC', str(number or ''))).casefold()


def normalize_soldto(value):
    """Normalize Soldto values for matching PO and invoice worksheet rows."""
    return re.sub(r'\s+', ' ', unicodedata.normalize('NFKC', str(value or ''))).strip().casefold()


def decimal_text(value):
    raw = format(value, 'f')
    return raw.rstrip('0').rstrip('.') if '.' in raw else raw


def tolerance_quantity(values):
    with localcontext() as context:
        context.prec = 60
        return Decimal(values.get('volume_po') or '0') * Decimal(values.get('toleransi_qty') or '0') / 100


@contextmanager
def read_snapshot(db):
    """Keep both sheets in one snapshot without committing a caller's write."""
    own_transaction = not db.in_transaction
    if own_transaction:
        db.execute('BEGIN')
    try:
        yield
    finally:
        if own_transaction:
            db.rollback()


def sheet_values(db, table):
    if table not in ('invoice_rows', 'invoice_rows_wika', 'po_ds_rows'):
        raise ValueError('Tabel worksheet tidak valid.')
    return [json.loads(row[0]) for row in db.execute(
        f'SELECT values_json FROM {table} ORDER BY position,id')]


def all_invoice_values(db):
    return sheet_values(db, 'invoice_rows') + sheet_values(db, 'invoice_rows_wika')


def po_groups(values):
    groups = {}
    with localcontext() as context:
        context.prec = 60
        for row in values:
            key = normalize_po(row.get('nomor_spb_po'))
            if not key:
                continue
            group = groups.setdefault(key, {'number': row['nomor_spb_po'], 'volume': Decimal(0),
                                            'prices': set(), 'missing_price': False,
                                            'tolerance': Decimal(0),
                                            'soldtos': {}})
            group['volume'] += Decimal(row.get('volume_po') or '0')
            group['tolerance'] += tolerance_quantity(row)
            soldto_label = re.sub(r'\s+', ' ', unicodedata.normalize(
                'NFKC', str(row.get('soldto') or ''))).strip()
            soldto = normalize_soldto(soldto_label)
            if soldto:
                group['soldtos'][soldto] = soldto_label
            raw_price = row.get('harga_satuan')
            try:
                price = Decimal(str(raw_price)) if raw_price is not None and raw_price != '' else None
            except (InvalidOperation, ValueError):
                price = None
            if price is None or not price.is_finite() or price < 0:
                group['missing_price'] = True
            else:
                group['prices'].add(price)
        for group in groups.values():
            group['pricing_status'] = ('conflict' if len(group['prices']) > 1 else
                                       'missing' if group['missing_price'] or not group['prices'] else 'ready')
            group['harga_satuan'] = (decimal_text(next(iter(group['prices'])))
                                     if group['pricing_status'] == 'ready' else '')
    return groups


def invoice_usage(values):
    usage = {}
    with localcontext() as context:
        context.prec = 60
        for row in values:
            allocations = row.get('po_allocations')
            if isinstance(allocations, list) and allocations:
                for allocation in allocations:
                    if not isinstance(allocation, dict):
                        continue
                    key = normalize_po(allocation.get('number'))
                    try:
                        quantity = Decimal(str(allocation.get('quantity') or '0'))
                    except (InvalidOperation, ValueError):
                        continue
                    if key and quantity >= 0:
                        usage[key] = usage.get(key, Decimal(0)) + quantity
                continue
            key = normalize_po(row.get('spb'))
            if key:
                usage[key] = usage.get(key, Decimal(0)) + Decimal(row.get('quantity') or '0')
    return usage


def balance_state(db):
    groups = po_groups(sheet_values(db, 'po_ds_rows'))
    usage = invoice_usage(all_invoice_values(db))
    balances = []
    with localcontext() as context:
        context.prec = 60
        for key, group in groups.items():
            used = usage.get(key, Decimal(0))
            balances.append({'key': key, 'number': group['number'],
                             'soldtos': sorted(group['soldtos'].values(), key=normalize_soldto),
                             'volume_po': decimal_text(group['volume']),
                             'quantity_terpakai': decimal_text(used),
                             'sisa_po': decimal_text(max(Decimal(0), group['volume'] - used)),
                             'sisa_qty_toleransi': decimal_text(max(Decimal(0), group['tolerance'] -
                                                                   max(Decimal(0), used - group['volume']))),
                             'harga_satuan': group['harga_satuan'],
                             'pricing_status': group['pricing_status']})
    return {'po_revision': db.execute('SELECT revision FROM po_ds_sheet WHERE id=1').fetchone()[0],
            'invoice_revision': db.execute('SELECT revision FROM invoice_balance_sheet WHERE id=1').fetchone()[0],
            'po_balances': balances}


def validate_invoice_capacity(db, candidates, workspace='default'):
    """Reject increased over-allocation, while allowing old data to be repaired."""
    groups = po_groups(sheet_values(db, 'po_ds_rows'))
    default_rows = sheet_values(db, 'invoice_rows')
    wika_rows = sheet_values(db, 'invoice_rows_wika')
    previous = invoice_usage(default_rows + wika_rows)
    proposed_rows = (wika_rows + candidates if workspace == 'default'
                     else default_rows + candidates)
    proposed = invoice_usage(proposed_rows)
    for key, used in proposed.items():
        group = groups.get(key)
        if group and used > group['volume'] + group['tolerance'] and used > previous.get(key, Decimal(0)):
            raise ValueError(
                f"Quantity tagihan untuk PO {group['number']} ({decimal_text(used)} ton) "
                f"melebihi Volume PO ({decimal_text(group['volume'])} ton) "
                f"ditambah toleransi ({decimal_text(group['tolerance'])} ton). "
                'Kurangi Quantity atau perbarui Volume PO di Monitoring PO Direct Selling.')


def validate_po_capacity(db, candidates):
    """Protect PO groups already referenced by invoices, including deletions."""
    previous = po_groups(sheet_values(db, 'po_ds_rows'))
    proposed = po_groups(candidates)
    usage = invoice_usage(all_invoice_values(db))
    for key in previous.keys() | proposed.keys():
        used = usage.get(key, Decimal(0))
        old_group, new_group = previous.get(key), proposed.get(key)
        capacity = new_group['volume'] + new_group['tolerance'] if new_group else Decimal(0)
        old_capacity = old_group['volume'] + old_group['tolerance'] if old_group else Decimal(0)
        if (used > 0 and (new_group is None or
                (capacity < used and capacity < old_capacity))):
            number = (old_group or new_group)['number']
            raise ValueError(
                f'PO {number} sudah digunakan untuk {decimal_text(used)} ton tagihan. '
                'PO tidak dapat dihapus, diganti nomornya, atau dikurangi kapasitasnya '
                'hingga lebih kecil dari Quantity tagihan yang telah digunakan.')


def validate_po_pricing(db, candidates):
    """Do not remove a usable source price for a PO already used by invoices."""
    previous = po_groups(sheet_values(db, 'po_ds_rows'))
    proposed = po_groups(candidates)
    invoices = all_invoice_values(db)
    usage = invoice_usage(invoices)
    for key, group in proposed.items():
        old_group = previous.get(key)
        if (usage.get(key, Decimal(0)) > 0 and group['pricing_status'] != 'ready' and
                (old_group is None or old_group['pricing_status'] == 'ready')):
            problem = ('berbeda pada beberapa baris' if group['pricing_status'] == 'conflict'
                       else 'belum diisi pada seluruh baris')
            raise ValueError(
                f"PO {group['number']} sudah digunakan pada tagihan, tetapi Harga Satuan {problem}. "
                'Isi Harga Satuan yang sama pada seluruh baris dengan Nomor SPB/PO tersebut.')
    # A price change must not make an existing invoice impossible to calculate.
    with localcontext() as context:
        context.prec = 60
        for row in invoices:
            allocations = row.get('po_allocations')
            if isinstance(allocations, list) and allocations:
                sale = sum((Decimal(str(item.get('quantity') or '0')) *
                            Decimal(proposed.get(normalize_po(item.get('number')), {}).get('harga_satuan') or '0')
                            for item in allocations if isinstance(item, dict)), Decimal(0))
                if sale > Decimal('1000000000000000'):
                    raise ValueError('Harga Satuan PO gabungan menghasilkan Harga Jual tagihan melebihi batas 1.000.000.000.000.000.')
                continue
            group = proposed.get(normalize_po(row.get('spb')))
            if group and group['pricing_status'] == 'ready':
                sale = Decimal(row.get('quantity') or '0') * Decimal(group['harga_satuan'])
                if sale > Decimal('1000000000000000'):
                    raise ValueError(
                        f"Harga Satuan PO {group['number']} menghasilkan Harga Jual tagihan "
                        'melebihi batas 1.000.000.000.000.000.')
