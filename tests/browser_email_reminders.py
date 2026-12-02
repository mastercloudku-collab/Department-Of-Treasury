"""Email UI and OAuth navigation with isolated storage and simulated delivery."""
import html
import sys
import tempfile
import threading
from contextlib import closing
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlencode, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import create_app
from email_reminders import db_connect, now_wib, process_due_emails, stamp
from email_transport import EmailTransportError
from playwright.sync_api import expect, sync_playwright
from waitress import create_server


def run():
    with tempfile.TemporaryDirectory() as temporary:
        database = str(Path(temporary) / 'email-browser.sqlite3')
        app = create_app({'TESTING': True, 'DATABASE': database, 'SECRET_KEY': 'email-browser', 'AUTH_REQUIRED': False})
        server = create_server(app, host='127.0.0.1', port=0, threads=8)
        thread = threading.Thread(target=server.run, daemon=True)
        thread.start()
        base = f'http://127.0.0.1:{server.effective_port}'
        artifacts = Path('.test-artifacts')
        artifacts.mkdir(exist_ok=True)
        try:
            with sync_playwright() as playwright, patch('email_reminders.send_email', return_value=(['recipient@example.com'], {})) as transport:
                browser = playwright.chromium.launch(channel='msedge', headless=True)
                page = browser.new_page(viewport={'width':1440,'height':1050})
                errors = []
                page.on('pageerror', lambda error: errors.append(str(error)))
                page.goto(base+'/?page=reminder_email')
                expect(page.get_by_role('heading', name='Buat email & jadwal pengiriman', exact=True)).to_be_visible()

                def add_account(provider, label):
                    form = page.locator('#email-account-form')
                    if not form.is_visible():
                        page.locator('.email-accounts>summary').click()
                    form.locator('[name="label"]').fill(label)
                    form.locator('[name="provider"]').select_option(provider)
                    form.locator('[name="sender_email"]').fill('sender@example.com')
                    form.locator('[name="sender_name"]').fill('Treasury')
                    form.locator('[name="username"]').fill('sender@example.com')
                    if provider == 'smtp':
                        form.locator('[name="host"]').fill('mail.example.com')
                    if provider == 'outlook':
                        expect(form.locator('[name="auth_mode"]')).to_have_value('oauth2')
                        form.locator('[name="client_id"]').fill('test-client-id')
                        form.locator('[name="client_secret"]').fill('test-client-secret')
                    else:
                        form.locator('[name="password"]').fill('test-app-password')
                    form.locator('[name="enabled"]').check()
                    form.get_by_role('button', name='Simpan akun pengirim', exact=True).click()
                    expect(page.locator('.content > .flash.success')).to_contain_text('Akun pengirim disimpan')

                add_account('smtp', 'Hosting kantor')
                add_account('gmail', 'Gmail kantor')
                add_account('outlook', 'Outlook kantor')
                account_details = page.locator('.email-accounts')
                if not account_details.locator('#email-account-form').is_visible():
                    account_details.locator('summary').first.click()
                oauth_requests = []

                def microsoft(route):
                    oauth_requests.append(route.request.url)
                    state = parse_qs(urlsplit(route.request.url).query)['state'][0]
                    callback = base+'/reminders/email/oauth/callback?'+urlencode({'state':state,'code':'test-oauth-code'})
                    route.fulfill(content_type='text/html', body='<html><body><a href="'+html.escape(callback)+'">Setujui akun simulasi</a></body></html>')

                page.route('https://login.microsoftonline.com/**', microsoft)
                with patch('email_reminders.token_request', return_value={'access_token':'fake-access','refresh_token':'fake-refresh'}):
                    account_details.get_by_role('button', name='Hubungkan akun', exact=True).click()
                    page.get_by_role('link', name='Setujui akun simulasi').click()
                    page.wait_for_url('**/?page=reminder_email')
                assert len(oauth_requests) == 1, 'OAuth must navigate without weakening form-action CSP'
                expect(page.locator('.content > .flash.success')).to_contain_text('Akun OAuth tersambung')

                def compose(subject, repeating=False, attachment=False):
                    form = page.locator('#email-compose-form')
                    form.locator('[name="account_id"]').select_option('1')
                    form.locator('[name="recipients"]').fill('recipient@example.com')
                    form.locator('[name="subject"]').fill(subject)
                    form.locator('[name="message"]').fill('Isi pesan email dan dokumen pendukung. <script>alert(1)</script>')
                    form.locator('[name="scheduled_at"]').fill((now_wib()+timedelta(days=1)).strftime('%Y-%m-%dT%H:%M'))
                    if attachment:
                        form.locator('[name="attachments"]').set_input_files({'name':'Tagihan.pdf','mimeType':'application/pdf','buffer':b'attachment data'})
                    form.locator('[name="recurrence"]').select_option('daily' if repeating else 'none')
                    if repeating:
                        expect(form.locator('[name="repeat_until"]')).to_be_enabled()
                        form.locator('[name="repeat_until"]').fill((now_wib()+timedelta(days=7)).date().isoformat())
                    form.get_by_role('button', name='Simpan jadwal email', exact=True).click()
                    expect(page.locator('.content > .flash.success')).to_contain_text('Jadwal email dan lampiran disimpan')
                    expect(page.locator('#email-status-note')).to_contain_text('Status diperbarui')

                compose('Tagihan dengan lampiran', attachment=True)
                expect(page.locator('#email-schedule-1')).to_contain_text('Tagihan.pdf')
                with page.expect_download() as download:
                    page.locator('#email-schedule-1').get_by_role('link', name='Tagihan.pdf', exact=False).click()
                assert Path(download.value.path()).read_bytes() == b'attachment data'
                page.once('dialog', lambda dialog: dialog.dismiss())
                page.locator('#email-schedule-1').get_by_role('button', name='Kirim sekarang').click()
                transport.assert_not_called()
                page.once('dialog', lambda dialog: dialog.accept())
                page.locator('#email-schedule-1').get_by_role('button', name='Kirim sekarang').click()
                expect(page.locator('#email-count-sent')).to_have_text('1')
                expect(page.locator('#email-deliveries')).to_contain_text('Terkirim ke SMTP')
                assert transport.call_count == 1
                compose('Pengingat berulang', repeating=True)
                expect(page.locator('#email-status-note')).to_contain_text('Status diperbarui')
                with closing(db_connect(database)) as db:
                    with db:
                        db.execute('UPDATE email_schedules SET next_run=? WHERE id=2', (stamp(now_wib()-timedelta(minutes=1)),))
                assert process_due_emails(app) == 1
                page.get_by_role('button', name='Perbarui status', exact=True).click()
                expect(page.locator('#email-count-sent')).to_have_text('2')
                expect(page.locator('#email-live-notice')).to_contain_text('Terkirim ke SMTP')
                compose('Pengiriman gagal')
                with closing(db_connect(database)) as db:
                    with db:
                        db.execute('UPDATE email_schedules SET next_run=? WHERE id=3', (stamp(now_wib()-timedelta(minutes=1)),))
                transport.side_effect = EmailTransportError('Login SMTP ditolak. Periksa kredensial.')
                assert process_due_emails(app) == 1
                page.get_by_role('button', name='Perbarui status', exact=True).click()
                expect(page.locator('#email-count-failed')).to_have_text('1')
                expect(page.locator('#email-live-notice')).to_contain_text('Gagal dikirim')
                page.once('dialog', lambda dialog: dialog.accept())
                page.get_by_role('button', name='Coba lagi', exact=True).click()
                transport.side_effect = None
                assert process_due_emails(app) == 1
                page.get_by_role('button', name='Perbarui status', exact=True).click()
                expect(page.locator('#email-count-sent')).to_have_text('3')

                page.screenshot(path=str(artifacts/'email-reminders-desktop.png'), full_page=True)
                for width in (320,390,768,1024,1440):
                    page.set_viewport_size({'width':width,'height':950})
                    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'), width
                    if width == 390:
                        page.screenshot(path=str(artifacts/'email-reminders-mobile.png'), full_page=True)
                assert not errors, errors
                browser.close()
                print('E-Email browser: three providers, OAuth/CSP, attachments, schedule/repeat, confirmation, sent/failed/retry notifications, five viewport sizes: OK')
        finally:
            server.close()
            thread.join(timeout=5)


if __name__ == '__main__':
    run()
