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

* M1. ``live_answer_sql`` compares ``p.actor`` (or ``actor`` with no alias)
  with ``r.member_email`` again. ``test_no_answer_sql_compares_actor_inline``
  and ``test_the_answer_reads_compare_nobody_outside_the_helper``.
* M1b. Any SQL of the five modules gains an inline ``member_email`` compare.
  ``test_no_new_sql_compares_member_email_inline``.
* M2. ``live_answer_sql`` drops ``answerer_sql``.
  ``test_the_live_answer_reads_the_helper``.
* M3. ``answerer_sql`` drops the stamp arm, or the text of SW-120, or keys
  the stamp arm on ``answered_as`` and not on ``rule_bound``.
  ``test_the_answerer_holds_both_arms``.
* M4. A route decides an answer with its own text, not ``answer_right``.
  ``test_the_routes_call_answer_right``.
* M5. ``steers_sql`` reads the flag of today, not ``rule_bound``.
  ``test_steers_reads_the_stamp``.
* M6 (SW-121e). A reader of For me, Waiting on me or the bell keeps its own
  text, not ``answer_right_sql``, or the write test and the reader test of a
  stand-in hold two texts. ``test_the_readers_read_the_reader_twin``.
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

#: An inline comparison of the author of a prompt: ``actor`` with an alias
#: (``p.actor``, ``{prompt}.actor``) or with none, on either side, with or
#: without ``lower()``. ``actor_via`` does not match. The fence reads only the
#: string literals of the modules (review P3-b), so Python code that names a
#: variable ``actor`` is not SQL and does not count.
_ACTOR_COMPARE = re.compile(
    r"\bactor\)?\s*(=|<>|!=)|(=|<>|!=)\s*(lower\()?[\w.{}]*\bactor\b")

#: An inline comparison of the run's member, in the same forms.
_MEMBER_COMPARE = re.compile(
    r"\bmember_email\)?\s*(=|<>|!=)|(=|<>|!=)\s*(lower\()?[\w.{}]*\bmember_email\b")

#: The one function that may compare the author with the run's member.
_ACTOR_HELPERS = {"_member_wrote_sql"}

#: Each top-level name of the SQL modules whose SQL compares ``member_email``
#: inline, and why that is no answer rule. A new name fails the fence until
#: someone decides. Keys are ``<module>:<name>``.
MEMBER_COMPARE_ALLOWED: dict[str, str] = {
    "filters.py:_member_wrote_sql": "The helper of the two answerer texts.",
    "filters.py:agent_state_sql": "The display name of the member (a directory lookup).",
    "filters.py:agent_ready_sql": (
        "FORGE-W8: the seen mark of the viewer. It is no answer and no question. "
        "The viewer is the signed session, lower case on both sides (CHECK of 763)."),
    "filters.py:agent_focus_clause": (
        "Waiting on me with AGENT_QUESTIONS_ORGS off: the run's own member or an assignee."),
    "agent_runs.py:_RUN_SELECT": "The display name of the member (a directory lookup).",
    "agent_runs.py:_HOLDER_SQL": "The display name of the holder (a directory lookup).",
    "agent_runs.py:_PLACE_USES_SQL": "The own runs of a member, for the name of a place. No answer.",
    "agent_runs.py:_SESSION_PLACE_SQL": "The own runs of a session. No answer.",
    "agent_runs.py:_SESSION_MODEL_SQL": "The own runs of a session. No answer.",
    "agent_runs.py:_SESSION_RUN_SQL": "The own runs of a session. No answer.",
    "agent_runs.py:_SESSION_CHILD_SQL": "The child runs of a session. No answer.",
    "agent_runs.py:_STOP_CHILD_SQL": "The child runs of a member. No answer.",
    "agent_runs.py:_MOVE_JOB_SQL": "The jobs of the own run. No answer.",
    "agent_runs.py:_OPEN_RUN_SQL": "The open run of a member on a task (the start gate).",
    "agent_runs.py:member_connection_stamp": (
        "FORGE-6b: the owner of a connection (agent_connection.member_email), "
        "read to stamp a run. It is no answer and no question."),
    "agent_runs.py:_TAKE_SEAT_RUN_SQL": (
        "FORGE-5: the member's own run, taken by the claim of a start order. No answer."),
    "agent_runs.py:_replay_start": "The replay of the member's own start.",
    "agent_runs.py:list_my_agent_runs": "The runs of the caller. A list, no answer.",
    "agent_runs.py:_earlier_archive_request": "A typed archive request: only the member.",
    "agent_runs.py:person_may_end_sql": "Who may END a run (Release, Resume). No answer.",
    # SW-121e: answer_right_sql reads these three under the rule. Each keeps the
    # arm of main for the flag off and for a question with no `for`.
    "agent_runs.py:answer_reason_sql": "The `my_agent` reason of D-EA-14 (the arm of main).",
    "agent_runs.py:listed_question_sql": "A typed archive request: only the member.",
    "agent_runs.py:question_reason_sql": "A typed archive request reads `my_agent`.",
    "agent_runs.py:_stand_in_reader_sql": (
        "Q24h: a stand-in is not the run's member. The reader twin of _stand_in_test."),
}

AO = filters.ADDRESSEE_ONLY_PARAM


def _helpers_out(sql: str) -> str:
    """*sql* with each rendered text of the answerer helpers taken out."""
    for helper in (filters.answerer_sql("p", "r", AO), filters.answerer_sql("p", "r", "TRUE"),
                   filters.answer_taker_sql("p", "r", AO),
                   filters.answer_taker_sql("p", "r", "TRUE"),
                   filters.steers_sql("p", "r")):
        sql = sql.replace(helper, " HELPER ")
    return sql


def _literals(node: ast.AST) -> str:
    """The string literals of *node*. An f-string keeps its constant parts,
    with ``{}`` for each value, so ``f"lower({p}.actor) = x"`` reads
    ``lower({}.actor) = x``."""
    out: list[str] = []
    for item in ast.walk(node):
        if isinstance(item, ast.JoinedStr):
            out.append("".join(
                v.value if isinstance(v, ast.Constant) and isinstance(v.value, str) else "{}"
                for v in item.values))
        elif isinstance(item, ast.Constant) and isinstance(item.value, str):
            out.append(item.value)
    return " ".join(out)


def _name_of(node: ast.stmt) -> str | None:
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        return node.name
    if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name):
        return node.targets[0].id
    if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
        return node.target.id
    return None


def compares_in(source: str, pattern: re.Pattern[str]) -> set[str]:
    """The top-level names of *source* whose string literals match *pattern*."""
    found: set[str] = set()
    for node in ast.parse(source).body:
        name = _name_of(node)
        if name is not None and pattern.search(_literals(node)):
            found.add(name)
    return found


def _module_compares(pattern: re.Pattern[str]) -> set[str]:
    found: set[str] = set()
    for name in SQL_MODULES:
        source = (PROJECTS / name).read_text(encoding="utf-8")
        found |= {f"{name}:{n}" for n in compares_in(source, pattern)}
    return found


class TestTheOneText:

    def test_no_answer_sql_compares_actor_inline(self) -> None:
        """Only the helper compares the author of a prompt, in any module."""
        assert _module_compares(_ACTOR_COMPARE) == {f"filters.py:{n}" for n in _ACTOR_HELPERS}

    def test_no_new_sql_compares_member_email_inline(self) -> None:
        """Each inline compare of ``member_email`` in the SQL modules is on the
        list, with its reason. An answer or question text is never on it."""
        found = _module_compares(_MEMBER_COMPARE)
        unknown = found - set(MEMBER_COMPARE_ALLOWED)
        assert not unknown, f"Read the answerer helper, or list it with a reason: {unknown}"
        stale = set(MEMBER_COMPARE_ALLOWED) - found
        assert not stale, f"These no longer compare member_email: {stale}"
        for name in ("live_answer_sql", "answer_changeable_sql", "answerer_sql",
                     "answer_taker_sql", "steers_sql", "addressed_answer_sql",
                     "questions_sql", "_waits_sql", "answer_right", "_answer_right_of",
                     "_refuse_a_taker", "_stamp_answer", "may_answer_run",
                     "_ANSWER_TAKER_SQL", "_LIVE_ANSWER_ONE_SQL", "_LIVE_PROBE"):
            assert not any(k.endswith(f":{name}") for k in found), name

    def test_the_fence_sees_each_form(self) -> None:
        """The patterns catch a compare with an alias, with none, and through
        an f-string, and leave ``actor_via`` alone."""
        for sql in ('X = "lower(actor) = lower(member_email)"',
                    'X = "WHERE p.actor = r.member_email"',
                    'def f(p):\n    return f"lower({p}.actor) = lower({p}.member_email)"',
                    'X = "WHERE :me = lower(actor)"'):
            assert compares_in(sql, _ACTOR_COMPARE), sql
        for sql in ('X = "WHERE member_email = :me"',
                    'X = "WHERE :me = lower(r.member_email)"',
                    'def f(r):\n    return f"lower({r}.member_email) = :me"'):
            assert compares_in(sql, _MEMBER_COMPARE), sql
        assert not compares_in('X = "WHERE actor_via = :v"', _ACTOR_COMPARE)
        assert not compares_in('def f(u):\n    actor = u.email\n    return actor', _ACTOR_COMPARE)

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
        assert "'addressee', 'stand_in'" in on
        # Items 4 and 8 (review P3-a): the stamp arm keys on `rule_bound`, so
        # the flip changes no old row. The taker keeps the same guard.
        assert filters.rule_bound_sql("p") in on and "content ? 'answered_as'" not in on
        assert filters.rule_bound_sql("p") in filters.answer_taker_sql("p", "r", AO)
        assert filters.rule_bound_sql("p") in filters.steers_sql("p", "r")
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
        # The route keeps the arm of main: SW-121e moved only the readers.
        assert "answer_reason_sql(" in inspect.getsource(agent_runs._answer_right_of)
        assert "answer_right_sql(" not in inspect.getsource(agent_runs._answer_right_of)
        assert "holds_answer_role(" in inspect.getsource(agent_runs.answer_right)

    def test_the_readers_read_the_reader_twin(self) -> None:
        """SW-121e (§5.13.8, Q24d). For me, ``can_answer``, Waiting on me and
        the bell read ``answer_right_sql``, the reader twin of
        ``answer_right``. With the rule of main each text is the text of
        ``main``. The write test and the reader test of a stand-in share one
        WHERE of an active record."""
        main = agent_runs.MAIN_READ
        assert agent_runs.answer_right_sql("r", rule=main) == agent_runs.answer_reason_sql("r")
        assert agent_runs.person_may_answer_sql("r") == (
            f"({agent_runs.answer_reason_sql('r')} IS NOT NULL)")
        on = agent_runs.ReaderRule(addressee_only=True, stand_ins=True, stand_in_role="TRUE")
        twin = agent_runs.answer_right_sql("r", rule=on)
        # A question with no `for` reads the arm of main.
        assert f"ELSE {agent_runs.answer_reason_sql('r')} END)" in twin
        assert agent_runs.asked_you_sql("r.id", also_for=True) in twin
        assert "THEN 'stand_in'" in twin
        assert agent_runs._active_stand_in_where(filters.addressee_sql("fn"), ":me", "sis") in twin
        assert agent_runs._active_stand_in_where(":giver", ":me") in agent_runs._ACTIVE_STAND_IN_SQL
        assert f"'{agent_runs.GIVER_ONLY_KEY}'" in twin
        assert agent_runs.person_may_answer_sql("r", rule=on) == f"({twin} IS NOT NULL)"
        # No stand-in arm without its flag. The bell leaves `also_for` out (D249).
        alone = agent_runs.answer_right_sql("r", rule=agent_runs.ReaderRule(addressee_only=True))
        assert "pm_answer_stand_ins" not in alone and "'stand_in'" not in alone
        bell = agent_runs.answer_right_sql("r", rule=agent_runs.ReaderRule(
            addressee_only=True, also_for=False))
        assert agent_runs.asked_you_sql("r.id") in bell
        assert f"'{filters.ALSO_FOR_KEY}'" in twin and f"'{filters.ALSO_FOR_KEY}'" not in bell
        # Each reader names the twin, and passes its rule.
        assert "answer_right_sql(" in inspect.getsource(agent_runs.person_may_answer_sql)
        assert "answer_right_sql(" in inspect.getsource(agent_runs.question_reason_sql)
        assert "rule=rule" in inspect.getsource(agent_runs.waits_on_sql)
        audience = inspect.getsource(agent_runs.question_audience)
        assert "_bell_rule(" in audience and "person_may_answer_sql(" in audience
        assert "ranked_sql(" in inspect.getsource(agent_runs._bell_rule)
        assert "reader_rule(" in inspect.getsource(filters.agent_focus_clause)
        from gateway.routes.projects import agent_questions

        assert "session_reader_rule(" in inspect.getsource(agent_questions.list_agent_questions)
        assert "session_reader_rule(" in inspect.getsource(agent_questions.read_mine)
        assert agent_runs.ranked_sql() == agent_runs.RANKED_SQL

    def test_the_flag_has_one_reader(self) -> None:
        """Only ``filters.answer_addressee_only`` reads the setting."""
        hits = []
        for path in (ROOT / "apps").rglob("*.py"):
            if "agent_answer_addressee_orgs" in path.read_text(encoding="utf-8"):
                hits.append(path.relative_to(ROOT).as_posix())
        assert hits == ["apps/services/gateway/gateway/routes/projects/filters.py"], hits
