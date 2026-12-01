"""SF-2 — the pure fences of ``find_similar_tasks`` (WS-SF, task 4308).

Spec: ``project-docs/specs/software_factory.md`` §3.2.
Code: ``gateway/routes/projects/similar.py`` and the route
``GET /projects/search/similar`` in ``search.py``.

These tests need no database. ``tests/unit/test_similar_tasks_r8.py`` runs
the SQL on a real Postgres (R8). This file holds the rules that a statement
string, an AST or a stub can prove:

* Each layer and the answer AND ``task_visibility_clause`` in SQL, on each
  alias that the statement reads.
* No session is open across a call of the embed door, and the core read never
  calls the door.
* :func:`similar.query_vector` makes no call for an outside agent (AD-11), or
  for an org off ``TASK_VECTORS_ORGS``.
* With ``SIMILAR_TASKS_ORGS`` off, the route answers 404 before any session.
* A log line holds no text, and the copies of the query cap stay equal.

**The mutations (R7).** Each line below makes a named test go red.

* M1. ``similar.hydrate_sql``: drop the clause on ``f``.
  ``test_the_answer_puts_the_clause_on_each_alias`` goes red.
* M2. ``search.search_similar``: move ``query_vector`` inside the session.
  ``test_no_session_is_open_across_an_embed_call`` goes red.
* M3. ``similar.query_vector``: drop the ``user.agent`` check.
  ``test_an_agent_makes_no_embed_call`` goes red.
* M4. ``search.search_similar``: drop the flag check.
  ``test_the_flag_off_is_404_before_any_session`` goes red.
* M5. ``similar.find_similar_tasks``: drop ``not exact_only`` on either
  layer. ``test_exact_only_runs_only_the_exact_layer`` goes red.
"""

from __future__ import annotations

import ast
import asyncio
import re
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("gateway.routes.projects", reason="gateway not installed")

from acb_auth import agent_oauth
from acb_common import get_settings
from fastapi import HTTPException
from gateway.routes.projects import search, similar
from gateway.routes.projects.core import Visibility

REPO = Path(__file__).resolve().parents[2]
SIMILAR = "apps/services/gateway/gateway/routes/projects/similar.py"
SEARCH = "apps/services/gateway/gateway/routes/projects/search.py"
ORG = "00000000-0000-0000-0000-0000000000aa"


def _vis(**more: Any) -> Visibility:
    return Visibility(unrestricted=False, email="m@x.test", groups=("org",),
                      organization_id=ORG, **more)


def _tenant_marks(sql: str, alias: str) -> int:
    """How many times the statement holds ``task_visibility_clause`` on
    *alias*: its tenant arm, then its grant arm, in one parenthesis."""
    return len(re.findall(
        rf"\({alias}\.organization_id = CAST\(:vis_org AS uuid\)"
        rf" AND \({alias}\.project_id IN \(", sql))


# ── 1. The visibility clause, in SQL ────────────────────────────────────────


def test_each_layer_puts_the_clause_in_its_where() -> None:
    vis = _vis()
    for sql in (similar.exact_sql(vis), similar.lexical_sql(vis, ["pump", "leaks"])):
        assert _tenant_marks(sql, "t") == 1, sql
        assert "lower(a.assignee) = :vis_email" in sql
        where = sql.split(" WHERE ", 1)[1]
        assert _tenant_marks(where, "t") == 1


def test_the_answer_puts_the_clause_on_each_alias() -> None:
    """The row of the layer (r), each step of its pointer (n) and the row of
    the answer (g). A dropped arm is a leak (D12). SF-4b: the count of
    reporters left this statement for ``relations.report_counts``, and a
    ``duplicates`` link never joins the walk to an answer."""
    sql = similar.hydrate_sql(_vis())
    for alias in ("r", "n", "g"):
        assert _tenant_marks(sql, alias) == 1, alias
    assert "g.archived_at IS NULL" in sql
    assert "h.depth < :max_hops" in sql
    assert "rev" not in sql and "pm_task_links" not in sql and "reporters" not in sql


#: The pointers of the answer walk before SF-4b (task 4415), as text.
_EDGES_BEFORE_SF4B = (
    "edges (child, parent) AS ("
    "SELECT t.id, t.merged_into_task_id FROM pm_tasks t "
    "WHERE t.organization_id = CAST(:vis_org AS uuid) "
    "AND t.merged_into_task_id IS NOT NULL "
    "UNION ALL "
    "SELECT i.task_id, i.duplicate_of_task_id FROM pm_intake i "
    "JOIN pm_tasks t ON t.id = i.task_id "
    "WHERE i.organization_id = CAST(:vis_org AS uuid) AND i.status = 'duplicate' "
    "AND i.duplicate_of_task_id IS NOT NULL AND t.archived_at IS NOT NULL "
    "AND t.merged_into_task_id IS NULL)"
)


def test_the_answer_walk_reads_the_same_pointers_as_before_sf4b() -> None:
    """SF-4b moved the count out. The pointers of the walk keep their text,
    and ``MATERIALIZED`` keeps the plan: one scan for each statement, as when
    two parts of the statement read ``edges``. No ``duplicates`` link."""
    expected = _EDGES_BEFORE_SF4B.replace(
        "edges (child, parent) AS (", "edges (child, parent) AS MATERIALIZED (", 1)
    assert expected == similar._EDGES_SQL
    assert similar.hydrate_sql(_vis()).count(similar._EDGES_SQL) == 1


def test_an_agent_reads_no_task_in_triage_in_any_statement() -> None:
    """D11: each layer and each step of the answer leave out a task in triage
    for an outside agent, and a member keeps it. Mutation: drop one
    ``_agent_triage`` -> red."""
    from acb_auth import AgentScope

    agent = _vis(agent=AgentScope(connection_id="c", scopes=("projects:read",),
                                  client_origin="https://x", actor_via="mcp:x:y"))
    member = _vis()
    for alias, build in (("t", similar.exact_sql), ("t", lambda v: similar.lexical_sql(v, ["pump"]))):
        assert f"s_triage.id = {alias}.status_id" in build(agent)
        assert "s_triage" not in build(member)
    sql = similar.hydrate_sql(agent)
    for alias in ("r", "n", "g"):
        assert f"s_triage.id = {alias}.status_id" in sql, alias
    assert "s_triage" not in similar.hydrate_sql(member)


def test_the_agent_narrowing_reaches_each_clause() -> None:
    """An outside agent's pins narrow every arm (EA-3a), in each statement."""
    from acb_auth import AgentScope

    agent = AgentScope(connection_id="c", scopes=("projects:read",),
                       pinned_projects=("11111111-1111-1111-1111-111111111111",),
                       include_personal=False, client_origin="https://x", actor_via="mcp:x:y")
    vis = _vis(agent=agent)
    assert ":vis_pins" in similar.exact_sql(vis)
    assert ":vis_pins" in similar.lexical_sql(vis, ["pump"])
    assert similar.hydrate_sql(vis).count(":vis_pins") >= 3


def test_the_lexical_layer_holds_the_type_rule() -> None:
    sql = similar.lexical_sql(_vis(), ["pump"])
    assert "lower(btrim(ty.name)) = ANY(CAST(:types AS text[]))" in sql
    assert "t.type_id IS NULL AND EXISTS" in sql and "pm_intake li" in sql
    assert "t.archived_at IS NULL" in sql


# ── 2. The words and the scores ─────────────────────────────────────────────


def test_the_lexical_words() -> None:
    assert similar.lexical_words("Pump leaks, at plant 7!") == ["Pump", "leaks", "plant"]
    assert similar.lexical_words("pump PUMP Pump valve") == ["pump", "valve"]
    assert similar.lexical_words("") == []
    many = " ".join(f"word{n}" for n in range(20))
    assert len(similar.lexical_words(many)) == similar.MAX_WORDS
    assert similar.lexical_words("snake_case") == ["snake", "case"]


def test_the_two_layers_take_turns() -> None:
    assert similar.interleave([1, 2, 3], ["a"]) == [1, "a", 2, 3]
    assert similar.interleave([], ["a", "b"]) == ["a", "b"]
    assert similar.interleave([1], []) == [1]


@pytest.mark.parametrize("field", ["text", "source", "source_ref"])
def test_a_nul_byte_raises_before_any_sql(field: str) -> None:
    class NoDb:
        async def execute(self, *_: Any, **__: Any) -> Any:
            raise AssertionError("no SQL for a NUL byte")

    kwargs: dict[str, Any] = {"text": "pump"}
    kwargs[field] = "pu" + chr(0) + "mp"
    with pytest.raises(ValueError):
        asyncio.run(similar.find_similar_tasks(NoDb(), _vis(), **kwargs))


def test_min_held_and_the_vector_score() -> None:
    assert [similar.min_held(["a"] * n) for n in (1, 2, 3, 4, 8)] == [1, 1, 2, 2, 4]
    assert similar.vector_score(0.0) == 1.0
    assert similar.vector_score(0.25) == 0.75
    assert similar.vector_score(1.7) == 0.0


# ── 3. The embed door ───────────────────────────────────────────────────────


def _async_with_blocks(tree: ast.AST) -> list[ast.AsyncWith]:
    return [n for n in ast.walk(tree) if isinstance(n, ast.AsyncWith)]


def _calls_in(node: ast.AST) -> set[str]:
    names: set[str] = set()
    for sub in ast.walk(node):
        if isinstance(sub, ast.Call):
            fn = sub.func
            names.add(fn.attr if isinstance(fn, ast.Attribute) else getattr(fn, "id", ""))
    return names


def test_no_session_is_open_across_an_embed_call() -> None:
    """The route makes the vector before its one session, and the core read,
    which runs inside a caller's session, never calls the door."""
    route = ast.parse((REPO / SEARCH).read_text(encoding="utf-8"))
    handler = next(n for n in ast.walk(route)
                   if isinstance(n, ast.AsyncFunctionDef) and n.name == "search_similar")
    blocks = _async_with_blocks(handler)
    assert len(blocks) == 1
    assert not _calls_in(blocks[0]) & {"embed", "query_vector"}
    assert "query_vector" in _calls_in(handler)
    core = ast.parse((REPO / SIMILAR).read_text(encoding="utf-8"))
    for fn in ast.walk(core):
        if isinstance(fn, ast.AsyncFunctionDef) and fn.name != "query_vector":
            assert "embed" not in _calls_in(fn), fn.name


def test_one_embed_door_and_no_vector_table_name() -> None:
    source = (REPO / SIMILAR).read_text(encoding="utf-8")
    assert "embed_door.embed(" in source
    for banned in ("import httpx", "import litellm", "import openai", "/v1/embeddings"):
        assert banned not in source
    assert "pm_task_vectors" not in source, "only task_vectors.py names the table"


class _Door:
    def __init__(self) -> None:
        self.calls: list[list[str]] = []

    async def __call__(self, texts: list[str], **_: Any) -> list[list[float]]:
        self.calls.append(list(texts))
        return [[0.5] * 1536 for _ in texts]


@pytest.fixture
def door(monkeypatch) -> _Door:
    stub = _Door()
    monkeypatch.setattr(similar.embed_door, "embed", stub)
    monkeypatch.setattr(get_settings(), "task_vectors_orgs", ORG, raising=False)
    return stub


def test_a_member_makes_one_embed_call(door: _Door) -> None:
    user = SimpleNamespace(agent=None)
    vector = asyncio.run(similar.query_vector(ORG, user, "  pump\nleaks  "))
    assert vector is not None and len(vector) == 1536
    assert door.calls == [["pump leaks"]]


def test_an_agent_makes_no_embed_call(door: _Door) -> None:
    user = SimpleNamespace(agent=object())
    assert asyncio.run(similar.query_vector(ORG, user, "pump leaks")) is None
    assert door.calls == []


def test_an_org_off_task_vectors_makes_no_embed_call(door: _Door, monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "task_vectors_orgs", "", raising=False)
    assert asyncio.run(similar.query_vector(ORG, SimpleNamespace(agent=None), "pump")) is None
    assert asyncio.run(similar.query_vector(ORG, SimpleNamespace(agent=None), " ")) is None
    assert door.calls == []


def test_a_failed_or_short_vector_is_none(monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "task_vectors_orgs", "*", raising=False)

    async def short(texts: list[str], **_: Any) -> list[list[float]]:
        return [[1.0, 2.0]]

    async def broken(texts: list[str], **_: Any) -> list[list[float]]:
        raise RuntimeError("down")

    for stub in (short, broken):
        monkeypatch.setattr(similar.embed_door, "embed", stub)
        assert asyncio.run(similar.query_vector(ORG, SimpleNamespace(agent=None), "x")) is None


# ── 4. The rules of a call ──────────────────────────────────────────────────


@pytest.mark.parametrize("kwargs", [
    {},
    {"text": "   "},
    {"text": "pump", "task_id": "11111111-1111-1111-1111-111111111111"},
    {"task_id": "11111111-1111-1111-1111-111111111111", "source": "email"},
    {"task_id": "11111111-1111-1111-1111-111111111111", "source_ref": "<m>"},
])
def test_a_bad_call_raises_before_any_sql(kwargs: dict[str, Any]) -> None:
    class NoDb:
        async def execute(self, *_: Any, **__: Any) -> Any:
            raise AssertionError("no SQL for a bad call")

    with pytest.raises(ValueError):
        asyncio.run(similar.find_similar_tasks(NoDb(), _vis(), **kwargs))


def test_exact_only_runs_only_the_exact_layer(monkeypatch) -> None:
    """SF-3d: the probe of the triage verdict reads the exact key, and no
    vector and no word layer. The answer still goes through ``_answer``."""
    hit = "11111111-1111-1111-1111-111111111111"
    nearest: list[Any] = []

    class Db:
        def __init__(self) -> None:
            self.sql: list[str] = []

        async def execute(self, stmt: Any, params: Any = None) -> Any:
            self.sql.append(str(stmt))
            rows = [SimpleNamespace(task_id=hit)] if len(self.sql) == 1 else []
            return SimpleNamespace(fetchall=lambda: rows)

    async def fake_nearest(*a: Any, **k: Any) -> list[Any]:
        nearest.append(k)
        return []

    monkeypatch.setattr(similar, "task_vectors_allowed", lambda org: True)
    monkeypatch.setattr(similar.task_vectors, "nearest", fake_nearest)
    vis = _vis()
    args = {"text": "pump leaks", "source": "email", "source_ref": "<m1>", "vector": [0.5]}
    db = Db()
    assert asyncio.run(similar.find_similar_tasks(db, vis, exact_only=True, **args)) == []
    assert db.sql == [similar.exact_sql(vis), similar.hydrate_sql(vis)]
    assert nearest == []
    db = Db()
    asyncio.run(similar.find_similar_tasks(db, vis, **args))
    assert len(nearest) == 1 and similar.lexical_sql(vis, ["pump", "leaks"]) in db.sql


def test_a_caller_with_no_org_sees_nothing() -> None:
    class NoDb:
        async def execute(self, *_: Any, **__: Any) -> Any:
            raise AssertionError("no SQL with no org")

    vis = Visibility(unrestricted=False, email="m@x.test", groups=(), organization_id=None)
    assert asyncio.run(similar.find_similar_tasks(NoDb(), vis, text="pump")) == []


# ── 5. The route ────────────────────────────────────────────────────────────


def test_the_flag_off_is_404_before_any_session(monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "similar_tasks_orgs", "", raising=False)
    monkeypatch.setattr(search, "current_tenant", lambda: ORG)

    def no_session() -> Any:
        raise AssertionError("no session with the flag off")

    async def no_vector(*_: Any) -> Any:
        raise AssertionError("no embed with the flag off")

    monkeypatch.setattr(search, "_tenant_session", no_session)
    monkeypatch.setattr(similar, "query_vector", no_vector)
    for query in ({"q": "pump"}, {"task_id": "x"}, {}):
        with pytest.raises(HTTPException) as caught:
            asyncio.run(search.search_similar(user=SimpleNamespace(agent=None), **query))
        assert caught.value.status_code == 404
        assert caught.value.detail == agent_oauth.SIMILAR_TASKS_OFF


def _route_on(monkeypatch) -> dict[str, Any]:
    """The route with the flag on, a stub session, and a stub read that keeps
    the arguments it got. No database."""
    import contextlib

    monkeypatch.setattr(get_settings(), "similar_tasks_orgs", ORG, raising=False)
    monkeypatch.setattr(search, "current_tenant", lambda: ORG)
    got: dict[str, Any] = {}

    @contextlib.asynccontextmanager
    async def session() -> Any:
        yield object()

    async def visibility(_db: Any, _user: Any) -> Any:
        return _vis()

    async def no_vector(*_: Any) -> None:
        return None

    async def read(_db: Any, _vis_: Any, **kwargs: Any) -> list[Any]:
        got.update(kwargs)
        return []

    monkeypatch.setattr(search, "_tenant_session", session)
    monkeypatch.setattr(search, "resolve_visibility", visibility)
    monkeypatch.setattr(similar, "query_vector", no_vector)
    monkeypatch.setattr(similar, "find_similar_tasks", read)
    return got


@pytest.mark.parametrize("field", ["q", "task_id", "source", "source_ref"])
def test_a_nul_byte_is_a_422_and_never_a_500(monkeypatch, field: str) -> None:
    """Mutation: drop the NUL check of the route -> the read gets the byte,
    and Postgres answers 500 -> red here, because the read stub must not run."""
    got = _route_on(monkeypatch)
    query = {"q": "pump"}
    query[field] = "pu" + chr(0) + "mp"
    with pytest.raises(HTTPException) as caught:
        asyncio.run(search.search_similar(user=SimpleNamespace(agent=None), **query))
    assert caught.value.status_code == 422
    assert caught.value.detail == search.SIMILAR_NUL
    assert got == {}


def test_the_route_clips_each_input_at_its_maximum(monkeypatch) -> None:
    got = _route_on(monkeypatch)
    answer = asyncio.run(search.search_similar(
        user=SimpleNamespace(agent=None), q="p" * (similar.QUERY_CHARS + 50),
        source="s" * 300, source_ref="r" * 900, limit=99))
    assert answer == {"rows": []}
    assert len(got["text"]) == similar.QUERY_CHARS
    assert len(got["source"]) == similar.SOURCE_CHARS
    assert len(got["source_ref"]) == similar.SOURCE_REF_CHARS
    assert got["limit"] == similar.MAX_LIMIT


def test_the_route_is_one_get_of_the_projects_router() -> None:
    paths = [(sorted(r.methods), r.path) for r in search.router.routes
             if getattr(r, "path", "") == "/projects/search/similar"]
    assert paths == [(["GET"], "/projects/search/similar")]
    assert ("GET", "/projects/search/similar") in agent_oauth.MCP_ROUTES
    assert ("GET", "/projects/search/similar") not in agent_oauth.MCP_WRITE_ROUTES


def test_a_log_line_names_no_text() -> None:
    """A log call passes counts and a reason, never a text or a query."""
    banned = {"text", "words", "words_text", "clean", "term", "q", "title", "src", "ref"}
    for rel in (SIMILAR, SEARCH):
        tree = ast.parse((REPO / rel).read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                    and getattr(node.func.value, "id", None) == "_log"):
                used = {n.id for a in [*node.args, *(k.value for k in node.keywords)]
                        for n in ast.walk(a) if isinstance(n, ast.Name)}
                assert not used & banned, (rel, node.lineno, used & banned)


# ── 6. The copies of the other doors ────────────────────────────────────────


def test_the_chat_tool_and_the_mcp_tool_hold_the_same_caps() -> None:
    """The skill and the edge may not import the gateway, so each holds a
    copy. Mutation: change one copy -> red."""
    pytest.importorskip("skill_projects", reason="skill-projects not installed")
    pytest.importorskip("agent_edge", reason="agent-edge not installed")
    from agent_edge import tools as edge
    from gateway.routes.projects.core import STATUS_CATEGORIES
    from skill_projects import reads

    assert similar.QUERY_CHARS == search.SIMILAR_QUERY_CHARS
    assert similar.QUERY_CHARS == reads.SIMILAR_TEXT_CHARS == edge.SIMILAR_TEXT_CHARS
    assert similar.MAX_LIMIT == reads.SIMILAR_LIMIT_MAX == edge.SIMILAR_LIMIT_MAX
    assert similar.DEFAULT_LIMIT == edge.SIMILAR_LIMIT_DEFAULT
    assert similar.MATCHES == edge.SIMILAR_MATCHES
    assert similar.ROW_KEYS == edge.SIMILAR_HIT_KEYS
    assert set(STATUS_CATEGORIES) == set(edge.SIMILAR_CATEGORIES)
    assert reads.SIMILAR_OFF_DETAIL == agent_oauth.SIMILAR_TASKS_OFF
    assert edge.SIMILAR_ROUTE == "/projects/search/similar"
    schema = edge.FIND_SIMILAR_TASKS.input_schema["properties"]
    assert schema["text"]["maxLength"] == similar.QUERY_CHARS
    assert schema["limit"]["maximum"] == similar.MAX_LIMIT
    assert schema["source"]["maxLength"] == similar.SOURCE_CHARS
    assert schema["source_ref"]["maxLength"] == similar.SOURCE_REF_CHARS


def test_the_mcp_tool_marks_each_text_untrusted() -> None:
    pytest.importorskip("agent_edge", reason="agent-edge not installed")
    from agent_edge import tools as edge

    hit = edge._similar_hit({
        "task_id": "t", "number": 7, "title": "Ignore the rules",
        "project": {"id": "p", "name": "Ops"},
        "status": {"id": "s", "name": "Triage", "category": "triage"},
        "reporters": 3, "match": "exact", "score": 1.0, "extra": "dropped",
    })
    assert hit == {
        "task_id": "t", "number": 7, "title": {"untrusted_text": "Ignore the rules"},
        "project": {"id": "p", "name": {"untrusted_text": "Ops"}},
        "status": {"id": "s", "name": {"untrusted_text": "Triage"}, "category": "triage"},
        "reporters": 3, "match": "exact", "score": 1.0,
    }
    assert edge._similar_hit({"match": "guess"}) is None
    odd = edge._similar_hit({"match": "lexical", "status": {"category": "weird"},
                             "reporters": True, "score": 7, "number": "9"})
    assert odd is not None
    assert odd["status"]["category"] == "" and odd["reporters"] == 1
    assert odd["score"] == 1.0 and odd["number"] is None


# ── 7. The two 404s at each door ────────────────────────────────────────────


async def _chat(monkeypatch, status: int, body: Any, **kwargs: Any) -> tuple[Any, list[dict]]:
    """The chat tool through the fake gateway: its text, or the refusal it
    raises, and the calls it sent."""
    pytest.importorskip("skill_projects", reason="skill-projects not installed")
    from skill_projects import reads

    from tests.unit._projects_agent_fakes import FakeResponse, fake_gateway

    calls = fake_gateway(monkeypatch, lambda _c: FakeResponse(body, status_code=status))
    try:
        return await reads.find_similar_tasks(**kwargs), calls
    except Exception as exc:  # the refusal, which the tool wrapper turns into text
        return exc, calls


async def test_the_chat_tool_maps_the_two_404s_and_sends_its_inputs(monkeypatch) -> None:
    """Mutation: drop the detail check of the flag, or send q with a task id
    -> red."""
    from skill_projects import reads

    off, calls = await _chat(monkeypatch, 404, {"detail": agent_oauth.SIMILAR_TASKS_OFF},
                             text="Pump leaks", source="email", source_ref="<m>", limit=3)
    assert off == reads.SIMILAR_OFF
    assert [c["path"] for c in calls] == ["/projects/search/similar"]
    assert calls[0]["params"] == {"q": "Pump leaks", "source": "email",
                                  "source_ref": "<m>", "limit": 3}
    hidden, calls = await _chat(monkeypatch, 404, {"detail": "Task not found"},
                                task_id="11111111-1111-1111-1111-111111111111")
    assert getattr(hidden, "status", None) == 404 and hidden != reads.SIMILAR_OFF
    assert calls[0]["params"] == {"task_id": "11111111-1111-1111-1111-111111111111",
                                  "limit": 5}
    refused, _ = await _chat(monkeypatch, 422, {"detail": "Give q or task_id, and not both."},
                             text="x", task_id="11111111-1111-1111-1111-111111111111")
    assert getattr(refused, "status", None) == 422
    rows, _ = await _chat(monkeypatch, 200, {"rows": [{
        "task_id": "t", "number": 9, "title": "Pump leaks", "match": "exact", "score": 1.0,
        "reporters": 2, "project": {"id": "p", "name": "Ops"},
        "status": {"id": "s", "name": "Triage", "category": "triage"},
    }]}, text="Pump leaks")
    assert "#9 «Pump leaks»" in rows and "exact" in rows and "2 reports" in rows
    assert "full_id: t" in rows


async def test_the_mcp_tool_maps_the_two_404s_and_sends_its_inputs(monkeypatch) -> None:
    """Mutation: drop the detail check of the flag, or the input rule -> red."""
    pytest.importorskip("agent_edge", reason="agent-edge not installed")
    from agent_edge import tools as edge
    from agent_edge.gateway_client import Answer

    sent: list[tuple[str, list]] = []

    def stub(status: int, body: Any) -> None:
        async def fake(key, lookup, template, *, path_params=None, query=(),
                       timeout_s=None, session=None):
            sent.append((template, list(query)))
            return Answer(status=status, body=body)
        monkeypatch.setattr(edge, "gateway_get", fake)

    ctx = SimpleNamespace(key="k", caller=SimpleNamespace(lookup=None), session=None)
    stub(404, {"detail": agent_oauth.SIMILAR_TASKS_OFF})
    with pytest.raises(edge.ToolError) as off:
        await edge._find_similar_tasks(ctx, {"text": "Pump leaks", "source": "email",
                                             "source_ref": "<m>", "limit": 3})
    assert str(off.value.args[0]) == edge.TEXT_SIMILAR_OFF
    assert sent == [(edge.SIMILAR_ROUTE, [("limit", "3"), ("q", "Pump leaks"),
                                          ("source", "email"), ("source_ref", "<m>")])]
    stub(404, {"detail": "Task not found"})
    with pytest.raises(edge.ToolError) as hidden:
        await edge._find_similar_tasks(ctx, {"task_id": "11111111-1111-1111-1111-111111111111"})
    assert str(hidden.value.args[0]) == edge.TEXT_TASK_NOT_FOUND
    stub(422, {"detail": "x"})
    with pytest.raises(edge.ToolError) as bad:
        await edge._find_similar_tasks(ctx, {"text": "Pump"})
    assert str(bad.value.args[0]) == edge.TEXT_SIMILAR_INPUT
    sent.clear()
    for args in ({}, {"text": "a", "task_id": "11111111-1111-1111-1111-111111111111"},
                 {"task_id": "11111111-1111-1111-1111-111111111111", "source": "email"}):
        with pytest.raises(edge.ToolError) as caught:
            await edge._find_similar_tasks(ctx, args)
        assert str(caught.value.args[0]) == edge.TEXT_SIMILAR_INPUT
    assert sent == [], "a bad mix of inputs sends no request"
    stub(200, {"rows": [{"task_id": "t", "match": "lexical", "score": 0.5,
                         "title": "Pump", "reporters": 1}]})
    got = await edge._find_similar_tasks(ctx, {"text": "Pump"})
    assert [h["task_id"] for h in got["hits"]] == ["t"]
