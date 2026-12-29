"""Deciding what a glucose reading means, and whether to say anything about it.

Split out of `core` so it can be tested without a GUI toolkit. `core` has always described itself
as "Qt-agnostic logic, Qt thread wrapper", but the logic sat behind a `PySide6` import, so the
one part of this app where a mistake is dangerous was the part no test could reach. Nothing here
imports Qt, and nothing here should.
"""

from __future__ import annotations

import math
import time
from typing import Any, Optional

from .sources import Point, Reading

# ------------------------------------------------------------------ which thresholds stand now


def in_window(minute: int, start: int, end: int) -> bool:
    """True inside a window of the day that may wrap past midnight."""
    if start == end:
        return False
    return start <= minute < end if start < end else minute >= start or minute < end


def is_night(cfg: Any, now: Optional[float] = None) -> bool:
    t = time.localtime(time.time() if now is None else now)
    return bool(cfg.get("night")) and in_window(t.tm_hour * 60 + t.tm_min, int(cfg.get("night_start", 1380)),
                                                int(cfg.get("night_end", 420)))


def limits(cfg: Any, now: Optional[float] = None) -> tuple[float, float]:
    """(low, high) in mg/dL: the night's while it is night, the day's otherwise. Urgent low has no
    night version."""
    if is_night(cfg, now):
        return float(cfg.get("night_low", 80)), float(cfg.get("night_high", 200))
    return float(cfg["low"]), float(cfg["high"])


def snoozed(cfg: Any, now: Optional[float] = None) -> bool:
    now = time.time() if now is None else now
    until = float(cfg.get("snooze_until") or 0)
    return now < until <= now + 24 * 3600       # further off than a snooze can be was the clock's doing


# ------------------------------------------------------------------ fast changes

# The arrows every service calls fast mean more than 2 mg/dL a minute, so the arrow decides, the
# same one the person sees in the official app. The rate is worked out only when none was sent.
FAST = {"DoubleUp": "rise", "SingleUp": "rise", "FortyFiveUp": None, "Flat": None,
        "FortyFiveDown": None, "SingleDown": "fall", "DoubleDown": "fall"}
RAPID_RATE = 2.0
RAPID_GAP = 30 * 60        # the same direction is announced again only after this long
EPISODE = 20 * 60          # a fast change seen this long ago is no longer the same one


def recent_rate(points: list[Point], r: Reading) -> Optional[float]:
    """mg/dL a minute over the last quarter hour, as the slope of a line through it, so one noisy
    sample cannot make a change fast. None with too little to go by."""
    near = {t: v for t, v in points if r.timestamp - 900 <= t <= r.timestamp}
    near[r.timestamp] = r.mgdl
    xs = [(t - r.timestamp) / 60 for t in near]
    if len(xs) < 3 or max(xs) - min(xs) < 10:
        return None
    ys = list(near.values())
    mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
    return sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sum((x - mx) ** 2 for x in xs)


def rapid_change(r: Reading, points: list[Point]) -> Optional[str]:
    """'rise', 'fall' or None. A value held at the sensor's edge moves at no speed anyone knows."""
    if r.clipped or not math.isfinite(r.mgdl):
        return None
    if r.trend in FAST:
        return FAST[r.trend]
    rate = recent_rate(points, r)
    if rate is None:
        return None
    return "rise" if rate >= RAPID_RATE else "fall" if rate <= -RAPID_RATE else None


class AlertEngine:
    """Decides when to notify. Pure logic, no Qt."""

    def __init__(self, cfg) -> None:
        self.cfg = cfg
        self._last_state = "ok"
        self._last_notify = 0.0
        self._last_stale_notify = 0.0
        self._rapid: Optional[str] = None           # the fast change the last reading was part of
        self._rapid_at = 0.0
        self._announced = {"rise": 0.0, "fall": 0.0}

    def classify(self, r: Reading) -> str:
        mg = r.mgdl
        # A number we cannot compare is not a number we may call normal: every comparison below
        # is false for NaN, so it would fall through to "ok" and be drawn as in range. Sources
        # are guarded at the seam now, so this should be unreachable — it stays because the cost
        # of being wrong here is the whole point of the app.
        if not math.isfinite(mg):
            return "error"

        stale_after = int(self.cfg["stale_minutes"]) * 60
        age = r.age_seconds

        # An urgent low outranks staleness, and that ordering is deliberate.
        #
        # Staleness used to be decided first, so a reading of 38 that was a minute past the
        # threshold stopped being an urgent low at all: it lost the word urgent and dropped from
        # the fast five-minute repeat to the slow one. A feed running a few minutes behind is
        # ordinary; being hypo while the app decides the news is too old to mention is not.
        #
        # It does not hold forever. Past twice the user's own threshold the value has stopped
        # being evidence about now, and the staleness alert — which fits a sensor that has
        # actually stopped — takes over.
        if mg < float(self.cfg["urgent_low"]) and age <= stale_after * 2:
            return "urgent_low"
        if age > stale_after:
            return "stale"
        low, high = limits(self.cfg)
        if mg < low:
            return "low"
        if mg > high:
            return "high"
        return "ok"

    def should_notify(self, state: str) -> bool:
        now = time.time()
        if not self.cfg["notify"] or (snoozed(self.cfg, now) and state != "urgent_low"):
            # Nothing is said, but the reading can still end an episode or start one. One that
            # starts now has not been announced, so it is told when the alerts are back; a low
            # announced before the snooze that simply carries on is still that same low.
            if state in ("ok", "error", "connecting"):
                self._last_state = state
            elif state != self._last_state:
                self._last_state = "ok"
            return False
        repeat = float(self.cfg["repeat_minutes"]) * 60
        if state in ("ok", "error", "connecting"):
            self._last_state = state
            return False
        if state == "stale":
            fire = now - self._last_stale_notify > max(repeat, 600)
            if fire:
                self._last_stale_notify = now
            self._last_state = state
            return fire
        changed = state != self._last_state
        # urgent low: repeat faster
        rep = min(repeat, 300) if state == "urgent_low" else repeat
        fire = changed or (now - self._last_notify > rep)
        if fire:
            self._last_notify = now
        self._last_state = state
        return fire

    def moving(self, state: str, r: Reading, points: list[Point]) -> Optional[str]:
        """The fast change this reading is part of. Only a reading that stands for now can be moving,
        and nothing competes with an urgent low."""
        if not self.cfg.get("rapid", True) or state not in ("ok", "low", "high"):
            return None
        return rapid_change(r, points)

    def should_announce(self, state: str, moving: Optional[str], said: bool) -> Optional[str]:
        """The fast change to announce on its own, once, when it starts. `said` is whether an alert
        about the value itself is going out now: the change then rides in its text instead."""
        now = time.time()
        if not self.cfg["notify"] or snoozed(self.cfg, now):
            if moving is None:
                self._rapid = None
            return None
        ongoing = self._rapid if now - self._rapid_at <= EPISODE else None
        self._rapid = moving
        if moving is None:
            return None
        self._rapid_at = now
        if moving == ongoing or now - self._announced[moving] < RAPID_GAP:
            return None
        self._announced[moving] = now
        if said:
            return None
        if state in ("low", "high"):
            self._last_notify = now         # the value was said along with it; the reminder counts from here
        return moving
