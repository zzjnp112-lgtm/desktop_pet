"""Import just a reviewed text entrypoint. No package files are extracted or executed."""

from dataclasses import dataclass, field
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path, PurePosixPath
import re
import stat
import unicodedata
import zipfile
import zlib

from chat_api import MAX_SKILL_BYTES
from user_store import LocalError, read_bytes, write_json

MAX_PACKAGE = 16 * 1024 * 1024
MAX_SKILLS = 24
MAX_META = 64 * 1024
MAX_NAME = 32
KEY = re.compile('[a-f0-9]{64}')


def clean_name(value):
    text = value.strip()
    if (not text or len(text) > MAX_NAME or
            any(unicodedata.category(c).startswith('C') for c in text)):
        raise LocalError(f'请填写 1 至 {MAX_NAME} 个可见字符作为名称。')
    return text


@dataclass(frozen=True)
class Imported:
    name: str
    text: str = field(repr=False)
    version: str = ''

    @property
    def key(self):
        return sha256(self.text.encode('utf-8')).hexdigest()

    @property
    def size(self):
        return len(self.text.encode('utf-8'))


def _metadata(load):
    manifest = load('manifest.json')
    if manifest is not None and json.loads(manifest)['entrypoints']['default'] != 'SKILL.md':
        raise LocalError('只支持以 SKILL.md 为入口的角色包。')
    raw = load('meta.json')
    if raw is None:
        return '', ''
    meta = json.loads(raw)
    name, version = meta.get('name', ''), meta.get('version', '')
    if not isinstance(name, str) or not isinstance(version, str):
        raise LocalError('角色包的名称或版本格式有误。')
    return name, version if re.fullmatch(r'v[0-9]{1,6}', version) else ''


def _archive(path):
    data = read_bytes(path, MAX_PACKAGE)
    with zipfile.ZipFile(BytesIO(data)) as archive:
        if len(archive.infolist()) > 2048:
            raise LocalError('压缩包里的文件太多，请直接选择 SKILL.md。')
        members = {}
        for item in archive.infolist():
            name = PurePosixPath(item.filename)
            if (name.is_absolute() or '..' in name.parts or '\\' in item.filename or
                    re.match('^[a-zA-Z]:', item.filename) or
                    stat.S_ISLNK(item.external_attr >> 16) or item.flag_bits & 1):
                raise LocalError('无法导入含外部路径、链接或加密文件的压缩包。')
            if not item.is_dir() and '__MACOSX' not in name.parts:
                if name in members:
                    raise LocalError('压缩包中存在重复路径。')
                members[name] = item
        entries = [p for p in members if p.name == 'SKILL.md']
        if len(entries) != 1:
            raise LocalError('压缩包需要且只能包含一个 SKILL.md。也可以单独选择文件。')
        entry = entries[0]

        def load(name):
            info = members.get(entry.with_name(name))
            if info is None:
                return None
            limit = MAX_SKILL_BYTES if name == 'SKILL.md' else MAX_META
            if info.file_size > limit:
                raise LocalError('入口或清单过大。SKILL.md 最多 256 KiB。')
            with archive.open(info) as source:
                return source.read(limit + 1)

        return load('SKILL.md'), _metadata(load)


def _validate(text):
    if not isinstance(text, str) or not text.strip('\ufeff \t\r\n') or '\x00' in text:
        raise LocalError('请选择非空的 UTF-8 纯文本角色文件。')
    if len(text.encode('utf-8')) > MAX_SKILL_BYTES:
        raise LocalError('角色原文最多 256 KiB。')


def review(path):
    """Return a snapshot for preview. Saving must not reopen an untrusted source."""
    path = Path(path)
    try:
        if path.is_symlink():
            raise LocalError('请选择角色原文件，不支持符号链接。')
        if path.is_dir():
            path = path / 'SKILL.md'
        if path.suffix.lower() in ('.zip', '.skill'):
            raw, (name, version) = _archive(path)
        elif path.suffix.lower() in ('.md', '.txt'):
            try:
                raw = read_bytes(path, MAX_SKILL_BYTES)
            except ValueError:
                raise LocalError('请选择不超过 256 KiB 的普通文本文件。') from None
            name, version = '', ''
            if path.name == 'SKILL.md':
                def load(filename):
                    try:
                        return read_bytes(path.with_name(filename), MAX_META)
                    except FileNotFoundError:
                        return None
                name, version = _metadata(load)
        else:
            raise LocalError('请选择 .md、.txt、.zip、.skill 文件或含 SKILL.md 的文件夹。')
        text = raw.decode('utf-8')
        _validate(text)
        if not name:
            header = text.lstrip('\ufeff')[:2048]
            found = re.search(r'^(?:name:[ \t]*|# +)([^\r\n]+)', header, re.MULTILINE)
            name = found.group(1).strip(' "\'') if found else ''
        fallback = path.parent.name if path.name == 'SKILL.md' else path.stem
        short = ''.join(c for c in (name or fallback) if c.isprintable()).strip()[:MAX_NAME]
        return Imported(short or '我的角色', text, version)
    except UnicodeError:
        raise LocalError('文件编码有误，请另存为 UTF-8 后再导入。') from None
    except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError,
            zipfile.BadZipFile, NotImplementedError, RuntimeError, zlib.error, EOFError):
        raise LocalError('读不到有效的角色入口，请检查文件、清单和压缩包。') from None


class SkillLibrary:
    """The empty selection refers to the pre-existing role in chat.json, if configured."""

    def __init__(self, prefs):
        self.root = Path(prefs.fileName()).parent / 'imported-skills'
        self.prefs = prefs
        saved = prefs.value('selectedSkill', '')
        self.selected = saved if isinstance(saved, str) and KEY.fullmatch(saved) else ''

    def select(self, key):
        self.selected = key
        if key:
            self.prefs.setValue('selectedSkill', key)
        else:
            self.prefs.remove('selectedSkill')
        self.prefs.sync()

    def _path(self, key):
        if not KEY.fullmatch(key) or self.root.is_symlink():
            raise LocalError('本地角色目录或标识无效，请重新选择。')
        return self.root / (key + '.json')

    def keys(self):
        if self.root.is_symlink():
            raise LocalError('本地角色目录不能使用链接。')
        try:
            return sorted(p.stem for p in self.root.glob('*.json') if KEY.fullmatch(p.stem))
        except OSError:
            raise LocalError('无法读取本地角色目录。') from None

    def read(self, key):
        try:
            row = json.loads(read_bytes(self._path(key), MAX_SKILL_BYTES * 6 + 1024))
            imported = Imported(clean_name(row['name']), row['text'], row['version'])
            _validate(imported.text)
            if not isinstance(imported.version, str) or not re.fullmatch(r'(?:v[0-9]{1,6})?', imported.version):
                raise ValueError
            if imported.key != key:
                raise ValueError
            return imported
        except (OSError, ValueError, TypeError, AttributeError, KeyError, RecursionError, LocalError):
            raise LocalError('已导入的角色缺失或受损，请在 Skill 管理中移除并重新导入。') from None

    def add(self, imported):
        _validate(imported.text)
        name = clean_name(imported.name)
        path = self._path(imported.key)
        keys = self.keys()
        if imported.key in keys:
            raise LocalError('原文相同的 Skill 已经存在，请直接选择，或先移除旧副本。')
        if len(keys) >= MAX_SKILLS:
            raise LocalError(f'最多可导入 {MAX_SKILLS} 个 Skill，请先移除不用的角色。')
        for key in keys:
            try:
                other = self.read(key)
            except LocalError:
                continue
            if ''.join(other.name.split()).casefold() == ''.join(name.split()).casefold():
                raise LocalError('已有同名 Skill，请修改名称。')
        write_json(path, dict(name=name, text=imported.text, version=imported.version))

    def remove(self, key):
        try:
            self._path(key).unlink()
        except FileNotFoundError:
            pass
        except OSError:
            raise LocalError('无法移除该副本，请检查目录权限。') from None
