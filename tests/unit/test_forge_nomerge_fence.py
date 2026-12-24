"""FORGE-12 (task 5965): no module of the Forge merges (rule B8).

Spec: ``project-docs/specs/metorite_forge.md`` §9 rule B8 and §14.3 FORGE-12.

A structural fence. It reads the source of each Forge module, of the
Foreman, and of each file that imports a Forge module. It fails on a call of
the merge of GitHub. It is hermetic, so it needs no database. The R8 cases
of rule B4 are in ``tests/unit/test_forge_fix_r8.py``.

Run::

    uv run pytest tests/unit/test_forge_nomerge_fence.py -q

**The mutations (R7).**

* N1. A Forge module holds ``gh pr merge``, ``enable_auto_merge(`` or
  ``{"automerge": true}``. ``test_no_forge_module_calls_the_merge_of_github``.
* N2. A file that the fence does not scan imports ``forge_checks``.
  ``test_each_importer_of_a_forge_module_is_scanned``.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]

# ═══════════════════════════════════════════════════════════════════════════
# B8: a structural fence
# ═══════════════════════════════════════════════════════════════════════════

#: The Forge modules by name. The globs below add each ``forge*.py`` and
#: ``foreman*.py`` file of the gateway and the Foreman.
FORGE_FILES: tuple[str, ...] = (
    "apps/services/gateway/gateway/routes/projects/agent_run_starts.py",
    "apps/services/gateway/gateway/routes/projects/forge_checks.py",
    "apps/services/gateway/gateway/routes/foreman_sync.py",
)
#: The files that import a Forge module. Each one is scanned too. A new
#: importer must join this list, else
#: ``test_each_importer_of_a_forge_module_is_scanned`` fails.
FORGE_IMPORTERS: tuple[str, ...] = (
    "apps/services/gateway/gateway/routes/agent_access.py",
    "apps/services/gateway/gateway/routes/agent_cloud_places.py",
    "apps/services/gateway/gateway/routes/box_health.py",
    "apps/services/gateway/gateway/routes/projects/__init__.py",
    "apps/services/gateway/gateway/routes/projects/agent_runs.py",
    "apps/services/gateway/gateway/routes/projects/tasks.py",
)
FORGE_GLOBS: tuple[tuple[str, str], ...] = (
    ("apps/services/gateway", "forge*.py"),
    ("apps/services/gateway", "foreman*.py"),
    ("apps/connectors/foreman", "forge*.py"),
    ("apps/connectors/foreman", "foreman*.py"),
)
FORGE_TREES: tuple[str, ...] = ("apps/connectors/foreman",)
_SOURCE_SUFFIXES = (".py", ".mjs", ".js", ".cjs", ".ts", ".sh", ".json")
#: The trees where an import of a Forge module may sit.
_IMPORT_TREES: tuple[str, ...] = ("apps", "packages")
#: An import of ``agent_run_starts`` or ``forge_checks``, in each Python form.
_FORGE_IMPORT = re.compile(
    r"^\s*(?:from\s+\S*\b(?:agent_run_starts|forge_checks)\b\S*\s+import\b"
    r"|from\s+\S+\s+import\s+(?:\(\s*)?(?:[\w\s,]*\b)?(?:agent_run_starts|forge_checks)\b"
    r"|import\s+\S*\b(?:agent_run_starts|forge_checks)\b)",
    re.MULTILINE,
)

#: The calls of the merge of GitHub: the CLI (one string or split argv), the
#: REST path (also built from a pulls URL), the GraphQL mutations and the
#: Octokit call.
MERGE_CALLS: tuple[re.Pattern[str], ...] = tuple(
    re.compile(p, re.IGNORECASE)
    for p in (
        r"\bgh\s+pr\s+merge\b",
        r"['\"`]pr['\"`]\s*,\s*['\"`]merge['\"`]",
        r"['\"`]gh['\"`]\s*,\s*\[?\s*['\"`]pr['\"`]\s*,[^\]\n]*['\"`]merge['\"`]",
        r"pulls/[^\s'\"`]*/merge\b",
        r"pulls[^\n]{0,80}['\"`]/merge['\"`]",
        r"['\"`]/merge['\"`][^\n]{0,80}pulls",
        r"\bmergePullRequest\b",
        r"\benablePullRequestAutoMerge\b",
        r"\bmerge_pull_request\b",
        r"\.pulls\.merge\b",
        # Only a call shape of auto-merge, never the bare word: a hub module
        # may name auto-merge in a comment or a fixed text (LBB-2).
        r"\benable_?auto_?merge\s*\(",
        r"['\"`]?auto[_-]?merge['\"`]?\s*[:=]\s*(?:true|1)\b",
    )
)


def _forge_sources() -> list[Path]:
    found = {ROOT / f for f in (*FORGE_FILES, *FORGE_IMPORTERS)}
    for base, pattern in FORGE_GLOBS:
        found.update(p for p in (ROOT / base).rglob(pattern) if "node_modules" not in p.parts)
    for tree in FORGE_TREES:
        found.update(
            p
            for p in (ROOT / tree).rglob("*")
            if p.is_file() and p.suffix in _SOURCE_SUFFIXES and "node_modules" not in p.parts
        )
    return sorted(found)


def _importers() -> list[Path]:
    """Each Python file outside the tests that imports a Forge module."""
    hits = []
    for tree in _IMPORT_TREES:
        for path in (ROOT / tree).rglob("*.py"):
            if "node_modules" in path.parts or ".venv" in path.parts:
                continue
            if _FORGE_IMPORT.search(path.read_text(encoding="utf-8", errors="replace")):
                hits.append(path)
    return sorted(hits)


class TestNothingMerges:
    """§9 rule B8. No module of the Forge calls the merge of GitHub."""

    def test_the_forge_modules_exist(self) -> None:
        for name in (*FORGE_FILES, *FORGE_IMPORTERS):
            assert (ROOT / name).is_file(), name
        assert any(p.suffix == ".mjs" for p in _forge_sources()), "the Foreman moved"

    def test_each_importer_of_a_forge_module_is_scanned(self) -> None:
        importers = _importers()
        assert len(importers) >= 5, importers
        scanned = set(_forge_sources())
        missing = [str(p.relative_to(ROOT)) for p in importers if p not in scanned]
        assert missing == [], "Add each importer to FORGE_IMPORTERS (B8):\n" + "\n".join(missing)

    @pytest.mark.parametrize(
        "line",
        [
            "from gateway.routes.projects import agent_run_starts as forge",
            "from gateway.routes.projects.forge_checks import CLI_KEY_PATTERN",
            "    from gateway.routes.projects import forge_checks",
            "import gateway.routes.projects.agent_run_starts",
            "from gateway.routes.projects import (\n    agent_runs, forge_checks)",
        ],
    )
    def test_the_import_pattern_sees_each_form(self, line) -> None:
        assert _FORGE_IMPORT.search(line), line

    def test_no_forge_module_calls_the_merge_of_github(self) -> None:
        hits = []
        for path in _forge_sources():
            body = path.read_text(encoding="utf-8")
            for pattern in MERGE_CALLS:
                for m in pattern.finditer(body):
                    line = body.count("\n", 0, m.start()) + 1
                    hits.append(f"{path.relative_to(ROOT)}:{line}: {m.group(0)}")
        assert hits == [], "A Forge module calls the merge of GitHub (B8):\n" + "\n".join(hits)

    @pytest.mark.parametrize(
        "call",
        [
            "gh pr merge 12 --squash",
            "spawn('gh', ['pr', 'merge', n])",
            "PUT /repos/o/r/pulls/12/merge",
            "`/repos/${o}/pulls/${n}/merge`",
            "mutation { mergePullRequest(input: $i) { x } }",
            "octokit.pulls.merge({ owner })",
            "execFile('gh', ['pr', '--repo', r, 'merge', n])",
            'subprocess.run(["gh", "pr", "merge", str(n)])',
            "fetch(`${pullsUrl}` + '/merge', { method: 'PUT' })",
            "url = '/merge'; put(pulls_url + url)",
            "gh.enable_auto_merge(pr)",
            "client.enableAutoMerge({ pr })",
            '{"auto_merge": true}',
            '{"automerge": true}',
            '"auto-merge": true',
            "{ autoMerge: true }",
            "auto_merge=1",
        ],
    )
    def test_the_patterns_see_each_call(self, call) -> None:
        assert any(p.search(call) for p in MERGE_CALLS), call

    @pytest.mark.parametrize(
        "text_",
        [
            "# A person merges by hand. The Forge never uses auto-merge.",
            "Land them first: the merge bot queues an automerge.",
            "merge_children(tree)",
        ],
    )
    def test_a_mention_is_no_call(self, text_) -> None:
        """A comment or a fixed text that names a merge does not trip B8."""
        assert not any(p.search(text_) for p in MERGE_CALLS), text_
