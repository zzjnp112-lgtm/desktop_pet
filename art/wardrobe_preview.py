"""Render the wardrobe on a private offscreen display, using built-in outfits only."""

from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication

from art.care_preview import snapshot
from art.preview import ROOT
from robot import Robot


def render():
    app = QApplication(['preview', '-platform', 'offscreen'])
    with TemporaryDirectory() as root:
        prefs = QSettings(str(Path(root) / 'desktop.ini'), QSettings.IniFormat)
        pet = Robot(prefs)
        pet.show()
        pet.choose_skin()
        panel = pet.settings_dialog
        panel.buttons['cat'].click()
        panel.timer.stop()
        app.processEvents()
        image = snapshot(panel)
        board = Image.new('RGB', (image.width + 36, image.height + 36), '#19344a')
        board.paste(image, (18, 18), image)
        board.save(ROOT / 'preview/皮肤.png', optimize=True)
        panel.reject()
        pet.hide()
        pet.tray.hide()
    app.quit()


if __name__ == '__main__':
    render()
