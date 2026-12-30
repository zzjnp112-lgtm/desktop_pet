"""Optional, application-specific DeepSeek credentials for the desktop."""

import os
import sys

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QCheckBox, QDialog, QHBoxLayout, QLabel, QLineEdit,
                               QPushButton, QVBoxLayout)

from care_view import STYLE
from chat_api import ChatError, DEEPSEEK_API, DEEPSEEK_MODEL

KEYRING_LABEL = 'Windows 凭据管理器' if sys.platform == 'win32' else '系统密钥环'


def _keyring(action, key=''):
    """Access just this app's Secret Service entry, never prompt to unlock a collection."""
    if sys.platform == 'win32':
        try:
            import keyring
            service = 'xiaomao-pet'
            username = 'deepseek-api'
            if action == 'store':
                keyring.set_password(service, username, key)
                return
            if action == 'read':
                return keyring.get_password(service, username) or ''
            if action == 'remove':
                keyring.delete_password(service, username)
                return
        except Exception:
            raise ChatError('Windows 凭据管理器不可用，请只在本次运行使用。') from None
    if not os.environ.get('DBUS_SESSION_BUS_ADDRESS'):
        raise ChatError('当前没有桌面密钥环。可取消勾选，只在本次运行使用。')
    try:
        import secretstorage
    except ImportError:
        raise ChatError('未安装 SecretStorage。可取消勾选，只在本次运行使用。') from None
    attributes = {'application': 'xiaomao-pet', 'endpoint': DEEPSEEK_API}
    try:
        bus = secretstorage.dbus_init()
        collection = secretstorage.Collection(bus, '/org/freedesktop/secrets/aliases/default')
        if collection.is_locked():
            raise ChatError('请先解锁系统密钥环，或只在本次运行使用。')
        if action == 'store':
            collection.create_item('小铆 · DeepSeek API', attributes, key.encode('ascii'),
                                   replace=True)
            return
        for item in collection.search_items(attributes):
            if action == 'read':
                return item.get_secret().decode('ascii')
            if action == 'remove':
                item.delete()
    except ChatError:
        raise
    except Exception:
        # SecretStorage backends can also raise D-Bus errors containing private fields.
        raise ChatError('系统密钥环不可用，请检查密钥环或仅在本次运行使用。') from None


class DeepSeekKey:
    """The settings file stores only the user's keyring preference."""

    def __init__(self, prefs):
        self.prefs = prefs
        self.session = ''

    @property
    def saved(self):
        return self.prefs.value('deepseekKeySaved', False, type=bool)

    @property
    def source(self):
        if self.session:
            return '本次运行'
        if self.saved:
            return 'Windows 凭据管理器' if sys.platform == 'win32' else '系统密钥环'
        if os.environ.get('DEEPSEEK_API_KEY'):
            return '环境变量'
        return ''

    def resolve(self):
        if self.session:
            return self.session
        if self.saved:
            key = _keyring('read')
            if not key:
                raise ChatError('密钥环中没有小铆的 DeepSeek 密钥，请重新设置。')
            return key
        return os.environ.get('DEEPSEEK_API_KEY', '')

    def store(self, value, remember):
        value = value.strip()
        if not value or not value.isascii() or not value.isprintable() or ' ' in value:
            raise ChatError('密钥不能包含空格、换行或非英文字符。')
        if remember:
            _keyring('store', value)
            self.prefs.setValue('deepseekKeySaved', True)
            self.prefs.sync()
            self.session = ''
        else:
            self.session = value

    def forget(self):
        if self.saved:
            _keyring('remove')
            self.prefs.remove('deepseekKeySaved')
            self.prefs.sync()
        self.session = ''


class KeyDialog(QDialog):
    """Never display an existing key, preload one into the editor, or send a test request."""

    def __init__(self, parent, key):
        super().__init__(parent, Qt.Tool | Qt.WindowTitleHint | Qt.WindowCloseButtonHint)
        self.key = key
        self.setWindowTitle('小铆 · DeepSeek 密钥')
        self.setStyleSheet(STYLE + """
            QLineEdit { background: white; border: 1px solid #81969f; padding: 7px;
                        border-radius: 6px; }
            QLineEdit:focus { border: 2px solid #168278; }
            QLabel#warning { color: #a3372d; font-size: 13px; }
        """)
        self.setFixedWidth(386)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 17)
        layout.setSpacing(10)
        layout.addWidget(QLabel('DeepSeek  ·  ' + DEEPSEEK_MODEL, objectName='name'))
        layout.addWidget(QLabel('仅用于 ' + DEEPSEEK_API + '，不影响 Codex。', objectName='hint'))
        source = key.source
        label = f'当前密钥来自{source}' if source else '还没有设置 DeepSeek 密钥'
        layout.addWidget(QLabel(label))
        self.editor = QLineEdit()
        self.editor.setPlaceholderText('输入新的 DeepSeek API 密钥' if source else '粘贴 DeepSeek API 密钥')
        self.editor.setAccessibleName('DeepSeek API 密钥')
        self.editor.setEchoMode(QLineEdit.Password)
        self.editor.setMaxLength(1024)
        self.editor.setInputMethodHints(Qt.ImhHiddenText | Qt.ImhNoPredictiveText)
        layout.addWidget(self.editor)
        self.remember = QCheckBox('保存到' + KEYRING_LABEL)
        self.remember.setChecked(key.saved)
        layout.addWidget(self.remember)
        note = QLabel('不勾选时仅本次使用，已有的密钥环记录保持不变。\n保存不会发送消息。选用 Skill 聊天时会附带完整角色原文。', objectName='hint')
        note.setWordWrap(True)
        layout.addWidget(note)
        self.warning = QLabel(objectName='warning')
        self.warning.setWordWrap(True)
        self.warning.hide()
        layout.addWidget(self.warning)
        row = QHBoxLayout()
        self.remove = QPushButton('忘记密钥')
        self.confirm_removal = False
        self.remove.setAutoDefault(False)
        self.remove.setVisible(bool(key.session or key.saved))
        self.remove.setToolTip('移除小铆的本次密钥和系统密钥环记录，环境变量不受影响')
        self.remove.clicked.connect(self.forget)
        row.addWidget(self.remove)
        row.addStretch()
        cancel = QPushButton('取消')
        cancel.clicked.connect(self.reject)
        row.addWidget(cancel)
        self.save = QPushButton('保存', objectName='go')
        self.save.setDefault(True)
        self.save.setEnabled(False)
        self.save.clicked.connect(self.apply)
        self.editor.textChanged.connect(lambda text: self.save.setEnabled(bool(text.strip())))
        row.addWidget(self.save)
        layout.addLayout(row)
        self.editor.setFocus()

    def apply(self):
        try:
            self.key.store(self.editor.text(), self.remember.isChecked())
        except ChatError as exc:
            self.warn(str(exc))
            return
        self.accept()

    def forget(self):
        if not self.confirm_removal:
            self.confirm_removal = True
            self.warn('再次点击确认，移除本次密钥和小铆自己的密钥环记录。环境变量不受影响。')
            self.remove.setText('确认移除')
            return
        try:
            self.key.forget()
        except ChatError as exc:
            self.warn(str(exc))
            return
        self.accept()

    def warn(self, message):
        self.warning.setText(message)
        self.warning.show()
        self.adjustSize()

    def done(self, result):
        self.editor.setText('')
        super().done(result)
