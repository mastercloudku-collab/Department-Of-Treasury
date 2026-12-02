"""Verify invoice quantity and Monitoring PO balances together in Edge.

Run with ``.venv/Scripts/python.exe tests/browser_po_balances.py``.
All browser writes use an isolated temporary SQLite database.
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


PO_NUMBER = 'KU.08.02/WB-4B.0745/2025'
OTHER_PO = 'KU.08.02/WB-4B.0834/2025'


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
            'DATABASE': str(Path(temporary) / 'balance-browser.sqlite3'),
            'SECRET_KEY': 'po-balance-browser-test', 'TESTING': True,
            'AUTH_REQUIRED': False,
        })
        setup = app.test_client()
        setup.get('/')
        with setup.session_transaction() as session:
            csrf = session['csrf']
        response = setup.post('/po-direct-selling/save', data={
            'csrf': csrf, 'revision': setup.get('/po-direct-selling/data').json['revision'],
            'rows': json.dumps([
                {'id': None, 'values': {
                    'soldto': '30350', 'nomor_spb_po': number,
                    'volume_po': volume, 'harga_satuan': '750000',
                    'jenis_material': 'SEMEN CURAH', 'spesifikasi': 'TYPE 1',
                    'tanggal_input_jaminan': '2026-05-10', 'tanggal_spb_po': '2026-05-10',
                }} for number, volume in ((PO_NUMBER, '1000'), (OTHER_PO, '500'))
            ]),
        })
        assert response.status_code == 200, response.get_data(as_text=True)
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

                    def invoice_cell(row, field):
                        return page.locator('#invoice-body tr[data-row]').nth(row).locator(f'input[data-field="{field}"]')

                    def po_cell(row, field):
                        return page.locator('#po-body tr[data-row]').nth(row).locator(f'input[data-field="{field}"]')

                    def po_computed(row, field):
                        return page.locator('#po-body tr[data-row]').nth(row).locator(f'output[data-computed="{field}"]')

                    def save_invoice():
                        with page.expect_response(lambda response: response.url.endswith('/invoices/save')
                                                  and response.request.method == 'POST') as pending:
                            page.locator('#invoice-save').click()
                        response = pending.value
                        assert response.status == 200, response.text()
                        payload = response.request.post_data or ''
                        assert 'name="po_revision"' in payload, payload
                        expect(page.locator('#invoice-status')).to_contain_text(re.compile('simpan', re.I))
                        return response.json()

                    def assert_invoice_balance(expected, rows=(0,)):
                        for row in rows:
                            cell = invoice_cell(row, 'sisa_quantity')
                            assert cell.evaluate('element => element.readOnly')
                            assert displayed_number(cell) == Decimal(expected), cell.input_value()
                        assert displayed_number(page.locator('#invoice-total [data-total="sisa_quantity"]')) == Decimal(expected)

                    def assert_monitoring(used, remaining):
                        page.goto(base + '/?page=po_direct_selling')
                        expect(po_cell(0, 'nomor_spb_po')).to_have_value(PO_NUMBER)
                        assert displayed_number(po_cell(0, 'volume_po')) == Decimal('1000')
                        assert displayed_number(po_computed(0, 'quantity_terpakai')) == Decimal(used)
                        assert displayed_number(po_computed(0, 'sisa_po')) == Decimal(remaining)
                        assert displayed_number(po_computed(1, 'quantity_terpakai')) == Decimal('0')
                        assert displayed_number(po_computed(1, 'sisa_po')) == Decimal('500')
                        assert displayed_number(page.locator('#po-total [data-total="quantity_terpakai"]')) == Decimal(used)
                        assert displayed_number(page.locator('#po-total [data-total="sisa_po"]')) == Decimal(remaining) + Decimal('500')

                    page.goto(base + '/?page=input_data_tagihan')
                    expect(page.locator('#invoice-sheet')).to_be_visible()
                    invoice_cell(0, 'invoice').fill('INV-70')
                    invoice_cell(0, 'spb').fill(PO_NUMBER)
                    invoice_cell(0, 'quantity').fill('70')
                    assert invoice_cell(0, 'harga_jual').evaluate('element => element.readOnly')
                    assert displayed_number(invoice_cell(0, 'harga_jual')) == Decimal('52500000')
                    assert_invoice_balance('930')
                    saved = save_invoice()
                    assert saved['rows'][0]['values']['sisa_quantity'] == '930', saved
                    page.reload()
                    assert_invoice_balance('930')
                    assert_monitoring('70', '930')
                    print('PO 1,000 TON minus invoice 70 TON shows 930 TON in both screens: OK')

                    page.goto(base + '/?page=input_data_tagihan')
                    expect(invoice_cell(0, 'invoice')).to_have_value('INV-70')
                    page.locator('#invoice-add-row').click()
                    invoice_cell(1, 'invoice').fill('INV-30')
                    invoice_cell(1, 'spb').fill(PO_NUMBER)
                    invoice_cell(1, 'quantity').fill('30')
                    assert displayed_number(invoice_cell(1, 'harga_jual')) == Decimal('22500000')
                    assert_invoice_balance('900', rows=(0, 1))
                    save_invoice()
                    assert_monitoring('100', '900')
                    print('Multiple invoices consume one PO cumulatively; total counts its balance once: OK')

                    page.goto(base + '/?page=input_data_tagihan')
                    invoice_cell(0, 'quantity').fill('50')
                    assert_invoice_balance('920', rows=(0, 1))
                    save_invoice()
                    assert_monitoring('80', '920')
                    page.goto(base + '/?page=input_data_tagihan')
                    page.once('dialog', lambda dialog: dialog.accept())
                    page.locator('#invoice-body tr[data-row]').nth(1).locator('[data-delete-row]').click()
                    assert_invoice_balance('950')
                    save_invoice()
                    assert_monitoring('50', '950')
                    print('Editing and deleting invoice quantities restore the PO balance: OK')

                    with page.expect_download() as pending_download:
                        page.locator('#po-download').click()
                    export_path = Path(temporary) / 'po-balances.xlsx'
                    pending_download.value.save_as(export_path)
                    workbook = load_workbook(io.BytesIO(export_path.read_bytes()))
                    assert workbook.active.max_column == 15
                    assert Decimal(str(workbook.active['H2'].value)) == Decimal('1000')
                    assert Decimal(str(workbook.active['N2'].value)) == Decimal('50')
                    assert Decimal(str(workbook.active['O2'].value)) == Decimal('950')
                    workbook.close()

                    # PO save must carry the invoice snapshot revision, even when only price changes.
                    po_cell(0, 'harga_satuan').fill('800000')
                    with page.expect_response(lambda response: response.url.endswith('/po-direct-selling/save')
                                              and response.request.method == 'POST') as pending:
                        page.locator('#po-save').click()
                    response = pending.value
                    assert response.status == 200, response.text()
                    assert 'name="invoice_revision"' in (response.request.post_data or '')
                    assert displayed_number(po_computed(0, 'sisa_po')) == Decimal('950')
                    page.reload()
                    expect(po_cell(0, 'nomor_spb_po')).to_have_value(PO_NUMBER)
                    assert displayed_number(po_cell(0, 'harga_satuan')) == Decimal('800000')
                    page.goto(base + '/?page=input_data_tagihan')
                    expect(invoice_cell(0, 'invoice')).to_have_value('INV-70')
                    assert displayed_number(invoice_cell(0, 'harga_per_ton')) == Decimal('800000')
                    assert displayed_number(invoice_cell(0, 'harga_jual')) == Decimal('40000000')
                    assert_invoice_balance('950')
                    if screenshot:
                        page.locator('.invoice-grid-scroll').evaluate(
                            'element => element.scrollLeft = element.scrollWidth')
                        screenshot.parent.mkdir(parents=True, exist_ok=True)
                        page.screenshot(path=str(screenshot), full_page=True)
                    assert not errors, errors
                    assert page.evaluate('localStorage.length') == 0
                    print('Live Excel balances, protected save revisions and no JavaScript errors: OK')
                finally:
                    browser.close()
        finally:
            server.close()
            thread.join(timeout=5)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--screenshot', type=Path, help='Save the final Monitoring PO example')
    run(parser.parse_args().screenshot)
