"""Offline regression checks. Use Qt's offscreen plugin, never the user's desktop."""

import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

os.environ['QT_QPA_PLATFORM'] = 'offscreen'

from PySide6.QtCore import QPoint, QRect, QSize, QSettings
from PySide6.QtWidgets import QApplication, QMessageBox

from placement import corner, fit, place
from robot import Atlas, Robot, SCALES, UpdateInfo
from settings_view import SettingsDialog


class Screens(unittest.TestCase):
    screens = (QRect(0, 27, 2560, 1413), QRect(2560, 0, 3200, 2000))

    def test_virtual_gap_is_not_a_screen(self):
        origin, chosen = place(QPoint(650, 1800), 192, self.screens)
        self.assertEqual(origin, QPoint(650, 1248))
        self.assertEqual(chosen, self.screens[0])

    def test_drop_goes_to_the_monitor_under_the_hand(self):
        origin, chosen = place(QPoint(2480, 120), 192, self.screens, QPoint(2570, 180))
        self.assertEqual(chosen, self.screens[1])
        self.assertEqual(origin.x(), 2560)

    def test_missing_display_and_negative_coordinates(self):
        screens = [QRect(-1600, -400, 1600, 900)]
        origin, area = place(QPoint(3230, 1700), 192, screens)
        self.assertEqual(origin, QPoint(-192, 308))
        self.assertTrue(area.contains(QRect(corner(area, 320), corner(area, 320)+QPoint(319,319))))
        self.assertEqual(fit(QPoint(-1900, -450), area, 128), area.topLeft())


class Sprites(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_every_pose_has_solid_body_and_clear_corners(self):
        atlas = Atlas()
        for name, clip in atlas.clips.items():
            for index, ms in enumerate(clip['ms']):
                self.assertGreater(ms, 0)
                for scale in SCALES:
                    for left in (True, False):
                        pix, region = atlas.sprite(name, index, scale, left)
                        self.assertEqual(pix.width(), 64 * scale)
                        self.assertTrue(region.contains(QPoint(32*scale, 26*scale)))
                        self.assertFalse(region.contains(QPoint(0, 0)))
                        self.assertFalse(region.contains(QPoint(62*scale, 59*scale)))
                atlas.cache.clear()

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.prefs = QSettings(str(Path(self.dir.name)/'desktop.ini'), QSettings.IniFormat)
        self.pet = Robot(self.prefs)
        self.pet.layout_timer.stop()
        self.addCleanup(self.pet.tray.hide)
        self.addCleanup(self.pet.deleteLater)

    def test_stroll_stays_near_the_user_drop(self):
        p = self.pet
        p.area = QRect(0, 0, 1600, 900)
        p.anchor = QPoint(0, 500)
        p.move(p.anchor)
        for _ in range(10):
            p.stroll()
            self.assertEqual(p.clip, 'walk')
            for _ in range(40):
                p.advance()
                self.assertTrue(0 <= p.x() <= 120)
                self.assertEqual(p.y(), 500)
                if p.clip != 'walk':
                    break
            self.assertEqual(p.clip, 'idle')

    def test_confirmed_update_starts_download_when_check_thread_finished(self):
        info = UpdateInfo(
            '0.8.3',
            'https://github.com/zzjnp112-lgtm/desktop_pet/releases/download/v0.8.3/xiaomao-windows-installer.exe',
            'a' * 64,
            'https://github.com/zzjnp112-lgtm/desktop_pet/releases/tag/v0.8.3',
            '',
        )
        with patch.object(self.pet, '_show_update_message', return_value=QMessageBox.Yes), \
                patch.object(self.pet, '_start_update_download') as start:
            self.pet.update_thread = None
            self.pet._update_checked(info)
        start.assert_called_once_with(info)

    def test_failed_installer_launch_can_retry_without_losing_the_download(self):
        installer = Path(self.dir.name) / 'xiaomao-windows-installer.exe'
        with patch('robot.QProcess.startDetached', side_effect=(False, True)) as start, \
                patch.object(self.pet, '_show_update_message', return_value=QMessageBox.Retry), \
                patch('robot.QApplication.quit') as quit:
            self.pet._update_downloaded(str(installer))
        self.assertEqual(start.call_count, 2)
        quit.assert_called_once_with()
        self.assertEqual(self.pet.update_installer_path, installer)

    def test_failed_installer_launch_keeps_the_download_for_manual_recovery(self):
        installer = Path(self.dir.name) / 'xiaomao-windows-installer.exe'
        with patch('robot.QProcess.startDetached', return_value=False), \
                patch.object(self.pet, '_show_update_message', return_value=QMessageBox.Cancel) as message, \
                patch('robot.QApplication.quit') as quit:
            self.pet._update_downloaded(str(installer))
        quit.assert_not_called()
        self.assertEqual(self.pet.update_installer_path, installer)
        self.assertEqual(message.call_count, 2)

    def test_update_dialog_position_prefers_above_the_pet(self):
        self.pet.area = QRect(0, 0, 1200, 800)
        with patch.object(self.pet, 'geometry', return_value=QRect(500, 400, 100, 100)):
            position = self.pet._update_dialog_position(QSize(300, 180))
        self.assertEqual(position, QPoint(399, 208))

    def test_update_dialog_position_falls_below_when_pet_is_at_top(self):
        self.pet.area = QRect(0, 0, 1200, 800)
        with patch.object(self.pet, 'geometry', return_value=QRect(500, 10, 100, 100)):
            position = self.pet._update_dialog_position(QSize(300, 180))
        self.assertEqual(position, QPoint(399, 121))

    def test_settings_hub_reflects_saved_options(self):
        dialog = SettingsDialog(self.pet)
        self.addCleanup(dialog.deleteLater)
        self.assertEqual(dialog.chat.isChecked(), self.pet.chat_enabled)
        self.assertEqual(dialog.walk.isChecked(), self.pet.auto_walk)
        self.assertEqual(dialog.bubbles.isChecked(),
                         self.prefs.value('reactionBubbles', True, type=bool))
        self.assertEqual(dialog.scale.currentData(), self.pet.scale)
        self.assertEqual(dialog.provider.currentData(), self.pet.provider)
        self.assertIn('Windows 版本', dialog.version_label.text())
        self.assertIn('尚未检查更新', dialog.update_status_label.text())

    def test_gesture_and_forced_sleep(self):
        p = self.pet
        p.toggle_nap()
        for _ in range(20):
            p.advance()
        self.assertEqual(p.clip, 'sleep')
        p.greet()
        self.assertEqual(p.clip, 'wave')
        for _ in p.atlas.clips['wave']['ms']:
            p.advance()
        self.assertEqual(p.clip, 'idle')
        p.play('lift')
        for _ in range(13):
            p.advance()
        self.assertEqual(p.clip, 'lift')
        p.play('land')
        for _ in p.atlas.clips['land']['ms']:
            p.advance()
        self.assertEqual(p.clip, 'idle')

    def test_size_keeps_feet_and_saves_options(self):
        p = self.pet
        p.areas = [QRect(0, 0, 1280, 800)]
        p.move(300,300)
        old = p.pos()+QPoint(96,180)
        p.change_size(4)
        self.assertEqual(old, p.pos()+QPoint(128,240))
        p.set_walking(False)
        self.assertEqual(self.prefs.value('scale',type=int),4)
        self.assertEqual(self.prefs.value('anchor'),p.pos())
        self.assertFalse(self.prefs.value('walk',type=bool))


if __name__ == '__main__':
    unittest.main()
