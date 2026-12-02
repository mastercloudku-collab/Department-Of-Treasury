"""Verify master company/employee synchronization in all eight document editors.

All writes use an isolated temporary SQLite database. Run with
``.venv/Scripts/python.exe tests/browser_document_directory.py``.
"""
import argparse
import io
import json
import re
import sys
import tempfile
import threading
from pathlib import Path

from playwright.sync_api import expect, sync_playwright
from pypdf import PdfReader
from waitress import create_server

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import create_app


BILLING_KINDS = ('surat_pengantar', 'e_invoice_1', 'e_invoice_2',
                 'bap', 'bastb', 'lampiran_bastb')
PRESENTATIONS = ('dokumen_presentasi_skbdn', 'dokumen_presentasi_bank')
PO_NUMBER = 'PO-DIRECTORY-001'
MARKUP = '<img src=x onerror="window.__directoryUnsafe=1">'
OTHER_COMPANY_NAME = 'PT. PERUSAHAAN LAIN ' + MARKUP
COMPANY = {
    'group': 'WIKA GROUP', 'nama_customer': 'PT. WIJAYA KARYA BETON',
    'alamat': 'Jalan Pelabuhan 12, Jakarta', 'nama_project': 'Proyek Kariangau',
    'alamat_project': 'Kariangau, Kalimantan', 'status_project': 'Aktif',
}
SENDER = {
    'group': 'SEMEN INDONESIA', 'nama_customer': 'PT. SEMEN INDONESIA',
    'alamat': 'Jalan Semen 1, Gresik', 'nama': 'Audi Reza R.',
    'no_pegawai': '00123445', 'jabatan': 'SM of Commercial Finance 2',
    'no_tlf': '08129876543', 'email': 'audi@example.test',
    'status_bekerja': 'Aktif', 'status_esign': 'Aktif', 'spesimen': 'Spesimen Audi',
}
RECIPIENT = {
    'group': ' wika   group ', 'nama_customer': ' pt. wijaya karya beton ',
    'alamat': 'Jalan Pelabuhan 12, Jakarta', 'nama': 'Budi Santoso',
    'no_pegawai': '00001234', 'jabatan': 'Kepala Keuangan',
    'no_tlf': '08123456789', 'email': 'budi@example.test',
    'status_bekerja': 'Aktif', 'status_esign': 'Belum aktif', 'spesimen': 'Spesimen Budi',
}


def run(screenshot=None):
    with tempfile.TemporaryDirectory() as temporary:
        app = create_app({
            'DATABASE': str(Path(temporary) / 'document-directory.sqlite3'),
            'SECRET_KEY': 'document-directory-browser-test',
            'AUTH_REQUIRED': False, 'TESTING': True,
        })
        setup = app.test_client()
        setup.get('/')
        with setup.session_transaction() as session:
            csrf = session['csrf']

        def save_rows(endpoint, rows):
            response = setup.post(endpoint + '/save', data={
                'csrf': csrf, 'revision': setup.get(endpoint + '/data').json['revision'],
                'rows': json.dumps(rows),
            })
            assert response.status_code == 200, response.get_data(as_text=True)
            return response.json['rows']

        companies = save_rows('/company-directory/perusahaan', [
            {'id': None, 'values': COMPANY},
            {'id': None, 'values': {'group': 'OTHER', 'nama_customer': OTHER_COMPANY_NAME}},
        ])
        employees = save_rows('/company-directory/karyawan', [
            {'id': None, 'values': SENDER}, {'id': None, 'values': RECIPIENT},
            {'id': None, 'values': {'group': 'OTHER', 'nama_customer': OTHER_COMPANY_NAME,
                                    'nama': 'Karyawan Perusahaan Lain'}},
        ])
        company_id, other_company_id = (str(row['id']) for row in companies)
        sender_id, recipient_id, other_employee_id = (str(row['id']) for row in employees)
        save_rows('/po-direct-selling', [{'id': None, 'values': {
            'soldto': '30350', 'nomor_spb_po': PO_NUMBER, 'volume_po': '1000',
            'harga_satuan': '750000', 'jenis_material': 'SEMEN CURAH',
        }}])
        invoices = save_rows('/invoices', [{'id': None, 'values': {
            'nomor_surat_npo': 'NPO-DIRECTORY-001', 'invoice': 'INV-DIRECTORY-001',
            'spb': PO_NUMBER, 'soldto': '30350', 'quantity': '70',
            'bulan_release': 'Oktober 2026', 'faktur_pajak': '04002600275162045',
        }}])
        invoice_id = str(invoices[0]['id'])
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
                    preview = page.locator('#billing-document-preview')

                    def field(name):
                        return page.locator(f'#billing-document-form [name="{name}"]')

                    def open_document(kind):
                        page.goto(base + '/?page=' + kind)
                        expect(page.locator('#billing-document-workspace')).to_have_attribute('data-kind', kind)
                        page.locator('#billing-document-details').click()
                        expect(field('selected_company_id')).to_be_enabled()
                        expect(page.locator('nav a[aria-current="page"]')).to_have_count(1)

                    def save():
                        with page.expect_response(lambda response:
                                                  response.url.endswith('/billing-documents/save')
                                                  and response.request.method == 'POST') as pending:
                            page.locator('#billing-document-save').click()
                        response = pending.value
                        assert response.status == 200, response.text()
                        expect(page.locator('#billing-document-workspace')).to_have_attribute('aria-busy', 'false')
                        return response.json()

                    def refresh(event=None):
                        with page.expect_response(lambda response:
                                                  response.url.endswith('/billing-documents/directory')) as pending:
                            if event:
                                page.evaluate(f"window.dispatchEvent(new Event('{event}'))")
                            else:
                                page.locator('#billing-document-directory-refresh').click()
                        assert pending.value.status == 200, pending.value.text()

                    def assert_bound(company=COMPANY, sender=SENDER, recipient=RECIPIENT):
                        expected = {
                            'penerima': company['nama_customer'], 'alamat': company['alamat'],
                            'nama_proyek': company['nama_project'], 'alamat_proyek': company['alamat_project'],
                            'lokasi_serah_terima': company['alamat_project'],
                            'pengirim': sender['nama'], 'jabatan_pengirim': sender['jabatan'],
                            'kontak_konfirmasi': sender['jabatan'] + ' – ' + sender['nama_customer']
                                + '\nu.p. ' + sender['nama'] + ' (HP: ' + sender['no_tlf'] + ')',
                            'nama_penerima': recipient['nama'], 'jabatan_penerima': recipient['jabatan'],
                            'kontak_penerima': ' - '.join(recipient[key].strip() for key in ('nama', 'no_tlf')),
                        }
                        if page.locator('#billing-document-workspace').get_attribute('data-kind') in ('e_invoice_1', 'e_invoice_2'):
                            expected['alamat'] = ''  # Invoice addresses come from Data Perpajakan.
                            for name in ('nama_penerima', 'jabatan_penerima', 'kontak_penerima'):
                                expected.pop(name)
                        for name, value in expected.items():
                            expect(field(name)).to_have_value(value)
                            assert field(name).evaluate('element => element.readOnly'), name
                        expect(preview).to_contain_text(company['nama_customer'])
                        expect(preview).to_contain_text(sender['nama'])

                    def download_pdf(kind, expected):
                        with page.expect_download() as pending:
                            page.locator('#billing-document-pdf').click()
                        destination = Path(temporary) / (kind + '.pdf')
                        pending.value.save_as(destination)
                        reader = PdfReader(io.BytesIO(destination.read_bytes()))
                        text = ' '.join('\n'.join(pdf_page.extract_text() for pdf_page in reader.pages).split())
                        for value in expected:
                            assert ' '.join(value.split()) in text, (kind, value, text[:500])
                        expect(page.locator('#billing-document-pdf')).to_be_enabled()

                    for kind in BILLING_KINDS + PRESENTATIONS:
                        open_document(kind)
                        field('selected_company_id').select_option(company_id)
                        field('selected_sender_employee_id').select_option(sender_id)
                        recipient_options = field('selected_recipient_employee_id').locator('option')
                        assert recipient_id in recipient_options.evaluate_all('items => items.map(item => item.value)')
                        assert other_employee_id in recipient_options.evaluate_all('items => items.map(item => item.value)')
                        assert sender_id in recipient_options.evaluate_all('items => items.map(item => item.value)')
                        if kind not in ('e_invoice_1', 'e_invoice_2'):
                            page.locator(f'#billing-recipient-signer-options input[value="{recipient_id}"]').check()
                        if kind in BILLING_KINDS:
                            field('selected_invoice_id').select_option(invoice_id)
                        else:
                            expect(field('selected_invoice_id')).to_have_value('')
                            field('nama_bank').fill('Bank Uji Sinkronisasi')
                            field('alamat_bank').fill('Jalan Bank 20, Jakarta')
                            if kind == 'dokumen_presentasi_skbdn':
                                field('nomor_skbdn').fill('SKBDN-DIRECTORY-001')
                        field('tanggal_surat').fill('2026-10-20')
                        if not field('nomor_surat').evaluate('element => element.readOnly'):
                            field('nomor_surat').fill('DOC-' + kind.upper())
                        field('catatan').fill('Catatan khusus ' + kind)
                        assert_bound()
                        expect(preview).to_contain_text('Catatan khusus ' + kind)

                        if kind == BILLING_KINDS[0]:
                            field('selected_company_id').select_option(other_company_id)
                            expect(preview).to_contain_text(OTHER_COMPANY_NAME)
                            assert preview.locator('img[src="x"]').count() == 0
                            assert page.evaluate('window.__directoryUnsafe') is None
                            expect(field('selected_recipient_employee_id')).to_have_value(recipient_id)
                            expect(field('nama_penerima')).to_have_value(RECIPIENT['nama'])
                            expect(page.locator('#billing-document-pdf')).to_be_enabled()
                            field('selected_company_id').select_option(company_id)
                            assert_bound()
                        saved = save()
                        for name, value in (('selected_company_id', company_id),
                                            ('selected_sender_employee_id', sender_id),
                                            ('selected_recipient_employee_id', '' if kind in ('e_invoice_1', 'e_invoice_2') else recipient_id)):
                            assert saved['fields'][name] == value
                        page.reload()
                        expect(field('selected_company_id')).to_have_value(company_id)
                        expect(field('selected_sender_employee_id')).to_have_value(sender_id)
                        expect(field('selected_recipient_employee_id')).to_have_value('' if kind in ('e_invoice_1', 'e_invoice_2') else recipient_id)
                        assert_bound()
                        if kind in ('e_invoice_1', 'dokumen_presentasi_skbdn'):
                            download_pdf(kind, (COMPANY['nama_customer'], SENDER['nama']))
                        for width in (390, 1440):
                            page.set_viewport_size({'width': width, 'height': 1000})
                            page.wait_for_function('document.documentElement.scrollWidth <= innerWidth + 1')
                        print(f'{kind}: master selections, protected fields, preview, persistence and mobile layout: OK')

                    open_document('dokumen_presentasi_skbdn')
                    markup = MARKUP
                    field('catatan').fill(markup)
                    companies[0]['values'].update({
                        'alamat': 'Jalan Pelabuhan Diperbarui 99',
                        'nama_project': 'Proyek Kariangau\nTahap 2',
                        'alamat_project': 'Gudang Kalimantan Diperbarui',
                    })
                    employees[0]['values'].update({'nama': 'Audi Reza\nDiperbarui', 'jabatan': 'Kepala\nTreasury'})
                    employees[1]['values'].update({'nama': 'Budi Santoso Diperbarui', 'no_tlf': '08120000001'})
                    companies = save_rows('/company-directory/perusahaan', companies)
                    employees = save_rows('/company-directory/karyawan', employees)
                    refresh()
                    assert_bound(companies[0]['values'], employees[0]['values'], employees[1]['values'])
                    for name, value in (('nama_proyek', companies[0]['values']['nama_project']),
                                        ('pengirim', employees[0]['values']['nama']),
                                        ('jabatan_pengirim', employees[0]['values']['jabatan'])):
                        assert field(name).evaluate('element => element.tagName') == 'TEXTAREA'
                        assert value in preview.locator(f'[data-doc="{name}"]').all_text_contents()
                    expect(field('catatan')).to_have_value(markup)
                    expect(preview).to_contain_text(markup)
                    assert preview.locator('img[src="x"]').count() == 0
                    assert page.evaluate('window.__directoryUnsafe') is None
                    print('Explicit refresh uses current master values while retaining unsaved plain-text notes: OK')

                    employees[0]['values']['email'] = 'treasury-updated@example.test'
                    employees = save_rows('/company-directory/karyawan', employees)
                    refresh('focus')
                    expect(field('kontak_konfirmasi')).to_have_value(employees[0]['values']['jabatan']
                        + ' – ' + employees[0]['values']['nama_customer']
                        + '\nu.p. ' + employees[0]['values']['nama'] + ' (HP: 08129876543)')
                    expect(field('email_konfirmasi')).to_have_value('treasury-updated@example.test')
                    expect(field('catatan')).to_have_value(markup)
                    employees[1]['values']['jabatan'] = 'Direktur Keuangan Diperbarui'
                    employees = save_rows('/company-directory/karyawan', employees)
                    with page.expect_response(lambda response:
                                              response.url.endswith('/billing-documents/directory'), timeout=22000) as pending:
                        expect(field('jabatan_penerima')).to_have_value('Direktur Keuangan Diperbarui', timeout=22000)
                    assert pending.value.status == 200
                    expect(field('catatan')).to_have_value(markup)
                    field('catatan').fill('Catatan lokal tetap tersimpan setelah sinkronisasi.')
                    saved = save()
                    for name, value in (('nama_proyek', companies[0]['values']['nama_project']),
                                        ('pengirim', employees[0]['values']['nama']),
                                        ('jabatan_pengirim', employees[0]['values']['jabatan'])):
                        assert saved['fields'][name] == value, (name, saved['fields'][name])
                    page.reload()
                    assert_bound(companies[0]['values'], employees[0]['values'], employees[1]['values'])
                    download_pdf('presentation-updated', (companies[0]['values']['alamat'],
                                 employees[0]['values']['nama'], employees[1]['values']['nama']))
                    print('Window focus and periodic refresh synchronize external edits; saved references and PDF use latest data: OK')
                    old_catalog = setup.get('/billing-documents/directory').json
                    page.evaluate("""catalog => {
                        const originalFetch = window.fetch;
                        window.fetch = (url, options) => {
                            if (String(url).endsWith('/billing-documents/directory')) {
                                window.fetch = originalFetch;
                                return new Promise(resolve => {
                                    window.__releaseOldDirectory = () => resolve(new Response(
                                        JSON.stringify(catalog), {status: 200,
                                        headers: {'content-type': 'application/json'}}));
                                });
                            }
                            return originalFetch(url, options);
                        };
                    }""", old_catalog)
                    page.locator('#billing-document-directory-refresh').click()
                    page.wait_for_function("typeof window.__releaseOldDirectory === 'function'")
                    companies[0]['values']['nama_project'] = 'Proyek Kariangau\nTahap 3 Terbaru'
                    employees[0]['values']['jabatan'] = 'Kepala Treasury\nPelaksana Tugas'
                    companies = save_rows('/company-directory/perusahaan', companies)
                    employees = save_rows('/company-directory/karyawan', employees)
                    save()
                    assert_bound(companies[0]['values'], employees[0]['values'], employees[1]['values'])
                    page.evaluate('window.__releaseOldDirectory(); delete window.__releaseOldDirectory;')
                    expect(page.locator('#billing-document-directory-refresh')).to_be_enabled()
                    assert_bound(companies[0]['values'], employees[0]['values'], employees[1]['values'])
                    print('Multiline master text remains exact through refresh/save; delayed older catalog cannot overwrite newer saved data: OK')
                    if screenshot:
                        screenshot.parent.mkdir(parents=True, exist_ok=True)
                        page.screenshot(path=str(screenshot), full_page=True)

                    deleted_sender_name = employees[0]['values']['nama']
                    employees = save_rows('/company-directory/karyawan', employees[1:])
                    refresh()
                    for name in ('pengirim', 'jabatan_pengirim', 'kontak_konfirmasi'):
                        expect(field(name)).to_have_value('')
                    expect(page.locator('#billing-document-directory-status')).to_contain_text(re.compile('tidak tersedia|dihapus', re.I))
                    expect(page.locator('#billing-document-pdf')).to_be_disabled()
                    expect(preview).not_to_contain_text(deleted_sender_name)
                    field('selected_sender_employee_id').select_option('')
                    assert not field('pengirim').evaluate('element => element.readOnly')
                    field('pengirim').fill('Penandatangan Manual')
                    field('jabatan_pengirim').fill('Kepala Unit')

                    companies = save_rows('/company-directory/perusahaan', companies[1:])
                    refresh()
                    for name in ('penerima', 'alamat', 'nama_proyek', 'alamat_proyek', 'lokasi_serah_terima'):
                        expect(field(name)).to_have_value('')
                    expect(page.locator('#billing-document-pdf')).to_be_disabled()
                    page.locator('#billing-recipient-manual').click()
                    field('selected_company_id').select_option('')
                    assert not field('penerima').evaluate('element => element.readOnly')
                    field('penerima').fill('PT. PENERIMA MANUAL')
                    save()
                    page.reload()
                    for name in ('selected_company_id', 'selected_sender_employee_id', 'selected_recipient_employee_id'):
                        expect(field(name)).to_have_value('')
                    expect(field('penerima')).to_have_value('PT. PENERIMA MANUAL')
                    expect(field('pengirim')).to_have_value('Penandatangan Manual')
                    expect(page.locator('#billing-document-pdf')).to_be_enabled()
                    assert not errors, errors
                    print('Deleted master records clear protected values and block PDF; unlinking restores manual editing without stale data: OK')
                    print('All document directory synchronization checks passed without JavaScript errors.')
                finally:
                    browser.close()
        finally:
            server.close()
            thread.join(timeout=5)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--screenshot', type=Path)
    run(parser.parse_args().screenshot)
