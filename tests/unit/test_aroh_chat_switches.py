"""Task 6410: Aroh gets the chat and routing switches of Metorite production.

Aroh ran without the chat switches that Metorite production uses and that
the nightly eval mirrors (``evals/one_assistant_measure/prod_flags.json``).
Without ``TOOL_PACKS``, the orchestrator gave each mail and Projects job to a
slow sub-agent. ``scripts/aroh_parity_snapshot.py`` (``BOX_SWITCHES``) now
holds the nine switches, and ``deploy/gcp/parity/metorite_flags.env`` carries
them to the gateway env of Aroh.

Change 3 (way A) adds the four routing switches of the model map:
``AI_TIER_ROUTING``, ``AI_REASONING_OFF_AGENTS``, ``AI_TURN_KIND_PARALLEL``
and ``SYSTEM_ONE_ON_DECIDE``. Ishaan decided it (D270). The eval A/B of
2026-12-20 gave a median of 12.3 s against 13.4 s, and a p90 of 31.1 s
against 45.2 s, with the same accuracy. Only the Aroh settings change.

The fences:

1. The parity overlay, and the env that the render merges from it, hold each
   of the thirteen lines with the value of ``prod_flags.json``.
2. The routing switches come only from the parity overlay. The template of
   the Aroh env does not hold them.
3. Metorite does not change: the defaults of the settings class stay off.
"""
from __future__ import annotations

import importlib.util
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
GCP = ROOT / "deploy" / "gcp"
OVERLAY = GCP / "parity" / "metorite_flags.env"
TEMPLATE = GCP / "env" / "app.env.template"
PROD_FLAGS = ROOT / "evals" / "one_assistant_measure" / "prod_flags.json"

LINE = re.compile(r"^([A-Z][A-Z0-9_]*)=(.*)$")

#: The nine chat switches of task 6410.
SWITCHES = (
    "TOOL_PACKS",
    "CHAT_TOOL_AUTOLOAD",
    "ORCHESTRATOR_FLOOR_TRIM",
    "MAF_NATIVE_SESSIONS",
    "CHAT_FIRST_TOOLS",
    "TOOL_ARG_SHAPES",
    "NARROWING_AGENTS",
    "CONTEXT_RECENCY",
    "CHAT_DURABLE_ASKS",
)

#: The routing switches of the model map (task 6410, change 3, D270).
ROUTING = (
    "AI_TIER_ROUTING",
    "AI_REASONING_OFF_AGENTS",
    "AI_TURN_KIND_PARALLEL",
    "SYSTEM_ONE_ON_DECIDE",
)

#: Each switch that Aroh takes from prod_flags.json.
ALL = SWITCHES + ROUTING


def _read(p: Path) -> str:
    return p.read_text(encoding="utf-8")


def _env(text: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for line in text.splitlines():
        m = LINE.match(line)
        if m:
            out[m.group(1)] = m.group(2)
    return out


#: The packs that Aroh adds to the TOOL_PACKS of Metorite production (task 6440).
AROH_EXTRA_PACKS = ("maps",)


def _prod() -> dict[str, str]:
    """The values that Aroh takes: those of prod_flags.json, and TOOL_PACKS with
    the Aroh extra packs at its end (task 6440, Ishaan, D270)."""
    flags = dict(json.loads(_read(PROD_FLAGS))["flags"])
    flags["TOOL_PACKS"] = ",".join([flags["TOOL_PACKS"], *AROH_EXTRA_PACKS])
    return flags


@pytest.fixture(scope="module")
def snap():
    old = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    try:
        spec = importlib.util.spec_from_file_location(
            "aroh_parity_snapshot_6410", ROOT / "scripts" / "aroh_parity_snapshot.py"
        )
        mod = importlib.util.module_from_spec(spec)
        assert spec.loader is not None
        spec.loader.exec_module(mod)
    finally:
        sys.dont_write_bytecode = old
    return mod


def _rendered(tmp_path: Path) -> dict[str, str]:
    """The gateway env after the real ``overlay`` of render_env.sh merges the parity file."""
    text = _read(GCP / "render_env.sh")
    m = re.search(r"^overlay\(\) \{\n.*?^\}\n", text, re.M | re.S)
    assert m, "render_env.sh has no overlay function"
    out = tmp_path / "out"
    out.write_text(_read(TEMPLATE), encoding="utf-8")
    script = tmp_path / "merge.sh"
    script.write_text(
        "set -euo pipefail\n"
        f"AROH_RUN={tmp_path.as_posix()}\n"
        'fail() { echo "FAIL: $*" >&2; exit 1; }\n'
        + m.group(0)
        + f"overlay {out.as_posix()} {OVERLAY.as_posix()}\n"
        + f"cat {out.as_posix()}\n",
        encoding="utf-8",
    )
    r = subprocess.run(["bash", script.as_posix()], capture_output=True, text=True,
                       encoding="utf-8", timeout=30)
    assert r.returncode == 0, r.stderr
    return _env(r.stdout)


# ── 1. The thirteen lines, with the value of prod_flags.json ─────────────────

@pytest.mark.parametrize("name", ALL)
def test_the_overlay_holds_the_prod_value(name: str, snap):
    prod = _prod()
    assert _env(_read(OVERLAY)).get(name) == prod[name]
    assert snap.BOX_SWITCHES.get(name) == prod[name]


def test_the_rendered_gateway_env_holds_each_switch(tmp_path: Path):
    env = _rendered(tmp_path)
    prod = _prod()
    for name in ALL:
        assert env.get(name) == prod[name], name
    # The org lists that the packs and the studio pack read are open too.
    assert env.get("TOOL_PACKS_ORGS") == "*"
    assert env.get("STUDIO_ORGS") == "*"


def test_each_pack_of_the_list_exists():
    from acb_skills import tool_packs

    slugs = _prod()["TOOL_PACKS"].split(",")
    assert [s for s in slugs if not tool_packs.is_pack(s)] == []


def test_each_value_parses_in_the_settings_class():
    from acb_common import get_settings

    fields = type(get_settings()).model_fields
    prod = _prod()
    for name in ALL:
        field = fields.get(name.lower())
        assert field is not None, f"{name} is no field of the settings"
        if field.annotation is bool:
            assert prod[name] in ("true", "false"), name


# ── 2. The routing switches come only from the parity overlay ────────────────

@pytest.mark.parametrize("name", ROUTING)
def test_the_routing_switch_comes_from_the_overlay_only(name: str):
    # The template holds no routing line. So with the key
    # aroh-metorite-parity off, the routing stays off on Aroh.
    assert name not in _env(_read(TEMPLATE))


# ── 3. Metorite does not change ──────────────────────────────────────────────

def test_the_metorite_defaults_stay_off():
    from acb_common import get_settings

    fields = type(get_settings()).model_fields
    assert fields["tool_packs"].default == ""
    assert fields["narrowing_agents"].default == ""
    for name in ("chat_tool_autoload", "orchestrator_floor_trim", "maf_native_sessions",
                 "chat_first_tools", "tool_arg_shapes", "context_recency",
                 "chat_durable_asks"):
        assert fields[name].default is False, name
    # The routing switches of change 3. Metorite keeps them off by default,
    # and only the env of each box turns them on.
    for name in ("ai_tier_routing", "ai_reasoning_off_agents", "ai_turn_kind_parallel"):
        assert fields[name].default == "", name
    assert fields["system_one_on_decide"].default is False


# ── Task 6440: Aroh offers the maps pack ─────────────────────────────────────

def test_aroh_adds_the_maps_pack_and_metorite_does_not(snap):
    """show_map loads on Aroh only when TOOL_PACKS names maps. MAPS_ORGS still
    gates it for each org. The Metorite production value stays as it is."""
    assert snap.AROH_EXTRA_PACKS == AROH_EXTRA_PACKS
    assert "maps" in _env(_read(OVERLAY))["TOOL_PACKS"].split(",")
    metorite = json.loads(_read(PROD_FLAGS))["flags"]["TOOL_PACKS"].split(",")
    assert "maps" not in metorite
    assert _env(_read(OVERLAY)).get("MAPS_ORGS") == "*"
