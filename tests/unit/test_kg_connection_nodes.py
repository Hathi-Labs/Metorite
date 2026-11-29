"""WS-KG KG-20 — the Books customers as graph nodes, with no database.

Spec: ``project-docs/specs/knowledge_graph.md`` §3.1a, §3.4, §4.1 and the
KG-20 row of §9. Code: ``gateway/kb_entities/graph_connections.py``, the
forms in ``gateway/kb_entities/graph.py`` and the ``connections`` source of
``gateway/retrieval/sources.py``. The R8 half is
``tests/unit/test_kg_connection_nodes_r8.py``.

Mutation table. Each row names a mutation and the test that it breaks.

| # | Mutation | Test that fails |
|---|---|---|
| C1 | the pass runs with the flag off | ``test_the_flag_off_reads_nothing_and_calls_nothing`` |
| C2 | the read goes on after the share | ``test_a_refusal_stops_the_read_and_the_pass_is_partial`` |
| C3 | a wrong answer reads as the last page | ``test_a_wrong_answer_is_partial`` |
| C4 | the page cap is gone | ``test_the_page_cap_stops_the_read`` |
| C5 | a vendor makes a node | ``test_the_keys_of_a_customer`` |
| C6 | a shared key links | ``test_a_key_that_five_records_hold_links_nothing`` |
| C7 | the module reaches the network by itself | ``test_the_pass_has_one_door`` |
| C8 | ``org_read`` gets a session that stays open | ``test_short_reads_close_each_session`` |
"""

from __future__ import annotations

import ast
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("gateway.kb_entities.graph_connections", reason="gateway not installed")

from gateway.connections import api_egress
from gateway.kb_entities import graph
from gateway.kb_entities import graph_connections as gc

_ROOT = Path(__file__).resolve().parents[2]
_MODULE = _ROOT / "apps/services/gateway/gateway/kb_entities/graph_connections.py"

INDIA = graph.DefaultCode("91", 10)


def _contact(cid: Any, *, kind: str = "customer", **fields: Any) -> dict[str, Any]:
    return {"contact_id": cid, "contact_type": kind, "contact_name": "Name", **fields}


def _page(contacts: list[dict[str, Any]], more: Any) -> dict[str, Any]:
    return {"connection": "zoho_books", "op": "list_contacts", "status": 200,
            "data": {"code": 0, "contacts": contacts,
                     "page_context": {"page": 1, "has_more_page": more}}}


def _reads(monkeypatch: Any, answers: list[Any]) -> list[int]:
    """Replace the one door with a list of answers. Each one is a page or an
    exception. Answers the pages asked."""
    asked: list[int] = []

    async def fake(org: str, page: int) -> dict[str, Any]:
        asked.append(page)
        answer = answers.pop(0)
        if isinstance(answer, BaseException):
            raise answer
        return answer

    monkeypatch.setattr(gc, "_org_read", fake)
    return asked


# ── The keys ────────────────────────────────────────────────────────────────


def test_the_keys_of_a_customer() -> None:
    record, keys = gc.record_keys(_contact(
        "4600001", email=" Buyer@Acme.Example ", website="https://www.acme.example/about",
        phone="098765 43210", mobile="+44 20 7946 0000"), INDIA)
    assert record == "4600001"
    assert keys == {
        ("address", "buyer@acme.example"), ("domain", "acme.example"),
        ("phone", "919876543210"), ("phone", "442079460000")}
    # A vendor, a bad id and no id make no node.
    assert gc.record_keys(_contact("1", kind="vendor", email="v@x.example"), INDIA) is None
    assert gc.record_keys(_contact("1; drop", email="v@x.example"), INDIA) is None
    assert gc.record_keys({"contact_type": "customer"}, INDIA) is None
    assert gc.record_keys(_contact(True), INDIA) is None
    assert gc.record_keys("not a dict", INDIA) is None


def test_a_free_mail_domain_and_a_bad_address_give_no_domain() -> None:
    _, keys = gc.record_keys(_contact("7", email="someone@gmail.com", website="gmail.com"),
                             None)
    assert keys == {("address", "someone@gmail.com")}
    _, keys = gc.record_keys(_contact("8", email="@nobody", phone="12"), None)
    assert keys == set()


def test_the_python_twins_follow_the_sql_rules() -> None:
    assert graph.address_key("  A@B.C ") == "a@b.c"
    assert graph.address_key("a@") == "" and graph.address_key(None) == ""
    assert graph.domain_key("a@mail.acme.example") == "mail.acme.example"
    assert graph.domain_key("a@localhost") == ""
    assert graph.website_key("HTTP://WWW.Acme.Example:8080/x?y") == "acme.example"
    assert graph.website_key("acme.example/path") == "acme.example"


def test_a_key_that_five_records_hold_links_nothing() -> None:
    keys = {str(i): {("phone", "911234567890"), ("address", f"p{i}@acme.example")}
            for i in range(graph.SHARED_KEY_MIN)}
    keys["9"] = {("phone", "919999999999")}
    out = gc.shared_dropped(keys)
    assert ("0", "phone", "911234567890") not in out
    assert ("0", "address", "p0@acme.example") in out
    assert ("9", "phone", "919999999999") in out
    # Four holders still link (AMBIGUOUS in the form).
    four = {k: v for k, v in keys.items() if k != "4"}
    assert ("0", "phone", "911234567890") in gc.shared_dropped(four)


# ── The read ────────────────────────────────────────────────────────────────


async def test_a_full_read_follows_has_more_page(monkeypatch) -> None:
    asked = _reads(monkeypatch, [
        _page([_contact("1", email="a@acme.example")], True),
        _page([_contact("2", email="b@acme.example"),
               _contact("3", kind="vendor", email="c@acme.example")], False),
    ])
    keys, result = await gc.read_customers("org", None)
    assert asked == [1, 2]
    assert result.full and result.stopped is None and result.pages == 2
    assert set(keys) == {"1", "2"}


@pytest.mark.parametrize("code", ["org_read_share", "rate_limit", "daily_budget",
                                  "limiter_unavailable", "operations_changed"])
async def test_a_refusal_stops_the_read_and_the_pass_is_partial(monkeypatch, code) -> None:
    asked = _reads(monkeypatch, [
        _page([_contact("1", email="a@acme.example")], True),
        api_egress.Refused(429, code),
        _page([_contact("2")], False),
    ])
    keys, result = await gc.read_customers("org", None)
    assert asked == [1, 2], "the read stops at the refusal"
    assert not result.full and result.stopped == code
    assert set(keys) == {"1"}


async def test_an_error_stops_the_read(monkeypatch) -> None:
    _reads(monkeypatch, [RuntimeError("boom")])
    keys, result = await gc.read_customers("org", None)
    assert keys == {} and not result.full and result.stopped == "RuntimeError"


@pytest.mark.parametrize("answer", [
    {"data": {"contacts": "x", "page_context": {"has_more_page": False}}},
    {"data": {"contacts": [], "page_context": {}}},
    {"data": {"contacts": [], "page_context": {"has_more_page": "no"}}},
    {"data": []},
    None,
])
async def test_a_wrong_answer_is_partial(monkeypatch, answer) -> None:
    _reads(monkeypatch, [answer])
    _, result = await gc.read_customers("org", None)
    assert not result.full and result.stopped == "bad_answer"


async def test_the_page_cap_stops_the_read(monkeypatch) -> None:
    monkeypatch.setattr(gc, "MAX_PAGES_PER_NIGHT", 3)
    asked = _reads(monkeypatch, [_page([], True) for _ in range(5)])
    _, result = await gc.read_customers("org", None)
    assert asked == [1, 2, 3] and not result.full and result.stopped == "page_cap"


async def test_the_time_cap_stops_the_read(monkeypatch) -> None:
    ticks = iter([0.0, 1.0, gc.PASS_SECONDS + 1])
    asked = _reads(monkeypatch, [_page([], True) for _ in range(5)])
    _, result = await gc.read_customers("org", None, clock=lambda: next(ticks))
    assert asked == [1] and not result.full and result.stopped == "time"


# ── The pass ────────────────────────────────────────────────────────────────


async def test_the_flag_off_reads_nothing_and_calls_nothing(monkeypatch) -> None:
    from acb_common import get_settings

    settings = get_settings()
    monkeypatch.setattr(settings, "graph_sweep_orgs", "*", raising=False)
    monkeypatch.setattr(settings, "api_connections_orgs", "*", raising=False)
    monkeypatch.setattr(settings, "graph_connection_orgs", "", raising=False)

    @asynccontextmanager
    async def no_session(*a: Any, **k: Any) -> Any:
        raise AssertionError("no session may open")
        yield

    asked = _reads(monkeypatch, [])
    monkeypatch.setattr(gc, "tenant_session", no_session)
    result = await gc.run_pass("0b0e8c1e-5c7a-4f6e-9a35-c3d0c0de3a01")
    assert result.stopped == "flag_off" and asked == []
    assert not gc.connection_allowed("0b0e8c1e-5c7a-4f6e-9a35-c3d0c0de3a01")
    monkeypatch.setattr(settings, "graph_connection_orgs", "*", raising=False)
    assert gc.pass_allowed("0b0e8c1e-5c7a-4f6e-9a35-c3d0c0de3a01")
    for name in ("graph_sweep_orgs", "api_connections_orgs"):
        monkeypatch.setattr(settings, name, "", raising=False)
        assert not gc.pass_allowed("0b0e8c1e-5c7a-4f6e-9a35-c3d0c0de3a01"), name
        monkeypatch.setattr(settings, name, "*", raising=False)


async def test_short_reads_close_each_session(monkeypatch) -> None:
    """Each statement of ``org_read`` runs in its own session, which is
    closed when ``execute`` returns. So no session is open during a fetch."""
    opened: list[str] = []
    state = {"open": 0}

    class _Db:
        async def execute(self, statement: Any, params: Any = None) -> str:
            assert state["open"] == 1
            return f"answer:{statement}"

    @asynccontextmanager
    async def session(org: str) -> Any:
        opened.append(org)
        state["open"] += 1
        try:
            yield _Db()
        finally:
            state["open"] -= 1

    monkeypatch.setattr(gc, "tenant_session", session)
    reads = gc._ShortReads("org-a")
    assert await reads.execute("S1") == "answer:S1"
    assert state["open"] == 0
    assert await reads.execute("S2", {"x": 1}) == "answer:S2"
    assert opened == ["org-a", "org-a"] and state["open"] == 0


# ── The door and the store ──────────────────────────────────────────────────


def _imports(path: Path) -> set[str]:
    found: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            found.update(a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom):
            base = node.module or ""
            found.add(base)
            found.update(f"{base}.{a.name}" for a in node.names)
    return found


def test_the_pass_has_one_door() -> None:
    """The module reaches the outside only through ``org_read``. It imports
    no HTTP client, no guard and no egress step of its own."""
    imports = _imports(_MODULE)
    for banned in ("httpx", "requests", "aiohttp", "gateway.outbound_guard",
                   "gateway.connections.api_egress.fetch", "acb_skills.integrations"):
        assert not any(i == banned or i.startswith(banned + ".") for i in imports), banned
    source = _MODULE.read_text(encoding="utf-8")
    assert "api_org_read.org_read(" in source
    assert "outbound_guard" not in source and "request_https" not in source


def test_the_pass_writes_through_the_one_graph_writer() -> None:
    """No string of the module names the edge table, so its one INSERT stays
    ``graph._write_edges``, and no row of the pass holds a label."""
    for node in ast.walk(ast.parse(_MODULE.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            assert "INSERT INTO" not in node.value.upper(), node.value
            assert "DELETE FROM" not in node.value.upper(), node.value
    insert = graph._INSERT_EDGES_SQL
    assert "label" not in insert.split("SELECT")[0]


def test_split_node() -> None:
    cid = "0b0e8c1e-5c7a-4f6e-9a35-c3d0c0de3a01"
    assert gc.split_node(f"{cid}:4600001") == (cid, "4600001")
    assert gc.split_node(f"{cid.upper()}:4600001") == (cid, "4600001")
    for bad in ("x:1", f"{cid}:", f"{cid}:a b", cid, ""):
        assert gc.split_node(bad) is None, bad


def test_the_job_is_detached_and_own_rows() -> None:
    from gateway.jobs import worker

    entry = worker._HANDLERS[gc.CONNECTION_KIND]
    assert entry.mode == "detached" and entry.effect == "own_rows"
    assert entry.idempotent is False
    assert gc.seed in worker.seed_hooks


async def test_the_open_reader_is_closed_with_the_flag_off(monkeypatch) -> None:
    from acb_common import get_settings

    from tests.unit import _api_call_fakes as f

    monkeypatch.setattr(get_settings(), "graph_connection_orgs", "", raising=False)
    monkeypatch.setattr(get_settings(), "api_connections_orgs", "*", raising=False)
    cid = "0b0e8c1e-5c7a-4f6e-9a35-c3d0c0de3a01"
    assert await gc.open_records(f.user(), [f"{cid}:1"]) == []
    from gateway.retrieval.sources import REGISTRY

    assert REGISTRY["connections"].reaches(f.user()) is False
