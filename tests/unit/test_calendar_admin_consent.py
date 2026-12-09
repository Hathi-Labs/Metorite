"""CE-10f (task 5840): the calendar callback detects the Microsoft 365
admin-consent error and returns ``calendar_error=admin_consent``.

Hermetic. The map is the one of the mail callback (``is_admin_consent_error``),
so the two legs never disagree.
"""

from __future__ import annotations

from unittest.mock import AsyncMock

import pytest

from gateway.routes.email.transport import oauth
from gateway.routes.tasks import calendar_connections as cal


@pytest.mark.parametrize(
    ("error", "description"),
    [
        ("access_denied", "AADSTS65001: The user or administrator has not consented."),
        ("consent_required", "AADSTS65001: The user or administrator has not consented."),
        ("access_denied", "AADSTS90094: The grant requires admin permission."),
        ("invalid_request", "AADSTS90095: Admin consent is required."),
        ("admin_consent_required", None),
        ("ADMIN_CONSENT_REQUIRED", ""),
        ("consent_required", "Your administrator must approve this app."),
    ],
)
def test_each_entra_admin_consent_error_maps_to_admin_consent(error, description) -> None:
    assert oauth.is_admin_consent_error(error, description)
    assert cal.consent_error_code("outlook", error, description) == "admin_consent"


@pytest.mark.parametrize(
    ("error", "description", "code"),
    [
        ("access_denied", None, "consent_declined"),
        ("access_denied", "AADSTS65004: User declined to consent.", "consent_declined"),
        ("consent_required", "AADSTS50058: no session", "consent_required"),
        ("consent_required", None, "consent_required"),
        ("server_error", None, "server_error"),
    ],
)
def test_other_outlook_errors_keep_their_code(error, description, code) -> None:
    assert not oauth.is_admin_consent_error(error, description)
    assert cal.consent_error_code("outlook", error, description) == code


def test_google_never_reads_the_entra_map() -> None:
    desc = "AADSTS90094: admin"
    assert cal.consent_error_code("google", "access_denied", desc) == "consent_declined"
    assert cal.consent_error_code("google", "admin_consent_required", desc) == "admin_consent_required"


def test_no_error_is_not_admin_consent() -> None:
    assert not oauth.is_admin_consent_error(None, "AADSTS90094")
    assert not oauth.is_admin_consent_error("", "AADSTS90094")


def test_the_redirect_carries_only_the_code_never_the_description() -> None:
    resp = cal._failed(cal.consent_error_code(
        "outlook", "access_denied", "AADSTS90094: <script>x</script> tenant=abc"),
        "https://app.test")
    assert resp.headers["location"] == "https://app.test/calendar?calendar_error=admin_consent"


@pytest.mark.asyncio
async def test_the_mail_callback_hands_the_description_to_the_calendar_leg(monkeypatch) -> None:
    finish = AsyncMock(return_value="handed")
    monkeypatch.setattr(cal, "is_calendar_state", lambda state, word, user: True)
    monkeypatch.setattr(cal, "finish_consent", finish)
    monkeypatch.setattr(oauth, "_workbench_public_url", lambda: "https://app.test")
    out = await oauth._calendar_handover(
        "microsoft", "st", None, "access_denied", object(), "AADSTS90094: x")
    assert out == "handed"
    assert finish.await_args.kwargs["error_description"] == "AADSTS90094: x"
    assert finish.await_args.args[1] == "outlook"
