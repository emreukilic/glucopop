"""The last day of readings for each person, and what the summary says about them. No Qt.

Kept in %APPDATA%/GlucoPop/history.json, on this computer only, so the curve is there right after
a restart and fills in for services that send nothing but the latest value (Eversense).
"""

from __future__ import annotations

import hashlib
import json
import os
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Optional

from .sources import Point

KEEP = 24 * 3600 + 600
# A silence longer than this is a hole in the curve, not a line across it. Libre writes its past in
# quarter hours, so it has to be more than that.
GAP = 25 * 60


@dataclass
class Summary:
    average: float
    lowest: float
    highest: float
    in_range: int          # percent
    count: int


def account_key(person: dict[str, Any]) -> str:
    """Whose readings these are. A row moved to another account must not inherit the old curve."""
    cfg = person.get("cfg") or {}
    who = [person.get("source")] + [cfg.get(k) for k in ("username", "url", "patient", "follow_user", "region", "account_type")]
    return hashlib.sha1("|".join(str(x or "").strip().lower() for x in who).encode()).hexdigest()[:16]


class History:
    def __init__(self, path: Optional[Path] = None):
        self.path = path
        self._points: dict[str, dict[int, Point]] = {}      # person id -> minute -> reading
        self._keys: dict[str, str] = {}
        self._saved = time.time()
        self._dirty = False
        self._load()

    # ------------------------------------------------------------------ people
    def sync(self, people: Iterable[dict[str, Any]]) -> None:
        """Forgets whoever is gone, and whoever now reads from another account."""
        live = {p["id"]: account_key(p) for p in people}
        for pid in list(self._points):
            if live.get(pid) != self._keys.get(pid):
                del self._points[pid]
                self._dirty = True
        self._keys = live

    # ------------------------------------------------------------------ readings
    def add(self, pid: str, points: Iterable[Point], now: Optional[float] = None) -> None:
        now = time.time() if now is None else now
        rows = self._points.setdefault(pid, {})
        for t, v in points:
            if now - KEEP <= t <= now + 300:
                rows[round(t / 60)] = (float(t), float(v))
                self._dirty = True
        for minute in [m for m, (t, _) in rows.items() if t < now - KEEP]:
            del rows[minute]

    def points(self, pid: str, hours: float = 24, now: Optional[float] = None) -> list[Point]:
        now = time.time() if now is None else now
        return sorted(p for p in self._points.get(pid, {}).values() if p[0] >= now - hours * 3600)

    def delta(self, pid: str) -> Optional[float]:
        """The change since the reading about five minutes before the newest one."""
        pts = self.points(pid, 1)
        if len(pts) < 2:
            return None
        t, v = pts[-1]
        before = [(abs(t - a - 300), b) for a, b in pts[:-1] if 180 <= t - a <= 420]
        return v - min(before)[1] if before else None

    # ------------------------------------------------------------------ disk
    def _load(self) -> None:
        if not self.path or not self.path.exists():
            return
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            for pid, row in data.items():
                self._keys[pid] = str(row["key"])
                self.add(pid, [(float(t), float(v)) for t, v in row["points"]])
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            self._points, self._keys = {}, {}        # a damaged file costs the curve, nothing else
        self._dirty = False

    def save(self, force: bool = False) -> None:
        """Every five minutes at most, and on the way out."""
        if not self.path or not self._dirty or (not force and time.time() - self._saved < 300):
            return
        data = {pid: {"key": self._keys.get(pid, ""), "points": [[round(t), round(v, 1)] for t, v in self.points(pid)]}
                for pid in self._points}
        try:
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(data), encoding="utf-8")
            os.replace(tmp, self.path)
            self._saved, self._dirty = time.time(), False
        except OSError:
            pass


def runs(points: list[Point]) -> list[list[Point]]:
    """The curve in unbroken pieces."""
    out: list[list[Point]] = []
    for p in points:
        if not out or p[0] - out[-1][-1][0] > GAP:
            out.append([])
        out[-1].append(p)
    return out


def summarize(points: list[Point], low: float, high: float) -> Optional[Summary]:
    """Average, lowest, highest and the share of time in range.

    Each reading counts for the time it stands for: until the next one, never longer than a gap.
    Counting readings instead would let the last hour, read every minute, outweigh the hours before
    it, which some services send in quarter hours.
    """
    if not points:
        return None
    weights = []
    for i, (t, _) in enumerate(points):
        step = points[i + 1][0] - t if i + 1 < len(points) else 60.0
        weights.append(step if step <= GAP else 300.0)
    total = sum(weights) or 1.0
    values = [v for _, v in points]
    good = sum(w for w, v in zip(weights, values) if low <= v <= high) / total
    share = round(100 * good)
    if share == 100 and good < 1:
        share = 99                  # not all of it, so it does not say all of it
    return Summary(sum(w * v for w, v in zip(weights, values)) / total, min(values), max(values), share, len(points))
