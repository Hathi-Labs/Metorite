"""AROH-DEMO S7 (task 6286): the Kaveri demo playground on the Aroh test stack.

``deploy/gcp/DEMO_PLAYGROUND.md`` describes it. One metadata key,
``aroh-demo-playground=on``, on a demo stack of the test project:

1. ``render_env.sh`` turns on the flags of the Kaveri org. Production (seed
   mode ``none``) renders as before and reads no new key.
2. ``deploy.sh`` step 8e runs ``scripts/demo_seed/aroh_mfg`` with a cleared
   environment: only the allowed names reach the seed, and its guard passes.
3. The step does nothing unless both gates are on, and it refuses a box that
   is not the test VM.

Every value here is made up. The tests run bash against stubs. Nothing
reaches Google, a database or a gateway.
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
ENV = GCP / "env"
NAME_LINE = re.compile(r"^\s*([A-Z_][A-Z0-9_]*)=(.*)$")

KAVERI_ORG = "b16249a4-af33-5b33-be8a-cf793bb6cadb"
OTHER_ORG = "11111111-2222-4333-8444-555555555555"
# The exact environment of the seed process: the allowed names, and the
# names that bash itself gives each child.
ALLOWED_ENV = {"AROH_DEMO_STACK", "DEMO_DATABASE_URL", "DEMO_GATEWAY_URL", "DEMO_GATEWAY_TOKEN",
               "PATH", "HOME", "LANG", "PYTHONUTF8", "PYTHONIOENCODING", "PYTHONUNBUFFERED"}
BASH_OWN_ENV = {"PWD", "SHLVL", "_"}
FAKE_PASSWORD = "fake-pw-1234"
FAKE_TOKEN = "fake-token-5678"

needs_bash = pytest.mark.skipif(shutil.which("bash") is None or shutil.which("timeout") is None,
                                reason="needs bash and timeout")


# A test that imports a script of deploy/gcp leaves a compiled copy beside it.
def _gcp_files() -> list[Path]:
    return sorted(p for p in GCP.rglob("*") if "__pycache__" not in p.parts)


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


def _code(text: str) -> str:
    return "\n".join(ln for ln in text.splitlines() if not ln.lstrip().startswith("#"))


def _fake_gcloud(tmp_path: Path) -> Path:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    g = bin_dir / "gcloud"
    g.write_text("#!/bin/sh\necho CALLED >> \"$(dirname \"$0\")/calls\"\nexit 1\n", encoding="utf-8")
    g.chmod(g.stat().st_mode | stat.S_IEXEC)
    return bin_dir


def _plan(tmp_path: Path, conf: str) -> str:
    bin_dir = _fake_gcloud(tmp_path)
    env = {**os.environ, "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}", "AROH_CONF": conf,
           "AROH_DEMO_ORG_ID": KAVERI_ORG, "AROH_ROUTER_SERVING": "on"}
    r = subprocess.run(["bash", str(GCP / "infra.sh"), "plan"], capture_output=True, text=True,
                       encoding="utf-8", env=env, timeout=60)
    assert r.returncode == 0, r.stderr
    assert not (bin_dir / "calls").exists(), "plan ran gcloud"
    return r.stdout.replace("\\,", ",").replace(r"\;", ";")


# ── The org id and the settings files ───────────────────────────────────────


def test_the_demo_org_id_is_the_org_id_of_world():
    from scripts.demo_seed.aroh_mfg import world

    assert _names(_read(GCP / "gcp.conf"))["AROH_DEMO_ORG_ID"] == str(world.ORG_ID) == KAVERI_ORG


def test_the_demo_org_id_is_in_gcp_conf_only():
    """One literal. No template, script or production file names it."""
    for p in _gcp_files():
        if p.is_file() and p.suffix != ".md" and p.name != "gcp.conf":
            assert KAVERI_ORG not in _read(p), p.name
    prod = _read(GCP / "gcp.prod.conf")
    assert "AROH_DEMO_ORG_ID" not in prod and "playground" not in prod


def test_no_deploy_file_sets_the_chat_summary_list():
    """ASSISTANT_CHAT_SUMMARY_ORGS spends model credits. Two paths fill it:
    the demo AI switch of task 6305 (tests/unit/test_aroh_demo_ai_wiring.py)
    and the metadata key aroh-chat-summary-orgs of task 6439, through one
    render variable. No other file writes the name."""
    for p in _gcp_files():
        if p.is_file() and p.suffix != ".md" and p.name != "app.env.template":
            assert "ASSISTANT_CHAT_SUMMARY" not in _code(_read(p)), p.name
    app = _names(_read(ENV / "app.env.template"))
    assert app["ASSISTANT_CHAT_SUMMARY_ORGS"] == "{{var:CHAT_SUMMARY_ORGS}}"
    render = _code(_read(GCP / "render_env.sh"))
    assert render.count("chat_summary_orgs=") == 2
    assert 'chat_summary_orgs="$(org_ids aroh-chat-summary-orgs)" || exit 1' in render
    assert 'chat_summary_orgs="$(with_org "$chat_summary_orgs" "$demo_ai_orgs")"' in render
    assert '[CHAT_SUMMARY_ORGS]="$chat_summary_orgs"' in render


def test_playground_template_lines():
    app = _names(_read(ENV / "app.env.template"))
    for name in ("TEAM_CHATS_ORGS", "STUDIO_ORGS", "COMPANY_MAP_ORGS"):
        assert app[name] == "{{var:DEMO_ORGS}}", name
    # Task 6359: the artifact registry is on for every org, not a demo switch.
    assert app["ARTIFACT_REGISTRY_ENABLED"] == "true"
    assert "{{var:DEMO_ON}}" not in _read(ENV / "app.env.template")
    # Task 6359: calendars are on for every org, not a demo switch.
    assert app["CALENDAR_EVENTS"] == "true"
    assert app["CALENDAR_SYNC_READ"] == "*"
    assert "CALENDAR_SYNC_WRITE" not in app
    assert app["ASSISTANT_CHAT_SUMMARY_ORGS"] != "{{var:DEMO_ORGS}}"
    render = _read(GCP / "render_env.sh")
    assert '[DEMO_ORGS]="$demo_org"' in render and '[DEMO_ON]="$demo_on"' in render
    table = render[render.index("\ndeclare -A var=("):render.index(")\n\n# render TEMPLATE")]
    assert "$(" not in table, "a fail inside $(...) of declare -A does not stop the script"
    wb = _names(_read(ENV / "workbench.env.local.template"))
    assert wb["NEXT_PUBLIC_CALENDAR_EVENTS"] == "1"


def test_the_playground_key_is_not_written_by_infra():
    """A person sets it with add-metadata. infra.sh never writes it, so no
    settings file and no production `configure` can turn it on."""
    assert "aroh-demo-playground" not in _read(GCP / "infra.sh")
    doc = _read(GCP / "DEMO_PLAYGROUND.md")
    assert "| `aroh-demo-playground` | not set (off) |" in doc
    assert ("gcloud compute instances add-metadata aroh-app-test --project metorite-513907 "
            "--metadata aroh-demo-playground=on") in doc
    for word in ("Step 8e of `deploy.sh`", "ASSISTANT_CHAT_SUMMARY_ORGS", "# AROH_ROUTER_SERVING=on",
                 "tests/unit/test_gcp_demo_playground.py", "a redeploy is the reset"):
        assert word in doc, word


@needs_bash
def test_the_router_stays_off_on_the_test_stack(tmp_path: Path):
    """Prepared, not armed: it waits on the decision on the model key. An
    exported AROH_ROUTER_SERVING never reaches the metadata."""
    assert "AROH_ROUTER_SERVING" not in _names(_read(GCP / "gcp.conf"))
    assert "# AROH_ROUTER_SERVING=on" in _read(GCP / "gcp.conf")
    out = _plan(tmp_path, "gcp.conf")
    assert "aroh-router-serving=off" in out and "aroh-router-serving=on" not in out
    assert "aroh-crm-orgs=none" in out and "aroh-knowledge-orgs=none" in out
    assert KAVERI_ORG not in out and "playground" not in out


@needs_bash
def test_the_prod_plan_names_no_playground(tmp_path: Path):
    out = _plan(tmp_path, "gcp.prod.conf")
    assert KAVERI_ORG not in out and "playground" not in out


# ── The render of the flags ─────────────────────────────────────────────────


def _render_block() -> str:
    render = _read(GCP / "render_env.sh")
    return render[render.index("# The Kaveri demo playground (AROH-DEMO S7"):render.index('label="$(deployment_label)"')]


def _render(tmp_path: Path, seed: str, play: str, crm: str, kb: str,
            vm: str = "aroh-app-test", prod_play: str | None = None, project: str = "metorite-513907",
            acb_env: str = "staging", boxwide: str = "") -> subprocess.CompletedProcess[str]:
    script = tmp_path / "render.sh"
    script.write_text(
        "set -euo pipefail\n"
        f". '{(GCP / 'gcp.conf').as_posix()}'\n"
        "fail() { printf 'FAIL %s\\n' \"$*\" >&2; exit 1; }\n"
        "note() { printf 'NOTE %s\\n' \"$*\" >&2; }\n"
        f"md_key() {{ printf '%s\\n' \"$1\" >> '{(tmp_path / 'md_calls').as_posix()}'; case \"$1\" in\n"
        "  instance/name) printf '%s' \"$VM\" ;;\n"
        "  project/project-id) printf '%s' \"$PROJECT\" ;;\n"
        "  instance/attributes/aroh-demo-playground-prod) printf '%s' \"$PROD_PLAY\" ;;\n"
        "  instance/attributes/aroh-demo-prod-boxwide) printf '%s' \"$BOXWIDE\" ;;\n"
        "  *) printf '%s' \"$PLAY\" ;;\n"
        "  esac; }\n"
        "acb_env() { printf '%s' \"$ACBENV\"; }\n"
        "org_ids() { case \"$1\" in aroh-crm-orgs) printf '%s' \"$CRM\" ;; aroh-knowledge-orgs) printf '%s' \"$KB\" ;; esac; }\n"
        "org_aliases() { printf ''; }\n"  # task 6417
        f"seed='{seed}'\n"
        + _render_block()
        + "printf 'crm=%s|%s\\nkb=%s|%s\\ndemo=%s|%s\\n' \"$crm_orgs\" \"$crm_enabled\" "
          "\"$knowledge_orgs\" \"$knowledge_enabled\" \"$demo_org\" \"$demo_on\"\n",
        encoding="utf-8", newline="\n",
    )
    return subprocess.run(["bash", script.as_posix()], capture_output=True, text=True, encoding="utf-8",
                          env={**os.environ, "PLAY": play, "CRM": crm, "KB": kb, "VM": vm,
                               "PROD_PLAY": play if prod_play is None else prod_play,
                               "PROJECT": project, "ACBENV": acb_env, "BOXWIDE": boxwide}, timeout=30)


@needs_bash
@pytest.mark.parametrize("prod_play", ["", "off", "ON", " on", "on ", "on\n", "yes"])
def test_production_renders_as_before(tmp_path: Path, prod_play: str):
    """Seed mode none: the test key is never read. The production key that is
    not exactly `on` changes nothing: the lists of the metadata pass unchanged,
    and each new line renders the default of the gateway (S11)."""
    r = _render(tmp_path, "none", "on", OTHER_ORG, OTHER_ORG, vm="aroh-prod-1", project="aroh-prod",
                acb_env="prod", prod_play=prod_play)
    assert r.returncode == 0, r.stderr
    assert r.stdout.splitlines() == [f"crm={OTHER_ORG}|true", f"kb={OTHER_ORG}|true", "demo=|false"]
    assert _read(tmp_path / "md_calls").split() == ["instance/attributes/aroh-demo-playground-prod"]


@needs_bash
@pytest.mark.parametrize("play", ["", "off", "ON", " on", "on ", "on\n", "yes", "none"])
def test_the_flags_are_off_unless_the_key_is_exactly_on(tmp_path: Path, play: str):
    r = _render(tmp_path, "demo", play, "", "")
    assert r.returncode == 0, r.stderr
    assert r.stdout.splitlines() == ["crm=|false", "kb=|false", "demo=|false"]
    assert _read(tmp_path / "md_calls").split() == ["instance/attributes/aroh-demo-playground"]


@needs_bash
@pytest.mark.parametrize(("crm", "kb", "want_crm", "want_kb"), [
    ("", "", KAVERI_ORG, KAVERI_ORG),
    # The ids of the metadata stay, and Kaveri goes in once.
    (OTHER_ORG, KAVERI_ORG, f"{OTHER_ORG},{KAVERI_ORG}", KAVERI_ORG),
    (f"{KAVERI_ORG},{OTHER_ORG}", OTHER_ORG, f"{KAVERI_ORG},{OTHER_ORG}", f"{OTHER_ORG},{KAVERI_ORG}"),
])
def test_the_playground_adds_kaveri_once(tmp_path: Path, crm: str, kb: str, want_crm: str, want_kb: str):
    r = _render(tmp_path, "demo", "on", crm, kb)
    assert r.returncode == 0, r.stderr
    assert r.stdout.splitlines() == [f"crm={want_crm}|true", f"kb={want_kb}|true", f"demo={KAVERI_ORG}|true"]


# ── Step 8e of deploy.sh ────────────────────────────────────────────────────


def _step() -> str:
    deploy = _read(GCP / "deploy.sh")
    return deploy[deploy.index("# ── 8e. The Kaveri demo playground"):deploy.index("# ── 8c. The first organization")]


def test_deploy_holds_no_env_i():
    """env -i puts each value on a command line, so deploy.sh never uses it."""
    assert "env -i" not in _read(GCP / "deploy.sh")


def test_step_8e_sits_after_the_first_seed_and_outside_step_8d():
    deploy = _read(GCP / "deploy.sh")
    step = deploy.index("# ── 8e. The Kaveri demo playground")
    for earlier in ("wait_ready acb-gateway http://127.0.0.1:8080/health", "wait_up acb-workbench",
                    "uv run python scripts/demo_seed/seed_demo.py"):
        assert deploy.index(earlier) < step, earlier
    assert step < deploy.index("# ── 8c.") < deploy.index("# ── 8d.") < deploy.index("AROH-DEPLOYED sha=")
    body = _step()
    assert "python -m scripts.demo_seed.aroh_mfg.run" in body and "--local" not in body
    first_run = body.index("socat ")
    for gate in ('if [ "$SEED" != demo ]; then', "md_key instance/attributes/aroh-demo-playground",
                 'if [ "$playground" != on ]; then', '[ "$vm_name" = aroh-app-test ]',
                 '[ "$vm_project" = "$AROH_DEMO_PROJECT" ]', '[ "$vm_env" != prod ]', "*aroh.si*|*metorite.com*"):
        assert body.index(gate) < first_run, gate
    assert "gcp.prod.conf" not in _code(body)
    # The clearing comes after the secrets are read, and right before the exec.
    clear = body.index("for v in $(compgen -e); do unset")
    assert body.index("export_names") < clear < body.index("exec timeout")


def _run_step(tmp_path: Path, *, seed: str = "demo", play: str = "on", vm: str = "aroh-app-test",
              project: str = "metorite-513907", acb_env: str = "staging",
              app_url: str = "https://app.10-0-0-1.sslip.io", rc: int = 0, prod_play: str = "",
              owner: str = "") -> subprocess.CompletedProcess[str]:
    app = tmp_path / "app"
    app.mkdir()
    (app / ".env").write_text(
        f"PGHOST=10.1.2.3\nPGPORT=5432\nPGUSER=acb\nPGPASSWORD={FAKE_PASSWORD}\nPOSTGRES_DB=acb\n"
        "PGSSLMODE=verify-ca\nPGSSLROOTCERT=/etc/aroh/sql-server-ca.pem\n"
        f"GATEWAY_INTERNAL_TOKEN={FAKE_TOKEN}\nHTTPS_PROXY=http://10.9.9.9:3128\n",
        encoding="utf-8", newline="\n")
    # The stand-in for uv: it dumps its environment, then prints a database
    # URL with the password, as a failed connect would.
    uv = tmp_path / "uv"
    uv.write_text(
        "#!/bin/bash\n"
        f"pwd > '{tmp_path.as_posix()}/cwd'\n"
        f"printf '%s\\n' \"$*\" > '{tmp_path.as_posix()}/args'\n"
        f"env -0 > '{tmp_path.as_posix()}/env'\n"
        f"echo 'connect to postgresql://acb:{FAKE_PASSWORD}@127.0.0.1:15433/acb failed'\n"
        f"exit {rc}\n", encoding="utf-8", newline="\n")
    uv.chmod(uv.stat().st_mode | stat.S_IEXEC)
    t = tmp_path.as_posix()
    script = tmp_path / "step.sh"
    script.write_text(
        "set -euo pipefail\n"
        f"AROH_RUN='{t}' APP='{app.as_posix()}' GCP_DIR='{GCP.as_posix()}'\n"
        f"SEED='{seed}' APP_URL='{app_url}' API_URL='{app_url.replace('app.', 'api.', 1)}'\n"
        "AROH_DEMO_PROJECT=metorite-513907\n"
        "say() { :; }\nnote() { printf 'NOTE %s\\n' \"$*\"; }\n"
        "fail() { printf 'FAIL %s\\n' \"$*\" >&2; exit 1; }\n"
        f"md_key() {{ printf '%s\\n' \"$1\" >> '{t}/md_calls'; case \"$1\" in\n"
        "  instance/attributes/aroh-demo-playground) printf '%s' \"$PLAY\" ;;\n"
        "  instance/attributes/aroh-demo-playground-prod) printf '%s' \"$PROD_PLAY\" ;;\n"
        "  instance/attributes/aroh-demo-prod-owner) printf '%s' \"$OWNER\" ;;\n"
        f"  instance/name) printf '%s' '{vm}' ;;\n"
        f"  project/project-id) printf '%s' '{project}' ;;\n"
        "  esac; }\n"
        f"acb_env() {{ printf '%s' '{acb_env}'; }}\n"
        "sql_host() { printf '10.1.2.3'; }\n"
        f"socat() {{ echo socat >> '{t}/socat_calls'; exec sleep 30; }}\n"
        f"as_acb() {{ echo as_acb >> '{t}/acb_calls'; \"$@\"; }}\n"
        + _step().replace("/home/acb/.local/bin/uv", uv.as_posix())
        + "\necho THE-DEPLOY-GOES-ON\n",
        encoding="utf-8", newline="\n",
    )
    # A DIRTY deploy shell: none of this may reach the seed.
    env = {**os.environ, "PLAY": play, "PROD_PLAY": prod_play, "OWNER": owner,
           "PGHOST": "10.1.2.3", "PGHOSTADDR": "10.1.2.3", "PGSERVICE": "x",
           "HTTPS_PROXY": "http://10.9.9.9:3128", "http_proxy": "http://10.9.9.9:3128",
           "ALL_PROXY": "socks5://10.9.9.9:1080", "APP_URL": "https://app.aroh.si",
           "OTHER_URL": "https://api.metorite.com", "SUDO_COMMAND": "/bin/bash -c seed",
           "SUDO_USER": "root", "PGPASSWORD": "leaked-from-parent"}
    return subprocess.run(["bash", script.as_posix()], capture_output=True, text=True,
                          encoding="utf-8", timeout=120, env=env)


def _seen_env(tmp_path: Path) -> dict[str, str]:
    return dict(item.split("=", 1) for item in _read(tmp_path / "env").split("\0") if item)


@needs_bash
def test_step_8e_gives_the_seed_only_the_allowed_names(tmp_path: Path):
    r = _run_step(tmp_path)
    assert r.returncode == 0, r.stderr
    assert f"AROH-DEMO org={KAVERI_ORG} state=seeded" in r.stdout.splitlines()
    assert "THE-DEPLOY-GOES-ON" in r.stdout
    assert Path(_read(tmp_path / "cwd").strip()).resolve() == (tmp_path / "app").resolve()
    assert _read(tmp_path / "args").strip() == "run python -m scripts.demo_seed.aroh_mfg.run"
    seen = _seen_env(tmp_path)
    # Exactly the allowed names, and bash's own. Nothing else.
    assert set(seen) == ALLOWED_ENV | BASH_OWN_ENV, sorted(set(seen) ^ (ALLOWED_ENV | BASH_OWN_ENV))
    assert not [k for k in seen if k.startswith(("PG", "SUDO_")) or k.upper().endswith("_PROXY")]
    assert not [v for v in seen.values() if "aroh.si" in v or "metorite.com" in v]
    assert seen["AROH_DEMO_STACK"] == "aroh-app-test"
    assert seen["PATH"] == "/home/acb/.local/bin:/usr/local/bin:/usr/bin:/bin"
    assert seen["HOME"] == "/home/acb" and seen["LANG"] == "C.UTF-8"
    assert seen["PYTHONUTF8"] == "1" and seen["PYTHONIOENCODING"] == "utf-8"
    assert seen["PYTHONUNBUFFERED"] == "1", "the seed lines reach the console as they come"
    assert seen["DEMO_GATEWAY_URL"] == "http://127.0.0.1:8080"
    assert seen["DEMO_GATEWAY_TOKEN"] == FAKE_TOKEN
    assert seen["DEMO_DATABASE_URL"] == (
        f"postgresql://acb:{FAKE_PASSWORD}@127.0.0.1:15433/acb"
        "?sslmode=verify-ca&sslrootcert=/etc/aroh/sql-server-ca.pem")
    # The guard of the seed takes this environment.
    from scripts.demo_seed.aroh_mfg import guard

    guard.check_env(seen, health=lambda url: {"env": "staging"})
    # No secret reaches the log.
    out = r.stdout + r.stderr
    assert FAKE_PASSWORD not in out and FAKE_TOKEN not in out
    assert "postgresql://***@127.0.0.1:15433/acb" in out


@needs_bash
def test_step_8e_reports_a_failed_seed_and_the_deploy_goes_on(tmp_path: Path):
    """Task 6336: a failed seed never stops the deploy. Once signups exist,
    the production guard refuses a re-seed, and a stop skipped every later
    step (the signup mirror, the Console row, the evidence)."""
    r = _run_step(tmp_path, rc=3)
    assert f"AROH-DEMO org={KAVERI_ORG} state=failed rc=3" in r.stdout.splitlines()
    assert "8e: the Kaveri demo seed failed (exit 3). The deploy goes on." in r.stdout
    assert "THE-DEPLOY-GOES-ON" in r.stdout
    assert FAKE_PASSWORD not in r.stdout + r.stderr


def _assert_no_op(tmp_path: Path, r: subprocess.CompletedProcess[str]) -> None:
    assert r.returncode == 0, r.stderr
    assert "AROH-DEMO org=none state=skipped" in r.stdout.splitlines()
    assert "THE-DEPLOY-GOES-ON" in r.stdout
    for f in ("args", "env", "acb_calls", "socat_calls"):
        assert not (tmp_path / f).exists(), f"{f}: the step read a secret, started a forward or ran the seed"


@needs_bash
@pytest.mark.parametrize("play", ["", "off", "ON", " on", "on\n", "on ", "yes"])
def test_step_8e_is_a_no_op_unless_the_key_is_exactly_on(tmp_path: Path, play: str):
    r = _run_step(tmp_path, play=play)
    _assert_no_op(tmp_path, r)
    assert _read(tmp_path / "md_calls").split() == ["instance/attributes/aroh-demo-playground"]


@needs_bash
def test_step_8e_is_a_no_op_without_the_demo_seed(tmp_path: Path):
    """Seed mode none (production) with only the TEST key on: the step reads
    the production key alone, and it is not set. The test key is not read."""
    r = _run_step(tmp_path, seed="none", play="on", vm="aroh-prod-1", project="aroh-prod",
                  acb_env="prod", app_url="https://app.aroh.si")
    _assert_no_op(tmp_path, r)
    assert _read(tmp_path / "md_calls").split() == ["instance/attributes/aroh-demo-playground-prod"]


@needs_bash
@pytest.mark.parametrize(("kw", "why"), [
    ({"vm": "aroh-prod-1"}, "not the test VM aroh-app-test"),
    ({"vm": "aroh-app-test-2"}, "not the test VM aroh-app-test"),
    ({"project": "aroh-prod"}, "not metorite-513907"),
    ({"acb_env": "prod"}, "ACB_ENV=prod"),
    ({"app_url": "https://app.aroh.si"}, "serves a production host"),
    ({"app_url": "https://app.metorite.com"}, "serves a production host"),
])
def test_step_8e_refuses_a_box_that_is_not_the_test_vm(tmp_path: Path, kw: dict, why: str):
    r = _run_step(tmp_path, **kw)
    assert r.returncode != 0
    assert why in r.stderr
    for f in ("args", "acb_calls", "socat_calls"):
        assert not (tmp_path / f).exists(), f
    assert "state=seeded" not in r.stdout


# ── P3 fix round: the VM check of the render, and the live log ──────────────


@needs_bash
@pytest.mark.parametrize("vm", ["aroh-app-test-2", "aroh-prod-1", ""])
def test_a_second_vm_renders_the_playground_off(tmp_path: Path, vm: str):
    """A second VM in the test project with aroh-seed=demo and the key on
    gets blank lists and false switches, and a note."""
    r = _render(tmp_path, "demo", "on", "", "", vm=vm)
    assert r.returncode == 0, r.stderr
    assert r.stdout.splitlines() == ["crm=|false", "kb=|false", "demo=|false"]
    assert "NOTE no playground flags: this VM is" in r.stderr


@needs_bash
@pytest.mark.parametrize("vm", ["aroh-app-test", "aroh-app-test-2", "aroh-prod-1", ""])
def test_the_render_and_step_8e_agree_on_the_vm(tmp_path: Path, vm: str):
    """The flags are on exactly when step 8e seeds: the same VM check."""
    (tmp_path / "r").mkdir()
    (tmp_path / "d").mkdir()
    render = _render(tmp_path / "r", "demo", "on", "", "", vm=vm)
    assert render.returncode == 0, render.stderr
    flags_on = render.stdout.splitlines()[-1] == f"demo={KAVERI_ORG}|true"
    step = _run_step(tmp_path / "d", vm=vm)
    seeded = step.returncode == 0 and f"AROH-DEMO org={KAVERI_ORG} state=seeded" in step.stdout.splitlines()
    assert flags_on == seeded == (vm == "aroh-app-test")


def test_the_log_pipe_is_unbuffered():
    body = _code(_step())
    assert "| sed -u -E 's#://[^@[:space:]]*@#://***@#g' || demo_rc=$?" in body
    assert "PYTHONUNBUFFERED=1" in body
    doc = _read(GCP / "DEMO_PLAYGROUND.md")
    assert "--metadata aroh-demo-playground=off" in doc and "The recovery." in doc


# ── CRM_ENABLED from the render, with the real org_ids of lib.sh ────────────


def _render_crm(tmp_path: Path, *, seed: str, play: str, vm: str, crm: str) -> dict[str, str]:
    """The playground block of render_env.sh, with lib.sh's own org_ids. Only
    md_key is a stub: it answers the metadata keys."""
    script = tmp_path / "render_crm.sh"
    script.write_text(
        "set -euo pipefail\n"
        f"AROH_RUN='{tmp_path.as_posix()}'\n"
        f". '{(GCP / 'lib.sh').as_posix()}'\n"
        f". '{(GCP / 'gcp.conf').as_posix()}'\n"
        "note() { printf 'NOTE %s\\n' \"$*\" >&2; }\n"
        "md_key() { case \"$1\" in\n"
        "  instance/name) printf '%s' \"$VM\" ;;\n"
        "  instance/attributes/aroh-demo-playground) printf '%s' \"$PLAY\" ;;\n"
        "  instance/attributes/aroh-crm-orgs) printf '%s' \"$CRM\" ;;\n"
        "  instance/attributes/aroh-knowledge-orgs) printf none ;;\n"
        "  esac; }\n"
        f"seed='{seed}'\n"
        + _render_block()
        + "printf 'CRM_ENABLED=%s\\nCRM_ORGS=%s\\nKNOWLEDGE_ENABLED=%s\\nKNOWLEDGE_ORGS=%s\\n' "
          "\"$crm_enabled\" \"$crm_orgs\" \"$knowledge_enabled\" \"$knowledge_orgs\"\n",
        encoding="utf-8", newline="\n",
    )
    r = subprocess.run(["bash", script.as_posix()], capture_output=True, text=True, encoding="utf-8",
                       env={**os.environ, "PLAY": play, "VM": vm, "CRM": crm}, timeout=30)
    assert r.returncode == 0, r.stderr
    return dict(line.split("=", 1) for line in r.stdout.splitlines())


@needs_bash
def test_crm_enabled_with_the_playground_and_no_crm_list(tmp_path: Path):
    out = _render_crm(tmp_path, seed="demo", play="on", vm="aroh-app-test", crm="none")
    assert out["CRM_ENABLED"] == "true" and out["CRM_ORGS"] == KAVERI_ORG
    assert out["KNOWLEDGE_ENABLED"] == "true" and out["KNOWLEDGE_ORGS"] == KAVERI_ORG


@needs_bash
def test_crm_enabled_keeps_the_listed_org_and_adds_kaveri_once(tmp_path: Path):
    out = _render_crm(tmp_path, seed="demo", play="on", vm="aroh-app-test", crm=OTHER_ORG)
    assert out["CRM_ENABLED"] == "true"
    orgs = out["CRM_ORGS"].split(",")
    assert orgs == [OTHER_ORG, KAVERI_ORG] and orgs.count(KAVERI_ORG) == 1


@needs_bash
@pytest.mark.parametrize(("seed", "play", "vm"), [
    ("demo", "off", "aroh-app-test"),
    ("demo", "on", "aroh-app-test-2"),
    ("none", "on", "aroh-app-test"),
])
def test_crm_stays_off_without_the_playground(tmp_path: Path, seed: str, play: str, vm: str):
    out = _render_crm(tmp_path, seed=seed, play=play, vm=vm, crm="none")
    assert out["CRM_ENABLED"] == "false" and out["CRM_ORGS"] == ""
    assert out["KNOWLEDGE_ENABLED"] == "false" and out["KNOWLEDGE_ORGS"] == ""


# ── S11 (task 6309): the production path ────────────────────────────────────

PROD_OWNER = "kaveri.owner@owner.example"
PROD_KW = {"seed": "none", "vm": "aroh-prod-1", "project": "aroh-prod", "acb_env": "prod",
           "app_url": "https://app.aroh.si", "prod_play": "on", "owner": PROD_OWNER}


@needs_bash
def test_step_8e_runs_the_production_path_with_the_pair_and_the_owner(tmp_path: Path):
    r = _run_step(tmp_path, play="", **PROD_KW)
    assert r.returncode == 0, r.stderr
    assert f"AROH-DEMO org={KAVERI_ORG} state=seeded" in r.stdout.splitlines()
    seen = _seen_env(tmp_path)
    want = ALLOWED_ENV | {"AROH_DEMO_PROD", "AROH_DEMO_OWNER_EMAIL"}
    assert set(seen) == want | BASH_OWN_ENV, sorted(set(seen) ^ (want | BASH_OWN_ENV))
    assert seen["AROH_DEMO_STACK"] == seen["AROH_DEMO_PROD"] == "aroh-prod-1"
    assert seen["AROH_DEMO_OWNER_EMAIL"] == PROD_OWNER
    assert not [k for k in seen if k.startswith(("PG", "SUDO_")) or k.upper().endswith("_PROXY")]
    # The test key is never read on the production path.
    assert "instance/attributes/aroh-demo-playground" not in _read(tmp_path / "md_calls").split()
    from scripts.demo_seed.aroh_mfg import guard

    guard.check_env(seen, health=lambda url: {"env": "prod"})
    assert guard.is_prod(seen)


@needs_bash
def test_step_8e_test_path_never_gets_the_production_names(tmp_path: Path):
    """The test VM with BOTH keys on: the test path, and no production name."""
    r = _run_step(tmp_path, prod_play="on", owner=PROD_OWNER)
    assert r.returncode == 0, r.stderr
    seen = _seen_env(tmp_path)
    assert "AROH_DEMO_PROD" not in seen and "AROH_DEMO_OWNER_EMAIL" not in seen
    assert seen["AROH_DEMO_STACK"] == "aroh-app-test"
    assert "instance/attributes/aroh-demo-playground-prod" not in _read(tmp_path / "md_calls").split()


@needs_bash
@pytest.mark.parametrize("prod_play", ["", "off", "ON", " on", "on ", "on\n", "yes"])
def test_step_8e_production_is_a_no_op_unless_its_key_is_exactly_on(tmp_path: Path, prod_play: str):
    r = _run_step(tmp_path, play="on", **{**PROD_KW, "prod_play": prod_play})
    _assert_no_op(tmp_path, r)
    assert _read(tmp_path / "md_calls").split() == ["instance/attributes/aroh-demo-playground-prod"]


@needs_bash
@pytest.mark.parametrize(("kw", "why"), [
    ({"owner": ""}, "8e: AROH_DEMO_PROD_OWNER is not set"),
    ({"owner": "not an address"}, "aroh-demo-prod-owner is not an address"),
    ({"vm": "aroh-prod-2"}, "not aroh-prod-1"),
    ({"vm": "aroh-app-test"}, "not aroh-prod-1"),
    ({"project": "metorite-513907"}, "not aroh-prod"),
    ({"acb_env": "staging"}, "not prod"),
])
def test_step_8e_production_refuses_a_wrong_box_or_no_owner(tmp_path: Path, kw: dict, why: str):
    r = _run_step(tmp_path, **{**PROD_KW, **kw})
    assert r.returncode != 0
    assert why in r.stderr
    for f in ("args", "acb_calls", "socat_calls"):
        assert not (tmp_path / f).exists(), f
    assert "state=seeded" not in r.stdout


@needs_bash
def test_production_renders_the_kaveri_flags_with_its_own_key(tmp_path: Path):
    r = _render(tmp_path, "none", "", OTHER_ORG, "", vm="aroh-prod-1", project="aroh-prod",
                acb_env="prod", prod_play="on")
    assert r.returncode == 0, r.stderr
    # No boxwide key: the two box switches stay off (demo_on false).
    assert r.stdout.splitlines() == [f"crm={OTHER_ORG},{KAVERI_ORG}|true", f"kb={KAVERI_ORG}|true",
                                     f"demo={KAVERI_ORG}|false"]
    calls = _read(tmp_path / "md_calls").split()
    assert "instance/attributes/aroh-demo-playground" not in calls
    assert "instance/attributes/aroh-demo-prod-boxwide" in calls


@needs_bash
@pytest.mark.parametrize(("vm", "project", "acb_env"), [
    ("aroh-prod-2", "aroh-prod", "prod"), ("aroh-app-test", "aroh-prod", "prod"),
    ("aroh-prod-1", "metorite-513907", "prod"), ("aroh-prod-1", "aroh-prod", "staging"),
])
def test_production_key_on_a_wrong_box_renders_off(tmp_path: Path, vm: str, project: str, acb_env: str):
    r = _render(tmp_path, "none", "", "", "", vm=vm, project=project, acb_env=acb_env, prod_play="on")
    assert r.returncode == 0, r.stderr
    assert r.stdout.splitlines() == ["crm=|false", "kb=|false", "demo=|false"]
    assert "NOTE no playground flags" in r.stderr


@needs_bash
def test_the_test_path_ignores_the_production_key(tmp_path: Path):
    """Seed mode demo with only the PRODUCTION key on: everything off."""
    r = _render(tmp_path, "demo", "", "", "", prod_play="on")
    assert r.returncode == 0, r.stderr
    assert r.stdout.splitlines() == ["crm=|false", "kb=|false", "demo=|false"]
    assert _read(tmp_path / "md_calls").split() == ["instance/attributes/aroh-demo-playground"]


def _render_app(tmp_path: Path, *, prod_play: str, ai: str = "vertex", boxwide: str = "",
                chat: str = "") -> dict[str, str]:
    """The whole app.env of production, through the S10 harness, with
    AROH_DEMO_AI forced on: the production path must never read it."""
    from tests.unit import test_aroh_demo_ai_wiring as ai_wiring

    code = ai_wiring._render_code()
    out = tmp_path / "out"
    out.mkdir()
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    script = tmp_path / "render_app.sh"
    script.write_text(
        "set -euo pipefail\n"
        f". '{(GCP / 'lib.sh').as_posix()}'\n"
        f"GCP_DIR='{GCP.as_posix()}'\n"
        f". '{(GCP / 'gcp.conf').as_posix()}'\n"
        f"AROH_RUN='{run_dir.as_posix()}'\n"
        f"AROH_DEMO_AI='{ai}'\n"
        "fail() { printf 'FAIL %s\\n' \"$*\" >&2; exit 1; }\n"
        "note() { printf 'NOTE %s\\n' \"$*\" >&2; }\n"
        'as_acb() { "$@"; }\n'
        "md_key() { case \"$1\" in instance/name) printf aroh-prod-1 ;; project/project-id) printf aroh-prod ;;\n"
        "  instance/attributes/aroh-demo-playground-prod) printf '%s' \"$PROD_PLAY\" ;;\n"
        "  instance/attributes/aroh-demo-prod-boxwide) printf '%s' \"$BOXWIDE\" ;;\n"
        "  instance/attributes/aroh-demo-playground) printf on ;; esac; }\n"
        # Task 6439: only the chat summary key has a value.
        "org_ids() { case \"$1\" in aroh-chat-summary-orgs) printf '%s' \"$CHAT\" ;; esac; }\n"
        "org_aliases() { printf ''; }\n"  # task 6417
        "deployment_label() { printf 'aroh-prod'; }\n"
        "acb_env() { printf 'prod'; }\n"
        "declare -A cache=()\n"
        'missing=""\n'
        "load() { cache[$1]=\"fake-$1\"; }\n"
        "prefix=aroh-prod base=example.test sql_ip=10.44.0.10 sslmode=verify-ca\n"
        "demo_email=owner@example.test email_otp=false ms_verified=false gmail_connect=false gmail_members=''\n"
        # Task 6336: the sign-up block runs above the extracted code. Sign-up
        # is off and never was (no marker in the temp AROH_ETC).
        "self_signup=false signup_key=false signup_db=no\n"
        f"AROH_ETC='{run_dir.as_posix()}'\n"
        "email_sync=false router_serving=true\n"
        "seed=none\n"
        + code
        + f"\nrender \"$GCP_DIR/env/app.env.template\" '{(out / 'app.env').as_posix()}'\n",
        encoding="utf-8", newline="\n")
    r = subprocess.run(["bash", script.as_posix()], capture_output=True, text=True, encoding="utf-8",
                       env={**os.environ, "PROD_PLAY": prod_play, "BOXWIDE": boxwide, "CHAT": chat}, timeout=60)
    assert r.returncode == 0, r.stderr
    return _names(_read(out / "app.env"))


# Task 6359: CALENDAR_EVENTS and ARTIFACT_REGISTRY_ENABLED left the box
# switches. Both are on for every org, so no line follows the boxwide key.
BOX_SWITCHES = ()
EVERY_ORG = ("ARTIFACT_REGISTRY_ENABLED", "CALENDAR_EVENTS")
AI_LINES = ("ASSISTANT_PROFILE_ENABLED", "ASSISTANT_PROFILE_ORGS", "ASSISTANT_CHAT_SUMMARY_ORGS",
            "EMAIL_INSIGHTS", "EMAIL_INSIGHTS_ORGS", "JOB_QUEUE")


@needs_bash
def test_production_app_env_off_is_value_equal_and_on_never_has_ai(tmp_path: Path):
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    (tmp_path / "c").mkdir()
    unset = _render_app(tmp_path / "a", prod_play="")
    off = _render_app(tmp_path / "b", prod_play="off")
    on = _render_app(tmp_path / "c", prod_play="on")
    # Not exactly on: the same file, and every Kaveri line is the gateway default.
    assert off == unset
    for name in ("TEAM_CHATS_ORGS", "STUDIO_ORGS", "COMPANY_MAP_ORGS", "CRM_ORGS", "KNOWLEDGE_ORGS"):
        assert unset[name] == "", name
    for name in ("CRM_ENABLED", "KNOWLEDGE_ENABLED"):
        assert unset[name] == "false", name
    for name in EVERY_ORG:
        assert unset[name] == on[name] == "true", name
    # Task 6359: calendars render on, with or without the demo keys.
    assert unset["CALENDAR_EVENTS"] == on["CALENDAR_EVENTS"] == "true"
    assert unset["CALENDAR_SYNC_READ"] == on["CALENDAR_SYNC_READ"] == "*"
    # On: the same Kaveri lines as the test path, and only those. With no
    # boxwide key, the two box switches stay as main renders them.
    for name in ("TEAM_CHATS_ORGS", "STUDIO_ORGS", "COMPANY_MAP_ORGS", "CRM_ORGS", "KNOWLEDGE_ORGS"):
        assert on[name] == KAVERI_ORG, name
    for name in ("CRM_ENABLED", "KNOWLEDGE_ENABLED"):
        assert on[name] == "true", name
    for name in BOX_SWITCHES:
        assert on[name] == unset[name] == "false", name
    changed = {k for k in on if on[k] != unset.get(k)}
    assert changed == {"TEAM_CHATS_ORGS", "STUDIO_ORGS", "COMPANY_MAP_ORGS", "CRM_ORGS", "KNOWLEDGE_ORGS",
                       "CRM_ENABLED", "KNOWLEDGE_ENABLED"}
    # AROH_DEMO_AI=vertex in the harness, and still no AI line on production.
    for env in (unset, on):
        for name in AI_LINES:
            assert env[name] in ("", "false"), name
        assert env.get("VERTEX_PROJECT", "") == ""
    assert KAVERI_ORG not in on["ASSISTANT_CHAT_SUMMARY_ORGS"] + on["EMAIL_INSIGHTS_ORGS"]


@needs_bash
def test_the_prod_owner_goes_to_the_metadata_only_when_set(tmp_path: Path):
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    out = _plan(tmp_path / "a", "gcp.prod.conf")
    assert "aroh-demo-prod-owner" not in out
    assert "AROH_DEMO_PROD_OWNER" not in _names(_read(GCP / "gcp.prod.conf"))
    assert "# AROH_DEMO_PROD_OWNER=" in _read(GCP / "gcp.prod.conf")
    assert "aroh-demo-playground-prod" not in _read(GCP / "infra.sh")


# ── S11 follow-up: the box switches need aroh-demo-prod-boxwide ────────────


@needs_bash
def test_prod_boxwide_on_with_the_demo_key_changes_no_line(tmp_path: Path):
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    base = _render_app(tmp_path / "a", prod_play="on")
    wide = _render_app(tmp_path / "b", prod_play="on", boxwide="on")
    assert wide == base
    for name in EVERY_ORG:
        assert base[name] == "true", name


@needs_bash
@pytest.mark.parametrize("prod_play", ["", "off", "ON"])
def test_prod_boxwide_alone_changes_nothing(tmp_path: Path, prod_play: str):
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    assert _render_app(tmp_path / "a", prod_play=prod_play, boxwide="on") == \
        _render_app(tmp_path / "b", prod_play="")


@needs_bash
@pytest.mark.parametrize("boxwide", ["", "ON", " on", "on\n", "on ", "off", "yes"])
def test_prod_boxwide_counts_only_exactly_on(tmp_path: Path, boxwide: str):
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    got = _render_app(tmp_path / "a", prod_play="on", boxwide=boxwide)
    want = _render_app(tmp_path / "b", prod_play="on")
    assert got == want
    for name in BOX_SWITCHES:
        assert got[name] == "false", name


@needs_bash
def test_the_boxwide_key_is_read_only_inside_the_open_prod_path(tmp_path: Path):
    for sub, kw in (("t", {"seed": "demo", "play": "on"}),
                    ("p", {"seed": "none", "play": "", "prod_play": "off", "vm": "aroh-prod-1",
                           "project": "aroh-prod", "acb_env": "prod"}),
                    ("w", {"seed": "none", "play": "", "prod_play": "on", "vm": "aroh-prod-2",
                           "project": "aroh-prod", "acb_env": "prod"})):
        d = tmp_path / sub
        d.mkdir()
        seed, play = kw.pop("seed"), kw.pop("play")
        r = _render(d, seed, play, "", "", boxwide="on", **kw)
        assert r.returncode == 0, r.stderr
        assert "instance/attributes/aroh-demo-prod-boxwide" not in _read(d / "md_calls").split(), sub
    # The test path keeps its two switches on with the Kaveri flags.
    r = _render(tmp_path / "t", "demo", "on", "", "")
    assert r.stdout.splitlines()[-1] == f"demo={KAVERI_ORG}|true"
    assert "aroh-demo-prod-boxwide" not in _read(GCP / "infra.sh")


# ── The chat summaries of production (task 6439) ────────────────────────────


@needs_bash
@pytest.mark.parametrize("prod_play", ["", "on"])
def test_the_chat_summary_key_changes_only_its_own_line(tmp_path: Path, prod_play: str):
    """The key names an org: that org, and only that line, changes. No key
    (or `none`, which org_ids reads as empty) renders as before."""
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    before = _render_app(tmp_path / "a", prod_play=prod_play)
    after = _render_app(tmp_path / "b", prod_play=prod_play, chat=OTHER_ORG)
    assert before["ASSISTANT_CHAT_SUMMARY_ORGS"] == ""
    assert after["ASSISTANT_CHAT_SUMMARY_ORGS"] == OTHER_ORG
    assert {k for k in after if after[k] != before.get(k)} == {"ASSISTANT_CHAT_SUMMARY_ORGS"}
    # The demo AI is never read on production, so Kaveri never joins.
    assert KAVERI_ORG not in after["ASSISTANT_CHAT_SUMMARY_ORGS"]


@needs_bash
@pytest.mark.parametrize("value", ["*", f"{OTHER_ORG};*", "not-an-org"])
def test_the_render_refuses_a_star_or_a_bad_chat_summary_entry(tmp_path: Path, value: str):
    """The real org_ids of lib.sh stops the render on "*" or a typo."""
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    script = tmp_path / "org_ids.sh"
    script.write_text(
        "set -euo pipefail\n"
        f". '{(GCP / 'lib.sh').as_posix()}'\n"
        f"AROH_RUN='{run_dir.as_posix()}'\n"
        "fail() { printf 'FAIL %s\\n' \"$*\" >&2; exit 1; }\n"
        "md_key() { printf '%s' \"$VALUE\"; }\n"
        "out=\"$(org_ids aroh-chat-summary-orgs)\" || exit 1\n"
        "printf 'OUT=%s\\n' \"$out\"\n",
        encoding="utf-8", newline="\n")
    r = subprocess.run(["bash", script.as_posix()], capture_output=True, text=True, encoding="utf-8",
                       env={**os.environ, "VALUE": value}, timeout=30)
    assert r.returncode != 0
    assert "aroh-chat-summary-orgs holds" in r.stderr
    assert "OUT=" not in r.stdout


# The orgs that a named approver put on the list, on task 6305. Add an id here
# only with that record. The repository is public, so name no customer.
APPROVED_SUMMARY_ORGS = (
    "02c40b56-9155-4ab2-a94a-2fdb753f26e7",
    "97250726-b685-4a02-a783-3ab93f0f86bc",
)


@needs_bash
@pytest.mark.parametrize("conf, orgs", [("gcp.conf", ()), ("gcp.prod.conf", APPROVED_SUMMARY_ORGS)])
def test_infra_always_writes_the_chat_summary_key(tmp_path: Path, conf: str, orgs: tuple[str, ...]):
    """The plan writes the approved orgs and no other. An empty setting writes
    `none`, which clears an old list."""
    assert _names(_read(GCP / conf)).get("AROH_CHAT_SUMMARY_ORGS", "").strip("'\"") == ";".join(orgs)
    out = _plan(tmp_path, conf)
    written = re.findall(r"aroh-chat-summary-orgs=([0-9a-z;-]+)", out)
    assert written and set(written) == {";".join(orgs) or "none"}


def _plan_with(tmp_path: Path, line: str) -> subprocess.CompletedProcess[str]:
    """infra.sh plan on a copy of deploy/gcp whose gcp.conf ends with LINE."""
    gcp = tmp_path / "gcp"
    shutil.copytree(GCP, gcp)
    with (gcp / "gcp.conf").open("a", encoding="utf-8", newline="\n") as f:
        f.write(f"\n{line}\n")
    bin_dir = _fake_gcloud(tmp_path)
    env = {**os.environ, "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}", "AROH_CONF": "gcp.conf"}
    return subprocess.run(["bash", str(gcp / "infra.sh"), "plan"], capture_output=True, text=True,
                          encoding="utf-8", env=env, timeout=60)


@needs_bash
def test_infra_writes_the_listed_org(tmp_path: Path):
    r = _plan_with(tmp_path, f"AROH_CHAT_SUMMARY_ORGS={OTHER_ORG}")
    assert r.returncode == 0, r.stderr
    assert f"aroh-chat-summary-orgs={OTHER_ORG}" in r.stdout.replace("\\,", ",").replace(r"\;", ";")


@needs_bash
@pytest.mark.parametrize("value", ["'*'", f"'{OTHER_ORG};*'", "not-an-org", f"'{OTHER_ORG},{OTHER_ORG}'"])
def test_infra_refuses_a_star_a_typo_or_a_comma(tmp_path: Path, value: str):
    r = _plan_with(tmp_path, f"AROH_CHAT_SUMMARY_ORGS={value}")
    assert r.returncode != 0
    assert "AROH_CHAT_SUMMARY_ORGS holds" in r.stderr or "holds a comma" in r.stderr
