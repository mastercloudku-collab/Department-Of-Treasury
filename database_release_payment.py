"""Manual annual Release versus Payment sheets."""
from datetime import datetime, timezone
from decimal import Decimal
from io import BytesIO
import json
import re
import sqlite3

from flask import abort, flash, g, redirect, request, send_file, url_for
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

from ds_dashboard import parse_amount


MONTHS = ('Januari', 'Februari', 'Maret', 'April', 'Mei', 'Juni',
          'Juli', 'Agustus', 'September', 'Oktober', 'November', 'Desember')
MAX_ROWS = 300
MAX_AMOUNT = Decimal('1000000000000000')


def init_release_payment_tables(db):
    db.execute('''CREATE TABLE IF NOT EXISTS manual_release_payment (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        year INTEGER NOT NULL,
        group_name TEXT NOT NULL,
        customer TEXT NOT NULL,
        values_json TEXT NOT NULL DEFAULT '{}',
        version INTEGER NOT NULL DEFAULT 1,
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        UNIQUE(year, group_name, customer)
    )''')


def make_release_payment_records(db):
    records = []
    for row in db.execute('''SELECT id,year,group_name,customer,values_json,version
                             FROM manual_release_payment
                             ORDER BY year DESC,group_name,customer,id'''):
        try:
            values = json.loads(row['values_json'] or '{}')
        except (TypeError, ValueError):
            values = {}
        months = values.get('months', []) if isinstance(values, dict) else []
        normalized = []
        for item in months[:12]:
            item = item if isinstance(item, dict) else {}
            normalized.append({'release': str(item.get('release') or ''),
                               'payment': str(item.get('payment') or ''),
                               'percent': str(item.get('percent') or '')})
        normalized += [{'release': '', 'payment': '', 'percent': ''} for _ in range(12 - len(normalized))]
        records.append({'id': row['id'], 'version': row['version'], 'year': row['year'],
                        'group': row['group_name'], 'customer': row['customer'],
                        'opening': str(values.get('opening') or ''),
                        'total_percent': str(values.get('total_percent') or ''),
                        'months': normalized})
    if not records:
        records.append({'id': '', 'version': '',
                        'year': datetime.now(timezone.utc).astimezone().year,
                        'group': '', 'customer': '', 'opening': '', 'total_percent': '',
                        'months': [{'release': '', 'payment': '', 'percent': ''} for _ in MONTHS]})
    # Carry each customer's closing balance into the following year's opening
    # balance. This is derived from the saved prior-year sheet, so edits to that
    # sheet are reflected the next time the database page is loaded.
    prior_closings = {}
    for record in records:
        if not record['group'] or not record['customer']:
            continue
        summary = _summary(record)
        key = (record['year'], record['group'].strip().casefold(),
               record['customer'].strip().casefold())
        prior_closings[key] = summary['closing_value']
    for record in records:
        if not record['group'] or not record['customer']:
            continue
        prior = prior_closings.get((record['year'] - 1,
                                    record['group'].strip().casefold(),
                                    record['customer'].strip().casefold()))
        if prior is not None:
            record['opening'] = prior
    years = sorted({record['year'] for record in records}, reverse=True)
    summaries = [_summary(record) for record in records]
    return {'records': records, 'years': years, 'summaries': summaries}


def make_release_payment_dashboard(db):
    data = make_release_payment_records(db)
    monthly_rows = []
    for record, summary in zip(data['records'], data['summaries']):
        if not record['group'] and not record['customer']:
            continue
        total_release = sum(summary['releases'], Decimal(0))
        total_payment = sum(summary['payments'], Decimal(0))
        percent = record['total_percent']
        if not percent:
            percent = format((total_payment - total_release) / total_release * 100, 'f') if total_release else '0'
        monthly_rows.append({
            'year': record['year'], 'group': record['group'], 'customer': record['customer'],
            'opening': str(Decimal(record['opening'] or '0')),
            'release': str(total_release),
            'payment': str(total_payment),
            'closing': summary['closing_value'], 'percent': percent,
            'months': [{'release': str(Decimal(month['release'] or '0')),
                        'payment': str(Decimal(month['payment'] or '0')),
                        'percent': month['percent']} for month in record['months']],
        })
    return {'years': sorted({row['year'] for row in monthly_rows}, reverse=True),
            'records': monthly_rows}


def _parse_number(raw, label, *, percentage=False):
    raw = (raw or '').strip()
    if not raw:
        return ''
    value = parse_amount(raw)
    if value is None or abs(value) > MAX_AMOUNT or (percentage and abs(value) > Decimal('1000000')):
        raise ValueError(f'{label} harus berupa angka yang valid.')
    return format(value, 'f')


def _display(value):
    if value is None or value == '':
        return '—'
    amount = Decimal(str(value))
    if amount == 0:
        return '—'
    places = 3 if amount != amount.to_integral_value() else 0
    return f'{amount:,.{places}f}'.replace(',', '\0').replace('.', ',').replace('\0', '.')


def _summary(record):
    releases = [Decimal(item['release'] or '0') for item in record['months']]
    payments = [Decimal(item['payment'] or '0') for item in record['months']]
    total_release, total_payment = sum(releases, Decimal(0)), sum(payments, Decimal(0))
    opening = Decimal(record['opening'] or '0')
    closing = opening + total_release - total_payment
    total_percent = Decimal(record['total_percent'] or '0')
    return {'releases': releases, 'payments': payments,
            'total_release': _display(total_release), 'total_payment': _display(total_payment),
            'opening': _display(record['opening']), 'closing': _display(closing),
            'closing_value': format(closing, 'f'), 'total_percent': _display(total_percent)}


def register_release_payment(app, get_db):
    def require_access(write=False):
        if 'database_release_payment' not in getattr(g, 'allowed_pages', set()):
            abort(403, description='Akun ini tidak memiliki akses ke Release Vs Payment.')
        if write and getattr(g, 'read_only', False):
            abort(403, description='Akses hanya melihat. Perubahan data tidak diizinkan.')

    @app.post('/database/release-payment/save')
    def release_payment_save():
        require_access(write=True)
        db = get_db()
        try:
            indices = request.form.getlist('report_index')
            if len(indices) > MAX_ROWS:
                raise ValueError(f'Maksimal {MAX_ROWS} baris dapat disimpan sekaligus.')
            records, duplicate_keys = [], set()
            for index in indices:
                year_text = request.form.get(f'year_{index}', '').strip()
                group = request.form.get(f'group_{index}', '').strip()[:160]
                customer = request.form.get(f'customer_{index}', '').strip()[:200]
                opening = request.form.get(f'opening_{index}', '').strip()
                total_percent = request.form.get(f'total_percent_{index}', '').strip()
                release_cells = request.form.getlist(f'release_{index}')
                payment_cells = request.form.getlist(f'payment_{index}')
                percent_cells = request.form.getlist(f'percent_{index}')
                row_id = request.form.get(f'row_id_{index}', '').strip()
                version = request.form.get(f'version_{index}', '').strip()
                if not any((group, customer, opening, total_percent,
                            *(release_cells + payment_cells + percent_cells))):
                    continue
                if not re.fullmatch(r'\d{4}', year_text) or not 1900 <= int(year_text) <= 9999:
                    raise ValueError('Tahun harus berisi empat angka yang valid.')
                year = int(year_text)
                if not group or not customer:
                    raise ValueError('Group dan Customer wajib diisi pada setiap baris.')
                if not (len(release_cells) == len(payment_cells) == len(percent_cells) == 12):
                    raise ValueError('Setiap baris harus memiliki 12 nilai Release, Payment, dan %.')
                key = (year, group.casefold(), customer.casefold())
                if key in duplicate_keys:
                    raise ValueError('Group dan Customer yang sama tidak boleh diulang pada tahun yang sama.')
                duplicate_keys.add(key)
                opening = _parse_number(opening, 'Saldo awal')
                total_percent = _parse_number(total_percent, 'Persentase total', percentage=True)
                months = []
                for month, (release, payment, percent) in enumerate(
                        zip(release_cells, payment_cells, percent_cells), 1):
                    months.append({'release': _parse_number(release, f'Release {MONTHS[month - 1]}'),
                                   'payment': _parse_number(payment, f'Payment {MONTHS[month - 1]}'),
                                   'percent': _parse_number(percent, f'% {MONTHS[month - 1]}', percentage=True)})
                values = json.dumps({'opening': opening, 'total_percent': total_percent,
                                     'months': months}, ensure_ascii=False)
                records.append((row_id, version, year, group, customer, values))

            delete_ids = request.form.getlist('delete_id')
            delete_versions = request.form.getlist('delete_version')
            if len(delete_ids) != len(delete_versions):
                raise ValueError('Versi data yang dihapus tidak tersedia. Muat ulang halaman.')
            with db:
                db.execute('BEGIN IMMEDIATE')
                for raw_id, raw_version in zip(delete_ids, delete_versions):
                    result = db.execute('DELETE FROM manual_release_payment WHERE id=? AND version=?',
                                        (int(raw_id), int(raw_version)))
                    if not result.rowcount:
                        abort(409, description='Data berubah di sesi lain. Muat ulang halaman sebelum menghapus.')
                for row_id, version, year, group, customer, values in records:
                    if row_id:
                        result = db.execute('''UPDATE manual_release_payment SET year=?,group_name=?,customer=?,
                            values_json=?,version=version+1,updated_at=CURRENT_TIMESTAMP WHERE id=? AND version=?''',
                                            (year, group, customer, values, int(row_id), int(version or 0)))
                        if not result.rowcount:
                            abort(409, description='Data berubah di sesi lain. Muat ulang halaman sebelum menyimpan.')
                    else:
                        db.execute('''INSERT INTO manual_release_payment(year,group_name,customer,values_json)
                                      VALUES(?,?,?,?)''', (year, group, customer, values))
            flash('Data Release Vs Payment berhasil disimpan.', 'success')
        except ValueError as error:
            flash(str(error), 'error')
        except sqlite3.IntegrityError:
            flash('Group dan Customer tersebut sudah tersimpan untuk tahun ini.', 'error')
        return redirect(url_for('index', page='database_release_payment', new='1'), code=303)

    @app.get('/database/release-payment/download.xlsx')
    def release_payment_download():
        require_access()
        data = make_release_payment_records(get_db())
        workbook = Workbook()
        workbook.remove(workbook.active)
        header_fill = PatternFill('solid', fgColor='34383D')
        header_font = Font(name='Arial', bold=True, color='FFFFFF')
        border = Border(bottom=Side(style='thin', color='D7DEDA'),
                        right=Side(style='thin', color='E4EAE6'))
        used_names = set()
        for record in data['records']:
            base = re.sub(r'[\\/*?:\[\]]', '-', f"{record['year']}-{record['group']}")[:31] or 'Release Payment'
            name, suffix = base, 2
            while name.casefold() in used_names:
                name = f'{base[:27]}-{suffix}'
                suffix += 1
            used_names.add(name.casefold())
            sheet = workbook.create_sheet(name)
            summary = _summary(record)
            sheet.append(['Tahun', record['year']])
            sheet.append(['Group', record['group']])
            sheet.append(['Customer', record['customer']])
            sheet.append([f"Saldo {record['year'] - 1}", float(Decimal(record['opening'])) if record['opening'] else None])
            sheet.append(['BULAN', 'RELEASE', 'PAYMENT', '%'])
            for month, label in enumerate(MONTHS):
                item = record['months'][month]
                sheet.append([label,
                              float(Decimal(item['release'])) if item['release'] else None,
                              float(Decimal(item['payment'])) if item['payment'] else None,
                              float(Decimal(item['percent'])) if item['percent'] else None])
            total_row = 18
            sheet.cell(total_row, 1, 'TOTAL')
            sheet.cell(total_row, 2, float(sum(summary['releases'], Decimal(0))))
            sheet.cell(total_row, 3, float(sum(summary['payments'], Decimal(0))))
            sheet.cell(total_row, 4, float(Decimal(record['total_percent'])) if record['total_percent'] else None)
            sheet.cell(20, 2, f"Saldo {record['year']}")
            sheet.cell(20, 3, float(Decimal(summary['closing_value'])))
            for cell in sheet[5]:
                cell.fill, cell.font = header_fill, header_font
            for row in sheet.iter_rows(min_row=1, max_row=20, max_col=4):
                for cell in row:
                    cell.border = border
                    cell.alignment = Alignment(vertical='center', horizontal='right' if cell.column > 1 else 'left')
                    if cell.row >= 6 and cell.column in (2, 3):
                        cell.number_format = '#,##0.00;[Red](#,##0.00);-'
                    if cell.column == 4 and cell.row >= 6:
                        cell.number_format = '0.00"%"'
            for column, width in zip('ABCD', (22, 20, 20, 14)):
                sheet.column_dimensions[column].width = width
            sheet.freeze_panes = 'B6'
        if not workbook.sheetnames:
            workbook.create_sheet('Release Vs Payment')
        output = BytesIO()
        workbook.save(output)
        output.seek(0)
        return send_file(output, mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
                         as_attachment=True, download_name='Release_Vs_Payment.xlsx')
