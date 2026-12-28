"""A compact, keyboard-focusable conversation beside the non-focusable robot."""

from collections import deque

from PySide6.QtCore import QPoint, QRect, QSize, Qt, Signal
from PySide6.QtGui import (QColor, QGuiApplication, QPainter, QPen, QPixmap, QPolygon,
                           QTextCursor, QTextOption)
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QPlainTextEdit, QPushButton,
                               QScrollArea, QTextEdit, QVBoxLayout, QWidget)

from chat_api import ChatClient, ChatError, MAX_INPUT, chat_profile

HISTORY = 6
INK = '#24344e'
PAPER = '#fffaf0'
MINT = '#a9f2dc'


def beside(pet, area):
    """Prefer above the sprite and keep the entire panel on the same monitor."""
    width, height = min(352, area.width()), min(316, area.height())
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
    def __init__(self, atlas):
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setSpacing(3)
        layout.setAlignment(Qt.AlignCenter)
        bot = QLabel()
        bot.setAlignment(Qt.AlignCenter)
        bot.setPixmap(atlas.sprite('wave', 2, 1, False)[0])
        layout.addWidget(bot)
        message = QLabel('嗨，今天想聊点什么？')
        message.setAlignment(Qt.AlignCenter)
        message.setStyleSheet('font-size: 15px; font-weight: bold')
        layout.addWidget(message)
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

    def __init__(self, robot, settings):
        super().__init__(robot, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setWindowTitle('小铆对话框')
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setStyleSheet(STYLE)
        self.background = QPixmap()
        self.tail = None
        self.history = deque(maxlen=HISTORY)
        self.bubbles = deque()
        self.pending = None
        self.client = ChatClient(settings, self)
        self.client.partial.connect(self.update_reply)
        self.client.answered.connect(self.finish)
        self.client.failed.connect(self.error)
        self.client.requested.connect(self.show_request)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(15, 7, 15, 19)
        layout.setSpacing(7)
        header = QHBoxLayout()
        header.setSpacing(7)
        header.setContentsMargins(0, 0, 0, 4)
        avatar = QLabel()
        avatar.setPixmap(robot.atlas.sprite('idle', 0, 1, False)[0].scaled(32, 32))
        header.addWidget(avatar)
        header.addWidget(QLabel('小铆', objectName='title'))
        self.status = QLabel(objectName='status')
        self.idle_status = 'AI 对话'
        header.addWidget(self.status, 1)
        self.clear_button = QPushButton('清空')
        self.clear_button.setToolTip('清空本次对话和草稿')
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
        self.welcome = Welcome(robot.atlas)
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
        self.notice = QLabel()
        self.notice.setTextFormat(Qt.PlainText)
        self.notice.setStyleSheet('color: #a63728; font-size: 12px')
        self.notice.setWordWrap(True)
        self.notice.hide()
        layout.addWidget(self.notice)
        bottom = QHBoxLayout()
        bottom.setSpacing(8)
        self.input = Composer()
        self.input.submitted.connect(self.send)
        self.input.textChanged.connect(self.refresh)
        self.send_button = QPushButton('发送', objectName='send')
        self.send_button.setFixedSize(58, 46)
        self.send_button.clicked.connect(self.send_or_stop)
        bottom.addWidget(self.input, 1)
        bottom.addWidget(self.send_button)
        layout.addLayout(bottom)
        self.refresh()
        self.setFocusProxy(self.input)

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
        try:
            base, _, skill = chat_profile(self.client.settings)
        except ChatError as exc:
            self.idle_status = '请检查聊天设置'
            self.status.setToolTip(str(exc))
            self.refresh()
            return
        self.show_request(base.lower().startswith('http://'), skill.version if skill else '',
                          skill.size if skill else 0, submitted=False)

    def show_request(self, unencrypted, version, size, submitted=True):
        self.idle_status = f'Skill {version}' if version else 'AI 对话'
        detail = '发送当前消息和最近六轮对话。请勿输入密码或敏感信息。'
        if version:
            state = '本次请求已附带' if submitted else '已载入，发送消息时将附带'
            detail = f'{state}完整 SKILL.md（{version}，{size:,} 字节）。\n' + detail
        if unencrypted:
            self.idle_status += ' · 未加密'
            detail += '\n当前连接使用 HTTP，传输内容未加密。'
        self.status.setToolTip(detail)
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
        draft = self.input.toPlainText().strip()
        self.send_button.setEnabled(busy or bool(draft))
        self.clear_button.setEnabled(busy or bool(self.bubbles) or bool(draft) or self.notice.isVisible())
        self.send_button.setText('停止' if busy else '发送')
        self.input.setReadOnly(busy)
        self.status.setText('正在回复…' if busy else self.idle_status)

    def _append(self, text, outgoing):
        self.welcome.hide()
        self.scroll.show()
        bubble = Bubble(outgoing)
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

    def send(self):
        text = self.input.toPlainText().strip()
        if self.pending is not None or not text:
            return
        if len(text) > MAX_INPUT:
            self.notice.setText(f'消息太长了，请控制在 {MAX_INPUT} 字以内。')
            self.notice.show()
            return
        self.pending = text
        self.follow = True
        self.notice.hide()
        self.input.clear()
        self._append(text, True)
        self._append('…', False)
        self.refresh()
        self.input.setFocus()
        bar = self.scroll.verticalScrollBar()
        bar.setValue(bar.maximum())
        self.client.send(self.history, text)

    def finish(self, text):
        self.update_reply(text)
        self.history.append((self.pending, text))
        self.pending = None
        while len(self.bubbles) > HISTORY * 2:
            self._remove(self.bubbles.popleft())
        self.refresh()

    def error(self, message):
        self._remove(self.bubbles.pop())
        self._remove(self.bubbles.pop())
        self.welcome.setVisible(not self.bubbles)
        self.scroll.setVisible(bool(self.bubbles))
        self.notice.setText(message)
        self.notice.show()
        draft, self.pending = self.pending, None
        self.input.setPlainText(draft)
        self.input.moveCursor(QTextCursor.End)
        self.show_profile()
        self.input.setFocus()

    def clear(self):
        self.client.cancel()
        self.pending = None
        self.history.clear()
        while self.bubbles:
            self._remove(self.bubbles.pop())
        self.welcome.show()
        self.scroll.hide()
        self.notice.hide()
        self.input.clear()
        self.input.document().clearUndoRedoStacks()
        self.show_profile()
        self.input.setFocus()
