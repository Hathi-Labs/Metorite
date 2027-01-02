"""The control client of the WhatsApp link service (TC-WA-1, task 4485, D272).

Spec: ``project-docs/specs/team_chats.md`` §7.12.2 rules 1, 8, 12 to 14. The
page of TC-WA-3 calls it through its routes.

The gateway calls the service at ``WA_GROUP_TRIAL_CONTROL``:
``/v2/pair``, ``/v2/status``, ``/v2/groups``, ``/v2/cancel``,
``/v2/logout``, ``/v2/people`` and ``/v2/answer``. Each call is a POST, sealed and signed for the BOUND org of the session (``acb_common.db.current_tenant``).
The org never comes from the browser (R5). The body is the empty JSON object,
for ``/v2/people`` it names one group,
and for ``/v2/answer`` it holds the one answer of Mira to a tag.

Rules that must stay true:

* **Closed by default.** With an empty ``WA_GROUP_TRIAL_SECRET``, or with a
  control address that is not loopback, the client calls nothing and raises
  :class:`ControlError`.
* **An answer counts only with a good** ``X-Metorite-Answer`` over
  ``answer.<status>.<signature of the request>``, an envelope that opens, and
  a body that fits the schema of that path and status. Each other answer
  raises ``bad_answer``.
* The client waits :data:`TIMEOUT_S` seconds, and :data:`GROUPS_TIMEOUT_S` for
  ``/v2/groups``, ``/v2/people`` and ``/v2/answer`` (rule 13).
* **No log line holds a QR code, a title, a name, a phone or a JID.** A line holds
  the path, the status and a fixed code. The QR goes only to the caller.

Fence: ``tests/unit/test_wa_connect_r8.py`` (a local fake service).
"""

from __future__ import annotations

import ipaddress
import json
import time
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

import httpx
from acb_common import get_logger, get_settings

from gateway.team_channels import wa_wire

_log = get_logger("gateway.team_channels.wa_control")

TIMEOUT_S = 5.0
GROUPS_TIMEOUT_S = 15.0

PATHS: tuple[str, ...] = ("/v2/pair", "/v2/status", "/v2/groups", "/v2/cancel", "/v2/logout",
                          "/v2/people", "/v2/answer", "/v2/direct", "/v2/direct-mode")

#: The schema of each answer that the client takes, by path and status
#: (rule 12). Each other pair is a bad answer.
_ANSWERS: dict[tuple[str, int], str] = {
    ("/v2/pair", 200): "status", ("/v2/pair", 409): "error", ("/v2/pair", 429): "error",
    # The store of the service did not open. The page says "try again".
    ("/v2/pair", 503): "status",
    ("/v2/status", 200): "status",
    ("/v2/groups", 200): "groups", ("/v2/groups", 409): "error",
    ("/v2/cancel", 200): "status",
    ("/v2/logout", 200): "status",
    # A service from before FO-71b answers a bare 404, and that is a bad answer.
    ("/v2/people", 200): "people", ("/v2/people", 409): "error",
    # A 409 posted nothing. A 502 may have posted (FO-71b part 3).
    ("/v2/answer", 200): "answer", ("/v2/answer", 409): "error", ("/v2/answer", 502): "error",
    # WN-10. The same rule: a 409 sent nothing, and a 502 may have sent.
    ("/v2/direct", 200): "direct_sent", ("/v2/direct", 409): "error",
    ("/v2/direct", 502): "error",
    ("/v2/direct-mode", 200): "direct_mode", ("/v2/direct-mode", 409): "error",
}


#: The paths whose service waits for WhatsApp.
_SLOW = ("/v2/groups", "/v2/people", "/v2/answer", "/v2/direct")


class ControlError(RuntimeError):
    """A call that did not give a good answer. ``code`` is one of
    ``closed`` (no secret), ``not_loopback``, ``unbound`` (no org),
    ``unavailable`` (no answer in time), ``refused`` (a 401),
    ``try_again`` (a signed 503 of ``/v2/pair``: the store of the service did
    not open) and ``bad_answer``. It holds no value of a body. ``unreached`` is True
    when no connection opened, so the service never got the call."""

    def __init__(self, code: str, *, unreached: bool = False) -> None:
        super().__init__(code)
        self.code = code
        self.unreached = unreached


@dataclass(frozen=True)
class ControlAnswer:
    """A good answer of the service: the status and the plain body. The
    ``repr`` hides the body, because it can hold a QR code."""

    status: int
    body: dict[str, Any]

    def __repr__(self) -> str:
        return f"ControlAnswer(status={self.status})"


def loopback_url(url: str) -> bool:
    """True when *url* is ``http`` on a loopback address, with no user part."""
    try:
        parts = urlsplit(url or "")
        host = parts.hostname or ""
        if parts.scheme != "http" or parts.username or parts.password:
            return False
        if host == "localhost":
            return True
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def _org() -> str:
    """The org that the session bound. No caller gives one (§7.12.2 rule 9)."""
    from acb_common.db import current_tenant

    org = str(current_tenant() or "").strip().lower()
    if not wa_wire.good_org(org):
        raise ControlError("unbound")
    return org


async def call(path: str, body: dict[str, Any] | None = None) -> ControlAnswer:
    """POST *path* to the service for the bound org, and give its answer.
    Raises :class:`ControlError`."""
    if path not in PATHS:
        raise ControlError("bad_path")
    settings = get_settings()
    secret = str(getattr(settings, "wa_group_trial_secret", "") or "")
    base = str(getattr(settings, "wa_group_trial_control", "") or "")
    if not secret:
        raise ControlError("closed")
    if not loopback_url(base):
        raise ControlError("not_loopback")
    org = _org()
    k = wa_wire.keys(secret)
    t = str(int(time.time()))
    envelope = wa_wire.seal(k, json.dumps(body or {}, separators=(",", ":")).encode(),
                            wa_wire.request_aad(t, path, org))
    signature = wa_wire.sign_request(k, t, path, org, envelope)
    timeout = GROUPS_TIMEOUT_S if path in _SLOW else TIMEOUT_S
    try:
        async with httpx.AsyncClient(timeout=timeout, trust_env=False,
                                     follow_redirects=False) as client:
            got = await client.post(
                base.rstrip("/") + path, content=envelope,
                headers={"Content-Type": "application/json", wa_wire.TIME_HEADER: t,
                         wa_wire.ORG_HEADER: org, wa_wire.SIGNATURE_HEADER: signature})
    except httpx.HTTPError as exc:
        _log.warning("team_chats.wa_control", path=path, code="unavailable",
                     error=type(exc).__name__)
        raise ControlError("unavailable", unreached=isinstance(
            exc, (httpx.ConnectError, httpx.ConnectTimeout))) from None
    return _answer(k, path, signature, got)


def _answer(k: wa_wire.Keys, path: str, signature: str, got: httpx.Response) -> ControlAnswer:
    status = got.status_code
    if status == 401:
        _log.warning("team_chats.wa_control", path=path, status=status, code="refused")
        raise ControlError("refused")
    schema = _ANSWERS.get((path, status))
    body: Any = None
    if schema is not None and wa_wire.verify_answer(
            k, status, signature, got.headers.get(wa_wire.ANSWER_HEADER)):
        try:
            body = json.loads(wa_wire.open_answer(k, status, signature, got.content))
        except (wa_wire.WireError, ValueError, RecursionError):
            body = None
    if schema is None or body is None or not wa_wire.fits(schema, body):
        _log.warning("team_chats.wa_control", path=path, status=status, code="bad_answer")
        raise ControlError("bad_answer")
    if status == 503:
        _log.warning("team_chats.wa_control", path=path, status=status, code="try_again")
        raise ControlError("try_again")
    _log.info("team_chats.wa_control", path=path, status=status, code="ok")
    return ControlAnswer(status=status, body=body)


async def pair() -> ControlAnswer:
    """Start a pairing: 200 ``pairing``, 409 ``exists`` (a device is connected
    or is removed now) or 429 ``full``. A 503 raises ``try_again``."""
    return await call("/v2/pair")


async def status() -> ControlAnswer:
    """The state of the device. ``qr`` comes only in ``pairing``. Never log
    it, store it or put it in Redis (rule 14)."""
    return await call("/v2/status")


async def groups() -> ControlAnswer:
    """The groups of the number: 200, or 409 ``not_connected``."""
    return await call("/v2/groups")


async def cancel() -> ControlAnswer:
    """End the pairing that runs. The answer is the state after it: ``none``
    when a pairing ended, or the state of a paired device, which a cancel
    never logs out."""
    return await call("/v2/cancel")


async def logout() -> ControlAnswer:
    """Log the device out at WhatsApp. The service deletes its store."""
    return await call("/v2/logout")


async def people(group: str) -> ControlAnswer:
    """The people of *group*, with no row for the number of the company. 200, or
    409 ``not_connected`` or ``not_in_group``. *group* comes from the row of the
    link in the bound org, never from a request."""
    return await call("/v2/people", {"group": group})


async def answer(*, group: str, to: str, answer_id: str, text: str) -> ControlAnswer:
    """Post *text* as the answer to the message *to* of *group*: 200, 409 when the
    service posted nothing, or 502 when nobody knows. ``wa_answer`` is the ONE
    caller. Each value but the text comes from the rows of the bound org. Never
    call it a second time for one answer."""
    return await call("/v2/answer", {"group": group, "to": to, "id": answer_id, "text": text})
