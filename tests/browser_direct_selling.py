"""Check monitoring filters, pagination, safe text and read-only access in Edge."""
import json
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

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app import create_app


@patch('app.new_captcha_code', lambda: 'ACDEFG')
def run():
    with tempfile.TemporaryDirectory() as temporary:
        database = str(Path(temporary) / 'browser.sqlite3')
        app = create_app({'TESTING': True, 'AUTH_REQUIRED': False,
                          'DATABASE': database, 'SECRET_KEY': 'browser-monitoring-tests'})
        columns = ['Customer', 'Customer Name', 'Document Number', 'Amount in Local Currency',
                   'Local Currency', 'Net Due Date', 'Clearing Date', 'Status']
        with closing(sqlite3.connect(database)) as db, db:
            for dataset in ('fbl5n_open_item', 'fbl5n_all_item'):
                db.execute('UPDATE data_sets SET columns_json=? WHERE dataset=?', (json.dumps(columns), dataset))
            for index in range(27):
                values = ['001', '<img src=x onerror=alert(1)>', f'INV-{index:02}', 10, 'IDR', '2026-10-01', '', 'open']
                db.execute('INSERT INTO data_items(dataset,values_json) VALUES (?,?)', ('fbl5n_open_item', json.dumps(values)))
            db.execute('INSERT INTO data_items(dataset,values_json) VALUES (?,?)', ('fbl5n_all_item',
                       json.dumps(['001', 'Customer', 'CLEARED-1', 50, 'IDR', '', '2026-11-02', 'cleared'])))
            db.execute('''INSERT INTO access_authorizations(otorisasi,akses,user_name,password_hash)
                VALUES ('STAFF','HANYA MELIHAT','viewer',?)''', (generate_password_hash('test-password-123'),))
        server = create_server(app, host='127.0.0.1', port=0, threads=8)
        thread = threading.Thread(target=server.run, daemon=True)
        thread.start()
        base = f'http://127.0.0.1:{server.effective_port}'
        try:
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(channel='msedge', headless=True)
                page = browser.new_page(viewport={'width': 1440, 'height': 1000})
                errors = []
                page.on('pageerror', lambda error: errors.append(str(error)))
                # Compile every first-party script, including ones outside this page.
                scripts = {path.name: path.read_text(encoding='utf-8') for path in (ROOT / 'static').glob('*.js')}
                page.evaluate('''(scripts) => {
                    for (const [name, source] of Object.entries(scripts)) {
                        // import.meta is valid in the two scripts loaded as modules.
                        try { new Function(source.replaceAll('import.meta', '({url: ""})')); }
                        catch (error) { throw new Error(name + ': ' + error.message); }
                    }
                }''', scripts)
                page.goto(base + '/?page=direct_selling&period=2026-11')
                expect(page.locator('#ds-dashboard')).to_have_attribute('aria-busy', 'false')
                expect(page.locator('#ds-period')).to_have_value('2026-11')
                expect(page.locator('#ds-report-rows tr')).to_have_count(28)
                expect(page.locator('#ds-report-rows img')).to_have_count(0)
                page.locator('#ds-report-page-size').select_option('25')
                page.locator('#ds-report-search button').click()
                expect(page.locator('#ds-report-rows tr')).to_have_count(25)
                page.locator('#ds-report-next').click()
                expect(page.locator('#ds-report-info')).to_contain_text('Halaman 2 dari 2')
                expect(page.locator('#ds-report-rows tr')).to_have_count(3)
                page.locator('#ds-report-prev').click()
                expect(page.locator('#ds-report-info')).to_contain_text('Halaman 1 dari 2')
                page.locator('#ds-query').fill('CLEARED-1')
                page.locator('#ds-report-source').select_option('fbl5n_all_item')
                page.locator('#ds-report-search button').click()
                expect(page.locator('#ds-report-rows tr')).to_have_count(1)
                expect(page.locator('#ds-report-rows')).to_contain_text('CLEARED-1')
                page.locator('#ds-query').fill('missing')
                page.locator('#ds-report-search button').click()
                expect(page.locator('#ds-report-rows')).to_contain_text('Belum ada data yang sesuai')
                for width in (320, 768, 1440):
                    page.set_viewport_size({'width': width, 'height': 1000})
                    assert not page.evaluate('document.documentElement.scrollWidth > innerWidth'), width
                app.config['AUTH_REQUIRED'] = True
                page.goto(base + '/login')
                page.get_by_label('Nama pengguna').fill('viewer')
                page.get_by_label('Kata sandi', exact=True).fill('test-password-123')
                page.get_by_label('Kode CAPTCHA').fill('ACDEFG')
                page.get_by_role('button', name='Masuk ke SIG').click()
                page.wait_for_url(base + '/')
                expect(page.locator('#ds-dashboard')).to_have_attribute('aria-busy', 'false')
                expect(page.locator('#ds-target-save')).to_be_disabled()
                csrf = page.locator('#ds-dashboard').get_attribute('data-csrf')
                response = page.request.post(base + '/ds-dashboard/target', form={
                    'csrf': csrf, 'period': '2026-11', 'currency': 'IDR', 'target': '100', 'revision': '0'})
                assert response.status == 403
                assert not errors, errors
                browser.close()
                print('Direct Selling: filters, pagination, safe rendering, responsive layout, read-only access and JS syntax OK')
        finally:
            server.close()
            server.task_dispatcher.shutdown()
            thread.join(timeout=5)


if __name__ == '__main__':
    run()
