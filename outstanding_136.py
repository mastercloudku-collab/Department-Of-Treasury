"""Outstanding receivables over 136 days from FBL5N Open Item snapshots."""
import json
import re
from collections import defaultdict
from decimal import Decimal, ROUND_HALF_UP

from flask import abort

from aging_all_group import _customer_key, _soldto_lookup
from ds_dashboard import ALIASES, _cell, _date, _index, _text, parse_amount


ZERO = Decimal(0)
BILLION = Decimal('1000000000')
MONTHS = ('Jan', 'Feb', 'Mar', 'Apr', 'Mei', 'Jun', 'Jul', 'Agu', 'Sep', 'Okt', 'Nov', 'Des')
SNAPSHOT_DATES = ('Tanggal Penarikan SAP', 'Extraction Date', 'Snapshot Date',
                  'Clearing Document', 'Clearing Doc.', 'Clearing Doc', 'Dokumen Clearing')


def _format_billion(value):
    rounded = (value / BILLION).quantize(Decimal('.001'), rounding=ROUND_HALF_UP)
    return f'{rounded:,.3f}'.replace(',', '\0').replace('.', ',').replace('\0', '.')


def _percent(current, previous):
    if previous is None or previous == ZERO:
        return None
    return ((current - previous) / abs(previous) * 100).quantize(Decimal('.01'), rounding=ROUND_HALF_UP)


def _period_label(period):
    return f"{MONTHS[int(period[5:]) - 1]}'{period[2:4]}"


def make_outstanding_136(db, query_args):
    layout = db.execute('SELECT columns_json FROM data_sets WHERE dataset=?',
                        ('fbl5n_open_item',)).fetchone()
    columns = json.loads(layout[0]) if layout else []
    records = [(row[0], json.loads(row[1])) for row in db.execute(
        'SELECT id,values_json FROM data_items WHERE dataset=? ORDER BY id', ('fbl5n_open_item',))]

    amount_index = _index(columns, ALIASES['local_amount'])
    if amount_index is None:
        amount_index = _index(columns, ALIASES['amount'])
    currency_index = _index(columns, ALIASES['local_currency'])
    snapshot_indexes = [_index(columns, (name,)) for name in SNAPSHOT_DATES]
    snapshot_indexes = [index for index in snapshot_indexes if index is not None]
    arrears_index = _index(columns, ALIASES['arrears'])
    due_index = _index(columns, ALIASES['due_date'])
    customer_index = _index(columns, ALIASES['customer'])
    name_index = _index(columns, ALIASES['customer_name'])

    snapshots = defaultdict(list)
    for item_id, values in records:
        snapshot_date = next((_date(_cell(values, index)) for index in snapshot_indexes
                              if _date(_cell(values, index)) is not None), None)
        if snapshot_date:
            snapshots[snapshot_date.strftime('%Y-%m')].append((snapshot_date, item_id, values))
    periods = sorted(snapshots, reverse=True)
    selected_period = str(query_args.get('outstanding_period', '') or (periods[0] if periods else ''))
    if selected_period and not re.fullmatch(r'\d{4}-(0[1-9]|1[0-2])', selected_period):
        abort(400, description='Periode Outstanding > 136 tidak valid.')
    if selected_period not in snapshots:
        selected_period = periods[0] if periods else ''

    if not selected_period:
        compare_periods = ['', '', '']
    else:
        year, month = map(int, selected_period.split('-'))
        previous_month = f'{year - (month == 1):04}-{12 if month == 1 else month - 1:02}'
        previous_year = f'{year - 1:04}-{month:02}'
        compare_periods = [previous_year, previous_month, selected_period]

    chart_periods = []
    if selected_period:
        year, month = map(int, selected_period.split('-'))
        serial_month = (year - 1) * 12 + month - 1
        chart_periods = [f'{serial // 12 + 1:04}-{serial % 12 + 1:02}'
                         for serial in range(max(0, serial_month - 12), serial_month + 1)]
    snapshot_for_period = {}
    for period in set(compare_periods + chart_periods):
        if period and period in snapshots:
            snapshot_for_period[period] = max(record[0] for record in snapshots[period])

    name_lookup = _soldto_lookup(db)
    customer_name_aliases = ('Name 2', 'Name2', 'Customer Name 2', 'Nama 2')
    fallback_name_index = _index(columns, customer_name_aliases)

    def period_rows(period):
        result = defaultdict(lambda: {'name': '', 'total': ZERO, 'current': ZERO, '0_45': ZERO,
                                      '46_135': ZERO, '136_365': ZERO, 'over_365': ZERO})
        snapshot_date = snapshot_for_period.get(period)
        if not snapshot_date or amount_index is None:
            return result
        for record_date, item_id, values in snapshots[period]:
            if record_date != snapshot_date:
                continue
            amount = parse_amount(_cell(values, amount_index))
            if amount is None:
                continue
            currency = _text(_cell(values, currency_index)).upper()
            if currency and currency not in ('IDR', 'RP', 'RP.', 'RUPIAH'):
                continue
            raw_arrears = parse_amount(_cell(values, arrears_index)) if arrears_index is not None else None
            if raw_arrears is None:
                due = _date(_cell(values, due_index))
                if due is None:
                    continue
                raw_arrears = Decimal((snapshot_date - due).days)
            if raw_arrears < 1:
                bucket = 'current'
            elif raw_arrears < 46:
                bucket = '0_45'
            elif raw_arrears < 136:
                bucket = '46_135'
            elif raw_arrears < 366:
                bucket = '136_365'
            else:
                bucket = 'over_365'

            customer = _text(_cell(values, customer_index))
            customer_key = _customer_key(customer)
            mapped = name_lookup.get(customer_key, {})
            name = (mapped.get('name2') or _text(_cell(values, fallback_name_index)) or
                    _text(_cell(values, name_index)) or customer or 'Tanpa Nama')
            # The report is grouped by the displayed Group name, which may cover
            # multiple customer/Soldto codes. Normalize whitespace and casing so
            # formatting differences do not create duplicate visible rows.
            key = re.sub(r'\s+', ' ', name).strip().casefold() or customer_key or str(item_id)
            row = result[key]
            row['name'] = name
            row['total'] += amount
            row[bucket] += amount
        return result

    all_period_rows = {period: period_rows(period) for period in set(compare_periods + chart_periods) if period}
    current_rows = all_period_rows.get(selected_period, {})
    rows = []
    chart_groups = []
    grand = {key: ZERO for key in ('total', 'current', '0_45', '46_135', '136_365', 'over_365')}
    previous_year, previous_month, current_period = compare_periods
    available_compare_periods = set(snapshot_for_period)
    for key, values in sorted(current_rows.items(), key=lambda item: item[1]['name'].casefold()):
        for bucket in grand:
            grand[bucket] += values[bucket]
        month_row = all_period_rows.get(previous_month, {}).get(key, {})
        year_row = all_period_rows.get(previous_year, {}).get(key, {})
        month_value = (month_row.get('136_365', ZERO) + month_row.get('over_365', ZERO)
                       if previous_month in available_compare_periods else None)
        year_value = (year_row.get('136_365', ZERO) + year_row.get('over_365', ZERO)
                      if previous_year in available_compare_periods else None)
        current_value = values['136_365'] + values['over_365']
        chart_groups.append({'name': values['name'], 'index': len(rows),
                             'amounts': {bucket: str(values[bucket]) for bucket in grand},
                             'outstanding': str(current_value),
                             'mom': str(current_value - month_value) if month_value is not None else None,
                             'yoy': str(current_value - year_value) if year_value is not None else None})
        rows.append({'name': values['name'],
                     'amounts': {bucket: _format_billion(values[bucket]) for bucket in grand},
                     'profile': [_format_billion(value) if value is not None else '—'
                                 for value in (year_value, month_value, current_value)],
                     'mom': _format_billion(current_value - month_value) if month_value is not None else '—',
                     'mom_percent': _percent(current_value, month_value),
                     'mom_direction': ('up' if current_value > month_value else 'down' if current_value < month_value else 'flat') if month_value is not None else None,
                     'yoy': _format_billion(current_value - year_value) if year_value is not None else '—',
                     'yoy_percent': _percent(current_value, year_value),
                     'yoy_direction': ('up' if current_value > year_value else 'down' if current_value < year_value else 'flat') if year_value is not None else None,
                     'sort_value': current_value})

    totals = {'amounts': {bucket: _format_billion(grand[bucket]) for bucket in grand}}
    compare_totals = {}
    for period in compare_periods:
        values = all_period_rows.get(period, {})
        compare_totals[period] = (sum((row['136_365'] + row['over_365'] for row in values.values()), ZERO)
                                  if period in available_compare_periods else None)
    total_current = compare_totals.get(current_period, ZERO)
    total_month = compare_totals.get(previous_month)
    total_year = compare_totals.get(previous_year)
    totals.update({'profile': [_format_billion(compare_totals[period]) if compare_totals.get(period) is not None
                               else '—' for period in compare_periods],
                   'mom': _format_billion(total_current - total_month) if total_month is not None else '—',
                   'mom_percent': _percent(total_current, total_month),
                   'mom_direction': ('up' if total_current > total_month else 'down' if total_current < total_month else 'flat') if total_month is not None else None,
                   'yoy': _format_billion(total_current - total_year) if total_year is not None else '—',
                   'yoy_percent': _percent(total_current, total_year),
                   'yoy_direction': ('up' if total_current > total_year else 'down' if total_current < total_year else 'flat') if total_year is not None else None})

    trend = []
    for period in chart_periods:
        values = all_period_rows.get(period, {})
        trend.append({'period': period, 'label': _period_label(period),
                      'value': str(sum((row['136_365'] + row['over_365'] for row in values.values()), ZERO))
                               if period in snapshot_for_period and amount_index is not None else None})
    chart_aging = [{'key': key, 'label': label, 'value': str(grand[key])}
                   for key, label in (('current', 'Current'), ('0_45', '1–45 hari'),
                                      ('46_135', '46–135 hari'), ('136_365', '136–365 hari'), ('over_365', '>365 hari'))]
    bucket_labels = (('current', 'Current'), ('0_45', '1–45 hari'), ('46_135', '46–135 hari'),
                     ('136_365', '136–365 hari'), ('over_365', '>365 hari'))
    largest_key, largest_label = max(bucket_labels, key=lambda item: grand[item[0]])
    overdue_value = grand['136_365'] + grand['over_365']

    def share_of_total(value):
        if grand['total'] == ZERO:
            return None
        return (value / abs(grand['total']) * 100).quantize(Decimal('.01'), rounding=ROUND_HALF_UP)

    aging_conclusions = {
        'total': _format_billion(grand['total']),
        'over_136': _format_billion(overdue_value),
        'over_136_share': share_of_total(overdue_value),
        'largest_bucket': largest_label,
        'largest_value': _format_billion(grand[largest_key]),
        'largest_share': share_of_total(grand[largest_key]),
    }
    selected_snapshot = snapshot_for_period.get(selected_period)
    return {'period': selected_period, 'periods': periods,
            'period_label': f"{MONTHS[selected_snapshot.month - 1]}-{selected_snapshot.strftime('%y')}" if selected_snapshot else '—',
            'compare_labels': [_period_label(period) if period else '—' for period in compare_periods],
            'rows': rows, 'totals': totals, 'aging_conclusions': aging_conclusions,
            'source_rows': len(records),
            'charts': {'groups': chart_groups, 'aging': chart_aging, 'trend': trend,
                       'total': str(grand['total']), 'outstanding': str(total_current),
                       'mom': str(total_current - total_month) if total_month is not None else None,
                       'yoy': str(total_current - total_year) if total_year is not None else None},
            'amount_ready': amount_index is not None, 'snapshot_ready': bool(snapshot_indexes),
            'snapshot_date': selected_snapshot,
            'amount_column': columns[amount_index] if amount_index is not None else None}


def create_outstanding_136_pdf(view):
    """Create an A4 landscape PDF with aging and >136-day profile tables."""
    from html import escape
    from io import BytesIO

    from reportlab.lib import colors
    from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    page_width, _ = landscape(A4)
    margin = 28
    buffer = BytesIO()
    document = SimpleDocTemplate(
        buffer, pagesize=landscape(A4), leftMargin=margin, rightMargin=margin,
        topMargin=25, bottomMargin=28, title='OUTSTANDING > 136',
        author='SIG - Department Of Treasury',
    )
    title_style = ParagraphStyle('OutstandingTitle', fontName='Helvetica-Bold', fontSize=14,
                                 leading=17, textColor=colors.HexColor('#202329'), spaceAfter=4)
    section_style = ParagraphStyle('OutstandingSection', fontName='Helvetica-Bold', fontSize=10,
                                    leading=13, textColor=colors.HexColor('#202329'), spaceBefore=3, spaceAfter=6)
    meta_style = ParagraphStyle('OutstandingMeta', fontName='Helvetica', fontSize=8,
                                leading=11, textColor=colors.HexColor('#52616b'))
    header_style = ParagraphStyle('OutstandingHeader', fontName='Helvetica-Bold', fontSize=7.5,
                                  leading=9, textColor=colors.white, alignment=TA_CENTER)
    label_style = ParagraphStyle('OutstandingLabel', fontName='Helvetica', fontSize=7.5,
                                 leading=9, textColor=colors.HexColor('#202329'), alignment=TA_LEFT)
    number_style = ParagraphStyle('OutstandingNumber', parent=label_style, alignment=TA_RIGHT)
    bold_style = ParagraphStyle('OutstandingBold', parent=label_style, fontName='Helvetica-Bold')
    bold_number_style = ParagraphStyle('OutstandingBoldNumber', parent=number_style, fontName='Helvetica-Bold')

    def make_table(headers, rows, totals, widths):
        data = [[Paragraph(escape(str(value)), header_style) for value in headers]]
        for row in rows:
            data.append([Paragraph(escape(str(value)), label_style if index == 0 else number_style)
                         for index, value in enumerate(row)])
        data.append([Paragraph(escape(str(value)), bold_style if index == 0 else bold_number_style)
                     for index, value in enumerate(totals)])
        table = Table(data, colWidths=widths, repeatRows=1, hAlign='LEFT')
        commands = [
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#27292d')),
            ('BACKGROUND', (0, -1), (-1, -1), colors.HexColor('#e8e8e8')),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('LEFTPADDING', (0, 0), (-1, -1), 5),
            ('RIGHTPADDING', (0, 0), (-1, -1), 5),
            ('TOPPADDING', (0, 0), (-1, 0), 7),
            ('BOTTOMPADDING', (0, 0), (-1, 0), 7),
            ('TOPPADDING', (0, 1), (-1, -1), 4),
            ('BOTTOMPADDING', (0, 1), (-1, -1), 4),
            ('LINEBELOW', (0, 0), (-1, 0), .5, colors.HexColor('#15171a')),
            ('LINEBELOW', (0, 1), (-1, -1), .35, colors.HexColor('#d4d8dd')),
        ]
        for row_index in range(1, len(rows) + 1):
            if row_index % 2 == 0:
                commands.append(('BACKGROUND', (0, row_index), (-1, row_index), colors.HexColor('#f3f5f7')))
        table.setStyle(TableStyle(commands))
        return table

    snapshot = view['snapshot_date'].strftime('%d-%m-%Y') if view['snapshot_date'] else '—'
    story = [
        Paragraph('OUTSTANDING > 136', title_style),
        Paragraph(f"Sumber: FBL5N OPEN ITEM &nbsp; | &nbsp; Periode: {escape(view['period_label'])}"
                  f" &nbsp; | &nbsp; Snapshot: {escape(snapshot)} &nbsp; | &nbsp; IDR Miliar", meta_style),
        Spacer(1, 12),
        Paragraph('Saldo dan Aging per (Group)', section_style),
    ]

    usable_width = page_width - margin * 2
    first_headers = ('(Group)', 'TOTAL', 'Current', '1-45', '46-135', '136-365', '>365')
    aging_rows = [[row['name'], *(row['amounts'][key] for key in
                                   ('total', 'current', '0_45', '46_135', '136_365', 'over_365'))]
                  for row in view['rows']]
    aging_totals = ['Grand Total', *(view['totals']['amounts'][key] for key in
                                     ('total', 'current', '0_45', '46_135', '136_365', 'over_365'))]
    first_name_width = usable_width * .22
    story.append(make_table(first_headers, aging_rows, aging_totals,
                            [first_name_width] + [(usable_width - first_name_width) / 6] * 6))

    story.extend([PageBreak(), Paragraph('OUTSTANDING > 136 HARI · PERUBAHAN', title_style),
                  Paragraph(f"Periode pilihan: {escape(view['compare_labels'][2])} &nbsp; | &nbsp; "
                            f"IDR Miliar", meta_style), Spacer(1, 12)])
    compare_labels = view['compare_labels']
    profile_headers = ['(Group)', *compare_labels,
                       f'MoM Selisih ({compare_labels[2]} vs {compare_labels[1]})', 'MoM %',
                       f'YoY Selisih ({compare_labels[2]} vs {compare_labels[0]})', 'YoY %']
    profile_rows = []
    for row in view['rows']:
        profile_rows.append([row['name'], *row['profile'], row['mom'],
                             f"{row['mom_percent']}%" if row['mom_percent'] is not None else '—',
                             row['yoy'],
                             f"{row['yoy_percent']}%" if row['yoy_percent'] is not None else '—'])
    totals = view['totals']
    profile_totals = ['Grand Total', *totals['profile'], totals['mom'],
                      f"{totals['mom_percent']}%" if totals['mom_percent'] is not None else '—',
                      totals['yoy'],
                      f"{totals['yoy_percent']}%" if totals['yoy_percent'] is not None else '—']
    profile_name_width = usable_width * .19
    story.append(make_table(profile_headers, profile_rows, profile_totals,
                            [profile_name_width] + [(usable_width - profile_name_width) / 7] * 7))

    if view['rows']:
        from outstanding_charts import create_outstanding_charts
        story.extend([PageBreak(), Paragraph('GRAFIK OUTSTANDING > 136 HARI', title_style),
                      Paragraph(f"Periode: {escape(view['period_label'])} | IDR Miliar. "
                                "Tren memakai snapshot terakhir setiap bulan; bulan tanpa data tidak dianggap nol.", meta_style),
                      Spacer(1, 10), create_outstanding_charts(view['charts'], usable_width),
                      Paragraph('Peringkat menampilkan 10 group dengan saldo neto terbesar. '
                                'Nilai negatif ditampilkan di kiri nol. Rincian lengkap tersedia pada tabel laporan.', meta_style)])

    def draw_footer(canvas, doc):
        canvas.saveState()
        canvas.setFont('Helvetica', 7)
        canvas.setFillColor(colors.HexColor('#718579'))
        canvas.drawRightString(page_width - margin, 15, f'Halaman {doc.page}')
        canvas.restoreState()

    document.build(story, onFirstPage=draw_footer, onLaterPages=draw_footer)
    buffer.seek(0)
    return buffer
