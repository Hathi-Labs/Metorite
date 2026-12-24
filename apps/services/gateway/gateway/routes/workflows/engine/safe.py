"""The safe test of a workflow (FO-61a, ``workflows_app.md`` §16.5).

A safe test walks the graph and sends nothing. Only the types of
:data:`SAFE_RUN_TYPES` run. Each other type gives a stand-in output with the
mark ``test_stub``, also a type that a later slice adds, because the list names
what runs and never what stops. The runner asks :func:`stand_in` before the
pause check, so a safe test never pauses. :func:`safe_services` closes each
seam that acts, so a miss in that gate fails the step and sends nothing.

Fence: ``tests/unit/test_workflows_safe_test.py``.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any, NoReturn

from gateway.routes.workflows.engine.handlers import NodeExecutionError, NodeServices
from gateway.routes.workflows.engine.templating import collect_refs, lookup_path

#: ``workflow_runs.run_mode`` of a safe test. NULL is every other run.
RUN_MODE_SAFE = "safe"

#: The step types that a safe test runs. Each one only reads the run state.
#: ``module`` runs a pure data transform (``engine/modules.py``).
SAFE_RUN_TYPES = frozenset({"trigger", "condition", "set", "output", "module"})

#: The mark on the output of a step that did not run.
STUB_KEY = "test_stub"

#: On the result of a step that read a stand-in: the ids of the steps with no data.
NO_DATA_KEY = "no_data_from"

_CLOSED = "A safe test does not run this step."


def stand_in(block: dict[str, Any]) -> dict[str, Any] | None:
    """The output of a step that a safe test does not run, or None when the
    step runs. An approval passes as "yes", so the test walks on. It holds no
    ``branch``, so it takes no edge of a condition."""
    ntype = str(block.get("type") or "")
    if ntype in SAFE_RUN_TYPES:
        return None
    return {**({"approved": True} if ntype == "approval" else {}), STUB_KEY: True}


def mark_no_data(
    services: NodeServices, blocks: list[dict[str, Any]], state: dict[str, Any],
    node_results: dict[str, Any],
) -> None:
    """In a safe test only: name the stand-ins that each step read a value from and did not find.

    A reference with no value stays as its own text (``templating.py``), so a
    condition on a stand-in still takes a branch. No data decided that branch,
    and the run must say so."""
    if not services.safe:
        return
    stubs = {nid for nid, out in state.items()
             if isinstance(out, dict) and out.get(STUB_KEY) is True}
    for block in blocks:
        result = node_results.get(str(block["id"]))
        if stand_in(block) is not None or result is None or result["status"] == "skipped":
            continue
        missing = {ref.split(".")[0] for ref in collect_refs(block.get("config"))
                   if not lookup_path(state, ref)[0]} & stubs
        if missing:
            result[NO_DATA_KEY] = sorted(missing)


async def _closed(*_args: Any, **_kwargs: Any) -> NoReturn:
    raise NodeExecutionError(_CLOSED)


def safe_services(
    actor: str,
    organization_id: str | None,
    get_module_code: Callable[[str], Awaitable[str | None]],
) -> NodeServices:
    """The seams of a safe test. Only the read of a module is live."""
    return NodeServices(
        run_agent=_closed,
        run_tool=_closed,
        get_module_code=get_module_code,
        actor=actor,
        update_task=_closed,
        run_lifecycle_sweep=_closed,
        studio_write=_closed,
        channel_post=_closed,
        organization_id=organization_id,
        safe=True,
    )
