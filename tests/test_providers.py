"""Keep the choice of API and its secrets independent of desktop preferences and roles."""

import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

os.environ['QT_QPA_PLATFORM'] = 'offscreen'

from PySide6.QtCore import QSettings, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLineEdit

from chat_api import ChatError, DEEPSEEK_API, Provider, connection
from model_keys import DeepSeekKey
from robot import Robot


class Providers(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.settings = Path(tmp.name) / 'chat.json'
        self.prefs = QSettings(str(self.settings.with_name('desktop.ini')), QSettings.IniFormat)
        env = patch.dict(os.environ, HOME=tmp.name, clear=True)
        env.start()
        self.addCleanup(env.stop)

    def show_pet(self):
        pet = Robot(self.prefs)
        self.addCleanup(pet.deleteLater)
        self.addCleanup(pet.tray.hide)
        self.addCleanup(pet.hide)
        pet.show()
        self.app.processEvents()
        return pet

    def test_default_and_unknown_provider_use_codex_even_with_a_deepseek_key(self):
        os.environ['DEEPSEEK_API_KEY'] = 'example'
        self.assertIs(Provider.load(self.prefs), Provider.CODEX)
        self.prefs.setValue('chatProvider', 'unavailable')
        pet = self.show_pet()
        self.assertIs(pet.provider, Provider.CODEX)
        with self.assertRaisesRegex(ChatError, 'OPENAI_API_KEY'):
            connection(self.settings)
        self.assertIsNone(pet.chat)
        with patch('model_keys._keyring') as keyring, patch('chat_api.connection') as network:
            pet.provider_actions[Provider.DEEPSEEK].trigger()
            self.assertIsNone(pet.chat)
            pet.set_chat(True)
            self.assertTrue(pet.chat.provider_buttons[Provider.DEEPSEEK].isChecked())
            keyring.assert_not_called()
            network.assert_not_called()

    def test_deepseek_endpoint_is_fixed_and_ignores_codex_and_other_environment_settings(self):
        self.settings.write_text(json.dumps({'codex_base_url': 'https://unused.invalid',
                                             'skill_dir': '/role'}))
        os.environ.update(DEEPSEEK_BASE_URL='http://unused.invalid', OPENAI_API_KEY='unused',
                          DEEPSEEK_API_KEY='for-deepseek', OPENAI_BASE_URL='https://elsewhere.invalid')
        with patch('chat_api._codex') as other:
            result = connection(self.settings, Provider.DEEPSEEK)
            other.assert_not_called()
        self.assertEqual(DEEPSEEK_API, 'https://api.deepseek.com')
        self.assertEqual(result.base, DEEPSEEK_API)
        self.assertEqual(result.key, 'for-deepseek')
        self.assertNotIn(result.key, repr(result))
        self.assertEqual(result.skill_dir, '/role')
        for invalid in ('', ' ', 'a b', 'secret\ninvalid', '密钥'):
            with self.assertRaises(ChatError):
                connection(self.settings, Provider.DEEPSEEK, invalid)

    def test_missing_key_returns_question_without_sending_or_using_codex(self):
        os.environ['OPENAI_API_KEY'] = 'other-service'
        pet = self.show_pet()
        pet.set_chat(True)
        panel = pet.chat
        panel.provider_buttons[Provider.DEEPSEEK].click()
        panel.input.setPlainText('暂存')
        with patch.object(panel.client.network, 'post') as post:
            panel.send()
            post.assert_not_called()
        self.assertEqual(panel.input.toPlainText(), '暂存')
        self.assertIn('填写密钥', panel.notice.text())
        self.assertFalse(panel.pending or panel.bubbles)
        panel.key_button.click()
        dialog = pet.settings_dialog
        self.assertTrue(dialog.isModal())
        self.assertEqual(dialog.editor.echoMode(), QLineEdit.Password)
        self.assertFalse(dialog.remember.isChecked() or dialog.save.isEnabled())
        dialog.editor.setText('only-this-run')
        dialog.save.click()
        self.assertIsNone(pet.settings_dialog)
        self.assertEqual(panel.key_button.text(), '密钥设置')
        self.assertFalse(panel.notice.isVisible())
        self.assertEqual(panel.input.toPlainText(), '暂存')
        self.assertEqual(pet.deepseek_key.resolve(), 'only-this-run')
        self.assertFalse(DeepSeekKey(self.prefs).resolve())
        self.assertNotIn('only-this-run', Path(self.prefs.fileName()).read_text())
        self.assertFalse(self.settings.exists())

    def test_key_dialog_cancel_invalid_value_and_deliberate_forget(self):
        pet = self.show_pet()
        pet.deepseek_key.store('example', False)
        pet.key_action.trigger()
        dialog = pet.settings_dialog
        self.assertTrue(pet.companion.blocked())
        self.assertFalse(dialog.editor.text())
        dialog.editor.setText('two words')
        dialog.save.click()
        self.assertTrue(dialog.warning.isVisible())
        self.assertEqual(pet.deepseek_key.resolve(), 'example')
        dialog.editor.setText('temporary')
        dialog.remove.click()
        QTest.keyClick(dialog, Qt.Key_Escape)
        self.assertEqual(pet.deepseek_key.resolve(), 'example')
        pet.key_action.trigger()
        other = pet.settings_dialog
        self.assertFalse(other.editor.text())
        other.remove.click()
        other.remove.click()
        self.assertFalse(pet.deepseek_key.resolve())
        self.assertIsNone(pet.settings_dialog)
        self.assertIs(pet.provider, Provider.CODEX)

    def test_keyring_write_error_keeps_the_current_key_and_allows_a_session_only_retry(self):
        pet = self.show_pet()
        pet.deepseek_key.store('old', False)
        pet.edit_key()
        dialog = pet.settings_dialog
        dialog.editor.setText('new-value')
        dialog.remember.setChecked(True)
        dialog.save.click()
        self.assertTrue(dialog.warning.isVisible())
        self.assertNotIn('new-value', dialog.warning.text())
        self.assertFalse(pet.deepseek_key.saved)
        self.assertEqual(pet.deepseek_key.resolve(), 'old')
        dialog.remember.setChecked(False)
        dialog.save.click()
        self.assertEqual(pet.deepseek_key.resolve(), 'new-value')

    def test_keyring_precedence_no_fallback_and_scoped_removal(self):
        os.environ['DEEPSEEK_API_KEY'] = 'env'
        key = DeepSeekKey(self.prefs)
        self.assertEqual(key.resolve(), 'env')
        with patch('model_keys._keyring') as ring:
            key.store('ring-example', True)
            ring.assert_called_once_with('store', 'ring-example')
            self.assertNotIn('ring-example', Path(self.prefs.fileName()).read_text())
            ring.return_value = None
            with self.assertRaisesRegex(ChatError, '重新设置'):
                key.resolve()
            ring.return_value = 'ring-example'
            self.assertEqual(DeepSeekKey(self.prefs).resolve(), 'ring-example')
            key.store('app', False)
            self.assertEqual(key.resolve(), 'app')
            ring.side_effect = ChatError('locked')
            with self.assertRaises(ChatError):
                key.forget()
            self.assertTrue(key.saved)
            self.assertEqual(key.resolve(), 'app')
            ring.side_effect = None
            key.forget()
            ring.assert_called_with('remove')
        self.assertFalse(key.saved)
        self.assertEqual(key.resolve(), 'env')
