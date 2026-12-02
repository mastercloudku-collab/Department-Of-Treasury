"""Follow a warning to bad rows, edit the flagged cell, and retain the filter."""
import sys
import threading
from pathlib import Path

from playwright.sync_api import expect, sync_playwright
from waitress import create_server

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from test_data_quality import DataQualityTests


def run():
    fixture = DataQualityTests()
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
                page.goto(base + '/?page=dashboard_customer&customer_year=2026')
                link = page.locator('.customer-alert .data-notice-link')
                expect(link).to_contain_text('Periksa data')
                artifacts = ROOT / '.test-artifacts'
                artifacts.mkdir(exist_ok=True)
                page.locator('.customer-alert').screenshot(path=str(artifacts / 'actionable-data-notice.png'))
                link.click()
                page.wait_for_url('**data_issue=customer#data-quality-summary')
                expect(page.locator('.data-quality-banner')).to_contain_text('59 baris cocok')
                expect(page.locator('.data-row-problem')).to_have_count(50)
                page.locator('.data-quality-tabs').get_by_role('link', name='Nominal', exact=True).click()
                expect(page.locator('.data-quality-banner')).to_contain_text('58 baris cocok')
                identifier = fixture.ids['CURRENT-PAYMENT']
                page.get_by_role('link', name=f'Edit baris {identifier}', exact=True).click()
                expect(page.locator('#data-field-2')).to_be_focused()
                expect(page.locator('.data-field-problem')).to_contain_text('Amount in local currency')
                page.locator('#data-field-2').fill('-1000')
                page.get_by_role('button', name='Simpan perubahan', exact=True).click()
                expect(page.locator('.data-quality-banner')).to_contain_text('57 baris cocok')
                expect(page.get_by_role('link', name=f'Edit baris {identifier}', exact=True)).to_have_count(0)
                page.locator('.data-quality-tabs').get_by_role('link', name='Tanggal', exact=True).click()
                page.get_by_role('link', name=f"Edit baris {fixture.ids['BAD-DATE']}", exact=True).click()
                expect(page.locator('#data-field-0')).to_be_focused()
                page.locator('#data-field-0').fill('2026-10-03')
                # Both source cells are invalid; the editor marks both so the
                # normal save validation can require a fully valid record.
                expect(page.locator('.data-field-problem')).to_have_count(2)
                page.locator('#data-field-2').fill('-2000')
                page.get_by_role('button', name='Simpan perubahan', exact=True).click()
                expect(page.locator('.data-quality-banner')).to_contain_text('0 baris cocok')
                page.locator('.data-quality-tabs').get_by_role('link', name='Semua masalah', exact=True).click()
                page.locator('.data-quality-banner').screenshot(path=str(artifacts / 'data-quality-destination.png'))
                for width in (320, 390, 768, 1440):
                    page.set_viewport_size({'width': width, 'height': 1050})
                    assert not page.evaluate('document.documentElement.scrollWidth > innerWidth'), width
                assert not errors, errors
                print('Data notices: warning link, exact rows, type tabs, focused editor, correction, retained filters and mobile OK')
            finally:
                browser.close()
    finally:
        server.close()
        server.task_dispatcher.shutdown()
        thread.join(timeout=5)
        fixture.doCleanups()


if __name__ == '__main__':
    run()
