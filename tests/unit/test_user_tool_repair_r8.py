"""SBX-12a, the repair of a failed tool, on a real database (R8). Fence SBX-F17.

Spec: ``project-docs/specs/agent_sandbox.md`` §12.12, done-when 7, 8, 15,
15b and 15c (task 3427). The hermetic half is ``test_user_tool_repair.py``.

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

from acb_common.db import tenant_session
from gateway.studio import packages_store as store
from gateway.studio import user_tool_runs as runs_store
from sqlalchemy import text

from tests.unit import _r8_lists as r8_lists
from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    promoted,
)
from tests.unit.test_studio_packages_store import MANIFEST

TAG = uuid.uuid4().hex[:8]
ANA = f"ana.{TAG}@sbx12a.test"
BEN = f"ben.{TAG}@sbx12a.test"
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


def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    """An R8 suite that CI does not list still skips in silence when the
    database gate is disarmed. Match the argument line, not a mention."""
    assert "tests/unit/test_user_tool_repair_r8.py" in r8_lists.must_run()
