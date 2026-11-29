"""R8 — one isolation fence for both kinds of memory (MEM-14, task 4195).

Spec: ``project-docs/specs/memory_architecture.md`` §11 (11.1 the boundary
table, 11.2 the MEM-14 row), the block "Memory" of
``project-docs/specs/building_blocks.md`` §2 and §6.2, and
``project-docs/specs/personalization.md`` §20.1 (concerns, PZ-54).

**One place names both kinds.** Org A never reads the memory of org B, and
member A never reads the concerns of member B. A new home of memory adds one
case here. The hermetic test
:func:`test_the_fence_names_each_home_of_the_boundary_table` reads the table
of §11.1 and fails when a row has no case in :data:`ORG_HOMES`.

**How each case reads.** Against a REAL Postgres, as the non-privileged role
of the phase-4 rehearsal (``acb_app_h3rls``: no superuser, no BYPASSRLS),
with two organizations. Each case goes through the real read path of its
home: the real router, or the reader function that the product calls. The
tenant comes from the session of the caller (``UserContext.organization_id``),
never from the request. Each case proves that a member of org A reads the
row of org A (non-vacuity), and that a member of org B reads no row of org A.

Org memory, one case for each home of §11.1 that is built on ``main``:

- the glossary of the org (``routes/notes/glossary.py``):
  ``GET /notes/glossary``, the route that the chat tool ``notes_glossary``
  reads. Org B uses the SAME address as the member of org A, so only the
  tenant keeps the rows apart. The transcription reader ``glossary_prompt``
  leaks nothing. ⚠️ It opens an unbound session (``get_db``), so under FORCE
  RLS it reads no row of any org. This case does not prove that
  transcription reads the terms of its own org (finding of MEM-14);
  the chat reads the same rows through ``read_glossary_terms``
  (``orchestrator.chat_glossary.terms_for_member``, MEM-10), and its case is
  :func:`test_chat_glossary_org_b_reads_no_term_of_org_a`;
- org facts (``GET /org/facts``, the route that the agent tool ``org_facts``
  reads). Today the CRM provider is its one provider;
- the guidance blocks (``routes/agent_guidance.py``): the task read of the
  MCP edge, the history and the refs. The chat reads the same home through
  ``orchestrator.chat_guidance.guidance_for_task`` (MEM-11), and its case is
  :func:`test_chat_guidance_org_b_reads_no_block_of_org_a`;
- project rules (``routes/project_rules.py``): the list and the history;
- the meaning model's synonyms (``connection_semantic_models``, the store of
  ``semantic_model.md``): ``semantic_model.read_approved``. The term answers
  of the CRM (``term:`` facts) come through the org facts case.

Added when built (each slice adds its case here):

- org facts from Knowledge: the ``knowledge`` provider of ``org_facts``,
  slice KC-13 (``knowledge_curation.md``);
- the chat reads the meaning model: slice SEM-15 (``semantic_model.md``);
- company content: slices CON-1 to CON-3 (``company_context.md`` §16).

Member memory: member B of org A reads no concern of member A through the
profile route, the export, "What the assistant sees" (``member_block``, the
per-turn block of the executor), the brief (``phrase.member_block``) and the
admin routes (the roster, the access of A, and the admin's own profile).
Member A reads their own concern in the profile and the export. The same
address in org B reads no profile at all. The helpers are those of
``test_assistant_profile_concern_r8.py`` (PZ-54), which holds the other
rules of a concern. The chat reads the concerns through
``orchestrator.chat_concern.concerns_for_member`` (PZ-57b), and its case is
:func:`test_chat_concerns_org_b_reads_no_concern_of_org_a`: org B's chat reads
no concern of org A, and member B2 reads no concern of member B1.

A hermetic fake agrees with any SQL it is handed, so none of the R8 cases
could be proved without the database.
"""

# ruff: noqa: F811 - the fixtures come in by import and are used as arguments
from __future__ import annotations

import contextlib
import json
import re
import uuid
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.projects", reason="gateway not installed")

from acb_auth import UserContext, UserRole, build_access
from fastapi import (
    Request,  # module level: the annotations are strings, and FastAPI resolves them in the module
)
from sqlalchemy import text

from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_agent_guidance_r8 import _project, _task
from tests.unit.test_assistant_profile_concern_r8 import (  # noqa: F401
    PLAIN,
    WORRY,
    _add,
    _address,
    _ap,
    _app_dsn,
    _get,
    _member,
    _offer_concern,
    _owner,
    _seed_member,
    _tenant,
    db,
)
from tests.unit.test_crm_questions_r8 import _user as _crm_user
from tests.unit.test_crm_questions_r8 import q_env, seed_a, seed_b  # noqa: F401
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    promoted,
)
from tests.unit.test_org_facts_r8 import _org_b_member, facts_of, plan_b

_ROOT = Path(__file__).resolve().parents[2]
_SPEC = _ROOT / "project-docs" / "specs" / "memory_architecture.md"


# ── The map of the fence (hermetic) ─────────────────────────────────────────


def _added_when_built(slice_name: str) -> str:
    """The value of a home that is not built yet: the slice that adds it."""
    return f"added when built: {slice_name}"


#: Each home of the table of ``memory_architecture.md`` §11.1, by the name in
#: its cell "Its one home" (the words before the first " (" or ". "), and the
#: case of this fence that reaches it. A home that is not built names its
#: slice. A new row of the table needs a new key here.
ORG_HOMES: dict[str, str] = {
    "The meaning model's synonyms": "test_meaning_model_org_b_reads_no_synonym_of_org_a",
    "The glossary of the org": "test_glossary_org_b_reads_no_term_of_org_a",
    "Org facts in Knowledge": "test_org_facts_org_b_reads_no_fact_of_org_a",
    "The guidance blocks of the org, a space or a project":
        "test_guidance_org_b_reads_no_block_of_org_a",
    "Project rules": "test_project_rules_org_b_reads_no_rule_of_org_a",
    "Company content": _added_when_built("CON-1 to CON-3"),
}

#: The case of member memory (``personalization.md`` §20.1, PZ-54).
MEMBER_CASE = "test_member_b_reads_no_concern_of_member_a"

#: A new READER of a home that this fence already reads, and its case. The
#: table of §11.1 names homes, not readers, so a slice that adds a reader
#: adds a line here (``memory_architecture.md`` §11.2, the note "As built
#: (MEM-14)").
ORG_READERS: dict[str, str] = {
    "MEM-10: the chat reads the glossary": "test_chat_glossary_org_b_reads_no_term_of_org_a",
    "MEM-11: the chat reads guidance": "test_chat_guidance_org_b_reads_no_block_of_org_a",
    "PZ-57b: the chat reads the concerns": "test_chat_concerns_org_b_reads_no_concern_of_org_a",
}


def _boundary_homes() -> list[str]:
    """The name of each home in the table of §11.1, in table order."""
    body = _SPEC.read_text(encoding="utf-8")
    start = body.index("### 11.1 The boundary")
    end = body.index("### 11.2", start)
    homes = []
    for line in body[start:end].splitlines():
        if not line.startswith("| ") or line.startswith("| The thing"):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        assert len(cells) == 4, f"a row of §11.1 needs 4 cells: {line!r}"
        homes.append(re.split(r" \(|\. ", cells[1], maxsplit=1)[0].strip())
    return homes


def test_the_fence_names_each_home_of_the_boundary_table() -> None:
    """A new home in §11.1 fails here until this fence reads it, or names the
    slice that will. A parser that finds nothing passes forever, so the
    count has a floor."""
    homes = _boundary_homes()
    assert len(homes) >= 6, f"the table of §11.1 lost rows, or its shape changed: {homes}"
    assert sorted(homes) == sorted(ORG_HOMES), (
        "each home of memory_architecture.md §11.1 needs a case in ORG_HOMES "
        f"(MEM-14). The table: {homes}. The fence: {sorted(ORG_HOMES)}")
    module = globals()
    for home, case in [*ORG_HOMES.items(), ("member memory", MEMBER_CASE)]:
        if case.startswith("added when built: "):
            slice_name = case.removeprefix("added when built: ")
            assert re.search(r"[A-Z]+-\d+", slice_name), f"{home!r} names no slice"
            assert slice_name in (__doc__ or ""), (
                f"the docstring of this module lists no {slice_name!r} under "
                "'Added when built'")
            continue
        assert callable(module.get(case)), f"{home!r} names {case!r}, and it is not here"
    for reader, case in ORG_READERS.items():
        assert callable(module.get(case)), f"{reader!r} names {case!r}, and it is not here"


# ── R8: the caller of each org home ─────────────────────────────────────────

#: The grants of a member who reads the org homes, and of an admin who
#: writes them (the floor of an org guidance save, ``admin:settings:manage``).
READ = ("feature:projects", "feature:notes", "data:org:read")
ADMIN = (*READ, "projects:settings:write", "admin:settings:manage")


def _person(email: str, org: str, grants: tuple[str, ...]) -> UserContext:
    return UserContext(email=email, role=UserRole.EMPLOYEE, organization_id=org,
                       access=build_access(list(grants)))


@contextlib.asynccontextmanager
async def _gateway(ns: Any):
    """The real routers of the org homes as one app, as the app role.

    The caller of each request is a :class:`UserContext`, and the tenant is
    its ``organization_id``: the session, never the request (R5, R11).
    """
    import httpx
    from acb_auth import get_current_user
    from acb_common.db import bind_tenant, clear_tenant, release_tenant
    from fastapi import FastAPI
    from gateway.routes import agent_guidance, project_rules
    from gateway.routes.notes import router as notes_router

    users: dict[str, UserContext] = {}

    async def _caller(request: Request) -> UserContext:
        user = users[request.headers["x-test-as"]]
        bind_tenant(user.organization_id)
        return user

    app = FastAPI()
    for router in (notes_router, agent_guidance.router, project_rules.router):
        app.include_router(router)
    app.dependency_overrides[get_current_user] = _caller

    scope = clear_tenant()
    try:
        async with (
            tenant_engine_scope(_app_dsn(ns)),
            httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                              base_url="http://mem14.test") as client,
        ):
            async def call(user: UserContext, method: str, path: str,
                           body: dict | None = None) -> httpx.Response:
                key = str(id(user))
                users[key] = user
                return await client.request(method, path, json=body,
                                            headers={"x-test-as": key})

            yield call
    finally:
        release_tenant(scope)


@pytest.fixture(scope="module")
def pm_world(promoted):
    """A space with a task in each org, and the people of the org homes.

    Seeded as the superuser, so each read below is the first thing the app
    role does. The database of the module goes at its end."""
    a, b = promoted.org_a, promoted.org_b
    ns = SimpleNamespace(p=promoted, a=a, b=b)
    with promoted.admin_engine.begin() as c:
        for email, org in (("admin-a@mem14.test", a), ("member-a@mem14.test", a),
                           ("admin-b@mem14.test", b)):
            c.execute(text(
                "INSERT INTO app_user (email, display_name, role, status, organization_id) "
                "VALUES (:e, :e, 'employee', 'active', CAST(:o AS uuid)) "
                "ON CONFLICT DO NOTHING"), {"e": email, "o": org})
        ns.space_a = _project(c, a, "MEM14 SPACE OF A")
        ns.space_b = _project(c, b, "MEM14 SPACE OF B")
        for space, org, name in ((ns.space_a, a, "task_a"), (ns.space_b, b, "task_b")):
            status = str(uuid.uuid4())
            c.execute(text(
                "INSERT INTO pm_task_statuses (id, organization_id, project_id, name, "
                "category, position) VALUES (:id, :o, :p, 'To do', 'todo', 10)"),
                {"id": status, "o": org, "p": space})
            setattr(ns, name, _task(c, org, space, space, 1, status=status))
    ns.admin_a = _person("admin-a@mem14.test", a, ADMIN)
    ns.member_a = _person("member-a@mem14.test", a, READ)
    ns.admin_b = _person("admin-b@mem14.test", b, ADMIN)
    return ns


@pytest.fixture
def org_flags(monkeypatch):
    """The dark routes of the org homes on for each org. The playbook default
    block stays off, so an answer holds only the rows of the database."""
    from acb_common import get_settings

    settings = get_settings()
    for name, value in (("agent_guidance_orgs", "*"), ("project_rules_orgs", "*"),
                        ("playbook_orgs", ""), ("connection_model_orgs", "*")):
        monkeypatch.setattr(settings, name, value, raising=False)


def _no_guidance(w: Any) -> None:
    with w.p.admin_engine.begin() as c:
        c.execute(text("DELETE FROM pm_agent_guidance"))


# ── R8: org memory ──────────────────────────────────────────────────────────

#: The words of each org. No answer to the other org may hold them.
TERM_A, TERM_B = "Zephyrline", "Quorvex"


@_DB_GATE
async def test_glossary_org_b_reads_no_term_of_org_a(promoted) -> None:
    from gateway.routes.notes.glossary import glossary_prompt

    address = _address("gloss")
    in_a = _person(address, promoted.org_a, READ)
    in_b = _person(address, promoted.org_b, READ)
    try:
        async with _gateway(promoted) as call:
            made_a = await call(in_a, "POST", "/notes/glossary", {"term": TERM_A})
            made_b = await call(in_b, "POST", "/notes/glossary", {"term": TERM_B})
            read_a = await call(in_a, "GET", "/notes/glossary")
            read_b = await call(in_b, "GET", "/notes/glossary")
            # The transcription reader (task 4276): the tenant of each org
            # bound, then each org passed by value with nothing bound, then
            # no org at all (fail closed: the address alone picks nothing).
            with _tenant(promoted.org_a):
                prompt_a = await glossary_prompt(address)
            with _tenant(promoted.org_b):
                prompt_b = await glossary_prompt(address)
            passed_a = await glossary_prompt(address, promoted.org_a)
            passed_b = await glossary_prompt(address, promoted.org_b)
            # The in-process transport can leave the last request's tenant
            # bound in this task, so open an empty scope for the no-org case.
            from acb_common.db import clear_tenant, release_tenant

            scope = clear_tenant()
            try:
                unbound = await glossary_prompt(address)
            finally:
                release_tenant(scope)
        # Read the stored rows back BEFORE the cleanup below deletes them.
        with promoted.admin_engine.connect() as c:
            stored = dict(c.execute(text(
                "SELECT term, organization_id::text FROM notes_glossary WHERE user_id = :u"),
                {"u": address}).fetchall())
    finally:
        with promoted.admin_engine.begin() as c:
            c.execute(text("DELETE FROM notes_glossary WHERE user_id = :u"), {"u": address})
    assert made_a.status_code == 201 and made_b.status_code == 201, (made_a.text, made_b.text)
    assert read_a.status_code == 200 and read_b.status_code == 200
    assert [t["term"] for t in read_a.json()] == [TERM_A]
    assert [t["term"] for t in read_b.json()] == [TERM_B]
    assert TERM_A not in read_b.text and TERM_A not in prompt_b
    assert TERM_A in prompt_a and TERM_B not in prompt_a, prompt_a
    assert TERM_B in prompt_b, prompt_b
    assert TERM_A in passed_a and TERM_B not in passed_a, passed_a
    assert TERM_B in passed_b and TERM_A not in passed_b, passed_b
    assert unbound == ""
    assert stored == {TERM_A: promoted.org_a, TERM_B: promoted.org_b}


@_DB_GATE
async def test_chat_glossary_org_b_reads_no_term_of_org_a(promoted, monkeypatch) -> None:
    """MEM-10: the chat reader of the glossary (``chat_glossary.terms_for_member``).

    Org B's member has the SAME address as org A's, so only the tenant keeps
    the rows apart. Member A's chat reads the terms that the route reads
    (non-vacuity, and the one reader). Org B's chat reads no term of org A, and
    a context of org A in a run of org B reads nothing."""
    from orchestrator import chat_glossary

    address = _address("chatgloss")
    in_a = _person(address, promoted.org_a, READ)
    in_b = _person(address, promoted.org_b, READ)
    holder = {"user": in_a}

    async def _member_context(email: str) -> UserContext:
        assert email == address
        return holder["user"]

    monkeypatch.setattr("acb_auth.deps.member_context", _member_context)
    try:
        async with _gateway(promoted) as call:
            made_a = await call(in_a, "POST", "/notes/glossary", {"term": TERM_A})
            made_b = await call(in_b, "POST", "/notes/glossary", {"term": TERM_B})
            route_a = await call(in_a, "GET", "/notes/glossary")
            chat_a = await chat_glossary.terms_for_member(promoted.org_a, address)
            holder["user"] = in_b
            chat_b = await chat_glossary.terms_for_member(promoted.org_b, address)
            holder["user"] = in_a
            chat_wrong_org = await chat_glossary.terms_for_member(promoted.org_b, address)
    finally:
        with promoted.admin_engine.begin() as c:
            c.execute(text("DELETE FROM notes_glossary WHERE user_id = :u"), {"u": address})
    assert made_a.status_code == 201 and made_b.status_code == 201, (made_a.text, made_b.text)
    assert chat_a == [t["term"] for t in route_a.json()] == [TERM_A]
    assert chat_b == [TERM_B]
    assert chat_wrong_org is None
    block_b = chat_glossary.render_block(chat_b)
    assert TERM_B in block_b and TERM_A not in block_b, block_b


@_DB_GATE
async def test_org_facts_org_b_reads_no_fact_of_org_a(q_env) -> None:
    p = q_env
    seed_a(p)
    seed_b(p)
    plan_b(p)
    a = await facts_of(p, _crm_user(p.org_a))
    b = await facts_of(p, _org_b_member(p.org_b))
    # The same address as the reader of org A, in org B.
    same = await facts_of(p, _crm_user(p.org_b))
    assert (a.status_code, b.status_code, same.status_code) == (200, 200, 200), (
        a.text, b.text, same.text)
    # Org A reads its own facts: a term answer and a field of its catalogue.
    assert "Revenue means billed: the amount of Invoices." in a.text
    assert "Expense Ledger" not in a.text
    for answer in (b.text, same.text):
        assert "The amount of Expense Ledger is Spent (Spent)." in answer
        for word in ("Invoices", "Revenue means billed", "Net_Value", "Commercials"):
            assert word not in answer, word


@_DB_GATE
async def test_guidance_org_b_reads_no_block_of_org_a(pm_world, org_flags) -> None:
    w = pm_world
    _no_guidance(w)
    try:
        async with _gateway(w.p) as call:
            org = await call(w.admin_a, "POST", "/agent-guidance",
                             {"project_id": None, "body": "MEM14 ORG GUIDANCE OF A"})
            space = await call(w.admin_a, "POST", "/agent-guidance",
                               {"project_id": w.space_a, "body": "MEM14 SPACE GUIDANCE OF A"})
            own_task = await call(w.member_a, "GET", f"/agent-guidance/tasks/{w.task_a}")
            own_history = await call(w.member_a, "GET", "/agent-guidance/history")
            # Org B has no guidance, so any block in its answers is of org A.
            b_task = await call(w.admin_b, "GET", f"/agent-guidance/tasks/{w.task_b}")
            b_history = await call(w.admin_b, "GET", "/agent-guidance/history")
            b_space = await call(w.admin_b, "GET",
                                 f"/agent-guidance/history?project_id={w.space_a}")
            b_cross = await call(w.admin_b, "GET", f"/agent-guidance/tasks/{w.task_a}")
            b_refs = await call(w.admin_b, "GET",
                                f"/agent-guidance/refs?project_ids={w.space_a},{w.space_b}")
    finally:
        _no_guidance(w)
    assert org.status_code == 201 and space.status_code == 201, (org.text, space.text)
    assert [b["body"] for b in own_task.json()["blocks"]] == [
        "MEM14 SPACE GUIDANCE OF A", "MEM14 ORG GUIDANCE OF A"]
    assert [r["body"] for r in own_history.json()["rows"]] == ["MEM14 ORG GUIDANCE OF A"]
    assert b_task.status_code == 200 and b_task.json()["blocks"] == []
    assert b_history.status_code == 200 and b_history.json()["rows"] == []
    assert b_space.status_code == 404 and b_cross.status_code == 404
    assert b_refs.json()["refs"] == {w.space_a: None, w.space_b: None}
    for answer in (b_task, b_history, b_space, b_cross, b_refs):
        assert "OF A" not in answer.text, answer.text


@_DB_GATE
async def test_chat_guidance_org_b_reads_no_block_of_org_a(
        pm_world, org_flags, monkeypatch) -> None:
    """MEM-11: the chat reader of guidance (``chat_guidance.guidance_for_task``).

    The member's context is the session's :class:`UserContext`, as the
    ``_gateway`` harness gives each request, so ``member_context`` returns
    it. The tenant session is the real one of the app role. Member A's chat
    reads the blocks that the route of the MCP edge reads (non-vacuity, and
    the one reader). Org B's chat reads no block of org A, for its own task
    and for the task of org A."""
    from acb_common import get_settings
    from orchestrator import chat_guidance

    w = pm_world
    monkeypatch.setattr(get_settings(), "chat_guidance_orgs", "*", raising=False)
    people = {u.email: u for u in (w.member_a, w.admin_b)}

    async def _member_context(email: str) -> UserContext:
        return people[email]

    monkeypatch.setattr("acb_auth.deps.member_context", _member_context)
    _no_guidance(w)
    try:
        async with _gateway(w.p) as call:
            org = await call(w.admin_a, "POST", "/agent-guidance",
                             {"project_id": None, "body": "MEM14 ORG GUIDANCE OF A"})
            space = await call(w.admin_a, "POST", "/agent-guidance",
                               {"project_id": w.space_a, "body": "MEM14 SPACE GUIDANCE OF A"})
            mcp_a = await call(w.member_a, "GET", f"/agent-guidance/tasks/{w.task_a}")
            with _tenant(w.a):
                chat_a = await chat_guidance.guidance_for_task(
                    w.a, w.member_a.email, w.task_a)
            with _tenant(w.b):
                chat_b = await chat_guidance.guidance_for_task(
                    w.b, w.admin_b.email, w.task_b)
                chat_cross = await chat_guidance.guidance_for_task(
                    w.b, w.admin_b.email, w.task_a)
                # Member A's context names org A, so a run of org B gets nothing.
                chat_wrong_org = await chat_guidance.guidance_for_task(
                    w.b, w.member_a.email, w.task_a)
    finally:
        _no_guidance(w)
    assert org.status_code == 201 and space.status_code == 201, (org.text, space.text)
    assert chat_a == mcp_a.json()
    assert [b["body"] for b in chat_a["blocks"]] == [
        "MEM14 SPACE GUIDANCE OF A", "MEM14 ORG GUIDANCE OF A"]
    assert chat_b == {"blocks": [], "dropped": 0}
    assert chat_cross is None and chat_wrong_org is None
    assert "OF A" not in json.dumps(chat_b) + chat_guidance.render_block(chat_b)


@_DB_GATE
async def test_project_rules_org_b_reads_no_rule_of_org_a(pm_world, org_flags) -> None:
    w = pm_world
    _no_guidance(w)
    words = "MEM14 RULE OF A: each billing change needs a plan."
    try:
        async with _gateway(w.p) as call:
            made = await call(w.admin_a, "POST", f"/project-rules/projects/{w.space_a}",
                              {"body": words})
            key = made.json().get("rule_key", str(uuid.uuid4()))
            own = await call(w.member_a, "GET", f"/project-rules/projects/{w.space_a}")
            own_history = await call(w.member_a, "GET", f"/project-rules/rules/{key}/history")
            b_list = await call(w.admin_b, "GET", f"/project-rules/projects/{w.space_a}")
            b_history = await call(w.admin_b, "GET", f"/project-rules/rules/{key}/history")
            b_own = await call(w.admin_b, "GET",
                               f"/project-rules/projects/{w.space_b}?state=all")
    finally:
        _no_guidance(w)
    assert made.status_code == 201, made.text
    assert [r["body"] for r in own.json()["rows"]] == [words]
    assert [r["body"] for r in own_history.json()["rows"]] == [words]
    assert b_list.status_code == 404 and b_history.status_code == 404
    assert b_own.status_code == 200 and b_own.json()["rows"] == []
    for answer in (b_list, b_history, b_own):
        assert "RULE OF A" not in answer.text, answer.text


#: A model body whose one synonym names the entity of the body.
SYNONYM = {"word": "turnover", "target": "Sales"}
MODEL = {"v": 1, "code": {"entities": [{"key": "Sales", "label": "Sales vouchers",
                                        "records": 12}]},
         "ai": {}, "admin": {"synonyms": [SYNONYM]}}
SHAPE_HASH = "0123456789abcdef" * 4


@_DB_GATE
async def test_meaning_model_org_b_reads_no_synonym_of_org_a(promoted, org_flags) -> None:
    from acb_common.db import tenant_session
    from gateway.connections import semantic_model

    with promoted.admin_engine.begin() as c:
        cid = c.execute(text(
            "INSERT INTO integration_connections (organization_id, provider, owning_app) "
            "VALUES (CAST(:o AS uuid), :p, 'studio') RETURNING id::text"),
            {"o": promoted.org_a, "p": f"mcp-mem14-{uuid.uuid4().hex[:10]}"}).scalar_one()
    try:
        async with tenant_engine_scope(_app_dsn(promoted)):
            # The one writer, as org A: a draft, then the approve of an admin.
            async with tenant_session(promoted.org_a) as s:
                version = await semantic_model.save_draft(s, cid, MODEL, SHAPE_HASH, False)
            async with tenant_session(promoted.org_a) as s:
                await semantic_model.approve(s, cid, version, "admin")
            async with tenant_session(promoted.org_a) as s:
                own = await semantic_model.read_approved(s, cid)
            async with tenant_session(promoted.org_b) as s:
                other = await semantic_model.read_approved(s, cid)
    finally:
        with promoted.admin_engine.begin() as c:
            c.execute(text("DELETE FROM integration_connections WHERE id = CAST(:c AS uuid)"),
                      {"c": cid})
    assert own is not None and own.body["admin"]["synonyms"] == [SYNONYM]
    assert other is None


# ── R8: member memory ───────────────────────────────────────────────────────

#: The fact of member B. Only B's own reads may hold it.
OWN_B = "Likes green tea"


@_DB_GATE
async def test_member_b_reads_no_concern_of_member_a(db) -> None:
    from gateway.brief import phrase
    from gateway.db import tenant_session
    from gateway.routes.admin.members import get_member_access, list_members

    a, b = _address("a"), _address("b")
    _seed_member(db, a, db.org_a)
    _seed_member(db, b, db.org_a)
    user_a, user_b = _member(a, db.org_a), _member(b, db.org_a)
    owner = _owner(db)
    seen: dict[tuple[str, str], str] = {}
    async with tenant_engine_scope(_app_dsn(db)):
        await _add(db.org_a, user_a, {"text": PLAIN, "kind": "routine"})
        await _offer_concern(db.org_a, user_a)
        await _add(db.org_a, user_b, {"text": OWN_B, "kind": "preference"})
        for who, user in (("a", user_a), ("b", user_b)):
            with _tenant(user.organization_id):
                seen[who, "profile"] = json.dumps(await _ap().get_assistant_profile(user=user))
                export = await _ap().export_assistant_profile(user=user, format="json")
                seen[who, "export"] = export.body.decode()
                block = await _ap().get_assistant_profile_block(user=user)
                seen[who, "block"] = json.loads(block.body)["text"]
            async with tenant_session(user.organization_id) as session:
                seen[who, "brief"] = await phrase.member_block(
                    session, user.organization_id, user.email)
        with _tenant(owner.organization_id):
            roster = await list_members(include_removed=True, admin=owner)
            admin_reads = {
                "roster": json.dumps([m.model_dump() for m in roster], default=str),
                "access": json.dumps(await get_member_access(email=a, admin=owner),
                                     default=str),
                "own profile": json.dumps(await _ap().get_assistant_profile(user=owner)),
            }
        # The same address in org B: another tenant, no profile.
        elsewhere = json.dumps(await _get(db.org_b, _member(a, db.org_b)))
    # Member A reads their own concern in the profile and the export.
    assert WORRY in seen["a", "profile"] and WORRY in seen["a", "export"]
    # The block and the brief read A's row, and hold no concern (§20.1 item 1).
    for reader in ("block", "brief"):
        assert PLAIN in seen["a", reader], seen["a", reader]
        assert WORRY not in seen["a", reader], seen["a", reader]
    # Member B reads their own row through each reader, and nothing of A.
    for reader in ("profile", "export", "block", "brief"):
        answer = seen["b", reader]
        assert OWN_B in answer, (reader, answer)
        assert WORRY not in answer and PLAIN not in answer, (reader, answer)
    # No admin route reads a concern of A.
    assert a in admin_reads["roster"]
    for name, answer in admin_reads.items():
        assert WORRY not in answer, name
    assert WORRY not in elsewhere and PLAIN not in elsewhere


#: The concern of member B1 of org B. Only B1's own chat may hold it.
WORRY_B1 = "the Quorvex audit findings"


@_DB_GATE
async def test_chat_concerns_org_b_reads_no_concern_of_org_a(db, monkeypatch) -> None:
    """PZ-57b: the chat reader of the concerns (``chat_concern.concerns_for_member``).

    It reads through ``assistant_profile.member_concerns``, the one reader, in
    a real tenant session of the app role. Member A's chat reads A's own
    concern (non-vacuity). Org B's chat reads no concern of org A. Member B2
    of org B reads no concern of member B1. A run whose bound tenant is org A
    reads nothing of org B, and the address of A in a run of org B reads
    nothing."""
    from acb_common import get_settings
    from orchestrator import chat_concern

    monkeypatch.setattr(get_settings(), "assistant_profile_concerns_orgs",
                        f"{db.org_a},{db.org_b}", raising=False)
    a, b1, b2 = _address("chat-a"), _address("chat-b1"), _address("chat-b2")
    _seed_member(db, a, db.org_a)
    _seed_member(db, b1, db.org_b)
    _seed_member(db, b2, db.org_b)
    user_a = _member(a, db.org_a)
    user_b1, user_b2 = _member(b1, db.org_b), _member(b2, db.org_b)
    async with tenant_engine_scope(_app_dsn(db)):
        await _add(db.org_a, user_a, {"text": PLAIN, "kind": "routine"})
        await _offer_concern(db.org_a, user_a)
        await _offer_concern(db.org_b, user_b1, WORRY_B1)
        await _add(db.org_b, user_b2, {"text": OWN_B, "kind": "preference"})
        with _tenant(db.org_a):
            chat_a = await chat_concern.concerns_for_member(db.org_a, a)
            # The org of B named while the bound tenant is org A: nothing.
            crossed = await chat_concern.concerns_for_member(db.org_b, b1)
        with _tenant(db.org_b):
            chat_b1 = await chat_concern.concerns_for_member(db.org_b, b1)
            chat_b2 = await chat_concern.concerns_for_member(db.org_b, b2)
            a_in_b = await chat_concern.concerns_for_member(db.org_b, a)
    assert chat_a == [WORRY]
    assert chat_b1 == [WORRY_B1]
    assert chat_b2 == [] and crossed == [] and a_in_b == []
    block_a, block_b1 = chat_concern.render_block(chat_a), chat_concern.render_block(chat_b1)
    assert WORRY in block_a and PLAIN not in block_a, block_a
    assert WORRY_B1 in block_b1 and WORRY not in block_b1, block_b1
    assert chat_concern.render_block(chat_b2) == ""
