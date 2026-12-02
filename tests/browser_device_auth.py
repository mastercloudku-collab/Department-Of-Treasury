"""Exercise WebAuthn registration, sign-in, and recovery with a virtual authenticator."""
import sqlite3
import sys
import tempfile
import threading
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from playwright.sync_api import expect, sync_playwright
from waitress import create_server
from werkzeug.security import generate_password_hash

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import create_app


@patch('app.new_captcha_code', lambda: 'ACDEFG')
def run():
    with tempfile.TemporaryDirectory() as temporary:
        database = str(Path(temporary) / 'device.sqlite3')
        app = create_app({'TESTING': True, 'DATABASE': database, 'SECRET_KEY': 'device-test',
                          'AUTH_REQUIRED': True, 'PRODUCTION': False, 'EMAIL_WORKER_ENABLED': False})
        password = 'test-password-12345'
        with closing(sqlite3.connect(database)) as db, db:
            db.execute('INSERT INTO users (id, username, password_hash) VALUES (1, ?, ?)',
                       ('device-owner', generate_password_hash(password)))
        server = create_server(app, host='127.0.0.1', port=0, threads=4)
        thread = threading.Thread(target=server.run, daemon=True)
        thread.start()
        base = f'http://localhost:{server.effective_port}'
        try:
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(channel='msedge', headless=True)
                page = browser.new_page(viewport={'width': 390, 'height': 844})
                cdp = page.context.new_cdp_session(page)
                cdp.send('WebAuthn.enable')
                authenticator = cdp.send('WebAuthn.addVirtualAuthenticator', {'options': {
                    'protocol': 'ctap2', 'transport': 'internal', 'hasResidentKey': True,
                    'hasUserVerification': True, 'isUserVerified': True,
                }})

                def enter_password():
                    page.goto(base + '/login')
                    page.get_by_label('Nama pengguna').fill('device-owner')
                    page.get_by_label('Kata sandi', exact=True).fill(password)
                    page.get_by_label('Kode CAPTCHA').fill('ACDEFG')
                    page.get_by_role('button', name='Masuk ke SIG').click()

                enter_password()
                page.wait_for_url(base + '/')
                page.goto(base + '/account/device')
                page.get_by_label('Konfirmasi kata sandi').fill(password)
                page.get_by_role('button', name='Daftarkan perangkat ini').click()
                code = page.locator('[data-recovery-code]')
                expect(code).to_be_visible()
                recovery = code.inner_text()
                assert len(recovery) == 32

                enter_password()
                page.wait_for_url(base + '/login/device')
                denied = page.request.get(base + '/', max_redirects=0)
                assert denied.status == 303
                assert denied.headers['location'] == '/login'
                page.get_by_role('button', name='Verifikasi perangkat').click()
                page.wait_for_url(base + '/')

                cdp.send('WebAuthn.removeVirtualAuthenticator', authenticator)
                enter_password()
                page.wait_for_url(base + '/login/device')
                page.get_by_text('Gunakan kode pemulihan').click()
                page.get_by_label('Kode pemulihan', exact=True).fill(recovery)
                page.get_by_role('button', name='Pulihkan akses').click()
                page.wait_for_url(base + '/')
                with closing(sqlite3.connect(database)) as db:
                    assert db.execute('SELECT COUNT(*) FROM device_credentials').fetchone()[0] == 0
                enter_password()
                page.wait_for_url(base + '/')
                history = app.extensions['log_cache'].view('access', 'owner:1')['records']
                assert [record['event'] for record in history] == [
                    'login', 'device_recovery', 'device_pending', 'device_login',
                    'device_pending', 'device_registered', 'login',
                ]
                assert recovery not in str(history)
                browser.close()
                print('WebAuthn registration, second-factor login and one-time recovery: OK')
        finally:
            server.close()
            thread.join(timeout=5)


if __name__ == '__main__':
    run()
