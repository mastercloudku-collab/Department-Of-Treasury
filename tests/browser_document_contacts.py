"""Verify reusable city and independent document contact pickers in Edge.

All writes use an isolated temporary SQLite database. Run with
``.venv/Scripts/python.exe tests/browser_document_contacts.py --screenshots
.test-artifacts``. The existing application database and server are never used.
"""
import argparse
import io
import json
import sys
import tempfile
import threading
from pathlib import Path

from playwright.sync_api import expect, sync_playwright
from pypdf import PdfReader
from waitress import create_server

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import create_app


COMPANY = {
    'group': 'WIKA GROUP', 'nama_customer': 'PT WIJAYA KARYA BETON',
    'alamat': 'Jalan Pelabuhan 12, Jakarta', 'nama_project': 'Proyek Kariangau',
    'alamat_project': 'Kariangau, Kalimantan', 'status_project': 'Aktif',
}
SENDER = {
    'group': 'SEMEN INDONESIA', 'nama_customer': 'PT Semen Indonesia (Persero) Tbk.',
    'alamat': 'Jalan Semen 1, Gresik', 'nama': 'Audi Reza R.',
    'no_pegawai': '00123445', 'jabatan': 'SM of Commercial Finance 2',
    'no_tlf': '08129876543', 'email': 'audi@example.test',
    'status_bekerja': 'Aktif', 'status_esign': 'Aktif',
}
CONFIRMATION = {
    **SENDER, 'nama': 'Nyimas Nurhanisah', 'no_pegawai': '00123446',
    'jabatan': 'Unit of Commercial Finance 2', 'no_tlf': '08123039969',
    'email': 'nyimas@example.test',
}
RECIPIENT = {
    'group': 'WIKA GROUP', 'nama_customer': 'PT WIJAYA KARYA BETON',
    'alamat': COMPANY['alamat'], 'nama': 'Budi Santoso',
    'no_pegawai': '00001234', 'jabatan': 'Kepala Keuangan',
    'no_tlf': '08123456789', 'email': 'budi@example.test',
    'status_bekerja': 'Aktif', 'status_esign': 'Aktif',
}
RECIPIENT_CONTACT = {
    **RECIPIENT, 'nama': 'Dewi Lestari', 'no_pegawai': '00001235',
    'jabatan': 'Staf Administrasi', 'no_tlf': '08120000002',
    'email': 'dewi@example.test',
}
MARKUP = '<img src=x onerror="window.__contactsUnsafe=1">'
OTHER_EMPLOYEE = {
    **RECIPIENT, 'group': 'OTHER', 'nama_customer': 'PT PERUSAHAAN LAIN',
    'nama': 'Karyawan Perusahaan Lain', 'no_pegawai': '00009999',
}
MARKUP_EMPLOYEE = {
    **RECIPIENT, 'nama': 'Rina ' + MARKUP, 'no_pegawai': '00001236',
}
CUSTOM_CITY = 'KOTA UJI KONTAK 2026'


def contact(employee):
    return ' - '.join(employee.get(key, '').strip()
                      for key in ('nama', 'no_tlf') if employee.get(key, '').strip())


def confirmation_contact(employee):
    lines = []
    role = ' – '.join(employee.get(key, '').strip()
                      for key in ('jabatan', 'nama_customer') if employee.get(key, '').strip())
    if role:
        lines.append(role)
    person = 'u.p. ' + employee['nama'] if employee.get('nama') else ''
    if employee.get('no_tlf'):
        person += (' ' if person else '') + '(HP: ' + employee['no_tlf'] + ')'
    if person:
        lines.append(person)
    return '\n'.join(lines)


def run(screenshots=None):
    if screenshots:
        screenshots.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as temporary:
        app = create_app({
            'DATABASE': str(Path(temporary) / 'document-contacts.sqlite3'),
            'SECRET_KEY': 'document-contacts-browser-test',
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

        company = save_rows('/company-directory/perusahaan', [
            {'id': None, 'values': COMPANY}])[0]
        employees = save_rows('/company-directory/karyawan', [
            {'id': None, 'values': values} for values in
            (SENDER, CONFIRMATION, RECIPIENT, RECIPIENT_CONTACT, OTHER_EMPLOYEE, MARKUP_EMPLOYEE)
        ])
        sender_id, confirmation_id, recipient_id, contact_id, other_id, markup_id = (
            str(row['id']) for row in employees)
        po_number = 'PO-CONTACTS-001'
        save_rows('/po-direct-selling', [{'id': None, 'values': {
            'soldto': '30520', 'nomor_spb_po': po_number, 'volume_po': '1000',
            'harga_satuan': '750000', 'jenis_material': 'SEMEN CURAH',
        }}])
        invoice = save_rows('/invoices', [{'id': None, 'values': {
            'nomor_surat_npo': 'NPO-CONTACTS-001', 'invoice': 'INV-CONTACTS-001',
            'spb': po_number, 'soldto': '30520', 'quantity': '70',
            'bulan_release': 'Okt-26', 'faktur_pajak': '04002600275162045',
        }}])[0]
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

                    def field(name):
                        return page.locator(f'#billing-document-form [name="{name}"]')

                    def save():
                        with page.expect_response(lambda response:
                                                  response.url.endswith('/billing-documents/save')
                                                  and response.request.method == 'POST') as pending:
                            page.locator('#billing-document-save').click()
                        response = pending.value
                        assert response.status == 200, response.text()
                        expect(page.locator('#billing-document-workspace')).to_have_attribute('aria-busy', 'false')
                        return response.json()

                    def refresh():
                        with page.expect_response(lambda response:
                                                  response.url.endswith('/billing-documents/directory')) as pending:
                            page.locator('#billing-document-directory-refresh').click()
                        assert pending.value.status == 200, pending.value.text()

                    def assert_signers():
                        for name, value in {
                            'pengirim': SENDER['nama'], 'jabatan_pengirim': SENDER['jabatan'],
                            'nama_penerima': RECIPIENT['nama'], 'jabatan_penerima': RECIPIENT['jabatan'],
                        }.items():
                            expect(field(name)).to_have_value(value)
                            assert field(name).evaluate('element => element.readOnly'), name

                    def open_contact(role):
                        if page.locator('#billing-document-details').get_attribute('aria-expanded') == 'false':
                            page.locator('#billing-document-details').click()
                        trigger = page.locator('#billing-open-' + role + '-picker')
                        trigger.click()
                        dialog = page.locator('#billing-contact-picker')
                        expect(dialog).to_be_visible()
                        expect(page.locator('#billing-contact-search')).to_be_focused()
                        assert dialog.evaluate('element => !element.closest("form")')
                        return dialog

                    def choose_contact(role, employee_id, search):
                        dialog = open_contact(role)
                        page.locator('#billing-contact-search').fill(search)
                        option = dialog.locator(f'[data-employee-id="{employee_id}"]')
                        employee = next(row['values'] for row in employees if str(row['id']) == employee_id)
                        expected = confirmation_contact(employee) if role == 'confirmation' else contact(employee)
                        expect(option).to_contain_text(expected, use_inner_text=True)
                        option.click()
                        if role == 'recipient-contact':
                            dialog.locator('#billing-contact-apply').click()
                        expect(dialog).not_to_be_visible()
                        expect(page.locator('#billing-open-' + role + '-picker')).to_be_focused()

                    def choose_recipient_contacts(selections):
                        dialog = open_contact('recipient-contact')
                        for employee_id, search in selections:
                            page.locator('#billing-contact-search').fill(search)
                            option = dialog.locator(f'[data-employee-id="{employee_id}"]')
                            employee = next(row['values'] for row in employees if str(row['id']) == employee_id)
                            expect(option).to_contain_text(contact(employee), use_inner_text=True)
                            option.click()
                        dialog.locator('#billing-contact-apply').click()
                        expect(dialog).not_to_be_visible()
                        expect(page.locator('#billing-open-recipient-contact-picker')).to_be_focused()

                    def choose_mode(role, mode):
                        dialog = open_contact(role)
                        dialog.locator('#billing-contact-' + mode).click()
                        expect(dialog).not_to_be_visible()

                    def assert_no_overflow():
                        page.wait_for_function('document.documentElement.scrollWidth <= innerWidth + 1')

                    page.goto(base + '/?page=surat_pengantar')
                    page.locator('#billing-document-details').click()
                    expect(field('selected_company_id')).to_be_enabled()
                    field('selected_company_id').select_option(str(company['id']))
                    field('selected_sender_employee_id').select_option(sender_id)
                    page.locator(f'#billing-recipient-signer-options input[value="{recipient_id}"]').check()
                    field('selected_invoice_id').select_option(str(invoice['id']))
                    field('tanggal_surat').fill('2026-10-20')
                    expect(field('confirmation_contact_mode')).to_have_value('sender')
                    expect(field('recipient_contact_mode')).to_have_value('recipient')
                    expect(field('kontak_konfirmasi')).to_have_value(confirmation_contact(SENDER))
                    expect(field('kontak_penerima')).to_have_value(contact(RECIPIENT))
                    expect(field('periode')).to_have_value('Oktober 2026')
                    assert_signers()

                    city_trigger = page.locator('#billing-open-place-picker')
                    city_dialog = page.locator('#billing-place-picker')
                    city_search = page.locator('#billing-place-search')
                    original_place = field('tempat_surat').input_value()
                    city_trigger.click()
                    expect(city_dialog).to_be_visible()
                    expect(city_search).to_be_focused()
                    assert city_dialog.evaluate('element => !element.closest("form")')
                    city_search.fill('GRESIK')
                    city_dialog.locator('[data-place="GRESIK"]').click()
                    expect(field('tempat_surat')).to_have_value('GRESIK')
                    expect(city_dialog).not_to_be_visible()
                    expect(city_trigger).to_be_focused()
                    city_trigger.click()
                    city_search.fill('Jakarta')
                    page.keyboard.press('Escape')
                    expect(city_dialog).not_to_be_visible()
                    expect(field('tempat_surat')).to_have_value('GRESIK')
                    expect(city_trigger).to_be_focused()
                    city_trigger.click()
                    city_dialog.locator('[data-close-picker]').first.click()
                    expect(field('tempat_surat')).to_have_value('GRESIK')
                    expect(city_trigger).to_be_focused()
                    assert original_place is not None
                    city_trigger.click()
                    page.locator('#billing-place-custom').fill(CUSTOM_CITY)
                    with page.expect_response(lambda response:
                                              response.url.endswith('/billing-documents/places')
                                              and response.request.method == 'POST') as pending:
                        page.locator('#billing-place-save').click()
                    assert pending.value.status == 200, pending.value.text()
                    expect(city_dialog).not_to_be_visible()
                    expect(field('tempat_surat')).to_have_value(CUSTOM_CITY)
                    saved = save()
                    assert saved['fields']['tempat_surat'] == CUSTOM_CITY
                    assert not any('search' in key or 'place_custom' in key for key in saved['fields'])
                    page.reload()
                    expect(field('tempat_surat')).to_have_value(CUSTOM_CITY)
                    page.goto(base + '/?page=e_invoice_1')
                    expect(field('selected_company_id')).to_be_enabled()
                    city_trigger.click()
                    city_search.fill(CUSTOM_CITY)
                    expect(city_dialog.locator('[data-place]')).to_have_count(1)
                    city_dialog.locator(f'[data-place="{CUSTOM_CITY}"]').click()
                    expect(field('tempat_surat')).to_have_value(CUSTOM_CITY)
                    places = setup.get('/billing-documents/places').json['places']
                    assert places.count(CUSTOM_CITY) == 1, places
                    page.goto(base + '/?page=surat_pengantar')
                    expect(field('selected_sender_employee_id')).to_have_value(sender_id)
                    print('City popup search, cancellation/focus, persistent custom city and document reuse: OK', flush=True)

                    choose_contact('confirmation', confirmation_id, 'Nyimas')
                    expect(field('confirmation_contact_mode')).to_have_value('employee')
                    expect(field('selected_confirmation_employee_id')).to_have_value(confirmation_id)
                    expect(field('kontak_konfirmasi')).to_have_value(confirmation_contact(CONFIRMATION))
                    assert field('kontak_konfirmasi').evaluate('element => element.readOnly')
                    choose_recipient_contacts([(contact_id, 'Dewi'), (recipient_id, 'Budi')])
                    expect(field('recipient_contact_mode')).to_have_value('manual')
                    expect(field('selected_recipient_contact_employee_id')).to_have_value('')
                    recipient_list = contact(RECIPIENT_CONTACT) + '\n' + contact(RECIPIENT)
                    expect(field('kontak_penerima')).to_have_value(recipient_list)
                    assert not field('kontak_penerima').evaluate('element => element.readOnly')
                    assert_signers()
                    paper_two = page.locator('#billing-document-preview .billing-paper').nth(1)
                    expect(paper_two).to_contain_text(CONFIRMATION['nama'])
                    expect(paper_two).to_contain_text(CONFIRMATION['jabatan'])
                    expect(paper_two).to_contain_text('HP: ' + CONFIRMATION['no_tlf'])
                    expect(paper_two).to_contain_text(SENDER['nama'])
                    expect(paper_two).to_contain_text(SENDER['jabatan'])

                    dialog = open_contact('recipient-contact')
                    options = dialog.locator('[data-employee-id]')
                    markup_option = dialog.locator(f'[data-employee-id="{markup_id}"]')
                    expect(markup_option).to_contain_text(MARKUP)
                    expect(markup_option).to_contain_text(MARKUP_EMPLOYEE['no_tlf'])
                    expect(markup_option).not_to_contain_text(MARKUP_EMPLOYEE['jabatan'])
                    expect(markup_option).not_to_contain_text(MARKUP_EMPLOYEE['nama_customer'])
                    assert dialog.locator('img[src="x"]').count() == 0
                    assert page.evaluate('window.__contactsUnsafe') is None
                    page.locator('#billing-contact-search').fill('Karyawan Perusahaan Lain')
                    other_option = dialog.locator(f'[data-employee-id="{other_id}"]')
                    expect(dialog.locator('[data-employee-id]')).to_have_count(1)
                    expect(other_option).to_contain_text(contact(OTHER_EMPLOYEE))
                    page.keyboard.press('Escape')
                    expect(dialog).not_to_be_visible()
                    expect(page.locator('#billing-open-recipient-contact-picker')).to_be_focused()
                    expect(field('selected_recipient_contact_employee_id')).to_have_value('')
                    assert_signers()

                    saved = save()
                    for name, value in {
                        'selected_confirmation_employee_id': confirmation_id,
                        'selected_recipient_contact_employee_id': '',
                        'confirmation_contact_mode': 'employee', 'recipient_contact_mode': 'manual',
                        'nama_konfirmasi': CONFIRMATION['nama'],
                        'jabatan_konfirmasi': CONFIRMATION['jabatan'],
                        'perusahaan_konfirmasi': CONFIRMATION['nama_customer'],
                        'telepon_konfirmasi': CONFIRMATION['no_tlf'],
                        'email_konfirmasi': CONFIRMATION['email'],
                    }.items():
                        assert saved['fields'][name] == value, (name, saved['fields'][name])
                    page.reload()
                    expect(field('selected_confirmation_employee_id')).to_have_value(confirmation_id)
                    expect(field('selected_recipient_contact_employee_id')).to_have_value('')
                    expect(field('kontak_konfirmasi')).to_have_value(confirmation_contact(CONFIRMATION))
                    expect(field('kontak_penerima')).to_have_value(recipient_list)
                    assert_signers()
                    with page.expect_download() as pending:
                        page.locator('#billing-document-pdf').click()
                    destination = Path(temporary) / 'surat-pengantar-contacts.pdf'
                    pending.value.save_as(destination)
                    reader = PdfReader(io.BytesIO(destination.read_bytes()))
                    assert len(reader.pages) == 2, len(reader.pages)
                    pdf_second = ' '.join(reader.pages[1].extract_text().split())
                    for value in (CONFIRMATION['nama'], CONFIRMATION['jabatan'],
                                  'HP: ' + CONFIRMATION['no_tlf'], SENDER['nama'], SENDER['jabatan']):
                        assert value in pdf_second, (value, pdf_second)
                    pdf_all = ' '.join(' '.join(p.extract_text().split()) for p in reader.pages)
                    assert RECIPIENT_CONTACT['nama'] in pdf_all
                    assert RECIPIENT['nama'] in pdf_all
                    assert contact(RECIPIENT_CONTACT) in pdf_all
                    assert contact(RECIPIENT) in pdf_all
                    assert 'Oktober 2026' in pdf_all
                    assert 'Okt-26' not in pdf_all
                    assert CONFIRMATION['email'] not in pdf_second
                    assert setup.get('/invoices/data').json['rows'][0]['values']['bulan_release'] == 'Okt-26'
                    if screenshots:
                        paper_two.screenshot(path=str(screenshots / 'document-page-two-contacts.png'))
                    print('Independent confirmation and multiple name/phone recipient contacts preserve signers and render in the two-page PDF: OK', flush=True)

                    for width in (390, 1440):
                        page.set_viewport_size({'width': width, 'height': 1000})
                        assert_no_overflow()
                        dialog = open_contact('confirmation')
                        assert_no_overflow()
                        geometry = dialog.evaluate('element => { const r = element.getBoundingClientRect(); return {left:r.left,right:r.right}; }')
                        assert geometry['left'] >= -1 and geometry['right'] <= width + 1, geometry
                        if screenshots and width == 1440:
                            page.screenshot(path=str(screenshots / 'document-contact-popups.png'), full_page=True)
                        page.keyboard.press('Escape')
                        expect(dialog).not_to_be_visible()
                        expect(page.locator('#billing-open-confirmation-picker')).to_be_focused()

                    employees[1]['values'].update({
                        'nama': 'Nyimas Nurhanisah Diperbarui', 'jabatan': 'Unit Finance Diperbarui',
                        'no_tlf': '08123030001', 'email': 'nyimas-updated@example.test',
                    })
                    employees[3]['values'].update({'nama': 'Dewi Lestari Diperbarui', 'no_tlf': '08120000003'})
                    employees = save_rows('/company-directory/karyawan', employees)
                    refresh()
                    expect(field('kontak_konfirmasi')).to_have_value(confirmation_contact(employees[1]['values']))
                    expect(field('kontak_penerima')).to_have_value(recipient_list)
                    assert_signers()
                    save()
                    page.reload()
                    expect(field('kontak_konfirmasi')).to_have_value(confirmation_contact(employees[1]['values']))
                    expect(field('kontak_penerima')).to_have_value(recipient_list)
                    assert_signers()
                    print('Linked contact master updates and manual recipient name/phone lists preserve both signers; mobile dialogs fit and focus returns: OK', flush=True)

                    choose_mode('confirmation', 'manual')
                    choose_mode('recipient-contact', 'manual')
                    expect(field('confirmation_contact_mode')).to_have_value('manual')
                    expect(field('recipient_contact_mode')).to_have_value('manual')
                    for name in ('kontak_konfirmasi', 'kontak_penerima'):
                        assert not field(name).evaluate('element => element.readOnly'), name
                    field('kontak_konfirmasi').fill('Unit Kontak Manual\nu.p. Petugas Manual (HP: 0812111222)')
                    field('kontak_penerima').fill('Penerima Manual · 0812333444')
                    save()
                    page.reload()
                    expect(field('kontak_konfirmasi')).to_have_value('Unit Kontak Manual\nu.p. Petugas Manual (HP: 0812111222)')
                    expect(field('kontak_penerima')).to_have_value('Penerima Manual · 0812333444')
                    assert_signers()
                    choose_mode('confirmation', 'follow')
                    choose_mode('recipient-contact', 'follow')
                    expect(field('confirmation_contact_mode')).to_have_value('sender')
                    expect(field('recipient_contact_mode')).to_have_value('recipient')
                    expect(field('kontak_konfirmasi')).to_have_value(confirmation_contact(SENDER))
                    expect(field('kontak_penerima')).to_have_value(contact(RECIPIENT))
                    assert_signers()
                    print('Manual contacts remain editable and persist; follow-signer choices restore legacy sources: OK', flush=True)

                    choose_contact('confirmation', confirmation_id, 'Nyimas')
                    choose_recipient_contacts([(contact_id, 'Dewi')])
                    removed_contact_text = contact(next(
                        row['values'] for row in employees if str(row['id']) == contact_id))
                    employees = save_rows('/company-directory/karyawan', [row for row in employees
                        if str(row['id']) not in (confirmation_id, contact_id)])
                    refresh()
                    expect(field('kontak_konfirmasi')).to_have_value('')
                    expect(field('kontak_penerima')).to_have_value(removed_contact_text)
                    expect(page.locator('#billing-document-directory-status')).to_contain_text('tidak tersedia')
                    expect(page.locator('#billing-document-pdf')).to_be_disabled()
                    expect(paper_two).not_to_contain_text('Nyimas Nurhanisah Diperbarui')
                    assert_signers()
                    choose_mode('confirmation', 'follow')
                    choose_mode('recipient-contact', 'follow')
                    expect(page.locator('#billing-document-pdf')).to_be_enabled()
                    assert_signers()
                    assert not errors, errors
                    print('Deleted linked confirmation contacts clear stale data while manual recipient contacts remain and both signers stay intact: OK', flush=True)
                    print('All document contact popup checks passed without JavaScript errors.', flush=True)
                finally:
                    browser.close()
        finally:
            server.close()
            thread.join(timeout=5)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--screenshots', type=Path)
    run(parser.parse_args().screenshots)
