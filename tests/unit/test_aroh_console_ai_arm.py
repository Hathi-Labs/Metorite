"""Task 5999: the deployment-key arm of the Router on an Aroh box.

Three files make it: ``deploy/gcp/cc_key.sh`` (the box step), the arm block
of ``deploy/gcp/render_env.sh`` (the render), and
``scripts/aroh_console_ai_arm.py`` (the mirror and the proof).

The rules this file fences:

1. The render presents the deployment key, and sets
   ``CUSTOMER_CONSOLE_ROUTER_USES_DEPLOYMENT_KEY=true``, ONLY when the switch is
   on AND this boot proved the arm (``/run/aroh/cc-ai-arm`` says ``armed``) AND
   the key file holds a deployment key. Then the org key is blank, because it
   wins a tie in ``router_credential()``. In every other case the org key
   stays and the flag is false, so the flag is never armed with a blank key.
2. The proof is the Router's own read: each member of Dewin and Kaveri
   resolves to exactly one Console org with AI. A member of an org that is not
   mirrored (a self-signup org) resolves to nothing, so the Router refuses it.
3. Each tenant org has its OWN Console org (task 6350). Dewin keeps the org of
   the org key. Kaveri maps to the Console org with its slug, and the
   Console's provision door makes it once. The old Kaveri rows in Dewin's org
   are deleted, except for a person who is also a Dewin member.
4. The mirror never lowers a membership and never moves a placement. It
   writes no credit and no seat outside the provision door. A second run
   changes nothing.

The R8 half SKIPS without ``CUSTOMER_CONSOLE_DATABASE_URL`` and
``TENANT_LADDER_DATABASE_URL``. A skip is not a pass: run it with
``~/lanes/r8run`` or ``scripts/dev_db.sh``.

Mutations (R7):

| # | Mutation | Test that fails |
|---|---|---|
| M1 | the render arms with no ``armed`` state | ``test_render_on_not_proven_keeps_the_org_key`` |
| M2 | the render keeps the org key when armed | ``test_render_on_and_proven_presents_the_deployment_key`` |
| M3 | the render takes a file that is not a deployment key | ``test_render_refuses_a_bad_key_file`` |
| M4 | ``mirror`` says armed while a member does not resolve | ``test_mirror_holds_when_a_member_is_in_a_second_org`` |
| M5 | ``mirror`` lowers or revives a membership | ``test_mirror_never_lowers_or_revives_a_membership`` |
| M6 | ``mirror`` moves a placement | ``test_mirror_holds_on_a_placement_elsewhere`` |
| M7 | Kaveri joins Dewin's Console org | ``test_mirror_arms_dewin_and_kaveri_and_a_self_signup_resolves_to_nothing`` |
| M8 | ``check_key`` keeps a key with an extra ``provision`` | ``test_check_key_reads_live_box_and_capabilities`` |
| M9 | ``mirror`` arms an app box | ``test_mirror_holds_on_an_app_box`` |
| M10 | a Kaveri row stays in Dewin's org, or a Dewin member's row goes | ``test_a_kaveri_row_in_dewins_org_is_deleted_once`` |
| M11 | a second run provisions again or grants credits again | ``test_a_second_run_changes_nothing`` |
"""
from __future__ import annotations

import importlib.util
import io
import os
import re
import shutil
import subprocess
import sys
import uuid
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
GCP = ROOT / "deploy" / "gcp"
NAME_LINE = re.compile(r"^\s*([A-Z_][A-Z0-9_]*)=(.*)$")
FAKE_ORG_KEY = "cc_live_" + "o" * 24
FAKE_DEPL_KEY = "cc_depl_" + "a" * 12 + "_" + "b" * 20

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


# ── The static wiring ───────────────────────────────────────────────────────


def test_the_template_names_both_settings_from_the_render():
    names = _names(_read(GCP / "env" / "app.env.template"))
    assert names["CUSTOMER_CONSOLE_DEPLOYMENT_KEY"] == "{{var:CC_DEPLOYMENT_KEY}}"
    assert names["CUSTOMER_CONSOLE_ROUTER_USES_DEPLOYMENT_KEY"] == "{{var:CC_ROUTER_USES_DEPLOYMENT_KEY}}"
    assert names["CUSTOMER_CONSOLE_ORG_KEY"] == "{{secret?:cc-org-key}}"


def test_the_setting_names_are_the_gateway_fields():
    from acb_common.settings import Settings

    assert "customer_console_deployment_key" in Settings.model_fields
    assert Settings.model_fields["customer_console_router_uses_deployment_key"].default is False


def test_production_turns_it_on_for_dewin():
    names = _names(_read(GCP / "gcp.prod.conf"))
    assert names["AROH_CC_DEPLOYMENT_KEY"] == "on"
    assert names["AROH_CC_ARM_ORG"] == "ecdb2d7b-c865-433b-80ad-ec791f89c422"
    assert "AROH_CC_DEPLOYMENT_KEY" not in _names(_read(GCP / "gcp.conf"))


def test_infra_always_writes_both_metadata_keys():
    text = _read(GCP / "infra.sh")
    assert 'm="$m,aroh-cc-deployment-key=${AROH_CC_DEPLOYMENT_KEY:-off}"' in text
    assert 'm="$m,aroh-cc-key-org=${AROH_CC_ARM_ORG:-none}"' in text


def test_deploy_runs_the_box_step_before_the_services_and_renders_again():
    text = _read(GCP / "deploy.sh")
    step = text.index('bash "$GCP_DIR/cc_key.sh"')
    assert text.index('bash "$GCP_DIR/db_init.sh"') < step < text.index('say "7. The services"')
    # The render runs again after the box step, inside the same `on` branch.
    assert step < text.index('bash "$GCP_DIR/render_env.sh"', step) < text.index('say "7. The services"')


def test_every_console_db_call_exports_the_sql_root_cert():
    """The 5999 release of 14 Dec 2026 held at step 5b with "root certificate
    file /home/acb/.postgresql/root.crt does not exist": the mint exported the
    Console URL and not PGSSLROOTCERT, so libpq looked for its default file.
    Every Console DB call in cc_key.sh and deploy.sh must take the cert path from
    the SAME env file as the URL (step 8d is the model).

    Mutation: drop PGSSLROOTCERT from any such line and this test fails."""
    pat = re.compile(r'export_names\s+"\$1/apps/services/customer_console/\.env"([^\n]*)')
    seen = 0
    for name in ("cc_key.sh", "deploy.sh"):
        for m in pat.finditer(_read(GCP / name)):
            names = m.group(1).split()
            if "CUSTOMER_CONSOLE_DATABASE_URL" in names:
                seen += 1
                assert "PGSSLROOTCERT" in names, f"{name}: {m.group(0)}"
    # The mint, tool() (check-key, mirror, retire) and step 8d.
    assert seen >= 3
    assert re.search(r"(?m)^PGSSLROOTCERT=/etc/aroh/", _read(GCP / "env" / "customer_console.env.template"))


def _key_caps(signup: str) -> list[str]:
    """The CC_KEY_CAPS that cc_key.sh asks for, with aroh-self-signup = *signup*."""
    sh = _read(GCP / "cc_key.sh")
    base = re.search(r'^CC_KEY_BASE_CAPS="([a-z_,]+)"$', sh, re.M)
    arm = re.search(rf'^  {signup}\) CC_KEY_CAPS="\$\{{CC_KEY_CAPS:-\$CC_KEY_BASE_CAPS([a-z_,]*)\}}" ;;$', sh, re.M)
    assert base is not None and arm is not None
    return (base.group(1) + arm.group(1)).split(",")


def test_the_box_key_cannot_provision_a_signup():
    """With sign-up off, the box key holds no ``provision`` (review of task
    5999). A sign-up org placed with it would start on a trial with AI."""
    caps = _key_caps("off")
    assert "serve" in caps and "resolve" in caps
    assert "provision" not in caps


def test_the_box_key_provisions_a_signup_only_while_signup_is_on():
    """Task 6336, Ishaan 2026-12-15: "keep it same as Metorite". With the key
    aroh-self-signup on, a sign-up mirrors onto the Console with the box key
    and starts on the normal trial, with no hold. The render turns sign-up on
    only with the proven deployment arm, so each org bills its own Console org
    and never the org key of Dewin."""
    assert "provision" in _key_caps("on")
    sh = _read(GCP / "cc_key.sh")
    assert 'signup="$(md_key instance/attributes/aroh-self-signup)" || exit 1' in sh
    assert '*) fail "aroh-self-signup must be on or off" ;;' in sh
    assert "SIGNUP_STARTS_SUSPENDED" not in _read(GCP / "env" / "customer_console.env.template")


def test_deploy_drops_the_org_key_copy_after_the_box_step():
    text = _read(GCP / "deploy.sh")
    step = text.index('bash "$GCP_DIR/cc_key.sh"')
    assert text.index('rm -f "$AROH_RUN/cc-org-key"', step) < text.index('say "7. The services"')


def test_a_replaced_key_is_revoked_only_after_the_services_restart():
    """The running gateway may present the replaced key until step 7."""
    deploy = _read(GCP / "deploy.sh")
    assert deploy.index('say "7. The services"') < deploy.index('bash "$GCP_DIR/cc_key.sh" retire')
    box = _read(GCP / "cc_key.sh")
    # The only `tool retire` call sits in the retire branch, which exits.
    assert box.count("tool retire") == 1
    branch = box.index('if [ "$mode" = retire ]; then')
    assert branch < box.index("tool retire") < box.index("# 1. The key.")


def test_the_box_step_keeps_the_token_off_every_output():
    text = _read(GCP / "cc_key.sh")
    # The mint's stdout goes to a root file, never to the log.
    assert '> "$tmp" 2>>"$err" </dev/null' in text
    assert 'mv -f "$tmp" "$key_file"' in text
    # The state file is written only on the `armed` verdict.
    assert text.count('> "$state_file"') == 1
    assert 'if [ "$verdict" = armed ]; then' in text
    # Nothing echoes the token or the key file.
    assert 'echo "$token' not in text and 'cat "$key_file"' not in text


# ── The render, with stubs ──────────────────────────────────────────────────


def _render_code() -> str:
    """The real code, from the arm block to the end of the var table."""
    text = _read(GCP / "render_env.sh")
    start = text.index("# The deployment-key arm of the Router (task 5999).")
    end = text.index('\nrender "$GCP_DIR/env/app.env.template"')
    return text[start:end]


def _render(tmp_path: Path, *, switch: str, state: str | None,
            key: str | None) -> tuple[subprocess.CompletedProcess[str], Path]:
    out = tmp_path / "out"
    out.mkdir()
    run = tmp_path / "run"
    run.mkdir()
    etc = tmp_path / "etc"
    etc.mkdir()
    if state is not None:
        (run / "cc-ai-arm").write_text(state, encoding="utf-8")
    if key is not None:
        (etc / "cc-deployment-key").write_text(key, encoding="utf-8")
    script = tmp_path / "render.sh"
    script.write_text(
        "set -euo pipefail\n"
        f". '{(GCP / 'lib.sh').as_posix()}'\n"
        f"GCP_DIR='{GCP.as_posix()}'\n"
        f". '{(GCP / 'gcp.conf').as_posix()}'\n"
        f"AROH_RUN='{run.as_posix()}'\n"
        f"AROH_ETC='{etc.as_posix()}'\n"
        # Task 6336: the window holds the CA write and the sign-up check of
        # the database. The stubs give a CA and a database with no sign-up org.
        "fetch() { printf -- '-----BEGIN CERTIFICATE-----\\nX\\n'; }\n"
        f"err_file='{(run / 'err').as_posix()}'\n"
        "timeout() { shift; \"$@\"; }\n"
        "psql() { cat >/dev/null; echo 0; }\n"
        "fail() { printf 'FAIL %s\\n' \"$*\" >&2; exit 1; }\n"
        "note() { printf 'NOTE %s\\n' \"$*\" >&2; }\n"
        'as_acb() { "$@"; }\n'
        "md_key() { case \"$1\" in instance/attributes/aroh-cc-deployment-key) printf '%s' \"$SWITCH\" ;; "
        "instance/name) printf 'aroh-prod-1' ;; *) printf '' ;; esac; }\n"
        "org_ids() { printf ''; }\n"
        "org_aliases() { printf ''; }\n"  # task 6417
        "deployment_label() { printf 'aroh-prod'; }\n"
        "acb_env() { printf 'prod'; }\n"
        "declare -A cache=()\n"
        'missing=""\n'
        "load() { [ -n \"${cache[$1]+x}\" ] && return 0; "
        "if [ \"$1\" = cc-org-key ]; then cache[$1]=\"$ORG_KEY\"; else cache[$1]=\"fake-$1\"; fi; }\n"
        "prefix=aroh-prod base=example.test sql_ip=10.44.0.10 sslmode=verify-ca\n"
        "demo_email='' email_otp=false ms_verified=false gmail_connect=false gmail_members=''\n"
        "email_sync=false router_serving=true\n"
        "seed='none'\n"
        + _render_code()
        + f"\nrender \"$GCP_DIR/env/app.env.template\" '{(out / 'app.env').as_posix()}'\n",
        encoding="utf-8", newline="\n",
    )
    env = {**os.environ, "SWITCH": switch, "ORG_KEY": FAKE_ORG_KEY}
    r = subprocess.run(["bash", script.as_posix()], capture_output=True, text=True,
                       encoding="utf-8", env=env, timeout=60)
    return r, tmp_path


def _app(root: Path) -> dict[str, str]:
    return _names(_read(root / "out" / "app.env"))


@needs_bash
def test_render_off_is_as_before(tmp_path: Path):
    r, root = _render(tmp_path, switch="off", state="armed", key=FAKE_DEPL_KEY)
    assert r.returncode == 0, r.stderr
    app = _app(root)
    assert app["CUSTOMER_CONSOLE_ORG_KEY"] == FAKE_ORG_KEY
    assert app["CUSTOMER_CONSOLE_DEPLOYMENT_KEY"] == ""
    assert app["CUSTOMER_CONSOLE_ROUTER_USES_DEPLOYMENT_KEY"] == "false"
    assert not (root / "run" / "cc-org-key").exists()


@needs_bash
@pytest.mark.parametrize("state,key", [(None, FAKE_DEPL_KEY), ("held", FAKE_DEPL_KEY),
                                       ("armed", None), ("armed", "")])
def test_render_on_not_proven_keeps_the_org_key(tmp_path: Path, state, key):
    r, root = _render(tmp_path, switch="on", state=state, key=key)
    assert r.returncode == 0, r.stderr
    app = _app(root)
    assert app["CUSTOMER_CONSOLE_ORG_KEY"] == FAKE_ORG_KEY
    assert app["CUSTOMER_CONSOLE_DEPLOYMENT_KEY"] == ""
    assert app["CUSTOMER_CONSOLE_ROUTER_USES_DEPLOYMENT_KEY"] == "false"
    # The org key goes to the root-only tmpfs file for cc_key.sh.
    assert _read(root / "run" / "cc-org-key").rstrip("\n") == FAKE_ORG_KEY


@needs_bash
def test_render_on_and_proven_presents_the_deployment_key(tmp_path: Path):
    r, root = _render(tmp_path, switch="on", state="armed\n", key=FAKE_DEPL_KEY)
    assert r.returncode == 0, r.stderr
    app = _app(root)
    assert app["CUSTOMER_CONSOLE_DEPLOYMENT_KEY"] == FAKE_DEPL_KEY
    assert app["CUSTOMER_CONSOLE_ROUTER_USES_DEPLOYMENT_KEY"] == "true"
    assert app["CUSTOMER_CONSOLE_ORG_KEY"] == ""
    # The token is never in the log of the render.
    assert FAKE_DEPL_KEY not in r.stderr and FAKE_DEPL_KEY not in r.stdout


@needs_bash
def test_render_refuses_a_bad_key_file(tmp_path: Path):
    r, _ = _render(tmp_path, switch="on", state="armed", key="cc_live_" + "x" * 24)
    assert r.returncode != 0
    assert "does not hold a deployment key" in r.stderr


@needs_bash
def test_render_refuses_an_unknown_switch(tmp_path: Path):
    r, _ = _render(tmp_path, switch="yes", state=None, key=None)
    assert r.returncode != 0
    assert "aroh-cc-deployment-key must be on or off" in r.stderr


# ── The mirror and the proof (R8) ───────────────────────────────────────────

_CC_URL = os.environ.get("CUSTOMER_CONSOLE_DATABASE_URL", "").strip()
_TENANT_URL = os.environ.get("TENANT_LADDER_DATABASE_URL", "").strip()
r8 = pytest.mark.skipif(
    not (_CC_URL and _TENANT_URL),
    reason="R8: CUSTOMER_CONSOLE_DATABASE_URL and TENANT_LADDER_DATABASE_URL unset. "
           "A skip here is not a pass.",
)


def _tool():
    spec = importlib.util.spec_from_file_location(
        "aroh_console_ai_arm", ROOT / "scripts" / "aroh_console_ai_arm.py")
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    sys.modules["aroh_console_ai_arm"] = mod
    spec.loader.exec_module(mod)
    return mod


if _CC_URL and _TENANT_URL:
    # A fully promoted tenant catalog of its own, with the non-privileged app
    # role, as the other tenant R8 suites use (the shared base has no schema).
    from tests.unit.test_h3_rls_promotion_rehearsal import promoted  # noqa: F401

#: The tenant engine that the TOOL reads through: the non-privileged app role,
#: so the RLS bind of the tool is under test too. Set by ``engines``.
_APP: dict[str, object] = {}


@pytest.fixture(scope="module")
def engines(promoted):
    from sqlalchemy import create_engine

    from tests.unit._customer_console_ladder import apply_ladder

    cc = create_engine(_CC_URL, future=True)
    with cc.begin() as conn:
        apply_ladder(conn)
    app = create_engine(promoted.app_url, future=True)
    _APP["engine"] = app
    yield cc, promoted.admin_engine
    _APP.clear()
    app.dispose()
    cc.dispose()


def _tenant_org(tenant, members: list[tuple[str, str, str]]) -> str:
    """One tenant org with members ``(email, role_slug, status)``."""
    from sqlalchemy import text

    org = str(uuid.uuid4())
    slug = f"arm-{org[:8]}"
    with tenant.begin() as c:
        c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": org})
        c.execute(text("INSERT INTO organization (id, slug, display_name) VALUES (:o, :s, :s)"),
                  {"o": org, "s": slug})
        for rank, role in enumerate(("owner", "admin", "member")):
            c.execute(text(
                "INSERT INTO org_role (organization_id, slug, display_name, description, is_system, rank) "
                "VALUES (:o, :r, :r, :r, true, :k)"), {"o": org, "r": role, "k": rank * 10})
        for email, role, status in members:
            uid = c.execute(text(
                "INSERT INTO app_user (email, display_name, role, status, organization_id) "
                "VALUES (:e, :e, 'employee', :st, CAST(:o AS uuid)) RETURNING id"),
                {"e": email, "o": org, "st": status}).scalar()
            rid = c.execute(text(
                "SELECT id FROM org_role WHERE organization_id = CAST(:o AS uuid) AND slug = :r"),
                {"o": org, "r": role}).scalar()
            c.execute(text("INSERT INTO user_role (user_id, role_id) VALUES (:u, :r)"),
                      {"u": uid, "r": rid})
    return org


def _console_org_with_key(cc, deployment_id: str | None) -> tuple[str, str]:
    """A Console org (placed on *deployment_id* when given) and its org key."""
    from customer_console import store
    from customer_console.keys import mint_key

    slug = f"cc-{uuid.uuid4().hex[:10]}"
    with cc.begin() as c:
        org = store.ensure_organization(c, slug=slug, name=slug)
        if deployment_id:
            store.place_organization(c, org_id=org, deployment_id=deployment_id)
        minted = mint_key()
        from sqlalchemy import text

        c.execute(text(
            "INSERT INTO llm_api_key (organization_id, prefix, key_hash, label) "
            "VALUES (CAST(:o AS uuid), :p, :h, 'test')"),
            {"o": org, "p": minted.prefix, "h": minted.key_hash})
    return org, minted.token


def _box(cc) -> tuple[str, str]:
    from tests.unit._customer_console_ladder import ensure_deployment

    label = f"aroh-t{uuid.uuid4().hex[:8]}"
    with cc.begin() as c:
        return label, ensure_deployment(c, label=label)


def _emails(n: int) -> list[str]:
    tag = uuid.uuid4().hex[:8]
    return [f"m{i}.{tag}@arm.test" for i in range(n)]


def _run_mirror(tool, cc, tenant, *, label, key_org=None, slug_orgs=(), org_key=""):
    out = io.StringIO()
    ok = tool.mirror(cc, _APP.get("engine", tenant), deployment_label=label, key_org=key_org,
                     slug_orgs=list(slug_orgs), org_key=org_key, out=out)
    return ok, out.getvalue().splitlines()


@r8
def test_mirror_arms_dewin_and_kaveri_and_a_self_signup_resolves_to_nothing(engines):
    from customer_console import store
    from sqlalchemy import text

    tool = _tool()
    cc, tenant = engines
    label, dep = _box(cc)
    owner, admin, member, invited = _emails(4)
    dewin = _tenant_org(tenant, [(owner, "owner", "active"), (admin, "admin", "active"),
                                 (member, "member", "active"), (invited, "member", "invited")])
    (k_owner,) = _emails(1)
    kaveri = _tenant_org(tenant, [(k_owner, "owner", "active")])
    (stranger,) = _emails(1)
    _tenant_org(tenant, [(stranger, "owner", "active")])  # a self-signup org
    dewin_cc, org_key = _console_org_with_key(cc, deployment_id=None)

    ok, lines = _run_mirror(tool, cc, tenant, label=label, key_org=dewin,
                            slug_orgs=[kaveri], org_key=org_key)
    assert ok, lines
    assert lines[-1] == "armed"
    assert (f"AROH-CC-AI tenant={dewin} console_org={dewin_cc} placement=new members=4 "
            "added=4 resolved=4 raised=0 deleted=0 skipped=0") in lines
    with cc.begin() as c:
        kaveri_cc = c.execute(text(
            "SELECT id::text FROM organization WHERE slug = :s"),
            {"s": _tenant_slug(tenant, kaveri)}).scalar()
    # Kaveri has a Console org of its own, with its tenant slug (task 6350).
    # The provision door made it and its owner row, so the mirror adds none.
    assert kaveri_cc and kaveri_cc != dewin_cc
    assert (f"AROH-CC-AI tenant={kaveri} console_org={kaveri_cc} placement=provisioned "
            "members=1 added=0 resolved=1 raised=0 deleted=0 skipped=0") in lines
    with cc.begin() as c:
        for e in (owner, admin, member, invited):
            vis = store.deployment_visible_orgs(c, deployment_id=dep, email=e)
            assert [v["organization_id"] for v in vis] == [dewin_cc]
        k_vis = store.deployment_visible_orgs(c, deployment_id=dep, email=k_owner)
        assert [v["organization_id"] for v in k_vis] == [kaveri_cc]
        # The self-signup org was not named, so its member resolves to nothing:
        # the Router answers 403 for it.
        assert store.deployment_visible_orgs(c, deployment_id=dep, email=stranger) == []
        # The roles follow the tenant, and the invited member stays invited.
        rows = dict(c.execute(text(
            "SELECT ui.email::text, m.role || '/' || m.status FROM org_membership m "
            "JOIN user_identity ui ON ui.id = m.user_identity_id "
            "WHERE m.organization_id = CAST(:o AS uuid)"), {"o": dewin_cc}).all())
    assert rows[owner] == "owner/active" and rows[admin] == "admin/active"
    assert rows[member] == "member/active" and rows[invited] == "member/invited"

    # A second run is a no-op that still says armed.
    ok, lines = _run_mirror(tool, cc, tenant, label=label, key_org=dewin,
                            slug_orgs=[kaveri], org_key=org_key)
    assert ok and "placement=present members=4 added=0 resolved=4 raised=0 deleted=0" in lines[0]
    assert "placement=present members=1 added=0 resolved=1 raised=0 deleted=0" in lines[1]

    # The tenant moves on: the invited member is active, and the member is an
    # admin. The next boot raises both rows.
    with tenant.begin() as t:
        t.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": dewin})
        t.execute(text("UPDATE app_user SET status = 'active' WHERE lower(email) = :e"),
                  {"e": invited})
        t.execute(text(
            "INSERT INTO user_role (user_id, role_id) SELECT u.id, r.id FROM app_user u, org_role r "
            "WHERE lower(u.email) = :e AND r.organization_id = CAST(:o AS uuid) AND r.slug = 'admin'"),
            {"e": member, "o": dewin})
    ok, lines = _run_mirror(tool, cc, tenant, label=label, key_org=dewin,
                            slug_orgs=[kaveri], org_key=org_key)
    assert ok and "added=0 resolved=4 raised=2 deleted=0" in lines[0]
    with cc.begin() as c:
        rows = dict(c.execute(text(
            "SELECT ui.email::text, m.role || '/' || m.status FROM org_membership m "
            "JOIN user_identity ui ON ui.id = m.user_identity_id "
            "WHERE m.organization_id = CAST(:o AS uuid)"), {"o": dewin_cc}).all())
    assert rows[member] == "admin/active" and rows[invited] == "member/active"


@r8
def test_mirror_writes_no_credit_and_no_seat(engines):
    """When each Console org exists, the mirror writes no credit and no seat."""
    from sqlalchemy import text

    tool = _tool()
    cc, tenant = engines
    label, _ = _box(cc)
    (owner,) = _emails(1)
    dewin = _tenant_org(tenant, [(owner, "owner", "active")])
    _dewin_cc, org_key = _console_org_with_key(cc, deployment_id=None)
    (k_owner,) = _emails(1)
    kaveri = _tenant_org(tenant, [(k_owner, "owner", "active")])
    from customer_console import store

    with cc.begin() as c:  # Kaveri's Console org exists already: it is reused
        slug = _tenant_slug(tenant, kaveri)
        store.ensure_organization(c, slug=slug, name=slug)

    def counts():
        with cc.begin() as c:
            return tuple(c.execute(text(f"SELECT count(*) FROM {t}")).scalar()
                         for t in ("credit_ledger", "seat_assignment", "seat_grant"))

    before = counts()
    ok, lines = _run_mirror(tool, cc, tenant, label=label, key_org=dewin,
                            slug_orgs=[kaveri], org_key=org_key)
    assert ok, lines
    assert counts() == before


@r8
def test_mirror_never_lowers_or_revives_a_membership(engines):
    from sqlalchemy import text

    tool = _tool()
    cc, tenant = engines
    label, dep = _box(cc)
    owner, boss = _emails(2)
    dewin = _tenant_org(tenant, [(owner, "owner", "active"), (boss, "member", "active")])
    dewin_cc, org_key = _console_org_with_key(cc, deployment_id=dep)
    from customer_console import store

    with cc.begin() as c:
        for email, role, status in ((owner, "member", "suspended"), (boss, "owner", "active")):
            ident = store.ensure_identity(c, email=email)
            c.execute(text(
                "INSERT INTO org_membership (organization_id, user_identity_id, role, status) "
                "VALUES (CAST(:o AS uuid), CAST(:i AS uuid), :r, :s)"),
                {"o": dewin_cc, "i": ident, "r": role, "s": status})
    ok, lines = _run_mirror(tool, cc, tenant, label=label, key_org=dewin, org_key=org_key)
    assert "added=0" in lines[0] and "raised=0" in lines[0]
    with cc.begin() as c:
        rows = dict(c.execute(text(
            "SELECT ui.email::text, m.role || '/' || m.status FROM org_membership m "
            "JOIN user_identity ui ON ui.id = m.user_identity_id "
            "WHERE m.organization_id = CAST(:o AS uuid)"), {"o": dewin_cc}).all())
    # A suspended row stays suspended even though the tenant says owner, and
    # an owner on the Console stays owner though the tenant says member.
    assert rows[owner] == "member/suspended" and rows[boss] == "owner/active"
    # deployment_visible_orgs does not read the status, so the proof passes.
    assert ok and lines[-1] == "armed"


@r8
def test_mirror_holds_when_a_member_is_in_a_second_org(engines):
    tool = _tool()
    cc, tenant = engines
    label, dep = _box(cc)
    (both,) = _emails(1)
    dewin = _tenant_org(tenant, [(both, "owner", "active")])
    _dewin_cc, org_key = _console_org_with_key(cc, deployment_id=None)
    other_cc, _ = _console_org_with_key(cc, deployment_id=dep)
    from customer_console import store
    from sqlalchemy import text

    with cc.begin() as c:
        ident = store.ensure_identity(c, email=both)
        c.execute(text(
            "INSERT INTO org_membership (organization_id, user_identity_id, role, status) "
            "VALUES (CAST(:o AS uuid), CAST(:i AS uuid), 'member', 'active')"),
            {"o": other_cc, "i": ident})
    ok, lines = _run_mirror(tool, cc, tenant, label=label, key_org=dewin, org_key=org_key)
    assert not ok
    assert lines[-1].startswith("held: 1 of 1 members")
    assert both not in "\n".join(lines)  # no email in the output


@r8
def test_mirror_holds_on_a_placement_elsewhere(engines):
    from customer_console import store

    tool = _tool()
    cc, tenant = engines
    label, _dep = _box(cc)
    _, other_dep = _box(cc)
    (owner,) = _emails(1)
    dewin = _tenant_org(tenant, [(owner, "owner", "active")])
    dewin_cc, org_key = _console_org_with_key(cc, deployment_id=other_dep)
    ok, lines = _run_mirror(tool, cc, tenant, label=label, key_org=dewin, org_key=org_key)
    assert not ok and "placed on another deployment" in lines[-1]
    with cc.begin() as c:
        assert store.current_placement(c, org_id=dewin_cc) == other_dep


@r8
@pytest.mark.parametrize("org_key", ["", "cc_live_" + "z" * 24])
def test_mirror_holds_without_a_live_org_key(engines, org_key):
    tool = _tool()
    cc, tenant = engines
    label, _ = _box(cc)
    (owner,) = _emails(1)
    dewin = _tenant_org(tenant, [(owner, "owner", "active")])
    ok, lines = _run_mirror(tool, cc, tenant, label=label, key_org=dewin, org_key=org_key)
    assert not ok and lines[-1].startswith("held: the org key")


@r8
def test_mirror_holds_on_an_unknown_box(engines):
    tool = _tool()
    cc, tenant = engines
    ok, lines = _run_mirror(tool, cc, tenant, label="aroh-nobox-" + uuid.uuid4().hex[:6],
                            key_org=str(uuid.uuid4()), org_key=FAKE_ORG_KEY)
    assert not ok and lines == [lines[-1]] and lines[-1].startswith("held: no Console deployment")


@r8
def test_check_key_reads_live_box_and_capabilities(engines):
    from tests.unit._customer_console_ladder import mint_deployment_key

    tool = _tool()
    cc, _ = engines
    label, dep = _box(cc)
    other_label, other_dep = _box(cc)
    caps = ["resolve", "serve", "member_admin"]
    with cc.begin() as c:
        token = mint_deployment_key(c, deployment_id=dep, capabilities=caps)
        # `door_redeem` has the rule of `provision` (task 6975).
        wides = {extra: mint_deployment_key(c, deployment_id=dep, capabilities=[*caps, extra])
                 for extra in ("provision", "door_redeem")}
        narrow = mint_deployment_key(c, deployment_id=dep, capabilities=["resolve"])
        foreign = mint_deployment_key(c, deployment_id=other_dep, capabilities=caps)
    with cc.begin() as c:
        assert tool.check_key(c, token=token, deployment_label=label, capabilities=caps)
        # An old key with an unasked extra is absent, so the box mints a narrow one.
        for extra, wide in wides.items():
            assert not tool.check_key(c, token=wide, deployment_label=label, capabilities=caps)
            assert tool.check_key(c, token=wide, deployment_label=label,
                                  capabilities=[*caps, extra])
        assert not tool.check_key(c, token=narrow, deployment_label=label, capabilities=caps)
        assert not tool.check_key(c, token=foreign, deployment_label=label, capabilities=caps)
        assert not tool.check_key(c, token=token[:-2] + "xx", deployment_label=label, capabilities=caps)
        assert not tool.check_key(c, token="", deployment_label=label, capabilities=caps)
        assert not tool.check_key(c, token=FAKE_ORG_KEY, deployment_label=label, capabilities=caps)
    _ = other_label


@r8
def test_retire_revokes_only_a_key_of_this_box(engines):
    from tests.unit._customer_console_ladder import mint_deployment_key

    tool = _tool()
    cc, _ = engines
    label, dep = _box(cc)
    _, other_dep = _box(cc)
    caps = ["resolve", "serve"]
    with cc.begin() as c:
        old = mint_deployment_key(c, deployment_id=dep, capabilities=caps)
        foreign = mint_deployment_key(c, deployment_id=other_dep, capabilities=caps)
    with cc.begin() as c:
        assert not tool.retire_key(c, token=foreign, deployment_label=label)
        assert not tool.retire_key(c, token=FAKE_ORG_KEY, deployment_label=label)
        assert tool.retire_key(c, token=old, deployment_label=label)
        assert not tool.retire_key(c, token=old, deployment_label=label)
    with cc.begin() as c:
        assert not tool.check_key(c, token=old, deployment_label=label, capabilities=caps)


@r8
def test_mirror_holds_on_an_app_box(engines):
    from sqlalchemy import text

    tool = _tool()
    cc, tenant = engines
    label, dep = _box(cc)
    with cc.begin() as c:
        cols = {r[0] for r in c.execute(text(
            "SELECT column_name FROM information_schema.columns WHERE table_name = 'deployment'"))}
        if "app" not in cols:
            pytest.fail("deployment.app is missing from the Console ladder")
        app = "arm" + uuid.uuid4().hex[:8]
        c.execute(text(
            "INSERT INTO plan_catalog (slug, name, kind, price_inr, active, sort_order) "
            "VALUES (:a, :a, 'app', 0, FALSE, 999)"), {"a": app})
        c.execute(text("UPDATE deployment SET app = :a WHERE id = CAST(:d AS uuid)"),
                  {"a": app, "d": dep})
    (owner,) = _emails(1)
    dewin = _tenant_org(tenant, [(owner, "owner", "active")])
    _, org_key = _console_org_with_key(cc, deployment_id=None)
    ok, lines = _run_mirror(tool, cc, tenant, label=label, key_org=dewin, org_key=org_key)
    assert not ok and lines == [f"held: {label} is an app box"]


def _tenant_slug(tenant, org: str) -> str:
    from sqlalchemy import text

    with tenant.begin() as c:
        return c.execute(text("SELECT slug FROM organization WHERE id = CAST(:o AS uuid)"),
                         {"o": org}).scalar()


def _rows(cc, org: str) -> dict[str, str]:
    from sqlalchemy import text

    with cc.begin() as c:
        return dict(c.execute(text(
            "SELECT ui.email::text, m.role || '/' || m.status FROM org_membership m "
            "JOIN user_identity ui ON ui.id = m.user_identity_id "
            "WHERE m.organization_id = CAST(:o AS uuid)"), {"o": org}).all())


def _counts(cc, org: str) -> tuple[int, ...]:
    from sqlalchemy import text

    with cc.begin() as c:
        return tuple(c.execute(text(
            f"SELECT count(*) FROM {t} WHERE organization_id = CAST(:o AS uuid)"),
            {"o": org}).scalar()
            for t in ("credit_ledger", "seat_grant", "seat_assignment", "org_subscription",
                      "org_membership"))


@r8
def test_two_tenant_orgs_end_in_two_console_orgs(engines, monkeypatch):
    """Kaveri gets its own Console org by its slug, made by the provision door,
    with the trial, the core seats and the starter credits, and its own roles."""
    # tests/conftest.py turns the starter grant off. Turn it on here, with no
    # daily cap, because the shared scratch Console may pass 20 grants a day.
    monkeypatch.setenv("CUSTOMER_CONSOLE_STARTER_CREDITS", "500")
    monkeypatch.setenv("CUSTOMER_CONSOLE_STARTER_DAILY_CAP", "0")
    from customer_console import store
    from sqlalchemy import text

    tool = _tool()
    cc, tenant = engines
    label, dep = _box(cc)
    (d_owner,) = _emails(1)
    k_owner, k_admin, k_member, k_invited = _emails(4)
    dewin = _tenant_org(tenant, [(d_owner, "owner", "active")])
    kaveri = _tenant_org(tenant, [(k_owner, "owner", "active"), (k_admin, "admin", "active"),
                                  (k_member, "member", "active"),
                                  (k_invited, "member", "invited")])
    dewin_cc, org_key = _console_org_with_key(cc, deployment_id=None)
    ok, lines = _run_mirror(tool, cc, tenant, label=label, key_org=dewin,
                            slug_orgs=[kaveri], org_key=org_key)
    assert ok, lines
    with cc.begin() as c:
        kaveri_cc = c.execute(text(
            "SELECT id::text FROM organization WHERE slug = :s"),
            {"s": _tenant_slug(tenant, kaveri)}).scalar()
        assert store.current_placement(c, org_id=kaveri_cc) == dep
        sub = c.execute(text("SELECT status FROM org_subscription "
                             "WHERE organization_id = CAST(:o AS uuid)"), {"o": kaveri_cc}).scalar()
        seats = c.execute(text("SELECT sum(quantity_purchased) FROM seat_grant "
                               "WHERE organization_id = CAST(:o AS uuid)"), {"o": kaveri_cc}).scalar()
        credits = c.execute(text("SELECT count(*) FROM credit_ledger "
                                 "WHERE organization_id = CAST(:o AS uuid)"), {"o": kaveri_cc}).scalar()
    assert kaveri_cc != dewin_cc
    assert sub == "trial" and seats == 4 and credits == 1
    assert _rows(cc, kaveri_cc) == {k_owner: "owner/active", k_admin: "admin/active",
                                    k_member: "member/active", k_invited: "member/invited"}
    assert set(_rows(cc, dewin_cc)) == {d_owner}
    assert f"console_org={kaveri_cc} placement=provisioned members=4 added=3" in lines[1]


@r8
def test_a_kaveri_row_in_dewins_org_is_deleted_once(engines):
    """The old guest rows go, a person in both tenant orgs keeps the Dewin row,
    and a row in any other Console org stays."""
    from customer_console import store
    from sqlalchemy import text

    tool = _tool()
    cc, tenant = engines
    label, dep = _box(cc)
    d_owner, k_owner, k_member, both = _emails(4)
    dewin = _tenant_org(tenant, [(d_owner, "owner", "active"), (both, "member", "active")])
    kaveri = _tenant_org(tenant, [(k_owner, "owner", "active"), (k_member, "member", "active")])
    dewin_cc, org_key = _console_org_with_key(cc, deployment_id=dep)
    other_cc, _ = _console_org_with_key(cc, deployment_id=None)  # not placed here
    with cc.begin() as c:
        for email in (k_owner, k_member):  # the guest rows of task 5999
            ident = store.ensure_identity(c, email=email)
            for org in (dewin_cc, other_cc):
                c.execute(text(
                    "INSERT INTO org_membership (organization_id, user_identity_id, role, status) "
                    "VALUES (CAST(:o AS uuid), CAST(:i AS uuid), 'member', 'active')"),
                    {"o": org, "i": ident})
        ident = store.ensure_identity(c, email=k_member)
        store.grant_seats(c, org_id=dewin_cc, plan_slug="core", quantity=5, reason="manual")
        store.try_assign_seat(c, org_id=dewin_cc, plan_slug="core", identity_id=ident,
                              source="core")

    ok, lines = _run_mirror(tool, cc, tenant, label=label, key_org=dewin,
                            slug_orgs=[kaveri], org_key=org_key)
    assert ok, lines
    assert "deleted=2" in lines[1]
    assert set(_rows(cc, dewin_cc)) == {d_owner, both}
    assert set(_rows(cc, other_cc)) == {k_owner, k_member}
    with cc.begin() as c:
        live = c.execute(text(
            "SELECT count(*) FROM seat_assignment WHERE organization_id = CAST(:o AS uuid) "
            "AND released_at IS NULL AND user_identity_id = CAST(:i AS uuid)"),
            {"o": dewin_cc, "i": ident}).scalar()
        assert live == 0  # the seat of a deleted row is released, never deleted
        for e in (k_owner, k_member):
            vis = store.deployment_visible_orgs(c, deployment_id=dep, email=e)
            assert [v["slug"] for v in vis] == [_tenant_slug(tenant, kaveri)]

    # The tenant plane holds each email once (app_user_email_lower_key), so no
    # person is in both tenant orgs. The keep set still guards the delete: a
    # Dewin member's row stays even when a slug org list names that person.
    with cc.begin() as c:
        gone = tool.drop_slug_rows(
            c, key_console_org=dewin_cc,
            members=[tool.TenantMember(email=both, status="active", role="member")],
            keep_emails={d_owner, both})
    assert gone == 0 and both in _rows(cc, dewin_cc)
    ok, lines = _run_mirror(tool, cc, tenant, label=label, key_org=dewin,
                            slug_orgs=[kaveri], org_key=org_key)
    assert ok and "deleted=0" in lines[1]


@r8
def test_a_second_run_changes_nothing(engines):
    tool = _tool()
    cc, tenant = engines
    label, _ = _box(cc)
    (d_owner,) = _emails(1)
    k_owner, k_member = _emails(2)
    dewin = _tenant_org(tenant, [(d_owner, "owner", "active")])
    kaveri = _tenant_org(tenant, [(k_owner, "owner", "active"), (k_member, "member", "invited")])
    dewin_cc, org_key = _console_org_with_key(cc, deployment_id=None)
    ok, first = _run_mirror(tool, cc, tenant, label=label, key_org=dewin,
                            slug_orgs=[kaveri], org_key=org_key)
    assert ok, first
    from sqlalchemy import text

    with cc.begin() as c:
        kaveri_cc = c.execute(text("SELECT id::text FROM organization WHERE slug = :s"),
                              {"s": _tenant_slug(tenant, kaveri)}).scalar()
    before = (_counts(cc, dewin_cc), _counts(cc, kaveri_cc), _rows(cc, dewin_cc),
              _rows(cc, kaveri_cc))
    ok, second = _run_mirror(tool, cc, tenant, label=label, key_org=dewin,
                             slug_orgs=[kaveri], org_key=org_key)
    assert ok, second
    assert (_counts(cc, dewin_cc), _counts(cc, kaveri_cc), _rows(cc, dewin_cc),
            _rows(cc, kaveri_cc)) == before
    assert second[0].endswith("added=0 resolved=1 raised=0 deleted=0 skipped=0")
    assert second[1] == (f"AROH-CC-AI tenant={kaveri} console_org={kaveri_cc} placement=present "
                         "members=2 added=0 resolved=2 raised=0 deleted=0 skipped=0")


@pytest.mark.parametrize(("script", "tool"), [
    ("cc_key.sh", "scripts/aroh_console_ai_arm.py"),
    ("ops_report.sh", "scripts/signin_landing_report.py"),
])
def test_a_tool_that_reads_the_companies_of_a_person_has_the_flag_of_the_console(script, tool):
    """Task 7084. Without the flag the tool answers another thing than the Console."""
    sh = _read(GCP / script).replace("\\\n", " ")
    before = sh[:sh.index("python " + tool)]
    names = before[before.rindex("customer_console/.env\""):].split("\n", 1)[0]
    assert "CUSTOMER_CONSOLE_REMOVED_ROW_YIELDS" in names.split()


@r8
@pytest.mark.parametrize("flag", ["", "1"])
def test_the_proof_asks_with_the_company_of_the_member(engines, monkeypatch, flag):
    """Task 7084. The member left another company, and works in this one."""
    from customer_console import store
    from sqlalchemy import text

    monkeypatch.setenv(store.REMOVED_ROW_YIELDS_FLAG, flag)
    tool, (cc, _) = _tool(), engines
    _, dep = _box(cc)
    left, _ = _console_org_with_key(cc, deployment_id=dep)
    home, _ = _console_org_with_key(cc, deployment_id=dep)
    (who,) = _emails(1)
    with cc.begin() as c:
        person = store.ensure_identity(c, email=who)
        for org, status in ((left, "removed"), (home, "active")):
            c.execute(text(
                "INSERT INTO org_membership (organization_id, user_identity_id, status, joined_at)"
                " VALUES (CAST(:o AS uuid), CAST(:i AS uuid), :s, now())"),
                {"o": org, "i": person, "s": status})
        members = [tool.TenantMember(email=who, status="active", role="member")]
        proven = [tool.resolved_count(c, deployment_id=dep, org_id=o, members=members)
                  for o in (left, home)]
    assert proven == [0, 1 if flag else 0]


# ── Task 7300: the proof counts a member who has a second org ───────────────


def _member_row(cc, org: str, email: str, status: str, *, joined: bool = True) -> None:
    from customer_console import store
    from sqlalchemy import text

    with cc.begin() as c:
        c.execute(text(
            "INSERT INTO org_membership (organization_id, user_identity_id, role, status, joined_at)"
            " VALUES (CAST(:o AS uuid), CAST(:i AS uuid), 'member', :s,"
            " CASE WHEN :j THEN now() END)"),
            {"o": org, "i": store.ensure_identity(c, email=email), "s": status, "j": joined})


ALIASES = "GATEWAY_OPERATOR_ORG_ALIASES"


def _name(monkeypatch, cc, console_org: str, tenant_org: str) -> None:
    """The setting of the box that pairs the Console org with the tenant org."""
    from sqlalchemy import text

    with cc.begin() as c:
        slug = c.execute(text("SELECT slug FROM organization WHERE id = CAST(:o AS uuid)"),
                         {"o": console_org}).scalar()
    monkeypatch.setenv(ALIASES, f"{slug}={tenant_org}")


def _two_and_one(monkeypatch, cc, tenant, *, state: str = "active"):
    """A key org with two plain members and one more, who gets a second org."""
    label, dep = _box(cc)
    owner, member, third = _emails(3)
    home = _tenant_org(tenant, [(owner, "owner", "active"), (member, "member", "active"),
                                (third, "member", state)])
    home_cc, org_key = _console_org_with_key(cc, deployment_id=dep)
    other_cc, _ = _console_org_with_key(cc, deployment_id=dep)
    _name(monkeypatch, cc, home_cc, home)
    return label, dep, home, home_cc, org_key, other_cc, third


def _set_org_status(cc, org: str, status: str) -> None:
    from sqlalchemy import text

    with cc.begin() as c:
        c.execute(text("UPDATE organization SET status = :s WHERE id = CAST(:o AS uuid)"),
                  {"s": status, "o": org})


@r8
@pytest.mark.parametrize(("state", "other"), [
    ("active", "removed"), ("active", "suspended"), ("active", "active"),
    ("invited", "active"), ("invited", "invited"), ("invited", "removed"),
])
def test_mirror_counts_a_member_with_a_second_row_and_arms(engines, monkeypatch, state, other):
    from customer_console import store

    monkeypatch.setenv(store.REMOVED_ROW_YIELDS_FLAG, "")
    tool, (cc, tenant) = _tool(), engines
    label, _dep, home, _, org_key, other_cc, third = _two_and_one(monkeypatch, cc, tenant, state=state)
    _member_row(cc, other_cc, third, other, joined=other != "invited")
    ok, lines = _run_mirror(tool, cc, tenant, label=label, key_org=home, org_key=org_key)
    assert ok and lines[-1] == "armed", lines
    assert "members=3 " in lines[0] and " resolved=2 " in lines[0]
    assert lines[0].endswith(" skipped=1")
    assert "@" not in "\n".join(lines)
    assert _rows(cc, other_cc)[third] == f"member/{other}"  # the proof changes no other org


@r8
def test_mirror_counts_a_member_with_a_closed_second_company(engines, monkeypatch):
    tool, (cc, tenant) = _tool(), engines
    label, _dep, home, _, org_key, other_cc, third = _two_and_one(monkeypatch, cc, tenant)
    _member_row(cc, other_cc, third, "active")
    _set_org_status(cc, other_cc, "deleted")
    ok, lines = _run_mirror(tool, cc, tenant, label=label, key_org=home, org_key=org_key)
    assert ok and lines[0].endswith(" skipped=1"), lines


@r8
def test_mirror_needs_the_pair_to_count_a_member(engines, monkeypatch):
    """With no pair each member must resolve. With the pair, 1 of 2 is enough."""
    tool, (cc, tenant) = _tool(), engines
    label, dep = _box(cc)
    owner, second = _emails(2)
    home = _tenant_org(tenant, [(owner, "owner", "active"), (second, "member", "active")])
    home_cc, org_key = _console_org_with_key(cc, deployment_id=dep)
    other_cc, _ = _console_org_with_key(cc, deployment_id=dep)
    _member_row(cc, other_cc, second, "removed")
    monkeypatch.delenv(ALIASES, raising=False)
    ok, lines = _run_mirror(tool, cc, tenant, label=label, key_org=home, org_key=org_key)
    assert not ok and lines[-1].startswith("held: 1 of 2 members"), lines
    _name(monkeypatch, cc, home_cc, str(uuid.uuid4()))  # the pair names another tenant org
    ok, lines = _run_mirror(tool, cc, tenant, label=label, key_org=home, org_key=org_key)
    assert not ok and lines[-1].startswith("held: 1 of 2 members"), lines
    _name(monkeypatch, cc, home_cc, home)
    ok, lines = _run_mirror(tool, cc, tenant, label=label, key_org=home, org_key=org_key)
    assert ok and lines[0].endswith(" skipped=1"), lines


@r8
def test_mirror_holds_when_no_member_resolves(engines, monkeypatch):
    tool, (cc, tenant) = _tool(), engines
    label, dep = _box(cc)
    (only,) = _emails(1)
    home = _tenant_org(tenant, [(only, "owner", "active")])
    home_cc, org_key = _console_org_with_key(cc, deployment_id=dep)
    other_cc, _ = _console_org_with_key(cc, deployment_id=dep)
    _member_row(cc, other_cc, only, "active")
    _name(monkeypatch, cc, home_cc, home)
    ok, lines = _run_mirror(tool, cc, tenant, label=label, key_org=home, org_key=org_key)
    assert not ok and lines[-1].startswith("held: 1 of 1 members"), lines


@r8
@pytest.mark.parametrize("new", [1, 3])
def test_mirror_holds_when_the_key_names_another_company(engines, monkeypatch, new):
    """Two members have their own org. The others have no row yet, and resolve."""
    tool, (cc, tenant) = _tool(), engines
    label, dep = _box(cc)
    old, fresh = _emails(2), _emails(new)
    home = _tenant_org(tenant, [(old[0], "owner", "active"), (old[1], "member", "active"),
                                *((e, "member", "active") for e in fresh)])
    right_cc, _ = _console_org_with_key(cc, deployment_id=dep)
    _, wrong_key = _console_org_with_key(cc, deployment_id=dep)
    for email in old:
        _member_row(cc, right_cc, email, "active")
    _name(monkeypatch, cc, right_cc, home)
    for _again in range(2):  # the first run keeps its rows
        ok, lines = _run_mirror(tool, cc, tenant, label=label, key_org=home, org_key=wrong_key)
        assert f" resolved={new} " in lines[0] and lines[0].endswith(" skipped=2")
        assert not ok and lines[-1].startswith(f"held: 2 of {new + 2} members"), lines


def test_the_box_step_gives_the_tool_the_pair():
    assert re.search(r'export_names "\$1/\.env" [^\n]*\bGATEWAY_OPERATOR_ORG_ALIASES\b',
                     _read(GCP / "cc_key.sh"))


@r8
@pytest.mark.parametrize("status", ["suspended", "cancelled", "deleted"])
def test_mirror_holds_when_the_company_may_not_use_ai(engines, monkeypatch, status):
    tool, (cc, tenant) = _tool(), engines
    label, _dep, home, home_cc, org_key, other_cc, third = _two_and_one(monkeypatch, cc, tenant)
    _member_row(cc, other_cc, third, "removed")
    _set_org_status(cc, home_cc, status)
    ok, lines = _run_mirror(tool, cc, tenant, label=label, key_org=home, org_key=org_key)
    assert not ok and lines[-1].startswith("held: "), lines
    assert not lines[0].endswith(" skipped=1")


@r8
def test_the_router_still_refuses_a_counted_member(engines, monkeypatch):
    from customer_console import auth, store
    from fastapi import HTTPException

    monkeypatch.setenv(store.REMOVED_ROW_YIELDS_FLAG, "")
    tool, (cc, tenant) = _tool(), engines
    label, dep, home, _home_cc, org_key, other_cc, third = _two_and_one(monkeypatch, cc, tenant)
    _member_row(cc, other_cc, third, "removed")
    assert _run_mirror(tool, cc, tenant, label=label, key_org=home, org_key=org_key)[0]
    monkeypatch.setattr(auth, "get_engine", lambda: cc)
    monkeypatch.setattr(auth, "_proven_member", lambda member, proven, *, prefix: member)
    with pytest.raises(HTTPException) as refused:
        auth._caller_for_member(deployment_id=dep, prefix="p", x_cc_member=third,
                                x_cc_member_proven="1", x_cc_session_org=None)
    assert refused.value.status_code == 409


def test_the_box_step_reads_armed_beside_a_skipped_count():
    """The verdict is a line of its own. The count is on the line of the org."""
    line = _tool().OrgResult("t", "c", "present", 3, 0, 2, skipped=1).line()
    pattern = re.search(r"grep -a -E '(\^\(armed[^']+)'", _read(GCP / "cc_key.sh")).group(1)
    assert [x for x in (line, "armed") if re.match(pattern, x)] == ["armed"]
    assert line.startswith("AROH-CC-AI ") and line.endswith(" skipped=1")


@r8
@pytest.mark.parametrize("why", ["second_org", "status", "placement", "error"])
def test_a_slug_org_that_does_not_pass_never_holds_the_box(engines, monkeypatch, why):
    from customer_console import store

    tool, (cc, tenant) = _tool(), engines
    label, dep = _box(cc)
    owner, guest = _emails(2)
    home = _tenant_org(tenant, [(owner, "owner", "active")])
    demo = _tenant_org(tenant, [(guest, "owner", "active")])
    home_cc, org_key = _console_org_with_key(cc, deployment_id=dep)
    other_cc, _ = _console_org_with_key(cc, deployment_id=dep)
    with cc.begin() as c:
        slug = _tenant_slug(tenant, demo)
        demo_cc = store.ensure_organization(c, slug=slug, name=slug)
        store.place_organization(
            c, org_id=demo_cc, deployment_id=_box(cc)[1] if why == "placement" else dep)
    _member_row(cc, home_cc, guest, "active")  # an old guest row
    if why == "second_org":
        _member_row(cc, other_cc, guest, "active")
    if why == "error":
        def broken(*_a, **_k):
            raise RuntimeError("no text of this error may leave")
        monkeypatch.setattr(tool, "_mirror_slug_org", broken)
    if why == "status":
        _set_org_status(cc, demo_cc, "suspended")
    ok, lines = _run_mirror(tool, cc, tenant, label=label, key_org=home, slug_orgs=[demo],
                            org_key=org_key)
    assert ok and lines[-1] == "armed", lines
    named = [x for x in lines if x.startswith("AROH-CC-AI not-proven: ")]
    assert len(named) == 1 and "@" not in named[0] and "may leave" not in named[0]
    assert " deleted=1 " in lines[1]
    assert set(_rows(cc, home_cc)) == {owner}


@r8
def test_mirror_resolves_the_member_when_the_removed_row_yields(engines, monkeypatch):
    from customer_console import store

    monkeypatch.setenv(store.REMOVED_ROW_YIELDS_FLAG, "1")
    tool, (cc, tenant) = _tool(), engines
    label, _dep, home, _, org_key, other_cc, third = _two_and_one(monkeypatch, cc, tenant)
    _member_row(cc, other_cc, third, "removed")
    ok, lines = _run_mirror(tool, cc, tenant, label=label, key_org=home, org_key=org_key)
    assert ok and " resolved=3 " in lines[0] and lines[0].endswith(" skipped=0"), lines


@r8
@pytest.mark.parametrize("why", ["one_org", "delete"])
def test_mirror_holds_when_the_key_org_keeps_the_members_of_a_slug_org(engines, monkeypatch, why):
    from customer_console import store
    from customer_console.keys import mint_key
    from sqlalchemy import text

    tool, (cc, tenant) = _tool(), engines
    label, dep = _box(cc)
    owner, guest = _emails(2)
    home = _tenant_org(tenant, [(owner, "owner", "active")])
    demo = _tenant_org(tenant, [(guest, "owner", "active")])
    _, org_key = _console_org_with_key(cc, deployment_id=dep)
    if why == "one_org":
        minted, slug = mint_key(), _tenant_slug(tenant, demo)
        with cc.begin() as c:
            demo_cc = store.ensure_organization(c, slug=slug, name=slug)
            c.execute(text(
                "INSERT INTO llm_api_key (organization_id, prefix, key_hash, label) "
                "VALUES (CAST(:o AS uuid), :p, :h, 'test')"),
                {"o": demo_cc, "p": minted.prefix, "h": minted.key_hash})
        org_key = minted.token
    else:
        def broken(*_a, **_k):
            raise RuntimeError("no text of this error may leave")
        monkeypatch.setattr(tool, "drop_slug_rows", broken)
    ok, lines = _run_mirror(tool, cc, tenant, label=label, key_org=home, slug_orgs=[demo],
                            org_key=org_key)
    assert not ok and lines[-1].startswith("held: "), lines
    assert "may leave" not in "\n".join(lines)


@r8
def test_an_error_in_the_key_org_holds_with_one_verdict_line(engines, monkeypatch):
    def broken(*_a, **_k):
        raise RuntimeError("no text of this error may leave")

    tool, (cc, tenant) = _tool(), engines
    label, dep = _box(cc)
    (owner,) = _emails(1)
    home = _tenant_org(tenant, [(owner, "owner", "active")])
    _, org_key = _console_org_with_key(cc, deployment_id=dep)
    monkeypatch.setattr(tool, "add_memberships", broken)
    ok, lines = _run_mirror(tool, cc, tenant, label=label, key_org=home, org_key=org_key)
    assert not ok and lines[-1] == f"held: the job of {home} failed: RuntimeError"


# ── The real cc_key.sh with the real tool and a real database (task 7300) ───

#: Only the parts of the VM are fakes: the metadata, the user and the folders.
_BOX_LIB = """
GCP_DIR="$BOX/gcp"; AROH_ETC="$BOX/etc"; AROH_RUN="$BOX/run"; APP="$BOX/app"
require_aroh_vm() { :; }
note() { printf '    %s\\n' "$*"; }
fail() { printf '!! %s\\n' "$*" >&2; exit 1; }
val() { printf 'https://api.box.test'; }
deployment_label() { printf '%s' "$LABEL"; }
as_acb() { "$@"; }
md_key() {
  case "$1" in
    */aroh-cc-deployment-key) printf 'on' ;;
    */aroh-cc-key-org) printf '%s' "$KEY_ORG" ;;
  esac
}
"""
_BOX_UV = "/home/acb/.local/bin/uv run python"


class _RealBox:
    """A folder that looks like the VM to ``cc_key.sh``, with a live box key."""

    def __init__(self, tmp: Path, cc, *, label: str, dep: str, key_org: str, org_key: str,
                 aliases: str) -> None:
        from tests.unit._customer_console_ladder import mint_deployment_key

        self.dir, self.cc, self.label, self.key_org = tmp, cc, label, key_org
        self.org_key = org_key
        script = _read(GCP / "cc_key.sh")
        assert script.count(_BOX_UV) >= 2
        self.caps = re.search(r'^CC_KEY_BASE_CAPS="([a-z_,]+)"$', script, re.M).group(1).split(",")
        console = tmp / "app" / "apps" / "services" / "customer_console"
        for d in (tmp / "gcp", tmp / "etc", tmp / "run", console):
            d.mkdir(parents=True)
        (tmp / "app" / "scripts").symlink_to(ROOT / "scripts")
        (tmp / "gcp" / "cc_key.sh").write_text(
            script.replace(_BOX_UV, f'"{sys.executable}"'), encoding="utf-8")
        (tmp / "gcp" / "lib.sh").write_text(_BOX_LIB, encoding="utf-8")
        shutil.copy(GCP / "envfile.sh", tmp / "gcp" / "envfile.sh")
        (tmp / "etc" / "stack.conf").write_text("", encoding="utf-8")
        (console / ".env").write_text(f"CUSTOMER_CONSOLE_DATABASE_URL={_CC_URL}\n",
                                      encoding="utf-8")
        url = _APP["engine"].url
        (tmp / "app" / ".env").write_text(
            f"PGHOST={url.host}\nPGPORT={url.port}\nPGUSER={url.username}\n"
            f"PGPASSWORD={url.password}\nPOSTGRES_DB={url.database}\nPGSSLMODE=disable\n"
            f"{ALIASES}={aliases}\n",
            encoding="utf-8")
        with cc.begin() as c:
            self.token = mint_deployment_key(c, deployment_id=dep, capabilities=self.caps)
        (tmp / "etc" / "cc-deployment-key").write_text(self.token, encoding="utf-8")

    def run(self, *args: str) -> str:
        (self.dir / "run" / "cc-org-key").write_text(self.org_key, encoding="utf-8")
        env = {k: v for k, v in os.environ.items() if not k.startswith("PG") and k != ALIASES}
        env |= {"BOX": str(self.dir), "LABEL": self.label, "KEY_ORG": self.key_org}
        r = subprocess.run(["bash", str(self.dir / "gcp" / "cc_key.sh"), *args], env=env,
                           capture_output=True, text=True, encoding="utf-8", timeout=120)
        assert r.returncode == 0, r.stderr
        for secret in (self.token, self.org_key, "@"):
            assert secret not in r.stdout + r.stderr
        return r.stdout

    def armed(self) -> bool:
        return (self.dir / "run" / "cc-ai-arm").exists()

    def key_is_the_first_one_and_live(self) -> bool:
        with self.cc.begin() as c:
            live = _tool().check_key(c, token=self.token, deployment_label=self.label,
                                     capabilities=self.caps)
        now = (self.dir / "etc" / "cc-deployment-key").read_text(encoding="utf-8")
        return live and now == self.token


def _real_box(tmp_path: Path, engines, *, plain: int, second: int, pair: bool) -> _RealBox:
    """A key org with *plain* members, and *second* members with a second org."""
    from sqlalchemy import text

    cc, tenant = engines
    label, dep = _box(cc)
    people = _emails(plain + second)
    home = _tenant_org(tenant, [(e, "owner" if i == 0 else "member", "active")
                                for i, e in enumerate(people)])
    home_cc, org_key = _console_org_with_key(cc, deployment_id=dep)
    other_cc, _ = _console_org_with_key(cc, deployment_id=dep)
    for email in people[plain:]:
        _member_row(cc, other_cc, email, "removed")
    with cc.begin() as c:
        slug = c.execute(text("SELECT slug FROM organization WHERE id = CAST(:o AS uuid)"),
                         {"o": home_cc}).scalar()
    return _RealBox(tmp_path, cc, label=label, dep=dep, key_org=home, org_key=org_key,
                    aliases=f"{slug}={home}" if pair else "")


@r8
@needs_bash
@pytest.mark.parametrize(("plain", "second", "pair", "state", "line"), [
    (2, 0, True, "armed", " resolved=2 "),
    (2, 1, True, "armed", " skipped=1"),
    (0, 1, True, "held", "held: 1 of 1 members"),
    (2, 1, False, "held", "held: 1 of 3 members"),
], ids=["plain", "second_org", "nobody_clear", "no_pair"])
def test_the_real_box_step_keeps_its_key(tmp_path, engines, plain, second, pair, state, line):
    box = _real_box(tmp_path, engines, plain=plain, second=second, pair=pair)
    for _release in range(2):
        out = box.run()
        assert f"deployment={box.label} state={state} minted=0" in out, out
        assert line in out, out
        assert box.armed() == (state == "armed")
        box.run("retire")
        assert box.key_is_the_first_one_and_live()
