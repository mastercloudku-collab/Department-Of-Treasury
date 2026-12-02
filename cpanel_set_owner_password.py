"""Set a chosen owner password from a one-time private input file on cPanel."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
password_file = ROOT / 'cpanel_new_password.txt'
config_file = ROOT / 'instance' / 'security-scan.json'

if not password_file.is_file():
    raise SystemExit('Buat cpanel_new_password.txt di application root dan isi dengan kata sandi baru, lalu jalankan skrip ini lagi.')
try:
    password = password_file.read_text(encoding='utf-8').rstrip('\r\n')
finally:
    try:
        password_file.unlink()
    except OSError:
        pass

if not 12 <= len(password) <= 128:
    raise SystemExit('Kata sandi harus 12–128 karakter. File input sudah dihapus; buat ulang untuk mencoba lagi.')
if not config_file.is_file():
    raise SystemExit('Konfigurasi database aplikasi belum tersedia di instance/security-scan.json. Buka/restart aplikasi, lalu coba lagi.')
try:
    database = json.loads(config_file.read_text(encoding='utf-8'))['database']
except (OSError, ValueError, KeyError):
    raise SystemExit('Konfigurasi database aplikasi tidak dapat dibaca.') from None

from database_backend import connect
from werkzeug.security import generate_password_hash

db = connect(database, timeout=15)
try:
    owner = db.execute('SELECT id, username FROM users WHERE id=1').fetchone()
    if owner is None:
        raise SystemExit('Akun pemilik tidak ditemukan pada database yang dikonfigurasi.')
    with db:
        db.execute('UPDATE users SET password_hash=? WHERE id=1', (generate_password_hash(password),))
        db.execute('DELETE FROM login_attempts')
    print(f'Kata sandi akun {owner["username"]} berhasil diganti dengan kata sandi pilihan Anda.')
    print('File input cpanel_new_password.txt sudah dihapus. Silakan masuk menggunakan kata sandi baru.')
finally:
    db.close()
