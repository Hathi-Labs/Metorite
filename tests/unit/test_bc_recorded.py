"""BC-OP-5: each BC tool against each recorded fixture (§3.8.15.8).

A recording is the scrubbed answers of a real Business Central, in
``apps/connectors/tally_bridge/fixtures/bc/recorded/``. While there is none,
the suite skips and says why. A SYNTHETIC match never counts as a pass of a
recorded case (``apps/connectors/AGENTS.md`` rule 5).
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from tests.unit.bc_replay_server import EXPECTED_ERRORS, RECORDED, labels, replay
from tests.unit.test_bc_tools import AMOUNTS, CALLS

NO_RECORDING = (
    "No recording of a real Business Central yet. A person runs recorder/record_bc.py "
    "on a BC container or a BC test server (fixtures/bc/recorded/README.md). "
    "No Windows host runs BcContainerHelper for CI (§3.8.15.8)."
)


def _keys(tool: str, args: dict) -> set[str]:
    if tool == "bc_companies":
        return {"name", "display_name", "open"}
    keys = set(CALLS[tool][1])
    if tool == "bc_totals" and args.get("type") != "gl":
        keys = {"currency", "documents", "amount_excl_tax", "amount_incl_tax", "by_status"}
    if tool == "bc_sales_documents" and args.get("type") == "invoice":
        keys |= {"due_date", "remaining"}
    return keys


async def assert_each_tool_answers_its_shape(folder: Path, label: str) -> list:
    """Replay one run. Each call gives its shape, or the error that the real
    server gave when that error is a normal one."""
    results = await replay(folder, label)
    assert results, f"the recording '{label}' holds no tool call"
    for call, code, answer in results:
        what = f"{label}: {call['tool']} {call['args']}"
        assert code == call["code"], f"{what}: recorded {call['code']}, now {code}: {answer}"
        if code != "ok":
            assert code in EXPECTED_ERRORS, f"{what}: {code}. The reader or the tool needs a fix."
            continue
        assert answer["count"] == len(answer["rows"]) == call["count"], what
        for row in answer["rows"]:
            assert set(row) == _keys(call["tool"], call["args"]), what
            for field in AMOUNTS & set(row):
                assert row[field] is None or re.fullmatch(r"-?[0-9]+(\.[0-9]+)?", row[field]), what
    return results


def assert_the_recording_holds_rows(results: list) -> None:
    """A recording with no data proves nothing (§3.8.15.7, condition 3)."""
    rows: dict[str, int] = {}
    for call, code, answer in results:
        if code == "ok":
            rows[call["tool"]] = rows.get(call["tool"], 0) + answer["count"]
    wanted = {"bc_customer_ledger"}
    if any(c["tool"] == "bc_customers" and code == "ok" for c, code, _ in results):
        wanted |= {"bc_customers", "bc_balance_at_date"}
    empty = sorted(t for t in wanted if not rows.get(t))
    assert not empty, f"no rows from {empty}. Record again with other inputs or dates."


@pytest.mark.parametrize("label", labels(RECORDED) or [None])
async def test_each_bc_tool_answers_its_shape_against_the_recording(label):
    if label is None:
        pytest.skip(NO_RECORDING)
    assert_the_recording_holds_rows(await assert_each_tool_answers_its_shape(RECORDED, label))
