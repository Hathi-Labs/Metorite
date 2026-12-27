"""The settings read tells the page if Insights exists (task 6933).

Spec: ``project-docs/specs/email_app_master_plan.md`` §13.9.4, EM-T14d-2a.
``GET`` and ``PUT /email/assistant/settings`` answer ``insights_available``,
and the AI settings tab draws the Insights switch only for True. Hermetic. The
R8 half is ``test_email_insights_switch_r8.py``.
"""
from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import get_settings
from acb_common.db import bind_tenant, release_tenant

from tests.unit.test_email_auto_draft_defaults import _db, _executed, _get, _put

_ORG = "11111111-1111-4111-8111-111111111111"


@contextmanager
def _as_org(org: str) -> Iterator[None]:
    token = bind_tenant(org)
    try:
        yield
    finally:
        release_tenant(token)


@pytest.mark.parametrize(("flag", "orgs", "available"), [
    (False, "*", False),
    (True, "", False),
    (True, "22222222-2222-4222-8222-222222222222", False),
    (True, _ORG, True),
    (True, "*", True),
], ids=["flag-off", "no-org-listed", "another-org", "this-org", "all-orgs"])
async def test_the_get_and_the_put_say_if_insights_exists(
    monkeypatch, flag, orgs, available,
) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "email_insights", flag, raising=False)
    monkeypatch.setattr(settings, "email_insights_orgs", orgs, raising=False)
    with _as_org(_ORG):
        got = await _get(_db())
        put = await _put(_db(), got)
    assert got["insights_available"] is available
    assert put["insights_available"] is available


async def test_a_save_of_the_get_body_is_no_insights_choice(monkeypatch) -> None:
    """The page and the chat tool send the GET body back. With the new field
    in it, the PUT still binds no choice."""
    monkeypatch.setattr(get_settings(), "email_insights", True, raising=False)
    monkeypatch.setattr(get_settings(), "email_insights_orgs", "*", raising=False)
    with _as_org(_ORG):
        body = await _get(_db())
        db = _db()
        await _put(db, {**body, "about": "New text"})
    (_sql, params), = _executed(db, "INSERT INTO email_assistant_settings")
    assert params["ins_choice"] is False
