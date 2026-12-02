"""Single-page invoice form matching the supplied bordered invoice reference."""
import io
import re
import textwrap
from xml.sax.saxutils import escape

from document_branding import COMPANY_INVOICE_ADDRESS, draw_letterhead_logo
from document_periods import format_document_period
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfgen import canvas
from reportlab.platypus import Paragraph


def create_invoice_one(state, logo, fonts, date_formatter, money_formatter):
    """Use fixed, checked areas so long input fails clearly instead of clipping."""
    fields, source = state['fields'], state['selected_invoice']
    amounts = source['amount_options'][fields.get('pembulatan_nominal', '')]
    normal, bold = fonts
    width, height = A4
    left, right = 35, width - 35
    body_width = right - left
    amount_left = right - 139
    content_left = left + 31
    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=A4)
    pdf.setTitle('INVOICE - ' + source['invoice'])
    pdf.setAuthor('PT Semen Indonesia (Persero) Tbk')
    pdf.setStrokeColor(colors.black)
    pdf.setFillColor(colors.black)
    pdf.setLineWidth(.8)

    def text(value, x, top, available_width, maximum, size=8.5, alignment=TA_LEFT,
             strong=False, html=False):
        style = ParagraphStyle(
            'InvoiceOne', fontName=bold if strong else normal, fontSize=size,
            leading=size * 1.27, alignment=alignment, spaceAfter=0,
        )
        body = value if html else escape(str(value or '-')).replace('\n', '<br/>')
        block = Paragraph(body, style)
        _, block_height = block.wrap(available_width, 1000)
        if block_height > maximum:
            raise ValueError('Isian terlalu panjang untuk format E - Invoice ( WIJAYA KARYA BETON ) satu halaman. '
                             'Ringkas alamat, rekening, proyek, atau catatan, lalu coba lagi.')
        block.drawOn(pdf, x, top - block_height)
        return top - block_height

    def line(y, x1=left, x2=right):
        pdf.line(x1, y, x2, y)

    outer_top = height - 30
    text('INVOICE', left + 10, height - 33, body_width - 20, 21,
         size=14, alignment=TA_CENTER, strong=True)
    invoice_word_width = pdf.stringWidth('INVOICE', bold, 14)
    center = width / 2
    pdf.line(center - invoice_word_width / 2, height - 51,
             center + invoice_word_width / 2, height - 51)
    text('No. ' + source['invoice'], left + 10, height - 55, body_width - 20,
         22, size=8, alignment=TA_CENTER)

    issuer_x, recipient_x = left + 12, left + body_width * .59 + 8
    issuer_width = 145
    issuer_logo_width = 76
    draw_letterhead_logo(pdf, issuer_x + (issuer_width - issuer_logo_width) / 2,
                         height - 63, width=issuer_logo_width)
    recipient_width = right - recipient_x - 12
    text('PT Semen Indonesia (Persero) Tbk.', issuer_x, height - 111,
         issuer_width, 16, size=6.5, alignment=TA_CENTER)
    issuer_address = fields.get('alamat_perusahaan') or COMPANY_INVOICE_ADDRESS
    issuer_address = '\n'.join(textwrap.fill(line, width=43) for line in issuer_address.splitlines())
    issuer_bottom = text(issuer_address, issuer_x, height - 124,
                         issuer_width, 50, size=6.6, alignment=TA_CENTER)
    text('Diterima dari :', recipient_x, height - 93, 58, 14,
         size=8, alignment=TA_RIGHT, strong=True)
    recipient_bottom = text(fields['penerima'], recipient_x + 63, height - 93,
                            min(recipient_width - 63, 172), 29, size=8, strong=True)
    if fields.get('alamat'):
        text('Alamat :', recipient_x, recipient_bottom - 4, 58, 14,
             size=8, alignment=TA_RIGHT, strong=True)
        address = escape(' '.join(fields['alamat'].split()))
        address = re.sub(
            r'\b(?:RT\.?\s*\d+\s+RW\.?\s*\d+|Jakarta\s+(?:Timur|Barat|Selatan|Utara|Pusat))\b',
            r'<nobr>\g<0></nobr>', address, flags=re.IGNORECASE,
        )
        recipient_bottom = text(address, recipient_x + 63, recipient_bottom - 4,
                                min(recipient_width - 63, 172), 60, size=8, html=True)
    if recipient_bottom < height - 175:
        raise ValueError('Penerima dan alamat terlalu panjang untuk area kepala E - Invoice ( WIJAYA KARYA BETON ). Ringkas isian lalu coba lagi.')

    columns_top = max(height - 180, min(issuer_bottom, recipient_bottom) - 10)
    columns_bottom = columns_top - 22
    # Column headings and a single source-backed transaction item.
    line(columns_top)
    line(columns_bottom)
    text('NO', left + 3, columns_top - 7, 25, 16, size=8.8,
         alignment=TA_CENTER, strong=True)
    text('URAIAN', content_left + 5, columns_top - 7,
         amount_left - content_left - 10, 16, size=8.8, alignment=TA_CENTER, strong=True)
    text('JUMLAH', amount_left + 5, columns_top - 7,
         right - amount_left - 10, 16, size=8.8, alignment=TA_CENTER, strong=True)
    text('1', left + 3, columns_bottom - 12, 25, 15, size=8.5, alignment=TA_CENTER)
    description_x, description_width = content_left + 10, amount_left - content_left - 20
    top = text('Pembayaran transaksi periode ' + (format_document_period(source.get('bulan_release', '')) or '-'),
               description_x, columns_bottom - 12, description_width, 34, size=8.5)
    top = text('Proyek: <b>' + escape(fields.get('nama_proyek') or fields['penerima']) + '</b>',
               description_x, top - 6, description_width, 35, size=8.5, html=True)
    top = text('Nomor SPB / PO: <b>' + escape(source['spb']) + '</b>', description_x, top - 6,
               description_width, 34, size=8.5, html=True)
    description_limit = 570 if fields.get('catatan') else 543
    if top < description_limit:
        raise ValueError('Uraian periode, proyek, atau SPB/PO terlalu panjang untuk E - Invoice ( WIJAYA KARYA BETON ) satu halaman. Ringkas data sumber atau proyek lalu coba lagi.')

    compact = min(42 + columns_top - (height - 180), top - description_limit)
    body_bottom, words_bottom = 456 + compact, 404 + compact
    line(body_bottom)
    line(words_bottom)
    pdf.line(content_left, columns_top, content_left, body_bottom)
    pdf.line(amount_left, columns_top, amount_left, words_bottom)

    def amount(value, y, strong=False):
        number = money_formatter(value).removeprefix('Rp ')
        text('Rp', amount_left + 7, y, 18, 16, size=8.8, strong=strong)
        text(number, amount_left + 28, y, right - amount_left - 35, 16,
             size=8.8, alignment=TA_RIGHT, strong=strong)

    for y, label, key in ((527, 'HARGA JUAL', 'harga_jual'), (506, 'DPP', 'dpp'),
                          (485, 'PPN 12%', 'ppn')):
        text(label, description_x, y + compact, description_width, 16, size=8.8,
             alignment=TA_RIGHT, strong=True)
        amount(amounts[key], y + compact)
    if fields.get('catatan'):
        text('Catatan: ' + fields['catatan'], description_x, 560 + compact,
             description_width - 108, 29, size=7.5)

    text('Terbilang:', left + 10, body_bottom - 8, amount_left - left - 20,
         13, size=8.2, strong=True)
    text(amounts['terbilang'], left + 10,
         body_bottom - 24, amount_left - left - 20, 32, size=8.2, strong=True)
    amount(amounts['nilai_piutang'], body_bottom - 24, strong=True)

    # Payment details remain blank until supplied by the user.
    pdf.saveState()
    pdf.translate(0, compact)
    words_bottom -= compact
    box_x, box_width = left + 10, body_width * .58 - 20
    due_top, due_bottom = words_bottom - 9, words_bottom - 36
    due_width = 157
    pdf.rect(box_x, due_bottom, due_width, due_top - due_bottom, fill=0, stroke=1)
    due_date = date_formatter(fields['tanggal_jatuh_tempo']) if fields.get('tanggal_jatuh_tempo') else '-'
    pdf.line(box_x, due_top - 13, box_x + due_width, due_top - 13)
    text('Jatuh Tempo Pembayaran', box_x + 7, due_top - 2,
         due_width - 14, 11, size=7, strong=True, alignment=TA_CENTER)
    text(due_date, box_x + 7, due_top - 15,
         due_width - 14, 11, size=7, strong=True, alignment=TA_CENTER)
    bank_top, bank_bottom = due_bottom - 8, 287
    payment_lines = (fields.get('rekening_pembayaran') or 'Rekening pembayaran:\n-').splitlines()
    if not payment_lines[0].lower().startswith('rekening'):
        payment_lines.insert(0, 'Rekening pembayaran:')
    payment_html = '<br/>'.join(escape(line) if line.startswith('-') else
                               '<b>' + escape(line) + '</b>' for line in payment_lines)
    bank_text_bottom = text(payment_html, box_x, bank_top - 6, box_width,
                            bank_top - bank_bottom - 12, size=7.8, html=True)
    attention_top = bank_text_bottom - 8
    footer_shift = attention_top - (bank_bottom - 8)
    attention_bottom = 193 + footer_shift
    pdf.rect(box_x, attention_bottom, box_width, attention_top - attention_bottom,
             fill=0, stroke=1)
    text('<font color="#d00000">CATATAN</font>', box_x + 7, attention_top - 6,
         box_width - 14, 14, size=8, strong=True, html=True)
    text('Pembayaran dianggap lunas apabila pembayaran sudah masuk ke rekening tersebut '
         'di atas. Batas waktu verifikasi dokumen tagihan adalah maksimal 15 (lima belas) '
         'hari kalender sejak tanggal invoice. Apabila dalam jangka waktu tersebut tidak '
         'ada konfirmasi atau keberatan tertulis, maka tagihan dianggap telah sesuai dan '
         'bersifat final.',
         box_x + 7, attention_top - 23, box_width - 14,
         attention_top - attention_bottom - 29, size=7.5)

    signature_x, signature_width = box_x + box_width + 14, right - box_x - box_width - 24
    location = (fields.get('tempat_surat') + ', ') if fields.get('tempat_surat') else ''
    signature_top = text(location + date_formatter(fields['tanggal_surat']), signature_x,
                         words_bottom - 16, signature_width, 35, size=8.2, alignment=TA_CENTER)
    signature_top = text('PT Semen Indonesia (Persero) Tbk', signature_x, signature_top - 8,
                         signature_width, 26, size=8.1, alignment=TA_CENTER)
    signature_bottom = text(fields['jabatan_pengirim'], signature_x, signature_top - 5,
                            signature_width, 40, size=8.1, alignment=TA_CENTER, strong=True)
    if signature_bottom < 180:
        raise ValueError('Tempat atau jabatan penandatangan terlalu panjang untuk area tanda tangan E - Invoice ( WIJAYA KARYA BETON ). Ringkas isian lalu coba lagi.')
    logo_width = 68
    logo_top = min(291 + footer_shift, signature_bottom - 5)
    pdf.saveState()
    pdf.setFillAlpha(.32)
    draw_letterhead_logo(pdf, signature_x + (signature_width - logo_width) / 2,
                         logo_top, width=logo_width)
    pdf.restoreState()
    name_bottom = text(fields['pengirim'], signature_x, logo_top - 46,
                       signature_width, 39, size=8.5, alignment=TA_CENTER, strong=True)
    text('SOLDTO: ' + source['soldto'], left + 10, attention_bottom - 2, body_width - 20,
         13, size=8.2, strong=True)
    pdf.restoreState()
    outer_bottom = min(attention_bottom - 19, name_bottom - 6) + compact
    pdf.rect(left, outer_bottom, body_width, outer_top - outer_bottom, fill=0, stroke=1)
    pdf.save()
    buffer.seek(0)
    return buffer
