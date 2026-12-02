"""Validate local static references, images, and extracted deployment assets."""
import argparse
import hashlib
import json
import posixpath
import re
from pathlib import Path
from urllib.parse import unquote, urlsplit

from defusedxml import ElementTree
from jinja2 import Environment, nodes
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = 'static-assets-manifest.json'
IMAGE_SUFFIXES = {'.png', '.jpg', '.jpeg', '.gif', '.webp', '.ico', '.bmp', '.avif'}
STATIC_URL = re.compile(r'''["'](/static/[^"'<>]+)["']''')
CSS_URL = re.compile(r'''url\(\s*(?:"([^"]*)"|'([^']*)'|([^\s)]+))\s*\)''', re.IGNORECASE)


def validate_assets(root=ROOT):
    """Return a hash inventory; reject missing/case-mismatched references."""
    root = Path(root)
    assets = {path.relative_to(root).as_posix(): path
              for path in (root / 'static').rglob('*') if path.is_file()}
    errors = []
    if not assets:
        errors.append('Folder static kosong atau tidak ditemukan.')
    environment = Environment()
    sources = sorted((root / 'templates').rglob('*.html'))
    sources += sorted(path for path in (root / 'static').rglob('*')
                      if path.suffix.lower() in {'.css', '.js', '.html'}
                      and 'vendor' not in path.relative_to(root / 'static').parts)
    for source in sources:
        text = source.read_text(encoding='utf-8')
        references = []
        if source.suffix == '.html':
            tree = environment.parse(text)
            for call in tree.find_all(nodes.Call):
                if (isinstance(call.node, nodes.Name) and call.node.name == 'url_for'
                        and call.args and isinstance(call.args[0], nodes.Const)
                        and call.args[0].value == 'static'):
                    for keyword in call.kwargs:
                        if keyword.key == 'filename' and isinstance(keyword.value, nodes.Const):
                            references.append('static/' + keyword.value.value)
        references.extend(unquote(urlsplit(match.group(1)).path).lstrip('/')
                          for match in STATIC_URL.finditer(text))
        if source.suffix == '.css':
            for match in CSS_URL.finditer(text):
                url = urlsplit(next(value for value in match.groups() if value is not None))
                if url.scheme or url.netloc or not url.path or '{' in url.path:
                    continue
                path = unquote(url.path)
                references.append(path.lstrip('/') if path.startswith('/') else
                                  posixpath.normpath(source.parent.relative_to(root).as_posix() + '/' + path))
        for name in references:
            if any(marker in name for marker in ('{{', '${')):
                continue
            if name not in assets:
                similar = next((actual for actual in assets if actual.casefold() == name.casefold()), None)
                detail = f'; huruf besar/kecil harus sama dengan {similar}' if similar else ''
                errors.append(f'{source.relative_to(root).as_posix()}: aset tidak ditemukan: {name}{detail}')
    for name, path in assets.items():
        try:
            if path.stat().st_size == 0:
                raise ValueError('file kosong')
            if path.suffix.lower() in IMAGE_SUFFIXES:
                with Image.open(path) as image:
                    image.verify()
                with Image.open(path) as image:
                    image.load()
            elif path.suffix.lower() == '.svg':
                if ElementTree.parse(path).getroot().tag.rsplit('}', 1)[-1] != 'svg':
                    raise ValueError('dokumen bukan SVG')
        except Exception as exc:
            errors.append(f'{name}: file tidak valid: {exc}')
    if errors:
        raise ValueError('Pemeriksaan aset GAGAL:\n- ' + '\n- '.join(errors))
    return {name: {'size': path.stat().st_size, 'sha256': hashlib.sha256(path.read_bytes()).hexdigest()}
            for name, path in sorted(assets.items())}


def verify_manifest(root, assets):
    """Compare extracted files with the inventory written inside the ZIP."""
    manifest_path = Path(root) / MANIFEST
    if not manifest_path.is_file():
        raise ValueError(f'{MANIFEST}: belum ada. Ekstrak ulang paket deployment lengkap.')
    expected = json.loads(manifest_path.read_text(encoding='utf-8'))
    errors = []
    for name in assets.keys() - expected.keys():
        errors.append(f'{name}: tidak ada di manifest hasil deployment')
    for name, metadata in expected.items():
        if name not in assets:
            errors.append(f'{name}: belum terunggah/terekstrak (atau nama file berbeda)')
        elif assets[name] != metadata:
            errors.append(f'{name}: isi file berbeda dari paket; unggah/ekstrak ulang')
    if errors:
        raise ValueError('Pemeriksaan hasil ekstraksi GAGAL:\n- ' + '\n- '.join(errors))


def main():
    parser = argparse.ArgumentParser(description='Periksa gambar, referensi static, dan hasil ekstraksi ZIP')
    parser.add_argument('--manifest', action='store_true', help='Wajib cocok dengan manifest dari ZIP deployment')
    args = parser.parse_args()
    try:
        assets = validate_assets()
        if args.manifest or (ROOT / MANIFEST).is_file():
            verify_manifest(ROOT, assets)
    except (ValueError, OSError) as exc:
        parser.exit(1, str(exc) + '\n')
    print(f'Aset OK: {len(assets)} file static, referensi dan gambar valid.')


if __name__ == '__main__':
    main()
