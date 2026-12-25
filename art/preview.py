"""Compose the release previews from the same sprite atlas the desktop loads."""

import json
import math
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
atlas = Image.open(ROOT / 'assets/robot.png')
data = json.loads((ROOT / 'assets/clips.json').read_text())
W, H = 176, 96


def pixel_frame(name, index):
    y = data['clips'][name]['row'] * 64
    x = index * 64
    return atlas.crop((x, y, x + 64, y + 64))


def scene(tick, action, index, x, height=0, mirror=False):
    image = Image.new('RGB', (W, H), '#a3dfed')
    d = ImageDraw.Draw(image)
    for y, color in [(20, '#afe8ee'), (36, '#c5efee'), (50, '#dcf6eb'),
                     (66, '#f6f7d5')]:
        d.rectangle((0, y, W, H), fill=color)
    # The sky loops in both space and time.
    d.ellipse((122, 12, 144, 34), '#fff9d6')
    d.ellipse((124, 14, 142, 32), '#ffe696')
    for x0, y, width in [(7, 20, 36), (124, 28, 36), (31, 41, 26), (99, 10, 17)]:
        for left, right, delta in ((0, width, 0), (3, width-4, 2), (8, width-9, 4), (10, width-13, 6)):
            if right > left:
                d.rectangle((x0+left, y-delta, x0+right, y+1), '#ffffee')
    for j in range(W):
        y = round(58 + 5*math.sin(j/11) - 4*math.cos((j-10)/19))
        d.line((j,y,j,80), fill='#93d8cd')
        y = round(67 - 5*math.sin((j+26)/14) - 4*math.cos(j/24))
        d.line((j,y,j,80), fill='#62bfb5')
    for j in range(0,W,3):
        y=72+int(3*math.sin(j/9))
        d.rectangle((j,y,j+3,80), '#348f8f')
    for y, color in [(78, '#cff28d'), (80, '#85cd86'), (83,'#54b281'),
                     (85, '#247875'), (87,'#205069'), (90,'#1e425a')]:
        d.rectangle((0,y,W,H),color)
    for j in range(0,W,27):
        d.rectangle((j,82,j+6,82), '#b6e779')
        d.rectangle((j+10,84,j+12,87), '#54b281')
        d.rectangle((j+12,91,j+19,92), '#275673')
        d.rectangle((j,89,j+3,89), '#276578')
    for j,y in [(12,72), (18,68), (31,74), (144,74), (151,69), (165,72)]:
        d.rectangle((j,y,j+1,79), '#296b68')
        d.rectangle((j-2,y+3,j,y+4), '#7fcb76')
        d.rectangle((j-2,y-1,j+3,y), '#ffffed')
        d.rectangle((j,y-3,j+1,y+2), '#ffffed')
        d.rectangle((j,y-1,j+1,y), '#ffae44')
    for j,y in [(19,46), (47,29), (151,48), (114,17), (59,10)]:
        size=1 if (tick+j)%18<6 else 0
        d.line((j-size,y,j+size,y), '#ffffed')
        d.line((j,y-size,j,y+size), '#ffffed')
    half=19-height//2
    d.ellipse((x-half,78,x+half,81),'#4a997b')
    sprite=pixel_frame(action,index)
    if mirror:
        sprite = sprite.transpose(Image.FLIP_LEFT_RIGHT)
    image.paste(sprite, (x-32,20-height), sprite)
    return image


def render():
    frames, times = [], []
    def add(action,index,x,height=0,ms=None):
        frames.append(scene(len(frames),action,index,x,height))
        delay=ms if ms else data['clips'][action]['ms'][index]
        times.append(round(delay/10)*10)
    for i in range(4):
        add('idle', i, 76, ms=(330,260,100,300)[i])
    for i in range(24):
        add('walk', i%8, 76+i)
    for i in range(8):
        add('wave', i, 100)
    for i in range(22):
        p=i/21
        add('lift', (i//3)%4, round(100-24*(0.5-0.5*math.cos(p*math.pi))),
            round(16*math.sin(p*math.pi)), ms=60)
    for i in range(5):
        add('land',i,76)
    add('idle',1,76, ms=230)
    for i in range(4):
        add('sleep',i,76)
    add('idle',2,76,ms=120)
    save_gif(ROOT/'preview/小铆.gif', frames, times, cover_index=31)


def save_gif(path, frames, times, cover_index=None):
    """Use one exact palette so resizing never dithers the pixel edges."""
    colors = sorted({c for im in frames for c in set(im.getdata())})
    assert len(colors) <= 256
    palette = Image.new('P', (1, 1))
    palette.putpalette([v for col in colors for v in col] + [0] * (768 - len(colors) * 3))
    frames=[im.quantize(palette=palette, dither=Image.NONE).resize((W*4,H*4),Image.NEAREST)
            for im in frames]
    if cover_index is not None:
        frames[cover_index].convert('RGB').save(path.with_suffix('.png'), optimize=True)
    # Store identical neighbours as one frame with a longer hold.
    unique_frames = []
    unique_times = []
    for image, delay in zip(frames,times):
        if unique_frames and image.tobytes()==unique_frames[-1].tobytes():
            unique_times[-1]+=delay
        else:
            unique_frames.append(image)
            unique_times.append(delay)
    frames, times = unique_frames, unique_times
    frames[0].save(path, save_all=True, append_images=frames[1:],
                   duration=times, loop=0, optimize=True, disposal=1)
    with Image.open(path) as saved:
        assert saved.n_frames == len(frames)
        for i, original in enumerate(frames):
            saved.seek(i)
            assert saved.convert('RGB').tobytes() == original.convert('RGB').tobytes(), i
            assert saved.info['duration'] == times[i]


def sheet():
    board = Image.new('RGB',(1080,526),'#edf2e9')
    d=ImageDraw.Draw(board)
    font = ImageFont.truetype('/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc',23,index=2)
    for i,(name,tag,phase) in enumerate([
        ('idle','待机',0),('walk','散步',2),('wave','招手',2),
        ('lift','拎起',0),('land','落地',1),('sleep','休眠',2)]):
        x, y = i%3*360+180,i//3*263
        sprite=pixel_frame(name,phase).resize((192,192), Image.NEAREST)
        d.ellipse((x-70,y+186,x+70,y+201),'#bed6c9')
        board.paste(sprite,(x-96,y+(0 if name=='lift' else 14)),sprite)
        d.text((x-23,y+208),tag,font=font,fill='#172e3a')
    board.save(ROOT/'preview/动作.png',optimize=True)


if __name__=='__main__':
    render()
    sheet()
