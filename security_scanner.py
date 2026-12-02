"""Safe, read-only ClamAV scanning for the application directory."""
from __future__ import annotations

import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from flask import abort, flash, g, redirect, request, url_for

from database_backend import connect as connect_database, is_server_database

WIB = timezone(timedelta(hours=7))
SCAN_TIMEOUT_SECONDS = 60 * 60
MAX_FINDINGS = 200


def now_utc():
    return datetime.now(timezone.utc).replace(microsecond=0)


def db_time(value):
    return value.astimezone(timezone.utc).strftime('%Y-%m-%d %H:%M:%S')


def init_security_scan_tables(db):
    db.execute('''CREATE TABLE IF NOT EXISTS security_scan_state (
        id INTEGER PRIMARY KEY,
        enabled INTEGER NOT NULL,
        frequency VARCHAR(16) NOT NULL,
        next_scan_at VARCHAR(32) NOT NULL,
        status VARCHAR(16) NOT NULL,
        requested_by VARCHAR(100) NOT NULL,
        requested_at VARCHAR(32) NOT NULL,
        started_at VARCHAR(32) NOT NULL,
        finished_at VARCHAR(32) NOT NULL,
        files_scanned INTEGER NOT NULL,
        detections_json MEDIUMTEXT NOT NULL,
        detection_count INTEGER NOT NULL,
        error_text VARCHAR(1200) NOT NULL,
        scanner_version VARCHAR(200) NOT NULL
    )''')
    db.execute('''INSERT OR IGNORE INTO security_scan_state
        (id,enabled,frequency,next_scan_at,status,requested_by,requested_at,started_at,finished_at,
         files_scanned,detections_json,detection_count,error_text,scanner_version)
        VALUES (1,0,'daily','', 'idle','','','','',0,'[]',0,'','')''')


def scanner_binary():
    configured = os.environ.get('BUKU_CLAMSCAN_PATH', '').strip()
    return configured if configured else shutil.which('clamscan')


def scanner_info():
    binary = scanner_binary()
    if not binary:
        return {'available': False, 'version': '',
                'message': 'ClamAV clamscan belum tersedia pada server.'}
    try:
        result = subprocess.run([binary, '--version'], capture_output=True, text=True,
                                timeout=5, check=False, shell=False)
    except (OSError, subprocess.SubprocessError):
        return {'available': False, 'version': '',
                'message': 'ClamAV tidak dapat dijalankan. Periksa instalasi dan hak akses.'}
    version = (result.stdout or result.stderr).strip()[:200]
    if result.returncode != 0:
        return {'available': False, 'version': version,
                'message': 'Perintah ClamAV gagal dijalankan.'}
    return {'available': True, 'version': version, 'message': 'ClamAV siap digunakan.'}


def next_scheduled_at(frequency, current=None):
    current = (current or now_utc()).astimezone(WIB)
    if frequency == 'weekly':
        days = (6 - current.weekday()) % 7
        scheduled = current.replace(hour=2, minute=0, second=0, microsecond=0) + timedelta(days=days)
        if scheduled <= current:
            scheduled += timedelta(days=7)
    else:
        scheduled = current.replace(hour=2, minute=0, second=0, microsecond=0)
        if scheduled <= current:
            scheduled += timedelta(days=1)
    return db_time(scheduled)


def _display_time(value):
    if not value:
        return '—'
    try:
        parsed = datetime.strptime(value, '%Y-%m-%d %H:%M:%S').replace(tzinfo=timezone.utc)
        return parsed.astimezone(WIB).strftime('%d-%m-%Y %H:%M WIB')
    except (TypeError, ValueError):
        return '—'


def make_security_scan_view(db, root):
    row = db.execute('SELECT * FROM security_scan_state WHERE id=1').fetchone()
    state = dict(row) if row else {}
    try:
        findings = json.loads(state.get('detections_json') or '[]')
    except (ValueError, TypeError):
        findings = []
    engine = scanner_info()
    status_names = {'idle': 'Belum pernah dipindai', 'queued': 'Menunggu pemindaian',
                    'running': 'Pemindaian berlangsung', 'clean': 'Tidak ada deteksi',
                    'infected': 'Ancaman terdeteksi', 'error': 'Pemindaian gagal'}
    return {
        'engine': engine,
        'status': state.get('status', 'idle'),
        'status_label': status_names.get(state.get('status'), 'Status tidak diketahui'),
        'enabled': bool(state.get('enabled')),
        'frequency': state.get('frequency', 'daily'),
        'next_scan': _display_time(state.get('next_scan_at')),
        'started_at': _display_time(state.get('started_at')),
        'finished_at': _display_time(state.get('finished_at')),
        'files_scanned': state.get('files_scanned', 0),
        'findings': findings[:MAX_FINDINGS],
        'detection_count': state.get('detection_count', 0),
        'error': state.get('error_text', ''),
        'scanner_version': state.get('scanner_version') or engine['version'],
    }


def _resolve_run_mode(db, mode):
    row = db.execute('SELECT * FROM security_scan_state WHERE id=1').fetchone()
    if not row or row['status'] == 'running':
        return None
    current = db_time(now_utc())
    is_manual = row['status'] == 'queued'
    is_due = bool(row['enabled']) and row['next_scan_at'] and row['next_scan_at'] <= current
    if mode == 'requested' and not is_manual:
        return None
    if mode == 'due' and not (is_manual or is_due):
        return None
    frequency = row['frequency'] if row['frequency'] in ('daily', 'weekly') else 'daily'
    next_time = row['next_scan_at']
    if is_due and not is_manual:
        next_time = next_scheduled_at(frequency)
    update = db.execute('''UPDATE security_scan_state SET status='running',started_at=?,finished_at='',
        files_scanned=0,detections_json='[]',detection_count=0,error_text='',scanner_version='',
        next_scan_at=? WHERE id=1 AND status=?''',
        (current, next_time, row['status']))
    db.commit()
    return {'claimed': update.rowcount == 1, 'requested_by': row['requested_by']}


def _file_count(root):
    ignored = {'.git', '.venv', 'venv', '__pycache__', 'deploy-package', '.test-artifacts', '.test-tmp'}
    count = 0
    for folder, dirs, files in os.walk(root):
        dirs[:] = [name for name in dirs if name not in ignored]
        count += len(files)
    return count


def perform_scan(db, root):
    binary = scanner_binary()
    if not binary:
        info = 'ClamAV clamscan belum tersedia; minta penyedia hosting memasangnya atau atur BUKU_CLAMSCAN_PATH.'
        db.execute("UPDATE security_scan_state SET status='error',finished_at=?,error_text=? WHERE id=1",
                   (db_time(now_utc()), info))
        db.commit()
        return False
    base = Path(root).resolve()
    exclusions = [r'^' + re.escape(str(base / directory)) + r'(?:[/\\].*)?$'
                  for directory in ('.git', '.venv', 'venv', '__pycache__', 'deploy-package',
                                    '.test-artifacts', '.test-tmp')]
    command = [binary, '--recursive', '--infected', '--max-filesize=50M', '--max-scansize=250M',
               '--max-files=20000']
    for exclusion in exclusions:
        command.append('--exclude-dir=' + exclusion)
    command.append(str(base))
    count = _file_count(base)
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=SCAN_TIMEOUT_SECONDS,
                                check=False, shell=False)
    except subprocess.TimeoutExpired:
        db.execute("UPDATE security_scan_state SET status='error',finished_at=?,files_scanned=?,error_text=? WHERE id=1",
                   (db_time(now_utc()), count, 'Pemindaian melewati batas waktu 60 menit dan dihentikan.'))
        db.commit()
        return False
    except OSError as exc:
        db.execute("UPDATE security_scan_state SET status='error',finished_at=?,error_text=? WHERE id=1",
                   (db_time(now_utc()), str(exc)[:1200]))
        db.commit()
        return False
    output = (result.stdout or '') + '\n' + (result.stderr or '')
    detections = []
    for line in output.splitlines():
        if line.rstrip().endswith(' FOUND'):
            file_name, signature = line.rsplit(': ', 1)
            try:
                display_path = str(Path(file_name).resolve().relative_to(base))
            except (ValueError, OSError):
                display_path = Path(file_name).name
            detections.append({'path': display_path, 'signature': signature[:-6]})
    if result.returncode not in (0, 1):
        message = '\n'.join(output.splitlines()[-8:]).strip() or 'ClamAV mengembalikan status gagal.'
        db.execute("UPDATE security_scan_state SET status='error',finished_at=?,files_scanned=?,error_text=? WHERE id=1",
                   (db_time(now_utc()), count, message[:1200]))
        db.commit()
        return False
    version = scanner_info()['version']
    db.execute('''UPDATE security_scan_state SET status=?,finished_at=?,files_scanned=?,detections_json=?,
        detection_count=?,error_text='',scanner_version=? WHERE id=1''',
        ('infected' if detections else 'clean', db_time(now_utc()), count,
         json.dumps(detections[:MAX_FINDINGS], ensure_ascii=False), len(detections), version))
    db.commit()
    return True


def _worker_config_path(root):
    return Path(root) / 'instance' / 'security-scan.json'


def write_worker_config(database, root):
    path = _worker_config_path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps({'database': database, 'root': str(Path(root).resolve()),
                          'clamscan': os.environ.get('BUKU_CLAMSCAN_PATH', '')})
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, 'w', encoding='utf-8') as handle:
        handle.write(payload)
    try:
        path.chmod(0o600)
    except OSError:
        pass
    return path


def _is_admin():
    if not getattr(g, 'access_admin', False):
        abort(403)


def register_security_scanner(app, get_db, project_root):
    @app.post('/security-scan/manual')
    def security_scan_manual():
        _is_admin()
        info = scanner_info()
        if not info['available']:
            flash(info['message'] + ' Hubungi penyedia hosting sebelum menjalankan scan.', 'error')
            return redirect(url_for('index', page='keamanan_aplikasi'), code=303)
        db = get_db()
        row = db.execute('SELECT status FROM security_scan_state WHERE id=1').fetchone()
        if row and row['status'] in ('queued', 'running'):
            flash('Pemindaian sudah menunggu atau sedang berjalan.', 'error')
            return redirect(url_for('index', page='keamanan_aplikasi'), code=303)
        username = g.user['username'] if getattr(g, 'user', None) is not None else 'administrator'
        db.execute('''UPDATE security_scan_state SET status='queued',requested_by=?,requested_at=?,
            error_text='',detections_json='[]',detection_count=0 WHERE id=1''',
            (username[:100], db_time(now_utc())))
        db.commit()
        script = Path(project_root) / 'scripts' / 'security_scan.py'
        try:
            flags = getattr(subprocess, 'CREATE_NO_WINDOW', 0) if os.name == 'nt' else 0
            subprocess.Popen([sys.executable, str(script), '--run-requested'], cwd=str(project_root),
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, close_fds=True, creationflags=flags)
        except OSError as exc:
            db.execute("UPDATE security_scan_state SET status='error',finished_at=?,error_text=? WHERE id=1",
                       (db_time(now_utc()), ('Worker tidak dapat dimulai: ' + str(exc))[:1200]))
            db.commit()
            flash('Worker pemindaian tidak dapat dimulai.', 'error')
            return redirect(url_for('index', page='keamanan_aplikasi'), code=303)
        flash('Pemindaian aplikasi dimulai di latar belakang. Halaman ini akan menampilkan hasil setelah selesai.', 'success')
        return redirect(url_for('index', page='keamanan_aplikasi'), code=303)

    @app.post('/security-scan/schedule')
    def security_scan_schedule():
        _is_admin()
        enabled = request.form.get('enabled') == '1'
        frequency = request.form.get('frequency', 'daily')
        if frequency not in ('daily', 'weekly'):
            abort(400)
        if enabled and not scanner_info()['available']:
            flash('Jadwal belum diaktifkan karena ClamAV tidak tersedia pada server.', 'error')
            return redirect(url_for('index', page='keamanan_aplikasi'), code=303)
        next_time = next_scheduled_at(frequency) if enabled else ''
        get_db().execute('UPDATE security_scan_state SET enabled=?,frequency=?,next_scan_at=? WHERE id=1',
                         (int(enabled), frequency, next_time))
        get_db().commit()
        flash('Jadwal pemindaian diperbarui. Pastikan cron worker cPanel aktif setiap 5 menit.' if enabled
              else 'Pemindaian otomatis terjadwal dinonaktifkan.', 'success')
        return redirect(url_for('index', page='keamanan_aplikasi'), code=303)


def cli_run(mode, config_path=None):
    root_dir = Path(__file__).resolve().parent
    path = Path(config_path) if config_path else _worker_config_path(root_dir)
    if not path.is_file():
        print('Konfigurasi pemindai tidak ditemukan; jalankan aplikasi web setidaknya sekali.')
        return 2
    try:
        config = json.loads(path.read_text(encoding='utf-8'))
        root = Path(config['root']).resolve()
        database = config['database']
        if config.get('clamscan') and not os.environ.get('BUKU_CLAMSCAN_PATH'):
            os.environ['BUKU_CLAMSCAN_PATH'] = config['clamscan']
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print('Konfigurasi pemindai tidak valid: ' + str(exc))
        return 2
    db = connect_database(database)
    try:
        if not is_server_database(database):
            db.row_factory = sqlite3.Row
        init_security_scan_tables(db)
        db.commit()
        claim = _resolve_run_mode(db, mode)
        if not claim or not claim['claimed']:
            return 0
        print('Memindai file aplikasi dengan ClamAV...')
        return 0 if perform_scan(db, root) else 1
    finally:
        db.close()
