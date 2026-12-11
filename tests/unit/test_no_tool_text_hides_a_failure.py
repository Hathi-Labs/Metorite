"""No text of a tool tells the model to hide a failure (task 6024).

Spec: ``project-docs/specs/chat_failure_modes.md`` §7 rule 8. The owner
(2026-12-10): the chat keeps the member in the loop with errors, says what
happened, and tries to solve it. A tool text that says "say nothing about it"
does the opposite.

The fence reads each string of each Python file of ``apps/`` and
``packages/``, and the instructions of the agents and the skills. A module
docstring is no text of a tool, so it does not count.

Mutation: put "say nothing about it" back into a tool text, and this fails.
"""
from __future__ import annotations

import ast
import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]

#: The words that hide a failure.
HIDES = re.compile(
    r"\bsay nothing about (?:it|this|that|the (?:error|failure|fault|problem))\b"
    r"|\b(?:hide|conceal) (?:the|this|that|any) (?:error|failure|fault|problem)\b"
    r"|\bdo not (?:tell|mention to) the (?:member|user) (?:about|that) "
    r"(?:the |this |it )?(?:error|failure|failed|did not work)\b", re.IGNORECASE)

#: The texts that another task owns: the file, the most texts that it may
#: still hold, and the task. A lower count passes, so that task can land first.
#: Never add a file, and never raise a number.
ALLOWED: dict[str, tuple[int, str]] = {
    "packages/acb_skills/acb_skills/profile_tools.py": (5, "task 6026"),
}

_SKIP_DIRS = {"node_modules", "__pycache__", ".venv", "tests"}


def _one_line(text: str) -> str:
    return " ".join(text.split())


def _files() -> list[Path]:
    """The Python files of the tools, and the instructions of the agents."""
    out: list[Path] = []
    for root in ("apps", "packages"):
        out += (REPO / root).rglob("*.py")
    for root in ("apps/agents", "apps/skills", "skills"):
        out += (REPO / root).rglob("*.md")
    return [p for p in out if not _SKIP_DIRS & set(p.relative_to(REPO).parts)]


def _python_texts(source: str) -> list[str]:
    """Each string of a module, except its own docstring. Python joins the
    parts of a split literal, so a phrase over two lines is found."""
    tree = ast.parse(source)
    docstring = (tree.body[0].value if tree.body and isinstance(tree.body[0], ast.Expr)
                 and isinstance(tree.body[0].value, ast.Constant) else None)
    return [node.value for node in ast.walk(tree)
            if isinstance(node, ast.Constant) and isinstance(node.value, str)
            and node is not docstring]


def hidden_in(path: Path) -> list[str]:
    """The texts of *path* that hide a failure."""
    source = path.read_text(encoding="utf-8", errors="replace")
    # A quick look first: the quotes and the line ends of a split literal go.
    if not HIDES.search(_one_line(re.sub(r"[\"'\\]", " ", source))):
        return []
    texts = _python_texts(source) if path.suffix == ".py" else [source]
    return [found.group(0) for text in texts for found in HIDES.finditer(_one_line(text))]


def test_no_tool_text_tells_the_model_to_hide_a_failure() -> None:
    files = _files()
    assert len(files) > 500, "the sweep found too few files"
    over: dict[str, list[str]] = {}
    for path in files:
        found = hidden_in(path)
        name = path.relative_to(REPO).as_posix()
        if len(found) > ALLOWED.get(name, (0, ""))[0]:
            over[name] = found
    assert over == {}, (
        "A tool text tells the model to hide a failure. Say what happened, what "
        f"was tried and the next step (acb_common.outside_failures): {over}")


def test_the_fence_finds_a_text_over_two_lines(tmp_path: Path) -> None:
    bad = tmp_path / "bad.py"
    bad.write_text('"""Say nothing about it."""\nA = ("The save failed. Say nothing "\n'
                   '     "about it.")\n', encoding="utf-8")
    assert hidden_in(bad) == ["Say nothing about it"], "the docstring of a module is no tool text"
    good = tmp_path / "good.py"
    good.write_text('A = "The save failed. Tell the member, and say nothing more."\n',
                    encoding="utf-8")
    assert hidden_in(good) == []
