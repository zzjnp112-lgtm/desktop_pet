"""A compact, keyboard-focusable conversation beside the non-focusable robot."""

from collections import deque
from dataclasses import dataclass, field

from PySide6.QtCore import QPoint, QRect, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (QColor, QGuiApplication, QPainter, QPen, QPixmap, QPolygon,
                           QTextCursor, QTextOption)
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QMenu, QPlainTextEdit, QPushButton,
                               QScrollArea, QSizePolicy, QTextEdit, QVBoxLayout, QWidget)

from chat_api import (ChatClient, ChatError, MAX_INPUT, Provider, Role, chat_profile,
                      load_skill, skill_version)
from intents import Action, recognize, suggestion
from local_actions import perform
from notebook import Category
from skill_view import drop_path
from user_store import LocalError

HISTORY = 6
INK = '#24344e'
PAPER = '#fffaf0'
MINT = '#a9f2dc'


@dataclass
class Conversation:
    turns: deque = field(default_factory=lambda: deque(maxlen=HISTORY), repr=False)
    draft: str = field(default='', repr=False)
    topic: str = field(default='', repr=False)

    def exchanges(self):
        """Keep an accepted opener with its exchange when evicting old turns."""
        for topic, question, reply in self.turns:
            if topic:
                yield None, topic
            yield question, reply


def beside(pet, area):
    """Prefer above the sprite and keep the entire panel on the same monitor."""
    width, height = min(352, area.width()), min(392, area.height())
    size = QSize(width, height)
    middle = pet.center()
    x, y = middle.x() - width // 2, middle.y() - height // 2
    choices = (QPoint(x, pet.top() - height), QPoint(x, pet.bottom() + 1),
               QPoint(pet.right() + 1, y), QPoint(pet.left() - width, y))

    def clamp(point):
        return QPoint(min(max(point.x(), area.left()), area.right() - width + 1),
                      min(max(point.y(), area.top()), area.bottom() - height + 1))

    def overlap(rect):
        common = rect.intersected(pet)
        return common.width() * common.height()

    return min((QRect(clamp(p), size) for p in choices), key=overlap)


class Composer(QPlainTextEdit):
    submitted = Signal()
    escaped = Signal()

    def __init__(self):
        super().__init__()
        self.composing = False
        self.setPlaceholderText('和小铆说点什么…')
        self.setAccessibleName('消息')
        self.setToolTip('Enter 发送，Shift+Enter 换行')
        self.setTabChangesFocus(True)
        self.setFixedHeight(48)
        self.document().setDocumentMargin(4)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)

    def inputMethodEvent(self, event):
        self.composing = bool(event.preeditString())
        super().inputMethodEvent(event)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape:
            self.escaped.emit()
            event.accept()
            return
        if event.key() in (Qt.Key_Return, Qt.Key_Enter):
            if self.composing:
                event.accept()
                return
            if not event.modifiers() & Qt.ShiftModifier:
                if not self.isReadOnly() and not event.isAutoRepeat():
                    self.submitted.emit()
                event.accept()
                return
        super().keyPressEvent(event)


class Bubble(QTextEdit):
    """Selectable plain text, including long unbroken words and literal markup."""

    def __init__(self, outgoing):
        super().__init__()
        self.setReadOnly(True)
        self.setAcceptRichText(False)
        self.setFocusPolicy(Qt.NoFocus)
        self.setFrameStyle(QFrame.NoFrame)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setWordWrapMode(QTextOption.WrapAtWordBoundaryOrAnywhere)
        self.document().setDocumentMargin(8)
        color = '#ffe0a2' if outgoing else '#d7f6ee'
        self.setStyleSheet('QTextEdit { background: %s; border-radius: 8px; }' % color)
        self.setAccessibleName('我' if outgoing else '小铆')

    def display(self, text, limit):
        self.setPlainText(text)
        available = max(60, limit)
        widest = max(self.fontMetrics().horizontalAdvance(line) for line in text.split('\n'))
        width = min(available, widest + 20)
        self.setFixedWidth(width)
        self.document().setTextWidth(width)
        self.setFixedHeight(round(self.document().size().height()) + 2)
        self.moveCursor(QTextCursor.Start)

    def wheelEvent(self, event):
        event.ignore()


class Welcome(QWidget):
    def __init__(self):
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setSpacing(3)
        layout.setAlignment(Qt.AlignCenter)
        bot = QLabel()
        bot.setAlignment(Qt.AlignCenter)
        layout.addWidget(bot)
        self.message = QLabel('嗨，今天想聊点什么？')
        self.message.setAlignment(Qt.AlignCenter)
        self.message.setStyleSheet('font-size: 15px; font-weight: bold')
        layout.addWidget(self.message)
        self.bot = bot

    def paintEvent(self, event):
        painter = QPainter(self)
        mid = self.bot.geometry().center()
        for dx, dy, unit, color in [(-53, -14, 3, '#f3a72e'), (50, 5, 3, '#1bbda7'),
                                    (-40, 15, 2, '#1bbda7'), (40, -23, 2, '#f3a72e')]:
            x, y = mid.x() + dx, mid.y() + dy
            painter.fillRect(x - unit, y, 3 * unit, unit, QColor(color))
            painter.fillRect(x, y - unit, unit, 3 * unit, QColor(color))
        painter.end()


STYLE = """
QWidget { color: #24344e; font-family: "Noto Sans CJK SC", sans-serif; font-size: 14px; }
QLabel { background: transparent; }
QLabel#title { font-weight: bold; font-size: 16px; }
QLabel#status { color: #225659; font-size: 12px; }
QFrame#roles { background: #d6f8ec; border: 1px solid #54877f; border-radius: 7px; }
QFrame#roles QPushButton { color: #215752; padding: 0px 6px; font-size: 13px; font-weight: bold; }
QFrame#roles QPushButton:hover { background: #f4fffc; }
QFrame#roles QPushButton:checked { background: #234860; color: #ffffff; }
QFrame#roles QPushButton:focus { border: 2px solid #e99d34; }
QLabel#api { font-size: 12px; font-weight: bold; color: #536276; }
QFrame#services { background: #ede9dd; border-radius: 7px; }
QFrame#services QPushButton { font-weight: bold; font-size: 12px; padding: 0px 8px; }
QFrame#services QPushButton:hover { background: #ffffff; }
QFrame#services QPushButton:checked { background: #234860; color: white; }
QFrame#services QPushButton:focus { border: 2px solid #e99d34; }
QFrame#tools { background: #f0eee4; border-radius: 6px; }
QFrame#tools QPushButton { font-size: 12px; color: #235258; font-weight: bold; padding: 3px 6px; }
QFrame#tools QPushButton:hover { background: #d1f3e7; }
QFrame#local { background: #e0f4e7; border-radius: 7px; }
QLabel#localNote { font-size: 12px; color: #165b50; }
QPushButton#saveNote { color: #19594f; background: #d7f6ee; font-size: 12px; }
QMenu { background: #fffaf0; color: #24344e; border: 1px solid #718d88; padding: 5px; }
QMenu::item { padding: 5px 14px; }
QMenu::item:selected { background: #b7f1e1; }
QPushButton#key { color: #095c5a; background: #d7f6ee; font-size: 12px; font-weight: bold; }
QPushButton#key:hover { background: #a9f2dc; }
QFrame#topic { background: #d7f6ee; border-radius: 7px; }
QLabel#opener { font-size: 13px; color: #175655; }
QPushButton { background: transparent; border: 1px solid transparent; border-radius: 5px;
              padding: 3px; font-size: 13px; }
QPushButton:disabled { color: #557a79; }
QPushButton:hover { background: #e5fff7; }
QPushButton:focus { border: 1px solid #245255; }
QPushButton#close { font-size: 20px; font-weight: bold; }
QPushButton#send { font-size: 14px; font-weight: bold; border-radius: 7px;
                   background: #ffbd61; border: 2px solid #24344e; }
QPushButton#send:hover { background: #ffd58d; }
QPushButton#send:pressed { background: #ff9a47; }
QPushButton#send:disabled { background: #efe9da; color: #77776f; border-color: #c6bdaf; }
QPlainTextEdit { border: 2px solid #a69f90; border-radius: 7px; background: white;
                 selection-background-color: #2e6d73; selection-color: white; }
QPlainTextEdit:focus { border-color: #1c857c; }
QScrollArea, QWidget#messages { background: transparent; border: none; }
QScrollBar:vertical { width: 6px; background: transparent; }
QScrollBar::handle:vertical { min-height: 14px; background: #a2b9b8; border-radius: 3px; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: transparent; }
"""


class ChatPanel(QWidget):
    dismissed = Signal()
    role_changed = Signal()

    def __init__(self, robot, settings):
        super().__init__(robot, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setWindowTitle('小铆对话框')
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setStyleSheet(STYLE)
        self.background = QPixmap()
        self.tail = None
        self.prefs = robot.prefs
        self.skills = robot.skills
        self.setAcceptDrops(True)
        self.sessions = {api: {role: Conversation() for role in Role} for api in Provider}
        self.role = None
        self.bubbles = deque()
        self.pending = None
        self.pending_draft = ''
        self.auto_note = None
        self.client = ChatClient(settings, self, provider=robot.provider, deepseek_key=robot.deepseek_key,
                                 skills=self.skills, notebook=robot.notebook)
        self.client.partial.connect(self.update_reply)
        self.client.answered.connect(self.finish)
        self.client.failed.connect(self.error)
        self.client.requested.connect(self.show_request)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(15, 7, 15, 19)
        layout.setSpacing(7)
        header = QHBoxLayout()
        header.setSpacing(6)
        header.setContentsMargins(0, 0, 0, 4)
        self.avatar = QLabel()
        header.addWidget(self.avatar)
        self.title = QLabel('小铆', objectName='title')
        header.addWidget(self.title)
        self.roles = QFrame(objectName='roles')
        selector = QHBoxLayout(self.roles)
        selector.setContentsMargins(2, 2, 2, 2)
        selector.setSpacing(1)
        self.original_button = QPushButton('原版小铆')
        self.original_button.setToolTip('原版小铆 · 使用独立对话，不附带 Skill')
        self.skill_button = QPushButton('Skill')
        for button, role in ((self.original_button, Role.XIAOMAO), (self.skill_button, Role.SKILL)):
            button.setCheckable(True)
            button.setAutoExclusive(True)
            button.setFixedHeight(26)
            selector.addWidget(button)
            button.clicked.connect(lambda checked=False, target=role: self.select_role(target))
        header.addWidget(self.roles)
        self.status = QLabel(objectName='status')
        self.idle_status = 'AI 对话'
        header.addWidget(self.status, 1)
        self.clear_button = QPushButton('清空')
        self.clear_button.setToolTip('只清空当前 API 下该角色的对话和草稿')
        self.clear_button.setFixedSize(42, 30)
        self.clear_button.clicked.connect(self.clear)
        header.addWidget(self.clear_button)
        close = QPushButton('×', objectName='close')
        close.setAccessibleName('收起对话框')
        close.setToolTip('收起对话框 (Esc)')
        close.setFixedSize(30, 30)
        close.clicked.connect(self.dismissed)
        header.addWidget(close)
        layout.addLayout(header)
        services = QHBoxLayout()
        services.setSpacing(6)
        services.addWidget(QLabel('API', objectName='api'))
        switch = QFrame(objectName='services')
        buttons = QHBoxLayout(switch)
        buttons.setContentsMargins(2, 2, 2, 2)
        buttons.setSpacing(1)
        self.provider_buttons = {}
        for api in Provider:
            button = QPushButton(api.label)
            button.setCheckable(True)
            button.setAutoExclusive(True)
            button.setFixedHeight(24)
            button.setToolTip(f'使用 {api.label}，单独保留对话和草稿。切换会停止当前回复。')
            button.clicked.connect(lambda checked=False, target=api: robot.select_provider(target))
            buttons.addWidget(button)
            self.provider_buttons[api] = button
        services.addWidget(switch)
        services.addStretch()
        self.skill_note = QLabel('附带 Skill', objectName='status')
        self.skill_note.setToolTip('每次发送都会把完整 SKILL.md 一起交给所选 API')
        services.addWidget(self.skill_note)
        self.key_button = QPushButton(objectName='key')
        self.key_button.clicked.connect(robot.edit_key)
        services.addWidget(self.key_button)
        layout.addLayout(services)
        tools = QFrame(objectName='tools')
        self.shortcuts = QHBoxLayout(tools)
        self.shortcuts.setContentsMargins(2, 1, 2, 1)
        self.shortcuts.setSpacing(2)
        self.manage_button = QPushButton('导入 Skill')
        self.manage_button.setToolTip('管理对话角色，也可以直接拖入文件或文件夹')
        self.manage_button.clicked.connect(robot.manage_skills)
        self.shortcuts.addWidget(self.manage_button, 2)
        self.memory_button = QPushButton('记忆本')
        self.memory_button.clicked.connect(robot.open_notebook)
        self.shortcuts.addWidget(self.memory_button, 1)
        self.examples = QPushButton('指令示例')
        self.examples.clicked.connect(self.show_examples)
        self.shortcuts.addWidget(self.examples, 1)
        self.examples_menu = QMenu(self)
        for text in ('换成海盐猫咪', '去右下角', '大一点', '打开自由散步', '打个盹', '醒醒',
                     '每隔 45 分钟提醒我休息', '记住我喜欢茉莉花茶', '记住我每天早上跑步',
                     '十分钟后提醒我喝水', '明天下午三点提醒我开会', '我喜欢什么？', '切到 DeepSeek'):
            self.examples_menu.addAction(text, lambda checked=False, s=text: self.fill_example(s))
        self.examples_menu.addSeparator()
        self.examples_menu.addAction('按普通聊天发送当前文字', self.as_chat)
        layout.addWidget(tools)
        self.welcome = Welcome()
        self.welcome.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Ignored)
        self.update_skin(robot.atlas)
        layout.addWidget(self.welcome, 1)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        board = QWidget(objectName='messages')
        self.rows = QVBoxLayout(board)
        self.rows.setContentsMargins(0, 1, 4, 1)
        self.rows.setSpacing(7)
        self.rows.setAlignment(Qt.AlignTop)
        self.scroll.setWidget(board)
        self.follow = True
        bar = self.scroll.verticalScrollBar()
        bar.rangeChanged.connect(self._resize_scroll)
        bar.valueChanged.connect(self._scrolled)
        self.scroll.hide()
        layout.addWidget(self.scroll, 1)
        self.topic_bar = QFrame(objectName='topic')
        strip = QHBoxLayout(self.topic_bar)
        strip.setContentsMargins(9, 4, 4, 4)
        self.opener = QLabel(objectName='opener')
        self.opener.setTextFormat(Qt.PlainText)
        self.opener.setWordWrap(True)
        strip.addWidget(self.opener, 1)
        self.drop_topic = QPushButton('×')
        self.drop_topic.setFixedSize(24, 24)
        self.drop_topic.setAccessibleName('取消回复这个话题')
        self.drop_topic.setToolTip('取消话题，保留草稿')
        self.drop_topic.clicked.connect(lambda: self.invite(''))
        strip.addWidget(self.drop_topic)
        self.topic_bar.hide()
        layout.addWidget(self.topic_bar)
        self.local_bar = QFrame(objectName='local')
        local = QHBoxLayout(self.local_bar)
        local.setContentsMargins(8, 2, 4, 2)
        self.local_note = QLabel(objectName='localNote')
        self.local_note.setTextFormat(Qt.PlainText)
        self.local_note.setWordWrap(True)
        local.addWidget(self.local_note, 1)
        self.close_local = QPushButton('×')
        self.close_local.setFixedSize(24, 24)
        self.close_local.setAccessibleName('收起本机操作结果')
        self.close_local.clicked.connect(self.clear_local)
        local.addWidget(self.close_local)
        self.local_bar.hide()
        self.reminder_key = ''
        self.reminder_timer = QTimer(self)
        self.reminder_timer.setSingleShot(True)
        self.reminder_timer.setInterval(20000)
        self.reminder_timer.timeout.connect(self.clear_local)
        layout.addWidget(self.local_bar)
        self.suggest = QPushButton(objectName='saveNote')
        self.suggest.setToolTip('只记到本机，保留这条消息，稍后可以继续发送')
        self.suggest.clicked.connect(self.save_suggestion)
        self.suggest.hide()
        layout.addWidget(self.suggest)
        self.notice = QLabel()
        self.notice.setTextFormat(Qt.PlainText)
        self.notice.setStyleSheet('color: #a63728; font-size: 12px')
        self.notice.setWordWrap(True)
        self.notice.hide()
        layout.addWidget(self.notice)
        bottom = QHBoxLayout()
        bottom.setSpacing(8)
        self.input = Composer()
        self.input.setAcceptDrops(False)
        self.input.submitted.connect(self.send)
        self.input.escaped.connect(self.dismissed)
        self.input.textChanged.connect(self.draft_changed)
        self.send_button = QPushButton('发送', objectName='send')
        self.send_button.setFixedSize(58, 46)
        self.send_button.clicked.connect(self.send_or_stop)
        bottom.addWidget(self.input, 1)
        bottom.addWidget(self.send_button)
        layout.addLayout(bottom)
        self.show_profile()
        self.setFocusProxy(self.input)

    @property
    def conversations(self):
        threads = self.sessions[self.client.provider]
        key = self.skills.selected or Role.SKILL
        if key not in threads:
            threads[key] = Conversation()
        return {Role.XIAOMAO: threads[Role.XIAOMAO], Role.SKILL: threads[key]}

    def remove_skill(self, key):
        for api in Provider:
            self.sessions[api].pop(key, None)
            self.client.targets.pop((api, Role.SKILL, key), None)

    def dragEnterEvent(self, event):
        if drop_path(event) is not None:
            event.acceptProposedAction()

    def dropEvent(self, event):
        path = drop_path(event)
        if path is not None:
            event.acceptProposedAction()
            self.parentWidget().manage_skills(path)

    def update_skin(self, atlas):
        self.avatar.setPixmap(atlas.sprite('idle', 0, 1, False)[0].scaled(32, 32))
        self.welcome.bot.setPixmap(atlas.sprite('wave', 2, 1, False)[0])

    @property
    def history(self):
        return [(q, a) for _, q, a in self.conversations[self.role].turns]

    def can_invite(self):
        return (self.pending is None and not self.input.composing and
                not self.input.toPlainText() and not self.conversations[self.role].topic)

    def invite(self, text):
        """Show a local question. Only explicit Send submits it with the user's reply."""
        if self.pending is not None or (text and not self.can_invite()):
            return
        self.conversations[self.role].topic = text
        self.refresh()
        self.input.setFocus()

    def select_role(self, role):
        self.switch(self.client.provider, role)

    def switch(self, provider, role, key=None):
        """Keep drafts, accepted topics and completed turns in their original conversation."""
        change_skill = key is not None and key != self.skills.selected
        if provider is self.client.provider and role is self.role and not change_skill:
            if self.isVisible():
                self.input.setFocus()
            return
        if self.pending is not None:
            self.client.cancel()
        elif self.input.composing:
            QGuiApplication.inputMethod().commit()
        current = self.conversations[self.role]
        current.draft = self.pending_draft if self.pending is not None else self.input.toPlainText()
        self.pending = None
        self.pending_draft = ''
        self.auto_note = None
        self.client.provider = provider
        if change_skill:
            self.skills.select(key)
        if role is not self.role:
            self.role = role
            self.prefs.setValue('chatRole', role.value)
            self.prefs.sync()
            self.role_changed.emit()
        elif change_skill:
            self.role_changed.emit()
        self.reset_view()
        for question, answer in self.conversations[role].exchanges():
            if question is not None:
                self._append(question, True)
            self._append(answer, False)
        restored = self.conversations[role]
        self.input.setPlainText(restored.draft)
        restored.draft = ''
        self.input.moveCursor(QTextCursor.End)
        self.show_profile()
        if self.isVisible():
            self.input.setFocus()

    def locate(self, pet, area):
        target = beside(pet, area)
        self.setGeometry(target)
        tail = None
        if target.bottom() < pet.top():
            tail = max(22, min(target.width() - 22, pet.center().x() - target.left()))
        if self.background.size() == self.size() and tail == self.tail:
            return
        self.tail = tail
        self.background = self.panel_image()
        # Match the input region and the visible pixels even without an X11 compositor.
        self.setMask(self.background.mask())
        self.update()

    def showEvent(self, event):
        super().showEvent(event)
        if self.pending is None:
            self.show_profile()

    def show_profile(self):
        config_error = None
        try:
            base, _, directory = chat_profile(self.client.settings, self.client.provider)
        except ChatError as exc:
            config_error = exc
            directory = None
        key = self.skills.selected
        available = directory is not None or bool(key)
        if self.role is None:
            saved = self.prefs.value('chatRole', Role.SKILL.value)
            self.role = Role.SKILL if available and saved == Role.SKILL.value else Role.XIAOMAO
        selected = self.role is Role.SKILL
        self.skill_note.setVisible(selected)
        self.provider_buttons[self.client.provider].setChecked(True)
        self.update_memory()
        self.update_key()
        saved_skill = self.conversations[Role.SKILL]
        show_roles = available or selected or bool(
            saved_skill.turns or saved_skill.draft or saved_skill.topic)
        self.roles.setVisible(show_roles)
        self.title.setVisible(not show_roles)
        self.original_button.setChecked(not selected)
        self.skill_button.setChecked(selected)
        self.input.setPlaceholderText('和 Skill 聊聊…' if selected else '和小铆说点什么…')
        self.manage_button.setText('Skill 管理' if show_roles else '导入 Skill')
        self.manage_button.setToolTip('管理角色，或拖入文件和文件夹')
        if config_error:
            self.profile_error('设置异常', config_error)
            return
        skill = None
        if show_roles:
            try:
                if key:
                    entry = self.skills.read(key)
                    title = self.manage_button.fontMetrics().elidedText(
                        'Skill · ' + entry.name.replace('&', '&&'), Qt.ElideRight, 121)
                    self.manage_button.setText(title)
                    self.manage_button.setToolTip('管理或切换角色 · ' + entry.name)
                    self.skill_button.setText('Skill ' + (entry.version or '本地'))
                    self.skill_button.setToolTip('切到已导入的角色，发送时会附带完整角色原文')
                    if selected:
                        skill = entry
                elif selected:
                    skill = load_skill(directory)
                else:
                    self.skill_button.setText(f'Skill {skill_version(directory)}')
                    self.skill_button.setToolTip('切到独立的 Skill 对话，发送时会附带完整角色原文')
            except (ChatError, LocalError) as exc:
                self.skill_button.setText('Skill')
                self.skill_button.setToolTip(str(exc))
                if selected:
                    self.profile_error('不可用', exc)
                    return
        self.show_request(base.lower().startswith('http://'), (skill.version or '本地') if skill else '',
                          skill.size if skill else 0, submitted=False)

    def update_memory(self):
        count = len(self.client.notebook.shared_with(self.client.provider))
        self.memory_button.setText(f'附带 {count} 条记忆' if count else '记忆本')
        self.memory_button.setToolTip(
            f'发送时会将选中的 {count} 条记忆附带给 {self.client.provider.label}' if count
            else '我的习惯、喜好和重要事情，默认只存本机')

    def show_examples(self):
        self.examples_menu.popup(self.examples.mapToGlobal(QPoint(0, self.examples.height())))

    def fill_example(self, text):
        if self.pending is not None:
            return
        if self.input.toPlainText():
            self.feedback('示例 · ' + text + '。先处理当前草稿，就可以点选填入。')
        else:
            self.input.setPlainText(text)
            self.input.moveCursor(QTextCursor.End)
            self.input.setFocus()

    def as_chat(self):
        if self.pending is None and not self.input.toPlainText().startswith(('/聊 ', '/chat ')):
            self.input.setPlainText('/聊 ' + self.input.toPlainText())
            self.input.moveCursor(QTextCursor.End)
        self.input.setFocus()

    def clear_local(self):
        self.reminder_timer.stop()
        self.local_bar.hide()
        self.local_note.clear()
        self.reminder_key = ''
        self.refresh()

    def feedback(self, message):
        if self.reminder_key:
            self.clear_local()
        self.local_note.setText(message)
        width = max(144, self.width() - 81)
        self.local_note.setMinimumHeight(0)
        self.local_note.setMaximumHeight(160)
        self.local_note.setFixedHeight(self.local_note.heightForWidth(width) + 4)
        self.local_bar.show()
        self.refresh()

    def show_reminder(self, key, message):
        if not self.isVisible() or self.reminder_key:
            return False
        self.feedback(message)
        self.reminder_key = key
        self.reminder_timer.start()
        return True

    def draft_changed(self):
        self.notice.hide()
        if not self.reminder_key:
            self.local_bar.hide()
            self.local_note.clear()
        self.refresh()

    def save_suggestion(self):
        text = self.input.toPlainText().strip()
        category = suggestion(text)
        if category and self.pending is None:
            self.run_local(Action('remember', (category, text, 0)), keep=True)

    def update_key(self):
        deepseek = self.client.provider is Provider.DEEPSEEK
        self.key_button.setVisible(deepseek)
        if deepseek:
            source = self.client.deepseek_key.source
            self.key_button.setText('密钥设置' if source else '填写密钥')
            self.key_button.setToolTip('密钥来源 · ' + source if source else '填写 DeepSeek API 密钥')

    def profile_error(self, status, error):
        self.idle_status = status
        self.status.setToolTip(str(error))
        self.refresh()

    def show_request(self, unencrypted, version, size, submitted=True):
        self.idle_status = '未加密' if unencrypted else 'AI 对话'
        if unencrypted and self.roles.isHidden():
            self.idle_status = 'AI 对话 · 未加密'
        detail = f'向 {self.client.provider.label} 发送当前消息和本角色在这里的最近六轮对话。请勿输入密码或敏感信息。'
        if version:
            self.skill_button.setText(f'Skill {version}')
            state = '本次请求已附带' if submitted else '已载入，发送消息时将附带'
            detail = f'{state}完整 SKILL.md（{version}，{size:,} 字节）。\n' + detail
        if unencrypted:
            detail += '\n当前连接使用 HTTP，传输内容未加密。'
        self.status.setToolTip(detail)
        if version:
            self.skill_button.setToolTip(detail)
        self.refresh()

    def panel_image(self):
        image = QPixmap(self.size())
        image.fill(Qt.transparent)
        painter = QPainter(image)
        w, h = self.width() - 3, self.height() - 12
        edge = [QPoint(2, 8), QPoint(8, 2), QPoint(w - 6, 2), QPoint(w, 8),
                QPoint(w, h - 6), QPoint(w - 6, h)]
        if self.tail:
            edge.extend([QPoint(self.tail + 10, h), QPoint(self.tail, h + 9),
                         QPoint(self.tail - 10, h)])
        edge.extend([QPoint(8, h), QPoint(2, h - 6)])
        painter.setBrush(QColor(PAPER))
        painter.setPen(QPen(QColor(INK), 2))
        painter.drawPolygon(QPolygon(edge))
        painter.setBrush(QColor(MINT))
        painter.drawPolygon(QPolygon(edge[:4] + [QPoint(w, 46), QPoint(2, 46)]))
        painter.end()
        return image

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.drawPixmap(0, 0, self.background)
        painter.end()

    def closeEvent(self, event):
        # QApplication.quit() also closes every tool window. Keep the user's choice then.
        if event.spontaneous():
            self.dismissed.emit()
        event.accept()

    def conceal(self):
        if self.isVisible():
            self.hide()
            # On bare X11 Qt may wait indefinitely for a window manager to acknowledge unmapping.
            if QGuiApplication.platformName() == 'xcb':
                self.destroy()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape:
            self.dismissed.emit()
        else:
            super().keyPressEvent(event)

    def refresh(self):
        busy = self.pending is not None
        topic = self.conversations[self.role].topic
        self.opener.setText(topic)
        self.topic_bar.setVisible(bool(topic) and not busy)
        self.welcome.setVisible(not self.bubbles)
        self.welcome.message.setVisible(not topic and self.local_bar.isHidden())
        draft = self.input.toPlainText().strip()
        local = False
        if draft and not busy and len(draft) <= MAX_INPUT:
            try:
                local = recognize(draft) is not None
            except LocalError:
                local = True
        candidate = suggestion(draft) if draft and not busy and not local else None
        can_save = candidate and not self.client.notebook.contains(draft)
        self.suggest.setVisible(bool(can_save))
        if can_save:
            auto = self.client.notebook.auto and candidate is not Category.EVENT
            self.suggest.setText('收到答复后自动记住 · 点此立即保存' if auto
                                 else f'＋ 记为{candidate.value}  ·  仅存本机')
        self.examples.setEnabled(not busy)
        self.send_button.setEnabled(busy or bool(draft))
        self.clear_button.setEnabled(busy or bool(self.bubbles) or bool(draft) or bool(topic)
                                     or self.notice.isVisible() or not self.local_bar.isHidden())
        self.send_button.setText('停止' if busy else ('执行' if local else '发送'))
        self.send_button.setToolTip('只在本机执行，不会发送给 API' if local
                                    else '停止接收' if busy else '发送给 ' + self.client.provider.label)
        self.input.setReadOnly(busy)
        self.status.setText('回复中…' if busy else self.idle_status)

    def _append(self, text, outgoing):
        self.welcome.hide()
        self.scroll.show()
        bubble = Bubble(outgoing)
        if not outgoing and self.role is Role.SKILL:
            bubble.setAccessibleName(self.skill_button.text())
        self.rows.addWidget(bubble, 0, Qt.AlignRight if outgoing else Qt.AlignLeft)
        self.bubbles.append(bubble)
        bubble.display(text, self.width() - 82)

    def _remove(self, bubble):
        self.rows.removeWidget(bubble)
        bubble.hide()
        bubble.deleteLater()

    def _resize_scroll(self, minimum, maximum):
        if self.follow:
            self.scroll.verticalScrollBar().setValue(maximum)

    def _scrolled(self, value):
        bar = self.scroll.verticalScrollBar()
        self.follow = bar.maximum() - value <= 4

    def update_reply(self, text):
        self.bubbles[-1].display(text, self.width() - 82)

    def send_or_stop(self):
        if self.pending is None:
            self.send()
        else:
            self.client.cancel()
            self.error('已停止，原消息已放回输入框。')

    def run_local(self, action, keep=False):
        """Do not place commands or memory results in any remote conversation."""
        draft = self.input.toPlainText()
        self.notice.hide()
        if not keep:
            self.input.setPlainText('')
        try:
            message = perform(self.parentWidget(), action)
        except (LocalError, ChatError) as exc:
            self.input.setPlainText(draft)
            self.input.moveCursor(QTextCursor.End)
            self.notice.setText(str(exc))
            self.notice.show()
        else:
            if message:
                self.feedback('本机 · ' + message)
        self.refresh()

    def send(self):
        text = self.input.toPlainText().strip()
        if self.pending is not None or not text:
            return
        if len(text) > MAX_INPUT:
            self.notice.setText(f'消息太长了，请控制在 {MAX_INPUT} 字以内。')
            self.notice.show()
            return
        try:
            action = recognize(text)
        except LocalError as exc:
            self.notice.setText(str(exc))
            self.notice.show()
            return
        if action is not None:
            self.run_local(action)
            return
        self.auto_note = None
        if text.startswith(('/聊 ', '/chat ')):
            text = text.split(' ', 1)[1].strip()
        elif text in ('/聊', '/chat'):
            self.notice.setText('在 /聊 后加一个空格，再输入要发送的普通消息。')
            self.notice.show()
            return
        elif self.client.notebook.auto and not self.client.notebook.contains(text):
            category = suggestion(text)
            if category in (Category.HABIT, Category.LIKE):
                self.auto_note = category
        self.pending_draft = self.input.toPlainText()
        self.pending = text
        self.follow = True
        self.notice.hide()
        self.input.clear()
        conversation = self.conversations[self.role]
        if conversation.topic:
            self._append(conversation.topic, False)
        self._append(text, True)
        self._append('…', False)
        self.refresh()
        self.input.setFocus()
        bar = self.scroll.verticalScrollBar()
        bar.setValue(bar.maximum())
        self.client.send(list(conversation.exchanges()), text, self.role, topic=conversation.topic)

    def finish(self, text):
        self.update_reply(text)
        conversation = self.conversations[self.role]
        conversation.turns.append((conversation.topic, self.pending, text))
        conversation.topic = ''
        question, self.pending = self.pending, None
        self.pending_draft = ''
        category, self.auto_note = self.auto_note, None
        book = self.client.notebook
        if category and book.auto and not book.contains(question):
            try:
                book.put(category, question)
                if not self.reminder_key:
                    self.feedback('本机 · 已自动记为' + category.value + '，可在记忆本里更改。')
            except LocalError as exc:
                self.notice.setText('自动记忆失败。' + str(exc))
                self.notice.show()
        visible = sum(3 if t else 2 for t, _, _ in conversation.turns)
        while len(self.bubbles) > visible:
            self._remove(self.bubbles.popleft())
        self.refresh()

    def error(self, message):
        self.auto_note = None
        self._remove(self.bubbles.pop())
        self._remove(self.bubbles.pop())
        if self.conversations[self.role].topic:
            self._remove(self.bubbles.pop())
        self.welcome.setVisible(not self.bubbles)
        self.scroll.setVisible(bool(self.bubbles))
        self.pending = None
        draft, self.pending_draft = self.pending_draft, ''
        self.input.setPlainText(draft)
        self.notice.setText(message)
        self.notice.show()
        self.input.moveCursor(QTextCursor.End)
        self.show_profile()
        self.input.setFocus()

    def reset_view(self):
        self.follow = True
        self.pending_draft = ''
        self.auto_note = None
        self.clear_local()
        self.input.composing = False
        while self.bubbles:
            self._remove(self.bubbles.pop())
        self.welcome.show()
        self.scroll.hide()
        self.notice.hide()
        self.notice.clear()
        self.input.clear()
        self.input.document().clearUndoRedoStacks()

    def clear(self):
        self.client.cancel()
        self.pending = None
        current = self.conversations[self.role]
        current.turns.clear()
        current.topic = current.draft = ''
        self.reset_view()
        self.show_profile()
        self.input.setFocus()
