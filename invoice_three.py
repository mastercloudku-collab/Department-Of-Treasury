"""Clean A4 tabular invoice, with no seal, duty stamp or signature artwork."""
import io
import re
from decimal import Decimal
from xml.sax.saxutils import escape

from document_branding import draw_letterhead_logo
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfgen import canvas
from reportlab.platypus import Paragraph, Table, TableStyle


def create_invoice_three(state, fonts, date_formatter, money_formatter):
    fields, source = state['fields'], state['selected_invoice']
    amounts = source['amount_options'][fields.get('pembulatan_nominal', '')]
    normal, bold = fonts
    width, height = A4
    left, right = 42, width - 42
    span = right - left
    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=A4)
    pdf.setTitle('E - INVOICE (KARYA LOGISTIK NUSANTARA) - ' + source['invoice'])
    pdf.setAuthor('PT Semen Indonesia (Persero) Tbk')
    pdf.setLineWidth(.7)

    def paragraph(value, strong=False, align=TA_LEFT, size=8):
        return Paragraph(escape(str(value or '-')).replace('\n', '<br/>'), ParagraphStyle(
            'InvoiceThree', fontName=bold if strong else normal, fontSize=size,
            leading=size * 1.3, alignment=align, textColor=colors.black))

    def text(value, x, top, available, *, strong=False, align=TA_LEFT, size=8, maximum=70):
        block = paragraph(value, strong, align, size)
        _, block_height = block.wrap(available, height)
        if block_height > maximum:
            raise ValueError('Isian E - INVOICE (KARYA LOGISTIK NUSANTARA) terlalu panjang untuk satu halaman A4. Ringkas alamat, proyek, atau catatan.')
        block.drawOn(pdf, x, height - top - block_height)
        return top + block_height

    draw_letterhead_logo(pdf, left + 4, height - 30, width=66)
    pdf.setFillColor(colors.HexColor('#b4c8e7'))
    pdf.rect(right - 190, height - 76, 190, 32, fill=1, stroke=0)
    text('INVOICE', right - 190, 49, 190, strong=True, align=TA_CENTER, size=17)
    pdf.setStrokeColor(colors.black)
    pdf.line(left, height - 77, right, height - 77)
    top = text('No Invoice: ' + source['invoice'], left + span * .48, 85, span * .52, size=7)
    top = text('Tanggal Faktur Pajak: ' + date_formatter(fields['tanggal_surat']), left + span * .48, top + 2, span * .52, size=7)
    top = text('Kepada Yth.', left, top + 14, span, strong=True)
    recipient_details = Table([
        [paragraph('Nama', True), paragraph(':', True), paragraph(fields['penerima'], True)],
        [paragraph('Alamat'), paragraph(':'), paragraph(fields.get('alamat') or '-')],
    ], colWidths=[54, 8, span - 62], hAlign='LEFT')
    recipient_details.setStyle(TableStyle([
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('LEFTPADDING', (0, 0), (-1, -1), 0), ('RIGHTPADDING', (0, 0), (-1, -1), 0),
        ('TOPPADDING', (0, 0), (-1, -1), 0), ('BOTTOMPADDING', (0, 0), (-1, -1), 2),
    ]))
    _, recipient_height = recipient_details.wrap(span, height)
    recipient_details.drawOn(pdf, left, height - top - 3 - recipient_height)
    top += recipient_height + 18
    number = lambda key: money_formatter(amounts[key])

    def money_cell(value, cell_width, *, strong=False, size=7):
        amount = re.sub(r'^Rp\s*', '', str(value), count=1)
        rp_width = 14
        cell = Table([[paragraph('Rp', strong, size=size),
                       paragraph(amount, strong, TA_RIGHT, size)]],
                     colWidths=[rp_width, max(8, cell_width - 10 - rp_width)], hAlign='LEFT')
        cell.setStyle(TableStyle([
            ('VALIGN', (0, 0), (-1, -1), 'TOP'),
            ('LEFTPADDING', (0, 0), (-1, -1), 0), ('RIGHTPADDING', (0, 0), (-1, -1), 0),
            ('TOPPADDING', (0, 0), (-1, -1), 0), ('BOTTOMPADDING', (0, 0), (-1, -1), 0),
        ]))
        return cell

    whole, _, fraction = format(Decimal(source['harga_per_ton']), ',f').partition('.')
    unit_price = whole.replace(',', '.') + ',' + fraction.ljust(2, '0')

    po_labels = []
    for reference in source.get('po_references', []):
        po_number = str(reference.get('number') or '').strip()
        if po_number:
            po_date = reference.get('date')
            po_labels.append(po_number + (' tgl ' + date_formatter(po_date) if po_date else ''))
    if not po_labels:
        po_labels = list(dict.fromkeys(
            value.strip() for value in re.split(r'[,;\r\n]+', str(source.get('spb') or ''))
            if value.strip()
        ))
    po_lines = '\n'.join(dict.fromkeys(po_labels))
    reference_block = Table([
        [paragraph('PO', True, size=7), paragraph(':', True, size=7), paragraph(po_lines, size=7)],
        [paragraph('BAP', True, size=7), paragraph(':', True, size=7),
         paragraph(source.get('nomor_bap') or '-', size=7)],
        [paragraph('BAOP', True, size=7), paragraph(':', True, size=7),
         paragraph(source.get('nomor_baop') or '-', size=7)],
    ], colWidths=[30, 8, span - 48], hAlign='LEFT')
    reference_block.setStyle(TableStyle([
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('LEFTPADDING', (0, 0), (-1, -1), 0), ('RIGHTPADDING', (0, 0), (-1, -1), 0),
        ('TOPPADDING', (0, 0), (-1, -1), 0), ('BOTTOMPADDING', (0, 0), (-1, -1), 2),
    ]))
    terbilang_block = [
        paragraph('Terbilang:', True, size=7),
        paragraph(amounts['terbilang'], size=7),
    ]
    invoice_references = []
    for reference in re.split(r'[,;\r\n]+', str(source.get('no_referensi') or source['invoice'])):
        reference = reference.strip()
        if reference:
            invoice_references.append(reference)
    specifications = [line.strip() for line in str(source.get('spesifikasi') or '').splitlines()
                      if line.strip().upper() != 'TYPE 1']
    description = '\n'.join(filter(None, (source.get('jenis_material'), '\n'.join(specifications),
        'Referensi invoice:', '\n'.join(invoice_references))))
    rows = [
        [paragraph(label, True, TA_CENTER, 7) for label in ('NO', 'DESKRIPSI', 'JUMLAH', 'SATUAN', 'HARGA SATUAN', 'TOTAL')],
        [paragraph('Pembayaran ' + (fields.get('nama_proyek') or fields['penerima']) + ' periode ' + fields['periode'], True, size=7), '', '', '', '', ''],
        [paragraph('1', align=TA_CENTER), paragraph(description),
         paragraph(str(source['quantity']).replace('.', ','), align=TA_RIGHT), paragraph('Ton', align=TA_CENTER),
         money_cell(unit_price, span * .17), money_cell(number('harga_jual'), span * .20)],
        [reference_block, '', '', '', '', ''],
        [terbilang_block, '', '', '', paragraph('Harga Jual', size=7), money_cell(number('harga_jual'), span * .20, size=7)],
        ['', '', '', '', paragraph('DPP', size=7), money_cell(number('dpp'), span * .20, size=7)],
        ['', '', '', '', paragraph('PPN 12%', size=7), money_cell(number('ppn'), span * .20, size=7)],
        ['', '', '', '', paragraph('Total', True, size=7), money_cell(number('nilai_piutang'), span * .20, strong=True, size=7)],
    ]
    table = Table(rows, colWidths=[span * value for value in (.06, .35, .13, .09, .17, .20)])
    table.setStyle(TableStyle([
        ('GRID', (0, 0), (-1, -1), .6, colors.black), ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#b4c8e7')),
        ('SPAN', (0, 1), (-1, 1)), ('SPAN', (0, 3), (-1, 3)), ('SPAN', (0, 4), (3, 7)),
        ('VALIGN', (0, 0), (-1, -1), 'TOP'), ('LEFTPADDING', (0, 0), (-1, -1), 5),
        ('RIGHTPADDING', (0, 0), (-1, -1), 5), ('TOPPADDING', (0, 0), (-1, -1), 5),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 5),
    ]))
    _, table_height = table.wrap(span, height)
    if top + table_height > height - 260:
        raise ValueError('Rincian E - INVOICE (KARYA LOGISTIK NUSANTARA) terlalu panjang untuk satu halaman A4. Ringkas isian dokumen.')
    table.drawOn(pdf, left, height - top - table_height)
    top += table_height + 12
    note_width = span * .64
    note = ('Catatan :\nPembayaran dianggap lunas, apabila pembayaran sudah masuk ke '
            'Rekening No. :\n' + (fields.get('rekening_pembayaran') or '-'))
    if fields.get('catatan'):
        note += '\n' + fields['catatan']
    note_bottom = text(note, left + 6, top + 6, note_width - 12, size=7, maximum=85)
    pdf.rect(left, height - note_bottom - 6, note_width, note_bottom - top + 6, fill=0, stroke=1)
    due_top = note_bottom + 16
    due_width = span * .42
    pdf.rect(left, height - due_top - 28, due_width, 28, fill=0, stroke=1)
    pdf.line(left, height - due_top - 14, left + due_width, height - due_top - 14)
    text('Jatuh Tempo Pembayaran', left, due_top + 2, due_width, strong=True, align=TA_CENTER, size=7)
    text(date_formatter(fields['tanggal_jatuh_tempo']) if fields['tanggal_jatuh_tempo'] else '-', left, due_top + 16, due_width, strong=True, align=TA_CENTER, size=7)
    sign_x, sign_width = right - span * .46, span * .46
    sign_top = due_top + 48
    location = ', '.join(filter(None, (fields.get('tempat_surat'), date_formatter(fields['tanggal_surat']))))
    sign_top = text(location, sign_x, sign_top, sign_width, align=TA_CENTER, size=7)
    sign_top = text('PT. Semen Indonesia (Persero) Tbk.', sign_x, sign_top + 3, sign_width, strong=True, align=TA_CENTER, size=7)
    # Keep a blank signing area; only the typed name and job title appear below it.
    sign_top = text(fields['pengirim'], sign_x, sign_top + 42, sign_width, strong=True, align=TA_CENTER, size=8)
    sign_bottom = text(fields['jabatan_pengirim'], sign_x, sign_top + 3, sign_width, align=TA_CENTER, size=7)
    if sign_bottom > height - 28:
        raise ValueError('Isian E - INVOICE (KARYA LOGISTIK NUSANTARA) terlalu panjang untuk satu halaman A4. Ringkas catatan atau penandatangan.')
    pdf.save()
    buffer.seek(0)
    return buffer
