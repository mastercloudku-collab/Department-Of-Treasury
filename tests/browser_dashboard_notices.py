"""Click KPI warnings, repair source rows, and select other currency groups."""
import sys
import threading
from pathlib import Path

from playwright.sync_api import expect, sync_playwright
from waitress import create_server

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from test_dashboard_notices import DashboardNoticeTests


def run():
    fixture = DashboardNoticeTests()
    fixture.setUp()
    server = create_server(fixture.app, host='127.0.0.1', port=0, threads=8)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    base = f'http://127.0.0.1:{server.effective_port}'
    dashboard = base + '/?page=dashboard_kpi_ds&period=2026-11'
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(channel='msedge', headless=True)
            try:
                page = browser.new_page(viewport={'width': 1440, 'height': 1050})
                errors = []
                page.on('pageerror', lambda error: errors.append(str(error)))

                def load_dashboard(url=dashboard):
                    page.goto(url)
                    expect(page.locator('#ds-dashboard')).to_have_attribute('aria-busy', 'false')

                load_dashboard()
                for width in (320, 390, 768, 1440):
                    page.set_viewport_size({'width': width, 'height': 1050})
                    assert not page.evaluate('document.documentElement.scrollWidth > innerWidth'), width
                artifacts = ROOT / '.test-artifacts'
                artifacts.mkdir(exist_ok=True)
                page.locator('#ds-warnings').screenshot(path=str(artifacts / 'dashboard-clickable-notices.png'))
                for issue, field, replacement in (('amount', 2, '25'), ('due_date', 4, '2026-10-15')):
                    link = page.locator(f'#ds-warnings a[href*="page=fbl5n_open_item"][href*="data_issue=dashboard_{issue}#"]')
                    expect(link).to_contain_text('Periksa data')
                    link.click()
                    expect(page.locator('.data-quality-banner')).to_contain_text('1 baris cocok')
                    expect(page.locator('.data-row-problem')).to_have_count(1)
                    page.locator('.data-row-problem').get_by_role('link', name='Edit baris', exact=False).click()
                    expect(page.locator(f'#data-field-{field}')).to_be_focused()
                    page.locator(f'#data-field-{field}').fill(replacement)
                    page.get_by_role('button', name='Simpan perubahan', exact=True).click()
                    expect(page.locator('.data-quality-banner')).to_contain_text('0 baris cocok')
                    load_dashboard()
                    expect(page.locator(f'#ds-warnings a[href*="page=fbl5n_open_item"][href*="data_issue=dashboard_{issue}#"]')).to_have_count(0)
                page.locator('#ds-warnings button').click()
                expect(page.locator('#ds-currency')).to_be_focused()
                page.locator('#ds-currency').select_option('USD')
                page.locator('#ds-apply').click()
                expect(page.locator('#ds-dashboard')).to_have_attribute('aria-busy', 'false')
                expect(page.locator('[data-ds-metric="open_net"]')).to_have_text('10')
                load_dashboard(base + '/?page=direct_selling&period=2026-11')
                expect(page.locator('#ds-warnings a').first).to_contain_text('Periksa data')
                assert not errors, errors
                print('Dashboard notices: exact source rows, focused editor, fixes, currency focus/filter, both dashboards and responsive layout OK')
            finally:
                browser.close()
    finally:
        server.close()
        server.task_dispatcher.shutdown()
        thread.join(timeout=5)
        fixture.doCleanups()


if __name__ == '__main__':
    run()
