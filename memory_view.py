"""Manage private notes, per-service sharing and optional one-time reminders."""

from dataclasses import asdict
from datetime import datetime, timedelta
import json
from pathlib import Path

from PySide6.QtCore import QDateTime, Qt
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDateTimeEdit, QDialog, QFileDialog,
                               QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem,
                               QMessageBox, QPushButton, QVBoxLayout)

from notebook import Category, MAX_TEXT
from skill_view import FORM
from user_store import LocalError


class MemoryDialog(QDialog):
    def __init__(self, pet, *, query='', category=None, key='', deleting=False, clear=False):
        super().__init__(pet, Qt.Tool | Qt.WindowTitleHint | Qt.WindowCloseButtonHint)
        self.book = pet.notebook
        if self.book.error:
            self.book.reload()
        self.setWindowTitle('小铆 · 记忆本')
        self.setStyleSheet(FORM)
        self.setFixedSize(min(568, pet.area.width() - 16), min(500, pet.area.height() - 46))
        outer = QVBoxLayout(self)
        outer.setContentsMargins(15, 14, 15, 13)
        outer.setSpacing(9)
        header = QHBoxLayout()
        header.addWidget(QLabel('小铆的记忆本', objectName='name'))
        self.count = QLabel(objectName='hint')
        header.addWidget(self.count, 1)
        self.add_button = QPushButton('＋ 新记忆')
        self.add_button.clicked.connect(self.new)
        header.addWidget(self.add_button)
        self.export_button = QPushButton('导出…')
        self.export_button.clicked.connect(self.export_memory)
        header.addWidget(self.export_button)
        outer.addLayout(header)
        self.auto = QCheckBox('自动记住普通聊天中明确说出的习惯和喜好')
        self.auto.setToolTip('开关立即生效。只在模型回复完成后记入本机，不处理模型答复。')
        self.auto.setChecked(self.book.auto)
        self.auto.toggled.connect(self.set_auto)
        outer.addWidget(self.auto)
        row = QHBoxLayout()
        self.filters = QComboBox()
        self.filters.addItem('全部')
        self.filters.addItems([c.value for c in Category])
        self.filters.setAccessibleName('筛选分类')
        if category:
            self.filters.setCurrentText(category.value)
        row.addWidget(self.filters)
        self.search = QLineEdit(query)
        self.search.setClearButtonEnabled(True)
        self.search.setPlaceholderText('搜索内容或日期')
        self.search.setAccessibleName('搜索记忆')
        row.addWidget(self.search, 1)
        self.clear_all = QPushButton('清空全部', objectName='remove')
        self.clear_all.clicked.connect(self.confirm_all)
        row.addWidget(self.clear_all)
        outer.addLayout(row)
        self.list = QListWidget()
        self.list.setAccessibleName('已保存的记忆')
        self.list.setMinimumHeight(46)
        self.list.setTextElideMode(Qt.ElideRight)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list.currentItemChanged.connect(self.select)
        outer.addWidget(self.list, 1)
        line = QHBoxLayout()
        self.category = QComboBox()
        self.category.addItems([c.value for c in Category])
        self.category.setAccessibleName('记忆分类')
        line.addWidget(self.category)
        self.editor = QLineEdit()
        self.editor.setPlaceholderText('例如，我习惯早上跑步')
        self.editor.setAccessibleName('记忆内容')
        self.editor.setMaxLength(MAX_TEXT * 2 + 1)
        line.addWidget(self.editor, 1)
        outer.addLayout(line)
        row = QHBoxLayout()
        self.remind = QCheckBox('提醒我')
        row.addWidget(self.remind)
        self.due = QDateTimeEdit()
        self.due.setDisplayFormat('yyyy-MM-dd HH:mm')
        self.due.setCalendarPopup(True)
        self.due.setAccessibleName('本机提醒时间')
        self.remind.toggled.connect(self.due.setEnabled)
        row.addWidget(self.due)
        row.addStretch()
        outer.addLayout(row)
        row = QHBoxLayout()
        row.addWidget(QLabel('聊天时附带给'))
        self.codex = QCheckBox('Codex')
        self.deepseek = QCheckBox('DeepSeek')
        row.addWidget(self.codex)
        row.addWidget(self.deepseek)
        row.addStretch()
        outer.addLayout(row)
        info = QLabel('默认只在本机保存。勾选后，该 API 的所有角色发消息时都会带上这条记忆。'
                      '删除或取消勾选不会撤回已发出的内容。', objectName='hint')
        info.setWordWrap(True)
        outer.addWidget(info)
        self.warning = QLabel(objectName='warning')
        self.warning.setWordWrap(True)
        self.warning.setTextFormat(Qt.PlainText)
        self.warning.hide()
        outer.addWidget(self.warning)
        buttons = QHBoxLayout()
        self.delete = QPushButton('删除这条', objectName='remove')
        self.delete.clicked.connect(self.confirm_delete)
        buttons.addWidget(self.delete)
        self.cancel = QPushButton('取消操作')
        self.cancel.clicked.connect(self.reset)
        buttons.addWidget(self.cancel)
        buttons.addStretch()
        self.close_button = QPushButton('关闭')
        self.close_button.clicked.connect(self.reject)
        buttons.addWidget(self.close_button)
        self.save = QPushButton('保存', objectName='go')
        self.save.clicked.connect(self.apply)
        buttons.addWidget(self.save)
        outer.addLayout(buttons)
        for button in self.findChildren(QPushButton):
            button.setAutoDefault(False)
        self.search.textChanged.connect(self.refresh)
        self.filters.currentIndexChanged.connect(self.refresh)
        self.editor.returnPressed.connect(self.save.click)
        self.refresh(focus=key)
        if clear:
            self.confirm_all()
        elif deleting and self.list.count() == 1:
            self.confirm_delete()
        elif deleting:
            self.warn('请选中要忘记的那一条。' if self.list.count() else '没有符合条件的记忆。')

    def warn(self, text):
        self.warning.setText(text)
        self.warning.show()

    def set_auto(self, enabled):
        self.book.set_auto(enabled)
        self.parentWidget().memory_changed()
        self.count.setText('自动记忆已' + ('开启' if enabled else '关闭'))

    def export_memory(self):
        """Export memory text and categories without API keys or chat history."""
        path, _ = QFileDialog.getSaveFileName(
            self, '导出记忆本', 'xiaomao-memories.json', 'JSON 文件 (*.json)')
        if not path:
            return
        try:
            value = {'format': 1, 'notes': [asdict(note) for note in self.book.notes]}
            Path(path).write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n',
                                  encoding='utf-8')
        except OSError as error:
            QMessageBox.warning(self, '导出失败', f'无法写入记忆文件。\n{error}')
            return
        QMessageBox.information(self, '导出完成', f'已导出 {len(self.book.notes)} 条记忆。')

    def reset(self):
        self.operation = ''
        self.cancel.hide()
        self.warning.hide()
        self.save.setText('保存')
        self.delete.setEnabled(bool(self.key))
        self.clear_all.setEnabled(bool(self.book.notes))
        for widget in (self.editor, self.category, self.remind, self.codex, self.deepseek):
            widget.setEnabled(True)
        self.due.setEnabled(self.remind.isChecked())

    def confirm(self, operation, warning):
        self.operation = operation
        self.save.setText('确认清空' if operation == 'clear' else '确认删除')
        self.cancel.show()
        self.warn(warning)
        for widget in (self.editor, self.category, self.remind, self.due, self.codex,
                       self.deepseek, self.delete, self.clear_all):
            widget.setEnabled(False)
        self.cancel.setFocus()

    def confirm_delete(self):
        if self.key:
            self.confirm('remove', '确认删除所选记忆？相关提醒也会取消。')

    def confirm_all(self):
        if self.book.notes:
            self.confirm('clear', f'将清空全部 {len(self.book.notes)} 条记忆和提醒，无法撤销。')

    def selected_category(self):
        return Category(self.filters.currentText()) if self.filters.currentIndex() > 0 else None

    def refresh(self, *_, focus=''):
        records = self.book.matching(self.search.text(), self.selected_category())
        self.count.setText(f'显示 {len(records)} / {len(self.book.notes)} 条')
        self.list.blockSignals(True)
        self.list.clear()
        chosen = None
        for note in records:
            label = note.category.value
            if note.due:
                label += ' · 已提醒' if note.notified else ' · 待提醒'
            item = QListWidgetItem(f'{label}　{note.describe()}')
            item.setData(Qt.UserRole, note.key)
            self.list.addItem(item)
            if note.key == focus:
                chosen = item
        self.list.blockSignals(False)
        if records:
            self.list.setCurrentItem(chosen or self.list.item(0))
        else:
            self.select(None)
        if self.book.error:
            self.warn(self.book.error)
            self.save.setEnabled(False)
            self.add_button.setEnabled(False)

    def new(self):
        self.list.setCurrentRow(-1)
        self.select(None)
        self.editor.setFocus()

    def select(self, current, previous=None):
        note = self.book.get(current.data(Qt.UserRole)) if current else None
        self.key = note.key if note else ''
        self.reset()
        self.editor.setText(note.text if note else '')
        self.editor.setCursorPosition(0)
        category = note.category if note else (self.selected_category() or Category.EVENT)
        self.category.setCurrentText(category.value)
        self.codex.setChecked(bool(note and 'codex' in note.shared))
        self.deepseek.setChecked(bool(note and 'deepseek' in note.shared))
        due = note.due if note else 0
        default = (datetime.now() + timedelta(minutes=30)).replace(second=0, microsecond=0)
        self.due.setDateTime(QDateTime.fromSecsSinceEpoch(due or int(default.timestamp())))
        self.remind.setChecked(bool(due))
        self.due.setEnabled(bool(due))

    def apply(self):
        focus = ''
        try:
            if self.operation == 'clear':
                self.book.clear()
            elif self.operation == 'remove':
                self.book.remove(self.key)
            else:
                due = self.due.dateTime().toSecsSinceEpoch() if self.remind.isChecked() else 0
                share = [api for api, button in (('codex', self.codex), ('deepseek', self.deepseek))
                         if button.isChecked()]
                category = Category(self.category.currentText())
                note = self.book.put(category, self.editor.text(), key=self.key, due=due, shared=share)
                focus = note.key
        except LocalError as exc:
            self.warn(str(exc))
            return
        self.parentWidget().memory_changed()
        self.search.clear()
        self.filters.setCurrentIndex(0)
        self.refresh(focus=focus)
        self.count.setText(('已保存' if focus else '已删除') + f'   ·   共 {len(self.book.notes)} 条')
