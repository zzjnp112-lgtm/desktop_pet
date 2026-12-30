"""Check the native X11 map state on a private display without a window manager."""

import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

import PySide6


def check_reopen():
    from PySide6.QtCore import QSettings, Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication

    from robot import Robot

    app = QApplication([])
    app.setQuitOnLastWindowClosed(False)
    settings = QSettings(str(Path.home() / 'desktop.ini'), QSettings.IniFormat)
    pet = Robot(settings)
    pet.show()
    for action in ('save', 'cancel', 'escape', 'close', 'reopen'):
        pet.companion.configure()
        dialog = pet.companion.dialog
        if not QTest.qWaitForWindowExposed(dialog, 1200):
            raise AssertionError(f'Settings window did not map before {action}')
        if action == 'save':
            dialog.save_button.click()
        elif action == 'escape':
            QTest.keyClick(dialog, Qt.Key_Escape)
        elif action == 'close':
            dialog.close()
        else:
            dialog.reject()
        app.processEvents()
        if dialog.isVisible():
            raise AssertionError(f'Settings still visible after {action}')
    for open_dialog in (pet.choose_skin, pet.edit_key):
        for action in ('reject', 'close', 'accept'):
            open_dialog()
            dialog = pet.settings_dialog
            if not QTest.qWaitForWindowExposed(dialog, 1200):
                raise AssertionError(f'{dialog.windowTitle()} did not map before {action}')
            getattr(dialog, action)()
            app.processEvents()
            if pet.settings_dialog is not None:
                raise AssertionError(f'Settings still open after {action}')
    pet.hide()
    pet.tray.hide()


@unittest.skipUnless(shutil.which('xvfb-run') and shutil.which('Xvfb'), 'Xvfb required')
class NativeDialog(unittest.TestCase):
    def test_settings_can_be_reopened_after_save_cancel_escape_and_close(self):
        with tempfile.TemporaryDirectory() as root:
            source = Path(__file__).resolve().parents[1]
            packages = Path(PySide6.__file__).parent.parent
            env = {'HOME': root, 'XDG_CONFIG_HOME': root, 'XDG_RUNTIME_DIR': root,
                   'QT_QPA_PLATFORM': 'xcb', 'LANG': 'C.UTF-8', 'PATH': os.environ['PATH'],
                   'PYTHONPATH': os.pathsep.join([str(source), str(packages)])}
            result = subprocess.run(['xvfb-run', '-a', '-s', '-screen 0 960x720x24 -nolisten tcp',
                                     sys.executable, '-B', __file__],
                                    env=env, capture_output=True, text=True, timeout=10)
            self.assertEqual(result.returncode, 0, result.stderr or result.stdout)


if __name__ == '__main__':
    check_reopen()
