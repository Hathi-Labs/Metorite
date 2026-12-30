"""SGN-4e (task 6948): each admin sees who joined by the mail domain. R8, both planes.

Spec: ``project-docs/specs/signin_and_joining.md`` §3.2 item 5 and §4.4. Code:
``acb_auth.domain_join.lately_joined``, the provider ``member_joins`` in
``gateway/routes/shell/needs.py`` and ``GET /admin/members``.

The world is the one of ``test_domain_join_r8.py``: the REAL press, the REAL
Console app on its own database, and a tenant role that RLS binds. The access of
each person comes from the REAL role grants (``resolve_access_in_org``). The checks
that need no database are in ``test_domain_join_notice.py``.

Mutations (each was run, and each turned this file red):

* M1. Drop ``permission=REMOVE_RIGHT``: a manager gets the rows.
* M2. Drop ``organization_id = :org``: an owner role that bypasses RLS reads both.
* M3. Drop the status arm: a removed and a suspended joiner stay.
* M4. Drop the age: an old join stays for ever.
* M5. Drop ``invited_by IS NULL``: a person whom an admin invited since stays.
* M6. Drop the flag check: a company off ``DOMAIN_JOIN_ORGS`` gets rows.
* M7. Drop ``joined_by`` from the roster read: the list marks nobody.
* M8. A limit of 1000 more: the read is not bounded.
* M9. Drop the ``invited_by`` arm of the upsert: an invite ends no row.
* M10. Drop the ``joined_by`` test of that arm: an ordinary member gets an inviter.
* M11. Drop the ``invited_by`` arm of ``update_member``: Activate ends no row.
* M12. Drop the ``active`` test of that arm: a suspend approves.
"""
from __future__ import annotations

import logging
import uuid
from typing import Any
from urllib.parse import quote

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("sqlalchemy")

from acb_auth import console_resolve
from acb_auth.access import resolve_access_in_org
from acb_auth.domain_join import NOTICE_DAYS, lately_joined
from acb_auth.roles import UserContext, UserRole
from acb_common.db import bind_tenant, release_tenant
from acb_common.settings import get_settings
from gateway.routes.admin import members
from gateway.routes.shell import needs
from sqlalchemy import text

from tests.unit import _r8_lists as r8_lists
from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_domain_join_r8 import (  # noqa: F401
    Box,
    Company,
    box,
    console_db,
    pytestmark,
)
from tests.unit.test_h3_rls_promotion_rehearsal import promoted  # noqa: F401

SOURCE = "member_joins"


def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    assert "tests/unit/test_domain_join_notice_r8.py" in r8_lists.must_run()


# ── The world ────────────────────────────────────────────────────────────────


def _company(box: Box, **kw: Any) -> Company:  # noqa: F811
    """A company with the real grants of each system role."""
    co = box.company(**kw)
    box.sql(co.org, "SELECT provision_org_roles(CAST(:org AS uuid))")
    return co


async def _user(co: Company, email: str) -> UserContext:
    return UserContext(email=email, role=UserRole.EMPLOYEE, organization_id=co.org,
                       access=await resolve_access_in_org(email, co.org))


async def _needs(box: Box, co: Company, email: str,  # noqa: F811
                 dsn: str | None = None) -> tuple[list[dict], str]:
    """The rows of the source for one person, and its state, by the real run."""
    async with tenant_engine_scope(dsn or box.dsn):
        user = await _user(co, email)
        token = bind_tenant(co.org)
        try:
            run = await needs.run_providers(user, [needs.REGISTRY[SOURCE]], budget_s=20.0,
                                            timeout_s=20.0, event="shell.needs")
        finally:
            release_tenant(token)
    return needs.needs_answer(run, needs.DEFAULT_LIMIT)["items"], run.sources[SOURCE]


async def _roster(box: Box, co: Company, email: str) -> dict[str, members.MemberEntry]:  # noqa: F811
    async with tenant_engine_scope(box.dsn):
        user = await _user(co, email)
        token = bind_tenant(co.org)
        try:
            rows = await members.list_members(include_removed=True, admin=user)
        finally:
            release_tenant(token)
    return {r.email: r for r in rows}


async def _act(box: Box, co: Company, call: Any, email: str) -> Any:  # noqa: F811
    """One act of the owner on *email*, through the real admin route."""
    async with tenant_engine_scope(box.dsn):
        admin = await _user(co, co.owner)
        token = bind_tenant(co.org)
        try:
            return await call(email=email, admin=admin)
        finally:
            release_tenant(token)


def _id(box: Box, co: Company, email: str) -> str:  # noqa: F811
    return str(box.sql(co.org, "SELECT id FROM app_user WHERE lower(email) = :e", e=email)[0][0])


def _member_admin_key(box: Box, co: Company) -> None:  # noqa: F811
    """The box key as a live box has it, with the member acts, and a registry owner."""
    from customer_console.auth import (
        DOMAIN_JOIN_CAPABILITY,
        MEMBER_ADMIN_CAPABILITY,
        RESOLVE_CAPABILITY,
    )

    from tests.unit._customer_console_ladder import mint_deployment_key

    with box.db.begin() as c:
        key = mint_deployment_key(
            c, deployment_id=str(box.deployment),
            capabilities=[RESOLVE_CAPABILITY, DOMAIN_JOIN_CAPABILITY, MEMBER_ADMIN_CAPABILITY])
        c.execute(text(
            "UPDATE org_membership SET role = 'owner' WHERE organization_id = CAST(:o AS uuid) "
            "AND user_identity_id = (SELECT id FROM user_identity WHERE email = :e)"),
            {"o": co.console_org, "e": co.owner})
    box.patch.setenv("CUSTOMER_CONSOLE_DEPLOYMENT_KEY", key)
    get_settings.cache_clear()
    console_resolve.invalidate()


# ── Who gets the row, and what it says ───────────────────────────────────────


async def test_each_active_owner_and_admin_gets_one_row_and_nobody_else(box) -> None:  # noqa: F811
    co, other = _company(box), _company(box)
    admin = box.member(co, co.person("adm"), role="admin")
    paused = box.member(co, co.person("adm"), role="admin", status="suspended")
    manager = box.member(co, co.person("mgr"), role="manager")
    plain = box.member(co, co.person())
    who = co.person("new+tag")
    assert await box.press(who, co) == "open"

    row = {
        "id": f"member_joined:{_id(box, co, who)}", "app": "organization",
        "kind": "member_joined", "title": who,
        "detail": "Nobody approved this join.",
        "href": f"/settings/members/{quote(who, safe='')}", "act": None, "act_ref": None,
    }
    for reader in (co.owner, admin):
        rows, state = await _needs(box, co, reader)
        assert state == "ok" and len(rows) == 1
        assert rows[0].pop("at") and rows[0] == row
    # The control of the manager: that role reads the roster, and still gets no row.
    assert who in await _roster(box, co, manager)
    for reader in (manager, plain, who, paused):
        assert await _needs(box, co, reader) == ([], "absent"), reader
    assert await _needs(box, other, other.owner) == ([], "ok")


async def test_a_second_press_and_a_sign_in_give_no_second_row(box) -> None:  # noqa: F811
    co = _company(box)
    who = co.person()
    await box.press(who, co)
    first, _ = await _needs(box, co, co.owner)
    await box.press(who, co)
    await box.sign_in(who)
    assert (await _needs(box, co, co.owner))[0] == first and len(first) == 1


async def test_a_person_with_no_free_seat_is_named_as_not_in_yet(box) -> None:  # noqa: F811
    co = _company(box, seats=0)
    who = co.person()
    await box.press(who, co)
    assert box.row(co, who)[0] == "invited"
    ((row,), _) = await _needs(box, co, co.owner)
    assert row["title"] == who
    assert row["detail"] == "Not in yet. Nobody approved this join."
    # The seat comes later, and the same row then says so.
    box.sql(co.org, "UPDATE app_user SET status = 'active' WHERE lower(email) = :e", e=who)
    ((after,), _) = await _needs(box, co, co.owner)
    assert after["id"] == row["id"] and after["detail"] == "Nobody approved this join."


async def test_only_a_join_by_domain_gives_a_row(box) -> None:  # noqa: F811
    co = _company(box)
    box.member(co, co.person())
    box.member(co, co.person(), status="invited")
    assert await _needs(box, co, co.owner) == ([], "ok")


# ── How a row ends ───────────────────────────────────────────────────────────


@pytest.mark.parametrize("change", [
    "status = 'suspended'", "status = 'removed'",
    f"created_at = now() - interval '{NOTICE_DAYS} days 1 minute'",
], ids=["suspended", "removed", "old"])
async def test_a_status_of_an_admin_or_the_age_ends_the_row(box, change) -> None:  # noqa: F811
    co = _company(box)
    gone, stays = co.person(), co.person()
    for who in (gone, stays):
        await box.press(who, co)
    assert len((await _needs(box, co, co.owner))[0]) == 2
    box.sql(co.org, f"UPDATE app_user SET {change} WHERE lower(email) = :e", e=gone)
    rows, _ = await _needs(box, co, co.owner)
    assert [r["title"] for r in rows] == [stays]
    # The mark is a fact of the row, so it does not end with the notice.
    assert (await _roster(box, co, co.owner))[gone].joined_by == "domain"


def _invite(name: str = "") -> Any:
    async def call(*, email: str, admin: UserContext) -> Any:
        return await members.invite_member(
            members.InviteRequest(email=email, display_name=name, roles=["member"]), admin=admin)
    return call


def _patch(**fields: Any) -> Any:
    async def call(*, email: str, admin: UserContext) -> Any:
        return await members.update_member(email, members.MemberPatch(**fields), admin=admin)
    return call


def _approval(box: Box, co: Company, email: str) -> tuple:  # noqa: F811
    return box.sql(co.org, "SELECT invited_by, invited_at, status FROM app_user "
                           "WHERE lower(email) = :e", e=email)[0]


SUSPEND, ACTIVATE = _patch(status="suspended"), _patch(status="active")


@pytest.mark.parametrize("seats,acts,ends", [
    (0, [_invite()], "invited"),
    (20, [_invite()], "active"),
    (20, [members.remove_member, _invite()], "invited"),
    (20, [SUSPEND, ACTIVATE], "active"),
    (0, [ACTIVATE], "active"),
], ids=["invite-who-waits", "invite-who-is-in", "remove-then-invite", "suspend-then-activate",
        "activate-who-waits"])
async def test_an_approval_by_the_real_route_ends_the_row_for_good(box, seats, acts, ends) -> None:  # noqa: F811
    """The acts of the Members page. The admin's own invite writes ``invited_by``."""
    co = _company(box, seats=seats)
    _member_admin_key(box, co)
    who, stays, plain = co.person(), co.person(), box.member(co, co.person())
    box.sql(co.org, "UPDATE app_user SET invited_by = 'first@x.example', "
                    "invited_at = now() - interval '9 days' WHERE lower(email) = :e", e=plain)
    for email in (who, stays):
        await box.press(email, co)
    pressed, ordinary = _approval(box, co, who)[1], _approval(box, co, plain)
    assert len((await _needs(box, co, co.owner))[0]) == 2

    for call in acts:
        await _act(box, co, call, who)
        await _act(box, co, call, plain)

    by, at, status = _approval(box, co, who)
    assert (by, status) == (co.owner, ends) and at > pressed
    assert [r["title"] for r in (await _needs(box, co, co.owner))[0]] == [stays]
    # An ordinary member keeps who invited them, and when.
    assert _approval(box, co, plain)[:2] == ordinary[:2]
    # For good: a later pause and its end bring nothing back, and name nobody new.
    for call in (SUSPEND, ACTIVATE):
        await _act(box, co, call, who)
    assert [r["title"] for r in (await _needs(box, co, co.owner))[0]] == [stays]
    assert _approval(box, co, who)[:2] == (by, at)
    assert (await _roster(box, co, co.owner))[who].joined_by == "domain"


async def test_a_member_whom_nobody_invited_stays_so_after_the_same_acts(box) -> None:  # noqa: F811
    """A founder or an old row has no ``invited_by`` and no ``joined_by``."""
    co = _company(box)
    _member_admin_key(box, co)
    plain = box.member(co, co.person())
    for call in (_invite(), SUSPEND, ACTIVATE):
        await _act(box, co, call, plain)
    assert _approval(box, co, plain) == (None, None, "active")


async def test_a_new_name_and_a_suspend_approve_nobody(box) -> None:  # noqa: F811
    co = _company(box)
    who = co.person()
    await box.press(who, co)
    before = _approval(box, co, who)[:2]
    await _act(box, co, _patch(display_name="New Name"), who)
    assert len((await _needs(box, co, co.owner))[0]) == 1
    await _act(box, co, SUSPEND, who)
    assert _approval(box, co, who) == (None, before[1], "suspended")


async def test_a_row_near_the_end_of_its_age_still_shows(box) -> None:  # noqa: F811
    co = _company(box)
    who = co.person()
    await box.press(who, co)
    box.sql(co.org, "UPDATE app_user SET created_at = now() - make_interval(days => :d) "
                    "+ interval '5 minutes' WHERE lower(email) = :e", d=NOTICE_DAYS, e=who)
    assert len((await _needs(box, co, co.owner))[0]) == 1


async def test_the_read_is_bounded_and_the_newest_come_first(box) -> None:  # noqa: F811
    co = _company(box)
    many = needs.PER_APP + 3
    box.sql(co.org, "INSERT INTO app_user (email, status, organization_id, joined_by, created_at) "
                    "SELECT 'j' || n || '-' || :u || '@x.example', 'active', CAST(:org AS uuid), "
                    "'domain', now() - make_interval(hours => n) FROM generate_series(1, :n) n",
            u=uuid.uuid4().hex[:8], n=many)
    async with tenant_engine_scope(box.dsn):
        user = await _user(co, co.owner)
        found = await needs.REGISTRY[SOURCE].run(user)
        assert len(await lately_joined(co.org, limit=2)) == 2
    assert found.capped and len(found.rows) == needs.PER_APP
    assert [r["title"].split("-")[0] for r in found.rows] == [
        f"j{n}" for n in range(1, needs.PER_APP + 1)]


# ── The tenant, the flag and a fault ─────────────────────────────────────────


@pytest.mark.parametrize("role", ["app", "owner"])
async def test_a_join_of_another_company_gives_no_row(box, role) -> None:  # noqa: F811
    """``owner`` bypasses RLS, so the predicate of the read is the fence there."""
    co, other = _company(box), _company(box)
    who = other.person()
    await box.press(who, other)
    dsn = box.dsn if role == "app" else box.ns.admin_engine.url.render_as_string(
        hide_password=False)
    assert await _needs(box, co, co.owner, dsn=dsn) == ([], "ok")
    ((row,), _) = await _needs(box, other, other.owner, dsn=dsn)
    assert row["title"] == who


async def test_with_the_flag_off_for_a_company_the_notice_goes_and_the_mark_stays(box) -> None:  # noqa: F811
    co, other = _company(box), _company(box)
    who, there = co.person(), other.person()
    await box.press(who, co)
    await box.press(there, other)
    box.patch.setenv("DOMAIN_JOIN_ORGS", other.org)
    get_settings.cache_clear()
    assert await _needs(box, co, co.owner) == ([], "absent")
    assert len((await _needs(box, other, other.owner))[0]) == 1
    assert (await _roster(box, co, co.owner))[who].joined_by == "domain"


async def test_a_fault_hides_no_row_of_another_source_and_logs_no_address(
        box, caplog) -> None:  # noqa: F811
    co = _company(box)
    who = co.person()
    await box.press(who, co)

    async def _other(_user: UserContext) -> needs.Found:
        row = needs._item(id="tasks:t1", app="tasks", kind="due_today", title="A task",
                          detail=None, href="/projects?task=t1", at=None)
        return needs.Found([row], 1, capped=False)

    after = needs.Provider("after", ("chat",), _other, frozenset({"due_today"}))
    box.sql(co.org, "ALTER TABLE app_user RENAME COLUMN joined_by TO joined_by_gone")
    try:
        with caplog.at_level(logging.DEBUG):
            async with tenant_engine_scope(box.dsn):
                user = await _user(co, co.owner)
                run = await needs.run_providers(
                    user, [needs.REGISTRY[SOURCE], after], budget_s=20.0, timeout_s=20.0,
                    event="shell.needs")
    finally:
        box.sql(co.org, "ALTER TABLE app_user RENAME COLUMN joined_by_gone TO joined_by")
    assert run.sources == {SOURCE: "failed", "after": "ok"}
    assert [i["id"] for i in run.items] == ["tasks:t1"]
    with caplog.at_level(logging.DEBUG):
        assert len((await _needs(box, co, co.owner))[0]) == 1
    said = [r.getMessage() for r in caplog.records if SOURCE in r.getMessage()]
    assert len(said) == 2, "control: each run wrote its line"
    assert who not in caplog.text


# ── The Members list, and the Remove act on both planes ──────────────────────


async def test_the_members_list_marks_only_a_person_who_joined_by_domain(box) -> None:  # noqa: F811
    co, other = _company(box), _company(box)
    plain, who, there = box.member(co, co.person()), co.person(), other.person()
    await box.press(who, co)
    await box.press(there, other)
    seen = await _roster(box, co, co.owner)
    assert {e: r.joined_by for e, r in seen.items()} == {co.owner: "", plain: "", who: "domain"}


@pytest.mark.parametrize("seats", [20, 0], ids=["with-a-seat", "with-no-seat"])
async def test_remove_takes_the_joiner_out_on_both_planes_and_bars_the_join(box, seats) -> None:  # noqa: F811
    """The act of the person page: ``DELETE /admin/members/{email}``. A removed
    person who presses Join again does not come back, and gets no second row."""
    co = _company(box, seats=seats)
    _member_admin_key(box, co)
    who = co.person()
    await box.press(who, co)
    now = "active" if seats else "invited"
    assert box.row(co, who)[0] == box.row(co, who)[3] == now
    assert box.there(co, who)[0] == now and box.there(co, who)[2] == (1 if seats else 0)

    await _act(box, co, members.remove_member, who)

    assert box.row(co, who) == ("removed", [], "domain", "removed")
    assert box.there(co, who)[0] == "removed" and box.there(co, who)[2] == 0
    assert await _needs(box, co, co.owner) == ([], "ok")
    assert await box.press(who, co) == "ask-admin"
    assert await box.press(who.replace("@", "+again@"), co) == "ask-admin"
    assert box.row(co, who)[0] == "removed" and len(box.joiners(co)) == 1


async def test_after_a_purge_the_console_still_bars_the_person(box) -> None:  # noqa: F811
    """"Delete permanently" deletes the tenant row, so no notice stays. The Console
    keeps ``removed``, and the next press writes nothing."""
    co = _company(box)
    _member_admin_key(box, co)
    who = co.person()
    await box.press(who, co)
    await _act(box, co, members.purge_member, who)
    assert box.row(co, who) is None and box.there(co, who)[0] == "removed"
    assert await box.press(who, co) == "ask-admin"
    assert box.row(co, who) is None and box.there(co, who)[0] == "removed"
    assert await _needs(box, co, co.owner) == ([], "ok")


async def test_after_a_purge_that_the_console_did_not_hear(box) -> None:  # noqa: F811
    """The Console still says ``active``, so the press is refused (``console_active``)."""
    co = _company(box)
    _member_admin_key(box, co)
    who = co.person()
    await box.press(who, co)
    box.script["/registry/members/remove"] = [None]
    await _act(box, co, members.purge_member, who)
    assert box.row(co, who) is None and box.there(co, who)[0] == "active"
    assert await box.press(who, co) == "ask-admin"
    assert await _needs(box, co, co.owner) == ([], "ok")
