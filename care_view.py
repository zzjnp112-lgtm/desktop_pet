"""Quiet, non-activating invitations and a separate keyboard-accessible settings window."""

from PySide6.QtCore import QPoint, QRect, Qt, QTime, QTimer, Signal
from PySide6.QtGui import QColor, QCursor, QGuiApplication, QPainter, QPolygon, QRegion
from PySide6.QtWidgets import (QAbstractSpinBox, QCheckBox, QComboBox, QDialog, QFrame, QGridLayout,
                               QHBoxLayout, QLabel, QPushButton, QSpinBox, QTimeEdit, QVBoxLayout, QWidget)

from care import DAILY, LIMITS, Kind, Routine
from reaction_bubble import bubble_position


STYLE = """
QWidget { color: #203750; font-family: "Noto Sans CJK SC", sans-serif; font-size: 14px; }
QLabel { background: transparent; }
QLabel#name { font-weight: bold; font-size: 16px; }
QLabel#hint { color: #4a6374; font-size: 12px; }
QPushButton { background: #fffdf6; border: 1px solid #8293a0; border-radius: 6px;
              font-weight: bold; font-size: 13px; padding: 4px 10px; }
QPushButton:hover { background: #fef0d1; }
QPushButton:pressed { background: #ffd691; }
QPushButton#go { background: #ffbf67; border: 2px solid #24344e; }
QPushButton#go:hover { background: #ffda92; }
QPushButton#go:pressed { background: #f4a449; }
QPushButton#close { background: transparent; border: none; font-size: 19px; padding: 0; }
QPushButton#close:hover { background: #fffaf0; }
QPushButton:focus, QSpinBox:focus, QTimeEdit:focus, QComboBox:focus { border: 2px solid #12867c; }
QPushButton:disabled { background: #ece9e0; color: #717f8a; }
QSpinBox, QTimeEdit, QComboBox { background: #fff; border: 1px solid #778e96; border-radius: 5px;
                      padding: 3px 4px; min-height: 22px; }
QSpinBox:disabled, QTimeEdit:disabled, QComboBox:disabled { background: #eeeae2; color: #73838a; border-color: #bcbcb5; }
QCheckBox { font-weight: bold; spacing: 7px; }
QCheckBox::indicator { width: 16px; height: 16px; }
QFrame#group { border: 1px solid #bbc9c6; border-radius: 9px; background: #fffef9; }
QFrame#heading { background: #c6f5e6; border-radius: 9px; }
QDialog { background: #fff9eb; }
"""


def _clip(kind):
    if kind in (Kind.START, Kind.NIGHT):
        return 'sleep', 2
    if kind is Kind.REST:
        return 'pat', 2
    if kind in (Kind.BACK, Kind.MORNING):
        return 'wake', 1
    return 'wave', 2


class CareCard(QWidget):
    """The explicit buttons handle replies. Showing a card never opens the chat panel."""

    primary = Signal()
    later = Signal()
    shuffle = Signal()

    def __init__(self, pet):
        super().__init__(pet, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint |
                         Qt.WindowDoesNotAcceptFocus)
        self.setWindowTitle('小铆陪伴卡片')
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setStyleSheet(STYLE)
        self.setFocusPolicy(Qt.NoFocus)
        self.timeout = QTimer(self)
        self.timeout.setSingleShot(True)
        self.timeout.timeout.connect(self.conceal)
        self.kind = None
        self.skill = False
        self.automatic = False
        self.force = False
        self.accent = '#b5f1de'
        layout = QVBoxLayout(self)
        layout.setContentsMargins(13, 3, 10, 11)
        layout.setSpacing(7)
        top = QHBoxLayout()
        self.avatar = QLabel()
        self.avatar.setFixedSize(34, 34)
        top.addWidget(self.avatar)
        self.title = QLabel(objectName='name')
        top.addWidget(self.title)
        self.time = QLabel(objectName='hint')
        top.addWidget(self.time, 1)
        close = QPushButton('×', objectName='close')
        close.setFixedSize(26, 26)
        close.setAccessibleName('关闭这条提醒')
        close.clicked.connect(self.conceal)
        top.addWidget(close)
        layout.addLayout(top)
        self.message = QLabel()
        self.message.setTextFormat(Qt.PlainText)
        self.message.setWordWrap(True)
        self.message.setAlignment(Qt.AlignVCenter | Qt.AlignLeft)
        self.message.setContentsMargins(3, 1, 5, 0)
        layout.addWidget(self.message, 1)
        buttons = QHBoxLayout()
        buttons.addStretch()
        self.snooze = QPushButton('10 分钟后')
        self.snooze.clicked.connect(self.later)
        self.next_topic = QPushButton('换个话题')
        self.next_topic.clicked.connect(self.shuffle)
        self.go = QPushButton(objectName='go')
        self.go.clicked.connect(self.primary)
        for button in (self.snooze, self.next_topic, self.go):
            button.setFixedHeight(32)
            buttons.addWidget(button)
        layout.addLayout(buttons)
        for button in (self.snooze, self.next_topic, self.go, close):
            button.setCursor(Qt.PointingHandCursor)
            button.setFocusPolicy(Qt.NoFocus)

    def set_message(self, text):
        self.message.setText(text)
        self.setAccessibleName(f'{self.title.text()}　{text}')

    def pop(self, kind, text, skill, clock, minutes, area, automatic, force=False):
        """Show a reminder card, optionally centered until the user dismisses it."""
        self.conceal()
        force = bool(force and automatic)
        self.force = force
        self.setWindowFlag(Qt.WindowDoesNotAcceptFocus, not force)
        self.setAttribute(Qt.WA_ShowWithoutActivating, not force)
        self.setFocusPolicy(Qt.StrongFocus if force else Qt.NoFocus)
        self.avatar.setPixmap(self.parentWidget().atlas.sprite(*_clip(kind), 1, False)[0]
                              .scaled(34, 34, Qt.KeepAspectRatio, Qt.FastTransformation))
        self.title.setText(('强制提醒 · ' if force else '') + kind.value)
        self.time.setText(clock)
        self.set_message(text)
        self.next_topic.setVisible(kind is Kind.CHAT)
        self.snooze.setVisible(kind is Kind.REST and automatic)
        self.go.setText({Kind.CHAT: '聊两句', Kind.EVENT: '查看记忆', Kind.REST: f'摸鱼 {minutes} 分钟',
                         Kind.START: '提前结束', Kind.BACK: '回来啦',
                         Kind.NIGHT: '晚安'}.get(kind, '知道啦'))
        self.accent = {Kind.REST: '#ffe4ad', Kind.START: '#ffe4ad',
                       Kind.NIGHT: '#dfd9ff'}.get(kind, '#b5f1de')
        if force:
            self.accent = '#ffc4a8'
            text = text.rstrip() + '\n请先处理这条提醒，或选择稍后提醒。'
            self.set_message(text)
        width = min(area.width(), 620 if force else 302)
        if force and area.width() > 284:
            width = min(area.width() - 32, 620)
        if width < 252:
            return False
        height = max(190 if force else 130,
                     self.message.heightForWidth(width - (52 if force else 28))
                     + (131 if force else 93))
        self.setFixedSize(width, height)
        if force:
            point = QPoint(area.center().x() - width // 2, area.center().y() - height // 2)
            point.setX(max(area.left(), min(point.x(), area.right() - width + 1)))
            point.setY(max(area.top(), min(point.y(), area.bottom() - height + 1)))
            placement = (point,)
        else:
            placement = bubble_position(self.parentWidget().geometry(), area, self.size(), QRect())
            if not placement:
                return False
        if automatic and not force and QRect(placement[0], self.size()).contains(QCursor.pos()):
            return False
        self.kind, self.skill = kind, skill
        self.automatic = automatic
        self.move(placement[0])
        w, h = width, height
        outline = [(0, 7), (7, 0), (w-7, 0), (w, 7), (w, h-7), (w-7, h), (7, h), (0, h-7)]
        self.setMask(QRegion(QPolygon([QPoint(x, y) for x, y in outline])))
        self.show()
        if force:
            self.raise_()
            self.activateWindow()
            self.go.setFocusPolicy(Qt.StrongFocus)
            self.go.setFocus()
        else:
            self.go.setFocusPolicy(Qt.NoFocus)
        self.update()
        if force:
            self.timeout.stop()
        else:
            self.timeout.start(20000)
        return True

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor('#203750'))
        painter.fillRect(self.rect().adjusted(2, 2, -2, -2), QColor('#fffaf0'))
        painter.fillRect(2, 2, self.width() - 4, 36, QColor(self.accent))
        painter.fillRect(2, 38, self.width() - 4, 2, QColor('#203750'))
        painter.end()

    def enterEvent(self, event):
        self.timeout.stop()
        super().enterEvent(event)

    def leaveEvent(self, event):
        if self.isVisible() and not self.force:
            self.timeout.start(10000)
        super().leaveEvent(event)

    def conceal(self):
        if self.isVisible():
            self.hide()
            if QGuiApplication.platformName() == 'xcb':
                self.destroy()
        self.timeout.stop()
        self.kind = None
        self.force = False


class CareSettings(QDialog):
    """Stage changes until Save. The existing plan keeps its timers on cancellation."""

    def __init__(self, pet):
        super().__init__(pet, Qt.Tool | Qt.WindowTitleHint | Qt.WindowCloseButtonHint)
        self.setWindowTitle('小铆 · 陪伴设置')
        self.setStyleSheet(STYLE)
        self.fields = {}
        layout = QVBoxLayout(self)
        layout.setContentsMargins(15, 14, 15, 14)
        layout.setSpacing(10)
        banner = QFrame(objectName='heading')
        header = QHBoxLayout(banner)
        header.setContentsMargins(12, 7, 12, 7)
        self.avatar = QLabel()
        self.update_skin(pet.atlas)
        header.addWidget(self.avatar)
        heading = QVBoxLayout()
        heading.setSpacing(1)
        heading.addWidget(QLabel('小铆的陪伴计划', objectName='name'))
        heading.addWidget(QLabel('我先说一句，等你回复才会联系模型。', objectName='hint'))
        header.addLayout(heading, 1)
        layout.addWidget(banner)

        def group():
            box = QFrame(objectName='group')
            grid = QGridLayout(box)
            grid.setContentsMargins(13, 10, 13, 10)
            grid.setHorizontalSpacing(8)
            grid.setVerticalSpacing(8)
            layout.addWidget(box)
            return grid

        def option(key, label):
            control = QCheckBox(label)
            self.fields[key] = control
            control.toggled.connect(self.validate)
            return control

        def duration(key, toggle, label):
            control = QSpinBox()
            self.fields[key] = control
            control.setRange(*LIMITS[key])
            control.setButtonSymbols(QAbstractSpinBox.PlusMinus)
            control.setSuffix(' 分钟')
            control.setAccessibleName(label)
            control.setFixedWidth(102)
            control.setEnabled(toggle.isChecked())
            toggle.toggled.connect(control.setEnabled)
            return control

        def clock(key, toggle, label):
            control = QTimeEdit()
            self.fields[key] = control
            control.setAccessibleName(label)
            control.setDisplayFormat('HH:mm')
            control.setButtonSymbols(QAbstractSpinBox.PlusMinus)
            control.setFixedWidth(91)
            control.timeChanged.connect(self.validate)
            control.setEnabled(toggle.isChecked())
            toggle.toggled.connect(control.setEnabled)
            return control

        intervals = group()
        intervals.setColumnStretch(1, 1)
        chat = option('chat', '主动聊天')
        rest = option('breaks', '摸鱼提醒')
        for i, (toggle, what, key) in enumerate([(chat, '每隔', 'chat_minutes'),
                                                  (rest, '连续使用', 'work_minutes')]):
            intervals.addWidget(toggle, i, 0)
            intervals.addWidget(QLabel(what), i, 1, Qt.AlignRight)
            intervals.addWidget(duration(key, toggle, toggle.text() + '间隔'), i, 2)
        intervals.addWidget(QLabel('每次休息'), 2, 1, Qt.AlignRight)
        intervals.addWidget(duration('rest_minutes', rest, '每次休息'), 2, 2)
        self.idle_note = QLabel(objectName='hint')
        intervals.addWidget(self.idle_note, 3, 0, 1, 3)

        strength = group()
        strength.setColumnStretch(1, 1)
        strength.addWidget(QLabel('提醒强度'), 0, 0)
        level = QComboBox()
        level.addItem('普通提醒', 0)
        level.addItem('强制提醒 · 屏幕中央置顶', 1)
        level.setAccessibleName('提醒强度')
        level.setToolTip('强制提醒只用于自动提醒，会停留在当前屏幕中央直到你处理或关闭。')
        self.fields['reminder_level'] = level
        level.currentIndexChanged.connect(self.validate)
        strength.addWidget(level, 0, 1)
        strength.addWidget(QLabel('强制提醒不会阻止系统操作。', objectName='hint'), 1, 0, 1, 2)

        schedule = group()
        daily = option('daily', '作息关怀')
        schedule.addWidget(daily, 0, 0, 1, 2, Qt.AlignLeft)
        schedule.addWidget(QLabel('按本机时间，每天各一次', objectName='hint'),
                           0, 2, 1, 2, Qt.AlignRight)
        for i, kind in enumerate(DAILY):
            row, col = i // 2 + 1, 2 * (i % 2)
            schedule.addWidget(QLabel(kind.value), row, col)
            schedule.addWidget(clock(kind.name.lower(), daily, kind.value), row, col + 1,
                               Qt.AlignRight)
        schedule.setColumnMinimumWidth(1, 125)

        night = group()
        quiet = option('quiet', '免打扰')
        night.addWidget(quiet, 0, 0, Qt.AlignLeft)
        night.setColumnStretch(0, 1)
        night.addWidget(clock('quiet_start', quiet, '免打扰开始'), 0, 1)
        night.addWidget(QLabel('至'), 0, 2)
        night.addWidget(clock('quiet_end', quiet, '免打扰结束'), 0, 3)
        self.hint = QLabel(objectName='hint')
        self.hint.setWordWrap(True)
        layout.addWidget(self.hint)

        bottom = QHBoxLayout()
        self.defaults = QPushButton('恢复默认')
        self.defaults.clicked.connect(lambda: self.load(Routine()))
        bottom.addWidget(self.defaults)
        bottom.addStretch()
        cancel = QPushButton('取消')
        cancel.clicked.connect(self.reject)
        bottom.addWidget(cancel)
        self.save_button = QPushButton('保存', objectName='go')
        self.save_button.setDefault(True)
        self.save_button.clicked.connect(self.accept)
        bottom.addWidget(self.save_button)
        layout.addLayout(bottom)
        self.setMinimumWidth(404)

    def done(self, result):
        super().done(result)
        # Bare X11 can leave Qt waiting for a window manager to acknowledge unmapping.
        if QGuiApplication.platformName() == 'xcb':
            self.destroy()

    def update_skin(self, atlas):
        self.avatar.setPixmap(atlas.sprite('wave', 2, 1, False)[0].scaled(50, 50))

    def load(self, cfg):
        for key, control in self.fields.items():
            value = getattr(cfg, key)
            if isinstance(control, QCheckBox):
                control.setChecked(value)
            elif isinstance(control, QSpinBox):
                control.setValue(value)
            elif isinstance(control, QComboBox):
                index = control.findData(value)
                control.setCurrentIndex(index if index >= 0 else 0)
            else:
                control.setTime(QTime(value // 60, value % 60))
        self.validate()

    def routine(self):
        data = {}
        for key, control in self.fields.items():
            if isinstance(control, QCheckBox):
                data[key] = control.isChecked()
            elif isinstance(control, QSpinBox):
                data[key] = control.value()
            elif isinstance(control, QComboBox):
                data[key] = control.currentData()
            else:
                data[key] = control.time().hour() * 60 + control.time().minute()
        return Routine(**data)

    def validate(self):
        cfg = self.routine()
        invalid = cfg.quiet and cfg.quiet_start == cfg.quiet_end
        skipped = '、'.join(k.value for k in DAILY if cfg.silent(cfg.time_for(k)))
        if invalid:
            text = '免打扰的开始和结束时间不能相同。'
        elif cfg.daily and skipped:
            text = f'免打扰期间会跳过{skipped}提醒。'
        else:
            text = '自动提醒不会打开聊天框。右键可暂停陪伴一小时。'
        self.save_button.setEnabled(not invalid)
        self.hint.setStyleSheet('color: #9b3e24' if invalid or (cfg.daily and skipped) else '')
        self.hint.setText(text)
