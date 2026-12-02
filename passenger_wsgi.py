"""cPanel / CloudLinux Passenger startup: entry point is `application`.

Select the virtual environment in Setup Python App, and configure the BUKU_*
environment variables there. No development server is started by this module.
"""
import os
import sys
from pathlib import Path

APPLICATION_ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(APPLICATION_ROOT))

# Passenger must always start with production protections, even when the hosting
# panel does not set BUKU_ENV. Local preview continues to use app.py / dev.py.
os.environ['BUKU_ENV'] = 'production'
os.environ.setdefault('BUKU_TRUSTED_HOSTS', 'mastercloud.biz.id')

# Never let a production deployment silently create an empty SQLite database
# when the cPanel database variable is missing or misspelled.
if not os.environ.get('BUKU_DATABASE', '').strip():
    raise RuntimeError('BUKU_DATABASE wajib diatur pada Setup Python App (gunakan URL MariaDB cPanel).')

# Some native cPanel Application Manager installations need an explicit Python
# interpreter. CloudLinux Setup Python App normally selects it automatically.
interpreter = os.environ.get('BUKU_PYTHON', '')
if interpreter and os.path.abspath(sys.executable) != os.path.abspath(interpreter):
    if not Path(interpreter).is_file():
        raise RuntimeError('BUKU_PYTHON tidak menunjuk ke executable virtualenv yang tersedia.')
    os.execl(interpreter, interpreter, *sys.argv)

from app import create_app

application = create_app()
