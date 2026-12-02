"""Customer profile summary built from FBL5N open-item and all-item data."""
import json
from collections import defaultdict
from decimal import Decimal

from aging_all_group import _customer_key, _soldto_lookup
from ds_dashboard import ALIASES, _cell, _index, _text, parse_amount


def _format_amount(value):
    rounded = int(value)
    return f'{rounded:,}'.replace(',', '.')


def _format_percent(payment, receivable):
    if not receivable:
        return '0%'
    value = payment / receivable * 100
    return f'{value:.2f}'.replace('.', ',').rstrip('0').rstrip(',') + '%'


def make_customer_profile_dashboard(db):
    soldto = _soldto_lookup(db)
    profiles = {}

    def profile(code):
        key = _customer_key(code)
        if not key:
            return None
        if key not in profiles:
            mapped = soldto.get(key, {})
            profiles[key] = {'soldto': _text(code), 'group': mapped.get('group') or 'Tanpa Group',
                             'customer': mapped.get('name2') or _text(code) or 'Tanpa Nama',
                             'projects': set(), 'receivable': Decimal(0), 'payment': Decimal(0)}
            if mapped.get('project'):
                profiles[key]['projects'].add(mapped['project'])
        return profiles[key]

    for dataset in ('fbl5n_open_item', 'fbl5n_all_item'):
        schema = db.execute('SELECT columns_json FROM data_sets WHERE dataset=?', (dataset,)).fetchone()
        columns = json.loads(schema['columns_json']) if schema else []
        rows = db.execute('SELECT values_json FROM data_items WHERE dataset=?', (dataset,)).fetchall()
        customer_index = _index(columns, ALIASES['customer'])
        amount_index = _index(columns, ALIASES['local_amount'])
        type_index = _index(columns, ('Document Type', 'Doc Type', 'Jenis Dokumen', 'BLART'))
        project_index = _index(columns, ('Project', 'Project Name', 'Nama Project', 'Nama Proyek', 'Proyek'))
        if customer_index is None or amount_index is None:
            continue
        for raw, in rows:
            values = json.loads(raw)
            item = profile(_cell(values, customer_index))
            if item is None:
                continue
            amount = parse_amount(_cell(values, amount_index))
            if amount is not None:
                if dataset == 'fbl5n_open_item':
                    item['receivable'] += amount
                elif type_index is not None and _text(_cell(values, type_index)).upper() in {'AB', 'DZ', 'DA'}:
                    # FBL5N credit/payment entries are negative in SAP; present
                    # payment as a positive total, matching the DS dashboards.
                    item['payment'] -= amount
            project = _text(_cell(values, project_index))
            if project:
                item['projects'].add(project)

    output = []
    for item in profiles.values():
        output.append({**item, 'projects': sorted(item['projects']),
                       'project_count': len(item['projects']),
                       'receivable': str(item['receivable']), 'payment': str(item['payment']),
                       'receivable_label': _format_amount(item['receivable']),
                       'payment_label': _format_amount(item['payment']),
                       'payment_percent': _format_percent(item['payment'], item['receivable'])})
    output.sort(key=lambda item: (item['group'].casefold(), item['customer'].casefold(), item['soldto']))

    groups = defaultdict(lambda: {'soldtos': set(), 'projects': set(), 'receivable': Decimal(0), 'payment': Decimal(0)})
    for item in output:
        group = groups[item['group']]
        group['soldtos'].add(item['soldto'])
        group['projects'].update(item['projects'])
        group['receivable'] += Decimal(item['receivable'])
        group['payment'] += Decimal(item['payment'])
    summaries = [{'group': name, 'soldto_count': len(values['soldtos']),
                  'project_count': len(values['projects']), 'receivable': str(values['receivable']),
                  'payment': str(values['payment']), 'receivable_label': _format_amount(values['receivable']),
                  'payment_label': _format_amount(values['payment']),
                  'payment_percent': _format_percent(values['payment'], values['receivable'])}
                 for name, values in sorted(groups.items(), key=lambda pair: pair[0].casefold())]
    total_receivable = sum((Decimal(item['receivable']) for item in output), Decimal(0))
    total_payment = sum((Decimal(item['payment']) for item in output), Decimal(0))
    return {'profiles': output, 'groups': summaries,
            'soldto_count': len({item['soldto'] for item in output}),
            'project_count': len({project for item in output for project in item['projects']}),
            'receivable_label': _format_amount(total_receivable),
            'payment_label': _format_amount(total_payment)}
