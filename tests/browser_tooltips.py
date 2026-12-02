"""Verify contextual help with a mouse, keyboard, dynamic controls and touch."""
import sqlite3
import sys
import tempfile
import threading
from contextlib import closing
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app import create_app
from playwright.sync_api import expect, sync_playwright
from waitress import create_server


def run():
    artifacts = ROOT / '.test-artifacts'
    artifacts.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory() as temporary:
        database = str(Path(temporary) / 'tooltips.sqlite3')
        app = create_app({'DATABASE': database, 'SECRET_KEY': 'tooltip-browser-tests',
                          'TESTING': True, 'AUTH_REQUIRED': False, 'PRODUCTION': False,
                          'EMAIL_WORKER_ENABLED': False})
        with closing(sqlite3.connect(database)) as db, db:
            db.execute("INSERT INTO users(id,username,password_hash) VALUES(1,'test-owner','unused-test-hash')")
        server = create_server(app, host='127.0.0.1', port=0, threads=8)
        thread = threading.Thread(target=server.run, daemon=True)
        thread.start()
        base = f'http://127.0.0.1:{server.effective_port}'
        errors = []
        try:
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(channel='msedge', headless=True)
                page = browser.new_page(viewport={'width': 1440, 'height': 1000})
                page.on('pageerror', lambda error: errors.append(str(error)))
                page.goto(base + '/?page=transactions')
                sidebar = page.locator('#app-sidebar')
                if sidebar.is_hidden():
                    page.locator('#sidebar-toggle').click()
                dashboard = sidebar.get_by_role('link', name='Dashboard', exact=True)
                dashboard.evaluate("el => el.setAttribute('aria-describedby', 'existing-help')")
                tip = page.locator('#sig-help-tooltip')
                dashboard.hover()
                expect(tip).to_be_visible()
                expect(tip).to_contain_text('Ringkasan piutang')
                expect(dashboard).to_have_attribute('aria-describedby', 'existing-help sig-help-tooltip')
                tip.hover()
                page.wait_for_timeout(200)
                expect(tip).to_be_visible()
                page.screenshot(path=str(artifacts / 'tooltips-desktop.png'), full_page=True)
                page.keyboard.press('Escape')
                expect(tip).to_be_hidden()
                expect(sidebar).to_be_visible()
                expect(dashboard).to_have_attribute('aria-describedby', 'existing-help')
                page.keyboard.press('Tab')
                dashboard.focus()
                expect(tip).to_be_visible()
                expect(dashboard).to_be_focused()
                page.keyboard.press('Escape')
                print('Tooltips: contextual menu help, hoverable content, keyboard focus and Escape OK', flush=True)

                page.goto(base + '/?page=fbl5n_open_item')
                template = page.get_by_role('link', name='Unduh template', exact=True)
                template.hover()
                expect(tip).to_contain_text('susunan kolom dan petunjuk')
                page.keyboard.press('Escape')
                page.get_by_role('button', name='Cara menggunakan bantuan').click()
                expect(tip).to_contain_text('Di HP')
                for width in (320, 390, 768):
                    page.set_viewport_size({'width': width, 'height': 900})
                    assert not page.evaluate('document.documentElement.scrollWidth > innerWidth'), width
                page.set_viewport_size({'width': 1440, 'height': 1000})
                page.evaluate('''() => {
                    const button = document.createElement('button');
                    button.id = 'dynamic-tooltip-test'; button.title = 'Penjelasan tombol baru';
                    button.textContent = 'Contoh'; document.querySelector('.heading').append(button);
                }''')
                dynamic = page.locator('#dynamic-tooltip-test')
                dynamic.hover()
                expect(tip).to_have_text('Penjelasan tombol baru')
                page.mouse.move(1, 1)
                expect(tip).to_be_hidden()
                dynamic.hover()
                expect(tip).to_have_text('Penjelasan tombol baru')
                dynamic.evaluate("el => el.dataset.tooltip = '<b>teks biasa</b>'")
                page.mouse.move(1, 1)
                dynamic.hover()
                expect(tip).to_have_text('<b>teks biasa</b>')
                expect(tip.locator('b')).to_have_count(0)
                print('Tooltips: template instructions, responsive layout and dynamic plain-text content OK', flush=True)
                page.goto(base + '/login')
                page.keyboard.press('Tab')
                page.get_by_label('Nama pengguna').focus()
                expect(tip).to_contain_text('nama pengguna akun')
                page.close()

                context = browser.new_context(is_mobile=True, has_touch=True, viewport={'width': 390, 'height': 844})
                mobile = context.new_page()
                mobile.on('pageerror', lambda error: errors.append(str(error)))
                mobile.goto(base + '/?page=transactions')
                mobile.get_by_role('button', name='Cara menggunakan bantuan').tap()
                mobile_tip = mobile.locator('#sig-help-tooltip')
                expect(mobile_tip).to_be_visible()
                expect(mobile_tip).to_contain_text('Di HP')
                box = mobile_tip.bounding_box()
                assert box['x'] >= 0 and box['x'] + box['width'] <= 390
                mobile.locator('#sidebar-toggle').tap()
                expect(mobile.locator('#app-sidebar')).to_have_css('transform', 'matrix(1, 0, 0, 1, 0, 0)')
                link = mobile.locator('#app-sidebar').get_by_role('link', name='Dashboard', exact=True)
                box = link.bounding_box()
                session = context.new_cdp_session(mobile)
                session.send('Input.dispatchTouchEvent', {'type': 'touchStart', 'touchPoints': [{'x': box['x'] + box['width']/2, 'y': box['y'] + box['height']/2}]})
                mobile.wait_for_timeout(700)
                expect(mobile_tip).to_be_visible()
                expect(mobile_tip).to_contain_text('Ringkasan piutang')
                session.send('Input.dispatchTouchEvent', {'type': 'touchEnd', 'touchPoints': []})
                mobile.wait_for_timeout(200)
                assert mobile.url == base + '/?page=transactions', mobile.url
                expect(mobile_tip).to_be_visible()
                mobile.screenshot(path=str(artifacts / 'tooltips-mobile.png'), full_page=True)
                destination = link.get_attribute('href')
                link.tap()
                mobile.wait_for_url(base + destination)
                assert not errors, errors
                context.close()
                browser.close()
                print('Tooltips: mobile help, long press without navigation and normal tap navigation OK', flush=True)
        finally:
            server.close()
            thread.join(timeout=5)


if __name__ == '__main__':
    run()
