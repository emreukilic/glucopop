"""Tiny i18n: tr(key) looks up the active language, falls back to English, then the key."""

from __future__ import annotations

from .locales import az, de, en, es, tr as _tr

_LANG = "tr"

STRINGS: dict[str, dict[str, str]] = {
    "en": en.STRINGS, "tr": _tr.STRINGS, "de": de.STRINGS, "es": es.STRINGS, "az": az.STRINGS,
}

LANGUAGES = [("tr", "Türkçe"), ("en", "English"), ("de", "Deutsch"), ("es", "Español"), ("az", "Azərbaycanca")]


def set_language(lang: str) -> None:
    global _LANG
    _LANG = lang if lang in STRINGS else "en"


def get_language() -> str:
    return _LANG


def tr(key: str, **kw) -> str:
    s = STRINGS.get(_LANG, {}).get(key) or STRINGS["en"].get(key) or key
    if kw:
        try:
            s = s.format(**kw)
        except (KeyError, IndexError):
            pass
    return s


def age_text(seconds: int) -> str:
    if seconds < 60:
        return tr("ago_now")
    m = seconds // 60
    if m < 60:
        return tr("ago_min", m=m)
    return tr("ago_hr", h=m // 60, m=m % 60)
