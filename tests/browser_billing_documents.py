"""Exercise editing, persistence and source-backed PDFs for all six billing menus."""
import argparse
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


KINDS = ('surat_pengantar', 'e_invoice_1', 'e_invoice_2',
         'bap', 'bastb', 'lampiran_bastb')
PO_NUMBER = 'KU.08.02/WB-4B.0745/2025'


def run(screenshot=None):
    artifacts = screenshot.parent if screenshot else None
    if artifacts:
        artifacts.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as temporary:
        app = create_app({
            'DATABASE': str(Path(temporary) / 'billing-browser.sqlite3'),
            'SECRET_KEY': 'billing-browser-test', 'AUTH_REQUIRED': False,
            'TESTING': True,
        })
        setup = app.test_client()
        setup.get('/')
        with setup.session_transaction() as session:
            csrf = session['csrf']
        response = setup.post('/po-direct-selling/save', data={
            'csrf': csrf, 'revision': setup.get('/po-direct-selling/data').json['revision'],
            'rows': json.dumps([{'id': None, 'values': {
                'soldto': '30350', 'nomor_spb_po': PO_NUMBER, 'volume_po': '1000',
                'harga_satuan': '750000', 'jenis_material': 'SEMEN CURAH',
            }}]),
        })
        assert response.status_code == 200, response.data[:300]
        response = setup.post('/invoices/save', data={
            'csrf': csrf, 'revision': setup.get('/invoices/data').json['revision'],
            'rows': json.dumps([{'id': None, 'values': {
                'nomor_surat_npo': 'NPO-BROWSER-001',
                'invoice': 'INV-BROWSER-001', 'spb': PO_NUMBER, 'soldto': '30350',
                'quantity': '70', 'bulan_release': 'Okt-26',
                'faktur_pajak': '04002600275162045',
            }}]),
        })
        assert response.status_code == 200, response.data[:300]
        invoice_id = str(response.json['rows'][0]['id'])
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
                    navigation = page.get_by_role('navigation', name='Navigasi utama')
                    errors = []
                    page.on('pageerror', lambda error: errors.append(str(error)))

                    def field(name):
                        return page.locator(f'#billing-document-form [name="{name}"]')

                    def save():
                        with page.expect_response(lambda response:
                                                  response.url.endswith('/billing-documents/save')
                                                  and response.request.method == 'POST') as pending:
                            page.locator('#billing-document-save').click()
                        response = pending.value
                        assert response.status == 200, response.text()
                        return response.json()

                    page.goto(base + '/?page=dokumen_tagihan')
                    page.locator('#sidebar-toggle').click()
                    for kind in KINDS:
                        sidebar_link = navigation.locator(f'a[href*="page={kind}"]')
                        expect(sidebar_link).to_have_count(1)
                        sidebar_link.click()
                        expect(page.locator('#billing-document-workspace')).to_have_attribute('data-kind', kind)
                        expect(navigation.locator('a[aria-current="page"]')).to_have_count(1)
                        expect(navigation.locator('a[aria-current="page"]')).to_have_attribute('href',
                                                                                              sidebar_link.get_attribute('href'))
                        expect(page.locator('.documents-nav')).to_have_attribute('open', '')
                        expect(page.locator('.invoice-nav')).to_have_attribute('open', '')
                    print('Six unique billing submenus open the correct page and active parents: OK')

                    page.goto(base + '/?page=bap')
                    field('nomor_surat').fill('BAP-DRAFT-001')
                    field('catatan').fill('Draf BAP tersimpan mandiri.')
                    save()
                    page.reload()
                    expect(field('nomor_surat')).to_have_value('BAP-DRAFT-001')
                    expect(page.locator('#billing-document-pdf')).to_have_count(1)
                    print('Document drafts save and reload independently: OK')

                    navigation.locator('a[href*="page=surat_pengantar"]').click()
                    expect(field('penerima')).not_to_be_visible()
                    page.locator('#billing-document-details').click()
                    expect(page.locator('#billing-document-details')).to_have_attribute('aria-expanded', 'true')
                    expect(field('penerima')).to_be_visible()
                    expect(field('nomor_surat')).to_have_value('')
                    field('selected_invoice_id').select_option(invoice_id)
                    for name, value in (('nomor_surat', 'NPO-BROWSER-001'), ('periode', 'Oktober 2026')):
                        expect(field(name)).to_have_value(value)
                        assert field(name).evaluate('element => element.readOnly')
                    for name, value in {
                        'tanggal_surat': '2026-10-14',
                        'perihal': 'Penyampaian Tagihan Digital (E-Invoice)',
                        'penerima': 'PT. WIJAYA KARYA BETON',
                        'alamat': ('Mobile Concrete Service I, Jl. Surya Madya III, Kav I-34 '
                                   'Kawasan Industri Surya Cipta Karawang Timur 41363'),
                        'nama_proyek': 'PROYEK CHANDRA ASRI (CILEGON)',
                        'kontak_penerima': 'Bapak Penerima',
                        'pengirim': 'PENGIRIM BROWSER',
                        'jabatan_pengirim': 'SM of Commercial Finance 2',
                        'kontak_konfirmasi': 'Unit Finance 2, 081234567890',
                        'catatan': 'Lampiran browser telah diperiksa.',
                    }.items():
                        field(name).fill(value)
                    preview = page.locator('#billing-document-preview')
                    expect(preview.locator('.billing-paper')).to_have_count(2)
                    expect(preview).to_contain_text('NPO-BROWSER-001')
                    expect(preview).to_contain_text('PT. WIJAYA KARYA BETON')
                    expect(preview).to_contain_text('INV-BROWSER-001')
                    expect(preview).to_contain_text('58.275.000')
                    expect(preview).to_contain_text('Rp. 58.275.000,-')
                    expect(preview.locator('[data-cover-terbilang]')).to_have_text(
                        'Lima Puluh Delapan Juta Dua Ratus Tujuh Puluh Lima Ribu Rupiah')
                    expect(preview).to_contain_text('Batas Waktu Konfirmasi')
                    expect(preview.locator('[data-cover-project]')).to_have_text(
                        'PROYEK CHANDRA ASRI (CILEGON) - Periode Oktober 2026')
                    address_lines = preview.locator('[data-cover-address]').inner_text().splitlines()
                    assert address_lines == [
                        'Mobile Concrete Service I,',
                        'Jl. Surya Madya III, Kav I-34',
                        'Kawasan Industri Surya Cipta Karawang Timur 41363',
                    ], address_lines
                    for attachment in ('Sertifikat pendukung browser', 'Berita acara manual browser'):
                        page.locator('#billing-add-attachment').click()
                        rows = page.locator('#billing-cover-attachments [data-manual-attachment] input')
                        rows.nth(rows.count() - 1).fill(attachment)
                    expect(page.locator('#billing-cover-attachments [data-manual-attachment]')).to_have_count(2)
                    expect(page.locator('#billing-document-source')).to_contain_text(PO_NUMBER)
                    saved = save()
                    page.reload()
                    expect(field('selected_invoice_id')).to_have_value(invoice_id)
                    expect(field('nomor_surat')).to_have_value('NPO-BROWSER-001')
                    expect(field('pengirim')).to_have_value('PENGIRIM BROWSER')
                    expect(field('lampiran_tambahan')).to_have_value(
                        'Sertifikat pendukung browser\nBerita acara manual browser')
                    expect(page.locator('#billing-cover-attachments [data-manual-attachment]')).to_have_count(2)
                    print('Letter source, live preview, manual editing and persistence: OK')

                    # Treat entered text as plain text throughout the HTML preview.
                    markup = '<img src=x onerror="window.__billingUnsafe=1">'
                    field('catatan').fill(markup)
                    expect(preview).to_contain_text(markup)
                    assert page.evaluate('window.__billingUnsafe') is None
                    field('catatan').fill(saved['fields']['catatan'])
                    save()

                    with page.expect_download() as pending:
                        page.locator('#billing-document-pdf').click()
                    download_path = Path(temporary) / 'surat-pengantar.pdf'
                    pending.value.save_as(download_path)
                    reader = PdfReader(io.BytesIO(download_path.read_bytes()))
                    assert len(reader.pages) == 2
                    text = '\n'.join(pdf_page.extract_text() for pdf_page in reader.pages)
                    normalized_text = ' '.join(text.split())
                    for value in ('NPO-BROWSER-001', 'INV-BROWSER-001', 'PENGIRIM BROWSER',
                                  'PT. WIJAYA KARYA BETON', '58.275.000', 'Batas Waktu Konfirmasi',
                                  'Rp. 58.275.000,-',
                                  'Lima Puluh Delapan Juta Dua Ratus Tujuh Puluh Lima Ribu Rupiah',
                                  'PROYEK CHANDRA ASRI (CILEGON) - Periode Oktober 2026',
                                  'Sertifikat pendukung browser', 'Berita acara manual browser'):
                        assert value in normalized_text, value
                    assert 'PT. WIJAYA KARYA BETON (PROYEK CHANDRA ASRI' not in normalized_text
                    assert setup.get('/invoices/data').json == invoice_before
                    print('Downloaded letter has two pages and authoritative invoice values: OK')

                    if screenshot:
                        page.screenshot(path=str(screenshot), full_page=True)
                    page.set_viewport_size({'width': 390, 'height': 844})
                    page.locator('#billing-document-details').click()
                    page.wait_for_function('document.documentElement.scrollWidth <= innerWidth + 1')
                    expect(field('penerima')).to_be_visible()
                    page.set_viewport_size({'width': 1440, 'height': 1000})

                    titles = {
                        'e_invoice_1': 'INVOICE', 'e_invoice_2': 'KWITANSI',
                        'bap': 'BAP PENYELESAIAN PENYERAHAN',
                        'bastb': 'BERITA ACARA SERAH TERIMA BARANG',
                        'lampiran_bastb': 'LAMPIRAN BASTB',
                    }
                    for kind, title in titles.items():
                        navigation.locator(f'a[href*="page={kind}"]').click()
                        expect(page.locator('#billing-document-workspace')).to_have_attribute('data-kind', kind)
                        page.locator('#billing-document-details').click()
                        field('selected_invoice_id').select_option(invoice_id)
                        if kind in ('e_invoice_1', 'e_invoice_2'):
                            expect(field('nomor_surat')).to_have_value('INV-BROWSER-001')
                            expect(field('periode')).to_have_value('Oktober 2026')
                            for name in ('nomor_surat', 'periode'):
                                assert field(name).evaluate('element => element.readOnly')
                        values = {
                            'nomor_surat': f'DOC-BROWSER-{kind}', 'tanggal_surat': '2026-10-14',
                            'periode': 'Oktober 2026', 'penerima': 'PT PENERIMA BROWSER',
                            'alamat': 'Jalan Uji 10\nCilegon',
                            'pengirim': 'PENGIRIM BROWSER',
                            'jabatan_pengirim': 'SM of Commercial Finance 2',
                            'nomor_kontrak': 'KONTRAK-BROWSER-001',
                            'lokasi_serah_terima': 'Gudang Cilegon',
                            'tanggal_serah_terima': '2026-10-12',
                            'nama_penerima': 'PENERIMA BARANG BROWSER',
                            'jabatan_penerima': 'Kepala Gudang',
                            'judul_bap': 'BAP PENYELESAIAN PENYERAHAN',
                            'uraian_bap': 'Barang diperiksa di gudang.\nBarang sesuai kontrak.',
                            'catatan': f'Catatan terpisah {kind}.',
                            'nama_proyek': 'PROYEK PEMBANGUNAN BROWSER',
                            'rekening_pembayaran': 'Bank Uji\nNomor rekening: 1234567890',
                            'alamat_perusahaan': 'Jalan Perusahaan Uji 1\nJakarta',
                            'tempat_surat': 'Gresik',
                        }
                        applicable = {}
                        for name, value in values.items():
                            if field(name).count() and not field(name).evaluate('element => element.readOnly'):
                                field(name).fill(value)
                                applicable[name] = value
                        if kind in ('e_invoice_1', 'e_invoice_2'):
                            field('termin_pembayaran_hari').select_option('manual')
                            field('termin_pembayaran_hari_manual').fill('31')
                            expect(field('tanggal_jatuh_tempo')).to_have_value('2026-11-14')
                        preview = page.locator('#billing-document-preview')
                        expect(preview).to_contain_text(title)
                        expect(preview).to_contain_text('INV-BROWSER-001')
                        expect(preview).to_contain_text('58.275.000')
                        save()
                        page.reload()
                        expect(field('selected_invoice_id')).to_have_value(invoice_id)
                        if kind in ('e_invoice_1', 'e_invoice_2'):
                            expect(field('nomor_surat')).to_have_value('INV-BROWSER-001')
                            expect(field('periode')).to_have_value('Oktober 2026')
                        for name, value in applicable.items():
                            expect(field(name)).to_have_value(value)
                        with page.expect_download() as pending:
                            page.locator('#billing-document-pdf').click()
                        download_path = Path(temporary) / f'{kind}.pdf'
                        pending.value.save_as(download_path)
                        reader = PdfReader(io.BytesIO(download_path.read_bytes()))
                        assert reader.pages
                        if kind in ('e_invoice_1', 'lampiran_bastb'):
                            assert len(reader.pages) == 1, (kind, 'Ordinary document left signatures on another page')
                        text = ' '.join('\n'.join(pdf_page.extract_text() for pdf_page in reader.pages).split())
                        pdf_title = 'E-INVOICE 2' if kind == 'e_invoice_2' else title
                        for value in (pdf_title, 'INV-BROWSER-001', PO_NUMBER,
                                      'PT PENERIMA BROWSER', 'PENGIRIM BROWSER', '58.275.000'):
                            assert value in text, (kind, value)
                        for pdf_page in reader.pages:
                            assert abs(float(pdf_page.mediabox.width) - 595.276) < .01
                            assert abs(float(pdf_page.mediabox.height) - 841.890) < .01
                        assert setup.get('/invoices/data').json == invoice_before
                        if artifacts and kind in ('e_invoice_1', 'bastb', 'lampiran_bastb'):
                            (artifacts / f'{kind}.pdf').write_bytes(download_path.read_bytes())
                            page.screenshot(path=str(artifacts / f'{kind}.png'), full_page=True)
                        page.set_viewport_size({'width': 390, 'height': 844})
                        page.wait_for_function('document.documentElement.scrollWidth <= innerWidth + 1')
                        expect(page.locator('#billing-document-pdf')).to_be_enabled()
                        page.set_viewport_size({'width': 1440, 'height': 1000})
                        print(f'{kind}: live source preview, independent save/reload, A4 PDF and mobile layout: OK')

                    # Editing the actual source sheet updates all three document formats.
                    page.goto(base + '/?page=input_data_tagihan')
                    source_row = page.locator('#invoice-body tr[data-row]').first
                    for name, value in {
                        'nomor_surat_npo': 'NPO-BROWSER-UPDATED', 'invoice': 'INV-BROWSER-UPDATED',
                        'bulan_release': 'Nov-26', 'faktur_pajak': 'FAKTUR-BROWSER-UPDATED',
                        'quantity': '35',
                    }.items():
                        source_row.locator(f'input[data-field="{name}"]').fill(value)
                    with page.expect_response(lambda response: response.url.endswith('/invoices/save')
                                              and response.request.method == 'POST') as pending:
                        page.locator('#invoice-save').click()
                    assert pending.value.status == 200, pending.value.text()
                    source_after = setup.get('/invoices/data').json
                    for kind in ('surat_pengantar', 'e_invoice_1', 'e_invoice_2'):
                        page.goto(base + f'/?page={kind}')
                        number = 'NPO-BROWSER-UPDATED' if kind == 'surat_pengantar' else 'INV-BROWSER-UPDATED'
                        expect(field('nomor_surat')).to_have_value(number)
                        expect(field('periode')).to_have_value('November 2026')
                        preview = page.locator('#billing-document-preview')
                        expect(preview).to_contain_text(number)
                        expect(preview).to_contain_text('29.137.500')
                        with page.expect_download() as pending:
                            page.locator('#billing-document-pdf').click()
                        download_path = Path(temporary) / f'{kind}-updated.pdf'
                        pending.value.save_as(download_path)
                        reader = PdfReader(io.BytesIO(download_path.read_bytes()))
                        text = ' '.join('\n'.join(pdf_page.extract_text() for pdf_page in reader.pages).split())
                        for value in (number, 'INV-BROWSER-UPDATED', 'November 2026', '29.137.500'):
                            assert value in text, (kind, value)
                        assert 'INV-BROWSER-001' not in text
                        assert setup.get('/invoices/data').json == source_after
                    print('Edits in Input Data Tagihan update protected source numbers, period and PDF amounts in all three documents: OK')
                    assert not errors, errors
                    print('All document previews fit mobile without JavaScript errors: OK')
                finally:
                    browser.close()
        finally:
            server.close()
            thread.join(timeout=5)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--screenshot', type=Path)
    run(parser.parse_args().screenshot)
