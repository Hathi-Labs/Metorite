"""SBX-12a, the repair of a failed tool, on a real database (R8). Fence SBX-F17.

Spec: ``project-docs/specs/agent_sandbox.md`` §12.12, done-when 7, 8, 15,
15b and 15c (task 3427). The hermetic half is ``test_user_tool_repair.py``.
SBX-12c (task 4889, level (b)) adds D2, D3, D5, D6 and D11 at the end: the
repair of a tool of another member, ``persist_member_repair``, on a real
database. Its members are the owner ANA, the author BEN, a third member CAL and
the approver ABE of org A, and ANA of org B.

Each claim, row and store write runs as the non-privileged app role of the
``promoted`` fixture (NOSUPERUSER, NOBYPASSRLS), so FORCE RLS binds. Only
the seed of a chat and the cleanup use the admin engine. The tests use two
orgs and two members.

Run (a PRIVATE ladder database, one R8 suite at a time)::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_user_tool_repair_r8.py -v -rs

Without the database every test here SKIPS, and the run reads green. A skip
is not a pass. ``tests/fences.json`` names this file in ``must_run``.

Each test names the mutation that turns it red (R7).
"""
from __future__ import annotations

import asyncio
import copy
import hashlib
import json
import time
import uuid
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import get_settings
from acb_common.db import tenant_session
from gateway.package_host import store as host
from gateway.studio import packages_store as store
from gateway.studio import user_tool_runs as runs_store
from sqlalchemy import text

from tests.unit import _r8_lists as r8_lists
from tests.unit._studio_approval import approve_live
from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    promoted,
)
from tests.unit.test_studio_packages_store import MANIFEST

TAG = uuid.uuid4().hex[:8]
ANA = f"ana.{TAG}@sbx12a.test"
BEN = f"ben.{TAG}@sbx12a.test"
CAL = f"cal.{TAG}@sbx12a.test"
ABE = f"abe.{TAG}@sbx12a.test"
_LIKE = f"%.{TAG}@sbx12a.test"
CATALOG = {"crm.create_lead": "B"}
RUN = f"run-{TAG}"

FILES_ONE = {
    "tool.json": json.dumps({"name": "count", "scopes": ["crm.read"]}),
    "main.py": "print('BROKEN')\n",
    "requirements.lock": "",
}
FILES_FIXED = {**FILES_ONE, "main.py": "print('fixed')\n"}


def _sha(files: dict[str, str]) -> str:
    canon = json.dumps(files, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canon.encode("utf-8")).hexdigest()


def _dsn(url: Any) -> str:
    return url.render_as_string(hide_password=False)


@pytest.fixture
def world(promoted):  # noqa: F811
    """Org A and org B. A chat of Ana in org A, one of Ben in org A, and one
    of Ana in org B."""
    p = promoted
    w = SimpleNamespace(p=p, a=p.org_a, b=p.org_b, chats=[])
    w.chat_a = _chat(w, w.a, ANA)
    w.chat_ben = _chat(w, w.a, BEN)
    w.chat_b = _chat(w, w.b, ANA)
    yield w
    with p.admin_engine.begin() as c:
        c.execute(text("DELETE FROM user_tool_runs WHERE member_email LIKE :e"), {"e": _LIKE})
        c.execute(text("DELETE FROM app_audit WHERE user_email LIKE :e"), {"e": _LIKE})
        c.execute(text("DELETE FROM apps WHERE owner_email LIKE :e"), {"e": _LIKE})
        for sid in w.chats:
            c.execute(text("DELETE FROM chat_session WHERE id = :s"), {"s": sid})


def _chat(w: Any, org: str, owner: str) -> str:
    sid = f"sbx12a-{TAG}-{uuid.uuid4().hex[:8]}"
    with w.p.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO chat_session (id, user_id, agent_name, title, message_count, "
            "visibility, organization_id) VALUES (:id, :u, 'orchestrator', 'Repair', 1, "
            "'private', CAST(:o AS uuid))"), {"id": sid, "u": owner, "o": org})
    w.chats.append(sid)
    return sid


def _go(w: Any, fn: Any) -> Any:
    async def go() -> Any:
        async with tenant_engine_scope(_dsn(w.p.app_url)):
            return await fn()
    return asyncio.run(go())


async def _failed_run(org: str, member: str, thread: str, app: str, *, version: int = 1,
                      run_id: str = RUN) -> str:
    """One failed ``run`` row, as ``run_tool`` writes it."""
    async with tenant_session(org) as db:
        row = await runs_store.record_run(
            db, member=member, run_id=run_id, thread_id=thread, phase="run",
            backend="docker-runc", outcome="failed", exit_code=1, wall_ms=900, api_reads=2,
            error_class="run_exit_code", app_id=app, version=version)
    assert row is not None
    return row


async def _claim(org: str, member: str, failed: str, app: str, *, version: int = 1,
                 run_id: str = RUN, hold: asyncio.Event | None = None,
                 claimed: asyncio.Event | None = None) -> bool:
    async with tenant_session(org) as db:
        got = await runs_store.claim_repair(db, member=member, run_id=run_id, failed_id=failed,
                                            app_id=app, version=version, signal="exit_code")
        if claimed is not None:
            claimed.set()
        if hold is not None:
            await hold.wait()
    return got


def _rows(w: Any) -> list[Any]:
    with w.p.admin_engine.connect() as c:
        return list(c.execute(text(
            "SELECT CAST(id AS text), organization_id::text, member_email, run_id, phase, "
            "outcome, CAST(app_id AS text), version, signal, CAST(repair_of AS text), "
            "thread_id FROM user_tool_runs WHERE member_email LIKE :e "
            "ORDER BY started_at, id"), {"e": _LIKE}))


def _engine_fakes(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Any:
    """The step engine on a fake broker, with the real ``record_run`` and
    the real ``tenant_session``. The mint and the counts are fakes, because
    the R8 world has no Redis."""
    from acb_auth import sandbox_capabilities, sandbox_door_faults, sandbox_dry_writes
    from acb_skills import user_tool_build as ute

    from tests.unit._sandbox_broker_fakes import configure_env
    from tests.unit.test_user_tool_build import DOOR_TOKEN, stub_pypi

    env = configure_env(monkeypatch, tmp_path)
    s = env["settings"]
    monkeypatch.setattr(s, "maf_coding_scope", "tools:*")
    monkeypatch.setattr(s, "sandbox_egress_enabled", True)
    monkeypatch.setattr(s, "sandbox_egress_door_upstream", "10.0.0.5:8080")

    async def mint(**kw: Any) -> Any:
        return sandbox_capabilities.Minted(token=DOOR_TOKEN, expires_at=None)  # type: ignore[arg-type]

    async def nothing(**kw: Any) -> int:
        return 0

    async def counts(org: str, token_sha256: str) -> Any:
        return sandbox_capabilities.DoorCounts(calls=2, refusals=0)

    async def no_faults(org: str, token_sha256: str) -> int:
        return 0

    async def no_dry(org: str, token_sha256: str) -> Any:
        return sandbox_dry_writes.DryWrites()

    monkeypatch.setattr(sandbox_capabilities, "mint", mint)
    monkeypatch.setattr(sandbox_capabilities, "revoke_step", nothing)
    monkeypatch.setattr(sandbox_capabilities, "door_counts", counts)
    monkeypatch.setattr(sandbox_door_faults, "door_faults", no_faults)
    # SBX-2b-1: the run step reads the mail count. The R8 world has no Redis.
    monkeypatch.setattr(sandbox_door_faults, "door_mail_reads", no_faults)
    monkeypatch.setattr(sandbox_dry_writes, "dry_writes", no_dry)
    stub_pypi(monkeypatch)
    return ute


async def _repair_build(ute: Any, monkeypatch: pytest.MonkeyPatch, *, org: str, thread: str,
                        failed: str, unclaimed: bool) -> None:
    """A repair build of the engine with ``repair_of``: one smoke round and
    one first run, or a build whose claim got no row."""
    from orchestrator import sandbox_broker as sb

    from tests.unit.test_user_tool_build import (
        FakeBroker,
        bound_run,
        package_files,
        passing,
        write_package,
    )

    with bound_run(org, member=ANA, thread=thread):
        broker = FakeBroker(sb.read_tool_binding().tool_data)
        monkeypatch.setattr(ute, "_broker", lambda: broker)
        passing(broker)
        async with ute.start_build({"crm:read"}, repair_of=failed) as build:
            if unclaimed:
                build.unclaimed = True
                return
            write_package(broker.tool_data / "pkg", package_files())
            assert (await build.run_smoke()).passed
            assert (await build.first_run({"n": 2})).passed


# ── done-when 7: one claim ─────────────────────────────────────────────────


@_DB_GATE
def test_one_claim_for_each_failed_run(world: Any, monkeypatch: pytest.MonkeyPatch,
                                       tmp_path: Path) -> None:
    """Done-when 7 (decision 2), as the NOBYPASSRLS role. Two claims of one
    failed run in two sessions give the row to one claim: the second waits
    on the row lock of the first, then reads the signal. A second failed run
    of the same tool in the same agent run gets no claim. Another member,
    another org, another version and a row that is not a failed run get no
    claim. A lost claim writes no ``build`` row.

    Mutations: drop ``r.signal IS NULL`` or the ``NOT EXISTS`` from
    ``_CLAIM_SQL``, or write the build row of an unclaimed build -> red."""
    ute = _engine_fakes(monkeypatch, tmp_path)
    w = world
    app = str(uuid.uuid4())

    async def go() -> dict[str, Any]:
        out: dict[str, Any] = {}
        first = await _failed_run(w.a, ANA, w.chat_a, app)
        hold, claimed = asyncio.Event(), asyncio.Event()
        one = asyncio.ensure_future(_claim(w.a, ANA, first, app, hold=hold, claimed=claimed))
        await asyncio.wait_for(claimed.wait(), 10)
        two = asyncio.ensure_future(_claim(w.a, ANA, first, app))
        await asyncio.sleep(0.3)
        out["two_waited"] = not two.done()
        hold.set()
        out["pair"] = await asyncio.wait_for(asyncio.gather(one, two), 10)
        second = await _failed_run(w.a, ANA, w.chat_a, app)
        out["second"] = await _claim(w.a, ANA, second, app)
        other_run = await _failed_run(w.a, ANA, w.chat_a, app, run_id=f"{RUN}-2")
        out["other_member"] = await _claim(w.a, BEN, other_run, app, run_id=f"{RUN}-2")
        out["other_org"] = await _claim(w.b, ANA, other_run, app, run_id=f"{RUN}-2")
        out["other_version"] = await _claim(w.a, ANA, other_run, app, version=2,
                                            run_id=f"{RUN}-2")
        out["other_app"] = await _claim(w.a, ANA, other_run, str(uuid.uuid4()),
                                        run_id=f"{RUN}-2")
        async with tenant_session(w.a) as db:
            passed = await runs_store.record_run(
                db, member=ANA, run_id=f"{RUN}-3", thread_id=w.chat_a, phase="run",
                backend="docker-runc", outcome="succeeded", exit_code=0, app_id=app, version=1)
        out["passed_row"] = await _claim(w.a, ANA, str(passed), app, run_id=f"{RUN}-3")
        out["own_later"] = await _claim(w.a, ANA, other_run, app, run_id=f"{RUN}-2")
        out["first"], out["second_id"], out["other_run"] = first, second, other_run
        await _repair_build(ute, monkeypatch, org=w.a, thread=w.chat_a, failed=second,
                            unclaimed=True)
        return out

    out = _go(w, go)
    assert out["two_waited"] is True, "the second claim waited on the row lock"
    assert sorted(out["pair"]) == [False, True], out["pair"]
    assert out["second"] is False, "one claim for each tool in each agent run"
    for case in ("other_member", "other_org", "other_version", "other_app", "passed_row"):
        assert out[case] is False, case
    assert out["own_later"] is True, "the control: the owner of that run claims it"
    rows = {r[0]: r for r in _rows(w)}
    assert rows[out["first"]][8] == "exit_code"
    assert rows[out["second_id"]][8] is None
    assert [r for r in rows.values() if r[4] == "build"] == [], "a lost claim writes no row"


@_DB_GATE
def test_repair_claimed_reads_the_cap(world: Any) -> None:
    """Decision 2, the read before the card (review P2), as the NOBYPASSRLS
    role. ``repair_claimed`` is False before the claim and True after it, for
    the run and the tool of the claim only. A session of org B reads False
    for the same run and tool. The read writes nothing.

    Mutations: drop ``signal IS NOT NULL`` or the ``app_id`` filter from
    ``_CLAIMED_SQL`` -> red."""
    w = world
    app = str(uuid.uuid4())
    run = f"{RUN}-cap"

    async def claimed(org: str, run_id: str, app_id: str) -> bool:
        async with tenant_session(org) as db:
            return await runs_store.repair_claimed(db, run_id=run_id, app_id=app_id)

    async def go() -> dict[str, Any]:
        out: dict[str, Any] = {}
        failed = await _failed_run(w.a, ANA, w.chat_a, app, run_id=run)
        out["before"] = await claimed(w.a, run, app)
        assert await _claim(w.a, ANA, failed, app, run_id=run)
        out["after"] = await claimed(w.a, run, app)
        out["other_app"] = await claimed(w.a, run, str(uuid.uuid4()))
        out["other_run"] = await claimed(w.a, f"{run}-x", app)
        out["other_org"] = await claimed(w.b, run, app)
        return out

    out = _go(w, go)
    assert (out["before"], out["after"]) == (False, True), out
    assert out["other_app"] is False and out["other_run"] is False
    assert out["other_org"] is False, "RLS and the org filter hide the row of org A"


# ── done-when 8: the rows ──────────────────────────────────────────────────


@_DB_GATE
def test_the_rows_of_a_repair(world: Any, monkeypatch: pytest.MonkeyPatch,
                              tmp_path: Path) -> None:
    """Done-when 8, as the NOBYPASSRLS role. The failed run row holds its
    ``signal``. Each row of the repair build (``build``, ``smoke`` and the
    first ``run``) holds ``repair_of`` = the id of the failed run, in the
    org and the chat of the run, with the member of the run. A session of
    org B reads none of them.

    Mutations: drop ``repair_of`` from ``_INSERT_SQL`` or from
    ``ToolBuild._write_row`` -> red."""
    ute = _engine_fakes(monkeypatch, tmp_path)
    w = world
    app = str(uuid.uuid4())

    async def go() -> Any:
        failed = await _failed_run(w.a, ANA, w.chat_a, app)
        assert await _claim(w.a, ANA, failed, app)
        await _repair_build(ute, monkeypatch, org=w.a, thread=w.chat_a, failed=failed,
                            unclaimed=False)
        async with tenant_session(w.b) as db:
            seen_by_b = (await db.execute(text(
                "SELECT count(*) FROM user_tool_runs WHERE repair_of = CAST(:f AS uuid) "
                "OR id = CAST(:f AS uuid)"), {"f": failed})).scalar()
        return failed, seen_by_b

    failed, seen_by_b = _go(w, go)
    rows = _rows(w)
    (failed_row,) = [r for r in rows if r[0] == failed]
    assert failed_row[8] == "exit_code" and failed_row[9] is None
    built = [r for r in rows if r[0] != failed]
    assert sorted(r[4] for r in built) == ["build", "run", "smoke"], built
    for r in built:
        assert r[9] == failed, r
        assert (r[1], r[2], r[10]) == (w.a, ANA, w.chat_a), r
        assert r[8] is None, "only the claim writes signal"
    assert seen_by_b == 0


# ── done-when 15, 15b and 15c: persist_repair ──────────────────────────────


def _manifest(**patch: Any) -> dict[str, Any]:
    d = copy.deepcopy(MANIFEST)
    d["id"] = f"tool-{uuid.uuid4().hex[:8]}"
    d.update(patch)
    return d


async def _tool(org: str, member: str = ANA, files: dict[str, str] | None = None) -> str:
    """A package of *member* at version 1, with *files*."""
    async with tenant_session(org) as db:
        pkg = await store.create_package(db, member, _manifest(), author=store.NO_HISTORY)
    async with tenant_session(org) as db:
        await store.publish_version(db, member, pkg.id, "", catalog=CATALOG,
                                    files=files or FILES_ONE)
    return pkg.id


async def _persist(org: str, member: str, pid: str, *, base_version: int = 1,
                   base_sha256: str | None = None, gates: Any = None) -> Any:
    try:
        async with tenant_session(org) as db:
            return await store.persist_repair(
                db, member, pid, base_version=base_version,
                base_sha256=_sha(FILES_ONE) if base_sha256 is None else base_sha256,
                files=FILES_FIXED, catalog=CATALOG,
                gates=(lambda: True) if gates is None else gates,
                repair_of=str(uuid.uuid4()))
    except store.ToolPersistRefused as exc:
        return f"refused:{exc}"


async def _state(org: str, pid: str) -> dict[str, Any]:
    """The package row, its versions and its audit rows, read as org A's
    app role."""
    async with tenant_session(org) as db:
        app = (await db.execute(text(
            "SELECT live_version, paused_at IS NOT NULL, manifest FROM apps "
            "WHERE id = CAST(:i AS uuid)"), {"i": pid})).first()
        versions = (await db.execute(text(
            "SELECT version, files, manifest FROM app_versions WHERE app_id = CAST(:i AS uuid) "
            "ORDER BY version"), {"i": pid})).all()
        audits = (await db.execute(text(
            "SELECT kind, detail FROM app_audit WHERE app_id = CAST(:i AS uuid) "
            "ORDER BY id"), {"i": pid})).all()
    return {"live": app[0], "paused": app[1], "manifest": app[2],
            "versions": [(int(v[0]), v[1], v[2]) for v in versions],
            "audits": [(a[0], a[1]) for a in audits]}


@_DB_GATE
def test_persist_repair_owner_and_version(world: Any) -> None:
    """Done-when 15 (decision 7), as the NOBYPASSRLS role. ``persist_repair``
    refuses a package of another member, a package of org B, a
    ``live_version`` that moved, a version N whose files hash is not the
    base hash, a package that an admin paused, and ``gates`` that answer
    false. Each refusal writes no version and no audit row, and
    ``live_version`` stays N. The control writes version 2 with the repaired
    files and one audit row that names ``repair_of``.

    Mutations: drop the ``owner_email`` filter, the ``live_version`` check,
    the hash check, the pause check or the gates call -> red."""
    w = world

    async def go() -> dict[str, Any]:
        out: dict[str, Any] = {}
        pid = await _tool(w.a)
        before = await _state(w.a, pid)
        out["other_member"] = await _persist(w.a, BEN, pid)
        out["other_org"] = await _persist(w.b, ANA, pid)
        out["hash"] = await _persist(w.a, ANA, pid, base_sha256="0" * 64)
        out["gates_false"] = await _persist(w.a, ANA, pid, gates=lambda: False)
        out["gates_truthy"] = await _persist(w.a, ANA, pid, gates=lambda: 1)
        out["base_two"] = await _persist(w.a, ANA, pid, base_version=2)
        async with tenant_session(w.a) as db:
            await store.pause_package(db, ANA, pid)
        out["paused"] = await _persist(w.a, ANA, pid)
        async with tenant_session(w.a) as db:
            await store.resume_package(db, ANA, pid)
        out["after_refusals"] = await _state(w.a, pid)
        out["before"] = before
        # The live version moves to 2 by a plain publish of other files.
        moved = await _tool(w.a)
        async with tenant_session(w.a) as db:
            await store.publish_version(db, ANA, moved, "", catalog=CATALOG,
                                        files={**FILES_ONE, "main.py": "print(2)\n"})
        out["moved"] = await _persist(w.a, ANA, moved)
        out["moved_state"] = await _state(w.a, moved)

        async def async_gates() -> bool:
            return True

        stored = await _persist(w.a, ANA, pid, gates=async_gates)
        out["stored"] = (stored.version, stored.package_id)
        out["after"] = await _state(w.a, pid)
        return out

    out = _go(w, go)
    for case, code in (("other_member", "not_found"), ("other_org", "not_found"),
                       ("hash", "files_hash_mismatch"), ("gates_false", "gates_off"),
                       ("gates_truthy", "gates_off"), ("base_two", "not_found"),
                       ("paused", store.TOOL_PAUSED), ("moved", "live_version_moved")):
        assert out[case] == f"refused:{code}", (case, out[case])
    before, after_refusals = out["before"], out["after_refusals"]
    assert [v[0] for v in after_refusals["versions"]] == [1]
    assert after_refusals["live"] == 1
    new_audits = after_refusals["audits"][len(before["audits"]):]
    assert all(a[0] != "publish" for a in new_audits), "a refusal writes no publish row"
    assert out["moved_state"]["live"] == 2 and len(out["moved_state"]["versions"]) == 2
    assert out["stored"][0] == 2
    after = out["after"]
    assert after["live"] == 2
    assert [(v[0], v[1]) for v in after["versions"]] == [(1, FILES_ONE), (2, FILES_FIXED)]
    publish = [a for a in after["audits"] if a[0] == "publish"]
    detail = publish[-1][1] if isinstance(publish[-1][1], dict) else json.loads(publish[-1][1])
    assert detail["base_version"] == 1 and detail["notes"] == store.REPAIR_NOTES
    assert uuid.UUID(detail["repair_of"])
    assert len(publish) == 2, "one publish row for version 1, one for the repair"


@_DB_GATE
def test_a_pause_stops_the_persist(world: Any) -> None:
    """Done-when 15c (decision 7), as the NOBYPASSRLS role. An admin pauses
    the package after the first run of version N+1 passed, and before
    ``persist_repair`` takes the row lock. No version N+1 persists, and the
    package stays paused at version N. A pause that comes while the persist
    holds the row lock waits for the commit, so the persist sees no pause
    in the middle of its checks.

    Mutations: drop ``FOR UPDATE OF a`` from ``_REPAIR_BASE_SQL``, or the
    pause check -> red."""
    w = world

    async def go() -> dict[str, Any]:
        out: dict[str, Any] = {}
        pid = await _tool(w.a)
        async with tenant_session(w.a) as db:
            await store.pause_package(db, ANA, pid)
        out["refused"] = await _persist(w.a, ANA, pid)
        out["paused_state"] = await _state(w.a, pid)
        # The lock: a pause in another session waits while the persist holds it.
        held = await _tool(w.a)
        locked = asyncio.Event()

        async def slow_gates() -> bool:
            locked.set()
            await asyncio.sleep(0.6)
            return True

        async def pause_later() -> float:
            await asyncio.wait_for(locked.wait(), 10)
            started = time.monotonic()
            async with tenant_session(w.a) as db:
                await store.pause_package(db, ANA, held)
            return time.monotonic() - started

        stored, waited = await asyncio.wait_for(asyncio.gather(
            _persist(w.a, ANA, held, gates=slow_gates), pause_later()), 20)
        out["stored"], out["waited"] = stored, waited
        out["held_state"] = await _state(w.a, held)
        return out

    out = _go(w, go)
    assert out["refused"] == f"refused:{store.TOOL_PAUSED}"
    state = out["paused_state"]
    assert state["paused"] is True and state["live"] == 1
    assert [v[0] for v in state["versions"]] == [1]
    assert getattr(out["stored"], "version", None) == 2, out["stored"]
    assert out["waited"] >= 0.3, "the pause waited on the row lock of the persist"
    held = out["held_state"]
    assert held["live"] == 2 and held["paused"] is True, "the pause landed after the commit"


@_DB_GATE
def test_a_repair_does_not_publish_the_draft(world: Any) -> None:
    """Done-when 15b (decision 7), as the NOBYPASSRLS role. The owner edits
    the draft after version 1, and then a repair writes version 2. Version 2
    holds the manifest of version 1, and ``apps.manifest`` still holds the
    edit. No version holds the edit.

    Mutation: call ``publish_version`` from ``persist_repair``, or take the
    manifest of ``apps`` -> red."""
    w = world
    edited_name = f"Edited {TAG}"

    async def go() -> dict[str, Any]:
        pid = await _tool(w.a)
        first = await _state(w.a, pid)
        async with tenant_session(w.a) as db:
            draft = copy.deepcopy(first["manifest"])
            draft = draft if isinstance(draft, dict) else json.loads(draft)
            draft["name"] = edited_name
            assert await store.update_manifest(db, ANA, pid, draft,
                                               author=store.NO_HISTORY) is not None
        stored = await _persist(w.a, ANA, pid)
        return {"first": first, "stored": stored, "after": await _state(w.a, pid)}

    out = _go(w, go)
    assert getattr(out["stored"], "version", None) == 2, out["stored"]
    after = out["after"]

    def doc(value: Any) -> dict[str, Any]:
        return value if isinstance(value, dict) else json.loads(value)

    (_v1, _f1, m1), (_v2, _f2, m2) = after["versions"]
    assert doc(m2) == doc(m1), "version 2 holds the manifest of version 1"
    assert doc(after["manifest"])["name"] == edited_name, "the draft keeps the edit"
    assert all(doc(m).get("name") != edited_name for _v, _f, m in after["versions"])


# ── SBX-12b1 D8: the repair of a tool that writes keeps its contract ────────


def _write_tool_files() -> tuple[dict[str, str], dict[str, str]]:
    """The five files of a tool that writes (``crm:write``), and the same
    files with a new ``main.py``."""
    from tests.unit.test_user_tool_build import _texts, _tool, package_files

    one = _texts(package_files(main_py=b"print('BROKEN')\n", lock=b"",
                               tool_json=_tool(write_scopes=["crm:write"])))
    return one, {**one, "main.py": "print('fixed')\n"}


def _persist_gates(ute: Any, monkeypatch: pytest.MonkeyPatch, *, writes_on: bool) -> None:
    """The switches and the reads of ``_repair_persist`` that are not the
    store: the mark, the 5xx count, the package check and the catalog."""
    from acb_auth import sandbox_capabilities
    from gateway.studio import catalog as studio_catalog

    async def not_marked(org: str, run_id: str) -> bool:
        return False

    async def no_faults(org: str, token: str) -> int:
        return 0

    async def package_ok(copy: Any) -> Any:
        return {}, None

    async def catalog(may_use: Any = None) -> Any:
        return CATALOG

    monkeypatch.setattr(sandbox_capabilities, "refusal_marked", not_marked)
    monkeypatch.setattr(ute, "_read_faults", no_faults)
    monkeypatch.setattr(ute, "_package_refusal", package_ok)
    monkeypatch.setattr(studio_catalog, "load_catalog", catalog)
    monkeypatch.setattr(ute, "build_tool_open", lambda org: True)
    monkeypatch.setattr(ute, "inline_on", lambda org: True)
    monkeypatch.setattr(ute, "_repairs_on", lambda: True)
    monkeypatch.setattr(ute, "_repair_writes_on", lambda: writes_on)


async def _write_repair_persist(w: Any, ute: Any, one: dict[str, str],
                                fixed: dict[str, str]) -> dict[str, Any]:
    """Store a tool that writes at version 1, read it as ``run_tool`` does,
    and run ``_repair_persist`` for a repair build that holds *fixed*."""
    from acb_auth.sandbox_capabilities import SANDBOX_READ_SCOPES

    pid = await _tool(w.a, files=one)
    copy1, v1, why1 = await ute._stored_tool(w.a, ANA, pid)
    assert why1 is None and v1 == 1 and copy1 is not None
    package = ute._check_files({n: t.encode() for n, t in fixed.items()},
                               SANDBOX_READ_SCOPES, frozenset(copy1.package.write_scopes))
    checked = ute.CheckedCopy(package=package, files=fixed, sha256=ute.files_sha256(fixed))
    build = SimpleNamespace(member=ANA, org=w.a, run_id=RUN, smoke_token="s", run_token="r",
                            checked=checked)
    failed = SimpleNamespace(row_id=str(uuid.uuid4()))
    stored, outcome = await ute._repair_persist(
        build, org=w.a, member=ANA, package_id=pid, version=1, copy=copy1, failed=failed)
    copy2, v2, why2 = await ute._stored_tool(w.a, ANA, pid)
    async with tenant_session(w.a) as db:
        live = await store.runnable_tool_files(db, ANA, pid)
    return {"copy1": copy1, "stored": stored, "outcome": outcome, "copy2": copy2, "v2": v2,
            "why2": why2, "live": live, "state": await _state(w.a, pid)}


@_DB_GATE
def test_a_write_repair_persists_the_same_contract(
        world: Any, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """SBX-12b1 D8, as the NOBYPASSRLS role. A repair of a tool that writes
    persists version 2 with the ``tool.json`` of version 1, byte for byte.
    ``live_version`` moves to 2. The read of ``run_tool`` (``_stored_tool``,
    which reads ``runnable_tool_files`` and checks the hash) gives version 2
    with the same write scopes and the same contract files as version 1.

    Mutation: store a ``tool.json`` that differs, drop the write scopes in
    ``_repair_persist``, or read the old version after the move -> red."""
    ute = _engine_fakes(monkeypatch, tmp_path)
    _persist_gates(ute, monkeypatch, writes_on=True)
    one, fixed = _write_tool_files()
    out = _go(world, lambda: _write_repair_persist(world, ute, one, fixed))
    assert out["outcome"] == "repaired" and out["stored"].version == 2, out["outcome"]
    state = out["state"]
    assert state["live"] == 2
    assert [(v[0], v[1]["tool.json"]) for v in state["versions"]] == [
        (1, one["tool.json"]), (2, one["tool.json"])]
    assert state["versions"][1][1] == fixed
    assert out["live"].version == 2 and out["live"].via == store.VIA_OWNER
    assert out["why2"] is None and out["v2"] == 2
    copy1, copy2 = out["copy1"], out["copy2"]
    assert copy1.package.write_scopes == copy2.package.write_scopes == ("crm:write",)
    assert copy1.package.read_scopes == copy2.package.read_scopes
    assert ute._same_contract(copy1.files, copy2.files)
    assert copy2.files["main.py"] == "print('fixed')\n"


@_DB_GATE
def test_a_write_repair_persist_follows_the_setting(
        world: Any, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """SBX-12b1 D6, the persist gate, as the NOBYPASSRLS role. With
    ``user_tool_repair_writes`` off at the persist, a repair of a tool that
    writes stores no version, and ``live_version`` stays 1.

    Mutation: drop the setting from ``gates`` of ``_repair_persist`` -> red."""
    ute = _engine_fakes(monkeypatch, tmp_path)
    _persist_gates(ute, monkeypatch, writes_on=False)
    one, fixed = _write_tool_files()
    out = _go(world, lambda: _write_repair_persist(world, ute, one, fixed))
    assert out["stored"] is None and out["outcome"] == "repair_persist_refused"
    assert out["state"]["live"] == 1 and [v[0] for v in out["state"]["versions"]] == [1]
    assert out["v2"] == 1


# ── SBX-12c: the repair of a tool of another member (level (b)) ────────────
#
# ANA owns the tool. An org install at the approved version 1 reaches BEN (the
# author of the repair), CAL (the third member) and each other member of org A.
# The share list holds org A, because the run read needs it (SBX-G7).

FILES_REPAIRED = {**FILES_ONE, "main.py": "print('repaired by ben')\n"}
FILES_REPAIRED_AGAIN = {**FILES_ONE, "main.py": "print('repaired twice')\n"}
FILES_OWNER_TWO = {**FILES_ONE, "main.py": "print('two of the owner')\n"}


@pytest.fixture
def shared(world: Any, monkeypatch: pytest.MonkeyPatch) -> Any:
    """``world`` with ``user_tool_share_orgs`` = org A and signup off."""
    monkeypatch.setattr(get_settings(), "user_tool_share_orgs", world.a)
    monkeypatch.setattr(get_settings(), "self_serve_signup_enabled", "")
    return world


def _admin(w: Any, sql: str, **params: Any) -> list[Any]:
    with w.p.admin_engine.connect() as c:
        return list(c.execute(text(sql), params).all())


def _doc(value: Any) -> Any:
    return json.loads(value) if isinstance(value, str | bytes) else value


def _snap(w: Any, pid: str) -> dict[str, Any]:
    """The package as the superuser reads it: the pointer, the versions, each
    install with its state, each contribution row and each audit row."""
    app = _admin(w, "SELECT live_version, status, manifest, paused_at IS NOT NULL FROM apps "
                    "WHERE id = CAST(:p AS uuid)", p=pid)[0]
    return {
        "live": app[0], "status": app[1], "manifest": _doc(app[2]), "paused": app[3],
        "versions": [(int(r[0]), r[1], r[2], _doc(r[3]), _doc(r[4]), r[5]) for r in _admin(
            w, "SELECT version, published_by, review_status, manifest, files, files_sha256 "
               "FROM app_versions WHERE app_id = CAST(:p AS uuid) ORDER BY version", p=pid)],
        "installs": [(r[0], r[1], r[2], r[3], r[4], r[5]) for r in _admin(
            w, "SELECT scope_kind, scope_subject, version, state, installed_by, "
               "CAST(id AS text) FROM package_install WHERE app_id = CAST(:p AS uuid) "
               "ORDER BY scope_kind, scope_subject", p=pid)],
        "claims": _admin(w, "SELECT count(*) FROM package_contribution c JOIN package_install i "
                            "ON i.id = c.install_id WHERE i.app_id = CAST(:p AS uuid)",
                         p=pid)[0][0],
        "audits": [(r[0], r[1], r[2], _doc(r[3])) for r in _admin(
            w, "SELECT user_email, app_version, kind, detail FROM app_audit "
               "WHERE app_id = CAST(:p AS uuid) ORDER BY id", p=pid)],
    }


async def _org_tool(org: str, *, approved: bool = True) -> str:
    """A tool of ANA at version 1 with an org install of version 1. With
    *approved*, another holder (ABE) approved version 1 first."""
    pid = await _tool(org)
    if approved:
        await approve_live(org, ANA, pid, ABE)
    async with tenant_session(org) as db:
        await host.install(db, app_id=pid, version=1, scope_subject="org", scope_kind="org",
                           installed_by=ANA, ends_at=None, contributions=[])
    return pid


async def _read(org: str, member: str, pid: str) -> Any:
    async with tenant_session(org) as db:
        return await store.runnable_tool_files(db, member, pid)


def _ran(got: Any) -> tuple[Any, ...]:
    return (None,) if got is None else (got.version, got.files, got.files_sha256, got.refusal,
                                        got.via)


async def _mpersist(org: str, member: str, pid: str, *, base_version: int = 1,
                    base_files: dict[str, str] = FILES_ONE, base_sha256: str | None = None,
                    via: str = store.VIA_INSTALL, files: dict[str, str] = FILES_REPAIRED,
                    gates: Any = None) -> Any:
    """``persist_member_repair`` in its own tenant session. A refusal of the
    store comes back as ``refused:<code>``."""
    try:
        async with tenant_session(org) as db:
            return await store.persist_member_repair(
                db, member, pid, base_version=base_version,
                base_sha256=_sha(base_files) if base_sha256 is None else base_sha256,
                base_via=via, files=files, catalog=CATALOG,
                gates=(lambda: True) if gates is None else gates, repair_of=str(uuid.uuid4()))
    except store.ToolPersistRefused as exc:
        return f"refused:{exc}"
    except store.PackageStoreError as exc:
        return f"error:{exc}"


@_DB_GATE
def test_a_member_repair_moves_no_pin_of_another_member(shared: Any) -> None:
    """SBX-12c D2, as the NOBYPASSRLS role. BEN runs version 1 by the org
    install and repairs it. Version 2 holds ``published_by`` = BEN and
    ``review_status`` = ``auto``, the manifest of version 1 and the repaired
    files. The ``apps`` row keeps ``live_version``, ``manifest`` and
    ``status``. Each other install keeps its version, its state and its id:
    the org install, a paused private install of the owner and the private
    install of CAL. The only new row of ``package_install`` is the pin of BEN.

    Mutations: call ``_PUBLISH_POINT_SQL`` from ``persist_member_repair``, take
    the manifest of ``apps``, write ``published_by`` = the owner, or move
    each install of the package to version 2 -> red."""
    w = shared
    a = w.a

    async def go() -> dict[str, Any]:
        pid = await _org_tool(a)
        async with tenant_session(a) as db:
            own = await host.install(db, app_id=pid, version=1, scope_subject=ANA,
                                     scope_kind="private", installed_by=ANA, ends_at=None,
                                     contributions=[])
        async with tenant_session(a) as db:
            assert await host.pause_install(db, install_id=own.id)
        async with tenant_session(a) as db:
            await host.install(db, app_id=pid, version=1, scope_subject=CAL,
                               scope_kind="private", installed_by=CAL, ends_at=None,
                               contributions=[])
        before = _snap(w, pid)
        stored = await _mpersist(a, BEN, pid)
        return {"pid": pid, "before": before, "stored": stored, "after": _snap(w, pid),
                "ben": await _read(a, BEN, pid), "cal": await _read(a, CAL, pid)}

    out = _go(w, go)
    before, after, stored = out["before"], out["after"], out["stored"]
    assert getattr(stored, "version", None) == 2, stored
    assert (after["live"], after["status"], after["manifest"], after["paused"]) == (
        before["live"], before["status"], before["manifest"], before["paused"])
    assert after["live"] == 1 and after["versions"][:1] == before["versions"]
    (v2,) = after["versions"][1:]
    assert (v2[0], v2[1], v2[2]) == (2, BEN, "auto")
    assert v2[3] == before["versions"][0][3], "version 2 holds the manifest of version 1"
    assert v2[4] == FILES_REPAIRED and v2[5] == _sha(FILES_REPAIRED)
    new = [r for r in after["installs"] if r not in before["installs"]]
    assert [r[:5] for r in new] == [("private", BEN, 2, "active", BEN)], new
    assert [r for r in after["installs"] if r in before["installs"]] == before["installs"], \
        "each other install keeps its version, its state and its id"
    assert sorted(r[3] for r in before["installs"]) == ["active", "active", "paused"]
    assert out["ben"].version == 2 and out["ben"].via == store.VIA_PIN
    assert _ran(out["cal"]) == (1, FILES_ONE, _sha(FILES_ONE), None, store.VIA_INSTALL)
    new_audits = after["audits"][len(before["audits"]):]
    assert [(row[0], row[1], row[2]) for row in new_audits] == [(BEN, 2, "publish")], new_audits


@_DB_GATE
def test_the_member_repair_pins_the_author_only(shared: Any) -> None:
    """SBX-12c D3, as the NOBYPASSRLS role. The pin is ONE private install of
    BEN: ``installed_by`` = BEN, version 2, state ``active``, no end date, and
    no contribution row. A second repair of the pinned version (the base is
    version 2 by ``VIA_PIN``) moves the same row to version 3, and no second
    row exists. The version rows of both repairs belong to BEN. The owner and
    CAL run version 1, each in their own way.

    Mutations: insert a second install on a repair of a pin, make the pin
    with scope ``org``, or write a contribution row -> red."""
    w = shared
    a = w.a

    async def go() -> dict[str, Any]:
        pid = await _org_tool(a)
        first = await _mpersist(a, BEN, pid)
        one = _snap(w, pid)
        second = await _mpersist(a, BEN, pid, base_version=2, base_files=FILES_REPAIRED,
                                 via=store.VIA_PIN, files=FILES_REPAIRED_AGAIN)
        return {"pid": pid, "first": first, "one": one, "second": second, "two": _snap(w, pid),
                "owner": await _read(a, ANA, pid), "cal": await _read(a, CAL, pid),
                "ben": await _read(a, BEN, pid)}

    out = _go(w, go)
    assert getattr(out["first"], "version", None) == 2 and out["second"].version == 3
    pins = [r for r in out["one"]["installs"] if r[0] == "private"]
    assert [(r[1], r[2], r[3], r[4]) for r in pins] == [(BEN, 2, "active", BEN)]
    ends = _admin(w, "SELECT ends_at, scope_kind FROM package_install "
                     "WHERE app_id = CAST(:p AS uuid) AND scope_subject = :m",
                  p=out["pid"], m=BEN)
    assert [(r[0], r[1]) for r in ends] == [(None, "private")]
    assert out["one"]["claims"] == 0 and out["two"]["claims"] == 0
    pins2 = [r for r in out["two"]["installs"] if r[0] == "private"]
    assert [(r[1], r[2], r[3], r[4]) for r in pins2] == [(BEN, 3, "active", BEN)]
    assert pins2[0][5] == pins[0][5], "the same row moved"
    assert len(out["two"]["installs"]) == 2, "the org install and the pin"
    assert [(v[0], v[1]) for v in out["two"]["versions"]] == [(1, ANA), (2, BEN), (3, BEN)]
    assert out["two"]["live"] == 1
    assert out["ben"].version == 3 and out["ben"].files == FILES_REPAIRED_AGAIN
    assert _ran(out["owner"]) == (1, FILES_ONE, _sha(FILES_ONE), None, store.VIA_OWNER)
    assert _ran(out["cal"]) == (1, FILES_ONE, _sha(FILES_ONE), None, store.VIA_INSTALL)


@_DB_GATE
def test_persist_member_repair_refusals(shared: Any) -> None:
    """SBX-12c D5, as the NOBYPASSRLS role. ``persist_member_repair`` refuses
    each case of step 6, a package of org B, an unknown package and an owner
    caller (``owner_path``). Each refusal writes no version, no install and no
    audit row: the superuser reads the same package before and after. The
    control at the end writes version 2.

    A pin that is paused, archived or ended gives ``pin_not_active``. A bad
    member gives ``bad_member``. Version N or the new files with a write scope
    give ``not_owner_writes`` (the store check of q4a).

    Mutations: drop the owner check, the hash check, the ``via`` check, the
    pin check, the write check, the read of ``runnable_tool_files`` or the
    ``gates`` call -> red. The pause check and the archive check of the locked row are a second
    layer: ``runnable_tool_files`` gives the same refusal, so dropping them
    alone stays green."""
    w = shared
    a = w.a

    async def go() -> dict[str, Any]:
        out: dict[str, Any] = {}
        pid = await _org_tool(a)
        before = _snap(w, pid)
        out["unknown"] = await _mpersist(a, BEN, str(uuid.uuid4()))
        out["org_b"] = await _mpersist(w.b, BEN, pid)
        out["owner"] = await _mpersist(a, ANA, pid)
        out["hash"] = await _mpersist(a, BEN, pid, base_sha256="0" * 64)
        out["via_pin"] = await _mpersist(a, BEN, pid, via=store.VIA_PIN)
        out["via_owner"] = await _mpersist(a, BEN, pid, via=store.VIA_OWNER)
        out["gates_false"] = await _mpersist(a, BEN, pid, gates=lambda: False)
        out["gates_truthy"] = await _mpersist(a, BEN, pid, gates=lambda: 1)
        out["base_two"] = await _mpersist(a, BEN, pid, base_version=2)
        out["no_files"] = await _mpersist(a, BEN, pid, files=None)  # type: ignore[arg-type]
        get_settings().user_tool_share_orgs = ""
        out["share_off"] = await _mpersist(a, BEN, pid)
        get_settings().user_tool_share_orgs = a
        async with tenant_session(a) as db:
            await store.pause_package(db, ANA, pid)
        out["paused"] = await _mpersist(a, BEN, pid)
        async with tenant_session(a) as db:
            await store.resume_package(db, ANA, pid)
        _admin_write(w, "UPDATE apps SET status = 'archived' WHERE id = CAST(:p AS uuid)", pid)
        out["archived"] = await _mpersist(a, BEN, pid)
        _admin_write(w, "UPDATE apps SET status = 'live' WHERE id = CAST(:p AS uuid)", pid)
        out["after"], out["before"] = _snap(w, pid), before

        moved = await _org_tool(a)
        async with tenant_session(a) as db:
            await store.publish_version(db, ANA, moved, "", catalog=CATALOG,
                                        files=FILES_OWNER_TWO)
        moved_before = _snap(w, moved)
        out["moved"] = await _mpersist(a, BEN, moved, base_version=2, base_files=FILES_OWNER_TWO)
        out["moved_ok"] = _snap(w, moved) == moved_before

        raw = await _org_tool(a, approved=False)
        raw_before = _snap(w, raw)
        out["not_approved"] = await _mpersist(a, BEN, raw)
        out["raw_ok"] = _snap(w, raw) == raw_before

        pinned = await _org_tool(a)
        assert getattr(await _mpersist(a, BEN, pinned), "version", None) == 2
        pin_id = _snap(w, pinned)["installs"][1][5]
        async with tenant_session(a) as db:
            assert await host.pause_install(db, install_id=pin_id)
        pinned_before = _snap(w, pinned)
        out["pin_paused"] = await _mpersist(a, BEN, pinned)
        out["pinned_ok"] = _snap(w, pinned) == pinned_before
        out["pin_read"] = await _read(a, BEN, pinned)

        out["bad_member"] = await _mpersist(a, "not-an-address", pid)
        out["bad_member_long"] = await _mpersist(a, "x" * 400 + "@sbx12a.test", pid)

        for name, sql in (
                ("pin_archived", "UPDATE package_install SET state = 'archived', "
                                 "archived_at = now() WHERE app_id = CAST(:p AS uuid) "
                                 "AND scope_subject = :m"),
                ("pin_ended", "UPDATE package_install SET ends_at = now() - interval '1 hour' "
                              "WHERE app_id = CAST(:p AS uuid) AND scope_subject = :m")):
            dormant = await _org_tool(a)
            assert getattr(await _mpersist(a, BEN, dormant), "version", None) == 2
            with w.p.admin_engine.begin() as c:
                c.execute(text(sql), {"p": dormant, "m": BEN})
            dormant_before = _snap(w, dormant)
            out[name] = await _mpersist(a, BEN, dormant)
            out[name + "_ok"] = _snap(w, dormant) == dormant_before

        one_w, fixed_w = _write_tool_files()
        writer = await _tool(a, files=one_w)
        await approve_live(a, ANA, writer, ABE)
        async with tenant_session(a) as db:
            await host.install(db, app_id=writer, version=1, scope_subject="org",
                               scope_kind="org", installed_by=ANA, ends_at=None,
                               contributions=[])
        writer_before = _snap(w, writer)
        out["writes_n"] = await _mpersist(a, BEN, writer, base_files=one_w, files=fixed_w)
        out["writes_new"] = await _mpersist(a, BEN, pid, files={
            **FILES_REPAIRED, "tool.json": json.dumps({
                "name": "count", "scopes": ["crm.read"], "write_scopes": ["crm:write"]})})
        out["writes_ok"] = _snap(w, writer) == writer_before

        out["control"] = await _mpersist(a, BEN, pid)
        out["control_after"] = _snap(w, pid)
        return out

    out = _go(w, go)
    for case, code in (("unknown", "not_found"), ("org_b", "not_found"),
                       ("owner", "owner_path"), ("hash", "files_hash_mismatch"),
                       ("via_pin", "via_changed"), ("gates_false", "gates_off"),
                       ("gates_truthy", "gates_off"), ("base_two", "not_found"),
                       ("share_off", "not_found"), ("paused", store.TOOL_PAUSED),
                       ("archived", store.TOOL_ARCHIVED), ("moved", "version_moved"),
                       ("not_approved", store.TOOL_NOT_APPROVED),
                       ("pin_paused", "pin_not_active"), ("bad_member", "bad_member"),
                       ("bad_member_long", "bad_member"), ("pin_archived", "pin_not_active"),
                       ("pin_ended", "pin_not_active"), ("writes_n", "not_owner_writes"),
                       ("writes_new", "not_owner_writes")):
        assert out[case] == f"refused:{code}", (case, out[case])
    assert out["via_owner"].startswith("error:"), out["via_owner"]
    assert out["no_files"].startswith("error:"), out["no_files"]
    # The test itself paused and resumed the package, and each wrote its own
    # audit row. No refusal wrote one.
    after, before = dict(out["after"]), dict(out["before"])
    extra = after.pop("audits")[len(before["audits"]):]
    assert after == {k: v for k, v in before.items() if k != "audits"}, \
        "no refusal wrote a version or an install"
    assert [row[3]["op"] for row in extra] == [store.PAUSE_OP, store.RESUME_OP], \
        "no refusal wrote an audit row"
    assert out["moved_ok"] and out["raw_ok"] and out["pinned_ok"]
    assert out["pin_archived_ok"] and out["pin_ended_ok"] and out["writes_ok"]
    assert out["pin_read"].via == store.VIA_INSTALL, "a paused pin does not run"
    assert getattr(out["control"], "version", None) == 2
    assert [v[0] for v in out["control_after"]["versions"]] == [1, 2]


@_DB_GATE
def test_a_member_repairs_again_after_a_newer_install_retired_the_pin(shared: Any) -> None:
    """SBX-12c P2-1 (q1a), as the NOBYPASSRLS role. BEN repairs version 1 and
    runs his pin, version 2. The owner publishes version 3, another holder
    approves it, and the org install moves to it. The approved install is at
    or above the pin, so the pin is retired: BEN runs version 3 by the
    install. Version 3 fails for BEN, and his repair must work: it writes
    version 4, and it MOVES the same pin row to version 4. The org install
    and ``live_version`` stay at version 3, and the other install rows stay.
    Then BEN runs version 4 by his pin, and CAL still runs version 3.

    Mutations: refuse a pin row that the read does not run
    (``pin_not_active``) with no test of the pin state, or insert a second
    pin row -> red."""
    w = shared
    a = w.a

    async def go() -> dict[str, Any]:
        pid = await _org_tool(a)
        assert getattr(await _mpersist(a, BEN, pid), "version", None) == 2
        pin_id = next(r[5] for r in _snap(w, pid)["installs"] if r[0] == "private")
        async with tenant_session(a) as db:
            await store.publish_version(db, ANA, pid, "", catalog=CATALOG,
                                        files=FILES_OWNER_TWO)
        await approve_live(a, ANA, pid, ABE)
        async with tenant_session(a) as db:
            assert await host.set_version(db, app_id=pid, version=3, scope_subject="org",
                                          scope_kind="org", contributions=[]) is not None
        out: dict[str, Any] = {"pid": pid, "pin_id": pin_id, "retired": await _read(a, BEN, pid)}
        before = _snap(w, pid)
        out["stored"] = await _mpersist(a, BEN, pid, base_version=3, base_files=FILES_OWNER_TWO,
                                        via=store.VIA_INSTALL, files=FILES_REPAIRED_AGAIN)
        out.update(before=before, after=_snap(w, pid), ben=await _read(a, BEN, pid),
                   cal=await _read(a, CAL, pid), owner=await _read(a, ANA, pid))
        return out

    out = _go(w, go)
    assert _ran(out["retired"]) == (3, FILES_OWNER_TWO, _sha(FILES_OWNER_TWO), None,
                                    store.VIA_INSTALL)
    assert getattr(out["stored"], "version", None) == 4, out["stored"]
    before, after = out["before"], out["after"]
    assert after["live"] == 3 and after["status"] == before["status"]
    pins = [r for r in after["installs"] if r[0] == "private"]
    assert [(r[1], r[2], r[3], r[4], r[5]) for r in pins] == [
        (BEN, 4, "active", BEN, out["pin_id"])], "the same pin row moved to version 4"
    assert [r for r in after["installs"] if r[0] != "private"] == [
        r for r in before["installs"] if r[0] != "private"], "the org install stays at version 3"
    assert [(v[0], v[1], v[2]) for v in after["versions"]][-1] == (4, BEN, "auto")
    new_audits = after["audits"][len(before["audits"]):]
    assert [(row[0], row[1], row[2]) for row in new_audits] == [(BEN, 4, "publish")]
    assert _ran(out["ben"]) == (4, FILES_REPAIRED_AGAIN, _sha(FILES_REPAIRED_AGAIN), None,
                                store.VIA_PIN)
    assert _ran(out["cal"]) == (3, FILES_OWNER_TWO, _sha(FILES_OWNER_TWO), None,
                                store.VIA_INSTALL)
    assert out["owner"].version == 3 and out["owner"].via == store.VIA_OWNER


async def _pin_row(org: str, member: str, pid: str) -> bool:
    async with tenant_session(org) as db:
        return await store.member_pin_row_exists(db, member, pid)


@_DB_GATE
def test_the_pin_row_read_is_proven_on_a_database(shared: Any) -> None:
    """SBX-12c P2-1 (the read that the gate of the build uses), as the
    NOBYPASSRLS role. ``member_pin_row_exists`` is False for a member with no
    private install, and True for an active, a paused and an archived pin of
    the member. The pin of ANOTHER member in the same org does not count, and
    a pin in org B is never seen from org A, or the other way round. The
    ``pin_version`` of the read is set only for the ACTIVE pin, so a paused or
    archived pin reads as ``pin_version`` None with a pin row: the gate then
    refuses it before the card.

    Mutation: drop the member filter from ``_MEMBER_PIN_ROW_SQL`` -> red. The
    scope filter and the explicit org filter are second layers: an address
    subject is always private, and RLS binds the org, so dropping either one
    alone stays green."""
    w = shared
    a = w.a

    async def go() -> dict[str, Any]:
        out: dict[str, Any] = {}
        pid = await _org_tool(a)
        out["none"] = await _pin_row(a, BEN, pid)
        assert getattr(await _mpersist(a, BEN, pid), "version", None) == 2
        out["active"] = await _pin_row(a, BEN, pid)
        out["active_read"] = await _read(a, BEN, pid)
        out["other_member"] = await _pin_row(a, CAL, pid)
        out["owner"] = await _pin_row(a, ANA, pid)
        out["unknown_package"] = await _pin_row(a, BEN, str(uuid.uuid4()))
        pin_id = next(r[5] for r in _snap(w, pid)["installs"] if r[0] == "private")
        async with tenant_session(a) as db:
            assert await host.pause_install(db, install_id=pin_id)
        out["paused"] = await _pin_row(a, BEN, pid)
        out["paused_read"] = await _read(a, BEN, pid)
        async with tenant_session(a) as db:
            assert await host.resume_install(db, install_id=pin_id)
        with w.p.admin_engine.begin() as c:
            c.execute(text("UPDATE package_install SET state = 'archived', archived_at = now() "
                           "WHERE id = CAST(:i AS uuid)"), {"i": pin_id})
        out["archived"] = await _pin_row(a, BEN, pid)
        out["archived_read"] = await _read(a, BEN, pid)
        other = await _tool(w.b)
        async with tenant_session(w.b) as db:
            await host.install(db, app_id=other, version=1, scope_subject=BEN,
                               scope_kind="private", installed_by=BEN, ends_at=None,
                               contributions=[])
        out["b_in_b"] = await _pin_row(w.b, BEN, other)
        out["b_from_a"] = await _pin_row(a, BEN, other)
        out["a_from_b"] = await _pin_row(w.b, BEN, pid)
        return out

    out = _go(w, go)
    assert out["none"] is False and out["active"] is True
    assert out["active_read"].pin_version == 2 and out["active_read"].via == store.VIA_PIN
    assert out["other_member"] is False and out["owner"] is False
    assert out["unknown_package"] is False
    assert out["paused"] is True and out["paused_read"].pin_version is None
    assert out["archived"] is True and out["archived_read"].pin_version is None
    assert out["b_in_b"] is True
    assert out["b_from_a"] is False and out["a_from_b"] is False


def _admin_write(w: Any, sql: str, pid: str) -> None:
    with w.p.admin_engine.begin() as c:
        c.execute(text(sql), {"p": pid})


@_DB_GATE
def test_a_revoke_during_the_repair_stops_the_persist(shared: Any) -> None:
    """SBX-12c D6, as the NOBYPASSRLS role. Case 1: an uninstall of the install
    that reached BEN commits before the persist. The persist refuses
    (``not_found``) and writes nothing. Case 2: an uninstall that starts while
    the persist holds its locks waits for them, and lands after the commit.
    Case 3: the owner publishes (the ``apps`` row, then the org lock of the
    install store, as the publish route does) while the persist waits for the
    row. Both finish, with no deadlock. The persist takes the row first and
    the org lock second, in the order of a publish.

    Mutations: take the org lock before the ``apps`` row (call
    ``install_at_scope`` before ``_MEMBER_REPAIR_BASE_SQL``), or read the
    version before the org lock -> red."""
    w = shared
    a = w.a

    async def go() -> dict[str, Any]:
        out: dict[str, Any] = {}
        pid = await _org_tool(a)
        org_install = _snap(w, pid)["installs"][0][5]
        async with tenant_session(a) as db:
            assert await host.remove_install(db, install_id=org_install)
        before = _snap(w, pid)
        out["revoked"] = await _mpersist(a, BEN, pid)
        out["revoked_same"] = _snap(w, pid) == before

        held = await _org_tool(a)
        held_install = _snap(w, held)["installs"][0][5]
        locked = asyncio.Event()

        async def slow_gates() -> bool:
            locked.set()
            await asyncio.sleep(0.6)
            return True

        async def revoke_later() -> float:
            await asyncio.wait_for(locked.wait(), 10)
            started = time.monotonic()
            async with tenant_session(a) as db:
                await host.remove_install(db, install_id=held_install)
            return time.monotonic() - started

        stored, waited = await asyncio.wait_for(asyncio.gather(
            _mpersist(a, BEN, held, gates=slow_gates), revoke_later()), 30)
        out["held"], out["waited"], out["held_snap"] = stored, waited, _snap(w, held)

        race = await _org_tool(a)
        async with tenant_session(a) as db:
            await host.install(db, app_id=race, version=1, scope_subject=ANA,
                               scope_kind="private", installed_by=ANA, ends_at=None,
                               contributions=[])
        row_locked = asyncio.Event()

        async def owner_publish() -> tuple[int, bool]:
            async with tenant_session(a) as db:
                pub = await store.publish_version(db, ANA, race, "v2", catalog=CATALOG,
                                                  files=FILES_OWNER_TWO)
                assert pub is not None
                row_locked.set()
                await asyncio.sleep(0.5)
                moved = await host.set_version(
                    db, app_id=race, version=pub.version, scope_subject=ANA,
                    scope_kind="private", contributions=[])
            return pub.version, moved is not None

        async def persist_after_row_lock() -> Any:
            await asyncio.wait_for(row_locked.wait(), 10)
            return await _mpersist(a, BEN, race)

        out["race"] = await asyncio.wait_for(asyncio.gather(
            owner_publish(), persist_after_row_lock()), 30)
        out["race_snap"] = _snap(w, race)
        return out

    out = _go(w, go)
    assert out["revoked"] == "refused:not_found" and out["revoked_same"]
    assert getattr(out["held"], "version", None) == 2, out["held"]
    assert out["waited"] >= 0.3, "the uninstall waited on the locks of the persist"
    kinds = [(r[0], r[1]) for r in out["held_snap"]["installs"]]
    assert kinds == [("private", BEN)], "the org install went after the commit"
    (published, moved), persisted = out["race"]
    assert (published, moved) == (2, True)
    assert getattr(persisted, "version", None) == 3, persisted
    snap = out["race_snap"]
    assert snap["live"] == 2, "the live version is the publish of the owner"
    assert [(v[0], v[1]) for v in snap["versions"]] == [(1, ANA), (2, ANA), (3, BEN)]
    assert (("private", BEN, 3, "active") in [r[:4] for r in snap["installs"]])


@_DB_GATE
def test_one_claim_for_a_member_repair(shared: Any) -> None:
    """SBX-12c D11, as the NOBYPASSRLS role. BEN runs a tool of ANA and the run
    fails. Two repairs of that failed run race for the claim (``claim_repair``,
    as ``_repair_build`` does before the build). One claim gets the row, and
    only that flow persists. The lost claim writes no version and no pin. The
    package holds one version of BEN, one pin and one audit row. A second
    failed run of the same tool in the same agent run gets no claim.

    Mutations: drop ``r.signal IS NULL`` and the ``NOT EXISTS`` from
    ``_CLAIM_SQL`` (each one alone is covered by the other), or persist
    before the claim -> red."""
    w = shared
    a = w.a

    async def go() -> dict[str, Any]:
        pid = await _org_tool(a)
        failed = await _failed_run(a, BEN, w.chat_ben, pid)
        flows: list[str] = []

        async def flow(name: str) -> Any:
            if not await _claim(a, BEN, failed, pid):
                return None
            flows.append(name)
            return await _mpersist(a, BEN, pid)

        pair = await asyncio.wait_for(asyncio.gather(flow("one"), flow("two")), 30)
        second = await _failed_run(a, BEN, w.chat_ben, pid)
        again = await _claim(a, BEN, second, pid)
        async with tenant_session(a) as db:
            claimed = await runs_store.repair_claimed(db, run_id=RUN, app_id=pid)
        return {"pair": pair, "flows": flows, "again": again, "claimed": claimed,
                "snap": _snap(w, pid)}

    out = _go(w, go)
    won = [p for p in out["pair"] if p is not None]
    assert len(won) == 1 and len(out["flows"]) == 1, out
    assert getattr(won[0], "version", None) == 2
    assert out["again"] is False and out["claimed"] is True
    snap = out["snap"]
    assert [(v[0], v[1]) for v in snap["versions"]] == [(1, ANA), (2, BEN)]
    assert [r[:4] for r in snap["installs"] if r[0] == "private"] == [
        ("private", BEN, 2, "active")]
    assert [row[2] for row in snap["audits"]].count("publish") == 2, "version 1 and the repair"


# ── SBX-12d: a member removes the repair pin (D1 to D5) ────────────────────


async def _remove(org: str, member: str, pid: str) -> Any:
    """``remove_member_pin`` in its own tenant session. A refusal of the store
    comes back as ``refused:<code>``."""
    try:
        async with tenant_session(org) as db:
            return await store.remove_member_pin(db, member, pid)
    except store.ToolPersistRefused as exc:
        return f"refused:{exc}"


def _pins(snap: dict[str, Any]) -> list[tuple[Any, ...]]:
    """The private installs of a snapshot: the member, the version, the state."""
    return [(r[1], r[2], r[3]) for r in snap["installs"] if r[0] == "private"]


def _grant_rows(w: Any, pid: str) -> list[Any]:
    return _admin(w, "SELECT subject, granted_by FROM app_grants "
                     "WHERE app_id = CAST(:p AS uuid) ORDER BY subject", p=pid)


@_DB_GATE
def test_a_member_removes_the_pin_and_runs_the_install_version(shared: Any) -> None:
    """SBX-12d D1 (``agent_sandbox.md`` §12.12), as the NOBYPASSRLS role. BEN
    repairs version 1 and runs his pin, version 2. BEN removes the pin. The
    pin row is gone, the answer is the pin version (2), and BEN runs version 1
    by ``VIA_INSTALL`` with ``pin_version`` None. Version 2 stays in
    ``app_versions`` with the same ``review_status``, and the org install and
    ``live_version`` stay.

    Mutations: skip ``remove_install``, or delete the version row -> red."""
    w = shared
    a = w.a

    async def go() -> dict[str, Any]:
        pid = await _org_tool(a)
        assert getattr(await _mpersist(a, BEN, pid), "version", None) == 2
        out: dict[str, Any] = {"pid": pid, "pinned": await _read(a, BEN, pid),
                               "before": _snap(w, pid)}
        out["removed"] = await _remove(a, BEN, pid)
        out.update(after=_snap(w, pid), ben=await _read(a, BEN, pid))
        out["again"] = await _remove(a, BEN, pid)
        return out

    out = _go(w, go)
    assert out["pinned"].version == 2 and out["pinned"].via == store.VIA_PIN
    assert out["pinned"].pin_version == 2
    assert out["removed"] == 2
    before, after = out["before"], out["after"]
    assert _pins(before) == [(BEN, 2, "active")] and _pins(after) == []
    assert [r for r in after["installs"] if r[0] == "org"] == [
        r for r in before["installs"] if r[0] == "org"]
    assert after["versions"] == before["versions"], "version 2 stays, with its review status"
    assert after["versions"][1][:3] == (2, BEN, "auto")
    assert after["live"] == before["live"] == 1
    assert _ran(out["ben"]) == (1, FILES_ONE, _sha(FILES_ONE), None, store.VIA_INSTALL)
    assert out["ben"].pin_version is None
    assert out["again"] == "refused:not_found"


@_DB_GATE
def test_a_member_cannot_remove_the_pin_of_another_member(shared: Any) -> None:
    """SBX-12d D2, as the NOBYPASSRLS role. BEN and CAL each hold a pin. The
    org install, a group install and the private install of the owner ANA
    with a share row stay. BEN removes his pin, and only that row goes. ANA
    calls the removal and gets ``owner_path``: her private install has the
    shape of a pin, and the removal would delete its share rows. Nothing
    changes for her call: no install, no share row and no audit row.

    Mutations: drop the owner check (the share row goes), or take the pin of
    another member (a filter on the scope subject) -> red."""
    w = shared
    a = w.a

    async def go() -> dict[str, Any]:
        pid = await _org_tool(a)
        async with tenant_session(a) as db:
            await host.install(db, app_id=pid, version=1, scope_subject=f"group:ops-{TAG}",
                               scope_kind="group", installed_by=ANA, ends_at=None,
                               contributions=[])
        async with tenant_session(a) as db:
            await host.install(db, app_id=pid, version=1, scope_subject=ANA,
                               scope_kind="private", installed_by=ANA, ends_at=None,
                               contributions=[])
        with w.p.admin_engine.begin() as c:
            c.execute(text(
                "INSERT INTO app_grants (app_id, subject, role, granted_by, organization_id) "
                "VALUES (CAST(:p AS uuid), :s, 'use', :b, CAST(:o AS uuid))"),
                {"p": pid, "s": CAL, "b": ANA, "o": a})
        assert getattr(await _mpersist(a, BEN, pid), "version", None) == 2
        assert getattr(await _mpersist(a, CAL, pid), "version", None) == 3
        out: dict[str, Any] = {"pid": pid, "before": _snap(w, pid),
                               "grants_before": _grant_rows(w, pid)}
        out["owner"] = await _remove(a, ANA, pid)
        out["owner_same"] = (_snap(w, pid), _grant_rows(w, pid)) == (
            out["before"], out["grants_before"])
        out["removed"] = await _remove(a, BEN, pid)
        out.update(after=_snap(w, pid), grants_after=_grant_rows(w, pid),
                   cal=await _read(a, CAL, pid))
        return out

    out = _go(w, go)
    assert out["owner"] == "refused:owner_path" and out["owner_same"]
    assert out["removed"] == 2
    before, after = out["before"], out["after"]
    assert sorted(_pins(before)) == sorted([(ANA, 1, "active"), (BEN, 2, "active"),
                                            (CAL, 3, "active")])
    assert sorted(_pins(after)) == sorted([(ANA, 1, "active"), (CAL, 3, "active")])
    gone = [r for r in before["installs"] if r not in after["installs"]]
    assert [(r[0], r[1]) for r in gone] == [("private", BEN)], gone
    assert [r for r in after["installs"] if r in before["installs"]] == after["installs"]
    assert [r[0] for r in after["installs"]].count("group") == 1
    assert out["grants_before"] == out["grants_after"] and len(out["grants_after"]) == 1
    new_audits = after["audits"][len(before["audits"]):]
    assert [(row[0], row[1], row[2]) for row in new_audits] == [(BEN, 2, "action")]
    assert out["cal"].via == store.VIA_PIN and out["cal"].version == 3


@_DB_GATE
def test_the_pin_removal_refusals(shared: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    """SBX-12d D3, as the NOBYPASSRLS role. A session of org B gets
    ``not_found`` for a package of org A, and the pin of BEN stays. A member
    with no pin gets ``not_found`` and no audit row. An unknown package gets
    ``not_found``. A private install that its subject did not make (the second
    layer under the CHECK of migration 324) is refused and stays.

    Mutations: drop the ``installed_by`` check, or write the audit row before
    the refusals -> red. The ``organization_id`` filter of ``_MEMBER_PIN_LOCK_SQL``
    is a second layer under RLS (FORCE), so dropping it stays green here. The
    static test ``test_the_pin_lock_statement_binds_the_org_and_filters_no_status``
    of ``test_studio_packages_store.py`` is its fence."""
    w = shared
    a = w.a

    async def go() -> dict[str, Any]:
        pid = await _org_tool(a)
        assert getattr(await _mpersist(a, BEN, pid), "version", None) == 2
        before = _snap(w, pid)
        out: dict[str, Any] = {"before": before}
        out["org_b"] = await _remove(w.b, BEN, pid)
        out["none"] = await _remove(a, CAL, pid)
        out["unknown"] = await _remove(a, BEN, str(uuid.uuid4()))
        out["same"] = _snap(w, pid) == before

        real = host.install_at_scope

        async def forged(db: Any, **kw: Any) -> Any:
            got = await real(db, **kw)
            assert got is not None
            return host.Install(
                id=got.id, app_id=got.app_id, version=got.version, scope_kind=got.scope_kind,
                scope_subject=got.scope_subject, installed_by=CAL, ends_at=None,
                contributions=())

        monkeypatch.setattr(host, "install_at_scope", forged)
        out["second_layer"] = await _remove(a, BEN, pid)
        monkeypatch.setattr(host, "install_at_scope", real)
        out["after"] = _snap(w, pid)
        return out

    out = _go(w, go)
    assert out["org_b"] == "refused:not_found"
    assert out["none"] == "refused:not_found"
    assert out["unknown"] == "refused:not_found"
    assert out["same"], "a refusal writes nothing, and no audit row"
    assert out["second_layer"] == "refused:not_found"
    assert out["after"] == out["before"] and _pins(out["after"]) == [(BEN, 2, "active")]


@_DB_GATE
def test_a_member_repairs_again_after_the_pin_is_removed(shared: Any) -> None:
    """SBX-12d D4, as the NOBYPASSRLS role. Case 1: a newer approved install
    retired the pin of BEN. He removes it (version 2), runs version 3 by the
    install, and a repair of version 3 makes a new pin at version 4. Case 2: a
    pin that is paused (the state of ``pause_install``) goes too, and a
    repair of version 1 makes a new pin at version 3. ``persist_member_repair``
    is the same code as before.

    Mutation: filter the removal on ``state = 'active'`` -> red."""
    w = shared
    a = w.a

    async def go() -> dict[str, Any]:
        out: dict[str, Any] = {}
        pid = await _org_tool(a)
        assert getattr(await _mpersist(a, BEN, pid), "version", None) == 2
        async with tenant_session(a) as db:
            await store.publish_version(db, ANA, pid, "", catalog=CATALOG,
                                        files=FILES_OWNER_TWO)
        await approve_live(a, ANA, pid, ABE)
        async with tenant_session(a) as db:
            assert await host.set_version(db, app_id=pid, version=3, scope_subject="org",
                                          scope_kind="org", contributions=[]) is not None
        out["retired"] = await _read(a, BEN, pid)
        out["removed_1"] = await _remove(a, BEN, pid)
        out["after_1"] = await _read(a, BEN, pid)
        out["repair_1"] = await _mpersist(a, BEN, pid, base_version=3,
                                          base_files=FILES_OWNER_TWO,
                                          files=FILES_REPAIRED_AGAIN)
        out["snap_1"] = _snap(w, pid)

        other = await _org_tool(a)
        assert getattr(await _mpersist(a, BEN, other), "version", None) == 2
        pin_id = next(r[5] for r in _snap(w, other)["installs"] if r[0] == "private")
        async with tenant_session(a) as db:
            assert await host.pause_install(db, install_id=pin_id)
        out["paused_pins"] = _pins(_snap(w, other))
        out["removed_2"] = await _remove(a, BEN, other)
        out["gone_2"] = _pins(_snap(w, other))
        out["repair_2"] = await _mpersist(a, BEN, other, files=FILES_OWNER_TWO)
        out["snap_2"] = _snap(w, other)
        return out

    out = _go(w, go)
    assert out["retired"].via == store.VIA_INSTALL and out["retired"].pin_version == 2
    assert out["removed_1"] == 2 and out["after_1"].pin_version is None
    assert out["after_1"].version == 3 and out["after_1"].via == store.VIA_INSTALL
    assert getattr(out["repair_1"], "version", None) == 4, out["repair_1"]
    assert _pins(out["snap_1"]) == [(BEN, 4, "active")]
    assert out["paused_pins"] == [(BEN, 2, "paused")]
    assert out["removed_2"] == 2 and out["gone_2"] == []
    assert getattr(out["repair_2"], "version", None) == 3, out["repair_2"]
    assert _pins(out["snap_2"]) == [(BEN, 3, "active")]


@_DB_GATE
def test_a_removal_before_the_persist_gives_version_moved(shared: Any) -> None:
    """SBX-12d D5 case A, as the NOBYPASSRLS role. The run of BEN used the
    active pin, version 2 (``VIA_PIN``). Order 1: the removal commits first.
    The persist then reads version 1 and gives ``version_moved``, and it
    writes nothing. Order 2: a persist that commits first moves the pin to
    version 3, and the removal that waited for it removes the pin at 3. The
    removal waits for the persist (the org lock serialises the two).

    Mutations: let the persist ignore the removal (no re-read of the pin, so
    no ``version_moved``), or run the removal before the persist in order 2
    -> red. The row lock of the removal is not proven here, because the org
    lock also serialises. Its fences are the deadlock test below and the
    static test ``test_the_pin_lock_statement_binds_the_org_and_filters_no_status``
    (``FOR KEY SHARE``)."""
    w = shared
    a = w.a

    async def go() -> dict[str, Any]:
        out: dict[str, Any] = {}
        pid = await _org_tool(a)
        assert getattr(await _mpersist(a, BEN, pid), "version", None) == 2
        assert await _remove(a, BEN, pid) == 2
        before = _snap(w, pid)
        out["late"] = await _mpersist(a, BEN, pid, base_version=2, base_files=FILES_REPAIRED,
                                      via=store.VIA_PIN, files=FILES_REPAIRED_AGAIN)
        out["late_same"] = _snap(w, pid) == before

        race = await _org_tool(a)
        assert getattr(await _mpersist(a, BEN, race), "version", None) == 2
        locked = asyncio.Event()

        async def slow_gates() -> bool:
            locked.set()
            await asyncio.sleep(0.6)
            return True

        async def remove_later() -> Any:
            await asyncio.wait_for(locked.wait(), 10)
            started = time.monotonic()
            got = await _remove(a, BEN, race)
            return got, time.monotonic() - started

        persisted, (removed, waited) = await asyncio.wait_for(asyncio.gather(
            _mpersist(a, BEN, race, base_version=2, base_files=FILES_REPAIRED,
                      via=store.VIA_PIN, files=FILES_REPAIRED_AGAIN, gates=slow_gates),
            remove_later()), 30)
        out.update(persisted=persisted, removed=removed, waited=waited,
                   race_snap=_snap(w, race))
        return out

    out = _go(w, go)
    assert out["late"] == "refused:version_moved" and out["late_same"]
    assert getattr(out["persisted"], "version", None) == 3, out["persisted"]
    assert out["removed"] == 3, "the removal ran after the commit and removed the pin at 3"
    assert out["waited"] >= 0.3, "the removal waited for the persist"
    assert _pins(out["race_snap"]) == []
    assert [v[0] for v in out["race_snap"]["versions"]] == [1, 2, 3]


@_DB_GATE
def test_a_removal_of_a_retired_pin_does_not_stop_the_persist(shared: Any) -> None:
    """SBX-12d D5 case B, as the NOBYPASSRLS role. A newer approved install
    retired the pin of BEN. His run used the install (version 3,
    ``VIA_INSTALL``). The removal commits before the persist. The version and
    the way do not change, so the persist succeeds and makes a new pin at
    version 4.

    Mutation: add a test of the pin to the refusals of ``persist_member_repair``
    that fails with no pin row -> red."""
    w = shared
    a = w.a

    async def go() -> dict[str, Any]:
        pid = await _org_tool(a)
        assert getattr(await _mpersist(a, BEN, pid), "version", None) == 2
        async with tenant_session(a) as db:
            await store.publish_version(db, ANA, pid, "", catalog=CATALOG,
                                        files=FILES_OWNER_TWO)
        await approve_live(a, ANA, pid, ABE)
        async with tenant_session(a) as db:
            assert await host.set_version(db, app_id=pid, version=3, scope_subject="org",
                                          scope_kind="org", contributions=[]) is not None
        run = await _read(a, BEN, pid)
        removed = await _remove(a, BEN, pid)
        persisted = await _mpersist(a, BEN, pid, base_version=3, base_files=FILES_OWNER_TWO,
                                    via=store.VIA_INSTALL, files=FILES_REPAIRED_AGAIN)
        return {"run": run, "removed": removed, "persisted": persisted, "snap": _snap(w, pid),
                "ben": await _read(a, BEN, pid)}

    out = _go(w, go)
    assert (out["run"].version, out["run"].via) == (3, store.VIA_INSTALL)
    assert out["removed"] == 2
    assert getattr(out["persisted"], "version", None) == 4, out["persisted"]
    assert _pins(out["snap"]) == [(BEN, 4, "active")]
    assert out["ben"].version == 4 and out["ben"].via == store.VIA_PIN


@_DB_GATE
def test_the_pin_removal_and_a_package_delete_do_not_deadlock(shared: Any) -> None:
    """SBX-12d D5 case C, as the NOBYPASSRLS role. A removal and a delete of
    the package run at the same time, in both orders. Each pair ends under a
    deadline of 10 seconds with no deadlock. A delete that holds the ``apps``
    row makes the removal wait, and the removal then gives ``not_found``,
    because the package is gone. A removal that holds ``FOR KEY SHARE`` makes
    the delete wait. The removal commits first, so the old confirm token is
    stale and the delete ends with ``CountsChanged``. A new preview then
    deletes. The test proves that ``FOR KEY SHARE`` and the ``FOR UPDATE`` of
    the delete wait for each other and nothing hangs under 10 seconds.

    Mutation: drop ``FOR KEY SHARE`` -> red. The lock ORDER (the ``apps`` row,
    then the org lock) is not proven here, because a swap needs the delete to
    pause between its two locks. Its fence is the AST order check of
    ``test_only_the_pin_route_calls_remove_member_pin``."""
    w = shared
    a = w.a

    async def delete_holding(pid: str, started: asyncio.Event, hold: float) -> Any:
        async with tenant_session(a) as db:
            preview = await store.delete_preview(db, ANA, pid)
        assert preview is not None
        async with tenant_session(a) as db:
            step = await store.delete_package(db, ANA, pid, confirm=preview.confirm,
                                              chunk=1_000)
            started.set()
            await asyncio.sleep(hold)
        return step

    async def remove_holding(pid: str, started: asyncio.Event, hold: float) -> Any:
        async with tenant_session(a) as db:
            got = await store.remove_member_pin(db, BEN, pid)
            started.set()
            await asyncio.sleep(hold)
        return got

    async def go() -> dict[str, Any]:
        out: dict[str, Any] = {}
        one = await _org_tool(a)
        assert getattr(await _mpersist(a, BEN, one), "version", None) == 2
        started = asyncio.Event()

        async def remove_after() -> Any:
            await asyncio.wait_for(started.wait(), 10)
            return await _remove(a, BEN, one)

        step, removed = await asyncio.wait_for(asyncio.gather(
            delete_holding(one, started, 0.5), remove_after()), 10)
        out["one"] = (getattr(step, "deleted", None), removed)

        two = await _org_tool(a)
        assert getattr(await _mpersist(a, BEN, two), "version", None) == 2
        started2 = asyncio.Event()
        # The token counts the installs, so a removal that commits first makes
        # the old token stale. The delete then ends with ``CountsChanged``.
        async with tenant_session(a) as db:
            preview = await store.delete_preview(db, ANA, two)
        assert preview is not None

        async def delete_after() -> Any:
            await asyncio.wait_for(started2.wait(), 10)
            try:
                async with tenant_session(a) as db:
                    return await store.delete_package(db, ANA, two, confirm=preview.confirm,
                                                      chunk=1_000)
            except store.CountsChanged:
                return "counts_changed"

        removed2, step2 = await asyncio.wait_for(asyncio.gather(
            remove_holding(two, started2, 0.3), delete_after()), 10)
        out["two"] = (removed2, step2)
        async with tenant_session(a) as db:
            fresh = await store.delete_preview(db, ANA, two)
        assert fresh is not None
        async with tenant_session(a) as db:
            last = await store.delete_package(db, ANA, two, confirm=fresh.confirm, chunk=1_000)
        out["three"] = getattr(last, "deleted", None)
        return out

    out = _go(w, go)
    assert out["one"] == (True, "refused:not_found"), out
    assert out["two"] == (2, "counts_changed"), out
    assert out["three"] is True
    assert _admin(w, "SELECT count(*) FROM apps WHERE owner_email LIKE :e", e=_LIKE)[0][0] == 0


@_DB_GATE
def test_a_member_removes_a_pin_of_a_paused_or_archived_package(shared: Any) -> None:
    """SBX-12d D4 (second test), as the NOBYPASSRLS role. BEN holds a pin on a
    package that ``pause_package`` paused (``paused_at`` set), and a pin on a
    package whose ``apps.status`` the superuser set to ``archived``. Each
    removal gives the pin version, and the pin row is gone.

    Mutation: add a status or paused filter to ``_MEMBER_PIN_LOCK_SQL`` -> red."""
    w = shared
    a = w.a

    async def go() -> dict[str, Any]:
        out: dict[str, Any] = {}
        paused = await _org_tool(a)
        assert getattr(await _mpersist(a, BEN, paused), "version", None) == 2
        async with tenant_session(a) as db:
            await store.pause_package(db, ABE, paused)
        out["paused_flag"] = _snap(w, paused)["paused"]
        out["paused"] = await _remove(a, BEN, paused)
        out["paused_pins"] = _pins(_snap(w, paused))
        archived = await _org_tool(a)
        assert getattr(await _mpersist(a, BEN, archived), "version", None) == 2
        _admin_write(w, "UPDATE apps SET status = 'archived' WHERE id = CAST(:p AS uuid)",
                     archived)
        out["archived"] = await _remove(a, BEN, archived)
        out["archived_pins"] = _pins(_snap(w, archived))
        return out

    out = _go(w, go)
    assert out["paused_flag"] is True
    assert out["paused"] == 2 and out["paused_pins"] == []
    assert out["archived"] == 2 and out["archived_pins"] == []


def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    """An R8 suite that CI does not list still skips in silence when the
    database gate is disarmed. Match the argument line, not a mention."""
    assert "tests/unit/test_user_tool_repair_r8.py" in r8_lists.must_run()
