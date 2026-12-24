"""A refused body of the guess comes back with no text of the member, and no
log holds it (WS-64 PF-2, task 6577).

Spec: ``project-docs/specs/one_projects_app.md`` §9f.5 item 7. Code:
``gateway/no_echo.py``, on the route of ``gateway/routes/projects/guess.py``.
The calls go through the real gateway app. A body is refused before any SQL,
so the suite needs no database.

Mutations (R7): each one goes red here. Take ``route_class_override`` off the
route. Add ``"input"`` to ``no_echo.ERROR_KEYS``. Drop the
``extra_forbidden`` line of ``no_echo``.
"""

from __future__ import annotations

import asyncio
import logging
import traceback
from typing import Any

import pytest

pytest.importorskip("gateway.routes.projects", reason="gateway not installed")

import httpx
import structlog
from acb_auth import UserContext, UserRole, build_access, get_current_user
from acb_common import get_settings

SECRET = "zebrasecret"
ORG = "00000000-0000-0000-0000-0000000000a1"

#: Each body that the route refuses. Each one holds SECRET.
BAD: dict[str, bytes] = {
    "a lone surrogate": b'{"text":"\\ud83d zebrasecret upkeep"}',
    "a lone surrogate in a key": b'{"text":"x","zebrasecret \\ud83d":1}',
    "an extra key": b'{"text":"x","zebrasecret":1}',
    "a long text": b'{"text":"zebrasecret ' + b"x" * 500 + b'"}',
    "a list": b'["zebrasecret"]',
    "a list as the text": b'{"text":["zebrasecret"]}',
    "no text": b'{"zebrasecret":"zebrasecret"}',
    "no JSON": b"zebrasecret",
    "an open string": b'{"text":"zebrasecret',
    "no UTF-8": b'{"text":"zebrasecret \xff"}',
    "too deep": b'{"zebrasecret":' + b"[" * 200_000,
}


def _post(body: bytes, caplog: Any) -> tuple[int, str, str]:
    """The status, the answer, and all that the server writes to a log. An
    exception that leaves the app counts as a log line: uvicorn writes its
    whole traceback."""
    from gateway.main import app

    user = UserContext(email="m@pf2.test", role=UserRole.EMPLOYEE,
                       access=build_access(["feature:projects"]), organization_id=ORG)

    async def go() -> httpx.Response:
        async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://pf2.test") as client:
            return await client.post("/projects/my/guess", content=body,
                                     headers={"content-type": "application/json"})

    caplog.set_level(logging.DEBUG)
    before = app.dependency_overrides.get(get_current_user)
    app.dependency_overrides[get_current_user] = lambda: user
    try:
        with structlog.testing.capture_logs() as lines:
            try:
                answer = asyncio.run(go())
                status, said, raised = answer.status_code, answer.text, ""
            except Exception as exc:
                status, said, raised = 500, "", "".join(traceback.format_exception(exc))
    finally:
        if before is None:
            app.dependency_overrides.pop(get_current_user, None)
        else:
            app.dependency_overrides[get_current_user] = before
    return status, said, f"{lines} {caplog.text} {raised}"


@pytest.mark.parametrize("case", BAD)
def test_a_refused_body_is_a_422_with_no_text_of_it(case: str, monkeypatch, caplog) -> None:
    monkeypatch.setattr(get_settings(), "plain_flow_orgs", ORG, raising=False)
    status, said, logged = _post(BAD[case], caplog)
    assert SECRET not in logged, "a log holds the text"
    assert SECRET not in said, "the answer holds the text"
    assert status == 422
    assert '"input"' not in said and '"ctx"' not in said


@pytest.mark.parametrize(("case", "status"), [
    ("a lone surrogate", 404), ("an extra key", 404), ("a long text", 404),
    # FastAPI parses the JSON before a dependency runs.
    ("no JSON", 422), ("no UTF-8", 422),
])
def test_the_flag_off_says_no_text_either(case: str, status: int, monkeypatch, caplog) -> None:
    monkeypatch.setattr(get_settings(), "plain_flow_orgs", "", raising=False)
    got, said, logged = _post(BAD[case], caplog)
    assert got == status
    assert SECRET not in said and SECRET not in logged
