"""Colours, type and the pieces every window is made of: the phone app's palette and grouped cards."""

from __future__ import annotations

from dataclasses import dataclass, replace
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QGuiApplication, QPainter, QPainterPath, QPalette, QPen, QPixmap
from PySide6.QtWidgets import (QAbstractButton, QApplication, QFrame, QHBoxLayout, QLabel, QSizePolicy, QVBoxLayout,
                               QWidget)

HERE = Path(__file__).resolve().parent
ART = HERE.parent / "art"
ICONS = HERE / "icons"


@dataclass(frozen=True)
class Colors:
    dark: bool
    bg: str
    surface: str
    fill: str
    label: str
    label2: str
    label3: str
    separator: str
    accent: str
    green: str
    amber: str
    red: str
    urgent: str
    on_accent: str


LIGHT = Colors(False, "#F4F5F7", "#FFFFFF", "#EDEEF2", "#0B0C0F", "#6A7181", "#7E8696", "#E2E4EA", "#2F5FA8",
               "#12855A", "#A96A00", "#C3252C", "#94141B", "#FFFFFF")
DARK = Colors(True, "#0A0B0E", "#14161B", "#22252D", "#F7F8FA", "#9BA3B2", "#7C8494", "#24272F", "#7BA6F0",
              "#35D08A", "#F0A93B", "#FF5A57", "#FF3B30", "#06122B")
# Only the surfaces and the accent differ from DARK: the glucose colours mean the same everywhere.
WIZARD = replace(DARK, bg="#0C2A25", surface="#11302A", fill="#1C443C", label2="#A9BCB3", label3="#8CA399",
                 separator="#28493F", accent="#EDBE62", on_accent="#2A1D05")
HERO = replace(DARK, bg="#182650", surface="#1C2B57", fill="#2A3C72", label2="#B2BEDD", label3="#98A6CB",
               separator="#33457A", accent="#FFD23F", on_accent="#241C00")


def system_dark() -> bool:
    return QGuiApplication.styleHints().colorScheme() == Qt.ColorScheme.Dark


def colors(cfg) -> Colors:
    """The person's light or dark. The special themes dress the glucose windows, not the settings."""
    theme = cfg.get("theme", "dark")
    return DARK if theme == "dark" or (theme == "system" and system_dark()) else LIGHT


def costume(cfg) -> str:
    """'', 'wizard' or 'hero'; none when the drawings are not there."""
    c = cfg.get("costume") or ""
    return c if c in ("wizard", "hero") and ART.is_dir() else ""


def scene(cfg) -> str:
    c = costume(cfg)
    if c == "hero":
        return "city"
    s = cfg.get("scene")
    return (s if s in ("potion", "stars", "tower") else "potion") if c else ""


def state_color(c: Colors, state: str) -> QColor:
    return QColor({"ok": c.green, "high": c.amber, "low": c.red, "urgent_low": c.urgent}.get(state, c.label3))


def mood(state: str) -> str:
    return state if state in ("ok", "high", "low") else "urgent" if state == "urgent_low" else "stale"


_pictures: dict[str, QPixmap] = {}


def picture(name: str) -> QPixmap:
    if name not in _pictures:
        _pictures[name] = QPixmap(str(ART / f"{name}.png"))
    return _pictures[name]


def font(px: float, weight: QFont.Weight = QFont.Weight.Normal) -> QFont:
    f = QFont()
    f.setFamilies(["Segoe UI", ".AppleSystemUIFont", "Inter", "Noto Sans"])
    f.setPixelSize(max(1, round(px)))
    f.setWeight(weight)
    return f


BOLD, DEMI = QFont.Weight.Bold, QFont.Weight.DemiBold

ARROWS = {"DoubleUp": (90, 2), "SingleUp": (90, 1), "FortyFiveUp": (45, 1), "Flat": (0, 1),
          "FortyFiveDown": (-45, 1), "SingleDown": (-90, 1), "DoubleDown": (-90, 2)}


def draw_arrow(p: QPainter, trend: str, x: float, cy: float, size: float, color: QColor) -> float:
    """The trend arrow, drawn rather than typed so it looks the same on every computer. Returns the
    width it took, 0 for no arrow."""
    if trend not in ARROWS:
        return 0.0
    angle, count = ARROWS[trend]
    p.save()
    p.setPen(QPen(color, max(1.4, size * 0.13), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    for i in range(count):
        p.save()
        p.translate(x + size / 2 + i * size * 0.74, cy)
        p.rotate(-angle)
        h = size * 0.42
        p.drawLine(QPointF(-h, 0), QPointF(h, 0))
        p.drawPolyline([QPointF(h - size * 0.3, -size * 0.3), QPointF(h, 0), QPointF(h - size * 0.3, size * 0.3)])
        p.restore()
    p.restore()
    return size + (count - 1) * size * 0.74


# ---------------------------------------------------------------------------- windows

_worn = DARK


def worn() -> Colors:
    """The colours of the dialog that is open, for the controls that draw themselves: under a style
    sheet Qt does not hand them the dialog's palette."""
    return _worn


def dress(w: QWidget, c: Colors, dialog: bool = True) -> None:
    """Gives a window the app's colours."""
    global _worn
    if dialog:
        _worn = c
    pal = QPalette()
    for role, col in ((QPalette.ColorRole.Window, c.bg), (QPalette.ColorRole.Base, c.surface),
                      (QPalette.ColorRole.AlternateBase, c.fill), (QPalette.ColorRole.Button, c.fill),
                      (QPalette.ColorRole.Text, c.label), (QPalette.ColorRole.WindowText, c.label),
                      (QPalette.ColorRole.ButtonText, c.label), (QPalette.ColorRole.Highlight, c.accent),
                      (QPalette.ColorRole.HighlightedText, c.on_accent), (QPalette.ColorRole.PlaceholderText, c.label3),
                      (QPalette.ColorRole.ToolTipBase, c.surface), (QPalette.ColorRole.ToolTipText, c.label),
                      (QPalette.ColorRole.Mid, c.label2), (QPalette.ColorRole.Link, c.accent)):
        pal.setColor(role, QColor(col))
    for role in (QPalette.ColorRole.Text, QPalette.ColorRole.WindowText, QPalette.ColorRole.ButtonText):
        pal.setColor(QPalette.ColorGroup.Disabled, role, QColor(c.label3))
    w.setPalette(pal)
    w.setFont(font(14))
    shade = "dark" if c.dark else "light"
    icon = lambda n: (ICONS / f"{n}-{shade}.png").as_posix()  # noqa: E731
    w.setStyleSheet(f"""
        QDialog, QScrollArea, QScrollArea > QWidget > QWidget#page {{ background: {c.bg}; }}
        QLabel {{ color: {c.label}; background: transparent; font-size: 14px; }}
        QLabel[role="help"] {{ color: {c.label2}; font-size: 12px; }}
        QLabel[role="head"] {{ color: {c.label2}; font-size: 12px; font-weight: 600; }}
        QLabel[role="error"] {{ color: {c.red}; font-size: 12px; }}
        QLabel[role="title"] {{ font-size: 22px; font-weight: 700; }}
        QFrame#card {{ background: {c.surface}; border: 1px solid {c.separator}; border-radius: 12px; }}
        QFrame#rule {{ background: {c.separator}; border: none; }}
        QLineEdit, QComboBox, QAbstractSpinBox {{ background: {c.fill}; color: {c.label}; border: 1px solid {c.fill};
            border-radius: 8px; padding: 6px 10px; min-height: 20px; font-size: 14px; selection-background-color: {c.accent};
            selection-color: {c.on_accent}; }}
        QLineEdit:focus, QComboBox:focus, QAbstractSpinBox:focus {{ border-color: {c.accent}; }}
        QComboBox::drop-down {{ border: none; width: 26px; }}
        QComboBox::down-arrow {{ image: url({icon("down")}); width: 14px; height: 14px; }}
        QComboBox QAbstractItemView {{ background: {c.surface}; color: {c.label}; border: 1px solid {c.separator};
            selection-background-color: {c.fill}; selection-color: {c.label}; outline: 0; padding: 4px; }}
        QAbstractSpinBox::up-button, QAbstractSpinBox::down-button {{ border: none; background: transparent; width: 22px; }}
        QAbstractSpinBox::up-arrow {{ image: url({icon("up")}); width: 12px; height: 12px; }}
        QAbstractSpinBox::down-arrow {{ image: url({icon("down")}); width: 12px; height: 12px; }}
        QPushButton {{ background: {c.fill}; color: {c.label}; border: 1px solid {c.fill}; border-radius: 8px;
            padding: 7px 16px; min-height: 20px; font-size: 14px; }}
        QPushButton:hover {{ border-color: {c.label3}; }}
        QPushButton:focus {{ border-color: {c.accent}; }}
        QPushButton:disabled {{ color: {c.label3}; border-color: {c.fill}; }}
        QPushButton:default, QPushButton[role="primary"] {{ background: {c.accent}; color: {c.on_accent};
            border-color: {c.accent}; font-weight: 600; }}
        QPushButton:default:disabled {{ background: {c.fill}; color: {c.label3}; border-color: {c.fill}; }}
        QPushButton[role="nav"] {{ background: transparent; border: 1px solid transparent; text-align: left;
            padding: 8px 12px; }}
        QPushButton[role="nav"]:hover {{ background: {c.fill}; }}
        QPushButton[role="nav"]:checked {{ background: {c.fill}; font-weight: 600; }}
        QPushButton[role="nav"]:focus {{ border-color: {c.accent}; }}
        QWidget#segments {{ background: {c.fill}; border-radius: 9px; }}
        QPushButton[role="segment"] {{ background: transparent; border: 1px solid transparent; border-radius: 7px;
            color: {c.label2}; padding: 4px 8px; font-size: 13px; }}
        QPushButton[role="segment"]:checked {{ background: {c.surface}; color: {c.label}; font-weight: 600; }}
        QPushButton[role="segment"]:focus {{ border-color: {c.accent}; }}
        QLabel[role="stat"] {{ font-size: 20px; font-weight: 700; }}
        QPushButton[role="danger"] {{ background: transparent; border-color: transparent; color: {c.red}; }}
        QPushButton[role="danger"]:disabled {{ color: {c.label3}; }}
        QListWidget {{ background: transparent; border: none; outline: 0; }}
        QListWidget::item {{ padding: 9px 10px; border-radius: 8px; color: {c.label}; }}
        QListWidget::item:selected {{ background: {c.fill}; color: {c.label}; }}
        QSlider::groove:horizontal {{ height: 4px; border-radius: 2px; background: {c.fill}; }}
        QSlider::sub-page:horizontal {{ background: {c.accent}; border-radius: 2px; }}
        QSlider::handle:horizontal {{ background: {c.accent}; width: 18px; height: 18px; margin: -7px 0; border-radius: 9px; }}
        QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
        QScrollBar::handle:vertical {{ background: {c.separator}; border-radius: 3px; min-height: 30px; }}
        QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{ background: none; height: 0; }}
        QToolTip {{ background: {c.surface}; color: {c.label}; border: 1px solid {c.separator}; padding: 6px; }}
    """)
    if QApplication.platformName() == "windows":
        QTimer.singleShot(0, lambda: _title_bar(w, c.dark))


def _title_bar(w: QWidget, dark: bool) -> None:
    """A dark window with a white title bar looks broken; Windows will draw a dark one if asked."""
    try:
        import ctypes
        value = ctypes.c_int(int(dark))
        ctypes.windll.dwmapi.DwmSetWindowAttribute(int(w.winId()), 20, ctypes.byref(value), 4)  # type: ignore[attr-defined]
    except Exception:  # noqa: BLE001 — decoration only
        pass


def label(text: str, role: str = "", wrap: bool = False) -> QLabel:
    lb = QLabel(text)
    if role:
        lb.setProperty("role", role)
    lb.setWordWrap(wrap)
    return lb


class Switch(QAbstractButton):
    """An on/off switch. A checkbox to the keyboard and to a screen reader."""

    def __init__(self, on: bool = False, name: str = "", parent=None):
        super().__init__(parent)
        self.setCheckable(True)
        self.setChecked(on)
        self.setAccessibleName(name)
        self.setFixedSize(44, 26)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def paintEvent(self, _e) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        c, on = worn(), self.isChecked()
        p.setPen(Qt.PenStyle.NoPen if on else QPen(QColor(c.label3), 1))
        p.setBrush(QColor(c.accent if on else c.fill))
        r = QRectF(self.rect()).adjusted(2.5, 2.5, -2.5, -2.5)
        p.drawRoundedRect(r, r.height() / 2, r.height() / 2)
        if self.hasFocus():
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(QColor(c.label), 1))
            p.drawRoundedRect(QRectF(self.rect()).adjusted(.5, .5, -.5, -.5), 12.5, 12.5)
        d = r.height() - 5
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(c.on_accent if on else c.label2))
        p.drawEllipse(QRectF(r.right() - d - 2.5 if on else r.left() + 2.5, r.top() + 2.5, d, d))


class Card(QWidget):
    """A titled group of rows on one surface, with a line of help under it."""

    def __init__(self, title: str = "", help_text: str = "", parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        if title:
            head = label(title, "head")
            head.setContentsMargins(14, 0, 14, 0)
            lay.addWidget(head)
        self.frame = QFrame(objectName="card")
        self.rows = QVBoxLayout(self.frame)
        self.rows.setContentsMargins(14, 4, 14, 4)
        self.rows.setSpacing(0)
        lay.addWidget(self.frame)
        self.help = label(help_text, "help", True)
        self.help.setContentsMargins(14, 0, 14, 0)
        self.help.setVisible(bool(help_text))
        lay.addWidget(self.help)

    def _rule(self) -> QFrame | None:
        if not self.rows.count():
            return None
        rule = QFrame(objectName="rule")
        rule.setFixedHeight(1)
        self.rows.addWidget(rule)
        return rule

    def row(self, text: str, control: QWidget, help_text: str = "", stretch: bool = False) -> QWidget:
        rule = self._rule()
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 8, 0, 8)
        h.setSpacing(16)
        texts = QVBoxLayout()
        texts.setSpacing(2)
        lb = label(text, wrap=True)
        lb.setBuddy(control)
        texts.addWidget(lb)
        if help_text:
            texts.addWidget(label(help_text, "help", True))
        h.addLayout(texts, 1)
        h.addWidget(control, 1 if stretch else 0)
        if not control.accessibleName():
            control.setAccessibleName(text)
        self.rows.addWidget(w)
        w.rule = rule                       # hidden along with the row
        return w

    def full(self, control: QWidget) -> None:
        self._rule()
        self.rows.addWidget(control)


def show_row(row: QWidget, on: bool) -> None:
    row.setVisible(on)
    if getattr(row, "rule", None):
        row.rule.setVisible(on)


def page(*widgets: QWidget, margin: int = 20) -> QWidget:
    w = QWidget(objectName="page")
    lay = QVBoxLayout(w)
    lay.setContentsMargins(margin, margin and 18, margin or 8, 18)
    lay.setSpacing(18)
    for x in widgets:
        lay.addWidget(x)
    lay.addStretch(1)
    w.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred)
    return w


def rounded(rect: QRectF, r: float) -> QPainterPath:
    path = QPainterPath()
    path.addRoundedRect(rect, r, r)
    return path
