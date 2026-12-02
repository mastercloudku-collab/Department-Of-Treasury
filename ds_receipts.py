"""Monthly Direct Selling receipts and Action & Prognose totals."""
import hashlib
import io
import json
import re
import unicodedata
from datetime import datetime, timedelta, timezone
from decimal import Decimal, localcontext

from flask import abort, request, send_file

from aging_all_group import _customer_key, _format_amount, _soldto_lookup
from ds_dashboard import ALIASES, _cell, _date, _index, _text, parse_amount
from po_balances import read_snapshot


MONTHS = ('Jan', 'Feb', 'Mar', 'Apr', 'Mei', 'Jun', 'Jul', 'Ags', 'Sep', 'Okt', 'Nov', 'Des')
MONTHS_LONG = ('Januari', 'Februari', 'Maret', 'April', 'Mei', 'Juni', 'Juli', 'Agustus', 'September', 'Oktober', 'November', 'Desember')
DOCUMENT_TYPES = ('AB', 'DZ', 'DA')
DATE_FIELDS = {'extraction': ('Tanggal Penarikan SAP', ('Tanggal Penarikan SAP', 'Tanggal Penarikan',
                                                       'SAP Extraction Date', 'Extraction Date'))}
ACTION_MONTHS = {
    'JANUARI': 1, 'JANUARY': 1, 'JAN': 1,
    'FEBRUARI': 2, 'FEBRUARY': 2, 'FEB': 2,
    'MARET': 3, 'MARCH': 3, 'MAR': 3,
    'APRIL': 4, 'APR': 4,
    'MEI': 5, 'MAY': 5,
    'JUNI': 6, 'JUNE': 6, 'JUN': 6,
    'JULI': 7, 'JULY': 7, 'JUL': 7,
    'AGUSTUS': 8, 'AUGUST': 8, 'AGS': 8, 'AGU': 8, 'AUG': 8,
    'SEPTEMBER': 9, 'SEPT': 9, 'SEP': 9,
    'OKTOBER': 10, 'OCTOBER': 10, 'OKT': 10, 'OCT': 10,
    'NOVEMBER': 11, 'NOV': 11,
    'DESEMBER': 12, 'DECEMBER': 12, 'DES': 12, 'DEC': 12,
}


def _action_year(value):
    raw = _text(value)
    return int(raw[:4]) if re.fullmatch(r'\d{4}(?:\.0+)?', raw) else None


def _action_month(value):
    original = _text(value)
    numeric = re.fullmatch(r'(\d{1,2})(?:\.0+)?', original)
    if numeric:
        month = int(numeric.group(1))
        return month if 1 <= month <= 12 else None
    raw = unicodedata.normalize('NFKD', original).upper()
    for token in re.findall(r'[A-Z]+', raw):
        if token in ACTION_MONTHS:
            return ACTION_MONTHS[token]
    return None


def init_receipt_tables(db):
    db.execute('''CREATE TABLE IF NOT EXISTS ds_receipt_forecasts (
        year INTEGER NOT NULL, month INTEGER NOT NULL, customer VARCHAR(255) NOT NULL,
        amount TEXT, revision INTEGER NOT NULL DEFAULT 1,
        PRIMARY KEY(year, month, customer))''')


def receipt_parameters(args):
    today = datetime.now(timezone(timedelta(hours=7))).date()
    raw_year = args.get('year', str(today.year))
    raw_month = args.get('forecast_month', str(today.month))
    if not re.fullmatch(r'\d{4}', raw_year) or not 1 <= int(raw_year) <= 9999:
        abort(400, description='Tahun tidak valid.')
    if not re.fullmatch(r'\d{1,2}', raw_month) or not 1 <= int(raw_month) <= 12:
        abort(400, description='Bulan prognose tidak valid.')
    raw_forecast_period = args.get('forecast_period', '')
    if raw_forecast_period:
        match = re.fullmatch(r'(\d{4})-(\d{2})', raw_forecast_period)
        if not match or not 1 <= int(match.group(1)) <= 9999 or not 1 <= int(match.group(2)) <= 12:
            abort(400, description='Periode prognose tidak valid.')
        forecast_year, forecast_month = int(match.group(1)), int(match.group(2))
        forecast_period_explicit = True
    else:
        forecast_year, forecast_month = int(raw_year), int(raw_month)
        forecast_period_explicit = 'forecast_month' in args
    basis = args.get('date_basis', 'extraction')
    # Old report links must also follow the SAP extraction month.
    if basis in ('posting', 'document', 'clearing'):
        basis = 'extraction'
    mode = args.get('amount_mode', 'reverse')
    if basis not in DATE_FIELDS or mode not in ('reverse', 'source'):
        abort(400, description='Acuan perhitungan tidak valid.')
    kinds = args.getlist('document_type') if args.get('types_set') == '1' or args.getlist('document_type') else list(DOCUMENT_TYPES)
    if any(kind not in DOCUMENT_TYPES for kind in kinds):
        abort(400, description='Document Type tidak valid.')
    customer = args.get('customer', '')
    if len(customer) > 2000:
        abort(400, description='Customer tidak valid.')
    return {'year': int(raw_year), 'forecast_year': forecast_year, 'forecast_month': forecast_month,
            'forecast_period': f'{forecast_year:04d}-{forecast_month:02d}',
            'forecast_period_explicit': forecast_period_explicit, 'date_basis': basis,
            'amount_mode': mode, 'document_types': [kind for kind in DOCUMENT_TYPES if kind in kinds],
            'customer': customer}


def _version(db, year, month):
    state = []
    for dataset in ('fbl5n_all_item', 'soldto_customer', 'action_prognose'):
        row = db.execute('''SELECT s.revision, COUNT(i.id), COALESCE(MAX(i.id),0),
            COALESCE(SUM(i.version),0), COALESCE(MAX(i.updated_at),'')
            FROM data_sets s LEFT JOIN data_items i ON i.dataset=s.dataset
            WHERE s.dataset=? GROUP BY s.dataset,s.revision''', (dataset,)).fetchone()
        state.append((dataset, [int(row[index]) for index in range(4)] + [row[4]] if row else None))
    return hashlib.sha256(json.dumps(state, ensure_ascii=False).encode('utf-8')).hexdigest()


def make_receipts(db, params):
    with read_snapshot(db), localcontext() as context:
        context.prec = 60
        layout = db.execute('SELECT columns_json FROM data_sets WHERE dataset=?', ('fbl5n_all_item',)).fetchone()
        columns = json.loads(layout[0]) if layout else []
        date_index = _index(columns, DATE_FIELDS[params['date_basis']][1])
        amount_index = _index(columns, ALIASES['local_amount'])
        type_index = _index(columns, ('Document Type', 'Doc Type', 'Jenis Dokumen', 'BLART'))
        customer_index = _index(columns, ALIASES['customer'])
        name2_index = _index(columns, ('Name 2', 'Name2', 'Customer Name 2', 'Nama 2'))
        name1_index = _index(columns, ALIASES['customer_name'])
        lookup = _soldto_lookup(db)
        totals = [Decimal(0) for _ in MONTHS]
        grouped = {}
        customer_names = {}
        available_years = {params['year']}
        included = source_count = invalid_date = invalid_amount = missing_mapping = 0
        for raw in db.execute('SELECT values_json FROM data_items WHERE dataset=? ORDER BY id', ('fbl5n_all_item',)):
            source_count += 1
            values = json.loads(raw[0])
            kind = _text(_cell(values, type_index)).upper()
            date = _date(_cell(values, date_index))
            if date:
                available_years.add(date.year)
            elif kind in params['document_types']:
                invalid_date += 1
            if not date or date.year != params['year']:
                continue
            customer_code = _text(_cell(values, customer_index))
            mapped = lookup.get(_customer_key(customer_code), {})
            name = (mapped.get('name2') or _text(_cell(values, name2_index)) or
                    _text(_cell(values, name1_index)) or customer_code or 'Tanpa Customer')
            customer_key = _customer_key(customer_code)
            if customer_key:
                customer_names.setdefault(customer_key, name)
            amounts = grouped.setdefault(name, [Decimal(0) for _ in MONTHS])
            if kind not in params['document_types']:
                continue
            if not mapped.get('name2'):
                missing_mapping += 1
            amount = parse_amount(_cell(values, amount_index))
            if amount is None:
                invalid_amount += 1
                continue
            if params['customer'] and name != params['customer']:
                continue
            amount = -amount if params['amount_mode'] == 'reverse' else amount
            amounts[date.month - 1] += amount
            totals[date.month - 1] += amount
            included += 1

        forecasts = {}
        forecast_periods = {}
        action_records = []
        action_layout = db.execute('SELECT columns_json FROM data_sets WHERE dataset=?',
                                   ('action_prognose',)).fetchone()
        if action_layout:
            action_columns = json.loads(action_layout[0])
            year_index = _index(action_columns, ('TAHUN', 'YEAR'))
            month_index = _index(action_columns, ('BULAN', 'MONTH'))
            group_index = _index(action_columns, ('GRUP', 'GROUP'))
            customer_action_index = _index(action_columns, ALIASES['customer'])
            prognosis_index = _index(action_columns, ('PROGNOSE', 'FORECAST', 'PROGNOSIS'))
            if None not in (year_index, month_index, customer_action_index, prognosis_index):
                for raw in db.execute('SELECT values_json FROM data_items WHERE dataset=? ORDER BY id',
                                      ('action_prognose',)):
                    values = json.loads(raw[0])
                    action_year = _action_year(_cell(values, year_index))
                    month = _action_month(_cell(values, month_index))
                    if action_year:
                        available_years.add(action_year)
                    customer_code = _text(_cell(values, customer_action_index))
                    group_name = _text(_cell(values, group_index))
                    amount = parse_amount(_cell(values, prognosis_index))
                    if not action_year or not month or not (customer_code or group_name) or amount is None:
                        continue
                    customer_key = _customer_key(customer_code) if customer_code else ''
                    period = f'{action_year:04d}-{month:02d}'
                    forecast_periods[period] = {'value': period,
                                                'label': f'{MONTHS_LONG[month - 1]} - {action_year}',
                                                'year': action_year, 'month': month}
                    action_records.append((action_year, month, customer_code, customer_key, group_name, amount))

        if not params['forecast_period_explicit'] and forecast_periods:
            selected_period = sorted(forecast_periods, reverse=True)[0]
            params['forecast_period'] = selected_period
            params['forecast_year'], params['forecast_month'] = map(int, selected_period.split('-'))

        for action_year, month, customer_code, customer_key, group_name, amount in action_records:
            if action_year != params['forecast_year'] or month != params['forecast_month']:
                continue
            name = ((lookup.get(customer_key, {}).get('name2') or customer_names.get(customer_key) or customer_code)
                    if customer_key else group_name)
            forecasts[name] = forecasts.get(name, Decimal(0)) + amount

        customers = sorted(set(grouped) | set(forecasts), key=str.casefold)
        rows = []
        forecast_total = Decimal(0)
        forecast_count = 0
        for name in customers:
            if params['customer'] and name != params['customer']:
                continue
            amounts = grouped.get(name, [Decimal(0) for _ in MONTHS])
            annual_total = sum(amounts, Decimal(0))
            forecast = forecasts.get(name)
            if forecast is not None:
                forecast_total += forecast
                forecast_count += 1
            rows.append({'customer': name, 'values': amounts,
                         'amounts': [_format_amount(value) for value in amounts],
                         'annual_total': annual_total,
                         'annual_total_label': _format_amount(annual_total),
                         'forecast': forecast,
                         'forecast_label': _format_amount(forecast) if forecast is not None else '-'})
        query = {'year': params['year'], 'forecast_period': params['forecast_period'],
                 'forecast_month': params['forecast_month'],
                 'date_basis': params['date_basis'], 'amount_mode': params['amount_mode'],
                 'types_set': '1', 'document_type': params['document_types'],
                 'customer': params['customer'] or None}
        annual_total = sum(totals, Decimal(0))
        peak_month_index = max(range(len(totals)), key=totals.__getitem__) if totals else 0
        top_customer = max(rows, key=lambda row: row['annual_total'], default=None)
        forecast_customers = [row for row in rows if row['forecast'] is not None]
        top_forecast_customer = max(forecast_customers, key=lambda row: row['forecast'], default=None)
        return {'params': params, 'query': query, 'rows': rows, 'months': MONTHS,
                'years': sorted(available_years, reverse=True), 'customers': customers,
                'forecast_periods': sorted(forecast_periods.values(), key=lambda item: item['value'], reverse=True),
                'document_types': DOCUMENT_TYPES, 'date_fields': DATE_FIELDS,
                'date_label': DATE_FIELDS[params['date_basis']][0],
                'forecast_label': f"{MONTHS[params['forecast_month'] - 1].upper()} {params['forecast_year']}",
                'totals': totals, 'total_amounts': [_format_amount(value) for value in totals],
                'annual_total': annual_total,
                'annual_total_label': _format_amount(annual_total),
                'conclusions': {
                    'annual_total': _format_amount(annual_total),
                    'peak_month': MONTHS[peak_month_index],
                    'peak_month_total': _format_amount(totals[peak_month_index]),
                    'top_customer': top_customer['customer'] if top_customer else None,
                    'top_customer_total': top_customer['annual_total_label'] if top_customer else None,
                    'forecast_total': _format_amount(forecast_total) if forecast_count else None,
                    'forecast_customer': top_forecast_customer['customer'] if top_forecast_customer else None,
                    'forecast_customer_total': top_forecast_customer['forecast_label'] if top_forecast_customer else None,
                },
                'forecast_total': forecast_total if forecast_count else None,
                'forecast_total_label': _format_amount(forecast_total) if forecast_count else '-',
                'source_count': source_count, 'included_count': included,
                'invalid_date': invalid_date, 'invalid_amount': invalid_amount,
                'missing_mapping': missing_mapping,
                'ready': date_index is not None and amount_index is not None and type_index is not None,
                'source_version': _version(db, params['forecast_year'], params['forecast_month'])}


def receipt_excel(view):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = 'Penerimaan Transaksi DS'
    title = f"REALISASI PENERIMAAN TRANSAKSI DIRECT SELLING TAHUN {view['params']['year']}"
    sheet.merge_cells('A1:O1')
    sheet['A1'] = title
    sheet['A1'].font = Font(name='Arial', bold=True, color='FFFFFF', size=11)
    sheet['A1'].fill = PatternFill('solid', fgColor='385723')
    sheet.row_dimensions[1].height = 26
    sheet.merge_cells('A3:A4')
    sheet['A3'] = 'Customer'
    sheet.merge_cells('B3:M3')
    sheet['B3'] = 'REALISASI'
    sheet.merge_cells('N3:N4')
    sheet['N3'] = 'TOTAL SETAHUN'
    sheet.merge_cells('O3:O4')
    sheet['O3'] = 'PROGNOSE\n' + view['forecast_label']
    for column, month in enumerate(MONTHS, 2):
        sheet.cell(4, column, month)
    for index, row in enumerate(view['rows'], 5):
        sheet.append([row['customer'], *row['values'], row['annual_total'], row['forecast']])
        sheet.cell(index, 1).data_type = 's'
    total_row = 5 + len(view['rows'])
    for column, value in enumerate(['Grand Total', *view['totals'], view['annual_total'], view['forecast_total']], 1):
        sheet.cell(total_row, column, value)
    for row in sheet.iter_rows(min_row=3, max_row=total_row, max_col=15):
        for cell in row:
            header = cell.row <= 4 or cell.row == total_row
            yellow = cell.column == 15
            annual_total = cell.column == 14
            fill = ('FFC000' if yellow else '363636' if header else 'DCEBE3' if annual_total else 'F2F2F2')
            color = '000000' if yellow else 'FFFFFF' if header else '285845' if annual_total else '000000'
            cell.fill = PatternFill('solid', fgColor=fill)
            cell.font = Font(name='Arial', size=9, bold=header or annual_total, color=color)
            cell.border = Border(left=Side(style='thin', color='333333'), bottom=Side(style='thin', color='333333'))
            cell.alignment = Alignment(horizontal='center' if cell.row <= 4 else 'left' if cell.column == 1 else 'right', vertical='center', wrap_text=cell.row <= 4)
            if cell.column > 1 and cell.row >= 5:
                places = '.00' if isinstance(cell.value, Decimal) and cell.value != cell.value.to_integral_value() else ''
                cell.number_format = f'#,##0{places};-#,##0{places};"-"'
    sheet.column_dimensions['A'].width = 30
    for column in range(2, 16):
        sheet.column_dimensions[get_column_letter(column)].width = 20
    sheet.freeze_panes = 'B5'
    sheet.sheet_view.showGridLines = False
    sheet.print_title_rows = '1:4'
    sheet.page_setup.orientation = 'landscape'
    sheet.page_setup.paperSize = sheet.PAPERSIZE_A4
    sheet.page_setup.fitToWidth = 1
    sheet.page_setup.fitToHeight = 0
    sheet.sheet_properties.pageSetUpPr.fitToPage = True
    metadata = workbook.create_sheet('Acuan Laporan')
    for row in [('Sumber realisasi', 'FBL5N ALL ITEM'),
                ('Total Setahun', 'Jumlah realisasi 12 bulan pada tahun laporan per customer'),
                ('Sumber prognose', 'Action & Prognose'),
                ('Periode prognose', f"TAHUN {view['params']['forecast_year']} / {MONTHS_LONG[view['params']['forecast_month'] - 1]}"),
                ('Perhitungan prognose', 'Jumlah PROGNOSE per customer untuk periode terpilih'),
                ('Tanggal realisasi', view['date_label']),
                ('Nominal', 'Amount in local currency'),
                ('Perhitungan', '-nilai sumber' if view['params']['amount_mode'] == 'reverse' else 'Nilai sumber'),
                ('Document Type', ' + '.join(view['params']['document_types'])),
                ('Customer', view['params']['customer'] or 'Semua customer')]:
        metadata.append(row)
        metadata.cell(metadata.max_row, 2).data_type = 's'
    metadata.column_dimensions['A'].width = 22
    metadata.column_dimensions['B'].width = 65
    output = io.BytesIO()
    workbook.save(output)
    output.seek(0)
    return output


def receipt_pdf(view):
    from html import escape
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_CENTER
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    output = io.BytesIO()
    document = SimpleDocTemplate(output, pagesize=landscape(A4), leftMargin=20, rightMargin=20,
                                 topMargin=20, bottomMargin=20, title='Penerimaan Transaksi DS')
    title = ParagraphStyle('ReceiptTitle', fontName='Helvetica-Bold', fontSize=10, leading=14)
    text = ParagraphStyle('ReceiptText', fontSize=7, leading=10)
    cell = ParagraphStyle('ReceiptCell', fontSize=6, leading=8)
    header = ParagraphStyle('ReceiptHeader', parent=cell, textColor=colors.white, alignment=TA_CENTER)
    yellow_header = ParagraphStyle('ReceiptForecast', parent=header, textColor=colors.black)
    data = [[Paragraph('Customer', header), Paragraph('REALISASI', header)] + [''] * 11 +
            [Paragraph('TOTAL SETAHUN', header),
             Paragraph('PROGNOSE<br/>' + escape(view['forecast_label']), yellow_header)],
            [''] + [Paragraph(month, header) for month in MONTHS] + ['', '']]
    for row in view['rows']:
        data.append([Paragraph(escape(row['customer']), cell), *row['amounts'],
                     row['annual_total_label'],
                     _format_amount(row['forecast']) if row['forecast'] is not None else '-'])
    data.append(['Grand Total', *view['total_amounts'], view['annual_total_label'], view['forecast_total_label']])
    table = Table(data, colWidths=[105] + [(landscape(A4)[0] - 145) / 14] * 14, repeatRows=2)
    table.setStyle(TableStyle([
        ('SPAN', (0, 0), (0, 1)), ('SPAN', (1, 0), (12, 0)),
        ('SPAN', (13, 0), (13, 1)), ('SPAN', (14, 0), (14, 1)),
        ('BACKGROUND', (0, 0), (-1, 1), colors.HexColor('#363636')),
        ('BACKGROUND', (0, 2), (-1, -2), colors.HexColor('#f2f2f2')),
        ('BACKGROUND', (0, -1), (-1, -1), colors.HexColor('#363636')),
        ('TEXTCOLOR', (0, -1), (-1, -1), colors.white),
        ('BACKGROUND', (14, 0), (14, -1), colors.HexColor('#ffc000')),
        ('TEXTCOLOR', (14, 0), (14, -1), colors.black),
        ('GRID', (0, 0), (-1, -1), .35, colors.black),
        ('FONTNAME', (0, 0), (-1, -1), 'Helvetica'), ('FONTSIZE', (0, 0), (-1, -1), 5.7),
        ('ALIGN', (1, 2), (-1, -1), 'RIGHT'), ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('LEFTPADDING', (0, 0), (-1, -1), 3), ('RIGHTPADDING', (0, 0), (-1, -1), 3),
        ('TOPPADDING', (0, 0), (-1, -1), 5), ('BOTTOMPADDING', (0, 0), (-1, -1), 5),
    ]))
    mode = '-nilai sumber' if view['params']['amount_mode'] == 'reverse' else 'Nilai sumber'
    document.build([
        Paragraph(f"REALISASI PENERIMAAN TRANSAKSI DIRECT SELLING TAHUN {view['params']['year']}", title),
        Paragraph(escape(f"FBL5N ALL ITEM | {view['date_label']} | {mode} dari Amount in local currency | "
                         f"Document Type: {' + '.join(view['params']['document_types'])} | "
                         f"Customer: {view['params']['customer'] or 'Semua'}"), text),
        Spacer(1, 10), table, Spacer(1, 8),
        Paragraph(f"Prognose dijumlahkan dari Action & Prognose untuk {view['forecast_label']}; "
                  'realisasi dihitung dari FBL5N ALL ITEM. Nominal dalam Rupiah (IDR).', text),
    ])
    output.seek(0)
    return output


def register_receipts(app, get_db):
    @app.get('/ds-receipts/download.xlsx')
    def ds_receipts_excel():
        view = make_receipts(get_db(), receipt_parameters(request.args))
        return send_file(receipt_excel(view), as_attachment=True,
                         download_name=f"Penerimaan_Transaksi_DS_{view['params']['year']}.xlsx",
                         mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')

    @app.get('/ds-receipts/download.pdf')
    def ds_receipts_pdf():
        view = make_receipts(get_db(), receipt_parameters(request.args))
        return send_file(receipt_pdf(view), as_attachment=True,
                         download_name=f"Penerimaan_Transaksi_DS_{view['params']['year']}_A4.pdf", mimetype='application/pdf')

    @app.get('/ds-receipts/source-version')
    def ds_receipts_version():
        params = receipt_parameters(request.args)
        with read_snapshot(get_db()):
            return {'version': _version(get_db(), params['forecast_year'], params['forecast_month'])}
