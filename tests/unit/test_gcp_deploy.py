"""AROH-2 (task 4239): the deploy files of the Aroh test stack on Google Cloud.

``deploy/gcp/`` stands up the VM ``aroh-app-test``: the gateway, the app and
the operator console on Cloud SQL. These fences hold the rules of the Aroh
epic (task 4236) and the parity with ``deploy/hostinger/``:

1. Metorite's own deploy never reads ``deploy/gcp/``.
2. The env templates hold every name of ``root_env_names.txt`` and of
   ``customer_console.env.example``, every outbound switch of the staging box
   set OFF, and no secret value.
3. Each placeholder names a secret that ``infra.sh secrets`` makes, or a value
   that ``render_env.sh`` computes.
4. The Caddy api host strips the same identity headers as production.
5. Each resource is ``aroh-*`` with ``app=aroh`` in ``asia-south1``, the web
   rule opens 80 and 443 only, and no script gives a role or makes a key.
6. The units: the Hostinger files unchanged, GCP drop-ins after them, Redis
   only, and the metadata guard before the gateway.
7. ``infra.sh plan`` calls no ``gcloud``, and a non-aroh name stops it.
"""

from __future__ import annotations

import os
import re
import shutil
import stat
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
GCP = ROOT / "deploy" / "gcp"
HOSTINGER = ROOT / "deploy" / "hostinger"
ENV = GCP / "env"
TEMPLATES = sorted(ENV.glob("*.template"))
PLACEHOLDER = re.compile(r"\{\{(secret\??|var):([A-Za-z0-9_-]+)\}\}")
NAME_LINE = re.compile(r"^\s*#?\s*([A-Z_][A-Z0-9_]*)=(.*)$")


# A test that imports a script of deploy/gcp leaves a compiled copy beside it.
def _gcp_files() -> list[Path]:
    return sorted(p for p in GCP.rglob("*") if "__pycache__" not in p.parts)


def _read(p: Path) -> str:
    return p.read_text(encoding="utf-8")


def _names(text: str, *, commented: bool) -> dict[str, str]:
    out: dict[str, str] = {}
    for line in text.splitlines():
        if not commented and line.lstrip().startswith("#"):
            continue
        m = NAME_LINE.match(line)
        if m:
            out[m.group(1)] = m.group(2)
    return out


def _all_template_names() -> dict[str, str]:
    out: dict[str, str] = {}
    for t in TEMPLATES:
        out.update(_names(_read(t), commented=True))
    return out


# ── 1. Metorite's deploy never reads deploy/gcp/ ─────────────────────────────


def test_metorite_deploy_never_reads_deploy_gcp():
    readers = [
        *sorted((ROOT / ".github" / "workflows").glob("*.yml")),
        ROOT / "scripts" / "vps_apply.sh",
        ROOT / "scripts" / "vps_pull.sh",
        *sorted(p for p in HOSTINGER.rglob("*") if p.is_file()),
    ]
    hits = [str(p.relative_to(ROOT)) for p in readers if p.exists() and "deploy/gcp" in _read(p)]
    assert not hits, f"a Metorite deploy file names deploy/gcp/: {hits}"


# ── 2. The env templates ─────────────────────────────────────────────────────


def test_templates_exist():
    assert {t.name for t in TEMPLATES} == {
        "app.env.template",
        "customer_console.env.template",
        "workbench.env.local.template",
        "operator_console.env.local.template",
        "agent_edge.env.template",
    }


def test_every_root_env_name_is_in_a_template():
    wanted = [
        ln.strip()
        for ln in _read(HOSTINGER / "root_env_names.txt").splitlines()
        if ln.strip() and not ln.lstrip().startswith("#")
    ]
    have = _all_template_names()
    missing = [n for n in wanted if n not in have]
    assert not missing, f"root_env_names.txt names missing from deploy/gcp/env: {missing}"


def test_every_console_example_name_is_in_the_console_template():
    wanted = _names(_read(HOSTINGER / "customer_console.env.example"), commented=True)
    have = _names(_read(ENV / "customer_console.env.template"), commented=True)
    missing = sorted(set(wanted) - set(have))
    assert not missing, f"customer_console.env.example names missing: {missing}"


def _staging_off_lists() -> list[dict[str, str]]:
    text = _read(HOSTINGER / "bootstrap_staging.sh")
    blocks = re.findall(r"for off in (.*?); do", text, flags=re.S)
    assert len(blocks) == 2, "bootstrap_staging.sh has two OFF lists (app and workbench)"
    out = []
    for b in blocks:
        pairs = re.findall(r"([A-Z_]+)=(\S+)", b.replace("\\\n", " "))
        out.append(dict(pairs))
    return out


def test_every_staging_off_switch_is_off_here():
    app_off, wb_off = _staging_off_lists()
    app = _names(_read(ENV / "app.env.template"), commented=False)
    wb = _names(_read(ENV / "workbench.env.local.template"), commented=False)
    # A switch that names a render var is OFF when the var is OFF by default
    # (AROH-8, task 5001: EMAIL_OTP_ENABLED from the metadata key
    # aroh-email-otp). Only the vars in RENDER_OFF_BY_DEFAULT may stand in.
    # Task 5935 adds EMAIL_SYNC_ENABLED of the app file, from the metadata
    # key aroh-gmail-connect-members.
    app = {k: RENDER_OFF_BY_DEFAULT.get(v, v) for k, v in app.items()}
    wb = {k: RENDER_OFF_BY_DEFAULT.get(v, v) for k, v in wb.items()}
    bad = [f"{k}={app.get(k)}" for k, v in app_off.items() if app.get(k) != v]
    bad += [f"{k}={wb.get(k)}" for k, v in wb_off.items() if wb.get(k) != v]
    assert not bad, f"an outbound switch is not OFF as on staging: {bad}"


# A render var that stands in for an OFF switch, and the OFF value that the
# render writes when the metadata does not name it.
RENDER_OFF_BY_DEFAULT = {
    "{{var:EMAIL_OTP_ENABLED}}": "false",
    "{{var:EMAIL_SYNC_ENABLED}}": "false",
    # Task 6336: the metadata key aroh-self-signup. A missing key is off.
    "{{var:SELF_SERVE_SIGNUP}}": "false",
}


def test_email_sign_in_is_off_unless_the_metadata_says_on():
    """AROH-8 (task 5001). The render writes EMAIL_OTP_ENABLED=true only for
    aroh-email-otp=on. A missing key is OFF, and any other value stops it."""
    render = _read(GCP / "render_env.sh")
    assert 'email_otp="$(md_key instance/attributes/aroh-email-otp)" || exit 1' in render
    assert 'case "${email_otp:-off}" in on) email_otp=true ;; off) email_otp=false ;; *) fail' in render
    assert '[EMAIL_OTP_ENABLED]="$email_otp"' in render
    assert '[EMAIL_OTP_FROM]="no-reply@$base"' in render


def test_microsoft_verified_domain_is_off_unless_the_metadata_says_on():
    """Task 6349 (nOAuth). The render writes the Entra check as true only for
    aroh-microsoft-verified-domain=on. A missing key is OFF, and any other
    value stops it. Production does not set it: the Entra app must emit the
    optional claim xms_edov first (README.md §5d)."""
    render = _read(GCP / "render_env.sh")
    assert 'ms_verified="$(md_key instance/attributes/aroh-microsoft-verified-domain)" || exit 1' in render
    assert ('case "${ms_verified:-off}" in on) ms_verified=true ;; off) ms_verified=false ;; *) fail'
            in render)
    assert '[MICROSOFT_VERIFIED_DOMAIN]="$ms_verified"' in render
    wb = _names(_read(ENV / "workbench.env.local.template"), commented=False)
    assert wb["AUTH_MICROSOFT_REQUIRE_VERIFIED_DOMAIN"] == "{{var:MICROSOFT_VERIFIED_DOMAIN}}"
    infra = _read(GCP / "infra.sh")
    assert 'm="$m,aroh-microsoft-verified-domain=${AROH_MICROSOFT_VERIFIED_DOMAIN:-off}"' in infra
    for conf in ("gcp.conf", "gcp.prod.conf"):
        active = [ln for ln in _read(GCP / conf).splitlines() if ln.startswith("AROH_MICROSOFT_VERIFIED_DOMAIN=")]
        assert active == [], (conf, active)


def test_microsoft_and_email_sign_in_read_optional_secrets():
    """AROH-8 (task 5001). A missing secret leaves its value blank, so the
    deploy and the sign-in page do not break. auth.ts then shows no button."""
    wb = _names(_read(ENV / "workbench.env.local.template"), commented=False)
    assert wb["AUTH_MICROSOFT_ENTRA_ID_ID"] == "{{secret?:auth-microsoft-id}}"
    assert wb["AUTH_MICROSOFT_ENTRA_ID_SECRET"] == "{{secret?:auth-microsoft-secret}}"
    assert wb["AUTH_MICROSOFT_ENTRA_ID_TENANT"] == "organizations"
    assert wb["RESEND_API_KEY"] == "{{secret?:resend-api-key}}"
    assert wb["EMAIL_OTP_FROM"] == "{{var:EMAIL_OTP_FROM}}"
    infra = _read(GCP / "infra.sh")
    for sid in ("auth-microsoft-id", "auth-microsoft-secret", "resend-api-key"):
        assert f'"{sid}:operator"' in infra, f"{sid} must be an operator secret, never generated"


SECRETISH = re.compile(r"(TOKEN|SECRET|PASSWORD|_KEY$|MASTER_KEY|ANON_KEY|_PW$)")


def test_no_secret_value_in_a_template():
    bad = []
    for t in TEMPLATES:
        for name, value in _names(_read(t), commented=True).items():
            rest = PLACEHOLDER.sub("", value).strip()
            if SECRETISH.search(name) and rest:
                bad.append(f"{t.name}: {name}")
            # A placeholder holds a colon, so swap each one for a plain token first.
            m = re.search(r"://[^:/@]+:([^@]*)@", PLACEHOLDER.sub("PH", value))
            if m and m.group(1) != "PH":
                bad.append(f"{t.name}: {name} has a literal password in its URL")
    assert not bad, f"a template holds a secret value: {bad}"


def test_app_database_url_is_the_app_role_and_not_the_owner():
    app = _names(_read(ENV / "app.env.template"), commented=False)
    assert app["DATABASE_URL"].startswith("postgresql+psycopg://{{var:SQL_APP_ROLE}}:")
    assert app["PGUSER"] == "{{var:SQL_OWNER}}"
    # asyncpg refuses an sslrootcert= URL parameter (acb_common.db).
    assert "sslrootcert" not in app["DATABASE_URL"]
    assert app["PGSSLROOTCERT"] == "/etc/aroh/sql-server-ca.pem"
    assert app["ACB_ENV"] != "dev", "dev serves Swagger and skips the secret checks"


# ── 3. Each placeholder resolves ─────────────────────────────────────────────


def _infra_secret_ids() -> set[str]:
    block = re.search(r"SECRETS=\((.*?)\n\)", _read(GCP / "infra.sh"), flags=re.S)
    assert block
    return set(re.findall(r'"([a-z0-9-]+):(?:gen|sqlca|operator)"', block.group(1)))


def _render_vars() -> set[str]:
    block = re.search(r"declare -A var=\((.*?)\n\)", _read(GCP / "render_env.sh"), flags=re.S)
    assert block
    return set(re.findall(r"\[([A-Z_]+)\]=", block.group(1)))


def test_every_placeholder_resolves():
    secrets, vars_ = _infra_secret_ids(), _render_vars()
    bad = []
    for t in TEMPLATES:
        body = "\n".join(ln for ln in _read(t).splitlines() if not ln.lstrip().startswith("#"))
        for kind, arg in PLACEHOLDER.findall(body):
            if kind.startswith("secret") and arg not in secrets:
                bad.append(f"{t.name}: {{{{{kind}:{arg}}}}} is not in infra.sh SECRETS")
            if kind == "var" and arg not in vars_:
                bad.append(f"{t.name}: {{{{var:{arg}}}}} is not in render_env.sh")
    assert not bad, bad
    assert "sql-server-ca" in secrets


def test_render_writes_each_env_file_as_acb_in_place():
    text = _read(GCP / "render_env.sh")
    # acb writes it: a symlink in acb's tree then reaches only acb's own files.
    assert "as_acb sh -c 'umask 077; cat > \"$1\" && chmod 0600 \"$1\"' sh \"$target\" < \"$out\"" in text
    assert not re.search(r'\bmv\b[^\n]*"\$target"', text), "a rename onto an env file breaks the gateway sandbox"
    assert 'chown acb:acb "$target"' not in text


def test_no_bearer_token_on_a_command_line():
    for p in sorted(GCP.glob("*.sh")):
        assert not re.search(r'-H "Authorization', _read(p)), p.name
    assert "curl -sS -K -" in _read(GCP / "render_env.sh")


def test_render_reads_secrets_as_root_only():
    text = _read(GCP / "render_env.sh")
    assert "require_aroh_vm" in text
    assert "secretmanager.googleapis.com" in text
    # No value goes to a log.
    assert not re.search(r"(echo|printf|note|say)[^\n]*\$\{?cache\[", text)


# ── 4. Caddy ─────────────────────────────────────────────────────────────────


def _stripped_headers(text: str) -> set[str]:
    return set(re.findall(r"header_up\s+-(X-[A-Za-z-]+)", text))


def test_caddy_api_host_strips_the_production_identity_headers():
    prod = _stripped_headers(_read(HOSTINGER / "caddy" / "Caddyfile"))
    gcp = _read(GCP / "caddy" / "Caddyfile.template")
    assert prod, "the production Caddyfile strips identity headers"
    assert _stripped_headers(gcp) == prod
    assert "@internal path /internal/*" in gcp and "respond @internal 404" in gcp
    for host in ("api.{{BASE}}", "app.{{BASE}}", "operator.{{BASE}}"):
        assert host in gcp
    assert "metorite.com" not in gcp
    assert re.search(r"^\s*email\s", gcp, flags=re.M) is None, "no ACME email: it would mail a person"


# ── 5. The resources and the epic's fences ───────────────────────────────────


def _gcp_env() -> dict[str, str]:
    return _names(_read(GCP / "gcp.conf"), commented=False)


def test_every_resource_is_aroh_in_asia_south1():
    env = _gcp_env()
    for key in ("AROH_SUBNET", "AROH_VM", "AROH_FW_WEB", "AROH_FW_IAP_SSH", "AROH_SQL_INSTANCE",
                "AROH_NETWORK", "AROH_SECRET_PREFIX"):
        assert env[key].startswith("aroh-"), key
    assert env["AROH_VM_SA_NAME"].startswith("sa-aroh-")
    assert "app=aroh" in env["AROH_LABELS"].split(",")
    assert env["AROH_REGION"] == "asia-south1"
    assert env["AROH_ZONE"].startswith("asia-south1-")
    assert env["AROH_NETWORK"] == "aroh-vpc"
    # docs/gcp_aroh.md §3: the test box has its own range. aroh-prod is for
    # production only (AROH-7, task 4257).
    assert env["AROH_SUBNET"] == "aroh-test" and env["AROH_SUBNET_RANGE"] == "10.40.48.0/20"
    assert "`10.40.48.0/20` | `aroh-test`" in _read(ROOT / "docs" / "gcp_aroh.md")


def test_the_psc_endpoint_must_target_this_instance():
    text = _read(GCP / "infra.sh")
    assert "pscServiceAttachmentLink" in text
    assert '"${target#*projects/}" != "${att#*projects/}"' in text
    # The range is a setting: 10.41. on test, 10.44. on production (AROH-7).
    assert 'case "$ip" in "$AROH_SQL_ADDRESS_PREFIX"*) printf' in text
    assert 'AROH_SQL_ADDRESS_PREFIX="${AROH_SQL_ADDRESS_PREFIX:-10.41.}"' in text


def test_dbuser_keeps_the_password_off_the_command_line():
    text = _read(GCP / "infra.sh")
    body = text[text.index("dbuser() {"):text.index("status() {")]
    assert "--password" not in body
    assert 'curl -sS -K "$tmp/curl.cfg"' in body and '--data @"$tmp/user.json"' in body
    assert "umask 077" in body


def test_the_web_rule_opens_80_and_443_only():
    text = _read(GCP / "infra.sh")
    # Join each command across its "\\" line breaks, then check every
    # firewall-rules create that is not a DENY: it must name --action=ALLOW
    # and open 80 and 443, or IAP 22, and nothing more.
    joined = re.sub(r"\\\n\s*", " ", text)
    creates = [ln for ln in joined.splitlines() if "firewall-rules create" in ln]
    assert len(creates) >= 3
    allows = []
    for c in creates:
        assert "--allow=" not in c, c
        if "--action=DENY" in c:
            continue
        assert "--action=ALLOW" in c, c
        allows += re.findall(r"--rules=(\S+)", c)
    assert "tcp:80,tcp:443" in allows
    assert set(allows) <= {"tcp:80,tcp:443", "tcp:22"}, "an ALLOW rule opens more than 80, 443 and IAP 22"
    # SSH only from the IAP range, and only on request.
    assert re.search(r"--rules=tcp:22 --source-ranges=\"\$AROH_IAP_RANGE\"", text)
    assert _gcp_env()["AROH_IAP_RANGE"] == "35.235.240.0/20"


FORBIDDEN = [
    r"add-iam-policy-binding",
    r"set-iam-policy",
    r"service-accounts keys create",
    r"\bkeys create\b",
    r"gcloud sql instances (create|patch|delete)",
    r"gcloud dns",
    r"\bssh\b.*187\.127\.172\.200",
    r"supabase\.co",
]


@pytest.mark.parametrize("path", [p for p in _gcp_files() if p.is_file() and p.suffix != ".md"], ids=lambda p: p.name)
def test_no_script_gives_a_role_or_touches_production(path: Path):
    text = _read(path)
    for pat in FORBIDDEN:
        assert not re.search(pat, text), f"{path.name} matches {pat}"


def test_startup_and_lib_refuse_a_machine_that_is_not_an_aroh_vm():
    for f in ("startup.sh", "lib.sh"):
        assert 'case "$name" in aroh-*)' in _read(GCP / f), f


def test_the_vm_holds_no_sudo_for_acb():
    boot = _read(GCP / "bootstrap.sh")
    assert "rm -f /etc/sudoers.d/acb /etc/sudoers.d/acb-aroh" in boot
    assert "sudo|admin|wheel|docker|lxd|google-sudoers) fail" in boot
    for p in _gcp_files():
        if p.is_file():
            t = _read(p)
            assert "NOPASSWD" not in t, p.name
            assert not re.search(r"(usermod|gpasswd|adduser)\b[^\n]*\b(sudo|docker|admin|wheel|lxd)\b", t), p.name


def test_root_runs_code_from_the_root_clone_only():
    lib = _read(GCP / "lib.sh")
    assert "SRC=/usr/local/lib/aroh/src" in lib
    assert 'GCP_DIR="$SRC/deploy/gcp"' in lib and 'HOSTINGER_DIR="$SRC/deploy/hostinger"' in lib
    assert "run the root scripts from $SRC" in lib
    start = _read(GCP / "startup.sh")
    for f in ("bootstrap.sh", "render_env.sh", "deploy.sh"):
        assert f'bash "$src/deploy/gcp/{f}"' in start
        assert f'bash "$app/deploy/gcp/{f}"' not in start
    assert 'git -C "$SRC" archive "$sha"' in _read(GCP / "deploy.sh")


def test_the_app_role_statement_works_for_a_non_superuser_owner():
    db = _read(GCP / "db_init.sh")
    alter = [ln for ln in db.splitlines() if ln.startswith("ALTER ROLE")]
    assert len(alter) == 1
    # Only a superuser may name these, and the Cloud SQL owner is not one.
    # REPLICATION too: PG 16 refuses that clause from an owner without it.
    for attr in ("SUPERUSER", "BYPASSRLS", "REPLICATION"):
        assert attr not in alter[0], attr
    assert ":'app_pw_scram'" in alter[0], "a SCRAM verifier, so no plain password reaches the server log"
    assert "SELECT rolsuper OR rolbypassrls OR rolreplication FROM pg_roles" in db


def test_the_console_dsn_reaches_psql_without_its_password():
    db = _read(GCP / "db_init.sh")
    assert "s#^([^:]+://[^:@/]+):[^@]*@#\\1@#" in db
    assert 'fail "the Console DSN still holds the password"' in db


def test_the_workbench_counts_as_up_on_its_fail_closed_503():
    deploy = _read(GCP / "deploy.sh")
    assert "wait_up acb-workbench http://127.0.0.1:3001/ 90" in deploy
    assert "wait_ready acb-workbench" not in deploy, "curl -f fails on the 503 of an app with no sign-in provider"


def test_the_boot_disk_gets_the_labels():
    text = _read(GCP / "infra.sh")
    assert 'gcloud compute disks add-labels "$AROH_VM"' in text and '--labels="$AROH_LABELS"' in text


def test_the_seed_check_fails_closed():
    deploy = _read(GCP / "deploy.sh")
    assert 'count="$(seeded_count)" || fail' in deploy
    assert "[[ \"$count\" =~ ^[0-9]+$ ]] || fail" in deploy


def test_the_seed_check_names_the_seed_slug_and_project():
    seed = _read(ROOT / "scripts" / "demo_seed" / "seed_demo.py")
    slug = re.search(r'^ORG2_SLUG = "([^"]+)"', seed, flags=re.M)
    project = re.search(r'^ORG2_PROJECT = "([^"]+)"', seed, flags=re.M)
    assert slug and project
    deploy = _read(GCP / "deploy.sh")
    # A changed slug would make the count 0 at each boot, and the seed would run again.
    assert f"WHERE slug = '{slug.group(1)}'" in deploy
    assert f"WHERE name = '{project.group(1)}'" in deploy


def test_the_workbench_wait_refuses_a_server_error():
    deploy = _read(GCP / "deploy.sh")
    assert "[234][0-9][0-9]|503)" in deploy


def test_the_seed_check_binds_the_tenant():
    deploy = _read(GCP / "deploy.sh")
    assert "SELECT set_config('app.tenant_id', id::text, false) FROM organization WHERE slug = 'northwind-demo';" in deploy
    assert "env -i" not in deploy, "env -i puts each value on a command line"


# ── 6. The units ─────────────────────────────────────────────────────────────


def test_bootstrap_installs_the_hostinger_units_unchanged():
    boot = _read(GCP / "bootstrap.sh")
    assert 'install -m 0644 "$HOSTINGER_DIR/$u" "/etc/systemd/system/$u"' in boot
    units = re.search(r"UNITS=\(([^)]*)\)", boot)
    assert units
    for u in units.group(1).split():
        assert (HOSTINGER / u).is_file(), u


def test_each_gcp_dropin_sorts_after_the_hostinger_ones():
    dropins = sorted((GCP / "units").glob("*.service.d/*.conf"))
    assert dropins
    for d in dropins:
        assert d.name.startswith("60-aroh-"), d.name
        assert (HOSTINGER / d.parent.name.removesuffix(".d")).is_file(), d.parent.name


def test_compose_starts_redis_only_and_keeps_the_bh6_shape():
    text = _read(GCP / "units" / "acb.service.d" / "60-aroh-redis-only.conf")
    starts = [ln for ln in text.splitlines() if ln.startswith("ExecStart=") and ln != "ExecStart="]
    assert len(starts) == 1
    line = starts[0]
    assert line.endswith(" up -d --remove-orphans redis")
    assert "--profile core" in line and "/usr/bin/env -i " in line
    assert "--env-file /etc/acb/root.env" in line and "-p acb" in line
    assert "EnvironmentFile" not in text


def test_the_metadata_guard_runs_before_the_gateway():
    text = _read(GCP / "units" / "aroh-metadata-guard.service")
    assert "-d 169.254.169.254/32 -m owner --uid-owner acb -j REJECT" in text
    assert "RequiredBy=acb-gateway.service" in text
    assert re.search(r"^Before=.*acb-gateway\.service", text, flags=re.M)


def test_the_seed_keeps_its_local_only_guard():
    seed = _read(ROOT / "scripts" / "demo_seed" / "seed_demo.py")
    assert 'if host not in ("127.0.0.1", "localhost") and not container:' in seed
    # The dev container's host name passes only inside the dev container (task 5638).
    assert 'os.environ.get("DEV_UP_IN_CONTAINER") == "1" and host == "host.docker.internal"' in seed
    deploy = _read(GCP / "deploy.sh")
    assert "socat \"TCP-LISTEN:$fwd_port,bind=127.0.0.1" in deploy
    assert 'kill "$fwd_pid"' in deploy


# ── 7. infra.sh behaves ──────────────────────────────────────────────────────


def _fake_gcloud(tmp_path: Path) -> Path:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    g = bin_dir / "gcloud"
    g.write_text("#!/bin/sh\necho CALLED >> \"$(dirname \"$0\")/calls\"\nexit 1\n", encoding="utf-8")
    g.chmod(g.stat().st_mode | stat.S_IEXEC)
    return bin_dir


@pytest.mark.skipif(shutil.which("bash") is None, reason="needs bash")
def test_plan_calls_no_gcloud(tmp_path: Path):
    bin_dir = _fake_gcloud(tmp_path)
    env = {**os.environ, "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}"}
    r = subprocess.run(["bash", str(GCP / "infra.sh"), "plan"], capture_output=True, text=True,
                       encoding="utf-8", env=env, timeout=60)
    assert r.returncode == 0, r.stderr
    assert not (bin_dir / "calls").exists(), "plan ran gcloud"
    assert "instances create aroh-app-test" in r.stdout
    out = r.stdout.replace("\\,", ",")  # printf %q escapes a comma
    assert "--labels=app=aroh,env=test" in out
    assert "--rules=tcp:80,tcp:443" in out
    assert "tcp:22" not in r.stdout, "SSH is off unless --with-iap-ssh"


@pytest.mark.skipif(shutil.which("bash") is None, reason="needs bash")
def test_a_name_that_is_not_aroh_stops_infra(tmp_path: Path):
    shutil.copy(GCP / "infra.sh", tmp_path / "infra.sh")
    env_text = _read(GCP / "gcp.conf").replace("AROH_VM=aroh-app-test", "AROH_VM=metorite-app")
    (tmp_path / "gcp.conf").write_text(env_text, encoding="utf-8")
    bin_dir = _fake_gcloud(tmp_path)
    env = {**os.environ, "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}"}
    r = subprocess.run(["bash", str(tmp_path / "infra.sh"), "plan"], capture_output=True, text=True,
                       encoding="utf-8", env=env, timeout=60)
    assert r.returncode != 0
    assert "does not start with aroh-" in r.stderr


@pytest.mark.skipif(shutil.which("shellcheck") is None, reason="needs shellcheck")
def test_shellcheck_is_clean():
    scripts = sorted(str(p) for p in GCP.glob("*.sh"))
    r = subprocess.run(["shellcheck", "-x", *scripts], capture_output=True, text=True,
                       encoding="utf-8", cwd=ROOT, timeout=120)
    assert r.returncode == 0, r.stdout + r.stderr


# ── infra.sh against a stub gcloud and curl (AROH-2b) ─────────────────────────
# No test here reaches Google: the stubs come first on PATH, and the gcloud
# config and the default credentials point at an empty directory.

_GCLOUD_STUB = r"""#!/bin/bash
a="$*"
case "$a" in
  "config get-value account"*) echo stub@example.com ;;
  "sql instances list"*) exit 0 ;;
  *"ipAddresses.filter(type=PRIVATE)"*) printf '%s\n' "${FAKE_PRIVATE:-}" ;;
  *"pscServiceAttachmentLink"*) printf '%s\n' "${FAKE_ATT:-}" ;;
  *"ipv4Enabled"*) echo False ;;
  "compute forwarding-rules describe"*) [ -n "${FAKE_FR:-}" ] || exit 1; printf '%b\n' "$FAKE_FR" ;;
  "compute instances describe"*) exit 0 ;;
  "secrets versions access"*) printf 'deadbeefpw' ;;
  "auth print-access-token"*) echo tok123 ;;
  "sql users list"*) printf '%b' "${FAKE_USERS:-}" ;;
  "sql operations wait"*) exit "${FAKE_WAIT_RC:-0}" ;;
  *"value(status)"*) echo "${FAKE_OP_STATUS:-DONE}" ;;
  *"error.errors[0].code"*) echo "${FAKE_OP_ERR:-}" ;;
  *) exit 0 ;;
esac
"""

_CURL_STUB = r"""#!/bin/bash
out=""
while [ $# -gt 0 ]; do [ "$1" = -o ] && out="$2"; shift; done
if [ "${FAKE_CODE:-200}" = 200 ]; then echo '{"name": "op-123"}' > "$out"; else echo '{"error": {"message": "denied"}}' > "$out"; fi
printf '%s' "${FAKE_CODE:-200}"
"""

ATT = "projects/tenant-1/regions/asia-south1/serviceAttachments/a-sql"
OTHER = "projects/tenant-1/regions/asia-south1/serviceAttachments/other"
URL = "https://www.googleapis.com/compute/v1/"


def _stub_env(tmp_path: Path, **fake: str) -> dict[str, str]:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    for name, body in (("gcloud", _GCLOUD_STUB), ("curl", _CURL_STUB)):
        p = bin_dir / name
        p.write_text(body, encoding="utf-8")
        p.chmod(p.stat().st_mode | stat.S_IEXEC)
    empty = tmp_path / "gcloud-config"
    empty.mkdir(exist_ok=True)
    tmpdir = tmp_path / "t"
    tmpdir.mkdir(exist_ok=True)
    return {
        **os.environ,
        "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
        "CLOUDSDK_CONFIG": str(empty),
        "GOOGLE_APPLICATION_CREDENTIALS": str(empty / "none.json"),
        "TMPDIR": str(tmpdir),
        **fake,
    }


def _infra(tmp_path: Path, cmd: str, **fake: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["bash", str(GCP / "infra.sh"), cmd], capture_output=True, text=True,
                          encoding="utf-8", env=_stub_env(tmp_path, **fake), timeout=60)


@pytest.mark.skipif(shutil.which("bash") is None, reason="needs bash")
@pytest.mark.parametrize(
    ("fake", "found"),
    [
        ({"FAKE_PRIVATE": "10.41.3.4"}, True),
        ({"FAKE_PRIVATE": "34.1.2.3"}, False),
        ({"FAKE_ATT": ATT, "FAKE_FR": f"10.41.0.10\\t{URL}{ATT}\\tACCEPTED\\taroh-vpc"}, True),
        ({"FAKE_ATT": ATT, "FAKE_FR": f"10.41.0.10\\t{URL}{OTHER}\\tACCEPTED\\taroh-vpc"}, False),
        ({"FAKE_ATT": ATT, "FAKE_FR": f"10.41.0.10\\t{URL}{ATT}\\tPENDING\\taroh-vpc"}, False),
        ({"FAKE_ATT": ATT, "FAKE_FR": f"10.41.0.10\\t{URL}{ATT}\\tACCEPTED\\tdefault"}, False),
        ({"FAKE_ATT": ATT, "FAKE_FR": f"10.9.0.10\\t{URL}{ATT}\\tACCEPTED\\taroh-vpc"}, False),
        ({"FAKE_ATT": "", "FAKE_FR": f"10.41.0.10\\t{URL}{ATT}\\tACCEPTED\\taroh-vpc"}, False),
        ({"FAKE_ATT": ATT}, False),
    ],
    ids=["psa", "psa-public", "psc", "psc-other-instance", "psc-pending", "psc-other-vpc",
         "psc-outside-10.41", "psc-no-attachment", "psc-no-endpoint"],
)
def test_vm_finds_only_the_private_address_of_this_instance(tmp_path: Path, fake: dict, found: bool):
    r = _infra(tmp_path, "vm", **fake)
    if found:
        assert r.returncode == 0, r.stderr
        assert "exists, kept" in r.stdout
    else:
        assert r.returncode != 0
        assert "has no private address yet" in r.stderr


@pytest.mark.skipif(shutil.which("bash") is None, reason="needs bash")
def test_dbuser_waits_for_the_operation_and_leaves_no_file(tmp_path: Path):
    r = _infra(tmp_path, "dbuser", FAKE_USERS="postgres\\nacb\\n")
    assert r.returncode == 0, r.stderr
    assert "operation op-123 DONE" in r.stdout
    assert not any((tmp_path / "t").iterdir()), "dbuser left a file behind"


@pytest.mark.skipif(shutil.which("bash") is None, reason="needs bash")
@pytest.mark.parametrize(
    "fake",
    [{"FAKE_CODE": "403"}, {"FAKE_CODE": "000"}, {"FAKE_WAIT_RC": "1"},
     {"FAKE_OP_ERR": "INVALID_PASSWORD"}, {"FAKE_OP_STATUS": "RUNNING"}, {"FAKE_USERS": "postgres\\n"}],
    ids=["http-403", "no-connection", "wait-failed", "op-error", "op-not-done", "user-missing-after"],
)
def test_dbuser_fails_closed_and_leaves_no_secret_on_disk(tmp_path: Path, fake: dict):
    r = _infra(tmp_path, "dbuser", **fake)
    assert r.returncode != 0
    assert not any((tmp_path / "t").iterdir()), "an error path left the token or the password on disk"
    assert "deadbeefpw" not in r.stdout + r.stderr and "tok123" not in r.stdout + r.stderr


@pytest.mark.skipif(shutil.which("bash") is None, reason="needs bash")
def test_dbuser_refuses_a_password_that_the_vm_would_refuse(tmp_path: Path):
    stub = _GCLOUD_STUB.replace("printf 'deadbeefpw'", "printf 'dead/beef'")
    env = _stub_env(tmp_path, FAKE_USERS="acb\\n")
    (tmp_path / "bin" / "gcloud").write_text(stub, encoding="utf-8")
    r = subprocess.run(["bash", str(GCP / "infra.sh"), "dbuser"], capture_output=True, text=True,
                       encoding="utf-8", env=env, timeout=60)
    assert r.returncode != 0
    assert "holds a character that render_env.sh refuses" in r.stderr
    assert "dead/beef" not in r.stdout + r.stderr
    assert not any((tmp_path / "t").iterdir())


def test_dbuser_calls_the_users_api_only():
    text = _read(GCP / "infra.sh")
    body = text[text.index("dbuser() {"):text.index("status() {")]
    assert 'api="https://sqladmin.googleapis.com/v1/projects/$AROH_PROJECT/instances/$AROH_SQL_INSTANCE/users"' in body
    assert 'case "$url" in "$api"|"$api?name=$AROH_SQL_OWNER") ;; *) fail' in body
    assert body.count("curl ") == 1


def test_the_deny_rule_closes_every_other_aroh_range():
    import ipaddress
    env = _gcp_env()
    deny = [ipaddress.ip_network(r) for r in env["AROH_INTERNAL_DENY_RANGES"].split(",")]
    own = ipaddress.ip_network(env["AROH_SUBNET_RANGE"])
    aroh = ipaddress.ip_network("10.40.0.0/13")
    # Disjoint, inside aroh, never the box's own subnet, and together with it
    # exactly 10.40.0.0/13.
    for i, a in enumerate(deny):
        assert a.subnet_of(aroh) and not a.overlaps(own), a
        for b in deny[i + 1:]:
            assert not a.overlaps(b), (a, b)
    assert sum(n.num_addresses for n in deny) + own.num_addresses == aroh.num_addresses
    text = _read(GCP / "infra.sh")
    assert '--action=DENY --priority=900' in text and '--rules=all --source-ranges="$AROH_INTERNAL_DENY_RANGES"' in text


# ── AROH-2c (task 4424): the brand of the Aroh stack ─────────────────────────


def test_the_brand_is_one_setting_in_gcp_conf():
    env = _gcp_env()
    assert env["AROH_BRAND"] == "aroh"
    # One setting: no template or script writes the value itself.
    for p in _gcp_files():
        if p.is_file() and p.name not in ("gcp.conf", "gcp.prod.conf") and p.suffix != ".md":
            assert not re.search(r"BRAND=['\"]?aroh\b", _read(p)), p.name


@pytest.mark.parametrize("template", TEMPLATES, ids=lambda p: p.name)
def test_every_service_env_sets_the_brand(template: Path):
    names = _names(_read(template), commented=False)
    assert names.get("BRAND") == "{{var:BRAND}}", template.name


def test_the_render_and_the_builds_carry_the_brand():
    render = _read(GCP / "render_env.sh")
    assert '[BRAND]="$AROH_BRAND"' in render
    assert "BRAND=%s" in render, "stack.conf carries the brand to deploy.sh"
    deploy = _read(GCP / "deploy.sh")
    stack_line = next(ln for ln in deploy.splitlines() if ln.startswith('export_names "$AROH_ETC/stack.conf"'))
    assert "BRAND" in stack_line.split() and "SEED" in stack_line.split()
    builds = [ln for ln in deploy.splitlines() if "npm run build" in ln]
    assert builds and all("BRAND='$BRAND'" in ln for ln in builds)
    # A change of brand builds again.
    assert '= "$sha $BRAND" ]' in deploy
    for app in ("workbench/control_plane", "workbench/operator_console"):
        assert f'build_next "$APP/{app}"' in deploy
        cfg = next((ROOT / app).glob("next.config.*"))
        assert "NEXT_PUBLIC_BRAND: process.env.BRAND" in _read(cfg), cfg


def test_metorite_deploy_sets_no_brand():
    for p in sorted(HOSTINGER.rglob("*")):
        if p.is_file():
            assert not re.search(r"^\s*(export\s+)?BRAND=", _read(p), flags=re.M), p
    assert not re.search(r"\bBRAND=", _read(ROOT / "scripts" / "vps_apply.sh"))


def test_the_app_env_sets_the_tenancy_switches_of_production():
    """EXTERNAL_POSTGRES.md §3.1: both before the RLS policies. Production
    sets both in scripts/dev_up/prod_flags.env, and the Aroh stack must too."""
    prod = _names(_read(ROOT / "scripts" / "dev_up" / "prod_flags.env").replace("root:", ""), commented=False)
    app = _names(_read(ENV / "app.env.template"), commented=False)
    for name in ("IDENTITY_CUTOVER", "ACB_GRAPH_TENANT_BIND"):
        assert prod.get(name) == "true", name
        assert app.get(name) == "true", name
    # The same section of the doc keeps these two off before the RLS
    # promotion. db_init.sh step 5 runs that promotion once, before the
    # gateway starts. EMAIL_SYNC_ENABLED is now a render var (task 5935),
    # and it is OFF unless the metadata names a Gmail member.
    sync = RENDER_OFF_BY_DEFAULT.get(app["EMAIL_SYNC_ENABLED"], app["EMAIL_SYNC_ENABLED"])
    assert sync == "false" and app["WORKFLOW_SCHEDULER_ENABLED"] == "false"


# ── AROH-7 (task 4257): the production stack in the project aroh-prod ────────


def _prod_env() -> dict[str, str]:
    return _names(_read(GCP / "gcp.prod.conf"), commented=False)


def test_the_prod_settings_keep_the_epic_fences():
    import ipaddress
    env = _prod_env()
    assert env["AROH_PROJECT"] == "aroh-prod", "production lives in its own project"
    for key in ("AROH_SUBNET", "AROH_VM", "AROH_FW_WEB", "AROH_FW_IAP_SSH", "AROH_SQL_INSTANCE",
                "AROH_SQL_PSC_ENDPOINT", "AROH_NETWORK", "AROH_SECRET_PREFIX", "AROH_FW_DENY_INTERNAL",
                "AROH_STATIC_IP_NAME", "AROH_DEPLOYMENT_LABEL"):
        assert env[key].startswith("aroh-"), key
    assert env["AROH_VM_SA_NAME"] == "sa-aroh-prod"
    assert set(env["AROH_LABELS"].split(",")) == {"app=aroh", "env=prod"}
    assert env["AROH_REGION"] == "asia-south1" and env["AROH_ZONE"].startswith("asia-south1-")
    assert env["AROH_NETWORK"] == "aroh-prod-vpc", "never the default network"
    assert env["AROH_BRAND"] == "aroh" and env["AROH_BASE_HOST"] == "aroh.si"
    # The subnet sits in the Aroh block, apart from every test range, and the
    # deny rule covers the rest of the block exactly.
    aroh = ipaddress.ip_network("10.40.0.0/13")
    own = ipaddress.ip_network(env["AROH_SUBNET_RANGE"])
    assert own.subnet_of(aroh)
    for test_range in ("10.40.0.0/20", "10.40.32.0/20", "10.40.48.0/20", "10.41.0.0/16"):
        assert not own.overlaps(ipaddress.ip_network(test_range)), test_range
    deny = [ipaddress.ip_network(r) for r in env["AROH_INTERNAL_DENY_RANGES"].split(",")]
    for i, a in enumerate(deny):
        assert a.subnet_of(aroh) and not a.overlaps(own), a
        for b in deny[i + 1:]:
            assert not a.overlaps(b), (a, b)
    assert sum(n.num_addresses for n in deny) + own.num_addresses == aroh.num_addresses
    # The PSC endpoint is a private address of the production subnet.
    psc = ipaddress.ip_address(env["AROH_SQL_PSC_ADDRESS"])
    assert psc in own and env["AROH_SQL_PSC_ADDRESS"].startswith(env["AROH_SQL_ADDRESS_PREFIX"])


def test_prod_seeds_nothing_and_names_only_the_decided_people():
    """Ishaan, answer 145bd028: no demo seed on production. Ishaan decided the
    first org in chat on 2026-12-02 (task 4927): Dewin (dewin.in), with
    ishaan.pilar@dewin.in as its owner and vijay.v@dewin.in as an admin. No
    other address may appear in the production settings, except the Gmail
    test list: Ishaan named sharat@dewin.in on 2026-12-10 (task 5935)."""
    env = _prod_env()
    assert env["AROH_SEED"] == "none"
    assert env["AROH_DEMO_EMAIL"] == "ishaan.pilar@dewin.in"
    assert env["AROH_ORG_ADMINS"] == "vijay.v@dewin.in"
    assert env["AROH_ORG_NAME"] == "Dewin" and env["AROH_ORG_DOMAIN"] == "dewin.in"
    body = _read(GCP / "gcp.prod.conf").split("# Fence:")[1]
    assert set(re.findall(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+", body)) == {"ishaan.pilar@dewin.in", "vijay.v@dewin.in", "sharat@dewin.in"}
    render = _read(GCP / "render_env.sh")
    # The dev_up.sh default applies to the demo seed only.
    assert 'if [ "$seed" = demo ]; then demo_email="${demo_email:-dev@fracktal.in}"; fi' in render
    deploy = _read(GCP / "deploy.sh")
    seed_block = deploy[deploy.index("# ── 8. The demo seed"):deploy.index("# ── 9. The evidence")]
    first_if = seed_block.index('if [ "$SEED" = none ]; then')
    assert first_if < seed_block.index("count=\"$(seeded_count)\""), "the switch comes before any seed step"
    assert first_if < seed_block.index("uv run python scripts/demo_seed/seed_demo.py")


def test_the_deploy_prints_the_probe_line():
    deploy = _read(GCP / "deploy.sh")
    assert "AROH-DEPLOYED sha=" in deploy and "AROH-PROBE sha=" in deploy
    # The ladder's own org `default` is counted apart (130_org_access_control.sql).
    assert "slug <> 'default'" in deploy and "default_org=$p_def" in deploy
    assert "VALUES ('default'," in _read(ROOT / "infra" / "postgres" / "130_org_access_control.sql")
    assert "pg_stat_ssl WHERE pid = pg_backend_pid()" in deploy
    assert 'fail "AROH-PROBE: the database session is not encrypted"' in deploy


def test_aroh_conf_takes_only_the_two_settings_files():
    text = _read(GCP / "infra.sh")
    assert 'case "$conf" in gcp.conf|gcp.prod.conf) ;; *) fail' in text


def test_configure_never_starts_or_resets_the_vm():
    text = _read(GCP / "infra.sh")
    body = text[text.index("configure() {"):text.index("psc() {")]
    calls = [ln.strip() for ln in body.splitlines() if ln.strip().startswith("gcloud ")]
    assert calls, "configure calls gcloud"
    for ln in calls:
        assert " instances start " not in ln and " instances reset " not in ln, ln
    assert "add-access-config" in body and 'status" != RESERVED' in body


def _infra_prod(tmp_path: Path, cmd: str, **fake: str) -> subprocess.CompletedProcess[str]:
    env = _stub_env(tmp_path, **fake)
    env["AROH_CONF"] = "gcp.prod.conf"
    return subprocess.run(["bash", str(GCP / "infra.sh"), cmd], capture_output=True, text=True,
                          encoding="utf-8", env=env, timeout=60)


@pytest.mark.skipif(shutil.which("bash") is None, reason="needs bash")
def test_prod_plan_calls_no_gcloud_and_targets_aroh_prod(tmp_path: Path):
    bin_dir = _fake_gcloud(tmp_path)
    env = {**os.environ, "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}", "AROH_CONF": "gcp.prod.conf"}
    r = subprocess.run(["bash", str(GCP / "infra.sh"), "plan"], capture_output=True, text=True,
                       encoding="utf-8", env=env, timeout=60)
    assert r.returncode == 0, r.stderr
    assert not (bin_dir / "calls").exists(), "plan ran gcloud"
    out = r.stdout.replace("\\,", ",")
    assert "--project=aroh-prod" in out and "metorite-513907" not in out
    assert "aroh-seed=none" in out and "aroh-base-host=aroh.si" in out
    assert "aroh-deployment-label=aroh-prod" in out and "aroh-acb-env=prod" in out
    assert "aroh-org-name=Dewin" in out and "aroh-org-domain=dewin.in" in out
    assert "aroh-ref=main" not in out, "production never gets a branch name as aroh-ref"


@pytest.mark.skipif(shutil.which("bash") is None, reason="needs bash")
def test_another_settings_file_stops_infra(tmp_path: Path):
    env = _stub_env(tmp_path)
    env["AROH_CONF"] = "../../etc/passwd"
    r = subprocess.run(["bash", str(GCP / "infra.sh"), "plan"], capture_output=True, text=True,
                       encoding="utf-8", env=env, timeout=60)
    assert r.returncode != 0 and "AROH_CONF must be" in r.stderr


PROD_ATT = "projects/tenant-9/regions/asia-south1/serviceAttachments/a-prod"


@pytest.mark.skipif(shutil.which("bash") is None, reason="needs bash")
@pytest.mark.parametrize(
    ("fr", "found"),
    [
        (f"10.44.0.10\\t{URL}{PROD_ATT}\\tACCEPTED\\taroh-prod-vpc", True),
        (f"10.41.0.10\\t{URL}{PROD_ATT}\\tACCEPTED\\taroh-prod-vpc", False),
        (f"10.44.0.10\\t{URL}{PROD_ATT}\\tACCEPTED\\taroh-vpc", False),
    ],
    ids=["prod-range", "test-range-refused", "test-vpc-refused"],
)
def test_prod_vm_finds_only_its_own_psc_address(tmp_path: Path, fr: str, found: bool):
    r = _infra_prod(tmp_path, "vm", FAKE_ATT=PROD_ATT, FAKE_FR=fr)
    if found:
        assert r.returncode == 0, r.stderr
        assert "exists, kept" in r.stdout
    else:
        assert r.returncode != 0
        assert "has no private address yet" in r.stderr


def test_the_seed_fails_closed_outside_the_test_project():
    lib = _read(GCP / "lib.sh")
    body = lib[lib.index("seed_mode() {"):lib.index("deployment_label() {")]
    assert 'm="$(md_key instance/attributes/aroh-seed)" || exit 1' in body
    assert 'project="$(md_key project/project-id)" || exit 1' in body
    assert 'l="$(md_key instance/attributes/aroh-deployment-label)" || exit 1' in lib
    assert "AROH_DEMO_PROJECT=metorite-513907" in lib
    assert _gcp_env()["AROH_PROJECT"] == "metorite-513907", "the demo project is the test project"
    md_key = lib[lib.index("md_key() {"):lib.index("AROH_DEMO_PROJECT=")]
    # 404 is "not set"; every other answer is retried, then stops the boot.
    assert "200) cat" in md_key and "404) rm" in md_key and "fail " in md_key
    render = _read(GCP / "render_env.sh")
    assert 'demo_email="$(md_key instance/attributes/aroh-demo-email)"' in render


def test_render_checks_each_value_before_the_var_table():
    render = _read(GCP / "render_env.sh")
    table = render[render.index("\ndeclare -A var=("):render.index(")\n\n# render TEMPLATE")]
    assert "$(" not in table, "a fail inside $(...) of declare -A does not stop the script"
    assert 'sql_ip="$(sql_host)"' in render and 'label="$(deployment_label)"' in render


def test_the_vm_side_settings_match_in_both_files():
    """render_env.sh on the VM reads gcp.conf, never gcp.prod.conf."""
    test, prod = _gcp_env(), _prod_env()
    for key in ("AROH_BRAND", "AROH_SQL_OWNER", "AROH_SQL_APP_ROLE", "AROH_SQL_TENANT_DB", "AROH_SQL_CONSOLE_DB"):
        assert test[key] == prod[key], key


_GCLOUD_LOG_STUB = r"""#!/bin/bash
echo "$*" >> "$(dirname "$0")/gcloud.log"
case "$*" in
  "config get-value account"*) echo stub@example.com ;;
  *) exit 0 ;;
esac
"""

_GIT_STUB = r"""#!/bin/bash
[ "$1" = ls-remote ] || exit 2
case "$3" in refs/heads/main) printf '%s\trefs/heads/main\n' "${FAKE_SHA}" ;; *) exit 0 ;; esac
"""


@pytest.mark.skipif(shutil.which("bash") is None, reason="needs bash")
@pytest.mark.parametrize(("conf", "pinned"), [("gcp.prod.conf", True), ("gcp.conf", False)])
def test_production_redeploy_writes_a_sha_never_a_branch(tmp_path: Path, conf: str, pinned: bool):
    env = _stub_env(tmp_path)
    bin_dir = tmp_path / "bin"
    for name, body in (("gcloud", _GCLOUD_LOG_STUB), ("git", _GIT_STUB)):
        f = bin_dir / name
        f.write_text(body, encoding="utf-8")
        f.chmod(f.stat().st_mode | stat.S_IEXEC)
    sha = "a" * 40
    env.update({"AROH_CONF": conf, "FAKE_SHA": sha})
    r = subprocess.run(["bash", str(GCP / "infra.sh"), "redeploy", "main"], capture_output=True, text=True,
                       encoding="utf-8", env=env, timeout=60)
    assert r.returncode == 0, r.stderr
    log = (bin_dir / "gcloud.log").read_text(encoding="utf-8")
    meta = next(ln for ln in log.splitlines() if "add-metadata" in ln)
    assert (f"aroh-ref={sha}" in meta) is pinned
    assert ("aroh-ref=main" in meta) is (not pinned)
    if pinned:
        assert "--project=aroh-prod" in meta


@pytest.mark.skipif(shutil.which("bash") is None, reason="needs bash")
def test_production_refuses_a_branch_that_does_not_exist(tmp_path: Path):
    env = _stub_env(tmp_path)
    bin_dir = tmp_path / "bin"
    for name, body in (("gcloud", _GCLOUD_LOG_STUB), ("git", _GIT_STUB)):
        f = bin_dir / name
        f.write_text(body, encoding="utf-8")
        f.chmod(f.stat().st_mode | stat.S_IEXEC)
    env.update({"AROH_CONF": "gcp.prod.conf", "FAKE_SHA": "a" * 40})
    r = subprocess.run(["bash", str(GCP / "infra.sh"), "redeploy", "no-such-branch"], capture_output=True,
                       text=True, encoding="utf-8", env=env, timeout=60)
    assert r.returncode != 0 and "is not in" in r.stderr
    assert not (bin_dir / "gcloud.log").exists() or "add-metadata" not in (bin_dir / "gcloud.log").read_text(encoding="utf-8")


@pytest.mark.skipif(shutil.which("bash") is None, reason="needs bash")
@pytest.mark.parametrize("conf", ["gcp.prod.conf", "gcp.conf"])
def test_a_setting_in_the_shell_never_reaches_the_metadata(tmp_path: Path, conf: str):
    """Every setting comes from the conf file. An exported AROH_DEMO_EMAIL must
    not become production's EXECUTIVE_EMAILS (verifier finding F1, task 4257)."""
    bin_dir = _fake_gcloud(tmp_path)
    env = {**os.environ, "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}", "AROH_CONF": conf,
           "AROH_DEMO_EMAIL": "someone@example.com", "AROH_SEED": "none", "AROH_SQL_ADDRESS_PREFIX": "10.99.",
           "AROH_BASE_HOST": "evil.example", "AROH_PROJECT": "other-project"}
    r = subprocess.run(["bash", str(GCP / "infra.sh"), "plan"], capture_output=True, text=True,
                       encoding="utf-8", env=env, timeout=60)
    assert r.returncode == 0, r.stderr
    assert "someone@example.com" not in r.stdout and "evil.example" not in r.stdout
    assert "other-project" not in r.stdout
    if conf == "gcp.conf":
        assert "aroh-seed" not in r.stdout


@pytest.mark.skipif(shutil.which("bash") is None, reason="needs bash")
@pytest.mark.parametrize("conf", ["gcp.prod.conf", "gcp.conf"])
def test_email_sign_in_switch_is_off_in_the_metadata_by_default(tmp_path: Path, conf: str):
    """AROH-8 (task 5001). Only the conf sets email sign-in: prod is on (task
    6336, 2026-12-15) and the test stack is off. An exported AROH_EMAIL_OTP
    never reaches the metadata. The key is always written: add-metadata never
    removes a key, so an absent key would keep an old `on` after a revert."""
    want, other = ("on", "off") if conf == "gcp.prod.conf" else ("off", "on")
    bin_dir = _fake_gcloud(tmp_path)
    env = {**os.environ, "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}", "AROH_CONF": conf,
           "AROH_EMAIL_OTP": other}
    r = subprocess.run(["bash", str(GCP / "infra.sh"), "plan"], capture_output=True, text=True,
                       encoding="utf-8", env=env, timeout=60)
    assert r.returncode == 0, r.stderr
    out = r.stdout.replace("\\,", ",")
    assert f"aroh-email-otp={want}" in out and f"aroh-email-otp={other}" not in out


# ── AROH-7b (task 4927): the MCP edge behind mcp.<base> ──────────────────────
# external_agent_access.md §15.3 pins the env file of the edge. The edge is on
# (CONN-11d). The key aroh-agent-access decides the gateway half (D270, task 7195). No other file of
# deploy/gcp sets AGENT_ACCESS_ENABLED.

EDGE_ENV = ENV / "agent_edge.env.template"
EDGE_ALLOWED = {
    "DATABASE_URL", "PGSSLROOTCERT", "DB_POOL_SIZE", "DB_MAX_OVERFLOW",
    "AGENT_ISSUER", "AGENT_RESOURCE", "AGENT_AUTHORIZE_URL", "APP_PUBLIC_URL", "BRAND",
    # CONN-11d and CONN-11e (tasks 6375, 6376): the edge is on.
    "AGENT_ACCESS_ENABLED", "AGENT_EDGE_SIGNING_KEY", "REDIS_URL", "LINK_CONNECTOR_ORGS",
    "CONNECTOR_DIST_DIR", "LINK_DOWNLOAD_ON",
    # Task 7195: the same list as the gateway, so the two services agree.
    "STUDIO_ORGS",
}
EDGE_FORBIDDEN = {
    "AGENT_EDGE_SIGNING_KEY_PREVIOUS",
    "GATEWAY_INTERNAL_TOKEN", "LITELLM_MASTER_KEY", "ACB_MASTER_KEY", "GATEWAY_SESSION_SECRET",
    "PGPASSWORD", "AGENT_ACCESS_WRITES_ENABLED", "DB_SYNC_POOL_SIZE", "DB_SYNC_MAX_OVERFLOW",
}


def test_the_edge_env_holds_only_its_names():
    names = _names(_read(EDGE_ENV), commented=False)
    assert set(names) == EDGE_ALLOWED
    # The edge is on (CONN-11d), for every org (owner decision, 2026-12-17).
    assert names["AGENT_ACCESS_ENABLED"] == "true"
    assert names["LINK_CONNECTOR_ORGS"] == "*"
    # Not even a commented line names a forbidden setting with a value.
    every = _names(_read(EDGE_ENV), commented=True)
    assert not EDGE_FORBIDDEN & set(every)
    assert not any(n.endswith("_API_KEY") for n in every), "no provider key in the edge env"
    # Two secrets only: the DSN password of the gateway, and the signing key of
    # the edge. The key is optional, so a missing secret renders blank (fail closed).
    body = "\n".join(ln for ln in _read(EDGE_ENV).splitlines() if not ln.lstrip().startswith("#"))
    secrets = {arg for kind, arg in PLACEHOLDER.findall(body) if kind.startswith("secret")}
    assert secrets == {"db-app-password", "agent-edge-signing-key"}


def test_the_edge_uses_the_gateway_dsn_and_one_connection():
    edge = _names(_read(EDGE_ENV), commented=False)
    app = _names(_read(ENV / "app.env.template"), commented=False)
    assert edge["DATABASE_URL"] == app["DATABASE_URL"]
    assert edge["PGSSLROOTCERT"] == app["PGSSLROOTCERT"] == "/etc/aroh/sql-server-ca.pem"
    assert (edge["DB_POOL_SIZE"], edge["DB_MAX_OVERFLOW"]) == ("1", "0")


def test_the_edge_names_the_mcp_host_of_this_stack():
    edge = _names(_read(EDGE_ENV), commented=False)
    assert edge["AGENT_ISSUER"] == "{{var:MCP_URL}}"
    assert edge["AGENT_RESOURCE"] == "{{var:MCP_URL}}/mcp"
    assert edge["AGENT_AUTHORIZE_URL"] == "{{var:APP_URL}}/connect/authorize"
    assert edge["APP_PUBLIC_URL"] == "{{var:APP_URL}}"
    render = _read(GCP / "render_env.sh")
    assert '[MCP_URL]="https://mcp.$base"' in render
    assert 'render "$GCP_DIR/env/agent_edge.env.template" "$APP/apps/services/agent_edge/.env"' in render
    # The unit reads the file that the render writes.
    unit = _read(HOSTINGER / "acb-agent-edge.service")
    assert "EnvironmentFile=/opt/acb/app/apps/services/agent_edge/.env" in unit


_AGENT_ACCESS = re.compile(r"agent_access_enabled", flags=re.I)
_FENCE = re.compile(r"^```.*?^```", flags=re.S | re.M)


def _agent_access_hits(text: str, suffix: str) -> list[str]:
    """Each line that could set the flag. A comment line names it only.

    In markdown, only a fenced code block counts: the prose names the flag to
    say that it is off. Every other file counts each line that is not a
    comment, in any case and any form (``Environment=``, ``export``, a JSON
    key).
    """
    if suffix == ".md":
        text = "\n".join(_FENCE.findall(text))
    return [ln.strip() for ln in text.splitlines()
            if _AGENT_ACCESS.search(ln) and not ln.lstrip().startswith(("#", ";"))]


def test_the_dark_fence_catches_each_form():
    for line in ("Environment=AGENT_ACCESS_ENABLED=true", 'Environment="agent_access_enabled=1"',
                 "AGENT_ACCESS_ENABLED=true", "export Agent_Access_Enabled=yes"):
        assert _agent_access_hits(line + "\n", ".conf"), line
    assert _agent_access_hits("text\n```bash\nAGENT_ACCESS_ENABLED=true\n```\n", ".md")
    assert not _agent_access_hits("The edge sets no `AGENT_ACCESS_ENABLED`.\n", ".md")
    assert not _agent_access_hits("# sets no AGENT_ACCESS_ENABLED\n", ".sh")


def test_only_the_two_env_templates_turn_agent_access_on():
    # Ishaan, 2026-12-29 (D270, task 7195): agent access is built for Aroh. The
    # gateway template takes the value of the key aroh-agent-access, and the edge
    # template says true for the local connector. Exactly these two. Any
    # other file that turns agent access on is a third switch, and a defect.
    allowed = (EDGE_ENV, ENV / "app.env.template")
    files = [p for p in _gcp_files() if p.is_file()]
    files.append(HOSTINGER / "acb-agent-edge.service")
    files += sorted(p for p in (HOSTINGER / "acb-agent-edge.service.d").rglob("*") if p.is_file())
    # A line that only READS the flag, as deploy.sh does to choose its probe, is no switch.
    hits = {str(p.relative_to(ROOT)): h for p in files
            if p not in allowed and (h := [ln for ln in _agent_access_hits(_read(p), p.suffix)
                                        if "(val AGENT_ACCESS_ENABLED" not in ln])}
    assert not hits, f"a file other than the two env templates turns agent access on: {hits}"
    assert _agent_access_hits(_read(EDGE_ENV), ".template") == ["AGENT_ACCESS_ENABLED=true"]
    assert _agent_access_hits(_read(ENV / "app.env.template"), ".template") == [
        "AGENT_ACCESS_ENABLED={{var:AGENT_ACCESS_ON}}"]


def test_caddy_serves_the_mcp_host_to_the_edge():
    text = _read(GCP / "caddy" / "Caddyfile.template")
    block = re.search(r"^mcp\.\{\{BASE\}\} \{\n(.*?)\n\}\n", text, flags=re.S | re.M)
    assert block, "no mcp.{{BASE}} site"
    body = block.group(1)
    assert "{{TLS}}" in body
    # FORGE-W6: 10MiB, one file of `attach_task_file` at the edge.
    assert re.search(r"request_body \{\s*max_size 10MiB\s*\}", body)
    assert "reverse_proxy 127.0.0.1:8091 {" in body
    assert "lb_try_duration 30s" in body and "lb_try_interval 250ms" in body
    # The same cap as production.
    prod = _read(HOSTINGER / "caddy" / "Caddyfile")
    assert re.search(r"mcp\.metorite\.com \{\s*request_body \{\s*max_size 10MiB", prod)


def test_bootstrap_installs_the_edge_and_its_sandbox():
    boot = _read(GCP / "bootstrap.sh")
    units = re.search(r"UNITS=\(([^)]*)\)", boot)
    assert units and "acb-agent-edge.service" in units.group(1).split()
    assert (HOSTINGER / "acb-agent-edge.service.d" / "50-hardening.conf").is_file()
    assert 'for c in "$HOSTINGER_DIR/$u.d"/*.conf "$GCP_DIR/units/$u.d"/*.conf; do' in boot
    dropin = _read(GCP / "units" / "acb-agent-edge.service.d" / "60-aroh-no-metadata.conf")
    assert "IPAddressDeny=169.254.169.254/32 fd20:ce::254/128" in dropin
    # The guard of acb does not cover a DynamicUser.
    assert "DynamicUser=yes" in _read(HOSTINGER / "acb-agent-edge.service")


def test_deploy_checks_the_edge_before_anything_changes():
    deploy = _read(GCP / "deploy.sh")
    sync = deploy.index('/home/acb/.local/bin/uv sync -q"')
    migrations = deploy.index('as_acb env APP_DIR="$APP" bash "$GCP_DIR/db_init.sh"')
    checks = [
        'edge_py="$(readlink -f "$APP/.venv/bin/python")"',
        'edge_deny="$(systemctl show -p IPAddressDeny --value acb-agent-edge.service)"',
        '[[ "$edge_deny" == *169.254.169.254/32* && "$edge_deny" == *fd20:ce::254/128* ]]',
        "systemd-run --wait --pipe --quiet -p DynamicUser=yes -p IPAddressDeny=169.254.169.254/32",
    ]
    for c in checks:
        assert sync < deploy.index(c) < migrations, c
    # The probe must get NO answer. An answer, or an unknown exit, stops the deploy.
    probe = deploy[deploy.index('case "$probe_rc" in'):migrations]
    assert "7|28) note" in probe
    assert re.search(r"^\s*0\) fail ", probe, flags=re.M) and re.search(r"^\s*\*\) fail ", probe, flags=re.M)
    assert "-H 'Metadata-Flavor: Google' http://169.254.169.254/" in deploy


def test_deploy_restarts_the_edge_right_after_the_gateway_and_fails_closed():
    deploy = _read(GCP / "deploy.sh")
    gateway = deploy.index("wait_ready acb-gateway http://127.0.0.1:8080/health")
    restart = deploy.index("systemctl restart acb-agent-edge.service")
    console = deploy.index("wait_ready acb-operator-console http://127.0.0.1:3002/ 90")
    seed = deploy.index("# ── 8. The demo seed")
    # The edge restarts right after the gateway, before the two surfaces of people.
    assert gateway < restart < console < seed
    assert deploy.count("systemctl restart acb-agent-edge.service") == 1
    block = deploy[restart:console]
    assert "edge_url=http://127.0.0.1:8091/.well-known/oauth-authorization-server" in deploy
    # With the flag on, only a 200 counts as up. Dark, a 2xx to 4xx still did.
    assert "edge_want='^200$'" in deploy and "edge_want='^[234][0-9][0-9]$'" in deploy
    assert '[[ "$edge_code" =~ $edge_want ]]' in block
    # The edge fails closed, and the metadata key aroh-edge-required turns that off.
    assert "aroh-edge-required" in deploy
    assert 'fail "acb-agent-edge did not come up' in block
    assert "journalctl -u acb-agent-edge" in block
    assert "printf 'AROH-EDGE state=%s http=%s\\n' \"$edge_state\"" in block
    # The comment says the edge restarts right after the gateway and fails closed.
    head = deploy[deploy.index("# The MCP edge (AROH-7b"):restart]
    assert "RIGHT AFTER" in head and "FAILS CLOSED" in head


def test_deploy_prints_the_edge_evidence():
    deploy = _read(GCP / "deploy.sh")
    assert deploy.count("AROH-EDGE state=%s") == 1
    assert 'MCP_URL="https://mcp.${APP_URL#https://app.}"' in deploy
    loop = next(ln for ln in deploy.splitlines() if ln.startswith('for u in "$APP_URL/"'))
    assert '"$MCP_URL/.well-known/oauth-authorization-server"' in loop



def test_the_gateway_and_the_edge_name_the_same_hosts():
    """The gateway checks the issuer and the resource that the edge names. A
    gateway with no value takes the brand host (agent_oauth._branded_setting),
    and on a test stack it then refuses each consent with invalid_target."""
    edge = _names(_read(EDGE_ENV), commented=False)
    app = _names(_read(ENV / "app.env.template"), commented=False)
    for name in ("AGENT_ISSUER", "AGENT_RESOURCE", "AGENT_AUTHORIZE_URL"):
        assert name in app and app[name] == edge[name], name


# ── AROH-7b (task 4927): the first org of production, and its env label ──────


def test_the_env_label_is_a_setting_and_production_says_prod():
    app = _names(_read(ENV / "app.env.template"), commented=False)
    assert app["ACB_ENV"] == "{{var:ACB_ENV}}"
    assert '[ACB_ENV]="$env_name"' in _read(GCP / "render_env.sh")
    lib = _read(GCP / "lib.sh")
    assert 'case "${e:-staging}" in staging|prod)' in lib, "the test stack keeps staging; dev is refused"
    assert _prod_env()["AROH_ACB_ENV"] == "prod"
    assert "AROH_ACB_ENV" not in _gcp_env()


def test_the_first_org_step_uses_the_gateway_and_one_guarded_sql_write():
    deploy = _read(GCP / "deploy.sh")
    step = deploy[deploy.index("# ── 8c. The first organization"):deploy.index("# ── 9. The evidence")]
    assert 'if [ "$SEED" = none ] && [ -n "$org_name_v$org_domain_v$org_admins_v" ]; then' in step
    # Each member write goes through the gateway's own routes, as the owner.
    for call in ('gw PATCH /admin/organization', 'gw POST /admin/members', 'gw PATCH "/admin/members/$admin"'):
        assert call in step, call
    # First setup only: a person's later change in the app is never undone
    # (diff-review P1, task 4927). No role is re-granted at a later boot.
    assert "/roles" not in step
    assert 'if [ -n "$org_name_v" ] && [ "$current" = "Fracktal Works" ]; then' in step
    assert "(domain IS NULL OR domain IN ('', 'fracktal.in'))" in step
    assert 'if [ "$status" != "invited" ] || ! [[ ",$roles," =~ ,admin, ]]; then' in step
    assert "curl -sS -K - " in step and '"http://127.0.0.1:8080$2"' in step
    # The one SQL write: the domain, one row, only while it is the one org.
    writes = re.findall(r"\b(?:INSERT INTO|UPDATE [a-z_]+ SET|DELETE FROM) ?[a-z_]*", step)
    assert writes == ["UPDATE organization SET domain"], writes
    assert "AND (SELECT count(*) FROM organization) = 1;" in step
    assert "AROH-ORG slug=default" in step
    assert _names(_read(ENV / "app.env.template"), commented=False)["MEMBER_INVITE_EMAIL_ENABLED"] == "false"


# ── Task 6003: the row of this box in the Console registry ───────────────────


def _console_row_step() -> str:
    deploy = _read(GCP / "deploy.sh")
    return deploy[deploy.index("# ── 8d. This box in the Console registry"):deploy.index("# ── 9. The evidence")]


def test_the_deploy_registers_its_box_and_mints_no_key():
    """A deployment key is the owner's act (customer_console.md §8 gate 7).

    ONE exception, approved by Ishaan under D270 (task 5999, 2026-12-14):
    cc_key.sh mints the router key of an Aroh box, because nobody can SSH to
    aroh-prod-1. It mints only behind the switch aroh-cc-deployment-key=on,
    the token goes to a root-only file and nowhere else, and it never grants
    a capability to a live key. Every other script mints and grants nothing.
    """
    step = _console_row_step()
    assert "customer_console.deployment_keys register" in step
    assert not re.search(r"deployment_keys\s+(mint|grant)", step), "step 8d registers only"
    for path in sorted(GCP.rglob("*.sh")):
        text = _read(path)
        assert not re.search(r"deployment_keys\s+grant", text), path.name
        if path.name == "cc_key.sh":
            continue
        assert not re.search(r"deployment_keys\s+mint", text), path.name
    cc_key = _read(GCP / "cc_key.sh")
    code = "\n".join(ln for ln in cc_key.splitlines() if not ln.lstrip().startswith("#"))
    assert len(re.findall(r"deployment_keys\s+mint", code)) == 1, "one mint only"
    # The mint sits after the switch, and the switch refuses all but on/off.
    switch = cc_key.index('switch="$(md_key instance/attributes/aroh-cc-deployment-key)"')
    assert switch < cc_key.index("python -m customer_console.deployment_keys mint")
    assert 'off) [ "$mode" = retire ] && exit 0' in cc_key
    assert '*) fail "aroh-cc-deployment-key must be on or off"' in cc_key
    # The token goes to a root-only temp file, then to the key file. Never stdout.
    assert '> "$tmp" 2>>"$err" </dev/null; then' in cc_key
    assert "umask 077" in cc_key and 'mv -f "$tmp" "$key_file"' in cc_key
    # Task 6336: it asks for provision only while aroh-self-signup is on,
    # because then the signup mirrors a new org onto the Console.
    base = re.search(r'CC_KEY_BASE_CAPS="([a-z_,]+)"', cc_key)
    assert base and "provision" not in base.group(1).split(",")
    assert 'on) CC_KEY_CAPS="${CC_KEY_CAPS:-$CC_KEY_BASE_CAPS,provision}" ;;' in cc_key
    assert '"$console_label" "$API_URL"' in step, "the label and the address of THIS stack"
    # The database URL holds a password. It never goes on a command line.
    assert "export_names" in step and "--database" not in step
    assert "AROH-CONSOLE deployment=%s state=%s" in step
    # It runs after the gateway and the Console are up, and before the evidence.
    deploy = _read(GCP / "deploy.sh")
    assert deploy.index("wait_ready acb-customer-console") < deploy.index("# ── 8d.")
    assert "fail " not in "\n".join(
        ln for ln in step.splitlines() if not ln.lstrip().startswith("#")), "it never stops the deploy"


def test_the_first_org_line_gives_the_id_of_the_org():
    deploy = _read(GCP / "deploy.sh")
    assert "SELECT o.id, o.display_name," in deploy and "GROUP BY o.id, o.display_name, o.domain" in deploy
    assert "IFS='|' read -r o_id o_name o_domain o_count o_admins" in deploy
    assert 'AROH-ORG slug=default id=%s name=' in deploy


@pytest.mark.skipif(shutil.which("bash") is None, reason="needs bash")
@pytest.mark.parametrize(
    ("out", "err", "rc", "label_rc", "state"),
    [
        ("created", "", 0, 0, "created"),
        ("present", "", 0, 0, "present"),
        # uv prints above the answer: only the last line counts.
        ("noise\npresent", "", 0, 0, "present"),
        ("", "OperationalError: connection to postgresql://acb:s3cretpw@10.44.0.10/customer_console failed", 1, 0, "failed"),
        # The word of a run that failed does not count.
        ("created", "refused: x", 2, 0, "failed"),
        ("cc_depl_secret", "", 0, 0, "failed"),
        ("", "", 0, 0, "failed"),
        ("created", "", 0, 1, "failed"),
    ],
)
def test_the_console_row_step_reports_and_never_stops(tmp_path, out, err, rc, label_rc, state):
    """The step runs against stubs: it prints one state, and the deploy goes on."""
    script = tmp_path / "step.sh"
    script.write_text(
        "set -euo pipefail\n"
        f"AROH_RUN='{tmp_path.as_posix()}' APP=/nowhere GCP_DIR=/nowhere API_URL=https://api.x.invalid\n"
        "say() { :; }\nnote() { printf 'NOTE %s\\n' \"$*\"; }\n"
        f"deployment_label() {{ [ {label_rc} = 0 ] || {{ echo 'no clear answer' >&2; exit 1; }}; printf aroh-prod; }}\n"
        f"as_acb() {{ printf '%s\\n' '{out}'; printf '%s\\n' '{err}' >&2; return {rc}; }}\n"
        + _console_row_step()
        + "\necho THE-DEPLOY-GOES-ON\n",
        encoding="utf-8", newline="\n",
    )
    r = subprocess.run(["bash", script.as_posix()], capture_output=True, text=True,
                       encoding="utf-8", timeout=60)
    assert r.returncode == 0, r.stderr
    label = "unknown" if label_rc else "aroh-prod"
    lines = [ln for ln in r.stdout.splitlines() if ln.startswith("AROH-CONSOLE")]
    assert lines == [f"AROH-CONSOLE deployment={label} state={state}"]
    assert "THE-DEPLOY-GOES-ON" in r.stdout
    assert "s3cretpw" not in r.stdout + r.stderr, "no password of a database URL reaches the log"
    assert "cc_depl_secret" not in r.stdout + r.stderr


_TRACEBACK = (
    "Traceback (most recent call last):\n"
    '  File "x.py", line 1, in <module>\n'
    "    raise RuntimeError(\n"
    "{last}\n"
    "(Background on this error at: https://sqlalche.me/e/20/e3q8)"
)


@pytest.mark.skipif(shutil.which("bash") is None, reason="needs bash")
@pytest.mark.parametrize(
    ("err", "rc", "reason"),
    [
        (_TRACEBACK.format(last="RuntimeError: the database URL is not set"), 1,
         "(exit 1): RuntimeError: the database URL is not set"),
        (_TRACEBACK.format(last="sqlalchemy.exc.OperationalError: (psycopg.OperationalError) timeout"), 1,
         "(exit 1): sqlalchemy.exc.OperationalError: (psycopg.OperationalError) timeout"),
        ("refused: the base URL must start with https://", 2,
         "(exit 2): refused: the base URL must start with https://"),
        ("!! /opt/x/.env is missing or is a symlink", 1, "(exit 1): !! /opt/x/.env is missing or is a symlink"),
        # A hang that `timeout` kills writes nothing.
        ("", 124, "(exit 124): no error text"),
    ],
)
def test_the_console_row_step_names_the_reason(tmp_path, err, rc, reason):
    """Nobody can open a shell on the box, so this one line is the diagnosis."""
    (tmp_path / "err.txt").write_text(err, encoding="utf-8", newline="\n")
    script = tmp_path / "step.sh"
    script.write_text(
        "set -euo pipefail\n"
        f"AROH_RUN='{tmp_path.as_posix()}' APP=/nowhere GCP_DIR=/nowhere API_URL=https://api.x.invalid\n"
        "say() { :; }\nnote() { printf 'NOTE %s\\n' \"$*\"; }\n"
        "deployment_label() { printf aroh-prod; }\n"
        f"as_acb() {{ cat '{(tmp_path / 'err.txt').as_posix()}' >&2; return {rc}; }}\n"
        + _console_row_step(),
        encoding="utf-8", newline="\n",
    )
    r = subprocess.run(["bash", script.as_posix()], capture_output=True, text=True,
                       encoding="utf-8", timeout=60)
    assert r.returncode == 0, r.stderr
    assert f"NOTE the Console row was not made {reason}" in r.stdout.splitlines()


# In two parts on purpose. A test file that names this variable whole counts as
# a real-database suite (scripts/affected_tests.py R8_VARS), and this file opens
# no database.
_CONSOLE_DSN_NAME = "CUSTOMER_CONSOLE_" + "DATABASE_URL"


@pytest.mark.skipif(shutil.which("bash") is None, reason="needs bash")
def test_the_console_row_step_runs_the_cli_with_the_right_arguments(tmp_path):
    """The inner command runs for real, with a stand-in for uv alone."""
    app = tmp_path / "app"
    env_dir = app / "apps" / "services" / "customer_console"
    env_dir.mkdir(parents=True)
    (env_dir / ".env").write_text(
        f"{_CONSOLE_DSN_NAME}=postgresql+psycopg://acb:s3cretpw@10.44.0.10:5432/customer_console?sslmode=verify-ca\n"
        "PGSSLROOTCERT=/etc/aroh/ca.pem\nCUSTOMER_CONSOLE_OPERATOR_TOKEN=never-exported\n",
        encoding="utf-8", newline="\n")
    uv = tmp_path / "uv"
    uv.write_text(
        "#!/bin/bash\n"
        f"{{ pwd; printf '%s\\n' \"$*\" \"${_CONSOLE_DSN_NAME}\" \"$PGSSLROOTCERT\""
        f" \"$PGCONNECT_TIMEOUT\" \"${{CUSTOMER_CONSOLE_OPERATOR_TOKEN:-unset}}\"; }} > '{tmp_path.as_posix()}/seen'\n"
        "echo created\n", encoding="utf-8", newline="\n")
    uv.chmod(uv.stat().st_mode | stat.S_IEXEC)
    step = _console_row_step()
    assert step.count("/home/acb/.local/bin/uv") == 1
    script = tmp_path / "step.sh"
    script.write_text(
        "set -euo pipefail\n"
        f"AROH_RUN='{tmp_path.as_posix()}' APP='{app.as_posix()}' GCP_DIR='{GCP.as_posix()}' API_URL=https://api.x.invalid\n"
        "say() { :; }\nnote() { printf 'NOTE %s\\n' \"$*\"; }\n"
        "deployment_label() { printf aroh-prod; }\nas_acb() { \"$@\"; }\n"
        + step.replace("/home/acb/.local/bin/uv", uv.as_posix()),
        encoding="utf-8", newline="\n",
    )
    env = {k: v for k, v in os.environ.items() if not k.startswith("CUSTOMER_CONSOLE_")}
    r = subprocess.run(["bash", script.as_posix()], capture_output=True, text=True,
                       encoding="utf-8", timeout=60, env=env)
    assert r.returncode == 0, r.stderr
    assert "AROH-CONSOLE deployment=aroh-prod state=created" in r.stdout.splitlines()
    cwd, args, dsn, ca, wait, token = (tmp_path / "seen").read_text(encoding="utf-8").splitlines()
    assert Path(cwd).resolve() == app.resolve()
    assert args == ("run python -m customer_console.deployment_keys register "
                    "--deployment-label aroh-prod --base-url https://api.x.invalid")
    assert dsn.endswith("sslmode=verify-ca") and ca == "/etc/aroh/ca.pem" and wait == "10"
    # Only the two names that the CLI needs leave the env file.
    assert token == "unset"
    assert "s3cretpw" not in r.stdout + r.stderr


def test_a_comma_in_a_metadata_value_stops_infra():
    text = _read(GCP / "infra.sh")
    assert 'case "$v" in *,*) fail "the setting' in text
    for key in ("AROH_ORG_NAME", "AROH_ORG_DOMAIN", "AROH_ORG_ADMINS", "AROH_DEMO_EMAIL"):
        assert "," not in _prod_env()[key], key

def test_the_build_heap_scales_with_the_box():
    """The fixed 3072 MB heap ran out on aroh-prod-1 on 2026-12-02 (task 4927)."""
    deploy = _read(GCP / "deploy.sh")
    assert "--max-old-space-size=3072" not in deploy
    builds = [ln for ln in deploy.splitlines() if "npm run build" in ln]
    assert builds and all("NODE_OPTIONS=--max-old-space-size=$heap_mb" in ln for ln in builds)
    assert "heap_mb=$(( mem_mb * 6 / 10 ))" in deploy
    assert '[ "$heap_mb" -ge 3072 ] || heap_mb=3072' in deploy and '[ "$heap_mb" -le 8192 ] || heap_mb=8192' in deploy


# ── Task 5935: the Gmail connect, for listed members only ────────────────────
# The live test of EM-G7b on the Aroh stack. The metadata key
# aroh-gmail-connect-members names the members. No list keeps Gmail OFF, and
# no path of deploy/gcp turns it on for every member.


def test_gmail_connect_secrets_are_operator_secrets():
    infra = _read(GCP / "infra.sh")
    for sid in ("gmail-oauth-id", "gmail-oauth-secret"):
        assert f'"{sid}:operator"' in infra, f"{sid} must be an operator secret, never generated"
    readme = _read(GCP / "README.md")
    assert "| `gmail-oauth-id` | operator, optional |" in readme
    assert "| `gmail-oauth-secret` | operator, optional |" in readme
    assert "https://app.<base>/api/email/oauth/gmail/callback" in readme
    assert "`gmail.modify`" in readme and "`gmail.settings.basic`" in readme
    assert "| `aroh-gmail-connect-members` | `none` (always written) |" in readme


def test_gmail_connect_template_lines():
    app = _names(_read(ENV / "app.env.template"), commented=False)
    # The names that the gateway reads (acb_common settings, app_credentials.py).
    assert app["GMAIL_OAUTH_CLIENT_ID"] == "{{secret?:gmail-oauth-id}}"
    assert app["GMAIL_OAUTH_CLIENT_SECRET"] == "{{secret?:gmail-oauth-secret}}"
    assert app["EMAIL_GMAIL_CONNECT"] == "{{var:EMAIL_GMAIL_CONNECT}}"
    assert app["EMAIL_GMAIL_CONNECT_MEMBERS"] == "{{var:EMAIL_GMAIL_CONNECT_MEMBERS}}"
    assert app["EMAIL_SYNC_ENABLED"] == "{{var:EMAIL_SYNC_ENABLED}}"
    # The dead name stays OFF, as on staging.
    assert app["EMAIL_BACKGROUND_SYNC_ENABLED"] == "false"


def test_gmail_connect_is_on_only_with_a_list():
    """The render turns the flag and the sync sweep on only when the list
    names a member. An empty list never reaches the gateway with the flag
    on, because the gateway reads that as every member."""
    render = _read(GCP / "render_env.sh")
    assert 'gmail_members="$(gmail_connect_members)" || exit 1' in render
    assert 'if [ -n "$gmail_members" ]; then gmail_connect=true; else gmail_connect=false; fi' in render
    assert '[EMAIL_GMAIL_CONNECT]="$gmail_connect"' in render
    assert '[EMAIL_GMAIL_CONNECT_MEMBERS]="$gmail_members"' in render
    # The sync sweep follows the Gmail list, or the Outlook connect (task 6209,
    # test_outlook_connect_is_on_only_when_the_metadata_says_on).
    assert '[EMAIL_SYNC_ENABLED]="$email_sync"' in render
    assert render.index("gmail_members=") < render.index("\ndeclare -A var=(")
    lib = _read(GCP / "lib.sh")
    body = lib[lib.index("gmail_connect_members() {"):]
    assert 'a="$(md_key instance/attributes/aroh-gmail-connect-members)" || exit 1' in body


def _members(value: str) -> subprocess.CompletedProcess[str]:
    """Run gmail_connect_members of lib.sh with md_key stubbed to *value*."""
    script = (f'. "{(GCP / "lib.sh").as_posix()}"\n'
              'md_key() { printf "%s" "$VAL"; }\n'
              "gmail_connect_members\n")
    return subprocess.run(["bash", "-c", script], capture_output=True, text=True, encoding="utf-8",
                          env={**os.environ, "VAL": value}, timeout=30)


@pytest.mark.skipif(shutil.which("bash") is None, reason="needs bash")
@pytest.mark.parametrize(("value", "want"), [
    ("", ""),
    ("none", ""),
    ("a@x.in", "a@x.in"),
    ("a@x.in;B.c+d@y.co", "a@x.in,B.c+d@y.co"),
])
def test_gmail_connect_members_maps_the_metadata(value: str, want: str):
    r = _members(value)
    assert r.returncode == 0, r.stderr
    assert r.stdout == want


@pytest.mark.skipif(shutil.which("bash") is None, reason="needs bash")
@pytest.mark.parametrize("value", ["not-an-address", "a@x.in;$(id)", "a@x.in;none"])
def test_gmail_connect_members_refuses_a_bad_address(value: str):
    r = _members(value)
    assert r.returncode != 0 and r.stdout == ""
    assert "aroh-gmail-connect-members holds" in r.stderr


@pytest.mark.skipif(shutil.which("bash") is None, reason="needs bash")
@pytest.mark.parametrize(("conf", "key"), [
    ("gcp.prod.conf", "aroh-gmail-connect-members=ishaan.pilar@dewin.in;sharat@dewin.in"),
    ("gcp.conf", "aroh-gmail-connect-members=none"),
])
def test_gmail_connect_list_reaches_the_metadata_only_from_the_conf(tmp_path: Path, conf: str, key: str):
    """The test stack names no member, so its key is `none`. Production names
    the list of task 5935. An exported AROH_GMAIL_CONNECT_MEMBERS never
    reaches the metadata. The key is always written, so `none` clears an old
    list (add-metadata removes no key)."""
    bin_dir = _fake_gcloud(tmp_path)
    env = {**os.environ, "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}", "AROH_CONF": conf,
           "AROH_GMAIL_CONNECT_MEMBERS": "someone@evil.example"}
    r = subprocess.run(["bash", str(GCP / "infra.sh"), "plan"], capture_output=True, text=True,
                       encoding="utf-8", env=env, timeout=60)
    assert r.returncode == 0, r.stderr
    out = r.stdout.replace("\\,", ",").replace(r"\;", ";")  # printf %q escapes both
    assert key in out
    assert "evil.example" not in out


def test_the_prod_gmail_list_names_only_dewin_members_and_test_has_none():
    """Task 5935: the live Gmail test is internal. Each listed address is a
    Dewin address, so no customer is on the list before go-live."""
    members = _prod_env()["AROH_GMAIL_CONNECT_MEMBERS"].strip("'\"")
    assert members, "the prod list names the internal testers"
    assert "," not in members
    for addr in members.split(";"):
        assert addr.strip().endswith("@dewin.in"), addr
    assert "AROH_GMAIL_CONNECT_MEMBERS" not in _gcp_env()


def _infra_copy(tmp_path: Path, members: str) -> Path:
    """infra.sh and gcp.conf in *tmp_path*, with a Gmail list added to the conf."""
    d = tmp_path / "gcp"
    d.mkdir()
    shutil.copy(GCP / "infra.sh", d / "infra.sh")
    conf = _read(GCP / "gcp.conf") + f"\nAROH_GMAIL_CONNECT_MEMBERS='{members}'\n"
    (d / "gcp.conf").write_text(conf, encoding="utf-8")
    return d / "infra.sh"


@pytest.mark.skipif(shutil.which("bash") is None, reason="needs bash")
def test_a_gmail_list_with_a_comma_is_refused(tmp_path: Path):
    bin_dir = _fake_gcloud(tmp_path)
    infra = _infra_copy(tmp_path, "a@x.in,b@y.in")
    env = {**os.environ, "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}"}
    r = subprocess.run(["bash", str(infra), "plan"], capture_output=True, text=True,
                       encoding="utf-8", env=env, timeout=60)
    assert r.returncode != 0 and "holds a comma" in r.stderr
    assert not (bin_dir / "calls").exists()


@pytest.mark.skipif(shutil.which("bash") is None, reason="needs bash")
@pytest.mark.parametrize("value", ["Name <a@x.in>", "a@x.in;not-an-address", "a@x.in;$(id)"])
def test_a_gmail_list_with_a_bad_address_is_refused_before_configure(tmp_path: Path, value: str):
    """A typo stops infra.sh on the operator's machine, before any gcloud call,
    and never later at the boot of the VM (task 5935 review)."""
    bin_dir = _fake_gcloud(tmp_path)
    infra = _infra_copy(tmp_path, value)
    env = {**os.environ, "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}"}
    r = subprocess.run(["bash", str(infra), "plan"], capture_output=True, text=True,
                       encoding="utf-8", env=env, timeout=60)
    assert r.returncode != 0 and "which is not an address" in r.stderr
    assert not (bin_dir / "calls").exists()


@pytest.mark.skipif(shutil.which("bash") is None, reason="needs bash")
def test_a_gmail_list_reaches_the_metadata(tmp_path: Path):
    bin_dir = _fake_gcloud(tmp_path)
    infra = _infra_copy(tmp_path, "a@x.in;b@y.in")
    env = {**os.environ, "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}"}
    r = subprocess.run(["bash", str(infra), "plan"], capture_output=True, text=True,
                       encoding="utf-8", env=env, timeout=60)
    assert r.returncode == 0, r.stderr
    out = r.stdout.replace("\\,", ",").replace(r"\;", ";")
    assert "aroh-gmail-connect-members=a@x.in;b@y.in" in out


# ── Task 5952: the AI Router hop ─────────────────────────────────────────────
# A box that is not ACB_ENV=dev has no direct model arm (acb_llm.routed), so
# chat on Aroh needs ROUTER_SERVING_ENABLED and an org key. The metadata key
# aroh-router-serving arms the hop. Only the conf file sets it.


def test_router_hop_template_lines():
    app = _names(_read(ENV / "app.env.template"), commented=False)
    assert app["CUSTOMER_CONSOLE_ORG_KEY"] == "{{secret?:cc-org-key}}"
    assert app["ROUTER_SERVING_ENABLED"] == "{{var:ROUTER_SERVING_ENABLED}}"
    assert app["CUSTOMER_CONSOLE_URL"] == "http://127.0.0.1:8090"
    assert '"cc-org-key:operator"' in _read(GCP / "infra.sh"), "the org key is an operator secret, never generated"
    readme = _read(GCP / "README.md")
    assert "| `cc-org-key` | operator, optional |" in readme
    assert "| `aroh-router-serving` | `off` (always written) |" in readme


def test_router_hop_is_on_only_when_the_metadata_says_on():
    render = _read(GCP / "render_env.sh")
    assert 'router_serving="$(md_key instance/attributes/aroh-router-serving)" || exit 1' in render
    assert ('case "${router_serving:-off}" in on) router_serving=true ;; '
            'off) router_serving=false ;; *) fail') in render
    assert '[ROUTER_SERVING_ENABLED]="$router_serving"' in render
    assert render.index("router_serving=") < render.index("\ndeclare -A var=(")


@pytest.mark.skipif(shutil.which("bash") is None, reason="needs bash")
@pytest.mark.parametrize(("conf", "key"), [
    ("gcp.prod.conf", "aroh-router-serving=on"),
    ("gcp.conf", "aroh-router-serving=off"),
])
def test_router_hop_reaches_the_metadata_only_from_the_conf(tmp_path: Path, conf: str, key: str):
    """Production arms the hop. The test stack does not. An exported
    AROH_ROUTER_SERVING never reaches the metadata, and the key is always
    written, so `off` clears an old `on` (add-metadata removes no key)."""
    bin_dir = _fake_gcloud(tmp_path)
    env = {**os.environ, "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}", "AROH_CONF": conf,
           "AROH_ROUTER_SERVING": "on" if conf == "gcp.conf" else "off"}
    r = subprocess.run(["bash", str(GCP / "infra.sh"), "plan"], capture_output=True, text=True,
                       encoding="utf-8", env=env, timeout=60)
    assert r.returncode == 0, r.stderr
    out = r.stdout.replace("\\,", ",")
    assert key in out
    other = "aroh-router-serving=off" if key.endswith("=on") else "aroh-router-serving=on"
    assert other not in out


# ── CRM and Knowledge for listed orgs only (task 5936) ──────────────────────

DEWIN_ORG = "ecdb2d7b-c865-433b-80ad-ec791f89c422"


def test_crm_and_knowledge_template_lines():
    app = _names(_read(ENV / "app.env.template"), commented=False)
    assert app["CRM_ENABLED"] == "{{var:CRM_ENABLED}}"
    assert app["CRM_ORGS"] == "{{var:CRM_ORGS}}"
    assert app["KNOWLEDGE_ENABLED"] == "{{var:KNOWLEDGE_ENABLED}}"
    assert app["KNOWLEDGE_ORGS"] == "{{var:KNOWLEDGE_ORGS}}"
    assert "KNOWLEDGE_EMBED" not in app, "a vector index spends embed credits: not from this path"
    readme = _read(GCP / "README.md")
    assert "| `aroh-crm-orgs` | `none` (always written) |" in readme
    assert "| `aroh-knowledge-orgs` | `none` (always written) |" in readme


def test_crm_and_knowledge_are_on_only_for_listed_org_ids():
    render = _read(GCP / "render_env.sh")
    assert 'crm_orgs="$(org_ids aroh-crm-orgs)" || exit 1' in render
    assert 'knowledge_orgs="$(org_ids aroh-knowledge-orgs)" || exit 1' in render
    assert 'if [ -n "$crm_orgs" ]; then crm_enabled=true; else crm_enabled=false; fi' in render
    assert 'if [ -n "$knowledge_orgs" ]; then knowledge_enabled=true; else knowledge_enabled=false; fi' in render
    for k, v in (("CRM_ENABLED", "crm_enabled"), ("CRM_ORGS", "crm_orgs"),
                 ("KNOWLEDGE_ENABLED", "knowledge_enabled"), ("KNOWLEDGE_ORGS", "knowledge_orgs")):
        assert f'[{k}]="${v}"' in render
    assert render.index("crm_orgs=") < render.index("\ndeclare -A var=(")
    lib = _read(GCP / "lib.sh")
    assert "org_ids() {" in lib
    assert "[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}" in lib


@pytest.mark.skipif(shutil.which("bash") is None, reason="needs bash")
@pytest.mark.parametrize(("conf", "crm", "kb"), [
    ("gcp.prod.conf", f"aroh-crm-orgs={DEWIN_ORG}", f"aroh-knowledge-orgs={DEWIN_ORG}"),
    ("gcp.conf", "aroh-crm-orgs=none", "aroh-knowledge-orgs=none"),
])
def test_crm_and_knowledge_reach_the_metadata_only_from_the_conf(tmp_path: Path, conf: str, crm: str, kb: str):
    """Production lists Dewin. The test stack lists none. An exported list
    never reaches the metadata, and both keys are always written."""
    bin_dir = _fake_gcloud(tmp_path)
    env = {**os.environ, "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}", "AROH_CONF": conf,
           "AROH_CRM_ORGS": "*", "AROH_KNOWLEDGE_ORGS": "*"}
    r = subprocess.run(["bash", str(GCP / "infra.sh"), "plan"], capture_output=True, text=True,
                       encoding="utf-8", env=env, timeout=60)
    assert r.returncode == 0, r.stderr
    out = r.stdout.replace("\\,", ",")
    assert crm in out
    assert kb in out
    assert "aroh-crm-orgs=*" not in out and "aroh-knowledge-orgs=*" not in out


@pytest.mark.skipif(shutil.which("bash") is None, reason="needs bash")
@pytest.mark.parametrize("bad", ["*", "dewin", DEWIN_ORG.upper(), f"{DEWIN_ORG};*"])
def test_org_ids_refuses_a_star_and_a_typo(tmp_path: Path, bad: str):
    """lib.sh org_ids is the last check before the gateway: "*" would turn CRM
    on for every org of the box."""
    script = (f'set -euo pipefail; AROH_RUN="{tmp_path}"; . "{GCP / "lib.sh"}"; '
              f'md_key() {{ printf "%s" "$BAD"; }}; org_ids aroh-crm-orgs')
    r = subprocess.run(["bash", "-c", script], capture_output=True, text=True, encoding="utf-8",
                       env={**os.environ, "BAD": bad}, timeout=30)
    assert r.returncode != 0
    assert "is not an org id" in (r.stderr + r.stdout)


@pytest.mark.skipif(shutil.which("bash") is None, reason="needs bash")
@pytest.mark.parametrize(("value", "want"), [
    (DEWIN_ORG, DEWIN_ORG),
    (f"{DEWIN_ORG};{DEWIN_ORG[:-1]}0", f"{DEWIN_ORG},{DEWIN_ORG[:-1]}0"),
    ("none", ""),
    ("", ""),
])
def test_org_ids_renders_a_comma_list(tmp_path: Path, value: str, want: str):
    script = (f'set -euo pipefail; AROH_RUN="{tmp_path}"; . "{GCP / "lib.sh"}"; '
              f'md_key() {{ printf "%s" "$VAL"; }}; org_ids aroh-crm-orgs')
    r = subprocess.run(["bash", "-c", script], capture_output=True, text=True, encoding="utf-8",
                       env={**os.environ, "VAL": value}, timeout=30)
    assert r.returncode == 0, r.stderr
    assert r.stdout == want


# ── Task 6209: the Outlook connect ───────────────────────────────────────────
# Two optional operator secrets render MSFT_OAUTH_*. A missing secret renders
# blank, and the gateway then offers no Outlook connect.


def test_outlook_connect_secrets_are_operator_secrets():
    infra = _read(GCP / "infra.sh")
    for sid in ("outlook-oauth-id", "outlook-oauth-secret"):
        assert f'"{sid}:operator"' in infra, f"{sid} must be an operator secret, never generated"
    readme = _read(GCP / "README.md")
    assert "| `outlook-oauth-id` | operator, optional |" in readme
    assert "| `outlook-oauth-secret` | operator, optional |" in readme
    assert "https://app.<base>/api/email/oauth/microsoft/callback" in readme


def test_outlook_connect_readme_names_every_graph_scope():
    # The README tells the person which permissions to add to the Entra app.
    # It must name each scope that the connect asks for, or the consent fails.
    from email_ingestion.providers.outlook import GRAPH_SCOPES

    readme = _read(GCP / "README.md")
    row = next(line for line in readme.splitlines() if line.startswith("| `outlook-oauth-id`"))
    for scope in GRAPH_SCOPES:
        assert f"`{scope.rsplit('/', 1)[-1]}`" in row, scope


def test_outlook_connect_template_lines():
    app = _names(_read(ENV / "app.env.template"), commented=False)
    # The names that the gateway reads (acb_common settings, app_credentials.py).
    assert app["MSFT_OAUTH_CLIENT_ID"] == "{{secret?:outlook-oauth-id}}"
    assert app["MSFT_OAUTH_CLIENT_SECRET"] == "{{secret?:outlook-oauth-secret}}"


def test_outlook_connect_is_on_only_when_the_metadata_says_on():
    render = _read(GCP / "render_env.sh")
    assert 'outlook_connect="$(md_key instance/attributes/aroh-outlook-connect)" || exit 1' in render
    assert ('case "${outlook_connect:-off}" in on) outlook_connect=true ;; '
            'off) outlook_connect=false ;; *) fail') in render
    # OFF pins both secrets blank before any template renders, so a secret in
    # Secret Manager alone never turns Outlook on for every member.
    pin = 'if [ "$outlook_connect" != true ]; then cache[outlook-oauth-id]=""; cache[outlook-oauth-secret]=""; fi'
    assert pin in render
    assert render.index(pin) < render.index('\nrender "$GCP_DIR/env/app.env.template"')
    assert render.index("declare -A cache=()") < render.index(pin)
    # The sync sweep at start runs with either connect on.
    assert '[EMAIL_SYNC_ENABLED]="$email_sync"' in render
    assert ('if [ "$gmail_connect" = true ] || [ "$outlook_connect" = true ]; '
            'then email_sync=true; else email_sync=false; fi') in render
    readme = _read(GCP / "README.md")
    assert "| `aroh-outlook-connect` | `off` (always written) |" in readme


@pytest.mark.skipif(shutil.which("bash") is None, reason="needs bash")
@pytest.mark.parametrize("conf", ["gcp.prod.conf", "gcp.conf"])
def test_outlook_connect_reaches_the_metadata_only_from_the_conf(tmp_path: Path, conf: str):
    """The conf alone sets Outlook: prod is on (task 6336, 2026-12-15) and the
    test stack is off. An exported AROH_OUTLOOK_CONNECT never reaches the
    metadata, and the key is always written."""
    want, other = ("on", "off") if conf == "gcp.prod.conf" else ("off", "on")
    bin_dir = _fake_gcloud(tmp_path)
    env = {**os.environ, "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}", "AROH_CONF": conf,
           "AROH_OUTLOOK_CONNECT": other}
    r = subprocess.run(["bash", str(GCP / "infra.sh"), "plan"], capture_output=True, text=True,
                       encoding="utf-8", env=env, timeout=60)
    assert r.returncode == 0, r.stderr
    out = r.stdout.replace("\\,", ",")
    assert f"aroh-outlook-connect={want}" in out
    assert f"aroh-outlook-connect={other}" not in out
