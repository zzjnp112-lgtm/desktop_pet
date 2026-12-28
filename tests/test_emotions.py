"""Gestures, local reactions, gaze and animation playback on an isolated Qt display."""

import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

os.environ['QT_QPA_PLATFORM'] = 'offscreen'

from PySide6.QtCore import QEvent, QEventLoop, QPoint, QPointF, QRect, QSettings, QSize, Qt, QTimer
from PySide6.QtGui import QCursor, QMouseEvent
from PySide6.QtWidgets import QApplication

from emotions import Mood, Reactions, gaze_at
from reaction_bubble import bubble_position
from robot import Robot
from toss import Flight


class Timing(unittest.TestCase):
    def test_gaze_is_relative_to_screen_position_and_scale(self):
        origin = QPoint(-900, -200)
        for scale in (2, 3, 4, 5):
            for dx, dy, expected in [(-44, 20, (-3, 2)), (40, -40, (3, -2)),
                                     (1, -2, (0, 0)), (160, 0, None)]:
                pointer = origin + QPoint(32 + dx, 26 + dy) * scale
                self.assertEqual(gaze_at(pointer, origin, scale), expected)

    def test_stroke_requires_a_return_and_expires(self):
        for start, direction in [(15, 1), (47, -1)]:
            r = Reactions()
            for i, delta in enumerate((0, 1, 0, 17, 18, 15)):
                self.assertFalse(r.stroke(i * 40, start + direction * delta))
            self.assertTrue(r.stroke(280, start))
            self.assertFalse(r.stroke(400, start))
            self.assertFalse(r.stroke(500, start + direction * 20))
            self.assertFalse(r.stroke(2100, start))

    def test_landing_counts_expire_and_reset_after_sulking(self):
        r = Reactions()
        self.assertEqual(r.landing(10, False), Mood.HAPPY)
        for ms in (2000, 4500, 14000, 26000):
            self.assertEqual(r.landing(ms, True), Mood.DIZZY)
        self.assertEqual(r.landing(27000, True), Mood.SULKY)
        self.assertEqual(r.landing(28000, False), Mood.HAPPY)

    def test_rolls_finish_upright_by_the_first_contact(self):
        for speed, turns, strong in [(700, 1, False), (-1550, 1, True), (2400, 2, True)]:
            f = Flight(QPoint(800, 400), QPointF(speed, 0), 128, [QRect(0, 0, 2400, 900)])
            self.assertEqual(f.strong, strong)
            samples = [f.roll_frame(t, 16) for t in range(f.duration_ms + 1)]
            self.assertEqual(sum(b < a for a, b in zip(samples, samples[1:])), turns)
            self.assertEqual(set(samples[int(0.76 * f.duration_ms):]), {0})
            self.assertEqual(set(samples), set(range(16)))

    def test_bubbles_stay_in_bounds_and_avoid_chat(self):
        area = QRect(-1280, -240, 1280, 900)
        size = QSize(210, 52)
        for x in (-1280, -700, -192):
            for y in (-240, 25, 468):
                pet = QRect(x, y, 192, 192)
                first, _ = bubble_position(pet, area, size, QRect())
                avoid = QRect(first, size)
                alternate, _ = bubble_position(pet, area, size, avoid)
                placed = QRect(alternate, size)
                self.assertTrue(area.contains(placed))
                self.assertFalse(placed.intersects(pet) or placed.intersects(avoid))
        self.assertIsNone(bubble_position(area, area, size, QRect()))


class Interaction(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.prefs = QSettings(str(self.root / 'desktop.ini'), QSettings.IniFormat)
        self.pet = self.make_pet()

    def make_pet(self):
        p = Robot(self.prefs)
        self.addCleanup(p.deleteLater)
        self.addCleanup(p.tray.hide)
        self.addCleanup(p.hide)
        p.area = QRect(0, 0, 1000, 800)
        p.areas = [p.area]
        p.anchor = QPoint(356, 398)
        p.move(p.anchor)
        p.show()
        p.play('idle')
        p.layout_timer.stop()
        return p

    def event(self, kind, ms, x=32, y=27):
        point = QPoint(x, y) * self.pet.scale
        button = Qt.NoButton if kind == QEvent.MouseMove else Qt.LeftButton
        buttons = Qt.NoButton if kind == QEvent.MouseButtonRelease else button
        event = QMouseEvent(kind, QPointF(point), QPointF(self.pet.pos() + point),
                            button, buttons, Qt.NoModifier)
        event.setTimestamp(ms)
        self.app.sendEvent(self.pet, event)

    def tap(self, ms, y=27, double=False):
        self.event(QEvent.MouseButtonDblClick if double else QEvent.MouseButtonPress, ms, y=y)
        self.event(QEvent.MouseButtonRelease, ms + 25, y=y)

    def test_neutral_eyes_match_every_open_visor_including_turned_heads(self):
        atlas = self.pet.atlas
        for name in ('idle', 'walk'):
            for index, eyes in enumerate(atlas.clips[name]['eyes']):
                if eyes:
                    x, y, gaze = eyes
                    sprite, _ = atlas.sprite(name, index, 1, False)
                    visor = sprite.copy(x, y, 30, 14).toImage()
                    patch = atlas.eyes[0].copy(90, (5 * gaze + 2) * 14, 30, 14)
                    actual = patch.toImage().convertToFormat(visor.format())
                    self.assertEqual(visor, actual, (name, index))

    def test_near_eyes_follow_both_directions_without_moving_hit_mask(self):
        p = self.pet
        for p.left in (False, True):
            p.play('idle')
            point = p.pos() + QPoint(32, 26) * p.scale
            mask = p.mask()
            frames = []
            for dx in (-35, 0, 35):
                with patch.object(QCursor, 'pos', return_value=point + QPoint(dx, 0) * p.scale):
                    p.follow_pointer()
                    frames.append(p.grab().toImage())
                    self.assertEqual(p.mask(), mask)
            self.assertNotEqual(frames[0], frames[1])
            self.assertNotEqual(frames[1], frames[2])
            self.assertNotEqual(frames[0], frames[2])
        p.toggle_nap()
        self.assertFalse(p.eyes_clock.isActive())
        p.hide()
        self.assertFalse(p.eyes_clock.isActive())

    def test_pat_stroke_and_wake_do_not_trigger_chat_or_drag(self):
        p = self.pet
        self.tap(100, y=17)
        self.assertEqual(p.mood, Mood.CONTENT)
        self.assertIn(p.bubble.accessibleName(), Mood.CONTENT.original)
        first = p.bubble.accessibleName()
        p.play('idle')
        for i, x in enumerate([15, 20, 34, 43, 29]):
            self.event(QEvent.MouseMove, 1000 + i * 50, x, 17)
        self.assertEqual(p.mood, Mood.CONTENT)
        self.assertNotEqual(first, p.bubble.accessibleName())
        self.assertEqual(p.pos(), p.anchor)
        self.assertIsNone(p.chat)
        p.toggle_nap()
        self.tap(3000)
        self.assertEqual(p.mood, Mood.SURPRISED)
        self.assertFalse(p.forced_nap)
        for _ in p.atlas.clips['wake']['ms']:
            p.advance()
        self.assertEqual(p.mood, Mood.CALM)

    def test_leaving_the_helmet_interrupts_a_stroke(self):
        for i, x in enumerate((19, 32, 44)):
            self.event(QEvent.MouseMove, i * 40, x, 17)
        self.app.sendEvent(self.pet, QEvent(QEvent.Leave))
        self.event(QEvent.MouseMove, 160, 21, 17)
        self.assertEqual(self.pet.mood, Mood.CALM)

    def test_double_click_opens_chat_and_third_tap_only_protests(self):
        p = self.pet
        self.tap(100)
        self.tap(240, double=True)
        self.tap(385)
        self.assertFalse(p.chat_toggle.isActive())
        self.assertEqual(p.mood, Mood.ANNOYED)
        self.assertIsNone(p.chat)
        self.tap(2200)
        self.tap(2360, double=True)
        loop = QEventLoop()
        p.chat_toggle.timeout.connect(loop.quit)
        QTimer.singleShot(1000, loop.quit)
        loop.exec()
        self.assertTrue(p.chat.isVisible())
        self.tap(3600)
        self.tap(3750, double=True)
        self.tap(3900)
        self.assertFalse(p.chat_toggle.isActive())
        self.assertTrue(p.chat.isVisible())
        self.assertEqual(p.clip, 'grump')
        self.assertFalse(p.bubble.geometry().intersects(p.chat.geometry()))

    def test_a_fresh_double_click_right_after_a_protest_toggles_chat_once(self):
        p = self.pet
        for start, expected in [(100, True), (1100, False)]:
            self.tap(start)
            self.tap(start + 70, double=True)
            self.tap(start + 140)
            self.assertEqual(p.mood, Mood.ANNOYED)
            # Qt may pair the third and fourth presses, leaving the fifth unmarked.
            self.tap(start + 255, double=True)
            self.assertEqual(p.chat_enabled, not expected)
            self.assertFalse(p.chat_toggle.isActive())
            self.tap(start + 325)
            self.assertTrue(p.chat_toggle.isActive())
            loop = QEventLoop()
            p.chat_toggle.timeout.connect(loop.quit)
            QTimer.singleShot(800, loop.quit)
            loop.exec()
            self.assertEqual(p.chat_enabled, expected)
            self.assertEqual(p.chat.isVisible(), expected)

    def test_two_rapid_triples_protest_twice_without_opening_chat(self):
        p = self.pet
        for i in range(6):
            self.tap(100 + 80 * i, double=bool(i % 2))
            if (i + 1) % 3 == 0:
                self.assertEqual(p.mood, Mood.ANNOYED)
                self.assertFalse(p.chat_toggle.isActive())
        self.assertIsNone(p.chat)

    def test_new_pair_after_protest_respects_mouse_distance_and_interval(self):
        p = self.pet
        for start, shift, delay in [(100, 12, 70), (1800, 0, 650)]:
            self.tap(start)
            self.tap(start + 70, double=True)
            self.tap(start + 140)
            self.tap(start + 235, double=True)
            self.event(QEvent.MouseButtonPress, start + 235 + delay, 32 + shift)
            self.event(QEvent.MouseButtonRelease, start + 260 + delay, 32 + shift)
            self.assertFalse(p.chat_toggle.isActive())
            self.assertIsNone(p.chat)

    def test_landing_reactions_and_airborne_catch(self):
        p = self.pet
        for n in range(5):
            p.flight = Flight(p.pos(), QPointF(680, 0), p.side, p.areas)
            p.play('fly')
            p.land(p.flight.landing)
            for _ in p.atlas.clips['land']['ms']:
                p.advance()
            self.assertEqual(p.mood, Mood.HAPPY if n < 4 else Mood.SULKY)
        self.tap(900, y=17)
        self.assertEqual(p.mood, Mood.CONTENT)
        p.flight = Flight(p.pos(), QPointF(-2200, 0), p.side, p.areas)
        p.play('fly')
        p.catch()
        self.assertIsNone(p.after_land)
        self.assertFalse(p.reactions.throws)

    def test_roles_have_local_lines_even_before_the_chat_panel_opens(self):
        p = self.pet
        settings = {'skill_dir': str(self.root), 'codex_base_url': 'https://example.com/v1'}
        (self.root / 'chat.json').write_text(json.dumps(settings))
        with patch('chat_api.ChatClient.send') as send, patch('chat_api.connection') as connect:
            p.react(Mood.CONTENT)
            self.assertIn(p.bubble.accessibleName(), Mood.CONTENT.skill)
            self.assertIsNone(p.chat)
            p.set_chat(True)
            p.react(Mood.CONTENT)
            p.chat.original_button.click()
            self.assertFalse(p.bubble.isVisible())
            p.set_chat(False)
            p.react(Mood.CONTENT)
            self.assertIn(p.bubble.accessibleName(), Mood.CONTENT.original)
            send.assert_not_called()
            connect.assert_not_called()
            self.assertFalse(p.chat.bubbles or p.chat.history)

    def test_bubbles_can_be_disabled_and_hide_on_desktop_changes(self):
        p = self.pet
        p.react(Mood.DIZZY)
        self.assertTrue(p.bubble.isVisible())
        self.assertTrue(p.bubble.windowFlags() & Qt.WindowTransparentForInput)
        p.set_through(True)
        self.assertFalse(p.bubble.isVisible() or p.eyes_clock.isActive())
        p.set_through(False)
        p.react(Mood.CONTENT)
        p.bubble_action.trigger()
        self.assertFalse(p.bubble.isVisible())
        restored = self.make_pet()
        restored.react(Mood.CONTENT)
        self.assertEqual(restored.clip, 'pat')
        self.assertFalse(restored.bubble.isVisible())
        p.set_bubbles(True)
        p.react(Mood.CONTENT)
        p.hide()
        self.assertFalse(p.bubble.isVisible() or p.eyes_clock.isActive() or p.clock.isActive())
