"""Background poller + alert state machine (Qt-agnostic logic, Qt thread wrapper)."""

from __future__ import annotations

import time
import traceback
from typing import Optional

import requests
from PySide6.QtCore import QObject, QThread, Signal

from . import sources
from .i18n import tr
from .alerts import AlertEngine  # re-exported: app.py imports it from here
from .sources import AuthError, Reading, SourceError


# What a source raises, and what the person is told. Anything else is shown as it came.
AUTH_TEXT = {"llu_terms": "e_llu_terms", "carelink_login": "e_carelink_login", "dexcom_password": "e_dexcom_password",
             "eversense_refused": "e_eversense_refused", "eversense_denied": "e_eversense_denied"}
SOURCE_TEXT = {k: "e_" + k for k in (
    "no_data", "libre_no_connection", "medtrum_no_follow", "rate_limited", "carelink_no_patient",
    "carelink_unsupported", "carelink_forbidden", "session_expired", "bad_response",
    "eversense_no_follow", "eversense_unreachable")}
CARELINK_TEXT = {"WARM_UP": "e_cl_warmup", "SENSOR_OFF": "e_cl_sensor_off", "LOST_PUMP_SIGNAL": "e_cl_pump",
                 "BLUETOOTH_OFF": "e_cl_bluetooth"}


def error_text(err: BaseException) -> str:
    """Map an exception to a user-facing message."""
    msg = str(err)
    if isinstance(err, AuthError):
        if msg in AUTH_TEXT:
            return tr(AUTH_TEXT[msg])
        return tr("e_auth") + (f" ({msg})" if msg and msg not in ("invalid_credentials", "unauthorized") else "")
    if isinstance(err, SourceError):
        # Medtronic says why it has nothing to show; its words beat a generic guess
        if msg.startswith("carelink_status:"):
            return tr(CARELINK_TEXT.get(msg.split(":", 1)[1], "e_no_data"))
        if msg.startswith("follow_pick:"):
            return tr("e_follow_pick", names=msg.split(":", 1)[1].strip())
        return tr(SOURCE_TEXT[msg]) if msg in SOURCE_TEXT else msg
    if isinstance(err, requests.exceptions.SSLError):
        return tr("e_ssl")
    if isinstance(err, requests.Timeout):
        return tr("e_timeout")
    if isinstance(err, requests.RequestException):
        return tr("e_net", err=type(err).__name__)
    return f"{type(err).__name__}: {err}"


class Poller(QThread):
    """Polls the configured source; emits readings / errors to the GUI thread."""

    reading = Signal(object)      # Reading
    error = Signal(str)           # user-facing message
    state = Signal(str)           # 'connecting' | 'ok' | 'error'
    past = Signal(object)         # [(unix seconds, mg/dL)], for the curve

    def __init__(self, source_id: str, source_cfg: dict, interval: int = 60, parent: QObject | None = None):
        super().__init__(parent)
        self.source_id = source_id
        self.source_cfg = source_cfg
        self.interval = max(20, int(interval))
        self._stop = False
        self._wake = False
        self.last: Optional[Reading] = None

    def stop(self) -> None:
        self._stop = True
        self._wake = True

    def refresh_now(self) -> None:
        self._wake = True

    def run(self) -> None:  # noqa: C901
        self.state.emit("connecting")
        try:
            src = sources.create(self.source_id, self.source_cfg)
        except Exception as e:  # pragma: no cover
            self.error.emit(str(e))
            return
        backoff = 0
        asked = 0.0               # when the past was last asked for
        newest = 0.0              # the newest reading before this one
        while not self._stop:
            try:
                r = src.latest()
                self.last = r
                self.reading.emit(r)
                self.state.emit("ok")
                backoff = 0
                # The past is asked for at the start, once an hour after that, and when a stretch
                # was missed (the computer slept, the network was away). It only fills the curve:
                # a failure here is not a failure to read the glucose.
                missed = r.timestamp - newest > 600
                newest = max(newest, r.timestamp)
                if time.time() - asked > (300 if missed else 3600) and not self._stop:
                    asked = time.time()
                    try:
                        self.past.emit(src.history(24))
                    except Exception:  # noqa: BLE001
                        traceback.print_exc()
            except Exception as e:  # noqa: BLE001
                self.error.emit(error_text(e))
                self.state.emit("error")
                backoff = min(300, (backoff or 15) * 2)
                if isinstance(e, AuthError):
                    backoff = 300
                traceback.print_exc()

            # Align next poll with the expected next reading (~5 min cadence) when we have data
            wait = self.interval
            if backoff:
                wait = backoff
            elif self.last and self.last.timestamp:
                age = self.last.age_seconds
                if age < 300:
                    nxt = 300 - age + 15  # a little after the next expected sample
                    wait = min(self.interval, max(20, nxt)) if self.interval < nxt else nxt
            self._wake = False
            t_end = time.time() + wait
            while time.time() < t_end and not self._wake and not self._stop:
                self.msleep(250)


__all__ = ["AlertEngine", "Poller", "error_text"]
