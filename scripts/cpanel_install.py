"""Install the cPanel runtime requirements from cPanel's Execute Python Script."""
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
REQUIREMENTS = ROOT / 'requirements-cpanel.txt'

print(f'Application root: {ROOT}', flush=True)
print(f'Python interpreter: {sys.executable}', flush=True)
if not REQUIREMENTS.is_file():
    raise SystemExit(f'File requirements-cpanel.txt tidak ditemukan: {REQUIREMENTS}')

result = subprocess.run(
    [sys.executable, '-m', 'pip', 'install', '-r', str(REQUIREMENTS)],
    cwd=ROOT,
    check=False,
)
if result.returncode:
    raise SystemExit(result.returncode)

print('\nInstalasi dependensi cPanel selesai.', flush=True)
print('Berikutnya: klik Restart pada Setup Python App, lalu periksa /healthz.', flush=True)
