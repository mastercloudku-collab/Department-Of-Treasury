"""Exercise nested Top Ten navigation, charts, filters and mobile tables."""
import argparse
import sys
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from playwright.sync_api import expect, sync_playwright
from waitress import create_server
from test_top_ten_ds import TopTenTests


def run(artifacts=None):
    fixture = TopTenTests()
    fixture.setUp()
    server = create_server(fixture.app, host='127.0.0.1', port=0)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(channel='msedge', headless=True)
            try:
                page = browser.new_page(viewport={'width': 1600, 'height': 1100})
                errors = []
                page.on('pageerror', lambda error: errors.append(str(error)))
                page.goto(f'http://127.0.0.1:{server.effective_port}/')
                page.locator('#sidebar-toggle').click()
                page.locator('.direct-selling-finance-nav > summary').click()
                page.locator('.dashboard-parent').click()
                page.locator('.top-ten-nav summary').click()
                page.locator('.top-ten-nav').get_by_role('link', name='Penerimaan', exact=True).click()
                expect(page.locator('h1')).to_have_text('Top 10 Penerimaan')
                expect(page.locator('.top-ten-nav a[aria-current="page"]')).to_have_text('Penerimaan')
                expect(page.locator('.top-ten-nav')).to_have_attribute('open', '')
                page.locator('select[name="year"]').select_option('2026')
                page.locator('select[name="month"]').select_option('1')
                page.get_by_role('button', name='Terapkan Filter', exact=True).click()
                expect(page.locator('.topten-chart-row')).to_have_count(10)
                expect(page.locator('.topten-customer').first).to_have_text('Customer 12')
                expect(page.locator('.topten-bar-value').first).to_have_text('11.950')
                page.get_by_role('button', name='Tabel', exact=True).click()
                expect(page.locator('#topten-chart')).to_be_hidden()
                expect(page.locator('#topten-table tbody tr')).to_have_count(10)
                expect(page.locator('#topten-table tfoot')).to_contain_text('74.950')
                page.get_by_role('button', name='Grafik', exact=True).click()
                for dataset, title in [('penerimaan', 'Penerimaan'), ('aging', 'Aging Customer'), ('new-invoice', 'New Invoice')]:
                    if dataset == 'aging':
                        page.locator('.top-ten-nav').get_by_role('link', name=title, exact=True).click()
                        expect(page.locator('h1')).to_have_text('Top 10 Aging Customer')
                        expect(page.locator('.top-ten-nav a[aria-current="page"]')).to_have_text(title)
                        page.locator('select[name="year"]').select_option('2026')
                        page.locator('select[name="month"]').select_option('1')
                        page.locator('select[name="metric"]').select_option('current')
                        page.get_by_role('button', name='Terapkan Filter', exact=True).click()
                        expect(page.locator('.topten-chart-row')).to_have_count(3)
                        expect(page.locator('.topten-customer').first).to_have_text('Customer 10')
                        page.locator('select[name="metric"]').select_option('total')
                        page.get_by_role('button', name='Terapkan Filter', exact=True).click()
                        expect(page.locator('.topten-chart-row')).to_have_count(10)
                        expect(page.locator('.topten-bar-value').first).to_have_text('5.800')
                    elif dataset == 'new-invoice':
                        page.locator('.top-ten-nav').get_by_role('link', name=title, exact=True).click()
                        expect(page.locator('h1')).to_have_text('Top 10 New Invoice')
                        expect(page.locator('.top-ten-nav a[aria-current="page"]')).to_have_text(title)
                        expect(page.locator('.topten-document-type')).to_have_text('Document Type RV')
                        expect(page.locator('select[name="metric"]')).to_have_count(0)
                        page.locator('select[name="year"]').select_option('2026')
                        page.locator('select[name="month"]').select_option('2')
                        page.get_by_role('button', name='Terapkan Filter', exact=True).click()
                        expect(page.locator('.topten-chart-row')).to_have_count(1)
                        expect(page.locator('.topten-bar-value').first).to_have_text('100.000')
                        page.locator('select[name="month"]').select_option('1')
                        page.get_by_role('button', name='Terapkan Filter', exact=True).click()
                        expect(page.locator('.topten-chart-row')).to_have_count(10)
                        expect(page.locator('.topten-customer').first).to_have_text('Customer 12')
                        expect(page.locator('.topten-bar-value').first).to_have_text('23.925')
                        page.get_by_role('button', name='Tabel', exact=True).click()
                        expect(page.locator('#topten-table thead th')).to_have_count(4)
                        expect(page.locator('#topten-table tfoot')).to_contain_text('149.925')
                        page.get_by_role('button', name='Grafik', exact=True).click()
                    if artifacts:
                        artifacts.mkdir(parents=True, exist_ok=True)
                        page.screenshot(path=str(artifacts / f'top-ten-{dataset}-desktop.png'), full_page=True)
                    for width in (320, 390, 768, 1024, 1600):
                        page.set_viewport_size({'width': width, 'height': 1000})
                        assert not page.evaluate('document.documentElement.scrollWidth > innerWidth'), (dataset, width)
                        if artifacts and width == 390:
                            page.screenshot(path=str(artifacts / f'top-ten-{dataset}-mobile.png'), full_page=True)
                        page.get_by_role('button', name='Tabel', exact=True).click()
                        assert not page.evaluate('document.documentElement.scrollWidth > innerWidth'), (dataset, width, 'table')
                        page.get_by_role('button', name='Grafik', exact=True).click()
                    page.emulate_media(media='print')
                    expect(page.locator('.topten-filters')).to_be_hidden()
                    expect(page.locator('#topten-chart')).to_be_visible()
                    page.emulate_media(media='screen')
                assert not errors, errors
                print('TOP TEN DS: nested navigation, receipts/aging/new RV invoice rankings, period filters, chart-table switch, responsive layouts and print: OK')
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
