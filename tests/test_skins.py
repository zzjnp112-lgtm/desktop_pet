"""Exercise every built-in outfit without a desktop, model service or drawing tools."""

import os
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

os.environ['QT_QPA_PLATFORM'] = 'offscreen'

from PySide6.QtCore import QPoint, QRect, QSettings, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from chat_api import Provider
from placement import dialog_position
from robot import Robot
from skins import ASSETS, Atlas, SKINS


class Outfits(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_full_pose_sets_with_mirrored_masks_and_clear_corners(self):
        baseline = Atlas()
        portraits = []
        for key in SKINS:
            atlas = Atlas(key)
            self.assertEqual(atlas.clips, baseline.clips)
            portrait = atlas.sprite('idle', 0, 1, False)[0].toImage()
            self.assertNotIn(portrait, portraits)
            portraits.append(portrait)
            for clip, info in atlas.clips.items():
                for index in range(len(info['ms'])):
                    for left in (False, True):
                        with self.subTest(key=key, clip=clip, index=index, left=left):
                            image, region = atlas.sprite(clip, index, 1, left)
                            self.assertEqual(image.width(), 64)
                            self.assertTrue(region.contains(QPoint(32, 26)))
                            self.assertFalse(region.contains(QPoint(0, 0)))
                            self.assertFalse(region.contains(QPoint(62, 59)))
                            if clip == 'fly':
                                self.assertTrue(QRect(1, 1, 62, 62).contains(region.boundingRect()))
                            if left:
                                front = atlas.sprite(clip, index, 1, False)[0]
                                self.assertEqual(front.toImage().mirrored(True, False), image.toImage())

    def test_neutral_gaze_matches_the_skin_in_all_open_poses(self):
        for key in SKINS:
            atlas = Atlas(key)
            for clip in ('idle', 'walk'):
                for index, position in enumerate(atlas.clips[clip]['eyes']):
                    if not position:
                        continue
                    x, y, gaze = position
                    sheet = atlas.sprite(clip, index, 1, False)[0]
                    interior = sheet.copy(x, y, 30, 14).toImage()
                    tile = atlas.eyes[0].copy(90, (5 * gaze + 2) * 14, 30, 14).toImage()
                    self.assertEqual(interior, tile.convertToFormat(interior.format()),
                                     (key, clip, index))


class Fitting(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.prefs = QSettings(str(self.root / 'desktop.ini'), QSettings.IniFormat)
        self.pet = self.spawn()

    def spawn(self):
        pet = Robot(self.prefs)
        self.addCleanup(pet.deleteLater)
        self.addCleanup(pet.tray.hide)
        self.addCleanup(pet.hide)
        pet.show()
        self.app.processEvents()
        return pet

    def open(self):
        self.pet.skin_action.trigger()
        self.app.processEvents()
        return self.pet.settings_dialog

    def test_trial_is_reversible_on_escape_cancel_close_and_hiding_the_pet(self):
        p = self.pet
        for how in ('escape', 'cancel', 'close', 'hide'):
            p.show()
            d = self.open()
            self.assertTrue(d.timer.isActive() and p.companion.blocked())
            d.buttons['cat'].click()
            self.assertEqual(p.atlas.skin, 'cat')
            self.assertFalse(self.prefs.contains('skin'))
            if how == 'escape':
                QTest.keyClick(d, Qt.Key_Escape)
            elif how == 'cancel':
                d.cancel.click()
            elif how == 'close':
                d.close()
            else:
                p.hide()
            self.assertEqual(p.atlas.skin, 'classic')
            self.assertIsNone(p.settings_dialog)
            self.assertFalse(d.timer.isActive())
            self.assertFalse(self.prefs.contains('skin'))

    def test_keyboard_arrows_select_and_enter_applies_across_launches(self):
        d = self.open()
        QTest.keyClick(d.buttons['classic'], Qt.Key_Right)
        self.assertTrue(d.buttons['cat'].isChecked())
        QTest.keyClick(d.buttons['cat'], Qt.Key_Down)
        self.assertTrue(d.buttons['mecha'].isChecked())
        QTest.keyClick(d.buttons['mecha'], Qt.Key_Return)
        self.assertEqual(self.prefs.value('skin'), 'mecha')
        self.assertEqual(self.spawn().atlas.skin, 'mecha')
        second = self.open()
        self.assertTrue(second.buttons['mecha'].isChecked())
        second.buttons['bear'].click()
        second.reject()
        self.assertEqual(self.pet.atlas.skin, 'mecha')
        self.assertEqual(self.prefs.value('skin'), 'mecha')

    def test_skin_changes_sync_images_and_masks_without_touching_conversation_or_settings(self):
        p = self.pet
        p.set_chat(True)
        p.select_provider(Provider.DEEPSEEK)
        c = p.chat
        c.invite('待回复话题')
        c.input.setPlainText('保留草稿')
        p.companion.configure()
        care = p.companion.dialog
        care.reject()
        p.left = True
        p.play('idle')
        state = (p.geometry(), p.anchor, p.scale, p.auto_walk, p.clip, p.left)
        d = self.open()
        with patch.object(c.client, 'send') as send:
            for key in SKINS:
                d.buttons[key].click()
                a = p.atlas
                self.assertEqual(a.skin, key)
                self.assertEqual((p.geometry(), p.anchor, p.scale, p.auto_walk, p.clip, p.left), state)
                self.assertEqual(p.mask(), a.sprite(p.clip, p.index, p.scale, True)[1])
                self.assertEqual(c.avatar.pixmap().toImage(),
                                 a.sprite('idle', 0, 1, False)[0].scaled(32, 32).toImage())
                wave = a.sprite('wave', 2, 1, False)[0]
                self.assertEqual(c.welcome.bot.pixmap().toImage(), wave.toImage())
                self.assertEqual(care.avatar.pixmap().toImage(), wave.scaled(50, 50).toImage())
                self.assertEqual(p.tray.icon().pixmap(64).toImage(), a.icon().pixmap(64).toImage())
                self.assertEqual(c.input.toPlainText(), '保留草稿')
                self.assertIs(c.client.provider, Provider.DEEPSEEK)
                self.assertEqual(c.opener.text(), '待回复话题')
            d.save.click()
            send.assert_not_called()
        self.assertEqual(p.atlas.skin, 'bear')

    def test_wardrobe_during_stream_does_not_cancel_or_move_the_reply(self):
        p = self.pet
        p.set_chat(True)
        c = p.chat
        c.input.setPlainText('原问题')
        with patch.object(c.client, 'send'), patch.object(c.client, 'cancel') as cancel:
            c.send()
            c.client.partial.emit('开头')
            d = self.open()
            d.buttons['sprout'].click()
            c.client.answered.emit('完整答复')
            d.save.click()
            cancel.assert_not_called()
        self.assertEqual(c.history, [('原问题', '完整答复')])
        self.assertEqual(p.atlas.skin, 'sprout')

    def test_unknown_or_missing_outfits_cannot_break_startup(self):
        for key in ('../', 'not-installed', 77):
            self.prefs.setValue('skin', key)
            self.assertEqual(Atlas.saved(self.prefs).skin, 'classic')
        for file in ('robot.png', 'eyes.png', 'clips.json'):
            shutil.copy(ASSETS / file, self.root / file)
        bad = self.root / 'skins' / 'cat'
        bad.mkdir(parents=True)
        shutil.copy(ASSETS / 'eyes.png', bad / 'robot.png')
        self.prefs.setValue('skin', 'cat')
        with patch('skins.ASSETS', self.root):
            self.assertEqual(Atlas.saved(self.prefs).skin, 'classic')
            dialog = self.open()
            self.assertFalse(dialog.buttons['cat'].isEnabled())
            self.assertTrue(dialog.buttons['classic'].isEnabled())
            dialog.reject()

    def test_preview_avoids_the_pet_on_negative_and_high_dpi_work_areas(self):
        for area in (QRect(-1600, -200, 1600, 973), QRect(0, 28, 1600, 973)):
            pet = QRect(0, 0, 320, 320)
            pet.moveCenter(area.center())
            dialog = QRect(0, 0, 492, 460)
            dialog.moveTopLeft(dialog_position(dialog, area, pet))
            self.assertTrue(area.contains(dialog))
            self.assertFalse(pet.intersects(dialog))
        self.pet.area = QRect(0, 0, 640, 400)
        dialog = self.open()
        self.assertTrue(self.pet.area.contains(dialog.geometry()))
        self.assertEqual(dialog.scale, 1)
        dialog.reject()
