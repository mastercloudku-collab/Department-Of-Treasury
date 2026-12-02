"""SMTP transport with password or refreshable Google/Microsoft OAuth login."""
import json
import re
import smtplib
import ssl
from base64 import urlsafe_b64encode
from email.headerregistry import Address
from email.errors import HeaderParseError
from email.message import EmailMessage
from email.utils import formataddr, formatdate
from hashlib import sha256
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from cryptography.fernet import Fernet, InvalidToken

PROVIDERS = {'smtp': 'SMTP hosting', 'gmail': 'Gmail / Google Workspace', 'outlook': 'Outlook / Microsoft 365'}


class EmailTransportError(Exception):
    def __init__(self, message, uncertain=False):
        super().__init__(message)
        self.uncertain = uncertain


def cipher(secret):
    return Fernet(urlsafe_b64encode(sha256(b'email-credentials-v1\0' + secret.encode()).digest()))


def encrypt(secret, value):
    return cipher(secret).encrypt(value.encode()).decode() if value else ''


def decrypt(secret, value):
    try:
        return cipher(secret).decrypt(value.encode()).decode() if value else ''
    except (InvalidToken, UnicodeError) as error:
        raise EmailTransportError('Kredensial tidak dapat dibaca. Atur ulang sandi atau sambungkan ulang akun pengirim.') from error


def email_address(raw):
    raw = raw.strip()
    try:
        if not raw.isascii() or len(raw) > 254 or re.search(r'[\s\x00-\x1f\x7f]', raw):
            raise ValueError()
        address = Address(addr_spec=raw)
        if not address.username or not address.domain or '.' not in address.domain:
            raise ValueError()
        return address.addr_spec
    except (ValueError, IndexError, HeaderParseError) as error:
        raise ValueError('Masukkan alamat email yang valid, misalnya nama@perusahaan.com.') from error


def oauth_endpoints(account):
    if account['provider'] == 'gmail':
        return ('https://accounts.google.com/o/oauth2/v2/auth', 'https://oauth2.googleapis.com/token', 'https://mail.google.com/')
    tenant = account['tenant'] or 'common'
    if not re.fullmatch(r'[A-Za-z0-9.-]{1,150}', tenant):
        raise EmailTransportError('Tenant Microsoft tidak valid.')
    base = f'https://login.microsoftonline.com/{tenant}/oauth2/v2.0'
    return base + '/authorize', base + '/token', 'offline_access https://outlook.office.com/SMTP.Send'


def token_request(url, values):
    try:
        req = Request(url, data=urlencode(values).encode(), headers={'Content-Type': 'application/x-www-form-urlencoded'})
        with urlopen(req, timeout=20) as response:
            raw = response.read(65537)
        if len(raw) > 65536:
            raise ValueError()
        data = json.loads(raw)
        if not isinstance(data, dict) or not isinstance(data.get('access_token'), str) or not data['access_token']:
            raise ValueError()
        return data
    except (HTTPError, URLError, OSError, ValueError) as error:
        # Provider responses can contain credentials; never echo their body.
        raise EmailTransportError('Otorisasi email gagal. Periksa izin aplikasi dan sambungkan ulang akun pengirim.') from error


def access_token(account, secret, db):
    _, endpoint, scope = oauth_endpoints(account)
    refresh = decrypt(secret, account['refresh_token'])
    if not refresh:
        raise EmailTransportError('Akun OAuth belum tersambung. Hubungkan akun pengirim terlebih dahulu.')
    values = {'grant_type': 'refresh_token', 'client_id': account['client_id'], 'refresh_token': refresh}
    client_secret = decrypt(secret, account['client_secret'])
    if client_secret:
        values['client_secret'] = client_secret
    if account['provider'] == 'outlook':
        values['scope'] = scope
    data = token_request(endpoint, values)
    if data.get('refresh_token'):
        with db:
            db.execute('UPDATE email_accounts SET refresh_token=? WHERE id=? AND refresh_token=?',
                       (encrypt(secret, data['refresh_token']), account['id'], account['refresh_token']))
    return data['access_token']


def smtp_connect(account, secret, db):
    client = None
    try:
        context = ssl.create_default_context()
        if account['security'] == 'ssl':
            client = smtplib.SMTP_SSL(account['host'], account['port'], timeout=20, context=context)
        else:
            client = smtplib.SMTP(account['host'], account['port'], timeout=20)
            client.ehlo()
            client.starttls(context=context)
        client.ehlo()
        if account['auth_mode'] == 'oauth2':
            token = access_token(account, secret, db)
            login = account['username'] or account['sender_email']
            auth = f'user={login}\x01auth=Bearer {token}\x01\x01'
            client.auth('XOAUTH2', lambda challenge=None: auth if challenge is None else '')
        elif account['username']:
            client.login(account['username'], decrypt(secret, account['password']))
        return client
    except EmailTransportError:
        if client is not None:
            client.close()
        raise
    except (smtplib.SMTPException, OSError) as error:
        if client is not None:
            client.close()
        code = getattr(error, 'smtp_code', None)
        suffix = f' (kode {code})' if isinstance(code, int) else ''
        raise EmailTransportError('Koneksi atau login SMTP gagal. Periksa server, TLS, sandi/izin akun.' + suffix) from error


def send_email(account, delivery, schedule, attachments, secret, db):
    if account['sender_email'].casefold() != schedule['sender_email'].casefold():
        raise EmailTransportError('Alamat akun pengirim berubah. Buat jadwal baru dengan akun yang sesuai.')
    recipients = json.loads(schedule['recipients_json'])
    message = EmailMessage()
    message['From'] = formataddr((schedule['sender_name'], schedule['sender_email']))
    message['To'] = ', '.join(recipients)
    message['Subject'] = schedule['subject']
    message['Date'] = formatdate(localtime=False)
    message['Message-ID'] = delivery['message_id']
    message.set_content(schedule['message'])
    for attachment in attachments:
        main, sub = attachment['mime'].split('/', 1)
        message.add_attachment(attachment['content'], maintype=main, subtype=sub, filename=attachment['filename'])
    client = smtp_connect(account, secret, db)
    try:
        refused = client.send_message(message, from_addr=schedule['sender_email'], to_addrs=recipients)
    except smtplib.SMTPRecipientsRefused as error:
        raise EmailTransportError('Seluruh alamat penerima ditolak server SMTP.') from error
    except (smtplib.SMTPSenderRefused, smtplib.SMTPDataError) as error:
        raise EmailTransportError(f'Server SMTP menolak email (kode {error.smtp_code}).') from error
    except (smtplib.SMTPException, OSError) as error:
        raise EmailTransportError('Koneksi terputus saat pengiriman. Periksa kotak Terkirim/penyedia email sebelum mengirim ulang.', uncertain=True) from error
    finally:
        # A failed QUIT must not turn an already accepted email into a retry.
        try:
            client.quit()
        except (smtplib.SMTPException, OSError):
            client.close()
    rejected = {email: int(reason[0]) for email, reason in refused.items()}
    accepted = [email for email in recipients if email not in refused]
    if not accepted:
        raise EmailTransportError('Seluruh alamat penerima ditolak server SMTP.')
    return accepted, rejected
