import hashlib
import io
import json
import smtplib
import sqlite3
import ssl
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlsplit

from werkzeug.security import generate_password_hash

from app import create_app
from email_reminders import (WIB, claim_delivery, db_connect, next_occurrence, now_wib,
                             process_due_emails, stamp)
from email_transport import EmailTransportError, decrypt, encrypt, send_email


class EmailReminderTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.database = str(Path(self.temporary.name) / 'mail.sqlite3')
        self.secret = 'email-test-secret'
        self.app = create_app({'TESTING': True, 'AUTH_REQUIRED': False,
                               'SECRET_KEY': self.secret, 'DATABASE': self.database})
        self.client = self.app.test_client()
        self.assertEqual(self.client.get('/?page=reminder_email').status_code, 200)
        with self.client.session_transaction() as session:
            self.csrf = session['csrf']

    def rows(self, table):
        with closing(db_connect(self.database)) as db:
            return [dict(row) for row in db.execute('SELECT * FROM '+table+' ORDER BY id')]

    def account(self, **overrides):
        data = {'csrf': self.csrf, 'page': 'reminder_email', 'label': 'Treasury', 'provider': 'smtp',
                'sender_email': 'sender@example.com', 'sender_name': 'Treasury SIG',
                'host': 'mail.example.com', 'port': '587', 'security': 'starttls',
                'username': 'sender@example.com', 'password': 'smtp-private-password',
                'auth_mode': 'password', 'enabled': '1', 'tenant': 'common'}
        data.update(overrides)
        response = self.client.post('/reminders/email/accounts', data=data)
        return response

    def schedule(self, **overrides):
        data = {'csrf': self.csrf, 'page': 'reminder_email', 'account_id': '1',
                'recipients': 'recipient@example.com', 'subject': 'Tagihan November',
                'message': 'Isi email uji dengan lampiran.', 'recurrence': 'none',
                'scheduled_at': (now_wib()+timedelta(days=1)).strftime('%Y-%m-%dT%H:%M')}
        data.update(overrides)
        return self.client.post('/reminders/email', data=data, content_type='multipart/form-data')

    def due(self, identifier=1):
        with closing(db_connect(self.database)) as db:
            with db:
                db.execute('UPDATE email_schedules SET next_run=? WHERE id=?', (stamp(now_wib()-timedelta(minutes=2)), identifier))

    def test_three_account_providers_and_encrypted_secrets(self):
        self.assertEqual(self.account().status_code, 303)
        self.assertEqual(self.account(provider='gmail', host='smtp.gmail.com', label='Gmail').status_code, 303)
        self.assertEqual(self.account(provider='outlook', host='smtp.office365.com', label='Outlook',
                                      auth_mode='oauth2', client_id='client-id', client_secret='oauth-private-secret').status_code, 303)
        accounts = self.rows('email_accounts')
        self.assertEqual(len(accounts), 3)
        self.assertNotEqual(accounts[0]['password'], 'smtp-private-password')
        self.assertEqual(decrypt(self.secret, accounts[0]['password']), 'smtp-private-password')
        self.assertEqual(decrypt(self.secret, accounts[2]['client_secret']), 'oauth-private-secret')
        html = self.client.get('/?page=reminder_email&account=3').get_data(as_text=True)
        self.assertNotIn('smtp-private-password', html)
        self.assertNotIn('oauth-private-secret', html)
        self.assertNotIn(accounts[0]['password'], html)

    def test_unsupported_login_and_header_injection_are_rejected(self):
        for override in ({'sender_email': 'sender@example.com\r\nBcc: victim@example.com'},
                         {'security': 'none'}, {'host': 'https://mail.example.com'},
                         {'provider': 'outlook', 'host': 'smtp.office365.com'},
                         {'provider': 'gmail', 'host': 'evil.example.com'}):
            self.assertEqual(self.account(**override).status_code, 400)
        self.assertEqual(self.rows('email_accounts'), [])
        self.account()
        for override in ({'subject': 'Hello\r\nBcc: a@example.com'}, {'recipients': 'bad-address'},
                         {'recurrence': 'hourly'}, {'scheduled_at': '2020-01-01T10:00'},
                         {'recurrence': 'daily', 'repeat_until': '2020-01-01'}):
            self.assertEqual(self.schedule(**override).status_code, 400)
        self.assertEqual(self.rows('email_schedules'), [])

    def test_account_edits_preserve_credentials_and_reject_stale_revision(self):
        self.account()
        self.assertEqual(self.account(id='1', revision='1', password='', label='New label').status_code, 303)
        self.assertEqual(decrypt(self.secret, self.rows('email_accounts')[0]['password']), 'smtp-private-password')
        self.assertEqual(self.account(id='1', revision='1', password='', label='Stale label').status_code, 400)
        self.assertEqual(self.rows('email_accounts')[0]['label'], 'New label')
        self.assertEqual(self.account(id='1', revision='2', password='', host='new.example.com').status_code, 400)

    def test_schedule_attachments_and_restart_persistence(self):
        self.account()
        result = self.schedule(attachments=[(io.BytesIO(b'file one'), 'Tagihan.pdf'), (io.BytesIO(b'file two'), 'data.xlsx')],
                               recipients='one@example.com, TWO@example.com; one@example.com')
        self.assertEqual(result.status_code, 303)
        schedule = self.rows('email_schedules')[0]
        self.assertEqual(json.loads(schedule['recipients_json']), ['one@example.com', 'TWO@example.com'])
        self.assertTrue(schedule['next_run'].endswith('+07:00'))
        files = self.rows('email_attachments')
        self.assertEqual(len(files), 2)
        client = create_app(self.app.config).test_client()
        response = client.get('/reminders/email/attachments/'+str(files[0]['id']))
        self.assertEqual(response.data, b'file one')
        self.assertIn('attachment;', response.headers['Content-Disposition'])
        response.close()
        self.assertEqual(self.rows('email_schedules')[0]['message'], 'Isi email uji dengan lampiran.')

    def test_attachment_limits_are_atomic(self):
        self.account()
        self.assertEqual(self.schedule(attachments=[(io.BytesIO(b'x'), f'{i}.txt') for i in range(6)]).status_code, 400)
        self.assertEqual(self.schedule(attachments=[(io.BytesIO(b'x'*(5*1024*1024+1)), 'large.bin')]).status_code, 400)
        self.assertEqual(self.rows('email_schedules'), [])
        self.assertEqual(self.rows('email_attachments'), [])

    def test_monthly_anchor_daily_weekly_and_end_date(self):
        january = '2026-01-31T09:00:00+07:00'
        february = next_occurrence(january, 'monthly', 31, '2026-12-31', datetime(2026,1,31,9,tzinfo=WIB))
        self.assertEqual(february, '2026-02-28T09:00:00+07:00')
        march = next_occurrence(february, 'monthly', 31, '2026-12-31', datetime(2026,2,28,9,tzinfo=WIB))
        self.assertEqual(march, '2026-03-31T09:00:00+07:00')
        self.assertIsNone(next_occurrence(february, 'monthly', 31, '2026-02-28', datetime(2026,2,28,9,tzinfo=WIB)))
        self.assertEqual(next_occurrence(january, 'daily', 31, '2026-12-31', datetime(2026,2,7,10,tzinfo=WIB)), '2026-02-08T09:00:00+07:00')
        self.assertEqual(next_occurrence(january, 'weekly', 31, '2026-12-31', datetime(2026,2,8,10,tzinfo=WIB)), '2026-02-14T09:00:00+07:00')

    def test_due_dispatch_once_and_future_schedule_not_sent(self):
        self.account()
        self.schedule()
        with patch('email_reminders.send_email', return_value=(['recipient@example.com'], {})) as transport:
            self.assertEqual(process_due_emails(self.app), 0)
            self.due()
            self.assertEqual(process_due_emails(self.app), 1)
            self.assertEqual(process_due_emails(self.app), 0)
            self.assertEqual(transport.call_count, 1)
        self.assertEqual(self.rows('email_deliveries')[0]['status'], 'sent')
        self.assertEqual(self.rows('email_schedules')[0]['active'], 0)

    def test_concurrent_workers_cannot_send_same_slot_twice(self):
        self.account(); self.schedule(); self.due()
        def accepted(*args):
            time.sleep(.05)
            return ['recipient@example.com'], {}
        with patch('email_reminders.send_email', side_effect=accepted) as transport:
            with ThreadPoolExecutor(max_workers=2) as pool:
                results = list(pool.map(lambda _: process_due_emails(self.app, 1), range(2)))
            self.assertEqual(sum(results), 1)
            self.assertEqual(transport.call_count, 1)
        self.assertEqual(len(self.rows('email_deliveries')), 1)

    def test_recurring_schedule_skips_missed_slots_without_copying_files(self):
        self.account()
        end = (now_wib()+timedelta(days=20)).date().isoformat()
        self.schedule(recurrence='daily', repeat_until=end, attachments=[(io.BytesIO(b'once'), 'shared.txt')])
        with closing(db_connect(self.database)) as db:
            with db:
                db.execute('UPDATE email_schedules SET next_run=?', (stamp(now_wib()-timedelta(days=5)),))
        with patch('email_reminders.send_email', return_value=(['recipient@example.com'], {})):
            self.assertEqual(process_due_emails(self.app), 1)
        self.assertGreater(datetime.fromisoformat(self.rows('email_schedules')[0]['next_run']), now_wib())
        self.assertEqual(len(self.rows('email_attachments')), 1)
        self.assertEqual(len(self.rows('email_deliveries')), 1)

    def test_failed_retry_and_partial_or_unknown_never_auto_retry(self):
        self.account(); self.schedule(); self.due()
        with patch('email_reminders.send_email', side_effect=EmailTransportError('Login ditolak')):
            process_due_emails(self.app)
        self.assertEqual(self.rows('email_deliveries')[0]['status'], 'failed')
        self.client.post('/reminders/email/deliveries/1/retry', data={'csrf':self.csrf})
        with patch('email_reminders.send_email', return_value=(['recipient@example.com'], {})):
            self.assertEqual(process_due_emails(self.app), 1)
        self.assertEqual(self.rows('email_deliveries')[0]['attempts'], 2)
        self.schedule(); self.due(2)
        with patch('email_reminders.send_email', side_effect=EmailTransportError('Ambigu', uncertain=True)):
            process_due_emails(self.app)
        self.assertEqual(self.rows('email_deliveries')[1]['status'], 'unknown')
        self.client.post('/reminders/email/deliveries/2/retry', data={'csrf':self.csrf})
        with patch('email_reminders.send_email') as transport:
            self.assertEqual(process_due_emails(self.app), 0)
            transport.assert_not_called()
        self.schedule(recipients='one@example.com,two@example.com'); self.due(3)
        with patch('email_reminders.send_email', return_value=(['one@example.com'], {'two@example.com':550})):
            process_due_emails(self.app)
        self.assertEqual(self.rows('email_deliveries')[2]['status'], 'partial')
        self.client.post('/reminders/email/deliveries/3/retry', data={'csrf':self.csrf})
        self.assertEqual(self.rows('email_deliveries')[2]['status'], 'partial')

    def test_crashed_inflight_becomes_unknown_without_resend(self):
        self.account(); self.schedule(); self.due()
        with closing(db_connect(self.database)) as db:
            claim_delivery(db, now_wib()-timedelta(minutes=20), 1)
        with patch('email_reminders.send_email') as transport:
            self.assertEqual(process_due_emails(self.app), 0)
            transport.assert_not_called()
        self.assertEqual(self.rows('email_deliveries')[0]['status'], 'unknown')

    def test_unconnected_account_does_not_block_ready_account(self):
        self.account(provider='outlook', host='smtp.office365.com', auth_mode='oauth2', client_id='app-id')
        self.account(label='Hosting'); self.schedule(); self.schedule(account_id='2'); self.due(1); self.due(2)
        with patch('email_reminders.send_email', return_value=(['recipient@example.com'], {})):
            self.assertEqual(process_due_emails(self.app), 1)
        self.assertEqual(self.rows('email_deliveries')[0]['schedule_id'], 2)

    def test_cancel_delete_and_attachment_cleanup(self):
        self.account(); self.schedule(attachments=[(io.BytesIO(b'cleanup'), 'file.txt')])
        self.client.post('/reminders/email/1/delete', data={'csrf':self.csrf})
        self.assertEqual(len(self.rows('email_schedules')), 1)
        self.client.post('/reminders/email/1/cancel', data={'csrf':self.csrf})
        with patch('email_reminders.send_email') as transport:
            self.assertEqual(process_due_emails(self.app), 0)
            transport.assert_not_called()
        self.client.post('/reminders/email/1/delete', data={'csrf':self.csrf})
        self.assertEqual(self.rows('email_schedules'), [])
        self.assertEqual(self.rows('email_attachments'), [])

    def test_smtp_tls_message_attachments_and_quit_failure(self):
        self.account(); self.schedule(attachments=[(io.BytesIO(b'pdf data'), 'Tagihan.pdf')])
        with closing(db_connect(self.database)) as db:
            claimed = claim_delivery(db, now_wib(), 1)
            delivery, schedule, account = claimed
            files = db.execute('SELECT * FROM email_attachments').fetchall()
            client = Mock(); client.send_message.return_value = {}; client.quit.side_effect = smtplib.SMTPServerDisconnected()
            with patch('email_transport.smtplib.SMTP', return_value=client) as factory:
                accepted, rejected = send_email(account, delivery, schedule, files, self.secret, db)
            self.assertEqual(accepted, ['recipient@example.com']); self.assertEqual(rejected, {})
            context = client.starttls.call_args.kwargs['context']
            self.assertTrue(context.check_hostname); self.assertEqual(context.verify_mode, ssl.CERT_REQUIRED)
            client.login.assert_called_once_with('sender@example.com', 'smtp-private-password')
            message = client.send_message.call_args.args[0]
            self.assertIn('Isi email uji', message.get_body().get_content())
            self.assertEqual(next(message.iter_attachments()).get_payload(decode=True), b'pdf data')
            client.close.assert_called_once()

    def test_smtp_disconnect_during_data_is_uncertain(self):
        self.account(); self.schedule()
        with closing(db_connect(self.database)) as db:
            delivery, schedule, account = claim_delivery(db, now_wib(), 1)
            client = Mock(); client.send_message.side_effect = smtplib.SMTPServerDisconnected()
            with patch('email_transport.smtplib.SMTP', return_value=client):
                with self.assertRaises(EmailTransportError) as raised:
                    send_email(account, delivery, schedule, [], self.secret, db)
            self.assertTrue(raised.exception.uncertain)

    def test_smtp_ssl_and_connection_test_failure_are_reported(self):
        self.account(security='ssl', port='465'); self.schedule()
        with closing(db_connect(self.database)) as db:
            delivery, schedule, account = claim_delivery(db, now_wib(), 1)
            client = Mock(); client.send_message.return_value = {}
            with patch('email_transport.smtplib.SMTP_SSL', return_value=client) as transport:
                send_email(account, delivery, schedule, [], self.secret, db)
            self.assertEqual(transport.call_args.args, ('mail.example.com', 465))
            self.assertTrue(transport.call_args.kwargs['context'].check_hostname)
            client.starttls.assert_not_called()
        failed = Mock(); failed.noop.side_effect = smtplib.SMTPServerDisconnected()
        with patch('email_reminders.smtp_connect', return_value=failed):
            response = self.client.post('/reminders/email/accounts/1/test', data={'csrf':self.csrf}, follow_redirects=True)
        self.assertEqual(response.status_code, 200)
        self.assertIn('Koneksi SMTP terputus', response.get_data(as_text=True))

    def test_google_and_microsoft_oauth_state_pkce_and_callback(self):
        for provider, host, domain in (('gmail','smtp.gmail.com','accounts.google.com'), ('outlook','smtp.office365.com','login.microsoftonline.com')):
            self.account(provider=provider, host=host, auth_mode='oauth2', client_id='oauth-client', client_secret='secret')
            account_id = self.rows('email_accounts')[-1]['id']
            response = self.client.post(f'/reminders/email/accounts/{account_id}/connect', data={'csrf':self.csrf})
            url = urlsplit(response.json['authorization_url']); params = parse_qs(url.query)
            self.assertEqual(url.hostname, domain)
            self.assertEqual(params['code_challenge_method'], ['S256'])
            self.assertNotIn('client_secret', params)
            with patch('email_reminders.token_request', return_value={'access_token':'access', 'refresh_token':'private-refresh'}) as token:
                result = self.client.get('/reminders/email/oauth/callback', query_string={'state':params['state'][0], 'code':'valid-code'})
            self.assertEqual(result.status_code, 303)
            self.assertIn('code_verifier', token.call_args.args[1])
            account = self.rows('email_accounts')[-1]
            self.assertEqual(decrypt(self.secret, account['refresh_token']), 'private-refresh')
            self.assertEqual(self.client.get('/reminders/email/oauth/callback', query_string={'state':params['state'][0], 'code':'valid-code'}).status_code, 400)

    def test_oauth_refresh_rotates_encrypted_token_and_uses_xoauth2(self):
        self.account(provider='outlook', host='smtp.office365.com', auth_mode='oauth2', client_id='client')
        with closing(db_connect(self.database)) as db:
            with db:
                db.execute('UPDATE email_accounts SET refresh_token=?', (encrypt(self.secret, 'old-refresh'),))
        self.schedule()
        with closing(db_connect(self.database)) as db:
            delivery, schedule, account = claim_delivery(db, now_wib(), 1)
            client = Mock(); client.send_message.return_value = {}
            with patch('email_transport.smtplib.SMTP', return_value=client), patch('email_transport.token_request', return_value={'access_token':'access-secret','refresh_token':'new-refresh'}):
                send_email(account, delivery, schedule, [], self.secret, db)
            self.assertEqual(client.auth.call_args.args[0], 'XOAUTH2')
            self.assertIn('auth=Bearer access-secret', client.auth.call_args.args[1]())
            self.assertEqual(decrypt(self.secret, self.rows('email_accounts')[0]['refresh_token']), 'new-refresh')

    def test_oauth_invalid_state_never_exchanges_code(self):
        self.account(provider='gmail', host='smtp.gmail.com', auth_mode='oauth2', client_id='client')
        self.client.post('/reminders/email/accounts/1/connect', data={'csrf':self.csrf})
        with patch('email_reminders.token_request') as token:
            self.assertEqual(self.client.get('/reminders/email/oauth/callback?state=wrong&code=private').status_code, 400)
            token.assert_not_called()

    def test_status_poll_does_not_fill_log_and_escapes_message(self):
        self.account(); self.schedule(message='<script>alert(1)</script>')
        before = len(self.rows_from_log())
        for _ in range(3):
            self.client.get('/reminders/email/status')
        self.assertEqual(len(self.rows_from_log()), before)
        html = self.client.get('/?page=reminder_email').get_data(as_text=True)
        self.assertIn('&lt;script&gt;alert(1)&lt;/script&gt;', html)
        self.assertNotIn('<script>alert(1)</script>', html)

    def rows_from_log(self):
        with closing(self.app.extensions['log_cache'].connect()) as db:
            return db.execute('SELECT * FROM activity_log').fetchall()

    def test_csrf_and_sender_settings_permissions(self):
        self.assertEqual(self.client.post('/reminders/email/accounts', data={}).status_code, 400)
        self.app.config['AUTH_REQUIRED'] = True
        self.assertEqual(self.app.test_client().get('/reminders/email/status').status_code, 303)
        password = generate_password_hash('test-password-123')
        with closing(db_connect(self.database)) as db:
            with db:
                db.execute("INSERT INTO access_authorizations(otorisasi,akses,user_name,password_hash) VALUES ('STAFF','All Menu','staff',?)", (password,))
        with self.client.session_transaction() as session:
            session['user_id']=1; session['auth_source']='authorization'
            session['auth_version']=hashlib.sha256(password.encode()).hexdigest()
        self.assertEqual(self.client.post('/reminders/email/accounts', data={'csrf':self.csrf}).status_code, 403)
        self.assertEqual(self.client.post('/reminders/email/accounts/1/connect', data={'csrf':self.csrf}).status_code, 403)


if __name__ == '__main__':
    unittest.main()
