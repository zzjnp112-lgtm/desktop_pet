"""The desktop robot, its pixel masks, gestures, and low-frequency animation clock."""

import random
from datetime import date, datetime
from pathlib import Path
import sys
from time import monotonic

from PySide6.QtCore import (QElapsedTimer, QObject, QPoint, QProcess, QRect, QSize, QSettings,
                            QStandardPaths, Qt, QThread, QTimer, Signal)
from PySide6.QtGui import QActionGroup, QCursor, QKeySequence, QPainter, QShortcut
from PySide6.QtWidgets import QApplication, QFileDialog, QMenu, QMessageBox, QSystemTrayIcon, QWidget

from chat import ChatPanel
from api_probe import ProbeError, probe
from backup import export_backup as write_backup, import_backup as restore_backup
from chat_api import ChatError, Provider, Role, chat_profile
from companion import Companion
from diagnostics import build_report
from emotions import Mood, Reactions, gaze_at
from memory_view import MemoryDialog
from model_keys import DeepSeekKey, KeyDialog
from notebook import Notebook
from placement import corner, dialog_position, fit, place, work_areas
from reaction_bubble import ReactionBubble
from settings_view import SettingsDialog
from skill_imports import SkillLibrary
from skill_view import SkillDialog
from skins import ASSETS, Atlas
from toss import Flick, Flight
from updates import UpdateError, UpdateInfo, check_for_update, download_installer
from user_store import LocalError
from version import APP_VERSION
from wardrobe import Wardrobe

SCALES = (2, 3, 4, 5)


class UpdateCheckTask(QObject):
    """Run a release manifest request away from the Qt event loop."""

    checked = Signal(object)
    failed = Signal(str)

    def run(self):
        try:
            self.checked.emit(check_for_update())
        except UpdateError as error:
            self.failed.emit(str(error))


class UpdateDownloadTask(QObject):
    """Download and verify a release installer away from the Qt event loop."""

    downloaded = Signal(str)
    failed = Signal(str)

    def __init__(self, info, directory):
        super().__init__()
        self.info = info
        self.directory = directory

    def run(self):
        try:
            self.downloaded.emit(str(download_installer(self.info, self.directory)))
        except (UpdateError, OSError, ValueError) as error:
            self.failed.emit(str(error))


class ApiProbeTask(QObject):
    """Run the provider connection test outside the Qt event loop."""

    finished = Signal(bool, str)

    def __init__(self, settings, provider, key):
        super().__init__()
        self.settings, self.provider, self.key = settings, provider, key

    def run(self):
        try:
            self.finished.emit(True, probe(self.settings, self.provider, self.key))
        except ProbeError as error:
            self.finished.emit(False, str(error))


class Robot(QWidget):
    """A frameless, non-focusable pet. Gestures override autonomous actions."""

    def __init__(self, prefs: QSettings):
        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint |
                         Qt.WindowStaysOnTopHint | Qt.WindowDoesNotAcceptFocus)
        self.setWindowTitle('小铆 · 像素桌宠')
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setFocusPolicy(Qt.NoFocus)
        self.setMouseTracking(True)
        self.setCursor(Qt.OpenHandCursor)
        self.prefs = prefs
        self.provider = Provider.load(prefs)
        self.skills = SkillLibrary(prefs)
        self.notebook = Notebook(prefs)
        self.deepseek_key = DeepSeekKey(prefs)
        self.settings_dialog = None
        self.atlas = Atlas.saved(prefs)
        self.scale = prefs.value('scale', 3, type=int)
        if self.scale not in SCALES:
            self.scale = 3
        self.auto_walk = prefs.value('walk', True, type=bool)
        self.reduced_motion = prefs.value('reducedMotion', False, type=bool)
        self.toss_level = prefs.value('tossLevel', 'standard')
        if self.toss_level not in ('gentle', 'standard', 'strong'):
            self.toss_level = 'standard'
        self.chat_enabled = prefs.value('showChat', False, type=bool)
        self.chat = None
        self.api_thread = None
        self.api_task = None
        self.through = False
        self.reactions = Reactions()
        self.mood = Mood.CALM
        self.bubble = ReactionBubble(self)
        self.after_land = None
        self.look = (0, 0)
        self.eyes_clock = QTimer(self)
        self.eyes_clock.setSingleShot(True)
        self.eyes_clock.timeout.connect(self.follow_pointer)
        self.chat_toggle = QTimer(self)
        self.chat_toggle.setSingleShot(True)
        self.chat_toggle.timeout.connect(self.double_tap)
        self.double_press = False
        self.previous_press = None
        self.areas = work_areas()
        self.setFixedSize(self.side, self.side)
        saved = prefs.value('anchor')
        if not isinstance(saved, QPoint):
            saved = corner(self.areas[0], self.side)
        self.anchor, self.area = place(saved, self.side, self.areas)
        self.move(self.anchor)
        self.clip = 'idle'
        self.index = 0
        self.left = False
        self.remaining = 0
        self.forced_nap = False
        self.press = None
        self.flick = None
        self.flight = None
        self.air_time = QElapsedTimer()
        self.motion = QTimer(self)
        self.motion.setTimerType(Qt.PreciseTimer)
        self.motion.setInterval(32 if self.reduced_motion else 16)
        self.motion.timeout.connect(self.move_in_air)
        self.clock = QTimer(self)
        self.clock.setSingleShot(True)
        self.clock.timeout.connect(self.advance)
        self.layout_timer = QTimer(self)
        self.layout_timer.setSingleShot(True)
        self.layout_timer.timeout.connect(self.relocate)
        self.update_timer = QTimer(self)
        self.update_timer.setSingleShot(True)
        self.update_timer.timeout.connect(self.check_updates_background)
        self.update_thread = None
        self.update_task = None
        self.update_info = None
        self.update_manual = False
        self.update_pending = None
        self.update_installer_path = None
        self.update_backup_path = None
        app = QApplication.instance()
        for screen in app.screens():
            self.watch_screen(screen)
        app.screenAdded.connect(self.watch_screen)
        app.screenRemoved.connect(self.layout_changed)
        app.primaryScreenChanged.connect(self.layout_changed)
        self.create_controls()
        if sys.platform == 'win32':
            self.update_timer.start(30000)
        self.play('wave')

    @property
    def side(self):
        return self.atlas.size * self.scale

    def watch_screen(self, screen):
        screen.availableGeometryChanged.connect(self.layout_changed)
        screen.geometryChanged.connect(self.layout_changed)
        self.layout_changed()

    def layout_changed(self, *_):
        self.layout_timer.start(180)

    def relocate(self):
        areas = work_areas()
        if areas:
            changed = areas != self.areas
            self.areas = areas
            if changed:
                self.bubble.conceal()
                self.companion.card.conceal()
            if self.flight is not None:
                if changed:
                    self.catch()
                return
            self.anchor, self.area = place(self.anchor, self.side, areas)
            if self.press is None:
                self.move(fit(self.pos(), self.area, self.side))
                self.sync_chat()
                if self.clip == 'walk':
                    self.play('idle')

    def save(self):
        anchor = self.anchor
        if self.flight is not None:
            anchor, _ = place(self.pos(), self.side, self.areas)
        self.prefs.setValue('anchor', anchor)
        self.prefs.setValue('scale', self.scale)
        self.prefs.setValue('walk', self.auto_walk)
        self.prefs.setValue('showChat', self.chat_enabled)
        self.prefs.sync()

    def play(self, name, loops=1):
        self.clock.stop()
        if name != 'land':
            self.after_land = None
        if name != 'idle':
            self.bubble.conceal()
            self.companion.card.conceal()
        if name not in ('idle', 'walk'):
            self.reactions.reset_stroke()
        self.mood = next((m for m in Mood if m.clip == name), Mood.CALM)
        self.tray.setToolTip('小铆 · ' + self.mood.label)
        self.clip, self.index, self.remaining = name, 0, loops
        if name == 'idle':
            self.remaining = random.randint(3, 5)
        self.render_frame()

    def render_frame(self):
        self.image, region = self.atlas.sprite(self.clip, self.index, self.scale, self.left)
        self.setMask(region)
        self.follow_pointer()
        self.update()
        if (self.isVisible() and not self.menu.isVisible() and self.flight is None and
                (self.press is None or self.clip == 'lift')):
            interval = self.atlas.clips[self.clip]['ms'][self.index]
            self.clock.start(round(interval * (1.6 if self.reduced_motion else 1.0)))

    def follow_pointer(self):
        self.eyes_clock.stop()
        if (not self.isVisible() or self.through or self.menu.isVisible() or self.press is not None
                or self.clip not in ('idle', 'walk')):
            target = None
        else:
            target = gaze_at(QCursor.pos(), self.pos(), self.scale)
            self.eyes_clock.start(65 if target is not None else 210)
        look = target or (0, 0)
        if look != self.look:
            self.look = look
            self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.drawPixmap(0, 0, self.image)
        eyes = self.atlas.clips[self.clip].get('eyes')
        if self.look != (0, 0) and eyes and eyes[self.index]:
            x, y, gaze = eyes[self.index]
            if self.left:
                x = self.atlas.size - x - 30
            dx, dy = self.look
            source = QRect((3 + dx) * 30, (5 * gaze + 2 + dy) * 14, 30, 14)
            target = QRect(x * self.scale, y * self.scale, 30 * self.scale, 14 * self.scale)
            painter.drawPixmap(target, self.atlas.eyes[self.left], source)
        painter.end()

    def advance(self):
        if self.clip == 'walk':
            next_pos = self.pos() + QPoint(-self.scale if self.left else self.scale, 0)
            if fit(next_pos, self.area, self.side) != next_pos:
                self.play('idle')
                return
            self.move(next_pos)
        self.index += 1
        if self.index == len(self.atlas.clips[self.clip]['ms']):
            self.index = 0
            self.remaining -= 1
            if self.remaining <= 0 and self.clip not in ('lift', 'fly') and not self.forced_nap:
                if self.clip == 'land' and self.after_land is not None:
                    self.react(self.after_land)
                elif self.clip != 'idle':
                    self.play('idle')
                elif (self.chat_enabled or self.companion.card.isVisible()
                      or self.companion.configuring() or self.settings_dialog is not None):
                    self.play('idle')
                elif not self.auto_walk or random.random() < 0.25:
                    self.play('sleep', random.randint(3, 6))
                else:
                    self.stroll()
                return
        self.render_frame()

    def stroll(self):
        """Walk locally around the last drop point without drifting across screens."""
        self.forced_nap = False
        step = self.scale * len(self.atlas.clips['walk']['ms'])
        extent = step * 5
        low = max(self.area.x(), self.anchor.x() - extent)
        high = min(self.area.x() + self.area.width() - self.side, self.anchor.x() + extent)
        choices = [(True, (self.x() - low) // step), (False, (high - self.x()) // step)]
        possible = [(left, count) for left, count in choices if count > 0]
        if not possible:
            self.play('idle')
            return
        self.left, count = random.choice(possible)
        self.play('walk', min(count, random.randint(3, 5)))

    def greet(self):
        self.forced_nap = False
        self.play('wave')

    def uses_skill(self):
        if self.chat is not None:
            return self.chat.role is Role.SKILL
        if self.prefs.value('chatRole', Role.SKILL.value) != Role.SKILL.value:
            return False
        if self.skills.selected:
            return True
        try:
            settings = Path(self.prefs.fileName()).with_name('chat.json')
            return chat_profile(settings, self.provider)[2] is not None
        except ChatError:
            return False

    def react(self, mood):
        self.forced_nap = False
        self.play(mood.clip, 2 if mood is Mood.DIZZY else 1)
        if (self.bubble_action.isChecked() and self.isVisible() and not self.through
                and not self.menu.isVisible()):
            avoid = self.chat.geometry() if self.chat and self.chat.isVisible() else QRect()
            self.bubble.pop(mood, self.reactions.line(mood, self.uses_skill()), self.area, avoid)

    def double_tap(self):
        self.reactions.taps = 0
        self.set_chat(not self.chat_enabled)

    def toggle_nap(self):
        if self.clip == 'sleep':
            self.greet()
        else:
            self.forced_nap = True
            self.play('sleep')

    def mousePressEvent(self, event):
        if event.button() == Qt.RightButton and self.press is None:
            self.menu.popup(event.globalPosition().toPoint())
        elif event.button() == Qt.LeftButton:
            self.chat_toggle.stop()
            self.bubble.conceal()
            self.companion.card.conceal()
            self.reactions.reset_stroke()
            self.catch()
            self.clock.stop()
            self.eyes_clock.stop()
            self.press = event.globalPosition().toPoint()
            now = self.pointer_time(event)
            self.double_press = self.pairs_with_previous(now)
            self.previous_press = now, self.press
            self.flick = Flick(now, self.press)
            self.grip = self.press - self.pos()
            self.setCursor(Qt.ClosedHandCursor)

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.LeftButton:
            if not self.reactions.taps:
                self.double_tap()
                return
            self.mousePressEvent(event)
            self.double_press = True
        else:
            super().mouseDoubleClickEvent(event)

    def pairs_with_previous(self, now):
        """Qt can pair clicks 3 and 4 even though click 3 completed a protest."""
        if self.reactions.taps != 1 or self.previous_press is None:
            return False
        when, point = self.previous_press
        delta = self.press - point
        hints = QApplication.styleHints()
        return (0 <= now - when < hints.mouseDoubleClickInterval() and
                max(abs(delta.x()), abs(delta.y())) <= hints.mouseDoubleClickDistance())

    @staticmethod
    def pointer_time(event):
        """Use the input timestamp even if Qt delivered several events together."""
        return event.timestamp() or round(monotonic() * 1000)

    def leaveEvent(self, event):
        self.reactions.reset_stroke()
        super().leaveEvent(event)

    def mouseMoveEvent(self, event):
        if self.press is None:
            if self.through or self.clip not in ('idle', 'walk') or self.menu.isVisible():
                return
            x, y = event.position().toTuple()
            if not (9 <= x / self.scale <= 55 and 9 <= y / self.scale < 23):
                self.reactions.reset_stroke()
            elif self.reactions.stroke(self.pointer_time(event), x / self.scale):
                self.reactions.taps = 0
                self.react(Mood.CONTENT)
            return
        pointer = event.globalPosition().toPoint()
        self.flick.record(self.pointer_time(event), pointer)
        if self.clip != 'lift':
            if (pointer - self.press).manhattanLength() < QApplication.startDragDistance():
                return
            self.forced_nap = False
            self.reactions.taps = 0
            self.play('lift')
            self.sync_chat()
        self.move(pointer - self.grip)

    def mouseReleaseEvent(self, event):
        if self.press is None or event.button() != Qt.LeftButton:
            return
        pointer = event.globalPosition().toPoint()
        distance = (pointer - self.press).manhattanLength()
        dragged = self.clip == 'lift' or distance >= QApplication.startDragDistance()
        velocity = self.flick.release(self.pointer_time(event), pointer)
        self.press = self.flick = None
        self.setCursor(Qt.OpenHandCursor)
        if not dragged:
            mood = self.reactions.tap(self.pointer_time(event), self.grip.y() < 23 * self.scale,
                                      self.clip == 'sleep')
            if self.double_press and self.reactions.taps == 2:
                # A third tap turns the gesture into a protest instead of opening chat.
                self.chat_toggle.start(250)
                self.greet()
            elif mood is Mood.HAPPY:
                self.greet()
            else:
                self.react(mood)
            return
        self.reactions.taps = 0
        self.forced_nap = False
        release = pointer - self.grip
        if velocity is None:
            self.land(release, pointer)
            return
        self.flight = Flight(release, velocity, self.side, self.areas, self.toss_level)
        self.sync_chat()
        self.move(self.flight.position(0))
        self.left = velocity.x() < 0
        self.play('fly')
        self.air_time.start()
        self.motion.start()

    def move_in_air(self):
        elapsed = self.air_time.elapsed()
        if elapsed >= self.flight.duration_ms:
            self.land(self.flight.landing)
            return
        point = self.flight.position(elapsed)
        index = self.flight.roll_frame(elapsed, len(self.atlas.clips['fly']['ms']))
        if index != self.index:
            self.index = index
            self.render_frame()
        self.move(point)

    def land(self, position, pointer=None, interrupted=False):
        self.motion.stop()
        self.after_land = None
        if self.flight is not None and not interrupted:
            self.after_land = self.reactions.landing(round(monotonic() * 1000), self.flight.strong)
        self.flight = None
        self.anchor, self.area = place(position, self.side, self.areas, pointer)
        self.move(self.anchor)
        self.save()
        self.play('land')
        self.sync_chat()

    def catch(self):
        """Cancel the flight at the visible position before another action takes over."""
        if self.flight is not None:
            self.land(self.pos(), interrupted=True)

    def place_at(self, point):
        self.cancel_interaction()
        self.catch()
        if self.clip == 'walk':
            self.play('idle')
        self.anchor = fit(point, self.area, self.side)
        self.move(self.anchor)
        self.save()
        self.sync_chat()

    def change_size(self, scale):
        self.bubble.conceal()
        self.companion.card.conceal()
        self.catch()
        # Keep the foot line and the horizontal centre still when resizing.
        offset = QPoint(self.atlas.size // 2, self.atlas.floor) * (self.scale - scale)
        proposed = self.pos() + offset
        self.scale = scale
        self.size_actions[scale].setChecked(True)
        self.atlas.cache.clear()
        self.setFixedSize(self.side, self.side)
        self.anchor, self.area = place(proposed, self.side, self.areas)
        self.move(self.anchor)
        self.sync_chat()
        self.save()
        if self.clip == 'walk':
            self.play('idle')
        else:
            self.render_frame()

    def set_walking(self, enabled):
        self.auto_walk = enabled
        self.walking_action.setChecked(enabled)
        self.anchor = self.pos()
        self.save()
        if self.clip == 'walk' or (enabled and not self.forced_nap):
            self.play('idle')

    def set_reduced_motion(self, enabled):
        """Slow local animation and flight updates for users sensitive to motion."""
        self.reduced_motion = bool(enabled)
        self.prefs.setValue('reducedMotion', self.reduced_motion)
        self.prefs.sync()
        self.motion.setInterval(32 if self.reduced_motion else 16)
        if self.isVisible() and self.flight is None:
            self.render_frame()

    def set_toss_level(self, level):
        """Persist one of the bounded toss intensity choices."""
        if level not in ('gentle', 'standard', 'strong'):
            return
        self.toss_level = level
        self.prefs.setValue('tossLevel', level)
        self.prefs.sync()

    def set_through(self, enabled):
        """Update the native input flag without withdrawing a visible X11 window."""
        if self.through != enabled:
            self.cancel_interaction()
            self.through = enabled
            self.pass_action.setChecked(enabled)
            if self.windowHandle() is not None:
                self.windowHandle().setFlag(Qt.WindowTransparentForInput, enabled)
            if enabled and self.chat_enabled:
                self.set_chat(False)
            self.follow_pointer()

    def cancel_interaction(self):
        self.chat_toggle.stop()
        self.reactions.taps = 0
        self.reactions.reset_stroke()
        self.bubble.conceal()
        self.companion.card.conceal()

    def open_notebook(self, **filters):
        if self.settings_dialog is None:
            self.open_settings(MemoryDialog(self, **filters))

    def memory_changed(self):
        if self.chat is not None:
            self.chat.update_memory()
            self.chat.clear_local()
        self.companion.card.conceal()

    def manage_skills(self, path=None):
        if self.settings_dialog is None:
            dialog = SkillDialog(self)
            if isinstance(path, Path):
                dialog.stage(path)
            self.open_settings(dialog)

    def choose_role(self, role, key=None):
        self.cancel_interaction()
        if self.chat is not None:
            self.chat.switch(self.provider, role, key)
        else:
            if key is not None:
                self.skills.select(key)
            self.prefs.setValue('chatRole', role.value)
            self.prefs.sync()

    def choose_skin(self):
        if self.settings_dialog is None:
            dialog = Wardrobe(self)
            dialog.preview.connect(self.wear)
            self.open_settings(dialog)

    def open_preferences(self):
        """Open the common settings hub, or leave an existing dialog alone."""
        if self.settings_dialog is not None:
            return
        dialog = SettingsDialog(self)
        dialog.request.connect(lambda name, current=dialog:
                               self._open_from_preferences(current, name))
        self.open_settings(dialog)

    def _open_from_preferences(self, dialog, name):
        actions = {
            'edit_key': self.edit_key,
            'manage_skills': self.manage_skills,
            'open_notebook': self.open_notebook,
            'choose_skin': self.choose_skin,
            'check_updates': self.check_updates,
            'test_api': self.test_api,
            'export_backup': self.export_backup,
            'import_backup': self.import_backup,
            'export_diagnostics': self.export_diagnostics,
        }
        action = actions.get(name)
        if action is None or self.settings_dialog is not dialog:
            return
        dialog.accept()
        QTimer.singleShot(0, action)

    def export_diagnostics(self):
        """Save a redacted troubleshooting report chosen by the user."""
        path, _ = QFileDialog.getSaveFileName(
            self, '导出诊断信息', 'xiaomao-diagnostics.txt', '文本文件 (*.txt)')
        if not path:
            return
        try:
            Path(path).write_text(build_report(self, APP_VERSION), encoding='utf-8')
        except OSError as error:
            QMessageBox.warning(self, '导出失败', f'无法写入诊断文件。\n{error}')
            return
        QMessageBox.information(self, '导出完成', f'诊断文件已保存到\n{path}')

    def export_backup(self):
        """Export portable user data without credentials or Skill source paths."""
        path, _ = QFileDialog.getSaveFileName(
            self, '导出小铆备份', 'xiaomao-backup.xiaomao', '小铆备份 (*.xiaomao)')
        if not path:
            return
        try:
            write_backup(self.prefs, path)
        except (LocalError, OSError) as error:
            QMessageBox.warning(self, '备份失败', str(error))
            return
        QMessageBox.information(self, '备份完成', f'备份已保存到\n{path}\n其中不包含密钥。')

    def import_backup(self):
        """Restore portable user data and ask for a restart before using it."""
        path, _ = QFileDialog.getOpenFileName(
            self, '导入小铆备份', '', '小铆备份 (*.xiaomao)')
        if not path:
            return
        try:
            self.prefs.sync()
            count = restore_backup(self.prefs, path)
        except (LocalError, OSError) as error:
            QMessageBox.warning(self, '导入失败', str(error))
            return
        QMessageBox.information(self, '导入完成',
                                f'已恢复 {count} 个用户文件。请重启小铆使全部设置生效。')

    def test_api(self):
        """Test the selected provider's models endpoint without sending a prompt."""
        if self.api_thread is not None:
            return
        key = ''
        if self.provider is Provider.DEEPSEEK:
            try:
                key = self.deepseek_key.resolve()
            except ChatError as error:
                QMessageBox.warning(self, '连接测试', str(error))
                return
        settings = Path(self.prefs.fileName()).with_name('chat.json')
        self.api_thread = QThread(self)
        self.api_task = ApiProbeTask(settings, self.provider, key)
        self.api_task.moveToThread(self.api_thread)
        self.api_thread.started.connect(self.api_task.run)
        self.api_task.finished.connect(self._api_test_finished)
        self.api_task.finished.connect(self.api_thread.quit)
        self.api_thread.finished.connect(self.api_task.deleteLater)
        self.api_thread.finished.connect(self._api_thread_finished)
        self.api_thread.finished.connect(self.api_thread.deleteLater)
        self.api_thread.start()

    def _api_test_finished(self, success, message):
        title = '连接成功' if success else '连接失败'
        (QMessageBox.information if success else QMessageBox.warning)(self, title, message)

    def _api_thread_finished(self):
        self.api_task = None
        self.api_thread = None

    def check_updates(self):
        """Check the release manifest and offer a verified Windows installer."""
        self._start_update_check(True)

    def check_updates_background(self):
        """Check once per day without interrupting normal desktop-pet use."""
        today = date.today().isoformat()
        if self.prefs.value('lastUpdateCheck', '') == today:
            return
        self.prefs.setValue('lastUpdateCheck', today)
        self.prefs.sync()
        self._start_update_check(False)

    def _start_update_check(self, manual):
        if self.update_thread is not None or sys.platform != 'win32':
            if manual and sys.platform != 'win32':
                self._show_update_message(
                    QMessageBox.Information, '检查更新', '远程更新只在 Windows 安装版中启用。')
            return
        self.update_manual = manual
        self.update_info = None
        self._set_update_status('正在检查更新…')
        self.update_action.setEnabled(False)
        thread = QThread(self)
        task = UpdateCheckTask()
        task.moveToThread(thread)
        # Stop the worker before opening the confirmation dialog. The dialog
        # blocks the main event loop, so a later queued quit could otherwise
        # delay the download until another UI event is processed.
        task.checked.connect(thread.quit)
        task.failed.connect(thread.quit)
        thread.started.connect(task.run)
        task.checked.connect(self._update_checked)
        task.failed.connect(self._update_failed)
        thread.finished.connect(task.deleteLater)
        thread.finished.connect(self._update_thread_finished)
        thread.finished.connect(thread.deleteLater)
        self.update_thread = thread
        self.update_task = task
        thread.start()

    def _update_checked(self, info):
        self.update_action.setEnabled(True)
        if info is None:
            self._set_update_status(f'已检查：当前是最新版本 {APP_VERSION}')
            if self.update_manual:
                self._show_update_message(
                    QMessageBox.Information, '检查更新', f'当前已经是最新版本 {APP_VERSION}。')
            return
        if not isinstance(info, UpdateInfo):
            self._update_failed('更新信息格式不正确。')
            return
        self.update_info = info
        self._set_update_status(f'发现新版本 {info.version}')
        notes = f'\n\n{info.notes}' if info.notes else ''
        answer = self._show_update_message(
            QMessageBox.Question,
            '发现新版本',
            f'发现小铆 {info.version}。现在下载并安装吗？{notes}',
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.Yes,
        )
        if answer == QMessageBox.Yes:
            if self.update_thread is None:
                self._start_update_download(info)
            else:
                self.update_pending = info
                self.update_thread.quit()

    def _start_update_download(self, info):
        if self.update_thread is not None:
            return
        self._set_update_status(f'正在下载小铆 {info.version}…')
        self.update_action.setEnabled(False)
        root = QStandardPaths.writableLocation(QStandardPaths.TempLocation)
        directory = Path(root or Path.home()) / 'xiaomao-pet-updates'
        thread = QThread(self)
        task = UpdateDownloadTask(info, directory)
        task.moveToThread(thread)
        thread.started.connect(task.run)
        task.downloaded.connect(self._update_downloaded)
        task.failed.connect(self._update_failed)
        task.downloaded.connect(thread.quit)
        task.failed.connect(thread.quit)
        thread.finished.connect(task.deleteLater)
        thread.finished.connect(self._update_thread_finished)
        thread.finished.connect(thread.deleteLater)
        self.update_thread = thread
        self.update_task = task
        thread.start()

    def _update_downloaded(self, path):
        self.update_action.setEnabled(True)
        installer = Path(path)
        self.update_installer_path = installer
        if self.update_backup_path is None:
            backup = Path(self.prefs.fileName()).parent / (
                f'xiaomao-backup-before-update-{APP_VERSION}.xiaomao')
            try:
                self.update_backup_path = write_backup(self.prefs, backup)
            except (LocalError, OSError) as error:
                self._set_update_status('更新前备份失败，已停止安装')
                self._show_update_message(
                    QMessageBox.Warning, '更新已暂停',
                    f'无法创建更新前备份，安装程序没有启动。\n{error}')
                return
        if self._launch_installer(installer):
            self._set_update_status('安装程序已启动')
            return
        self._set_update_status('安装程序启动失败，已保留下载文件')
        answer = self._show_update_message(
            QMessageBox.Warning,
            '更新失败',
            f'安装程序已经下载，但启动失败。可以重试，或手动运行这个文件。\n{installer}',
            QMessageBox.Retry | QMessageBox.Cancel,
            QMessageBox.Retry,
        )
        if answer == QMessageBox.Retry and self._launch_installer(installer):
            return
        self._show_update_message(
            QMessageBox.Information,
            '安装程序已保留',
            f'安装程序保存在这里，可以稍后手动运行。\n{installer}',
        )

    def _launch_installer(self, installer):
        """Start a verified installer and close the pet only after it starts."""
        if not QProcess.startDetached(str(installer), []):
            return False
        self.save()
        QApplication.quit()
        return True

    def _update_failed(self, message):
        self.update_action.setEnabled(True)
        self._set_update_status('更新失败：' + message[:100])
        if self.update_manual or self.update_info is not None:
            self._show_update_message(
                QMessageBox.Warning,
                '更新失败',
                message + '\n可以稍后从菜单重新检查更新。',
            )

    def _set_update_status(self, status):
        """Persist the latest update result and refresh an open settings hub."""
        stamp = datetime.now().strftime('%Y-%m-%d %H:%M')
        self.prefs.setValue('updateStatus', status)
        self.prefs.setValue('updateStatusAt', stamp)
        self.prefs.sync()
        if self.settings_dialog is not None:
            self.settings_dialog.set_update_status(status, stamp)

    def _update_dialog_position(self, size: QSize):
        """Place an update dialog above the pet while keeping it on the work area."""
        area = self.area
        pet = self.geometry()
        x = pet.center().x() - size.width() // 2
        y = pet.top() - size.height() - 12
        if y < area.top():
            y = pet.bottom() + 12
        x = max(area.left(), min(x, area.right() - size.width() + 1))
        y = max(area.top(), min(y, area.bottom() - size.height() + 1))
        return QPoint(x, y)

    def _show_update_message(self, icon, title, text, buttons=QMessageBox.Ok, default=None):
        """Show an update message above the pet instead of behind its frameless window."""
        message = QMessageBox(icon, title, text, buttons, self)
        message.setWindowFlag(Qt.Tool, True)
        message.setWindowFlag(Qt.WindowStaysOnTopHint, True)
        if default is not None:
            message.setDefaultButton(default)
        message.adjustSize()
        message.move(self._update_dialog_position(message.size()))
        message.raise_()
        message.activateWindow()
        return message.exec()

    def _update_thread_finished(self):
        pending = self.update_pending
        self.update_pending = None
        self.update_thread = None
        self.update_task = None
        if pending is not None:
            self._start_update_download(pending)

    def wear(self, atlas):
        if self.atlas is atlas:
            return
        self.atlas = atlas
        self.render_frame()
        icon = self.atlas.icon()
        self.tray.setIcon(icon)
        QApplication.setWindowIcon(icon)
        if self.chat is not None:
            self.chat.update_skin(atlas)
        if self.companion.dialog is not None:
            self.companion.dialog.update_skin(atlas)

    def select_provider(self, provider):
        if self.provider is not provider:
            self.provider = provider
            self.provider_actions[provider].setChecked(True)
            self.prefs.setValue('chatProvider', provider.value)
            self.prefs.sync()
            self.companion.card.conceal()
        if self.chat is not None:
            self.chat.switch(provider, self.chat.role)

    def open_settings(self, dialog):
        self.cancel_interaction()
        if self.clip == 'walk':
            self.play('idle')
        self.settings_dialog = dialog
        dialog.setAttribute(Qt.WA_DeleteOnClose)
        dialog.setModal(True)
        dialog.finished.connect(self.settings_closed)
        dialog.adjustSize()
        dialog.move(dialog_position(dialog.rect(), self.area, self.geometry()))
        dialog.show()
        dialog.raise_()
        dialog.activateWindow()

    def settings_closed(self, result):
        self.settings_dialog = None

    def edit_key(self):
        if self.settings_dialog is None:
            dialog = KeyDialog(self, self.deepseek_key)
            dialog.accepted.connect(self.key_changed)
            self.open_settings(dialog)

    def key_changed(self):
        if self.chat is not None:
            self.chat.update_key()
            if self.provider is Provider.DEEPSEEK and self.chat.pending is None:
                self.chat.notice.hide()
                self.chat.refresh()

    def set_chat(self, enabled):
        """Remember explicit toggles. Hiding during a drag keeps the draft and preference."""
        self.cancel_interaction()
        self.chat_enabled = enabled
        self.chat_action.setChecked(enabled)
        if enabled:
            self.companion.schedule.company = 0
            self.set_through(False)
            if not self.isVisible():
                self.show()
            if self.press is None and self.flight is None:
                self.greet()
        self.sync_chat()
        self.save()
        if enabled and self.chat is not None and self.chat.isVisible():
            self.chat.raise_()
            self.chat.activateWindow()
            self.chat.input.setFocus()

    def sync_chat(self):
        if (not self.chat_enabled or not self.isVisible() or self.flight is not None or
                (self.press is not None and self.clip == 'lift')):
            if self.chat is not None:
                self.chat.conceal()
            return
        if self.chat is None:
            settings = Path(self.prefs.fileName()).with_name('chat.json')
            self.chat = ChatPanel(self, settings)
            self.chat.dismissed.connect(lambda: self.set_chat(False))
            self.chat.role_changed.connect(self.bubble.conceal)
        self.chat.locate(self.geometry(), self.area)
        self.chat.show()

    def moveEvent(self, event):
        super().moveEvent(event)
        if self.chat is not None and self.chat.isVisible():
            self.sync_chat()

    def summon(self):
        """Restore both visibility and input, including when no tray is available."""
        self.cancel_interaction()
        self.catch()
        self.press = self.flick = None
        self.setCursor(Qt.OpenHandCursor)
        self.set_through(False)
        self.show()
        self.greet()
        self.raise_()
        self.sync_chat()

    def come_home(self):
        self.anchor = corner(self.areas[0], self.side)
        self.area = self.areas[0]
        self.move(self.anchor)
        self.left = False
        self.save()
        self.summon()

    def toggle_visible(self):
        if self.isVisible():
            self.set_through(False)
            self.hide()
            # Bare X11 lacks the window-manager acknowledgement Qt waits for on remap.
            if QApplication.platformName() == 'xcb':
                self.destroy()
        else:
            self.summon()

    def showEvent(self, event):
        super().showEvent(event)
        self.render_frame()
        self.sync_chat()
        self.companion.resume()

    def hideEvent(self, event):
        self.cancel_interaction()
        if self.settings_dialog is not None:
            self.settings_dialog.reject()
        self.companion.hide()
        self.eyes_clock.stop()
        if self.chat is not None:
            self.chat.conceal()
        self.catch()
        self.clock.stop()
        self.press = self.flick = None
        self.setCursor(Qt.OpenHandCursor)
        super().hideEvent(event)

    def closeEvent(self, event):
        self.save()
        QApplication.quit()
        event.accept()

    def create_controls(self):
        self.menu = QMenu()
        self.menu.setTitle('小铆')
        self.menu.setStyleSheet("""
            QMenu { background:#fffaf0; border:2px solid #27354b; padding:5px;
                    color:#182d42; font-size:14px; }
            QMenu::item { padding:7px 24px; }
            QMenu::item:selected { background:#b7f1e1; color:#112a36; }
            QMenu::separator { height:1px; background:#cbd8d7; margin:4px 8px; }
        """)
        self.menu.aboutToShow.connect(self.prepare_menu)
        self.menu.aboutToHide.connect(self.resume_after_menu)
        self.menu.addAction('打个招呼', self.summon)
        self.chat_action = self.menu.addAction('显示对话框')
        self.chat_action.setCheckable(True)
        self.chat_action.setChecked(self.chat_enabled)
        self.chat_action.triggered.connect(self.set_chat)
        self.walk_action = self.menu.addAction('走两步', self.stroll)
        self.sleep_action = self.menu.addAction('打个盹', self.toggle_nap)
        self.menu.addSeparator()
        walk = self.walking_action = self.menu.addAction('自由散步')
        walk.setCheckable(True)
        walk.setChecked(self.auto_walk)
        walk.triggered.connect(self.set_walking)
        self.pass_action = self.menu.addAction('鼠标穿透')
        self.pass_action.setCheckable(True)
        self.pass_action.triggered.connect(self.set_through)
        self.bubble_action = self.menu.addAction('互动气泡')
        self.bubble_action.setCheckable(True)
        self.bubble_action.setChecked(self.prefs.value('reactionBubbles', True, type=bool))
        self.bubble_action.triggered.connect(self.set_bubbles)
        self.settings_action = self.menu.addAction('设置中心…', self.open_preferences)
        self.companion = Companion(self)
        services = self.menu.addMenu('聊天 API')
        self.provider_actions = {}
        providers = QActionGroup(services)
        for api in Provider:
            action = services.addAction(api.label)
            providers.addAction(action)
            action.setCheckable(True)
            action.setChecked(self.provider is api)
            action.triggered.connect(lambda checked=False, target=api: self.select_provider(target))
            self.provider_actions[api] = action
        services.addSeparator()
        self.key_action = services.addAction('设置 DeepSeek 密钥…', self.edit_key)
        self.skills_action = self.menu.addAction('Skill 管理…', self.manage_skills)
        self.memory_action = self.menu.addAction('记忆本…', self.open_notebook)
        self.skin_action = self.menu.addAction('皮肤衣柜…', self.choose_skin)
        self.update_action = self.menu.addAction('检查更新…', self.check_updates)
        sizes = self.menu.addMenu('调整大小')
        self.size_actions = {}
        group = QActionGroup(sizes)
        for scale, label in zip(SCALES, ('迷你', '标准', '大号', '特大')):
            action = sizes.addAction(f'{label}　{scale}×')
            group.addAction(action)
            action.setCheckable(True)
            action.setChecked(self.scale == scale)
            self.size_actions[scale] = action
            action.triggered.connect(lambda checked=False, s=scale: self.change_size(s))
        self.menu.addAction('回到主屏', self.come_home)
        self.visibility_action = self.menu.addAction('隐藏小铆', self.toggle_visible)
        self.menu.addSeparator()
        self.menu.addAction('退出小铆', QApplication.quit)
        icon = self.atlas.icon()
        QApplication.setWindowIcon(icon)
        self.tray = QSystemTrayIcon(icon, self)
        self.tray.setToolTip('小铆 · 像素桌宠')
        self.tray.setContextMenu(self.menu)
        self.tray.activated.connect(self.on_tray)
        if QSystemTrayIcon.isSystemTrayAvailable():
            self.tray.show()
        self.shortcuts = []
        for sequence, action in (
                ('Ctrl+Shift+C', lambda: self.set_chat(not self.chat_enabled)),
                ('Ctrl+Shift+P', self.companion.pause),
                ('Ctrl+Shift+T', lambda: self.set_through(not self.through))):
            shortcut = QShortcut(QKeySequence(sequence), self)
            shortcut.setContext(Qt.ApplicationShortcut)
            shortcut.activated.connect(action)
            self.shortcuts.append(shortcut)

    def on_tray(self, reason):
        if reason in (QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick):
            self.summon()

    def set_bubbles(self, enabled):
        self.bubble_action.setChecked(enabled)
        self.prefs.setValue('reactionBubbles', enabled)
        self.prefs.sync()
        if not enabled:
            self.bubble.conceal()

    def prepare_menu(self):
        self.cancel_interaction()
        self.catch()
        self.eyes_clock.stop()
        self.clock.stop()
        self.sleep_action.setText('叫醒小铆' if self.clip == 'sleep' else '打个盹')
        self.visibility_action.setText('隐藏小铆' if self.isVisible() else '显示小铆')
        self.walk_action.setEnabled(self.isVisible())
        self.sleep_action.setEnabled(self.isVisible())
        self.pass_action.setEnabled(self.isVisible())

    def resume_after_menu(self):
        if self.isVisible() and self.press is None:
            self.render_frame()
