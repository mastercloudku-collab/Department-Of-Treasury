"""Verify WIB dates and location UI without contacting the geocoding service."""
import sys
import tempfile
import threading
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import create_app
from flask import g
from playwright.sync_api import expect, sync_playwright
from waitress import create_server


def run():
    with tempfile.TemporaryDirectory() as temporary:
        app = create_app({'TESTING': True, 'DATABASE': str(Path(temporary) / 'header.sqlite3'),
                          'SECRET_KEY': 'header-test', 'AUTH_REQUIRED': False})

        @app.before_request
        def show_user():
            g.user = SimpleNamespace(username='muzaqqi')

        server = create_server(app, host='127.0.0.1', port=0)
        thread = threading.Thread(target=server.run, daemon=True)
        thread.start()
        try:
            with sync_playwright() as p:
                browser = p.chromium.launch(channel='msedge', headless=True)
                try:
                    context = browser.new_context(timezone_id='America/New_York', viewport={'width': 1440, 'height': 1000})
                    context.add_init_script("""
                        const RealDate = Date;
                        window.__now = RealDate.parse('2026-11-01T17:05:06Z');
                        window.Date = class extends RealDate {
                            constructor(...args) { super(...(args.length ? args : [window.__now])); }
                            static now() { return window.__now; }
                        };
                        Object.defineProperty(navigator, 'geolocation', {value: {
                            getCurrentPosition(success) {
                                success({coords: {latitude: -6.2, longitude: 106.8}});
                            }
                        }});
                    """)
                    page = context.new_page()
                    errors, requests = [], []
                    page.on('pageerror', lambda error: errors.append(str(error)))

                    def geocode(route):
                        requests.append(route.request.url)
                        route.fulfill(status=200, content_type='application/json',
                                      headers={'Access-Control-Allow-Origin': '*'},
                                      body='{"city":"Jakarta Selatan","locality":"Kebayoran Baru"}')

                    page.route('https://api.bigdatacloud.net/data/reverse-geocode-client**', geocode)
                    response = page.goto(f'http://127.0.0.1:{server.effective_port}/')
                    assert 'https://api.bigdatacloud.net' in response.headers['content-security-policy']
                    expect(page.locator('#header-clock')).to_have_text('00:05:06')
                    expect(page.locator('#header-calendar')).to_have_text('Senin, 02 November 2026')
                    expect(page.locator('#header-calendar')).to_have_attribute('datetime', '2026-11-02')
                    page.evaluate('window.__now += 1000')
                    expect(page.locator('#header-clock')).to_have_text('00:05:07')
                    page.evaluate("window.__now = Date.parse('2026-11-02T16:59:59Z')")
                    expect(page.locator('#header-clock')).to_have_text('23:59:59')
                    page.evaluate('window.__now += 1000')
                    expect(page.locator('#header-clock')).to_have_text('00:00:00')
                    expect(page.locator('#header-calendar')).to_have_text('Selasa, 03 November 2026')
                    page.locator('#header-location-button').click()
                    page.locator('#header-detect-location').click()
                    expect(page.locator('#header-location-name')).to_have_text('Jakarta Selatan')
                    assert len(requests) == 1 and 'latitude=-6.2' in requests[0]
                    page.locator('#header-location-cancel').click()
                    artifacts = Path('.test-artifacts')
                    artifacts.mkdir(exist_ok=True)
                    page.locator('.app-header').screenshot(path=str(artifacts / 'header-context-desktop.png'))
                    for width in (320, 390, 768, 1024, 1440):
                        page.set_viewport_size({'width': width, 'height': 900})
                        page.wait_for_timeout(80)
                        assert not page.evaluate('document.documentElement.scrollWidth > innerWidth'), width
                        expect(page.locator('#header-calendar')).to_be_visible()
                        expect(page.locator('#header-clock')).to_be_visible()
                        if width == 390:
                            page.locator('.app-header').screenshot(path=str(artifacts / 'header-context-mobile.png'))
                    page.locator('#header-location-button').click()
                    page.locator('#header-location-input').fill('Surabaya')
                    page.locator('#header-location-form button[type="submit"]').click()
                    expect(page.locator('#header-location-name')).to_have_text('Surabaya')
                    page.reload()
                    expect(page.locator('#header-location-name')).to_have_text('Surabaya')
                    page.evaluate('() => { navigator.geolocation.getCurrentPosition = (success, error) => error({code: 1}); }')
                    page.locator('#header-location-button').click()
                    page.locator('#header-detect-location').click()
                    expect(page.locator('#header-location-status')).to_contain_text('Izin lokasi ditolak')
                    assert len(requests) == 1
                    page.keyboard.press('Escape')
                    expect(page.locator('#header-location-panel')).to_be_hidden()
                    assert not errors, errors
                    print('Header: WIB midnight, clock, Indonesian calendar, mocked city/denial, manual city and 5 screen sizes: OK')
                finally:
                    browser.close()
        finally:
            server.close()
            thread.join(timeout=5)


if __name__ == '__main__':
    run()
