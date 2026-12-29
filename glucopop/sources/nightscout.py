"""Nightscout – the universal bridge.

Anyone uploading to a Nightscout site (xDrip+, Juggluco, AAPS, Loop, xDrip4iOS, CareLink
follower, LinX/AiDEX or Sibionics via companion apps...) can use this source.
Also works with the xDrip+ built-in web service ("http://<phone-ip>:17580") and
Juggluco's web server ("http://<phone-ip>:17580") on the local network.
"""

from __future__ import annotations

import hashlib
import math
import re
from typing import Any
from urllib.parse import parse_qsl

import requests

from .base import TREND_ARROW, AuthError, Field, Point, Reading, Source, SourceError
from .carelink import TRENDS

# Nightscout's words for arrows Dexcom has no word for
SPELLED = {"NOT COMPUTABLE": "NotComputable", "RATE OUT OF RANGE": "RateOutOfRange",
           "TripleUp": "DoubleUp", "TripleDown": "DoubleDown"}

# The bridges that bring Medtronic CareLink into Nightscout write one Medtronic arrow as Single, two
# as Double and three as Triple, so their words are one step steeper than what they mean.
MEDTRONIC_BRIDGE = re.compile(r"^(connect-|connect://|nightscout-connect://minimedcarelink/)", re.I)
MEDTRONIC_STEP = {"SingleUp": "FortyFiveUp", "DoubleUp": "SingleUp", "TripleUp": "DoubleUp",
                  "SingleDown": "FortyFiveDown", "DoubleDown": "SingleDown", "TripleDown": "DoubleDown"}


def trend_of(row: dict) -> str:
    """The arrow of one entry in GlucoPop's terms; a direction it does not know is no arrow."""
    direction, device = str(row.get("direction") or "NONE"), str(row.get("device") or "")
    if MEDTRONIC_BRIDGE.match(device):
        own = row.get("lastSGTrend")
        if isinstance(own, str) and own:
            return TRENDS.get(own.upper()) or "NONE"
        if direction in MEDTRONIC_STEP:
            return MEDTRONIC_STEP[direction]
        if direction == "Flat" and device.lower().startswith("nightscout-connect:"):
            return "NONE"              # written both for steady and for no trend at all
    direction = SPELLED.get(direction, direction)
    return direction if direction in TREND_ARROW else "NONE"


def address(raw: Any) -> tuple[str, str]:
    """(site, token) from however the address was pasted: with ?token=…, a page's or an API call's
    address, a trailing slash. http:// stays as typed: xDrip+ and Juggluco on the home network
    answer on nothing else."""
    s = str(raw or "").strip()
    if not s:
        return "", ""
    if not re.match(r"^[a-z][a-z0-9+.-]*://", s, re.I):
        s = "https://" + s
    s, _, query = s.split("#", 1)[0].partition("?")
    token = next((v for k, v in parse_qsl(query) if k.lower() == "token"), "")
    return re.sub(r"/api/v\d+(/.*)?$", "", s, flags=re.I).rstrip("/"), token.strip()


class Nightscout(Source):
    id = "nightscout"
    name = "Nightscout"
    website = ""
    poll_seconds = 60
    fields = [
        Field("url", "f_ns_url", "url", help_key="h_ns_url"),
        Field("secret", "f_ns_secret", "password", required=False, help_key="h_ns_secret"),
    ]

    def __init__(self, cfg: dict[str, Any]):
        super().__init__(cfg)
        url, token = address(cfg.get("url"))
        self.url = url
        self.website = url
        self.secret = str(cfg.get("secret", "") or "").strip() or (f"token={token}" if token else "")
        self.session = requests.Session()
        self.session.headers.update({"Accept": "application/json", "User-Agent": "GlucoPop"})
        if self.secret and not self.secret.lower().startswith("token=") and "-" not in self.secret[:20]:
            # classic API_SECRET -> sha1 header
            self.session.headers["api-secret"] = hashlib.sha1(self.secret.encode()).hexdigest()

    def _params(self, count: int = 2) -> dict:
        p = {"count": count}
        s = self.secret
        if s and ("-" in s[:20] or s.lower().startswith("token=")):
            # access token (subject-xxxx style) -> query param
            p["token"] = s.split("=", 1)[1] if s.lower().startswith("token=") else s
        return p

    def connect(self) -> None:
        if not self.url:
            raise AuthError("Missing URL")
        r = self.session.get(self.url + "/api/v1/status.json", params=self._params(), timeout=15)
        if r.status_code in (401, 403):
            raise AuthError("unauthorized")
        r.raise_for_status()

    def _entries(self, count: int) -> list[dict]:
        r = self.session.get(self.url + "/api/v1/entries/sgv.json", params=self._params(count), timeout=15)
        if r.status_code in (401, 403):
            raise AuthError("unauthorized")
        r.raise_for_status()
        rows = r.json()
        return rows if isinstance(rows, list) else []

    def history(self, hours: float) -> list[Point]:
        # some uploaders write every minute, most every five
        rows = self._entries(min(1500, math.ceil(hours * 12) + 20))
        return [((x.get("date") or x.get("mills") or 0) / 1000.0, x.get("sgv")) for x in rows]

    def latest(self) -> Reading:
        rows = self._entries(2)
        if not rows:
            raise SourceError("no_data")
        row = rows[0]
        direction = trend_of(row)
        ts_ms = row.get("date") or row.get("mills") or 0
        delta = None
        if len(rows) > 1 and rows[1].get("sgv") is not None:
            delta = float(row["sgv"]) - float(rows[1]["sgv"])
            gap = (float(ts_ms) - float(rows[1].get("date") or rows[1].get("mills") or 0)) / 1000
            # Medtronic's "no arrow" is steady only when the last five minutes really were
            if (direction == "NONE" and MEDTRONIC_BRIDGE.match(str(row.get("device") or ""))
                    and 180 <= gap <= 420 and abs(delta) < 5):
                direction = "Flat"
        return Reading(
            mgdl=float(row["sgv"]),
            trend=direction,
            timestamp=float(ts_ms) / 1000.0,
            source=self.name,
            extra={"device": row.get("device"), "delta": delta},
        )
