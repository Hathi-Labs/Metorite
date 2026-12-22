"""The connector seam for an external CRM (WS-53 CRM-Z1, ``crm_platform.md`` §5.1).

The sync engine calls :class:`CrmSource` and never a provider client. A second
provider adds one adapter beside ``zoho/`` and one line in ``registry.py``. The
engine, the write guard and every reader stay as they are.

Two rules hold this seam:

* **A credential comes in through the constructor.** No file under
  ``crm_sources`` reads the settings, the environment or a file on disk. The
  fence is ``tests/unit/test_crm_sources_no_global_creds.py``.
* **An adapter never stores a credential.** It keeps the current one in
  memory and exposes it as :attr:`CrmSource.credential`. An adapter can
  refresh the token by itself in the middle of a read, so after each call the
  caller reads ``credential`` and stores it when it changed
  (``crm_connections``, CRM-Z2).

The shapes here carry raw provider fields. Mapping them to canonical columns
is CRM-Z3 and CRM-Z4.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Protocol

#: The entities a source reads records for. The four that exist (lead, deal,
#: contact, company) plus the activities. Users have their own operation.
CANONICAL_ENTITIES: tuple[str, ...] = (
    "lead",
    "deal",
    "contact",
    "company",
    "note",
    "call",
    "meeting",
    "task",
)

#: The most ids that one call of :meth:`CrmSource.list_by_ids` takes
#: (CRM-Q23b). Zoho's documents name 100.
IDS_PER_CALL = 100


def is_plain_id(ext_id: str) -> bool:
    """True for an id that a read by ids may send: ASCII letters and digits
    only. A provider id goes into a query string, so nothing else passes."""
    return ext_id.isascii() and ext_id.isalnum()


# ── Credentials ─────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class OAuthClientConfig:
    """The platform's OAuth client for one provider.

    CRM-Z2 reads it and passes it in. ``client_secret`` is kept out of
    ``repr`` so a log line or a traceback cannot print it.
    """

    client_id: str
    client_secret: str = field(repr=False)
    redirect_uri: str


@dataclass(frozen=True)
class SourceCredential:
    """The tokens of one connection. Both tokens are kept out of ``repr``.

    ``provider_meta`` holds what one provider needs and another does not, as
    strings. For Zoho that is the data centre: ``accounts_server``,
    ``api_domain`` and ``location``. The adapter checks each host against its
    allowlist before a request. The shape names no provider's words, so a
    second provider adds keys and no fields.

    ⚠️ ``provider_meta`` is copied into a PLAIN column by the store
    (``connections/store.py``), so it holds public facts only. A secret that
    must stay with the tokens goes in ``client_secret``.

    ``client_secret`` (WS-54 IN-8a) is the secret of a client that an MCP
    OAuth flow registered by DCR (``integrations_console.md`` §3.6.6). It is
    kept out of ``repr``, it lives in the sealed blob only, and no SQL
    parameter reads it. Empty for every other connection.
    """

    access_token: str = field(repr=False)
    refresh_token: str = field(repr=False)
    expires_at: datetime
    scopes: tuple[str, ...] = ()
    provider_meta: Mapping[str, str] = field(default_factory=dict)
    client_secret: str = field(default="", repr=False)
    #: WS-54 IN-8b: when the provider issued the access token, if known. The
    #: MCP runtime reads the life of the token from it (review of #1011,
    #: P2). ``None`` for every other connection, and for an older blob.
    issued_at: datetime | None = None
    #: INT-SEC-1 release 1 (task 4722): the full URL of the MCP server of an
    #: OAuth row, sealed beside the tokens when ``MCP_URL_SEALED_ORGS`` holds
    #: the org. A URL can hold a key, so it is kept out of ``repr``, it lives
    #: in the sealed blob only, and a refresh carries it over. Empty for
    #: every other connection, and for an older blob.
    server_url: str = field(default="", repr=False)
    #: INT-SEC-1 release 2 (task 5356): the full RFC 8707 ``resource`` of an
    #: MCP OAuth row, sealed in the blob only when ``MCP_URL_SEALED_ORGS``
    #: holds the org. ``provider_meta["resource"]`` then holds its mask. The
    #: resource is a URL and can hold a key, so it is kept out of ``repr``.
    #: Empty for every other connection, and for an older blob.
    resource_url: str = field(default="", repr=False)


# ── Records and paging ──────────────────────────────────────────────────────


@dataclass(frozen=True)
class SourceRecord:
    """One record as the provider sent it. ``fields`` is the raw row."""

    entity: str
    ext_id: str
    modified_at: datetime | None
    fields: dict[str, Any]


@dataclass(frozen=True)
class SourceCursor:
    """Where a read stands. The caller stores it as it is, and resumes with it.

    ``since`` is the incremental cursor. ``page`` and ``page_token`` say which
    page comes next. When ``page_token`` is set, the adapter sends it and no
    page number. ``seen_ids`` holds the ids the read already returned at
    exactly ``since``. A keyset read uses it to skip them when it reads that
    second again (see ``ZohoSource.list_changed``).
    """

    since: datetime | None = None
    page: int = 1
    page_token: str | None = None
    seen_ids: tuple[str, ...] = ()


@dataclass(frozen=True)
class SourcePage:
    """One page of a read. ``next_cursor`` is ``None`` when the read is done."""

    records: tuple[SourceRecord, ...]
    next_cursor: SourceCursor | None


# ── Errors ──────────────────────────────────────────────────────────────────


class SourceError(RuntimeError):
    """A provider call failed. The message never holds a token or a secret.

    ``code`` is the provider's error code when it looks like a code
    (``invalid_code``, for example) and ``""`` otherwise. The caller stores it
    as ``last_error``, so it never holds a token either.
    """

    code: str = ""


class NeedsReconnect(SourceError):
    """The refresh token is dead. An admin must connect again.

    The caller sets ``needs_reconnect`` on the connection and stops. It must
    never retry a dead token.
    """


class RateLimited(SourceError):
    """The provider still refused the call after the last backoff."""

    def __init__(self, message: str, *, tries: int) -> None:
        super().__init__(message)
        self.tries = tries


class BudgetExhausted(SourceError):
    """The next call would go past the credit budget, so it was not sent."""

    def __init__(self, message: str, *, used: int, budget: int) -> None:
        super().__init__(message)
        self.used = used
        self.budget = budget


class SourceScopeError(SourceError):
    """The credential lacks the scope this read needs (CRM-Q5).

    It is NOT a dead token. The caller must never mark the connection
    ``needs_reconnect`` for it. A module the mirror treats as optional is
    skipped and reported as unavailable, and the run goes on.
    """


class SourceModuleUnavailable(SourceError):
    """The account refuses a whole module that the token may read (CRM-Q15).

    The customer turned the module off, or the user who connected cannot see
    it. A reconnect does not change that, so it is NOT a scope error and NOT a
    dead token. The mirror skips the module, core or optional, reports it as
    unavailable, and goes on with the rest.
    """


class UntrustedHost(SourceError):
    """A URL is not on the provider's allowlist, or it is not https."""


# ── The protocol ────────────────────────────────────────────────────────────


class CrmSource(Protocol):
    """The operations of ``crm_platform.md`` §5.1 (nine, the count of CRM-Z4,
    the deal roles of CRM-Q5 and the read by ids of CRM-Q23b).

    Each numbered comment names the operation of the spec.
    """

    provider: str

    # The current credential. A refresh, explicit or automatic, replaces it,
    # and the caller stores the new one. ``None`` before a consent.
    @property
    def credential(self) -> SourceCredential | None: ...

    # 1. Start the consent flow and finish it. ``params`` is the query of the
    # provider's redirect. The caller checks the signed ``state`` first.
    def consent_url(self, *, scopes: Sequence[str], state: str) -> str: ...

    async def finish_consent(
        self,
        *,
        params: Mapping[str, str],
        scopes: Sequence[str],
    ) -> SourceCredential: ...

    # 2. Refresh the credential. Raise NeedsReconnect only for a dead refresh
    # token, RateLimited for a throttle, and SourceError for any other failure.
    async def refresh(self) -> SourceCredential: ...

    # 3. The field definitions and the pipelines of each entity.
    async def list_field_defs(self, entity: str) -> list[dict[str, Any]]: ...

    async def list_pipelines(self, entity: str) -> list[dict[str, Any]]: ...

    # 3b. The shape of the customer's account: edition, modules, layouts,
    # fields and pipelines. METADATA ONLY, never a record (CRM-Q1). The answer
    # is raw provider data. The mapping builds the source profile from it.
    async def discover(self) -> dict[str, Any]: ...

    # 4. The records changed since a cursor, one page for each call.
    async def list_changed(
        self,
        entity: str,
        cursor: SourceCursor | None = None,
    ) -> SourcePage: ...

    # 5. The records deleted since a cursor, one page for each call.
    async def list_deleted(
        self,
        entity: str,
        cursor: SourceCursor | None = None,
    ) -> SourcePage: ...

    # 6. The users, so the sync can map an owner to a member by email.
    async def list_users(self) -> list[SourceRecord]: ...

    # 7. The deep link to one record.
    def deep_link(self, entity: str, ext_id: str) -> str: ...

    # 8. The budget used, and what is left. ``None`` means the provider has
    # not reported it, so more than half of the daily credits is left.
    @property
    def credits_used(self) -> int: ...

    async def credits_remaining(self) -> int | None: ...

    # 9. Revoke the credential at the provider. True when the provider
    # confirms. The caller treats a revoke as best effort.
    async def revoke(self) -> bool: ...

    # 10. The record count of one entity, for the import progress estimate.
    # ``None`` when the provider gives no number.
    async def count_records(self, entity: str) -> int | None: ...

    # 11. The contacts on one deal, as ``(contact id, role or None)`` pairs.
    # One call for each deal (CRM-Q5).
    async def list_deal_contact_roles(self, deal_ext_id: str) -> list[tuple[str, str | None]]: ...

    # 12. The records of a list of ids, one call (CRM-Q23b). At most
    # IDS_PER_CALL ids. An id the provider does not return is absent from the
    # answer. The sync reads a dropped activity again with it, once its parent
    # is in. ``any_state`` asks for the records that the provider hides from a
    # plain list too, such as one in an approval process. A delete walk uses it
    # to ask whether a record still exists (task 4254).
    async def list_by_ids(
        self, entity: str, ext_ids: Sequence[str], *, any_state: bool = False,
    ) -> tuple[SourceRecord, ...]: ...


__all__ = [
    "CANONICAL_ENTITIES",
    "IDS_PER_CALL",
    "BudgetExhausted",
    "CrmSource",
    "NeedsReconnect",
    "OAuthClientConfig",
    "RateLimited",
    "SourceCredential",
    "SourceCursor",
    "SourceError",
    "SourceModuleUnavailable",
    "SourcePage",
    "SourceRecord",
    "SourceScopeError",
    "UntrustedHost",
    "is_plain_id",
]
