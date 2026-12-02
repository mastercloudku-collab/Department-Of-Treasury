"""Check charts, comparison controls, exact details, filters and mobile layout."""
import sqlite3
import sys
import threading
from contextlib import closing
from pathlib import Path

from playwright.sync_api import expect, sync_playwright
from waitress import create_server

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from test_customer_chart import CustomerChartTests


def run():
    fixture = CustomerChartTests()
    fixture.setUp()
    with closing(sqlite3.connect(fixture.database)) as db, db:
        db.execute("DELETE FROM data_items WHERE dataset='fbl5n_all_item'")
        for year in (2025, 2026):
            for month in range(1, 13):
                if (year == 2026 and month > 9) or (year == 2025 and month == 5):
                    continue
                release = (28 + (month * 7) % 25) * 10**9
                payment = (31 + (month * 11) % 34) * 10**9
                if year == 2026:
                    release = release * 9 // 10
                    payment = payment * 8 // 10
                if month == 4:
                    release = payment = 0
                if year == 2026 and month == 6:
                    release = -3 * 10**9
                fixture.source(db, f'{year}-{month:02}', release, payment)
    server = create_server(fixture.app, host='127.0.0.1', port=0, threads=8)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    base = f'http://127.0.0.1:{server.effective_port}'
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(channel='msedge', headless=True)
            try:
                page = browser.new_page(viewport={'width': 1440, 'height': 1550})
                errors = []
                page.on('pageerror', lambda error: errors.append(str(error)))
                page.goto(base + '/?page=dashboard_customer&customer_year=2026&group=Group+A')
                expect(page.locator('#customer-comparison-chart svg')).to_be_visible()
                expect(page.locator('.customer-detail-month strong')).to_have_text('Sep 2026')
                expect(page.locator('.customer-chart-coverage')).to_have_text('9/12 bulan terisi')
                expect(page.locator('#customer-comparison-chart [data-chart-month]')).to_have_count(12)
                assert page.locator('#customer-comparison-chart .customer-previous-line').count() > 0
                assert page.locator('#customer-net-chart [data-net-sign="negative"]').count() > 0
                assert page.locator('#customer-net-chart [data-net-sign="positive"]').count() > 0
                january = page.locator('#customer-comparison-chart [data-chart-month="0"]')
                january.focus()
                expect(page.locator('.customer-detail-month strong')).to_have_text('Jan 2026')
                expect(page.locator('.customer-detail-release strong')).to_have_text('31.500.000.000')
                page.keyboard.press('ArrowRight')
                expect(page.locator('.customer-detail-month strong')).to_have_text('Feb 2026')
                page.locator('#customer-comparison-chart [data-chart-month="9"]').focus()
                expect(page.locator('.customer-detail-release strong')).to_have_text('Belum ada data')
                page.locator('#customer-chart-compare').uncheck()
                expect(page.locator('#customer-comparison-chart .customer-previous-line')).to_have_count(0)
                expect(page.locator('[data-previous-legend]')).to_be_hidden()
                page.locator('#customer-chart-compare').check()
                page.mouse.move(5, 5)
                page.locator('#customer-comparison-chart [data-chart-month="8"]').focus()
                artifacts = ROOT / '.test-artifacts'
                artifacts.mkdir(exist_ok=True)
                page.locator('#customer-flow-chart').screenshot(path=str(artifacts / 'customer-chart-desktop.png'))
                for width in (320, 390, 768, 1440):
                    page.set_viewport_size({'width': width, 'height': 1000})
                    assert not page.evaluate('document.documentElement.scrollWidth > innerWidth'), width
                page.set_viewport_size({'width': 390, 'height': 1200})
                page.locator('#customer-flow-chart').screenshot(path=str(artifacts / 'customer-chart-mobile.png'))
                page.locator('#customer-month').select_option('1')
                page.get_by_role('button', name='Tampilkan', exact=True).click()
                expect(page.locator('#customer-comparison-chart [data-chart-month]')).to_have_count(1)
                expect(page.locator('.customer-chart-coverage')).to_have_text('1/1 bulan terisi')
                page.goto(base + '/?page=dashboard_customer&customer_year=2027&group=Group+A')
                expect(page.locator('.customer-flow-net > strong')).to_have_text('—')
                expect(page.locator('#customer-net-chart .customer-chart-empty')).to_be_visible()
                page.locator('#customer-chart-compare').uncheck()
                expect(page.locator('#customer-comparison-chart .customer-chart-empty')).to_be_visible()
                assert not errors, errors
                print('Customer charts: missing vs zero, signed flow, matched-year comparison, hover/focus, keyboard, filters and mobile OK')
            finally:
                browser.close()
    finally:
        server.close()
        server.task_dispatcher.shutdown()
        thread.join(timeout=5)
        fixture.doCleanups()


if __name__ == '__main__':
    run()
