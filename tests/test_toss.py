"""Flick detection, flight geometry and gesture handling without a real display."""

import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

os.environ['QT_QPA_PLATFORM'] = 'offscreen'

from PySide6.QtCore import QEvent, QPoint, QPointF, QRect, QSettings, QSize, Qt
from PySide6.QtGui import QMouseEvent, QRegion
from PySide6.QtWidgets import QApplication

from robot import Robot
from toss import Flick, Flight


def sweep(dx, dy=0, duration=100, steps=10, pause=0):
    gesture = Flick(0, QPoint())
    for i in range(1, steps + 1):
        gesture.record(round(i * duration / steps), QPoint(round(i * dx / steps), round(i * dy / steps)))
    return gesture.release(duration + pause, QPoint(dx, dy))


class Gestures(unittest.TestCase):
    def test_slow_drag_small_twitch_and_pause_are_drops(self):
        self.assertIsNone(sweep(350, duration=1000))
        self.assertIsNone(sweep(21, duration=20))
        self.assertIsNone(sweep(300, pause=110))
        self.assertIsNone(sweep(0, 0))
        self.assertIsNone(sweep(200, duration=0))

    def test_release_velocity_is_independent_of_sampling_frequency(self):
        expected = sweep(200, -100, steps=2)
        self.assertEqual(expected, QPointF(2000, -1000))
        for steps in (5, 10, 20, 50, 100):
            self.assertEqual(sweep(200, -100, steps=steps), expected)

    def test_last_sweep_wins_after_a_reversal_or_long_hold(self):
        gesture = Flick(0, QPoint(100, 200))
        gesture.record(700, QPoint(110, 200))
        gesture.record(755, QPoint(400, 200))
        self.assertLess(gesture.release(800, QPoint(250, 200)).x(), 0)
        gesture = Flick(0, QPoint(100, 200))
        gesture.record(4500, QPoint(102, 200))
        self.assertGreater(gesture.release(4550, QPoint(252, 200)).x(), 0)

    def test_both_speed_and_sweep_length_affect_momentum(self):
        self.assertGreater(sweep(150, duration=60).x(), sweep(150, duration=120).x())
        self.assertGreater(sweep(150, duration=100).x(), sweep(75, duration=50).x())

    def test_stale_and_coalesced_events_do_not_create_a_throw(self):
        gesture = Flick(100, QPoint())
        gesture.record(105, QPoint(10, 0))
        gesture.record(105, QPoint(100, 0))
        self.assertIsNone(gesture.release(110, QPoint(100, 0)))
        self.assertIsNone(gesture.release(5, QPoint(200, 0)))


class Trajectories(unittest.TestCase):
    start = QPoint(400, 700)
    screen = QRect(0, 27, 3500, 1600)

    def test_speed_sets_distance_and_final_position_does_not_depend_on_frame_rate(self):
        ranges = []
        for dx in (90, 125, 190, 300, 500):
            f = Flight(self.start, sweep(dx), 192, [self.screen])
            self.assertEqual(f.position(0), self.start)
            self.assertEqual(f.position(f.duration_ms + 800), f.landing)
            self.assertEqual(f.landing.y(), self.start.y())
            self.assertEqual(f.position(f.duration_ms), f.landing)
            ranges.append(f.landing.x() - self.start.x())
        self.assertTrue(all(a < b for a, b in zip(ranges, ranges[1:])), ranges)

    def test_toss_intensity_changes_bounded_landing_distance(self):
        gentle = Flight(self.start, QPointF(1800, 0), 192, [self.screen], 'gentle')
        standard = Flight(self.start, QPointF(1800, 0), 192, [self.screen], 'standard')
        strong = Flight(self.start, QPointF(1800, 0), 192, [self.screen], 'strong')
        self.assertLess(gentle.landing.x(), standard.landing.x())
        self.assertLess(standard.landing.x(), strong.landing.x())
        for flight in (gentle, standard, strong):
            self.assertTrue(self.screen.contains(QRect(flight.landing, QSize(192, 192))))

    def test_arc_has_one_small_rebound_and_settles(self):
        f = Flight(self.start, sweep(210), 192, [self.screen])
        height = lambda phase: self.start.y() - f.position(round(f.duration_ms * phase)).y()
        self.assertGreater(height(0.38), 70)
        self.assertLessEqual(abs(height(0.76)), 3)
        self.assertTrue(0 < height(0.88) < height(0.38) / 5)
        self.assertEqual(height(1), 0)

    def test_throw_up_down_left_and_diagonally(self):
        start = QPoint(1200, 700)
        for dx, dy in ((0, -125), (0, 125), (-125, 0), (-85, -85), (90, 90)):
            f = Flight(start, sweep(dx, dy), 192, [self.screen])
            shift = f.landing - start
            self.assertGreater(QPoint.dotProduct(shift, QPoint(dx, dy)), 0)
            self.assertAlmostEqual(shift.x() * dy, shift.y() * dx, delta=125)

    def test_upward_throw_leaves_ceiling_immediately_after_impact(self):
        for speed in (1800, 2150, 2350, 3500):
            f = Flight(QPoint(1200, 227), QPointF(0, -speed), 192, [self.screen])
            ys = [f.position(ms).y() for ms in range(0, f.duration_ms, 16)]
            peak = ys.index(min(ys))
            self.assertGreaterEqual(ys[peak], self.screen.top())
            self.assertLess(ys[peak] - self.screen.top(), 32)
            self.assertGreater(ys[peak + 3], ys[peak] + 2)

    def test_downward_throw_contacts_bottom_edge_before_reversing(self):
        screen = QRect(0, 0, 2400, 900)
        for vx, vy in ((0, 2300), (1800, 1800), (3150, 1000)):
            f = Flight(QPoint(500, 508), QPointF(vx, vy), 192, [screen])
            ys = [f.position(ms).y() for ms in range(f.duration_ms)]
            self.assertAlmostEqual(max(ys), screen.height() - 192, delta=2)
            self.assertLess(f.landing.y(), max(ys))

    def test_contact_is_visible_before_rebound_at_any_frame_offset(self):
        for speed in (740, 1250, 2630, 3900):
            f = Flight(self.start, QPointF(speed, 0), 192, [self.screen])
            for offset in range(16):
                heights = [self.start.y() - f.position(ms).y()
                           for ms in range(offset, f.duration_ms, 16)]
                peak = heights.index(max(heights))
                contact = heights.index(0, peak)
                self.assertGreater(max(heights[contact:]), 1)

    def test_shared_edge_can_be_crossed_and_final_pose_is_on_one_monitor(self):
        first, second = QRect(0, 27, 2560, 1413), QRect(2560, 0, 3200, 2000)
        for dx in (140, 170, 200, 320):
            f = Flight(QPoint(2010, 600), sweep(dx), 192, [first, second])
            end = QRect(f.landing, QSize(192, 192))
            self.assertTrue(first.contains(end) or second.contains(end))
            if dx >= 200:
                self.assertTrue(second.contains(end))

    def test_fast_flick_reflects_off_outer_edge_and_cannot_skip_a_gap(self):
        screens = [QRect(-1280, 27, 1280, 800), QRect(1, 0, 1280, 960)]
        f = Flight(QPoint(-520, 520), sweep(520), 192, screens)
        xs = [f.position(t).x() for t in range(f.duration_ms)]
        self.assertLessEqual(max(xs), -192)
        self.assertLess(f.landing.x(), max(xs))

    def test_staggered_screens_and_vertical_gaps_do_not_cause_jumps(self):
        cases = [
            ([QRect(-1400, -400, 1400, 1000), QRect(0, 210, 1960, 750)],
             QPoint(567, 587), QPointF(-4144, -2628), 256),
            ([QRect(0, 0, 1420, 800), QRect(0, 810, 1400, 800)],
             QPoint(196, 1368), QPointF(-2885, -2110), 128),
        ]
        for screens, start, velocity, size in cases:
            f = Flight(start, velocity, size, screens)
            desktop = QRegion(screens[0]) | QRegion(screens[1])
            prev = start
            for t in range(0, f.duration_ms + 16, 16):
                point = f.position(t)
                footprint = QRegion(QRect(point, QSize(size, size)))
                self.assertTrue((footprint - desktop).isEmpty())
                self.assertLess((point - prev).manhattanLength(), 96)
                if start.y() >= 810:
                    self.assertGreaterEqual(point.y(), 810)
                prev = point


class ThrowInteraction(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.prefs = QSettings(str(Path(folder.name) / 'prefs.ini'), QSettings.IniFormat)
        self.pet = Robot(self.prefs)
        self.addCleanup(self.pet.deleteLater)
        self.addCleanup(self.pet.tray.hide)
        self.pet.layout_timer.stop()
        self.pet.area = QRect(0, 27, 2560, 1413)
        self.pet.areas = [self.pet.area]
        self.pet.anchor = QPoint(300, 600)
        self.pet.move(self.pet.anchor)
        self.pet.set_walking(False)

    def mouse(self, kind, time_ms, global_pos):
        button = Qt.NoButton if kind == QEvent.MouseMove else Qt.LeftButton
        buttons = Qt.NoButton if kind == QEvent.MouseButtonRelease else Qt.LeftButton
        event = QMouseEvent(kind, QPointF(self.pet.mapFromGlobal(global_pos)),
                            QPointF(global_pos), button, buttons, Qt.NoModifier)
        event.setTimestamp(time_ms)
        QApplication.sendEvent(self.pet, event)

    def drag(self, pause=0):
        start = self.pet.pos() + QPoint(96, 78)
        self.mouse(QEvent.MouseButtonPress, 100, start)
        for i in range(1, 6):
            self.mouse(QEvent.MouseMove, 100 + 20 * i, start + QPoint(42 * i, 0))
        self.assertEqual(self.pet.clip, 'lift')
        self.mouse(QEvent.MouseButtonRelease, 200 + pause, start + QPoint(210, 0))

    def test_release_lands_then_saves_once_and_respects_walking_preference(self):
        pet = self.pet
        original = pet.anchor
        with patch.object(pet, 'save', wraps=pet.save) as save:
            self.drag()
            self.assertEqual(pet.clip, 'fly')
            self.assertTrue(pet.motion.isActive())
            self.assertEqual(self.prefs.value('anchor'), original)
            landing = pet.flight.landing
            with patch.object(pet, 'air_time') as clock:
                clock.elapsed.return_value = 200
                pet.move_in_air()
                self.assertGreater(pet.x(), 510)
                self.assertLess(pet.y(), 600)
                save.assert_not_called()
                clock.elapsed.return_value = 2000
                pet.move_in_air()
            save.assert_called_once()
        self.assertEqual(pet.pos(), landing)
        self.assertEqual(self.prefs.value('anchor'), landing)
        self.assertEqual(pet.clip, 'land')
        self.assertFalse(pet.motion.isActive())
        self.assertIsNone(pet.flight)
        self.assertFalse(pet.auto_walk)
        for _ in pet.atlas.clips['land']['ms']:
            pet.advance()
        self.assertEqual(pet.clip, 'dizzy')
        for _ in range(2 * len(pet.atlas.clips['dizzy']['ms'])):
            pet.advance()
        self.assertEqual(pet.clip, 'idle')
        self.assertEqual(pet.pos(), landing)

    def test_pause_places_exactly_at_release(self):
        self.drag(pause=110)
        self.assertEqual(self.pet.anchor, QPoint(510, 600))
        self.assertEqual(self.pet.clip, 'land')
        self.assertFalse(self.pet.motion.isActive())
        self.assertIsNone(self.pet.after_land)
        self.assertFalse(self.pet.reactions.throws)

    def test_catch_with_another_press_then_drag_again(self):
        self.drag()
        pet = self.pet
        pet.move(pet.flight.position(180))
        caught = pet.pos()
        point = caught + QPoint(96, 78)
        self.mouse(QEvent.MouseButtonPress, 380, point)
        self.assertFalse(pet.motion.isActive())
        self.assertEqual(pet.anchor, caught)
        self.mouse(QEvent.MouseMove, 600, point + QPoint(45, 40))
        self.mouse(QEvent.MouseButtonRelease, 700, point + QPoint(45, 40))
        self.assertIsNone(pet.flight)
        self.assertEqual(pet.anchor, caught + QPoint(45, 40))

    def test_opening_menu_cancels_motion(self):
        self.drag()
        self.pet.prepare_menu()
        self.assertIsNone(self.pet.flight)
        self.assertFalse(self.pet.motion.isActive())
        self.assertFalse(self.pet.clock.isActive())

    def test_display_change_cancels_flight_and_rehomes_pet(self):
        self.drag()
        new_area = QRect(-1280, 0, 1280, 720)
        with patch('robot.work_areas', return_value=[new_area]):
            self.pet.relocate()
        self.assertFalse(self.pet.motion.isActive())
        self.assertTrue(new_area.contains(QRect(self.pet.anchor, self.pet.size())))
        self.assertEqual(self.prefs.value('anchor'), self.pet.anchor)
