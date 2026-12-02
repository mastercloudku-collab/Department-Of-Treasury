"""Exercise company and employee worksheets in Microsoft Edge.

Run with ``.venv/Scripts/python.exe tests/browser_company_directory.py``.
All browser and API writes use an isolated temporary SQLite database.
"""
import argparse
import copy
import io
import json
import re
import sys
import tempfile
import threading
from contextlib import contextmanager
from pathlib import Path

from openpyxl import load_workbook
from playwright.sync_api import expect, sync_playwright
from waitress import create_server

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import create_app


SHEETS = {
    'perusahaan': {
        'page': 'database_perusahaan',
        'title': 'Data Perusahaan',
        'columns': (
            ('group', 'Group'), ('nama_customer', 'Nama Customer'),
            ('alamat', 'Alamat'), ('alamat_pajak', 'Alamat Pajak'),
            ('nama_project', 'Nama Project'),
            ('alamat_project', 'Alamat Project'), ('status_project', 'Status Project'),
        ),
        'rows': (
            ('WIKA GROUP', 'PT. WIJAYA KARYA BETON', 'jakarta', 'alamat pajak jakarta',
             'proyek kariangau', 'kalimantan', 'aktif'),
            ('WIKA GROUP', 'PT. WIJAYA KARYA', 'Bandung', 'alamat pajak bandung',
             '=SUM(1,2)', '+62800123', 'Aktif'),
            ('SEMEN INDONESIA', 'PT. SEMEN INDONESIA', 'Surabaya', 'alamat pajak surabaya',
             '@proyek kedua', '-001234', 'Selesai'),
        ),
    },
    'karyawan': {
        'page': 'database_karyawan',
        'title': 'Data Karyawan',
        'columns': (
            ('group', 'Group'), ('nama_customer', 'Nama Customer'),
            ('alamat', 'Alamat'), ('nama', 'Nama'), ('no_pegawai', 'No. Pegawai'),
            ('jabatan', 'Jabatan'), ('no_tlf', 'No. Tlf'), ('email', 'Email'),
            ('status_bekerja', 'Status Bekerja'), ('status_esign', 'Status E-sign'),
            ('spesimen', 'Spesimen'),
        ),
        'rows': (
            ('SEMEN INDONESIA', 'PT. SEMEN INDONESIA', 'JAKARTA', 'Audi Reza R.',
             '00123445', 'SM of Commercial Finance 2', '00123456',
             'audi@example.com', 'Aktif', 'Aktif', 'Spesimen Audi'),
            ('WIKA GROUP', 'PT. WIJAYA KARYA BETON', 'Bandung', 'Budi Santoso',
             '00001234', 'Finance', '00005678', 'budi@example.com',
             'Aktif', 'Belum Aktif', '=SUM(1,2)'),
            ('SEMEN INDONESIA', 'PT. SEMEN INDONESIA', 'Surabaya', 'Citra Dewi',
             '00009876', 'Treasury', '00004321', 'citra@example.com',
             'Aktif', 'Aktif', '@Spesimen Citra'),
        ),
    },
}


@contextmanager
def running_server(config):
    server = create_server(create_app(config), host='127.0.0.1', port=0)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    try:
        yield f'http://127.0.0.1:{server.effective_port}'
    finally:
        server.close()
        thread.join(timeout=5)


class DirectorySheet:
    def __init__(self, page, base, kind):
        self.page = page
        self.base = base
        self.kind = kind
        self.spec = SHEETS[kind]
        self.endpoint = f'{base}/company-directory/{kind}'
        self.rows = page.locator('#directory-body tr[data-row]')

    def open(self):
        self.page.goto(f'{self.base}/?page={self.spec["page"]}')
        self.assert_open()

    def assert_open(self):
        expect(self.page.locator('#directory-sheet')).to_be_visible()
        expect(self.page.locator('#directory-add-row')).to_be_enabled()
        expect(self.page.locator('.directory-nav')).to_have_attribute('open', '')
        expect(self.page.locator('.directory-nav a[aria-current="page"]')).to_have_text(
            self.spec['title'])
        expect(self.page.locator('.directory-nav .nav-subitem')).to_have_text(
            ['Data Perusahaan', 'Data Karyawan', 'Data Bank', 'Data Perpajakan'])

    def cell(self, row, field):
        return self.rows.nth(row).locator(f'input[data-field="{field}"]')

    def ensure_rows(self, count):
        while self.rows.count() < count:
            self.page.locator('#directory-add-row').click()

    def assert_values(self, expected):
        for index, values in enumerate(expected):
            for field, value in values.items():
                expect(self.cell(index, field)).to_have_value(value)

    def state(self):
        response = self.page.context.request.get(self.endpoint + '/data')
        assert response.status == 200, response.text()
        return response.json()

    def save(self, status=200):
        with self.page.expect_response(
                lambda response: response.url == self.endpoint + '/save'
                and response.request.method == 'POST') as pending:
            self.page.locator('#directory-save').click()
        response = pending.value
        assert response.status == status, response.text()
        expect(self.page.locator('#directory-scroll')).to_have_attribute('aria-busy', 'false')
        return response.json()

    def paste(self, row, field, text):
        self.cell(row, field).evaluate("""(element, value) => {
            const clipboard = new DataTransfer();
            clipboard.setData('text/plain', value);
            element.dispatchEvent(new ClipboardEvent('paste', {
                bubbles: true, cancelable: true, clipboardData: clipboard
            }));
        }""", text)

    def reload(self, accept):
        self.page.once('dialog', lambda dialog: dialog.accept() if accept else dialog.dismiss())
        if accept:
            with self.page.expect_response(
                    lambda response: response.url == self.endpoint + '/data') as pending:
                self.page.locator('#directory-reload').click()
            assert pending.value.status == 200, pending.value.text()
        else:
            self.page.locator('#directory-reload').click()

    def download(self, temporary, expected):
        with self.page.expect_download() as pending:
            self.page.locator('#directory-download').click()
        downloaded = pending.value
        assert downloaded.suggested_filename.endswith('.xlsx')
        target = Path(temporary) / f'exported-{self.kind}.xlsx'
        downloaded.save_as(target)
        workbook = load_workbook(io.BytesIO(target.read_bytes()), data_only=False)
        try:
            worksheet = workbook.active
            labels = [label for _, label in self.spec['columns']]
            assert list(next(worksheet.iter_rows(values_only=True))) == ['No.', *labels]
            assert worksheet.max_row == len(expected) + 1
            assert worksheet.max_column == len(labels) + 1
            for index, values in enumerate(expected, 2):
                assert worksheet.cell(index, 1).value == index - 1
                for column, (field, _) in enumerate(self.spec['columns'], 2):
                    cell = worksheet.cell(index, column)
                    assert cell.value == values[field], (field, cell.value, values[field])
                    assert cell.data_type == 's', (field, cell.data_type)
            assert not any(cell.data_type == 'f'
                           for row in worksheet for cell in row)
        finally:
            workbook.close()


def exercise_sheet(sheet, temporary):
    page = sheet.page
    columns = sheet.spec['columns']
    expected = [dict(zip((field for field, _ in columns), row))
                for row in sheet.spec['rows']]
    sheet.assert_open()
    assert sheet.state()['rows'] == []
    headers = page.locator('#directory-sheet thead tr:last-child th[scope="col"]').all_text_contents()
    # The final action column has no data header and is intentionally excluded.
    assert [text.strip() for text in headers[:len(columns) + 1]] == [
        'No.', *(label for _, label in columns)], headers

    initial_count = sheet.rows.count()
    assert initial_count > 0
    page.locator('#directory-add-row').click()
    expect(sheet.rows).to_have_count(initial_count + 1)
    sheet.rows.last.locator('[data-delete-row]').click()
    expect(sheet.rows).to_have_count(initial_count)
    sheet.ensure_rows(3)

    for field, label in columns:
        cell = sheet.cell(0, field)
        expect(cell).to_have_attribute('aria-label', f'{label} baris 1')
        expect(cell).to_have_attribute('data-row', '0')
        cell.fill(expected[0][field])
    # Excel's Windows clipboard uses CRLF and normally includes a final newline.
    payload = '\r\n'.join('\t'.join(row) for row in sheet.spec['rows'][1:]) + '\r\n'
    sheet.paste(1, columns[0][0], payload)
    sheet.assert_values(expected)
    sheet.cell(0, columns[0][0]).focus()
    page.keyboard.press('Tab')
    expect(sheet.cell(0, columns[1][0])).to_be_focused()
    sheet.cell(0, columns[0][0]).focus()
    page.keyboard.press('Enter')
    expect(sheet.cell(1, columns[0][0])).to_be_focused()
    saved = sheet.save()
    assert [row['values'] for row in saved['rows']] == expected, saved
    assert len({row['id'] for row in saved['rows']}) == len(expected)
    expect(page.locator('#directory-count')).to_contain_text(re.compile(r'\b3\b'))
    page.reload()
    sheet.assert_open()
    sheet.assert_values(expected)
    sheet.download(temporary, expected)
    print(f'{sheet.spec["title"]}: manual input, CRLF paste, keyboard, save and textual XLSX: OK')

    original_address = expected[0]['alamat']
    sheet.cell(0, 'alamat').fill('DRAF BELUM DISIMPAN')
    sheet.reload(accept=False)
    expect(sheet.cell(0, 'alamat')).to_have_value('DRAF BELUM DISIMPAN')
    sheet.reload(accept=True)
    expect(sheet.cell(0, 'alamat')).to_have_value(original_address)

    # A separate HTTP request represents a second tab saving a newer revision.
    external = copy.deepcopy(sheet.state())
    external['rows'][0]['values']['alamat'] = original_address + ' diperbarui di tab lain'
    csrf = page.locator('#directory-sheet').get_attribute('data-csrf')
    response = page.context.request.post(sheet.endpoint + '/save', form={
        'csrf': csrf, 'revision': str(external['revision']),
        'rows': json.dumps(external['rows']),
    })
    assert response.status == 200, response.text()
    expected[0]['alamat'] = external['rows'][0]['values']['alamat']
    sheet.cell(0, 'alamat').fill('DRAF LOKAL SETELAH KONFLIK')
    rejected = sheet.save(status=409)
    assert rejected.get('error'), rejected
    expect(page.locator('#directory-status')).to_contain_text(
        re.compile(r'berubah|tab lain|muat ulang', re.I))
    expect(sheet.cell(0, 'alamat')).to_have_value('DRAF LOKAL SETELAH KONFLIK')
    assert sheet.state()['rows'][0]['values']['alamat'] == expected[0]['alamat']
    sheet.reload(accept=False)
    expect(sheet.cell(0, 'alamat')).to_have_value('DRAF LOKAL SETELAH KONFLIK')
    sheet.reload(accept=True)
    sheet.assert_values(expected)

    page.once('dialog', lambda dialog: dialog.dismiss())
    sheet.rows.nth(1).locator('[data-delete-row]').click()
    sheet.assert_values(expected)
    page.once('dialog', lambda dialog: dialog.accept())
    sheet.rows.nth(1).locator('[data-delete-row]').click()
    expected.pop(1)
    saved = sheet.save()
    assert [row['values'] for row in saved['rows']] == expected
    page.reload()
    sheet.assert_values(expected)
    print(f'{sheet.spec["title"]}: reload confirmation, conflict draft and confirmed deletion: OK')

    for width in (320, 390, 768, 1440):
        page.set_viewport_size({'width': width, 'height': 1000})
        page.wait_for_function('document.documentElement.scrollWidth <= innerWidth + 1')
        if width <= 390:
            scroll = page.locator('#directory-scroll')
            assert scroll.evaluate('element => element.scrollWidth > element.clientWidth')
            scroll.evaluate('element => element.scrollLeft = element.scrollWidth')
            assert scroll.evaluate('element => element.scrollLeft > 0')
    print(f'{sheet.spec["title"]}: no page overflow at 320, 390, 768 and 1440 pixels: OK')

    other_kind = 'karyawan' if sheet.kind == 'perusahaan' else 'perusahaan'
    other_spec = SHEETS[other_kind]
    if page.locator('#app-sidebar').is_hidden():
        page.locator('#sidebar-toggle').click()
    link = page.locator('.directory-nav').get_by_role('link', name=other_spec['title'], exact=True)
    sheet.cell(0, 'alamat').fill('DRAF SEBELUM PINDAH HALAMAN')
    link.click()
    expect(page.locator('[data-unsaved-confirm]')).to_be_visible()
    page.locator('[data-unsaved-stay]').click()
    expect(page).to_have_url(re.compile(r'[?&]page=' + sheet.spec['page'] + r'(?:&|$)'))
    expect(sheet.cell(0, 'alamat')).to_have_value('DRAF SEBELUM PINDAH HALAMAN')
    link.click()
    page.locator('[data-unsaved-leave]').click()
    expect(page).to_have_url(re.compile(r'[?&]page=' + other_spec['page'] + r'(?:&|$)'))
    DirectorySheet(page, sheet.base, other_kind).assert_open()
    assert [row['values'] for row in sheet.state()['rows']] == expected
    print(f'{sheet.spec["title"]}: unsaved navigation can be cancelled or confirmed: OK')
    return expected


def run(screenshot=None):
    with tempfile.TemporaryDirectory() as temporary:
        config = {
            'DATABASE': str(Path(temporary) / 'directory-browser.sqlite3'),
            'SECRET_KEY': 'company-directory-browser-test', 'TESTING': True,
            'AUTH_REQUIRED': False,
        }
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(channel='msedge', headless=True)
            try:
                page = browser.new_page(viewport={'width': 1440, 'height': 1000})
                errors = []
                page.on('pageerror', lambda error: errors.append(str(error)))
                expected = {}
                with running_server(config) as base:
                    for kind in SHEETS:
                        sheet = DirectorySheet(page, base, kind)
                        sheet.open()
                        expected[kind] = exercise_sheet(sheet, temporary)
                    # Each worksheet retains its own rows after using the other.
                    for kind, rows in expected.items():
                        sheet = DirectorySheet(page, base, kind)
                        sheet.open()
                        sheet.assert_values(rows)
                        assert [row['values'] for row in sheet.state()['rows']] == rows

                # Recreate both the Flask application and server against the same
                # temporary database; this never opens the user's business data.
                with running_server(config) as base:
                    for kind, rows in expected.items():
                        sheet = DirectorySheet(page, base, kind)
                        sheet.open()
                        sheet.assert_values(rows)
                        assert [row['values'] for row in sheet.state()['rows']] == rows
                    if screenshot:
                        screenshot.parent.mkdir(parents=True, exist_ok=True)
                        page.screenshot(path=str(screenshot), full_page=True)
                assert not errors, errors
                print('Independent sheets, application restart persistence and no JavaScript errors: OK')
            finally:
                browser.close()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--screenshot', type=Path, help='Save the employee worksheet screenshot')
    run(parser.parse_args().screenshot)
