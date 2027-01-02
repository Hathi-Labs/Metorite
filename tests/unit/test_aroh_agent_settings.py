"""Task 7489: the Aroh settings list names three agent settings and one of Projects.

Each of them has a value in the env file of its reader, or a reason in
``EXCLUDED`` of ``scripts/aroh_parity_snapshot.py``, and never both. So a
person can see that a setting is off, and why. The test reads the env
templates and the overlays as text, and it renders nothing. It fences (R7):

1. A setting with no value and no reason, and a setting with both.
2. A value in the env file of a service that does not read the setting.
3. A value of ``AGENT_CLAIM_SCOPE_MODES`` that its reader drops.
4. A line of ``AGENT_OAUTH_LIMIT_ENABLED`` that is not ``true`` or ``false``.
5. A later snapshot of Metorite that turns on a setting which waits.
"""
from __future__ import annotations

import importlib.util
from pathlib import Path
from types import ModuleType

import pytest
from acb_auth.agent_oauth import _parse_claim_scope

ROOT = Path(__file__).resolve().parents[2]
GCP = ROOT / "deploy" / "gcp"

#: The files that fill the env of each service.
GATEWAY = ("env/app.env.template", "parity/metorite_flags.env", "parity/decide.env")
EDGE = ("env/agent_edge.env.template", "parity/agent_edge.env")

#: Each setting, with the files of the service that reads it.
SETTINGS: dict[str, tuple[str, ...]] = {
    "AGENT_WRITE_FENCE_ORGS": GATEWAY,
    "AGENT_CLAIM_SCOPE_MODES": GATEWAY,
    "AGENT_OAUTH_LIMIT_ENABLED": EDGE,
    "PROJECTS_DELETED_LOOKUP_ORGS": GATEWAY,
}


def _snapshot() -> ModuleType:
    path = ROOT / "scripts" / "aroh_parity_snapshot.py"
    spec = importlib.util.spec_from_file_location("aroh_parity_snapshot_7489", path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _values(name: str, files: tuple[str, ...]) -> list[str]:
    """Each value that *files* give to *name*. A comment line is no value."""
    out: list[str] = []
    for fname in files:
        for line in (GCP / fname).read_text(encoding="utf-8").splitlines():
            key, sep, value = line.partition("=")
            if sep and key.strip() == name:
                out.append(value.strip())
    return out


def _problem(values: list[str], reason: str) -> str | None:
    if "" in values:
        return "has an empty line: write a value, or take the line out"
    if values and reason:
        return "has a value and a reason: take it out of EXCLUDED"
    if not values and not reason:
        return "has no value and no reason: give it one of the two"
    return None


def _dropped(raw: str) -> list[str]:
    """The parts of a claim scope value that the reader of the product drops."""
    return [p for p in raw.split(",") if p.strip() and not _parse_claim_scope(p)]


@pytest.mark.parametrize("name", sorted(SETTINGS))
def test_each_setting_has_a_value_or_a_reason(name: str) -> None:
    reason = _snapshot().EXCLUDED.get(name, "").strip()
    problem = _problem(_values(name, SETTINGS[name]), reason)
    assert problem is None, f"{name} {problem}"


@pytest.mark.parametrize("name", sorted(SETTINGS))
def test_no_value_sits_in_a_file_that_its_reader_never_reads(name: str) -> None:
    other = EDGE if SETTINGS[name] is GATEWAY else GATEWAY
    assert not _values(name, other), f"{name} is in {other}, and that service does not read it"


def test_a_claim_scope_value_has_a_form_that_its_reader_keeps() -> None:
    for raw in _values("AGENT_CLAIM_SCOPE_MODES", GATEWAY):
        assert not _dropped(raw), f"the reader drops {_dropped(raw)}: write it as *=warn"


def test_the_switch_of_the_edge_is_true_or_false() -> None:
    values = _values("AGENT_OAUTH_LIMIT_ENABLED", EDGE)
    assert set(values) <= {"true", "false"}, f"write true or false, not {values}"


@pytest.mark.parametrize(("raw", "kept"), [
    ("*=warn", True), ("*=refuse", True), ("*=off", True), ("", True),
    ("*:warn", False), ("*", False), ("warn", False), ("*=on", False),
    ("*=warn,acme=warn", False), ("${CLAIM_SCOPE}", False),
])
def test_the_form_check_finds_a_dropped_pair(raw: str, kept: bool) -> None:
    assert (not _dropped(raw)) is kept


@pytest.mark.parametrize(("values", "reason", "good"), [
    (["*"], "", True), ([], "it waits", True), ([], "", False), (["*"], "it waits", False),
    ([""], "", False), ([""], "it waits", False),
])
def test_the_list_check_finds_a_gap(values: list[str], reason: str, good: bool) -> None:
    assert (_problem(values, reason) is None) is good


@pytest.mark.parametrize(("name", "value"), [
    ("AGENT_WRITE_FENCE_ORGS", "*"), ("AGENT_CLAIM_SCOPE_MODES", "*=warn"),
    ("PROJECTS_DELETED_LOOKUP_ORGS", "*"),
])
def test_a_snapshot_of_metorite_turns_on_no_setting_that_waits(name: str, value: str) -> None:
    snap = _snapshot()
    if name not in snap.EXCLUDED:
        pytest.skip(f"{name} has its own value on Aroh now")
    assert snap.classify(name, value)[0] == "skip"
