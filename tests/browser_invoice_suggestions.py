"""Exercise invoice autocomplete using an isolated database and real browser."""
import json
import sqlite3
import sys
import tempfile
import threading
from contextlib import closing
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import create_app
from playwright.sync_api import expect, sync_playwright
from waitress import create_server


def run():
    with tempfile.TemporaryDirectory() as temporary:
        database = str(Path(temporary) / 'suggestions.sqlite3')
        app = create_app({'TESTING': True, 'DATABASE': database,
                          'SECRET_KEY': 'suggestions-test', 'AUTH_REQUIRED': False})
        with closing(sqlite3.connect(database)) as db, db:
            db.execute("UPDATE data_sets SET columns_json=? WHERE dataset='soldto_customer'",
                       (json.dumps(['Group', 'Name 2', 'Project']),))
            db.executemany('INSERT INTO data_items(dataset,values_json) VALUES(?,?)', [
                ('soldto_customer', json.dumps(values)) for values in [
                    ['WIKA Group', 'WIKA (PERSERO)', 'PRY CILEGON'],
                    ['ADHI Group', 'ADHI (PERSERO)', 'PRY JAKARTA'],
                    ['WIKA Group', 'WIKA BETON', 'PRY BANDUNG'],
                ]])
        server = create_server(app, host='127.0.0.1', port=0)
        thread = threading.Thread(target=server.run, daemon=True)
        thread.start()
        try:
            with sync_playwright() as p:
                browser = p.chromium.launch(channel='msedge', headless=True)
                try:
                    page = browser.new_page(viewport={'width': 1440, 'height': 1000})
                    errors = []
                    page.on('pageerror', lambda error: errors.append(str(error)))
                    page.goto(f'http://127.0.0.1:{server.effective_port}/?page=input_data_tagihan')
                    row = page.locator('#invoice-body tr[data-row]').first
                    group = row.locator('[data-field="group"]')
                    name = row.locator('[data-field="name_customer"]')
                    project = row.locator('[data-field="project"]')
                    menu = page.locator('.invoice-soldto-menu')
                    options = page.locator('#invoice-soldto-options [role="option"]')

                    group.fill('wIk')
                    expect(menu).to_be_visible()
                    expect(options).to_have_text(['WIKA Group'])
                    group.press('ArrowDown')
                    group.press('Enter')
                    expect(group).to_have_value('WIKA Group')
                    expect(menu).to_be_hidden()

                    row.get_by_role('button', name='Pilih NAME 2 dari Data Soldto Customer', exact=True).click()
                    search = page.get_by_role('combobox', name='Cari pilihan NAME 2', exact=True)
                    expect(search).to_be_focused()
                    search.fill('persero wika')
                    expect(options).to_have_text(['WIKA (PERSERO)'])
                    options.first.click()
                    expect(name).to_have_value('WIKA (PERSERO)')

                    project.fill('cile')
                    expect(options).to_have_text(['PRY CILEGON'])
                    project.press('ArrowUp')
                    project.press('Enter')
                    expect(project).to_have_value('PRY CILEGON')
                    project.fill('Proyek manual baru')
                    expect(options).to_have_count(0)
                    expect(menu).to_contain_text('Tidak ada nama yang cocok')
                    project.press('Escape')
                    expect(menu).to_be_hidden()
                    expect(project).to_have_value('Proyek manual baru')

                    group.fill('ADHI')
                    name.fill('WIKA')
                    expect(group).to_have_attribute('aria-expanded', 'false')
                    expect(name).to_have_attribute('aria-expanded', 'true')
                    expect(options).to_have_count(0)
                    group.fill('WIKA Group')
                    name.fill('WIKA')
                    expect(options).to_have_text(['WIKA (PERSERO)', 'WIKA BETON'])
                    name.press('Tab')
                    page.keyboard.press('Tab')
                    expect(menu).to_be_hidden()

                    page.locator('#invoice-save').click()
                    expect(page.locator('#invoice-status')).to_contain_text('berhasil disimpan')
                    page.reload()
                    expect(group).to_have_value('WIKA Group')
                    expect(name).to_have_value('WIKA')
                    expect(project).to_have_value('Proyek manual baru')
                    page.set_viewport_size({'width': 390, 'height': 844})
                    group.fill('wika')
                    expect(options).to_have_text(['WIKA Group'])
                    bounds = menu.bounding_box()
                    assert bounds['x'] >= 0 and bounds['x'] + bounds['width'] <= 390
                    group.press('Escape')
                    assert not errors, errors
                    print('Invoice suggestions: typing, search menu, keyboard, no matches, manual entry and persistence: OK')
                finally:
                    browser.close()
        finally:
            server.close()
            thread.join(timeout=5)


if __name__ == '__main__':
    run()
