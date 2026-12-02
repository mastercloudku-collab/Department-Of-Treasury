"""Exercise login photos, failed static requests, animation, and mobile layout."""
import re
import sqlite3
import sys
import tempfile
import threading
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app import create_app
from playwright.sync_api import expect, sync_playwright
from waitress import create_server


def run():
    artifacts = ROOT / '.test-artifacts'
    artifacts.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory() as temporary:
        database = str(Path(temporary) / 'login.sqlite3')
        app = create_app({'DATABASE': database, 'SECRET_KEY': 'isolated-login-browser-test',
                          'TESTING': True, 'PRODUCTION': False, 'EMAIL_WORKER_ENABLED': False})
        with closing(sqlite3.connect(database)) as db, db:
            db.execute("INSERT INTO users(id,username,password_hash) VALUES(1,'qa-owner','test-hash')")
        server = create_server(app, host='127.0.0.1', port=0, threads=8)
        thread = threading.Thread(target=server.run, daemon=True)
        thread.start()
        base = f'http://127.0.0.1:{server.effective_port}'
        errors = []
        try:
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(channel='msedge', headless=True)
                context = browser.new_context(viewport={'width': 1440, 'height': 1000})
                page = context.new_page()
                page.on('pageerror', lambda error: errors.append(str(error)))
                now = datetime.now(timezone.utc)
                page.clock.install(time=now)
                page.clock.pause_at(now + timedelta(seconds=1))
                page.goto(base + '/login')
                expect(page.locator('.auth-hero-slide.is-ready')).to_have_count(8)
                expect(page.locator('[data-slide]')).to_have_count(8)
                page.locator('[data-slide="0"]').dispatch_event('click')
                for index in range(8):
                    page.clock.fast_forward(2999)
                    expect(page.locator(f'[data-slide="{index}"]')).to_have_attribute('aria-pressed', 'true')
                    page.clock.fast_forward(1)
                    expect(page.locator(f'[data-slide="{(index + 1) % 8}"]')).to_have_attribute('aria-pressed', 'true')
                page.locator('[data-carousel-pause]').dispatch_event('click')
                expect(page.locator('[data-carousel-pause]')).to_have_attribute('aria-pressed', 'true')
                page.clock.fast_forward(3000)
                expect(page.locator('[data-slide="0"]')).to_have_attribute('aria-pressed', 'true')
                page.clock.resume()
                expect(page.locator('.auth-hero-slide.is-active')).to_have_css('opacity', '1')
                page.mouse.move(1, 1)
                page.screenshot(path=str(artifacts / 'login-desktop.png'), full_page=True)
                print('Login: 8 slides, 3000 ms per slide, manual selection and pause OK', flush=True)
                for width in (320, 390, 768):
                    page.set_viewport_size({'width': width, 'height': 900})
                    assert not page.evaluate('document.documentElement.scrollWidth > innerWidth'), width
                    expect(page.get_by_label('Nama pengguna')).to_be_visible()
                    expect(page.get_by_label('Kode CAPTCHA')).to_be_visible()
                page.set_viewport_size({'width': 390, 'height': 900})
                page.screenshot(path=str(artifacts / 'login-mobile.png'), full_page=True)
                page.get_by_label('Kata sandi', exact=True).fill('sample-password')
                page.get_by_role('button', name='Tampilkan kata sandi', exact=True).click()
                expect(page.locator('#auth-password')).to_have_attribute('type', 'text')
                print('Login: desktop/mobile layout and password toggle OK', flush=True)
                captcha = page.get_by_role('img', name='Gambar kode CAPTCHA')
                expect(captcha).to_be_visible()
                assert captcha.evaluate('(image) => image.complete && image.naturalWidth === 216')
                challenge = page.locator('input[name=captcha_id]').input_value()
                page.get_by_role('link', name='Muat kode baru').click()
                expect(page.locator('input[name=captcha_id]')).not_to_have_value(challenge)

                page.route(re.compile(r'/static/(?:login-(?:control-room|factory|night)|maskot(?:%20| )[\w% ]+)\.png'),
                           lambda route: route.fulfill(status=404, body='Not found'))
                page.goto(base + '/login')
                expect(page.locator('.auth-hero-slide.is-ready')).to_have_count(8)
                expect(page.locator('.auth-hero-slide[src^="/login/visual/"].is-ready')).to_have_count(7)
                print('Login: seven static slides load through the application fallback', flush=True)

                page.route(re.compile(r'/login/visual/factory'), lambda route: route.fulfill(status=404, body='Not found'))
                page.goto(base + '/login')
                expect(page.locator('.auth-hero-slide.is-ready')).to_have_count(7)
                expect(page.locator('[data-slide][aria-label="Ilustrasi pabrik semen SIG dengan teknologi digital"]')).to_have_attribute('hidden', '')
                assert 'factory' not in page.locator('.auth-hero-slide.is-active').get_attribute('src')
                print('Login: failed photo is skipped, remaining photos stay visible OK', flush=True)

                page.route(re.compile(r'/login/visual/'), lambda route: route.fulfill(status=404, body='Not found'))
                page.route(re.compile(r'/login/slides/'), lambda route: route.fulfill(status=404, body='Not found'))
                page.goto(base + '/login')
                expect(page.locator('.auth-hero-slide[src^="/login/visual/"]')).to_have_count(7)
                page.wait_for_load_state('networkidle')
                expect(page.locator('.auth-hero-slide.is-ready')).to_have_count(0)
                expect(page.locator('.auth-hero-slide.is-active')).to_have_count(0)
                expect(page.locator('.auth-carousel-controls')).to_have_attribute('hidden', '')
                expect(page.locator('.auth-background')).to_have_css('opacity', '1')
                expect(page.locator('.auth-card')).to_have_css('opacity', '1')
                page.screenshot(path=str(artifacts / 'login-fallback.png'), full_page=True)
                print('Login: failed images are removed and the form stays visible', flush=True)
                context.close()

                reduced = browser.new_context(reduced_motion='reduce')
                page = reduced.new_page()
                page.on('pageerror', lambda error: errors.append(str(error)))
                page.goto(base + '/login')
                expect(page.locator('.auth-hero-slide.is-ready')).to_have_count(8)
                expect(page.locator('.auth-hero-slide.is-active')).to_have_css('transition-duration', '0s')
                expect(page.locator('[data-carousel-pause]')).to_have_attribute('hidden', '')
                page.locator('[data-slide="2"]').dispatch_event('click')
                expect(page.locator('[data-slide="2"]')).to_have_attribute('aria-pressed', 'true')
                assert not errors, errors
                reduced.close()
                browser.close()
                print('Login: reduced motion, manual controls and no JavaScript errors OK', flush=True)
        finally:
            server.close()
            thread.join(timeout=5)


if __name__ == '__main__':
    run()
