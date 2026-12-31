"""Create a small, redacted report for troubleshooting local desktop issues."""

from datetime import datetime
import platform
import sys

from PySide6.QtCore import QSysInfo
from PySide6.QtGui import QGuiApplication


def build_report(pet, version):
    """Return diagnostics without credentials, conversations, memories or Skill text."""
    screens = QGuiApplication.screens()
    geometries = ', '.join(
        f'{screen.availableGeometry().width()}x{screen.availableGeometry().height()}'
        for screen in screens
    ) or 'unknown'
    provider = getattr(getattr(pet, 'provider', None), 'value', 'unknown')
    status = pet.prefs.value('updateStatus', '', type=str) or '未记录'
    status_at = pet.prefs.value('updateStatusAt', '', type=str) or '未记录'
    lines = (
        '小铆诊断信息',
        f'生成时间 {datetime.now().isoformat(timespec="seconds")}',
        f'版本 {version}',
        f'系统 {platform.platform()}',
        f'Python {sys.version.split()[0]}',
        f'Qt 平台 {QGuiApplication.platformName()}',
        f'Qt 构建 {QSysInfo.productType()} {QSysInfo.productVersion()}',
        f'屏幕 {len(screens)} 个，工作区 {geometries}',
        f'聊天服务 {provider}',
        f'最近更新状态 {status}',
        f'最近更新时间 {status_at}',
        '',
        '此文件不包含密钥、聊天内容、记忆本内容或 Skill 原文。',
    )
    return '\n'.join(lines) + '\n'
