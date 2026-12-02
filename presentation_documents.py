"""Presentation documents using the same resolved company and employee data."""
import io
from xml.sax.saxutils import escape

from document_branding import draw_letterhead_logo, draw_letterhead_footer
from document_periods import format_document_period
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import (LongTable, Paragraph, SimpleDocTemplate, Spacer,
                               TableStyle)


TITLES = {
    'dokumen_presentasi_skbdn': 'DOKUMEN PRESENTASI SKBDN',
    'dokumen_presentasi_bank': 'DOKUMEN PRESENTASI BANK',
}


def create_presentation_pdf(state, *, logo, fonts, date_formatter, money_formatter):
    """Render editable presentation details with live master records, across A4 pages."""
    kind, fields = state['kind'], state['fields']
    title = TITLES[kind]
    normal, bold = fonts
    width, height = A4
    margin = 40
    content_width = width - margin * 2
    buffer = io.BytesIO()
    document = SimpleDocTemplate(
        buffer, pagesize=A4, leftMargin=margin, rightMargin=margin,
        topMargin=90, bottomMargin=64, title=title,
        author='PT Semen Indonesia (Persero) Tbk',
    )
    styles = {
        'body': ParagraphStyle('PresentationBody', fontName=normal, fontSize=9,
                               leading=13, spaceAfter=8, splitLongWords=True),
        'small': ParagraphStyle('PresentationSmall', fontName=normal, fontSize=8.5,
                                leading=12, spaceAfter=0, splitLongWords=True),
        'title': ParagraphStyle('PresentationTitle', fontName=bold, fontSize=15,
                                leading=20, spaceAfter=16, alignment=TA_CENTER),
        'section': ParagraphStyle('PresentationSection', fontName=bold, fontSize=10,
                                  leading=14, spaceBefore=14, spaceAfter=7,
                                  keepWithNext=True),
    }

    def text(value):
        return escape(str(value or '—')).replace('\n', '<br/>')

    def paragraph(value, style='body'):
        return Paragraph(text(value), styles[style])

    def references(rows):
        table = LongTable(
            [[paragraph(label, 'small'), paragraph(value, 'small')]
             for label, value in rows],
            colWidths=[145, content_width - 145], hAlign='LEFT',
            splitByRow=1, splitInRow=1,
        )
        table.setStyle(TableStyle([
            ('VALIGN', (0, 0), (-1, -1), 'TOP'),
            ('LEFTPADDING', (0, 0), (-1, -1), 8),
            ('RIGHTPADDING', (0, 0), (-1, -1), 8),
            ('TOPPADDING', (0, 0), (-1, -1), 5),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 5),
            ('ROWBACKGROUNDS', (0, 0), (-1, -1),
             [colors.HexColor('#f0f5f2'), colors.white]),
        ]))
        return table

    def page_brand(pdf, _document):
        draw_letterhead_logo(pdf, margin, height - 18, width=72)
        draw_letterhead_footer(pdf, f'Halaman {pdf.getPageNumber()}', fonts)

    story = [paragraph(title, 'title')]
    rows = [('Nomor dokumen', fields['nomor_surat']),
            ('Tanggal', date_formatter(fields['tanggal_surat'])),
            ('Perihal', fields.get('perihal'))]
    if fields.get('nomor_kontrak'):
        rows.append(('Nomor kontrak', fields['nomor_kontrak']))
    if fields.get('periode'):
        rows.append(('Periode', fields['periode']))
    if kind == 'dokumen_presentasi_skbdn':
        rows.append(('Nomor SKBDN', fields.get('nomor_skbdn')))
    story += [references(rows), paragraph('Bank tujuan', 'section'), references([
        ('Nama bank', fields.get('nama_bank')),
        ('Alamat bank', fields.get('alamat_bank')),
    ]), paragraph('Perusahaan dan proyek', 'section'), references([
        ('Nama perusahaan', fields['penerima']),
        ('Alamat perusahaan', fields.get('alamat')),
        ('Nama proyek', fields.get('nama_proyek')),
        ('Alamat proyek', fields.get('alamat_proyek')),
        ('Kontak penerima', fields.get('kontak_penerima')),
    ])]
    invoice = state.get('selected_invoice')
    if invoice:
        story += [paragraph('Referensi tagihan', 'section'), references([
            ('Nomor invoice', invoice.get('invoice')),
            ('Nomor SPB / PO', invoice.get('spb')),
            ('SOLDTO', invoice.get('soldto')),
            ('Nomor Faktur Pajak', invoice.get('faktur_pajak')),
            ('Periode', fields.get('periode') or format_document_period(invoice.get('bulan_release', ''))),
        ])]
    if fields.get('catatan'):
        story += [paragraph('Rincian dokumen', 'section'), paragraph(fields['catatan'])]
    if fields.get('alamat_perusahaan'):
        story += [paragraph('Alamat pengirim', 'section'), paragraph(fields['alamat_perusahaan'])]
    story += [paragraph('Penandatangan', 'section'),
              paragraph('PT Semen Indonesia (Persero) Tbk'),
              Spacer(1, 28), paragraph(fields['pengirim']),
              paragraph(fields['jabatan_pengirim'])]
    if fields.get('kontak_konfirmasi'):
        story.append(paragraph(fields['kontak_konfirmasi']))
    if fields.get('nama_penerima') or fields.get('jabatan_penerima'):
        story += [paragraph('Penandatangan penerima', 'section'),
                  paragraph(fields['penerima']), Spacer(1, 28),
                  paragraph(fields.get('nama_penerima')),
                  paragraph(fields.get('jabatan_penerima'))]
    document.build(story, onFirstPage=page_brand, onLaterPages=page_brand)
    buffer.seek(0)
    return buffer
