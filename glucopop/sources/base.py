"""Common data model and base class for all glucose data sources."""

from __future__ import annotations

import math
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

MMOL_TO_MGDL = 18.0

# One past reading: (unix seconds, mg/dL)
Point = tuple[float, float]

# Normalised trend names (Nightscout vocabulary)
TRENDS = (
    "DoubleUp", "SingleUp", "FortyFiveUp", "Flat",
    "FortyFiveDown", "SingleDown", "DoubleDown", "NONE",
)

TREND_ARROW = {
    "DoubleUp": "⇈",
    "SingleUp": "↑",
    "FortyFiveUp": "↗",
    "Flat": "→",
    "FortyFiveDown": "↘",
    "SingleDown": "↓",
    "DoubleDown": "⇊",
    "NONE": "",
    "NotComputable": "?",
    "RateOutOfRange": "⇕",
}


class SourceError(Exception):
    """Generic source error (network, unexpected payload, no data)."""


class AuthError(SourceError):
    """Credentials rejected."""


@dataclass
class Reading:
    mgdl: float
    trend: str = "NONE"           # one of TRENDS
    timestamp: float = 0.0        # unix seconds (UTC)
    source: str = ""
    person: str = ""              # whose data (follower setups)
    extra: dict[str, Any] = field(default_factory=dict)
    # 'high' | 'low' when the sensor went past what it can measure; the value is held at that edge
    clipped: str = ""

    @property
    def mmol(self) -> float:
        return round(self.mgdl / MMOL_TO_MGDL, 1)

    @property
    def arrow(self) -> str:
        return TREND_ARROW.get(self.trend, "?")

    @property
    def age_seconds(self) -> int:
        return max(0, int(time.time() - self.timestamp))

    @property
    def local_time(self) -> datetime:
        return datetime.fromtimestamp(self.timestamp, tz=timezone.utc).astimezone()

    def value(self, unit: str) -> float:
        return round(self.mgdl) if unit == "mg/dL" else self.mmol

    def value_text(self, unit: str) -> str:
        text = f"{int(round(self.mgdl))}" if unit == "mg/dL" else f"{self.mmol:.1f}"
        return {"high": ">", "low": "<"}.get(self.clipped, "") + text


@dataclass
class Field:
    """Describes a credential/config field the UI must ask for."""
    key: str
    label_key: str                # i18n key
    kind: str = "text"            # text | password | choice | url
    choices: list[tuple[str, str]] = field(default_factory=list)  # (value, i18n label key)
    default: str = ""
    required: bool = True
    help_key: str = ""


class Source:
    """Base class. Subclasses set `id`, `name`, `fields`, implement `connect` and `latest`."""

    id: str = ""
    name: str = ""
    website: str = ""
    fields: list[Field] = []
    poll_seconds: int = 60        # sensible default poll interval

    def __init__(self, cfg: dict[str, Any]):
        self.cfg = cfg

    def connect(self) -> None:
        """Authenticate. Raise AuthError/SourceError on failure."""

    def latest(self) -> Reading:
        """Return the most recent reading. Reconnect transparently if needed."""
        raise NotImplementedError

    def history(self, hours: float) -> list[Point]:
        """The readings of the last `hours`, oldest first. Empty where the service keeps none."""
        return []

    # helpers -----------------------------------------------------------
    @staticmethod
    def pick(people: list, want: Any, shown: str | None):
        """Which of the followed people this entry is about; each is (id, name, ...).

        A guess could put the wrong person's glucose under this name, so with several people and
        nothing that settles it the choice goes back to the person, in settings.
        """
        want = str(want or "").strip().lower()
        if want:
            hit = next((p for p in people if str(p[0]).lower() == want or p[1].lower() == want), None)
            if hit or len(people) == 1:
                return hit or people[0]
        elif len(people) == 1 or not shown:
            return people[0]
        else:
            # nothing chosen: stay with whom it has been showing, however the list is ordered
            hit = next((p for p in people if p[0] == shown), None)
            if hit:
                return hit
        raise SourceError("follow_pick:" + ", ".join(p[1] for p in people))

    def describe(self) -> str:
        return self.name

    @staticmethod
    def _mgdl_from_any(value: float, unit_hint: str = "") -> float:
        """Convert to mg/dL when the unit is known.

        The magnitude fallback this used to have — under 35, assume mmol — is gone, because
        guessing per value is wrong in the one place it must not be: a genuine severe hypo
        reported in mg/dL is under 35, and multiplying it by 18 turns the most dangerous reading
        of someone's day into an extreme high. Nothing in the app calls this without a unit
        today; if something ever needs to, the unit has to come from the response, not from how
        big the number happens to be.
        """
        if unit_hint == "mmol/L":
            return float(value) * MMOL_TO_MGDL
        if unit_hint == "mg/dL":
            return float(value)
        raise SourceError("bad_response", "glucose unit not reported; refusing to guess")


def clean_history(points, hours: float, now: float | None = None) -> list[Point]:
    """Past readings as the curve can use them: plausible, inside the window, one a minute, in order."""
    now = time.time() if now is None else now
    seen: set[int] = set()
    out: list[Point] = []
    for t, v in points:
        try:
            t, v = float(t), float(v)
        except (TypeError, ValueError):
            continue
        if not (math.isfinite(t) and math.isfinite(v)) or not 10 < v < 1000:
            continue
        if not now - hours * 3600 <= t <= now + 300:
            continue
        minute = round(t / 60)
        if minute in seen:
            continue
        seen.add(minute)
        out.append((t, v))
    return sorted(out)
