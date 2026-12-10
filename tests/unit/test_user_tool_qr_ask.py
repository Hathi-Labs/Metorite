"""Task 6028: the chat builds a tool, keeps it and uses it again.

Spec: ``project-docs/specs/agent_sandbox.md`` §12.4 decisions 12 to 14, and
"Task 6028" in that section. On production, 2026-12-07, ``build_tool``
passed 0 of 9 calls for "a reusable tool that turns a web address into a QR
code PNG". These tests hold the five causes that the code showed:

1. A tool that reads no company data had no legal ``read_scopes``.
2. The build session ended when the model ended its turn, after one round.
3. A failed build closed its gap, so nobody could try again.
4. A container that did not settle raised its raw error into the chat.
5. A file of ``outputs/`` never reached the chat, so a PNG had no way out.

Everything is hermetic: the fake broker and the fake stores of
``test_user_tool_build.py``, and ``FakeDocker`` for the broker half. The R8
half (the count of the tries of one need) is ``test_user_tool_registry.py``.
"""
from __future__ import annotations

import asyncio
import json
import re
import time
import uuid
from types import SimpleNamespace
from typing import Any

import pytest
from acb_skills import user_tool_build as _ute

from tests.unit._sandbox_broker_fakes import FakeDocker, bound_run, configure_env
from tests.unit.test_user_tool_build import (
    BRIEF,
    CHAT_RUN,
    ENGINE_MEMBER,
    ENGINE_ORG,
    GAP,
    INPUTS,
    PERSISTED_PKG,
    SKILL_MD,
    _find_in_new_thread,
    _store_fake,
    chat,  # noqa: F401  (a fixture)
    engine,  # noqa: F401  (a fixture)
    gap_row,
    package_files,
    passing,
    write_package,
)

#: The real build session, kept before a fixture replaces it.
_REAL_SESSION = _ute._build_session

PNG = b"\x89PNG\r\n\x1a\n"
URL = "https://example.com"
TRACE = ("Traceback (most recent call last):\n"
         "AttributeError: module 'segno' has no attribute 'create'\n")


def _qr_package(main: str) -> dict[str, bytes]:
    """The five files of the QR tool: no read scope and an empty lock,
    because the image holds ``segno``."""
    tool = {"input_schema": {"type": "object", "required": ["url"],
                             "properties": {"url": {"type": "string"}}},
            "output_schema": {"type": "object", "required": ["file"],
                              "properties": {"file": {"type": "string"}}},
            "read_scopes": [], "write_scopes": []}
    return {"SKILL.md": SKILL_MD.encode(), "tool.json": json.dumps(tool).encode(),
            "main.py": main.encode(), "requirements.lock": b"",
            "smoke.json": json.dumps({"input": {"url": "https://a.test"}}).encode()}


BROKEN_MAIN = "import segno\nsegno.create('x')\n"
FIXED_MAIN = "import segno\nsegno.make('x').save('/workspace/outputs/qr.png')\n"


def _qr_sandbox(w: Any) -> None:
    """The fake sandbox runs ``main.py`` of the QR tool: the broken code
    stops with an error, and the fixed code writes a PNG and its JSON."""
    from orchestrator import sandbox_broker as sb

    def run(command: str, env_file: Any) -> Any:
        if command != w.ute.SMOKE_COMMAND:
            return None
        root = w.broker.tool_data
        if "segno.create" in (root / "pkg" / "main.py").read_text(encoding="utf-8"):
            return sb.ExecResult(1, TRACE, len(TRACE), False, 0.1)
        url = json.loads((root / "input.json").read_text(encoding="utf-8"))["url"]
        (root / "outputs" / "qr.png").write_bytes(PNG + url.encode())
        (root / "outputs" / "result.json").write_text('{"file": "qr.png"}', encoding="utf-8")
        return None

    w.broker.on_exec = run


class _Model:
    """A scripted model of the build session. Each entry of *turns* is one
    ``agent.run``. With no entry left, the model ends its turn at once."""

    def __init__(self, turns: list[Any]) -> None:
        self.turns = list(turns)
        self.messages: list[str] = []
        self.sessions = 0
        self.replies: list[str] = []
        self.build: Any = None
        self.done: Any = None

    def create_session(self) -> Any:
        self.sessions += 1
        return SimpleNamespace(number=self.sessions)

    async def run(self, message: str, session: Any = None) -> None:
        self.messages.append(str(message))
        if self.turns:
            await self.turns.pop(0)(self)


def _smoke(files: dict[str, bytes]) -> Any:
    """One turn of the model: it writes *files* and calls ``smoke_test``."""
    async def turn(model: _Model) -> None:
        write_package(model.build.tool_data / "pkg", files)
        model.replies.append(await _ute._session_smoke(model.build, model.done))

    return turn


def _use(w: Any, monkeypatch: pytest.MonkeyPatch, *turns: Any) -> _Model:
    """The REAL build session with a scripted model. ``chat`` replaces
    ``_build_session``, so a script of ``chat`` cannot test the session."""
    model = _Model(list(turns))

    def agent(build: Any, done: asyncio.Event) -> _Model:
        model.build, model.done = build, done
        return model

    monkeypatch.setattr(_ute, "_session_agent", agent)
    monkeypatch.setattr(_ute, "_build_session", _REAL_SESSION)
    return model


@pytest.fixture
def files_saved(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, bytes]]:
    """Each file that the chat got, through ``write_artifact``."""
    import importlib

    saved: list[tuple[str, bytes]] = []

    async def write(path: str, content: Any, *, encoding: Any = "utf-8",
                    overwrite: bool = False) -> dict[str, Any]:
        saved.append((path, bytes(content)))
        return {"path": path, "size": len(content)}

    monkeypatch.setattr(importlib.import_module("acb_skills.write_artifact"),
                        "write_artifact", write)
    return saved


# ── the owner's ask, end to end ────────────────────────────────────────────


async def test_the_qr_ask_builds_repairs_saves_and_runs_again(
        chat: Any, monkeypatch: pytest.MonkeyPatch,  # noqa: F811
        files_saved: list[tuple[str, bytes]]) -> None:
    """The ask of task 6028. The call names no read scope. The first smoke
    round fails, and the model ends its turn. The session gives it the error
    and one more turn, and the second round passes. The first run gives the
    PNG to the chat, and the tool is saved. A second chat finds it and runs
    it with no card and no build.

    Mutations: refuse an empty ``read_scopes``, end the session with the turn
    of the model, or drop the files of the run -> red."""
    w = chat
    _qr_sandbox(w)
    model = _use(w, monkeypatch, _smoke(_qr_package(BROKEN_MAIN)),
                 _smoke(_qr_package(FIXED_MAIN)))
    told = await w.ute.build_tool(GAP, [], BRIEF, {"url": URL}, pypi=True)
    assert told.startswith("The tool of the gap"), told
    assert "in round 2" in told and f"package {PERSISTED_PKG}" in told
    # The second turn reads the error of the first round.
    assert len(model.messages) == 2 and TRACE.splitlines()[-1] in model.messages[1]
    [card] = w.cards
    assert "no data of your organization" in card["context"]
    # No reach: each capability of the build holds no scope.
    assert [tuple(m["read_scopes"]) for m in w.engine.stores.mints] == [(), (), ()]
    assert [m["write_scopes"] for m in w.engine.stores.mints] == [(), (), ()]
    [call] = w.persisted
    assert json.loads(call["files"]["tool.json"])["read_scopes"] == []
    assert w.moves == []
    assert files_saved == [("outputs/qr.png", PNG + URL.encode())]
    assert "qr.png" in told

    # A second chat: find_tools names the saved tool, and run_tool runs it.
    _store_fake(monkeypatch, w, files=call["files"], package_id=PERSISTED_PKG)
    thread = str(uuid.uuid4())
    found = await _find_in_new_thread(monkeypatch, w, PERSISTED_PKG, thread)
    ref = re.search(r"pkg:[0-9a-f-]{36}", found)
    assert ref is not None and "run_tool" in found, found
    from acb_skills.tool_packs import PACK_RUN_KEY
    from acb_skills.write_artifact import derive_artifact_context

    with bound_run(ENGINE_ORG, "orchestrator", member=ENGINE_MEMBER, thread=thread):
        derive_artifact_context(run_id="run-6028-reuse", **{PACK_RUN_KEY: "key-reuse"})
        again = await w.ute.run_tool(ref.group(0), {"url": "https://b.test"})
    assert again.startswith(f"Version 1 of the package {PERSISTED_PKG} ran"), again
    assert files_saved[1:] == [("outputs/qr.png", PNG + b"https://b.test")]
    assert len(w.cards) == 1 and len(w.persisted) == 1 and len(model.messages) == 2
    assert w.engine.stores.mints[-1]["read_scopes"] == ()


# ── 1. read_scopes ─────────────────────────────────────────────────────────


@pytest.mark.parametrize("value", [None, [], (), "", "  ", "none", "None", "null", "[]",
                                   ["none"], [""], [None], {}])
async def test_no_read_scope_is_legal_and_gives_no_reach(
        chat: Any, monkeypatch: pytest.MonkeyPatch, value: Any) -> None:  # noqa: F811
    """A tool that reads no company data names no read scope. Each way to
    say so starts the build, with an empty approval and a capability with no
    scope. The card says that the tool reads no data.

    Mutation: refuse an empty list, or read it as all scopes -> red."""
    w = chat
    _qr_sandbox(w)
    _use(w, monkeypatch, _smoke(_qr_package(FIXED_MAIN)))
    told = await w.ute.build_tool(GAP, value, BRIEF, {"url": URL})
    assert told.startswith("The tool of the gap"), (value, told)
    assert "no data of your organization" in w.cards[0]["context"]
    assert "Read scopes: ." not in w.cards[0]["detail"]
    assert {tuple(m["read_scopes"]) for m in w.engine.stores.mints} == {()}


async def test_a_missing_read_scopes_argument_is_legal(
        chat: Any, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    w = chat
    _qr_sandbox(w)
    _use(w, monkeypatch, _smoke(_qr_package(FIXED_MAIN)))
    told = await w.ute.build_tool(gap_id=GAP, brief=BRIEF, inputs={"url": URL})
    assert told.startswith("The tool of the gap"), told


@pytest.mark.parametrize(("value", "want"), [
    (["crm:read"], ("crm:read",)),
    ("crm:read", ("crm:read",)),
    ('["crm:read"]', ("crm:read",)),
    ("crm:read, projects:read", ("crm:read", "projects:read")),
    (["crm:read", None, ""], ("crm:read",)),
    ([" crm:read "], ("crm:read",)),
])
def test_a_named_scope_is_read_in_each_form(value: Any, want: Any) -> None:
    """The model can send a JSON text or one name in place of a list.
    Mutation: take the list form only -> red."""
    assert _ute._clean_scopes(value) == want


@pytest.mark.parametrize("value", [
    "all", "*", ["*"], "crm", ["crm:write"], ["crm:read", "everything"], [7], 7, True,
    {"crm:read": True}, ["crm:read"] * 9, '{"read_scopes": []}', "[broken",
    "connections:read", ["none", "mail:read"], [["crm:read"]],
])
async def test_a_value_that_names_no_door_scope_refuses(
        chat: Any, value: Any) -> None:  # noqa: F811
    """The forgiving read never grants a scope that the call did not name. A
    name off the list refuses the whole call, before the card, and the text
    says what to send.

    Mutation: drop an unknown name, or read it as every scope -> red."""
    w = chat
    told = await w.ute.build_tool(GAP, value, BRIEF, INPUTS)
    assert told.startswith("build_tool refused: read_scopes"), (value, told)
    assert "Call build_tool again" in told and "[]" in told and "crm:read" in told
    assert w.reads == 0 and w.cards == [] and not w.broker.calls


def test_an_empty_capability_reaches_no_route_of_the_door() -> None:
    """The fence of "no reach". A capability with no scope gets 403
    ``sandbox_scope`` on each route of the door.

    Mutation: read an empty scope list as every scope in the door -> red."""
    from acb_auth import agent_oauth, deps, sandbox_capabilities
    from acb_common import app_manifests
    from fastapi import HTTPException

    assert app_manifests.SANDBOX_ROUTES, "the list is not empty"
    for scope in app_manifests.SANDBOX_READ_SCOPES | app_manifests.SANDBOX_WRITE_SCOPES:
        assert agent_oauth.scope_holds((), scope) is False
    import datetime as dt

    nothing = sandbox_capabilities.Capability(
        token_sha256="a" * 64, organization_id=ENGINE_ORG, member_email=ENGINE_MEMBER,
        run_id="r", thread_id="t", phase="run", app_id=None, version=None, read_scopes=(),
        write_scopes=(), expires_at=dt.datetime.now(dt.UTC), seconds_left=60)
    for method, template in app_manifests.SANDBOX_ROUTES:
        with pytest.raises(HTTPException) as refused:
            deps._sandbox_gate(nothing, method, template, b"")
        assert refused.value.status_code == 403, (method, template)


@pytest.mark.parametrize("value", ["[]", "crm:read", None, [], ["crm:read"]])
def test_the_tool_schema_lets_each_form_through(value: Any) -> None:
    """The model calls the tool through its schema, and MAF checks the
    arguments first. A JSON text must reach the tool, or the model reads a
    fixed error of MAF and nothing of ours.

    Mutation: annotate ``read_scopes`` as ``list[str] | None`` -> red."""
    from orchestrator import _tool_injection as ti

    [made] = ti._as_agent_tools([_ute.build_tool])
    made.input_model.model_validate({"gap_id": GAP, "brief": BRIEF, "read_scopes": value})
    made.input_model.model_validate({"gap_id": GAP, "brief": BRIEF, "inputs": '{"a": 1}'})


async def test_inputs_as_json_text_are_an_object(
        chat: Any, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    w = chat
    _qr_sandbox(w)
    _use(w, monkeypatch, _smoke(_qr_package(FIXED_MAIN)))
    told = await w.ute.build_tool(GAP, [], BRIEF, json.dumps({"url": URL}))
    assert told.startswith("The tool of the gap"), told


def test_the_texts_of_the_model_say_that_no_scope_is_legal() -> None:
    """The tool text, the gap sentences and the session text all say what a
    tool with no company data sends. Mutation: drop the words -> red."""
    from orchestrator import tool_gap_path as tgp

    doc = " ".join((_ute.build_tool.__doc__ or "").split())
    assert "reads no data of this organization" in doc
    for say in (tgp.SAY_BUILD, tgp.SAY_BUILD_CARD):
        assert "[] when it reads no data of this organization" in say
    task = _ute._session_task("a need", BRIEF, ())
    assert "The approved read scopes: none" in task and "GET /" not in task
    assert "`read_scopes` is `[]`" in task


# ── 2. the rounds of a build ───────────────────────────────────────────────


def _failing(w: Any, output: str = TRACE) -> None:
    from orchestrator import sandbox_broker as sb

    passing(w.broker)
    plain = w.broker.on_exec

    def run(command: str, env_file: Any) -> Any:
        if command == w.ute.SMOKE_COMMAND and "BROKEN" in (
                w.broker.tool_data / "pkg" / "main.py").read_text(encoding="utf-8"):
            return sb.ExecResult(1, output, len(output), False, 0.1)
        return plain(command, env_file)

    w.broker.on_exec = run


def _files(*, broken: bool) -> dict[str, bytes]:
    return package_files(lock="", main_py=b"# BROKEN\n" if broken else b"print('ok')\n")


async def test_a_model_that_ends_its_turn_gets_the_error_and_goes_on(
        chat: Any, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    """The cause of "failed after 1 smoke round". The model read the failed
    round and ended its turn with a text, and that ended the build. Now the
    session sends it the error in the untrusted frame, and it repairs.

    Mutation: end the session with the turn of the model -> 1 round -> red."""
    w = chat
    _failing(w)
    model = _use(w, monkeypatch, _smoke(_files(broken=True)), _smoke(_files(broken=True)),
                 _smoke(_files(broken=False)))
    told = await w.ute.build_tool(GAP, ["crm:read"], BRIEF, INPUTS)
    assert told.startswith("The tool of the gap") and "in round 3" in told, told
    assert len(model.messages) == 3 and model.sessions == 1
    for message in model.messages[1:]:
        assert "AttributeError" in message and "<<<SANDBOX OUTPUT" in message
        assert "smoke_exit_code" in message and "call smoke_test again" in message
    # The note of the frame stays outside the frame, so no output line can
    # read as text of the engine.
    assert model.messages[1].index("smoke_exit_code") < model.messages[1].index(
        "<<<SANDBOX OUTPUT")


async def test_the_rounds_stay_three_and_the_turns_are_bounded(
        chat: Any, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    """The cap of decision 8 does not move: three rounds. A model that never
    calls ``smoke_test`` gets at most :data:`SESSION_TURNS_MAX` turns.

    Mutation: loop with no cap of turns -> the script runs on -> red."""
    w = chat
    _failing(w)
    model = _use(w, monkeypatch, *[_smoke(_files(broken=True)) for _ in range(9)])
    told = await w.ute.build_tool(GAP, ["crm:read"], BRIEF, INPUTS)
    assert told.startswith("The build of the gap") and "after 3 smoke round(s)" in told, told
    assert len(model.messages) == 3

    idle = _use(w, monkeypatch)
    w.answers = [True]
    started = time.monotonic()
    told = await w.ute.build_tool(GAP, ["crm:read"], BRIEF, INPUTS)
    assert len(idle.messages) == w.ute.SESSION_TURNS_MAX
    assert "build_no_pass" in told and "0 smoke round(s)" in told, told
    assert time.monotonic() - started < 60


async def test_a_fault_of_the_model_is_seen_and_gets_one_more_turn(
        chat: Any, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    """The old session dropped a fault of the model with no line. Now the
    fault has a line with its class, and the model gets one more turn in a
    new session, with the whole task again. Two faults end the build with
    their own code.

    Mutation: suppress the fault -> no line and no code -> red."""
    w = chat
    passing(w.broker)
    seen: list[dict[str, Any]] = []
    monkeypatch.setattr(w.ute._log, "warning",
                        lambda event, **kw: seen.append({"event": event, **kw}))

    async def boom(model: Any) -> None:
        raise ConnectionError("the model did not answer: secret-text")

    model = _use(w, monkeypatch, boom, _smoke(_files(broken=False)))
    told = await w.ute.build_tool(GAP, ["crm:read"], BRIEF, INPUTS)
    assert told.startswith("The tool of the gap"), told
    assert model.sessions == 2 and BRIEF in model.messages[1]
    [line] = [one for one in seen if one["event"] == "user_tool_build.session_fault"]
    assert line["error"] == "ConnectionError" and "secret-text" not in str(seen)

    _use(w, monkeypatch, boom, boom, _smoke(_files(broken=False)))
    w.answers = [True]
    told = await w.ute.build_tool(GAP, ["crm:read"], BRIEF, INPUTS)
    assert "build_session_fault" in told and "secret-text" not in told, told
    assert w.ute.plain_reason("build_session_fault") in told


async def test_a_build_out_of_time_says_so(
        chat: Any, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    """A build that stops at its time after a failed round names the time.
    Before, it read as "smoke_exit_code after 1 round".

    Mutation: give the class of the last round -> red."""
    w = chat
    _failing(w)

    async def slow(model: Any) -> None:
        await _smoke(_files(broken=True))(model)
        model.build.deadline = time.monotonic() + 0.05
        await asyncio.sleep(3600)

    _use(w, monkeypatch, slow)
    real_wait = asyncio.wait

    async def wait(fs: Any, **kw: Any) -> Any:
        # The deadline moves while the session waits, so the wait is short.
        if "timeout" in kw and kw["timeout"] and kw["timeout"] > 5:
            kw["timeout"] = 0.5
        return await real_wait(fs, **kw)

    monkeypatch.setattr(w.ute.asyncio, "wait", wait)
    told = await w.ute.build_tool(GAP, ["crm:read"], BRIEF, INPUTS)
    assert "(build_budget)" in told and w.ute.plain_reason("build_budget") in told, told


async def test_a_docker_fault_is_not_a_fault_of_the_code(
        chat: Any, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    """A ``docker exec`` that failed in Docker gives no exit code. It read as
    "the tool stopped with an error". Now it is a fault of the sandbox, and
    the model is told to call ``smoke_test`` again.

    Mutation: read a missing exit code as ``smoke_exit_code`` -> red."""
    from orchestrator import sandbox_broker as sb

    w = chat
    passing(w.broker)
    plain = w.broker.on_exec
    broken = [True]

    def run(command: str, env_file: Any) -> Any:
        if command == w.ute.SMOKE_COMMAND and broken:
            broken.pop()
            return sb.ExecResult(None, "", 0, False, 0.1, restarted=True,
                                 message=sb.RESTART_MESSAGE)
        return plain(command, env_file)

    w.broker.on_exec = run
    model = _use(w, monkeypatch, _smoke(_files(broken=False)), _smoke(_files(broken=False)))
    told = await w.ute.build_tool(GAP, ["crm:read"], BRIEF, INPUTS)
    assert told.startswith("The tool of the gap"), told
    assert "sandbox_failed" in model.replies[0] and "smoke_exit_code" not in model.replies[0]
    assert "nothing is wrong with the code" in model.replies[0]


def test_the_session_text_names_the_packages_and_the_files() -> None:
    """The build model reads which packages the image holds, so it writes no
    lock line for ``qrcode`` (the licence rule refuses that line). It also
    reads where a file for the member goes.

    Mutation: drop the list from the session text -> red."""
    from acb_common.studio_runtime import SANDBOX_MODULES

    text = _ute._session_instructions()
    for module in SANDBOX_MODULES.values():
        assert module in text, module
    assert "/workspace/outputs/" in text and "PNG" in text


def test_the_session_reads_the_names_of_the_inputs() -> None:
    """The first run uses the inputs of the call, and the build model never
    saw them. So its ``input_schema`` could miss them. It now reads each name
    and its kind, and no value.

    Mutation: drop the names, or send the values -> red."""
    build = SimpleNamespace(inputs_shape=_ute._inputs_shape(
        {"url": "https://secret.test", "size": 3, "tags": ["a"]}))
    task = _ute._session_task("a need", BRIEF, (), inputs_shape=build.inputs_shape)
    assert "url (text)" in task and "size (number)" in task and "tags (list)" in task
    assert "secret.test" not in task


# ── 3. a failed build leaves its gap open ──────────────────────────────────


async def test_a_failed_build_leaves_the_gap_open_until_the_third(
        chat: Any, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    """A failed build leaves its gap ``no_match``, so the member can try
    again. The third failed build of one need closes it. Then a call
    refuses before the card, and says what to tell the member.

    Mutations: close the gap on the first failure, or never close it -> red."""
    w = chat
    _failing(w)
    w.answers = [True, True, True, True]
    for closed in (False, False, True):
        _use(w, monkeypatch, *[_smoke(_files(broken=True)) for _ in range(3)])
        told = await w.ute.build_tool(GAP, ["crm:read"], BRIEF, INPUTS)
        assert told.startswith("The build of the gap"), told
        assert w.moves == (["build_failed"] if closed else []), w.moves
        assert ("call build_tool again" in told) is (not closed), told
        assert "in one plain sentence" in told and w.ute.plain_reason("smoke_exit_code") in told
    cards = len(w.cards)
    told = await w.ute.build_tool(GAP, ["crm:read"], BRIEF, INPUTS)
    assert told.startswith("build_tool refused: the gap") and "3 times" in told, told
    assert "Do not call build_tool again" in told and "in one plain sentence" in told
    assert len(w.cards) == cards, "no card shows"


@pytest.mark.parametrize("tries", [0, 1])
async def test_a_retry_in_a_later_turn_of_the_chat(
        chat: Any, tries: int, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    """"Try again" is a new turn, and so a new run. A gap of an earlier run
    of this chat starts a build only when a build of it ran before. With no
    build, SBX-F8 stands: the lookup must be in this run.

    Mutation: drop the run check, or keep it for a retry -> red."""
    w = chat
    monkeypatch.setattr(w.ute, "_ASKED_GAPS", {})
    w.gaps = [gap_row(thread=w.engine.thread, run_id="run-earlier")]
    w.tries = tries
    told = await w.ute.build_tool(GAP, ["crm:read"], BRIEF, INPUTS)
    if tries:
        assert told.startswith("The tool of the gap"), told
        assert len(w.cards) == 1
    else:
        assert told.startswith("build_tool refused: the gap") and "find_tools" in told, told
        assert w.cards == []


async def test_a_retry_always_shows_the_card(
        chat: Any, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    """A retry of a gap of an earlier run shows the card, with the inline
    flag on too: the record of a typed ask belongs to its own run.

    Mutation: let a retry build inline -> red."""
    w = chat
    monkeypatch.setattr(w.ute, "inline_on", lambda org: True)
    monkeypatch.setattr(w.ute, "_ASKED_GAPS", {})
    w.gaps = [gap_row(thread=w.engine.thread, run_id="run-earlier")]
    w.tries = 1
    told = await w.ute.build_tool(GAP, ["crm:read"], BRIEF, INPUTS)
    assert len(w.cards) == 1 and told.startswith("The tool of the gap"), told


async def test_a_stop_of_the_member_leaves_the_gap_open(
        chat: Any, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    """A Stop of the member is no failure. The gap stays open."""
    w = chat

    async def hang(model: Any) -> None:
        await asyncio.sleep(3600)

    _use(w, monkeypatch, hang)
    task = asyncio.ensure_future(w.ute.build_tool(GAP, ["crm:read"], BRIEF, INPUTS))
    async with asyncio.timeout(20):
        while not any(c[0] == "acquire" for c in w.broker.calls):
            await asyncio.sleep(0.01)
    await asyncio.sleep(0.05)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert w.moves == []


# ── 4. a container that does not settle ────────────────────────────────────


class _SlowDocker(FakeDocker):
    """``FakeDocker`` whose keep-alive probe gives each answer of *probes*
    first. An empty text is a container that shows no process yet."""

    def __init__(self, probes: list[Any]) -> None:
        super().__init__()
        self.probes = list(probes)

    async def run(self, args: Any, *, timeout: float) -> Any:
        from orchestrator import sandbox_broker as sb

        if args[0] == "exec" and sb.PID_PROBE in list(args) and self.probes:
            self.calls.append(list(args))
            got = self.probes.pop(0)
            return got if isinstance(got, sb.DockerResult) else sb.DockerResult(0, got, "")
        return await super().run(args, timeout=timeout)


async def _start(monkeypatch: pytest.MonkeyPatch, tmp_path: Any, probes: list[Any],
                 **over: Any) -> Any:
    from orchestrator import sandbox_broker as sb

    configure_env(monkeypatch, tmp_path)
    monkeypatch.setattr(sb, "_SETTLE_WAIT_S", 0.0, raising=False)
    docker = _SlowDocker(probes)
    for key, value in over.items():
        setattr(docker, key, value)
    broker = sb.SandboxBroker(docker=docker)  # type: ignore[arg-type]
    with bound_run(ENGINE_ORG, thread="t-6028"):
        try:
            return docker, await broker.acquire(), None
        except sb.SandboxError as exc:
            return docker, None, exc


async def test_a_slow_start_settles(monkeypatch: pytest.MonkeyPatch, tmp_path: Any) -> None:
    """A container that shows no process yet gets a few more looks, and no
    second container. Mutation: probe once -> red."""
    docker, handle, fault = await _start(monkeypatch, tmp_path, ["", ""])
    assert fault is None and handle.keepalive_pid == 7
    assert len(docker.runs()) == 1 and docker.removals() == []


async def test_a_start_that_does_not_settle_gets_one_fresh_container(
        monkeypatch: pytest.MonkeyPatch, tmp_path: Any) -> None:
    """The first container never answers the probe. The broker removes it,
    and one fresh container starts. Mutation: raise at once -> red."""
    from orchestrator import sandbox_broker as sb

    dead = sb.DockerResult(1, "", "Error response from daemon: container is not running")
    docker, handle, fault = await _start(monkeypatch, tmp_path, [dead])
    assert fault is None and handle.keepalive_pid == 7
    runs = docker.runs()
    assert len(runs) == 2 and docker.removals() == ["cid-1"]
    assert handle.container_id == "cid-2" and runs[0] == runs[1], "the same start again"
    verbs = [c[0] for c in docker.calls if c[0] in ("run", "rm")]
    assert verbs == ["run", "rm", "run"], "the first one is gone before the second"


async def test_a_second_start_that_does_not_settle_is_the_end(
        monkeypatch: pytest.MonkeyPatch, tmp_path: Any) -> None:
    """Two containers, and no more. Both are removed.
    Mutation: try for ever, or leave the second container -> red."""
    from orchestrator import sandbox_broker as sb

    dead = sb.DockerResult(1, "", "Error response from daemon: container is not running")
    docker, handle, fault = await _start(monkeypatch, tmp_path, [dead] * 20)
    assert handle is None and isinstance(fault, sb.SandboxUnavailable)
    assert len(docker.runs()) == 2 and docker.removals() == ["cid-1", "cid-2"]


async def test_a_failed_docker_run_is_not_tried_again(
        monkeypatch: pytest.MonkeyPatch, tmp_path: Any) -> None:
    """Only a container that does not settle gets the second try. A
    ``docker run`` that fails ends the start, as before."""
    docker, handle, fault = await _start(monkeypatch, tmp_path, [], fail_run=True)
    assert handle is None and fault is not None
    assert len(docker.runs()) == 1


async def test_a_sandbox_that_does_not_start_gives_a_plain_answer(
        chat: Any, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    """``SandboxUnavailable`` at the start went through ``build_tool`` raw.
    The model read an error text of the broker. Now it reads the answer of a
    build that did not start, and the gap stays open.

    Mutation: drop ``SandboxUnavailable`` from the except -> raises -> red."""
    from orchestrator import sandbox_broker as sb

    w = chat

    async def unsettled() -> Any:
        raise sb.SandboxUnavailable("The sandbox container did not settle after start.")

    monkeypatch.setattr(w.broker, "acquire_tool", unsettled)
    told = await w.ute.build_tool(GAP, ["crm:read"], BRIEF, INPUTS)
    assert told.startswith("build_tool could not start the build"), told
    assert "did not settle" not in told and "in one plain sentence" in told
    assert "call build_tool again" in told and w.moves == []

    _store_fake(monkeypatch, w)
    ran = await w.ute.run_tool(f"pkg:{w.stored.package_id}", INPUTS)
    assert ran.startswith("run_tool could not start the run"), ran
    assert "did not settle" not in ran


# ── 5. the answers ─────────────────────────────────────────────────────────


@pytest.mark.parametrize("why", ["not_found", "not_no_match", "other_run", "too_old",
                                 "in_work", "tried_out", "not_a_gap_id"])
def test_each_gap_refusal_names_the_next_call(why: str) -> None:
    """Each refusal says the exact next call, or that there is none. One
    that ends the try also gives the one sentence for the member.

    Mutation: give one generic text for each code -> red."""
    told = _ute._refused_gap(GAP, why)
    assert told.startswith("build_tool refused: the gap") and "Nothing started." in told
    if why == "in_work":
        assert "Do not call build_tool again" in told and "find_tools" not in told
    elif why == "tried_out":
        assert "in one plain sentence" in told and "find_tools" not in told
    else:
        assert "Call find_tools" in told and "Then call build_tool" in told


async def test_a_refused_card_gives_the_member_one_sentence(chat: Any) -> None:  # noqa: F811
    w = chat
    w.answers = [False]
    told = await w.ute.build_tool(GAP, [], BRIEF, INPUTS)
    assert told.startswith("The member did not approve the build")
    assert "in one plain sentence" in told and "ask again" in told


async def test_each_failed_answer_holds_no_output(
        chat: Any, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    """The error text goes to the build model only. The chat reads fixed
    text, as task 5539 says."""
    w = chat
    _failing(w, output="Traceback: the row of Asha\n")
    _use(w, monkeypatch, *[_smoke(_files(broken=True)) for _ in range(3)])
    told = await w.ute.build_tool(GAP, ["crm:read"], BRIEF, INPUTS)
    assert "Asha" not in told and "Traceback" not in told
    assert CHAT_RUN not in told


# ── 6. the files of a run ──────────────────────────────────────────────────


async def test_the_files_of_a_run_are_bounded(
        chat: Any, monkeypatch: pytest.MonkeyPatch,  # noqa: F811
        files_saved: list[tuple[str, bytes]]) -> None:
    """The chat gets the files that ``compute_run`` gives: a flat name, a
    known suffix, at most 5 files, 1 MB each and 3 MB in all. A dir and any
    other suffix stay out, and so does ``result.json``. A smoke round gives
    no file.

    Mutation: drop the suffix rule, the size rule or the count -> red."""
    from orchestrator import sandbox_broker as sb

    w = chat
    passing(w.broker)
    plain = w.broker.on_exec

    def run(command: str, env_file: Any) -> Any:
        got = plain(command, env_file)
        if command == w.ute.SMOKE_COMMAND:
            out = w.broker.tool_data / "outputs"
            (out / "sub").mkdir(exist_ok=True)
            (out / "sub" / "deep.png").write_bytes(b"x")
            (out / "run.sh").write_bytes(b"x")
            (out / "page.html").write_bytes(b"x")
            (out / "big.png").write_bytes(b"x" * (sb.COMPUTE_MAX_FILE_BYTES + 1))
            for n in range(sb.COMPUTE_MAX_FILES + 3):
                (out / f"f{n}.csv").write_bytes(b"a,b\n")
        return got

    w.broker.on_exec = run
    _use(w, monkeypatch, _smoke(_files(broken=False)))
    told = await w.ute.build_tool(GAP, ["crm:read"], BRIEF, INPUTS)
    assert told.startswith("The tool of the gap"), told
    assert [p for p, _ in files_saved] == [f"outputs/f{n}.csv"
                                           for n in range(sb.COMPUTE_MAX_FILES)]
    assert "run.sh" not in told and "page.html" not in told


async def test_a_run_with_no_file_changes_no_answer(
        chat: Any, files_saved: list[tuple[str, bytes]]) -> None:  # noqa: F811
    from acb_common.tool_refusals import data

    w = chat
    told = await w.ute.build_tool(GAP, ["crm:read"], BRIEF, INPUTS)
    assert told == w.ute.SAVED.format(gap=GAP, rounds=1, version=1, package=PERSISTED_PKG,
                                      result=data('{"pages": 2}'))
    assert files_saved == []
