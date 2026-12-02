"""Bounded activity history and explicit, non-destructive cache maintenance."""
import sqlite3
import time
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path

from flask import abort, flash, g, redirect, request, session, url_for
from database_backend import connect as connect_database, is_server_database

from billing_documents import sig_logo
from document_branding import logo_drawing, logo_image
from kpi_monthly import source_cache_entries

LOG_LIMIT = 1000
LOG_DAYS = 30
LOG_PAGE_SIZE = 100
WIB = timezone(timedelta(hours=7))
EVENT_LABELS = {
    'open': 'Buka halaman / fitur',
    'action': 'Jalankan tindakan',
    'login': 'Berhasil masuk',
    'login_failed': 'Masuk gagal',
    'device_pending': 'Menunggu verifikasi perangkat',
    'device_failed': 'Verifikasi perangkat gagal',
    'device_login': 'Masuk dengan verifikasi perangkat',
    'device_recovery': 'Masuk dengan kode pemulihan',
    'device_registered': 'Daftar perangkat',
    'logout': 'Keluar',
}
ACCESS_EVENTS = tuple(event for event in EVENT_LABELS if event not in ('open', 'action'))


class LogCache:
    def __init__(self, app, pages):
        self.app, self.pages = app, pages
        # A separate database keeps log writes and cleanup away from business data.
        self.database = app.config['DATABASE']
        self.path = (self.database if is_server_database(self.database) else
                     Path(self.database).with_suffix('.activity.sqlite3'))
        with closing(self.connect()) as db:
            if not is_server_database(self.database):
                db.execute('PRAGMA auto_vacuum=FULL')
            db.execute('''CREATE TABLE IF NOT EXISTS activity_log (
                id INTEGER PRIMARY KEY, occurred INTEGER NOT NULL,
                actor TEXT NOT NULL, method TEXT NOT NULL, target TEXT NOT NULL,
                status INTEGER NOT NULL, duration_ms INTEGER NOT NULL,
                actor_key VARCHAR(80) NOT NULL DEFAULT '', event VARCHAR(32) NOT NULL DEFAULT '')''')
            columns = {row[1] for row in db.execute('PRAGMA table_info(activity_log)')}
            if 'actor_key' not in columns:
                db.execute("ALTER TABLE activity_log ADD COLUMN actor_key VARCHAR(80) NOT NULL DEFAULT ''")
            if 'event' not in columns:
                db.execute("ALTER TABLE activity_log ADD COLUMN event VARCHAR(32) NOT NULL DEFAULT ''")
            db.execute('CREATE INDEX IF NOT EXISTS activity_log_time ON activity_log(occurred)')
            self.prune(db)
            db.commit()

        app.before_request(self.start_request)
        app.after_request(self.record_response)
        app.add_url_rule('/maintenance/cache/clear', 'maintenance_cache_clear',
                         self.clear_cache, methods=['POST'])
        app.add_url_rule('/maintenance/logs/clear', 'maintenance_logs_clear',
                         self.clear_logs, methods=['POST'])

    def connect(self):
        db = connect_database(self.path, timeout=1)
        if not is_server_database(self.database):
            db.row_factory = sqlite3.Row
        return db

    @staticmethod
    def prune(db):
        db.execute('DELETE FROM activity_log WHERE occurred < ?',
                   (int(time.time()) - LOG_DAYS * 86400,))
        cutoff = db.execute('SELECT id FROM activity_log ORDER BY id DESC LIMIT 1 OFFSET ?',
                            (LOG_LIMIT,)).fetchone()
        if cutoff is not None:
            db.execute('DELETE FROM activity_log WHERE id <= ?', (cutoff[0],))

    @staticmethod
    def start_request():
        g.activity_started = time.perf_counter()

    def record_response(self, response):
        endpoint = request.endpoint
        if endpoint in ('static', 'login_visual', 'login_custom_slide', 'health', 'dev_revision',
                        'connection_ping', 'connection_download', 'storage_status', 'email_reminder_status'):
            return response
        if endpoint == 'index' and request.args.get('page') == 'log_cache' and response.status_code < 400:
            return response
        # Record only route names and recognized page titles, never payloads,
        # query strings, passwords, tokens, or uploaded document contents.
        target = getattr(g, 'maintenance_action', None)
        if not target:
            target = self.pages.get(request.args.get('page', 'dashboard'), 'Halaman') if endpoint == 'index' else (
                str(request.url_rule) if request.url_rule else 'Alamat tidak dikenal')
        actor_key, actor = getattr(g, 'activity_actor', ('guest', 'Tamu'))
        user = getattr(g, 'user', None)
        if user is not None and not hasattr(g, 'activity_actor'):
            actor_key, actor = f"{session.get('auth_source', 'owner')}:{user['id']}", user['username']
        event = getattr(g, 'activity_event', 'open' if request.method in ('GET', 'HEAD') else 'action')
        elapsed = round((time.perf_counter() - getattr(g, 'activity_started', time.perf_counter())) * 1000)
        try:
            with closing(self.connect()) as db:
                with db:
                    db.execute('''INSERT INTO activity_log
                        (occurred,actor,method,target,status,duration_ms,actor_key,event) VALUES (?,?,?,?,?,?,?,?)''',
                               (int(time.time()), actor[:100], request.method[:12], target[:180],
                                response.status_code, max(0, elapsed), actor_key, event))
                    self.prune(db)
        except sqlite3.Error:
            # An unavailable log must not prevent saving or reading business data.
            self.app.logger.warning('Activity log storage is unavailable.')
        if hasattr(g, 'storage_cleanup_before'):
            try:
                self.app.extensions['storage_monitor'].record_cleanup(g.storage_cleanup_before, g.storage_cleanup_kind)
            except OSError:
                self.app.logger.warning('Storage cleanup measurement is unavailable.')
        return response

    def cache_rows(self, clear=False):
        rows = [{'name': 'Perhitungan KPI', 'entries': source_cache_entries(clear)}]
        for name, function in (('Logo PDF', sig_logo), ('Gambar kop surat', logo_image),
                               ('Gambar dokumen', logo_drawing)):
            rows.append({'name': name, 'entries': function.cache_info().currsize})
            if clear:
                function.cache_clear()
        cache = self.app.jinja_env.cache
        rows.append({'name': 'Template halaman', 'entries': len(cache) if cache is not None else 0})
        if clear and cache is not None:
            cache.clear()
        return rows

    def view(self, mode='all', account='', page=1):
        mode = mode if mode in ('all', 'errors', 'access') else 'all'
        conditions, values = [], []
        if mode == 'errors':
            conditions.append("(status >= 400 OR event IN ('login_failed', 'device_failed'))")
        elif mode == 'access':
            conditions.append(f"event IN ({','.join('?' for _ in ACCESS_EVENTS)})")
            values.extend(ACCESS_EVENTS)
        with closing(self.connect()) as db:
            with db:
                self.prune(db)
            total = db.execute('SELECT COUNT(*) FROM activity_log').fetchone()[0]
            failures = db.execute("""SELECT COUNT(*) FROM activity_log
                WHERE status >= 400 OR event IN ('login_failed', 'device_failed')""").fetchone()[0]
            accounts = {}
            for row in db.execute('SELECT actor_key, actor FROM activity_log ORDER BY id DESC'):
                key = row['actor_key'] or ('guest' if row['actor'] == 'Tamu' else f"legacy:{row['actor']}")
                accounts.setdefault(key, row['actor'])
            if account not in accounts:
                account = ''
            if account == 'guest':
                conditions.append("(actor_key = 'guest' OR (actor_key = '' AND actor = 'Tamu'))")
            elif account.startswith('legacy:'):
                conditions.append("actor_key = '' AND actor = ?")
                values.append(account.removeprefix('legacy:'))
            elif account:
                conditions.append('actor_key = ?')
                values.append(account)
            where = ' WHERE ' + ' AND '.join(conditions) if conditions else ''
            matched = db.execute('SELECT COUNT(*) FROM activity_log' + where, values).fetchone()[0]
            pages = max(1, (matched + LOG_PAGE_SIZE - 1) // LOG_PAGE_SIZE)
            page = min(max(1, page), pages)
            rows = db.execute('SELECT * FROM activity_log' + where + ' ORDER BY id DESC LIMIT ? OFFSET ?',
                              (*values, LOG_PAGE_SIZE, (page - 1) * LOG_PAGE_SIZE)).fetchall()
            if getattr(db, 'is_postgres', False):
                log_bytes = db.execute("SELECT pg_total_relation_size('activity_log')").fetchone()[0]
            elif is_server_database(self.database):
                size = db.execute("SELECT COALESCE(data_length,0) + COALESCE(index_length,0) "
                                  "FROM information_schema.tables WHERE table_schema=DATABASE() "
                                  "AND table_name='activity_log'").fetchone()
                log_bytes = size[0] if size else 0
            else:
                log_bytes = self.path.stat().st_size
        records = [dict(row, timestamp=datetime.fromtimestamp(row['occurred'], WIB).strftime('%d/%m/%Y %H:%M:%S'),
                        event_label=EVENT_LABELS.get(row['event'], 'Aktivitas'),
                        problem=row['status'] >= 400 or row['event'] in ('login_failed', 'device_failed'))
                   for row in rows]
        caches = self.cache_rows()
        return {'records': records, 'total': total, 'failures': failures, 'mode': mode, 'account': account,
                'accounts': sorted(accounts.items(), key=lambda entry: (entry[1].casefold(), entry[0])),
                'page': page, 'pages': pages, 'matched': matched,
                'caches': caches, 'cache_entries': sum(row['entries'] for row in caches),
                'log_kb': round(int(log_bytes) / 1024, 1),
                'separate_database': not is_server_database(self.database),
                'limit': LOG_LIMIT, 'days': LOG_DAYS}

    def clear_cache(self):
        if not g.access_admin:
            abort(403)
        rows = self.cache_rows(clear=True)
        g.maintenance_action = 'Bersihkan cache aplikasi: ' + str(sum(row['entries'] for row in rows)) + ' entri'
        flash('Cache aplikasi berhasil dibersihkan. Cache akan dibuat kembali saat diperlukan. '
              'Permintaan pembersihan cache browser juga dikirim untuk browser yang mendukungnya pada HTTPS/localhost.', 'success')
        response = redirect(url_for('index', page='log_cache'), code=303)
        # Do not clear cookies or storage: sessions, preferences and drafts stay intact.
        response.headers['Clear-Site-Data'] = '"cache"'
        return response

    def clear_logs(self):
        if not g.access_admin:
            abort(403)
        before = self.app.extensions['storage_monitor'].tracked_bytes()
        with closing(self.connect()) as db:
            with db:
                db.execute('DELETE FROM activity_log')
        g.maintenance_action = 'Hapus riwayat log'
        g.storage_cleanup_before = before
        g.storage_cleanup_kind = 'Penghapusan log'
        flash('Riwayat log dihapus. Pencatatan aktivitas baru tetap berjalan.', 'success')
        return redirect(url_for('index', page='log_cache'), code=303)
