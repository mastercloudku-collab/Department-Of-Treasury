"""Exercise manual PDF specimen placement in installed Microsoft Edge.

Run directly with ``.venv/Scripts/python.exe tests/browser_specimens.py``.
The server and uploaded fixtures use an isolated temporary database.
"""
import argparse
import io
import sys
import tempfile
import threading
from pathlib import Path

from PIL import Image, ImageDraw
from playwright.sync_api import sync_playwright
from pypdf import PdfReader, PdfWriter
from pypdf.generic import RectangleObject
from reportlab.pdfgen import canvas
from waitress import create_server

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import create_app


def fixtures():
    pdf = io.BytesIO()
    drawing = canvas.Canvas(pdf, pagesize=(612, 792))
    for number, dimensions in enumerate(((612, 792), (792, 612)), start=1):
        drawing.setPageSize(dimensions)
        drawing.drawString(40, dimensions[1] - 50, f'Original PDF page {number}')
        drawing.rect(35, 35, dimensions[0] - 70, dimensions[1] - 70)
        drawing.showPage()
    drawing.save()
    image = Image.new('RGBA', (200, 80), (0, 0, 0, 0))
    ImageDraw.Draw(image).rectangle((5, 5, 195, 75), fill=(0, 100, 0, 180))
    specimen = io.BytesIO()
    image.save(specimen, format='PNG')
    return pdf.getvalue(), specimen.getvalue()


def input_value(page, name):
    return float(page.locator(f'#specimen-form input[name="{name}"]').input_value())


def drag(page, locator, dx, dy):
    locator.scroll_into_view_if_needed()
    bounds = locator.bounding_box()
    assert bounds, 'The image or its resize handle is not visible'
    start_x = bounds['x'] + bounds['width'] / 2
    start_y = bounds['y'] + bounds['height'] / 2
    page.mouse.move(start_x, start_y)
    page.mouse.down()
    page.mouse.move(start_x + dx, start_y + dy, steps=10)
    page.mouse.up()


def assert_rendered(page, width, height):
    page.wait_for_function("""([width, height]) => {
      const canvas = document.querySelector('#specimen-canvas');
      const status = document.querySelector('#specimen-preview-status').textContent;
      const page = document.querySelector('#specimen-page');
      return canvas && canvas.width > 0 && canvas.height > 0 &&
        !page.hidden && !/Membaca|Menampilkan/.test(status) && page.style.pointerEvents !== 'none' &&
        Math.abs(canvas.width / canvas.height - width / height) < 0.01;
    }""", arg=[width, height])
    assert page.locator('#specimen-canvas').evaluate("""canvas => {
      const pixels = canvas.getContext('2d').getImageData(0, 0, canvas.width, canvas.height).data;
      let visible = 0;
      for (let i = 0; i < pixels.length; i += 4) {
        if (pixels[i + 3] > 0 && pixels[i] < 220 && pixels[i + 1] < 220 && pixels[i + 2] < 220) visible++;
      }
      return visible > 100;
    }"""), 'PDF preview must contain the original document text and border'


def assert_image_transform(pdf_page, x, y, width):
    crop, media = pdf_page.cropbox, pdf_page.mediabox
    box = RectangleObject((max(crop.left, media.left), max(crop.bottom, media.bottom),
                           min(crop.right, media.right), min(crop.top, media.top)))
    image_width = float(box.width) * width / 100
    image_height = image_width * 80 / 200
    expected = (image_width, 0, 0, image_height,
                float(box.left) + float(box.width) * x / 100,
                float(box.top) - float(box.height) * y / 100 - image_height)
    transforms, stack = [], []
    current = (1, 0, 0, 1, 0, 0)
    for operands, operator in pdf_page.get_contents().operations:
        if operator == b'q':
            stack.append(current)
        elif operator == b'Q':
            current = stack.pop()
        elif operator == b'cm':
            a, b, c, d, e, f = current
            ma, mb, mc, md, me, mf = map(float, operands)
            current = (a * ma + c * mb, b * ma + d * mb,
                       a * mc + c * md, b * mc + d * md,
                       a * me + c * mf + e, b * me + d * mf + f)
        elif operator == b'Do':
            transforms.append(current)
    assert any(all(abs(actual - wanted) < 0.02 for actual, wanted in zip(transform, expected))
               for transform in transforms), (expected, transforms)


def touch_drag(page, locator, dx, dy):
    locator.scroll_into_view_if_needed()
    bounds = locator.bounding_box()
    assert bounds
    x, y = bounds['x'] + bounds['width'] / 2, bounds['y'] + bounds['height'] / 2
    session = page.context.new_cdp_session(page)
    try:
        session.send('Input.dispatchTouchEvent', {'type': 'touchStart', 'touchPoints': [{'x': x, 'y': y}]})
        for step in range(1, 6):
            session.send('Input.dispatchTouchEvent', {'type': 'touchMove', 'touchPoints': [
                {'x': x + dx * step / 5, 'y': y + dy * step / 5}]})
        session.send('Input.dispatchTouchEvent', {'type': 'touchEnd', 'touchPoints': []})
    finally:
        session.detach()


def run(screenshot=None):
    pdf_bytes, image_bytes = fixtures()
    with tempfile.TemporaryDirectory() as temporary:
        app = create_app({'DATABASE': str(Path(temporary) / 'specimens.sqlite3'),
                          'SECRET_KEY': 'specimen-browser-test-key', 'TESTING': True,
                          'AUTH_REQUIRED': False})
        server = create_server(app, host='127.0.0.1', port=0)
        thread = threading.Thread(target=server.run, daemon=True)
        thread.start()
        base = f'http://127.0.0.1:{server.effective_port}'
        try:
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(channel='msedge', headless=True)
                try:
                    page = browser.new_page(viewport={'width': 1440, 'height': 1000}, has_touch=True)
                    errors = []
                    page.on('pageerror', lambda error: errors.append(str(error)))
                    for kind in ('signature', 'stamp', 'logo'):
                        response = page.goto(base + '/?page=' + kind)
                        assert response.status == 200
                        assert page.locator('#specimen-form').is_visible()
                        assert page.locator('#specimen-canvas').count() == 1
                    page.goto(base + '/?page=signature')
                    page.locator('input[name="pdf"]').set_input_files({
                        'name': 'original.pdf', 'mimeType': 'application/pdf', 'buffer': pdf_bytes})
                    assert_rendered(page, 612, 792)
                    page.locator('input[name="image"]').set_input_files({
                        'name': 'signature.png', 'mimeType': 'image/png', 'buffer': image_bytes})
                    overlay = page.locator('#specimen-overlay')
                    overlay.wait_for(state='visible')
                    assert page.locator('#specimen-prev').is_disabled()
                    assert not page.locator('#specimen-next').is_disabled()
                    before_x, before_y = input_value(page, 'x'), input_value(page, 'y')
                    drag(page, overlay, -70, -50)
                    assert input_value(page, 'x') < before_x - 1
                    assert input_value(page, 'y') < before_y - 1
                    print('Original PDF renders; dragging updates placement: OK')

                    previous_width = input_value(page, 'width')
                    drag(page, page.locator('#specimen-resize'), 45, 18)
                    assert input_value(page, 'width') > previous_width + 1
                    image_bounds = overlay.locator('img').bounding_box()
                    assert image_bounds
                    assert abs(image_bounds['width'] / image_bounds['height'] - 2.5) < 0.05
                    overlay.focus()
                    previous_x, previous_y = input_value(page, 'x'), input_value(page, 'y')
                    overlay.press('ArrowRight')
                    overlay.press('ArrowDown')
                    assert input_value(page, 'x') > previous_x
                    assert input_value(page, 'y') > previous_y
                    print('Resize preserves proportions; arrow keys update placement: OK')

                    page.locator('#specimen-next').click()
                    assert_rendered(page, 792, 612)
                    assert input_value(page, 'number') == 2
                    assert page.locator('#specimen-next').is_disabled()
                    assert not page.locator('#specimen-prev').is_disabled()
                    page.locator('#specimen-prev').click()
                    assert_rendered(page, 612, 792)
                    assert input_value(page, 'number') == 1
                    page.locator('#specimen-next').click()
                    assert_rendered(page, 792, 612)
                    print('Navigation observes PDF page count and differing page sizes: OK')

                    before_zoom = overlay.bounding_box()['width']
                    x, y, width = input_value(page, 'x'), input_value(page, 'y'), input_value(page, 'width')
                    page.locator('#specimen-zoom').select_option('1.5')
                    assert_rendered(page, 792, 612)
                    assert abs(overlay.bounding_box()['width'] / before_zoom - 1.5) < 0.02
                    assert (input_value(page, 'x'), input_value(page, 'y'), input_value(page, 'width')) == (x, y, width)
                    page.locator('#specimen-canvas').click(position={'x': 2, 'y': 2})
                    assert input_value(page, 'x') == 0 and input_value(page, 'y') == 0
                    drag(page, overlay, -50, -40)
                    assert input_value(page, 'x') == 0 and input_value(page, 'y') == 0
                    canvas_bounds = page.locator('#specimen-canvas').bounding_box()
                    page.locator('#specimen-canvas').click(position={
                        'x': canvas_bounds['width'] * .3, 'y': canvas_bounds['height'] * .3})
                    expected_x = 30 - input_value(page, 'width') / 2
                    expected_y = 30 - input_value(page, 'width') * 792 * .4 / 612 / 2
                    assert abs(input_value(page, 'x') - expected_x) < .2
                    assert abs(input_value(page, 'y') - expected_y) < .2
                    print('Zoom preserves placement; click placement and page-edge bounds: OK')

                    final_x = input_value(page, 'x')
                    final_y = input_value(page, 'y')
                    final_width = input_value(page, 'width')
                    with page.expect_download() as downloaded:
                        page.locator('#specimen-form button[type="submit"]').click()
                    download = downloaded.value
                    assert download.suggested_filename.endswith('.pdf')
                    result = PdfReader(download.path())
                    assert len(result.pages) == 2
                    assert len(result.pages[0].images) == 0
                    assert len(result.pages[1].images) == 1
                    assert 'Original PDF page 2' in result.pages[1].extract_text()
                    assert_image_transform(result.pages[1], final_x, final_y, final_width)
                    print('Downloaded PDF preserves originals and matches selected page and placement: OK')

                    page.locator('#specimen-zoom').select_option('1')
                    assert_rendered(page, 792, 612)
                    page.set_viewport_size({'width': 375, 'height': 812})
                    assert_rendered(page, 792, 612)
                    page.wait_for_function("""() => {
                      const bounds = document.querySelector('#specimen-page').getBoundingClientRect();
                      return bounds.width <= window.innerWidth;
                    }""")
                    assert not page.evaluate('document.documentElement.scrollWidth > window.innerWidth')
                    assert_rendered(page, 792, 612)
                    before_x, before_y = input_value(page, 'x'), input_value(page, 'y')
                    touch_drag(page, overlay, 20, 15)
                    assert input_value(page, 'x') > before_x + 1
                    assert input_value(page, 'y') > before_y + 1
                    assert not errors, errors
                    print('375px mobile layout, touch drag and browser JavaScript: OK')

                    for crop, dimensions in (((20, 30, 592, 762), (732, 572)),
                                             ((-20, 30, 632, 762), (732, 612))):
                        while page.locator('.file-transfer-close').count():
                            page.locator('.file-transfer-close').first.click()
                        rotated = PdfReader(io.BytesIO(pdf_bytes)).pages[0]
                        rotated.cropbox = RectangleObject(crop)
                        rotated.rotate(90)
                        writer = PdfWriter()
                        writer.add_page(rotated)
                        cropped_pdf = io.BytesIO()
                        writer.write(cropped_pdf)
                        page.locator('input[name="pdf"]').set_input_files({
                            'name': 'rotated-cropped.pdf', 'mimeType': 'application/pdf', 'buffer': cropped_pdf.getvalue()})
                        assert_rendered(page, *dimensions)
                        assert input_value(page, 'number') == 1
                        assert page.locator('#specimen-next').is_disabled()
                        final_x, final_y, final_width = input_value(page, 'x'), input_value(page, 'y'), input_value(page, 'width')
                        with page.expect_download() as downloaded:
                            page.locator('#specimen-form button[type="submit"]').click()
                        result = PdfReader(downloaded.value.path())
                        assert len(result.pages) == 1 and len(result.pages[0].images) == 1
                        assert result.pages[0].rotation == 0
                        assert 'Original PDF page 1' in result.pages[0].extract_text()
                        assert_image_transform(result.pages[0], final_x, final_y, final_width)
                    assert not errors, errors
                    print('Rotated PDFs, crop offsets and crop/media intersection: OK')
                    if screenshot:
                        page.set_viewport_size({'width': 1440, 'height': 1000})
                        page.wait_for_function("""() =>
                          document.querySelector('#specimen-page').getBoundingClientRect().width > 500
                        """)
                        assert_rendered(page, *dimensions)
                        screenshot.parent.mkdir(parents=True, exist_ok=True)
                        page.screenshot(path=str(screenshot), full_page=True)
                finally:
                    browser.close()
        finally:
            server.close()
            thread.join(timeout=5)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--screenshot', type=Path, help='Save the final desktop preview for visual review')
    run(parser.parse_args().screenshot)
