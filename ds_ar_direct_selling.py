"""Monthly Direct Selling receivables roll-forward by Soldto customer group."""
import calendar
import json
import re
from collections import defaultdict
from datetime import date
from decimal import Decimal, ROUND_HALF_UP, localcontext
from io import BytesIO

from flask import abort, request, send_file

from aging_all_group import _customer_key, _soldto_lookup
from ds_dashboard import ALIASES, _cell, _currency, _date, _index, _text, _today, parse_amount
from po_balances import read_snapshot


ZERO = Decimal(0)
PAYMENT_TYPES = {'AB', 'DZ', 'DA'}
OPEN_ITEM_SNAPSHOT_DATES = ('Clearing Document', 'Clearing Doc.', 'Clearing Doc',
                            'Dokumen Clearing', 'Nomor Dokumen Clearing', 'AUGBL')
ALL_ITEM_EXTRACTION_DATES = ('Tanggal Penarikan SAP', 'Tanggal Penarikan',
                             'SAP Extraction Date', 'Extraction Date')
MONTHS = ('Januari', 'Februari', 'Maret', 'April', 'Mei', 'Juni',
          'Juli', 'Agustus', 'September', 'Oktober', 'November', 'Desember')


def _format(value):
    if value is None:
        return '—'
    rounded = value.quantize(Decimal('1'), rounding=ROUND_HALF_UP)
    return '-' if rounded == 0 else f'{rounded:,.0f}'.replace(',', '.')


def _share_display(value):
    """Keep the signed share visible; constrain only the decorative bar."""
    if value is None:
        return {'label': '—', 'width': '0', 'negative': False}
    rounded = value.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
    if rounded == ZERO:
        rounded = abs(rounded)
    return {'label': f'{rounded:.2f}'.replace('.', ',') + '%',
            'width': str(min(Decimal(100), max(ZERO, value)).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)),
            'negative': value < ZERO}


def _snapshot_for_date(records, date_index, amount_index, customer_index, arrears_index,
                       due_index, soldto, target, currency_index=None, currency=None,
                       latest_on_or_before=False):
    if date_index is None or amount_index is None or customer_index is None:
        return None
    available_dates = [row['snapshot'] for row in records if row['snapshot'] and
                       (row['snapshot'] <= target if latest_on_or_before else
                        row['snapshot'].year == target.year and row['snapshot'].month == target.month)]
    if not available_dates:
        return None
    selected_date = max(available_dates)
    groups = defaultdict(lambda: ZERO)
    details = defaultdict(lambda: defaultdict(lambda: ZERO))
    overdue = defaultdict(lambda: ZERO) if arrears_index is not None or due_index is not None else None
    for row in records:
        if not row['snapshot']:
            continue
        if latest_on_or_before:
            if row['snapshot'] != selected_date:
                continue
        elif row['snapshot'].year != target.year or row['snapshot'].month != target.month:
            continue
        amount = parse_amount(_cell(row['values'], amount_index))
        if amount is None:
            continue
        if currency is not None and _currency(_cell(row['values'], currency_index)) != currency:
            continue
        raw_arrears = parse_amount(_cell(row['values'], arrears_index)) if arrears_index is not None else None
        if raw_arrears is not None:
            days = int(raw_arrears)
        else:
            due = _date(_cell(row['values'], due_index))
            days = (target - due).days if due else None
        customer = _text(_cell(row['values'], customer_index))
        mapping = soldto.get(_customer_key(customer), {})
        group = mapping.get('group') or 'Tanpa Group'
        name2 = mapping.get('name2') or customer or 'Tanpa Name 2'
        groups[group] += amount
        details[group][name2] += amount
        if overdue is not None and days is not None and days >= 136:
            overdue[group] += amount
    return {'date': selected_date, 'period': (target.year, target.month),
            'groups': dict(groups),
            'details': {group: dict(values) for group, values in details.items()},
            'overdue': dict(overdue)}


def make_ar_direct_selling(db, args):
    """Build one month's balances and movements, keeping snapshot and flow sources separate."""
    with read_snapshot(db), localcontext() as context:
        context.prec = 60
        open_schema = db.execute("SELECT columns_json FROM data_sets WHERE dataset='fbl5n_open_item'").fetchone()
        all_schema = db.execute("SELECT columns_json FROM data_sets WHERE dataset='fbl5n_all_item'").fetchone()
        open_columns = json.loads(open_schema['columns_json']) if open_schema else []
        all_columns = json.loads(all_schema['columns_json']) if all_schema else []
        all_date_index = _index(all_columns, ALL_ITEM_EXTRACTION_DATES)
        all_posting_date_index = _index(all_columns, ALIASES['posting_date'])
        all_type_index = _index(all_columns, ('Document Type', 'Doc Type', 'Jenis Dokumen', 'BLART'))
        all_amount_index = _index(all_columns, ALIASES['local_amount'])
        all_currency_index = (_index(all_columns, ALIASES['local_currency'])
                              if _index(all_columns, ALIASES['local_currency']) is not None
                              else _index(all_columns, ALIASES['currency']))
        all_customer_index = _index(all_columns, ALIASES['customer'])
        currency_filter = _currency(args.get('currency')) if args.get('currency') else None

        activity_periods = set()
        if all_date_index is not None:
            for raw, in db.execute("SELECT values_json FROM data_items WHERE dataset='fbl5n_all_item'"):
                values = json.loads(raw)
                if currency_filter is not None and _currency(_cell(values, all_currency_index)) != currency_filter:
                    continue
                posted = _date(_cell(values, all_date_index))
                if posted:
                    activity_periods.add(posted.strftime('%Y-%m'))
        default_period = max(activity_periods, default=_today().strftime('%Y-%m'))
        period = str(args.get('ar_period', default_period))
        if not re.fullmatch(r'\d{4}-(0[1-9]|1[0-2])', period):
            abort(400, description='Periode Mutasi AR Direct Selling tidak valid.')
        year, month = map(int, period.split('-'))
        if year < 2:
            abort(400, description='Tahun Mutasi AR Direct Selling tidak valid.')
        start_date = date(year, month, 1)
        end_date = date(year, month, calendar.monthrange(year, month)[1])
        opening_date = date.fromordinal(start_date.toordinal() - 1)

        soldto = _soldto_lookup(db)
        known_groups = {item.get('group') for item in soldto.values() if item.get('group')}
        movements = defaultdict(lambda: {'invoice': ZERO, 'payment': ZERO, 'clearing': ZERO})
        movement_details = defaultdict(lambda: defaultdict(lambda: {'invoice': ZERO, 'payment': ZERO, 'clearing': ZERO}))
        ytd_movements = defaultdict(lambda: {'invoice': ZERO, 'payment': ZERO, 'clearing': ZERO})
        invalid_flow_amounts = 0
        unmapped_flow_rows = 0
        flow_ready = all(index is not None for index in (all_date_index, all_type_index, all_amount_index,
                                                         all_customer_index))
        if flow_ready:
            for raw, in db.execute("SELECT values_json FROM data_items WHERE dataset='fbl5n_all_item'"):
                values = json.loads(raw)
                if currency_filter is not None and _currency(_cell(values, all_currency_index)) != currency_filter:
                    continue
                kind = _text(_cell(values, all_type_index)).upper()
                extracted = _date(_cell(values, all_date_index))
                posted = (_date(_cell(values, all_posting_date_index))
                          if all_posting_date_index is not None else None)
                extraction_in_period = extracted and start_date <= extracted <= end_date
                posting_in_period = posted and start_date <= posted <= end_date
                invoice_rv = kind == 'RV' and (all_posting_date_index is None or posting_in_period)
                clearing_rv = kind == 'RV' and posted is not None and not posting_in_period
                ytd_start = date(year, 1, 1)
                in_ytd = extracted and ytd_start <= extracted <= end_date
                month_relevant = extraction_in_period and (kind in PAYMENT_TYPES or invoice_rv or clearing_rv)
                if not month_relevant and not (in_ytd and (kind in PAYMENT_TYPES or kind == 'RV')):
                    continue
                amount = parse_amount(_cell(values, all_amount_index))
                if amount is None:
                    invalid_flow_amounts += 1
                    continue
                customer = _text(_cell(values, all_customer_index))
                mapping = soldto.get(_customer_key(customer), {})
                group = mapping.get('group') or 'Tanpa Group'
                name2 = mapping.get('name2') or customer or 'Tanpa Name 2'
                if group == 'Tanpa Group':
                    unmapped_flow_rows += 1
                known_groups.add(group)
                posted_in_ytd = posted and ytd_start <= posted <= end_date
                if in_ytd and kind in PAYMENT_TYPES:
                    ytd_movements[group]['payment'] -= amount
                elif in_ytd and kind == 'RV' and (all_posting_date_index is None or posted_in_ytd):
                    ytd_movements[group]['invoice'] += amount
                elif in_ytd and kind == 'RV' and posted is not None and not posted_in_ytd:
                    ytd_movements[group]['clearing'] += amount
                if not month_relevant:
                    continue
                if kind == 'RV' and (all_posting_date_index is None or posting_in_period):
                    movements[group]['invoice'] += amount
                    movement_details[group][name2]['invoice'] += amount
                elif kind in PAYMENT_TYPES:
                    movements[group]['payment'] -= amount
                    movement_details[group][name2]['payment'] -= amount
                else:
                    movements[group]['clearing'] += amount
                    movement_details[group][name2]['clearing'] += amount

        open_date_index = _index(open_columns, OPEN_ITEM_SNAPSHOT_DATES)
        open_amount_index = _index(open_columns, ALIASES['local_amount'])
        open_currency_index = (_index(open_columns, ALIASES['local_currency'])
                               if _index(open_columns, ALIASES['local_currency']) is not None
                               else _index(open_columns, ALIASES['currency']))
        open_customer_index = _index(open_columns, ALIASES['customer'])
        arrears_index = _index(open_columns, ALIASES['arrears'])
        due_index = _index(open_columns, ALIASES['due_date'])
        open_records = []
        if open_schema:
            for raw, in db.execute("SELECT values_json FROM data_items WHERE dataset='fbl5n_open_item'"):
                values = json.loads(raw)
                open_records.append({'values': values,
                                     'snapshot': _date(_cell(values, open_date_index))})
        opening_snapshot = _snapshot_for_date(open_records, open_date_index, open_amount_index,
                                              open_customer_index, arrears_index, due_index,
                                              soldto, opening_date, open_currency_index, currency_filter)
        period_opening_snapshot = _snapshot_for_date(
            open_records, open_date_index, open_amount_index, open_customer_index,
            arrears_index, due_index, soldto, opening_date, open_currency_index,
            currency_filter, latest_on_or_before=True)
        closing_snapshot = _snapshot_for_date(open_records, open_date_index, open_amount_index,
                                              open_customer_index, arrears_index, due_index,
                                              soldto, end_date, open_currency_index, currency_filter)
        ytd_opening_date = date(year - 1, 12, 31)
        ytd_opening_snapshot = _snapshot_for_date(
            open_records, open_date_index, open_amount_index, open_customer_index,
            arrears_index, due_index, soldto, ytd_opening_date,
            open_currency_index, currency_filter)
        current_snapshot = _snapshot_for_date(
            open_records, open_date_index, open_amount_index, open_customer_index,
            arrears_index, due_index, soldto, end_date, open_currency_index,
            currency_filter, latest_on_or_before=True)
        aging_balances = defaultdict(lambda: ZERO)
        aging_details = defaultdict(lambda: defaultdict(lambda: ZERO))
        aging_due_details = defaultdict(lambda: defaultdict(lambda: ZERO))
        for record in open_records:
            clearing_doc_date = record['snapshot']
            if (not clearing_doc_date or clearing_doc_date.year != year
                    or clearing_doc_date.month != month):
                continue
            values = record['values']
            amount = parse_amount(_cell(values, open_amount_index)) if open_amount_index is not None else None
            if amount is None:
                continue
            if currency_filter is not None and _currency(_cell(values, open_currency_index)) != currency_filter:
                continue
            if arrears_index is not None:
                arrears = parse_amount(_cell(values, arrears_index))
            else:
                due = _date(_cell(values, due_index)) if due_index is not None else None
                arrears = Decimal((_today() - due).days) if due else None
            if arrears is None:
                continue
            customer = _text(_cell(values, open_customer_index)) if open_customer_index is not None else ''
            mapping = soldto.get(_customer_key(customer), {})
            group = mapping.get('group') or 'Tanpa Group'
            name2 = mapping.get('name2') or customer or 'Tanpa Name 2'
            aging_balances[group] += amount
            aging_details[group][name2] += amount
            if arrears >= 136:
                aging_due_details[group][name2] += amount
        if opening_snapshot:
            known_groups.update(opening_snapshot['groups'])
        if closing_snapshot:
            known_groups.update(closing_snapshot['groups'])
        known_groups.update(aging_balances)
        if ytd_opening_snapshot:
            known_groups.update(ytd_opening_snapshot['groups'])
        if period_opening_snapshot:
            known_groups.update(period_opening_snapshot['groups'])
        if current_snapshot:
            known_groups.update(current_snapshot['groups'])
        known_groups.update(ytd_movements)
        ordered_groups = sorted(known_groups, key=lambda value: (value == 'Tanpa Group', value.casefold()))
        invoice_total = sum((item['invoice'] for item in movements.values()), ZERO)
        payment_total = sum((item['payment'] for item in movements.values()), ZERO)
        clearing_total = sum((item['clearing'] for item in movements.values()), ZERO)

        # Monthly balances use the selected Open Item Clearing Document period,
        # matching Aging Direct Selling's monthly filter.
        closing_balances = (dict(closing_snapshot['groups']) if closing_snapshot
                            else dict(aging_balances))
        opening_balances = (dict(opening_snapshot['groups']) if opening_snapshot
                            else dict(closing_balances))
        opening_snapshot_detail = defaultdict(lambda: defaultdict(lambda: ZERO))
        closing_snapshot_detail = defaultdict(lambda: defaultdict(lambda: ZERO))
        for snapshot, detail_target in ((opening_snapshot, opening_snapshot_detail),
                                        (closing_snapshot, closing_snapshot_detail)):
            if not snapshot:
                continue
            for group, values in snapshot['details'].items():
                detail_target[group].update(values)
        opening_total = sum(opening_balances.values(), ZERO)
        closing_total = sum(closing_balances.values(), ZERO)

        ytd_group_totals = []
        for group in ordered_groups:
            movement = movements[group]
            opening = (period_opening_snapshot['groups'].get(group, ZERO)
                       if period_opening_snapshot else None)
            closing = (opening - movement['payment'] + movement['invoice']
                       if opening is not None else None)
            ytd_group_totals.append({'group': group, 'opening': opening,
                                     'receivable': closing, 'payment': movement['payment'],
                                     'invoice': movement['invoice'], 'clearing': movement['clearing']})

        rows = []
        detail_rows = []
        for group in ordered_groups:
            names = sorted(set(aging_details[group]) | set(opening_snapshot_detail[group])
                           | set(closing_snapshot_detail[group]) | set(movement_details[group]), key=str.casefold)
            group_names = []
            for name2 in names:
                detail_opening = (opening_snapshot_detail.get(group, {}).get(name2, ZERO)
                                  if opening_snapshot else aging_details[group][name2])
                detail_closing = (closing_snapshot_detail.get(group, {}).get(name2, ZERO)
                                  if closing_snapshot else aging_details[group][name2])
                movement_detail = movement_details[group][name2]
                detail_due = aging_due_details[group][name2]
                if any(value != ZERO for value in (detail_opening, detail_closing,
                                                    movement_detail['invoice'], movement_detail['payment'],
                                                    movement_detail['clearing'], detail_due)):
                    group_names.append((name2, detail_opening, detail_closing, movement_detail, detail_due))

            opening = opening_balances.get(group, ZERO)
            closing = closing_balances.get(group, ZERO)
            percent = (closing / closing_total * 100) if closing is not None and closing_total else None
            due = (closing_snapshot['overdue'].get(group, ZERO)
                   if closing_snapshot and closing_snapshot['overdue'] is not None else None)
            movement = movements[group]
            if not group_names and not any(value not in (None, ZERO) for value in
                                            (opening, closing, movement['invoice'], movement['payment'],
                                             movement['clearing'], due)):
                continue
            rows.append({'group': group, 'opening': opening, 'invoice': movement['invoice'],
                         'payment': movement['payment'], 'clearing': movement['clearing'],
                         'closing': closing, 'percent': percent, 'due': due,
                         'opening_label': _format(opening), 'invoice_label': _format(movement['invoice']),
                         'payment_label': _format(movement['payment']), 'clearing_label': _format(movement['clearing']),
                         'closing_label': _format(closing), 'percent_label': _share_display(percent)['label'],
                         'due_label': _format(due)})
            group_opening = ZERO
            group_closing = ZERO
            group_due = ZERO
            for detail_index, (name2, detail_opening, detail_closing, movement_detail, detail_due) in enumerate(group_names):
                group_opening += detail_opening
                group_closing += detail_closing
                group_due += detail_due
                detail_rows.append({'kind': 'detail', 'group': group if detail_index == 0 else '',
                                    'name2': name2, 'opening': detail_opening,
                                    'invoice': movement_detail['invoice'], 'payment': movement_detail['payment'],
                                    'clearing': movement_detail['clearing'], 'closing': detail_closing,
                                    'percent': None, 'due': detail_due,
                                    'opening_label': _format(detail_opening),
                                    'invoice_label': _format(movement_detail['invoice']),
                                    'payment_label': _format(movement_detail['payment']),
                                    'clearing_label': _format(movement_detail['clearing']),
                                    'closing_label': _format(detail_closing), 'percent_label': '',
                                    'due_label': _format(detail_due)})
            detail_rows.append({'kind': 'subtotal', 'group': group + ' Total', 'name2': '',
                                'share': _share_display(percent),
                                'opening': group_opening, 'closing': group_closing,
                                'opening_label': _format(group_opening),
                                'invoice_label': _format(movement['invoice']),
                                'payment_label': _format(movement['payment']),
                                'clearing_label': _format(movement['clearing']),
                                'closing_label': _format(group_closing),
                                'percent_label': _share_display(percent)['label'],
                                'due_label': _format(group_due)})
        detail_rows.append({'kind': 'grand-total', 'group': 'TOTAL', 'name2': '',
                            'share': _share_display(Decimal(100) if closing_total else None),
                            'opening': opening_total, 'closing': closing_total,
                            'opening_label': _format(opening_total), 'invoice_label': _format(invoice_total),
                            'payment_label': _format(payment_total), 'clearing_label': _format(clearing_total),
                            'closing_label': _format(closing_total), 'percent_label': _share_display(Decimal(100) if closing_total else None)['label'],
                            'due_label': _format(sum((aging_due_details[group][name] for group in aging_due_details for name in aging_due_details[group]), Decimal(0)))})

        warnings = []
        if open_date_index is None:
            warnings.append('FBL5N OPEN ITEM belum memiliki kolom Clearing Document berisi tanggal; saldo per periode tidak dapat dipisahkan.')
        else:
            if not opening_snapshot:
                warnings.append(f'Tidak ada baris FBL5N OPEN ITEM dengan Clearing Document pada {MONTHS[opening_date.month - 1]} {opening_date.year}; saldo awal menampilkan total bulan berjalan seperti Aging Direct Selling.')
            if not closing_snapshot:
                warnings.append(f'Tidak ada baris FBL5N OPEN ITEM dengan Clearing Document pada {MONTHS[month - 1]} {year}; saldo akhir tidak tersedia untuk periode ini.')
        if open_amount_index is None or open_customer_index is None:
            warnings.append('Kolom Customer dan Amount in local currency wajib tersedia di FBL5N OPEN ITEM untuk menghitung saldo per Karya.')
        if arrears_index is None and due_index is None:
            warnings.append('Kolom Days in Arrears/Net Due Date tidak ditemukan di FBL5N OPEN ITEM; nilai Jatuh Tempo tidak dapat dihitung.')
        if not flow_ready:
            warnings.append('FBL5N ALL ITEM harus memiliki Tanggal Penarikan SAP, Document Type, Customer, dan Amount in local currency untuk menghitung mutasi.')
        if all_type_index is not None and all_date_index is None:
            warnings.append('Kolom Tanggal Penarikan SAP tidak ditemukan di FBL5N ALL ITEM; periode mutasi tidak dapat ditentukan.')
        if invalid_flow_amounts:
            warnings.append(f'{invalid_flow_amounts} baris mutasi memiliki nominal tidak valid dan tidak dijumlahkan.')
        if unmapped_flow_rows:
            warnings.append(f'{unmapped_flow_rows} baris mutasi tidak cocok dengan Customer di Data Soldto Customer dan masuk ke Tanpa Group.')

        totals = {'opening': opening_total, 'invoice': invoice_total, 'payment': payment_total,
                  'clearing': clearing_total, 'closing': closing_total,
                  'percent': Decimal(100) if closing_total else None,
                  'due': (sum(closing_snapshot['overdue'].values(), ZERO)
                          if closing_snapshot and closing_snapshot['overdue'] is not None else None)}
        total_row = {key: _format(value) for key, value in totals.items() if key != 'percent'}
        total_row['percent'] = '100%' if closing_total else '—'
        overdue_total = totals['due']
        overdue_share = ((overdue_total / abs(closing_total) * 100).quantize(Decimal('0.01'))
                         if overdue_total is not None and closing_total else None)
        conclusions = {
            'opening': _format(opening_total), 'closing': _format(closing_total),
            'change': _format(closing_total - opening_total),
            'invoice': _format(invoice_total), 'payment': _format(payment_total),
            'clearing': _format(clearing_total), 'due': _format(overdue_total),
            'due_share': overdue_share,
        }
        previous_balances = opening_snapshot['groups'] if opening_snapshot else None
        group_conclusions = []
        for row in rows:
            previous_closing = previous_balances.get(row['group'], ZERO) if previous_balances is not None else None
            change = row['closing'] - previous_closing if previous_closing is not None else None
            direction = ('up' if change > ZERO else 'down' if change < ZERO else 'neutral') if change is not None else 'unavailable'
            group_conclusions.append({
                'group': row['group'], 'closing': row['closing'], 'change': change,
                'direction': direction, 'closing_label': _format(row['closing']),
                'change_label': _format(abs(change)) if change is not None else _format(None),
                'previous_label': _format(previous_closing),
                'previous_date': opening_snapshot['date'] if opening_snapshot else None,
                'invoice_label': _format(row['invoice']),
                'payment_label': _format(abs(row['payment'])),
                'invoice': row['invoice'], 'payment': row['payment'],
            })
        periods = sorted(activity_periods, reverse=True)
        if period not in periods:
            periods.insert(0, period)
        return {'period': period, 'year': year, 'month': month, 'month_name': MONTHS[month - 1],
                'opening_date': opening_date, 'closing_date': end_date,
                'opening_snapshot_date': opening_snapshot['date'] if opening_snapshot else None,
                'closing_snapshot_date': closing_snapshot['date'] if closing_snapshot else None,
                'open_ready': open_date_index is not None and open_amount_index is not None and open_customer_index is not None,
                'flow_ready': flow_ready, 'rows': rows, 'detail_rows': detail_rows,
                'ytd_group_totals': ytd_group_totals,
                'ytd_opening_snapshot_date': ytd_opening_snapshot['date'] if ytd_opening_snapshot else None,
                'ytd_snapshot_date': current_snapshot['date'] if current_snapshot else None,
                'totals': totals, 'total_row': total_row, 'conclusions': conclusions,
                'group_conclusions': group_conclusions,
                'warnings': warnings, 'periods': periods,
                'source_labels': {'open_amount': open_columns[open_amount_index] if open_amount_index is not None else 'Amount in local currency',
                                  'all_amount': all_columns[all_amount_index] if all_amount_index is not None else 'Amount in local currency',
                                  'arrears': open_columns[arrears_index] if arrears_index is not None else (open_columns[due_index] if due_index is not None else 'Days in Arrears')},
                'excel_url_period': period}


def create_ar_direct_selling_excel(view):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

    book = Workbook()
    sheet = book.active
    sheet.title = 'Mutasi AR Direct Selling'
    sheet.merge_cells('A1:H1')
    sheet['A1'] = f"MUTASI AR DIRECT SELLING {view['month_name'].upper()} {view['year']}"
    sheet.merge_cells('C2:E2')
    sheet['C2'] = f"MUTASI {view['month_name'].upper()} {view['year']}"
    sheet.append(['KARYA', f"SALDO {view['opening_date'].day} {MONTHS[view['opening_date'].month - 1].upper()} {view['opening_date'].year}",
                  'INVOICE BARU', 'PEMBAYARAN', 'KLIRING LAINNYA (PPh & SKR)',
                  f"SALDO {view['closing_date'].day} {view['month_name'].upper()} {view['year']}",
                  'PERSENTASE', 'JATUH TEMPO (.136-365 + .>365)'])
    for row in view['rows']:
        sheet.append([row['group'], row['opening'], row['invoice'], row['payment'], row['clearing'],
                      row['closing'], float(row['percent']) / 100 if row['percent'] is not None else None,
                      row['due']])
    sheet.append(['TOTAL', view['totals']['opening'], view['totals']['invoice'], view['totals']['payment'],
                  view['totals']['clearing'], view['totals']['closing'],
                  float(view['totals']['percent']) / 100 if view['totals']['percent'] is not None else None,
                  view['totals']['due']])
    green, dark, pale, red = '00B050', '333333', 'E8E6E6', 'FF0000'
    thin = Side(style='thin', color='888888')
    for cell in sheet[1]:
        cell.fill = PatternFill('solid', fgColor=dark)
        cell.font = Font(name='Arial', size=12, bold=True, color='FFFFFF')
        cell.alignment = Alignment(horizontal='center')
    for cell in sheet[2]:
        cell.fill = PatternFill('solid', fgColor=dark)
        cell.font = Font(name='Arial', size=10, bold=True, color='FFFFFF')
        cell.alignment = Alignment(horizontal='center')
    for cell in sheet[3]:
        cell.font = Font(name='Arial', size=9, bold=True, color='FFFFFF')
        cell.fill = PatternFill('solid', fgColor=green if cell.column in (3, 4, 5) else dark)
        if cell.column == 8:
            cell.fill = PatternFill('solid', fgColor='FFFFFF')
            cell.font = Font(name='Arial', size=9, bold=True, color=red)
        cell.alignment = Alignment(horizontal='center', vertical='center', wrap_text=True)
    for row in sheet.iter_rows(min_row=4, max_row=sheet.max_row, min_col=1, max_col=8):
        for cell in row:
            cell.border = Border(bottom=thin, left=thin, right=thin)
            cell.alignment = Alignment(horizontal='left' if cell.column == 1 else 'right', vertical='center')
            if cell.column in (2, 3, 4, 5, 6, 8):
                cell.number_format = '#,##0;[Red](#,##0);-'
            if cell.column == 7:
                cell.number_format = '0.00%'
        if row[0].row % 2 == 0:
            for cell in row:
                cell.fill = PatternFill('solid', fgColor=pale)
    for cell in sheet[sheet.max_row]:
        cell.font = Font(name='Arial', size=9, bold=True, color='FFFFFF')
        cell.fill = PatternFill('solid', fgColor=dark)
    widths = (28, 20, 18, 18, 22, 20, 14, 25)
    for index, width in enumerate(widths, 1):
        sheet.column_dimensions[chr(64 + index)].width = width
    sheet.row_dimensions[3].height = 38
    sheet.freeze_panes = 'B4'
    sheet.auto_filter.ref = f'A3:H{sheet.max_row - 1}' if sheet.max_row > 4 else 'A3:H3'
    sheet.sheet_view.showGridLines = False
    sheet.page_setup.orientation = 'landscape'
    sheet.page_setup.fitToWidth = 1
    sheet.page_setup.fitToHeight = 1
    sheet.sheet_properties.pageSetUpPr.fitToPage = True
    output = BytesIO()
    book.save(output)
    book.close()
    output.seek(0)
    return output


def create_ar_direct_selling_pdf(view):
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_LEFT
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    output = BytesIO()
    document = SimpleDocTemplate(output, pagesize=landscape(A4), rightMargin=22, leftMargin=22,
                                 topMargin=24, bottomMargin=24, title='Mutasi AR Direct Selling')
    styles = getSampleStyleSheet()
    title = ParagraphStyle('ARTitle', parent=styles['Title'], fontName='Helvetica-Bold',
                           fontSize=14, leading=18, textColor=colors.HexColor('#244b39'), alignment=TA_LEFT)
    small = ParagraphStyle('ARSmall', parent=styles['Normal'], fontSize=8, leading=11,
                           textColor=colors.HexColor('#617168'))
    header = ['Karya / pelanggan', 'Saldo awal', 'Invoice baru', 'Pembayaran',
              'Kliring lainnya', 'Saldo akhir', 'Persentase', 'Jatuh tempo >136 hari']
    data = [header]
    for row in view['detail_rows']:
        name = row.get('name2') or row.get('group', '')
        if row.get('kind') == 'subtotal':
            name = f"{row.get('group', '')} · Subtotal"
        elif row.get('kind') == 'grand-total':
            name = 'TOTAL KESELURUHAN'
        percent = row.get('percent_label') or '—'
        data.append([name, row.get('opening_label', '—'), row.get('invoice_label', '—'),
                     row.get('payment_label', '—'), row.get('clearing_label', '—'),
                     row.get('closing_label', '—'), percent, row.get('due_label', '—')])
    table = Table(data, repeatRows=1, colWidths=[178, 83, 83, 83, 92, 88, 68, 104], hAlign='LEFT')
    commands = [
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#34383d')),
        ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
        ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
        ('FONTSIZE', (0, 0), (-1, -1), 7),
        ('LEADING', (0, 0), (-1, -1), 9),
        ('ALIGN', (1, 1), (-1, -1), 'RIGHT'),
        ('ALIGN', (0, 0), (0, -1), 'LEFT'),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('GRID', (0, 0), (-1, -1), .25, colors.HexColor('#d8e0db')),
        ('ROWBACKGROUNDS', (0, 1), (-1, -2), [colors.white, colors.HexColor('#f4f8f5')]),
        ('TEXTCOLOR', (1, 1), (-1, -1), colors.HexColor('#26392e')),
        ('LEFTPADDING', (0, 0), (-1, -1), 5), ('RIGHTPADDING', (0, 0), (-1, -1), 5),
        ('TOPPADDING', (0, 0), (-1, -1), 4), ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
    ]
    for index, row in enumerate(view['detail_rows'], start=1):
        if row.get('kind') in ('subtotal', 'grand-total'):
            commands += [('BACKGROUND', (0, index), (-1, index), colors.HexColor('#e7f0ea')),
                         ('FONTNAME', (0, index), (-1, index), 'Helvetica-Bold')]
        if row.get('kind') == 'grand-total':
            commands += [('BACKGROUND', (0, index), (-1, index), colors.HexColor('#244b39')),
                         ('TEXTCOLOR', (0, index), (-1, index), colors.white)]
    table.setStyle(TableStyle(commands))
    story = [Paragraph('MUTASI AR DIRECT SELLING', title),
             Paragraph(f"Periode {view['month_name']} {view['year']} · Saldo awal {view['opening_date'].strftime('%d-%m-%Y')} · Saldo akhir {view['closing_date'].strftime('%d-%m-%Y')}", small),
             Spacer(1, 10), table]
    document.build(story)
    output.seek(0)
    return output


def register_ar_direct_selling(app, get_db):
    @app.get('/dashboard-ar-direct-selling/download.xlsx')
    def ar_direct_selling_excel():
        view = make_ar_direct_selling(get_db(), request.args)
        return send_file(create_ar_direct_selling_excel(view), as_attachment=True,
                         download_name=f"Mutasi_AR_Direct_Selling_{view['period']}.xlsx",
                         mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')

    @app.get('/dashboard-ar-direct-selling/download.pdf')
    def ar_direct_selling_pdf():
        view = make_ar_direct_selling(get_db(), request.args)
        return send_file(create_ar_direct_selling_pdf(view), as_attachment=True,
                         download_name=f"Mutasi_AR_Direct_Selling_{view['period']}.pdf",
                         mimetype='application/pdf')
