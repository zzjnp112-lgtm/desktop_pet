"""Recognize addressed pet commands; unmatched conversation is left untouched."""

from dataclasses import dataclass
from datetime import datetime
import re

from notebook import Category, MAX_TEXT, PRIVATE
from reminder_time import BAD_TIME, NUMBER, number, parse_reminder
from user_store import LocalError


@dataclass(frozen=True)
class Action:
    name: str
    value: object = None


SKIN_NAMES = {
    'classic': ('原版', '原版小铆', '经典', '初始', '默认'),
    'cat': ('猫', '小猫', '猫耳朵', '猫耳', '猫咪', '海盐猫咪', '海盐猫'),
    'bear': ('熊', '小熊', '蜂蜜小熊', '蜂蜜熊'),
    'mecha': ('机甲', '暗夜机甲', '暗夜'),
    'bunny': ('兔', '兔耳', '小兔', '兔子', '樱花兔', '小兔子'),
    'sprout': ('新芽', '嫩芽', '豆芽', '薄荷', '薄荷新芽', '小草'),
}

SIMPLE = {
    'skills': ('导入skill', '导入技能', '导入一个skill', '管理skill', 'skill管理', '打开skill管理', '角色管理', '导入角色', '切换角色'),
    'wardrobe': ('打开衣柜', '打开皮肤衣柜', '更换皮肤', '换皮肤', '换个皮肤', '看看皮肤', '换装', '皮肤衣柜'),
    'memory': ('打开记忆本', '打开记忆', '记忆本', '查看记忆本', '管理记忆', '添加记忆', '我的记忆本'),
    'settings': ('打开陪伴设置', '陪伴设置', '调整提醒', '设置提醒', '打开提醒设置'),
    'help': ('帮助', '指令', '能做什么', '有哪些指令', '怎么控制你', '你会什么', '你能干什么', '你能做什么'),
    'greet': ('挥手', '挥挥手', '挥个手', '打个招呼', '打招呼', '和我打个招呼', '招招手'),
    'walk': ('散散步', '走两步', '出去走走', '走一走', '溜达一下', '散步', '走走', '去散步'),
    'nap': ('睡觉', '休眠', '睡一会', '睡一会儿', '打盹', '打个盹', '睡吧', '去睡觉', '睡一觉'),
    'wake': ('起床', '醒来', '醒醒', '醒一下', '叫醒小铆', '别睡了', '起来啦', '唤醒'),
    'home': ('回到主屏', '回主屏', '回家', '回到原位'),
    'close': ('收起对话框', '收起聊天框', '关闭聊天框', '关闭对话框', '收起聊天'),
    'return': ('结束摸鱼', '停止摸鱼', '提前结束摸鱼', '提前结束休息', '结束休息', '回来工作'),
    'pause': ('暂停陪伴', '暂停提醒', '暂停陪伴一小时', '暂停陪伴1小时', '一小时别打扰我', '安静一小时'),
    'resume': ('恢复陪伴', '恢复提醒', '继续陪伴', '恢复自动提醒', '取消暂停'),
    'clear_notes': ('清空记忆', '清空记忆本', '清除全部记忆', '清空所有记忆', '删除全部记忆', '忘记所有事', '忘掉全部记忆', '忘记所有记忆'),
}
ALIASES = {alias: name for name, phrases in SIMPLE.items() for alias in phrases}
TOGGLE = {'自由散步': 'walking', '自动散步': 'walking', '散步': 'walking',
          '互动气泡': 'bubbles', '气泡': 'bubbles', '主动聊天': 'chat',
          '摸鱼提醒': 'breaks', '休息提醒': 'breaks', '作息关怀': 'daily', '作息提醒': 'daily',
          '免打扰': 'quiet', '免打扰时段': 'quiet'}
HABIT = re.compile(r'^(?:我(?:平时|经常|总是|习惯|通常|一般|每天|每周|每晚|早上总|爱在|会在)|我的习惯|习惯是|每天|每周|每晚)')
LIKE = re.compile(r'^(?:我(?:最|比较|特别|很|更|不太|不|一直|非常|超)?(?:喜欢|爱吃|爱喝|爱看|爱玩|爱听|爱好|爱用|讨厌|偏好|不吃|不喝|偏爱|想叫)|我的(?:喜好|爱好|最爱|偏好)|喜欢|偏爱|讨厌)')
CATEGORIES = {'习惯': Category.HABIT, '喜好': Category.LIKE, '偏好': Category.LIKE,
              '重要事情': Category.EVENT, '重要的事': Category.EVENT, '重要事项': Category.EVENT,
              '重要事件': Category.EVENT, '重要的事情': Category.EVENT, '大事': Category.EVENT}
QUERY = {
    Category.HABIT: ('我有什么习惯', '我的习惯', '我的习惯是什么', '我有哪些习惯', '我的习惯有哪些', '我有什么习惯吗'),
    Category.LIKE: ('我喜欢什么', '我喜欢啥', '我的喜好', '我的偏好', '我有哪些喜好', '我有什么喜好', '我的爱好是什么'),
    Category.EVENT: ('我有哪些重要事情', '有什么重要的事', '重要事情', '我的重要事项', '我的提醒', '我有哪些提醒', '有哪些重要的事', '查看提醒', '查看待办', '我的待办'),
    None: ('记得什么', '你记住了什么', '你记住了哪些事', '你记得我什么', '你记得什么',
           '你记得我哪些事', '你对我有什么了解', '记住了什么', '看看记忆', '查看记忆', '我的记忆', '你记得哪些事'),
}


def categorize(text):
    if HABIT.match(text):
        return Category.HABIT
    if LIKE.match(text):
        return Category.LIKE
    return Category.EVENT


def suggestion(text):
    """Identify statements eligible for one-click saving or opt-in local capture."""
    if (len(text) > MAX_TEXT or not text.startswith('我') or not text.isprintable()
            or re.search(r'[?？]|[吗呢么][。！!]*$|什么|是不是|为什么|如果|举例|比如|你呢|，你|。.+|别记|不[要用]记|别保存|不[要用]保存', text)
            or PRIVATE.search(text)):
        return None
    if re.match(r'^我(?:叫|的生日是|的名字是|的生日在)', text):
        return Category.EVENT
    category = categorize(text)
    return category if category is not Category.EVENT else None


def _memory(text, compact, now):
    question = compact.replace('你还记得', '你记得').rstrip('吗')
    for category, phrases in QUERY.items():
        if question in phrases or re.sub('^你记得', '', question) in phrases:
            return Action('recall', (category, ''))
    asked = re.sub(r'^(?:你)?(?:还)?记得', '', question)
    if asked in ('我叫什么', '我叫什么名字', '我的名字是什么', '我是谁'):
        return Action('recall', (None, '我叫'))
    if asked in ('我的生日', '我什么时候过生日', '我的生日是什么时候', '我的生日是哪天'):
        return Action('recall', (None, '生日'))
    if re.fullmatch(r'我(?:最|比较|平时|通常)?(?:喜欢|爱)(?:吃|喝|看|玩|听|用|做)?(?:什么|啥)', asked):
        return Action('recall', (Category.LIKE, ''))
    query = re.fullmatch(r'(?:我)?(今天|明天|后天)(?:我)?(?:有)?(?:什么|哪些)(?:重要的?)?(?:事|事情|安排|提醒|待办)', question)
    if query:
        return Action('agenda', ('今天', '明天', '后天').index(query.group(1)))
    query = re.fullmatch(r'(?:查找记忆|搜索记忆|查一下记忆|你还记得|你记得)[：:，, ]*(.+?)(?:吗)?', text)
    if query:
        return Action('recall', (None, query.group(1)))
    if compact.startswith(('别记', '不要记', '不用记', '别保存', '不要保存', '不用保存')):
        return Action('skip')
    forget = re.fullmatch(r'(?:忘掉|请忘记|忘记|删除记忆|删掉记忆|删除关于)[：:，, ]*(?:关于)?(.*?)(?:的记忆)?', text)
    if forget:
        term = forget.group(1).strip()
        return Action('forget', term) if term else Action('memory')
    remember = re.fullmatch(
        r'(?:请)?(?:你)?(?:记住|记着|记下|记一下|记一笔|记个事|记到记忆本|存入记忆本|记在记忆本里|记录)(?:一下)?[：:，, ]*(.*)', text)
    if remember:
        detail = remember.group(1).strip()
        if not detail:
            return Action('memory')
        category = None
        label = re.match(r'^(?:我的)?(习惯|喜好|偏好|重要事情|重要事项|重要的事情|重要的事|重要事件|大事)[：:]\s*', detail)
        if label:
            category = CATEGORIES[label.group(1)]
            detail = detail[label.end():]
        if '提醒我' in detail:
            reminder = parse_reminder(detail, now)
            if reminder:
                due, detail = reminder
                return Action('remember', (Category.EVENT, detail, int(due.timestamp())))
        return Action('remember', (category or categorize(detail), detail, 0))
    if compact.startswith(('提醒我', '记忆本', '存入记忆本')) or '提醒我' in compact or '叫我' in compact:
        reminder = parse_reminder(text, now)
        if reminder:
            due, detail = reminder
            return Action('remember', (Category.EVENT, detail, int(due.timestamp())))
    return None


def recognize(message, now=None):
    """Return a single local action only for a full matching message."""
    now = now or datetime.now()
    raw = message.strip()
    if not raw or raw.startswith(('/聊 ', '/chat ')):
        return None
    text = re.sub(r'^(?:小铆|小机器人)[，,:：！! ]*', '', raw).strip()
    text = re.sub(r'^(?:可以|能不能|能否|麻烦你|麻烦|请你|请|帮忙|帮我|替我|你能不能|你能|你可以|给我|让我|把你|把小铆|把)[，, ]*',
                  '', text, count=1)
    text = re.sub(r'^(?:帮我|给我|请|替我|把你|把小铆|把)[，, ]*', '', text, count=1)
    if '\n' in text:
        if re.match(r'^(?:你)?(?:记住|记下|记一下|记录|忘记|删除记忆|搜索记忆|提醒我|导入\s*skill)', text, re.I) or '提醒我' in text:
            raise LocalError('请一次说一件事，分行内容没有发送。')
        return None
    text = text.rstrip('。!?！？ 　')
    compact = re.sub(r'\s+', '', text).casefold()
    stripped = re.sub(r'(?:一下吧|好吗|好不好|可以吗|行吗|一下|吧|呀|嘛|啦|吗)$', '', compact)
    for form in (compact, stripped):
        if form in ALIASES:
            return Action(ALIASES[form])
    interval = re.fullmatch(rf'(?:每隔?|工作|连续工作)({NUMBER}|半)(分钟|(?:个)?小时)(?:后)?提醒我(?:起来)?(?:休息|摸鱼)(?:一下)?',
                            stripped)
    if interval:
        hours = interval[2].endswith('小时')
        if interval[1] == '半':
            return Action('interval', 30 if hours else 0)
        return Action('interval', number(interval[1]) * (60 if hours else 1))
    memo = _memory(text, compact, now)
    if memo:
        return memo
    switch = re.fullmatch(r'(开启|启用|关闭|打开|关掉|停用|取消|停止|恢复|显示|隐藏)(.+)', stripped)
    if switch and switch[2] in TOGGLE:
        enabled = switch[1] in ('开启', '启用', '打开', '恢复', '显示')
        return Action('toggle', (TOGGLE[switch[2]], enabled))
    if stripped in ('别走了', '别乱跑', '别动', '不许动', '不要乱跑', '不要走动', '停下来', '停下'):
        return Action('toggle', ('walking', False))
    move = re.fullmatch(r'(?:去|移到|移动到|走到|到|放到|靠|挪到|站到|待在|移去)(?:屏幕|桌面)?(左上|左下|右上|右下|中间|中央|中心)(?:角)?(?:去)?', stripped)
    if move:
        return Action('move', move[1])
    if stripped in ('大', '小'):
        return None
    if re.fullmatch(r'(?:变|再|稍微)?(?:放大|大)(?:一?点(?:儿)?|一号|一些)?', stripped):
        return Action('size', '+')
    if re.fullmatch(r'(?:变|再|稍微)?(?:缩小|小)(?:一?点(?:儿)?|一号|一些)?', stripped):
        return Action('size', '-')
    size = re.fullmatch(r'(?:切换到|切到|换成|变成|设为|调成|调整为|调到|改成|恢复)(?:尺寸|大小)?(迷你|标准|大号|特大|[2-5]倍)(?:尺寸|大小)?', stripped)
    if size:
        return Action('size', size[1])
    rest = re.fullmatch(rf'(?:开始|现在|我要|让我|来)?(?:摸鱼|休息|摸会儿鱼)(?:一下|一会儿|一会|({NUMBER})分钟?)?', stripped)
    if rest:
        return Action('rest', number(rest[1]) if rest[1] else None)
    command = re.sub(r'^(皮肤|角色)(?=换|切换|改|调|变|设为)', '', stripped)
    change = re.fullmatch(r'(?:切换(?:一下)?(?:到|成|为|回)?|切到|切回|更换(?:成|为)?|换成|换上|换回|换个|换|使用|用|穿上|穿|改成|改用|打开|恢复|变成|变身|调成|设为|设置为)(.+)', command)
    if change:
        target = re.sub(r'^(?:(?:api|聊天api|服务|模型|角色|皮肤)(?:切换到|换成|改成|改为|为|到)?)', '', change[1])
        api = re.sub(r'(?:的)?(?:api|模型|服务|聊天)$', '', target)
        if api in ('codex', 'deepseek', '深度求索'):
            return Action('provider', 'codex' if api == 'codex' else 'deepseek')
        if target in ('原版小铆', '小铆', '小铆角色') and '皮肤' not in stripped:
            return Action('original')
        if target.startswith('skill') and target != 'skill管理':
            return Action('skill', re.sub('^(?:切换到|切到|换成|改成|为|到|[·:：])', '', target[5:]))
        name = re.sub(r'^(?:一套|一个|成|我的)', '', target)
        name = re.sub(r'(?:的)?(?:皮肤|造型|装扮)$', '', name)
        for key, aliases in SKIN_NAMES.items():
            if name in aliases:
                return Action('skin', key)
        if target.endswith('皮肤') or '皮肤换成' in stripped:
            return Action('wardrobe')
    direct = re.fullmatch(r'(?:聊天)?(?:api|模型|服务)(?:切换到|切到|换成|换到|改为|切换成|改成|用)(codex|deepseek)', stripped)
    if direct:
        return Action('provider', direct[1])
    if stripped.startswith(('导入skill', '删除skill', '切换skill', '管理skill')):
        return Action('skills')
    if stripped.startswith(('提醒我', '记住', '忘记', '删除记忆', '清空记忆')):
        raise LocalError(BAD_TIME if '提醒我' in stripped else '请打开记忆本查看和管理。')
    return None
