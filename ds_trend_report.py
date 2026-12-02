"""Excel-style DS receivables bridge, sourced from monthly SAP extracts."""
import calendar
import json
import re
from collections import defaultdict
from decimal import Decimal, ROUND_HALF_UP, localcontext

from flask import abort, request, send_file

from aging_all_group import MONTHS, _today
from ds_dashboard import ALIASES, _cell, _date, _index, _text, parse_amount
from po_balances import read_snapshot


ZERO = Decimal(0)
PAYMENT_TYPES = ('AB', 'DZ', 'DA')
UNITS = {'billion': ('IDR Miliar', Decimal('1000000000'))}
SHORT_MONTHS = ('Jan', 'Feb', 'Mar', 'Apr', 'Mei', 'Jun', 'Jul', 'Ags', 'Sep', 'Okt', 'Nov', 'Des')


def month_index(period):
    year, month = map(int, period.split('-'))
    return year * 12 + month - 1


def period_at(index):
    year, month = divmod(index, 12)
    return f'{year:04}-{month + 1:02}' if 1 <= year <= 9999 else None


def period_label(period):
    return f'{SHORT_MONTHS[int(period[5:]) - 1]}-{period[2:4]}'


def amount_label(value, divisor=Decimal(1)):
    if value is None:
        return '—'
    number = (value / divisor).quantize(Decimal('.01'), rounding=ROUND_HALF_UP)
    text = f'{abs(number):,.2f}'.replace(',', '\0').replace('.', ',').replace('\0', '.')
    return f'({text})' if number < 0 else text


def _monthly_source(db):
    layout = db.execute("SELECT columns_json FROM data_sets WHERE dataset='fbl5n_all_item'").fetchone()
    columns = json.loads(layout[0]) if layout else []
    date_index = _index(columns, ('Tanggal Penarikan SAP',))
    kind_index = _index(columns, ('Document Type', 'Doc Type', 'BLART'))
    amount_index = _index(columns, ALIASES['local_amount'])
    monthly = defaultdict(lambda: {'payment': ZERO, 'invoice': ZERO, 'count': 0})
    invalid_date = invalid_amount = 0
    for raw, in db.execute("SELECT values_json FROM data_items WHERE dataset='fbl5n_all_item'"):
        values = json.loads(raw)
        kind = _text(_cell(values, kind_index)).upper()
        date = _date(_cell(values, date_index))
        if date is None:
            invalid_date += int(kind in PAYMENT_TYPES or kind == 'RV')
            continue
        month = monthly[date.strftime('%Y-%m')]
        month['count'] += 1
        if kind not in PAYMENT_TYPES and kind != 'RV':
            continue
        amount = parse_amount(_cell(values, amount_index))
        if amount is None:
            invalid_amount += 1
            continue
        if kind == 'RV':
            month['invoice'] += amount
        else:
            month['payment'] -= amount
    return {'monthly': dict(monthly), 'invalid_date': invalid_date,
            'invalid_amount': invalid_amount,
            'ready': all(index is not None for index in (date_index, kind_index, amount_index))}


def _opening_snapshot(db):
    layout = db.execute("SELECT columns_json FROM data_sets WHERE dataset='fbl5n_open_item'").fetchone()
    columns = json.loads(layout[0]) if layout else []
    date_candidates = [_index(columns, (name,)) for name in (
        'Clearing Document', 'Tanggal Penarikan SAP', 'Tanggal Penarikan',
        'Snapshot Date', 'Tanggal Snapshot')]
    date_candidates = list(dict.fromkeys(index for index in date_candidates if index is not None))
    amount_index = _index(columns, ALIASES['local_amount'])
    if not date_candidates or amount_index is None:
        return None
    raw_rows = [json.loads(raw) for (raw,) in db.execute(
        "SELECT values_json FROM data_items WHERE dataset='fbl5n_open_item'")]
    rows = []
    date_index = None
    for candidate in date_candidates:
        candidate_rows = [(_date(_cell(values, candidate)), values) for values in raw_rows]
        if any(date for date, _ in candidate_rows):
            date_index = candidate
            rows = [(date, parse_amount(_cell(values, amount_index)))
                    for date, values in candidate_rows if date]
            break
    if not rows:
        return None
    first_month = min(date for date, _ in rows).strftime('%Y-%m')
    # Multiple extracts in a month are snapshots, not additive balances.
    snapshot_date = max(date for date, _ in rows if date.strftime('%Y-%m') == first_month)
    amounts = [amount for date, amount in rows if date == snapshot_date]
    valid = [amount for amount in amounts if amount is not None]
    if not valid:
        return None
    latest_date_by_month = {}
    for date, _ in rows:
        month = date.strftime('%Y-%m')
        latest_date_by_month[month] = max(date, latest_date_by_month.get(month, date))
    monthly_balances = defaultdict(lambda: ZERO)
    monthly_counts = defaultdict(int)
    for date, amount in rows:
        month = date.strftime('%Y-%m')
        if amount is not None and date == latest_date_by_month[month]:
            monthly_balances[month] += amount
            monthly_counts[month] += 1
    return {'period': first_month, 'date': snapshot_date.isoformat(), 'amount': sum(valid, ZERO),
            'date_column': columns[date_index], 'count': len(valid),
            'invalid_amount': len(amounts) - len(valid),
            'monthly_balances': dict(monthly_balances), 'monthly_counts': dict(monthly_counts)}


def _compare(current=None, previous=None, ratio=True, applicable=True):
    available = applicable and current is not None and previous is not None
    delta = current - previous if available else None
    percent = (current / previous - 1) if available and ratio and previous != 0 else None
    if percent is None:
        percent_label = '—'
    else:
        rounded = (percent * 100).quantize(Decimal(1), rounding=ROUND_HALF_UP)
        percent_label = f'{rounded:.0f}%' if rounded else '0%'
    return {'percent': percent, 'percent_label': percent_label, 'delta': delta,
            'available': available, 'ratio': ratio, 'applicable': applicable,
            'zero_base': available and ratio and previous == 0}


def _make_manual_trend_report(db, period, unit, unit_label, divisor):
    from database_manual_ds import make_manual_ds_reports

    manual_reports = make_manual_ds_reports(db)
    monthly = {}
    years_with_data = set()
    field_map = {
        'beginning': 'beginning_balance', 'payment': 'payment_clearing',
        'after': 'balance_after', 'invoice': 'new_invoice', 'ending': 'ending_balance',
    }
    for report in manual_reports:
        for month in range(1, 13):
            values = {}
            for key, field in field_map.items():
                raw = report[field][month - 1]
                values[key] = parse_amount(raw) if raw else None
            month_key = f"{report['year']:04}-{month:02}"
            monthly[month_key] = values
            if any(value is not None for value in values.values()):
                years_with_data.add(report['year'])

    year, month = map(int, period.split('-'))
    periods = [period_at(month_index(period) - 12), period_at(month_index(period) - 1), period]
    periods = [key or period for key in periods]
    values = [monthly.get(key, {}) for key in periods]
    ytd = []
    for target_year in (year - 1, year):
        year_months = [monthly.get(f'{target_year:04}-{number:02}', {}) for number in range(1, month + 1)]
        payments = [entry.get('payment') for entry in year_months]
        invoices = [entry.get('invoice') for entry in year_months]
        complete = all(value is not None for value in payments + invoices)
        ytd.append({
            'year': target_year,
            'covered': sum(payment is not None and invoice is not None
                           for payment, invoice in zip(payments, invoices)),
            'expected': month, 'complete': complete,
            'payment': sum((value for value in payments if value is not None), ZERO)
            if any(value is not None for value in payments) else None,
            'invoice': sum((value for value in invoices if value is not None), ZERO)
            if any(value is not None for value in invoices) else None,
        })

    rows = []
    for key, label in [('beginning', 'Beginning Balance'), ('payment', 'Payment & Clearing'),
                       ('after', 'Balance After'), ('invoice', 'New Invoice'), ('ending', 'Ending Balance')]:
        row_values = [entry.get(key) for entry in values]
        applicable = key in ('payment', 'invoice', 'ending')
        mom = _compare(row_values[2], row_values[1], applicable=applicable)
        yoy = _compare(row_values[2], row_values[0], applicable=applicable)
        ytd_comparison = _compare(
            ytd[1].get(key) if all(item['complete'] for item in ytd) else None,
            ytd[0].get(key) if all(item['complete'] for item in ytd) else None,
            applicable=key in ('payment', 'invoice'))
        comparisons = [mom, yoy, ytd_comparison]
        for item in comparisons:
            item['delta_label'] = amount_label(item['delta'], divisor)
            item['billion_label'] = amount_label(item['delta'], Decimal('1000000000'))
            item['raw_delta_label'] = amount_label(item['delta'])
            item['direction'] = 'up' if item['delta'] is not None and item['delta'] > 0 else 'down' if item['delta'] is not None and item['delta'] < 0 else 'neutral'
        ytd_values = [item.get(key) for item in ytd]
        rows.append({'key': key, 'label': label, 'values': row_values,
                     'labels': [amount_label(value, divisor) for value in row_values],
                     'ytd': ytd_values, 'ytd_labels': [amount_label(value, divisor) for value in ytd_values],
                     'comparisons': comparisons})

    available_periods = sorted(
        (f'{target_year:04}-{target_month:02}' for target_year in years_with_data for target_month in range(1, 13)),
        reverse=True)
    if not available_periods:
        available_periods = [period]
    period_options = [{'value': key, 'label': f'{MONTHS[int(key[5:]) - 1]} {key[:4]}'}
                      for key in available_periods]
    ledger = {key: {**item, 'count': 0} for key, item in monthly.items()}
    insights = [{'title': title, 'row': rows[position]} for title, position in
                [('Realisasi penerimaan', 1), ('Realisasi penagihan', 3), ('Saldo akhir piutang', 4)]]
    return {
        'period': period, 'periods': periods, 'period_labels': [period_label(key) for key in periods],
        'year': year, 'month': month, 'month_label': MONTHS[month - 1],
        'as_of': f'{calendar.monthrange(year, month)[1]} {MONTHS[month - 1].upper()} {year}',
        'unit': unit, 'units': UNITS, 'unit_label': unit_label, 'divisor': divisor,
        'rows': rows, 'ytd': ytd, 'anchor': None,
        'source': {'ready': True, 'invalid_date': 0, 'invalid_amount': 0},
        'source_mode': 'manual', 'manual_has_data': bool(years_with_data),
        'gaps': [], 'gap_count': 0, 'ledger': ledger,
        'insights': insights, 'available_periods': available_periods,
        'period_options': period_options,
        'query': {'report_period': period, 'unit': unit, 'source': 'manual'},
    }


def make_trend_report(db, args):
    with read_snapshot(db), localcontext() as context:
        context.prec = 60
        source_mode = args.get('source', 'sap')
        if source_mode not in ('sap', 'manual'):
            abort(400, description='Sumber data laporan DS tidak valid.')
        unit = args.get('unit', 'billion')
        if unit not in UNITS:
            abort(400, description='Satuan nominal tidak valid.')
        unit_label, divisor = UNITS[unit]
        if source_mode == 'manual':
            from database_manual_ds import make_manual_ds_reports
            manual_reports = make_manual_ds_reports(db)
            report_years = [report['year'] for report in manual_reports]
            default_year = max(report_years, default=_today().year)
            period = args.get('report_period') or f'{default_year:04}-{_today().month:02}'
            if not re.fullmatch(r'\d{4}-(0[1-9]|1[0-2])', period):
                abort(400, description='Periode laporan tidak valid.')
            return _make_manual_trend_report(db, period, unit, unit_label, divisor)

        source = _monthly_source(db)
        monthly = source['monthly']
        anchor = _opening_snapshot(db)
        period = args.get('report_period') or max(monthly, default=_today().strftime('%Y-%m'))
        if not re.fullmatch(r'\d{4}-(0[1-9]|1[0-2])', period):
            abort(400, description='Periode laporan tidak valid.')
        index = month_index(period)
        comparison_period = period_at(index - 12)
        if comparison_period is None or not 1 <= int(period[:4]) <= 9999:
            abort(400, description='Periode tidak memiliki tahun pembanding yang valid.')
        previous_period = period_at(index - 1)
        periods = [comparison_period, previous_period, period]
        year, month = map(int, period.split('-'))
        year_periods = [[f'{value:04}-{number:02}' for number in range(1, month + 1)] for value in (year - 1, year)]
        anchor_index = month_index(anchor['period']) if anchor else None
        indexed = {month_index(key): value for key, value in monthly.items()}

        def closing(key):
            if anchor is None:
                return None
            target = month_index(key)
            if target == anchor_index:
                return anchor['amount']
            if not source['ready']:
                return None
            start, end = sorted((target, anchor_index))
            between = [value for number, value in indexed.items() if start < number <= end]
            if len(between) != end - start:
                return None
            change = sum((value['invoice'] - value['payment'] for value in between), ZERO)
            return anchor['amount'] + change if target > anchor_index else anchor['amount'] - change

        def month_values(key):
            month_source = monthly.get(key)
            before = period_at(month_index(key) - 1)
            beginning = closing(before) if before else None
            payment = month_source['payment'] if month_source and source['ready'] else None
            invoice = month_source['invoice'] if month_source and source['ready'] else None
            after = beginning - payment if beginning is not None and payment is not None else None
            ending = after + invoice if after is not None and invoice is not None else closing(key)
            return {'beginning': beginning, 'payment': payment, 'after': after,
                    'invoice': invoice, 'ending': ending,
                    'beginning_source': 'previous_ending' if beginning is not None else 'unavailable'}

        values = [month_values(key) for key in periods]
        ytd = []
        for value, keys in zip((year - 1, year), year_periods):
            covered = [key for key in keys if key in monthly]
            ytd.append({'year': value, 'covered': len(covered), 'expected': month,
                        'complete': len(covered) == month and source['ready'],
                        'payment': sum((monthly[key]['payment'] for key in covered), ZERO) if covered and source['ready'] else None,
                        'invoice': sum((monthly[key]['invoice'] for key in covered), ZERO) if covered and source['ready'] else None})
        rows = []
        for key, label in [('beginning', 'Beginning Balance'), ('payment', 'Payment & Clearing'),
                           ('after', 'Balance After'), ('invoice', 'New Invoice'), ('ending', 'Ending Balance')]:
            row_values = [value[key] for value in values]
            compare = key in ('payment', 'invoice', 'ending')
            mom = _compare(row_values[2], row_values[1], applicable=compare)
            yoy = _compare(row_values[2], row_values[0], applicable=compare)
            ytd_values = [value.get(key) for value in ytd]
            year_comparison = _compare(ytd_values[1] if all(value['complete'] for value in ytd) else None,
                                       ytd_values[0] if all(value['complete'] for value in ytd) else None,
                                       applicable=key in ('payment', 'invoice'))
            comparisons = [mom, yoy, year_comparison]
            for item in comparisons:
                item['delta_label'] = amount_label(item['delta'], divisor)
                item['billion_label'] = amount_label(item['delta'], Decimal('1000000000'))
                item['raw_delta_label'] = amount_label(item['delta'])
                item['direction'] = 'up' if item['delta'] is not None and item['delta'] > 0 else 'down' if item['delta'] is not None and item['delta'] < 0 else 'neutral'
            rows.append({'key': key, 'label': label, 'values': row_values,
                         'labels': [amount_label(value, divisor) for value in row_values],
                         'ytd': ytd_values, 'ytd_labels': [amount_label(value, divisor) for value in ytd_values],
                         'comparisons': comparisons})
        gaps = []
        gap_count = 0
        if anchor and values[2]['ending'] is None:
            start, end = sorted((index, anchor_index))
            gap_count = end - start - sum(start < number <= end for number in indexed)
            for number in range(start + 1, end + 1):
                if number not in indexed:
                    gaps.append(period_at(number))
                    if len(gaps) >= 12:
                        break
        export_periods = sorted(set(monthly) | set(periods) | set(year_periods[0]) | set(year_periods[1]) |
                                ({anchor['period']} if anchor else set()) |
                                (set(anchor['monthly_balances']) if anchor else set()))
        ledger = {key: {**month_values(key), 'count': monthly.get(key, {}).get('count', 0)} for key in export_periods}
        if anchor:
            anchor['amount_label'] = amount_label(anchor['amount'])
        insights = [{'title': title, 'row': rows[position]} for title, position in
                    [('Realisasi penerimaan', 1), ('Realisasi penagihan', 3), ('Saldo akhir piutang', 4)]]
        available_periods = sorted(set(monthly) | {period}, reverse=True)
        period_options = [{'value': key,
                           'label': f'{MONTHS[int(key[5:]) - 1]} {key[:4]}'}
                          for key in available_periods]
        return {'period': period, 'periods': periods, 'period_labels': [period_label(key) for key in periods],
                'year': year, 'month': month, 'month_label': MONTHS[month - 1],
                'as_of': f'{calendar.monthrange(year, month)[1]} {MONTHS[month - 1].upper()} {year}',
                'unit': unit, 'units': UNITS, 'unit_label': unit_label, 'divisor': divisor,
                'rows': rows, 'ytd': ytd, 'anchor': anchor, 'source': source, 'source_mode': 'sap',
                'gaps': gaps, 'gap_count': gap_count, 'ledger': ledger, 'insights': insights,
                'available_periods': available_periods, 'period_options': period_options,
                'query': {'report_period': period, 'unit': unit, 'source': 'sap'}}


def register_trend_report(app, get_db):
    @app.get('/ds-trend/download.xlsx')
    def ds_trend_excel():
        from ds_trend_workbook import trend_workbook
        view = make_trend_report(get_db(), request.args)
        return send_file(trend_workbook(view), as_attachment=True,
                         download_name=f"Dashboard_Laporan_DS_{view['period']}.xlsx",
                         mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
