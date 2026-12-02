"""Build separate deployment ZIP archives for requested platforms."""
import hashlib
import json
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'deploy-package'
STREAMLIT_NOTE = ('Aplikasi ini memakai Flask. Streamlit Community Cloud hanya menjalankan entrypoint Streamlit; '
                  'arsip ini membawa source untuk porting, tetapi belum dapat menjalankan aplikasi tanpa rewrite UI/data ke Streamlit.')
NETLIFY_NOTE = ('Netlify dapat membangun aset Python tetapi tidak menjalankan backend Python/Flask sebagai Function. '
                'Arsip ini membawa source untuk porting; jalankan Flask di host Python dan gunakan Netlify untuk frontend terpisah.')

PLATFORMS = {
    'render': ('render.yaml', {}, 'Render Blueprint: hubungkan repository, pertahankan disk persisten dan satu instance. Buat akun melalui /setup memakai token dari dashboard.'),
    'vercel': ('vercel.json', {
        'vercel.json': json.dumps({'rewrites': [{'source': '/(.*)', 'destination': '/api'}],
                                   'functions': {'api/index.py': {'maxDuration': 60}}}, indent=2) + '\n',
        'api/index.py': "from pathlib import Path\nimport sys\nsys.path.insert(0, str(Path(__file__).resolve().parents[1]))\nfrom app import create_app\napp = create_app()\n",
        '.python-version': '3.13\n',
    }, 'Vercel Python Function. Set BUKU_ENV=production, BUKU_SECRET_KEY, BUKU_SETUP_TOKEN, BUKU_TRUSTED_HOSTS, and BUKU_DATABASE to external PostgreSQL. Do not use SQLite: function storage is ephemeral. Python runtime is Beta.'),
    'pythonanywhere': ('pythonanywhere_wsgi.py', {
        'pythonanywhere_wsgi.py': "import os, sys\nfrom pathlib import Path\nROOT=Path(__file__).resolve().parent\nsys.path.insert(0,str(ROOT))\nos.environ['BUKU_ENV']='production'\nif not os.environ.get('BUKU_DATABASE','').strip(): raise RuntimeError('Set BUKU_DATABASE to supported MySQL/PostgreSQL')\nfrom app import create_app\napplication=create_app()\n",
    }, 'PythonAnywhere Manual Configuration: upload files, install requirements in Python 3.13 virtualenv, set WSGI file to pythonanywhere_wsgi.py (or copy it into the supplied WSGI file). Configure BUKU_SECRET_KEY, BUKU_SETUP_TOKEN, BUKU_DATABASE (MySQL/PostgreSQL), and BUKU_TRUSTED_HOSTS. Then reload the web app and visit /setup.'),
    'koyeb': ('Dockerfile', {
        'Dockerfile': 'FROM python:3.13-slim\nENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 HOST=0.0.0.0 BUKU_ENV=production\nWORKDIR /app\nCOPY requirements.txt .\nRUN pip install --no-cache-dir -r requirements.txt\nCOPY *.py ./\nCOPY templates ./templates\nCOPY static ./static\nCMD ["python", "app.py"]\n',
        '.dockerignore': '.git\n.venv\ninstance\nbackups\ntests\n__pycache__\n',
    }, 'Koyeb: deploy from repository using the included Dockerfile. Set BUKU_SECRET_KEY, BUKU_SETUP_TOKEN, BUKU_TRUSTED_HOSTS, and BUKU_DATABASE to PostgreSQL. Use external persistent database; container storage is ephemeral. Create owner at /setup.'),
    'huggingface': ('Dockerfile', {
        'Dockerfile': 'FROM python:3.13-slim\nENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 HOST=0.0.0.0 PORT=7860 BUKU_ENV=production\nWORKDIR /app\nCOPY requirements.txt .\nRUN pip install --no-cache-dir -r requirements.txt\nCOPY *.py ./\nCOPY templates ./templates\nCOPY static ./static\nEXPOSE 7860\nCMD ["python", "app.py"]\n',
        '.dockerignore': '.git\n.venv\ninstance\nbackups\ntests\n__pycache__\n',
        'README.md': '---\ntitle: SIG Finance Workspace\nemoji: 🧾\ncolorFrom: red\ncolorTo: gray\nsdk: docker\napp_port: 7860\n---\n\nFlask app. Configure BUKU_SECRET_KEY, BUKU_SETUP_TOKEN, BUKU_DATABASE (external PostgreSQL), and BUKU_TRUSTED_HOSTS as Space secrets. Container storage is ephemeral.\n',
    }, 'Hugging Face Spaces: create Docker SDK Space and upload this archive. Configure runtime secrets BUKU_SECRET_KEY, BUKU_SETUP_TOKEN, BUKU_DATABASE (external PostgreSQL), and BUKU_TRUSTED_HOSTS. Container storage is ephemeral; database must be external.'),
    'streamlit': ('README.md', {'README.md': '# SIG Finance Workspace\n\n' + STREAMLIT_NOTE + '\n'}, STREAMLIT_NOTE),
    'streamlit_community_cloud': ('README.md', {'README.md': '# SIG Finance Workspace\n\n' + STREAMLIT_NOTE + '\n'}, STREAMLIT_NOTE),
    'netlify': ('netlify.toml', {
        'netlify.toml': '[build]\n  publish = "static-site"\n',
        'static-site/index.html': '<!doctype html><html lang="id"><meta charset="utf-8"><title>SIG Finance Workspace</title><p>' + NETLIFY_NOTE + '</p></html>\n',
        'README.md': '# SIG Finance Workspace\n\n' + NETLIFY_NOTE + '\n',
    }, NETLIFY_NOTE),
}

RUNTIME = sorted(
    [p for p in ROOT.glob('*.py') if p.name != 'dev.py']
    + [p for d in ('templates', 'static') for p in (ROOT / d).rglob('*') if p.is_file()]
    + [ROOT / 'requirements.txt']
)

def main():
    OUT.mkdir(exist_ok=True)
    sums = []
    for platform, (config, generated, note) in PLATFORMS.items():
        files = {p.relative_to(ROOT).as_posix(): p.read_bytes() for p in RUNTIME}
        if (ROOT / config).is_file():
            files[config] = (ROOT / config).read_bytes()
        files.update({k: v.encode('utf-8') for k, v in generated.items()})
        files['DEPLOY-PLATFORM.md'] = ('# ' + platform.replace('_', ' ').title() + '\n\n' + note + '\n').encode('utf-8')
        path = OUT / ('sig-' + platform + '.zip')
        with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED) as z:
            for name, data in sorted(files.items()):
                z.writestr(name, data)
        with zipfile.ZipFile(path) as z:
            if z.testzip():
                raise RuntimeError('Invalid ZIP: ' + str(path))
        sums.append(hashlib.sha256(path.read_bytes()).hexdigest() + '  ' + path.name)
        print(f'{path}: {len(files)} files, {path.stat().st_size} bytes')
    (OUT / 'PLATFORM-SHA256SUMS.txt').write_text('\n'.join(sums) + '\n', encoding='utf-8')

if __name__ == '__main__':
    main()
