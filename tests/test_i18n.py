"""Every language says everything English says, with the same blanks to fill in."""

import re
from pathlib import Path

import pytest

from glucopop.i18n import LANGUAGES, STRINGS

BLANK = re.compile(r"\{\w+\}")


@pytest.mark.parametrize("lang", [c for c, _ in LANGUAGES])
def test_complete(lang):
    en, other = STRINGS["en"], STRINGS[lang]
    assert set(en) == set(other)
    for k in en:
        assert other[k].strip(), k
        assert set(BLANK.findall(en[k])) == set(BLANK.findall(other[k])), k


def test_every_key_in_the_code_exists():
    root = Path(__file__).parent.parent / "glucopop"
    for f in root.rglob("*.py"):
        if "locales" in f.parts:
            continue
        for k in re.findall(r"""\btr\(\s*["'](\w+)["']""", f.read_text(encoding="utf-8")):
            assert k in STRINGS["en"], f"{f.name}: {k}"


def test_every_key_reached_through_a_table_exists():
    from glucopop import core, sources

    keys = [*core.AUTH_TEXT.values(), *core.SOURCE_TEXT.values(), *core.CARELINK_TEXT.values()]
    for sid, info in sources.SOURCE_INFO.items():
        keys += [info["sub"], info["desc"]]
        for f in sources.SOURCES[sid].fields:
            keys += [f.label_key, *([f.help_key] if f.help_key else []), *(k for _, k in f.choices or [])]
    assert [k for k in keys if k not in STRINGS["en"]] == []
