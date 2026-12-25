"""Paint Xiao Mao's original 64 px sprites and pack them for the desktop app."""

import json
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
SIZE = 64
FLOOR = 60
# One palette for all poses, with cool shadows and warm indicator lights.
INK, RIM, STEEL, PALE = '#142039', '#30445d', '#7396a3', '#b5ced0'
SHELL, WHITE, SHADE = '#ffefcd', '#fffcf0', '#e0c2a3'
DEEP, GLASS, EDGE = '#10283e', '#15364c', '#23526a'
TEAL, MINT, GLEAM, DARK = '#20b9af', '#61f5d4', '#c1ffe5', '#247885'
RUST, CORAL, GOLD, LEMON = '#bd5135', '#ff803e', '#ffbb4f', '#ffeb88'
PINK, ROSE = '#ff8e85', '#f45170'


class Layer:
    """Pixel drawing coordinates relative to a moving joint."""

    def __init__(self, canvas, x=0, y=0):
        self.pen = ImageDraw.Draw(canvas)
        self.x, self.y = x, y

    def box(self, x, y, w, h, color):
        if w > 0 and h > 0:
            a, b = self.x + x, self.y + y
            self.pen.rectangle((a, b, a + w - 1, b + h - 1), fill=color)

    def bevel(self, x, y, w, h, r, color):
        for dy in range(h):
            cut = max(0, r - dy, r - (h - 1 - dy))
            self.box(x + cut, y + dy, w - 2 * cut, 1, color)

    def stamp(self, x, y, rows, colors):
        for j, row in enumerate(rows):
            for i, char in enumerate(row):
                if char != '.':
                    self.box(x + i, y + j, 1, 1, colors[char])


def helmet(im, dx, dy, gaze, expression, light, bend):
    h = Layer(im, dx, dy)
    # The flexible stem trails the motion of the chassis.
    h.bevel(25, 9, 9, 6, 2, INK)
    h.box(27, 10, 5, 3, STEEL)
    h.box(27 + min(bend, 0), 6, 4 + abs(bend), 5, INK)
    h.box(28 + bend, 6, 1, 4, PALE)
    h.bevel(24 + bend, 1, 10, 9, 3, INK)
    h.bevel(25 + bend, 2, 8, 7, 2, RUST)
    h.bevel(25 + bend, 2, 7, 6, 2, CORAL if light else STEEL)
    h.bevel(26 + bend, 2, 6, 5, 1, GOLD if light else PALE)
    h.box(27 + bend, 3, 3, 2, WHITE if light else SHELL)
    for x in (6, 48):
        h.bevel(x, 20, 10, 15, 3, INK)
        h.bevel(x + 1, 22, 8, 11, 2, RIM)
        h.bevel(x + 2, 22, 6, 10, 1, RUST)
        h.box(x + 2, 23, 6, 6, CORAL)
        h.box(x + 3, 22, 4, 3, GOLD)
        h.box(x + 3, 26, 4, 2, RUST)
    # Enamel shell. Two bright pixels on the upper bevel keep the contour legible.
    h.bevel(10, 11, 44, 30, 6, INK)
    h.bevel(12, 13, 40, 26, 5, STEEL)
    h.bevel(12, 13, 40, 24, 5, PALE)
    h.bevel(12, 13, 39, 23, 5, SHELL)
    h.bevel(13, 13, 37, 12, 4, WHITE)
    h.bevel(15, 15, 35, 18, 4, SHELL)
    h.box(19, 13, 17, 1, WHITE)
    h.box(39, 13, 5, 1, GOLD)
    h.box(40, 14, 5, 1, CORAL)
    h.box(41, 15, 5, 1, RUST)
    h.box(17, 37, 29, 1, SHELL)
    h.box(21, 38, 14, 1, PALE)
    h.box(40, 37, 2, 1, STEEL)
    h.box(43, 37, 2, 1, STEEL)
    # The screen shifts slightly as the head turns.
    x = 14 + gaze
    h.bevel(x, 17, 36, 19, 4, INK)
    h.bevel(x + 1, 18, 34, 17, 3, DARK)
    h.bevel(x + 1, 18, 34, 16, 3, DEEP)
    h.bevel(x + 2, 19, 32, 9, 2, GLASS)
    h.box(x + 5, 19, 10, 1, EDGE)
    h.box(x + 3, 20, 3, 1, EDGE)
    h.box(x + 17, 19, 2, 1, EDGE)
    face = Layer(im, dx + gaze * 2, dy)
    for eye in (22, 37):
        if expression in ('blink', 'sleep'):
            face.box(eye - 1, 28, 6, 2, MINT if expression == 'blink' else TEAL)
            if expression == 'sleep':
                face.box(eye, 30, 4, 1, DARK)
        elif expression == 'happy':
            face.stamp(eye - 1, 24, ['..mm..','.mggm.','mm..mm','m....m'],
                       {'m': MINT, 'g': GLEAM})
        elif expression == 'o':
            face.bevel(eye - 1, 22, 7, 9, 2, MINT)
            face.bevel(eye, 24, 5, 5, 1, DEEP)
            face.box(eye, 23, 2, 2, WHITE)
        else:
            face.bevel(eye, 22, 5, 9, 2, DARK)
            face.bevel(eye, 22, 5, 8, 1, MINT)
            face.box(eye + 1, 22, 3, 2, GLEAM)
            face.box(eye + 1, 23, 1, 2, WHITE)
    if expression != 'sleep':
        face.box(19, 30, 4, 2, PINK)
        face.box(41, 30, 4, 2, PINK)
    if expression == 'o':
        face.bevel(30, 29, 4, 4, 1, MINT)
        face.box(31, 30, 2, 2, GLASS)
    elif expression == 'happy':
        face.stamp(29, 29, ['m....m','mmmmmm','.mmmm.','..mm..'], {'m': MINT})
    elif expression == 'sleep':
        face.box(31, 31, 2, 1, TEAL)
    else:
        face.stamp(29, 29, ['m....m','.mmmm.'], {'m': MINT})


def foot(im, x, y, lifted):
    f = Layer(im, x, y)
    f.bevel(2, -6, 9, 10, 1, INK)
    f.box(4, -4, 5, 4, STEEL)
    f.bevel(0, 0, 14, 9, 2, INK)
    f.bevel(2, 1, 10, 6, 1, DARK)
    f.bevel(2, 1, 10, 4, 1, TEAL)
    f.box(4, 1, 6, 1, MINT)
    f.box(3, 2, 2, 1, GLEAM)
    if lifted:
        f.box(3, 6, 8, 1, GOLD)
    else:
        f.box(3, 6, 8, 1, STEEL)


def torso(im, x, y, light):
    b = Layer(im, x, y)
    b.bevel(19, 36, 26, 18, 4, INK)
    b.bevel(21, 38, 22, 14, 3, RIM)
    b.bevel(21, 38, 22, 12, 3, PALE)
    b.bevel(21, 38, 20, 11, 3, SHELL)
    b.box(23, 40, 17, 2, SHADE)
    b.box(23, 42, 2, 6, WHITE)
    b.box(38, 42, 2, 6, SHADE)
    b.box(24, 51, 16, 1, STEEL)
    b.bevel(26, 41, 12, 9, 2, INK)
    b.bevel(27, 42, 10, 7, 1, GLASS)
    b.stamp(28, 43, ['.mm..mm.','mmmmmmmm','mmmmmmmm','.mmmmmm.','..mmmm..','...mm...'],
            {'m': GOLD if light else DARK})


def arm(im, x, y, side, pose):
    # A right-facing mitten in joint coordinates; mirror it for the other hand.
    tile = Image.new('RGBA', (16, 32))
    a = Layer(tile)
    a.bevel(0, 13, 8, 8, 2, INK)
    a.bevel(1, 14, 6, 6, 2, STEEL)
    if pose in ('up', 'out'):
        offset = 2 if pose == 'up' else 6
        a.bevel(3, 8, 8, 11, 2, INK)
        a.box(5, 10, 4, 6, RIM)
        a.bevel(offset, 3, 10, 11, 2, INK)
        a.bevel(offset + 1, 4, 8, 8, 2, RUST)
        a.bevel(offset + 1, 4, 8, 6, 2, GOLD)
        a.box(offset + 3, 5, 3, 2, LEMON)
        a.box(offset + 2, 8, 6, 2, CORAL)
        a.box(offset + 3, 11, 4, 1, RIM)
    elif pose == 'wide':
        a.bevel(3, 11, 12, 9, 2, INK)
        a.bevel(6, 12, 8, 7, 1, RUST)
        a.bevel(6, 12, 8, 5, 1, CORAL)
        a.box(7, 12, 5, 2, GOLD)
    else:
        a.bevel(1, 16, 10, 11, 3, INK)
        a.bevel(2, 17, 8, 8, 2, RUST)
        a.bevel(2, 17, 8, 6, 2, CORAL)
        a.box(4, 17, 4, 2, GOLD)
        a.box(3, 22, 2, 1, RUST)
    if side == -1:
        tile = tile.transpose(Image.FLIP_LEFT_RIGHT)
    im.alpha_composite(tile, (x - (16 if side == -1 else 0), y - 16))


def effects(im, sparkle, dust, snore, wind):
    e = Layer(im)
    if sparkle:
        x, y = sparkle
        e.stamp(x, y, [
            '.###.###.', '#hcc#ccc#', '#hwccccc#', '#ccccccc#',
            '.#ccccc#.', '..#ccc#..', '...#c#...', '....#....'
        ], {'#': INK, 'h': PINK, 'c': ROSE, 'w': WHITE})
    if dust:
        for x in (16 - dust, 44 + dust):
            e.box(x, 58, 4, 2, STEEL)
            e.box(x + 1, 57, 2, 2, WHITE)
            e.box(x + (-3 if x < 32 else 5), 55 - dust // 2, 2, 2, GOLD)
    if snore:
        x, y = snore
        e.stamp(x, y, ['######','#gggg#','###g##','##g###','#gggg#','######'],
                {'#': INK, 'g': MINT})
    if wind is not None:
        for x, y, width in ((6 - wind, 16, 6), (4 - wind, 30, 4), (5 - wind, 53, 9)):
            e.box(x, y, width, 2, DARK)
            e.box(x + 1, y, width - 1, 1, GLEAM)


def frame(*, bob=0, nod=0, face='normal', gaze=0, bend=0, lit=True,
          feet=((0, 0), (0, 0)), hands=((0, 0), (0, 0)), arms=('down', 'down'),
          sparkle=None, dust=0, snore=None, wind=None):
    im = Image.new('RGBA', (SIZE, SIZE))
    for x, (step, lift) in zip((17, 33), feet):
        foot(im, x + step, 51 + lift, lift < 0)
    torso(im, 0, bob, lit)
    helmet(im, gaze, bob + nod, gaze, face, lit, bend)
    for x, side, pose, (sx, sy) in zip((22, 42), (-1, 1), arms, hands):
        arm(im, x + sx, 42 + bob + sy, side, pose)
    effects(im, sparkle, dust, snore, wind)
    return im


def walk_cycle():
    # The supporting foot travels one pixel for each moving animation frame.
    positions = (2, 1, 0, -1, -2, -1, 0, 1)
    lifts = (0, 0, 0, 0, 0, -2, -4, -2)
    for i, x in enumerate(positions):
        j = (i + 4) % 8
        yield 100, dict(bob=-(i % 4 in (1, 2)), gaze=1, bend=-1 - i % 2,
                        feet=((x, lifts[i]), (-x, lifts[j])),
                        hands=((-x, lifts[j] // 2), (x, lifts[i] // 2)))


def poses():
    yield 'idle', [
        (630, {}), (430, dict(nod=1)), (100, dict(nod=1, face='blink')),
        (600, {}), (450, dict(nod=1, bend=1)), (570, dict(gaze=1)),
        (320, dict(gaze=1, nod=1)), (580, {}),
    ]
    yield 'walk', list(walk_cycle())
    wave = dict(face='happy', arms=('down', 'up'), hands=((0, 0), (4, -3)))
    broad = dict(face='happy', arms=('down', 'out'), hands=((0, 0), (5, -2)))
    yield 'wave', [
        (90, dict(nod=2, face='blink')),
        (120, dict(**wave, bob=-1, sparkle=(46, 6))),
        (135, dict(**broad, bend=-1, sparkle=(47, 4))),
        (125, dict(**wave, bob=-1, sparkle=(48, 3))),
        (145, dict(**broad, sparkle=(49, 1))),
        (170, dict(**wave, sparkle=(50, 0))),
        (155, dict(face='happy', nod=1, bend=1)), (135, {}),
    ]
    held = dict(face='o', arms=('wide', 'wide'), bob=-1)
    yield 'lift', [
        (155, dict(**held, feet=((-2, 2), (2, -1)), bend=-2, hands=((0, -1), (1, 1)))),
        (150, dict(**held, feet=((0, 1), (0, 1)))),
        (155, dict(**held, feet=((-2, -1), (2, 2)), bend=2, hands=((-1, 1), (0, -1)))),
        (150, dict(**held, feet=((0, 1), (0, 1)))),
    ]
    yield 'land', [
        (80, dict(face='o', arms=('wide', 'wide'), feet=((0, -1), (0, -1)))),
        (105, dict(face='blink', bob=3, nod=2, arms=('wide', 'wide'), dust=7)),
        (85, dict(face='blink', bob=1, nod=2, bend=1, dust=10)),
        (95, dict(bob=-1, bend=-1, dust=12)), (130, dict(nod=1)),
    ]
    yield 'sleep', [
        (560, dict(face='sleep', bob=2, nod=2, bend=1, lit=False)),
        (590, dict(face='sleep', bob=2, nod=1, lit=False, snore=(48, 9))),
        (620, dict(face='sleep', bob=2, nod=1, lit=False, snore=(51, 6))),
        (620, dict(face='sleep', bob=2, nod=2, bend=1, lit=False, snore=(54, 3))),
    ]
    airborne = dict(face='o', gaze=2, arms=('wide', 'out'))
    yield 'fly', [
        (85, dict(**airborne, feet=((-4, -3), (1, 1)), bend=-5, wind=0,
                  hands=((-4, 0), (4, -2)))),
        (85, dict(**airborne, bob=-1, feet=((-5, -4), (0, -1)), bend=-6, wind=2,
                  hands=((-4, -2), (4, -3)))),
        (85, dict(**airborne, feet=((-3, -1), (-3, -4)), bend=-4, wind=3,
                  hands=((-3, -1), (4, 0)))),
        (85, dict(**airborne, bob=1, feet=((-3, 0), (-2, -2)), bend=-3, wind=1,
                  hands=((-4, 1), (4, -1)))),
    ]


def build():
    rows = list(poses())
    sheet = Image.new('RGBA', (SIZE * max(len(row) for _, row in rows), SIZE * len(rows)))
    manifest = {'size': SIZE, 'floor': FLOOR, 'clips': {}}
    for j, (name, row) in enumerate(rows):
        manifest['clips'][name] = {'row': j, 'ms': [ms for ms, _ in row]}
        for i, (_, args) in enumerate(row):
            sheet.paste(frame(**args), (SIZE * i, SIZE * j))
    sheet.save(ROOT / 'assets/robot.png', optimize=True)
    frame().resize((192, 192), Image.NEAREST).save(ROOT / 'assets/icon.png', optimize=True)
    (ROOT / 'assets/clips.json').write_text(json.dumps(manifest, indent=2) + '\n')


if __name__ == '__main__':
    build()
