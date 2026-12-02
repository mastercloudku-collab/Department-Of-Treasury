"""Watch source changes, test, restart Waitress, and reload the local browser."""
import argparse
import json
import os
import secrets
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
import webbrowser
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
INSTANCE = ROOT / 'instance'
STOP = INSTANCE / '.dev-stop'
STATE = INSTANCE / 'dev-watch.json'
SUFFIXES = {'.py', '.html', '.css', '.js'}


def log(message):
    print(f'[{datetime.now():%H:%M:%S}] {message}', flush=True)


def snapshot():
    files = list(ROOT.glob('*.py')) + [ROOT / name for name in ('requirements.txt', 'requirements-dev.txt')]
    for folder in ('templates', 'static', 'tests', 'scripts'):
        files.extend(path for path in (ROOT / folder).rglob('*')
                     if path.is_file() and (folder == 'static' or path.suffix in SUFFIXES))
    result = {}
    for path in files:
        try:
            stat = path.stat()
            result[str(path.relative_to(ROOT))] = (stat.st_mtime_ns, stat.st_size)
        except FileNotFoundError:
            pass
    return result


def local_environment():
    # Development always uses this checkout's local database, never a hosted one.
    environment = {key: value for key, value in os.environ.items() if not key.startswith('BUKU_')}
    environment.update(BUKU_ENV='local', BUKU_PROXY_HOPS='0', PYTHONUNBUFFERED='1', PYTHONIOENCODING='utf-8')
    return environment


def run_checks(browser_tests):
    commands = [([sys.executable, 'scripts/check_assets.py'], 'pemeriksaan gambar/aset'),
                ([sys.executable, '-m', 'unittest', 'discover', '-s', 'tests', '-v'], 'tes server')]
    if browser_tests:
        commands.append(([sys.executable, 'tests/browser_tooltips.py'], 'tes tooltip dan bantuan penggunaan'))
        commands.append(([sys.executable, 'tests/browser_logout.py'], 'tes menu dan konfirmasi keluar'))
        commands.append(([sys.executable, 'tests/browser_login.py'], 'tes gambar dan transisi login'))
        commands.append(([sys.executable, 'tests/browser_smoke.py'], 'tes browser'))
    commands.append(([sys.executable, 'scripts/package_deploy.py'], 'pembuatan kedua ZIP deployment'))
    for command, label in commands:
        log('Menjalankan ' + label)
        result = subprocess.run(command, cwd=ROOT, env=local_environment(),
                                stdout=sys.stdout, stderr=sys.stderr,
                                creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)
        if result.returncode:
            log('PEMERIKSAAN GAGAL: ' + label + '. ZIP baru dan pratinjau belum siap; perbaiki file lalu simpan ulang.')
            return False
    log('Semua pemeriksaan lulus. Kedua ZIP deployment sudah diperbarui dan diverifikasi.')
    return True


@contextmanager
def watcher_lock():
    INSTANCE.mkdir(exist_ok=True)
    handle = (INSTANCE / '.dev-watch.lock').open('a+b')
    if handle.tell() == 0:
        handle.write(b'1')
        handle.flush()
    handle.seek(0)
    try:
        if os.name == 'nt':
            import msvcrt
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        handle.close()
        raise RuntimeError('Mode otomatis sudah berjalan. Gunakan python dev.py --stop terlebih dahulu.') from None
    try:
        yield
    finally:
        handle.seek(0)
        if os.name == 'nt':
            msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        handle.close()


def stop_server(process):
    if process is not None and process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=5)


def start_server(port):
    environment = local_environment()
    environment.update(HOST='127.0.0.1', PORT=str(port), BUKU_LIVE_RELOAD='1',
                       BUKU_DEV_REVISION=secrets.token_hex(8), BUKU_DATABASE=str(INSTANCE / 'buku.sqlite3'))
    process = subprocess.Popen([sys.executable, 'app.py'], cwd=ROOT, env=environment,
                               stdout=sys.stdout, stderr=sys.stderr,
                               creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)
    for _ in range(100):
        if process.poll() is not None:
            raise RuntimeError('Server gagal dimulai. Periksa keluaran di atas.')
        try:
            with urllib.request.urlopen(f'http://127.0.0.1:{port}/healthz', timeout=1) as response:
                if response.status == 200:
                    return process
        except (urllib.error.URLError, TimeoutError):
            pass
        time.sleep(0.1)
    stop_server(process)
    raise RuntimeError('Server tidak merespons dalam waktu yang ditentukan.')


def watch(args):
    url = f'http://127.0.0.1:{args.port}'
    with socket.socket() as probe:
        try:
            probe.bind(('127.0.0.1', args.port))
        except OSError:
            raise RuntimeError(f'Port {args.port} sedang dipakai. Gunakan --port dengan nomor lain.') from None
    with watcher_lock():
        STOP.unlink(missing_ok=True)
        STATE.write_text(json.dumps({'pid': os.getpid(), 'port': args.port, 'url': url}), encoding='utf-8')
        process, seen, opened = None, None, False
        log('Mode otomatis aktif. Perubahan kode/gambar/aset akan diperiksa, diuji, lalu memperbarui kedua ZIP.')
        try:
            while not STOP.exists():
                current = snapshot()
                if current != seen:
                    # Wait for a complete save and batch edits into one test run.
                    time.sleep(0.7)
                    current = snapshot()
                    if seen is not None:
                        changed = sorted(name for name in current.keys() | seen.keys() if current.get(name) != seen.get(name))
                        log('Perubahan: ' + ', '.join(changed))
                    passed = run_checks(not args.no_browser_tests)
                    if STOP.exists():
                        break
                    if snapshot() != current:
                        log('Ada perubahan saat tes berjalan; menguji versi terbaru.')
                        continue
                    seen = current
                    if passed:
                        stop_server(process)
                        process = start_server(args.port)
                        log('Pratinjau siap: ' + url)
                        if not opened and not args.no_browser:
                            opened = True
                            if not webbrowser.open(url, new=0):
                                log('Browser tidak dapat dibuka otomatis. Buka URL pratinjau di atas.')
                if process is not None and process.poll() is not None:
                    raise RuntimeError('Server berhenti. Mulai ulang dev.py setelah memperbaiki kesalahan.')
                time.sleep(0.5)
        finally:
            stop_server(process)
            STATE.unlink(missing_ok=True)
            STOP.unlink(missing_ok=True)
            log('Mode otomatis dan server pratinjau dihentikan.')


def main():
    parser = argparse.ArgumentParser(description='Tes otomatis + pratinjau Buku setelah file disimpan')
    parser.add_argument('--port', type=int, default=5000)
    parser.add_argument('--no-browser', action='store_true', help='Jangan buka browser pertama kali')
    parser.add_argument('--no-browser-tests', action='store_true', help='Hanya tes server, tanpa Playwright')
    parser.add_argument('--stop', action='store_true', help='Hentikan watcher dan server dari terminal lain')
    args = parser.parse_args()
    if args.stop:
        if not STATE.exists():
            log('Tidak ada mode otomatis yang tercatat sedang berjalan.')
            return
        STOP.touch()
        log('Permintaan berhenti dikirim; menunggu tes aktif selesai sebelum server dihentikan.')
        return
    if not 1 <= args.port <= 65535:
        parser.error('Port harus antara 1 dan 65535.')
    try:
        watch(args)
    except KeyboardInterrupt:
        pass
    except RuntimeError as error:
        log(str(error))
        sys.exit(1)


if __name__ == '__main__':
    main()
