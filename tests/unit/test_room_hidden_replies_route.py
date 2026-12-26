"""Task 6875: the stream door and the executor with a reply that one person may not read.

Spec: ``project-docs/specs/groups_sessions_authority.md`` §4. The database half
is ``test_room_hidden_replies_r8.py``. Hermetic: no SQL. The route is the REAL
``run_agent_stream_endpoint``, with the edges of ``test_steer_follow_up.py`` faked.

Mutations this suite catches (R7): the turns of the browser kept, the note not
sent, ``close_files`` not passed, and a file tool or a delegated run that still
gets a folder.
"""
from __future__ import annotations

import ast
import inspect
from typing import Any

import pytest

from tests.unit.test_profile_block_room_route import _room
from tests.unit.test_steer_follow_up import _ALICE, _body, _post, world  # noqa: F401


@pytest.mark.parametrize("hidden", [frozenset(), frozenset({"m-1"})])
def test_the_route_takes_the_turns_from_the_store_and_closes_the_files(
    world, monkeypatch, hidden,  # noqa: F811
) -> None:
    import orchestrator.executor as executor
    from gateway.routes import agent, chat

    seen: list[tuple[dict[str, Any], Any]] = []
    asked: list[Any] = []

    async def _gen():
        yield "unused"

    def _run(agent_name: str, payload: dict[str, Any], **kw: Any):
        seen.append((dict(payload), kw.get("close_files")))
        return _gen()

    async def _hidden(*_a: Any) -> frozenset[str]:
        return hidden

    async def _reader(*_a: Any) -> None:
        return None

    def _store(*_a: Any, **kw: Any) -> list[dict[str, str]]:
        asked.append(kw["skip"])
        return [{"role": "user", "content": "from the store"}]

    room = _room("private", [_ALICE, "bo@steer.test"])
    monkeypatch.setattr(agent, "_resolve_room", lambda *_a, **_k: room)
    monkeypatch.setattr(chat, "replies_hidden_in_room", _hidden)
    monkeypatch.setattr(chat, "reader_access", _reader)
    monkeypatch.setattr(agent, "_stored_history", _store)
    monkeypatch.setattr(executor, "run_agent_stream", _run)
    body = _body("t-room", "Hello")
    body["payload"]["messages"] = [{"role": "assistant", "content": "the secret"}]
    code, _ = _post(body)
    assert code == 200
    (payload, close_files), = seen
    assert close_files is bool(hidden)
    if hidden:
        assert payload["messages"] == [{"role": "user", "content": "from the store"}]
        assert agent.HIDDEN_REPLIES_NOTE in payload["system_context"]
        assert asked == [hidden]
    else:
        assert payload["messages"][0]["content"] == "the secret"
        assert agent.HIDDEN_REPLIES_NOTE not in str(payload.get("system_context"))


def _calls(fn: Any, name: str) -> list[dict[str, str]]:
    tree = ast.parse(inspect.getsource(fn).lstrip())
    return [
        {k.arg: ast.unparse(k.value) for k in node.keywords if k.arg}
        for node in ast.walk(tree)
        if isinstance(node, ast.Call) and getattr(node.func, "id", "") == name
    ]


def test_the_executor_gives_no_folder_to_the_run_or_its_helpers() -> None:
    import orchestrator.executor as executor

    (bound,) = _calls(executor.run_agent_stream, "bind_artifact_context")
    assert bound["workspace_root"] == "'' if close_files else _effective_ws"
    assert bound["files_closed"] == "close_files"
    source = inspect.getsource(executor)
    assert "if close_files and _is_copilot_sdk:" in source
    assert '"" if artifact_context().get("files_closed") else _sub_agent_dir' in source


async def test_a_file_tool_refuses_with_no_folder() -> None:
    from acb_skills.write_artifact import (
        artifact_context,
        bind_artifact_context,
        derive_artifact_context,
        enter_artifact_context,
        reset_artifact_context,
        write_artifact,
    )

    token = enter_artifact_context()
    try:
        bind_artifact_context(session_id="t", agent_name="orchestrator", run_id="r",
                              workspace_root="", files_closed=True)
        derive_artifact_context(run_id="r2")
        assert artifact_context()["files_closed"] is True
        fn = getattr(write_artifact, "func", write_artifact)
        out = fn("outputs/a.md", "x")
        out = await out if inspect.isawaitable(out) else out
        assert "workspace" in str(out).lower()
    finally:
        reset_artifact_context(token)
