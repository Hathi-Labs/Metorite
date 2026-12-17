"""Fence for the Aroh edge and the connector download (CONN-11d and CONN-11e, R7).

Tasks 6375 and 6376. Ishaan decided on 2026-12-17: agent access is on for the
Aroh edge, LINK_CONNECTOR_ORGS is ``*``, the download is on for every org, and
the installer has no code signature. This file reads the env templates, the
render and the deploy script of deploy/gcp, and it runs two of their blocks
with stubs. It reads no box and no secret.

Mutation notes (each edit must turn a test red):
  - Drop AGENT_ACCESS_ENABLED=true, REDIS_URL, LINK_CONNECTOR_ORGS or
    AGENT_EDGE_SIGNING_KEY from the edge template: the key test fails.
  - Write a list of org ids in place of ``*``: the every-org test fails.
  - Put GATEWAY_INTERNAL_TOKEN or LITELLM_MASTER_KEY in the edge template:
    the no-bearer test fails.
  - Drop LINK_DOWNLOAD_ON from the gateway template: the both-files test fails.
  - Put CONNECTOR_DIST_DIR in the gateway template: the edge-only test fails.
  - Give the two templates a different secret id for the key: the same-key
    test fails.
  - Drop the agent-edge-signing-key line of infra.sh: the infra test fails.
  - Move the edge restart after the workbench restart: the order test fails.
  - Make an edge failure a note only: the fail-closed test fails.
  - Pass the metorite brand or another pin to the placement: the placement
    test fails.
  - Treat every refusal as a skip: the brand-refusal run test fails.
  - Fail on the unpublished pin: the unpublished run test fails.
  - Render LINK_DOWNLOAD_ON=true for an unpublished pin: the render test fails.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
GCP = REPO / "deploy" / "gcp"
ENV = GCP / "env"
EDGE_TPL = ENV / "agent_edge.env.template"
GW_TPL = ENV / "app.env.template"
DEPLOY = GCP / "deploy.sh"
RENDER = GCP / "render_env.sh"
INFRA = GCP / "infra.sh"
PIN = GCP / "connector_dist.json"
DIST_DIR = "/opt/aroh/shared/connector-dist"

needs_bash = pytest.mark.skipif(shutil.which("bash") is None, reason="needs bash")


def _read(p: Path) -> str:
    return p.read_text(encoding="utf-8")


def _names(p: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    for line in _read(p).splitlines():
        m = re.match(r"^([A-Z][A-Z0-9_]*)=(.*)$", line)
        if m:
            out[m.group(1)] = m.group(2)
    return out


def _code(text: str) -> str:
    """The text with each comment line taken out."""
    return "\n".join(ln for ln in text.splitlines() if not ln.lstrip().startswith("#"))


# ── 1. The edge template (CONN-11d) ─────────────────────────────────────────


def test_the_edge_template_holds_each_key_of_the_door():
    edge = _names(EDGE_TPL)
    assert edge["AGENT_ACCESS_ENABLED"] == "true"
    assert edge["AGENT_EDGE_SIGNING_KEY"] == "{{secret?:agent-edge-signing-key}}"
    assert edge["REDIS_URL"] == "redis://127.0.0.1:6379/0"
    assert edge["LINK_CONNECTOR_ORGS"] == "*"
    # The keys that were there before stay.
    for key in (
        "DATABASE_URL",
        "DB_POOL_SIZE",
        "DB_MAX_OVERFLOW",
        "AGENT_ISSUER",
        "AGENT_RESOURCE",
        "AGENT_AUTHORIZE_URL",
        "APP_PUBLIC_URL",
        "BRAND",
    ):
        assert key in edge, key


def test_the_edge_and_the_gateway_open_the_door_for_every_org():
    assert _names(EDGE_TPL)["LINK_CONNECTOR_ORGS"] == "*"
    assert _names(GW_TPL)["LINK_CONNECTOR_ORGS"] == "*"


def test_the_gateway_opens_the_connect_guide_for_every_org():
    """Task 6371: without CONNECT_GUIDE_ORGS the Tally card and the On-prem
    entry stay hidden, although the door and the download are on."""
    assert _names(GW_TPL)["CONNECT_GUIDE_ORGS"] == "*"
    assert "CONNECT_GUIDE_ORGS" not in _names(EDGE_TPL)


def test_the_edge_holds_no_bearer_and_no_platform_key():
    """EA3-1: the HMAC key is the one credential of the edge."""
    edge = _names(EDGE_TPL)
    for key in (
        "GATEWAY_INTERNAL_TOKEN",
        "LITELLM_MASTER_KEY",
        "ACB_MASTER_KEY",
        "GATEWAY_SESSION_SECRET",
        "GEMINI_API_KEY",
        "OPENAI_API_KEY",
        "ANTHROPIC_API_KEY",
    ):
        assert key not in edge, key


def test_the_gateway_and_the_edge_read_the_same_signing_key():
    """The pairing hashes the user code at the edge and looks it up at the
    gateway, so both must hold the same key."""
    edge = _names(EDGE_TPL)["AGENT_EDGE_SIGNING_KEY"]
    gw = _names(GW_TPL)["AGENT_EDGE_SIGNING_KEY"]
    assert edge == gw == "{{secret?:agent-edge-signing-key}}"


def test_infra_makes_the_signing_key_with_a_generated_value():
    assert '"agent-edge-signing-key:gen"' in _read(INFRA)


#: The ONE secret name that a template may fill from the ``var`` table. The
#: VM makes this secret itself: ``deploy/gcp/wa_link.sh secret`` reads it from
#: ``/etc/acb-wa-group-trial/env`` (root, 0600). It never passes through the
#: metadata, a conf file or Secret Manager, so a ``{{secret`` placeholder has
#: no store to read it from. ``test_the_one_var_secret_comes_only_from_the_vm``
#: proves that reason (AROH-WA, task 6398).
VAR_SECRETS = {("app.env.template", "WA_GROUP_TRIAL_SECRET"): "{{var:WA_GROUP_TRIAL_SECRET}}"}


def test_each_secret_comes_from_a_placeholder():
    """No template holds a literal value for a secret name. A ``{{var:`` value
    comes from the metadata or the conf file, which a log or a reader of the
    VM can see. So a secret takes a ``{{secret`` placeholder, except the one
    exact line in ``VAR_SECRETS``."""
    for tpl in (EDGE_TPL, GW_TPL):
        for key, value in _names(tpl).items():
            if re.search(r"(SECRET|TOKEN|SIGNING_KEY|PASSWORD|MASTER_KEY)$", key) and value:
                if (tpl.name, key) in VAR_SECRETS:
                    assert value == VAR_SECRETS[(tpl.name, key)], (tpl.name, key)
                    continue
                assert value.startswith("{{secret"), (tpl.name, key)


def test_the_one_var_secret_comes_only_from_the_vm():
    """The reason of ``VAR_SECRETS``: the render fills the key only from
    ``wa_link.sh secret``, never from ``md_key`` or the conf file."""
    code = _code(_read(RENDER))
    assert re.findall(r"\[WA_GROUP_TRIAL_SECRET\]=[^\n]*", code) == [
        '[WA_GROUP_TRIAL_SECRET]="${wa_secret:-}"'
    ]
    sets = re.findall(r"\bwa_secret=(\S*)", code)
    assert sorted(set(sets)) == ['""', '"$(bash'], sets
    assert code.count('wa_secret="$(bash "$GCP_DIR/wa_link.sh" secret)"') == 1
    for conf in GCP.glob("*.conf"):
        assert "WA_GROUP_TRIAL_SECRET" not in _read(conf), conf.name
    assert "WA_GROUP_TRIAL_SECRET" not in _read(INFRA)


def test_no_secret_literal_in_the_changed_files():
    fake = "mbt" + "_"
    for p in (EDGE_TPL, GW_TPL, DEPLOY, RENDER, INFRA, PIN):
        text = _read(p)
        assert fake not in text, p.name
        if p == PIN:
            # The pin names the public SHA-256 of the release asset. That is no secret.
            rest = text.replace(json.loads(text).get("sha256") or "-", "")
            assert not re.search(r"\b[0-9a-f]{64}\b", rest), p.name
            continue
        assert not re.search(r"\b[0-9a-f]{64}\b", text), p.name


def test_no_iam_or_key_file_command():
    for p in (DEPLOY, RENDER):
        code = _code(_read(p))
        for word in (
            "add-iam-policy-binding",
            "set-iam-policy",
            "service-accounts keys create",
            "roles/",
        ):
            assert word not in code, (p.name, word)


# ── 2. The download flags (CONN-11e) ────────────────────────────────────────


def test_link_download_on_is_in_both_templates():
    assert _names(EDGE_TPL)["LINK_DOWNLOAD_ON"] == "{{var:LINK_DOWNLOAD_ON}}"
    assert _names(GW_TPL)["LINK_DOWNLOAD_ON"] == "{{var:LINK_DOWNLOAD_ON}}"
    assert '[LINK_DOWNLOAD_ON]="${link_download:-false}"' in _read(RENDER)


def test_connector_dist_dir_is_in_the_edge_template_only():
    assert _names(EDGE_TPL)["CONNECTOR_DIST_DIR"] == DIST_DIR
    for p in ENV.glob("*.template"):
        if p != EDGE_TPL:
            assert "CONNECTOR_DIST_DIR" not in _names(p), p.name


def _render_block() -> str:
    text = _read(RENDER)
    start = text.index("# The download of the connector installer (CONN-11e")
    end = text.index("\n", text.index('note "the connector pin says'))
    return text[start:end]


@needs_bash
@pytest.mark.parametrize(
    "state,base,want",
    [
        ("unpublished", "aroh.si", "false"),
        ("published", "aroh.si", "true"),
        ("draft", "aroh.si", "false"),
        ("", "aroh.si", "false"),
        # A box on another base host (the test stack) must not hand out an
        # installer that pairs with production.
        ("published", "34-1-2-3.sslip.io", "false"),
    ],
)
def test_the_render_turns_the_download_on_only_for_a_published_pin(tmp_path, state, base, want):
    pin = {"state": state, "link_url": "https://mcp.aroh.si"}
    (tmp_path / "connector_dist.json").write_text(json.dumps(pin), encoding="utf-8")
    script = tmp_path / "r.sh"
    script.write_text(
        "set -euo pipefail\n"
        f"GCP_DIR='{tmp_path.as_posix()}'\n"
        f"base='{base}'\n"
        'fail() { echo "FAIL $*" >&2; exit 1; }\n'
        'note() { echo "NOTE $*" >&2; }\n'
        + _render_block().replace("python3 -I", f"'{sys.executable}' -I")
        + '\nprintf "%s" "$link_download"\n',
        encoding="utf-8",
        newline="\n",
    )
    r = subprocess.run(
        ["bash", script.as_posix()], capture_output=True, text=True, encoding="utf-8", timeout=30
    )
    assert r.returncode == 0, r.stderr
    assert r.stdout == want


def test_no_comment_line_holds_a_signing_key_value():
    # A commented line must name no value for the signing key either.
    for ln in _read(EDGE_TPL).splitlines():
        if ln.lstrip().startswith("#"):
            assert "AGENT_EDGE_SIGNING_KEY=" not in ln, ln


def test_the_aroh_pin_names_the_aroh_brand_and_host():
    pin = json.loads(_read(PIN))
    assert pin["brand"] == "aroh"
    assert pin["link_url"] == "https://mcp.aroh.si"


# ── 3. The deploy order and the fail-closed edge (CONN-11d) ─────────────────


def test_the_edge_restarts_right_after_the_gateway():
    code = _code(_read(DEPLOY))
    gw = code.index("systemctl restart acb-gateway.service")
    edge = code.index("systemctl restart acb-agent-edge.service")
    wb = code.index("systemctl restart acb-workbench.service")
    op = code.index("systemctl restart acb-operator-console.service")
    assert gw < edge < wb < op
    # No other service restarts between the gateway and the edge.
    between = code[gw + len("systemctl restart acb-gateway.service") : edge]
    assert "systemctl restart" not in between


def _edge_block() -> str:
    text = _read(DEPLOY)
    start = text.index("# The MCP edge (AROH-7b, task 4927. CONN-11d")
    end = text.index('\nif [ "$phase" = all ]; then', start)
    return text[start:end]


def test_an_edge_failure_stops_the_deploy_unless_the_key_is_off():
    block = _code(_edge_block())
    assert 'edge_required="$(md_key instance/attributes/aroh-edge-required)" || exit 1' in block
    assert 'case "${edge_required:-on}" in on|off)' in block
    stop = block[block.index('if [ "$edge_state" != active ]; then') :]
    assert '[ "$edge_required" = off ]' in stop
    assert "|| fail " in stop
    # With the flag on, only a 200 counts as up.
    assert "edge_want='^200$'" in block
    assert "The edge is dark, so the deploy goes on" not in block


def test_the_edge_line_names_no_secret_value():
    block = _edge_block()
    assert "printf 'AROH-EDGE-CONF required=%s signing_key=%s\\n'" in block
    assert 'edge_key="set"' in block and "edge_key=missing" in block


# ── 4. The placement of the installer (CONN-11e) ────────────────────────────


def _place_block() -> str:
    text = _read(DEPLOY)
    start = text.index("# ── 4c. The connector installer")
    end = text.index("# ── 5. The databases")
    return text[start:end]


def test_the_deploy_places_the_aroh_installer_before_the_services():
    text = _read(DEPLOY)
    code = _code(text)
    block = _code(_place_block())
    assert '"$SRC/scripts/connector_dist_place.py"' in block
    assert '--pin "$dist_pin" --box-brand aroh --dest "$dist_dir"' in block
    assert 'dist_pin="$GCP_DIR/connector_dist.json"' in block
    assert 'dist_dir="$AROH_SHARED/connector-dist"' in block
    assert "--box-brand metorite" not in code
    assert "deploy/hostinger/connector_dist.json" not in code
    # After the code sync (uv sync), before the migrations and the services.
    place = text.index("# ── 4c. The connector installer")
    assert text.index('say "4. uv sync"') < place < text.index('say "5. The databases"')
    assert place < text.index("fi  # phase != after: steps 1 to 6")
    assert place < text.index('say "7. The services"')
    # acb writes the folder of acb. The file is readable for the edge.
    assert "as_acb /usr/bin/python3 -I" in block
    assert 'as_acb chmod 0644 "$dist_dir/tally-bridge-setup.exe"' in block


def test_only_the_unpublished_pin_is_a_skip():
    block = _code(_place_block())
    skip = block[block.index("elif ") : block.index("else\n")]
    assert '[ "$dist_state" = unpublished ]' in skip
    assert "'^REFUSED: The pin is unpublished'" in skip
    assert "fail" not in skip
    other = block[block.index("else\n") :]
    assert 'fail "4c: the connector placement refused' in other


def _run_place(tmp_path: Path, pin: dict) -> subprocess.CompletedProcess[str]:
    gcp = tmp_path / "gcp"
    gcp.mkdir()
    (gcp / "connector_dist.json").write_text(json.dumps(pin), encoding="utf-8")
    run = tmp_path / "run"
    run.mkdir()
    shared = tmp_path / "shared"
    block = _place_block().replace("/usr/bin/python3", f"'{sys.executable}'")
    block = block.replace("python3 -I -c", f"'{sys.executable}' -I -c")
    script = tmp_path / "place.sh"
    script.write_text(
        "set -euo pipefail\n"
        f"SRC='{REPO.as_posix()}'\n"
        f"GCP_DIR='{gcp.as_posix()}'\n"
        f"AROH_RUN='{run.as_posix()}'\n"
        f"AROH_SHARED='{shared.as_posix()}'\n"
        'say() { echo "SAY $*"; }\n'
        'note() { echo "NOTE $*"; }\n'
        'fail() { echo "FAIL $*" >&2; exit 1; }\n'
        "install() { :; }\n"
        'as_acb() { "$@"; }\n' + block,
        encoding="utf-8",
        newline="\n",
    )
    return subprocess.run(
        ["bash", script.as_posix()], capture_output=True, text=True, encoding="utf-8", timeout=60
    )


AROH_UNPUBLISHED = {
    "state": "unpublished",
    "brand": "aroh",
    "link_url": "https://mcp.aroh.si",
    "version": None,
    "asset_url": None,
    "sha256": None,
    "size": None,
}


@needs_bash
def test_an_unpublished_pin_is_a_logged_skip(tmp_path):
    r = _run_place(tmp_path, dict(AROH_UNPUBLISHED))
    assert r.returncode == 0, r.stderr
    assert "AROH-CONNECTOR-DIST state=skipped reason=unpublished" in r.stdout
    assert not (tmp_path / "shared" / "connector-dist" / "tally-bridge-setup.exe").exists()


@needs_bash
def test_an_unpublished_pin_of_the_wrong_brand_stops_the_deploy(tmp_path):
    r = _run_place(tmp_path, {**AROH_UNPUBLISHED, "brand": "metorite"})
    assert r.returncode != 0
    assert "AROH-CONNECTOR-DIST state=failed" in r.stdout
    assert "FAIL 4c" in r.stderr


@needs_bash
def test_a_wrong_link_url_stops_the_deploy(tmp_path):
    r = _run_place(tmp_path, {**AROH_UNPUBLISHED, "link_url": "https://mcp.metorite.com"})
    assert r.returncode != 0
    assert "AROH-CONNECTOR-DIST state=failed" in r.stdout


@needs_bash
def test_a_published_pin_that_cannot_place_stops_the_deploy(tmp_path):
    """A published pin with a URL that is not https never reaches the network,
    and the script refuses it. The deploy must stop, not skip."""
    pin = {
        **AROH_UNPUBLISHED,
        "state": "published",
        "asset_url": "http://example.invalid/x.exe",
        "sha256": "a" * 64,
        "size": 10,
    }
    r = _run_place(tmp_path, pin)
    assert r.returncode != 0
    assert "state=skipped" not in r.stdout
    assert "AROH-CONNECTOR-DIST state=failed" in r.stdout
