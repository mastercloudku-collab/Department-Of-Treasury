"""Storage meter, warning states, real compaction and responsive layout."""
import sys
import tempfile
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import create_app
from playwright.sync_api import expect, sync_playwright
from waitress import create_server


def run():
    with tempfile.TemporaryDirectory() as temporary:
        app = create_app({'TESTING': True, 'DATABASE': str(Path(temporary) / 'browser.sqlite3'),
                          'SECRET_KEY': 'storage-browser', 'AUTH_REQUIRED': False})
        server = create_server(app, host='127.0.0.1', port=0, threads=8)
        thread = threading.Thread(target=server.run, daemon=True)
        thread.start()
        base = f'http://127.0.0.1:{server.effective_port}'
        artifacts = Path('.test-artifacts')
        artifacts.mkdir(exist_ok=True)
        try:
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(channel='msedge', headless=True)
                page = browser.new_page(viewport={'width': 1440, 'height': 1000})
                errors = []
                page.on('pageerror', lambda error: errors.append(str(error)))
                gib = 1024**3
                sample = {'available': True, 'total_bytes': 100*gib, 'used_bytes': 50*gib,
                          'free_bytes': 50*gib, 'percent': 50, 'state': 'healthy',
                          'app_bytes': 100*1024**2, 'data_bytes': 99*1024**2, 'log_bytes': 1024**2,
                          'checked_at': 1, 'last_cleanup': None}
                broken = {'value': False}

                def capacity(route):
                    if broken['value']:
                        route.fulfill(status=503, json={'error': 'unavailable'})
                    else:
                        route.fulfill(status=200, json=sample)

                page.route('**/storage/status*', capacity)
                page.goto(base + '/?page=transactions')
                expect(page.locator('#header-storage-label')).to_have_text('Disk 50%')
                expect(page.locator('#header-storage-free')).to_have_text('50 GiB bebas')
                page.locator('#header-storage-button').click()
                expect(page.locator('#header-storage-panel')).to_be_visible()
                expect(page.locator('#storage-app')).to_have_text('100 MiB')
                page.locator('.app-header').screenshot(path=str(artifacts / 'storage-header-desktop.png'))
                for percent, state in ((80, 'warning'), (95, 'critical')):
                    sample.update(percent=percent, state=state, used_bytes=percent*gib, free_bytes=(100-percent)*gib)
                    page.locator('#header-storage-refresh').click()
                    expect(page.locator('#header-storage')).to_have_attribute('data-state', state)
                    expect(page.locator('#header-storage-bar')).to_have_attribute('value', str(percent))
                sample['app_bytes'] -= 1024**2
                sample['last_cleanup'] = {'freed_bytes': 1024**2}
                page.locator('#header-storage-refresh').click()
                expect(page.locator('#storage-change')).to_have_text('Berkurang 1 MiB')
                expect(page.locator('#storage-reduction')).to_have_text('1 MiB dibebaskan')
                for width in (320, 390, 768, 1024, 1440):
                    page.set_viewport_size({'width': width, 'height': 1000})
                    expect(page.locator('#header-clock')).to_be_visible()
                    expect(page.locator('#header-connection-button')).to_be_visible()
                    expect(page.locator('#header-storage-button')).to_be_visible()
                    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'), width
                    bounds = page.locator('#header-storage-panel').bounding_box()
                    assert bounds['x'] >= 0 and bounds['x'] + bounds['width'] <= width + 1, (width, bounds)
                    if width == 390:
                        page.locator('.app-header').screenshot(path=str(artifacts / 'storage-header-mobile.png'))
                page.keyboard.press('Escape')
                expect(page.locator('#header-storage-panel')).to_be_hidden()
                page.locator('#header-storage-button').click()
                broken['value'] = True
                page.locator('#header-storage-refresh').click()
                expect(page.locator('#header-storage-label')).to_have_text('Disk belum terbaca')
                expect(page.locator('#storage-free')).to_have_text('Belum tersedia')
                page.unroute('**/storage/status*', capacity)
                page.get_by_role('link', name='Kelola penyimpanan', exact=True).click()
                expect(page.locator('#storage-management')).to_be_visible()
                page.once('dialog', lambda dialog: dialog.dismiss())
                page.get_by_role('button', name='Rapikan database', exact=True).click()
                assert page.locator('#storage-last-cleanup').count() == 0
                page.once('dialog', lambda dialog: dialog.accept())
                page.get_by_role('button', name='Rapikan database', exact=True).click()
                expect(page.locator('#storage-last-cleanup')).to_contain_text('Perapian database')
                expect(page.locator('.flash.success')).to_contain_text('tanpa menghapus catatan')
                expect(page.locator('#header-storage-label')).to_contain_text('Disk ')
                assert not errors, errors
                browser.close()
                print('Storage browser checks: capacity/free space, 80/90% warnings, usage reduction, unavailable data, safe compaction confirmation, five viewport sizes: OK')
        finally:
            server.close()
            thread.join(timeout=5)


if __name__ == '__main__':
    run()
