"""Official Meta WhatsApp Business Cloud API provider (Graph API).

The only WhatsApp transport in the product. Sends (free-form text inside the 24h
window, approved templates outside it) and media download go through the Graph
API with a bearer token from the encrypted account credentials.

Credentials dict (decrypted from ``wa_accounts.credentials_encrypted``)::

    {"access_token": "<system-user token>", "phone_number_id": "...",
     "waba_id": "...", "graph_version": "v21.0"}
"""

from __future__ import annotations

import logging
import re
from typing import Any

import httpx

from whatsapp_ingestion.providers.base import (
    BaseWhatsAppProvider,
    MediaFetchError,
    MediaRef,
)
from whatsapp_ingestion.providers.failure import graph_error_numbers

logger = logging.getLogger(__name__)

_DEFAULT_GRAPH_VERSION = "v21.0"
_GRAPH_BASE = "https://graph.facebook.com"
_TIMEOUT = httpx.Timeout(30.0)

# Both values go into a Graph URL PATH. A `/`, `?` or `#` in either one can
# turn a node read of the number into a read of some other Graph object
# (WA-C1 review, round 3). ASCII digits only, so no Unicode digit gets in.
_GRAPH_VERSION_RE = re.compile(r"v[0-9]+\.[0-9]+")
_PHONE_NUMBER_ID_RE = re.compile(r"[0-9]+")
#: A media id goes into a Graph URL path too (WS-WB WB-1d-1), so the same rule.
_MEDIA_ID_RE = re.compile(r"[0-9]{1,64}")

#: WS-WB WB-1d-1 (``whatsapp_bots.md`` §12, §14.3, §17). The only hosts that
#: may serve the bytes of a media URL, so the only hosts that get the bearer
#: token after the Graph read. [GAP] 2026-12-02: no one read the CDN host in
#: Meta's documentation. Confirm it before the owner flips
#: ``WHATSAPP_BOTS_ORGS``. An exact match: a sub-domain does not pass.
MEDIA_HOSTS: frozenset[str] = frozenset({"lookaside.fbsbx.com"})
#: The largest body of :meth:`WhatsAppCloudProvider.download_media` when the
#: caller names no cap: 100 MB, the largest media of Meta (a document).
MEDIA_MAX_BYTES = 100 * 1024 * 1024
#: The longest URL that the media check reads.
_MAX_MEDIA_URL = 4096


def is_media_id(value: Any) -> bool:
    """True when ``value`` is a Meta media id: ASCII digits only."""
    return isinstance(value, str) and bool(_MEDIA_ID_RE.fullmatch(value))


def media_url(value: Any) -> httpx.URL | None:
    """The parsed URL when ``value`` may get the bearer token, else None.

    It must be https on port 443, with no user part, and its host must be
    in :data:`MEDIA_HOSTS`. The parse is the one of httpx, and the fetch
    sends this same object, so no second parser reads the URL another way.
    """
    if not isinstance(value, str) or not value or len(value) > _MAX_MEDIA_URL:
        return None
    # Each read of a part is inside the `try`. ``url.host`` decodes an IDNA
    # label, and a bad label (``xn--a-``) raises ``idna.IDNAError`` there, not
    # in the parse. Any error is a refusal, so the row ends ``bad_media_host``.
    try:
        url = httpx.URL(value)
        if url.scheme != "https" or url.userinfo or url.port not in (None, 443):
            return None
        if url.host not in MEDIA_HOSTS:
            return None
    except Exception:  # any parse error is a refusal
        return None
    return url


def is_media_url(value: Any) -> bool:
    """True when ``value`` passes :func:`media_url`."""
    return media_url(value) is not None


# ── The request log lines of httpx and httpcore (WS-WB WB-1d-1) ─────────────
#
# httpx logs each request at INFO with its full URL, and the gateway logs at
# INFO. httpcore logs at DEBUG, and the header line of an answer can hold a
# ``Location``. So the signed media URL and the media id in a Graph path
# could get to the journal. This filter removes both from the message and
# from each argument of a record. It never drops a record. It is the pattern
# of the filters in ``calendar_sync/http.py`` and ``kb_sources/http.py``.

#: A URL on a media host. All of it after the host goes.
_MEDIA_URL_LOG = re.compile(
    r"(https?://(?:"
    + "|".join(re.escape(h) for h in sorted(MEDIA_HOSTS))
    + r"))(?::[0-9]+)?[^\s\"'<>)\]]*",
    re.IGNORECASE,
)
#: A Graph read of one node: ``/v21.0/<digits>`` at the end of the path. The
#: send path ``/<id>/messages`` and the profile read ``/<id>?fields=`` stay.
_GRAPH_NODE_LOG = re.compile(
    r"(graph\.facebook\.com/v[0-9]+\.[0-9]+/)[0-9]+(?=[\s\"'<>)\]]|$)",
    re.IGNORECASE,
)
#: The loggers that get the filter. A logger filter acts only on the records
#: of its own logger, so each child logger of httpcore gets its own filter.
_LOG_FILTER_LOGGERS = (
    "httpx", "httpcore", "httpcore.connection", "httpcore.http11",
    "httpcore.http2", "httpcore.proxy", "httpcore.socks",
)


def redact_media_urls(value: Any) -> Any:
    """*value* with each media URL and each Graph media id replaced, or
    *value* unchanged when it holds neither."""
    if isinstance(value, bool | int | float) or value is None:
        return value
    text = value if isinstance(value, str) else str(value)
    out = _GRAPH_NODE_LOG.sub(r"\1[redacted]", _MEDIA_URL_LOG.sub(r"\1/[redacted]", text))
    return value if out == text else out


class _MediaUrlFilter(logging.Filter):
    """Redact the media URL and the Graph media id of each request line."""

    #: The mark that keeps a reload of this module from adding a second filter.
    media_url_filter = True

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.args, tuple):
            record.args = tuple(redact_media_urls(a) for a in record.args)
        if isinstance(record.msg, str):
            record.msg = redact_media_urls(record.msg)
        return True


def _install_media_url_filter() -> None:
    """Add :class:`_MediaUrlFilter` to each logger of httpx and httpcore, once."""
    for name in _LOG_FILTER_LOGGERS:
        target = logging.getLogger(name)
        if not any(getattr(f, "media_url_filter", False) for f in target.filters):
            target.addFilter(_MediaUrlFilter())


_install_media_url_filter()


def _size(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str) and value.isascii() and value.isdigit():
        return int(value)
    return None


def safe_graph_version(value: Any) -> str:
    """``value`` when it is a Graph version such as ``v21.0``, else the default."""
    if isinstance(value, str) and _GRAPH_VERSION_RE.fullmatch(value):
        return value
    return _DEFAULT_GRAPH_VERSION


def is_phone_number_id(value: Any) -> bool:
    """True when ``value`` is a Meta phone number id: ASCII digits only."""
    return isinstance(value, str) and bool(_PHONE_NUMBER_ID_RE.fullmatch(value))


class WhatsAppCloudProvider(BaseWhatsAppProvider):
    """WhatsApp Business Cloud API client."""

    #: WS-WB WB-1c (§5). The Cloud API sends approved templates and
    #: interactive messages. Groups and coexistence depend on the number.
    capabilities: frozenset[str] = frozenset({"templates", "interactive"})

    def __init__(self, credentials: dict[str, Any]):
        super().__init__(credentials)
        self.access_token: str = credentials.get("access_token", "") or ""
        self.phone_number_id: str = credentials.get("phone_number_id", "") or ""
        raw_version = credentials.get("graph_version")
        self.graph_version: str = safe_graph_version(raw_version)
        if raw_version and raw_version != self.graph_version:
            logger.warning("whatsapp.cloud.graph_version_refused")
        if not self.access_token or not self.phone_number_id:
            raise ValueError(
                "WhatsApp Cloud credentials need access_token + phone_number_id"
            )
        if not is_phone_number_id(self.phone_number_id):
            raise ValueError(
                "WhatsApp Cloud phone_number_id must be the numeric id from Meta"
            )

    @property
    def _messages_url(self) -> str:
        return (
            f"{_GRAPH_BASE}/{self.graph_version}/"
            f"{self.phone_number_id}/messages"
        )

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self.access_token}",
            "Content-Type": "application/json",
        }

    async def _post_message(self, payload: dict[str, Any]) -> str:
        """POST to the messages endpoint and return the Meta message id."""
        async with httpx.AsyncClient(timeout=_TIMEOUT) as client:
            resp = await client.post(
                self._messages_url, headers=self._headers(), json=payload
            )
            resp.raise_for_status()
            data = resp.json()
        try:
            return data["messages"][0]["id"]
        except (KeyError, IndexError, TypeError) as exc:
            raise RuntimeError(
                f"unexpected send response shape: {data!r}"
            ) from exc

    async def send_text(
        self,
        to_wa_id: str,
        body: str,
        *,
        reply_to_wa_message_id: str | None = None,
        preview_url: bool = True,
    ) -> str:
        """*preview_url* False sends no link card. The org send function of
        WS-WB WB-1c passes False for a bot text to an outside person (§14.3).
        A member send keeps the default."""
        payload: dict[str, Any] = {
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            "to": to_wa_id,
            "type": "text",
            "text": {"preview_url": bool(preview_url), "body": body},
        }
        if reply_to_wa_message_id:
            payload["context"] = {"message_id": reply_to_wa_message_id}
        return await self._post_message(payload)

    async def send_template(
        self,
        to_wa_id: str,
        template_name: str,
        language: str,
        *,
        components: list[dict[str, Any]] | None = None,
    ) -> str:
        template: dict[str, Any] = {
            "name": template_name,
            "language": {"code": language},
        }
        if components:
            template["components"] = components
        payload = {
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            "to": to_wa_id,
            "type": "template",
            "template": template,
        }
        return await self._post_message(payload)

    # ── Media (WS-WB WB-1d-1, §12 and §14.3) ────────────────────────────────
    #
    # Two steps: the Graph read of the media id gives a short-lived URL, and a
    # GET of that URL gives the bytes. The rules:
    #
    # * The media id is ASCII digits, or no call goes out.
    # * The URL must pass `media_url`, or the GET does not go out, and the
    #   bearer token goes nowhere.
    # * No redirect is followed, in either step.
    # * The GET streams, and it stops at the cap.
    # * Each failure raises `MediaFetchError` with one code. No error text
    #   holds the token, the URL or a Graph body, and no httpx error is
    #   chained to it.

    #: The transport of the two media steps. None is the network. A test sets
    #: an ``httpx.MockTransport`` here, so no test reaches Meta.
    _media_transport: httpx.AsyncBaseTransport | None = None

    def _media_client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            timeout=_TIMEOUT, follow_redirects=False,
            transport=self._media_transport,
        )

    def _bearer(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.access_token}"}

    async def resolve_media(self, wa_media_id: str) -> MediaRef:
        """Step 1: one Graph read of the media id. Returns its URL, mime
        type, sha256 and size. The URL lives a short time."""
        if not is_media_id(wa_media_id):
            raise MediaFetchError("bad_media_id")
        reason: str | None = None
        code: int | None = None
        subcode: int | None = None
        meta: Any = None
        try:
            async with self._media_client() as client:
                resp = await client.get(
                    f"{_GRAPH_BASE}/{self.graph_version}/{wa_media_id}",
                    headers=self._bearer(),
                )
                if resp.status_code != 200:
                    reason = "http_error"
                    code, subcode = graph_error_numbers(resp)
                else:
                    try:
                        meta = resp.json()
                    except ValueError:
                        reason = "bad_reply"
        except httpx.HTTPError:
            reason = "transport_error"
        # Raised outside the `except`, so no httpx error rides on it.
        if reason is not None:
            raise MediaFetchError(reason, meta_code=code, meta_subcode=subcode)
        url = meta.get("url") if isinstance(meta, dict) else None
        if not isinstance(url, str) or not url:
            raise MediaFetchError("bad_reply")
        mime = meta.get("mime_type")
        sha = meta.get("sha256")
        return MediaRef(
            url=url,
            mime_type=mime if isinstance(mime, str) and mime else "application/octet-stream",
            sha256=sha if isinstance(sha, str) and sha else None,
            file_size=_size(meta.get("file_size")),
        )

    async def fetch_media_url(self, url: str, *, max_bytes: int) -> bytes:
        """Step 2: one GET of the URL of step 1, streamed, with the bearer
        token. It stops at *max_bytes* and raises ``too_large``."""
        target = media_url(url)
        if target is None:
            raise MediaFetchError("bad_media_host")
        if isinstance(max_bytes, bool) or not isinstance(max_bytes, int) or max_bytes < 1:
            raise ValueError("max_bytes must be a positive whole number")
        reason: str | None = None
        chunks: list[bytes] = []
        total = 0
        try:
            async with (
                self._media_client() as client,
                client.stream("GET", target, headers=self._bearer()) as resp,
            ):
                declared = _size(resp.headers.get("content-length"))
                if resp.is_redirect:
                    reason = "redirect"
                elif resp.status_code != 200:
                    reason = "http_error"
                elif declared is not None and declared > max_bytes:
                    reason = "too_large"
                else:
                    async for chunk in resp.aiter_bytes():
                        total += len(chunk)
                        if total > max_bytes:
                            reason = "too_large"
                            break
                        chunks.append(chunk)
        except httpx.HTTPError:
            reason = "transport_error"
        if reason is not None:
            raise MediaFetchError(reason)
        return b"".join(chunks)

    async def download_media(
        self, wa_media_id: str, *, max_bytes: int = MEDIA_MAX_BYTES,
    ) -> tuple[bytes, str]:
        """The two steps in one call, for the member path. *max_bytes* has a
        default, so each caller of the old signature keeps working."""
        ref = await self.resolve_media(wa_media_id)
        data = await self.fetch_media_url(ref.url, max_bytes=max_bytes)
        return data, ref.mime_type

    async def get_phone_number_profile(self) -> dict[str, Any]:
        """Verify the token + fetch the number's public profile (a Graph GET on
        the phone_number_id). Backs the connect flow's 'test connection': a 200
        proves the token can act for this number and returns its display name /
        number / quality rating. Raises ``httpx.HTTPStatusError`` on a Meta error
        (bad token, wrong id) so the caller can surface Meta's own message.
        """
        url = f"{_GRAPH_BASE}/{self.graph_version}/{self.phone_number_id}"
        params = {
            "fields": (
                "display_phone_number,verified_name,quality_rating,"
                "code_verification_status,platform_type"
            )
        }
        async with httpx.AsyncClient(timeout=_TIMEOUT) as client:
            resp = await client.get(
                url,
                headers={"Authorization": f"Bearer {self.access_token}"},
                params=params,
            )
            resp.raise_for_status()
            return resp.json()

    async def send_interactive(
        self, to_wa_id: str, interactive: dict[str, Any], *,
        reply_to_wa_message_id: str | None = None,
    ) -> str:
        """Reply buttons, a list or a link button (``type`` inside the object).

        The caller builds and checks the object (WS-47 WAC-10a,
        ``acb_skills.whatsapp_ui``). This method only posts it.
        """
        payload: dict[str, Any] = {
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            "to": to_wa_id,
            "type": "interactive",
            "interactive": interactive,
        }
        if reply_to_wa_message_id:
            payload["context"] = {"message_id": reply_to_wa_message_id}
        return await self._post_message(payload)

    async def send_reaction(
        self, to_wa_id: str, wa_message_id: str, emoji: str,
    ) -> str:
        """React with *emoji* to the message *wa_message_id* (WS-47 WAC-10e).

        A second reaction to the same message replaces the first one.
        """
        payload = {
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            "to": to_wa_id,
            "type": "reaction",
            "reaction": {"message_id": wa_message_id, "emoji": emoji},
        }
        return await self._post_message(payload)

    async def upload_media(
        self, data: bytes, mime_type: str, filename: str,
    ) -> str:
        """Upload a file to this number's media store. Returns the media id."""
        url = f"{_GRAPH_BASE}/{self.graph_version}/{self.phone_number_id}/media"
        async with httpx.AsyncClient(timeout=_TIMEOUT) as client:
            resp = await client.post(
                url,
                headers={"Authorization": f"Bearer {self.access_token}"},
                data={"messaging_product": "whatsapp", "type": mime_type},
                files={"file": (filename, data, mime_type)},
            )
            resp.raise_for_status()
            body = resp.json()
        media_id = body.get("id") if isinstance(body, dict) else None
        if not media_id:
            raise RuntimeError("unexpected media upload response shape")
        return str(media_id)

    async def send_image(
        self, to_wa_id: str, media_id: str, *, caption: str | None = None,
        reply_to_wa_message_id: str | None = None,
    ) -> str:
        image: dict[str, Any] = {"id": media_id}
        if caption:
            image["caption"] = caption
        payload: dict[str, Any] = {
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            "to": to_wa_id,
            "type": "image",
            "image": image,
        }
        if reply_to_wa_message_id:
            payload["context"] = {"message_id": reply_to_wa_message_id}
        return await self._post_message(payload)

    async def send_document(
        self, to_wa_id: str, media_id: str, *, filename: str,
        caption: str | None = None, reply_to_wa_message_id: str | None = None,
    ) -> str:
        """A file the member can open and forward: a PDF (WS-47 WAC-12).

        Meta shows *filename* on the file, and *caption* under it.
        """
        document: dict[str, Any] = {"id": media_id, "filename": filename}
        if caption:
            document["caption"] = caption
        payload: dict[str, Any] = {
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            "to": to_wa_id,
            "type": "document",
            "document": document,
        }
        if reply_to_wa_message_id:
            payload["context"] = {"message_id": reply_to_wa_message_id}
        return await self._post_message(payload)

    async def show_typing(self, wa_message_id: str) -> bool:
        """Mark the member's message read and show "typing…" to them.

        Meta hides the indicator after 25 seconds, or when the reply arrives.
        Best effort: it returns False on any error and never raises.
        """
        payload = {
            "messaging_product": "whatsapp",
            "status": "read",
            "message_id": wa_message_id,
            "typing_indicator": {"type": "text"},
        }
        try:
            async with httpx.AsyncClient(timeout=_TIMEOUT) as client:
                resp = await client.post(
                    self._messages_url, headers=self._headers(), json=payload
                )
                resp.raise_for_status()
        except Exception as exc:
            logger.warning("whatsapp.typing_failed error_class=%s",
                           type(exc).__name__)
            return False
        return True

    async def mark_read(self, wa_message_id: str) -> None:
        payload = {
            "messaging_product": "whatsapp",
            "status": "read",
            "message_id": wa_message_id,
        }
        try:
            async with httpx.AsyncClient(timeout=_TIMEOUT) as client:
                resp = await client.post(
                    self._messages_url, headers=self._headers(), json=payload
                )
                resp.raise_for_status()
        except Exception as exc:
            logger.warning(
                "whatsapp.mark_read_failed id=%s error=%s",
                wa_message_id, str(exc)[:120],
            )
