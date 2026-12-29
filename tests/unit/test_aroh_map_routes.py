"""Task 7196 (D270): on Aroh, the map routes are on only while their key is there.

Runbook: ``deploy/gcp/README.md`` §7b. The render tests run the REAL
``render_env.sh`` on the fake VM of ``test_aroh_github_app.py`` (fake ``curl``,
``sudo`` and ``psql``). Nothing reaches Google or openrouteservice. They fence
(R7):

1. ``MAPS_ORS_API_KEY`` and ``MAPS_ROUTE_ORGS`` agree in each state of the
   secret, with and without the parity overlay, and the render ends well.
2. No output line holds the value, and no other file holds it.
3. A base64 key with ``=``, ``+`` and ``/`` arrives as it is.
4. No conf file and no overlay holds the key or the flag.
5. ``infra.sh secrets`` reports the missing secret and never makes it.
"""
from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from tests.unit.test_aroh_github_app import _GCLOUD, GCP, Vm, _exe, _read, needs_bash4

SID = "maps-ors-api-key"
NAME = f"aroh-prod-{SID}"
ORG = "11111111-2222-3333-4444-555555555555"

# Fake values, built at run time so that no literal reaches the secret scan.
HEX = "5b3c" * 14
PADDED = "eyJv" + "cmci" * 20 + "=="
FULL_BASE64 = "aB+/" * 15 + "-_.="

GOOD = {"hex": HEX, "padded": PADDED, "full-base64": FULL_BASE64, "a newline at the end": PADDED + "\n"}
BAD = {
    "empty": "",
    "space": f"{HEX} {HEX}",
    "double-quote": f'"{HEX}"',
    "quote": f"{HEX}'",
    "newline": f"{HEX}\nMAPS_ROUTE_ORGS=*",
    "carriage-return": f"{HEX}\r",
    "command": f"{HEX}$(id)",
    "comment": f"{HEX}#x",
    "accent": f"{HEX}\u00e9",
    "backslash": f"{HEX}\\",
}
CODES = ["400", "403", "404", "503"]


@pytest.fixture
def vm(tmp_path: Path) -> Vm:
    return Vm(tmp_path)


def _parity_on(vm: Vm) -> None:
    """Parity on, and the deployment arm proven, so the render merges the overlays."""
    vm.meta("instance/attributes/aroh-metorite-parity", "on")
    vm.meta("instance/attributes/aroh-cc-deployment-key", "on")
    (vm.tmp / "run").mkdir(exist_ok=True)
    (vm.tmp / "run" / "cc-ai-arm").write_text("armed\n", encoding="utf-8")
    vm.etc.mkdir(exist_ok=True)
    (vm.etc / "cc-deployment-key").write_text("cc_depl_" + "k7" * 12 + "\n", encoding="utf-8")


def _answer(vm: Vm, code: str, times: int = 3) -> None:
    (vm.fake / "secrets" / f"{NAME}.code").write_text(f"{code}\n" * times, encoding="utf-8")


def _render(vm: Vm, parity: bool) -> tuple[dict[str, str], str]:
    if parity:
        _parity_on(vm)
    r = vm.render()
    assert r.returncode == 0, r.stderr
    assert "Env files done" in r.stdout
    env = vm.env()  # it refuses a name that is there two times
    assert env.get("MAPS_ORGS") == ("*" if parity else None), "the overlay did not do what this case needs"
    return env, r.stdout + r.stderr


def _files_with(vm: Vm, text: str) -> list[str]:
    """Each file that the render left, except the fake Secret Manager."""
    return [str(p.relative_to(vm.tmp)) for p in vm.tmp.rglob("*")
            if p.is_file() and vm.fake not in p.parents and text in p.read_text(encoding="utf-8", errors="replace")]


def _said(out: str) -> str:
    lines = [ln.strip() for ln in out.splitlines() if "the map routes are" in ln]
    assert len(lines) == 1, lines
    assert NAME in lines[0]
    return lines[0]


def _route_on(env: dict[str, str], monkeypatch: pytest.MonkeyPatch) -> bool:
    """The real reader of the gateway, on the env that the render wrote."""
    import acb_common
    from acb_common import maps_flag

    fake = SimpleNamespace(**{k.lower(): v for k, v in env.items()})
    monkeypatch.setattr(acb_common, "get_settings", lambda: fake)
    return maps_flag.route_on(ORG)


# ── 1 to 3. The render, in each state of the secret ──────────────────────────


@needs_bash4
@pytest.mark.parametrize("parity", [False, True], ids=["no-overlay", "overlay"])
@pytest.mark.parametrize("state", sorted(GOOD))
def test_a_good_key_renders_the_key_and_the_flag(
    vm: Vm, state: str, parity: bool, monkeypatch: pytest.MonkeyPatch,
) -> None:
    vm.secret(SID, GOOD[state])
    env, out = _render(vm, parity)
    key = GOOD[state].rstrip("\n")
    assert env["MAPS_ORS_API_KEY"] == key
    assert env["MAPS_ROUTE_ORGS"] == "*"
    assert _said(out).startswith("the map routes are ready")
    assert key not in out
    assert _files_with(vm, key) == ["app/.env"]
    # With no overlay, no org has the tiles, so the flag opens nothing.
    assert _route_on(env, monkeypatch) is parity


def _assert_off(env: dict[str, str], monkeypatch: pytest.MonkeyPatch) -> None:
    assert env["MAPS_ORS_API_KEY"] == ""
    assert env["MAPS_ROUTE_ORGS"] == ""
    assert _route_on(env, monkeypatch) is False


@needs_bash4
@pytest.mark.parametrize("parity", [False, True], ids=["no-overlay", "overlay"])
@pytest.mark.parametrize("code", CODES)
def test_a_secret_that_the_vm_cannot_read_is_off_and_goes_on(
    vm: Vm, code: str, parity: bool, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """404 is no secret, 403 is no role, 400 is a disabled version."""
    vm.secret(SID, HEX)
    _answer(vm, code)
    env, out = _render(vm, parity)
    _assert_off(env, monkeypatch)
    said = _said(out)
    if code == "404":  # the normal state before the key: no alarm
        assert said == f"the map routes are off: no secret {NAME} exists"
    else:
        assert said.startswith("!! the map routes are off") and f"(HTTP {code})" in said


@needs_bash4
@pytest.mark.parametrize("parity", [False, True], ids=["no-overlay", "overlay"])
@pytest.mark.parametrize("state", sorted(BAD))
def test_a_value_that_the_env_file_cannot_hold_is_off_and_goes_on(
    vm: Vm, state: str, parity: bool, monkeypatch: pytest.MonkeyPatch,
) -> None:
    vm.secret(SID, BAD[state])
    env, out = _render(vm, parity)
    _assert_off(env, monkeypatch)
    said = _said(out)
    assert said.startswith("!! the map routes are off") and "a character that is not allowed" in said
    assert HEX not in out
    assert _files_with(vm, HEX) == []


@needs_bash4
def test_one_blip_does_not_turn_the_routes_off(vm: Vm) -> None:
    vm.secret(SID, PADDED)
    _answer(vm, "503", times=1)
    env, _ = _render(vm, False)
    assert (env["MAPS_ORS_API_KEY"], env["MAPS_ROUTE_ORGS"]) == (PADDED, "*")


@needs_bash4
def test_the_routes_go_off_at_the_render_after_the_key_goes(vm: Vm, monkeypatch: pytest.MonkeyPatch) -> None:
    vm.secret(SID, HEX)
    assert _render(vm, True)[0]["MAPS_ROUTE_ORGS"] == "*"
    (vm.fake / "secrets" / NAME).unlink()
    _answer(vm, "404")
    env, _ = _render(vm, True)
    _assert_off(env, monkeypatch)
    assert _files_with(vm, HEX) == []


@needs_bash4
def test_a_bad_character_still_stops_the_render_for_another_secret(vm: Vm) -> None:
    """The wider set of characters is for this one secret only."""
    vm.secret(SID, PADDED)
    vm.secret("litellm-master-key", "k" * 30 + "=")
    r = vm.render()
    assert r.returncode != 0
    assert "aroh-prod-litellm-master-key holds a character that is not allowed" in r.stderr


@needs_bash4
def test_dotenv_reads_the_whole_key(vm: Vm) -> None:
    from dotenv import dotenv_values

    vm.secret(SID, FULL_BASE64)
    _render(vm, False)
    assert dotenv_values(vm.app / ".env")["MAPS_ORS_API_KEY"] == FULL_BASE64


# ── 4. The flag has one home ─────────────────────────────────────────────────


def _code(path: Path) -> list[str]:
    return [ln.strip() for ln in _read(path).splitlines() if not ln.lstrip().startswith("#")]


def test_only_the_gateway_template_holds_the_two_lines() -> None:
    found = {}
    for path in [*GCP.glob("env/*.template"), *GCP.glob("parity/*.env"), *GCP.glob("*.conf"), GCP / "infra.sh"]:
        hits = [ln for ln in _code(path) if re.search(r"MAPS_ROUTE|MAPS_ORS|maps[-_](route|ors)", ln, re.I)]
        if hits:
            found[path.name] = hits
    assert found == {
        "app.env.template": ["MAPS_ORS_API_KEY={{secret?:maps-ors-api-key}}",
                             "MAPS_ROUTE_ORGS={{var:MAPS_ROUTE_ORGS}}"],
        "infra.sh": ['"maps-ors-api-key:operator"'],
    }


def test_no_later_snapshot_writes_the_flag_in_an_overlay(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """An overlay line wins over the template, so it would open the routes with no key."""
    from scripts import aroh_parity_snapshot as snapshot

    monkeypatch.setattr(snapshot, "OUT", tmp_path)
    skipped = snapshot.write({"MAPS_ORGS": "*", "MAPS_ROUTE_ORGS": "*"}, "2026-12-29")
    texts = {p.name: _read(p) for p in tmp_path.glob("*.env")}
    assert "\nMAPS_ORGS=*\n" in texts["metorite_flags.env"]
    assert not [name for name, text in texts.items() if "MAPS_ROUTE_ORGS" in text]
    reason = next(s for s in skipped if s.startswith("MAPS_ROUTE_ORGS: "))
    assert SID in reason and "no key" in reason


# ── 5. The operator machine ──────────────────────────────────────────────────


@needs_bash4
@pytest.mark.parametrize("there", [False, True])
def test_infra_secrets_reports_the_key_and_never_makes_it(tmp_path: Path, there: bool) -> None:
    fake = tmp_path / "fake"
    block = re.search(r"SECRETS=\((.*?)\n\)", _read(GCP / "infra.sh"), re.S)
    assert block
    for sid in re.findall(r'"([a-z0-9-]+):', block.group(1)):
        if sid != SID or there:
            d = fake / "store" / f"aroh-prod-{sid}"
            d.mkdir(parents=True)
            (d / "1").write_text(HEX if sid == SID else "x", encoding="utf-8")
    (tmp_path / "bin").mkdir()
    _exe(tmp_path / "bin" / "gcloud", _GCLOUD)
    env = {k: v for k, v in os.environ.items() if not k.startswith("AROH_")}
    env.update(FAKE=str(fake), AROH_CONF="gcp.prod.conf", PATH=f"{tmp_path / 'bin'}{os.pathsep}{os.environ['PATH']}")
    r = subprocess.run(["bash", str(GCP / "infra.sh"), "secrets"], capture_output=True, text=True,
                       encoding="utf-8", env=env, timeout=120)
    assert r.returncode == 0, r.stderr
    said = [ln.strip() for ln in r.stdout.splitlines() if NAME in ln]
    want = "has a value, kept" if there else "MISSING. A person adds it (README.md §4)."
    assert said == [f"{NAME}: {want}"]
    assert HEX not in r.stdout + r.stderr
    argv = _read(fake / "argv")
    assert "secrets create" not in argv and "versions add" not in argv and "iam" not in argv


def test_the_key_check_does_not_follow_the_locale_of_the_machine() -> None:
    """In en_US, the range a-z takes an accented letter. CI has no such locale, so
    this reads the code: the check runs under LC_ALL=C."""
    assert 'if ( LC_ALL=C; [[ "$maps_key" =~ ^[A-Za-z0-9._+/=-]+$ ]] ); then' in _read(GCP / "render_env.sh")


def test_no_script_gives_a_role_on_a_secret() -> None:
    """A person gives the role. The runbook holds the command, and no script does."""
    for path in GCP.glob("*.sh"):
        assert not [ln for ln in _code(path) if "add-iam-policy-binding" in ln], path.name


def test_the_runbook_puts_the_privacy_line_and_the_live_route_before_the_key() -> None:
    text = _read(GCP / "README.md")
    assert f"| `{SID}` | operator, optional |" in text
    part = text[text.index("## 7b. The map routes"):text.index("\n## 8. ")]
    steps = [part.index(s) for s in (
        "publish the line in the Aroh privacy notice", "tests/live/live_maps_route.py",
        f"gcloud secrets versions add {NAME}", "Release a NEW commit that holds task 7196")]
    assert steps == sorted(steps)
    # The key never goes on a command line, and never into the shell history.
    # `read` stands alone in its block: a paste of two lines without bracketed
    # paste (bash 3.2 of macOS) gives the next line to `read`, and the key to the prompt.
    blocks = [[ln.strip() for ln in b.strip().splitlines()] for b in re.findall(r"```bash\n(.*?)```", part, re.S)]
    assert [b for b in blocks if any("read -rs" in ln for ln in b)] == [["IFS= read -rsp 'Paste the key: ' ORS_KEY; echo"]]
    assert "unset ORS_KEY" in part and "--data-file=-" in part
    assert "# For a person: the Google admin" in part
