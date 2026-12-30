"""Connect the local companion schedule to the pet's menu, chat and transient cards."""

from datetime import datetime

from PySide6.QtCore import QObject, QTimer

from care import DAILY, Kind, Lines, Schedule, minute_of_day
from care_view import CareCard, CareSettings
from chat_api import Role
from idle_time import IdleTime
from user_store import LocalError


def short_time(ts):
    return datetime.fromtimestamp(ts).strftime('%H:%M')


class Companion(QObject):
    def __init__(self, pet):
        super().__init__(pet)
        self.pet = pet
        self.schedule = Schedule(pet.prefs, datetime.now())
        self.lines = Lines()
        self.idle = IdleTime()
        self.destroyed.connect(self.idle.close)
        self.card = CareCard(pet)
        self.card.primary.connect(self.act)
        self.card.later.connect(self.later)
        self.card.shuffle.connect(self.shuffle)
        self.dialog = None
        self.event_key = ''
        self.delivered_events = set()
        self.timer = QTimer(self)
        self.timer.setInterval(5000)
        self.timer.timeout.connect(self.poll)
        self.menu = pet.menu.addMenu('陪伴与提醒')
        self.status = self.menu.addAction('')
        self.status.setEnabled(False)
        self.ask_action = self.menu.addAction('主动聊一句', lambda: self.offer(Kind.CHAT))
        self.rest_action = self.menu.addAction('现在摸鱼', self.toggle_rest)
        self.mute_action = self.menu.addAction('暂停陪伴 1 小时', self.pause)
        self.menu.addSeparator()
        self.preview = self.menu.addMenu('看看提醒')
        self.preview_rest = self.preview.addAction(Kind.REST.value, lambda: self.offer(Kind.REST))
        for kind in DAILY:
            self.preview.addAction(kind.value, lambda checked=False, k=kind: self.offer(k))
        self.settings_action = self.menu.addAction('陪伴设置…', self.configure)
        self.menu.aboutToShow.connect(self.update_menu)

    def configuring(self):
        return self.dialog is not None and self.dialog.isVisible()

    def blocked(self):
        pet = self.pet
        return (not pet.isVisible() or pet.through or pet.chat_enabled or pet.forced_nap
                or pet.settings_dialog is not None or self.configuring()
                or (pet.chat is not None and pet.chat.pending is not None))

    def update_menu(self):
        now, plan = datetime.now(), self.schedule
        ts = now.timestamp()
        cfg = plan.routine
        muted = ts < plan.muted_until
        sleeping = cfg.silent(minute_of_day(now))
        resting = plan.rest_until > ts
        if muted:
            label = f'暂停到 {short_time(plan.muted_until)}'
        elif sleeping:
            label = f'免打扰到 {cfg.quiet_end // 60:02d}:{cfg.quiet_end % 60:02d}'
        elif self.blocked():
            label = '当前暂不打扰'
        elif resting:
            label = f'摸鱼中 · {short_time(plan.rest_until)} 回来'
        elif plan.later_until > ts:
            label = f'{short_time(plan.later_until)} 再提醒休息'
        elif cfg.breaks:
            left = max(0, cfg.work_minutes - int(plan.work // 60))
            label = f'再用 {left} 分钟提醒休息' if left else '下一次提醒即将到来'
        else:
            label = '陪伴中' if cfg.chat or cfg.daily else '自动提醒已关闭'
        self.status.setText(label)
        self.mute_action.setText('恢复陪伴' if muted else '暂停陪伴 1 小时')
        self.rest_action.setText('提前结束摸鱼' if resting else f'现在摸鱼 {cfg.rest_minutes} 分钟')
        self.rest_action.setEnabled(resting or (not self.blocked() and not plan.silent(now)))
        self.preview.setEnabled(not self.blocked() and not resting)
        self.preview_rest.setEnabled(not plan.silent(now))
        self.ask_action.setEnabled(not self.blocked() and not resting and self.can_invite())
        self.settings_action.setEnabled(self.pet.isVisible())

    def configure(self):
        if self.dialog is None:
            self.dialog = CareSettings(self.pet)
            self.dialog.accepted.connect(self.apply)
        if not self.dialog.isVisible():
            self.card.conceal()
            if self.pet.clip == 'walk':
                self.pet.play('idle')
            self.dialog.load(self.schedule.routine)
            note = ('键鼠空闲 2 分钟暂停计时，5 分钟重算连续使用时间。'
                    if self.idle.display else '系统未提供空闲时长，将按陪伴开启时间计时。')
            self.dialog.idle_note.setText(note)
            self.dialog.adjustSize()
            bounds = self.dialog.rect()
            bounds.moveCenter(self.pet.area.center())
            self.dialog.move(bounds.topLeft())
            self.dialog.show()
        self.dialog.raise_()
        self.dialog.activateWindow()

    def apply(self):
        self.schedule.set_routine(self.dialog.routine(), datetime.now())

    def pause(self):
        self.card.conceal()
        self.schedule.pause(datetime.now())

    def toggle_rest(self):
        self.card.conceal()
        now = datetime.now()
        if self.schedule.rest_until > now.timestamp():
            self.schedule.rest(now, 0)
        else:
            self.start_rest(now)

    def start_rest(self, now):
        if not self.blocked() and not self.schedule.silent(now):
            self.schedule.rest(now, self.schedule.routine.rest_minutes)
            self.offer(Kind.START, now)

    def can_invite(self):
        return self.pet.chat is None or self.pet.chat.can_invite()

    def poll(self):
        self.check(datetime.now(), self.idle.seconds())

    def check(self, now, idle):
        pet = self.pet
        blocked = self.blocked()
        kind = self.schedule.tick(now, idle, blocked, self.can_invite())
        if self.check_event(now, idle):
            return
        if (blocked or (idle is not None and idle >= 120)
                or (self.card.automatic and self.schedule.silent(now))):
            self.card.conceal()
            return
        if self.card.kind is Kind.START and self.schedule.rest_until <= now.timestamp():
            self.card.conceal()
        if (not kind or pet.menu.isVisible() or self.card.isVisible() or
                pet.press is not None or pet.flight is not None or pet.chat_toggle.isActive()
                or pet.bubble.isVisible() or pet.clip not in ('idle', 'walk', 'sleep')):
            return
        if self.offer(kind, now, automatic=True):
            self.schedule.delivered(kind, now)

    def check_event(self, now, idle):
        """Show due notes only on an available desktop. A failed placement stays pending."""
        pet = self.pet
        if (not pet.isVisible() or pet.through or pet.forced_nap or self.configuring()
                or pet.settings_dialog is not None or self.schedule.silent(now)
                or (idle is not None and idle >= 120)):
            return False
        if self.card.kind is Kind.EVENT and self.card.isVisible():
            return True
        if (pet.menu.isVisible() or self.card.isVisible() or pet.press is not None
                or pet.flight is not None or pet.chat_toggle.isActive() or pet.bubble.isVisible()
                or pet.clip not in ('idle', 'walk', 'sleep')):
            return False
        book = pet.notebook
        note = book.next_due(now, self.delivered_events)
        if note is None:
            if (pet.chat_enabled and pet.chat is not None
                    and 0 < self.schedule.rest_until <= now.timestamp()):
                text = self.lines.pick(Kind.BACK, pet.uses_skill())
                if pet.chat.show_reminder('rest', '摸鱼结束\n' + text):
                    self.schedule.delivered(Kind.BACK, now)
                    return True
            return False
        if pet.chat_enabled:
            text = note.text if len(note.text) <= 42 else note.text[:41] + '…'
            message = '事项提醒 · ' + note.time_label() + '\n' + text
            if pet.chat is None or not pet.chat.show_reminder(note.key, message):
                return False
        else:
            text = note.text if len(note.text) <= 50 else note.text[:49] + '…'
            if not self.card.pop(Kind.EVENT, text, False, note.time_label(), 0, pet.area, True,
                                 self.schedule.routine.reminder_level == 1):
                return False
            self.event_key = note.key
            if pet.clip in ('walk', 'sleep'):
                pet.play('idle')
        try:
            book.delivered(note)
        except LocalError:
            self.delivered_events.add((note.key, note.due))
            pet.tray.setToolTip('小铆 · 提醒状态写入失败，重启后可能再次提醒。')
        return True

    def offer(self, kind, now=None, automatic=False):
        """Only a user-requested preview can bypass the periodic schedule."""
        if self.blocked() or (kind is Kind.CHAT and not self.can_invite()):
            return False
        now = now or datetime.now()
        plan, pet = self.schedule, self.pet
        if kind is Kind.REST and plan.silent(now):
            return False
        skill = pet.uses_skill()
        text = self.lines.pick(kind, skill, short_time(plan.rest_until))
        shown = self.card.pop(kind, text, skill, now.strftime('%H:%M'),
                              plan.routine.rest_minutes, pet.area, automatic,
                              automatic and plan.routine.reminder_level == 1)
        if shown and pet.clip in ('walk', 'sleep'):
            pet.play('idle')
        return shown

    def act(self):
        card = self.card
        kind, skill, text = card.kind, card.skill, card.message.text()
        card.conceal()
        if kind is Kind.CHAT and not self.blocked() and self.can_invite():
            self.pet.set_chat(True)
            chat = self.pet.chat
            if chat is not None and (chat.role is Role.SKILL) == skill:
                chat.invite(text)
                self.schedule.company = 0
        elif kind is Kind.REST:
            self.start_rest(datetime.now())
        elif kind is Kind.START:
            self.schedule.rest(datetime.now(), 0)
        elif kind is Kind.EVENT:
            self.pet.open_notebook(key=self.event_key)
        elif kind is not None:
            self.pet.greet()

    def shuffle(self):
        if self.card.kind is Kind.CHAT:
            self.card.set_message(self.lines.pick(Kind.CHAT, self.card.skill))

    def later(self):
        if self.card.kind is Kind.REST:
            self.card.conceal()
            self.schedule.remind_later(datetime.now())

    def resume(self):
        self.schedule.last = datetime.now().timestamp()
        self.timer.start()

    def hide(self):
        self.timer.stop()
        self.card.conceal()
        if self.configuring():
            self.dialog.reject()
