"""One HTTP client for the five routes of link mode.

It follows no redirect: Metorite answers each route itself, and a 3xx is an
error (§3.8.5). It never logs the credential or the device code.
"""

from __future__ import annotations

from typing import Any

import httpx

from tally_bridge.brand import product_name
from tally_bridge.transport.link import protocol as p

#: Metorite holds a poll up to 25 s (§3.8.5). The client waits a little longer.
POLL_TIMEOUT_S = 35.0
CALL_TIMEOUT_S = 15.0


class LinkApi:
    def __init__(
        self,
        base_url: str,
        transport: httpx.AsyncBaseTransport | None = None,
        kind: str = p.KIND,
    ) -> None:
        self._base = base_url.rstrip("/")
        self._transport = transport
        #: CONN-2 (BC-D2): the kind of the settings, which the pairing start sends.
        self._kind = kind

    def _client(self, timeout: float) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            base_url=self._base,
            transport=self._transport,
            timeout=timeout,
            follow_redirects=False,
            headers={"user-agent": "tally-bridge"},
        )

    async def _post(
        self,
        path: str,
        body: dict[str, Any] | None,
        *,
        credential: str | None = None,
        timeout: float = CALL_TIMEOUT_S,
    ) -> httpx.Response:
        headers = {"authorization": f"Bearer {credential}"} if credential else {}
        async with self._client(timeout) as client:
            answer = await client.post(path, json=body or {}, headers=headers)
        if 300 <= answer.status_code < 400:
            raise p.LinkError(f"{product_name()} answered {path} with a redirect.")
        if credential and answer.status_code in (401, 403):
            # Only {"error": "revoked"} ends the link (§3.8.14). A pause of the
            # org, a gate or a proxy answers otherwise, and the program keeps
            # its credential.
            if answer.status_code == 401 and _error_code(answer) == "revoked":
                raise p.Revoked("Disconnected by your admin.")
            raise p.Refused(f"{product_name()} refused {path} (HTTP {answer.status_code}).")
        return answer

    async def pair_start(self, domain: str, machine: str, version: str) -> p.PairStart:
        answer = await self._post(
            p.PAIR_START,
            {"domain": domain, "machine": machine, "version": version, "kind": self._kind},
        )
        if answer.status_code != 200:
            raise p.LinkError(f"The connect start answered HTTP {answer.status_code}.")
        return p.pair_start_from(_json(answer))

    async def pair_poll(self, device_code: str) -> p.Paired | str:
        """The pairing, or the RFC 8628 error code: ``authorization_pending``,
        ``slow_down``, ``expired_token`` or ``access_denied``."""
        answer = await self._post(p.PAIR_POLL, {"device_code": device_code})
        if answer.status_code == 200:
            return p.paired_from(_json(answer))
        if answer.status_code == 400:
            error = _error_code(answer)
            if error in ("authorization_pending", "slow_down", "expired_token", "access_denied"):
                return str(error)
        raise p.LinkError(f"The connect check answered HTTP {answer.status_code}.")

    async def poll(
        self, credential: str, tally_up: bool, version: str, copy_at: str | None = None
    ) -> list[p.LinkRequest]:
        answer = await self._post(
            p.LINK_POLL,
            {"tally": "up" if tally_up else "down", "version": version, "copy_at": copy_at},
            credential=credential,
            timeout=POLL_TIMEOUT_S,
        )
        if answer.status_code != 200:
            raise p.LinkError(f"The request check answered HTTP {answer.status_code}.")
        return p.requests_from(_json(answer))

    async def reply(self, credential: str, reply: p.LinkReply) -> None:
        answer = await self._post(
            p.LINK_REPLY,
            {"id": reply.id, "status": reply.status, "headers": reply.headers, "body": reply.body},
            credential=credential,
        )
        # 404: the request belongs to no connection of this credential, or it
        # ended. Metorite drops a late reply, so the program drops it too.
        if answer.status_code not in (200, 404):
            raise p.LinkError(f"The reply answered HTTP {answer.status_code}.")

    async def revoke(self, credential: str) -> None:
        """RFC 7009: an unknown credential also gets 200. A revoked one is
        gone already. Every other answer raises, a pause of the org, an outage
        and a limit too, so the caller says that the revoke did not happen."""
        try:
            answer = await self._post(p.LINK_REVOKE, None, credential=credential)
        except p.Revoked:
            return
        if answer.status_code != 200:
            raise p.LinkError(f"The disconnect answered HTTP {answer.status_code}.")


def _error_code(answer: httpx.Response) -> str | None:
    try:
        data = answer.json()
    except ValueError:
        return None
    return data.get("error") if isinstance(data, dict) else None


def _json(answer: httpx.Response) -> Any:
    try:
        return answer.json()
    except ValueError as exc:
        raise p.LinkError(f"{product_name()} answered with a body that is not JSON.") from exc
