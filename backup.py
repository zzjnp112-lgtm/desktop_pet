"""Create and restore a portable, credential-free Xiaomao settings backup."""

from datetime import datetime, timezone
import json
from pathlib import Path, PurePosixPath
import tempfile
import zipfile

from user_store import LocalError, read_bytes

FORMAT = 1
MAX_BACKUP_BYTES = 8 * 1024 * 1024
MAX_ENTRY_BYTES = 512 * 1024
ALLOWED_ROOTS = frozenset(('desktop.ini', 'chat.json', 'memories.json'))


def _safe_chat(data):
    """Remove credential-like and machine-specific fields before archiving chat.json."""
    if not isinstance(data, dict):
        return {}
    result = {}
    for key, value in data.items():
        if not isinstance(key, str) or key.casefold() in {
                'key', 'api_key', 'apikey', 'token', 'password', 'secret'}:
            continue
        if key == 'skill_dir':
            continue
        result[key] = value
    return result


def _files(prefs):
    root = Path(prefs.fileName()).parent
    yield root / 'desktop.ini', 'desktop.ini'
    yield root / 'memories.json', 'memories.json'
    yield root / 'chat.json', 'chat.json'
    skills = root / 'imported-skills'
    if skills.is_dir() and not skills.is_symlink():
        for path in sorted(skills.glob('*.json')):
            if path.is_file() and not path.is_symlink():
                yield path, 'imported-skills/' + path.name


def export_backup(prefs, destination):
    """Write a complete backup without credentials or original Skill paths."""
    target = Path(destination)
    target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=target.parent, prefix='.xiaomao-backup-',
                                         suffix='.part', delete=False) as stream:
            temporary = Path(stream.name)
        with zipfile.ZipFile(temporary, 'w', zipfile.ZIP_DEFLATED) as archive:
            archive.writestr('backup.json', json.dumps({
                'format': FORMAT,
                'created': datetime.now(timezone.utc).isoformat(timespec='seconds'),
                'application': 'xiaomao-pet',
            }, ensure_ascii=False) + '\n')
            for path, name in _files(prefs):
                if not path.exists():
                    continue
                if name == 'chat.json':
                    try:
                        value = json.loads(read_bytes(path, MAX_ENTRY_BYTES))
                    except (OSError, ValueError, TypeError):
                        continue
                    archive.writestr(name, json.dumps(_safe_chat(value), ensure_ascii=False) + '\n')
                else:
                    data = read_bytes(path, MAX_ENTRY_BYTES)
                    archive.writestr(name, data)
            if temporary.stat().st_size > MAX_BACKUP_BYTES:
                raise LocalError('备份文件过大，已停止导出。')
        temporary.replace(target)
    except (OSError, ValueError, TypeError, zipfile.BadZipFile):
        if temporary is not None:
            temporary.unlink(missing_ok=True)
        raise LocalError('无法导出备份，请检查配置目录和目标文件权限。') from None
    return target


def _entry_name(name):
    path = PurePosixPath(name)
    if (path.is_absolute() or '..' in path.parts or '\\' in name or
            path.name.startswith('.') or (path.parts and path.parts[0] == 'imported-skills'
                                           and len(path.parts) != 2)):
        raise LocalError('备份包含不安全的文件路径。')
    if name not in ALLOWED_ROOTS and not (len(path.parts) == 2 and
                                         path.parts[0] == 'imported-skills' and
                                         path.suffix == '.json'):
        raise LocalError('备份包含不支持的文件。')
    return path


def import_backup(prefs, source):
    """Restore allowed user data atomically and return the number of files restored."""
    root = Path(prefs.fileName()).parent
    source = Path(source)
    try:
        with zipfile.ZipFile(source) as archive:
            manifest = archive.read('backup.json') if 'backup.json' in archive.namelist() else b''
            try:
                metadata = json.loads(manifest)
            except (UnicodeDecodeError, ValueError, TypeError):
                raise LocalError('备份缺少有效的小铆文件标识。') from None
            if metadata.get('application') != 'xiaomao-pet' or metadata.get('format') != FORMAT:
                raise LocalError('备份版本不受支持。')
            entries = {}
            total = 0
            for item in archive.infolist():
                if item.is_dir() or item.filename == 'backup.json':
                    continue
                name = str(_entry_name(item.filename))
                if name in entries or item.file_size > MAX_ENTRY_BYTES:
                    raise LocalError('备份文件重复或超出大小限制。')
                total += item.file_size
                if total > MAX_BACKUP_BYTES:
                    raise LocalError('备份文件过大，已停止导入。')
                entries[name] = item
            if not entries:
                raise LocalError('备份中没有可恢复的用户数据。')
            staging = Path(tempfile.mkdtemp(prefix='.xiaomao-restore-', dir=root))
            try:
                for name, item in entries.items():
                    target = staging / name
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(archive.read(item))
                for name in entries:
                    target = root / name
                    target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                    (staging / name).replace(target)
            finally:
                for path in sorted(staging.rglob('*'), reverse=True):
                    if path.is_file():
                        path.unlink(missing_ok=True)
                    elif path.is_dir():
                        path.rmdir()
                staging.rmdir()
            return len(entries)
    except LocalError:
        raise
    except (OSError, ValueError, zipfile.BadZipFile, KeyError):
        raise LocalError('备份文件无法读取，请选择小铆导出的有效备份。') from None
