"""SW-121e2 (task 5834): the gone addressee, the hermetic fences.

Spec: ``project-docs/specs/agent_coordination.md`` §5.13.8, "The gone
addressee". ``_NEEDS_AGENT_REASON_SQL`` binds ``:addr_gone_on`` and
``:stand_ins_on``. A ``text()`` with an unbound name raises
``StatementError``, so each executor of ``_RUN_SELECT`` must pass both. This
file lists each executor, so a new one cannot skip a bind. The R8 cases live
in ``tests/unit/test_answer_addressee_r8.py`` (the section SW-121e2).

**The mutations (R7).** ``R`` is ``routes/projects/agent_runs.py``.

* G1. ``R`` an executor of ``_RUN_SELECT`` drops the binds.
  ``test_each_executor_of_the_run_select_passes_the_binds``.
* G2. A new executor of ``_RUN_SELECT``. ``test_the_executors_are_the_listed_ones``.
* G3. ``R`` ``_NEEDS_AGENT_REASON_SQL`` puts ``addressee_gone`` before
  ``stranded``. ``test_the_gone_arm_comes_after_answered_and_stranded``.
* G4. ``R`` ``needs_agent_binds`` reads the flag of another org, or a request
  input. ``test_the_binds_follow_the_flags_of_the_org``.
* G6 (V5). ``R`` a new function builds ``f"{_RUN_SELECT} ..."`` in a variable,
  then runs ``text(sql)`` with no binds.
  ``test_the_executors_are_the_listed_ones``.
* G5. ``R`` ``addressee_gone_sql`` writes a second record test.
  ``test_the_stand_in_arm_reuses_the_one_record_test``.
"""

from __future__ import annotations

import ast
import inspect
from pathlib import Path

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.projects", reason="gateway not installed")

from acb_common import get_settings
from gateway.routes.projects import agent_runs, filters
from sqlalchemy import text

ROOT = Path(__file__).resolve().parents[2]
GATEWAY = ROOT / "apps/services/gateway/gateway"

#: The texts that start with ``_RUN_SELECT``.
RUN_TEXTS = frozenset({"_RUN_SELECT", "_LOAD_TASK_RUN_SQL", "_LOAD_APP_RUN_SQL",
                       "_OPEN_RUN_SQL"})

#: Each executor of a text of :data:`RUN_TEXTS`, and how the binds reach it.
#: ``_own_run`` takes the binds of ``_open_run_args`` from its caller.
EXECUTORS: dict[tuple[str, str], str] = {
    ("agent_runs.py", "_load_run"): "_bound_needs_agent_binds(",
    ("agent_runs.py", "list_task_agent_runs"): "needs_agent_binds(",
    ("agent_runs.py", "_own_run"): "args",
    ("agent_runs.py", "_replay_start"): "_bound_needs_agent_binds(",
    ("agent_runs.py", "_parent_for_child"): "needs_agent_binds(",
    ("agent_runs.py", "list_my_agent_runs"): "needs_agent_binds(",
    ("claim_gate.py", "_own_open_run"): "_open_run_args(",
    ("agent_run_starts.py", "start_answer_run"): "_bound_needs_agent_binds(",
    ("agent_run_starts.py", "_answer_after_end"): "_bound_needs_agent_binds(",
    # FORGE-4c-1 (task 6139): the rule of a silent job reads each run.
    ("agent_run_starts.py", "_silent_jobs"): "_bound_needs_agent_binds(",
}


def _names(node: ast.AST, texts: frozenset[str], *, own: bool) -> set[str]:
    """The names of *texts* in *node*: ``agent_runs.<name>``, and a bare name
    only inside ``agent_runs.py`` (*own*). ``crm/cutover.py`` has an
    ``_OPEN_RUN_SQL`` of its own."""
    found: set[str] = set()
    for sub in ast.walk(node):
        if (isinstance(sub, ast.Attribute) and isinstance(sub.value, ast.Name)
                and sub.value.id == "agent_runs" and sub.attr in texts):
            found.add(sub.attr)
        elif own and isinstance(sub, ast.Name) and sub.id in texts:
            found.add(sub.id)
    return found


def _run_texts() -> frozenset[str]:
    """V5. Each module constant of ``agent_runs.py`` that holds a run text,
    also one that a new constant builds from another (to a fixed point)."""
    tree = ast.parse((GATEWAY / "routes/projects/agent_runs.py").read_text(encoding="utf-8"))
    texts = set(RUN_TEXTS)
    while True:
        more = {target.id for node in tree.body if isinstance(node, ast.Assign | ast.AnnAssign)
                for target in (node.targets if isinstance(node, ast.Assign) else [node.target])
                if isinstance(target, ast.Name) and node.value is not None
                and _names(node.value, frozenset(texts), own=True)}
        if more <= texts:
            return frozenset(texts)
        texts |= more


def _executors() -> dict[tuple[str, str], str]:
    """V5. Each function that names a run text ANYWHERE in its body, not only
    in the argument of ``execute``. So a function that builds the SQL in a
    variable first, and then runs ``text(sql)``, is found too."""
    texts = _run_texts()
    found: dict[tuple[str, str], str] = {}
    for path in sorted(GATEWAY.rglob("*.py")):
        source = path.read_text(encoding="utf-8")
        own = path.name == "agent_runs.py"
        for fn in ast.walk(ast.parse(source)):
            if (isinstance(fn, ast.FunctionDef | ast.AsyncFunctionDef)
                    and _names(fn, texts, own=own)):
                found[(path.name, fn.name)] = ast.get_source_segment(source, fn) or ""
    return found


class TestTheBinds:

    def test_the_executors_are_the_listed_ones(self) -> None:
        assert _run_texts() == RUN_TEXTS
        assert set(_executors()) == set(EXECUTORS)

    def test_each_executor_of_the_run_select_passes_the_binds(self) -> None:
        for key, source in _executors().items():
            assert EXECUTORS[key] in source, key
        args = agent_runs._open_run_args("t", "m", "via", None, None)
        assert {agent_runs.ADDR_GONE_BIND, agent_runs.STAND_INS_BIND} <= set(args)
        callers = [s for (_f, name), s in _executors().items() if name != "_own_run"]
        own_run = inspect.getsource(agent_runs._gate_task)
        assert "args = _open_run_args(" in own_run and "_own_run(db, args" in own_run
        assert callers

    def test_each_run_text_needs_both_binds(self) -> None:
        """An unbound name raises, so a missed executor fails loudly."""
        for name in RUN_TEXTS:
            params = set(text(getattr(agent_runs, name)).compile().params)
            assert {agent_runs.ADDR_GONE_BIND, agent_runs.STAND_INS_BIND} <= params, name

    def test_the_binds_follow_the_flags_of_the_org(self, monkeypatch) -> None:
        """R5: the org is an argument from the session or the bound tenant."""
        settings = get_settings()
        monkeypatch.setattr(settings, "agent_questions_orgs", "*")
        monkeypatch.setattr(settings, "agent_answer_addressee_orgs", "")
        monkeypatch.setattr(settings, "agent_answer_stand_ins_orgs", "*")
        off = {agent_runs.ADDR_GONE_BIND: False, agent_runs.STAND_INS_BIND: False}
        assert agent_runs.needs_agent_binds("org-a") == off
        assert agent_runs.needs_agent_binds(None) == off
        monkeypatch.setattr(settings, "agent_answer_addressee_orgs", "org-a")
        assert agent_runs.needs_agent_binds("org-a") == {
            agent_runs.ADDR_GONE_BIND: True, agent_runs.STAND_INS_BIND: True}
        assert agent_runs.needs_agent_binds("org-b") == off
        assert agent_runs.needs_agent_binds(None) == off
        source = inspect.getsource(agent_runs._bound_needs_agent_binds)
        assert "current_tenant()" in source


class TestTheText:

    def test_the_gone_arm_comes_after_answered_and_stranded(self) -> None:
        sql = agent_runs._NEEDS_AGENT_REASON_SQL
        assert sql.index("'answered'") < sql.index("'stranded'") < sql.index(
            "'addressee_gone'")
        arm = sql.split("THEN 'stranded'", 1)[1]
        assert f":{agent_runs.ADDR_GONE_BIND}" in arm
        assert agent_runs.addressee_gone_sql("r") in arm
        assert agent_runs.NEEDS_AGENT_ADDRESSEE_GONE == "addressee_gone"

    def test_the_stand_in_arm_reuses_the_one_record_test(self) -> None:
        gone = agent_runs.addressee_gone_sql("r")
        giver = filters.addressee_sql("gq")
        assert agent_runs._active_stand_in_where(giver, None, "gs") in gone
        assert f":{agent_runs.STAND_INS_BIND}" in gone
        roles = ", ".join(f"'{r}'" for r in sorted(agent_runs.STAND_IN_ROLES))
        assert f"gro.slug IN ({roles})" in gone
        assert "gs.stand_in <> lower(r.member_email)" in gone
        assert agent_runs._giver_only_sql("gq") in gone
        # The member test of `_ASK_FOR_SQL`: active, in the bound org.
        assert "gu.status = 'active'" in gone and filters.BOUND_ORG_SQL in gone

    def test_the_gone_test_reads_the_one_open_question_text(self) -> None:
        gone = agent_runs.addressee_gone_sql("r")
        assert agent_runs._OPEN_ELICITATION_TEST in gone
        assert "ORDER BY a.seq DESC LIMIT 1) gq" in gone
        assert f"content ->> '{filters.ALSO_FOR_KEY}'" in gone
