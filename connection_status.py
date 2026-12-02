"""Small, fixed-size probes for measuring access to this application."""
import os

from flask import Response

# Reuse one incompressible payload, rather than allocate one for each request.
PROBE_BYTES = os.urandom(128 * 1024)


def register_connection_status(app):
    @app.get('/connection/ping')
    def connection_ping():
        return {'status': 'ok', 'probe': 'sig-connection-v1'}

    @app.get('/connection/download')
    def connection_download():
        return Response(PROBE_BYTES, mimetype='application/octet-stream', headers={
            'Cache-Control': 'no-store, private, no-transform',
            'Content-Encoding': 'identity',
            'X-Connection-Probe': 'sig-connection-v1',
        })
