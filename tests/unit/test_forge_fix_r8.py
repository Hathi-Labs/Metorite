"""FORGE-12 (task 5965): the claim of a fix, and no Forge module merges (R8).

Spec: ``project-docs/specs/metorite_forge.md`` §9 rules B4 and B8, and §14.3
FORGE-12. The answer 1f941df0 on task 5965 narrows the slice to B4 and B8.
The owner has not confirmed it yet. B1, B2 and B9 are later slices.

**B4. The agent reaches one project.** While ``FORGE_FIX_ORGS`` holds the
org, an agent claim of a task with an open start order of the kind ``fix``
must come from a connection with these four facts. The connection row says
each one, never the request.

1. Its credential is ``box``.
2. Its scopes are ``projects:read`` and ``projects:write``, and no other.
3. Its one pin is the project of the task. A pin of the parent project of
   the task is outside the pin (decision b of answer 1f941df0).
4. ``include_personal`` is false.

Any other claim gets 403 ``fix_needs_pinned_connection``. A claim with no
``start_order`` gets the same check, so a claim cannot skip it (decision
a of answer 1f941df0). With the flag off, and for a run with no fix order, the claim is
as before.

**B8. Nothing merges without a person.** A structural case reads the source
of each Forge module. It fails on a call of the merge of GitHub.

Nothing on ``main`` writes ``kind = 'fix'`` yet. So each case starts a run at
a seat through the one start path, and then the admin sets the kind of its
order to ``fix`` in SQL.

The R8 tests run the real ``/projects`` router on the promoted catalog as the
NON-privileged app role, so FORCE RLS holds.

Run::

    ~/lanes/r8run uv run pytest tests/unit/test_forge_fix_r8.py -v -rxs

Without the database every R8 test SKIPS, and the run reads green. A skip is
not a pass.

**The mutations (R7).** ``S`` is ``routes/projects/agent_run_starts.py`` and
``C`` is ``routes/projects/forge_checks.py``.

* F1. ``C`` :func:`fix_connection_ok` drops the scope test.
  ``test_a_refused_connection_gets_403[mail_scope]``.
* F2. ``C`` drops the pin test.
  ``test_a_refused_connection_gets_403[two_projects]`` and ``[parent_pin]``.
* F3. ``C`` drops the ``include_personal`` test.
  ``test_a_refused_connection_gets_403[personal]``.
* F4. ``C`` drops the credential test.
  ``test_a_refused_connection_gets_403[oauth]``.
* F5. ``S`` :func:`claim_with_order` runs the fix check only with an order.
  ``test_a_claim_with_no_order_cannot_skip_the_check``.
* F6. ``S`` drops the flag test of ``FORGE_FIX_ORGS``.
  ``test_with_the_flag_off_the_claim_is_as_before``.
* F7. ``S`` :data:`_OPEN_FIX_SQL` drops ``s.kind = 'fix'``.
  ``test_a_run_with_no_fix_order_is_as_before``.
* F8. A Forge module holds ``gh pr merge``.
  ``test_no_forge_module_calls_the_merge_of_github``.
"""

from __future__ import annotations

import dataclasses
import itertools
import re
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.projects", reason="gateway not installed")

from acb_auth import agent_oauth
from acb_common import get_settings
from gateway.routes.projects import agent_run_starts as starts
from gateway.routes.projects import forge_checks
from sqlalchemy import text

from tests.unit.test_agent_run_exclusive import (
    ORIGIN,
    _agent,
    _connection,
    _in_session,
    _member_row,
    _person,
    _seed_task,
)
from tests.unit.test_agent_runs_r8 import CLIENT_ID, VIA, _rows, _session
from tests.unit.test_forge_claim_r8 import _seat, _session_key
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

ROOT = Path(__file__).resolve().parents[2]

ALICE = "forge12-alice@fix.test"

_numbers = itertools.count(59_650)

FIX_403 = "fix_needs_pinned_connection"


# ═══════════════════════════════════════════════════════════════════════════
# Hermetic
# ═══════════════════════════════════════════════════════════════════════════


def _row(**over: Any) -> SimpleNamespace:
    base = {
        "credential": "box",
        "scopes": ["projects:read", "projects:write"],
        "pinned_projects": ["p1"],
        "include_personal": False,
    }
    return SimpleNamespace(**{**base, **over})


class TestTheShape:
    def test_the_code_and_the_scopes(self) -> None:
        assert forge_checks.FIX_NEEDS_PINNED_CONNECTION == FIX_403
        want = {agent_oauth.PROJECTS_READ, agent_oauth.PROJECTS_WRITE}
        assert want == forge_checks.FIX_SCOPES
        assert starts.FIX_OPEN_STATES == ("waiting", "taken", "running", "stopping")

    def test_the_flag_is_dark_by_default(self, monkeypatch) -> None:
        monkeypatch.setattr(get_settings(), "forge_fix_orgs", "")
        assert not forge_checks.forge_fix_allowed("org-a")
        monkeypatch.setattr(get_settings(), "forge_fix_orgs", "org-a")
        assert forge_checks.forge_fix_allowed("org-a")
        assert not forge_checks.forge_fix_allowed("org-b")
        assert not forge_checks.forge_fix_allowed(None)

    @pytest.mark.parametrize(
        ("over", "ok"),
        [
            ({}, True),
            ({"credential": "oauth"}, False),
            ({"scopes": ["projects:read", "projects:write", "mail:read"]}, False),
            ({"scopes": ["projects:write"]}, False),
            ({"scopes": ["projects:read", "projects:write", "box:runner"]}, False),
            ({"pinned_projects": []}, False),
            ({"pinned_projects": ["p1", "p2"]}, False),
            ({"pinned_projects": ["p0"]}, False),
            ({"include_personal": True}, False),
        ],
    )
    def test_the_rule_of_the_connection(self, over, ok) -> None:
        assert forge_checks.fix_connection_ok(_row(**over), "p1") is ok

    @pytest.mark.parametrize(
        ("left_out", "children", "ok"),
        [
            ([], [], True),
            ([], ["c1"], False),
            (["c1"], ["c1"], True),
            (["c1"], ["c1", "c2"], False),
            (["c1", "c2"], ["c1", "c2"], True),
        ],
    )
    def test_a_child_project_must_be_left_out(self, left_out, children, ok) -> None:
        """A pin reaches each child project (``core._AGENT_REACH_SQL``)."""
        row = _row(left_out_projects=left_out)
        assert forge_checks.fix_connection_ok(row, "p1", children) is ok

    def test_no_connection_row_refuses(self) -> None:
        assert forge_checks.fix_connection_ok(None, "p1") is False

    def test_the_open_fix_read_uses_the_derived_state(self) -> None:
        assert starts._STATE_SQL in starts._OPEN_FIX_SQL
        assert "s.kind = 'fix'" in starts._OPEN_FIX_SQL
        for sql in (starts._OPEN_FIX_SQL, starts._FIX_CONNECTION_SQL):
            assert sql.lstrip().startswith("SELECT"), sql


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


# ═══════════════════════════════════════════════════════════════════════════
# R8: the world
# ═══════════════════════════════════════════════════════════════════════════


def _box(
    p: Any,
    org: str,
    *,
    scopes: list[str],
    pins: list[str],
    personal: bool = False,
    credential: str = "box",
    left_out: list[str] | None = None,
) -> str:
    """One connection of Alice, with the fields of ``create_box_connection``."""
    with p.admin_engine.begin() as c:
        return str(
            c.execute(
                text(
                    "INSERT INTO agent_connection (organization_id, member_email, client_id,"
                    " client_name, client_origin, scopes, pinned_projects, include_personal,"
                    " left_out_projects, credential, expires_at) VALUES (CAST(:o AS uuid), :m,"
                    " :client, 'Fix box', :origin, CAST(:s AS text[]), CAST(:pins AS uuid[]),"
                    " :personal, CAST(:left AS uuid[]), :cred, now() + interval '1 day')"
                    " RETURNING id"
                ),
                {
                    "o": org,
                    "m": ALICE,
                    "client": agent_oauth.BOX_CLIENT_ID,
                    "origin": ORIGIN,
                    "s": scopes,
                    "pins": pins,
                    "personal": personal,
                    "cred": credential,
                    "left": left_out or [],
                },
            ).scalar()
        )


def _project_of(p: Any, task: str) -> str:
    return str(
        _rows(p, "SELECT project_id FROM pm_tasks WHERE id = CAST(:t AS uuid)", t=task)[
            0
        ].project_id
    )


def _new_project(p: Any, org: str) -> str:
    with p.admin_engine.begin() as c:
        return str(
            c.execute(
                text(
                    "INSERT INTO pm_projects (organization_id, name, created_by, owns_statuses)"
                    " VALUES (CAST(:o AS uuid), 'fix other', :e, true) RETURNING id"
                ),
                {"o": org, "e": ALICE},
            ).scalar()
        )


@pytest.fixture(scope="module")
def world(promoted):  # noqa: F811 — a fixture
    p = promoted
    ns = SimpleNamespace(p=p, org=p.org_a)
    with p.admin_engine.begin() as c:
        _member_row(c, p.org_a, ALICE, "Alice F12")
    ns.seat = _seat(p, p.org_a, ALICE, _connection(p, p.org_a, ALICE, CLIENT_ID, "Seat"))
    ns.work = _connection(p, p.org_a, ALICE, CLIENT_ID, "Claude Code")
    ns.alice = _person(ALICE, p.org_a)
    return ns


@pytest.fixture
def f(world, monkeypatch):
    """The world with the runs flag, the Forge flag and the fix flag on."""
    monkeypatch.setattr(get_settings(), "agent_runs_enabled", True)
    monkeypatch.setattr(get_settings(), "agent_questions_orgs", "")
    monkeypatch.setattr(get_settings(), "forge_orgs", "*")
    monkeypatch.setattr(get_settings(), "forge_fix_orgs", "*")
    return world


def _caller(f: Any, connection: str, pins: list[str] | None = None) -> Any:
    """An agent session of Alice on *connection*. The gateway reads the row
    of the connection for rule B4. The pins here only narrow the reads, as
    branch 0 sets them from the same row."""
    user = _in_session(_agent(ALICE, f.org, connection, VIA), _session_key())
    if pins:
        user = dataclasses.replace(
            user, agent=dataclasses.replace(user.agent, pinned_projects=tuple(pins))
        )
    return user


async def _fix(
    f: Any, call: Any, task: str, *, state: str = "taken", kind: str = "fix"
) -> tuple[str, str]:
    """Alice starts an agent at her seat. Then the admin makes its order a
    fix in *state*: no route writes ``kind = 'fix'`` yet."""
    got = await call(
        f.alice,
        "POST",
        f"/projects/tasks/{task}/agent-runs",
        {"connection_id": f.seat, "body": "Fix it."},
    )
    assert got.status_code == 201, got.text
    run, order = got.json()["run"]["id"], got.json()["start"]["id"]
    with f.p.admin_engine.begin() as c:
        c.execute(
            text(
                "UPDATE pm_agent_run_starts SET kind = :k, state = :s WHERE id = CAST(:i AS uuid)"
            ),
            {"k": kind, "s": state, "i": order},
        )
    return run, order


async def _claim(call: Any, who: Any, task: str, order: str | None = None) -> Any:
    body = {"start_order": order} if order is not None else {}
    return await call(who, "POST", f"/projects/tasks/{task}/claim", body)


def _task(f: Any) -> str:
    return _seed_task(f.p, f.org, ALICE, n=next(_numbers), grant=ALICE)


def _held_by_seat(f: Any, run: str) -> None:
    row = _rows(
        f.p,
        "SELECT status, connection_id, session_key FROM pm_agent_runs WHERE id = CAST(:r AS uuid)",
        r=run,
    )[0]
    assert row.status == "created", row
    assert str(row.connection_id) == f.seat and row.session_key is None, row


def _assigned(f: Any, task: str) -> int:
    return len(
        _rows(
            f.p,
            "SELECT 1 FROM pm_task_assignees WHERE task_id = CAST(:t AS uuid) AND assignee = :a",
            t=task,
            a=ALICE,
        )
    )


def _refused(got: Any) -> None:
    assert got.status_code == 403, got.text
    assert got.json()["detail"]["error"] == FIX_403, got.text


# ═══════════════════════════════════════════════════════════════════════════
# R8: rule B4
# ═══════════════════════════════════════════════════════════════════════════


@_DB_GATE
class TestTheClaimOfAFix:
    """§9 rule B4 and the Done when of FORGE-12."""

    @pytest.mark.parametrize(
        "case", ["mail_scope", "two_projects", "personal", "parent_pin", "oauth"]
    )
    async def test_a_refused_connection_gets_403(self, f, case) -> None:
        task = _task(f)
        project = _project_of(f.p, task)
        both = [agent_oauth.PROJECTS_READ, agent_oauth.PROJECTS_WRITE]
        pins = [project]
        if case == "mail_scope":
            conn = _box(f.p, f.org, scopes=[*both, "mail:read"], pins=pins)
        elif case == "two_projects":
            pins = [project, _new_project(f.p, f.org)]
            conn = _box(f.p, f.org, scopes=both, pins=pins)
        elif case == "personal":
            conn = _box(f.p, f.org, scopes=both, pins=pins, personal=True)
        elif case == "parent_pin":
            # The task sits in a child of the pinned project (decision b).
            parent = _new_project(f.p, f.org)
            with f.p.admin_engine.begin() as c:
                c.execute(
                    text(
                        "UPDATE pm_projects SET parent_project_id = CAST(:q AS uuid)"
                        " WHERE id = CAST(:p AS uuid)"
                    ),
                    {"q": parent, "p": project},
                )
                c.execute(
                    text(
                        "UPDATE pm_tasks SET root_project_id = CAST(:q AS uuid)"
                        " WHERE id = CAST(:t AS uuid)"
                    ),
                    {"q": parent, "t": task},
                )
                c.execute(
                    text(
                        "INSERT INTO pm_project_grants (organization_id, project_id, subject,"
                        " created_by) VALUES (CAST(:o AS uuid), CAST(:p AS uuid), :s, :s)"
                    ),
                    {"o": f.org, "p": parent, "s": ALICE},
                )
            pins = [parent]
            conn = _box(f.p, f.org, scopes=both, pins=pins)
        else:
            conn = _box(f.p, f.org, scopes=both, pins=pins, credential="oauth")
        async with _session(f.p) as call:
            run, order = await _fix(f, call, task)
            got = await _claim(call, _caller(f, conn, pins), task, order)
        _refused(got)
        _held_by_seat(f, run)
        # The refusal rolls the assignee key back.
        assert _assigned(f, task) == 0

    async def test_the_pinned_box_connection_claims_the_fix(self, f) -> None:
        task = _task(f)
        project = _project_of(f.p, task)
        conn = _box(
            f.p,
            f.org,
            scopes=[agent_oauth.PROJECTS_READ, agent_oauth.PROJECTS_WRITE],
            pins=[project],
        )
        async with _session(f.p) as call:
            run, order = await _fix(f, call, task)
            got = await _claim(call, _caller(f, conn, [project]), task, order)
        assert got.status_code == 200, got.text
        assert got.json()["agent_run_id"] == run
        row = _rows(
            f.p,
            "SELECT status, connection_id FROM pm_agent_runs WHERE id = CAST(:r AS uuid)",
            r=run,
        )[0]
        assert row.status == "in_progress" and str(row.connection_id) == conn, row
        assert _assigned(f, task) == 1

    @pytest.mark.parametrize("state", ["waiting", "taken"])
    async def test_a_claim_with_no_order_cannot_skip_the_check(self, f, state) -> None:
        """Decision a of answer 1f941df0. The watcher at the seat claimed a run with a
        waiting order before (FORGE-5). On a fix it gets 403, and so does a
        session on another connection."""
        task = _task(f)
        async with _session(f.p) as call:
            run, _order = await _fix(f, call, task, state=state)
            at_seat = await _claim(call, _caller(f, f.seat), task)
            other = await _claim(call, _caller(f, f.work), task)
        _refused(at_seat)
        _refused(other)
        _held_by_seat(f, run)
        assert _assigned(f, task) == 0

    async def test_with_the_flag_off_the_claim_is_as_before(self, f, monkeypatch) -> None:
        """``FORGE_FIX_ORGS`` off. A connection with no pin takes the fix run
        with its order, as FORGE-5 lets it."""
        monkeypatch.setattr(get_settings(), "forge_fix_orgs", "")
        task = _task(f)
        async with _session(f.p) as call:
            run, order = await _fix(f, call, task)
            got = await _claim(call, _caller(f, f.work), task, order)
        assert got.status_code == 200, got.text
        assert got.json()["agent_run_id"] == run

    async def test_the_flag_of_another_org_binds_nothing(self, f, monkeypatch) -> None:
        monkeypatch.setattr(get_settings(), "forge_fix_orgs", str(f.p.org_b))
        task = _task(f)
        async with _session(f.p) as call:
            run, order = await _fix(f, call, task)
            got = await _claim(call, _caller(f, f.work), task, order)
        assert got.status_code == 200, got.text
        assert got.json()["agent_run_id"] == run

    @pytest.mark.parametrize("with_order", [True, False])
    async def test_a_run_with_no_fix_order_is_as_before(self, f, with_order) -> None:
        """A ``work`` order with the fix flag on: the claim of FORGE-5."""
        task = _task(f)
        async with _session(f.p) as call:
            run, order = await _fix(
                f, call, task, kind="work", state="taken" if with_order else "waiting"
            )
            who = _caller(f, f.work) if with_order else _caller(f, f.seat)
            got = await _claim(call, who, task, order if with_order else None)
        assert got.status_code == 200, got.text
        assert got.json()["agent_run_id"] == run

    async def test_an_ended_fix_binds_nothing(self, f) -> None:
        """A fix order that ended keeps no task: its derived state is not open."""
        task = _task(f)
        async with _session(f.p) as call:
            run, order = await _fix(f, call, task)
            with f.p.admin_engine.begin() as c:
                c.execute(
                    text(
                        "UPDATE pm_agent_run_starts SET state = 'ended',"
                        " result = 'done', ended_at = now()"
                        " WHERE id = CAST(:i AS uuid)"
                    ),
                    {"i": order},
                )
                c.execute(
                    text(
                        "UPDATE pm_agent_runs SET status = 'abandoned' WHERE id = CAST(:r AS uuid)"
                    ),
                    {"r": run},
                )
            got = await _claim(call, _caller(f, f.work), task)
        assert got.status_code == 200, got.text
        assert got.json()["agent_run_id"] != run

    async def test_a_person_claim_is_as_before(self, f) -> None:
        """B4 binds the agent. A person's claim opens no run, as before."""
        task = _task(f)
        async with _session(f.p) as call:
            await _fix(f, call, task)
            got = await _claim(call, f.alice, task)
        assert got.status_code == 200, got.text
        assert got.json()["agent_run_id"] is None


def _both() -> list[str]:
    return [agent_oauth.PROJECTS_READ, agent_oauth.PROJECTS_WRITE]


def _child_of(f: Any, project: str) -> str:
    child = _new_project(f.p, f.org)
    with f.p.admin_engine.begin() as c:
        c.execute(
            text(
                "UPDATE pm_projects SET parent_project_id = CAST(:p AS uuid)"
                " WHERE id = CAST(:c AS uuid)"
            ),
            {"p": project, "c": child},
        )
    return child


def _run_row(f: Any, run: str) -> Any:
    return _rows(
        f.p,
        "SELECT status, connection_id, session_key FROM pm_agent_runs WHERE id = CAST(:r AS uuid)",
        r=run,
    )[0]


def _age(f: Any, run: str) -> None:
    """The lease of *run* ended a day ago: its life clock is old."""
    with f.p.admin_engine.begin() as c:
        c.execute(
            text(
                "UPDATE pm_agent_runs SET last_activity_at = now() - interval '1 day',"
                " last_signal_at = NULL, last_agent_activity_at = now() - interval '1 day'"
                " WHERE id = CAST(:r AS uuid)"
            ),
            {"r": run},
        )


@_DB_GATE
class TestTheReachOfAPin:
    """Fix round, finding 2. A pin reaches each child project
    (``core._AGENT_REACH_SQL``). So a child must be in ``left_out_projects``.
    The rule fails closed, and the owner may relax it."""

    @pytest.mark.parametrize("left_out", [False, True])
    async def test_a_child_project_must_be_left_out(self, f, left_out) -> None:
        task = _task(f)
        project = _project_of(f.p, task)
        child = _child_of(f, project)
        conn = _box(
            f.p, f.org, scopes=_both(), pins=[project], left_out=[child] if left_out else []
        )
        async with _session(f.p) as call:
            run, order = await _fix(f, call, task)
            got = await _claim(call, _caller(f, conn, [project]), task, order)
        if left_out:
            assert got.status_code == 200, got.text
            assert got.json()["agent_run_id"] == run
        else:
            _refused(got)
            _held_by_seat(f, run)


@_DB_GATE
class TestTheOtherDoors:
    """Fix round, finding 1. Each door that gives an agent a run checks B4."""

    @pytest.mark.parametrize("who", ["seat", "work"])
    async def test_an_agent_start_on_a_fix_task_gets_403(self, f, who) -> None:
        task = _task(f)
        conn = f.seat if who == "seat" else f.work
        async with _session(f.p) as call:
            run, _order = await _fix(f, call, task)
            got = await call(_caller(f, conn), "POST", f"/projects/tasks/{task}/agent-runs", {})
        _refused(got)
        _held_by_seat(f, run)
        assert (
            len(_rows(f.p, "SELECT 1 FROM pm_agent_runs WHERE task_id = CAST(:t AS uuid)", t=task))
            == 1
        )

    async def test_an_agent_start_with_the_flag_off_is_as_before(self, f, monkeypatch) -> None:
        """The seat adopts its own run with no session, as before."""
        monkeypatch.setattr(get_settings(), "forge_fix_orgs", "")
        task = _task(f)
        async with _session(f.p) as call:
            run, _order = await _fix(f, call, task)
            got = await call(_caller(f, f.seat), "POST", f"/projects/tasks/{task}/agent-runs", {})
        assert got.status_code in (200, 201), got.text
        assert got.json()["run"]["id"] == run

    async def test_an_activity_on_an_unadopted_fix_run_gets_403(self, f) -> None:
        task = _task(f)
        async with _session(f.p) as call:
            run, _order = await _fix(f, call, task)
            got = await call(
                _caller(f, f.seat),
                "POST",
                f"/projects/agent-runs/{run}/activities",
                {"type": "thought", "body": "Looking.", "idempotency_key": "f12-act-1"},
            )
        _refused(got)
        _held_by_seat(f, run)
        assert (
            _rows(
                f.p,
                "SELECT count(*) AS n FROM pm_agent_run_activities WHERE run_id = CAST(:r AS uuid)"
                " AND type = 'thought'",
                r=run,
            )[0].n
            == 0
        )

    async def test_the_pinned_connection_writes_an_activity(self, f) -> None:
        task = _task(f)
        project = _project_of(f.p, task)
        conn = _box(f.p, f.org, scopes=_both(), pins=[project])
        caller = _caller(f, conn, [project])
        async with _session(f.p) as call:
            run, order = await _fix(f, call, task)
            claimed = await _claim(call, caller, task, order)
            assert claimed.status_code == 200, claimed.text
            got = await call(
                caller,
                "POST",
                f"/projects/agent-runs/{run}/activities",
                {"type": "thought", "body": "Looking.", "idempotency_key": "f12-act-2"},
            )
        assert got.status_code == 201, got.text

    async def test_an_activity_on_a_run_with_no_fix_order_is_as_before(self, f) -> None:
        task = _task(f)
        async with _session(f.p) as call:
            run, _order = await _fix(f, call, task, kind="work", state="waiting")
            got = await call(
                _caller(f, f.seat),
                "POST",
                f"/projects/agent-runs/{run}/activities",
                {"type": "thought", "body": "Looking.", "idempotency_key": "f12-act-3"},
            )
        assert got.status_code == 201, got.text

    @pytest.mark.parametrize("door", ["claim", "start"])
    @pytest.mark.parametrize("flag", [True, False])
    async def test_a_takeover_after_the_lease_ends(self, f, monkeypatch, flag, door) -> None:
        """The pinned connection holds the fix run, and its lease ends. With
        the flag on, another connection cannot take the run over, through the
        claim or through an agent start (``_gate_task``). With the flag off,
        the takeover of before runs."""
        task = _task(f)
        project = _project_of(f.p, task)
        conn = _box(f.p, f.org, scopes=_both(), pins=[project])
        async with _session(f.p) as call:
            run, order = await _fix(f, call, task)
            claimed = await _claim(call, _caller(f, conn, [project]), task, order)
            assert claimed.status_code == 200, claimed.text
            _age(f, run)
            if not flag:
                monkeypatch.setattr(get_settings(), "forge_fix_orgs", "")
            if door == "claim":
                got = await _claim(call, _caller(f, f.work), task)
            else:
                got = await call(
                    _caller(f, f.work), "POST", f"/projects/tasks/{task}/agent-runs", {}
                )
        if flag:
            _refused(got)
            row = _run_row(f, run)
            assert row.status == "in_progress" and str(row.connection_id) == conn, row
        else:
            assert got.status_code in (200, 201), got.text
            body = got.json()
            assert (body["agent_run_id"] if door == "claim" else body["run"]["id"]) != run
            assert _run_row(f, run).status == "abandoned"


#: Fix round 3. Each agent write route on one run, its request, and the
#: status of a call that passes rule B4. The outside decision then meets a
#: run with no question, so it answers 409, never the 403 of B4.
_ROUTES: dict[str, tuple[str, str, Any, Any]] = {
    "plan": ("PUT", "plan", {"steps": [{"content": "Look", "status": "pending"}]}, 200),
    "outside_decision": (
        "POST",
        "outside-decision",
        {"decision": "Yes", "where": "chat", "idempotency_key": "f12-out"},
        409,
    ),
    # The seat's run is still created, and a finish of a created run is 409.
    "finish": ("POST", "finish", {"summary": "Done."}, {"pinned": 200, "flag_off": 409}),
    "release": ("POST", "release", {}, 200),
    "children": ("POST", "children", {"agent_id": "f12-a1", "agent_label": "Explore"}, 201),
    "jobs": (
        "POST",
        "jobs",
        {"job_id": "f12-j1", "kind": "ci_local", "name": "tests", "state": "running"},
        201,
    ),
    "dispatch": ("POST", "dispatches", None, 201),
}


@_DB_GATE
class TestEachRunRoute:
    """Fix round 3. Each agent write route on one run calls
    ``agent_runs.check_fix_run``: the seat of a fix run gets 403, the pinned
    connection passes, and with the flag off the route is as before."""

    @pytest.fixture(autouse=True)
    def _map_flags(self, monkeypatch) -> None:
        # The sub-agent, job and dispatch routes are dark behind these two.
        monkeypatch.setattr(get_settings(), "agent_map_orgs", "*")
        monkeypatch.setattr(get_settings(), "agent_dispatch_record_orgs", "*")

    @pytest.mark.parametrize("mode", ["seat", "pinned", "flag_off"])
    @pytest.mark.parametrize("route", sorted(_ROUTES))
    async def test_the_route_checks_rule_b4(self, f, monkeypatch, route, mode) -> None:
        method, tail, body, passed = _ROUTES[route]
        task = _task(f)
        project = _project_of(f.p, task)
        async with _session(f.p) as call:
            run, order = await _fix(f, call, task)
            if mode == "pinned":
                conn = _box(f.p, f.org, scopes=_both(), pins=[project])
                who = _caller(f, conn, [project])
                claimed = await _claim(call, who, task, order)
                assert claimed.status_code == 200, claimed.text
            else:
                who = _caller(f, f.seat)
            if mode == "flag_off":
                monkeypatch.setattr(get_settings(), "forge_fix_orgs", "")
            if route == "dispatch":
                other = _task(f)
                body = {"task_id": other, "agent_label": "Builder"}
                if mode == "pinned":
                    # The reads of the caller reach the task that it dispatches.
                    who = dataclasses.replace(
                        who,
                        agent=dataclasses.replace(
                            who.agent, pinned_projects=(project, _project_of(f.p, other))
                        ),
                    )
            got = await call(who, method, f"/projects/agent-runs/{run}/{tail}", body)
        if mode == "seat":
            _refused(got)
            _held_by_seat(f, run)
        else:
            want = passed[mode] if isinstance(passed, dict) else passed
            assert got.status_code == want, got.text
            assert "fix_needs_pinned_connection" not in got.text


async def _put_self(call: Any, who: Any, task: str) -> Any:
    """``PUT /projects/tasks/{task}/assignees`` that adds Alice, with the
    version of the task in ``If-Match``."""
    seen = await call(who, "GET", f"/projects/tasks/{task}")
    assert seen.status_code == 200, seen.text
    key = str(id(who))
    call.users[key] = who
    headers = {"x-test-as": key, "If-Match": seen.json()["updated_at"]}
    if getattr(who, "agent", None) is not None:
        headers["X-Actor-Via"] = VIA
    return await call.client.request(
        "PUT", f"/projects/tasks/{task}/assignees", json={"assignees": [ALICE]}, headers=headers
    )


@_DB_GATE
class TestTheSelfAdd:
    """Fix round 4. An agent self-add holds the task as a claim does
    (SW-45), so ``set_assignees`` calls ``check_fix_claim`` too."""

    @pytest.mark.parametrize("mode", ["seat", "pinned", "person", "flag_off"])
    async def test_a_self_add_checks_rule_b4(self, f, monkeypatch, mode) -> None:
        task = _task(f)
        project = _project_of(f.p, task)
        if mode == "pinned":
            conn = _box(f.p, f.org, scopes=_both(), pins=[project])
            who = _caller(f, conn, [project])
        elif mode == "person":
            who = f.alice
        else:
            who = _caller(f, f.seat)
        async with _session(f.p) as call:
            run, _order = await _fix(f, call, task)
            if mode == "flag_off":
                monkeypatch.setattr(get_settings(), "forge_fix_orgs", "")
            got = await _put_self(call, who, task)
        if mode == "seat":
            _refused(got)
            assert _assigned(f, task) == 0
        else:
            assert got.status_code == 200, got.text
            assert _assigned(f, task) == 1
        _held_by_seat(f, run)
