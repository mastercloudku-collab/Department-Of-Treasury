"""Storage measurements and explicit SQLite compaction without deleting records."""
import shutil
import sqlite3
import threading
import time
from contextlib import closing
from pathlib import Path

from flask import abort, flash, g, redirect, request, session, url_for
from database_backend import is_server_database

MIB = 1024 * 1024


def format_bytes(value):
    value = max(0, int(value))
    for unit in ('B', 'KiB', 'MiB', 'GiB', 'TiB'):
        if value < 1024 or unit == 'TiB':
            return f'{value:.1f} {unit}' if unit != 'B' else f'{value} B'
        value /= 1024


class StorageMonitor:
    def __init__(self, app):
        self.app = app
        self.server_database = is_server_database(app.config['DATABASE'])
        self.mariadb = self.server_database
        self.database = (Path(app.instance_path) / 'server-database-managed') if self.server_database else Path(app.config['DATABASE']).resolve()
        self.log_database = self.database if self.mariadb else self.database.with_suffix('.activity.sqlite3')
        self.lock = threading.Lock()
        self.cached = None
        self.sampled = 0
        app.extensions['storage_monitor'] = self
        app.jinja_env.filters['storage_bytes'] = format_bytes
        app.add_url_rule('/storage/status', 'storage_status', self.status)
        app.add_url_rule('/maintenance/storage/compact', 'maintenance_storage_compact', self.compact, methods=['POST'])

    @staticmethod
    def file_bytes(path):
        try:
            return path.stat().st_size
        except FileNotFoundError:
            return 0

    def database_bytes(self, path):
        return sum(self.file_bytes(Path(str(path) + suffix)) for suffix in ('', '-wal', '-shm', '-journal'))

    def tracked_bytes(self):
        return self.database_bytes(self.database) + self.database_bytes(self.log_database)

    def invalidate(self):
        with self.lock:
            self.cached = None

    def snapshot(self):
        if self.mariadb:
            return {'available': False}
        with self.lock:
            if self.cached is not None and time.monotonic() - self.sampled < 10:
                return dict(self.cached)
            disk = shutil.disk_usage(self.database.parent)
            percent = min(100, max(0, 100 * disk.used / disk.total)) if disk.total else 0
            state = 'critical' if percent >= 90 or disk.free < 64 * MIB else (
                'warning' if percent >= 80 or disk.free < 256 * MIB else 'healthy')
            data_bytes, log_bytes = self.database_bytes(self.database), self.database_bytes(self.log_database)
            self.cached = {'available': True, 'total_bytes': disk.total, 'used_bytes': disk.used, 'free_bytes': disk.free,
                           'percent': round(percent, 1), 'state': state, 'data_bytes': data_bytes,
                           'log_bytes': log_bytes, 'app_bytes': data_bytes + log_bytes,
                           'checked_at': int(time.time())}
            self.sampled = time.monotonic()
            return dict(self.cached)

    def view(self):
        try:
            return dict(self.snapshot(), last_cleanup=session.get('storage_cleanup'))
        except OSError:
            return {'available': False, 'last_cleanup': session.get('storage_cleanup')}

    def status(self):
        if request.args.get('refresh') == '1':
            self.invalidate()
        data = self.view()
        return data if data['available'] else ({'error': 'Kapasitas penyimpanan belum dapat diperiksa.'}, 503)

    def record_cleanup(self, before, kind):
        after = self.tracked_bytes()
        session['storage_cleanup'] = {'kind': kind, 'before_bytes': before, 'after_bytes': after,
                                      'freed_bytes': max(0, before - after), 'checked_at': int(time.time())}
        self.invalidate()

    def compact(self):
        if not g.access_admin:
            abort(403)
        if self.mariadb:
            flash('Perapian database dikelola oleh server dan tidak tersedia dari aplikasi.', 'error')
            return redirect(url_for('index', page='log_cache', _anchor='storage-management'), code=303)
        try:
            free = shutil.disk_usage(self.database.parent).free
            required = 2 * self.database_bytes(self.database) + 64 * MIB
            if free < required:
                flash('Perapian ditunda: ruang sementara tidak cukup. Kosongkan ruang disk atau tambah kapasitas terlebih dahulu.', 'error')
                return redirect(url_for('index', page='log_cache', _anchor='storage-management'), code=303)
            before = self.tracked_bytes()
            with closing(sqlite3.connect(self.database, timeout=1)) as db:
                if db.execute('PRAGMA wal_checkpoint(TRUNCATE)').fetchone()[0]:
                    flash('Database sedang dipakai. Coba rapikan kembali saat aktivitas lebih sepi.', 'error')
                    return redirect(url_for('index', page='log_cache', _anchor='storage-management'), code=303)
                db.execute('VACUUM')
                pending = db.execute('PRAGMA wal_checkpoint(TRUNCATE)').fetchone()[0]
            g.storage_cleanup_before = before
            g.storage_cleanup_kind = 'Perapian database'
            g.maintenance_action = 'Rapikan penyimpanan database'
            flash('Database berhasil dirapikan tanpa menghapus catatan. Lihat hasil pengurangan disk di bawah.' +
                  (' Sebagian ruang masih menunggu proses lain selesai.' if pending else ''), 'success')
        except (sqlite3.Error, OSError):
            flash('Penyimpanan belum dapat dirapikan. Pastikan disk tersedia dan coba kembali saat aktivitas lebih sepi.', 'error')
        return redirect(url_for('index', page='log_cache', _anchor='storage-management'), code=303)
