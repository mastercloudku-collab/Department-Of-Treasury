"""Preview the AR table and verify signed percentages with isolated sample data."""
import io
import json
import sqlite3
import sys
import tempfile
import threading
from contextlib import closing
from decimal import Decimal
from pathlib import Path

from openpyxl import load_workbook
from playwright.sync_api import expect, sync_playwright
from waitress import create_server

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app import create_app
from ds_ar_direct_selling import _share_display


def run():
    with tempfile.TemporaryDirectory() as temporary:
        database = str(Path(temporary) / 'ar-preview.sqlite3')
        app = create_app({'TESTING': True, 'AUTH_REQUIRED': False,
                          'DATABASE': database, 'SECRET_KEY': 'ar-table-preview'})
        samples = [
            ('ADHI KARYA Group', 'ADHI BETON', 117124818338),
            ('ADHI KARYA Group', 'ADHI GEDUNG', 85079800),
            ('ADHI KARYA Group', 'ADHI GEDUNG (MATRA)', 46151000),
            ('ADHI KARYA Group', 'AK (PERSERO)', 20133319264),
            ('KLN', 'KLN', 5957854849),
            ('PP Group', 'PP (PERSERO)', -486365788),
            ('PP Group', 'PP BSO', 7611253497),
            ('PP Group', 'PP URBAN', 317617009),
            ('WUJI', 'WUJI', 102488031574),
            ('WASKITA Group', 'WASKITA', 14010532511),
            ('WIKA Group', 'WIKA BETON', 53416376252),
            ('WIKA Group', 'WIKA REALTY', 17502600),
            ('Tanpa Group', 'Tanpa Name 2', -155787529),
            ('Grup tanpa saldo', 'Tanpa saldo', 0),
        ]
        with closing(sqlite3.connect(database)) as db, db:
            db.execute("UPDATE data_sets SET columns_json=? WHERE dataset='fbl5n_open_item'", (json.dumps([
                'Customer', 'Amount in local currency', 'Days in Arrears', 'Clearing Document']),))
            all_columns = json.loads(db.execute("SELECT columns_json FROM data_sets WHERE dataset='fbl5n_all_item'").fetchone()[0])
            for index, (group, name, amount) in enumerate(samples, 1):
                customer = str(index)
                db.execute('INSERT INTO data_items(dataset,values_json) VALUES (?,?)',
                           ('soldto_customer', json.dumps([customer, '', '', name, group, 'Aktif'])))
                for snapshot in ('2026-08-31', '2026-09-30'):
                    db.execute('INSERT INTO data_items(dataset,values_json) VALUES (?,?)',
                               ('fbl5n_open_item', json.dumps([customer, amount, 200 if index % 3 else 30, snapshot])))
                for kind, amount_value in [('RV', 7235221448 if index % 3 == 0 else 0), ('DZ', -16782188444 if index % 4 == 0 else 0)]:
                    values = {'Customer': customer, 'Document Type': kind, 'Amount in local currency': amount_value,
                              'Tanggal Penarikan SAP': '2026-09-30', 'Posting Date': '2026-09-15'}
                    if index == len(samples) and kind == 'RV':
                        values['Amount in local currency'] = 100
                    db.execute('INSERT INTO data_items(dataset,values_json) VALUES (?,?)',
                               ('fbl5n_all_item', json.dumps([values.get(column, '') for column in all_columns])))
        # A share can be negative or exceed 100%; the number must stay exact
        # while the decorative track stays inside its cell.
        assert _share_display(Decimal('-0.049'))['label'] == '-0,05%'
        assert _share_display(Decimal('-0.049'))['width'] == '0.00'
        assert _share_display(Decimal('123.456'))['label'] == '123,46%'
        assert _share_display(Decimal('123.456'))['width'] == '100.00'
        assert _share_display(None)['label'] == '—'
        server = create_server(app, host='127.0.0.1', port=0, threads=8)
        thread = threading.Thread(target=server.run, daemon=True)
        thread.start()
        base = f'http://127.0.0.1:{server.effective_port}'
        try:
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(channel='msedge', headless=True)
                try:
                    page = browser.new_page(viewport={'width': 1600, 'height': 1600}, device_scale_factor=1)
                    errors = []
                    page.on('pageerror', lambda error: errors.append(str(error)))
                    page.goto(base + '/?page=mutasi_ar_direct_selling&ar_period=2026-09')
                    expect(page.locator('.ar-table-heading h3')).to_have_text('Ringkasan saldo dan mutasi per Karya')
                    expect(page.locator('.ar-row-grand-total .ar-share-value')).to_have_text('100,00%')
                    expect(page.locator('.ar-share-negative .ar-share-value')).to_have_text('-0,05%')
                    expect(page.locator('.ar-row-subtotal').filter(has_text='Grup tanpa saldo').locator('.ar-share-value')).to_have_text('0,00%')
                    expect(page.locator('.ar-row-detail .ar-share-value')).to_have_count(0)
                    track = page.locator('.ar-share-negative .ar-share-track > span')
                    assert track.evaluate('element => element.getBoundingClientRect().width') == 0
                    artifacts = ROOT / '.test-artifacts'
                    artifacts.mkdir(exist_ok=True)
                    page.locator('.ar-table-card').screenshot(path=str(artifacts / 'ar-table-desktop.png'))
                    for width in (320, 390, 768, 1440):
                        page.set_viewport_size({'width': width, 'height': 1000})
                        assert not page.evaluate('document.documentElement.scrollWidth > innerWidth'), width
                    page.set_viewport_size({'width': 390, 'height': 900})
                    scroll = page.locator('.ar-table-scroll')
                    scroll.evaluate('''element => {
                        element.scrollTop = 300;
                        const share = element.querySelector('.ar-row-subtotal .ar-share-cell');
                        const name = element.querySelector('.ar-name-heading');
                        element.scrollLeft += share.getBoundingClientRect().left - element.getBoundingClientRect().left - name.getBoundingClientRect().width;
                    }''')
                    rects = page.evaluate('''() => {
                        const root = document.querySelector('.ar-table-scroll').getBoundingClientRect();
                        const name = document.querySelector('.ar-name-heading').getBoundingClientRect();
                        const share = document.querySelector('.ar-row-subtotal .ar-share-cell').getBoundingClientRect();
                        return {left: root.left, right: root.right, nameLeft: name.left, nameRight: name.right, shareLeft: share.left, shareRight: share.right};
                    }''')
                    assert abs(rects['left'] - rects['nameLeft']) <= 2, rects
                    assert rects['shareLeft'] >= rects['nameRight'] - 2 and rects['shareRight'] <= rects['right'] + 2, rects
                    page.locator('.ar-table-card').screenshot(path=str(artifacts / 'ar-table-mobile.png'))
                    response = page.request.get(base + '/dashboard-ar-direct-selling/download.xlsx?ar_period=2026-09')
                    assert response.status == 200
                    book = load_workbook(io.BytesIO(response.body()))
                    try:
                        sheet = book.active
                        assert sheet.cell(sheet.max_row, 7).value == 1
                        assert sheet.cell(sheet.max_row, 7).number_format == '0.00%'
                        assert any(isinstance(row[6].value, (int, float)) and row[6].value < 0 for row in sheet.iter_rows(min_row=4))
                    finally:
                        book.close()
                    assert not errors, errors
                    print('AR table: signed percentages, zero/unknown/>100 shares, numeric Excel, mobile layout and sticky column OK')
                finally:
                    browser.close()
        finally:
            server.close()
            server.task_dispatcher.shutdown()
            thread.join(timeout=5)


if __name__ == '__main__':
    run()
