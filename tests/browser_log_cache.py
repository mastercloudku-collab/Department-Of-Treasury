"""Exercise maintenance controls and responsive layout with isolated business data."""
import sqlite3
import sys
import tempfile
import threading
from contextlib import closing
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import create_app
from playwright.sync_api import sync_playwright
from waitress import create_server


def run():
    with tempfile.TemporaryDirectory() as temporary:
        database = str(Path(temporary) / 'browser.sqlite3')
        app = create_app({'DATABASE': database, 'SECRET_KEY': 'browser-maintenance',
                          'TESTING': True, 'AUTH_REQUIRED': False})
        with closing(sqlite3.connect(database)) as db:
            with db:
                db.execute('''INSERT INTO transactions(date,description,type,category,amount)
                    VALUES ('2026-11-04','Preserved transaction','income','Penjualan',456)''')
        server = create_server(app, host='127.0.0.1', port=0)
        thread = threading.Thread(target=server.run, daemon=True)
        thread.start()
        base = f'http://127.0.0.1:{server.effective_port}'
        artifacts = Path(__file__).resolve().parents[1] / '.test-artifacts'
        artifacts.mkdir(exist_ok=True)
        try:
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(channel='msedge', headless=True)
                page = browser.new_page(viewport={'width': 1440, 'height': 1000})
                errors = []
                page.on('pageerror', lambda error: errors.append(str(error)))
                page.goto(base + '/?page=transactions')
                if not page.locator('#app-sidebar').is_visible():
                    page.locator('#sidebar-toggle').click()
                page.locator('#app-sidebar').get_by_role('link', name='Log & Cache', exact=True).click()
                page.wait_for_url('**/?page=log_cache')
                assert page.get_by_role('heading', name='Log & Cache', exact=True).is_visible()
                assert page.locator('#app-sidebar a[aria-current="page"]').inner_text() == 'Log & Cache'
                assert page.locator('.maintenance-history tbody').inner_text().find('Transaksi') >= 0
                page.screenshot(path=str(artifacts / 'log-cache-desktop.png'), full_page=True)

                page.once('dialog', lambda dialog: dialog.dismiss())
                page.get_by_role('button', name='Bersihkan cache', exact=True).click()
                assert 'Bersihkan cache aplikasi:' not in page.locator('.maintenance-history tbody').inner_text()
                page.once('dialog', lambda dialog: dialog.accept())
                page.get_by_role('button', name='Bersihkan cache', exact=True).click()
                page.wait_for_url('**/?page=log_cache')
                page.get_by_text('Cache aplikasi berhasil dibersihkan.', exact=False).wait_for()
                assert 'Bersihkan cache aplikasi:' in page.locator('.maintenance-history tbody').inner_text()

                page.once('dialog', lambda dialog: dialog.accept())
                page.get_by_role('button', name='Hapus log', exact=True).click()
                page.get_by_text('Riwayat log dihapus.', exact=False).wait_for()
                assert page.locator('.maintenance-history tbody tr').count() == 1
                assert 'Hapus riwayat log' in page.locator('.maintenance-history tbody').inner_text()
                assert page.request.get(base + '/unknown-maintenance-test').status == 404
                page.get_by_role('link', name='Bermasalah', exact=True).click()
                page.wait_for_url(base + '/?page=log_cache&log_filter=errors')
                assert page.locator('.maintenance-history tbody tr').count() == 1
                assert '404' in page.locator('.maintenance-history tbody').inner_text()
                page.set_viewport_size({'width': 390, 'height': 844})
                page.wait_for_timeout(200)
                assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'), 'Mobile page overflow'
                assert page.get_by_role('button', name='Bersihkan cache', exact=True).is_visible()
                page.screenshot(path=str(artifacts / 'log-cache-mobile.png'), full_page=True)
                assert not errors, errors
                browser.close()
            with closing(sqlite3.connect(database)) as db:
                assert db.execute('SELECT description,amount FROM transactions').fetchall() == [('Preserved transaction', 456)]
            print('Log & Cache browser checks passed: navigation, confirmation, cleanup, filter, desktop/mobile, data preservation.')
        finally:
            server.close()
            thread.join(timeout=5)


if __name__ == '__main__':
    run()
