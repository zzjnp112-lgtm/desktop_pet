"""Check the connection probe against a local HTTP endpoint."""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

from api_probe import ProbeError, probe
from chat_api import Provider


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        if self.path == '/models' and self.headers.get('Authorization') == 'Bearer test-key':
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b'{"data":[]}')
            return
        self.send_error(401)


class ApiProbe(unittest.TestCase):
    def setUp(self):
        self.server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.folder = tempfile.TemporaryDirectory()
        self.settings = Path(self.folder.name) / 'chat.json'
        self.settings.write_text(json.dumps({'codex_base_url':
            f'http://127.0.0.1:{self.server.server_port}'}), encoding='utf-8')
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.folder.cleanup)

    def test_probe_does_not_send_prompt(self):
        with patch('api_probe.connection', return_value=type('Conn', (), {
                'base': f'http://127.0.0.1:{self.server.server_port}',
                'key': 'test-key', 'model': 'local'})()):
            self.assertIn('连接正常', probe(self.settings, Provider.CODEX))

    def test_probe_maps_auth_failure(self):
        with patch('api_probe.connection', return_value=type('Conn', (), {
                'base': f'http://127.0.0.1:{self.server.server_port}',
                'key': 'wrong', 'model': 'local'})()):
            with self.assertRaises(ProbeError) as error:
                probe(self.settings, Provider.CODEX)
        self.assertIn('密钥', str(error.exception))
