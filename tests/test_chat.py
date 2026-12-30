"""Offline gesture, layout, keyboard, session and API configuration checks."""

import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

os.environ['QT_QPA_PLATFORM'] = 'offscreen'

from PySide6.QtCore import QEvent, QPoint, QPointF, QRect, QSettings, Qt
from PySide6.QtGui import QInputMethodEvent, QMouseEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QPushButton

from chat import HISTORY, beside
from chat_api import ChatError, MAX_INPUT, Provider, ResponseStream, Role, connection, request_body
from robot import Robot


class Settings(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)
        self.settings = self.home / 'chat.json'
        env = patch.dict(os.environ, {'HOME': folder.name}, clear=True)
        env.start()
        self.addCleanup(env.stop)

    def test_no_credentials_do_not_start_codex_implicitly(self):
        with self.assertRaisesRegex(ChatError, 'OPENAI_API_KEY'):
            connection(self.settings)
        self.assertFalse(self.settings.exists())

    def test_api_key_stays_out_of_body_and_debug_output(self):
        os.environ['OPENAI_API_KEY'] = 'example-value'
        api = connection(self.settings)
        self.assertNotIn('example-value', repr(api))
        body = request_body(api.model, [('嗨', '你好')], '今天呢？')
        self.assertNotIn(b'example-value', body)
        data = json.loads(body)
        self.assertFalse(data['store'])
        self.assertTrue(data['stream'])
        self.assertNotIn('tools', data)
        self.assertEqual(data['input'], [
            {'role': 'user', 'content': '嗨'}, {'role': 'assistant', 'content': '你好'},
            {'role': 'user', 'content': '今天呢？'}])

    def test_remote_plaintext_and_userinfo_are_rejected(self):
        os.environ['OPENAI_API_KEY'] = 'example-value'
        for url in ('http://example.com/v1', 'ftp://example.com', 'https://a@b/v1',
                    'https://example.com/v1?secret', 'http://10.0.0.1/v1'):
            with self.subTest(url=url), self.assertRaises(ChatError):
                os.environ['OPENAI_BASE_URL'] = url
                connection(self.settings)

    def test_codex_selection_checks_the_provider_and_uses_only_api_key_auth(self):
        try:
            import tomllib
        except ImportError:
            try:
                import tomli
            except ImportError:
                self.skipTest('Optional Codex support requires tomli on Python < 3.11')
        root = self.home / '.codex'
        root.mkdir()
        self.settings.write_text('{"codex_base_url":"http://10.0.0.2/v1"}')
        (root / 'config.toml').write_text(
            'model = "test-model"\nmodel_provider = "custom"\n[model_providers.custom]\n'
            'base_url = "http://10.0.0.2/v1/"\nrequires_openai_auth = true\nwire_api = "responses"\n')
        auth = root / 'auth.json'
        auth.write_text('{"tokens":{"access_token":"not-an-api-key"}}')
        with self.assertRaises(ChatError):
            connection(self.settings)
        auth.write_text('{"OPENAI_API_KEY":"sample"}')
        api = connection(self.settings)
        self.assertEqual((api.key, api.model), ('sample', 'test-model'))
        self.settings.write_text('{"codex_base_url":"https://example.com/v1"}')
        with self.assertRaisesRegex(ChatError, '地址已改变'):
            connection(self.settings)

    def test_malformed_local_settings_never_fall_back_to_environment(self):
        os.environ['OPENAI_API_KEY'] = 'example-value'
        for contents in ('{', '{}', '{"codex_base_url":42}', 'null'):
            self.settings.write_text(contents)
            with self.assertRaises(ChatError):
                connection(self.settings)


class ResponseFormat(unittest.TestCase):
    def test_stream_split_inside_utf8_and_between_sse_lines(self):
        stream = ResponseStream()
        data = (':keepalive\r\n\r\nevent: response.output_text.delta\r\n'
                'data: {"type":"response.output_text.delta",\r\ndata: "delta":"你好🪐"}\r\n\r\n'
                'data: {"type":"response.output_text.done"}\n\n')
        for byte in data.encode('utf-8'):
            stream.feed(bytes([byte]))
        self.assertEqual(stream.text, '你好🪐')
        self.assertFalse(stream.complete)
        stream.feed(b'data: {"type":"response.completed","response":{"status":"completed"}}', True)
        self.assertTrue(stream.complete)

    def test_json_response_uses_only_assistant_message_content(self):
        stream = ResponseStream()
        payload = {'status': 'completed', 'output': [
            {'type': 'reasoning', 'content': [{'text': 'omit'}]},
            {'type': 'message', 'content': [{'type': 'output_text', 'text': '收到'}]}]}
        stream.feed(json.dumps(payload).encode(), True)
        self.assertEqual(stream.text, '收到')
        self.assertTrue(stream.complete)

    def test_failed_or_truncated_stream_is_not_a_completed_turn(self):
        for kind in ('response.failed', 'response.incomplete', 'error'):
            stream = ResponseStream()
            with self.assertRaises(ChatError):
                stream.feed(('data: {"type":"%s"}\n\n' % kind).encode())
            self.assertFalse(stream.complete)
        stream = ResponseStream()
        stream.feed(b'data: [DONE]\n\n', True)
        self.assertFalse(stream.complete)

    def test_oversized_response_is_stopped(self):
        with patch('chat_api.MAX_RESPONSE', 10), self.assertRaises(ChatError):
            ResponseStream().feed(b'a' * 11)


class Panel(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.prefs = QSettings(str(Path(folder.name) / 'desktop.ini'), QSettings.IniFormat)
        p = self.pet = Robot(self.prefs)
        self.addCleanup(p.deleteLater)
        self.addCleanup(p.tray.hide)
        self.addCleanup(p.hide)
        p.layout_timer.stop()
        p.show()
        self.assertIsNone(p.chat)
        p.chat_action.trigger()
        self.panel = p.chat
        mock = patch.object(self.panel.client, 'send')
        self.send = mock.start()
        self.addCleanup(mock.stop)
        self.pump()

    def pump(self):
        for _ in range(6):
            self.app.processEvents()

    def enable_roles(self):
        c = self.panel
        root = c.client.settings.parent / 'role'
        root.mkdir()
        (root / 'meta.json').write_text('{"version":"v24"}')
        (root / 'manifest.json').write_text('{"entrypoints":{"default":"SKILL.md"}}')
        (root / 'SKILL.md').write_text('Demo')
        c.client.settings.write_text(json.dumps({
            'codex_base_url': 'http://127.0.0.1:1/v1', 'skill_dir': str(root)}))
        c.show_profile()
        self.pump()
        return root

    def test_service_switch_stops_stream_and_keeps_its_topic_and_draft(self):
        p, c = self.pet, self.panel
        self.assertIs(p.provider, Provider.CODEX)
        self.assertTrue(p.provider_actions[Provider.CODEX].isChecked())
        self.assertFalse(c.key_button.isVisible())
        c.invite('周末想做什么？')
        c.input.setPlainText('看电影')
        c.send()
        c.client.partial.emit('半句')
        with patch.object(c.client, 'cancel') as cancel:
            c.provider_buttons[Provider.CODEX].click()
            cancel.assert_not_called()
            c.provider_buttons[Provider.DEEPSEEK].click()
            cancel.assert_called_once()
        self.assertTrue(p.provider_actions[Provider.DEEPSEEK].isChecked())
        self.assertTrue(c.key_button.isVisible())
        self.assertFalse(c.history or c.input.toPlainText() or c.bubbles or c.pending)
        self.assertTrue(c.can_invite())
        self.assertFalse(c.input.document().isUndoAvailable())
        c.invite('想吃什么？')
        c.input.setPlainText('面')
        p.provider_actions[Provider.CODEX].trigger()
        self.assertTrue(c.provider_buttons[Provider.CODEX].isChecked())
        self.assertEqual(c.input.toPlainText(), '看电影')
        self.assertEqual(c.opener.text(), '周末想做什么？')
        self.assertFalse(c.history or c.input.isReadOnly() or c.bubbles)
        c.clear()
        c.provider_buttons[Provider.DEEPSEEK].click()
        self.assertEqual(c.opener.text(), '想吃什么？')
        self.assertEqual(c.input.toPlainText(), '面')
        self.send.assert_called_once()

    def test_four_independent_conversations_and_restart_preferences(self):
        p, c = self.pet, self.panel
        self.enable_roles()
        for api in Provider:
            for role in Role:
                p.select_provider(api)
                c.select_role(role)
                self.assertFalse(c.bubbles or c.history or c.input.toPlainText())
                label = f'{api.value}-{role.value}'
                c.input.setPlainText(label)
                c.send()
                c.client.answered.emit('回复' + label)
                c.input.setPlainText('草稿' + label)
        for api in Provider:
            for role in Role:
                c.select_role(role)
                c.provider_buttons[api].click()
                label = f'{api.value}-{role.value}'
                self.assertEqual(c.input.toPlainText(), '草稿' + label)
                self.assertEqual(c.history, [(label, '回复' + label)])
                self.assertEqual([b.toPlainText() for b in c.bubbles], [label, '回复' + label])
        self.assertEqual(self.send.call_count, 4)
        self.assertEqual(self.prefs.value('chatProvider'), 'deepseek')
        self.assertNotIn('deepseek-skill', Path(self.prefs.fileName()).read_text())
        other = Robot(self.prefs)
        self.addCleanup(other.deleteLater)
        self.addCleanup(other.tray.hide)
        self.addCleanup(other.hide)
        other.show()
        self.assertEqual(other.chat.client.provider, Provider.DEEPSEEK)
        self.assertTrue(other.chat.skill_button.isChecked())
        self.assertFalse(other.chat.history or other.chat.input.toPlainText())

    def test_role_switch_separates_history_drafts_undo_and_clear(self):
        c = self.panel
        self.assertFalse(c.roles.isVisible())
        self.enable_roles()
        self.assertTrue(c.original_button.isChecked())
        self.assertEqual(c.skill_button.text(), 'Skill v24')
        c.input.setPlainText('机器人问题')
        c.send()
        self.assertEqual(self.send.call_args.args[-1], Role.XIAOMAO)
        c.client.answered.emit('机器人回答')
        c.input.insertPlainText('机器人草稿')
        QTest.mouseClick(c.skill_button, Qt.LeftButton)
        self.assertFalse(c.history or c.bubbles or c.input.toPlainText())
        self.assertFalse(c.input.document().isUndoAvailable())
        c.input.setPlainText('角色问题')
        c.send()
        self.assertEqual(self.send.call_args.args[-1], Role.SKILL)
        c.client.answered.emit('角色回答')
        c.input.setPlainText('角色草稿')
        c.original_button.click()
        self.assertEqual([b.toPlainText() for b in c.bubbles], ['机器人问题', '机器人回答'])
        self.assertEqual(c.input.toPlainText(), '机器人草稿')
        c.clear_button.click()
        c.skill_button.click()
        self.assertEqual(list(c.history), [('角色问题', '角色回答')])
        self.assertEqual(c.input.toPlainText(), '角色草稿')
        c.original_button.click()
        self.assertFalse(c.history or c.bubbles or c.input.toPlainText())
        self.assertEqual(self.send.call_count, 2)

    def test_switch_during_stream_restores_question_and_excludes_partial_text(self):
        c = self.panel
        self.enable_roles()
        c.skill_button.click()
        c.input.setPlainText('写到一半的问题')
        c.send()
        c.client.partial.emit('未完成')
        with patch.object(c.client, 'cancel') as cancel:
            c.skill_button.click()
            cancel.assert_not_called()
            c.original_button.click()
            cancel.assert_called_once()
        self.assertFalse(c.pending or c.bubbles or c.input.toPlainText())
        c.skill_button.click()
        self.assertEqual(c.input.toPlainText(), '写到一半的问题')
        self.assertFalse(c.history or c.bubbles or c.input.isReadOnly())

    def test_role_preference_survives_restart_without_transcript(self):
        self.enable_roles()
        def reopen():
            pet = Robot(self.prefs)
            self.addCleanup(pet.deleteLater)
            self.addCleanup(pet.tray.hide)
            self.addCleanup(pet.hide)
            pet.show()
            self.pump()
            return pet.chat

        first = reopen()
        self.assertTrue(first.skill_button.isChecked())
        first.original_button.click()
        first.input.setPlainText('不保存')
        second = reopen()
        self.assertTrue(second.original_button.isChecked())
        self.assertFalse(second.input.toPlainText() or second.history)
        second.skill_button.click()
        self.assertTrue(reopen().skill_button.isChecked())
        self.assertEqual(self.prefs.value('chatRole'), 'skill')
        self.assertNotIn('不保存', Path(self.prefs.fileName()).read_text())

    def test_missing_skill_still_allows_original_and_restores_on_repair(self):
        c = self.panel
        root = self.enable_roles()
        (root / 'SKILL.md').unlink()
        c.skill_button.click()
        self.assertEqual(c.status.text(), '不可用')
        c.original_button.click()
        self.assertEqual(c.status.text(), '未加密')
        (root / 'SKILL.md').write_text('updated')
        (root / 'meta.json').write_text('{"version":"v25"}')
        c.skill_button.click()
        self.assertEqual(c.skill_button.text(), 'Skill v25')
        self.assertIn('7 字节', c.skill_button.toolTip())
        self.send.assert_not_called()

    def test_menu_escape_close_and_restore_visibility(self):
        p, c = self.pet, self.panel
        self.assertTrue(c.isVisible() and p.chat_action.isChecked())
        c.input.setPlainText('留在草稿区')
        QTest.keyClick(c.input, Qt.Key_Escape)
        self.assertFalse(c.isVisible() or p.chat_action.isChecked())
        self.assertFalse(self.prefs.value('showChat', type=bool))
        p.chat_action.trigger()
        self.assertEqual(c.input.toPlainText(), '留在草稿区')
        self.assertTrue(self.prefs.value('showChat', type=bool))
        c.findChild(QPushButton, 'close').click()
        self.assertFalse(c.isVisible() or p.chat_enabled)
        self.send.assert_not_called()

    def test_double_click_does_not_change_walking_preference(self):
        p = self.pet
        for enabled in (False, True):
            QTest.mouseDClick(p, Qt.LeftButton, Qt.NoModifier, QPoint(65, 60))
            self.assertEqual(p.chat.isVisible(), enabled)
            self.assertTrue(p.auto_walk)
        p.play('idle')
        initial = p.pos()
        for _ in range(140):
            p.advance()
        self.assertEqual(initial, p.pos())
        p.set_through(True)
        self.assertFalse(p.chat.isVisible())
        p.set_chat(True)
        self.assertFalse(p.through)

    def test_composition_return_and_shift_enter(self):
        c = self.panel
        self.app.sendEvent(c.input, QInputMethodEvent('ni', []))
        QTest.keyClick(c.input, Qt.Key_Return)
        self.send.assert_not_called()
        committed = QInputMethodEvent()
        committed.setCommitString('你好')
        self.app.sendEvent(c.input, committed)
        QTest.keyClick(c.input, Qt.Key_Return, Qt.ShiftModifier)
        c.input.insertPlainText('小铆')
        self.assertEqual(c.input.toPlainText(), '你好\n小铆')
        QTest.keyClick(c.input, Qt.Key_Return)
        QTest.keyClick(c.input, Qt.Key_Return)
        self.assertEqual(self.send.call_count, 1)
        self.assertEqual(c.pending, '你好\n小铆')
        c.client.partial.emit('临时内容')
        self.assertEqual(c.bubbles[-1].toPlainText(), '临时内容')
        self.assertFalse(c.history)
        c.client.answered.emit('<b>文字</b>')
        self.assertEqual(c.bubbles[-1].toPlainText(), '<b>文字</b>')
        self.assertEqual(list(c.history), [('你好\n小铆', '<b>文字</b>')])

    def test_empty_and_oversized_messages_stay_local(self):
        c = self.panel
        for value in (' ', 'x' * (MAX_INPUT + 1)):
            c.input.setPlainText(value)
            c.send()
            self.assertIsNone(c.pending)
            self.assertEqual(c.input.toPlainText(), value)
        self.send.assert_not_called()

    def test_stop_or_failure_returns_the_draft_and_clear_erases_it(self):
        c = self.panel
        c.input.setPlainText('再想想')
        c.send()
        c.client.partial.emit('尚未完成')
        c.send_button.click()
        self.assertFalse(c.bubbles or c.history or c.pending)
        self.assertEqual(c.input.toPlainText(), '再想想')
        c.send()
        c.client.failed.emit('请重试')
        self.assertEqual(c.input.toPlainText(), '再想想')
        self.assertEqual(c.notice.text(), '请重试')
        c.send()
        c.clear_button.click()
        self.assertFalse(c.pending or c.bubbles or c.history or c.input.toPlainText())
        self.assertFalse(c.input.document().isUndoAvailable())
        self.assertTrue(c.welcome.isVisible())

    def test_newest_exchanges_are_kept_only_in_memory(self):
        c = self.panel
        for n in range(HISTORY + 2):
            c.input.setPlainText('问题' + str(n))
            c.send()
            c.client.answered.emit('我的回答')
        self.pet.toggle_visible()
        self.assertFalse(c.isVisible())
        self.pet.summon()
        self.assertTrue(c.isVisible())
        self.assertEqual(len(c.bubbles), HISTORY * 2)
        self.assertEqual(c.history[0], ('问题2', '我的回答'))
        self.pet.save()
        self.assertEqual(set(self.prefs.allKeys()), {'anchor', 'scale', 'walk', 'showChat'})
        restored = Robot(self.prefs)
        self.addCleanup(restored.deleteLater)
        self.addCleanup(restored.tray.hide)
        self.addCleanup(restored.hide)
        restored.show()
        self.assertTrue(restored.chat.isVisible())
        self.assertFalse(restored.chat.history or restored.chat.bubbles)

    def test_scroll_follows_until_reader_scrolls_up(self):
        c = self.panel
        c.input.setPlainText('讲故事')
        c.send()
        c.client.partial.emit('橘子星' * 200)
        self.pump()
        bar = c.scroll.verticalScrollBar()
        self.assertGreater(bar.maximum(), 0)
        self.assertEqual(bar.value(), bar.maximum())
        bar.setValue(5)
        c.client.answered.emit('橘子星' * 300)
        self.pump()
        self.assertEqual(bar.value(), 5)

    def test_flight_temporarily_hides_chat_then_lands_with_it(self):
        p, c = self.pet, self.panel
        c.input.setPlainText('带我飞')
        origin = p.pos() + QPoint(86, 80)
        for kind, ms, offset in [(QEvent.MouseButtonPress, 100, 0),
                                 (QEvent.MouseMove, 143, -80),
                                 (QEvent.MouseButtonRelease, 191, -160)]:
            b = Qt.NoButton if kind == QEvent.MouseMove else Qt.LeftButton
            held = Qt.NoButton if kind == QEvent.MouseButtonRelease else Qt.LeftButton
            event = QMouseEvent(kind, QPointF(86, 80), QPointF(origin + QPoint(offset, 0)),
                                b, held, Qt.NoModifier)
            event.setTimestamp(ms)
            self.app.sendEvent(p, event)
        self.assertIsNotNone(p.flight)
        self.assertFalse(c.isVisible())
        p.land(p.flight.landing)
        self.assertTrue(c.isVisible() and p.area.contains(c.geometry()))
        self.assertEqual(c.input.toPlainText(), '带我飞')

    def test_corner_top_and_negative_monitor_placement(self):
        for area in (QRect(-1366, -75, 1366, 768), QRect(0, 27, 1600, 873)):
            for x in (0, area.width() // 2, area.width() - 192):
                for y in (0, 240, area.height() - 192):
                    pet = QRect(area.x() + x, area.y() + y, 192, 192)
                    rect = beside(pet, area)
                    self.assertTrue(area.contains(rect))
                    self.assertFalse(rect.intersects(pet))

    def test_input_mask_follows_the_tail_and_excludes_clear_corners(self):
        panel = self.panel
        area = QRect(0, 0, 1100, 860)
        for x in (10, 490, 962):
            panel.locate(QRect(x, 680, 128, 128), area)
            mask = panel.mask()
            self.assertTrue(mask.contains(panel.rect().center()))
            self.assertFalse(mask.contains(QPoint(0, 0)))
            self.assertFalse(mask.contains(QPoint(70, panel.height() - 4)))
            self.assertTrue(mask.contains(QPoint(panel.tail, panel.height() - 6)))
        panel.locate(QRect(490, 0, 128, 128), area)
        self.assertIsNone(panel.tail)
        self.assertFalse(panel.mask().contains(QPoint(panel.width() // 2, panel.height() - 6)))
