"""Private notes, explicit sharing, editable reminders and refusal to overwrite broken files."""

from datetime import datetime, timedelta
import json
import os
from pathlib import Path
import stat
import tempfile
import unittest
from unittest.mock import patch

os.environ['QT_QPA_PLATFORM'] = 'offscreen'

from PySide6.QtCore import QDateTime, QSettings
from PySide6.QtWidgets import QApplication

from chat_api import Provider
from notebook import Category, MAX_SHARED, MAX_TEXT, Notebook
from robot import Robot
from user_store import LocalError


class Storage(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.prefs = QSettings(str(self.root / 'desktop.ini'), QSettings.IniFormat)
        self.book = Notebook(self.prefs)

    def test_changes_survive_restart_and_sharing_is_per_note_per_provider(self):
        self.assertFalse(self.book.auto)
        self.assertFalse(self.book.path.exists())
        a = self.book.put(Category.HABIT, '我每天晚上跑步')
        b = self.book.put(Category.LIKE, '我不太喜欢甜食', shared=('codex',))
        self.book.set_auto(True)
        self.assertEqual(stat.S_IMODE(self.book.path.stat().st_mode), 0o600)
        read = Notebook(self.prefs)
        self.assertTrue(read.auto)
        self.assertEqual(read.notes, [b, a])
        self.assertEqual(read.matching(' 晚 上 ', Category.HABIT), [a])
        self.assertEqual(read.matching('跑步', Category.LIKE), [])
        self.assertNotIn(a.text, read.instructions(Provider.CODEX))
        self.assertIn(b.text, read.instructions(Provider.CODEX))
        self.assertFalse(read.instructions(Provider.DEEPSEEK))
        read.put(Category.LIKE, '我喜欢酸奶', key=b.key, shared=('deepseek',))
        self.assertFalse(read.instructions(Provider.CODEX))
        self.assertIn('我喜欢酸奶', read.instructions(Provider.DEEPSEEK))
        read.remove(b.key)
        self.assertEqual(Notebook(self.prefs).notes, [a])
        read.clear()
        self.assertFalse(Notebook(self.prefs).notes)

    def test_pending_notices_are_delivered_in_order_and_rescheduling_rearms_only_that_note(self):
        now = datetime(2028, 3, 1, 14)
        first_time = int(now.timestamp()) + 60
        first = self.book.put(Category.EVENT, '复盘', due=first_time, now=now)
        second = self.book.put(Category.EVENT, '喝茶', due=first_time + 30, now=now)
        self.assertIsNone(self.book.next_due(now))
        late = now + timedelta(minutes=2)
        self.assertEqual(self.book.next_due(late), first)
        self.book.delivered(first)
        read = Notebook(self.prefs)
        self.assertEqual(read.next_due(late), second)
        edited = read.put(Category.EVENT, '复盘完成', key=first.key, due=first_time, now=late)
        self.assertTrue(edited.notified)
        later = read.put(Category.EVENT, '复盘', key=edited.key, due=first_time + 90, now=late)
        self.assertFalse(later.notified)
        read.delivered(first)
        self.assertEqual(read.get(first.key), later)
        read.remove(second.key)
        self.assertIsNone(read.next_due(late))
        self.assertEqual(read.next_due(late + timedelta(minutes=1)), later)

    def test_validation_rejects_duplicates_sensitive_data_invalid_edits_and_past_reminders(self):
        item = self.book.put(Category.LIKE, '我喜欢 Qt。', shared=('codex',))
        for text in ['我喜欢qt', '  ', '...', '第一行\n第二行', '记' * (MAX_TEXT + 1),
                     '新密码', 'API_KEY', '验证码', '密钥', 'access token']:
            with self.subTest(text=text), self.assertRaises(LocalError):
                self.book.put(Category.EVENT, text)
        with self.assertRaises(LocalError):
            self.book.put(Category.EVENT, '喝水', due=1)
        with self.assertRaises(LocalError):
            self.book.put(Category.LIKE, '我喜欢下雨', key='missing')
        self.assertEqual(Notebook(self.prefs).notes, [item])

    def test_storage_limits_do_not_evict_or_silently_change_other_notes(self):
        for index in range(MAX_SHARED):
            self.book.put(Category.LIKE, f'演示 {index}', shared=('codex',))
        with self.assertRaises(LocalError):
            self.book.put(Category.HABIT, '不应保存', shared=('codex',))
        self.book.put(Category.LIKE, '另一家', shared=('deepseek',))
        with patch('notebook.MAX_NOTES', MAX_SHARED + 1), self.assertRaises(LocalError):
            self.book.put(Category.HABIT, '超出容量')
        self.assertEqual(len(Notebook(self.prefs).notes), MAX_SHARED + 1)

    def test_corrupt_versions_and_links_do_not_leak_data_or_allow_overwriting(self):
        self.book.put(Category.HABIT, '饭后散步')
        data = json.loads(self.book.path.read_text())
        row = data['notes'][0]
        for raw in [b'\xff', b'{', b'{}', b'{"format":2,"notes":[]}', b'x' * (512 * 1024 + 1),
                    json.dumps(dict(data, notes=[row, row])).encode(),
                    json.dumps(dict(data, notes=[dict(row, shared=['all'])])).encode(),
                    json.dumps(dict(data, notes=[dict(row, due='bad')])).encode()]:
            self.book.path.write_bytes(raw)
            read = Notebook(self.prefs)
            self.assertTrue(read.error)
            self.assertFalse(read.notes)
            with self.assertRaises(LocalError):
                read.put(Category.EVENT, '不能覆盖')
            with self.assertRaises(LocalError):
                read.clear()
            self.assertEqual(read.path.read_bytes(), raw)
        backup = self.root / 'copy'
        backup.write_text(json.dumps(data))
        self.book.path.unlink()
        self.book.path.symlink_to(backup)
        self.assertTrue(Notebook(self.prefs).error)

    def test_failed_writes_leave_the_previous_copy_in_memory_and_on_disk(self):
        original = self.book.put(Category.HABIT, '早起')
        with patch('user_store.os.replace', side_effect=PermissionError), self.assertRaises(LocalError):
            self.book.clear()
        self.assertEqual([original], self.book.notes)
        self.assertEqual([original], Notebook(self.prefs).notes)
        self.assertFalse(list(self.root.glob('.xiaomao-*')))


class MemoryEditor(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setQuitOnLastWindowClosed(False)

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        prefs = QSettings(str(Path(temp.name) / 'desktop.ini'), QSettings.IniFormat)
        self.pet = pet = Robot(prefs)
        self.addCleanup(pet.deleteLater)
        self.addCleanup(pet.tray.hide)
        self.addCleanup(pet.hide)
        pet.show()
        pet.companion.timer.stop()
        pet.set_chat(True)
        self.book = pet.notebook
        self.panel = pet.chat

    def test_add_edit_search_and_clear_with_a_separate_confirmation(self):
        self.panel.memory_button.click()
        dialog = self.pet.settings_dialog
        dialog.add_button.click()
        dialog.editor.setText('我的习惯')
        dialog.category.setCurrentText('习惯')
        dialog.codex.click()
        dialog.save.click()
        first = self.book.notes[0]
        self.assertEqual(self.panel.memory_button.text(), '附带 1 条记忆')
        self.assertEqual(first.shared, ('codex',))
        dialog.auto.click()
        self.assertTrue(Notebook(self.pet.prefs).auto)
        dialog.add_button.click()
        self.assertFalse(dialog.codex.isChecked())
        dialog.editor.setText('看电影')
        dialog.remind.click()
        when = QDateTime.currentDateTime().addSecs(7200)
        dialog.due.setDateTime(when)
        dialog.save.click()
        self.assertEqual(self.book.notes[0].due, when.toSecsSinceEpoch())
        self.assertEqual(dialog.list.count(), 2)
        dialog.search.setText('习惯')
        self.assertEqual(dialog.list.count(), 1)
        self.assertEqual(dialog.key, first.key)
        dialog.editor.setText('早上散步')
        dialog.codex.click()
        dialog.deepseek.click()
        dialog.save.click()
        self.assertEqual(dialog.key, first.key)
        self.assertEqual(self.book.get(first.key).shared, ('deepseek',))
        self.assertEqual(self.panel.memory_button.text(), '记忆本')
        dialog.filters.setCurrentText('习惯')
        self.assertEqual(dialog.list.count(), 1)
        dialog.delete.click()
        self.assertIn('确认删除', dialog.save.text())
        dialog.cancel.click()
        self.assertEqual(len(self.book.notes), 2)
        dialog.clear_all.click()
        self.assertIn('2 条', dialog.warning.text())
        self.assertEqual(len(self.book.notes), 2)
        dialog.save.click()
        self.assertFalse(self.book.notes)
        self.assertFalse(dialog.key)
        dialog.close_button.click()
        self.assertIsNone(self.pet.settings_dialog)

    def test_forget_selects_unique_matches_and_never_confirms_on_its_own(self):
        a = self.book.put(Category.LIKE, '我喜欢茶')
        b = self.book.put(Category.LIKE, '我喜欢苹果茶')
        self.pet.open_notebook(query='茶', deleting=True)
        dialog = self.pet.settings_dialog
        self.assertEqual(dialog.list.count(), 2)
        self.assertFalse(dialog.operation)
        dialog.reject()
        self.pet.open_notebook(query='苹果茶', deleting=True)
        dialog = self.pet.settings_dialog
        self.assertEqual(dialog.key, b.key)
        self.assertEqual(dialog.operation, 'remove')
        dialog.reject()
        self.assertEqual(self.book.notes, [b, a])
        self.pet.open_notebook(query='苹果茶', deleting=True)
        self.pet.settings_dialog.save.click()
        self.assertEqual(self.book.notes, [a])
        self.pet.settings_dialog.reject()

    def test_validation_preserves_draft_and_corrupt_file_remains_read_only(self):
        self.pet.open_notebook()
        dialog = self.pet.settings_dialog
        dialog.editor.setText('我的密码')
        dialog.save.click()
        self.assertTrue(dialog.warning.isVisible())
        self.assertEqual(dialog.editor.text(), '我的密码')
        self.assertFalse(self.book.path.exists())
        dialog.reject()
        self.book.path.write_text('broken')
        self.book.reload()
        self.pet.open_notebook()
        dialog = self.pet.settings_dialog
        self.assertTrue(dialog.warning.isVisible())
        self.assertFalse(dialog.save.isEnabled())
        self.assertFalse(dialog.clear_all.isEnabled())
        self.assertEqual(self.book.path.read_text(), 'broken')
        dialog.reject()
