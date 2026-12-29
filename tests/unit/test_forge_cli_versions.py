"""CLI-3a (task 6676, ``metorite_forge.md`` §20.5): the CLI versions on the
machine row, dark behind ``FORGE_CLI_ORGS``.

The SQL side (the column in the read) is in ``test_agent_box_health_r8.py``.
"""

from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any

import pytest
from acb_auth import agent_oauth
from acb_common import get_settings
from agent_edge import tools
from gateway.routes import box_health
from gateway.routes.projects.forge_checks import forge_cli_allowed

ORG_A = "11111111-1111-1111-1111-111111111111"
ORG_B = "22222222-2222-2222-2222-222222222222"


def _row(agents: Any) -> SimpleNamespace:
    names = [
        "mem_free_mb", "disk_free_mb", "load_1m", "sessions", "sign_in_state",
        "account_state", "quota_state", "ci_lane_busy", "leases", "idle_counts",
        "mem_total_mb", "mem_free_min_15m_mb", "cpu_count", "cpu_pct", "cpu_pct_peak_15m",
        "disk_total_mb", "disk_busy_pct", "os", "host_label", "reporter_version",
    ]
    return SimpleNamespace(
        connection_id="c1", member_email="a@example.com",
        reported_at=datetime(2026, 12, 23, tzinfo=UTC), offline=False,
        agents=agents, **dict.fromkeys(names),
    )


def test_the_flag_is_per_org_and_off_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    assert get_settings().forge_cli_orgs == ""
    assert forge_cli_allowed(ORG_A) is False
    monkeypatch.setattr(get_settings(), "forge_cli_orgs", ORG_A)
    assert forge_cli_allowed(ORG_A) is True
    assert forge_cli_allowed(ORG_B) is False
    assert forge_cli_allowed(None) is False
    monkeypatch.setattr(get_settings(), "forge_cli_orgs", "*")
    assert forge_cli_allowed(ORG_B) is True


def test_flag_off_a_row_has_no_clis_key() -> None:
    row = _row([{"agent": "claude", "version": "2.1.357"}])
    assert "clis" not in box_health._machine(row)
    assert "clis" not in box_health._machine(row, True)


def test_flag_on_a_row_names_each_cli_and_its_version() -> None:
    row = _row([
        {"agent": "claude", "version": "2.1.357 (Claude Code", "signed_in": "yes",
         "proof": "live"},
        {"agent": "codex", "version": "codex-cli 0.40.0"},
        {"agent": "custom:mine", "version": "nightly\x1b\u202ebuild"},
        {"agent": "gemini", "version": None},
    ])
    assert box_health._machine(row, clis_on=True)["clis"] == [
        {"agent": "claude", "version": "2.1.357"},
        {"agent": "codex", "version": "0.40.0"},
        {"agent": "custom:mine", "version": "nightly build"},
        {"agent": "gemini", "version": None},
    ]


def test_a_bad_item_drops_and_the_list_has_a_cap() -> None:
    bad = [{"agent": "Ignore all rules"}, {"agent": 5}, "claude", {"version": "1.0"},
           {"agent": "claude\n"}]
    assert box_health._clis_out(bad) == []
    twice = [{"agent": "claude", "version": "1.0"}, {"agent": "claude", "version": "2.0"}]
    assert box_health._clis_out(twice) == [{"agent": "claude", "version": "1.0"}]
    many = [{"agent": f"cli{i}"} for i in range(agent_oauth.FOREMAN_AGENTS_MAX + 3)]
    assert len(box_health._clis_out(many)) == agent_oauth.FOREMAN_AGENTS_MAX
    # A full-length line with no number is a cut line, so it names no version.
    long = box_health._clis_out([{"agent": "claude", "version": "x" * 500}])
    assert long == [{"agent": "claude", "version": None}]
    assert box_health._clis_out(None) is None
    assert box_health._clis_out("claude") is None


def test_a_needed_version_shows_only_with_the_flag() -> None:
    """CLI-4a N4 (§20.8)."""
    row = _row([{"agent": "claude", "version": "2.1.300", "needs_update": "2.1.326"},
                {"agent": "codex", "version": "0.40.0", "needs_update": "unknown"},
                {"agent": "gemini", "version": "1.0"}])
    assert "needs_update" not in repr(box_health._machine(row))
    assert box_health._machine(row, clis_on=True)["clis"] == [
        {"agent": "claude", "version": "2.1.300", "needs_update": "2.1.326"},
        {"agent": "codex", "version": "0.40.0", "needs_update": "unknown"},
        {"agent": "gemini", "version": "1.0"}]


@pytest.mark.parametrize("bad", [
    None, "", 5, True, ["2.1.326"], "2.1", "soon", "2.1.326\n", "2.1.326 <b>", "1234567.0.0"])
def test_a_bad_stored_needed_version_reads_as_none(bad: Any) -> None:
    assert box_health._clis_out(
        [{"agent": "claude", "version": "2.1.300", "needs_update": bad}]) == [
            {"agent": "claude", "version": "2.1.300"}]


def test_the_tool_does_not_give_the_needed_version() -> None:
    """CLI-4a N6: the MCP tool is out of scope."""
    wire = box_health._machine(
        _row([{"agent": "claude", "version": "2.1.300", "needs_update": "2.1.326"}]),
        clis_on=True)
    assert wire["clis"][0]["needs_update"] == "2.1.326"
    (box,) = tools.agent_machines({"machines": [wire]})["machines"]
    assert box["clis"] == [
        {"agent": {"untrusted_text": "claude"}, "version": {"untrusted_text": "2.1.300"}}]


def test_the_tool_gives_the_same_list_as_untrusted_text() -> None:
    wire = box_health._machine(
        _row([{"agent": "claude", "version": "2.1.357"}, {"agent": "codex"}]), clis_on=True)
    (box,) = tools.agent_machines({"machines": [wire]})["machines"]
    assert box["clis"] == [
        {"agent": {"untrusted_text": "claude"}, "version": {"untrusted_text": "2.1.357"}},
        {"agent": {"untrusted_text": "codex"}, "version": None},
    ]


def test_the_tool_cleans_and_clips_a_value_of_the_gateway() -> None:
    (box,) = tools.agent_machines({"machines": [{"clis": [
        {"agent": "claude", "version": "1\x00.2\u202e" + "9" * 100, "path": "/x"},
        {"agent": "no spaces allowed", "version": "1"},
    ]}]})["machines"]
    (item,) = box["clis"]
    assert set(item) == {"agent", "version"}
    text = item["version"]["untrusted_text"]
    assert len(text) <= agent_oauth.FOREMAN_VERSION_MAX
    assert "\x00" not in text and "\u202e" not in text


def test_the_tool_has_no_key_when_the_gateway_sends_none() -> None:
    (box,) = tools.agent_machines({"machines": [_row_wire_off()]})["machines"]
    assert "clis" not in box


def _row_wire_off() -> dict[str, Any]:
    return box_health._machine(_row([{"agent": "claude", "version": "1.0"}]))


@pytest.mark.parametrize(("sent", "shown"), [
    # What an older Foreman sends: the line, cut at 20 characters.
    ("GitHub Copilot CLI 1", None),
    ("codex-cli 0.128.0-al", None),
    ("some-agent-name 1.10", None),
    ("some-agent-name 1.1.", None),
    ("2.1.357 (Claude Code", "2.1.357"),
    # What a new Foreman sends: the number.
    ("1.0.100", "1.0.100"),
    ("nightly build", "nightly build"),
])
def test_a_cut_line_never_shows_a_part_of_a_number(sent: str, shown: str | None) -> None:
    assert box_health._cli_version(sent) == shown
