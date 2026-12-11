"""SBX-F17: the repair of a tool that failed, level (a) (SBX-12a, task 3427).

Spec: ``project-docs/specs/agent_sandbox.md`` §6.7 and §12.12, done-when 1
to 4 (with 2b), 5, 6, 7b, 9 to 13, 16, 17, 17b, 17c and 17d. The R8 half
(done-when 7, 8, 15, 15b and 15c) is ``test_user_tool_repair_r8.py``.
SBX-12c (task 4889, level (b)) adds D1 and D9 at the end of this file. Its
R8 half (D2, D3, D5, D6 and D11) is ``test_user_tool_repair_r8.py``.
Done-when 14 is ``test_studio_packages_store.py::test_only_persist_tool_writes_files``.

The world is ``stored_tool`` of ``test_user_tool_build.py``: ``run_tool``
on the fake broker, the fake stores and the fake card. This file turns the
repairs on (``user_tool_repairs_per_run=1``) and the inline flag on for the
bound org, because a repair needs both (decision 1). Version 1 of the tool
holds ``main.py`` with the word ``BROKEN``. The fake exec reads
``pkg/main.py``: a broken file fails in the way of ``w.mode``, and any
other file writes ``{"pages": n}``. The fake build session writes
``w.session_main`` into ``pkg/main.py`` and runs one smoke round. Each mint
gives a new token, so each count of the door belongs to one token.

Each test names the mutation that turns it red (R7).
"""
from __future__ import annotations

import ast
import asyncio
import dataclasses
import json
import re
import secrets
import uuid
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from acb_skills import ask_tools as _ask_tools

from tests.unit.test_sandbox_capability import armed_tripwire  # noqa: F401
from tests.unit.test_user_tool_build import (  # noqa: F401
    CHAT_RUN,
    ENGINE_MEMBER,
    ENGINE_ORG,
    REPO_ROOT,
    STORED_PKG,
    _acquired,
    _starts_after_the_card,
    _store_fake,
    _texts,
    _tool,
    chat,
    engine,
    package_files,
    stored_tool,
)

#: The real card, kept before any fixture replaces it (done-when 17d).
_REAL_CONFIRM = _ask_tools.request_confirmation

BROKEN = "print('BROKEN')\n"
FIXED = "print('fixed')\n"
#: A main.py that passes the smoke input (n = 2) and fails each other input.
SMOKE_ONLY = "print('SMOKE_ONLY')\n"
#: The input of the failed run. Its value is a marker: no session text may
#: hold it.
INPUT_MARK = 424242
INPUTS_R = {"n": INPUT_MARK}
#: A secret in the output of the failed run, and a marker of its tail.
SECRET = "sk-ant-api03-" + "Q1w2E3r4" * 4
TAIL_MARK = "TAIL-OF-THE-FAILED-RUN"
#: A file that the failed run left in outputs/.
LEFT_FILE = "left-by-the-failed-run.json"


def v1_files(**over: Any) -> dict[str, str]:
    """The files of version 1: a broken main.py and an empty lock."""
    values: dict[str, Any] = {"main_py": BROKEN.encode(), "lock": b""}
    values.update(over)
    return _texts(package_files(**values))


def _hash(token: str | None) -> str:
    from acb_auth.agent_tokens import hash_token

    return hash_token(str(token or ""))


def _stores(w: Any) -> Any:
    return w.engine.stores


#: The failed run of version 1 for each mode that exits 1: what the mode
#: sets before the exit. *h* is the hash of the run token.
_EXIT_ONE: dict[str, Any] = {
    "exit": lambda w, h: None,
    "5xx": lambda w, h: w.faults.__setitem__(h, 1),
    "answer_403": lambda w, h: _stores(w).answers.__setitem__(h, 1),
    "answer_404": lambda w, h: _stores(w).answers.__setitem__(h, 1),
    "answer_429": lambda w, h: _stores(w).answers.__setitem__(h, 1),
    "refusal": lambda w, h: setattr(_stores(w), "counts", (2, 1)),
    "mark": lambda w, h: setattr(w, "marked_run", True),
    "counts_error": lambda w, h: setattr(_stores(w), "counts_error", True),
    "faults_error": lambda w, h: setattr(w, "faults_error", True),
    "answers_error": lambda w, h: setattr(_stores(w), "answers_error", True),
    "dry_writes": lambda w, h: setattr(_stores(w), "dry_scopes", {"crm:write": 1}),
    "dry_refusals": lambda w, h: setattr(_stores(w), "dry_refusals", 1),
    "dry_error": lambda w, h: setattr(_stores(w), "dry_error", True),
}
#: The modes that exit 0 with a valid result.json, and what each sets first.
_VALID_RESULT: dict[str, Any] = {
    "5xx_valid": lambda w, h: w.faults.__setitem__(h, 1),
    "call_cap": lambda w, h: setattr(_stores(w), "counts", (w.ute.CALL_MAX + 1, 0)),
    "quota": lambda w, h: setattr(w.broker, "quota_bytes", 0),
    "scope_refusal": lambda w, h: setattr(_stores(w), "counts", (2, 1)),
    "counts_unreadable": lambda w, h: setattr(_stores(w), "counts_error", True),
}


def _other_failure(mode: str, result: Path) -> Any:
    """The failed run of each mode that neither exits 1 plainly nor exits 0."""
    from orchestrator import sandbox_broker as sb

    if mode == "schema":
        result.write_text('{"pages": "x"}', encoding="utf-8")
        return None
    if mode == "sandbox_failed":
        raise sb.SandboxError("the box is gone")
    if mode == "fault":
        raise RuntimeError("a fault of the host")
    return {
        "timeout": sb.ExecResult(None, "slow", 4, False, 0.1, timed_out=True),
        "kill": sb.ExecResult(137, "killed", 6, False, 0.1),
        "missing_module": sb.ExecResult(1, "ModuleNotFoundError: No module named 'x'", 40,
                                        False, 0.1),
    }[mode]


def _fail(w: Any, h: str) -> Any:
    """The failed run of version 1, in the way of ``w.mode``. It leaves a
    file in ``outputs/`` first, as a real run can."""
    from orchestrator import sandbox_broker as sb

    if w.on_failed is not None:
        w.on_failed()
    outputs = w.broker.tool_data / "outputs"
    (outputs / LEFT_FILE).write_text(json.dumps({"n": INPUT_MARK}), encoding="utf-8")
    if w.mode in _VALID_RESULT:
        _VALID_RESULT[w.mode](w, h)
        (outputs / "result.json").write_text(json.dumps({"pages": 1}), encoding="utf-8")
        return None
    if w.mode in _EXIT_ONE:
        _EXIT_ONE[w.mode](w, h)
        return sb.ExecResult(1, w.output, len(w.output), False, 0.1)
    return _other_failure(w.mode, outputs / "result.json")


def _fake_exec(w: Any) -> Any:
    """The exec of the fake broker. A ``main.py`` with ``BROKEN`` fails by
    ``_fail``. ``SMOKE_ONLY`` passes the smoke input only. Each other file
    writes ``{"pages": n}``."""
    from orchestrator import sandbox_broker as sb

    tool_data: Path = w.broker.tool_data

    def on_exec(command: str, env: Any) -> Any:
        if "pip install" in command:
            (tool_data / "site").mkdir(exist_ok=True)
            return None
        if command != w.ute.RUN_COMMAND:
            return None
        main = (tool_data / "pkg" / "main.py").read_text(encoding="utf-8")
        given = json.loads((tool_data / "input.json").read_text(encoding="utf-8"))
        w.run_inputs.append((main, given))
        if "BROKEN" in main:
            return _fail(w, _hash((env or {}).get("METORITE_API_TOKEN")))
        if "SMOKE_ONLY" in main and given.get("n") != 2:
            return sb.ExecResult(1, "only the smoke input", 20, False, 0.1)
        (tool_data / "outputs" / "result.json").write_text(
            json.dumps({"pages": int(given.get("n", 0))}), encoding="utf-8")
        return None

    return on_exec


def _fake_claim(w: Any) -> Any:
    """``claim_repair`` with the rules of ``_CLAIM_SQL`` on the fake rows."""
    rows = _stores(w).rows

    async def claim_repair(db: Any, *, member: str, run_id: str, failed_id: str,
                           app_id: str, version: int, signal: str) -> bool:
        w.claims.append({"org": getattr(db, "org", None), "member": member, "run_id": run_id,
                         "failed_id": failed_id, "app_id": app_id, "version": version,
                         "signal": signal})
        if w.claim_answer is not None:
            return bool(w.claim_answer)
        target = next((r for r in rows if r["id"] == failed_id), None)
        taken = any(o["run_id"] == run_id and o.get("app_id") == app_id and o["signal"]
                    for o in rows)
        ok = bool(target is not None and target["phase"] == "run"
                  and target["outcome"] == "failed" and target["signal"] is None
                  and target["member"] == member and target.get("app_id") == app_id
                  and target.get("version") == version and not taken)
        if ok:
            target["signal"] = signal  # type: ignore[index]
        return ok

    return claim_repair


def _fake_persist(w: Any) -> Any:
    """``persist_repair`` with the checks of its locked SELECT on ``w.stored``."""
    from gateway.studio import packages_store

    async def persist_repair(db: Any, member: str, package_id: str, *, base_version: int,
                             base_sha256: str, files: Any, catalog: Any, gates: Any,
                             repair_of: str) -> Any:
        w.repairs.append({"org": getattr(db, "org", None), "member": member,
                          "package_id": package_id, "base_version": base_version,
                          "base_sha256": base_sha256, "files": dict(files),
                          "repair_of": repair_of})
        cur = w.stored
        if (cur.paused or cur.version != base_version or cur.files_sha256 != base_sha256
                or gates() is not True):
            raise packages_store.ToolPersistRefused("refused")
        w.stored = dataclasses.replace(
            cur, version=base_version + 1, files=dict(files),
            files_sha256=packages_store.check_files(dict(files))[1])
        return SimpleNamespace(package_id=package_id, version=base_version + 1)

    return persist_repair


def _fake_session(w: Any) -> Any:
    """``_build_session``: run ``w.script``, or write ``w.session_main`` and
    run one smoke round. It keeps the ``task`` text of each session."""

    async def session(build: Any, *, need: str, brief: str, scopes: Any,
                      task: str | None = None) -> None:
        w.sessions.append((need, brief, tuple(scopes)))
        w.tasks.append(task)
        if w.script is not None:
            await w.script(build)
            return
        (build.tool_data / "pkg" / "main.py").write_text(w.session_main, encoding="utf-8")
        await build.run_smoke()

    return session


@pytest.fixture
def repair(stored_tool: Any, monkeypatch: pytest.MonkeyPatch) -> Any:  # noqa: F811
    """``stored_tool`` with repairs on, the inline flag on, version 1 in the
    fake store, and fakes of the claim, the rows and ``persist_repair``
    that keep the rules of their SQL. Each mint gives a new token."""
    from acb_auth import sandbox_capabilities
    from gateway.studio import packages_store, user_tool_runs

    w = stored_tool
    s = w.engine.settings
    monkeypatch.setattr(s, "user_tool_repairs_per_run", 1)
    monkeypatch.setattr(s, "user_tool_inline_orgs", ENGINE_ORG)
    _store_fake(monkeypatch, w, files=v1_files())
    w.mode = "exit"
    w.output = "boom\n"
    w.session_main = FIXED
    w.tasks, w.claims, w.repairs, w.tokens, w.run_inputs = [], [], [], [], []
    w.claim_answer = None
    w.on_failed = None
    real_mint = sandbox_capabilities.mint

    async def mint(**kw: Any) -> Any:
        await real_mint(**kw)
        token = "msbx_" + secrets.token_urlsafe(32)[:43]
        w.tokens.append(token)
        return sandbox_capabilities.Minted(token=token, expires_at=None)  # type: ignore[arg-type]

    async def record_run(db: Any, **kw: Any) -> str:
        row = {**kw, "id": str(uuid.uuid4()), "signal": None, "org": getattr(db, "org", None)}
        _stores(w).rows.append(row)
        return row["id"]

    w.broker.on_exec = _fake_exec(w)
    monkeypatch.setattr(sandbox_capabilities, "mint", mint)
    monkeypatch.setattr(user_tool_runs, "record_run", record_run)
    monkeypatch.setattr(user_tool_runs, "claim_repair", _fake_claim(w))
    monkeypatch.setattr(packages_store, "persist_repair", _fake_persist(w))
    monkeypatch.setattr(w.ute, "_build_session", _fake_session(w))
    return w


def _rows(w: Any, phase: str | None = None) -> list[dict[str, Any]]:
    return [r for r in w.engine.stores.rows if phase is None or r["phase"] == phase]


def _failed_row(w: Any) -> dict[str, Any]:
    return _rows(w, "run")[0]


def _nothing_started(w: Any) -> None:
    """No card, no claim, no build, no session and no persist after the run."""
    assert w.cards == [], "no card"
    assert w.claims == [], "no claim"
    assert _acquired(w) == 1, "no build after the run"
    assert w.sessions == [] and w.repairs == []
    assert _rows(w, "build") == [] and _rows(w, "smoke") == []
    assert all(r["signal"] is None for r in w.engine.stores.rows)


def _ran(value: int) -> str:
    from acb_skills import user_tool_build as ute

    return ute.RAN_INLINE.format(result=ute._result_text({"pages": value}))


# ── done-when 1 to 4: the signals ──────────────────────────────────────────


@pytest.mark.parametrize("mode, signal", [
    ("exit", "exit_code"), ("schema", "schema"), ("5xx", "door_5xx"),
    ("timeout", None), ("kill", None), ("call_cap", None), ("quota", None),
    ("scope_refusal", None), ("counts_unreadable", None), ("sandbox_failed", None),
    ("fault", None), ("missing_module", None), ("5xx_valid", None),
])
async def test_only_the_three_signals_start_a_repair(
        repair: Any, mode: str, signal: str | None) -> None:
    """Done-when 1 (decision 3). ``run_exit_code`` and ``run_output_schema``
    start a repair, as ``exit_code`` and ``schema``. With a door 5xx, each
    one gives ``door_5xx``. Each other row of the table starts no claim and
    no build: a timeout, a kill, the call cap, the quota, a scope refusal,
    unreadable counts, a sandbox fault, a run fault, a missing module
    (task 5539 added its class after the table) and a valid run after a 5xx.

    Mutations: add ``run_missing_module`` or ``run_timeout`` to
    ``_REPAIR_CLASSES``, or give ``exit_code`` for a 5xx -> red."""
    w = repair
    w.mode = mode
    told = await w.ute.run_tool(f"pkg:{STORED_PKG}", INPUTS_R)
    if signal is None:
        _nothing_started(w)
        if mode == "5xx_valid":
            assert told == _ran(1), told
        else:
            assert told == w.ute.RUN_FAILED_INLINE, told
        return
    (claim,) = w.claims
    assert claim["signal"] == signal and _failed_row(w)["signal"] == signal
    assert told == _ran(INPUT_MARK), told
    assert w.stored.version == 2


@pytest.mark.parametrize("mode", [
    "answer_403", "answer_404", "answer_429", "refusal", "mark", "timeout", "kill",
    "counts_error", "faults_error", "answers_error",
])
async def test_no_repair_after_an_answer_or_a_kill(repair: Any, mode: str) -> None:
    """Done-when 2. A door answer of 403, 404 or 429, a refusal or the mark
    of a lost count stops the repair, also when the tool then exits 1. A
    timeout and a kill start none. A run that exits 1 with one unreadable
    count gets no claim and no build: the door count, the 5xx count or the
    answer count.

    Mutation: drop the answer count, the refusal count or the mark from
    ``_repair_signal``, or read an unreadable count as 0 -> red."""
    w = repair
    w.mode = mode
    told = await w.ute.run_tool(f"pkg:{STORED_PKG}", INPUTS_R)
    assert told == w.ute.RUN_FAILED_INLINE, told
    _nothing_started(w)
    if mode.startswith("answer_") or mode in ("refusal", "mark", "counts_error",
                                              "faults_error", "answers_error"):
        assert _failed_row(w)["error_class"] == w.ute.RUN_EXIT_CODE, "the run exited 1"


@pytest.mark.parametrize("mode", ["dry_writes", "dry_refusals", "dry_error"])
async def test_no_repair_after_a_dry_count(repair: Any, mode: str) -> None:
    """Done-when 2b (SBX-5c2a, B3 part (a)). A run of a read-only tool that
    posted a batch gets dry counts: rows by write scope, and dry refusals.
    A run with any dry count, or with dry counts that cannot be read, starts
    no repair, also when it exits 1. ``_judge`` keeps its verdict: the run
    still fails with ``run_exit_code``.

    Mutation: drop the dry read from ``_repair_signal``, or read a None
    as 0 -> red."""
    w = repair
    w.mode = mode
    told = await w.ute.run_tool(f"pkg:{STORED_PKG}", INPUTS_R)
    assert told == w.ute.RUN_FAILED_INLINE, told
    assert _failed_row(w)["error_class"] == w.ute.RUN_EXIT_CODE
    _nothing_started(w)


async def test_the_door_counts_its_answers(monkeypatch: pytest.MonkeyPatch) -> None:
    """Done-when 3 (decision 3). The real ``SandboxDoorLimits`` counts each
    403, 404 and 429 of a call with a live capability under
    ``sandbox_door_answers``, before the status leaves, once for each
    request. A 200, a 401 and a 503 count nothing there. A refused call of
    the sibling counts too. A lost count sets the mark, and the failed mark
    logs its own event. ``door_answers`` reads the count in the org of the
    run binding only.

    Mutation: drop the call of ``count_answer`` from the middleware, count a
    200, or drop the mark -> red."""
    import structlog
    from acb_auth import agent_tokens, sandbox_capabilities, sandbox_door_faults
    from acb_common import tenant_redis
    from gateway.sandbox_door import SandboxDoorLimits

    from tests.unit import _sandbox_door_kit as kit

    redis = kit.FakeRedis()
    monkeypatch.setattr(tenant_redis, "get_tenant_redis", lambda **_: redis)
    cap = kit.capability()
    key = f"cc:{kit.ORG_A}:{sandbox_door_faults.ANSWERS_NAMESPACE}:{cap.token_sha256}"
    seen_at_start: list[Any] = []

    def app_of(status: int, *, admit: bool = True) -> Any:
        async def app(scope: Any, receive: Any, send: Any) -> None:
            sandbox_capabilities._note_lookup(cap)
            if admit:
                sandbox_capabilities.admit(cap, "GET", "/crm/leads", 1)
            await send({"type": "http.response.start", "status": status, "headers": []})
            await send({"type": "http.response.body", "body": b"{}", "more_body": False})
        return app

    async def call(status: int, *, admit: bool = True) -> None:
        async def receive() -> Any:
            return {"type": "http.request", "body": b"", "more_body": False}

        async def send(message: Any) -> None:
            if message["type"] == "http.response.start":
                seen_at_start.append(redis.counts.get(key, 0))

        await SandboxDoorLimits(app_of(status, admit=admit))({"type": "http"}, receive, send)

    for status in (200, 401, 503):
        await call(status)
    assert redis.counts.get(key, 0) == 0
    for n, status in enumerate((403, 404, 429), start=1):
        await call(status)
        assert redis.counts[key] == n and seen_at_start[-1] == n, "counted before the status"
    assert redis.ttls[key] == cap.seconds_left + sandbox_capabilities.CALLS_GRACE_S
    await call(404, admit=False)
    assert redis.counts[key] == 4, "an answer to a call that the door did not admit counts"
    assert await sandbox_door_faults.door_answers(kit.ORG_A, cap.token_sha256) == 4
    assert await sandbox_door_faults.door_answers(kit.ORG_B, cap.token_sha256) == 0
    marks: list[Any] = []

    class _Session:
        async def execute(self, statement: Any, params: Any = None) -> None:
            marks.append((str(statement), params))

    async def run(work: Any) -> Any:
        return await work(_Session())

    monkeypatch.setattr(agent_tokens, "_run", run)
    redis.down = True
    await call(429)
    assert marks[-1] == (sandbox_capabilities._MARK_SQL, {
        "hash": cap.token_sha256, "org": cap.organization_id}), "a lost count marks the row"

    async def broken(work: Any) -> Any:
        raise ConnectionError("the database is down")

    monkeypatch.setattr(agent_tokens, "_run", broken)
    with structlog.testing.capture_logs() as logs:
        await call(403)
    events = [line["event"] for line in logs]
    assert "sandbox.door_answer_mark_failed" in events
    assert "sandbox.door_fault_mark_failed" not in events, "an operator tells them apart"
    assert cap.token_sha256 not in repr(logs)
    with pytest.raises(ConnectionError):
        await sandbox_door_faults.door_answers(kit.ORG_A, cap.token_sha256)
    with pytest.raises(ValueError):
        await sandbox_door_faults.door_answers("not-a-uuid", cap.token_sha256)
    assert sandbox_door_faults.ANSWERS_NAMESPACE not in (
        sandbox_door_faults.FAULTS_NAMESPACE, sandbox_capabilities.REFUSALS_NAMESPACE)


#: SBX-2b-1: the four CRM record timelines, which hold the member's own mail.
_MAIL_TIMELINES = ("/crm/leads/{record_id}/timeline", "/crm/deals/{record_id}/timeline",
                   "/crm/contacts/{record_id}/timeline",
                   "/crm/organizations/{record_id}/timeline")


async def test_the_door_counts_its_mail_reads(monkeypatch: pytest.MonkeyPatch) -> None:
    """SBX-2b-1 done-when 10 (§12.2, Q3). The real ``SandboxDoorLimits``
    counts each 200 of an admitted call of the four CRM record timelines
    under ``sandbox_door_mail_reads``, before the status leaves, once for
    each request. A 200 on a record row counts nothing. A 403, a 404 or a
    500 on a timeline counts nothing. A refused call counts nothing. The key
    has the life of the 5xx count. A lost count sets the mark, and a failed
    mark logs its own event. ``door_mail_reads`` reads the count in the org
    of the run binding only.

    Mutation: drop the call of ``_count_mail_read`` from the middleware,
    count a status other than 200, count a record row, call it after
    ``send(start)``, or drop the mark of ``count_mail_read`` -> red."""
    import structlog
    from acb_auth import agent_tokens, sandbox_capabilities, sandbox_door_faults
    from acb_common import tenant_redis
    from gateway.sandbox_door import SandboxDoorLimits

    from tests.unit import _sandbox_door_kit as kit

    redis = kit.FakeRedis()
    monkeypatch.setattr(tenant_redis, "get_tenant_redis", lambda **_: redis)
    cap = kit.capability()
    key = f"cc:{kit.ORG_A}:{sandbox_door_faults.MAIL_READS_NAMESPACE}:{cap.token_sha256}"
    seen_at_start: list[Any] = []

    def app_of(status: int, template: str, *, admit: bool = True) -> Any:
        async def app(scope: Any, receive: Any, send: Any) -> None:
            sandbox_capabilities._note_lookup(cap)
            if admit:
                sandbox_capabilities.admit(cap, "GET", template, 1)
            await send({"type": "http.response.start", "status": status, "headers": []})
            await send({"type": "http.response.body", "body": b"{}", "more_body": False})
        return app

    async def call(status: int, template: str, *, admit: bool = True) -> None:
        async def receive() -> Any:
            return {"type": "http.request", "body": b"", "more_body": False}

        async def send(message: Any) -> None:
            if message["type"] == "http.response.start":
                seen_at_start.append(redis.counts.get(key, 0))

        await SandboxDoorLimits(app_of(status, template, admit=admit))(
            {"type": "http"}, receive, send)

    await call(200, "/crm/leads/{record_id}")
    await call(200, "/crm/modules/{module}/records/{record_id}/timeline")
    for status in (403, 404, 500):
        await call(status, _MAIL_TIMELINES[0])
    await call(200, _MAIL_TIMELINES[0], admit=False)
    assert redis.counts.get(key, 0) == 0, "only a 200 of an admitted timeline call counts"
    for n, template in enumerate(_MAIL_TIMELINES, start=1):
        await call(200, template)
        assert redis.counts[key] == n and seen_at_start[-1] == n, "counted before the status"
    assert redis.ttls[key] == cap.seconds_left + sandbox_capabilities.CALLS_GRACE_S
    assert await sandbox_door_faults.door_mail_reads(kit.ORG_A, cap.token_sha256) == 4
    assert await sandbox_door_faults.door_mail_reads(kit.ORG_B, cap.token_sha256) == 0
    marks: list[Any] = []

    class _Session:
        async def execute(self, statement: Any, params: Any = None) -> None:
            marks.append((str(statement), params))

    async def run(work: Any) -> Any:
        return await work(_Session())

    monkeypatch.setattr(agent_tokens, "_run", run)
    redis.down = True
    await call(200, _MAIL_TIMELINES[1])
    assert marks[-1] == (sandbox_capabilities._MARK_SQL, {
        "hash": cap.token_sha256, "org": cap.organization_id}), "a lost count marks the row"

    async def broken(work: Any) -> Any:
        raise ConnectionError("the database is down")

    monkeypatch.setattr(agent_tokens, "_run", broken)
    with structlog.testing.capture_logs() as logs:
        await call(200, _MAIL_TIMELINES[2])
    events = [line["event"] for line in logs]
    assert "sandbox.door_mail_count_failed" in events
    assert "sandbox.door_mail_mark_failed" in events
    assert "sandbox.door_answer_mark_failed" not in events, "an operator tells them apart"
    assert cap.token_sha256 not in repr(logs)
    with pytest.raises(ConnectionError):
        await sandbox_door_faults.door_mail_reads(kit.ORG_A, cap.token_sha256)
    with pytest.raises(ValueError):
        await sandbox_door_faults.door_mail_reads("not-a-uuid", cap.token_sha256)
    assert sandbox_door_faults.MAIL_READS_NAMESPACE not in (
        sandbox_door_faults.FAULTS_NAMESPACE, sandbox_door_faults.ANSWERS_NAMESPACE,
        sandbox_capabilities.REFUSALS_NAMESPACE)


@pytest.mark.parametrize("redis_up", [True, False])
def test_one_count_and_one_mark_for_each_door_call(
        monkeypatch: pytest.MonkeyPatch, armed_tripwire: Any, redis_up: bool) -> None:  # noqa: F811
    """Done-when 3, the limit of the answer count. A door refusal (a 403 of a
    write) that ``count_refusal`` took gets no answer count. With Redis up,
    the call writes one key: the refusal count. With Redis down, it writes
    one mark, not two.

    Mutation: drop ``holder.refusal_counted`` from ``_count_answer`` -> red."""
    from acb_auth import sandbox_door_faults
    from fastapi.testclient import TestClient

    from tests.unit import _sandbox_door_kit as kit
    from tests.unit.test_sandbox_capability import _marking_door, _MarkSession

    sessions: list[Any] = []

    async def run(work: Any) -> Any:
        session = _MarkSession(None)
        sessions.append(session)
        return await work(session)

    door, state = _marking_door(monkeypatch, armed_tripwire, run)
    state.redis.down = not redis_up
    with TestClient(door.app) as client:
        answer = client.post("/crm/leads", headers=kit.headers())
    assert answer.status_code == 403
    if redis_up:
        assert sum(state.redis.counts.values()) == 1, state.redis.counts
        assert not any(sandbox_door_faults.ANSWERS_NAMESPACE in k for k in state.redis.counts)
        assert sessions == [], "a counted refusal writes no mark"
    else:
        assert len(sessions) == 1, "one mark for each door call"


@pytest.mark.parametrize("repairs", [1, 0])
async def test_a_failed_run_reads_its_door_5xx(
        repair: Any, monkeypatch: pytest.MonkeyPatch, repairs: int) -> None:
    """Done-when 4 (decision 3, option a). A failed stored run whose door
    answered 5xx gets the signal ``door_5xx``. ``_run_step`` and ``_judge``
    keep their verdict: a valid run that exits 0 after a door 5xx keeps its
    result and starts no repair, with repairs on and off. The first run of
    a build keeps its verdict too: it passes, and the persist gate refuses
    it as before.

    Mutation: pass the 5xx count to ``_judge`` in ``_run_step`` -> red."""
    w = repair
    ute = w.ute
    monkeypatch.setattr(w.engine.settings, "user_tool_repairs_per_run", repairs)
    w.mode = "5xx_valid"
    assert await ute.run_tool(f"pkg:{STORED_PKG}", INPUTS_R) == _ran(1)
    _nothing_started(w)
    if repairs:
        w.mode = "5xx"
        w.engine.stores.rows.clear()
        await ute.run_tool(f"pkg:{STORED_PKG}", INPUTS_R)
        assert [c["signal"] for c in w.claims] == ["door_5xx"]
    # The first run of a build: a 5xx after a valid result keeps the pass.
    from tests.unit.test_user_tool_build import write_package

    async with ute.start_build({"crm:read"}) as build:
        write_package(build.tool_data / "pkg", package_files(main_py=b"print('BROKEN')\n",
                                                            lock=b""))
        w.mode = "5xx_valid"
        (build.tool_data / "pkg" / "main.py").write_text(FIXED, encoding="utf-8")
        smoke = await build.run_smoke()
        assert smoke.passed, smoke
        (build.tool_data / "pkg" / "main.py").write_text(BROKEN, encoding="utf-8")
        first = await build.first_run(INPUTS_R)
    assert first.passed and first.error_class is None, first


# ── done-when 5, 6, 7b, 9 and 10: the build ────────────────────────────────


async def test_a_failed_tool_gets_one_repair(repair: Any) -> None:
    """Done-when 5. Version 1 exits 1. It gets one card and one repair.
    Version 2 runs the input of the failed run and passes, and the live
    version moves to 2. The answer of ``run_tool`` holds the result of
    version 2. The next call runs version 2 with no card and no build.

    Mutation: answer the failed text of version 1 after a good repair, or
    store the files of version 1 -> red."""
    w = repair
    ute = w.ute
    told = await ute.run_tool(f"pkg:{STORED_PKG}", INPUTS_R)
    assert told == _ran(INPUT_MARK), told
    assert len(w.cards) == 1 and len(w.claims) == 1 and len(w.repairs) == 1
    assert _acquired(w) == 2, "one run and one build"
    (stored,) = w.repairs
    assert stored["files"]["main.py"] == FIXED and stored["base_version"] == 1
    assert (stored["org"], stored["member"], stored["package_id"]) == (
        ENGINE_ORG, ENGINE_MEMBER, STORED_PKG)
    assert stored["repair_of"] == _failed_row(w)["id"]
    assert w.stored.version == 2 and w.stored.files["main.py"] == FIXED
    # The next call runs version 2. Nothing fails, so no card and no build.
    told = await ute.run_tool(f"pkg:{STORED_PKG}", {"n": 7})
    assert told == _ran(7), told
    assert len(w.cards) == 1 and _acquired(w) == 3 and len(w.claims) == 1
    assert _rows(w, "run")[-1]["version"] == 2


@pytest.mark.parametrize("case", ["smoke", "first_run"])
async def test_a_failed_repair_stops(repair: Any, case: str) -> None:
    """Done-when 6. When version 2 fails, the repair stops: its smoke
    round, or its first run on the input of the failed run. The live version
    stays 1, nothing persists, and no second build starts. The answer is the
    failed answer of version 1.

    Mutation: start a second build after a failed repair, or persist after a
    failed first run -> red."""
    w = repair
    w.session_main = BROKEN if case == "smoke" else SMOKE_ONLY
    told = await w.ute.run_tool(f"pkg:{STORED_PKG}", INPUTS_R)
    assert told == w.ute.RUN_FAILED_INLINE, told
    assert w.stored.version == 1 and w.repairs == []
    assert _acquired(w) == 2 and len(w.claims) == 1 and len(w.sessions) == 1
    (build,) = _rows(w, "build")
    assert build["outcome"] != "succeeded" or case == "first_run"
    if case == "first_run":
        mains = [m for m, _given in w.run_inputs]
        assert mains.count(SMOKE_ONLY) == 2, "one smoke and one first run of version 2"


async def test_a_busy_sandbox_uses_no_claim(repair: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    """Done-when 7b (decisions 2 and 6). With ``user_tool_max_per_org=1``
    and the sandbox busy, ``start_build`` raises ``SandboxBusy`` before the
    claim. The failed run keeps no signal. A repair runs only inline, so
    the answer is ``NOT_STARTED_INLINE``, which names no sandbox and no
    version (§12.11 decision 5). The next failed run of the tool can still
    get a repair.

    Mutation: claim before ``start_build`` -> red."""
    from orchestrator import sandbox_broker as sb

    w = repair
    ute = w.ute
    monkeypatch.setattr(w.engine.settings, "user_tool_max_per_org", 1)
    real_acquire = w.broker.acquire_tool
    acquired = {"n": 0}

    async def acquire() -> Any:
        acquired["n"] += 1
        if acquired["n"] == 2:
            raise sb.SandboxBusy("the org has its one tools sandbox")
        return await real_acquire()

    monkeypatch.setattr(w.broker, "acquire_tool", acquire)
    told = await ute.run_tool(f"pkg:{STORED_PKG}", INPUTS_R)
    assert told == ute.NOT_STARTED_INLINE, told
    assert told in ute.INLINE_TEXTS and "sandbox" not in told.lower()
    assert w.claims == [] and _failed_row(w)["signal"] is None
    assert len(w.cards) == 1 and w.repairs == []
    assert _rows(w, "build") == []
    # The sandbox is free again: the next failed run gets its repair.
    w.answers = [True]
    told = await ute.run_tool(f"pkg:{STORED_PKG}", INPUTS_R)
    assert told == _ran(INPUT_MARK), told
    assert len(w.claims) == 1


@pytest.mark.parametrize("name", ["tool.json", "smoke.json", "requirements.lock"])
async def test_a_contract_change_refuses_the_new_version(repair: Any, name: str) -> None:
    """Done-when 9 (decision 5). A repair that changes ``tool.json``,
    ``smoke.json`` or ``requirements.lock`` is refused, even when its smoke
    round and its first run pass. The live version stays 1, and nothing
    persists.

    Mutation: drop one name from ``REPAIR_KEPT_FILES``, or compare only the
    checked files and not the stored lock -> red."""
    w = repair
    changed = {
        # The same JSON with other bytes still passes the package check.
        "tool.json": json.dumps(json.loads(v1_files()["tool.json"]), indent=2),
        "smoke.json": json.dumps({"input": {"n": 5}}),
        "requirements.lock": "mtrfixture==1.0.0\n",
    }[name]
    assert changed != v1_files()[name]

    async def script(build: Any) -> None:
        (build.tool_data / "pkg" / "main.py").write_text(FIXED, encoding="utf-8")
        (build.tool_data / "pkg" / name).write_text(changed, encoding="utf-8")
        await build.run_smoke()

    w.script = script
    told = await w.ute.run_tool(f"pkg:{STORED_PKG}", INPUTS_R)
    assert told == w.ute.RUN_FAILED_INLINE, told
    assert w.repairs == [] and w.stored.version == 1
    (smoke,) = _rows(w, "smoke")
    assert smoke["outcome"] == "succeeded", "the change passed its round"
    assert [r["outcome"] for r in _rows(w, "run")] == ["failed", "succeeded"]


async def test_the_repair_runs_the_failed_input(repair: Any) -> None:
    """Done-when 10 (decision 6 step 9). The smoke round of the repair runs
    the input of ``smoke.json``. The first run of version 2 runs the input of
    the failed run, with a ``run`` capability of the read scopes of version
    1 and no write scope. The version persists only after that run passes.

    Mutation: run the first run with the smoke input, or mint a write scope
    for it -> red."""
    w = repair
    await w.ute.run_tool(f"pkg:{STORED_PKG}", INPUTS_R)
    assert [(main, given) for main, given in w.run_inputs] == [
        (BROKEN, INPUTS_R), (FIXED, {"n": 2}), (FIXED, INPUTS_R)]
    mints = w.engine.stores.mints
    assert [m["phase"] for m in mints] == ["run", "smoke", "run"]
    first = mints[-1]
    assert tuple(first["read_scopes"]) == ("crm:read",) and tuple(first["write_scopes"]) == ()
    assert first.get("app_id") is None and first.get("version") is None
    assert len(w.repairs) == 1


# ── done-when 11 and 12: the switches ──────────────────────────────────────


@pytest.mark.parametrize("value, want", [
    (0, 0), (1, 1), (5, 1), (-1, 0), ("x", 0), (None, 0), (True, 0), ("2", 1)])
def test_the_setting_reads_as_0_or_1(
        engine: Any, monkeypatch: pytest.MonkeyPatch, value: Any, want: int) -> None:  # noqa: F811
    """Done-when 11, the reader (decision 2). A value above 1 reads as 1. A
    negative value and a fault read as 0. The default is 1.

    Mutation: read 5 as 5, or a fault as 1 -> red."""
    from acb_common.settings import Settings

    assert Settings.model_fields["user_tool_repairs_per_run"].default == 1
    monkeypatch.setattr(engine.settings, "user_tool_repairs_per_run", value)
    assert engine.ute._repairs_per_run() == want
    assert engine.ute._repairs_on() is (want == 1)


@pytest.mark.parametrize("value", [0, -3, "x"])
async def test_repairs_per_run_zero_stops_each_repair(
        repair: Any, monkeypatch: pytest.MonkeyPatch, value: Any) -> None:
    """Done-when 11. ``user_tool_repairs_per_run=0`` stops each repair, and
    the runs go on. A fault or a negative value reads as 0. With repairs on
    and off, a tool that retried a 503 and returned a valid result still
    returns its result.

    Mutation: ignore the setting in ``_repair`` -> red."""
    w = repair
    ute = w.ute
    monkeypatch.setattr(w.engine.settings, "user_tool_repairs_per_run", value)
    assert await ute.run_tool(f"pkg:{STORED_PKG}", INPUTS_R) == ute.RUN_FAILED_INLINE
    _nothing_started(w)
    w.mode = "5xx_valid"
    assert await ute.run_tool(f"pkg:{STORED_PKG}", INPUTS_R) == _ran(1)
    monkeypatch.setattr(w.engine.settings, "user_tool_repairs_per_run", 1)
    assert await ute.run_tool(f"pkg:{STORED_PKG}", INPUTS_R) == _ran(1)
    assert w.claims == [] and w.cards == []
    monkeypatch.setattr(w.engine.settings, "user_tool_repairs_per_run", 5)
    assert ute._repairs_per_run() == 1, "5 reads as 1"


@pytest.mark.parametrize("case", ["write_scope", "not_owner", "marked", "run_marked",
                                  "inline_off"])
async def test_no_repair_for_writes_others_or_a_marked_session(
        repair: Any, monkeypatch: pytest.MonkeyPatch, case: str) -> None:
    """Done-when 12 (decision 1). A version with a write scope (SBX-12b), a
    caller who is not the owner (SBX-12c), a marked session (§5.7), a run
    that read outside text (SBX-20c) and an org that ``inline_on`` does not
    name get no repair. Each run still runs and fails as before.

    Mutation: drop the write scope check, the owner check, either mark read
    or ``inline_on`` -> red."""
    from acb_skills import egress
    from gateway.studio import packages_store

    from tests.unit.test_user_tool_build import _fake_watcher

    w = repair
    if case == "write_scope":
        _fake_watcher(monkeypatch, w)
        _store_fake(monkeypatch, w, files=v1_files(tool_json=_tool(write_scopes=["crm:write"])))
    elif case == "not_owner":
        w.stored = dataclasses.replace(w.stored, via=packages_store.VIA_INSTALL)
    elif case == "marked":
        w.marked = True
    elif case == "run_marked":
        monkeypatch.setattr(egress, "run_read_outside_text", lambda: True)
    else:
        monkeypatch.setattr(w.engine.settings, "user_tool_inline_orgs", "")
    told = await w.ute.run_tool(f"pkg:{STORED_PKG}", INPUTS_R)
    assert w.ute.RUN_EXIT_CODE in told or told == w.ute.RUN_FAILED_INLINE, told
    _nothing_started(w)


# ── done-when 13: the error text ───────────────────────────────────────────


def _frame_body(task: str) -> str:
    from acb_skills import user_tool_build as ute

    label = re.escape(ute.REPAIR_OUTPUT_LABEL)
    opened = re.search(rf"^<<<{label} ([0-9a-f]{{16}})>>>$", task, re.M)
    assert opened, task[-600:]
    token = opened.group(1)
    closed = re.search(rf"^<<<END {label} {token}>>>$", task, re.M)
    assert closed, task[-600:]
    assert len(re.findall(rf"^<<<{label} {token}>>>$", task, re.M)) == 1, "one frame"
    return task[opened.end():closed.start()].strip("\n")


@pytest.mark.parametrize("part", ["text", "probe", "tmp_order"])
async def test_the_error_text_is_scrubbed_and_framed(
        repair: Any, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, part: str) -> None:
    """Done-when 13 (decision 4).

    *text*: the session text holds at most 4 KB of the output, after
    ``scrub_for_model``, inside the untrusted frame, and no input value. No
    log line and no row holds it.

    *probe*: the repair session runs ``cat /workspace/.run/input.json`` and
    ``ls /workspace/.run/outputs``. No answer holds anything of the failed
    run.

    *tmp_order*: the real broker over ``FakeDocker``. First the
    ``revoke_egress`` of the failed run, then the ``rm`` of its container,
    then the ``run`` of a new container. Only then the first command of the
    repair session.

    Mutations: frame before the scrub, drop the 4 KB cut, drop
    ``build._clean_round()`` from ``_repair_build``, or drop the
    ``revoke_egress`` of ``_revoke`` -> red."""
    if part == "tmp_order":
        await _tmp_order(repair, monkeypatch, tmp_path)
        return
    import structlog

    w = repair
    ute = w.ute
    # The secret sits inside the last 4 KB, so only the scrub hides it.
    w.output = ("head " * 2000) + ("x" * 3500) + f"\nexport ANTHROPIC_API_KEY={SECRET}\n" \
        + ("y" * 1000) + f"\n{TAIL_MARK}\n"
    probes: list[str] = []
    if part == "probe":
        real = w.broker.on_exec

        def on_exec(command: str, env: Any) -> Any:
            from orchestrator import sandbox_broker as sb

            root = w.broker.tool_data
            if command.startswith("cat /workspace/.run/"):
                path = root / command[len("cat /workspace/.run/"):]
                text = path.read_text(encoding="utf-8") if path.exists() else \
                    "cat: No such file or directory"
                return sb.ExecResult(0 if path.exists() else 1, text, len(text), False, 0.1)
            if command.startswith("ls /workspace/.run/"):
                path = root / command[len("ls /workspace/.run/"):]
                text = "\n".join(sorted(p.name for p in path.iterdir())) if path.is_dir() else ""
                return sb.ExecResult(0, text, len(text), False, 0.1)
            return real(command, env)

        w.broker.on_exec = on_exec

        async def script(build: Any) -> None:
            for command in ("cat /workspace/.run/input.json", "ls /workspace/.run/outputs",
                            "ls /workspace/.run"):
                probes.append(await ute._session_command(build, command, 10))
            (build.tool_data / "pkg" / "main.py").write_text(FIXED, encoding="utf-8")
            await build.run_smoke()

        w.script = script
    with structlog.testing.capture_logs() as logs:
        told = await ute.run_tool(f"pkg:{STORED_PKG}", INPUTS_R)
    assert told == _ran(INPUT_MARK), told
    (task,) = w.tasks
    if part == "probe":
        assert len(probes) == 3
        for answer in probes:
            assert str(INPUT_MARK) not in answer, answer
            assert LEFT_FILE not in answer and "input.json" not in answer, answer
        assert "No such file" in probes[0]
        return
    body = _frame_body(task)
    assert len(body.encode("utf-8")) <= ute.REPAIR_OUTPUT_MAX + 64, len(body)
    assert TAIL_MARK in body, "the last part of the output"
    assert "head head" not in body, "only the tail"
    assert SECRET not in task and "Q1w2E3r4" not in task, "scrubbed"
    assert str(INPUT_MARK) not in task, "no input value"
    assert ute.RUN_EXIT_CODE in task and "exit code 1" in task
    assert task.index(body) > task.index("The file main.py"), "the files come first"
    for name in ute.PACKAGE_FILES:
        assert f"The file {name}:" in task
    assert TAIL_MARK not in repr(logs) and SECRET not in repr(logs)
    assert TAIL_MARK not in repr(w.engine.stores.rows)
    repair_lines = [line for line in logs if line["event"] == ute.REPAIR_EVENT]
    assert len(repair_lines) == 1, "one line for each repair"
    assert set(repair_lines[0]) <= {"event", "log_level", "org", "run", "tool", "version",
                                    "signal", "outcome", "wall_ms"}, repair_lines[0]
    assert repair_lines[0]["outcome"] == "repaired"


async def _tmp_order(w: Any, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """The order of the calls that empties ``/tmp`` before the session."""
    from orchestrator import sandbox_broker as sb

    from tests.unit._sandbox_broker_fakes import flag_values
    from tests.unit.test_sandbox_network_grant import EgressDocker

    ute = w.ute
    monkeypatch.setattr(w.engine.settings, "acb_env", "dev")
    runs = {"n": 0}

    class _Docker(EgressDocker):
        async def stream(self, args: Any, *, timeout: float, head: int, tail: int) -> Any:
            argv = list(args)
            self.calls.append(argv)
            if any(ute.RUN_COMMAND in a for a in argv):
                runs["n"] += 1
                self.calls.append(["RUN_COMMAND", str(runs["n"])])
                if runs["n"] == 1:
                    return sb.StreamResult(1, "boom\n", 5, False, "", False)
            return sb.StreamResult(0, "ok\n", 3, False, "", False)

    docker = _Docker()
    broker = sb.SandboxBroker(docker=docker)  # type: ignore[arg-type]
    monkeypatch.setattr(ute, "_broker", lambda: broker)
    real_revoke = broker.revoke_egress

    async def revoke_egress(handle: Any) -> bool:
        docker.calls.append(["REVOKE_EGRESS", "grant" if handle.egress else "none"])
        return await real_revoke(handle)

    monkeypatch.setattr(broker, "revoke_egress", revoke_egress)

    async def script(build: Any) -> None:
        docker.calls.append(["SESSION"])
        await ute._session_command(build, "ls /tmp", 10)

    w.script = script
    try:
        told = await ute.run_tool(f"pkg:{STORED_PKG}", INPUTS_R)
    finally:
        await broker.stop()
    assert told == ute.RUN_FAILED_INLINE, told
    assert len(w.claims) == 1 and w.sessions, "the repair session ran"
    calls = docker.calls
    sandbox_runs = [i for i, c in enumerate(calls)
                    if c[:1] == ["run"] and sb.EGRESS_PROXY_NAME not in c]
    at_run = calls.index(["RUN_COMMAND", "1"])
    # FakeDocker names each sandbox container cid-N, in the order of its runs.
    container = f"cid-{sum(1 for i in sandbox_runs if i < at_run)}"
    revoke = next(i for i, c in enumerate(calls)
                  if i > at_run and c == ["REVOKE_EGRESS", "grant"])
    removed = next(i for i, c in enumerate(calls)
                   if i > revoke and c[:2] == ["rm", "-f"] and container in c)
    started = next(i for i in sandbox_runs if i > removed)
    session = calls.index(["SESSION"])
    first_command = next(i for i, c in enumerate(calls)
                         if i > session and c[:1] == ["exec"] and "ls /tmp" in c)
    assert at_run < revoke < removed < started < session < first_command, calls
    assert not any(c[:1] == ["exec"] and "ls /tmp" in c for c in calls[:session])
    assert any(v.startswith("/tmp") for v in flag_values(calls[started], "--tmpfs")), \
        "a new container gets a new /tmp"
    assert ["RUN_COMMAND", "2"] not in calls[at_run + 1:session]


# ── done-when 16: the one writer of signal ─────────────────────────────────

_RUNS_STORE = "apps/services/gateway/gateway/studio/user_tool_runs.py"
_WRITES_SIGNAL = re.compile(
    r"(?is)\b(?:insert\s+into|update)\s+user_tool_runs\b[^;]*?\bsignal\b")


def _signal_writers(root: Path) -> set[tuple[str, str]]:
    """Each SQL text in apps/ and packages/ that writes ``signal`` of
    ``user_tool_runs``, as (file, name of the constant or ``<inline>``)."""
    found: set[tuple[str, str]] = set()
    for top in ("apps", "packages"):
        base = root / top
        if not base.is_dir():
            continue
        for path in base.rglob("*.py"):
            parts = set(path.relative_to(root).parts)
            if {".venv", "__pycache__", "node_modules", "tests"} & parts:
                continue
            source = path.read_text(encoding="utf-8", errors="replace")
            if "user_tool_runs" not in source or "signal" not in source:
                continue
            tree = ast.parse(source)
            rel = path.relative_to(root).as_posix()
            named: set[int] = set()
            for node in ast.walk(tree):
                if isinstance(node, ast.Assign) and len(node.targets) == 1 \
                        and isinstance(node.targets[0], ast.Name):
                    parts_text = [n.value for n in ast.walk(node.value)
                                  if isinstance(n, ast.Constant) and isinstance(n.value, str)]
                    named.update(id(n) for n in ast.walk(node.value))
                    if _WRITES_SIGNAL.search("".join(parts_text)):
                        found.add((rel, node.targets[0].id))
            for node in ast.walk(tree):
                if (isinstance(node, ast.Constant) and isinstance(node.value, str)
                        and id(node) not in named and _WRITES_SIGNAL.search(node.value)):
                    found.add((rel, "<inline>"))
    return found


def test_only_the_claim_writes_signal(tmp_path: Path) -> None:
    """Done-when 16 (decision 2). Only ``_CLAIM_SQL`` of ``user_tool_runs.py``
    writes ``signal``, only ``claim_repair`` runs it, and only
    ``_repair_build`` calls ``claim_repair``. The INSERT of ``record_run``
    does not name ``signal``.

    Mutation: add ``signal`` to ``_INSERT_SQL``, or write it in another
    module -> red (the twin below)."""
    from gateway.studio import user_tool_runs

    assert _signal_writers(REPO_ROOT) == {(_RUNS_STORE, "_CLAIM_SQL")}
    assert "signal" not in user_tool_runs._INSERT_SQL
    tree = ast.parse((REPO_ROOT / _RUNS_STORE).read_text(encoding="utf-8"))
    users = {fn.name for fn in ast.walk(tree)
             if isinstance(fn, ast.FunctionDef | ast.AsyncFunctionDef)
             and any(isinstance(n, ast.Name) and n.id == "_CLAIM_SQL" for n in ast.walk(fn))}
    assert users == {"claim_repair"}
    engine_src = REPO_ROOT / "packages/acb_skills/acb_skills/user_tool_build.py"
    tree = ast.parse(engine_src.read_text(encoding="utf-8"))
    callers = {fn.name for fn in ast.walk(tree)
               if isinstance(fn, ast.FunctionDef | ast.AsyncFunctionDef)
               and any(isinstance(n, ast.Attribute) and n.attr == "claim_repair"
                       for n in ast.walk(fn))}
    assert callers == {"_repair_build"}
    # The twin: a second writer turns the scan red.
    bad = tmp_path / "apps" / "x.py"
    bad.parent.mkdir(parents=True)
    bad.write_text('Q = "UPDATE user_tool_runs SET signal = :s"  # user_tool_runs\n'
                   'R = ("INSERT INTO user_tool_runs (signal) " "VALUES (:s)")\n',
                   encoding="utf-8")
    assert _signal_writers(tmp_path) == {("apps/x.py", "Q"), ("apps/x.py", "R")}


# ── done-when 17, 17b, 17c and 17d: the entry and the gates ────────────────


async def test_the_repair_checks_the_gate_again(repair: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    """Done-when 17 (decision 6). An org that ``tools_enabled`` refuses
    between the run and the repair gets no card, no claim and no build.

    Mutation: drop ``build_tool_open`` from ``_repair_gates`` -> red."""
    w = repair
    settings = w.engine.settings
    w.on_failed = lambda: monkeypatch.setattr(settings, "user_tool_disabled_orgs", ENGINE_ORG)
    told = await w.ute.run_tool(f"pkg:{STORED_PKG}", INPUTS_R)
    assert told == w.ute.RUN_FAILED_INLINE, told
    _nothing_started(w)


@pytest.mark.parametrize("answer", [False, None])
async def test_the_entry_follows_decision_1(repair: Any, answer: Any) -> None:
    """Done-when 17b (decision 1, option ii). The repair always asks with
    the build card: ``request_confirmation`` with ``responder`` the member,
    ``fenced=True``, ``non_interactive_default="deny"`` and the timeout of
    ``sandbox_approval_timeout_seconds``. The card names the tool, version
    1, the error class and the read scopes, and holds no output of the run.
    A decline or a timeout of the card starts no claim and no build. In the
    source, ``_repair`` starts its build only after its own card and its
    ``is not True`` return.

    Mutations: start with no card, drop the ``is not True`` return, or pass
    ``responder=None`` -> red."""
    from acb_skills import user_tool_build as ute

    w = repair
    w.answers = [answer]
    w.output = f"{TAIL_MARK}\n"
    told = await ute.run_tool(f"pkg:{STORED_PKG}", INPUTS_R)
    assert told == ute.RUN_FAILED_INLINE, told
    (card,) = w.cards
    assert card["responder"] == ENGINE_MEMBER
    assert card["fenced"] is True and card["non_interactive_default"] == "deny"
    assert card["timeout_s"] == 123
    assert card["title"] == ute.REPAIR_CARD_TITLE
    assert "lead-count" in card["context"] and "The version that failed: 1" in card["context"]
    assert ute.RUN_EXIT_CODE in card["context"] and "crm:read" in card["context"]
    assert TAIL_MARK not in repr(card) and str(INPUT_MARK) not in repr(card)
    assert w.claims == [] and _acquired(w) == 1 and w.sessions == []
    assert _failed_row(w)["signal"] is None
    source = (REPO_ROOT / "packages/acb_skills/acb_skills/user_tool_build.py").read_text(
        encoding="utf-8")
    (fn,) = [n for n in ast.walk(ast.parse(source))
             if isinstance(n, ast.AsyncFunctionDef) and n.name == "_repair"]
    assert _starts_after_the_card(fn)
    for mutated in (source.replace("    if answer is not True:\n", "    if answer is False:\n"),
                    source.replace("    answer = await request_confirmation(",
                                   "    await request_confirmation(")):
        assert mutated != source
        (bad,) = [n for n in ast.walk(ast.parse(mutated))
                  if isinstance(n, ast.AsyncFunctionDef) and n.name == "_repair"]
        assert not _starts_after_the_card(bad)


@pytest.mark.parametrize("case", ["pause", "reload", "session_pause"])
async def test_the_repair_checks_the_gates_after_the_card(
        repair: Any, monkeypatch: pytest.MonkeyPatch, case: str) -> None:
    """Done-when 17c (decision 6 steps 3 and 9). The test answers the card
    only after one change to the gates: an admin pauses the package, or a
    reload takes the org out of ``USER_TOOL_INLINE_ORGS``. The member then
    approves. No claim, no build and no run of version 2 follow, and nothing
    persists. A pause during the build session stops the repair before
    ``first_run``, with the same result.

    Mutations: drop the gate check after the card, or the one after the
    session -> red."""
    w = repair
    settings = w.engine.settings
    if case == "pause":
        w.on_card = lambda: setattr(w, "stored", dataclasses.replace(w.stored, paused=True))
    elif case == "reload":
        w.on_card = lambda: monkeypatch.setattr(settings, "user_tool_inline_orgs", "")
    else:
        async def script(build: Any) -> None:
            (build.tool_data / "pkg" / "main.py").write_text(FIXED, encoding="utf-8")
            await build.run_smoke()
            w.stored = dataclasses.replace(w.stored, paused=True)

        w.script = script
    told = await w.ute.run_tool(f"pkg:{STORED_PKG}", INPUTS_R)
    assert told == w.ute.RUN_FAILED_INLINE, told
    assert len(w.cards) == 1 and w.repairs == []
    mains = [m for m, _given in w.run_inputs]
    if case == "session_pause":
        assert len(w.claims) == 1 and mains == [BROKEN, FIXED], "no first run of version 2"
        assert [r["outcome"] for r in _rows(w, "run")] == ["failed"]
    else:
        assert w.claims == [] and _acquired(w) == 1 and mains == [BROKEN]


async def test_only_the_member_answers_the_repair_card(repair: Any,
                                                        monkeypatch: pytest.MonkeyPatch) -> None:
    """Done-when 17d (decision 1). The real ``request_confirmation`` binds
    the member of the run. An APPROVE from another member of the session is
    a reject: no claim and no build. The same APPROVE from the member starts
    the repair.

    Mutation: pass ``responder=None`` to the card -> red."""
    from orchestrator import executor

    w = repair
    monkeypatch.setattr(_ask_tools, "request_confirmation", _REAL_CONFIRM)

    async def drive(responder: str) -> tuple[str, list[dict[str, Any]]]:
        queue: asyncio.Queue = asyncio.Queue()
        token = executor._active_run_queue.set(queue)
        try:
            call = asyncio.ensure_future(w.ute.run_tool(f"pkg:{STORED_PKG}", INPUTS_R))
            closed: list[dict[str, Any]] = []
            while not call.done():
                try:
                    event = await asyncio.wait_for(queue.get(), timeout=0.05)
                except TimeoutError:
                    continue
                value = event.get("value") or {}
                if event.get("name") == "confirmation_requested":
                    rid = value["request_id"]
                    assert executor.resolve_user_input(
                        rid, "APPROVE", was_freeform=False,
                        thread_id=executor._pending_user_input.owner_of(rid),
                        responder=responder)
                elif event.get("name") == "confirmation_resolved":
                    closed.append(value)
            return await asyncio.wait_for(call, timeout=30), closed
        finally:
            executor._active_run_queue.reset(token)

    told, closed = await drive("other@example.com")
    assert told == w.ute.RUN_FAILED_INLINE, told
    assert closed and closed[-1]["answer"] == "REJECT", closed
    assert w.claims == [] and _acquired(w) == 1
    told, _closed = await drive(ENGINE_MEMBER)
    assert told == _ran(INPUT_MARK), told
    assert len(w.claims) == 1


# ── the whole flow, kept small ─────────────────────────────────────────────


@pytest.mark.parametrize("path", ["repaired", "declined"])
async def test_the_repair_build_is_one_quiet_step(repair: Any, path: str) -> None:
    """§12.11 decisions 3 and 4, for the repair (review note). The inline run
    is one quiet step. The repair build after it is one more, as the inline
    build of ``build_tool`` is. A declined card starts no build, so it adds
    no quiet step. No ``progress`` line holds a word of the repair.

    Mutation: drop ``progress_notice.quiet_step()`` from ``_repair`` -> red."""
    from acb_skills import progress_notice as pn

    from tests.unit.test_user_tool_progress_line import _bound, _RunQueue

    w = repair
    if path == "declined":
        w.answers = [False]
    with _bound(_RunQueue()) as queue:
        told = await w.ute.run_tool(f"pkg:{STORED_PKG}", INPUTS_R)
        await asyncio.sleep(0)
    pairs = 2 if path == "repaired" else 1
    assert queue.quiet() == [{"on": True}, {"on": False}] * pairs, queue.seen
    assert all(not (e.get("value") or {}).get("text") for e in queue.lines()), queue.lines()
    want = _ran(INPUT_MARK) if path == "repaired" else w.ute.RUN_FAILED_INLINE
    assert told == want, told
    assert pn.QUIET_EVENT == "quiet_step"


async def test_the_rows_of_a_repair_on_the_fake_store(repair: Any) -> None:
    """The fake half of done-when 8 (the R8 half is
    ``test_user_tool_repair_r8.py::test_the_rows_of_a_repair``). The failed
    run row holds its signal, and each row of the repair build names the
    failed run in ``repair_of``.

    Mutation: drop ``repair_of`` from ``_write_row`` -> red."""
    w = repair
    await w.ute.run_tool(f"pkg:{STORED_PKG}", INPUTS_R)
    failed = _failed_row(w)
    assert failed["signal"] == "exit_code" and "repair_of" not in failed
    built = [r for r in w.engine.stores.rows if r is not failed]
    assert sorted(r["phase"] for r in built) == ["build", "run", "smoke"]
    assert all(r["repair_of"] == failed["id"] for r in built), built
    assert all(r["member"] == ENGINE_MEMBER and r["org"] == ENGINE_ORG for r in built)


async def test_a_second_failure_in_the_run_shows_no_card(repair: Any) -> None:
    """Decision 2, read before the card (review P2). After one claimed
    repair in an agent run, version 2 of the same tool fails too. The gates
    read ``repair_claimed`` before the card, so no second card shows, no
    claim runs and no sandbox starts. The answer is the failed answer.

    Mutation: drop the ``repair_claimed`` read from ``_repair_gates`` -> red."""
    from gateway.studio import packages_store

    w = repair
    assert await w.ute.run_tool(f"pkg:{STORED_PKG}", INPUTS_R) == _ran(INPUT_MARK)
    assert len(w.cards) == 1 and len(w.claims) == 1 and _acquired(w) == 2
    files = v1_files()
    w.stored = dataclasses.replace(w.stored, files=files,
                                   files_sha256=packages_store.check_files(files)[1])
    w.answers = [True]
    told = await w.ute.run_tool(f"pkg:{STORED_PKG}", INPUTS_R)
    assert told == w.ute.RUN_FAILED_INLINE, told
    assert len(w.cards) == 1, "no second card"
    assert len(w.claims) == 1 and _acquired(w) == 3, "only the run took a sandbox"
    assert len(_rows(w, "build")) == 1 and len(w.repairs) == 1


async def test_a_lost_claim_writes_no_build_row(repair: Any) -> None:
    """Done-when 7, the fake half. A claim that gets no row ends the repair
    inside the build block. The build writes no ``build`` row, no session
    starts, and nothing persists.

    Mutation: write the build row of an unclaimed build -> red."""
    w = repair
    w.claim_answer = False
    told = await w.ute.run_tool(f"pkg:{STORED_PKG}", INPUTS_R)
    assert told == w.ute.RUN_FAILED_INLINE, told
    assert len(w.claims) == 1 and w.sessions == [] and w.repairs == []
    assert _rows(w, "build") == [] and _rows(w, "smoke") == []



# ── SBX-12b1 (task 4888): the repair of a tool that writes ─────────────────
#
# Spec: ``agent_sandbox.md`` §12.12, "SBX-12b1", done-when D1 to D6. The
# owner chose q1a and q4a on 2026-12-10. The failed run of version 1 holds
# the write scope ``crm:write``. A fake watcher fills the watch report as the
# real watcher does: the label from the card, the status from the result.

WRITE_SCOPES = ["crm:write"]
LABEL_PATCH = "PATCH /crm/leads/{record_id}"
LABEL_NOTE = "POST /crm/leads/{record_id}/activities"
CARD_ID = "c" * 32


def _row_result(row_id: str, status: int, label: str, code: str | None = None,
                card: str = CARD_ID) -> Any:
    from acb_skills import sandbox_held

    return sandbox_held.RowResult(card_id=card, row_id=row_id, status=status, code=code,
                                  label=label)


def _write_card(report: Any, rows: list[Any], *, card: str = CARD_ID, decision: str = "approved",
                done: bool = True, drop_rows: tuple[str, ...] = ()) -> None:
    """One shown card in *report*, as ``watch_held`` leaves it: the card id,
    the labels of its rows, the decision and, when *done*, the rows of its
    result. *drop_rows* names rows of the card that the result did not name."""
    report.shown += 1
    report.cards.append(card)
    report.labels[card] = {r.row_id: r.label for r in rows}
    if decision == "approved":
        report.approved += 1
    elif decision == "refused":
        report.refused += 1
    elif decision == "act_failed":
        report.act_failed += 1
        report.cards_stopped = True
    if done:
        report.done.add(card)
        report.rows.extend(r for r in rows if r.row_id not in drop_rows)


def _write_world(w: Any, monkeypatch: pytest.MonkeyPatch, fill: Any = None, *,
                 setting: bool = True) -> Any:
    """``repair`` for a tool that writes: ``user_tool_repair_writes`` is
    *setting*, version 1 holds ``crm:write``, and the watcher of the run
    calls *fill(report)* before it ends. It gives the list of the reports."""
    from acb_skills import sandbox_held

    monkeypatch.setattr(w.engine.settings, "user_tool_repair_writes", setting, raising=False)
    _store_fake(monkeypatch, w, files=v1_files(tool_json=_tool(write_scopes=WRITE_SCOPES)))
    reports: list[Any] = []

    async def watch_held(run_id: str, thread_id: str, *, stop: asyncio.Event,
                         poll_s: float | None = None, report: Any = None) -> Any:
        report = sandbox_held.WatchReport() if report is None else report
        reports.append(report)
        if fill is not None:
            fill(report)
        await stop.wait()
        return report

    monkeypatch.setattr(sandbox_held, "watch_held", watch_held)
    return reports


def _landed_two(report: Any) -> None:
    _write_card(report, [_row_result("row-0", 200, LABEL_PATCH),
                         _row_result("row-1", 201, LABEL_NOTE)])


def _v1_tool_json() -> str:
    return v1_files(tool_json=_tool(write_scopes=WRITE_SCOPES))["tool.json"]


async def test_a_write_repair_keeps_the_write_scopes(
        repair: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    """SBX-12b1 D1. A tool that writes gets one repair when the setting is on.
    The build holds ``approved_writes`` = the stored write scopes of version
    1, and the first message of the session lists them with their routes.
    Version 2 stores the ``tool.json`` of version 1 byte for byte, and the
    live version moves to 2.

    Mutation: pass no ``approved_writes`` to ``start_build``, or list no
    scope in ``_repair_task`` -> red."""
    w = repair
    _write_world(w, monkeypatch, _landed_two)
    seen: list[Any] = []

    async def script(build: Any) -> None:
        seen.append(build.approved_writes)
        (build.tool_data / "pkg" / "main.py").write_text(FIXED, encoding="utf-8")
        smoke = await build.run_smoke()
        assert smoke.passed, smoke

    w.script = script
    told = await w.ute.run_tool(f"pkg:{STORED_PKG}", INPUTS_R)
    assert told.startswith("The tool was repaired.") and "Version 2 of the package" in told
    assert seen == [frozenset(WRITE_SCOPES)]
    (stored,) = w.repairs
    assert stored["files"]["tool.json"] == _v1_tool_json()
    assert w.stored.version == 2 and w.stored.files["tool.json"] == _v1_tool_json()
    (task,) = w.tasks
    assert "The approved write scopes: crm:write" in task
    assert f"- {LABEL_PATCH.split()[0]} /crm/leads/{{record_id}} (crm:write)" in task


@pytest.mark.parametrize("change", ["widen", "narrow"])
async def test_a_write_repair_cannot_widen_or_narrow(
        repair: Any, monkeypatch: pytest.MonkeyPatch, change: str) -> None:
    """SBX-12b1 D1. A ``tool.json`` that adds a write scope fails the smoke
    round with ``package_write_scope``. A ``tool.json`` that drops the write
    scope passes its rounds and then fails the repair on the contract. In
    both cases version 1 stays live and nothing persists.

    Mutation: approve each write scope of the door in the repair build, or
    drop ``tool.json`` from ``REPAIR_KEPT_FILES`` -> red."""
    w = repair
    _write_world(w, monkeypatch, _landed_two)
    scopes = [*WRITE_SCOPES, "projects:write"] if change == "widen" else []
    changed = json.dumps(json.loads(_v1_tool_json()) | {"write_scopes": scopes})

    async def script(build: Any) -> None:
        (build.tool_data / "pkg" / "main.py").write_text(FIXED, encoding="utf-8")
        (build.tool_data / "pkg" / "tool.json").write_text(changed, encoding="utf-8")
        await build.run_smoke()

    w.script = script
    told = await w.ute.run_tool(f"pkg:{STORED_PKG}", INPUTS_R)
    assert told == w.ute.RUN_FAILED_INLINE, told
    assert w.repairs == [] and w.stored.version == 1
    (smoke,) = _rows(w, "smoke")
    if change == "widen":
        assert smoke["outcome"] != "succeeded"
        assert smoke["error_class"] == w.ute.WRITE_SCOPE == "package_write_scope"
    else:
        assert smoke["outcome"] == "succeeded", "the narrower contract passed its round"
        assert [r["outcome"] for r in _rows(w, "run")] == ["failed", "succeeded"]


async def test_a_write_repair_makes_no_write(
        repair: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    """SBX-12b1 D2. The smoke round and the first run of version 2 mint no
    write scope, no app id and no version. So no held record exists, no card
    shows, and a dry write counts. The only card of the whole call is the
    repair card, and no watcher starts for the repair build.

    Mutation: give the repair build a version or a write scope in a mint,
    or let it start a watcher -> red."""
    w = repair
    reports = _write_world(w, monkeypatch, _landed_two)
    told = await w.ute.run_tool(f"pkg:{STORED_PKG}", INPUTS_R)
    assert told.startswith("The tool was repaired."), told
    mints = w.engine.stores.mints
    assert [m["phase"] for m in mints] == ["run", "smoke", "run"]
    assert tuple(mints[0]["write_scopes"]) == tuple(WRITE_SCOPES), "version 1 asked for its writes"
    for mint in mints[1:]:
        assert tuple(mint["write_scopes"]) == ()
        assert mint.get("app_id") is None and mint.get("version") is None
    assert len(reports) == 1, "one watcher: the run of version 1, and none for the repair"
    assert len(w.cards) == 1 and w.cards[0]["title"] == w.ute.REPAIR_CARD_TITLE


@pytest.mark.parametrize("case", [
    "refused_card", "expired_card", "act_failed", "cards_stopped", "row_not_ticked",
    "row_timed_out", "row_not_2xx", "no_result", "row_not_named", "no_report",
    "row_repeated", "row_not_offered", "card_no_rows", "rows_but_card_not_done"])
async def test_no_write_repair_after_a_refused_or_unknown_write(
        repair: Any, monkeypatch: pytest.MonkeyPatch, case: str) -> None:
    """SBX-12b1 D5. The check FAILS CLOSED, before the card and the claim.
    A refused or expired card, an act that the gateway did not take, stopped
    cards, a row that the member did not tick, a row that timed out, a row
    with a status that is not 2xx, a shown card with no result, a row that
    the result did not name, and no report at all give no repair.

    The result rows of a card must also be exactly the rows that the card
    offered. A repeated row, a row that the card did not offer and a card with
    no row give no repair, so the landed list never counts a write twice and
    never holds an invented write. A card that is not done gives no repair,
    even when its rows are all 2xx.

    Mutation: drop ``_writes_settled`` from ``_repair_signal``, read an
    unknown as settled, compare no row set, or drop the ``done`` clause -> red."""
    from acb_skills import sandbox_held

    w = repair
    refused = _row_result("row-0", 403, LABEL_PATCH, "sandbox_write_refused")
    timed = _row_result("row-0", 403, LABEL_PATCH, "sandbox_approval_timeout")
    landed = _row_result("row-1", 201, LABEL_NOTE)

    def fill(report: Any) -> None:
        {
            "refused_card": lambda: _write_card(report, [refused], decision="refused"),
            "expired_card": lambda: _write_card(report, [timed], decision="refused"),
            "act_failed": lambda: _write_card(report, [landed], decision="act_failed"),
            "cards_stopped": lambda: (_write_card(report, [landed]),
                                      setattr(report, "cards_stopped", True)),
            "row_not_ticked": lambda: _write_card(report, [landed, refused]),
            "row_timed_out": lambda: _write_card(report, [landed, timed]),
            "row_not_2xx": lambda: _write_card(report, [
                _row_result("row-0", 500, LABEL_PATCH, "door_failed")]),
            "no_result": lambda: _write_card(report, [landed], done=False),
            "row_not_named": lambda: _write_card(report, [landed, _row_result(
                "row-2", 201, LABEL_PATCH)], drop_rows=("row-2",)),
            "no_report": lambda: None,
            "row_repeated": lambda: (_write_card(report, [landed]),
                                     report.rows.append(landed)),
            "row_not_offered": lambda: (_write_card(report, [landed]), report.rows.append(
                _row_result("row-9", 201, LABEL_PATCH))),
            "card_no_rows": lambda: _write_card(report, []),
            "rows_but_card_not_done": lambda: (
                _write_card(report, [landed]), report.done.discard(CARD_ID)),
        }[case]()

    _write_world(w, monkeypatch, fill)
    if case == "no_report":
        async def no_report(watcher: Any, stop: Any, report: Any) -> Any:
            stop.set()
            watcher.cancel()
            return None

        monkeypatch.setattr(w.ute.ToolBuild, "_end_watch", staticmethod(no_report))
    told = await w.ute.run_tool(f"pkg:{STORED_PKG}", INPUTS_R)
    stopped = case in ("act_failed", "cards_stopped")
    # Stopped cards add the fixed line of §12.6 decision 9 after the answer.
    assert told == w.ute.RUN_FAILED_INLINE + (
        " " + sandbox_held.ACT_FAILED_LINE if stopped else ""), told
    _nothing_started(w)


@pytest.mark.parametrize("case", ["no_card", "landed_rows", "landed_two_cards"])
async def test_a_settled_write_run_gets_its_repair(
        repair: Any, monkeypatch: pytest.MonkeyPatch, case: str) -> None:
    """SBX-12b1 D5, the control. A failed run that showed no card, or whose
    rows are all 2xx, gets its repair.

    Mutation: refuse a run with no card, or with more than one card -> red."""
    w = repair

    def fill(report: Any) -> None:
        if case == "landed_rows":
            _landed_two(report)
        if case == "landed_two_cards":
            _write_card(report, [_row_result("row-0", 200, LABEL_PATCH, card="a" * 32)],
                        card="a" * 32)
            _write_card(report, [_row_result("row-0", 201, LABEL_NOTE, card="b" * 32)],
                        card="b" * 32)

    _write_world(w, monkeypatch, fill)
    told = await w.ute.run_tool(f"pkg:{STORED_PKG}", INPUTS_R)
    assert told.startswith("The tool was repaired."), told
    assert len(w.claims) == 1 and len(w.repairs) == 1


async def test_the_write_repair_card_names_the_landed_writes(
        repair: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    """SBX-12b1 D3. The card of a tool that writes shows the read scopes and
    the write scopes, fenced, and names each write of the failed run that
    landed, with its label, fenced. Its text says that the write scopes do
    not change and that version 2 makes no write during the repair. The card
    of a tool that only reads keeps its text and shows no write line.

    Mutation: leave the landed list out of ``_repair_card``, or use the read
    text for a tool that writes -> red."""
    from acb_common.tool_refusals import data

    w = repair
    ute = w.ute
    _write_world(w, monkeypatch, _landed_two)
    await ute.run_tool(f"pkg:{STORED_PKG}", INPUTS_R)
    (card,) = w.cards
    context = card["context"]
    assert "Write scopes, which do not change:" in context
    assert f"- {data('crm:write')}" in context and f"- {data('crm:read')}" in context
    assert "Writes of the failed run that landed:" in context
    assert f"- {data(LABEL_PATCH)}" in context and f"- {data(LABEL_NOTE)}" in context
    assert ute.REPAIR_CARD_SANDBOX_WRITES in context and ute.REPAIR_CARD_SANDBOX not in context
    assert "makes no write" in ute.REPAIR_CARD_SANDBOX_WRITES
    assert "write scopes of the tool do not change" in ute.REPAIR_CARD_SANDBOX_WRITES
    assert data("crm:write") in card["detail"]
    assert card["fenced"] is True and card["responder"] == ENGINE_MEMBER


async def test_the_write_repair_card_with_no_landed_write_and_many(
        repair: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    """SBX-12b1 D3. A failed run with no card gives a card that says no write
    landed. A run with more landed writes than ``REPAIR_LANDED_MAX`` gives a
    card with that many labels and a count of the rest.

    Mutation: drop the cap, or the line for no landed write -> red."""
    from acb_common.tool_refusals import data

    w = repair
    ute = w.ute
    _write_world(w, monkeypatch, None)
    await ute.run_tool(f"pkg:{STORED_PKG}", INPUTS_R)
    assert "No write of the failed run landed." in w.cards[0]["context"]
    assert "Writes of the failed run that landed:" not in w.cards[0]["context"]
    many = ute.REPAIR_LANDED_MAX + 3
    labels = tuple(f"POST /crm/leads/{{record_id}}/n{i}" for i in range(many))
    copy = SimpleNamespace(
        package=SimpleNamespace(read_scopes=("crm:read",), write_scopes=("crm:write",),
                                lock_lines=0),
        files={})
    _title, _detail, context = ute._repair_card(copy, STORED_PKG, 1, "run_exit_code", labels)
    lines = [ln for ln in context.splitlines() if ln.startswith("- ")]
    assert f"- {data(labels[ute.REPAIR_LANDED_MAX - 1])}" in lines
    assert f"- {data(labels[ute.REPAIR_LANDED_MAX])}" not in lines
    assert "- and 3 more" in lines


async def test_a_write_repair_answer_says_no_write_was_made(
        repair: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    """SBX-12b1 D4. After a repair of a tool that writes, the answer is the
    fixed text ``REPAIRED_WRITES``. It names version 2, says that no write was
    made, tells the model to call ``run_tool`` with the ``pkg:`` id, and names
    the writes that landed with their labels, fenced. The text stays out of
    ``INLINE_TEXTS`` (SBX-F28): the tuple keeps 7 texts. A tool that only
    reads keeps ``RAN_INLINE``.

    Mutation: answer ``RAN_INLINE`` for a tool that writes, or add the text to
    ``INLINE_TEXTS`` -> red."""
    from acb_common.tool_refusals import data

    w = repair
    ute = w.ute
    _write_world(w, monkeypatch, _landed_two)
    told = await ute.run_tool(f"pkg:{STORED_PKG}", INPUTS_R)
    landed = ute.REPAIR_LANDED.format(
        labels=f"{data(LABEL_PATCH)}, {data(LABEL_NOTE)}")
    assert told == ute.REPAIRED_WRITES.format(
        version=2, package=STORED_PKG, result=ute._result_text({"pages": INPUT_MARK}),
        landed=landed)
    assert "Version 2 of the package" in told and "no write was made" in told
    assert f"call run_tool with the package id pkg:{STORED_PKG}" in told
    assert data(LABEL_PATCH) in told and data(LABEL_NOTE) in told
    assert told.index("Tell the member") < told.index("call run_tool"), "tell first"
    assert "A new run of the tool writes again" in told
    assert told.endswith(ute._result_text({"pages": INPUT_MARK})), "the result ends the text"
    assert ute.REPAIRED_WRITES not in ute.INLINE_TEXTS and told != ute.RAN_INLINE
    assert len(ute.INLINE_TEXTS) == 7


async def test_a_write_repair_answer_with_no_landed_write(
        repair: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    """SBX-12b1 D4. A failed run that showed no card made no write, and the
    answer says so.

    Mutation: name a write that did not land -> red."""
    w = repair
    _write_world(w, monkeypatch, None)
    told = await w.ute.run_tool(f"pkg:{STORED_PKG}", INPUTS_R)
    assert w.ute.REPAIR_LANDED_NONE in told and "no write was made" in told, told


@pytest.mark.parametrize("value, want", [
    (True, True), (False, False), (1, False), ("true", False), ("yes", False), (None, False)])
def test_the_write_repair_setting_reads_as_off_unless_true(
        engine: Any, monkeypatch: pytest.MonkeyPatch, value: Any, want: bool) -> None:  # noqa: F811
    """SBX-12b1 D6. ``user_tool_repair_writes`` is a platform setting and its
    default is False. Only the value True reads as on. Any other value reads
    as off.

    Mutation: read a truthy value as on, or default the field to True -> red."""
    from acb_common.settings import Settings

    assert Settings.model_fields["user_tool_repair_writes"].default is False
    monkeypatch.setattr(engine.settings, "user_tool_repair_writes", value, raising=False)
    assert engine.ute._repair_writes_on() is want


@pytest.mark.parametrize("when", ["before_the_run", "while_the_card_waits"])
async def test_a_write_repair_follows_the_setting(
        repair: Any, monkeypatch: pytest.MonkeyPatch, when: str) -> None:
    """SBX-12b1 D6. With ``user_tool_repair_writes`` off, a tool that writes
    gets no repair, even when its report is clean. A change of the setting
    while the repair card waits stops the repair before the claim. (A change
    needs a restart in production, so this holds inside one process.)

    Mutation: drop the check from ``_repair_gates`` -> red. The early return
    of ``_repair`` is a second layer. Removing it alone stays green, because
    ``_repair_gates`` refuses next, before the card."""
    w = repair
    _write_world(w, monkeypatch, _landed_two, setting=when == "while_the_card_waits")
    if when == "while_the_card_waits":
        w.on_card = lambda: monkeypatch.setattr(
            w.engine.settings, "user_tool_repair_writes", False, raising=False)
    told = await w.ute.run_tool(f"pkg:{STORED_PKG}", INPUTS_R)
    assert told == w.ute.RUN_FAILED_INLINE, told
    assert w.claims == [] and w.repairs == [] and w.sessions == []
    assert len(w.cards) == (1 if when == "while_the_card_waits" else 0)
    assert _acquired(w) == 1


# ── SBX-12c (task 4889): the repair of a tool of another member ────────────
#
# Spec: ``agent_sandbox.md`` §12.12, "SBX-12c", done-when D1 and D9. The owner
# chose q1a, q2a, q3a, q4a and q5a on 2026-12-10 (answer f65387c5). The member
# of the run reaches version 1 of a tool of another member by an install
# (``VIA_INSTALL``) or by their own pin (``VIA_PIN``). The fake store gives
# that ``via``, and ``persist_member_repair`` is a fake that keeps the checks
# of its locked reads. The real SQL is in ``test_user_tool_repair_r8.py``.


def _fake_member_persist(w: Any) -> Any:
    """``persist_member_repair`` with the checks of its locked reads on
    ``w.stored``. A written version becomes the pin of the member."""
    from gateway.studio import packages_store

    async def persist_member_repair(db: Any, member: str, package_id: str, *, base_version: int,
                                    base_sha256: str, base_via: str, files: Any, catalog: Any,
                                    gates: Any, repair_of: str) -> Any:
        w.member_repairs.append({
            "org": getattr(db, "org", None), "member": member, "package_id": package_id,
            "base_version": base_version, "base_sha256": base_sha256, "base_via": base_via,
            "files": dict(files), "repair_of": repair_of})
        if w.at_member_persist is not None:
            w.at_member_persist()
        cur = w.stored
        if (cur.paused or cur.version != base_version or cur.files_sha256 != base_sha256
                or cur.via != base_via or gates() is not True):
            raise packages_store.ToolPersistRefused("refused")
        w.stored = dataclasses.replace(
            cur, version=base_version + 1, files=dict(files), via=packages_store.VIA_PIN,
            files_sha256=packages_store.check_files(dict(files))[1])
        return SimpleNamespace(package_id=package_id, version=base_version + 1)

    return persist_member_repair


def _member_world(w: Any, monkeypatch: pytest.MonkeyPatch, *, others: bool = True,
                  via: str = "install") -> Any:
    """``repair`` for a member who is not the owner: the stored version
    reaches the member by *via*, ``user_tool_repair_others`` is *others*, and
    ``persist_member_repair`` is the fake above."""
    from gateway.studio import packages_store

    monkeypatch.setattr(w.engine.settings, "user_tool_repair_others", others, raising=False)
    w.stored = dataclasses.replace(w.stored, via=via)
    w.member_repairs, w.at_member_persist = [], None
    w.pin_row, w.pin_row_reads = False, []

    async def pin_row_exists(db: Any, member: str, package_id: str) -> bool:
        w.pin_row_reads.append((member, package_id))
        return bool(w.pin_row)

    monkeypatch.setattr(packages_store, "member_pin_row_exists", pin_row_exists)
    monkeypatch.setattr(packages_store, "persist_member_repair", _fake_member_persist(w))
    return w


@pytest.mark.parametrize("value, want", [
    (True, True), (False, False), (1, False), ("true", False), ("yes", False), (None, False)])
def test_the_member_repair_setting_reads_as_off_unless_true(
        engine: Any, monkeypatch: pytest.MonkeyPatch, value: Any, want: bool) -> None:  # noqa: F811
    """SBX-12c D1 (q3a). ``user_tool_repair_others`` is a platform setting and
    its default is False. Only the value True reads as on.

    Mutation: read a truthy value as on, or default the field to True -> red."""
    from acb_common.settings import Settings

    assert Settings.model_fields["user_tool_repair_others"].default is False
    monkeypatch.setattr(engine.settings, "user_tool_repair_others", value, raising=False)
    assert engine.ute._repair_others_on() is want


@pytest.mark.parametrize("via", ["install", "pin"])
@pytest.mark.parametrize("others", [False, True])
async def test_a_member_repair_follows_the_setting(
        repair: Any, monkeypatch: pytest.MonkeyPatch, via: str, others: bool) -> None:
    """SBX-12c D1. A member who reaches version 1 by an install or by their
    own pin gets one repair only while ``user_tool_repair_others`` is on, and
    it is off by default. With it off, the run fails as before: no card, no
    claim, no build and no persist. With it on, the card names the way, the
    persist is ``persist_member_repair`` with the ``via`` of the first read,
    and the owner path ``persist_repair`` never runs. Version 2 is then the
    pin of the member, so the member runs it by ``VIA_PIN``.

    Mutation: drop the setting from ``_live_refusal``, call ``persist_repair``
    for a member, or pass no ``via`` to the store -> red."""
    w = _member_world(repair, monkeypatch, others=others, via=via)
    told = await w.ute.run_tool(f"pkg:{STORED_PKG}", INPUTS_R)
    if not others:
        assert told == w.ute.RUN_FAILED_INLINE, told
        _nothing_started(w)
        assert w.member_repairs == []
        return
    assert told == w.ute.REPAIRED_FOR_MEMBER.format(
        version=2, package=STORED_PKG, result=w.ute._result_text({"pages": INPUT_MARK})), told
    (call,) = w.member_repairs
    assert (call["base_via"], call["base_version"], call["member"]) == (via, 1, ENGINE_MEMBER)
    assert call["org"] == ENGINE_ORG and call["repair_of"] == _failed_row(w)["id"]
    assert w.repairs == [], "the owner path never runs for a member"
    assert w.stored.version == 2 and w.stored.via == "pin"
    assert w.claims[0]["signal"] == "exit_code"


async def test_the_owner_path_keeps_its_answer(repair: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    """SBX-12c D1, the control. The owner of the tool gets the old repair
    with the setting on: ``persist_repair``, the card of the owner and the
    inline answer. ``persist_member_repair`` never runs.

    Mutation: use the member path for each caller -> red."""
    w = _member_world(repair, monkeypatch, others=True, via="owner")
    told = await w.ute.run_tool(f"pkg:{STORED_PKG}", INPUTS_R)
    assert told == _ran(INPUTS_R["n"]), told
    assert len(w.repairs) == 1 and w.member_repairs == []
    assert w.ute.REPAIR_CARD_SANDBOX in w.cards[0]["context"]
    assert w.ute.REPAIR_CARD_SANDBOX_MEMBER not in w.cards[0]["context"]


async def test_the_member_persist_reads_the_setting_again(
        repair: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    """SBX-12c D1 (q3a). The setting flips to off after the last gate of the
    build and before the persist. The ``gates`` callable that the store runs
    under the row lock reads it again, so the store refuses and no version
    is stored.

    Mutation: drop ``_repair_others_on()`` from ``member_gates`` -> red."""
    w = _member_world(repair, monkeypatch, others=True)
    w.at_member_persist = lambda: monkeypatch.setattr(
        w.engine.settings, "user_tool_repair_others", False, raising=False)
    told = await w.ute.run_tool(f"pkg:{STORED_PKG}", INPUTS_R)
    assert told == w.ute.RUN_FAILED_INLINE, told
    assert len(w.member_repairs) == 1 and w.stored.version == 1


async def test_a_pin_that_moved_stops_the_member_repair(
        repair: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    """SBX-12c D1. The way of the member changes while the card waits (the pin
    was retired, so the member now runs an install). The gate after the card
    reads ``via_moved`` and starts no claim.

    Mutation: drop ``expect_via`` from the gate after the card -> red."""
    from gateway.studio import packages_store

    w = _member_world(repair, monkeypatch, others=True, via="pin")
    w.on_card = lambda: setattr(
        w, "stored", dataclasses.replace(w.stored, via=packages_store.VIA_INSTALL))
    told = await w.ute.run_tool(f"pkg:{STORED_PKG}", INPUTS_R)
    assert told == w.ute.RUN_FAILED_INLINE, told
    assert len(w.cards) == 1 and w.claims == [] and w.member_repairs == []


async def test_a_dormant_pin_stops_the_member_repair_before_the_card(
        repair: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    """SBX-12c P2-1. A member who runs an install, and who holds a private
    install row that the read does not list (it is paused, archived or ended),
    gets ``pin_not_active`` from the gate, BEFORE the card: no card, no claim,
    no build and no persist. A pin that is active but retired by a newer
    approved install (``pin_version`` is set) gets the repair. A member with
    no private row gets it too.

    Mutation: drop the dormant check from ``_repair_gates`` -> red."""
    w = _member_world(repair, monkeypatch, others=True, via="install")
    w.pin_row = True
    told = await w.ute.run_tool(f"pkg:{STORED_PKG}", INPUTS_R)
    assert told == w.ute.RUN_FAILED_INLINE, told
    _nothing_started(w)
    assert w.member_repairs == [] and w.pin_row_reads, "the gate read the pin row"
    code, via = await w.ute._repair_gates(ENGINE_ORG, ENGINE_MEMBER, STORED_PKG, 1,
                                          w.stored.files_sha256)
    assert (code, via) == ("pin_not_active", "install")
    w.stored = dataclasses.replace(w.stored, pin_version=2)
    assert (await w.ute._repair_gates(ENGINE_ORG, ENGINE_MEMBER, STORED_PKG, 1,
                                      w.stored.files_sha256))[0] is None
    w.stored, w.pin_row = dataclasses.replace(w.stored, pin_version=None), False
    assert (await w.ute._repair_gates(ENGINE_ORG, ENGINE_MEMBER, STORED_PKG, 1,
                                      w.stored.files_sha256))[0] is None


@pytest.mark.parametrize("via", ["install", "pin"])
async def test_no_member_repair_of_a_write_tool(
        repair: Any, monkeypatch: pytest.MonkeyPatch, via: str) -> None:
    """SBX-12c D1 (q4a). A version with a write scope gets no member repair,
    also with ``user_tool_repair_writes`` on and ``user_tool_repair_others``
    on. The gate refuses with ``not_owner_writes``, before the card. The run
    fails as before. The control is the owner of the same tool, who gets the
    repair of SBX-12b1.

    Mutation: drop the write check from ``_live_refusal`` -> red."""
    w = repair
    reports = _write_world(w, monkeypatch, _landed_two)
    _member_world(w, monkeypatch, others=True, via=via)
    told = await w.ute.run_tool(f"pkg:{STORED_PKG}", INPUTS_R)
    assert told == w.ute.RUN_FAILED_INLINE, told
    assert reports, "the watcher ran, so the report was settled and the gate decided"
    _nothing_started(w)
    assert w.member_repairs == []
    w2 = _member_world(w, monkeypatch, others=True, via="owner")
    again = await w2.ute.run_tool(f"pkg:{STORED_PKG}", INPUTS_R)
    assert again.startswith("The tool was repaired."), again


async def test_the_member_repair_card_and_answer(
        repair: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    """SBX-12c D9 (q2a). The card names the tool, version 1, the error class
    and the read scopes, fenced. Its text says that the tool belongs to
    another member, that version 2 runs for this member only, that the other
    members keep their version, and that the owner of the tool can read the
    new version. The answer is ``REPAIRED_FOR_MEMBER``: it names version 2 and
    the package, says that the other members keep their version, and ends
    with the result as data. Both texts stay out of ``INLINE_TEXTS`` (SBX-F28),
    which keeps 7 texts.

    Mutation: use the owner card for a member, drop the owner sentence, or add
    a text to ``INLINE_TEXTS`` -> red."""
    from acb_common.tool_refusals import data

    w = _member_world(repair, monkeypatch, others=True)
    ute = w.ute
    told = await ute.run_tool(f"pkg:{STORED_PKG}", INPUTS_R)
    (card,) = w.cards
    context = card["context"]
    assert ute.REPAIR_CARD_SANDBOX_MEMBER in context and ute.REPAIR_CARD_SANDBOX not in context
    assert "The version that failed: 1" in context
    assert f"The error: {ute.RUN_EXIT_CODE}" in context
    assert f"- {data('crm:read')}" in context and "Read scopes:" in context
    for words in ("belongs to another member", "runs for you only",
                  "other members keep the version", "owner of the tool can read the new version"):
        assert words in ute.REPAIR_CARD_SANDBOX_MEMBER, words
    assert card["fenced"] is True and card["responder"] == ENGINE_MEMBER
    assert data("crm:read") in card["detail"] and "Version 1 failed" in card["detail"]
    assert told == ute.REPAIRED_FOR_MEMBER.format(
        version=2, package=STORED_PKG, result=ute._result_text({"pages": INPUT_MARK}))
    assert "Version 2 of the package" in told and "other members keep the version" in told
    assert told.endswith(ute._result_text({"pages": INPUT_MARK})), "the result ends the text"
    assert ute.REPAIRED_FOR_MEMBER not in ute.INLINE_TEXTS and told != ute.RAN_INLINE
    assert ute.REPAIR_CARD_SANDBOX_MEMBER not in ute.INLINE_TEXTS
    assert len(ute.INLINE_TEXTS) == 7
