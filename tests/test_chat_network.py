"""Exercise real Qt networking against a private loopback stub, without touching user settings."""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

os.environ['QT_QPA_PLATFORM'] = 'offscreen'

from PySide6.QtCore import QEventLoop, QTimer
from PySide6.QtWidgets import QApplication

from chat_api import ChatClient


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        data = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        self.server.questions.append(data['input'])
        prompt = data['input'][-1]['content']
        if self.path != '/v1/responses' or self.headers.get('Authorization') != 'Bearer dummy':
            self.send_error(400)
            return
        if prompt == 'redirect':
            self.send_response(307)
            self.send_header('Location', '/wrong-place')
            self.end_headers()
            return
        if prompt == 'unauthorized':
            self.send_error(401, 'dummy-private-message')
            return
        self.send_response(200)
        self.send_header('Content-Type', 'text/event-stream')
        self.end_headers()
        try:
            if prompt == 'slow':
                time.sleep(0.3)
            if prompt == 'corrupt':
                self.wfile.write(b'data: broken\n\n')
                return
            self.wfile.write(b'data: {"type":"response.output_text.delta","delta":"Hi"}\n\n')
            self.wfile.flush()
            if prompt == 'interrupted':
                return
            time.sleep(0.03)
            self.wfile.write(b'data: {"type":"response.completed","response":{"status":"completed"}}\n\n')
        except (BrokenPipeError, ConnectionResetError):
            # A stopped request is expected to disconnect while this reply is in flight.
            return


class Network(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.thread.join(3)
        cls.server.server_close()

    def setUp(self):
        self.server.questions = []
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        env = patch.dict(os.environ, OPENAI_API_KEY='dummy', OPENAI_MODEL='local-test',
                         OPENAI_BASE_URL='http://127.0.0.1:%s/v1' % self.server.server_port)
        env.start()
        self.addCleanup(env.stop)
        self.client = ChatClient(Path(folder.name) / 'chat.json')
        self.addCleanup(self.client.deleteLater)
        self.addCleanup(self.client.cancel)
        self.answers, self.errors = [], []
        self.client.answered.connect(self.answers.append)
        self.client.failed.connect(self.errors.append)

    def wait(self, ms=3000):
        loop = QEventLoop()
        timer = QTimer()
        timer.setSingleShot(True)
        timer.timeout.connect(loop.quit)
        self.client.answered.connect(loop.quit)
        self.client.failed.connect(loop.quit)
        timer.start(ms)
        loop.exec()
        timer.stop()
        self.assertIsNone(self.client.reply)
        self.assertFalse(self.client.timer.isActive())

    def test_success_and_single_flight(self):
        self.client.send([], 'one')
        self.client.send([], 'two')
        self.wait()
        self.assertEqual(self.answers, ['Hi'])
        self.assertEqual(self.errors, [])
        self.assertEqual(self.server.questions, [[{'role': 'user', 'content': 'one'}]])

    def test_redirect_is_not_followed_and_error_body_is_private(self):
        for question in ('redirect', 'unauthorized'):
            self.client.send([], question)
            self.wait()
        self.assertEqual(len(self.server.questions), 2)
        self.assertIn('跳转', self.errors[0])
        self.assertIn('密钥', self.errors[1])
        self.assertNotIn('dummy', str(self.errors))

    def test_incomplete_and_malformed_streams_are_errors(self):
        for question in ('interrupted', 'corrupt'):
            self.client.send([], question)
            self.wait()
        self.assertEqual(len(self.errors), 2)
        self.assertFalse(self.answers)

    def test_changed_destination_cannot_receive_old_history(self):
        self.client.send([], 'first')
        self.wait()
        os.environ['OPENAI_BASE_URL'] += '/other'
        self.client.send([('first', 'Hi')], 'second')
        self.assertIn('清空', self.errors[0])
        self.assertEqual(len(self.server.questions), 1)

    def test_cancel_then_start_another_request(self):
        self.client.send([], 'slow')
        self.client.cancel()
        self.client.send([], 'fast')
        self.wait()
        self.assertEqual(self.answers, ['Hi'])
        self.assertFalse(self.errors)

    def test_timeout_aborts_the_request(self):
        with patch('chat_api.TIMEOUT_MS', 50):
            self.client.send([], 'slow')
            self.wait()
        self.assertIn('稍后', self.errors[0])
        self.assertFalse(self.answers)
