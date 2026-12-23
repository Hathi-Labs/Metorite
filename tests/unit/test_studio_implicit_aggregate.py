"""WS-STU BRAIN-2b: a declared list answers an aggregate (no database).

Spec: ``project-docs/specs/ai_studio_rows/BRAIN-2b.md``. The real database
cases are in ``test_studio_implicit_aggregate_r8.py``.

Mutations that turn a case red:

* I1. ``invoke._wants_sums``: drop the test of the flag, or of the verb.
* I2. ``invoke._run_object_list``: ask ``_wants_sums`` there, so a run sums.
"""

from __future__ import annotations

import inspect
import json
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common.studio_manifest import parse_uses
from gateway.routes.studio import invoke

SUMS = json.dumps({"measures": [{"op": "count"}]}).encode()


def _out(sums: bool = True) -> Any:
    return invoke._Outcome(action="find", sums=sums)


@pytest.mark.parametrize("uses,raw,sums,wants", [
    ("object:claim.list", SUMS, True, True),
    ("object:claim.list", b'{"group_by":{"field":"a"}}', True, True),
    ("object:claim.list", SUMS, False, False),
    ("object:claim.list", b'{"limit":1}', True, False),
    ("object:claim.list", b"", True, False),
    ("object:claim.list", b"[]", True, False),
    ("object:claim.get", SUMS, True, False),
    ("object:claim.tree", SUMS, True, False),
])
def test_only_a_list_with_a_measure_or_a_group_sums(uses, raw, sums, wants) -> None:
    """Mutation I1 -> red."""
    assert invoke._wants_sums(parse_uses(uses), raw, _out(sums)) is wants


async def test_a_run_with_run_as_gets_the_refusal_of_a_list() -> None:
    """Mutation I2 -> red. The run calls ``_run_object_list`` itself, so the
    body is refused before any read."""
    out = _out()
    await invoke._run_object_list(None, None, parse_uses("object:claim.list"), SUMS, out, None)  # type: ignore[arg-type]
    assert out.query_error is not None and out.aggregate is None
    users = [n for n, f in inspect.getmembers(invoke, inspect.isfunction)
             if f.__module__ == invoke.__name__ and "_wants_sums(" in inspect.getsource(f)]
    assert sorted(users) == ["_run_executor", "_wants_sums"]


def test_the_group_keys_read_as_relation_cells() -> None:
    group = SimpleNamespace(key="r1")
    cell = SimpleNamespace(key="r1", key2="r2")
    one = invoke._group_records({"field": "a"}, SimpleNamespace(cells=(), groups=[group]))
    assert [r.data for r in one] == [{"a": {"id": "r1"}}]
    two = invoke._group_records([{"field": "a"}, {"field": "b"}],
                                SimpleNamespace(cells=(cell,), groups=[group]))
    assert [r.data for r in two] == [{"a": {"id": "r1"}, "b": {"id": "r2"}}]
    assert [r.data for r in invoke._group_records(None, SimpleNamespace(cells=(), groups=[group]))
            ] == [{}]


def test_the_audit_row_names_the_aggregate_only_for_a_summed_list() -> None:
    out = _out()
    assert "mode" not in invoke._audit_detail(out)
    out.uses, out.summed_list = "object:claim.list", True
    detail = invoke._audit_detail(out)
    assert (detail["uses"], detail["mode"]) == ("object:claim.list", "aggregate")
