"""Check the supplied SIG letterhead and cover reference in Edge and PDF.

All writes use an isolated temporary SQLite database. Run with
``.venv/Scripts/python.exe tests/browser_letterhead.py --screenshot
.test-artifacts/surat-pengantar-reference.png``.
"""
import argparse
import base64
import io
import json
import sys
import tempfile
import threading
from pathlib import Path

from playwright.sync_api import expect, sync_playwright
from pypdf import PdfReader
from waitress import create_server

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import create_app


KINDS = ('surat_pengantar', 'e_invoice_1', 'e_invoice_2', 'bap', 'bastb',
         'lampiran_bastb', 'dokumen_presentasi_skbdn', 'dokumen_presentasi_bank')
PROJECT = 'PROYEK CHANDRA ASRI (CILEGON)'
PO_NUMBER = 'PO-LETTERHEAD-30520'
WORDS = 'Enam Puluh Satu Juta Sembilan Ratus Dua Belas Ribu Seratus Sembilan Puluh Tiga Rupiah'
FOOTER_VALUES = ('PT Semen Indonesia (Persero) Tbk.', 'South Quarter Tower A Lt. 19-20',
                 'Jl. RA Kartini Kav. 8', 'Jakarta Selatan 12430, Indonesia.',
                 '+62 21 5261174-5', '+62 21 5261176', 'www.sig.id')


def run(screenshot=None):
    artifacts = screenshot.parent if screenshot else None
    if artifacts:
        artifacts.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as temporary:
        app = create_app({'DATABASE': str(Path(temporary) / 'letterhead.sqlite3'),
                          'SECRET_KEY': 'letterhead-browser-test',
                          'AUTH_REQUIRED': False, 'TESTING': True})
        setup = app.test_client()
        setup.get('/')
        with setup.session_transaction() as session:
            csrf = session['csrf']

        def save_rows(endpoint, rows):
            response = setup.post(endpoint + '/save', data={
                'csrf': csrf, 'revision': setup.get(endpoint + '/data').json['revision'],
                'rows': json.dumps(rows),
            })
            assert response.status_code == 200, response.get_data(as_text=True)
            return response.json['rows']

        company = {'group': 'CHANDRA ASRI', 'nama_customer': 'PT CHANDRA ASRI PACIFIC TBK',
                   'alamat': 'Cilegon, Banten', 'nama_project': PROJECT,
                   'alamat_project': 'Cilegon, Banten', 'status_project': 'Aktif'}
        company_row = save_rows('/company-directory/perusahaan', [
            {'id': None, 'values': company}])[0]
        sender_row = save_rows('/company-directory/karyawan', [{'id': None, 'values': {
            'group': 'SEMEN INDONESIA', 'nama_customer': 'PT SEMEN INDONESIA',
            'alamat': 'South Quarter Tower A, Jakarta Selatan', 'nama': 'Audi Reza R.',
            'no_pegawai': '123445', 'jabatan': 'SM of Commercial Finance 2',
            'no_tlf': '081234567890', 'email': 'audi@example.test',
            'status_bekerja': 'Aktif', 'status_esign': 'Aktif',
        }}])[0]
        save_rows('/po-direct-selling', [{'id': None, 'values': {
            'soldto': '30520', 'nomor_spb_po': PO_NUMBER, 'volume_po': '100',
            'harga_satuan': '557767.504504', 'jenis_material': 'SEMEN CURAH',
        }}])
        invoice_row = save_rows('/invoices', [{'id': None, 'values': {
            'nomor_surat_npo': 'NPO-LETTERHEAD-001', 'invoice': 'INV-LETTERHEAD-001',
            'spb': PO_NUMBER, 'soldto': '30520', 'quantity': '100',
            'bulan_release': 'Oktober 2026', 'faktur_pajak': '04002600275162045',
        }}])[0]
        invoice_before = setup.get('/invoices/data').json
        server = create_server(app, host='127.0.0.1', port=0)
        thread = threading.Thread(target=server.run, daemon=True)
        thread.start()
        base = f'http://127.0.0.1:{server.effective_port}'
        try:
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(channel='msedge', headless=True)
                try:
                    page = browser.new_page(viewport={'width': 1440, 'height': 1000})
                    errors = []
                    page.on('pageerror', lambda error: errors.append(str(error)))

                    def field(name):
                        return page.locator(f'#billing-document-form [name="{name}"]')

                    def save():
                        with page.expect_response(lambda response:
                                                  response.url.endswith('/billing-documents/save')
                                                  and response.request.method == 'POST') as pending:
                            page.locator('#billing-document-save').click()
                        assert pending.value.status == 200, pending.value.text()

                    def download_pdf(kind):
                        with page.expect_download() as pending:
                            page.locator('#billing-document-pdf').click()
                        destination = Path(temporary) / f'{kind}.pdf'
                        pending.value.save_as(destination)
                        content = destination.read_bytes()
                        reader = PdfReader(io.BytesIO(content))
                        assert reader.pages
                        for index, pdf_page in enumerate(reader.pages):
                            text = ' '.join(pdf_page.extract_text().split())
                            for value in (() if kind in ('e_invoice_1', 'e_invoice_2') else FOOTER_VALUES):
                                assert value in text, (kind, index, value)
                        return content, ' '.join(' '.join(p.extract_text().split()) for p in reader.pages)

                    def render_pdf_reference(content):
                        rendered = browser.new_page(viewport={'width': 900, 'height': 1200})
                        try:
                            rendered.goto(base + '/')
                            rendered.evaluate('''async data => {
                              const pdfjs = await import('/static/vendor/pdfjs/pdf.mjs');
                              pdfjs.GlobalWorkerOptions.workerSrc = '/static/vendor/pdfjs/pdf.worker.mjs';
                              const documentPdf = await pdfjs.getDocument({
                                data: Uint8Array.from(atob(data), character => character.charCodeAt(0)),
                                standardFontDataUrl: '/static/vendor/pdfjs/standard_fonts/',
                                wasmUrl: '/static/vendor/pdfjs/wasm/',
                              }).promise;
                              const pdfPage = await documentPdf.getPage(1);
                              const viewport = pdfPage.getViewport({scale: 794 / pdfPage.getViewport({scale: 1}).width});
                              const canvas = document.createElement('canvas');
                              canvas.id = 'letterhead-pdf-reference';
                              canvas.width = Math.ceil(viewport.width); canvas.height = Math.ceil(viewport.height);
                              document.body.replaceChildren(canvas); document.body.style.margin = '0';
                              await pdfPage.render({canvasContext: canvas.getContext('2d'), viewport}).promise;
                            }''', base64.b64encode(content).decode('ascii'))
                            rendered.locator('#letterhead-pdf-reference').screenshot(
                                path=str(artifacts / 'surat-pengantar-pdf-page1.png'))
                        finally:
                            rendered.close()

                    def assert_footer_layout(kind):
                        papers = page.locator('.billing-paper')
                        expect(page.locator('.billing-letter-footer')).to_have_count(papers.count())
                        for paper in papers.all():
                            footer = paper.locator('.billing-letter-footer')
                            for value in FOOTER_VALUES:
                                expect(footer).to_contain_text(value)
                            geometry = paper.evaluate('''paper => {
                              const footer = paper.querySelector('.billing-letter-footer');
                              const copy = footer.querySelector('.billing-letter-footer-copy');
                              const text = copy.lastElementChild;
                              const bars = [...footer.querySelectorAll('.billing-letter-stripe > i')]
                                .map(item => { const r = item.getBoundingClientRect();
                                  return {height: r.height, width: r.width, bottom: r.bottom}; });
                              const content = [...paper.children].filter(item => item !== footer)
                                .filter(item => item.getBoundingClientRect().height > 0);
                              return {overflow: text.scrollWidth - text.clientWidth, bars,
                                paperWidth: paper.getBoundingClientRect().width,
                                bodyBottom: Math.max(...content.map(item => item.getBoundingClientRect().bottom)),
                                footerTop: copy.getBoundingClientRect().top};
                            }''')
                            assert geometry['overflow'] <= 1, (kind, 'footer text overflow', geometry)
                            bars = geometry['bars']
                            assert len(bars) == 3 and bars[0]['height'] < bars[1]['height'] < bars[2]['height'], (kind, bars)
                            assert abs(sum(b['width'] for b in bars) - geometry['paperWidth']) <= 1, (kind, 'bars do not span paper', geometry)
                            assert max(b['bottom'] for b in bars) - min(b['bottom'] for b in bars) < 1, (kind, bars)
                            assert geometry['bodyBottom'] <= geometry['footerTop'] - 1, (kind, 'body overlaps footer', geometry)

                    for kind in KINDS:
                        page.goto(base + '/?page=' + kind)
                        expect(field('selected_company_id')).to_be_enabled()
                        field('selected_company_id').select_option(str(company_row['id']))
                        field('selected_sender_employee_id').select_option(str(sender_row['id']))
                        field('selected_invoice_id').select_option(str(invoice_row['id']))
                        field('tanggal_surat').fill('2026-10-20')
                        if not field('nomor_surat').evaluate('element => element.readOnly'):
                            field('nomor_surat').fill('DOC-LETTERHEAD-' + kind.upper())
                        if field('nama_bank').count():
                            field('nama_bank').fill('Bank Uji')
                            field('alamat_bank').fill('Jakarta')
                        if field('nomor_skbdn').count():
                            field('nomor_skbdn').fill('SKBDN-LETTERHEAD-001')
                        expect(field('nama_proyek')).to_have_value(PROJECT)
                        preview = page.locator('#billing-document-preview')
                        logo = preview.locator('img[alt="SIG"]').first
                        expect(logo).to_be_visible()
                        page.wait_for_function('''() => [...document.querySelectorAll('#billing-document-preview img')]
                          .every(image => image.complete && image.naturalWidth > 0)''')
                        colors = logo.evaluate('''image => {
                          const canvas = document.createElement('canvas'); canvas.width = 224; canvas.height = 144;
                          const ctx = canvas.getContext('2d'); ctx.drawImage(image, 0, 0, 224, 144);
                          const pixels = ctx.getImageData(0, 0, 224, 144).data;
                          let red = 0, black = 0;
                          for (let i = 0; i < pixels.length; i += 4) {
                            if (pixels[i+3] > 100 && pixels[i] > 160 && pixels[i+1] < 100 && pixels[i+2] < 100) red++;
                            if (pixels[i+3] > 100 && pixels[i] < 80 && pixels[i+1] < 80 && pixels[i+2] < 80) black++;
                          } return {red, black};
                        }''')
                        assert colors['red'] > 100 and colors['black'] > 500, (kind, colors)
                        if kind not in ('e_invoice_1', 'e_invoice_2'):
                            assert_footer_layout(kind)
                        if kind == 'surat_pengantar':
                            intro = ('Sejalan dengan komitmen transformasi digital dan optimalisasi proses administrasi di PT Semen Indonesia (Persero) Tbk, '
                                     'bersama ini kami sampaikan dokumen tagihan Pengadaan Semen '
                                     + PROJECT + ' ( Soldto: 30520) dengan rincian sebagai berikut:')
                            expect(preview.locator('.billing-cover-intro > span')).to_have_text(intro)
                            totals = preview.locator('.billing-letter-totals')
                            expect(totals.locator('dt')).to_have_text(['Periode', 'Nilai Tagihan', 'Keterangan'])
                            expect(totals).to_contain_text('Oktober 2026')
                            expect(totals).to_contain_text('Rp. 61.912.193,-')
                            expect(totals).to_contain_text(WORDS)
                            assert 'Quantity' not in totals.inner_text()
                            expect(totals.locator('strong')).to_have_text('PPN 12%.')
                            if screenshot:
                                paper = preview.locator('.billing-paper').first
                                paper.screenshot(path=str(screenshot))
                                paper.locator('.billing-letter-footer').screenshot(path=str(artifacts / 'surat-pengantar-footer.png'))
                        save()
                        content, text = download_pdf(kind)
                        if kind == 'surat_pengantar':
                            for value in (PROJECT, 'Soldto: 30520', 'Rp. 61.912.193,-', WORDS):
                                assert value in text, (kind, value)
                            assert len(PdfReader(io.BytesIO(content)).pages) == 2
                            if artifacts:
                                (artifacts / 'surat-pengantar-reference.pdf').write_bytes(content)
                                render_pdf_reference(content)
                        if kind == 'e_invoice_1':
                            assert len(PdfReader(io.BytesIO(content)).pages) == 1
                        page.set_viewport_size({'width': 390, 'height': 844})
                        page.wait_for_function('document.documentElement.scrollWidth <= innerWidth + 1')
                        expect(page.locator('#billing-document-pdf')).to_be_enabled()
                        page.set_viewport_size({'width': 1440, 'height': 1000})
                        print(f'{kind}: source logo, readable footer, stepped bars, PDF and mobile: OK', flush=True)

                    assert setup.get('/invoices/data').json == invoice_before
                    updated_company = {**company, 'nama_project': 'PROYEK TERBARU CILEGON'}
                    save_rows('/company-directory/perusahaan', [
                        {'id': company_row['id'], 'values': updated_company}])
                    updated_invoice = {**invoice_row['values'], 'quantity': '50',
                                       'bulan_release': 'November 2026', 'invoice': 'INV-LETTERHEAD-UPDATED'}
                    save_rows('/invoices', [{'id': invoice_row['id'], 'values': updated_invoice}])
                    page.goto(base + '/?page=surat_pengantar')
                    expect(field('nama_proyek')).to_have_value('PROYEK TERBARU CILEGON')
                    expect(field('periode')).to_have_value('November 2026')
                    expect(page.locator('.billing-cover-intro')).to_contain_text('PROYEK TERBARU CILEGON')
                    expect(page.locator('[data-cover-amount]')).to_have_text('Rp. 30.956.097,-')
                    _, text = download_pdf('surat_pengantar-updated')
                    for value in ('PROYEK TERBARU CILEGON', 'November 2026', 'INV-LETTERHEAD-UPDATED', 'Rp. 30.956.097,-'):
                        assert value in text, value
                    assert not errors, errors
                    print('Latest master project and invoice values remain synchronized in preview and PDF: OK', flush=True)
                finally:
                    browser.close()
        finally:
            server.close()
            thread.join(timeout=5)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--screenshot', type=Path)
    run(parser.parse_args().screenshot)
