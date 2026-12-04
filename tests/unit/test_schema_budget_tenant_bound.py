"""Task 4949: the tenant side gets the litellm bound of the schema budget.

Spec: ``project-docs/specs/customer_console.md`` §4.2 and §6(d).

The bound of task 4367 (``acb_schema_budget.install_litellm_bound``) puts a
budget on each litellm function that inlines a ``$ref``. The Console installs
it when ``customer_console.main`` loads. The gateway ``/v1`` door and the
direct arms of ``acb_llm`` (``client.complete_with_tools`` and ``context``)
call litellm in the tenant processes, and those never load the Console.
So ``acb_llm`` installs the bound when it loads.

R7 fence: each case runs in a FRESH interpreter. In the pytest process another
test can already have loaded ``customer_console.main``, which installs the
bound and would make a case pass with no install on the tenant side. A case
fails when a binding in ``_LITELLM_RESOLVERS`` is not the bound, or when the
gateway loads ``customer_console`` (CP-2b, ``test_console_dependency_boundary``).
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

_REPO = Path(__file__).resolve().parents[2]

#: The child prints, for each binding, whether it holds the bound. It also
#: prints whether the import loaded the Console.
_CHILD = r"""
import importlib, json, sys
importlib.import_module(sys.argv[1])
import acb_schema_budget as sb
held = {
    f"{module}.{name}": getattr(importlib.import_module(module), name) is bound
    for name, bound, modules in sb._LITELLM_RESOLVERS
    for module in modules
}
print("RESULT " + json.dumps({"held": held, "console": "customer_console" in sys.modules}))
"""


def _bindings_after_import(module: str) -> dict[str, object]:
    done = subprocess.run(
        [sys.executable, "-c", _CHILD, module],
        cwd=_REPO,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=240,
        check=False,
    )
    assert done.returncode == 0, done.stderr[-4000:]
    lines = [ln for ln in done.stdout.splitlines() if ln.startswith("RESULT ")]
    assert lines, done.stdout[-4000:]
    return json.loads(lines[-1].removeprefix("RESULT "))


@pytest.mark.parametrize(
    "module",
    [
        # The gateway process, with the /v1 door (`routes/v1_compat.py`).
        "gateway.main",
        # `acb_llm` alone: the orchestrator and every other caller of the arms.
        "acb_llm",
    ],
)
def test_each_litellm_resolver_is_the_bound(module: str) -> None:
    result = _bindings_after_import(module)
    held = result["held"]
    assert isinstance(held, dict) and held, result
    unbound = sorted(name for name, ok in held.items() if not ok)
    assert unbound == [], f"{module} leaves litellm resolvers unbounded: {unbound}"
    assert result["console"] is False, f"{module} loaded customer_console (CP-2b)"


def test_acb_llm_installs_the_bound_and_counts_nothing() -> None:
    """``acb_llm`` installs the bound and never counts. The ONE count stays in
    ``customer_console.main`` (``TestTheCountRunsOnce``)."""
    source = (_REPO / "packages/acb_llm/acb_llm/__init__.py").read_text(encoding="utf-8")
    assert "_schema_budget.install_litellm_bound()" in source
    for count in ("budget_rule", "request_size", "expanded_size"):
        assert count not in source, count
