"""The larger window: the value, the curve of the last 3 to 24 hours, and what it adds up to."""

from __future__ import annotations

import time

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QButtonGroup, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QVBoxLayout, QWidget

from ..alerts import limits
from ..history import summarize
from ..i18n import age_text, tr
from ..sources import Point, Reading
from . import style
from .curve import Scale, draw_band, draw_line
from .style import BOLD, DEMI, font

HOURS = (3, 6, 12, 24)
STATE_TEXT = {"ok": "st_ok", "high": "st_high", "low": "st_low", "urgent_low": "st_urgent", "stale": "st_stale"}


def value_text(v: float, unit: str) -> str:
    return f"{v:.0f}" if unit == "mg/dL" else f"{v / 18.0:.1f}"


class Chart(QWidget):
    """The curve with its hours and its target range; the pointer reads a value off it."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMouseTracking(True)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.colors = style.DARK
        self.points: list[Point] = []
        self.hours, self.unit = 3, "mg/dL"
        self.low, self.high = 80.0, 180.0
        self._hover: float | None = None

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(520, 250)

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return QSize(320, 160)

    def set_data(self, points: list[Point], hours: int, unit: str, low: float, high: float, colors) -> None:
        self.points, self.hours, self.unit, self.low, self.high, self.colors = points, hours, unit, low, high, colors
        self.update()

    def mouseMoveEvent(self, e) -> None:  # noqa: N802
        self._hover = e.position().x()
        self.update()

    def leaveEvent(self, _e) -> None:  # noqa: N802
        self._hover = None
        self.update()

    def paintEvent(self, _e) -> None:  # noqa: N802
        c = self.colors
        p = QPainter(self)
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing)
        box = QRectF(self.rect()).adjusted(36, 10, -10, -24)
        now = time.time()
        sc = Scale(box, self.hours, self.points, self.low, self.high, 25, now)
        p.setFont(font(11))
        muted = QColor(c.label2)

        draw_band(p, sc, self.low, self.high, QColor(c.green), 34 if c.dark else 24, 4)
        # the two lines that matter are the ones the person set; more would only be a grid
        for v in (self.low, self.high):
            p.setPen(muted)
            p.drawText(QRectF(0, sc.y(v) - 9, 30, 18), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                       value_text(v, self.unit))
        # whole hours, in local time
        step = {3: 1, 6: 1, 12: 2, 24: 4}[self.hours]
        lt = time.localtime(now)
        t = now - (lt.tm_min * 60 + lt.tm_sec) - (lt.tm_hour % step) * 3600
        while t > now - self.hours * 3600:
            x = sc.x(t)
            p.setPen(QPen(QColor(c.separator), 1))
            p.drawLine(QPointF(x, box.top()), QPointF(x, box.bottom()))
            if box.left() + 12 < x < box.right() - 12:
                p.setPen(muted)
                p.drawText(QRectF(x - 24, box.bottom() + 5, 48, 16), Qt.AlignmentFlag.AlignCenter,
                           time.strftime("%H:%M", time.localtime(t)))
            t -= step * 3600

        if not self.points:
            p.setFont(font(13))
            p.setPen(muted)
            p.drawText(box, Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap, tr("chart_empty"))
            return
        # the same line three times, each time only where its colour is the right one
        top, y_high, y_low, bottom = box.top() - 8, sc.y(self.high), sc.y(self.low), box.bottom() + 8
        for a, b, col in ((top, y_high, c.amber), (y_high, y_low, c.green), (y_low, bottom, c.red)):
            p.save()
            p.setClipRect(QRectF(box.left() - 2, a, box.width() + 12, b - a))
            draw_line(p, sc, self.points, QColor(col), 2)
            p.restore()
        last = self.points[-1]
        self._dot(p, sc.at(last), last[1], 4)
        if self._hover is not None and box.left() <= self._hover <= box.right():
            self._read(p, sc, box)

    def _color(self, v: float) -> QColor:
        c = self.colors
        return QColor(c.amber if v > self.high else c.red if v < self.low else c.green)

    def _dot(self, p: QPainter, at: QPointF, v: float, r: float) -> None:
        p.setPen(QPen(QColor(self.colors.surface), 2))
        p.setBrush(self._color(v))
        p.drawEllipse(at, r + 1, r + 1)

    def _read(self, p: QPainter, sc: Scale, box: QRectF) -> None:
        t = sc.time_at(self._hover)
        q = min(self.points, key=lambda x: abs(x[0] - t))
        if abs(sc.x(q[0]) - self._hover) > 24:
            return
        c, at = self.colors, sc.at(q)
        p.setPen(QPen(QColor(c.label3), 1))
        p.drawLine(QPointF(at.x(), box.top()), QPointF(at.x(), box.bottom()))
        self._dot(p, at, q[1], 4.5)
        text = f"{value_text(q[1], self.unit)} {self.unit}  ·  {time.strftime('%H:%M', time.localtime(q[0]))}"
        p.setFont(font(12, DEMI))
        w = p.fontMetrics().horizontalAdvance(text) + 20
        x = min(max(box.left(), at.x() - w / 2), box.right() - w)
        y = box.top() if at.y() > box.top() + 44 else box.bottom() - 28
        tip = QRectF(x, y, w, 26)
        p.setPen(QPen(QColor(c.separator), 1))
        p.setBrush(QColor(c.fill))
        p.drawRoundedRect(tip, 7, 7)
        p.setPen(QColor(c.label))
        p.drawText(tip, Qt.AlignmentFlag.AlignCenter, text)


class Head(QWidget):
    """The value, as large as it deserves, with its state and its age; the drop beside it in a theme."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(92)
        self.colors, self.reading, self.state, self.unit = style.DARK, None, "connecting", "mg/dL"
        self.name = self.message = self.costume = ""

    def paintEvent(self, _e) -> None:  # noqa: N802
        c, r = self.colors, self.reading
        p = QPainter(self)
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing
                         | QPainter.RenderHint.SmoothPixmapTransform)
        color = style.state_color(c, self.state)
        p.setFont(font(54, BOLD))
        value = r.value_text(self.unit) if r else "--"
        vw = p.fontMetrics().horizontalAdvance(value)
        p.setPen(color if r else QColor(c.label3))
        flags = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        p.drawText(QRectF(0, 0, vw + 6, 62), flags, value)
        x = vw + 14
        if r and self.state != "stale":
            x += style.draw_arrow(p, r.trend, x, 33, 28, color)
        if r:
            p.setFont(font(14))
            p.setPen(QColor(c.label2))
            p.drawText(QRectF(x + 10, 20, 80, 26), flags, self.unit)
        parts = [self.name, tr(STATE_TEXT[self.state]) if self.state in STATE_TEXT else "",
                 age_text(r.age_seconds) if r else "", self.message]
        p.setFont(font(13))
        p.setPen(QColor(c.label2))
        line = "  ·  ".join(x for x in parts if x) or tr("connecting")
        room = self.width() - (96 if self.costume else 0)
        p.drawText(QRectF(0, 64, room, 22), flags, p.fontMetrics().elidedText(line, Qt.TextElideMode.ElideRight, room))
        if self.costume and self.state != "urgent_low":
            pm = style.picture(f"drop_{self.costume}_{style.mood(self.state)}")
            p.drawPixmap(QRectF(self.width() - 86, 2, 86, 86), pm, QRectF(pm.rect()))


class DetailWindow(QWidget):
    hours_changed = Signal(int)

    def __init__(self, cfg, parent=None):
        super().__init__(parent, Qt.WindowType.Window)
        self.cfg = cfg
        self.setWindowTitle("GlucoPop")
        self.setMinimumSize(420, 400)
        self.resize(600, 500)
        self.head, self.chart = Head(), Chart()
        self.points: list[Point] = []

        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        self.bar = QWidget(objectName="segments")
        self.bar.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        seg = QHBoxLayout(self.bar)
        seg.setContentsMargins(3, 3, 3, 3)
        seg.setSpacing(2)
        for h in HOURS:
            b = QPushButton(tr("hours_short", n=h))
            b.setCheckable(True)
            b.setProperty("role", "segment")
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            self.group.addButton(b, h)
            seg.addWidget(b, 1)
        start = self.group.button(int(cfg.get("detail_hours", 3))) or self.group.button(3)
        start.setChecked(True)
        self.group.idClicked.connect(self._range)

        self.stats: dict[str, tuple[QLabel, QLabel]] = {}
        self.strip = QWidget()
        row = QHBoxLayout(self.strip)
        row.setContentsMargins(0, 0, 0, 0)
        for key in ("st_tir", "st_avg", "st_min", "st_max"):
            col = QVBoxLayout()
            col.setSpacing(1)
            v, name = QLabel("–"), style.label(tr(key), "help")
            v.setProperty("role", "stat")
            col.addWidget(v)
            col.addWidget(name)
            row.addLayout(col, 1)
            self.stats[key] = (v, name)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 18, 24, 20)
        lay.setSpacing(14)
        lay.addWidget(self.head)
        lay.addWidget(self.bar)
        lay.addWidget(self.chart, 1)
        lay.addWidget(self.strip)
        start.setFocus()            # only now is the button part of this window
        self._tick = QTimer(self)
        self._tick.timeout.connect(self._draw)
        self._tick.start(30_000)
        self.restyle()

    def restyle(self) -> None:
        look = style.costume(self.cfg)
        c = {"wizard": style.WIZARD, "hero": style.HERO}.get(look) or style.colors(self.cfg)
        self.colors = self.head.colors = c
        self.head.costume = look
        style.dress(self, c, dialog=False)
        for h in HOURS:
            self.group.button(h).setText(tr("hours_short", n=h))
        for key, (_, name) in self.stats.items():
            name.setText(tr(key))
        self._draw()

    def paintEvent(self, _e) -> None:  # noqa: N802 — a plain QWidget does not paint its own style sheet
        QPainter(self).fillRect(self.rect(), QColor(self.colors.surface))

    def _range(self, hours: int) -> None:
        self.hours_changed.emit(hours)
        self._draw()

    def set_data(self, r: Reading | None, state: str, name: str, points: list[Point], message: str = "") -> None:
        self.points = points
        h = self.head
        h.reading, h.state, h.name, h.message, h.unit = r, state, name, message, self.cfg["unit"]
        self._draw()

    def _draw(self) -> None:
        hours, unit = self.group.checkedId(), self.cfg["unit"]
        points = [p for p in self.points if p[0] >= time.time() - hours * 3600]
        self.chart.set_data(points, hours, unit, *limits(self.cfg), self.colors)
        # the summary is measured against the day's target, whatever the hour
        s = summarize(points, float(self.cfg["low"]), float(self.cfg["high"]))
        texts = ("–",) * 4 if not s else (tr("percent", n=s.in_range),
                                          *(value_text(v, unit) for v in (s.average, s.lowest, s.highest)))
        for (v, _), t in zip(self.stats.values(), texts):
            v.setText(t)
        self.head.update()
