"""Reset the cPanel owner password when no interactive Terminal is available."""
import json
import secrets
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

config_path = ROOT / 'instance' / 'security-scan.json'
if not config_path.is_file():
    raise SystemExit(
        'Konfigurasi database privat belum ditemukan. Jalankan aplikasi sekali melalui Passenger, '
        'lalu coba lagi; jika masih gagal, minta hosting mengaktifkan Terminal atau menjalankan reset dari virtualenv.'
    )
try:
    database = json.loads(config_path.read_text(encoding='utf-8'))['database']
except (OSError, ValueError, KeyError) as exc:
    raise SystemExit(f'Konfigurasi database tidak dapat dibaca ({type(exc).__name__}).') from None

from database_backend import connect
from werkzeug.security import generate_password_hash

temporary_password = secrets.token_urlsafe(18)
db = connect(database, timeout=15)
try:
    owner = db.execute('SELECT id, username FROM users WHERE id=1').fetchone()
    if owner is None:
        raise SystemExit('Akun pemilik tidak ditemukan pada database yang dikonfigurasi.')
    with db:
        db.execute('UPDATE users SET password_hash=? WHERE id=1',
                   (generate_password_hash(temporary_password),))
        db.execute('DELETE FROM login_attempts')
    print('Reset berhasil. Gunakan kata sandi sementara di bawah untuk masuk:')
    print(temporary_password)
    print(f'Nama pengguna: {owner["username"]}')
    print('Simpan sementara dengan aman, masuk, lalu segera ganti kata sandi.')
finally:
    db.close()
