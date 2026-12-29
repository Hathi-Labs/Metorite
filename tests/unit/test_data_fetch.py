"""DATA-2b: the fetch of an API op into a dataset, hermetic (task 5409).

Spec: ``project-docs/specs/datasets.md`` §4.1, §4.4, §11.2, §12 and §14, and
``project-docs/specs/api_connections.md`` §2.15. Modules:
``gateway/routes/api_connections.py`` (``fetch_for``, the one walk),
``gateway/datasets/fetch.py`` (the set) and
``orchestrator/data_tools.py`` (the chat tool ``data_fetch``).

``outbound_guard.request_https`` runs for real. Only ``send`` and the DNS
lookup are fakes (``tests/unit/_api_call_fakes.py``), so no socket opens. The
store is an in-memory fake here. ``test_data_fetch_r8.py`` runs the same
fetch against a REAL Postgres (R8).

One case for each line of "done when" of §17.2:

1. a fixture of 1,000 invoices over 5 pages lands 1,000 rows;
2. a bound gives ``partial`` with its name: the time, the rows of the fetch,
   a bound of the set, the limiter of ``data_fetch`` and the fetch share of
   the daily budget;
3. a revoked grant gives "not found", and nothing goes out;
4. the answer to the model is at most the size of §11.2, also for a wide set;
5. a template op marked ``mail`` and a mail-provider connection are refused,
   before the set and before any request.

Plus the egress (the wire cap, the one seam, the namespaces, a Redis fault),
the tool (the gate, the schema, the attach) and the fence of P2-2 of the
DATA-2a review: no tool argument reaches a ``RunRef``.

Mutation table. F1, F4, F5 and F9 were run on 2026-12-06, and F18 to F20 on
2026-12-14. Each one broke its test. Each row names a mutation and the test that it breaks.

| # | Mutation | Test that fails |
|---|---|---|
| F1 | ``fetch_for`` drops the ``mail_source`` check | ``test_5_a_template_op_marked_mail_is_refused_before_any_request`` |
| F2 | ``mail_source`` reads the op mark only | ``test_5_a_mail_provider_connection_is_refused`` |
| F3 | ``_on_page`` of ``fetch_for`` drops the rows of a page | ``test_1_a_fixture_of_1000_invoices_over_5_pages_lands_1000_rows`` |
| F4 | ``fetch_for`` passes no ``wire_cap`` to ``_walk`` | ``test_1_each_page_asks_the_guard_for_the_wire_cap`` |
| F5 | ``_rows`` of ``fetch.py`` does not raise ``WalkStop`` at a bound of the set | ``test_2_a_bound_of_the_set_gives_partial_with_its_name`` |
| F6 | ``_spend_fetch_page`` spends the ``api-call`` namespace | ``test_2_the_limiter_of_the_fetch_has_its_own_namespace`` |
| F7 | ``fetch_for`` passes no ``share`` | ``test_2_the_fetch_share_of_the_budget_gives_partial`` |
| F8 | ``answer`` keeps every column of a wide set | ``test_4_a_wide_set_keeps_the_answer_under_the_cap`` |
| F9 | ``_holds_mail`` reads the ref and not the bound context | ``test_6_a_run_ref_comes_only_from_the_bound_context`` |
| F10 | ``data_fetch`` passes a ``RunRef`` built from its arguments | ``test_6_no_tool_argument_reaches_a_run_ref`` |
| F11 | ``data_fetch`` skips ``gate_allowed_this_call`` | ``test_7_the_tool_refuses_outside_the_gate`` |
| F12 | ``attach`` adds ``data_fetch`` with no gate | ``test_7_data_fetch_attaches_only_beside_a_gated_api_read`` |
| F13 | ``api_egress.fetch`` keeps the answer cap with a wire cap | ``test_1_the_wire_cap_takes_a_page_over_the_answer_cap`` |
| F14 | a Redis fault of the limiter lets the fetch go | ``test_2_a_redis_fault_refuses_the_fetch_and_sends_nothing`` |
| F15 | ``columns_of`` ignores ``Projection.types`` (DATA-3a) | ``test_8_list_bills_types_each_projected_field`` |
| F16 | ``columns_of`` drops the summary rule of an untyped field | ``test_8_an_op_with_no_types_keeps_the_summary_rule`` |
| F17 | ``columns_of`` reads the summary rule before the declared type | ``test_8_a_declared_type_wins_over_the_summary_rule`` |
| F18 | ``_approved_model`` drops the flag check (DATA-3a-ref) | ``test_9_with_the_flag_off_no_ref_and_no_model_read`` |
| F19 | ``with_refs`` copies the label of the model field | ``test_9_an_approved_model_gives_a_matched_column_its_ref_and_nothing_more`` |
| F20 | ``with_refs`` matches a key of any entity | ``test_9_an_approved_model_gives_a_matched_column_its_ref_and_nothing_more`` |
| F21 | ``with_refs`` ignores ``untrusted_origin`` (SEM-18b-1, 2026-12-21) | ``test_9_an_untrusted_model_gives_no_ref`` |
"""

from __future__ import annotations

import ast
import json
import uuid
from dataclasses import replace
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("gateway.routes.api_connections", reason="gateway not installed")

from fastapi import HTTPException
from gateway import outbound_guard
from gateway.connections.api.template import Limits, mail_host, mail_source
from gateway.connections.api.zoho_books import ZOHO_BOOKS
from gateway.datasets import bounds, store
from gateway.datasets import fetch as df
from gateway.routes import api_connections as routes

from tests.unit import _api_call_fakes as f

_ROOT = Path(__file__).resolve().parents[2]
_OP = "list_invoices"
_SIZE = ZOHO_BOOKS.op(_OP).paging.size


# ── The fixture ─────────────────────────────────────────────────────────────


def _invoice(i: int) -> dict[str, Any]:
    """One raw Zoho invoice. ``bank_account`` and ``custom_fields`` are not
    projected, so no row of the set may hold them."""
    return {"invoice_id": str(5000 + i), "invoice_number": f"INV-{i:05d}",
            "customer_id": str(900 + i % 7), "customer_name": f"Customer {i % 7}",
            "date": "2026-09-01", "due_date": f"2026-{1 + i % 9:02d}-15",
            "status": "overdue", "total": f"{100 + i}.50", "balance": f"{i % 50}.25",
            "currency_code": "INR", "branch_name": "Pune" if i % 2 else "Mumbai",
            "location_name": None, "salesperson_name": "Asha",
            "bank_account": "SECRET-ACCOUNT-0001", "custom_fields": [{"x": 1}]}


INVOICES = [_invoice(i) for i in range(1000)]


def _page(rows: list[dict[str, Any]]) -> outbound_guard.Answer:
    body = {"code": 0, "message": "success", "invoices": rows,
            "page_context": {"has_more_page": len(rows) == _SIZE}}
    return outbound_guard.Answer(status_code=200, body=json.dumps(body).encode())


def _pages(rows: list[dict[str, Any]], *, extra_empty: bool = True) -> list[Any]:
    out = [_page(rows[i:i + _SIZE]) for i in range(0, len(rows), _SIZE)]
    if extra_empty and len(rows) % _SIZE == 0:
        out.append(_page([]))
    return out


class FakeSets:
    """The store of the hermetic cases: the four calls of ``fetch.py``.

    ``cap`` cuts an append at that many rows of the set, as the bound
    ``rows`` of the real store does."""

    def __init__(self, cap: int | None = None) -> None:
        self.sets: dict[str, dict[str, Any]] = {}
        self.appends: list[int] = []
        self.cap = cap
        self.runs: list[Any] = []

    def _set(self, handle: str) -> store.DataSet:
        one = self.sets[handle]
        return store.DataSet(
            handle=handle, source_kind="api", connection_id=one["cid"], op=one["op"],
            args=one["args"], columns=one["columns"], row_count=len(one["rows"]),
            bytes=0, state=one["state"], stopped_by=one["stopped_by"],
            created_at=None, expires_at=None)

    async def create(self, caller: Any, run: Any, *, source_kind: str, connection_id: Any,
                     op: Any, args: Any = None, columns: Any = ()) -> store.DataSet:
        self.runs.append(run)
        handle = "dset_" + uuid.uuid4().hex
        self.sets[handle] = {"cid": connection_id, "op": op, "args": dict(args or {}),
                             "columns": list(columns), "rows": [], "state": "fetching",
                             "stopped_by": None}
        return self._set(handle)

    async def append(self, caller: Any, handle: str, rows: Any) -> store.AppendResult:
        one = self.sets[handle]
        self.appends.append(len(rows))
        take = list(rows)
        stopped = None
        if self.cap is not None and len(one["rows"]) + len(take) > self.cap:
            take = take[:max(0, self.cap - len(one["rows"]))]
            stopped = "rows"
            one["state"], one["stopped_by"] = "partial", "rows"
        one["rows"].extend(take)
        return store.AppendResult(written=len(take), row_count=len(one["rows"]),
                                  stopped_by=stopped)

    async def finish(self, caller: Any, handle: str, state: str, *,
                     stopped_by: str | None = None) -> str:
        one = self.sets[handle]
        if not (one["state"] == "partial" and state != "failed"):
            one["state"] = state
        one["stopped_by"] = one["stopped_by"] or stopped_by
        return one["state"]

    async def read(self, caller: Any, handle: str) -> store.DataSet | None:
        return self._set(handle) if self.sets[handle]["state"] in ("ready", "partial") else None


def _world(monkeypatch: pytest.MonkeyPatch, answers: list[Any] | None = None, *,
           cap: int | None = None, mail: bool = False) -> tuple[FakeSets, f.Wire, f.FakeRedis]:
    """The flags on, one Zoho row of org A, a fake wire, a fake Redis and the
    fake store. ``mail`` makes the run hold mail."""
    from acb_common import get_settings
    from acb_skills import egress

    _rows, wire, raw = f.hermetic(monkeypatch, wire=f.Wire(answer=answers))
    monkeypatch.setattr(get_settings(), "datasets_orgs", "*", raising=False)
    sets = FakeSets(cap)
    monkeypatch.setattr(store, "create_data_set", sets.create)
    monkeypatch.setattr(store, "append_rows", sets.append)
    monkeypatch.setattr(store, "finish_set", sets.finish)
    monkeypatch.setattr(store, "read_set", sets.read)

    async def _holds(agent: Any, ctx: Any = None) -> bool:
        assert ctx is None, "the fetch reads the bound context itself"
        return mail

    monkeypatch.setattr(egress, "run_holds_mail", _holds)
    return sets, wire, raw


_RUN = store.RunRef(agent_name="orchestrator", thread_id="t-fetch-1", run_id="r-1")


async def _fetch(who: Any = None, *, op: str = _OP, args: Any = None,
                 connection: Any = "zoho_books", run: Any = _RUN) -> df.Outcome:
    return await df.run_fetch(who or f.user(), run, connection, op,
                              {"status": "unpaid"} if args is None else args,
                              walk_seconds=260.0)


def _keys(raw: f.FakeRedis) -> list[str]:
    return [str(k) for k in raw.data]


# ── 1. 1,000 invoices over 5 pages land 1,000 rows ──────────────────────────


async def test_1_a_fixture_of_1000_invoices_over_5_pages_lands_1000_rows(monkeypatch) -> None:
    sets, wire, _raw = _world(monkeypatch, _pages(INVOICES))
    out = await _fetch()
    assert out.body is not None, (out.refusal, out.code, out.http)
    (handle,) = sets.sets
    landed = sets.sets[handle]["rows"]
    assert len(landed) == 1000 and out.body["rows"] == 1000
    assert out.body["state"] == "complete" and out.body["stopped_by"] is None
    assert sets.sets[handle]["state"] == "ready"
    # 5 pages of rows, and the empty page 6 ends the list. Each append is one page.
    assert sets.appends == [200, 200, 200, 200, 200, 0]
    assert len(wire.sent) == 6
    # The projection ran before the write: no field outside the 13.
    fields = set(ZOHO_BOOKS.op(_OP).projection.fields)
    assert all(set(row) == fields for row in landed)
    assert "SECRET-ACCOUNT-0001" not in json.dumps(landed)
    assert sum(Decimal(r["balance"]) for r in landed) == sum(
        Decimal(i["balance"]) for i in INVOICES)
    # The set names the connection row, the op and the columns of §6.1.
    one = sets.sets[handle]
    assert one["op"] == _OP and one["args"] == {"status": "unpaid"}
    kinds = {c["name"]: c["type"] for c in one["columns"]}
    assert kinds["balance"] == "money" and kinds["due_date"] == "date"
    assert kinds["customer_name"] == "text"


async def test_1_each_page_asks_the_guard_for_the_wire_cap(monkeypatch) -> None:
    _sets, wire, _raw = _world(monkeypatch, _pages(INVOICES[:400]))
    out = await _fetch()
    assert out.body is not None
    assert wire.caps == [bounds.FETCH_PAGE_WIRE_CAP] * 3
    assert bounds.FETCH_PAGE_WIRE_CAP == 4 * 1024 * 1024
    for sent in wire.sent:
        query = dict(p.split("=", 1) for p in sent.url.split("?", 1)[1].split("&"))
        assert query["per_page"] == str(_SIZE) and query["status"] == "unpaid"


async def test_1_the_wire_cap_takes_a_page_over_the_answer_cap(monkeypatch) -> None:
    """A projected page over the 1 MiB answer cap of ``api_read`` fits the
    wire cap of a fetch, and ``api_read`` still refuses it."""
    from gateway.connections import api_egress

    small = replace(ZOHO_BOOKS.op(_OP), answer_cap=4096)
    template = f.with_op(replace(ZOHO_BOOKS, operations=tuple(
        o for o in ZOHO_BOOKS.operations if o.name != _OP)), small)
    f.use_template(monkeypatch, template)
    _sets, _wire, _raw = _world(monkeypatch, _pages(INVOICES[:100], extra_empty=False))
    f.use_template(monkeypatch, template)
    out = await _fetch()
    assert out.body is not None and out.body["rows"] == 100
    with pytest.raises(ValueError):
        api_egress._wire_cap_held(outbound_guard.MAX_ANSWER_CEILING + 1)
    with pytest.raises(ValueError):
        api_egress._wire_cap_held(True)
    with pytest.raises(ValueError):
        api_egress._wire_cap_held(None)  # type: ignore[arg-type]

    f.use_wire(monkeypatch, f.Wire(answer=_pages(INVOICES[:100], extra_empty=False)))
    read = await f.call(f.user(), "POST", "/connections/api/zoho_books/read",
                        body=f.read(status="unpaid"))
    assert read.status_code == 422 and read.json()["detail"]["code"] == "answer_too_large"


# ── 2. A bound gives partial with its name ──────────────────────────────────


async def test_2_the_time_bound_gives_partial_with_its_name(monkeypatch) -> None:
    sets, wire, _raw = _world(monkeypatch, _pages(INVOICES))
    clock = [0.0]

    def _tick() -> float:
        clock[0] += 50.0
        return clock[0]

    monkeypatch.setattr(routes, "_monotonic", _tick)
    out = await _fetch()
    assert out.body is not None
    assert (out.body["state"], out.body["stopped_by"], out.body["rows"]) == (
        "partial", routes.TIME_LIMIT, 600)
    (handle,) = sets.sets
    assert sets.sets[handle]["state"] == "partial"
    assert sets.sets[handle]["stopped_by"] == "time_limit"
    assert len(wire.sent) == 3
    assert bounds.FETCH_SECONDS == 120


async def test_2_the_row_bound_of_the_fetch_gives_partial(monkeypatch) -> None:
    _sets, wire, _raw = _world(monkeypatch, _pages(INVOICES))
    monkeypatch.setattr(bounds, "FETCH_MAX_ROWS", 400)
    out = await _fetch()
    assert out.body is not None
    assert (out.body["state"], out.body["stopped_by"], out.body["rows"]) == (
        "partial", routes.ROW_LIMIT, 400)
    assert len(wire.sent) == 2
    assert bounds.FETCH_MAX_ROWS == 400 and bounds.MAX_ROWS_PER_SET == 200_000


async def test_2_a_bound_of_the_set_gives_partial_with_its_name(monkeypatch) -> None:
    _sets, wire, _raw = _world(monkeypatch, _pages(INVOICES), cap=300)
    out = await _fetch()
    assert out.body is not None
    assert (out.body["state"], out.body["stopped_by"], out.body["rows"]) == ("partial", "rows", 300)
    # The walk stops at the page that the set cut, so no more pages go.
    assert len(wire.sent) == 2


async def test_2_the_limiter_of_the_fetch_has_its_own_namespace(monkeypatch) -> None:
    template = replace(ZOHO_BOOKS, limits=Limits(per_minute=2, per_day=1000))
    _sets, wire, raw = _world(monkeypatch, _pages(INVOICES))
    f.use_template(monkeypatch, template)
    out = await _fetch()
    assert out.body is not None
    assert (out.body["state"], out.body["stopped_by"], out.body["rows"]) == (
        "partial", "rate_limit", 400)
    keys = _keys(raw)
    assert any(f":{routes.FETCH_NAMESPACE}:rate:" in k for k in keys), keys
    assert any(f":{routes.FETCH_NAMESPACE}:day:" in k for k in keys), keys
    assert not any(f":{routes.API_NAMESPACE}:" in k for k in keys), keys
    assert len(wire.sent) == 2
    assert routes.fetch_rate(template) == 2


async def test_2_the_fetch_share_of_the_budget_gives_partial(monkeypatch) -> None:
    # A day of 6 Zoho calls: the budget is 3, and the fetches may spend 1.
    template = replace(ZOHO_BOOKS, limits=Limits(per_minute=100, per_day=6))
    _sets, wire, _raw = _world(monkeypatch, _pages(INVOICES))
    f.use_template(monkeypatch, template)
    assert routes.fetch_budget(template) == 1
    out = await _fetch()
    assert out.body is not None
    assert out.body["state"] == "partial"
    assert out.body["stopped_by"] in (routes.WALK_BUDGET, routes.FETCH_BUDGET)
    assert len(wire.sent) == 1
    # The share is half of the budget of the connection (§11.2).
    assert routes.fetch_budget(ZOHO_BOOKS) == 250 and bounds.FETCH_BUDGET_PART == 2


async def test_2_a_redis_fault_refuses_the_fetch_and_sends_nothing(monkeypatch) -> None:
    from orchestrator import data_tools

    sets, wire, raw = _world(monkeypatch, _pages(INVOICES))
    raw.down = True
    out = await _fetch()
    assert out.body is None and out.code == "limiter_unavailable"
    assert wire.sent == []
    (handle,) = sets.sets
    assert sets.sets[handle]["state"] == "failed"
    text = data_tools.fetch_refusal_text(out)
    assert "Metorite had a fault of its own" in text and "sent no request" in text


async def test_2_a_failed_page_fails_the_set(monkeypatch) -> None:
    answers = _pages(INVOICES)
    answers[2] = outbound_guard.Answer(status_code=500, body=b'{"message": "boom"}')
    sets, _wire, _raw = _world(monkeypatch, answers)
    out = await _fetch()
    assert out.body is None and out.code == "upstream_error"
    (handle,) = sets.sets
    assert sets.sets[handle]["state"] == "failed"


# ── 3. A revoked grant gives "not found" ────────────────────────────────────


async def test_3_a_revoked_grant_gives_not_found_and_sends_nothing(monkeypatch) -> None:
    from orchestrator import api_tools, data_tools

    sets, wire, raw = _world(monkeypatch, _pages(INVOICES))
    out = await _fetch(f.user(perms=[]))
    assert out.body is None and out.http is not None and out.http.status_code == 404
    assert data_tools.fetch_refusal_text(out) == api_tools.NOT_FOUND_TEXT
    assert sets.sets == {} and wire.sent == [] and raw.data == {}
    # An unknown name is the same answer.
    out = await _fetch(connection="no_such_api")
    assert out.http is not None and out.http.status_code == 404 and sets.sets == {}


async def test_3_with_the_flag_off_the_fetch_refuses_off_and_sends_nothing(monkeypatch) -> None:
    from acb_common import get_settings

    sets, wire, _raw = _world(monkeypatch, _pages(INVOICES))
    monkeypatch.setattr(get_settings(), "datasets_orgs", "", raising=False)
    out = await _fetch()
    assert (out.refusal, out.code) == (store.OFF_TEXT, "off")
    assert sets.sets == {} and wire.sent == []


async def test_3_a_run_that_holds_mail_is_refused_before_any_request(monkeypatch) -> None:
    sets, wire, raw = _world(monkeypatch, _pages(INVOICES), mail=True)
    out = await _fetch()
    assert (out.refusal, out.code) == (store.MAIL_REFUSED, "mail")
    assert sets.sets == {} and wire.sent == [] and raw.data == {}
    out = await _fetch(run=None)
    assert out.code == "mail" and wire.sent == []


# ── 4. The answer is at most the size of §11.2 ──────────────────────────────


def _measured(text: str) -> int:
    """The bytes of the data of one framed answer: the JSON in the frame."""
    start, end = text.index("{"), text.rindex("}")
    return len(text[start:end + 1].encode("utf-8"))


async def test_4_the_answer_is_at_most_the_bound_with_5_preview_rows(monkeypatch) -> None:
    from orchestrator import data_tools

    _sets, _wire, _raw = _world(monkeypatch, _pages(INVOICES))
    out = await _fetch()
    assert out.body is not None
    assert len(out.body["preview"]) == bounds.FETCH_PREVIEW_ROWS == 5
    assert len(json.dumps(out.body).encode("utf-8")) <= bounds.FETCH_ANSWER_BYTES == 2048
    assert set(out.body) >= {"dataset", "state", "rows", "columns", "preview"}
    assert "SQL" not in json.dumps(out.body) and "unpaid" not in json.dumps(out.body)
    text = data_tools.fetch_answer_text(out.body)
    assert "TOOL DATA" in text and data_tools.COMPLETE_NOTE in text
    assert _measured(text) <= bounds.FETCH_ANSWER_BYTES


async def test_4_a_wide_set_keeps_the_answer_under_the_cap() -> None:
    """The wide-column edge (DATA-2c review, P3): 80 columns of long values.
    The preview rows go first, and then the columns, and the answer says so."""
    from orchestrator import data_tools

    columns = [{"name": f"custom_field_long_name_{i:02d}", "type": "text"} for i in range(80)]
    rows = [{c["name"]: "x" * 300 for c in columns} for _ in range(5)]
    found = store.DataSet(handle="dset_" + "a" * 32, source_kind="api", connection_id="c",
                          op=_OP, args={}, columns=columns, row_count=5, bytes=1,
                          state="partial", stopped_by="time_limit", created_at=None,
                          expires_at=None)
    body = df.answer(found, columns, rows, connection="zoho_books", op=_OP)
    assert len(json.dumps(body).encode("utf-8")) <= bounds.FETCH_ANSWER_BYTES
    assert body["columns_shown"].endswith("of 80") and body["state"] == "partial"
    assert body["preview_rows"] == "0 of 5" and body["preview"] == []
    text = data_tools.fetch_answer_text(body)
    assert "time_limit" in text and "partial" in text


# ── 5. The mail class: a marked op and a mail provider ──────────────────────


async def test_5_a_template_op_marked_mail_is_refused_before_any_request(monkeypatch) -> None:
    from orchestrator import data_tools

    marked = replace(ZOHO_BOOKS.op(_OP), mail=True)
    template = replace(ZOHO_BOOKS, operations=tuple(
        marked if o.name == _OP else o for o in ZOHO_BOOKS.operations))
    sets, wire, raw = _world(monkeypatch, _pages(INVOICES))
    f.use_template(monkeypatch, template)
    out = await _fetch()
    assert out.http is not None and out.http.detail == {"code": routes.MAIL_SOURCE}
    assert data_tools.fetch_refusal_text(out) == data_tools.MAIL_SOURCE_TEXT
    assert sets.sets == {} and wire.sent == [] and raw.data == {}


@pytest.mark.parametrize("origin", [
    "https://gmail.googleapis.com", "https://graph.microsoft.com",
    "https://mail.zoho.in", "https://imap.example.com",
])
async def test_5_a_mail_provider_connection_is_refused(monkeypatch, origin) -> None:
    template = replace(ZOHO_BOOKS, hosts=(("in", origin),))
    sets, wire, raw = _world(monkeypatch, _pages(INVOICES))
    f.use_template(monkeypatch, template)
    out = await _fetch()
    assert out.http is not None and out.http.detail == {"code": routes.MAIL_SOURCE}
    assert sets.sets == {} and wire.sent == [] and raw.data == {}


def test_5_the_mail_class_rule() -> None:
    from gateway.connections import api as api_templates

    for template in api_templates.TEMPLATES.values():
        for op in template.operations:
            assert not mail_source(template, op), (template.id, op.name)
    assert mail_source(replace(ZOHO_BOOKS, id="gmail_reader"))
    assert mail_source(ZOHO_BOOKS, replace(ZOHO_BOOKS.op(_OP), mail=True))
    for host in ("https://outlook.office365.com", "imap.fastmail.com", "https://mail.zoho.com/"):
        assert mail_host(host), host
    for host in ("https://www.zohoapis.in", "https://acme.my.salesforce.com", ""):
        assert not mail_host(host), host


async def test_5_an_op_with_no_projection_cannot_fill_a_dataset(monkeypatch) -> None:
    from orchestrator import data_tools

    sets, wire, _raw = _world(monkeypatch, _pages(INVOICES))
    out = await _fetch(op="list_contacts", args={})
    assert out.http is not None and out.http.detail == {"code": routes.NO_FETCH}
    assert data_tools.fetch_refusal_text(out) == data_tools.NO_FETCH_TEXT
    assert sets.sets == {} and wire.sent == []


# ── 6. No tool argument reaches a RunRef (DATA-2a review, P2-2) ─────────────


def _py_files() -> list[Path]:
    out: list[Path] = []
    for base in ("apps", "packages"):
        out.extend(p for p in (_ROOT / base).rglob("*.py")
                   if "node_modules" not in p.parts and ".venv" not in p.parts)
    return out


def test_6_no_tool_argument_reaches_a_run_ref() -> None:
    """``RunRef(...)`` is made in ONE function, ``store.bound_run``, which
    takes no argument and reads the bound artifact context. ``data_fetch``
    passes ``store.bound_run()``. No ``RunRef`` holds a batch flag."""
    makers: list[str] = []
    for path in _py_files():
        text = path.read_text(encoding="utf-8-sig")
        if "RunRef(" not in text:
            continue
        tree = ast.parse(text)
        parents = {child: node for node in ast.walk(tree) for child in ast.iter_child_nodes(node)}
        for node in ast.walk(tree):
            if not (isinstance(node, ast.Call) and getattr(node.func, "id", getattr(
                    node.func, "attr", None)) == "RunRef"):
                continue
            fn = parents.get(node)
            while fn is not None and not isinstance(fn, ast.FunctionDef | ast.AsyncFunctionDef):
                fn = parents.get(fn)
            makers.append(f"{path.relative_to(_ROOT).as_posix()}:{getattr(fn, 'name', None)}")
    assert makers == ["apps/services/gateway/gateway/datasets/store.py:bound_run"], makers
    tree = ast.parse((_ROOT / "apps/services/gateway/gateway/datasets/store.py").read_text(
        encoding="utf-8"))
    fn = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == "bound_run")
    assert not fn.args.args and not fn.args.kwonlyargs and fn.args.vararg is None
    assert "batch_thread" not in {f.name for f in __import__("dataclasses").fields(store.RunRef)}
    tool = (_ROOT / "apps/services/orchestrator/orchestrator/data_tools.py").read_text(
        encoding="utf-8")
    assert "store.bound_run()" in tool


async def test_6_a_run_ref_comes_only_from_the_bound_context(monkeypatch) -> None:
    """``bound_run`` reads the context that the executor bound, and the store
    refuses a ref that names another session or another agent."""
    from acb_common import get_settings
    from acb_skills import egress
    from acb_skills.write_artifact import artifact_context_scope, bind_artifact_context

    asked: list[Any] = []

    async def _holds(agent: Any, ctx: Any = None) -> bool:
        asked.append((agent, ctx))
        return False

    monkeypatch.setattr(egress, "run_holds_mail", _holds)
    monkeypatch.setattr(get_settings(), "datasets_orgs", "*", raising=False)
    assert store.bound_run() is None
    with artifact_context_scope():
        bind_artifact_context(session_id="t-real", agent_name="orchestrator", run_id="r-9",
                              batch_thread=False)
        assert store.bound_run() == store.RunRef("orchestrator", "t-real", "r-9")
        for forged in (store.RunRef("orchestrator", "t-other"),
                       store.RunRef("email-assistant", "t-real"), None):
            assert await store._holds_mail(f.ORG_A, "a@x.test", forged) is True
        assert asked == []
        assert await store._holds_mail(f.ORG_A, "a@x.test", store.bound_run()) is False
        # The predicate reads the bound context itself: no ctx goes in.
        assert asked == [("orchestrator", None)]


# ── 7. The tool, its gate and its attach ────────────────────────────────────


def _bind(monkeypatch: pytest.MonkeyPatch, org: str = f.ORG_A, member: str = f.MEMBER) -> None:
    from orchestrator import api_tools

    monkeypatch.setattr(api_tools, "_bound_org", lambda: org)
    monkeypatch.setattr(api_tools, "_bound_member", lambda: member)


def _fetch_tool(has: Any = None) -> Any:
    from orchestrator import data_tools

    return data_tools.build_fetch_tool(data_tools.Binding(
        org=f.ORG_A, member=f.MEMBER, has=has or (lambda _p: True)))


def test_7_the_tool_takes_no_org_member_run_or_page_argument() -> None:
    tool = _fetch_tool()
    schema = tool.parameters() if callable(getattr(tool, "parameters", None)) else None
    from orchestrator import data_tools

    props = data_tools._FETCH_SCHEMA["properties"]
    assert tool.name == "data_fetch" and set(props) == {"connection", "op", "args"}
    assert data_tools._FETCH_SCHEMA["additionalProperties"] is False
    assert tool.func.__tool_risk__["open_world"] is True
    assert tool.additional_properties["_mcp_is_tool"] is True
    assert schema is None or "organization" not in json.dumps(schema)


async def test_7_the_tool_refuses_outside_the_gate(monkeypatch) -> None:
    from orchestrator import data_tools

    async def _never(*_a: Any, **_k: Any) -> Any:
        raise AssertionError("the fetch ran outside the gate")

    monkeypatch.setattr(df, "run_fetch", _never)
    _bind(monkeypatch)
    out = await _fetch_tool().func(connection="zoho_books", op=_OP, args={})
    assert out == data_tools.FETCH_NOT_GATED_TEXT


async def test_7_inside_the_gate_the_caller_is_the_run_binding(monkeypatch) -> None:
    from acb_common import get_settings
    from acb_skills.write_artifact import artifact_context_scope, bind_artifact_context
    from orchestrator import _maf_mcp, data_tools

    seen: list[Any] = []

    async def _run(caller: Any, run: Any, connection: Any, op: Any, args: Any, **kw: Any) -> Any:
        seen.append((caller, run, connection, op, args))
        return df.Outcome(None, store.NOT_FOUND, "not_found")

    monkeypatch.setattr(df, "run_fetch", _run)
    monkeypatch.setattr(get_settings(), "datasets_orgs", "*", raising=False)
    f.flag(monkeypatch)
    monkeypatch.setattr(get_settings(), "api_chat_orgs", "*", raising=False)
    _bind(monkeypatch)

    def folded(_perm: str) -> bool:
        return False

    token = _maf_mcp._SERVER_ANSWERED.set([False])
    try:
        with artifact_context_scope():
            bind_artifact_context(session_id="t-tool", agent_name="orchestrator")
            out = await _fetch_tool(folded).func(
                connection="zoho_books", op=_OP,
                args={"session_id": "t-forged", "agent_name": "x"})
    finally:
        _maf_mcp._SERVER_ANSWERED.reset(token)
    assert out == store.NOT_FOUND
    caller, run, *_ = seen[0]
    assert (caller.organization_id, caller.email) == (f.ORG_A, f.MEMBER)
    assert caller.has_permission is folded
    assert run == store.RunRef("orchestrator", "t-tool", None)
    assert data_tools.TOOL_NAMES == ("data_query", "data_fetch")


@pytest.mark.parametrize(("orgs", "manages", "linked"), [
    ("*", True, True), ("*", False, False), ("", True, False)])
async def test_flow5_a_refused_sign_in_gives_the_link_to_a_manager_only(
        monkeypatch, orgs, manages, linked) -> None:
    """FLOW-5 (task 5244): ``data_fetch`` gives the link of ``api_read``."""
    from acb_common import get_settings
    from acb_skills.write_artifact import artifact_context_scope, bind_artifact_context
    from orchestrator import _maf_mcp

    async def _run(*_a: Any, **_k: Any) -> Any:
        return df.Outcome(None, None, "needs_reconnect", http=HTTPException(
            status_code=409, detail={"code": "needs_reconnect"}))

    monkeypatch.setattr(df, "run_fetch", _run)
    monkeypatch.setattr(get_settings(), "datasets_orgs", "*", raising=False)
    f.flag(monkeypatch)
    monkeypatch.setattr(get_settings(), "api_chat_orgs", "*", raising=False)
    monkeypatch.setattr(get_settings(), "api_reconnect_orgs", orgs, raising=False)
    _bind(monkeypatch)
    token = _maf_mcp._SERVER_ANSWERED.set([False])
    try:
        with artifact_context_scope():
            bind_artifact_context(session_id="t-tool", agent_name="orchestrator")
            out = await _fetch_tool(lambda p: manages or p != "integrations:manage").func(
                connection="zoho_books", op=_OP, args={})
    finally:
        _maf_mcp._SERVER_ANSWERED.reset(token)
    assert ("/integrations?view=apis&connect=zoho_books" in out) is linked
    assert ("an admin must connect Zoho Books again" in out) is not linked


async def test_7_data_fetch_attaches_only_beside_a_gated_api_read(monkeypatch) -> None:
    from acb_common import get_settings
    from orchestrator import _maf_mcp, api_tools, data_tools

    from tests.unit._maf_mcp_fakes import native_agent

    monkeypatch.setattr(get_settings(), "datasets_orgs", "*", raising=False)
    monkeypatch.setattr(_maf_mcp, "_person_present", lambda: True)

    def has(_p: str) -> bool:
        return True

    # No api_read in this run: only data_query.
    bare = native_agent()
    names = await data_tools.attach(bare, org=f.ORG_A, member=f.MEMBER, has=has, fetch=True)
    assert names == ["data_query"]

    # api_read attached with its gate: data_fetch joins the same gate.
    agent = native_agent()
    tools = api_tools.build_tools(api_tools.Binding(org=f.ORG_A, member=f.MEMBER, has=has))
    _maf_mcp.install_api_gate(agent, [_maf_mcp.ApiTool(
        function=tools[2], hints=dict(api_tools.READ_HINTS),
        ops={"zoho_books": frozenset({_OP})})], member_present=True)
    agent.default_options = {**agent.default_options, "tools": [
        *list(agent.default_options.get("tools") or []), *tools]}
    names = await data_tools.attach(agent, org=f.ORG_A, member=f.MEMBER, has=has, fetch=True)
    assert names == ["data_query", "data_fetch"]
    held = {t.name: t for t in agent.default_options["tools"]}
    gated = _maf_mcp._gate_api_tools(agent.middleware)
    assert [g.function for g in gated] == [tools[2], held["data_fetch"]]
    assert gated[1].ops == {"zoho_books": frozenset({_OP})}
    assert len([m for m in agent.middleware if isinstance(m, _maf_mcp.McpPermissionGate)]) == 1

    # fetch False: no data_fetch, also beside a gate.
    other = native_agent()
    assert await data_tools.attach(other, org=f.ORG_A, member=f.MEMBER, has=has) == [
        "data_query"]


def test_7_the_route_module_keeps_one_egress_seam() -> None:
    """``fetch_for`` sends through ``_fetch`` (``api_egress.fetch``) only, and
    the dataset module sends nothing itself."""
    tree = ast.parse(Path(df.__file__).read_text(encoding="utf-8"))
    imported = {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
    imported |= {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    assert not imported & {"httpx", "gateway.outbound_guard", "gateway.connections.api_egress",
                           "gateway.connections.shared_token"}
    calls = {n.func.attr for n in ast.walk(tree)
             if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)}
    assert "fetch_for" in calls and "request_https" not in calls


def test_7_a_refusal_of_the_route_names_no_value() -> None:
    from orchestrator import data_tools

    exc = HTTPException(status_code=502, detail={"code": "upstream_error", "status": 500,
                                                  "message": "password=hunter2"})
    text = data_tools.fetch_refusal_text(df.Outcome(None, None, "upstream_error", http=exc))
    assert "hunter2" not in text and "500" in text


# ── Task 5517: a cancel, and a mail label in the plain host of the row ──────


async def test_5517_a_cancelled_fetch_marks_its_set_failed(monkeypatch) -> None:
    """A member stops the run, or the tool watchdog cancels the walk. The set
    must read ``failed``, so it frees its live slot and its org bytes, and
    the cancel goes on. Mutation: no ``except asyncio.CancelledError`` in
    ``run_fetch`` -> the set stays ``fetching`` -> red."""
    import asyncio

    sets, _wire, _raw = _world(monkeypatch, _pages(INVOICES))

    async def _cancelled(caller: Any, handle: str, rows: Any) -> Any:
        raise asyncio.CancelledError()

    monkeypatch.setattr(store, "append_rows", _cancelled)
    with pytest.raises(asyncio.CancelledError):
        await _fetch()
    assert len(sets.sets) == 1
    assert [one["state"] for one in sets.sets.values()] == ["failed"]


async def test_5517_a_mail_label_in_the_row_host_is_refused_before_the_set_and_the_spend(
        monkeypatch) -> None:
    """The plain API host of the row has a mail label, such as a host that
    the customer chose for a ``host_suffix`` template. The fetch refuses with
    ``mail_source`` before the set, before any limiter spend and before any
    request. Mutation: no ``_mail_row`` in ``fetch_for`` -> a set and a spend
    happen first -> red."""
    sets, wire, raw = _world(monkeypatch, _pages(INVOICES))
    rows = routes.tenant_session.__self__  # the Rows fake of ``f.hermetic``
    rows.put(f.ORG_A, f.credential(api_domain="https://inbox.zohoapis.in"))
    out = await _fetch()
    assert out.http is not None and out.http.detail == {"code": routes.MAIL_SOURCE}
    assert sets.sets == {} and wire.sent == [] and raw.data == {}


# ── 8. DATA-3a: the column types of the projection (task 5415) ──────────────

#: The types that ``list_bills`` gives each of its 13 projected fields.
_BILL_KINDS = {
    "bill_id": "text", "bill_number": "text", "reference_number": "text",
    "vendor_id": "text", "vendor_name": "text", "date": "date", "due_date": "date",
    "status": "text", "total": "money", "balance": "money", "currency_code": "text",
    "branch_name": "text", "location_name": "text",
}


def _bill(i: int) -> dict[str, Any]:
    """One raw Zoho bill. Zoho sends each date as ``YYYY-MM-DD`` text."""
    return {"bill_id": str(7000 + i), "bill_number": f"BILL-{i:04d}",
            "reference_number": f"R{i}", "vendor_id": str(300 + i % 3),
            "vendor_name": f"Vendor {i % 3}", "date": "2026-08-01",
            "due_date": f"2026-{1 + i % 9:02d}-20", "status": "overdue",
            "total": 250.5 + i, "balance": 10.25 * (i % 4), "currency_code": "INR",
            "branch_name": "Pune", "location_name": None, "custom_fields": [{"x": 1}]}


def _bill_page(rows: list[dict[str, Any]]) -> outbound_guard.Answer:
    body = {"code": 0, "message": "success", "bills": rows,
            "page_context": {"has_more_page": False}}
    return outbound_guard.Answer(status_code=200, body=json.dumps(body).encode())


def test_8_list_bills_types_each_projected_field() -> None:
    """Done when of DATA-3a: ``list_bills`` gets a typed column for each
    projected field (§6.1). Mutation: ``columns_of`` ignores
    ``Projection.types`` -> ``date`` reads ``text`` -> red."""
    op = ZOHO_BOOKS.op("list_bills")
    assert [c["name"] for c in df.columns_of(op)] == list(op.projection.fields)
    assert {c["name"]: c["type"] for c in df.columns_of(op)} == _BILL_KINDS


def test_8_an_op_with_no_types_keeps_the_summary_rule() -> None:
    """A projection with no ``types`` gets the types of DATA-2b: the summary
    and the total fields are money, the age date is a date, and each other
    field is text. Mutation: the fallback drops the summary rule -> red."""
    op = ZOHO_BOOKS.op(_OP)
    plain = replace(op, projection=replace(op.projection, types=()))
    kinds = {c["name"]: c["type"] for c in df.columns_of(plain)}
    assert kinds["balance"] == kinds["total"] == "money"
    assert kinds["due_date"] == "date"
    assert {n for n, k in kinds.items() if k == "text"} == (
        set(op.projection.fields) - {"balance", "total", "due_date"})
    # A declared type wins over the rule, and the rest still falls back.
    one = replace(op, projection=replace(op.projection, types=(("date", "date"),)))
    kinds = {c["name"]: c["type"] for c in df.columns_of(one)}
    assert kinds["date"] == "date" and kinds["balance"] == "money"
    assert kinds["customer_name"] == "text"


def test_8_a_declared_type_wins_over_the_summary_rule() -> None:
    """``balance`` is a summary field, so the rule gives ``money``. A declared
    ``number`` on it wins. Mutation: the rule first -> ``money`` -> red."""
    op = ZOHO_BOOKS.op("list_bills")
    assert "balance" in op.summary.fields
    typed = replace(op, projection=replace(op.projection, types=(("balance", "number"),)))
    kinds = {c["name"]: c["type"] for c in df.columns_of(typed)}
    assert kinds["balance"] == "number" and kinds["total"] == "money"


def test_8_a_bcy_field_beside_a_currency_code_has_no_currency_label() -> None:
    """The file of a set labels a ``currency`` column with the code of each
    row (``xlsx_export``). ``bcy_total`` of a sales order is in the base
    currency, and the row keeps ``currency_code``, so its writer type is
    ``number`` and it gets no label. ``total`` stays a currency column."""
    from types import SimpleNamespace

    from acb_skills import spreadsheets

    op = ZOHO_BOOKS.op("list_sales_orders")
    found = SimpleNamespace(columns=df.columns_of(op))
    fields, types = spreadsheets._dataset_fields(found)
    assert spreadsheets._dataset_currency(fields) == "currency_code"
    assert types["bcy_total"] == "number" and types["total"] == "currency"


async def test_8_a_fetch_of_list_bills_lands_typed_columns(monkeypatch) -> None:
    """The set and the answer hold the types. The answer keeps its shape:
    ``columns`` is ``{name: type}``."""
    bills = [_bill(i) for i in range(12)]
    sets, wire, _raw = _world(monkeypatch, [_bill_page(bills)])
    out = await _fetch(op="list_bills")
    assert out.body is not None, (out.refusal, out.code, out.http)
    (handle,) = sets.sets
    assert {c["name"]: c["type"] for c in sets.sets[handle]["columns"]} == _BILL_KINDS
    assert out.body["columns"] == _BILL_KINDS
    assert len(sets.sets[handle]["rows"]) == 12 and len(wire.sent) == 1


def test_8_a_typed_date_column_compiles_as_a_date_in_data_query() -> None:
    """A Zoho date is text in the row. With the type ``date``, a filter and a
    sort on it read the source date cast, so ``2026-08-01`` compares as a day
    and not as text. Without the type, the same filter is refused."""
    from datetime import UTC, datetime

    from acb_common import jsonb_casts
    from acb_common.studio_query import QueryError
    from gateway.datasets import query as dq

    op = ZOHO_BOOKS.op("list_bills")
    compiled = dq.compile_query(df.columns_of(op), {
        "filter": [{"field": "date", "op": "lt", "value": "2026-09-01"}],
        "sort": {"field": "due_date"}})
    names = {v: k for k, v in compiled.params.items() if v in ("date", "due_date")}
    for field in ("date", "due_date"):
        key = f"CAST(:{names[field]} AS text)"
        assert jsonb_casts.date_of("d.row", key, source=True) in compiled.sql, field
    assert datetime(2026, 9, 1, tzinfo=UTC) in compiled.params.values()
    plain = replace(op, projection=replace(op.projection, types=()))
    with pytest.raises(QueryError):
        dq.compile_query(df.columns_of(plain), {
            "filter": [{"field": "date", "op": "lt", "value": "2026-09-01"}]})


# ── 9. The meaning ref (DATA-3a-ref, task 5560, §6.1) ───────────────────────

#: A model text that must never reach a column or the answer.
_MODEL_TEXT = "Amount owed R8-LABEL"
_MODEL_RULE = "Dues means the balance R8-RULE."


def _model_body() -> dict[str, Any]:
    """An approved body: ``balance`` of ``invoices`` with a label, ``total``
    of ``invoices``, and ``customer_name`` of another entity."""
    return {"v": 1,
            "code": {"entities": [{"key": "invoices", "label": "Invoices"}, {"key": "bills"}],
                     "fields": [
                         {"entity": "invoices", "key": "balance", "type": "money",
                          "label": _MODEL_TEXT},
                         {"entity": "invoices", "key": "total", "type": "money"},
                         {"entity": "bills", "key": "customer_name", "type": "text"}]},
            "ai": {}, "admin": {"instructions": [{"text": _MODEL_RULE}]}}


def _approved(version: int = 3, *, untrusted: bool = False) -> Any:
    from gateway.connections import semantic_model as sm

    return sm.ApprovedModel(
        connection_id=str(uuid.uuid4()), version=version, body=_model_body(),
        shape_hash="0" * 64, made_by="admin", approved_role="admin",
        approved_at=None, untrusted_origin=untrusted)


def _model_world(monkeypatch: pytest.MonkeyPatch, *, on: bool = True,
                 model: Any = None, fail: bool = False) -> dict[str, list[Any]]:
    """``CONNECTION_MODEL_ORGS`` on or off, a fake ``tenant_session`` and a
    fake ``read_approved``. Each call lands in the returned lists."""
    import contextlib as _cl

    from acb_common import get_settings
    from gateway import db as gdb
    from gateway.connections import semantic_model as sm

    monkeypatch.setattr(get_settings(), "connection_model_orgs", "*" if on else "",
                        raising=False)
    seen: dict[str, list[Any]] = {"sessions": [], "reads": []}

    @_cl.asynccontextmanager
    async def _session(org: str) -> Any:
        seen["sessions"].append(org)
        yield object()

    async def _read(db: Any, connection_id: Any) -> Any:
        seen["reads"].append(connection_id)
        if fail:
            raise RuntimeError("the database is gone")
        return model

    monkeypatch.setattr(gdb, "tenant_session", _session)
    monkeypatch.setattr(sm, "read_approved", _read)
    return seen


def _no_model_text(value: Any) -> None:
    text = json.dumps(value, default=str)
    assert _MODEL_TEXT not in text and _MODEL_RULE not in text and "Invoices" not in text


async def test_9_an_approved_model_gives_a_matched_column_its_ref_and_nothing_more(
        monkeypatch) -> None:
    """Done when 1 and 5 of DATA-3a-ref. ``balance`` and ``total`` of
    ``invoices`` carry ``ref``. ``customer_name`` is a field of ``bills`` in
    the model, so it has no ref. A column holds ``name``, ``type`` and
    ``ref`` only, and no model text. The answer keeps ``{name: type}``.
    Mutations: the ref copies the label -> red. The match ignores the
    entity -> ``customer_name`` gets a ref -> red."""
    sets, _wire, _raw = _world(monkeypatch, _pages(INVOICES[:10]))
    seen = _model_world(monkeypatch, model=_approved(3))
    out = await _fetch()
    assert out.body is not None, (out.refusal, out.code, out.http)
    assert seen["sessions"] == [f.user().organization_id] and len(seen["reads"]) == 1
    (handle,) = sets.sets
    columns = sets.sets[handle]["columns"]
    refs = {c["name"]: c["ref"] for c in columns if "ref" in c}
    assert refs == {"balance": {"entity": "invoices", "key": "balance", "version": 3},
                    "total": {"entity": "invoices", "key": "total", "version": 3}}
    for column in columns:
        assert set(column) <= {"name", "type", "ref"}, column
        if "ref" in column:
            assert tuple(column["ref"]) == df.REF_KEYS
    _no_model_text(columns)
    # The types do not change, and the answer keeps its shape.
    plain = df.columns_of(ZOHO_BOOKS.op(_OP))
    assert [{k: c[k] for k in ("name", "type")} for c in columns] == plain
    assert out.body["columns"] == {c["name"]: c["type"] for c in plain}
    assert "ref" not in json.dumps(out.body) and "version" not in json.dumps(out.body)
    _no_model_text(out.body)


async def test_9_with_the_flag_off_no_ref_and_no_model_read(monkeypatch) -> None:
    """Done when 3. With ``CONNECTION_MODEL_ORGS`` off for the org, the fetch
    opens no session for the model and calls no ``read_approved``. The types
    stay. Mutation: drop the flag check of ``_approved_model`` -> a session
    opens -> red."""
    sets, _wire, _raw = _world(monkeypatch, _pages(INVOICES[:10]))
    seen = _model_world(monkeypatch, on=False, model=_approved())
    out = await _fetch()
    assert out.body is not None
    assert seen == {"sessions": [], "reads": []}
    (handle,) = sets.sets
    assert sets.sets[handle]["columns"] == df.columns_of(ZOHO_BOOKS.op(_OP))


async def test_9_no_approved_model_and_a_failed_read_give_no_ref(monkeypatch) -> None:
    """``read_approved`` gives None for a draft (D-SEM-11), and a failed read
    gives None too. The fetch lands its rows with no ref."""
    for fail in (False, True):
        sets, _wire, _raw = _world(monkeypatch, _pages(INVOICES[:10]))
        _model_world(monkeypatch, model=None, fail=fail)
        out = await _fetch()
        assert out.body is not None and out.body["rows"] == 10, fail
        (handle,) = sets.sets
        assert all("ref" not in c for c in sets.sets[handle]["columns"]), fail


def test_9_the_fetch_reads_the_approved_model_only() -> None:
    """D-SEM-11: the fetch never reads a draft. ``_approved_model`` calls
    ``read_approved`` and no other read of the writer. Mutation: call
    ``read_model_row`` -> red."""
    src = ast.unparse(ast.parse((_ROOT / "apps/services/gateway/gateway/datasets/fetch.py")
                                .read_text(encoding="utf-8")))
    assert "semantic_model.read_approved(" in src
    for name in ("read_model_row", "read_shape", "read_approved_all", "save_draft"):
        assert name not in src, name


def test_9_with_refs_needs_a_model_an_entity_and_a_match() -> None:
    op = ZOHO_BOOKS.op(_OP)
    plain = df.columns_of(op)
    assert df.with_refs(plain, op, None) == plain
    no_items = replace(op, projection=replace(op.projection, items=""))
    assert df.with_refs(plain, no_items, _approved()) == plain
    other = replace(op, projection=replace(op.projection, items="bills"))
    got = df.with_refs(plain, other, _approved(7))
    assert {c["name"]: c["ref"] for c in got if "ref" in c} == {
        "customer_name": {"entity": "bills", "key": "customer_name", "version": 7}}
    # The input list is not changed.
    assert all("ref" not in c for c in plain)


def test_9_an_untrusted_model_gives_no_ref() -> None:
    """SEM-18b-1 (``datasets.md`` §6.1 "The trust mark"). A model with
    ``untrusted_origin`` true gives no ref, as each other reader of a model
    skips it. A model object with no mark gives no ref too (fail closed).
    The trusted control gives its refs. Mutation: drop the mark check of
    ``with_refs`` -> the untrusted model gives refs -> red."""
    from types import SimpleNamespace

    op = ZOHO_BOOKS.op(_OP)
    plain = df.columns_of(op)
    assert any("ref" in c for c in df.with_refs(plain, op, _approved()))
    assert df.with_refs(plain, op, _approved(untrusted=True)) == plain
    unmarked = SimpleNamespace(body=_model_body(), version=3)
    assert df.with_refs(plain, op, unmarked) == plain


def test_9_each_reader_of_the_columns_reads_the_same_with_refs() -> None:
    """Done when 6. ``data_query`` (``query.fields_of`` and
    ``compile_query``), ``make_document`` (``spreadsheets._dataset_fields``,
    the XLSX and CSV writer types) and the DATA-2g tables (``compile_query``
    with ``list_cap``) read a column with ``ref`` as one with none."""
    from types import SimpleNamespace

    from acb_skills import spreadsheets
    from gateway.datasets import query as dq

    op = ZOHO_BOOKS.op(_OP)
    plain = df.columns_of(op)
    refd = df.with_refs(plain, op, _approved())
    assert any("ref" in c for c in refd)
    assert dq.fields_of(refd) == dq.fields_of(plain)
    q = {"filter": [{"field": "balance", "op": "gt", "value": 1}],
         "group_by": {"field": "customer_name"},
         "measures": [{"op": "sum", "field": "balance"}]}
    a, b = dq.compile_query(refd, q), dq.compile_query(plain, q)
    assert (a.sql, a.params) == (b.sql, b.params)
    rows_q = {"sort": {"field": "balance"}, "limit": 5}
    a = dq.compile_query(refd, rows_q, list_cap=bounds.MAX_TABLE_ROWS)
    b = dq.compile_query(plain, rows_q, list_cap=bounds.MAX_TABLE_ROWS)
    assert (a.sql, a.params) == (b.sql, b.params)
    assert (spreadsheets._dataset_fields(SimpleNamespace(columns=refd))
            == spreadsheets._dataset_fields(SimpleNamespace(columns=plain)))
