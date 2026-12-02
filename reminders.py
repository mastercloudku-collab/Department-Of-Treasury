"""WhatsApp reminder scheduling and click-to-chat helpers."""
import json
import calendar
import hashlib
import hmac
import re
import secrets
import sqlite3
import threading
import time
from datetime import datetime, timezone, timedelta
from urllib.parse import urlencode
from flask import Response, abort, flash, redirect, request, url_for
from database_backend import connect as connect_database, is_server_database
from whatsapp_cloud import WhatsAppAPIError, api_enabled, send_text


JAKARTA = timezone(timedelta(hours=7))
MAX_MESSAGE_LENGTH = 4000
WHATSAPP_SENDER_PHONE = '+6285183095344'
MONTHS_ID = ('Januari', 'Februari', 'Maret', 'April', 'Mei', 'Juni',
             'Juli', 'Agustus', 'September', 'Oktober', 'November', 'Desember')
_dispatcher_lock = threading.Lock()
_dispatcher_databases = set()


def init_reminder_tables(db):
    db.execute('''CREATE TABLE IF NOT EXISTS whatsapp_reminders (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        phone TEXT NOT NULL,
        scheduled_at VARCHAR(40) NOT NULL,
        message TEXT NOT NULL,
        created_at TEXT NOT NULL)''')
    existing = {row[1] for row in db.execute('PRAGMA table_info(whatsapp_reminders)')}
    for column, declaration in (
        ('recipient_name', "TEXT NOT NULL DEFAULT ''"),
        ('recurrence', "TEXT NOT NULL DEFAULT 'none'"),
        ('repeat_until', 'TEXT'),
        ('batch_id', "TEXT NOT NULL DEFAULT ''"),
        ('status', "TEXT NOT NULL DEFAULT 'pending'"),
        ('status_updated_at', 'TEXT'),
        ('provider_message_id', 'VARCHAR(255)'),
        ('last_error', 'TEXT'),
        ('sent_at', 'TEXT'),
        ('recurrence_day', 'INTEGER NOT NULL DEFAULT 0'),
    ):
        if column not in existing:
            db.execute(f'ALTER TABLE whatsapp_reminders ADD COLUMN {column} {declaration}')
    db.execute('''CREATE INDEX IF NOT EXISTS whatsapp_reminders_schedule
        ON whatsapp_reminders(scheduled_at, id)''')
    db.execute('''CREATE INDEX IF NOT EXISTS whatsapp_reminders_provider_message
        ON whatsapp_reminders(provider_message_id)''')
    db.execute('''UPDATE whatsapp_reminders SET status='reported_sent'
        WHERE status='sent' AND provider_message_id IS NULL AND status_updated_at IS NOT NULL''')
    db.execute('''UPDATE whatsapp_reminders SET status='reported_failed'
        WHERE status='failed' AND provider_message_id IS NULL AND status_updated_at IS NOT NULL''')


def normalize_phone(raw):
    value = re.sub(r'[\s().-]', '', raw.strip())
    if value.startswith('+'):
        value = value[1:]
    elif value.startswith('0'):
        value = '62' + value[1:]
    if not re.fullmatch(r'[0-9]{8,15}', value):
        raise ValueError('Nomor harus berisi 8–15 digit dan menggunakan kode negara, misalnya 6281234567890.')
    return value


def parse_schedule(raw):
    try:
        parsed = datetime.strptime(raw, '%Y-%m-%dT%H:%M')
    except (TypeError, ValueError) as error:
        raise ValueError('Pilih tanggal dan jam pengiriman yang valid.') from error
    return parsed.replace(tzinfo=JAKARTA).isoformat(timespec='minutes')


def _next_occurrence(row):
    recurrence = row['recurrence']
    if recurrence == 'none' or not row['repeat_until']:
        return None
    scheduled = datetime.fromisoformat(row['scheduled_at'])
    if recurrence == 'daily':
        next_time = scheduled + timedelta(days=1)
    elif recurrence == 'weekly':
        next_time = scheduled + timedelta(weeks=1)
    elif recurrence == 'monthly':
        next_year, next_month = scheduled.year + (scheduled.month == 12), scheduled.month % 12 + 1
        anchor_day = row['recurrence_day'] or scheduled.day
        day = min(anchor_day, calendar.monthrange(next_year, next_month)[1])
        next_time = scheduled.replace(year=next_year, month=next_month, day=day)
    else:
        return None
    if next_time.date().isoformat() > row['repeat_until']:
        return None
    return next_time.isoformat(timespec='minutes')


def _create_next_occurrence(db, row, created_at):
    next_time = _next_occurrence(row)
    if not next_time:
        return
    db.execute('''INSERT INTO whatsapp_reminders
        (phone, scheduled_at, message, created_at, recipient_name, recurrence, repeat_until,
         batch_id, status, recurrence_day)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?)''',
               (row['phone'], next_time, row['message'], created_at, row['recipient_name'],
                row['recurrence'], row['repeat_until'], row['batch_id'],
                row['recurrence_day'] or datetime.fromisoformat(row['scheduled_at']).day))


def _deliver_claimed(db, row, config):
    now = datetime.now(JAKARTA).isoformat(timespec='minutes')
    try:
        provider_id = send_text(config, row['phone'], row['message'])
    except WhatsAppAPIError as error:
        with db:
            db.execute('''UPDATE whatsapp_reminders SET status='failed', status_updated_at=?,
                last_error=? WHERE id=? AND status='sending' ''', (now, str(error)[:500], row['id']))
        return False, str(error)
    with db:
        db.execute('''UPDATE whatsapp_reminders SET status='sent', status_updated_at=?, sent_at=?,
            provider_message_id=?, last_error=NULL WHERE id=? AND status='sending' ''',
                   (now, now, provider_id, row['id']))
        _create_next_occurrence(db, row, now)
    return True, provider_id


def _dispatch_loop(app):
    database = app.config['DATABASE']
    while True:
        try:
            db = connect_database(database, timeout=10)
            if not is_server_database(database):
                db.row_factory = sqlite3.Row
            now = datetime.now(JAKARTA)
            stale = (now - timedelta(minutes=10)).isoformat(timespec='minutes')
            with db:
                db.execute('''UPDATE whatsapp_reminders SET status='uncertain', status_updated_at=?,
                    last_error='Hasil API tidak tersimpan. Periksa status di Meta sebelum mengirim ulang.'
                    WHERE status='sending' AND status_updated_at < ?''',
                           (now.isoformat(timespec='minutes'), stale))
                db.execute('''UPDATE whatsapp_reminders SET status='missed', status_updated_at=?,
                    last_error='Jadwal terlewat saat API belum aktif atau aplikasi berhenti.'
                    WHERE status='pending' AND scheduled_at < ?''',
                           (now.isoformat(timespec='minutes'), stale))
                due_rows = db.execute('''SELECT * FROM whatsapp_reminders
                    WHERE status='pending' AND scheduled_at<=? ORDER BY scheduled_at, id LIMIT 25''',
                                      (now.isoformat(timespec='minutes'),)).fetchall()
            for due in due_rows:
                with db:
                    claim = db.execute('''UPDATE whatsapp_reminders SET status='sending', status_updated_at=?
                        WHERE id=? AND status='pending' ''',
                                       (datetime.now(JAKARTA).isoformat(timespec='minutes'), due['id']))
                    claimed = db.execute('SELECT * FROM whatsapp_reminders WHERE id=?', (due['id'],)).fetchone()
                if claim.rowcount:
                    ok, detail = _deliver_claimed(db, claimed, app.config)
                    if not ok:
                        app.logger.warning('WhatsApp API gagal mengirim pengingat %s: %s', due['id'], detail)
            db.close()
        except Exception:
            app.logger.exception('WhatsApp reminder dispatcher error')
        time.sleep(10)


def _start_dispatcher(app):
    if not api_enabled(app.config):
        return
    database = app.config['DATABASE']
    with _dispatcher_lock:
        if database in _dispatcher_databases:
            return
        _dispatcher_databases.add(database)
    thread = threading.Thread(target=_dispatch_loop, args=(app,),
                              name='whatsapp-reminder-dispatcher', daemon=True)
    thread.start()


def register_reminders(app, get_db):
    @app.post('/reminders/whatsapp')
    def whatsapp_reminder_create():
        contact_ids = request.form.getlist('contact_ids')
        message = request.form.get('message', '').strip()
        try:
            if not contact_ids or len(contact_ids) > 100:
                raise ValueError('Pilih minimal satu penerima dan maksimal 100 penerima sekaligus.')
            if any(not re.fullmatch(r'[1-9][0-9]{0,18}', contact_id)
                   or int(contact_id) > 9223372036854775807 for contact_id in contact_ids):
                raise ValueError('Pilih penerima dari Data Karyawan.')
            if len(set(contact_ids)) != len(contact_ids):
                raise ValueError('Penerima yang sama dipilih lebih dari sekali.')
            placeholders = ','.join('?' for _ in contact_ids)
            contacts = get_db().execute(f'''SELECT id, values_json FROM company_directory_rows
                WHERE kind='karyawan' AND id IN ({placeholders})''',
                                        tuple(int(contact_id) for contact_id in contact_ids)).fetchall()
            contact_by_id = {str(row['id']): row for row in contacts}
            recipients = []
            for contact_id in contact_ids:
                contact = contact_by_id.get(contact_id)
                if not contact:
                    raise ValueError('Kontak tidak ditemukan. Muat ulang daftar Data Karyawan.')
                contact_data = json.loads(contact['values_json'])
                recipient_name = contact_data.get('nama', '').strip()
                if not recipient_name:
                    raise ValueError('Salah satu kontak tidak memiliki nama di Data Karyawan.')
                phone = normalize_phone(contact_data.get('no_tlf', ''))
                recipients.append((recipient_name, phone))
            scheduled_at = parse_schedule(request.form.get('scheduled_at', ''))
            recurrence = request.form.get('recurrence', 'none')
            repeat_until_raw = request.form.get('repeat_until', '').strip()
            if recurrence not in {'none', 'daily', 'weekly', 'monthly'}:
                raise ValueError('Pilih pola pengulangan yang tersedia.')
            if recurrence == 'none':
                repeat_until = None
            else:
                try:
                    repeat_until = datetime.strptime(repeat_until_raw, '%Y-%m-%d').date().isoformat()
                except ValueError as error:
                    raise ValueError('Pilih tanggal akhir pengulangan.') from error
                if repeat_until < scheduled_at[:10]:
                    raise ValueError('Tanggal akhir pengulangan tidak boleh sebelum jadwal pertama.')
            if not message or len(message) > MAX_MESSAGE_LENGTH:
                raise ValueError(f'Isi pesan wajib diisi dan maksimal {MAX_MESSAGE_LENGTH:,} karakter.'.replace(',', '.'))
        except ValueError as error:
            flash(str(error), 'error')
            return redirect(url_for('index', page='reminder_whatsapp'), code=303)

        now = datetime.now(JAKARTA).isoformat(timespec='minutes')
        batch_id = secrets.token_urlsafe(12)
        db = get_db()
        with db:
            db.executemany('''INSERT INTO whatsapp_reminders
                (phone, scheduled_at, message, created_at, recipient_name, recurrence, repeat_until,
                 batch_id, recurrence_day)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)''',
                           [(phone, scheduled_at, message, now, name, recurrence, repeat_until,
                             batch_id, int(scheduled_at[8:10]))
                            for name, phone in recipients])
        flash(f'Jadwal WhatsApp tersimpan untuk {len(recipients)} penerima.', 'success')
        return redirect(url_for('index', page='reminder_whatsapp'), code=303)

    @app.post('/reminders/whatsapp/<int:reminder_id>/delete')
    def whatsapp_reminder_delete(reminder_id):
        db = get_db()
        with db:
            cursor = db.execute('DELETE FROM whatsapp_reminders WHERE id=?', (reminder_id,))
        if cursor.rowcount:
            flash('Jadwal WhatsApp dihapus.', 'success')
        else:
            abort(404)
        return redirect(url_for('index', page='reminder_whatsapp'), code=303)

    @app.post('/reminders/whatsapp/<int:reminder_id>/status')
    def whatsapp_reminder_status(reminder_id):
        status = request.form.get('status', '')
        status_labels = {'reported_sent': 'terkirim (dikonfirmasi manual)',
                         'reported_failed': 'tidak terkirim (dikonfirmasi manual)',
                         'pending': 'belum dikonfirmasi'}
        if api_enabled(app.config):
            abort(409, description='Status API diperbarui melalui webhook Meta.')
        if status not in status_labels:
            abort(400, description='Status pengiriman tidak valid.')
        db = get_db()
        with db:
            cursor = db.execute('''UPDATE whatsapp_reminders SET status=?, status_updated_at=?
                WHERE id=?''', (status, datetime.now(JAKARTA).isoformat(timespec='minutes'), reminder_id))
        if not cursor.rowcount:
            abort(404)
        flash(f'Status untuk penerima diperbarui: {status_labels[status]}.', 'success')
        return redirect(url_for('index', page='reminder_whatsapp'), code=303)

    @app.post('/reminders/whatsapp/<int:reminder_id>/send')
    def whatsapp_reminder_send(reminder_id):
        if not api_enabled(app.config):
            abort(503, description='WhatsApp Cloud API belum dikonfigurasi.')
        db = get_db()
        with db:
            row = db.execute('SELECT * FROM whatsapp_reminders WHERE id=?', (reminder_id,)).fetchone()
            if not row:
                abort(404)
            if row['status'] not in {'pending', 'failed', 'missed', 'reported_sent', 'reported_failed'}:
                if row['status'] == 'uncertain':
                    flash('Hasil pengiriman belum diketahui. Periksa status di Meta sebelum mencoba ulang.', 'error')
                else:
                    flash('Pesan ini sedang diproses atau sudah diterima Meta. Tunggu status dari webhook.', 'error')
                return redirect(url_for('index', page='reminder_whatsapp'), code=303)
            claimed = db.execute('''UPDATE whatsapp_reminders SET status='sending', status_updated_at=?
                WHERE id=? AND status=?''',
                                 (datetime.now(JAKARTA).isoformat(timespec='minutes'), reminder_id,
                                  row['status']))
            row = db.execute('SELECT * FROM whatsapp_reminders WHERE id=?', (reminder_id,)).fetchone()
        if not claimed.rowcount:
            flash('Pesan sedang diproses. Muat ulang halaman untuk melihat statusnya.', 'error')
            return redirect(url_for('index', page='reminder_whatsapp'), code=303)
        ok, detail = _deliver_claimed(db, row, app.config)
        if ok:
            flash('Pesan diterima WhatsApp Cloud API. Status terkirim akan diperbarui melalui webhook.', 'success')
        else:
            flash(f'Pengiriman gagal: {detail}', 'error')
        return redirect(url_for('index', page='reminder_whatsapp'), code=303)

    @app.route('/webhooks/whatsapp', methods=['GET', 'POST'])
    def whatsapp_webhook():
        if request.method == 'GET':
            verify_token = app.config.get('WHATSAPP_WEBHOOK_VERIFY_TOKEN')
            if (verify_token and request.args.get('hub.mode') == 'subscribe'
                    and hmac.compare_digest(request.args.get('hub.verify_token', ''), verify_token)):
                return Response(request.args.get('hub.challenge', ''), mimetype='text/plain')
            abort(403)

        secret = app.config.get('WHATSAPP_APP_SECRET')
        if not secret:
            abort(503, description='Verifikasi tanda tangan webhook belum dikonfigurasi.')
        signature = request.headers.get('X-Hub-Signature-256', '')
        digest = hmac.new(secret.encode(), request.get_data(cache=True), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(signature, 'sha256=' + digest):
            abort(403)
        payload = request.get_json(silent=True) or {}
        statuses = [status for entry in payload.get('entry', [])
                    for change in entry.get('changes', [])
                    for status in (change.get('value', {}).get('statuses') or [])]
        db = get_db()
        for item in statuses:
            provider_id, state = item.get('id'), item.get('status')
            if not provider_id or state not in {'sent', 'delivered', 'read', 'failed'}:
                continue
            timestamp = item.get('timestamp')
            try:
                updated_at = (datetime.fromtimestamp(int(timestamp), timezone.utc).astimezone(JAKARTA)
                              .isoformat(timespec='minutes')) if timestamp else datetime.now(JAKARTA).isoformat(timespec='minutes')
            except (TypeError, ValueError, OSError):
                updated_at = datetime.now(JAKARTA).isoformat(timespec='minutes')
            errors = item.get('errors') or []
            error_text = str(errors[0].get('title') or errors[0].get('message') or 'Pengiriman gagal')[:500] if errors else None
            current = db.execute('SELECT status FROM whatsapp_reminders WHERE provider_message_id=?',
                                 (provider_id,)).fetchall()
            for current_row in current:
                previous = current_row['status']
                if ((state == 'sent' and previous in {'delivered', 'read', 'failed'})
                        or (state == 'delivered' and previous == 'read')
                        or (state == 'failed' and previous in {'delivered', 'read'})):
                    continue
                with db:
                    db.execute('''UPDATE whatsapp_reminders SET status=?, status_updated_at=?, last_error=?
                        WHERE provider_message_id=?''', (state, updated_at, error_text, provider_id))
        return {'ok': True}

    _start_dispatcher(app)


def make_whatsapp_reminders(db, api_active=False):
    now = datetime.now(JAKARTA)
    rows = db.execute('''SELECT reminder.id, reminder.phone, reminder.scheduled_at,
        reminder.message, reminder.recipient_name, reminder.recurrence, reminder.repeat_until,
        reminder.status, reminder.status_updated_at, reminder.provider_message_id, reminder.last_error,
        reminder.batch_id,
        CASE WHEN reminder.batch_id='' THEN 1 ELSE (SELECT COUNT(DISTINCT batch.phone) FROM whatsapp_reminders AS batch
            WHERE batch.batch_id=reminder.batch_id) END AS recipients_in_batch
        FROM whatsapp_reminders AS reminder ORDER BY reminder.scheduled_at DESC, reminder.id DESC''').fetchall()
    reminders = []
    for row in rows:
        scheduled = datetime.fromisoformat(row['scheduled_at'])
        repeat_until = row['repeat_until']
        repeat_end = datetime.strptime(repeat_until, '%Y-%m-%d').date() if repeat_until else None
        status_updated = (datetime.fromisoformat(row['status_updated_at'])
                          if row['status_updated_at'] else None)
        recurrence_names = {'none': 'Sekali', 'daily': 'Setiap hari',
                            'weekly': 'Setiap minggu', 'monthly': 'Setiap bulan'}
        status_names = {
            'pending': 'Menunggu jadwal' if api_active else 'Belum dikonfirmasi',
            'sending': 'Sedang dikirim', 'sent': 'Diterima Meta', 'delivered': 'Terkirim',
            'read': 'Dibaca', 'failed': 'Gagal', 'missed': 'Jadwal terlewat',
            'uncertain': 'Hasil pengiriman belum diketahui',
            'reported_sent': 'Terkirim (manual)',
            'reported_failed': 'Tidak terkirim (manual)',
        }
        reminders.append({
            'id': row['id'],
            'recipient_name': row['recipient_name'] or 'Kontak tersimpan sebelumnya',
            'recipients_in_batch': row['recipients_in_batch'],
            'phone': row['phone'],
            'scheduled_at': row['scheduled_at'],
            'date': f'{scheduled.day:02d} {MONTHS_ID[scheduled.month - 1]} {scheduled.year}',
            'time': scheduled.strftime('%H:%M'),
            'due': scheduled <= now,
            'recurrence': recurrence_names.get(row['recurrence'], 'Sekali'),
            'status': row['status'],
            'status_label': status_names.get(row['status'], 'Belum dikonfirmasi'),
            'status_updated_at': row['status_updated_at'],
            'status_updated_label': (f'{status_updated.day:02d} {MONTHS_ID[status_updated.month - 1]} '
                                     f'{status_updated.year}, {status_updated:%H:%M} WIB') if status_updated else None,
            'repeat_until': (f'{repeat_end.day:02d} {MONTHS_ID[repeat_end.month - 1]} {repeat_end.year}'
                             if repeat_end else None),
            'message': row['message'],
            'last_error': row['last_error'],
            'whatsapp_url': 'https://wa.me/' + row['phone'] + '?' + urlencode({'text': row['message']}),
        })
    return reminders


def make_employee_phones(db):
    rows = db.execute('''SELECT id, values_json FROM company_directory_rows
        WHERE kind='karyawan' ORDER BY position, id''').fetchall()
    contacts = []
    for row in rows:
        data = json.loads(row['values_json'])
        name = data.get('nama', '').strip()
        phone = data.get('no_tlf', '').strip()
        if name and phone:
            try:
                formatted_phone = normalize_phone(phone)
            except ValueError:
                continue
            contacts.append({'id': row['id'], 'name': name, 'phone': phone,
                             'formatted_phone': '+' + formatted_phone})
    return contacts
