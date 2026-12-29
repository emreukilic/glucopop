"""Configuration storage: %APPDATA%/GlucoPop/config.json (+ Windows Credential Manager for passwords).

The app follows one or more people: yourself, a child, a partner, a friend. Each one is an entry
in `people` with its own service and account; everything else (unit, thresholds, appearance) is
shared, because the widget has room for one set of rules and four people's numbers.

Credentials are keyed by the person's id, not by the service, so two people on the same service
do not overwrite each other's password — which is exactly what the single-account version did.
"""

from __future__ import annotations

import copy
import json
import os
import sys
import uuid
from pathlib import Path
from typing import Any

APP_NAME = "GlucoPop"
VERSION = "1.0.0"
BUNDLE_ID = "com.typehealthy.glucopop"   # macOS bundle and LaunchAgent label
REPO = "emreukilic/glucopop"
AUTHOR = "Emre Kılıç"
BRAND = "TypeHealthy"

SECRET_KEYS = ("password", "secret")
MAX_PEOPLE = 6          # the widget stops being readable beyond this
ROWS_SHOWN = 3          # how many of the others fit under the active one

DEFAULTS: dict[str, Any] = {
    "language": "tr",
    "people": [],           # [{id, name, source, cfg, alerts}]
    "active_id": "",
    "source": "",           # legacy single-account fields, kept for migration and for the wizard
    "source_cfg": {},
    "unit": "mg/dL",
    "low": 90,
    "high": 180,
    "urgent_low": 55,
    "refresh_seconds": 60,
    "stale_minutes": 15,
    "notify": True,
    "sound": True,
    "repeat_minutes": 15,
    "rapid": True,          # alerts for a fast rise or fall
    "night": False,         # separate low/high while it is night
    "night_start": 23 * 60, # minutes from midnight
    "night_end": 7 * 60,
    "night_low": 80,
    "night_high": 200,
    "snooze_until": 0,
    "opacity": 0.92,
    "size": "medium",
    "theme": "dark",        # dark | light | system
    "costume": "",          # "" | wizard | hero
    "scene": "potion",      # wizard's: potion | stars | tower
    "show_curve": True,
    "detail_hours": 3,
    "show_delta": True,
    "show_others": True,
    "always_on_top": True,
    "autostart": False,
    "pos": None,
    "setup_done": False,
}


def config_dir() -> Path:
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
    d = base / APP_NAME
    d.mkdir(parents=True, exist_ok=True)
    return d


CONFIG_PATH = config_dir() / "config.json"
HISTORY_PATH = CONFIG_PATH.with_name("history.json")


# --------------------------------------------------------------------------- secrets
def _keyring():
    try:
        import keyring  # type: ignore
        return keyring
    except Exception:
        return None


def _secret_name(owner: str, key: str) -> str:
    """`owner` is a person id now; it used to be a source id, and old entries are read once
    during migration under their old name."""
    return f"{owner}:{key}"


def save_secret(owner: str, key: str, value: str) -> bool:
    kr = _keyring()
    if not kr:
        return False
    try:
        kr.set_password(APP_NAME, _secret_name(owner, key), value)
        return True
    except Exception:
        return False


def load_secret(owner: str, key: str) -> str | None:
    kr = _keyring()
    if not kr:
        return None
    try:
        return kr.get_password(APP_NAME, _secret_name(owner, key))
    except Exception:
        return None


def delete_secret(owner: str, key: str) -> None:
    kr = _keyring()
    if not kr:
        return
    try:
        kr.delete_password(APP_NAME, _secret_name(owner, key))
    except Exception:
        pass


# --------------------------------------------------------------------------- people
def new_person(source: str = "", cfg: dict | None = None, name: str = "") -> dict[str, Any]:
    return {"id": uuid.uuid4().hex[:12], "name": name, "source": source,
            "cfg": dict(cfg or {}), "alerts": True}


def carelink_key(p: dict[str, Any] | None) -> str | None:
    """The Medtronic sign-in a person's row reads through, if it has one."""
    if not p or p.get("source") != "carelink" or not (p.get("cfg") or {}).get("username"):
        return None
    from .sources.carelink import vault_key  # local: config must stay importable without the sources package
    return vault_key(p["cfg"].get("region"), p["cfg"]["username"])


class Config:
    def __init__(self) -> None:
        # a deep copy: a shallow one shared DEFAULTS' own `people` list, so on a fresh install every
        # person added went into the module-level defaults, and into the next Config made
        self.data: dict[str, Any] = copy.deepcopy(DEFAULTS)
        self.load()

    # ----------------------------------------------------------------- people access
    @property
    def people(self) -> list[dict[str, Any]]:
        return self.data.setdefault("people", [])

    def person(self, pid: str) -> dict[str, Any] | None:
        return next((p for p in self.people if p["id"] == pid), None)

    def active(self) -> dict[str, Any] | None:
        return self.person(self.data.get("active_id", "")) or (self.people[0] if self.people else None)

    def set_active(self, pid: str) -> None:
        if self.person(pid):
            self.data["active_id"] = pid

    def upsert(self, person: dict[str, Any]) -> None:
        replaced = None
        for i, p in enumerate(self.people):
            if p["id"] == person["id"]:
                replaced = p
                self.people[i] = person
                break
        else:
            self.people.append(person)
        if not self.data.get("active_id"):
            self.data["active_id"] = person["id"]
        # signed in to another Medtronic account, or moved to another service: the old sign-in
        # goes, unless someone else still reads through it. (A row edited in place cannot be
        # compared with itself — callers pass a new dict, as the dialogs and the wizard do.)
        if replaced is not None and replaced is not person:
            self._retire_carelink(carelink_key(replaced))

    def remove(self, pid: str) -> None:
        leaving = self.person(pid)
        for k in SECRET_KEYS:
            delete_secret(pid, k)
        self.data["people"] = [p for p in self.people if p["id"] != pid]
        if self.data.get("active_id") == pid:
            self.data["active_id"] = self.people[0]["id"] if self.people else ""
        self._retire_carelink(carelink_key(leaving))

    def carelink_keys(self) -> set[str]:
        return {k for k in (carelink_key(p) for p in self.people) if k}

    def _retire_carelink(self, key: str | None) -> None:
        """A Medtronic sign-in can serve several people (one care-partner account, two children);
        it goes with the last row that uses it — from memory and from the Credential Manager."""
        if not key or key in self.carelink_keys():
            return
        from .sources.carelink import retire  # local: see carelink_key
        retire(key)

    def person_name(self, p: dict[str, Any]) -> str:
        """What to call someone in the widget: their own name, else whatever the service knows."""
        from . import sources  # local import: config must stay importable without the sources package
        return p.get("name") or (sources.SOURCES[p["source"]].name if p.get("source") in sources.SOURCES else "…")

    # ----------------------------------------------------------------- load / save
    def load(self) -> None:
        if CONFIG_PATH.exists():
            try:
                with open(CONFIG_PATH, encoding="utf-8") as f:
                    stored = json.load(f)
                self.data.update(stored)
            except Exception:
                pass

        legacy_src = self.data.get("source")
        if not self.data.get("people") and legacy_src:
            # Upgrading from the single-account version: the one account becomes the first
            # person, and its password moves from the source-keyed slot to a person-keyed one.
            p = new_person(legacy_src, self.data.get("source_cfg") or {})
            for k in SECRET_KEYS:
                if p["cfg"].get(k) == "__keyring__":
                    old = load_secret(legacy_src, k)
                    if old:
                        save_secret(p["id"], k, old)
            self.data["people"] = [p]
            self.data["active_id"] = p["id"]

        for p in self.people:
            p.setdefault("alerts", True)
            p.setdefault("name", "")
            cfg = dict(p.get("cfg") or {})
            for k in SECRET_KEYS:
                if cfg.get(k) == "__keyring__":
                    cfg[k] = load_secret(p["id"], k) or ""
            p["cfg"] = cfg
        if self.people and not self.person(self.data.get("active_id", "")):
            self.data["active_id"] = self.people[0]["id"]
        self._mirror_active()

    def _mirror_active(self) -> None:
        """Keep the legacy `source`/`source_cfg` pointing at the active person. The wizard and
        the credential form still speak that language; everything else reads `people`."""
        a = self.active()
        self.data["source"] = a["source"] if a else ""
        self.data["source_cfg"] = dict(a["cfg"]) if a else {}

    def save(self) -> None:
        out = dict(self.data)
        people_out = []
        for p in self.people:
            q = dict(p)
            cfg = dict(q.get("cfg") or {})
            for k in SECRET_KEYS:
                if cfg.get(k):
                    if save_secret(q["id"], k, cfg[k]):
                        cfg[k] = "__keyring__"
                    # else: stays in the json (fallback, file is user-only in %APPDATA%)
            q["cfg"] = cfg
            people_out.append(q)
        out["people"] = people_out
        a = self.active()
        out["source"] = a["source"] if a else ""
        out["source_cfg"] = {}      # never write the active copy: people[] is the only truth
        tmp = CONFIG_PATH.with_suffix(".tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(out, f, indent=2, ensure_ascii=False)
        os.replace(tmp, CONFIG_PATH)
        # A Medtronic sign-in is kept in memory until the row that uses it is on disk; now it is.
        keys = self.carelink_keys()
        if keys:
            from .sources.carelink import persist_pending  # local: see carelink_key
            persist_pending(keys)

    # ----------------------------------------------------------------- dict-ish access
    def __getitem__(self, k: str) -> Any:
        return self.data[k]

    def get(self, k: str, default: Any = None) -> Any:
        return self.data.get(k, default)

    def __setitem__(self, k: str, v: Any) -> None:
        self.data[k] = v

    def update(self, **kw: Any) -> None:
        self.data.update(kw)


# --------------------------------------------------------------------------- autostart
LAUNCH_AGENT = Path.home() / "Library" / "LaunchAgents" / f"{BUNDLE_ID}.plist"


def _autostart_windows(enabled: bool) -> None:
    import winreg  # type: ignore
    key = winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                         r"Software\Microsoft\Windows\CurrentVersion\Run", 0, winreg.KEY_SET_VALUE)
    if enabled:
        if getattr(sys, "frozen", False):
            cmd = f'"{sys.executable}"'
        else:
            pyw = Path(sys.executable).with_name("pythonw.exe")
            exe = pyw if pyw.exists() else Path(sys.executable)
            cmd = f'"{exe}" -m glucopop'
        winreg.SetValueEx(key, APP_NAME, 0, winreg.REG_SZ, cmd)
    else:
        try:
            winreg.DeleteValue(key, APP_NAME)
        except FileNotFoundError:
            pass
    winreg.CloseKey(key)


def _autostart_macos(enabled: bool) -> None:
    """A LaunchAgent, which is how macOS starts something at login without a Dock icon.

    `open -a` rather than the executable inside the bundle: launching the binary directly gives a
    process macOS does not recognise as the app, so the menu bar item appears under the wrong
    name and the single-instance check does not see it. RunAtLoad only — no KeepAlive, because a
    widget the user closed on purpose should stay closed until the next login.
    """
    if not enabled:
        LAUNCH_AGENT.unlink(missing_ok=True)
        return
    if getattr(sys, "frozen", False):
        # …/GlucoPop.app/Contents/MacOS/GlucoPop → …/GlucoPop.app
        app = Path(sys.executable).parents[2]
        args = ["/usr/bin/open", "-a", str(app)]
    else:
        args = [sys.executable, "-m", "glucopop"]
    items = "".join(f"<string>{a}</string>" for a in args)
    LAUNCH_AGENT.parent.mkdir(parents=True, exist_ok=True)
    LAUNCH_AGENT.write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">\n'
        '<plist version="1.0"><dict>'
        f'<key>Label</key><string>{BUNDLE_ID}</string>'
        f'<key>ProgramArguments</key><array>{items}</array>'
        '<key>RunAtLoad</key><true/>'
        '</dict></plist>\n', encoding="utf-8")


def set_autostart(enabled: bool) -> None:
    """Start with the computer. Best effort: a machine that refuses is not an error worth a dialog."""
    try:
        if sys.platform == "win32":
            _autostart_windows(enabled)
        elif sys.platform == "darwin":
            _autostart_macos(enabled)
    except Exception:
        pass
