"""Check ALL ITEM filters and SAP extraction dates in an isolated database."""
import argparse
import io
import sys
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from openpyxl import load_workbook
from playwright.sync_api import expect, sync_playwright
from waitress import create_server
from test_all_item_filters import AllItemFilterTests


def run(artifacts=None):
    fixture = AllItemFilterTests()
    fixture.setUp()
    server = create_server(fixture.app, host='127.0.0.1', port=0)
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
                page.goto(base + '/?page=fbl5n_all_item')
                expect(page.locator('.table-scroll th').nth(1)).to_have_text('No.')
                expect(page.locator('.table-scroll th').nth(2)).to_have_text('Tanggal Penarikan SAP')
                expect(page.locator('.table-scroll th').nth(3)).to_have_text('Company Code')
                filters = page.get_by_role('form', name='Filter FBL5N ALL ITEM')
                expect(filters.locator('details')).to_have_count(6)
                expect(filters).to_contain_text('Group')
                expect(filters).to_contain_text('Tanggal Penarikan SAP')
                for name, value in fixture.filters.items():
                    checkbox = filters.locator(f'input[name="{name}"][value="{value}"]')
                    checkbox.locator('xpath=ancestor::details').locator('summary').click()
                    checkbox.check()
                    checkbox.locator('xpath=ancestor::details').locator('summary').click()
                filters.get_by_role('button', name='Terapkan Filter').click()
                expect(page.locator('.table-footer')).to_contain_text('60 hasil')
                expect(page.locator('.data-select-row')).to_have_count(50)
                page.get_by_role('button', name='Pilih semua hasil (60)', exact=True).click()
                expect(page.locator('.data-selection-count')).to_have_text('60 baris dipilih')
                with page.expect_download() as pending:
                    page.get_by_role('button', name='Download Excel pilihan', exact=True).click()
                workbook = load_workbook(io.BytesIO(Path(pending.value.path()).read_bytes()))
                assert workbook.active.max_row == 61
                assert workbook.active['A1'].value == 'Tanggal Penarikan SAP'
                assert workbook.active['B1'].value == 'Company Code'
                assert workbook.active['C2'].value == '000302'
                workbook.close()
                page.get_by_role('link', name='Berikutnya', exact=False).click()
                expect(page.locator('.data-select-row')).to_have_count(10)
                expect(page.locator('.data-selection-count')).to_have_text('60 baris dipilih')
                expect(page.locator('.data-select-row:checked')).to_have_count(10)
                pdf_url = page.get_by_role('link', name='Cetak PDF', exact=True).get_attribute('href')
                response = page.request.get(base + pdf_url)
                assert response.status == 200 and response.body().startswith(b'%PDF-')
                page.get_by_role('form', name='Filter FBL5N ALL ITEM').get_by_role('link', name='Reset').click()
                expect(page.locator('.table-footer')).to_contain_text('64 hasil')
                expect(page.locator('.data-selection-count')).to_have_text('0 baris dipilih')

                page.get_by_role('link', name='+ Tambah data', exact=True).click()
                form = page.locator('#data-form')
                date_input = form.get_by_label('Tanggal Penarikan SAP', exact=True)
                expect(date_input).to_have_attribute('type', 'date')
                for label, value in {
                    'Company Code': '7900', 'Tanggal Penarikan SAP': '2026-10-22',
                    'Customer': '000302', 'Name 1': 'PT Uji & Beton',
                    'Document Number': 'SAP-DATE-UI', 'Document Type': 'DZ',
                    'Posting Date': '2026-01-15', 'Amount in local currency': '-1500.75',
                }.items():
                    form.get_by_label(label, exact=True).fill(value)
                form.get_by_role('button', name='Simpan data', exact=True).click()
                page.get_by_label('Cari data', exact=True).fill('SAP-DATE-UI')
                page.get_by_label('Cari data', exact=True).press('Enter')
                expect(page.locator('.data-select-row')).to_have_count(1)
                page.get_by_role('link', name='Edit baris', exact=False).click()
                date_input = page.locator('#data-form').get_by_label('Tanggal Penarikan SAP', exact=True)
                expect(date_input).to_have_value('2026-10-22')
                expect(page.locator('#data-form').get_by_label('Posting Date', exact=True)).to_have_value('2026-01-15')
                date_input.fill('2026-10-23')
                page.get_by_role('button', name='Simpan perubahan', exact=True).click()
                with page.expect_download() as pending:
                    page.get_by_role('link', name='Download Excel', exact=False).click()
                workbook = load_workbook(io.BytesIO(Path(pending.value.path()).read_bytes()))
                assert workbook.active.max_row == 2
                row = dict(zip(next(workbook.active.values), list(workbook.active.values)[1]))
                assert row['Tanggal Penarikan SAP'].date().isoformat() == '2026-10-23'
                assert row['Posting Date'].date().isoformat() == '2026-01-15'
                assert row['Customer'] == '000302'
                assert row['Amount in local currency'] == -1500.75
                workbook.close()
                if artifacts:
                    artifacts.mkdir(parents=True, exist_ok=True)
                    page.screenshot(path=str(artifacts / 'all-item-sap-date-desktop.png'), full_page=True)
                page.set_viewport_size({'width': 390, 'height': 844})
                assert not page.evaluate('document.documentElement.scrollWidth > innerWidth')
                if artifacts:
                    page.screenshot(path=str(artifacts / 'all-item-sap-date-mobile.png'), full_page=True)
                assert not errors, errors
                print('ALL ITEM: six filter controls, four-filter selection across pages, Excel/PDF, reset, SAP date add/edit and independent posting date: OK')
            finally:
                browser.close()
    finally:
        server.close()
        thread.join(timeout=5)
        fixture.doCleanups()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--artifacts', type=Path, help='Save desktop and mobile screenshots')
    run(parser.parse_args().artifacts)
