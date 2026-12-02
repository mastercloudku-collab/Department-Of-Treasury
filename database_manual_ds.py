"""Editable annual manual Direct Selling report sheets."""
from datetime import datetime, timezone
from decimal import Decimal
from io import BytesIO
import re
import sqlite3

from flask import abort, flash, g, redirect, request, send_file, url_for
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from ds_dashboard import parse_amount


MONTHS = ('Januari', 'Februari', 'Maret', 'April', 'Mei', 'Juni', 'Juli',
          'Agustus', 'September', 'Oktober', 'November', 'Desember')
REPORT_ROWS = (
    ('beginning_balance', 'Beginning Balance'),
    ('payment_clearing', 'Payment & Clearing'),
    ('balance_after', 'Balance After'),
    ('new_invoice', 'New Invoice'),
    ('ending_balance', 'Ending Balance'),
)


def init_manual_ds_tables(db):
    db.execute('''CREATE TABLE IF NOT EXISTS manual_ds_reports (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        year INTEGER NOT NULL UNIQUE,
        values_json TEXT NOT NULL DEFAULT '{}',
        version INTEGER NOT NULL DEFAULT 1,
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    )''')


def make_manual_ds_reports(db):
    import json
    reports = []
    for record in db.execute('SELECT id,year,values_json,version FROM manual_ds_reports ORDER BY year DESC'):
        try:
            values = json.loads(record['values_json'] or '{}')
        except (TypeError, ValueError):
            values = {}
        normalized = {}
        for key, _label in REPORT_ROWS:
            months = values.get(key, []) if isinstance(values, dict) else []
            normalized[key] = [str(value or '') for value in months[:12]]
            normalized[key] += [''] * (12 - len(normalized[key]))
        manual_flags = values.get('beginning_balance_manual') if isinstance(values, dict) else None
        if not isinstance(manual_flags, list):
            manual_flags = [bool(value) for value in normalized['beginning_balance']]
        normalized['beginning_balance_manual'] = [bool(value) for value in manual_flags[:12]]
        normalized['beginning_balance_manual'] += [False] * (12 - len(normalized['beginning_balance_manual']))
        ending_flags = values.get('ending_balance_manual') if isinstance(values, dict) else None
        if not isinstance(ending_flags, list):
            ending_flags = [False] * 12
        normalized['ending_balance_manual'] = [bool(value) for value in ending_flags[:12]]
        normalized['ending_balance_manual'] += [False] * (12 - len(normalized['ending_balance_manual']))
        after_flags = values.get('balance_after_manual') if isinstance(values, dict) else None
        if not isinstance(after_flags, list):
            after_flags = [False] * 12
        normalized['balance_after_manual'] = [bool(value) for value in after_flags[:12]]
        normalized['balance_after_manual'] += [False] * (12 - len(normalized['balance_after_manual']))
        reports.append({'id': record['id'], 'year': record['year'],
                        'version': record['version'], **normalized})
    if not reports:
        reports.append({'id': '', 'year': datetime.now(timezone.utc).astimezone().year,
                        'version': '', 'beginning_balance_manual': [False] * 12,
                        'ending_balance_manual': [False] * 12,
                        'balance_after_manual': [False] * 12,
                        **{field: [''] * 12 for field, _label in REPORT_ROWS}})
    return reports


def register_manual_ds(app, get_db):
    def require_access(write=False):
        if 'database_manual_ds' not in getattr(g, 'allowed_pages', set()):
            abort(403, description='Akun ini tidak memiliki akses ke Pengisian Manual Laporan DS.')
        if write and getattr(g, 'read_only', False):
            abort(403, description='Akses hanya melihat. Perubahan data tidak diizinkan.')

    @app.post('/database/manual-ds/save')
    def manual_ds_save():
        require_access(write=True)
        import json
        db = get_db()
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
                values = {}
                for field, _label in REPORT_ROWS:
                    cells = request.form.getlist(f'{field}_{report_index}')
                    if len(cells) != 12:
                        raise ValueError('Setiap baris laporan harus memiliki 12 nilai bulanan.')
                    normalized = []
                    for raw in cells:
                        raw = raw.strip()
                        if not raw:
                            normalized.append('')
                            continue
                        amount = parse_amount(raw)
                        if amount is None or abs(amount) > Decimal('1000000000000000'):
                            raise ValueError('Nominal harus berupa angka yang valid.')
                        normalized.append(format(amount, 'f'))
                    values[field] = normalized
                raw_manual_flags = request.form.getlist(f'beginning_balance_manual_{report_index}')
                if len(raw_manual_flags) != 12 or any(value not in ('0', '1') for value in raw_manual_flags):
                    raise ValueError('Status saldo awal otomatis/manual tidak valid. Muat ulang halaman.')
                manual_flags = [value == '1' for value in raw_manual_flags]
                values['beginning_balance_manual'] = manual_flags
                raw_ending_flags = request.form.getlist(f'ending_balance_manual_{report_index}')
                if len(raw_ending_flags) != 12 or any(value not in ('0', '1') for value in raw_ending_flags):
                    raise ValueError('Status saldo akhir otomatis/manual tidak valid. Muat ulang halaman.')
                ending_flags = [value == '1' for value in raw_ending_flags]
                values['ending_balance_manual'] = ending_flags
                raw_after_flags = request.form.getlist(f'balance_after_manual_{report_index}')
                if len(raw_after_flags) != 12 or any(value not in ('0', '1') for value in raw_after_flags):
                    raise ValueError('Status Balance After otomatis/manual tidak valid. Muat ulang halaman.')
                after_flags = [value == '1' for value in raw_after_flags]
                values['balance_after_manual'] = after_flags
                for month in range(12):
                    if not manual_flags[month]:
                        previous_ending = values['ending_balance'][month - 1] if month > 0 else ''
                        values['beginning_balance'][month] = previous_ending
                    beginning = Decimal(values['beginning_balance'][month] or '0')
                    payment = Decimal(values['payment_clearing'][month] or '0')
                    new_invoice = Decimal(values['new_invoice'][month] or '0')
                    if after_flags[month]:
                        pass
                    elif values['beginning_balance'][month] or values['payment_clearing'][month]:
                        values['balance_after'][month] = format(beginning - payment, 'f')
                    else:
                        values['balance_after'][month] = ''
                    if ending_flags[month]:
                        pass
                    elif values['balance_after'][month] or values['new_invoice'][month]:
                        balance_after = Decimal(values['balance_after'][month] or '0')
                        values['ending_balance'][month] = format(balance_after + new_invoice, 'f')
                    else:
                        values['ending_balance'][month] = ''
                records.append((ids[index].strip() if index < len(ids) else '',
                                versions[index].strip() if index < len(versions) else '',
                                year, json.dumps(values, ensure_ascii=False)))

            deleted = []
            delete_ids = request.form.getlist('delete_id')
            delete_versions = request.form.getlist('delete_version')
            if len(delete_ids) != len(delete_versions):
                raise ValueError('Versi data yang dihapus tidak tersedia. Muat ulang halaman.')
            for raw_id, raw_version in zip(delete_ids, delete_versions):
                deleted.append((int(raw_id), int(raw_version)))

            with db:
                db.execute('BEGIN IMMEDIATE')
                for record_id, version in deleted:
                    result = db.execute('DELETE FROM manual_ds_reports WHERE id=? AND version=?',
                                        (record_id, version))
                    if not result.rowcount:
                        abort(409, description='Laporan berubah di sesi lain. Muat ulang halaman sebelum menghapus.')
                for record_id, version, year, values_json in records:
                    if record_id:
                        result = db.execute('''UPDATE manual_ds_reports SET year=?,values_json=?,
                            version=version+1,updated_at=CURRENT_TIMESTAMP WHERE id=? AND version=?''',
                                            (year, values_json, int(record_id), int(version or 0)))
                        if not result.rowcount:
                            abort(409, description='Laporan berubah di sesi lain. Muat ulang halaman sebelum menyimpan.')
                    else:
                        db.execute('INSERT INTO manual_ds_reports(year,values_json) VALUES(?,?)',
                                   (year, values_json))
            flash('Laporan DS manual berhasil disimpan.', 'success')
        except ValueError as error:
            flash(str(error), 'error')
        except sqlite3.IntegrityError:
            flash('Tahun tersebut sudah ada. Edit laporan tahun yang sama.', 'error')
        return redirect(url_for('index', page='database_manual_ds'), code=303)

    @app.get('/database/manual-ds/download.xlsx')
    def manual_ds_download():
        require_access()
        workbook = Workbook()
        workbook.remove(workbook.active)
        header_fill = PatternFill('solid', fgColor='155E50')
        header_font = Font(bold=True, color='FFFFFF')
        border = Border(bottom=Side(style='thin', color='D7E2DC'),
                        right=Side(style='thin', color='E4EAE6'))
        for report in make_manual_ds_reports(get_db()):
            sheet = workbook.create_sheet(str(report['year']))
            sheet.append(['TAHUN', report['year']])
            sheet.append(['Indikator', *MONTHS])
            for cell in sheet[2]:
                cell.fill, cell.font = header_fill, header_font
                cell.alignment = Alignment(horizontal='center', vertical='center')
            for row_index, (field, label) in enumerate(REPORT_ROWS, start=3):
                sheet.cell(row_index, 1, label)
                for month_index, value in enumerate(report[field], start=2):
                    cell = sheet.cell(row_index, month_index, float(Decimal(value)) if value else None)
                    cell.number_format = '#,##0.##;[Red]-#,##0.##'
            for row in sheet.iter_rows(min_row=1, max_row=2 + len(REPORT_ROWS), max_col=13):
                for cell in row:
                    cell.border = border
                    cell.alignment = Alignment(vertical='center')
            sheet.column_dimensions['A'].width = 24
            for column in range(2, 14):
                sheet.column_dimensions[get_column_letter(column)].width = 15
            sheet.freeze_panes = 'B3'
        if not workbook.sheetnames:
            sheet = workbook.create_sheet('Laporan DS')
            sheet.append(['Belum ada data laporan'])
        output = BytesIO()
        workbook.save(output)
        output.seek(0)
        year_name = datetime.now(timezone.utc).astimezone().year
        return send_file(output, mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
                         as_attachment=True, download_name=f'Pengisian_Manual_Laporan_DS_{year_name}.xlsx')
