"""Show the desktop's pixel poses and offline captions on the preview meadow."""

from io import BytesIO

from PIL import Image, ImageDraw, ImageFont
from PySide6.QtCore import QBuffer, QIODevice, QRect
from PySide6.QtWidgets import QApplication, QWidget

from art.preview import ROOT, scene
from emotions import Mood
from reaction_bubble import ReactionBubble


def sheet():
    app = QApplication(['preview', '-platform', 'offscreen'])
    pet = QWidget()
    pet.setGeometry(78, 60, 192, 192)
    bubble = ReactionBubble(pet)
    font = ImageFont.truetype('/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc', 21, index=2)
    board = Image.new('RGB', (1080, 690), '#19344a')
    samples = [
        ('摸摸头', Mood.CONTENT, 3), ('快速连点', Mood.ANNOYED, 2),
        ('轻轻抛出', Mood.HAPPY, 2), ('用力甩出', Mood.DIZZY, 1),
        ('接连抛五次', Mood.SULKY, 2), ('叫醒小铆', Mood.SURPRISED, 2),
    ]
    for i, (label, mood, index) in enumerate(samples):
        panel = Image.new('RGB', (348, 327), '#fffaf0')
        field = scene(i * 4, mood.clip, index, 88).crop((30, 0, 146, 96))
        panel.paste(field.resize((348, 288), Image.NEAREST))
        bubble.pop(mood, mood.original[0], QRect(0, 0, 348, 288), QRect())
        buffer = QBuffer()
        buffer.open(QIODevice.WriteOnly)
        bubble.image.save(buffer, 'PNG')
        caption = Image.open(BytesIO(bytes(buffer.data()))).convert('RGBA')
        panel.paste(caption, (bubble.x(), bubble.y()), caption)
        bubble.conceal()
        draw = ImageDraw.Draw(panel)
        draw.text(((348 - 21 * len(label)) // 2, 290), label, font=font, fill='#19344a')
        board.paste(panel, (12 + (i % 3) * 354, 12 + (i // 3) * 339))
    board.save(ROOT / 'preview/情绪互动.png', optimize=True)
    app.quit()


if __name__ == '__main__':
    sheet()
