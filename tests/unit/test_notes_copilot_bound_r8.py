"""Task 4778 slice C (HIGH: tenancy): the live copilot reads in the tenant of
its meeting (R8).

``copilot._run`` is a fire-and-forget task. Before this slice it read the
settings of the owner, the agenda, the context pack and the deep flag on the
unbound ``get_db()``. Under FORCE RLS, as the app role, each read saw no row.
So the copilot ran with the default sensitivity, no instructions, no agenda
and an empty pack, and it said nothing about it.

Now ``copilot._read_start`` takes the org from ``live.job_meeting_org`` (the
SECURITY DEFINER ``notes_meeting_org``). It binds that org, reads in ONE
``_tenant_session()``, closes the session and releases the tenant before the
live loop starts.

The suite runs the REAL ``_read_start`` and ``_run`` on the phase-4 promoted
two-org scratch database, as the non-privileged app role, so FORCE RLS binds.
The live transcript, the agent fan-out and the log are fakes. The unbound
``_get_db`` of each copilot module raises, so a path that falls back to it
fails the case.

Fences (R7):

* ``notes-copilot-reads-own-org``: a run for a meeting of org A reads the
  sensitivity, the instructions, the template key, the agenda and the pack
  (brief, attendees, a past meeting, an open action) of org A.
* ``notes-copilot-no-cross-org``: the settings and the agenda of org B never
  reach a run for a meeting of org A, and the reverse.
* ``notes-copilot-unresolved-stops`` (task 5060): a failed org lookup, a
  meeting that does not resolve, or an ambient tenant of another org gives
  no start, and the run stops. It opens no session, makes no model call and
  never subscribes to the transcript. The resolver logs its warning, and
  the copilot logs ``notes.copilot_start_read_failed``. Nothing raises.
* ``notes-copilot-legacy-owner`` (task 5060): a meeting with no owner, from
  before migration 95, reads the settings of the member who started its
  live session. With no such member, the run stops.
* ``notes-copilot-failed-read-stops`` (task 5060): a failed start read
  returns no start, and ``_run`` stops. A real statement timeout at the
  deep flag, the settings, the agenda or the pack read makes no model call,
  no suggestion and no ``copilot_event``. It logs
  ``notes.copilot_start_read_failed``. The stop status carries
  ``refs.stopped``. A healthy start runs with the strict sensitivity and
  the instructions of the member.
* ``notes-copilot-failed-read-no-cache`` (task 5004): a statement that
  fails in the shared transaction leaves no pack in the cache. The next
  bound read, as the owner ``/context`` route makes it, builds the full pack.
* ``notes-copilot-tenant-released``: after the reads, the ambient tenant is
  the one from before the call. The agent fan-out runs after the session
  closes, in the org of the meeting.
* ``notes-copilot-unbound-path-unchanged``: ``settings.load_for_meeting``
  with no ``db`` still reads on the unbound session. The branch stays for
  any caller that has no bound session.

Run (a PRIVATE ladder database)::

    ~/lanes/r8run timeout 600 uv run pytest \\
        tests/unit/test_notes_copilot_bound_r8.py -q -rs

Without the database every test here SKIPS, and the run reads green. A skip
is not a pass.
"""

from __future__ import annotations

import json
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
DEV = "dev@acme-copilot.test"
TEMPLATE = "pricing_call"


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


def _seed(c: Any, org: str, owner: str, word: str) -> dict[str, str]:
    """One owner with settings, a live meeting with a brief and an agenda,
    and one past meeting with an open action. ``word`` marks each value, so
    a leak names its org."""
    mid, past = str(uuid.uuid4()), str(uuid.uuid4())
    people = [{"name": "Dev", "email": DEV}]
    c.execute(text(
        "INSERT INTO app_user (email, display_name, role, status, "
        "organization_id) VALUES (:e, :e, 'employee', 'active', "
        "CAST(:o AS uuid))"), {"e": owner, "o": org})
    c.execute(text(
        "INSERT INTO meeting (id, organization_id, platform, start_at, title, "
        "status, owner_email, attendees, copilot_brief, agenda, template_key) "
        "VALUES (CAST(:m AS uuid), CAST(:o AS uuid), 'meet', now(), "
        "'Pricing', 'recording', :own, CAST(:att AS jsonb), :brief, "
        "CAST(:ag AS jsonb), :tpl)"),
        {"m": mid, "o": org, "own": owner, "att": json.dumps(people),
         "brief": f"Brief {word}",
         "ag": json.dumps([{"title": f"Price {word}"},
                           {"title": f"Dates {word}"}]),
         "tpl": TEMPLATE})
    c.execute(text(
        "INSERT INTO meeting (id, organization_id, platform, start_at, title, "
        "status, owner_email, attendees, summary_md) VALUES "
        "(CAST(:m AS uuid), CAST(:o AS uuid), 'meet', now() - interval '7 days', "
        ":t, 'ready', :own, CAST(:att AS jsonb), :s)"),
        {"m": past, "o": org, "own": owner, "att": json.dumps(people),
         "t": f"Kickoff {word}", "s": f"We agreed {word}."})
    c.execute(text(
        "INSERT INTO action_item (meeting_id, organization_id, description, "
        "confidence, status, kind) VALUES (CAST(:m AS uuid), CAST(:o AS uuid), "
        ":d, 0.9, 'draft', 'task')"),
        {"m": past, "o": org, "d": f"Send the deck {word}"})
    c.execute(text(
        "INSERT INTO live_session (meeting_id, organization_id, source, "
        "owner_email, status, deep_context) VALUES (CAST(:m AS uuid), "
        "CAST(:o AS uuid), 'bot', :own, 'live', false)"),
        {"m": mid, "o": org, "own": owner})
    c.execute(text(
        "INSERT INTO copilot_config (organization_id, owner_email, "
        "instructions, copilot_sensitivity, template_instructions) VALUES "
        "(CAST(:o AS uuid), :e, :i, :s, CAST(:ti AS jsonb))"),
        {"o": org, "e": owner, "i": f"I sell {word}",
         "s": "high" if word == "alpha" else "low",
         "ti": json.dumps({TEMPLATE: f"Flag the {word} discount"})})
    return {"meeting": mid, "past": past}


@pytest.fixture
def rig(promoted, monkeypatch):  # noqa: F811
    """A live meeting in org A and one in org B, each with its own values."""
    from gateway.routes.notes import (
        copilot,
        copilot_agenda,
        copilot_context,
        live,
    )
    from gateway.routes.notes import settings as notes_settings

    p = promoted
    tag = uuid.uuid4().hex[:8]
    owner_a, owner_b = f"cop-a-{tag}@c.test", f"cop-b-{tag}@c.test"
    with p.admin_engine.begin() as c:
        c.execute(text(f"GRANT EXECUTE ON FUNCTION {_FN} TO {_APP_ROLE}"))
        a = _seed(c, p.org_a, owner_a, "alpha")
        b = _seed(c, p.org_b, owner_b, "bravo")

    log = _Log()
    calls: dict[str, list[Any]] = {"unbound": [], "fanout": [], "open": [],
                                   "settings_unbound": []}
    sessions = {"open": 0}
    real_session = copilot._tenant_session
    real_settings_db = notes_settings._get_db
    allow = {"settings_unbound": False}

    @asynccontextmanager
    async def _counted_session(*a: Any, **kw: Any) -> AsyncIterator[Any]:
        calls["open"].append(current_tenant())
        sessions["open"] += 1
        try:
            async with real_session(*a, **kw) as db:
                yield db
        finally:
            sessions["open"] -= 1

    def _no_unbound(where: str):
        async def _raise():
            calls["unbound"].append((where, current_tenant()))
            raise AssertionError(f"{where} opened the unbound get_db()")
        return _raise

    async def _settings_db():
        if allow["settings_unbound"]:
            calls["settings_unbound"].append(current_tenant())
            return await real_settings_db()
        calls["unbound"].append(("settings", current_tenant()))
        raise AssertionError("settings opened the unbound get_db()")

    async def _fanout(people: list[str]) -> dict[str, str]:
        calls["fanout"].append((current_tenant(), sessions["open"], list(people)))
        return {"tasks": "Open task"}

    monkeypatch.setattr(copilot, "_tenant_session", _counted_session)
    # Slice D removed the unbound ``_get_db`` from ``copilot``. The fence of
    # that is ``test_notes_copilot_persist_bound_r8.py``.
    monkeypatch.setattr(copilot_agenda, "_get_db", _no_unbound("copilot_agenda"))
    monkeypatch.setattr(copilot_context, "_get_db", _no_unbound("copilot_context"))
    monkeypatch.setattr(notes_settings, "_get_db", _settings_db)
    monkeypatch.setattr(copilot_context, "_system_context", _fanout)
    monkeypatch.setattr(copilot, "_log", log)
    monkeypatch.setattr(live, "_log", log)
    copilot_context._CACHE.clear()

    yield SimpleNamespace(p=p, org_a=p.org_a, org_b=p.org_b, a=a, b=b,
                          owner_a=owner_a, owner_b=owner_b, log=log,
                          calls=calls, allow=allow, copilot=copilot,
                          settings=notes_settings, ctx=copilot_context)

    copilot_context._CACHE.clear()
    with p.admin_engine.begin() as c:
        ids = [a["meeting"], a["past"], b["meeting"], b["past"]]
        c.execute(text("DELETE FROM copilot_event WHERE meeting_id = "
                       "ANY(CAST(:ids AS uuid[]))"), {"ids": ids})
        c.execute(text("DELETE FROM live_session WHERE meeting_id = "
                       "ANY(CAST(:ids AS uuid[]))"), {"ids": ids})
        c.execute(text("DELETE FROM action_item WHERE meeting_id = "
                       "ANY(CAST(:ids AS uuid[]))"), {"ids": ids})
        c.execute(text("DELETE FROM meeting WHERE id = ANY(CAST(:ids AS uuid[]))"),
                  {"ids": ids})
        c.execute(text("DELETE FROM copilot_config WHERE owner_email = ANY(:e)"),
                  {"e": [owner_a, owner_b]})
        c.execute(text("DELETE FROM app_user WHERE email = ANY(:e)"),
                  {"e": [owner_a, owner_b]})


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


async def _start(rig: Any, meeting_id: str, *, ambient: str | None = None):
    async with _app_role(rig, ambient):
        got = await rig.copilot._read_start(meeting_id)
        assert current_tenant() == ambient, "_read_start leaked its binding"
    return got


def _set_deep(rig: Any, meeting_id: str) -> None:
    with rig.p.admin_engine.begin() as c:
        c.execute(text("UPDATE live_session SET deep_context = true "
                       "WHERE meeting_id = CAST(:m AS uuid)"), {"m": meeting_id})


def _warnings(rig: Any) -> list[str]:
    return [event for event, _kw in rig.log.warnings]


# ── notes-copilot-reads-own-org ──────────────────────────────────────────────


@pytest.mark.parametrize("ambient", ["none", "same"])
async def test_a_run_reads_the_values_of_its_own_org(rig, ambient) -> None:
    pack, agenda, cfg, template_key = await _start(
        rig, rig.a["meeting"], ambient=None if ambient == "none" else rig.org_a)
    assert cfg.copilot_sensitivity == "high"
    assert cfg.copilot_instructions == "I sell alpha"
    assert template_key == TEMPLATE
    assert rig.settings.effective_instructions(cfg, template_key) == (
        "I sell alpha\nFlag the alpha discount")
    assert [i["title"] for i in agenda] == ["Price alpha", "Dates alpha"]
    assert pack.brief == "Brief alpha"
    assert pack.attendees == ["Dev"]
    assert len(pack.past) == 1 and "Kickoff alpha" in pack.past[0]
    assert pack.open_actions == ["Send the deck alpha"]
    assert pack.systems == {}, "the fan-out ran with deep_context off"
    # ONE bound session, in the org of the meeting, and no unbound read.
    assert rig.calls["open"] == [rig.org_a]
    assert rig.calls["unbound"] == []
    assert rig.calls["fanout"] == []
    assert _warnings(rig) == []


# ── notes-copilot-no-cross-org ───────────────────────────────────────────────


async def test_org_b_values_never_reach_a_run_of_org_a(rig) -> None:
    got_a = await _start(rig, rig.a["meeting"])
    got_b = await _start(rig, rig.b["meeting"])
    for (pack, agenda, cfg, _tpl), mine, other in (
        (got_a, "alpha", "bravo"), (got_b, "bravo", "alpha"),
    ):
        blob = json.dumps({"pack": pack.as_prompt(), "agenda": agenda,
                           "cfg": cfg.model_dump()})
        assert mine in blob
        assert other not in blob, f"a value of the other org leaked: {other}"
    assert got_a[2].copilot_sensitivity == "high"
    assert got_b[2].copilot_sensitivity == "low"
    assert rig.calls["open"] == [rig.org_a, rig.org_b]
    assert rig.calls["unbound"] == []


# ── notes-copilot-unresolved-stops ───────────────────────────────────────────


@pytest.mark.parametrize("meeting_id", ["not-a-uuid", "missing"],
                         ids=["non-uuid", "no-row"])
async def test_an_unresolved_meeting_stops_the_start(rig, meeting_id) -> None:
    """Task 5060. Before the fix, it gave the defaults and the run went on."""
    mid = str(uuid.uuid4()) if meeting_id == "missing" else meeting_id
    got = await _start(rig, mid)
    assert got is None, "an unresolved meeting gave a start with the defaults"
    assert _warnings(rig) == ["notes.job_org_unresolved",
                              "notes.copilot_start_read_failed"]
    assert rig.calls["open"] == [], "an unresolved meeting opened a session"
    assert rig.calls["unbound"] == []


async def test_an_ambient_tenant_of_another_org_stops_the_start(rig) -> None:
    got = await _start(rig, rig.a["meeting"], ambient=rig.org_b)
    assert got is None, "a tenant mismatch gave a start with the defaults"
    assert _warnings(rig) == ["notes.job_org_mismatch",
                              "notes.copilot_start_read_failed"]
    assert rig.calls["open"] == []


# ── notes-copilot-failed-read-stops ──────────────────────────────────────────


async def test_a_failed_read_gives_no_start_and_one_warning(
        rig, monkeypatch) -> None:
    async def _boom(*_a: Any, **_kw: Any):
        raise RuntimeError("x" * 500)

    monkeypatch.setattr(rig.ctx, "get", _boom)
    got = await _start(rig, rig.a["meeting"])
    assert got is None, "a failed read gave a start with the defaults"
    assert _warnings(rig) == ["notes.copilot_start_read_failed"]
    [(_event, kw)] = rig.log.warnings
    assert len(kw["error"]) == 200
    assert rig.calls["open"] == [rig.org_a]


# ── notes-copilot-failed-read-no-cache ───────────────────────────────────────


async def _time_out(db: Any) -> None:
    """One statement that hits a statement timeout. Postgres then aborts the
    transaction, so each later statement in it fails."""
    await db.execute(text("SET LOCAL statement_timeout = '20ms'"))
    await db.execute(text("SELECT pg_sleep(2)"))


@pytest.mark.parametrize("where", ["first-read", "pack-read"])
async def test_a_failed_statement_leaves_no_pack_in_the_cache(
        rig, monkeypatch, where) -> None:
    """Task 5004. Before the fix, the failed build stored an empty pack
    marked bound. The owner route then showed that empty pack."""
    fail = {"on": True}
    if where == "first-read":
        real_deep = rig.copilot._deep_context

        async def _deep(mid: str, db: Any) -> bool:
            if fail["on"]:
                try:
                    await _time_out(db)
                except Exception:
                    return False
            return await real_deep(mid, db)

        monkeypatch.setattr(rig.copilot, "_deep_context", _deep)
    else:
        real_read = rig.ctx._read_local_context

        async def _read(db: Any, meeting_id: str):
            if fail["on"]:
                await _time_out(db)
            return await real_read(db, meeting_id)

        monkeypatch.setattr(rig.ctx, "_read_local_context", _read)

    mid = rig.a["meeting"]
    got = await _start(rig, mid)
    # Task 5060: a failed read stops the run, so no start comes back.
    assert got is None
    assert rig.ctx._CACHE == {}, "a failed build left a pack in the cache"

    # The owner route reads in its own bound session, with the cache as the
    # copilot left it. It builds the full pack and stores it.
    fail["on"] = False
    async with _app_role(rig, rig.org_a), rig.copilot._tenant_session() as db:
        pack = await rig.ctx.get(mid, db=db)
    assert pack.brief == "Brief alpha", "the route served an empty pack"
    assert not pack.failed
    assert list(rig.ctx._CACHE) == [(rig.org_a, mid)]
    assert rig.ctx._CACHE[(rig.org_a, mid)] == (pack, True)


# ── notes-copilot-failed-read-stops: the live loop ───────────────────────────

#: A marker of each start read, as its SQL text holds it.
_READS = {
    "deep": "SELECT deep_context FROM live_session",
    "settings": "SELECT owner_email, template_key FROM meeting",
    "agenda": "SELECT agenda FROM meeting",
    "pack": "SELECT title, attendees, copilot_brief",
}


class _TimeOutOn:
    """The bound session of ``_read_start``. The first statement that holds
    ``marker`` hits a real statement timeout. The rest go through."""

    def __init__(self, db: Any, marker: str) -> None:
        self._db = db
        self._marker = marker

    async def execute(self, stmt: Any, *a: Any, **kw: Any) -> Any:
        if self._marker and self._marker in str(stmt):
            self._marker = ""
            await _time_out(self._db)
        return await self._db.execute(stmt, *a, **kw)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._db, name)


def _fail_read(rig: Any, monkeypatch: Any, where: str) -> None:
    """The first session that the copilot opens is the one of
    ``_read_start``. Its ``where`` read times out."""
    counted = rig.copilot._tenant_session
    first = {"done": False}

    @asynccontextmanager
    async def _session(*a: Any, **kw: Any) -> AsyncIterator[Any]:
        async with counted(*a, **kw) as db:
            if first["done"]:
                yield db
                return
            first["done"] = True
            yield _TimeOutOn(db, _READS[where])

    monkeypatch.setattr(rig.copilot, "_tenant_session", _session)


def _drive_loop(rig: Any, monkeypatch: Any) -> SimpleNamespace:
    """One window that asks a question. The real gate, ``_decide`` and
    ``_craft`` run. The model is a fake that records each call."""
    import acb_llm.context as llm_context
    from gateway.routes.notes import copilot_policy, live_transcript

    seen = SimpleNamespace(model=[], gate=[], subscribed=[])

    async def _subscribe(mid: str):
        seen.subscribed.append(mid)
        yield {"text": "What price did we agree for the pilot last week?",
               "speaker_label": "S1"}

    class _Windower:
        def push(self, seg: dict) -> Any:
            return copilot_policy.Window(text=seg["text"], speakers=["S1"])

    def _gate(window: Any, **kw: Any) -> Any:
        seen.gate.append((kw["min_gap_seconds"], kw["max_per_meeting"]))
        return copilot_policy.gate(window, **kw)

    async def _model(**kw: Any) -> Any:
        seen.model.append(kw)
        content = (
            '{"act": "suggest", "confidence": 0.9, "topic": "price", '
            '"need_context": null}' if kw.get("job") == "structured"
            else "Quote the pilot price from last week")
        msg = SimpleNamespace(content=content)
        resp = SimpleNamespace(choices=[SimpleNamespace(message=msg)],
                               usage=SimpleNamespace(total_tokens=5))
        return resp, kw.get("model")

    monkeypatch.setattr(live_transcript, "subscribe", _subscribe)
    monkeypatch.setattr(rig.copilot, "Windower", _Windower)
    monkeypatch.setattr(rig.copilot, "gate", _gate)
    monkeypatch.setattr(llm_context, "acompletion_with_fallback", _model)
    return seen


async def _run_loop(rig: Any, meeting_id: str) -> list[dict]:
    rig.copilot._BUSES.pop(meeting_id, None)
    try:
        async with _app_role(rig):
            await rig.copilot._run(meeting_id)
            assert current_tenant() is None
        return list(rig.copilot._bus(meeting_id).ring)
    finally:
        rig.copilot._BUSES.pop(meeting_id, None)


def _events(rig: Any, meeting_id: str) -> list[tuple[str, str]]:
    """The ``copilot_event`` rows of a meeting, read as the admin."""
    with rig.p.admin_engine.begin() as c:
        rows = c.execute(text(
            "SELECT kind, text FROM copilot_event "
            "WHERE meeting_id = CAST(:m AS uuid) ORDER BY created_at"),
            {"m": meeting_id}).fetchall()
    return [tuple(r) for r in rows]


@pytest.mark.parametrize("where", list(_READS))
async def test_a_timed_out_start_read_stops_the_run(
        rig, monkeypatch, where) -> None:
    """Task 5060. Before the fix, each read turned the failure into the
    defaults. The run then went on with the default sensitivity, called
    the model and wrote a suggestion. The member has the strict "low"."""
    seen = _drive_loop(rig, monkeypatch)
    _fail_read(rig, monkeypatch, where)
    mid = rig.b["meeting"]
    ring = await _run_loop(rig, mid)
    assert seen.model == [], "the run called the model after a failed read"
    assert seen.gate == [], "the run reached the gate after a failed read"
    assert seen.subscribed == [], "the run subscribed after a failed read"
    assert [e["kind"] for e in ring] == ["status"]
    assert ring[0]["text"] == rig.copilot.STOPPED_TEXT
    assert ring[0]["refs"] == {"stopped": True}
    assert _events(rig, mid) == [], "the run wrote a copilot_event"
    assert _warnings(rig) == ["notes.copilot_start_read_failed"]
    assert rig.ctx._CACHE == {}
    assert rig.calls["unbound"] == []


async def test_a_failed_org_lookup_stops_the_run(rig, monkeypatch) -> None:
    """Task 5060. ``live.job_meeting_org`` turns a failed lookup into None.
    Before the fix, ``_read_start`` then gave the defaults, and the run
    called the model with the "normal" sensitivity and no instructions."""
    from gateway.routes.notes import live

    async def _down(_mid: str) -> str:
        raise RuntimeError("the database is down")

    seen = _drive_loop(rig, monkeypatch)
    monkeypatch.setattr(live, "_meeting_org", _down)
    mid = rig.b["meeting"]
    ring = await _run_loop(rig, mid)
    assert seen.model == [], "the run called the model after a failed lookup"
    assert seen.gate == []
    assert seen.subscribed == [], "the run subscribed after a failed lookup"
    assert [(e["kind"], e["refs"]) for e in ring] == [
        ("status", {"stopped": True})]
    assert _events(rig, mid) == []
    assert _warnings(rig) == ["notes.job_org_lookup_failed",
                              "notes.job_org_unresolved",
                              "notes.copilot_start_read_failed"]
    assert rig.calls["open"] == [], "a failed lookup opened a session"


# ── notes-copilot-legacy-owner ───────────────────────────────────────────────


def _clear_owner(rig: Any, meeting_id: str, starter: str | None) -> None:
    """A legacy meeting with no owner. ``starter`` started its live session."""
    with rig.p.admin_engine.begin() as c:
        c.execute(text("UPDATE meeting SET owner_email = NULL "
                       "WHERE id = CAST(:m AS uuid)"), {"m": meeting_id})
        c.execute(text("UPDATE live_session SET owner_email = :o "
                       "WHERE meeting_id = CAST(:m AS uuid)"),
                  {"m": meeting_id, "o": starter})


async def test_a_meeting_with_no_owner_reads_the_member_who_started_it(
        rig, monkeypatch) -> None:
    """Task 5060. Before the fix, ``load_strict("")`` raised, so a legacy
    meeting could never start the copilot."""
    _clear_owner(rig, rig.a["meeting"], rig.owner_a)
    _pack, agenda, cfg, template_key = await _start(rig, rig.a["meeting"])
    assert cfg.copilot_sensitivity == "high"
    assert rig.settings.effective_instructions(cfg, template_key) == (
        "I sell alpha\nFlag the alpha discount")
    assert [i["title"] for i in agenda] == ["Price alpha", "Dates alpha"]
    assert _warnings(rig) == []

    # The whole run: the gate gets the strict sensitivity of that member.
    seen = _drive_loop(rig, monkeypatch)
    ring = await _run_loop(rig, rig.a["meeting"])
    assert seen.gate == [rig.settings.SENSITIVITY_LEVELS["high"]]
    for kw in seen.model:
        assert "I sell alpha" in kw["messages"][0]["content"]
    assert [e["kind"] for e in ring] == ["status", "suggestion"]


async def test_a_meeting_with_no_owner_and_no_starter_stops(rig) -> None:
    _clear_owner(rig, rig.a["meeting"], None)
    got = await _start(rig, rig.a["meeting"])
    assert got is None, "a meeting with no owner gave the defaults"
    assert _warnings(rig) == ["notes.copilot_start_read_failed"]


async def test_a_healthy_start_runs_with_the_strict_sensitivity(
        rig, monkeypatch) -> None:
    seen = _drive_loop(rig, monkeypatch)
    mid = rig.b["meeting"]
    ring = await _run_loop(rig, mid)
    assert seen.gate == [rig.settings.SENSITIVITY_LEVELS["low"]]
    assert [kw["job"] for kw in seen.model] == ["structured", "writing"]
    for kw in seen.model:
        system = kw["messages"][0]["content"]
        assert "I sell bravo\nFlag the bravo discount" in system
        assert "alpha" not in system
    assert [e["kind"] for e in ring] == ["status", "suggestion"]
    assert _events(rig, mid) == [
        ("suggestion", "Quote the pilot price from last week")]
    assert _warnings(rig) == []


async def test_the_context_route_says_when_the_read_failed(
        rig, monkeypatch) -> None:
    """Task 5061. A failed build answers ``failed: true`` on the owner route.
    The next read answers the real pack with ``failed: false``."""
    fail = {"on": True}
    real_read = rig.ctx._read_local_context

    async def _read(db: Any, meeting_id: str):
        if fail["on"]:
            await _time_out(db)
        return await real_read(db, meeting_id)

    monkeypatch.setattr(rig.ctx, "_read_local_context", _read)
    user = SimpleNamespace(email=rig.owner_a)
    mid = rig.a["meeting"]
    async with _app_role(rig, rig.org_a):
        bad = await rig.ctx.get_context(mid, user=user)
        fail["on"] = False
        good = await rig.ctx.get_context(mid, user=user)
    assert bad["failed"] is True
    assert bad["is_empty"] is True
    assert good["failed"] is False
    assert good["brief"] == "Brief alpha"
    assert good["is_empty"] is False


# ── notes-copilot-tenant-released ────────────────────────────────────────────


async def test_the_fanout_runs_after_the_session_closes_in_the_org(rig) -> None:
    _set_deep(rig, rig.a["meeting"])
    pack, *_rest = await _start(rig, rig.a["meeting"])
    assert pack.systems == {"tasks": "Open task"}
    # (tenant, open sessions, people): bound to org A, with no session open.
    assert rig.calls["fanout"] == [(rig.org_a, 0, ["Dev"])]


async def test_run_releases_the_tenant_before_the_loop(rig, monkeypatch) -> None:
    """The real ``_run`` with an empty transcript. The loop starts with the
    tenant of before the call, and the status line names what it read."""
    from gateway.routes.notes import live_transcript

    seen: list[Any] = []

    async def _subscribe(_mid: str):
        seen.append(current_tenant())
        return
        yield  # an async generator with no segment

    monkeypatch.setattr(live_transcript, "subscribe", _subscribe)
    mid = rig.a["meeting"]
    rig.copilot._BUSES.pop(mid, None)
    async with _app_role(rig):
        await rig.copilot._run(mid)
        assert current_tenant() is None
    assert seen == [None], "the live loop ran with the tenant still bound"
    [status] = [e["text"] for e in rig.copilot._bus(mid).ring]
    assert "your briefing" in status and "an agenda (2 items)" in status
    assert "past meetings" in status and "open actions" in status
    assert rig.calls["unbound"] == []
    rig.copilot._BUSES.pop(mid, None)


async def test_run_of_an_unresolved_meeting_stops(rig, monkeypatch) -> None:
    """Task 5060. Before the fix, the run listened with the defaults."""
    from gateway.routes.notes import live_transcript

    subscribed: list[str] = []

    async def _subscribe(mid: str):
        subscribed.append(mid)
        return
        yield

    monkeypatch.setattr(live_transcript, "subscribe", _subscribe)
    mid = str(uuid.uuid4())
    async with _app_role(rig):
        await rig.copilot._run(mid)
    [status] = list(rig.copilot._bus(mid).ring)
    assert subscribed == [], "an unresolved run subscribed to the transcript"
    assert status["text"] == rig.copilot.STOPPED_TEXT
    assert status["refs"] == {"stopped": True}
    assert _warnings(rig) == ["notes.job_org_unresolved",
                              "notes.copilot_start_read_failed"]
    rig.copilot._BUSES.pop(mid, None)


# ── notes-copilot-unbound-path-unchanged ─────────────────────────────────────


async def test_load_for_meeting_with_no_db_keeps_the_unbound_read(rig) -> None:
    """The db=None branch is unchanged. It opens the unbound session, so
    FORCE RLS hides the meeting and the defaults come back, with or without
    an ambient tenant. The bound branch reads the row."""
    rig.allow["settings_unbound"] = True
    for ambient in (None, rig.org_a):
        async with _app_role(rig, ambient):
            cfg, tpl = await rig.settings.load_for_meeting(rig.a["meeting"])
        assert (cfg, tpl) == (rig.settings.NotesSettings(), None)
    async with _app_role(rig, rig.org_a), rig.copilot._tenant_session() as db:
        cfg, tpl = await rig.settings.load_for_meeting(rig.a["meeting"], db)
    assert cfg.copilot_sensitivity == "high" and tpl == TEMPLATE
    # Two calls with no db, so two unbound reads. The bound call made none.
    assert rig.calls["settings_unbound"] == [None, rig.org_a]
    assert rig.calls["unbound"] == []


def test_this_suite_is_in_the_r8_must_run_list() -> None:
    assert "tests/unit/test_notes_copilot_bound_r8.py" in r8_lists.must_run()
