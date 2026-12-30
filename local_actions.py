"""Apply the small set of operations available to typed pet commands."""

from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path

from PySide6.QtCore import QPoint

from care import LIMITS
from chat_api import Provider, Role, chat_profile, load_skill
from skins import Atlas, SKINS
from user_store import LocalError


def _toggle(pet, name, enabled, now):
    labels = {'walking': '自由散步', 'bubbles': '互动气泡', 'breaks': '摸鱼提醒',
              'daily': '作息关怀', 'quiet': '免打扰时段', 'chat': '主动聊天'}
    if name == 'walking':
        pet.set_walking(enabled)
    elif name == 'bubbles':
        pet.set_bubbles(enabled)
    else:
        plan = pet.companion.schedule
        plan.set_routine(replace(plan.routine, **{name: enabled}), now)
    return labels[name] + ('已开启。' if enabled else '已关闭。')


def _move(pet, where):
    area = pet.area
    x = area.left() + (area.width() - pet.side) // 2
    y = area.top() + (area.height() - pet.side) // 2
    if '左' in where or '右' in where:
        x = area.left() + 12 if '左' in where else area.right() - pet.side - 11
        y = area.top() + 12 if '上' in where else area.bottom() - pet.side - 11
    pet.place_at(QPoint(x, y))
    return '到啦！'


def _resize(pet, size):
    sizes = ('迷你', '标准', '大号', '特大')
    if size in ('+', '-'):
        scale = pet.scale + (1 if size == '+' else -1)
    elif size in sizes:
        scale = sizes.index(size) + 2
    else:
        scale = int(size[0])
    if not 2 <= scale <= 5:
        return '已经是最小号啦。' if scale < 2 else '已经是最大号啦。'
    pet.change_size(scale)
    return f'已调到{sizes[scale - 2]}，{scale} 倍大小。'


def _skill(pet, name):
    library = pet.skills
    if not name and library.selected:
        entry = library.read(library.selected)
        pet.choose_role(Role.SKILL)
        return '已切到 ' + entry.name + '。'
    if name:
        for key in library.keys():
            try:
                entry = library.read(key)
            except LocalError:
                continue
            if name == ''.join(entry.name.split()).casefold():
                pet.choose_role(Role.SKILL, key)
                return '已切到 ' + entry.name + '。'
    directory = chat_profile(Path(pet.prefs.fileName()).with_name('chat.json'), pet.provider)[2]
    if directory:
        role = load_skill(directory)
        if not name or role.version.lower() == name:
            pet.choose_role(Role.SKILL, '')
            return '已切到 Skill ' + role.version + '。'
    if not name:
        pet.manage_skills()
        return ''
    raise LocalError('找不到这个 Skill，请检查角色名称或先导入。')


def _recall(pet, action, now):
    book = pet.notebook
    if book.error:
        raise LocalError(book.error)
    if action.name == 'agenda':
        day = (now + timedelta(days=action.value)).date()
        records = [n for n in book.notes if n.due and datetime.fromtimestamp(n.due).date() == day]
        records.sort(key=lambda n: n.due)
        label = day.strftime('%m 月 %d 日')
    else:
        category, query = action.value
        records = book.matching(query, category)
        if query == '我叫' and not records:
            records = book.matching('我的名字')
        label = category.value if category else '记忆本'
    if not records:
        return f'{label}里还没有相关记录。'
    answer = '、'.join(n.describe() for n in records)
    if len(answer) > 48:
        answer = answer[:46] + '…'
    return f'{label} · {len(records)} 条\n{answer}'


def perform(pet, action, now=None):
    """Run one parsed action. It can never open a URL, invoke a program or submit chat."""
    now = now or datetime.now()
    op, value = action.name, action.value
    plan = pet.companion.schedule
    if op == 'remember':
        category, text, due = value
        note = pet.notebook.put(category, text, due=due, now=now)
        pet.memory_changed()
        if note.due:
            return f'已记下，{note.time_label()} 提醒你。'
        return f'已记为{note.category.value}，只保存在本机。'
    if op in ('recall', 'agenda'):
        return _recall(pet, action, now)
    if op == 'memory':
        pet.open_notebook()
    elif op == 'forget':
        pet.open_notebook(query=value, deleting=True)
    elif op == 'clear_notes':
        pet.open_notebook(clear=True)
    elif op == 'skip':
        return '好，不会写进记忆本。'
    elif op == 'toggle':
        return _toggle(pet, *value, now)
    elif op == 'interval':
        low, high = LIMITS['work_minutes']
        if not low <= value <= high:
            raise LocalError(f'休息间隔可设为 {low} 到 {high} 分钟。')
        plan.set_routine(replace(plan.routine, breaks=True, work_minutes=value), now)
        return f'已设置，连续使用 {value} 分钟后提醒休息。'
    elif op == 'rest':
        minutes = plan.routine.rest_minutes if value is None else value
        low, high = LIMITS['rest_minutes']
        if not low <= minutes <= high:
            raise LocalError(f'一次可以休息 {low} 到 {high} 分钟。')
        if plan.silent(now):
            raise LocalError('现在处于免打扰或暂停时段，请先恢复陪伴。')
        if plan.rest_until > now.timestamp():
            raise LocalError('正在摸鱼中。要提前回来可以说“结束摸鱼”。')
        plan.rest(now, minutes)
        clock = datetime.fromtimestamp(plan.rest_until).strftime('%H:%M')
        return f'休息 {minutes} 分钟，{clock} 回来。'
    elif op == 'return':
        if not plan.rest_until:
            return '还没有开始摸鱼。'
        plan.rest(now, 0)
        return '已结束摸鱼，欢迎回来。'
    elif op in ('pause', 'resume'):
        if (plan.muted_until > now.timestamp()) != (op == 'pause'):
            pet.companion.card.conceal()
            plan.pause(now)
        return '已暂停陪伴一小时。' if op == 'pause' else '已恢复陪伴，仍遵守免打扰时段。'
    elif op == 'move':
        return _move(pet, value)
    elif op == 'size':
        return _resize(pet, value)
    elif op == 'home':
        pet.come_home()
        return '回到主屏啦。'
    elif op == 'skin':
        try:
            atlas = Atlas(value)
        except RuntimeError as exc:
            raise LocalError(str(exc)) from None
        pet.wear(atlas)
        pet.prefs.setValue('skin', value)
        pet.prefs.sync()
        return f'穿上{SKINS[value].label}啦！'
    elif op == 'provider':
        provider = Provider(value)
        pet.select_provider(provider)
        return f'已切到 {provider.label}，对话和草稿单独保留。'
    elif op == 'original':
        pet.choose_role(Role.XIAOMAO)
        return '已切到原版小铆。'
    elif op == 'skill':
        return _skill(pet, value)
    elif op == 'greet':
        pet.greet()
        return '嗨，我在这里！'
    elif op == 'walk':
        pet.stroll()
        return '出去走两步。'
    elif op == 'nap':
        pet.forced_nap = True
        pet.play('sleep')
        return '我先眯一会儿，说“醒醒”就能叫我。'
    elif op == 'wake':
        pet.greet()
        return '醒啦！'
    elif op == 'wardrobe':
        pet.choose_skin()
    elif op == 'skills':
        pet.manage_skills()
    elif op == 'settings':
        pet.companion.configure()
    elif op == 'help':
        pet.chat.show_examples()
    elif op == 'close':
        pet.set_chat(False)
    else:
        raise LocalError('没有找到对应的桌宠操作。')
    return ''
