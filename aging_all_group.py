"""Aging by customer group, sourced from FBL5N Open Item."""
import hashlib
import json
import re
import unicodedata
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

from flask import abort

from ds_dashboard import ALIASES, _cell, _date, _index, _source, _text, parse_amount
from po_balances import read_snapshot


ZERO = Decimal(0)
MONTHS = ('Januari', 'Februari', 'Maret', 'April', 'Mei', 'Juni',
          'Juli', 'Agustus', 'September', 'Oktober', 'November', 'Desember')
BUCKETS = ('total', 'current', '0_45', '46_135', '136_365', 'over_365')
WATCHED_DATASETS = ('fbl5n_open_item', 'soldto_customer')
REPORTS = {
    'aging_all_group': {
        'page': 'aging_all_group', 'title': 'AGING ALL GROUP',
        'heading': 'Ringkasan Aging All Group',
        'description': 'Laporan aging piutang berdasarkan FBL5N OPEN ITEM, dikelompokkan menurut Group dan Name 2.',
        'grouping': 'Kelompok berdasarkan Soldto Customer',
        'first_header': 'GROUP', 'second_header': 'NAME 2',
        'bucket_headers': ('.TOTAL', '.CURRENT', '.0 - 45', '.46-135', '.136-365', '.>365'),
        'first_label': 'Group', 'second_label': 'Name',
        'first_option': 'group', 'second_option': 'name',
        'empty_first': 'Tanpa Group',
        'excel_endpoint': 'aging_all_group_download_excel',
        'pdf_endpoint': 'aging_all_group_download_pdf',
    },
    'aging_customer_project': {
        'page': 'aging_customer_project', 'title': 'AGING CUSTOMER & PROJECT',
        'heading': 'Ringkasan Aging Customer & Project',
        'description': 'Laporan aging piutang berdasarkan FBL5N OPEN ITEM, dikelompokkan menurut Name2 dan Project.',
        'grouping': 'Name2 dan Project berdasarkan kode Customer di Data Soldto Customer',
        'first_header': 'NAME2', 'second_header': 'PROJECT',
        'bucket_headers': ('TOTAL', 'CURRENT', '0 - 45', '46-135', '136-365', '>365'),
        'first_label': 'Name2', 'second_label': 'Project',
        'first_option': 'customer', 'second_option': 'project',
        'empty_first': 'Tanpa Name 2',
        'excel_endpoint': 'aging_customer_project_download_excel',
        'pdf_endpoint': 'aging_customer_project_download_pdf',
    },
}


def _today():
    return datetime.now(timezone(timedelta(hours=7))).date()


def _customer_key(value):
    key = unicodedata.normalize('NFKC', _text(value)).strip()
    key = re.sub(r'\s+', '', key).casefold()
    if key.isdigit():
        return key.lstrip('0') or '0'
    return key


def _amounts():
    return {bucket: ZERO for bucket in BUCKETS}


def _currency_label(currency):
    if currency == 'IDR':
        return 'Rupiah (IDR)'
    if currency == 'UNKNOWN':
        return 'Tanpa mata uang'
    return currency


def _format_amount(amount):
    if amount == ZERO:
        return '-'
    places = 0 if amount == amount.to_integral_value() else 2
    value = f'{abs(amount):,.{places}f}'.replace(',', '\0').replace('.', ',').replace('\0', '.')
    return ('- ' if amount < ZERO else '') + value


def _soldto_lookup(db):
    layout = db.execute('SELECT columns_json FROM data_sets WHERE dataset=?',
                        ('soldto_customer',)).fetchone()
    if layout is None:
        return {}
    columns = json.loads(layout[0])
    customer_index = _index(columns, ALIASES['customer'])
    name_index = _index(columns, ('Name 2', 'Name2', 'Customer Name 2', 'Nama 2'))
    group_index = _index(columns, ('Group', 'Customer Group', 'Group Name', 'Customer Group Name'))
    project_index = _index(columns, ('Project', 'Project Name', 'Nama Project', 'Nama Proyek', 'Proyek'))
    if customer_index is None:
        return {}
    result = {}
    for raw in db.execute('SELECT values_json FROM data_items WHERE dataset=? ORDER BY id',
                          ('soldto_customer',)):
        values = json.loads(raw[0])
        key = _customer_key(_cell(values, customer_index))
        if key:
            result[key] = {'name2': _text(_cell(values, name_index)),
                           'group': _text(_cell(values, group_index)),
                           'project': _text(_cell(values, project_index))}
    return result


def _group_values(db, columns, source_rows, customer_project=False):
    group_index = _index(columns, ('Group', 'Customer Group', 'Group Name', 'Customer Group Name'))
    name_index = _index(columns, ('Name 2', 'Name2', 'Customer Name 2', 'Nama 2'))
    project_index = _index(columns, ('Project', 'Project Name', 'Nama Project', 'Nama Proyek', 'Proyek'))
    raw = {row[0]: json.loads(row[1]) for row in db.execute(
        'SELECT id,values_json FROM data_items WHERE dataset=?', ('fbl5n_open_item',))}
    soldto = _soldto_lookup(db)
    result = {}
    for item in source_rows:
        values = raw.get(item['id'], [])
        mapped = soldto.get(_customer_key(item['customer']), {})
        if customer_project:
            name2 = mapped.get('name2') or _text(_cell(values, name_index)) or 'Tanpa Name 2'
            project = mapped.get('project') or _text(_cell(values, project_index)) or 'Tanpa Project'
            result[item['id']] = (name2, project)
            continue
        group = mapped.get('group') or _text(_cell(values, group_index)) or 'Tanpa Group'
        name2 = mapped.get('name2') or _text(_cell(values, name_index)) or item['customer_name'] or item['customer'] or 'Tanpa Nama 2'
        result[item['id']] = (group, name2)
    return result


def _bucket(arrears):
    if arrears < 1:
        return 'current'
    if arrears < 46:
        return '0_45'
    if arrears < 136:
        return '46_135'
    if arrears < 366:
        return '136_365'
    return 'over_365'


def _source_version(db):
    state = []
    for dataset in WATCHED_DATASETS:
        result = db.execute('''SELECT s.revision,COUNT(i.id),COALESCE(MAX(i.id),0),
            COALESCE(SUM(i.version),0),COALESCE(MAX(i.updated_at),'')
            FROM data_sets s LEFT JOIN data_items i ON i.dataset=s.dataset
            WHERE s.dataset=? GROUP BY s.dataset,s.revision''', (dataset,)).fetchone()
        # SUM(BIGINT) is Decimal on MariaDB/PostgreSQL, whereas SQLite returns
        # int. These revision counters must serialize identically on all three.
        state.append((dataset, [int(result[index]) for index in range(4)] + [result[4]] if result else None))
    serialized = json.dumps(state, ensure_ascii=False, separators=(',', ':'))
    return hashlib.sha256(serialized.encode('utf-8')).hexdigest()


def aging_source_version(db):
    """Return a compact token that changes when watched rows are added, edited, or removed."""
    with read_snapshot(db):
        return _source_version(db)


def make_aging_all_group(db, query_args):
    """Return group aging totals from local amounts and FBL5N arrears days."""
    return _make_aging_report(db, query_args, 'aging_all_group')


def make_aging_customer_project(db, query_args):
    """Group FBL5N balances by the customer's Name2 and Project."""
    return _make_aging_report(db, query_args, 'aging_customer_project')


def _make_aging_report(db, query_args, report_page):
    report = REPORTS[report_page]
    today = _today()
    def values_for(key):
        if hasattr(query_args, 'getlist'):
            return [str(value).strip() for value in query_args.getlist(key) if str(value).strip()]
        value = query_args.get(key, '')
        values = value if isinstance(value, (list, tuple)) else [value]
        return [str(item).strip() for item in values if str(item).strip()]

    selected_months = []
    for raw_month in values_for('month'):
        try:
            month = int(raw_month)
        except ValueError:
            abort(400, description='Bulan Clearing Document tidak valid.')
        if not 1 <= month <= 12:
            abort(400, description='Bulan Clearing Document tidak valid.')
        if month not in selected_months:
            selected_months.append(month)

    selected_years = []
    for raw_year in values_for('year'):
        if not re.fullmatch(r'\d{4}', raw_year) or not 1 <= int(raw_year) <= 9999:
            abort(400, description='Tahun Clearing Document tidak valid.')
        year = int(raw_year)
        if year not in selected_years:
            selected_years.append(year)
    selected_months.sort()
    selected_years.sort(reverse=True)
    month_set, year_set = set(selected_months), set(selected_years)
    query = query_args.get('q', '').strip()[:120].casefold()
    selected_groups = list(dict.fromkeys(values_for('group')))
    selected_names = list(dict.fromkeys(values_for('name')))
    selected_soldtos = list(dict.fromkeys(values_for('soldto') or values_for('customer')))
    group_set, name_set = set(selected_groups), set(selected_names)
    soldto_set = {_customer_key(value) for value in selected_soldtos}
    with read_snapshot(db):
        source_version = _source_version(db)
        source, source_rows = _source(db, 'fbl5n_open_item')
        layout = db.execute('SELECT columns_json FROM data_sets WHERE dataset=?',
                            ('fbl5n_open_item',)).fetchone()
        columns = json.loads(layout[0]) if layout else []
        labels = _group_values(db, columns, source_rows, report_page == 'aging_customer_project')
        comparison_soldto = _soldto_lookup(db) if report_page == 'aging_customer_project' else {}
        amount_index = _index(columns, ALIASES['local_amount'])
        arrears_index = _index(columns, ALIASES['arrears'])
        due_index = _index(columns, ALIASES['due_date'])
        clearing_document_index = _index(columns, ALIASES['clearing_document'])
        raw = {row[0]: json.loads(row[1]) for row in db.execute(
            'SELECT id,values_json FROM data_items WHERE dataset=?', ('fbl5n_open_item',))}
        clearing_dates = [_date(_cell(raw.get(row['id'], []), clearing_document_index))
                          for row in source_rows]
        valid_clearing_dates = [value for value in clearing_dates if value]
        available_years = sorted({value.year for value in valid_clearing_dates} or {today.year}, reverse=True)
        month_counts = Counter(value.month for value in valid_clearing_dates
                               if not year_set or value.year in year_set)
        period_counts = Counter(value.strftime('%Y-%m') for value in valid_clearing_dates)
        group_counts = Counter(labels[row['id']][0] for row in source_rows)
        group_options = [{'value': group, 'label': group, 'count': count}
                         for group, count in sorted(group_counts.items(), key=lambda item: item[0].casefold())]
        name_counts = Counter(labels[row['id']][1] for row in source_rows)
        name_options = [{'value': name, 'label': name, 'count': count}
                        for name, count in sorted(name_counts.items(), key=lambda item: item[0].casefold())]
        soldto_option_map = {}
        for row in source_rows:
            group, name2 = labels[row['id']]
            customer = _text(row['customer'])
            soldto_key = _customer_key(customer)
            if not soldto_key:
                continue
            if soldto_key not in soldto_option_map:
                soldto_option_map[soldto_key] = {
                    'value': soldto_key,
                    'label': (f'{group} / {name2} — {customer}' if report_page == 'aging_customer_project' else
                              f'{name2} — {customer}' if name2.casefold() != customer.casefold() else customer),
                    'group': group,
                    'count': 0,
                }
            soldto_option_map[soldto_key]['count'] += 1
        soldto_options = sorted(soldto_option_map.values(),
                                key=lambda item: (item['group'].casefold(), item['label'].casefold()))
        basis_label = columns[amount_index] if amount_index is not None else 'Amount in local currency tidak ditemukan'
        arrears_label = (columns[arrears_index] if arrears_index is not None else
                         'Dihitung dari Net due date per hari ini')
        clearing_date_ready = clearing_document_index is not None and bool(valid_clearing_dates)

        detail = defaultdict(dict)
        grand = _amounts()
        included = 0
        skipped_amount = skipped_due = 0
        filtered_count = 0
        for row in source_rows:
            values_raw = raw.get(row['id'], [])
            clearing_date = _date(_cell(values_raw, clearing_document_index))
            if month_set and (clearing_date is None or clearing_date.month not in month_set):
                continue
            if year_set and (clearing_date is None or clearing_date.year not in year_set):
                continue
            group, name2 = labels[row['id']]
            if group_set and group not in group_set:
                continue
            if name_set and name2 not in name_set:
                continue
            if soldto_set and _customer_key(row['customer']) not in soldto_set:
                continue
            match_text = f"{group} {name2} {row['customer']}".casefold()
            if query and query not in match_text:
                continue
            filtered_count += 1
            amount = parse_amount(_cell(values_raw, amount_index))
            if amount is None:
                skipped_amount += 1
                continue
            if arrears_index is not None:
                arrears = parse_amount(_cell(values_raw, arrears_index))
            else:
                due = _date(_cell(values_raw, due_index))
                arrears = Decimal((today - due).days) if due else None
            if arrears is None:
                skipped_due += 1
                continue
            bucket = _bucket(arrears)
            values = detail[group].setdefault(name2, _amounts())
            values['total'] += amount
            values[bucket] += amount
            grand['total'] += amount
            grand[bucket] += amount
            included += 1

        comparison = {'enabled': False, 'available': False, 'current_label': None,
                      'previous_label': None, 'rows': []}
        if report_page in ('aging_all_group', 'aging_customer_project') and len(selected_months) == 1 and len(selected_years) == 1:
            current_month, current_year = selected_months[0], selected_years[0]
            current_start = date(current_year, current_month, 1)
            comparison['enabled'] = True
            comparison['current_label'] = f'{MONTHS[current_month - 1]} {current_year}'
            previous_end = current_start - timedelta(days=1) if current_year > 1 or current_month > 1 else None
            if previous_end is not None:
                previous_month, previous_year = previous_end.month, previous_end.year
                comparison['previous_label'] = f'{MONTHS[previous_month - 1]} {previous_year}'
                period_counts_for_comparison = {current: 0 for current in (
                    (current_year, current_month), (previous_year, previous_month))}
                movement_values = defaultdict(lambda: {
                    'previous': _amounts(), 'current': _amounts()})
                for row in source_rows:
                    values_raw = raw.get(row['id'], [])
                    clearing_date = _date(_cell(values_raw, clearing_document_index))
                    if not clearing_date:
                        continue
                    period_key = (clearing_date.year, clearing_date.month)
                    if period_key not in period_counts_for_comparison:
                        continue
                    amount = parse_amount(_cell(values_raw, amount_index))
                    if amount is None:
                        continue
                    if arrears_index is not None:
                        arrears = parse_amount(_cell(values_raw, arrears_index))
                    else:
                        due = _date(_cell(values_raw, due_index))
                        arrears = Decimal((clearing_date - due).days) if due else None
                    if arrears is None:
                        continue
                    period_counts_for_comparison[period_key] += 1
                    first_label, second_label = labels[row['id']]
                    if group_set and first_label not in group_set:
                        continue
                    if name_set and second_label not in name_set:
                        continue
                    if soldto_set and _customer_key(row['customer']) not in soldto_set:
                        continue
                    mapped = comparison_soldto.get(_customer_key(row['customer']), {})
                    group = (mapped.get('group') or 'Tanpa Group') if report_page == 'aging_customer_project' else first_label
                    name2 = first_label if report_page == 'aging_customer_project' else second_label
                    project = second_label if report_page == 'aging_customer_project' else ''
                    match_text = f"{group} {name2} {project} {row['customer']}".casefold()
                    if query and query not in match_text:
                        continue
                    side = 'current' if period_key == (current_year, current_month) else 'previous'
                    movement_values[(group, name2, project)][side]['total'] += amount
                    movement_values[(group, name2, project)][side][_bucket(arrears)] += amount

            if previous_end is not None and all(period_counts_for_comparison.values()):
                comparison['available'] = True
                def format_change(value):
                    if value == ZERO:
                        return '0'
                    formatted = _format_amount(abs(value))
                    return ('+' if value > ZERO else '-') + formatted

                billion = Decimal('1000000000')

                def make_movement_row(group, name2, project, values, is_total=False):
                    bucket_rows = []
                    for bucket in BUCKETS[1:]:
                        previous = values['previous'][bucket]
                        current = values['current'][bucket]
                        bucket_rows.append({
                            'key': bucket, 'label': bucket,
                            'previous': previous, 'current': current, 'change': current - previous,
                            'previous_label': _format_amount(previous),
                            'current_label': _format_amount(current),
                            'change_label': format_change(current - previous),
                        })
                    previous_total = values['previous']['total']
                    current_total = values['current']['total']
                    result = {
                        'group': group, 'name2': name2, 'project': project, 'buckets': bucket_rows,
                        'is_total': is_total,
                        'previous_total_label': _format_amount(previous_total),
                        'current_total_label': _format_amount(current_total),
                        'total_change': current_total - previous_total,
                        'total_change_label': format_change(current_total - previous_total),
                        'previous_total_billion_label': _format_amount(previous_total / billion),
                        'current_total_billion_label': _format_amount(current_total / billion),
                        'total_change_billion_label': format_change((current_total - previous_total) / billion),
                    }
                    for bucket_row in bucket_rows:
                        bucket_row['previous_billion_label'] = _format_amount(bucket_row['previous'] / billion)
                        bucket_row['current_billion_label'] = _format_amount(bucket_row['current'] / billion)
                        bucket_row['change_billion_label'] = format_change(bucket_row['change'] / billion)
                    return result

                for (group, name2, project), values in sorted(
                        movement_values.items(), key=lambda item: tuple(value.casefold() for value in item[0])):
                    comparison['rows'].append(make_movement_row(group, name2, project, values))
                combined = {'previous': _amounts(), 'current': _amounts()}
                for values in movement_values.values():
                    for side in ('previous', 'current'):
                        for bucket in BUCKETS:
                            combined[side][bucket] += values[side][bucket]
                if movement_values:
                    comparison['rows'].insert(0, make_movement_row(
                        'TOTAL KESELURUHAN', 'Semua Name 2', 'Semua Project', combined, is_total=True))

        rows = []
        for group in sorted(detail, key=lambda value: (value == report['empty_first'], value.casefold())):
            group_total = _amounts()
            for detail_index, (name2, values) in enumerate(
                    sorted(detail[group].items(), key=lambda item: item[0].casefold())):
                rows.append({'kind': 'detail', 'group': group if detail_index == 0 else '', 'name2': name2,
                             'amounts': {key: _format_amount(value) for key, value in values.items()},
                             'amounts_billion': {key: _format_amount(value / Decimal('1000000000'))
                                                 for key, value in values.items()},
                             'amount_values': values.copy()})
                for key in BUCKETS:
                    group_total[key] += values[key]
            rows.append({'kind': 'subtotal', 'group': group + ' Total', 'name2': '',
                         'amounts': {key: _format_amount(value) for key, value in group_total.items()},
                         'amounts_billion': {key: _format_amount(value / Decimal('1000000000'))
                                             for key, value in group_total.items()},
                         'amount_values': group_total})
        if rows:
            rows.append({'kind': 'grand-total', 'group': 'Grand Total', 'name2': '',
                         'amounts': {key: _format_amount(value) for key, value in grand.items()},
                         'amounts_billion': {key: _format_amount(value / Decimal('1000000000'))
                                             for key, value in grand.items()},
                         'amount_values': grand})

    selected_period_parts = []
    if selected_months:
        selected_period_parts.append('Bulan ' + ', '.join(MONTHS[month - 1] for month in selected_months))
    if selected_years:
        selected_period_parts.append('Tahun ' + ', '.join(str(year) for year in selected_years))
    soldto_labels = [item['label'] for item in soldto_options if item['value'] in soldto_set]
    overdue_total = grand['136_365'] + grand['over_365']
    bucket_labels = (('current', 'Current'), ('0_45', '1–45 hari'), ('46_135', '46–135 hari'),
                     ('136_365', '136–365 hari'), ('over_365', '>365 hari'))
    largest_bucket, largest_bucket_label = max(bucket_labels, key=lambda item: grand[item[0]])
    group_totals = {}
    for group, names in detail.items():
        group_totals[group] = sum((values['total'] for values in names.values()), Decimal(0))
    largest_group = max(group_totals.items(), key=lambda item: item[1], default=None)

    def _share(value):
        if grand['total'] == 0:
            return None
        return (value / abs(grand['total']) * 100).quantize(Decimal('.01'))

    conclusions = {
        'total': _format_amount(grand['total']),
        'over_136': _format_amount(overdue_total),
        'over_136_share': _share(overdue_total),
        'largest_bucket': largest_bucket_label,
        'largest_bucket_amount': _format_amount(grand[largest_bucket]),
        'largest_group': largest_group[0] if largest_group else None,
        'largest_group_amount': _format_amount(largest_group[1]) if largest_group else None,
    }
    return {'report': report, 'rows': rows, 'source_rows': source['rows'], 'filtered_count': filtered_count,
            'included_count': included, 'amount_ready': amount_index is not None,
            'conclusions': conclusions,
            'comparison': comparison,
            'basis_label': basis_label, 'arrears_label': arrears_label, 'currency_label': 'Rupiah (IDR)',
            'years': available_years, 'group_options': group_options,
            'name_options': name_options, 'soldto_options': soldto_options,
            'clearing_date_ready': clearing_date_ready,
            'clearing_date_source': (columns[clearing_document_index]
                                     if clearing_document_index is not None else 'Clearing Document'),
            'clearing_date_count': len(valid_clearing_dates),
            'missing_clearing_date_count': len(source_rows) - len(valid_clearing_dates),
            'source_version': source_version,
            'available_periods': [{'year': int(period[:4]), 'month': int(period[5:]),
                                   'label': f"{MONTHS[int(period[5:]) - 1]} {period[:4]}",
                                   'count': count}
                                  for period, count in sorted(period_counts.items())],
            'period_filters_active': bool(selected_months or selected_years),
            'data_filters_active': bool(selected_groups or selected_names or soldto_set or query),
            'selected_period_label': ' · '.join(selected_period_parts),
            'filters': {'months': [str(month) for month in selected_months],
                        'years': [str(year) for year in selected_years],
                        'groups': selected_groups, 'names': selected_names,
                        'soldtos': sorted(soldto_set), 'soldto_labels': soldto_labels,
                        'q': query_args.get('q', '').strip()[:120]},
            'months': [{'value': index, 'label': name, 'count': month_counts[index]}
                       for index, name in enumerate(MONTHS, 1)],
            'skipped_amount': skipped_amount, 'skipped_arrears': skipped_due}


def create_aging_excel(view):
    """Export the displayed filtered rows with numeric amounts and group totals."""
    from io import BytesIO
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter

    workbook = Workbook()
    report = view['report']
    sheet = workbook.active
    sheet.title = report['title']
    sheet.append([report['first_header'], report['second_header'], *report['bucket_headers']])
    for cell in sheet[1]:
        cell.fill = PatternFill('solid', fgColor='155E50')
        cell.font = Font(name='Arial', size=10, bold=True, color='FFFFFF')
        cell.alignment = Alignment(horizontal='center', vertical='center')
    sheet.row_dimensions[1].height = 30

    for index, row in enumerate(view['rows'], start=2):
        sheet.append([row['group'], row['name2']] + [row['amount_values'][key] for key in BUCKETS])
        total = row['kind'] in ('subtotal', 'grand-total')
        background = ('174B3D' if row['kind'] == 'grand-total' else
                      'EAF2ED' if total else 'F6F9F7' if index % 2 else 'FFFFFF')
        for cell in sheet[index]:
            cell.fill = PatternFill('solid', fgColor=background)
            cell.font = Font(name='Arial', size=10, bold=total,
                             color='FFFFFF' if row['kind'] == 'grand-total' else '31463A')
            cell.border = Border(bottom=Side(style='thin', color='DCE8E0'))
            cell.alignment = Alignment(horizontal='right' if cell.column >= 3 else 'left',
                                       vertical='center')
            if cell.column < 3:
                cell.data_type = 's'
            else:
                amount = row['amount_values'][BUCKETS[cell.column - 3]]
                places = '.00' if amount != amount.to_integral_value() else ''
                cell.number_format = f'#,##0{places};-#,##0{places};"-"'
        sheet.row_dimensions[index].height = 23
    for index in range(1, 9):
        sheet.column_dimensions[get_column_letter(index)].width = 32 if index <= 2 else 22
    sheet.freeze_panes = 'C2'
    sheet.sheet_view.showGridLines = False
    sheet.print_title_rows = '1:1'
    sheet.print_options.horizontalCentered = True
    sheet.page_setup.orientation = 'landscape'
    sheet.page_setup.paperSize = sheet.PAPERSIZE_A4
    sheet.page_setup.fitToWidth = 1
    sheet.page_setup.fitToHeight = 0
    sheet.sheet_properties.pageSetUpPr.fitToPage = True

    filters = workbook.create_sheet('Filter Laporan')
    for label, value in (
            ('Laporan', report['title']), ('Sumber', 'FBL5N OPEN ITEM'),
            ('Mata uang', view['currency_label']),
            ('Periode Clearing Document', view['selected_period_label'] or 'Semua periode'),
            (report['first_header'], ', '.join(view['filters']['groups']) or 'Semua ' + report['first_option']),
            (report['second_header'], ', '.join(view['filters']['names']) or 'Semua ' + report['second_option']),
            ('Soldto', ', '.join(view['filters']['soldto_labels']) or 'Semua soldto'),
            ('Pencarian', view['filters']['q']),
            ('Baris masuk perhitungan', view['included_count']),
            ('Baris sesuai filter', view['filtered_count'])):
        filters.append([label, value])
        if isinstance(value, str):
            filters.cell(filters.max_row, 2).data_type = 's'
    filters.column_dimensions['A'].width = 30
    filters.column_dimensions['B'].width = 80
    for row in filters:
        row[0].font = Font(bold=True, color='155E50')
        row[1].alignment = Alignment(wrap_text=True, vertical='top')
    output = BytesIO()
    workbook.save(output)
    output.seek(0)
    return output


def create_aging_pdf(view):
    """Create an A4 landscape PDF matching the visible aging summary and totals."""
    from html import escape
    from io import BytesIO
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_CENTER, TA_RIGHT
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    page_width, _ = landscape(A4)
    report = view['report']
    margin = 26
    buffer = BytesIO()
    document = SimpleDocTemplate(
        buffer, pagesize=landscape(A4),
        leftMargin=margin, rightMargin=margin, topMargin=25, bottomMargin=28,
        title=report['title'], author='SIG - Department Of Treasury',
    )
    title_style = ParagraphStyle('AgingTitle', fontName='Helvetica-Bold', fontSize=14,
                                 leading=17, textColor=colors.HexColor('#174b3d'), spaceAfter=4)
    meta_style = ParagraphStyle('AgingMeta', fontName='Helvetica', fontSize=7.5,
                                leading=10, textColor=colors.HexColor('#60776a'))
    note_style = ParagraphStyle('AgingNote', fontName='Helvetica', fontSize=7,
                                leading=9, textColor=colors.HexColor('#60776a'))
    header_style = ParagraphStyle('AgingHeader', fontName='Helvetica-Bold', fontSize=7,
                                  leading=8, textColor=colors.white, alignment=TA_CENTER)
    cell_style = ParagraphStyle('AgingCell', fontName='Helvetica', fontSize=6.8,
                                leading=8, textColor=colors.HexColor('#31463a'))
    cell_bold_style = ParagraphStyle('AgingCellBold', parent=cell_style,
                                     fontName='Helvetica-Bold', textColor=colors.HexColor('#284f3c'))
    cell_right_style = ParagraphStyle('AgingCellRight', parent=cell_style, alignment=TA_RIGHT)
    cell_right_bold_style = ParagraphStyle('AgingCellRightBold', parent=cell_bold_style, alignment=TA_RIGHT)
    total_style = ParagraphStyle('AgingGrandTotal', parent=cell_bold_style, textColor=colors.white)
    total_right_style = ParagraphStyle('AgingGrandTotalRight', parent=total_style, alignment=TA_RIGHT)

    period = view['selected_period_label'] or 'Semua periode'
    query = view['filters']['q']
    filter_text = f'Periode Clearing Document: {escape(period)}'
    for label, values in (
            (f"Pencarian 1 ({report['first_label']})", view['filters']['groups']),
            (f"Pencarian 2 ({report['second_label']})", view['filters']['names']),
            ('Pencarian 3 (Soldto)', view['filters']['soldto_labels'])):
        if values:
            shown = values[:6]
            if len(values) > 6:
                shown.append(f'… dan {len(values) - 6} lainnya')
            filter_text += f" &nbsp; | &nbsp; {label}: {escape(', '.join(shown))}"
    if query:
        filter_text += f' &nbsp; | &nbsp; Pencarian: {escape(query)}'
    story = [
        Paragraph(escape(report['title']), title_style),
        Paragraph('Sumber: FBL5N OPEN ITEM &nbsp; | &nbsp; ' + escape(report['grouping']), meta_style),
        Paragraph(filter_text, meta_style),
        Paragraph(
            f"{view['included_count']:,} baris masuk perhitungan &nbsp; | &nbsp; "
            f"{view['filtered_count']:,} baris sesuai filter &nbsp; | &nbsp; "
            f"{view['clearing_date_count']:,} baris memiliki tanggal Clearing Document &nbsp; | &nbsp; "
            f"{view['missing_clearing_date_count']:,} tanpa tanggal Clearing Document",
            meta_style,
        ),
        Paragraph(
            f"Nominal: {escape(view['basis_label'])} &nbsp; | &nbsp; "
            f"Bucket: {escape(view['arrears_label'])} &nbsp; | &nbsp; {escape(view['currency_label'])}",
            meta_style,
        ),
        Spacer(1, 10),
    ]

    headers = (report['first_header'], report['second_header'], *report['bucket_headers'])
    table_data = [[Paragraph(escape(label), header_style) for label in headers]]
    for row in view['rows']:
        values = [row['group'], row['name2']] + [row['amounts'][key] for key in BUCKETS]
        if row['kind'] == 'grand-total':
            left_style, right_style = total_style, total_right_style
        elif row['kind'] == 'subtotal':
            left_style, right_style = cell_bold_style, cell_right_bold_style
        else:
            left_style, right_style = cell_style, cell_right_style
        table_data.append([Paragraph(escape(str(value)), right_style if index >= 2 else left_style)
                           for index, value in enumerate(values)])
    if not view['rows']:
        table_data.append([Paragraph('Belum ada ringkasan untuk ditampilkan.', cell_style)] + [''] * 7)

    usable_width = page_width - margin * 2
    label_width = usable_width * .15
    name_width = usable_width * .14
    amount_width = (usable_width - label_width - name_width) / 6
    table = Table(table_data, colWidths=[label_width, name_width] + [amount_width] * 6,
                  repeatRows=1, hAlign='LEFT')
    table_commands = [
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#155e50')),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('LEFTPADDING', (0, 0), (-1, -1), 6),
        ('RIGHTPADDING', (0, 0), (-1, -1), 6),
        ('TOPPADDING', (0, 0), (-1, 0), 7),
        ('BOTTOMPADDING', (0, 0), (-1, 0), 7),
        ('TOPPADDING', (0, 1), (-1, -1), 4),
        ('BOTTOMPADDING', (0, 1), (-1, -1), 4),
        ('LINEBELOW', (0, 0), (-1, 0), .5, colors.HexColor('#104c40')),
        ('LINEBELOW', (0, 1), (-1, -1), .35, colors.HexColor('#dce8e0')),
    ]
    for index, row in enumerate(view['rows'], start=1):
        if row['kind'] == 'subtotal':
            table_commands.append(('BACKGROUND', (0, index), (-1, index), colors.HexColor('#eaf2ed')))
            table_commands.append(('LINEABOVE', (0, index), (-1, index), .6, colors.HexColor('#cbded1')))
        elif row['kind'] == 'grand-total':
            table_commands.append(('BACKGROUND', (0, index), (-1, index), colors.HexColor('#174b3d')))
        elif index % 2 == 0:
            table_commands.append(('BACKGROUND', (0, index), (-1, index), colors.HexColor('#f6f9f7')))
    if not view['rows']:
        table_commands.extend([
            ('SPAN', (0, 1), (-1, 1)),
            ('ALIGN', (0, 1), (-1, 1), 'CENTER'),
            ('TOPPADDING', (0, 1), (-1, 1), 12),
            ('BOTTOMPADDING', (0, 1), (-1, 1), 12),
        ])
    table.setStyle(TableStyle(table_commands))
    story.append(table)
    story.extend([
        Spacer(1, 7),
        Paragraph(
            'Arrears after net due date: CURRENT &lt; 1; 0-45 = 1 sampai 45; '
            '46-135 = 46 sampai 135; 136-365 = 136 sampai 365; dan &gt;365. '
            'Nominal dijumlahkan dari Amount in local currency. Filter memakai bulan dan tahun Clearing Document.',
            note_style,
        ),
    ])

    def draw_footer(canvas, _document):
        canvas.saveState()
        canvas.setFont('Helvetica', 7)
        canvas.setFillColor(colors.HexColor('#718579'))
        canvas.drawRightString(page_width - margin, 15, f'Halaman {_document.page}')
        canvas.restoreState()

    document.build(story, onFirstPage=draw_footer, onLaterPages=draw_footer)
    buffer.seek(0)
    return buffer
