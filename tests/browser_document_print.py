"""Verify browser print and downloaded documents use A4 without a paper override."""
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
from billing_documents import KINDS, PRESENTATION_KINDS


def check_a4(content, kind, *, browser=False):
    reader = PdfReader(io.BytesIO(content))
    assert reader.pages, kind
    tolerance = 1 if browser else .01
    for number, page in enumerate(reader.pages, 1):
        width, height = float(page.mediabox.width), float(page.mediabox.height)
        assert abs(width - 595.276) < tolerance, (kind, number, width, height)
        assert abs(height - 841.890) < tolerance, (kind, number, width, height)
        assert page.extract_text().strip(), (kind, number, 'Blank page')
    return reader


def run(artifacts=None):
    if artifacts:
        artifacts.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as temporary:
        app = create_app({'TESTING': True, 'AUTH_REQUIRED': False,
                          'SECRET_KEY': 'browser-document-print',
                          'DATABASE': str(Path(temporary) / 'document-print.sqlite3')})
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

        save_rows('/po-direct-selling', [{'id': None, 'values': {
            'soldto': '30350', 'nomor_spb_po': 'PO-PRINT-A4-001',
            'volume_po': '1000', 'harga_satuan': '750000',
            'jenis_material': 'SEMEN CURAH', 'spesifikasi': 'TYPE 1',
        }}])
        invoice = save_rows('/invoices', [{'id': None, 'values': {
            'nomor_surat_npo': 'NPO-PRINT-A4-001', 'invoice': 'INV-PRINT-A4-001',
            'soldto': '30350', 'spb': 'PO-PRINT-A4-001', 'quantity': '70',
            'bulan_release': 'Okt-26', 'faktur_pajak': '04002600275162045',
        }}])[0]
        for kind in (*KINDS, *PRESENTATION_KINDS):
            state = setup.get('/billing-documents/data', query_string={'kind': kind}).json
            fields = {**state['fields'], 'selected_invoice_id': str(invoice['id']),
                      'nomor_surat': 'DOC-PRINT-A4-001', 'tanggal_surat': '2026-10-21',
                      'penerima': 'PT PRINT RECIPIENT', 'alamat': 'Jalan Uji Cetak 10, Jakarta',
                      'pengirim': 'PRINT SENDER END', 'jabatan_pengirim': 'Kepala Treasury',
                      'kontak_konfirmasi': 'Unit Treasury – PT SIG\nu.p. PETUGAS PRINT (HP: 081234)',
                      'kontak_penerima': 'Budi - Kepala Keuangan - PT PRINT RECIPIENT',
                      'nama_penerima': 'PRINT RECEIVER END', 'jabatan_penerima': 'Kepala Keuangan',
                      'nama_proyek': 'PROYEK CETAK A4', 'tempat_surat': 'GRESIK',
                      'catatan': 'PRINT NOTES END', 'uraian_bap': 'PRINT BAP DETAILS',
                      'nama_bank': 'BANK PRINT A4', 'alamat_bank': 'Jalan Bank 10, Jakarta'}
            response = setup.post('/billing-documents/save', data={
                'csrf': csrf, 'kind': kind, 'revision': state['revision'],
                'fields': json.dumps(fields),
            })
            assert response.status_code == 200, response.get_data(as_text=True)
        original_invoices = setup.get('/invoices/data').json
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
                    for kind in (*KINDS, *PRESENTATION_KINDS):
                        page.goto(base + '/?page=' + kind)
                        expect(page.locator('#billing-document-pdf')).to_be_enabled()
                        expect(page.locator('#billing-document-preview')).to_contain_text('PRINT SENDER END')
                        page.emulate_media(media='print')
                        printed = page.pdf(prefer_css_page_size=True, print_background=True)
                        reader = check_a4(printed, kind + ' browser', browser=True)
                        text = ' '.join(' '.join(item.extract_text().split()) for item in reader.pages)
                        assert 'Simpan draf' not in text, (kind, 'Editor printed')
                        assert 'PRINT SENDER END' in text, (kind, 'Signer missing')
                        assert 'PRINT NOTES END' in text, (kind, 'Final note missing')
                        assert 'PRINT SENDER END' in reader.pages[-1].extract_text(), (kind, 'Extra trailing page')
                        if kind == 'surat_pengantar':
                            assert len(reader.pages) == 2, ('Browser cover page count', len(reader.pages))
                            assert 'Batas Waktu Konfirmasi' in reader.pages[1].extract_text()
                        page.emulate_media(media='screen')
                        with page.expect_download() as pending:
                            page.locator('#billing-document-pdf').click()
                        destination = Path(temporary) / (kind + '.pdf')
                        pending.value.save_as(destination)
                        generated = destination.read_bytes()
                        generated_reader = check_a4(generated, kind + ' generated')
                        if kind == 'surat_pengantar':
                            assert len(generated_reader.pages) == 2
                        if kind == 'e_invoice_1':
                            assert len(generated_reader.pages) == 1
                        if artifacts:
                            (artifacts / (kind + '-browser-print.pdf')).write_bytes(printed)
                            (artifacts / (kind + '-download.pdf')).write_bytes(generated)
                        print(f'{kind}: browser {len(reader.pages)} and download '
                              f'{len(generated_reader.pages)} pages, all A4 portrait: OK', flush=True)
                    page.goto(base + '/?page=reports')
                    page.emulate_media(media='print')
                    report = page.pdf(prefer_css_page_size=True, print_background=True)
                    check_a4(report, 'Financial report browser', browser=True)
                    if artifacts:
                        (artifacts / 'financial-report-browser-print.pdf').write_bytes(report)
                    assert setup.get('/invoices/data').json == original_invoices
                    assert not errors, errors
                    print('Financial report defaults to A4; source data unchanged; no JavaScript errors: OK', flush=True)
                finally:
                    browser.close()
        finally:
            server.close()
            thread.join(timeout=5)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--artifacts', type=Path)
    run(parser.parse_args().artifacts)
