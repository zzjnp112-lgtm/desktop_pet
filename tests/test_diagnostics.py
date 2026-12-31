"""Check that troubleshooting reports are useful and redacted."""

import os
import unittest

os.environ['QT_QPA_PLATFORM'] = 'offscreen'

from PySide6.QtWidgets import QApplication

from diagnostics import build_report


class Preferences:
    def value(self, key, default='', type=str):
        return {'updateStatus': '已检查：当前是最新版本', 'updateStatusAt': '2026-12-31 12:00'}.get(key, default)


class Provider:
    value = 'codex'


class Pet:
    prefs = Preferences()
    provider = Provider()


class Diagnostics(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_report_contains_runtime_facts_without_private_content(self):
        report = build_report(Pet(), 'Windows 0.9.10')
        self.assertIn('版本 Windows 0.9.10', report)
        self.assertIn('聊天服务 codex', report)
        self.assertIn('已检查：当前是最新版本', report)
        self.assertIn('不包含密钥、聊天内容、记忆本内容或 Skill 原文', report)
        self.assertNotIn('sk-', report)
