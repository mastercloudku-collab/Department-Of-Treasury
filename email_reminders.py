"""Persistent email schedules, bounded attachments and SMTP delivery history."""
import calendar
import io
import json
import mimetypes
import re
import secrets
import shutil
import smtplib
import sqlite3
import threading
import time
from base64 import urlsafe_b64encode
from contextlib import closing
from datetime import datetime, timedelta, timezone
from email.utils import make_msgid
from hashlib import sha256
from pathlib import Path
from urllib.parse import urlencode

from flask import abort, flash, g, redirect, request, send_file, session, url_for
from database_backend import connect as connect_database, is_server_database

from email_transport import (PROVIDERS, EmailTransportError, decrypt, email_address, encrypt,
                             oauth_endpoints, send_email, smtp_connect, token_request)

WIB = timezone(timedelta(hours=7))
MAX_FILES = 5
MAX_FILE_BYTES = 5 * 1024 * 1024
MAX_TOTAL_BYTES = 10 * 1024 * 1024
RECURRENCES = {'none': 'Sekali', 'daily': 'Setiap hari', 'weekly': 'Setiap minggu', 'monthly': 'Setiap bulan'}
STATUS_LABELS = {'pending': 'Menunggu jadwal', 'sending': 'Sedang mengirim', 'sent': 'Terkirim ke SMTP',
                 'partial': 'Sebagian penerima ditolak', 'failed': 'Gagal dikirim', 'unknown': 'Status belum pasti',
                 'retry': 'Menunggu percobaan ulang', 'cancelled': 'Dibatalkan'}
_worker_lock = threading.Lock()
_workers = set()
READY_SQL = "a.enabled=1 AND ((a.auth_mode='oauth2' AND a.refresh_token<>'') OR (a.auth_mode='password' AND (a.username='' OR a.password<>'')))"


def now_wib():
    return datetime.now(WIB)


def stamp(value=None):
    return (value or now_wib()).isoformat(timespec='seconds')


def db_connect(database):
    db = connect_database(database, timeout=10)
    if not is_server_database(database):
        db.row_factory = sqlite3.Row
    return db


def init_email_tables(db):
    db.executescript('''
        CREATE TABLE IF NOT EXISTS email_accounts (
            id INTEGER PRIMARY KEY AUTOINCREMENT, label TEXT NOT NULL, provider TEXT NOT NULL,
            sender_email TEXT NOT NULL, sender_name TEXT NOT NULL DEFAULT '',
            host TEXT NOT NULL, port INTEGER NOT NULL, security TEXT NOT NULL,
            username TEXT NOT NULL DEFAULT '', password TEXT NOT NULL DEFAULT '',
            auth_mode TEXT NOT NULL, client_id TEXT NOT NULL DEFAULT '', client_secret TEXT NOT NULL DEFAULT '',
            refresh_token TEXT NOT NULL DEFAULT '', tenant TEXT NOT NULL DEFAULT 'common',
            enabled INTEGER NOT NULL DEFAULT 0, revision INTEGER NOT NULL DEFAULT 1,
            updated_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS email_schedules (
            id INTEGER PRIMARY KEY AUTOINCREMENT, account_id INTEGER NOT NULL,
            sender_email TEXT NOT NULL, sender_name TEXT NOT NULL, recipients_json TEXT NOT NULL,
            subject TEXT NOT NULL, message TEXT NOT NULL, next_run VARCHAR(40),
            recurrence TEXT NOT NULL, recurrence_day INTEGER NOT NULL, repeat_until TEXT,
            active INTEGER NOT NULL DEFAULT 1, cancelled_at TEXT, last_status TEXT NOT NULL DEFAULT 'pending',
            last_delivery_id INTEGER, created_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS email_attachments (
            id INTEGER PRIMARY KEY AUTOINCREMENT, schedule_id INTEGER NOT NULL,
            filename TEXT NOT NULL, mime TEXT NOT NULL, content BLOB NOT NULL, size INTEGER NOT NULL);
        CREATE INDEX IF NOT EXISTS email_attachment_schedule ON email_attachments(schedule_id);
        CREATE TABLE IF NOT EXISTS email_deliveries (
            id INTEGER PRIMARY KEY AUTOINCREMENT, schedule_id INTEGER NOT NULL, scheduled_for VARCHAR(40) NOT NULL,
            status VARCHAR(32) NOT NULL, started_at VARCHAR(40) NOT NULL, finished_at TEXT,
            accepted_json TEXT NOT NULL DEFAULT '[]', rejected_json TEXT NOT NULL DEFAULT '{}',
            last_error TEXT NOT NULL DEFAULT '', attempts INTEGER NOT NULL DEFAULT 1,
            claim_token TEXT NOT NULL, message_id TEXT NOT NULL,
            UNIQUE(schedule_id, scheduled_for));
        CREATE INDEX IF NOT EXISTS email_schedule_due ON email_schedules(active, next_run);
        CREATE INDEX IF NOT EXISTS email_delivery_status ON email_deliveries(status, started_at);
        CREATE TABLE IF NOT EXISTS email_worker_state (id INTEGER PRIMARY KEY CHECK(id=1), heartbeat TEXT NOT NULL);
    ''')


def ready(account):
    return bool(account['enabled'] and (account['refresh_token'] if account['auth_mode'] == 'oauth2'
                                      else (account['password'] or not account['username'])))


def next_occurrence(scheduled, recurrence, anchor_day, repeat_until, after):
    if recurrence == 'none':
        return None
    base = datetime.fromisoformat(scheduled)
    after = max(base, after)
    try:
        if recurrence in ('daily', 'weekly'):
            days = 1 if recurrence == 'daily' else 7
            candidate = base + timedelta(days=((after-base).days // days + 1) * days)
        else:
            months = max(1, (after.year-base.year)*12 + after.month-base.month)
            year, month = divmod(base.year*12 + base.month-1 + months, 12)
            candidate = base.replace(year=year, month=month+1,
                                     day=min(anchor_day, calendar.monthrange(year, month+1)[1]))
            if candidate <= after:
                year, month = divmod(year*12 + month+1, 12)
                candidate = base.replace(year=year, month=month+1,
                                         day=min(anchor_day, calendar.monthrange(year, month+1)[1]))
        return stamp(candidate) if candidate.date().isoformat() <= repeat_until else None
    except (ValueError, OverflowError):
        return None


def claim_delivery(db, now, schedule_id=None):
    """Reserve a single occurrence and advance its schedule atomically."""
    db.execute('BEGIN IMMEDIATE')
    try:
        retry = None if schedule_id else db.execute('''SELECT d.* FROM email_deliveries d
            JOIN email_schedules s ON s.id=d.schedule_id JOIN email_accounts a ON a.id=s.account_id
            WHERE d.status='retry' AND s.cancelled_at IS NULL AND ''' + READY_SQL +
            ' ORDER BY d.started_at,d.id LIMIT 1').fetchone()
        if retry:
            schedule = db.execute('SELECT * FROM email_schedules WHERE id=?', (retry['schedule_id'],)).fetchone()
        else:
            extra = 'AND s.id=?' if schedule_id else 'AND s.next_run<=?'
            schedule = db.execute('''SELECT s.* FROM email_schedules s JOIN email_accounts a ON a.id=s.account_id
                WHERE s.active=1 AND s.cancelled_at IS NULL AND ''' + READY_SQL + ' ' + extra +
                ' ORDER BY s.next_run,s.id LIMIT 1', (schedule_id if schedule_id else stamp(now),)).fetchone()
        if not schedule:
            db.commit()
            return None
        account = db.execute('SELECT * FROM email_accounts WHERE id=?', (schedule['account_id'],)).fetchone()
        if not ready(account):
            db.commit()
            return None
        token = secrets.token_urlsafe(24)
        if retry:
            db.execute("UPDATE email_deliveries SET status='sending',started_at=?,finished_at=NULL,claim_token=?,attempts=attempts+1 WHERE id=? AND status='retry'",
                       (stamp(now), token, retry['id']))
            delivery_id = retry['id']
        else:
            existing = db.execute('SELECT 1 FROM email_deliveries WHERE schedule_id=? AND scheduled_for=?',
                                  (schedule['id'], schedule['next_run'])).fetchone()
            if existing:
                # An already claimed slot must never send a second time.
                db.execute('UPDATE email_schedules SET active=0 WHERE id=?', (schedule['id'],))
                db.commit()
                return None
            delivery_id = db.execute('''INSERT INTO email_deliveries
                (schedule_id,scheduled_for,status,started_at,claim_token,message_id) VALUES (?,?,'sending',?,?,?)''',
                                     (schedule['id'], schedule['next_run'], stamp(now), token,
                                      make_msgid(domain=schedule['sender_email'].split('@')[1]))).lastrowid
            following = next_occurrence(schedule['next_run'], schedule['recurrence'], schedule['recurrence_day'],
                                        schedule['repeat_until'], now)
            db.execute('UPDATE email_schedules SET next_run=?,active=? WHERE id=?',
                       (following, int(following is not None), schedule['id']))
        db.execute("UPDATE email_schedules SET last_status='sending',last_delivery_id=? WHERE id=?",
                   (delivery_id, schedule['id']))
        delivery = dict(db.execute('SELECT * FROM email_deliveries WHERE id=?', (delivery_id,)).fetchone())
        db.commit()
        return delivery, dict(schedule), dict(account)
    except Exception:
        db.rollback()
        raise


def deliver_claim(db, claimed, secret):
    delivery, schedule, account = claimed
    attachments = db.execute('SELECT * FROM email_attachments WHERE schedule_id=? ORDER BY id', (schedule['id'],)).fetchall()
    accepted, rejected, error = [], {}, ''
    try:
        accepted, rejected = send_email(account, delivery, schedule, attachments, secret, db)
        status = 'partial' if rejected else 'sent'
        if rejected:
            error = 'Sebagian alamat ditolak SMTP. Jangan ulangi seluruh email karena penerima lain sudah diterima server.'
    except EmailTransportError as problem:
        status, error = ('unknown' if problem.uncertain else 'failed'), str(problem)
    except Exception:
        # Unexpected failures after a claim require review, never automatic resend.
        status, error = 'unknown', 'Proses pengiriman terhenti. Periksa penyedia email sebelum mengirim ulang.'
    with db:
        changed = db.execute('''UPDATE email_deliveries SET status=?,finished_at=?,accepted_json=?,rejected_json=?,last_error=?
            WHERE id=? AND claim_token=? AND status='sending' ''',
                             (status, stamp(), json.dumps(accepted), json.dumps(rejected), error,
                              delivery['id'], delivery['claim_token']))
        if changed.rowcount:
            db.execute('UPDATE email_schedules SET last_status=? WHERE id=? AND last_delivery_id=?',
                       (status, schedule['id'], delivery['id']))
    return status


def process_due_emails(app, limit=10):
    processed = 0
    with closing(db_connect(app.config['DATABASE'])) as db:
        stale = stamp(now_wib() - timedelta(minutes=15))
        with db:
            db.execute("UPDATE email_deliveries SET status='unknown',last_error='Proses berhenti sebelum hasil dapat dipastikan. Periksa kotak Terkirim sebelum mengirim ulang.' WHERE status='sending' AND started_at<?", (stale,))
            db.execute('''UPDATE email_schedules SET last_status='unknown' WHERE last_delivery_id IN
                (SELECT id FROM email_deliveries WHERE status='unknown') AND last_status='sending' ''')
        for _ in range(max(1, min(limit, 100))):
            with db:
                db.execute('INSERT INTO email_worker_state VALUES (1,?) ON CONFLICT(id) DO UPDATE SET heartbeat=excluded.heartbeat', (stamp(),))
            claimed = claim_delivery(db, now_wib())
            if not claimed:
                break
            deliver_claim(db, claimed, app.config['SECRET_KEY'])
            processed += 1
    return processed


def run_email_worker(app, stop=None):
    stop = stop or threading.Event()
    while not stop.is_set():
        try:
            process_due_emails(app)
        except Exception:
            app.logger.error('Email scheduler could not complete its queue check.')
        stop.wait(15)


def start_worker(app):
    if app.testing or not app.config.get('EMAIL_WORKER_ENABLED', True):
        return
    key = str(Path(app.config['DATABASE']).resolve())
    with _worker_lock:
        if key in _workers:
            return
        _workers.add(key)
    threading.Thread(target=run_email_worker, args=(app,), name='email-reminder-worker', daemon=True).start()


def public_account(row):
    result = {name: row[name] for name in ('id', 'label', 'provider', 'sender_email', 'sender_name', 'host', 'port',
                                         'security', 'username', 'auth_mode', 'client_id', 'tenant', 'enabled', 'revision')}
    result.update(provider_label=PROVIDERS[row['provider']], has_password=bool(row['password']),
                  has_client_secret=bool(row['client_secret']), connected=bool(row['refresh_token']), ready=ready(row))
    return result


def delivery_status(db):
    deliveries = db.execute('''SELECT d.id,d.schedule_id,d.status,d.scheduled_for,d.started_at,d.finished_at,
        d.attempts,d.accepted_json,d.rejected_json,d.last_error,s.subject,s.sender_email,s.recipients_json
        FROM email_deliveries d JOIN email_schedules s ON s.id=d.schedule_id ORDER BY d.id DESC LIMIT 50''').fetchall()
    result = []
    for row in deliveries:
        item = dict(row)
        item['status_label'] = STATUS_LABELS.get(item['status'], item['status'])
        item['recipients'] = ', '.join(json.loads(item.pop('recipients_json')))
        item['accepted'] = json.loads(item.pop('accepted_json'))
        item['rejected'] = json.loads(item.pop('rejected_json'))
        result.append(item)
    counts = dict(db.execute('SELECT status,COUNT(*) FROM email_deliveries GROUP BY status').fetchall())
    heartbeat = db.execute('SELECT heartbeat FROM email_worker_state WHERE id=1').fetchone()
    return {'deliveries': result, 'counts': counts,
            'active': db.execute('SELECT COUNT(*) FROM email_schedules WHERE active=1').fetchone()[0],
            'worker_active': bool(heartbeat and (now_wib()-datetime.fromisoformat(heartbeat[0])).total_seconds() < 180)}


def make_email_view(db, args):
    accounts = [public_account(row) for row in db.execute('SELECT * FROM email_accounts ORDER BY id')]
    schedules = []
    for row in db.execute('''SELECT s.*,a.label AS account_label,a.enabled AS account_enabled FROM email_schedules s
        JOIN email_accounts a ON a.id=s.account_id ORDER BY s.id DESC LIMIT 100'''):
        item = dict(row)
        item['recipients'] = ', '.join(json.loads(item['recipients_json']))
        item['status_label'] = STATUS_LABELS[item['last_status']]
        item['recurrence_label'] = RECURRENCES[item['recurrence']]
        item['attachments'] = [dict(file) for file in db.execute('SELECT id,filename,size FROM email_attachments WHERE schedule_id=?', (row['id'],))]
        schedules.append(item)
    account_id = args.get('account', type=int)
    editing = next((account for account in accounts if account['id'] == account_id), None)
    draft = {key: request.form.get(key, '') for key in ('account_id', 'recipients', 'subject', 'message', 'scheduled_at', 'recurrence', 'repeat_until')}
    return dict(delivery_status(db), accounts=accounts, schedules=schedules, editing=editing,
                draft=draft, min_schedule=now_wib().strftime('%Y-%m-%dT%H:%M'), recurrences=RECURRENCES,
                statuses=STATUS_LABELS, providers=PROVIDERS)


def validate_account(form, old, secret):
    provider = form.get('provider', 'smtp')
    if provider not in PROVIDERS:
        raise ValueError('Pilih penyedia email yang tersedia.')
    auth_mode = form.get('auth_mode', 'password')
    if auth_mode not in {'password', 'oauth2'} or (provider == 'smtp' and auth_mode != 'password') or (provider == 'outlook' and auth_mode != 'oauth2'):
        raise ValueError('Outlook memakai OAuth; hosting SMTP memakai kredensial SMTP.')
    values = {key: form.get(key, '').strip() for key in ('label', 'sender_name', 'host', 'username', 'client_id', 'tenant')}
    values['sender_email'] = email_address(form.get('sender_email', ''))
    if not values['label'] or len(values['label']) > 80 or len(values['sender_name']) > 100:
        raise ValueError('Isi nama akun maksimal 80 karakter dan nama pengirim maksimal 100 karakter.')
    if any(re.search(r'[\x00-\x1f\x7f]', value) for value in values.values()):
        raise ValueError('Pengaturan akun tidak boleh mengandung baris baru atau karakter kontrol.')
    if not re.fullmatch(r'[A-Za-z0-9.:-]{1,253}', values['host']):
        raise ValueError('Isi hostname SMTP tanpa https:// atau path, misalnya mail.perusahaan.com.')
    if len(values['username']) > 254 or len(values['client_id']) > 250:
        raise ValueError('Akun SMTP atau ID aplikasi terlalu panjang.')
    try:
        port = int(form.get('port', ''))
        if not 1 <= port <= 65535:
            raise ValueError()
    except ValueError as error:
        raise ValueError('Port SMTP harus berupa angka 1 sampai 65535.') from error
    security = form.get('security', '')
    if security not in {'starttls', 'ssl'}:
        raise ValueError('Pilih STARTTLS atau SSL/TLS untuk melindungi koneksi email.')
    if provider == 'gmail' and values['host'] != 'smtp.gmail.com':
        raise ValueError('Akun Gmail memakai server smtp.gmail.com.')
    if provider == 'outlook' and values['host'] not in {'smtp.office365.com', 'smtp-mail.outlook.com'}:
        raise ValueError('Pilih server Microsoft 365 atau Outlook.com yang tersedia.')
    if auth_mode == 'oauth2' and not values['client_id']:
        raise ValueError('Isi Client ID aplikasi OAuth sebelum menyambungkan akun.')
    values['tenant'] = values['tenant'] or 'common'
    if not re.fullmatch(r'[A-Za-z0-9.-]{1,150}', values['tenant']):
        raise ValueError('Tenant Microsoft tidak valid; gunakan common atau Tenant ID organisasi.')
    same_login = old and all(old[key] == value for key, value in (
        ('provider', provider), ('host', values['host']), ('username', values['username']), ('auth_mode', auth_mode)))
    same_oauth = same_login and old['client_id'] == values['client_id'] and old['tenant'] == values['tenant'] and old['sender_email'].casefold() == values['sender_email'].casefold()
    password, client_secret = form.get('password', ''), form.get('client_secret', '')
    if max(len(password), len(client_secret)) > 4000:
        raise ValueError('Kredensial terlalu panjang.')
    values.update(provider=provider, auth_mode=auth_mode, port=port, security=security,
                  password=encrypt(secret, password) if password else (old['password'] if same_login else ''),
                  client_secret=encrypt(secret, client_secret) if client_secret else (old['client_secret'] if same_oauth else ''),
                  refresh_token=old['refresh_token'] if same_oauth else '', enabled=int(form.get('enabled') == '1'), updated_at=stamp())
    if auth_mode == 'password' and values['username'] and not values['password']:
        raise ValueError('Isi sandi SMTP atau App Password untuk akun ini.')
    return values


def validate_schedule(form, files, db, database):
    try:
        account_id = int(form.get('account_id', '0'))
        if not 0 < account_id <= 9223372036854775807:
            raise ValueError()
    except ValueError as error:
        raise ValueError('Pilih akun email pengirim.') from error
    account = db.execute('SELECT * FROM email_accounts WHERE id=?', (account_id,)).fetchone()
    if account is None:
        raise ValueError('Akun pengirim tidak ditemukan. Tambahkan akun pengirim terlebih dahulu.')
    raw_recipients = form.get('recipients', '')
    if len(raw_recipients) > 6000:
        raise ValueError('Daftar penerima terlalu panjang. Maksimal 20 alamat email.')
    recipients = []
    for value in re.split(r'[,;\r\n]+', raw_recipients):
        if value.strip():
            value = email_address(value)
            if value.casefold() not in {item.casefold() for item in recipients}:
                recipients.append(value)
    if not 1 <= len(recipients) <= 20:
        raise ValueError('Isi minimal 1 dan maksimal 20 email penerima.')
    subject, message = form.get('subject', '').strip(), form.get('message', '').strip()
    if not subject or len(subject) > 200 or re.search(r'[\x00-\x1f\x7f]', subject):
        raise ValueError('Subjek wajib diisi, maksimal 200 karakter dan tanpa baris baru.')
    if not message or len(message) > 20000 or '\x00' in message:
        raise ValueError('Text email wajib diisi dan maksimal 20.000 karakter.')
    try:
        scheduled = datetime.strptime(form.get('scheduled_at', ''), '%Y-%m-%dT%H:%M').replace(tzinfo=WIB)
    except ValueError as error:
        raise ValueError('Pilih tanggal dan jam pengiriman yang valid dalam WIB.') from error
    if scheduled < now_wib() - timedelta(minutes=1):
        raise ValueError('Jadwal tidak boleh berada di masa lalu.')
    recurrence = form.get('recurrence', 'none')
    if recurrence not in RECURRENCES:
        raise ValueError('Pilih jadwal sekali, harian, mingguan, atau bulanan.')
    repeat_until = None
    if recurrence != 'none':
        try:
            repeat_until = datetime.strptime(form.get('repeat_until', ''), '%Y-%m-%d').date().isoformat()
        except ValueError as error:
            raise ValueError('Pilih tanggal akhir pengiriman berulang.') from error
        if repeat_until < scheduled.date().isoformat():
            raise ValueError('Akhir pengulangan tidak boleh sebelum jadwal pertama.')
    uploads = [file for file in files if file.filename]
    if len(uploads) > MAX_FILES:
        raise ValueError('Maksimal 5 lampiran per jadwal.')
    attachments, total = [], 0
    for upload in uploads:
        filename = re.sub(r'[\x00-\x1f\x7f]', '', upload.filename.replace('\\', '/').rsplit('/', 1)[-1]).strip()[:180]
        if not filename:
            raise ValueError('Nama lampiran tidak valid.')
        content = upload.read(MAX_FILE_BYTES+1)
        if not content or len(content) > MAX_FILE_BYTES:
            raise ValueError('Setiap lampiran harus berisi data dan maksimal 5 MiB.')
        total += len(content)
        if total > MAX_TOTAL_BYTES:
            raise ValueError('Total lampiran maksimal 10 MiB per jadwal.')
        mime = mimetypes.guess_type(filename)[0] or 'application/octet-stream'
        attachments.append((filename, mime, content, len(content)))
    if total and not is_server_database(database):
        try:
            if shutil.disk_usage(Path(database).parent).free < total*3 + 64*1024*1024:
                raise ValueError('Ruang disk terlalu sedikit untuk menyimpan lampiran. Kelola penyimpanan terlebih dahulu.')
        except OSError as error:
            raise ValueError('Ruang disk belum dapat diperiksa. Coba unggah lampiran kembali.') from error
    return account, recipients, subject, message, scheduled, recurrence, repeat_until, attachments


def register_email_reminders(app, get_db):
    def home():
        return redirect(url_for('index', page='reminder_email'), code=303)

    def form_error(error):
        flash(str(error), 'error')
        return app.view_functions['index'](), 400

    def admin():
        if not g.access_admin:
            abort(403)

    @app.before_request
    def email_worker_start():
        start_worker(app)

    @app.post('/reminders/email/accounts')
    def email_account_save():
        admin()
        db = get_db()
        try:
            raw_id = request.form.get('id', '')
            if raw_id and not re.fullmatch(r'[1-9][0-9]{0,17}', raw_id):
                raise ValueError('ID akun tidak valid.')
            old = db.execute('SELECT * FROM email_accounts WHERE id=?', (int(raw_id),)).fetchone() if raw_id else None
            if raw_id and old is None:
                abort(404)
            values = validate_account(request.form, old, app.config['SECRET_KEY'])
            columns = list(values)
            with db:
                if old:
                    revision = request.form.get('revision', '')
                    if revision != str(old['revision']):
                        raise ValueError('Akun berubah di tab lain. Muat ulang sebelum menyimpan.')
                    changed = db.execute('UPDATE email_accounts SET ' + ','.join(key+'=?' for key in columns) +
                                         ',revision=revision+1 WHERE id=? AND revision=?',
                                         (*values.values(), old['id'], old['revision']))
                    if not changed.rowcount:
                        raise ValueError('Akun berubah di tab lain. Muat ulang sebelum menyimpan.')
                else:
                    db.execute('INSERT INTO email_accounts ('+','.join(columns)+') VALUES ('+','.join('?' for _ in columns)+')', tuple(values.values()))
        except ValueError as error:
            return form_error(error)
        flash('Akun pengirim disimpan. Akun OAuth perlu disambungkan melalui tombol Hubungkan.', 'success')
        return home()

    @app.post('/reminders/email/accounts/<int:account_id>/test')
    def email_account_test(account_id):
        admin()
        account = get_db().execute('SELECT * FROM email_accounts WHERE id=?', (account_id,)).fetchone()
        if account is None:
            abort(404)
        try:
            client = smtp_connect(account, app.config['SECRET_KEY'], get_db())
            try:
                code, _ = client.noop()
                if code >= 400:
                    raise EmailTransportError('Server SMTP belum menerima pemeriksaan koneksi. Coba kembali.')
            finally:
                client.close()
            flash('Koneksi dan login SMTP berhasil. Tidak ada email uji yang dikirim.', 'success')
        except EmailTransportError as error:
            flash(str(error), 'error')
        except (OSError, smtplib.SMTPException):
            flash('Koneksi SMTP terputus saat diperiksa. Coba kembali tanpa mengirim email.', 'error')
        return home()

    @app.post('/reminders/email/accounts/<int:account_id>/connect')
    def email_oauth_connect(account_id):
        admin()
        account = get_db().execute('SELECT * FROM email_accounts WHERE id=?', (account_id,)).fetchone()
        if account is None:
            abort(404)
        if account['auth_mode'] != 'oauth2':
            abort(400)
        authorize, _, scope = oauth_endpoints(account)
        state, verifier = secrets.token_urlsafe(32), secrets.token_urlsafe(64)
        callback = url_for('email_oauth_callback', _external=True)
        session['email_oauth_pending'] = {'state': state, 'verifier': verifier, 'account_id': account_id,
                                           'created': time.time(), 'callback': callback, 'revision': account['revision']}
        values = {'client_id': account['client_id'], 'redirect_uri': callback, 'response_type': 'code',
                  'scope': scope, 'state': state, 'code_challenge_method': 'S256',
                  'code_challenge': urlsafe_b64encode(sha256(verifier.encode()).digest()).decode().rstrip('=')}
        values.update({'access_type': 'offline', 'prompt': 'consent'} if account['provider'] == 'gmail' else {'prompt': 'select_account'})
        # A script navigation avoids cross-origin form redirects being blocked
        # by the application's strict form-action CSP.
        return {'authorization_url': authorize+'?'+urlencode(values)}

    @app.get('/reminders/email/oauth/callback')
    def email_oauth_callback():
        admin()
        pending = session.pop('email_oauth_pending', None)
        if (not pending or time.time()-pending['created'] > 600 or
                not secrets.compare_digest(request.args.get('state', ''), pending['state'])):
            abort(400, description='Sesi otorisasi kedaluwarsa. Hubungkan akun kembali.')
        account = get_db().execute('SELECT * FROM email_accounts WHERE id=?', (pending['account_id'],)).fetchone()
        if not account or account['revision'] != pending['revision']:
            flash('Pengaturan akun berubah. Hubungkan ulang akun dengan pengaturan terbaru.', 'error')
            return home()
        code = request.args.get('code', '')
        if request.args.get('error') or not code or len(code) > 8192:
            flash('Izin koneksi email belum diberikan. Anda dapat menghubungkan ulang akun.', 'error')
            return home()
        _, endpoint, _ = oauth_endpoints(account)
        values = {'grant_type': 'authorization_code', 'client_id': account['client_id'], 'code': code,
                  'redirect_uri': pending['callback'], 'code_verifier': pending['verifier']}
        try:
            secret = decrypt(app.config['SECRET_KEY'], account['client_secret'])
            if secret:
                values['client_secret'] = secret
            result = token_request(endpoint, values)
            if not result.get('refresh_token'):
                raise EmailTransportError('Penyedia belum memberi izin akses offline. Hubungkan ulang akun dan izinkan pengiriman terjadwal.')
            with get_db():
                get_db().execute('UPDATE email_accounts SET refresh_token=?,revision=revision+1,updated_at=? WHERE id=? AND revision=?',
                                 (encrypt(app.config['SECRET_KEY'], result['refresh_token']), stamp(), account['id'], account['revision']))
            flash('Akun OAuth tersambung. Pastikan akun yang dipilih memiliki alamat pengirim yang sama dan aktifkan pengiriman akun.', 'success')
        except EmailTransportError as error:
            flash(str(error), 'error')
        return home()

    @app.post('/reminders/email')
    def email_reminder_create():
        db = get_db()
        try:
            account, recipients, subject, message, scheduled, recurrence, repeat_until, files = validate_schedule(
                request.form, request.files.getlist('attachments'), db, app.config['DATABASE'])
            with db:
                identifier = db.execute('''INSERT INTO email_schedules
                    (account_id,sender_email,sender_name,recipients_json,subject,message,next_run,recurrence,recurrence_day,repeat_until,created_at)
                    VALUES (?,?,?,?,?,?,?,?,?,?,?)''',
                                        (account['id'], account['sender_email'], account['sender_name'], json.dumps(recipients),
                                         subject, message, stamp(scheduled), recurrence, scheduled.day, repeat_until, stamp())).lastrowid
                db.executemany('INSERT INTO email_attachments(schedule_id,filename,mime,content,size) VALUES (?,?,?,?,?)',
                               [(identifier, *file) for file in files])
        except ValueError as error:
            return form_error(error)
        flash('Jadwal email dan lampiran disimpan. Pengiriman mengikuti akun aktif serta waktu WIB yang dipilih.', 'success')
        return home()

    @app.get('/reminders/email/status')
    def email_reminder_status():
        data = delivery_status(get_db())
        data['schedules'] = [dict(row) for row in get_db().execute('SELECT id,last_status,next_run,active,cancelled_at FROM email_schedules ORDER BY id DESC LIMIT 100')]
        return data

    @app.get('/reminders/email/attachments/<int:attachment_id>')
    def email_attachment_download(attachment_id):
        row = get_db().execute('SELECT * FROM email_attachments WHERE id=?', (attachment_id,)).fetchone()
        if row is None:
            abort(404)
        return send_file(io.BytesIO(row['content']), mimetype='application/octet-stream', as_attachment=True, download_name=row['filename'])

    @app.post('/reminders/email/<int:schedule_id>/send')
    def email_reminder_send(schedule_id):
        # Claim/transport use a dedicated connection, not a request-held transaction.
        with closing(db_connect(app.config['DATABASE'])) as db:
            if not db.execute('SELECT 1 FROM email_schedules WHERE id=?', (schedule_id,)).fetchone():
                abort(404)
            claimed = claim_delivery(db, now_wib(), schedule_id)
            if not claimed:
                flash('Jadwal sudah diproses/dihentikan atau akun belum aktif dan tersambung.', 'error')
            else:
                status = deliver_claim(db, claimed, app.config['SECRET_KEY'])
                flash('Hasil pengiriman: '+STATUS_LABELS[status]+'. Lihat riwayat untuk detail.', 'success' if status == 'sent' else 'error')
        return home()

    @app.post('/reminders/email/deliveries/<int:delivery_id>/retry')
    def email_delivery_retry(delivery_id):
        db = get_db()
        with db:
            result = db.execute('''UPDATE email_deliveries SET status='retry',started_at=? WHERE id=? AND status='failed'
                AND schedule_id IN (SELECT id FROM email_schedules WHERE cancelled_at IS NULL)''', (stamp(), delivery_id))
        if not result.rowcount:
            flash('Hanya pengiriman gagal yang belum diterima SMTP dan belum dibatalkan yang dapat dicoba ulang.', 'error')
        else:
            flash('Percobaan ulang masuk antrean pengiriman.', 'success')
        return home()

    @app.post('/reminders/email/<int:schedule_id>/cancel')
    def email_reminder_cancel(schedule_id):
        db = get_db()
        db.execute('BEGIN IMMEDIATE')
        try:
            if not db.execute('SELECT 1 FROM email_schedules WHERE id=?', (schedule_id,)).fetchone():
                abort(404)
            if db.execute("SELECT 1 FROM email_deliveries WHERE schedule_id=? AND status='sending'", (schedule_id,)).fetchone():
                db.rollback()
                flash('Pengiriman sedang berjalan. Tunggu hasil sebelum menghentikan jadwal.', 'error')
                return home()
            db.execute("UPDATE email_schedules SET active=0,cancelled_at=?,last_status='cancelled' WHERE id=?", (stamp(), schedule_id))
            db.execute("UPDATE email_deliveries SET status='cancelled' WHERE schedule_id=? AND status='retry'", (schedule_id,))
            db.commit()
        except Exception:
            db.rollback()
            raise
        flash('Jadwal dihentikan. Tidak ada pengiriman berikutnya untuk jadwal ini.', 'success')
        return home()

    @app.post('/reminders/email/<int:schedule_id>/delete')
    def email_reminder_delete(schedule_id):
        db = get_db()
        db.execute('BEGIN IMMEDIATE')
        try:
            row = db.execute('SELECT * FROM email_schedules WHERE id=?', (schedule_id,)).fetchone()
            if row is None:
                abort(404)
            if row['active'] or db.execute("SELECT 1 FROM email_deliveries WHERE schedule_id=? AND status IN ('sending','retry')", (schedule_id,)).fetchone():
                db.rollback()
                flash('Hentikan jadwal dan tunggu pengiriman selesai sebelum menghapusnya.', 'error')
                return home()
            for table in ('email_attachments', 'email_deliveries'):
                db.execute(f'DELETE FROM {table} WHERE schedule_id=?', (schedule_id,))
            db.execute('DELETE FROM email_schedules WHERE id=?', (schedule_id,))
            db.commit()
        except Exception:
            db.rollback()
            raise
        flash('Jadwal, lampiran, dan riwayat email dihapus. Rapikan database untuk mengembalikan ruang kosong ke disk.', 'success')
        return home()
