"""Exercise the shipped entry point behind a simulated HTTPS reverse proxy."""
import os
import secrets
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class ProductionServerTests(unittest.TestCase):
    def check_server(self, hops):
        with tempfile.TemporaryDirectory() as temporary:
            with socket.socket() as probe:
                probe.bind(('127.0.0.1', 0))
                port = probe.getsockname()[1]
            environment = {k: v for k, v in os.environ.items() if not k.startswith('BUKU_')}
            environment.update(HOST='127.0.0.1', PORT=str(port), BUKU_ENV='production',
                               BUKU_SECRET_KEY=secrets.token_hex(32),
                               BUKU_DATABASE=str(Path(temporary) / 'production.sqlite3'),
                               BUKU_TRUSTED_HOSTS='127.0.0.1', BUKU_PROXY_HOPS=str(hops))
            process = subprocess.Popen([sys.executable, str(ROOT / 'app.py')], cwd=ROOT,
                                       env=environment, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            try:
                base = f'http://127.0.0.1:{port}'
                for _ in range(100):
                    try:
                        with urllib.request.urlopen(base + '/healthz', timeout=1) as response:
                            self.assertEqual(response.status, 200)
                        break
                    except (urllib.error.URLError, TimeoutError):
                        if process.poll() is not None:
                            self.fail('Waitress entry point exited before readiness')
                        time.sleep(0.1)
                else:
                    self.fail('Waitress did not become ready')
                request = urllib.request.Request(base + '/login', headers={
                    'X-Forwarded-Proto': 'https', 'X-Forwarded-For': '203.0.113.15'})
                with urllib.request.urlopen(request, timeout=5) as response:
                    self.assertEqual(response.status, 200)
                    self.assertIn('Secure;', response.headers['Set-Cookie'])
                    self.assertIn('no-store', response.headers['Cache-Control'])
                    self.assertEqual(bool(response.headers.get('Strict-Transport-Security')), hops == 1)
            finally:
                process.terminate()
                process.wait(timeout=10)

    def test_https_proxy_headers_reach_flask(self):
        self.check_server(1)

    def test_direct_server_ignores_spoofed_proxy_headers(self):
        self.check_server(0)


if __name__ == '__main__':
    unittest.main()
