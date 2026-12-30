"""Capture both service choices with disposable settings and simulated text only."""

import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from PIL import Image
from PySide6.QtCore import QPoint, QSettings
from PySide6.QtWidgets import QApplication

from art.care_preview import snapshot
from art.preview import ROOT
from chat_api import Provider
from robot import Robot


def render():
    app = QApplication(['preview', '-platform', 'offscreen'])
    with TemporaryDirectory() as temp, patch.dict(os.environ, {'DEEPSEEK_API_KEY': ''}):
        root = Path(temp)
        (root / 'meta.json').write_text('{"version":"v24"}')
        (root / 'manifest.json').write_text('{"entrypoints":{"default":"SKILL.md"}}')
        (root / 'SKILL.md').write_text('演示用角色')
        (root / 'chat.json').write_text(json.dumps({
            'skill_dir': temp, 'codex_base_url': 'https://api.openai.com/v1'}))
        prefs = QSettings(str(root / 'desktop.ini'), QSettings.IniFormat)
        prefs.setValue('anchor', QPoint(260, 397))
        prefs.setValue('chatRole', 'xiaomao')
        pet = Robot(prefs)
        pet.show()
        pet.set_chat(True)
        panel = pet.chat
        with patch.object(panel.client, 'send'):
            panel.input.setPlainText('小铆，今天想穿什么？')
            panel.send()
            panel.client.answered.emit('想试试猫耳！右键点我，打开皮肤衣柜就能换啦。')
        app.processEvents()
        codex = snapshot(panel)
        panel.provider_buttons[Provider.DEEPSEEK].click()
        panel.skill_button.click()
        app.processEvents()
        deepseek = snapshot(panel)
        board = Image.new('RGB', (codex.width + deepseek.width + 54, codex.height + 36), '#19344a')
        for i, image in enumerate((codex, deepseek)):
            board.paste(image, (18 + i * (codex.width + 18), 18), image)
        board.save(ROOT / 'preview/对话.png', optimize=True)
        pet.hide()
        pet.tray.hide()
    app.quit()


if __name__ == '__main__':
    render()
