"""PO opname data and landscape Berita Acara Opname Pekerjaan PDF."""
from collections import defaultdict
from decimal import Decimal
from io import BytesIO
from itertools import groupby
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_RIGHT
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from bap_payment import SignatureLogo
from po_balances import normalize_po


TITLE = 'BERITA ACARA OPNAME PEKERJAAN (BAOP)'
SUPPLIER = 'PT. Semen Indonesia (Persero) Tbk'
DETAIL_COLUMNS = ('Volume (kg)', 'Harga Satuan', 'Jumlah Harga', 's/d Yang Lalu', 'Saat Ini',
                  's/d Saat Ini', 's/d Yang Lalu', 'Saat Ini', 's/d Saat Ini')


def add_opname_rows(invoices, rupiah):
    history = defaultdict(lambda: Decimal(0))

    def format_number(value):
        if value is None:
            return '—'
        text = format(value, ',f')
        if '.' in text:
            text = text.rstrip('0').rstrip('.')
        return text.translate(str.maketrans(',.', '.,'))

    def amount(value):
        return rupiah(value) if value is not None else '—'

    def numeric(value):
        return Decimal(value) if value not in ('', None) else None

    def multiply(quantity, price):
        return quantity * price if quantity is not None and price is not None else None

    def ratio(work, capacity):
        return format_number((work * 100 / capacity).quantize(Decimal('.01'))) + '%' if work is not None and capacity else '—'

    dated = sorted(invoices, key=lambda invoice: invoice['tanggal_faktur_pajak'])
    for date, batch in groupby(dated, key=lambda invoice: invoice['tanggal_faktur_pajak']):
        batch = list(batch)
        for invoice in batch:
            rows, values = [], []
            for index, reference in enumerate(invoice['po_references'], 1):
                key = normalize_po(reference['number'])
                capacity = numeric(reference['volume_po'])
                price = numeric(reference['harga_per_ton'])
                current = numeric(reference['billed_quantity'])
                previous = history[key] if date else None
                cumulative = previous + current if previous is not None and current is not None else None
                columns = (capacity, price / 1000 if price is not None else None, multiply(capacity, price),
                           previous, current, cumulative, multiply(previous, price), multiply(current, price),
                           multiply(cumulative, price))
                values.append(columns)
                description = ' · '.join(filter(None, (
                    reference.get('material') or invoice.get('jenis_material'), reference.get('specification') or invoice.get('spesifikasi'), reference['number'],
                )))
                rows.append([str(index), description, 'kg', *format_columns(columns, format_number, amount),
                             ratio(cumulative, capacity)])
            totals = tuple(sum(column) if None not in column else None for column in zip(*values))
            if totals:
                totals = (totals[0], None, *totals[2:])
                invoice['baop_total'] = ['', 'Total', '', *format_columns(totals, format_number, amount),
                                         ratio(totals[5], totals[0])]
            invoice['baop_rows'] = rows
        if date:
            for invoice in batch:
                for reference in invoice['po_references']:
                    key = normalize_po(reference['number'])
                    quantity = numeric(reference['billed_quantity'])
                    prior = history[key]
                    history[key] = prior + quantity if prior is not None and quantity is not None else None


def format_columns(columns, number, rupiah):
    return [number(value * 1000 if value is not None else None) if index in (0, 3, 4, 5) else rupiah(value)
            for index, value in enumerate(columns)]


def create_baop_pdf(state, fonts, date_formatter):
    fields, invoice = state['fields'], state['selected_invoice']
    regular, bold = fonts
    output = BytesIO()
    document = SimpleDocTemplate(output, pagesize=landscape(A4), title=TITLE,
                                 leftMargin=30, rightMargin=30, topMargin=25, bottomMargin=25)
    width = document.width - 12

    def p(value, *, strong=False, align=0, size=8):
        value = escape(str(value or '—')).replace('\n', '<br/>')
        return Paragraph(value, ParagraphStyle(
            'BAOP', fontName=bold if strong else regular, fontSize=size, leading=size * 1.25, alignment=align))

    meta = [
        ('Nomor', fields['nomor_surat']), ('Nama Mitra / Pemasok', SUPPLIER),
        ('Nomor PO', '\n'.join(ref['number'] for ref in invoice['po_references'])),
        ('Periode BAOP', fields.get('periode') or invoice.get('periode_display')),
    ]
    metadata = Table([[p(label), p(value)] for label, value in meta], colWidths=[110, width - 110])
    metadata.setStyle(TableStyle([('VALIGN', (0, 0), (-1, -1), 'TOP')]))
    headings = [
        ['No', 'Uraian Pekerjaan', 'Satuan', 'PO', '', '', 'Volume (kg)', '', '', 'Jumlah Harga', '', '', '% s/d Saat Ini'],
        ['', '', '', *DETAIL_COLUMNS, ''],
    ]
    rows = [[p(value, strong=True, align=TA_CENTER) if value else '' for value in row] for row in headings]
    for row in [*invoice['baop_rows'], invoice.get('baop_total', [])]:
        if row:
            rows.append([p(value, strong=row[1] == 'Total', align=TA_RIGHT if index >= 3 else 0, size=7) if value else ''
                         for index, value in enumerate(row)])
    fractions = (4, 17, 5, 7, 7, 9, 6, 6, 6, 8, 8, 8, 5)
    table = Table(rows, colWidths=[width * value / sum(fractions) for value in fractions], repeatRows=2)
    table.setStyle(TableStyle([
        ('GRID', (0, 0), (-1, -1), .55, colors.black),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('LEFTPADDING', (0, 0), (-1, -1), 3), ('RIGHTPADDING', (0, 0), (-1, -1), 3),
        *(('SPAN', (column, 0), (column, 1)) for column in (0, 1, 2, 12)),
        *(('SPAN', (column, 0), (column + 2, 0)) for column in (3, 6, 9)),
    ]))
    date = ', '.join(filter(None, (fields.get('tempat_surat'), date_formatter(fields['tanggal_surat']))))
    signers = Table([
        [p(fields['penerima'], strong=True), '', '', p(date)],
        [p('Menyetujui,'), p('Diverifikasi / diperiksa oleh,'), '', p(SUPPLIER, strong=True)],
        [Spacer(1, 42), '', '', [p('Diajukan oleh,'), SignatureLogo()]],
        [p(fields.get('nama_penerima'), strong=True), p(fields.get('baop_pemeriksa_1'), strong=True),
         p(fields.get('baop_pemeriksa_2'), strong=True), p(fields['pengirim'], strong=True)],
        [p(fields.get('jabatan_penerima')), p(fields.get('baop_jabatan_1')),
         p(fields.get('baop_jabatan_2')), p(fields['jabatan_pengirim'])],
    ], colWidths=[width * fraction for fraction in (.20, .23, .29, .28)])
    signers.setStyle(TableStyle([('VALIGN', (0, 0), (-1, -1), 'TOP')]))
    document.build([p(TITLE, strong=True, align=TA_CENTER, size=13), Spacer(1, 7), metadata,
                    Spacer(1, 9), table, KeepTogether([Spacer(1, 12), signers])])
    output.seek(0)
    return output
