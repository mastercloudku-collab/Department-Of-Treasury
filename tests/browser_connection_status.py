"""Check measured connection status, failures, traffic limits and header layout."""
import re
import sys
import tempfile
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import create_app
from playwright.sync_api import expect, sync_playwright
from waitress import create_server


def run():
    with tempfile.TemporaryDirectory() as temporary:
        app = create_app({'TESTING': True, 'DATABASE': str(Path(temporary) / 'connection.sqlite3'),
                          'SECRET_KEY': 'browser-connection', 'AUTH_REQUIRED': False})
        server = create_server(app, host='127.0.0.1', port=0, threads=8)
        thread = threading.Thread(target=server.run, daemon=True)
        thread.start()
        base = f'http://127.0.0.1:{server.effective_port}'
        artifacts = Path('.test-artifacts')
        artifacts.mkdir(exist_ok=True)
        try:
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(channel='msedge', headless=True)
                context = browser.new_context(viewport={'width': 1440, 'height': 1000})
                page = context.new_page()
                errors, downloads = [], []
                page.on('pageerror', lambda error: errors.append(str(error)))
                page.on('request', lambda request: downloads.append(request.url) if '/connection/download' in request.url else None)
                page.goto(base + '/?page=transactions')
                label = page.locator('#header-connection-label')
                healthy = re.compile(r'^(Lancar|Cukup|Lambat)$')
                expect(label).to_have_text(healthy)
                expect(page.locator('#header-connection-speed')).to_contain_text('≈')
                assert len(downloads) == 1
                page.reload()
                expect(label).to_have_text(healthy)
                assert len(downloads) == 1, 'Navigation must reuse the recent speed measurement'
                page.locator('#header-connection-button').click()
                expect(page.locator('#header-connection-panel')).to_be_visible()
                expect(page.locator('#header-connection-scope')).to_contain_text('Mode lokal')
                page.locator('#header-connection-test').click()
                expect(page.locator('#header-connection-test')).to_be_enabled()
                assert len(downloads) == 2
                page.locator('.app-header').screenshot(path=str(artifacts / 'connection-header-desktop.png'))

                for width in (320, 390, 768, 1024, 1440):
                    page.set_viewport_size({'width': width, 'height': 900})
                    expect(page.locator('#header-clock')).to_be_visible()
                    expect(page.locator('#header-connection-button')).to_be_visible()
                    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'), width
                    bounds = page.locator('#header-connection-panel').bounding_box()
                    assert bounds['x'] >= 0 and bounds['x'] + bounds['width'] <= width + 1, (width, bounds)
                    if width == 390:
                        page.locator('.app-header').screenshot(path=str(artifacts / 'connection-header-mobile.png'))
                page.keyboard.press('Escape')
                expect(page.locator('#header-connection-panel')).to_be_hidden()
                page.locator('#header-connection-button').click()

                mode = {'ping': 'normal', 'download': 'normal'}

                def ping(route):
                    if mode['ping'] == 'slow':
                        time.sleep(.9)
                    if mode['ping'] == 'malformed':
                        route.fulfill(status=200, content_type='application/json', body='{"status":"ok"}')
                    elif mode['ping'] == 'login':
                        route.fulfill(status=303, headers={'Location': '/login'}, body='')
                    else:
                        route.continue_()

                def download(route):
                    if mode['download'] == 'invalid':
                        route.fulfill(status=200, headers={'X-Connection-Probe': 'sig-connection-v1'}, body=b'not-a-speed-sample')
                    else:
                        route.continue_()

                page.route('**/connection/ping', ping)
                page.route('**/connection/download', download)
                mode['ping'] = 'slow'
                page.locator('#header-connection-test').click()
                expect(label).to_have_text('Lambat')
                expect(page.locator('.connection-bars')).to_have_attribute('data-level', '1')
                mode['ping'] = 'malformed'
                page.locator('#header-connection-test').click()
                expect(label).to_have_text('Terputus')
                expect(page.locator('#header-connection-speed')).to_have_text('— Mbps')
                mode['ping'] = 'login'
                page.locator('#header-connection-test').click()
                expect(label).to_have_text('Masuk ulang')
                mode['ping'] = 'normal'
                mode['download'] = 'invalid'
                page.locator('#header-connection-test').click()
                expect(label).to_have_text('Perlu dicek')
                expect(page.locator('#header-connection-speed')).to_have_text('— Mbps')
                count = len(downloads)
                page.reload()
                expect(label).to_have_text('Perlu dicek')
                assert len(downloads) == count, 'Failed speed attempts must also respect the automatic interval'
                context.set_offline(True)
                expect(label).to_have_text('Offline')
                mode['download'] = 'normal'
                context.set_offline(False)
                expect(label).to_have_text('Perlu dicek')

                clock_page = context.new_page()
                clock_page.on('pageerror', lambda error: errors.append(str(error)))
                clock_page.clock.install()
                clock_page.add_init_script('''
                    window.__probeCounts = {ping: 0, download: 0};
                    const realFetch = window.fetch.bind(window);
                    window.fetch = (url, options) => {
                        if (String(url).includes('/connection/ping')) ++window.__probeCounts.ping;
                        if (String(url).includes('/connection/download')) ++window.__probeCounts.download;
                        return realFetch(url, options);
                    };
                    Object.defineProperty(document, 'hidden', {configurable: true, get: () => Boolean(window.__forceHidden)});
                ''')
                clock_page.goto(base + '/?page=log_cache')
                expect(clock_page.locator('#header-connection-label')).to_have_text(healthy)
                clock_page.clock.fast_forward(30000)
                expect(clock_page.locator('#header-connection-test')).to_be_enabled()
                assert clock_page.evaluate('window.__probeCounts.ping') == 2
                assert clock_page.evaluate('window.__probeCounts.download') == 1
                clock_page.evaluate("window.__forceHidden = true; document.dispatchEvent(new Event('visibilitychange'))")
                clock_page.clock.fast_forward(60000)
                assert clock_page.evaluate('window.__probeCounts.ping') == 2
                clock_page.evaluate("window.__forceHidden = false; document.dispatchEvent(new Event('visibilitychange'))")
                expect(clock_page.locator('#header-connection-test')).to_be_enabled()
                assert clock_page.evaluate('window.__probeCounts.ping') == 3
                clock_page.clock.fast_forward(300000)
                expect(clock_page.locator('#header-connection-test')).to_be_enabled()
                assert clock_page.evaluate('window.__probeCounts.download') == 2
                assert not errors, errors
                browser.close()
                print('Connection indicator: real sample, cached navigation, slow/offline/expired/malformed responses, traffic intervals, hidden tab, five viewport sizes: OK')
        finally:
            server.close()
            thread.join(timeout=5)


if __name__ == '__main__':
    run()
