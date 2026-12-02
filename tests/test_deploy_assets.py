import hashlib
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

from PIL import Image

import dev
from scripts import check_cpanel, package_deploy
from scripts.check_assets import MANIFEST, validate_assets, verify_manifest


class DeploymentAssetTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        (self.root / 'templates').mkdir()
        (self.root / 'static').mkdir()
        self.image = self.root / 'static' / 'Pabrik SIG.png'
        Image.new('RGB', (3, 3), 'navy').save(self.image)
        self.template = self.root / 'templates' / 'auth.html'
        self.template.write_text("<img src=\"{{ url_for('static', filename='Pabrik SIG.png') }}\">", encoding='utf-8')

    def test_missing_referenced_image_is_rejected(self):
        self.image.unlink()
        with self.assertRaisesRegex(ValueError, 'auth.html: aset tidak ditemukan: static/Pabrik SIG.png'):
            validate_assets(self.root)

    def test_linux_filename_case_mismatch_is_rejected_even_on_windows(self):
        self.template.write_text("{{ url_for('static', filename='pabrik SIG.png') }}", encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'huruf besar/kecil harus sama'):
            validate_assets(self.root)

    def test_css_and_encoded_html_image_urls_are_checked(self):
        self.template.write_text('<img src="/static/Pabrik%20SIG.png?v=1">', encoding='utf-8')
        css = self.root / 'static' / 'theme.css'
        css.write_text('a { background: url("Pabrik SIG.png"); }', encoding='utf-8')
        validate_assets(self.root)
        css.write_text("a { background: url('Tidak Ada.png'); }", encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'Tidak Ada.png'):
            validate_assets(self.root)

    def test_corrupt_and_empty_images_are_rejected(self):
        for content in (b'not a real PNG', b''):
            with self.subTest(content=content):
                self.image.write_bytes(content)
                with self.assertRaisesRegex(ValueError, 'Pabrik SIG.png: file tidak valid'):
                    validate_assets(self.root)

    def test_manifest_detects_missing_unreferenced_and_changed_files(self):
        extra = self.root / 'static' / 'mascot.png'
        Image.new('RGB', (2, 2), 'red').save(extra)
        assets = validate_assets(self.root)
        (self.root / MANIFEST).write_text(json.dumps(assets), encoding='utf-8')
        verify_manifest(self.root, assets)
        extra.unlink()
        with self.assertRaisesRegex(ValueError, 'mascot.png: belum terunggah'):
            verify_manifest(self.root, validate_assets(self.root))
        Image.new('RGB', (2, 2), 'blue').save(extra)
        with self.assertRaisesRegex(ValueError, 'mascot.png: isi file berbeda'):
            verify_manifest(self.root, validate_assets(self.root))

    def test_manifest_requires_exact_assets_and_clear_missing_manifest_error(self):
        assets = validate_assets(self.root)
        with self.assertRaisesRegex(ValueError, 'static-assets-manifest.json: belum ada'):
            verify_manifest(self.root, assets)
        manifest = self.root / MANIFEST
        manifest.write_text(json.dumps(assets), encoding='utf-8')
        verify_manifest(self.root, assets)
        extra = self.root / 'static' / 'unexpected.png'
        Image.new('RGB', (2, 2), 'green').save(extra)
        with self.assertRaisesRegex(ValueError, 'unexpected.png: tidak ada di manifest'):
            verify_manifest(self.root, validate_assets(self.root))

    def test_archive_requires_every_static_asset_and_checks_actual_bytes(self):
        assets = validate_assets(self.root)
        archive = self.root / 'package.zip'
        names = ['templates/auth.html', 'static/Pabrik SIG.png']
        with self.assertRaisesRegex(FileNotFoundError, 'static/Pabrik SIG.png'):
            package_deploy.build_archive(self.root, archive, names[:1], assets)
        package_deploy.build_archive(self.root, archive, names, assets)
        with ZipFile(archive) as output:
            self.assertEqual(output.read('static/Pabrik SIG.png'), self.image.read_bytes())
            self.assertEqual(json.loads(output.read(MANIFEST)), assets)
        Image.new('RGB', (3, 3), 'red').save(self.image)
        with self.assertRaisesRegex(RuntimeError, 'isi aset tidak cocok'):
            package_deploy.build_archive(self.root, archive, names, assets)

    def test_failed_second_archive_preserves_both_previous_packages(self):
        destination = self.root / 'deploy-package'
        destination.mkdir()
        for name in ('buku-akuntansi-deploy.zip', 'buku-akuntansi-cpanel.zip'):
            (destination / name).write_bytes(b'previous package')
        with patch.object(package_deploy, 'ROOT', self.root), \
                patch.object(package_deploy, 'FILES', ['static/Pabrik SIG.png']), \
                patch.object(package_deploy, 'CPANEL_FILES', ['static/Pabrik SIG.png', 'missing.py']):
            with self.assertRaises(FileNotFoundError):
                package_deploy.main()
        for archive in destination.glob('*.zip'):
            self.assertEqual(archive.read_bytes(), b'previous package')

    def test_watcher_detects_added_changed_and_deleted_images(self):
        with patch.object(dev, 'ROOT', self.root):
            initial = dev.snapshot()
            Image.new('RGB', (10, 10), 'red').save(self.image)
            changed = dev.snapshot()
            self.assertNotEqual(initial, changed)
            extra = self.root / 'static' / 'new.svg'
            extra.write_text('<svg xmlns="http://www.w3.org/2000/svg"/>', encoding='utf-8')
            self.assertNotEqual(changed, dev.snapshot())
            extra.unlink()
            self.assertEqual(changed, dev.snapshot())
            self.image.unlink()
            self.assertNotEqual(changed, dev.snapshot())

    def test_watcher_packages_only_after_checks_pass(self):
        with patch.object(dev.subprocess, 'run', return_value=subprocess.CompletedProcess([], 0)) as run, \
                patch.object(dev, 'log'):
            self.assertTrue(dev.run_checks(browser_tests=True))
        commands = [call.args[0] for call in run.call_args_list]
        self.assertIn('scripts/check_assets.py', commands[0])
        self.assertTrue(any('tests/browser_login.py' in command for command in commands))
        self.assertIn('tests/browser_smoke.py', commands[-2])
        self.assertIn('scripts/package_deploy.py', commands[-1])
        with patch.object(dev.subprocess, 'run', return_value=subprocess.CompletedProcess([], 1)) as run, \
                patch.object(dev, 'log'):
            self.assertFalse(dev.run_checks(browser_tests=False))
            self.assertEqual(run.call_count, 1)

    def test_hosting_assets_only_detects_incomplete_extraction_without_database(self):
        assets = validate_assets(self.root)
        assets['static/not-extracted.png'] = {'size': 10, 'sha256': hashlib.sha256(b'test').hexdigest()}
        (self.root / MANIFEST).write_text(json.dumps(assets), encoding='utf-8')
        with patch.object(check_cpanel, 'ROOT', self.root), \
                patch('sys.argv', ['check_cpanel.py', '--assets-only']), \
                patch.object(check_cpanel, 'connect_database') as connect, \
                patch('sys.stderr'):
            with self.assertRaises(SystemExit) as error:
                check_cpanel.main()
            self.assertEqual(error.exception.code, 2)
            connect.assert_not_called()


if __name__ == '__main__':
    unittest.main()
