"""Abstract base class + normalized dataclasses for WhatsApp providers.

The gateway and ingestion code call these methods and consume these dataclasses
without knowing the transport details — the same contract the email vertical
draws with ``BaseEmailProvider``. Two transports implement it: the official Meta
Cloud API (:class:`~whatsapp_ingestion.providers.cloud_api.WhatsAppCloudProvider`)
and the personal-number whatsmeow bridge
(:class:`~whatsapp_ingestion.providers.bridge.BridgeProvider`).
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any


@dataclass
class WhatsAppContact:
    """A counterparty identity, as Meta reports it in the webhook ``contacts``."""
    wa_id: str
    phone_number: str = ""
    name: str = ""
    #: Meta's business-scoped user id (``contacts[].user_id``), or "". A
    #: contact that shows no phone number carries only this (WS-WB WB-1b).
    provider_user_id: str = ""


@dataclass
class WhatsAppMedia:
    """Normalized media reference. ``wa_media_id`` is Meta's download handle,
    which expires — the actual bytes are fetched lazily via the provider and
    cached under ``storage_path`` by the gateway."""
    wa_media_id: str
    mime_type: str = "application/octet-stream"
    filename: str | None = None
    size_bytes: int | None = None
    sha256: str | None = None


class MediaFetchError(Exception):
    """A media fetch that did not give bytes (WS-WB WB-1d-1, §14.3).

    ``reason`` is one short code, and the message is the same code. So the
    text of the error never holds the token, the URL or a Graph body.

    * ``bad_media_id``: the media id is not ASCII digits.
    * ``bad_media_host``: the URL is not https, or its host is not on the
      allow-list. The bearer token was not sent.
    * ``too_large``: the body went past the cap, and the stream stopped there.
    * ``redirect``: the URL answered with a redirect, and the fetch did not
      follow it.
    * ``http_error``, ``bad_reply``, ``transport_error``: a fault of Meta or
      of the network.
    * ``driver_unsupported``: this driver has no two-step media fetch.

    ``meta_code`` and ``meta_subcode`` are the numbers of a Graph refusal
    (WS-20 WA-C4a). Only ``resolve_media`` sets them, because only that step
    reads Graph. The media host never does. They are not in the text.
    """

    def __init__(self, reason: str, *, meta_code: int | None = None,
                 meta_subcode: int | None = None) -> None:
        super().__init__(reason)
        self.reason = reason
        self.meta_code = meta_code
        self.meta_subcode = meta_subcode


@dataclass(frozen=True)
class AccountRef:
    """Which stored row and which stored token a driver uses (WS-20 WA-C4a).

    ``ciphertext`` is the exact value of ``credentials_encrypted`` that the
    driver was built from. The mark of a refused token compares it, so a late
    failure of an old token changes nothing. ``repr`` does not show it, and no
    caller may log it."""
    account_id: str
    organization_id: str
    ciphertext: str = field(repr=False)


@dataclass(frozen=True)
class MediaRef:
    """What the first step of a media fetch gives (WS-WB WB-1d-1).

    ``url`` lives a short time, and it can open the bytes. So ``repr`` does
    not show it, and no caller may store it or log it."""
    url: str = field(repr=False)
    mime_type: str = "application/octet-stream"
    sha256: str | None = None
    file_size: int | None = None


@dataclass
class WhatsAppMessage:
    """A single normalized WhatsApp message, inbound or outbound."""
    wa_message_id: str
    wa_chat_id: str                     # the conversation JID (contact or group)
    direction: str = "in"               # 'in' | 'out'
    kind: str = "text"
    sender_wa_id: str = ""
    sender_name: str = ""
    body_text: str = ""                 # text body or media caption
    quoted_wa_message_id: str | None = None
    mentions: list[str] = field(default_factory=list)
    media: WhatsAppMedia | None = None
    # Group-chat only: the group subject when Meta includes it. DMs leave this None
    # and the chat name comes from the contact profile instead.
    group_subject: str | None = None
    chat_kind: str = "dm"               # 'dm' | 'group' | 'broadcast'
    sent_at: datetime | None = None
    raw: dict[str, Any] = field(default_factory=dict)
    # WS-20 WA-C3 (spec §12.4.1). A row of the coexistence history import.
    # It opens no service window and lands with both automation watermarks
    # set, so no rule and no commitment pass reads it as new.
    from_history: bool = False
    # A message that the business sent from the phone app, which Meta
    # copies to the webhook as ``smb_message_echoes``. It is live.
    is_echo: bool = False
    # 'pending' | 'sent' | 'delivered' | 'read' | 'played' | 'failed', from
    # ``history_context.status``. None for a live message.
    delivery_status: str | None = None


@dataclass
class WhatsAppStatus:
    """A delivery/read status callback for a message WE sent (sent → delivered →
    read → failed). Lets the store reflect send state without a re-fetch."""
    wa_message_id: str
    recipient_wa_id: str = ""
    status: str = ""                    # 'sent'|'delivered'|'read'|'failed'
    timestamp: datetime | None = None
    error: str | None = None


@dataclass
class WhatsAppContactChange:
    """One address-book change from ``smb_app_state_sync`` (WS-20 WA-C3).

    ``phone_number`` is digits only, so it matches ``wa_id``. A remove
    carries no names."""
    phone_number: str
    action: str                         # 'add' | 'remove'
    full_name: str = ""
    first_name: str = ""
    timestamp: datetime | None = None


@dataclass
class HistoryProgress:
    """The ``metadata`` of one ``history`` item (WS-20 WA-C3).

    ``phase`` is Meta's: 0 is day 0-1, 1 is day 1-90 and 2 is day 90-180.
    ``progress`` is 0 to 100, and 100 means the import is done."""
    phase: int
    progress: int = 0
    chunk_order: int | None = None


@dataclass
class SyncResult:
    """Result of parsing one webhook payload (or a history-import page)."""
    messages: list[WhatsAppMessage] = field(default_factory=list)
    statuses: list[WhatsAppStatus] = field(default_factory=list)
    contacts: list[WhatsAppContact] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    # The phone_number_id every event in this payload targeted — the receiver
    # resolves the owning wa_account by it. None if the payload had no metadata.
    phone_number_id: str | None = None
    # WS-20 WA-C3: the address-book changes, the history progress, and
    # whether the member turned history sharing off (Meta code 2593109).
    contact_changes: list[WhatsAppContactChange] = field(default_factory=list)
    history_progress: list[HistoryProgress] = field(default_factory=list)
    history_declined: bool = False


class BaseWhatsAppProvider(ABC):
    """Abstract WhatsApp provider interface.

    The Cloud API and the whatsmeow bridge both implement it; keeping the ABC
    means the gateway send/media paths never import a concrete provider directly.
    """

    #: What a number on this driver can do (WS-WB WB-1c, ``whatsapp_bots.md``
    #: §5). Words: ``templates``, ``interactive``, ``groups``, ``coexistence``.
    #: Empty by default. ``groups`` and ``coexistence`` are facts of one
    #: number, and no column holds them yet, so no driver names them. The org
    #: send function refuses a group chat when the set lacks ``groups``.
    capabilities: frozenset[str] = frozenset()

    #: The stored row of this driver, or None (WS-20 WA-C4a). Only the read of
    #: a stored number sets it (``core._provider_for_account`` of the gateway).
    #: A driver with a token that is not stored has None, so its failure can
    #: never mark a number.
    account_ref: AccountRef | None = None

    def __init__(self, credentials: dict[str, Any]):
        self.credentials = credentials

    @abstractmethod
    async def send_text(
        self,
        to_wa_id: str,
        body: str,
        *,
        reply_to_wa_message_id: str | None = None,
    ) -> str:
        """Send a free-form text message (valid inside the 24h service window).

        Returns the Meta message id (``wamid.*``) of the sent message.
        """
        ...

    @abstractmethod
    async def send_template(
        self,
        to_wa_id: str,
        template_name: str,
        language: str,
        *,
        components: list[dict[str, Any]] | None = None,
    ) -> str:
        """Send an approved template message (required OUTSIDE the 24h window).

        Returns the Meta message id of the sent message.
        """
        ...

    @abstractmethod
    async def download_media(self, wa_media_id: str) -> tuple[bytes, str]:
        """Fetch a media object's raw bytes. Returns ``(content, mime_type)``.

        Two hops on the Cloud API: resolve the media id to a short-lived URL,
        then GET the URL with the bearer token.
        """
        ...

    async def resolve_media(self, wa_media_id: str) -> MediaRef:
        """Step 1 of the org media fetch (WS-WB WB-1d-1): the media id to a
        short-lived URL. A driver with no such step raises
        :class:`MediaFetchError` with ``driver_unsupported``."""
        raise MediaFetchError("driver_unsupported")

    async def fetch_media_url(self, url: str, *, max_bytes: int) -> bytes:
        """Step 2 of the org media fetch: GET the URL of step 1, with a cap.
        A driver with no such step raises ``driver_unsupported``."""
        raise MediaFetchError("driver_unsupported")

    async def mark_read(self, wa_message_id: str) -> None:
        """Best-effort read receipt for an inbound message. Default no-op so the
        rest of the pipeline never depends on it."""
        return None
