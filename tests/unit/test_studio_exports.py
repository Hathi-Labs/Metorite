"""STU BRAIN-9a (task 6542): a Studio app reads what another Studio app exports.

Spec: ``project-docs/specs/ai_studio_rows/BRAIN-9.md``. The real reads are in
``test_studio_exports_r8.py``. The grammar and the manifest rules are in
``test_studio_manifest.py``, and the consent is in ``test_studio_consent.py``.
"""
from __future__ import annotations

import re
import uuid
from pathlib import Path
from types import SimpleNamespace

import pytest
from acb_common import get_settings, studio_sensitivity
from acb_common.db import bind_tenant, release_tenant
from acb_common.env_guard import PLATFORM_ENV_NAMES
from acb_common.no_person import no_person_scope
from acb_common.studio_consent import consent, widens
from acb_common.studio_fields import stored_field
from acb_common.studio_folder import unbound_views
from acb_common.studio_manifest import exported_fields, parse_uses, reads_core, validate_manifest
from acb_skills import studio_tools as st
from gateway.routes.studio import actions, invoke, skills
from gateway.studio import app_exports, app_index, package_search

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
        return SimpleNamespace(ok=True)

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
    """``invoke._check`` and ``ever_reads_core`` ask this one rule."""
    assert reads_core({"actions": [{"id": "a", "uses": USES}]}) is True
    assert reads_core({"actions": [{"id": "a", "uses": "object:item.list"}],
                       "exports": [{"object": "item", "fields": ["title"]}]}) is False


def test_only_the_operator_writes_the_flag():
    assert "STUDIO_APP_EXPORTS_ORGS" in PLATFORM_ENV_NAMES


def test_no_org_opens_nothing(on):
    assert not actions.flags.app_exports_allowed(None)
    assert not actions.flags.app_exports_allowed(str(uuid.uuid4()))
    assert actions.flags.app_exports_allowed(ORG)
