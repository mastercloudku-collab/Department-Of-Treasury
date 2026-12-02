"""Verify Soldto/project changes, clipboard alignment and saving in Edge."""
import re
import sys
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from playwright.sync_api import expect, sync_playwright
from waitress import create_server
from test_po_projects import POProjectTests


def run():
    fixture = POProjectTests('test_unique_project_is_filled_and_persisted')
    fixture.setUp()
    server = create_server(fixture.app, host='127.0.0.1', port=0)
    threading.Thread(target=server.run, daemon=True).start()
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(channel='msedge', headless=True)
            try:
                page = browser.new_page(viewport={'width': 1440, 'height': 900})
                errors = []
                page.on('pageerror', lambda error: errors.append(str(error)))
                page.goto(f'http://127.0.0.1:{server.effective_port}/?page=po_direct_selling')
                row = page.locator('#po-body tr').first
                soldto = row.locator('[data-field="soldto"]')
                project = row.locator('[data-field="project"]')
                wapu = row.locator('[data-field="wapu_status"]')
                expect(project).to_be_visible()
                expect(page.locator('.po-grid thead tr:nth-child(2) th').nth(4)).to_have_text('Project')
                expect(page.locator('.po-grid thead tr:nth-child(2) th').nth(5)).to_have_text('WAPU/NON WAPU')
                expect(wapu.locator('option')).to_have_text(['Pilih status', 'WAPU - 1', 'NONWAPU - 0'])
                wapu.select_option('WAPU')
                expect(wapu).to_have_value('WAPU')
                wapu.select_option('NON WAPU')
                soldto.fill('001')
                expect(project).to_have_value('Project One')
                soldto.fill('002')
                expect(project).to_have_value('')
                row.get_by_role('button', name='Pilih Project dari Data Soldto Customer', exact=True).click()
                options = page.locator('#invoice-soldto-options [role="option"]')
                expect(options).to_have_text(['Project Two', 'Project Three'])
                options.nth(1).click()
                expect(project).to_have_value('Project Three')
                soldto.fill('001')
                expect(project).to_have_value('Project One')
                soldto.fill('999')
                expect(project).to_have_value('')
                soldto.fill('001')
                row.locator('[data-field="nomor_spb_po"]').fill('PO-001')
                row.locator('[data-field="volume_po"]').fill('100')
                row.locator('[data-field="harga_satuan"]').fill('1000')
                with page.expect_response('**/po-direct-selling/save') as saved:
                    page.locator('#po-save').click()
                assert saved.value.status == 200, saved.value.text()
                page.reload()
                expect(project).to_have_value('Project One')
                expect(wapu).to_have_value('NON WAPU')
                # Previous full export has 21 columns, without Project.
                previous = ['1', 'G', 'Customer', '001', '2026-05-10', '', 'PO-PASTE',
                            '60', 'SEMEN', 'TYPE 1', '100', '5', '5', '1000',
                            '100000', '91666', '11000', '111000', '0', '100', '5']
                row.locator('[data-field="group"]').evaluate('''(input, text) => {
                    const data = new DataTransfer(); data.setData('text/plain', text);
                    input.dispatchEvent(new ClipboardEvent('paste', {clipboardData: data, bubbles: true}));
                }''', '\t'.join(previous))
                expect(project).to_have_value('Project One')
                expect(row.locator('[data-field="nomor_spb_po"]')).to_have_value('PO-PASTE')
                expect(row.locator('[data-field="tanggal_input_jaminan"]')).to_have_value('10-05-2026')
                expect(row.locator('[data-field="volume_po"]')).to_have_value('100')
                expect(wapu).to_have_value('')
                # The previous layout includes Project but has no WAPU column.
                current = previous[:4] + ['Project One'] + previous[4:]
                current[7] = 'PO-CURRENT'
                row.locator('[data-field="group"]').evaluate('''(input, text) => {
                    const data = new DataTransfer(); data.setData('text/plain', text);
                    input.dispatchEvent(new ClipboardEvent('paste', {clipboardData: data, bubbles: true}));
                }''', '\t'.join(current))
                expect(project).to_have_value('Project One')
                expect(row.locator('[data-field="nomor_spb_po"]')).to_have_value('PO-CURRENT')
                expect(wapu).to_have_value('')
                current = current[:5] + ['WAPU'] + current[5:]
                row.locator('[data-field="group"]').evaluate('''(input, text) => {
                    const data = new DataTransfer(); data.setData('text/plain', text);
                    input.dispatchEvent(new ClipboardEvent('paste', {clipboardData: data, bubbles: true}));
                }''', '\t'.join(current))
                expect(wapu).to_have_value('WAPU')
                expect(row.locator('[data-field="nomor_spb_po"]')).to_have_value('PO-CURRENT')
                expect(row.locator('[data-field="volume_po"]')).to_have_value('100')
                assert not errors, errors
                invoice_page = browser.new_page(viewport={'width': 1440, 'height': 900})
                invoice_page.add_init_script("localStorage.setItem('sig-money-unit', 'raw')")
                invoice_page.on('pageerror', lambda error: errors.append(str(error)))
                invoice_page.goto(f'http://127.0.0.1:{server.effective_port}/?page=input_data_tagihan')
                invoice_row = invoice_page.locator('#invoice-body tr').first
                invoice_wapu = invoice_row.locator('[data-field="wapu_status"]')
                expect(invoice_page.locator('#invoice-sheet thead tr:nth-child(2) th').nth(4)).to_have_text('WAPU/NON WAPU')
                invoice_wapu.select_option('WAPU')
                with invoice_page.expect_response('**/invoices/save') as saved_invoice:
                    invoice_page.locator('#invoice-save').click()
                assert saved_invoice.value.status == 200, saved_invoice.value.text()
                invoice_page.reload()
                expect(invoice_wapu).to_have_value('WAPU')
                invoice_wapu.select_option('NON WAPU')
                with invoice_page.expect_response('**/invoices/save') as saved_invoice:
                    invoice_page.locator('#invoice-save').click()
                assert saved_invoice.value.status == 200, saved_invoice.value.text()
                invoice_page.reload()
                expect(invoice_wapu).to_have_value('NON WAPU')
                old_invoice = ['1', '', '', 'Project One', '', '001', '', 'INV-OLD',
                               'PO-001', '', '', '10', '', '', '', '', '', '', '', '', '1000']
                for values, expected_status in [(old_invoice, ''),
                                                (old_invoice[:4] + ['WAPU'] + old_invoice[4:], 'WAPU')]:
                    invoice_row.locator('[data-field="group"]').evaluate('''(input, text) => {
                        const data = new DataTransfer(); data.setData('text/plain', text);
                        input.dispatchEvent(new ClipboardEvent('paste', {clipboardData: data, bubbles: true}));
                    }''', '\t'.join(values))
                    expect(invoice_wapu).to_have_value(expected_status)
                    expect(invoice_row.locator('[data-field="invoice"]')).to_have_value('INV-OLD')
                    expect(invoice_row.locator('[data-field="spb"]')).to_have_value('PO-001')
                    expect(invoice_row.locator('[data-field="quantity"]')).to_have_value('10')
                pph = invoice_row.locator('[data-computed="pph"]')
                pph_total = invoice_page.locator('#invoice-total [data-total="pph"]')
                billed = invoice_row.locator('[data-computed="tagihan_wapu_ppn"]')
                billed_total = invoice_page.locator('#invoice-total [data-total="tagihan_wapu_ppn"]')
                expect(invoice_page.locator('#invoice-sheet thead tr:nth-child(2) th').nth(19)).to_contain_text('NILAI PIUTANG (TAGIHAN)')
                expect(invoice_page.locator('#invoice-sheet thead tr:nth-child(2) th').nth(20)).to_contain_text('TAGIHAN WAPU')
                expect(invoice_row.locator('td:has([data-computed="tagihan_wapu_ppn"]) + td output')).to_have_attribute('data-computed', 'tagihan_wapu')
                expect(invoice_page.locator('#invoice-sheet thead tr:nth-child(2) th').nth(21)).to_contain_text('TAGIHAN WAPU')
                expect(invoice_page.locator('#invoice-sheet thead tr:nth-child(2) th').nth(21)).to_contain_text('DPP + PPN')
                expect(invoice_page.locator('#invoice-total [data-total]').last).to_have_attribute('data-total', 'tagihan_wapu_dpp_ppn')
                new_wapu = invoice_row.locator('[data-computed="tagihan_wapu_dpp_ppn"]')
                new_wapu_total = invoice_page.locator('#invoice-total [data-total="tagihan_wapu_dpp_ppn"]')
                expect(invoice_row.locator('td:has([data-computed="tagihan_wapu"]) + td output')).to_have_attribute('data-computed', 'tagihan_wapu_dpp_ppn')
                invoice_wapu.select_option(label='NONWAPU - 0')
                expect(pph).to_have_text('0,00')
                expect(pph_total).to_have_text('0,00')
                expect(billed).to_have_text(re.compile(r'^11\.100(?:,00)?$'))
                expect(billed_total).to_have_text(re.compile(r'^11\.100(?:,00)?$'))
                expect(new_wapu).to_have_text('10.266,67')
                expect(new_wapu_total).to_have_text('10.266,67')
                invoice_wapu.select_option(label='WAPU - 1')
                expect(pph).to_have_text('150,00')
                expect(pph_total).to_have_text('150,00')
                expect(billed).to_have_text(re.compile(r'^10\.950(?:,00)?$'))
                expect(billed_total).to_have_text(re.compile(r'^10\.950(?:,00)?$'))
                expect(new_wapu).to_have_text('10.116,67')
                expect(new_wapu_total).to_have_text('10.116,67')
                invoice_wapu.select_option(label='NONWAPU - 0')
                with invoice_page.expect_response('**/invoices/save') as saved_invoice:
                    invoice_page.locator('#invoice-save').click()
                assert saved_invoice.value.status == 200, saved_invoice.value.text()
                assert saved_invoice.value.json()['totals']['pph'] == '0.00'
                assert saved_invoice.value.json()['totals']['tagihan_wapu_ppn'] == '11100.00'
                assert saved_invoice.value.json()['totals']['tagihan_wapu_dpp_ppn'] == '10266.67'
                invoice_page.reload()
                expect(pph).to_have_text('0,00')
                expect(pph_total).to_have_text('0,00')
                expect(billed).to_have_text(re.compile(r'^11\.100(?:,00)?$'))
                expect(new_wapu).to_have_text('10.266,67')
                assert not errors, errors
                print('PASS: Project mapping, WAPU choices, save/reload, 21/22/23-column clipboard.')
            finally:
                browser.close()
    finally:
        server.close()
        fixture.doCleanups()


if __name__ == '__main__':
    run()
