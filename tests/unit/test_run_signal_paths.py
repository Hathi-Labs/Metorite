"""H-444 gap 4 (task 4692): each way a dispatched run reaches the gateway.

Spec: ``project-docs/specs/project_management_app.md`` §6.4, gap 4. The run
gate (``acb_auth.require_authenticated``) sees a run only by its signal:
``X-Run-Agent`` and ``X-Run-Task``, which ``internal_auth_headers()`` sends
inside ``run_agent_scope``. A call that leaves the scope would reach the
gateway as the member. This suite holds each path:

* a sync tool, which MAF runs with ``asyncio.to_thread``: the context is
  copied, so the signal arrives;
* a background task (``call_agent_background``): ``create_task`` copies the
  context, so the signal arrives;
* a child process (``code_tools``, ``dep_tools``, ``loader``): its env is
  ``child_env()``, which holds no internal token, so it cannot call the
  gateway as anybody;
* a sandbox: it calls the gateway with its own capability, not the signal,
  so a run mints none.

The call with the signal and no member (branch 1b) is held by the R8 suite
``test_projects_agent_dispatch_reach_r8.py``.
"""
from __future__ import annotations

import asyncio
import uuid

import pytest

TASK = str(uuid.uuid4())


@pytest.fixture
def token(monkeypatch):
    monkeypatch.setenv("GATEWAY_INTERNAL_TOKEN", "run-signal-token")


def test_a_sync_tool_in_a_thread_sends_the_signal(token) -> None:
    from acb_common.settings import internal_auth_headers, run_agent_scope

    async def go() -> dict[str, str]:
        with run_agent_scope("projects-assistant", TASK):
            return await asyncio.to_thread(internal_auth_headers)

    headers = asyncio.run(go())
    assert headers["X-Run-Agent"] == "projects-assistant"
    assert headers["X-Run-Task"] == TASK


def test_a_background_task_keeps_the_signal_after_the_scope_ends(token) -> None:
    from acb_common.settings import internal_auth_headers, run_agent_scope

    async def go() -> dict[str, str]:
        gate = asyncio.Event()

        async def later() -> dict[str, str]:
            await gate.wait()
            return internal_auth_headers()

        with run_agent_scope("projects-assistant", TASK):
            task = asyncio.create_task(later())
        gate.set()
        return await task

    headers = asyncio.run(go())
    assert (headers["X-Run-Agent"], headers["X-Run-Task"]) == ("projects-assistant", TASK)


def test_a_child_process_gets_no_internal_token(token) -> None:
    from acb_common.child_env import child_env

    env = child_env()
    assert "GATEWAY_INTERNAL_TOKEN" not in env
    assert "run-signal-token" not in env.values()


def test_a_dispatched_run_mints_no_sandbox_capability() -> None:
    from acb_auth import sandbox_capabilities
    from acb_common.settings import run_agent_scope

    async def go() -> None:
        with run_agent_scope("projects-assistant", TASK):
            await sandbox_capabilities.mint(
                org=str(uuid.uuid4()), member="m@x.test", run_id="r",
                thread_id="t", phase="run", read_scopes=())

    with pytest.raises(ValueError, match="mints no sandbox capability"):
        asyncio.run(go())
