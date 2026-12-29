"""What the alert engine must never get wrong.

`classify` decides whether a number is an emergency, and until now nothing tested it. Every case
below failed before 0.2.1 — two of them in the direction that matters most, where something
dangerous was quietly downgraded to something calm.
"""

from __future__ import annotations

import time

import pytest

from glucopop.config import DEFAULTS
from glucopop.alerts import AlertEngine
from glucopop.sources.base import Reading


def engine(**over):
    cfg = dict(DEFAULTS)
    cfg.update(over)
    return AlertEngine(cfg)


def reading(mgdl: float, age_min: float = 1.0) -> Reading:
    return Reading(mgdl=mgdl, timestamp=time.time() - age_min * 60)


def test_a_value_it_cannot_compare_is_never_called_normal():
    # every comparison against NaN is false, so this used to fall through to "ok" — drawn as if
    # the reading were in range, with no alert of any kind
    assert engine().classify(reading(float("nan"))) != "ok"


@pytest.mark.parametrize("mgdl,state", [
    (54, "urgent_low"), (55, "low"), (56, "low"),
    (89, "low"), (90, "ok"), (91, "ok"),
    (179, "ok"), (180, "ok"), (181, "high"),
])
def test_the_thresholds_one_value_either_side(mgdl, state):
    assert engine().classify(reading(mgdl)) == state


def test_an_urgent_low_stays_urgent_after_it_goes_stale():
    """A feed a few minutes behind is ordinary; being hypo unannounced because of it is not."""
    e = engine()
    assert e.classify(reading(38, age_min=16)) == "urgent_low"
    assert e.classify(reading(38, age_min=29)) == "urgent_low"


def test_but_not_forever_past_twice_the_threshold_the_sensor_is_the_story():
    assert engine().classify(reading(38, age_min=31)) == "stale"


def test_an_ordinary_low_still_yields_to_staleness():
    e = engine()
    assert e.classify(reading(85, age_min=14)) == "low"
    assert e.classify(reading(85, age_min=16)) == "stale"


def test_the_staleness_boundary_itself():
    e = engine()
    assert e.classify(reading(120, age_min=14)) == "ok"
    assert e.classify(reading(120, age_min=16)) == "stale"


def test_an_urgent_low_repeats_on_the_fast_schedule():
    """The downgrade cost this too: stale repeats at ten minutes, urgent low at five."""
    e = engine(repeat_minutes=15)
    assert e.should_notify("urgent_low") is True      # first one always fires
    assert e.should_notify("urgent_low") is False     # and not again immediately
    e._last_notify = time.time() - 6 * 60
    assert e.should_notify("urgent_low") is True      # but after five minutes, yes


# ------------------------------------------------------------------ 1.0: night, snooze, fast changes
from glucopop import alerts as A  # noqa: E402


def at(hour, minute=0):
    lt = time.localtime()
    return time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday, hour, minute, 0, 0, 0, -1))


def test_night_window_wraps_midnight():
    cfg = {**DEFAULTS, "night": True}
    assert A.limits(cfg, at(23, 30)) == (80, 200) == A.limits(cfg, at(6, 59))
    assert A.limits(cfg, at(7)) == (90, 180) == A.limits(cfg, at(22, 59))
    assert A.limits({**cfg, "night": False}, at(3)) == (90, 180)
    assert A.limits({**cfg, "night_end": cfg["night_start"]}, at(3)) == (90, 180)


def test_night_never_moves_the_urgent_low():
    e = engine(night=True, night_start=0, night_end=1439, night_low=60)
    if A.is_night(e.cfg):
        assert e.classify(reading(65)) == "ok"
    assert e.classify(reading(50)) == "urgent_low"


def test_snooze_is_silent_for_everything_but_an_urgent_low():
    e = engine(snooze_until=time.time() + 600)
    for state in ("low", "high", "stale"):
        assert not e.should_notify(state)
        assert e.should_announce(state, "fall", False) is None
    assert e.should_notify("urgent_low")


def test_a_low_that_started_in_a_snooze_is_told_after_it():
    e = engine(snooze_until=time.time() + 600)
    assert not e.should_notify("low")
    e.cfg["snooze_until"] = 0
    assert e.should_notify("low")


def test_a_snooze_the_clock_ran_away_from_is_no_snooze():
    assert not A.snoozed({"snooze_until": time.time() + 3 * 86400})


def test_fast_change_comes_from_the_arrow():
    r = reading(130)
    for trend, want in (("SingleDown", "fall"), ("DoubleUp", "rise"), ("FortyFiveDown", None), ("Flat", None)):
        r.trend = trend
        assert A.rapid_change(r, []) == want
    r.trend, r.clipped = "SingleUp", "high"
    assert A.rapid_change(r, []) is None


def test_fast_change_without_an_arrow_needs_a_quarter_hour():
    r = reading(100, 0)
    r.trend = "NONE"
    assert A.rapid_change(r, [(r.timestamp - 300, 115)]) is None
    assert A.rapid_change(r, [(r.timestamp - 300 * i, 100 + 15 * i) for i in (1, 2, 3)]) == "fall"
    assert A.rapid_change(r, [(r.timestamp - 300 * i, 100 + 5 * i) for i in (1, 2, 3)]) is None


def test_a_fast_change_is_announced_once():
    e = engine()
    assert e.should_announce("ok", "fall", False) == "fall"
    assert e.should_announce("ok", "fall", False) is None
    assert e.should_announce("ok", None, False) is None       # the arrow flickers
    assert e.should_announce("ok", "fall", False) is None     # inside the half hour
    assert e.should_announce("ok", "rise", False) == "rise"
    e._announced["fall"] -= 1900
    assert e.should_announce("ok", "fall", False) == "fall"


def test_a_fast_change_rides_along_with_an_alert():
    e = engine()
    assert e.should_announce("low", "fall", True) is None
    assert e.should_announce("low", "fall", False) is None


def test_nothing_competes_with_an_urgent_low():
    r = reading(45)
    r.trend = "DoubleDown"
    assert engine().moving("urgent_low", r, []) is None
    assert engine().moving("stale", r, []) is None
    assert engine(rapid=False).moving("low", r, []) is None
