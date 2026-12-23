"""AROH-DEMO S10 (task 6305): the demo AI of the Kaveri playground.

``deploy/gcp/DEMO_PLAYGROUND.md`` §5 describes it. One line in ``gcp.conf``,
``AROH_DEMO_AI``, picks ``off``, ``vendor`` or ``vertex``. ``render_env.sh``
reads it only inside the playground gate of S7 (a demo stack, the key
``aroh-demo-playground=on``, the test VM). Inside the gate, ``vendor`` and
``vertex`` turn on the Router hop and the AI flags of Kaveri. ``vertex`` also
names the Vertex project in the env of the Console. Off, or outside the gate,
each line renders the code default, so the stack renders as before.

The tests run the real render code of ``render_env.sh`` (the S7 gate, the S10
block, the table of values and ``render``) against stubs, and render the two
real templates into a temporary folder. Nothing reaches Google, a database or
a gateway. Every value here is made up.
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

KAVERI_ORG = "b16249a4-af33-5b33-be8a-cf793bb6cadb"
OTHER_ORG = "11111111-2222-4333-8444-555555555555"
FAKE_ORG_KEY = "cc_live_" + "x" * 24

#: The names of the gateway env that the demo AI fills, and the field of
#: ``acb_common.settings.Settings`` that reads each one.
AI_NAMES = {
    "ASSISTANT_PROFILE_ENABLED": "assistant_profile_enabled",
    "ASSISTANT_PROFILE_ORGS": "assistant_profile_orgs",
    "ASSISTANT_CHAT_SUMMARY_ORGS": "assistant_chat_summary_orgs",
    "EMAIL_INSIGHTS": "email_insights",
    "EMAIL_INSIGHTS_ORGS": "email_insights_orgs",
    "JOB_QUEUE": "job_queue",
}
CONSOLE_NAMES = ("CUSTOMER_CONSOLE_VERTEX_PROJECT", "CUSTOMER_CONSOLE_VERTEX_LOCATION")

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


def _code_default(field: str) -> str:
    """The default of a Settings field, in the form the env file holds."""
    from acb_common.settings import Settings

    value = Settings.model_fields[field].default
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


# ── The render, with stubs ──────────────────────────────────────────────────


def _render_code() -> str:
    """The real code: the S7 gate, the S10 block, the table, and ``render``."""
    text = _read(GCP / "render_env.sh")
    start = text.index("# The Kaveri demo playground (AROH-DEMO S7")
    end = text.index('\nrender "$GCP_DIR/env/app.env.template"')
    return text[start:end]


def _render(tmp_path: Path, *, ai: str, seed: str = "demo", play: str = "on",
            vm: str = "aroh-app-test", router: str = "false",
            org_key: str = FAKE_ORG_KEY) -> tuple[subprocess.CompletedProcess[str], Path]:
    out = tmp_path / "out"
    out.mkdir()
    run = tmp_path / "run"
    run.mkdir()
    script = tmp_path / "render.sh"
    script.write_text(
        "set -euo pipefail\n"
        f". '{(GCP / 'lib.sh').as_posix()}'\n"
        # lib.sh points GCP_DIR at the root clone of the VM. Use this checkout.
        f"GCP_DIR='{GCP.as_posix()}'\n"
        f". '{(GCP / 'gcp.conf').as_posix()}'\n"
        f"AROH_RUN='{run.as_posix()}'\n"
        'AROH_DEMO_AI="$AI"\n'
        "fail() { printf 'FAIL %s\\n' \"$*\" >&2; exit 1; }\n"
        "note() { printf 'NOTE %s\\n' \"$*\" >&2; }\n"
        'as_acb() { "$@"; }\n'
        "md_key() { case \"$1\" in instance/name) printf '%s' \"$VM\" ;; *) printf '%s' \"$PLAY\" ;; esac; }\n"
        "org_ids() { printf ''; }\n"
        "org_aliases() { printf ''; }\n"  # task 6417
        "deployment_label() { printf 'aroh-test'; }\n"
        "acb_env() { printf 'staging'; }\n"
        "declare -A cache=()\n"
        'missing=""\n'
        "load() { [ -n \"${cache[$1]+x}\" ] && return 0; "
        "if [ \"$1\" = cc-org-key ]; then cache[$1]=\"$ORG_KEY\"; else cache[$1]=\"fake-$1\"; fi; }\n"
        "prefix=aroh-test base=example.test sql_ip=10.41.0.5 sslmode=verify-ca\n"
        "demo_email=dev@example.test email_otp=false ms_verified=false gmail_connect=false gmail_members=''\n"
        # Task 6336: the sign-up block runs above the extracted code. Sign-up
        # is off and never was (no marker in the temp AROH_ETC).
        "self_signup=false signup_key=false signup_db=no\n"
        f"AROH_ETC='{run.as_posix()}'\n"
        'email_sync=false router_serving="$ROUTER"\n'
        f"seed='{seed}'\n"
        + _render_code()
        + f"\nrender \"$GCP_DIR/env/app.env.template\" '{(out / 'app.env').as_posix()}'\n"
        f"render \"$GCP_DIR/env/customer_console.env.template\" '{(out / 'console.env').as_posix()}'\n",
        encoding="utf-8", newline="\n",
    )
    env = {**os.environ, "AI": ai, "PLAY": play, "VM": vm, "ROUTER": router, "ORG_KEY": org_key}
    r = subprocess.run(["bash", script.as_posix()], capture_output=True, text=True,
                       encoding="utf-8", env=env, timeout=60)
    return r, out


def _app(out: Path) -> dict[str, str]:
    return _names(_read(out / "app.env"))


def _console(out: Path) -> dict[str, str]:
    return _names(_read(out / "console.env"))


def _assert_no_cap_line(out: Path) -> None:
    """The cap of the email model calls is never written, so it is never 0."""
    assert "EMAIL_LLM_DAILY_CALLS" not in _app(out)


def _assert_off(out: Path, router: str = "false") -> None:
    app = _app(out)
    _assert_no_cap_line(out)
    for name, field in AI_NAMES.items():
        assert app[name] == _code_default(field), name
    assert app["ROUTER_SERVING_ENABLED"] == router
    console = _console(out)
    for name in CONSOLE_NAMES:
        assert console[name] == "", name


# ── The settings files ──────────────────────────────────────────────────────


def test_the_switch_is_off_in_gcp_conf():
    """Default OFF: a redeploy before the decision changes nothing."""
    assert _names(_read(GCP / "gcp.conf"))["AROH_DEMO_AI"] == "off"


def test_production_config_names_none_of_it():
    prod = _read(GCP / "gcp.prod.conf")
    for word in ("AROH_DEMO_AI", "VERTEX", "ASSISTANT_CHAT_SUMMARY", "EMAIL_INSIGHTS", "JOB_QUEUE"):
        assert word not in prod, word


def test_the_template_lines():
    app = _names(_read(ENV / "app.env.template"))
    assert app["ASSISTANT_PROFILE_ENABLED"] == "{{var:DEMO_AI_ON}}"
    assert app["ASSISTANT_PROFILE_ORGS"] == "{{var:DEMO_AI_ORGS}}"
    # Task 6439: the demo AI org joins the list of the metadata key once.
    assert app["ASSISTANT_CHAT_SUMMARY_ORGS"] == "{{var:CHAT_SUMMARY_ORGS}}"
    assert app["EMAIL_INSIGHTS"] == "{{var:DEMO_AI_ON}}"
    assert app["EMAIL_INSIGHTS_ORGS"] == "{{var:DEMO_AI_ORGS}}"
    assert app["JOB_QUEUE"] == "{{var:DEMO_AI_ON}}"
    assert app["ROUTER_SERVING_ENABLED"] == "{{var:ROUTER_SERVING_ENABLED}}"
    console = _names(_read(ENV / "customer_console.env.template"))
    assert console["CUSTOMER_CONSOLE_VERTEX_PROJECT"] == "{{var:VERTEX_PROJECT}}"
    assert console["CUSTOMER_CONSOLE_VERTEX_LOCATION"] == "{{var:VERTEX_LOCATION}}"
    # Each name once in all five templates, so no later line wins.
    every = "\n".join(_read(p) for p in sorted(ENV.glob("*.template")))
    assert "EMAIL_LLM_DAILY_CALLS" not in app
    for name in [*AI_NAMES, *CONSOLE_NAMES]:
        assert len(re.findall(rf"(?m)^{name}=", every)) == 1, name


def test_the_vertex_settings_that_stop_vertex_stay_out():
    """docs/gcp_aroh.md §7a: a key file or another host stops each Vertex step."""
    console = _names(_read(ENV / "customer_console.env.template"))
    for name in ("VERTEXAI_CREDENTIALS", "VERTEX_CREDENTIALS", "GOOGLE_APPLICATION_CREDENTIALS",
                 "VERTEXAI_API_BASE", "VERTEX_API_BASE"):
        assert name not in console, name


def test_no_deploy_file_sets_the_email_cap():
    """EMAIL_LLM_DAILY_CALLS binds every org of the box, and a value under 1
    is no cap. The deploy path never names it, so the code default holds."""
    assert int(_code_default("email_llm_daily_calls")) >= 1
    for p in sorted(p for p in GCP.rglob("*") if "__pycache__" not in p.parts):
        if p.is_file() and p.suffix != ".md":
            code = "\n".join(ln for ln in _read(p).splitlines() if not ln.lstrip().startswith("#"))
            assert "EMAIL_LLM_DAILY_CALLS" not in code, p.name


# ── The render ──────────────────────────────────────────────────────────────


@needs_bash
def test_off_renders_as_before(tmp_path: Path):
    r, out = _render(tmp_path, ai="off")
    assert r.returncode == 0, r.stderr
    _assert_off(out)
    assert "demo AI" not in r.stderr


@needs_bash
def test_off_keeps_the_router_key_of_the_metadata(tmp_path: Path):
    r, out = _render(tmp_path, ai="off", router="true")
    assert r.returncode == 0, r.stderr
    _assert_off(out, router="true")


@needs_bash
@pytest.mark.parametrize("ai", ["vendor", "vertex"])
def test_on_turns_on_the_ai_of_kaveri_only(tmp_path: Path, ai: str):
    r, out = _render(tmp_path, ai=ai)
    assert r.returncode == 0, r.stderr
    app = _app(out)
    assert app["ROUTER_SERVING_ENABLED"] == "true"
    assert app["ASSISTANT_PROFILE_ENABLED"] == "true"
    assert app["ASSISTANT_PROFILE_ORGS"] == KAVERI_ORG
    assert app["ASSISTANT_CHAT_SUMMARY_ORGS"] == KAVERI_ORG
    assert app["EMAIL_INSIGHTS"] == "true"
    assert app["EMAIL_INSIGHTS_ORGS"] == KAVERI_ORG
    assert app["JOB_QUEUE"] == "true"
    assert app["CUSTOMER_CONSOLE_ORG_KEY"] == FAKE_ORG_KEY
    _assert_no_cap_line(out)
    for name in AI_NAMES:
        assert "*" not in app[name], name
    console = _console(out)
    if ai == "vertex":
        assert console["CUSTOMER_CONSOLE_VERTEX_PROJECT"] == "metorite-513907"
        assert console["CUSTOMER_CONSOLE_VERTEX_LOCATION"] == "global"
    else:
        assert console["CUSTOMER_CONSOLE_VERTEX_PROJECT"] == ""
        assert console["CUSTOMER_CONSOLE_VERTEX_LOCATION"] == ""
    assert f"the demo AI is {ai}: the AI lists name Kaveri only" in r.stderr
    assert "cc-org-key is missing" not in r.stderr


@needs_bash
def test_on_with_no_org_key_says_so(tmp_path: Path):
    r, out = _render(tmp_path, ai="vendor", org_key="")
    assert r.returncode == 0, r.stderr
    assert "the secret aroh-test-cc-org-key is missing" in r.stderr
    _assert_no_cap_line(out)
    assert _app(out)["CUSTOMER_CONSOLE_ORG_KEY"] == ""


@needs_bash
@pytest.mark.parametrize("kw", [
    {"seed": "none"},
    {"play": "off"},
    {"play": ""},
    {"vm": "aroh-app-test-2"},
    {"vm": "aroh-prod-1"},
], ids=["production-seed-none", "playground-off", "playground-unset", "second-vm", "prod-vm"])
@pytest.mark.parametrize("ai", ["vendor", "vertex"])
def test_outside_the_gate_the_switch_does_nothing(tmp_path: Path, kw: dict, ai: str):
    r, out = _render(tmp_path, ai=ai, **kw)
    assert r.returncode == 0, r.stderr
    _assert_off(out)
    assert KAVERI_ORG not in _read(out / "app.env")


@needs_bash
def test_a_bad_value_stops_the_render_inside_the_gate(tmp_path: Path):
    r, _ = _render(tmp_path, ai="on")
    assert r.returncode != 0
    assert "AROH_DEMO_AI in gcp.conf must be off, vendor or vertex" in r.stderr


@needs_bash
def test_a_bad_value_is_not_read_outside_the_gate(tmp_path: Path):
    """The production VM sources gcp.conf too. It must never stop on it."""
    r, out = _render(tmp_path, ai="on", seed="none")
    assert r.returncode == 0, r.stderr
    _assert_off(out)


# ── The doc ─────────────────────────────────────────────────────────────────


def test_the_doc_names_the_switch_and_the_steps():
    doc = _read(GCP / "DEMO_PLAYGROUND.md")
    for word in ("## 5. The demo AI", "`AROH_DEMO_AI`", "aroh-test-cc-org-key",
                 "### The steps for `vendor`", "### The steps for `vertex`",
                 "aroh-metadata-guard.service", "roles/aiplatform.user",
                 "router.unpriced_tier", "tests/unit/test_aroh_demo_ai_wiring.py",
                 "### The approval", "### The reach of the box switches", "### What spends money",
                 "infra.sh redeploy <commit SHA>", "task 6305", "TEAM_CHATS_ORGS"):
        assert word in doc, word
