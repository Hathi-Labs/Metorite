"""The safe test of a workflow (FO-61a, ``workflows_app.md`` §16.5).

A safe test walks the graph and sends nothing. Only the types of
:data:`SAFE_RUN_TYPES` run. Each other type gives a stand-in output with the
mark ``test_stub``, also a type that a later slice adds, because the list names
what runs and never what stops. A step that holds sample data (FO-61b) gives that
data in place of the stand-in. The runner asks :func:`stand_in` before the
pause check, so a safe test never pauses. :func:`safe_services` closes each
seam that acts, so a miss in that gate fails the step and sends nothing.

Fence: ``tests/unit/test_workflows_safe_test.py``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, NoReturn

from gateway.routes.workflows.engine.handlers import NodeExecutionError, NodeServices
from gateway.routes.workflows.engine.templating import collect_refs, lookup_path

#: ``workflow_runs.run_mode`` of a safe test. NULL is every other run.
RUN_MODE_SAFE = "safe"

#: The step types that a safe test runs. Each one only reads the run state.
#: ``module`` is not here: it runs the Python of a member, and its runner is no
#: sandbox (``engine/modules.py``), so its code could reach the network.
SAFE_RUN_TYPES = frozenset({"trigger", "condition", "set", "output"})

#: The mark on the output of a step that did not run.
STUB_KEY = "test_stub"

#: On the result of a step that gave the stand-in output (task 6794). It is a key of the result,
#: as :data:`SAMPLE_KEY` is. :data:`STUB_KEY` is in the output, and a run input can hold it too.
STAND_IN_KEY = "stand_in"

#: On the result of a step that read a stand-in: the ids of the steps with no data.
NO_DATA_KEY = "no_data_from"

#: On the result of a step that gave its sample data (FO-61b). It is a key of the
#: result, beside ``output``, so no key of the member's own data collides with it.
SAMPLE_KEY = "sample_data"

#: The key of the sample data on a block of the run model of a SAFE run. Only
#: ``graph.add_pins`` writes it, and a real run never reads it.
BLOCK_PIN_KEY = "pin"

_CLOSED = "A safe test does not run this step."


def takes_pin(ntype: str) -> bool:
    """True for a step type that a safe test does not run, so it takes sample data."""
    return ntype not in SAFE_RUN_TYPES


@dataclass(frozen=True, slots=True)
class StandIn:
    """What a step that did not run gives to the next step. ``sample`` is True
    for the member's own data. ``output`` is then any JSON value, also None."""

    output: Any
    sample: bool = False


def stand_in(block: dict[str, Any]) -> StandIn | None:
    """The stand-in of a step that a safe test does not run, or None when the
    step runs. An approval passes as "yes", so the test walks on. The runner
    never reads a ``branch`` from it, so it takes no edge of a condition."""
    ntype = str(block.get("type") or "")
    if not takes_pin(ntype):
        return None
    if BLOCK_PIN_KEY in block:  # the key decides, because null is a value
        return StandIn(block[BLOCK_PIN_KEY], sample=True)
    return StandIn({**({"approved": True} if ntype == "approval" else {}), STUB_KEY: True})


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
    # Sample data is data, so a step that holds it is never named here.
    stubs = {str(b["id"]) for b in blocks if (s := stand_in(b)) is not None and not s.sample}
    for block in blocks:
        result = node_results.get(str(block["id"]))
        if stand_in(block) is not None or result is None or result["status"] == "skipped":
            continue
        # A reference to a whole stand-in finds only its mark, which is no data.
        missing = {ref.split(".")[0] for ref in collect_refs(block.get("config"))
                   if "." not in ref or not lookup_path(state, ref)[0]} & stubs
        if missing:
            result[NO_DATA_KEY] = sorted(missing)


async def _closed(*_args: Any, **_kwargs: Any) -> NoReturn:
    raise NodeExecutionError(_CLOSED)


def safe_services(actor: str, organization_id: str | None) -> NodeServices:
    """The seams of a safe test. Each one is closed."""
    return NodeServices(
        run_agent=_closed,
        run_tool=_closed,
        get_module_code=_closed,
        actor=actor,
        update_task=_closed,
        run_lifecycle_sweep=_closed,
        studio_write=_closed,
        channel_post=_closed,
        organization_id=organization_id,
        safe=True,
    )
