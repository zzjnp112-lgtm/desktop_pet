"""Palette substitutions and pixel accessories drawn in Xiao Mao's local joint coordinates."""

from PIL import ImageColor

# Outline and metal, shell, glass, display, warm accents, cheeks.
PALETTES = {
    'classic': ('142039 30445d 7396a3 b5ced0  ffefcd fffcf0 e0c2a3  10283e 15364c 23526a  '
                '20b9af 61f5d4 c1ffe5 247885  bd5135 ff803e ffbb4f ffeb88  ff8e85 f45170'),
    'cat':     ('152449 324877 6286ba 99c6f8  c8e5ff f5fdff 8fb8e7  142745 1f395b 39577c  '
                '438ce1 65ebff c6ffff 2562a2  a34568 f47a97 ffbbc0 ffe690  ff9fb0 fa597e'),
    'sprout':  ('0d383c 276052 4e937d 79ce9a  b6f2bc efffda 73c38b  123338 1a4a49 2c6453  '
                '23ab84 affb86 f8ffc4 167267  b4532f ff8647 ffc554 fff49b  ff9a80 f0505f'),
    'bunny':   ('48234c 71456a b87292 e797b5  ffd3e4 fff9ff f6a3bb  321f49 4e305b 704362  '
                'e65590 ff9eca fff1f9 9a4a85  a44371 eb6087 ffa1b9 ffe499  ff8398 fe4266'),
    'mecha':   ('140f32 292451 493e80 665ba7  54488e 9884e2 453772  111230 1a1e47 323679  '
                '346cdf 52faff d4ffff 2458ae  5c2abe b06bff f668ef fff571  b579ed fc4685'),
    'bear':    ('462638 764536 ad6242 f39557  ffc370 fff3be eb9053  382132 502e3b 71454b  '
                'bc6b39 ffdb77 fff3c5 9a5035  9a402b f36a36 ffa635 ffec7d  ff9983 f6525c'),
}


def colors(skin):
    return ['#' + value for value in PALETTES[skin].split()]


(INK, RIM, STEEL, PALE, SHELL, WHITE, SHADE, DEEP, GLASS, EDGE, TEAL, MINT,
 GLEAM, DARK, RUST, CORAL, GOLD, LEMON, PINK, ROSE) = colors('classic')


def rgba(skin):
    return [ImageColor.getrgb(value) + (255,) for value in colors(skin)]


TINT = {skin: dict(zip(rgba('classic'), rgba(skin))) for skin in PALETTES if skin != 'classic'}


def recolor(image, skin):
    if skin in TINT:
        palette = TINT[skin]
        image.putdata([palette.get(pixel, pixel) for pixel in image.getdata()])


def headwear(h, skin, bend, light, flying):
    """Draw behind the enamel. Fold wide ears inwards during a somersault."""
    dx = max(-1, min(1, bend))
    fold = (3 if skin == 'mecha' else 2) if flying else 0
    if skin == 'sprout':
        h.bevel(29, 6, 6, 9, 2, INK)
        h.box(31, 7, 2, 6, TEAL)
        leaves = ['.######.............', '#wwwwmm###......###.', '#wmmmmmmmg#..###mw#.',
                  '.#mmtmmmmmg##gmmmw#.', '.#tmmttmmmg#gmttmg#.', '..##tmmttmmmttmmt#..',
                  '....###tttttttt##...', '.......########.....']
        h.stamp(22 + dx, 2, leaves, {'#': INK, 't': DARK, 'w': WHITE,
                                     'g': TEAL, 'm': MINT if light else PALE})
        return
    if skin == 'bunny':
        for x in (20 + dx, 34 - dx):
            h.bevel(x, 1, 10, 15, 4, INK)
            h.bevel(x + 2, 3, 6, 12, 2, WHITE)
            h.bevel(x + 3, 5, 4, 10, 1, CORAL)
            h.box(x + 4, 6, 2, 5, GOLD)
        h.box(19 + dx, 5, 2, 4, INK)
        h.box(20 + dx, 4, 3, 3, WHITE)
        return
    for right in (False, True):
        if skin == 'bear':
            x = (39 - fold if right else 10 + fold) + dx
            h.bevel(x, 3 + fold, 15, 15, 5, INK)
            h.bevel(x + 2, 5 + fold, 11, 11, 3, SHELL)
            h.bevel(x + 4, 7 + fold, 7, 8, 2, STEEL)
            h.box(x + 5, 8 + fold, 5, 4, RIM)
            h.box(x + 5, 5 + fold, 4, 1, WHITE)
            continue
        if skin == 'cat':
            rows = ['..###.........', '.#wws#........', '.#wsss#.......', '.#wspps#......',
                    '#wspppps#.....', '#wspggpps#....', '#wspgggpps#...', '#wspggggpps#..',
                    '#wsppggggpss#.', '#wsspppppssss#', '#wsssssssssss#', '#sssssssssss#.',
                    '#ssssssssss#..', '.#sssssss##...', '..#######.....']
            x, y = 11 + fold, 2 + fold
        elif skin == 'mecha':
            rows = ['###...........', '#ww##.........', '.#wms##.......', '.#wmms##......',
                    '..#wmmtg##....', '..#smmmtgg##..', '...#smmmtggg#.', '...#ssmmmttgs#',
                    '....#ssmtssss#', '....#sstsssss#', '....#sssssss#.', '.....#sssss#..',
                    '.....#sss##...', '......###.....']
            x, y = 8 + fold, 5 + fold
        else:
            raise ValueError(skin)
        if right:
            x = 64 - x - len(rows[0])
            rows = [row[::-1] for row in rows]
        h.stamp(x + dx, y, rows, {'#': INK, 'w': WHITE, 's': SHELL, 'p': CORAL,
                                   'g': GOLD, 'm': MINT if light else TEAL, 't': RIM})


def trim(h, skin, light):
    """Helmet details stay outside the rectangular gaze patch."""
    if skin == 'cat':
        for x in (25, 31, 37):
            h.box(x, 13, 3, 2, STEEL)
            h.box(x + 1, 15, 1, 1, PALE)
    elif skin == 'bunny':
        h.stamp(41, 8, ['...##...', '..#ww#..', '.##ww##.', '#wwyyww#',
                        '#wwyyww#', '.##ww##.', '..#ww#..', '...##...'],
                {'#': RUST, 'w': WHITE, 'y': LEMON})
    elif skin == 'mecha':
        for x in (16, 40):
            h.box(x, 14, 8, 1, MINT if light else TEAL)
            h.box(x + 2, 15, 5, 1, TEAL)
        h.stamp(27, 10, ['##......##', '#m##..##m#', '.#mm##mm#.',
                         '..#mggm#..', '...#mm#...', '....##....'],
                {'#': INK, 'm': MINT if light else TEAL, 'g': GLEAM})


def badge(b, skin, light):
    if skin == 'cat':
        b.bevel(22, 40, 20, 5, 2, INK)
        b.box(23, 41, 18, 2, CORAL)
        b.bevel(27, 40, 10, 10, 3, INK)
        b.bevel(28, 41, 8, 8, 2, '#e89a26')
        b.bevel(28, 41, 7, 6, 2, '#ffda54')
        b.box(30, 42, 3, 2, WHITE)
        b.box(31, 46, 2, 3, INK)
    elif skin == 'sprout':
        b.bevel(19, 39, 26, 6, 2, INK)
        b.box(21, 40, 22, 3, CORAL)
        b.box(23, 40, 14, 1, GOLD)
        b.bevel(20, 41, 6, 11, 1, INK)
        b.box(21, 41, 4, 9, CORAL)
        b.box(21, 47, 4, 2, GOLD)
    elif skin in ('bunny', 'bear'):
        b.stamp(23, 40, ['.####........####.', '#wggg##....##gggw#', '#gccccc####cccccg#',
                         '#gcrrcc#gg#ccrrcg#', '#gccrrc#gc#crrccg#', '#cccrcc#cc#ccrccc#',
                         '#cccc##.##.##cccc#', '.####........####.'],
                {'#': INK, 'w': WHITE, 'c': '#e44a68' if skin == 'bunny' else '#c33b34',
                 'r': '#8e3241', 'g': GOLD})
    elif skin == 'mecha':
        b.stamp(27, 42, ['...####...', '..#gmmt#..', '.#gmmmmg#.', '#gmmggmmg#',
                         '.#tmmmmg#.', '..#tmmg#..', '...####...'],
                {'#': INK, 'm': MINT if light else TEAL, 'g': GLEAM, 't': TEAL})
