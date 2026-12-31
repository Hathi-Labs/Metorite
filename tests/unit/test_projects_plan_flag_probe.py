"""WS-39 EM-3: the flag probe of the browser costs no SQL.

``planView.readPlanFlag`` asks for the plan with a cursor that names nothing.
The flag dependency answers 404 while the flag is off. The route reads the
cursor before it opens a session, so it answers 422 while the flag is on.
"""

import asyncio

import pytest
from fastapi import HTTPException
from gateway.routes.projects import plan_apply


def _no_session():
    raise AssertionError("the probe opened a session")


def test_the_probe_answers_422_before_any_session(monkeypatch):
    monkeypatch.setattr(plan_apply, "_tenant_session", _no_session)
    with pytest.raises(HTTPException) as refusal:
        asyncio.run(plan_apply.get_project_plan(
            "00000000-0000-0000-0000-000000000000", cursor="flag", user=None))
    assert refusal.value.status_code == 422


def test_the_flag_off_answer_is_not_found(monkeypatch):
    monkeypatch.setattr(plan_apply, "plan_view_allowed", lambda _org: False)
    with pytest.raises(HTTPException) as refusal:
        asyncio.run(plan_apply.require_plan_view(user=None))
    assert (refusal.value.status_code, refusal.value.detail) == (404, "Not Found")
