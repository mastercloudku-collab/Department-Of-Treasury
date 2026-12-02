"""Check the DS receipt sheet, forecasts and exports in an isolated database."""
import argparse
import io
import sys
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from openpyxl import load_workbook
from playwright.sync_api import expect, sync_playwright
from waitress import create_server
from test_ds_receipts import DSReceiptTests


def run(artifacts=None):
    fixture = DSReceiptTests()
    fixture.setUp()
    assert fixture.add_action('1000000', customer='1').status_code == 303
    assert fixture.add_action('2000000', customer='3').status_code == 303
    server = create_server(fixture.app, host='127.0.0.1', port=0, threads=8)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    base = f'http://127.0.0.1:{server.effective_port}'
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(channel='msedge', headless=True)
            try:
                page = browser.new_page(viewport={'width': 1600, 'height': 1050})
                errors = []
                page.on('pageerror', lambda error: errors.append(str(error)))
                page.goto(base)
                page.locator('#sidebar-toggle').click()
                page.locator('.direct-selling-finance-nav > summary').click()
                page.locator('.dashboard-parent').click()
                page.get_by_role('link', name='Penerimaan Transaksi DS', exact=True).click()
                expect(page.locator('h1')).to_have_text('Penerimaan Transaksi DS')
                expect(page.get_by_role('combobox', name='Acuan tanggal', exact=True)).to_have_value('extraction')
                expect(page.locator('select[name="date_basis"] option')).to_have_text(['Tanggal Penarikan SAP'])
                expect(page.locator('.dashboard-nav a[aria-current="page"]')).to_have_text('Penerimaan Transaksi DS')
                page.locator('select[name="year"]').select_option('2026')
                page.locator('select[name="forecast_period"]').select_option('2026-08')
                page.get_by_role('button', name='Terapkan Filter', exact=True).click()
                expect(page.locator('.receipt-table tbody tr')).to_have_count(2)
                expect(page.locator('.receipt-table tfoot td').first).to_have_text('900')
                expect(page.locator('.receipt-table tfoot td').nth(1)).to_have_text('2.000,25')
                expect(page.locator('.receipt-table tfoot td').nth(11)).to_have_text('300')
                page.reload()
                expect(page.locator('#receipt-forecast-total')).to_have_text('3.000.000')
                expect(page.locator('.receipt-forecast input')).to_have_count(0)
                with page.expect_download() as pending:
                    page.get_by_role('link', name='Unduh Excel', exact=True).click()
                workbook = load_workbook(io.BytesIO(Path(pending.value.path()).read_bytes()))
                assert workbook.active['O7'].value == 3000000
                assert workbook.active['B5'].value == 900
                assert workbook.active['C5'].value == 2000.25
                assert 'Tanggal Penarikan SAP' in [row[1].value for row in workbook['Acuan Laporan'] if len(row) > 1]
                workbook.close()
                with page.expect_download() as pending:
                    page.get_by_role('link', name='Unduh PDF A4', exact=True).click()
                assert Path(pending.value.path()).read_bytes().startswith(b'%PDF-')
                if artifacts:
                    artifacts.mkdir(parents=True, exist_ok=True)
                    page.screenshot(path=str(artifacts / 'ds-receipts-desktop.png'), full_page=True)
                for width in (320, 390, 768, 1024, 1600):
                    page.set_viewport_size({'width': width, 'height': 1000})
                    assert not page.evaluate('document.documentElement.scrollWidth > innerWidth'), width
                    if artifacts and width == 390:
                        page.screenshot(path=str(artifacts / 'ds-receipts-mobile.png'), full_page=True)
                page.emulate_media(media='print')
                expect(page.locator('.receipt-filters')).to_be_hidden()
                page.emulate_media(media='screen')
                assert fixture.add_action('500', customer='1').status_code == 303
                page.evaluate('document.dispatchEvent(new Event("visibilitychange"))')
                expect(page.locator('.receipt-live-status')).to_be_visible()
                page.locator('#receipt-reload').click()
                expect(page.locator('#receipt-forecast-total')).to_have_text('3.000.500')
                assert not errors, errors
                print('DS receipts: navigation, monthly totals, Action & Prognose totals, downloads, responsive print and source change detection: OK')
            finally:
                browser.close()
    finally:
        server.close()
        thread.join(timeout=5)
        fixture.doCleanups()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--artifacts', type=Path, help='Save desktop and mobile screenshots')
    run(parser.parse_args().artifacts)
