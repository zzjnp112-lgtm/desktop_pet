"""Local companion timing. Polling produces at most one invitation and never sends chat."""

from dataclasses import dataclass, fields
from datetime import timedelta
from enum import Enum
import random


class Kind(Enum):
    CHAT = '主动聊天'
    REST = '摸鱼提醒'
    START = '摸鱼中'
    BACK = '收心提醒'
    MORNING = '早安'
    LUNCH = '午饭'
    DINNER = '晚饭'
    NIGHT = '晚安'
    EVENT = '重要事情'


DAILY = (Kind.MORNING, Kind.LUNCH, Kind.DINNER, Kind.NIGHT)
LIMITS = {'chat_minutes': (5, 240), 'work_minutes': (5, 180), 'rest_minutes': (1, 60),
          'reminder_level': (0, 1)}


def read_int(prefs, name, default, low, high):
    try:
        value = int(prefs.value('care/' + name, default))
    except (ValueError, TypeError, OverflowError):
        return default
    return value if low <= value <= high else default


@dataclass(frozen=True)
class Routine:
    """Intervals use minutes. Daily times use minutes from local midnight."""

    chat: bool = True
    chat_minutes: int = 60
    breaks: bool = True
    work_minutes: int = 45
    rest_minutes: int = 5
    daily: bool = True
    morning: int = 8 * 60 + 30
    lunch: int = 12 * 60
    dinner: int = 18 * 60 + 30
    night: int = 23 * 60
    quiet: bool = True
    quiet_start: int = 23 * 60 + 30
    quiet_end: int = 8 * 60
    reminder_level: int = 0

    @classmethod
    def load(cls, prefs):
        data = {}
        for field in fields(cls):
            key = field.name
            if field.type is bool:
                data[key] = prefs.value('care/' + key, field.default, type=bool)
            else:
                low, high = LIMITS.get(key, (0, 1439))
                data[key] = read_int(prefs, key, field.default, low, high)
        return cls(**data)

    def save(self, prefs):
        for field in fields(self):
            prefs.setValue('care/' + field.name, getattr(self, field.name))
        prefs.sync()

    def silent(self, minute):
        if not self.quiet:
            return False
        start, end = self.quiet_start, self.quiet_end
        if start < end:
            return start <= minute < end
        return minute >= start or minute < end

    def time_for(self, kind):
        return getattr(self, kind.name.lower())

    def due_day(self, kind, now):
        """An invitation just after midnight can belong to yesterday's late schedule."""
        delta = minute_of_day(now) - self.time_for(kind)
        return (now.date() - timedelta(days=int(delta < 0))).isoformat()


def minute_of_day(now):
    return now.hour * 60 + now.minute


class Schedule:
    """Daily greetings, opt-in rest timers and two independent active-time counters."""

    def __init__(self, prefs, now):
        self.prefs = prefs
        self.routine = Routine.load(prefs)
        self.last = now.timestamp()
        self.work = self.company = 0
        self.available = self.last + 15
        self.muted_until = read_int(prefs, 'muted_until', 0, 0, self.last + 3600)
        self.rest_until = read_int(prefs, 'rest_until', 0, 0, self.last + 3601)
        self.later_until = read_int(prefs, 'later_until', 0, 0, self.last + 601)
        self.seen = {k: prefs.value('care/seen_' + k.name, '') for k in DAILY}

    def set_routine(self, routine, now):
        if (self.routine.chat, self.routine.chat_minutes) != (routine.chat, routine.chat_minutes):
            self.company = 0
        if (self.routine.breaks, self.routine.work_minutes) != (routine.breaks, routine.work_minutes):
            self.work = 0
            self.cancel_later()
        self.routine = routine
        routine.save(self.prefs)
        self.last = now.timestamp()

    def _store(self, key, value):
        self.prefs.setValue('care/' + key, value)
        self.prefs.sync()

    def silent(self, now):
        return self.muted_until > now.timestamp() or self.routine.silent(minute_of_day(now))

    def pause(self, now):
        ts = now.timestamp()
        self.muted_until = 0 if self.muted_until > ts else int(ts) + 3600
        self._store('muted_until', self.muted_until)
        self.last = ts
        self.available = ts + 15

    def rest(self, now, minutes):
        """A started break survives app restarts. A zero length cancels the return prompt."""
        ts = now.timestamp()
        self.rest_until = round(ts + minutes * 60) if minutes else 0
        self.cancel_later()
        self._store('rest_until', self.rest_until)
        self.last = ts
        self.work = 0
        self.available = ts + 15

    def tick(self, now, idle, blocked=False, topic_free=True):
        """Return a due kind without marking it delivered until the card is visible."""
        ts = now.timestamp()
        elapsed, self.last = ts - self.last, ts
        if elapsed < 0 or elapsed > 30:
            # A sleep or clock jump is not computer use.
            self.work = self.company = 0
            self.available = ts + 10
            elapsed = 0
        if self.rest_until and (ts >= self.rest_until + 600 or self.rest_until > ts + 3601):
            self.rest(now, 0)
        if self.muted_until > ts + 3600:
            self.muted_until = 0
            self._store('muted_until', 0)
        if self.later_until and (ts >= self.later_until + 600 or self.later_until > ts + 601):
            self.cancel_later()
        if idle is not None and idle >= 300:
            self.work = 0
            self.cancel_later()
        if blocked or self.silent(now) or (idle is not None and idle >= 120):
            return None
        if self.rest_until:
            return Kind.BACK if ts >= self.rest_until else None
        cfg = self.routine
        if cfg.chat and topic_free:
            self.company += elapsed
        if cfg.breaks:
            self.work += elapsed
        if ts < self.available:
            return None
        if cfg.daily:
            minute = minute_of_day(now)
            for kind in DAILY:
                scheduled = cfg.time_for(kind)
                if ((minute - scheduled) % 1440 < 15 and not cfg.silent(scheduled)
                        and self.seen[kind] != cfg.due_day(kind, now)):
                    return kind
        work_due = self.work - cfg.work_minutes * 60
        chat_due = self.company - cfg.chat_minutes * 60
        if cfg.breaks and self.later_until:
            return Kind.REST if ts >= self.later_until else None
        if cfg.chat and topic_free and chat_due >= 0 and (not cfg.breaks or chat_due > work_due):
            return Kind.CHAT
        if cfg.breaks and work_due >= 0:
            return Kind.REST
        return None

    def delivered(self, kind, now):
        """Space unsolicited cards apart. A user-started break keeps its own deadline."""
        if kind in DAILY:
            self.seen[kind] = self.routine.due_day(kind, now)
            self._store('seen_' + kind.name, self.seen[kind])
        elif kind is Kind.BACK:
            self.rest(now, 0)
        elif kind is Kind.REST:
            self.work = 0
            self.cancel_later()
        elif kind is Kind.CHAT:
            self.company = 0
        self.available = now.timestamp() + 300

    def remind_later(self, now):
        self.later_until = round(now.timestamp() + 600)
        self._store('later_until', self.later_until)
        self.last = now.timestamp()

    def cancel_later(self):
        if self.later_until:
            self.later_until = 0
            self._store('later_until', 0)


# Short, local openings are handed to chat only when the user chooses to reply.
TOPICS = (
    ('今天有哪件小事，让你忍不住笑了一下？', '兄弟，今天碰到啥好玩的没？'),
    ('如果能给我装个新零件，你想装什么？', '给我加个新技能呗，你想让我干啥？'),
    ('我在攒今天的好消息。你有一条要投递吗？', '今天有啥好消息，给我也乐呵一下？'),
    ('有件事不知从哪下手？要一起看看吗？', '有啥卡住的事没？来，一起捋捋。'),
    ('要是现在去散步，你会选哪里？', '要是能瞬移，你现在最想去哪儿？'),
    ('今天有什么值得悄悄奖励自己的事？', '今天干成啥了？给自己发个奖呗。'),
    ('给今天起个电影名吧。你会选什么名字？', '今天要是拍成电影，你说该叫啥？'),
    ('猜猜我的天线收到了什么奇怪的信号？', '我这天线收到条怪消息，要听听不？'),
    ('假如你有一间小店，会卖什么呢？', '要是开个小店，你想卖点啥？'),
    ('今天的心情，像哪一种天气？', '今天心情咋样，放晴了没？'),
    ('最近有什么想学的小本领吗？', '最近想学点啥？要不一起研究研究？'),
    ('要不要交换一个冷笑话？我可以先来。', '要听个冷笑话不？我先来一个？'),
)
LINES = {
    Kind.EVENT: ('你记下的事情到时间了。', '你让我提醒的事到点啦。'),
    Kind.MORNING: ('早呀！今天想先完成哪件小事？', '早啊兄弟，今天先干哪一件？'),
    Kind.LUNCH: ('午饭时间到！去吃点喜欢的吧。', '饭点到啦，兄弟，今天中午吃啥？'),
    Kind.DINNER: ('辛苦啦！吃顿晚饭，给自己充充电。', '到饭点了，忙完这点就去吃饭吧。'),
    Kind.NIGHT: ('天线要熄灯啦。把没做完的事留给明天吧。', '差不多收工啦，兄弟，早点休息。'),
    Kind.REST: ('要不要摸会儿鱼？喝口水，看看窗外吧。', '忙一阵了，摸会儿鱼不？起来溜达一圈。'),
    Kind.START: ('去放松一下吧，{end} 我来叫你。', '放心歇会儿，{end} 我喊你回来。'),
    Kind.BACK: ('摸鱼时间到，先挑件小事做吧。', '摸鱼时间到，兄弟，咱们接着干？'),
}


class Lines:
    def __init__(self):
        self.last_topic = None

    def pick(self, kind, skill, end=''):
        if kind is Kind.CHAT:
            options = [topic for topic in TOPICS if topic != self.last_topic]
            self.last_topic = random.choice(options)
            return self.last_topic[skill]
        return LINES[kind][skill].format(end=end)
