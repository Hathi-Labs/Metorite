"""The chat says the time in a stage (CRX 5b, task 6112). No new tool: ``crm_stage_dwell``
takes ``entity`` and ``pipeline``, and the journey line of ``get_timeline`` says the median of
the stage of now. Hermetic: no gateway, no database.
"""

from __future__ import annotations

from typing import Any

import pytest
from acb_skills import crm_tools as _T

from tests.unit._crm_agent_fakes import FakeClient, FakeResponse, load_agent_module

PIPES = {"deal": [{"id": "d1", "name": "Machines", "kind": "deal"},
                  {"id": "d2", "name": "Service", "kind": "deal"}],
         "lead": [{"id": "l1", "name": "Website", "kind": "lead"}]}
BODY = {"stages": [
    {"name": "Meet", "samples": 12, "median_days": 9.0, "p90_days": 14.0, "max_dwell_days": 10},
    {"name": "Quote", "samples": 2, "median_days": None, "p90_days": None}],
    "overdue": [], "overdue_total": 0}


def _gateway(monkeypatch: pytest.MonkeyPatch, off: bool = False) -> list[dict[str, Any]]:
    calls: list[dict[str, Any]] = []

    def answer(call: dict[str, Any]) -> Any:
        if call["path"].startswith("/crm/pipelines"):
            return PIPES[call["params"].get("kind", "deal")]
        return BODY

    class Client(FakeClient):
        async def request(self, method: str, url: str, **kw: Any) -> FakeResponse:
            res = await super().request(method, url, **kw)
            if off and "entity" in (kw.get("params") or {}):
                return FakeResponse({"detail": {"code": "stage_time_off", "message": "Off."}}, 404)
            return res

    monkeypatch.setenv("GATEWAY_INTERNAL_TOKEN", "test-internal-token")
    monkeypatch.setattr(_T.httpx, "AsyncClient", lambda **_kw: Client(calls, answer))
    monkeypatch.setattr(_T, "_current_user_email", lambda: "sales@x.test")
    return calls


async def test_a_plain_question_reads_the_recorded_visits(monkeypatch) -> None:
    calls = _gateway(monkeypatch)
    said = await _T.crm_stage_dwell(days=7)
    assert len(calls) == 1
    assert calls[0]["params"]["entity"] == "deals" and str(calls[0]["params"]["days"]) == "7"
    assert "Meet: median 9.0 · p90 14.0 over 12 visits" in said and "departures" not in said


async def test_with_the_flag_off_a_plain_question_is_the_one_of_before(monkeypatch) -> None:
    calls = _gateway(monkeypatch, off=True)
    said = await _T.crm_stage_dwell(page=2)
    assert said.startswith("Days in each deal stage:") and "over 12 departures" in said
    assert set(calls[-1]["params"]) <= {"days", "page", "page_size"}
    assert str(calls[-1]["params"]["page"]) == "2"


async def test_leads_and_a_pipeline_by_name(monkeypatch) -> None:
    calls = _gateway(monkeypatch)
    said = await _T.crm_stage_dwell(entity="leads", pipeline="website")
    assert calls[-1]["params"]["entity"] == "leads" and calls[-1]["params"]["pipeline_id"] == "l1"
    assert "Days in each lead stage in Website" in said and "both days recorded" in said
    assert "Meet: median 9.0 · p90 14.0 over 12 visits" in said
    # Too few stays: no number.
    assert "Quote: too few recorded visits" in said and "over 2" not in said
    assert "past their limit" not in said
    said = await _T.crm_stage_dwell(pipeline="Service")
    assert calls[-1]["params"]["entity"] == "deals" and calls[-1]["params"]["pipeline_id"] == "d2"
    assert "limit 10" in said and "Deals past their limit: 0." in said


async def test_a_word_that_is_no_kind_or_no_pipeline(monkeypatch) -> None:
    _gateway(monkeypatch)
    assert (await _T.crm_stage_dwell(entity="contacts")).startswith("Refused:")
    said = await _T.crm_stage_dwell(entity="leads", pipeline="Nope")
    assert "No lead pipeline" in said and "Website" in said


async def test_with_the_flag_off_deals_read_the_numbers_of_before(monkeypatch) -> None:
    calls = _gateway(monkeypatch, off=True)
    said = await _T.crm_stage_dwell(entity="deals")
    assert "over 12 departures" in said and "entity" not in calls[-1]["params"]
    said = await _T.crm_stage_dwell(entity="leads")
    assert "is not on for this CRM" in said and said != _T.CRM_OFF


def test_the_journey_line_says_the_median_and_the_limit() -> None:
    module = load_agent_module("crm_assistant_stage_time")
    item = {"kind": "stage", "stage": "Meet", "seconds": 12 * 86_400, "at": None, "now": True,
            "basis": "recorded", "usual": {"median_days": 9.0, "samples": 14},
            "past_limit_days": 10}
    said = module._journey_text({"items": [item]})
    assert "NOW (the median in this stage is 9.0 days, over 14 recorded visits that ended, " \
           "past its limit of 10 days)" in said
    plain = {k: v for k, v in item.items() if k not in ("usual", "past_limit_days")}
    assert module._journey_text({"items": [plain]}).endswith("so far, NOW.")
