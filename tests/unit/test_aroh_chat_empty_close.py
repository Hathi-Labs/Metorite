"""Aroh turns on the closing call of an empty chat turn, and Metorite does not (task 6369).

Ishaan, the Aroh decider, decided on 2026-12-17: "Only change Aroh code.
Don't touch Metorite code." Aroh and Metorite share one code base, so the
change sits behind ``CHAT_EMPTY_CLOSE_ORGS``. Only the Aroh template turns it
on. The default in code stays empty, and the parity overlay and the local
production flags do not set it.

Fence (R7)::

    uv run pytest tests/unit/test_aroh_chat_empty_close.py -q
"""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TEMPLATE = ROOT / "deploy" / "gcp" / "env" / "app.env.template"
PARITY = ROOT / "deploy" / "gcp" / "parity" / "metorite_flags.env"
LOCAL_PROD = ROOT / "scripts" / "dev_up" / "prod_flags.env"
REGISTRY = ROOT / "packages" / "acb_common" / "acb_common" / "flag_registry.py"

_LINE = re.compile(r"^\s*(?:[a-z]+:)?CHAT_EMPTY_CLOSE_ORGS\s*=\s*(.*)$", re.M)


def _values(path: Path) -> list[str]:
    return [v.strip() for v in _LINE.findall(path.read_text(encoding="utf-8"))]


def test_the_aroh_template_turns_it_on_for_every_org() -> None:
    assert _values(TEMPLATE) == ["*"]


def test_the_registry_default_is_empty() -> None:
    src = REGISTRY.read_text(encoding="utf-8")
    assert re.search(r'^    chat_empty_close_orgs: str = ""$', src, re.M)


def test_the_parity_overlay_does_not_turn_it_on() -> None:
    assert _values(PARITY) == []


def test_the_local_production_flags_do_not_turn_it_on() -> None:
    if not LOCAL_PROD.exists():
        return
    assert all(v == "" for v in _values(LOCAL_PROD))
