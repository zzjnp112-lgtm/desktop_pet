"""Safe release discovery and installer downloads for supported Windows builds."""

from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path
import re
import socket
import ssl
import tempfile
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from version import APP_VERSION, REPOSITORY, UPDATE_MANIFEST_URL

_VERSION = re.compile(r'^v?(\d+)\.(\d+)\.(\d+)(?:[-+].*)?$')
_MAX_MANIFEST_BYTES = 128 * 1024
_MAX_INSTALLER_BYTES = 256 * 1024 * 1024
_CHUNK_SIZE = 1024 * 1024
_MANIFEST_TIMEOUT = 20
_MANIFEST_ATTEMPTS = 3
_RELEASE_PREFIX = f'https://github.com/{REPOSITORY}/releases/download/'
_TRANSIENT_HTTP_CODES = frozenset((408, 425, 429))


class UpdateError(RuntimeError):
    """A release could not be read, validated, or downloaded."""


@dataclass(frozen=True)
class UpdateInfo:
    """Validated metadata for one newer installer release."""

    version: str
    installer_url: str
    sha256: str
    release_url: str
    notes: str


def version_key(value):
    """Return a comparable three-part version tuple."""
    match = _VERSION.fullmatch(value.strip())
    if match is None:
        raise ValueError(f'无效版本号: {value}')
    return tuple(int(part) for part in match.groups())


def normalize_version(value):
    """Normalize a release tag or version string to ``major.minor.patch``."""
    match = _VERSION.fullmatch(value.strip())
    if match is None:
        raise UpdateError('更新版本号格式不正确。')
    return '.'.join(match.groups())


def _transport_error_message(error):
    """Return an actionable message for a failed manifest connection."""
    reason = getattr(error, 'reason', error)
    if isinstance(reason, (TimeoutError, socket.timeout)):
        return '连接更新服务器超时（20 秒），请检查网络、代理和防火墙后重试。'
    if isinstance(reason, socket.gaierror):
        return '无法解析更新服务器地址，请检查 DNS、网络或代理设置后重试。'
    if isinstance(reason, ssl.SSLError):
        return '更新服务器的 TLS 连接失败，请检查系统时间、证书和代理设置后重试。'
    return '无法连接更新服务器，请检查网络、代理和防火墙后重试。'


def _read_json(url):
    request = Request(url, headers={'User-Agent': 'xiaomao-pet-update-check'})
    for attempt in range(_MANIFEST_ATTEMPTS):
        try:
            with urlopen(request, timeout=_MANIFEST_TIMEOUT) as response:
                data = response.read(_MAX_MANIFEST_BYTES + 1)
            break
        except HTTPError as error:
            retry = error.code in _TRANSIENT_HTTP_CODES or error.code >= 500
            if not retry or attempt + 1 == _MANIFEST_ATTEMPTS:
                if error.code == 429:
                    message = '更新服务器暂时繁忙，请稍后再试。'
                else:
                    message = f'更新服务器返回 HTTP {error.code}。'
                raise UpdateError(message) from error
        except (URLError, TimeoutError, OSError) as error:
            if attempt + 1 == _MANIFEST_ATTEMPTS:
                raise UpdateError(_transport_error_message(error)) from error
    if len(data) > _MAX_MANIFEST_BYTES:
        raise UpdateError('更新信息过大，已停止读取。')
    try:
        payload = json.loads(data.decode('utf-8-sig'))
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise UpdateError('更新信息无法解析。') from error
    if not isinstance(payload, dict):
        raise UpdateError('更新信息格式不正确。')
    return payload


def _release_url(value):
    if not isinstance(value, str) or not value.startswith(_RELEASE_PREFIX):
        raise UpdateError('更新下载地址不受信任。')
    return value


def check_for_update(current=APP_VERSION):
    """Return validated newer release metadata, or ``None`` when current."""
    payload = _read_json(UPDATE_MANIFEST_URL)
    try:
        version = normalize_version(payload['version'])
        current_key = version_key(normalize_version(current))
        latest_key = version_key(version)
        installer_url = _release_url(payload['installer'])
        checksum = payload['sha256']
        release_url = payload.get('release', '')
        notes = payload.get('notes', '')
    except (KeyError, TypeError, ValueError) as error:
        raise UpdateError('更新信息缺少必要字段。') from error
    if not isinstance(checksum, str) or not re.fullmatch(r'[0-9a-fA-F]{64}', checksum):
        raise UpdateError('更新校验值格式不正确。')
    if not isinstance(release_url, str) or not release_url.startswith(
            f'https://github.com/{REPOSITORY}/releases/'):
        raise UpdateError('更新说明地址不受信任。')
    if not isinstance(notes, str):
        raise UpdateError('更新说明格式不正确。')
    if latest_key <= current_key:
        return None
    return UpdateInfo(version, installer_url, checksum.lower(), release_url, notes)


def download_installer(info, directory=None):
    """Download and verify an installer, then return its temporary path."""
    if not isinstance(info, UpdateInfo):
        raise TypeError('info 必须是 UpdateInfo')
    root = Path(directory) if directory is not None else Path(tempfile.gettempdir())
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    target = root / f'xiaomao-windows-installer-{info.version}.exe'
    temporary = target.with_suffix('.download')
    request = Request(info.installer_url, headers={'User-Agent': 'xiaomao-pet-updater'})
    digest = sha256()
    total = 0
    try:
        with urlopen(request, timeout=30) as response, temporary.open('wb') as output:
            while True:
                chunk = response.read(_CHUNK_SIZE)
                if not chunk:
                    break
                total += len(chunk)
                if total > _MAX_INSTALLER_BYTES:
                    raise UpdateError('安装程序超过允许大小，已停止下载。')
                digest.update(chunk)
                output.write(chunk)
    except (UpdateError, HTTPError, URLError, TimeoutError, OSError) as error:
        temporary.unlink(missing_ok=True)
        if isinstance(error, UpdateError):
            raise
        raise UpdateError('下载安装程序失败，请稍后再试。') from error
    if digest.hexdigest() != info.sha256:
        temporary.unlink(missing_ok=True)
        raise UpdateError('安装程序校验失败，文件已删除。')
    temporary.replace(target)
    return target
