"""Check the Excel-style DS report, formulas, downloads and responsive printing."""
import argparse
import io
import sys
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from openpyxl import load_workbook
from playwright.sync_api import expect, sync_playwright
from pypdf import PdfReader
from waitress import create_server
from test_ds_trend_report import DSTrendTests


def run(artifacts=None):
    fixture = DSTrendTests()
    fixture.setUp()
    server = create_server(fixture.app, host='127.0.0.1', port=0)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    base = f'http://127.0.0.1:{server.effective_port}'
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(channel='msedge', headless=True)
            try:
                page = browser.new_page(viewport={'width': 1600, 'height': 1100})
                errors = []
                page.on('pageerror', lambda error: errors.append(str(error)))
                page.goto(base)
                page.locator('#sidebar-toggle').click()
                page.locator('.direct-selling-finance-nav > summary').click()
                page.locator('.dashboard-parent').click()
                page.get_by_role('link', name='Dashboard Laporan DS', exact=True).click()
                expect(page.locator('.dashboard-nav a[aria-current="page"]')).to_have_text('Dashboard Laporan DS')
                expect(page.locator('select[name="report_period"]')).to_have_value('2026-03')
                page.locator('select[name="unit"]').select_option('billion')
                page.get_by_role('button', name='Terapkan', exact=True).click()
                expect(page.locator('[data-trend-row="ending"] td[data-period="2026-03"]')).to_have_text('0,00')
                expect(page.locator('[data-trend-row="payment"] [data-comparison="mom-billion"]')).to_have_text('0,00')
                expect(page.locator('[data-trend-row="payment"] [data-comparison="yoy-delta"]')).to_have_text('2.700,00')
                expect(page.locator('[data-trend-row="payment"] [data-comparison="ytd-delta"]')).to_have_text('5.400,00')
                expect(page.locator('[data-trend-row="invoice"] [data-comparison="ytd-delta"]')).to_have_text('8.100,00')
                page.locator('.trend-method summary').click()
                expect(page.locator('.trend-method')).to_contain_text('bulan yang sama tahun lalu')
                page.locator('.trend-method summary').click()
                with page.expect_download() as pending:
                    page.get_by_role('link', name='Download Excel', exact=True).click()
                book = load_workbook(io.BytesIO(Path(pending.value.path()).read_bytes()))
                assert '(F7-E7)*$N$2/1000000000' in book.active['K7'].value
                assert '(F9-E9)*$N$2' in book.active['L9'].value
                assert book['Saldo Acuan']['B3'].value == 999900
                book.close()
                if artifacts:
                    artifacts.mkdir(parents=True, exist_ok=True)
                    page.screenshot(path=str(artifacts / 'ds-trend-desktop.png'), full_page=True)
                    page.pdf(path=str(artifacts / 'ds-trend-print.pdf'), prefer_css_page_size=True, print_background=True)
                    document = PdfReader(artifacts / 'ds-trend-print.pdf')
                    assert len(document.pages) == 1
                    text = document.pages[0].extract_text()
                    assert 'Ending Balance' in text and '8.100,00' in text
                for width in (320, 390, 768, 1024, 1600):
                    page.set_viewport_size({'width': width, 'height': 1000})
                    assert not page.evaluate('document.documentElement.scrollWidth > innerWidth'), width
                    scroll = page.locator('.trend-table-scroll')
                    before = page.locator('.trend-table tbody th').first.bounding_box()
                    scroll.evaluate('element => element.scrollLeft = element.scrollWidth')
                    after = page.locator('.trend-table tbody th').first.bounding_box()
                    assert abs(before['x'] - after['x']) < 1, width
                    scroll.evaluate('element => element.scrollLeft = 0')
                    if artifacts and width == 390:
                        page.locator('h1').click()
                        page.screenshot(path=str(artifacts / 'ds-trend-mobile.png'), full_page=True)
                page.emulate_media(media='print')
                expect(page.locator('.trend-toolbar')).to_be_hidden()
                expect(page.locator('.trend-table')).to_be_visible()
                page.emulate_media(media='screen')
                fixture.remove_month('2026-02')
                page.get_by_role('link', name='Muat ulang', exact=True).click()
                expect(page.locator('[data-trend-row="ending"] td[data-period="2026-03"]')).to_have_text('—')
                expect(page.locator('.trend-alert')).to_contain_text('2026-02')
                expect(page.locator('[data-trend-row="payment"] [data-comparison="ytd-billion"]')).to_have_text('—')
                assert not errors, errors
                print('DS trend: dashboard navigation, balance bridge, requested MoM/YoY/YTD, Excel formulas, missing data, mobile scrolling and A4 print: OK')
            finally:
                browser.close()
    finally:
        server.close()
        thread.join(timeout=5)
        fixture.doCleanups()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--artifacts', type=Path)
    run(parser.parse_args().artifacts)
