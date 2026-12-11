"""R8 — the offer of Connect Tally reads the ``link`` rows of the run's org
only (LCJ-1f, task 5998).

Spec: ``project-docs/specs/integrations_console.md`` §7.4 (LCJ-1f).
``mcp.tally_link_present`` reads the rows under ``tenant_session(org)``, and
``_tool_injection._tally_offer`` gives the line only when it reads False. The
tests run on a phase-4-promoted catalog with two orgs, as the NON-privileged
app role. A real pairing makes each row, and the real edge door writes the
health key. The fixtures are the ones of ``test_connector_link_transport_r8``.
The hermetic twin is ``test_tally_offer.py``.

Run::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest -p no:cacheprovider -q -rs tests/unit/test_tally_offer_r8.py
"""
from __future__ import annotations

from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("agent_framework", reason="agent_framework not installed")

from acb_common import get_settings
from acb_skills import server_brief as sb

from tests.unit.test_connector_link_transport_r8 import (  # noqa: F401
    _age_health,
    _assert_non_priv,
    _poll_once,
    _row,
    redis,
    run,
)
from tests.unit.test_connector_pairing_r8 import (  # noqa: F401
    _name,
    _pair,
    lnk,
)
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_mcp_registry_r8 import ns  # noqa: F401
from tests.unit.test_mcp_servers_org_scope import (  # noqa: F401
    graph_on_promoted,
    registry_on_promoted,
)

pytestmark = _DB_GATE


def _admin_check() -> Any:
    """The folded check of a run whose member holds both rights of the Add menu
    and the admin right that ``guide_tools.may_run`` needs for the guide."""
    from orchestrator import guide_tools

    def _authorized(_svc: str) -> bool:
        return True

    rights = ("feature:integrations", "integrations:manage", guide_tools.ADMIN_PAGE_PERMISSION)
    _authorized.has_permission = lambda p: p in rights  # type: ignore[attr-defined]
    return _authorized


async def _offer(monkeypatch: Any, org: str, check: Any) -> str:
    """The offer of an orchestrator run of *org*. The guide flag reads the run's org."""
    from orchestrator import _tool_injection as ti
    from orchestrator import executor

    monkeypatch.setattr(executor, "_current_run_org", lambda: org)
    return await ti._tally_offer(org, check, ti._BUILD_AGENT)


@pytest.fixture
def offer_on(run, monkeypatch) -> Any:  # noqa: F811 - a fixture
    """Each flag of the offer holds both orgs. ``lnk`` sets ``LINK_CONNECTOR_ORGS``.
    Each test starts with no ``link`` row in either org."""
    from sqlalchemy import text

    for name in ("connected_systems_orgs", "guide_orgs", "connect_guide_orgs"):
        monkeypatch.setattr(get_settings(), name, "*", raising=False)
    with run.admin_engine.begin() as c:
        c.execute(text("DELETE FROM integration_connections WHERE provider LIKE 'mcp:%' "
                       "AND organization_id IN (CAST(:a AS uuid), CAST(:b AS uuid))"),
                  {"a": run.org_a, "b": run.org_b})
    return run


async def test_the_suite_runs_as_the_app_role_with_no_bypass(offer_on, app_engine) -> None:  # noqa: F811
    _assert_non_priv(app_engine)


async def test_only_the_org_with_no_tally_row_gets_the_offer(offer_on, monkeypatch) -> None:
    from gateway.connections import mcp
    p = offer_on
    check = _admin_check()
    # No row in either org: both get the offer.
    assert await mcp.tally_link_present(p.org_a) is False
    assert await mcp.tally_link_present(p.org_b) is False
    assert await _offer(monkeypatch, p.org_a, check) == sb.TALLY_OFFER_LINE

    # Org A pairs a computer. The row waits for its first poll: it counts.
    name = _name("offer")
    credential, connection_id, _ = await _pair(p, p.org_a, name)
    assert _row(p, p.org_a, name)["status"] == "needs_reconnect"
    assert await mcp.tally_link_present(p.org_a) is True
    assert await _offer(monkeypatch, p.org_a, check) == ""
    # The row of org A never changes the answer of org B (R5).
    assert await mcp.tally_link_present(p.org_b) is False
    assert await _offer(monkeypatch, p.org_b, check) == sb.TALLY_OFFER_LINE

    # A live row and a stale row of org A both count.
    assert (await _poll_once(credential)).status_code == 200
    # The run read moves the row to ``connected``.
    assert name in [s.name for s in await mcp.servers_for_org(p.org_a)]
    assert _row(p, p.org_a, name)["status"] == "connected"
    assert await mcp.tally_link_present(p.org_a) is True
    await _age_health(p.org_a, connection_id)
    assert [s.name for s, _ in await mcp.link_stale_meta(p.org_a)] == [name]
    assert await _offer(monkeypatch, p.org_a, check) == ""
    assert await _offer(monkeypatch, p.org_b, check) == sb.TALLY_OFFER_LINE


async def test_an_org_off_the_link_flag_reads_none(offer_on, monkeypatch) -> None:
    from gateway.connections import mcp

    p = offer_on
    monkeypatch.setattr(get_settings(), "link_connector_orgs", p.org_a, raising=False)
    assert await mcp.tally_link_present(p.org_b) is None
    assert await mcp.tally_link_present(p.org_a) is False
