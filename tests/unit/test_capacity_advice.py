"""The capacity advisor (SF-12, task 4321). Fixtures only, no database.

Spec: ``project-docs/specs/software_factory.md`` §6.2. The fences:

* the rules, their order, the floor and the "no source" rule
* ``test_the_module_imports_no_io_library``: the module stays pure
* ``test_box_states_equal_the_acb_auth_sets``: the copied literals stay true
"""

from __future__ import annotations

import ast
import re
from dataclasses import replace
from pathlib import Path

import pytest
from acb_common import capacity_advice
from acb_common.capacity_advice import (
    FLOOR_ITEMS,
    CapacityScope,
    FirstReview,
    Machine,
    PersonWaits,
    StationConstraint,
    advise_capacity,
)

ROOT = Path(__file__).resolve().parents[2]
MODULE = ROOT / "packages/acb_common/acb_common/capacity_advice.py"


def M(
    cid: str = "c1",
    label: str = "box-a",
    *,
    offline: bool = False,
    sign_in: str = "signed_in",
    account: str = "ok",
    quota: str = "ok",
    sessions: int = 0,
) -> Machine:
    return Machine(cid, label, offline, sign_in, account, quota, sessions)


def S(**kw) -> CapacityScope:
    return CapacityScope(project_id="p1", project_name="CRM", **kw)


def reviews(approved: int, other: int) -> tuple[FirstReview, ...]:
    a = tuple(FirstReview(f"pr-a{i}", "approve") for i in range(approved))
    b = tuple(FirstReview(f"pr-b{i}", "changes") for i in range(other))
    return a + b


def everything() -> CapacityScope:
    """All five sources fire."""
    return S(
        constraint=StationConstraint("review", 7),
        machines=(M("c1", "box-a", quota="limited"), M("c2", "box-b")),
        ready_count=9,
        person_waits=(PersonWaits("ana@x", 4), PersonWaits("bo@x", 1)),
        first_reviews=reviews(1, 4),
    )


# --- rule 1 ---


def test_rule1_review_constraint_fires():
    a = advise_capacity(S(constraint=StationConstraint("review", 6)))
    assert a is not None and a.rule == 1 and a.kind == "add_reviewer"
    assert a.subject_kind == "project" and a.subject == "p1" and a.subject_label == "CRM"
    assert dict(a.numbers) == {"waiting": 6}


@pytest.mark.parametrize("station", ["verify", "build", "ship"])
def test_rule1_constraint_on_other_station_does_not_fire(station):
    assert advise_capacity(S(constraint=StationConstraint(station, 20))) is None


def test_rule1_constraint_below_floor_does_not_fire():
    assert advise_capacity(S(constraint=StationConstraint("review", FLOOR_ITEMS - 1))) is None


# --- rule 2 ---


def test_rule2_quota_limited_machine_fires():
    for m in (M(quota="limited"), M(account="rate_limited")):
        a = advise_capacity(S(machines=(m,), ready_count=5))
        assert a is not None and a.rule == 2 and a.kind == "quota_blocked"
        assert a.subject_kind == "machine" and a.subject == "c1" and a.subject_label == "box-a"
        assert dict(a.numbers) == {"ready": 5}


def test_rule2_offline_machine_does_not_count():
    m = M(quota="limited", offline=True)
    assert advise_capacity(S(machines=(m,), ready_count=9)) is None


# --- rule 3 ---


def test_rule3_one_person_over_half_fires():
    waits = (PersonWaits("ana@x", 3), PersonWaits("bo@x", 2), PersonWaits("", 9))
    a = advise_capacity(S(person_waits=waits))
    assert a is not None and a.rule == 3 and a.kind == "route_approvals"
    assert a.subject_kind == "person" and a.subject == "ana@x"
    assert dict(a.numbers) == {"held": 3, "total": 5, "share": 0.6}


def test_rule3_exactly_half_does_not_fire():
    waits = (PersonWaits("ana@x", 3), PersonWaits("bo@x", 3))
    assert advise_capacity(S(person_waits=waits)) is None


# --- rule 4 ---


def test_rule4_ready_work_and_idle_machine_fires():
    a = advise_capacity(S(machines=(M(),), ready_count=5))
    assert a is not None and a.rule == 4 and a.kind == "start_lane"
    assert a.subject_kind == "machine" and a.subject == "c1"
    assert dict(a.numbers) == {"ready": 5, "sessions": 0}
    assert "harness" in a.action and "Metorite does not start" in a.action


@pytest.mark.parametrize(
    "m",
    [
        M(sessions=1),
        M(sign_in="signed_out"),
        M(sign_in="unknown"),
        M(quota="near_limit"),
        M(quota="unknown"),
        M(offline=True),
    ],
)
def test_rule4_busy_signed_out_or_limited_machine_is_not_idle(m):
    assert advise_capacity(S(machines=(m,), ready_count=9)) is None


def test_rule4_picks_first_idle_machine_by_label():
    ms = (M("c9", "zeta"), M("c3", "alpha"), M("c1", "alpha"), M("c0", "aaa", sessions=2))
    a = advise_capacity(S(machines=ms, ready_count=6))
    assert a is not None and a.subject == "c1" and a.subject_label == "alpha"


# --- rule 5 ---


def test_rule5_first_pass_below_half_fires():
    a = advise_capacity(S(first_reviews=reviews(2, 3)))
    assert a is not None and a.rule == 5 and a.kind == "improve_briefs"
    assert a.subject_kind == "project" and a.subject == "p1"
    assert dict(a.numbers) == {"reviewed": 5, "approved_first": 2, "rate": 0.4}
    assert advise_capacity(S(first_reviews=reviews(3, 3))) is None


# --- the order, the floor and the sources ---


def test_first_rule_that_fires_wins():
    scope = everything()
    assert advise_capacity(scope).rule == 1
    scope = replace(scope, constraint=None)
    assert advise_capacity(scope).rule == 2
    scope = replace(scope, machines=(M("c2", "box-b"),))
    assert advise_capacity(scope).rule == 3
    scope = replace(scope, person_waits=None)
    assert advise_capacity(scope).rule == 4
    scope = replace(scope, machines=None)
    assert advise_capacity(scope).rule == 5
    scope = replace(scope, first_reviews=None)
    assert advise_capacity(scope) is None


def _floor_scope(rule: int, n: int) -> CapacityScope:
    if rule == 1:
        return S(constraint=StationConstraint("review", n))
    if rule == 2:
        return S(machines=(M(quota="limited"),), ready_count=n)
    if rule == 3:
        return S(person_waits=(PersonWaits("ana@x", n),))
    if rule == 4:
        return S(machines=(M(),), ready_count=n)
    return S(first_reviews=reviews(0, n))


@pytest.mark.parametrize("rule", [1, 2, 3, 4, 5])
def test_floor_of_five_per_rule(rule):
    assert advise_capacity(_floor_scope(rule, FLOOR_ITEMS - 1)) is None
    a = advise_capacity(_floor_scope(rule, FLOOR_ITEMS))
    assert a is not None and a.rule == rule


@pytest.mark.parametrize(
    ("field", "rule"),
    [
        ("constraint", 1),
        ("machines", 2),
        ("ready_count", 2),
        ("person_waits", 3),
        ("machines", 4),
        ("ready_count", 4),
        ("first_reviews", 5),
    ],
)
def test_no_source_no_rule(field, rule):
    scope = replace(_floor_scope(rule, 50), **{field: None})
    assert advise_capacity(scope) is None


def test_empty_scope_returns_none():
    assert advise_capacity(S()) is None
    empty = S(machines=(), ready_count=0, person_waits=(), first_reviews=())
    assert advise_capacity(empty) is None


def test_reason_and_action_are_short_and_have_no_semicolon():
    scopes = [_floor_scope(r, 9) for r in (1, 2, 3, 4, 5)]
    scopes.append(S(machines=(M("c1", "a-very-long-machine-label-name"),), ready_count=123))
    for scope in scopes:
        a = advise_capacity(scope)
        assert a is not None
        for text in (a.reason, a.action):
            assert ";" not in text
            assert len(text.split()) <= 25, text
            assert text.endswith(".") and text.count(". ") == 0, text


# --- the fences ---

_IO_MODULES = {
    "httpx",
    "sqlalchemy",
    "asyncpg",
    "psycopg",
    "psycopg2",
    "os",
    "socket",
    "requests",
    "subprocess",
    "redis",
    "gateway",
    "skill_projects",
    "aiohttp",
    "urllib",
    "pathlib",
    "shutil",
    "time",
    "datetime",
    "random",
    "litellm",
    "acb_llm",
    "acb_auth",
}


def test_the_module_imports_no_io_library():
    source = MODULE.read_text(encoding="utf-8")
    seen: set[str] = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            seen |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module:
            seen.add(node.module.split(".")[0])
    assert not (seen & _IO_MODULES), seen & _IO_MODULES


def test_the_module_never_names_the_machine_table():
    """SW-77: one channel reads the machine record, and it is not this module."""
    source = MODULE.read_text(encoding="utf-8")
    assert not re.search(r"agent_box_" + r"health", source)


def test_box_states_equal_the_acb_auth_sets():
    from acb_auth import agent_oauth

    assert capacity_advice.BOX_SIGN_IN_STATES == agent_oauth.BOX_SIGN_IN_STATES
    assert capacity_advice.BOX_ACCOUNT_STATES == agent_oauth.BOX_ACCOUNT_STATES
    assert capacity_advice.BOX_QUOTA_STATES == agent_oauth.BOX_QUOTA_STATES


def test_the_rules_use_only_known_box_states():
    """Each state word that a rule tests is in the copied sets."""
    source = MODULE.read_text(encoding="utf-8")
    known = (
        set(capacity_advice.BOX_SIGN_IN_STATES)
        | set(capacity_advice.BOX_ACCOUNT_STATES)
        | set(capacity_advice.BOX_QUOTA_STATES)
    )
    used = set(re.findall(r'_state\s*[!=]=\s*"(\w+)"', source))
    assert used and used <= known, used - known


def test_the_thresholds_are_the_values_of_the_spec() -> None:
    """§6.2 sets a floor of 5 items, the `review` station, more than half of
    the approvals and a first-pass rate below one half. The other tests build
    their boundaries from these constants, so this test pins the values.
    Mutation: set ``FLOOR_ITEMS = 4`` -> red."""
    assert capacity_advice.FLOOR_ITEMS == 5
    assert capacity_advice.REVIEW_STATION == "review"
    assert capacity_advice.APPROVAL_SHARE_MAX == 0.5
    assert capacity_advice.FIRST_PASS_RATE_MIN == 0.5


def test_the_words_say_this_project() -> None:
    """The map shows the advice on a project page, so the words name the
    project, never "this app" (metorite-78, AMR-18 review, 2026-11-30).
    Mutation: put "this app" back in rule 1 or rule 3 -> red."""
    one = advise_capacity(S(constraint=StationConstraint("review", 6)))
    assert one is not None
    assert one.action == "Add a reviewer lane, or name a second person who can review this project."
    three = advise_capacity(S(person_waits=(PersonWaits("ana@x", 4), PersonWaits("bo@x", 1))))
    assert three is not None and three.rule == 3
    assert three.action == "Route the approvals for this project to a second person."
    assert three.reason == "One person holds 4 of the 5 open approvals of this project."
    source = MODULE.read_text(encoding="utf-8")
    assert "this app" not in source
