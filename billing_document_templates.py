"""Paginating billing PDFs, using authoritative invoice state and editable text."""
import io
from decimal import Decimal
from xml.sax.saxutils import escape

from document_branding import draw_letterhead_logo, draw_letterhead_footer
from document_periods import format_document_period
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY, TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import inch
from reportlab.pdfgen import canvas
from reportlab.platypus import (BaseDocTemplate, Frame, KeepTogether, LongTable,
                               PageTemplate, Paragraph, Spacer, Table, TableStyle)


FINANCIAL_ROWS = (
    ('Harga Jual', 'harga_jual'), ('DPP', 'dpp'), ('PPN 12%', 'ppn'),
    ('PPh 1,5%', 'pph'), ('Nilai Piutang (SAP)', 'nilai_piutang'),
    ('Tagihan WAPU (DPP - PPh)', 'tagihan_wapu'),
    ('Tagihan WAPU (DPP + PPN - PPh)', 'tagihan_wapu_dpp_ppn'),
)
TITLES = {
    'e_invoice_1': 'E-INVOICE 1',
    'bastb': 'BERITA ACARA SERAH TERIMA BARANG (BASTB)',
    'lampiran_bastb': 'LAMPIRAN BASTB',
}


def html_text(value):
    return escape(str(value or '-')).replace('\n', '<br/>')


def quantity_label(value):
    result = format(Decimal(value or '0'), ',f')
    return result.replace(',', '_').replace('.', ',').replace('_', '.')


def unit_price_label(value):
    """Keep source precision (up to six decimals) instead of rounding unit prices."""
    whole, separator, fraction = format(Decimal(value or '0'), ',f').partition('.')
    return 'Rp ' + whole.replace(',', '.') + ',' + fraction.ljust(2, '0')


def create_invoice_two(state, fonts, date_formatter, money_formatter):
    fields, invoice = state['fields'], state['selected_invoice']
    amounts = invoice['amount_options'][fields.get('pembulatan_nominal', '')]
    normal, bold = fonts
    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=(4 * inch, 6 * inch))
    pdf.setTitle('INVOICE - ' + invoice['invoice'])
    # Use the same 96 dpi layout units as the browser preview.
    pdf.scale(.75, .75)
    width, height = 384, 576
    left, right, frame_top = 26, width - 26, 16
    content_width = right - left
    pdf.setLineWidth(.8)

    def text(value, x, y, span, size=6.5, *, font=normal, align=TA_LEFT,
             color=colors.black, underline=False):
        style = ParagraphStyle('InvoiceTwo', fontName=font, fontSize=size,
                               leading=size * 1.25, alignment=align, textColor=color)
        content = html_text(value)
        block = Paragraph(f'<u>{content}</u>' if underline else content, style)
        _, block_height = block.wrap(span, height)
        block.drawOn(pdf, x, height - y - block_height)
        return y + block_height

    def box(x, y, span, box_height):
        pdf.rect(x, height - y - box_height, span, box_height, fill=0, stroke=1)

    def rule(x, y, span):
        pdf.line(x, height - y, x + span, height - y)

    draw_letterhead_logo(pdf, left + 4, height - 28, width=51)
    title_end = text('INVOICE', left, 69, content_width, 10, font=bold, align=TA_CENTER)
    title_width = pdf.stringWidth('INVOICE', bold, 10)
    rule((width - title_width) / 2, title_end - 2, title_width)
    top = text('No.: ' + invoice['invoice'], left, title_end + 1, content_width,
               6, align=TA_CENTER) + 7

    value_x = left + 69

    def detail(label, value, y, *, font=normal):
        text(label, left, y, 58)
        text(':', left + 61, y, 5)
        return text(value, value_x, y, right - value_x, font=font) + 7

    top = detail('Sudah terima dari', fields['penerima'], top, font=bold)
    top = detail('Uang Sejumlah', amounts['terbilang'], top, font='Helvetica-BoldOblique')
    amount_text = money_formatter(amounts['nilai_piutang']).removeprefix('Rp ')
    amount_width = max(105, pdf.stringWidth(amount_text, bold, 7) + 24)
    text('Terbilang', left, top + 8, 58)
    text(':', left + 61, top + 8, 5)
    box(value_x, top, amount_width, 25)
    text('Rp.', value_x + 3, top + 8, 20, 7)
    text(amount_text, value_x + 23, top + 8, amount_width - 26, 7, font=bold, align=TA_RIGHT)
    top = detail('Untuk Pembayaran', fields['nama_proyek'].upper(), top + 32)

    ref_x = left + 34
    top = text('Berdasarkan:', ref_x, top, 102, font=bold) + 1
    for label, value in (('Purchase Order (PO) No.', invoice['spb']),
                         ('Berita Acara Serah Terima Barang', invoice.get('nomor_bastb'))):
        label_end = text(label, ref_x, top, 102)
        text(':', ref_x + 104, top, 6)
        value_end = text(value, ref_x + 112, top, right - ref_x - 112, 6)
        top = max(label_end, value_end)

    lower_top = top + 15
    due = fields['tanggal_jatuh_tempo']
    box(left, lower_top + 6, 94, 16)
    rule(left, lower_top + 14, 94)
    text('Jatuh Tempo Pembayaran', left, lower_top + 6, 94, 6, font=bold, align=TA_CENTER)
    text(date_formatter(due) if due else '-', left, lower_top + 14, 94, 6, align=TA_CENTER)
    note_top = lower_top + 29
    note_width = content_width * .51
    note_end = text('Catatan:', left + 2, note_top + 2, note_width - 4, 6,
                    font=bold, color=colors.HexColor('#c00000'), underline=True)
    note_end = text(
        'Batas waktu verifikasi dokumen tagihan maksimal 15 (lima belas) hari kalender sejak tanggal invoice. '
        'Jika dalam jangka waktu tersebut tidak ada konfirmasi atau keberatan tertulis, '
        'tagihan dianggap telah sesuai dan bersifat final.',
        left + 2, note_end, note_width - 4, 6, align=TA_JUSTIFY,
    )
    if fields.get('catatan'):
        note_end = text(fields['catatan'], left + 2, note_end + 2, note_width - 4, 6)
    box(left, note_top, note_width, note_end - note_top + 2)

    sign_width = content_width * .45
    sign_x = right - sign_width
    location = ', '.join(filter(None, (fields.get('tempat_surat'), date_formatter(fields['tanggal_surat']))))
    sign_top = text(location, sign_x, lower_top, sign_width, align=TA_CENTER)
    sign_top = text('PT. Semen Indonesia (Persero) Tbk.', sign_x, sign_top, sign_width,
                    font=bold, align=TA_CENTER)
    pdf.saveState()
    pdf.setFillAlpha(.32)
    draw_letterhead_logo(pdf, sign_x + (sign_width - 44) / 2, height - sign_top - 14, width=44)
    pdf.restoreState()
    name_end = text(fields['pengirim'], sign_x, sign_top + 54, sign_width,
                    font=bold, align=TA_CENTER, underline=True)
    sign_end = text(fields['jabatan_pengirim'], sign_x, name_end, sign_width, font=bold, align=TA_CENTER)
    footer_end = text('Soldto : ' + (invoice['soldto'] or '-'), left,
                      max(note_end + 2, sign_end) + 4, content_width)
    frame_bottom = footer_end + 8
    if frame_bottom > height - frame_top:
        raise ValueError('Isian E -  Invoice ( ADHI PERSADA BETON ) terlalu panjang untuk satu lembar. Ringkas catatan atau isian dokumen.')
    pdf.setLineWidth(1.5)
    box(15, frame_top, width - 30, frame_bottom - frame_top)
    pdf.showPage()
    pdf.save()
    buffer.seek(0)
    return buffer


def create_billing_pdf(state, *, logo, fonts, date_formatter, money_formatter):
    """Render a single invoice or a paginated billing document."""
    kind, fields, invoice = state['kind'], state['fields'], state['selected_invoice']
    if kind == 'e_invoice_1':
        from invoice_one import create_invoice_one
        return create_invoice_one(state, logo, fonts, date_formatter, money_formatter)
    if kind == 'e_invoice_2':
        return create_invoice_two(state, fonts, date_formatter, money_formatter)
    if kind == 'e_invoice_3':
        from invoice_three import create_invoice_three
        return create_invoice_three(state, fonts, date_formatter, money_formatter)
    if kind == 'bap':
        from bap_payment import create_bap_pdf
        from billing_documents import terbilang_rupiah
        return create_bap_pdf(state, fonts, date_formatter, money_formatter, terbilang_rupiah)
    normal, bold = fonts
    width, height = A4
    margin, content_width = 39, width - 78
    buffer = io.BytesIO()
    title = TITLES[kind]
    document = BaseDocTemplate(
        buffer, pagesize=A4, leftMargin=margin, rightMargin=margin,
        topMargin=93, bottomMargin=65, title=title,
        author='PT Semen Indonesia (Persero) Tbk', allowSplitting=1,
    )

    def page_brand(pdf, _document):
        draw_letterhead_logo(pdf, margin, height - 18, width=72)
        draw_letterhead_footer(pdf, f'Halaman {pdf.getPageNumber()}', fonts)

    frame = Frame(margin, 65, content_width, height - 158,
                  leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0)
    document.addPageTemplates(PageTemplate(id='Billing', frames=[frame], onPage=page_brand))
    styles = {
        'body': ParagraphStyle('Body', fontName=normal, fontSize=9, leading=12.7,
                               spaceAfter=6, alignment=TA_LEFT),
        'small': ParagraphStyle('Small', fontName=normal, fontSize=8, leading=10.2,
                                spaceAfter=0, alignment=TA_LEFT),
        'title': ParagraphStyle('Title', fontName=bold, fontSize=15, leading=19,
                                spaceAfter=7, alignment=TA_CENTER),
        'section': ParagraphStyle('Section', fontName=bold, fontSize=9.5, leading=13,
                                  spaceBefore=6, spaceAfter=5, keepWithNext=True),
        'amount': ParagraphStyle('Amount', fontName=normal, fontSize=8.4, leading=11.5,
                                 alignment=TA_RIGHT),
        'signature': ParagraphStyle('Signature', fontName=normal, fontSize=8.5, leading=12,
                                    alignment=TA_CENTER),
    }

    def p(value, style='body', html=False):
        return Paragraph(value if html else html_text(value), styles[style])

    def gap(amount=7):
        return Spacer(1, amount)

    def section(value):
        return p(value, 'section')

    def reference_rows(include_extra=True):
        rows = [('Nomor invoice', invoice['invoice']), ('Nomor SPB / PO', invoice['spb']),
                ('SOLDTO', invoice['soldto']), ('Nomor Faktur Pajak', invoice['faktur_pajak']),
                ('Periode', fields.get('periode') or format_document_period(invoice['bulan_release']))]
        if include_extra:
            rows += [('Nomor Surat / NPO sumber', invoice.get('nomor_surat_npo')),
                     ('TPP / FP', invoice.get('tpp_fp')),
                     ('Nomor kontrak', fields.get('nomor_kontrak'))]
        return rows

    def key_values(rows, widths=None):
        cells = [[p(label, 'small'), p(value, 'small')] for label, value in rows]
        table = LongTable(cells, colWidths=widths or [143, content_width - 143],
                          splitByRow=1, splitInRow=1, hAlign='LEFT')
        table.setStyle(TableStyle([
            ('VALIGN', (0, 0), (-1, -1), 'TOP'),
            ('LEFTPADDING', (0, 0), (-1, -1), 0),
            ('RIGHTPADDING', (0, 0), (-1, -1), 7),
            ('TOPPADDING', (0, 0), (-1, -1), 1.5),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 1.5),
        ]))
        return table

    def data_table(headers, rows, widths):
        cells = [[p('<b>' + html_text(value) + '</b>', 'small', html=True) for value in headers]]
        cells.extend([[p(value, 'small') for value in row] for row in rows])
        table = LongTable(cells, colWidths=widths, repeatRows=1,
                          splitByRow=1, splitInRow=1, hAlign='LEFT')
        table.setStyle(TableStyle([
            ('GRID', (0, 0), (-1, -1), .5, colors.HexColor('#74867e')),
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#eaf3ef')),
            ('VALIGN', (0, 0), (-1, -1), 'TOP'),
            ('TOPPADDING', (0, 0), (-1, -1), 7),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 7),
            ('LEFTPADDING', (0, 0), (-1, -1), 7),
            ('RIGHTPADDING', (0, 0), (-1, -1), 7),
        ]))
        return table

    def financial_summary():
        rows = [[p(label, 'small'), p(money_formatter(invoice[field]), 'amount')]
                for label, field in FINANCIAL_ROWS]
        table = LongTable(rows, colWidths=[content_width - 190, 190],
                          splitByRow=1, splitInRow=1, hAlign='LEFT')
        table.setStyle(TableStyle([
            ('VALIGN', (0, 0), (-1, -1), 'TOP'),
            ('LINEBELOW', (0, 0), (-1, -1), .3, colors.HexColor('#d7e1dc')),
            ('BACKGROUND', (0, 4), (-1, 4), colors.HexColor('#eaf3ef')),
            ('TOPPADDING', (0, 0), (-1, -1), 3.5),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 3.5),
            ('LEFTPADDING', (0, 0), (-1, -1), 8),
            ('RIGHTPADDING', (0, 0), (-1, -1), 8),
        ]))
        return table

    def item_table():
        material = invoice.get('jenis_material') or '-'
        specification = invoice.get('spesifikasi')
        if specification:
            material += '\nSpesifikasi: ' + specification
        return data_table(
            ['No', 'Material / Barang', 'Quantity (ton)', 'Harga Satuan / ton', 'Harga Jual'],
            [['1', material, quantity_label(invoice['quantity']),
              unit_price_label(invoice['harga_per_ton']), money_formatter(invoice['harga_jual'])]],
            [30, content_width - 345, 65, 120, 130],
        )

    def notes():
        if fields.get('catatan'):
            return [gap(6), p('<b>Catatan:</b> ' + html_text(fields['catatan']), html=True)]
        return []

    def signatures(receiver=False):
        issuer = [p('Pihak Pengirim' if receiver else 'Penandatangan', 'signature'),
                  p('PT Semen Indonesia (Persero) Tbk', 'signature'),
                  p(fields['jabatan_pengirim'], 'signature'), gap(42),
                  p('<b>' + html_text(fields['pengirim']) + '</b>', 'signature', html=True)]
        columns = [issuer]
        if receiver:
            columns.append([
                p('Pihak Penerima', 'signature'), p(fields['penerima'], 'signature'),
                p(fields.get('jabatan_penerima') or '........................', 'signature'), gap(42),
                p('<b>' + html_text(fields.get('nama_penerima') or '........................') + '</b>',
                  'signature', html=True),
            ])
        table = Table([columns], colWidths=[content_width / len(columns)] * len(columns),
                      hAlign='RIGHT')
        table.setStyle(TableStyle([('VALIGN', (0, 0), (-1, -1), 'TOP'),
                                   ('LEFTPADDING', (0, 0), (-1, -1), 12),
                                   ('RIGHTPADDING', (0, 0), (-1, -1), 12)]))
        # Keep signing areas together; the route reports an oversized block clearly.
        signature_date = date_formatter(fields['tanggal_surat'])
        return [KeepTogether([gap(12), p(signature_date, 'body'), table])]

    document_number = fields.get('nomor_surat') or invoice['invoice']
    story = [p(title, 'title'), p('Nomor: ' + document_number, 'small'), gap(7),
             key_values([('Perihal', fields.get('perihal'))]), gap(4)]

    if kind == 'bastb':
        handover_date = fields.get('tanggal_serah_terima') or fields['tanggal_surat']
        story += [p('Dokumen ini disiapkan sebagai berita acara serah terima barang berdasarkan '
                    'data tagihan dan PO berikut. Konfirmasi para pihak dibubuhkan pada bagian tanda tangan.'),
                  key_values([
                      ('Tanggal serah terima', date_formatter(handover_date)),
                      ('Lokasi serah terima', fields.get('lokasi_serah_terima')),
                      ('Pengirim', 'PT Semen Indonesia (Persero) Tbk'),
                      ('Penerima', fields['penerima']), ('Alamat penerima', fields.get('alamat')),
                      *reference_rows(),
                  ]), section('Rincian Barang'), item_table(),
                  key_values([
                      ('Nilai Piutang (SAP)', money_formatter(invoice['nilai_piutang'])),
                      ('Sisa quantity PO', quantity_label(invoice.get('sisa_quantity')) + ' ton'),
                  ])]
        story += notes() + signatures(receiver=True)

    elif kind == 'lampiran_bastb':
        story += [key_values([
            ('Tanggal dokumen', date_formatter(fields['tanggal_surat'])),
            ('Penerima', fields['penerima']),
            ('Tanggal serah terima', date_formatter(fields.get('tanggal_serah_terima')
                                                    or fields['tanggal_surat'])),
            ('Lokasi serah terima', fields.get('lokasi_serah_terima')),
        ]), section('Referensi Dokumen Sumber'),
                  data_table(['SPB / PO', 'Invoice', 'Faktur Pajak'],
                             [[invoice['spb'], invoice['invoice'], invoice['faktur_pajak']]],
                             [content_width * .36, content_width * .36, content_width * .28]),
                  gap(), key_values([
                      ('SOLDTO', invoice['soldto']),
                      ('Nomor Surat / NPO sumber', invoice.get('nomor_surat_npo')),
                      ('TPP / FP', invoice.get('tpp_fp')),
                      ('Nomor kontrak', fields.get('nomor_kontrak')),
                      ('Periode', fields.get('periode') or format_document_period(invoice['bulan_release'])),
                      ('Sisa quantity PO', quantity_label(invoice.get('sisa_quantity')) + ' ton'),
                  ]), section('Lampiran Rincian Barang'), item_table(),
                  section('Total Nilai Tagihan'), financial_summary()]
        story += notes() + signatures(receiver=True)
    else:
        raise ValueError('Jenis template dokumen tidak tersedia.')

    document.build(story)
    buffer.seek(0)
    return buffer
