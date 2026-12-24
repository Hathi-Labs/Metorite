"""CRM events for workflows, with no database (CRX rung 4b, task 6060).

Spec: ``project-docs/specs/crm_complete.md`` §7, "4b. H2, CRM events", and
``crm_conversational.md`` CRM-M14. Code: ``gateway/core_events.py``,
``gateway/routes/crm/record_events.py`` and ``gateway/routes/workflows/catalog.py``.
The real-database half is ``test_crm_events_r8.py``.

1. The five topics are in ``EMIT_SITES`` and in ``EVENT_TOPICS``, both ways,
   with a plain label.
2. A payload holds ids and the actor kind. It holds no name, no email and no
   amount.
3. ``Staged`` follows ``CORE_EVENTS_ORGS`` and not the journey-log flag. Off,
   it sends no SQL. A Mirror org notes nothing. A move into a Won or Lost
   stage sends ``stage_changed`` and then ``won`` or ``lost``.
4. The send goes AFTER the commit. A source scan holds that each write path
   sends after its ``async with`` block, and never inside it.
5. A sink that fails never fails the write.
6. The loop guard (criterion 5). No tool of a workflow writes a CRM record
   today, so no workflow can loop on these events. This test makes the first
   CRM write node a decision.
"""

from __future__ import annotations

import ast
import asyncio
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from acb_common.db import bind_tenant, release_tenant
from gateway import core_events
from gateway.routes.crm.record_events import Staged
from gateway.routes.workflows import catalog
from ingestion import event_hooks

ORG = "11111111-aaaa-4aaa-8aaa-111111111111"
REC = "44444444-dddd-4ddd-8ddd-444444444444"
PIPE = "55555555-eeee-4eee-8eee-555555555555"
S1, S2 = "66666666-ffff-4fff-8fff-666666666666", "77777777-aaaa-4aaa-8aaa-777777777777"
ROOT = Path(__file__).resolve().parents[2]
CRM = ROOT / "apps" / "services" / "gateway" / "gateway" / "routes" / "crm"

TOPICS = {
    "crm.lead.created": "Lead made",
    "crm.deal.created": "Deal made",
    "crm.deal.stage_changed": "Deal changed stage",
    "crm.deal.won": "Deal won",
    "crm.deal.lost": "Deal lost",
}


def run(coro: Any) -> Any:
    return asyncio.run(coro)


@pytest.fixture
def seen():
    got: list[tuple[str, str, dict[str, Any]]] = []

    async def _sink(source: str, event_type: str, payload: dict[str, Any]) -> None:
        got.append((source, event_type, payload))

    event_hooks.clear_event_sinks()
    event_hooks.register_event_sink(_sink)
    yield got
    event_hooks.clear_event_sinks()


def _flag(monkeypatch: pytest.MonkeyPatch, value: str) -> None:
    monkeypatch.setattr(core_events, "get_settings",
                        lambda: SimpleNamespace(core_events_orgs=value))


@pytest.fixture
def bound():
    token = bind_tenant(ORG)
    yield
    release_tenant(token)


class _Result:
    def __init__(self, mode: str | None) -> None:
        self._mode = mode

    def first(self) -> Any:
        return None if self._mode is None else SimpleNamespace(mode=self._mode)


class FakeDB:
    """Answers the Mirror read, and counts each statement."""

    def __init__(self, mode: str | None = "native") -> None:
        self.mode, self.sent = mode, 0

    async def execute(self, *_: Any, **__: Any) -> _Result:
        self.sent += 1
        return _Result(self.mode)


def _row(**over: Any) -> Any:
    return SimpleNamespace(id=REC, pipeline_id=PIPE, status_id=S1, **over)


def _move(kind: str) -> dict[str, Any]:
    return {"pipeline_id": PIPE, "from_stage_id": S1, "to_stage_id": S2, "to_kind": kind}


# ── 1. The topics ───────────────────────────────────────────────────────────

def test_the_five_topics_are_in_the_sites_and_in_the_catalog_with_a_label():
    crm_sites = {t for t in core_events.EMIT_SITES if t.startswith("crm.")}
    assert crm_sites == {*TOPICS, "crm.form.submitted"}
    listed = {t["event_type"]: t for t in [*catalog.EVENT_TOPICS, *catalog.CRM_RECORD_TOPICS]
              if t["source"] == "crm"}
    assert set(listed) == crm_sites
    for topic, label in TOPICS.items():
        assert listed[topic] == {"source": "crm", "event_type": topic, "label": label}
        assert callable(core_events.EMIT_SITES[topic])
    assert core_events.CRM_SOURCE == "crm"


def test_the_catalog_serves_the_five_only_to_an_org_on_the_core_events_flag(monkeypatch):
    """An org off CORE_EVENTS_ORGS never gets the events, so the editor must not offer them."""
    from types import SimpleNamespace

    def flag(value):
        monkeypatch.setattr(core_events, "get_settings",
                            lambda: SimpleNamespace(core_events_orgs=value))

    flag("")
    off = {t["event_type"] for t in catalog.event_topics("org-a")}
    assert not off & set(TOPICS)
    assert "crm.form.submitted" in off
    flag("org-b")
    assert not {t["event_type"] for t in catalog.event_topics("org-a")} & set(TOPICS)
    flag("org-a")
    assert {t["event_type"] for t in catalog.event_topics("org-a")} >= set(TOPICS)
    flag("*")
    assert not {t["event_type"] for t in catalog.event_topics(None)} & set(TOPICS)


# ── 2. The payload ──────────────────────────────────────────────────────────

def test_the_made_payload_has_exactly_five_keys_of_ids_and_the_actor_kind():
    got = core_events.crm_record_payload(REC, PIPE, S1, "member", ORG)
    assert got == {"record_id": REC, "pipeline_id": PIPE, "stage_id": S1,
                   "actor_kind": "member", "organization_id": ORG}


def test_the_move_payload_has_exactly_six_keys_of_ids_and_the_actor_kind():
    got = core_events.crm_move_payload(REC, PIPE, S1, S2, "form", ORG)
    assert got == {"record_id": REC, "pipeline_id": PIPE, "from_stage_id": S1,
                   "to_stage_id": S2, "actor_kind": "form", "organization_id": ORG}


def test_an_actor_that_is_no_kind_is_system_and_never_an_email():
    got = core_events.crm_record_payload(REC, None, None, "ada@x.test", ORG)
    assert got["actor_kind"] == "system"
    assert "ada@x.test" not in repr(got)


@pytest.mark.parametrize("topic", sorted(TOPICS))
def test_each_emit_sends_one_event_with_ids_only(topic, monkeypatch, seen, bound):
    _flag(monkeypatch, ORG)
    site = core_events.EMIT_SITES[topic]
    args = (REC, PIPE, S1, "member") if topic.endswith("created") else (
        REC, PIPE, S1, S2, "member")
    assert run(site(*args)) is True
    ((source, event_type, payload),) = seen
    assert (source, event_type) == ("crm", topic)
    assert payload["record_id"] == REC and payload["organization_id"] == ORG
    forbidden = {"name", "email", "amount", "title", "lead_name", "phone"}
    assert not forbidden & set(payload)


def test_the_emit_reads_the_bound_tenant_and_never_an_argument(monkeypatch, seen):
    _flag(monkeypatch, "*")
    assert run(core_events.emit_deal_won(REC, PIPE, S1, S2, "member")) is False
    assert seen == []


# ── 3. Staged ───────────────────────────────────────────────────────────────

def test_flag_off_notes_nothing_and_sends_no_sql(monkeypatch, seen, bound):
    _flag(monkeypatch, "")
    db, staged = FakeDB(), Staged()
    run(staged.lead(db, _row()))
    run(staged.deal(db, _row()))
    run(staged.moves(db, REC, [_move("won")]))
    assert staged.topics() == [] and db.sent == 0
    assert run(staged.send()) == 0 and seen == []


def test_the_journey_log_flag_does_not_matter(monkeypatch, seen, bound):
    from acb_common import get_settings

    monkeypatch.setattr(get_settings(), "crm_journey_log_orgs", "", raising=False)
    _flag(monkeypatch, ORG)
    staged = Staged()
    run(staged.deal(FakeDB(), _row()))
    assert staged.topics() == ["crm.deal.created"]
    assert run(staged.send()) == 1


def test_a_mirror_org_notes_nothing(monkeypatch, seen, bound):
    _flag(monkeypatch, ORG)
    staged = Staged()
    run(staged.lead(FakeDB("mirror"), _row()))
    assert staged.topics() == [] and run(staged.send()) == 0 and seen == []


def test_the_mirror_read_runs_once_for_one_transaction(monkeypatch, bound):
    _flag(monkeypatch, ORG)
    db, staged = FakeDB(), Staged()
    run(staged.deal(db, _row()))
    run(staged.moves(db, REC, [_move("open")]))
    assert db.sent == 1


@pytest.mark.parametrize(("kind", "tail"), [("won", ["crm.deal.won"]),
                                            ("lost", ["crm.deal.lost"]),
                                            ("open", []), ("ongoing", []), (None, [])])
def test_a_move_sends_stage_changed_and_then_won_or_lost(kind, tail, monkeypatch, seen, bound):
    _flag(monkeypatch, ORG)
    staged = Staged()
    run(staged.moves(FakeDB(), REC, [_move(kind or "open") | {"to_kind": kind}]))
    assert staged.topics() == ["crm.deal.stage_changed", *tail]
    assert run(staged.send()) == 1 + len(tail)
    assert [t for _, t, _ in seen] == ["crm.deal.stage_changed", *tail]
    assert {p["to_stage_id"] for _, _, p in seen} == {S2}


def test_a_save_that_moves_nothing_notes_nothing(monkeypatch, bound):
    _flag(monkeypatch, ORG)
    staged = Staged()
    run(staged.moves(FakeDB(), REC, []))
    assert staged.topics() == []


def test_a_reopened_and_won_again_deal_sends_again(monkeypatch, seen, bound):
    _flag(monkeypatch, ORG)
    staged = Staged()
    db = FakeDB()
    run(staged.moves(db, REC, [_move("won")]))
    run(staged.moves(db, REC, [_move("open")]))
    run(staged.moves(db, REC, [_move("won")]))
    run(staged.send())
    assert [t for _, t, _ in seen].count("crm.deal.won") == 2


def test_the_actor_kind_of_the_platform_writer_is_system(monkeypatch, seen, bound):
    _flag(monkeypatch, ORG)
    staged = Staged("system")
    run(staged.lead(FakeDB(), _row()))
    run(staged.send())
    assert seen[0][2]["actor_kind"] == "system"


def test_a_second_send_sends_nothing(monkeypatch, seen, bound):
    _flag(monkeypatch, ORG)
    staged = Staged()
    run(staged.deal(FakeDB(), _row()))
    assert run(staged.send()) == 1 and run(staged.send()) == 0
    assert len(seen) == 1


# ── 5. A sink that fails ────────────────────────────────────────────────────

def test_a_sink_that_raises_never_fails_the_send(monkeypatch, bound):
    _flag(monkeypatch, ORG)

    async def _bad(*_: Any) -> None:
        raise RuntimeError("boom")

    event_hooks.clear_event_sinks()
    event_hooks.register_event_sink(_bad)
    try:
        staged = Staged()
        run(staged.deal(FakeDB(), _row()))
        run(staged.moves(FakeDB(), REC, [_move("won")]))
        assert run(staged.send()) == 3  # the bus swallows the sink error: no raise
    finally:
        event_hooks.clear_event_sinks()


def test_an_emit_site_that_raises_never_fails_the_send(monkeypatch, bound):
    _flag(monkeypatch, ORG)

    async def _bad(*_: Any) -> bool:
        raise RuntimeError("boom")

    monkeypatch.setitem(core_events.EMIT_SITES, "crm.deal.created", _bad)
    staged = Staged()
    run(staged.deal(FakeDB(), _row()))
    assert run(staged.send()) == 0


# ── 4. After the commit: the source ─────────────────────────────────────────

def _function(path: str, name: str) -> ast.AsyncFunctionDef:
    tree = ast.parse((CRM / path).read_text(encoding="utf-8"))
    (fn,) = [n for n in ast.walk(tree)
             if isinstance(n, ast.AsyncFunctionDef) and n.name == name]
    return fn


def _calls(node: ast.AST, attr: str) -> list[ast.Call]:
    return [n for n in ast.walk(node) if isinstance(n, ast.Call)
            and isinstance(n.func, ast.Attribute) and n.func.attr == attr]


@pytest.mark.parametrize(("path", "name", "notes"), [
    ("records.py", "create_record", {"lead", "deal"}),
    ("records.py", "patch_record", {"moves"}),
    ("pipeline.py", "convert_lead", {"deal"}),
])
def test_each_write_path_notes_inside_and_sends_after_its_session_block(path, name, notes):
    fn = _function(path, name)
    (block,) = [n for n in ast.walk(fn) if isinstance(n, ast.AsyncWith)]
    inside = {c.func.attr for c in _calls(block, "send")}
    assert inside == set(), f"{name} sends inside the transaction"
    after = [s for s in fn.body if _calls(s, "send")]
    assert len(after) == 1 and after[0].lineno > block.end_lineno
    assert {c.func.attr for c in _calls(block, "lead") + _calls(block, "deal")
            + _calls(block, "moves")} >= notes


def test_the_stage_move_collects_for_deals_only_and_never_sends():
    src = (CRM / "pipeline.py").read_text(encoding="utf-8")
    body = src[src.index("async def apply_status_transition"):src.index("class _NoExistingRecord")]
    assert "moved.append" in body and 'entity.slug == "deals"' in body
    assert "core_events" not in body and ".send(" not in body


def test_the_forms_and_the_retry_pass_new_to_the_one_emit():
    assert "made.new" in (CRM / "public_form.py").read_text(encoding="utf-8")
    assert "made.new" in (CRM / "form_retry.py").read_text(encoding="utf-8")
    for name in ("form_lead.py", "form_deal.py"):
        assert "new=True" in (CRM / name).read_text(encoding="utf-8")
    assert "new=" not in (CRM / "form_module.py").read_text(encoding="utf-8")


def test_the_import_the_sync_and_the_own_modules_never_name_the_events():
    gate = CRM.parent.parent
    for path in [*(gate / "crm_sync").glob("*.py"), CRM / "import_zoho.py", CRM / "form_module.py"]:
        text = path.read_text(encoding="utf-8")
        assert "record_events" not in text and "Staged" not in text, path.name


# ── 6. The loop guard ───────────────────────────────────────────────────────

def test_no_tool_of_a_workflow_writes_a_crm_record():
    """CRX 4b criterion 5. No registered tool writes a CRM record by name, and
    an agent node writes one only after a person approves a card (no channel
    means deny). But ``http.request`` takes any PUBLIC host, so it can post to
    a public form of the same org and make a lead. That loop IS reachable, and
    ``triggers._crm_event_storm`` caps it (see the test below). A CRM write
    node (CRM-M14) must add its own guard FIRST. This test then goes red, and
    the author decides."""
    import gateway.routes.workflows.tools as tools

    names = set(tools._TOOL_REGISTRY)
    assert names == {"notify.activity", "notify.whatsapp", "http.request"}, names
    assert not [n for n in names if "crm" in n or "deal" in n or "lead" in n]


def test_the_storm_guard_caps_the_five_by_minute_and_by_day_and_fails_closed(monkeypatch):
    """The loop guard (CRX 4b). ``http.request`` may post to a public form of
    the same org, and that makes a lead. So ``dispatch_event`` caps the CRM
    record events of one workflow by window and by day (unit, a fake count).
    ``crm.form.submitted`` is never capped."""
    import asyncio
    from contextlib import asynccontextmanager
    from types import SimpleNamespace

    from gateway.routes.workflows import triggers

    state = {"recent": 0, "daily": 0, "boom": False}

    class _Result:
        def first(self):
            return SimpleNamespace(recent=state["recent"], daily=state["daily"])

    class _Db:
        async def execute(self, *_a, **_k):
            if state["boom"]:
                raise RuntimeError("down")
            return _Result()

    @asynccontextmanager
    async def _session(_org):
        yield _Db()

    monkeypatch.setattr(triggers, "_tenant_session", _session)

    def storm(source="crm", etype="crm.deal.won"):
        return asyncio.run(triggers._crm_event_storm("org", "wf", source, etype))

    cap, day = triggers.CRM_EVENT_RUNS_PER_WINDOW, triggers.CRM_EVENT_RUNS_PER_DAY
    state.update(recent=cap - 1, daily=day - 1)
    assert storm() == ""
    state.update(recent=cap)
    assert storm() == triggers.STORM_WINDOW_REASON
    state.update(recent=0, daily=day)
    assert storm() == triggers.STORM_DAY_REASON  # the slow loop
    assert storm("studio") == ""  # other sources are not capped
    assert storm("crm", "crm.form.submitted") == ""  # the form door has its own limit
    state["boom"] = True
    assert storm()  # fail closed


def test_the_storm_guard_caps_three_record_events_only_for_an_org_on_the_flag(monkeypatch):
    """BRAIN-5a (task 6686). Off, a record event sends no count query. The timer
    event, the form event and an unknown type are never capped."""
    import asyncio
    from contextlib import asynccontextmanager
    from types import SimpleNamespace

    from acb_common import get_settings
    from gateway.routes.studio.invoke import RECORD_EVENT_TYPES
    from gateway.routes.workflows import triggers

    state = {"recent": 0, "daily": 0, "boom": False}
    asked: list[dict] = []

    class _Db:
        async def execute(self, _sql, params):
            asked.append(params)
            if state["boom"]:
                raise RuntimeError("down")
            return SimpleNamespace(first=lambda: SimpleNamespace(
                recent=state["recent"], daily=state["daily"]))

    @asynccontextmanager
    async def _session(_org):
        yield _Db()

    monkeypatch.setattr(triggers, "_tenant_session", _session)

    def flag(value):
        monkeypatch.setattr(get_settings(), "workflow_studio_write_orgs", value, raising=False)

    def storm(etype, source="studio", org="org-a"):
        return asyncio.run(triggers._crm_event_storm(org, "wf", source, etype))

    assert set(triggers.RECORD_CAPPED_TYPES) == set(RECORD_EVENT_TYPES.values())
    state.update(recent=20, daily=500)
    for off in ("", "org-b"):
        flag(off)
        assert [storm(t) for t in triggers.RECORD_CAPPED_TYPES] == ["", "", ""]
    assert asked == []  # no new query for an org off the flag
    for on in ("org-b, ORG-A", "*"):
        flag(on)
        assert {storm(t) for t in triggers.RECORD_CAPPED_TYPES} == {triggers.RECORD_WINDOW_REASON}
    assert (asked[-1]["org"], asked[-1]["wid"], asked[-1]["by"]) == ("org-a", "wf", "event:studio")
    state.update(recent=19)
    assert storm("studio.record.updated") == triggers.RECORD_DAY_REASON
    state.update(daily=499)
    assert storm("studio.record.updated") == ""
    state.update(recent=20, daily=500)
    assert storm("studio.record.breached") == ""
    assert storm("studio.form.submitted", "studio.form") == ""
    assert storm("studio.record.created", "zoho") == ""
    state["boom"] = True
    assert storm("studio.record.created")  # fail closed
    flag("")
    assert storm("studio.record.created") == ""


def test_a_stored_crm_row_with_no_type_hears_the_form_event_only():
    from gateway.routes.workflows import triggers

    cfg = {"source": "crm"}
    assert triggers.event_trigger_matches(cfg, "crm", "crm.form.submitted")
    for topic in TOPICS:
        assert not triggers.event_trigger_matches(cfg, "crm", topic)
    assert triggers.event_trigger_matches({"source": "zoho"}, "zoho", "Contacts.edit")
