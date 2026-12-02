"""Monthly customer-ledger dashboard sourced from FBL5N ALL ITEM."""
import io
import json
import re
from collections import defaultdict
from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP, localcontext

from flask import abort, request, send_file

from aging_all_group import _customer_key, _soldto_lookup
from ds_dashboard import ALIASES, _cell, _currency, _date, _index, _text, parse_amount
from ds_trend_report import _opening_snapshot


ZERO = Decimal(0)
PAYMENT_TYPES = {'AB', 'DZ', 'DA'}
MONTHS = ('Jan', 'Feb', 'Mar', 'Apr', 'Mei', 'Jun', 'Jul', 'Agu', 'Sep', 'Okt', 'Nov', 'Des')


def _format(value):
    if value is None:
        return '—'
    rounded = value.quantize(Decimal('1'), rounding=ROUND_HALF_UP)
    return f'{abs(rounded):,.0f}'.replace(',', '.') if rounded >= 0 else f'({abs(rounded):,.0f})'.replace(',', '.')


def customer_chart_data(rows, year):
    """Compare matching months only; keep missing observations distinct from zero."""
    with localcontext() as context:
        context.prec = 60
        observed = [row for row in rows if row['release'] is not None and row['payment'] is not None]
        comparable = [row for row in observed
                      if row['previous_release'] is not None and row['previous_payment'] is not None]
        series = []
        for row in rows:
            net = row['release'] - row['payment'] if row['release'] is not None and row['payment'] is not None else None
            series.append({
                'month': row['month'], 'period': row['period'],
                **{key: str(row[key]) if row[key] is not None else None
                   for key in ('release', 'payment', 'previous_release', 'previous_payment')},
                **{key + '_label': row[key + '_label']
                   for key in ('release', 'payment', 'previous_release', 'previous_payment')},
                'net': str(net) if net is not None else None, 'net_label': _format(net),
            })
        totals = {}
        for key in ('release', 'payment'):
            amount = sum((row[key] for row in observed), ZERO) if observed else None
            current = sum((row[key] for row in comparable), ZERO)
            previous = sum((row['previous_' + key] for row in comparable), ZERO)
            change = (current - previous) / abs(previous) * 100 if comparable and previous else None
            totals[key] = {'label': _format(amount), 'change': (
                ('+' if change > ZERO else '') + f'{change.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP):.2f}'.replace('.', ',') + '%'
                if change is not None else None), 'direction': (
                    'up' if change is not None and change > ZERO else 'down' if change is not None and change < ZERO else 'flat')}
        net_total = sum((row['release'] - row['payment'] for row in observed), ZERO) if observed else None
        totals['net'] = {'label': _format(net_total),
                         'direction': 'up' if net_total is not None and net_total > ZERO else 'down' if net_total is not None and net_total < ZERO else 'flat'}
        peak = max(observed, key=lambda row: row['payment']) if observed else None
        return {'year': year, 'previous_year': year - 1, 'rows': series, 'totals': totals,
                'observed': len(observed), 'months': len(rows), 'comparable': len(comparable),
                'payment_ahead': sum(row['payment'] > row['release'] for row in observed),
                'peak_payment': {'month': peak['month'], 'label': peak['payment_label']} if peak else None}


def _customer_snapshot_amount(db, customer, anchor):
    if not anchor:
        return None
    layout = db.execute("SELECT columns_json FROM data_sets WHERE dataset='fbl5n_open_item'").fetchone()
    columns = json.loads(layout[0]) if layout else []
    date_index = _index(columns, ('Tanggal Penarikan SAP', 'Tanggal Penarikan', 'Snapshot Date',
                                  'Tanggal Snapshot', 'Clearing Document'))
    amount_index = _index(columns, ALIASES['local_amount'])
    customer_index = _index(columns, ALIASES['customer'])
    if None in (date_index, amount_index, customer_index):
        return None
    amounts = []
    for raw, in db.execute("SELECT values_json FROM data_items WHERE dataset='fbl5n_open_item'"):
        values = json.loads(raw)
        date = _date(_cell(values, date_index))
        if (date and date.isoformat() == anchor['date'] and
                _customer_key(_cell(values, customer_index)) == _customer_key(customer)):
            amount = parse_amount(_cell(values, amount_index))
            if amount is not None:
                amounts.append(amount)
    return sum(amounts, ZERO)


def make_customer_dashboard(db, args):
    layout = db.execute("SELECT columns_json FROM data_sets WHERE dataset='fbl5n_all_item'").fetchone()
    columns = json.loads(layout[0]) if layout else []
    date_index = _index(columns, ('Tanggal Penarikan SAP', 'Tanggal Penarikan',
                                  'SAP Extraction Date', 'Extraction Date'))
    type_index = _index(columns, ('Document Type', 'Doc Type', 'Jenis Dokumen', 'BLART'))
    amount_index = _index(columns, ALIASES['local_amount'])
    currency_index = (_index(columns, ALIASES['local_currency'])
                      if _index(columns, ALIASES['local_currency']) is not None
                      else _index(columns, ALIASES['currency']))
    customer_index = _index(columns, ALIASES['customer'])
    currency_filter = _currency(args.get('currency')) if args.get('currency') else None
    source_ready = all(value is not None for value in (date_index, type_index, amount_index))
    monthly = defaultdict(lambda: {'release': ZERO, 'payment': ZERO, 'count': 0})
    by_group = defaultdict(lambda: defaultdict(lambda: {'release': ZERO, 'payment': ZERO, 'count': 0}))
    by_customer = defaultdict(lambda: defaultdict(lambda: {'release': ZERO, 'payment': ZERO, 'count': 0}))
    group_labels = {}
    customer_groups = {}
    customer_labels = {}
    invalid_date = invalid_amount = 0
    lookup = _soldto_lookup(db)
    for customer_key, mapped in lookup.items():
        customer_groups[customer_key] = mapped.get('group') or 'Tanpa Group'
        customer_labels[customer_key] = mapped.get('name2') or customer_key

    if source_ready:
        for raw, in db.execute("SELECT values_json FROM data_items WHERE dataset='fbl5n_all_item'"):
            values = json.loads(raw)
            if currency_filter is not None and _currency(_cell(values, currency_index)) != currency_filter:
                continue
            kind = _text(_cell(values, type_index)).upper()
            if not kind:
                continue
            customer = _text(_cell(values, customer_index)) if customer_index is not None else ''
            customer_key = _customer_key(customer)
            mapped = lookup.get(_customer_key(customer), {})
            group = mapped.get('group') or 'Tanpa Group'
            group_labels[group] = group
            if customer_key:
                customer_groups[customer_key] = group
                customer_labels[customer_key] = mapped.get('name2') or customer
            date = _date(_cell(values, date_index))
            if date is None:
                invalid_date += 1
                continue
            month_key = date.strftime('%Y-%m')
            item = monthly[month_key]
            customer_item = by_group[group][month_key]
            customer_month = by_customer[customer_key][month_key] if customer_key else None
            item['count'] += 1
            customer_item['count'] += 1
            if customer_month is not None:
                customer_month['count'] += 1
            amount = parse_amount(_cell(values, amount_index))
            if amount is None:
                invalid_amount += 1
                continue
            if kind == 'RV':
                item['release'] += amount
                customer_item['release'] += amount
                if customer_month is not None:
                    customer_month['release'] += amount
            elif kind in PAYMENT_TYPES:
                # Match Penerimaan: reverse each source amount so SAP credit
                # rows are positive and debit/reversal rows reduce the total.
                item['payment'] -= amount
                customer_item['payment'] -= amount
                if customer_month is not None:
                    customer_month['payment'] -= amount

    years = sorted({int(key[:4]) for key in monthly})
    current_year = max(years) if years else datetime.now().year
    year_text = str(args.get('customer_year', current_year))
    if not re.fullmatch(r'\d{4}', year_text) or not 1 <= int(year_text) <= 9998:
        abort(400, description='Tahun Dashboard Customer tidak valid.')
    year = int(year_text)
    requested_groups = args.getlist('group')
    selected_groups = sorted({value for value in requested_groups if value in by_group})
    name2_options = {}
    for customer in customer_labels:
        name2 = lookup.get(customer, {}).get('name2') or 'Name 2 tidak tersedia'
        value = ' '.join(name2.split()).casefold()
        option = name2_options.setdefault(value, {'value': value, 'label': name2,
                                                   'groups': set(), 'customers': set()})
        option['groups'].add(customer_groups.get(customer, 'Tanpa Group'))
        option['customers'].add(customer)
    name2_mode = 'selected' if args.get('customer_name2_mode') == 'selected' else 'all'
    requested_name2s = {' '.join(str(value).split()).casefold()
                         for value in args.getlist('customer_name2')}
    selected_name2s = sorted(
        value for value in requested_name2s
        if value in name2_options and
        (not selected_groups or name2_options[value]['groups'].intersection(selected_groups)))
    if name2_mode == 'selected':
        selected_customers = sorted({
            customer for value in selected_name2s
            for customer in name2_options[value]['customers']
            if not selected_groups or customer_groups.get(customer) in selected_groups
        })
    else:
        selected_name2s = []
        requested_customers = args.getlist('customer')
        selected_customers = sorted({value for value in requested_customers if value in customer_labels})
    name2_filter_active = name2_mode == 'selected'
    month_text = str(args.get('customer_month', 'all'))
    if month_text != 'all' and (not re.fullmatch(r'\d{1,2}', month_text) or not 1 <= int(month_text) <= 12):
        abort(400, description='Bulan Dashboard Customer tidak valid.')
    selected_month = int(month_text) if month_text != 'all' else None
    rank_modes = {
        key: 'selected' if args.get(f'payment_rank_{key}_mode') == 'selected' else 'all'
        for key in ('year', 'month', 'group', 'name2')
    }
    available_years = {str(value) for value in years}
    payment_rank_years = sorted(
        {str(value) for value in args.getlist('payment_rank_year') if str(value) in available_years},
        reverse=True)
    payment_rank_months = sorted({int(value) for value in args.getlist('payment_rank_month')
                                  if re.fullmatch(r'\d{1,2}', str(value)) and 1 <= int(value) <= 12})
    payment_rank_groups = sorted({value for value in args.getlist('payment_rank_group')
                                  if value in by_group})
    payment_rank_name2s = sorted({
        ' '.join(str(value).split()).casefold() for value in args.getlist('payment_rank_name2')
        if ' '.join(str(value).split()).casefold() in name2_options
    })
    payment_by_name2 = defaultdict(lambda: ZERO)
    release_by_name2 = defaultdict(lambda: ZERO)
    payment_name2_labels = {}
    for customer, monthly_values in by_customer.items():
        group = customer_groups.get(customer, 'Tanpa Group')
        if rank_modes['group'] == 'selected' and group not in payment_rank_groups:
            continue
        name2 = lookup.get(customer, {}).get('name2') or 'Name 2 tidak tersedia'
        normalized_name2 = ' '.join(name2.split()).casefold()
        if rank_modes['name2'] == 'selected' and normalized_name2 not in payment_rank_name2s:
            continue
        if normalized_name2 not in name2_options:
            continue
        payment_name2_labels.setdefault(normalized_name2, name2_options[normalized_name2]['label'])
        for month_key, item in monthly_values.items():
            if rank_modes['year'] == 'selected' and month_key[:4] not in payment_rank_years:
                continue
            if rank_modes['month'] == 'selected' and int(month_key[5:]) not in payment_rank_months:
                continue
            payment_by_name2[normalized_name2] += item['payment']
            release_by_name2[normalized_name2] += item['release']
    payment_ranking = sorted(
        ({'name2': key, 'label': payment_name2_labels[key], 'payment': str(value)}
         for key, value in payment_by_name2.items() if value > ZERO),
        key=lambda item: (-Decimal(item['payment']), item['label'].casefold()))
    release_ranking = sorted(
        ({'name2': key, 'label': payment_name2_labels[key], 'release': str(value)}
         for key, value in release_by_name2.items() if value > ZERO),
        key=lambda item: (-Decimal(item['release']), item['label'].casefold()))
    if selected_groups or selected_customers or name2_filter_active:
        selected_monthly = defaultdict(lambda: {'release': ZERO, 'payment': ZERO, 'count': 0})
        eligible_customers = [customer for customer, group in customer_groups.items()
                              if (not selected_groups or group in selected_groups) and
                              (not name2_filter_active or customer in selected_customers) and
                              (not selected_customers or customer in selected_customers)]
        for customer in eligible_customers:
            for key, value in by_customer[customer].items():
                selected_monthly[key]['release'] += value['release']
                selected_monthly[key]['payment'] += value['payment']
                selected_monthly[key]['count'] += value['count']
    else:
        selected_monthly = monthly

    anchor = _opening_snapshot(db)
    if selected_groups or selected_customers or name2_filter_active:
        selected_codes = sorted({code for code, group in customer_groups.items()
                                 if (not selected_groups or group in selected_groups) and
                                 (not name2_filter_active or code in selected_customers) and
                                 (not selected_customers or code in selected_customers)})
        selected_anchor_amounts = [_customer_snapshot_amount(db, code, anchor) for code in selected_codes]
        if anchor and all(value is not None for value in selected_anchor_amounts):
            anchor = {**anchor, 'amount': sum(selected_anchor_amounts, ZERO)}
        elif anchor:
            anchor = {**anchor, 'amount': ZERO}
    opening = None
    if anchor:
        with localcontext() as context:
            context.prec = 60
            anchor_year, anchor_month = map(int, anchor['period'].split('-'))
            if anchor_year < year:
                opening = anchor['amount'] + sum(
                    (item['release'] - item['payment'] for key, item in selected_monthly.items()
                     if anchor['period'] < key < f'{year:04}-01'), ZERO)
            elif anchor_year >= year:
                opening = anchor['amount'] - sum(
                    (item['release'] - item['payment'] for key, item in selected_monthly.items()
                     if f'{year:04}-01' <= key <= anchor['period']), ZERO)

    rows = []
    previous_year = year - 1
    previous_ytd_release = previous_ytd_payment = ZERO
    ytd_release = ytd_payment = ZERO
    last_flow_period = None
    for month_number, label in enumerate(MONTHS, 1):
        if selected_month is not None and month_number != selected_month:
            continue
        key = f'{year:04}-{month_number:02}'
        item = selected_monthly.get(key)
        previous_item = selected_monthly.get(f'{previous_year:04}-{month_number:02}')
        release = item['release'] if item else None
        payment = item['payment'] if item else None
        previous_release = previous_item['release'] if previous_item else None
        previous_payment = previous_item['payment'] if previous_item else None
        if item:
            ytd_release += item['release']
            ytd_payment += item['payment']
            last_flow_period = key
        if previous_item:
            previous_ytd_release += previous_item['release']
            previous_ytd_payment += previous_item['payment']
        rows.append({'period': key, 'month': label, 'release': release, 'payment': payment,
                     'previous_release': previous_release, 'previous_payment': previous_payment,
                     'release_label': _format(release), 'payment_label': _format(payment),
                     'previous_release_label': _format(previous_release),
                     'previous_payment_label': _format(previous_payment)})

    balance_release = sum((item['release'] for key, item in selected_monthly.items()
                           if key.startswith(f'{year:04}-') and
                           (selected_month is None or int(key[5:]) <= selected_month)), ZERO)
    balance_payment = sum((item['payment'] for key, item in selected_monthly.items()
                           if key.startswith(f'{year:04}-') and
                           (selected_month is None or int(key[5:]) <= selected_month)), ZERO)
    closing = opening + balance_release - balance_payment if opening is not None else None
    return {
        'year': year, 'previous_year': previous_year, 'selected_groups': selected_groups,
        'selected_customers': selected_customers,
        'selected_group_labels': [group_labels.get(group, group) for group in selected_groups],
        'selected_customer_labels': [customer_labels.get(customer, customer)
                                     for customer in selected_customers],
        'selected_month': selected_month,
        'month_label': MONTHS[selected_month - 1] if selected_month else 'Semua Bulan',
        'group_options': sorted(
            ({'value': group, 'label': label} for group, label in group_labels.items()),
            key=lambda item: item['label'].casefold()),
        'customer_options': sorted(
            ({'value': customer, 'label': label} for customer, label in customer_labels.items()
             if not selected_groups or customer_groups.get(customer) in selected_groups),
            key=lambda item: item['label'].casefold()),
        'name2_options': sorted(
            ({'value': option['value'], 'label': option['label'],
              'groups': sorted(option['groups'])} for option in name2_options.values()),
            key=lambda item: item['label'].casefold()),
        'selected_name2s': selected_name2s, 'selected_name2_mode': name2_mode,
        'payment_ranking': payment_ranking,
        'release_ranking': release_ranking,
        'payment_rank_years': payment_rank_years, 'payment_rank_months': payment_rank_months,
        'payment_rank_groups': payment_rank_groups, 'payment_rank_name2s': payment_rank_name2s,
        'payment_rank_modes': rank_modes,
        'years': sorted(set(years + [year]), reverse=True), 'rows': rows,
        'chart': customer_chart_data(rows, year),
        'opening': opening, 'opening_label': _format(opening),
        'closing': closing, 'closing_label': _format(closing),
        'ytd_release': ytd_release, 'ytd_payment': ytd_payment,
        'previous_ytd_release': previous_ytd_release, 'previous_ytd_payment': previous_ytd_payment,
        'ytd_release_label': _format(ytd_release), 'ytd_payment_label': _format(ytd_payment),
        'previous_ytd_release_label': _format(previous_ytd_release),
        'previous_ytd_payment_label': _format(previous_ytd_payment),
        'last_flow_period': last_flow_period, 'anchor': anchor,
        'ready': source_ready, 'invalid_date': invalid_date, 'invalid_amount': invalid_amount,
        'year_query': {'customer_year': year, 'group': selected_groups,
                       'customer': selected_customers, 'customer_month': month_text},
    }


def customer_dashboard_workbook(view):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

    book = Workbook()
    sheet = book.active
    sheet.title = 'Mutasi Group Customer'
    sheet.merge_cells('A1:E1')
    sheet['A1'] = f"MUTASI GROUP CUSTOMER {view['year']}"
    sheet.merge_cells('A2:E2')
    sheet['A2'] = 'Group: ' + (', '.join(view['selected_group_labels']) if view['selected_groups'] else 'Semua Group')
    sheet.merge_cells('A3:E3')
    sheet['A3'] = f"Bulan: {view['month_label']} · Data FBL5N ALL ITEM"
    sheet.append(['Saldo awal ' + str(view['year'] - 1), view['opening'], None,
                  'Saldo akhir ' + str(view['year']), view['closing']])
    sheet.append(['BULAN', f"RELEASE {view['previous_year']}", f"PAYMENT {view['previous_year']}",
                  f"RELEASE {view['year']}", f"PAYMENT {view['year']}"])
    for row in view['rows']:
        sheet.append([row['month'], row['previous_release'], row['previous_payment'],
                      row['release'], row['payment']])
    sheet.append(['TOTAL', view['previous_ytd_release'], view['previous_ytd_payment'],
                  view['ytd_release'], view['ytd_payment']])

    green = '245B45'
    pale = 'EAF3ED'
    line = Side(style='thin', color='D8E3DC')
    for cell in sheet[1]:
        cell.fill = PatternFill('solid', fgColor=green)
        cell.font = Font(name='Arial', size=14, bold=True, color='FFFFFF')
    for row_num in (2, 3):
        sheet.cell(row_num, 1).font = Font(name='Arial', size=10, color='53695D')
    for row in sheet.iter_rows(min_row=4, max_row=sheet.max_row, max_col=5):
        for cell in row:
            cell.border = Border(bottom=line)
            cell.alignment = Alignment(horizontal='right' if cell.column > 1 else 'left', vertical='center')
            if cell.column > 1 and cell.row >= 4:
                cell.number_format = '#,##0;[Red](#,##0);–'
    for cell in sheet[5]:
        cell.fill = PatternFill('solid', fgColor=green)
        cell.font = Font(name='Arial', size=9, bold=True, color='FFFFFF')
        cell.alignment = Alignment(horizontal='center', vertical='center', wrap_text=True)
    for cell in sheet[sheet.max_row]:
        cell.fill = PatternFill('solid', fgColor=pale)
        cell.font = Font(name='Arial', size=10, bold=True, color=green)
    for column, width in {'A': 21, 'B': 22, 'C': 22, 'D': 22, 'E': 22}.items():
        sheet.column_dimensions[column].width = width
    sheet.freeze_panes = 'B6'
    sheet.auto_filter.ref = f'A5:E{sheet.max_row - 1}'
    sheet.sheet_view.showGridLines = False
    sheet.page_setup.orientation = 'landscape'
    sheet.page_setup.paperSize = sheet.PAPERSIZE_A4
    sheet.page_setup.fitToWidth = 1
    sheet.page_setup.fitToHeight = 1
    sheet.sheet_properties.pageSetUpPr.fitToPage = True
    output = io.BytesIO()
    book.save(output)
    book.close()
    output.seek(0)
    return output


def customer_dashboard_pdf(view):
    from html import escape
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_CENTER
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    output = io.BytesIO()
    page_width, _ = landscape(A4)
    document = SimpleDocTemplate(output, pagesize=landscape(A4), leftMargin=28, rightMargin=28,
                                 topMargin=24, bottomMargin=24, title='Mutasi Group Customer')
    title_style = ParagraphStyle('CustomerReportTitle', fontName='Helvetica-Bold', fontSize=14, leading=18,
                                 textColor=colors.HexColor('#173d31'))
    text_style = ParagraphStyle('CustomerReportText', fontSize=8, leading=11, textColor=colors.HexColor('#53695d'))
    header_style = ParagraphStyle('CustomerReportHeader', fontName='Helvetica-Bold', fontSize=8,
                                  leading=10, alignment=TA_CENTER, textColor=colors.white)
    groups = ', '.join(view['selected_group_labels']) if view['selected_groups'] else 'Semua Group'
    data = [[Paragraph('BULAN', header_style), Paragraph(f"RELEASE {view['previous_year']}", header_style),
             Paragraph(f"PAYMENT {view['previous_year']}", header_style),
             Paragraph(f"RELEASE {view['year']}", header_style),
             Paragraph(f"PAYMENT {view['year']}", header_style)]]
    for row in view['rows']:
        data.append([row['month'], row['previous_release_label'], row['previous_payment_label'],
                     row['release_label'], row['payment_label']])
    data.append(['TOTAL', view['previous_ytd_release_label'], view['previous_ytd_payment_label'],
                 view['ytd_release_label'], view['ytd_payment_label']])
    table = Table(data, colWidths=[page_width - 56 - 4 * 135] + [135] * 4, repeatRows=1)
    table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#245b45')),
        ('BACKGROUND', (0, 1), (-1, -2), colors.white),
        ('ROWBACKGROUNDS', (0, 1), (-1, -2), [colors.white, colors.HexColor('#f5f8f6')]),
        ('BACKGROUND', (0, -1), (-1, -1), colors.HexColor('#eaf3ed')),
        ('TEXTCOLOR', (0, -1), (-1, -1), colors.HexColor('#245b45')),
        ('FONTNAME', (0, 1), (-1, -1), 'Helvetica'),
        ('FONTSIZE', (0, 1), (-1, -1), 8),
        ('FONTNAME', (0, -1), (-1, -1), 'Helvetica-Bold'),
        ('ALIGN', (1, 1), (-1, -1), 'RIGHT'),
        ('ALIGN', (0, 0), (0, -1), 'LEFT'),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('GRID', (0, 0), (-1, -1), .35, colors.HexColor('#d9e3dc')),
        ('TOPPADDING', (0, 0), (-1, -1), 7),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 7),
        ('LEFTPADDING', (0, 0), (-1, -1), 7),
        ('RIGHTPADDING', (0, 0), (-1, -1), 7),
    ]))
    balance_text = (f"Saldo awal {view['year']}: {view['opening_label']} IDR · "
                    f"Saldo berjalan: {view['closing_label']} IDR")
    document.build([
        Paragraph(f"MUTASI GROUP CUSTOMER {view['year']}", title_style),
        Paragraph(escape(f"Group: {groups} | Bulan: {view['month_label']} | Sumber: FBL5N ALL ITEM"), text_style),
        Paragraph(escape(balance_text), text_style), Spacer(1, 12), table, Spacer(1, 8),
        Paragraph('Release = Document Type RV. Payment = Document Type AB, DZ, dan DA dengan membalik tanda Amount in local currency dari FBL5N; debit/reversal mengurangi total, sama seperti Penerimaan Transaksi DS.', text_style),
    ])
    output.seek(0)
    return output


def register_customer_dashboard(app, get_db):
    @app.get('/dashboard-customer/download.xlsx')
    def customer_dashboard_excel():
        view = make_customer_dashboard(get_db(), request.args)
        return send_file(customer_dashboard_workbook(view), as_attachment=True,
                         download_name=f"Mutasi_Group_Customer_{view['year']}.xlsx",
                         mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')

    @app.get('/dashboard-customer/print.pdf')
    def customer_dashboard_print_pdf():
        view = make_customer_dashboard(get_db(), request.args)
        return send_file(customer_dashboard_pdf(view), as_attachment=False,
                         download_name=f"Mutasi_Group_Customer_{view['year']}.pdf",
                         mimetype='application/pdf')
