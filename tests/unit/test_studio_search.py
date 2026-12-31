"""WS-STU C5a: company search over Studio records, the hermetic half.

Spec: ``project-docs/specs/ai_studio.md`` §14 C5a. The real database half is
``test_studio_search_r8.py``. Here the store, the session and the package reads
are fakes that record each call.
"""

from __future__ import annotations

import asyncio
import contextlib
import dataclasses
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any

import pytest
from acb_auth.permissions import EffectiveAccess
from acb_auth.roles import UserContext, UserRole
from acb_common import get_settings
from acb_common.studio_access import Viewer
from acb_common.studio_fields import parse_field_spec
from acb_common.studio_query import QueryError
from gateway.retrieval import sources
from gateway.studio import objects_store, packages_store, search

ORG = "0b0e8c1e-5c7a-4f6e-9a35-c3d0c0de0001"
NOW = datetime(2026, 11, 13, tzinfo=UTC)


def member(features: tuple[str, ...] = ("studio",), org: str | None = ORG) -> UserContext:
    return UserContext(
        email="Ana@Customer.Example", role=UserRole.EMPLOYEE,
        access=EffectiveAccess(role_granted=frozenset(f"feature:{f}" for f in features)),
        organization_id=org)


def field(key: str, type_: str = "text") -> Any:
    return parse_field_spec({"key": key, "type": type_})


def package(pid: str, search_objects: list[str], paused: bool = False) -> Any:
    return SimpleNamespace(
        id=pid, name=f"App {pid}", paused_at=NOW if paused else None,
        manifest={"shell": {"search": search_objects}})


def record(rid: str, data: dict[str, Any]) -> Any:
    return objects_store.Record(id=rid, object_id="o", data=data, created_by="w@x.test",
                                updated_by="w@x.test", created_at=NOW, updated_at=NOW)


class World:
    """The fakes. ``rows`` maps (package id, object, field key) to records."""

    def __init__(self) -> None:
        self.packages: list[Any] = []
        self.rows: dict[tuple[str, str, str], list[Any]] = {}
        self.fields: dict[str, list[Any]] = {"note": [field("title"), field("body")]}
        self.queries: list[dict[str, Any]] = []
        self.objects_read: list[str] = []
        self.fail: dict[str, BaseException] = {}
        self.refuse: set[str] = set()

    async def list_live_packages(self, db: Any, who: str) -> list[Any]:
        return self.packages

    async def get_object_by_name(self, db: Any, name: str, *, package_id: str) -> Any:
        self.objects_read.append(name)
        return objects_store.StudioObject(
            id=f"obj-{name}", package_id=package_id, name=name, label=None, created_by="o@x.test",
            created_at=NOW, updated_at=NOW, fields=tuple(self.fields.get(name, ())))

    async def query_records(self, db: Any, *, package_id: str, object_id: str,
                            viewer: Any, filter: Any = None, limit: Any = None,
                            budget_s: Any = None, **_: Any) -> Any:
        self.queries.append({"package": package_id, "object": object_id, "viewer": viewer,
                             "filter": filter, "limit": limit, "budget_s": budget_s})
        if package_id in self.fail:
            raise self.fail[package_id]
        [cond] = filter
        if cond["field"] in self.refuse:
            raise QueryError("query_field_unknown", "no")
        rows = self.rows.get((package_id, object_id.removeprefix("obj-"), cond["field"]), [])
        return SimpleNamespace(records=tuple(rows[: int(limit)]))


@pytest.fixture()
def world(monkeypatch) -> World:
    w = World()

    @contextlib.asynccontextmanager
    async def session():
        yield SimpleNamespace(begin_nested=lambda: _Nested())

    monkeypatch.setattr(search, "_tenant_session", session)
    monkeypatch.setattr(packages_store, "list_live_packages", w.list_live_packages)
    monkeypatch.setattr(objects_store, "get_object_by_name", w.get_object_by_name)
    monkeypatch.setattr(objects_store, "query_records", w.query_records)
    settings = get_settings()
    monkeypatch.setattr(settings, "studio_orgs", ORG, raising=False)
    monkeypatch.setattr(settings, "studio_search_orgs", ORG, raising=False)
    monkeypatch.setattr(settings, "package_host_orgs", "", raising=False)
    return w


class _Nested:
    async def __aenter__(self) -> None:
        return None

    async def __aexit__(self, *exc: object) -> bool:
        return False


def find(user: UserContext | None = None, q: str = "acme", k: int = 10) -> list[sources.Hit]:
    return asyncio.run(sources.REGISTRY["studio"].find(user or member(), q, k))


def test_the_source_is_last_in_the_registry_with_its_feature() -> None:
    # HRD-21 (task 3225): the `chat` source joins the registry after `studio`, so
    # `studio` is the last source of the apps and `chat` the one that follows it.
    # KG-20: `connections` follows them, and the route never searches it.
    searched = [k for k, s in sources.REGISTRY.items() if s.searched]
    assert searched[-2:] == ["studio", "chat"]
    source = sources.REGISTRY["studio"]
    assert (source.key, source.feature, source.label) == ("studio", "studio", "Studio apps")
    assert source.gate is not None and source.meaning is False


def test_the_flag_off_reads_nothing(world, monkeypatch) -> None:
    world.packages = [package("p1", ["note"])]
    world.rows[("p1", "note", "title")] = [record("r1", {"title": "Acme"})]
    for value in ("", "other-org"):
        monkeypatch.setattr(get_settings(), "studio_search_orgs", value)
        assert find() == []
        assert world.queries == [] and world.objects_read == []


def test_each_gate_closes_the_source(world, monkeypatch) -> None:
    world.packages = [package("p1", ["note"])]
    world.rows[("p1", "note", "title")] = [record("r1", {"title": "Acme"})]
    assert len(find()) == 1
    assert find(member(("projects",))) == []  # no feature:studio
    assert find(member(org=None)) == []
    monkeypatch.setattr(get_settings(), "studio_orgs", "")
    assert find() == []
    assert len(world.queries) == 2  # the one open call asked the two text fields


def test_only_the_objects_of_shell_search_are_read(world) -> None:
    world.packages = [package("p1", ["note"]), package("p2", [])]
    world.fields["draft"] = [field("title")]
    world.rows[("p1", "draft", "title")] = [record("x", {"title": "acme"})]
    assert find() == []
    assert set(world.objects_read) == {"note"}
    assert {q["package"] for q in world.queries} == {"p1"}


def test_a_paused_package_is_skipped(world) -> None:
    world.packages = [package("p1", ["note"], paused=True)]
    assert find() == [] and world.queries == []


def test_the_query_always_passes_the_session_viewer_and_contains(world) -> None:
    world.packages = [package("p1", ["note"])]
    find()
    assert world.queries
    for q in world.queries:
        assert q["viewer"] == Viewer("ana@customer.example", surface="search")
        assert q["filter"][0]["op"] == "contains" and q["filter"][0]["value"] == "acme"


def test_the_title_and_snippet_come_from_the_text_fields_only(world) -> None:
    world.fields["note"] = [field("title"), field("body"), field("amount", "number"),
                            field("secret_note", "checkbox")]
    world.packages = [package("p1", ["note"])]
    world.rows[("p1", "note", "title")] = [record("r1", {
        "title": "Acme deal", "body": "line one\nline two", "amount": 99, "secret_note": True})]
    [hit] = find()
    assert hit.title == "Acme deal" and hit.snippet == "line one line two"
    assert "99" not in repr(hit)
    assert hit.id == "p1/note/r1" and hit.href == "/apps/p1" and hit.hint == "App p1 · note"


def test_a_field_the_store_refuses_is_skipped(world) -> None:
    world.packages = [package("p1", ["note"])]
    world.refuse = {"title"}
    world.rows[("p1", "note", "body")] = [record("r1", {"body": "Acme"})]
    assert [h.id for h in find()] == ["p1/note/r1"]


def test_caps_for_each_package_and_in_all(world) -> None:
    world.packages = [package(f"p{i}", ["note"]) for i in range(4)]
    for i in range(4):
        world.rows[(f"p{i}", "note", "title")] = [
            record(f"r{i}{j}", {"title": f"Acme {j}"}) for j in range(9)]
    hits = find(k=100)
    assert len(hits) == 4 * search.PER_PACKAGE <= search.MAX_TOTAL
    assert all(q["limit"] <= search.PER_PACKAGE for q in world.queries)
    assert len(find(k=7)) == 7


@pytest.mark.parametrize("error", [QueryError("query_timeout", "slow"), RuntimeError("db down")])
def test_a_failed_or_slow_package_is_skipped_and_the_next_is_read(world, error) -> None:
    world.packages = [package(f"p{i}", ["note"]) for i in (1, 2, 3)]
    for i in (1, 3):
        world.rows[(f"p{i}", "note", "title")] = [record(f"r{i}", {"title": "Acme"})]
    world.fail = {"p2": error}
    assert [h.id for h in find()] == ["p1/note/r1", "p3/note/r3"]


def test_a_package_that_raises_outside_a_statement_never_fails_the_search(
        world, monkeypatch) -> None:
    """The package-level guard: the next package is read (continue, not break)."""
    world.packages = [package(f"p{i}", ["note"]) for i in (1, 2, 3)]
    for i in (1, 3):
        world.rows[(f"p{i}", "note", "title")] = [record(f"r{i}", {"title": "Acme"})]
    real = search._read_package

    async def boom(db: Any, pkg: Any, *a: Any, **kw: Any) -> Any:
        if pkg.id == "p2":
            raise RuntimeError("bad manifest")
        return await real(db, pkg, *a, **kw)

    monkeypatch.setattr(search, "_read_package", boom)
    assert [h.id for h in find()] == ["p1/note/r1", "p3/note/r3"]


def test_each_statement_gets_the_time_left_as_its_deadline(world) -> None:
    world.packages = [package("p1", ["note"])]
    find()
    assert world.queries
    for q in world.queries:
        assert 0 < q["budget_s"] <= search.BUDGET_S


def test_an_spent_clock_reads_no_statement(world, monkeypatch) -> None:
    monkeypatch.setattr(search, "BUDGET_S", 0.0)
    world.packages = [package("p1", ["note"])]
    assert find() == [] and world.queries == []


def test_the_search_calls_no_wait_for() -> None:
    """A statement is never cancelled from outside: the store holds the deadline."""
    import inspect

    assert "wait_for" not in inspect.getsource(search)
    assert "budget_s" in inspect.signature(objects_store.query_records).parameters


def test_the_flag_layers_each_close_search_records_itself(world, monkeypatch) -> None:
    """Fences ``search_records`` on its own, not through the source gate."""
    world.packages = [package("p1", ["note"])]
    world.rows[("p1", "note", "title")] = [record("r1", {"title": "Acme"})]
    assert len(asyncio.run(search.search_records(member(), "acme", 5))) == 1
    for key in ("studio_search_orgs", "studio_orgs"):
        monkeypatch.setattr(get_settings(), key, "")
        n = len(world.queries)
        assert asyncio.run(search.search_records(member(), "acme", 5)) == []
        assert len(world.queries) == n
        monkeypatch.setattr(get_settings(), key, ORG)


def _install(app_id: str, manifest: dict[str, Any]) -> Any:
    from gateway.package_host import resolve

    return resolve.InstallRow(id=f"i-{app_id}", app_id=app_id, scope_kind="org",
                              scope_subject="", created_at=NOW, manifest=manifest, version=1)


def _installed_world(world: World, monkeypatch, rows: list[Any]) -> None:
    from gateway.package_host import resolve

    async def visible(db: Any, *, viewer: str) -> list[Any]:
        return rows

    monkeypatch.setattr(resolve, "visible_installs", visible)
    monkeypatch.setattr(get_settings(), "package_host_orgs", ORG, raising=False)


def _manifest(actions: list[str], fields: list[str] | None = None) -> dict[str, Any]:
    return {"name": "Notes app", "shell": {"search": ["note"]},
            "objects": [{"name": "note", "fields": [
                {"key": k, "type": "text"} for k in (fields or ["title", "body"])]}],
            "actions": [{"id": f"a{i}", "uses": u} for i, u in enumerate(actions)]}


@pytest.mark.parametrize("actions,found", [
    ([], False), (["object:note.create"], False), (["object:other.list"], False),
    (["object:note.list"], True), (["object:note.get"], True)])
def test_a_viewer_searches_an_object_only_with_a_declared_read_action(
        world, monkeypatch, actions, found) -> None:
    _installed_world(world, monkeypatch, [_install("app1", _manifest(actions))])
    world.rows[("app1", "note", "title")] = [record("r1", {"title": "Acme"})]
    assert (len(find()) == 1) is found
    assert bool(world.queries) is found


def test_a_viewer_snippet_holds_installed_fields_only(world, monkeypatch) -> None:
    """The project() layer. The store row holds a field of a newer version."""
    _installed_world(world, monkeypatch,
                     [_install("app1", _manifest(["object:note.list"], ["title", "body"]))])
    world.fields["note"] = [field("title"), field("body"), field("memo")]
    world.rows[("app1", "note", "title")] = [record("r1", {
        "title": "Acme", "body": "shown", "memo": "SECRET"})]
    [hit] = find()
    assert hit.snippet == "shown" and "SECRET" not in repr(hit)
    assert {c["filter"][0]["field"] for c in world.queries} == {"title", "body"}


def test_owned_and_installed_packages_share_the_cap(world, monkeypatch) -> None:
    world.packages = [package(f"p{i}", ["note"]) for i in range(12)]
    rows = [_install(f"app{i}", _manifest(["object:note.list"])) for i in range(2)]
    _installed_world(world, monkeypatch, rows)
    for pid in [f"p{i}" for i in range(12)] + ["app0", "app1"]:
        world.rows[(pid, "note", "title")] = [record(f"r-{pid}", {"title": "Acme"})]
    ids = {h.id.split("/")[0] for h in find(k=100)}
    assert {"app0", "app1"} <= ids
    assert len(ids) == search.MAX_PACKAGES


def test_the_clock_starts_before_the_packages_load(world, monkeypatch) -> None:
    clock = iter([0.0, 0.0, 99.0, 99.0, 99.0, 99.0, 99.0, 99.0])
    monkeypatch.setattr(search, "time", SimpleNamespace(monotonic=lambda: next(clock, 99.0)))
    world.packages = [package("p1", ["note"])]
    world.rows[("p1", "note", "title")] = [record("r1", {"title": "Acme"})]
    assert find() == [] and world.queries == []


def test_an_empty_word_reads_nothing(world) -> None:
    world.packages = [package("p1", ["note"])]
    assert find(q="   ") == [] and world.queries == []


def test_a_cancel_that_another_error_replaced_still_stops_the_search(world, monkeypatch) -> None:
    """Round 3. A task cancelled in the middle of a statement can see its cancel
    replaced by an error from the ``finally`` of the store. The search must stop,
    not swallow it and go on to the next read."""
    world.packages = [package(f"p{i}", ["note"]) for i in (1, 2)]
    started = asyncio.Event()

    async def replaced(db: Any, **kw: Any) -> Any:
        world.queries.append({"package": kw["package_id"]})
        started.set()
        try:
            await asyncio.sleep(30)
        finally:
            raise RuntimeError("PendingRollbackError stands in for the store's finally")

    monkeypatch.setattr(objects_store, "query_records", replaced)

    async def run() -> None:
        task = asyncio.ensure_future(search.search_records(member(), "acme", 10))
        await started.wait()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert task.cancelled()

    asyncio.run(run())
    assert len(world.queries) == 1  # the next read never started


def test_an_error_with_no_cancel_is_still_skipped(world) -> None:
    world.packages = [package("p1", ["note"])]
    world.fail = {"p1": RuntimeError("db down")}
    assert find() == []


# --- BRAIN-6: an app that says nothing about search ---------------------------------------------

DEFAULT_FLAGS = ("studio_search_default_orgs", "studio_field_sensitivity_orgs")


@pytest.fixture()
def quiet(world, monkeypatch) -> World:
    """The world with the default of BRAIN-6 on."""
    for key in DEFAULT_FLAGS:
        monkeypatch.setattr(get_settings(), key, ORG, raising=False)
    return world


def _obj(name: str, *fields: dict[str, Any], **more: Any) -> dict[str, Any]:
    return {"name": name, "fields": list(fields) or [{"key": "title", "type": "text"}], **more}


def _doc(*objects: dict[str, Any], reads: list[str] | None = None, **more: Any) -> dict[str, Any]:
    """A manifest with no ``shell`` and a list action on each object."""
    named = [o["name"] for o in objects] if reads is None else reads
    return {"name": "Quiet", "objects": list(objects),
            "actions": [{"id": f"l_{n}", "uses": f"object:{n}.list"} for n in named], **more}


def _own(pid: str, manifest: dict[str, Any]) -> Any:
    return SimpleNamespace(id=pid, name=f"App {pid}", paused_at=None, manifest=manifest)


def _hit_row(world: World, *pids: str, key: str = "note", n: int = 1) -> None:
    for pid in pids:
        world.rows[(pid, key, "title")] = [
            record(f"r-{pid}-{i}", {"title": "Acme"}) for i in range(n)]


def test_an_app_that_says_nothing_joins_only_with_the_three_flags(quiet, monkeypatch) -> None:
    """Mutation: drop one flag of ``search_default_allowed``."""
    quiet.packages = [_own("p1", _doc(_obj("note")))]
    _hit_row(quiet, "p1")
    assert [h.id for h in find()] == ["p1/note/r-p1-0"]
    for key in (*DEFAULT_FLAGS, "studio_search_orgs"):
        quiet.queries.clear()
        for value in ("", "other-org"):
            monkeypatch.setattr(get_settings(), key, value)
            assert find() == [] and quiet.queries == [], key
        monkeypatch.setattr(get_settings(), key, ORG)


@pytest.mark.parametrize("shell,joins", [
    (None, True), ({}, True), ({"jobs": []}, True), ({"search": []}, False),
    ({"search": None}, False), ({"search": "note"}, False), ({"search": [7]}, False),
    ("note", False), ([], False)])
def test_only_an_absent_key_says_nothing(quiet, shell, joins) -> None:
    """An empty list is a no. Mutation: ask ``not search_objects(manifest)``."""
    quiet.packages = [_own("p1", _doc(_obj("note"), shell=shell))]
    _hit_row(quiet, "p1")
    assert bool(find()) is joins and bool(quiet.queries) is joins


def test_the_default_reads_the_first_three_objects_with_a_text_and_a_read(quiet) -> None:
    """For the owner too. Mutations: drop the read test, the ``notes_of`` test,
    the ``many`` test or the cut."""
    text = {"key": "title", "type": "text"}
    objects = [
        _obj("count", {"key": "n", "type": "number"}), _obj("mail", {"key": "m", "type": "email"}),
        _obj("essay", {"key": "e", "type": "longText"}), _obj("tags", {**text, "many": True}),
        _obj("closed"), _obj("talk", text, notes_of="one"),
        _obj("one"), _obj("two"), _obj("three"), _obj("four")]
    names = [o["name"] for o in objects if o["name"] != "closed"]
    doc = _doc(*objects, reads=names)
    doc["actions"].append({"id": "c", "uses": "object:closed.create"})
    doc["actions"] = [a for a in doc["actions"] if a["id"] != "l_two"]
    doc["actions"].append({"id": "g", "uses": "object:two.get"})
    quiet.packages = [_own("p1", doc)]
    find()
    assert quiet.objects_read == ["one", "two", "three"]


def test_the_default_asks_single_text_and_email_fields_only_and_at_most_four(quiet) -> None:
    """Mutation: add a type to ``TEXT_TYPES``, or drop the cut of the fields."""
    quiet.fields["note"] = [
        field("essay", "longText"), field("page", "richText"), field("scan", "file"),
        parse_field_spec({"key": "tags", "type": "text", "many": True}),
        field("title"), field("mail", "email"), field("c"), field("d"), field("e")]
    quiet.packages = [_own("p1", _doc(_obj("note")))]
    find()
    assert [q["filter"][0]["field"] for q in quiet.queries] == ["title", "mail", "c", "d"]


def test_a_level_changes_neither_the_objects_nor_the_fields_of_the_default(quiet) -> None:
    """A sensitive field keeps its place, so a miss of the next one tells no level.
    Mutation: leave a field with a ``sensitivity`` out of the choice."""
    def docs(level: dict[str, str]) -> dict[str, Any]:
        secret = {"key": "title", "type": "text", **level}
        return _doc(_obj("one", secret), _obj("two"), _obj("three"), _obj("four"))
    asked = []
    for level in ({}, {"sensitivity": "restricted"}):
        quiet.objects_read.clear()
        quiet.queries.clear()
        quiet.fields["one"] = [parse_field_spec({"key": k, "type": "text", **level})
                               for k in "abcd"] + [field("e")]
        quiet.packages = [_own("p1", docs(level))]
        find()
        asked.append((list(quiet.objects_read),
                      [q["filter"][0]["field"] for q in quiet.queries]))
    assert asked[0] == asked[1] == (["one", "two", "three"], ["a", "b", "c", "d"])


def test_an_app_with_a_list_comes_before_an_app_that_says_nothing(quiet, monkeypatch) -> None:
    """The newest apps say nothing here, and each app with a list still answers
    first. Mutation: put both kinds in one list."""
    silent = [f"s{i}" for i in range(12)]
    named = [f"n{i}" for i in range(3)]
    quiet.packages = [_own(p, _doc(_obj("note"))) for p in silent] + [
        package(p, ["note"]) for p in named]
    _installed_world(quiet, monkeypatch, [
        _install("in0", {**_manifest(["object:note.list"]), "shell": None}),
        _install("in1", _manifest(["object:note.list"]))])
    _hit_row(quiet, *silent, *named, "in0", "in1")
    ids = [h.id.split("/")[0] for h in find(k=100)]
    # Four named apps, then six places: one for the quiet install, five for the owner.
    assert ids == [*named, "in1", *silent[:5], "in0"]
    _hit_row(quiet, *silent, *named, "in0", "in1", n=9)
    assert [h.id.split("/")[0] for h in find(k=20)][::5] == [*named, "in1"]


def test_ten_apps_with_a_list_leave_no_place_for_the_default(quiet, monkeypatch) -> None:
    named = [f"n{i}" for i in range(10)]
    quiet.packages = [_own("s", _doc(_obj("note"))), *(package(p, ["note"]) for p in named)]
    _hit_row(quiet, "s", *named)
    on = [h.id for h in find(k=100)]
    monkeypatch.setattr(get_settings(), "studio_search_default_orgs", "")
    assert on == [h.id for h in find(k=100)] and len(on) == 10


@pytest.mark.parametrize("own,apps,places,want", [
    (12, 12, 10, (6, 4)), (12, 2, 10, (8, 2)), (1, 12, 10, (1, 9)), (12, 0, 10, (10, 0)),
    (12, 12, 3, (2, 1)), (12, 12, 1, (1, 0)), (0, 12, 1, (0, 1)), (12, 12, 0, (0, 0))])
def test_the_places_of_the_owner_and_of_the_installs(own, apps, places, want) -> None:
    got = search._share(list(range(own)), list(range(apps)), places)
    assert (sum(not v for _p, v in got), sum(v for _p, v in got)) == want


def test_the_graph_rule_never_learns_the_default(quiet) -> None:
    """BRAIN-7 asks ``search_objects``. Mutation: put the default in it."""
    assert search.search_objects(_doc(_obj("note"))) == []
    assert search._names(_doc(_obj("note"))) == []
    assert search._names(_doc(_obj("note")), True) == ["note"]


def test_slow_default_apps_never_cost_the_hits_of_an_app_with_a_list(quiet, monkeypatch) -> None:
    """The route gives a word a short share, and each read of a default app runs
    to its deadline, as a ``statement_timeout`` does. An event, not a time: the
    source answers ``ok``. Mutation: hand no ``budget_s`` to the source, and the
    route cancels it, so the named hit goes too."""
    from gateway.retrieval import company

    quiet.packages = [*(_own(f"s{i}", _doc(_obj("note"))) for i in range(9)),
                      package("n", ["note"])]
    _hit_row(quiet, "n")
    real, slow = quiet.query_records, []

    async def query(db: Any, **kw: Any) -> Any:
        if kw["package_id"] != "n":
            slow.append(kw["budget_s"])
            await asyncio.sleep(kw["budget_s"])
            raise QueryError("query_timeout", "slow")
        return await real(db, **kw)

    monkeypatch.setattr(objects_store, "query_records", query)

    async def go() -> Any:
        until = asyncio.get_running_loop().time() + 0.6
        return await company._ask_one(member(), "studio", "acme", 5, hybrid=False,
                                      options={}, since=None, deadline=until)

    got = asyncio.run(go())
    assert got.state == "ok" and [h.id for h in got.hits] == ["n/note/r-n-0"]
    assert slow and all(left <= 0.6 * search.BUDGET_SHARE for left in slow)


@pytest.mark.parametrize("given", [None, 1.5, 0.5])
def test_the_clock_is_a_part_of_the_time_of_the_route(world, given) -> None:
    """1.5 s of the route is the 1.2 s of before."""
    world.packages = [package("p1", ["note"])]
    asyncio.run(search.search_records(member(), "acme", 5, budget_s=given))
    top = search.BUDGET_S if given is None else min(search.BUDGET_S, given * 0.8)
    assert 0 < world.queries[0]["budget_s"] <= top and search.BUDGET_SHARE * 1.5 <= 1.2 + 1e-9


def test_a_closed_connection_takes_no_place_and_the_reads_are_shared(quiet, monkeypatch) -> None:
    """I1a. The rule is the one of the door, with one read of the connections and
    one of the approved accounts for all apps. Mutations: test after the caps, or
    call ``_needs_connection`` with no ``held``."""
    from gateway.package_host import resolve
    from gateway.routes.studio import invoke
    from gateway.studio import account_approvals

    pin = resolve.AccountPin("row", "consent")
    calls: list[str] = []

    async def met(db: Any, *, viewer: str) -> Any:
        calls.append(viewer)
        account = SimpleNamespace(id="row", consent_id="consent", scopes=frozenset())
        return resolve.Met(org={"zoho": (account,)}, member={"github": (frozenset(),)})

    async def pins_of_many(db: Any, versions: Any) -> Any:
        calls.append(str(sorted(versions)))
        return {("in0", 1): {"zoho": pin}}

    async def pins_of(db: Any, *, app_id: str, version: int) -> Any:
        return {"zoho": pin} if app_id == "in0" else {}

    monkeypatch.setattr(resolve, "met_connections", met)
    monkeypatch.setattr(account_approvals, "pins_of_many", pins_of_many)
    monkeypatch.setattr(account_approvals, "pins_of", pins_of)
    lacks = [{"name": "outlook_calendar", "as": "member"}]
    has = [{"name": "github", "as": "member"}]
    org = [{"name": "zoho", "as": "org"}]
    quiet.packages = [
        *(_own(f"c{i}", _doc(_obj("note"), connections=lacks, shell={"search": ["note"]}))
          for i in range(10)),
        _own("bad", _doc(_obj("note"), connections="zoho")),
        _own("own_org", _doc(_obj("note"), connections=org)),
        _own("ok", _doc(_obj("note"), connections=has)), _own("plain", _doc(_obj("note")))]
    rows = [_install(a, _doc(_obj("note"), connections=c)) for a, c in (
        ("in0", org), ("in1", org), ("in2", lacks))]
    rows = [r._replace(review_status="approved") if hasattr(r, "_replace")
            else dataclasses.replace(r, review_status="approved") for r in rows]
    _installed_world(quiet, monkeypatch, rows)
    monkeypatch.setattr(get_settings(), "studio_connection_gate_orgs", ORG, raising=False)

    async def go() -> Any:
        return await search._candidates(None, "ana@customer.example", ORG, True)

    got = [str(p.id) for p, _v in asyncio.run(go())]
    assert got == ["ok", "plain", "in0"]
    assert calls == ["ana@customer.example", str([("in0", 1), ("in1", 1), ("in2", 1)])]

    async def door(app: Any, install: Any) -> bool:
        return await invoke._needs_connection(
            None, "ana@customer.example", app.manifest, "", org=ORG, install=install) is None

    from gateway.package_host import viewer
    shown = [viewer.installed([r], r.app_id) for r in rows]
    assert [p.id for p in quiet.packages if asyncio.run(door(p, None))] == ["ok", "plain"]
    assert [a.id for a in shown if asyncio.run(door(a, a))] == ["in0"]
    monkeypatch.setattr(get_settings(), "studio_connection_gate_orgs", "")
    calls.clear()
    assert len(asyncio.run(go())) == 10 and calls == []
