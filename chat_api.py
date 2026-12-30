"""Text-only Responses requests. Credentials and conversation stay out of QSettings."""

from dataclasses import dataclass, field
from enum import Enum
import ipaddress
import json
import os
from pathlib import Path
import re
from typing import Optional
from urllib.parse import urlsplit

from PySide6.QtCore import QObject, QTimer, QUrl, Signal
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkProxy, QNetworkRequest

from user_store import LocalError

DEFAULT_API = 'https://api.openai.com/v1'
DEFAULT_MODEL = 'gpt-6.3-astra'
DEEPSEEK_API = 'https://api.deepseek.com'
DEEPSEEK_MODEL = 'deepseek-flash'
PERSONA = (
    '你是小铆，一只住在桌面上的像素小机器人，正在和用户聊天。'
    '说话自然、温暖、简洁，优先使用对方的语言。日常聊天回复一到三句话，'
    '需要解释时可以展开。用纯文本。你只能看到本对话发来的文字，'
    '看不到桌面，不能执行命令、操作电脑或访问文件。'
)
SKILL_CONTEXT = (
    '现在开始一对一的 AI 角色对话。直接扮演下方 Skill 指定的角色，'
    '遵循其运行规则、关系记忆和更正记录，无需用户再次点名。'
    '只输出对话正文，多条短消息用换行分隔。这里仅能文字聊天，'
    '不能看到桌面、读取其他聊天、执行命令或联系他人。'
)
MAX_INPUT = 2000
MAX_STYLE = 4096
MAX_SKILL_BYTES = 256 * 1024
MAX_RESPONSE = 1024 * 1024
TIMEOUT_MS = 60000


class ChatError(Exception):
    """A message safe to show in the conversation."""


class Provider(Enum):
    CODEX = 'codex'
    DEEPSEEK = 'deepseek'

    @property
    def label(self):
        return 'Codex' if self is Provider.CODEX else 'DeepSeek'

    @classmethod
    def load(cls, prefs):
        try:
            return cls(prefs.value('chatProvider', cls.CODEX.value))
        except ValueError:
            return cls.CODEX


class Role(Enum):
    XIAOMAO = 'xiaomao'
    SKILL = 'skill'


@dataclass(frozen=True)
class Skill:
    text: str = field(repr=False)
    version: str
    size: int


@dataclass(frozen=True)
class Connection:
    base: str
    model: str
    key: str = field(repr=False)
    skill_dir: Optional[str] = field(default=None, repr=False)


def _check_url(base, pinned):
    """Only a user-pinned Codex service may use plain HTTP on a private LAN."""
    p = urlsplit(base)
    if (not p.hostname or p.username is not None or p.password is not None or
            p.query or p.fragment or '\\' in base or any(ch.isspace() for ch in base)
            or p.port == 0):
        raise ChatError('模型地址无效，请检查聊天设置。')
    if p.scheme == 'https':
        return
    if p.scheme == 'http':
        if p.hostname in ('localhost', '127.0.0.1', '::1'):
            return
        if pinned:
            address = ipaddress.ip_address(p.hostname)
            if any(address in ipaddress.ip_network(network) for network in
                   ('10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16', 'fc00::/7')):
                return
    raise ChatError('请使用 HTTPS 模型地址。')


def _codex(base, skill_dir):
    """Use only API-key mode, and only with the same endpoint explicitly selected locally."""
    try:
        import tomllib
    except ImportError:
        try:
            import tomli as tomllib
        except ImportError:
            raise ChatError('读取 Codex 设置需要 tomli，请按 README 安装。') from None
    root = Path.home() / '.codex'
    config = tomllib.loads((root / 'config.toml').read_text(encoding='utf-8'))
    name = config.get('model_provider', 'openai')
    if name == 'openai':
        url = config.get('openai_base_url', DEFAULT_API)
    else:
        provider = config['model_providers'][name]
        if provider.get('wire_api', 'responses') != 'responses' or not provider.get('requires_openai_auth'):
            raise ChatError('当前 Codex 服务未启用 API 密钥模式的 Responses 接口。')
        url = provider['base_url']
    if url.rstrip('/') != base:
        raise ChatError('Codex 的服务地址已改变，请重新确认聊天设置。')
    auth = json.loads((root / 'auth.json').read_text(encoding='utf-8'))
    if not auth.get('OPENAI_API_KEY'):
        raise ChatError('请使用 Codex 的 API 密钥模式，或单独设置 OPENAI_API_KEY。')
    return Connection(base, config.get('model', DEFAULT_MODEL), auth['OPENAI_API_KEY'], skill_dir)


def skill_version(directory):
    """Label the inactive role without loading its private instructions."""
    if directory is None:
        raise ChatError('未配置 Skill，请选择小铆或在 chat.json 中设置 skill_dir。')
    if not isinstance(directory, str) or not Path(directory).is_absolute():
        raise ChatError('请将 chat.json 里的 skill_dir 设为 Skill 目录的绝对路径。')
    try:
        metadata = json.loads((Path(directory) / 'meta.json').read_text(encoding='utf-8'))
        version = metadata['version']
        if not isinstance(version, str) or not re.fullmatch(r'v[0-9]{1,6}', version):
            raise ChatError('请检查 Skill 的 meta.json 中的版本号。')
        return version
    except (OSError, ValueError, KeyError, TypeError, RecursionError):
        raise ChatError('无法读取 Skill 版本，请检查目录和 meta.json。') from None


def load_skill(directory):
    """Load the combined entrypoint only. Never enumerate the skill's data directory."""
    version = skill_version(directory)
    root = Path(directory)
    try:
        manifest = json.loads((root / 'manifest.json').read_text(encoding='utf-8'))
        if manifest['entrypoints']['default'] != 'SKILL.md':
            raise ChatError('当前仅支持以 SKILL.md 为默认入口的 Skill。')
        with (root / 'SKILL.md').open('rb') as file:
            raw = file.read(MAX_SKILL_BYTES + 1)
        if len(raw) > MAX_SKILL_BYTES:
            raise ChatError('SKILL.md 超过 256 KiB，已停止发送。')
        text = raw.decode('utf-8')
        if not text.strip():
            raise ChatError('SKILL.md 为空，已停止发送。')
        return Skill(text, version, len(raw))
    except (OSError, ValueError, KeyError, TypeError, RecursionError):
        raise ChatError('无法载入完整 Skill，请检查目录、清单和 SKILL.md。') from None


def chat_profile(settings, provider=Provider.CODEX):
    """Read the destination and role directory without loading credentials or prompts."""
    try:
        if provider is Provider.DEEPSEEK:
            options = json.loads(settings.read_text(encoding='utf-8')) if settings.exists() else {}
            return DEEPSEEK_API, False, options.get('skill_dir')
        if settings.exists():
            selection = json.loads(settings.read_text(encoding='utf-8'))
            base = selection['codex_base_url'].rstrip('/')
            return base, True, selection.get('skill_dir')
        return os.environ.get('OPENAI_BASE_URL', DEFAULT_API).rstrip('/'), False, None
    except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError):
        raise ChatError('无法读取 chat.json，请检查聊天设置。') from None


def connection(settings, provider=Provider.CODEX, deepseek_key=None):
    """An absent local selection uses the standard API environment, never implicit Codex auth."""
    try:
        base, pinned, skill_dir = chat_profile(settings, provider)
        _check_url(base, pinned)
        if provider is Provider.DEEPSEEK:
            key = os.environ.get('DEEPSEEK_API_KEY') if deepseek_key is None else deepseek_key
            if not key:
                raise ChatError('请先点「填写密钥」配置 DeepSeek。')
            result = Connection(base, DEEPSEEK_MODEL, key, skill_dir)
        elif pinned:
            result = _codex(base, skill_dir)
        else:
            if not os.environ.get('OPENAI_API_KEY'):
                raise ChatError('还没接入模型。请按 README 配置 OPENAI_API_KEY。')
            result = Connection(base, os.environ.get('OPENAI_MODEL', DEFAULT_MODEL),
                                os.environ['OPENAI_API_KEY'])
        if (not isinstance(result.model, str) or not result.model.strip() or
                not isinstance(result.key, str) or not result.key.isascii() or
                not result.key.isprintable() or not result.key.strip()
                or (provider is Provider.DEEPSEEK and ' ' in result.key)):
            raise ChatError('请检查模型名称和 API 密钥。')
        return result
    except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError):
        raise ChatError('读取聊天设置失败，请检查模型配置和文件权限。') from None


def styled_persona(settings):
    """Standalone style files only apply when no full role is configured."""
    try:
        with settings.with_name('skill.md').open(encoding='utf-8-sig') as file:
            style = file.read(MAX_STYLE + 1)
    except FileNotFoundError:
        return PERSONA
    except (OSError, UnicodeError):
        raise ChatError('无法读取对话风格，请检查 skill.md 的权限和 UTF-8 编码。') from None
    if len(style) > MAX_STYLE:
        raise ChatError(f'请将 skill.md 精简到 {MAX_STYLE} 字以内，只保留对话风格。')
    style = style.strip()
    if not style:
        return PERSONA
    return f'{PERSONA}\n\n保留小铆的身份和能力范围，按以下风格聊天：\n{style}'


def request_body(model, history, question, instructions=PERSONA, topic='', provider=Provider.CODEX):
    """Send completed exchanges and the new question, without tools or desktop context."""
    messages = []
    for user, assistant in history:
        if user is not None:
            messages.append({'role': 'user', 'content': user})
        messages.append({'role': 'assistant', 'content': assistant})
    if topic:
        messages.append({'role': 'assistant', 'content': topic})
    messages.append({'role': 'user', 'content': question})
    data = dict(model=model, instructions=instructions, input=messages, stream=True,
                max_output_tokens=2048)
    if provider is Provider.DEEPSEEK:
        data['reasoning'] = {'effort': 'none'}
    else:
        data['store'] = False
        if model.startswith('gpt-6'):
            data['reasoning'] = {'effort': 'low'}
    return json.dumps(data, ensure_ascii=False).encode('utf-8')


def _failure(status):
    if status == 402:
        return '账户余额不足，请检查所选服务的额度。'
    if status in (401, 403):
        return '模型拒绝了访问，请检查密钥和权限。'
    if status in (400, 404, 422):
        return '请检查模型名称和 Responses 接口地址。'
    if status == 429:
        return '请求太频繁或额度不足，稍后再试吧。'
    if status and 300 <= status < 400:
        return '模型服务地址发生跳转，已停止发送。'
    if status and status >= 500:
        return '模型服务暂时不可用，稍后再试吧。'
    return '暂时连不上模型，请检查网络后重试。'


class ResponseStream:
    """Decode UTF-8 SSE across arbitrary byte boundaries. Only completed replies enter history."""

    def __init__(self):
        self.buffer = b''
        self.lines = []
        self.text = ''
        self.complete = False
        self.received = 0

    def feed(self, chunk, final=False):
        self.received += len(chunk)
        if self.received > MAX_RESPONSE:
            raise ChatError('回复过长，请试试更短的问题。')
        self.buffer += chunk
        if self.buffer.lstrip().startswith(b'{'):
            if final:
                self._finish(json.loads(self.buffer))
            return
        if final:
            self.buffer += b'\n\n'
        lines = self.buffer.split(b'\n')
        self.buffer = lines.pop()
        for line in lines:
            line = line.rstrip(b'\r')
            if line.startswith(b'data:'):
                self.lines.append(line[5:].lstrip())
            elif not line and self.lines:
                data = b'\n'.join(self.lines)
                self.lines.clear()
                if data != b'[DONE]':
                    self._event(json.loads(data))
                    if self.complete:
                        return

    def _event(self, event):
        kind = event.get('type')
        if kind in ('response.output_text.delta', 'response.refusal.delta'):
            self.text += event['delta']
        elif kind == 'response.completed':
            self._finish(event['response'])
        elif kind in ('error', 'response.failed', 'response.incomplete'):
            raise ChatError('回复中断了，可以重新发送。')

    def _finish(self, data):
        if data.get('status') != 'completed':
            raise ChatError('没有收到完整回复，请重试。')
        parts = [part for item in data.get('output', []) if item.get('type') == 'message'
                 for part in item.get('content', [])]
        full = '\n'.join(part.get('text') or part.get('refusal', '') for part in parts)
        self.text = (full or self.text).strip()
        if not self.text:
            raise ChatError('没有收到文字回复，请重试。')
        self.complete = True


class ChatClient(QObject):
    """One cancellable, asynchronous request. Old reply signals cannot affect a new request."""

    partial = Signal(str)
    answered = Signal(str)
    failed = Signal(str)
    requested = Signal(bool, str, int)

    def __init__(self, settings, parent=None, *, provider=Provider.CODEX, deepseek_key=None,
                 skills=None, notebook=None):
        super().__init__(parent)
        self.settings = settings
        self.provider = provider
        self.deepseek_key = deepseek_key
        self.skills = skills
        self.notebook = notebook
        self.network = QNetworkAccessManager(self)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(lambda: self._fail('等得有点久，请稍后再试。'))
        self.reply = None
        self.stream = None
        self.targets = {}

    def send(self, history, question, role=Role.XIAOMAO, *, topic=''):
        if self.reply is not None:
            return
        try:
            if self.provider is Provider.DEEPSEEK:
                key = self.deepseek_key.resolve() if self.deepseek_key else None
                api = connection(self.settings, self.provider, key)
            else:
                api = connection(self.settings)
            key = self.skills.selected if self.skills and role is Role.SKILL else ''
            skill = None
            if role is Role.SKILL:
                skill = self.skills.read(key) if key else load_skill(api.skill_dir)
            if skill is not None:
                instructions = f'{SKILL_CONTEXT}\n\n{skill.text}'
            elif api.skill_dir is not None:
                instructions = PERSONA
            else:
                instructions = styled_persona(self.settings)
            if self.notebook is not None:
                instructions += self.notebook.instructions(self.provider)
        except (ChatError, LocalError) as exc:
            self.failed.emit(str(exc))
            return
        target = (api.base, api.skill_dir if role is Role.SKILL and not key else None)
        channel = (self.provider, role, key)
        if history and self.targets.get(channel) != target:
            self.failed.emit('模型服务或角色目录已切换，请先清空当前对话。')
            return
        self.targets[channel] = target
        req = QNetworkRequest(QUrl(api.base + '/responses'))
        req.setAttribute(QNetworkRequest.RedirectPolicyAttribute, QNetworkRequest.ManualRedirectPolicy)
        req.setAttribute(QNetworkRequest.CookieLoadControlAttribute, QNetworkRequest.Manual)
        req.setAttribute(QNetworkRequest.CookieSaveControlAttribute, QNetworkRequest.Manual)
        req.setRawHeader(b'Content-Type', b'application/json')
        req.setRawHeader(b'Accept', b'text/event-stream')
        req.setRawHeader(b'Authorization', b'Bearer ' + api.key.encode('ascii'))
        proxy = QNetworkProxy.NoProxy if api.base.startswith('http://') else QNetworkProxy.DefaultProxy
        self.network.setProxy(QNetworkProxy(proxy))
        self.stream = ResponseStream()
        body = request_body(api.model, history, question, instructions, topic, self.provider)
        reply = self.network.post(req, body)
        self.reply = reply
        reply.readyRead.connect(self._read)
        reply.finished.connect(self._read)
        self.timer.start(TIMEOUT_MS)
        label = (skill.version or '本地') if skill else ''
        self.requested.emit(api.base.lower().startswith('http://'), label, skill.size if skill else 0)

    def _read(self):
        reply = self.sender()
        if reply is not self.reply:
            return
        status = reply.attribute(QNetworkRequest.HttpStatusCodeAttribute)
        if status != 200:
            # Qt may already be reporting a protocol error during readyRead.
            if reply.isFinished():
                self._fail(_failure(status))
            else:
                reply.readAll()
            return
        final = reply.isFinished()
        previous = self.stream.text
        try:
            self.stream.feed(bytes(reply.readAll()), final)
        except ChatError as exc:
            self._fail(str(exc))
            return
        except (ValueError, TypeError, AttributeError, KeyError, RecursionError):
            self._fail('没有读懂模型的回复，请检查接口设置。')
            return
        if self.stream.complete:
            text = self.stream.text
            self.cancel()
            self.answered.emit(text)
        elif final:
            self._fail('连接中断，未收到完整回复。')
        elif self.stream.text != previous:
            self.partial.emit(self.stream.text)

    def _fail(self, message):
        self.cancel()
        self.failed.emit(message)

    def cancel(self):
        self.timer.stop()
        reply, self.reply, self.stream = self.reply, None, None
        if reply is not None:
            if reply.isRunning():
                reply.abort()
            reply.deleteLater()
