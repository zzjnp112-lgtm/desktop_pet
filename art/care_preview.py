"""Create the companion guide from the real offscreen controls and offline phrases."""

from io import BytesIO

from PIL import Image
from PySide6.QtCore import QBuffer, QIODevice, QRect
from PySide6.QtWidgets import QApplication, QWidget

from art.preview import ROOT
from care import Kind, LINES, Routine, TOPICS
from care_view import CareCard, CareSettings
from robot import Atlas


def snapshot(widget):
    buffer = QBuffer()
    buffer.open(QIODevice.WriteOnly)
    widget.grab().save(buffer, 'PNG')
    return Image.open(BytesIO(bytes(buffer.data()))).convert('RGBA')


def render():
    app = QApplication(['preview', '-platform', 'offscreen'])
    pet = QWidget()
    pet.atlas = Atlas()
    pet.setGeometry(290, 434, 128, 128)
    cfg = Routine()
    dialog = CareSettings(pet)
    dialog.load(cfg)
    dialog.idle_note.setText('键鼠空闲 2 分钟暂停计时，5 分钟重算连续使用时间。')
    dialog.adjustSize()
    dialog.show()
    app.processEvents()
    settings = snapshot(dialog)
    card = CareCard(pet)
    images = []
    for kind, time in [(Kind.CHAT, '10:30'), (Kind.REST, '14:45'),
                       (Kind.BACK, '14:50'), (Kind.NIGHT, '23:00')]:
        text = TOPICS[1][0] if kind is Kind.CHAT else LINES[kind][0]
        card.pop(kind, text, False, time, cfg.rest_minutes, QRect(0, 0, 800, 800), True)
        app.processEvents()
        images.append(snapshot(card))
        card.conceal()
    height = max(settings.height, sum(im.height for im in images) + 30)
    board = Image.new('RGB', (settings.width + 302 + 58, height + 40), '#19344a')
    board.paste(settings, (19, (board.height - settings.height) // 2), settings)
    y = 20
    for im in images:
        board.paste(im, (settings.width + 39, y), im)
        y += im.height + 10
    board.save(ROOT / 'preview/陪伴.png', optimize=True)
    dialog.close()
    app.quit()


if __name__ == '__main__':
    render()
