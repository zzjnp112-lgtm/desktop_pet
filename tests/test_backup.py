"""Verify portable backups exclude secrets and reject unsafe archive paths."""

import json
from pathlib import Path
import tempfile
import unittest
import zipfile

from PySide6.QtCore import QSettings

from backup import export_backup, import_backup
from user_store import LocalError


class Backup(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.root = Path(self.folder.name)
        self.prefs = QSettings(str(self.root / 'desktop.ini'), QSettings.IniFormat)
        self.prefs.setValue('scale', 4)
        self.prefs.setValue('deepseekKeySaved', True)
        self.prefs.sync()
        (self.root / 'chat.json').write_text(json.dumps({
            'codex_base_url': 'https://example.test/v1',
            'api_key': 'sk-secret',
            'skill_dir': '/home/private/skill',
        }), encoding='utf-8')
        (self.root / 'memories.json').write_text('{"format":1,"notes":[]}', encoding='utf-8')
        (self.root / 'imported-skills').mkdir()
        (self.root / 'imported-skills' / ('a' * 64 + '.json')).write_text(
            '{"name":"角色","text":"只读文本","version":"v24"}', encoding='utf-8')
        self.addCleanup(self.folder.cleanup)

    def test_export_redacts_credentials_and_imports_user_files(self):
        backup = self.root / 'backup.xiaomao'
        export_backup(self.prefs, backup)
        with zipfile.ZipFile(backup) as archive:
            names = set(archive.namelist())
            chat = archive.read('chat.json').decode()
        self.assertIn('desktop.ini', names)
        self.assertNotIn('sk-secret', chat)
        self.assertNotIn('/home/private/skill', chat)
        target = Path(self.folder.name) / 'restored'
        target.mkdir()
        restored = QSettings(str(target / 'desktop.ini'), QSettings.IniFormat)
        import_backup(restored, backup)
        self.assertTrue((target / 'memories.json').exists())
        self.assertTrue((target / 'imported-skills' / ('a' * 64 + '.json')).exists())
        self.assertFalse('api_key' in (target / 'chat.json').read_text(encoding='utf-8'))

    def test_import_rejects_parent_paths(self):
        bad = self.root / 'bad.xiaomao'
        with zipfile.ZipFile(bad, 'w') as archive:
            archive.writestr('../desktop.ini', 'bad')
        with self.assertRaises(LocalError):
            import_backup(self.prefs, bad)
