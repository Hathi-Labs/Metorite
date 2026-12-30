"""WS-STU BRAIN-11, R8: the late Studio records of the member, on a real database.

Spec: ``project-docs/specs/ai_studio_rows/BRAIN-11.md``. Code:
``objects_store.late_timers`` and ``late_records``, ``studio/late_records.py``
and the My Day source ``studio_late``. The checks with no database are in
``test_feed_studio_late.py``.

The apps, the installs and the records go through the real routes and the real
store. The CRM records go through the real CRM routes. Each read runs as the app
role with no BYPASSRLS, so FORCE RLS binds it. Two organizations.

⚠️ It SKIPS without ``TENANT_LADDER_DATABASE_URL``, and a skip is not a pass.

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_feed_studio_late_r8.py -v -rs

**The world.** Owen owns each app of org A. Ana and Cy are in the group that
installs it, and Ben is not. Zed owns the app of org B.
"""

from __future__ import annotations

import json
import uuid
from collections.abc import Sequence
from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace
from typing import Any
from zoneinfo import ZoneInfo

import pytest

pytest.importorskip("sqlalchemy")

# The gateway imports these routes at its start. A cold import takes longer than
# the budget of one read.
import gateway.routes.crm
import gateway.routes.studio.invoke  # noqa: F401
from acb_common import get_settings
from acb_common.db import bind_tenant, get_engine, release_tenant, tenant_session
from acb_common.studio_access import Viewer
from acb_common.studio_rules import parse_rules
from gateway.package_host.viewer import version_app
from gateway.routes.shell import feed, needs
from gateway.studio import late_records, objects_store, packages_store
from sqlalchemy import event, text

from tests.unit import test_studio_search_r8 as base
from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_crm_find_and_page_r8 import _make, _native, ns  # noqa: F401
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_studio_search_r8 import (  # noqa: F401
    ANA,
    BEN,
    OPS,
    OWEN,
    PUBLISHER,
    TAG,
    ZED,
    _run,
    world,
)

pytestmark = _DB_GATE

CY = f"cy.{TAG}@c5a.test"
#: The rights that open the CRM for a member. Cy holds none of them.
CRM = ("feature:studio", "feature:crm", "admin:access:manage")
FIRM = f"Acme {TAG}"

FIELDS: list[dict[str, Any]] = [
    {"key": "title", "type": "text"},
    {"key": "due", "type": "datetime", "hot": True},
    {"key": "seen", "type": "datetime", "hot": True},
    {"key": "stage", "type": "select", "options": ["open", "closed"], "hot": True},
    {"key": "owner", "type": "person", "hot": True},
    {"key": "watcher", "type": "person", "hot": True},
    {"key": "customer", "type": "relation", "to": "crm.company"},
]
RULE: dict[str, Any] = {
    "name": "sla", "kind": "timer", "field": "due", "warn_before": 3600, "person": "owner",
    "pause": {"field": "stage", "in": ["closed"]}}


def _without(rule: dict[str, Any], *keys: str) -> dict[str, Any]:
    return {k: v for k, v in rule.items() if k not in keys}


def _manifest(mid: str, *, rules: list[dict[str, Any]] | None = None, access: Any = None,
              fields: list[dict[str, Any]] | None = None, read: bool = True,
              names: Sequence[str] = ("claim",)) -> dict[str, Any]:
    obj: dict[str, Any] = {"name": "claim", "label": "Claim", "fields": fields or FIELDS,
                           "rules": [RULE] if rules is None else rules}
    doc: dict[str, Any] = {
        "studio": 1, "id": mid, "name": "Claims", "purpose": "Track claims.", "objects": [{**obj, "name": n} for n in names],
        "actions": [{"id": f"claims_{n}", "uses": f"object:{n}.list"} if read else
                    {"id": f"add_{n}", "uses": f"object:{n}.create"} for n in names]}
    if access is not None:
        doc["roles"] = [a["role"] for a in access]
        for one in doc["objects"]:
            one["access"] = access
    return doc


async def _publish(org: str, owner: str, pid: str) -> None:
    status, got = await base._call("publish", org, owner, pid, payload={})
    assert status == 200, got


async def _app(org: str, owner: str, *, publish: bool = True, **kw: Any) -> str:
    mid = f"c5a{TAG}-app{next(base._COUNTER)}"
    status, got = await base._call("create_package", org, owner, payload=_manifest(mid, **kw))
    assert status == 200, got
    pid = str(got["package"]["id"])
    base._MIDS[pid] = mid
    if publish:
        await _publish(org, owner, pid)
    return pid


async def _next(org: str, owner: str, pid: str, **kw: Any) -> None:
    """Publish the next version, with the manifest that *kw* gives."""
    status, got = await base._call("save_draft", org, owner, pid,
                                   payload=_manifest(base._MIDS[pid], **kw))
    assert status == 200, got
    await _publish(org, owner, pid)


async def _install(org: str, owner: str, pid: str) -> None:
    status, got = await base._call("install_package", org, owner, pid, payload={"scope": OPS},
                                   grants=PUBLISHER)
    assert status == 201, got


async def _shared(world: Any, **kw: Any) -> str:  # noqa: F811
    pid = await _app(world.a, OWEN, **kw)
    await _install(world.a, OWEN, pid)
    return pid


def _db_iso(w: Any, offset: str) -> str:
    """The DB clock plus *offset*, as the value of a datetime field."""
    with w.p.admin_engine.connect() as c:
        return str(c.execute(text(
            "SELECT to_char((now() + CAST(:o AS interval)) AT TIME ZONE 'UTC', "
            "'YYYY-MM-DD\"T\"HH24:MI:SS.US\"Z\"')"), {"o": offset}).scalar())


async def _claim(w: Any, pid: str, owner: str | None, due: str = "-5 days", *,
                 org: str | None = None, by: str = OWEN, name: str = "claim", **more: Any) -> str:
    data = {"title": "Broken pump", "due": _db_iso(w, due), "stage": "open", **more}
    if owner is not None:
        data["owner"] = owner
    return await base._write(org or w.a, by, pid, name, data)


async def _found(org: str, email: str, grants: tuple[str, ...] = CRM) -> needs.Found:
    """What the provider ``studio_late`` gives *email*, as the feed runs it."""
    token = bind_tenant(org)
    try:
        return await needs.REGISTRY["studio_late"].run(base._user(org, email, grants))
    finally:
        release_tenant(token)


def _built(found: needs.Found) -> list[dict[str, Any]]:
    now = datetime.now(UTC)
    return feed.build_cards(found.signals(), now, ZoneInfo("UTC"), now.date())


async def _cards(org: str, email: str, grants: tuple[str, ...] = CRM) -> list[dict[str, Any]]:
    return _built(await _found(org, email, grants))


def _rids(cards: list[dict[str, Any]]) -> list[str]:
    return [c["entity"]["id"] for c in cards]


def _role(w: Any, pid: str, **members: str) -> None:
    """Give each role of the install to one member (SHARE-1a)."""
    with w.p.admin_engine.begin() as c:
        assert c.execute(text(
            "UPDATE package_install SET role_map = CAST(:m AS jsonb) "
            "WHERE app_id = CAST(:p AS uuid) AND scope_kind = 'group'"), {
                "m": json.dumps({r: [m] for r, m in members.items()}), "p": pid}).rowcount == 1


@pytest.fixture
def late(world, ns, monkeypatch):  # noqa: F811
    """The world of the Studio search, with Cy, the CRM and the flags. The store
    budget is wide, because these tests prove the rules and not the speed."""
    settings = get_settings()
    monkeypatch.setattr(settings, "studio_core_names_orgs", "*", raising=False)
    monkeypatch.setattr(settings, "studio_app_roles_orgs", "*", raising=False)
    monkeypatch.setattr(settings, "studio_field_sensitivity_orgs", "*", raising=False)
    monkeypatch.setattr(late_records, "STORE_BUDGET_S", 20.0)
    monkeypatch.setattr(late_records, "NAMES_BUDGET_S", 20.0)
    with world.p.admin_engine.begin() as c:
        uid = c.execute(text(
            "INSERT INTO app_user (email, display_name, role, status, organization_id) "
            "VALUES (:e, :e, 'employee', 'active', :o) RETURNING id"),
            {"e": CY, "o": world.a}).scalar_one()
        c.execute(text(
            "INSERT INTO org_group_member (group_id, user_id, organization_id) "
            "SELECT id, :u, organization_id FROM org_group WHERE slug = :s"),
            {"u": uid, "s": OPS.removeprefix("group:")})
    return world


@pytest.fixture
async def firm(late, ns) -> str:  # noqa: F811
    """A company of org A in the CRM."""
    await _native(ns, late.a)
    return await _make(ns, late.a, "/crm/organizations", {"name": FIRM})


async def _scoped(w: Any, fn: Any) -> Any:
    """As :func:`_run`, for a test that is async already."""
    async with tenant_engine_scope(w.p.app_url.render_as_string(hide_password=False)):
        return await fn()


# ── 1: the person field ─────────────────────────────────────────────────────

def test_r8_the_member_that_the_record_names_gets_one_card(late) -> None:
    async def go() -> Any:
        pid = await _shared(late)
        rid = await _claim(late, pid, ANA)
        await _claim(late, pid, None)  # it names nobody
        return pid, rid, await _cards(late.a, ANA), await _cards(late.a, CY), \
            await _cards(late.a, BEN), await _cards(late.a, OWEN)

    pid, rid, ana, *others = _run(late, go)
    [card] = ana
    assert card["signal_id"] == f"studio_late:{pid}:claim:{rid}"
    assert card["title"] == "Broken pump" and card["why"].startswith("5 days late. Due on ")
    assert card["group"] == "needs_you" and card["facts"]["linked"] is None
    # The link that the bell uses too. It names the app and the record.
    href = needs.timer_href(pid, "claim", rid)
    assert [(a["way"], a["href"]) for a in card["acts"]] == [("open", href)]
    assert card["href"] == href and pid in href and rid in href
    # Cy opens the app too, and Owen owns it, but the record names Ana.
    assert others == [[], [], []]


# ── 2: the pause ────────────────────────────────────────────────────────────

def test_r8_a_record_in_a_pause_value_gives_no_card(late) -> None:
    async def go() -> Any:
        pid = await _shared(late)
        shut = await _claim(late, pid, ANA, stage="closed")
        open_ = await _claim(late, pid, ANA)
        return shut, open_, await _cards(late.a, ANA)

    _shut, open_, cards = _run(late, go)
    assert _rids(cards) == [open_]


def test_r8_an_object_with_paused_records_only_ends_at_the_first_read(late) -> None:
    """The pause clause is in the first statement too, so a closed record costs no
    place among the ten timers."""
    async def go() -> Any:
        pid = await _shared(late)
        await _claim(late, pid, ANA, stage="closed")
        async with tenant_session(late.a) as db:
            return await objects_store.late_timers(db, Viewer(ANA), budget_s=20)

    assert _run(late, go) == ((), False)


@pytest.mark.parametrize("gone", ["pause", "person"])
def test_r8_a_timer_with_no_pause_or_no_person_gives_no_card(late, gone) -> None:
    """The first statement leaves the timer out, and so does the store read of one
    timer. Each check is proved alone."""
    # A timer with no person takes no warn time (E9c-1).
    rule = _without(RULE, gone, *(["warn_before"] if gone == "person" else []))

    async def go() -> Any:
        pid = await _shared(late, rules=[rule])
        rid = await _claim(late, pid, ANA)
        async with tenant_session(late.a) as db:
            timers = await objects_store.late_timers(db, Viewer(ANA), budget_s=20)
            obj = await objects_store.get_object_by_name(db, "claim", package_id=pid)
            read = await objects_store.late_records(
                db, Viewer(ANA), objects_store.LateTimer(obj.id, pid, "claim", "sla"),
                parse_rules([rule]), app=objects_store.OWNER_READ,
                limit=5, budget_s=20)
        return rid, await _cards(late.a, ANA), timers, read

    _rid, cards, timers, read = _run(late, go)
    assert cards == [] and timers == ((), False) and read is None


# ── 3: the clock and the window ─────────────────────────────────────────────

def test_r8_the_db_clock_decides_that_a_record_is_late(late, monkeypatch) -> None:
    """The app clock runs three hours ahead. A record that is due in one minute by
    the DB clock still gives no card, and neither does one of 91 days ago."""
    real = datetime

    class _Ahead(datetime):
        @classmethod
        def now(cls, tz=None):  # type: ignore[override]
            return real.now(tz) + timedelta(hours=3)

    monkeypatch.setattr(objects_store, "datetime", _Ahead)

    async def go() -> Any:
        pid = await _shared(late)
        await _claim(late, pid, ANA, "1 minute")
        await _claim(late, pid, ANA, "-91 days")
        none = await _cards(late.a, ANA)
        now = await _claim(late, pid, ANA, "-1 second")
        old = await _claim(late, pid, ANA, "-89 days")
        return none, now, old, await _cards(late.a, ANA)

    none, now, old, cards = _run(late, go)
    assert none == [] and _rids(cards) == [old, now]


# ── 4 and 5: the row rules, the hidden fields and the sensitive fields ──────

def test_r8_a_row_rule_binds_the_read(late) -> None:
    access = [{"role": "desk", "read": {"where": "watcher = $me"}}]

    async def go() -> Any:
        pid = await _shared(late, access=access)
        out = await _claim(late, pid, ANA, watcher=OWEN)
        mine = await _claim(late, pid, ANA, watcher=ANA)
        no_role = await _cards(late.a, ANA)
        _role(late, pid, desk=ANA)
        # The store read alone keeps the rule: the open read of the records would
        # hide a leak of this statement.
        async with tenant_session(late.a) as db:
            obj = await objects_store.get_object_by_name(db, "claim", package_id=pid)
            rows, _more = await objects_store.late_records(
                db, Viewer(ANA, roles=frozenset({"desk"})),
                objects_store.LateTimer(obj.id, pid, "claim", "sla"),
                parse_rules([RULE]),
                app=objects_store.OWNER_READ, limit=5, budget_s=20)
        return out, mine, no_role, [r.record_id for r in rows], await _cards(late.a, ANA)

    _out, mine, no_role, rows, cards = _run(late, go)
    assert no_role == [] and rows == [mine] and _rids(cards) == [mine]


@pytest.mark.parametrize("hide", ["due", "owner"])
def test_r8_a_hidden_due_or_person_field_gives_no_card(late, hide) -> None:
    access = [{"role": "blind", "read": "all", "hide": [hide]},
              {"role": "clerk", "read": "all"}]

    async def go() -> Any:
        pid = await _shared(late, access=access)
        await _claim(late, pid, ANA)
        _role(late, pid, blind=ANA)
        blind = await _cards(late.a, ANA)
        _role(late, pid, clerk=ANA)
        return blind, await _cards(late.a, ANA)

    blind, clerk = _run(late, go)
    assert blind == [] and len(clerk) == 1


@pytest.mark.parametrize("how", ["hidden", "personal"])
def test_r8_a_title_or_a_link_that_the_member_may_not_read_stays_out(late, ns, how) -> None:  # noqa: F811
    """A hidden title and a sensitive title give "A record of Claim". A hidden
    and a sensitive relation give no name, also when the CRM opens the company."""
    import asyncio

    def doc(key: str) -> dict[str, Any]:
        if how == "hidden":
            return {"access": [{"role": "guest", "read": "all", "hide": [key]}]}
        return {"fields": [{**f, **({"sensitivity": "personal"} if f["key"] == key else {})}
                           for f in FIELDS]}

    async def make() -> str:
        await _native(ns, late.a)
        return await _make(ns, late.a, "/crm/organizations", {"name": FIRM})

    company = asyncio.run(make())

    async def go() -> Any:
        out = {}
        for key in ("title", "customer"):
            pid = await _shared(late, **doc(key))
            rid = await _claim(late, pid, ANA, title="SECRET-TITLE", customer={"id": company})
            if how == "hidden":
                _role(late, pid, guest=ANA)
            out[key] = [c for c in await _cards(late.a, ANA) if c["entity"]["id"] == rid]
        return out

    got = _run(late, go)
    [title], [link] = got["title"], got["customer"]
    assert title["title"] == "A record of Claim" and "SECRET-TITLE" not in json.dumps(title)
    assert title["facts"]["linked"] == FIRM
    assert link["title"] == "SECRET-TITLE" and link["facts"]["linked"] is None
    assert FIRM not in json.dumps(link) and company not in json.dumps(link)


def test_r8_a_sensitive_title_stays_out_for_the_owner_too(late) -> None:
    """The viewer names no surface, so the mark of a chat does not show either."""
    fields = [{**f, **({"sensitivity": "restricted"} if f["key"] == "title" else {})}
              for f in FIELDS]

    async def go() -> Any:
        pid = await _app(late.a, OWEN, fields=fields, access=[{"role": "hr", "read": "all"}])
        await _claim(late, pid, OWEN, title="SECRET-TITLE")
        return await _cards(late.a, OWEN)

    [card] = _run(late, go)
    assert card["title"] == "A record of Claim" and "SECRET" not in json.dumps(card)


# ── 6: the linked name is read as the member ────────────────────────────────

async def test_r8_the_crm_decides_who_reads_the_linked_name(late, firm) -> None:
    """Ana, Cy and Owen hold the same record rights. The CRM refuses Cy, so his
    card says nothing about a company, and nothing says that a link exists."""
    async def go() -> Any:
        pid = await _shared(late)
        for who in (ANA, CY):
            await _claim(late, pid, who, customer={"id": firm})
        plain = await _claim(late, pid, CY)
        return (plain, await _cards(late.a, ANA),
                await _cards(late.a, CY, ("feature:studio",)))

    plain, [ana], cy = await _scoped(late, go)
    assert ana["facts"]["linked"] == FIRM and ana["why"].startswith(f"5 days late. For {FIRM}. Due on ")
    assert firm not in json.dumps(ana)
    assert len(cy) == 2
    for card in cy:
        assert FIRM not in json.dumps(card) and firm not in json.dumps(card)
    # The card with a closed link reads as the card with no link.
    with_link, without = sorted(cy, key=lambda c: c["entity"]["id"] == plain)
    assert with_link["facts"].keys() == without["facts"].keys()
    assert with_link["why"] == without["why"] and with_link["facts"]["linked"] is None


async def test_r8_an_id_of_no_record_and_the_flag_off_give_no_name(late, firm, monkeypatch) -> None:
    async def go() -> Any:
        pid = await _shared(late)
        await _claim(late, pid, ANA, customer={"id": str(uuid.uuid4())})
        gone = await _cards(late.a, ANA)
        await _claim(late, pid, ANA, "-6 days", customer={"id": firm})
        monkeypatch.setattr(get_settings(), "studio_core_names_orgs", "")
        off = await _cards(late.a, ANA)
        monkeypatch.setattr(get_settings(), "studio_core_names_orgs", "*")
        return gone, off, await _cards(late.a, ANA)

    [gone], off, on = await _scoped(late, go)
    assert gone["facts"]["linked"] is None
    assert [c["facts"]["linked"] for c in off] == [None, None]
    assert [c["facts"]["linked"] for c in on] == [FIRM, None]


async def test_r8_the_store_session_is_closed_before_the_names(late, firm, monkeypatch) -> None:
    held: list[int] = []
    real = late_records._linked_names

    async def spy(*a: Any) -> Any:
        held.append(get_engine().sync_engine.pool.checkedout())
        return await real(*a)

    monkeypatch.setattr(late_records, "_linked_names", spy)

    async def go() -> Any:
        pid = await _shared(late)
        await _claim(late, pid, ANA, customer={"id": firm})
        return await _cards(late.a, ANA)

    [card] = await _scoped(late, go)
    assert held == [0] and card["facts"]["linked"] == FIRM


async def test_r8_a_merged_record_gives_the_name_of_the_kept_one(late, firm, monkeypatch) -> None:
    """BRAIN-12b. The card asks the door for the name, so it follows a CRM merge too."""
    for flag in ("crm_recycle_bin_orgs", "crm_merge_orgs", "crm_merge_app_links_orgs"):
        monkeypatch.setattr(get_settings(), flag, "*", raising=False)
    gone = str(uuid.uuid4())
    with late.p.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO crm_merged_ids (organization_id, entity, gone_id, kept_id, merged_at) "
            "VALUES (CAST(:o AS uuid), 'organizations', CAST(:g AS uuid), CAST(:k AS uuid), now())"),
            {"o": late.a, "g": gone, "k": firm})

    async def go() -> Any:
        pid = await _shared(late)
        await _claim(late, pid, ANA, customer={"id": gone})
        return await _cards(late.a, ANA)

    [card] = await _scoped(late, go)
    with late.p.admin_engine.begin() as c:
        c.execute(text("DELETE FROM crm_merged_ids WHERE gone_id = CAST(:g AS uuid)"), {"g": gone})
    assert card["facts"]["linked"] == FIRM


# ── 7: another organization ─────────────────────────────────────────────────

def test_r8_a_record_of_org_b_reaches_no_member_of_org_a(late) -> None:
    async def go() -> Any:
        pid = await _app(late.b, ZED)
        # The record of org B names Ana of org A, and Zed.
        await _claim(late, pid, ANA, org=late.b, by=ZED)
        rid = await _claim(late, pid, ZED, org=late.b, by=ZED)
        async with tenant_session(late.a) as db:
            timers = await objects_store.late_timers(db, Viewer(ANA), budget_s=20)
            role = (await db.execute(text(
                "SELECT rolsuper OR rolbypassrls FROM pg_roles WHERE rolname = current_user"
            ))).scalar_one()
        return rid, timers, role, await _cards(late.a, ANA), await _cards(late.a, ZED), \
            await _cards(late.b, ZED)

    rid, timers, role, ana, zed_in_a, zed = _run(late, go)
    assert role is False
    assert timers == ((), False) and ana == [] and zed_in_a == []
    assert _rids(zed) == [rid]


def test_r8_the_org_predicate_binds_a_session_that_bypasses_rls(late) -> None:
    """The superuser is not held by RLS, so only the text of the statement keeps
    org B out."""
    import asyncio

    async def seed() -> None:
        pid = await _app(late.b, ZED)
        await _claim(late, pid, ANA, org=late.b, by=ZED)

    _run(late, seed)

    async def go() -> Any:
        dsn = late.p.admin_engine.url.render_as_string(hide_password=False)
        async with tenant_engine_scope(dsn):
            out = []
            for org in (late.a, late.b):
                async with tenant_session(org) as db:
                    out.append(len((await objects_store.late_timers(
                        db, Viewer(ANA), budget_s=20))[0]))
            return out

    assert asyncio.run(go()) == [0, 1]


# ── 8 and 9: the app and its version ────────────────────────────────────────

def test_r8_an_app_that_does_not_run_gives_no_card(late) -> None:
    async def go() -> Any:
        out: dict[str, Any] = {}
        draft = await _app(late.a, OWEN, publish=False)
        async with tenant_session(late.a) as db:
            await objects_store.sync_objects(
                db, OWEN, package_id=draft,
                objects=[{"name": "claim", "fields": FIELDS, "rules": [RULE]}])
        await _claim(late, draft, OWEN)
        async with tenant_session(late.a) as db:
            timers, _ = await objects_store.late_timers(db, Viewer(OWEN), budget_s=20)
        assert len(timers) == 1, "control: the store holds a late record of the draft"
        out["draft"] = await _cards(late.a, OWEN)

        pid = await _shared(late)
        for who in (ANA, OWEN):
            await _claim(late, pid, who)
        out["runs"] = [len(await _cards(late.a, w)) for w in (ANA, OWEN)]
        async with tenant_session(late.a) as db:
            assert await packages_store.pause_package(db, OWEN, pid)
        out["paused"] = [await _cards(late.a, w) for w in (ANA, OWEN)]
        async with tenant_session(late.a) as db:
            assert await packages_store.resume_package(db, OWEN, pid)
        out["again"] = [len(await _cards(late.a, w)) for w in (ANA, OWEN)]
        with late.p.admin_engine.begin() as c:
            c.execute(text("UPDATE apps SET status = 'archived' WHERE id = CAST(:p AS uuid)"),
                      {"p": pid})
        out["archived"] = [await _cards(late.a, w) for w in (ANA, OWEN)]
        with late.p.admin_engine.begin() as c:
            c.execute(text("UPDATE apps SET status = 'live' WHERE id = CAST(:p AS uuid)"),
                      {"p": pid})
            assert c.execute(text(
                "DELETE FROM package_install WHERE app_id = CAST(:p AS uuid) "
                "AND scope_kind = 'group'"), {"p": pid}).rowcount == 1
        out["removed"] = await _cards(late.a, ANA)
        out["owner"] = len(await _cards(late.a, OWEN))
        return out

    out = _run(late, go)
    assert out["draft"] == []
    assert out["runs"] == out["again"] == [1, 1]
    assert out["paused"] == out["archived"] == [[], []]
    assert out["removed"] == [] and out["owner"] == 1


def test_r8_the_installed_version_decides_and_not_the_newest_publish(late) -> None:
    """Version 1 has no bell timer, and version 2 has one. Ana runs version 1."""
    async def go() -> Any:
        pid = await _shared(late, rules=[_without(RULE, "warn_before", "person")])
        await _next(late.a, OWEN, pid)
        for who in (ANA, OWEN):
            await _claim(late, pid, who)
        async with tenant_session(late.a) as db:
            timers, _ = await objects_store.late_timers(db, Viewer(ANA), budget_s=20)
        return len(timers), await _cards(late.a, ANA), await _cards(late.a, OWEN)

    timers, ana, owen = _run(late, go)
    assert timers == 1, "control: the stored rule gives a timer"
    assert ana == [] and len(owen) == 1


def test_r8_a_version_with_no_read_action_or_no_field_gives_no_card(late) -> None:
    """The installed version must declare a read action, and the pause field."""
    slim = [f for f in FIELDS if f["key"] != "stage"]

    async def go() -> Any:
        closed = await _shared(late, read=False)
        await _claim(late, closed, ANA)
        no_action = await _cards(late.a, ANA)
        old = await _shared(late, fields=slim, rules=[])
        await _next(late.a, OWEN, old)
        rid = await _claim(late, old, ANA)
        no_rule = await _cards(late.a, ANA)
        # The store read alone, with a version that has a rule and not its field.
        rows = []
        async with tenant_session(late.a) as db:
            obj = await objects_store.get_object_by_name(db, "claim", package_id=old)
            for fields in (slim, FIELDS):
                app = version_app(old, 1, _manifest("x", fields=fields))
                got = await objects_store.late_records(
                    db, Viewer(ANA), objects_store.LateTimer(obj.id, old, "claim", "sla"),
                    parse_rules([RULE]), app=app, limit=5, budget_s=20)
                rows.append(None if got is None else [r.record_id for r in got[0]])
        return no_action, no_rule, rows, rid

    no_action, no_rule, rows, rid = _run(late, go)
    assert no_action == [] and no_rule == [] and rows == [None, [rid]]


# ── 12: the bell and My Day never hold one timer together ───────────────────

def test_r8_a_record_moves_from_the_bell_to_my_day_at_its_due_time(late, monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "studio_timer_bell_orgs", "*", raising=False)

    async def bell() -> list[str]:
        token = bind_tenant(late.a)
        try:
            found = await needs._studio_timers(base._user(late.a, ANA, CRM))
        finally:
            release_tenant(token)
        return [r["id"].rsplit(":", 1)[1] for r in found.rows]

    async def go() -> Any:
        pid = await _shared(late)
        rid = await _claim(late, pid, ANA, "30 minutes")
        before = (await bell(), _rids(await _cards(late.a, ANA)))
        async with tenant_session(late.a) as db:
            obj = await objects_store.get_object_by_name(db, "claim", package_id=pid)
            assert await objects_store.update_record(
                db, OWEN, obj.id, rid, {"due": _db_iso(late, "-1 minute")}, package_id=pid,
                viewer=Viewer(OWEN)) is not None
        return rid, before, (await bell(), _rids(await _cards(late.a, ANA)))

    rid, before, after = _run(late, go)
    assert before == ([rid], []) and after == ([], [rid])


def test_r8_two_late_timers_of_one_record_give_one_card_for_the_oldest(late) -> None:
    second = {**RULE, "name": "look", "field": "seen"}

    async def go() -> Any:
        pid = await _shared(late, rules=[RULE, second])
        rid = await _claim(late, pid, ANA, "-2 days", seen=_db_iso(late, "-9 days"))
        return rid, await _cards(late.a, ANA)

    rid, cards = _run(late, go)
    assert _rids(cards) == [rid] and cards[0]["why"].startswith("9 days late.")


def test_r8_each_source_place_is_filled_so_a_dismiss_makes_room(late, monkeypatch) -> None:
    """The source gives up to PER_APP cards, the oldest due first, as the other
    sources do. A card that the member dismissed leaves the feed, and the sixth
    record still shows. One more record than PER_APP sets ``capped``."""
    async def go() -> Any:
        one, two = await _shared(late), await _shared(late)
        ids = [await _claim(late, one if day % 2 else two, ANA, f"-{day} days")
               for day in range(1, needs.PER_APP + 1)]
        full = await _found(late.a, ANA)
        await _claim(late, one, ANA, "-60 days")
        return ids, full, await _found(late.a, ANA)

    ids, full, over = _run(late, go)
    assert late_records.MAX_CARDS == needs.PER_APP
    assert [x.entity["id"] for x in full.signals()] == ids[::-1]
    assert full.capped is False and full.total == needs.PER_APP
    assert len(over.signals()) == needs.PER_APP and over.capped is True


# ── The rights come before the limits (review of PR 5108) ───────────────────

def _many_apps(w: Any, owner: str, count: int, status: str = "live") -> None:
    """*count* apps of *owner* in org A, each with one late record that names Ana.
    Each due time is older than the one of :func:`_claim`."""
    tag = uuid.uuid4().hex[:6]
    binds = {"t": f"c5a{TAG}-{tag}-", "e": owner, "o": w.a, "s": status, "n": count,
             "r": json.dumps([RULE]), "d": json.dumps(_manifest(f"c5a{TAG}-{tag}")), "me": ANA}
    with w.p.admin_engine.begin() as c:
        c.execute(text(
            "WITH p AS (INSERT INTO apps (slug, name, owner_email, organization_id, status, "
            "workspace_path, format, manifest, live_version) SELECT :t || n, 'Claims', :e, "
            "CAST(:o AS uuid), :s, '', 'manifest', CAST(:d AS jsonb), 1 "
            "FROM generate_series(1, CAST(:n AS int)) n RETURNING id), "
            "v AS (INSERT INTO app_versions (app_id, version, manifest, bundle_html, "
            "bundle_sha256, published_by, organization_id) SELECT id, 1, CAST(:d AS jsonb), '', "
            "'', :e, CAST(:o AS uuid) FROM p) "
            "INSERT INTO studio_objects (organization_id, package_id, name, label, constraints, "
            "created_by) SELECT CAST(:o AS uuid), id, 'claim', 'Claim', CAST(:r AS jsonb), :e "
            "FROM p"), binds)
        mine = ("FROM studio_objects o JOIN apps a ON a.id = o.package_id "
                "WHERE a.slug LIKE :t || '%'")
        c.execute(text(
            "INSERT INTO studio_object_fields (organization_id, object_id, key, type, hot) "
            "SELECT o.organization_id, o.id, f.k, f.t, true "
            "FROM (VALUES ('due', 'datetime'), ('owner', 'person')) f(k, t), "
            "studio_objects o JOIN apps a ON a.id = o.package_id WHERE a.slug LIKE :t || '%'"),
            binds)
        c.execute(text(
            "INSERT INTO studio_records (organization_id, object_id, data, created_by, "
            f"updated_by) SELECT o.organization_id, o.id, '{{}}', :e, :e {mine}"), binds)
        c.execute(text(
            "INSERT INTO studio_record_hot (organization_id, object_id, record_id, field_key, "
            "v_text, v_ts) SELECT r.organization_id, r.object_id, r.id, f.k, "
            "CASE f.k WHEN 'owner' THEN :me END, "
            "CASE f.k WHEN 'due' THEN now() - interval '30 days' END "
            "FROM (VALUES ('owner'), ('due')) f(k), studio_records r "
            "JOIN studio_objects o ON o.id = r.object_id JOIN apps a ON a.id = o.package_id "
            "WHERE a.slug LIKE :t || '%'"), binds)


def _said(monkeypatch: Any) -> list[tuple[str, dict[str, Any]]]:
    """Each log line of the source."""
    said: list[tuple[str, dict[str, Any]]] = []
    monkeypatch.setattr(late_records, "_log", SimpleNamespace(
        warning=lambda name, **kw: said.append((name, kw))))
    return said


def _answer(found: needs.Found) -> tuple[Any, ...]:
    return (found.rows, found.total, found.capped, found.signals(), found.next_edge)


def test_r8_hidden_timers_take_no_place_and_say_nothing(late) -> None:
    """12 late timers in archived apps of Ana, and 12 in live apps of Owen that she
    does not have. Each names Ana, and each is older than her one real record."""
    async def nothing() -> Any:
        return _answer(await _found(late.a, ANA))

    before = _run(late, nothing)
    _many_apps(late, ANA, 12, "archived")
    _many_apps(late, OWEN, 12)

    async def go() -> Any:
        async with tenant_session(late.a) as db:
            timers, _full = await objects_store.late_timers(db, Viewer(ANA), budget_s=20)
        hidden = _answer(await _found(late.a, ANA))
        pid = await _shared(late)
        return timers, hidden, await _claim(late, pid, ANA, "-1 day"), await _found(late.a, ANA)

    timers, hidden, rid, found = _run(late, go)
    assert len(timers) == 24, "control: the store lists each hidden timer"
    assert hidden == before == ([], 0, False, [], None)
    assert [x.entity["id"] for x in found.signals()] == [rid]
    assert found.capped is False and found.total == 1


def test_r8_timers_that_the_role_of_the_member_cannot_read_take_no_place(late) -> None:
    """12 timers in an app that runs for Ana. Her role reads no record of them."""
    names = [f"t{n}" for n in range(12)]
    rules = [{**RULE, "name": n} for n in names]

    async def go() -> Any:
        shut = await _shared(late, rules=rules, access=[{"role": "hr", "read": "all"}])
        await _claim(late, shut, ANA, "-30 days")
        hidden = _answer(await _found(late.a, ANA))
        pid = await _shared(late)
        return hidden, await _claim(late, pid, ANA, "-1 day"), await _found(late.a, ANA)

    hidden, rid, found = _run(late, go)
    assert hidden == ([], 0, False, [], None)
    assert [x.entity["id"] for x in found.signals()] == [rid] and found.capped is False


def test_r8_forty_timers_that_the_role_cannot_read_hide_no_card(late, monkeypatch) -> None:
    """Task 6860. An app with 10 objects of four timers, each with an older late record that names
    Ana. Her role reads none of them. No timer takes a place, and the log says nothing. The
    limit of five walks proves it: an object that she may not read costs no walk."""
    said = _said(monkeypatch)
    monkeypatch.setattr(late_records, "MAX_OBJECT_WALKS", 5)

    async def go() -> Any:
        shut = await _shared(late, names=[f"c{n}" for n in range(10)],
                             rules=[{**RULE, "name": f"t{n}"} for n in range(4)],
                             access=[{"role": "hr", "read": "all"}])
        for n in range(10):
            await _claim(late, shut, ANA, "-30 days", name=f"c{n}")
        pid = await _shared(late)
        return await _claim(late, pid, ANA, "-1 day"), await _found(late.a, ANA)

    rid, found = _run(late, go)
    assert [x.entity["id"] for x in found.signals()] == [rid] and found.capped is False
    assert said == []


def test_r8_the_objects_that_the_limit_leaves_out_give_a_log_line(late, monkeypatch) -> None:
    """Task 6860. The row rule gives Ana no record of three objects, so each one costs a walk.
    With two walks for one read, two objects wait. A log line says so, and the member hears nothing."""
    said = _said(monkeypatch)
    monkeypatch.setattr(late_records, "MAX_OBJECT_WALKS", 2)

    async def go() -> Any:
        shut = await _shared(late, names=["c0", "c1", "c2"],
                             access=[{"role": "desk", "read": {"where": "watcher = $me"}}])
        _role(late, shut, desk=ANA)
        for n in range(3):
            await _claim(late, shut, ANA, "-30 days", name=f"c{n}", watcher=OWEN)
        await _claim(late, await _shared(late), ANA, "-1 day")
        return _answer(await _found(late.a, ANA))

    assert _run(late, go) == ([], 0, False, [], None)
    assert said == [("studio.late_records.walks_full", {"objects": 2})]


def test_r8_ten_objects_give_cards_and_one_more_makes_the_count_a_floor(late, monkeypatch) -> None:
    monkeypatch.setattr(late_records, "MAX_LATE_OBJECTS", 2)
    rules = [{**RULE, "name": f"t{n}"} for n in range(11)]

    async def go() -> Any:
        one = await _shared(late, rules=rules)
        await _claim(late, one, ANA)
        two = await _shared(late)
        await _claim(late, two, ANA, "-3 days")
        first = await _found(late.a, ANA)
        await _claim(late, await _shared(late), ANA, "-1 day")
        return first.capped, len(first.signals()), await _found(late.a, ANA)

    capped, cards, more = _run(late, go)
    assert (capped, cards) == (False, 2)
    assert len(more.signals()) == 2 and more.capped is True


def test_r8_timers_with_another_pause_or_person_keep_their_own_records(late) -> None:
    """Task 6860. Three timers of one object. Two share a walk, and each other pause or person has
    its own. A record that one timer holds back still shows through another one."""
    rules = [RULE, {**RULE, "name": "seen", "field": "seen"},
             {**RULE, "name": "open", "pause": {"field": "stage", "in": ["open"]}},
             {**RULE, "name": "look", "person": "watcher"}]

    async def go() -> Any:
        pid = await _shared(late, rules=rules)
        shut = await _claim(late, pid, ANA, "-2 days", stage="closed")
        both = await _claim(late, pid, ANA, "-3 days", seen=_db_iso(late, "-9 days"))
        look = await _claim(late, pid, BEN, "-4 days", watcher=ANA)
        await _claim(late, pid, BEN, "-5 days")
        return [both, look, shut], await _cards(late.a, ANA)

    ids, cards = _run(late, go)
    assert _rids(cards) == ids and cards[0]["why"].startswith("9 days late.")


@pytest.mark.parametrize("hide", ["seen", "watcher", "more"])
def test_r8_one_timer_that_the_member_may_not_read_gives_nothing_to_the_other(late, hide) -> None:
    """Task 6860. Two timers of one object. Ana may not read one field of the second timer: its due
    time, its person or its pause. So only the first timer gives a card, with its own due time.
    Mutation: the check of the first rule counts for all rules -> red."""
    second = {**RULE, "name": "look", "field": "seen", "person": "watcher"}
    fields = [*FIELDS, {"key": "more", "type": "select", "options": ["yes", "no"], "hot": True}]
    if hide == "seen":
        second["person"] = "owner"
    if hide == "more":
        second["pause"] = {"field": "more", "in": ["yes"]}

    async def go() -> Any:
        pid = await _shared(late, rules=[RULE, second], fields=fields,
                            access=[{"role": "guest", "read": "all", "hide": [hide]}])
        _role(late, pid, guest=ANA)
        old = _db_iso(late, "-9 days")
        rid = await _claim(late, pid, ANA, "-2 days", seen=old, watcher=ANA)
        await _claim(late, pid, BEN, "-2 days", seen=old, watcher=ANA)
        return rid, await _cards(late.a, ANA)

    rid, cards = _run(late, go)
    assert _rids(cards) == [rid] and cards[0]["why"].startswith("2 days late.")


def test_r8_the_walks_of_one_object_join_by_the_oldest_due_time(late) -> None:
    """Task 6860. Two timers with another person field, so two walks. Each record is late in both, and
    the oldest time is one time in the first walk and one time in the second. Mutations: ``max`` in the
    join, no sort, or ``more`` that is always False -> red."""
    second = {**RULE, "name": "look", "field": "seen", "person": "watcher"}

    async def go() -> Any:
        pid = await _shared(late, rules=[RULE, second])
        days = {await _claim(late, pid, ANA, f"-{one} days", watcher=ANA,
                             seen=_db_iso(late, f"-{two} days")): max(one, two)
                for one, two in ((9, 2), (3, 8), (7, 1), (1, 6))}
        out = {}
        async with tenant_session(late.a) as db:
            obj = await objects_store.get_object_by_name(db, "claim", package_id=pid)
            for rules, limit in (([RULE, second], 4), ([RULE, second], 3), ([RULE], 3), ([RULE], 4)):
                rows, more = await objects_store.late_records(
                    db, Viewer(ANA), objects_store.LateTimer(obj.id, pid, "claim", "sla"),
                    parse_rules(rules), app=objects_store.OWNER_READ, limit=limit, budget_s=20)
                out[len(rules), limit] = [r.record_id for r in rows], more, [r.due_at[:10] for r in rows]
            today = (await db.execute(text("SELECT (now() AT TIME ZONE 'UTC')::date"))).scalar_one()
        # A record that is new to the join and past the limit of no walk.
        await _claim(late, pid, ANA, "-20 days", watcher=BEN)
        await _claim(late, pid, BEN, "-1 days", watcher=ANA, seen=_db_iso(late, "-19 days"))
        async with tenant_session(late.a) as db:
            _rows, joined = await objects_store.late_records(
                db, Viewer(ANA), objects_store.LateTimer(obj.id, pid, "claim", "sla"),
                parse_rules([RULE, second]), app=objects_store.OWNER_READ, limit=5, budget_s=20)
        return list(days.items()), out, today, joined

    made, out, today, joined = _run(late, go)
    oldest = [rid for rid, _ in sorted(made, key=lambda m: -m[1])]
    rows, more, dates = out[2, 4]
    assert (rows, more) == (oldest, False)
    assert dates == [str(today - timedelta(days=d)) for d in (9, 8, 7, 6)]
    assert out[2, 3][:2] == (oldest[:3], True)
    assert out[1, 3][1] is True and out[1, 4][1] is False
    # Each walk holds five records, and the two together hold six.
    assert joined is True


def test_r8_a_full_list_logs_a_count_and_tells_the_member_nothing(late, monkeypatch) -> None:
    said = _said(monkeypatch)
    monkeypatch.setattr(objects_store.late_timers, "__kwdefaults__",
                        {**objects_store.late_timers.__kwdefaults__, "limit": 5})
    _many_apps(late, OWEN, 6)

    async def go() -> Any:
        return _answer(await _found(late.a, ANA))

    assert _run(late, go) == ([], 0, False, [], None)
    assert said == [("studio.late_records.list_full", {"timers": 5})]


# ── A hidden or sensitive pause field (review of PR 5108) ───────────────────

@pytest.mark.parametrize("how", ["hidden", "personal"])
def test_r8_a_pause_field_that_the_member_may_not_read_gives_no_card(
        late, monkeypatch, how) -> None:
    """A card would tell that the record is not closed. The bell keeps its answer for
    a field that a role hides. A save refuses a sensitive field that a rule reads, so
    the test raises the stored level by hand."""
    monkeypatch.setattr(get_settings(), "studio_timer_bell_orgs", "*", raising=False)
    kw: dict[str, Any] = {}
    if how == "hidden":
        kw = {"access": [{"role": "guest", "read": "all", "hide": ["stage"]}]}

    async def go() -> Any:
        pid = await _shared(late, **kw)
        if how == "hidden":
            _role(late, pid, guest=ANA)
        await _claim(late, pid, ANA)
        soon = await _claim(late, pid, ANA, "30 minutes")
        before = len((await _found(late.a, ANA)).signals())
        if how == "personal":
            with late.p.admin_engine.begin() as c:
                assert c.execute(text(
                    "UPDATE studio_object_fields SET spec = "
                    "jsonb_set(spec, '{sensitivity}', '\"personal\"') WHERE key = 'stage' "
                    "AND object_id IN (SELECT id FROM studio_objects "
                    "WHERE package_id = CAST(:p AS uuid))"), {"p": pid}).rowcount == 1
        token = bind_tenant(late.a)
        try:
            bell = await needs._studio_timers(base._user(late.a, ANA, CRM))
        finally:
            release_tenant(token)
        return soon, before, [r["id"].rsplit(":", 1)[1] for r in bell.rows], \
            await _found(late.a, ANA)

    soon, before, bell, found = _run(late, go)
    assert before == (1 if how == "personal" else 0)
    assert found.signals() == [] and found.capped is False
    assert bell == [soon]


# ── 13: the cost ────────────────────────────────────────────────────────────

def test_r8_many_apps_with_no_late_record_cost_one_read(late) -> None:
    """200 apps with a bell timer. Ana has no late record, so the source reads the
    Studio tables one time, and it opens no app."""
    reads: list[str] = []

    def on(conn: Any, cursor: Any, statement: str, *a: Any) -> None:
        if " FROM " in statement.upper().replace("\n", " "):
            reads.append(statement)

    with late.p.admin_engine.begin() as c:
        c.execute(text(
            "WITH p AS (INSERT INTO apps (slug, name, owner_email, organization_id, status, "
            "workspace_path, format, manifest) SELECT :t || n, 'Claims', :e, CAST(:o AS uuid), "
            "'live', '', 'manifest', CAST(:d AS jsonb) "
            "FROM generate_series(1, 200) n RETURNING id) "
            "INSERT INTO studio_objects (organization_id, package_id, name, label, constraints, "
            "created_by) SELECT CAST(:o AS uuid), id, 'claim', 'Claim', CAST(:r AS jsonb), :e "
            "FROM p"),
            {"t": f"c5a{TAG}-many", "e": OWEN, "o": late.a, "r": json.dumps([RULE]),
             "d": json.dumps(_manifest(f"c5a{TAG}-many"))})

    async def go() -> Any:
        engine = get_engine().sync_engine
        event.listen(engine, "before_cursor_execute", on)
        try:
            return await _found(late.a, ANA)
        finally:
            event.remove(engine, "before_cursor_execute", on)

    found = _run(late, go)
    assert found.signals() == [] and found.capped is False
    assert len(reads) == 1 and "studio_objects" in reads[0], reads


#: The records of the big object, and those of Ana.
BIG, MINE, STEP = 200_000, 50, 25_000
_BIG_RECORDS_SQL = (
    "INSERT INTO studio_records (organization_id, object_id, id, data, created_by, updated_by) "
    "SELECT CAST(:o AS uuid), CAST(:oid AS uuid), CAST(md5(:oid || '-' || g) AS uuid), "
    "'{}', :a, :a FROM generate_series(CAST(:lo AS int), CAST(:hi AS int)) g")
#: Each record is late. Record g names Ana when g is a multiple of BIG / MINE.
_BIG_HOT_SQL = (
    "INSERT INTO studio_record_hot (organization_id, object_id, record_id, field_key, v_text, "
    "v_ts) SELECT CAST(:o AS uuid), CAST(:oid AS uuid), CAST(md5(:oid || '-' || g) AS uuid), f.k, "
    "CASE f.k WHEN 'owner' THEN CASE WHEN g % CAST(:every AS int) = 0 THEN :me "
    "ELSE 'm' || (g % 499) || '@x.test' END END, "
    "CASE f.k WHEN 'due' THEN now() - make_interval(mins => 1 + g % 100000) END "
    "FROM generate_series(CAST(:lo AS int), CAST(:hi AS int)) g "
    "CROSS JOIN (VALUES ('owner'), ('due')) f(k)")


def _measure(w: Any, monkeypatch: Any) -> tuple[needs.Found, list[tuple[float, int]]]:
    """The answer of the source, and ``(ms, pages)`` of each statement that reads
    the person field, by Postgres, the best of three runs."""
    seen: list[tuple[str, dict[str, Any]]] = []
    real = objects_store._Timed.execute

    async def spy(self: Any, statement: Any, params: Any = None) -> Any:
        if "studio_record_hot pr" in str(statement):
            seen.append((str(statement), dict(params)))
        return await real(self, statement, params)

    async def go() -> Any:
        with monkeypatch.context() as m:
            m.setattr(objects_store._Timed, "execute", spy)
            found = await _found(w.a, ANA)
        plans = []
        async with tenant_session(w.a) as db:
            for sql, params in seen:
                best = (1e9, 0)
                await db.execute(text(objects_store._LATE_PLAN_SQL))
                for _ in range(3):
                    got = (await db.execute(
                        text(f"EXPLAIN (ANALYZE, BUFFERS, TIMING OFF, FORMAT JSON) {sql}"), params)).scalar_one()
                    [plan] = json.loads(got) if isinstance(got, str) else got
                    pages = plan["Plan"]["Shared Hit Blocks"] + plan["Plan"]["Shared Read Blocks"]
                    best = min(best, (plan["Execution Time"], pages))
                plans.append(best)
        return found, plans

    return _run(w, go)


def _loose(admin: Any, *statements: str) -> None:
    """Run each statement with no transaction. The scratch database keeps its files
    in memory, and a checkpoint frees the log."""
    with admin.connect().execution_options(isolation_level="AUTOCOMMIT") as c:
        for one in statements:
            c.execute(text(one))


_FRESH = ("CHECKPOINT", "VACUUM (ANALYZE) studio_record_hot", "VACUUM (ANALYZE) studio_records")


def _forget(admin: Any, oid: str) -> None:
    with admin.begin() as c:
        for table in ("studio_record_hot", "studio_records"):
            c.execute(text(f"DELETE FROM {table} WHERE object_id = CAST(:i AS uuid)"), {"i": oid})
    _loose(admin, *_FRESH)


def test_r8_the_two_reads_stay_small_on_a_big_object(late, monkeypatch) -> None:
    """200,000 late records, 50 of them of Ana. Each read starts from the rows of
    Ana, so it touches few pages. The page count is the fence, and the time of
    Postgres is the promise of the row (300 ms, the best of three runs)."""
    async def app() -> tuple[str, str]:
        pid = await _shared(late)
        async with tenant_session(late.a) as db:
            obj = await objects_store.get_object_by_name(db, "claim", package_id=pid)
        return pid, obj.id

    _pid, oid = _run(late, app)
    admin = late.p.admin_engine
    for lo in range(1, BIG + 1, STEP):
        binds = {"o": late.a, "oid": oid, "lo": lo, "hi": lo + STEP - 1}
        with admin.begin() as c:
            c.execute(text(_BIG_RECORDS_SQL), {**binds, "a": OWEN})
        with admin.begin() as c:
            if lo == 1:
                c.execute(text("ANALYZE studio_records"))
            c.execute(text(_BIG_HOT_SQL), {**binds, "me": ANA, "every": BIG // MINE})
        _loose(admin, "CHECKPOINT")
    with admin.begin() as c:
        c.execute(text("ANALYZE studio_records"))
        c.execute(text("ANALYZE studio_record_hot"))
        c.execute(text("ANALYZE studio_objects"))

    try:
        found, plans = _measure(late, monkeypatch)
    finally:
        _forget(admin, oid)
    print(f"\nstudio_late reads (ms, pages): {plans}")
    assert len(found.signals()) == needs.PER_APP and found.capped is True
    assert len(plans) == 2, "the read of the timers, and the read of the records"
    for took_ms, pages in plans:
        assert pages < 2_500, plans
        assert took_ms < 300, plans


#: The budget of the source. The fixture ``late`` gives the other tests more time.
BUDGET_MS = late_records.STORE_BUDGET_S * 1000
#: The closed records of Ana, and the due fields of the ten timers.
CLOSED, DUES = 50_000, ("due", "seen", "plan", "ship")
_OWN_HOT_SQL = (
    "INSERT INTO studio_record_hot (organization_id, object_id, record_id, field_key, v_text, "
    "v_ts) SELECT CAST(:o AS uuid), CAST(:oid AS uuid), CAST(md5(:oid || '-' || g) AS uuid), f.k, "
    "CASE f.k WHEN 'owner' THEN :me WHEN 'stage' THEN "
    f"CASE WHEN g > {CLOSED} THEN 'open' ELSE 'closed' END END, "
    "CASE WHEN f.k NOT IN ('owner', 'stage') THEN now() - "
    f"CASE WHEN g > {CLOSED} THEN make_interval(hours => (g - {CLOSED}) * 40) "
    "WHEN CAST(:old AS boolean) THEN make_interval(days => 91 + g % 300) "
    "ELSE make_interval(mins => 1 + g * 2) END END "
    "FROM generate_series(CAST(:lo AS int), CAST(:hi AS int)) g CROSS JOIN "
    "(VALUES ('owner'), ('stage'), ('due'), ('seen'), ('plan'), ('ship')) f(k)")


@pytest.mark.parametrize("late_n", [50, 0])
@pytest.mark.parametrize("old", [True, False], ids=["closed_before_90_days", "closed_in_90_days"])
def test_r8_the_closed_records_of_the_member_stay_cheap(late, monkeypatch, old, late_n) -> None:
    """One member is the person on 50,000 closed records, and on 50 late ones or on
    none, in an object with ten timers. The date limit cuts the old ones. All timers share a walk,
    so the source reads the records two times, also with ten timers (task 6860)."""
    rules = [{**RULE, "name": f"t{n}", "field": DUES[n % len(DUES)]} for n in range(10)]
    fields = [*FIELDS, *({"key": k, "type": "datetime", "hot": True} for k in ("plan", "ship"))]

    async def app() -> str:
        pid = await _shared(late, rules=rules, fields=fields)
        async with tenant_session(late.a) as db:
            obj = await objects_store.get_object_by_name(db, "claim", package_id=pid)
        return obj.id

    oid = _run(late, app)
    admin = late.p.admin_engine
    try:
        for lo in range(1, CLOSED + late_n + 1, STEP // 2):
            binds = {"o": late.a, "oid": oid, "lo": lo,
                     "hi": min(lo + STEP // 2 - 1, CLOSED + late_n)}
            with admin.begin() as c:
                c.execute(text(_BIG_RECORDS_SQL), {**binds, "a": OWEN})
            with admin.begin() as c:
                if lo == 1:
                    c.execute(text("ANALYZE studio_records"))
                c.execute(text(_OWN_HOT_SQL), {**binds, "me": ANA, "old": old})
            _loose(admin, "CHECKPOINT")
        _loose(admin, "ANALYZE studio_records", "ANALYZE studio_record_hot",
               "ANALYZE studio_objects")
        found, plans = _measure(late, monkeypatch)
    finally:
        _forget(admin, oid)
    print(f"\nclosed records old={old} late={late_n} (ms, pages): {plans}")
    assert len(found.signals()) == min(late_n, needs.PER_APP)
    assert len(plans) == (2 if late_n else 1)
    # The count above is the fence of the walk. This is the promise of the budget.
    # No limit for one statement: a runner of GitHub took 364 ms (2026-12-26).
    # The pages below are the fence, and they do not depend on the machine.
    assert sum(ms for ms, _pages in plans) < BUDGET_MS, plans
    for _ms, pages in plans:
        # The old records cost no page. The walk of the member costs 4 pages for each
        # record, one time for all ten timers.
        assert pages < (2_500 if old else 300_000), plans


def test_r8_the_date_walk_gives_the_same_records(late, monkeypatch) -> None:
    """A member with more than LATE_FEW records is read from the date limit. Here
    the limit is 0, so each read takes that walk. Each filter still binds."""
    few = objects_store.LATE_FEW
    small = f"<= {few} THEN false"
    access = [{"role": "desk", "read": {"where": "watcher = $me"}}]

    async def go() -> Any:
        pid = await _shared(late, access=access)
        _role(late, pid, desk=ANA)
        kept = [await _claim(late, pid, ANA, f"-{d} days", watcher=ANA) for d in (9, 3)]
        await _claim(late, pid, CY, watcher=ANA)
        await _claim(late, pid, ANA, watcher=CY)
        await _claim(late, pid, ANA, watcher=ANA, stage="closed")
        await _claim(late, pid, ANA, "1 hour", watcher=ANA)
        await _claim(late, pid, ANA, "-91 days", watcher=ANA)
        one = _rids(await _cards(late.a, ANA))
        for name in ("_LATE_TIMERS_SQL", "_LATE_RECORDS_SQL", "_LATE_RECORDS_SCOPED_SQL"):
            sql = getattr(objects_store, name)
            assert sql.count(small) == 1
            monkeypatch.setattr(objects_store, name, sql.replace(small, "<= 0 THEN false"))
        async with tenant_session(late.a) as db:
            other = await objects_store.late_timers(db, Viewer(BEN), budget_s=20)
        return kept, one, _rids(await _cards(late.a, ANA)), other

    kept, one, two, other = _run(late, go)
    assert one == two == kept and other == ((), False)


# ── 14: a timeout ───────────────────────────────────────────────────────────

def test_r8_the_reads_run_with_no_jit_and_give_the_setting_back(late, monkeypatch) -> None:
    """A compile of the plan costs 0.3 to 0.6 s, and the walk about 1 ms."""
    during: list[str] = []
    real = objects_store._Timed.execute

    async def jit(db: Any) -> str:
        return (await db.execute(text("SELECT current_setting('jit')"))).scalar_one()

    async def spy(self: Any, statement: Any, params: Any = None) -> Any:
        if "studio_record_hot pr" in str(statement):
            during.append(await jit(self._db))
        return await real(self, statement, params)

    async def go() -> Any:
        pid = await _shared(late)
        await _claim(late, pid, ANA)
        async with tenant_session(late.a) as db:
            await db.execute(text("SET LOCAL jit TO DEFAULT"))
            was = await jit(db)
            obj = await objects_store.get_object_by_name(db, "claim", package_id=pid)
            await objects_store.late_timers(db, Viewer(ANA), budget_s=20)
            await objects_store.late_records(
                db, Viewer(ANA), objects_store.LateTimer(obj.id, pid, "claim", "sla"),
                parse_rules([RULE]), app=objects_store.OWNER_READ, limit=5, budget_s=20)
            return was, await jit(db)

    monkeypatch.setattr(objects_store._Timed, "execute", spy)
    assert _run(late, go) == ("on", "on") and during == ["off", "off"]


def test_r8_a_slow_store_read_meets_its_deadline_and_raises(late, monkeypatch) -> None:
    """The LOCAL statement_timeout ends the statement in Postgres."""
    slow = objects_store._LATE_TIMERS_SQL.replace(
        "WHERE o.organization_id", "WHERE (SELECT true FROM pg_sleep(20)) AND o.organization_id", 1)
    assert slow != objects_store._LATE_TIMERS_SQL
    monkeypatch.setattr(objects_store, "_LATE_TIMERS_SQL", slow)

    async def go() -> Any:
        async with tenant_session(late.a) as db:
            with pytest.raises(objects_store.QueryError) as bad:
                await objects_store.late_timers(db, Viewer(ANA), budget_s=0.3)
        return bad.value

    assert "too long" in str(_run(late, go))


# ── 15: the days of a real card ─────────────────────────────────────────────

def test_r8_a_due_time_reads_in_the_zone_of_the_member(late) -> None:
    """One record, two zones. The due time of the store goes through the why line."""
    async def go() -> Any:
        pid = await _shared(late)
        rid = await base._write(late.a, OWEN, pid, "claim", {
            "title": "Zone", "owner": ANA, "stage": "open",
            "due": (datetime.now(UTC) - timedelta(days=4)).strftime("%Y-%m-%dT20:00:00Z")})
        return rid, (await _found(late.a, ANA)).signals()

    _rid, [signal] = _run(late, go)
    due = datetime.fromisoformat(signal.facts["due_at"])
    now = due + timedelta(days=4)
    lines = []
    for zone in ("Asia/Kolkata", "America/New_York"):
        tz = ZoneInfo(zone)
        local: date = now.astimezone(tz).date()
        lines.append(feed.build_cards([signal], now, tz, local)[0]["why"])
    in_kolkata, in_new_york = (due.astimezone(ZoneInfo(z)) for z in
                               ("Asia/Kolkata", "America/New_York"))
    assert lines == [f"4 days late. Due on {d.day} {d.strftime('%b')}."
                     for d in (in_kolkata, in_new_york)]
    assert in_kolkata.date() != in_new_york.date()


def test_the_guard_list_holds_this_file() -> None:
    from tests.unit import _r8_lists

    assert "tests/unit/test_feed_studio_late_r8.py" in _r8_lists.must_run()
