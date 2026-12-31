"""A compact settings hub for the desktop pet's frequently used options."""

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QFormLayout, QGroupBox,
                               QHBoxLayout, QLabel, QPushButton, QVBoxLayout)

from care_view import STYLE
from chat_api import Provider
from version import APP_VERSION


class SettingsDialog(QDialog):
    """Expose common pet preferences and links to the existing management dialogs."""

    request = Signal(str)

    def __init__(self, pet):
        super().__init__(pet, Qt.Tool | Qt.WindowTitleHint | Qt.WindowCloseButtonHint)
        self.pet = pet
        self.setWindowTitle('小铆 · 设置中心')
        self.setStyleSheet(STYLE)
        self.setMinimumWidth(430)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 15, 16, 15)
        layout.setSpacing(10)
        heading = QLabel('把常用选项放在一起，修改会立即生效。', objectName='hint')
        heading.setWordWrap(True)
        layout.addWidget(heading)
        self.version_label = QLabel(f'Windows 版本 {APP_VERSION}', objectName='hint')
        layout.addWidget(self.version_label)

        basic = QGroupBox('基础行为')
        basic_form = QFormLayout(basic)
        basic_form.setContentsMargins(12, 10, 12, 10)
        basic_form.setVerticalSpacing(8)
        self.chat = QCheckBox('显示对话框')
        self.chat.setChecked(pet.chat_enabled)
        self.chat.toggled.connect(pet.set_chat)
        basic_form.addRow(self.chat)
        self.walk = QCheckBox('自由散步')
        self.walk.setChecked(pet.auto_walk)
        self.walk.toggled.connect(pet.set_walking)
        basic_form.addRow(self.walk)
        self.bubbles = QCheckBox('互动气泡')
        self.bubbles.setChecked(pet.prefs.value('reactionBubbles', True, type=bool))
        self.bubbles.toggled.connect(pet.set_bubbles)
        basic_form.addRow(self.bubbles)
        self.reduced_motion = QCheckBox('减少动画')
        self.reduced_motion.setToolTip('放慢动画和抛接运动，减少视觉刺激。')
        self.reduced_motion.setChecked(pet.reduced_motion)
        self.reduced_motion.toggled.connect(pet.set_reduced_motion)
        basic_form.addRow(self.reduced_motion)
        self.toss_level = QComboBox()
        for value, label in (('gentle', '轻柔'), ('standard', '标准'), ('strong', '夸张')):
            self.toss_level.addItem(label, value)
        self.toss_level.setCurrentIndex(max(0, self.toss_level.findData(pet.toss_level)))
        self.toss_level.currentIndexChanged.connect(self._toss_changed)
        basic_form.addRow('抛接力度', self.toss_level)
        self.scale = QComboBox()
        for value, label in zip((2, 3, 4, 5), ('迷你', '标准', '大号', '特大')):
            self.scale.addItem(f'{label}　{value}×', value)
        self.scale.setCurrentIndex(max(0, self.scale.findData(pet.scale)))
        self.scale.currentIndexChanged.connect(self._scale_changed)
        basic_form.addRow('桌宠大小', self.scale)
        layout.addWidget(basic)

        chat = QGroupBox('聊天 API')
        chat_form = QFormLayout(chat)
        chat_form.setContentsMargins(12, 10, 12, 10)
        chat_form.setVerticalSpacing(8)
        self.provider = QComboBox()
        for provider in Provider:
            self.provider.addItem(provider.label, provider)
        self.provider.setCurrentIndex(max(0, self.provider.findData(pet.provider)))
        self.provider.currentIndexChanged.connect(self._provider_changed)
        chat_form.addRow('当前服务', self.provider)
        api_row = QHBoxLayout()
        api_row.setContentsMargins(0, 0, 0, 0)
        for label, target in (
                ('连接测试', 'test_api'), ('密钥设置…', 'edit_key'), ('Skill 管理…', 'manage_skills')):
            button = QPushButton(label)
            button.clicked.connect(lambda checked=False, name=target: self.request.emit(name))
            api_row.addWidget(button)
        chat_form.addRow(api_row)
        layout.addWidget(chat)

        management = QGroupBox('管理')
        management_row = QHBoxLayout(management)
        management_row.setContentsMargins(12, 10, 12, 10)
        for label, target in (
                ('记忆本…', 'open_notebook'), ('皮肤衣柜…', 'choose_skin'),
                ('检查更新…', 'check_updates'), ('导出备份…', 'export_backup'),
                ('导入备份…', 'import_backup')):
            button = QPushButton(label)
            button.clicked.connect(lambda checked=False, name=target: self.request.emit(name))
            management_row.addWidget(button)
        layout.addWidget(management)
        diagnostics = QPushButton('导出诊断信息…')
        diagnostics.clicked.connect(lambda: self.request.emit('export_diagnostics'))
        layout.addWidget(diagnostics)
        status = pet.prefs.value('updateStatus', '', type=str)
        status_at = pet.prefs.value('updateStatusAt', '', type=str)
        self.update_status_label = QLabel(objectName='hint')
        self.set_update_status(status or '尚未检查更新', status_at)
        layout.addWidget(self.update_status_label)

        footer = QHBoxLayout()
        footer.addStretch()
        close = QPushButton('完成', objectName='go')
        close.setDefault(True)
        close.clicked.connect(self.accept)
        footer.addWidget(close)
        layout.addLayout(footer)

    def _scale_changed(self, index):
        value = self.scale.itemData(index)
        if isinstance(value, int) and value != self.pet.scale:
            self.pet.change_size(value)

    def _provider_changed(self, index):
        provider = self.provider.itemData(index)
        if isinstance(provider, Provider) and provider is not self.pet.provider:
            self.pet.select_provider(provider)

    def _toss_changed(self, index):
        value = self.toss_level.itemData(index)
        if isinstance(value, str):
            self.pet.set_toss_level(value)

    def set_update_status(self, status, stamp=''):
        """Refresh the persisted update result shown below the management links."""
        suffix = f' · {stamp}' if stamp else ''
        self.update_status_label.setText('更新状态：' + status + suffix)
