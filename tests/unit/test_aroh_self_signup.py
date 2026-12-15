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
8. "Sign-up has been on" has three sources: the key, the marker, and the
   tenant database (a row with signup_core_seats). The database outlives a
   rebuilt VM. A database that cannot answer reads as "has been on".
9. One table (deploy/gcp/signup_limit.conf) drives the render and
   scripts/flag_flip.py. The Jev decide lists keep "*" (Ishaan 2026-12-15:
   "jev is on by default on every plan and organisation"). On an Aroh box with
   the limit, flag_flip refuses "*" for every other per-org list.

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
| M9 | the database fact is not read | ``test_the_database_fact_keeps_the_limit_after_a_rebuild`` |
| M10 | a database error reads as "no sign-up" | ``test_signup_db_fact_answers`` |
| M11 | a decide list loses its "*" | ``test_the_decide_lists_keep_their_star`` |
| M12 | flag_flip lets "*" through on a limited box | ``test_flag_flip_refuses_a_star_on_a_limited_aroh_box`` |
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


def test_the_signup_always_mirrors_onto_the_console() -> None:
    """The dead SIGNUP_CONSOLE_MIRROR switch is gone (task 6336 review). The
    Aroh box mirrors, and its Console holds the org suspended."""
    route = _read(ROOT / "apps" / "services" / "gateway" / "gateway" / "routes" / "signup.py")
    assert "signup_console_mirror" not in route
    assert "console_refusal = await _mirror_to_console(" in route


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


def _table() -> dict[str, str]:
    out = {}
    for line in _read(GCP / "signup_limit.conf").splitlines():
        m = re.match(r"^([A-Z_]+)='([^']*)'$", line)
        if m:
            out[m.group(1)] = m.group(2)
    return out


def test_the_limit_table_matches_the_registry() -> None:
    """The lists of signup_limit.conf are copies of the registry. They must
    not drift. The decide rule is DECIDE_RE of the snapshot, less the MODES key."""
    from acb_common import flag_registry as fr

    spec = importlib.util.spec_from_file_location("flag_flip_for_6336", ROOT / "scripts" / "flag_flip.py")
    assert spec is not None and spec.loader is not None
    ff = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ff)
    t = _table()
    assert set(t["EMPTY_MEANS_ALL_KEYS"].split()) == set(ff.EMPTY_MEANS_ALL)
    refused = {n.upper() for n in fr.NO_WILDCARD_FLAGS | fr.WILDCARD_OFF_UNDER_SIGNUP}
    assert set(t["STAR_REFUSED_KEYS"].split()) == refused
    keep = re.compile(t["STAR_KEEP_RE"])
    snap = _read(ROOT / "scripts" / "aroh_parity_snapshot.py")
    assert "DECIDE_FEATURE_ORGS|[A-Z_]+_DECIDE_ORGS)$" in snap
    for k in ("DECIDE_FEATURE_ORGS", "MY_DAY_DECIDE_ORGS", "PROJECTS_DECIDE_ORGS", "CRM_DECIDE_ORGS"):
        assert keep.match(k), k
    for k in ("DECIDE_FEATURE_MODES", "CRM_ORGS", "DECIDE_ENABLED", "TOOL_PACKS_ORGS"):
        assert not keep.match(k), k
    # One table, two readers.
    render = _read(GCP / "render_env.sh")
    assert '. "$GCP_DIR/signup_limit.conf"' in render
    assert 'LIMIT_TABLE = "deploy/gcp/signup_limit.conf"' in _read(ROOT / "scripts" / "flag_flip.py")
    assert "EMPTY_MEANS_ALL_KEYS=" not in render and "STAR_REFUSED_KEYS=" not in render


# ── The "*" limit, in the real render ───────────────────────────────────────


def _render(tmp_path: Path, *, parity: str = "on", signup: str = "true", home: str = HOME,
            armed: bool = True, marker: bool = False, db: str = "no"):
    from tests.unit import test_aroh_metorite_parity as par

    return par._render_with(tmp_path, parity, "on", armed=armed, signup=signup, home=home,
                            pre=MARKER if marker else "", db=db)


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
    keep = re.compile(_table()["STAR_KEEP_RE"])
    for env in (app, wb):
        assert not [k for k, v in env.items() if "*" in v and not keep.match(k)]
    stars = [k for k in _overlay_stars() if not keep.match(k)]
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
    start = text.index("# limit_stars OUT:")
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
        f". '{(GCP / 'signup_limit.conf').as_posix()}'\n"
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
    "COMPUTE_RUN_ORGS=*",
    "SANDBOX_DOOR_ORGS=*",
    "USER_TOOL_SHARE_ORGS=*",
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


# ── The Jev decide lists keep "*" (Ishaan 2026-12-15) ───────────────────────


@needs_bash4
def test_the_decide_lists_keep_their_star(tmp_path: Path) -> None:
    """"jev is on by default on every plan and organisation": the decide lists
    keep "*" with sign-up on. A sign-up org still gets no decide, because the
    Console refuses a suspended org on /v1/decide
    (test_router_deployment_arm.py::test_a_SUSPENDED_org_gets_no_decide_through_this_door)."""
    r, f = _limit(tmp_path, "MY_DAY_DECIDE_ORGS=*\nDECIDE_FEATURE_ORGS=*\nCRM_ORGS=*\n"
                            "DECIDE_FEATURE_MODES=email.rule_match=on\n")
    assert r.returncode == 0, r.stderr
    env = _env_of(f)
    assert env["MY_DAY_DECIDE_ORGS"] == "*" and env["DECIDE_FEATURE_ORGS"] == "*"
    assert env["CRM_ORGS"] == HOME
    assert env["DECIDE_FEATURE_MODES"] == "email.rule_match=on"
    d = tmp_path / "render"
    d.mkdir()
    r, out = _render(d)
    assert r.returncode == 0, r.stderr
    app = _env_of(out / ".env")
    for k in ("CRM_DECIDE_ORGS", "DECIDE_FEATURE_ORGS", "MY_DAY_DECIDE_ORGS", "PROJECTS_DECIDE_ORGS"):
        assert app[k] == "*", k


# ── "Sign-up has been on" from the tenant database ──────────────────────────


def _fact_block() -> str:
    text = _read(GCP / "render_env.sh")
    start = text.index("signup_db_fact() {")
    end = text.index("load db-owner-password 0\n", start)
    return text[start:end]


def _fact(tmp_path: Path, *, ca: bool = True, answers: tuple[str, str, str] = ("1", "t", "t"),
          error_at: int = 0) -> str:
    """Run the real signup_db_fact with a stub psql. ``answers`` are the three
    replies in order. ``error_at`` (1 to 3) makes that call fail."""
    etc = tmp_path / "etc"
    etc.mkdir()
    if ca:
        (etc / "sql-server-ca.pem").write_text("-----BEGIN CERTIFICATE-----\n", encoding="utf-8")
    script = tmp_path / "fact.sh"
    script.write_text(
        "set -euo pipefail\n"
        f"AROH_ETC='{etc.as_posix()}'\n"
        "declare -A cache=([db-owner-password]=pw)\n"
        "sql_ip=10.0.0.1 sslmode=verify-ca AROH_SQL_OWNER=owner AROH_SQL_TENANT_DB=acb_tenant\n"
        f"n=0; A=({' '.join(answers)}); ERR={error_at}\n"
        "timeout() { shift; \"$@\"; }\n"
        # A function runs in the subshell of the pipe, so the count goes in a file.
        f"psql() {{ cat >/dev/null; c=$(( $(cat '{(tmp_path / 'n').as_posix()}' 2>/dev/null || echo 0) + 1 )); "
        f"echo $c > '{(tmp_path / 'n').as_posix()}'; "
        "[ \"$c\" != \"$ERR\" ] || return 2; echo \"${A[$((c-1))]}\"; }\n"
        + _fact_block()
        + "signup_db_fact\n",
        encoding="utf-8", newline="\n",
    )
    r = subprocess.run(["bash", script.as_posix()], capture_output=True, text=True,
                       encoding="utf-8", timeout=60)
    assert r.returncode == 0, r.stderr
    return r.stdout


@needs_bash4
@pytest.mark.parametrize(("kw", "want"), [
    ({}, "yes"),
    ({"answers": ("1", "t", "f")}, "no"),
    ({"answers": ("0", "t", "t")}, "no"),
    ({"answers": ("1", "f", "t")}, "no"),
    ({"error_at": 1}, "unknown"),
    ({"error_at": 3}, "unknown"),
    ({"answers": ("1", "t", "maybe")}, "unknown"),
    ({"ca": False}, "unknown"),
])
def test_signup_db_fact_answers(tmp_path: Path, kw: dict, want: str) -> None:
    assert _fact(tmp_path, **kw) == want


def test_the_database_check_asks_for_a_signup_org() -> None:
    text = _fact_block()
    assert "FROM organization WHERE signup_core_seats IS NOT NULL" in text
    # The password goes in the env of psql, never on its command line.
    assert 'PGPASSWORD="${cache[db-owner-password]}"' in text
    assert "-W" not in text and "password=" not in text


@needs_bash4
def test_the_database_fact_keeps_the_limit_after_a_rebuild(tmp_path: Path) -> None:
    """A rebuilt VM has no marker and sign-up is off, but the database still
    holds the sign-up orgs. The limit stays, the marker comes back, and the
    org key fails closed."""
    a = tmp_path / "a"
    a.mkdir()
    r, out = _render(a, signup="false", db="yes", armed=False)
    assert r.returncode == 0, r.stderr
    app = _env_of(out / ".env")
    assert app["CUSTOMER_CONSOLE_ORG_KEY"] == ""
    assert (a / "run" / "signup-was-on").exists()
    b = tmp_path / "b"
    b.mkdir()
    r, out = _render(b, signup="false", db="yes")
    assert r.returncode == 0, r.stderr
    assert _env_of(out / ".env")["CRM_ORGS"] == HOME
    c = tmp_path / "c"
    c.mkdir()
    r, _ = _render(c, signup="false", db="yes", home="")
    assert r.returncode != 0
    assert "aroh-home-orgs names no org" in r.stderr


@needs_bash4
def test_an_unknown_database_limits_and_fails_closed(tmp_path: Path) -> None:
    """A database that cannot answer reads as "sign-up has been on": the org
    key fails closed and each "*" is limited. With no home list the render
    goes on with Kaveri only, so a test stack still boots."""
    r, out = _render(tmp_path, signup="false", db="unknown", home="", armed=False)
    assert r.returncode == 0, r.stderr
    app = _env_of(out / ".env")
    assert app["CUSTOMER_CONSOLE_ORG_KEY"] == ""
    assert app["ROUTER_SERVING_ENABLED"] == "false"
    assert app["ASSISTANT_PROFILE_ORGS"] == KAVERI
    assert "could not ask the database" in r.stderr
    assert not (tmp_path / "run" / "signup-was-on").exists()
    d = tmp_path / "armed"
    d.mkdir()
    r, out = _render(d, signup="false", db="unknown", home="")
    assert r.returncode == 0, r.stderr
    assert _env_of(out / ".env")["TOOL_PACKS_ORGS"] == KAVERI


@needs_bash4
def test_the_render_writes_the_limit_file_for_flag_flip(tmp_path: Path) -> None:
    a = tmp_path / "a"
    a.mkdir()
    r, _ = _render(a)
    assert r.returncode == 0, r.stderr
    assert _read(a / "run" / "signup-limit").strip() == HOME
    b = tmp_path / "b"
    b.mkdir()
    r, _ = _render(b, signup="false", home="")
    assert r.returncode == 0, r.stderr
    assert not (b / "run" / "signup-limit").exists()


# ── flag_flip reads the same table ──────────────────────────────────────────


def _ff():
    spec = importlib.util.spec_from_file_location("flag_flip_6336", ROOT / "scripts" / "flag_flip.py")
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _app(tmp_path: Path, signup: str = "false") -> Path:
    app = tmp_path / "app"
    (app / "deploy" / "gcp").mkdir(parents=True)
    shutil.copy(GCP / "signup_limit.conf", app / "deploy" / "gcp" / "signup_limit.conf")
    (app / ".env").write_text(f"SELF_SERVE_SIGNUP_ENABLED={signup}\n", encoding="utf-8")
    return app


@pytest.mark.parametrize("source", ["limit", "marker", "env"])
def test_flag_flip_refuses_a_star_on_a_limited_aroh_box(tmp_path: Path, monkeypatch, source: str) -> None:
    ff = _ff()
    etc = tmp_path / "etc"
    etc.mkdir()
    if source == "limit":
        (etc / "signup-limit").write_text(HOME + "\n", encoding="utf-8")
    elif source == "marker":
        (etc / "signup-was-on").write_text("", encoding="utf-8")
    app = _app(tmp_path, signup="true" if source == "env" else "false")
    monkeypatch.setenv("FLAG_FLIP_AROH_ETC", str(etc))
    monkeypatch.delenv("SELF_SERVE_SIGNUP_ENABLED", raising=False)
    with pytest.raises(ff.Refused, match="limits \\* to its home orgs"):
        ff.check_star(app, "CRM_ORGS", ["*"])
    # The Jev decide lists keep "*", and an org list passes.
    ff.check_star(app, "MY_DAY_DECIDE_ORGS", ["*"])
    ff.check_star(app, "DECIDE_FEATURE_ORGS", ["*"])
    ff.check_star(app, "CRM_ORGS", [DEWIN])


def test_flag_flip_keeps_star_off_an_aroh_box_or_with_no_limit(tmp_path: Path, monkeypatch) -> None:
    """Metorite production (no /etc/aroh) opens "*" with sign-up on, by design.
    An Aroh box with no limit, no marker and sign-up off keeps "*" too."""
    ff = _ff()
    monkeypatch.delenv("SELF_SERVE_SIGNUP_ENABLED", raising=False)
    monkeypatch.setenv("FLAG_FLIP_AROH_ETC", str(tmp_path / "no-such-dir"))
    ff.check_star(_app(tmp_path / "m", signup="true"), "CRM_ORGS", ["*"])
    etc = tmp_path / "etc"
    etc.mkdir()
    monkeypatch.setenv("FLAG_FLIP_AROH_ETC", str(etc))
    ff.check_star(_app(tmp_path / "a"), "CRM_ORGS", ["*"])
