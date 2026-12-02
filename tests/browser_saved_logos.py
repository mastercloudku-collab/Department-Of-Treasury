"""Exercise saving, reusing and deleting logos in installed Microsoft Edge.

Run directly with ``.venv/Scripts/python.exe tests/browser_saved_logos.py``.
All uploads and saved records use an isolated temporary database.
"""
import argparse
import io
import sys
import tempfile
import threading
from pathlib import Path

from PIL import Image
from playwright.sync_api import expect, sync_playwright
from pypdf import PdfReader
from waitress import create_server

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import create_app
from browser_specimens import assert_image_transform, assert_rendered, drag, fixtures, input_value


def run(screenshot=None):
    pdf_bytes, image_bytes = fixtures()
    second_image = io.BytesIO()
    Image.new('RGBA', (200, 80), (140, 30, 30, 255)).save(second_image, format='PNG')
    with tempfile.TemporaryDirectory() as temporary:
        app = create_app({'DATABASE': str(Path(temporary) / 'saved-logos.sqlite3'),
                          'SECRET_KEY': 'saved-logos-browser-test', 'TESTING': True,
                          'AUTH_REQUIRED': False})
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
                    for kind in ('signature', 'stamp'):
                        page.goto(base + '/?page=' + kind)
                        assert page.locator('#logo-library').count() == 0
                    page.goto(base + '/?page=logo')
                    expect(page.locator('#logo-library')).to_be_visible()
                    expect(page.locator('#logo-library-empty')).to_be_visible()
                    assert page.locator('#logo-save').get_attribute('type') == 'button'

                    def upload_logo(data, filename):
                        page.locator('input[name="image"]').set_input_files({
                            'name': filename, 'mimeType': 'image/png', 'buffer': data})

                    def save_logo(data, filename, name):
                        upload_logo(data, filename)
                        page.locator('#logo-name').fill(name)
                        with page.expect_response(lambda response: response.url.endswith('/specimens/logos')
                                                  and response.request.method == 'POST') as saved:
                            page.locator('#logo-save').click()
                        response = saved.value
                        assert response.status in (200, 201), response.text()
                        return response.json()['logo']

                    first = save_logo(image_bytes, 'logo-utama.png', 'Logo utama')
                    card = page.locator(f'#logo-list [data-logo-id="{first["id"]}"]')
                    expect(card).to_be_visible()
                    expect(card).to_contain_text('Logo utama')
                    expect(page.locator('#logo-library-empty')).to_be_hidden()
                    assert page.locator('input[name="pdf"]').input_value() == ''
                    print('Logo saves without requiring a PDF: OK')

                    page.reload()
                    card = page.locator(f'#logo-list [data-logo-id="{first["id"]}"]')
                    expect(card).to_be_visible()
                    expect(card).to_contain_text('Logo utama')
                    upload_logo(second_image.getvalue(), 'temporary.png')
                    card.locator('[data-logo-use]').click()
                    expect(page.locator('input[name="logo_id"]')).to_have_value(str(first['id']))
                    expect(page.locator('#logo-selected')).to_contain_text('Logo utama')
                    assert page.locator('input[name="image"]').input_value() == ''
                    assert not page.locator('input[name="image"]').evaluate('input => input.required')
                    print('Saved logo persists after reload and replaces the pending upload: OK')

                    page.locator('input[name="pdf"]').set_input_files({
                        'name': 'original.pdf', 'mimeType': 'application/pdf', 'buffer': pdf_bytes})
                    assert_rendered(page, 612, 792)
                    overlay = page.locator('#specimen-overlay')
                    expect(overlay).to_be_visible()
                    before_x, before_y = input_value(page, 'x'), input_value(page, 'y')
                    drag(page, overlay, -60, -40)
                    assert input_value(page, 'x') < before_x - 1
                    assert input_value(page, 'y') < before_y - 1
                    previous_width = input_value(page, 'width')
                    drag(page, page.locator('#specimen-resize'), 30, 12)
                    assert input_value(page, 'width') > previous_width + 1
                    final_x = input_value(page, 'x')
                    final_y = input_value(page, 'y')
                    final_width = input_value(page, 'width')
                    with page.expect_download() as downloaded:
                        page.locator('#specimen-form button[type="submit"]').click()
                    result = PdfReader(downloaded.value.path())
                    assert len(result.pages) == 2
                    assert len(result.pages[0].images) == 1
                    assert len(result.pages[1].images) == 0
                    assert 'Original PDF page 1' in result.pages[0].extract_text()
                    assert_image_transform(result.pages[0], final_x, final_y, final_width)
                    print('Saved logo drags, resizes and exports at the chosen PDF position: OK')

                    second = save_logo(second_image.getvalue(), 'cadangan.png', 'Logo cadangan')
                    expect(page.locator('input[name="logo_id"]')).not_to_have_value(str(first['id']))
                    first_card = page.locator(f'#logo-list [data-logo-id="{first["id"]}"]')
                    second_card = page.locator(f'#logo-list [data-logo-id="{second["id"]}"]')
                    expect(second_card).to_be_visible()
                    first_card.locator('[data-logo-use]').click()
                    expect(page.locator('input[name="logo_id"]')).to_have_value(str(first['id']))
                    expect(overlay).to_be_visible()

                    page.once('dialog', lambda dialog: dialog.dismiss())
                    first_card.locator('[data-logo-delete]').click()
                    expect(first_card).to_be_visible()
                    expect(page.locator('input[name="logo_id"]')).to_have_value(str(first['id']))
                    page.once('dialog', lambda dialog: dialog.accept())
                    with page.expect_response(lambda response: response.url.endswith(f'/specimens/logos/{first["id"]}/delete')) as deleted:
                        first_card.locator('[data-logo-delete]').click()
                    assert deleted.value.status == 200
                    expect(first_card).to_have_count(0)
                    expect(second_card).to_be_visible()
                    expect(page.locator('input[name="logo_id"]')).to_have_value('')
                    expect(overlay).to_be_hidden()
                    assert page.locator('input[name="image"]').evaluate('input => input.required')
                    expect(page.locator('#specimen-form button[type="submit"]')).to_be_disabled()
                    print('Delete confirmation can be cancelled; confirmed deletion clears the selected preview: OK')

                    page.reload()
                    expect(page.locator(f'#logo-list [data-logo-id="{first["id"]}"]')).to_have_count(0)
                    expect(page.locator(f'#logo-list [data-logo-id="{second["id"]}"]')).to_be_visible()
                    page.once('dialog', lambda dialog: dialog.accept())
                    page.locator(f'#logo-list [data-logo-id="{second["id"]}"] [data-logo-delete]').click()
                    expect(page.locator('#logo-library-empty')).to_be_visible()
                    expect(page.locator('#logo-list [data-logo-id]')).to_have_count(0)
                    assert not errors, errors
                    print('Deletion survives reload, keeps other logos and restores the empty library state: OK')
                    if screenshot:
                        screenshot.parent.mkdir(parents=True, exist_ok=True)
                        page.screenshot(path=str(screenshot), full_page=True)
                finally:
                    browser.close()
        finally:
            server.close()
            thread.join(timeout=5)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--screenshot', type=Path, help='Save the final library for visual review')
    run(parser.parse_args().screenshot)
