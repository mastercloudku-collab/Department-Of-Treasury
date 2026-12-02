"""Print the ICS payment receipt as a standalone A4 document."""
from io import BytesIO
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import Image, Paragraph, Spacer, Table

from database_items import (amount_words_id, format_ics_approval_date, format_ics_due_date,
                            format_ics_invoice_address, format_idr)


LOGO = Path(__file__).parent / 'static' / 'sig-logo-transparent.png'
TITLE = 'TANDA PENERIMAAN PEMBAYARAN'
RULE = .75  # One CSS pixel at standard print scale.
FOOTER_TOP_PADDING = 14

BODY = ParagraphStyle('ICS receipt', fontName='Helvetica', fontSize=9, leading=12)
BOLD = ParagraphStyle('ICS bold', parent=BODY, fontName='Helvetica-Bold')
SMALL = ParagraphStyle('ICS small', parent=BODY, fontSize=8, leading=10)
CENTER = ParagraphStyle('ICS centered', parent=BODY, alignment=TA_CENTER)
CENTER_BOLD = ParagraphStyle('ICS centered bold', parent=BOLD, alignment=TA_CENTER)
BRAND = ParagraphStyle('ICS brand', parent=SMALL, alignment=TA_CENTER, fontSize=7, leading=8.5)
BANK = ParagraphStyle('ICS bank', parent=BOLD, alignment=TA_CENTER, leading=10.5)
DUE = ParagraphStyle('ICS due date', parent=BOLD, alignment=TA_CENTER, leading=10.5)
RIGHT = ParagraphStyle('ICS amount', parent=BODY, alignment=TA_RIGHT)
RECEIPT_NUMBER = ParagraphStyle('ICS receipt number', parent=RIGHT, fontSize=10.5, leading=13)
ITALIC = ParagraphStyle('ICS terbilang', parent=BODY, fontName='Helvetica-Oblique')
HEADING = ParagraphStyle('ICS title', parent=CENTER, fontName='Helvetica-Bold',
                         fontSize=12, leading=16, rightIndent=90)


class ApprovalLogo(Image):
    def draw(self):
        self.canv.saveState()
        self.canv.setFillAlpha(.3)
        super().draw()
        self.canv.restoreState()


def paragraph(value, style=BODY):
    return Paragraph('<br/>'.join(escape(line) for line in str(value).splitlines()), style)


def receipt_header(fields, width):
    left = 136
    right = width - left
    details_inset = 9
    address = format_ics_invoice_address(fields.get('Alamat 1'), fields.get('Provinsi'))
    details = Table([
        [paragraph('Terima dari', BOLD), ':', paragraph(fields.get('Tagihan') or '?', BOLD)],
        [paragraph('Alamat', BOLD), ':', paragraph(address)],
        [paragraph('Berupa', BOLD), ':', paragraph(fields.get('Jenis') or '?')],
    ], colWidths=[62 + details_inset, 10, right - 72 - details_inset], style=[
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('LEFTPADDING', (0, 0), (-1, -1), 0),
        ('LEFTPADDING', (0, 0), (0, -1), details_inset),
        ('TOPPADDING', (0, 0), (-1, -1), 2),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 2),
        ('FONTSIZE', (1, 0), (1, -1), 9),
    ])
    logo = Image(str(LOGO), width=99, height=57)
    company = [logo, Spacer(1, 8), paragraph(
        'PT. SEMEN INDONESIA (Persero) Tbk.\nSouth Quarter Tower A Lt. 19-20\n'
        'Jl. RA Kartini Kav.8,\nJakarta Selatan 12430, Indonesia\n'
        'p.: +62 21 5261174  f.: +62 21 5261176', BRAND)]
    receipt_number = fields.get('No. NDO') or '____________________________'
    content = [Paragraph(f'<u>{TITLE}</u>', HEADING), Spacer(1, 10),
               paragraph(f'No.: {receipt_number}', RECEIPT_NUMBER), Spacer(1, 4), details]
    return Table([[company, content]], colWidths=[left, right], style=[
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('ALIGN', (0, 0), (0, 0), 'CENTER'),
        ('TOPPADDING', (0, 0), (0, 0), 0),
        ('LEFTPADDING', (0, 0), (-1, -1), 0),
        ('RIGHTPADDING', (0, 0), (-1, -1), 0),
    ])


def receipt_footer(fields, width):
    columns = [width * .42, width * .24, width * .34]
    bank_left_shift = 15
    due_left_shift = 30
    due = Table([[paragraph('Tanggal Jatuh Tempo', DUE)],
                 [paragraph(format_ics_due_date(fields.get('Jatuh Tempo')), DUE)]],
                colWidths=[columns[1] - 12], style=[
                    ('BOX', (0, 0), (-1, -1), RULE, colors.black),
                    ('LINEBELOW', (0, 0), (-1, 0), RULE, colors.black),
                    ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
                    ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
                    ('TOPPADDING', (0, 0), (-1, 0), 8),
                    ('BOTTOMPADDING', (0, 0), (-1, 0), 8),
                    ('TOPPADDING', (0, 1), (-1, 1), 2),
                    ('BOTTOMPADDING', (0, 1), (-1, 1), 2),
                ])
    due.hAlign = 'CENTER'
    bank = paragraph(
        'BANK :\nBank Mandiri Cabang Gresik\n140.0066614000\n'
        'a/n. PT. Semen Indonesia (Persero) Tbk.', BANK)
    note = paragraph(
        'Catatan: Pembayaran dianggap lunas, apabila pembayaran sudah masuk ke rekening tersebut di atas.', SMALL)
    name = fields.get('Approved') or fields.get('Nama 2') or ''
    date = format_ics_approval_date(fields.get('Tanggal Pajak'))
    logo = ApprovalLogo(str(LOGO), width=73, height=42)
    signature = Table([[paragraph(name, CENTER_BOLD)]], colWidths=[108], minRowHeights=[12], style=[
        ('TOPPADDING', (0, 0), (0, 0), 1),
        ('BOTTOMPADDING', (0, 0), (0, 0), 1),
    ])
    approval = [paragraph(f'Gresik, {date}', CENTER),
                paragraph(fields.get('Jabatan', ''), CENTER_BOLD), Spacer(1, 8),
                logo, Spacer(1, 10), signature]
    return Table([[bank, due, approval], [note, '', '']], colWidths=columns,
                 minRowHeights=[110, 0], style=[
                     ('VALIGN', (0, 0), (-1, -1), 'TOP'),
                     ('ALIGN', (2, 0), (2, 0), 'CENTER'),
                     ('TOPPADDING', (0, 0), (0, 0), 24),
                     ('TOPPADDING', (1, 0), (1, 0), 22 - FOOTER_TOP_PADDING),
                     ('LEFTPADDING', (0, 0), (0, 0), 6 - bank_left_shift),
                     ('RIGHTPADDING', (0, 0), (0, 0), 6 + bank_left_shift),
                     ('LEFTPADDING', (1, 0), (1, 0), 6 - due_left_shift),
                     ('RIGHTPADDING', (1, 0), (1, 0), 6 + due_left_shift),
                     ('LEFTPADDING', (0, 1), (0, 1), 0),
                 ])


def create_ics_invoice_pdf(fields):
    output = BytesIO()
    page_width, page_height = A4
    document = Canvas(output, pagesize=A4)
    document.setTitle(TITLE)
    document.setViewerPreference('PrintScaling', 'None')
    margin = 32
    width = page_width - 2 * margin
    available_height = page_height - 2 * margin
    total = fields.get('Total', '')
    rows = [
        [receipt_header(fields, width - 24), '', ''],
        [paragraph(label, CENTER_BOLD) for label in ('No.', 'URAIAN', 'JUMLAH')],
        [paragraph('1', CENTER), paragraph(fields.get('Uraian') or fields.get('Tagihan')
                                           or 'Pembayaran Faktur penjualan ICS'),
         paragraph(format_idr(fields.get('Harga Jual', '')), RIGHT)],
        ['', paragraph(fields.get('Ket PPn') or 'PPn'), paragraph(format_idr(fields.get('PPn', '')), RIGHT)],
        ['', paragraph(fields.get('Ket PPh') or 'PPh'), paragraph(format_idr(fields.get('PPH', '')), RIGHT)],
        ['', '', ''],
        ['', Paragraph('<b>Terbilang:</b> ' + escape(amount_words_id(total)), ITALIC),
         paragraph(format_idr(total), RIGHT)],
        [receipt_footer(fields, width - 24), '', ''],
    ]
    receipt = Table(rows, colWidths=[36, width - 164, 128],
                    minRowHeights=[139, 20, 22, 22, 22, 56, 34, 135], style=[
        ('SPAN', (0, 0), (-1, 0)),
        ('SPAN', (0, 7), (-1, 7)),
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('VALIGN', (0, 1), (-1, 1), 'MIDDLE'),
        ('VALIGN', (0, 6), (-1, 6), 'MIDDLE'),
        ('LEFTPADDING', (0, 0), (-1, -1), 12),
        ('RIGHTPADDING', (0, 0), (-1, -1), 12),
        ('LEFTPADDING', (0, 1), (0, 6), 6),
        ('RIGHTPADDING', (0, 1), (0, 6), 6),
        ('TOPPADDING', (0, 0), (-1, 0), 13),
        ('TOPPADDING', (0, 7), (-1, 7), FOOTER_TOP_PADDING),
        ('BOX', (0, 0), (-1, -1), RULE, colors.black),
        ('LINEBEFORE', (1, 1), (1, 6), RULE, colors.black),
        ('LINEBEFORE', (2, 1), (2, 6), RULE, colors.black),
        ('LINEBELOW', (0, 0), (-1, 1), RULE, colors.black),
        ('LINEBELOW', (0, 5), (-1, 6), RULE, colors.black),
    ])
    receipt_width, receipt_height = receipt.wrapOn(document, width, available_height)
    scale = min(1, width / receipt_width, available_height / receipt_height)
    document.translate((page_width - receipt_width * scale) / 2,
                       page_height - margin - receipt_height * scale)
    document.scale(scale, scale)
    receipt.drawOn(document, 0, 0)
    document.showPage()
    document.save()
    return output.getvalue()
