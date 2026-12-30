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

from PySide6.QtCore import QEventLoop, QSettings, QTimer
from PySide6.QtWidgets import QApplication

from chat_api import ChatClient, Connection, DEEPSEEK_MODEL, PERSONA, Provider, Role, SKILL_CONTEXT
from notebook import Category, Notebook
from skill_imports import Imported, SkillLibrary


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        data = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        self.server.requests.append(data)
        self.server.questions.append(data['input'])
        prompt = data['input'][-1]['content']
        expected = ('/responses', 'Bearer other') if data['model'] == DEEPSEEK_MODEL else (
            '/v1/responses', 'Bearer dummy')
        if (self.path, self.headers.get('Authorization')) != expected:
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
        if prompt == 'balance':
            self.send_error(402, 'dummy-private-message')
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
        self.server.requests = []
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

    def use_deepseek(self):
        endpoint = 'http://127.0.0.1:%s' % self.server.server_port
        mock = patch('chat_api.DEEPSEEK_API', endpoint)
        mock.start()
        self.addCleanup(mock.stop)
        os.environ['DEEPSEEK_API_KEY'] = 'other'
        self.client.provider = Provider.DEEPSEEK

    def test_only_enabled_notes_and_active_skill_reach_each_service(self):
        prefs = QSettings(str(self.client.settings.with_name('desktop.ini')), QSettings.IniFormat)
        self.client.notebook = book = Notebook(prefs)
        self.client.skills = skills = SkillLibrary(prefs)
        role = Imported('星星', '虚构角色原文')
        skills.add(role)
        skills.select(role.key)
        private = book.put(Category.EVENT, '私有提醒')
        codex = book.put(Category.LIKE, '蓝色背景', shared=('codex',))
        deepseek = book.put(Category.HABIT, '晨跑', shared=('deepseek',))
        self.client.send([], 'first', Role.SKILL)
        self.wait()
        self.use_deepseek()
        self.client.send([], 'second', Role.XIAOMAO)
        self.wait()
        book.remove(deepseek.key)
        self.client.send([], 'third', Role.SKILL)
        self.wait()
        self.client.provider = Provider.CODEX
        book.put(Category.LIKE, codex.text, key=codex.key, shared=())
        self.client.send([], 'fourth', Role.XIAOMAO)
        self.wait()
        self.assertFalse(self.errors)
        first, second, third, fourth = [x['instructions'] for x in self.server.requests]
        self.assertIn(role.text, first)
        self.assertIn(codex.text, first)
        self.assertNotIn(deepseek.text, first)
        self.assertIn(deepseek.text, second)
        self.assertNotIn(codex.text, second)
        self.assertNotIn(role.text, second)
        self.assertEqual(third, SKILL_CONTEXT + '\n\n' + role.text)
        self.assertEqual(fourth, PERSONA)
        self.assertNotIn(private.text, str(self.server.requests))

    def test_different_paths_credentials_and_history_namespaces(self):
        self.client.send([], 'first')
        self.wait()
        self.use_deepseek()
        self.client.send([], '第二家')
        self.wait()
        self.client.provider = Provider.CODEX
        self.client.send([('first', 'Hi')], 'third')
        self.wait()
        self.assertFalse(self.errors)
        self.assertEqual(self.answers, ['Hi'] * 3)
        one, two, three = self.server.requests
        self.assertEqual([r['model'] for r in (one, two, three)],
                         ['local-test', DEEPSEEK_MODEL, 'local-test'])
        self.assertEqual(two['input'], [{'role': 'user', 'content': '第二家'}])
        self.assertEqual([m['content'] for m in three['input']], ['first', 'Hi', 'third'])
        self.assertEqual(two['reasoning'], {'effort': 'none'})
        self.assertNotIn('store', two)
        self.assertIs(one['store'], False)
        self.assertTrue(all(r['stream'] and r['instructions'] == PERSONA
                            for r in self.server.requests))

    def test_deepseek_uses_only_the_selected_role_even_without_codex_credentials(self):
        self.use_deepseek()
        root = self.client.settings.parent
        self.client.settings.write_text(json.dumps({'skill_dir': str(root),
                                                     'codex_base_url': 'https://unused.invalid'}))
        (root / 'meta.json').write_text('{"version":"v24"}')
        (root / 'manifest.json').write_text('{"entrypoints":{"default":"SKILL.md"}}')
        (root / 'SKILL.md').write_text('虚构角色\n')
        with patch('chat_api._codex') as codex:
            self.client.send([], 'demo', Role.SKILL, topic='演示话题')
            self.wait()
            self.client.send([], 'demo', Role.XIAOMAO)
            self.wait()
            codex.assert_not_called()
        self.assertFalse(self.errors)
        self.assertEqual([r['instructions'] for r in self.server.requests],
                         [SKILL_CONTEXT + '\n\n虚构角色\n', PERSONA])
        self.assertEqual(self.server.questions[0][0], {'role': 'assistant', 'content': '演示话题'})
        self.assertEqual(len(self.server.questions[1]), 1)

    def test_deepseek_errors_never_retry_with_codex_or_forward_secrets(self):
        self.use_deepseek()
        for prompt in ('redirect', 'unauthorized', 'balance', 'corrupt', 'interrupted'):
            self.client.send([], prompt)
            self.wait()
        self.assertEqual(len(self.errors), 5)
        self.assertIn('跳转', self.errors[0])
        self.assertIn('密钥', self.errors[1])
        self.assertIn('余额', self.errors[2])
        self.assertNotIn('dummy', str(self.errors))
        self.assertFalse(self.answers)
        self.assertEqual(len(self.server.requests), 5)

    def test_success_and_single_flight(self):
        self.client.send([], 'one')
        self.client.send([], 'two')
        self.wait()
        self.assertEqual(self.answers, ['Hi'])
        self.assertEqual(self.errors, [])
        self.assertEqual(self.server.questions, [[{'role': 'user', 'content': 'one'}]])

    def test_voluntary_reply_has_one_visible_assistant_opener_and_no_implicit_user_turn(self):
        self.client.send([], '去散步', topic='想做什么？')
        self.wait()
        self.client.send([(None, '想做什么？'), ('去散步', 'Hi')], '明天呢？')
        self.wait()
        opener = {'role': 'assistant', 'content': '想做什么？'}
        reply = {'role': 'user', 'content': '去散步'}
        self.assertEqual(self.server.questions,
                         [[opener, reply], [opener, reply, {'role': 'assistant', 'content': 'Hi'},
                                            {'role': 'user', 'content': '明天呢？'}]])
        self.assertFalse(self.errors)

    def use_role(self):
        root = self.client.settings.parent
        (root / 'meta.json').write_text('{"version":"v24"}')
        (root / 'manifest.json').write_text('{"entrypoints":{"default":"SKILL.md"}}')
        (root / 'skill.md').write_text('old-style')
        api = Connection(os.environ['OPENAI_BASE_URL'], 'local-test', 'dummy', str(root))
        config = patch('chat_api.connection', return_value=api)
        config.start()
        self.addCleanup(config.stop)
        return root / 'SKILL.md'

    def test_full_skill_reloads_and_original_uses_only_the_builtin_role(self):
        entry = self.use_role()
        prompt = '虚构的设定' * 2400 + '\n末尾规则\n'
        entry.write_text(prompt)
        self.client.send([], 'a', Role.SKILL)
        self.wait()
        entry.unlink()
        self.client.send([], 'b', Role.XIAOMAO)
        self.wait()
        entry.write_text('new-version')
        self.client.send([('a', 'Hi')], 'c', Role.SKILL)
        self.wait()
        self.assertFalse(self.errors)
        self.assertEqual([r['instructions'] for r in self.server.requests],
                         [SKILL_CONTEXT + '\n\n' + prompt, PERSONA, SKILL_CONTEXT + '\n\nnew-version'])
        self.assertEqual([m['content'] for m in self.server.questions[-1]], ['a', 'Hi', 'c'])

    def test_invalid_skill_does_not_fall_back_or_post_a_request(self):
        entry = self.use_role()
        for content in (b'', b'\xff', b'x' * (256 * 1024 + 1)):
            entry.write_bytes(content)
            self.client.send([], 'private', Role.SKILL)
            self.assertIsNone(self.client.reply)
        self.assertEqual(len(self.errors), 3)
        self.assertFalse(self.server.requests)

    def test_other_role_cannot_override_destination_guard(self):
        self.client.send([], 'a', Role.XIAOMAO)
        self.wait()
        os.environ['OPENAI_BASE_URL'] = os.environ['OPENAI_BASE_URL'].replace('127.0.0.1', 'localhost')
        entry = self.use_role()
        entry.write_text('new-role')
        self.client.send([], 'b', Role.SKILL)
        self.wait()
        self.assertEqual(self.answers, ['Hi', 'Hi'])
        self.client.send([('a', 'Hi')], 'c', Role.XIAOMAO)
        self.assertIn('清空', self.errors[0])
        self.assertEqual(len(self.server.requests), 2)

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
