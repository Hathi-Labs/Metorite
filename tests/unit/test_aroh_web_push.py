"""Phone notifications on an Aroh VM (task 7123, ``deploy/gcp/README.md`` §5f).

ONE switch, the metadata key ``aroh-web-push``, turns on web push and the
calendar reminders. These fences hold:

1. The key pair: the VM makes it one time, the gateway accepts it, and a later
   run gives the same pair. A bad file is a failure, never a new pair.
2. The render: ``off`` and a failure give two false switches and empty keys.
   ``on`` gives the pair and both switches. No output holds the private key.
3. The wiring: ``infra.sh`` always writes the key, production is ``on`` and
   the test stack is ``off``. No conf file holds a key.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from tests.unit.test_aroh_metorite_parity import _env_of, _parity_block, _render_with, needs_bash4

ROOT = Path(__file__).resolve().parents[2]
GCP = ROOT / "deploy" / "gcp"
NAMES = ("WEB_PUSH_ENABLED", "CALENDAR_REMINDERS", "VAPID_PRIVATE_KEY", "VAPID_PUBLIC_KEY", "VAPID_SUBJECT")
OFF = {"WEB_PUSH_ENABLED": "false", "CALENDAR_REMINDERS": "false",
       "VAPID_PRIVATE_KEY": "", "VAPID_PUBLIC_KEY": "", "VAPID_SUBJECT": ""}
PRIVATE, PUBLIC = "p" * 43, "B" + "q" * 86

needs_tools = pytest.mark.skipif(
    os.name == "nt" or not all(shutil.which(t) for t in ("bash", "openssl", "python3")),
    reason="needs a Linux shell with openssl and python3, as the VM has",
)


def _read(p: Path) -> str:
    return p.read_text(encoding="utf-8")


# ── 1. The key pair ─────────────────────────────────────────────────────────


def _keys(tmp_path: Path, path: str | None = None) -> subprocess.CompletedProcess[str]:
    """Run the real web_push.sh beside a small lib.sh, with a temp /etc/aroh."""
    etc, box = tmp_path / "etc", tmp_path / "gcp"
    box.mkdir(exist_ok=True)
    shutil.copy(GCP / "web_push.sh", box / "web_push.sh")
    (box / "lib.sh").write_text(
        f"AROH_ETC='{etc}'\nfail() {{ printf 'FAIL %s\\n' \"$*\" >&2; exit 1; }}\nrequire_aroh_vm() {{ :; }}\n",
        encoding="utf-8",
    )
    env = {**os.environ, **({"PATH": path} if path else {})}
    return subprocess.run(["bash", str(box / "web_push.sh"), "keys"], capture_output=True,
                          text=True, encoding="utf-8", env=env, timeout=60)


@needs_tools
def test_the_gateway_accepts_the_pair_and_a_second_run_keeps_it(tmp_path: Path):
    from gateway.push import flags

    first = _keys(tmp_path)
    assert first.returncode == 0, first.stderr
    private, public = first.stdout.split(" ")
    vapid, accepted = flags._vapid_pair(private, public)
    assert vapid is not None and accepted == public
    assert first.stderr == ""
    keys = tmp_path / "etc" / "web-push-vapid"
    assert keys.stat().st_mode & 0o777 == 0o600
    assert _keys(tmp_path).stdout == first.stdout
    assert [p.name for p in (tmp_path / "etc").iterdir()] == ["web-push-vapid"]


@needs_tools
def test_two_boxes_never_share_a_pair(tmp_path: Path):
    a, b = tmp_path / "a", tmp_path / "b"
    a.mkdir()
    b.mkdir()
    assert _keys(a).stdout != _keys(b).stdout


@needs_tools
@pytest.mark.parametrize("held", ["", "short", f"{PRIVATE} {PUBLIC} more", f"{PRIVATE}\n{PUBLIC}"])
def test_a_bad_file_is_a_failure_and_stays_as_it_is(tmp_path: Path, held: str):
    """A new pair ends every subscription, so the script never makes one over a file."""
    (tmp_path / "etc").mkdir()
    keys = tmp_path / "etc" / "web-push-vapid"
    keys.write_text(held, encoding="utf-8")
    r = _keys(tmp_path)
    assert r.returncode != 0 and r.stdout == ""
    assert keys.read_text(encoding="utf-8") == held
    assert PRIVATE not in r.stderr


@needs_tools
def test_two_halves_that_do_not_match_are_a_failure(tmp_path: Path):
    """The gateway sends nothing with such a pair, and /version still reads on."""
    a, b = tmp_path / "a", tmp_path / "b"
    a.mkdir()
    b.mkdir()
    private = _keys(a).stdout.split(" ")[0]
    public = _keys(b).stdout.split(" ")[1]
    keys = a / "etc" / "web-push-vapid"
    keys.write_text(f"{private} {public}\n", encoding="utf-8")
    r = _keys(a)
    assert r.returncode != 0 and r.stdout == ""
    assert private not in r.stderr
    assert keys.read_text(encoding="utf-8") == f"{private} {public}\n"


@needs_tools
def test_a_failed_openssl_leaves_no_file(tmp_path: Path):
    fake = tmp_path / "bin"
    fake.mkdir()
    (fake / "openssl").write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
    (fake / "openssl").chmod(0o755)
    r = _keys(tmp_path, f"{fake}:{os.environ['PATH']}")
    assert r.returncode != 0 and r.stdout == ""
    assert list((tmp_path / "etc").iterdir()) == []


# ── 2. The render ───────────────────────────────────────────────────────────


def _render(tmp_path: Path, switch: str, keys: str):
    """The real block and the real render: ``_parity_block`` of the harness
    holds the web push block too. *keys* is the shell body that stands for
    web_push.sh."""
    pre = (
        "_md_key_of_harness=\"$(declare -f md_key)\"; eval \"base_${_md_key_of_harness}\"\n"
        f"md_key() {{ case \"$1\" in instance/attributes/aroh-web-push) printf '%s' '{switch}' ;; "
        "*) base_md_key \"$1\" ;; esac; }\n"
        f"bash() {{ [ \"$1 $2\" = \"$GCP_DIR/web_push.sh keys\" ] || {{ command bash \"$@\"; return; }}; {keys}; }}\n"
    )
    return _render_with(tmp_path, "on", "off", pre=pre)


def _push_env(out: Path) -> dict[str, str]:
    env = _env_of(out / ".env")
    return {k: env[k] for k in NAMES}


@needs_bash4
@pytest.mark.parametrize("switch", ["", "off"])
def test_off_renders_two_false_switches_and_no_key(tmp_path: Path, switch: str):
    r, out = _render(tmp_path, switch, f"printf '%s' '{PRIVATE} {PUBLIC}'")
    assert r.returncode == 0, r.stderr
    assert _push_env(out) == OFF


@needs_bash4
def test_on_renders_the_pair_and_both_switches(tmp_path: Path):
    r, out = _render(tmp_path, "on", f"printf '%s' '{PRIVATE} {PUBLIC}'")
    assert r.returncode == 0, r.stderr
    assert _push_env(out) == {
        "WEB_PUSH_ENABLED": "true", "CALENDAR_REMINDERS": "true",
        "VAPID_PRIVATE_KEY": PRIVATE, "VAPID_PUBLIC_KEY": PUBLIC,
        "VAPID_SUBJECT": "https://app.example.test",
    }
    assert PRIVATE not in r.stdout + r.stderr


@needs_bash4
@pytest.mark.parametrize("keys", ["return 1", "printf ''", "printf 'short B'", f"printf '%s' '{PUBLIC} {PRIVATE}'"])
def test_on_with_no_pair_goes_on_with_push_off(tmp_path: Path, keys: str):
    r, out = _render(tmp_path, "on", keys)
    assert r.returncode == 0, r.stderr
    assert _push_env(out) == OFF
    assert "!! aroh-web-push is on" in r.stderr


@needs_bash4
def test_another_value_stops_the_render(tmp_path: Path):
    r, _ = _render(tmp_path, "yes", "return 1")
    assert r.returncode != 0
    assert "aroh-web-push must be on or off" in r.stderr


# ── 3. The wiring ───────────────────────────────────────────────────────────


def test_the_render_block_sits_where_the_harness_reads_it():
    """The render tests above read the block through ``_parity_block``."""
    assert _parity_block().count("instance/attributes/aroh-web-push") == 1


def test_infra_always_writes_the_key():
    infra = _read(GCP / "infra.sh")
    assert 'm="$m,aroh-web-push=${AROH_WEB_PUSH:-off}"' in infra
    assert 'case "$AROH_WEB_PUSH" in ""|on|off) ;;' in infra


def test_production_is_on_and_the_test_stack_is_off():
    for name, want in (("gcp.prod.conf", "on"), ("gcp.conf", "off")):
        assert re.findall(r"^AROH_WEB_PUSH=(\S*)", _read(GCP / name), re.M) == [want], name
    assert "| `aroh-web-push` | `off` (always written) |" in _read(GCP / "README.md")


def test_the_private_key_comes_only_from_the_vm():
    """The conf files, infra.sh and the metadata never carry it."""
    template = _read(GCP / "env" / "app.env.template").splitlines()
    assert template.count("VAPID_PRIVATE_KEY={{var:VAPID_PRIVATE_KEY}}") == 1
    render = _read(GCP / "render_env.sh")
    assert re.findall(r"\bvapid_private=(\S*)", render) == ['""', '"${BASH_REMATCH[1]}"']
    for p in [*GCP.glob("*.conf"), GCP / "infra.sh", *(GCP / "parity").glob("*.env")]:
        assert "VAPID" not in _read(p), p.name
