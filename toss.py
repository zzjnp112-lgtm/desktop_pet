"""Measure a mouse flick and plan a short, bounded flight in desktop coordinates."""

from collections import deque
from math import ceil, hypot
from typing import Optional, Sequence

from PySide6.QtCore import QPoint, QPointF, QRect, QSize
from PySide6.QtGui import QRegion

from placement import place

SAMPLE_MS = 100
RECENT_MS = 45
STEP_MS = 8
FIRST_CONTACT = 0.76


class Flick:
    """Estimate release velocity from the last 100 ms, independent of mouse polling rate."""

    def __init__(self, time_ms: int, point: QPoint):
        self.samples = deque([(time_ms, QPointF(point))])

    def record(self, time_ms: int, point: QPoint):
        previous_time, previous = self.samples[-1]
        if time_ms < previous_time:
            self.samples.clear()
        elif previous == QPointF(point):
            return
        elif time_ms == previous_time:
            self.samples.pop()
        self.samples.append((time_ms, QPointF(point)))
        # Keep one sample before the window for interpolation.
        while len(self.samples) > 2 and self.samples[1][0] <= time_ms - SAMPLE_MS:
            self.samples.popleft()

    def _at(self, when: int) -> QPointF:
        t0, p0 = self.samples[0]
        for t1, p1 in self.samples:
            if t1 >= when:
                if t1 == t0:
                    return p0
                return p0 + (p1 - p0) * ((when - t0) / (t1 - t0))
            t0, p0 = t1, p1
        return p0

    def release(self, time_ms: int, point: QPoint) -> Optional[QPointF]:
        """Return logical pixels per second, or None for a deliberate drop."""
        self.record(time_ms, point)
        _, end = self.samples[-1]
        duration = min(SAMPLE_MS, time_ms - self.samples[0][0])
        if duration < 12:
            return None

        # Recent movement decides direction. A last-moment stop cancels momentum.
        span = min(duration, RECENT_MS)
        recent = end - self._at(time_ms - span)
        full = end - self._at(time_ms - duration)
        recent_length = hypot(recent.x(), recent.y())
        length = max(hypot(full.x(), full.y()), recent_length)
        if length < 28 or recent_length < 10:
            return None
        velocity = recent * (1000 / span)
        if QPointF.dotProduct(full, recent) > 0:
            average = full * (1000 / duration)
            velocity = velocity * 0.65 + average * 0.35
        # Ordinary mice have no pressure channel. A sustained sweep carries more
        # momentum than a tiny, fast wrist twitch at the same terminal speed.
        velocity *= 0.70 + 0.30 * min(1.0, length / 140)
        if hypot(velocity.x(), velocity.y()) < 560:
            return None
        return velocity


class Flight:
    """Planar motion with drag, a ballistic hop and one lower rebound.

    The path is sampled at fixed time steps. The window looks up elapsed time
    so delayed paint events cannot change the landing point or launch speed.
    """

    def __init__(self, start: QPoint, velocity: QPointF, side: int, areas: Sequence[QRect],
                 intensity='standard'):
        self._size = QSize(side, side)
        self._desktop = QRegion()
        for area in areas:
            self._desktop |= QRegion(area)
        if not self._fits(start):
            start, _ = place(start, side, areas)
        factors = {'gentle': 0.72, 'standard': 1.0, 'strong': 1.22}
        speed = hypot(velocity.x(), velocity.y()) * factors.get(intensity, 1.0)
        # Compress very high DPI flicks instead of letting them cross a screen in one tick.
        excess = max(0.0, speed - 2400)
        launch = min(speed, 2400) + 1500 * excess / (1500 + excess)
        self.strong = launch >= 1200
        self.turns = 2 if launch >= 2050 else 1
        self.duration_ms = round(300 + launch / 5)
        distance = velocity * (launch / speed * self.duration_ms / 2000)
        self._floor_hits = set()
        self._path = self._travel(start, distance)
        self.landing, self.area = place(self._path[-1], side, areas)
        self._finish_crossing()
        self._height = min(170, 0.25 * side + 0.06 * launch) * (self.duration_ms / 1000)
        # A downward toss should immediately follow the hand.
        self._height *= 1 - 0.75 * max(0.0, velocity.y() / speed)
        self._add_arc()

    def _fits(self, point: QPoint) -> bool:
        # A window can straddle touching displays, but never an unoccupied gap.
        return (QRegion(QRect(point, self._size)) - self._desktop).isEmpty()

    def _edge(self, start: QPointF, blocked: QPointF) -> QPoint:
        """Locate the last visible pixel of a blocked horizontal or vertical step."""
        inside, outside = start.toPoint(), blocked.toPoint()
        while (outside - inside).manhattanLength() > 1:
            mid = inside + (outside - inside) * 0.5
            if self._fits(mid):
                inside = mid
            else:
                outside = mid
        return inside

    def _travel(self, start: QPoint, distance: QPointF):
        steps = ceil(self.duration_ms / STEP_MS)
        pos = QPointF(start)
        path = [start]
        for i in range(steps):
            # Integral of linearly decreasing velocity over this step.
            amount = (2 * (steps - i) - 1) / (steps * steps)
            next_pos = pos + distance * amount
            if self._fits(next_pos.toPoint()):
                pos = next_pos
            else:
                # Reflect only the blocked component, preserving motion along the wall.
                horizontal = QPointF(next_pos.x(), pos.y())
                if self._fits(horizontal.toPoint()):
                    pos.setX(next_pos.x())
                else:
                    pos.setX(self._edge(pos, horizontal).x())
                    distance.setX(-distance.x() * 0.28)
                vertical = QPointF(pos.x(), next_pos.y())
                if self._fits(vertical.toPoint()):
                    pos.setY(next_pos.y())
                else:
                    pos.setY(self._edge(pos, vertical).y())
                    if distance.y() > 0:
                        self._floor_hits.add(i + 1)
                    distance.setY(-distance.y() * 0.28)
            path.append(pos.toPoint())
        return path

    def _finish_crossing(self):
        """Ease a landing on a monitor seam fully onto the nearer display."""
        correction = self.landing - self._path[-1]
        if correction.isNull():
            return
        last = len(self._path) - 1
        begin = int(last * 0.70)
        for i in range(begin + 1, last + 1):
            u = (i - begin) / (last - begin)
            shifted = self._path[i] + correction * (u * u * (3 - 2 * u))
            if self._fits(shifted):
                self._path[i] = shifted

    def _lift(self, ground: QPoint, lift: int) -> int:
        """Leave half the remaining headroom so an upward throw rebounds immediately."""
        footprint = QRect(ground, self._size)

        def clear(height):
            column = footprint.adjusted(0, -2 * height, 0, 0)
            return (QRegion(column) - self._desktop).isEmpty()

        if clear(lift):
            return lift
        low, high = 0, lift
        while low < high:
            mid = (low + high + 1) // 2
            if clear(mid):
                low = mid
            else:
                high = mid - 1
        return low

    def _add_arc(self):
        steps = len(self._path) - 1
        # Give the landing 32 ms of ground contact before the small rebound.
        contact = round(steps * FIRST_CONTACT)
        heights = []
        for i, point in enumerate(self._path):
            if i in self._floor_hits:
                heights.append(0)
                continue
            if i < contact - 2:
                phase, height = i / (contact - 2), self._height
            elif i > contact + 2:
                phase = (i - contact - 2) / (steps - contact - 2)
                height = self._height * 0.10
            else:
                heights.append(0)
                continue
            # Scale the whole parabola in tight spaces so its peak stays rounded.
            peak = self._lift(point, round(height))
            heights.append(round(4 * peak * phase * (1 - phase)))
        # Approach a change in ceiling height from both sides. A sudden jump
        # at a step between staggered monitors would otherwise be visible.
        for i in range(steps):
            heights[i + 1] = min(heights[i + 1], heights[i] + STEP_MS)
        for i in range(steps, 0, -1):
            heights[i - 1] = min(heights[i - 1], heights[i] + STEP_MS)
        self._path = [p - QPoint(0, h) for p, h in zip(self._path, heights)]

    def position(self, elapsed_ms: int) -> QPoint:
        """Interpolate the flight, respecting corners in the desktop outline."""
        if elapsed_ms >= self.duration_ms:
            return self.landing
        t = max(0, elapsed_ms) * (len(self._path) - 1) / self.duration_ms
        i = int(t)
        a, b = self._path[i], self._path[i + 1]
        point = a + (b - a) * (t - i)
        return point if self._fits(point) else a

    def roll_frame(self, elapsed_ms: int, frames: int) -> int:
        """Finish whole turns by the first ground contact, even after a dropped frame."""
        phase = min(1.0, max(0, elapsed_ms) / (self.duration_ms * FIRST_CONTACT))
        return round(phase * self.turns * frames) % frames
