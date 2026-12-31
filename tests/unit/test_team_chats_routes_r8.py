"""TC-2b: the routes and the sweep of Team chats (task 6043, D271).

Spec: ``project-docs/specs/team_chats.md`` §4, §5 and §7.2. Code:
``gateway/routes/team_chats`` and ``gateway/team_channels``
(``chat_messages.py``, ``chat_admin.py``).

Two halves.

* **Hermetic** (no database): the routes that the gateway serves, the fences
  of the doors, and the structure.
* **R8** (a REAL Postgres): the phase-4 catalog of
  ``test_h3_rls_promotion_rehearsal``, as its NOSUPERUSER NOBYPASSRLS role.
  Each request goes through the REAL gateway app: the internal bearer, the
  member from ``X-User-Email``, the access from the database, the app-wide
  guard and the router. Org A holds an owner, an admin, two readers, a member
  with no group and one with no chat feature. Org B holds an owner and a member.

Each item of §7.2 has a test named ``test_dw<N>_...``.

Mutation table (R7). Each row names a mutation and the test that it breaks.
The build ran each one on 2026-12-11, and each one went red.

| # | Mutation | Test that fails |
|---|---|---|
| M1 | the flag check lets each org pass | ``test_dw1_each_route_is_404_while_the_flag_leaves_the_org_out`` |
| M2 | the feature check comes before the flag | ``test_the_flag_is_the_first_dependency_and_each_write_holds_the_right`` |
| M3 | the PATCH loses the right | ``test_dw1_a_write_is_403_without_the_right`` |
| M4 | ``core.readable`` looks in each group of the org | ``test_dw2_a_group_that_the_caller_does_not_read_is_an_unknown_id`` |
| M5 | the search reads each group of the org | ``test_dw2_a_group_that_the_caller_does_not_read_is_an_unknown_id`` |
| M6 | ``around`` skips the read rule | ``test_dw2_a_group_that_the_caller_does_not_read_is_an_unknown_id`` |
| M7 | the look for a message drops the group | ``test_dw2_a_message_of_another_group_is_an_unknown_message`` |
| M8 | the last time zone wins over the one of the form | ``test_dw4_each_import_gives_its_time_zone_and_the_last_one_is_the_default`` |
| M9 | ``read_capped`` counts no byte | ``test_dw5_a_body_over_the_cap_reaches_no_parser`` |
| M10 | ``read_capped`` ignores the declared size | ``test_dw5_a_body_over_the_cap_reaches_no_parser`` |
| M11 | an unknown date order is no refusal | ``test_dw5_a_bad_upload_is_a_typed_error_and_no_row`` |
| M12 | the import commits before its record | ``test_dw6_a_failure_in_the_middle_leaves_no_group_and_no_row`` |
| M13 | the search sets no time limit | ``test_dw7_a_search_that_takes_too_long_is_a_typed_503`` |
| M14 | ``like`` escapes nothing | ``test_the_escape_of_a_like_pattern`` |
| M15 | ``read_back_to`` is always null | ``test_dw7_the_search_says_how_far_back_it_read`` |
| M16 | a scan compares the group as text | ``test_dw7_the_statements_of_the_reads_use_the_index`` |
| M17 | a repeat of ONE source shows once | ``test_the_same_message_from_two_sources_shows_once`` |
| M18 | a message of two sources shows twice | ``test_the_same_message_from_two_sources_shows_once`` |
| M19 | a cursor holds the time only | ``test_the_paging_is_stable_when_many_messages_share_one_time`` |
| M20 | a read orders by ``id`` | ``test_the_messages_of_one_minute_keep_the_order_of_the_file`` |
| M21 | the sweep stops after one batch | ``test_dw8_the_sweep_deletes_what_is_older_than_the_period`` |
| M22 | a batch does not read the period again | ``test_dw8_a_batch_reads_the_period_again`` |
| M23 | the audit row holds the title | ``test_dw9_each_write_leaves_an_audit_row_with_no_text`` |
| M24 | a new group skips the title check | ``test_a_second_group_with_the_title_is_refused`` |
| M25 | ``take_turn`` is always True | ``test_the_turn_of_the_org_is_in_the_database`` |
| M26 | the check in memory is off | ``test_a_second_import_of_the_org_is_busy_and_reads_no_file`` |
| M27 | ``answered`` raises inside the ``except`` | ``test_a_database_error_holds_no_value`` |
| M28 | a new group names its readers first | ``test_the_readers_are_named_after_the_import`` |
| M29 | a write sets no ``lock_timeout`` | ``test_a_write_that_an_import_holds_is_busy`` |
| M30 | a member sees the readers of a group | ``test_the_list_shows_a_member_what_they_read_and_an_admin_all`` |
| M31 | the import runs in the lane of members | ``test_the_import_runs_in_the_background_lane_and_gives_it_back`` |
| M32 | one search reads past the place of ``before_id`` | ``test_dw7_the_search_pages_when_many_messages_share_one_time`` |
| M33 | the place of a search is its time only | ``test_dw7_the_search_pages_when_many_messages_share_one_time`` |
| M34 | ``before_id`` names a message of any group | ``test_dw7_the_search_pages_when_many_messages_share_one_time`` |
| M35 | a double shows when its first row is on another page | ``test_dw7_a_message_of_two_sources_is_on_one_page`` |
| M36 | a removal locks the group | ``test_a_change_of_the_readers_waits_for_no_import`` |
| M37 | a third import runs | ``test_two_imports_run_at_once_and_the_third_reads_no_file`` |
| M38 | the import keeps the file | ``test_an_import_lets_its_file_and_its_messages_go`` |
| M39 | the import keeps the messages | ``test_an_import_lets_its_file_and_its_messages_go`` |
| M40 | the readers have no check before the parse | ``test_a_wrong_field_fails_before_the_parse`` |
| M41 | a time with no zone reads as UTC | ``test_dw7_a_bad_search_is_a_typed_error`` |
| M42 | FastAPI answers a bad value | ``test_a_row_of_a_page_and_the_limits`` |
| M43 | one request holds the people and the title | ``test_a_change_of_each_field`` |
| M44 | each member, or each org, gets ``files_on`` | ``test_the_list_tells_only_an_admin_that_the_files_are_on`` |

Run (real Postgres)::

    bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_team_chats_routes_r8.py -v -rs

Without the database each R8 test SKIPS, and the run reads green. A skip is
not a pass.
"""

from __future__ import annotations

import ast
import asyncio
import functools
import inspect
import io
import json
import logging
import traceback
import uuid
import weakref
import zipfile
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager, nullcontext
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.team_chats", reason="gateway not installed")

import structlog
from acb_auth import access as access_module
from acb_auth.access import invalidate as invalidate_access
from acb_common import get_settings
from gateway.routes.team_chats import core, imports, sweep, upload
from gateway.routes.team_chats import router as team_chats_router
from gateway.team_channels import chat_admin, chat_messages, ingest, insights, my_day
from gateway.team_channels.chat_read import readable_channels
from gateway.team_channels.ingest import IngestError, SourceMessage, ingest_messages
from gateway.team_channels.store import add_readers, create_channel
from sqlalchemy import text
from sqlalchemy.exc import OperationalError

from tests.unit import _r8_lists as r8_lists
from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

_ROOT = Path(__file__).resolve().parents[2]
_GATEWAY = _ROOT / "apps" / "services" / "gateway" / "gateway"
TAG = uuid.uuid4().hex[:8]
INTERNAL = "team-chats-internal-token"
DOMAIN = "tc2b.test"
MISSING = str(uuid.uuid4())

#: Words that no log line, no error and no audit row may hold.
SECRET_TEXT = "the price of the Pune order is 4711"
SECRET_NAME = "Arun Example"
SECRET_PHONE = "919812345678"
SECRET_TITLE = "Quartz buyers"

PAIRS = {
    ("GET", "/team-chats"), ("POST", "/team-chats"),
    ("POST", "/team-chats/search"), ("GET", "/team-chats/{chat_id}/messages"),
    ("GET", "/team-chats/{chat_id}/insights"), ("GET", "/team-chats/my-day"),
    ("POST", "/team-chats/insights/{insight_id}/not-needed"),
    ("POST", "/team-chats/insights/{insight_id}/task"),
    ("POST", "/team-chats/{chat_id}/import"),
    ("PATCH", "/team-chats/{chat_id}"), ("DELETE", "/team-chats/{chat_id}"),
    # TC-L3 (task 6163): an admin who reads a group removes one person.
    ("POST", "/team-chats/{chat_id}/senders"), ("POST", "/team-chats/{chat_id}/forget-sender"),
    # TC-9b (task 6321): the day of each group that the caller reads.
    ("GET", "/team-chats/day"),
    # FILES-2 (task 6748): the files of one group, and the bytes of one file.
    ("GET", "/team-chats/{chat_id}/files"),
    ("GET", "/team-chats/{chat_id}/files/{file_id}/content"),
    # FILES-6a (task 6839): one file of an export.
    ("POST", "/team-chats/{chat_id}/files/{message_id}"),
}
#: Each route with a body. The search is one of them, and it is a read.
BODIES = [p for p in sorted(PAIRS) if p[0] != "GET"]
#: TC-6 (task 6078): a reader writes rows of their own, with no right of an admin.
OWN = {("POST", f"/team-chats/insights/{{insight_id}}/{act}") for act in ("not-needed", "task")}
WRITES = [p for p in BODIES if p not in OWN | {("POST", "/team-chats/search")}]


# ── Hermetic ────────────────────────────────────────────────────────────────

def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    """An R8 suite that CI does not list still skips in silence when the
    database gate is off (CIV-33c-2)."""
    assert "tests/unit/test_team_chats_routes_r8.py" in r8_lists.must_run()


def test_the_gateway_serves_each_route_of_the_list() -> None:
    """``main.py`` swallows a failed import, and a lost mount answers 404 as a
    dark flag does. So this is the check that tells the two apart."""
    from fastapi.routing import APIRoute, iter_route_contexts
    from gateway.main import app

    served = {
        (method, ctx.path) for ctx in iter_route_contexts(app.routes)
        if isinstance(getattr(ctx, "original_route", None), APIRoute)
        for method in ctx.methods if ctx.path.startswith("/team-chats")
        # TC-WA-3: Connect WhatsApp has its own router and its own fence,
        # `test_wa_connect_routes_r8.py`.
        # FO-77: the people of a linked group do too,
        # `test_team_channel_unmatched_r8.py`.
        # FO-71b part 5: what Mira answers does too,
        # `test_team_chats_reply_settings_r8.py`.
        and not ctx.path.startswith(("/team-chats/whatsapp", "/team-chats/people"))
        and "/answers" not in ctx.path
    }
    assert served == PAIRS


def test_no_route_declares_a_body_or_a_file() -> None:
    """FastAPI reads a declared body before any dependency, so a declared one
    is read before the flag and the right."""
    assert len(team_chats_router.routes) == len(PAIRS)
    for route in team_chats_router.routes:
        assert route.body_field is None, route.path


def test_the_flag_is_the_first_dependency_and_each_write_holds_the_right() -> None:
    assert team_chats_router.dependencies[0].dependency is core.require_team_chats
    for route in team_chats_router.routes:
        assert route.dependencies[0].dependency is core.require_team_chats, route.path
        holds = core.MANAGE.dependency in [d.dependency for d in route.dependencies]
        (method,) = route.methods
        assert holds is ((method, route.path) in WRITES), route.path


def test_no_route_takes_a_word_or_a_name_in_its_url() -> None:
    """A URL stands in the access log and in the history of the browser."""
    takes = {(method, route.path): {p.name for p in route.dependant.query_params}
             for route in team_chats_router.routes for method in route.methods}
    page = ("GET", "/team-chats/{chat_id}/messages")
    assert takes.pop(page) == {"around", "before", "after", "at", "limit"}
    # TC-9b: two times and a switch, and no word.
    assert takes.pop(("GET", "/team-chats/day")) == {"start", "end", "messages"}
    # FILES-2: a kind of a fixed list, two times and the id of a file.
    assert takes.pop(("GET", "/team-chats/{chat_id}/files")) == {
        "kind", "after", "before", "before_id"}
    assert set().union(*takes.values()) == set()


def test_no_door_of_an_outside_agent_holds_team_chats() -> None:
    """§6: not for an outside agent, and not for a dispatched run."""
    from acb_auth import agent_oauth
    from acb_common import app_manifests
    from gateway.routes.projects.run_gate import RUN_ALLOWED_ROUTES

    doors = {
        "MCP_ROUTES": agent_oauth.MCP_ROUTES,
        "MCP_WRITE_ROUTES": agent_oauth.MCP_WRITE_ROUTES,
        "door_routes": set(app_manifests.door_routes()),
        "RUN_ALLOWED_ROUTES": set(RUN_ALLOWED_ROUTES),
    }
    for name, pairs in doors.items():
        assert pairs, name
        held = [p for p in pairs if "team-chats" in str(p[1]) or "team_chats" in str(p[1])]
        assert not held, f"{name}: {held}"


def test_each_message_read_takes_a_readable_channel() -> None:
    """The one read rule (§4): a read of messages takes the object that only
    ``readable_channels`` makes, and no bare id."""
    page = inspect.signature(chat_messages.read_page).parameters
    assert page["channel"].annotation == "ReadableChannel"
    assert inspect.signature(chat_messages.search).parameters["channels"].annotation == (
        "Sequence[ReadableChannel]")
    assert inspect.signature(insights.read).parameters["channel"].annotation == "ReadableChannel"
    for read in (my_day.items, my_day.mark):
        assert inspect.signature(read).parameters["channels"].annotation == (
            "Sequence[ReadableChannel]")
    # And no other module of the app makes one, or reads a message's text.
    for path in (_GATEWAY / "routes" / "team_chats" / f"{n}.py"
                 for n in ("core", "imports", "reads", "changes", "upload", "my_day",
                           "forget", "file_reads")):
        src = path.read_text(encoding="utf-8")
        assert "ReadableChannel(" not in src, path.name
        assert "team_channel_messages" not in src, path.name


def test_no_answer_can_hold_the_sequence() -> None:
    """``seq`` counts over every org, so it tells one company how much the
    others write. A caller pages by the id of a message."""
    from dataclasses import fields

    from gateway.routes.team_chats import reads

    message = chat_messages.ChatMessage(MISSING, MISSING, datetime.now(UTC), "text", False)
    assert "seq" not in {f.name for f in fields(message)} | set(reads._row(message, {}))
    for route in team_chats_router.routes:
        names = {p.name for p in route.dependant.query_params}
        assert not names & {"seq", "cursor"}, route.path


def _called(path: Path) -> set[str]:
    out: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Call):
            fn = node.func
            out.add(fn.attr if isinstance(fn, ast.Attribute) else getattr(fn, "id", ""))
    return out


def test_the_new_modules_of_the_package_open_no_connection() -> None:
    banned = {"get_db", "tenant_session", "get_engine", "create_engine", "connect",
              "commit", "rollback", "begin", "begin_nested"}
    for name in ("chat_messages.py", "chat_admin.py", "insights.py", "insight_batch.py",
                 "insight_prompt.py", "my_day.py"):
        assert not _called(_GATEWAY / "team_channels" / name) & banned, name
    # The sweep binds one org at a time, and it opens no unbound session.
    assert "get_db" not in _called(_GATEWAY / "routes" / "team_chats" / "sweep.py")


def test_dw8_the_lifespan_starts_and_stops_the_sweep_and_it_reads_no_flag() -> None:
    src = (_GATEWAY / "main.py").read_text(encoding="utf-8")
    assert src.count("await start_team_chats_sweep()") == 1
    assert src.count("await stop_team_chats_sweep()") == 1
    assert (src.index("await start_wa_event_sweep()") < src.index("await start_team_chats_sweep()")
            < src.index("\n    yield\n") < src.index("await stop_team_chats_sweep()"))
    body = (_GATEWAY / "routes" / "team_chats" / "sweep.py").read_text(encoding="utf-8")
    code = body.split('"""', 2)[2]
    assert "flags" not in code and "get_settings" not in code
    assert sweep.SWEEP_EVERY_S == 3600


async def test_dw8_the_sweep_starts_once_and_stops(monkeypatch) -> None:
    ran: list[bool] = []

    async def _once() -> int:
        from acb_common import db

        ran.append(db._BACKGROUND.get())
        return 0

    monkeypatch.setattr(sweep, "sweep_once", _once)
    monkeypatch.setattr(sweep, "_task", None)
    await sweep.start_sweep()
    first = sweep._task
    await sweep.start_sweep()
    assert sweep._task is first, "one loop"
    await asyncio.sleep(0.01)
    assert ran == [True], "it runs at once, in the background lane"
    await sweep.stop_sweep()
    assert first.cancelled() and sweep._task is None


async def test_dw8_a_pass_that_fails_does_not_end_the_sweep(monkeypatch) -> None:
    passes: list[int] = []
    second = asyncio.Event()

    async def _once() -> int:
        passes.append(1)
        if len(passes) == 1:
            raise RuntimeError("the list of the orgs did not come")
        second.set()
        return 0

    monkeypatch.setattr(sweep, "sweep_once", _once)
    monkeypatch.setattr(sweep, "SWEEP_EVERY_S", 0)
    monkeypatch.setattr(sweep, "_task", None)
    await sweep.start_sweep()
    try:
        await asyncio.wait_for(second.wait(), timeout=10)
    finally:
        await sweep.stop_sweep()


async def test_the_look_for_equal_messages_is_bounded() -> None:
    """Each edge reads the rows of its minute. A file with a whole history in
    one minute would ask for all of them, at the square of its length."""
    asked: list[int] = []

    class _Db:
        async def execute(self, statement: Any, params: dict[str, Any]) -> Any:
            asked.append(len(params["n"]))
            return SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: [0]))

    held: dict[Any, bool] = {}
    rows = [{"repeat_edge": True, "sent_at": _noon(), "kind": "text", "body": f"b{i}"}
            for i in range(500)]
    kept = await ingest._without_held_edges(_Db(), "c", rows[:80], held)
    assert [r["body"] for r in kept] == [f"b{i}" for i in range(1, 80)], "the first one is held"
    kept = await ingest._without_held_edges(_Db(), "c", rows[80:], held)
    assert asked == [80, 20] and ingest.MAX_EDGES == 100
    assert len(kept) == 419
    kept = await ingest._without_held_edges(_Db(), "c", rows, held)
    assert asked == [80, 20] and len(kept) == 498, "each answer stays for the call"


def test_the_escape_of_a_like_pattern() -> None:
    assert chat_messages.like("50%_a\\b") == "%50\\%\\_a\\\\b%"


# ── R8: the world ───────────────────────────────────────────────────────────

def _admin(p: Any, org: str, sql: str, **params: Any) -> Any:
    """A seed write as the owner, bound to *org* first. The owner of a managed
    database is not BYPASSRLS, so the bind keeps the seed honest."""
    with p.admin_engine.begin() as c:
        c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": org})
        result = c.execute(text(sql), {"o": org, **params})
        return result.first() if result.returns_rows else None


def _rows(p: Any, org: str, sql: str, **params: Any) -> list[tuple[Any, ...]]:
    with p.admin_engine.begin() as c:
        c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": org})
        return [tuple(r) for r in c.execute(text(sql), {"o": org, **params}).all()]


def _email(key: str) -> str:
    return f"{key}.{TAG}@{DOMAIN}"


def _member(p: Any, org: str, key: str, permissions: tuple[str, ...], role: str = "") -> str:
    """A member who can sign in: the identity, the membership, the member row
    and one role with the permissions."""
    email = _email(key)
    identity = _admin(p, org, "INSERT INTO user_identity (email, display_name) VALUES (:e, :e) "
                              "RETURNING id::text", e=email)[0]
    _admin(p, org, "INSERT INTO org_membership (organization_id, user_id, status) VALUES "
                   "(CAST(:o AS uuid), CAST(:u AS uuid), 'active')", u=identity)
    uid = _admin(p, org, "INSERT INTO app_user (email, display_name, organization_id, status) "
                         "VALUES (:e, :n, CAST(:o AS uuid), 'active') RETURNING id::text",
                 e=email, n=f"{key.title()} Member")[0]
    rid = _admin(p, org, "INSERT INTO org_role (organization_id, slug, display_name) VALUES "
                         "(CAST(:o AS uuid), :s, :s) RETURNING id::text",
                 s=role or f"tc2b-{key}-{TAG}")[0]
    for permission in permissions:
        _admin(p, org, "INSERT INTO org_role_permission (role_id, permission) VALUES "
                       "(CAST(:r AS uuid), :perm)", r=rid, perm=permission)
    _admin(p, org, "INSERT INTO user_role (user_id, role_id) VALUES (CAST(:u AS uuid), "
                   "CAST(:r AS uuid))", u=uid, r=rid)
    return uid


@pytest.fixture(scope="module")
def world(promoted):  # noqa: F811 - a fixture
    p = promoted
    w = SimpleNamespace(p=p, a=p.org_a, b=p.org_b, uid={},
                        dsn=p.app_url.render_as_string(hide_password=False))
    w.uid["owner"] = _member(p, w.a, "owner", ("*",), role="owner")
    w.uid["admin"] = _member(p, w.a, "admin", (
        "feature:chat", "admin:members:read", "admin:access:manage", "data:org:read"))
    for key in ("asha", "ben", "nobody"):
        w.uid[key] = _member(p, w.a, key, ("feature:chat",))
    w.uid["nochat"] = _member(p, w.a, "nochat", ("feature:projects",))
    w.uid["bea"] = _member(p, w.b, "bea", ("*",))
    w.uid["bob"] = _member(p, w.b, "bob", ("feature:chat",))
    yield w
    for org in (w.a, w.b):
        _admin(p, org, "DELETE FROM team_channels WHERE organization_id = CAST(:o AS uuid)")
        _admin(p, org, "DELETE FROM app_user WHERE email LIKE :t", t=f"%.{TAG}@%")
        _admin(p, org, "DELETE FROM user_identity WHERE email LIKE :t", t=f"%.{TAG}@%")


@pytest.fixture
def ns(world, monkeypatch):
    """Both orgs in the flag, the real sign-in of the gateway, and the audit
    rows in ``audit``. Each test starts with no group."""
    import acb_audit

    monkeypatch.setattr(get_settings(), "team_chats_orgs", f"{world.a},{world.b}",
                        raising=False)
    monkeypatch.setenv("GATEWAY_INTERNAL_TOKEN", INTERNAL)
    monkeypatch.setenv("IDENTITY_CUTOVER", "1")
    monkeypatch.setenv("ALLOWED_EMAIL_DOMAIN", DOMAIN)
    monkeypatch.delenv("GATEWAY_TRUST_UNVERIFIED_SSO_HEADERS", raising=False)
    # A process-wide latch that an earlier suite can set.
    monkeypatch.setattr(access_module, "_tables_missing", False)
    monkeypatch.setattr(imports, "_RUNNING", set())
    world.audit = []
    monkeypatch.setattr(acb_audit, "record", world.audit.append)
    invalidate_access()
    yield world
    invalidate_access()
    for org in (world.a, world.b):
        _admin(world.p, org, "DELETE FROM team_channels WHERE organization_id = CAST(:o AS uuid)")


async def _http(w: Any, who: str | None, method: str, path: str, *, raises: bool = False,
                **kw: Any) -> httpx.Response:
    """One request to the real gateway app, as the member *who*."""
    from gateway.main import app

    headers = {"Authorization": f"Bearer {INTERNAL}", **kw.pop("headers", {})}
    if who is not None:
        headers["X-User-Email"] = _email(who)

    async def go() -> httpx.Response:
        transport = httpx.ASGITransport(app=app, raise_app_exceptions=raises)
        async with httpx.AsyncClient(transport=transport,
                                     base_url="http://gateway.test") as client:
            return await client.request(method, path, headers=headers, **kw)

    async with tenant_engine_scope(w.dsn):
        return await asyncio.create_task(go())


@asynccontextmanager
async def _as(w: Any, org: str | None = None) -> AsyncIterator[Any]:
    """One transaction of *org* (org A by default), as the app role."""
    from acb_common.db import tenant_session

    async with tenant_engine_scope(w.dsn), tenant_session(org or w.a) as db:
        yield db


# ── The groups and the files of the tests ───────────────────────────────────

@functools.cache
def _today() -> datetime:
    """Midnight UTC of the day of the run. It is read once, so a run that
    passes midnight gives each file the same dates."""
    return datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)


def _noon(days: int = 1) -> datetime:
    """12:00 UTC, *days* ago. A file of the tests is in UTC."""
    return _today() - timedelta(days=days) + timedelta(hours=12)


def _export(*lines: tuple[datetime, str, str]) -> bytes:
    """An Android file. It holds minutes only."""
    return "".join(f"{at:%d/%m/%y, %H:%M} - {who}: {what}\n" for at, who, what in lines).encode()


def _day(n: int, start: int = 0, at: datetime | None = None) -> list[tuple[datetime, str, str]]:
    """*n* messages, one for each minute."""
    t = at or _noon()
    return [(t + timedelta(minutes=i), "Arun", f"text {i}") for i in range(start, start + n)]


def _form(file: bytes | None, **over: Any) -> dict[str, Any]:
    """The ``data`` and the ``files`` of an upload. None leaves a field out."""
    fields = {"title": "Pune sales", "readers": [_email("asha")], "tz": "UTC",
              "date_order": "dmy", **over}
    out: dict[str, Any] = {"data": {k: v for k, v in fields.items() if v is not None}}
    out["files"] = ({"file": ("chat.txt", file, "text/plain")} if file is not None
                    else {"other": (None, "x")})
    return out


async def _add(w: Any, file: bytes | None = None, *, who: str = "admin",
               **over: Any) -> httpx.Response:
    return await _http(w, who, "POST", "/team-chats",
                       **_form(_export(*_day(3)) if file is None else file, **over))


async def _later(w: Any, chat: str, file: bytes, *, who: str = "admin",
                 **over: Any) -> httpx.Response:
    """A later file. The form holds no field of a new group."""
    fields = {"title": None, "readers": None, "tz": None, **over}
    return await _http(w, who, "POST", f"/team-chats/{chat}/import", **_form(file, **fields))


async def _group(w: Any, *readers: str, org: str | None = None, title: str = "Pune sales",
                 keep_days: int | None = None) -> str:
    """A group with no message, made by the store."""
    async with _as(w, org) as db:
        made = await create_channel(
            db, title=title, created_by=_email("owner"), keep_days=keep_days,
            readers=[_email(r) for r in readers])
    return made.id


async def _fill(w: Any, chat: str, messages: list[SourceMessage], *, source: str = "export",
                org: str | None = None) -> None:
    async with _as(w, org) as db:
        await ingest_messages(db, chat, source, messages)


def _msg(key: str, at: datetime, body: str = "", **over: Any) -> SourceMessage:
    return SourceMessage(**{"source_key": key, "sent_at": at, "kind": "text",
                            "sender_label": "Arun", "body": body or f"text {key}", **over})


def _count(w: Any, table: str = "team_channel_messages", org: str | None = None,
           where: str = "true", **params: Any) -> int:
    return int(_admin(w.p, org or w.a, f"SELECT count(*) FROM {table} "
                                       f"WHERE organization_id = CAST(:o AS uuid) AND {where}",
                      **params)[0])


_TABLES = ("team_channels", "team_channel_messages", "team_channel_readers",
           "team_channel_imports")


def _all(w: Any, org: str | None = None) -> tuple[int, ...]:
    """The rows of the four tables of one org."""
    return tuple(_count(w, t, org) for t in _TABLES)


def _code(r: httpx.Response) -> str:
    """The code of a refusal. Each refusal has the one shape (§7.2)."""
    detail = r.json()["detail"]
    assert isinstance(detail, dict), r.text
    assert set(detail) - {"emails"} == {"code", "message"}, r.text
    assert len(detail["message"]) > 10, r.text
    return detail["code"]


def _answer(r: httpx.Response) -> tuple[int, bytes, str | None]:
    return (r.status_code, r.content, r.headers.get("content-type"))


async def _texts(w: Any, who: str, path: str) -> list[str]:
    r = await _http(w, who, "GET", path)
    assert r.status_code == 200, r.text
    return [m["body"] for m in r.json()["messages"]]


async def _search(w: Any, who: str | None, **asked: Any) -> httpx.Response:
    return await _http(w, who, "POST", "/team-chats/search", json=asked)


async def _found(w: Any, who: str, **asked: Any) -> list[str]:
    r = await _search(w, who, **asked)
    assert r.status_code == 200, r.text
    return [m["body"] for m in r.json()["messages"]]


async def _every_route(w: Any, who: str | None, chat: str) -> dict[str, httpx.Response]:
    """One request to each of the eight routes, about the group *chat*. The
    one that removes it comes last."""
    file = _export(*_day(2, at=_noon(2)))
    return {
        "list": await _http(w, who, "GET", "/team-chats"),
        "add": await _add(w, file, who=who, title=f"New {uuid.uuid4().hex[:6]}")
        if who else await _http(w, who, "POST", "/team-chats", **_form(file)),
        "search": await _search(w, who, q="text", chat=chat),
        "messages": await _http(w, who, "GET", f"/team-chats/{chat}/messages"),
        "insights": await _http(w, who, "GET", f"/team-chats/{chat}/insights"),
        "import": await _http(w, who, "POST", f"/team-chats/{chat}/import",
                              **_form(file, title=None, readers=None)),
        "change": await _http(w, who, "PATCH", f"/team-chats/{chat}", json={"keep_days": 90}),
        "remove": await _http(w, who, "DELETE", f"/team-chats/{chat}"),
    }


# ── R8: item 1, the flag and the right ──────────────────────────────────────

_OK = {"list": 200, "add": 201, "search": 200, "messages": 200, "insights": 200,
       "import": 200, "change": 200, "remove": 200}


@_DB_GATE
async def test_dw1_each_route_is_404_while_the_flag_leaves_the_org_out(ns, monkeypatch) -> None:
    chat = await _group(ns, "admin")
    for value in ("", ns.b, "x"):
        monkeypatch.setattr(get_settings(), "team_chats_orgs", value, raising=False)
        for name, r in (await _every_route(ns, "admin", chat)).items():
            assert (r.status_code, _code(r)) == (404, "not_found"), (value, name)
        # A body that no route could read is still the 404 of the flag, and so
        # is a member with no right.
        for who in ("admin", "asha"):
            for method, path in BODIES:
                r = await _http(ns, who, method, path.replace("{chat_id}", chat)
                                .replace("{insight_id}", MISSING),
                                content=b"\x00 not a body", headers={"content-type": "x/y"})
                assert (r.status_code, _code(r)) == (404, "not_found"), (who, method, path)
    assert _all(ns) == (1, 0, 1, 0)
    # The positive control: the same requests, with the org in the list.
    monkeypatch.setattr(get_settings(), "team_chats_orgs", ns.a, raising=False)
    got = {k: r.status_code for k, r in (await _every_route(ns, "admin", chat)).items()}
    assert got == _OK


@_DB_GATE
async def test_dw1_a_write_is_403_without_the_right(ns) -> None:
    """Asha reads the group, and she still changes nothing."""
    chat = await _group(ns, "asha")
    before = _all(ns)
    got = await _every_route(ns, "asha", chat)
    for name in ("add", "import", "change", "remove"):
        assert (got[name].status_code, _code(got[name])) == (403, "not_allowed"), name
    assert [got[n].status_code for n in ("list", "search", "messages", "insights")] == [200] * 4
    assert _all(ns) == before
    # A 403 says the same for an id that does not exist.
    missing = await _every_route(ns, "asha", MISSING)
    for name in ("import", "change", "remove"):
        assert _answer(missing[name]) == _answer(got[name])


@_DB_GATE
async def test_dw1_a_caller_with_no_member_or_no_chat_feature_gets_nothing(ns) -> None:
    chat = await _group(ns, "admin")
    for name, r in (await _every_route(ns, None, chat)).items():
        assert (r.status_code, _code(r)) == (404, "not_found"), f"the service has no org: {name}"
    for name, r in (await _every_route(ns, "nochat", chat)).items():
        assert (r.status_code, _code(r)) == (403, "not_allowed"), name
    assert _all(ns) == (1, 0, 1, 0)


# ── R8: item 2, the one 404 ─────────────────────────────────────────────────

@_DB_GATE
@pytest.mark.parametrize("who", ["owner", "admin", "ben", "nobody"])
async def test_dw2_a_group_that_the_caller_does_not_read_is_an_unknown_id(ns, who: str) -> None:
    """The owner and the admin hold ``data:org:read`` and manage the group."""
    chat = await _group(ns, "asha")
    await _fill(ns, chat, [_msg("k1", _noon(), "secret words")])
    seen = _rows(ns.p, ns.a, "SELECT id::text FROM team_channel_messages")[0][0]
    gone = await _group(ns, "asha", who, title="Old")
    _admin(ns.p, ns.a, "UPDATE team_channels SET state = 'archived', archived_at = now() "
                       "WHERE id = CAST(:c AS uuid)", c=gone)
    other = await _group(ns, "bob", org=ns.b)
    async def ask(member: str, path: str, cid: str) -> httpx.Response:
        if path == "search":
            return await _search(ns, member, q="secret", chat=cid)
        return await _http(ns, member, "GET", path.format(cid))

    for path in ("/team-chats/{}/messages", f"/team-chats/{{}}/messages?around={seen}",
                 "/team-chats/{}/messages?around=a&before=b", "search"):
        answers = {cid: await ask(who, path, cid)
                   for cid in (MISSING, chat, gone, other, "no-uuid", chat.upper())}
        want = _answer(answers[MISSING])
        assert want[0] == 404
        for cid, r in answers.items():
            assert _answer(r) == want, (path, cid)
        # The positive control: the person whom the admin named.
        assert (await ask("asha", path, chat)).status_code in (200, 422)
    assert await _found(ns, who, q="secret") == []
    assert await _found(ns, "asha", q="secret") == ["secret words"]


@_DB_GATE
async def test_dw2_a_write_gives_one_404_for_each_id_that_is_not_there(ns) -> None:
    gone = await _group(ns, "asha", title="Old")
    assert (await _http(ns, "admin", "DELETE", f"/team-chats/{gone}")).status_code == 200
    other = await _group(ns, "bob", org=ns.b)
    before = _all(ns, ns.b)
    for method, path, kw in (
        ("PATCH", "/team-chats/{}", {"json": {"title": "x"}}),
        ("PATCH", "/team-chats/{}", {"json": {"add_readers": [_email("asha")]}}),
        ("PATCH", "/team-chats/{}", {"json": {"remove_readers": [_email("asha")]}}),
        ("DELETE", "/team-chats/{}", {}),
        ("POST", "/team-chats/{}/import", _form(_export(*_day(2)))),
    ):
        answers = [await _http(ns, "admin", method, path.format(cid), **kw)
                   for cid in (MISSING, gone, other, "no-uuid")]
        assert {_answer(r) for r in answers} == {_answer(answers[0])}, (method, path)
        assert answers[0].status_code == 404 and _code(answers[0]) == "no_chat"
    assert _all(ns, ns.b) == before


@_DB_GATE
async def test_dw2_a_message_of_another_group_is_an_unknown_message(ns) -> None:
    mine, theirs = await _group(ns, "asha"), await _group(ns, "ben", title="Nashik")
    for chat in (mine, theirs):
        await _fill(ns, chat, [_msg("k1", _noon())])
    ids = dict(_rows(ns.p, ns.a, "SELECT channel_id::text, id::text FROM team_channel_messages"))
    for key in ("around", "before", "after"):
        answers = [await _http(ns, "asha", "GET", f"/team-chats/{mine}/messages?{key}={mid}")
                   for mid in (MISSING, ids[theirs], "no-uuid")]
        assert {_answer(r) for r in answers} == {_answer(answers[0])}
        assert (answers[0].status_code, _code(answers[0])) == (404, "no_message")
        r = await _http(ns, "asha", "GET", f"/team-chats/{mine}/messages?{key}={ids[mine]}")
        assert r.status_code == 200, r.text


# ── R8: item 3, another org ─────────────────────────────────────────────────

@_DB_GATE
async def test_dw3_a_member_of_another_org_gets_404_on_each_route(ns) -> None:
    """Bea is the owner of org B, and the flag holds both orgs."""
    chat = await _group(ns, "asha", "admin")
    await _fill(ns, chat, [_msg("k1", _noon(), "secret words")])
    before = _all(ns)
    for who, writes in (("bea", 404), ("bob", 403)):
        got = await _every_route(ns, who, chat)
        missing = await _every_route(ns, who, MISSING)
        for name in ("search", "messages", "insights", "import", "change", "remove"):
            assert _answer(got[name]) == _answer(missing[name]), (who, name)
        assert [got[n].status_code for n in ("search", "messages", "insights")] == [404] * 3
        assert [got[n].status_code for n in ("import", "change", "remove")] == [writes] * 3
        assert chat not in got["list"].text and "Pune sales" not in got["list"].text
        assert await _found(ns, who, q="secret") == []
    assert _all(ns) == before
    # The positive control: the admin of org A on the same id.
    assert {k: r.status_code for k, r in (await _every_route(ns, "admin", chat)).items()} == _OK


@_DB_GATE
async def test_dw3_a_reader_of_another_org_is_no_member_here(ns) -> None:
    r = await _add(ns, readers=[_email("asha"), _email("bob")])
    assert (r.status_code, _code(r)) == (422, "unknown_reader")
    assert r.json()["detail"]["emails"] == [_email("bob")]
    assert _all(ns) == (0, 0, 0, 0)


# ── R8: item 4, the same file again ─────────────────────────────────────────

@_DB_GATE
async def test_dw4_the_same_file_adds_nothing_and_a_later_one_adds_what_is_new(ns) -> None:
    r = await _add(ns, _export(*_day(3)), readers=[_email("asha"), _email("ben")], keep_days="90")
    assert r.status_code == 201, r.text
    chat, counts = r.json()["chat"], r.json()["counts"]
    assert (chat["title"], chat["kind"], chat["keep_days"], chat["message_count"],
            chat["can_read"]) == ("Pune sales", "whatsapp_group", 90, 3, False)
    assert chat["readers"] == [
        {"email": _email("asha"), "name": "Asha Member", "active": True},
        {"email": _email("ben"), "name": "Ben Member", "active": True}]
    assert counts == {
        "read": 3, "added": 3, "skipped": 0, "too_old": 0, "pasted_lines": 0,
        "dropped_lines": 0, "first_at": f"{_noon():%Y-%m-%dT%H:%M:%S}Z",
        "last_at": f"{_noon() + timedelta(minutes=2):%Y-%m-%dT%H:%M:%S}Z"}

    async def again(file: bytes) -> tuple[int, int, int]:
        r = await _later(ns, chat["id"], file)
        assert r.status_code == 200, r.text
        got = r.json()["counts"]
        return got["read"], got["added"], got["skipped"]

    assert await again(_export(*_day(3))) == (3, 0, 3)
    assert _count(ns) == 3
    assert await again(_export(*_day(5))) == (5, 2, 3)
    assert await _texts(ns, "ben", f"/team-chats/{chat['id']}/messages") == [
        f"text {i}" for i in range(5)]
    assert _count(ns, "team_channel_imports") == 3


@_DB_GATE
async def test_dw4_each_import_gives_its_time_zone_and_the_last_one_is_the_default(ns) -> None:
    """A second person's phone can be in another zone. The right zone gives
    each message the same key, and a wrong one doubles the history."""
    kolkata = _noon()
    utc = kolkata - timedelta(hours=5, minutes=30)

    async def again(at: datetime, tz: str | None) -> tuple[int, int]:
        r = await _later(ns, chat, _export(*_day(3, at=at)), tz=tz)
        assert r.status_code == 200, r.text
        return r.json()["counts"]["added"], r.json()["counts"]["skipped"]

    chat = (await _add(ns, _export(*_day(3, at=kolkata)), tz="Asia/Kolkata")).json()[
        "chat"]["id"]
    assert await again(utc, "UTC") == (0, 3), "the same messages, from a phone in UTC"
    # The form names no zone, so the zone of the last import counts.
    assert await again(utc, None) == (0, 3)
    assert await again(kolkata, "Asia/Kolkata") == (0, 3)
    assert await again(kolkata, None) == (0, 3)
    assert await again(utc, None) == (3, 0), "the wrong zone: each message has another key"
    assert _rows(ns.p, ns.a, "SELECT tz FROM team_channel_imports ORDER BY created_at") == [
        ("Asia/Kolkata",), ("UTC",), ("UTC",), *[("Asia/Kolkata",)] * 3]


@_DB_GATE
async def test_dw4_a_group_with_no_import_needs_the_time_zone(ns) -> None:
    chat = await _group(ns, "asha")
    r = await _later(ns, chat, _export(*_day(3)))
    assert (r.status_code, _code(r)) == (422, "bad_timezone")
    assert (await _later(ns, chat, _export(*_day(3)), tz="UTC")).status_code == 200


@_DB_GATE
async def test_dw4_a_message_older_than_the_period_counts_as_too_old(ns) -> None:
    file = _export((_noon(40), "Arun", "old"), (_noon(2), "Arun", "new"))
    for keep, want in (("30", (2, 1, 0, 1)), ("none", (2, 2, 0, 0)), (None, (2, 2, 0, 0))):
        r = await _add(ns, file, keep_days=keep, title=f"group {want} {keep is None}")
        assert r.status_code == 201, r.text
        counts = r.json()["counts"]
        assert tuple(counts[k] for k in ("read", "added", "skipped", "too_old")) == want, keep
        assert r.json()["chat"]["keep_days"] == {"30": 30, "none": None, None: 365}[keep]


# ── R8: item 5, a file that the import refuses ──────────────────────────────

@pytest.fixture
def parsers(ns, monkeypatch) -> list[str]:
    """The name of each parser that a request reaches."""
    seen: list[str] = []
    real_form, real_export = upload._InMemoryParser.parse, imports.parse_export

    async def _form_parser(self: Any) -> Any:
        seen.append("form")
        return await real_form(self)

    def _export_parser(*a: Any, **k: Any) -> Any:
        seen.append("export")
        return real_export(*a, **k)

    monkeypatch.setattr(upload._InMemoryParser, "parse", _form_parser)
    monkeypatch.setattr(imports, "parse_export", _export_parser)
    return seen


def _raw(size: int) -> tuple[bytes, bytes, str]:
    """The head and the tail of a multipart body with a file of *size*."""
    request = httpx.Request("POST", "http://x/", **_form(b"FILE"))
    head, tail = request.read().split(b"FILE")
    return head, tail, request.headers["content-type"]


@_DB_GATE
@pytest.mark.parametrize("path", ["/team-chats", "/team-chats/{}/import"])
async def test_dw5_a_body_over_the_cap_reaches_no_parser(ns, parsers, path: str) -> None:
    """Through the real app. The control comes first: the same caller with a
    small file passes, so the refusal is the size and nothing else."""
    chat = await _group(ns, "asha", title="Target")
    url = path.format(chat)
    r = await _http(ns, "admin", "POST", url, **_form(_export(*_day(3))))
    assert r.status_code in (200, 201), r.text
    assert parsers == ["form", "export"]
    parsers.clear()
    before = _all(ns)

    head, tail, content_type = _raw(0)
    mib = 1024 * 1024
    asked: list[int] = []

    async def chunks() -> AsyncIterator[bytes]:
        yield head
        for i in range(64):
            asked.append(i)
            yield b"x" * mib
        yield tail

    # 1. The body says its size: the route reads none of it.
    r = await _http(ns, "admin", "POST", url, content=chunks(), headers={
        "content-type": content_type, "content-length": str(64 * mib)})
    assert (r.status_code, _code(r)) == (413, "too_large")
    assert asked == [], "no byte of the body was read"
    # 2. The body says no size: the read stops at the cap.
    r = await _http(ns, "admin", "POST", url, content=chunks(),
                    headers={"content-type": content_type})
    assert (r.status_code, _code(r)) == (413, "too_large")
    assert 30 <= len(asked) <= 32, f"the read stopped after {len(asked)} MiB"
    assert parsers == [], "no parser saw the body"
    assert _all(ns) == before
    assert not imports._RUNNING, "the turn of the org is free again"


@_DB_GATE
async def test_dw5_a_member_with_no_right_sends_a_body_that_nobody_reads(ns, parsers) -> None:
    asked: list[int] = []

    async def chunks() -> AsyncIterator[bytes]:
        for i in range(8):
            asked.append(i)
            yield b"x" * 1024

    for url, who, status in (
        ("/team-chats", "asha", 403), ("/team-chats", "nochat", 403), ("/team-chats", None, 404),
        ("/team-chats/search", "nochat", 403), ("/team-chats/search", None, 404),
    ):
        r = await _http(ns, who, "POST", url, content=chunks(),
                        headers={"content-type": "multipart/form-data; boundary=x"})
        assert r.status_code == status, (url, who)
    assert asked == [] and parsers == []


def _zip(**entries: bytes) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in entries.items():
            z.writestr(name.replace("__", "."), data)
    return out.getvalue()


_REFUSED: dict[str, tuple[dict[str, Any], int, str]] = {
    "file_over_the_cap": ({"file": b"x" * (30 * 1024 * 1024 + 1)}, 413, "too_large"),
    "text_over_the_parser_cap": ({"file": b"x" * (26 * 1024 * 1024)}, 413, "too_large"),
    "bad_zip": ({"file": b"PK\x03\x04 broken"}, 422, "zip_bad"),
    "zip_with_no_chat": ({"file": _zip(a__jpg=b"x")}, 422, "zip_no_chat"),
    "zip_with_two_chats": ({"file": _zip(a__txt=b"x", b__txt=b"y")}, 422, "zip_many_chats"),
    "not_an_export": ({"file": b"hello\nthere\n"}, 422, "no_messages"),
    "not_an_export_and_no_order": ({"file": b"hello\n", "date_order": None}, 422, "no_messages"),
    "empty_file": ({"file": b""}, 422, "no_file"),
    "no_file": ({"file": None}, 422, "no_file"),
    "unknown_date_order": (
        {"file": b"04/05/26, 10:00 - Arun: hi\n", "date_order": None}, 409, "date_order_unknown"),
    "bad_date_order": ({"date_order": "ymd"}, 422, "bad_date_order"),
    "no_time_zone": ({"tz": None}, 422, "bad_timezone"),
    "bad_time_zone": ({"tz": "Mars/Base"}, 422, "bad_timezone"),
    "path_as_time_zone": ({"tz": "../../etc/passwd"}, 422, "bad_timezone"),
    "long_time_zone": ({"tz": "x" * 65}, 422, "bad_timezone"),
    "no_title": ({"title": None}, 422, "bad_title"),
    "long_title": ({"title": "x" * 121}, 422, "bad_title"),
    "no_reader": ({"readers": None}, 422, "no_readers"),
    "unknown_reader": ({"readers": ["who@x.test"]}, 422, "unknown_reader"),
    "bad_period": ({"keep_days": "31"}, 422, "bad_keep_days"),
    "period_with_a_sign": ({"keep_days": "+30"}, 422, "bad_keep_days"),
    "too_many_fields": ({"readers": ["a@x.test"] * 521}, 400, "bad_form"),
    "long_field": ({"title": "x" * 5000}, 400, "bad_form"),
}


@_DB_GATE
@pytest.mark.parametrize("case", sorted(_REFUSED))
async def test_dw5_a_bad_upload_is_a_typed_error_and_no_row(ns, case: str) -> None:
    over, status, code = _REFUSED[case]
    over = dict(over)
    file = over.pop("file", _export(*_day(3)))
    r = await _http(ns, "admin", "POST", "/team-chats", **_form(file, **over))
    assert (r.status_code, _code(r)) == (status, code), r.text
    assert len(r.json()["detail"]["message"]) > 10
    assert _all(ns) == (0, 0, 0, 0)
    assert ns.audit == [], "a refused write leaves no audit row"
    # The positive control: the same form with a good file.
    assert (await _add(ns)).status_code == 201


@_DB_GATE
@pytest.mark.parametrize(("content_type", "body"), [
    ("application/json", b"{}"), ("multipart/form-data", b"x"),
    ("multipart/form-data; boundary=x", b"broken"), ("", b"")])
async def test_dw5_a_body_that_is_no_form_is_a_typed_error(ns, content_type, body) -> None:
    r = await _http(ns, "admin", "POST", "/team-chats", content=body,
                    headers={"content-type": content_type} if content_type else {})
    assert (r.status_code, _code(r)) in ((400, "bad_form"), (422, "no_file")), r.text
    assert _all(ns) == (0, 0, 0, 0)


@_DB_GATE
async def test_dw5_a_zip_reads(ns) -> None:
    r = await _add(ns, _zip(**{"WhatsApp Chat__txt": _export(*_day(3))}))
    assert r.status_code == 201, r.text
    assert r.json()["counts"]["added"] == 3


@_DB_GATE
async def test_dw5_a_later_file_of_unknown_order_adds_nothing(ns) -> None:
    chat = (await _add(ns)).json()["chat"]["id"]
    before = _all(ns)
    r = await _later(ns, chat, b"04/05/26, 10:00 - Arun: hi\n", date_order=None)
    assert (r.status_code, _code(r)) == (409, "date_order_unknown")
    assert _all(ns) == before


# ── R8: one import at a time, and one title ─────────────────────────────────

@_DB_GATE
async def test_a_second_import_of_the_org_is_busy_and_reads_no_file(ns, parsers) -> None:
    chat = await _group(ns, "asha", title="Target")
    imports._RUNNING.add(ns.a)
    for url in ("/team-chats", f"/team-chats/{chat}/import"):
        r = await _http(ns, "admin", "POST", url, **_form(_export(*_day(3))))
        assert (r.status_code, _code(r)) == (409, "busy")
    assert parsers == []
    # Another org goes on.
    assert (await _add(ns, who="bea", readers=[_email("bob")])).status_code == 201
    imports._RUNNING.clear()
    assert (await _add(ns)).status_code == 201


@_DB_GATE
async def test_two_imports_run_at_once_and_the_third_reads_no_file(ns, parsers) -> None:
    """Over all the orgs, because one import holds much memory."""
    assert imports.MAX_IMPORTS == 2
    chat = await _group(ns, "asha", title="Target")
    imports._RUNNING.update({"org one", "org two"})
    asked: list[int] = []

    async def chunks() -> AsyncIterator[bytes]:
        asked.append(1)
        yield b"x"

    for url in ("/team-chats", f"/team-chats/{chat}/import"):
        r = await _http(ns, "admin", "POST", url, content=chunks(),
                        headers={"content-type": "multipart/form-data; boundary=x"})
        assert (r.status_code, _code(r)) == (503, "db_busy")
        assert r.headers["retry-after"] == "5"
    assert asked == [] and parsers == []
    # One ends, and the next one runs. Its place is free again after it.
    imports._RUNNING.discard("org two")
    assert (await _add(ns)).status_code == 201
    assert {"org one"} == imports._RUNNING


@_DB_GATE
async def test_an_import_that_takes_too_long_stops_and_saves_nothing(ns, monkeypatch) -> None:
    """The limit is in the place of the import, so a slow file, a slow parse
    and a slow database all end. The browser route waits longer."""
    assert imports.IMPORT_S == 170
    inside: list[tuple[int, ...]] = []
    real = imports.ingest_messages

    async def _slow(db: Any, *a: Any, **k: Any) -> Any:
        counts = await real(db, *a, **k)
        inside.append((await db.execute(
            text("SELECT count(*) FROM team_channel_messages"))).scalar_one())
        await asyncio.sleep(60)
        return counts

    monkeypatch.setattr(imports, "IMPORT_S", 3)
    monkeypatch.setattr(imports, "ingest_messages", _slow)
    r = await asyncio.wait_for(_add(ns), timeout=30)
    assert (r.status_code, _code(r)) == (503, "import_timeout")
    assert inside == [3], "the rows were there"
    assert _all(ns) == (0, 0, 0, 0) and ns.audit == []
    assert not imports._RUNNING, "the place is free again"
    # Another wait that runs out is not this limit.
    async def _other(*a: Any, **k: Any) -> Any:
        raise TimeoutError

    monkeypatch.setattr(imports, "ingest_messages", _other)
    assert (await _add(ns)).status_code == 500
    monkeypatch.setattr(imports, "ingest_messages", real)
    assert (await _add(ns)).status_code == 201


@_DB_GATE
async def test_an_import_lets_its_file_and_its_messages_go(ns, monkeypatch) -> None:
    """The form goes after the parse, and each message goes when the store has
    it. Else one import holds them all until the end."""
    forms: list[weakref.ref[Any]] = []
    rows: list[weakref.ref[Any]] = []
    alive: list[int] = []
    real_form, real_row = imports.read_form, imports.from_export

    async def _form_of(request: Any) -> Any:
        form = await real_form(request)
        forms.append(weakref.ref(form))
        return form

    def _row(message: Any) -> Any:
        alive.append(sum(r() is not None for r in [*forms, *rows]))
        rows.append(weakref.ref(message))
        return real_row(message)

    monkeypatch.setattr(imports, "read_form", _form_of)
    monkeypatch.setattr(imports, "from_export", _row)
    r = await _add(ns, _export(*_day(30)))
    assert (r.status_code, r.json()["counts"]["added"]) == (201, 30)
    assert len(forms) == 1 and len(alive) == 30
    assert alive == [0] * 30, "no file, and no message that went out before"


@_DB_GATE
@pytest.mark.parametrize(("over", "code"), [
    ({"readers": ["who@x.test"]}, "unknown_reader"), ({"readers": None}, "no_readers"),
    ({"title": "PUNE sales "}, "title_taken"), ({"title": " "}, "bad_title")])
async def test_a_wrong_field_fails_before_the_parse(ns, parsers, over, code: str) -> None:
    """The file can hold 100,000 messages, so a wrong email must not wait."""
    await _group(ns, "asha")
    r = await _add(ns, **{"title": "Nashik", **over})
    assert (r.status_code, _code(r)) == (409 if code == "title_taken" else 422, code)
    assert parsers == ["form"], "the messages were not read"
    assert (await _add(ns, title="Nashik")).status_code == 201
    assert parsers == ["form", "form", "export"]


@_DB_GATE
async def test_the_turn_of_the_org_is_in_the_database(ns) -> None:
    """The process can restart, so the check in memory is not the truth."""
    chat = await _group(ns, "asha", title="Target")
    async with _as(ns) as db:
        assert await chat_admin.take_turn(db)
        for r in (await _add(ns), await _later(ns, chat, _export(*_day(3)), tz="UTC"),
                  await _http(ns, "admin", "PATCH", f"/team-chats/{chat}", json={"title": "x"})):
            assert (r.status_code, _code(r)) == (409, "busy"), r.text
        assert _all(ns) == (1, 0, 1, 0)
        # Another org takes its own turn, and a change of the readers needs none.
        assert (await _add(ns, who="bea", readers=[_email("bob")])).status_code == 201
        r = await _http(ns, "admin", "PATCH", f"/team-chats/{chat}",
                        json={"add_readers": [_email("ben")]})
        assert r.status_code == 200, r.text
    assert (await _add(ns)).status_code == 201


@_DB_GATE
async def test_two_requests_at_once_make_one_group(ns, monkeypatch) -> None:
    """With the check in memory off, so that the database is what decides."""
    monkeypatch.setattr(imports, "_one_import", lambda user: nullcontext())
    got = await asyncio.gather(*[_add(ns) for _ in range(3)])
    assert sorted(r.status_code for r in got) == [201, 409, 409], [r.text for r in got]
    assert {_code(r) for r in got if r.status_code == 409} <= {"busy", "title_taken"}
    assert _all(ns) == (1, 3, 1, 1)


@_DB_GATE
async def test_a_second_group_with_the_title_is_refused(ns) -> None:
    first = (await _add(ns)).json()["chat"]["id"]
    for title in ("Pune sales", "  pUNE SALES "):
        r = await _add(ns, title=title)
        assert (r.status_code, _code(r)) == (409, "title_taken"), title
    other = (await _add(ns, title="Nashik")).json()["chat"]["id"]
    r = await _http(ns, "admin", "PATCH", f"/team-chats/{other}", json={"title": "PUNE sales"})
    assert (r.status_code, _code(r)) == (409, "title_taken")
    # Its own title, in another case, is free. So is the title in another org.
    r = await _http(ns, "admin", "PATCH", f"/team-chats/{first}", json={"title": "PUNE sales"})
    assert (r.status_code, r.json()["chat"]["title"]) == (200, "PUNE sales")
    assert (await _add(ns, who="bea", readers=[_email("bob")])).status_code == 201
    # A removed group gives its title back.
    assert (await _http(ns, "admin", "DELETE", f"/team-chats/{first}")).status_code == 200
    assert (await _add(ns)).status_code == 201


@_DB_GATE
async def test_the_readers_are_named_after_the_import(ns, monkeypatch) -> None:
    """A naming locks the row of the member until the commit. So a suspension
    of the member must not wait for the import."""
    held: list[bool] = []
    real = imports.ingest_messages

    def locked() -> bool:
        try:
            _admin(ns.p, ns.a, "SELECT 1 FROM app_user WHERE id = CAST(:u AS uuid) "
                               "FOR UPDATE NOWAIT", u=ns.uid["asha"])
        except OperationalError:
            return True
        return False

    async def _spy(db: Any, *a: Any, **k: Any) -> Any:
        counts = await real(db, *a, **k)
        held.append(locked())
        return counts

    real_readers = imports.store.set_readers

    async def _named(db: Any, *a: Any, **k: Any) -> Any:
        change = await real_readers(db, *a, **k)
        held.append(locked())
        return change

    monkeypatch.setattr(imports, "ingest_messages", _spy)
    monkeypatch.setattr(imports.store, "set_readers", _named)
    r = await _add(ns)
    assert (r.status_code, [x["email"] for x in r.json()["chat"]["readers"]]) == (
        201, [_email("asha")])
    assert held == [False, True], "free during the import, and held from the naming on"


@_DB_GATE
async def test_the_import_runs_in_the_background_lane_and_gives_it_back(ns, monkeypatch) -> None:
    from acb_common import db as shared

    seen: list[bool] = []
    real = imports.ingest_messages

    async def _spy(*a: Any, **k: Any) -> Any:
        seen.append(shared._BACKGROUND.get())
        return await real(*a, **k)

    monkeypatch.setattr(imports, "ingest_messages", _spy)
    chat = (await _add(ns)).json()["chat"]["id"]
    await _later(ns, chat, _export(*_day(3)))
    assert seen == [True, True]

    async def _full(*a: Any, **k: Any) -> Any:
        raise shared.BackgroundSlotTimeout(1, 0.1)

    monkeypatch.setattr(imports, "ingest_messages", _full)
    r = await _add(ns, title="Nashik")
    assert (r.status_code, _code(r)) == (503, "db_busy")
    assert r.headers["retry-after"] == "5"


# ── R8: item 6, a failure in the middle ─────────────────────────────────────

@_DB_GATE
async def test_dw6_a_failure_in_the_middle_leaves_no_group_and_no_row(ns, monkeypatch) -> None:
    """The last write of the import fails in the database, after each message."""
    inside: list[tuple[int, ...]] = []

    async def _broken(db: Any, *a: Any, **k: Any) -> None:
        inside.append(tuple([(await db.execute(text(f"SELECT count(*) FROM {t}"))).scalar_one()
                             for t in _TABLES]))
        await db.execute(text("SELECT CAST(:v AS integer)"), {"v": 1 << 40})

    chat = (await _add(ns, title="Target")).json()["chat"]["id"]
    ns.audit.clear()
    before = _all(ns)
    monkeypatch.setattr(imports, "record_import", _broken)
    assert (await _add(ns)).status_code == 500
    assert (await _later(ns, chat, _export(*_day(9)))).status_code == 500
    # The new group has no reader yet: an import names the readers last.
    assert inside == [(2, 6, 1, 1), (1, 9, 1, 1)], "the rows were there"
    assert _all(ns) == before
    assert ns.audit == []


@_DB_GATE
async def test_dw6_a_failure_of_the_store_is_a_typed_500(ns, monkeypatch) -> None:
    real = imports.ingest_messages

    async def _half(*a: Any, **k: Any) -> Any:
        await real(*a, **k)
        raise IngestError("ingest_failed", "the messages could not be stored")

    monkeypatch.setattr(imports, "ingest_messages", _half)
    r = await _add(ns)
    assert (r.status_code, _code(r)) == (500, "import_failed")
    assert _all(ns) == (0, 0, 0, 0)


@_DB_GATE
async def test_dw6_a_failed_change_changes_nothing(ns) -> None:
    """The first half of each change is good, and the second half is not."""
    chat = (await _add(ns)).json()["chat"]["id"]
    for body, code in (
        ({"title": "Nashik", "keep_days": 31}, "bad_keep_days"),
        ({"remove_readers": [_email("asha")], "add_readers": [_email("ben"), "who@x.test"]},
         "unknown_reader"),
    ):
        r = await _http(ns, "admin", "PATCH", f"/team-chats/{chat}", json=body)
        assert (r.status_code, _code(r)) == (422, code)
    assert _rows(ns.p, ns.a, "SELECT title, keep_days FROM team_channels") == [("Pune sales", 365)]
    assert (await _http(ns, "asha", "GET", f"/team-chats/{chat}/messages")).status_code == 200
    assert (await _http(ns, "ben", "GET", f"/team-chats/{chat}/messages")).status_code == 404
    assert [e.action for e in ns.audit] == ["org.team_chat_added"]


# ── R8: the list ────────────────────────────────────────────────────────────

@_DB_GATE
async def test_the_list_shows_a_member_what_they_read_and_an_admin_all(ns) -> None:
    mine = (await _add(ns, _export(*_day(3)))).json()["chat"]["id"]
    other = (await _add(ns, title="Alpha", readers=[_email("ben")])).json()["chat"]["id"]
    # A member with no group gets an empty list, and no 404.
    r = await _http(ns, "nobody", "GET", "/team-chats")
    assert (r.status_code, r.json()) == (200, {"chats": [], "can_manage": False})

    r = await _http(ns, "asha", "GET", "/team-chats")
    assert r.json() == {"can_manage": False, "chats": [{
        "id": mine, "title": "Pune sales", "kind": "whatsapp_group", "message_count": 3,
        "first_at": f"{_noon():%Y-%m-%dT%H:%M:%S}Z",
        "last_at": f"{_noon() + timedelta(minutes=2):%Y-%m-%dT%H:%M:%S}Z", "can_read": True,
        "live": False}]}

    for who in ("admin", "owner"):
        body = (await _http(ns, who, "GET", "/team-chats")).json()
        assert body["can_manage"] is True
        assert [(c["id"], c["can_read"], c["keep_days"], [x["email"] for x in c["readers"]])
                for c in body["chats"]] == [
            (other, False, 365, [_email("ben")]), (mine, False, 365, [_email("asha")])]
        assert "text 1" not in json.dumps(body)
    # An admin who names themselves reads it, and only then.
    r = await _http(ns, "admin", "PATCH", f"/team-chats/{mine}",
                    json={"add_readers": [_email("admin")]})
    assert (r.status_code, r.json()["chat"]["can_read"]) == (200, True)
    assert len(await _texts(ns, "admin", f"/team-chats/{mine}/messages")) == 3
    assert (await _http(ns, "owner", "GET", f"/team-chats/{mine}/messages")).status_code == 404


@_DB_GATE
async def test_the_list_tells_only_an_admin_that_the_files_are_on(ns, monkeypatch) -> None:
    """FILES-6b (§7.15.9). Off the flag, the answer has the two keys of today."""
    await _add(ns, _export(*_day(1)))
    settings = get_settings()

    async def answer(who: str) -> dict[str, Any]:
        return (await _http(ns, who, "GET", "/team-chats")).json()

    before = {who: await answer(who) for who in ("admin", "owner", "asha")}
    assert all(set(b) == {"chats", "can_manage"} for b in before.values())
    # The files need Connect WhatsApp too, and another org on the flag opens nothing here.
    for connect, orgs in (("", ns.a), (ns.a, ""), (f"{ns.a},{ns.b}", ns.b)):
        monkeypatch.setattr(settings, "team_chats_connect_orgs", connect, raising=False)
        monkeypatch.setattr(settings, "team_chats_files_orgs", orgs, raising=False)
        assert {who: await answer(who) for who in before} == before, (connect, orgs)
    monkeypatch.setattr(settings, "team_chats_files_orgs", ns.a, raising=False)
    assert await answer("asha") == before["asha"], "a member who is no admin"
    for who in ("admin", "owner"):
        assert await answer(who) == {**before[who], "files_on": True}, who


@_DB_GATE
async def test_a_reader_who_is_taken_off_the_list_loses_the_read_at_once(ns) -> None:
    chat = (await _add(ns, readers=[_email("asha"), _email("ben")])).json()["chat"]["id"]
    path = f"/team-chats/{chat}/messages"
    assert (await _http(ns, "ben", "GET", path)).status_code == 200
    r = await _http(ns, "admin", "PATCH", f"/team-chats/{chat}",
                    json={"remove_readers": [_email("ben")]})
    assert (r.status_code, [x["email"] for x in r.json()["chat"]["readers"]]) == (
        200, [_email("asha")]), "the answer gives the list as it is now"
    assert (await _http(ns, "ben", "GET", path)).status_code == 404
    assert (await _http(ns, "ben", "GET", "/team-chats")).json()["chats"] == []
    assert await _found(ns, "ben", q="text") == []
    assert (await _http(ns, "asha", "GET", path)).status_code == 200


# ── R8: the messages of one group ───────────────────────────────────────────

@_DB_GATE
async def test_the_messages_of_one_minute_keep_the_order_of_the_file(ns) -> None:
    """An Android file holds minutes only, so ``sent_at`` alone gives no order."""
    t = _noon()
    said = [(t, "Arun", f"line {i}") for i in range(40)]
    chat = (await _add(ns, _export(*said, (t + timedelta(minutes=1), "Ben", "end")))).json()[
        "chat"]["id"]
    want = [f"line {i}" for i in range(40)] + ["end"]
    assert await _texts(ns, "asha", f"/team-chats/{chat}/messages") == want
    # A later file adds to the same minute, after what was there.
    r = await _later(ns, chat, _export(*said, (t, "Arun", "line 40"),
                                       (t + timedelta(minutes=1), "Ben", "end")))
    assert r.json()["counts"]["added"] == 1
    assert await _texts(ns, "asha", f"/team-chats/{chat}/messages") == [
        *want[:40], "line 40", "end"]


async def _walk(w: Any, chat: str, key: str, start: dict[str, Any], limit: int) -> list[list[str]]:
    """Each page from *start* on, with the id of its edge message."""
    pages, page = [], start
    edge, more = (0, "has_older") if key == "before" else (-1, "has_newer")
    while page[more]:
        r = await _http(w, "asha", "GET", f"/team-chats/{chat}/messages?limit={limit}"
                                          f"&{key}={page['messages'][edge]['id']}")
        assert r.status_code == 200, r.text
        page = r.json()
        assert page["messages"], "a page that says more is never empty"
        pages.append([m["body"] for m in page["messages"]])
    return pages


@_DB_GATE
async def test_the_paging_is_stable_when_many_messages_share_one_time(ns) -> None:
    """130 messages have one ``sent_at``, with one before it and one after."""
    chat, t = await _group(ns, "asha"), _noon()
    want = ["first", *(f"same {i}" for i in range(130)), "last"]
    times = [t - timedelta(minutes=1), *[t] * 130, t + timedelta(minutes=1)]
    await _fill(ns, chat, [_msg(b, at, b) for b, at in zip(want, times, strict=True)])
    path = f"/team-chats/{chat}/messages"
    newest = (await _http(ns, "asha", "GET", path)).json()
    assert [m["body"] for m in newest["messages"]] == want[-50:], "50 is the page"
    assert (newest["has_older"], newest["has_newer"]) == (True, False)
    assert newest["chat"] == {"id": chat, "title": "Pune sales", "kind": "whatsapp_group"}

    back = await _walk(ns, chat, "before", newest, 20)
    got = [b for page in reversed(back) for b in page] + [m["body"] for m in newest["messages"]]
    assert got == want, "each message once, in order"

    first = (await _http(ns, "asha", "GET", f"{path}?limit=20&at=2020-01-01T00:00:00Z")).json()
    assert [m["body"] for m in first["messages"]] == want[:10], "the half after the time"
    assert (first["has_older"], first["has_newer"]) == (False, True)
    ahead = await _walk(ns, chat, "after", first, 33)
    assert want[:10] + [b for page in ahead for b in page] == want

    middle = newest["messages"][0]
    around = (await _http(ns, "asha", "GET", f"{path}?limit=11&around={middle['id']}")).json()
    assert [m["body"] for m in around["messages"]] == [f"same {i}" for i in range(76, 87)]
    assert (around["has_older"], around["has_newer"]) == (True, True)

    at = (await _http(ns, "asha", "GET", f"{path}?limit=4", params={
        "limit": 4, "at": (t + timedelta(minutes=1)).isoformat()})).json()
    assert [m["body"] for m in at["messages"]] == ["same 128", "same 129", "last"]


@_DB_GATE
async def test_a_row_of_a_page_and_the_limits(ns) -> None:
    chat, t = await _group(ns, "asha"), _noon()
    await _fill(ns, chat, [
        *(_msg(f"k{i}", t - timedelta(minutes=i + 1)) for i in range(110)),
        _msg("m", t, "cap", kind="media", media_name="a.jpg", edited=True,
             sender_label=None, sender_address=SECRET_PHONE)])
    path = f"/team-chats/{chat}/messages"
    last = (await _http(ns, "asha", "GET", f"{path}?limit=1")).json()["messages"][0]
    assert uuid.UUID(last.pop("id"))
    assert last == {"sent_at": f"{t:%Y-%m-%dT%H:%M:%S}Z", "kind": "media",
                    "sender": f"+{SECRET_PHONE}", "body": "cap", "media_name": "a.jpg",
                    "voice": None, "edited": True, "file": None}
    assert len((await _http(ns, "asha", "GET", f"{path}?limit=100")).json()["messages"]) == 100
    for bad, code in (
        ("limit=101", "bad_request"), ("limit=0", "bad_request"), ("limit=x", "bad_request"),
        ("around=" + "x" * 65, "bad_request"), (f"around={MISSING}&before={MISSING}", "bad_page"),
        ("at=2026-01-01T00:00:00Z&after=x", "bad_page"), ("at=x", "bad_time"),
    ):
        r = await _http(ns, "asha", "GET", f"{path}?{bad}")
        assert (r.status_code, _code(r)) == (422, code), bad
    empty = await _group(ns, "asha", title="Empty")
    r = await _http(ns, "asha", "GET", f"/team-chats/{empty}/messages")
    assert (r.json()["messages"], r.json()["has_older"], r.json()["has_newer"]) == (
        [], False, False)


@_DB_GATE
async def test_the_same_message_from_two_sources_shows_once(ns) -> None:
    """The minute, the kind and the text are the same. The export came first,
    so its row is the one that shows."""
    chat, t = await _group(ns, "asha"), _noon()
    minutes = [t + timedelta(minutes=i) for i in range(6)]
    await _fill(ns, chat, [
        _msg("e0", minutes[0], "hello"),
        # One source says the same thing twice in one minute: two messages.
        _msg("e1", minutes[1], "ok", sender_label="Arun"),
        _msg("e2", minutes[1], "ok", sender_label="Ben"),
        _msg("e3", minutes[2], "only export"),
        _msg("e4", minutes[3], "photo", kind="media"),
        _msg("e5", minutes[4], "late")])
    # A later file of the same source can add the same words to a minute.
    await _fill(ns, chat, [_msg("e6", minutes[4], "late")])
    ids = dict(_rows(ns.p, ns.a, "SELECT source_key, id::text FROM team_channel_messages"))
    path = f"/team-chats/{chat}/messages"
    alone = ["hello", "ok", "ok", "only export", "photo", "late", "late"]
    assert await _texts(ns, "asha", path) == alone
    await _fill(ns, chat, [
        _msg("t0", minutes[0] + timedelta(seconds=42), "hello"),   # the same
        _msg("t1", minutes[1] + timedelta(seconds=1), "ok"),       # the same
        _msg("t3", minutes[2] + timedelta(seconds=9), "only trial"),  # another text
        _msg("t4", minutes[3] + timedelta(seconds=9), "photo"),    # another kind
        _msg("t5", minutes[5] + timedelta(seconds=9), "late"),     # another minute
    ], source="trial")
    want = [*alone[:4], "only trial", "photo", "photo", "late", "late", "late"]
    assert _count(ns) == 12, "the store keeps both"
    assert await _texts(ns, "asha", path) == want
    # The page edge changes nothing: one message for each page.
    newest = (await _http(ns, "asha", "GET", f"{path}?limit=1")).json()
    walked = await _walk(ns, chat, "before", newest, 1)
    assert [b for page in reversed(walked) for b in page] + ["late"] == want
    # A link to the row that shows still opens at it.
    r = await _http(ns, "asha", "GET", f"{path}?limit=1&around={ids['e0']}")
    assert [m["id"] for m in r.json()["messages"]] == [ids["e0"]]
    # And the search gives each one once, with the id that the page shows.
    for q, body, n in (("hello", "hello", 1), ("ok", "ok", 2), ("photo", "photo", 2)):
        assert await _found(ns, "asha", q=q) == [body] * n, q
    r = await _search(ns, "asha", q="hello")
    assert r.json()["messages"][0]["id"] == ids["e0"]


@_DB_GATE
async def test_a_search_by_a_person_finds_a_message_whose_first_row_names_another(ns) -> None:
    """The two sources show another name for the person. So the row that came
    in first does not answer the search, and the other one does."""
    chat, t = await _group(ns, "asha"), _noon()
    await _fill(ns, chat, [_msg("e", t, "hello", sender_label="Arun E")])
    await _fill(ns, chat, [_msg("t", t, "hello", sender_label="Sales desk")], source="trial")
    ids = dict(_rows(ns.p, ns.a, "SELECT source, id::text FROM team_channel_messages"))
    for asked, want in (({"sender": "sales"}, "trial"), ({"sender": "arun"}, "export"),
                        ({"q": "hello"}, "export")):
        r = await _search(ns, "asha", **asked)
        assert [m["id"] for m in r.json()["messages"]] == [ids[want]], asked
    # Its link opens the group at the place, where the first row shows.
    r = await _http(ns, "asha", "GET", f"/team-chats/{chat}/messages?around={ids['trial']}")
    assert [m["id"] for m in r.json()["messages"]] == [ids["export"]]


# ── R8: item 7, the search ──────────────────────────────────────────────────

@_DB_GATE
async def test_dw7_the_search_finds_the_words_in_the_groups_of_the_caller(ns) -> None:
    pune, nashik = await _group(ns, "asha", "ben"), await _group(ns, "asha", title="Nashik")
    hidden, t = await _group(ns, "nobody", title="Hidden"), _noon()
    await _fill(ns, pune, [
        _msg("1", t, "The Pune ORDER is late"), _msg("2", t + timedelta(hours=1), "order of rice"),
        _msg("3", t + timedelta(hours=2), "50% off_now", sender_label="Ben K"),
        _msg("4", t + timedelta(hours=3), "500 offXnow", sender_label="Ben K"),
        _msg("5", t - timedelta(days=9), "pune order, old"),
        _msg("6", t + timedelta(hours=4), kind="media", media_name="Invoice-77.pdf")])
    await _fill(ns, nashik, [_msg("1", t + timedelta(minutes=5), "Pune order from Nashik")])
    await _fill(ns, hidden, [_msg("1", t, "Pune order, hidden")])

    async def find(**params: Any) -> list[str]:
        r = await _search(ns, "asha", **params)
        assert r.status_code == 200, r.text
        assert (r.json()["read_back_to"], r.json()["more"]) == (None, False)
        return [m["media_name"] or m["body"] for m in r.json()["messages"]]

    both = ["Pune order from Nashik", "The Pune ORDER is late", "pune order, old"]
    assert await find(q="pune order") == both, "each word, any case, newest first, all groups"
    r = await _search(ns, "asha", q="pune")
    assert {frozenset(m) for m in r.json()["messages"]} == {frozenset((
        "id", "sent_at", "kind", "sender", "body", "media_name", "voice", "edited", "file",
        "chat_id", "chat_title"))}, "an answer holds no `seq`"
    assert await find(q="order pune") == both
    assert await find(q="pune order", chat=pune) == both[1:]
    assert await find(q="pune order", chat=pune.upper()) == both[1:]
    # The two special marks of a pattern are plain text.
    assert await find(q="50%") == ["50% off_now"]
    assert await find(q="off_now") == ["50% off_now"]
    assert await find(q="\\") == []
    assert await find(q="invoice-77") == ["Invoice-77.pdf"]
    assert await find(sender="ben") == ["500 offXnow", "50% off_now"]
    assert await find(q="50%", sender="BEN") == ["50% off_now"]
    assert await find(q="50%", sender="arun") == []
    assert await find(q="pune order", after=(t - timedelta(days=1)).isoformat()) == both[:2]
    assert await find(q="pune order", before=(t - timedelta(days=1)).isoformat()) == both[2:]
    # `after` is the first time that counts, and `before` is the first that does not.
    assert await find(q="late", after=t.isoformat()) == ["The Pune ORDER is late"]
    assert await find(q="late", before=t.isoformat()) == []
    assert await find(q="a\x00b" + "x" * 100) == []
    # Each word counts, also the ones after the eighth.
    nine = "the pune order is late pun ord lat e"
    assert len(nine.split()) == 9 and await find(q=nine) == ["The Pune ORDER is late"]
    assert await find(q=f"{nine} nowhere") == []
    assert await find(q="late", chat=None, sender=None, after=None, before=None) == [
        "The Pune ORDER is late"], "null is the same as no key"
    r = await _search(ns, "asha", q="late")
    assert r.json()["messages"][0]["chat_title"] == "Pune sales"
    # Ben reads one group of the three.
    assert await _found(ns, "ben", q="pune") == both[1:]
    assert ns.audit == [], "a search is a read"


@_DB_GATE
async def test_dw7_a_bad_search_is_a_typed_error(ns) -> None:
    chat = await _group(ns, "asha")
    for asked, code in (
        ({}, "no_words"), ({"q": "  "}, "no_words"), ({"chat": MISSING}, "no_words"),
        # A NUL goes out of the words, so a search for one holds no word.
        ({"q": "\x00"}, "no_words"), ({"q": " \x00 ", "sender": "\x00"}, "no_words"),
        ({"q": "x" * 201}, "bad_search"), ({"sender": "x" * 201}, "bad_search"),
        ({"q": ["x"]}, "bad_search"), ({"q": 1}, "bad_search"),
        ({"q": "x", "after": 1700000000}, "bad_search"), ({"q": "x", "after": "soon"}, "bad_time"),
        ({"q": "x", "organization_id": ns.b}, "bad_search"),
    ):
        r = await _search(ns, "asha", **asked)
        assert (r.status_code, _code(r)) == (422, code), asked
    path = "/team-chats/search"
    # Each zone is another moment, so a time with none is a guess.
    for at in ("2026-12-11", "2026-12-11T09:00:00", "0001-01-01T00:00:00+14:00",
               "9999-12-31T23:59:59-14:00"):
        for key in ("after", "before"):
            r = await _search(ns, "asha", q="x", **{key: at})
            assert (r.status_code, _code(r)) == (422, "bad_time"), (key, at)
        r = await _http(ns, "asha", "GET", f"/team-chats/{chat}/messages", params={"at": at})
        assert (r.status_code, _code(r)) == (422, "bad_time"), at
    for at in ("2026-12-11T09:00:00+05:30", "2026-12-11T09:00:00Z"):
        assert (await _search(ns, "asha", q="x", after=at, before=at)).status_code == 200
        r = await _http(ns, "asha", "GET", f"/team-chats/{chat}/messages", params={"at": at})
        assert r.status_code == 200, r.text
    for raw in (b"", b"{", b"[]", b"null", b"\xff\xfe", b"[" * 5000):
        r = await _http(ns, "asha", "POST", path, content=raw)
        assert (r.status_code, _code(r)) == (422, "bad_search"), raw[:9]
    # A refusal says nothing of what came in.
    r = await _search(ns, "asha", q=SECRET_TEXT, after="soon")
    assert r.status_code == 422 and not _leaks(r.text)
    # The cap, with a declared size and with none. The control is below it.
    asked_for: list[int] = []

    async def chunks() -> AsyncIterator[bytes]:
        yield b'{"q": "'
        for i in range(64):
            asked_for.append(i)
            yield b"x" * 1024

    for content in (b'{"q": "' + b"x" * 9000 + b'"}', chunks()):
        r = await _http(ns, "asha", "POST", path, content=content)
        assert (r.status_code, _code(r)) == (413, "too_large")
    assert len(asked_for) < 16, "the read stopped at the cap"
    assert (await _search(ns, "asha", q="x" * 200)).status_code == 200
    # The old way is gone, so no word stands in a URL.
    assert (await _http(ns, "asha", "GET", f"{path}?q=x")).status_code == 405


@_DB_GATE
async def test_dw7_the_search_gives_50_rows_and_says_that_there_are_more(ns) -> None:
    chat, t = await _group(ns, "asha"), _noon()
    await _fill(ns, chat, [_msg(f"k{i}", t - timedelta(minutes=i), f"word {i}")
                           for i in range(51)])
    body = (await _search(ns, "asha", q="word")).json()
    assert [m["body"] for m in body["messages"]] == [f"word {i}" for i in range(50)]
    assert body["more"] is True
    body = (await _search(ns, "asha", q="word 4")).json()
    assert (len(body["messages"]), body["more"]) == (14, False)


async def _pages(w: Any, **asked: Any) -> list[list[str]]:
    """Each page of a search, by ``before_id``."""
    pages: list[list[str]] = []
    last: str | None = None
    for _ in range(10):
        r = await _search(w, "asha", **asked, before_id=last)
        assert r.status_code == 200, r.text
        pages.append([m["body"] for m in r.json()["messages"]])
        if not r.json()["more"]:
            return pages
        last = r.json()["messages"][-1]["id"]
    raise AssertionError(f"the pages have no end: {[len(p) for p in pages]}")


@_DB_GATE
async def test_dw7_the_search_pages_when_many_messages_share_one_time(ns) -> None:
    """130 hits in two groups have one ``sent_at``. A time cannot say where a
    page ends, and the id of the last message does."""
    one, two, t = await _group(ns, "asha"), await _group(ns, "asha", title="Nashik"), _noon()
    hidden = await _group(ns, "ben", title="Hidden")
    await _fill(ns, one, [_msg("old", t - timedelta(days=1), "word old")])
    for i in range(13):
        await _fill(ns, (one, two)[i % 2], [_msg(f"k{i}-{j}", t, f"word {i * 10 + j}")
                                            for j in range(10)])
    await _fill(ns, hidden, [_msg("h", t, "word hidden")])
    pages = await _pages(ns, q="word")
    assert [len(p) for p in pages] == [50, 50, 31]
    assert [b for p in pages for b in p] == [
        *(f"word {i}" for i in reversed(range(130))), "word old"], "each one once, in order"
    # It works with a filter too, and in one group.
    assert [len(p) for p in await _pages(ns, q="word", chat=one)] == [50, 21]
    # A message that the caller does not read is an unknown one, and so is a
    # message of a group that the search does not hold.
    ids = {b: m for b, m in _rows(ns.p, ns.a, "SELECT body, id::text FROM team_channel_messages")}
    for asked in ({"before_id": ids["word hidden"]}, {"before_id": "no-uuid"},
                  {"before_id": ids["word 10"], "chat": one}):
        r = await _search(ns, "asha", q="word", **asked)
        missing = await _search(ns, "asha", q="word", before_id=MISSING)
        assert _answer(r) == _answer(missing) and _code(r) == "no_message", asked
    r = await _search(ns, "nobody", q="word", before_id=ids["word old"])
    assert (r.status_code, _code(r)) == (404, "no_message")


@_DB_GATE
async def test_dw7_a_message_of_two_sources_is_on_one_page(ns, monkeypatch) -> None:
    """The row that came in first ends page 1. The other one is next in the
    order, and page 2 must not show it."""
    monkeypatch.setattr(chat_messages, "SEARCH_ROWS", 1)
    chat, t = await _group(ns, "asha"), _noon()
    await _fill(ns, chat, [_msg("t", t + timedelta(seconds=40), "word")], source="trial")
    await _fill(ns, chat, [_msg("e", t, "word"), _msg("old", t - timedelta(hours=1), "word old")])
    assert await _pages(ns, q="word") == [["word"], ["word old"]]


@_DB_GATE
async def test_dw7_the_search_says_how_far_back_it_read(ns, monkeypatch) -> None:
    """Each group has its own limit. ``read_back_to`` is the newest message
    that the search left out, over all the groups."""
    assert chat_messages.SEARCH_SCAN == 20_000
    monkeypatch.setattr(chat_messages, "SEARCH_SCAN", 3)
    one, two, t = await _group(ns, "asha"), await _group(ns, "asha", title="Nashik"), _noon()

    async def back(**params: Any) -> tuple[list[str], str | None]:
        r = await _search(ns, "asha", **{"q": "word", **params})
        return [m["body"] for m in r.json()["messages"]], r.json()["read_back_to"]

    def stamp(at: datetime) -> str:
        return f"{at:%Y-%m-%dT%H:%M:%S}Z"

    await _fill(ns, one, [_msg(f"k{i}", t - timedelta(hours=i), f"word {i}") for i in range(3)])
    assert await back() == (["word 0", "word 1", "word 2"], None), "it read it all"
    await _fill(ns, one, [_msg("k3", t - timedelta(hours=3), "word 3")])
    await _fill(ns, two, [_msg(f"k{i}", t - timedelta(days=1, hours=i), f"word d{i}")
                          for i in range(5)])
    words, left = await back()
    assert words == ["word 0", "word 1", "word 2", "word d0", "word d1", "word d2"]
    assert left == stamp(t - timedelta(hours=3)), "the newest one that it left out"
    # A filter of a date moves the window, and a rare word does not.
    assert (await back(q="word 0"))[1] == left
    assert await back(after=(t - timedelta(hours=2)).isoformat()) == (words[:3], None)
    words, left = await back(before=(t - timedelta(days=1)).isoformat())
    assert (words, left) == (["word d1", "word d2", "word d3"], stamp(t - timedelta(days=1, hours=4)))


@_DB_GATE
async def test_dw7_a_search_that_takes_too_long_is_a_typed_503(ns) -> None:
    """Another session locks the table, so the statement waits until its own
    time limit. The limit is the real one: 3 seconds."""
    chat = await _group(ns, "asha")
    await _fill(ns, chat, [_msg("k1", _noon(), SECRET_TEXT)])
    assert chat_messages.SEARCH_TIMEOUT_MS == 3_000
    with ns.p.admin_engine.begin() as c:
        c.execute(text("LOCK TABLE team_channel_messages IN ACCESS EXCLUSIVE MODE"))
        # The lock ends after this block. So only the limit ends the statement.
        r = await asyncio.wait_for(_search(ns, "asha", q="price"), timeout=30)
    assert (r.status_code, _code(r)) == (503, "search_timeout")
    # The limit is LOCAL: the next search of the pool is not late.
    assert await _found(ns, "asha", q="price") == [SECRET_TEXT]


def _nodes(plan: dict[str, Any]) -> Iterator[dict[str, Any]]:
    yield plan
    for child in plan.get("Plans", ()):
        yield from _nodes(child)


@_DB_GATE
async def test_dw7_the_statements_of_the_reads_use_the_index(ns, app_engine) -> None:  # noqa: F811
    """The statements of the code, as the app role under FORCE RLS. Two groups
    hold 25,000 messages each. The one setting is ``random_page_cost``, at the
    price of an SSD, as ``test_dw10`` of ``test_team_chats_r8.py`` says."""
    ids = [await _group(ns, "asha", title=f"g{i}") for i in range(2)]
    for chat in ids:
        _admin(ns.p, ns.a,
               "INSERT INTO team_channel_messages (organization_id, channel_id, source, "
               "source_key, sent_at, kind, sender_label, body) SELECT CAST(:o AS uuid), "
               "CAST(:c AS uuid), 'export', 'k' || i, now() - (25001 - i) * interval '1 minute', "
               "'text', 'Arun', repeat('word ', 20) || i FROM generate_series(1, 25000) i", c=chat)
    _admin(ns.p, ns.a, "ANALYZE team_channel_messages")
    month = datetime.now(UTC) - timedelta(days=5)
    scan = {"ids": ids, "scan": 20_000}
    rare = {**scan, "n": 51, "matches": 200, "words": ["%24999%"], "sender": None}
    place = {"cid": ids[0], "at": month, "seq": 1, "n": 51}
    statements = {
        "found": (chat_messages.found_sql(), rare),
        "found in the dates": (chat_messages.found_sql(after=True, before=True), {
            **rare, "after": month, "before": datetime.now(UTC)}),
        "found after a place": (chat_messages.found_sql(place=True), {
            **rare, "at": month, "seq": 1}),
        "read back": (chat_messages.read_back_sql(), scan),
        "read back after a place": (chat_messages.read_back_sql(place=True), {
            **scan, "at": month, "seq": 1}),
        "newest": (chat_messages._NEWEST_SQL, {"cid": ids[0], "n": 51}),
        "older": (chat_messages._OLDER_SQL, place),
        "newer": (chat_messages._NEWER_SQL, place),
    }
    for name, (sql, params) in statements.items():
        with app_engine.begin() as c:
            assert tuple(c.execute(text(
                "SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user"
            )).one()) == (False, False)
            c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": ns.a})
            c.execute(text("SET LOCAL random_page_cost = 1.1"))
            got = c.execute(text(f"EXPLAIN (ANALYZE, FORMAT JSON) {sql}"), params).scalar_one()
        plan = (got if isinstance(got, list) else json.loads(got))[0]
        scans = [n for n in _nodes(plan["Plan"])
                 if n.get("Relation Name") == "team_channel_messages"]
        # The first one is the read. The second one is the look for a message
        # of another source, and it runs once for each row that is left.
        assert scans, name
        for node in scans:
            assert node["Node Type"] in ("Index Scan", "Index Only Scan"), (name, plan)
            assert node["Index Name"] == "idx_team_channel_messages_newest", (name, plan)
            cond = node["Index Cond"]
            assert "organization_id" in cond and "channel_id" in cond, (name, cond)
        if len(scans) > 1:
            assert "sent_at" in scans[-1]["Index Cond"], (name, scans[-1]["Index Cond"])
        print(f"EXPLAIN {name}: {[s['Node Type'] for s in scans]}, "
              f"{plan['Execution Time']:.0f} ms")
    body = (await _search(ns, "asha", q="24999")).json()
    assert len(body["messages"]) == 2 and body["read_back_to"] is not None


# ── R8: item 8, the sweep ───────────────────────────────────────────────────

@_DB_GATE
async def test_dw8_the_sweep_deletes_what_is_older_than_the_period(ns, monkeypatch) -> None:
    """With the flag off, in both orgs, in batches of two rows."""
    monkeypatch.setattr(get_settings(), "team_chats_orgs", "", raising=False)
    monkeypatch.setattr(sweep, "BATCH", 2)
    now = datetime.now(UTC)

    def aged(*days: float) -> list[SourceMessage]:
        return [_msg(f"d{d}", now - timedelta(days=d), f"day {d}") for d in days]

    short = await _group(ns, "asha", title="Short")
    no_end = await _group(ns, "asha", title="No end")
    other = await _group(ns, "bob", org=ns.b)
    for chat, org in ((short, ns.a), (no_end, ns.a), (other, ns.b)):
        # The group has no end yet, so the store takes each one.
        await _fill(ns, chat, aged(1, 29.9, 30.1, 31, 60, 89, 91, 400, 900), org=org)
    _admin(ns.p, ns.a, "UPDATE team_channels SET keep_days = 30 WHERE id = CAST(:c AS uuid)",
           c=short)
    _admin(ns.p, ns.b, "UPDATE team_channels SET keep_days = 90 WHERE id = CAST(:c AS uuid)",
           c=other)

    def held(chat: str, org: str) -> list[str]:
        return [r[0] for r in _rows(ns.p, org, "SELECT body FROM team_channel_messages WHERE "
                                               "channel_id = CAST(:c AS uuid) "
                                               "ORDER BY sent_at DESC", c=chat)]

    async with tenant_engine_scope(ns.dsn):
        assert await sweep.sweep_once() == 7 + 3
        assert held(short, ns.a) == ["day 1", "day 29.9"]
        assert held(other, ns.b) == ["day 1", "day 29.9", "day 30.1", "day 31", "day 60", "day 89"]
        assert len(held(no_end, ns.a)) == 9
        assert await sweep.sweep_once() == 0


@_DB_GATE
async def test_dw8_one_bad_org_does_not_stop_the_sweep_of_another(ns, monkeypatch) -> None:
    for org, who in ((ns.a, "asha"), (ns.b, "bob")):
        chat = await _group(ns, who, org=org)
        await _fill(ns, chat, [_msg("old", datetime.now(UTC) - timedelta(days=99))], org=org)
        _admin(ns.p, org, "UPDATE team_channels SET keep_days = 30")
    real = sweep.sweep_org

    async def _bad(org: str) -> int:
        if org == ns.a:
            raise RuntimeError("bad org")
        return await real(org)

    monkeypatch.setattr(sweep, "sweep_org", _bad)
    async with tenant_engine_scope(ns.dsn):
        assert await sweep.sweep_once() == 1
    assert (_count(ns), _count(ns, org=ns.b)) == (1, 0)


@_DB_GATE
async def test_dw8_a_batch_reads_the_period_again(ns) -> None:
    """The admin takes the end off the period while a sweep runs."""
    chat = await _group(ns, "asha")
    await _fill(ns, chat, [_msg("old", datetime.now(UTC) - timedelta(days=99))])
    async with tenant_engine_scope(ns.dsn):
        assert await sweep._delete_batch(ns.a, chat, 30) == 0, "the period is not 30 any more"
        _admin(ns.p, ns.a, "UPDATE team_channels SET keep_days = 30")
        assert await sweep._delete_batch(ns.b, chat, 30) == 0, "another org"
        assert await sweep._delete_batch(ns.a, chat, 30) == 1


# ── R8: the changes ─────────────────────────────────────────────────────────

@_DB_GATE
async def test_a_change_of_each_field(ns) -> None:
    chat = (await _add(ns)).json()["chat"]["id"]
    path = f"/team-chats/{chat}"

    async def change(**body: Any) -> dict[str, Any]:
        r = await _http(ns, "admin", "PATCH", path, json=body)
        assert r.status_code == 200, r.text
        return r.json()["chat"]

    got = await change(title="  Nashik ")
    assert (got["title"], got["keep_days"], len(got["readers"])) == ("Nashik", 365, 1)
    # A key that is absent changes nothing, and null is "no end".
    assert (await change(keep_days=None))["keep_days"] is None
    assert (await change(title="Pune"))["keep_days"] is None
    assert (await change(keep_days=90))["keep_days"] == 90
    got = await change(add_readers=[_email("ben").upper(), _email("asha")])
    assert [x["email"] for x in got["readers"]] == [_email("asha"), _email("ben")]
    assert got["message_count"] == 3
    # A person who is not on the list, and nobody at all, changes nothing.
    got = await change(remove_readers=[_email("nobody"), "who@x.test", "a\x00@x.test"])
    assert len(got["readers"]) == 2
    got = await change(remove_readers=[f" {_email('asha').upper()} "], add_readers=[_email("owner")])
    assert [x["email"] for x in got["readers"]] == [_email("ben"), _email("owner")]

    before = _all(ns)
    for body, status, code in (
        ({}, 422, "bad_change"), ({"org": ns.b}, 422, "bad_change"),
        ({"organization_id": ns.b, "title": "x"}, 422, "bad_change"),
        ({"keep_days": "90"}, 422, "bad_change"), ({"keep_days": True}, 422, "bad_change"),
        ([], 422, "bad_change"), ({"add_readers": None}, 422, "bad_change"),
        # The whole list is gone: a page that is out of date would give a
        # removed person the read again.
        ({"readers": [_email("asha")]}, 422, "bad_change"),
        # The people change at once, and the rest can wait for an import.
        ({"title": "x", "remove_readers": [_email("ben")]}, 422, "bad_change"),
        ({"keep_days": 30, "add_readers": [_email("asha")]}, 422, "bad_change"),
        ({"add_readers": [_email("asha")], "remove_readers": [f" {_email('asha').upper()}"]},
         422, "bad_change"),
        ({"add_readers": [], "remove_readers": []}, 422, "bad_change"),
        ({"keep_days": 31}, 422, "bad_keep_days"), ({"title": " "}, 422, "bad_title"),
        ({"add_readers": [" "]}, 422, "no_readers"),
        ({"add_readers": [_email("bob")]}, 422, "unknown_reader"),
    ):
        r = await _http(ns, "admin", "PATCH", path, json=body)
        assert (r.status_code, _code(r)) == (status, code), body
    for raw in (b"", b"{", b"\xff\xfe"):
        r = await _http(ns, "admin", "PATCH", path, content=raw)
        assert (r.status_code, _code(r)) == (422, "bad_change"), raw
    r = await _http(ns, "admin", "PATCH", path, content=b" " * (129 * 1024))
    assert (r.status_code, _code(r)) == (413, "too_large")
    assert _all(ns) == before


@_DB_GATE
async def test_a_change_of_the_readers_waits_for_no_import(ns) -> None:
    """§4: a person whom the admin takes off loses the read at once. An import
    of the group holds its row and the turn of the org here."""
    chat = await _group(ns, "asha", "ben")
    path = f"/team-chats/{chat}"
    async with _as(ns) as db:
        assert await chat_admin.take_turn(db)
        await ingest_messages(db, chat, "export", [_msg("k1", _noon())])
        r = await asyncio.wait_for(_http(ns, "admin", "PATCH", path, json={
            "remove_readers": [_email("ben")], "add_readers": [_email("nobody")]}), timeout=30)
        assert r.status_code == 200, r.text
        assert [x["email"] for x in r.json()["chat"]["readers"]] == [
            _email("asha"), _email("nobody")]
        assert (await _http(ns, "ben", "GET", f"{path}/messages")).status_code == 404
        assert (await _http(ns, "nobody", "GET", f"{path}/messages")).status_code == 200
        # The control: the import does hold up a change of the group.
        r = await _http(ns, "admin", "PATCH", path, json={"title": "x"})
        assert (r.status_code, _code(r)) == (409, "busy")


@_DB_GATE
async def test_the_last_reader_and_a_suspended_one_may_go(ns) -> None:
    chat = await _group(ns, "asha", "ben")
    path = f"/team-chats/{chat}"
    status = "UPDATE app_user SET status = :s WHERE id = CAST(:u AS uuid)"
    try:
        # By the database alone, so the row of the reader is still there.
        _admin(ns.p, ns.a, status, s="suspended", u=ns.uid["ben"])
        shown = (await _http(ns, "admin", "GET", "/team-chats")).json()["chats"][0]["readers"]
        assert [(x["email"], x["active"]) for x in shown] == [
            (_email("asha"), True), (_email("ben"), False)]
        r = await _http(ns, "admin", "PATCH", path, json={"remove_readers": [_email("ben")]})
        assert r.status_code == 200, r.text
    finally:
        _admin(ns.p, ns.a, status, s="active", u=ns.uid["ben"])
    r = await _http(ns, "admin", "PATCH", path, json={"remove_readers": [_email("asha")]})
    assert (r.status_code, r.json()["chat"]["readers"]) == (200, [])
    assert (await _http(ns, "asha", "GET", "/team-chats")).json()["chats"] == []
    assert _all(ns) == (1, 0, 0, 0)


@_DB_GATE
async def test_a_removal_takes_the_person_off_one_group_only(ns) -> None:
    one, two = await _group(ns, "asha", "ben"), await _group(ns, "asha", "ben", title="Nashik")
    r = await _http(ns, "admin", "PATCH", f"/team-chats/{one}",
                    json={"remove_readers": [_email("ben")]})
    assert r.status_code == 200, r.text
    read = (await _http(ns, "ben", "GET", "/team-chats")).json()["chats"]
    assert [c["id"] for c in read] == [two]
    assert _all(ns) == (2, 0, 3, 0)


@_DB_GATE
async def test_a_naming_holds_the_status_of_the_member(ns) -> None:
    """A naming and a suspension take turns. Else a suspension at the same
    time drops the naming before it is there, and it stays."""
    chat = await _group(ns, "asha")

    def free() -> bool:
        try:
            # The lock of a change of the status.
            _admin(ns.p, ns.a, "SELECT 1 FROM app_user WHERE id = CAST(:u AS uuid) "
                               "FOR NO KEY UPDATE NOWAIT", u=ns.uid["ben"])
        except OperationalError:
            return False
        return True

    async with _as(ns) as db:
        assert free()
        assert await add_readers(db, chat, [_email("ben")], added_by=_email("admin")) == (
            _email("ben"),)
        assert not free()
    assert free()


@_DB_GATE
async def test_a_person_whose_address_has_no_utf_8_is_a_typed_error(ns) -> None:
    """A lone surrogate is good JSON, and it has no UTF-8."""
    chat = await _group(ns, "asha")
    for key, status in (("add_readers", 422), ("remove_readers", 200)):
        r = await _http(ns, "admin", "PATCH", f"/team-chats/{chat}",
                        content=b'{"%s": ["a\\ud800@x.test"]}' % key.encode())
        assert r.status_code == status, r.text
        if status == 422:
            assert _code(r) == "unknown_reader"
            assert r.json()["detail"]["emails"] == ["a?@x.test"]
    assert _all(ns) == (1, 0, 1, 0)


@_DB_GATE
async def test_the_two_time_limits_end_with_their_transaction(ns) -> None:
    """A limit that stays on the connection goes to the next request of the
    pool, and that one can be of another company."""
    from acb_common.db import bind_tenant, release_tenant, tenant_session

    asked = text("SELECT pg_backend_pid(), current_setting('lock_timeout'), "
                 "current_setting('statement_timeout')")
    async with tenant_engine_scope(ns.dsn):
        token = bind_tenant(ns.a)
        try:
            async with tenant_session() as db:
                pid, *before = (await db.execute(asked)).one()
            async with core.write_session(turn=False) as db:
                held = (await db.execute(asked)).one()
                assert (held[0], held[1]) == (pid, "5s")
            await _group_search(ns)
            async with tenant_session() as db:
                after = (await db.execute(asked)).one()
        finally:
            release_tenant(token)
    assert after[0] == pid, "it is the same connection"
    assert list(after[1:]) == before


async def _group_search(w: Any) -> None:
    """One search in the bound org, on the pool of the caller."""
    from acb_common.db import tenant_session

    async with tenant_session() as db:
        made = await create_channel(db, title="Limits", created_by=_email("owner"),
                                    readers=[_email("asha")])
        channels = await readable_channels(db, _email("asha"))
        assert [c.id for c in channels] == [made.id]
        await chat_messages.search(db, channels, q="x")
        assert (await db.execute(text("SHOW statement_timeout"))).scalar_one() == "3s"


@_DB_GATE
async def test_a_remove_takes_the_history(ns) -> None:
    keep = (await _add(ns, title="Keep")).json()["chat"]["id"]
    chat = (await _add(ns)).json()["chat"]["id"]
    r = await _http(ns, "admin", "DELETE", f"/team-chats/{chat}")
    assert (r.status_code, r.json()) == (200, {"status": "removed", "id": chat})
    assert _all(ns) == (2, 3, 1, 1)
    assert [c["id"] for c in (await _http(ns, "admin", "GET", "/team-chats")).json()["chats"]] == [
        keep]
    assert (await _http(ns, "asha", "GET", f"/team-chats/{chat}/messages")).status_code == 404


@_DB_GATE
async def test_a_write_that_an_import_holds_is_busy(ns, monkeypatch) -> None:
    """An import locks the row of its group. A remove then waits a short time
    and says so."""
    monkeypatch.setattr(core, "LOCK_MS", 200)
    chat = await _group(ns, "asha")
    with ns.p.admin_engine.begin() as c:
        c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": ns.a})
        c.execute(text("SELECT 1 FROM team_channels FOR NO KEY UPDATE"))
        r = await asyncio.wait_for(
            _http(ns, "admin", "DELETE", f"/team-chats/{chat}"), timeout=30)
        assert (r.status_code, _code(r)) == (409, "busy")
    assert (await _http(ns, "admin", "DELETE", f"/team-chats/{chat}")).status_code == 200


# ── R8: item 9, the audit ───────────────────────────────────────────────────

@_DB_GATE
async def test_dw9_each_write_leaves_an_audit_row_with_no_text(ns) -> None:
    t = _noon()
    file = _export((t, SECRET_NAME, SECRET_TEXT), (t, f"+{SECRET_PHONE}", "hi"))
    chat = (await _add(ns, file, title=SECRET_TITLE)).json()["chat"]["id"]
    assert (await _later(ns, chat, file)).status_code == 200
    path = f"/team-chats/{chat}"
    for body in ({"title": f"{SECRET_TITLE} 2"}, {"keep_days": 30},
                 {"add_readers": [_email("admin")], "remove_readers": [_email("asha")]}):
        assert (await _http(ns, "admin", "PATCH", path, json=body)).status_code == 200
    assert (await _http(ns, "admin", "DELETE", path)).status_code == 200
    # The reads, and the writes that a rule refused, leave none.
    await _http(ns, "asha", "GET", "/team-chats")
    await _search(ns, "asha", q="order")
    await _http(ns, "asha", "DELETE", path)
    await _http(ns, "admin", "DELETE", path)
    await _http(ns, "bea", "DELETE", path)

    assert [(e.action, e.payload) for e in ns.audit] == [
        ("org.team_chat_added", {"keep_days": 365, "readers": [_email("asha")], "added": 2,
                                 "too_old": 0}),
        ("org.team_chat_imported", {"added": 0, "skipped": 2, "too_old": 0}),
        ("org.team_chat_changed", {"title_changed": True}),
        ("org.team_chat_changed", {"keep_days": 30}),
        ("org.team_chat_changed", {"readers_added": [_email("admin")],
                                   "readers_removed": [_email("asha")]}),
        ("org.team_chat_removed", {"messages": 2, "imports": 2, "readers": 1}),
    ]
    for e in ns.audit:
        assert (e.actor, e.target, e.organization_id) == (
            f"user:{_email('admin')}", f"team_chat:{chat}", ns.a)
        assert not _leaks(repr(e))


# ── R8: no text in a log ────────────────────────────────────────────────────

def _leaks(shown: str) -> list[str]:
    return [s for s in (SECRET_TEXT, SECRET_NAME, SECRET_PHONE, SECRET_TITLE) if s in shown]


@pytest.fixture
def logs(ns, monkeypatch, caplog):
    """Each log line of the package and of the routes while the test runs. The
    logger of a module is a new one, so a cached one cannot hide a line."""
    caplog.set_level(logging.DEBUG)
    for module in (ingest, sweep, imports):
        monkeypatch.setattr(module, "_log", structlog.get_logger("tc2b"))
    with structlog.testing.capture_logs() as events:
        yield lambda: "\n".join([*(json.dumps(e, default=str) for e in events),
                                 *(r.getMessage() for r in caplog.records),
                                 *(r.exc_text or "" for r in caplog.records)])


@_DB_GATE
async def test_no_log_line_holds_a_text_a_name_a_phone_or_a_title(ns, logs) -> None:
    t = _noon()
    file = _export((t, SECRET_NAME, SECRET_TEXT), (t, f"+{SECRET_PHONE}", "hi"))
    chat = (await _add(ns, file, title=SECRET_TITLE)).json()["chat"]["id"]
    path = f"/team-chats/{chat}"
    await _later(ns, chat, file)
    await _http(ns, "admin", "PATCH", path, json={"title": f"{SECRET_TITLE} 2"})
    await _add(ns, file, title=f"{SECRET_TITLE} 2")
    for url in ("/team-chats", f"{path}/messages"):
        assert (await _http(ns, "asha", "GET", url)).status_code == 200
    assert await _found(ns, "asha", q="price", sender=SECRET_NAME) == [SECRET_TEXT]
    _admin(ns.p, ns.a, "UPDATE team_channels SET keep_days = 1")
    _admin(ns.p, ns.a, "UPDATE team_channel_messages SET sent_at = now() - interval '9 days'")
    async with tenant_engine_scope(ns.dsn):
        assert await sweep.sweep_once() == 2
    await _http(ns, "admin", "DELETE", path)
    shown = logs()
    assert "team_chats.ingested" in shown and "team_chats.swept" in shown
    assert not _leaks(shown), shown


@_DB_GATE
async def test_a_refused_import_logs_one_line_with_a_code_and_nothing_private(ns, logs) -> None:
    """TC-L4: each import that does not succeed gives ONE ``import_refused``
    line, and one that succeeds gives ONE ``import_done`` line."""
    t = _noon()
    file = _export((t, SECRET_NAME, SECRET_TEXT), (t, f"+{SECRET_PHONE}", "hi"))
    made = await _add(ns, file, title=SECRET_TITLE)
    chat = made.json()["chat"]["id"]
    new = await _add(ns, b"hello\nthere\n", title=f"{SECRET_TITLE} two")
    later = await _later(ns, chat, b"hello\nthere\n")
    assert (new.status_code, later.status_code) == (422, 422)
    shown = logs()
    lines = [json.loads(x) for x in shown.splitlines() if x.startswith("{")]
    refused = [e for e in lines if e.get("event") == "team_chats.import_refused"]
    assert [(e["code"], e["status"], e["kind"]) for e in refused] == [
        ("no_messages", 422, "new"), ("no_messages", 422, "later")]
    assert refused[1]["channel_id"] == chat and refused[0]["organization_id"] == str(ns.a)
    assert all(e["log_level"] == "info" for e in refused)
    done = [e for e in lines if e.get("event") == "team_chats.import_done"]
    assert len(done) == 1 and done[0]["kind"] == "new" and done[0]["added"] == 2
    assert not _leaks(shown), shown


@_DB_GATE
@pytest.mark.parametrize("where", ["title", "search"])
async def test_a_database_error_holds_no_value(ns, logs, monkeypatch, where: str) -> None:
    """The text of a database error holds the values of the statement. The
    route turns it into one that holds none, with no link to the first one."""
    chat = await _group(ns, "asha", title="Target")
    await _fill(ns, chat, [_msg("k", _noon())])
    # Each statement names a column that does not exist.
    if where == "title":
        monkeypatch.setattr(chat_admin, "_TITLE_SQL", chat_admin._TITLE_SQL.replace(
            "AND state = 'active'", "AND no_such_column = 'active'"))
        call = _form(_export(*_day(3)), title=SECRET_TITLE)
        args: tuple[Any, ...] = ("admin", "POST", "/team-chats")
    else:
        real = chat_messages.found_sql
        monkeypatch.setattr(chat_messages, "found_sql",
                            lambda **k: real(**k).replace("n.media_name", "n.no_such_column"))
        call = {"json": {"q": SECRET_TEXT}}
        args = ("asha", "POST", "/team-chats/search")
    with pytest.raises(Exception) as exc:
        await _http(ns, *args, raises=True, **call)
    trace = "".join(traceback.format_exception(exc.value))
    assert isinstance(exc.value, core.TeamChatsDatabaseError), trace
    assert str(exc.value) == "ProgrammingError:42703"
    assert exc.value.__cause__ is None and exc.value.__context__ is None
    assert not _leaks(trace), trace
    assert not _leaks(logs())


@_DB_GATE
@pytest.mark.parametrize("name", ["_INSERT_CHANNEL_SQL", "_PEOPLE_SQL", "_READABLE_SQL"])
async def test_a_refusal_of_the_store_is_a_503_and_never_a_500(
        ns, logs, monkeypatch, name: str) -> None:
    """``TeamStoreError``: the database refused a statement of the store."""
    from gateway.team_channels import chat_read, store

    before = _all(ns)
    module = chat_read if name == "_READABLE_SQL" else store
    monkeypatch.setattr(module, name, f"SELECT no_such_column /* {name} */")
    for r in (await _add(ns, title=SECRET_TITLE), *(
            [await _http(ns, "asha", "GET", "/team-chats"), await _search(ns, "asha", q="x"),
             await _http(ns, "asha", "GET", f"/team-chats/{MISSING}/messages")]
            if name == "_READABLE_SQL" else [])):
        assert (r.status_code, _code(r)) == (503, "store_failed"), r.text
    assert _all(ns) == before
    assert not _leaks(logs())


@_DB_GATE
async def test_the_read_rule_is_asked_on_each_request(ns, monkeypatch) -> None:
    """A read that stops asking gives its group to everyone. Both reads of
    messages ask the one rule, and the empty answer closes each one."""
    chat = await _group(ns, "asha")
    await _fill(ns, chat, [_msg("k1", _noon(), "word")])
    asked: list[str] = []

    async def _none(db: Any, email: str) -> tuple[()]:
        asked.append(email)
        return ()

    from gateway.routes.team_chats import reads

    assert core.readable_channels is readable_channels is reads.readable_channels
    monkeypatch.setattr(core, "readable_channels", _none)
    monkeypatch.setattr(reads, "readable_channels", _none)
    assert (await _http(ns, "asha", "GET", f"/team-chats/{chat}/messages")).status_code == 404
    assert await _found(ns, "asha", q="word") == []
    assert (await _http(ns, "asha", "GET", "/team-chats")).json()["chats"] == []
    assert asked == [_email("asha")] * 3
