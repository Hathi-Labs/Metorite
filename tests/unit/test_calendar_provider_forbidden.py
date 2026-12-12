"""Task 5844: a 403 of Google or Graph logs its reason word, and an API that is
off in our own Google project does not send the member to an administrator.

Mutations (R7). Drop ``_SERVICE_OFF`` in ``google._call`` -> the ``service_off``
cases. Log the raw path -> ``test_the_path_of_the_log_holds_no_address``.
"""

from __future__ import annotations

from typing import Any

import pytest
from gateway.calendar_sync import http as door
from gateway.calendar_sync import outlook
from gateway.calendar_sync.provider import ProviderError

from tests.unit.test_calendar_sync_read import FakeHttp, answer, cred, provider


@pytest.fixture
def lines(monkeypatch) -> list[tuple[str, dict[str, Any]]]:
    seen: list[tuple[str, dict[str, Any]]] = []

    class Log:
        def warning(self, event: str, **kw: Any) -> None:
            seen.append(("warning", {"event": event, **kw}))

        def error(self, event: str, **kw: Any) -> None:
            seen.append(("error", {"event": event, **kw}))

    monkeypatch.setattr(door, "_log", Log())
    return seen


def _google(**error: Any) -> dict[str, Any]:
    return {"error": {"code": 403, "message": "no, ana@example.test", **error}}


@pytest.mark.asyncio
@pytest.mark.parametrize(("body", "code", "level", "reason"), [
    (_google(errors=[{"reason": "accessNotConfigured"}]), "service_off", "error",
     "accessNotConfigured"),
    (_google(errors=[{"reason": "forbidden"}], details=[{"reason": "SERVICE_DISABLED"}]),
     "service_off", "error", "forbidden"),
    (_google(errors=[{"reason": "forbidden"}]), "forbidden", "warning", "forbidden"),
    (_google(errors=[{"reason": "a secret, with words"}]), "forbidden", "warning", "unknown"),
    (_google(errors="x", details=7), "forbidden", "warning", "unknown"),
    ({}, "forbidden", "warning", "unknown"),
])
async def test_a_google_403_is_mapped_and_logged(lines, body, code, level, reason) -> None:
    http = FakeHttp().on("GET", "/calendars/primary", answer(body, 403))
    with pytest.raises(ProviderError) as info:
        await provider(http).account_identity(cred())
    assert info.value.code == code
    assert lines == [(level, {"event": "calendar_sync.provider_forbidden",
                              "provider": "google_calendar", "reason": reason,
                              "path": "calendars/primary"})]


@pytest.mark.asyncio
async def test_a_graph_403_is_forbidden_and_logs_the_graph_word(lines) -> None:
    from tests.unit.test_calendar_sync_outlook_out import prov

    http = FakeHttp().on("GET", "/me", answer({"error": {"code": "ErrorAccessDenied"}}, 403))
    with pytest.raises(ProviderError) as info:
        await prov(http).account_identity(cred())
    assert info.value.code == "forbidden"
    assert lines == [("warning", {"event": "calendar_sync.provider_forbidden",
                                  "provider": outlook.PROVIDER, "reason": "ErrorAccessDenied",
                                  "path": "v1.0/me"})]


def test_the_path_of_the_log_holds_no_address(lines) -> None:
    for path in ("calendars/ana%40example.test/events?q=ana@example.test",
                 "https://graph.microsoft.com/v1.0/me/calendars/AAMk=/events?x=ana@example.test"):
        door.log_forbidden("p", "forbidden", path)
    assert [line["path"] for _, line in lines] == [
        "calendars/*/events", "v1.0/me/calendars/*/events"]
