"""Dexcom Share data source (G6 / G7 / ONE / ONE+).

Requirements on the user's side:
  * Dexcom app -> Share enabled with at least one follower invited.
  * Credentials are the *sharer's* Dexcom account (username / e-mail / phone).
Endpoints and application id follow the well-known pydexcom implementation.
"""

from __future__ import annotations

import re
from typing import Any

import requests

from .base import AuthError, Field, Point, Reading, Source, SourceError

# The id Share expects from the app signing in: one for the American and the international servers,
# another for Japan's.
APPLICATION_ID = "d89443d2-327c-4a6f-89e5-496bbb0317db"
APPLICATION_IDS = {"jp": "d8665ade-9673-4e27-9ff6-92db4ce13d13"}
NO_ID = "00000000-0000-0000-0000-000000000000"
BASES = {
    "ous": "https://shareous1.dexcom.com/ShareWebServices/Services/",
    "us": "https://share2.dexcom.com/ShareWebServices/Services/",
    "jp": "https://share.dexcom.jp/ShareWebServices/Services/",
}
TREND_MAP = {
    "None": "NONE", "DoubleUp": "DoubleUp", "SingleUp": "SingleUp", "FortyFiveUp": "FortyFiveUp",
    "Flat": "Flat", "FortyFiveDown": "FortyFiveDown", "SingleDown": "SingleDown",
    "DoubleDown": "DoubleDown", "NotComputable": "NotComputable", "RateOutOfRange": "RateOutOfRange",
    # numeric legacy values
    0: "NONE", 1: "DoubleUp", 2: "SingleUp", 3: "FortyFiveUp", 4: "Flat", 5: "FortyFiveDown",
    6: "SingleDown", 7: "DoubleDown", 8: "NotComputable", 9: "RateOutOfRange",
}


class DexcomShare(Source):
    id = "dexcom"
    name = "Dexcom Share"
    website = "https://clarity.dexcom.eu/"
    poll_seconds = 60
    fields = [
        Field("username", "f_dexcom_user", "text", help_key="h_dexcom_user"),
        Field("password", "f_password", "password"),
        Field("region", "f_region", "choice",
              choices=[("ous", "r_ous"), ("us", "r_us"), ("jp", "r_jp")], default="ous"),
    ]

    def __init__(self, cfg: dict[str, Any]):
        super().__init__(cfg)
        self.base = BASES.get(cfg.get("region", "ous"), BASES["ous"])
        self.app_id = APPLICATION_IDS.get(cfg.get("region", "ous"), APPLICATION_ID)
        self.session = requests.Session()
        self.session.headers.update({
            "Accept-Encoding": "application/json",
            "Content-Type": "application/json",
            "User-Agent": "Dexcom Share/3.0.2.11 CFNetwork/711.2.23 Darwin/14.0.0",
        })
        self.account_id: str | None = None
        self.session_id: str | None = None

    # ------------------------------------------------------------------ http
    def _post(self, endpoint: str, json: dict | None = None, params: dict | None = None):
        r = self.session.post(self.base + endpoint, json=json or {}, params=params, timeout=20)
        if r.status_code == 500:
            # Dexcom returns structured errors with 500
            try:
                err = r.json()
            except ValueError:
                err = {}
            code = err.get("Code", "")
            msg = err.get("Message", r.text[:200])
            if code in ("SessionIdNotFound", "SessionNotValid"):
                raise _SessionExpired(msg)
            # A refused password, as opposed to an account that is not there. On some accounts Share
            # refuses the right password until it has been changed once, so this has its own message.
            if code in ("AccountPasswordInvalid", "SSO_AuthenticatePasswordInvalid"):
                raise AuthError("dexcom_password")
            if code in ("SSO_AuthenticateAccountNotFound", "AccountNotFound", "InvalidArgument"):
                raise AuthError(msg or code)
            if code == "SSO_AuthenticateMaxAttemptsExceeed":
                raise AuthError("Too many failed attempts – wait 10 minutes")
            raise SourceError(f"{code}: {msg}")
        if r.status_code in (401, 403):
            raise AuthError("Unauthorized")
        r.raise_for_status()
        return r.json()

    # ------------------------------------------------------------------ api
    def connect(self) -> None:
        user = str(self.cfg["username"]).strip()
        pwd = self.cfg["password"]
        if not user or not pwd:
            raise AuthError("Missing credentials")
        payload = {"accountName": user, "password": pwd, "applicationId": self.app_id}
        self.account_id = _id_from(self._post("General/AuthenticatePublisherAccount", payload), "accountId")
        if not self.account_id or self.account_id == NO_ID:
            raise AuthError("Account not found")
        self.session_id = _id_from(self._post(
            "General/LoginPublisherAccountById",
            {"accountId": self.account_id, "password": pwd, "applicationId": self.app_id},
        ), "sessionId")
        if not self.session_id or self.session_id == NO_ID:
            self.session_id = None
            raise AuthError("Login failed")

    def _read(self, count: int = 2) -> list[dict]:
        return self._post(
            "Publisher/ReadPublisherLatestGlucoseValues",
            params={"sessionId": self.session_id, "minutes": 1440, "maxCount": count},
        )

    def _rows(self, count: int = 2) -> list[dict]:
        if not self.session_id:
            self.connect()
        try:
            return self._read(count)
        except _SessionExpired:
            self.connect()
            return self._read(count)

    def history(self, hours: float) -> list[Point]:
        """Share already returns a series; the live reading just asks for two of them."""
        rows = self._rows(min(288, int(hours * 12) + 12))
        return [(_parse_wt(r.get("WT") or r.get("ST") or r.get("DT")), r.get("Value")) for r in rows]

    def latest(self) -> Reading:
        rows = self._rows()
        if not rows:
            raise SourceError("no_data")
        row = rows[0]
        ts = _parse_wt(row.get("WT") or row.get("ST") or row.get("DT"))
        prev = rows[1] if len(rows) > 1 else None
        delta = (float(row["Value"]) - float(prev["Value"])) if prev else None
        return Reading(
            mgdl=float(row["Value"]),
            trend=TREND_MAP.get(row.get("Trend"), "NONE"),
            timestamp=ts,
            source=self.name,
            extra={"delta": delta},
        )


class _SessionExpired(SourceError):
    pass


def _id_from(v: Any, key: str) -> str | None:
    """The id in an answer that comes either bare or wrapped.

    Older accounts get a bare UUID back; newer ones, of the G7 and ONE+ era, get
    {"accountId": "<uuid>"}. Taken as it came, the wrapped one was sent on where an id belongs and
    Share refused it, so newer accounts could not sign in at all.
    """
    if isinstance(v, str):
        return v.strip() or None
    if isinstance(v, dict):
        for k, inner in v.items():
            if k.lower() == key.lower() and isinstance(inner, str) and inner.strip():
                return inner.strip()
    return None


def _parse_wt(s: str | None) -> float:
    """'Date(1690000000000)' or 'Date(1690000000000-0400)' -> unix seconds (UTC)."""
    if not s:
        return 0.0
    m = re.search(r"Date\((\d+)", s)
    return int(m.group(1)) / 1000.0 if m else 0.0
