"""The windows and the program around them, without a screen or a network."""

from __future__ import annotations

import os
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QApplication

from glucopop import app as application
from glucopop import config, i18n
from glucopop.config import DEFAULTS, new_person
from glucopop.history import GAP, History, account_key, runs, summarize
from glucopop.sources import Reading
from glucopop.ui import style
from glucopop.ui.forms import SettingsDialog
from glucopop.ui.widget import GlucoseWidget
from glucopop.ui.wizard import SetupWizard

NOW = time.time()


@pytest.fixture(scope="session")
def qt():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def cfg(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "CONFIG_PATH", tmp_path / "config.json")
    monkeypatch.setattr(application, "HISTORY_PATH", tmp_path / "history.json")
    monkeypatch.setattr(config, "_keyring", lambda: None)
    monkeypatch.setattr(config, "set_autostart", lambda on: None)
    c = config.Config()
    c.data["people"] = [new_person("medtrum", {"username": "a"}, "Ada"), new_person("dexcom", {"username": "b"}, "Bo")]
    c.data.update(active_id=c.people[0]["id"], setup_done=True, language="en")
    i18n.set_language("en")
    c.save()
    return c


# ------------------------------------------------------------------ history
def test_history_survives_a_restart_and_forgets_with_the_account(tmp_path):
    p = new_person("dexcom", {"username": "a"})
    h = History(tmp_path / "h.json")
    h.sync([p])
    h.add(p["id"], [(NOW - 600, 100), (NOW - 300, 110), (NOW - 90000, 90)])
    h.save(force=True)
    again = History(tmp_path / "h.json")
    again.sync([p])
    assert [v for _, v in again.points(p["id"])] == [100, 110]
    again.sync([{**p, "cfg": {"username": "someone else"}}])
    assert again.points(p["id"]) == []


def test_a_password_change_keeps_the_curve_and_is_not_written_down(tmp_path):
    p = new_person("dexcom", {"username": "a", "password": "one"})
    assert account_key(p) == account_key({**p, "cfg": {"username": "a", "password": "two"}})


def test_a_damaged_history_file_is_only_an_empty_curve(tmp_path):
    f = tmp_path / "h.json"
    for text in ("{", "[]", '{"x": 1}', '{"x": {"key": "k", "points": [1]}}'):
        f.write_text(text)
        assert History(f).points("x") == []


def test_delta_is_over_five_minutes():
    h = History()
    h.add("p", [(NOW - 60 * i, 100 + i) for i in range(10)])
    assert h.delta("p") == -5
    h = History()
    h.add("p", [(NOW, 100), (NOW - 900, 120)])
    assert h.delta("p") is None


def test_summary_weighs_time_not_readings():
    quarter = [(NOW - 7200 + 900 * i, 200) for i in range(4)]           # an hour high, four readings
    minute = [(NOW - 3600 + 60 * i, 100) for i in range(60)]            # an hour in range, sixty
    s = summarize(quarter + minute, 70, 180)
    assert 48 <= s.in_range <= 52 and 148 <= s.average <= 152 and (s.lowest, s.highest) == (100, 200)
    assert summarize([], 70, 180) is None


def test_a_gap_breaks_the_line():
    assert [len(r) for r in runs([(0, 1), (300, 1), (300 + GAP + 1, 1)])] == [2, 1]


# ------------------------------------------------------------------ the window
def click(w, x, y):
    for kind in (QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonRelease):
        at = QPointF(x, y)
        QApplication.sendEvent(w, QMouseEvent(kind, at, w.mapToGlobal(at), Qt.MouseButton.LeftButton,
                                              Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier))


@pytest.mark.parametrize("costume,scene", [("", "potion"), ("wizard", "potion"), ("wizard", "stars"), ("hero", "potion")])
def test_every_look_draws_every_state(qt, costume, scene):
    for state, v in (("ok", 110), ("high", 250), ("low", 65), ("urgent_low", 45), ("stale", 110)):
        w = GlucoseWidget({**DEFAULTS, "costume": costume, "scene": scene, "unit": "mmol/L"})
        r = Reading(v, "DoubleDown", NOW - 60)
        w.set_rows([{"id": "b", "name": "Bo", "text": "5.5", "trend": "Flat", "state": "ok"}])
        w.set_reading(r, state, "Ada", [(NOW - 300 * i, v) for i in range(20)], -3)
        assert not w.grab().isNull()


def test_an_urgent_low_looks_the_same_in_every_theme(qt):
    shots = []
    for costume, scene in (("wizard", "potion"), ("wizard", "tower"), ("hero", "potion")):
        w = GlucoseWidget({**DEFAULTS, "costume": costume, "scene": scene})
        w.set_reading(Reading(45, "Flat", NOW - 60), "urgent_low")
        shots.append(w.grab().toImage())
    assert shots[0] == shots[1] == shots[2]


def test_without_the_drawings_the_window_is_plain(qt, monkeypatch, tmp_path):
    monkeypatch.setattr(style, "ART", tmp_path / "nothing")
    c = {**DEFAULTS, "costume": "wizard"}
    assert style.costume(c) == "" == style.scene(c)
    w = GlucoseWidget(c)
    w.set_reading(Reading(100, "Flat", NOW), "ok")
    assert not w.grab().isNull()


def test_a_click_on_a_row_switches_and_elsewhere_opens_the_curve(qt):
    w = GlucoseWidget(dict(DEFAULTS))
    got = []
    w.person_clicked.connect(got.append)
    w.clicked.connect(lambda: got.append("open"))
    w.set_rows([{"id": "b", "name": "Bo", "text": "104", "trend": "Flat", "state": "ok"}])
    w.set_reading(Reading(100, "Flat", NOW), "ok", "Ada")
    w.grab()
    click(w, 40, w.height() - 14)
    click(w, 40, 40)
    assert got == ["b", "open"]


# ------------------------------------------------------------------ settings
def test_settings_open_and_save_without_changing_anything(qt, cfg):
    before = {k: v for k, v in cfg.data.items() if k != "people"}
    d = SettingsDialog(cfg)
    assert d.form.valid()
    d.people.apply()
    d.form.apply()
    assert {k: v for k, v in cfg.data.items() if k != "people"} == before


def test_the_unit_can_be_switched_without_wearing_the_limits_down(qt, cfg):
    d = SettingsDialog(cfg)
    f = d.form
    for _ in range(5):
        f.unit.setCurrentText("mmol/L")
        f.unit.setCurrentText("mg/dL")
    f.apply()
    assert (cfg["low"], cfg["high"], cfg["urgent_low"]) == (90, 180, 55)


def test_limits_out_of_order_cannot_be_saved(qt, cfg):
    d = SettingsDialog(cfg)
    d.form.low.setValue(300)
    d.accept()
    assert d.result() == 0 and not d.form.order.isHidden()
    d.form.low.setValue(85)
    d.accept()
    assert d.result() == 1


def test_a_theme_can_be_chosen(qt, cfg):
    d = SettingsDialog(cfg)
    f = d.form
    next(t for t in f.tiles.buttons() if t.key == ("wizard", "tower")).setChecked(True)
    f.apply()
    assert (cfg["costume"], cfg["scene"]) == ("wizard", "tower")


@pytest.mark.parametrize("lang", [c for c, _ in i18n.LANGUAGES])
def test_the_wizard_in_every_language(qt, cfg, lang):
    w = SetupWizard(cfg)
    w.lang_combo.setCurrentIndex(w.lang_combo.findData(lang))
    for card in w.cards.buttons():
        card.setChecked(True)
        w.stack.setCurrentIndex(1)
        w.go_next()
        assert w.cred.source_id == card.source_id
    w.stack.setCurrentIndex(3)
    w._refresh_nav()
    w.go_next()
    assert w.stack.currentIndex() == 4


# ------------------------------------------------------------------ the program
@pytest.fixture
def ctl(qt, cfg, monkeypatch):
    said = []
    monkeypatch.setattr(application, "_beep", lambda state: None)
    c = application.GlucoPopApp(qt)
    monkeypatch.setattr(c.tray, "showMessage", lambda title, body, *a: said.append((title, body)))
    c._start_widget()
    c.alerts = {p["id"]: application.AlertEngine(c.cfg) for p in c.cfg.people}
    c.said = said
    yield c
    c.tray.hide()


def test_readings_reach_the_window_and_the_alerts(ctl):
    a, b = (p["id"] for p in ctl.cfg.people)
    ctl._on_reading(a, Reading(120, "Flat", NOW - 60))
    assert ctl.said == [] and ctl.widget.title == "Ada" and ctl.widget.rows[0]["name"] == "Bo"
    ctl._on_reading(b, Reading(130, "SingleDown", NOW - 60))
    assert ctl.said.pop()[0] == "Bo · " + i18n.tr("n_fall_title")
    ctl._on_reading(b, Reading(70, "SingleDown", NOW - 30))
    title, body = ctl.said.pop()
    assert i18n.tr("n_low_title") in title and i18n.tr("n_falling_fast") in body
    assert ctl.said == []
    ctl.set_active(b)
    assert ctl.widget.reading.mgdl == 70 and ctl.widget.title == "Bo"


def test_snooze_from_the_menu(ctl):
    a = ctl.cfg.people[0]["id"]
    ctl.snooze(60)
    ctl._on_reading(a, Reading(250, "Flat", NOW - 60))
    assert ctl.said == []
    ctl._on_reading(a, Reading(45, "Flat", NOW - 30))
    assert len(ctl.said) == 1
    ctl.snooze(0)
    assert not ctl.cfg["snooze_until"]


def test_the_curve_window(ctl):
    a, b = (p["id"] for p in ctl.cfg.people)
    ctl._on_reading(a, Reading(120, "Flat", NOW - 60))
    ctl._on_past(a, account_key(ctl.cfg.people[0]), [(NOW - 600, 100), (NOW - 900, 90)])
    ctl._on_past(a, "another account", [(NOW - 1200, 300)])
    ctl.cfg["detail_hours"] = 24
    ctl.open_details()
    assert [v for _, v in ctl.detail.points] == [90, 100, 120]
    assert not ctl.detail.grab().isNull()
    assert ctl.detail.focusWidget() is ctl.detail.group.checkedButton()
    ctl._on_hours(12)
    assert ctl.cfg["detail_hours"] == 12
    ctl.set_active(b)
    assert ctl.detail.points == [] and ctl.widget.reading is None


def test_the_past_is_asked_for_once_and_its_failure_is_nobodys_problem(qt, monkeypatch):
    from glucopop.core import Poller

    class Src:
        asked = 0

        def latest(self):
            return Reading(100, "Flat", NOW)

        def history(self, hours):
            Src.asked += 1
            p.stop()
            raise RuntimeError("no")

    monkeypatch.setattr("glucopop.core.sources.create", lambda *a: Src())
    p = Poller("dexcom", {})
    got, errors = [], []
    p.reading.connect(got.append)
    p.error.connect(errors.append)
    p.run()
    assert len(got) == 1 and errors == [] and Src.asked == 1
