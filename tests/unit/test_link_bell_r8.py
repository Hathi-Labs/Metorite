"""R8 — the bell item of a local connector that needs an admin (LCJ-5,
task 5879).

Spec: ``project-docs/specs/integrations_console.md`` §3.11.5 and §3.11.6.
``mcp.link_down_rows`` reads the ``link`` rows, the health keys and the
working week of the org under ``tenant_session(org)``. The `integrations`
needs source turns each row into one item. The tests run on a
phase-4-promoted catalog with two orgs, as the NON-privileged app role. A
real pairing mints each credential, and the real edge door writes the health
key and the revoke. The fixtures are the ones of
``test_connector_link_transport_r8``. The hermetic twin is
``test_link_bell.py``.

Run::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest -p no:cacheprovider -q -rs tests/unit/test_link_bell_r8.py
"""
from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("agent_framework", reason="agent_framework not installed")

from acb_common import get_settings

from tests.unit.test_connector_link_transport_r8 import (  # noqa: F401
    _age_health,
    _names,
    _poll_once,
    _revoke,
    _row,
    redis,
    run,
)
from tests.unit.test_connector_pairing_r8 import (  # noqa: F401
    ADMIN_A,
    ADMIN_B,
    _admin,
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

#: Eight days: always more than 2 working hours of a default week.
QUIET_DAYS = 8


@pytest.fixture
def guide_on(run, monkeypatch) -> Any:  # noqa: F811 - a fixture
    """``CONNECT_GUIDE_ORGS`` holds both orgs. The Studio flags stay off."""
    monkeypatch.setattr(get_settings(), "connect_guide_orgs", "*", raising=False)
    return run


async def _bell(org: str, admin: str) -> dict[str, Any]:
    """The answer of the `integrations` needs source for *admin* of *org*."""
    from acb_common.db import bind_tenant, release_tenant
    from gateway.routes.shell import needs as shell

    token = bind_tenant(org)
    try:
        found = await shell.run_providers(_admin(admin, org), [shell.REGISTRY["integrations"]],
                                          budget_s=10.0, timeout_s=10.0, event="shell.needs")
    finally:
        release_tenant(token)
    return shell.needs_answer(found, shell.DEFAULT_LIMIT)


def _items(answer: dict[str, Any], name: str) -> list[dict[str, Any]]:
    return [i for i in answer["items"]
            if i["kind"] == "connection_attention" and f":{name}:" in i["id"]]


async def _revoked_row(p: Any, name: str) -> None:
    """Pair, poll, run, revoke at the door, and run again: the run read writes
    ``needs_reconnect`` with ``link_revoked``."""
    credential, _, _ = await _pair(p, p.org_a, name)
    assert (await _poll_once(credential)).status_code == 200
    assert name in await _names(p.org_a)
    assert (await _revoke(credential)).status_code == 200
    assert name not in await _names(p.org_a)
    row = _row(p, p.org_a, name)
    assert (row["status"], row["last_error"]) == ("needs_reconnect", "link_revoked")


async def _quiet_row(p: Any, name: str) -> None:
    """A ``connected`` row whose last poll is :data:`QUIET_DAYS` old."""
    from sqlalchemy import text

    credential, connection_id, _ = await _pair(p, p.org_a, name)
    await _poll_once(credential)
    old = datetime.now(UTC) - timedelta(days=QUIET_DAYS)
    with p.admin_engine.begin() as c:
        c.execute(text("UPDATE integration_connections SET status = 'connected', "
                       "last_error = NULL, last_sync_at = :at "
                       "WHERE id = CAST(:id AS uuid)"), {"at": old, "id": connection_id})
    await _age_health(p.org_a, connection_id, secs=QUIET_DAYS * 86400)


def _policy(p: Any, org: str, value: dict[str, Any] | None) -> None:
    from sqlalchemy import text

    with p.admin_engine.begin() as c:
        c.execute(text("DELETE FROM org_settings WHERE key = 'work_schedule' "
                       "AND organization_id = CAST(:o AS uuid)"), {"o": org})
        if value is not None:
            c.execute(text("INSERT INTO org_settings (organization_id, key, value) "
                           "VALUES (CAST(:o AS uuid), 'work_schedule', CAST(:v AS jsonb))"),
                      {"o": org, "v": json.dumps(value)})


async def test_a_revoked_row_gives_one_item_the_same_on_each_read(guide_on) -> None:
    p = guide_on
    name = _name("bp")
    await _revoked_row(p, name)
    first = _items(await _bell(p.org_a, ADMIN_A), name)
    second = _items(await _bell(p.org_a, ADMIN_A), name)
    assert len(first) == 1 and first == second
    [item] = first
    assert item["id"] == f"integrations:link:{name}:needs_pairing"
    assert item["title"] == "Connect Tally again"
    assert item["href"] == f"/integrations?view=connections&reconnect={name}"
    # The computer name is the program's text, and no item holds it.
    assert "OFFICE-PC" not in json.dumps(item)


async def test_a_quiet_connected_row_reads_not_polling_on_the_bell_and_the_row(guide_on) -> None:
    from gateway.routes import integrations_connections as console

    p = guide_on
    name = _name("bq")
    await _quiet_row(p, name)
    [item] = _items(await _bell(p.org_a, ADMIN_A), name)
    assert item["id"] == f"integrations:link:{name}:not_polling"
    rows = {r.detail["name"]: r for r in await console._mcp_rows(p.org_a,
                                                                  _admin(ADMIN_A, p.org_a))}
    # One rule: the Connections row reads the same state.
    assert rows[name].link_attention == "not_polling"


async def test_the_working_week_of_the_org_is_read_from_its_settings(guide_on) -> None:
    """Each of the last days is a holiday of org A, so no working minute passed."""
    p = guide_on
    name = _name("bh")
    await _quiet_row(p, name)
    today = datetime.now(UTC).date()
    days = [(today - timedelta(days=n)).isoformat() for n in range(QUIET_DAYS + 2)]
    _policy(p, p.org_a, {"working_days": [1, 2, 3, 4, 5, 6, 7], "holidays": days})
    try:
        assert _items(await _bell(p.org_a, ADMIN_A), name) == []
    finally:
        _policy(p, p.org_a, None)
    assert len(_items(await _bell(p.org_a, ADMIN_A), name)) == 1


async def test_org_b_never_sees_a_row_of_org_a(guide_on) -> None:
    p = guide_on
    name = _name("bt")
    await _revoked_row(p, name)
    answer = await _bell(p.org_b, ADMIN_B)
    assert _items(answer, name) == []
    assert len(_items(await _bell(p.org_a, ADMIN_A), name)) == 1


async def test_a_member_without_the_right_and_the_flag_off_give_no_item(guide_on,
                                                                        monkeypatch) -> None:
    from acb_auth import UserContext, UserRole, build_access
    from acb_common.db import bind_tenant, release_tenant
    from gateway.routes.shell import needs as shell

    p = guide_on
    name = _name("bn")
    await _revoked_row(p, name)
    member = UserContext(email="member@lnk2-r8.test", role=UserRole.EMPLOYEE,
                         access=build_access(["feature:integrations"]),
                         organization_id=p.org_a)
    token = bind_tenant(p.org_a)
    try:
        found = await shell.run_providers(member, [shell.REGISTRY["integrations"]],
                                          budget_s=10.0, timeout_s=10.0, event="shell.needs")
    finally:
        release_tenant(token)
    assert _items(shell.needs_answer(found, shell.DEFAULT_LIMIT), name) == []
    monkeypatch.setattr(get_settings(), "connect_guide_orgs", "", raising=False)
    answer = await _bell(p.org_a, ADMIN_A)
    assert _items(answer, name) == []
    assert answer["sources"]["integrations"] == "absent"
