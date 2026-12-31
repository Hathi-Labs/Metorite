"""R8 — WS-STU BRAIN-7: the Studio records in the graph, on a real database.

Spec: ``project-docs/specs/ai_studio.md`` §14 BRAIN-7 and
``knowledge_graph.md`` §4.1. Code: ``graph.STUDIO_FORMS``,
``gateway/studio/graph_records.py`` and ``visibility.shown_links``. The checks
with no database are in ``test_kg_studio_records.py``.

The packages, the installs and the records go through the real routes and the
real store, as the app role, so FORCE RLS binds. The read is the related step
of company search on a CRM company.

⚠️ It SKIPS without ``TENANT_LADDER_DATABASE_URL``, and a skip is not a pass.
"""

from __future__ import annotations

import asyncio
import json
import uuid
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

# The first read of the installs imports these routes. The gateway does it at
# its start. A cold import takes longer than the budget of one read.
import gateway.routes.crm
import gateway.routes.studio.invoke  # noqa: F401
from acb_common import get_settings
from acb_common.db import bind_tenant, release_tenant, tenant_session
from acb_common.studio_access import Viewer
from gateway.kb_entities import graph
from gateway.retrieval import company as search
from gateway.retrieval.sources import Hit
from gateway.studio import objects_store
from sqlalchemy import text

from tests.unit import test_studio_search_r8 as base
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
    ZED,
    _run,
    world,
)

pytestmark = _DB_GATE

NAME = f"brain7-{base.TAG}"


#: One field for each core target, by its node kind.
ALL_TARGETS = {"lead": "crm.lead", "contact": "crm.contact", "company": "crm.account",
               "deal": "crm.deal", "project": "project", "person": "person", "task": "task"}


def _manifest(mid: str, *, customer: bool = True, read: bool = True,
              search_list: list[str] | None = None,
              connection: bool = False, every: bool = False,
              quiet: bool = False, rules: str = "") -> dict[str, Any]:
    fields: list[dict[str, Any]] = [{"key": "title", "type": "text"}]
    if customer:
        fields += [{"key": "customer", "type": "relation", "to": "crm.company"},
                   {"key": "people", "type": "relation", "to": "crm.contact", "many": True},
                   {"key": "job", "type": "relation", "to": "task"}]
    if every:
        fields = [{"key": "title", "type": "text"},
                  *({"key": f"to_{k}", "type": "relation", "to": t}
                    for k, t in ALL_TARGETS.items())]
    doc: dict[str, Any] = {
        "studio": 1, "id": mid, "name": "Claims", "purpose": "Track claims.",
        "objects": [
            {"name": "claim", "label": "Claim", "fields": fields},
            # The app declares its own `task`, so `to: task` is not a core task.
            *([] if every else
              [{"name": "task", "fields": [{"key": "title", "type": "text"}]}])],
        "actions": [{"id": "claims", "uses": "object:claim.list"}] if read else
                   [{"id": "tasks", "uses": "object:task.list"}],
    }
    if not quiet:  # BRAIN-6: a quiet app says nothing about search
        doc["shell"] = {"search": ["claim"] if search_list is None else search_list}
    if rules:
        doc["skill"] = {"description": "Claims.", "instructions": rules, "actions": ["claims"]}
    if connection:
        doc["connections"] = [f"mcp:tally-{base.TAG}"]
    return doc


async def _app(org: str, owner: str, **kw: Any) -> str:
    mid = f"c5a{base.TAG}-app{next(base._COUNTER)}"
    status, got = await base._call("create_package", org, owner, payload=_manifest(mid, **kw))
    assert status == 200, got
    pid = str(got["package"]["id"])
    base._MIDS[pid] = mid
    await _publish(org, owner, pid)
    return pid


async def _publish(org: str, owner: str, pid: str) -> None:
    status, got = await base._call("publish", org, owner, pid, payload={})
    assert status == 200, got


async def _install(org: str, owner: str, pid: str) -> None:
    status, got = await base._call("install_package", org, owner, pid,
                                   payload={"scope": OPS}, grants=PUBLISHER)
    assert status == 201, got


async def _object(db: Any, pid: str, name: str = "claim") -> Any:
    obj = await objects_store.get_object_by_name(db, name, package_id=pid)
    assert obj is not None
    return obj


async def _change(org: str, pid: str, rid: str, data: dict[str, Any]) -> None:
    async with tenant_session(org) as db:
        obj = await _object(db, pid)
        assert await objects_store.update_record(
            db, OWEN, obj.id, rid, data, package_id=pid, viewer=Viewer(OWEN)) is not None


async def _sweep(org: str) -> Any:
    async with tenant_session(org) as db:
        result = await graph.sweep_org(db, org)
    assert "studio_relation" not in result.failed
    return result


def _edges(w: Any, org: str) -> set[tuple[str, str, str]]:
    with w.p.admin_engine.connect() as c:
        rows = c.execute(text(
            "SELECT * FROM kb_links WHERE organization_id = CAST(:o AS uuid) "
            "AND relation = 'studio_relation'"), {"o": org}).mappings().all()
    for r in rows:
        assert r["source_kind"] == "studio_record" and r["page_id"] is None
        assert r["label"] is None and r["provenance"] == "EXTRACTED" and r["confidence"] == 1.0
        assert r["created_by"] == graph.RESOLVER
    return {(r["source_id"], r["target_kind"], r["target_id"]) for r in rows}


async def _opened(org: str, email: str, rid: str) -> list[Any]:
    """What the open reader gives *email* for the record *rid*."""
    from gateway.studio import graph_records

    token = bind_tenant(org)
    try:
        return await graph_records.open_records(base._user(org, email), [rid])
    finally:
        release_tenant(token)


async def _seen(org: str, email: str, company: str,
                words: tuple[Hit, ...] = ()) -> list[tuple[str, str]]:
    """``(record id, title)`` of each Studio neighbour of *company*. *words*
    are the other hits of the answer."""
    user = base._user(org, email)
    anchor = Hit(app="crm", kind="company", id=company, title="", hint="", href="")
    token = bind_tenant(org)
    try:
        got = await search._related_step(
            user, [anchor, *words], ["acme"] * (1 + len(words)), since=None,
            until=asyncio.get_running_loop().time() + 60.0)
    finally:
        release_tenant(token)
    for h in got:
        assert h.kind == "studio_record" and h.edge == "studio_record_of"
        assert "names" not in h.as_dict(stamp=True, find=True)
    return [(h.id, h.title) for h in got]


@pytest.fixture
def crm(world, monkeypatch):  # noqa: F811
    for flag in ("graph_studio_orgs", "graph_search_orgs", "graph_sweep_orgs"):
        monkeypatch.setattr(get_settings(), flag, "*", raising=False)
    ids: dict[str, str] = {}
    with world.p.admin_engine.begin() as c:
        for key, org in (("one", world.a), ("two", world.a), ("b", world.b)):
            ids[key] = str(c.execute(text(
                "INSERT INTO crm_companies (name, organization_id) "
                "VALUES (:n, CAST(:o AS uuid)) RETURNING id"), {"n": NAME, "o": org}).scalar_one())
        for key in ("meera", "ravi"):
            ids[key] = str(c.execute(text(
                "INSERT INTO crm_contacts (first_name, organization_id) "
                "VALUES (:n, CAST(:o AS uuid)) RETURNING id"),
                {"n": NAME, "o": world.a}).scalar_one())
    yield ids
    with world.p.admin_engine.begin() as c:
        c.execute(text("DELETE FROM kb_links WHERE relation = 'studio_relation'"))
        c.execute(text("DELETE FROM crm_contacts WHERE first_name = :n"), {"n": NAME})
        c.execute(text("DELETE FROM crm_companies WHERE name = :n"), {"n": NAME})


@pytest.fixture
def core(crm, world, monkeypatch):  # noqa: F811
    """One record of each core target in org A, by its node kind."""
    from tests.unit import test_kg_links_r8 as links

    monkeypatch.setattr(links, "TAG", uuid.uuid4().hex[:8])  # the names are unique
    with world.p.admin_engine.begin() as c:
        ids = links._seed_org(c, world.a, OWEN)
        status = c.execute(text(
            "INSERT INTO crm_lead_statuses (name, position, type, organization_id) "
            "VALUES (:n, 1, 'open', CAST(:o AS uuid)) RETURNING id"),
            {"n": f"New {uuid.uuid4().hex[:6]}", "o": world.a}).scalar_one()
        lead = str(c.execute(text(
            "INSERT INTO crm_leads (lead_name, status_id, organization_id) "
            "VALUES (:n, :s, CAST(:o AS uuid)) RETURNING id"),
            {"n": NAME, "s": status, "o": world.a}).scalar_one())
    return {**{k: ids[k] for k in ("contact", "company", "deal", "project", "person")},
            "task": ids["task1"], "lead": lead}


def test_r8_each_core_target_gives_one_edge(world, core) -> None:  # noqa: F811
    async def go() -> Any:
        pid = await _app(world.a, OWEN, every=True)
        rid = await base._write(world.a, OWEN, pid, "claim", {
            "title": "All", **{f"to_{k}": {"id": core[k]} for k in ALL_TARGETS}})
        await _sweep(world.a)
        return rid

    rid = _run(world, go)
    assert _edges(world, world.a) == {(rid, k, core[k]) for k in ALL_TARGETS}


def test_r8_an_object_of_the_app_named_task_is_no_core_task(world, core) -> None:  # noqa: F811
    """The id is the id of a real core task, so only the rule of the name stops
    the edge."""
    async def go() -> Any:
        pid = await _app(world.a, OWEN)
        await base._write(world.a, OWEN, pid, "claim",
                          {"title": "Own task", "job": {"id": core["task"]}})
        await _sweep(world.a)

    _run(world, go)
    assert _edges(world, world.a) == set()


def test_r8_a_record_that_the_words_found_shows_once(world, crm) -> None:  # noqa: F811
    async def go() -> Any:
        pid = await _app(world.a, OWEN)
        rid = await base._write(world.a, OWEN, pid, "claim",
                                {"title": "Broken pump", "customer": {"id": crm["one"]}})
        await _sweep(world.a)
        hit = Hit(app="studio", kind="studio", id=f"{pid}/claim/{rid}", title="Broken pump",
                  hint="", href="")
        return (await _seen(world.a, OWEN, crm["one"]),
                await _seen(world.a, OWEN, crm["one"], words=(hit,)))

    alone, beside = _run(world, go)
    assert len(alone) == 1 and beside == []


def test_r8_a_relation_gives_one_edge_that_moves_and_goes(world, crm) -> None:  # noqa: F811
    async def go() -> Any:
        pid = await _app(world.a, OWEN)
        rid = await base._write(world.a, OWEN, pid, "claim", {
            "title": "Broken pump", "customer": {"id": crm["one"]},
            "people": [{"id": crm["meera"].replace("-", "").upper()}, {"id": crm["ravi"]}]})
        first = await _sweep(world.a)
        one = _edges(world, world.a)
        second = await _sweep(world.a)
        await _change(world.a, pid, rid, {"customer": {"id": crm["two"]}, "people": []})
        await _sweep(world.a)
        moved = _edges(world, world.a)
        async with tenant_session(world.a) as db:
            obj = await _object(db, pid)
            assert await objects_store.delete_record(
                db, OWEN, obj.id, rid, package_id=pid, viewer=Viewer(OWEN))
        await _sweep(world.a)
        return rid, first, second, one, moved, _edges(world, world.a)

    rid, first, second, one, moved, gone = _run(world, go)
    assert one == {(rid, "company", crm["one"]), (rid, "contact", crm["meera"]),
                   (rid, "contact", crm["ravi"])}
    assert first.written["studio_relation"] == 3
    assert second.changes == 0
    assert moved == {(rid, "company", crm["two"])}
    assert gone == set()


def test_r8_an_id_of_another_org_or_of_no_record_gives_no_edge(world, crm) -> None:  # noqa: F811
    async def go() -> Any:
        pid = await _app(world.a, OWEN)
        for target in (crm["b"], str(uuid.uuid4())):
            await base._write(world.a, OWEN, pid, "claim",
                              {"title": "Odd", "customer": {"id": target}})
        await _sweep(world.a)
        await _sweep(world.b)

    _run(world, go)
    assert _edges(world, world.a) == set() and _edges(world, world.b) == set()


def test_r8_only_a_member_who_reads_the_record_sees_the_edge(world, crm) -> None:  # noqa: F811
    async def go() -> Any:
        pid = await _app(world.a, OWEN)
        rid = await base._write(world.a, OWEN, pid, "claim",
                                {"title": "Broken pump", "customer": {"id": crm["one"]}})
        await _sweep(world.a)
        before = await _seen(world.a, ANA, crm["one"])
        await _install(world.a, OWEN, pid)
        return (rid, before, await _seen(world.a, OWEN, crm["one"]),
                await _seen(world.a, ANA, crm["one"]), await _seen(world.a, BEN, crm["one"]),
                await _seen(world.b, ZED, crm["one"]))

    rid, before, owen, ana, ben, zed = _run(world, go)
    assert before == []
    assert owen == ana == [(rid, "Broken pump")]
    assert ben == [] and zed == []


def test_r8_a_relation_that_the_installed_version_does_not_hold_shows_no_edge(
        world, crm) -> None:  # noqa: F811
    """The viewer opens the record, but not the field, so the edge would tell a
    value that the viewer may not read."""
    async def go() -> Any:
        pid = await _app(world.a, OWEN, customer=False)
        await _install(world.a, OWEN, pid)
        status, got = await base._call("save_draft", world.a, OWEN, pid,
                                       payload=_manifest(base._MIDS[pid]))
        assert status == 200, got
        await _publish(world.a, OWEN, pid)
        rid = await base._write(world.a, OWEN, pid, "claim",
                                {"title": "Broken pump", "customer": {"id": crm["one"]}})
        await _sweep(world.a)
        opened = await _opened(world.a, ANA, rid)
        return rid, opened, await _seen(world.a, ANA, crm["one"]), \
            await _seen(world.a, OWEN, crm["one"])

    rid, opened, ana, owen = _run(world, go)
    assert [o.record_id for o in opened] == [rid] and opened[0].names == frozenset()
    assert ana == [] and owen == [(rid, "Broken pump")]


def test_r8_a_row_rule_hides_the_edge(world, crm) -> None:  # noqa: F811
    async def go() -> Any:
        pid = await _app(world.a, OWEN)
        await _install(world.a, OWEN, pid)
        rid = await base._write(world.a, OWEN, pid, "claim",
                                {"title": "Broken pump", "customer": {"id": crm["one"]}})
        await _sweep(world.a)
        open_ = await _seen(world.a, ANA, crm["one"])
        async with tenant_session(world.a) as db:
            obj = await _object(db, pid)
            assert await objects_store.set_access(
                db, obj.id, [{"role": "hr", "read": "all"}], package_id=pid)
        return (open_, await _opened(world.a, ANA, rid), await _opened(world.a, OWEN, rid),
                await _seen(world.a, ANA, crm["one"]), await _seen(world.a, OWEN, crm["one"]))

    open_, ana_opens, owen_opens, ana, owen = _run(world, go)
    assert len(open_) == 1 and ana == [] and len(owen) == 1
    # The reader itself refuses the record, and not only the edge.
    assert ana_opens == [] and len(owen_opens) == 1


def test_r8_a_role_of_the_install_opens_the_edge(world, crm, monkeypatch) -> None:  # noqa: F811
    """SHARE-1a: the read takes the roles of the member on the install. A role
    that may not see the relation field gets the record and no edge."""
    async def go() -> Any:
        doc = _manifest(f"c5a{base.TAG}-app{next(base._COUNTER)}")
        doc["roles"] = ["clerk", "guest"]
        doc["objects"][0]["access"] = [
            {"role": "clerk", "read": "all"},
            {"role": "guest", "read": "all", "hide": ["customer"]}]
        status, got = await base._call("create_package", world.a, OWEN, payload=doc)
        assert status == 200, got
        pid = str(got["package"]["id"])
        base._MIDS[pid] = doc["id"]
        await _publish(world.a, OWEN, pid)
        await _install(world.a, OWEN, pid)
        rid = await base._write(world.a, OWEN, pid, "claim",
                                {"title": "Broken pump", "customer": {"id": crm["one"]}})
        await _sweep(world.a)
        out = []
        for listed, role in (("*", None), ("*", "clerk"), ("*", "guest"), ("", "clerk")):
            monkeypatch.setattr(get_settings(), "studio_app_roles_orgs", listed)
            role_map = json.dumps({role: [ANA]}) if role else None
            with world.p.admin_engine.begin() as c:
                assert c.execute(text(
                    "UPDATE package_install SET role_map = CAST(:m AS jsonb) "
                    "WHERE app_id = CAST(:p AS uuid) AND scope_kind = 'group'"), {
                        "m": role_map, "p": pid}).rowcount == 1
            out.append((len(await _opened(world.a, ANA, rid)),
                        len(await _seen(world.a, ANA, crm["one"]))))
        return out

    assert _run(world, go) == [(0, 0), (1, 1), (1, 0), (0, 0)]


def test_r8_a_change_after_the_sweep_hides_the_old_edge_at_once(world, crm) -> None:  # noqa: F811
    async def go() -> Any:
        pid = await _app(world.a, OWEN)
        rid = await base._write(world.a, OWEN, pid, "claim",
                                {"title": "Broken pump", "customer": {"id": crm["one"]}})
        await _sweep(world.a)
        await _change(world.a, pid, rid, {"customer": {"id": crm["two"]}})
        return await _seen(world.a, OWEN, crm["one"])

    assert _run(world, go) == []


@pytest.mark.parametrize("level", ["personal", "restricted"])
def test_r8_a_sensitive_relation_gives_no_edge_no_name_and_no_title(
        world, crm, monkeypatch, level) -> None:  # noqa: F811
    """SHARE-2c-1, for the owner too. A raise hides the edge at once, because the read gives no evidence.
    The next sweep deletes the row. A level that this code does not know gives no row too."""
    monkeypatch.setattr(get_settings(), "studio_field_sensitivity_orgs", "*")

    async def go() -> Any:
        pid = await _app(world.a, OWEN)
        rid = await base._write(world.a, OWEN, pid, "claim",
                                {"title": "Broken pump", "customer": {"id": crm["one"]}})
        await _sweep(world.a)
        before = _edges(world, world.a), await _seen(world.a, OWEN, crm["one"])
        doc = _manifest(base._MIDS[pid])
        doc["roles"] = ["hr"]
        claim = doc["objects"][0]
        for field in claim["fields"][:2]:  # the title and the customer
            field["sensitivity"] = level
        claim["access"] = [{"role": "hr", "read": "all", "reveal": ["title", "customer"]}]
        status, got = await base._call("save_draft", world.a, OWEN, pid, payload=doc)
        assert status == 200, got
        await _publish(world.a, OWEN, pid)
        raised = _edges(world, world.a), await _seen(world.a, OWEN, crm["one"])
        opened = await _opened(world.a, OWEN, rid)
        await _sweep(world.a)
        return rid, before, raised, opened, _edges(world, world.a)

    rid, before, raised, opened, swept = _run(world, go)
    assert before == ({(rid, "company", crm["one"])}, [(rid, "Broken pump")])
    assert raised == (before[0], [])
    assert [(o.record_id, o.title, o.names) for o in opened] == [(rid, "Claim", frozenset())]
    assert swept == set()
    with world.p.admin_engine.begin() as c:
        c.execute(text("UPDATE studio_object_fields SET spec = spec || '{\"sensitivity\": \"later\"}' "
                       "WHERE key = 'customer' AND object_id = (SELECT object_id FROM studio_records "
                       "WHERE id = CAST(:r AS uuid))"), {"r": rid})
    _run(world, lambda: _sweep(world.a))
    assert _edges(world, world.a) == set()


def test_r8_only_an_object_that_the_app_opens_to_search_shows(world, crm) -> None:  # noqa: F811
    """C5a: ``shell.search`` is the author's yes. A list that names another
    object, an empty list and no read action each show nothing."""
    async def go() -> Any:
        out = []
        for kw in ({"read": False}, {"search_list": []}, {"search_list": ["task"]}, {}):
            pid = await _app(world.a, OWEN, **kw)
            await base._write(world.a, OWEN, pid, "claim",
                              {"title": str(kw), "customer": {"id": crm["one"]}})
            await _sweep(world.a)
            out.append(len(await _seen(world.a, OWEN, crm["one"])))
        return out

    assert _run(world, go) == [0, 0, 0, 1]


def test_r8_an_app_that_the_default_search_reads_opens_no_record(
        world, crm, monkeypatch) -> None:  # noqa: F811
    """BRAIN-6. The words find the record of an app that says nothing, and the
    graph does not open it. Mutation: put the default in ``search_objects``."""
    from gateway.studio import search as studio_search

    for flag in ("studio_search_default_orgs", "studio_field_sensitivity_orgs"):
        monkeypatch.setattr(get_settings(), flag, "*")
    monkeypatch.setattr(studio_search, "BUDGET_S", 30.0)

    async def go() -> Any:
        pid = await _app(world.a, OWEN, quiet=True)
        rid = await base._write(world.a, OWEN, pid, "claim",
                                {"title": base.WORD, "customer": {"id": crm["one"]}})
        await _sweep(world.a)
        return (rid, await base._search(world.a, OWEN), await _opened(world.a, OWEN, rid),
                await _seen(world.a, OWEN, crm["one"]))

    rid, words, opened, seen = _run(world, go)
    assert base._ids(words) == {rid}
    assert opened == [] and seen == []


def test_r8_a_connection_that_the_member_lacks_hides_the_edge(
        world, crm, monkeypatch) -> None:  # noqa: F811
    async def go() -> Any:
        pid = await _app(world.a, OWEN, connection=True)
        await base._write(world.a, OWEN, pid, "claim",
                          {"title": "Broken pump", "customer": {"id": crm["one"]}})
        await _sweep(world.a)
        monkeypatch.setattr(get_settings(), "studio_connection_gate_orgs", "")
        open_ = await _seen(world.a, OWEN, crm["one"])
        monkeypatch.setattr(get_settings(), "studio_connection_gate_orgs", "*")
        return open_, await _seen(world.a, OWEN, crm["one"])

    open_, gated = _run(world, go)
    assert len(open_) == 1 and gated == []


def test_r8_a_slow_studio_form_loses_its_own_edges_only(
        world, crm, monkeypatch) -> None:  # noqa: F811
    """The timeout stops the form, the other forms keep their rows, and the
    transaction gets its old timeout back."""
    import dataclasses

    slow = dataclasses.replace(
        graph.STUDIO_FORMS[0],
        select="SELECT pg_sleep(20)::text || r.id::text AS s, r.id::text AS t, 1 AS n "
               "FROM studio_records r WHERE r.organization_id = CAST(:org AS uuid)")
    monkeypatch.setattr(graph, "STUDIO_FORMS", (slow, *graph.STUDIO_FORMS[1:]))
    monkeypatch.setattr(graph, "STUDIO_SWEEP_MAX_S", 9.0)

    async def go() -> Any:
        pid = await _app(world.a, OWEN)
        rid = await base._write(world.a, OWEN, pid, "claim", {
            "title": "Broken pump", "customer": {"id": crm["one"]}})
        async with tenant_session(world.a) as db:
            before = (await db.execute(text("SHOW statement_timeout"))).scalar_one()
            result = await graph.sweep_org(db, world.a)
            after = (await db.execute(text("SHOW statement_timeout"))).scalar_one()
        return rid, before, after, result

    rid, before, after, result = _run(world, go)
    assert before == after and result.failed == {"studio_relation"}
    assert _edges(world, world.a) == {(rid, "company", crm["one"])}

def test_r8_a_related_record_carries_the_rules_of_its_app(
        world, crm, monkeypatch) -> None:  # noqa: F811
    """Task 6984. Mutation: drop ``rules=`` in ``open_records`` or ``_studio_opened`` -> red."""
    from gateway.retrieval import sources

    async def go() -> Any:
        pid = await _app(world.a, OWEN, rules="Never tell a reason.")
        rid = await base._write(world.a, OWEN, pid, "claim", {"title": "Claim"})

        async def hits() -> list[Hit]:
            token = bind_tenant(world.a)
            try:
                return await sources._studio_opened(
                    base._user(world.a, OWEN), [f"studio_record:{rid}"])
            finally:
                release_tenant(token)

        off = await hits()
        monkeypatch.setattr(get_settings(), "studio_app_index_orgs", world.a)
        return off, await hits()

    [off], [on] = base._run(world, go)
    assert "rules" not in off.as_dict() and on.as_dict()["rules"] == "Never tell a reason."


def test_r8_the_flag_off_writes_no_edge_and_opens_no_record(
        world, crm, monkeypatch) -> None:  # noqa: F811
    async def go() -> Any:
        pid = await _app(world.a, OWEN)
        await base._write(world.a, OWEN, pid, "claim",
                          {"title": "Broken pump", "customer": {"id": crm["one"]}})
        monkeypatch.setattr(get_settings(), "graph_studio_orgs", world.b)
        await _sweep(world.a)
        dark = _edges(world, world.a)
        monkeypatch.setattr(get_settings(), "graph_studio_orgs", world.a)
        await _sweep(world.a)
        on = await _seen(world.a, OWEN, crm["one"])
        monkeypatch.setattr(get_settings(), "graph_studio_orgs", "")
        return dark, on, await _seen(world.a, OWEN, crm["one"])

    dark, on, off = _run(world, go)
    assert dark == set() and len(on) == 1 and off == []


def test_r8_the_read_by_id_binds_the_row_rule_and_the_hidden_keys(world) -> None:  # noqa: F811
    """The door resolves no role yet, so this asks the store as a member with a
    role: only the own row comes back, and the hidden key leaves it."""
    async def go() -> Any:
        pid = await base._live(world.a, OWEN)
        ids = [await base._write(world.a, OWEN, pid, "slip", {"title": who, "employee": who})
               for who in (ANA, BEN)]
        async with tenant_session(world.a) as db:
            obj = await _object(db, pid, "slip")
            assert await objects_store.set_access(db, obj.id, [
                {"role": "employee", "read": {"where": "employee = $me"}, "hide": ["title"]},
            ], package_id=pid)

            async def read(who: Viewer) -> list[Any]:
                return await objects_store.read_records_by_id(
                    db, obj.id, ids, package_id=pid, viewer=who, budget_s=5.0)

            return ids, await read(Viewer(ANA, frozenset({"employee"}))), \
                await read(Viewer(ANA)), await read(Viewer(OWEN))

    ids, ana, no_role, owner = _run(world, go)
    assert [r.id for r in ana] == [ids[0]] and "title" not in ana[0].data
    assert no_role == [] and {r.id for r in owner} == set(ids)
