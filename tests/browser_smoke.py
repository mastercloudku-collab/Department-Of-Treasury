"""UI smoke checks with installed Microsoft Edge; no browser downloads needed."""
import sqlite3
import sys
import tempfile
import threading
import io
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import create_app, today
from playwright.sync_api import expect, sync_playwright
from waitress import create_server
from openpyxl import Workbook, load_workbook


@patch('app.new_captcha_code', lambda: 'ACDEFG')
def run():
    with tempfile.TemporaryDirectory() as temporary:
        db_path = str(Path(temporary) / 'qa.sqlite3')
        app = create_app({'DATABASE': db_path, 'SECRET_KEY': 'browser-test-secret-key', 'TESTING': True,
                          'SETUP_TOKEN': ''})
        with closing(sqlite3.connect(db_path)) as db:
            with db:
                for kind, category, amount in [('income', 'Penjualan', 1000000000000),
                                                ('expense', 'Operasional', 2500000)]:
                    db.execute('INSERT INTO transactions(date,description,type,category,amount) VALUES(?,?,?,?,?)',
                               (today().isoformat(), 'Transaksi pengujian tampilan perangkat', kind, category, amount))
        server = create_server(app, host='127.0.0.1', port=0, threads=8)
        thread = threading.Thread(target=server.run, daemon=True)
        thread.start()
        base = f'http://127.0.0.1:{server.effective_port}'
        try:
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(channel='msedge', headless=True)
                page = browser.new_page()
                errors = []
                page.on('pageerror', lambda error: errors.append(str(error)))
                page.goto(base + '/login')
                page.wait_for_url(base + '/setup')
                assert page.locator('input[name="setup_token"]').count() == 0
                page.get_by_label('Nama pengguna').fill('qa-owner')
                page.get_by_label('Kata sandi', exact=True).fill('qa-password-12345')
                page.get_by_label('Ulangi kata sandi', exact=True).fill('qa-password-12345')
                page.get_by_role('button', name='Buat akun pemilik').click()
                page.wait_for_url(base + '/login')
                print('First-run owner creation through local browser: OK')
                page.get_by_label('Nama pengguna').fill('qa-owner')
                page.get_by_label('Kata sandi', exact=True).fill('qa-password-12345')
                page.get_by_label('Kode CAPTCHA').fill('ACDEFG')
                page.get_by_role('button', name='Masuk ke SIG').click()
                page.wait_for_url(base + '/')
                page.locator('#sidebar-toggle').click()
                page.locator('.database-parent').click()
                for key, label in [('fbl5n_open_item', 'FBL5N OPEN ITEM'),
                                   ('fbl5n_all_item', 'FBL5N ALL ITEM'),
                                   ('fb5ln_clearing', 'FB5LN CLEARING')]:
                    page.get_by_role('navigation', name='Navigasi utama').get_by_role('link', name=label, exact=True).click()
                    page.wait_for_url('**/?page=' + key + '&period=*')
                    assert page.get_by_role('heading', name=label, exact=True).is_visible()
                    assert page.get_by_role('navigation', name='Navigasi utama').get_by_role('link', name=label, exact=True).get_attribute('aria-current') == 'page'
                    assert page.locator('.database-nav').get_attribute('open') is not None
                    assert page.get_by_role('heading', name='Belum ada data', exact=True).is_visible()
                print('DATA BASE: all three submenu links and active states OK')
                page.locator('.direct-selling-finance-nav > summary').click()
                page.locator('.monitoring-parent').click()
                page.get_by_role('navigation', name='Navigasi utama').get_by_role('link', name='Direct Selling', exact=True).click()
                page.wait_for_url('**/?page=direct_selling&period=*')
                assert page.get_by_role('heading', name='Direct Selling', exact=True).is_visible()
                assert page.get_by_role('navigation', name='Navigasi utama').get_by_role('link', name='Direct Selling', exact=True).get_attribute('aria-current') == 'page'
                assert page.locator('.monitoring-nav').get_attribute('open') is not None
                page.wait_for_selector('#ds-dashboard[aria-busy="false"]')
                assert page.locator('#ds-report-rows').is_visible()
                print('Monitoring: Direct Selling navigation and active state OK')
                for width in (320, 375, 390, 768, 1024, 1440):
                    page.set_viewport_size({'width': width, 'height': 900})
                    for path in ('/', '/?add=1', '/?page=transactions', '/?page=journal', '/?page=reports',
                                 '/?page=fbl5n_open_item', '/?page=fbl5n_all_item', '/?page=fb5ln_clearing',
                                 '/?page=direct_selling', '/?page=edit_pdf'):
                        response = page.goto(base + path)
                        assert response.status == 200, (width, path, response.status)
                        overflow = page.evaluate('document.documentElement.scrollWidth > window.innerWidth')
                        assert not overflow, f'Page overflow at width {width} on {path}'
                    print(f'Viewport {width}px: dashboard, form, transactions, journal, report OK')
                page.set_viewport_size({'width': 1440, 'height': 900})
                for dataset in ('fbl5n_open_item', 'fbl5n_all_item', 'fb5ln_clearing'):
                    page.goto(base + '/?page=' + dataset)
                    with page.expect_download() as template_download:
                        page.get_by_role('link', name='Unduh template', exact=True).click()
                    assert template_download.value.suggested_filename == 'Template_' + dataset.upper() + '.xlsx'
                    template = load_workbook(io.BytesIO(Path(template_download.value.path()).read_bytes()))
                    assert template.active.title == 'Data' and 'Petunjuk' in template.sheetnames
                    if dataset in ('fbl5n_open_item', 'fbl5n_all_item'):
                        assert 'Document Number' in [cell.value for cell in template.active[1]]
                    template.close()
                    workbook = Workbook()
                    if dataset == 'fbl5n_open_item':
                        headers = ['Dokumen', 'Tanggal Penarikan SAP', 'Customer', 'Amount']
                        upload_row = ['DOC-UPLOAD', '2026-10-15', 'Pelanggan Excel', 12500.5]
                        document_label = 'Dokumen'
                    else:
                        headers = ['Document Number', 'Customer', 'Amount']
                        upload_row = ['DOC-UPLOAD', 'Pelanggan Excel', 12500.5]
                        document_label = 'Document Number'
                    workbook.active.append(headers)
                    workbook.active.append(upload_row)
                    excel = io.BytesIO()
                    workbook.save(excel)
                    page.get_by_label('File Excel', exact=True).set_input_files({
                        'name': 'contoh.xlsx', 'mimeType': 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
                        'buffer': excel.getvalue()})
                    page.get_by_role('button', name='Upload Excel', exact=True).click()
                    page.wait_for_url('**/?page=' + dataset + '&q=*')
                    assert page.get_by_text('DOC-UPLOAD', exact=True).is_visible()
                    page.get_by_role('link', name='Tambah data').click()
                    page.get_by_label(document_label, exact=True).fill('DOC-MANUAL')
                    page.get_by_label('Customer', exact=True).fill('Pelanggan Baru')
                    page.get_by_label('Amount', exact=True).fill('25000')
                    page.get_by_role('button', name='Simpan data', exact=True).click()
                    page.wait_for_url('**/?page=' + dataset + '&q=*')
                    record = page.locator('tbody tr').filter(has=page.get_by_text('DOC-MANUAL', exact=True))
                    record.get_by_role('link', name='Edit baris').click()
                    page.get_by_label('Customer', exact=True).fill('Pelanggan Diperbarui')
                    page.get_by_role('button', name='Simpan perubahan', exact=True).click()
                    page.wait_for_url('**/?page=' + dataset + '&q=*')
                    search = page.get_by_label('Cari data', exact=True)
                    search.fill('Diperbarui')
                    search.press('Enter')
                    expect(page.locator('.data-select-row')).to_have_count(1)
                    assert page.get_by_role('cell', name='Pelanggan Diperbarui', exact=True).is_visible()
                    with page.expect_download() as download:
                        page.get_by_role('link', name='Download Excel').click()
                    downloaded = load_workbook(io.BytesIO(Path(download.value.path()).read_bytes()))
                    assert downloaded.active.max_row == 2
                    assert downloaded.active.cell(2, [cell.value for cell in downloaded.active[1]].index(document_label) + 1).value == 'DOC-MANUAL'
                    downloaded.close()
                    pdf = page.request.get(base + page.get_by_role('link', name='Cetak PDF').get_attribute('href'))
                    assert pdf.status == 200 and pdf.body().startswith(b'%PDF-')
                    page.once('dialog', lambda dialog: dialog.accept())
                    page.get_by_role('button', name='Hapus baris').click()
                    assert page.get_by_text('Data berhasil dihapus.', exact=True).is_visible()
                    page.get_by_role('link', name='Reset', exact=True).click()
                    assert page.get_by_text('DOC-UPLOAD', exact=True).is_visible()
                    assert page.get_by_text('DOC-MANUAL', exact=True).count() == 0
                    print(dataset + ': template, upload, add, edit, search, Excel download, PDF, delete OK')
                page.set_viewport_size({'width': 320, 'height': 900})
                for dataset in ('fbl5n_open_item', 'fbl5n_all_item', 'fb5ln_clearing'):
                    for suffix in ('', '&add=1'):
                        page.goto(base + '/?page=' + dataset + suffix)
                        assert not page.evaluate('document.documentElement.scrollWidth > window.innerWidth')
                page.set_viewport_size({'width': 1440, 'height': 900})
                page.goto(base + '/?add=1')
                page.get_by_label('Deskripsi', exact=True).fill('Transaksi lewat browser')
                page.locator('#transaction-type').select_option('expense')
                page.locator('#transaction-category').select_option('Pemasaran')
                page.get_by_label('Nominal (Rp)', exact=True).fill('150000')
                page.get_by_role('button', name='Simpan transaksi').click()
                page.wait_for_url('**/?page=dashboard&period=*')
                assert page.get_by_text('Transaksi berhasil disimpan.', exact=True).is_visible()
                page.goto(base + '/?page=transactions')
                with page.expect_download() as download:
                    page.get_by_role('link', name='Ekspor CSV').click()
                assert download.value.suggested_filename.endswith('.csv')
                page.once('dialog', lambda dialog: dialog.accept())
                page.get_by_role('button', name='Hapus Transaksi lewat browser', exact=True).click()
                assert page.get_by_text('Transaksi berhasil dihapus.', exact=True).is_visible()
                page.locator('.app-header').get_by_role('button', name='Keluar', exact=True).click()
                page.get_by_role('dialog', name='Keluar dari SIG?').get_by_role('button', name='Ya, keluar', exact=True).click()
                page.wait_for_url(base + '/login')
                assert not errors, errors
                page.set_viewport_size({'width': 390, 'height': 844})
                page.screenshot(path=str(Path(temporary) / 'login.png'), full_page=True)
                browser.close()
                print('Browser add, category change, CSV download, delete, logout: OK')
        finally:
            server.close()
            thread.join(timeout=5)


if __name__ == '__main__':
    run()
