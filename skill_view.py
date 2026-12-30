"""Review, activate and remove local dialogue roles without changing the API profile."""

from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QComboBox, QDialog, QFileDialog, QHBoxLayout, QLabel, QLineEdit,
                               QPlainTextEdit, QPushButton, QVBoxLayout)

from care_view import STYLE
from chat_api import ChatError, Role, chat_profile, load_skill, skill_version
from skill_imports import MAX_NAME, review
from user_store import LocalError

FORM = STYLE + """
QLineEdit, QPlainTextEdit, QComboBox, QDateTimeEdit, QListWidget {
    background: #fffefa; border: 1px solid #9eafac; border-radius: 6px; padding: 5px; }
QLineEdit:focus, QComboBox:focus, QDateTimeEdit:focus, QPlainTextEdit:focus, QListWidget:focus {
    border: 1px solid #12786e; }
QLabel#warning { color: #a33628; font-size: 13px; }
QPushButton#remove { color: #94362c; }
QComboBox QAbstractItemView { background: #fffefa; selection-background-color: #24756d; }
QListWidget::item { padding: 5px; border-radius: 4px; }
QListWidget::item:selected { background: #cfefe6; color: #154c49; }
"""


def drop_path(event):
    urls = event.mimeData().urls()
    if len(urls) == 1 and urls[0].isLocalFile():
        return Path(urls[0].toLocalFile())
    return None


class SkillDialog(QDialog):
    def __init__(self, pet):
        super().__init__(pet, Qt.Tool | Qt.WindowTitleHint | Qt.WindowCloseButtonHint)
        self.pet = pet
        self.library = pet.skills
        self.pending = None
        self.confirm = False
        self.directory = None
        self.setWindowTitle('小铆 · Skill 管理')
        self.setStyleSheet(FORM)
        self.setAcceptDrops(True)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 15)
        layout.setSpacing(8)
        header = QHBoxLayout()
        header.addWidget(QLabel('对话角色', objectName='name'), 1)
        self.file = QPushButton('导入文件…')
        self.file.clicked.connect(self.pick_file)
        header.addWidget(self.file)
        self.folder = QPushButton('导入文件夹…')
        self.folder.clicked.connect(self.pick_folder)
        header.addWidget(self.folder)
        layout.addLayout(header)
        hint = QLabel('可拖入 .md、.txt、.skill、.zip 或含 SKILL.md 的文件夹。', objectName='hint')
        hint.setWordWrap(True)
        layout.addWidget(hint)
        self.choices = QComboBox()
        self.choices.setAccessibleName('选择对话角色')
        self.choices.setMinimumContentsLength(10)
        self.choices.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        layout.addWidget(self.choices)
        self.name = QLineEdit()
        self.name.setAccessibleName('导入名称')
        self.name.setMaxLength(MAX_NAME)
        self.name.setPlaceholderText('给新角色起个名字')
        layout.addWidget(self.name)
        self.info = QLabel(objectName='hint')
        self.info.setTextFormat(Qt.PlainText)
        layout.addWidget(self.info)
        self.preview = QPlainTextEdit()
        self.preview.setAcceptDrops(False)
        self.preview.setReadOnly(True)
        self.preview.setAccessibleName('将要使用的角色原文')
        self.preview.setMinimumHeight(66)
        layout.addWidget(self.preview, 1)
        note = QLabel('只复制原文，不运行脚本。使用 Skill 聊天时，完整原文会交给所选 API。'
                      '切换会停止当前回复，原问题会回到对应草稿。', objectName='hint')
        note.setWordWrap(True)
        layout.addWidget(note)
        self.warning = QLabel(objectName='warning')
        self.warning.setTextFormat(Qt.PlainText)
        self.warning.setWordWrap(True)
        self.warning.hide()
        layout.addWidget(self.warning)
        row = QHBoxLayout()
        self.remove = QPushButton('移除副本', objectName='remove')
        self.remove.setAutoDefault(False)
        self.remove.clicked.connect(self.forget)
        row.addWidget(self.remove)
        row.addStretch()
        self.cancel = QPushButton('取消')
        self.cancel.clicked.connect(self.reject)
        row.addWidget(self.cancel)
        self.use = QPushButton('使用角色', objectName='go')
        self.use.clicked.connect(self.apply)
        row.addWidget(self.use)
        layout.addLayout(row)
        self.setFixedSize(min(510, pet.area.width() - 16), min(502, pet.area.height() - 46))
        self.choices.currentIndexChanged.connect(self.display)
        self.populate()

    def populate(self):
        self.choices.blockSignals(True)
        self.choices.clear()
        self.choices.addItem('原版小铆', None)
        try:
            path = Path(self.pet.prefs.fileName()).with_name('chat.json')
            self.directory = chat_profile(path, self.pet.provider)[2]
            if self.directory:
                self.choices.addItem(f'Skill {skill_version(self.directory)} · 原配置', '')
        except ChatError:
            if self.directory:
                self.choices.addItem('Skill · 原配置不可用', '')
        try:
            keys = self.library.keys()
        except LocalError as exc:
            self.warn(str(exc))
            keys = []
        if self.library.selected and self.library.selected not in keys:
            keys.append(self.library.selected)
        for key in keys:
            try:
                entry = self.library.read(key)
                label = entry.name + (' · ' + entry.version if entry.version else '')
            except LocalError:
                label = '副本不可用 · ' + key[:8]
            self.choices.addItem(label, key)
        index = self.choices.findData(self.library.selected) if self.pet.uses_skill() else 0
        self.choices.setCurrentIndex(max(0, index))
        self.choices.blockSignals(False)
        self.display()

    def display(self):
        self.pending = None
        self.warning.hide()
        self.remove.setText('移除副本')
        self.confirm = False
        self.name.hide()
        self.choices.show()
        key = self.choices.currentData()
        self.remove.setVisible(bool(key))
        self.use.setText('使用角色')
        self.use.setEnabled(True)
        self.preview.clear()
        self.info.setText('当前选择')
        if key is None:
            self.preview.setPlainText('使用原版小铆的对话风格，不附带导入的 Skill。')
            return
        try:
            entry = self.library.read(key) if key else load_skill(self.directory)
            self.show_text(entry, '本地副本' if key else '原配置 · 发送时重新读取')
        except (ChatError, LocalError) as exc:
            self.use.setEnabled(False)
            self.warn(str(exc))

    def show_text(self, entry, status):
        details = [status, entry.version, f'{entry.size:,} 字节']
        self.info.setText('    ·    '.join(x for x in details if x))
        self.preview.setPlainText(entry.text)

    def pick_file(self):
        path, _ = QFileDialog.getOpenFileName(
            self, '导入角色原文或角色包', '', '对话角色 (*.md *.MD *.txt *.zip *.skill)')
        if path:
            self.stage(Path(path))

    def pick_folder(self):
        path = QFileDialog.getExistingDirectory(self, '选择含 SKILL.md 的文件夹')
        if path:
            self.stage(Path(path))

    def dragEnterEvent(self, event):
        if drop_path(event) is not None:
            event.acceptProposedAction()

    def dropEvent(self, event):
        path = drop_path(event)
        if path is not None:
            event.acceptProposedAction()
            self.stage(path)

    def stage(self, path):
        self.display()
        try:
            self.pending = review(path)
        except LocalError as exc:
            self.use.setEnabled(False)
            self.warn(str(exc))
            return
        self.choices.hide()
        self.remove.hide()
        self.name.setText(self.pending.name)
        self.name.show()
        self.show_text(self.pending, '待导入 · 请核对原文')
        self.use.setText('导入并使用')
        self.use.setEnabled(True)

    def warn(self, message):
        self.warning.setText(message)
        self.warning.show()

    def apply(self):
        key = self.choices.currentData()
        try:
            if self.pending:
                self.library.add(replace(self.pending, name=self.name.text()))
                key = self.pending.key
            elif key:
                self.library.read(key)
            elif key is not None:
                load_skill(self.directory)
        except (LocalError, ChatError) as exc:
            self.warn(str(exc))
            return
        if key is None:
            self.pet.choose_role(Role.XIAOMAO)
        else:
            self.pet.choose_role(Role.SKILL, key)
        self.accept()

    def forget(self):
        key = self.choices.currentData()
        if not key:
            return
        if not self.confirm:
            self.confirm = True
            self.warn('再次点击将删除本地副本和该角色的聊天与草稿。源文件和记忆本不受影响。')
            self.remove.setText('确认移除')
            return
        try:
            self.library.remove(key)
        except LocalError as exc:
            self.warn(str(exc))
            return
        if self.library.selected == key:
            self.pet.choose_role(Role.XIAOMAO, '')
        if self.pet.chat is not None:
            self.pet.chat.remove_skill(key)
        self.accept()
