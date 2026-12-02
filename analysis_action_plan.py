"""Receivables risk summary and customer collection action recommendations."""
from decimal import Decimal

from aging_all_group import make_aging_all_group


ZERO = Decimal(0)
BILLION = Decimal('1000000000')


def _billion(value):
    rounded = (value / BILLION).quantize(Decimal('.001'))
    return f'{rounded:,.3f}'.replace(',', '\0').replace('.', ',').replace('\0', '.')


def _width(value, maximum):
    if value <= ZERO or maximum <= ZERO:
        return '0'
    return str(min(Decimal(100), (value / maximum * 100).quantize(Decimal('.1'))))


def make_analysis_action_plan(db, query_args):
    """Rank customers by aged receivables and suggest a practical next step."""
    aging = make_aging_all_group(db, query_args)
    customers = []
    totals = {key: ZERO for key in ('total', 'current', '0_45', '46_135', '136_365', 'over_365')}
    current_group = ''
    for row in aging['rows']:
        if row['kind'] == 'detail' and row['group']:
            current_group = row['group']
        if row['kind'] != 'detail':
            continue
        values = row['amount_values']
        # Avoid including zero or credit-balance customers in collection priority.
        exposure = max(ZERO, values['136_365']) + max(ZERO, values['over_365'])
        for key in totals:
            totals[key] += values[key]
        if values['total'] <= ZERO:
            continue
        if values['over_365'] > ZERO:
            risk, severity = 'Kritis', 0
            action = 'Eskalasi ke pimpinan dan legal; validasi dokumen, sepakati jadwal pelunasan tertulis, dan tinjau cadangan piutang.'
        elif values['136_365'] > ZERO:
            risk, severity = 'Tinggi', 1
            action = 'Hubungi customer dan PIC proyek minggu ini; konfirmasi sengketa/tagihan, minta komitmen tanggal bayar, lalu pantau mingguan.'
        elif values['46_135'] > ZERO:
            risk, severity = 'Menengah', 2
            action = 'Kirim pengingat dan konfirmasi invoice diterima; minta tanggal pembayaran dan tindak lanjuti sebelum melewati 136 hari.'
        elif values['0_45'] > ZERO:
            risk, severity = 'Perlu dipantau', 3
            action = 'Cocokkan invoice dan bukti serah terima; lakukan pengingat rutin sesuai jatuh tempo.'
        else:
            risk, severity = 'Rendah', 4
            action = 'Saldo belum menunjukkan tunggakan material; lanjutkan pemantauan dan rekonsiliasi pembayaran.'
        customers.append({
            'group': current_group or '—', 'name': row['name2'] or 'Customer tanpa nama',
            'total': _billion(values['total']), 'current': _billion(values['current']),
            '1_45': _billion(values['0_45']), '46_135': _billion(values['46_135']),
            '136_365': _billion(values['136_365']), 'over_365': _billion(values['over_365']),
            'exposure': exposure, 'risk': risk, 'severity': severity, 'action': action,
            '_values': values.copy(),
        })
    customers.sort(key=lambda item: (item['severity'], -item['exposure'], item['name'].casefold()))
    overdue = totals['136_365'] + totals['over_365']
    bucket_chart = [
        {'key': key, 'label': label, 'value': max(ZERO, totals[key])}
        for key, label in (('current', 'Current'), ('0_45', '1–45 hari'),
                           ('46_135', '46–135 hari'), ('136_365', '136–365 hari'),
                           ('over_365', '>365 hari'))
    ]
    chart_total = sum((item['value'] for item in bucket_chart), ZERO)
    for item in bucket_chart:
        item['amount'] = _billion(item['value'])
        item['width'] = _width(item['value'], chart_total)
    late_customers = []
    for customer in customers:
        values = customer['_values']
        late = max(ZERO, values['46_135']) + max(ZERO, values['136_365']) + max(ZERO, values['over_365'])
        if late > ZERO:
            late_customers.append((customer, values, late))
    late_customers.sort(key=lambda item: (-item[2], item[0]['name'].casefold()))
    max_late = late_customers[0][2] if late_customers else ZERO
    customer_chart = []
    for customer, values, late in late_customers[:8]:
        segments = [
            {'key': key, 'amount': _billion(max(ZERO, values[key])),
             'width': _width(max(ZERO, values[key]), max_late)}
            for key in ('46_135', '136_365', 'over_365')
        ]
        customer_chart.append({'name': customer['name'], 'group': customer['group'],
                               'amount': _billion(late), 'segments': segments})
    for customer in customers:
        customer.pop('_values')
    return {
        'customers': customers,
        'total': _billion(totals['total']),
        'overdue': _billion(overdue),
        'over_365': _billion(totals['over_365']),
        'risk_count': sum(1 for row in customers if row['exposure'] > ZERO),
        'bucket_chart': bucket_chart,
        'customer_chart': customer_chart,
        'period': aging['report']['period_label'] if 'period_label' in aging['report'] else '',
        'source_rows': aging['included_count'],
        'filters': request_filters(query_args),
    }


def request_filters(query_args):
    """Report whether the user requested a constrained customer or period view."""
    return any(query_args.get(key) for key in ('month', 'year', 'group', 'name', 'soldto', 'customer', 'q'))
