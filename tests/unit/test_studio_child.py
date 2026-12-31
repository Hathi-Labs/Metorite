"""STU-ISO-1 (task 7363): a large app is checked in a confined child, and it fails closed.

a. **The real child.** Each step gives the answer of the check in this process, for an app
   that passes and for one that does not. On Linux it runs with its real limits, so it needs
   Landlock. A box with none skips it loudly, because there the child checks nothing.
b. **A hostile child.** The worker runs with another ``_run``. It takes too much memory, it
   spins, it sleeps, it dies, it lies. None of them is an answer, and the process goes on.
c. **The slots.** One company never holds the slot of another one, and the total is hard.
d. **The replay.** A check runs with the session closed, and a draft that changed in
   between is checked again.
e. **The small checks.** A bad small app costs no more than a good one, and one company
   never holds each thread. The wait has no session open.

The mutations: let ``_outcome`` take an answer with another hash, and
``test_a_lie_is_no_answer`` goes red. Drop the share from ``_Slots.take``, and
``test_a_company_at_its_share_never_holds_another_one`` goes red. Run the child in ``_gate``
in place of the ``NeedsCheck``, and ``test_a_check_runs_with_the_session_closed`` goes red.
Each test of (e) names its own.
"""
from __future__ import annotations

import ast
import asyncio
import contextlib
import json
import os
import sys
import textwrap
import threading
import time
from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from acb_common import studio_folder
from acb_common.db import bind_tenant, release_tenant
from acb_common.studio_folder import FolderRefused, split_folder
from acb_skills import attachment_ocr, child_confine, studio_checks, studio_tools
from acb_skills import studio_child as sc
from acb_skills import studio_child_worker as worker
from agent_edge import tools as edge_tools
from fastapi import HTTPException
from gateway.routes.studio import backups, packages
from gateway.studio import screen_imports
from structlog.testing import capture_logs

PACKAGE = Path(sc.__file__).resolve().parent
needs_child = pytest.mark.skipif(
    sys.platform == "linux" and child_confine.landlock_abi() < sc.LANDLOCK_ABI,
    reason="SKIPPED LOUDLY: this Linux has no Landlock, so the real child checks nothing")
needs_limits = pytest.mark.skipif(
    sys.platform != "linux" or child_confine.landlock_abi() < sc.LANDLOCK_ABI,
    reason="SKIPPED LOUDLY: the memory, CPU and file limits are those of Linux with Landlock")
ORG = "11111111-1111-1111-1111-111111111111"
OTHER = "22222222-2222-2222-2222-222222222222"

FILES = {"screens/visits/index.tsx": 'import pad from "left-pad";\nexport default () => pad;\n',
         "lib/e.ts": "export const euro = '€';\n"}


def _manifest(**more: Any) -> dict[str, Any]:
    return {"studio": 1, "id": "visits", "name": "Visits", "purpose": "Track visits.",
            "objects": [{"name": "visit", "label": "Visit", "fields": [
                {"key": "title", "label": "Title", "type": "text"}]}], **more}


@pytest.fixture(autouse=True)
def tenant() -> Iterator[None]:
    token = bind_tenant(ORG)
    yield
    release_tenant(token)


@pytest.fixture
def each_large(monkeypatch: pytest.MonkeyPatch) -> None:
    """Each check runs in a child, whatever its size."""
    monkeypatch.setattr(sc, "CHILD_AT", -1)
    monkeypatch.setattr(sc, "DEADLINE_S", 60.0)


def _hostile(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, body: str) -> None:
    """The real worker, with *body* as the step that it runs."""
    script = tmp_path / "hostile.py"
    script.write_text(textwrap.dedent('''
        import importlib.util, json, os, sys, time
        spec = importlib.util.spec_from_file_location("worker", sys.argv[2])
        worker = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(worker)
        def hostile(checks, screens, step, params, docs):
        %s
        worker._run = hostile
        sys.exit(worker.main([sys.argv[0], sys.argv[1]]))
    ''') % textwrap.indent(textwrap.dedent(body).strip(), "    "), encoding="utf-8")
    real = sc._argv

    def argv(step: str) -> list[str]:
        python, isolated, path, limits = real(step)
        return [python, isolated, str(script), limits, path]

    monkeypatch.setattr(sc, "_argv", argv)


def test_a_child_that_closes_its_answer_and_ends_later_is_a_clean_end() -> None:
    """Python closes stdout some time before it ends. A kill in that time made a good
    answer a crash. A child that does not end in the grace is still killed."""
    for later, clean in ((0.2, True), (30, False)):
        body = ("import os, time; os.write(1, b'done'); os.close(1); "
                f"time.sleep({later}); os._exit(0)")
        running, answer = attachment_ocr._Running(), sc._Answer()
        # The launcher of a Windows venv holds the pipe open, so this is the real Python.
        python = getattr(sys, "_base_executable", sys.executable)
        attachment_ocr._run_blocking([python, "-c", body], b"", 20.0, sc._Held(
            sc._Slots(), ORG), running, answer)
        assert bytes(answer.raw) == b"done" and not answer.timed_out
        assert (running._proc.returncode == 0) is clean, later


def test_a_child_that_floods_gets_no_grace(monkeypatch) -> None:
    """The kill of a flood and of a broken line comes at once. Mutation: wait after each
    ``_read_blocking``, and the wait below is seen."""
    order: list[str] = []
    real_kill, real_popen = attachment_ocr._kill_group, attachment_ocr.subprocess.Popen

    class Child(real_popen):
        def wait(self, timeout: float | None = None) -> int:
            order.append("wait" if timeout is None else "grace")
            return super().wait(timeout)

    monkeypatch.setattr(attachment_ocr.subprocess, "Popen", Child)
    monkeypatch.setattr(attachment_ocr, "_kill_group",
                        lambda proc: (order.append("kill"), real_kill(proc)))
    monkeypatch.setattr(sc, "MAX_ANSWER_BYTES", 10)
    body = "import os, time; os.write(1, b'x' * 100); time.sleep(30)"
    for answer in (sc._Answer(), attachment_ocr._Stream()):
        order.clear()
        sent = body if isinstance(answer, sc._Answer) else body.replace("b'x' * 100", "b'no\\n'")
        attachment_ocr._run_blocking([sys.executable, "-c", sent], b"", 20.0, sc._Held(
            sc._Slots(), ORG), attachment_ocr._Running(), answer)
        assert (answer.flooded or answer.bad) and not answer.timed_out
        assert order[0] == "kill" and "grace" not in order, order


async def _one(org: str | None = ORG, doc: dict[str, Any] | None = None) -> str:
    return await sc.replay(lambda: sc.manifest(doc or _manifest()), org)


# --- a. the real child --------------------------------------------------------


async def _both(monkeypatch: pytest.MonkeyPatch, call: Any) -> tuple[Any, Any]:
    """The answer or the refusal of *call* in this process, and in a child."""
    async def said() -> Any:
        try:
            return await sc.replay(call, ORG)
        except (studio_checks.PackageStoreError, studio_checks.FilesLimitExceeded,
                FolderRefused) as exc:
            errors = [(e.path, e.message) for e in getattr(exc, "errors", [])]
            counts = getattr(exc, "size", None), getattr(exc, "count", None)  # STU-CAP-4
            return type(exc), str(exc), errors, counts

    monkeypatch.setattr(sc, "CHILD_AT", 1 << 40)
    here = await said()
    monkeypatch.setattr(sc, "CHILD_AT", -1)
    monkeypatch.setattr(sc, "DEADLINE_S", 60.0)
    with capture_logs() as logs:
        there = await said()
    assert [e for e in logs if e["event"] == "studio.app_check"], "no child ran"
    return here, there


_BAD = _manifest(objects=[{"name": "Visit!", "label": "", "fields": []}])
_NUL = _manifest(purpose="a\x00b")
_LONE = _manifest(purpose="a\ud800b")
#: STU-CAP-4 (task 7368). A refused folder, the code of its first problem, the part of
#: the limit, and the file that the member must repair.
_REASONS: dict[str, tuple[dict[str, str], str, str | None, str]] = {
    "too much code": (
        split_folder(_manifest(), {"lib/big.ts": "\n" * (studio_checks.MAX_FILES_BYTES // 2)}),
        "limit_exceeded", "code", "lib/big.ts"),
    "too many code files": (
        split_folder(_manifest(), {f"lib/a{n}.ts": "x" for n in range(2_001)}),
        "limit_exceeded", "code", "lib/a0.ts"),
    "a manifest over its limit": (
        {**split_folder(_manifest(), FILES),
         "data/big.json": json.dumps({"views": ["x" * 2000] * 600})},
        "limit_exceeded", "manifest", "data/big.json"),
    "a hidden character": (
        split_folder(_manifest(), {"lib/e.ts": "const a = 1\n// \ufeff\n"}),
        "hidden_character", None, "lib/e.ts"),
}
_BY_STEP = {
    "manifest": lambda: sc.manifest(_manifest()),
    "a bad manifest": lambda: sc.manifest(_BAD),
    "a NUL in a manifest": lambda: sc.manifest(_NUL),
    "a lone surrogate in a manifest": lambda: sc.manifest(_LONE),
    "publishable": lambda: sc.publishable(_manifest(), {}, ORG),
    "a bad version": lambda: sc.publishable(_BAD, {"crm.x": "R"}, ORG, old_views=True),
    "structure": lambda: sc.structure(_BAD, {}, frozenset()),
    "files": lambda: sc.files(FILES),
    "a file with a key": lambda: sc.files({"a.ts": "const k = 'sk-ant-" + "a1B2" * 12 + "';"}),
    "too many files": lambda: sc.files({f"lib/a{n}.ts": "x" for n in range(2_001)}),
    "a bad path": lambda: sc.files({"../a.ts": "x"}),
    "tool files": lambda: sc.tool_files({"tool.json": "{}", "main.py": "€"}),
    "diff": lambda: sc.diff(_manifest(), _manifest(name="Two"), 3,
                            before_files={"a.ts": "one\n", "same.ts": "s"},
                            after_files={"a.ts": "two\n", "same.ts": "s", "b.ts": "new\n"}),
    "join": lambda: sc.join(split_folder(_manifest(), FILES), name="Other", stored={}),
    "a bad folder": lambda: sc.join({**split_folder(_manifest(), FILES), "app.json": "{"}),
    **{f"a folder with {name}": lambda folder=folder: sc.join(folder)
       for name, (folder, *_) in _REASONS.items()},
    "a path that no round trip keeps": lambda: sc.join(
        {**split_folder(_manifest(), {}), "screens/a.tsx": "x"}),
    "imports": lambda: sc.imports(FILES, screen_imports.screen_import_problems,
                                  code_first=True, maps=False),
}


@needs_child
@pytest.mark.parametrize("name", _BY_STEP)
async def test_the_child_says_what_the_check_says_here(name: str, monkeypatch) -> None:
    here, there = await _both(monkeypatch, _BY_STEP[name])
    assert there == here


@needs_child
@pytest.mark.parametrize("name", _REASONS)
async def test_a_refusal_of_the_child_says_why(name: str, each_large) -> None:
    """STU-CAP-4 with STU-ISO-1: the code, the numbers and the file reach the 422 of the
    save, also when the child checked the folder. Mutation: drop ``_limit_problem`` from
    ``join_checked`` -> red."""
    folder, code, part, file = _REASONS[name]
    with capture_logs() as logs:
        doc, _files, problems, _record = await sc.replay(lambda: sc.join(folder), ORG)
    assert [e["step"] for e in logs if e["event"] == "studio.app_check"] == ["join"]
    assert doc is None and problems[0]["code"] == code
    detail = packages._folder_refused(problems).detail
    assert detail["errors"][0] == problems[0]
    if part is None:
        assert (problems[0]["file"], problems[0]["line"]) == (file, 2)
        assert "U+FEFF" in problems[0]["message"] and "code" not in detail
        return
    limit = detail["limit"]
    assert detail["code"] == "limit_exceeded" and limit["part"] == part
    assert limit["largest"][0]["file"] == file and file in problems[0]["message"]
    assert limit["bytes"] > limit["max_bytes"] or limit["files"] > limit["max_files"]


@needs_child
async def test_a_join_answers_the_two_checks_of_the_save(each_large) -> None:
    """The join of a large folder ran them, so the save starts no child for them."""
    folder = split_folder(_manifest(), FILES)

    async def save() -> Any:
        doc, files, problems, _record = await sc.join(folder)
        assert problems == []
        return (await sc.manifest(doc, package_id=OTHER), await sc.files(files))

    with capture_logs() as logs:
        text, (encoded, sha) = await sc.replay(save, ORG)
    assert [e["step"] for e in logs if e["event"] == "studio.app_check"] == ["join"]
    assert text == studio_checks.check_manifest(json.loads(text))
    assert sha == studio_checks.check_draft_files(FILES)[1] and json.loads(encoded) == FILES


@needs_child
async def test_the_join_of_a_bad_folder_passes_nothing_on(each_large) -> None:
    """A manifest with a problem seeds no outcome, so the save checks it again."""
    bad = _manifest(objects=[{"name": "visit", "label": 7, "fields": []}])

    async def save() -> None:
        doc, _files, problems, _record = await sc.join(split_folder(bad, FILES))
        assert problems and doc is None
        await sc.manifest(bad)

    with capture_logs() as logs, pytest.raises(studio_checks.PackageStoreError):
        await sc.replay(save, ORG)
    assert [e["step"] for e in logs if e["event"] == "studio.app_check"] == ["join", "manifest"]


# --- the callers that are not the gateway -------------------------------------


@needs_child
async def test_the_chat_tools_check_a_large_stored_app_in_a_child(monkeypatch) -> None:
    """The orchestrator serves every company too, and it binds the tenant of the turn. A
    tool call with no tenant checks nothing, so it saves nothing."""
    monkeypatch.setattr(sc, "DEADLINE_S", 60.0)
    big = _manifest(objects=[{"name": f"thing_{i}", "label": f"Thing {i}", "fields": [
        {"key": f"kind_{j}", "label": f"Kind {j}", "type": "select",
         "options": [f"choice {j} {k}" for k in range(18)]} for j in range(40)]}
        for i in range(12)])
    assert sc.needs_child(len(json.dumps(big)))
    with capture_logs() as logs:
        assert await studio_tools._structure_problem(big) is None
        bad = await studio_tools._structure_problem({**big, "objects": [*big["objects"], {}]})
    assert bad is not None and bad["status"] == 422 and "code" not in bad
    lines = [e for e in logs if e["event"] == "studio.app_check"]
    assert [(e["org"], e["result"]) for e in lines] == [(ORG, "ok")] * 2
    token = bind_tenant("")
    try:
        refused = await studio_tools._structure_problem(big)
    finally:
        release_tenant(token)
    assert refused is not None and refused["code"] == "app_check_unavailable"


def test_the_edge_has_a_text_for_each_stop() -> None:
    """``agent_edge`` may not import ``acb_skills``, so it writes the codes again."""
    assert set(edge_tools._CHECK_STOPS) == {code for code, _, _ in sc._STOPS.values()}
    assert all("Nothing was saved." in text for text in edge_tools._CHECK_STOPS.values())
    assert edge_tools.STUDIO_WRITE_TIMEOUT_S < edge_tools.TOOL_TIMEOUT_S


@needs_limits
async def test_the_child_has_no_file_no_network_and_no_secret(
        each_large, monkeypatch, tmp_path) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql://user:secret@db/x")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "secret")
    _hostile(monkeypatch, tmp_path, """
        got = []
        for act in (lambda: open("/etc/passwd").read(), lambda: open(sys.argv[2]).read(),
                    lambda: __import__("_socket").socket(), lambda: os.fork(),
                    lambda: os.listdir("/")):
            try:
                act()
                got.append("open")
            except Exception as exc:
                got.append("closed")
        bad = [m for m in ("sqlalchemy", "asyncpg", "httpx", "redis", "acb_common.db",
                           "acb_common.settings") if m in sys.modules]
        return [[json.dumps(got), json.dumps([sorted(os.environ), bad])]]
    """)
    (said,) = await sc.replay(lambda: sc.structure(_manifest(), None, frozenset()), ORG)
    assert json.loads(said.path) == ["closed"] * 5
    names, loaded = json.loads(said.message)
    assert loaded == []
    assert not [n for n in names if "KEY" in n or "URL" in n or "SECRET" in n or "TOKEN" in n]


@needs_limits
async def test_the_child_runs_under_the_priority_of_the_gateway(
        each_large, monkeypatch, tmp_path) -> None:
    """Mutation: ``os.nice(0)`` in the worker."""
    _hostile(monkeypatch, tmp_path, 'return [[str(os.getpriority(os.PRIO_PROCESS, 0)), ""]]')
    (said,) = await sc.replay(lambda: sc.structure(_manifest(), None, frozenset()), ORG)
    assert int(said.path) == min(os.getpriority(os.PRIO_PROCESS, 0) + 5, 19)


def test_the_two_sides_agree() -> None:
    assert worker.EXIT_MEMORY == sc.EXIT_MEMORY
    # The checks must load with no ``__init__``, so they import only pure modules.
    for name in ("studio_checks.py", "studio_record_actions.py"):
        tree = ast.parse((PACKAGE / name).read_text(encoding="utf-8"))
        seen = {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
        assert not seen & {"acb_common", "acb_skills", "acb_common.db", "sqlalchemy"}, name


# --- b. a hostile child -------------------------------------------------------


async def _stopped(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, body: str) -> sc.CheckStopped:
    """The end of a check whose child runs *body*, while the event loop goes on."""
    _hostile(monkeypatch, tmp_path, body)
    ticks = 0

    async def tick() -> None:
        nonlocal ticks
        while True:
            await asyncio.sleep(0.01)
            ticks += 1

    beat = asyncio.create_task(tick())
    try:
        with pytest.raises(sc.CheckStopped) as stopped:
            await _one()
    finally:
        beat.cancel()
    assert ticks > 5, "the event loop waited for the child"
    assert sc._SLOTS.running == {}, "the slot did not come back"
    return stopped.value


@needs_limits
async def test_a_child_over_its_memory_is_a_refusal(each_large, monkeypatch, tmp_path) -> None:
    found = await _stopped(monkeypatch, tmp_path, "return len([bytearray(1 << 24) for _ in range(4096)])")
    assert (found.code, found.status, found.retry_after) == ("app_check_too_large", 422, None)


@needs_limits
async def test_a_child_over_its_cpu_is_a_refusal(each_large, monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(sc, "CPU_SECONDS", 1)
    found = await _stopped(monkeypatch, tmp_path, "while True: pass")
    assert (found.code, found.status) == ("app_check_too_long", 422)


@needs_child
async def test_a_child_past_its_deadline_is_killed(each_large, monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(sc, "DEADLINE_S", 1.0)
    started = time.monotonic()
    found = await _stopped(monkeypatch, tmp_path, "time.sleep(300)")
    assert (found.code, found.status, found.retry_after) == ("app_check_timeout", 503, "15")
    assert time.monotonic() - started < 30


@needs_child
@pytest.mark.parametrize("body", [
    "os._exit(0)", "os._exit(3)", "raise ValueError('a fault of the code')",
    "sys.stdout.buffer.write(b'{\"ok\"'); sys.stdout.buffer.flush(); os._exit(0)",
    "worker._emit({'sha': 'x' * 64, 'ok': None}); sys.stdout.buffer.flush(); os._exit(0)",
    "worker._emit({'ok': None}); sys.stdout.buffer.flush(); os._exit(0)",
    "worker._emit({'fault': 'failed', 'ok': None}); sys.stdout.buffer.flush(); os._exit(0)",
    "sys.stdout.buffer.write(b'x' * (13 << 20)); time.sleep(300)",
], ids=["silent", "dead", "fault", "half", "lie", "no hash", "both", "flood"])
async def test_a_lie_is_no_answer(each_large, monkeypatch, tmp_path, body: str) -> None:
    found = await _stopped(monkeypatch, tmp_path, body)
    assert (found.code, found.status) == ("app_check_stopped", 503)


@needs_limits
async def test_a_killed_child_leaves_the_process_alive(each_large, monkeypatch, tmp_path) -> None:
    with monkeypatch.context() as m:
        found = await _stopped(m, tmp_path, "os.kill(os.getpid(), 9)")
        assert found.code == "app_check_stopped"
    assert await _one() == studio_checks.check_manifest(_manifest())


async def test_a_worker_that_does_not_start_is_unavailable(each_large, monkeypatch) -> None:
    monkeypatch.setattr(sc, "_argv", lambda step: ["/no/such/python"])
    with pytest.raises(sc.CheckStopped) as stopped:
        await _one()
    assert (stopped.value.code, stopped.value.status) == ("app_check_unavailable", 503)


@needs_child
async def test_a_child_with_no_confinement_checks_nothing(each_large, monkeypatch) -> None:
    if sys.platform != "linux":
        pytest.skip("SKIPPED LOUDLY: only Linux has Landlock")
    monkeypatch.setattr(sc, "LANDLOCK_ABI", 99)
    with pytest.raises(sc.CheckStopped) as stopped:
        await _one()
    assert stopped.value.code == "app_check_unavailable"


@needs_child
async def test_a_cancelled_call_kills_its_child(each_large, monkeypatch, tmp_path) -> None:
    _hostile(monkeypatch, tmp_path, "time.sleep(300)")
    call = asyncio.create_task(_one())
    while not sc._SLOTS.running:
        await asyncio.sleep(0.01)
    await asyncio.sleep(0.3)
    call.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await call
    for _ in range(500):
        if not sc._SLOTS.running:
            break
        await asyncio.sleep(0.02)
    assert sc._SLOTS.running == {}


# --- c. the slots -------------------------------------------------------------


@pytest.fixture
def slow(monkeypatch: pytest.MonkeyPatch, each_large: None) -> dict[str, Any]:
    """A child that ends when the test says so, and the count of children at once."""
    state: dict[str, Any] = {"now": 0, "most": 0, "seconds": 0.3}

    def child(job: sc.Job, held: Any, _running: Any, until: float) -> dict[str, Any]:
        state["now"] += 1
        state["most"] = max(state["most"], state["now"])
        time.sleep(state["seconds"])
        state["now"] -= 1
        held.release()
        return {"sha": job.key, "ok": None}

    monkeypatch.setattr(sc, "_child", child)
    monkeypatch.setattr(sc, "_SLOTS", sc._Slots())
    return state


async def test_a_company_at_its_share_never_holds_another_one(slow) -> None:
    slow["seconds"] = 1.0
    mine = [asyncio.create_task(_one(ORG, _manifest(name=f"A{n}"))) for n in range(4)]
    await asyncio.sleep(0.3)
    assert sc._SLOTS.running == {ORG: sc.MAX_PER_ORG}, "company A is at its share"
    with capture_logs() as logs:
        await _one(OTHER, _manifest(name="B"))
    (line,) = [e for e in logs if e["event"] == "studio.app_check" and e["org"] == OTHER]
    assert line["wait_ms"] < 300, "company B waited for company A"
    await asyncio.gather(*mine)


async def test_the_total_of_the_box_is_hard(slow) -> None:
    orgs = [f"{n}" * 8 for n in range(8)]
    await asyncio.gather(*[_one(o, _manifest(name=o)) for o in orgs])
    assert slow["most"] == sc.MAX_CHILDREN
    assert sc._SLOTS.running == {} and sc._SLOTS._waiting == {}


async def test_a_full_queue_and_a_long_wait_are_busy(slow, monkeypatch) -> None:
    slow["seconds"] = 1.5
    monkeypatch.setattr(sc, "SLOT_WAIT_S", 0.3)
    calls = [asyncio.create_task(_one(ORG, _manifest(name=f"A{n}")))
             for n in range(sc.MAX_WAITERS_PER_ORG + 3)]
    said = await asyncio.gather(*calls, return_exceptions=True)
    busy = [e for e in said if isinstance(e, sc.CheckStopped)]
    assert len(busy) == len(calls) - 1
    assert {(e.code, e.status, e.retry_after) for e in busy} == {("app_check_busy", 503, "15")}
    assert sc._SLOTS._waiting == {}


async def test_no_tenant_and_no_replay_check_nothing(slow) -> None:
    with pytest.raises(sc.CheckStopped) as stopped:
        await _one(None)
    assert stopped.value.code == "app_check_unavailable"
    with pytest.raises(sc.CheckStopped) as stopped:
        await sc.manifest(_manifest())
    assert stopped.value.code == "app_check_unavailable"
    assert slow["most"] == 0


# --- d. the replay, the size and the answers ----------------------------------


async def test_a_check_runs_with_the_session_closed(slow, monkeypatch) -> None:
    """And the second round reads the draft again, so a new draft gets a new check."""
    open_now, states, drafts = [0], [], [_manifest(), _manifest(name="Changed")]
    real = sc._child

    def child(job: sc.Job, held: Any, running: Any, until: float) -> Any:
        states.append((open_now[0], b"Changed" in job.payload))
        return real(job, held, running, until)

    monkeypatch.setattr(sc, "_child", child)
    reads = 0

    @sc.apart
    async def save() -> str:
        nonlocal reads
        open_now[0] += 1
        try:
            draft = drafts[min(reads, 1)]
            reads += 1
            # ``except Exception`` never takes the signal of the gate for a fault.
            try:
                return await sc.manifest(draft)
            except Exception as exc:
                raise AssertionError("swallowed") from exc
        finally:
            open_now[0] -= 1

    assert json.loads(await save())["name"] == "Changed"
    assert states == [(0, False), (0, True)] and reads == 3


async def test_the_replay_ends(slow) -> None:
    slow["seconds"] = 0.0
    count = 0

    async def never() -> str:
        nonlocal count
        count += 1
        return await sc.manifest(_manifest(name=f"N{count}"))

    with pytest.raises(sc.CheckStopped) as stopped:
        await sc.replay(never, ORG)
    assert stopped.value.code == "app_check_timeout" and count == sc.MAX_ROUNDS


async def test_a_small_app_starts_no_child(monkeypatch) -> None:
    def child(*_a: Any) -> Any:
        raise AssertionError("a small app started a child")

    monkeypatch.setattr(sc, "_child", child)
    files = {f"lib/a{n}.ts": "x" * 1000 for n in range(900)}
    assert await sc.files(files) == studio_checks.check_draft_files(files)
    assert not sc.needs_child(128 * 1024) and sc.needs_child(128 * 1024 + 1)
    assert not sc.needs_child(0, 1024 * 1024) and sc.needs_child(0, 1024 * 1024 + 1)


@pytest.mark.parametrize("folder", [
    pytest.param({f"notes/{'d' * 700}{n}.txt": "" for n in range(1_500)}, id="long paths"),
    pytest.param({f"lib/a{n}.ts": "x" * 280 for n in range(3_300)}, id="a cost for each file"),
    pytest.param({"lib/a.ts": "\u20ac" * 400_000}, id="source in bytes"),
    pytest.param({"data/a.json": json.dumps({"a": "\u20ac" * 50_000}, ensure_ascii=False)},
                 id="manifest in bytes"),
])
async def test_a_join_weighs_paths_files_and_bytes(folder: dict[str, str], monkeypatch) -> None:
    """Mutations: weigh the texts alone, drop ``FILE_WEIGHT``, or count characters."""
    texts = sum(map(len, folder.values()))
    parts = sum(len(t) for p, t in folder.items() if p.endswith(".json"))
    assert not sc.needs_child(parts, texts), "the old weight"
    monkeypatch.setattr(studio_checks, "join_checked", lambda *_a, **_k: pytest.fail("ran here"))
    with pytest.raises(sc.CheckStopped):  # a large check with no replay
        await sc.join(folder)


def test_a_folder_over_the_count_is_refused_before_the_join(monkeypatch) -> None:
    """With the true numbers of the code limit. Mutation: drop ``_too_many_files``."""
    monkeypatch.setattr(studio_checks, "join_folder", lambda *_a, **_k: pytest.fail("a walk"))
    over = studio_checks.MAX_FOLDER_FILES + 1
    code = {f"pages/a{n}.ts": "" for n in range(over)}
    doc, files, (problem,), _record = studio_checks.join_checked({"app.json": "{}", **code})
    assert doc is None and files == {} and problem["code"] == "limit_exceeded"
    stored = {f"screens/a{n}.ts": "" for n in range(over)}
    assert problem["limit"]["files"] == over and problem["limit"]["max_files"] == 2_000
    assert problem["limit"]["bytes"] == studio_checks._files_size(stored)
    # Parts of the manifest are no code files, so this problem has no number of the code.
    *_rest, (parts,), _record = studio_checks.join_checked(
        {f"data/a{n}.json": "" for n in range(over)})
    assert "code" not in parts and f"{over:,} files for the parts" in parts["message"]


def test_the_count_refuses_no_folder_that_can_pass() -> None:
    """Mutation: ``MAX_FOLDER_FILES = 2_000``. The largest app has 2,000 stored files."""
    objects = [{"name": f"thing_{i}", "label": "Thing", "fields": [
        {"key": "title", "label": "Title", "type": "text"}]} for i in range(50)]
    folder = split_folder(_manifest(objects=objects), {f"lib/a{n}.ts": "" for n in range(2_000)})
    assert len(folder) > 2_050
    doc, files, problems, _record = studio_checks.join_checked(folder)
    assert problems == [] and doc is not None and len(files) == 2_000


def test_the_hidden_characters_have_the_cap_of_the_join() -> None:
    """So the child and the process give the same number. Mutation: drop the cap."""
    folder = {f"lib/a{n}.ts": "\ufeff" for n in range(studio_folder.MAX_PLACED + 9)}
    assert len(studio_checks._hidden_problems(folder)) == studio_folder.MAX_PLACED


@needs_child
@pytest.mark.parametrize("route", ["check", "save"])
async def test_many_empty_files_do_no_long_work_in_the_process(route: str, monkeypatch) -> None:
    """300,000 empty files took seconds in a thread of the gateway, and more on the loop.
    Mutations: weigh the texts alone, call ``_whole_folder`` or ``_tree_body`` direct, or
    drop the count from ``_check_out``."""
    monkeypatch.setattr(sc, "DEADLINE_S", 60.0)
    files = {f"lib/a{n}.ts": "" for n in range(30_000)}
    loop, visits = threading.get_ident(), []
    real_utf8, real_saved = packages._all_utf8, packages._saved_folder

    def utf8(found: Any) -> bool:
        visits.append(threading.get_ident())
        return real_utf8(found)

    def saved(*args: Any) -> Any:
        visits.append(threading.get_ident())
        return real_saved(*args)

    monkeypatch.setattr(packages, "_all_utf8", utf8)
    monkeypatch.setattr(packages, "_saved_folder", saved)
    monkeypatch.setattr(packages, "other_paths", lambda _f: pytest.fail("a walk on the loop"))
    monkeypatch.setattr(studio_checks, "join_checked", lambda *_a, **_k: pytest.fail("ran here"))
    monkeypatch.setattr(packages.flags, "studio_allowed", lambda _org: True)
    monkeypatch.setattr(packages.flags, "folder_allowed", lambda _org: True)
    user = SimpleNamespace(email="ana@a.test", organization_id=ORG, agent=None)
    app = {"app.json": split_folder(_manifest(), {})["app.json"]}

    async def body(*_a: Any) -> bytes:
        return json.dumps({"files": {**app, **files}} if route == "check"
                          else {"base": "a" * 64, "files": files}).encode()

    monkeypatch.setattr(packages, "_raw_body", body)
    with capture_logs() as logs:
        if route == "check":
            out = await packages.check_folder(None, user)
            assert out["ok"] is False and out["other_paths"] == []
            (problem,) = out["problems"]
        else:
            async def draft(*_a: Any) -> Any:
                return packages.store.DraftTree(app, "a" * 64, "b" * 64, None)

            async def held(_user: Any) -> bool:
                return True

            @contextlib.asynccontextmanager
            async def session() -> Any:
                yield None

            monkeypatch.setattr(packages.store, "get_draft_tree", draft)
            monkeypatch.setattr(packages, "_studio_held", held)
            monkeypatch.setattr(packages, "write_session", session)
            with pytest.raises(HTTPException) as refused:
                await packages.save_draft_tree(ORG, None, user)
            assert refused.value.status_code == 422
            (problem,) = refused.value.detail["errors"]
    assert problem["code"] == "limit_exceeded" and problem["limit"]["files"] == 30_000
    assert visits and loop not in visits
    assert [(e["step"], e["result"]) for e in logs if e["event"] == "studio.app_check"] == [
        ("join", "ok")]


async def test_the_import_check_goes_to_a_child_above_256_kib() -> None:
    """It costs four times the other checks of a file. Mutation: ``IMPORT_WEIGHT = 1``."""
    def small(*_a: Any, **_k: Any) -> list[dict[str, Any]]:
        return [{"here": True}]

    def app(size: int) -> dict[str, str]:
        return {"a.ts": "x" * (size - len(json.dumps({"a.ts": ""})))}

    assert await sc.imports(app(256 * 1024), small, code_first=False, maps=False) == small()
    with pytest.raises(sc.CheckStopped):  # a large check with no replay
        await sc.imports(app(256 * 1024 + 1), small, code_first=False, maps=False)


async def test_the_route_says_what_to_do_and_the_log_has_no_content(slow, monkeypatch) -> None:
    monkeypatch.setattr(sc, "_child", lambda job, held, running, until: held.release() or "memory")

    @packages.checks_apart
    async def save() -> str:
        return await sc.manifest(_manifest(purpose="A private purpose."))

    with capture_logs() as logs, pytest.raises(HTTPException) as refused:
        await save()
    assert refused.value.status_code == 422
    assert refused.value.detail["code"] == "app_check_too_large"
    assert "smaller" in refused.value.detail["message"]
    (line,) = [e for e in logs if e["event"] == "studio.app_check"]
    assert set(line) == {"event", "log_level", "org", "step", "ms", "wait_ms", "bytes", "result"}
    assert (line["org"], line["step"], line["result"]) == (ORG, "manifest", "memory")
    assert "private" not in json.dumps(line)


def test_each_stop_says_that_nothing_was_saved() -> None:
    for why, (code, status, text) in sc._STOPS.items():
        assert code.startswith("app_check_") and status in (422, 503), why
        assert "nothing was saved" in text and len(text.split(". ")) >= 2, why


# --- e. the small checks ------------------------------------------------------


def _bad_keys(count: int) -> dict[str, str]:
    """A folder with one object that has *count* unknown keys, each on a line of its own."""
    return {
        "app.json": json.dumps({"studio": 1, "id": "visits", "name": "Visits", "purpose": "P.",
                                "order": {"objects": ["visit"]}}),
        "data/visit.json": json.dumps(
            {"name": "visit", **{f"k{n:04}": 1 for n in range(count)}}, indent=0)}


def test_a_small_folder_of_9000_bad_keys_ends_at_once(monkeypatch) -> None:
    """It took 58 s before (the verifier, 2026-12-31), in one of the threads of all
    companies. Mutations: drop the cache of ``studio_folder._Texts.line``, or the cap in
    ``_placed``."""
    folder, scans, real = _bad_keys(9_000), [], studio_folder._scan
    assert not sc.needs_child(sum(map(len, folder.values()))), "it is a small app"
    monkeypatch.setattr(studio_folder, "_scan", lambda text: (scans.append(1), real(text))[1])
    # The CPU time of this thread, so a busy box does not move it.
    before = time.thread_time()
    _doc, _files, problems, _record = studio_checks.join_checked(folder)
    assert time.thread_time() - before < 1.0
    assert len(scans) == 1, "one scan for the one file, not one for each problem"
    assert len(problems) == studio_folder.MAX_PLACED
    assert [(p["file"], p["line"]) for p in problems[:2]] == [("data/visit.json", 3),
                                                             ("data/visit.json", 4)]
    assert problems[-1]["line"] == studio_folder.MAX_PLACED + 2


def test_a_long_list_of_problems_says_that_it_goes_on() -> None:
    """Mutation: answer ``problems[:MAX_PROBLEMS]`` alone."""
    *_rest, problems, _record = studio_checks.join_checked(_bad_keys(40))
    shown = packages._folder_refused(problems).detail["errors"]
    assert shown[:-1] == problems[:packages.MAX_PROBLEMS] and len(problems) == 40
    assert shown[-1]["message"].startswith("At least 15 more problems")
    assert packages._shown(problems[:packages.MAX_PROBLEMS]) == problems[:packages.MAX_PROBLEMS]


@needs_child
async def test_a_large_app_with_many_bad_fields_gets_its_problems() -> None:
    """3,000 bad fields in six files. Before, the placing took each CPU second of the child,
    and the answer was ``app_check_too_long``. Mutation: drop the cache of ``_Texts.line``
    and the cap in ``_placed``. Only Linux has the CPU limit, so only Linux
    goes red."""
    doc = _manifest(objects=[{"name": f"o{i}", "label": f"O {i}", "fields": [
        {"key": f"f{j}", "label": f"F {j}", "type": "nope", "options": list("abcdefghijkl")}
        for j in range(500)]} for i in range(6)])
    folder = split_folder(doc, FILES)
    assert sc.needs_child(len(json.dumps(doc)))
    _doc, _files, problems, _record = await sc.replay(lambda: sc.join(folder), ORG)
    assert len(problems) == studio_folder.MAX_PLACED
    assert {p["file"] for p in problems} <= folder.keys() and all(p["line"] for p in problems)


@pytest.fixture
def held_small(monkeypatch: pytest.MonkeyPatch) -> Iterator[Any]:
    """Company A holds its share of the threads. ``set`` lets its checks end."""
    monkeypatch.setattr(sc, "_SMALL_SLOTS", sc._Slots(
        sc.SMALL_CHECKS, sc.SMALL_PER_ORG, sc.SMALL_WAITERS_PER_ORG))
    go = threading.Event()
    yield go
    go.set()


async def _fill(go: threading.Event, calls: int) -> list[asyncio.Task[Any]]:
    """*calls* checks of company A that wait for *go*, each in a request of its own."""
    tasks = [asyncio.create_task(sc.replay(lambda: sc.small(lambda: go.wait(60)), ORG))
             for _ in range(calls)]
    await asyncio.sleep(0.2)
    return tasks


async def _as(org: str, call: Any) -> Any:
    token = bind_tenant(org)
    try:
        return await call()
    finally:
        release_tenant(token)


async def test_the_small_checks_of_one_company_leave_a_thread(held_small) -> None:
    """Company A sends more checks than there are threads. Company B passes. Mutation:
    ``SMALL_PER_ORG = SMALL_CHECKS``, and B waits until the 20 s stop it."""
    mine = await _fill(held_small, sc.SMALL_CHECKS + 2)
    assert sc._SMALL_SLOTS.running == {ORG: sc.SMALL_PER_ORG} and sc.SMALL_PER_ORG == 2
    doc = _manifest()
    async with asyncio.timeout(20):  # it catches a hang only
        said = await asyncio.create_task(
            _as(OTHER, lambda: sc.replay(lambda: sc.manifest(doc), OTHER)))
    assert json.loads(said) == doc
    assert not any(t.done() for t in mine), "company A still held its share"
    held_small.set()
    await asyncio.gather(*mine)
    assert sc._SMALL_SLOTS.running == {} and sc._SMALL_SLOTS._waiting == {}


async def test_a_small_save_waits_with_its_session_closed(held_small) -> None:
    """And then it keeps its thread, so it starts again one time. Mutation: wait in
    ``small`` for a slot, in place of the ``NeedsTurn``."""
    mine = await _fill(held_small, sc.SMALL_PER_ORG)
    open_now, starts = 0, 0

    @sc.apart
    async def save() -> str:
        nonlocal open_now, starts
        starts, open_now = starts + 1, open_now + 1
        try:
            await sc.manifest(_manifest())
            return (await sc.files(FILES))[1]
        finally:
            open_now -= 1

    task = asyncio.create_task(save())
    await asyncio.sleep(0.3)
    assert (starts, open_now) == (1, 0), "the save holds its session while it waits"
    held_small.set()
    assert await task == studio_checks.check_draft_files(FILES)[1]
    await asyncio.gather(*mine)
    assert starts == 2 and sc._SMALL_SLOTS.running == {}


async def test_a_call_with_no_replay_never_waits_for_the_share(held_small) -> None:
    """It can hold a session (the system packages of the CRM). Mutation: wait for a slot."""
    mine = await _fill(held_small, sc.SMALL_PER_ORG)
    async with asyncio.timeout(20):
        assert json.loads(await sc.manifest(_manifest())) == _manifest()
    assert not any(t.done() for t in mine)
    held_small.set()
    await asyncio.gather(*mine)


async def test_a_call_with_costly_work_never_repeats_it_to_wait(held_small) -> None:
    """The restore copies the data and then checks. Mutation: drop ``keep_thread`` from
    ``backups._restore``, or its ``raise``."""
    mine = await _fill(held_small, sc.SMALL_PER_ORG)
    copies = 0

    @sc.apart
    async def restore() -> str:
        nonlocal copies
        sc.keep_thread()
        copies += 1
        return await sc.manifest(_manifest())

    task = asyncio.create_task(restore())
    await asyncio.sleep(0.2)
    assert copies == 0
    held_small.set()
    await task
    await asyncio.gather(*mine)
    assert copies == 1 and sc._SMALL_SLOTS.running == {}
    source = ast.parse(Path(backups.__file__).read_text(encoding="utf-8"))
    (fn,) = [n for n in source.body if getattr(n, "name", "") == "_restore"]
    first = next(n for n in ast.walk(ast.Module(fn.body, [])) if isinstance(n, ast.Await))
    kept = [n.lineno for n in ast.walk(fn) if getattr(n, "attr", "") == "keep_thread"]
    assert kept and kept[0] < first.lineno, "the restore asks for its thread first"


async def test_a_cancelled_small_check_keeps_its_slot_until_its_thread_ends(held_small) -> None:
    """Mutation: give the slot back when the call ends."""
    mine = await _fill(held_small, sc.SMALL_PER_ORG)
    for task in mine:
        task.cancel()
    await asyncio.gather(*mine, return_exceptions=True)
    assert sc._SMALL_SLOTS.running == {ORG: sc.SMALL_PER_ORG}
    held_small.set()
    async with asyncio.timeout(20):
        while sc._SMALL_SLOTS.running:
            await asyncio.sleep(0.01)


async def test_a_flood_of_small_checks_is_busy_and_logged(held_small, monkeypatch) -> None:
    monkeypatch.setattr(sc, "SLOT_WAIT_S", 0.2)
    mine = await _fill(held_small, sc.SMALL_PER_ORG)

    @packages.checks_apart
    async def save() -> str:
        return await sc.manifest(_manifest())

    with capture_logs() as logs, pytest.raises(HTTPException) as refused:
        await save()
    assert (refused.value.status_code, refused.value.detail["code"]) == (503, "app_check_busy")
    (line,) = [e for e in logs if e["event"] == "studio.app_check"]
    assert (line["org"], line["step"], line["result"]) == (ORG, "small", "busy")
    held_small.set()
    await asyncio.gather(*mine)
