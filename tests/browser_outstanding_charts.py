"""Check Outstanding charts, signed bars, keyboard details, filters and print."""
import io
import sys
import threading
from pathlib import Path

from playwright.sync_api import expect, sync_playwright
from pypdf import PdfReader
from waitress import create_server

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from test_outstanding_charts import OutstandingChartTests


def run():
    fixture = OutstandingChartTests()
    fixture.setUp()
    server = create_server(fixture.app, host='127.0.0.1', port=0, threads=8)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    base = f'http://127.0.0.1:{server.effective_port}'
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(channel='msedge', headless=True)
            try:
                page = browser.new_page(viewport={'width': 1440, 'height': 1050})
                errors = []
                page.on('pageerror', lambda error: errors.append(str(error)))
                page.goto(base + '/?page=outstanding_136&outstanding_period=2026-09')
                expect(page.locator('#outstanding-group-chart svg')).to_be_visible()
                expect(page.locator('[data-outstanding-metric="outstanding"]')).to_have_text('185,000')
                expect(page.locator('[data-outstanding-metric="share"]')).to_have_text('90,24%')
                expect(page.locator('#outstanding-group-chart [role="button"]')).to_have_count(10)
                point = page.locator('[data-trend-period="2025-10"]')
                point.focus()
                point.press('Enter')
                expect(page.locator('#outstanding-trend-detail')).to_contain_text('Belum ada data')
                expect(page.locator('.outstanding-trend-line')).to_have_count(1)
                group = page.locator('#outstanding-group-chart [role="button"]').first
                group.focus()
                group.press('Enter')
                expect(page.locator('#outstanding-group-detail')).to_contain_text('160,000 miliar')
                page.locator('#outstanding-show-row').click()
                expect(page.locator('.outstanding-row-selected')).to_be_focused()
                page.locator('#outstanding-chart-limit').select_option('all')
                expect(page.locator('#outstanding-group-chart [role="button"]')).to_have_count(14)
                credit = page.get_by_role('button', name='CREDIT: -10,000 miliar. Pilih untuk melihat detail.', exact=True)
                credit.click()
                expect(page.locator('#outstanding-group-detail')).to_contain_text('-10,000 miliar')
                assert credit.locator('rect[fill="#93485d"]').evaluate('node => Number(node.getAttribute("width")) > 0')
                for width in (320, 390, 768, 1440):
                    page.set_viewport_size({'width': width, 'height': 1050})
                    assert not page.evaluate('document.documentElement.scrollWidth > innerWidth'), width
                page.locator('#outstanding-chart-limit').select_option('10')
                expect(page.locator('#outstanding-show-row')).to_be_hidden()
                page.locator('#outstanding-chart-limit').blur()
                page.locator('#outstanding-visuals').screenshot(path=str(ROOT / '.test-artifacts' / 'outstanding-charts.png'))
                page.emulate_media(media='print')
                printed = PdfReader(io.BytesIO(page.pdf(prefer_css_page_size=True, print_background=True)))
                printed_text = '\n'.join(item.extract_text() for item in printed.pages)
                assert 'Tren outstanding' in printed_text and 'Saldo per kelompok umur' in printed_text
                page.emulate_media(media='screen')
                with page.expect_download() as pending:
                    page.get_by_role('link', name='Unduh PDF A4', exact=True).click()
                text = '\n'.join(item.extract_text() for item in PdfReader(pending.value.path()).pages)
                assert 'GRAFIK OUTSTANDING' in text
                page.locator('#outstanding-period').select_option('2026-08')
                page.get_by_role('button', name='Tampilkan', exact=True).click()
                expect(page.locator('[data-outstanding-metric="outstanding"]')).to_have_text('190,000')
                expect(page.locator('[data-outstanding-metric="mom"]')).to_have_text('Belum ada data')
                expect(page.locator('[data-trend-period="2026-09"]')).to_have_count(0)
                assert not errors, errors
                print('Outstanding: three charts, exact totals, signed/zero/missing values, keyboard details, table focus, responsive layout, period filter and both PDFs OK')
            finally:
                browser.close()
    finally:
        server.close()
        server.task_dispatcher.shutdown()
        thread.join(timeout=5)
        fixture.doCleanups()


if __name__ == '__main__':
    run()
