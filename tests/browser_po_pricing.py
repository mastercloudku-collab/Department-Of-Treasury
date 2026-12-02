"""Verify invoice prices follow Monitoring PO in Edge using isolated data."""
import argparse
import io
import json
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
from browser_po_balances import displayed_number


PO_NUMBER = 'KU.08.02/WB-4B.0745/2025'
OTHER_PO = 'KU.08.02/WB-4B.0834/2025'
MONEY_FIELDS = ('harga_jual', 'dpp', 'ppn', 'pph', 'nilai_piutang',
                'tagihan_wapu', 'tagihan_wapu_ppn')


def run(screenshot=None):
    with tempfile.TemporaryDirectory() as temporary:
        app = create_app({
            'DATABASE': str(Path(temporary) / 'pricing-browser.sqlite3'),
            'SECRET_KEY': 'po-pricing-browser-test', 'TESTING': True,
            'AUTH_REQUIRED': False,
        })
        setup = app.test_client()
        setup.get('/')
        with setup.session_transaction() as session:
            csrf = session['csrf']
        response = setup.post('/po-direct-selling/save', data={
            'csrf': csrf, 'revision': setup.get('/po-direct-selling/data').json['revision'],
            'rows': json.dumps([{'id': None, 'values': {
                'soldto': '30350', 'nomor_spb_po': number, 'volume_po': '1000',
                'harga_satuan': price, 'jenis_material': 'SEMEN CURAH',
                'spesifikasi': 'TYPE 1',
            }} for number, price in ((PO_NUMBER, '750000'), (OTHER_PO, '800000'),
                                    ('PO-MISSING-PRICE', ''))]),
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

                    def cell(field):
                        return page.locator('#invoice-body tr[data-row]').first.locator(
                            f'input[data-field="{field}"]')

                    def amounts(expected):
                        row = page.locator('#invoice-body tr[data-row]').first
                        for field, value in zip(MONEY_FIELDS, expected):
                            locator = row.locator(f'[data-computed="{field}"]')
                            assert displayed_number(locator) == Decimal(value), (field, locator.text_content())
                            assert displayed_number(page.locator(
                                f'#invoice-total [data-total="{field}"]')) == Decimal(value), field

                    def save():
                        with page.expect_response(lambda response: response.url.endswith('/invoices/save')
                                                  and response.request.method == 'POST') as pending:
                            page.locator('#invoice-save').click()
                        response = pending.value
                        assert response.status == 200, response.text()
                        return response.json()

                    page.goto(base + '/?page=input_data_tagihan')
                    expect(page.locator('#invoice-sheet')).to_be_visible()
                    cell('invoice').fill('INV-PO-PRICE')
                    cell('spb').fill(PO_NUMBER)
                    cell('quantity').fill('70')
                    assert displayed_number(cell('harga_per_ton')) == Decimal('750000')
                    for field in ('harga_per_ton', 'harga_jual', 'sisa_quantity'):
                        assert cell(field).evaluate('element => element.readOnly'), field
                    amounts(('52500000', '48125000', '5775000', '787500',
                             '58275000', '47337500', '53112500'))
                    # Even a direct paste into a protected price cannot replace the source.
                    cell('harga_jual').evaluate("""element => {
                        const clipboard = new DataTransfer();
                        clipboard.setData('text/plain', '999999999');
                        element.dispatchEvent(new ClipboardEvent('paste', {
                            bubbles: true, cancelable: true, clipboardData: clipboard
                        }));
                    }""")
                    assert displayed_number(cell('harga_jual')) == Decimal('52500000')
                    save()
                    page.reload()
                    expect(cell('invoice')).to_have_value('INV-PO-PRICE')
                    amounts(('52500000', '48125000', '5775000', '787500',
                             '58275000', '47337500', '53112500'))
                    print('PO source sets protected unit price and all seven invoice amounts: OK')

                    cell('quantity').fill('30')
                    assert displayed_number(cell('harga_jual')) == Decimal('22500000')
                    cell('spb').fill(OTHER_PO)
                    cell('quantity').fill('70')
                    assert displayed_number(cell('harga_per_ton')) == Decimal('800000')
                    assert displayed_number(cell('harga_jual')) == Decimal('56000000')
                    saved = save()
                    invoice_revision = saved['revision']
                    print('Changing quantity or selected PO immediately updates invoice prices: OK')

                    page.goto(base + '/?page=po_direct_selling')
                    po_rows = page.locator('#po-body tr[data-row]')
                    expect(po_rows.nth(1).locator('[data-field="nomor_spb_po"]')).to_have_value(OTHER_PO)
                    po_rows.nth(1).locator('[data-field="harga_satuan"]').fill('900000')
                    with page.expect_response(lambda response: response.url.endswith('/po-direct-selling/save')
                                              and response.request.method == 'POST') as pending:
                        page.locator('#po-save').click()
                    assert pending.value.status == 200, pending.value.text()
                    page.goto(base + '/?page=input_data_tagihan')
                    expect(cell('invoice')).to_have_value('INV-PO-PRICE')
                    assert displayed_number(cell('harga_per_ton')) == Decimal('900000')
                    amounts(('63000000', '57750000', '6930000', '945000',
                             '69930000', '56805000', '63735000'))
                    assert setup.get('/invoices/data').json['revision'] == invoice_revision
                    with page.expect_download() as pending:
                        page.locator('#invoice-download').click()
                    export_path = Path(temporary) / 'invoice-source-pricing.xlsx'
                    pending.value.save_as(export_path)
                    workbook = load_workbook(io.BytesIO(export_path.read_bytes()))
                    try:
                        for column, value in enumerate(('63000000', '57750000', '6930000',
                                                       '945000', '69930000', '56805000', '63735000'), 14):
                            assert Decimal(str(workbook.active.cell(2, column).value)) == Decimal(value)
                        assert Decimal(str(workbook.active['U2'].value)) == Decimal('900000')
                    finally:
                        workbook.close()
                    print('Editing PO price updates existing invoices and Excel without resaving invoices: OK')

                    # Unavailable sources stay visibly blank and cannot be saved as zero prices.
                    for number in ('PO-MISSING-PRICE', 'PO-NOT-FOUND'):
                        cell('spb').fill(number)
                        expect(cell('harga_jual')).to_have_value('')
                        expect(cell('harga_per_ton')).to_have_value('')
                        expect(page.locator('#invoice-body tr[data-row]').first.locator(
                            '[data-computed="dpp"]')).to_have_text('')
                        page.locator('#invoice-save').click()
                        expect(page.locator('#invoice-status')).to_have_class('invoice-status is-error')
                        assert setup.get('/invoices/data').json['revision'] == invoice_revision
                    cell('spb').fill(OTHER_PO)
                    amounts(('63000000', '57750000', '6930000', '945000',
                             '69930000', '56805000', '63735000'))
                    print('Missing source or source price is identified and prevented from saving: OK')

                    scroll = page.locator('.invoice-grid-scroll')
                    if screenshot:
                        scroll.evaluate('element => element.scrollLeft = element.scrollWidth')
                        screenshot.parent.mkdir(parents=True, exist_ok=True)
                        page.screenshot(path=str(screenshot), full_page=True)
                    page.set_viewport_size({'width': 390, 'height': 844})
                    page.wait_for_function('document.documentElement.scrollWidth <= innerWidth + 1')
                    assert scroll.evaluate('element => element.scrollWidth > element.clientWidth')
                    assert not errors, errors
                    print('Source prices remain usable on mobile with no JavaScript errors: OK')
                finally:
                    browser.close()
        finally:
            server.close()
            thread.join(timeout=5)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--screenshot', type=Path)
    run(parser.parse_args().screenshot)
