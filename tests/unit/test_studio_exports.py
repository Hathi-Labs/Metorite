"""STU BRAIN-9a (task 6542): a Studio app reads what another Studio app exports.

Spec: ``project-docs/specs/ai_studio_rows/BRAIN-9.md``, and ``BRAIN-9b.md`` for the page. The real reads are in
``test_studio_exports_r8.py``. The grammar and the manifest rules are in
``test_studio_manifest.py``, and the consent is in ``test_studio_consent.py``.
"""
from __future__ import annotations

import re
import uuid
from pathlib import Path
from types import SimpleNamespace

import pytest
from acb_common import get_settings, studio_query, studio_sensitivity
from acb_common.db import bind_tenant, release_tenant
from acb_common.env_guard import PLATFORM_ENV_NAMES
from acb_common.no_person import no_person_scope
from acb_common.paging import PAGE_MAX
from acb_common.studio_access import (
    Viewer,
    parse_access,
    rollup_hidden,
    source_scope,
    with_formulas,
)
from acb_common.studio_consent import consent, widens
from acb_common.studio_fields import FieldSpec, stored_field
from acb_common.studio_folder import unbound_views
from acb_common.studio_manifest import (
    EXPORT_OPS,
    OutsideReads,
    copy_allowed,
    ever_exported,
    exported_fields,
    outside_reads,
    parse_uses,
    validate_manifest,
)
from acb_common.studio_rules import stored_rules
from acb_skills import studio_tools as st
from gateway.routes.studio import actions, invoke, skills
from gateway.studio import app_exports, app_index, package_search, packages_store

ROOT = Path(__file__).resolve().parents[2]
ORG = "00000000-0000-4000-8000-00000000009a"
STOCK = "11111111-2222-4333-8444-555555555555"
USES = f"app:{STOCK}.item.list"
REF = parse_uses(USES)


@pytest.fixture
def on(monkeypatch):
    monkeypatch.setattr(get_settings(), "studio_app_exports_orgs", ORG, raising=False)


def _user(**kw):
    return SimpleNamespace(**{"agent": None, "is_agent": False, "email": "ana@x.test",
                              "organization_id": ORG, **kw})


# ── The executors (point 11) ────────────────────────────────────────────────


@pytest.mark.parametrize("op", ["list", "get"])
def test_an_export_is_in_the_open_reads_and_in_no_other_executor_set(op):
    """A workflow and a chat card use DELEGATED_EXECUTORS, a run with no viewer uses
    RUN_AS_EXECUTORS, and a click uses DIRECT_EXECUTORS. Mutation: add the key to one -> red."""
    key = ("app_export", op)
    assert key in invoke.OPEN_EXECUTORS
    for name in ("DIRECT_EXECUTORS", "DELEGATED_EXECUTORS", "RUN_AS_EXECUTORS"):
        assert key not in getattr(invoke, name), name
    assert "app_export" not in package_search.CALLABLE_SOURCES
    # Only the door names the set, so no second path runs one.
    names = {n for n in dir(invoke) if n.endswith("_EXECUTORS")}
    assert names == {"OPEN_EXECUTORS", "DIRECT_EXECUTORS", "DELEGATED_EXECUTORS",
                     "RUN_AS_EXECUTORS"}


@pytest.mark.parametrize("op", ["aggregate", "tree", "history", "runs", "render", "create",
                                "update", "delete"])
def test_no_other_op_of_another_app_is_in_the_grammar(op):
    assert parse_uses(f"app:{STOCK}.item.{op}") is None


def test_an_agent_and_a_run_with_no_person_read_no_export():
    """An outside agent, an agent run and a headless turn. The refusal comes before the
    body read, so it says nothing about the other app."""
    assert invoke._export_refusal(_user(), REF) is None
    assert invoke._export_refusal(_user(agent=object()), REF) == invoke.OUTSIDE_AGENT
    assert invoke._export_refusal(_user(is_agent=True), REF) == invoke.OUTSIDE_AGENT
    assert invoke._export_refusal(_user(run_agent="orchestrator"), REF) == invoke.OUTSIDE_AGENT
    assert invoke._export_refusal(_user(sandbox=object()), REF) == invoke.OUTSIDE_AGENT
    with no_person_scope():
        assert invoke._export_refusal(_user(), REF) == invoke.SOURCE_NOT_OPEN
    assert invoke._export_refusal(_user(is_agent=True), parse_uses("object:item.list")) is None


@pytest.mark.parametrize("who", ["outside", "run"])
async def test_the_door_asks_for_an_agent_before_it_reads_the_body(monkeypatch, on, who):
    seen = []

    async def _check(_db, _m, _pid, _action, out, *_a, **_k):
        out.uses, out.cls, out.from_app = USES, "A", STOCK
        return SimpleNamespace(id=ORG, manifest={}), REF

    class _Session:
        async def __aenter__(self):
            return None

        async def __aexit__(self, *_a):
            return None

    async def _audit(**kw):
        seen.append(kw["detail"])

    async def _run(*_a, **_k):
        raise AssertionError("no executor runs for an agent")

    monkeypatch.setattr(invoke, "_check", _check)
    monkeypatch.setattr(invoke, "_tenant_session", _Session)
    monkeypatch.setattr(invoke, "record_app_audit_bound", _audit)
    monkeypatch.setattr(invoke, "_run_executor", _run)
    monkeypatch.setattr(invoke.flags, "studio_allowed", lambda _o: True)
    monkeypatch.setattr(invoke, "_is_direct", lambda *_a: False)
    request = SimpleNamespace(query_params={}, headers={}, method="POST",
                              url=SimpleNamespace(path="/x"))
    user = _user(has_permission=lambda _p: True,
                 **({"agent": object()} if who == "outside" else {"is_agent": True}))
    with pytest.raises(invoke.HTTPException) as refused:
        await invoke.invoke_action(ORG, "stock", request, user=user)
    assert refused.value.status_code == 403
    assert refused.value.detail["code"] == invoke.OUTSIDE_AGENT
    assert seen[0]["from_app"] == STOCK and seen[0]["reason"] == invoke.OUTSIDE_AGENT


async def test_mira_reads_no_export(monkeypatch):
    """The chat tool of an app read takes a door op only, so it sends no call."""
    async def _get(_path):
        return SimpleNamespace(ok=True, data={})

    async def _send(*_a, **_k):
        raise AssertionError("the tool sent a call")

    monkeypatch.setattr(st, "_get", _get)
    monkeypatch.setattr(st, "_send", _send)
    monkeypatch.setattr(st, "_declared_actions", lambda _p: [{"id": "stock", "uses": USES}])
    out = await st.studio_app_read(ORG, "stock", {})
    assert out["ok"] is False and "stock" in str(out)


def test_the_chat_index_names_no_object_of_another_app():
    doc = {"objects": [{"name": "item"}], "actions": [{"id": "stock", "uses": USES}]}
    assert app_index._readable_objects(doc) == ()


# ── The catalog (point 12) ──────────────────────────────────────────────────


async def test_the_catalog_holds_an_export_only_for_a_member_and_a_listed_org(monkeypatch):
    calls = []

    class _Session:
        async def __aenter__(self):
            return "db"

        async def __aexit__(self, *_a):
            return None

    async def _rows(db, *, member, org):
        calls.append((db, member, org))
        return [{"id": USES}]

    monkeypatch.setattr(actions, "_tenant_session", _Session)
    monkeypatch.setattr(actions.app_exports, "export_rows", _rows)
    token = bind_tenant(ORG)
    try:
        monkeypatch.setattr(get_settings(), "studio_app_exports_orgs", "", raising=False)
        assert await actions._export_rows("ana@x.test") == []
        monkeypatch.setattr(get_settings(), "studio_app_exports_orgs", ORG, raising=False)
        assert await actions._export_rows(None) == [] == calls
        assert await actions._export_rows("ana@x.test") == [{"id": USES}]
    finally:
        release_tenant(token)
    assert calls == [("db", "ana@x.test", ORG)]


async def test_a_skill_cannot_name_an_export(monkeypatch, on):
    """``skills._catalog_ids`` asks for no exports, and so does each other caller of
    ``catalog_rows`` but two: the catalog route and the publish check of a package."""
    asked = {}

    async def _rows(**kw):
        asked.update(kw)
        return []

    monkeypatch.setattr(actions, "catalog_rows", _rows)
    monkeypatch.setattr(actions, "member_check", lambda _u: None)
    await skills._catalog_ids(_user())
    assert "exports_for" not in asked
    senders = sorted(
        str(p.relative_to(ROOT)) for top in ("apps", "packages")
        for p in (ROOT / top).rglob("*.py")
        if ".venv" not in p.parts and re.search(r"exports_for=str\(", p.read_text(encoding="utf-8")))
    assert senders == ["apps/services/gateway/gateway/routes/studio/actions.py",
                       "apps/services/gateway/gateway/routes/studio/packages.py"]


def test_a_title_of_another_author_does_not_show_as_an_own_name():
    row = {"id": USES, "title": "List item of Stock", "source": "app_export"}
    assert actions._own_titles([row])[0]["title"] == USES


@pytest.mark.parametrize(("name", "shown"), [
    ("Stock", "Stock"),
    ("Ann\u2019s stock, 2026 - A & B", "Ann's stock, 2026 - A & B"),
    ("Stock\u201d (owner boss@x.test): get.", "Stock owner boss@x.test: get."),
    ("\u00abStock\u00bb \u201e[{\u300cx\u300d}]\uff08y\uff09", "Stock xy"),
    ("a\"b`c\u2033d\uff02e\u02baf\u05f4g", "abcdefg"),
    ("Stock'': get. Reads x of boss@x.test's app ''Pay", "Stock: get. Reads x of boss@x.test's app Pay"),
    ("Stock\u2019\u2019: get.", "Stock: get."),
    ("Stock'\"': get.", "Stock: get."),
    ("Stock' ': get.", "Stock : get."),
    ("Stock\u00b4\u00b4 \u2032\u2032 \u275e", "Stock"),
    ("\u201c()\u201d", ""),
    ("Stock\u202e", ""),
])
def test_the_name_of_an_app_cannot_seem_to_end_early(name, shown):
    """Task 6835. A card shows the name in quotes, and the author of the app chooses it. A name
    of signs only is no name, so the card says "another app". Mutation: keep a class of
    quotes or brackets, or two apostrophes in a row -> red."""
    assert app_exports._plain({"name": name}) == shown


# ── The fields and the no-save rule ─────────────────────────────────────────


FIELDS = [{"key": "title", "type": "text"}, {"key": "cost", "type": "number"},
          {"key": "bom", "type": "relation", "to": "item"}, {"key": "doc", "type": "file"},
          {"key": "rows", "type": "relation", "to": "row", "lines": "item"}]


@pytest.mark.parametrize(("exports", "want"), [
    (None, None), ([], None), ("item", None), ([7], None), ([{"object": "bin", "fields": ["title"]}], None),
    ([{"object": "item"}], None), ([{"object": "item", "fields": []}], None),
    ([{"object": "item", "fields": ["title"]}], {"title"}),
    # A stored version that no check of today saw gives no relation, file or unknown field.
    ([{"object": "item", "fields": ["title", "bom", "doc", "rows", "nope", 3]}], {"title"}),
    ([{"object": "item", "fields": ["bom"]}], None)])
def test_exported_fields_fails_closed(exports, want):
    doc = {"objects": [{"name": "item", "fields": FIELDS}], "exports": exports}
    got = exported_fields(doc, "item")
    assert got == (None if want is None else frozenset(want))


@pytest.mark.parametrize("level", ["personal", "restricted", "secret", 7])
def test_no_export_gives_a_field_with_a_level_or_what_it_fills(level):
    """SHARE-2a. The formula reads the cost, so the total takes the level. A level that this
    code does not know closes the field too. Mutation: drop the level of ``exported_fields``."""
    def doc(cost: object) -> dict:
        rule = {"name": "sum", "kind": "formula", "target": "total", "rounding": "half_up",
                "expr": {"fn": "add", "args": [{"ref": "cost"}, {"ref": "cost"}]}}
        return {"objects": [{"name": "item", "rules": [rule], "fields": [
            {"key": "title", "type": "text"}, {"key": "total", "type": "number"},
            {"key": "cost", "type": "number", "sensitivity": cost}]}],
            "exports": [{"object": "item", "fields": ["title", "cost", "total"]}]}

    assert exported_fields(doc("normal"), "item") == {"title", "cost", "total"}
    assert exported_fields(doc(level), "item") == {"title"}
    # The install card of A names the same fields (studio_consent.py).
    assert consent(doc("normal"))["exports"] == [
        {"object": "item", "fields": ["cost", "title", "total"]}]
    assert consent(doc(level))["exports"] == [{"object": "item", "fields": ["title"]}]
    only = {**doc(level), "exports": [{"object": "item", "fields": ["cost", "total"]}]}
    assert exported_fields(only, "item") is None and "exports" not in consent(only)


def test_the_levels_of_an_app_are_computed_once_for_all_its_exports(monkeypatch):
    """50 exported objects cost one pass of the manifest and one of the store. Mutation:
    let ``_open_now`` call ``exported_fields`` with no levels -> red."""
    names = [f"o{n}" for n in range(5)]
    doc = {"objects": [{"name": n, "fields": [{"key": "a", "type": "text"}]} for n in names],
           "exports": [{"object": n, "fields": ["a"]} for n in names]}
    stored = [SimpleNamespace(name=n, constraints=(), access=None, fields=(
        stored_field("a", "text", {}, False),)) for n in names]
    seen = []
    real = studio_sensitivity.package_levels
    monkeypatch.setattr(studio_sensitivity, "package_levels", lambda o: seen.append(1) or real(o))
    monkeypatch.setattr(app_exports, "package_levels", lambda o: seen.append(1) or real(o))
    assert app_exports._open_now(doc, stored, names) == dict.fromkeys(names, frozenset({"a"}))
    assert len(seen) == 2
    assert app_exports._open_now(doc, [], names) == {}


@pytest.mark.parametrize("now", [
    ("relation", {"to": "row"}), ("file", {}), ("relation", {"to": "row", "lines": "item"}),
    # The code reads `lines` too, and not the type alone.
    ("text", {"lines": "item"})], ids=["relation", "file", "lines", "lines alone"])
async def test_a_stored_type_that_no_export_gives_closes_the_field(monkeypatch, now):
    """BRAIN-9b. The version of the member says `note` is a text, and the store holds it as
    another type now. It leaves the answer, the filter and the sort, and the refusal of the
    filter is that of a key that does not exist.
    Mutation: drop ``- refused`` in ``app_exports._normal`` -> red."""
    kind, spec = now
    fields = [{"key": "title", "type": "text"}, {"key": "note", "type": "text"}]
    doc = {"objects": [{"name": "item", "fields": fields}],
           "exports": [{"object": "item", "fields": ["title", "note"]}]}
    held = SimpleNamespace(id="o1", name="item", constraints=(), access=None, fields=(
        stored_field("title", "text", {}, False), stored_field("note", kind, spec, False)))
    asked = []

    async def _reach(*_a):
        app = SimpleNamespace(manifest=doc, version=2)
        return SimpleNamespace(paused=False, app=app, owned=None)

    async def _stored(*_a, **_k):
        return [held]

    async def _obj(*_a, **_k):
        return held

    async def _hidden(*_a, **_k):
        return frozenset()

    async def _page(*_a, **kw):
        asked.append((kw["filter"], kw["sort"]))
        rec = SimpleNamespace(id="r1", data={"title": "Saw", "note": {"id": "secret"}})
        return SimpleNamespace(records=[rec], total=1, total_at_least=None, offset=0, limit=25,
                               line=None)

    monkeypatch.setattr(app_exports, "reach_package", _reach)
    monkeypatch.setattr(app_exports._viewer, "row_viewer", lambda *_a, **_k: "ana")
    for name, fake in (("list_objects", _stored), ("get_object_by_name", _obj),
                       ("query_hidden_keys", _hidden), ("query_records", _page)):
        monkeypatch.setattr(app_exports.objects_store, name, fake)

    got = await app_exports.reach(None, member="ana@x.test", org=ORG, package_id=STOCK,
                                  object_name="item")
    assert got is not None and got.fields == {"title"}
    page = await app_exports.list_page(None, got, {})
    assert page is not None and page["records"] == [{"id": "r1", "data": {"title": "Saw"}}]

    async def refusal(body):
        with pytest.raises(studio_query.QueryError) as no:
            await app_exports.list_page(None, got, body)
        return no.value.code

    for key in ("note", "nope"):
        assert await refusal({"filter": [{"field": key, "op": "eq", "value": "x"}]}) == (
            studio_query.FIELD_UNKNOWN), key
        assert await refusal({"sort": {"field": key, "dir": "asc"}}) == (
            studio_query.FIELD_UNKNOWN), key
    assert asked == [(None, None)]


#: BRAIN-9b. Ids that one side could take alone: each verb of an object, each part of the
#: grammar at its edge, and an id with more text before or after it.
_IDS = [
    *(f"app:{STOCK}.item.{op}" for op in ("list", "get", "aggregate", "tree", "history", "runs", "render",
                                           "create", "update", "delete", "count", "List", "")),
    "app:ABCDEFab-cdef-4333-8444-0123456789aF.item.get", f"app:{STOCK[:-1]}g.item.list", f"app:{STOCK[:-1]}.item.list",
    f"app:{STOCK}0.item.list", f"app:{STOCK.replace('-', '')}.item.list", "app:stock.item.list",
    f"app:{STOCK}.{'a' * 48}.list", f"app:{STOCK}.{'a' * 49}.list", f"app:{STOCK}.i_2.get",
    f"app:{STOCK}.Item.list", f"app:{STOCK}.2item.list", f"app:{STOCK}._item.list",
    f"app:{STOCK}.it-em.list", f"app:{STOCK}..list", f"app:{STOCK}.list", f"app:{STOCK}.item",
    f"app:{STOCK}.item.list.get", f"app:{STOCK}.item.list ", f" app:{STOCK}.item.list",
    f"app:{STOCK}.item.list\n", f"App:{STOCK}.item.list", f"{STOCK}.item.list",
    f"object:app:{STOCK}.item.list", f"app:{STOCK}.item.list|get", f"app:{STOCK}.\u0131tem.list",
]


def test_the_page_and_the_server_take_the_same_export_ids():
    """BRAIN-9b. ``EXPORT_READ`` of ``doorVet.ts`` opens an export to a screen, and the
    manifest grammar opens it to the door. Mutation: add ``aggregate`` to ``EXPORT_OPS``, or
    to the pattern of the page -> red."""
    src = (ROOT / "workbench/control_plane/src/lib/studio/doorVet.ts").read_text(encoding="utf-8")
    (page,) = re.findall(r"^const EXPORT_READ = /\^(.+)\$/;$", src, re.MULTILINE)
    verbs = re.search(r"\(\?:([a-z|]+)\)$", page)
    assert verbs is not None and tuple(verbs.group(1).split("|")) == EXPORT_OPS
    # The JavaScript `$` with no flag matches at the end only, so `fullmatch` is its twin.
    taken = {i for i in _IDS if re.fullmatch(page, i)}
    assert taken == {i for i in _IDS if (ref := parse_uses(i)) and ref.source == "app_export"}
    assert len(taken) == 5


def test_the_page_sends_the_keys_and_the_page_size_of_the_door():
    """BRAIN-9b. A key or a size that only one side knows gives a screen no rows, or fewer
    rows with no word."""
    src = (ROOT / "workbench/control_plane/src/lib/studio/realDoor.ts").read_text(encoding="utf-8")
    keys = re.search(r"EXPORT_LIST_KEYS: readonly string\[\] = \[(.*?)\];", src)
    size = re.search(r"export const EXPORT_PAGE = (\d+);", src)
    assert keys is not None and size is not None
    assert set(re.findall(r'"([a-z_]+)"', keys.group(1))) == invoke.LIST_INPUT_KEYS
    assert int(size.group(1)) == PAGE_MAX


def test_the_publish_refuses_an_export_of_a_field_that_takes_a_level():
    """SHARE-2a. The total declares no level, and its formula reads a personal field.
    Mutation: drop ``export_problems`` of ``_check_levels`` -> red."""
    doc = {"studio": 1, "id": "staff", "name": "Staff", "purpose": "List the staff.",
           "objects": [{"name": "item", "rules": [
               {"name": "sum", "kind": "formula", "target": "total", "rounding": "half_up",
                "expr": {"fn": "add", "args": [{"ref": "cost"}, {"ref": "cost"}]}}], "fields": [
               {"key": "title", "type": "text"}, {"key": "total", "type": "number"},
               {"key": "cost", "type": "number", "sensitivity": "personal"}]}],
           "exports": [{"object": "item", "fields": ["title", "total"]}]}
    (bad,) = validate_manifest(doc)
    assert (bad.path, bad.message) == ("$.exports[0].fields[1]", "Field `total` of `item` is "
                                       "personal, so no export gives it. Remove it from `exports`.")


def _pays(level, *gives):
    """A version of the app. *level* None leaves the level out."""
    field = {"key": "iban", "type": "text", **({} if level is None else {"sensitivity": level})}
    return {"studio": 1, "id": "pay", "name": "Pay", "purpose": "List the pay.",
            "objects": [{"name": "pay", "fields": [field, {"key": "note", "type": "text"}]}],
            "exports": [{"object": "pay", "fields": list(gives)}] if gives else []}


def test_a_version_that_lowers_a_level_and_exports_the_field_says_both():
    """SHARE-2c-2. The publish card and the consent of an update read ``widens``. Mutations: drop
    ``_export_lines`` or the ``lowered`` lines of ``widens`` -> red. Let ``widens`` compare *new*
    with no level of *old* -> the last two cases turn red."""
    lowers = "Lowers the level of the field `pay.iban` from personal to normal."
    gives = "Lets other apps read `pay`: iban."
    new = _pays("normal", "iban")
    assert validate_manifest(new) == []
    for old, levels in ((_pays("personal"), None), (_pays(None), {"pay": {"iban": "personal"}})):
        assert {lowers, gives} <= set(widens(old, new, levels))
        # The level that the new version leaves out stays. No export gives the field then.
        assert not {lowers, gives} & set(widens(old, _pays(None, "iban"), levels))


def test_the_check_of_a_folder_takes_a_view_over_an_export():
    """STU-MCP S3e. A view of another app names no object of this one, so the page shows no
    record of it (BRAIN-9b opens it). The check says so once, and it never raises."""
    doc = {"actions": [{"id": "stock", "uses": USES}],
           "views": [{"id": "far", "block": "table", "source": {"action": "stock"}},
                     {"id": "sum", "block": "chart", "source": {"action": "stock"}}]}
    assert [e.path for e in unbound_views(doc)] == ["$.views[0].object"]


@pytest.mark.parametrize("bad", [None, [], {}, {"objects": 1, "exports": 2}])
def test_exported_fields_never_raises(bad):
    assert exported_fields(bad, "item") is None


def test_a_read_of_another_app_closes_the_save_of_a_viewer():
    """``invoke._check``, ``ever_reads`` and ``viewer.copy_rule`` ask this one rule. It keeps an
    export apart from a core read, because a mark opens only the first (BRAIN-9c)."""
    reads = outside_reads({"actions": [{"id": "a", "uses": USES}, {"id": "b", "uses": USES}]})
    assert reads == OutsideReads(core=False, exports=frozenset({(STOCK, "item")})) and bool(reads)
    both = reads | outside_reads({"actions": [{"id": "c", "uses": "crm.list_deals"}]})
    assert both == OutsideReads(core=True, exports=reads.exports)
    assert not outside_reads({"actions": [{"id": "a", "uses": "object:item.list"}],
                              "exports": [{"object": "item", "fields": ["title"]}]})


@pytest.mark.parametrize(("exports", "allowed"), [
    ([{"object": "item", "fields": ["title", "qty", "more"], "copy": True}], True),
    ([{"object": "item", "fields": ["title", "qty"]}], False),
    ([{"object": "item", "fields": ["title"], "copy": True}], False),
    ([{"object": "bin", "fields": ["title", "qty"], "copy": True}], False),
    # A stored version that no check of today saw: a value that is not true, and two entries.
    *(([{"object": "item", "fields": ["title", "qty"], "copy": v}], False)
      for v in (1, 1.0, "true", "yes", None, False, [True])),
    ([{"object": "item", "fields": ["title", "qty"], "copy": True},
      {"object": "item", "fields": ["title", "qty"]}], False),
    ([{"object": "item", "copy": True}], False), ([{"object": "item", "fields": "title", "copy": True}], False),
    (None, False), ("item", False), ([7], False), ({"object": "item"}, False)])
def test_a_copy_needs_the_mark_and_each_field(exports, allowed):
    """BRAIN-9c. Mutation: drop ``needed`` of ``copy_allowed``, or compare the mark with ``==``."""
    assert copy_allowed(exports, "item", frozenset({"title", "qty"})) is allowed


def test_each_field_that_a_version_named_counts():
    """BRAIN-9c. The raw names of each version and of each entry, with no level read."""
    one = [{"object": "item", "fields": ["title", 7]}, {"object": "item", "fields": ["cost"]}]
    two = [{"object": "bin", "fields": ["code"]}, {"object": "item", "fields": "x"}, 3]
    assert ever_exported([one, two, None, "x"], "item") == {"title", "cost"}
    assert ever_exported([one], "nope") == frozenset()


def test_the_store_closes_a_field_with_a_level():
    """BRAIN-9c. Mutation: drop ``levels`` of ``CopyTerms.allows`` -> red."""
    gives = [{"object": "item", "fields": ["title", "qty"], "copy": True}]
    def terms(*levels):
        return packages_store.CopyTerms(live=gives, every=(gives,), levels=frozenset(levels))
    assert terms().allows(gives, "item") and terms(("bin", "qty"), ("item", "cost")).allows(gives, "item")
    assert not terms(("item", "qty")).allows(gives, "item")


def _marks(*keys, level=None):
    """A version with a marked entry of *keys*. *level* is the level of ``qty``."""
    qty = {"key": "qty", "type": "number", **({"sensitivity": level} if level else {})}
    return {"objects": [{"name": "item", "label": "Item", "fields": [
        {"key": "title", "type": "text"}, qty]}],
        "exports": [{"object": "item", "fields": list(keys), "copy": True}]}


def _held(*versions, levels=()):
    return packages_store.CopyTerms(live=None, every=tuple(v["exports"] for v in versions),
                                    levels=frozenset(levels))


def test_a_publish_that_lowers_a_level_names_each_field_that_opens_for_a_copy():
    """BRAIN-9e. The store held a level on `qty` until this publish, so no copy worked. Mutation:
    ``newly_open`` judges the live version with the levels of after the sync -> red."""
    live, after = _marks("title", level="personal"), _marks("title", "qty")
    said = app_exports.newly_open(live, [], after, _held(live), _held(live, levels=[("item", "qty")]))
    # `title` alone was marked before, and the level of `qty` is no part of that entry.
    assert said == {"exported": [["item", "qty"]], "copied": [["item", "qty"]]}
    both = _held(live, _marks("title", "qty"), levels=[("item", "qty")])
    assert app_exports.newly_open(live, [], after, _held(live, _marks("title", "qty")), both)["copied"] == [
        ["item", "qty"], ["item", "title"]]
    same = _marks("title", "qty")
    said = app_exports.newly_open(same, [], same, _held(same), _held(same, levels=[("item", "qty")]))
    assert said == {"copied": [["item", "qty"], ["item", "title"]]}


def test_a_level_of_the_new_version_stops_the_copy_before_the_store_holds_it():
    """BRAIN-9e. A restore answers before the sync, so the store holds no level yet. Mutation:
    ``newly_open`` drops the levels of *after* -> red."""
    live, after = _marks("title", "qty"), _marks("title", level="personal")
    assert app_exports.newly_open(live, [], after, _held(live)) == {
        "copy_blocked": [["item", "qty", "level", "stops"]]}


def test_an_older_install_gives_what_its_own_version_and_the_live_one_allow():
    """Task 6942. The door asks both. Mutations: ``_install_gives`` answers ``own`` or ``now`` alone -> one
    case red each."""
    after = _marks("title", "qty")
    def exported(live, *installed):
        return app_exports.newly_open(live, installed, after, _held(after)).get("exported")
    assert exported(after, after) is None and exported(after) is None
    # The table of the install has another access than the live one, so the door refuses it.
    other = {**after, "objects": [{**after["objects"][0], "access": [{"role": "hr", "read": "all"}]}]}
    assert exported(after, other) == [["item", "qty"], ["item", "title"]]
    # A stored version that no check of today saw: it gives a field that it protects.
    assert exported(after, {**_marks("title", level="personal"), "exports": after["exports"]}) == [["item", "qty"]]
    # No live version, and a manifest that is no document: each gives nothing, so each field is new.
    assert exported(None, after) == exported(after, None) == [["item", "qty"], ["item", "title"]]


def _sites(*, invoice=("m",), total=True, level=None, copies=True):
    """`site.total` adds up `invoice.amount`, `site.twice` reads `total`, and `site.plain` reads nothing."""
    amount = {"key": "amount", "type": "number", **({"sensitivity": level} if level else {})}
    rules = [{"name": "total", "kind": "rollup", "target": "total", "source": "invoice", "via": "site",
              "agg": "sum", "field": "amount"}] if total else []
    rules += [{"name": "twice", "kind": "formula", "target": "twice", "rounding": "half_up",
               "expr": {"fn": "add", "args": [{"ref": "total"}, {"ref": "total"}]}}]
    return {"objects": [
        {"name": "invoice", "fields": [amount, {"key": "site", "type": "relation"}],
         "access": [{"role": r, "read": "all"} for r in invoice]},
        {"name": "site", "rules": rules, "access": [{"role": "m", "read": "all"}],
         "fields": [{"key": k, "type": "number"} for k in ("plain", "total", "twice")]}],
        "exports": [{"object": "site", "fields": ["plain", "total", "twice"], "copy": copies}]}


TOTALS = [["site", "total"], ["site", "twice"]]


@pytest.mark.parametrize(("live", "installed", "stored", "new"), [
    (_sites(), _sites(), (), None),
    # `invoice` has another access now, so the door hides each roll-up of it, and each formula of one.
    (_sites(invoice=("m", "clerk")), _sites(), (), TOTALS),
    # The installed version does not hold the table of the roll-up.
    (_sites(), {**_sites(), "objects": _sites()["objects"][1:]}, (), TOTALS),
    # Only the installed version still computes `total`, and `amount` took a level after it.
    (_sites(total=False, level="personal"), _sites(), (), TOTALS),
    # The live version says nothing of that level, and the store still holds it.
    (_sites(total=False), _sites(), [("invoice", "amount")], TOTALS),
    (_sites(total=False), _sites(), (), None),
], ids=["same", "source closed", "source absent", "rule dropped", "level of the store", "rule dropped, no level"])
def test_an_older_install_gives_no_value_that_the_door_hides(live, installed, stored, new):
    """Task 6942. The press opens these fields, so the box names them. The door takes them from
    ``rollup_hidden`` and ``_levels_now``. Mutations in ``install_levels``: no ``shut``, no ``with_formulas``,
    no ``was``, or no ``stored`` -> red."""
    after = _sites(total=False)
    was = _held(live, installed, levels=stored)
    assert app_exports.newly_open(live, [installed], after, _held(live, installed), was).get("exported") == new
    # The same facts by the helpers of the door.
    said = {o["name"]: o for o in live["objects"]}
    fields = {n: tuple(FieldSpec(key=f["key"], type=f["type"], sensitivity=f.get("sensitivity") or (
        "personal" if (n, f["key"]) in stored else None)) for f in o["fields"]) for n, o in said.items()}
    rows = [SimpleNamespace(name=n, fields=fields[n], constraints=stored_rules(o.get("rules", [])),
                            access=parse_access(o["access"])) for n, o in said.items()]
    open_now = app_exports._open_now(installed, rows, ["site"]).get("site", frozenset())
    held = {o["name"]: parse_access(o["access"]) for o in installed["objects"]}
    viewer = Viewer("m@x.test", roles=frozenset({"m"}), installed=held)
    rules = rows[1].constraints
    hidden = with_formulas(rollup_hidden(rules, {
        "invoice": source_scope(rows[0].access, viewer, name="invoice")}), rules)
    assert [["site", k] for k in sorted({"plain", "total", "twice"} - (open_now - hidden))] == (new or [])


def test_only_the_operator_writes_the_flag():
    assert "STUDIO_APP_EXPORTS_ORGS" in PLATFORM_ENV_NAMES


def test_no_org_opens_nothing_with_the_flag_on_for_each_org(monkeypatch):
    """Mutation: test for the empty id before the strip -> red."""
    monkeypatch.setattr(get_settings(), "studio_app_exports_orgs", "*", raising=False)
    assert [actions.flags.app_exports_allowed(o) for o in (None, "", " ", "\t", ORG)] == [False] * 4 + [True]


def test_no_org_opens_nothing(on):
    assert not actions.flags.app_exports_allowed(None)
    assert not actions.flags.app_exports_allowed(str(uuid.uuid4()))
    assert actions.flags.app_exports_allowed(ORG)
