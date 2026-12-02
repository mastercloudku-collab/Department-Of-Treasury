"""Exercise editable invoice cells, calculations and Excel in Microsoft Edge.

Run with ``.venv/Scripts/python.exe tests/browser_invoices.py``.
All records are written only to an isolated temporary SQLite database.
"""
import argparse
import io
import json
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
            'DATABASE': str(Path(temporary) / 'invoice-browser.sqlite3'),
            'SECRET_KEY': 'invoice-browser-test', 'TESTING': True,
            'AUTH_REQUIRED': False,
        })
        setup = app.test_client()
        setup.get('/')
        with setup.session_transaction() as session:
            csrf = session['csrf']
        response = setup.post('/po-direct-selling/save', data={
            'csrf': csrf, 'revision': setup.get('/po-direct-selling/data').json['revision'],
            'rows': json.dumps([{'id': None, 'values': {
                'nomor_spb_po': number, 'volume_po': '1000', 'harga_satuan': price,
            }} for number, price in (('SPB-0001', '750000'), ('SPB-0002', '120000'),
                                    ('SPB-0003', '240000'))]),
        })
        assert response.status_code == 200, response.get_data(as_text=True)
        server = create_server(app, host='127.0.0.1', port=0, threads=8)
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
                    page.goto(base + '/?page=input_data_tagihan')
                    expect(page.locator('#invoice-sheet')).to_be_visible()
                    expect(page.locator('a[aria-current="page"]')).to_have_attribute('aria-label', 'Input Data Tagihan')
                    rows = page.locator('#invoice-body tr[data-row]')
                    expect(rows).to_have_count(5)
                    page.locator('#invoice-add-row').click()
                    expect(rows).to_have_count(6)
                    rows.last.locator('[data-delete-row]').click()
                    expect(rows).to_have_count(5)

                    def cell(row, field):
                        return rows.nth(row).locator(f'input[data-field="{field}"]')

                    def computed(row, field):
                        return rows.nth(row).locator(f'[data-computed="{field}"]')

                    def paste(row, field, payload):
                        cell(row, field).evaluate("""(element, value) => {
                            const clipboard = new DataTransfer();
                            clipboard.setData('text/plain', value);
                            element.dispatchEvent(new ClipboardEvent('paste', {
                                bubbles: true, cancelable: true, clipboardData: clipboard
                            }));
                        }""", payload)

                    def save():
                        with page.expect_response(lambda response: response.url.endswith('/invoices/save')
                                                  and response.request.method == 'POST') as pending:
                            page.locator('#invoice-save').click()
                        response = pending.value
                        assert response.status == 200, response.text()
                        expect(page.locator('#invoice-status')).to_contain_text(re.compile('simpan', re.I))
                        return response.json()

                    values = {
                        'nomor_surat_npo': '0007518/NPO/2026', 'soldto': '30520',
                        'tpp_fp': '12 Jul 26', 'invoice': 'INV-0001',
                        'spb': 'SPB-0001', 'faktur_pajak': '04002600275162045',
                        'bulan_release': 'Jul 26', 'quantity': '485,29',
                    }
                    for field, value in values.items():
                        cell(0, field).fill(value)
                    expected = {
                        'dpp': '333636875', 'ppn': '40036425', 'pph': '5459512.50',
                        'nilai_piutang': '404003925', 'tagihan_wapu': '328177362.50',
                        'tagihan_wapu_ppn': '368213787.50',
                    }
                    for field, value in expected.items():
                        assert displayed_number(computed(0, field)) == Decimal(value), (field, computed(0, field).text_content())
                    assert displayed_number(page.locator('#invoice-total [data-total="ppn"]')) == Decimal('40036425')
                    assert cell(0, 'harga_jual').evaluate('element => element.readOnly')
                    assert cell(0, 'harga_per_ton').evaluate('element => element.readOnly')
                    assert cell(0, 'sisa_quantity').evaluate('element => element.readOnly')
                    assert displayed_number(cell(0, 'sisa_quantity')) == Decimal('514.71')
                    assert displayed_number(cell(0, 'harga_per_ton')) == Decimal('750000')
                    print('Manual nonfinancial inputs and source PO tax formulas: OK')

                    # A spreadsheet paste can fill several editable columns in one action.
                    payload = '\t'.join(['0007519/NPO/2026', '30521', '13 Jul 26', 'INV-0002',
                                         'SPB-0002', '04002600275162046', 'Jul 26', '2,5', '0,3', 'FORGED MONEY'])
                    paste(1, 'nomor_surat_npo', payload)
                    expect(cell(1, 'invoice')).to_have_value('INV-0002')
                    assert displayed_number(cell(1, 'quantity')) == Decimal('2.5')
                    assert displayed_number(cell(1, 'sisa_quantity')) == Decimal('997.5')
                    assert displayed_number(computed(1, 'ppn')) == Decimal('33000')
                    cell(0, 'nomor_surat_npo').focus()
                    page.keyboard.press('Tab')
                    expect(cell(0, 'soldto')).to_be_focused()
                    cell(0, 'nomor_surat_npo').focus()
                    page.keyboard.press('Enter')
                    expect(cell(1, 'nomor_surat_npo')).to_be_focused()
                    saved = save()
                    assert len(saved['rows']) == 2, saved
                    page.reload()
                    expect(cell(0, 'invoice')).to_have_value('INV-0001')
                    expect(cell(1, 'invoice')).to_have_value('INV-0002')
                    expect(cell(0, 'faktur_pajak')).to_have_value('04002600275162045')
                    print('TSV paste, keyboard navigation and save/reload: OK')

                    with page.expect_download() as pending_download:
                        page.locator('#invoice-download').click()
                    downloaded = pending_download.value
                    assert downloaded.suggested_filename.endswith('.xlsx')
                    export_path = Path(temporary) / 'exported-invoices.xlsx'
                    downloaded.save_as(export_path)
                    workbook = load_workbook(io.BytesIO(export_path.read_bytes()))
                    assert workbook.active['E2'].value == '0007518/NPO/2026'
                    assert workbook.active['J2'].value == '04002600275162045'
                    workbook.close()

                    # Changing quantity and selecting a source PO updates protected prices.
                    cell(0, 'quantity').fill('2,5')
                    assert displayed_number(cell(0, 'harga_jual')) == Decimal('1875000')
                    cell(0, 'spb').fill('SPB-0002')
                    assert displayed_number(cell(0, 'harga_jual')) == Decimal('300000')
                    assert cell(0, 'harga_jual').evaluate('element => element.readOnly')
                    assert displayed_number(computed(0, 'ppn')) == Decimal('33000')

                    # A complete A-Q Excel row uses its PO and ignores forged monetary cells.
                    payload = '\t'.join([
                        '1', '0007518/NPO/2026', '30520', '12 Jul 26', 'INV-0001-EDIT',
                        'SPB-0003', '04002600275162045', 'Jul 26', '2,5', '0,3', 'FORGED TOTAL',
                        'FORGED DPP', 'FORGED PPN', 'FORGED PPH', 'FORGED SAP', 'FORGED WAPU', 'FORGED WAPU+PPN',
                    ])
                    paste(0, 'nomor_surat_npo', payload)
                    assert displayed_number(cell(0, 'harga_per_ton')) == Decimal('240000')
                    assert cell(0, 'harga_jual').evaluate('element => element.readOnly')
                    assert displayed_number(cell(0, 'harga_jual')) == Decimal('600000')
                    assert displayed_number(computed(0, 'dpp')) == Decimal('550000')
                    save()
                    page.reload()
                    expect(cell(0, 'invoice')).to_have_value('INV-0001-EDIT')
                    assert displayed_number(cell(0, 'harga_per_ton')) == Decimal('240000')
                    assert displayed_number(cell(0, 'harga_jual')) == Decimal('600000')
                    print('Quantity and PO recalculate; Excel paste cannot override source amounts: OK')
                    page.once('dialog', lambda dialog: dialog.dismiss())
                    rows.nth(1).locator('[data-delete-row]').click()
                    expect(cell(1, 'invoice')).to_have_value('INV-0002')
                    page.once('dialog', lambda dialog: dialog.accept())
                    rows.nth(1).locator('[data-delete-row]').click()
                    expect(page.locator('#invoice-body input[data-field="invoice"][value="INV-0002"]')).to_have_count(0)
                    saved = save()
                    assert len(saved['rows']) == 1
                    page.reload()
                    expect(cell(0, 'invoice')).to_have_value('INV-0001-EDIT')
                    assert displayed_number(page.locator('#invoice-total [data-total="ppn"]')) == Decimal('66000')

                    page.locator('#invoice-import-file').set_input_files(export_path)
                    with page.expect_response(lambda response: response.url.endswith('/invoices/import')
                                              and response.request.method == 'POST') as pending_import:
                        page.locator('#invoice-import').click()
                    assert pending_import.value.status == 200, pending_import.value.text()
                    expect(cell(1, 'invoice')).to_have_value('INV-0001')
                    expect(cell(2, 'invoice')).to_have_value('INV-0002')
                    page.reload()
                    expect(cell(2, 'invoice')).to_have_value('INV-0002')
                    print('Excel download, confirmed deletion and Excel append import: OK')

                    # Extra columns remain in the sheet's own horizontal scroll area.
                    page.set_viewport_size({'width': 390, 'height': 844})
                    page.wait_for_function('document.documentElement.scrollWidth <= innerWidth + 1')
                    scroll = page.locator('.invoice-grid-scroll')
                    assert scroll.evaluate('element => element.scrollWidth > element.clientWidth')
                    scroll.evaluate('element => element.scrollLeft = element.scrollWidth')
                    assert scroll.evaluate('element => element.scrollLeft > 0')
                    # A current A-U row includes the customer description columns.
                    modern = ['1', 'GROUP MODERN', 'NAME MODERN', 'PROJECT MODERN',
                              'NPO-MODERN', '30520', '12 Jul 26', 'INV-MODERN',
                              'SPB-0003', '04002600275162045', 'Jul 26', '1',
                              *(['FORGED'] * 9)]
                    paste(0, 'group', '\t'.join(modern))
                    expect(cell(0, 'group')).to_have_value('GROUP MODERN')
                    expect(cell(0, 'project')).to_have_value('PROJECT MODERN')
                    expect(cell(0, 'invoice')).to_have_value('INV-MODERN')
                    assert displayed_number(cell(0, 'quantity')) == Decimal('1')
                    assert displayed_number(cell(0, 'harga_jual')) == Decimal('240000')
                    save()
                    assert not errors, errors
                    print('Mobile sheet scrolls horizontally without widening the page: OK')
                    if screenshot:
                        page.set_viewport_size({'width': 1440, 'height': 1000})
                        scroll.evaluate('element => element.scrollLeft = 0')
                        screenshot.parent.mkdir(parents=True, exist_ok=True)
                        page.screenshot(path=str(screenshot), full_page=True)
                finally:
                    browser.close()
        finally:
            server.close()
            thread.join(timeout=5)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--screenshot', type=Path, help='Save the final desktop spreadsheet')
    run(parser.parse_args().screenshot)
