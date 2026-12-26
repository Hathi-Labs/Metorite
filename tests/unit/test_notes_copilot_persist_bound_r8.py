"""Task 4778 slice D (task 4956, HIGH: tenancy): the live copilot writes its
audit trail in the tenant of its meeting (R8).

``copilot._persist`` records each suggestion and each consult fact of the
live loop in ``copilot_event``. Before this slice it opened the unbound
``get_db()``. Under FORCE RLS, as the app role, its read of ``live_session``
saw no row, so it returned and wrote nothing. Nothing logged it. So the
audit trail of the copilot stayed empty.

Now ``_persist`` takes the org from ``live.job_meeting_org`` (the SECURITY
DEFINER ``notes_meeting_org``). It binds that org, writes in ONE
``_tenant_session()`` and releases the tenant before it returns.

The suite runs the REAL ``_persist`` and ``_run`` on the phase-4 promoted
two-org scratch database, as the non-privileged app role, so FORCE RLS binds.
The live transcript, the model stages, the agent consult and the log are
fakes.

Fences (R7):

* ``notes-copilot-persist-own-org``: a persist for a meeting of org A writes
  one ``copilot_event`` row in org A, with or without an ambient org A.
* ``notes-copilot-persist-no-cross-org``: an ambient tenant of org B writes
  nothing for a meeting of org A. Org B never reads an event of org A.
* ``notes-copilot-persist-unresolved``: a meeting that does not resolve
  writes nothing, opens no session and logs one warning.
* ``notes-copilot-persist-swallows``: a failed write logs
  ``notes.copilot_persist_failed`` and raises nothing.
* ``notes-copilot-persist-released``: after a persist, the ambient tenant is
  the one from before the call.
* ``notes-copilot-no-unbound-seam``: ``copilot`` holds no ``_get_db``.

Run (a PRIVATE ladder database)::

    ~/lanes/r8run timeout 600 uv run pytest \\
        tests/unit/test_notes_copilot_persist_bound_r8.py -q -rs

Without the database every test here SKIPS, and the run reads green. A skip
is not a pass.
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common.db import bind_tenant, current_tenant, release_tenant
from sqlalchemy import text

from tests.unit import _r8_lists as r8_lists
from tests.unit._tenant_ladder import tenant_engine_scope

# ``promoted`` is a fixture, used by name.
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _APP_ROLE,
    _DB_GATE,
    promoted,
)

pytestmark = _DB_GATE

#: The tenant resolver of a notes job. Production grants it to ``acb_app``
#: only, so the fixture grants it to the suite's app role.
_FN = "public.notes_meeting_org(uuid)"


class _Log:
    """A fake log. It records each warning by event name."""

    def __init__(self) -> None:
        self.warnings: list[tuple[str, dict[str, Any]]] = []

    def warning(self, event: str, **kw: Any) -> None:
        self.warnings.append((event, kw))

    def info(self, *_a: Any, **_kw: Any) -> None:
        return None

    def debug(self, *_a: Any, **_kw: Any) -> None:
        return None

    def exception(self, event: str, **kw: Any) -> None:
        self.warnings.append((event, kw))

    error = exception


def _seed(c: Any, org: str, owner: str) -> str:
    """One live meeting with a live session in ``org``."""
    mid = str(uuid.uuid4())
    c.execute(text(
        "INSERT INTO meeting (id, organization_id, platform, start_at, title, "
        "status, owner_email) VALUES (CAST(:m AS uuid), CAST(:o AS uuid), "
        "'meet', now(), 'Pricing', 'recording', :own)"),
        {"m": mid, "o": org, "own": owner})
    c.execute(text(
        "INSERT INTO live_session (meeting_id, organization_id, source, "
        "owner_email, status) VALUES (CAST(:m AS uuid), CAST(:o AS uuid), "
        "'bot', :own, 'live')"),
        {"m": mid, "o": org, "own": owner})
    return mid


@pytest.fixture
def rig(promoted, monkeypatch):  # noqa: F811
    """A live meeting in org A and one in org B."""
    from gateway.routes.notes import copilot, live

    p = promoted
    tag = uuid.uuid4().hex[:8]
    owner_a, owner_b = f"cpp-a-{tag}@c.test", f"cpp-b-{tag}@c.test"
    with p.admin_engine.begin() as c:
        c.execute(text(f"GRANT EXECUTE ON FUNCTION {_FN} TO {_APP_ROLE}"))
        a = _seed(c, p.org_a, owner_a)
        b = _seed(c, p.org_b, owner_b)

    log = _Log()
    opened: list[str | None] = []
    real_session = copilot._tenant_session

    @asynccontextmanager
    async def _counted_session(*a_: Any, **kw: Any) -> AsyncIterator[Any]:
        opened.append(current_tenant())
        async with real_session(*a_, **kw) as db:
            yield db

    monkeypatch.setattr(copilot, "_tenant_session", _counted_session)
    monkeypatch.setattr(copilot, "_log", log)
    monkeypatch.setattr(live, "_log", log)

    yield SimpleNamespace(p=p, org_a=p.org_a, org_b=p.org_b, a=a, b=b,
                          log=log, opened=opened, copilot=copilot)

    from gateway.routes.notes import copilot_context

    copilot_context._CACHE.clear()
    with p.admin_engine.begin() as c:
        ids = [a, b]
        c.execute(text("DELETE FROM copilot_event WHERE meeting_id = "
                       "ANY(CAST(:ids AS uuid[]))"), {"ids": ids})
        c.execute(text("DELETE FROM live_session WHERE meeting_id = "
                       "ANY(CAST(:ids AS uuid[]))"), {"ids": ids})
        c.execute(text("DELETE FROM meeting WHERE id = ANY(CAST(:ids AS uuid[]))"),
                  {"ids": ids})


@asynccontextmanager
async def _app_role(rig: Any, org: str | None = None) -> AsyncIterator[None]:
    """Point the shared engine at the app role. Bind ``org`` when given."""
    token = bind_tenant(org) if org else None
    try:
        url = rig.p.app_url.render_as_string(hide_password=False)
        async with tenant_engine_scope(url):
            yield
    finally:
        release_tenant(token)


def _ev(word: str, **kw: Any) -> dict[str, Any]:
    return {"kind": "suggestion", "text": f"Say {word}",
            "refs": {"topic": word}, "token_cost": 7, **kw}


async def _persist(rig: Any, meeting_id: str, ev: dict[str, Any], *,
                   ambient: str | None = None) -> None:
    async with _app_role(rig, ambient):
        await rig.copilot._persist(meeting_id, ev)
        assert current_tenant() == ambient, "_persist leaked its binding"


def _events(rig: Any) -> list[tuple[str, str, str, str, int]]:
    """Every event of the two meetings, read as the admin (no RLS)."""
    with rig.p.admin_engine.begin() as c:
        rows = c.execute(text(
            "SELECT CAST(meeting_id AS text), CAST(organization_id AS text), "
            "kind, text, token_cost FROM copilot_event WHERE meeting_id = "
            "ANY(CAST(:ids AS uuid[])) ORDER BY created_at, kind"),
            {"ids": [rig.a, rig.b]}).fetchall()
    return [tuple(r) for r in rows]


def _uncounted_session() -> Any:
    """A session bound to the ambient tenant. The suite does not count it."""
    from gateway.routes.notes.core import _tenant_session

    return _tenant_session()


def _warnings(rig: Any) -> list[str]:
    return [event for event, _kw in rig.log.warnings]


# ── notes-copilot-persist-own-org ────────────────────────────────────────────


@pytest.mark.parametrize("ambient", ["none", "same"])
async def test_a_persist_writes_one_row_in_the_org_of_the_meeting(
        rig, ambient) -> None:
    await _persist(rig, rig.a, _ev("alpha"),
                   ambient=None if ambient == "none" else rig.org_a)
    assert _events(rig) == [(rig.a, rig.org_a, "suggestion", "Say alpha", 7)]
    assert rig.opened == [rig.org_a]
    assert _warnings(rig) == []


# ── notes-copilot-persist-no-cross-org ───────────────────────────────────────


async def test_an_ambient_tenant_of_another_org_writes_nothing(rig) -> None:
    await _persist(rig, rig.a, _ev("alpha"), ambient=rig.org_b)
    assert _events(rig) == []
    assert rig.opened == [], "a mismatched tenant opened a session"
    assert _warnings(rig) == ["notes.job_org_mismatch"]


async def test_each_org_reads_only_its_own_events(rig) -> None:
    await _persist(rig, rig.a, _ev("alpha"))
    await _persist(rig, rig.b, _ev("bravo"))
    assert sorted(_events(rig)) == sorted([
        (rig.a, rig.org_a, "suggestion", "Say alpha", 7),
        (rig.b, rig.org_b, "suggestion", "Say bravo", 7),
    ])
    sql = text("SELECT text FROM copilot_event WHERE meeting_id = "
               "ANY(CAST(:ids AS uuid[])) ORDER BY text")
    for org, mine in ((rig.org_a, ["Say alpha"]), (rig.org_b, ["Say bravo"])):
        async with _app_role(rig, org), _uncounted_session() as db:
            got = [r[0] for r in (await db.execute(
                sql, {"ids": [rig.a, rig.b]})).fetchall()]
        assert got == mine, f"org {org} read an event of the other org"


# ── notes-copilot-persist-unresolved ─────────────────────────────────────────


@pytest.mark.parametrize("meeting_id", ["not-a-uuid", "missing"],
                         ids=["non-uuid", "no-row"])
async def test_an_unresolved_meeting_writes_nothing(rig, meeting_id) -> None:
    mid = str(uuid.uuid4()) if meeting_id == "missing" else meeting_id
    await _persist(rig, mid, _ev("alpha"))
    assert _events(rig) == []
    assert rig.opened == [], "an unresolved meeting opened a session"
    assert _warnings(rig) == ["notes.job_org_unresolved"]


async def test_a_meeting_with_no_live_session_writes_nothing(rig) -> None:
    with rig.p.admin_engine.begin() as c:
        c.execute(text("UPDATE live_session SET status = 'ended' "
                       "WHERE meeting_id = CAST(:m AS uuid)"), {"m": rig.a})
    await _persist(rig, rig.a, _ev("alpha"))
    assert _events(rig) == []
    assert rig.opened == [rig.org_a]
    assert _warnings(rig) == []


# ── notes-copilot-persist-swallows ───────────────────────────────────────────


async def test_a_failed_write_logs_and_raises_nothing(rig) -> None:
    """Postgres refuses a NUL byte in ``text``. The real write fails."""
    await _persist(rig, rig.a, _ev("alpha", text="bad\x00text"))
    assert _events(rig) == []
    assert _warnings(rig) == ["notes.copilot_persist_failed"]
    [(_event, kw)] = rig.log.warnings
    assert len(kw["error"]) <= 200
    # The next write still lands. The failure did not poison the copilot.
    await _persist(rig, rig.a, _ev("alpha"))
    assert _events(rig) == [(rig.a, rig.org_a, "suggestion", "Say alpha", 7)]


# ── the live loop end to end ─────────────────────────────────────────────────


async def test_the_live_loop_persists_the_fact_and_the_suggestion(
        rig, monkeypatch) -> None:
    """The real ``_run``, with one window that acts and asks one consult.
    The loop runs unbound. Each persist binds the org of the meeting."""
    from gateway.routes.notes import copilot_context, live_transcript
    from gateway.routes.notes.copilot_policy import GateDecision

    async def _subscribe(_mid: str):
        yield {"text": "What is the price?", "speaker_label": "S1"}

    async def _decide(*_a: Any, **_kw: Any):
        return True, "price", "What is the list price?", 5

    async def _craft(*_a: Any, **_kw: Any):
        return "Quote the list price", 7

    seen: list[str | None] = []

    async def _consult(_q: str, *_meeting: str) -> dict[str, str]:
        seen.append(current_tenant())
        return {"tasks": "List price is 10"}

    class _Windower:
        def push(self, seg: dict) -> Any:
            return SimpleNamespace(text=seg["text"], speakers=["S1"])

    monkeypatch.setattr(live_transcript, "subscribe", _subscribe)
    monkeypatch.setattr(rig.copilot, "Windower", _Windower)
    monkeypatch.setattr(rig.copilot, "gate",
                        lambda *_a, **_kw: GateDecision(True, "test"))
    monkeypatch.setattr(rig.copilot, "_decide", _decide)
    monkeypatch.setattr(rig.copilot, "_craft", _craft)
    monkeypatch.setattr(copilot_context, "consult", _consult)
    rig.copilot._BUSES.pop(rig.a, None)
    try:
        async with _app_role(rig):
            await rig.copilot._run(rig.a)
            assert current_tenant() is None
    finally:
        rig.copilot._BUSES.pop(rig.a, None)
    assert sorted(_events(rig)) == sorted([
        (rig.a, rig.org_a, "fact", "TASKS: List price is 10", 0),
        (rig.a, rig.org_a, "suggestion", "Quote the list price", 12),
    ])
    assert seen == [None], "the consult ran with a tenant bound by _persist"
    assert "notes.copilot_persist_failed" not in _warnings(rig)


# ── notes-copilot-no-unbound-seam ────────────────────────────────────────────


def test_the_copilot_module_holds_no_unbound_seam() -> None:
    from gateway.routes.notes import copilot

    assert not hasattr(copilot, "_get_db"), (
        "copilot.py imports the unbound get_db() again")


def test_this_suite_is_in_the_r8_must_run_list() -> None:
    assert ("tests/unit/test_notes_copilot_persist_bound_r8.py"
            in r8_lists.must_run())
