"""Eversense (E3 and 365) through Eversense NOW, the follower app. Beta.

There is no public API and no developer programme: the sign-in presents itself as Eversense's own
follower app, as the community reader does, and Eversense could change or close it any day. What
comes back is each followed person's latest value and nothing more, so there is no history: the
curve fills with what GlucoPop has seen while it was running.
"""

from __future__ import annotations

import math
import re
import time
from datetime import datetime, timedelta, timezone
from typing import Any

import requests

from .base import MMOL_TO_MGDL, AuthError, Field, Reading, Source, SourceError

HOSTS = {
    "us": ("https://usiamapi.eversensedms.com/connect/token", "https://usapialpha.eversensedms.com/api/care/"),
    # the hosts Eversense's own apps use outside the US; not yet confirmed with this app
    "ous": ("https://ousiamapialpha.eversensedms.com/connect/token", "https://ousalphaapiservices.eversensedms.com/api/care/"),
}
CLIENT_ID = "eversenseMMAiOS"
CLIENT_SECRET = 'vYL4yrvM_E"K'
RENEW = 300          # sign in again this long before the token runs out

# The arrow's position in the Eversense app's own list. Like Libre it has five, the steepest
# meaning more than 2 mg/dL a minute. 6 and 7 have never been seen in a real answer.
TREND_MAP = {1: "SingleDown", 2: "FortyFiveDown", 3: "Flat", 4: "FortyFiveUp", 5: "SingleUp",
             6: "DoubleDown", 7: "DoubleUp"}

_TIME = re.compile(r"^(\d{4})-(\d\d)-(\d\d)[T ](\d\d):(\d\d)(?::(\d\d)(?:\.(\d{1,7}))?)?(Z|[+-]\d\d:?\d\d)?$", re.I)


def _field(o: Any, name: str) -> Any:
    """A field whatever the case of its name: the spelling differs between Eversense's apps."""
    if isinstance(o, dict):
        for k, v in o.items():
            if str(k).lower() == name.lower():
                return v
    return None


def parse_time(s: Any) -> float:
    """CGTime names no zone and is UTC. The year-1 placeholder of someone without a reading is 0."""
    m = _TIME.match(s.strip()) if isinstance(s, str) else None
    if not m or int(m[1]) < 2000:
        return 0.0
    try:
        dt = datetime(*(int(m[i]) for i in range(1, 6)), int(m[6] or 0), tzinfo=timezone.utc)
    except ValueError:
        return 0.0
    zone = m[8]
    if zone and zone.upper() != "Z":
        digits = zone[1:].replace(":", "")
        shift = timedelta(hours=int(digits[:2]), minutes=int(digits[2:]))
        dt = dt + shift if zone[0] == "-" else dt - shift
    return dt.timestamp()


def to_mgdl(value: Any) -> float:
    """The number decides the unit: Eversense measures 40–400 mg/dL, and nothing under 30 is that."""
    try:
        v = float(value)
    except (TypeError, ValueError):
        return math.nan
    if not math.isfinite(v) or v <= 0:
        return math.nan
    return v * MMOL_TO_MGDL if v < 30 else v


class _Refused(AuthError):
    def __init__(self):
        super().__init__("eversense_denied")


def _num(v: Any) -> int:
    try:
        return int(v)
    except (TypeError, ValueError):
        return 0


class EversenseNow(Source):
    id = "eversense"
    name = "Eversense NOW"
    website = "https://www.eversensediabetes.com/"
    poll_seconds = 60
    fields = [
        Field("username", "f_email", "text", help_key="h_eversense_user"),
        Field("password", "f_password", "password"),
        Field("region", "f_region", "choice", choices=[("ous", "r_ous"), ("us", "r_us")], default="ous"),
        Field("patient", "f_follow", "text", required=False, help_key="h_follow_pick"),
    ]

    def __init__(self, cfg: dict[str, Any]):
        super().__init__(cfg)
        self.token_url, self.care_url = HOSTS["us" if cfg.get("region") == "us" else "ous"]
        self.session = requests.Session()
        self.token: str | None = None
        self.until = 0.0
        self._shown: str | None = None     # whose reading this entry has been showing

    def connect(self) -> None:
        user, pwd = str(self.cfg.get("username") or "").strip(), self.cfg.get("password") or ""
        if not user or not pwd:
            raise AuthError("Missing credentials")
        self.token, self.until = None, 0.0
        r = self.session.post(self.token_url, timeout=25, headers={"Accept": "application/json"}, data={
            "grant_type": "password", "client_id": CLIENT_ID, "client_secret": CLIENT_SECRET,
            "username": user, "password": pwd})
        if r.status_code in (400, 401, 403):
            try:
                code = str((r.json() or {}).get("error") or "")
            except (ValueError, AttributeError):
                code = ""
            # the app's own credentials turned away is every account at once, not a wrong password
            raise AuthError("eversense_refused" if code in ("invalid_client", "unauthorized_client")
                            else "invalid_credentials")
        self._common(r)
        body = self._json(r)
        token = _field(body, "access_token")
        if not isinstance(token, str) or not token:
            raise AuthError("invalid_credentials")
        try:
            life = float(_field(body, "expires_in"))
        except (TypeError, ValueError):
            life = 0.0
        self.token, self.until = token, time.time() + life if life > 0 else 0.0

    @staticmethod
    def _common(r: Any) -> None:
        if r.status_code == 404:
            raise SourceError("eversense_unreachable")
        if r.status_code == 429:
            raise SourceError("rate_limited")
        if r.status_code >= 400:
            raise SourceError(f"HTTP {r.status_code}")

    @staticmethod
    def _json(r: Any) -> Any:
        try:
            return r.json()
        except ValueError:
            raise SourceError("bad_response") from None

    def _list(self) -> list[Any]:
        r = self.session.get(self.care_url + "GetFollowingPatientList", timeout=25,
                             headers={"Authorization": f"Bearer {self.token}", "Accept": "application/json"})
        if r.status_code in (401, 403):
            raise _Refused()
        self._common(r)
        rows = self._json(r)
        if not isinstance(rows, list):
            raise SourceError("bad_response")
        return rows

    def _people(self) -> list[tuple[str, str, Any]]:
        if not self.token or (self.until and self.until - RENEW <= time.time()):
            self.connect()
        try:
            rows = self._list()
        except _Refused:
            self.connect()               # once; refused again with a fresh token is reported
            rows = self._list()
        out = []
        for row in rows:
            uid = str(_field(row, "userName") or "").strip()
            name = f"{str(_field(row, 'firstName') or '').strip()} {str(_field(row, 'lastName') or '').strip()}".strip()
            if uid:
                out.append((uid, name or uid, row))
        return out

    def latest(self) -> Reading:
        people = self._people()
        if not people:
            raise SourceError("eversense_no_follow")
        uid, name, row = self.pick(people, self.cfg.get("patient"), self._shown)
        self._shown = uid
        ts, mgdl = parse_time(_field(row, "CGTime")), to_mgdl(_field(row, "CurrentGlucose"))
        if not ts or not math.isfinite(mgdl):
            raise SourceError("no_data")
        return Reading(mgdl=mgdl, trend=TREND_MAP.get(_num(_field(row, "GlucoseTrend")), "NONE"),
                       timestamp=ts, source=self.name, person=name)
