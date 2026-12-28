"""Show two light flicks and a stronger return using the desktop's motion model."""

from PIL import ImageDraw
from PySide6.QtCore import QPoint, QRect

from art.preview import H, ROOT, W, data, save_gif, scene
from toss import Flick, Flight


def render():
    frames, times = [], []
    screen = QRect(0, 0, W * 4, H * 4)
    origin = QPoint(16, 80)
    mouse = 82

    def show(pose, index, top, delay, down=False):
        x = round(top.x() / 4) + 32
        image = scene(len(frames), pose, index, x, 20 - round(top.y() / 4), dx < 0)
        draw = ImageDraw.Draw(image)
        arrow = [(0, 0), (0, 14), (4, 11), (7, 17), (10, 15), (7, 10), (12, 10)]
        y = 56 + int(down)
        draw.polygon([(mouse + a, y + b) for a, b in arrow],
                     fill='#ffbb4f' if down else '#fffcf0', outline='#142039')
        if down:
            for a, b in ((0, -1), (-1, 0), (-1, -1), (1, -1)):
                draw.line((mouse + 4*a, y + 4*b, mouse + 6*a, y + 6*b), '#ff803e', 2)
        frames.append(image)
        times.append(round(delay / 10) * 10)

    for dx in (72, 72, -130):
        grab = round(origin.x() / 4) + (21 if dx < 0 else 43)
        previous = mouse
        for i in range(1, 9):
            mouse = round(previous + (grab - previous) * i / 8)
            show('idle', 0, origin, 40)
        show('idle', 2, origin, 100, True)
        gesture = Flick(0, origin)
        for t in range(20, 101, 20):
            release = origin + QPoint(round(dx * t / 100), 0)
            mouse = grab + round(dx * t / 400)
            gesture.record(t, release)
            show('lift', 0, release, 20, True)
        velocity = gesture.release(100, release)
        flight = Flight(release, velocity, 256, [screen])
        for t in range(0, flight.duration_ms, 20):
            index = flight.roll_frame(t, len(data['clips']['fly']['ms']))
            show('fly', index, flight.position(t), 20)
        origin = flight.landing
        for index, ms in enumerate(data['clips']['land']['ms']):
            show('land', index, origin, ms)
        for pose in (('dizzy', 'dizzy') if flight.strong else ('wave',)):
            for index, ms in enumerate(data['clips'][pose]['ms']):
                show(pose, index, origin, ms)
    save_gif(ROOT / 'preview/抛掷.gif', frames, times)


if __name__ == '__main__':
    render()
