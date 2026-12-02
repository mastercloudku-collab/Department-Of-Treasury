"""Annual manual DS receipt sheets with monthly totals and forecast values."""
from datetime import datetime, timezone
from decimal import Decimal
from io import BytesIO
import json
import re
import sqlite3

from flask import abort, flash, g, redirect, request, send_file, url_for
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from ds_dashboard import parse_amount


MONTHS = ('Januari', 'Februari', 'Maret', 'April', 'Mei', 'Juni', 'Juli',
          'Agustus', 'September', 'Oktober', 'November', 'Desember')
ROW_COUNT = 9
MAX_AMOUNT = Decimal('1000000000000000')


def init_manual_receipts_ds_tables(db):
    db.execute('''CREATE TABLE IF NOT EXISTS manual_ds_receipts_reports (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        year INTEGER NOT NULL UNIQUE,
        values_json TEXT NOT NULL DEFAULT '{}',
        version INTEGER NOT NULL DEFAULT 1,
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    )''')


def make_manual_receipts_ds_reports(db):
    reports = []
    for record in db.execute('SELECT id,year,values_json,version FROM manual_ds_receipts_reports ORDER BY year DESC'):
        try:
            saved = json.loads(record['values_json'] or '{}')
        except (TypeError, ValueError):
            saved = {}
        raw_rows = saved.get('rows', []) if isinstance(saved, dict) else []
        rows = []
        for index in range(ROW_COUNT):
            source_row = raw_rows[index] if index < len(raw_rows) and isinstance(raw_rows[index], dict) else {}
            months = [str(value or '') for value in source_row.get('months', [])[:12]]
            months += [''] * (12 - len(months))
            rows.append({'name': str(source_row.get('name', ''))[:120],
                         'months': months,
                         'pronose': str(source_row.get('pronose', ''))})
        reports.append({'id': record['id'], 'year': record['year'],
                        'version': record['version'], 'rows': rows})
    if not reports:
        year = datetime.now(timezone.utc).astimezone().year
        reports.append({'id': '', 'year': year, 'version': '',
                        'rows': [{'name': '', 'months': [''] * 12, 'pronose': ''}
                                 for _ in range(ROW_COUNT)]})
    return reports


def _read_form_report(report_index):
    names = request.form.getlist(f'row_name_{report_index}')
    pronoses = request.form.getlist(f'row_pronose_{report_index}')
    if len(names) != ROW_COUNT or len(pronoses) != ROW_COUNT:
        raise ValueError('Laporan harus memiliki sembilan baris Karya.')
    rows = []
    for row_index in range(ROW_COUNT):
        name = names[row_index].strip()
        if len(name) > 120:
            raise ValueError('Nama Karya maksimal 120 karakter.')
        month_values = request.form.getlist(f'month_{row_index}_{report_index}')
        if len(month_values) != 12:
            raise ValueError('Setiap baris harus memiliki 12 nilai bulanan.')
        normalized = []
        for raw in month_values:
            raw = raw.strip()
            if not raw:
                normalized.append('')
                continue
            amount = parse_amount(raw)
            if amount is None or abs(amount) > MAX_AMOUNT:
                raise ValueError('Nominal harus berupa angka yang valid.')
            normalized.append(format(amount, 'f'))
        raw_pronose = pronoses[row_index].strip()
        if raw_pronose:
            pronose = parse_amount(raw_pronose)
            if pronose is None or abs(pronose) > MAX_AMOUNT:
                raise ValueError('Nilai Pronose harus berupa angka yang valid.')
            raw_pronose = format(pronose, 'f')
        rows.append({'name': name, 'months': normalized, 'pronose': raw_pronose})
    return {'rows': rows}


def register_manual_receipts_ds(app, get_db):
    def require_access(write=False):
        if 'database_manual_penerimaan_ds' not in getattr(g, 'allowed_pages', set()):
            abort(403, description='Akun ini tidak memiliki akses ke Pengisian Manual Penerimaan DS.')
        if write and getattr(g, 'read_only', False):
            abort(403, description='Akses hanya melihat. Perubahan data tidak diizinkan.')

    @app.post('/database/manual-receipts-ds/save')
    def manual_receipts_ds_save():
        require_access(write=True)
        years = request.form.getlist('year')
        ids = request.form.getlist('row_id')
        versions = request.form.getlist('version')
        report_indices = request.form.getlist('report_index')
        try:
            if len(years) > 100:
                raise ValueError('Maksimal 100 tahun dapat disimpan sekaligus.')
            records = []
            seen_years = set()
            for index, raw_year in enumerate(years):
                report_index = int(report_indices[index]) if index < len(report_indices) else index
                raw_year = raw_year.strip()
                if not re.fullmatch(r'\d{4}', raw_year) or not 1900 <= int(raw_year) <= 9999:
                    raise ValueError('Tahun harus berisi empat angka yang valid.')
                year = int(raw_year)
                if year in seen_years:
                    raise ValueError(f'Tahun {year} muncul lebih dari sekali.')
                seen_years.add(year)
                records.append((ids[index].strip() if index < len(ids) else '',
                                versions[index].strip() if index < len(versions) else '',
                                year, json.dumps(_read_form_report(report_index), ensure_ascii=False)))

            delete_ids = request.form.getlist('delete_id')
            delete_versions = request.form.getlist('delete_version')
            if len(delete_ids) != len(delete_versions):
                raise ValueError('Versi data yang dihapus tidak tersedia. Muat ulang halaman.')
            deleted = [(int(record_id), int(version)) for record_id, version
                       in zip(delete_ids, delete_versions)]

            db = get_db()
            with db:
                db.execute('BEGIN IMMEDIATE')
                for record_id, version in deleted:
                    result = db.execute('DELETE FROM manual_ds_receipts_reports WHERE id=? AND version=?',
                                        (record_id, version))
                    if not result.rowcount:
                        abort(409, description='Laporan berubah di sesi lain. Muat ulang sebelum menghapus.')
                for record_id, version, year, values_json in records:
                    if record_id:
                        result = db.execute('''UPDATE manual_ds_receipts_reports SET year=?,values_json=?,
                            version=version+1,updated_at=CURRENT_TIMESTAMP WHERE id=? AND version=?''',
                                            (year, values_json, int(record_id), int(version or 0)))
                        if not result.rowcount:
                            abort(409, description='Laporan berubah di sesi lain. Muat ulang sebelum menyimpan.')
                    else:
                        db.execute('INSERT INTO manual_ds_receipts_reports(year,values_json) VALUES(?,?)',
                                   (year, values_json))
            flash('Pengisian Manual Penerimaan DS berhasil disimpan.', 'success')
        except ValueError as error:
            flash(str(error), 'error')
        except sqlite3.IntegrityError:
            flash('Tahun tersebut sudah ada. Edit laporan tahun yang sama.', 'error')
        return redirect(url_for('index', page='database_manual_penerimaan_ds'), code=303)

    @app.get('/database/manual-receipts-ds/download.xlsx')
    def manual_receipts_ds_download():
        require_access()
        workbook = Workbook()
        workbook.remove(workbook.active)
        header_fill = PatternFill('solid', fgColor='155E50')
        header_font = Font(bold=True, color='FFFFFF')
        border = Border(bottom=Side(style='thin', color='D7E2DC'),
                        right=Side(style='thin', color='E4EAE6'))
        for report in make_manual_receipts_ds_reports(get_db()):
            sheet = workbook.create_sheet(str(report['year']))
            sheet.append(['No', 'Karya', report['year'], *([''] * 11), 'Total', 'PRONOSE'])
            sheet.append(['', '', *MONTHS, '', ''])
            sheet.merge_cells('A1:A2')
            sheet.merge_cells('B1:B2')
            sheet.merge_cells('C1:N1')
            sheet.merge_cells('O1:O2')
            sheet.merge_cells('P1:P2')
            for cell in sheet[1] + sheet[2]:
                cell.fill, cell.font = header_fill, header_font
                cell.alignment = Alignment(horizontal='center', vertical='center')
            totals = [Decimal(0)] * 12
            grand_pronose = Decimal(0)
            for row_index, row in enumerate(report['rows'], 1):
                values = [Decimal(value) if value else None for value in row['months']]
                for month_index, value in enumerate(values):
                    if value is not None:
                        totals[month_index] += value
                pronose = Decimal(row['pronose']) if row['pronose'] else None
                if pronose is not None:
                    grand_pronose += pronose
                sheet.append([row_index, row['name'], *values,
                              sum((value for value in values if value is not None), Decimal(0)), pronose])
            sheet.append(['', 'GRAND TOTAL', *totals, sum(totals, Decimal(0)), grand_pronose])
            for row in sheet.iter_rows(min_row=1, max_row=sheet.max_row, max_col=16):
                for cell in row:
                    cell.border = border
                    if cell.row > 2 and cell.column >= 3:
                        cell.number_format = '#,##0.00;[Red](#,##0.00);0.00'
                    if cell.row == sheet.max_row:
                        cell.fill = PatternFill('solid', fgColor='EAF4EE')
                        cell.font = Font(bold=True, color='155E50')
            sheet.column_dimensions['A'].width = 7
            sheet.column_dimensions['B'].width = 24
            for column in range(3, 17):
                sheet.column_dimensions[get_column_letter(column)].width = 16
            sheet.freeze_panes = 'C3'
        output = BytesIO()
        workbook.save(output)
        output.seek(0)
        current_year = datetime.now(timezone.utc).astimezone().year
        return send_file(output, mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
                         as_attachment=True, download_name=f'Pengisian_Manual_Penerimaan_DS_{current_year}.xlsx')
