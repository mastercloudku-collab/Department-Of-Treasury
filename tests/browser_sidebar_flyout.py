"""Check compact sidebar flyouts with a mouse, keyboard, and touchscreen."""
import re
import sys
import tempfile
import threading
from pathlib import Path

from playwright.sync_api import expect, sync_playwright
from waitress import create_server

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import create_app


def run():
    with tempfile.TemporaryDirectory() as temporary:
        app = create_app({'DATABASE': str(Path(temporary) / 'sidebar.sqlite3'), 'SECRET_KEY': 'sidebar-test',
                          'TESTING': True, 'AUTH_REQUIRED': False})
        server = create_server(app, host='127.0.0.1', port=0, threads=8)
        thread = threading.Thread(target=server.run, daemon=True)
        thread.start()
        base = f'http://127.0.0.1:{server.effective_port}'
        try:
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(channel='msedge', headless=True)
                page = browser.new_page(viewport={'width': 1280, 'height': 900}, reduced_motion='reduce')
                page.goto(base + '/?page=transactions')
                page.locator('#sidebar-toggle').click()
                page.locator('#sidebar-density').click()
                sidebar = page.locator('#app-sidebar')
                expect(sidebar).to_have_css('width', '68px')

                database = page.locator('.database-nav > summary')
                external = page.locator('.external-apps-nav > summary')
                panel = sidebar.locator('.nav-submenu:popover-open')
                database.hover()
                expect(panel.locator('.sidebar-flyout-title')).to_have_text('DATA BASE')
                expect(panel.locator('.sidebar-flyout-title')).to_have_css('position', 'sticky')
                expect(database).to_have_attribute('aria-expanded', 'true')
                assert panel.bounding_box()['x'] > sidebar.bounding_box()['width']
                open_item = panel.get_by_role('link', name='FBL5N OPEN ITEM', exact=True)
                expect(open_item).to_have_accessible_description('Piutang yang masih terbuka')
                expect(open_item.get_by_text('Piutang yang masih terbuka')).to_be_visible()
                open_item.hover()
                expect(panel).to_be_visible()
                page.mouse.move(800, 350)
                expect(panel).to_have_count(0)

                external.hover()
                external.click()
                page.mouse.move(800, 350)
                page.wait_for_timeout(250)
                expect(panel.locator('.sidebar-flyout-title')).to_have_text('Aplikasi Lainnya')
                expect(panel.get_by_role('link', name='E-Sign (Peruri)', exact=True)).to_have_accessible_description(
                    'Tanda tangan elektronik Peruri')
                page.keyboard.press('Escape')
                expect(panel).to_have_count(0)
                expect(sidebar).to_have_css('width', '68px')

                for trigger in sidebar.locator('nav > .nav-group > summary').all():
                    trigger.hover()
                    expect(panel).to_be_visible()
                    links = panel.locator('a')
                    assert links.count() > 0
                    for link in links.all():
                        expect(link).to_have_class(re.compile(r'\bsidebar-entry\b'))
                        assert link.locator('.sidebar-entry-icon svg').count() == 1
                        assert link.locator('.sidebar-entry-description').inner_text().strip()
                    for summary in panel.locator('summary').all():
                        assert summary.locator('.sidebar-entry-icon svg').count() == 1
                        assert summary.locator('.sidebar-entry-description').inner_text().strip()
                    page.keyboard.press('Escape')
                print('Sidebar flyout: icons and descriptions across all submenu groups OK', flush=True)

                database.focus()
                page.keyboard.press('Enter')
                expect(panel).to_be_visible()
                page.keyboard.press('Escape')
                expect(panel).to_have_count(0)
                expect(database).to_be_focused()
                database.click()
                destination = panel.get_by_role('link', name='FBL5N OPEN ITEM', exact=True)
                path = destination.get_attribute('href')
                destination.click()
                page.wait_for_url(base + path)
                expect(sidebar).to_have_css('width', '68px')
                expect(panel).to_have_count(0)
                database.hover()
                expect(panel.get_by_role('link', name='FBL5N OPEN ITEM', exact=True)).to_have_attribute(
                    'aria-current', 'page')
                artifacts = Path(__file__).resolve().parents[1] / '.test-artifacts'
                artifacts.mkdir(exist_ok=True)
                page.screenshot(path=str(artifacts / 'sidebar-database-modern.png'))
                print('Sidebar flyout: desktop hover, click, keyboard and navigation OK', flush=True)

                phone = browser.new_page(viewport={'width': 320, 'height': 760}, is_mobile=True,
                                         has_touch=True, reduced_motion='reduce')
                phone.goto(base + '/?page=transactions')
                phone.locator('#sidebar-toggle').tap()
                phone.locator('#sidebar-density').tap()
                external = phone.locator('.external-apps-nav > summary')
                external.tap()
                panel = phone.locator('#app-sidebar .nav-submenu:popover-open')
                expect(panel.get_by_role('link', name='E-Sign (Peruri)')).to_be_visible()
                rect = panel.bounding_box()
                assert rect['x'] >= 68 and rect['x'] + rect['width'] <= 320
                phone.locator('.sidebar-backdrop').tap(position={'x': 315, 'y': 20})
                expect(panel).to_have_count(0)
                expect(phone.locator('#app-sidebar')).to_have_css('width', '68px')
                external.tap()
                expect(panel).to_be_visible()
                external.tap()
                expect(panel).to_have_count(0)
                phone.locator('.database-nav > summary').tap()
                expect(panel.get_by_text('Piutang yang masih terbuka')).to_be_visible()
                assert panel.evaluate('panel => panel.scrollWidth <= panel.clientWidth')
                phone.keyboard.press('Escape')
                for trigger in phone.locator('#app-sidebar nav > .nav-group > summary').all():
                    trigger.tap()
                    expect(panel).to_be_visible()
                    panel.locator('details').evaluate_all('groups => groups.forEach(group => group.open = true)')
                    assert panel.evaluate('panel => panel.scrollWidth <= panel.clientWidth')
                    for description in panel.locator('.sidebar-entry-description').all():
                        expect(description).to_be_visible()
                    phone.keyboard.press('Escape')
                print('Sidebar flyout: mobile tap, outside dismissal and viewport bounds OK', flush=True)
                browser.close()
        finally:
            server.close()
            thread.join(timeout=5)


if __name__ == '__main__':
    run()
