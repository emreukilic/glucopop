"""Drawing the readings: the line, the target band, and the star map's constellation."""

from __future__ import annotations

import math
import time

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QPolygonF

from ..history import GAP, runs
from ..sources import Point


def soften(run: list[Point]) -> list[Point]:
    """A 1-2-1 average for runs sampled every couple of minutes, where the eye would otherwise see
    the sensor's own jitter. Display only; the first and last readings stay as they are."""
    if len(run) < 5:
        return run
    gaps = sorted(b[0] - a[0] for a, b in zip(run, run[1:]))
    if gaps[len(gaps) // 2] > 150:
        return run
    mid = [(b[0], (a[1] + 2 * b[1] + c[1]) / 4) for a, b, c in zip(run, run[1:], run[2:])]
    return [run[0], *mid, run[-1]]


def smooth_path(pts: list[QPointF]) -> QPainterPath:
    """A monotone cubic through the points: between two readings it stays between their values, so it
    never draws a dip that was not there. For glucose that matters."""
    path = QPainterPath()
    n = len(pts)
    if not n:
        return path
    path.moveTo(pts[0])
    if n < 3:
        for q in pts[1:]:
            path.lineTo(q)
        return path
    h = [b.x() - a.x() for a, b in zip(pts, pts[1:])]
    s = [(b.y() - a.y()) / d if d else 0.0 for a, b, d in zip(pts, pts[1:], h)]
    t = [0.0] * n
    for i in range(1, n - 1):
        both = h[i - 1] + h[i]
        q = (s[i - 1] * h[i] + s[i] * h[i - 1]) / both if both else 0.0
        sign = (s[i - 1] > 0) - (s[i - 1] < 0) + (s[i] > 0) - (s[i] < 0)
        t[i] = sign * min(abs(s[i - 1]), abs(s[i]), 0.5 * abs(q))
    t[0], t[-1] = (3 * s[0] - t[1]) / 2, (3 * s[-1] - t[-2]) / 2
    for i in range(n - 1):
        a, b, d = pts[i], pts[i + 1], h[i] / 3
        path.cubicTo(QPointF(a.x() + d, a.y() + d * t[i]), QPointF(b.x() - d, b.y() - d * t[i + 1]), b)
    return path


class Scale:
    """From time and mg/dL to a place in a box."""

    def __init__(self, box: QRectF, hours: float, points: list[Point], low: float, high: float,
                 pad: float = 15, now: float | None = None):
        self.box, self.span = box, hours * 3600
        self.end = time.time() if now is None else now
        values = [v for _, v in points]
        self.lo, self.hi = min([low - pad] + values), max([high + pad] + values)

    def x(self, t: float) -> float:
        return self.box.left() + (t - self.end + self.span) / self.span * self.box.width()

    def y(self, v: float) -> float:
        return self.box.top() + (self.hi - v) / (self.hi - self.lo) * self.box.height()

    def at(self, p: Point) -> QPointF:
        return QPointF(self.x(p[0]), self.y(p[1]))

    def time_at(self, x: float) -> float:
        return self.end - self.span + (x - self.box.left()) / self.box.width() * self.span


def draw_band(p: QPainter, sc: Scale, low: float, high: float, color: QColor, alpha: int, radius: float = 3) -> None:
    c = QColor(color)
    c.setAlpha(alpha)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(c)
    top, bottom = sc.y(high), sc.y(low)
    p.drawRoundedRect(QRectF(sc.box.left(), top, sc.box.width(), bottom - top), radius, radius)


def draw_line(p: QPainter, sc: Scale, points: list[Point], color: QColor, width: float) -> None:
    pen = QPen(color, width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
    for run in runs(points):
        if len(run) == 1:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(color)
            p.drawEllipse(sc.at(run[0]), width * 0.8, width * 0.8)
            continue
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(smooth_path([sc.at(q) for q in soften(run)]))


def draw_curve(p: QPainter, box: QRectF, points: list[Point], low: float, high: float, color: QColor,
               band: QColor, s: float, now: float | None = None, band_alpha: int = 38) -> None:
    """The window's last three hours: the target band and one line in the colour of the value."""
    dot = 3.2 * s
    inner = box.adjusted(2 * s, dot, -dot - s, -dot)
    sc = Scale(inner, 3, points, low, high, now=now)
    draw_band(p, Scale(box.adjusted(0, dot, 0, -dot), 3, points, low, high, now=now), low, high, band, band_alpha, 4 * s)
    if not points:
        return
    draw_line(p, sc, points, color, 2 * s)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(color)
    p.drawEllipse(sc.at(points[-1]), dot, dot)


def _star(c: QPointF, r: float) -> QPolygonF:
    return QPolygonF([QPointF(c.x() + (r if i % 2 == 0 else r * .42) * math.cos(i * math.pi / 5 - math.pi / 2),
                              c.y() + (r if i % 2 == 0 else r * .42) * math.sin(i * math.pi / 5 - math.pi / 2))
                      for i in range(10)])


def draw_stars(p: QPainter, box: QRectF, points: list[Point], low: float, high: float, color: QColor, s: float,
               now: float | None = None) -> None:
    """The last three hours as a constellation: a star for about every half hour, the newest the
    brightest. A break in the data is a break in the line."""
    if not points:
        return
    stars, slot = [], None
    for q in reversed(points):
        at = int((points[-1][0] - q[0]) // 1800)
        if at != slot:
            stars.append(q)
            slot = at
    stars.reverse()
    sc = Scale(box.adjusted(9 * s, 9 * s, -9 * s, -9 * s), 3, stars, low, high, now=now)
    line = QColor(color)
    line.setAlpha(217)
    p.setPen(QPen(line, 1.5 * s, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    for a, b in zip(stars, stars[1:]):
        if b[0] - a[0] <= 1800 + GAP:
            p.drawLine(sc.at(a), sc.at(b))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(255, 243, 207))
    for i, q in enumerate(stars[:-1]):
        p.drawPolygon(_star(sc.at(q), (4.5 if i % 2 == 0 else 3.5) * s))
    p.setBrush(color)
    p.drawPolygon(_star(sc.at(stars[-1]), 9 * s))
    p.setBrush(QColor("#FFFFFF"))
    p.drawPolygon(_star(sc.at(stars[-1]), 4 * s))
