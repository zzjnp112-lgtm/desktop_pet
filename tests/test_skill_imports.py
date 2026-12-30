"""Dialog and network behavior for private, non-executable skill snapshots."""

from dataclasses import replace
import json
import os
from pathlib import Path
import stat
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile, ZipInfo

os.environ['QT_QPA_PLATFORM'] = 'offscreen'

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication

from chat_api import MAX_SKILL_BYTES, Provider, Role, SKILL_CONTEXT
from robot import Robot
from skill_imports import Imported, SkillLibrary, review
from user_store import LocalError


class SkillFiles(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.prefs = QSettings(str(self.root / 'desktop.ini'), QSettings.IniFormat)
        self.library = SkillLibrary(self.prefs)

    def test_import_text_folders_and_nested_archives_do_not_extract_files(self):
        entry = self.root / 'SKILL.md'
        original = '---\nname: 星星\n---\n你好\n末尾。'
        entry.write_text(original)
        self.assertEqual(review(entry).name, '星星')
        self.assertEqual(review(self.root).text, original)
        (self.root / 'manifest.json').write_text('{"entrypoints":{"default":"SKILL.md"}}')
        (self.root / 'meta.json').write_text('{"name":"星际助手","version":"v25"}')
        data = review(self.root)
        self.assertEqual((data.name, data.version, data.size), ('星际助手', 'v25', len(original.encode())))
        for ext in ('.zip', '.skill'):
            archive = self.root / ('package' + ext)
            with ZipFile(archive, 'w') as z:
                for name in ('manifest.json', 'meta.json', 'SKILL.md'):
                    z.write(self.root / name, 'package/role/' + name)
                z.writestr('package/role/other.txt', 'never import this')
            self.assertEqual(review(archive), data)
            self.assertFalse((self.root / 'package').exists())

    def test_invalid_packages_and_link_entries_are_rejected(self):
        entry = self.root / 'SKILL.md'
        for raw in (b'', b'\xff', b' \r\n ', b'a\x00b', b'a' * (MAX_SKILL_BYTES + 1)):
            entry.write_bytes(raw)
            with self.assertRaises(LocalError):
                review(entry)
        entry.write_text('test')
        (self.root / 'manifest.json').write_text('{"entrypoints":{"default":"other.md"}}')
        with self.assertRaises(LocalError):
            review(self.root)
        symlink = self.root / 'link.md'
        symlink.symlink_to(entry)
        with self.assertRaises(LocalError):
            review(symlink)
        archive = self.root / 'bad.zip'
        for names in (['README.md'], ['one/SKILL.md', 'two/SKILL.md'],
                      ['../SKILL.md'], ['/SKILL.md'], ['SKILL.md', 'a/../../b.txt']):
            with ZipFile(archive, 'w') as z:
                for item in names:
                    z.writestr(item, 'test')
            with self.assertRaises(LocalError):
                review(archive)
        with ZipFile(archive, 'w') as z:
            info = ZipInfo('SKILL.md')
            info.external_attr = (stat.S_IFLNK | 0o644) << 16
            z.writestr(info, '/unavailable')
        with self.assertRaises(LocalError):
            review(archive)
        self.assertFalse(self.library.root.exists())

    def test_snapshots_are_private_and_integrity_checked(self):
        data = Imported('星星', '示例原文')
        self.library.add(data)
        path = self.library.root / (data.key + '.json')
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.library.read(data.key), data)
        for dup in (data, replace(data, name='改名'), replace(data, text='改文')):
            with self.assertRaises(LocalError):
                self.library.add(dup)
        path.write_text(path.read_text().replace('示例原文', '内容已变更'))
        with self.assertRaises(LocalError):
            self.library.read(data.key)
        with self.assertRaises(LocalError):
            self.library.remove('../unrelated')
        self.library.remove(data.key)
        self.assertFalse(path.exists())


class SkillWindows(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.prefs = QSettings(str(self.root / 'desktop.ini'), QSettings.IniFormat)
        self.path = self.root / 'later.md'
        self.path.write_text('# 小星\n测试原文。\n')
        self.settings = self.root / 'chat.json'
        self.pet = self.make()
        self.chat = self.pet.chat

    def make(self):
        p = Robot(self.prefs)
        self.addCleanup(p.deleteLater)
        self.addCleanup(p.tray.hide)
        self.addCleanup(p.hide)
        p.show()
        p.set_chat(True)
        self.app.processEvents()
        return p

    def import_file(self):
        self.pet.manage_skills(self.path)
        d = self.pet.settings_dialog
        self.assertEqual(d.preview.toPlainText(), self.path.read_text())
        d.use.click()
        self.assertIsNone(self.pet.settings_dialog)
        return self.pet.skills.selected

    def test_cancel_no_copy_and_both_providers_send_only_reviewed_snapshot(self):
        c = self.chat
        with patch.object(c.client.network, 'post') as post:
            self.chat.manage_button.click()
            self.pet.settings_dialog.stage(self.path)
            self.pet.settings_dialog.reject()
            self.assertFalse(self.pet.skills.keys())
            self.pet.manage_skills(self.path)
            original = self.path.read_text()
            self.path.write_text('different after preview')
            self.pet.settings_dialog.use.click()
            self.assertEqual(c.role, Role.SKILL)
            self.assertTrue(self.pet.uses_skill())
            self.assertFalse(self.settings.exists())
            post.assert_not_called()
            with patch.dict(os.environ, {'OPENAI_API_KEY': 'dummy', 'DEEPSEEK_API_KEY': 'other'}):
                for api in Provider:
                    self.pet.select_provider(api)
                    c.input.setPlainText('测试')
                    c.send()
                    payload = json.loads(post.call_args.args[1])
                    self.assertEqual(payload['instructions'], SKILL_CONTEXT + '\n\n' + original)
                    c.clear()
        new = self.make()
        self.assertEqual(new.chat.role, Role.SKILL)
        self.assertEqual(new.skills.selected, self.pet.skills.selected)
        self.assertFalse(new.chat.history)

    def test_configured_skill_new_roles_and_original_keep_their_own_context(self):
        self.settings.write_text(json.dumps(dict(codex_base_url='https://example.invalid',
                                                 skill_dir=str(self.root))))
        config = self.settings.read_bytes()
        (self.root / 'SKILL.md').write_text('configured text')
        (self.root / 'manifest.json').write_text('{"entrypoints":{"default":"SKILL.md"}}')
        (self.root / 'meta.json').write_text('{"version":"v24"}')
        c, p = self.chat, self.pet
        c.show_profile()
        c.select_role(Role.SKILL)
        c.input.setPlainText('configured draft')
        alpha = self.import_file()
        self.assertFalse(c.input.toPlainText())
        c.invite('alpha topic')
        with patch.object(c.client, 'send'):
            c.input.setPlainText('alpha question')
            c.send()
            c.client.answered.emit('alpha answer')
            c.input.setPlainText('alpha pending')
            c.send()
            c.client.partial.emit('partial')
            self.path.write_text('# 小月\n第二个角色')
            beta = self.import_file()
        self.assertNotEqual(alpha, beta)
        self.assertFalse(c.pending or c.input.toPlainText() or c.history)
        c.input.setPlainText('beta draft')
        p.choose_role(Role.SKILL, alpha)
        self.assertEqual(c.input.toPlainText(), 'alpha pending')
        self.assertEqual(c.history, [('alpha question', 'alpha answer')])
        p.choose_role(Role.SKILL, '')
        self.assertEqual(c.input.toPlainText(), 'configured draft')
        self.assertEqual(c.skill_button.text(), 'Skill v24')
        p.choose_role(Role.SKILL, beta)
        self.assertEqual(c.input.toPlainText(), 'beta draft')
        p.choose_role(Role.XIAOMAO)
        self.assertFalse(c.input.toPlainText() or c.history)
        self.assertEqual(self.settings.read_bytes(), config)

    def test_forget_requires_confirmation_and_only_deletes_the_copy(self):
        p = self.pet
        key = self.import_file()
        p.skills_action.trigger()
        d = p.settings_dialog
        d.remove.click()
        self.assertTrue(d.isVisible() and key in p.skills.keys())
        d.remove.click()
        self.assertFalse(p.skills.keys() or p.skills.selected)
        self.assertIs(p.chat.role, Role.XIAOMAO)
        self.assertTrue(self.path.exists())
        self.assertFalse(self.make().uses_skill())
