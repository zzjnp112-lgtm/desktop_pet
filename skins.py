"""Built-in pixel outfits with shared pose timing, visor coordinates and hit testing."""

from dataclasses import dataclass
import json
from pathlib import Path

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QIcon, QPixmap, QRegion

ASSETS = Path(__file__).resolve().parent / 'assets'


@dataclass(frozen=True)
class Skin:
    label: str
    paper: str
    accent: str


SKINS = {
    'classic': Skin('原版小铆', '#fff0ce', '#e8972e'),
    'cat': Skin('海盐猫咪', '#dcedff', '#4b89d2'),
    'sprout': Skin('薄荷新芽', '#d9f7df', '#23a47c'),
    'bunny': Skin('樱花兔', '#ffe2eb', '#d86089'),
    'mecha': Skin('暗夜机甲', '#e5e1ff', '#7757ce'),
    'bear': Skin('蜂蜜小熊', '#ffe2c6', '#b26a3c'),
}


class Atlas:
    """Load one outfit and derive the clickable region from the displayed frame."""

    def __init__(self, skin='classic'):
        if skin not in SKINS:
            raise ValueError('未知皮肤')
        self.skin = skin
        directory = ASSETS if skin == 'classic' else ASSETS / 'skins' / skin
        spec = json.loads((ASSETS / 'clips.json').read_text(encoding='utf-8'))
        self.size, self.floor = spec['size'], spec['floor']
        self.clips = spec['clips']
        width = self.size * max(len(clip['ms']) for clip in self.clips.values())
        self.sheet = QPixmap(str(directory / 'robot.png'))
        patches = QPixmap(str(directory / 'eyes.png'))
        if (self.sheet.size() != QSize(width, self.size * len(self.clips)) or
                patches.size() != QSize(30 * 7, 14 * 10)):
            raise RuntimeError(f'{SKINS[skin].label}的皮肤文件缺失或损坏，请保留完整的 assets 目录。')
        self.eyes = patches, QPixmap.fromImage(patches.toImage().mirrored(True, False))
        self.cache = {}

    @classmethod
    def saved(cls, prefs):
        skin = prefs.value('skin', 'classic')
        if isinstance(skin, str) and skin in SKINS and skin != 'classic':
            try:
                return cls(skin)
            except RuntimeError:
                # A missing optional outfit must not prevent the pet from starting.
                return cls()
        return cls()

    def icon(self):
        return QIcon(self.sprite('idle', 0, 3, False)[0])

    def sprite(self, name, index, scale, left):
        key = (name, index, scale, left)
        if key not in self.cache:
            size = self.size
            pixmap = self.sheet.copy(index * size, self.clips[name]['row'] * size, size, size)
            if left:
                pixmap = QPixmap.fromImage(pixmap.toImage().mirrored(True, False))
            image = pixmap.scaled(size * scale, size * scale, Qt.IgnoreAspectRatio,
                                  Qt.FastTransformation)
            self.cache[key] = image, QRegion(image.mask())
        return self.cache[key]
