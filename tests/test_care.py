"""Use a fixed local clock to cover active time, quiet hours and rest timers."""

from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path
import tempfile
import unittest

from PySide6.QtCore import QSettings

from care import DAILY, Kind, Lines, Routine, Schedule


class Timing(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.prefs = QSettings(str(Path(temp.name) / 'desktop.ini'), QSettings.IniFormat)
        self.now = datetime(2026, 3, 12, 10, 0)
        self.plan = Schedule(self.prefs, self.now)

    def advance(self, seconds, idle=0, blocked=False):
        self.now += timedelta(seconds=seconds)
        return self.plan.tick(self.now, idle, blocked)

    def wait(self, seconds, idle=0, blocked=False):
        self.assertEqual(seconds % 5, 0)
        for _ in range(seconds // 5):
            self.assertIsNone(self.advance(5, idle, blocked))

    def test_intervals_and_priority(self):
        self.wait(45 * 60 - 5)
        self.assertEqual(self.advance(5), Kind.REST)
        self.plan.delivered(Kind.REST, self.now)
        self.wait(15 * 60 - 5)
        self.assertEqual(self.advance(5), Kind.CHAT)

    def test_equal_periods_do_not_starve_one_kind(self):
        self.plan.routine = Routine(chat_minutes=5, work_minutes=5)
        for expected in (Kind.REST, Kind.CHAT, Kind.REST, Kind.CHAT):
            self.wait(295)
            self.assertEqual(self.advance(5), expected)
            self.plan.delivered(expected, self.now)

    def test_break_then_dismiss_or_snooze_and_restart(self):
        self.plan.routine = Routine(work_minutes=5)
        self.plan.delivered(Kind.REST, self.now)
        self.plan.remind_later(self.now)
        self.wait(240)
        self.plan = Schedule(self.prefs, self.now)
        self.wait(355)
        self.assertEqual(self.advance(5), Kind.REST)
        self.plan.delivered(Kind.REST, self.now)
        self.assertEqual(Schedule(self.prefs, self.now).later_until, 0)

    def test_rest_ends_once_and_takes_priority(self):
        self.plan.rest(self.now, 1)
        self.plan = Schedule(self.prefs, self.now)
        self.plan.routine = Routine(lunch=601)
        self.wait(55)
        self.assertEqual(self.advance(5), Kind.BACK)
        self.plan.delivered(Kind.BACK, self.now)
        self.assertEqual(Schedule(self.prefs, self.now).rest_until, 0)
        self.wait(295)
        self.assertEqual(self.advance(5), Kind.LUNCH)

    def test_early_exit_expired_rest_and_suspend(self):
        self.plan.rest(self.now, 1)
        self.plan.rest(self.now, 0)
        self.wait(65)
        self.plan.rest(self.now, 5)
        self.assertIsNone(self.advance(16 * 60))
        self.assertEqual(self.plan.rest_until, 0)
        self.assertEqual(self.plan.work, 0)
        self.assertEqual(self.plan.company, 0)

    def test_daily_schedule_is_not_consumed_when_blocked(self):
        self.plan.set_routine(Routine(lunch=600), self.now)
        self.wait(60, blocked=True)
        self.assertEqual(self.advance(5), Kind.LUNCH)
        self.assertEqual(self.advance(5), Kind.LUNCH)
        self.plan.delivered(Kind.LUNCH, self.now)
        self.plan = Schedule(self.prefs, self.now)
        self.wait(600)
        self.assertIsNone(self.advance(86400))
        self.wait(5)
        self.assertEqual(self.advance(5), Kind.LUNCH)

    def test_due_rest_still_shows_when_a_pending_topic_is_blocked_by_a_draft(self):
        self.plan.routine = Routine(chat_minutes=5)
        self.plan.work = self.plan.company = 3600
        self.plan.available = 0
        self.assertEqual(self.plan.tick(self.now, 0, topic_free=False), Kind.REST)

    def test_after_midnight_uses_the_scheduled_date(self):
        self.plan.routine = Routine(quiet=False, night=1438)
        self.now = datetime(2026, 3, 13, 0, 5)
        self.plan.last = self.now.timestamp()
        self.assertEqual(self.advance(5), Kind.NIGHT)
        self.plan.delivered(Kind.NIGHT, self.now)
        self.assertEqual(self.plan.seen[Kind.NIGHT], '2026-03-12')
        self.wait(330)

    def test_all_daily_slots_and_expiry(self):
        config = Routine(quiet=False, chat=False, breaks=False)
        for name in DAILY:
            self.now = datetime(2026, 6, 1) + timedelta(minutes=config.time_for(name))
            self.plan = Schedule(self.prefs, self.now)
            self.plan.routine = config
            self.wait(10)
            self.assertEqual(self.advance(5), name)
            self.now += timedelta(minutes=15)
            self.wait(30)

    def test_quiet_hours_cover_midnight_and_daytime(self):
        cfg = Routine()
        for minute in (23 * 60 + 30, 1439, 0, 479):
            self.assertTrue(cfg.silent(minute))
        for minute in (480, 721, 1409):
            self.assertFalse(cfg.silent(minute))
        cfg = Routine(quiet_start=600, quiet_end=602, morning=600)
        self.plan.routine = cfg
        self.wait(120)
        self.wait(60)
        self.assertLessEqual(self.plan.work, 65)
        self.assertFalse(self.plan.seen[Kind.MORNING])

    def test_pause_can_be_resumed_and_expires_across_restarts(self):
        self.plan.pause(self.now)
        self.plan = Schedule(self.prefs, self.now)
        self.wait(3595)
        self.assertTrue(self.plan.silent(self.now))
        self.advance(5)
        self.assertFalse(self.plan.silent(self.now))
        self.assertLessEqual(self.plan.work, 5)
        self.plan.pause(self.now)
        self.plan.pause(self.now)
        self.assertFalse(Schedule(self.prefs, self.now).silent(self.now))

    def test_idle_reading_and_long_breaks_do_not_count_as_work(self):
        self.wait(100)
        self.wait(185, idle=130)
        self.wait(120, blocked=True)
        self.assertEqual(self.plan.work, 100)
        self.plan.remind_later(self.now)
        self.advance(5, idle=310)
        self.assertEqual(self.plan.work, 0)
        self.assertEqual(self.plan.later_until, 0)
        self.wait(30, idle=None)
        self.assertEqual(self.plan.work, 30)

    def test_preferences_are_validated_and_preserved(self):
        self.prefs.setValue('care/work_minutes', -8)
        self.prefs.setValue('care/morning', 'invalid')
        self.prefs.setValue('care/chat_minutes', 5000)
        self.prefs.setValue('care/reminder_level', 7)
        self.assertEqual(Routine.load(self.prefs), Routine())
        cfg = replace(Routine(), chat=False, work_minutes=32, rest_minutes=3, morning=552)
        self.plan.set_routine(cfg, self.now)
        self.assertEqual(Schedule(self.prefs, self.now).routine, cfg)
        force = replace(cfg, reminder_level=1)
        self.plan.set_routine(force, self.now)
        self.assertEqual(Schedule(self.prefs, self.now).routine.reminder_level, 1)
        self.plan.set_routine(Routine(chat=False, breaks=False, daily=False), self.now)
        self.wait(3 * 3600)

    def test_role_lines_are_distinct_and_openers_rotate(self):
        lines = Lines()
        for skill in (True, False):
            last = None
            for i in range(25):
                new = lines.pick(Kind.CHAT, skill)
                self.assertNotEqual(new, last)
                last = new
        for kind in Kind:
            self.assertNotEqual(lines.pick(kind, True), lines.pick(kind, False))
