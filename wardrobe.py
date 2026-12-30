"""Reversible live outfit previews for the desktop robot."""

from PySide6.QtCore import QPoint, QRect, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPen, QPolygon
from PySide6.QtWidgets import (QAbstractButton, QDialog, QGridLayout, QHBoxLayout, QLabel,
                               QPushButton, QVBoxLayout)

from care_view import STYLE
from skins import Atlas, SKINS


class OutfitButton(QAbstractButton):
    """Draw the preview at integer pixel scale. Only the selected outfit animates."""

    def __init__(self, key, atlas, parent):
        super().__init__(parent)
        self.key = key
        self.design = SKINS[key]
        self.atlas = atlas
        self.pose = ('idle', 0)
        self.setText(self.design.label)
        self.setAccessibleName(self.text())
        self.scale = parent.scale
        self.setFixedSize(68 + 40 * self.scale, 44 + 64 * self.scale)
        self.setCheckable(True)
        self.setAutoExclusive(True)
        self.setFocusPolicy(Qt.StrongFocus)
        if atlas is not None:
            self.setCursor(Qt.PointingHandCursor)
        else:
            self.setEnabled(False)
            self.setToolTip('皮肤文件不完整，请重新解压桌宠安装包。')

    def keyPressEvent(self, event):
        steps = {Qt.Key_Right: 1, Qt.Key_Left: -1, Qt.Key_Down: 3, Qt.Key_Up: -3}
        if event.key() in steps:
            self.parentWidget().move_choice(self.key, steps[event.key()])
            return
        super().keyPressEvent(event)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        active = self.isChecked()
        hover = self.isEnabled() and self.underMouse()
        border = '#156f69' if active else ('#698191' if hover else '#d0d6d3')
        painter.setPen(QPen(QColor(border), 3 if active else 1))
        painter.setBrush(QColor(self.design.paper if self.isEnabled() else '#f1eee5'))
        painter.drawRoundedRect(self.rect().adjusted(2, 2, -2, -2), 12, 12)
        if self.hasFocus() and not active:
            painter.setPen(QPen(QColor('#24625e'), 2, Qt.DashLine))
            painter.drawRoundedRect(self.rect().adjusted(5, 5, -5, -5), 9, 9)
        painter.setRenderHint(QPainter.Antialiasing, False)
        mid = self.width() // 2
        floor = self.height() - 44
        if self.atlas is not None:
            accent = QColor(self.design.accent)
            for x, y, unit in ((18, 39, 2), (self.width() - 21, floor - 17, 2),
                               (20, floor - 29, 1)):
                painter.fillRect(x - unit, y, 3 * unit, unit, accent)
                painter.fillRect(x, y - unit, unit, 3 * unit, accent)
            shadow = QColor(39, 47, 72, 36)
            unit = self.scale
            base = 9 + 60 * unit
            painter.fillRect(mid - 17 * unit, base, 34 * unit, 2 * unit, shadow)
            painter.fillRect(mid - 14 * unit, base - unit, 28 * unit, unit, shadow)
            painter.fillRect(mid - 14 * unit, base + 2 * unit, 28 * unit, unit, shadow)
            picture, _ = self.atlas.sprite(*self.pose, unit, False)
            painter.drawPixmap(mid - 32 * unit, 7 if hover else 9, picture)
        if active:
            painter.setRenderHint(QPainter.Antialiasing)
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor('#156f69'))
            painter.drawEllipse(QPoint(18, 18), 10, 10)
            painter.setPen(QPen(Qt.white, 2))
            painter.drawPolyline(QPolygon([QPoint(13, 18), QPoint(17, 22), QPoint(23, 15)]))
        font = self.font()
        font.setBold(True)
        painter.setFont(font)
        painter.setPen(QColor('#24344e' if self.isEnabled() else '#667781'))
        label = self.text() if self.isEnabled() else '资源缺失'
        painter.drawText(QRect(0, floor + 9, self.width(), 26), Qt.AlignCenter, label)
        painter.end()


class Wardrobe(QDialog):
    preview = Signal(object)

    def __init__(self, pet):
        super().__init__(pet, Qt.Tool | Qt.WindowTitleHint | Qt.WindowCloseButtonHint)
        self.setWindowTitle('小铆 · 皮肤衣柜')
        self.setStyleSheet(STYLE)
        self.original = pet.atlas
        self.scale = 1 if pet.area.width() < 510 or pet.area.height() < 520 else 2
        self.selected = self.original
        self.buttons = {}
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.advance)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 15, 16, 16)
        layout.setSpacing(11)
        header = QHBoxLayout()
        header.addWidget(QLabel('小铆的皮肤衣柜', objectName='name'))
        header.addStretch()
        header.addWidget(QLabel('点选试穿，按 Esc 取消', objectName='hint'))
        layout.addLayout(header)
        grid = QGridLayout()
        grid.setSpacing(8)
        for i, key in enumerate(SKINS):
            try:
                atlas = self.original if key == self.original.skin else Atlas(key)
            except RuntimeError:
                atlas = None
            button = OutfitButton(key, atlas, self)
            grid.addWidget(button, i // 3, i % 3)
            self.buttons[key] = button
            button.clicked.connect(lambda checked=False, choice=atlas: self.try_on(choice))
        layout.addLayout(grid)
        footer = QHBoxLayout()
        self.note = QLabel()
        footer.addWidget(self.note, 1)
        self.cancel = QPushButton('取消')
        self.cancel.setAutoDefault(False)
        self.cancel.clicked.connect(self.reject)
        footer.addWidget(self.cancel)
        self.save = QPushButton('穿上', objectName='go')
        self.save.setMinimumWidth(84)
        self.save.setDefault(True)
        self.save.clicked.connect(self.accept)
        footer.addWidget(self.save)
        layout.addLayout(footer)
        self.setFixedSize(self.sizeHint())
        current = self.buttons[self.original.skin]
        current.setChecked(True)
        self.try_on(self.original)

    def move_choice(self, key, step):
        keys = list(self.buttons)
        index = keys.index(key)
        for _ in keys:
            index = (index + step) % len(keys)
            button = self.buttons[keys[index]]
            if button.isEnabled():
                button.click()
                break

    def try_on(self, outfit):
        self.timer.stop()
        last = self.buttons[self.selected.skin]
        last.pose = ('idle', 0)
        last.update()
        self.selected = outfit
        button = self.buttons[outfit.skin]
        button.setFocus()
        title = '正在穿' if outfit is self.original else '试穿中'
        self.note.setText(f'{title} · {button.text()}')
        button.pose = ('wave', 1)
        button.update()
        self.timer.start(outfit.clips['wave']['ms'][1])
        self.preview.emit(outfit)

    def advance(self):
        button = self.buttons[self.selected.skin]
        clip, index = button.pose
        index += 1
        if index == len(self.selected.clips[clip]['ms']):
            clip, index = 'idle', 0
        button.pose = clip, index
        button.update()
        self.timer.start(self.selected.clips[clip]['ms'][index])

    def done(self, result):
        self.timer.stop()
        if result == QDialog.Accepted:
            prefs = self.parentWidget().prefs
            prefs.setValue('skin', self.selected.skin)
            prefs.sync()
        else:
            self.preview.emit(self.original)
        super().done(result)
