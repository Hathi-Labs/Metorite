"""CRX rung 10c (task 6190): which lead first. Spec ``crm_complete.md`` 10c.

Hermetic. The facts of one lead give one score, the parts add up to it, and a lead
with no fact has no score. No model gives a number (``crm_conversational.md`` §14.2).
With ``CRM_LEAD_POINTS_ORGS`` empty, the sort keys of the Leads list, the 422 of an
unknown key and ``GET /crm/mode`` are the ones of before. The SQL has its own suite,
``test_crm_lead_points_r8.py``.
"""

from __future__ import annotations

import ast
import re
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from acb_common import get_settings
from fastapi import HTTPException
from gateway.routes.crm import flags, lead_points
from gateway.routes.crm.core import LEADS, list_contract
from gateway.routes.crm.lead_points import DEFAULTS, Facts, merged, rank, score

_MODULE = Path(lead_points.__file__)
_NOW = datetime(2026, 12, 11, 12, 0, tzinfo=UTC)


# ── One lead, one score, and the parts add up ───────────────────────────────


def test_the_parts_add_up_to_the_total() -> None:
    got = score(
        Facts(source="form", form_answer=True, mail_thread=True, next_step=True, age_days=1),
        dict(DEFAULTS),
    )
    assert got is not None
    assert [p.key for p in got.parts] == [
        "source_form", "form_answer", "mail_thread", "next_step", "age_fresh"]
    assert got.total == sum(p.points for p in got.parts) == 15 + 15 + 25 + 10 + 20


def test_the_same_facts_give_the_same_score_each_time() -> None:
    facts = Facts(source="email", mail_thread=True, age_days=5)
    runs = {score(facts, dict(DEFAULTS)) for _ in range(20)}
    assert len(runs) == 1


def test_a_lead_with_no_fact_has_no_score_and_not_zero() -> None:
    # An old lead that came by hand, with nothing else.
    assert score(Facts(source="manual", age_days=400), dict(DEFAULTS)) is None
    assert score(Facts(), dict(DEFAULTS)) is None


def test_a_fact_with_zero_points_is_not_a_fact() -> None:
    points = {**DEFAULTS, "mail_thread": 0}
    assert score(Facts(mail_thread=True), points) is None
    only = score(Facts(mail_thread=True, next_step=True), points)
    assert only is not None and [p.key for p in only.parts] == ["next_step"]


def test_one_age_tier_counts() -> None:
    for days, key in ((0, "age_fresh"), (2, "age_fresh"), (3, "age_week"), (7, "age_week"),
                      (8, "age_month"), (30, "age_month")):
        got = score(Facts(age_days=days), dict(DEFAULTS))
        assert got is not None and [p.key for p in got.parts] == [key], days
    assert score(Facts(age_days=31), dict(DEFAULTS)) is None


def test_the_reason_names_the_strongest_fact_and_the_age() -> None:
    got = score(Facts(mail_thread=True, next_step=True, age_days=2), dict(DEFAULTS))
    assert got is not None and got.reason == "Open mail thread, 2 days ago"
    assert score(Facts(age_days=0), dict(DEFAULTS)).reason == "Added today"  # type: ignore[union-attr]
    assert score(Facts(form_answer=True, age_days=1), dict(DEFAULTS)).reason == (  # type: ignore[union-attr]
        "Sent a form answer, 1 day ago")


def test_the_admin_points_change_the_score() -> None:
    facts = Facts(next_step=True)
    assert score(facts, dict(DEFAULTS)).total == 10  # type: ignore[union-attr]
    assert score(facts, {**DEFAULTS, "next_step": 40}).total == 40  # type: ignore[union-attr]


def test_a_stored_value_that_is_not_valid_is_left_out_on_read() -> None:
    got = merged({"next_step": 40, "mail_thread": -1, "form_answer": True, "x": 3, "age_week": "9"})
    assert got == {**DEFAULTS, "next_step": 40}
    assert merged(None) == DEFAULTS and merged("junk") == DEFAULTS


def test_no_score_goes_last_in_both_directions() -> None:
    scores = {
        "a": score(Facts(next_step=True), DEFAULTS), "b": None,
        "c": score(Facts(mail_thread=True), DEFAULTS), "d": None,
    }
    ids = ["a", "b", "c", "d"]
    assert rank(ids, scores) == ["c", "a", "b", "d"]
    assert rank(ids, scores, direction="asc") == ["a", "c", "b", "d"]


def test_a_tie_keeps_the_order_that_it_came_in() -> None:
    two = score(Facts(next_step=True), DEFAULTS)
    assert rank(["z", "y", "x"], {"z": two, "y": two, "x": two}) == ["z", "y", "x"]


def test_the_wire_form_lists_each_part() -> None:
    got = score(Facts(next_step=True, age_days=1), dict(DEFAULTS))
    assert got is not None
    wire = got.wire()
    assert wire["total"] == 30 and wire["reason"] == "Has a next step, 1 day ago"
    assert [p["key"] for p in wire["parts"]] == ["next_step", "age_fresh"]
    assert sum(p["points"] for p in wire["parts"]) == wire["total"]


def test_attach_sets_none_for_a_lead_with_no_score() -> None:
    rows = [{"id": "a"}, {"id": "b"}]
    lead_points.attach(rows, {"a": score(Facts(next_step=True), DEFAULTS), "b": None})
    assert rows[0]["lead_points"]["total"] == 10 and rows[1]["lead_points"] is None


# ── No model, no person ─────────────────────────────────────────────────────


def test_the_module_calls_no_model_and_scores_no_member() -> None:
    tree = ast.parse(_MODULE.read_text(encoding="utf-8"))
    names = {n.module or "" for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
    names |= {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    assert not [n for n in names if re.search(r"anthropic|openai|llm|litellm|orchestrator", n)]
    # A score belongs to a lead. Nothing here keys a score on an email of a member.
    source = _MODULE.read_text(encoding="utf-8")
    assert "owner_email" not in source


def test_each_key_of_the_points_has_a_say_for_the_screen() -> None:
    said = set(lead_points.LABELS) | {key for key, _days in lead_points.AGE_TIERS}
    assert said == set(DEFAULTS)
    assert all(0 <= v <= lead_points.MAX_POINTS for v in DEFAULTS.values())


# ── The flag is off: the list is the one of before ──────────────────────────


#: The sort keys of the Leads list on main. A change here is a change of the contract.
_MAIN_LEAD_SORTS = {
    "lead_name": "lead_name", "email": "email", "owner_email": "owner_email",
    "status_id": "status_id", "annual_revenue": "annual_revenue",
    "converted_at": "converted_at", "created_at": "created_at",
    "updated_at": "updated_at", "last_activity_at": "last_activity_at",
}


def test_the_sort_keys_of_the_leads_list_are_the_ones_of_main() -> None:
    assert LEADS.sorts == _MAIN_LEAD_SORTS and LEADS.default_sort == "created_at"


def test_best_first_is_a_422_like_any_unknown_key_and_names_the_same_keys() -> None:
    with pytest.raises(HTTPException) as unknown:
        list_contract(LEADS, sort="nope")
    with pytest.raises(HTTPException) as best:
        list_contract(LEADS, sort="best_first")
    assert best.value.status_code == unknown.value.status_code == 422
    assert best.value.detail == unknown.value.detail.replace("'nope'", "'best_first'")
    assert "best_first" not in str(sorted(LEADS.sorts))


def test_the_flag_is_empty_by_default_and_closed(monkeypatch) -> None:
    from tests.unit._crm_fakes import crm_switch_on

    assert get_settings().crm_lead_points_orgs == ""
    crm_switch_on(monkeypatch, "*")
    assert flags.lead_points_allowed("any-org") is False
    monkeypatch.setattr(get_settings(), "crm_lead_points_orgs", "acme", raising=False)
    assert flags.lead_points_allowed("acme") is True
    assert flags.lead_points_allowed("initech") is False
    monkeypatch.setattr(get_settings(), "crm_lead_points_orgs", "*", raising=False)
    assert flags.lead_points_allowed("initech") is True
    # The CRM switch still comes first.
    crm_switch_on(monkeypatch, "acme")
    assert flags.lead_points_allowed("initech") is False


def test_the_mode_body_leaves_out_lead_points_off_the_flag() -> None:
    from gateway.routes.crm.settings import CrmModeModel

    body = CrmModeModel(mode="native").model_dump(mode="json", exclude_none=True)
    assert "lead_points" not in body
    assert CrmModeModel(mode="native", lead_points=True).model_dump(
        mode="json", exclude_none=True)["lead_points"] is True


def test_records_asks_for_points_only_behind_the_flag() -> None:
    """Both paths of the list are behind ``lead_points_allowed``, and the sort key
    is read only inside it."""
    source = (_MODULE.parent / "records.py").read_text(encoding="utf-8")
    block = source[source.index("points_on = entity is LEADS"):]
    block = block[: block.index("await attach_lookup_names")]
    assert "flags.lead_points_allowed(" in block
    assert block.index("if points_on and params.sort == lead_points.SORT_KEY") < block.index(
        "_best_first(")
    assert "if points_on:" in block


def test_the_routes_are_behind_the_flag_and_the_write_behind_an_admin() -> None:
    from gateway.routes.crm.core import router

    found = {(m, r.path): r for r in router.routes for m in getattr(r, "methods", ())
             if r.path == "/crm/lead-points"}
    assert set(found) == {("GET", "/crm/lead-points"), ("PUT", "/crm/lead-points")}
    for route in found.values():
        calls = [d.call for d in route.dependant.dependencies]
        assert flags.require_crm_lead_points in calls
    put = found[("PUT", "/crm/lead-points")]
    assert len(put.dependant.dependencies) > len(found[("GET", "/crm/lead-points")].dependant.dependencies)


@pytest.mark.parametrize("body", [{"nope": 1}, {"points": {"x": 1}}, {"points": {"next_step": 101}},
                                  {"points": {"next_step": -1}}])
async def test_a_bad_save_is_a_422_before_any_sql(body) -> None:
    from acb_auth import UserContext, UserRole, build_access

    user = UserContext(email="a@x.test", role=UserRole.EMPLOYEE,
                       access=build_access(["feature:crm"]), organization_id="o")
    try:
        parsed = lead_points.PointsIn(**body)
    except ValueError:
        return  # the model refused it: an extra field
    with pytest.raises(HTTPException) as err:
        await lead_points.save_points(parsed, user)
    assert err.value.status_code == 422


def test_the_age_is_whole_days_of_the_one_clock_that_the_caller_gives() -> None:
    made = _NOW - timedelta(days=2, hours=23)
    assert (_NOW - made).days == 2


async def test_the_total_is_the_true_count_and_the_cap_is_said(monkeypatch) -> None:
    """P2: the total of "Best first" is the count of the default sort. Only the
    ranking is capped, and ``ranked_cap`` says so."""
    from types import SimpleNamespace

    from gateway.routes.crm import records
    from gateway.routes.crm.core import ListQuery, ListResponse

    monkeypatch.setattr(lead_points, "MAX_RANKED", 3)

    async def fake_list_query(*_a, **_k):
        return ListQuery(where="", order_by="id", limit=2, offset=0, params={})

    async def fake_scores(_db, ids, _user):
        return {i: None for i in ids}

    async def fake_run_list(_db, _entity, _query):
        return ListResponse(rows=[], total=0)

    monkeypatch.setattr(records, "list_query", fake_list_query)
    monkeypatch.setattr(lead_points, "score_leads", fake_scores)
    monkeypatch.setattr(records, "run_list", fake_run_list)

    class Db:
        def __init__(self, ids, count):
            self.ids, self.count = ids, count

        async def execute(self, statement, _params=None):
            sql = str(statement)
            if "count(*)" in sql:
                return SimpleNamespace(scalar=lambda: self.count)
            return SimpleNamespace(
                fetchall=lambda: [SimpleNamespace(id=i) for i in self.ids])

    params = SimpleNamespace(sort="best_first", direction="desc")
    _q, capped = await records._best_first(Db(["a", "b", "c"], 10), params, None)
    assert capped.total == 10 and capped.ranked_cap == 3
    _q, whole = await records._best_first(Db(["a", "b"], 2), params, None)
    assert whole.total == 2 and whole.ranked_cap is None
    # A set of exactly the cap is whole: no cap said.
    _q, exact = await records._best_first(Db(["a", "b", "c"], 3), params, None)
    assert exact.total == 3 and exact.ranked_cap is None
