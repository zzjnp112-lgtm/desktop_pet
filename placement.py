"""Map a square sprite to one visible monitor, even on staggered desktops."""

import re
import shutil
import subprocess
from typing import List, Optional, Sequence, Tuple

from PySide6.QtCore import QPoint, QRect
from PySide6.QtGui import QGuiApplication


def _gnome_areas() -> List[QRect]:
    """Read the current GNOME work areas on X11, where Qt may include the panel."""
    utility = shutil.which('xprop')
    if not utility or QGuiApplication.platformName() != 'xcb':
        return []
    if any(s.devicePixelRatio() != 1 for s in QGuiApplication.screens()):
        return []
    try:
        def values(name):
            out = subprocess.run([utility, '-root', '-notype', name],
                                 stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                 timeout=0.3, check=True, text=True).stdout
            return [int(v) for v in re.findall(r'-?\d+', out.partition('=')[2])]

        current = values('_NET_CURRENT_DESKTOP')
        if not current:
            return []
        numbers = values('_GTK_WORKAREAS_D' + str(current[0]))
    except (OSError, subprocess.SubprocessError):
        return []
    return [QRect(*numbers[i:i + 4]) for i in range(0, len(numbers) - 3, 4)]


def work_areas() -> List[QRect]:
    """Return the primary work area first. Do not merge screens across gaps."""
    screens = QGuiApplication.screens()
    panels = _gnome_areas()
    areas = []
    for screen in screens:
        available = screen.availableGeometry()
        for rect in panels:
            if screen.geometry().contains(rect) and rect.isValid():
                available = available.intersected(rect)
                break
        areas.append(available if available.isValid() else screen.geometry())
    return areas


def fit(point: QPoint, area: QRect, side: int) -> QPoint:
    """Keep the complete sprite in the work area, including its animated edges."""
    return QPoint(max(area.x(), min(point.x(), area.x() + area.width() - side)),
                  max(area.y(), min(point.y(), area.y() + area.height() - side)))


def place(point: QPoint, side: int, areas: Sequence[QRect],
          grip: Optional[QPoint] = None) -> Tuple[QPoint, QRect]:
    """Choose the monitor under the pointer, or the closest valid saved position."""
    if grip is not None:
        for area in areas:
            if area.contains(grip):
                return fit(point, area, side), area
    best = min(areas, key=lambda rect: (fit(point, rect, side) - point).manhattanLength())
    return fit(point, best, side), best


def corner(area: QRect, side: int) -> QPoint:
    """Leave room between the initial pose and the lower-right screen edges."""
    return fit(QPoint(area.x() + area.width() - side - side // 3,
                      area.y() + area.height() - side - 18), area, side)


def dialog_position(rect: QRect, area: QRect, pet: QRect) -> QPoint:
    """Prefer a centered settings dialog while keeping the live preview in sight."""
    bounds = QRect(rect)
    bounds.moveCenter(area.center())
    if not bounds.intersects(pet):
        return bounds.topLeft()
    x, y = bounds.x(), bounds.y()
    positions = (QPoint(pet.right() + 16, y), QPoint(pet.left() - bounds.width() - 16, y),
                 QPoint(x, pet.bottom() + 40), QPoint(x, pet.top() - bounds.height() - 40))
    for pos in positions:
        if area.contains(QRect(pos, bounds.size())):
            return pos
    return bounds.topLeft()
