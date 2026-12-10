"""WS-SF SF-3b — the stored triage verdict, hermetic half (task 4384).

Spec: ``project-docs/specs/software_factory.md`` §3.3b.
Code: ``gateway/align/trigger.py`` (``enqueue_triage``),
``gateway/align/triage.py`` (the job and the read),
``gateway/jobs/daily_cap.py`` (the shared cap).

No database here. The R8 half, on a real Postgres, is
``tests/unit/test_alignment_findings_r8.py``. This file proves the rules
that need no SQL: the gate reads no database, the dedupe key, SF-2 missing
writes no row and makes no model call, a ``None`` verdict writes no row, the
cap counts one unit for each check that misses the exact key (SF-3d), over
the cap no embed and no model call, the payer rule, the order of the run, and
the source fences of the seam.

**The mutations (R7).** Each line below makes a named test go red.

* M1. ``trigger.triage_enabled``: drop the flag test.
  ``test_the_flag_off_sends_no_sql`` goes red.
* M2. ``triage.run_job``: drop the ``find is None`` step.
  ``test_sf2_missing_writes_no_row_and_makes_no_call`` goes red.
* M3. ``triage._reserve``: drop the reservation.
  ``test_over_the_cap_the_job_queues_for_tomorrow`` goes red.
* M5. ``verdict.triage_verdict``: call ``reserve`` after the embed.
  ``test_over_the_cap_the_real_verdict_makes_no_embed_on_any_day`` goes red.
* M6. ``triage._capped_ask``: reserve a second unit before the call.
  ``test_the_cap_counts_one_unit_for_each_check`` goes red.
* M4. ``intake.capture_intake``: drop the ``enqueue_triage`` call.
  ``test_the_seam_capture_enqueues_after_the_intake_insert`` goes red.
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import inspect
import re
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.projects", reason="gateway not installed")

from acb_common import get_settings
from gateway.align import triage, trigger
from gateway.align import verdict as v
from gateway.jobs import daily_cap, queue, worker
from gateway.routes.projects import intake, tasks

from tests.unit.test_feed_decide import FakeRedis

_ROOT = Path(__file__).resolve().parents[2]
_GATEWAY = _ROOT / "apps" / "services" / "gateway" / "gateway"

ORG = "11111111-1111-1111-1111-111111111111"
TASK = "22222222-2222-2222-2222-222222222222"
OTHER = "33333333-3333-3333-3333-333333333333"
PROJECT = "44444444-4444-4444-4444-444444444444"
MEMBER = "owner@sf3b.test"


class _NoDatabase:
    """A session that fails on any use."""

    def __getattr__(self, name: str) -> Any:
        raise AssertionError(f"the gate must not touch the database ({name})")


def _row(title: str = "Pump leaks", description: str | None = "At plant seven") -> Any:
    return SimpleNamespace(title=title, description=description)


@pytest.fixture
def gate(monkeypatch: Any) -> Any:
    """The flag on for ORG, the worker on, and the kind registered."""
    settings = get_settings()
    monkeypatch.setattr(settings, "triage_verdict_orgs", ORG, raising=False)
    monkeypatch.setattr(settings, "job_queue", True, raising=False)
    monkeypatch.setattr(worker, "_HANDLERS", {})
    triage.register_jobs()
    return settings


# ── The gate and the enqueue ────────────────────────────────────────────────


def test_the_flag_off_sends_no_sql(gate: Any, monkeypatch: Any) -> None:
    monkeypatch.setattr(gate, "triage_verdict_orgs", "", raising=False)
    assert trigger.triage_enabled(ORG) is False
    assert asyncio.run(trigger.enqueue_triage(_NoDatabase(), TASK, ORG, row=_row())) is None


def test_the_flag_is_per_org_and_star_opens_each(gate: Any, monkeypatch: Any) -> None:
    assert trigger.triage_enabled(ORG) is True
    assert trigger.triage_enabled(OTHER) is False
    assert trigger.triage_enabled(None) is False
    monkeypatch.setattr(gate, "triage_verdict_orgs", "*", raising=False)
    assert trigger.triage_enabled(OTHER) is True


def test_the_worker_off_or_no_kind_closes_the_gate(gate: Any, monkeypatch: Any) -> None:
    monkeypatch.setattr(gate, "job_queue", False, raising=False)
    assert trigger.triage_enabled(ORG) is False
    monkeypatch.setattr(gate, "job_queue", True, raising=False)
    monkeypatch.setattr(worker, "_HANDLERS", {})
    assert trigger.triage_enabled(ORG) is False
    assert asyncio.run(trigger.enqueue_triage(_NoDatabase(), TASK, ORG, row=_row())) is None


def test_the_dedupe_key_is_triage_task_and_hash() -> None:
    digest = trigger.content_hash(_row())
    key = trigger.triage_dedupe_key(TASK, digest)
    assert key == f"triage:{TASK}:{digest}"
    assert len(key) == 108 <= queue.DEDUPE_CHARS
    assert digest == hashlib.sha256(b"Pump leaks\x00At plant seven").hexdigest()
    assert trigger.triage_dedupe_key(TASK, digest) != trigger.dedupe_key(TASK, digest)
    assert trigger.TRIAGE_KIND != trigger.KIND


def test_the_same_text_enqueues_nothing_and_sends_no_sql(gate: Any) -> None:
    before = _row()
    after = SimpleNamespace(title="Pump leaks", description="At plant seven", due_at="x")
    assert asyncio.run(trigger.enqueue_triage(
        _NoDatabase(), TASK, ORG, row=after, before=before)) is None


class _Session:
    """A session that records the SQL, and the savepoint."""

    def __init__(self, *, pending: bool = True, fail: bool = False) -> None:
        self.sql: list[str] = []
        self.pending = pending
        self.fail = fail
        self.savepoints = 0

    @contextlib.asynccontextmanager
    async def begin_nested(self) -> Any:
        self.savepoints += 1
        yield self

    async def execute(self, stmt: Any, params: Any = None) -> Any:
        self.sql.append(str(stmt))
        if self.fail:
            raise RuntimeError("boom")
        return SimpleNamespace(fetchone=lambda: (1,) if self.pending else None)


def test_an_edit_reads_the_pending_row_and_enqueues(gate: Any, monkeypatch: Any) -> None:
    calls: list[tuple[str, dict, str]] = []

    async def fake_enqueue(db: Any, kind: str, payload: dict, *, dedupe_key: str) -> Any:
        calls.append((kind, payload, dedupe_key))
        return queue.Enqueued("j1", True)

    monkeypatch.setattr(queue, "enqueue", fake_enqueue)
    db = _Session()
    done = asyncio.run(trigger.enqueue_triage(db, TASK, ORG, row=_row("New"),
                                              before=_row()))
    assert done == queue.Enqueued("j1", True)
    assert "pm_intake" in db.sql[0] and "pending" in db.sql[0]
    assert calls == [(trigger.TRIAGE_KIND, {"task_id": TASK},
                      trigger.triage_dedupe_key(TASK, trigger.content_hash(_row("New"))))]
    assert db.savepoints == 1


def test_an_edit_of_a_task_that_is_no_intake_item_enqueues_nothing(
        gate: Any, monkeypatch: Any) -> None:
    async def fake_enqueue(*a: Any, **k: Any) -> Any:
        raise AssertionError("no job for a task that is no pending intake item")

    monkeypatch.setattr(queue, "enqueue", fake_enqueue)
    db = _Session(pending=False)
    assert asyncio.run(trigger.enqueue_triage(db, TASK, ORG, row=_row("New"),
                                              before=_row())) is None


def test_a_failed_enqueue_never_raises(gate: Any) -> None:
    db = _Session(fail=True)
    assert asyncio.run(trigger.enqueue_triage(db, TASK, ORG, row=_row())) is None


# ── The job ─────────────────────────────────────────────────────────────────


def _claim() -> queue.Claim:
    return queue.Claim(id="j1", organization_id=ORG, kind=trigger.TRIAGE_KIND,
                       payload={"task_id": TASK}, attempts=1, max_attempts=5, token="tok")


ITEM = triage.ItemState(task_id=TASK, project_id=PROJECT, title="Pump leaks",
                        description="At plant seven", created_by=MEMBER, source=None,
                        source_ref=None)


class Box:
    """The DB half of the job, faked. ``verdict`` is what the verdict gives,
    and ``model`` says whether it calls ``ask`` first."""

    def __init__(self, monkeypatch: Any, *, item: Any = ITEM, stop: bool = False,
                 payer: str | None = MEMBER, model: bool = True,
                 verdict: v.Verdict | None = None, used: int = 0) -> None:
        self.sessions = 0
        self.completed = 0
        self.enqueued: list[dict[str, Any]] = []
        self.written: list[tuple[v.Verdict, str]] = []
        self.asked: list[str] = []
        self.verdict_calls: list[dict[str, Any]] = []
        self.embeds = 0
        self.redis = FakeRedis()
        from acb_common import tenant_redis
        from acb_common.tenant_redis import TenantRedis

        monkeypatch.setattr(tenant_redis, "get_tenant_redis", lambda **_: TenantRedis(self.redis))
        if used:
            self.redis.store[self.key()] = str(used)

        @contextlib.asynccontextmanager
        async def session(org: str | None = None) -> Any:
            self.sessions += 1
            yield SimpleNamespace()

        async def hold(db: Any, claim: Any) -> bool:
            return True

        async def complete(db: Any, claim: Any, *, now: Any) -> int:
            self.completed += 1
            return 1

        async def enqueue(db: Any, kind: str, payload: dict, **kw: Any) -> Any:
            self.enqueued.append({"kind": kind, "payload": payload, **kw})
            return queue.Enqueued("j2", True)

        async def read_item(db: Any, org: str, task_id: str) -> Any:
            return item

        async def blocked(db: Any, org: str, task_id: str, digest: str) -> bool:
            return stop

        async def active_payer(org: str, created_by: Any) -> str | None:
            return payer

        async def decide_ask(feature: str, **kw: Any) -> Any:
            self.asked.append(feature)
            return {"answer": True}

        async def fake_verdict(item_: Any, **kw: Any) -> Any:
            """The order of the real verdict: an exact hit (``model``
            False) spends nothing. A miss reserves, then embeds, then asks."""
            self.verdict_calls.append(kw)
            if model:
                if not await kw["reserve"]():
                    return None
                self.embeds += 1
                raw = await kw["ask"](v.FEATURE, build=None, read=None)
                if raw is None:
                    return None
            return verdict

        async def write(org: str, claim: Any, item_: Any, verdict_: Any, vis: str) -> int:
            self.written.append((verdict_, vis))
            await complete(None, claim, now=None)
            return 1

        monkeypatch.setattr(triage, "tenant_session", session)
        monkeypatch.setattr(queue, "hold", hold)
        monkeypatch.setattr(queue, "complete", complete)
        monkeypatch.setattr(queue, "enqueue", enqueue)
        monkeypatch.setattr(triage, "read_item", read_item)
        monkeypatch.setattr(triage, "blocked", blocked)
        monkeypatch.setattr(triage, "active_payer", active_payer)
        monkeypatch.setattr(triage, "decide_ask", decide_ask)
        monkeypatch.setattr(triage, "mode_for", lambda f: "on")
        monkeypatch.setattr(triage, "finder", lambda: (lambda *a, **k: []))
        monkeypatch.setattr(triage.v, "triage_verdict", fake_verdict)
        monkeypatch.setattr(triage, "_write", write)

    def key(self) -> str:
        return f"cc:{ORG}:{triage.CAP_NAMESPACE}:requests:{daily_cap.utc_date()}"

    def run(self) -> None:
        asyncio.run(triage.run_job(ORG, {"task_id": TASK}, _claim()))


NEW = v.Verdict(kind="new", reason="The model finds no open task that matches this item.")


def test_the_flag_off_job_makes_no_call(gate: Any, monkeypatch: Any) -> None:
    box = Box(monkeypatch, verdict=NEW)
    monkeypatch.setattr(gate, "triage_verdict_orgs", "", raising=False)
    box.run()
    assert box.verdict_calls == [] and box.asked == [] and box.written == []
    assert box.completed == 1


def test_sf2_missing_writes_no_row_and_makes_no_call(gate: Any, monkeypatch: Any) -> None:
    box = Box(monkeypatch, verdict=NEW)
    monkeypatch.setattr(triage, "finder", lambda: None)
    box.run()
    assert box.verdict_calls == [] and box.asked == [] and box.written == []
    assert box.completed == 1


def test_a_none_verdict_writes_no_row(gate: Any, monkeypatch: Any) -> None:
    box = Box(monkeypatch, verdict=None)
    box.run()
    assert box.asked == [v.FEATURE] and box.written == [] and box.completed == 1


def test_no_payer_spends_nothing(gate: Any, monkeypatch: Any) -> None:
    box = Box(monkeypatch, payer=None, verdict=NEW)
    box.run()
    assert box.verdict_calls == [] and box.asked == [] and box.written == []
    assert box.redis.store == {}


def test_the_same_hash_stops_before_the_call(gate: Any, monkeypatch: Any) -> None:
    box = Box(monkeypatch, stop=True, verdict=NEW)
    box.run()
    assert box.verdict_calls == [] and box.asked == [] and box.written == []


def test_a_task_that_is_no_pending_item_ends(gate: Any, monkeypatch: Any) -> None:
    box = Box(monkeypatch, item=None, verdict=NEW)
    box.run()
    assert box.verdict_calls == [] and box.written == [] and box.completed == 1


def test_the_verdict_runs_as_the_member_who_pays(gate: Any, monkeypatch: Any) -> None:
    box = Box(monkeypatch, verdict=NEW)
    box.run()
    (kw,) = box.verdict_calls
    assert kw["member"] == MEMBER and kw["payer"] == MEMBER
    assert box.written == [(NEW, "live")]


def test_the_mode_shadow_writes_a_shadow_row(gate: Any, monkeypatch: Any) -> None:
    box = Box(monkeypatch, verdict=NEW)
    monkeypatch.setattr(triage, "mode_for", lambda f: "shadow")
    box.run()
    assert box.written == [(NEW, "shadow")]


def test_the_cap_counts_one_unit_for_each_check(gate: Any, monkeypatch: Any) -> None:
    """An exact hit reserves nothing. A miss reserves ONE unit for its embed
    and its model call, in the mode ``on`` and in the mode ``shadow``. A
    verdict of None keeps its unit: the count is never given back."""
    exact = v.Verdict(kind="duplicate_of", reason=v.EXACT_REASON, task_id=OTHER,
                      origin="exact", score=1.0)
    box = Box(monkeypatch, model=False, verdict=exact)
    box.run()
    assert box.written == [(exact, "live")] and box.redis.store == {}
    for mode in ("on", "shadow"):
        box = Box(monkeypatch, verdict=NEW)
        monkeypatch.setattr(triage, "mode_for", lambda f, m=mode: m)
        box.run()
        assert box.redis.store[box.key()] == "1" and box.asked == [v.FEATURE]
    box = Box(monkeypatch, verdict=None)
    box.run()
    assert box.redis.store[box.key()] == "1" and box.written == []


def test_over_the_cap_the_job_queues_for_tomorrow(gate: Any, monkeypatch: Any) -> None:
    box = Box(monkeypatch, verdict=NEW, used=triage.DAILY_CAP)
    box.run()
    assert box.asked == [] and box.written == [] and box.embeds == 0
    (again,) = box.enqueued
    assert again["kind"] == trigger.TRIAGE_KIND and again["payload"] == {"task_id": TASK}
    assert again["dedupe_key"] == trigger.triage_dedupe_key(TASK, ITEM.digest)
    assert again["run_at"] == daily_cap.next_utc_day(datetime.now(UTC))
    assert box.redis.store[box.key()] == str(triage.DAILY_CAP), "the count is given back"
    assert triage.DAILY_CAP == 300


def _real_verdict(box: Box, monkeypatch: Any) -> list[str]:
    """Run the REAL ``verdict.triage_verdict`` in *box*: only its reads,
    its finder and its embed door are fakes. Returns the embed calls."""
    from gateway.routes.projects import core

    embeds: list[str] = []
    monkeypatch.setattr(triage.v, "triage_verdict", _TRIAGE_VERDICT)

    async def embed(org: Any, user: Any, words: str) -> list[float]:
        embeds.append(words)
        return [0.5]

    async def resolve(db: Any, member: str) -> Any:
        return SimpleNamespace(email=member, params={})

    async def none(*a: Any, **k: Any) -> Any:
        return []

    monkeypatch.setattr(v, "default_query_vector", lambda: embed)
    monkeypatch.setattr(core, "resolve_visibility_for", resolve)
    monkeypatch.setattr(v, "visible_candidates", none)
    monkeypatch.setattr(v, "visible_projects", lambda *a, **k: _empty_dict())
    monkeypatch.setattr(v, "visible_open_epics", none)
    monkeypatch.setattr(triage, "finder", lambda: none)
    return embeds


async def _empty_dict() -> dict[str, str]:
    return {}


_TRIAGE_VERDICT = v.triage_verdict


def test_over_the_cap_the_real_verdict_makes_no_embed_on_any_day(
        gate: Any, monkeypatch: Any) -> None:
    """The real verdict, over the cap: no embed and no model call. The job
    queues itself for tomorrow. Tomorrow, still over, it spends nothing again."""
    box = Box(monkeypatch, verdict=NEW, used=triage.DAILY_CAP)
    embeds = _real_verdict(box, monkeypatch)
    for day in (1, 2):
        box.run()
        assert embeds == [] and box.asked == [] and box.written == []
        assert len(box.enqueued) == day
        assert box.redis.store[box.key()] == str(triage.DAILY_CAP)
    box.redis.store[box.key()] = "0"
    box.run()
    assert len(embeds) == 1 and box.asked == [v.FEATURE]
    assert box.redis.store[box.key()] == "1"


def test_a_bad_payload_gives_up(gate: Any, monkeypatch: Any) -> None:
    box = Box(monkeypatch, verdict=NEW)
    gave_up: list[str] = []

    async def give_up(db: Any, claim: Any, error: str, *, now: Any) -> bool:
        gave_up.append(error)
        return True

    monkeypatch.setattr(queue, "give_up", give_up)
    asyncio.run(triage.run_job(ORG, {"task_id": "nope"}, _claim()))
    assert gave_up == ["bad payload"] and box.verdict_calls == []


# ── The payer and the cap helper ────────────────────────────────────────────


def test_the_payer_is_an_address_of_an_active_member(monkeypatch: Any) -> None:
    assert triage.payer_of(" Owner@SF3B.test ") == "owner@sf3b.test"
    assert triage.payer_of("migrated-from-mcp-servers") is None
    assert triage.payer_of(None) is None

    async def left(org: str, member: str) -> str | None:
        return "status"

    async def stays(org: str, member: str) -> str | None:
        return None

    async def fails(org: str, member: str) -> str | None:
        raise RuntimeError("identity read failed")

    for fn, want in ((left, None), (stays, MEMBER), (fails, None)):
        monkeypatch.setattr(triage, "departed", fn)
        assert asyncio.run(triage.active_payer(ORG, MEMBER)) == want


def test_the_shared_cap_gives_the_count_back_at_the_cap(monkeypatch: Any) -> None:
    from acb_common import tenant_redis
    from acb_common.tenant_redis import TenantRedis

    redis = FakeRedis()
    monkeypatch.setattr(tenant_redis, "get_tenant_redis", lambda **_: TenantRedis(redis))
    day = "2026-11-30"
    assert asyncio.run(daily_cap.reserve("ns", ORG, day, 2)) is True
    assert asyncio.run(daily_cap.reserve("ns", ORG, day, 2)) is True
    assert asyncio.run(daily_cap.reserve("ns", ORG, day, 2)) is False
    assert asyncio.run(daily_cap.used("ns", ORG, day)) == 2
    assert redis.ttl[f"cc:{ORG}:ns:requests:{day}"] == daily_cap.TTL_S
    assert daily_cap.next_utc_day(datetime(2026, 11, 30, 23, 59, tzinfo=UTC)) == datetime(
        2026, 12, 1, tzinfo=UTC)


def test_one_cap_helper_and_no_private_copy() -> None:
    """The note labels call the shared helper. No new module counts by hand."""
    from gateway.crm_sync import note_labels

    src = inspect.getsource(note_labels.reserve_request)
    assert "daily_cap.reserve" in src and "incr" not in src
    assert "daily_cap.reserve" in inspect.getsource(triage._reserve)
    assert ".incr(" not in inspect.getsource(triage)


# ── The read and the source fences ──────────────────────────────────────────


def test_the_read_holds_the_subject_and_the_target_by_visibility() -> None:
    from gateway.routes.projects.core import Visibility, task_visibility_clause

    vis = Visibility(unrestricted=False, email="c@sf3b.test", groups=(),
                     organization_id=ORG)
    sql = triage.read_sql(vis)
    assert task_visibility_clause(vis, "t") in sql
    assert task_visibility_clause(vis, "g") in sql
    assert task_visibility_clause(vis, "e") in sql
    assert vis.project_clause("f.suggested_project_id") in sql
    assert "f.visibility = 'live'" in sql
    assert "f.visibility = 'live'" not in triage.read_sql(vis, include_shadow=True)


def test_the_job_registers_detached_idempotent_own_rows(gate: Any) -> None:
    assert worker.effects()[trigger.TRIAGE_KIND] == ("own_rows", None)
    entry = worker._HANDLERS[trigger.TRIAGE_KIND]
    assert entry.mode == "detached" and entry.idempotent is True


def test_the_seam_capture_enqueues_after_the_intake_insert() -> None:
    # SF-7 (task 4314): the route and the GitHub path share one capture core.
    assert "await capture_task_in(" in inspect.getsource(intake.capture_intake)
    src = inspect.getsource(intake.capture_task_in)
    wrapper = src.index('insert_row(db, "pm_intake"')
    call = src.index("await enqueue_triage(")
    assert wrapper < call, "the job is queued after the wrapper exists"
    assert "known_intake=True" in src[call:call + 200]


def test_the_seam_patch_enqueues_with_before() -> None:
    src = inspect.getsource(tasks.patch_task)
    assert re.search(r"await enqueue_triage\(db, task_id, current_tenant\(\), row=after, "
                     r"before=before\)", src)


def test_main_imports_the_job_in_its_own_try() -> None:
    src = (_GATEWAY / "main.py").read_text(encoding="utf-8")
    at = src.index("from gateway.align import triage as _align_triage")
    assert src.rfind("try:", 0, at) > src.rfind("except", 0, at)


def test_no_task_text_and_no_other_app_table_in_the_new_modules() -> None:
    for path in (_GATEWAY / "align" / "triage.py", _GATEWAY / "jobs" / "daily_cap.py"):
        src = path.read_text(encoding="utf-8")
        assert "crm_" not in src, path
    # The log line of the job carries ids, a reason and counts only.
    for call in re.findall(r"_line\(([^)]*)\)", inspect.getsource(triage.run_job)):
        assert "title" not in call and "description" not in call and "words" not in call


# ── SF-4d (task 4649): the batch read and the verdict route ─────────────────


def test_sf4d_one_builder_serves_the_single_and_the_batch_read() -> None:
    from gateway.routes.projects.core import Visibility, task_visibility_clause

    vis = Visibility(unrestricted=False, email="c@sf3b.test", groups=(),
                     organization_id=ORG)
    one, many = triage.read_sql(vis), triage.read_sql(vis, many=True)
    assert "f.subject_id = CAST(:task_id AS uuid)" in one and one.endswith("LIMIT 1")
    assert "f.subject_id = ANY(CAST(:task_ids AS uuid[]))" in many
    assert "LIMIT" not in many and ":task_id " not in many
    # The two differ only in the subject predicate and the limit.
    assert many.replace("ANY(CAST(:task_ids AS uuid[]))", "CAST(:task_id AS uuid)") + \
        " LIMIT 1" == one
    for alias in ("t", "g", "e"):
        assert task_visibility_clause(vis, alias) in many
    assert "f.visibility = 'live'" in many


def test_sf4d_the_batch_read_with_no_id_or_no_org_sends_no_sql() -> None:
    from gateway.routes.projects.core import Visibility

    vis = Visibility(unrestricted=True, email="a@sf3b.test", groups=(),
                     organization_id=ORG)
    assert asyncio.run(triage.read_triage_findings(_NoDatabase(), vis, [])) == []
    assert asyncio.run(triage.read_triage_findings(_NoDatabase(), vis, ["x"])) == []
    assert asyncio.run(triage.read_triage_findings(_NoDatabase(), None, [TASK])) == []


def test_sf4d_both_reads_share_one_row_rule() -> None:
    """The stale-hash rule and the hidden-suggestion rule live in ONE place."""
    for read in (triage.read_triage_finding, triage.read_triage_findings):
        src = inspect.getsource(read)
        assert "_finding_of(" in src and "content_hash(" not in src
        assert "project_seen" not in src and "_seen_rung" not in src


def _verdict_route() -> Any:
    from fastapi.routing import APIRoute
    from gateway.routes.projects import router

    return [r for r in router.routes if isinstance(r, APIRoute)
            and r.path == "/projects/intake/verdicts"]


def test_sf4d_the_route_is_registered_and_no_path_parameter_takes_it() -> None:
    from fastapi.routing import APIRoute
    from gateway.routes.projects import router
    from starlette.routing import Match

    (route,) = _verdict_route()
    assert route.methods == {"GET"} and route.endpoint is intake.list_intake_verdicts
    scope = {"type": "http", "method": "GET", "path": "/projects/intake/verdicts",
             "root_path": ""}
    first = next(r for r in router.routes if isinstance(r, APIRoute)
                 and r.matches(scope)[0] == Match.FULL)
    assert first is route, f"{first.path} takes the verdict path first"


def test_sf4d_the_route_is_in_no_door_set_and_takes_no_shadow_switch() -> None:
    from acb_auth import agent_oauth

    assert ("GET", "/projects/intake/verdicts") not in agent_oauth.MCP_ROUTES
    params = set(inspect.signature(intake.list_intake_verdicts).parameters)
    # SF-5b (task 4385) added the one-item filter `task_id`.
    assert params == {"user", "project_id", "page", "task_id"}
    assert "include_shadow" not in inspect.getsource(intake.list_intake_verdicts)


def test_sf4d_the_flag_off_route_opens_no_session(gate: Any, monkeypatch: Any) -> None:
    from gateway.routes.projects.core import Page

    def no_session() -> Any:
        raise AssertionError("the flag-off route opened a session")

    monkeypatch.setattr(gate, "triage_verdict_orgs", "", raising=False)
    monkeypatch.setattr(intake, "current_tenant", lambda: ORG)
    monkeypatch.setattr(intake, "_tenant_session", no_session)
    out = asyncio.run(intake.list_intake_verdicts(
        user=SimpleNamespace(email=MEMBER), project_id=PROJECT, page=Page(1, 50)))
    assert out == {"rows": []}
    # SF-5b (task 4385): the one-item read says that no verdict can come,
    # still with no session and no SQL.
    one = asyncio.run(intake.list_intake_verdicts(
        user=SimpleNamespace(email=MEMBER), project_id=None, page=Page(1, 50),
        task_id=TASK))
    assert one == {"rows": [], "waiting": False}


@pytest.mark.parametrize(("queued", "waiting"), [([], False), ([TASK], True)])
def test_sf5b_waiting_comes_from_the_queue_read(
    gate: Any, monkeypatch: Any, queued: list[str], waiting: bool,
) -> None:
    """SF-5b (task 4385): with no verdict row, ``waiting`` is True only when
    the visibility-scoped queue read finds the item. A hidden item reads as
    an absent one. The R8 file proves it on a real database."""
    from gateway.routes.projects.core import Page

    sqls: list[str] = []

    class _Db:
        async def execute(self, stmt: Any, params: Any) -> Any:
            sqls.append(str(stmt))
            assert params["one_tid"] == TASK
            return SimpleNamespace(fetchall=lambda: [(t,) for t in queued])

    @contextlib.asynccontextmanager
    async def session() -> Any:
        yield _Db()

    async def visibility(_db: Any, _user: Any) -> Any:
        return SimpleNamespace(params={})

    async def no_findings(_db: Any, _vis: Any, _ids: list[str]) -> list:
        return []

    monkeypatch.setattr(intake, "current_tenant", lambda: ORG)
    monkeypatch.setattr(intake, "_tenant_session", session)
    monkeypatch.setattr(intake, "resolve_visibility", visibility)
    monkeypatch.setattr(intake, "task_visibility_clause", lambda _vis: "TRUE")
    monkeypatch.setattr(triage, "read_triage_findings", no_findings)
    out = asyncio.run(intake.list_intake_verdicts(
        user=SimpleNamespace(email=MEMBER), project_id=None, page=Page(1, 50),
        task_id=TASK))
    assert out == {"rows": [], "waiting": waiting}
    assert len(sqls) == 1 and "pm_intake" in sqls[0]


def test_sf4d_the_wire_holds_no_visibility_and_no_score() -> None:
    found = triage.TriageFinding(
        id="f", task_id=TASK, verdict="new", target_task_id=None,
        suggested_project_id=None, suggested_epic_id=None, suggested_rung=None,
        reason="r", origin="model", score=0.9, visibility="live",
        raised_at=None, surfaced_at=None)
    wire = intake._verdict_wire(found)
    assert set(wire) == {"task_id", "verdict", "target_task_id", "reason", "suggested"}
    assert wire["suggested"] is None
    shaped = intake._verdict_wire(SimpleNamespace(**{**found.__dict__, "suggested_rung": 0}))
    assert shaped["suggested"] == {"project_id": None, "epic_id": None, "rung": 0}
