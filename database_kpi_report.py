"""Manual, period-based Direct Selling KPI report with Excel and print views."""
import io
import json
import re
from decimal import Decimal, ROUND_HALF_UP

from database_items import filter_column, parse_amount, parse_date
from kpi_monthly import source_data

from flask import abort, render_template, request, send_file
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter


PAGE = 'database_kpi_direct_selling'
MONTHS = ('Januari', 'Februari', 'Maret', 'April', 'Mei', 'Juni',
          'Juli', 'Agustus', 'September', 'Oktober', 'November', 'Desember')
MONTH_HEADERS = ('Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec')
MAIN_METRICS = ('Strategic Initiative Execution', 'Timely Task')
MAIN_TYPES = ('Target', 'Realisasi')
MAIN_HEADERS = ('Total End year', *MONTH_HEADERS)
SUMMARY_HEADERS = ('Realisasi S1', 'Target S1', 'End Year', '%SEM1', '%End Year')
CELL_PATTERN = re.compile(r'-?(?:[0-9]+(?:[.,][0-9]+)*|[.,][0-9]+)?%?\Z')


def init_kpi_report_tables(db):
    db.execute('''CREATE TABLE IF NOT EXISTS database_kpi_reports (
        year INTEGER NOT NULL CHECK(year BETWEEN 2000 AND 2100),
        month INTEGER NOT NULL CHECK(month BETWEEN 1 AND 12),
        values_json TEXT NOT NULL,
        revision INTEGER NOT NULL DEFAULT 1 CHECK(revision >= 1),
        updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        PRIMARY KEY(year, month))''')


def empty_report():
    return {'main': [[''] * len(MAIN_HEADERS) for _ in range(4)],
            'summary': [[''] * len(SUMMARY_HEADERS) for _ in range(2)]}


def report_state(db, year, month):
    row = db.execute('''SELECT values_json, revision FROM database_kpi_reports
        WHERE year=? AND month=?''', (year, month)).fetchone()
    report = json.loads(row['values_json']) if row else empty_report()
    apply_strategic_actuals(db, report, year)
    apply_timely_actuals(db, report, year)
    return {'year': year, 'month': month, 'revision': row['revision'] if row else 0,
            'report': calculate_totals(report)}


def apply_strategic_actuals(db, report, year):
    """Match Monitoring's previous-December source filter across all months."""
    source_totals, _, month_dates, _ = source_data(db)
    baseline = (year - 1, 12)
    triggers = {trigger for trigger, period in month_dates if period == baseline}
    periods = [baseline, *((year, month) for month in range(1, 13))]
    monthly = [sum((source_totals.get((trigger, period), Decimal(0))
                    for trigger in triggers), Decimal(0)) for period in periods]
    report['main'][1][1:] = [format(monthly[index] - monthly[index + 1], 'f').replace('.', ',')
                            for index in range(12)]


def apply_timely_actuals(db, report, year):
    """Sum signed ALL ITEM amounts by SAP withdrawal month for AB, DZ and DA."""
    totals = [Decimal(0) for _ in range(12)]
    schema = db.execute('SELECT columns_json FROM data_sets WHERE dataset=?',
                        ('fbl5n_all_item',)).fetchone()
    if schema:
        columns = json.loads(schema['columns_json'])
        type_index = filter_column(columns, ('Document Type', 'Doc Type'))
        amount_index = filter_column(columns, ('Amount in local currency', 'Amount in loc.curr.'))
        date_index = filter_column(columns, ('Tanggal Penarikan SAP',))
        if all(index is not None for index in (type_index, amount_index, date_index)):
            for record in db.execute('SELECT values_json FROM data_items WHERE dataset=?',
                                     ('fbl5n_all_item',)):
                values = json.loads(record['values_json'])
                if max(type_index, amount_index, date_index) >= len(values):
                    continue
                if str(values[type_index]).strip().upper() not in {'AB', 'DZ', 'DA'}:
                    continue
                snapshot = parse_date(values[date_index])
                amount = parse_amount(values[amount_index])
                if snapshot and snapshot.year == year and amount is not None:
                    totals[snapshot.month - 1] += amount
    report['main'][3][1:] = [format(abs(total), 'f').replace('.', ',') for total in totals]


def validate_report(value):
    if not isinstance(value, dict) or set(value) not in ({'main', 'summary'}, {'main', 'summary', 'summary_s2'}, {'main', 'summary', 'summary_s2', 'summary_year'}):
        raise ValueError('Format laporan tidak valid.')
    expected = (('main', 4, len(MAIN_HEADERS)), ('summary', 2, len(SUMMARY_HEADERS)))
    result = {}
    for section, row_count, column_count in expected:
        rows = value[section]
        if not isinstance(rows, list) or len(rows) != row_count:
            raise ValueError('Jumlah baris laporan tidak valid.')
        clean_rows = []
        for row in rows:
            if not isinstance(row, list) or len(row) != column_count:
                raise ValueError('Jumlah kolom laporan tidak valid.')
            clean = []
            for cell in row:
                if not isinstance(cell, str) or len(cell) > 48 or not CELL_PATTERN.fullmatch(cell.strip()):
                    raise ValueError('Isi sel harus berupa angka, tanda minus, atau kosong (maksimal 48 karakter).')
                clean.append(cell.strip())
            clean_rows.append(clean)
        result[section] = clean_rows
    return calculate_totals(result)


def parse_cell(value):
    """Convert Indonesian/English decimal text to an Excel numeric value."""
    raw = value.strip().replace(' ', '')
    if not raw or raw == '-':
        return raw
    percent = raw.endswith('%')
    if percent:
        raw = raw[:-1]
    comma, dot = raw.rfind(','), raw.rfind('.')
    if comma >= 0 and dot >= 0:
        decimal = ',' if comma > dot else '.'
        grouping = '.' if decimal == ',' else ','
        raw = raw.replace(grouping, '').replace(decimal, '.')
    elif comma >= 0:
        if raw.count(',') > 1:
            raw = raw.replace(',', '')
        else:
            raw = raw.replace(',', '.')
    elif dot >= 0 and (raw.count('.') > 1 or len(raw) - dot - 1 == 3):
        raw = raw.replace('.', '')
    try:
        number = float(raw)
    except ValueError:
        return value
    return number / 100 if percent else number


def calculate_totals(report):
    """Derive each annual total from the populated monthly cells."""
    for row in report['main']:
        values = [parse_cell(cell) for cell in row[1:]]
        numbers = [value for value in values if isinstance(value, (int, float))]
        if numbers:
            total = format(sum(numbers), '.10f').rstrip('0').rstrip('.')
            row[0] = total.replace('.', ',')
        else:
            row[0] = ''
    for section, start, end in [('summary', 1, 7), ('summary_s2', 7, 13), ('summary_year', 1, 13)]:
        report[section] = [[''] * 5 for _ in range(2)]
        for metric in range(2):
            target = report['main'][metric * 2]
            actual = report['main'][metric * 2 + 1]
            def numeric(value):
                parsed = parse_cell(value)
                return Decimal(str(parsed)) if isinstance(parsed, (int, float)) else Decimal(0)
            target_s1 = sum((numeric(value) for value in target[start:end]), Decimal(0))
            actual_s1 = sum((numeric(value) for value in actual[start:end]), Decimal(0))
            end_year = numeric(target[0])
            def text(value):
                return format(value, 'f').replace('.', ',')
            report[section][metric] = [text(actual_s1), text(target_s1), text(end_year),
                text((actual_s1 / target_s1 * 100).quantize(Decimal('1'), rounding=ROUND_HALF_UP)) + '%' if target_s1 else '',
                text((actual_s1 / end_year * 100).quantize(Decimal('1'), rounding=ROUND_HALF_UP)) + '%' if end_year else '']
    return report


def display_report_unit(state, unit):
    """Scale a report copy for display/export; storage remains in original units."""
    if unit != 'billion':
        return state
    state = json.loads(json.dumps(state))
    for section, rows in state['report'].items():
        for row in rows:
            for index, raw in enumerate(row):
                if (section.startswith('summary') and index >= 3) or raw.endswith('%'):
                    continue
                value = parse_cell(raw)
                if isinstance(value, (int, float)):
                    scaled = Decimal(str(value)) / Decimal('1000000000')
                    row[index] = format(scaled, '.2f').replace('.', ',')
    return state


def _period():
    year_text = request.args.get('year', '2026')
    month_text = request.args.get('month', '7')
    if not re.fullmatch(r'20[0-9]{2}|2100', year_text) or not re.fullmatch(r'0?[1-9]|1[0-2]', month_text):
        abort(400, description='Pilih bulan dan tahun laporan yang valid.')
    return int(year_text), int(month_text)


def register_kpi_report(app, get_db):
    @app.get('/database-kpi/report')
    def database_kpi_report_data():
        year, month = _period()
        return report_state(get_db(), year, month)

    @app.post('/database-kpi/save')
    def database_kpi_report_save():
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            return {'error': 'Isi laporan tidak valid.'}, 400
        try:
            year, month = payload.get('year'), payload.get('month')
            revision = payload.get('revision')
            if type(year) is not int or not 2000 <= year <= 2100 or type(month) is not int or not 1 <= month <= 12:
                raise ValueError('Bulan dan tahun laporan tidak valid.')
            if type(revision) is not int or revision < 0:
                raise ValueError('Versi laporan tidak valid. Muat ulang halaman lalu coba lagi.')
            report = validate_report(payload.get('report'))
            apply_strategic_actuals(get_db(), report, year)
            apply_timely_actuals(get_db(), report, year)
            calculate_totals(report)
        except ValueError as error:
            return {'error': str(error)}, 400

        db = get_db()
        with db:
            db.execute('BEGIN IMMEDIATE')
            current = db.execute('SELECT revision FROM database_kpi_reports WHERE year=? AND month=?',
                                 (year, month)).fetchone()
            current_revision = current['revision'] if current else 0
            if revision != current_revision:
                return {'error': 'Laporan berubah di tab lain. Muat ulang sebelum menyimpan.'}, 409
            serialized = json.dumps(report, ensure_ascii=False, allow_nan=False)
            if current:
                db.execute('''UPDATE database_kpi_reports SET values_json=?,revision=revision+1,
                    updated_at=CURRENT_TIMESTAMP WHERE year=? AND month=?''', (serialized, year, month))
            else:
                db.execute('''INSERT INTO database_kpi_reports(year,month,values_json,revision)
                    VALUES(?,?,?,1)''', (year, month, serialized))
            return report_state(db, year, month)

    @app.get('/database-kpi/view')
    def database_kpi_report_view():
        year, month = _period()
        state = display_report_unit(report_state(get_db(), year, month), request.args.get('unit'))
        return render_template('database_kpi_report_view.html', state=state, month_name=MONTHS[month - 1],
                               main_metrics=MAIN_METRICS, main_types=MAIN_TYPES,
                               main_headers=MAIN_HEADERS, summary_headers=SUMMARY_HEADERS,
                               print_on_load=request.args.get('print') == '1',
                               unit_label='Miliar' if request.args.get('unit') == 'billion' else 'Nilai asli tanpa Rp')

    @app.get('/database-kpi/excel')
    def database_kpi_report_excel():
        year, month = _period()
        state = display_report_unit(report_state(get_db(), year, month), request.args.get('unit'))
        workbook = Workbook()
        sheet = workbook.active
        sheet.title = f'KPI {month:02d}-{year}'
        end_column = 2 + len(MAIN_HEADERS)
        sheet.merge_cells(start_row=1, start_column=1, end_row=1, end_column=end_column)
        sheet['A1'] = f'LAPORAN PENCAPAIAN KINERJA DIRECT SELLING {year}'
        sheet.merge_cells(start_row=2, start_column=1, end_row=2, end_column=end_column)
        sheet['A2'] = f'KPI OTOBOS & TIMELY {year}'
        sheet.merge_cells(start_row=3, start_column=1, end_row=3, end_column=end_column)
        sheet['A3'] = '(Miliar)' if request.args.get('unit') == 'billion' else '(Nilai asli tanpa Rp)'
        blue = PatternFill('solid', fgColor='087BC1')
        orange = PatternFill('solid', fgColor='C95A0B')
        peach = PatternFill('solid', fgColor='F7B787')
        yellow = PatternFill('solid', fgColor='FFFF00')
        pale_blue = PatternFill('solid', fgColor='C5DDF1')
        white_bold = Font(name='Arial', size=10, bold=True, color='FFFFFF')
        thin_gray = Side(style='thin', color='D5D5D5')
        for cell in ('A1', 'A2', 'A3'):
            sheet[cell].font = Font(name='Arial', size=12 if cell == 'A1' else 10, bold=True,
                                    color='162A36')
        headers = ('KETERANGAN', 'Jenis', *MAIN_HEADERS)
        for column, label in enumerate(headers, 1):
            cell = sheet.cell(5, column, label)
            cell.fill = blue
            cell.font = white_bold
            cell.alignment = Alignment(horizontal='center', vertical='center', wrap_text=True)
        for row_index, metric in enumerate(MAIN_METRICS):
            start = 6 + row_index * 2
            sheet.merge_cells(start_row=start, start_column=1, end_row=start + 1, end_column=1)
            metric_cell = sheet.cell(start, 1, metric)
            metric_cell.fill = pale_blue
            metric_cell.font = Font(name='Arial', size=9, bold=True)
            metric_cell.alignment = Alignment(vertical='center', wrap_text=True)
            for type_index, type_name in enumerate(MAIN_TYPES):
                row = start + type_index
                type_cell = sheet.cell(row, 2, type_name)
                type_cell.fill = peach if type_name == 'Target' else yellow
                type_cell.font = Font(name='Arial', size=9, bold=(type_name == 'Realisasi'))
                for column, raw in enumerate(state['report']['main'][row - 6], 3):
                    cell = sheet.cell(row, column, f'=SUM(D{row}:O{row})' if column == 3 else parse_cell(raw))
                    cell.number_format = '0%' if raw.endswith('%') else '#,##0.00;[Red]-#,##0.00;0'
                    cell.fill = yellow if type_name == 'Realisasi' else pale_blue
        for row in sheet.iter_rows(min_row=5, max_row=9, min_col=1, max_col=end_column):
            for cell in row:
                cell.border = Border(bottom=thin_gray, right=thin_gray)
                cell.alignment = cell.alignment.copy(horizontal=cell.alignment.horizontal or 'center',
                                                      vertical='center', wrap_text=True)
        for section, summary_row, semester in [('summary', 12, 'S1'), ('summary_s2', 17, 'S2'), ('summary_year', 22, 'S1 + S2')]:
            summary_headers = (f'Indikator KPI {semester}', *(label.replace('S1', semester).replace('SEM1', 'SEM2' if semester == 'S2' else ('Capaian' if semester == 'S1 + S2' else 'SEM1')) for label in SUMMARY_HEADERS))
            for column, label in enumerate(summary_headers, 1):
                cell = sheet.cell(summary_row, column, label)
                cell.fill = orange
                cell.font = white_bold
                cell.alignment = Alignment(horizontal='center', vertical='center', wrap_text=True)
            for metric_index, metric in enumerate(MAIN_METRICS):
                row = summary_row + 1 + metric_index
                sheet.cell(row, 1, metric)
                sheet.cell(row, 1).fill = orange
                sheet.cell(row, 1).font = white_bold
                for column, raw in enumerate(state['report'][section][metric_index], 2):
                    cell = sheet.cell(row, column, parse_cell(raw))
                    cell.fill = orange
                    cell.font = white_bold
                    cell.number_format = '0%' if raw.endswith('%') else '#,##0.00;[Red]-#,##0.00;0'
            for row in sheet.iter_rows(min_row=summary_row, max_row=summary_row + 2, min_col=1, max_col=6):
                for cell in row:
                    cell.border = Border(bottom=thin_gray, right=thin_gray)
        sheet.column_dimensions['A'].width = 34
        sheet.column_dimensions['B'].width = 14
        for column in range(3, end_column + 1):
            sheet.column_dimensions[get_column_letter(column)].width = 13
        for column in range(2, 7):
            sheet.column_dimensions[get_column_letter(column)].width = 18 if column == 1 else 15
        sheet.row_dimensions[5].height = 32
        sheet.freeze_panes = 'C6'
        sheet.sheet_view.showGridLines = False
        sheet.print_title_rows = '1:5'
        sheet.sheet_properties.pageSetUpPr.fitToPage = True
        sheet.page_setup.orientation = 'landscape'
        sheet.page_setup.paperSize = sheet.PAPERSIZE_A4
        sheet.page_setup.fitToWidth = 1
        sheet.page_setup.fitToHeight = 1
        sheet.print_area = f'A1:{get_column_letter(end_column)}24'
        output = io.BytesIO()
        workbook.save(output)
        output.seek(0)
        return send_file(output, mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
                         as_attachment=True, download_name=f'data-base-kpi-{year}-{month:02d}.xlsx')
