"""Task 6336: public self-serve signup on an Aroh box, as on Metorite.

Ishaan, 2026-12-15: "don't invent new things, keep it same as Metorite". A
sign-up org gets every "*" feature, Jev included, and the normal trial of the
Console, as on metorite.com. What stays Aroh's own is what its infra forces:
the Router hop of an Aroh box can present the org key of Dewin, which bills
every org of the box to Dewin.

The rules this file fences (R7):

1. One metadata key (aroh-self-signup) renders the signup flag into BOTH the
   workbench and the gateway env, so the two halves agree.
2. The signup mirrors onto the Console, with no hold (no
   SIGNUP_CONSOLE_MIRROR switch, no suspended start).
3. Signup stays off unless this boot proved the deployment-key arm.
4. The org key fails CLOSED once sign-up has been on (PR #4614, review P0).
   "Has been on" has three sources: the key, the marker, and the tenant
   database (a row with signup_core_seats). The database outlives a rebuilt
   VM. A database that cannot answer reads as "has been on".
5. With sign-up on, each "*" renders as it does with sign-up off, as on
   Metorite.

Mutations:

| # | Mutation | Test that fails |
|---|---|---|
| M1 | sign-up stays on with no proven arm | ``test_signup_stays_off_unless_the_deployment_key_arm_is_armed`` |
| M2 | the org key stays when the arm fails | ``test_the_org_key_fails_closed_once_signup_was_on`` |
| M3 | the database fact is not read | ``test_the_database_fact_keeps_the_org_key_closed_after_a_rebuild`` |
| M4 | a database error reads as "no sign-up" | ``test_signup_db_fact_answers`` |
| M5 | sign-up changes a "*" | ``test_signup_on_keeps_each_star_as_on_metorite`` |
| M7 | the template sets the default seats | ``test_a_new_company_starts_with_the_same_five_seats_on_both_products`` |
| M6 | aroh-prod turns sign-up or resolve on before the Console split | ``test_aroh_prod_keeps_signup_dark_until_the_console_split`` |
"""
from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
GCP = ROOT / "deploy" / "gcp"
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


def test_aroh_sets_its_signup_rules_and_metorite_does_not() -> None:
    """Task 6341 (Ishaan, 2026-12-16): the one-field form and its rules are
    Aroh's settings. Metorite keeps D123.3 and D33.4a, the gateway defaults.
    The default seats are not a rule of one product (SGN-6), so no template
    names them."""
    app = _env_of(GCP / "env" / "app.env.template")
    assert app["SIGNUP_MAX_TEAM_SIZE"] == "250"
    assert app["SIGNUP_STATE_OPTIONAL"] == "true"
    for path in sorted(p for p in GCP.rglob("*") if p.suffix in {".template", ".env", ".conf"}):
        assert "SIGNUP_DEFAULT_CORE_SEATS" not in _env_of(path), path
    wb = _env_of(GCP / "env" / "workbench.env.local.template")
    assert wb["NEXT_PUBLIC_SIGNUP_ONE_FIELD"] == "1"
    names = ("SIGNUP_MAX_TEAM_SIZE", "SIGNUP_DEFAULT_CORE_SEATS",
             "SIGNUP_STATE_OPTIONAL", "NEXT_PUBLIC_SIGNUP_ONE_FIELD")
    metorite = [ROOT / "deploy" / "hostinger", ROOT / "scripts" / "dev_up"]
    paths = [ROOT / "scripts" / "dev_up.sh"]
    for folder in metorite:
        paths += [p for p in folder.rglob("*") if p.is_file()]
    assert ROOT / "scripts" / "dev_up.sh" in paths and paths[0].is_file()
    for path in paths:
        if path.suffix not in {".pyc"}:
            text = path.read_text(encoding="utf-8", errors="ignore")
            for name in names:
                assert name not in text, (path, name)


def test_a_new_company_starts_with_the_same_five_seats_on_both_products(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """SGN-6 (`signin_and_joining.md` §4.5). Aroh set 25 before, and Metorite
    kept 1. The test resolves the settings from the sign-up lines of the Aroh
    template and from no line at all, and reads one number."""
    from acb_common.settings import Settings

    names = [k for k in Settings.model_fields if k.startswith("signup_")]
    aroh = {k: v for k, v in _env_of(GCP / "env" / "app.env.template").items()
            if k.lower() in names}
    assert "SIGNUP_MAX_TEAM_SIZE" in aroh
    seats = {}
    for product, env in (("aroh", aroh), ("metorite", {})):
        for name in names:
            monkeypatch.delenv(name.upper(), raising=False)
        for key, value in env.items():
            monkeypatch.setenv(key, value)
        s = Settings(_env_file=None)
        seats[product] = s.signup_default_core_seats
        # The bound of each deployment does not move with the start number.
        assert s.signup_max_team_size == (250 if product == "aroh" else 10)
    assert seats == {"aroh": 5, "metorite": 5}


def test_signup_has_no_hold() -> None:
    """Same as Metorite: no suspended start, and no mirror switch."""
    assert "SIGNUP_CONSOLE_MIRROR" not in _read(GCP / "env" / "app.env.template")
    cc = _read(GCP / "env" / "customer_console.env.template")
    assert "SIGNUP_STARTS_SUSPENDED" not in cc
    main = _read(ROOT / "apps" / "services" / "customer_console" / "customer_console" / "main.py")
    assert "SIGNUP_STARTS_SUSPENDED" not in main


def test_the_render_reads_the_key_and_defaults_off() -> None:
    render = _read(GCP / "render_env.sh")
    assert "md_key instance/attributes/aroh-self-signup" in render
    assert 'case "${self_signup:-off}" in on) self_signup=true ;; off) self_signup=false' in render
    assert '[SELF_SERVE_SIGNUP]="$self_signup"' in render


def test_infra_always_writes_the_keys() -> None:
    infra = _read(GCP / "infra.sh")
    assert 'm="$m,aroh-self-signup=${AROH_SELF_SIGNUP:-off}"' in infra
    assert "AROH_SELF_SIGNUP must be on or off" in infra


def test_aroh_prod_has_signup_on_after_the_console_split() -> None:
    """Ishaan, 2026-12-15: public sign-up on aroh-prod (release 3, #4626).

    Task 6350 gave each tenant its own Console org, so sign-up is on.
    Resolve stays off: it changes every Aroh sign-in, so it gets its own step.
    infra.sh always writes the key, so `off` here turns sign-up off again.
    """
    conf = _env_of(GCP / "gcp.prod.conf")
    assert conf.get("AROH_SELF_SIGNUP") == "on"
    wb = _env_of(GCP / "env" / "workbench.env.local.template")
    assert wb.get("CUSTOMER_CONSOLE_RESOLVE_ENABLED") == "false"


def test_the_signup_always_mirrors_onto_the_console() -> None:
    """The dead SIGNUP_CONSOLE_MIRROR switch is gone (task 6336 review). The
    Aroh box mirrors, as on Metorite."""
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


# ── The render ──────────────────────────────────────────────────────────────


def _render(tmp_path: Path, *, parity: str = "on", signup: str = "true",
            armed: bool = True, marker: bool = False, db: str = "no"):
    from tests.unit import test_aroh_metorite_parity as par

    return par._render_with(tmp_path, parity, "on", armed=armed, signup=signup, access="on",
                            pre=MARKER if marker else "", db=db)


def _overlay_stars() -> list[str]:
    keys = []
    for name in ("metorite_flags.env", "decide.env"):
        for line in _read(GCP / "parity" / name).splitlines():
            if re.match(r"^[A-Z][A-Z0-9_]*=\*$", line):
                keys.append(line.split("=", 1)[0])
    return keys


@needs_bash4
def test_signup_on_keeps_each_star_as_on_metorite(tmp_path: Path) -> None:
    r, out = _render(tmp_path)
    assert r.returncode == 0, r.stderr
    app = _env_of(out / ".env")
    stars = _overlay_stars()
    assert len(stars) > 200
    for k in stars:
        assert app[k] == "*", k
    assert app["SELF_SERVE_SIGNUP_ENABLED"] == "true"
    wb = _env_of(out / "workbench" / "control_plane" / ".env.local")
    assert wb["SELF_SERVE_SIGNUP_ENABLED"] == "true"
    assert (tmp_path / "run" / "signup-was-on").exists()
    # Task 6341: the rendered files carry Aroh's sign-up rules.
    assert app["SIGNUP_MAX_TEAM_SIZE"] == "250"
    assert "SIGNUP_DEFAULT_CORE_SEATS" not in app
    assert app["SIGNUP_STATE_OPTIONAL"] == "true"
    assert wb["NEXT_PUBLIC_SIGNUP_ONE_FIELD"] == "1"


@needs_bash4
def test_signup_off_writes_no_marker(tmp_path: Path) -> None:
    r, out = _render(tmp_path, signup="false")
    assert r.returncode == 0, r.stderr
    assert _env_of(out / ".env")["SELF_SERVE_SIGNUP_ENABLED"] == "false"
    assert not (tmp_path / "run" / "signup-was-on").exists()


@needs_bash4
def test_the_org_key_fails_closed_once_signup_was_on(tmp_path: Path) -> None:
    """Ported from PR #4614 (review P0). With the org key, every org of the
    box bills Dewin, so with no proven arm no org gets the key or the hop."""
    cases = (("on", {}), ("marker", {"signup": "false", "marker": True}),
             ("db-yes", {"signup": "false", "db": "yes"}),
             ("db-unknown", {"signup": "false", "db": "unknown"}))
    for name, kw in cases:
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
    r, out = _render(d, parity="off", signup="false", armed=False)
    assert r.returncode == 0, r.stderr
    app = _env_of(out / ".env")
    assert app["CUSTOMER_CONSOLE_ORG_KEY"] == "fake-cc-org-key"
    assert app["ROUTER_SERVING_ENABLED"] == "true"


@needs_bash4
def test_the_database_fact_keeps_the_org_key_closed_after_a_rebuild(tmp_path: Path) -> None:
    """A rebuilt VM has no marker, and sign-up may be off, but the database
    still holds the sign-up orgs. The org key fails closed, and the marker
    comes back. A database that cannot answer writes no marker."""
    a = tmp_path / "a"
    a.mkdir()
    r, out = _render(a, signup="false", db="yes", armed=False)
    assert r.returncode == 0, r.stderr
    assert _env_of(out / ".env")["CUSTOMER_CONSOLE_ORG_KEY"] == ""
    assert (a / "run" / "signup-was-on").exists()
    b = tmp_path / "b"
    b.mkdir()
    r, _ = _render(b, signup="false", db="unknown", armed=False)
    assert r.returncode == 0, r.stderr
    assert not (b / "run" / "signup-was-on").exists()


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
