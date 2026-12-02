"""Exercise upload/download notifications against an isolated database."""
import io
import sys
import tempfile
import threading
from pathlib import Path

from openpyxl import Workbook
from playwright.sync_api import expect, sync_playwright
from waitress import create_server

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import create_app


def run():
    with tempfile.TemporaryDirectory() as temporary:
        app = create_app({'DATABASE': str(Path(temporary) / 'transfers.sqlite3'),
                          'SECRET_KEY': 'transfer-test', 'TESTING': True, 'AUTH_REQUIRED': False})
        server = create_server(app, host='127.0.0.1', port=0, threads=8)
        thread = threading.Thread(target=server.run, daemon=True)
        thread.start()
        base = f'http://127.0.0.1:{server.effective_port}'
        workbook = Workbook()
        workbook.active.append(['Kode', 'Nama'])
        workbook.active.append(['0001', 'Pelanggan uji transfer'])
        output = io.BytesIO()
        workbook.save(output)
        workbook.close()
        try:
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(channel='msedge', headless=True)
                page = browser.new_page(viewport={'width': 1280, 'height': 900})
                errors = []
                page.on('pageerror', lambda error: errors.append(str(error)))
                page.goto(base + '/?page=soldto_customer')
                picker = page.locator('.excel-upload-form input[type=file]')
                picker.set_input_files({'name': 'pelanggan.xlsx', 'mimeType':
                                       'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
                                       'buffer': output.getvalue()})
                page.locator('.excel-upload-form button[type=submit]').click()
                completed = page.locator('.file-transfer[data-state=done]')
                expect(completed).to_be_visible()
                expect(completed.locator('.file-transfer-name')).to_have_text('pelanggan.xlsx')
                expect(completed.locator('progress')).to_have_attribute('value', '100')
                expect(completed.get_by_role('button', name='Upload lagi')).to_be_visible()
                rect = completed.bounding_box()
                assert rect['height'] < 300 and rect['x'] > 800, rect
                expect(page.locator('.data-table-panel')).to_contain_text('Pelanggan uji transfer')
                artifacts = Path(__file__).resolve().parents[1] / '.test-artifacts'
                artifacts.mkdir(exist_ok=True)
                page.screenshot(path=str(artifacts / 'transfer-upload.png'))
                completed.get_by_role('button', name='Tutup').click()
                with page.expect_download() as pending:
                    page.get_by_role('link', name='Download Excel', exact=False).click()
                downloaded = pending.value
                assert downloaded.failure() is None
                expect(completed).to_be_visible()
                expect(completed.locator('.file-transfer-message')).to_contain_text('browser')
                completed.get_by_role('button', name='Tutup').click()
                # A real failed upload must survive the redirect as an error card.
                picker.set_input_files({'name': 'rusak.xlsx', 'mimeType': 'application/octet-stream',
                                       'buffer': b'not an excel workbook'})
                page.locator('.excel-upload-form button[type=submit]').click()
                failed = page.locator('.file-transfer[data-state=error]')
                expect(failed).to_be_visible()
                expect(failed.locator('.file-transfer-name')).to_have_text('rusak.xlsx')
                expect(failed.locator('.file-transfer-percent')).to_have_text('')
                failed.get_by_role('button', name='Tutup').click()
                # Download errors must not cause a navigation or a success notice.
                page.evaluate("SIGTransfers.download('/missing-transfer-file', 'missing.pdf')")
                expect(failed).to_be_visible()
                expect(failed.locator('.file-transfer-message')).to_contain_text('belum dapat diunduh')
                failed.get_by_role('button', name='Tutup').click()
                # Hold a response so the cancel button can abort an actual pending request.
                held = []
                page.route('**/slow-transfer-download', lambda route: held.append(route))
                page.evaluate("void SIGTransfers.download('/slow-transfer-download', 'slow.pdf')")
                active = page.locator('.file-transfer[data-state=active]')
                expect(active).to_be_visible()
                active.get_by_role('button', name='Batalkan').click()
                expect(failed.locator('.file-transfer-message')).to_have_text('Unduhan dibatalkan.')
                for route in held:
                    route.abort()
                failed.get_by_role('button', name='Tutup').click()
                # Already generated blob links keep their existing download behavior.
                with page.expect_download():
                    page.evaluate("""() => {
                        const link = document.createElement('a');
                        link.href = URL.createObjectURL(new Blob(['hello'], {type: 'text/plain'}));
                        link.download = 'generated.txt'; document.body.append(link); link.click(); link.remove();
                    }""")
                expect(completed).to_be_visible()
                page.set_viewport_size({'width': 320, 'height': 760})
                rect = completed.bounding_box()
                assert rect['x'] >= 0 and rect['x'] + rect['width'] <= 320
                assert rect['height'] < 300 and rect['y'] > 400
                page.screenshot(path=str(artifacts / 'transfer-mobile.png'))
                assert not errors, errors
                browser.close()
                print('Transfers: upload persistence, valid file, invalid file, download, errors, generated files and mobile OK')
        finally:
            server.close()
            thread.join(timeout=5)


if __name__ == '__main__':
    run()
