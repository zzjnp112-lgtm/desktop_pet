"""A short-lived pixel speech bubble that never takes focus or pointer input."""

from PySide6.QtCore import QPoint, QRect, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QGuiApplication, QPainter, QPixmap, QRegion
from PySide6.QtWidgets import QWidget

from emotions import Mood


ICONS = {
    Mood.CONTENT: ('#e94d70', ('0110110', '1111111', '1111111', '0111110',
                              '0011100', '0001000')),
    Mood.HAPPY: ('#159b87', ('0001000', '0011100', '0011100', '1111111',
                            '0011100', '0011100', '0001000')),
    Mood.ANNOYED: ('#dc4c3b', ('0010100', '0010100', '1110111', '0000000',
                              '1110111', '0010100', '0010100')),
    Mood.SULKY: ('#725ca9', ('00000000', '00000000', '11011011', '11011011')),
    Mood.DIZZY: ('#e59720', ('0001000', '0011100', '1111111', '0111110',
                            '0111110', '0110110', '0100010')),
    Mood.SURPRISED: ('#ef7d39', ('0110', '0110', '0110', '0110', '0000', '0110')),
}


def bubble_position(pet, area, size, avoid):
    """Prefer the space above the pet. The chat window has priority at every edge."""
    w, h = size.width(), size.height()
    x = max(area.left(), min(pet.center().x() - w // 2, area.right() - w + 1))
    y = max(area.top(), min(pet.center().y() - h // 2, area.bottom() - h + 1))
    for position, edge in ((QPoint(x, pet.top() - h), 'bottom'),
                           (QPoint(x, pet.bottom() + 1), 'top'),
                           (QPoint(pet.right() + 1, y), 'left'),
                           (QPoint(pet.left() - w, y), 'right')):
        rect = QRect(position, size)
        if area.contains(rect) and not rect.intersects(avoid):
            return position, edge
    return None


class ReactionBubble(QWidget):
    def __init__(self, pet):
        super().__init__(pet, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint |
                         Qt.WindowTransparentForInput | Qt.WindowDoesNotAcceptFocus)
        self.setWindowTitle('小铆互动气泡')
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        font = QFont('Noto Sans CJK SC')
        font.setPixelSize(15)
        font.setBold(True)
        self.setFont(font)
        self.timeout = QTimer(self)
        self.timeout.setSingleShot(True)
        self.timeout.timeout.connect(self.conceal)

    def conceal(self):
        self.timeout.stop()
        if self.isVisible():
            self.hide()
            # Without a window manager, X11 may never acknowledge the previous unmap.
            if QGuiApplication.platformName() == 'xcb':
                self.destroy()

    def pop(self, mood, text, area, avoid):
        self.conceal()
        self.setAccessibleName(text)
        metrics = self.fontMetrics()
        self.resize(metrics.horizontalAdvance(text) + 58, max(52, metrics.height() + 28))
        pet = self.parentWidget().geometry()
        placement = bubble_position(pet, area, self.size(), avoid)
        if not placement:
            return
        position, edge = placement
        self.move(position)
        self.image = QPixmap(self.size())
        self.image.fill(Qt.transparent)
        painter = QPainter(self.image)
        box = self.rect().adjusted(6, 7, -6, -7)
        tip = pet.center() - position
        tip.setX(max(21, min(self.width() - 22, tip.x())))
        tip.setY(max(18, min(self.height() - 19, tip.y())))
        for inset, color in ((0, '#192c46'), (2, '#fffaf0')):
            r = box.adjusted(inset, inset, -inset, -inset)
            fill = QColor(color)
            for cut in (0, 2, 4, 6):
                painter.fillRect(r.adjusted(cut, 6 - cut, -cut, cut - 6), fill)
            for n in range(0, 8, 2):
                span = 7 - n
                if edge in ('bottom', 'top'):
                    y = r.bottom() - 1 + n if edge == 'bottom' else r.top() - n
                    painter.fillRect(tip.x() - span, y, 2 * span, 2, fill)
                else:
                    x = r.right() - 1 + n if edge == 'right' else r.left() - n
                    painter.fillRect(x, tip.y() - span, 2, 2 * span, fill)
        accent, pixels = ICONS[mood]
        for i, row in enumerate(pixels):
            for j, bit in enumerate(row):
                if bit == '1':
                    painter.fillRect(24 - len(row) + j * 2, self.height() // 2 - len(pixels) + i * 2,
                                     2, 2, QColor(accent))
        painter.setFont(self.font())
        painter.setPen(QColor('#213954'))
        painter.drawText(box.adjusted(32, 0, -6, 0), Qt.AlignVCenter | Qt.AlignLeft, text)
        painter.end()
        self.setMask(QRegion(self.image.mask()))
        self.show()
        self.timeout.start(2200)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.drawPixmap(0, 0, self.image)
        painter.end()
