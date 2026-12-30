"""User-owned, bounded data files kept beside the pet's preferences."""

import json
import os
from pathlib import Path
import stat
import tempfile


class LocalError(Exception):
    """A recoverable error that does not contain prompts, credentials or paths."""


def read_bytes(path, limit):
    """Read a bounded regular file with platform-appropriate open flags."""
    path = Path(path)
    if path.is_symlink():
        raise ValueError('symbolic links are not supported')
    flags = os.O_RDONLY | getattr(os, 'O_BINARY', 0)
    # These flags are Unix-only. Windows has no FIFO behavior to disable and
    # Path.is_symlink() above handles the final path component there.
    for name in ('O_NONBLOCK', 'O_NOFOLLOW'):
        flags |= getattr(os, name, 0)
    with os.fdopen(os.open(path, flags), 'rb') as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_size > limit:
            raise ValueError('invalid local file')
        data = stream.read(limit + 1)
    if len(data) > limit:
        raise ValueError('oversized file')
    return data


def write_json(path: Path, value):
    """Publish only a complete private file, even if a write fails midway."""
    temp = None
    try:
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile('w', encoding='utf-8', dir=path.parent,
                                         prefix='.xiaomao-', delete=False) as stream:
            temp = Path(stream.name)
            json.dump(value, stream, ensure_ascii=False, separators=(',', ':'))
            stream.write('\n')
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, path)
    except (OSError, ValueError, TypeError):
        if temp is not None:
            try:
                temp.unlink()
            except OSError:
                # The private temporary file may have disappeared during cleanup.
                pass
        raise LocalError('本机保存失败，请检查配置目录的权限和剩余磁盘空间。') from None
