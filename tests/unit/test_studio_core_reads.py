"""STU BRAIN-8a (task 6541): the CRM and Projects reads of a Studio app.

Spec: ``project-docs/specs/ai_studio_rows/BRAIN-8a.md``. Code:
``acb_common/app_manifests`` (``studio_op``, ``STUDIO_APPS``), and
``gateway/routes/studio/{actions,invoke,door_op}.py``. The real calls are in
``test_studio_core_reads_r8.py``.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from acb_common import app_manifests as m
from acb_common import get_settings
from acb_common.app_manifests import base
from acb_common.env_guard import PLATFORM_ENV_NAMES
from acb_common.studio_manifest import OutsideReads, outside_reads, parse_uses
from acb_skills import studio_tools as st
from gateway.routes.agent_apps import args_schema
from gateway.routes.crm.core import ContactModel, DealModel, LeadModel, OrganizationModel
from gateway.routes.crm.core import ListResponse as CrmListResponse
from gateway.routes.projects.core import TaskModel
from gateway.routes.projects.tasks import TaskListResponse
from gateway.routes.studio import actions, door_op, invoke, skills

ROOT = Path(__file__).resolve().parents[2]
ORG = "00000000-0000-4000-8000-00000000008a"

#: The exact list, by hand. A row that sets or drops ``studio_op`` with no
#: edit here fails.
EXPECTED = {
    "crm.list_leads": "/crm/leads", "crm.get_lead": "/crm/leads/{record_id}",
    "crm.list_deals": "/crm/deals", "crm.get_deal": "/crm/deals/{record_id}",
    "crm.list_contacts": "/crm/contacts", "crm.get_contact": "/crm/contacts/{record_id}",
    "crm.list_organizations": "/crm/organizations",
    "crm.get_organization": "/crm/organizations/{record_id}",
    "projects.list_tasks": "/projects/tasks", "projects.get_task": "/projects/tasks/{task_id}",
}


@pytest.fixture
def on(monkeypatch):
    monkeypatch.setattr(get_settings(), "studio_core_reads_orgs", ORG, raising=False)


def _user(*, agent=None, org=ORG):
    return SimpleNamespace(agent=agent, organization_id=org)


def test_the_list_is_exactly_these_ten_reads():
    found = {f"{app.id}.{name}": op.route for app in m.STUDIO_APPS
             for name, op in m.door_ops(app).items()}
    assert {k: r.path for k, r in found.items()} == EXPECTED
    assert all((r.method, r.cls) == ("GET", "A") for r in found.values())


@pytest.mark.parametrize(("method", "cls"), [("POST", "A"), ("GET", "C"), ("POST", "B")])
def test_a_row_that_is_not_a_class_a_get_cannot_join(method, cls):
    with pytest.raises(ValueError, match="GET row of class A only"):
        base.Route(method, "/crm/x", "tool", cls, off_door="why",
                   studio_op="x", studio_title="X")


def test_a_row_needs_a_name_and_a_title_and_no_door_op():
    with pytest.raises(ValueError, match="a title"):
        base.Route("GET", "/crm/x", "tool", "A", off_door="why", studio_op="x")
    with pytest.raises(ValueError, match="a title"):
        base.Route("GET", "/crm/x", "tool", "A", off_door="why", studio_title="X")
    with pytest.raises(ValueError, match="serves Studio already"):
        base.Route("GET", "/crm/x", "tool", "A", op="y", title="Y",
                   studio_op="x", studio_title="X")


def test_the_door_of_outside_agents_does_not_change():
    assert [app.id for app in m.APPS] == ["knowledge"]
    assert m.app_scopes() == ("knowledge:read", "knowledge:write")
    for name in EXPECTED:
        app_id, op = name.split(".")
        assert m.door_op(app_id, op) is None
    paths = {path for _method, path in m.door_routes()}
    assert not paths & set(EXPECTED.values())


def test_the_catalog_holds_the_reads_only_for_a_listed_org(on):
    before = {r["id"] for r in actions._manifest_rows()}
    assert before == {r["id"] for r in actions._manifest_rows("another-org")}
    after = {r["id"]: r for r in actions._manifest_rows(ORG)}
    assert set(after) - before == set(EXPECTED)
    assert after["crm.get_deal"]["class"] == "A"
    assert list(after["crm.get_deal"]["input_schema"]["properties"]) == ["record_id"]
    assert "page_size" in after["projects.list_tasks"]["input_schema"]["properties"]


def test_the_schema_of_the_mcp_door_never_reads_a_core_read():
    assert args_schema("crm", "get_deal")["properties"] == {}


@pytest.mark.parametrize("name", sorted(EXPECTED))
def test_the_door_finds_the_read_only_with_the_flag_on(name, monkeypatch):
    ref = parse_uses(name)
    monkeypatch.setattr(get_settings(), "studio_core_reads_orgs", "", raising=False)
    assert invoke._door_op_of(ref, _user()) == (invoke.NOT_IN_CATALOG, None)
    monkeypatch.setattr(get_settings(), "studio_core_reads_orgs", ORG, raising=False)
    refusal, door = invoke._door_op_of(ref, _user())
    assert refusal is None and door.route.path == EXPECTED[name]
    assert invoke._door_op_of(ref, _user(org="another-org")) == (invoke.NOT_IN_CATALOG, None)
    assert invoke._door_op_of(ref, _user(agent=object())) == (invoke.OUTSIDE_AGENT, None)


def test_a_page_over_the_cap_goes_down_before_the_call():
    """A cut after the call would make page 2 skip rows."""
    door = m.studio_read_op("crm", "list_deals")
    call, lowered = door_op.call_of(door, json.dumps({"page": 2, "page_size": 200}).encode())
    assert dict(call.query) == {"page": "2", "page_size": "50"} and lowered
    call, lowered = door_op.call_of(door, b'{"page_size": 20}')
    assert dict(call.query) == {"page_size": "20"} and not lowered


def test_an_id_never_leaves_its_place_in_the_path():
    door = m.studio_read_op("crm", "get_deal")
    with pytest.raises(door_op.BadArgs):
        door_op.call_of(door, b'{"record_id": "../leads"}')


async def test_the_list_hides_a_read_from_a_member_with_no_feature(on, monkeypatch):
    async def _base(**_k):
        rows = actions.CatalogRows(actions._manifest_rows(ORG))
        rows.stale, rows.servers = False, []
        return rows

    async def _mine(_email, known, app=None):
        assert "crm.get_deal" in known  # the class of a declared read stays known
        return []

    monkeypatch.setattr(actions, "catalog_rows", _base)
    monkeypatch.setattr(actions, "package_rows", _mine)
    monkeypatch.setattr(actions.flags, "studio_allowed", lambda _o: True)
    user = SimpleNamespace(email="ana@x.test", organization_id=ORG, agent=None,
                           has_permission=lambda p: p == "feature:projects")
    got = {r["id"] for r in (await actions.list_actions(
        app=None, names=None, modules=False, user=user))["actions"]}
    assert "projects.get_task" in got and "knowledge.get_page" in got
    assert not [i for i in got if i.startswith("crm.")]


def test_the_install_card_says_what_the_app_reads():
    assert set(st._CORE_READ_WORDS) == set(EXPECTED)
    case = json.loads((ROOT / "tests/fixtures/install_words_cases.json")
                      .read_text(encoding="utf-8"))["core_reads"]
    rows = {k: lines for k, _label, lines in st._plain_rows(case["consent"])}
    assert (rows["reads"], rows["sends"]) == (case["reads"], case["sends"])


def test_no_org_opens_nothing():
    assert not actions.flags.core_reads_allowed(None)


# ── An app that reads the core saves nothing for a viewer (task 6541) ───────


def _manifest(*uses: str) -> dict:
    return {"actions": [{"id": f"a{n}", "uses": u} for n, u in enumerate(uses)]}


@pytest.mark.parametrize(("uses", "core"), [
    (("object:claim.create", "crm.get_deal"), True), (("projects.list_tasks",), True),
    (("object:claim.create", "knowledge.get_page"), False), (("crm.nope",), False), ((), False)])
def test_outside_reads_names_each_app_with_a_core_read(uses, core):
    assert outside_reads(_manifest(*uses)) == OutsideReads(core=core)


@pytest.mark.parametrize("bad", [None, [], {"actions": None}, {"actions": ["x", {"uses": 3}]}])
def test_outside_reads_never_raises(bad):
    assert outside_reads(bad) == OutsideReads()


@pytest.mark.parametrize("verb", ["create", "update", "delete"])
@pytest.mark.parametrize(("other", "viewer", "ever", "refusal"), [
    ("crm.get_deal", True, False, invoke.READ_ONLY),
    ("projects.get_task", True, False, invoke.READ_ONLY),
    ("knowledge.get_page", True, False, None), ("crm.get_deal", False, True, None),
    # BRAIN-8b: another version of the app declares a core read.
    ("knowledge.get_page", True, True, invoke.READ_ONLY)])
async def test_a_viewer_never_saves_in_an_app_that_reads_the_core(
        monkeypatch, verb, other, viewer, ever, refusal):
    """``refusal_for`` opens the write here, as SHARE-1a does for a role. The
    rule still stops the viewer. The owner of the app keeps the write."""
    package = SimpleNamespace(id="p", version=1, paused_at=None,
                              manifest=_manifest(f"object:claim.{verb}", other))

    async def _owned(*_a):
        return None if viewer else package

    async def _installed(*_a, **_k):
        return package

    async def _live(_db, one):
        return one

    async def _met(*_a, **_k):
        return None

    async def _ever(_db, pid):
        assert pid == "p"
        return OutsideReads(core=ever)

    monkeypatch.setattr(invoke._viewer, "ever_reads", _ever)
    monkeypatch.setattr(invoke.packages_store, "get_package", _owned)
    monkeypatch.setattr(invoke, "live_package", _live)
    monkeypatch.setattr(invoke, "package_host_allowed", lambda _o: True)
    monkeypatch.setattr(invoke._viewer, "installed_app", _installed)
    monkeypatch.setattr(invoke, "_needs_connection", _met)
    monkeypatch.setattr(invoke, "refusal_for", lambda *_a, **_k: None)
    out = invoke._Outcome("a0")
    await invoke._check(None, "ana@x.test", "p", "a0", out, True, False, org=ORG)
    assert (out.viewer, out.refusal) == (viewer, refusal)


# ── A page by number, the skill catalog, the chat tool and the env guard ────


@pytest.mark.parametrize("value", [100.0, "100.0", " 100", "+100", "1_00", True, [100]])
def test_an_odd_spelling_of_the_page_size_is_refused(value):
    door = m.studio_read_op("projects", "list_tasks")
    with pytest.raises(door_op.BadArgs) as bad:
        door_op.call_of(door, json.dumps({"page_size": value}).encode())
    assert bad.value.field == "page_size"


@pytest.mark.parametrize("name", sorted(EXPECTED))
def test_the_door_knows_which_read_pages_by_number(name):
    app_id, op = name.split(".")
    keys = args_schema(app_id, op, studio=True)["properties"]
    assert door_op.by_number(m.studio_read_op(app_id, op)) is ("page_size" in keys)


def test_a_read_of_knowledge_keeps_its_own_limit():
    door = m.door_op("knowledge", "list_pages")
    assert not door_op.by_number(door)
    assert door_op._limited(door, {"limit": 200, "page_size": 20}) == (
        {"limit": door_op.MAX_ROWS, "page_size": 20}, True)


def _reply(model, rows: int, chars: int):
    """The answer of the REAL list model of the app. It holds no page size."""
    body = model(rows=[{"id": str(n), "text": "x" * chars} for n in range(rows)], total=rows)
    return httpx.Response(200, json=body.model_dump(mode="json"))


@pytest.mark.parametrize("model", [TaskListResponse, CrmListResponse])
def test_a_page_that_the_byte_cap_cuts_names_the_size_that_fits(model):
    cut = door_op._answer_of(_reply(model, 50, 9000), size=50)
    assert cut.truncated and cut.page_size_fits == len(cut.result["rows"]) == 25
    again = door_op._answer_of(_reply(model, 25, 9000), size=25)
    assert not again.truncated and again.page_size_fits is None
    assert door_op._answer_of(_reply(model, 50, 9000)).page_size_fits is None
    # One row over the cap: no smaller page exists, so the door names none.
    one = door_op._answer_of(_reply(model, 1, 300_000), size=1)
    assert one.truncated and one.result["rows"] == [] and one.page_size_fits is None


def test_the_size_of_a_page_comes_from_the_call_or_is_50():
    door = m.studio_read_op("projects", "list_tasks")
    for body, size in ((b"", 50), (b'{"page_size": 20}', 20), (b'{"page_size": 200}', 50)):
        assert door_op.size_of(door, door_op.call_of(door, body)[0]) == size
    one = m.studio_read_op("projects", "get_task")
    assert door_op.size_of(one, door_op.call_of(one, json.dumps({"task_id": ORG}).encode())[0]) is None


async def test_a_skill_cannot_name_a_core_read(on, monkeypatch):
    async def _rows(**_k):
        return [*actions._manifest_rows(ORG)]

    monkeypatch.setattr(actions, "catalog_rows", _rows)
    monkeypatch.setattr(actions, "member_check", lambda _u: None)
    found = set(await skills._catalog_ids(_user()))
    assert "knowledge.get_page" in found and not found & set(EXPECTED)


async def test_mira_runs_a_core_read_through_the_door(monkeypatch):
    sent = []

    async def _get(_path):
        return SimpleNamespace(ok=True, data={})

    async def _send(method, path, body, **_k):
        sent.append((method, path.rsplit("/", 1)[-1], body))
        return SimpleNamespace(ok=True, status=200, data={
            "result": {"rows": [{"name": "Oven"}]}, "truncated": True, "page_size_fits": 25})

    monkeypatch.setattr(st, "_get", _get)
    monkeypatch.setattr(st, "_send", _send)
    monkeypatch.setattr(st, "_declared_actions", lambda _p: [{"id": "deals", "uses": "crm.list_deals"}])
    out = await st.studio_app_read(ORG, "deals", {"page": 1})
    assert sent == [("POST", "deals", {"page": 1})]
    assert out["ok"] is True and out["page_size_fits"] == 25
    assert out["result"]["rows"][0]["name"] == {"untrusted_text": "Oven"}


def test_only_the_operator_writes_the_flag():
    assert "STUDIO_CORE_READS_ORGS" in PLATFORM_ENV_NAMES


def test_the_page_holds_the_same_ten_reads():
    """BRAIN-8b: ``CORE_READS`` of ``doorVet.ts`` opens these reads to a screen."""
    src = (ROOT / "workbench/control_plane/src/lib/studio/doorVet.ts").read_text(encoding="utf-8")
    listed = re.search(r"CORE_READS: readonly string\[\] = \[(.*?)\];", src, re.DOTALL)
    assert listed is not None
    assert sorted(re.findall(r'"([^"]+)"', listed.group(1))) == sorted(EXPECTED)


# ── BRAIN-8b-2: the columns of a table view ──


#: The columns that the model of the answer does not name. ``attach_status_category``
#: writes the one here on each row of the task list.
_STAMPED = {"projects.list_tasks": {"status_category"}}
_MODELS = {"crm.list_leads": LeadModel, "crm.list_deals": DealModel, "crm.list_contacts": ContactModel,
           "crm.list_organizations": OrganizationModel, "projects.list_tasks": TaskModel}


def test_each_list_and_no_get_names_its_columns():
    assert set(m.STUDIO_LIST_COLUMNS) == {u for u in EXPECTED if ".list_" in u} == set(_MODELS)


@pytest.mark.parametrize("uses", sorted(_MODELS))
def test_each_column_is_in_the_answer_and_none_is_private(uses):
    """Mutation: add ``custom`` or ``company_id`` to a list."""
    keys = {key for key, _, _ in m.STUDIO_LIST_COLUMNS[uses]}
    assert keys - _STAMPED.get(uses, set()) <= set(_MODELS[uses].model_fields)
    assert not {k for k in keys if k == "id" or k.endswith("_id") or "custom" in k or k == "description"}


def test_the_page_holds_the_same_columns():
    """``CORE_COLUMNS`` of ``coreColumns.ts`` is the twin of ``STUDIO_LIST_COLUMNS``: the
    keys, the labels, the kinds and the order."""
    src = (ROOT / "workbench/control_plane/src/lib/studio/coreColumns.ts").read_text(encoding="utf-8")
    body = re.search(r"CORE_COLUMNS: [^=]+= \{\n(.*?)\n\};", src, re.DOTALL)
    assert body is not None
    page = {uses: tuple(re.findall(r'\["([^"]+)", "([^"]+)", "([^"]+)"\]', cols))
            for uses, cols in re.findall(r'"([a-z]+\.[a-z_]+)": \[\n(.*?)\n  \]', body.group(1), re.DOTALL)}
    assert page == dict(m.STUDIO_LIST_COLUMNS)


@pytest.mark.parametrize("columns", [
    (("name", "Deal", "text"), ("name", "Deal", "text")), (("name", "", "text"),),
    (("name", "Deal", "json"),), (("Name!", "Deal", "text"),)])
def test_a_bad_column_never_imports(columns):
    with pytest.raises(ValueError, match="Studio column"):
        base.Route("GET", "/x", "t", "A", studio_op="list_x", studio_title="X", studio_columns=columns)


def test_columns_need_a_studio_read():
    with pytest.raises(ValueError, match="studio_op"):
        base.Route("GET", "/x", "t", "A", studio_columns=(("name", "Deal", "text"),))
