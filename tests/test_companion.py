"""Exercise companion controls and voluntary conversations on an isolated Qt display."""

from datetime import datetime, timedelta
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

os.environ['QT_QPA_PLATFORM'] = 'offscreen'

from PySide6.QtCore import QPoint, QRect, QSettings, QTime, Qt
from PySide6.QtGui import QCursor
from PySide6.QtWidgets import QApplication

from care import Kind, Routine, Schedule, TOPICS
from chat import HISTORY
from chat_api import Role
from notebook import Category, Notebook
from robot import Robot


class CompanionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setQuitOnLastWindowClosed(False)

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.prefs = QSettings(str(self.root / 'desktop.ini'), QSettings.IniFormat)
        self.p = p = Robot(self.prefs)
        self.addCleanup(p.deleteLater)
        self.addCleanup(p.tray.hide)
        self.addCleanup(p.hide)
        p.area = QRect(0, 0, 1200, 850)
        p.areas = [p.area]
        p.anchor = QPoint(510, 460)
        p.move(p.anchor)
        p.show()
        p.play('idle')
        p.layout_timer.stop()
        self.c = p.companion
        self.c.timer.stop()
        self.now = datetime(2026, 5, 5, 14, 25)
        self.c.schedule = self.plan = Schedule(self.prefs, self.now)
        self.plan.routine = Routine(quiet=False)
        self.card = self.c.card
        self.patches = [patch.object(QCursor, 'pos', return_value=QPoint(3, 3)),
                        patch('chat_api.ChatClient.send'), patch('companion.datetime', wraps=datetime)]
        self.cursor, self.send, self.clock = [m.start() for m in self.patches]
        for m in self.patches:
            self.addCleanup(m.stop)
        self.clock.now.return_value = self.now

    def tick(self, seconds=5, idle=0):
        self.now += timedelta(seconds=seconds)
        self.clock.now.return_value = self.now
        self.c.check(self.now, idle)

    def ready(self, kind):
        self.plan.available = self.now.timestamp()
        if kind is Kind.CHAT:
            self.plan.company = 3600
        elif kind is Kind.REST:
            self.plan.work = 2700
        self.tick()

    def skill(self):
        (self.root / 'chat.json').write_text(json.dumps({
            'skill_dir': str(self.root), 'codex_base_url': 'https://example.invalid/v1'}))
        (self.root / 'manifest.json').write_text('{"entrypoints":{"default":"SKILL.md"}}')
        (self.root / 'meta.json').write_text('{"version":"v24"}')
        (self.root / 'SKILL.md').write_text('Fictional role')

    def event(self, text='开会'):
        return self.p.notebook.put(Category.EVENT, text, due=int(self.now.timestamp()) + 1,
                                   now=self.now)

    def test_due_reminder_survives_busy_idle_quiet_and_failed_placement(self):
        note = self.event()
        self.p.set_through(True)
        self.tick()
        self.p.set_through(False)
        self.tick(idle=300)
        self.plan.pause(self.now)
        self.tick()
        self.plan.pause(self.now)
        self.p.forced_nap = True
        self.tick()
        self.p.forced_nap = False
        self.p.open_notebook()
        self.tick()
        self.p.settings_dialog.reject()
        self.p.play('idle')
        with patch.object(self.card, 'pop', return_value=False) as pop:
            self.tick()
            pop.assert_called_once()
        self.assertEqual(self.p.notebook.next_due(self.now), note)
        self.tick()
        self.assertEqual(self.card.kind, Kind.EVENT)
        self.assertTrue(self.card.isVisible())
        self.assertEqual(self.card.message.text(), note.text)
        self.assertTrue(Notebook(self.prefs).get(note.key).notified)
        self.c.act()
        self.assertEqual(self.p.settings_dialog.key, note.key)
        self.p.settings_dialog.reject()
        self.tick()
        self.assertFalse(self.card.isVisible())
        self.send.assert_not_called()

    def test_due_events_in_open_chat_keep_the_draft_and_queue_later_reminders(self):
        self.p.set_chat(True)
        self.p.play('idle')
        chat = self.p.chat
        chat.input.setPlainText('保留这个草稿')
        self.event('第一件事')
        self.event('第二件事')
        self.tick()
        first = chat.reminder_key
        self.assertTrue(first)
        self.assertTrue(chat.reminder_timer.isActive())
        self.tick()
        self.assertEqual(first, chat.reminder_key)
        chat.reminder_timer.timeout.emit()
        self.assertFalse(chat.reminder_key)
        self.tick()
        self.assertTrue(chat.reminder_key)
        self.assertNotEqual(first, chat.reminder_key)
        self.assertEqual(chat.input.toPlainText(), '保留这个草稿')
        self.assertFalse(chat.history)
        self.assertFalse(self.p.notebook.next_due(self.now))
        chat.close_local.click()
        self.assertFalse(chat.reminder_timer.isActive())
        self.send.assert_not_called()

    def test_chat_rest_timer_finishes_without_hiding_the_panel(self):
        self.p.set_chat(True)
        self.p.play('idle')
        self.plan.rest(self.now, 1)
        self.tick(59)
        self.assertFalse(self.p.chat.reminder_key)
        self.tick(1)
        self.assertEqual(self.p.chat.reminder_key, 'rest')
        self.assertIn('摸鱼结束', self.p.chat.local_note.text())
        self.assertEqual(self.plan.rest_until, 0)
        self.assertTrue(self.p.chat.isVisible())
        self.send.assert_not_called()

    def test_auto_chat_starts_offline_and_only_sends_an_accepted_topic(self):
        self.skill()
        with patch('chat.load_skill') as load, patch('chat_api.connection') as connect:
            self.ready(Kind.CHAT)
            self.assertTrue(self.card.isVisible())
            self.assertTrue(self.card.windowFlags() & Qt.WindowDoesNotAcceptFocus)
            self.assertIsNone(self.p.chat)
            first = self.card.message.text()
            self.card.next_topic.click()
            topic = self.card.message.text()
            self.assertNotEqual(first, topic)
            self.assertIn(topic, [s for _, s in TOPICS])
            load.assert_not_called()
            connect.assert_not_called()
        self.card.go.click()
        self.assertFalse(self.card.isVisible())
        chat = self.p.chat
        self.assertTrue(chat.isVisible() and chat.topic_bar.isVisible())
        self.assertEqual(chat.opener.text(), topic)
        self.assertFalse(chat.history or chat.input.toPlainText())
        self.send.assert_not_called()
        chat.input.setPlainText('我想去海边')
        chat.send()
        self.send.assert_called_once_with([], '我想去海边', Role.SKILL, topic=topic)
        self.assertEqual([b.toPlainText() for b in chat.bubbles], [topic, '我想去海边', '…'])
        chat.client.answered.emit('看浪花。')
        self.assertEqual(chat.history, [('我想去海边', '看浪花。')])
        chat.original_button.click()
        self.assertFalse(chat.bubbles or chat.topic_bar.isVisible())
        chat.skill_button.click()
        self.assertEqual(chat.bubbles[0].toPlainText(), topic)
        chat.input.setPlainText('然后呢')
        chat.send()
        self.assertEqual(self.send.call_args.args[0],
                         [(None, topic), ('我想去海边', '看浪花。')])

    def test_force_reminder_is_centered_and_waits_for_an_explicit_action(self):
        self.plan.routine = Routine(quiet=False, reminder_level=1)
        self.ready(Kind.REST)
        self.assertTrue(self.card.isVisible())
        self.assertTrue(self.card.force)
        self.assertIn('强制提醒', self.card.title.text())
        self.assertFalse(self.card.timeout.isActive())
        self.assertFalse(self.card.windowFlags() & Qt.WindowDoesNotAcceptFocus)
        center = self.card.geometry().center()
        expected = self.p.area.center()
        self.assertLessEqual(abs(center.x() - expected.x()), 1)
        self.assertLessEqual(abs(center.y() - expected.y()), 1)
        self.assertTrue(self.card.isVisible())
        self.card.go.click()
        self.assertEqual(self.card.kind, Kind.START)
        self.assertFalse(self.card.force)

    def test_dismissal_keeps_draft_and_does_not_contact_chat(self):
        self.ready(Kind.CHAT)
        self.card.timeout.timeout.emit()
        self.assertFalse(self.card.isVisible())
        self.assertIsNone(self.p.chat)
        self.c.ask_action.trigger()
        self.card.go.click()
        chat = self.p.chat
        chat.input.setPlainText('我的草稿')
        chat.drop_topic.click()
        self.assertFalse(chat.topic_bar.isVisible())
        self.assertEqual(chat.input.toPlainText(), '我的草稿')
        self.p.set_chat(False)
        self.ready(Kind.CHAT)
        self.assertFalse(self.card.isVisible())
        self.assertEqual(chat.input.toPlainText(), '我的草稿')
        self.send.assert_not_called()

    def test_topic_survives_failure_and_role_switch_without_copying(self):
        self.skill()
        self.ready(Kind.CHAT)
        text = self.card.message.text()
        self.card.go.click()
        c = self.p.chat
        c.input.setPlainText('原来的草稿')
        c.send()
        c.client.failed.emit('模拟失败')
        self.assertTrue(c.topic_bar.isVisible())
        self.assertEqual(c.opener.text(), text)
        self.assertFalse(c.bubbles)
        c.send()
        c.original_button.click()
        self.assertFalse(c.topic_bar.isVisible() or c.input.toPlainText())
        c.skill_button.click()
        self.assertEqual(c.opener.text(), text)
        self.assertEqual(c.input.toPlainText(), '原来的草稿')
        c.clear()
        self.assertFalse(c.topic_bar.isVisible() or c.bubbles or c.history)

    def test_opening_expires_with_the_oldest_round_and_never_reaches_disk(self):
        self.ready(Kind.CHAT)
        opening = self.card.message.text()
        self.card.go.click()
        c = self.p.chat
        for n in range(HISTORY + 1):
            c.input.setPlainText(f'第{n}轮')
            c.send()
            c.client.answered.emit(f'答{n}')
        self.assertEqual(len(c.bubbles), 2 * HISTORY)
        self.assertEqual(len(c.history), HISTORY)
        self.assertNotIn(opening, [b.toPlainText() for b in c.bubbles])
        self.assertNotIn(opening, str(list(c.conversations[c.role].exchanges())))
        self.p.save()
        self.assertNotIn(opening, (self.root / 'desktop.ini').read_text())

    def test_rest_snooze_start_cancel_and_return(self):
        self.ready(Kind.REST)
        self.assertTrue(self.card.snooze.isVisible())
        self.card.snooze.click()
        self.assertFalse(self.card.isVisible())
        for _ in range(119):
            self.tick()
            self.assertFalse(self.card.isVisible())
        self.tick()
        self.assertEqual(self.card.kind, Kind.REST)
        self.card.go.click()
        self.assertEqual(self.card.kind, Kind.START)
        self.assertEqual(self.plan.rest_until, self.now.timestamp() + 300)
        self.c.update_menu()
        self.assertIn('提前结束', self.c.rest_action.text())
        self.card.go.click()
        self.assertFalse(self.card.isVisible() or self.plan.rest_until)
        self.c.toggle_rest()
        self.tick(300)
        self.assertEqual(self.card.kind, Kind.BACK)
        self.assertFalse(self.plan.rest_until)
        self.card.go.click()
        self.assertFalse(self.card.isVisible())
        self.assertIsNone(self.p.chat)

    def test_hidden_through_nap_menu_and_open_chat_never_interrupt(self):
        p, c = self.p, self.c
        p.toggle_nap()
        self.ready(Kind.CHAT)
        self.assertFalse(self.card.isVisible())
        p.toggle_nap()
        p.play('idle')
        p.set_through(True)
        self.ready(Kind.CHAT)
        self.assertFalse(self.card.isVisible())
        p.set_through(False)
        p.menu.popup(p.pos())
        self.ready(Kind.CHAT)
        self.assertFalse(self.card.isVisible())
        p.menu.hide()
        p.set_chat(True)
        self.ready(Kind.CHAT)
        self.assertFalse(self.card.isVisible())
        p.set_chat(False)
        p.play('idle')
        self.ready(Kind.CHAT)
        self.assertTrue(self.card.isVisible())
        p.hide()
        self.assertFalse(self.card.isVisible() or c.timer.isActive())
        self.tick()
        self.assertFalse(self.card.isVisible())
        p.show()
        self.assertTrue(c.timer.isActive())
        self.send.assert_not_called()

    def test_idle_sleep_does_not_delay_an_overdue_break_or_wake_under_the_pointer(self):
        self.p.play('sleep', 6)
        self.plan.remind_later(self.now - timedelta(minutes=10))
        self.plan.last = self.now.timestamp()
        self.plan.available = 0
        self.cursor.return_value = QPoint(565, 400)
        self.tick()
        self.assertEqual(self.p.clip, 'sleep')
        self.assertTrue(self.plan.later_until)
        self.assertFalse(self.card.isVisible())
        self.cursor.return_value = QPoint(0, 0)
        self.tick()
        self.assertEqual(self.card.kind, Kind.REST)
        self.assertEqual(self.p.clip, 'idle')
        self.assertFalse(self.plan.later_until)

    def test_manual_nap_defers_the_return_until_the_user_wakes_the_pet(self):
        self.plan.rest(self.now, 1)
        self.p.toggle_nap()
        self.tick(60)
        self.assertFalse(self.card.isVisible())
        self.assertTrue(self.plan.rest_until)
        self.assertTrue(self.p.forced_nap)
        self.p.toggle_nap()
        self.p.play('idle')
        self.tick()
        self.assertEqual(self.card.kind, Kind.BACK)
        self.assertFalse(self.plan.rest_until)

    def test_ongoing_or_hidden_reply_is_left_alone(self):
        self.p.set_chat(True)
        chat = self.p.chat
        chat.input.setPlainText('正在回复')
        chat.send()
        self.p.set_chat(False)
        self.p.play('idle')
        for kind in (Kind.CHAT, Kind.REST):
            self.ready(kind)
            self.assertFalse(self.card.isVisible())
            self.assertEqual(chat.pending, '正在回复')
        self.send.assert_called_once()

    def test_cannot_block_pointer_consume_day_or_overlap_a_gesture(self):
        self.plan.routine = Routine(lunch=14 * 60 + 25)
        self.cursor.return_value = QPoint(565, 400)
        self.plan.available = 0
        self.tick()
        self.assertFalse(self.card.isVisible())
        self.assertFalse(self.plan.seen[Kind.LUNCH])
        self.cursor.return_value = QPoint(0, 0)
        self.p.chat_toggle.start(250)
        self.tick()
        self.assertFalse(self.card.isVisible())
        self.p.chat_toggle.stop()
        self.p.press = QPoint(4, 7)
        self.tick()
        self.assertFalse(self.card.isVisible())
        self.p.press = None
        self.tick()
        self.assertTrue(self.card.isVisible())
        self.assertEqual(self.card.kind, Kind.LUNCH)
        self.assertFalse(self.p.geometry().intersects(self.card.geometry()))
        self.assertTrue(self.p.area.contains(self.card.geometry()))
        self.p.greet()
        self.assertFalse(self.card.isVisible())
        self.assertEqual(self.plan.seen[Kind.LUNCH], '2026-05-05')

    def test_settings_apply_cancel_reset_and_quiet_hour_validation(self):
        self.c.configure()
        d = self.c.dialog
        d.fields['chat'].click()
        self.assertFalse(d.fields['chat_minutes'].isEnabled())
        d.reject()
        self.assertTrue(self.plan.routine.chat)
        self.c.configure()
        self.assertTrue(d.fields['chat_minutes'].isEnabled())
        d.fields['quiet'].setChecked(True)
        d.fields['quiet_start'].setTime(QTime(9, 30))
        d.fields['quiet_end'].setTime(QTime(9, 30))
        self.assertFalse(d.save_button.isEnabled())
        d.fields['quiet_end'].setTime(QTime(10, 0))
        d.fields['work_minutes'].setValue(51)
        d.fields['rest_minutes'].setValue(12)
        d.fields['reminder_level'].setCurrentIndex(1)
        d.save_button.click()
        self.assertFalse(d.isVisible())
        self.assertEqual(Routine.load(self.prefs).work_minutes, 51)
        self.assertEqual(Routine.load(self.prefs).rest_minutes, 12)
        self.assertEqual(Routine.load(self.prefs).reminder_level, 1)
        self.c.configure()
        d.defaults.click()
        self.assertEqual(d.routine(), Routine())
        d.reject()
        self.assertEqual(self.plan.routine.work_minutes, 51)

    def test_pause_and_preview_do_not_consume_a_daily_slot(self):
        self.c.pause()
        self.c.update_menu()
        self.assertIn('恢复', self.c.mute_action.text())
        self.assertFalse(self.c.rest_action.isEnabled())
        self.ready(Kind.CHAT)
        self.assertFalse(self.card.isVisible())
        self.c.offer(Kind.DINNER)
        self.tick()
        self.assertTrue(self.card.isVisible())
        self.assertFalse(any(self.plan.seen.values()))
        self.c.pause()
        self.assertFalse(self.card.isVisible())
        self.assertFalse(self.plan.silent(self.now))
