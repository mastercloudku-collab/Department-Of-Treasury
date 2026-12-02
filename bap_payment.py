"""Berita Acara Pembayaran calculations and PDF layout."""
from decimal import Decimal
from io import BytesIO
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import Flowable, KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from document_branding import draw_letterhead_logo
from invoice_items import calculated_from_sale, money


PAYMENT_ROWS = (
    ('a.', 'Uang Muka', 'advance', ''),
    ('b.', 'Nilai Pekerjaan s/d BAP Saat Ini (netto)', 'cumulative', ''),
    ('c.', 'Nilai Pekerjaan s/d BAP Yang Lalu (netto)', 'previous', ''),
    ('d.', 'Nilai Pekerjaan BAP Ini (netto)', 'work', 'a + b − c'),
    ('e.', 'Potongan-Potongan', '', ''),
    ('(i)', 'Retensi s/d Saat Ini', 'retention_to_date', ''),
    ('', 'Retensi s/d Yang Lalu', 'previous_retention', ''),
    ('', 'Retensi Saat Ini', 'retention', ''),
    ('(ii)', 'Pengembalian Uang Muka s/d Saat Ini', 'recovery_to_date', ''),
    ('', 'Pengembalian Uang Muka s/d Yang Lalu', 'previous_recovery', ''),
    ('', 'Pengembalian Uang Muka Saat Ini', 'recovery', ''),
    ('(iii)', 'Jumlah Potongan', 'deductions', '(i) + (ii)'),
    ('f.', 'Pembayaran Termin BAP Ini (netto)', 'net', 'd − e(iii)'),
    ('g.', 'Dasar Pengenaan Pajak', 'dpp', 'f × 11/12'),
    ('h.', 'PPN 12%', 'vat', 'g × 12%'),
    ('i.', 'Pembayaran Termin BAP Ini (bruto)', 'gross', 'f + h'),
    ('j.', 'PPh', 'withholding', ''),
    ('k.', 'Potongan Lain-Lain', 'other', ''),
    ('l.', 'Total Pembayaran Termin BAP Ini', 'total', 'i − j − k'),
)


def payment_amounts(fields, invoice):
    def entered(key):
        return Decimal(fields.get('bap_' + key) or '0')

    advance = entered('uang_muka')
    previous = entered('sebelumnya')
    sale = Decimal(invoice['harga_jual'])
    retention_to_date, previous_retention = entered('retensi_kumulatif'), entered('retensi_lalu')
    recovery_to_date, previous_recovery = entered('pengembalian_kumulatif'), entered('pengembalian_lalu')
    retention = retention_to_date - previous_retention
    recovery = recovery_to_date - previous_recovery
    deductions = retention + recovery
    work = advance + sale
    net = work - deductions
    tax = calculated_from_sale({}, net)
    dpp, vat = Decimal(money(tax['dpp'])), Decimal(money(tax['ppn']))
    gross = net + vat
    withholding = Decimal(fields.get('bap_pph') or invoice.get('pph') or '0')
    other = entered('potongan_lain')
    return dict(advance=advance, cumulative=previous + sale, previous=previous, work=work,
                retention_to_date=retention_to_date, previous_retention=previous_retention, retention=retention,
                recovery_to_date=recovery_to_date, previous_recovery=previous_recovery, recovery=recovery,
                deductions=deductions, net=net, dpp=dpp, vat=vat, gross=gross, withholding=withholding,
                other=other, total=gross - withholding - other)


class SignatureLogo(Flowable):
    width = 60
    height = 45

    def draw(self):
        draw_letterhead_logo(self.canv, 0, self.height - 3, width=self.width)


def create_bap_pdf(state, fonts, date_formatter, money_formatter, words_formatter):
    fields, invoice = state['fields'], state['selected_invoice']
    normal, bold = fonts
    output = BytesIO()
    title = fields.get('judul_bap')
    if not title or title == 'BAP':
        title = 'BERITA ACARA PEMBAYARAN'
    document = SimpleDocTemplate(output, pagesize=A4, leftMargin=13 * mm, rightMargin=13 * mm,
                                 topMargin=11 * mm, bottomMargin=11 * mm, title=title)

    def paragraph(value, *, strong=False, align=0, size=8, underline=False):
        text = escape(str(value or '—')).replace('\n', '<br/>')
        return Paragraph(f'<u>{text}</u>' if underline else text, ParagraphStyle(
            'BAP', fontName=bold if strong else normal, fontSize=size, leading=size * 1.27, alignment=align))

    def table(rows, widths, extra=()):
        result = Table(rows, colWidths=[document.width * width - 12 * width for width in widths])
        result.setStyle(TableStyle([
            ('VALIGN', (0, 0), (-1, -1), 'TOP'),
            ('LEFTPADDING', (0, 0), (-1, -1), 3), ('RIGHTPADDING', (0, 0), (-1, -1), 3),
            ('TOPPADDING', (0, 0), (-1, -1), 1), ('BOTTOMPADDING', (0, 0), (-1, -1), 1),
            *extra,
        ]))
        return result

    party_one = fields['penerima']
    party_two = 'PT Semen Indonesia (Persero) Tbk'
    story = [paragraph(title, strong=True, align=TA_CENTER, size=13, underline=True),
             paragraph(fields['nomor_surat'], strong=True, align=TA_CENTER), Spacer(1, 12),
             paragraph('Yang bertanda tangan di bawah ini:'), Spacer(1, 5)]
    parties = (
        ('1.', fields.get('nama_penerima'), fields.get('jabatan_penerima'), party_one, 'PIHAK KESATU'),
        ('2.', fields['pengirim'], fields['jabatan_pengirim'], party_two, 'PIHAK KEDUA'),
    )
    for number, name, role, company, party in parties:
        story.extend([table([
            [paragraph(number), paragraph('Nama'), paragraph(name)],
            ['', paragraph('Jabatan'), paragraph(f'{role or "—"} dalam hal ini bertindak untuk dan atas nama '
                                                 f'{company}, selanjutnya disebut {party}.')],
        ], (.04, .13, .83)), Spacer(1, 5)])
    story.extend([paragraph('Berdasarkan PO (Purchase Order)', strong=True), Spacer(1, 3)])
    refs = invoice.get('po_references', [])
    po_rows = []
    for reference in refs:
        start = date_formatter(reference['date']) if reference.get('date') else '—'
        end = date_formatter(fields['bap_akhir_po']) if fields.get('bap_akhir_po') else ''
        po_rows.extend([
            ('No PO', reference['number']), ('Tgl PO', start),
            ('Nilai PO', money_formatter(reference['nilai_total_po']) if reference.get('nilai_total_po') else '—'),
            ('Periode PO', f'{start} s.d. {end}' if end else '—'),
        ])
    baop_number = fields.get('nomor_baop') or invoice.get('nomor_baop') or '—'
    if fields.get('bap_tanggal_baop'):
        baop_number += ' — ' + date_formatter(fields['bap_tanggal_baop'])
    po_rows.extend([
        ('Nomor dan tanggal BAOP', baop_number),
        ('Periode BAOP', fields.get('bap_periode_baop') or invoice.get('periode_display')),
    ])
    story.extend([table([[paragraph(label), paragraph(value)] for label, value in po_rows], (.28, .72)),
                  Spacer(1, 8),
                  paragraph(fields.get('uraian_bap') or
                            'Sesuai Purchase Order dan Berita Acara Opname Pekerjaan tersebut, '
                            'PIHAK KEDUA berhak menerima pembayaran dari PIHAK KESATU sebagai berikut:'),
                  Spacer(1, 6), paragraph('Perhitungan Pembayaran:', strong=True, underline=True)])
    amounts = payment_amounts(fields, invoice)
    lines = []
    for code, label, key, formula in PAYMENT_ROWS:
        strong = code.endswith('.')
        amount = money_formatter(amounts[key]) if key and amounts[key] else '—' if key else ''
        lines.append([paragraph(code, strong=strong) if code else '',
                      paragraph(label, strong=strong), paragraph(formula) if formula else '',
                      paragraph(amount, strong=strong, align=TA_RIGHT) if amount else ''])
    total = amounts['total']
    words = ('Minus ' if total < 0 else '') + words_formatter(abs(total), omit_zero_sen=True)
    story.extend([table(lines, (.06, .56, .14, .24), (
        ('LINEABOVE', (0, -1), (-1, -1), .6, colors.black),
        ('LINEBELOW', (0, -1), (-1, -1), .6, colors.black),
    )), Spacer(1, 9), paragraph('Terbilang: ' + words, strong=True), Spacer(1, 8),
        paragraph('Demikian Berita Acara ini dibuat dengan sebenarnya untuk dapat dipergunakan sebagaimana mestinya.')])
    if fields.get('catatan'):
        story.append(paragraph(fields['catatan']))
    signature_date = ', '.join(filter(None, (fields.get('tempat_surat'), date_formatter(fields['tanggal_surat']))))
    story.append(KeepTogether([Spacer(1, 12), table([
        ['', paragraph(signature_date)],
        [paragraph(f'PIHAK KESATU\n{party_one}', strong=True), paragraph(f'PIHAK KEDUA\n{party_two}', strong=True)],
        [Spacer(1, 45), SignatureLogo()],
        [paragraph(fields.get('nama_penerima'), strong=True, underline=True),
         paragraph(fields['pengirim'], strong=True, underline=True)],
        [paragraph(fields.get('jabatan_penerima')), paragraph(fields['jabatan_pengirim'])],
    ], (.69, .31))]))

    def frame(pdf, doc):
        width, height = doc.pagesize
        pdf.rect(8 * mm, 7 * mm, width - 16 * mm, height - 14 * mm)

    document.build(story, onFirstPage=frame, onLaterPages=frame)
    output.seek(0)
    return output
