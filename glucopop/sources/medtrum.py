"""Medtrum TouchCare (A6 / A7 / Nano) via EasyView.

Two account types:
  * patient : the wearer's own EasyView account (easyview.medtrum.eu/v3)
  * follow  : an EasyFollow follower account
EasyView reports glucose in mmol/L.
"""

from __future__ import annotations

import base64
import json
import math
import re
import time
from datetime import datetime, timezone
from typing import Any

import requests

from .base import MMOL_TO_MGDL, AuthError, Field, Point, Reading, Source, SourceError

# glucoseRate -> normalised trend
RATE_MAP = {0: "Flat", 8: "Flat", 1: "FortyFiveUp", 2: "SingleUp", 3: "DoubleUp",
            4: "FortyFiveDown", 5: "SingleDown", 6: "DoubleDown"}
SERVERS = [("https://easyview.medtrum.eu", "r_medtrum_eu"),
           ("https://easyview.medtrum.fr", "r_medtrum_fr"),
           ("https://easyview.medtrum.com", "r_medtrum_global")]


class MedtrumEasyView(Source):
    id = "medtrum"
    name = "Medtrum EasyView"
    website = "https://easyview.medtrum.eu/v3/#/monitor"
    poll_seconds = 60
    fields = [
        Field("account_type", "f_medtrum_type", "choice",
              choices=[("patient", "medtrum_patient"), ("follow", "medtrum_follow")], default="patient",
              help_key="h_medtrum_type"),
        Field("username", "f_email", "text"),
        Field("password", "f_password", "password"),
        Field("server", "f_server", "choice", choices=SERVERS, default="https://easyview.medtrum.eu"),
        Field("follow_user", "f_medtrum_follow_user", "text", required=False, help_key="h_medtrum_follow_user"),
    ]

    def __init__(self, cfg: dict[str, Any]):
        super().__init__(cfg)
        self.base = str(cfg.get("server") or SERVERS[0][0]).rstrip("/")
        self.mode = cfg.get("account_type", "patient")
        self.session = requests.Session()
        if self.mode == "follow":
            self.session.headers.update({
                "DevInfo": "Android 12;Xiaomi vayu;Android 12",
                "AppTag": "v=1.2.70(112);n=eyfo;p=android",
                "User-Agent": "okhttp/3.5.0",
            })
        else:
            # Look like the EasyView v3 web app – the server stalls non-browser requests.
            self.session.headers.update({
                "AppTag": "v=3.0.2(15);n=eyvw",
                "Accept": "application/json, text/plain, */*",
                "Accept-Language": "tr-TR,tr;q=0.9,en-US;q=0.8,en;q=0.7",
                "Content-Type": "application/json",
                "Origin": self.base,
                "Referer": self.base + "/v3/",
                "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                               "(KHTML, like Gecko) Chrome/129.0.0.0 Safari/537.36"),
                "X-Requested-With": "XMLHttpRequest",
            })
        self.uid: str | None = None
        self.realname = ""
        self._ok = False
        self._followed = ""                 # whom a follow account is showing, for the history call

    @staticmethod
    def _refused(again: bool, detail: Any = None) -> SourceError:
        """A refused sign-in means two different things depending on when it happens.

        On the first attempt it can be the password. But EasyView keeps one session per account,
        and GlucoPop on the phone or a browser tab may hold it: that session ends this one, the
        retry signs in again, and when the two collide the retry is refused as well. Nothing is
        wrong with the password there, and the next attempt will usually work.
        """
        return SourceError("session_expired") if again else AuthError(str(detail or "invalid_credentials"))

    # ------------------------------------------------------------------ patient
    def _p_login(self, again: bool = False) -> None:
        r = self.session.post(self.base + "/v3/api/v2.0/login",
                              json={"user_name": self.cfg["username"], "password": self.cfg["password"],
                                    "user_type": "P"}, timeout=40)
        if r.status_code in (401, 403):
            raise self._refused(again)
        r.raise_for_status()
        d = r.json()
        if d.get("error", 1) != 0:
            raise self._refused(again, d.get("msg"))
        try:
            self.uid = str(int(d["uid"]))
        except (KeyError, TypeError, ValueError):
            raise SourceError("bad_response") from None
        self.realname = d.get("realname", "")

    def _p_status(self, days_ago: int = 0) -> dict:
        """The status of one UTC day, which is how EasyView's own page asks for it."""
        start = int(time.time() // 86400 * 86400) - days_ago * 86400
        param = base64.b64encode(json.dumps({"ts": [start, start + 86399], "tz": 0}).encode()).decode()
        r = self.session.get(f"{self.base}/api/v2.1/monitor/{self.uid}/status", params={"param": param}, timeout=40)
        if r.status_code in (401, 403):
            raise _SessionExpired()
        r.raise_for_status()
        body = r.json()
        if body.get("error") not in (0, None):
            # An ended session mostly comes as a 200 with an error in it, in the account's language
            msg = str(body.get("msg") or body.get("error"))
            if str(body.get("error")) == "1001" or re.search(r"session|login|log in|oturum|giriş|giris|token|yetki", msg, re.I):
                raise _SessionExpired()
            raise SourceError(msg)
        return body

    def _p_body(self) -> dict:
        if not self.uid:
            self._p_login()
        try:
            return self._p_status()
        except _SessionExpired:
            self.session.cookies.clear()
            self.uid = None
            self._p_login(again=True)
            try:
                return self._p_status()
            except _SessionExpired:
                raise SourceError("session_expired") from None

    def _p_history(self, hours: float) -> list[Point]:
        points = pick_series(self._p_body())
        # The day asked for is the UTC one, which in Türkiye begins at 03:00: what lies before it is
        # in yesterday's. That is a bonus; if it fails, today's series stands.
        if time.time() - hours * 3600 < time.time() // 86400 * 86400:
            try:
                points = points + pick_series(self._p_status(1))
            except Exception:  # noqa: BLE001
                pass
        return points

    def _p_latest(self) -> Reading:
        body = self._p_body()
        ss = (body.get("data") or {}).get("sensor_status") or {}
        if ss.get("glucose") is None:
            raise SourceError("no_data")
        return self._reading(ss, self.realname)

    # ------------------------------------------------------------------ follow
    def _f_login(self, again: bool = False) -> None:
        r = self.session.post(self.base + "/mobile/ajax/login",
                              data={"apptype": "Follow", "user_name": self.cfg["username"],
                                    "password": self.cfg["password"], "platform": "google", "user_type": "M"},
                              timeout=20)
        r.raise_for_status()
        try:
            d = r.json()
        except ValueError:
            d = {}
        if d.get("res") == "ERR" or d.get("error") not in (None, 0):
            raise self._refused(again, d.get("msg"))
        self._ok = True

    def _f_data(self) -> dict:
        r = self.session.get(self.base + "/mobile/ajax/logindata", timeout=20)
        r.raise_for_status()
        return r.json()

    def _f_latest(self) -> Reading:
        if not self._ok:
            self._f_login()
        body = self._f_data()
        if body.get("res") == "ERR" or "monitorlist" not in body:
            self.session.cookies.clear()
            self._f_login(again=True)
            body = self._f_data()
        if body.get("res") == "ERR":
            raise SourceError(str(body.get("msg")))
        monitors = body.get("monitorlist") or []
        if not monitors:
            raise SourceError("medtrum_no_follow")
        want = (self.cfg.get("follow_user") or "").strip().lower()
        chosen = None
        if want:
            chosen = next((m for m in monitors if str(m.get("username", "")).lower() == want), None)
            if chosen is None:
                raise SourceError("follow user not found: " + ", ".join(str(m.get("username")) for m in monitors))
        else:
            chosen = monitors[0]
        self._followed = str(chosen.get("username") or "")
        ss = chosen.get("sensor_status") or {}
        if ss.get("glucose") is None:
            raise SourceError("no_data")
        return self._reading(ss, str(chosen.get("username", "")))

    def _f_history(self, hours: float) -> list[Point]:
        """EasyFollow keeps the series behind a download call, asked by the followed user's name.

        The window is written as a clock time with no zone, and which zone the service reads it in
        is not documented: it is asked for half a day wider on both sides, which covers any zone.
        A row is [id, time, -, glucose, status, rate]; a warm-up row ("H") carries no reading.
        """
        if not self._followed:
            self._f_latest()
        if not self._followed:
            return []

        def stamp(t: float) -> str:
            return datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%d %H:%M:%S")

        def ask() -> dict:
            r = self.session.get(self.base + "/mobile/ajax/download", timeout=40, params={
                "flag": "sg", "st": stamp(time.time() - (hours + 14) * 3600),
                "et": stamp(time.time() + 14 * 3600), "user_name": self._followed})
            r.raise_for_status()
            return r.json()

        body = ask()
        if body.get("res") == "ERR":
            self.session.cookies.clear()
            self._f_login(again=True)
            body = ask()
        if body.get("res") == "ERR":
            raise SourceError(str(body.get("msg") or "download refused"))
        rows = [(_time(x[1]), _number(x[3])) for x in body.get("data") or []
                if isinstance(x, list) and len(x) >= 4 and not (len(x) > 4 and str(x[4]) == "H")]
        return _to_mgdl([(t, v) for t, v in rows if t > 0 and v > 0])

    # ------------------------------------------------------------------ common
    def history(self, hours: float) -> list[Point]:
        return self._f_history(hours) if self.mode == "follow" else self._p_history(hours)

    def _reading(self, ss: dict, person: str) -> Reading:
        return Reading(
            mgdl=float(ss["glucose"]) * MMOL_TO_MGDL,
            trend=RATE_MAP.get(int(ss.get("glucoseRate", 0) or 0), "NONE"),
            timestamp=float(ss["updateTime"]),
            source=self.name,
            person=person,
            extra={"status": ss.get("status"), "battery": ss.get("batteryPercent")},
        )

    def connect(self) -> None:
        if not self.cfg.get("username") or not self.cfg.get("password"):
            raise AuthError("Missing credentials")
        self._f_login() if self.mode == "follow" else self._p_login()

    def latest(self) -> Reading:
        return self._f_latest() if self.mode == "follow" else self._p_latest()


class _SessionExpired(SourceError):
    pass


TIME_KEYS = ("updateTime", "time", "timestamp", "ts", "recordTime", "collectTime", "dataTime", "measureTime",
             "createTime", "uploadTime", "datetime", "date", "dt", "t", "x", 0)
VALUE_KEYS = ("glucose", "value", "sg", "sgv", "bg", "glucoseValue", "bloodGlucose", "bgValue", "gv", "mmol",
              "mgdl", "v", "y", 1)


def _number(x: Any) -> float:
    try:
        return float(x)
    except (TypeError, ValueError):
        return math.nan


def _time(x: Any) -> float:
    """Unix seconds from seconds, milliseconds, a numeric string or a date string; NaN otherwise."""
    n = _number(x)
    if math.isnan(n) and isinstance(x, str):
        try:
            n = datetime.fromisoformat(x.strip().replace("Z", "+00:00")).timestamp()
        except ValueError:
            return math.nan
    return n / 1000 if n > 1e11 else n


def _to_mgdl(points: list[Point]) -> list[Point]:
    """The unit belongs to the series, not to a value in it: 39 mg/dL is a severe low, and scaled
    alone as if it were mmol/L it would be drawn at 702. Only when every value fits under what a
    sensor can say in mmol/L is the series that."""
    usable = [v for _, v in points if math.isfinite(v) and v > 0]
    scale = MMOL_TO_MGDL if usable and max(usable) < 34 else 1.0
    return [(t, v * scale) for t, v in points]


def pick_series(body: Any) -> list[Point]:
    """The day's readings inside a status answer.

    Where EasyView puts them is not documented and has changed between versions, so this takes the
    longest array whose rows carry both a time and a value. Rows missing one (a warm-up, a
    calibration, a gap marker) are tolerated; an array of something else is not.
    """
    best: list[Point] = []

    def column(rows: list[dict], keys: tuple, read, skip=None):
        for k in keys:
            have = [r[k] for r in rows if r.get(k) is not None]
            if k != skip and len(have) > 1 and len(have) >= len(rows) * 0.6 and all(math.isfinite(read(x)) for x in have):
                return k
        return None

    def walk(node: Any, depth: int) -> None:
        nonlocal best
        if depth > 6:
            return
        if isinstance(node, dict):
            for v in node.values():
                walk(v, depth + 1)
        elif isinstance(node, list):
            rows = [{0: x[0], 1: x[1]} if isinstance(x, list) else x for x in node
                    if isinstance(x, dict) or (isinstance(x, list) and len(x) >= 2)]
            tk = column(rows, TIME_KEYS, _time) if len(rows) > len(best) else None
            vk = column(rows, VALUE_KEYS, _number, tk) if tk is not None else None
            if vk is not None:
                found = [(_time(r[tk]), _number(r[vk])) for r in rows if r.get(tk) is not None and r.get(vk) is not None]
                if len(found) > len(best):
                    best = _to_mgdl(found)
            for x in node:
                walk(x, depth + 1)

    walk(body, 0)
    return best
