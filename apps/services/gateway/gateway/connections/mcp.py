"""MCP servers as connections of one organization (WS-54 IN-4).

Spec: ``project-docs/specs/integrations_console.md`` §3.3, §3.4, §7.2 (IN-4)
and §7.3. The shape follows :mod:`gateway.connections.github`.

* **One row per server.** Each server is an org connection in the registry,
  through :mod:`gateway.connections.store`. The provider is ``mcp:<name>``
  and the owning app is ``integrations``. The unique index of migration 245
  includes the provider, so one org can hold many servers. :data:`NAME_RE`
  allows no colon, so ``mcp:<name>`` parses back to one name.
* **The header map is a credential.** It sits in the encrypted blob only (the
  second sealed shape of the store). The url, label, description, transport
  and agent scope are not secret, so they sit in ``provider_meta``.
  ``enabled`` is the status: ``connected`` or ``disconnected``. No stdio
  server runs (D85), so no ``env_vars`` and no command are stored.
* **One reader.** Each function opens ``tenant_session(org)`` for the
  organization that the caller names. The caller takes the org from the run
  binding or from its own tenant, never from request input (R5).
* **The old table (R6 expand).** Before IN-4 the rows sat in ``mcp_servers``,
  with the headers as plain JSONB. :func:`migrate_legacy` moves each old row
  of the org into the registry on a read, once, and leaves the old row. A
  delete removes the old row too, so a removed server cannot come back. A
  follow-up drops the table (HANDOFF H-301).
* **Always confirm (H-300).** ``provider_meta.always_confirm`` is the admin's
  switch: with it ``true``, every tool of the server needs the member's card,
  whatever its hints say (``orchestrator._maf_mcp.McpPermissionGate``). A new
  server gets ``false`` (:func:`save`, MCP-NC1, owner directive 2026-11-16):
  with the switch off, a member's run calls each tool with no card. A row
  that a save stored ``true`` keeps ``true`` until an admin turns it off, and
  a re-register that names no switch keeps it too. A row with no key reads
  as ``false``, and the move of an old row writes ``false``. Any value but a
  real ``false`` reads as ``true``, so a damaged value fails closed.
  :func:`set_always_confirm` changes it on one row.
* **The read-only key (MCP-C2, item 32).** ``provider_meta.read_only_key`` is
  the admin's statement that the key of the server can only read: with it,
  no tool of the server needs the card. After MCP-NC1 it changes only a run
  that is not a verified member's own run in Metorite, such as a WhatsApp
  run, which then runs each tool. :func:`_read_only_key` is the ONE
  parse, into ``StoredServer.read_only_key``. It is true only for a real
  ``true`` on a row that is not an OAuth row and does not read as always
  confirm. A new server gets ``false``, and so does a row with no key.
  :func:`_check_switches` is the one rule of a write: the two switches are
  never both on AFTER the change, and an OAuth row refuses the key.
  :func:`set_switches` changes either switch or both on one row.
* **OAuth rows (IN-8a).** A row with ``provider_meta.auth = "oauth"`` holds
  tokens, not headers. A register keeps them (:func:`save`). A delete
  revokes the refresh token after the commit (:func:`remove`).
* **The refresh at run time (IN-8b, §3.6.7).** Before the connect, the run
  reader refreshes a token that ends within :data:`TOKEN_MARGIN_S`, through
  ``shared_token.fresh_credential``. That helper holds the row lock
  (``FOR UPDATE``) across the refresh, so two workers send ONE refresh and
  both get the new token. An ``invalid_grant`` sets ``needs_reconnect``. A
  401 on the connect sets it only when this run refreshed the token
  (:func:`mark_unauthorized`). :data:`REFRESH_BUDGET_S` caps the wait,
  and :data:`REFRESH_SLOTS` caps the steps of one process.
* **No secret out.** No function here logs a header or puts one in an error.
  :class:`StoredServer` keeps the headers out of its ``repr``.
* **A local connector row (WS-LNK, LNK-1a, §3.8.3, §3.8.7 rule a).** A row
  with ``provider_meta.transport = "link"`` is a program on the customer's
  machine. It has no URL and no header blob. Only :func:`save_link` writes
  one. :func:`save` refuses the transport ``link``, and a URL register over a
  ``link`` row raises :class:`LinkRowConflict`. :func:`save_link` over a URL
  row raises :class:`LinkNameTaken`. Both writers take the name lock
  (:data:`_NAME_LOCK_SQL`) before the row lock, so a name that holds no row
  yet still gets one kind of row. Fence: ``test_connector_link_shape.py``.
* **A local connector at run time (WS-LNK LNK-3b, §3.8.3, §3.8.6, D9).**
  :func:`servers_for_org` keeps a ``link`` row only when it is ``connected``,
  its org is on ``LINK_CONNECTOR_ORGS``, and its program polled in the last
  60 s (the health key of ``acb_auth.connector_link``). On a change of state
  it writes the row through the store (:func:`_write_link_state`). The first
  poll moves a waiting row to ``connected``, and a revoke moves it back.
  :func:`remove` deletes the link keys after the commit (D12). Fences:
  ``test_connector_link_transport.py``, ``test_connector_link_transport_r8.py``.
* **The last Test (INT-WALK-2, task 5187).** :func:`record_test` writes the
  result of the console Test into ``provider_meta.last_test``: ``ok``, a code
  of ``mcp_probe.CODES`` or ``token_expired``, and the UTC time. It holds no
  header, no token and no message. A :func:`save` of a header row replaces
  ``provider_meta``, so a new URL or new headers drop the key. A new consent
  drops it too, and writes a new :data:`CONSENT_KEY`
  (``routes/integrations_mcp_oauth.py``). A Test that began before that
  consent then writes nothing. The console reads it
  through ``StoredServer.last_test``. Fence: ``test_mcp_last_test.py``.
* **The sealed URL (INT-SEC-1 release 1, task 4722).** A URL can hold a key,
  such as a Zoho generated URL. For an org on ``MCP_URL_SEALED_ORGS``
  (:func:`mcp_url_sealed_allowed`), each writer of the URL also seals the
  full URL in the blob of the row, in either shape. Release 1 still writes
  ``provider_meta.url`` too, so the two stay equal. The writers are
  :func:`save` (both kinds of row), :func:`migrate_legacy`, the OAuth consent
  (``routes/integrations_mcp_oauth.py``) and the token writers, which carry
  the URL over (``mcp_oauth.refresh``, :func:`mark_unauthorized`). With the
  flag off, a save writes the blob of before, so a sealed URL never goes
  stale. Each reader, flag or not, prefers the sealed URL
  (:func:`_stored_url`): :func:`_read` for the run and the Test,
  :func:`save`, :func:`record_test`, :func:`mark_needs_signin` and the
  consent check. A person still sees only the mask. Fence:
  ``test_mcp_url_sealed_r8.py``.
* **The mask-only meta (INT-SEC-1 release 2, task 5356).** For an org on
  BOTH ``MCP_URL_SEALED_ORGS`` and ``MCP_URL_MASK_ONLY_ORGS``
  (:func:`mcp_url_mask_only`), each writer of the URL keeps only
  ``mask_server_url(url)`` in ``provider_meta.url``, with
  :data:`URL_SEALED_KEY` true and a random :data:`URL_REF_KEY`. The full URL
  of that row is in the blob only. With either flag off, a write is the write
  of release 1. :func:`_stored_url` never gives the mask to a sender: a mask-only row
  with no sealed URL gives ``""``, so the run leaves it out and the Test says
  ``no_url``. A metadata read (:func:`enabled_meta`) keeps the mask, because
  it never sends. ``StoredServer.url_ref`` is the non-secret stand-in for the
  URL in the Studio identity (``mcp_tools._identity``). :func:`_read` reads
  each row and its blob once, in one statement (``store.load_blobs_by_prefix``).
  :func:`backfill_sealed_urls` seals the URL of each row of one org. Then
  :func:`strip_meta_urls` makes each row whose blob seals the URL mask-only,
  and clears the URL of its old ``mcp_servers`` row. A mask-only move
  (:func:`migrate_legacy`) clears that URL too. Fences:
  ``test_mcp_url_mask_only.py`` and ``test_mcp_url_mask_only_r8.py``.
"""

from __future__ import annotations

import asyncio
import hmac
import json
import re
import time
import uuid
import weakref
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from typing import Any, Literal, Protocol

from acb_common import get_logger, get_settings
from acb_common.url_mask import holds_mask, mask_server_url
from sqlalchemy import text

from gateway.connections import shared_token, store
from gateway.crm_sources.base import NeedsReconnect, SourceCredential, SourceError
from gateway.db import tenant_session

_log = get_logger("connections.mcp")

PREFIX = "mcp:"
OWNING_APP = "integrations"

#: The one name rule, shared with ``POST /integrations/mcp``.
NAME_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,48}[a-z0-9]$")

#: The ``connected_by`` of a row that the move of an old row wrote.
MIGRATED_BY = "migrated-from-mcp-servers"

#: The transports that may reach the registry. D85 refuses stdio.
_HTTP_TRANSPORTS = frozenset({"http-sse", "http"})

#: The transport of a local connector row (§3.8.3). Not in
#: :data:`_HTTP_TRANSPORTS`, so :func:`save` and the register route refuse it.
LINK_TRANSPORT = "link"

#: The keys of ``provider_meta.connector`` of a ``link`` row (§3.8.3). Each is
#: a display fact. :func:`save_link` refuses any other key.
LINK_CONNECTOR_KEYS = frozenset({
    "kind", "machine", "version", "domain", "notice_version", "notice_accepted_at",
})

#: The switches of a NEW ``link`` row (§3.8.3). A re-pair keeps the stored ones.
_LINK_NEW: dict[str, Any] = {"always_confirm": False, "read_only_key": True}
#: The keys that a ``link`` row never holds. :func:`save_link` drops them.
_LINK_DROPPED = frozenset({"url", "auth"})

#: INT-WALK-2: the key of ``provider_meta`` that holds the last console Test.
LAST_TEST_KEY = "last_test"
#: WS-STU I1d. ``provider_meta`` key that :func:`save` writes on a header row
#: whose header map is empty. ``store._MCP_PROVEN_SQL`` reads it.
KEYLESS_KEY = "keyless"
#: INT-WALK-2: the key of ``provider_meta`` that names the OAuth consent of an
#: OAuth row. Each new consent writes a new random value. It is not a secret
#: and it opens nothing. :func:`record_test` compares it, so the result of a
#: Test with an old token never lands on a row with a new consent.
CONSENT_KEY = "consent_id"
#: INT-SEC-1 release 2: the meta of a mask-only row says so with a real
#: ``true`` here. The one key lives in the store, beside the blob rule.
URL_SEALED_KEY = store.URL_SEALED_KEY
#: INT-SEC-1 release 2: a random, non-secret id of the URL of a mask-only row.
#: A writer keeps it while the URL stays, and writes a new one when the URL
#: changes. It is no hash of the URL, so it says nothing about the key in it.
URL_REF_KEY = "url_ref"

#: The lock of one server name of one org, for the length of the transaction
#: (LNK-1a). :func:`store.lock_row` cannot lock a row that does not exist yet,
#: so without this lock a URL register and a pairing approval of a new name
#: could each see no row, and the second upsert would replace the first row.
_NAME_LOCK_SQL = "SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"

# ``mcp_servers`` is exempt from RLS, so the ``organization_id`` predicate is
# the boundary of each statement on it.
#
# ⚠️ ``FOR UPDATE`` is load-bearing (review of #905). The move holds the lock
# of each old row until its transaction commits. :func:`remove` deletes the
# old row FIRST, so a delete that runs during a move waits for the move, and
# then its registry delete sees the moved row. Without the lock, a move could
# write a server back that an admin deleted a moment before.
_LEGACY_SQL = (
    "SELECT name, label, description, transport, url, headers, agent_scope, "
    "enabled FROM mcp_servers WHERE organization_id = CAST(:org AS uuid) "
    "ORDER BY created_at, name FOR UPDATE"
)

#: Once the registry holds the server, the old row keeps no secret at rest.
#: The row stays for one release (R6), with an empty header and env map.
_LEGACY_CLEAR_SQL = (
    "UPDATE mcp_servers SET headers = '{}'::jsonb, env_vars = '{}'::jsonb, "
    "updated_at = now() WHERE organization_id = CAST(:org AS uuid) "
    "AND name = :name AND (headers <> '{}'::jsonb OR env_vars <> '{}'::jsonb)"
)

#: INT-SEC-1 release 2: for an org on both URL flags, the old row of a server
#: that the registry holds keeps no URL either. ``''`` and not NULL: the check
#: of ``mcp_servers`` needs a URL on an ``http-sse`` row. The one reader of
#: the column is :data:`_LEGACY_SQL`, and :func:`migrate_legacy` never moves a
#: row with no URL, or a row that the registry holds.
_LEGACY_CLEAR_URL_SQL = (
    "UPDATE mcp_servers SET url = '', updated_at = now() "
    "WHERE organization_id = CAST(:org AS uuid) AND name = :name "
    "AND url IS NOT NULL AND url <> ''"
)

#: The strip counts the old rows that still hold a URL, before it clears them.
_LEGACY_URL_COUNT_SQL = (
    "SELECT count(*) FROM mcp_servers WHERE organization_id = CAST(:org AS uuid) "
    "AND name = ANY(CAST(:names AS text[])) AND url IS NOT NULL AND url <> ''"
)

#: Task 5434: before its first UPDATE, the strip locks the old rows that it
#: can clear, in the order of :data:`_LEGACY_SQL` (``created_at, name``). The
#: move locks every old row of the org in that order. Both take their locks
#: in one order, so neither holds a row that the other took first.
_LEGACY_LOCK_SQL = (
    "SELECT name FROM mcp_servers WHERE organization_id = CAST(:org AS uuid) "
    "AND name = ANY(CAST(:names AS text[])) ORDER BY created_at, name FOR UPDATE"
)

_LEGACY_DELETE_SQL = (
    "DELETE FROM mcp_servers WHERE organization_id = CAST(:org AS uuid) "
    "AND name = :name"
)


class OAuthUrlChange(ValueError):
    """A register tried to change the URL of an OAuth server. Disconnect it
    first, because its token is for the old URL (review of #931, P2 1)."""


class LinkRowConflict(ValueError):
    """A URL register named a server whose row is a local connector (§3.8.7
    rule a). A ``link`` row never takes a URL, so the row stays as it was. The
    register route answers 409."""


class MaskedUrlRefused(ValueError):
    """A register sent a URL that holds the display mask, and it is not the
    mask of the stored URL (task 5154, G6). The form held an old mask, or a
    person changed one. The mask is never stored as a URL, so the row stays
    as it was. The register route answers 409."""


class McpNameTaken(ValueError):
    """An add with ``create_only`` named a server that the org has (task
    5186). The row stays as it was. The register route answers 409, and the
    console then asks the member before a replace."""


class LinkNameTaken(Exception):
    """A pairing approval named a server whose row is a URL server (§3.8.7
    rule a). The URL row stays as it was. The approval route answers 409."""


#: :class:`McpSwitchRefused` reasons (MCP-C2, item 32).
SWITCHES_BOTH_ON = "both_on"
SWITCHES_OAUTH = "oauth"


class McpSwitchRefused(ValueError):
    """A write would leave the row with a switch state that item 32 forbids.

    ``reason`` is :data:`SWITCHES_BOTH_ON` when "always confirm" and the
    read-only key would both be on, and :data:`SWITCHES_OAUTH` when the
    read-only key would go on an OAuth row (D98). The row stays as it was."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True)
class StoredServer:
    """One MCP server of one org. ``headers`` is empty unless asked for."""

    name: str
    label: str
    description: str
    transport: str
    url: str
    agent_scope: tuple[str, ...]
    enabled: bool
    header_names: tuple[str, ...]
    headers: dict[str, str] = field(default_factory=dict, repr=False, compare=False)
    created_at: datetime | None = None
    updated_at: datetime | None = None
    #: H-300. False is the reading of a row with no key.
    always_confirm: bool = False
    #: MCP-C2, item 32: the ONE parse of the admin's read-only key
    #: (:func:`_read_only_key`). The gate, the index and the read model read
    #: this field, and nothing parses the key again.
    read_only_key: bool = False
    #: IN-8a: the row holds OAuth tokens, not a header map. The admin in
    #: ``connected_by`` is who the connection acts as (D98).
    oauth: bool = False
    connected_by: str | None = None
    #: IN-8b: the registry status (``connected``, ``needs_reconnect`` or
    #: ``disconnected``) and its safe error code, for the console.
    status: str = store.STATUS_CONNECTED
    last_error: str | None = None
    #: IN-8b: THIS read refreshed the token of this OAuth row. A 401 on the
    #: connect then sets ``needs_reconnect`` (§3.6.7). Never set by a list.
    refreshed: bool = False
    #: LNK-4: the display facts of a ``link`` row (``provider_meta.connector``,
    #: keys of :data:`LINK_CONNECTOR_KEYS` only). Empty for a URL row. It holds
    #: no credential and no hash: ``save_link`` refuses any other key.
    connector: dict[str, str] = field(default_factory=dict, compare=False)
    #: LNK-3b (§3.8.3): the id of the registry row and its org. The link
    #: transport of a ``link`` row sends with them (``outbound_guard.client_for``).
    #: They come from the row, never from a request input (R5).
    connection_id: str = field(default="", compare=False)
    organization_id: str = field(default="", compare=False)
    #: LCJ-3: the time of the last poll that the row stored, or ``None``.
    last_sync_at: datetime | None = field(default=None, compare=False)
    #: INT-WALK-2: the last console Test, as :func:`_last_test` reads it.
    #: ``None`` when no Test ran since the last save.
    last_test: dict[str, Any] | None = field(default=None, compare=False)
    #: INT-WALK-2: ``provider_meta.consent_id`` of an OAuth row, or empty.
    consent: str = field(default="", compare=False)
    #: WS-STU I9b-2: the consent of the row, not a secret. The console shows
    #: it, so an admin can approve this account for an app.
    consent_id: str = field(default="", compare=False)
    #: INT-SEC-1 release 2 (F1): what stands for the URL in the Studio
    #: identity (``mcp_tools._identity``). :func:`_server` sets it from the
    #: META, so the metadata read and the run read of one row agree. It is
    #: :data:`URL_REF_KEY` when the row has one, else ``provider_meta.url``
    #: (a row of before). ``None`` only on a server that no read made.
    url_ref: str | None = field(default=None, repr=False, compare=False)


def provider_for(name: str) -> str:
    return f"{PREFIX}{name}"


def _org(org: str) -> str:
    """The org as a UUID string. A malformed org is a ``ValueError``."""
    return str(uuid.UUID(str(org)))


def _json(raw: Any) -> Any:
    """A JSONB value. The asyncpg driver gives a string, psycopg a dict."""
    if isinstance(raw, str | bytes):
        try:
            return json.loads(raw)
        except ValueError:
            return None
    return raw


def _str_map(raw: Any) -> dict[str, str]:
    value = _json(raw)
    return {str(k): str(v) for k, v in value.items()} if isinstance(value, dict) else {}


def _scope(raw: Any) -> tuple[str, ...]:
    """The agent scope. A missing value is ``*``, the old column default.

    ⚠️ An EMPTY list stays empty, and it gives the server to no agent, as
    ``_tool_injection._in_scope`` decided before IN-4. Widening it to ``*``
    would hand the server and its headers to every agent of the org.
    """
    value = _json(raw)
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, list):
        return ("*",)
    return tuple(str(a) for a in value)


def _meta(
    name: str, label: str, description: str, transport: str, url: str,
    agent_scope: Sequence[str], *, always_confirm: bool, read_only_key: bool,
) -> dict[str, Any]:
    """The non-secret fields. No header name or value goes here."""
    return {
        "name": name,
        "label": label or name,
        "description": description or "",
        "transport": transport,
        "url": url,
        "agent_scope": list(agent_scope),  # [] stays [], no agent
        "always_confirm": bool(always_confirm),
        "read_only_key": bool(read_only_key),
    }


def _always_confirm(meta: dict[str, Any]) -> bool:
    """The H-300 switch of one row. No key reads as false (the H-299
    behaviour). A real ``false`` reads as false. Any other value reads as
    true, so a damaged value asks for the card."""
    if "always_confirm" not in meta:
        return False
    return meta["always_confirm"] is not False


def _read_only_key(meta: dict[str, Any], *, oauth: bool) -> bool:
    """The ONE parse of the MCP-C2 switch of one row (item 32).

    True only when the key is a real ``true``, the row is not an OAuth row
    (an OAuth row acts as the admin who connected it, with that admin's own
    scopes, D98), and "always confirm" reads false. So a row with no key, a
    value that is not a real ``true``, and a row with both switches on all
    read as false: a damaged row asks for the card."""
    return meta.get("read_only_key") is True and not oauth and not _always_confirm(meta)


def mcp_url_sealed_allowed(organization_id: object) -> bool:
    """``MCP_URL_SEALED_ORGS`` holds the org, or ``*`` (INT-SEC-1 release 1).

    The ONE reader of the flag. Default off. On, each writer of a server URL
    of the org also seals the full URL in the blob of the row. The org comes
    from the session or the run binding, never from the request (R5). It
    reads the value on each call, so a SIGHUP reload applies a change."""
    return _org_listed(organization_id, "mcp_url_sealed_orgs")


def mcp_url_mask_only_listed(organization_id: object) -> bool:
    """``MCP_URL_MASK_ONLY_ORGS`` holds the org, or ``*`` (INT-SEC-1 release 2).

    The ONE reader of the flag. Default off. It reads this flag only: the
    writers ask :func:`mcp_url_mask_only`, which also needs
    ``MCP_URL_SEALED_ORGS``. The org comes from the session or the run
    binding, never from the request (R5). It reads the value on each call, so
    a SIGHUP reload applies a change."""
    return _org_listed(organization_id, "mcp_url_mask_only_orgs")


def mcp_url_mask_only(organization_id: object) -> bool:
    """True when the writers of the org keep only the mask in the meta: BOTH
    URL flags list the org. The mask flag alone does nothing, because only a
    sealed blob can hold the full URL that the meta then lacks."""
    return mcp_url_mask_only_listed(organization_id) and mcp_url_sealed_allowed(organization_id)


def _org_listed(organization_id: object, field_name: str) -> bool:
    org = str(organization_id or "").strip().lower()
    if not org:
        return False
    raw = str(getattr(get_settings(), field_name, "") or "")
    listed = {part.strip().lower() for part in raw.split(",") if part.strip()}
    return "*" in listed or org in listed


def _meta_masked(meta: Mapping[str, Any]) -> bool:
    """True when ``provider_meta.url`` is not a URL to send to: the row says
    that the meta holds only the mask, or the URL holds the mask."""
    return meta.get(URL_SEALED_KEY) is True or holds_mask(str(meta.get("url") or ""))


def _stored_url(conn: store.Connection | None, sealed: str) -> str:
    """The URL of a row that a run sends to (INT-SEC-1). The URL sealed in the
    blob wins. A row with none, such as a row of before, gives
    ``provider_meta.url``. ``None`` gives *sealed*, which can be ``""``.

    Release 2: a meta that holds only the mask (:func:`_meta_masked`) is never
    a URL to send to. With no sealed URL, such a row gives ``""``. So the run
    leaves it out, the Test says ``no_url``, the OAuth start says
    ``no_server``, and a save of the mask is refused (fail closed)."""
    if conn is None:
        return sealed
    return _url_from(conn.provider_meta or {}, sealed)


def _url_from(meta: Mapping[str, Any], sealed: str) -> str:
    """:func:`_stored_url` on a meta: *sealed*, else the meta URL unless it
    holds only the mask (:func:`_meta_masked`), else ``""``."""
    if sealed:
        return sealed
    if _meta_masked(meta):
        return ""
    return str(meta.get("url") or "")


def _mask_only_meta(
    meta: Mapping[str, Any], url: str, *, old: Mapping[str, Any] | None, stored_url: str,
) -> dict[str, Any]:
    """*meta* as a mask-only writer stores it (INT-SEC-1 release 2).

    ``url`` becomes ``mask_server_url(url)``, :data:`URL_SEALED_KEY` is true,
    and :data:`URL_REF_KEY` names the URL. The ref of *old* stays while the
    URL is the stored URL, so the mask round trip keeps the Studio identity.
    A new URL, or a row with no ref, gets a new random ref. The caller must
    seal *url* in the blob in the same write."""
    ref = str((old or {}).get(URL_REF_KEY) or "")
    if not ref or stored_url != url:
        ref = uuid.uuid4().hex
    return {**meta, "url": mask_server_url(url), URL_SEALED_KEY: True, URL_REF_KEY: ref}


def _unmasked_url(name: str, url: str, existing: store.Connection | None,
                  sealed: str = "") -> str:
    """The URL that a save of *name* stores (task 5154).

    The list shows the mask of a stored URL (``acb_common.url_mask``). A form
    that sends that mask back keeps the stored URL, so a save never writes
    the mask over the key. A URL that holds the mask in a masked place, and
    that is not the mask of the stored URL, raises :class:`MaskedUrlRefused`
    (G6). That is an old mask after the stored URL changed, a changed mask, or
    a mask with no stored row. Any other URL replaces the stored one.

    INT-SEC-1: the stored URL is the sealed URL of the row, *sealed*, when
    the blob holds one, else ``provider_meta.url`` (:func:`_stored_url`)."""
    stored = _stored_url(existing, sealed)
    if stored and url == mask_server_url(stored):
        return stored
    if holds_mask(url):
        raise MaskedUrlRefused(name)
    return url


def _check_switches(*, always_confirm: bool, read_only_key: bool, oauth: bool) -> None:
    """The one rule of a write of the two switches (MCP-C2, item 32).

    The arguments are the row as it would be AFTER the write. The read-only
    key on an OAuth row raises :data:`SWITCHES_OAUTH`. Both switches on
    raise :data:`SWITCHES_BOTH_ON`."""
    if read_only_key and oauth:
        raise McpSwitchRefused(SWITCHES_OAUTH)
    if read_only_key and always_confirm:
        raise McpSwitchRefused(SWITCHES_BOTH_ON)


def _server(
    conn: store.Connection, headers: dict[str, str], *, with_headers: bool,
    sealed_url: str | None = None, url_meta: Mapping[str, Any] | None = None,
) -> StoredServer:
    """One row as a :class:`StoredServer`. INT-SEC-1: *sealed_url* is the URL
    that the blob of the row seals, and it wins over ``provider_meta.url``
    (:func:`_stored_url`). A read that opened the blob passes a string, ``""``
    for none, and then ``url`` is the URL to send to.

    A metadata read passes ``None``: it opens no blob and never sends. Its
    ``url`` is ``provider_meta.url`` as the row holds it, which is the mask on
    a mask-only row (release 2). The lookahead needs a non-empty URL to keep
    the row, and the run read gives the full URL later.

    ``url_ref`` (F1) comes from the meta on both kinds of read, so the
    metadata read and the run read of one row give one Studio identity.

    *url_meta* (F2) is the meta that the statement of *sealed_url* read. The
    run read passes it, so the URL, its fallback and ``url_ref`` come from
    one row version. ``None`` takes ``conn.provider_meta``."""
    meta = conn.provider_meta or {}
    name = conn.provider[len(PREFIX):]
    oauth = _is_oauth(conn)
    for_url = meta if url_meta is None else url_meta
    meta_url = str(for_url.get("url") or "")
    return StoredServer(
        name=name,
        label=str(meta.get("label") or name),
        description=str(meta.get("description") or ""),
        # LNK-3b: the one reading of a ``link`` row, whatever its case and
        # spaces, so every filter and ``client_for`` agree on it.
        transport=LINK_TRANSPORT if _is_link(conn) else str(meta.get("transport") or "http-sse"),
        url=meta_url if sealed_url is None else _url_from(for_url, sealed_url),
        agent_scope=_scope(meta.get("agent_scope")),
        enabled=conn.status == store.STATUS_CONNECTED,
        header_names=tuple(sorted(headers)),
        headers=dict(headers) if with_headers else {},
        created_at=conn.created_at,
        updated_at=conn.updated_at,
        always_confirm=_always_confirm(meta),
        read_only_key=_read_only_key(meta, oauth=oauth),
        oauth=oauth,
        connected_by=conn.connected_by,
        status=conn.status,
        last_error=conn.last_error,
        connector=_connector_facts(meta),
        connection_id=str(conn.id or ""),
        organization_id=str(conn.organization_id or ""),
        last_sync_at=getattr(conn, "last_sync_at", None),
        last_test=_last_test(meta),
        consent=str(meta.get(CONSENT_KEY) or ""),
        consent_id=str(getattr(conn, "consent_id", None) or ""),
        url_ref=str(for_url.get(URL_REF_KEY) or "") or meta_url,
    )


def _test_codes() -> frozenset[str]:
    """The codes that a stored Test may hold. ``mcp_probe`` imports this
    module through ``mcp_tools``, so the import waits for the call."""
    from gateway.connections import mcp_probe

    return mcp_probe.CODES | {TEST_BEARER_EXPIRED}


def _last_test(meta: dict[str, Any]) -> dict[str, Any] | None:
    """The last Test of one row, or ``None``. The ONE parse of the key.

    Only a real boolean ``ok`` and a string ``at`` count. A code that is not
    a known code reads as ``None``, so a damaged value shows no text."""
    raw = meta.get(LAST_TEST_KEY)
    if not isinstance(raw, dict) or not isinstance(raw.get("ok"), bool):
        return None
    at = raw.get("at")
    if not isinstance(at, str) or not at:
        return None
    code = raw.get("code")
    ok = raw["ok"]
    return {"ok": ok, "code": None if ok or code not in _test_codes() else code, "at": at}


def _connector_facts(meta: dict[str, Any]) -> dict[str, str]:
    """The display facts of ``provider_meta.connector``, allow-listed."""
    raw = meta.get("connector")
    if not isinstance(raw, dict):
        return {}
    return {str(k): str(v) for k, v in raw.items() if k in LINK_CONNECTOR_KEYS}


def _is_oauth(conn: store.Connection) -> bool:
    """True when the row holds OAuth tokens (WS-54 IN-8a)."""
    return (conn.provider_meta or {}).get("auth") == store.AUTH_OAUTH


def _kind_of(facts: Any) -> str:
    """The ``kind`` of a ``connector`` fact map, trimmed and in lower case,
    or an empty text. The one reader of the kind (BC-OP-4a, §3.8.15.1)."""
    if not isinstance(facts, Mapping):
        return ""
    return str(facts.get("kind") or "").strip().lower()


def _link_kind(conn: store.Connection) -> str:
    """The ``provider_meta.connector.kind`` of a ``link`` row, trimmed and in
    lower case, or an empty text (BC-OP-4a, §3.8.15.1)."""
    return _kind_of((conn.provider_meta or {}).get("connector"))


def _kind_gated_off(org: str, facts: Any) -> bool:
    """True when the kind in the ``connector`` facts is gated off for *org*:
    the kind ``business-central`` of an org off ``BC_CONNECTOR_ORGS``. The one
    copy of the gate: the run read, the meta read and the console list call it
    (§3.8.15.7)."""
    from acb_auth import connector_pairing

    return not connector_pairing.connector_kind_allowed(_kind_of(facts), org)


def _kind_dark(org: str, conn: store.Connection) -> bool:
    """True when the kind of the ``link`` row is gated off for *org*. The run
    read and the meta read then drop the row (§3.8.15.7)."""
    return _kind_gated_off(org, (conn.provider_meta or {}).get("connector"))


def _is_link(conn: store.Connection) -> bool:
    """True when the row is a local connector (``transport = link``, §3.8.3).
    The case and the spaces of the stored value do not matter."""
    raw = (conn.provider_meta or {}).get("transport")
    return str(raw or "").strip().lower() == LINK_TRANSPORT


async def _lock_name(db: Any, org: str, name: str) -> None:
    """Take the name lock of *name* in *org* until the transaction ends."""
    await db.execute(text(_NAME_LOCK_SQL), {"key": f"mcp-name:{org}:{name}"})


# ── The move of an old row (R6 expand) ──────────────────────────────────────


async def _legacy_rows(db: Any, org: str) -> list[Any]:
    """The old rows of *org*. A missing table gives none (after the contract).

    The SAVEPOINT keeps the transaction usable when the read fails.
    """
    try:
        async with db.begin_nested():
            return list((await db.execute(text(_LEGACY_SQL), {"org": org})).fetchall())
    except Exception as exc:  # the class only: a DB message can echo a value
        _log.warning("mcp.legacy_read_failed", error=type(exc).__name__)
        return []


async def migrate_legacy(db: Any, org: str) -> int:
    """Move each old ``mcp_servers`` row of *org* that the registry lacks.

    Returns the number of rows moved. The old row stays, for one release,
    but its headers and env vars are emptied in the same transaction, so no
    plain secret stays at rest once the registry holds the server. A row that
    the registry already holds, under any status, is never moved again, so a
    second read moves nothing and a newer registration wins. The insert does
    nothing on a conflict, and the old rows are locked (``FOR UPDATE``), so two
    reads at one time move a row once, and a delete at the same time wins. A
    stdio row, or a row with no url, does not move (D85).
    """
    legacy = await _legacy_rows(db, org)
    if not legacy:
        return 0
    present = {c.provider for c in await store.list_by_prefix(db, org, PREFIX, OWNING_APP)}
    # INT-SEC-1: a moved row of a listed org seals its URL too. Release 2:
    # with both flags, its meta keeps only the mask.
    seal = mcp_url_sealed_allowed(org)
    mask_only = seal and mcp_url_mask_only_listed(org)
    moved = 0
    for row in legacy:
        name = str(row.name)
        if provider_for(name) in present:
            await _clear_legacy(db, org, name, url=mask_only)
            continue
        if row.transport not in _HTTP_TRANSPORTS or not row.url or not NAME_RE.match(name):
            _log.info("mcp.legacy_not_moved", name=name, transport=row.transport)
            continue
        # H-300: a moved server keeps its behaviour, so the switch is off.
        # MCP-C2: no old row holds a read-only key, so it is off too.
        meta = _meta(
            name, str(row.label or name), str(row.description or ""),
            str(row.transport), str(row.url), _scope(row.agent_scope),
            always_confirm=False, read_only_key=False,
        )
        if mask_only:
            meta = _mask_only_meta(meta, str(row.url), old=None, stored_url="")
        saved = await store.save_headers(
            db, org, provider_for(name), OWNING_APP, _str_map(row.headers),
            provider_meta=meta,
            connected_by=MIGRATED_BY, enabled=bool(row.enabled), only_if_absent=True,
            # I10a-2a: the insert makes a new row, so a disabled move is no break.
            break_hook=False,
            sealed_url=str(row.url) if seal else "",
        )
        if saved is not None:
            moved += 1
            _log.info("mcp.legacy_moved", name=name)
        await _clear_legacy(db, org, name, url=mask_only)
    return moved


async def _clear_legacy(db: Any, org: str, name: str, *, url: bool = False) -> int:
    """Empty the plain headers and env vars of an old row the registry holds.

    INT-SEC-1 release 2: with *url* (the org is on both URL flags), its URL
    goes too. Returns the number of old rows whose URL it cleared."""
    try:
        async with db.begin_nested():
            await db.execute(text(_LEGACY_CLEAR_SQL), {"org": org, "name": name})
            if url:
                done = await db.execute(text(_LEGACY_CLEAR_URL_SQL),
                                        {"org": org, "name": name})
                return int(done.rowcount or 0)
    except Exception as exc:  # the class only: a DB message can echo a value
        _log.warning("mcp.legacy_clear_failed", error=type(exc).__name__)
    return 0


# ── Reads ───────────────────────────────────────────────────────────────────


#: IN-8a: a run sends no token that ends within this many seconds.
_OAUTH_SKEW_S = 60
#: IN-8b (§3.6.7): before the connect, a run refreshes a token that ends
#: within this many seconds. 15 minutes covers a run, so the token never
#: changes inside one, and MAF never connects the session again. A token
#: that lives a shorter time gets half its life (:func:`_margin`).
TOKEN_MARGIN_S = 900
#: IN-8b: the most seconds for ONE token fetch of a refresh. The guard caps a
#: fetch at 10 s, and this cap is shorter. A fetch past it is not final: the
#: run keeps the stored token while it lives, and the next run tries again.
REFRESH_FETCH_S = 8.0
#: IN-8b: the most seconds that a run WAITS for the refresh step of one
#: server. Past it, the run goes on without the new token. The step itself
#: goes on in its own task and commits, so a cap or a Stop never cancels a
#: write that follows a good fetch (a cancel there would lose a rotated
#: refresh token, review of #1011). Only a process restart can still do so.
REFRESH_BUDGET_S = 20.0
#: IN-8b: the most refresh steps that ONE process runs at one time. Each step
#: holds a pool connection across its fetch, so the cap keeps a slow provider
#: from taking the pool of every org (review of #1011, P1). A step that waits
#: past :data:`REFRESH_BUDGET_S` for a slot sends nothing.
REFRESH_SLOTS = 2
#: IN-8b: the most of those slots that ONE org holds at one time. So an org
#: whose auth servers stall never keeps another org waiting (review 2 of
#: #1011, P1). An org takes its own slot first, then a slot of the process.
REFRESH_SLOTS_PER_ORG = 1
#: IN-8b: after a refresh fails for a reason that is not final, the process
#: does not try that server of that org again for this many seconds. A run
#: in the gap uses the stored token while it lives (review 2 of #1011, P1).
REFRESH_BACKOFF_S = 60.0
#: IN-8b: the ``last_error`` of a row whose refreshed token got a 401.
UNAUTHORIZED = "unauthorized"
#: The ``last_error`` of a row with no sign-in whose server answered a connect
#: with an OAuth challenge (task 3866). The console offers Connect for it.
NEEDS_SIGNIN = "needs_signin"

#: One semaphore for each event loop: an ``asyncio.Semaphore`` binds to the
#: loop that first waits on it.
_SLOTS: weakref.WeakKeyDictionary[Any, asyncio.Semaphore] = weakref.WeakKeyDictionary()
#: The slot of each org, for each event loop.
_ORG_SLOTS: weakref.WeakKeyDictionary[Any, dict[str, asyncio.Semaphore]] = (
    weakref.WeakKeyDictionary())
#: The refresh steps that run on, after their run stopped waiting. A task
#: with no reference can be collected before it ends.
_INFLIGHT: set[asyncio.Task[Any]] = set()
#: (org, provider) -> the monotonic second when this process may try that
#: refresh again (:data:`REFRESH_BACKOFF_S`). Process-local, on purpose.
_BACKOFF: dict[tuple[str, str], float] = {}


def _utcnow() -> datetime:
    """The clock of the run-time refresh. A test moves it."""
    return datetime.now(UTC)


def _monotonic() -> float:
    """The clock of :data:`_BACKOFF`. A test moves it."""
    return time.monotonic()


def _margin(credential: SourceCredential) -> float:
    """Seconds before its end that a token is due (review 2 of #1011, P2).

    :data:`TOKEN_MARGIN_S`, or half the life of the token when that is
    shorter, and never less than :data:`_OAUTH_SKEW_S`. A token that lives
    300 s is then due at 150 s, not at once, so a second worker that reads
    the new token under the lock does not refresh it again. A blob with no
    issue time (stored before this rule) keeps :data:`TOKEN_MARGIN_S`. A
    token with no refresh token gets the skew only."""
    if not credential.refresh_token:
        return _OAUTH_SKEW_S
    if credential.issued_at is None:
        return TOKEN_MARGIN_S
    life = (credential.expires_at - credential.issued_at).total_seconds()
    return max(_OAUTH_SKEW_S, min(TOKEN_MARGIN_S, life / 2))


def _needs_refresh(credential: SourceCredential, now: datetime) -> bool:
    """True when the run must refresh *credential* first (§3.6.7).

    Inside :func:`_margin`. The unlocked check of :func:`_oauth_plan` and the
    check under the lock of ``fresh_credential`` both call it. With no
    refresh token, only a token that has ended goes on to the refresh, which
    stops it with ``no_refresh_token``."""
    return credential.expires_at <= now + timedelta(seconds=_margin(credential))


def _source_error(code: str) -> SourceError:
    """The :class:`OAuthFailed` code as the error that ``fresh_credential``
    reads. A code that only a new consent repairs is :class:`NeedsReconnect`,
    so the helper sets ``needs_reconnect``. The provider codes, such as
    ``invalid_grant``, are in ``shared_token._STOP_CODES``."""
    from gateway.connections import mcp_oauth

    # INT-SEC-1 release 2: a row whose resource is a mask with no sealed copy
    # can only be repaired by a new consent too.
    final = code in (mcp_oauth.NO_REFRESH_TOKEN, mcp_oauth.NO_TOKEN_ENDPOINT,
                     mcp_oauth.NO_RESOURCE)
    err: SourceError = (NeedsReconnect if final else SourceError)(
        f"the MCP token refresh failed ({code})")
    err.code = code
    return err


def _bearer(credential: SourceCredential) -> dict[str, str]:
    return {"Authorization": f"Bearer {credential.access_token}"}


def _slots() -> asyncio.Semaphore:
    loop = asyncio.get_running_loop()
    sem = _SLOTS.get(loop)
    if sem is None:
        sem = _SLOTS[loop] = asyncio.Semaphore(REFRESH_SLOTS)
    return sem


def _org_slots(org: str) -> asyncio.Semaphore:
    by_org = _ORG_SLOTS.setdefault(asyncio.get_running_loop(), {})
    sem = by_org.get(org)
    if sem is None:
        sem = by_org[org] = asyncio.Semaphore(REFRESH_SLOTS_PER_ORG)
    return sem


def _backed_off(org: str, provider: str) -> bool:
    until = _BACKOFF.get((org, provider))
    if until is None:
        return False
    if _monotonic() >= until:
        _BACKOFF.pop((org, provider), None)
        return False
    return True


def _settle(task: asyncio.Task[Any]) -> None:
    """Forget a finished step, and read its outcome so asyncio never logs an
    exception that nobody retrieved (the message could hold nothing secret,
    but a log line per step is noise)."""
    _INFLIGHT.discard(task)
    if not task.cancelled():
        task.exception()


async def _refresh_step(
    org: str, conn: store.Connection, seen: dict[str, Any],
) -> SourceCredential | None:
    """ONE refresh step, in its own task: a slot, then ``fresh_credential``.

    The wait for a slot is capped, and nothing has happened before it, so a
    cap there is safe. Once the step holds a slot it runs to its end: the
    lock wait is bounded by the other holder's capped fetch, and the fetch by
    :data:`REFRESH_FETCH_S`."""
    from gateway.connections import mcp_oauth

    async def _refresh(credential: SourceCredential) -> SourceCredential:
        seen["stored"] = credential
        try:
            async with asyncio.timeout(REFRESH_FETCH_S):
                fresh = await mcp_oauth.refresh(credential, now=_utcnow())
        except TimeoutError:
            raise _source_error("timeout") from None
        except mcp_oauth.OAuthFailed as exc:
            raise _source_error(exc.code) from None
        seen["refreshed"] = True
        return fresh

    org_slots, slots = _org_slots(org), _slots()
    try:
        async with asyncio.timeout(REFRESH_BUDGET_S):
            # The org's own slot first, so an org that waits holds no slot
            # of the process (review 2 of #1011, P1).
            await org_slots.acquire()
            try:
                await slots.acquire()
            except BaseException:
                org_slots.release()
                raise
    except TimeoutError:
        raise _source_error("busy") from None
    try:
        fresh = await shared_token.fresh_credential(
            org, provider=conn.provider, owning_app=OWNING_APP,
            refresh=_refresh, needs_refresh=_needs_refresh, now=_utcnow,
            # A server deleted and registered again with headers in the
            # wait is no longer this row (review 2 of #1011).
            accept=_is_oauth,
        )
    except NeedsReconnect:
        raise
    except SourceError:
        # Not final, and the provider's fault: wait before the next try.
        _BACKOFF[(org, conn.provider)] = _monotonic() + REFRESH_BACKOFF_S
        raise
    finally:
        slots.release()
        org_slots.release()
    _BACKOFF.pop((org, conn.provider), None)
    return fresh


async def _oauth_header(
    org: str, conn: store.Connection, stored: SourceCredential | None,
) -> tuple[dict[str, str], bool] | None:
    """The header of one OAuth row that is due for a refresh, and whether
    this call refreshed its token. ``None`` leaves the server out of the run.

    ⚠️ The refresh runs BEFORE the connect, under the row lock of
    ``fresh_credential`` (O7), in a task that the run waits on for
    :data:`REFRESH_BUDGET_S` at most. A refresh that fails for a reason that
    is not final, or that runs past the cap, keeps *stored* (the token that
    the unlocked read found) when it still lives past :data:`_OAUTH_SKEW_S`.
    The token goes to the MCP client as an argument only, never to a log line.
    """
    name = conn.provider[len(PREFIX):]
    seen: dict[str, Any] = {"refreshed": False, "stored": stored}
    task = asyncio.create_task(_refresh_step(org, conn, seen))
    _INFLIGHT.add(task)
    task.add_done_callback(_settle)
    credential: SourceCredential | None
    try:
        async with asyncio.timeout(REFRESH_BUDGET_S):
            credential = await asyncio.shield(task)
    except NeedsReconnect:
        _log.warning("mcp.oauth_needs_reconnect", name=name)
        return None
    except (SourceError, TimeoutError) as exc:
        # Not final: a throttle, a 5xx, a fault on the way, or the cap. The
        # row keeps its token, and the next run tries again.
        why = (getattr(exc, "code", "") or "") if isinstance(exc, SourceError) else "timeout"
        _log.warning("mcp.oauth_refresh_failed", name=name, code=store.safe_error_code(why))
        credential = seen["stored"]
        seen["refreshed"] = False
    except Exception as exc:  # the class only: a DB message can echo a value
        _log.warning("mcp.oauth_refresh_failed", name=name, error=type(exc).__name__)
        return None
    if credential is None or not credential.access_token:
        _log.warning("mcp.oauth_unreadable", name=name)
        return None
    if credential.expires_at <= _utcnow() + timedelta(seconds=_OAUTH_SKEW_S):
        _log.info("mcp.oauth_expired", name=name)
        return None
    if seen["refreshed"]:
        _log.info("mcp.oauth_refreshed", name=name)
    return _bearer(credential), bool(seen["refreshed"])


#: The type of the ``oauth_wanted`` filter of :func:`servers_for_org`.
OAuthWanted = Callable[["StoredServer"], bool]


async def _oauth_plan(
    db: Any, org: str, conns: Sequence[store.Connection], wanted: OAuthWanted | None,
) -> tuple[dict[str, tuple[dict[str, str], bool]],
           list[tuple[store.Connection, SourceCredential | None]]]:
    """Split the OAuth rows of a run, inside the read session (IN-8b).

    Returns the header of each row whose token is good past the margin, and
    the rows that are due for a refresh. The check is an UNLOCKED read, so a
    run that refreshes nothing takes no second session and no row lock
    (review of #1011, P1).

    ⚠️ With ``MCP_OAUTH_ENABLED`` off, none: the run leaves the row out, logs
    ``mcp.oauth_disabled`` and sends no refresh (§3.6.7, O12). A row that
    *wanted* refuses (another agent's scope, a grant the run lacks, a Copilot
    agent) is left out and never refreshed (review of #1011, P2 1).
    """
    rows = [c for c in conns if _is_oauth(c) and c.status == store.STATUS_CONNECTED]
    if not rows:
        return {}, []
    # Only here, after an OAuth row is found: a broken import of the OAuth
    # module must never drop the header servers of a run (review of #931).
    from gateway.connections import mcp_oauth

    if not mcp_oauth.oauth_enabled():
        for conn in rows:
            _log.info("mcp.oauth_disabled", name=conn.provider[len(PREFIX):])
        return {}, []
    ready: dict[str, tuple[dict[str, str], bool]] = {}
    due: list[tuple[store.Connection, SourceCredential | None]] = []
    now = _utcnow()
    edge = now + timedelta(seconds=_OAUTH_SKEW_S)
    for conn in rows:
        name = conn.provider[len(PREFIX):]
        if wanted is not None and not wanted(_server(conn, {}, with_headers=False)):
            _log.info("mcp.oauth_not_wanted", name=name)
            continue
        credential = await store.load_credential(db, org, conn.provider, OWNING_APP)
        live = credential is not None and bool(credential.access_token)
        if live and not _needs_refresh(credential, now):
            ready[conn.provider] = (_bearer(credential), False)
        elif _backed_off(org, conn.provider):
            # A refresh of this server failed a moment ago: no new try yet.
            _log.info("mcp.oauth_refresh_backoff", name=name)
            if live and credential.expires_at > edge:
                ready[conn.provider] = (_bearer(credential), False)
        else:
            due.append((conn, credential))
    return ready, due


async def _oauth_refresh_due(
    org: str, due: Sequence[tuple[store.Connection, SourceCredential | None]],
) -> dict[str, tuple[dict[str, str], bool]]:
    """The header of each due row, after its refresh. The rows wait at one
    time, so one slow provider costs a run :data:`REFRESH_BUDGET_S` at most,
    and :data:`REFRESH_SLOTS` bounds the pool connections they hold."""
    if not due:
        return {}
    found = await asyncio.gather(*(_oauth_header(org, conn, cred) for conn, cred in due))
    return {conn.provider: got for (conn, _), got in zip(due, found, strict=True)
            if got is not None}


#: The answers of :func:`mark_unauthorized`.
MARK_NEEDS_RECONNECT = "needs_reconnect"
MARK_EXPIRED = "expired"
MARK_UNCHANGED = "unchanged"


async def mark_unauthorized(
    org: str, name: str, sent: Mapping[str, str], *, refreshed: bool,
) -> str:
    """A 401 on the connect of an OAuth server (§3.6.7, O14).

    Under the row lock, and only when the row still holds the token that the
    run sent: a new consent or another refresh in the meantime keeps the row
    as it is (:data:`MARK_UNCHANGED`).

    * *refreshed* (THIS run refreshed the token), or a token with no refresh
      token: ``needs_reconnect`` with :data:`UNAUTHORIZED`
      (:data:`MARK_NEEDS_RECONNECT`). Only a new consent repairs it.
    * Else the stored token ends now (:data:`MARK_EXPIRED`). The next run
      refreshes it, and an ``invalid_grant`` then marks the row. So a token
      whose answer had no ``expires_in`` (stored for ten years) and that the
      provider ended cannot stay dead for ever (review 2 of #1011, P1).
    """
    if not NAME_RE.match(name or ""):
        return MARK_UNCHANGED
    org = _org(org)
    async with tenant_session(org) as db:
        locked = await store.lock_row(db, org, provider_for(name), OWNING_APP)
        if locked is None:
            return MARK_UNCHANGED
        conn, credential = locked
        if (not _is_oauth(conn) or conn.status != store.STATUS_CONNECTED
                or credential is None or not credential.access_token):
            return MARK_UNCHANGED
        stored = f"Bearer {credential.access_token}".encode()
        if not hmac.compare_digest(stored, str(sent.get("Authorization", "")).encode()):
            return MARK_UNCHANGED
        if refreshed or not credential.refresh_token:
            await store.mark_needs_reconnect(db, org, conn.id, UNAUTHORIZED)
            outcome = MARK_NEEDS_RECONNECT
        else:
            await store.update_tokens(db, org, conn.id,
                                      replace(credential, expires_at=_utcnow()))
            outcome = MARK_EXPIRED
    if outcome == MARK_NEEDS_RECONNECT:
        _log.warning("mcp.oauth_needs_reconnect", name=name, code=UNAUTHORIZED)
    else:
        _log.info("mcp.oauth_token_ended", name=name)
    return outcome


async def mark_needs_signin(org: str, name: str, url: str) -> str:
    """A 401 or 403 with an OAuth challenge on the connect of a row with no
    sign-in (task 3866, §3.6.7).

    The row was added by URL, so it holds no OAuth tokens and shows
    ``connected``. Under the row lock, a row that is not OAuth, is still
    ``connected``, still holds *url* (the URL that the run connected, the
    sealed URL when the blob holds one, INT-SEC-1) and
    holds no header gets ``needs_reconnect`` with :data:`NEEDS_SIGNIN`,
    through the same store helper as :func:`mark_unauthorized`. Any other row
    stays (:data:`MARK_UNCHANGED`). With ``MCP_OAUTH_ENABLED`` off the console
    has no Connect, so nothing is marked. *org* is the run binding.
    """
    from gateway.connections import mcp_oauth

    if not NAME_RE.match(name or "") or not url or not mcp_oauth.oauth_enabled():
        return MARK_UNCHANGED
    org = _org(org)
    provider = provider_for(name)
    async with tenant_session(org) as db:
        locked = await store.lock_row(db, org, provider, OWNING_APP)
        if locked is None:
            return MARK_UNCHANGED
        conn, _credential = locked
        if _is_oauth(conn) or conn.status != store.STATUS_CONNECTED:
            return MARK_UNCHANGED
        # INT-SEC-1: the run connected to the sealed URL when the row holds one.
        sealed_url = await store.load_sealed_url(db, org, provider, OWNING_APP)
        if _stored_url(conn, sealed_url) != url:
            return MARK_UNCHANGED
        # A header row is a key connection. A blob that does not open counts
        # as a header row too (``None``).
        sealed = (await store.load_headers_by_prefix(db, org, PREFIX, OWNING_APP)).get(provider, {})
        if sealed is None or sealed:
            return MARK_UNCHANGED
        await store.mark_needs_reconnect(db, org, conn.id, NEEDS_SIGNIN)
    _log.warning("mcp.needs_signin", name=name, code=NEEDS_SIGNIN)
    return MARK_NEEDS_RECONNECT


#: The answers of :func:`oauth_test_header`.
TEST_BEARER_OK = "ok"
TEST_BEARER_EXPIRED = "token_expired"
TEST_BEARER_OFF = "disabled"
TEST_BEARER_UNREADABLE = "unreadable"


async def oauth_test_header(org: str, name: str) -> tuple[str, dict[str, str]]:
    """The header that the Test button sends for an OAuth server (#931, P2 3).

    It is the header that a run sends, by the same rule (IN-8c). A token
    that is due goes through :func:`_oauth_header`, the refresh step of a
    run: the row lock, the slots, the budget and the backoff. So a Test after
    a 401 that ended the stored token refreshes it, and a refresh that
    answers ``invalid_grant`` sets ``needs_reconnect``.

    With the flag off, :data:`TEST_BEARER_OFF` and no header. A row in
    ``needs_reconnect`` sends nothing, as a run sends nothing, and is
    :data:`TEST_BEARER_EXPIRED`. So is a token that the refresh could not
    renew and that ends within :data:`_OAUTH_SKEW_S`. A disabled row gets no
    refresh, because no run uses it: it sends the stored token while that
    token lives, as before IN-8c. The token goes to the caller only.
    """
    from gateway.connections import mcp_oauth

    if not mcp_oauth.oauth_enabled():
        return TEST_BEARER_OFF, {}
    org = _org(org)
    provider = provider_for(name)
    async with tenant_session(org) as db:
        conns = await store.list_by_prefix(db, org, PREFIX, OWNING_APP)
        conn = next((c for c in conns if c.provider == provider), None)
        if conn is None or not _is_oauth(conn):
            return TEST_BEARER_UNREADABLE, {}
        if conn.status == store.STATUS_NEEDS_RECONNECT:
            return TEST_BEARER_EXPIRED, {}
        credential = await store.load_credential(db, org, provider, OWNING_APP)
    if credential is None or not credential.access_token:
        return TEST_BEARER_UNREADABLE, {}
    now = _utcnow()
    if (conn.status == store.STATUS_CONNECTED and _needs_refresh(credential, now)
            and not _backed_off(org, provider)):
        # The read session is closed: the step opens its own, under the lock.
        got = await _oauth_header(org, conn, credential)
        if got is None:
            return TEST_BEARER_EXPIRED, {}
        return TEST_BEARER_OK, got[0]
    if credential.expires_at <= now + timedelta(seconds=_OAUTH_SKEW_S):
        return TEST_BEARER_EXPIRED, {}
    return TEST_BEARER_OK, _bearer(credential)


async def _read(
    org: str, *, enabled_only: bool, with_headers: bool,
    oauth_wanted: OAuthWanted | None = None,
) -> list[StoredServer]:
    org = _org(org)
    due: list[tuple[store.Connection, SourceCredential | None]] = []
    tokens: dict[str, tuple[dict[str, str], bool]] = {}
    async with tenant_session(org) as db:
        await migrate_legacy(db, org)
        conns = await store.list_by_prefix(db, org, PREFIX, OWNING_APP)
        # INT-SEC-1: the sealed URL of each row, flag or not. It wins over
        # ``provider_meta.url`` for the run, the Test and the OAuth start.
        # Release 2 (F2): ONE statement, and each blob opens once. It reads
        # the meta too, so the headers, the URL and ``url_ref`` of a row come
        # from one row version.
        blobs = await store.load_blobs_by_prefix(db, org, PREFIX, OWNING_APP)
        if enabled_only:
            tokens, due = await _oauth_plan(db, org, conns, oauth_wanted)
    # IN-8b: after the read commits. A due row refreshes in its own session,
    # under its own row lock, before any connect.
    tokens.update(await _oauth_refresh_due(org, due))
    if enabled_only:
        # LNK-3b (D9): the row write of a ``link`` row, and the 60 s filter.
        conns = await _link_pass(org, conns)
    out: list[StoredServer] = []
    unsealed: list[str] = []
    for conn in conns:
        if enabled_only and conn.status != store.STATUS_CONNECTED:
            continue
        parts = blobs.get(conn.provider) or store.SealedParts()
        url = parts.url
        url_meta = parts.meta if parts.meta is not None else (conn.provider_meta or {})
        if not url and not _is_link(conn) and _meta_masked(url_meta):
            # Release 2: the meta holds only the mask, and the blob holds no
            # URL. Nothing may send to the mask, so a run leaves the row out.
            # The console lists it with no URL (``_url_from`` gives "").
            unsealed.append(conn.provider[len(PREFIX):])
            if enabled_only:
                continue
        if _is_oauth(conn):
            # IN-8a. The console lists the row with no header. A run gets it
            # only with its bearer token (see ``_oauth_plan``).
            if enabled_only:
                if conn.provider not in tokens:
                    continue
                header, refreshed = tokens[conn.provider]
                out.append(replace(_server(conn, header, with_headers=with_headers,
                                           sealed_url=url, url_meta=url_meta),
                                   refreshed=refreshed))
            else:
                out.append(_server(conn, {}, with_headers=False, sealed_url=url,
                                   url_meta=url_meta))
            continue
        sealed = parts.headers
        if sealed is None:
            # The blob does not open. An agent must not get the server with
            # its auth header missing. The console still lists it.
            _log.warning("mcp.headers_unreadable", name=conn.provider[len(PREFIX):])
            if enabled_only:
                continue
            sealed = {}
        out.append(_server(conn, sealed, with_headers=with_headers, sealed_url=url,
                           url_meta=url_meta))
    if unsealed:
        # One line a read, with the names and no URL (repair round, P3).
        _log.warning("mcp.url_unsealed", count=len(unsealed), names=sorted(unsealed))
    return out


# ── A local connector at run time (WS-LNK LNK-3b, §3.8.3, §3.8.6, D9) ────────

#: The ``last_error`` codes of a ``link`` row (§3.8.6). The status check of
#: migration 245 stays as it is: these are codes, not statuses.
LINK_SOURCE_DOWN = "link_source_down"
LINK_NO_POLL = "link_no_poll"
LINK_REVOKED = "link_revoked"


def _link_code(health: Any, now: float) -> str | None:
    """The ``last_error`` of a ``connected`` link row for *health*: ``None``
    for a fresh poll with Tally up, :data:`LINK_SOURCE_DOWN` for a fresh poll
    with Tally down, and :data:`LINK_NO_POLL` for no poll in 60 s."""
    if health is None or not health.fresh(now):
        return LINK_NO_POLL
    return None if health.tally == "up" else LINK_SOURCE_DOWN


def _link_recheck(conn: store.Connection, health: Any, now: float) -> bool:
    """True for a ``connected`` row that holds :data:`LINK_NO_POLL` already,
    while its health stays stale or missing (§3.8.12 row (j), LNK-4b part c).
    No code changes for that row, so only a read of the credential can find
    a revoke or the end of the idle clock. The door refuses each poll of an
    ended credential before it writes the health, so the health never moves."""
    return (conn.status == store.STATUS_CONNECTED
            and (conn.last_error or None) == LINK_NO_POLL
            and _link_code(health, now) == LINK_NO_POLL)


class _LinkRow(Protocol):
    """What the decision of a ``link`` row reads of it: a registry row
    (:class:`store.Connection`) or a console row (:class:`StoredServer`)."""

    @property
    def status(self) -> str: ...

    @property
    def last_error(self) -> str | None: ...


def _link_write_wanted(conn: _LinkRow, health: Any, now: float) -> bool:
    """True when the state of *conn* may have changed (§3.8.6). Each case
    reads Redis only. The write then reads the credential, and it locks the
    row only when it writes.

    * ``needs_reconnect`` and a fresh poll: the first poll after an approval.
    * ``connected`` and a code that differs from the stored one: Tally went up
      or down, or the program stopped polling. A stop may be a revoke, so the
      write reads the credential.
    * ``connected`` with :data:`LINK_NO_POLL` and no fresh poll
      (:func:`_link_recheck`): the credential may have ended since. The run
      read bounds this case with :func:`_link_recheck_due`.
    """
    if conn.status == store.STATUS_NEEDS_RECONNECT:
        return health is not None and health.fresh(now)
    if conn.status == store.STATUS_CONNECTED:
        return (_link_code(health, now) != (conn.last_error or None)
                or _link_recheck(conn, health, now))
    return False


#: The marker part of :func:`_link_recheck_due`: ``cc:<org>:lnk:c:<connection>``.
_LINK_RECHECK_PART = "c"
#: A stale ``link_no_poll`` row reads its credential once in this time at most.
LINK_RECHECK_S = 60


async def _link_recheck_due(org: str, connection_id: str) -> bool:
    """True once in each :data:`LINK_RECHECK_S` for one connection of *org*
    (LNK-4b part c). One ``SET NX EX`` through the tenant wrapper under the
    ``lnk`` namespace, so two gateway processes read the credential once. The
    act takes a link slot. A Redis fault gives ``False``: no read this time,
    and the row stays as it is. The marker is set before the credential read,
    so a DB fault in that read makes the next read of the connection wait
    60 s. That is inside the bound of the spec."""
    from acb_auth import connector_link
    from acb_common import tenant_redis

    from gateway.connections.link_transport import redis_slots

    client = tenant_redis.get_tenant_redis()
    try:
        async with redis_slots():
            with tenant_redis.organization_scope(str(org)):
                marker = tenant_redis.key(connector_link.NAMESPACE, _LINK_RECHECK_PART,
                                          str(connection_id))
                return bool(await client.set(marker, "1", nx=True, ex=LINK_RECHECK_S))
    except Exception as exc:  # the class only: a message can echo a value
        _log.warning("mcp.link_recheck_unavailable", connection=str(connection_id),
                     error=type(exc).__name__)
        return False


def _poll_time(at: float) -> datetime:
    return datetime.fromtimestamp(float(at), tz=UTC)


def _link_target(row: _LinkRow, since: datetime | None, health: Any,
                 now: float) -> tuple[str, str | None] | None:
    """The ``(status, code)`` that *row* must take, or ``None`` for no write.
    *since* is the claim time of the live credential, or ``None`` for none.

    * none: the program revoked it, an admin replaced it, or the idle clock
      ended it. A ``connected`` row moves to ``needs_reconnect`` with
      :data:`LINK_REVOKED`. A waiting row stays.
    * a credential claimed AFTER the last poll: that poll came from the
      credential before it, so a waiting row stays.
    * else a waiting row with a fresh poll moves to ``connected``, and a
      ``connected`` row takes the code of :func:`_link_code`."""
    if since is None:
        if row.status != store.STATUS_CONNECTED:
            return None
        status, code = store.STATUS_NEEDS_RECONNECT, LINK_REVOKED
    elif health is None or since.timestamp() > float(health.at):
        if row.status != store.STATUS_CONNECTED:
            return None
        status, code = store.STATUS_CONNECTED, LINK_NO_POLL
    elif row.status == store.STATUS_NEEDS_RECONNECT:
        if not health.fresh(now):
            return None
        status, code = store.STATUS_CONNECTED, _link_code(health, now)
    else:
        status, code = store.STATUS_CONNECTED, _link_code(health, now)
    if status == row.status and code == (row.last_error or None):
        return None
    return status, code


async def _write_link_state(org: str, conn: store.Connection, health: Any,
                            now: float) -> store.Connection | None:
    """The row write of D9 for one ``link`` row, through the store, on a
    change of state only. The decision of the orchestrator, 2026-12-02: the
    door writes the health key, and the gateway writes the row.

    One ``tenant_session(org)``. It reads the live credential first, with no
    lock, and decides with :func:`_link_target` on the row of the read. When
    nothing changes, it returns and takes no lock (LNK-4b part c). Else it
    locks the row (``FOR NO KEY UPDATE``), so a re-pair (``save_link``) and a
    Disconnect (``remove``) wait or win. Under the lock it reads the status
    and the credential again, and decides again. The check before the lock
    decides on the row of the run's list. A writer that changed only
    ``last_error`` after that list read is corrected by the next run read,
    not by this one.

    ``last_sync_at`` takes the time of the last poll. The row that the
    statement returned, or ``None`` when nothing changed."""
    from acb_auth import connector_pairing

    async with tenant_session(org) as db:
        since = await connector_pairing.live_credential_at(db, org, conn.id)
        if _link_target(conn, since, health, now) is None:
            return None
        row = await store.lock_by_id(db, org, conn.id)
        if row is None or not _is_link(row) or row.status != conn.status:
            return None
        since = await connector_pairing.live_credential_at(db, org, conn.id)
        target = _link_target(row, since, health, now)
        if target is None:
            return None
        status, code = target
        written = await store.set_status(db, org, conn.id, status, code)
        if written is not None and health is not None:
            await store.mark_synced_at(db, org, conn.id, _poll_time(health.at))
            written = replace(written, last_sync_at=_poll_time(health.at))
    if written is not None:
        _log.info("mcp.link_state", name=conn.provider[len(PREFIX):], status=status,
                  code=code or "none")
    return written


#: The mark of :func:`_link_health` for a Redis fault. ``None`` means no key.
_HEALTH_FAULT: Any = object()


async def _link_health(org: str, conn: store.Connection) -> Any:
    """The health of one ``link`` row: one ``read_health`` under a link slot
    (``redis_slots``), and never across a DB call. A Redis fault logs the
    class name only, and gives :data:`_HEALTH_FAULT`. The caller then drops
    the row."""
    return await _read_link_health(org, conn.id, conn.provider[len(PREFIX):])


async def _read_link_health(org: str, connection_id: str, name: str) -> Any:
    """The one ``read_health`` of :func:`_link_health`, by id and name."""
    from acb_auth import connector_link

    from gateway.connections.link_transport import redis_slots

    try:
        async with redis_slots():
            return await connector_link.read_health(org, connection_id)
    except Exception as exc:  # the class only: a message can echo a value
        _log.warning("mcp.link_health_unavailable", name=name, error=type(exc).__name__)
        return _HEALTH_FAULT


@dataclass(frozen=True, slots=True)
class LinkView:
    """What the console list shows of a ``link`` row (LNK-4c, §3.8.6): the
    ``last_error`` code, the poll time and the age of the program's copy."""

    code: str | None
    polled_at: datetime | None
    copy_at: str | None


async def link_view(org: str, srv: StoredServer, now: float | None = None) -> LinkView | None:
    """The :class:`LinkView` of a ``connected`` ``link`` row, or ``None``.

    ``None`` means: the org is off ``LINK_CONNECTOR_ORGS`` (no Redis read),
    or a Redis fault. The code is the one of :func:`_link_code`, so the
    console and the run read share one mapping."""
    from acb_auth import connector_pairing

    if not connector_pairing.link_connector_allowed(org):
        return None
    health = await _read_link_health(org, srv.connection_id, srv.name)
    if health is _HEALTH_FAULT:
        return None
    when = time.time() if now is None else now
    return LinkView(
        code=_link_code(health, when),
        polled_at=_poll_time(health.at) if health is not None else None,
        copy_at=health.copy_at if health is not None else None,
    )


async def link_display_state(org: str, srv: StoredServer,
                             now: float | None = None) -> LinkView | None:
    """What the console list shows of a ``link`` row that waits for its
    first poll, or ``None`` to show the stored row (LCJ-1b, task 5826).

    The run read (:func:`_link_pass`) moves a ``needs_reconnect`` row to
    ``connected`` at its first fresh poll, but only an agent run calls it.
    This read derives that same state for the console, and it writes
    nothing: no row, no lock, no marker. It asks the two questions of the run
    read, in the same order. :func:`_link_write_wanted` says if the state may
    have changed. :func:`_link_target` says what it is, from the claim time
    of the live credential. So the console and the run read share one rule.

    The result is a :class:`LinkView` only when the target status is
    ``connected``. Its code is the code of the target: ``None`` for a fresh
    poll with Tally up, and :data:`LINK_SOURCE_DOWN` with Tally down. A
    revoked credential, an old poll (a poll from before the claim) or a stale
    health gives ``None``. ``None`` also means: the stored row is not
    ``needs_reconnect``, the org is off ``LINK_CONNECTOR_ORGS``, the kind is
    gated off for the org (:func:`_kind_gated_off`), a Redis fault, or a
    fault of the credential read. A fault never raises, because a raise
    would drop every MCP row of the list. The org comes from the session,
    never from a request input (R5).

    Cost: one health read under a link slot (one Redis ``GET``) for each
    ``needs_reconnect`` ``link`` row of an org on the flag. A fresh poll
    adds one ``SELECT`` of the live credential, through ``tenant_session``.
    A row with no fresh poll reads no database."""
    from acb_auth import connector_pairing

    if (srv.status != store.STATUS_NEEDS_RECONNECT or not srv.connection_id
            or srv.transport != LINK_TRANSPORT
            or not connector_pairing.link_connector_allowed(org)
            or _kind_gated_off(org, srv.connector)):
        return None
    health = await _read_link_health(org, srv.connection_id, srv.name)
    when = time.time() if now is None else now
    if health is _HEALTH_FAULT or not _link_write_wanted(srv, health, when):
        return None
    try:
        async with tenant_session(org) as db:
            since = await connector_pairing.live_credential_at(db, org, srv.connection_id)
    except Exception as exc:  # the class only: a message can echo a value
        # A display fault must never drop the MCP rows of the list: the
        # source would read as unavailable. The stored row stays.
        _log.warning("mcp.link_display_unavailable", name=srv.name,
                     error=type(exc).__name__)
        return None
    target = _link_target(srv, since, health, when)
    if target is None or target[0] != store.STATUS_CONNECTED:
        return None
    return LinkView(code=target[1], polled_at=_poll_time(health.at), copy_at=health.copy_at)


def _link_live(row: store.Connection, health: Any, now: float) -> bool:
    """THE 60 s rule of a ``link`` row (§3.8.6, D9): the row is ``connected``
    and its program polled in the last ``HEALTH_FRESH_S``. The run read
    (:func:`_link_pass`) and the metadata read (:func:`_link_meta_pass`) both
    use it, so the rule has one copy."""
    return row.status == store.STATUS_CONNECTED and health is not None and health.fresh(now)


async def settle_link_row(org: str, srv: StoredServer) -> store.Connection | None:
    """The row write of the run read (:func:`_write_link_state`, D9) for ONE
    ``link`` row that waits for its first poll (task 5860). The console Test
    calls it, so a fresh poll makes the row ``connected`` before any run.

    It reads the health once. It writes only when :func:`_link_write_wanted`
    says so, with the one rule of :func:`_link_target`. It returns the row as
    it stands after, or ``None`` for a Redis fault, a gated kind, a missing
    row or a fault of the read. A fault never raises. The org comes from the
    session, never from a request input (R5)."""
    if (not srv.connection_id or srv.transport != LINK_TRANSPORT
            or _kind_gated_off(org, srv.connector)):
        return None
    try:
        async with tenant_session(org) as db:
            conn = await store.get_by_id(db, org, srv.connection_id)
        if conn is None or not _is_link(conn):
            return None
        health = await _link_health(org, conn)
        if health is _HEALTH_FAULT:
            return None
        now = time.time()
        if not _link_write_wanted(conn, health, now):
            return conn
        written = await _write_link_state(org, conn, health, now)
    except Exception as exc:  # the class only: a message can echo a value
        _log.warning("mcp.link_settle_failed", name=srv.name, error=type(exc).__name__)
        return None
    return written if written is not None else conn


async def _link_pass(org: str, conns: list[store.Connection]) -> list[store.Connection]:
    """The ``link`` rows of a run read (§3.8.3, §3.8.6, D9). Every other row
    passes as it is.

    * An org off ``LINK_CONNECTOR_ORGS`` gets no ``link`` row (dark).
    * An org off ``BC_CONNECTOR_ORGS`` gets no ``business-central`` row
      (BC-OP-4a, :func:`_kind_dark`).
    * Each ``link`` row reads its health key. A change of state writes the
      row (:func:`_write_link_state`). A stale ``link_no_poll`` row reads its
      credential once in 60 s at most (:func:`_link_recheck_due`).
    * A ``link`` row stays only when it is ``connected`` and its program
      polled in the last 60 s. So a closed machine never costs a turn its
      connect budget. A Redis fault drops every ``link`` row and writes none.
    """
    links = [c for c in conns if _is_link(c)]
    if not links:
        return conns
    from acb_auth import connector_pairing

    keep = {c.id for c in conns if not _is_link(c)}
    if not connector_pairing.link_connector_allowed(org):
        return [c for c in conns if c.id in keep]
    # BC-OP-4a: a ``business-central`` row of an org off ``BC_CONNECTOR_ORGS``
    # leaves the read before its health read and its state write.
    links = [c for c in links if not _kind_dark(org, c)]
    now = time.time()
    changed: dict[str, store.Connection] = {}
    for conn in links:
        health = await _link_health(org, conn)
        if health is _HEALTH_FAULT:
            continue
        wanted = _link_write_wanted(conn, health, now)
        if wanted and _link_recheck(conn, health, now):
            wanted = await _link_recheck_due(org, conn.id)
        if wanted:
            try:
                written = await _write_link_state(org, conn, health, now)
            except Exception as exc:  # the read goes on with the stored row
                _log.warning("mcp.link_state_failed", name=conn.provider[len(PREFIX):],
                             error=type(exc).__name__)
                written = None
            if written is not None:
                changed[conn.id] = written
        row = changed.get(conn.id, conn)
        if _link_live(row, health, now):
            keep.add(conn.id)
        else:
            _log.info("mcp.link_left_out", name=conn.provider[len(PREFIX):],
                      why="no_poll" if row.status == store.STATUS_CONNECTED else row.status)
    return [changed.get(c.id, c) for c in conns if c.id in keep]


async def servers_for_org(
    org: str, *, oauth_wanted: OAuthWanted | None = None,
) -> list[StoredServer]:
    """The enabled servers of *org*, with their decrypted headers.

    The one runtime reader: the orchestrator calls it for a MAF run. The
    headers go to the MCP client as an argument, never to a log.

    *oauth_wanted* (IN-8b) says which OAuth rows the run can use. A row that
    it refuses is left out BEFORE its refresh, so a run never refreshes a
    token for a server that it never connects. ``None`` wants every row.
    """
    return await _read(org, enabled_only=True, with_headers=True,
                       oauth_wanted=oauth_wanted)


#: The two filters of the ``link`` rows in :func:`enabled_meta` (LNK-4b part b).
#: ``"fresh"``: the flag and the 60 s rule, as a run read. ``"flag"``: the
#: flag only, for a caller that makes no call through the link.
LinkFilter = Literal["fresh", "flag"]
#: The values of :data:`LinkFilter`. :func:`enabled_meta` refuses each other value.
LINK_FILTERS: frozenset[str] = frozenset({"fresh", "flag"})


async def _link_meta_pass(org: str, conns: list[store.Connection],
                          link_filter: LinkFilter) -> list[store.Connection]:
    """The ``link`` rows of a metadata read (§3.8.12 row (j), LNK-4b part b).
    Every other row passes as it is.

    * No ``link`` row: no Redis read.
    * An org off ``LINK_CONNECTOR_ORGS`` gets no ``link`` row (dark).
    * An org off ``BC_CONNECTOR_ORGS`` gets no ``business-central`` row
      (BC-OP-4a, :func:`_kind_dark`).
    * ``"flag"`` keeps each ``link`` row of an org on the flag, and reads no
      health.
    * ``"fresh"`` keeps a ``link`` row only when :func:`_link_live` passes,
      as :func:`_link_pass` does. A Redis fault drops the row.

    Unlike :func:`_link_pass`, this read writes no row, and it sets no
    recheck marker. The next run read does that work."""
    links = [c for c in conns if _is_link(c)]
    if not links:
        return conns
    from acb_auth import connector_pairing

    keep = {c.id for c in conns if not _is_link(c)}
    if not connector_pairing.link_connector_allowed(org):
        return [c for c in conns if c.id in keep]
    # BC-OP-4a: a ``business-central`` row of an org off ``BC_CONNECTOR_ORGS``
    # leaves the read, also for ``"flag"``.
    links = [c for c in links if not _kind_dark(org, c)]
    if link_filter == "flag":
        live = {c.id for c in links}
        return [c for c in conns if c.id in keep or c.id in live]
    now = time.time()
    for conn in links:
        health = await _link_health(org, conn)
        if health is not _HEALTH_FAULT and _link_live(conn, health, now):
            keep.add(conn.id)
        else:
            _log.info("mcp.link_meta_left_out", name=conn.provider[len(PREFIX):],
                      why="fault" if health is _HEALTH_FAULT else "no_poll")
    return [c for c in conns if c.id in keep]


async def enabled_meta(org: str, *, link_filter: LinkFilter = "fresh") -> list[StoredServer]:
    """The connected servers of *org*, as metadata only (WS-67 OA-7i).

    The orchestrator's lookahead asks whether a registry server may attach to
    a run. It needs the name, scope, transport and url, and nothing else. So
    this read opens no header blob and refreshes no OAuth token. It opens
    ``tenant_session(org)`` as :func:`_read` does, so row level security and an
    org predicate bind it, and it moves an old row first, as :func:`_read` does.
    ``headers`` is empty on every row.

    LNK-4b part b: *link_filter* sets the filter of the ``link`` rows
    (:func:`_link_meta_pass`). The default ``"fresh"`` is the filter of a run
    read. The health reads come after the session closes. An unknown
    *link_filter* raises ``ValueError`` before any read, so a typo never
    falls back to a filter by chance."""
    if link_filter not in LINK_FILTERS:
        raise ValueError(f"enabled_meta: unknown link_filter {link_filter!r}")
    org = _org(org)
    async with tenant_session(org) as db:
        await migrate_legacy(db, org)
        conns = await store.list_by_prefix(db, org, PREFIX, OWNING_APP)
    conns = [c for c in conns if c.status == store.STATUS_CONNECTED]
    conns = await _link_meta_pass(org, conns, link_filter)
    return [_server(conn, {}, with_headers=False) for conn in conns]


async def needs_reconnect_meta(org: str) -> list[StoredServer]:
    """The MCP servers of *org* in ``needs_reconnect``, as metadata only.

    The chat names them (CSY-5, reason ``reconnect``) and never attaches
    their tools. Like :func:`enabled_meta`: no header blob, no token, and the
    same ``tenant_session(org)``. ``headers`` is empty on every row.

    Task 5622: a ``link`` row passes the gates of :func:`_link_meta_pass` with
    the ``"flag"`` filter, so a dark kind is never named. A parked row has no
    live program, so this read asks for no health."""
    org = _org(org)
    async with tenant_session(org) as db:
        conns = await store.list_by_prefix(db, org, PREFIX, OWNING_APP)
    conns = [c for c in conns if c.status == store.STATUS_NEEDS_RECONNECT]
    conns = await _link_meta_pass(org, conns, "flag")
    return [_server(conn, {}, with_headers=False) for conn in conns]


async def link_stale_meta(org: str) -> list[tuple[StoredServer, datetime | None]]:
    """The ``connected`` ``link`` rows of *org* whose program has not polled in
    60 s, each with the time of its last poll (LCJ-3+4, task 5680). It is the
    other half of :func:`enabled_meta` with ``"fresh"``: the rows that read
    leaves out for no poll. The chat names them, and it never attaches them.

    * An org off ``LINK_CONNECTOR_ORGS``, and a ``business-central`` row of
      an org off ``BC_CONNECTOR_ORGS``, give no row, and no Redis read.
    * The time is the health key, else the stored ``last_sync_at``, else ``None``.
    * A Redis fault gives no row: the cause is unknown, so no line is true.

    It writes no row and sets no marker, as :func:`_link_meta_pass` does."""
    from acb_auth import connector_pairing

    org = _org(org)
    if not connector_pairing.link_connector_allowed(org):
        return []
    async with tenant_session(org) as db:
        conns = await store.list_by_prefix(db, org, PREFIX, OWNING_APP)
    links = [c for c in conns
             if c.status == store.STATUS_CONNECTED and _is_link(c) and not _kind_dark(org, c)]
    now = time.time()
    out: list[tuple[StoredServer, datetime | None]] = []
    for conn in links:
        health = await _link_health(org, conn)
        if health is _HEALTH_FAULT or _link_live(conn, health, now):
            continue
        at = _poll_time(health.at) if health is not None else getattr(conn, "last_sync_at", None)
        out.append((_server(conn, {}, with_headers=False), at))
    return out


#: LCJ-1f (task 5998): the kinds of a ``link`` row that read TallyPrime. A row
#: with no kind is a Tally row, as in the source line of LCJ-3+4.
TALLY_KINDS = frozenset({"", "tally"})


async def tally_link_present(org: str) -> bool | None:
    """True when *org* has a Tally ``link`` row in any state but
    ``disconnected`` (LCJ-1f, task 5998). A live row, a row with no poll and
    a row that waits for its first poll or a new code all count. The chat
    offer of Connect Tally needs False.

    * An org off ``LINK_CONNECTOR_ORGS`` gives ``None``, with no read.
    * It reads the rows under ``tenant_session(org)``, so row level security
      and an org predicate bind the read. It reads no health key, writes no
      row and opens no header blob. The org comes from the run (R5).

    A fault raises. The caller reads a fault as "no offer"."""
    from acb_auth import connector_pairing

    org = _org(org)
    if not connector_pairing.link_connector_allowed(org):
        return None
    async with tenant_session(org) as db:
        conns = await store.list_by_prefix(db, org, PREFIX, OWNING_APP)
    return any(_is_link(c) and _link_kind(c) in TALLY_KINDS
               and c.status != store.STATUS_DISCONNECTED for c in conns)


# ── A local connector that needs an admin (LCJ-5, task 5879) ────────────────
#
# One rule for two surfaces: the "Connect again" act of the Connections row
# (``routes/integrations_connections.py``) and the item of the bell
# (``routes/shell/needs.py``). Each reads :func:`link_down_states`, so the two
# never disagree. The state is ``None`` for a row that needs no admin.

#: The row needs a new code from its computer: the program lost its credential
#: (``link_revoked``), or no program took the approval in :data:`PAIR_AGAIN_S`.
LINK_NEEDS_PAIRING = "needs_pairing"
#: The row is ``connected``, and the program has not polled for more than
#: :data:`LINK_QUIET_WORKING_MIN` minutes of the company's working week.
LINK_NOT_POLLING = "not_polling"
LINK_DOWN_STATES = frozenset({LINK_NEEDS_PAIRING, LINK_NOT_POLLING})
#: The wait after an approval with no first poll. The console line "Connect
#: this computer again." uses the same wait (``PAIR_AGAIN_MS`` in
#: ``lib/connectorLink.ts``).
PAIR_AGAIN_S = 10 * 60
#: Two working hours (LCJ-5). Minutes of the org's working week
#: (``work_schedule.working_minutes_between``), not clock minutes.
LINK_QUIET_WORKING_MIN = 120


@dataclass(frozen=True, slots=True)
class LinkDown:
    """One ``link`` row that needs an admin. ``at`` is a time that stays the
    same across reads while the state stays: the last poll, or the last write
    of the row. It is never the time of the read."""

    name: str
    connector_kind: str
    state: str
    at: datetime | None


def _approved_at(srv: StoredServer) -> datetime | None:
    """The approval time of a ``link`` row: ``notice_accepted_at``, which the
    approval writes (§3.8.6). ``None`` when it does not parse."""
    raw = str(srv.connector.get("notice_accepted_at") or "").strip()
    if not raw:
        return None
    try:
        at = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return None
    return at if at.tzinfo is not None else at.replace(tzinfo=UTC)


def link_down_state(srv: StoredServer, *, polled_at: datetime | None, first_poll: bool,
                    now: datetime,
                    working_minutes: Callable[[datetime, datetime], float]) -> str | None:
    """The state of one ``link`` row for the bell and the Connections row, or
    ``None``. Pure. *polled_at* is the last poll of a ``connected`` row: the
    health key, else the stored ``last_sync_at``. *first_poll* says that
    :func:`link_display_state` found the first poll of a waiting row.

    * ``needs_reconnect`` with ``link_revoked``: :data:`LINK_NEEDS_PAIRING`.
    * ``needs_reconnect``, no first poll, and an approval older than
      :data:`PAIR_AGAIN_S`: :data:`LINK_NEEDS_PAIRING`. A younger approval
      waits for the customer, and that is no fault.
    * ``connected``, and more than :data:`LINK_QUIET_WORKING_MIN` working
      minutes since the last poll, or no poll known: :data:`LINK_NOT_POLLING`.
    * Each other row: ``None``.
    """
    if srv.transport != LINK_TRANSPORT:
        return None
    if srv.status == store.STATUS_NEEDS_RECONNECT:
        if first_poll:
            return None
        if (srv.last_error or None) == LINK_REVOKED:
            return LINK_NEEDS_PAIRING
        approved = _approved_at(srv)
        if approved is not None and (now - approved).total_seconds() > PAIR_AGAIN_S:
            return LINK_NEEDS_PAIRING
        return None
    if srv.status == store.STATUS_CONNECTED:
        if polled_at is None:
            return LINK_NOT_POLLING
        if working_minutes(polled_at, now) > LINK_QUIET_WORKING_MIN:
            return LINK_NOT_POLLING
    return None


async def _org_policy(org: str) -> dict[str, Any]:
    """The working week of *org* (``work_schedule.load_policy``), in its own
    ``tenant_session(org)``. A fault gives the default week, so a bad read
    never hides a connection that is down."""
    from gateway import work_schedule

    try:
        async with tenant_session(org) as db:
            return await work_schedule.load_policy(db)
    except Exception as exc:  # the class only: a message can echo a value
        _log.warning("mcp.link_policy_unavailable", error=type(exc).__name__)
        return work_schedule.normalise_policy(None)


async def link_down_states(
    org: str,
    entries: Sequence[tuple[StoredServer, datetime | None, bool]],
    now: datetime | None = None,
) -> dict[str, LinkDown]:
    """The :class:`LinkDown` of each row of *entries* that needs an admin, by
    server name. Each entry is ``(server, polled_at, first_poll)``, as
    :func:`link_down_state` reads them. The working week is read once, and
    only when a ``connected`` row has not polled for more than
    :data:`LINK_QUIET_WORKING_MIN` clock minutes: working minutes are never
    more than clock minutes. An org off ``LINK_CONNECTOR_ORGS`` gets none, and
    so does a kind that is gated off for the org (:func:`_kind_gated_off`).
    The org comes from the session (R5)."""
    from acb_auth import connector_pairing

    from gateway import work_schedule

    org = _org(org)
    if not connector_pairing.link_connector_allowed(org):
        return {}
    entries = [e for e in entries if not _kind_gated_off(org, e[0].connector)]
    when = now or datetime.now(UTC)
    clock = timedelta(minutes=LINK_QUIET_WORKING_MIN)
    policy: dict[str, Any] | None = None
    if any(srv.status == store.STATUS_CONNECTED and (at is None or when - at > clock)
           for srv, at, _first in entries):
        policy = await _org_policy(org)

    def working(start: datetime, end: datetime) -> float:
        if end - start <= clock:
            return (end - start).total_seconds() / 60
        return work_schedule.working_minutes_between(policy, start, end,
                                                     cap=LINK_QUIET_WORKING_MIN + 1)

    out: dict[str, LinkDown] = {}
    for srv, at, first in entries:
        state = link_down_state(srv, polled_at=at, first_poll=first, now=when,
                                working_minutes=working)
        if state is None:
            continue
        stamp = at if state == LINK_NOT_POLLING else srv.updated_at
        out[srv.name] = LinkDown(name=srv.name, connector_kind=_kind_of(srv.connector),
                                 state=state, at=stamp)
    return out


async def link_down_rows(org: str) -> list[LinkDown]:
    """The ``link`` rows of *org* that need an admin, for the bell (LCJ-5).

    * An org off ``LINK_CONNECTOR_ORGS`` gets none, with no read.
    * A ``business-central`` row of an org off ``BC_CONNECTOR_ORGS`` gets none.
    * A ``connected`` row reads its health key once. A Redis fault leaves the
      row out: its state is unknown, so no item is true.
    * A ``needs_reconnect`` row asks :func:`link_display_state` whether its
      first poll came.

    It writes no row and sets no marker. The org comes from the session (R5)."""
    from acb_auth import connector_pairing

    org = _org(org)
    if not connector_pairing.link_connector_allowed(org):
        return []
    async with tenant_session(org) as db:
        conns = await store.list_by_prefix(db, org, PREFIX, OWNING_APP)
    entries: list[tuple[StoredServer, datetime | None, bool]] = []
    for conn in conns:
        if not _is_link(conn) or _kind_dark(org, conn):
            continue
        srv = _server(conn, {}, with_headers=False)
        if conn.status == store.STATUS_CONNECTED:
            health = await _link_health(org, conn)
            if health is _HEALTH_FAULT:
                continue
            at = _poll_time(health.at) if health is not None else srv.last_sync_at
            entries.append((srv, at, False))
        elif conn.status == store.STATUS_NEEDS_RECONNECT:
            shown = await link_display_state(org, srv)
            entries.append((srv, None, shown is not None))
    found = await link_down_states(org, entries)
    return [found[srv.name] for srv, _at, _first in entries if srv.name in found]


async def list_servers(org: str) -> list[StoredServer]:
    """Every server of *org*, enabled and disabled. Header NAMES only."""
    return await _read(org, enabled_only=False, with_headers=False)


async def get_one(org: str, name: str) -> StoredServer | None:
    """One server of *org*, with its decrypted headers, or ``None``."""
    if not NAME_RE.match(name or ""):
        return None
    for server in await _read(org, enabled_only=False, with_headers=True):
        if server.name == name:
            return server
    return None


# ── Writes ──────────────────────────────────────────────────────────────────


async def save(
    org: str,
    *,
    name: str,
    url: str,
    headers: dict[str, str] | None,
    connected_by: str,
    label: str = "",
    description: str = "",
    transport: str = "http-sse",
    agent_scope: Sequence[str] = ("*",),
    enabled: bool = True,
    always_confirm: bool | None = None,
    read_only_key: bool = False,
    create_only: bool = False,
) -> StoredServer:
    """Add a server of *org*, or replace the one of that name.

    The caller checks the name, the transport and the URL first. The headers
    go into the blob only. *always_confirm* is the H-300 switch. ``None``
    keeps the switch of a row that exists, as :func:`_always_confirm` reads
    it, and gives a new server ``False`` (MCP-NC1, task 3603). So a
    re-register that names no switch never turns a stored ``true`` off.
    *read_only_key* is the MCP-C2 switch, and a new server gets ``False``. A
    save is a full register for the key, so a caller that names no
    *read_only_key* turns it off. Both on, or the key on an OAuth row,
    raises :class:`McpSwitchRefused`, and nothing is written.

    An OAuth row (IN-8a) is not replaced. Its public keys merge in, and its
    tokens, ``auth`` and ``connected_by`` stay. A new *url* for it raises
    :class:`OAuthUrlChange`: the admin disconnects first (review of #931).

    Task 5154: a *url* that is the display mask of the stored URL keeps the
    stored URL (:func:`_unmasked_url`), under the row lock. So the URL that the
    list shows can come back in a save, and the key stays. Any other *url*
    that holds the mask raises :class:`MaskedUrlRefused`, and nothing is
    written.

    INT-SEC-1 release 1: the stored URL is the sealed URL when the blob holds
    one. For an org on ``MCP_URL_SEALED_ORGS``, a header row seals *url* beside
    its headers, and an OAuth row seals it beside the tokens that the lock
    read. Both still write *url* to ``provider_meta.url``. With the flag off,
    a header row gets the blob of before, and an OAuth row keeps its blob.

    LNK-1a (§3.8.7 rule a): the transport ``link`` raises ``ValueError``, and
    a row of that name that is a local connector raises
    :class:`LinkRowConflict`. The check runs under the name lock and the row
    lock, so the ``link`` row stays as it was.

    Task 5186: with *create_only*, a row of that name raises
    :class:`McpNameTaken`, an OAuth row too. The check runs under the same two
    locks, after the ``link`` check, and before any write. So a second admin
    or a stale page never replaces a server with no question.
    """
    if not NAME_RE.match(name or ""):
        raise ValueError("the MCP server name does not match the name rule")
    if transport not in _HTTP_TRANSPORTS or not url:
        raise ValueError("an MCP server in the registry is http-sse with a url")
    org = _org(org)
    async with tenant_session(org) as db:
        await _lock_name(db, org, name)
        locked = await store.lock_row(db, org, provider_for(name), OWNING_APP)
        if locked is not None and _is_link(locked[0]):
            raise LinkRowConflict(name)
        if create_only and locked is not None:
            # Task 5186: the add asked for a new name only. Nothing is written.
            raise McpNameTaken(name)
        # INT-SEC-1: the URL that the row holds is its sealed URL, when it
        # has one. The lock above holds the blob, so the read sees no change.
        sealed_url = (await store.load_sealed_url(db, org, provider_for(name), OWNING_APP)
                      if locked is not None else "")
        stored_url = _stored_url(locked[0] if locked is not None else None, sealed_url)
        url = _unmasked_url(name, url, locked[0] if locked is not None else None, sealed_url)
        seal = mcp_url_sealed_allowed(org)
        # INT-SEC-1 release 2: both flags, and the meta keeps only the mask.
        mask_only = seal and mcp_url_mask_only_listed(org)
        old_meta = (locked[0].provider_meta or {}) if locked is not None else None
        if always_confirm is None:
            # MCP-NC1 review (F7): keep the stored switch, under the row lock.
            always_confirm = locked is not None and _always_confirm(
                locked[0].provider_meta or {})
        meta = _meta(name, label, description, transport, url, agent_scope,
                     always_confirm=always_confirm, read_only_key=read_only_key)
        # MCP-C2: the row after the save holds exactly these two switches.
        _check_switches(always_confirm=bool(always_confirm), read_only_key=bool(read_only_key),
                        oauth=locked is not None and _is_oauth(locked[0]))
        if locked is not None and _is_oauth(locked[0]):
            # Review of #931, P2 1. An OAuth row keeps its tokens and its
            # ``auth`` key, and only the public keys change. A new URL is
            # another server, and the token is for the old one.
            existing = locked[0]
            if stored_url != url:
                raise OAuthUrlChange(name)
            if headers:
                _log.info("mcp.oauth_headers_ignored", name=name)
            # INT-SEC-1: a listed org seals the URL beside the tokens that the
            # lock read. The tokens stay. A blob that does not open (None) is
            # left as it is, and the meta URL stays the URL of the row.
            reseal = None
            token = locked[1]
            if seal and token is not None and token.server_url != url:
                reseal = replace(token, server_url=url)
            if mask_only and (token is not None or sealed_url == url):
                # Release 2: the blob holds *url* after this write, so the meta
                # keeps the mask. A token blob that does not open and seals
                # no URL keeps the full URL in the meta, as release 1 does.
                meta = _mask_only_meta(meta, url, old=old_meta, stored_url=stored_url)
            elif URL_SEALED_KEY in (old_meta or {}):
                # A flag went off: the merge writes the full URL again, and
                # the row no longer says that its meta holds only the mask.
                meta[URL_SEALED_KEY] = False
            conn = await store.update_oauth_public(db, existing, meta, enabled=enabled,
                                                   credential=reseal)
            # The merged meta holds ``url`` too, so the row now reads *url*.
            return _server(conn, {}, with_headers=False)
        if mask_only:
            # Release 2: the same statement seals *url* in the blob below.
            meta = _mask_only_meta(meta, url, old=old_meta, stored_url=stored_url)
        if not headers:
            # WS-STU I1d: a row with no header is not met until a sign-in or a
            # passing Test proves it (``store._MCP_PROVEN_SQL``). A save with a
            # header replaces ``provider_meta``, so the key goes.
            meta[KEYLESS_KEY] = True
        conn = await store.save_headers(
            db, org, provider_for(name), OWNING_APP, headers,
            provider_meta=meta, connected_by=connected_by, enabled=enabled,
            # I10a-2a: only a row that was connected before the save can break.
            # A second save of a disabled row is no break.
            break_hook=locked is not None and locked[0].status == store.STATUS_CONNECTED,
            # INT-SEC-1: off, the blob of before, so an old sealed URL goes.
            sealed_url=url if seal else "",
        )
    if conn is None:  # a replace always returns the row
        raise RuntimeError("the MCP server was not saved")
    return _server(conn, dict(headers or {}), with_headers=False)


async def save_link(
    db: Any,
    org: str,
    *,
    name: str,
    connected_by: str,
    connector: Mapping[str, str],
    label: str = "",
) -> store.Connection:
    """Write the ``link`` row of a local connector (§3.8.3, LNK-1a).

    Only the pairing approval calls it. It uses the caller's session *db*,
    which is ``tenant_session(org)``. It opens no session, and it does not
    commit. It moves an old row of *org* first, takes the name lock, then the
    row lock. A row of that name that is not a ``link`` row raises
    :class:`LinkNameTaken`, and that row stays as it was. A ``link`` row of
    that name is replaced in place, so its id stays.

    The row has the transport ``link``, no ``url`` key and no blob.
    ``connector`` holds the keys of :data:`LINK_CONNECTOR_KEYS` only. The
    status is ``needs_reconnect`` until the program polls the link (§3.8.6),
    so the write clears no ask of a member.

    A new row gets the read-only key on, "always confirm" off and the agent
    scope ``*``. A re-pair keeps what an admin set, as :func:`save` does
    (MCP-NC1 review, F7). The stored keys stay, such as the description, the
    agent scope and the label when *label* is empty. The two switches keep
    the state that the one parse reads now, so a stored "always confirm"
    stays on, and the two are never both on. Only ``url`` and ``auth`` go.
    """
    if not NAME_RE.match(name or ""):
        raise ValueError("the MCP server name does not match the name rule")
    unknown = set(connector) - LINK_CONNECTOR_KEYS
    if unknown:
        raise ValueError("the connector holds a key that section 3.8.3 does not name")
    org = _org(org)
    await migrate_legacy(db, org)
    await _lock_name(db, org, name)
    locked = await store.lock_row(db, org, provider_for(name), OWNING_APP)
    if locked is not None and not _is_link(locked[0]):
        raise LinkNameTaken(name)
    old = dict(locked[0].provider_meta or {}) if locked is not None else dict(_LINK_NEW)
    meta: dict[str, Any] = {k: v for k, v in old.items() if k not in _LINK_DROPPED}
    meta.update(
        label=label or str(old.get("label") or name),
        transport=LINK_TRANSPORT,
        agent_scope=list(_scope(old.get("agent_scope"))),
        # The one parse of each switch: a stored "always confirm" stays on,
        # and ``_read_only_key`` reads false while it is on.
        always_confirm=_always_confirm(old),
        read_only_key=_read_only_key(old, oauth=False),
        connector={str(k): str(v) for k, v in connector.items()},
    )
    # The upsert keeps the id of a row that exists, and sets the blob to NULL,
    # so no header of an old row stays. The row ends ``needs_reconnect``, so
    # it clears no ask of a member.
    conn = await store.save_no_secret(
        db, org, provider_for(name), OWNING_APP,
        provider_meta=meta, connected_by=connected_by, clear_asks=False,
    )
    # I10a-2a: a first pair is no break. A re-pair of a connected row is a
    # break, because the old credentials are revoked in this transaction.
    waiting = await store.set_status(
        db, org, conn.id, store.STATUS_NEEDS_RECONNECT, None,
        break_hook=locked is not None and locked[0].status == store.STATUS_CONNECTED,
    )
    if waiting is None:  # the row of this transaction always exists
        raise RuntimeError("the local connector was not saved")
    _log.info("mcp.link_saved", name=name)
    return waiting


async def set_always_confirm(org: str, name: str, value: bool) -> StoredServer | None:
    """Set the H-300 switch of the server *name* of *org*. ``None`` when *org*
    holds no such server. It is :func:`set_switches` with that one key."""
    return await set_switches(org, name, always_confirm=value)


async def set_switches(
    org: str, name: str, *,
    always_confirm: bool | None = None, read_only_key: bool | None = None,
    description: str | None = None,
) -> StoredServer | None:
    """Set the H-300 switch, the MCP-C2 switch, the description (CSY-7), or
    any of them, of the server *name* of *org*. ``None`` when *org* holds no
    such server. A field that is ``None`` stays as it is, and at least one
    must be named. The description goes into ``provider_meta.description``,
    where the register puts it.

    It changes the two switch keys in ``provider_meta`` and nothing else: the
    headers, the status and the other fields stay. A disabled server can
    change too. An old ``mcp_servers`` row of *org* moves first, so the
    console can set the switch of a server that it listed. The statements
    name the org, and ``tenant_session(org)`` binds row level security, so
    another org's server of the same name is never changed.

    MCP-C2, item 32: the row is read with ``FOR UPDATE``, and
    :func:`_check_switches` checks the row as it would be AFTER the change,
    not the request alone. So ``read_only_key=True`` on a row that reads as
    always confirm raises :class:`McpSwitchRefused`, and so does the key on
    an OAuth row.

    A switch that the change does not name keeps its EFFECTIVE state: the
    write stores the value that :func:`_always_confirm` or
    :func:`_read_only_key` reads now, never the raw stored value (review of
    MCP-C2, P3). So a damaged row with both keys stored true, which reads as
    always confirm, keeps the key off after ``always_confirm=False``. The
    stored row then matches what the gate reads, and only a change that
    names the key can turn it on.
    """
    if always_confirm is None and read_only_key is None and description is None:
        raise ValueError("name always_confirm, read_only_key, description, or any of them")
    if not NAME_RE.match(name or ""):
        return None
    org = _org(org)
    change: dict[str, Any] = {}
    if description is not None:
        change["description"] = description
    if always_confirm is not None:
        change["always_confirm"] = bool(always_confirm)
    if read_only_key is not None:
        change["read_only_key"] = bool(read_only_key)
    async with tenant_session(org) as db:
        await migrate_legacy(db, org)
        locked = await store.lock_row(db, org, provider_for(name), OWNING_APP)
        if locked is None:
            return None
        meta = locked[0].provider_meta or {}
        oauth = _is_oauth(locked[0])
        # A description-only change leaves both switches as stored (CSY-7).
        if always_confirm is not None or read_only_key is not None:
            # An unnamed switch keeps the state that the one parse reads now.
            change.setdefault("always_confirm", _always_confirm(meta))
            change.setdefault("read_only_key", _read_only_key(meta, oauth=oauth))
            _check_switches(always_confirm=change["always_confirm"],
                            read_only_key=change["read_only_key"], oauth=oauth)
        conn = await store.merge_meta_by_key(
            db, org, provider_for(name), OWNING_APP, change,
        )
    if conn is None:
        return None
    return _server(conn, {}, with_headers=False)


async def record_test(
    org: str, tested: StoredServer, *, ok: bool, code: str | None = None,
) -> bool:
    """Write the result of a console Test of *tested* into its row
    (INT-WALK-2, task 5187). ``True`` when the row took it.

    *tested* is the server that :func:`get_one` gave the Test. The write
    runs in ``tenant_session(org)``, under the row lock, and merges one key.
    The row must still be the server that the Test reached: the same URL,
    the same transport, the same kind (OAuth or header), for a header row
    the same header map, and for an OAuth row the same consent
    (:data:`CONSENT_KEY`). A save or a new consent during the Test changed
    one of them, and then nothing is written, so an old result never covers
    a new server or a new credential. A token refresh keeps the consent, so
    it keeps the result. A ``link`` row takes no result.

    The key holds ``ok``, a known code or ``None``, and the UTC time. It
    holds no header, no token and no message of the server.
    """
    if not NAME_RE.match(tested.name or ""):
        return False
    org = _org(org)
    provider = provider_for(tested.name)
    value = {
        "ok": bool(ok),
        "code": None if ok or code not in _test_codes() else code,
        "at": _utcnow().isoformat(),
    }
    async with tenant_session(org) as db:
        locked = await store.lock_row(db, org, provider, OWNING_APP)
        if locked is None:
            return False
        conn = locked[0]
        meta = conn.provider_meta or {}
        # INT-SEC-1: the Test reached the sealed URL when the row holds one.
        sealed_url = await store.load_sealed_url(db, org, provider, OWNING_APP)
        if (_is_link(conn) or _is_oauth(conn) != tested.oauth
                or _stored_url(conn, sealed_url) != tested.url
                or str(meta.get("transport") or "http-sse") != tested.transport
                or str(meta.get(CONSENT_KEY) or "") != tested.consent):
            return False
        if not tested.oauth:
            sealed = (await store.load_headers_by_prefix(db, org, PREFIX, OWNING_APP)).get(provider)
            if sealed is None or dict(sealed) != dict(tested.headers):
                return False
        await store.merge_meta_by_key(db, org, provider, OWNING_APP, {LAST_TEST_KEY: value})
    return True


#: The counts of :func:`backfill_sealed_urls`, in the order the script prints.
BACKFILL_COUNTS = ("rows", "would_seal", "sealed", "already", "unreadable", "no_url")


def _plain_url(conn: store.Connection) -> str:
    """The full URL in the meta of *conn*, or ``""`` for a ``link`` row and a
    meta that holds only the mask. The backfill seals only this URL."""
    meta = conn.provider_meta or {}
    if _is_link(conn) or _meta_masked(meta):
        return ""
    return str(meta.get("url") or "")


async def backfill_sealed_urls(org: str, *, apply: bool) -> dict[str, int]:
    """Seal the full URL of each MCP row of *org* in its blob (INT-SEC-1 release 2).

    ``scripts/mcp_seal_urls.py`` calls it, for one org at a time. One
    ``tenant_session(org)``, so row level security binds the org, and each
    statement names it too (R5). Each row goes through ``store.reseal_url``
    under its row lock, which reads the URL from the locked row
    (:func:`_plain_url`). The blob takes the URL beside its headers or its
    tokens. The meta, the status, the consent and ``updated_at`` stay.

    Idempotent: a blob that seals a URL already is never written again. It
    does NOT strip the meta. Only a writer under both flags writes the mask,
    so a row stays readable when a flag goes off again. With *apply* false it
    writes nothing and counts what a run would seal.

    It returns counts only (:data:`BACKFILL_COUNTS`), never a name or a URL.
    """
    org = _org(org)
    counts = dict.fromkeys(BACKFILL_COUNTS, 0)
    async with tenant_session(org) as db:
        conns = await store.list_by_prefix(db, org, PREFIX, OWNING_APP)
        for conn in conns:
            counts["rows"] += 1
            outcome = await store.reseal_url(
                db, org, conn.provider, OWNING_APP, url_of=_plain_url, apply=apply)
            if outcome == store.RESEAL_SEALED:
                counts["would_seal"] += 1
                counts["sealed"] += 1
            elif outcome == store.RESEAL_WOULD:
                counts["would_seal"] += 1
            elif outcome == store.RESEAL_ALREADY:
                counts["already"] += 1
            elif outcome == store.RESEAL_UNREADABLE:
                counts["unreadable"] += 1
            else:  # no URL, or the row went after the list
                counts["no_url"] += 1
    _log.info("mcp.url_backfill", apply=apply, **counts)
    return counts


class MaskOnlyOff(ValueError):
    """:func:`strip_meta_urls` ran for an org that is not on both
    ``MCP_URL_SEALED_ORGS`` and ``MCP_URL_MASK_ONLY_ORGS``."""


#: The counts of :func:`strip_meta_urls`, in the order the script prints.
STRIP_COUNTS = ("rows", "would_strip", "stripped", "already", "not_sealed",
                "unreadable", "mismatch", "legacy_url", "legacy_cleared")


def _strip_meta(conn: store.Connection, sealed: str) -> dict[str, Any] | None:
    """The mask-only meta of *conn*, whose blob seals *sealed*, or ``None``
    when its meta URL is another URL. A meta URL that is *sealed* or its
    mask keeps its ``url_ref``. A meta that holds another mask gets a new
    ref, because the blob is the URL that a run sends to."""
    meta = conn.provider_meta or {}
    plain = str(meta.get("url") or "")
    if not _meta_masked(meta) and plain != sealed:
        return None
    same = plain in (sealed, mask_server_url(sealed))
    return _mask_only_meta(meta, sealed, old=meta if same else None, stored_url=sealed)


async def strip_meta_urls(org: str, *, apply: bool) -> dict[str, int]:
    """Make each MCP row of *org* whose blob seals its URL mask-only (INT-SEC-1
    release 2, the repair round of task 5356).

    ``scripts/mcp_seal_urls.py --strip`` calls it, after the seal backfill
    (:func:`backfill_sealed_urls`). It raises :class:`MaskOnlyOff` unless
    *org* is on both URL flags, so a save never writes the full URL back.

    Two ``tenant_session(org)`` transactions. In the first, each registry row
    goes through ``store.strip_url_meta`` under its row lock. That writes the
    meta of a mask-only writer (:func:`_mask_only_meta`): the mask,
    ``url_sealed`` and a ``url_ref``. An OAuth row first seals its full plain
    ``resource`` in the blob, then keeps only its mask. A row whose blob
    seals no URL stays, and counts as ``not_sealed``. The first transaction
    takes no lock of an old ``mcp_servers`` row.

    In the second transaction, the old ``mcp_servers`` row of each mask-only
    server loses its URL. The lock order (task 5434):

    * With *apply*, it FIRST locks those old rows with ``FOR UPDATE``, in the
      order ``created_at, name`` (:data:`_LEGACY_LOCK_SQL`). Then it counts
      and clears them. A dry run takes no old-row lock.
    * It locks old rows only, and no registry row. So it never waits on a
      registry lock in the other order.
    * Each writer that locks more than one old row takes them in that one
      order: :func:`migrate_legacy` locks every old row of the org with
      :data:`_LEGACY_SQL`, and :func:`_read`, :func:`enabled_meta`,
      :func:`set_switches` and :func:`save_link` lock them only through it.
      :func:`remove` locks one old row only (:data:`_LEGACY_DELETE_SQL`).
    * So two of them never each hold an old row that the other waits on,
      and a strip and a read at one time do not deadlock on the old rows.
      Fence: ``test_the_strip_locks_the_old_rows_in_the_order_of_the_move``
      in ``test_mcp_url_mask_only_r8.py``.

    Every statement names the org. ``mcp_servers`` is exempt from RLS.

    Idempotent: a second run writes nothing. With *apply* false it writes
    nothing and counts what a run would do. It returns counts only
    (:data:`STRIP_COUNTS`), never a name or a URL.
    """
    org = _org(org)
    if not mcp_url_mask_only(org):
        raise MaskOnlyOff(org)
    counts = dict.fromkeys(STRIP_COUNTS, 0)
    masked: list[str] = []
    async with tenant_session(org) as db:
        conns = await store.list_by_prefix(db, org, PREFIX, OWNING_APP)
        for conn in conns:
            counts["rows"] += 1
            outcome = await store.strip_url_meta(
                db, org, conn.provider, OWNING_APP, meta_of=_strip_meta, apply=apply)
            if outcome == store.STRIP_STRIPPED:
                counts["would_strip"] += 1
                counts["stripped"] += 1
            elif outcome == store.STRIP_WOULD:
                counts["would_strip"] += 1
            elif outcome == store.STRIP_ALREADY:
                counts["already"] += 1
            elif outcome == store.RESEAL_UNREADABLE:
                counts["unreadable"] += 1
            elif outcome == store.STRIP_MISMATCH:
                counts["mismatch"] += 1
            else:  # no sealed URL, or the row went after the list
                counts["not_sealed"] += 1
            if outcome in (store.STRIP_STRIPPED, store.STRIP_WOULD, store.STRIP_ALREADY):
                masked.append(conn.provider[len(PREFIX):])
    if masked:
        async with tenant_session(org) as db:
            if apply:
                # Task 5434: the locks first, in the one order of the old rows.
                await db.execute(text(_LEGACY_LOCK_SQL), {"org": org, "names": masked})
            counts["legacy_url"] = int((await db.execute(
                text(_LEGACY_URL_COUNT_SQL), {"org": org, "names": masked})).scalar_one())
            if apply and counts["legacy_url"]:
                for name in masked:
                    counts["legacy_cleared"] += await _clear_legacy(db, org, name, url=True)
    _log.info("mcp.url_strip", apply=apply, **counts)
    return counts


async def remove(org: str, name: str, *, actor: str | None = None) -> bool:
    """Delete the server of *org*, and its old ``mcp_servers`` row.

    ``True`` when either existed. The old row goes too, or the next read
    would move it back.

    ⚠️ The ORDER is load-bearing (review of #905). The old row goes FIRST. A
    move holds that row's lock (``FOR UPDATE``) until it commits, so this
    delete waits for it. The registry delete is the next statement, and it
    sees the row that the move wrote, so the deleted server stays deleted.

    ⚠️ LNK-2: the registry row lock comes AFTER the old row too. Every writer
    takes the old rows first and the registry row second (:func:`save_link`
    and :func:`set_switches` through :func:`migrate_legacy`). A ``remove``
    that locked the registry row first could deadlock with a pairing
    approval of the same name. Fence: ``test_connector_pairing_r8.py``.

    The cascade of migration 582 deletes each link credential and each
    pairing record of a deleted ``link`` row, so the credential ends with it.
    After the commit, :func:`_forget_link` deletes its link keys (D12).
    ⚠️ So the delete takes the pairing form lock of the org FIRST
    (``connector_pairing.lock_org``), as the approval and a claiming poll
    do. Without it, a poll that holds a pairing record and waits for the key
    share of this row deadlocks with the cascade that waits for that record.

    Task 5189: the access rule of the server goes in the same transaction.
    The rule is keyed by the name (``mcp-<name>``), so a rule that stayed
    would apply to a new server of the same name. The org row lock of the
    rules comes next after the pairing lock, as in the approval. So the org
    row is the first ROW lock (``_common.ORG_RULE_LOCKS``). After the commit,
    the access cache clears, and the admin audit log records the removal of
    the rule with *actor*, the member who removed the server. The audit
    payload holds the service name only, never a header or a URL.
    """
    from acb_auth import connector_pairing, invalidate_access

    from gateway.connections.mcp_tools import mcp_service
    from gateway.routes.admin import integration_access

    if not NAME_RE.match(name or ""):
        return False
    org = _org(org)
    removed = False
    credential = None
    rule_gone = False
    async with tenant_session(org) as db:
        await connector_pairing.lock_org(db, org)
        await integration_access.lock_rules(db, org)
        try:
            async with db.begin_nested():
                result = await db.execute(
                    text(_LEGACY_DELETE_SQL), {"org": org, "name": name},
                )
                removed = bool(result.rowcount)
        except Exception as exc:  # a missing old table removes nothing more
            _log.warning("mcp.legacy_delete_failed", error=type(exc).__name__)
        locked = await store.lock_row(db, org, provider_for(name), OWNING_APP)
        link_id = None
        if locked is not None:
            credential = locked[1]
            if _is_link(locked[0]):
                link_id = str(locked[0].id)
        if await store.delete(db, org, provider_for(name), OWNING_APP):
            removed = True
        else:
            link_id = None
        if removed:
            rule_gone = await integration_access.forget_rule(db, org, mcp_service(name))
    if rule_gone:
        invalidate_access()
        integration_access.record_rule_forgotten(actor, org, mcp_service(name))
        _log.info("mcp.access_rule_removed", name=name)
    if removed and credential is not None:
        await _revoke_after_delete(name, credential)
    if link_id is not None:
        await _forget_link(org, name, link_id)
    return removed


async def _forget_link(org: str, name: str, connection_id: str) -> None:
    """D12 (LNK-3b): after the delete commits, delete the link keys of the
    row: the queue, the health, the pending markers and the replies. Best
    effort: each key ends at its TTL anyway, and a fault never fails the
    delete. A request that waits then fails at its 30 s deadline."""
    from acb_auth import connector_link

    from gateway.connections.link_transport import redis_slots

    try:
        async with redis_slots():
            count = await connector_link.forget(org, connection_id)
    except Exception as exc:  # the class only: a message can echo a value
        _log.warning("mcp.link_forget_failed", name=name, error=type(exc).__name__)
        return
    _log.info("mcp.link_forgotten", name=name, keys=count)


async def _revoke_after_delete(name: str, credential: Any) -> None:
    """Revoke the refresh token of a deleted OAuth row (review of #931, P2 2).

    Best effort, after the commit, through ``request_https``. The log line
    names the outcome only. A revoke that fails never fails the delete.
    """
    try:
        from gateway.connections import mcp_oauth

        outcome = await mcp_oauth.revoke(credential)
    except Exception as exc:  # the class only: a message can echo a URL
        outcome = f"failed:{type(exc).__name__}"
    _log.info("mcp.oauth_revoke", name=name, why="removed", outcome=outcome)
