"""Parse local one-off reminder times without consulting a model or the network."""

from datetime import datetime, timedelta
import re

from user_store import LocalError

DIGITS = '零一二三四五六七八九'
NUMBER = r'[0-9零〇一二两三四五六七八九十百]{1,6}'
PERIOD = r'(凌晨|早上|上午|中午|下午|傍晚|晚上|夜里)?'
CLOCK = re.compile(
    rf'{PERIOD}({NUMBER})(?:[:：]([0-9]{{1,2}})|[点时](半|一刻|三刻|{NUMBER}分?)?)')
DAY = re.compile(r'(今天|今晚|明天|明早|明晚|后天|大后天|(?:下|本|这)?(?:周|星期)[一二三四五六日天]|'
                 r'(?:(?:\d{4})[-/年])?\d{1,2}[-/月]\d{1,2}[日号]?)')
RELATIVE = re.compile(
    rf'(?:(半|{NUMBER})(?:个)?小时(?:半|(?:{NUMBER})分钟?)?|{NUMBER}分钟?|{NUMBER}天)(?:以|之)?后')
BAD_TIME = '请写清时间和事情，例如“十分钟后提醒我喝水”或“明天下午三点提醒我开会”。'


def number(text):
    if not text:
        return 0
    if text.isdecimal():
        return int(text)
    value = text.replace('两', '二').replace('〇', '零')
    if any(c not in DIGITS + '十百' for c in value):
        raise LocalError('请使用阿拉伯数字或中文数字。')
    if '十' not in value and '百' not in value:
        return int(''.join(str(DIGITS.index(c)) for c in value))
    match = re.fullmatch('(?:([一二三四五六七八九])百零?)?(?:([一二三四五六七八九]?)十)?([零一二三四五六七八九]?)',
                         value)
    if not match:
        raise LocalError('没有读懂这个数字，请换成阿拉伯数字。')
    hundreds, tens, unit = match.groups()
    return (number(hundreds) * 100 + (number(tens or '一') * 10 if tens is not None else 0)
            + number(unit))


def _date(when, now):
    date = now.date()
    if not when:
        return date
    offsets = {'今天': 0, '今晚': 0, '明天': 1, '明早': 1, '明晚': 1, '后天': 2, '大后天': 3}
    if when in offsets:
        return date + timedelta(days=offsets[when])
    if '周' in when or '星期' in when:
        offset = '一二三四五六日'.index(when[-1].replace('天', '日')) - date.weekday()
        if when.startswith('下') or (offset < 0 and when[0] not in '本这'):
            offset += 7
        return date + timedelta(days=offset)
    parts = [int(n) for n in re.findall('[0-9]+', when)]
    try:
        result = date.replace(year=parts[0] if len(parts) == 3 else date.year,
                              month=parts[-2], day=parts[-1])
        if len(parts) == 2 and result < date:
            result = result.replace(year=date.year + 1)
        return result
    except (ValueError, OverflowError):
        raise LocalError('这个日期不存在，请检查年月日。') from None


def _relative(text):
    if '天' in text:
        return number(text.split('天')[0]) * 1440
    if '小时' not in text:
        return number(text.split('分')[0])
    hours, rest = text.split('小时')
    hours = hours.rstrip('个')
    minutes = 30 if hours == '半' else number(hours) * 60
    if rest.startswith('半'):
        return minutes + 30
    return minutes + (number(rest.split('分')[0]) if '分' in rest else 0)


def _clock(when, match, now):
    period, hh, colon, mm = match.groups()
    if not period:
        period = {'今晚': '晚上', '明晚': '晚上', '明早': '早上'}.get(when)
    hour = number(hh)
    if mm in ('半', '一刻', '三刻'):
        minute = {'半': 30, '一刻': 15, '三刻': 45}[mm]
    else:
        minute = number(colon or (mm or '').rstrip('分'))
    if hour > 23 or minute >= 60:
        raise LocalError('时间超出范围，请使用 00:00 到 23:59。')
    midnight = period in ('晚上', '夜里') and hour == 12
    if midnight:
        hour = 0
    elif period in ('下午', '傍晚', '晚上', '夜里') and 0 < hour < 12:
        hour += 12
    elif period == '中午' and 1 <= hour <= 6:
        hour += 12
    elif period == '凌晨' and hour == 12:
        hour = 0
    elif period in ('上午', '早上', '凌晨') and hour > 12:
        raise LocalError('上午和小时数不一致，请改用 24 小时制。')
    moment = datetime.combine(_date(when, now), datetime.min.time()).replace(hour=hour, minute=minute)
    if midnight or (not when and moment <= now):
        moment += timedelta(days=1)
    if moment <= now:
        raise LocalError('提醒时间已过，请告诉我一个未来的时间。')
    return moment


def parse_reminder(text, now):
    """Recognize a complete reminder or reject a malformed explicit request locally."""
    if '提醒我' not in text and '叫我' not in text:
        return None
    front = text.startswith('提醒我')
    body = text[3:].lstrip(' ，,:：') if front else text
    body = re.sub('^(?:过|再过|在) *', '', body)
    if front:
        body = re.sub(rf'({NUMBER}|半)\s+(?=个?小时|分钟|点|天|[:：])', r'\1', body, count=2)
    else:
        marker = re.search('提醒我|叫我', body)
        body = ''.join(body[:marker.start()].split()) + body[marker.start():]
    relative = RELATIVE.match(body)
    if relative:
        minutes = _relative(relative.group(0))
        if not 1 <= minutes <= 525600:
            raise LocalError('延时提醒请设在 1 分钟到 365 天之间。')
        moment = (now + timedelta(minutes=minutes)).replace(microsecond=0)
        rest = body[relative.end():]
    else:
        date = DAY.match(body)
        tail = body[date.end():].lstrip() if date else body
        clock = CLOCK.match(tail)
        if not clock:
            if front or date or re.match(r'^(?:下周|每天|每周|早上|晚上|上午|下午|中午|傍晚|凌晨|每隔|每|[0-9])', body):
                raise LocalError(BAD_TIME)
            return None
        moment = _clock(date.group(0) if date else None, clock, now)
        rest = tail[clock.end():]
    rest = rest.lstrip(' ，,')
    if not front:
        prefix = re.match(r'(?:请|再|帮我|记得)?(?:提醒我|叫我)', rest)
        if not prefix:
            raise LocalError(BAD_TIME)
        rest = rest[prefix.end():]
    detail = rest.strip(' ，,:：。')
    if not detail or re.match(r'^(?:[0-9]+[分时]|[:：])', rest):
        raise LocalError(BAD_TIME)
    return moment, detail
