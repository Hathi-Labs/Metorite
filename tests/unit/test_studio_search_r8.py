"""WS-STU C5a: company search over Studio records, on a real database (R8).

Spec: ``project-docs/specs/ai_studio.md`` §14 C5a. Code:
``gateway/studio/search.py`` and the ``studio`` source of
``gateway/retrieval/sources.py``. The hermetic half is ``test_studio_search.py``.

Two organizations, and members of the group of one install. The store runs on a
phase-4 promoted scratch database as the app role, so FORCE RLS binds. The
search runs through the real ``Source.find``, with the tenant bound as a request
binds it.

Run (a PRIVATE ladder database, one R8 suite at a time)::

    export TENANT_LADDER_DATABASE_URL=postgresql+psycopg://acb:acb@127.0.0.1:<port>/<private db>
    uv run pytest tests/unit/test_studio_search_r8.py -v -rs

Without the database every test here SKIPS, and the run reads green.

**The mutations (R7).** Each was run with a temporary edit, then restored with
git. The results are in the report of the slice. Layers: ``search_records``
checks ``studio_allowed`` and ``search_allowed`` itself, so the direct test in
``test_studio_search.py`` fences each flag alone. ``package.project`` limits
the fields of a viewer. ``_reads_declared`` limits the objects of a viewer.
``package_host_allowed`` in ``_candidates`` closes the installs.
"""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import Awaitable, Callable
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_auth import UserContext, UserRole, build_access
from acb_common import get_settings
from acb_common.db import bind_tenant, release_tenant, tenant_session
from acb_common.studio_access import Viewer
from fastapi import HTTPException, Response
from gateway.retrieval import sources
from gateway.routes.studio import packages
from gateway.studio import objects_store, search
from sqlalchemy import text

from tests.unit._install_consent import with_consent
from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

TAG = uuid.uuid4().hex[:8]
OWEN = f"owen.{TAG}@c5a.test"
ANA = f"ana.{TAG}@c5a.test"
BEN = f"ben.{TAG}@c5a.test"
ZED = f"zed.{TAG}@c5a.test"
OPS = f"group:ops{TAG}"
_EMAIL_LIKE = f"%.{TAG}@c5a.test"
_GROUP_LIKE = f"%{TAG}"
_SLUG_LIKE = f"c5a{TAG}-%"
_COUNTER = iter(range(10_000))
_MIDS: dict[str, str] = {}
STUDIO = ("feature:studio",)
PUBLISHER = ("feature:studio", "studio:publish")
WORD = f"zorbax{TAG}"


class _Request:
    def __init__(self, payload: Any = None) -> None:
        import json

        self._raw = b"" if payload is None else json.dumps(payload).encode("utf-8")
        self.method, self.headers = "POST", {}
        self.url = SimpleNamespace(path="/studio/apps/x")
        self.query_params: dict[str, str] = {}

    async def stream(self) -> Any:
        yield self._raw


def _user(org: str, email: str, grants: tuple[str, ...] = STUDIO) -> UserContext:
    return UserContext(email=email, role=UserRole.EMPLOYEE,
                       access=build_access(list(grants)), organization_id=org)


def _manifest(mid: str, extra_field: bool = False, ledger_read: bool = False) -> dict[str, Any]:
    note_fields = [{"key": "title", "type": "text"}, {"key": "body", "type": "text"}]
    if extra_field:
        note_fields.append({"key": "memo", "type": "text"})
    return {
        "studio": 1, "id": mid, "name": "Field notes", "purpose": "Keep notes.",
        "objects": [
            {"name": "note", "fields": note_fields},
            {"name": "draft", "fields": [{"key": "title", "type": "text"}]},
            {"name": "ledger", "fields": [{"key": "title", "type": "text"}]},
            {"name": "slip", "fields": [{"key": "title", "type": "text"},
                                        {"key": "employee", "type": "person", "hot": True}]},
        ],
        "shell": {"search": ["note", "slip", "ledger"]},
        "actions": [{"id": "find", "uses": "object:note.list"},
                    {"id": "slips", "uses": "object:slip.list"},
                    *([{"id": "book", "uses": "object:ledger.list"}] if ledger_read else [])],
    }


async def _call(route: str, org: str, email: str, pid: str | None = None,
                payload: Any = None, grants: tuple[str, ...] = STUDIO) -> tuple[int, Any]:
    handler = getattr(packages, route)
    if route == "install_package":
        # J6b-1: the hash of the live consent, as a client that read it sends.
        payload = await with_consent(org, email, pid, payload)
    kwargs: dict[str, Any] = {"user": _user(org, email, grants)}
    if pid is not None:
        kwargs["package_id"] = pid
    if route in ("create_package", "save_draft", "publish", "install_package"):
        kwargs["request"] = _Request(payload)
    response = Response()
    response.status_code = None  # type: ignore[assignment]
    if route == "install_package":
        kwargs["response"] = response
    token = bind_tenant(org)
    try:
        got = await handler(**kwargs)
        return response.status_code or (201 if route == "install_package" else 200), got
    except HTTPException as exc:
        return exc.status_code, exc.detail
    finally:
        release_tenant(token)


async def _live(org: str, owner: str, extra_field: bool = False,
                ledger_read: bool = False) -> str:
    mid = f"c5a{TAG}-app{next(_COUNTER)}"
    status, got = await _call("create_package", org, owner,
                              payload=_manifest(mid, extra_field, ledger_read))
    assert status == 200, got
    pid = str(got["package"]["id"])
    _MIDS[pid] = mid
    status, got = await _call("publish", org, owner, pid, payload={})
    assert status == 200, got
    return pid


async def _write(org: str, owner: str, pid: str, obj_name: str, data: dict[str, Any]) -> str:
    async with tenant_session(org) as db:
        obj = await objects_store.get_object_by_name(db, obj_name, package_id=pid)
        assert obj is not None
        rec = await objects_store.create_record(db, owner, obj.id, data, package_id=pid,
                                                viewer=Viewer(owner))
        assert rec is not None
    return str(rec.id)


async def _search(org: str, email: str, q: str = WORD, k: int = 10) -> list[sources.Hit]:
    token = bind_tenant(org)
    try:
        return await sources.REGISTRY["studio"].find(_user(org, email), q, k)
    finally:
        release_tenant(token)


def _run(world: Any, fn: Callable[[], Awaitable[Any]]) -> Any:
    async def go() -> Any:
        async with tenant_engine_scope(world.p.app_url.render_as_string(hide_password=False)):
            return await fn()
    return asyncio.run(go())


def _ids(hits: list[sources.Hit]) -> set[str]:
    return {h.id.rsplit("/", 1)[1] for h in hits}


@pytest.fixture
def world(promoted, monkeypatch):  # noqa: F811
    p = promoted
    monkeypatch.setattr(get_settings(), "studio_orgs", "*")
    monkeypatch.setattr(get_settings(), "studio_search_orgs", "*")
    monkeypatch.setattr(get_settings(), "package_host_orgs", f"{p.org_a},{p.org_b}")
    with p.admin_engine.begin() as c:
        users: dict[str, str] = {}
        for email, org in ((OWEN, p.org_a), (ANA, p.org_a), (BEN, p.org_a), (ZED, p.org_b)):
            users[email] = str(c.execute(text(
                "INSERT INTO app_user (email, display_name, role, status, organization_id) "
                "VALUES (:e, :e, 'employee', 'active', :org) RETURNING id"),
                {"e": email, "org": org}).scalar_one())
        gid = str(c.execute(text(
            "INSERT INTO org_group (organization_id, slug, display_name) "
            "VALUES (:org, :s, :s) RETURNING id"),
            {"org": p.org_a, "s": OPS.removeprefix("group:")}).scalar_one())
        for email in (OWEN, ANA):
            c.execute(text("INSERT INTO org_group_member (group_id, user_id, organization_id) "
                           "VALUES (:g, :u, :org)"), {"g": gid, "u": users[email], "org": p.org_a})
    w = SimpleNamespace(p=p, a=p.org_a, b=p.org_b)
    yield w
    with p.admin_engine.begin() as c:
        ids = [str(r[0]) for r in c.execute(text(
            "SELECT id FROM apps WHERE slug LIKE :t"), {"t": _SLUG_LIKE}).all()]
        for table, col in (("app_audit", "app_id"), ("studio_objects", "package_id"),
                           ("app_versions", "app_id")):
            c.execute(text(f"DELETE FROM {table} WHERE {col} = ANY(CAST(:ids AS uuid[]))"),
                      {"ids": ids})
        c.execute(text("DELETE FROM apps WHERE slug LIKE :t"), {"t": _SLUG_LIKE})
        c.execute(text("DELETE FROM org_group WHERE slug LIKE :s"), {"s": _GROUP_LIKE})
        c.execute(text("DELETE FROM app_user WHERE email LIKE :e"), {"e": _EMAIL_LIKE})


def test_r8_the_owner_finds_a_record_right_after_its_write(world) -> None:
    async def go() -> Any:
        pid = await _live(world.a, OWEN)
        before = await _search(world.a, OWEN)
        rid = await _write(world.a, OWEN, pid, "note",
                           {"title": f"Visit {WORD}", "body": "Plant 4, Hosur"})
        # An object that `shell.search` does not name is never read.
        await _write(world.a, OWEN, pid, "draft", {"title": f"Hidden {WORD}"})
        return pid, rid, before, await _search(world.a, OWEN)

    pid, rid, before, hits = _run(world, go)
    assert before == []
    [hit] = hits
    assert (hit.app, hit.kind, hit.id) == ("studio", "studio", f"{pid}/note/{rid}")
    assert hit.title == f"Visit {WORD}" and hit.snippet == "Plant 4, Hosur"
    assert hit.href == f"/apps/{pid}" and "note" in hit.hint


def test_r8_a_deleted_record_is_gone(world) -> None:
    async def go() -> Any:
        pid = await _live(world.a, OWEN)
        rid = await _write(world.a, OWEN, pid, "note", {"title": f"Gone {WORD}"})
        assert _ids(await _search(world.a, OWEN)) == {rid}
        async with tenant_session(world.a) as db:
            obj = await objects_store.get_object_by_name(db, "note", package_id=pid)
            assert obj is not None
            assert await objects_store.delete_record(
                db, OWEN, obj.id, rid, package_id=pid, viewer=Viewer(OWEN))
        return await _search(world.a, OWEN)

    assert _run(world, go) == []


def test_r8_a_member_who_neither_owns_nor_installed_finds_nothing(world) -> None:
    async def go() -> Any:
        pid = await _live(world.a, OWEN)
        await _write(world.a, OWEN, pid, "note", {"title": f"Owner only {WORD}"})
        return await _search(world.a, BEN), await _search(world.a, ANA)

    ben, ana = _run(world, go)
    assert ben == [] and ana == []


def test_r8_org_a_records_never_reach_org_b(world) -> None:
    async def go() -> Any:
        pid_a = await _live(world.a, OWEN)
        rid_a = await _write(world.a, OWEN, pid_a, "note", {"title": f"A {WORD}"})
        pid_b = await _live(world.b, ZED)
        rid_b = await _write(world.b, ZED, pid_b, "note", {"title": f"B {WORD}"})
        return rid_a, rid_b, await _search(world.a, OWEN), await _search(world.b, ZED)

    rid_a, rid_b, in_a, in_b = _run(world, go)
    assert _ids(in_a) == {rid_a} and _ids(in_b) == {rid_b}


def test_r8_an_installed_viewer_finds_a_record_and_sees_installed_fields_only(world) -> None:
    async def go() -> Any:
        pid = await _live(world.a, OWEN)
        status, got = await _call("install_package", world.a, OWEN, pid,
                                  payload={"scope": OPS}, grants=PUBLISHER)
        assert status == 201, got
        # Version 2 adds the text field `memo`. The install stays at version 1.
        draft = _manifest(_MIDS[pid], extra_field=True)
        status, got = await _call("save_draft", world.a, OWEN, pid, payload=draft)
        assert status == 200, got
        status, got = await _call("publish", world.a, OWEN, pid, payload={})
        assert status == 200, got
        rid = await _write(world.a, OWEN, pid, "note", {
            "title": f"Shared {WORD}", "body": "Visible body", "memo": "SECRET-MEMO"})
        return rid, await _search(world.a, ANA), await _search(world.a, OWEN), \
            await _search(world.a, BEN)

    rid, ana, owen, ben = _run(world, go)
    [hit] = ana
    assert hit.id.endswith(f"/note/{rid}")
    assert hit.title == f"Shared {WORD}" and hit.snippet == "Visible body"
    assert "SECRET-MEMO" not in repr(hit)
    assert OWEN not in repr(hit)
    # The owner reads the newest version, with the field memo in the snippet.
    assert "SECRET-MEMO" in owen[0].snippet
    assert ben == []


def test_r8_a_hit_carries_the_rules_of_the_version_that_the_member_runs(
        world, monkeypatch) -> None:
    """Task 6984. The owner gets the rules of the live version, and a viewer those of the
    installed one. An org off ``STUDIO_APP_INDEX_ORGS`` gets none.
    Mutations: drop ``rules=`` in ``search._found``, or in ``sources._studio_hit`` -> red."""
    def ruled(mid: str, words: str) -> dict[str, Any]:
        return {**_manifest(mid), "skill": {
            "description": "Notes.", "instructions": words, "actions": ["find"]}}

    async def go() -> Any:
        pid = await _live(world.a, OWEN)
        await _write(world.a, OWEN, pid, "note", {"title": f"Visit {WORD}"})
        await _publish_doc(world.a, OWEN, pid, ruled(_MIDS[pid], "First rule."))
        await _install_ops(world.a, OWEN, pid)
        await _publish_doc(world.a, OWEN, pid, ruled(_MIDS[pid], "Second rule."))
        off = await _search(world.a, OWEN)
        monkeypatch.setattr(get_settings(), "studio_app_index_orgs", world.a)
        return off, await _search(world.a, OWEN), await _search(world.a, ANA)

    [off], [mine], [viewer] = _run(world, go)
    assert off.rules == "" and "rules" not in off.as_dict()
    assert mine.as_dict()["rules"] == "Second rule."
    assert viewer.rules == "First rule."


def test_r8_a_row_rule_hides_a_record_from_a_viewer(world) -> None:
    async def go() -> Any:
        pid = await _live(world.a, OWEN)
        async with tenant_session(world.a) as db:
            obj = await objects_store.get_object_by_name(db, "slip", package_id=pid)
            assert obj is not None
            assert await objects_store.set_access(db, obj.id, [
                {"role": "hr", "read": "all"},
                {"role": "employee", "read": {"where": "employee = $me"}},
            ], package_id=pid)
        rid = await _write(world.a, OWEN, pid, "slip", {"title": f"Pay {WORD}", "employee": ANA})
        status, got = await _call("install_package", world.a, OWEN, pid,
                                  payload={"scope": OPS}, grants=PUBLISHER)
        assert status == 201, got
        return rid, await _search(world.a, OWEN), await _search(world.a, ANA)

    rid, owner, viewer = _run(world, go)
    # The owner passes each row rule. A viewer with no role reads no record (C8a).
    assert _ids(owner) == {rid}
    assert viewer == []


def test_r8_the_flag_off_returns_nothing_and_runs_no_query(world, monkeypatch) -> None:
    calls: list[Any] = []
    real = objects_store.query_records

    async def spy(*a: Any, **kw: Any) -> Any:
        calls.append(kw)
        return await real(*a, **kw)

    async def go() -> Any:
        pid = await _live(world.a, OWEN)
        await _write(world.a, OWEN, pid, "note", {"title": f"Off {WORD}"})
        monkeypatch.setattr(objects_store, "query_records", spy)
        monkeypatch.setattr(get_settings(), "studio_search_orgs", "")
        off = await _search(world.a, OWEN)
        monkeypatch.setattr(get_settings(), "studio_search_orgs", "someone-else")
        other = await _search(world.a, OWEN)
        n_off = len(calls)
        monkeypatch.setattr(get_settings(), "studio_search_orgs", world.a)
        return off, other, n_off, await _search(world.a, OWEN)

    off, other, n_off, on = _run(world, go)
    assert off == [] and other == [] and n_off == 0
    assert len(on) == 1 and calls
    assert all(isinstance(c["viewer"], Viewer) for c in calls)


def test_r8_the_package_host_off_hides_the_installs(world, monkeypatch) -> None:
    async def go() -> Any:
        pid = await _live(world.a, OWEN)
        await _write(world.a, OWEN, pid, "note", {"title": f"Host {WORD}"})
        status, got = await _call("install_package", world.a, OWEN, pid,
                                  payload={"scope": OPS}, grants=PUBLISHER)
        assert status == 201, got
        on = await _search(world.a, ANA)
        monkeypatch.setattr(get_settings(), "package_host_orgs", "")
        return on, await _search(world.a, ANA), await _search(world.a, OWEN)

    on, off, owner = _run(world, go)
    assert len(on) == 1 and off == [] and len(owner) == 1


def test_r8_a_viewer_finds_an_object_only_with_a_declared_read_action(world) -> None:
    async def go() -> Any:
        closed = await _live(world.a, OWEN)
        opened = await _live(world.a, OWEN, ledger_read=True)
        for pid in (closed, opened):
            await _write(world.a, OWEN, pid, "ledger", {"title": f"Book {WORD}"})
            status, got = await _call("install_package", world.a, OWEN, pid,
                                      payload={"scope": OPS}, grants=PUBLISHER)
            assert status == 201, got
        return closed, opened, await _search(world.a, ANA), await _search(world.a, OWEN)

    closed, opened, ana, owen = _run(world, go)
    assert {h.id.split("/")[0] for h in ana} == {opened}
    # The owner path stays the door's owner path: no declared action is needed.
    assert {h.id.split("/")[0] for h in owen} == {closed, opened}


@pytest.mark.parametrize("failure", ["SELECT pg_sleep(5)", "SELECT 1/0"])
def test_r8_a_slow_or_failing_package_keeps_the_hits_and_the_session(
        world, monkeypatch, failure) -> None:
    """The statement runs inside the store, as the verifier's spy did. The
    earlier package's hit comes back, nothing raises and the session commits.

    An event, not a budget: the spy reads the time that is left when the bad
    statement starts, which is its ``statement_timeout``, and the error that
    stops it. Mutation: pass no ``budget_s`` to the store, and the slow
    statement gets the 5 s of the store, not the budget of the search."""
    from sqlalchemy.exc import DBAPIError

    real = objects_store._read_page
    slow: list[str] = []
    seen: list[list[Any]] = []

    async def spy(timed: Any, oid: str, pid: str, *a: Any, **kw: Any) -> Any:
        if pid == slow[0]:
            seen.append([timed._deadline - objects_store._clock(), "ran"])
            try:
                await timed.execute(text(failure), {})
            except DBAPIError as exc:
                seen[-1][1] = "timeout" if objects_store._is_timeout(exc) else "error"
                raise
            except objects_store.QueryError:
                seen[-1][1] = "refused"  # no time was left to start it
                raise
        return await real(timed, oid, pid, *a, **kw)

    async def go() -> Any:
        bad = await _live(world.a, OWEN)
        good = await _live(world.a, OWEN)  # the newest package is read first
        slow.append(bad)
        rid = await _write(world.a, OWEN, good, "note", {"title": f"Fast {WORD}"})
        await _write(world.a, OWEN, bad, "note", {"title": f"Slow {WORD}"})
        # A warm search first: the first search of a process pays its cold
        # start (imports, a cache connect), and that is not the budget under test.
        await _search(world.a, OWEN)
        monkeypatch.setattr(objects_store, "_read_page", spy)
        monkeypatch.setattr(search, "BUDGET_S", 0.8)
        hits = await _search(world.a, OWEN)
        monkeypatch.setattr(objects_store, "_read_page", real)
        monkeypatch.setattr(search, "BUDGET_S", 1.2)
        return good, rid, hits, await _search(world.a, OWEN)

    good, rid, hits, after = _run(world, go)
    assert [h.id for h in hits] == [f"{good}/note/{rid}"]
    assert seen, "the bad package was not read"
    assert all(left <= 0.8 for left, _ in seen), f"a read got more than the budget: {seen}"
    # The slow statement ends on its timeout, never by its end of 5 s.
    ends = {"SELECT pg_sleep(5)": {"timeout", "refused"}, "SELECT 1/0": {"error", "refused"}}
    assert {end for _, end in seen} <= ends[failure], seen
    assert len(after) == 2  # the session pool is healthy, and both packages answer


# --- BRAIN-6: an app that says nothing about search ---------------------------------------------

SECRET = f"secret{TAG}"


@pytest.fixture
def quiet(world, monkeypatch):
    """The world with the default of BRAIN-6 on, and a budget that a slow box meets."""
    for key in ("studio_search_default_orgs", "studio_field_sensitivity_orgs"):
        monkeypatch.setattr(get_settings(), key, "*")
    monkeypatch.setattr(search, "BUDGET_S", 30.0)
    return world


def _quiet_doc(mid: str, shell: dict[str, Any] | None = None, more: bool = False,
               vault: bool = False) -> dict[str, Any]:
    """An app with no ``shell`` key. With *more*, version 2 of it. With *vault*, an
    object whose role ``hr`` may see a ``restricted`` field in the app."""
    title = {"key": "title", "type": "text"}
    doc: dict[str, Any] = {
        "studio": 1, "id": mid, "name": "Quiet", "purpose": "Keep claims.",
        "objects": [
            {"name": "claim", "fields": [
                {"key": "nick", "type": "text", "sensitivity": "personal"},
                {"key": "mail", "type": "email", "sensitivity": "personal"},
                title, *([{"key": "memo", "type": "text"}] if more else [])]},
            {"name": "slip", "fields": [title, {"key": "employee", "type": "person", "hot": True}]},
            # A draft save gives `shut` its default actions, so `extra` comes before it.
            *([{"name": "extra", "fields": [title]}] if more else []),
            {"name": "shut", "fields": [title]}],
        "actions": [{"id": f"l_{n}", "uses": f"object:{n}.list"}
                    for n in ("claim", "slip", *(["extra"] if more else []))],
    }
    if shell is not None:
        doc["shell"] = shell
    if vault:
        doc["roles"] = ["hr"]
        doc["objects"].append({
            "name": "vault",
            "fields": [{"key": "iban", "type": "text", "sensitivity": "restricted"}, title],
            "access": [{"role": "hr", "read": "all", "reveal": ["iban"]}]})
        doc["actions"].append({"id": "l_vault", "uses": "object:vault.list"})
    return doc


async def _quiet_app(org: str, owner: str, shell: dict[str, Any] | None = None,
                     vault: bool = False) -> str:
    mid = f"c5a{TAG}-app{next(_COUNTER)}"
    status, got = await _call("create_package", org, owner,
                              payload=_quiet_doc(mid, shell, vault=vault))
    assert status == 200, got
    pid = str(got["package"]["id"])
    _MIDS[pid] = mid
    status, got = await _call("publish", org, owner, pid, payload={})
    assert status == 200, got
    return pid


async def _install_ops(org: str, owner: str, pid: str) -> None:
    status, got = await _call("install_package", org, owner, pid,
                              payload={"scope": OPS}, grants=PUBLISHER)
    assert status == 201, got


async def _publish_doc(org: str, owner: str, pid: str, doc: dict[str, Any]) -> None:
    status, got = await _call("save_draft", org, owner, pid, payload=doc)
    assert status == 200, got
    status, got = await _call("publish", org, owner, pid, payload={})
    assert status == 200, got


def test_r8_an_app_that_says_nothing_answers_the_owner_and_the_viewer_of_its_org(
        quiet, monkeypatch) -> None:
    """Mutations: drop the default, or give an empty list the default."""
    async def go() -> Any:
        pid = await _quiet_app(quiet.a, OWEN)
        no = await _quiet_app(quiet.a, OWEN, {"search": []})
        other = await _quiet_app(quiet.b, ZED)
        for p in (pid, no):
            await _install_ops(quiet.a, OWEN, p)
        rid = await _write(quiet.a, OWEN, pid, "claim", {"title": f"Roof {WORD}"})
        await _write(quiet.a, OWEN, pid, "shut", {"title": f"No read {WORD}"})
        await _write(quiet.a, OWEN, no, "claim", {"title": f"No {WORD}"})
        rid_b = await _write(quiet.b, ZED, other, "claim", {"title": f"B {WORD}"})
        on = [await _search(o, m) for o, m in (
            (quiet.a, OWEN), (quiet.a, ANA), (quiet.a, BEN), (quiet.b, ZED))]
        monkeypatch.setattr(get_settings(), "studio_search_default_orgs", quiet.b)
        return pid, rid, rid_b, on, await _search(quiet.a, OWEN), await _search(quiet.a, ANA)

    pid, rid, rid_b, (owen, ana, ben, zed), off, off_viewer = _run(quiet, go)
    assert [h.id for h in owen] == [h.id for h in ana] == [f"{pid}/claim/{rid}"]
    assert owen[0].title == f"Roof {WORD}" and owen[0].snippet == ""
    assert ben == [] and _ids(zed) == {rid_b}
    assert off == [] and off_viewer == []


def test_r8_a_sensitive_field_of_a_quiet_app_gives_no_hit_no_title_and_no_snippet(
        quiet, monkeypatch) -> None:
    """Personal and restricted fields come first, and Ana may see the restricted one
    in the app. Mutation: a viewer with the surface ``app``."""
    from gateway.package_host import store as host_store

    monkeypatch.setattr(get_settings(), "studio_app_roles_orgs", quiet.a)

    async def go() -> Any:
        pid = await _quiet_app(quiet.a, OWEN, vault=True)
        await _install_ops(quiet.a, OWEN, pid)
        async with tenant_session(quiet.a) as db:
            found = await host_store.install_at_scope(
                db, app_id=pid, scope_kind="group", scope_subject=OPS)
            assert found is not None
            await host_store.set_role_map(db, install_id=found.id, role_map={"hr": [ANA]})
        both = await _write(quiet.a, OWEN, pid, "claim", {
            "title": f"Roof {WORD}", "nick": SECRET, "mail": f"{SECRET}@c5a.test"})
        await _write(quiet.a, OWEN, pid, "claim", {"nick": f"{SECRET} {WORD}"})
        safe = await _write(quiet.a, OWEN, pid, "vault",
                            {"iban": SECRET, "title": f"Safe {WORD}"})
        await _write(quiet.a, OWEN, pid, "vault", {"iban": f"{SECRET} {WORD}"})
        return both, safe, [(await _search(quiet.a, m, SECRET), await _search(quiet.a, m))
                            for m in (OWEN, ANA)]

    both, safe, seen = _run(quiet, go)
    for secret, word in seen:
        assert secret == []
        # A record with the word in a sensitive field only never shows.
        assert [(h.id.rsplit("/", 1)[1], h.title, h.snippet) for h in word] == [
            (both, f"Roof {WORD}", ""), (safe, f"Safe {WORD}", "")]
        assert SECRET not in repr(word)


def test_r8_a_row_rule_hides_a_record_of_a_quiet_app(quiet) -> None:
    """Mutation: read each package as its owner."""
    async def go() -> Any:
        pid = await _quiet_app(quiet.a, OWEN)
        async with tenant_session(quiet.a) as db:
            obj = await objects_store.get_object_by_name(db, "slip", package_id=pid)
            assert obj is not None
            assert await objects_store.set_access(db, obj.id, [
                {"role": "hr", "read": "all"},
                {"role": "employee", "read": {"where": "employee = $me"}},
            ], package_id=pid)
        slip = await _write(quiet.a, OWEN, pid, "slip", {"title": f"Pay {WORD}", "employee": BEN})
        claim = await _write(quiet.a, OWEN, pid, "claim", {"title": f"Roof {WORD}"})
        await _install_ops(quiet.a, OWEN, pid)
        return slip, claim, await _search(quiet.a, OWEN), await _search(quiet.a, ANA)

    slip, claim, owner, viewer = _run(quiet, go)
    assert _ids(owner) == {slip, claim} and _ids(viewer) == {claim}


def test_r8_an_install_of_a_quiet_app_reads_its_installed_version_only(quiet) -> None:
    """Version 2 adds an object and a field, and version 2 of the second app drops
    its no. Mutation: drop both ``package.project`` and ``package.project_record``.
    Each one alone holds the fields."""
    async def go() -> Any:
        grown = await _quiet_app(quiet.a, OWEN)
        said_no = await _quiet_app(quiet.a, OWEN, {"search": []})
        for pid in (grown, said_no):
            await _install_ops(quiet.a, OWEN, pid)
            await _publish_doc(quiet.a, OWEN, pid, _quiet_doc(_MIDS[pid], more=True))
        claim = await _write(quiet.a, OWEN, grown, "claim",
                             {"title": f"Roof {WORD}", "memo": "NEW-MEMO"})
        extra = await _write(quiet.a, OWEN, grown, "extra", {"title": f"New {WORD}"})
        late = await _write(quiet.a, OWEN, said_no, "claim", {"title": f"Late {WORD}"})
        return claim, extra, late, await _search(quiet.a, OWEN), await _search(quiet.a, ANA)

    claim, extra, late, owner, viewer = _run(quiet, go)
    assert _ids(owner) == {claim, extra, late} and "NEW-MEMO" in repr(owner)
    assert _ids(viewer) == {claim} and "NEW-MEMO" not in repr(viewer)


def _connect(w: Any, org: str, member: str) -> None:
    """A connected ``github`` row of *member*, as the superuser."""
    from tests.unit.test_studio_connection_ask_r8 import APP

    with w.p.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO integration_connections (organization_id, provider, owning_app, "
            "scope_kind, member_email, status) "
            "VALUES (CAST(:o AS uuid), 'github', :a, 'member', :m, 'connected')"),
            {"o": org, "a": APP, "m": member})


@pytest.fixture
def github(quiet):
    yield quiet
    with quiet.p.admin_engine.begin() as c:
        c.execute(text("DELETE FROM integration_connections WHERE member_email LIKE :e"),
                  {"e": _EMAIL_LIKE})


def test_r8_an_app_whose_connection_the_member_lacks_gives_no_hit(github, monkeypatch) -> None:
    """I1a, for an app with a list and for one that says nothing. Mutation: take
    ``connected_apps`` out of ``_candidates``."""
    async def go() -> Any:
        rids = set()
        for shell in ({"search": ["claim"]}, None):
            mid = f"c5a{TAG}-app{next(_COUNTER)}"
            doc = {**_quiet_doc(mid, shell),
                   "connections": [{"name": "github", "as": "member"}]}
            status, got = await _call("create_package", github.a, OWEN, payload=doc)
            assert status == 200, got
            pid = str(got["package"]["id"])
            _MIDS[pid] = mid
            status, got = await _call("publish", github.a, OWEN, pid, payload={})
            assert status == 200, got
            await _install_ops(github.a, OWEN, pid)
            rids.add(await _write(github.a, OWEN, pid, "claim", {"title": f"Roof {WORD}"}))
        monkeypatch.setattr(get_settings(), "studio_connection_gate_orgs", "")
        off = [_ids(await _search(github.a, m)) for m in (OWEN, ANA)]
        monkeypatch.setattr(get_settings(), "studio_connection_gate_orgs", github.a)
        without = [await _search(github.a, m) for m in (OWEN, ANA)]
        _connect(github, github.b, ANA)  # a row of another org never counts
        other = await _search(github.a, ANA)
        _connect(github, github.a, ANA)
        return rids, off, without, other, [_ids(await _search(github.a, m)) for m in (OWEN, ANA)]

    rids, off, without, other, have = _run(github, go)
    assert len(rids) == 2 and off == [rids, rids]
    assert without == [[], []] and other == []
    assert have == [set(), rids]  # the row of Ana opens nothing for Owen


def test_r8_the_statements_of_the_default_stay_under_a_limit(quiet) -> None:
    """The cost of one more app with three objects of four text fields and no hit.
    The row states the worst case of ten such apps from it."""
    from sqlalchemy import event
    from sqlalchemy.engine import Engine

    seen: list[str] = []

    def on(_c: Any, _cur: Any, sql: str, *_a: Any) -> None:
        seen.append(sql)

    def mark(*_a: Any) -> None:
        seen.append("SAVEPOINT")

    async def add() -> None:
        mid = f"c5a{TAG}-app{next(_COUNTER)}"
        fields = [{"key": f"f{i}", "type": "text"} for i in range(5)]
        names = ("one", "two", "three", "four")
        doc = {"studio": 1, "id": mid, "name": "Wide", "purpose": "Keep.",
               "objects": [{"name": n, "fields": fields} for n in names],
               "actions": [{"id": f"l_{n}", "uses": f"object:{n}.list"} for n in names]}
        status, got = await _call("create_package", quiet.a, OWEN, payload=doc)
        assert status == 200, got
        pid = str(got["package"]["id"])
        _MIDS[pid] = mid
        status, got = await _call("publish", quiet.a, OWEN, pid, payload={})
        assert status == 200, got
        await _write(quiet.a, OWEN, pid, "one", {"f0": "other"})

    async def count() -> tuple[int, int]:
        seen.clear()
        assert await _search(quiet.a, OWEN) == []
        return len(seen), sum("SAVEPOINT" not in s for s in seen)

    async def go() -> Any:
        await add()
        await _search(quiet.a, OWEN)
        first = await count()
        await add()
        return first, await count()

    hooks = (("before_cursor_execute", on), ("savepoint", mark), ("release_savepoint", mark))
    for name, fn in hooks:
        event.listen(Engine, name, fn)
    try:
        one, two = _run(quiet, go)
    finally:
        for name, fn in hooks:
            event.remove(Engine, name, fn)
    # Three objects: two reads each, and eight for each of the four fields.
    assert two[1] - one[1] <= 3 * (2 + 4 * 8) and two[0] - one[0] <= 210
