"""Task 6336: public self-serve signup on an Aroh box.

Ishaan, 2026-12-15: public sign-up goes on. A new sign-up org gets no AI
until an operator enables it on operator.aroh.si. Dewin and Kaveri lose
nothing, and the Metorite parity features stay theirs only.

The rules this file fences (R7):

1. One metadata key (aroh-self-signup) renders the signup flag into BOTH the
   workbench and the gateway env, so the two halves agree.
2. The signup mirrors onto the Console, and the Console starts the org
   suspended (customer_console.env).
3. Signup stays off unless this boot proved the deployment-key arm.
4. The "*" limit: while sign-up is or was on, the gateway and workbench env
   hold no "*" and no empty every-org list. Each "*" of a ``*_ORGS`` value
   becomes the home orgs (aroh-home-orgs). A "*" that the render cannot
   limit stops the render. With sign-up off, each "*" stays as it was.
5. Sign-up on with no home orgs, or a bad one, stops the render and infra.sh.
6. The org key fails CLOSED once sign-up has been on (PR #4614, review P0).
7. The workbench refuses a Google address that Google did not verify.

Mutations:

| # | Mutation | Test that fails |
|---|---|---|
| M1 | the limit is dropped | ``test_signup_on_with_parity_renders_no_star_and_no_empty_every_org_list`` |
| M2 | the limit runs with sign-up off | ``test_signup_off_keeps_each_star_as_today`` |
| M3 | the empty-home check is dropped | ``test_signup_on_with_no_home_orgs_stops_the_render`` |
| M4 | the marker is not read | ``test_the_marker_keeps_the_limit_after_signup_goes_off`` |
| M5 | a "*" of a *_MODES pair is rewritten | ``test_limit_stars_refuses_a_star_it_cannot_limit`` |
| M6 | the org key stays when the arm fails | ``test_the_org_key_fails_closed_once_signup_was_on`` |
| M7 | the bash lists drift from the registry | ``test_the_render_lists_match_the_registry`` |
| M8 | the verified-email rule is dropped | ``test_google_must_have_verified_the_address`` |
"""
from __future__ import annotations

import importlib.util
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
GCP = ROOT / "deploy" / "gcp"
DEWIN = "ecdb2d7b-c865-433b-80ad-ec791f89c422"
KAVERI = "b16249a4-af33-5b33-be8a-cf793bb6cadb"
HOME = f"{DEWIN},{KAVERI}"
OTHER = "11111111-2222-4333-8444-555555555555"
MARKER = ': > "$AROH_ETC/signup-was-on"\n'


def _bash_has_maps() -> bool:
    if shutil.which("bash") is None:
        return False
    r = subprocess.run(["bash", "-c", "declare -A m=()"], capture_output=True, timeout=10)
    return r.returncode == 0


needs_bash4 = pytest.mark.skipif(not _bash_has_maps(), reason="needs bash 4 or later")
needs_bash = pytest.mark.skipif(shutil.which("bash") is None, reason="needs bash")


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _env_of(p: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    for line in _read(p).splitlines():
        m = re.match(r"^([A-Z][A-Z0-9_]*)=(.*)$", line)
        if m:
            out[m.group(1)] = m.group(2)
    return out


# ── The wiring ──────────────────────────────────────────────────────────────


def test_both_envs_render_the_signup_flag_from_one_var() -> None:
    wb = _read(GCP / "env" / "workbench.env.local.template")
    app = _read(GCP / "env" / "app.env.template")
    line = "SELF_SERVE_SIGNUP_ENABLED={{var:SELF_SERVE_SIGNUP}}"
    assert line in wb
    assert line in app
    assert "SELF_SERVE_SIGNUP_ENABLED=false" not in wb


def test_signup_mirrors_and_the_console_starts_it_suspended() -> None:
    assert "SIGNUP_CONSOLE_MIRROR" not in _read(GCP / "env" / "app.env.template")
    cc = _read(GCP / "env" / "customer_console.env.template")
    assert "CUSTOMER_CONSOLE_SIGNUP_STARTS_SUSPENDED=true" in cc


def test_the_render_reads_the_key_and_defaults_off() -> None:
    render = _read(GCP / "render_env.sh")
    assert "md_key instance/attributes/aroh-self-signup" in render
    assert 'case "${self_signup:-off}" in on) self_signup=true ;; off) self_signup=false' in render
    assert '[SELF_SERVE_SIGNUP]="$self_signup"' in render


def test_infra_always_writes_the_keys() -> None:
    infra = _read(GCP / "infra.sh")
    assert 'm="$m,aroh-self-signup=${AROH_SELF_SIGNUP:-off}"' in infra
    assert 'm="$m,aroh-home-orgs=${AROH_HOME_ORGS:-none}"' in infra
    assert "AROH_SELF_SIGNUP must be on or off" in infra


def test_the_route_skips_step_2_only_on_exact_false() -> None:
    route = _read(ROOT / "apps" / "services" / "gateway" / "gateway" / "routes" / "signup.py")
    skip = route.index('if settings.signup_console_mirror == "false":')
    mirror = route.index("console_refusal = await _mirror_to_console(")
    gate = route.index('if settings.self_serve_signup_enabled != "true":')
    assert gate < skip < mirror


def test_signup_stays_off_unless_the_deployment_key_arm_is_armed() -> None:
    """Review P0: with the org key, a stranger's chat bills Dewin."""
    render = _read(GCP / "render_env.sh")
    arm = render.index("cc_router_depl=true")
    guard = render.index('if [ "$self_signup" = true ] && [ "$cc_router_depl" != true ]; then')
    assert arm < guard
    assert "  self_signup=false\n" in render[guard:guard + 200]


def test_the_signup_only_reconcile_really_narrows_the_select() -> None:
    """Step 8f runs reconcile(signup_only=True), which adds its clause with a
    str.replace on "ORDER BY slug". A reformat of the SQL would make the
    replace a no-op, and step 8f would then provision a seeded org too."""
    import inspect

    from acb_auth import console_resolve as cr

    assert cr._SELECT_UNMIRRORED_ORGS_SQL.count("ORDER BY slug") == 1
    src = inspect.getsource(cr.reconcile)
    assert '"ORDER BY slug", "AND signup_core_seats IS NOT NULL' in src


def test_google_must_have_verified_the_address() -> None:
    """Ported from PR #4614. With public sign-up, an unverified Google address
    could take an org in the name of a person who does not own it."""
    wb = _read(GCP / "env" / "workbench.env.local.template")
    assert re.search(r"(?m)^AUTH_GOOGLE_REQUIRE_EMAIL_VERIFIED=true$", wb)


def test_the_render_lists_match_the_registry() -> None:
    """The two bash lists of render_env.sh are copies. They must not drift."""
    from acb_common import flag_registry as fr

    spec = importlib.util.spec_from_file_location("flag_flip_for_6336", ROOT / "scripts" / "flag_flip.py")
    assert spec is not None and spec.loader is not None
    ff = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ff)
    render = _read(GCP / "render_env.sh")
    empty = re.search(r'(?m)^EMPTY_MEANS_ALL_KEYS="([A-Z0-9_ ]*)"$', render)
    nowild = re.search(r'(?m)^NO_WILDCARD_KEYS="([A-Z0-9_ ]*)"$', render)
    assert empty and nowild
    assert set(empty.group(1).split()) == set(ff.EMPTY_MEANS_ALL)
    assert set(nowild.group(1).split()) == {n.upper() for n in fr.NO_WILDCARD_FLAGS}


# ── The "*" limit, in the real render ───────────────────────────────────────


def _render(tmp_path: Path, *, parity: str = "on", signup: str = "true", home: str = HOME,
            armed: bool = True, marker: bool = False):
    from tests.unit import test_aroh_metorite_parity as par

    return par._render_with(tmp_path, parity, "on", armed=armed, signup=signup, home=home,
                            pre=MARKER if marker else "")


def _overlay_stars() -> list[str]:
    keys = []
    for name in ("metorite_flags.env", "decide.env"):
        for line in _read(GCP / "parity" / name).splitlines():
            if re.match(r"^[A-Z][A-Z0-9_]*=\*$", line):
                keys.append(line.split("=", 1)[0])
    return keys


@needs_bash4
def test_signup_on_with_parity_renders_no_star_and_no_empty_every_org_list(tmp_path: Path) -> None:
    r, out = _render(tmp_path)
    assert r.returncode == 0, r.stderr
    app = _env_of(out / ".env")
    wb = _env_of(out / "workbench" / "control_plane" / ".env.local")
    for env in (app, wb):
        assert not [k for k, v in env.items() if "*" in v]
    stars = _overlay_stars()
    assert len(stars) > 200
    for k in stars:
        assert app[k] == HOME, k
    # An empty value means every org for this one, so it names the home orgs.
    assert app["ASSISTANT_PROFILE_ENABLED"] == "true"
    assert app["ASSISTANT_PROFILE_ORGS"] == HOME
    assert app["SELF_SERVE_SIGNUP_ENABLED"] == "true"
    assert wb["SELF_SERVE_SIGNUP_ENABLED"] == "true"


@needs_bash4
def test_the_render_always_adds_kaveri(tmp_path: Path) -> None:
    """The metadata names Dewin only. The render adds the Kaveri id of
    gcp.conf, with no playground gate (the harness keeps the gate shut)."""
    r, out = _render(tmp_path, home=DEWIN)
    assert r.returncode == 0, r.stderr
    assert _env_of(out / ".env")["TOOL_PACKS_ORGS"] == HOME


@needs_bash4
def test_signup_off_keeps_each_star_as_today(tmp_path: Path) -> None:
    r, out = _render(tmp_path, signup="false", home="")
    assert r.returncode == 0, r.stderr
    app = _env_of(out / ".env")
    for k in _overlay_stars():
        assert app[k] == "*", k
    assert app["ASSISTANT_PROFILE_ORGS"] == ""
    assert app["SELF_SERVE_SIGNUP_ENABLED"] == "false"
    assert not (tmp_path / "run" / "signup-was-on").exists()


@needs_bash4
def test_signup_on_with_no_home_orgs_stops_the_render(tmp_path: Path) -> None:
    r, out = _render(tmp_path, home="")
    assert r.returncode != 0
    assert "aroh-home-orgs names no org" in r.stderr
    assert not (out / ".env").exists()


@needs_bash4
def test_signup_on_writes_the_marker(tmp_path: Path) -> None:
    r, _ = _render(tmp_path)
    assert r.returncode == 0, r.stderr
    assert (tmp_path / "run" / "signup-was-on").exists()


@needs_bash4
def test_the_marker_keeps_the_limit_after_signup_goes_off(tmp_path: Path) -> None:
    """The sign-up orgs stay when sign-up goes off, so the "*" stays limited."""
    a = tmp_path / "a"
    a.mkdir()
    r, out = _render(a, signup="false", marker=True)
    assert r.returncode == 0, r.stderr
    app = _env_of(out / ".env")
    assert app["SELF_SERVE_SIGNUP_ENABLED"] == "false"
    assert app["CRM_ORGS"] == HOME
    b = tmp_path / "b"
    b.mkdir()
    r, _ = _render(b, signup="false", home="", marker=True)
    assert r.returncode != 0
    assert "aroh-home-orgs names no org" in r.stderr


@needs_bash4
def test_the_org_key_fails_closed_once_signup_was_on(tmp_path: Path) -> None:
    """Ported from PR #4614 (review P0). With the org key, every org of the
    box bills Dewin, so with no proven arm no org gets the key or the hop."""
    for name, kw in (("on", {}), ("marker", {"signup": "false", "marker": True})):
        d = tmp_path / name
        d.mkdir()
        r, out = _render(d, parity="off", armed=False, **kw)
        assert r.returncode == 0, r.stderr
        app = _env_of(out / ".env")
        assert app["CUSTOMER_CONSOLE_ORG_KEY"] == "", name
        assert app["ROUTER_SERVING_ENABLED"] == "false", name
        assert app["SELF_SERVE_SIGNUP_ENABLED"] == "false", name
    # Sign-up never on: the org key stays (the arm tests own that case).
    d = tmp_path / "never"
    d.mkdir()
    r, out = _render(d, parity="off", signup="false", home="", armed=False)
    assert r.returncode == 0, r.stderr
    app = _env_of(out / ".env")
    assert app["CUSTOMER_CONSOLE_ORG_KEY"] == "fake-cc-org-key"
    assert app["ROUTER_SERVING_ENABLED"] == "true"


# ── limit_stars, the function alone ─────────────────────────────────────────


def _limit_block() -> str:
    text = _read(GCP / "render_env.sh")
    start = text.index("# The flags whose EMPTY value means every org")
    end = text.index("# The parity guard (task 6346, review P1).")
    return text[start:end]


def _limit(tmp_path: Path, body: str) -> tuple[subprocess.CompletedProcess[str], Path]:
    f = tmp_path / "env"
    f.write_text(body, encoding="utf-8", newline="\n")
    script = tmp_path / "limit.sh"
    script.write_text(
        "set -euo pipefail\n"
        f"AROH_RUN='{tmp_path.as_posix()}'\n"
        f"home_orgs='{HOME}'\n"
        "fail() { printf 'FAIL %s\\n' \"$*\" >&2; exit 1; }\n"
        + _limit_block()
        + f"\nlimit_stars '{f.as_posix()}'\n",
        encoding="utf-8", newline="\n",
    )
    r = subprocess.run(["bash", script.as_posix()], capture_output=True, text=True,
                       encoding="utf-8", timeout=60)
    return r, f


@needs_bash4
def test_limit_stars_rules(tmp_path: Path) -> None:
    body = (
        "# a comment with a * stays\n"
        "CRM_ORGS=*\n"
        f"TEAM_CHATS_ORGS={OTHER},*\n"
        f"STUDIO_ORGS={DEWIN},*\n"
        f"KNOWLEDGE_ORGS={OTHER}\n"
        "ASSISTANT_PROFILE_ORGS=\n"
        "EMAIL_INSIGHTS_ORGS=\n"
        "JOB_QUEUE=true\n"
    )
    r, f = _limit(tmp_path, body)
    assert r.returncode == 0, r.stderr
    env = _env_of(f)
    assert _read(f).startswith("# a comment with a * stays\n")
    assert env["CRM_ORGS"] == HOME
    assert env["TEAM_CHATS_ORGS"] == f"{OTHER},{HOME}"
    assert env["STUDIO_ORGS"] == HOME
    assert env["KNOWLEDGE_ORGS"] == OTHER
    assert env["ASSISTANT_PROFILE_ORGS"] == HOME
    # Empty means no org here, so it stays empty.
    assert env["EMAIL_INSIGHTS_ORGS"] == ""
    assert env["JOB_QUEUE"] == "true"


@needs_bash4
def test_limit_stars_adds_a_missing_every_org_list(tmp_path: Path) -> None:
    r, f = _limit(tmp_path, "JOB_QUEUE=true\n")
    assert r.returncode == 0, r.stderr
    assert _env_of(f)["ASSISTANT_PROFILE_ORGS"] == HOME


@needs_bash4
@pytest.mark.parametrize("line", [
    "DECIDE_FEATURE_MODES=*=on",
    "CORS_ORIGINS=*",
    "BRIEF_ORGS=*",
    "CRM_ORGS=abc*",
])
def test_limit_stars_refuses_a_star_it_cannot_limit(tmp_path: Path, line: str) -> None:
    r, f = _limit(tmp_path, f"CRM_ENABLED=true\n{line}\n")
    assert r.returncode != 0
    assert "cannot limit to the home orgs" in r.stderr
    # The file holds the secrets of the render, so none stays behind a fail.
    assert not f.exists()


# ── The conf, infra.sh and the metadata ─────────────────────────────────────


def _plan(tmp_path: Path, conf: str, gcp: Path = GCP) -> subprocess.CompletedProcess[str]:
    from tests.unit.test_gcp_deploy import _fake_gcloud

    bin_dir = _fake_gcloud(tmp_path)
    env = {**os.environ, "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}", "AROH_CONF": conf,
           "AROH_HOME_ORGS": OTHER}
    return subprocess.run(["bash", str(gcp / "infra.sh"), "plan"], capture_output=True, text=True,
                          encoding="utf-8", env=env, timeout=60)


@needs_bash
@pytest.mark.parametrize("conf", ["gcp.prod.conf", "gcp.conf"])
def test_the_home_orgs_reach_the_metadata_only_from_the_conf(tmp_path: Path, conf: str) -> None:
    r = _plan(tmp_path, conf)
    assert r.returncode == 0, r.stderr
    # The plan prints each command quoted (printf %q), so "," and ";" carry a "\\".
    out = r.stdout.replace("\\,", ",").replace("\\;", ";")
    # Kaveri is not in the conf: its id lives in gcp.conf only, and the render
    # adds it (test_the_render_always_adds_kaveri).
    want = DEWIN if conf == "gcp.prod.conf" else "none"
    assert f"aroh-home-orgs={want}" in out
    assert OTHER not in out


def _conf_copy(tmp_path: Path, home_line: str) -> Path:
    gcp = tmp_path / "gcp"
    shutil.copytree(GCP, gcp)
    conf = gcp / "gcp.prod.conf"
    text = re.sub(r"(?m)^AROH_HOME_ORGS=.*$", home_line, _read(conf))
    conf.write_text(text, encoding="utf-8", newline="\n")
    return gcp


@needs_bash
@pytest.mark.parametrize(("home_line", "why"), [
    ("AROH_HOME_ORGS=", "AROH_HOME_ORGS must name the home orgs"),
    ("AROH_HOME_ORGS='*'", "which is not an org id"),
    (f"AROH_HOME_ORGS='{DEWIN};not-an-id'", "which is not an org id"),
])
def test_signup_on_with_a_bad_home_list_stops_infra(tmp_path: Path, home_line: str, why: str) -> None:
    gcp = _conf_copy(tmp_path, home_line)
    r = _plan(tmp_path, "gcp.prod.conf", gcp)
    assert r.returncode != 0
    assert why in r.stderr


@needs_bash
@pytest.mark.parametrize("value", ["*", f"{DEWIN};nope"])
def test_a_bad_home_key_stops_the_render(tmp_path: Path, value: str) -> None:
    """The render reads the key with org_ids of lib.sh, which refuses a "*"
    and a typo."""
    assert 'home_orgs="$(org_ids aroh-home-orgs)" || exit 1' in _read(GCP / "render_env.sh")
    run = tmp_path / "run"
    run.mkdir()
    script = tmp_path / "s.sh"
    script.write_text(
        "set -euo pipefail\n"
        f". '{(GCP / 'lib.sh').as_posix()}'\n"
        f"AROH_RUN='{run.as_posix()}'\n"
        "md_key() { printf '%s' \"$VALUE\"; }\n"
        'home_orgs="$(org_ids aroh-home-orgs)" || exit 1\n'
        "echo REACHED\n",
        encoding="utf-8", newline="\n",
    )
    r = subprocess.run(["bash", script.as_posix()], capture_output=True, text=True,
                       encoding="utf-8", env={**os.environ, "VALUE": value}, timeout=60)
    assert r.returncode != 0
    assert "REACHED" not in r.stdout
