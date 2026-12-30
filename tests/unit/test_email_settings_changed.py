"""The body of a settings save names the changed settings (task 6954).

Spec: ``project-docs/specs/email_app_master_plan.md`` §13.9.4a, D-EM-87.
Hermetic. The SQL runs for real in ``test_email_settings_changed_r8.py``.
"""
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import httpx
import pytest
from gateway.routes.email import signature as signature_mod
from gateway.routes.email import signature_images
from gateway.routes.email.automation import assistant
from pydantic import ValidationError

from tests.unit import test_email_auto_draft_defaults as base

_AID = "a0000000-0000-4000-8000-000000000001"


def _model(**body):
    return assistant.AssistantSettingsModel.model_validate({"account_id": _AID, **body})


@pytest.mark.parametrize("name", [
    "account_id", "auto_run_choice", "insights_choice", "changed",
    "signature_text", "auto_run_chosen", "draft_model", "abuot",
])
def test_an_unknown_name_is_refused(name) -> None:
    with pytest.raises(ValidationError, match="unknown setting"):
        _model(changed=[name])


def test_a_named_setting_with_no_value_is_refused() -> None:
    """Its model default would take the place of the stored value."""
    with pytest.raises(ValidationError, match="with no value"):
        _model(changed=["about"])


def test_each_saved_column_can_be_named_and_is_in_the_upsert() -> None:
    fields = set(assistant.AssistantSettingsModel.model_fields)
    assert fields >= assistant._SETTABLE
    for column in assistant._SAVED_COLUMNS:
        assert f"'{column}' = ANY(CAST(:changed AS text[]))" in assistant._UPSERT_COLUMNS
    assert "'insights_enabled'" not in assistant._UPSERT_COLUMNS


def test_an_insights_name_with_no_marker_is_refused() -> None:
    """Without the marker the PUT writes nothing, so 200 would be false."""
    with pytest.raises(ValidationError, match="insights_choice"):
        _model(changed=["insights_enabled"], insights_enabled=False)
    assert _model(changed=["insights_enabled"], insights_enabled=False,
                  insights_choice=True).changed == ["insights_enabled"]
    assert _model(changed=["auto_run"], auto_run=True).changed == ["auto_run"]


def test_a_marker_counts_only_with_its_name() -> None:
    req = assistant._named_only(_model(
        changed=["about"], about="x", auto_run=True, auto_run_choice=True,
        insights_enabled=False, insights_choice=True))
    assert (req.auto_run, req.auto_run_choice, req.insights_choice) == (None, False, False)
    assert (req.about, req.signature, req.writing_style) == ("x", "", "")


async def test_a_retired_field_still_logs_in_a_body_with_changed(monkeypatch) -> None:
    """The line is the signal that a client still sends the field."""
    lines: list[str] = []
    monkeypatch.setattr(assistant, "_log", SimpleNamespace(
        info=lambda event, **kw: lines.append(kw["field"])))
    monkeypatch.setattr(assistant, "_retired_fields_logged", set())
    db = base._db(settings=base._settings_row())
    with patch.object(assistant, "get_assistant_settings",
                      AsyncMock(return_value={})):
        await base._put(db, {"about": "x", "draft_model": "tier-fast",
                             "changed": ["about"]})
    assert lines == ["draft_model"]


async def test_a_save_of_another_setting_never_touches_the_signature() -> None:
    """``keep_pasted`` reads an empty signature as a clear."""
    db = base._db(settings=base._settings_row())
    clean, kept = AsyncMock(), AsyncMock()
    with patch.object(signature_images, "signature_for_save", clean), \
            patch.object(signature_mod, "keep_pasted", kept), \
            patch.object(assistant, "get_assistant_settings",
                         AsyncMock(return_value={"draft_replies": True})):
        await base._put(db, {"about": "x", "signature": "<p>old</p>", "changed": ["about"]})
    clean.assert_not_awaited()
    kept.assert_not_awaited()


@pytest.mark.parametrize(("call", "named"), [
    (lambda a: a.update_assistant_settings(_AID, about="x", draft_replies=True),
     ["about", "draft_replies"]),
    (lambda a: a.update_assistant_settings(_AID, auto_run=False), ["auto_run"]),
    (lambda a: a.apply_settings_to_mailboxes(
        account_ids=[_AID], cold_email_blocker="LABEL", follow_up_awaiting_days=0),
     ["cold_email_blocker", "follow_up_awaiting_days"]),
], ids=["one-mailbox", "auto-run", "many-mailboxes"])
async def test_each_chat_tool_names_what_it_changes(monkeypatch, call, named) -> None:
    [body] = await base._agent_saves(monkeypatch, call)
    assert body["changed"] == named
    assert _model(**{k: v for k, v in body.items() if k != "account_id"}).changed == named


async def test_the_held_chat_path_names_what_it_changes(monkeypatch) -> None:
    async def _call(agents):
        monkeypatch.setattr(agents, "_held_card_mode", lambda: True)
        await agents.update_assistant_settings(_AID, draft_replies=True)

    [body] = await base._agent_saves(monkeypatch, _call)
    assert body["changed"] == ["draft_replies"]


_UNCONFIRMED = "not confirmed"


async def _chat(monkeypatch, outcome, call, held=False) -> str:
    """One chat tool over a gateway whose settings PUT answers *outcome*. The
    real ``_patch_settings`` runs."""
    agents = base._load_agent()
    get_body = await base._get(base._db())

    async def _get(path, params=None):
        return [] if path == "/email/accounts" else dict(get_body)

    async def _accounts():
        return [{"id": _AID, "email_address": "me@x.test", "provider": "gmail"}]

    async def _request(method, path, **kw):
        assert (method, path) == ("PUT", "/email/assistant/settings")
        if outcome == "lost":
            raise httpx.ReadTimeout("no answer")
        raise agents.GatewayError("Email PUT failed", outcome)

    async def _yes(**kw):
        return True

    monkeypatch.setattr(agents, "_get", _get)
    monkeypatch.setattr(agents, "_accounts", _accounts)
    monkeypatch.setattr(agents, "_request", _request)
    monkeypatch.setattr(agents, "_egress_held", lambda: False)
    monkeypatch.setattr(agents, "_held_card_mode", lambda: held)
    monkeypatch.setattr("acb_skills.ask_tools.request_confirmation", _yes)
    try:
        return await call(agents)
    except agents.GatewayError as exc:
        # The tool wrapper gives the model the detail of the refusal.
        return f"raised: {exc.detail}"


@pytest.mark.parametrize("outcome", ["lost", 500, 502])
@pytest.mark.parametrize("held", [False, True], ids=["plain", "held"])
async def test_one_mailbox_with_no_clear_end_is_not_called_a_failure(
    monkeypatch, outcome, held,
) -> None:
    said = await _chat(monkeypatch, outcome,
                       lambda a: a.update_assistant_settings(_AID, draft_replies=True), held)
    assert _UNCONFIRMED in said and "raised" in said


@pytest.mark.parametrize(("outcome", "line"), [
    ("lost", "- Not confirmed"), (500, "- Not confirmed"), (503, "- Not confirmed"),
    (404, "- Failed, not changed"), (422, "- Failed, not changed"),
])
async def test_many_mailboxes_say_which_end_each_one_had(monkeypatch, outcome, line) -> None:
    said = await _chat(monkeypatch, outcome, lambda a: a.apply_settings_to_mailboxes(
        account_ids=[_AID], draft_replies=True))
    assert line in said
    assert ("Failed, not changed" in said) is (outcome in (404, 422))
