"""The always-on-top glucose window.

It shows the active person large, with the last three hours under the value, and everyone else as
thin rows underneath. Rows are clickable: clicking one makes that person the big number, which is
the thing you actually want when a child's value is the one that just went red. Clicking anywhere
else opens the curve and the summary.

In the Wizard and Hero themes the window takes the theme's scene. The pictures never say anything
about the glucose: value, arrow and time are the window's own text and the curve is drawn from the
readings. An urgent low has no scene and no costume at all.
"""

from __future__ import annotations

import time

from PySide6.QtCore import QPoint, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QGuiApplication, QLinearGradient, QMouseEvent, QPainter, QPen
from PySide6.QtWidgets import QApplication, QWidget

from ..alerts import limits, snoozed
from ..i18n import age_text, tr
from ..sources import Point, Reading
from . import style
from .curve import draw_curve, draw_stars
from .style import BOLD, DEMI, font

# what the tray icon is filled with; the window takes its colours from the palette
STATE_COLORS = {
    "ok": QColor("#12855A"),
    "high": QColor("#A96A00"),
    "low": QColor("#C3252C"),
    "urgent_low": QColor("#94141B"),
    "stale": QColor("#6A7181"),
    "error": QColor("#6A7181"),
    "connecting": QColor("#6A7181"),
}
SIZES = {"small": 0.8, "medium": 1.0, "large": 1.35}
WIDTH, HEAD, HEAD_NAMED, CURVE = 248, 82, 96, 60       # the plain window
SCENE_W, SCENE_H = 300, 140                            # a themed one, in the drawings' proportions
ROW_H = 25
# top and bottom of each scene's ground, as on the phone
GROUND = {"potion": ("#4A2A20", "#22130F"), "stars": ("#20366B", "#0C1530"),
          "tower": ("#46315F", "#171029"), "city": ("#2C468C", "#14204A")}
URGENT_GROUND = ("#3E1010", "#1E0707")
LEFT = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
RIGHT = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter


class GlucoseWidget(QWidget):
    moved = Signal(int, int)
    clicked = Signal()
    context_menu = Signal(QPoint)
    person_clicked = Signal(str)     # person id of a clicked row

    def __init__(self, cfg):
        super().__init__(None)
        self.cfg = cfg
        self.reading: Reading | None = None
        self.state = "connecting"
        self.message = tr("connecting")
        self.title = ""                 # the active person's name, shown only when there are others
        self.points: list[Point] = []
        self.delta: float | None = None
        self.rows: list[dict] = []      # [{id, name, text, trend, state}]
        self._row_rects: list[tuple[QRectF, str]] = []
        self._press: QPoint | None = None
        self._drag: QPoint | None = None
        self._moved_while_down = False
        self._flash = False
        self._flash_timer = QTimer(self)
        self._flash_timer.timeout.connect(self._toggle_flash)
        self._tick = QTimer(self)
        self._tick.timeout.connect(self.update)
        self._tick.start(10_000)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setWindowTitle("GlucoPop")
        self.apply_config()

    # ------------------------------------------------------------------ config
    def _visible_rows(self) -> list[dict]:
        from ..config import ROWS_SHOWN
        return self.rows[:ROWS_SHOWN] if self.cfg.get("show_others", True) else []

    def apply_config(self) -> None:
        flags = Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool
        if self.cfg["always_on_top"]:
            flags |= Qt.WindowType.WindowStaysOnTopHint
        visible = self.isVisible()
        self.setWindowFlags(flags)
        self.setWindowOpacity(float(self.cfg["opacity"]))
        self.scale = SIZES.get(self.cfg["size"], 1.0)
        self._resize()
        self._place()
        if visible:
            self.show()
        self.update()

    def _place(self) -> None:
        """Where it was left, moved only as far as needed to be on a screen that is still there."""
        pos = self.cfg.get("pos")
        screen = (QGuiApplication.screenAt(QPoint(*pos)) if pos else None) or QGuiApplication.primaryScreen()
        if not screen:
            return
        area = screen.availableGeometry()
        if pos:
            self.move(min(max(area.left(), pos[0]), area.right() - self.width()),
                      min(max(area.top(), pos[1]), area.bottom() - self.height()))
        else:
            self.move(area.right() - self.width() - 24, area.top() + 24)

    def _head(self) -> tuple[int, int]:
        """(width, height) of everything above the rows, before scaling."""
        if style.scene(self.cfg):
            return SCENE_W, SCENE_H
        named = HEAD_NAMED if self.title else HEAD
        return WIDTH, named + (CURVE if self.cfg.get("show_curve", True) else 0)

    def _resize(self) -> None:
        w, h = self._head()
        n = len(self._visible_rows())
        size = (round(w * self.scale), round((h + (ROW_H * n + 6 if n else 0)) * self.scale))
        if (self.width(), self.height()) != size:
            self.setFixedSize(*size)

    # ------------------------------------------------------------------ data
    def set_reading(self, r: Reading, state: str, title: str = "", points: list[Point] | None = None,
                    delta: float | None = None) -> None:
        self.reading, self.state, self.title, self.message = r, state, title, ""
        self.points, self.delta = points or [], delta
        self.setAccessibleName(f"{title} {r.value_text(self.cfg['unit'])} {self.cfg['unit']} {age_text(r.age_seconds)}".strip())
        if state == "urgent_low":
            if not self._flash_timer.isActive():
                self._flash_timer.start(700)
        else:
            self._flash_timer.stop()
            self._flash = False
        self._resize()
        self.update()

    def clear(self) -> None:
        self.reading, self.points, self.delta = None, [], None
        self.state, self.message = "connecting", tr("connecting")
        self._flash_timer.stop()
        self._flash = False
        self._resize()
        self.update()

    def set_rows(self, rows: list[dict]) -> None:
        self.rows = rows
        self._resize()
        self.update()

    def set_error(self, msg: str) -> None:
        self.message = msg
        if self.reading is None:
            self.state = "error"
        self.update()

    def _toggle_flash(self) -> None:
        self._flash = not self._flash
        self.update()

    # ------------------------------------------------------------------ paint
    def _footer(self, say_stale: bool = True) -> str:
        parts = [age_text(self.reading.age_seconds)]
        if self.message:
            parts.append(self.message)
        elif self.state == "stale" and say_stale:
            parts.append(tr("st_stale"))
        elif snoozed(self.cfg):
            parts.append(tr("s_snoozed_short", time=time.strftime("%H:%M", time.localtime(self.cfg["snooze_until"]))))
        return "  ·  ".join(parts)

    def paintEvent(self, _ev) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing
                         | QPainter.RenderHint.SmoothPixmapTransform)
        s = self.scale
        w, h = self._head()
        rect = QRectF(self.rect()).adjusted(.5, .5, -.5, -.5)
        shape = style.rounded(rect, 16 * s)
        scene = style.scene(self.cfg)
        urgent = self.state == "urgent_low"
        c = style.DARK if scene or urgent else style.colors(self.cfg)
        color = style.state_color(c, self.state)
        fg, muted = QColor(c.label), QColor(c.label2)
        if scene:
            muted = QColor(255, 255, 255, 190)

        p.setClipPath(shape)
        if urgent:
            top, bottom = (QColor(x) for x in URGENT_GROUND)
            if self._flash:
                top = bottom = QColor(c.urgent)
                color = fg = muted = QColor("#FFFFFF")
            self._fill(p, rect, top, bottom)
        elif scene:
            self._fill(p, rect, *(QColor(x) for x in GROUND[scene]))
            self._scene(p, scene, QRectF(0, 0, w * s, h * s))
        else:
            p.fillRect(rect, QColor(c.surface))
        self._head_text(p, w, h, scene, color, fg, muted, c)
        self._rows(p, w, h, fg, muted, QColor(255, 255, 255, 30) if scene or urgent else QColor(c.separator), c)
        p.setClipping(False)
        p.setPen(QPen(QColor(255, 255, 255, 26) if scene or urgent else QColor(c.separator), 1))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(shape)

    @staticmethod
    def _fill(p: QPainter, rect: QRectF, top: QColor, bottom: QColor) -> None:
        g = QLinearGradient(rect.topLeft(), QPointF(rect.left() + rect.width() / 2, rect.bottom()))
        g.setColorAt(0, top)
        g.setColorAt(1, bottom)
        p.fillRect(rect, g)

    def _scene(self, p: QPainter, scene: str, box: QRectF) -> None:
        s = self.scale
        if scene == "city":                       # its halftone sky: rows of dots, smaller in each
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(143, 178, 255, 33))
            for row in range(11):
                r = 3.2 * s * (1 - row / 11)
                x = (row % 2) * 5 * s
                while x < box.width() + r:
                    p.drawEllipse(QPointF(x, row * 8 * s), r, r)
                    x += 10 * s
        pm = style.picture(f"{scene}_{style.mood(self.state)}")
        if not pm.isNull():
            p.drawPixmap(box, pm, QRectF(pm.rect()))

    def _text(self, p: QPainter, box: QRectF, text: str, f, color: QColor, align=LEFT) -> None:
        p.setFont(f)
        p.setPen(color)
        p.drawText(box, align, p.fontMetrics().elidedText(text, Qt.TextElideMode.ElideRight, int(box.width())))

    def _head_text(self, p: QPainter, w: int, h: int, scene: str, color: QColor, fg: QColor, muted: QColor, c) -> None:
        s = self.scale
        unit = self.cfg["unit"]
        r = self.reading

        def box(x: float, y: float, bw: float, bh: float) -> QRectF:
            return QRectF(x * s, y * s, bw * s, bh * s)

        x0 = 16
        if r is None:
            self._text(p, box(x0, 10, w - 32, 40), "--", font(36 * s, BOLD), fg)
            p.setFont(font(12 * s))
            p.setPen(muted)
            flags = Qt.TextFlag.TextWordWrap | Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop
            p.drawText(box(x0, 54, w - 32, h - 58), flags, self.message or tr("connecting"))
            return

        y = 8.0
        if self.title and not scene:
            self._text(p, box(x0, 9, w - 100, 16), self.title, font(12 * s, DEMI), muted)
            y = 23.0
        if scene:
            y = 5.0                   # everything a little higher, so nothing reaches the scene
        p.setFont(font((35 if scene else 38) * s, BOLD))
        value = r.value_text(unit)
        vw = p.fontMetrics().horizontalAdvance(value)
        p.setPen(color)
        p.drawText(QRectF(x0 * s, y * s, vw + 4, 42 * s), LEFT, value)
        aw = style.draw_arrow(p, r.trend if self.state != "stale" else "NONE", x0 * s + vw + 8 * s, (y + 22) * s, 20 * s, color)

        delta = ""
        if self.cfg["show_delta"] and self.delta is not None and self.state != "stale":
            delta = f"{self.delta:+.0f}" if unit == "mg/dL" else f"{self.delta / 18.0:+.1f}"

        low, high = limits(self.cfg)
        if scene:
            # beside the scene the text is a short column, as on the phone
            if self.title:
                self._text(p, box(x0, 45, 116, 15), self.title, font(12 * s, DEMI), fg)
            under = 59 if self.title else 45
            stale = self.state == "stale"
            self._text(p, box(x0, under, 116, 14), tr("st_stale") if stale else f"{unit}  {delta}".strip(), font(11 * s), muted)
            self._text(p, box(x0, under + 14, 122 if self.state != "urgent_low" else w - 32, 14), self._footer(not stale), font(11 * s), muted)
            if not self.cfg.get("show_curve", True):
                return
            if self.state == "urgent_low":
                draw_curve(p, box(132, 14, w - 146, h - 28), self.points, low, high, color, QColor(c.green), s)
            elif scene == "stars":
                draw_stars(p, box(140, 10, w - 152, 100), self.points, low, high, color, s)
            else:
                left = max(150 if scene == "tower" else 134, x0 + (vw + aw) / s + 18)     # ">22.2 ↗" is wide
                draw_curve(p, box(left, 14, w - 14 - left, 46), self.points, low, high, color, QColor(c.green), s, band_alpha=46)
            return

        self._text(p, box(w - 86, y + 6, 70, 16), unit, font(12 * s), muted, RIGHT)
        self._text(p, box(w - 86, y + 23, 70, 16), delta, font(13 * s, DEMI), fg, RIGHT)
        self._text(p, box(x0, y + 44, w - 32, 18), self._footer(), font(12 * s), muted)
        if self.cfg.get("show_curve", True):
            draw_curve(p, box(x0, h - CURVE + 1, w - 32, CURVE - 13), self.points, low, high, color, QColor(c.green), s)

    def _rows(self, p: QPainter, w: int, h: int, fg: QColor, muted: QColor, rule: QColor, c) -> None:
        self._row_rects = []
        rows = self._visible_rows()
        if not rows:
            return
        s = self.scale
        if style.scene(self.cfg) and self.state != "urgent_low":
            p.fillRect(QRectF(0, h * s, w * s, self.height()), QColor(0, 0, 0, 70))
        p.setPen(QPen(rule, 1))
        p.drawLine(QPointF(0, h * s), QPointF(w * s, h * s))
        y = h + 3
        for row in rows:
            self._row_rects.append((QRectF(0, y * s, w * s, ROW_H * s), row["id"]))
            col = style.state_color(c, row["state"]) if not self._flash else QColor("#FFFFFF")
            self._text(p, QRectF(16 * s, y * s, (w - 116) * s, ROW_H * s), row["name"], font(13 * s), fg)
            p.setFont(font(14 * s, DEMI))
            vw = p.fontMetrics().horizontalAdvance(row["text"])
            aw = 13 * s if row.get("trend") in style.ARROWS else 0
            x = (w - 38) * s - vw
            p.setPen(col)
            p.drawText(QRectF(x, y * s, vw + 2, ROW_H * s), LEFT, row["text"])
            if aw:
                style.draw_arrow(p, row["trend"].replace("Double", "Single"), (w - 32) * s, (y + ROW_H / 2) * s, aw, col)
            y += ROW_H

    # ------------------------------------------------------------------ mouse
    def mousePressEvent(self, e: QMouseEvent) -> None:  # noqa: N802
        if e.button() == Qt.MouseButton.LeftButton:
            self._press = e.globalPosition().toPoint()
            self._drag = self._press - self.frameGeometry().topLeft()
            self._moved_while_down = False
        elif e.button() == Qt.MouseButton.RightButton:
            self.context_menu.emit(e.globalPosition().toPoint())

    def mouseMoveEvent(self, e: QMouseEvent) -> None:  # noqa: N802
        if self._drag is None or not e.buttons() & Qt.MouseButton.LeftButton:
            return
        at = e.globalPosition().toPoint()
        # a hand that shakes a pixel while clicking is still clicking
        if self._moved_while_down or (at - self._press).manhattanLength() >= QApplication.startDragDistance():
            self._moved_while_down = True
            self.move(at - self._drag)

    def mouseReleaseEvent(self, e: QMouseEvent) -> None:  # noqa: N802
        if e.button() != Qt.MouseButton.LeftButton or self._drag is None:
            return
        self._drag = None
        if self._moved_while_down:
            self.moved.emit(self.x(), self.y())
            return
        for band, pid in self._row_rects:
            if band.contains(e.position()):
                self.person_clicked.emit(pid)
                return
        self.clicked.emit()
