"""LNK-OPEN-l (task 5801): no model path reads the live read of a preview.

``mcp_tools.call_read_tool`` serves the Studio preview of a page. Its answer
goes to the HTTP reply of the door (``invoke._run_live_read`` then ``_ran``),
and it is cleaned by ``shape_result``. It carries no frame and no egress mark,
so a model must never read it. Rule d of ``integrations_console.md`` §3.8.12
binds the chat, and row (l) says: if a model ever reads that answer, it needs
the frame and a mark.

Fence (R7): this test fails when a model path names ``call_read_tool``, and
when the set of callers in ``apps/`` and ``packages/`` changes.
"""
from __future__ import annotations

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
NAME = "call_read_tool"
DEFINER = "apps/services/gateway/gateway/connections/mcp_tools.py"
# The one caller of today: the door of the Studio preview.
CALLERS = {"apps/services/gateway/gateway/routes/studio/invoke.py"}
# Paths that feed a model. A gateway chat or agent path is added by name.
MODEL_DIRS = ("apps/services/orchestrator", "packages/acb_skills", "packages/acb_llm")
MODEL_FILES = (
    "apps/services/gateway/gateway/chat_fold.py",
    "apps/services/gateway/gateway/chat_search.py",
    "apps/services/gateway/gateway/routes/agent.py",
)
MESSAGE = ("a model path reads the live read of a preview. Frame the answer and mark "
           "the session first (integrations_console.md §3.8.12 row l)")


def _py(base: str) -> list[Path]:
    return sorted((ROOT / base).rglob("*.py"))


def _uses(path: Path) -> bool:
    """True when the module imports or calls ``call_read_tool`` (AST, no comment)."""
    tree = ast.parse(path.read_text(encoding="utf-8-sig"))
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and any(a.name == NAME for a in node.names):
            return True
        if isinstance(node, ast.Attribute) and node.attr == NAME:
            return True
        if isinstance(node, ast.Name) and node.id == NAME:
            return True
    return False


def _model_paths() -> list[Path]:
    found = [p for d in MODEL_DIRS for p in _py(d)]
    found += [ROOT / f for f in MODEL_FILES if (ROOT / f).exists()]
    return found


def test_no_model_path_reads_the_live_read() -> None:
    hits = [str(p.relative_to(ROOT)) for p in _model_paths() if _uses(p)]
    assert not hits, f"{MESSAGE}: {hits}"


def test_the_callers_of_the_live_read_are_pinned() -> None:
    callers = {
        str(p.relative_to(ROOT)).replace("\\", "/")
        for base in ("apps", "packages") for p in _py(base)
        if "node_modules" not in p.parts and _uses(p)
    }
    callers.discard(DEFINER)
    assert callers == CALLERS, f"{MESSAGE}: callers are now {sorted(callers)}"


def test_the_fence_sees_the_model_paths() -> None:
    """A moved directory must not leave the fence empty."""
    assert len(_model_paths()) > 20
