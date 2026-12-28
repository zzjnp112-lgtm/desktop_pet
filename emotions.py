"""Local gestures, short-lived moods and one-line reactions for the two chat roles."""

from collections import deque
from enum import Enum

from PySide6.QtCore import QPoint


class Mood(Enum):
    """Each reaction has one pose and two sets of offline lines."""

    CALM = ('自在', 'idle', (), ())
    SLEEPY = ('困困', 'sleep', (), ())
    HAPPY = ('开心', 'wave', ('再飞一圈！', '完美着陆！'), ('可以啊兄弟', '芜湖，起飞！'))
    CONTENT = ('满足', 'pat', ('嘿嘿，充满电啦！', '再摸一下嘛。'), ('舒服了兄弟', '哈哈哈，再来一下'))
    ANNOYED = ('气鼓鼓', 'grump', ('哎呀，按钮要坏啦！', '让我缓一缓嘛。'), ('别戳了兄弟', '我去，还点呢？'))
    DIZZY = ('晕乎乎', 'dizzy', ('咦，怎么有两个月亮？', '我的星星还在转…'), ('我去，给我甩懵了', '慢点啊兄弟，晕了'))
    SULKY = ('闹别扭', 'sulk', ('哼，先不理你了。', '我要冷静三秒。'), ('不玩了，真晕了', '行，你自己飞吧'))
    SURPRISED = ('惊醒', 'wake', ('啊？我醒着呢！', '早呀，几点啦？'), ('咋了兄弟？', '啊？我刚睡着'))

    def __init__(self, label, clip, original, skill):
        self.label = label
        self.clip = clip
        self.original = original
        self.skill = skill


class Reactions:
    """Keep gesture timing in memory. An interrupted throw never counts as a landing."""

    def __init__(self):
        self.taps = 0
        self.last_tap = 0
        self.throws = deque(maxlen=5)
        self.previous = {}
        self.reset_stroke()

    def tap(self, now, head, asleep):
        if self.taps == 3 or not 0 <= now - self.last_tap <= 500:
            self.taps = 0
        self.taps += 1
        self.last_tap = now
        if self.taps == 3:
            return Mood.ANNOYED
        if asleep:
            return Mood.SURPRISED
        if head:
            return Mood.CONTENT
        return Mood.HAPPY

    def reset_stroke(self):
        self.stroke_start = None
        self.turn = None

    def stroke(self, now, x):
        """Require a deliberate back-and-forth pass across the helmet in sprite pixels."""
        if self.stroke_start is None or not 0 <= now - self.stroke_start <= 1400:
            self.stroke_start, self.first, self.turn = now, x, None
        if self.turn is None:
            if abs(x - self.first) >= 9:
                self.turn = x
        elif self.turn > self.first:
            self.turn = max(x, self.turn)
            if self.turn - x >= 8:
                self.reset_stroke()
                return True
        else:
            self.turn = min(x, self.turn)
            if x - self.turn >= 8:
                self.reset_stroke()
                return True
        return False

    def landing(self, now, strong):
        self.throws.append(now)
        if len(self.throws) == self.throws.maxlen and now - self.throws[0] <= 25000:
            self.throws.clear()
            return Mood.SULKY
        return Mood.DIZZY if strong else Mood.HAPPY

    def line(self, mood, skill):
        lines = mood.skill if skill else mood.original
        key = (mood, skill)
        index = self.previous.get(key, 0)
        self.previous[key] = (index + 1) % len(lines)
        return lines[index]


def gaze_at(pointer, position, scale):
    """Map desktop coordinates to visor pixels, with a small dead zone at the centre."""
    delta = pointer - (position + QPoint(32, 26) * scale)
    if QPoint.dotProduct(delta, delta) > (150 * scale) ** 2:
        return None
    dx = max(-3, min(3, round(delta.x() / (10 * scale))))
    dy = max(-2, min(2, round(delta.y() / (9 * scale))))
    return dx, dy
