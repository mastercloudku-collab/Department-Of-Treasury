"""Check ALL ITEM SAP date preview, cancellation and confirmed deletion in Edge."""
import sys
import threading
from pathlib import Path

from playwright.sync_api import expect, sync_playwright
from waitress import create_server

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from test_sap_date_delete import SAPDateDeleteTests


def run():
    fixture = SAPDateDeleteTests()
    fixture.setUp()
    server = create_server(fixture.app, host='127.0.0.1', port=0, threads=8)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    base = f'http://127.0.0.1:{server.effective_port}'
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(channel='msedge', headless=True)
            try:
                page = browser.new_page(viewport={'width': 1440, 'height': 1000})
                errors = []
                page.on('pageerror', lambda error: errors.append(str(error)))
                page.goto(base + '/?page=fbl5n_all_item&q=KEEP')
                panel = page.locator('.clearing-date-delete')
                expect(panel.get_by_role('heading')).to_have_text('Hapus berdasarkan Tanggal Penarikan SAP')
                expect(panel.locator('select option')).to_have_count(3)
                expect(panel.locator('option[value="2026-10-31"]')).to_have_text('31-Oct-2026 · 57 baris')
                expect(panel.get_by_role('button', name='Hapus 57 baris')).to_have_count(0)
                panel.get_by_label('Tanggal Penarikan SAP', exact=True).select_option('2026-10-31')
                panel.get_by_role('button', name='Lihat jumlah', exact=True).click()
                expect(panel.locator('.clearing-date-preview')).to_contain_text('57 baris cocok')
                expect(page.locator('.data-select-row')).to_have_count(3)
                before = fixture.records()
                page.once('dialog', lambda dialog: dialog.dismiss())
                panel.get_by_role('button', name='Hapus 57 baris', exact=True).click()
                assert fixture.records() == before
                for width in (320, 390, 1440):
                    page.set_viewport_size({'width': width, 'height': 1000})
                    assert not page.evaluate('document.documentElement.scrollWidth > innerWidth'), width
                artifacts = Path(__file__).resolve().parents[1] / '.test-artifacts'
                artifacts.mkdir(exist_ok=True)
                panel.screenshot(path=str(artifacts / 'all-item-sap-date-delete.png'))
                page.once('dialog', lambda dialog: dialog.accept())
                panel.get_by_role('button', name='Hapus 57 baris', exact=True).click()
                expect(page.get_by_text('57 baris dengan Tanggal Penarikan SAP 2026-10-31 berhasil dihapus.', exact=True)).to_be_visible()
                expect(panel.get_by_role('button', name='Hapus 57 baris')).to_have_count(0)
                assert len(fixture.records()) == 3
                assert len(fixture.records('fbl5n_open_item')) == 1
                assert not errors, errors
                print('ALL ITEM SAP date deletion: global counts, preview, cancel, confirm, dataset isolation and mobile layout OK')
            finally:
                browser.close()
    finally:
        server.close()
        server.task_dispatcher.shutdown()
        thread.join(timeout=5)
        fixture.doCleanups()


if __name__ == '__main__':
    run()
