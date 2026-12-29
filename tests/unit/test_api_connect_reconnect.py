"""FLOW-4: a reconnect of Zoho Books takes the organization of the row.

Spec: ``project-docs/specs/api_connections.md`` §2.11 (AC9 to AC11). Hermetic,
on the fakes of ``test_api_connect_zoho_books.py``. The real SQL, the lock and
the sealed blob run in ``test_api_connect_r8.py::test_flow4_*``.
"""

from __future__ import annotations

from typing import Any

import pytest

pytest.importorskip("gateway.routes.integrations_api_connect", reason="gateway not installed")

from acb_common import get_settings
from gateway.connections import store
from gateway.connections.api import connect
from gateway.crm_sources.base import SourceCredential
from gateway.routes import integrations_api_connect as routes

from tests.unit.test_api_connect_zoho_books import (
    _NOW,
    ORG_A,
    S_OLD_REFRESH,
    SENTINELS,
    Books,
    World,
    _call,
    _callback,
    _pick_keys,
    _start,
    _two_orgs,
    _user,
    world,  # noqa: F401 - a fixture
)
from tests.unit.test_crm_connection import S_ACCESS, S_REFRESH

S_SECOND_REFRESH = "SENTINEL-FLOW4-SECONDREFRESH-19ab"
ROW_ID = "0b0e8c1e-0000-4000-8000-00000000a2a2"
STATUS = "/integrations/api/zoho_books"


@pytest.fixture
def flow(world: World, monkeypatch: pytest.MonkeyPatch) -> World:  # noqa: F811
    monkeypatch.setattr(get_settings(), "api_reconnect_orgs", ORG_A, raising=False)
    return world


def _row(w: World, organization: str | None = "60001", *, status: str = "connected",
         grant: str = "admin", scopes: tuple[str, ...] = connect.ZOHO_BOOKS_SCOPES,
         **meta: str) -> None:
    """A stored row. By default it works: its ``attention`` is ``none``."""
    base = connect.provider_meta(routes.TEMPLATE, {
        "accounts_server": "https://accounts.zoho.in", "location": "in",
        "api_domain": "https://www.zohoapis.in"}, organization_id=organization or "1")
    if organization is None:
        del base[connect.META_ORGANIZATION_ID]
    w.registry.rows[ORG_A] = {
        "id": ROW_ID, "status": status, "scopes": list(scopes), "connected_by": "a@x.test",
        "credential": SourceCredential(
            access_token="old", refresh_token=S_OLD_REFRESH, expires_at=_NOW,
            provider_meta={**base, "grant": grant, **meta})}


def _tokens(refresh: str, **over: str) -> dict[str, Any]:
    return {"access_token": S_ACCESS, "refresh_token": refresh, "expires_in": 3600,
            "api_domain": "https://www.zohoapis.in", **over}


async def _consent() -> str:
    res = await _callback(await _start())
    assert res.status_code == 302, res.text
    return str(res.headers["location"])


def _asks(w: World, location: str) -> str:
    """The sheet opened: nothing is saved and no token is revoked."""
    assert location.startswith(routes.RETURN_PICK), location
    assert w.registry.saves == [] and w.revoked() == []
    assert len(_pick_keys(w)) == 1
    return location[len(routes.RETURN_PICK):]


#: Each way a row asks for a new sign-in, and the state of that row.
ASKS: dict[str, tuple[str, dict[str, Any]]] = {
    "disconnected": ("disconnected", {"status": "disconnected"}),
    "token_refused": ("reconnect", {"status": "needs_reconnect"}),
    "connection_error": ("reconnect", {"status": "error"}),
    "operations_changed": ("reconnect", {"ops_hash": "0", "write_ops_hash": "0"}),
    "missing_scope": ("more_access", {"scopes": connect.ZOHO_BOOKS_SCOPES[:2]}),
}


# ── The pure rule ───────────────────────────────────────────────────────────


@pytest.mark.parametrize(("stored", "state", "choices", "expected"), [
    (None, "none", ["1"], "1"),
    (None, "disconnected", ["1", "2"], None),
    ("1", "none", ["1"], "1"),
    ("1", "none", ["1", "2"], None),
    ("1", "disconnected", ["2", "1"], "1"),
    ("1", "reconnect", ["2", "1"], "1"),
    ("1", "more_access", ["2", "1"], "1"),
    ("1", "none", ["2"], None),
    ("1", "disconnected", ["2"], None),
    ("1", "disconnected", ["2", "3"], None),
])
def test_the_rule(stored: str | None, state: str, choices: list[str],
                  expected: str | None) -> None:
    assert connect.reconnect_pick(stored, state, choices) == expected


def test_the_grant_stays_for_the_same_organization_only() -> None:
    old = {"organization_id": "1", "grant": "member", "ops_hash": "old",
           "scopes_unconfirmed": "1"}
    same = connect.keep_grant({"organization_id": "1", "grant": "admin", "ops_hash": "new"}, old)
    assert same == {"organization_id": "1", "grant": "member", "ops_hash": "new"}
    other = connect.keep_grant({"organization_id": "2", "grant": "admin"}, old)
    assert other["grant"] == "admin"
    # A row with no id is not "the same" as a meta with no id.
    assert connect.keep_grant({"grant": "admin"}, {"grant": "member"})["grant"] == "admin"


# ── The callback ────────────────────────────────────────────────────────────


@pytest.mark.parametrize("why", sorted(ASKS))
async def test_a_row_that_asks_takes_its_organization_with_no_sheet(
    flow: World, why: str, monkeypatch: pytest.MonkeyPatch,
) -> None:
    events: list[dict[str, Any]] = []
    monkeypatch.setattr(routes, "_audit", lambda user, org, **kw: events.append(kw))
    state, over = ASKS[why]
    _row(flow, "60002", **over)
    assert routes._row_attention(routes.TEMPLATE, flow.registry._view(ORG_A))["attention"] == state
    _two_orgs(flow)
    assert await _consent() == routes.RETURN_OK
    (saved,) = flow.registry.saves
    assert saved["credential"].provider_meta["organization_id"] == "60002"
    assert saved["credential"].refresh_token == S_REFRESH
    # A disconnect revoked the old token before, and it deleted the blob.
    assert flow.revoked() == ([] if why == "disconnected" else [S_OLD_REFRESH])
    assert _pick_keys(flow) == []
    assert events == [{"organizations": 2}], "one audit event, and it holds a count only"


async def test_a_row_that_works_still_asks_and_the_status_names_the_one_in_use(flow: World) -> None:
    _row(flow, "60002")
    _two_orgs(flow)
    pick = _asks(flow, await _consent())
    seen = (await _call(_user(), "GET", STATUS, params={"pick": pick})).json()
    assert [c["id"] for c in seen["choices"]] == ["60001", "60002"]
    assert seen["previous_organization_id"] == "60002"
    # With no pick, the status names no previous one.
    assert (await _call(_user(), "GET", STATUS)).json()["previous_organization_id"] is None


@pytest.mark.parametrize("status", ["connected", "disconnected"])
@pytest.mark.parametrize("several", [False, True])
async def test_an_account_without_the_old_organization_always_asks(
    flow: World, status: str, several: bool,
) -> None:
    _row(flow, "70007", status=status)
    if several:
        _two_orgs(flow)
    pick = _asks(flow, await _consent())
    assert flow.registry.rows[ORG_A]["credential"].refresh_token == S_OLD_REFRESH
    seen = (await _call(_user(), "GET", STATUS, params={"pick": pick})).json()
    assert seen["previous_organization_id"] == "70007"
    # A close of the sheet ends the new token only.
    gone = await _call(_user(), "POST", f"{STATUS}/cancel", body={"pick": pick})
    assert gone.json() == {"cancelled": True} and flow.revoked() == [S_REFRESH]


async def test_the_one_organization_of_a_changed_account_can_be_picked(flow: World) -> None:
    _row(flow, "70007", grant="member")
    pick = _asks(flow, await _consent())
    done = await _call(_user(), "POST", f"{STATUS}/pick",
                       body={"pick": pick, "zoho_organization_id": "60001"})
    assert done.status_code == 200, done.text
    assert done.json()["organization_id"] == "60001"
    assert done.json()["grant"] == "admin", "another organization never takes the old grant"


async def test_one_organization_that_is_the_stored_one_connects(flow: World) -> None:
    _row(flow, "60001")
    assert await _consent() == routes.RETURN_OK
    assert len(flow.registry.saves) == 1


async def test_with_no_stored_organization_it_works_as_before(flow: World) -> None:
    assert await _consent() == routes.RETURN_OK  # no row
    flow.registry.saves.clear()
    _row(flow, None, status="disconnected")
    assert await _consent() == routes.RETURN_OK
    flow.registry.saves.clear()
    flow.zoho.requests.clear()
    _row(flow, None, status="disconnected")
    _two_orgs(flow)
    _asks(flow, await _consent())


async def test_a_failed_test_read_of_the_old_organization_opens_the_sheet(flow: World) -> None:
    _row(flow, "60002", status="disconnected")
    _two_orgs(flow)
    flow.books.invoice_status = 403
    pick = _asks(flow, await _consent())
    flow.books.invoice_status = 200
    done = await _call(_user(), "POST", f"{STATUS}/pick",
                       body={"pick": pick, "zoho_organization_id": "60001"})
    assert done.status_code == 200 and done.json()["organization_id"] == "60001"


async def test_a_failed_test_read_of_the_only_organization_fails_as_before(flow: World) -> None:
    _row(flow, "60001", status="disconnected")
    flow.books.invoice_status = 403
    assert await _consent() == f"{routes.RETURN_FAILED}test_read_failed"
    assert flow.registry.saves == [] and flow.revoked() == [S_REFRESH]


@pytest.mark.parametrize("first", [True, False])
async def test_another_admin_who_saves_first_is_never_overwritten(
    flow: World, first: bool, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The other save lands between the read of the row and the lock."""
    if not first:
        _row(flow, "60001", status="disconnected")
    https = Books.https

    async def _late(self: Books, method: str, url: str, headers: dict[str, str]) -> Any:
        answer = await https(self, method, url, headers)
        if "/invoices" in url:
            _row(flow, "70007")
        return answer

    monkeypatch.setattr(routes, "_https", _late.__get__(flow.books))
    pick = _asks(flow, await _consent())
    assert flow.registry._view(ORG_A).provider_meta["organization_id"] == "70007"
    # A person may still choose it: the last pick wins, as before.
    done = await _call(_user(), "POST", f"{STATUS}/pick",
                       body={"pick": pick, "zoho_organization_id": "60001"})
    assert done.status_code == 200 and done.json()["organization_id"] == "60001"


@pytest.mark.parametrize("by_pick", [False, True])
async def test_the_grant_stays_and_no_other_old_value_does(flow: World, by_pick: bool) -> None:
    _row(flow, "60001", status="connected" if by_pick else "disconnected", grant="member",
         ops_hash="old", scopes_unconfirmed="1", location="eu",
         accounts_server="https://accounts.zoho.eu", api_domain="https://www.zohoapis.eu")
    # The scopes of the answer are readable, so the new consent has no mark.
    flow.zoho.token_body = _tokens(S_REFRESH, scope=" ".join(connect.ZOHO_BOOKS_SCOPES))
    if by_pick:
        _two_orgs(flow)
        flow.registry.rows[ORG_A]["credential"].provider_meta["ops_hash"] = connect.ops_hash(
            routes.TEMPLATE)
        pick = _asks(flow, await _consent())
        done = await _call(_user(), "POST", f"{STATUS}/pick",
                           body={"pick": pick, "zoho_organization_id": "60001"})
        assert done.status_code == 200, done.text
    else:
        assert await _consent() == routes.RETURN_OK
    meta = dict(flow.registry.saves[-1]["credential"].provider_meta)
    assert meta == {**connect.provider_meta(routes.TEMPLATE, {
        "location": "in", "api_domain": "https://www.zohoapis.in",
        "accounts_server": "https://accounts.zoho.in"}, organization_id="60001"),
        "grant": "member"}


async def test_an_automatic_connect_ends_the_older_pick_of_the_same_admin(flow: World) -> None:
    _row(flow, "60001", status="disconnected")
    first, second = await _start(), await _start()
    flow.books.organizations = [{"organization_id": "70007", "name": "Another account"}]
    await _callback(first)
    assert len(_pick_keys(flow)) == 1 and flow.revoked() == []
    _two_orgs(flow)
    flow.zoho.token_body = _tokens(S_SECOND_REFRESH)
    assert (await _callback(second)).headers["location"] == routes.RETURN_OK
    assert _pick_keys(flow) == []
    # The token of the older consent only, and never the one in the row.
    assert flow.revoked() == [S_REFRESH]
    assert flow.registry.rows[ORG_A]["credential"].refresh_token == S_SECOND_REFRESH
    assert (await _call(_user(), "GET", STATUS)).json()["attention"] == "none"


async def test_a_reload_that_turns_the_flag_off_does_not_drop_the_check(
    flow: World, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The flag goes off while the callback reads the row, so before
    ``_finish`` starts. A second read of the flag there would skip the check."""
    _row(flow, "60001", status="disconnected")
    get, reads = store.get, []

    async def _late(*a: Any, **k: Any) -> Any:
        seen = await get(*a, **k)
        if not reads:
            get_settings().api_reconnect_orgs = ""
            _row(flow, "70007")
        reads.append(1)
        return seen

    state = await _start()
    monkeypatch.setattr(store, "get", _late)
    _asks(flow, str((await _callback(state)).headers["location"]))
    assert len(reads) == 2, "the read of the callback, then the read under the lock"


# ── Faults and the flag ─────────────────────────────────────────────────────


async def test_a_redis_fault_before_the_sheet_revokes_the_new_token(
    flow: World, monkeypatch: pytest.MonkeyPatch,
) -> None:
    _row(flow, "70007")

    async def _down(*_a: Any, **_k: Any) -> None:
        raise ConnectionError("redis")

    monkeypatch.setattr(routes, "_keep_pending", _down)
    assert await _consent() == f"{routes.RETURN_FAILED}pending_unavailable"
    assert flow.revoked() == [S_REFRESH] and flow.registry.saves == []


async def test_a_seal_fault_before_the_sheet_revokes_the_new_token(
    flow: World, monkeypatch: pytest.MonkeyPatch,
) -> None:
    _row(flow, "70007")

    def _bad(*_a: Any) -> str:
        raise RuntimeError("master key")

    monkeypatch.setattr(store, "seal_value", _bad)
    assert await _consent() == f"{routes.RETURN_FAILED}pending_unavailable"
    assert flow.revoked() == [S_REFRESH] and flow.registry.saves == []


async def test_a_fault_of_the_row_read_revokes_the_new_token(
    flow: World, monkeypatch: pytest.MonkeyPatch,
) -> None:
    state = await _start()

    async def _down(*_a: Any, **_k: Any) -> None:
        raise RuntimeError("database")

    monkeypatch.setattr(store, "get", _down)
    with pytest.raises(RuntimeError):
        await _callback(state)
    assert flow.revoked() == [S_REFRESH] and flow.registry.saves == []


async def test_no_secret_reaches_the_sheet_or_its_entry(flow: World) -> None:
    _row(flow, "70007", status="disconnected")
    location = await _consent()
    (key,) = _pick_keys(flow)
    seen = await _call(_user(), "GET", STATUS, params={"pick": _asks(flow, location)})
    for secret in SENTINELS:
        assert secret not in location + seen.text + str(flow.redis.data[key])


async def test_with_the_flag_off_nothing_changes(world: World) -> None:  # noqa: F811
    # One organization connects, also in place of another one, with admin.
    _row(world, "70007", status="disconnected", grant="member")
    assert await _consent() == routes.RETURN_OK
    meta = world.registry.saves[0]["credential"].provider_meta
    assert (meta["organization_id"], meta["grant"]) == ("60001", "admin")
    # Several always ask, and the status names no previous one.
    world.registry.saves.clear()
    world.zoho.requests.clear()
    _row(world, "60002", status="disconnected")
    _two_orgs(world)
    pick = _asks(world, await _consent())
    seen = (await _call(_user(), "GET", STATUS, params={"pick": pick})).json()
    assert seen["previous_organization_id"] is None
    # A pick writes the admin grant, as before.
    _row(world, "60002", grant="member")
    done = await _call(_user(), "POST", f"{STATUS}/pick",
                       body={"pick": pick, "zoho_organization_id": "60002"})
    assert done.json()["grant"] == "admin"


async def test_with_the_flag_off_a_connect_leaves_an_older_pick(world: World) -> None:  # noqa: F811
    first, second = await _start(), await _start()
    _two_orgs(world)
    await _callback(first)
    world.books.organizations = world.books.organizations[:1]
    assert (await _callback(second)).headers["location"] == routes.RETURN_OK
    assert len(_pick_keys(world)) == 1 and world.revoked() == []
