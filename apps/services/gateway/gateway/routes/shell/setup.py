"""``GET /shell/setup``: the state of the setup steps of the member (OB-1a).

``GET /shell/connect`` gives the rows of "Connect your work" (OB-15a, spec
§12.4), from ``gateway.connect_surfaces``. It answers 404 for an org that
``CONNECT_SURFACES_ORGS`` does not name.

``GET /shell/setup/company`` gives the company list, and
``PUT /shell/setup/company/{item_id}`` saves a snooze or a "We do not use this"
for the whole company (SH-12, ``personalization.md`` §18.15). Both need
``admin:members:read``, and both answer 404 for an org that
``SETUP_HEALTH_ORGS`` does not name. ``gateway.setup_company`` holds the rules.

Spec: ``project-docs/specs/onboarding.md`` §7.1. The route runs no SQL. The one
function ``gateway.setup_status.setup_status`` holds the registry and the
queries. The card (OB-2) and the chat (OB-5) read the same function.

The org and the member come from the session (R5, R11). The request names
neither. The route needs no feature, as ``/shell/feed/prefs`` needs none, and
each step carries its own audience. A signed agent has no setup list, so it
gets 404. The card reads it, and so does the chat tool ``home_read`` (OB-5).
Each of the two has its own flag.

Fence: ``tests/unit/test_setup_status_r8.py`` and
``tests/unit/test_setup_status_source.py``.
"""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime
from typing import Any, Literal

from acb_auth import UserContext, get_current_user
from fastapi import Depends, HTTPException, Request
from gateway import setup_company
from gateway.connect_surfaces import connect_surfaces, surfaces_on
from gateway.routes.shell.search import router
from gateway.setup_status import setup_status
from pydantic import BaseModel, ConfigDict, ValidationError, model_validator

logger = logging.getLogger(__name__)

#: The largest body of a choice, in bytes. A choice is one field and one value.
MAX_CHOICE_BYTES = 2_000


@router.get("/setup", summary="The setup steps of the member (OB-1a)")
async def get_setup(user: UserContext = Depends(get_current_user)) -> dict:
    """One item for each step that the member's role and features allow."""
    org = getattr(user, "organization_id", None)
    if getattr(user, "agent", None) is not None or not org or not user.email:
        raise HTTPException(status_code=404, detail="Not found")
    steps = await setup_status(
        str(org), user.email,
        permission=user.has_permission, feature=user.can_use_feature,
    )
    return {"steps": steps}


@router.get("/connect", summary='The rows of "Connect your work" (OB-15a)')
async def get_connect(user: UserContext = Depends(get_current_user)) -> dict:
    """One row for each surface of the member: who connects it, and its state."""
    org = getattr(user, "organization_id", None)
    if (getattr(user, "agent", None) is not None or not org or not user.email
            or not surfaces_on(org)):
        raise HTTPException(status_code=404, detail="Not found")
    return {"surfaces": await connect_surfaces(str(org), user)}


class CompanyChoice(BaseModel):
    """The body of ``PUT /shell/setup/company/{item_id}``: one field, one value.

    The server writes the time, the admin and the org, so the body names none."""

    model_config = ConfigDict(extra="forbid")

    field: Literal["snoozed_until", "skipped"]
    #: No default, so a body that forgets it never wakes an item.
    value: Any

    @model_validator(mode="after")
    def _check(self) -> CompanyChoice:
        # No input in a message: a lone surrogate in it cannot be encoded.
        from gateway.routes.shell.prefs import PUSH_PROMPT_MAX_SNOOZE, _prompt_time

        if self.field == "skipped":
            if not isinstance(self.value, bool):
                raise ValueError("skipped is true or false")
        elif self.value is not None:
            when, now = _prompt_time(self.value), datetime.now(UTC)
            if when is None or not now < when <= now + PUSH_PROMPT_MAX_SNOOZE:
                raise ValueError(
                    "snoozed_until is a time with an offset, at most 366 days ahead, or null")
            self.value = when.isoformat()
        return self


def _company_org(user: UserContext) -> str:
    """The org of an admin who may read the company list. The flag and the agent
    test come first, so a dark org says nothing."""
    org = getattr(user, "organization_id", None)
    if (getattr(user, "agent", None) is not None or not org or not user.email
            or not setup_company.setup_health_on(org)):
        raise HTTPException(status_code=404, detail="Not found")
    if not user.has_permission(setup_company.READ_PERMISSION):
        raise HTTPException(status_code=403, detail="Forbidden")
    return str(org)


def _unavailable(event: str, exc: Exception) -> HTTPException:
    logger.warning(event, extra={"error": type(exc).__name__})
    return HTTPException(status_code=503, detail="unavailable")


async def _body(request: Request) -> Any:
    """The JSON of the body. The route reads it after its own checks, so a caller
    whom a check refuses never learns that a body was bad."""
    raw = bytearray()
    async for chunk in request.stream():
        raw.extend(chunk)
        if len(raw) > MAX_CHOICE_BYTES:
            raise HTTPException(status_code=422, detail="The body is too long")
    try:
        return json.loads(bytes(raw))
    except (ValueError, RecursionError):
        return None


@router.get("/setup/company", summary="The setup list of the company (SH-12)")
async def get_company_setup(user: UserContext = Depends(get_current_user)) -> dict:
    """One item for each company row that the admin may see."""
    org = _company_org(user)
    try:
        return {"items": await setup_company.company_setup(org, user)}
    except Exception as exc:
        raise _unavailable("shell.setup_company.read_failed", exc) from exc


@router.put("/setup/company/{item_id}",
            summary="Snooze one item for the company, or say that it is not used (SH-12)")
async def put_company_setup(
    item_id: str, request: Request, user: UserContext = Depends(get_current_user),
) -> dict:
    """Save one choice for the whole company, and return the stored choice."""
    org = _company_org(user)
    step = setup_company.company_item(item_id)
    if step is None:
        raise HTTPException(status_code=404, detail="Not found")
    if not user.has_permission(setup_company.snooze_permission(step)):
        raise HTTPException(status_code=403, detail="Forbidden")
    try:
        shows = await setup_company.item_shows(org, user, step)
    except Exception as exc:
        raise _unavailable("shell.setup_company.read_failed", exc) from exc
    if not shows:
        raise HTTPException(status_code=404, detail="Not found")
    try:
        choice = CompanyChoice.model_validate(await _body(request))
    except ValidationError as exc:
        raise HTTPException(
            status_code=422,
            detail=exc.errors(include_url=False, include_context=False, include_input=False),
        ) from exc
    try:
        return await setup_company.choose(org, user, step, choice.field, choice.value)
    except Exception as exc:
        raise _unavailable("shell.setup_company.write_failed", exc) from exc
