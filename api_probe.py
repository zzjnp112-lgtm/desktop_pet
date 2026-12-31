"""Probe a selected model endpoint without sending chat content."""

from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from chat_api import ChatError, Provider, connection


class ProbeError(Exception):
    """A safe, user-facing connection test failure."""


def probe(settings, provider, deepseek_key=''):
    """Check credentials and the provider's models endpoint without a prompt."""
    try:
        conn = connection(settings, provider, deepseek_key or None)
        url = conn.base.rstrip('/') + '/models'
        request = Request(url, headers={
            'Authorization': 'Bearer ' + conn.key,
            'User-Agent': 'xiaomao-pet-connection-test',
        })
        with urlopen(request, timeout=10) as response:
            status = response.status
            response.read(256)
        if 200 <= status < 300:
            return f'{provider.label} 连接正常 · {conn.model}'
        raise ProbeError(f'{provider.label} 返回 HTTP {status}。')
    except ProbeError:
        raise
    except HTTPError as error:
        if error.code in (401, 403):
            raise ProbeError('密钥或权限无效。') from None
        if error.code == 429:
            raise ProbeError('请求过于频繁，请稍后再试。') from None
        raise ProbeError(f'模型服务返回 HTTP {error.code}。') from None
    except (URLError, TimeoutError, OSError, ChatError):
        raise ProbeError('无法连接模型服务，请检查网络、地址和密钥。') from None
