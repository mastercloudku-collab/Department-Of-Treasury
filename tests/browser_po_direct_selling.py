"""Exercise PO Direct Selling spreadsheet editing and Excel in Microsoft Edge.

Run with ``.venv/Scripts/python.exe tests/browser_po_direct_selling.py``.
Records are written only to an isolated temporary SQLite database.
"""
import argparse
import io
import re
import sys
import tempfile
import threading
from decimal import Decimal
from pathlib import Path

from openpyxl import load_workbook
from playwright.sync_api import expect, sync_playwright
from waitress import create_server

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import create_app


def displayed_number(locator):
    value = locator.evaluate("element => element.tagName === 'INPUT' ? element.value : element.textContent")
    value = re.sub(r'[^0-9,.-]', '', value)
    if ',' in value:
        value = value.replace('.', '').replace(',', '.')
    elif re.fullmatch(r'-?\d{1,3}(\.\d{3})+', value):
        value = value.replace('.', '')
    return Decimal(value or '0')


def run(screenshot=None):
    with tempfile.TemporaryDirectory() as temporary:
        app = create_app({
            'DATABASE': str(Path(temporary) / 'po-browser.sqlite3'),
            'SECRET_KEY': 'po-browser-test', 'TESTING': True,
            'AUTH_REQUIRED': False,
        })
        server = create_server(app, host='127.0.0.1', port=0)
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
                    page.goto(base + '/?page=po_direct_selling')
                    expect(page.locator('#po-sheet')).to_be_visible()
                    expect(page.locator('a[aria-current="page"]')).to_have_text('PO Direct Selling')
                    rows = page.locator('#po-body tr[data-row]')
                    expect(rows).to_have_count(5)
                    page.locator('#po-add-row').click()
                    expect(rows).to_have_count(6)
                    rows.last.locator('[data-delete-row]').click()
                    expect(rows).to_have_count(5)

                    def cell(row, field):
                        return rows.nth(row).locator(f'input[data-field="{field}"]')

                    def computed(row, field):
                        return rows.nth(row).locator(f'output[data-computed="{field}"]')

                    def paste(row, field, payload):
                        cell(row, field).evaluate("""(element, value) => {
                            const clipboard = new DataTransfer();
                            clipboard.setData('text/plain', value);
                            element.dispatchEvent(new ClipboardEvent('paste', {
                                bubbles: true, cancelable: true, clipboardData: clipboard
                            }));
                        }""", payload)

                    def save():
                        with page.expect_response(lambda response: response.url.endswith('/po-direct-selling/save')
                                                  and response.request.method == 'POST') as pending:
                            page.locator('#po-save').click()
                        response = pending.value
                        assert response.status == 200, response.text()
                        expect(page.locator('#po-status')).to_contain_text(re.compile('simpan', re.I))
                        return response.json()

                    values = {
                        'soldto': '0030350', 'tanggal_input_jaminan': '10 Mei 2026',
                        'tanggal_spb_po': '2026-05-10',
                        'nomor_spb_po': 'KU.08.02/WB-4B.0745/2025',
                        'jenis_material': 'SEMEN CURAH', 'spesifikasi': 'TYPE 1',
                        'volume_po': '500,00', 'harga_satuan': 'Rp1.235.000',
                    }
                    for field, value in values.items():
                        cell(0, field).fill(value)
                    expected = {
                        'harga_jual': '617500000', 'dpp': '566041666.67',
                        'ppn': '67925000', 'nilai_total_spb': '685425000',
                    }
                    for field, value in expected.items():
                        assert displayed_number(computed(0, field)) == Decimal(value), (field, computed(0, field).text_content())
                    expect(rows.nth(0).locator('input[data-field]')).to_have_count(8)
                    expect(rows.nth(0).locator('output[data-computed]')).to_have_count(6)
                    assert displayed_number(computed(0, 'quantity_terpakai')) == Decimal('0')
                    assert displayed_number(computed(0, 'sisa_po')) == Decimal('500')
                    print('Manual inputs, Indonesian dates and screenshot calculations: OK')

                    # Full A-M rows include the Excel number and computed columns.
                    # Computed cells supplied by a paste must never replace formulas.
                    payload = '\n'.join([
                        '\t'.join(['2', '30350', '10 Mei 2026', '10 Mei 2026',
                                   'KU.08.02/WB-4B.0834/2025', 'SEMEN CURAH', 'TYPE 1',
                                   '1.000,00', 'Rp750.000', '999', '999', '999', '999']),
                        '\t'.join(['3', '30350', '10 Mei 2026', '10 Mei 2026',
                                   'KU.08.02/WB-4B.0874/2025', 'SEMEN CURAH', 'TYPE 1',
                                   '860,00', 'Rp750.000', '999', '999', '999', '999']),
                    ])
                    paste(1, 'soldto', payload)
                    expect(cell(1, 'nomor_spb_po')).to_have_value('KU.08.02/WB-4B.0834/2025')
                    expect(cell(2, 'nomor_spb_po')).to_have_value('KU.08.02/WB-4B.0874/2025')
                    assert displayed_number(computed(1, 'harga_jual')) == Decimal('750000000')
                    assert displayed_number(computed(2, 'ppn')) == Decimal('70950000')
                    totals = {
                        'volume_po': '2360', 'harga_satuan': '2735000',
                        'harga_jual': '2012500000', 'dpp': '1844791666.67',
                        'ppn': '221375000', 'nilai_total_spb': '2233875000',
                    }
                    for field, amount in totals.items():
                        assert displayed_number(page.locator(f'#po-total [data-total="{field}"]')) == Decimal(amount), field
                    cell(0, 'soldto').focus()
                    page.keyboard.press('Tab')
                    expect(cell(0, 'tanggal_input_jaminan')).to_be_focused()
                    cell(0, 'soldto').focus()
                    page.keyboard.press('Enter')
                    expect(cell(1, 'soldto')).to_be_focused()
                    saved = save()
                    assert len(saved['rows']) == 3, saved
                    page.reload()
                    expect(cell(0, 'soldto')).to_have_value('0030350')
                    expect(cell(0, 'tanggal_input_jaminan')).to_have_value('2026-05-10')
                    expect(cell(2, 'nomor_spb_po')).to_have_value('KU.08.02/WB-4B.0874/2025')
                    print('Full Excel row paste, totals, keyboard navigation and save/reload: OK')

                    with page.expect_download() as pending_download:
                        page.locator('#po-download').click()
                    downloaded = pending_download.value
                    assert downloaded.suggested_filename.endswith('.xlsx')
                    export_path = Path(temporary) / 'exported-po.xlsx'
                    downloaded.save_as(export_path)
                    workbook = load_workbook(io.BytesIO(export_path.read_bytes()))
                    assert workbook.active.max_column == 15
                    assert workbook.active['B2'].value == '0030350'
                    assert workbook.active['E2'].value == 'KU.08.02/WB-4B.0745/2025'
                    workbook.close()
                    if screenshot:
                        screenshot.parent.mkdir(parents=True, exist_ok=True)
                        page.screenshot(path=str(screenshot), full_page=True)

                    cell(0, 'volume_po').fill('2,5')
                    cell(0, 'harga_satuan').fill('120000')
                    assert displayed_number(computed(0, 'harga_jual')) == Decimal('300000')
                    assert displayed_number(computed(0, 'dpp')) == Decimal('275000')
                    assert displayed_number(computed(0, 'ppn')) == Decimal('33000')
                    save()
                    page.reload()
                    assert displayed_number(cell(0, 'volume_po')) == Decimal('2.5')
                    assert displayed_number(computed(0, 'nilai_total_spb')) == Decimal('333000')
                    print('Existing PO edits persist and recalculate automatically: OK')

                    page.once('dialog', lambda dialog: dialog.dismiss())
                    rows.nth(1).locator('[data-delete-row]').click()
                    expect(cell(1, 'nomor_spb_po')).to_have_value('KU.08.02/WB-4B.0834/2025')
                    page.once('dialog', lambda dialog: dialog.accept())
                    rows.nth(1).locator('[data-delete-row]').click()
                    saved = save()
                    assert len(saved['rows']) == 2
                    page.reload()
                    expect(cell(1, 'nomor_spb_po')).to_have_value('KU.08.02/WB-4B.0874/2025')

                    page.locator('#po-import-file').set_input_files(export_path)
                    with page.expect_response(lambda response: response.url.endswith('/po-direct-selling/import')
                                              and response.request.method == 'POST') as pending_import:
                        page.locator('#po-import').click()
                    assert pending_import.value.status == 200, pending_import.value.text()
                    expect(cell(2, 'soldto')).to_have_value('0030350')
                    expect(cell(3, 'nomor_spb_po')).to_have_value('KU.08.02/WB-4B.0834/2025')
                    expect(cell(4, 'nomor_spb_po')).to_have_value('KU.08.02/WB-4B.0874/2025')
                    page.reload()
                    expect(cell(4, 'nomor_spb_po')).to_have_value('KU.08.02/WB-4B.0874/2025')
                    print('Excel download, confirmed deletion and append import: OK')

                    page.set_viewport_size({'width': 390, 'height': 844})
                    page.wait_for_function('document.documentElement.scrollWidth <= innerWidth + 1')
                    scroll = page.locator('.invoice-grid-scroll')
                    assert scroll.evaluate('element => element.scrollWidth > element.clientWidth')
                    scroll.evaluate('element => element.scrollLeft = element.scrollWidth')
                    assert scroll.evaluate('element => element.scrollLeft > 0')
                    assert not errors, errors
                    print('Mobile sheet scrolls horizontally without widening the page: OK')
                finally:
                    browser.close()
        finally:
            server.close()
            thread.join(timeout=5)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--screenshot', type=Path, help='Save the screenshot example on desktop')
    run(parser.parse_args().screenshot)
