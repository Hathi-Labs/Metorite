"""Task 6336: public sign-up on an Aroh box, with no AI for a new org.

Ishaan, 14 Dec 2026: "Let's turn on public signups. People will be able to
use Aroh as a platform, but they won't be able to use the AI features until we
turn it on in the operator console."

The rules this file fences:

1. One metadata key, ``aroh-self-serve-signup``, sets
   ``SELF_SERVE_SIGNUP_ENABLED`` in BOTH env files, so the workbench form and
   the gateway route never disagree. A missing key is off. A value that is not
   ``on`` or ``off`` stops the render.
2. ``infra.sh`` always writes the key, so ``off`` clears an old ``on``.
3. The gateway env says ``SELF_SERVE_SIGNUP_CONSOLE_MIRROR=off``. The box key
   holds no ``provision`` capability, so a sign-up org is never mirrored onto
   the Console and gets no AI until the operator enables it.
4. No env line of either template holds a bare ``*``. While sign-up is on, a
   ``*`` org list reads as off, so Dewin and Kaveri would lose a feature.
5. aroh-prod turns sign-up on. The test stack keeps it off.
6. Sign-up is on only when the deployment arm is proven on that boot. With
   the org key, every org of the box bills Dewin's Console org.
7. The workbench refuses a Google address that Google did not verify.
8. Once sign-up has been on, the org key fails CLOSED: on a boot where the
   arm is not proven, the render blanks the org key and turns the Router hop
   off, so no org (a stranger's org included) chats on Dewin's credits.

Mutations (R7):

| # | Mutation | Test that fails |
|---|---|---|
| M1 | a missing key reads as on | ``test_a_missing_key_is_off`` |
| M2 | an unknown value falls through | ``test_an_unknown_value_stops_the_render`` |
| M3 | the gateway file keeps a literal ``false`` | ``test_both_env_files_take_the_one_value`` |
| M4 | the mirror line is dropped | ``test_the_gateway_never_mirrors_a_signup`` |
| M5 | sign-up stays on with the org key | ``test_signup_needs_the_proven_deployment_arm`` |
| M6 | the verified-email rule is dropped | ``test_google_must_have_verified_the_address`` |
| M7 | the org key stays when the arm fails | ``test_the_org_key_fails_closed_once_signup_was_on`` |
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
ENV = GCP / "env"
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


def _signup_block() -> str:
    """The real sign-up lines of the render."""
    text = _read(GCP / "render_env.sh")
    start = text.index("# Public sign-up (task 6336)")
    end = text.index("# The Gmail connect (task 5935)", start)
    return text[start:end]


def _render(tmp_path: Path, value: str | None):
    """Run the block with a stub metadata key. ``None`` is a missing key."""
    case = f"    instance/attributes/aroh-self-serve-signup) printf '%s' '{value}' ;;\n" if value is not None else ""
    script = tmp_path / "signup.sh"
    script.write_text(
        "set -euo pipefail\n"
        "fail() { printf 'FAIL %s\\n' \"$*\" >&2; exit 1; }\n"
        "md_key() {\n  case \"$1\" in\n" + case + "    *) printf '' ;;\n  esac\n}\n"
        + _signup_block()
        + "printf 'signup=%s\\n' \"$signup\"\n",
        encoding="utf-8", newline="\n",
    )
    return subprocess.run(["bash", script.as_posix()], capture_output=True, text=True,
                          encoding="utf-8", env=dict(os.environ), timeout=60)


@needs_bash
@pytest.mark.parametrize(("value", "want"), [("on", "true"), ("off", "false")])
def test_on_and_off(tmp_path: Path, value: str, want: str):
    r = _render(tmp_path, value)
    assert r.returncode == 0, r.stderr
    assert r.stdout.strip() == f"signup={want}"


@needs_bash
def test_a_missing_key_is_off(tmp_path: Path):
    r = _render(tmp_path, None)
    assert r.returncode == 0, r.stderr
    assert r.stdout.strip() == "signup=false"


@needs_bash
@pytest.mark.parametrize("value", ["true", "yes", "ON", "1", "*"])
def test_an_unknown_value_stops_the_render(tmp_path: Path, value: str):
    r = _render(tmp_path, value)
    assert r.returncode != 0
    assert "aroh-self-serve-signup must be on or off" in r.stderr


def test_both_env_files_take_the_one_value():
    for tpl in ("app.env.template", "workbench.env.local.template"):
        names = _names(_read(ENV / tpl))
        assert names["SELF_SERVE_SIGNUP_ENABLED"] == "{{var:SELF_SERVE_SIGNUP_ENABLED}}", tpl
    assert '[SELF_SERVE_SIGNUP_ENABLED]="$signup"' in _read(GCP / "render_env.sh")


def test_the_gateway_never_mirrors_a_signup():
    assert _names(_read(ENV / "app.env.template"))["SELF_SERVE_SIGNUP_CONSOLE_MIRROR"] == "off"


def test_no_env_line_holds_a_bare_star():
    for tpl in ENV.glob("*.template"):
        for name, value in _names(_read(tpl)).items():
            assert value.strip().strip("'\"") != "*", f"{tpl.name}: {name}=*"


def test_infra_checks_and_always_writes_the_key():
    text = _read(GCP / "infra.sh")
    assert 'case "$AROH_SELF_SERVE_SIGNUP" in ""|on|off) ;;' in text
    assert 'm="$m,aroh-self-serve-signup=${AROH_SELF_SERVE_SIGNUP:-off}"' in text


def test_production_turns_signup_on_and_the_test_stack_does_not():
    assert _names(_read(GCP / "gcp.prod.conf"))["AROH_SELF_SERVE_SIGNUP"] == "on"
    assert "AROH_SELF_SERVE_SIGNUP" not in _names(_read(GCP / "gcp.conf"))


def _gate_block() -> str:
    text = _read(GCP / "render_env.sh")
    start = text.index("# Public sign-up needs the proven deployment arm (task 6336)")
    end = text.index("# The Outlook connect (task 6209)", start)
    return text[start:end]


@needs_bash
@pytest.mark.parametrize(
    ("signup", "armed", "want"),
    [("true", "true", "true"), ("true", "false", "false"),
     ("false", "true", "false"), ("false", "false", "false")],
)
def test_signup_needs_the_proven_deployment_arm(tmp_path: Path, signup: str, armed: str, want: str):
    script = tmp_path / "gate.sh"
    script.write_text(
        "set -euo pipefail\n"
        "note() { printf 'NOTE %s\\n' \"$*\" >&2; }\n"
        f"signup={signup}\ncc_router_depl={armed}\n"
        + _gate_block()
        + "printf 'signup=%s\\n' \"$signup\"\n",
        encoding="utf-8", newline="\n",
    )
    r = subprocess.run(["bash", script.as_posix()], capture_output=True, text=True,
                       encoding="utf-8", env=dict(os.environ), timeout=60)
    assert r.returncode == 0, r.stderr
    assert r.stdout.strip() == f"signup={want}"
    if signup == "true" and armed == "false":
        assert "sign-up stays off" in r.stderr


def test_the_gate_runs_after_the_arm_and_before_the_var_table():
    text = _read(GCP / "render_env.sh")
    arm = text.index("    cc_router_depl=true\n")
    gate = text.index("# Public sign-up needs the proven deployment arm (task 6336)")
    table = text.index('[SELF_SERVE_SIGNUP_ENABLED]="$signup"')
    assert arm < gate < table


def test_google_must_have_verified_the_address():
    names = _names(_read(ENV / "workbench.env.local.template"))
    assert names["AUTH_GOOGLE_REQUIRE_EMAIL_VERIFIED"] == "true"


def _fail_closed_block() -> str:
    text = _read(GCP / "render_env.sh")
    start = text.index("# The org key fails CLOSED once sign-up has been on (task 6336, review P0).")
    end = text.index("declare -A var=(", start)
    return text[start:end]


@needs_bash
@pytest.mark.parametrize(
    ("signup_key", "armed", "marker", "closed"),
    [
        ("true", "true", False, False),   # the proven arm: nothing changes
        ("true", "false", False, True),   # sign-up on, arm failed: closed
        ("false", "false", True, True),   # sign-up was on before: closed
        ("false", "false", False, False),  # never on: the org key stays (Dewin only)
        ("false", "true", True, False),   # proven arm, old marker: nothing changes
    ],
)
def test_the_org_key_fails_closed_once_signup_was_on(
    tmp_path: Path, signup_key: str, armed: str, marker: bool, closed: bool
):
    etc = tmp_path / "etc"
    etc.mkdir()
    if marker:
        (etc / "signup-was-on").write_text("", encoding="utf-8")
    script = tmp_path / "closed.sh"
    script.write_text(
        "set -euo pipefail\n"
        "note() { printf 'NOTE %s\\n' \"$*\" >&2; }\n"
        "declare -A cache=([cc-org-key]=KEEP)\n"
        f"AROH_ETC='{etc.as_posix()}'\n"
        f"signup_key={signup_key}\ncc_router_depl={armed}\nrouter_serving=true\n"
        + _fail_closed_block()
        + "printf 'key=%s\\nrouter=%s\\n' \"${cache[cc-org-key]}\" \"$router_serving\"\n",
        encoding="utf-8", newline="\n",
    )
    r = subprocess.run(["bash", script.as_posix()], capture_output=True, text=True,
                       encoding="utf-8", env=dict(os.environ), timeout=60)
    assert r.returncode == 0, r.stderr
    if closed:
        assert r.stdout.split() == ["key=", "router=false"]
        assert "no org gets AI" in r.stderr
    else:
        assert r.stdout.split() == ["key=KEEP", "router=true"]
    # Sign-up being on leaves the marker, and nothing here ever removes it.
    assert (etc / "signup-was-on").exists() == (marker or signup_key == "true")


def test_the_fail_closed_step_runs_after_every_router_write():
    text = _read(GCP / "render_env.sh")
    block = text.index("# The org key fails CLOSED once sign-up has been on (task 6336, review P0).")
    last_router_write = text.rindex("  router_serving=true\n", 0, block)
    assert last_router_write < block < text.index("declare -A var=(", block)
    assert text.index('signup_key="$signup"') < text.index("# Public sign-up needs the proven deployment arm")


@needs_bash
def test_the_marker_is_written_on_a_new_vm_with_no_etc_folder(tmp_path: Path):
    etc = tmp_path / "etc" / "aroh"  # does not exist yet
    script = tmp_path / "fresh.sh"
    script.write_text(
        "set -euo pipefail\n"
        "note() { :; }\n"
        "declare -A cache=([cc-org-key]=KEEP)\n"
        f"AROH_ETC='{etc.as_posix()}'\n"
        "signup_key=true\ncc_router_depl=true\nrouter_serving=true\n"
        + _fail_closed_block(),
        encoding="utf-8", newline="\n",
    )
    r = subprocess.run(["bash", script.as_posix()], capture_output=True, text=True,
                       encoding="utf-8", env=dict(os.environ), timeout=60)
    assert r.returncode == 0, r.stderr
    assert (etc / "signup-was-on").exists()
