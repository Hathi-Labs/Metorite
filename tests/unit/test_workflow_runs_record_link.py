"""STU-D22c-1: only server code links a workflow run to a Studio record. No database.

Spec: ``project-docs/specs/ai_studio_rows/D22.md`` (D22c-1, decision M of task
5064). Migration 625 adds ``workflow_runs.package_id`` and ``record_id``. The
R8 half is ``test_studio_record_runs_read_r8.py``.

**The fences, by name (R7).**

* Only ``scheduler.scan_due_timers`` and ``triggers.dispatch_event`` pass a
  link to ``start_run``: ``test_only_two_callers_pass_a_link_to_start_run``.
* ``dispatch_event`` reads no link key from its payload:
  ``test_dispatch_event_names_no_link_key``.
* Only the two emits of the door pass ``link`` to ``emit_record_event``:
  ``test_only_the_door_emits_pass_a_link``.
* Only ``start_run`` writes the columns:
  ``test_only_start_run_writes_the_link_columns``.
* A webhook-shaped call with the source ``studio`` starts a run with no link:
  ``test_a_forged_studio_webhook_starts_a_run_with_no_link``.
* A record event of the door links its run, and no task, nested emit or later
  dispatch sees an old link: ``test_a_door_emit_links_its_run_and_the_link_does_not_leak``.
* A bad link raises before the INSERT: ``test_a_bad_link_raises_before_the_insert``.

Mutations (R7): pass ``record_id=payload.get("record_id")`` in
``dispatch_event``, or drop the reset in ``emit_record_event``, or drop the
take in ``dispatch_event``, and a case here goes red.
"""

from __future__ import annotations

import ast
import asyncio
import contextlib
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from gateway.routes.workflows import service, triggers
from gateway.studio import preview

_ROOT = Path(__file__).resolve().parents[2]
_GATEWAY = _ROOT / "apps" / "services" / "gateway" / "gateway"
_LINK_KEYS = frozenset({"package_id", "record_id"})

ORG = "0d4b8f5e-0000-4000-8000-0000000022c1"
PKG = "6f0b2d3a-0000-4000-8000-0000000022c1"
REC = "7a1c3e5f-0000-4000-8000-0000000022c1"
REC2 = "7a1c3e5f-0000-4000-8000-0000000022c2"


def _sources() -> list[Path]:
    return sorted(p for p in _GATEWAY.rglob("*.py") if "__pycache__" not in p.parts)


def _functions(tree: ast.AST) -> list[ast.FunctionDef | ast.AsyncFunctionDef]:
    return [n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef | ast.AsyncFunctionDef)]


def _callee(call: ast.Call) -> str:
    f = call.func
    return f.id if isinstance(f, ast.Name) else f.attr if isinstance(f, ast.Attribute) else ""


def _calls_with(name: str, keys: frozenset[str]) -> set[tuple[str, str]]:
    """(file, function) of each call of *name* that passes a key of *keys*, or
    a ``**`` expansion, in the gateway."""
    found: set[tuple[str, str]] = set()
    for path in _sources():
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for fn in _functions(tree):
            for node in ast.walk(fn):
                if not (isinstance(node, ast.Call) and _callee(node) == name):
                    continue
                if any(k.arg is None or k.arg in keys for k in node.keywords):
                    found.add((path.relative_to(_GATEWAY).as_posix(), fn.name))
    return found


def test_only_two_callers_pass_a_link_to_start_run() -> None:
    assert _calls_with("start_run", _LINK_KEYS) == {
        ("routes/workflows/scheduler.py", "scan_due_timers"),
        ("routes/workflows/triggers.py", "dispatch_event"),
    }


def test_dispatch_event_names_no_link_key() -> None:
    """No text ``package_id`` or ``record_id`` in ``dispatch_event``: no
    ``payload.get`` and no ``payload[...]`` of a link key. A keyword name is no
    text, so the call of ``start_run`` passes."""
    src = (_GATEWAY / "routes" / "workflows" / "triggers.py").read_text(encoding="utf-8")
    fn = next(f for f in _functions(ast.parse(src)) if f.name == "dispatch_event")
    texts = {n.value for n in ast.walk(fn) if isinstance(n, ast.Constant)}
    assert not texts & _LINK_KEYS
    called = {_callee(n) for n in ast.walk(fn) if isinstance(n, ast.Call)}
    assert "take_record_link" in called


def test_only_the_door_emits_pass_a_link() -> None:
    assert _calls_with("emit_record_event", frozenset({"link"})) == {
        ("routes/studio/invoke.py", "_emit_record_event"),
        ("routes/studio/invoke.py", "_emit_logic_events"),
    }


def _callers_of(name: str) -> set[tuple[str, str]]:
    return {(path.relative_to(_GATEWAY).as_posix(), fn.name)
            for path in _sources()
            for fn in _functions(ast.parse(path.read_text(encoding="utf-8")))
            for n in ast.walk(fn) if isinstance(n, ast.Call) and ast.unparse(n.func) == name}


def test_only_start_run_writes_the_link_columns() -> None:
    """Each statement text of a function that inserts into or updates ``workflow_runs``
    and names ``record_id`` is in ``service.start_run``. BRAIN-5f-3b: the row of a change
    that waits has the link too. ``record_queue.keep`` writes it, and only
    ``triggers._wait_or_skip`` calls it, with the link of the door. BRAIN-5f-3c: a start that
    was cut off comes again with the link of its own stored row (``record_again._again``)."""
    writers: set[tuple[str, str]] = set()
    for path in _sources():
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for fn in _functions(tree):
            for node in ast.walk(fn):
                if not (isinstance(node, ast.Constant) and isinstance(node.value, str)):
                    continue
                sql = " ".join(node.value.split()).lower()
                if (("insert into workflow_runs" in sql or "update workflow_runs" in sql)
                        and ("record_id" in sql or "package_id" in sql)):
                    writers.add((path.relative_to(_GATEWAY).as_posix(), fn.name))
    assert writers == {("routes/workflows/service.py", "start_run")}
    src = (_GATEWAY / "routes" / "workflows" / "service.py").read_text(encoding="utf-8")
    from gateway.routes.workflows import record_queue

    assert "record_id" in record_queue._KEEP_SQL
    assert _callers_of("record_queue.keep") == {
        ("routes/workflows/triggers.py", "_wait_or_skip")}
    from gateway.routes.workflows import record_again

    assert "record_id" in record_again._BACK_SQL
    assert _callers_of("_again") == {
        ("routes/workflows/record_again.py", "at_gate"),
        ("routes/workflows/record_again.py", "_each")}
    skipped = next(f for f in _functions(ast.parse(src)) if f.name == "record_skipped_run")
    assert not {a.arg for a in skipped.args.kwonlyargs} & _LINK_KEYS


# --- the event door, with fakes -------------------------------------------------


class _Rows:
    def __init__(self, rows: list[Any]) -> None:
        self._rows = rows

    def fetchall(self) -> list[Any]:
        return self._rows


class _Db:
    async def execute(self, *_a: Any, **_k: Any) -> _Rows:
        return _Rows([SimpleNamespace(
            config={"source": "studio"}, workflow_id="wf-1", name="On a record",
            owner_email="owner@a.test", latest_version=1, variables={})])


@pytest.fixture()
def door(monkeypatch):
    """``dispatch_event`` for org ORG, with one live studio trigger. Each start
    records its keywords and the link that a task of the run would copy."""
    from gateway.studio import access

    seen = SimpleNamespace(starts=[], task_links=[])

    @contextlib.asynccontextmanager
    async def session(org: str | None = None):
        yield _Db()

    async def held(members, org):
        return {"owner@a.test": True}

    async def may_hear(*a: Any, **_k: Any) -> bool:
        a[-1].add("owner@a.test")  # the author owns the app (SHARE-1e)
        return True

    async def version(*_a: Any, **_k: Any) -> dict[str, Any]:
        return {"blocks": []}

    async def start(**kw: Any) -> str:
        seen.starts.append(kw)
        # The run task: a task copies the context at its start.
        task = asyncio.get_running_loop().create_task(_link_in_task())
        seen.task_links.append(await task)
        return f"run-{len(seen.starts)}"

    monkeypatch.setattr(triggers, "current_tenant", lambda: ORG)
    monkeypatch.setattr(triggers.unattended, "org_allowed", lambda org: org == ORG)
    monkeypatch.setattr(triggers, "_tenant_session", session)
    monkeypatch.setattr(access, "members_holding_studio", held)
    monkeypatch.setattr(triggers, "_author_may_hear", may_hear)
    monkeypatch.setattr(triggers, "load_version_serialized", version)
    monkeypatch.setattr(triggers, "start_run", start)
    from ingestion import event_hooks

    event_hooks.clear_event_sinks()
    event_hooks.register_event_sink(triggers.dispatch_event)
    yield seen
    event_hooks.clear_event_sinks()


async def _link_in_task() -> Any:
    return preview._RECORD_LINK.get()


def test_a_forged_studio_webhook_starts_a_run_with_no_link(door) -> None:
    """``routes/agent.py`` calls ``dispatch_event`` with the source of its path,
    so a signed webhook can send ``studio`` and any payload. The run starts
    with no link."""
    payload = {"package_id": PKG, "record_id": REC, "object": "visit", "op": "create"}
    started = asyncio.run(triggers.dispatch_event("studio", "studio.record.created", payload))
    assert len(started) == 1
    kw = door.starts[0]
    assert (kw["package_id"], kw["record_id"]) == (None, None)
    # The payload still reaches the run as before.
    assert kw["trigger_payload"]["record_id"] == REC


def test_a_door_emit_links_its_run_and_the_link_does_not_leak(door) -> None:
    async def flow() -> list[Any]:
        sent = await preview.emit_record_event(
            "studio.record.updated", {"package_id": PKG, "record_id": REC}, link=(PKG, REC))
        after_emit = preview.take_record_link()
        # A later dispatch of the same source, with no emit, has no link.
        await triggers.dispatch_event("studio", "studio.record.updated",
                                      {"package_id": PKG, "record_id": REC2})
        # A nested emit with no link clears the outer one for its own dispatch.
        token = preview._RECORD_LINK.set((PKG, REC))
        try:
            await preview.emit_record_event("studio.record.created",
                                            {"package_id": PKG, "record_id": REC2})
            outer = preview._RECORD_LINK.get()
        finally:
            preview._RECORD_LINK.reset(token)
        return [sent, after_emit, outer]

    sent, after_emit, outer = asyncio.run(flow())
    assert sent is True and after_emit is None
    assert [(s["package_id"], s["record_id"]) for s in door.starts] == [
        (PKG, REC), (None, None), (None, None)]
    # The run task copied no link, in each case.
    assert door.task_links == [None, None, None]
    # The emit resets to the value before it, the outer link of the caller.
    assert outer == (PKG, REC)


def test_a_preview_emit_starts_nothing_and_sets_no_link(door) -> None:
    async def flow() -> Any:
        with preview.preview_scope():
            sent = await preview.emit_record_event(
                "studio.record.created", {"package_id": PKG}, link=(PKG, REC))
        return sent, preview._RECORD_LINK.get()

    assert asyncio.run(flow()) == (False, None)
    assert door.starts == []


def test_a_bad_link_in_the_context_starts_the_run_with_no_link(door) -> None:
    async def flow() -> None:
        await preview.emit_record_event("studio.record.created", {}, link=(PKG, "not-a-uuid"))

    asyncio.run(flow())
    assert [(s["package_id"], s["record_id"]) for s in door.starts] == [(None, None)]


# --- the one writer -------------------------------------------------------------


@pytest.mark.parametrize("pkg,rec", [
    (PKG, None), (None, REC), (PKG, "not-a-uuid"), ("x", REC), (PKG, 7),
    (PKG, "{" + REC + "}"), (PKG, REC.replace("-", "")),
])
def test_a_bad_link_raises_before_the_insert(monkeypatch, pkg, rec) -> None:
    opened: list[Any] = []

    @contextlib.asynccontextmanager
    async def session(org: str | None = None):
        opened.append(org)
        yield None

    monkeypatch.setattr(service, "_run_session", session)
    with pytest.raises(ValueError):
        asyncio.run(service.start_run(
            workflow_id="wf-1", workflow_name="n", version=1, serialized={},
            trigger_kind="event", trigger_payload={}, organization_id=ORG,
            package_id=pkg, record_id=rec))
    assert opened == []


def test_the_link_is_stored_in_lower_case() -> None:
    assert service._record_link(PKG.upper(), REC.upper()) == (PKG, REC)
    assert service._record_link(None, None) == (None, None)


# --- fix round 3: the history row of the write ------------------------------------


@pytest.mark.parametrize("rec,change", [
    (None, 5), (REC, 0), (REC, -1), (REC, True), (REC, "5"), (REC, 5.0),
])
def test_a_bad_change_raises_before_the_insert(monkeypatch, rec, change) -> None:
    opened: list[Any] = []

    @contextlib.asynccontextmanager
    async def session(org: str | None = None):
        opened.append(org)
        yield None

    monkeypatch.setattr(service, "_run_session", session)
    with pytest.raises(ValueError):
        asyncio.run(service.start_run(
            workflow_id="wf-1", workflow_name="n", version=1, serialized={},
            trigger_kind="event", trigger_payload={}, organization_id=ORG,
            package_id=None if rec is None else PKG, record_id=rec, change_id=change))
    assert opened == []


def test_the_checked_link_carries_the_change_or_drops_the_whole_link() -> None:
    assert triggers._checked_link((PKG, REC, 9)) == (PKG, REC, 9)
    assert triggers._checked_link((PKG, REC, None)) == (PKG, REC, None)
    assert triggers._checked_link((PKG, REC)) == (PKG, REC, None)
    for bad in ((PKG, REC, "9"), (PKG, REC, 0), (PKG,), (PKG, REC, 9, 9)):
        assert triggers._checked_link(bad) is None


def test_a_door_emit_passes_its_change_to_the_run(door) -> None:
    async def flow() -> None:
        await preview.emit_record_event(
            "studio.record.updated", {"package_id": PKG, "record_id": REC}, link=(PKG, REC, 42))

    asyncio.run(flow())
    assert [(s["package_id"], s["record_id"], s["change_id"]) for s in door.starts] == [
        (PKG, REC, 42)]


def test_only_two_callers_pass_a_change_to_start_run() -> None:
    assert _calls_with("start_run", frozenset({"change_id"})) == {
        ("routes/workflows/scheduler.py", "scan_due_timers"),
        ("routes/workflows/triggers.py", "dispatch_event"),
    }


def test_only_the_door_and_the_logic_step_collect_change_ids() -> None:
    """The change id of a run comes from the store's own write, through
    ``collect_change_ids``. No other code collects one, and no code reads a
    change id from a payload."""
    found: set[tuple[str, str]] = set()
    for path in _sources():
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for fn in _functions(tree):
            for node in ast.walk(fn):
                if isinstance(node, ast.Call) and _callee(node) == "collect_change_ids":
                    found.add((path.relative_to(_GATEWAY).as_posix(), fn.name))
    assert found == {("routes/studio/invoke.py", "_do_object_write"),
                     ("studio/logic/apply.py", "apply_proposed_writes")}
    for path in _sources():
        text = path.read_text(encoding="utf-8")
        assert 'get("change_id")' not in text and '["change_id"]' not in text, path


# ── SHARE-1e: the payload of a member who does not own the app ───────────────


def test_a_filter_matches_only_on_keys_that_each_author_sees() -> None:
    """The match reads the full payload. A filter key outside the allow-list
    would tell the author that a hidden value matched. ``timer`` is no leak:
    a trigger that names it never matches a write."""
    keys = {*triggers.RECORD_FILTER_KEYS, *triggers.FORM_FILTER_KEYS} - {"timer"}
    assert keys <= set(triggers.SHARED_EVENT_KEYS)
    assert not triggers.event_trigger_matches(
        {"source": "studio", "filter": {"timer": "sla"}}, "studio",
        "studio.record.updated", {"timer": "sla"})


def test_a_hidden_key_in_a_stored_filter_never_matches() -> None:
    payload = {"package_id": PKG, "record_id": REC, "actor": "x@a.test"}
    for source in preview.STUDIO_EVENT_SOURCES:
        for key in ("record_id", "actor"):
            assert not triggers.event_trigger_matches(
                {"source": source, "filter": {key: payload[key]}}, source, "", payload)


def test_an_author_who_was_not_checked_gets_the_short_payload(door, monkeypatch) -> None:
    """A check that lets the workflow start and names no owner."""
    async def hears(*_a: Any, **_k: Any) -> bool:
        return True

    monkeypatch.setattr(triggers, "_author_may_hear", hears)
    asyncio.run(triggers.dispatch_event(
        "studio", "studio.record.created",
        {"package_id": PKG, "record_id": REC, "op": "create", "new_key": 1}))
    assert door.starts[0]["trigger_payload"] == {
        "source": "studio", "event_type": "studio.record.created",
        "package_id": PKG, "op": "create"}
    assert triggers.shared_payload(["record_id"]) == {}


def test_the_trigger_step_is_cut_by_its_id_and_not_only_as_an_equal_copy() -> None:
    """An output of the trigger step that differs from the stored payload."""
    from gateway.routes.workflows.runs import _RunCut

    cut = _RunCut(frozenset({"start"}), {"object": "visit", "record_id": REC})
    drift = {"output": {"object": "visit", "record_id": REC, "actor": "x@a.test", "n": 1}}
    assert cut.result("start", drift) == {"output": {"object": "visit"}}
    assert cut.result("later", drift) == drift  # the gap of C8d
