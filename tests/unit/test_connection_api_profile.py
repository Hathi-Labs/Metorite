"""The profile of an API connection from its template (WS-SEM SEM-18b-1, task 6384).

Spec: ``project-docs/specs/semantic_model.md`` §10.15 (D-18b-1 to D-18b-7,
§10.15.4 "Done when") and ``datasets.md`` §6.1. Code:
``gateway/connections/profiler_api.py`` and the API branch of
``profiler.profile``.

Hermetic. The registry row, the session and the writer are fakes. The fake
writer runs the REAL ``shape_only`` checks of the writer (``_shape``), so a
body that the real writer refuses fails here too. Each test runs with the
egress seams replaced by fakes that record and fail, so a request out turns
the test red. The R8 half (the draft on a real table, the approve, then the
ref of ``list_bills``) is case 5 of ``test_data_fetch_r8.py``.

**Mutations (R7).** Each ran on 2026-12-21 and was restored.

* Call ``profiler.normalise_key`` on a key:
  ``test_the_keys_stay_verbatim_and_a_bad_key_stays_out`` goes red.
* Drop the flag check of ``profiler.profile``:
  ``test_with_the_flag_off_nothing_is_read_or_written`` goes red.
* Save each draft with ``untrusted_origin=False``:
  ``test_an_org_template_saves_an_untrusted_draft`` goes red.
* Send one request in ``profile_api``:
  ``test_no_request_leaves_the_box`` goes red.
* Drop the trust mark check of ``datasets/fetch.with_refs``:
  ``test_data_fetch.py::test_9_an_untrusted_model_gives_no_ref`` and case 5
  of ``test_data_fetch_r8.py`` go red.

SEM-18b-2 (task 6385), each ran on 2026-12-21 and was restored:

* Ignore ``again`` in ``profile_api``: both "Read it again" cases go red.
* Drop the version check of ``_builds_again``: the A to B to A case goes red.
* Count the names of a refused entity for each op: the count case goes red.
"""

from __future__ import annotations

import ast
import asyncio
import dataclasses
import socket
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import get_settings
from gateway.connections import api as api_templates
from gateway.connections import api_org_templates, profiler, profiler_api, semantic_model, store
from gateway.connections.api import connect
from gateway.connections.api.template import COLUMN_TYPES, Projection
from gateway.connections.api.zoho_books import ZOHO_BOOKS
from gateway.crm_sync.catalogue import shape_only
from gateway.datasets.fetch import columns_of

ORG = str(uuid.uuid4())
OTHER_ORG = str(uuid.uuid4())
CID = str(uuid.uuid4())
#: The id of an org template (API-8a). It is not a T1 id.
ORG_TEMPLATE = "acme_books"

_ROOT = Path(__file__).resolve().parents[2]
_MODULE = _ROOT / "apps/services/gateway/gateway/connections/profiler_api.py"


def _projected(template: Any) -> list[Any]:
    return [op for op in template.operations if op.cls == "A" and op.projection is not None]


def _with_projection(template: Any, name: str, projection: Projection) -> Any:
    """*template* with the projection of the op *name* replaced."""
    ops = tuple(dataclasses.replace(op, projection=projection) if op.name == name else op
                for op in template.operations)
    return dataclasses.replace(template, operations=ops)


# ── The egress guard: each request out records and fails ───────────────────


@pytest.fixture(autouse=True)
def no_egress(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Each seam that sends a request records the call and raises. So a
    request out of a profile shows in the list, and fails the run."""
    import httpx
    from gateway import outbound_guard
    from gateway.connections import api_egress, mcp_tools

    sent: list[str] = []

    def _refuse(name: str) -> Any:
        def _call(*_a: Any, **_k: Any) -> Any:
            sent.append(name)
            raise AssertionError(f"a request left the box: {name}")
        return _call

    def _refuse_async(name: str) -> Any:
        async def _call(*_a: Any, **_k: Any) -> Any:
            sent.append(name)
            raise AssertionError(f"a request left the box: {name}")
        return _call

    for mod, name in ((outbound_guard, "send"), (outbound_guard, "request_https"),
                      (api_egress, "fetch"), (api_egress, "ready"),
                      (api_egress, "test_read"), (api_egress, "client_token"),
                      (httpx.AsyncClient, "send")):
        monkeypatch.setattr(mod, name, _refuse_async(f"{getattr(mod, '__name__', mod)}.{name}"))
    monkeypatch.setattr(mcp_tools, "org_read_run", _refuse("mcp_tools.org_read_run"))
    monkeypatch.setattr(socket.socket, "connect", _refuse("socket.connect"))
    monkeypatch.setattr(socket, "create_connection", _refuse("socket.create_connection"))
    return sent


# ── The world of the entry ──────────────────────────────────────────────────


def _row(provider: str = ZOHO_BOOKS.provider, *, status: str = store.STATUS_CONNECTED,
         scope: str = store.SCOPE_ORG, meta: Any = None) -> SimpleNamespace:
    template = api_templates.template(provider[len("api:"):]) or ZOHO_BOOKS
    return SimpleNamespace(
        id=CID, organization_id=ORG, provider=provider, owning_app="integrations",
        scope_kind=scope, status=status,
        provider_meta={connect.META_OPS_HASH: connect.ops_hash(template)} if meta is None
        else meta)


@pytest.fixture
def aw(monkeypatch: pytest.MonkeyPatch, no_egress: list[str]) -> SimpleNamespace:
    """One org with one API connection: a fake session, a fake row read, the
    REAL T1 loader, a fake org template and a fake writer over ``w.rows``."""
    w = SimpleNamespace(row=_row(), rows=[], saved=[], sessions=[], loads=[], sent=no_egress,
                        org_template=None)
    monkeypatch.setattr(get_settings(), "connection_model_orgs", "*", raising=False)

    @asynccontextmanager
    async def _session(org: str | None = None):
        w.sessions.append(org)
        yield SimpleNamespace(org=org)

    import gateway.db

    monkeypatch.setattr(gateway.db, "tenant_session", _session)

    async def _get_by_id(db: Any, org: str, connection_id: str) -> Any:
        return w.row if org == ORG and connection_id == CID else None

    monkeypatch.setattr(store, "get_by_id", _get_by_id)

    real_load = api_org_templates.load

    async def _load(db: Any, org: str, name: object) -> Any:
        w.loads.append(name)
        if name == ORG_TEMPLATE:
            return w.org_template
        return await real_load(db, org, name)

    monkeypatch.setattr(api_org_templates, "load", _load)

    async def _read_shape(db: Any, connection_id: Any, shape_hash: Any) -> Any:
        rows = [r for r in w.rows if r.shape_hash == shape_hash]
        return max(rows, key=lambda r: r.version) if rows else None

    async def _save_draft(db: Any, connection_id: Any, body: Any, shape_hash: Any,
                          untrusted_origin: Any) -> int:
        if not semantic_model.connection_model_allowed(db.org):
            raise semantic_model.ModelRefused("off")
        semantic_model._shape(body)
        assert semantic_model.body_bytes(body) <= semantic_model.BODY_BYTES_MAX
        assert semantic_model._HASH.fullmatch(shape_hash)
        assert isinstance(untrusted_origin, bool)
        version = max((r.version for r in w.rows), default=0) + 1
        w.saved.append({"cid": connection_id, "body": body, "hash": shape_hash,
                        "untrusted": untrusted_origin, "version": version})
        w.rows.append(SimpleNamespace(version=version, state="draft", shape_hash=shape_hash,
                                      body=body))
        return version

    async def _read_model_row(db: Any, connection_id: Any, version: Any = None) -> Any:
        rows = [r for r in w.rows if version is None or r.version == version]
        return max(rows, key=lambda r: r.version) if rows else None

    monkeypatch.setattr(semantic_model, "read_shape", _read_shape)
    monkeypatch.setattr(semantic_model, "save_draft", _save_draft)
    monkeypatch.setattr(semantic_model, "read_model_row", _read_model_row)
    return w


def _profile(org: str = ORG, cid: str = CID, *, again: bool = False) -> profiler.Profile:
    return asyncio.run(profiler.profile(org, cid, again=again))


# ── Done when 1: the body of Zoho Books, with no network ───────────────────


def test_the_zoho_books_body_comes_from_the_template_alone(no_egress) -> None:
    """Done when 1. One entity for each projected class A op, with ``key``
    equal to ``Projection.items``. The fields of each op are the projected
    names in order, with the types of ``columns_of``. ``shape_only`` gives
    None, and the body is under ``BODY_BYTES_MAX``."""
    body, left_out = profiler_api.api_body(ZOHO_BOOKS)
    ops = _projected(ZOHO_BOOKS)
    assert len(ops) == 25 and left_out == 0
    assert set(body) == {"v", "code", "ai", "admin"}
    assert body["ai"] == {} and body["admin"] == {}
    assert set(body["code"]) == {"entities", "fields"}
    assert body["code"]["entities"] == [{"key": op.projection.items} for op in ops]
    for op in ops:
        got = [(f["key"], f["type"]) for f in body["code"]["fields"]
               if f["entity"] == op.projection.items]
        assert got == [(c["name"], c["type"]) for c in columns_of(op)], op.name
        assert [k for k, _t in got] == list(op.projection.fields), op.name
    assert all(set(f) == {"entity", "key", "type"} for f in body["code"]["fields"])
    assert {f["type"] for f in body["code"]["fields"]} <= set(COLUMN_TYPES)
    assert shape_only(body) is None
    assert semantic_model.body_bytes(body) < semantic_model.BODY_BYTES_MAX
    assert no_egress == []


def test_list_bills_gives_the_bills_entity_with_money_and_date_types() -> None:
    """The demo op: ``total`` and ``balance`` are ``money``, the dates are
    ``date``, and no word of ``profiler.TYPE_WORDS`` replaces them."""
    body, _ = profiler_api.api_body(ZOHO_BOOKS)
    bills = {f["key"]: f["type"] for f in body["code"]["fields"] if f["entity"] == "bills"}
    assert list(bills) == list(ZOHO_BOOKS.op("list_bills").projection.fields)
    assert bills["total"] == bills["balance"] == "money"
    assert bills["date"] == bills["due_date"] == "date"
    assert bills["bill_number"] == "text"


def test_the_keys_stay_verbatim_and_a_bad_key_stays_out() -> None:
    """D-18b-2. A key that passes the rule stays as it is, with its case. A
    key that fails it stays out, and is never normalised: no
    ``Custom_Field_1_0`` and no ``vendor_name_x`` from a dash. Mutation: call
    ``normalise_key`` -> a normalised key is in the body -> red."""
    op = ZOHO_BOOKS.op("list_bills")
    fields = ("bill_id", "Vendor_Name", "Custom_Field_10", "vendor-name-x", "total")
    template = _with_projection(ZOHO_BOOKS, "list_bills", dataclasses.replace(
        op.projection, fields=fields, types=(("total", "money"),)))
    body, left_out = profiler_api.api_body(template)
    bills = [f["key"] for f in body["code"]["fields"] if f["entity"] == "bills"]
    assert bills == ["bill_id", "Vendor_Name", "total"]
    assert left_out == 2
    keys = {f["key"] for f in body["code"]["fields"]}
    assert not keys & {"Custom_Field_1_0", "vendor_name_x"}
    assert shape_only(body) is None


def test_an_entity_key_that_fails_takes_its_fields_out_too() -> None:
    op = ZOHO_BOOKS.op("list_bills")
    template = _with_projection(ZOHO_BOOKS, "list_bills", dataclasses.replace(
        op.projection, items="bills-2"))
    body, left_out = profiler_api.api_body(template)
    assert "bills-2" not in {e["key"] for e in body["code"]["entities"]}
    assert all(f["entity"] != "bills-2" for f in body["code"]["fields"])
    assert left_out == 1 + len(op.projection.fields)
    assert shape_only(body) is None


def test_two_ops_of_one_entity_give_one_entity_and_the_new_names_only() -> None:
    """§10.15.2: the fields of the first op come first, and a later op adds
    only the names that are new."""
    first = ZOHO_BOOKS.op("list_bills")
    second = ZOHO_BOOKS.op("list_vendor_credits")
    template = _with_projection(ZOHO_BOOKS, second.name, dataclasses.replace(
        second.projection, items="bills", fields=("bill_id", "vendor_credit_number", "total")))
    body, _ = profiler_api.api_body(template)
    assert [e["key"] for e in body["code"]["entities"]].count("bills") == 1
    bills = [f["key"] for f in body["code"]["fields"] if f["entity"] == "bills"]
    assert bills == [*first.projection.fields, "vendor_credit_number"]


def test_the_hash_reads_the_entities_and_the_ops_hash() -> None:
    """D-18b-5. The same template gives the same hash. A change of a
    projection keeps ``ops_hash`` and changes the hash."""
    body, _ = profiler_api.api_body(ZOHO_BOOKS)
    digest = profiler_api.api_shape_hash(ZOHO_BOOKS, body)
    assert digest == profiler_api.api_shape_hash(ZOHO_BOOKS, profiler_api.api_body(ZOHO_BOOKS)[0])
    op = ZOHO_BOOKS.op("list_bills")
    changed = _with_projection(ZOHO_BOOKS, "list_bills", dataclasses.replace(
        op.projection, fields=op.projection.fields[:-1]))
    assert connect.ops_hash(changed) == connect.ops_hash(ZOHO_BOOKS)
    assert profiler_api.api_shape_hash(changed, profiler_api.api_body(changed)[0]) != digest
    retyped = _with_projection(ZOHO_BOOKS, "list_bills", dataclasses.replace(
        op.projection, types=()))
    assert profiler_api.api_shape_hash(retyped, profiler_api.api_body(retyped)[0]) != digest


# ── Done when 2 and 3: the entry, the draft and ``same`` ───────────────────


def test_a_t1_connection_saves_draft_1_with_a_trusted_origin(aw) -> None:
    out = _profile()
    assert out.outcome == profiler.SAVED and out.version == 1, out
    [saved] = aw.saved
    assert saved["cid"] == CID and saved["untrusted"] is False
    assert saved["body"] == profiler_api.api_body(ZOHO_BOOKS)[0]
    assert saved["hash"] == out.shape_hash
    assert out.calls == 0 and out.requests == 0 and out.decide is None
    # One session for the MCP check of the row, and one for the API entry.
    assert aw.sessions == [ORG, ORG] and aw.loads == ["zoho_books"]
    assert aw.sent == []


def test_an_org_template_saves_an_untrusted_draft(aw) -> None:
    """D-18b-7. An org template is not T1, so its draft saves with
    ``untrusted_origin`` True. Mutation: always False -> red."""
    aw.org_template = dataclasses.replace(ZOHO_BOOKS, id=ORG_TEMPLATE)
    assert not api_templates.is_first_party(aw.org_template)
    aw.row = _row(f"api:{ORG_TEMPLATE}",
                  meta={connect.META_OPS_HASH: connect.ops_hash(aw.org_template)})
    out = _profile()
    assert out.outcome == profiler.SAVED, out
    [saved] = aw.saved
    assert saved["untrusted"] is True
    assert aw.loads == [ORG_TEMPLATE] and aw.sent == []


def test_a_second_run_of_the_same_template_ends_same_and_writes_no_row(aw) -> None:
    """Done when 3."""
    first = _profile()
    second = _profile()
    assert first.outcome == profiler.SAVED and second.outcome == profiler.SAME
    assert second.shape_hash == first.shape_hash
    assert len(aw.saved) == 1 and aw.sent == []


def test_with_the_flag_off_nothing_is_read_or_written(aw, monkeypatch) -> None:
    """Done when 2. Mutation: drop the flag check of ``profiler.profile`` ->
    a session opens and the row is read -> red."""
    monkeypatch.setattr(get_settings(), "connection_model_orgs", "", raising=False)
    assert _profile().outcome == profiler.OFF
    assert aw.sessions == [] and aw.loads == [] and aw.saved == []


@pytest.mark.parametrize("org_template", [False, True])
def test_a_row_whose_ops_are_not_approved_gets_no_draft(aw, org_template) -> None:
    """D-18b-4 step 4. A T1 row with no stored ``ops_hash``, and an org
    template whose stored hash is not its hash (it is not scoped, so no soft
    change), get no draft."""
    if org_template:
        aw.org_template = dataclasses.replace(ZOHO_BOOKS, id=ORG_TEMPLATE)
        aw.row = _row(f"api:{ORG_TEMPLATE}",
                      meta={connect.META_OPS_HASH: "sha256:" + "0" * 64})
    else:
        aw.row = _row(meta={})
    assert _profile().outcome == "refused:connection"
    assert aw.saved == []


@pytest.mark.parametrize("change", [
    {"status": "disconnected"}, {"scope_kind": "member"}, {"owning_app": "crm"},
    {"provider": "api:no_such_template"}, {"provider": "mcp:books"},
    {"provider": "zoho_crm"}])
def test_a_row_that_is_not_a_served_api_org_row_is_refused(aw, change) -> None:
    for key, value in change.items():
        setattr(aw.row, key, value)
    assert _profile().outcome == "refused:connection"
    assert aw.saved == [] and aw.sent == []


def test_a_row_that_needs_reconnect_is_still_served(aw) -> None:
    aw.row.status = store.STATUS_NEEDS_RECONNECT
    assert _profile().outcome == profiler.SAVED


def test_a_connection_of_another_org_gets_no_profile(aw) -> None:
    assert _profile(OTHER_ORG).outcome == "refused:connection"
    assert aw.saved == []


def test_an_org_template_that_does_not_load_is_refused(aw) -> None:
    """An org id loads only while ``API_DISCOVERY_ORGS`` holds the org, so a
    load of None refuses."""
    aw.row = _row(f"api:{ORG_TEMPLATE}")
    aw.org_template = None
    assert _profile().outcome == "refused:connection"
    assert aw.saved == []


def test_a_template_with_no_projected_class_a_op_ends_empty(aw) -> None:
    bare = dataclasses.replace(ZOHO_BOOKS, id=ORG_TEMPLATE, operations=tuple(
        dataclasses.replace(op, projection=None) for op in ZOHO_BOOKS.operations))
    aw.org_template = bare
    aw.row = _row(f"api:{ORG_TEMPLATE}", meta={connect.META_OPS_HASH: connect.ops_hash(bare)})
    assert _profile().outcome == profiler.EMPTY
    assert aw.saved == []


def test_a_left_out_item_logs_a_count_and_no_name(aw, monkeypatch) -> None:
    op = ZOHO_BOOKS.op("list_bills")
    aw.org_template = _with_projection(
        dataclasses.replace(ZOHO_BOOKS, id=ORG_TEMPLATE), "list_bills",
        dataclasses.replace(op.projection, fields=("bill_id", "Secret_Field_77")))
    aw.row = _row(f"api:{ORG_TEMPLATE}",
                  meta={connect.META_OPS_HASH: connect.ops_hash(aw.org_template)})
    seen: list[tuple[str, dict[str, Any]]] = []
    monkeypatch.setattr(profiler_api._log, "info", lambda event, **kw: seen.append((event, kw)))
    out = _profile()
    assert out.outcome == profiler.SAVED and out.left_out == 1
    assert seen == [("connections.profiler_api.left_out", {"count": 1})]
    assert "Secret_Field_77" not in repr(seen)


# ── Done when 5: no request leaves the box ──────────────────────────────────


def test_no_request_leaves_the_box(aw) -> None:
    """Done when 5. Each egress seam is a fake that records and fails, and
    it stays unused over a draft, a ``same`` run and a refusal. Mutation:
    send one request in ``profile_api`` -> red."""
    assert _profile().outcome == profiler.SAVED
    assert _profile().outcome == profiler.SAME
    aw.row = _row(meta={})
    assert _profile().outcome == "refused:connection"
    assert aw.sent == []


def test_the_body_module_imports_no_egress_module() -> None:
    """The body module reads no credential and imports no egress module, no
    HTTP client and no MCP client at its top level. It never normalises a
    key or a type, and it runs no SQL of its own."""
    tree = ast.parse(_MODULE.read_text(encoding="utf-8"))
    top: set[str] = set()
    for node in tree.body:
        if isinstance(node, ast.Import):
            top.update(a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom):
            top.add(node.module or ".")
            top.update(f"{node.module}.{a.name}" for a in node.names)
    banned = ("api_egress", "outbound_guard", "httpx", "api.call", "mcp_tools", "link_transport",
              "shared_token", "api_org_read", "profiler_decide", "profiler_types")
    assert not [m for m in top if any(b in m for b in banned)], top
    source = _MODULE.read_text(encoding="utf-8")
    code = ast.unparse(tree)
    for word in ("normalise_key(", "normalise_type(", "text(", "execute(", "load_credential"):
        assert word not in code, word
    assert "untrusted_origin=not api_templates.is_first_party(template)" in source


def test_the_owning_app_equals_the_one_of_the_egress_seam() -> None:
    from gateway.connections import api_egress, api_org_read

    assert profiler_api.OWNING_APP == api_egress.OWNING_APP
    assert ZOHO_BOOKS.provider.startswith(profiler_api.PREFIX)
    assert set(api_org_read.SERVED_STATUSES) == {store.STATUS_CONNECTED,
                                                 store.STATUS_NEEDS_RECONNECT}


def test_the_served_statuses_equal_those_of_the_org_read() -> None:
    """profiler_api may not import api_org_read (its one-caller fence), so it
    keeps a copy of SERVED_STATUSES. The copy must not drift."""
    from gateway.connections import api_org_read

    assert profiler_api.SERVED_STATUSES == api_org_read.SERVED_STATUSES



# ── SEM-18b-2: the count of a refused entity, and "Read it again" ──────────


def test_a_refused_entity_of_two_ops_counts_each_name_once() -> None:
    """The P3 of SEM-18b-1: two ops share a refused ``items``. Each field
    name counts once for the entity, so ``left_out`` is the entity plus its
    names. Mutation: count the columns of each op -> the count is too high
    -> red."""
    bills = ZOHO_BOOKS.op("list_bills")
    credits = ZOHO_BOOKS.op("list_vendor_credits")
    template = _with_projection(ZOHO_BOOKS, "list_bills", dataclasses.replace(
        bills.projection, items="bills-2", fields=("bill_id", "total")))
    template = _with_projection(template, credits.name, dataclasses.replace(
        credits.projection, items="bills-2", fields=("bill_id", "total", "balance")))
    body, left_out = profiler_api.api_body(template)
    assert "bills-2" not in {e["key"] for e in body["code"]["entities"]}
    assert all(f["entity"] != "bills-2" for f in body["code"]["fields"])
    # The entity, then bill_id, total and balance: four, not six.
    assert left_out == 4


def _org_row(aw: Any, template: Any) -> None:
    aw.org_template = template
    aw.row = _row(f"api:{ORG_TEMPLATE}",
                  meta={connect.META_OPS_HASH: connect.ops_hash(template)})


def _a_and_b() -> tuple[Any, Any]:
    """Two org templates with the same ops and another projection of
    ``list_bills``. So ``ops_hash`` is the same, and the shape hash is not.
    B changes only the types, so A and B hold the same ``code`` keys. So
    only the version check of ``_builds_again`` can build the draft again."""
    a = dataclasses.replace(ZOHO_BOOKS, id=ORG_TEMPLATE)
    op = a.op("list_bills")
    b = _with_projection(a, "list_bills", dataclasses.replace(op.projection, types=()))
    assert connect.ops_hash(a) == connect.ops_hash(b)
    assert profiler_api.api_body(a)[0] != profiler_api.api_body(b)[0]
    return a, b


def test_read_again_after_a_to_b_to_a_builds_a_new_draft(aw) -> None:
    """The note of D-18b-5. A template goes from A to B and back to A. The
    row of hash A exists, so a connect run ends ``same`` and the approved
    model stays B. The admin's "Read it again" saves a new draft of A.
    Mutation: drop the version check of ``_builds_again`` -> ``same`` -> red."""
    a, b = _a_and_b()
    _org_row(aw, a)
    assert _profile().version == 1
    aw.rows[0].state = "archived"
    _org_row(aw, b)
    assert _profile().version == 2
    aw.rows[1].state = "approved"
    _org_row(aw, a)
    assert _profile().outcome == profiler.SAME
    out = _profile(again=True)
    assert (out.outcome, out.version) == (profiler.SAVED, 3), out
    assert aw.saved[-1]["body"] == profiler_api.api_body(a)[0]
    # The new draft is the highest version now, so a second press ends same.
    assert _profile(again=True).outcome == profiler.SAME
    assert aw.sent == []


def test_read_again_brings_back_a_rejected_item(aw) -> None:
    """The restore of SEM-16a (§10.14 fix 1), on an API row. Mutation: drop
    the ``code`` item check of ``_builds_again`` -> ``same`` -> red."""
    assert _profile().version == 1
    code = aw.rows[0].body["code"]
    code["fields"] = [f for f in code["fields"]
                      if (f["entity"], f["key"]) != ("bills", "total")]
    assert _profile().outcome == profiler.SAME
    out = _profile(again=True)
    assert (out.outcome, out.version) == (profiler.SAVED, 2), out
    assert {"entity": "bills", "key": "total", "type": "money"} in (
        aw.saved[-1]["body"]["code"]["fields"])


def test_read_again_of_the_newest_full_row_ends_same(aw) -> None:
    """With no change and no rejected item, "Read it again" writes no row."""
    assert _profile().version == 1
    assert _profile(again=True).outcome == profiler.SAME
    assert len(aw.saved) == 1
