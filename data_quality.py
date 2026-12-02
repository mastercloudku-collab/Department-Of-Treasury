"""Read-only drill-down filters matching the report data-quality warnings."""
import json
import re

from flask import abort, g

from ds_dashboard import ALIASES, _cell, _date, _index, _source, _text, parse_amount


MODES = {'customer', 'customer_date', 'customer_amount', 'trend', 'receipts', 'open_amount'}
PAYMENT_TYPES = {'AB', 'DZ', 'DA'}
DASHBOARD_ISSUES = {
    'amount': ('Periksa nominal sumber', 'Nominal kosong/tidak valid', ('local_amount',)),
    'currency': ('Periksa mata uang sumber', 'Mata uang kosong', ('local_currency',)),
    'due_date': ('Periksa tanggal jatuh tempo', 'Jatuh tempo kosong/tidak valid', ('due_date',)),
    'status': ('Periksa status clearing', 'Status belum dapat ditentukan', ('status', 'clearing_document')),
    'clearing_date': ('Periksa tanggal clearing', 'Tanggal clearing kosong/tidak valid', ('clearing_date',)),
    'status_conflict': ('Periksa konsistensi status', 'Status tidak konsisten', ('status', 'clearing_document')),
    'extraction_date': ('Periksa Tanggal Penarikan SAP', 'Tanggal Penarikan SAP kosong/tidak valid', ('extraction_date',)),
}


def quality_filters(dataset, source):
    mode = source.get('data_issue', '').strip()
    if not mode:
        return {}
    if mode.startswith('dashboard_'):
        issue = mode.removeprefix('dashboard_')
        if (issue not in DASHBOARD_ISSUES or dataset not in {'fbl5n_open_item', 'fbl5n_all_item'}
                or (issue == 'due_date' and dataset != 'fbl5n_open_item')
                or (issue in {'status', 'clearing_date', 'status_conflict', 'extraction_date'}
                    and dataset != 'fbl5n_all_item')):
            abort(400, description='Filter pemeriksaan dashboard tidak valid.')
        return {'data_issue': [mode]}
    expected_dataset = 'fbl5n_open_item' if mode == 'open_amount' else 'fbl5n_all_item'
    if mode not in MODES or dataset != expected_dataset:
        abort(400, description='Filter pemeriksaan data tidak valid.')
    result = {'data_issue': [mode]}
    if mode == 'receipts':
        year = source.get('issue_year', '')
        kinds = sorted(set(source.getlist('issue_type')))
        if not re.fullmatch(r'[0-9]{4}', year) or not 1 <= int(year) <= 9999 or not kinds or set(kinds) - PAYMENT_TYPES:
            abort(400, description='Periode atau jenis dokumen pemeriksaan data tidak valid.')
        result.update(issue_year=[year], issue_type=kinds)
    return result


def quality_view(db, dataset, filters):
    if 'data_issue' not in filters:
        return None
    mode = filters['data_issue'][0]
    key = (dataset, mode, tuple(filters.get('issue_year', [])), tuple(filters.get('issue_type', [])))
    cache = g.setdefault('data_quality_cache', {})
    if key in cache:
        return cache[key]
    if mode.startswith('dashboard_'):
        result = dashboard_quality_view(db, dataset, mode)
        cache[key] = result
        return result
    layout = db.execute('SELECT columns_json FROM data_sets WHERE dataset=?', (dataset,)).fetchone()
    columns = json.loads(layout[0]) if layout else []
    date_index = _index(columns, ('Tanggal Penarikan SAP',))
    amount_index = _index(columns, ALIASES['local_amount'])
    kind_index = _index(columns, ('Document Type', 'Doc Type', 'Jenis Dokumen', 'BLART'))
    problems = {}
    for identifier, raw in db.execute('SELECT id,values_json FROM data_items WHERE dataset=?', (dataset,)):
        values = json.loads(raw)
        kind = _text(_cell(values, kind_index)).upper()
        if mode != 'open_amount':
            if (mode.startswith('customer') and not kind) or (mode == 'trend' and kind not in PAYMENT_TYPES | {'RV'}):
                continue
            if mode == 'receipts' and kind not in filters['issue_type']:
                continue
        parsed = _date(_cell(values, date_index))
        reason = 'date' if parsed is None else None
        if mode == 'receipts' and parsed and parsed.year != int(filters['issue_year'][0]):
            continue
        if mode == 'open_amount':
            reason = 'amount' if amount_index is not None and parse_amount(_cell(values, amount_index)) is None else None
        elif reason is None and parse_amount(_cell(values, amount_index)) is None:
            reason = 'amount'
        if reason is None or (mode == 'customer_date' and reason != 'date') or (mode == 'customer_amount' and reason != 'amount'):
            continue
        index = date_index if reason == 'date' else amount_index
        fields = []
        if mode != 'open_amount' and parsed is None and date_index is not None:
            fields.append(date_index)
        if amount_index is not None and parse_amount(_cell(values, amount_index)) is None:
            fields.append(amount_index)
        problems[identifier] = {
            'reason': reason, 'column': index,
            'fields': fields, 'field_names': [columns[field] for field in fields],
            'column_name': columns[index] if index is not None else ('Tanggal Penarikan SAP' if reason == 'date' else 'Amount in local currency'),
            'label': 'Tanggal kosong/tidak valid' if reason == 'date' else 'Nominal kosong/tidak valid',
        }
    result = {'rows': problems, 'mode': mode, 'date_count': sum(item['reason'] == 'date' for item in problems.values()),
              'amount_count': sum(item['reason'] == 'amount' for item in problems.values()),
              'title': 'Periksa tanggal dan nominal sumber' if mode not in {'customer_date', 'customer_amount', 'open_amount'}
                       else 'Periksa tanggal sumber' if mode == 'customer_date' else 'Periksa nominal sumber'}
    cache[key] = result
    return result


def dashboard_quality_view(db, dataset, mode):
    """Reuse the dashboard's amount basis and classification for exact warning rows."""
    source, rows = _source(db, dataset)
    columns = source['columns']
    issue = mode.removeprefix('dashboard_')
    title, label, aliases = DASHBOARD_ISSUES[issue]
    if issue in {'amount', 'currency'}:
        column = source['amount_column' if issue == 'amount' else 'currency_column']
        indexes = [columns.index(column)] if column is not None else []
    else:
        indexes = [index for alias in aliases if (index := _index(columns, ALIASES[alias])) is not None]
    problems = {row['id']: {'reason': issue, 'column': indexes[0] if indexes else None,
                          'fields': indexes, 'field_names': [columns[index] for index in indexes],
                          'column_name': columns[indexes[0]] if indexes else title, 'label': label}
                for row in rows if issue in row['_issues']}
    return {'rows': problems, 'mode': mode, 'title': title, 'date_count': 0, 'amount_count': 0,
            'summary': label + '. Klik Edit untuk memeriksa kolom yang ditandai.'
                       + (' Kolom sumber belum tersedia; buka Upload data atau unduh template untuk melengkapinya.' if not indexes else '')}
