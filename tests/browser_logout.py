"""Verify shared logout confirmation, cancellation, dirty state and mobile focus."""
import sqlite3
import sys
import tempfile
import threading
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app import create_app
from playwright.sync_api import expect, sync_playwright
from waitress import create_server
from werkzeug.security import generate_password_hash


@patch('app.new_captcha_code', lambda: 'ACDEFG')
def run():
    artifacts = ROOT / '.test-artifacts'
    artifacts.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory() as temporary:
        database = str(Path(temporary) / 'logout.sqlite3')
        app = create_app({'DATABASE': database, 'SECRET_KEY': 'isolated-logout-ui-test',
                          'TESTING': True, 'PRODUCTION': False, 'EMAIL_WORKER_ENABLED': False})
        with closing(sqlite3.connect(database)) as db, db:
            db.execute('INSERT INTO users(id,username,password_hash) VALUES(1,?,?)',
                       ('qa-owner', generate_password_hash('qa-password-12345')))
        server = create_server(app, host='127.0.0.1', port=0, threads=8)
        thread = threading.Thread(target=server.run, daemon=True)
        thread.start()
        base = f'http://127.0.0.1:{server.effective_port}'
        try:
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(channel='msedge', headless=True)
                page = browser.new_page(viewport={'width': 1440, 'height': 1000})
                errors, logout_requests = [], []
                page.on('pageerror', lambda error: errors.append(str(error)))
                page.on('request', lambda request: logout_requests.append(request.url)
                        if request.method == 'POST' and urlsplit(request.url).path == '/logout' else None)
                page.goto(base + '/login')
                page.get_by_label('Nama pengguna').fill('qa-owner')
                page.get_by_label('Kata sandi', exact=True).fill('qa-password-12345')
                page.get_by_label('Kode CAPTCHA').fill('ACDEFG')
                page.get_by_role('button', name='Masuk ke SIG', exact=True).click()
                page.wait_for_url(base + '/')
                page.goto(base + '/?page=transactions')
                sidebar = page.locator('#app-sidebar')
                if sidebar.is_hidden():
                    page.locator('#sidebar-toggle').click()
                sidebar_exit = sidebar.get_by_role('button', name='Keluar', exact=True)
                header_exit = page.locator('.app-header').get_by_role('button', name='Keluar', exact=True)
                dialog = page.get_by_role('dialog', name='Keluar dari SIG?')
                expect(sidebar_exit).to_be_visible()
                sidebar.locator('.sidebar-bottom').screenshot(path=str(artifacts / 'logout-sidebar.png'))
                sidebar_exit.click()
                expect(dialog).to_be_visible()
                expect(dialog.get_by_role('button', name='Batal', exact=True)).to_be_focused()
                expect(dialog.locator('[data-logout-unsaved]')).to_be_hidden()
                assert not logout_requests
                dialog.get_by_role('button', name='Batal', exact=True).click()
                expect(dialog).to_be_hidden()
                expect(sidebar_exit).to_be_focused()
                assert page.url == base + '/?page=transactions'
                sidebar_exit.click()
                page.keyboard.press('Escape')
                expect(dialog).to_be_hidden()
                expect(sidebar).to_be_visible()
                sidebar_exit.click()
                page.mouse.click(5, 5)
                expect(dialog).to_be_hidden()
                assert not logout_requests
                print('Logout: sidebar button, cancel, Escape and backdrop preserve the session OK', flush=True)

                header_exit.click()
                expect(dialog).to_be_visible()
                expect(dialog).to_have_css('opacity', '1')
                page.screenshot(path=str(artifacts / 'logout-dialog-desktop.png'), full_page=True)
                dialog.get_by_role('button', name='Batal', exact=True).click()
                print('Logout: header and sidebar share confirmation OK', flush=True)

                page.evaluate("window.sigSetUnsavedChanges('logout-test', true)")
                page.set_viewport_size({'width': 390, 'height': 844})
                page.locator('#sidebar-toggle').click()
                expect(sidebar_exit).to_be_visible()
                sidebar_exit.click()
                expect(dialog.locator('[data-logout-unsaved]')).to_be_visible()
                expect(dialog.get_by_role('button', name='Batal', exact=True)).to_be_focused()
                page.keyboard.press('Tab')
                expect(dialog.get_by_role('button', name='Ya, keluar', exact=True)).to_be_focused()
                page.keyboard.press('Escape')
                expect(dialog).to_be_hidden()
                expect(sidebar).to_be_visible()
                assert not logout_requests
                sidebar_exit.click()
                expect(dialog).to_have_css('opacity', '1')
                assert not page.evaluate('document.documentElement.scrollWidth > innerWidth')
                page.screenshot(path=str(artifacts / 'logout-dialog-mobile.png'), full_page=True)
                print('Logout: mobile sidebar, modal focus and unsaved-changes warning OK', flush=True)
                dialog.get_by_role('button', name='Ya, keluar', exact=True).click()
                page.wait_for_url(base + '/login')
                assert len(logout_requests) == 1, logout_requests
                page.goto(base + '/?page=transactions')
                page.wait_for_url(base + '/login')
                assert not errors, errors
                browser.close()
                print('Logout: confirmation submits once and ends authenticated session OK', flush=True)
        finally:
            server.close()
            thread.join(timeout=5)


if __name__ == '__main__':
    run()
