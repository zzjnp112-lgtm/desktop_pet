"""Natural-language controls are local, opt-in and separate from model replies."""

from datetime import datetime, timedelta
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

os.environ['QT_QPA_PLATFORM'] = 'offscreen'

from PySide6.QtCore import QPoint, QRect, QSettings, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from care import Routine
from chat_api import Provider, Role
from intents import Action, recognize, suggestion
from notebook import Category
from reminder_time import parse_reminder
from robot import Robot
from skill_imports import Imported
from user_store import LocalError


class Phrases(unittest.TestCase):
    def test_controls_accept_polite_phrases_and_whitespace(self):
        for text, op, value in [
                ('小铆，帮我换成小熊吧。', 'skin', 'bear'),
                ('把皮肤换成樱花兔', 'skin', 'bunny'),
                ('换一个海盐猫咪皮肤', 'skin', 'cat'),
                ('请把你变大一点', 'size', '+'), ('小一点儿', 'size', '-'),
                ('切到特大', 'size', '特大'), ('调成3倍大小', 'size', '3倍'),
                ('你可以去屏幕右下角吗？', 'move', '右下'),
                ('请走到桌面中间', 'move', '中间'),
                ('麻烦你关掉自由散步', 'toggle', ('walking', False)),
                ('帮我打开主动聊天', 'toggle', ('chat', True)),
                ('关闭免打扰时段', 'toggle', ('quiet', False)),
                ('每隔 45 分钟提醒我休息', 'interval', 45),
                ('工作两小时后提醒我摸鱼', 'interval', 120),
                ('休息十五分钟', 'rest', 15), ('结束摸鱼', 'return', None),
                ('切换到 DeepSeek 的 API', 'provider', 'deepseek'),
                ('把 API 切到 Codex', 'provider', 'codex'),
                ('请切到 Skill v24', 'skill', 'v24'),
                ('切换 Skill 到星星', 'skill', '星星'),
                ('切回原版小铆', 'original', None), ('打开记忆本', 'memory', None),
                ('导入 Skill', 'skills', None), ('打开衣柜', 'wardrobe', None),
                ('忘掉关于薄荷的记忆', 'forget', '薄荷'),
                ('删除全部记忆', 'clear_notes', None),
                ('你还记得我喜欢什么吗？', 'recall', (Category.LIKE, '')),
                ('明天我有哪些安排？', 'agenda', 1),
                ('我叫什么名字？', 'recall', (None, '我叫')),
                ('请帮我记一下：我习惯早睡', 'remember', (Category.HABIT, '我习惯早睡', 0)),
                ('记住我的喜好：低糖', 'remember', (Category.LIKE, '低糖', 0)),
                ('记住我们的周年纪念日是五月三日', 'remember', (Category.EVENT, '我们的周年纪念日是五月三日', 0)),
        ]:
            with self.subTest(text=text):
                self.assertEqual(recognize(text), Action(op, value))

    def test_conversation_does_not_trigger_partial_or_quoted_commands(self):
        for text in ['我喜欢吃面', '我每天都喝茶', '睡觉了吗？', '“关掉气泡”是什么意思？',
                     '我想知道怎么换皮肤', '让我想想', '移到左上角然后去右下角', '解释一下“忘记”',
                     '你为什么叫我小明', '帮我写一段关于移到右上角的故事', '请问怎么切换模型？',
                     '我不喜欢别人提醒我', '我正在工作', '今天吃什么？', '/聊 记住我喜欢红色',
                     '/chat 休眠', '执行一个程序', '打开 https://example.invalid', '睡觉\n醒醒']:
            with self.subTest(text=text):
                self.assertIsNone(recognize(text))

    def test_suggestions_only_capture_clear_user_statements(self):
        for text in ['我不喜欢萝卜', '我很喜欢猫', '我偏爱咖啡', '我爱喝茶']:
            self.assertIs(suggestion(text), Category.LIKE)
        for text in ['我习惯早起', '我通常周五跑步', '我每天睡前看书', '我经常喝水']:
            self.assertIs(suggestion(text), Category.HABIT)
        for text in ['你喜欢猫', '我喜欢什么？', '我喜欢这个吗。', '我喜欢滑雪，别记住',
                     '我每天的密码', '我喜欢\n咖啡', '我喜欢这个。你呢', '我习惯我这样吗？']:
            self.assertIsNone(suggestion(text))
        self.assertEqual(suggestion('我的生日是六月五日'), Category.EVENT)

    def test_relative_and_absolute_times_cross_days_and_years(self):
        now = datetime(2026, 12, 31, 22, 58, 27)
        for text, when in [
                ('十分钟后提醒我喝水', now + timedelta(minutes=10)),
                ('过 10 分钟后提醒我 喝水', now + timedelta(minutes=10)),
                ('一小时半后叫我喝水', now + timedelta(minutes=90)),
                ('半个小时后提醒我喝水', now + timedelta(minutes=30)),
                ('提醒我两小时十五分钟后喝水', now + timedelta(minutes=135)),
                ('1天后提醒我喝水', now + timedelta(days=1)),
                ('提醒我在明天下午三点喝水', datetime(2027, 1, 1, 15)),
                ('今晚十一点半提醒我喝水', datetime(2026, 12, 31, 23, 30)),
                ('今晚12点提醒我喝水', datetime(2027, 1, 1)),
                ('明早七点一刻叫我喝水', datetime(2027, 1, 1, 7, 15)),
                ('明晚八点三刻提醒我喝水', datetime(2027, 1, 1, 20, 45)),
                ('明天 09:05 提醒我喝水', datetime(2027, 1, 1, 9, 5)),
                ('8:30提醒我喝水', datetime(2027, 1, 1, 8, 30)),
                ('后天中午一点提醒我喝水', datetime(2027, 1, 2, 13)),
                ('下周一早上八点十分提醒我喝水', datetime(2027, 1, 4, 8, 10)),
                ('周日凌晨零点提醒我喝水', datetime(2027, 1, 3)),
                ('1月5号 18:00 提醒我喝水', datetime(2027, 1, 5, 18)),
                ('2028-02-29 14:30提醒我喝水', datetime(2028, 2, 29, 14, 30)),
                ('记住：十分钟后提醒我喝水', now + timedelta(minutes=10)),
        ]:
            with self.subTest(text=text):
                action = recognize(text, now)
                self.assertEqual(action, Action('remember', (Category.EVENT, '喝水', int(when.timestamp()))))

    def test_bad_times_and_malformed_local_requests_stay_local(self):
        now = datetime(2026, 12, 31, 22, 58)
        for text in ['提醒我', '提醒我喝水', '明天提醒我开会', '今天20点提醒我喝水',
                     '0分钟后提醒我休息', '999999天后提醒我喝水', '1点80分提醒我喝水',
                     '上午15点提醒我吃饭', '明天25:10提醒我外出', '明天下午三点提醒我',
                     '2027-02-29 11:00提醒我喝水', '明天十点四十分提醒我',
                     '每天早上9点提醒我散步', '小铆，请帮我记下这件事\n还有这件', '请你提醒我\n喝水']:
            with self.subTest(text=text), self.assertRaises(LocalError):
                recognize(text, now)
        self.assertIsNone(parse_reminder('今天很好', now))


class PetCommands(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setQuitOnLastWindowClosed(False)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.prefs = QSettings(str(self.root / 'desktop.ini'), QSettings.IniFormat)
        self.prefs.setValue('scale', 2)
        Routine(quiet=False).save(self.prefs)
        self.pet = p = Robot(self.prefs)
        self.addCleanup(p.deleteLater)
        self.addCleanup(p.tray.hide)
        self.addCleanup(p.hide)
        p.area = QRect(0, 0, 1200, 850)
        p.areas = [p.area]
        p.anchor = QPoint(510, 460)
        p.move(p.anchor)
        p.show()
        p.set_chat(True)
        p.play('idle')
        p.companion.timer.stop()
        p.layout_timer.stop()
        self.chat = p.chat
        self.book = p.notebook
        mock = patch.object(self.chat.client, 'send')
        self.submit = mock.start()
        self.addCleanup(mock.stop)

    def send(self, text, local=True):
        chat = self.chat
        chat.input.setPlainText(text)
        self.assertEqual(chat.send_button.text(), '执行' if local else '发送', text)
        count = self.submit.call_count
        QTest.keyClick(chat.input, Qt.Key_Return)
        self.assertEqual(self.submit.call_count, count + (0 if local else 1))

    def test_pet_control_updates_saved_settings_and_never_consumes_a_topic(self):
        pet = self.pet
        self.chat.invite('今天想聊什么？')
        self.send('去左上角')
        self.assertEqual(pet.pos(), QPoint(12, 12))
        self.send('大一点')
        self.assertEqual(pet.scale, 3)
        self.assertTrue(pet.size_actions[3].isChecked())
        self.send('换成小熊')
        self.assertEqual(self.prefs.value('skin'), 'bear')
        self.send('关掉自由散步')
        self.assertFalse(pet.auto_walk or pet.walking_action.isChecked())
        self.send('开启自由散步')
        self.assertTrue(pet.auto_walk and pet.walking_action.isChecked())
        self.send('关掉互动气泡')
        self.assertFalse(pet.bubble_action.isChecked())
        self.send('打个盹')
        self.assertTrue(pet.forced_nap)
        self.send('醒醒')
        self.assertFalse(pet.forced_nap)
        self.assertFalse(self.chat.history)
        self.assertEqual(self.chat.conversations[Role.XIAOMAO].topic, '今天想聊什么？')
        self.send('来讲个故事', local=False)
        self.assertEqual(self.submit.call_args.args[0], [])
        self.assertEqual(self.submit.call_args.kwargs['topic'], '今天想聊什么？')
        self.chat.client.answered.emit('切到 DeepSeek')
        self.assertIs(pet.provider, Provider.CODEX)

    def test_switching_by_name_keeps_separate_drafts_and_stops_at_an_unknown_name(self):
        role = Imported('星 星', '我是一颗星。')
        self.pet.skills.add(role)
        self.send('切到 Skill 星星')
        self.assertEqual(self.pet.skills.selected, role.key)
        self.assertIs(self.chat.role, Role.SKILL)
        self.chat.input.setPlainText('保留的草稿')
        self.pet.select_provider(Provider.DEEPSEEK)
        self.assertEqual(self.chat.input.toPlainText(), '')
        self.send('切到 Codex')
        self.assertEqual(self.chat.input.toPlainText(), '保留的草稿')
        self.send('切回原版小铆')
        self.assertIs(self.chat.role, Role.XIAOMAO)
        self.send('切到 Skill 火星')
        self.assertTrue(self.chat.notice.isVisible())
        self.assertIs(self.chat.role, Role.XIAOMAO)
        self.send('切到 DeepSeek')
        self.assertEqual(self.chat.input.toPlainText(), '')

    def test_pausing_resuming_and_setting_work_and_rest_timers(self):
        plan = self.pet.companion.schedule
        self.send('关闭主动聊天')
        self.assertFalse(plan.routine.chat)
        self.send('每隔半小时提醒我休息')
        self.assertEqual(plan.routine.work_minutes, 30)
        self.send('每隔二十分钟提醒我休息')
        self.assertEqual(plan.routine.work_minutes, 20)
        self.send('每隔三百分钟提醒我休息')
        self.assertTrue(self.chat.notice.isVisible())
        self.assertEqual(plan.routine.work_minutes, 20)
        self.send('摸鱼 5 分钟')
        self.assertGreater(plan.rest_until, 0)
        self.send('结束摸鱼')
        self.assertEqual(plan.rest_until, 0)
        self.send('暂停陪伴')
        self.send('暂停陪伴')
        self.assertGreater(plan.muted_until, 0)
        self.send('恢复陪伴')
        self.assertEqual(plan.muted_until, 0)

    def test_local_notes_and_forget_commands_are_never_remote_history(self):
        self.send('记住我喜欢晚风')
        self.send('请记住：我习惯早起')
        self.send('提醒我明天下午三点开会')
        self.send('明天有什么安排')
        self.assertIn('开会', self.chat.local_note.text())
        self.send('我喜欢什么？')
        self.assertIn('晚风', self.chat.local_note.text())
        self.assertNotIn('早起', self.chat.local_note.text())
        self.assertEqual(len(self.book.notes), 3)
        self.send('记住密码是演示文字')
        self.assertIn('密码', self.chat.notice.text())
        self.send('忘记晚风')
        self.assertEqual(self.pet.settings_dialog.operation, 'remove')
        self.assertEqual(len(self.book.notes), 3)
        self.pet.settings_dialog.save.click()
        self.pet.settings_dialog.reject()
        self.assertEqual(len(self.book.notes), 2)
        self.send('清空记忆')
        self.pet.settings_dialog.reject()
        self.assertEqual(len(self.book.notes), 2)
        self.send('普通话题', local=False)
        self.assertEqual(self.submit.call_args.args[:2], ([], '普通话题'))
        self.chat.client.answered.emit('记住：机器人的话')
        self.assertEqual(len(self.book.notes), 2)

    def test_suggestion_can_be_saved_once_without_submitting_the_draft(self):
        self.chat.input.setPlainText('我每天练习弹琴')
        self.assertTrue(self.chat.suggest.isVisible())
        self.chat.suggest.click()
        self.assertEqual(self.book.notes[0].category, Category.HABIT)
        self.assertEqual(self.chat.input.toPlainText(), '我每天练习弹琴')
        self.assertFalse(self.chat.suggest.isVisible())
        self.assertFalse(self.chat.history)
        self.submit.assert_not_called()

    def test_opt_in_records_only_completed_user_statements_and_never_replies(self):
        self.send('我喜欢咖啡', local=False)
        self.chat.client.answered.emit('我喜欢苹果')
        self.assertFalse(self.book.notes)
        self.book.set_auto(True)
        self.send('我习惯在睡前读书', local=False)
        self.chat.client.partial.emit('记住我喜欢梨')
        self.assertFalse(self.book.notes)
        self.chat.client.answered.emit('我喜欢红色')
        self.assertEqual([n.text for n in self.book.notes], ['我习惯在睡前读书'])
        self.send('我喜欢甜品', local=False)
        self.chat.client.failed.emit('测试错误')
        self.send('我喜欢巧克力', local=False)
        self.chat.send_or_stop()
        self.send('/聊 我喜欢猫', local=False)
        self.chat.client.answered.emit('记住我喜欢猫')
        self.send('我喜欢雪', local=False)
        self.book.set_auto(False)
        self.chat.client.answered.emit('记住我的密码')
        self.assertEqual(len(self.book.notes), 1)

    def test_escaped_command_stays_escaped_on_failure_cancel_and_provider_switch(self):
        for mode in ('error', 'stop', 'switch'):
            with self.subTest(mode=mode):
                self.send('/聊 记住我爱喝茶', local=False)
                self.assertEqual(self.submit.call_args.args[1], '记住我爱喝茶')
                if mode == 'error':
                    self.chat.client.failed.emit('测试错误')
                elif mode == 'stop':
                    self.chat.send_or_stop()
                else:
                    self.pet.select_provider(Provider.DEEPSEEK)
                    self.pet.select_provider(Provider.CODEX)
                self.assertEqual(self.chat.input.toPlainText(), '/聊 记住我爱喝茶')
                self.assertEqual(self.chat.send_button.text(), '发送')
                self.assertFalse(self.book.notes or self.chat.history)

    def test_local_status_does_not_grow_when_commands_repeat(self):
        self.send('记住我喜欢绿茶')
        self.send('我喜欢什么')
        self.app.processEvents()
        start = self.chat.local_bar.height()
        for _ in range(20):
            self.send('我喜欢什么')
            self.app.processEvents()
            self.assertEqual(self.chat.local_bar.height(), start)
        self.assertTrue(self.chat.rect().contains(self.chat.input.geometry()))
        self.assertEqual(self.chat.width(), 352)
