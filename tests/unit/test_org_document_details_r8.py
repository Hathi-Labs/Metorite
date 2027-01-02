"""The company details for documents on a real database (OI-6a, task 7092, R8).

Spec: ``project-docs/specs/organization_identity.md`` §4a, "Done when" 3. Code:
``gateway/document_details.py`` and ``gateway/routes/document_details.py``. The
hermetic half is ``test_org_document_details.py``.

Each statement runs on a phase-4 promoted scratch database, as the app role that
is no superuser and has no BYPASSRLS, so FORCE RLS binds. The handlers are the
real ones, with the org of the session bound as the auth layer binds it.

Run (one R8 suite at a time, because the ``promoted`` fixture drops
``<db>_h3rls``)::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_org_document_details_r8.py -v -rs

Without the database every test here SKIPS, and the run reads green. A skip is
not a pass.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
from collections.abc import Awaitable, Callable
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_auth import UserContext, UserRole, build_access
from acb_common import get_settings
from acb_common.db import bind_tenant, release_tenant, tenant_session
from fastapi import HTTPException
from gateway import document_details as store
from gateway.routes import document_details as routes
from sqlalchemy import text

from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_org_document_details import GSTIN_KA, GSTIN_MH, _doc

pytestmark = _DB_GATE

ACCOUNT_A = "11110000111100"
ACCOUNT_B = "22220000222200"


@pytest.fixture
def world(promoted: Any, monkeypatch: pytest.MonkeyPatch) -> Any:  # noqa: F811
    p = promoted
    box = SimpleNamespace(p=p, a=str(p.org_a), b=str(p.org_b), audits=[])
    monkeypatch.setattr(get_settings(), "org_document_details_orgs", "*", raising=False)
    monkeypatch.setattr(routes, "record", box.audits.append)
    _clear(box)
    yield box
    _clear(box)


def _clear(world: Any) -> None:
    with world.p.admin_engine.begin() as c:
        c.execute(text("DELETE FROM org_settings WHERE key = :k"), {"k": store.SETTING_KEY})


def _run(world: Any, fn: Callable[[], Awaitable[Any]]) -> Any:
    async def go() -> Any:
        async with tenant_engine_scope(world.p.app_url.render_as_string(hide_password=False)):
            return await fn()
    return asyncio.run(go())


def _whole(rows: Any) -> dict[str, Any]:
    """The value of each org. A row leaves the columns of a quote and the tax out
    while they are the usual ones, so those fill that gap."""
    stored = {str(o): v if isinstance(v, dict) else json.loads(v) for o, v in rows}
    usual = {k: store.empty_doc()[k] for k in ("format", "tax", "numbers")}
    assert all(v.get(k) != usual[k] for v in stored.values() for k in usual)
    return {o: {**usual, **v} for o, v in stored.items()}


def _rows(world: Any) -> dict[str, Any]:
    """The stored value of each org, read as the owner of the tables."""
    with world.p.admin_engine.connect() as c:
        rows = c.execute(text(
            "SELECT CAST(organization_id AS text), value FROM org_settings WHERE key = :k"),
            {"k": store.SETTING_KEY}).all()
    return _whole(rows)


def _user(org: str, *grants: str, email: str | None = None) -> UserContext:
    return UserContext(email=email or f"asha@{org[:8]}.test", role=UserRole.EMPLOYEE,
                       organization_id=org,
                       access=build_access(list(grants) or ["admin:settings:manage"]))


class _Request:
    def __init__(self, doc: Any) -> None:
        self._raw = json.dumps(doc).encode("utf-8")

    async def stream(self) -> Any:
        yield self._raw


@contextlib.asynccontextmanager
async def _bound(org: str) -> Any:
    token = bind_tenant(org)
    try:
        yield
    finally:
        release_tenant(token)


async def _get(org: str) -> dict[str, Any]:
    async with _bound(org):
        return await routes.get_document_details(user=_user(org))


async def _put(org: str, doc: Any, token: str | None = None, *, form: str | None = None,
               email: str | None = None) -> dict[str, Any]:
    """A save on a session of *org*. *form* is the org that the page read, if another."""
    async with _bound(org):
        return await routes.put_document_details(
            request=_Request(doc), user=_user(org, email=email), if_match=token,
            expected_org=form or org)


def _with_account(number: str, **groups: Any) -> dict[str, Any]:
    return _doc(payment={"account_number": number}, **groups)


def test_r8_two_organizations_never_read_or_write_each_others_details(
        world: Any, app_engine: Any) -> None:  # noqa: F811
    with app_engine.connect() as c:
        role = c.execute(text("SELECT rolsuper, rolbypassrls FROM pg_roles "
                              "WHERE rolname = current_user")).first()
    assert not role[0] and not role[1], "RLS is bypassed"

    async def go() -> Any:
        await _put(world.a, _with_account(ACCOUNT_A))
        b_before = await _get(world.b)
        await _put(world.b, _with_account(ACCOUNT_B))
        return b_before, await _get(world.a), await _get(world.b)

    b_before, a, b = _run(world, go)
    assert b_before["details"] == store.empty_doc() and b_before["updated_at"] is None
    assert ACCOUNT_A not in json.dumps(b_before) + json.dumps(b)
    assert ACCOUNT_B not in json.dumps(a)
    assert a["details"] == _with_account(ACCOUNT_A)
    assert b["details"] == _with_account(ACCOUNT_B)
    assert _rows(world) == {world.a: _with_account(ACCOUNT_A), world.b: _with_account(ACCOUNT_B)}
    assert [e.organization_id for e in world.audits] == [world.a, world.b]


def test_r8_a_session_of_one_org_cannot_reach_the_row_of_the_other(world: Any) -> None:
    """The statements as raw SQL that names org A, on a session of org B."""
    async def go() -> Any:
        await _put(world.a, _with_account(ACCOUNT_A))
        async with tenant_session(world.b) as db:
            args = {"o": world.a, "k": store.SETTING_KEY}
            where = "WHERE organization_id = CAST(:o AS uuid) AND key = :k"
            seen = (await db.execute(text(f"SELECT value FROM org_settings {where}"), args)).all()
            hit = await db.execute(text(
                f"UPDATE org_settings SET value = '{{}}'::jsonb {where}"), args)
            return seen, hit.rowcount

    assert _run(world, go) == ([], 0)
    assert _rows(world) == {world.a: _with_account(ACCOUNT_A)}


def test_r8_a_save_names_the_org_of_its_form(world: Any) -> None:
    """Task 7249. One person is an admin of both orgs. The gateway takes a form only on
    a session of its own org. Turn 1 starts with no row, and turn 2 with one in each org."""
    who = "asha@both.test"

    async def turn(token: str | None) -> HTTPException:
        with pytest.raises(HTTPException) as got:
            await _put(world.b, _with_account(ACCOUNT_A), token, form=world.a, email=who)
        return got.value

    async def first() -> Any:
        form = await _get(world.a)
        return form, await turn(form["updated_at"])

    form, refused = _run(world, first)
    assert form["organization_id"] == world.a and form["updated_at"] is None
    assert refused.status_code == 409 and refused.detail["code"] == "other_organization"
    assert _rows(world) == {} and world.audits == []

    async def second() -> Any:
        await _put(world.a, _doc(), email=who)
        theirs = await _put(world.b, _with_account(ACCOUNT_B), email=who)
        world.audits.clear()
        mine = (await _get(world.a))["updated_at"]
        return [await turn(token) for token in (mine, theirs["updated_at"], None)]

    for error in _run(world, second):
        assert error.status_code == 409
        assert set(error.detail) == {"code", "message"}  # no details of B
        assert ACCOUNT_B not in repr(error.detail)
    assert _rows(world) == {world.a: _doc(), world.b: _with_account(ACCOUNT_B)}
    assert world.audits == []

    # Back in A, the same form saves.
    async def back() -> Any:
        return await _put(world.a, _with_account(ACCOUNT_A), (await _get(world.a))["updated_at"],
                          email=who)

    _run(world, back)
    assert _rows(world) == {world.a: _with_account(ACCOUNT_A), world.b: _with_account(ACCOUNT_B)}


class _SyncDB:
    """The store on a plain connection of the owner of the tables."""

    def __init__(self, conn: Any) -> None:
        self._conn = conn

    async def execute(self, stmt: Any, params: Any = None) -> Any:
        return self._conn.execute(stmt, params or {})


def test_r8_each_statement_names_the_bound_org_without_rls(world: Any) -> None:
    """Defence in depth: with RLS out of the way, org B still reads and writes
    only its own row. Mutation: drop the org from a statement -> red."""
    _run(world, lambda: _put(world.a, _with_account(ACCOUNT_A)))
    with world.p.admin_engine.connect() as c:
        tx = c.begin()
        try:
            if not c.execute(text("SELECT rolsuper OR rolbypassrls FROM pg_roles "
                                  "WHERE rolname = current_user")).scalar():
                c.execute(text("ALTER TABLE org_settings NO FORCE ROW LEVEL SECURITY"))
            c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": world.b})
            count = "SELECT count(*) FROM org_settings WHERE key = :k"
            assert c.execute(text(count), {"k": store.SETTING_KEY}).scalar() == 1, \
                "RLS still binds this session, so the case proves nothing"
            db = _SyncDB(c)
            before = asyncio.run(store.read_details(db))
            first = asyncio.run(store.save_details(
                db, doc=_with_account(ACCOUNT_B), by="b@b.test", if_match=None))
            stamp = store.datetime.fromisoformat(first.details.updated_at)
            asyncio.run(store.save_details(
                db, doc=_with_account(ACCOUNT_B + "9"), by="b@b.test", if_match=stamp))
            rows = _whole(c.execute(text(
                "SELECT organization_id, value FROM org_settings WHERE key = :k"),
                {"k": store.SETTING_KEY}).all())
        finally:
            tx.rollback()
    assert before == store.Details()
    assert rows == {world.a: _with_account(ACCOUNT_A), world.b: _with_account(ACCOUNT_B + "9")}


def test_r8_two_premises_keep_their_own_address_and_gstin(world: Any) -> None:
    async def go() -> Any:
        saved = await _put(world.a, _doc())
        return saved, await _get(world.a)

    saved, again = _run(world, go)
    assert [(p["address"], p["gstin"]) for p in again["details"]["premises"]] == [
        ("1 Example Road", GSTIN_MH), ("2 Sample Street", GSTIN_KA)]
    assert again["updated_at"] == saved["updated_at"]

    async def printed() -> Any:
        async with tenant_session(world.a) as db:
            return await store.printable_details(db)

    assert [p["state_name"] for p in _run(world, printed)["premises"]] == [
        "Maharashtra", "Karnataka"]


def test_r8_a_stale_token_is_412_and_writes_nothing(world: Any) -> None:
    async def go() -> Any:
        token = (await _put(world.a, _doc()))["updated_at"]
        second = await _put(world.a, _with_account(ACCOUNT_A), token)
        with pytest.raises(HTTPException) as stale:
            await _put(world.a, _with_account(ACCOUNT_B), token)
        with pytest.raises(HTTPException) as unseen:
            await _put(world.a, _with_account(ACCOUNT_B))
        return second, stale.value, unseen.value

    second, stale, unseen = _run(world, go)
    for error in (stale, unseen):
        assert error.status_code == 412
        assert error.detail["current"]["updated_at"] == second["updated_at"]
        assert error.detail["current"]["details"] == _with_account(ACCOUNT_A)
    assert _rows(world) == {world.a: _with_account(ACCOUNT_A)}
    assert len(world.audits) == 2


def test_r8_of_two_saves_at_once_one_writes_and_one_is_412(world: Any) -> None:
    """The first save of an org, then an edit of one token. Without the row lock
    and the insert that yields, both would answer 200."""
    async def race(token: str | None, turn: str) -> list[Any]:
        return await asyncio.gather(
            _put(world.a, _with_account(ACCOUNT_A + turn), token),
            _put(world.a, _with_account(ACCOUNT_B + turn), token),
            return_exceptions=True)

    for turn in ("1", "2"):
        token = _run(world, lambda: _get(world.a))["updated_at"]
        got = _run(world, lambda t=token, n=turn: race(t, n))
        won = [g for g in got if isinstance(g, dict)]
        lost = [g for g in got if isinstance(g, HTTPException)]
        assert len(won) == 1 and [e.status_code for e in lost] == [412], got
        assert _rows(world)[world.a] == won[0]["details"]


def test_r8_a_refused_caller_reaches_no_row(world: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    _run(world, lambda: _put(world.a, _doc()))

    async def call(user: UserContext) -> list[int]:
        codes = []
        async with _bound(world.a):
            for act in (lambda: routes.get_document_details(user=user),
                        lambda: routes.put_document_details(
                            request=_Request(_with_account(ACCOUNT_B)), user=user,
                            if_match=None)):
                with pytest.raises(HTTPException) as got:
                    await act()
                codes.append(got.value.status_code)
        return codes

    assert _run(world, lambda: call(_user(world.a, "feature:chat"))) == [403, 403]
    monkeypatch.setattr(get_settings(), "org_document_details_orgs", world.b, raising=False)
    assert _run(world, lambda: call(_user(world.a))) == [404, 404]
    assert _rows(world) == {world.a: _doc()}
