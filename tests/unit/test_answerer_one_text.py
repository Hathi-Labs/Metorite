"""SW-121 (task 4825): the one answerer text.

Spec: ``project-docs/specs/agent_coordination.md`` §5.13.8, "The one answerer
text", and RC-A of §5.13.7 ("one concept, many texts"). Two functions hold the
rule of who answered a question:

* the write side, ``agent_runs.answer_right``;
* the read side, ``filters.answerer_sql``, with ``filters.answer_taker_sql``
  for who may take an answer back (rule 7).

No other answer or question SQL compares ``member_email`` or ``actor`` inline.
This file is the structural fence (R7). It needs no database.

**The mutations.** Each one turns the named test red.

* M1. ``live_answer_sql`` compares ``p.actor`` with ``r.member_email`` again.
  ``test_no_answer_sql_compares_actor_inline`` and
  ``test_the_answer_reads_compare_nobody_outside_the_helper``.
* M2. ``live_answer_sql`` drops ``answerer_sql``.
  ``test_the_live_answer_reads_the_helper``.
* M3. ``answerer_sql`` drops the stamp arm, or the text of SW-120.
  ``test_the_answerer_holds_both_arms``.
* M4. A route decides an answer with its own text, not ``answer_right``.
  ``test_the_routes_call_answer_right``.
* M5. ``steers_sql`` reads the flag of today, not ``rule_bound``.
  ``test_steers_reads_the_stamp``.
"""

from __future__ import annotations

import ast
import inspect
import re
from pathlib import Path

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.projects", reason="gateway not installed")

from gateway.routes.projects import agent_runs, analytics_waiting, filters

ROOT = Path(__file__).resolve().parents[2]
PROJECTS = ROOT / "apps/services/gateway/gateway/routes/projects"

#: The modules whose SQL reads an answer or a question.
SQL_MODULES = ("filters.py", "agent_runs.py", "analytics_waiting.py", "rollup.py",
               "agent_questions.py")

#: An inline comparison of the author of a prompt (``<alias>.actor``).
#: ``}`` also counts, so an f-string alias such as ``{prompt}.actor`` matches.
_ACTOR_COMPARE = re.compile(
    r"[\w}]+\.actor\)?\s*(=|<>|!=)|(=|<>|!=)\s*(lower\()?[\w{}]+\.actor\b")

#: An inline comparison of the run's member (``<alias>.member_email``).
_MEMBER_COMPARE = re.compile(
    r"[\w}]+\.member_email\)?\s*(=|<>|!=)|(=|<>|!=)\s*(lower\()?[\w{}]+\.member_email\b")

#: The one function that may compare the author with the run's member.
_ACTOR_HELPERS = {"_member_wrote_sql"}

AO = filters.ADDRESSEE_ONLY_PARAM


def _helpers_out(sql: str) -> str:
    """*sql* with each rendered text of the answerer helpers taken out."""
    for helper in (filters.answerer_sql("p", "r", AO), filters.answerer_sql("p", "r", "TRUE"),
                   filters.answer_taker_sql("p", "r", AO),
                   filters.answer_taker_sql("p", "r", "TRUE"),
                   filters.steers_sql("p", "r")):
        sql = sql.replace(helper, " HELPER ")
    return sql


def _functions_with(pattern: re.Pattern[str], path: Path) -> set[str]:
    """The top-level functions of *path* whose source matches *pattern*."""
    source = path.read_text(encoding="utf-8")
    found: set[str] = set()
    for node in ast.parse(source).body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            text = ast.get_source_segment(source, node) or ""
            if pattern.search(text):
                found.add(node.name)
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            text = ast.get_source_segment(source, node) or ""
            if pattern.search(text):
                found.add(f"<assign line {node.lineno}>")
    return found


class TestTheOneText:

    def test_no_answer_sql_compares_actor_inline(self) -> None:
        """Only the helper compares the author of a prompt with the member."""
        for name in SQL_MODULES:
            found = _functions_with(_ACTOR_COMPARE, PROJECTS / name)
            if name == "filters.py":
                assert found == _ACTOR_HELPERS, found
            else:
                assert not found, (name, found)

    def test_the_answer_reads_compare_nobody_outside_the_helper(self) -> None:
        """The readers of item 5. Each rendered text, with the helpers taken
        out, compares neither ``member_email`` nor ``actor``."""
        reads = {
            "live_answer_sql": filters.live_answer_sql("p.run_id = CAST(:rid AS uuid)"),
            "answer_changeable_sql": filters.answer_changeable_sql("r", "p"),
            "analytics questions_sql": analytics_waiting.questions_sql("TRUE"),
            "the taker of rule 7": agent_runs._ANSWER_TAKER_SQL,
        }
        # The display name of the member is a directory lookup, not an answer.
        name_of_member = analytics_waiting._member_name("r.member_email")
        for name, sql in reads.items():
            rest = _helpers_out(sql).replace(name_of_member, " NAME ")
            assert not _MEMBER_COMPARE.search(rest), (name, rest)
            assert not _ACTOR_COMPARE.search(rest), (name, rest)

    def test_the_live_answer_reads_the_helper(self) -> None:
        sql = filters.live_answer_sql("TRUE")
        assert filters.answerer_sql("p", "r", AO) in sql
        assert filters.answer_taker_sql("p", "r", AO) in sql
        assert filters.steers_sql("p", "r") in sql
        for column in ("AS by", "AS answered_as", "AS on_behalf_of", "AS steers",
                       "AS taker", "AS changeable"):
            assert column in sql, column
        assert filters.live_answer_sql(
            "p.run_id = CAST(:rid AS uuid)") == agent_runs._LIVE_ANSWER_ONE_SQL
        assert agent_runs._LIVE_PROBE == agent_runs._LIVE_ANSWER_ONE_SQL

    def test_the_answerer_holds_both_arms(self) -> None:
        on = filters.answerer_sql("p", "r", AO)
        # Item 3: the stamp of the addressee or a stand-in, while the flag binds.
        assert "'addressee', 'stand_in'" in on and "content ? 'answered_as'" in on
        # Item 4 and SW-120: the member, or the addressee of `in_reply_to`.
        assert filters._member_wrote_sql("p", "r") in on
        assert filters.ask_for_is_sql("aq", "lower(p.actor)") in on
        assert "aq.id = p.in_reply_to" in on
        assert filters.ANSWERER_STAMPS == ("addressee", "stand_in")

    def test_steers_reads_the_stamp(self) -> None:
        sql = filters.steers_sql("p", "r")
        assert "content ->> 'rule_bound'" in sql
        assert ":addressee_only" not in sql
        assert filters.steers_of({"rule_bound": True, "answered_as": "addressee"}) is True
        assert filters.steers_of({"rule_bound": True, "answered_as": None}) is False
        assert filters.steers_of({"rule_bound": False, "answered_as": "addressee"}) is None
        assert filters.steers_of({"answered_as": "member"}) is None

    def test_the_stamp_keys_match_the_writer(self) -> None:
        """The writer spells the keys out for the edge fence. They must be the
        names that the SQL reads."""
        source = inspect.getsource(agent_runs._stamp_answer)
        assert f'content["{filters.ANSWERED_AS_KEY}"] =' in source
        assert f'content["{filters.RULE_BOUND_KEY}"] =' in source
        assert "answer_right(" in source

    def test_the_routes_call_answer_right(self) -> None:
        """The write side. Each route that decides an answer reads
        ``answer_right``, and keeps no text of its own."""
        for fn in (agent_runs._refuse_an_outside_answer, agent_runs.may_answer_run,
                   agent_runs._refuse_a_taker, agent_runs._stamp_answer):
            assert "answer_right(" in inspect.getsource(fn), fn.__name__
        assert "_answer_right_of(" in inspect.getsource(agent_runs.answer_right)
        assert "_answer_right_of(" in inspect.getsource(agent_runs._addressed_to_another)
        assert "_refuse_a_taker(" in inspect.getsource(agent_runs.withdraw_agent_answer)
        assert "_refuse_a_taker(" in inspect.getsource(agent_runs.replace_agent_answer)
        assert "_addressed_to_another(" in inspect.getsource(agent_runs.record_outside_decision)
        # The role test and For me stay as on main (SW-121e).
        assert "answer_reason_sql(" in inspect.getsource(agent_runs._answer_right_of)
        assert "holds_answer_role(" in inspect.getsource(agent_runs.answer_right)

    def test_the_flag_has_one_reader(self) -> None:
        """Only ``filters.answer_addressee_only`` reads the setting."""
        hits = []
        for path in (ROOT / "apps").rglob("*.py"):
            if "agent_answer_addressee_orgs" in path.read_text(encoding="utf-8"):
                hits.append(path.relative_to(ROOT).as_posix())
        assert hits == ["apps/services/gateway/gateway/routes/projects/filters.py"], hits
