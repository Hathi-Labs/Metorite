"""Task 6336: the Gmail connect for every member of every org on an Aroh box.

Ishaan, 14 Dec 2026: email is the core feature, so the Gmail connect is open
to every member, with no member list. The gateway already supports it:
``gmail_connect_allowed()`` returns True for everyone when
``EMAIL_GMAIL_CONNECT`` is on and ``EMAIL_GMAIL_CONNECT_MEMBERS`` is empty.

The rules this file fences:

1. Only the explicit mode ``aroh-gmail-connect=all`` renders the flag on with
   an empty list. A missing key is ``members``, so a box that never set the
   mode keeps the list rule of task 5935.
2. In ``members`` mode the flag is on only when the list names a member.
3. A value that is neither ``members`` nor ``all`` stops the render.
4. ``infra.sh`` always writes the key, so ``members`` clears an old ``all``.
5. aroh-prod is ``all``.

Mutations (R7):

| # | Mutation | Test that fails |
|---|---|---|
| M1 | ``members`` mode with no list renders the flag on | ``test_members_mode_with_no_list_is_off`` |
| M2 | ``all`` keeps the member list | ``test_all_mode_opens_gmail_with_no_list`` |
| M3 | a missing key reads as ``all`` | ``test_a_missing_key_is_members_mode`` |
| M4 | an unknown value falls through | ``test_an_unknown_mode_stops_the_render`` |
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
GCP = ROOT / "deploy" / "gcp"
NAME_LINE = re.compile(r"^\s*([A-Z_][A-Z0-9_]*)=(.*)$")

needs_bash = pytest.mark.skipif(shutil.which("bash") is None, reason="needs bash")


def _read(p: Path) -> str:
    return p.read_text(encoding="utf-8")


def _names(text: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for line in text.splitlines():
        if line.lstrip().startswith("#"):
            continue
        m = NAME_LINE.match(line)
        if m:
            out[m.group(1)] = m.group(2)
    return out


def _gmail_block() -> str:
    """The real Gmail block of the render, up to the Router hop."""
    text = _read(GCP / "render_env.sh")
    start = text.index("# The Gmail connect (task 5935)")
    end = text.index("# The AI Router hop (task 5952)", start)
    return text[start:end]


def _render(tmp_path: Path, *, mode: str | None, members: str | None):
    """Run the block with stub metadata. ``None`` is a missing key."""
    md = {
        "instance/attributes/aroh-gmail-connect": mode,
        "instance/attributes/aroh-gmail-connect-members": members,
    }
    cases = "".join(
        f"    {k}) printf '%s' '{v}' ;;\n" for k, v in md.items() if v is not None
    )
    script = tmp_path / "gmail.sh"
    script.write_text(
        "set -euo pipefail\n"
        f". '{(GCP / 'lib.sh').as_posix()}'\n"
        "fail() { printf 'FAIL %s\\n' \"$*\" >&2; exit 1; }\n"
        "note() { printf 'NOTE %s\\n' \"$*\" >&2; }\n"
        "md_key() {\n  case \"$1\" in\n" + cases + "    *) printf '' ;;\n  esac\n}\n"
        + _gmail_block()
        + "printf 'connect=%s\\nmembers=%s\\n' \"$gmail_connect\" \"$gmail_members\"\n",
        encoding="utf-8", newline="\n",
    )
    r = subprocess.run(["bash", script.as_posix()], capture_output=True, text=True,
                       encoding="utf-8", env=dict(os.environ), timeout=60)
    out = dict(line.split("=", 1) for line in r.stdout.splitlines() if "=" in line)
    return r, out


# ── The render, with stubs ──────────────────────────────────────────────────


@needs_bash
def test_all_mode_opens_gmail_with_no_list(tmp_path: Path):
    r, out = _render(tmp_path, mode="all", members="a@dewin.in;b@dewin.in")
    assert r.returncode == 0, r.stderr
    assert out == {"connect": "true", "members": ""}
    assert "the Gmail list is not used" in r.stderr


@needs_bash
def test_all_mode_with_no_list_is_on(tmp_path: Path):
    r, out = _render(tmp_path, mode="all", members="none")
    assert r.returncode == 0, r.stderr
    assert out == {"connect": "true", "members": ""}


@needs_bash
def test_members_mode_keeps_the_list(tmp_path: Path):
    r, out = _render(tmp_path, mode="members", members="a@dewin.in;b@dewin.in")
    assert r.returncode == 0, r.stderr
    assert out == {"connect": "true", "members": "a@dewin.in,b@dewin.in"}


@needs_bash
def test_members_mode_with_no_list_is_off(tmp_path: Path):
    r, out = _render(tmp_path, mode="members", members="none")
    assert r.returncode == 0, r.stderr
    assert out == {"connect": "false", "members": ""}


@needs_bash
def test_a_missing_key_is_members_mode(tmp_path: Path):
    r, out = _render(tmp_path, mode=None, members=None)
    assert r.returncode == 0, r.stderr
    assert out == {"connect": "false", "members": ""}
    r, out = _render(tmp_path, mode=None, members="a@dewin.in")
    assert out == {"connect": "true", "members": "a@dewin.in"}


@needs_bash
@pytest.mark.parametrize("mode", ["yes", "on", "ALL", "*"])
def test_an_unknown_mode_stops_the_render(tmp_path: Path, mode: str):
    r, _ = _render(tmp_path, mode=mode, members="none")
    assert r.returncode != 0
    assert "aroh-gmail-connect must be members or all" in r.stderr


# ── The static wiring ───────────────────────────────────────────────────────


def test_the_template_takes_both_values_from_the_render():
    names = _names(_read(GCP / "env" / "app.env.template"))
    assert names["EMAIL_GMAIL_CONNECT"] == "{{var:EMAIL_GMAIL_CONNECT}}"
    assert names["EMAIL_GMAIL_CONNECT_MEMBERS"] == "{{var:EMAIL_GMAIL_CONNECT_MEMBERS}}"
    text = _read(GCP / "render_env.sh")
    assert '[EMAIL_GMAIL_CONNECT]="$gmail_connect"' in text
    assert '[EMAIL_GMAIL_CONNECT_MEMBERS]="$gmail_members"' in text


def test_infra_checks_and_always_writes_the_mode():
    text = _read(GCP / "infra.sh")
    assert 'case "$AROH_GMAIL_CONNECT" in ""|members|all) ;;' in text
    assert 'm="$m,aroh-gmail-connect=${AROH_GMAIL_CONNECT:-members}"' in text


def test_production_opens_gmail_to_every_member():
    assert _names(_read(GCP / "gcp.prod.conf"))["AROH_GMAIL_CONNECT"] == "all"
    # The test stack keeps the list rule.
    assert "AROH_GMAIL_CONNECT" not in _names(_read(GCP / "gcp.conf"))
