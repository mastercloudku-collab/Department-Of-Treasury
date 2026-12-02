"""Select several POs and verify quantities, prices and persisted balances."""
import sys
import threading
from pathlib import Path

from playwright.sync_api import expect, sync_playwright
from waitress import create_server

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from test_po_pricing import POPricingTests, invoice_row, po_row


def run():
    fixture = POPricingTests()
    fixture.setUp()
    fixture.po([
        po_row('BATCH-PO-1', volume='100', price='10'),
        po_row('BATCH-PO-2', volume='50', price='20'),
        po_row('BATCH-PO-EMPTY', volume='0', price='10'),
        po_row('BATCH-PO-NOPRICE', volume='20', price=''),
        {**po_row('OTHER-CUSTOMER', volume='50', price='30'), 'values': {
            **po_row('OTHER-CUSTOMER', volume='50', price='30')['values'], 'soldto': '99999'}},
    ])
    fixture.invoices([invoice_row('30', number='BATCH-PO-1')])
    server = create_server(fixture.app, host='127.0.0.1', port=0, threads=8)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(channel='msedge', headless=True)
            page = browser.new_page(viewport={'width': 1440, 'height': 1000})
            errors = []
            page.on('pageerror', lambda error: errors.append(str(error)))
            page.goto(f'http://127.0.0.1:{server.effective_port}/?page=input_data_tagihan')
            expect(page.locator('#invoice-sheet')).to_have_attribute('aria-busy', 'false')
            page.locator('#invoice-add-row').click()
            rows = page.locator('#invoice-body tr[data-row]')
            rows.nth(1).locator('[data-field="soldto"]').fill('30350')
            rows.nth(1).locator('[data-field="invoice"]').fill('INV-BATCH')
            picker = rows.nth(1).get_by_role('button', name='Pilih NOMOR SPB dari PO Direct Selling')
            picker.click()
            dialog = page.get_by_role('dialog', name='Pilih Nomor SPB / PO')
            expect(dialog).to_be_visible()
            expect(dialog.get_by_role('checkbox')).to_have_count(4)
            expect(dialog.locator('input[value="BATCH-PO-EMPTY"]')).to_be_disabled()
            expect(dialog.locator('input[value="BATCH-PO-NOPRICE"]')).to_be_disabled()
            dialog.get_by_role('searchbox', name='Cari PO').fill('BATCH-PO-2')
            dialog.get_by_role('button', name='Centang hasil pencarian').click()
            expect(dialog.locator('[data-po-summary]')).to_contain_text('1 PO dipilih')
            dialog.get_by_role('searchbox', name='Cari PO').fill('')
            dialog.locator('input[value="BATCH-PO-1"]').check()
            expect(dialog.locator('[data-po-summary]')).to_contain_text('Quantity 120 ton')
            expect(dialog.locator('[data-po-summary]')).to_contain_text('1.700')
            artifacts = Path(__file__).resolve().parents[1] / '.test-artifacts'
            artifacts.mkdir(exist_ok=True)
            page.screenshot(path=str(artifacts / 'invoice-po-multiple.png'))
            dialog.get_by_role('button', name='Terapkan pilihan').click()
            expect(rows).to_have_count(3)
            for index, number, quantity, amount in ((1, 'BATCH-PO-1', '70', '700'),
                                                    (2, 'BATCH-PO-2', '50', '1.000')):
                expect(rows.nth(index).locator('[data-field="spb"]')).to_have_value(number)
                expect(rows.nth(index).locator('[data-field="quantity"]')).to_have_value(quantity)
                expect(rows.nth(index).locator('[data-field="harga_jual"]')).to_have_value(amount + ',00')
            expect(page.locator('[data-total="quantity"]')).to_have_text('150')
            expect(page.locator('[data-total="sisa_quantity"]')).to_have_text('0')
            # Reopening and cancelling must preserve the user's existing quantity.
            rows.nth(1).get_by_role('button', name='Pilih NOMOR SPB dari PO Direct Selling').click()
            expect(dialog.locator('input[value="BATCH-PO-1"]')).to_be_checked()
            expect(dialog.locator('input[value="BATCH-PO-2"]')).to_be_disabled()
            expect(dialog.locator('[data-po-summary]')).to_contain_text('Quantity 70 ton')
            dialog.get_by_role('button', name='Kosongkan pilihan').click()
            expect(dialog.get_by_role('button', name='Terapkan pilihan')).to_be_disabled()
            dialog.get_by_role('button', name='Batal', exact=True).click()
            expect(rows.nth(1).locator('[data-field="quantity"]')).to_have_value('70')
            rows.nth(1).locator('[data-field="quantity"]').fill('20')
            expect(page.locator('[data-total="quantity"]')).to_have_text('100')
            expect(page.locator('[data-total="sisa_quantity"]')).to_have_text('50')
            expect(rows.nth(1).locator('[data-field="harga_jual"]')).to_have_value('200,00')
            page.locator('#invoice-save').click()
            expect(page.locator('#invoice-status')).to_contain_text('disimpan')
            saved = fixture.state()
            assert saved['totals']['quantity'] == '100', saved['totals']
            assert saved['totals']['harga_jual'] == '1500.00', saved['totals']
            page.reload()
            expect(page.locator('#invoice-sheet')).to_have_attribute('aria-busy', 'false')
            expect(rows).to_have_count(3)
            expect(rows.nth(1).locator('[data-field="quantity"]')).to_have_value('20')
            page.set_viewport_size({'width': 375, 'height': 850})
            rows.nth(1).get_by_role('button', name='Pilih NOMOR SPB dari PO Direct Selling').click()
            expect(dialog).to_be_visible()
            rect = dialog.bounding_box()
            assert rect['x'] >= 0 and rect['x'] + rect['width'] <= 375, rect
            page.keyboard.press('Escape')
            expect(dialog).to_have_count(0)
            assert not errors, errors
            browser.close()
            print('Multiple PO: search/check, Soldto filter, unavailable POs, separate quantities/prices, totals, cancel, save/reload and mobile OK')
    finally:
        server.close()
        thread.join(timeout=5)
        fixture.tearDown()


if __name__ == '__main__':
    run()
