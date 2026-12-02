"""Customer rankings from the same source calculations as the DS reports."""
import re
from collections import defaultdict
from decimal import Decimal, localcontext

from flask import abort
from werkzeug.datastructures import MultiDict

from aging_all_group import BUCKETS, MONTHS, _format_amount, _today, make_aging_all_group
from ds_receipts import make_receipts, receipt_parameters


TOP_TEN_PAGES = {'top_ten_penerimaan': 'Penerimaan',
                 'top_ten_aging_customer': 'Aging Customer',
                 'top_ten_new_invoice': 'New Invoice'}
AGING_METRICS = {'total': 'Total piutang', 'overdue': 'Piutang jatuh tempo',
                 'current': 'Current', '0_45': '1–45 hari', '46_135': '46–135 hari',
                 '136_365': '136–365 hari', 'over_365': '>365 hari'}
AGING_COLUMNS = [('current', 'Current'), ('0_45', '1–45 hari'),
                 ('46_135', '46–135 hari'), ('136_365', '136–365 hari'),
                 ('over_365', '>365 hari')]


def make_top_ten(db, page, args):
    """Rank positive customer net balances, excluding report subtotal rows."""
    if page not in TOP_TEN_PAGES:
        abort(404)
    receipts = page == 'top_ten_penerimaan'
    new_invoice = page == 'top_ten_new_invoice'
    all_item = receipts or new_invoice
    year = args.get('year', str(_today().year) if all_item else '')
    month = args.get('month', '')
    if ((year and (not re.fullmatch(r'\d{4}', year) or not 1 <= int(year) <= 9999))
            or (all_item and not year)):
        abort(400, description='Tahun tidak valid.')
    if month and (not re.fullmatch(r'\d{1,2}', month) or not 1 <= int(month) <= 12):
        abort(400, description='Bulan tidak valid.')
    month = str(int(month)) if month else ''
    metric = ('new_invoice' if new_invoice else 'receipts') if all_item else args.get('metric', 'total')
    if not all_item and metric not in AGING_METRICS:
        abort(400, description='Acuan peringkat tidak valid.')
    selected = MultiDict()
    if year:
        selected.add('year', year)
    if month:
        selected.add('month', month)
    with localcontext() as context:
        context.prec = 60
        customers = {}
        if all_item:
            parameters = receipt_parameters(selected)
            if new_invoice:
                parameters.update(document_types=['RV'], amount_mode='source')
            source = make_receipts(db, parameters)
            for row in source['rows']:
                amount = row['values'][int(month) - 1] if month else sum(row['values'], Decimal(0))
                customers[row['customer']] = {'customer': row['customer'], 'amount': amount, 'aging': []}
            metric_label = 'Nilai invoice bersih' if new_invoice else 'Penerimaan bersih'
            source_name = 'FBL5N ALL ITEM'
            basis = 'Tanggal Penarikan SAP'
            description = ('10 customer dengan nilai invoice RV bersih terbesar pada periode terpilih.' if new_invoice else
                           '10 customer dengan penerimaan bersih terbesar pada periode terpilih.')
            calculation = ('Document Type RV · Sesuai tanda Amount in local currency · Bulan mengikuti Tanggal Penarikan SAP.' if new_invoice else
                           'AB + DZ + DA · Kebalikan tanda Amount in local currency · Bulan mengikuti Tanggal Penarikan SAP.')
            ready = source['ready']
            skipped = source['invalid_date'] + source['invalid_amount']
        else:
            source = make_aging_all_group(db, selected)
            grouped = defaultdict(lambda: {key: Decimal(0) for key in BUCKETS})
            for row in source['rows']:
                if row['kind'] == 'detail':
                    for key in BUCKETS:
                        grouped[row['name2']][key] += row['amount_values'][key]
            for name, amounts in grouped.items():
                amount = (sum((amounts[key] for key in ('0_45', '46_135', '136_365', 'over_365')), Decimal(0))
                          if metric == 'overdue' else amounts[metric])
                customers[name] = {'customer': name, 'amount': amount,
                                   'aging': [_format_amount(amounts[key]) for key, _ in AGING_COLUMNS]}
            metric_label = AGING_METRICS[metric]
            source_name = 'FBL5N OPEN ITEM'
            basis = 'Clearing Document'
            description = '10 customer dengan nilai piutang terbesar, dengan pilihan kelompok umur piutang.'
            calculation = f"Amount in local currency · Aging: {source['arrears_label']} · Filter periode: Clearing Document."
            ready = source['amount_ready']
            skipped = source['skipped_amount'] + source['skipped_arrears']
        ordered = sorted((row for row in customers.values() if row['amount'] > 0),
                         key=lambda row: (-row['amount'], row['customer'].casefold(), row['customer']))
        customer_options = [row['customer'] for row in ordered]
        raw_customer_selection = args.getlist('customer') if hasattr(args, 'getlist') else []
        if len(raw_customer_selection) > 500 or any(len(name) > 2000 for name in raw_customer_selection):
            abort(400, description='Pilihan customer tidak valid.')
        customer_filter = args.get('customer_filter') == '1' or bool(raw_customer_selection)
        selected_customers = list(dict.fromkeys(raw_customer_selection))
        selected_set = set(selected_customers)
        if customer_filter:
            ordered = [row for row in ordered if row['customer'] in selected_set]
        rows = ordered[:10]
        maximum = rows[0]['amount'] if rows else Decimal(1)
        top_total = sum((row['amount'] for row in rows), Decimal(0))
        for rank, row in enumerate(rows, 1):
            row.update(rank=rank, amount_label=_format_amount(row['amount']),
                       width=format(row['amount'] / maximum * 100, '.4f'),
                       share=format(row['amount'] / top_total * 100, '.1f').replace('.', ','))
        selected_values = [row for row in customers.values()
                           if not customer_filter or row['customer'] in selected_set]
        net_total = sum((row['amount'] for row in selected_values), Decimal(0))
        eligible_total = sum((row['amount'] for row in ordered), Decimal(0))
        lead = rows[0] if rows else None
        runner_up = rows[1] if len(rows) > 1 else None
        top_share = ((top_total / eligible_total * 100).quantize(Decimal('.01'))
                     if eligible_total else None)
        lead_gap = lead['amount'] - runner_up['amount'] if lead and runner_up else None
    years = sorted(set(source['years']) | ({int(year)} if year else set()), reverse=True)
    period = ' · '.join(part for part in (MONTHS[int(month) - 1] if month else 'Semua bulan',
                                          year or 'Semua tahun') if part)
    query = {'page': page, 'year': year or None, 'month': month or None,
             'metric': None if all_item else metric,
             'customer_filter': '1' if customer_filter else None,
             'customer': selected_customers if customer_filter else None}
    return {'page': page, 'receipts': receipts, 'new_invoice': new_invoice, 'aging': not all_item,
            'title': 'Top 10 ' + TOP_TEN_PAGES[page],
            'description': description, 'rows': rows, 'source_name': source_name,
            'source_page': 'fbl5n_all_item' if all_item else 'fbl5n_open_item',
            'basis': basis, 'calculation': calculation, 'ready': ready, 'skipped': skipped,
            'metric': metric, 'metric_label': metric_label, 'metrics': AGING_METRICS,
            'summary_label': 'Total piutang' if metric == 'total' else 'Total ' + metric_label.lower(),
            'aging_columns': AGING_COLUMNS, 'period_label': period,
            'year': year, 'month': month, 'years': years, 'months': MONTHS,
            'eligible_count': len(ordered), 'net_total': net_total, 'top_total': top_total,
            'customer_options': customer_options, 'selected_customers': selected_customers,
            'customer_filter': customer_filter,
            'net_total_label': _format_amount(net_total), 'top_total_label': _format_amount(top_total),
            'conclusions': {
                'leader': lead['customer'] if lead else None,
                'leader_amount': lead['amount_label'] if lead else None,
                'runner_up': runner_up['customer'] if runner_up else None,
                'lead_gap': _format_amount(lead_gap) if lead_gap is not None else None,
                'top_share': top_share,
            },
            'query': query}
