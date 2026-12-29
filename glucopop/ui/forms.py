"""Reusable form widgets: dynamic credential form + widget settings form."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import QRectF, Qt, QThread, QTime, Signal
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPen
from PySide6.QtWidgets import (QAbstractButton, QButtonGroup, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QGridLayout,
                               QHBoxLayout, QLabel, QLineEdit, QListWidget, QMessageBox, QPushButton, QScrollArea,
                               QSlider, QSpinBox, QStackedWidget, QTimeEdit, QVBoxLayout, QWidget)

from .. import sources
from ..core import error_text
from ..i18n import LANGUAGES, age_text, tr
from ..sources import Field
from . import style
from .style import Card, Switch, show_row


class TestThread(QThread):
    done = Signal(bool, str, object)

    def __init__(self, source_id: str, cfg: dict):
        super().__init__()
        self.source_id, self.cfg = source_id, cfg

    def run(self) -> None:
        try:
            src = sources.create(self.source_id, self.cfg)
            src.connect()
            r = src.latest()
            self.done.emit(True, "", r)
        except Exception as e:  # noqa: BLE001
            self.done.emit(False, error_text(e), None)


class CredentialForm(QWidget):
    """Builds inputs from a Source's Field list; offers a 'test connection' button."""

    tested = Signal(bool)

    def __init__(self, unit_getter=lambda: "mg/dL", parent=None):
        super().__init__(parent)
        self.unit_getter = unit_getter
        self.source_id = ""
        self.inputs: dict[str, QWidget] = {}
        self.fields: list[Field] = []
        self.ok = False
        self._thread: TestThread | None = None
        # Medtronic: what signing in filled in (account, role, whom it follows) — never typed
        self._cl: dict[str, str] | None = None
        self._cl_patients: list[dict] = []

        self.card: Card | None = None
        self.rows: dict[str, QWidget] = {}
        self.test_btn = QPushButton(tr("wz_test"))
        self.test_btn.setAutoDefault(False)
        self.test_btn.clicked.connect(self.run_test)
        self.status = QLabel("")
        self.status.setWordWrap(True)
        self.status.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        row = QHBoxLayout()
        row.setSpacing(14)
        row.addWidget(self.test_btn, 0, Qt.AlignmentFlag.AlignTop)
        row.addWidget(self.status, 1)
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(0, 0, 0, 0)
        self.lay.setSpacing(14)
        self.lay.addLayout(row)

    # ------------------------------------------------------------------ build
    def set_source(self, source_id: str, values: dict[str, Any] | None = None) -> None:
        self.source_id = source_id
        self.ok = False
        self.status.setText("")
        self.test_btn.setEnabled(True)
        self._cl = None
        self._cl_patients = []
        if self.card is not None:
            self.card.setParent(None)
            self.card.deleteLater()
        self.card = Card(sources.SOURCE_INFO[source_id]["title"], tr(sources.SOURCE_INFO[source_id]["desc"]))
        self.lay.insertWidget(0, self.card)
        self.inputs.clear()
        self.rows.clear()
        cls = sources.SOURCES[source_id]
        self.fields = cls.fields
        values = values or {}
        for f in self.fields:
            w: QWidget
            if f.kind == "choice":
                cb = QComboBox()
                for val, key in f.choices:
                    cb.addItem(tr(key), val)
                idx = cb.findData(values.get(f.key, f.default))
                cb.setCurrentIndex(max(0, idx))
                cb.currentIndexChanged.connect(self._invalidate)
                w = cb
            else:
                le = QLineEdit(str(values.get(f.key, f.default) or ""))
                if f.kind == "password":
                    le.setEchoMode(QLineEdit.EchoMode.Password)
                if f.kind == "url":
                    le.setPlaceholderText("https://…")
                le.textChanged.connect(self._invalidate)
                w = le
            label = tr(f.label_key) + ("" if f.required else f"  ({tr('optional')})")
            self.rows[f.key] = self.card.row(label, w, tr(f.help_key) if f.help_key else "", stretch=f.kind != "choice")
            self.inputs[f.key] = w
        # medtrum: show/hide follow_user depending on type
        if source_id == "medtrum":
            self._medtrum_toggle()
            self.inputs["account_type"].currentIndexChanged.connect(self._medtrum_toggle)
        if source_id == "carelink":
            self._carelink_setup(values)

    # ------------------------------------------------------------------ Medtronic
    def _carelink_setup(self, values: dict[str, Any]) -> None:
        """No username or password to type: signing in on Medtronic's page fills in the account,
        whether it is the patient's own or a care partner's, and whom it follows."""
        self._cl = {k: str(values.get(k) or "") for k in ("username", "role", "patient")}
        self.cl_btn = QPushButton(tr("cl_login_again") if self._cl["username"] else tr("cl_login"))
        self.cl_btn.clicked.connect(self._carelink_login)
        self.cl_who = QLabel(tr("cl_signed_in", user=self._cl["username"]) if self._cl["username"] else "")
        self.cl_who.setProperty("role", "help")
        self.cl_patient = QComboBox()
        self.cl_patient.currentIndexChanged.connect(self._carelink_patient)
        box = QWidget()
        line = QHBoxLayout(box)
        line.setContentsMargins(0, 10, 0, 10)
        line.addWidget(self.cl_btn)
        line.addWidget(self.cl_who, 1)
        self.card.full(box)
        self.rows["cl_patient"] = self.card.row(tr("cl_patient"), self.cl_patient)
        self._carelink_show_patients(False)
        # the region is part of the sign-in: moving it undoes the sign-in
        self.inputs["region"].currentIndexChanged.connect(self._carelink_region)
        self.test_btn.setEnabled(bool(self._cl["username"]))

    def _carelink_show_patients(self, show: bool) -> None:
        show_row(self.rows["cl_patient"], show)

    def _carelink_login(self) -> None:
        from .carelink_login import sign_in
        who, err = sign_in(self.inputs["region"].currentData(), self)
        if err:
            self._say(err, bad=True)
            return
        if not who:
            return          # the window was closed: a change of mind, not an error
        self._cl = {"username": who["username"], "role": who["role"], "patient": who["patients"][0]["username"]}
        self._cl_patients = who["patients"]
        self.cl_btn.setText(tr("cl_login_again"))
        self.cl_who.setText(tr("cl_signed_in", user=who["username"]))
        self.cl_patient.blockSignals(True)
        self.cl_patient.clear()
        for p in who["patients"]:
            self.cl_patient.addItem(p["name"], p["username"])
        self.cl_patient.blockSignals(False)
        self._carelink_show_patients(who["role"] == "carepartner" and len(who["patients"]) > 1)
        self.test_btn.setEnabled(True)
        self._invalidate()
        self.run_test()

    def _carelink_patient(self, *_a) -> None:
        if self._cl is not None and self.cl_patient.currentData():
            self._cl["patient"] = self.cl_patient.currentData()
            self._invalidate()
            self.run_test()

    def _carelink_region(self, *_a) -> None:
        self._cl = {"username": "", "role": "", "patient": ""}
        self._cl_patients = []
        self.cl_btn.setText(tr("cl_login"))
        self.cl_who.setText("")
        self._carelink_show_patients(False)
        self.test_btn.setEnabled(False)

    def _medtrum_toggle(self) -> None:
        show_row(self.rows["follow_user"], self.inputs["account_type"].currentData() == "follow")

    def _invalidate(self, *_a) -> None:
        if self.ok:
            self.ok = False
            self.status.setText("")
            self.tested.emit(False)

    # ------------------------------------------------------------------ values
    def values(self) -> dict[str, Any]:
        out: dict[str, Any] = {}
        for f in self.fields:
            w = self.inputs[f.key]
            out[f.key] = w.currentData() if isinstance(w, QComboBox) else w.text().strip() if f.kind != "password" else w.text()
        if self.source_id == "carelink" and self._cl is not None:
            out.update(self._cl)
        return out

    def missing_required(self) -> list[str]:
        vals = self.values()
        return [tr(f.label_key) for f in self.fields if f.required and not vals.get(f.key)]

    def _say(self, text: str, bad: bool = False) -> None:
        self.status.setText(text)
        self.status.setProperty("role", "error" if bad else "")
        self.status.style().unpolish(self.status)
        self.status.style().polish(self.status)

    # ------------------------------------------------------------------ test
    def run_test(self) -> None:
        miss = self.missing_required()
        if miss:
            self._say(tr("wz_missing", fields=", ".join(miss)), bad=True)
            return
        self.test_btn.setEnabled(False)
        self._say(tr("wz_testing"))
        self._thread = TestThread(self.source_id, self.values())
        self._thread.done.connect(self._on_done)
        self._thread.start()

    def _on_done(self, ok: bool, err: str, r) -> None:
        self.test_btn.setEnabled(True)
        self.ok = ok
        if ok:
            unit = self.unit_getter()
            self._say(tr("wz_test_ok", value=r.value_text(unit), unit=unit, arrow=r.arrow, age=age_text(r.age_seconds)))
        else:
            self._say(tr("wz_test_fail", err=err), bad=True)
        self.tested.emit(ok)


MMOL = 18.0


class Tile(QAbstractButton):
    """One look to choose: a picture and its name."""

    def __init__(self, key: tuple[str, str], text: str, picture: str = "", parent=None):
        super().__init__(parent)
        self.key, self.text_, self.pic = key, text, picture
        self.setCheckable(True)
        self.setAccessibleName(text)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedSize(124, 82)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def paintEvent(self, _e) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        c = style.worn()
        box = QRectF(3, 3, self.width() - 6, 50)
        p.save()
        p.setClipPath(style.rounded(box, 8))
        if self.pic:
            from .widget import GROUND
            g = QLinearGradient(box.topLeft(), box.bottomLeft())
            for at, col in zip((0, 1), GROUND[self.pic]):
                g.setColorAt(at, QColor(col))
            p.fillRect(box, g)
            p.drawPixmap(box, style.picture(f"{self.pic}_ok"), QRectF(style.picture(f"{self.pic}_ok").rect()))
        else:
            p.fillRect(box, QColor(c.fill))
            pm = style.picture("drop_plain_ok")
            p.drawPixmap(QRectF(box.center().x() - 19, box.top() + 6, 38, 38), pm, QRectF(pm.rect()))
        p.restore()
        if self.isChecked() or self.hasFocus():
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(QColor(c.accent if self.isChecked() else c.label3), 2))
            p.drawRoundedRect(box.adjusted(-1.5, -1.5, 1.5, 1.5), 9.5, 9.5)
        p.setPen(QColor(c.label if self.isChecked() else c.label2))
        p.setFont(style.font(12, style.DEMI if self.isChecked() else style.font(12).weight()))
        p.drawText(QRectF(0, 58, self.width(), 20), Qt.AlignmentFlag.AlignCenter,
                   p.fontMetrics().elidedText(self.text_, Qt.TextElideMode.ElideRight, self.width()))


class SettingsForm:
    """The settings as grouped cards. The settings window spreads the cards over its pages; the first
    run shows only the ones that matter on day one."""

    def __init__(self, cfg):
        self.cfg = cfg
        self.touched: set[str] = set()      # only cards that were asked for are written back

    # ------------------------------------------------------------------ cards
    def range_card(self) -> Card:
        cfg = self.cfg
        self.touched.add("range")
        self.unit = QComboBox()
        self.unit.addItems(["mg/dL", "mmol/L"])
        self.unit.setCurrentText(cfg["unit"])
        self.urgent, self.low, self.high = QDoubleSpinBox(), QDoubleSpinBox(), QDoubleSpinBox()
        self._mg = {self.urgent: cfg["urgent_low"], self.low: cfg["low"], self.high: cfg["high"]}
        card = Card(tr("s_range"), tr("s_range_help"))
        card.row(tr("s_unit"), self.unit)
        card.row(tr("s_urgent_low"), self.urgent)
        card.row(tr("s_low"), self.low)
        card.row(tr("s_high"), self.high)
        self.order = style.label("", "error", True)
        self.order.setContentsMargins(14, 0, 14, 0)
        self.order.hide()
        card.layout().addWidget(self.order)
        self._show_unit(cfg["unit"])
        self.unit.currentTextChanged.connect(self._show_unit)
        for sb in (self.urgent, self.low, self.high):
            sb.valueChanged.connect(lambda v, sb=sb: self._typed(sb, v))
        return card

    def alerts_card(self) -> Card:
        cfg = self.cfg
        self.touched.add("alerts")
        self.notify, self.sound, self.rapid = Switch(cfg["notify"]), Switch(cfg["sound"]), Switch(cfg.get("rapid", True))
        self.repeat = _spin(1, 120, cfg["repeat_minutes"], tr("s_min"))
        card = Card(tr("s_alerts"))
        card.row(tr("s_notify"), self.notify)
        rows = [card.row(tr("s_sound"), self.sound), card.row(tr("s_repeat"), self.repeat, tr("s_repeat_help")),
                card.row(tr("s_rapid"), self.rapid, tr("s_rapid_help"))]
        self._follow(self.notify, rows)
        return card

    def night_card(self) -> Card:
        cfg = self.cfg
        self.touched.add("night")
        self.night = Switch(cfg.get("night", False))
        self.night_start, self.night_end = QTimeEdit(), QTimeEdit()
        for w, key in ((self.night_start, "night_start"), (self.night_end, "night_end")):
            w.setDisplayFormat("HH:mm")
            w.setTime(QTime(int(cfg.get(key)) // 60, int(cfg.get(key)) % 60))
        self.night_low, self.night_high = QDoubleSpinBox(), QDoubleSpinBox()
        self._mg.update({self.night_low: cfg.get("night_low", 80), self.night_high: cfg.get("night_high", 200)})
        card = Card(tr("s_night"), tr("s_night_help"))
        card.row(tr("s_night_on"), self.night)
        rows = [card.row(tr("s_night_start"), self.night_start), card.row(tr("s_night_end"), self.night_end),
                card.row(tr("s_low"), self.night_low), card.row(tr("s_high"), self.night_high)]
        self._show_unit(self.unit.currentText())
        for sb in (self.night_low, self.night_high):
            sb.valueChanged.connect(lambda v, sb=sb: self._typed(sb, v))
        self.night.toggled.connect(lambda *_: self.valid())
        self._follow(self.night, rows)
        return card

    def data_card(self) -> Card:
        self.touched.add("data")
        self.refresh = _spin(20, 600, self.cfg["refresh_seconds"], tr("s_sec"))
        self.stale = _spin(6, 120, self.cfg["stale_minutes"], tr("s_min"))
        card = Card()
        card.row(tr("s_stale"), self.stale, tr("s_stale_help"))
        card.row(tr("s_refresh"), self.refresh)
        return card

    def look_cards(self) -> list[Card]:
        cfg = self.cfg
        self.touched.add("look")
        self.theme = _combo([(tr("t_system"), "system"), (tr("t_light"), "light"), (tr("t_dark"), "dark")], cfg["theme"])
        look = Card(tr("s_appearance"))
        look.row(tr("s_theme"), self.theme)
        out = [look]

        self.tiles = QButtonGroup()
        self.tiles.setExclusive(True)
        if style.ART.is_dir():
            magic = Card(tr("mg_theme"), tr("mg_help"))
            box = QWidget()
            grid = QGridLayout(box)
            grid.setContentsMargins(0, 10, 0, 8)
            grid.setSpacing(8)
            now = (style.costume(cfg), style.scene(cfg) if style.costume(cfg) == "wizard" else "")
            for i, (key, text, pic) in enumerate((
                    (("", ""), tr("mg_none"), ""),
                    (("wizard", "potion"), tr("mg_scene_potion"), "potion"),
                    (("wizard", "stars"), tr("mg_scene_stars"), "stars"),
                    (("wizard", "tower"), tr("mg_scene_tower"), "tower"),
                    (("hero", ""), "Hero", "city"))):
                t = Tile(key, text, pic)
                t.setChecked(key == now)
                self.tiles.addButton(t)
                grid.addWidget(t, i // 3, i % 3)
            grid.setColumnStretch(3, 1)
            magic.full(box)
            out.append(magic)

        self.size = _combo([(tr("s_small"), "small"), (tr("s_medium"), "medium"), (tr("s_large"), "large")], cfg["size"])
        self.opacity = QSlider(Qt.Orientation.Horizontal)
        self.opacity.setRange(30, 100)
        self.opacity.setValue(int(float(cfg["opacity"]) * 100))
        self.opacity.setMinimumSize(170, 26)
        self.curve, self.delta = Switch(cfg.get("show_curve", True)), Switch(cfg["show_delta"])
        self.others, self.ontop = Switch(cfg.get("show_others", True)), Switch(cfg["always_on_top"])
        win = Card(tr("s_window"))
        win.row(tr("s_size"), self.size)
        win.row(tr("s_opacity"), self.opacity)
        win.row(tr("s_curve"), self.curve, tr("s_curve_help"))
        win.row(tr("s_show_delta"), self.delta)
        win.row(tr("s_show_others"), self.others)
        win.row(tr("s_click_through"), self.ontop)
        return [*out, win]

    def general_card(self) -> Card:
        self.touched.add("general")
        self.lang = _combo([(name, code) for code, name in LANGUAGES], self.cfg["language"])
        self.autostart = Switch(self.cfg["autostart"])
        card = Card(tr("s_general"))
        card.row(tr("s_language"), self.lang)
        card.row(tr("s_autostart"), self.autostart)
        return card

    # ------------------------------------------------------------------ behaviour
    @staticmethod
    def _follow(switch: Switch, rows: list[QWidget]) -> None:
        """Rows that mean something only while the switch is on."""
        def show(on: bool) -> None:
            for r in rows:
                show_row(r, on)
        switch.toggled.connect(show)
        show(switch.isChecked())

    def _show_unit(self, unit: str) -> None:
        mmol = unit == "mmol/L"
        for sb, mg in self._mg.items():
            sb.blockSignals(True)
            sb.setDecimals(1 if mmol else 0)
            sb.setSingleStep(0.1 if mmol else 1)
            sb.setRange(1 if mmol else 20, 30 if mmol else 500)
            sb.setSuffix(" " + unit)
            sb.setMinimumWidth(130)
            sb.setValue(float(mg) / MMOL if mmol else float(mg))
            sb.blockSignals(False)

    def _typed(self, sb: QDoubleSpinBox, v: float) -> None:
        # kept in mg/dL, so switching the unit back and forth does not wear the number down
        self._mg[sb] = v * MMOL if self.unit.currentText() == "mmol/L" else v
        self.valid()

    def valid(self) -> bool:
        """Urgent low, low and high have to be in that order, by day and by night."""
        if "range" not in self.touched:
            return True
        m = self._mg
        ok = m[self.urgent] < m[self.low] < m[self.high]
        if "night" in self.touched and self.night.isChecked():
            ok = ok and m[self.urgent] < m[self.night_low] < m[self.night_high]
        self.order.setText("" if ok else tr("s_range_order"))
        self.order.setVisible(not ok)
        return ok

    def apply(self) -> None:
        c, t = self.cfg, self.touched
        if "range" in t:
            c.update(unit=self.unit.currentText(), low=round(self._mg[self.low], 1), high=round(self._mg[self.high], 1),
                     urgent_low=round(self._mg[self.urgent], 1))
        if "alerts" in t:
            c.update(notify=self.notify.isChecked(), sound=self.sound.isChecked(), rapid=self.rapid.isChecked(),
                     repeat_minutes=self.repeat.value())
        if "night" in t:
            start, end = self.night_start.time(), self.night_end.time()
            c.update(night=self.night.isChecked(), night_start=start.hour() * 60 + start.minute(),
                     night_end=end.hour() * 60 + end.minute(), night_low=round(self._mg[self.night_low], 1),
                     night_high=round(self._mg[self.night_high], 1))
        if "data" in t:
            c.update(refresh_seconds=self.refresh.value(), stale_minutes=self.stale.value())
        if "look" in t:
            c.update(theme=self.theme.currentData(), size=self.size.currentData(), opacity=self.opacity.value() / 100.0,
                     show_curve=self.curve.isChecked(), show_delta=self.delta.isChecked(),
                     show_others=self.others.isChecked(), always_on_top=self.ontop.isChecked())
            tile = self.tiles.checkedButton()
            if tile:
                c.update(costume=tile.key[0])
                if tile.key[1]:
                    c.update(scene=tile.key[1])
        if "general" in t:
            c.update(language=self.lang.currentData(), autostart=self.autostart.isChecked())


def _spin(lo: int, hi: int, value, suffix: str) -> QSpinBox:
    w = QSpinBox()
    w.setRange(lo, hi)
    w.setSuffix(" " + suffix)
    w.setValue(int(value))
    w.setMinimumWidth(110)
    return w


def _combo(items: list[tuple[str, str]], value) -> QComboBox:
    w = QComboBox()
    for text, data in items:
        w.addItem(text, data)
    w.setCurrentIndex(max(0, w.findData(value)))
    w.setMinimumWidth(150)
    return w


def buttons() -> QDialogButtonBox:
    bb = QDialogButtonBox()
    bb.addButton(tr("cancel"), QDialogButtonBox.ButtonRole.RejectRole)
    ok = bb.addButton(tr("save"), QDialogButtonBox.ButtonRole.AcceptRole)
    ok.setDefault(True)
    for b in bb.buttons():
        b.setAutoDefault(b is ok)
    bb.ok = ok
    return bb


def scroll(w: QWidget) -> QScrollArea:
    sc = QScrollArea()
    sc.setWidgetResizable(True)
    sc.setFrameShape(QScrollArea.Shape.NoFrame)
    sc.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    sc.setWidget(w)
    return sc


class PersonDialog(QDialog):
    """Add or edit one followed person: a name, a service, and that service's credentials.

    Deliberately not the full wizard — language, thresholds and appearance are shared by
    everyone, so asking about them again for the second person would be asking twice.
    """

    def __init__(self, cfg, person: dict | None = None, parent=None):
        super().__init__(parent)
        self.cfg = cfg
        from ..config import new_person
        self._person = dict(person) if person else new_person()
        self.setWindowTitle(tr("person_edit") if person else tr("person_add"))
        self.setMinimumSize(600, 560)
        style.dress(self, style.colors(cfg))

        self.name = QLineEdit(self._person.get("name", ""))
        self.name.setPlaceholderText(tr("f_name_auto"))
        self.alerts = Switch(bool(self._person.get("alerts", True)))

        self.source = QComboBox()
        for sid in sources.SOURCE_INFO:
            self.source.addItem(sources.SOURCES[sid].name, sid)
        start = self._person.get("source") or self.source.itemData(0)
        self.source.setCurrentIndex(max(0, self.source.findData(start)))
        self.source.currentIndexChanged.connect(self._source_changed)

        self.cred = CredentialForm(unit_getter=lambda: cfg["unit"])
        self.cred.tested.connect(lambda *_: self._refresh())
        self.cred.set_source(start, self._person.get("cfg") or {})

        self.hint = style.label(tr("wz_privacy"), "help", True)
        self.bb = buttons()
        self.bb.accepted.connect(self.accept)
        self.bb.rejected.connect(self.reject)

        top = Card()
        top.row(tr("f_name"), self.name, stretch=True)
        top.row(tr("s_sensor"), self.source)
        top.row(tr("person_alerts"), self.alerts, tr("person_alerts_help"))
        foot = QHBoxLayout()
        foot.setContentsMargins(20, 10, 20, 16)
        foot.addWidget(self.hint, 1)
        foot.addWidget(self.bb)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(scroll(style.page(top, self.cred)), 1)
        lay.addLayout(foot)
        self._refresh()

    def _source_changed(self) -> None:
        sid = self.source.currentData()
        prev = self._person.get("cfg") if self._person.get("source") == sid else {}
        self.cred.set_source(sid, prev or {})
        self._refresh()

    def _refresh(self) -> None:
        # The connection has to be proven before the person can be saved: a person that cannot
        # sign in would sit in the widget showing "--" with no hint as to why.
        ok = self.cred.ok
        self.bb.ok.setEnabled(ok)
        self.bb.ok.setToolTip("" if ok else tr("wz_need_test"))

    def person(self) -> dict:
        self._person.update(name=self.name.text().strip(), source=self.source.currentData(),
                            cfg=self.cred.values(), alerts=self.alerts.isChecked())
        return self._person


class PeopleBox(QWidget):
    """The list of followed people inside the settings dialog: add, edit, remove, reorder-free."""

    def __init__(self, cfg, parent=None):
        super().__init__(parent)
        self.cfg = cfg
        self._people = [dict(p) for p in cfg.people]     # edited copy; applied on OK
        self._removed: list[str] = []

        self.list = QListWidget()
        self.list.itemDoubleClicked.connect(lambda *_: self.edit())

        self.add_btn = QPushButton(tr("person_add"))
        self.edit_btn = QPushButton(tr("person_edit"))
        self.del_btn = QPushButton(tr("person_delete"))
        self.del_btn.setProperty("role", "danger")
        for b in (self.add_btn, self.edit_btn, self.del_btn):
            b.setAutoDefault(False)
        self.add_btn.clicked.connect(self.add)
        self.edit_btn.clicked.connect(self.edit)
        self.del_btn.clicked.connect(self.remove)

        btns = QHBoxLayout()
        btns.setContentsMargins(0, 10, 0, 10)
        btns.addWidget(self.add_btn)
        btns.addWidget(self.edit_btn)
        btns.addStretch(1)
        btns.addWidget(self.del_btn)
        card = Card(tr("people"), tr("s_people_help"))
        card.full(self.list)
        bar = QWidget()
        bar.setLayout(btns)
        card.full(bar)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(card)
        self._reload()

    def _label(self, p: dict) -> str:
        name = p.get("name") or tr("f_name_auto")
        src = sources.SOURCES[p["source"]].name if p.get("source") in sources.SOURCES else "…"
        return f"{name}   ·   {src}" + ("" if p.get("alerts", True) else f"   ·   {tr('off')}")

    def _reload(self) -> None:
        self.list.clear()
        for p in self._people:
            self.list.addItem(self._label(p))
        self.list.setFixedHeight(38 * max(1, len(self._people)) + 8)
        self.edit_btn.setEnabled(bool(self._people))
        self.del_btn.setEnabled(len(self._people) > 1)
        from ..config import MAX_PEOPLE
        self.add_btn.setEnabled(len(self._people) < MAX_PEOPLE)

    def _selected(self) -> int:
        return self.list.currentRow() if self.list.currentRow() >= 0 else (0 if self._people else -1)

    def add(self) -> None:
        dlg = PersonDialog(self.cfg, parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self._people.append(dlg.person())
            self._reload()

    def edit(self) -> None:
        i = self._selected()
        if i < 0:
            return
        dlg = PersonDialog(self.cfg, self._people[i], parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self._people[i] = dlg.person()
            self._reload()

    def remove(self) -> None:
        i = self._selected()
        if i < 0 or len(self._people) <= 1:
            return
        p = self._people[i]
        name = p.get("name") or (sources.SOURCES[p["source"]].name if p.get("source") in sources.SOURCES else "…")
        if QMessageBox.question(self, "GlucoPop", tr("person_delete_confirm", name=name)) != QMessageBox.StandardButton.Yes:
            return
        self._removed.append(p["id"])
        self._people.pop(i)
        self._reload()

    def apply(self) -> None:
        """Only touches the config when OK was pressed, so Cancel really cancels."""
        # Additions and edits first: removing a Medtronic row forgets its sign-in unless another
        # row uses it, and a row just added with the same account has to be there to count.
        for p in self._people:
            self.cfg.upsert(p)
        for pid in self._removed:
            self.cfg.remove(pid)
        if not self.cfg.person(self.cfg.get("active_id", "")) and self.cfg.people:
            self.cfg.set_active(self.cfg.people[0]["id"])


class SettingsDialog(QDialog):
    """People, alerts, appearance and the rest: a list of pages, each a column of cards."""

    def __init__(self, cfg, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("m_settings").rstrip("…"))
        self.resize(720, 620)
        self.setMinimumSize(640, 480)
        style.dress(self, style.colors(cfg))
        self.people = PeopleBox(cfg, self)
        self.form = f = SettingsForm(cfg)
        self.stack = QStackedWidget()
        nav = QVBoxLayout()
        nav.setContentsMargins(14, 18, 0, 14)
        nav.setSpacing(4)
        self.nav = QButtonGroup(self)
        self.nav.setExclusive(True)
        for i, (text, cards) in enumerate((
                (tr("people"), [self.people]),
                (tr("s_alerts"), [f.range_card(), f.alerts_card(), f.night_card(), f.data_card()]),
                (tr("s_appearance"), f.look_cards()),
                (tr("s_general"), [f.general_card()]))):
            b = QPushButton(text)
            b.setCheckable(True)
            b.setProperty("role", "nav")
            b.setAutoDefault(False)
            b.setMinimumWidth(150)
            self.nav.addButton(b, i)
            nav.addWidget(b)
            self.stack.addWidget(scroll(style.page(*cards)))
        nav.addStretch(1)
        self.nav.button(0).setChecked(True)
        self.nav.idClicked.connect(self.stack.setCurrentIndex)
        self.bb = buttons()
        self.bb.accepted.connect(self.accept)
        self.bb.rejected.connect(self.reject)
        body = QHBoxLayout()
        body.setSpacing(0)
        body.addLayout(nav)
        body.addWidget(self.stack, 1)
        foot = QHBoxLayout()
        foot.setContentsMargins(20, 10, 20, 16)
        foot.addWidget(self.bb)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addLayout(body, 1)
        lay.addLayout(foot)

    def accept(self) -> None:
        if not self.form.valid():          # the reason is written under the card
            self.nav.button(1).setChecked(True)
            self.stack.setCurrentIndex(1)
            self.stack.currentWidget().verticalScrollBar().setValue(0)
            return
        super().accept()
