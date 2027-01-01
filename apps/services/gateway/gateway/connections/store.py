"""The store of ``integration_connections`` — the only reader of the blob.

Spec: ``project-docs/specs/crm_platform.md`` §5.3 and §7.1. Migration 245.

⚠️ **This is the ONLY module that names the blob column** (``credentials`` plus
``_encrypted``). The column holds the Fernet blob of the tokens. Every other
module reads a :class:`Connection` (no blob) or a :class:`SourceCredential`
that this module decrypts. The fence is ``tests/unit/test_crm_connection.py``:
an AST scan that fails when another file under ``apps/`` or ``packages/`` names
the column.

* **Two sealed shapes.** A token connection (Zoho, GitHub) seals a
  :class:`SourceCredential`. A static-header connection (an MCP server, WS-54
  IN-4) seals ``{"headers": {...}}``: :func:`save_headers` and
  :func:`load_headers_by_prefix`. Each reader opens only its own shape.
* **The sealed server URL (INT-SEC-1 release 1, task 4722).** An MCP row can
  hold the full URL of its server in the blob, under :data:`SEALED_URL_KEY`,
  in either shape. The header shape takes it through
  ``save_headers(sealed_url=...)``, and the token shape through
  ``SourceCredential.server_url``. A blob with no such key is the shape of
  before. :func:`load_sealed_url` reads the key only, and never returns a
  header or a token. :func:`load_blobs_by_prefix` reads each row of a family
  in ONE statement: its blob, opened ONCE for the headers and the URL, and
  its ``provider_meta`` (INT-SEC-1 release 2, F2). So the headers, the URL
  and the ``url_ref`` of a row come from one row version.
* **The mask-only meta (INT-SEC-1 release 2, task 5356).** For an org on both
  URL flags, ``provider_meta.url`` holds only the mask and
  :data:`URL_SEALED_KEY` is true. The blob is then the one place of the full
  URL, so a writer that replaces the blob of such a row must keep it:
  :func:`attach_oauth_credential` carries it over. :func:`reseal_url` adds the
  URL to the blob of a row and changes nothing else (the backfill).
  :func:`strip_url_meta` then writes the mask-only meta on a row whose blob
  seals the URL (the strip). The token shape also seals the full OAuth
  ``resource`` under :data:`SEALED_RESOURCE_KEY`
  (``SourceCredential.resource_url``).
* **The key.** The blob uses the Fernet key of ``acb_llm.key_store``
  (``ACB_MASTER_KEY``). This module makes no second key.
* **The session.** Each function takes the ``db`` that ``tenant_session`` gave
  the caller. Row level security binds the tenant. Each query also names the
  organization, so a session with RLS off still reads one organization. The
  organization comes from the server, never from request input (R5).
* **No secret out.** The blob, the access token and the refresh token never
  appear in a return value (except :func:`load_credential`, which exists to
  return them to server code), a log line or an error message.
* **A connect clears the asks (WS-STU I8b-1a).** Each of the six writers that
  can leave a row ``connected`` calls :func:`_clear_asks` with the row that its
  statement returned: :func:`save_credential`, :func:`save_no_secret`,
  :func:`save_headers`, :func:`attach_oauth_credential`,
  :func:`update_oauth_public` and :func:`set_status`. The hook reads the status
  and the scope from that row, never from the call. Fence:
  ``tests/unit/test_studio_connection_ask.py``.
* **A break writes a ``broken`` row (WS-STU I10a-1).** Each of the eight
  writers that can leave an org row not ``connected`` calls :func:`_on_break`
  with the row that its statement returned: :func:`set_status`,
  :func:`mark_needs_reconnect`, :func:`mark_needs_reset`, :func:`disconnect`,
  :func:`delete`, :func:`save_headers` and :func:`update_oauth_public`. A
  connect clears the row through :func:`_clear_asks`. Fence:
  ``tests/unit/test_studio_connection_break.py``. :func:`set_status` and
  :func:`save_headers` take ``break_hook=False`` for a row that was never
  connected, so a new pair or a new disabled save is not a break (I10a-2a).
* **A connect writes a new consent id (WS-STU I9b-2).** ``consent_id`` gets a
  new value from the column default on an insert, and from
  ``gen_random_uuid()`` in the update of four writers: :data:`_UPSERT_SQL`,
  :data:`_UPSERT_NO_SECRET_SQL`, :data:`_HEADERS_REPLACE` (the update of
  :data:`_UPSERT_HEADERS_SQL`) and :data:`_ATTACH_OAUTH_SQL`. A token refresh
  (:data:`_UPDATE_TOKENS_SQL`) and each status writer keep it. An approval of
  an org account pins the id and the consent id of the row
  (``gateway/studio/account_approvals.py``), so a connect of another account,
  or of the same account again, asks the admin again. Fences:
  ``tests/unit/test_studio_account_approval.py`` and its R8 twin.
* **A disconnect deletes the datasets of the row (WS-DATA DATA-2a).**
  :func:`disconnect` and a :func:`set_status` to ``disconnected`` call
  :func:`_drop_data_sets` with the row that their statement returned. For an
  ``api:`` or ``mcp:`` row it calls ``datasets/store.delete_for_connection``,
  the one writer of those tables, in a savepoint. Each API disconnect goes
  through :func:`disconnect`. :func:`delete` does not call it: no API row is
  deleted, and no MCP set exists before DATA-5a. A set of a deleted row reads
  "not found", and the sweep deletes it at its expiry. Fence:
  ``tests/unit/test_datasets_r8.py``.
"""

from __future__ import annotations

import json
import uuid
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime
from typing import Any

from acb_common import get_logger
from acb_common.studio_flags import connection_gate_on
from acb_common.url_mask import holds_mask, mask_server_url
from acb_llm.key_store import InvalidToken, get_key_store
from sqlalchemy import text

from gateway.crm_sources.base import SourceCredential

_log = get_logger("connections.store")


#: OB-15a (``onboarding.md`` §12.4): how many things ``:m`` connected beside mail,
#: and the time of the first one. A calendar or a Drive of their own counts, and so
#: does the CRM that they connected for the org. The setup step
#: ``connect_surfaces`` runs it inside its own session, so it names the bound org.
CONNECTED_BY_MEMBER_SQL = (
    "SELECT count(*) AS n, min(created_at) AS done_at "
    "FROM integration_connections "
    "WHERE organization_id = CAST(NULLIF(current_setting('app.tenant_id', true), '') AS uuid) "
    "AND status <> 'disconnected' "
    "AND ((scope_kind = 'member' AND lower(member_email) = lower(:m) "
    "AND provider IN ('google_calendar', 'outlook_calendar', 'google_drive')) "
    "OR (scope_kind = 'org' AND provider = 'zoho' AND lower(connected_by) = lower(:m)))")

#: SH-12 (``personalization.md`` §18.15 b): the CRM that an admin connected for
#: the org, in one row: how many connections are not disconnected, the time of
#: the first one, and how many of them need a fix. The company row ``co.crm`` of
#: the setup registry runs it, so it names the bound org.
ORG_CRM_CONNECTION_SQL = (
    "SELECT count(*) AS n, min(created_at) AS done_at, "
    "count(*) FILTER (WHERE status <> 'connected') AS broken "
    "FROM integration_connections "
    "WHERE organization_id = CAST(NULLIF(current_setting('app.tenant_id', true), '') AS uuid) "
    "AND scope_kind = 'org' AND provider = 'zoho' AND status <> 'disconnected'")


class Undecryptable(Exception):
    """The stored blob does not open.

    The master key changed, or the blob is damaged. The message holds the name
    of the exception class only, never a byte of the blob.
    """


#: The ``status`` vocabulary, mirrored from the CHECK in migration 245, and
#: widened by migration 252.
STATUS_CONNECTED = "connected"
STATUS_NEEDS_RECONNECT = "needs_reconnect"
#: CRM-X0: the new consent is for another account than the one the records
#: came from. Nothing syncs until an admin starts over or connects the first
#: account again. ``shared_token`` gives no credential for it.
STATUS_NEEDS_RESET = "needs_reset"
STATUS_DISCONNECTED = "disconnected"

#: The ``provider_meta`` key of the provider account that a consent was for
#: (CRM-X0 review P1-2). The consent callback writes it on each good consent.
#: A disconnect and ``needs_reset`` keep it, and only the start over removes
#: it (:func:`forget_account`), so a later consent always has it to compare.
META_ACCOUNT_ID = "account_id"

SCOPE_ORG = "org"
SCOPE_MEMBER = "member"

#: The owning app of the CRM mirror (WS-61 KC-1a lift). Two side effects of
#: this store belong to the CRM alone: the drop or stale of
#: ``crm_source_profiles`` in :func:`save_credential`, and the strip of the
#: discovered keys in :func:`disconnect`. They run for this app only. The CRM
#: routes and the sync use the same value (``routes/crm/connection.OWNING_APP``,
#: ``crm_sync/engine.OWNING_APP``). Fence: ``tests/unit/test_kc_sources_store_lift.py``.
CRM_OWNING_APP = "crm"

#: Each column except the blob. A SELECT list is built from this string only.
_PUBLIC_COLUMNS = (
    "id, organization_id, provider, owning_app, scope_kind, member_email, "
    "status, provider_meta, scopes, connected_by, last_sync_at, last_error, "
    "created_at, updated_at, consent_id"
)

#: The where clause of one connection: the 6 parts of the unique index (681).
#: ``account_key`` is '' for every app except ``calendar``. A calendar row has
#: its account there, so a read by this key without the account finds none. The
#: calendar reads by id (CE-10i-2).
_KEY_WHERE = (
    "organization_id = CAST(:org AS uuid) AND provider = :provider "
    "AND owning_app = :owning_app AND scope_kind = :scope_kind "
    "AND COALESCE(member_email, '') = :member AND account_key = :account_key"
)

_GET_SQL = f"SELECT {_PUBLIC_COLUMNS} FROM integration_connections WHERE {_KEY_WHERE}"

#: The org-scope rows of several providers in ONE read (API-8a S3c). The
#: same rows as :data:`_GET_SQL` with ``scope_kind = org``.
_GET_MANY_SQL = (
    f"SELECT {_PUBLIC_COLUMNS} FROM integration_connections "
    "WHERE organization_id = CAST(:org AS uuid) AND owning_app = :owning_app "
    "AND scope_kind = 'org' AND COALESCE(member_email, '') = '' "
    "AND provider = ANY(CAST(:providers AS text[]))"
)

_LIST_SQL = (
    f"SELECT {_PUBLIC_COLUMNS} FROM integration_connections "
    "WHERE organization_id = CAST(:org AS uuid) ORDER BY owning_app, provider, created_at"
)

_GET_BY_ID_SQL = (
    f"SELECT {_PUBLIC_COLUMNS} FROM integration_connections "
    "WHERE id = CAST(:id AS uuid) AND organization_id = CAST(:org AS uuid)"
)

#: The lock of one row by id, at the strength of the UPDATE that the caller
#: runs next (WS-61 KC-3h). Any status, so a disconnect and a sync run lock the
#: same row. The lock order of the Knowledge rows is in ``kb_sync/engine.py``.
_LOCK_BY_ID_SQL = _GET_BY_ID_SQL + " FOR NO KEY UPDATE"

#: SEM-12: the two statements of ``connections/semantic_model.py`` that touch
#: the registry. They live here, because only this module names the table
#: (``test_crm_connection_scan.py``). Each takes the bound-org SQL as ``{org}``
#: and reads the id only, never the credential column.
LOCK_ONE_FOR_MODEL_SQL = (
    "SELECT id FROM integration_connections "
    "WHERE id = CAST(:cid AS uuid) AND organization_id = {org} "
    "FOR NO KEY UPDATE"
)
FROM_ONE_FOR_MODEL_SQL = (
    "FROM integration_connections c "
    "WHERE c.id = CAST(:cid AS uuid) AND c.organization_id = {org}"
)

_BLOB_SQL = (
    "SELECT credentials_encrypted FROM integration_connections "
    f"WHERE {_KEY_WHERE} AND status <> 'disconnected'"
)

_BLOB_BY_ID_SQL = (
    "SELECT credentials_encrypted FROM integration_connections "
    "WHERE id = CAST(:id AS uuid) AND organization_id = CAST(:org AS uuid) "
    "AND status <> 'disconnected' FOR UPDATE"
)

#: The arbiter of each upsert is the 6-part key of migration 681
#: (``integration_connections_account_live_idx``). ``account_key`` is a
#: generated column: '' for every app except ``calendar``, so every other app
#: keeps one row. Migration 712 (CE-10i-2) dropped the old 5-part index, so
#: a 5-part target finds no arbiter. Fence:
#: ``tests/unit/test_calendar_account_key_r8.py``.
_UPSERT_SQL = (
    "INSERT INTO integration_connections (organization_id, provider, "
    "owning_app, scope_kind, member_email, status, provider_meta, "
    "credentials_encrypted, scopes, connected_by, last_error, created_at, "
    "updated_at) VALUES (CAST(:org AS uuid), :provider, :owning_app, "
    ":scope_kind, :member_email, 'connected', CAST(:provider_meta AS jsonb), "
    ":blob, :scopes, :connected_by, NULL, now(), now()) "
    "ON CONFLICT (organization_id, provider, owning_app, scope_kind, "
    "(COALESCE(member_email, '')), account_key) DO UPDATE SET status = 'connected', "
    "provider_meta = EXCLUDED.provider_meta, "
    "credentials_encrypted = EXCLUDED.credentials_encrypted, "
    "scopes = EXCLUDED.scopes, connected_by = EXCLUDED.connected_by, "
    "last_error = NULL, consent_id = gen_random_uuid(), updated_at = now() "
    f"RETURNING {_PUBLIC_COLUMNS}"
)

#: A connection that holds NO secret (WS-54 GH-3, the GitHub App). The App's
#: key is the operator's (D56), so the customer row keeps no blob at all.
#: ``credentials_encrypted`` is set to NULL, so a token row that becomes an
#: App row loses its token in the same statement.
_UPSERT_NO_SECRET_SQL = (
    "INSERT INTO integration_connections (organization_id, provider, "
    "owning_app, scope_kind, member_email, status, provider_meta, "
    "credentials_encrypted, scopes, connected_by, last_error, created_at, "
    "updated_at) VALUES (CAST(:org AS uuid), :provider, :owning_app, "
    ":scope_kind, :member_email, 'connected', CAST(:provider_meta AS jsonb), "
    "NULL, :scopes, :connected_by, NULL, now(), now()) "
    "ON CONFLICT (organization_id, provider, owning_app, scope_kind, "
    "(COALESCE(member_email, '')), account_key) DO UPDATE SET status = 'connected', "
    "provider_meta = EXCLUDED.provider_meta, credentials_encrypted = NULL, "
    "scopes = EXCLUDED.scopes, connected_by = EXCLUDED.connected_by, "
    "last_error = NULL, consent_id = gen_random_uuid(), updated_at = now() "
    f"RETURNING {_PUBLIC_COLUMNS}"
)

#: Set the status and ``last_error`` of one row, for a provider event (the
#: GitHub App uninstall, suspend and unsuspend, GH-4). ``disconnected`` also
#: drops the blob, as :func:`disconnect` does.
_SET_STATUS_SQL = (
    "UPDATE integration_connections SET status = :status, last_error = :code, "
    "credentials_encrypted = CASE WHEN :status = 'disconnected' THEN NULL "
    "ELSE credentials_encrypted END, updated_at = now() "
    "WHERE id = CAST(:id AS uuid) AND organization_id = CAST(:org AS uuid) "
    f"RETURNING {_PUBLIC_COLUMNS}"
)

_UPDATE_TOKENS_SQL = (
    "UPDATE integration_connections SET credentials_encrypted = :blob, "
    "provider_meta = provider_meta || CAST(:provider_meta AS jsonb), "
    "updated_at = now() "
    "WHERE id = CAST(:id AS uuid) AND organization_id = CAST(:org AS uuid) "
    "AND status <> 'disconnected'"
)

_MERGE_META_SQL = (
    "UPDATE integration_connections SET "
    "provider_meta = provider_meta || CAST(:extra AS jsonb), updated_at = now() "
    "WHERE id = CAST(:id AS uuid) AND organization_id = CAST(:org AS uuid) "
    "AND status <> 'disconnected'"
)

#: Merge keys into ``provider_meta`` of one row, found by its key, under any
#: status. For a family such as MCP, where a disabled row is still the admin's
#: (H-300).
_MERGE_META_BY_KEY_SQL = (
    "UPDATE integration_connections SET "
    "provider_meta = provider_meta || CAST(:extra AS jsonb), updated_at = now() "
    f"WHERE {_KEY_WHERE} RETURNING {_PUBLIC_COLUMNS}"
)

_NEEDS_RECONNECT_SQL = (
    "UPDATE integration_connections SET status = 'needs_reconnect', "
    "last_error = :code, updated_at = now() "
    "WHERE id = CAST(:id AS uuid) AND organization_id = CAST(:org AS uuid) "
    "AND status <> 'disconnected' "
    f"RETURNING {_PUBLIC_COLUMNS}"
)

_NEEDS_RESET_SQL = (
    "UPDATE integration_connections SET status = 'needs_reset', "
    "last_error = :code, updated_at = now() "
    "WHERE id = CAST(:id AS uuid) AND organization_id = CAST(:org AS uuid) "
    f"RETURNING {_PUBLIC_COLUMNS}"
)

_FORGET_ACCOUNT_SQL = (
    "UPDATE integration_connections SET provider_meta = provider_meta - 'account_id', "
    "updated_at = now() "
    "WHERE id = CAST(:id AS uuid) AND organization_id = CAST(:org AS uuid)"
)

_MARK_SYNCED_SQL = (
    "UPDATE integration_connections SET last_sync_at = now() "
    "WHERE id = CAST(:id AS uuid) AND organization_id = CAST(:org AS uuid) "
    "AND status <> 'disconnected'"
)

#: LNK-3b (D9): the time of the last poll of a local connector, which the
#: gateway reads from the health key. The status stays as it is.
_MARK_SYNCED_AT_SQL = (
    "UPDATE integration_connections SET last_sync_at = :at "
    "WHERE id = CAST(:id AS uuid) AND organization_id = CAST(:org AS uuid) "
    "AND status <> 'disconnected'"
)

#: What the sync learned about the account. A new consent or a disconnect drops
#: it, because the next connection may be another Zoho org (CRM-Q1 review).
_DISCOVERED_KEYS = ("domain_name", "edition", "tabs")

#: A new consent drops the profile, unless the caller confirmed that it is the
#: same account (CRM-Q10). A disconnect keeps it (CRM-X0): the next consent
#: compares its account with the profile's, and a different account gets
#: ``needs_reset`` (``routes/crm/connection.py``).

_DROP_PROFILES_SQL = (
    "DELETE FROM crm_source_profiles WHERE connection_id = CAST(:id AS uuid) "
    "AND organization_id = CAST(:org AS uuid)"
)

#: CRM-Q10: a consent to the SAME account keeps the profile, and so the edition
#: budget, but marks it stale. Each row moves back by the same span, so the
#: newest version stays the newest. 7 days is far past the 24 hours of
#: ``engine.DISCOVERY_EVERY``, so the next run discovers with the new scopes.
_STALE_PROFILES_SQL = (
    "UPDATE crm_source_profiles SET fetched_at = fetched_at - interval '7 days' "
    "WHERE connection_id = CAST(:id AS uuid) "
    "AND organization_id = CAST(:org AS uuid)"
)

#: The CRM disconnect. It also strips the keys that the CRM sync discovered
#: (:data:`_DISCOVERED_KEYS`), because the next consent may be another Zoho org.
_DISCONNECT_SQL = (
    "UPDATE integration_connections SET status = 'disconnected', "
    "provider_meta = provider_meta - 'domain_name' - 'edition' - 'tabs', "
    "credentials_encrypted = NULL, last_error = NULL, updated_at = now() "
    "WHERE id = CAST(:id AS uuid) AND organization_id = CAST(:org AS uuid) "
    f"AND owning_app = '{CRM_OWNING_APP}' "
    f"RETURNING {_PUBLIC_COLUMNS}"
)

#: The disconnect of every other app (WS-61 KC-1a). It deletes the blob and
#: keeps ``provider_meta`` as it is: the CRM keys mean nothing there, and the
#: Knowledge Drive row keeps ``account_email`` for the shared-grant check.
_DISCONNECT_OTHER_SQL = (
    "UPDATE integration_connections SET status = 'disconnected', "
    "credentials_encrypted = NULL, last_error = NULL, updated_at = now() "
    "WHERE id = CAST(:id AS uuid) AND organization_id = CAST(:org AS uuid) "
    f"AND owning_app <> '{CRM_OWNING_APP}' "
    f"RETURNING {_PUBLIC_COLUMNS}"
)

# ── The static-header shape (WS-54 IN-4, MCP servers) ──────────────────────
#
# A provider such as an MCP server has no token to refresh. It has a map of
# static HTTP headers, and a header value is a credential. So the blob holds
# ``{"headers": {...}}``. One family of connections shares a provider prefix
# (``mcp:<name>``), because the unique index includes the provider.

#: Each row of one provider family. ``left()`` and not ``LIKE``, so a ``_`` or
#: a ``%`` in the prefix is never a wildcard.
_LIST_PREFIX_SQL = (
    f"SELECT {_PUBLIC_COLUMNS} FROM integration_connections "
    "WHERE organization_id = CAST(:org AS uuid) AND owning_app = :owning_app "
    "AND scope_kind = :scope_kind AND COALESCE(member_email, '') = :member "
    "AND left(provider, length(CAST(:prefix AS text))) = CAST(:prefix AS text) "
    "ORDER BY created_at, provider"
)

#: The blob of each row of one provider family, by provider. Any status: a
#: disabled MCP server keeps its headers, so a test of it still sends them.
#: A row that an OAuth consent wrote (IN-8a, ``provider_meta.auth = 'oauth'``)
#: holds the token shape, not a header map, so this read leaves it out.
_BLOBS_PREFIX_SQL = (
    "SELECT provider, credentials_encrypted FROM integration_connections "
    "WHERE organization_id = CAST(:org AS uuid) AND owning_app = :owning_app "
    "AND scope_kind = :scope_kind AND COALESCE(member_email, '') = :member "
    "AND left(provider, length(CAST(:prefix AS text))) = CAST(:prefix AS text) "
    "AND COALESCE(provider_meta->>'auth', '') <> 'oauth'"
)

#: INT-SEC-1: the blob of each row of one provider family, in either shape,
#: with its kind, in ONE statement (:func:`load_blobs_by_prefix`). Release 2
#: (F2): one read gives the headers and the URL of a row from one blob.
_ALL_BLOBS_PREFIX_SQL = (
    "SELECT provider, credentials_encrypted, provider_meta, "
    "COALESCE(provider_meta->>'auth', '') = 'oauth' AS oauth "
    "FROM integration_connections "
    "WHERE organization_id = CAST(:org AS uuid) AND owning_app = :owning_app "
    "AND scope_kind = :scope_kind AND COALESCE(member_email, '') = :member "
    "AND left(provider, length(CAST(:prefix AS text))) = CAST(:prefix AS text)"
)

#: INT-SEC-1 release 2: the backfill writes a new blob, and nothing else. The
#: status, the meta, ``consent_id`` and ``updated_at`` stay, so a consent and
#: an answer cache stay as they were.
_RESEAL_SQL = (
    "UPDATE integration_connections SET credentials_encrypted = :blob "
    "WHERE id = CAST(:id AS uuid) AND organization_id = CAST(:org AS uuid)"
)

#: INT-SEC-1 release 2, the strip: the mask-only meta, and the blob when the
#: strip seals the OAuth resource. ``updated_at`` stays, as for the reseal.
_STRIP_SQL = (
    "UPDATE integration_connections SET provider_meta = CAST(:meta AS jsonb), "
    "credentials_encrypted = COALESCE(CAST(:blob AS text), credentials_encrypted) "
    "WHERE id = CAST(:id AS uuid) AND organization_id = CAST(:org AS uuid)"
)

#: INT-SEC-1: the blob of one row, under any status, for its sealed server URL
#: only (:func:`load_sealed_url`).
_SEALED_URL_SQL = f"SELECT credentials_encrypted FROM integration_connections WHERE {_KEY_WHERE}"

# ── The OAuth shape on a static-header row (WS-54 IN-8a, MCP OAuth) ─────────
#
# An MCP server that needs a consent keeps its registry row. The consent
# replaces the header blob with the token shape, and it MERGES the public
# facts into ``provider_meta``, so the url, the label and the H-300 switch of
# the row stay. The row is read with ``FOR UPDATE``, so two callbacks at one
# time each see the token that the other one replaced.

#: ``provider_meta.auth`` of a row whose blob holds OAuth tokens.
AUTH_OAUTH = "oauth"

_LOCK_ROW_SQL = (
    f"SELECT {_PUBLIC_COLUMNS}, credentials_encrypted FROM integration_connections "
    f"WHERE {_KEY_WHERE} FOR UPDATE"
)

#: A disabled MCP server stays disabled: its status is the admin's switch.
_ATTACH_OAUTH_SQL = (
    "UPDATE integration_connections SET credentials_encrypted = :blob, "
    "provider_meta = provider_meta || CAST(:provider_meta AS jsonb), "
    "scopes = :scopes, connected_by = :connected_by, last_error = NULL, "
    "status = CASE WHEN status = 'disconnected' THEN 'disconnected' "
    "ELSE 'connected' END, consent_id = gen_random_uuid(), updated_at = now() "
    "WHERE id = CAST(:id AS uuid) AND organization_id = CAST(:org AS uuid) "
    f"RETURNING {_PUBLIC_COLUMNS}"
)

#: A re-register of an OAuth row (review of #931, P2 1). The public keys
#: merge in, the blob and ``auth`` stay. *enabled* false disables the row.
#: True enables a disabled row and keeps any other status, such as
#: ``needs_reconnect``.
_UPDATE_OAUTH_PUBLIC_SQL = (
    "UPDATE integration_connections SET "
    "provider_meta = provider_meta || CAST(:extra AS jsonb), "
    "status = CASE WHEN NOT :enabled THEN 'disconnected' "
    "WHEN status = 'disconnected' THEN 'connected' ELSE status END, "
    "updated_at = now() "
    "WHERE id = CAST(:id AS uuid) AND organization_id = CAST(:org AS uuid) "
    f"RETURNING {_PUBLIC_COLUMNS}"
)

#: INT-SEC-1: :data:`_UPDATE_OAUTH_PUBLIC_SQL` that also writes the blob, for a
#: register that seals the server URL beside the tokens. The tokens in the new
#: blob are the tokens that the row lock read, so a token, the consent and
#: ``auth`` stay.
_UPDATE_OAUTH_PUBLIC_SEAL_SQL = _UPDATE_OAUTH_PUBLIC_SQL.replace(
    "UPDATE integration_connections SET ",
    "UPDATE integration_connections SET credentials_encrypted = :blob, ", 1)

_UPSERT_HEADERS_SQL = (
    "INSERT INTO integration_connections (organization_id, provider, "
    "owning_app, scope_kind, member_email, status, provider_meta, "
    "credentials_encrypted, connected_by, last_error, created_at, updated_at) "
    "VALUES (CAST(:org AS uuid), :provider, :owning_app, :scope_kind, "
    ":member_email, :status, CAST(:provider_meta AS jsonb), :blob, "
    ":connected_by, NULL, now(), now()) "
    "ON CONFLICT (organization_id, provider, owning_app, scope_kind, "
    "(COALESCE(member_email, '')), account_key) DO {conflict} "
    f"RETURNING {_PUBLIC_COLUMNS}"
)

_HEADERS_REPLACE = (
    "UPDATE SET status = EXCLUDED.status, "
    "provider_meta = EXCLUDED.provider_meta, "
    "credentials_encrypted = EXCLUDED.credentials_encrypted, "
    "connected_by = EXCLUDED.connected_by, last_error = NULL, "
    "consent_id = gen_random_uuid(), updated_at = now()"
)

#: It returns the public columns of the row that went (WS-STU I10a-1), so the
#: break hook reads the org, the provider and the scope from the row.
_DELETE_SQL = (
    f"DELETE FROM integration_connections WHERE {_KEY_WHERE} RETURNING {_PUBLIC_COLUMNS}"
)

#: WS-STU I1d. True for each row EXCEPT an ``mcp:`` row that no sign-in and no
#: passing Test proved: no ``auth = 'oauth'``, ``keyless = true`` (``mcp.save``
#: writes it for an empty header map), and no ``last_test.ok = true``. Each term
#: is NOT NULL, so a row with no such key keeps the rule of before. The two
#: reads of the met set (:data:`_MET_SQL`, :data:`_ORG_ACCOUNT_SQL`) append it,
#: and nothing else reads it. Neither read has a column alias.
_MCP_PROVEN_SQL = (
    "NOT (provider LIKE 'mcp:%' "
    f"AND COALESCE(provider_meta->>'auth', '') <> '{AUTH_OAUTH}' "
    "AND (provider_meta->'keyless') IS NOT DISTINCT FROM CAST('true' AS jsonb) "
    "AND (provider_meta->'last_test'->'ok') IS DISTINCT FROM CAST('true' AS jsonb))"
)

#: The providers that one member may use now (WS-STU I1a, split by I9a): each
#: ``connected`` org row, and each ``connected`` member row of that member.
#: The row of another member never counts. It reads the provider, the kind and
#: the granted ``scopes`` of the row (WS-STU I9b-1), and the ``id`` and the
#: ``consent_id`` of the row (WS-STU I9b-2), never the blob.
_MET_SQL = (
    "SELECT provider, scope_kind, scopes, CAST(id AS text), CAST(consent_id AS text) "
    "FROM integration_connections "
    f"WHERE organization_id = CAST(:org AS uuid) AND status = '{STATUS_CONNECTED}' "
    f"AND (scope_kind = '{SCOPE_ORG}' OR (scope_kind = '{SCOPE_MEMBER}' "
    "AND member_email = :member)) "
    f"AND {_MCP_PROVEN_SQL}"
)

#: WS-STU I10a-2b. The ``connected_by`` of each ORG row of a set of providers
#: that is not ``connected``. A member row never counts, so a member row never
#: tells its member that an org account exists. It reads no blob.
_BROKEN_BY_SQL = (
    "SELECT provider, connected_by FROM integration_connections "
    f"WHERE organization_id = CAST(:org AS uuid) AND scope_kind = '{SCOPE_ORG}' "
    f"AND status <> '{STATUS_CONNECTED}' "
    "AND provider = ANY(CAST(:providers AS text[]))"
)

#: WS-STU I10c-1. The providers of the member's OWN member rows of a set of
#: providers that are not ``connected``. An org row never counts, so the answer
#: never tells a skill user that the org holds an account (I9b-1). It reads no
#: blob.
_OWN_BROKEN_SQL = (
    "SELECT DISTINCT provider FROM integration_connections "
    f"WHERE organization_id = CAST(:org AS uuid) AND scope_kind = '{SCOPE_MEMBER}' "
    f"AND member_email = :member AND status <> '{STATUS_CONNECTED}' "
    "AND provider = ANY(CAST(:providers AS text[]))"
)

#: WS-STU CONN-2. The connected org rows of many providers, for an approver.
#: The one value that it reads from the meta is the kind of sign-in.
_ORG_ACCOUNTS_SQL = (
    "SELECT provider, CAST(id AS text), CAST(consent_id AS text), connected_by, "
    "provider_meta->>'auth' FROM integration_connections "
    "WHERE organization_id = CAST(:org AS uuid) AND provider = ANY(CAST(:providers AS text[])) "
    f"AND scope_kind = '{SCOPE_ORG}' AND status = '{STATUS_CONNECTED}' "
    f"AND {_MCP_PROVEN_SQL} ORDER BY created_at, id"
)
#: WS-STU I9b-2. One ``connected`` ORG row of one provider, by its id, for the
#: approval of its account. It reads the id, the ``consent_id`` and the
#: ``scopes`` of the row, never the blob. ``FOR KEY SHARE`` holds the row, so a
#: delete waits until the approval commits.
_ORG_ACCOUNT_SQL = (
    "SELECT CAST(id AS text), CAST(consent_id AS text), scopes FROM integration_connections "
    "WHERE organization_id = CAST(:org AS uuid) AND id = CAST(:id AS uuid) "
    f"AND provider = :provider AND scope_kind = '{SCOPE_ORG}' "
    f"AND status = '{STATUS_CONNECTED}' AND {_MCP_PROVEN_SQL} FOR KEY SHARE"
)

#: The table that holds the connection of an owning app OUTSIDE this
#: registry (WS-STU I8a): a mailbox is a row of ``email_accounts``, and a
#: WhatsApp number a row of ``wa_accounts``.
_OUTSIDE_APPS: dict[str, str] = {"email": "email_accounts", "whatsapp": "wa_accounts"}
#: The table of a key that the console stores (``signin: key`` and owning app
#: ``console`` in the connector list). The key flow of Studio is I8e.
_KEY_TABLE = "provider_keys"


def _outside_registry() -> dict[str, str]:
    """Each provider of the connector list (IN-11) whose connection lives
    outside this registry, with the table that holds it. It is computed from
    the list, so a new row of an owning app above, or a new key of the console,
    joins it with no second list."""
    from acb_common.connector_list import connector_rows

    out: dict[str, str] = {}
    for row in connector_rows():
        if row["owning_app"] in _OUTSIDE_APPS:
            out[row["id"]] = _OUTSIDE_APPS[row["owning_app"]]
        elif row["signin"] == "key" and row["owning_app"] == "console":
            out[row["id"]] = _KEY_TABLE
    return out


#: The providers that :func:`met_providers` never meets, each with its table
#: (WS-STU I8a). Studio shows such a name as blocked and offers no Connect,
#: because the action door refuses each action of the app while it names one.
#: ⚠️ The set is computed. When I9 or IN-3 makes a ``_MET*`` statement read
#: one of these tables, change the rule in :func:`_outside_registry` in the
#: same change. ``test_studio_connect_in_place.py`` fails while the two
#: disagree, and when a listed provider has neither a registry writer nor an
#: entry here.
OUTSIDE_REGISTRY: dict[str, str] = _outside_registry()


@dataclass(frozen=True)
class Connection:
    """One registry row, with no blob."""

    id: str
    organization_id: str
    provider: str
    owning_app: str
    scope_kind: str
    member_email: str | None
    status: str
    provider_meta: dict[str, Any]
    scopes: tuple[str, ...]
    connected_by: str | None
    last_sync_at: datetime | None
    last_error: str | None
    created_at: datetime | None
    updated_at: datetime | None
    #: WS-STU I9b-2: the consent of the row. Each connect writes a new one. It
    #: is not a secret. An admin reads it to approve this account for an app.
    consent_id: str | None = None


def same_account(row: Connection | None, connection_id: Any, consent_id: Any) -> bool:
    """True when *row* is the account that an admin approved (WS-STU CONN-3): the same row
    and the same consent. A reconnect keeps the id of a row and writes a new consent, so the
    id alone names no account. An empty id on either side never matches (fail closed)."""
    if row is None:
        return False
    held = (str(row.id or ""), str(row.consent_id or ""))
    return all(held) and held == (str(connection_id or ""), str(consent_id or ""))


def _connection(row: Any) -> Connection:
    meta = row.provider_meta
    if isinstance(meta, str):
        meta = json.loads(meta)
    return Connection(
        id=str(row.id),
        organization_id=str(row.organization_id),
        provider=row.provider,
        owning_app=row.owning_app,
        scope_kind=row.scope_kind,
        member_email=row.member_email,
        status=row.status,
        provider_meta=dict(meta or {}),
        scopes=tuple(row.scopes or ()),
        connected_by=row.connected_by,
        last_sync_at=row.last_sync_at,
        last_error=row.last_error,
        created_at=row.created_at,
        updated_at=row.updated_at,
        consent_id=_text_or_none(getattr(row, "consent_id", None)),
    )


def _text_or_none(value: Any) -> str | None:
    return None if value is None else str(value)


async def _clear_asks(db: Any, conn: Connection | None) -> None:
    """Delete the asks of members for the provider of *conn* (WS-STU I8b-1a,
    ``ai_studio.md`` §8.2).

    It acts only when the row that the writer's statement returned is
    ``connected`` at org scope. A member row never clears an org ask, and a
    row that stays ``disconnected`` or ``needs_reconnect`` clears nothing.
    While ``STUDIO_CONNECTION_GATE_ORGS`` does not hold the org, it sends no
    SQL. The delete runs in a savepoint: a caught error aborts the
    transaction of the writer (H-249), so the savepoint keeps the connect, and
    the log names the class only. ``attention`` is imported here, as
    :func:`_outside_registry` imports the connector list, so the store has no
    import cycle."""
    if conn is None or conn.status != STATUS_CONNECTED or conn.scope_kind != SCOPE_ORG:
        return
    if not connection_gate_on(conn.organization_id):
        return
    from gateway.connections import attention

    try:
        async with db.begin_nested():
            await attention.clear_on_connect(db, conn.organization_id, conn.provider)
    except Exception as exc:  # the class only: a DB message can echo a value
        _log.warning("connections.ask_clear_failed", error=type(exc).__name__)


async def _on_break(db: Any, conn: Connection | None, *, removed: bool = False) -> None:
    """Write the ``broken`` row of the provider of *conn* (WS-STU I10a-1,
    ``ai_studio.md`` §8.1 rule 8).

    It acts only when the row that the writer's statement returned is at org
    scope, and is not ``connected`` or went (*removed*). A member row waits
    for a later slice. While ``STUDIO_CONNECTION_GATE_ORGS`` does not hold
    the org of the row, it sends no SQL. ``attention.on_break`` writes the
    row only when no ``connected`` org row of the provider is left and a live
    org install names it. The write runs in a savepoint, as
    :func:`_clear_asks` does: a failure never fails the write of the
    connection, which is the act of the member, and the log names the class
    only."""
    if conn is None or conn.scope_kind != SCOPE_ORG:
        return
    if conn.status == STATUS_CONNECTED and not removed:
        return
    if not connection_gate_on(conn.organization_id):
        return
    from gateway.connections import attention

    try:
        async with db.begin_nested():
            await attention.on_break(db, conn.organization_id, conn.provider)
    except Exception as exc:  # the class only: a DB message can echo a value
        _log.warning("connections.break_write_failed", error=type(exc).__name__)


#: The providers whose rows can be the source of a dataset (datasets.md §4).
_DATA_SET_PROVIDERS = ("api:", "mcp:")


async def _drop_data_sets(db: Any, conn: Connection | None, *, removed: bool = False) -> None:
    """Delete the datasets of *conn* when it reads ``disconnected``, or when
    a caller says that the row went (*removed*) (WS-DATA DATA-2a,
    ``datasets.md`` §5.4).

    It acts only for a provider of :data:`_DATA_SET_PROVIDERS`, and it reads
    no flag, so a set never outlives the grant of its source. The delete runs
    in a savepoint, as :func:`_on_break` does: a failure never fails the
    disconnect, which is the act of the member. A set left by a failure is
    still not readable, because its row is not served, and the sweep deletes
    it at its expiry. ``datasets.store`` is imported here, so the store has no
    import cycle."""
    if conn is None or not conn.provider.startswith(_DATA_SET_PROVIDERS):
        return
    if not removed and conn.status != STATUS_DISCONNECTED:
        return
    from gateway.datasets import store as datasets

    try:
        async with db.begin_nested():
            await datasets.delete_for_connection(db, conn.organization_id, conn.id)
    except Exception as exc:  # the class only: a DB message can echo a value
        _log.warning("connections.data_set_delete_failed", error=type(exc).__name__)


def _key(
    org: str, provider: str, owning_app: str, scope_kind: str, member_email: str | None,
    account_key: str = "",
) -> dict[str, Any]:
    if scope_kind not in (SCOPE_ORG, SCOPE_MEMBER):
        raise ValueError("scope_kind is 'org' or 'member'")
    member = (member_email or "").strip().lower()
    if (scope_kind == SCOPE_MEMBER) != bool(member):
        raise ValueError("a member connection names a member, an org connection does not")
    return {
        "org": str(uuid.UUID(str(org))),
        "provider": provider,
        "owning_app": owning_app,
        "scope_kind": scope_kind,
        "member": member,
        "account_key": account_key,
    }


# ── The blob ────────────────────────────────────────────────────────────────


def _keys() -> Any:
    """The one key seam (``ACB_MASTER_KEY``). The blob has no tenant key."""
    return get_key_store()


def legacy_keys() -> Any:
    """The per-org key store, for a migration that moves an old ``provider_keys`` row.

    WS-54 IN-7 reads the old ``github:token`` row through it once, then deletes
    it. Going through this module adds no new key store call site.
    """
    return _keys()


def _seal(credential: SourceCredential) -> str:
    """The token shape. ``client_secret`` (IN-8a) is written only when it is
    set, so a Zoho or GitHub blob keeps its shape."""
    sealed: dict[str, Any] = {
        "access_token": credential.access_token,
        "refresh_token": credential.refresh_token,
        "expires_at": credential.expires_at.isoformat(),
        "scopes": list(credential.scopes),
        "provider_meta": dict(credential.provider_meta),
    }
    if credential.client_secret:
        sealed["client_secret"] = credential.client_secret
    if credential.issued_at is not None:  # IN-8b: only an MCP OAuth blob
        sealed["issued_at"] = credential.issued_at.isoformat()
    if credential.server_url:  # INT-SEC-1: only an MCP OAuth blob of a listed org
        sealed[SEALED_URL_KEY] = credential.server_url
    if credential.resource_url:  # INT-SEC-1 release 2: the same
        sealed[SEALED_RESOURCE_KEY] = credential.resource_url
    return _keys().encrypt(json.dumps(sealed, separators=(",", ":")))


def _unseal(blob: str) -> SourceCredential:
    """Open the blob, or raise :class:`Undecryptable` with no cause attached.

    ``from None`` drops the cause, so no trace can carry the blob or a token.

    ⚠️ The key store is fetched OUTSIDE the ``try``. A missing or wrong
    ``ACB_MASTER_KEY`` setting is an operator fault that a restart repairs. It
    must fail loud and write nothing. If it became ``Undecryptable``, every
    org would be marked ``needs_reconnect`` for good (CRM-Z2 re-review P1).
    Only a blob that this key cannot open is ``Undecryptable``.
    """
    keys = _keys()
    try:
        data = json.loads(keys.decrypt(blob))
        return SourceCredential(
            access_token=str(data["access_token"]),
            refresh_token=str(data["refresh_token"]),
            expires_at=datetime.fromisoformat(data["expires_at"]),
            scopes=tuple(data.get("scopes") or ()),
            provider_meta={
                str(k): str(v) for k, v in (data.get("provider_meta") or {}).items()
            },
            client_secret=str(data.get("client_secret") or ""),
            issued_at=(datetime.fromisoformat(data["issued_at"])
                       if data.get("issued_at") else None),
            server_url=_url_of(data),
            resource_url=_url_of(data, SEALED_RESOURCE_KEY),
        )
    # ValueError covers binascii.Error, UnicodeDecodeError and a bad JSON.
    except (InvalidToken, ValueError, KeyError, TypeError) as exc:
        raise Undecryptable(type(exc).__name__) from None


def _clean_headers(headers: dict[str, Any] | None) -> dict[str, str]:
    return {str(k): str(v) for k, v in (headers or {}).items()}


#: INT-SEC-1 release 1 (task 4722): the key of the full server URL of an MCP
#: row inside its sealed blob, in either shape.
SEALED_URL_KEY = "url"
#: INT-SEC-1 release 2 (task 5356): the key of the full OAuth ``resource`` of
#: an MCP row inside its token blob (``SourceCredential.resource_url``).
SEALED_RESOURCE_KEY = "resource"
#: INT-SEC-1 release 2: the key of ``provider_meta`` that says the meta holds
#: only the mask of the URL, and the blob is the one place of the full URL.
#: Only a real ``true`` counts.
URL_SEALED_KEY = "url_sealed"


def _url_of(data: Any, key: str = SEALED_URL_KEY) -> str:
    """The sealed server URL (or *key*) of an opened blob, or empty. A value
    that is not text counts as none, so a reader falls back to the meta."""
    value = data.get(key) if isinstance(data, dict) else None
    return value if isinstance(value, str) else ""


def _seal_headers(headers: dict[str, Any] | None, url: str = "") -> str:
    """The second sealed shape: a static header map, ``{"headers": {...}}``.

    An empty map is sealed too, so every row of the family holds a blob.
    The plain columns do not say how many headers a server has, with one
    exception: ``mcp.save`` writes ``provider_meta.keyless`` for an empty map
    (WS-STU I1d). No API answer copies that key.

    INT-SEC-1: a non-empty *url* goes in beside the map, under
    :data:`SEALED_URL_KEY`. An empty one adds no key, so the blob is the shape
    of before.
    """
    body: dict[str, Any] = {"headers": _clean_headers(headers)}
    if url:
        body[SEALED_URL_KEY] = str(url)
    plain = json.dumps(body, separators=(",", ":"))
    return _keys().encrypt(plain)


def _sealed_url(blob: str | None, *, warn: bool = False) -> str:
    """The sealed server URL of *blob*, in either shape, or empty.

    No blob, a blob with no URL, and a blob that does not open all give an
    empty string, so the reader falls back to ``provider_meta.url``. The key
    store is fetched outside the ``try``, for the reason that :func:`_unseal`
    gives. Nothing else of the blob leaves this function.

    INT-SEC-1 release 2 (P3): on a read of many rows, a blob that does not
    open logs at debug only, and the reader logs one count. A read of ONE
    row passes *warn*, so the fault logs one warning, with the class only."""
    if not blob:
        return ""
    keys = _keys()
    try:
        return _url_of(json.loads(keys.decrypt(blob)))
    except (InvalidToken, ValueError, TypeError) as exc:
        if warn:
            _log.warning("connection blob does not open for its url (%s)",
                         type(exc).__name__)
        else:
            _log.debug("connection blob does not open for its url (%s)", type(exc).__name__)
        return ""


def _unseal_headers(blob: str) -> dict[str, str]:
    """Open a header blob, or raise :class:`Undecryptable` with no cause.

    The key store is fetched outside the ``try``, for the reason that
    :func:`_unseal` gives. A token blob is not a header blob: it is refused.
    """
    keys = _keys()
    try:
        data = json.loads(keys.decrypt(blob))
        headers = data["headers"]
        if not isinstance(headers, dict):
            raise TypeError("headers")
        return _clean_headers(headers)
    except (InvalidToken, ValueError, KeyError, TypeError) as exc:
        raise Undecryptable(type(exc).__name__) from None


# ── Reads ───────────────────────────────────────────────────────────────────


async def get(
    db: Any,
    org: str,
    provider: str,
    owning_app: str,
    *,
    scope_kind: str = SCOPE_ORG,
    member_email: str | None = None,
    account_key: str = "",
) -> Connection | None:
    """The connection row, or ``None``. It carries no blob."""
    params = _key(org, provider, owning_app, scope_kind, member_email, account_key)
    row = (await db.execute(text(_GET_SQL), params)).first()
    return _connection(row) if row is not None else None


async def get_many(
    db: Any, org: str, providers: list[str], owning_app: str,
) -> dict[str, Connection]:
    """The org-scope rows of *providers* in ONE query, by provider. A
    provider with no row is absent. The same rows as :func:`get`. No query
    runs for an empty list."""
    if not providers:
        return {}
    params = {"org": str(uuid.UUID(str(org))), "owning_app": owning_app,
              "providers": sorted(set(providers))}
    rows = (await db.execute(text(_GET_MANY_SQL), params)).fetchall()
    return {r.provider: _connection(r) for r in rows}


def connected_acts_sql(bound_org: str) -> str:
    """Who connected a tool, and when, for the usage totals (USG-2). No name of a tool.

    ``bound_org`` is the SQL of the bound organization, never a value.
    """
    return ("SELECT CAST(NULL AS uuid), connected_by, created_at FROM integration_connections "
            f"WHERE organization_id = {bound_org}")


async def list_all(db: Any, org: str) -> list[Connection]:
    """Every connection row of *org*, with no blob (the Integrations console)."""
    org = str(uuid.UUID(str(org)))
    rows = (await db.execute(text(_LIST_SQL), {"org": org})).fetchall()
    return [_connection(r) for r in rows]


def _granted(raw: Any) -> frozenset[str]:
    """The scopes of one row, as a set of the exact strings. A NULL gives the
    empty set. No folding of case and no trimming (I9b-1)."""
    return frozenset(str(x) for x in (raw or ()))


def _by_provider(found: list[tuple[str, frozenset[str]]]) -> dict[str, tuple[frozenset[str], ...]]:
    """Each provider with the scope set of EACH of its rows, never merged: a
    need with scopes is met only when ONE row holds all of them."""
    out: dict[str, list[frozenset[str]]] = {}
    for provider, scopes in found:
        if scopes not in out.setdefault(provider, []):
            out[provider].append(scopes)
    return {p: tuple(v) for p, v in out.items()}


@dataclass(frozen=True)
class OrgAccount:
    """One ``connected`` org row as the account rule reads it (WS-STU I9b-2):
    its id, its ``consent_id`` and its granted scopes. It holds no blob."""

    id: str
    consent_id: str | None
    scopes: frozenset[str]


def _org_rows(found: list[tuple[str, OrgAccount]]) -> dict[str, tuple[OrgAccount, ...]]:
    """Each provider with EACH of its org rows, never merged."""
    out: dict[str, list[OrgAccount]] = {}
    for provider, row in found:
        out.setdefault(provider, []).append(row)
    return {p: tuple(v) for p, v in out.items()}


async def met_providers(
    db: Any, org: str, member: str,
) -> tuple[dict[str, tuple[OrgAccount, ...]], dict[str, tuple[frozenset[str], ...]]]:
    """The providers that *member* may use now in *org*, as
    ``(org_met, member_met)`` (WS-STU I1a, split by I9a, scopes by I9b-1, the
    account by I9b-2).

    ``member_met`` holds a provider as key, and as value the granted scope set
    of EACH ``connected`` member row of *member* itself (a tuple of frozensets,
    one for each row). ``org_met`` holds a provider as key, and as value an
    :class:`OrgAccount` for EACH ``connected`` org row: its id, its
    ``consent_id`` and its scopes. An org need is met only by the row that an
    admin approved (``package_host/resolve.need_reason``), so the rule needs
    the id. The rows are never merged: a need with scopes is met only when one
    row holds all of them, so no union appears that no single account has. The
    member row of another member never counts, and ``needs_reconnect``,
    ``needs_reset`` and ``disconnected`` never count. WS-STU I1d: an ``mcp:``
    row with no header that no sign-in and no passing Test proved never counts
    (:data:`_MCP_PROVEN_SQL`). The two maps stay apart,
    because a need that asks for the member's own account is never met by an
    org row, and an org need is never met by a member row. It reads the
    ``provider``, ``scope_kind``, ``scopes``, ``id`` and ``consent_id``
    columns only, never the blob.

    The registry holds ``mcp:<server>``, ``zoho``, ``github``,
    ``google_calendar``, ``outlook_calendar`` and ``google_drive``. A mailbox
    lives in ``email_accounts``, so ``mailbox`` is never met here (I9 adds
    it). A key of the console lives in ``provider_keys`` (I8e).
    :data:`OUTSIDE_REGISTRY` names each such provider.
    ``package_host/resolve.met_connections`` is the one caller.
    """
    who = (member or "").strip().lower()
    params = {"org": str(uuid.UUID(str(org))), "member": who}
    rows = (await db.execute(text(_MET_SQL), params)).all()
    org_rows = [(str(r[0]), OrgAccount(id=str(r[3]), consent_id=None if r[4] is None else str(r[4]),
                                       scopes=_granted(r[2])))
                for r in rows if r[1] == SCOPE_ORG]
    # An empty member never matches a member row: the CHECK allows
    # ``member_email = ''``, so the SQL alone would let it match.
    return (_org_rows(org_rows),
            _by_provider([(str(r[0]), _granted(r[2])) for r in rows
                          if r[1] == SCOPE_MEMBER and who]))


async def broken_by(db: Any, org: str, providers: Iterable[str]) -> frozenset[tuple[str, str]]:
    """The ``(provider, member)`` pairs of *providers* in *org*: the
    ``connected_by`` of each org row of the provider that is not ``connected``
    (WS-STU I10a-2b).

    The member is in lower case, with no space at the ends. A NULL, an empty
    value and a value that is not an address (a sentinel such as
    ``migrated-from-provider-keys``) give no pair. A member row never counts.
    An empty *providers* sends no statement. It reads no blob.
    ``attention.break_audience`` is the one caller, in a session that it opened
    with ``tenant_session(org)``."""
    wanted = sorted({str(p) for p in providers})
    if not wanted:
        return frozenset()
    rows = (await db.execute(text(_BROKEN_BY_SQL), {
        "org": str(uuid.UUID(str(org))), "providers": wanted})).all()
    out: set[tuple[str, str]] = set()
    for row in rows:
        who = str(row[1] or "").strip().lower()
        if "@" in who:
            out.add((str(row[0]), who))
    return frozenset(out)


async def own_broken_providers(db: Any, org: str, member: str,
                               providers: Iterable[str]) -> frozenset[str]:
    """The providers of *providers* for which *member* holds an OWN member row
    in *org* whose status is not ``connected`` (WS-STU I10c-1): the status is
    ``needs_reconnect``, ``needs_reset`` or ``disconnected``.

    An org row never counts, and a member row of another member never counts.
    An empty *member* or an empty *providers* sends no statement. It reads no
    blob. It has two callers. ``orchestrator/_tool_injection._connection_gated``
    calls it in the tenant session of the turn, and only for a skill that the
    gate refused (I10c-1). ``routes/studio/connections.package_connections``
    calls it in the session of the read, and only for the unmet ``member``
    needs of a draft (I10a-3)."""
    who = (member or "").strip().lower()
    wanted = sorted({str(p) for p in providers if p})
    if not who or not wanted:
        return frozenset()
    rows = (await db.execute(text(_OWN_BROKEN_SQL), {
        "org": str(uuid.UUID(str(org))), "member": who, "providers": wanted})).all()
    return frozenset(str(row[0]) for row in rows)


async def org_account(db: Any, org: str, connection_id: str, provider: str) -> OrgAccount | None:
    """The ``connected`` org row *connection_id* of *provider* in *org*, or
    None (WS-STU I9b-2). An unproven ``mcp:`` row is None too
    (:data:`_MCP_PROVEN_SQL`, WS-STU I1d). The approval of an org account reads it, in the
    transaction of the approval, and holds the row with ``FOR KEY SHARE``. A
    malformed id is None. It reads no blob."""
    try:
        params = {"org": str(uuid.UUID(str(org))), "id": str(uuid.UUID(str(connection_id))),
                  "provider": provider}
    except ValueError:
        return None
    row = (await db.execute(text(_ORG_ACCOUNT_SQL), params)).first()
    if row is None:
        return None
    return OrgAccount(id=str(row[0]), consent_id=None if row[1] is None else str(row[1]),
                      scopes=_granted(row[2]))


@dataclass(frozen=True)
class OrgAccountFacts:
    """One ``connected`` org row for the admin who approves it (WS-STU CONN-2):
    who connected it and how it signs in. It holds no URL, no scope and no
    blob. ``sign_in`` is ``account`` for an OAuth row, else ``key``."""

    id: str
    consent_id: str | None
    connected_by: str | None
    sign_in: str


async def org_accounts(db: Any, org: str,
                       providers: Iterable[str]) -> dict[str, tuple[OrgAccountFacts, ...]]:
    """The connected org rows of each of *providers* in *org*, oldest first
    (WS-STU CONN-2). It has the filters of :func:`org_account`, so it shows no
    row that an approval would refuse. An empty *providers* sends no statement.
    ``studio/account_queue.py`` is the one caller."""
    wanted = sorted({str(p) for p in providers if p})
    if not wanted:
        return {}
    rows = (await db.execute(text(_ORG_ACCOUNTS_SQL), {
        "org": str(uuid.UUID(str(org))), "providers": wanted})).all()
    out: dict[str, tuple[OrgAccountFacts, ...]] = {}
    for r in rows:
        who = str(r[3] or "").strip()
        out[str(r[0])] = (*out.get(str(r[0]), ()), OrgAccountFacts(
            id=str(r[1]), consent_id=None if r[2] is None else str(r[2]),
            connected_by=who if "@" in who else None,
            sign_in="account" if r[4] == AUTH_OAUTH else "key"))
    return out


async def get_by_id(db: Any, org: str, connection_id: str) -> Connection | None:
    """One connection by id, in *org* only, or ``None``. It carries no blob.

    A malformed id is ``None``, not an error, so a route can answer 404.
    """
    try:
        params = {"id": str(uuid.UUID(str(connection_id))), "org": str(uuid.UUID(str(org)))}
    except ValueError:
        return None
    row = (await db.execute(text(_GET_BY_ID_SQL), params)).first()
    return _connection(row) if row is not None else None


async def lock_by_id(db: Any, org: str, connection_id: str) -> Connection | None:
    """Like :func:`get_by_id`, and it locks the row ``FOR NO KEY UPDATE``.

    WS-61 KC-3h. A Knowledge transaction that writes the connection row and
    a source row takes this lock FIRST, then the source row. The order is in
    the module doc of ``kb_sync/engine.py``. The row is locked in any status.
    """
    try:
        params = {"id": str(uuid.UUID(str(connection_id))), "org": str(uuid.UUID(str(org)))}
    except ValueError:
        return None
    row = (await db.execute(text(_LOCK_BY_ID_SQL), params)).first()
    return _connection(row) if row is not None else None


async def load_credential(
    db: Any,
    org: str,
    provider: str,
    owning_app: str,
    *,
    scope_kind: str = SCOPE_ORG,
    member_email: str | None = None,
    account_key: str = "",
) -> SourceCredential | None:
    """The decrypted credential, or ``None`` with no blob or after a disconnect.

    A connection in ``needs_reconnect`` still returns its credential, because
    the callback needs the old refresh token to revoke it.

    A blob that does not open also returns ``None``. A disconnect must still
    clear the row, so nothing on that path may fail on the old blob
    (CRM-Z2 review P1).
    """
    params = _key(org, provider, owning_app, scope_kind, member_email, account_key)
    row = (await db.execute(text(_BLOB_SQL), params)).first()
    if row is None or not row.credentials_encrypted:
        return None
    try:
        return _unseal(row.credentials_encrypted)
    except Undecryptable as exc:
        _log.warning("connection blob does not open (%s)", exc)
        return None


async def load_credential_locked(
    db: Any, org: str, connection_id: str,
) -> SourceCredential | None:
    """Like :func:`load_credential`, by id, with ``FOR UPDATE`` on the row.

    The shared token helper uses it: a second worker waits on the row lock,
    then reads the token that the first worker wrote. A blob that does not
    open raises :class:`Undecryptable`, so the helper can stop the connection.
    """
    row = (await db.execute(
        text(_BLOB_BY_ID_SQL), {"id": str(connection_id), "org": str(org)},
    )).first()
    if row is None or not row.credentials_encrypted:
        return None
    return _unseal(row.credentials_encrypted)


# ── Writes ──────────────────────────────────────────────────────────────────


async def save_credential(
    db: Any,
    org: str,
    provider: str,
    owning_app: str,
    credential: SourceCredential,
    *,
    connected_by: str,
    scope_kind: str = SCOPE_ORG,
    member_email: str | None = None,
    scopes: Sequence[str] | None = None,
    keep_profile: bool = False,
) -> Connection:
    """Insert the connection, or update the one row that already exists.

    A reconnect updates the row: status ``connected``, a new blob, no error.

    ``keep_profile`` (CRM-Q10) is for a consent that the caller confirmed as
    the same provider account. The source profile stays and becomes stale, so
    the sync keeps the edition budget and discovers again at its next run.
    Without it, the profile is dropped, because the account may be another one.
    Both apply to the CRM only (:data:`CRM_OWNING_APP`). Any other app touches
    no ``crm_source_profiles`` row, and ``keep_profile`` means nothing there.
    """
    params = _key(org, provider, owning_app, scope_kind, member_email)
    params["member_email"] = params.pop("member") or None
    params.update(
        provider_meta=json.dumps(dict(credential.provider_meta)),
        blob=_seal(credential),
        scopes=list(scopes if scopes is not None else credential.scopes),
        connected_by=(connected_by or "").strip().lower() or None,
    )
    row = (await db.execute(text(_UPSERT_SQL), params)).first()
    if owning_app == CRM_OWNING_APP:
        # A new consent may be another org or data centre: the profile and the
        # discovered keys are the old account's. Discovery runs again at the next
        # run. A confirmed same account keeps the profile, stale (CRM-Q10). No
        # other app has a source profile, so no other app touches one (KC-1a).
        profiles_sql = _STALE_PROFILES_SQL if keep_profile else _DROP_PROFILES_SQL
        await db.execute(text(profiles_sql), {"id": str(row.id), "org": str(row.organization_id)})
    conn = _connection(row)
    await _clear_asks(db, conn)
    return conn


#: CE-10i-1 (task 5910): the SET of :data:`_UPSERT_SQL`, by id. With
#: ``CALENDAR_MULTI_ACCOUNT_ORGS`` off, a calendar consent for ANOTHER account
#: writes into the row that exists. The upsert cannot do it: its arbiter is
#: the 6-part key, and the new account has another ``account_key``, so it
#: would INSERT a second row.
_SAVE_BY_ID_SQL = (
    "UPDATE integration_connections SET status = 'connected', "
    "provider_meta = CAST(:provider_meta AS jsonb), "
    "credentials_encrypted = :blob, scopes = :scopes, "
    "connected_by = :connected_by, last_error = NULL, "
    "consent_id = gen_random_uuid(), updated_at = now() "
    "WHERE id = CAST(:id AS uuid) AND organization_id = CAST(:org AS uuid) "
    f"RETURNING {_PUBLIC_COLUMNS}"
)


async def save_credential_by_id(
    db: Any,
    org: str,
    connection_id: str,
    credential: SourceCredential,
    *,
    connected_by: str,
    scopes: Sequence[str] | None = None,
) -> Connection | None:
    """Write a new consent into the row *connection_id*, as :func:`save_credential`
    does on a conflict. ``None`` when *org* has no such row.

    The calendar callback uses it when the consent goes into a row that
    exists (CE-10i-1, CE-10i-2). It touches no ``crm_source_profiles`` row, because
    only the CRM has one.
    """
    params = {
        "id": str(uuid.UUID(str(connection_id))),
        "org": str(uuid.UUID(str(org))),
        "provider_meta": json.dumps(dict(credential.provider_meta)),
        "blob": _seal(credential),
        "scopes": list(scopes if scopes is not None else credential.scopes),
        "connected_by": (connected_by or "").strip().lower() or None,
    }
    row = (await db.execute(text(_SAVE_BY_ID_SQL), params)).first()
    if row is None:
        return None
    conn = _connection(row)
    await _clear_asks(db, conn)
    return conn


async def save_no_secret(
    db: Any,
    org: str,
    provider: str,
    owning_app: str,
    *,
    provider_meta: dict[str, Any],
    connected_by: str,
    scopes: Sequence[str] = (),
    clear_asks: bool = True,
) -> Connection:
    """Insert or update an org connection that holds no secret (WS-54 GH-3).

    The row is ``connected`` with NO blob: an existing blob is set to NULL.
    *provider_meta* goes to a PLAIN column, so it must hold public facts only.
    A unique index of the provider (the GitHub installation, migration 282)
    can refuse the write with an ``IntegrityError``. The caller maps it.

    *clear_asks* False keeps the asks of members (LNK-1a). A caller that sets
    another status in the same transaction passes it, because the row is not
    connected when the transaction ends.
    """
    params = _key(org, provider, owning_app, SCOPE_ORG, None)
    params["member_email"] = params.pop("member") or None
    params.update(
        provider_meta=json.dumps(dict(provider_meta)),
        scopes=list(scopes),
        connected_by=(connected_by or "").strip().lower() or None,
    )
    row = (await db.execute(text(_UPSERT_NO_SECRET_SQL), params)).first()
    conn = _connection(row)
    if clear_asks:
        await _clear_asks(db, conn)
    return conn


#: The values that :func:`set_status` may write. ``needs_reset`` stays with
#: its own writer (:func:`mark_needs_reset`), because it keeps the blob.
_EVENT_STATUSES = frozenset({STATUS_CONNECTED, STATUS_NEEDS_RECONNECT, STATUS_DISCONNECTED})


async def set_status(
    db: Any, org: str, connection_id: str, status: str, code: str | None,
    *, break_hook: bool = True,
) -> Connection | None:
    """Set the status of one row after a provider event, and ``last_error``.

    *code* is kept only when it looks like a short word (:func:`safe_error_code`),
    and ``None`` clears it. ``disconnected`` also drops the blob.

    With *break_hook* False, the write calls no :func:`_on_break`. A caller
    sets it only for a row that was never connected, such as a new pair
    (WS-STU I10a-2a). A row that was never met cannot break.
    """
    if status not in _EVENT_STATUSES:
        raise ValueError("an event sets connected, needs_reconnect or disconnected")
    row = (await db.execute(text(_SET_STATUS_SQL), {
        "id": str(connection_id), "org": str(org), "status": status,
        "code": safe_error_code(code) if code else None,
    })).first()
    conn = _connection(row) if row is not None else None
    await _clear_asks(db, conn)
    if break_hook:
        await _on_break(db, conn)
    await _drop_data_sets(db, conn)
    return conn


async def update_tokens(
    db: Any, org: str, connection_id: str, credential: SourceCredential,
) -> None:
    """Write a refreshed credential back, so every worker shares it."""
    await db.execute(text(_UPDATE_TOKENS_SQL), {
        "id": str(connection_id),
        "org": str(org),
        "blob": _seal(credential),
        "provider_meta": json.dumps(dict(credential.provider_meta)),
    })


async def merge_provider_meta(
    db: Any, org: str, connection_id: str, extra: dict[str, Any],
) -> None:
    """Add keys to ``provider_meta`` of one connection and keep the others.

    The sync writes what it learned about the account here (``domain_name``,
    ``edition``, ``tabs``). The row holds no token, so the keys are plain
    metadata. A refresh and a reconnect keep them, because both merge into the
    column and never replace it. A key with a ``None`` value is dropped.
    """
    kept = {str(k): v for k, v in extra.items() if v is not None}
    if not kept:
        return
    await db.execute(text(_MERGE_META_SQL), {
        "id": str(connection_id), "org": str(org), "extra": json.dumps(kept),
    })


_REMOVE_META_SQL = (
    "UPDATE integration_connections SET provider_meta = provider_meta "
    "- CAST(:keys AS text[]), updated_at = now() "
    "WHERE id = CAST(:id AS uuid) AND organization_id = CAST(:org AS uuid)"
)


async def remove_meta_keys(
    db: Any, org: str, connection_id: str, keys: Sequence[str],
) -> None:
    """Remove keys from ``provider_meta`` of one row, under any status.

    The calendar disconnect drops its cursor and its calendar id here
    (WS-CAL CE-10). The keys are plain metadata names, never a secret.
    """
    await db.execute(text(_REMOVE_META_SQL), {
        "id": str(connection_id), "org": str(org), "keys": list(keys)})


async def merge_meta_by_key(
    db: Any,
    org: str,
    provider: str,
    owning_app: str,
    extra: dict[str, Any],
    *,
    scope_kind: str = SCOPE_ORG,
    member_email: str | None = None,
) -> Connection | None:
    """Merge *extra* into ``provider_meta`` of one row, under any status.

    The row is found by its key, so the org is in the statement. The other
    keys, the blob and the status stay. ``None`` when no row has that key.
    *extra* must hold no secret: ``provider_meta`` is plain text.
    """
    params = _key(org, provider, owning_app, scope_kind, member_email)
    params["extra"] = json.dumps(dict(extra))
    row = (await db.execute(text(_MERGE_META_BY_KEY_SQL), params)).first()
    return _connection(row) if row is not None else None


def safe_error_code(code: str | None) -> str:
    """A provider error code when it looks like one, else ``refresh_failed``."""
    value = (code or "").strip()
    if value and len(value) <= 40 and value.replace("_", "").isalnum():
        return value
    return "refresh_failed"


async def mark_needs_reconnect(db: Any, org: str, connection_id: str, code: str) -> None:
    """Set ``needs_reconnect`` and ``last_error`` to the safe *code*.

    The caller passes a provider error code. This function keeps only a short
    word, so a free text can never reach the column. The row goes to the
    break hook (I10a-1). With the gate off, the result is not read.
    """
    result = await db.execute(text(_NEEDS_RECONNECT_SQL), {
        "id": str(connection_id), "org": str(org), "code": safe_error_code(code),
    })
    if connection_gate_on(str(org)):
        row = result.first()
        await _on_break(db, _connection(row) if row is not None else None)


async def mark_needs_reset(
    db: Any, org: str, connection_id: str, code: str = "different_org",
) -> None:
    """Set ``needs_reset`` (CRM-X0) and ``last_error`` to the safe *code*.

    It keeps the blob and the profile. The blob is the token of the FIRST
    account, so a disconnect still revokes it, and a consent to the first
    account again still compares with the profile. The row goes to the
    break hook (I10a-1). With the gate off, the result is not read.
    """
    result = await db.execute(text(_NEEDS_RESET_SQL), {
        "id": str(connection_id), "org": str(org), "code": safe_error_code(code),
    })
    if connection_gate_on(str(org)):
        row = result.first()
        await _on_break(db, _connection(row) if row is not None else None)


async def forget_account(db: Any, org: str, connection_id: str) -> None:
    """Remove :data:`META_ACCOUNT_ID`. Only the start over calls it (CRM-X0)."""
    await db.execute(text(_FORGET_ACCOUNT_SQL), {"id": str(connection_id), "org": str(org)})


async def disconnect(db: Any, org: str, connection_id: str) -> Connection | None:
    """Delete the blob and set ``disconnected``. The row stays as a record.

    The SQL follows the ``owning_app`` of the row (WS-61 KC-1a). A CRM row
    also loses the discovered keys (:data:`_DISCOVERED_KEYS`), in ONE
    statement, as before. Any other row keeps its ``provider_meta``. Each
    statement names its app in the WHERE, so the CRM statement runs first and
    the other one runs only when it changed no row.

    The source profile stays too (CRM-X0), so the next consent can tell the
    same account from another one. The start over deletes it.
    """
    params = {"id": str(connection_id), "org": str(org)}
    row = (await db.execute(text(_DISCONNECT_SQL), params)).first()
    if row is None:
        row = (await db.execute(text(_DISCONNECT_OTHER_SQL), params)).first()
    conn = _connection(row) if row is not None else None
    await _on_break(db, conn)
    await _drop_data_sets(db, conn)
    return conn


async def mark_synced(db: Any, org: str, connection_id: str) -> None:
    """Set ``last_sync_at`` to now. The sync engine calls it after a good run."""
    await db.execute(text(_MARK_SYNCED_SQL), {"id": str(connection_id), "org": str(org)})


async def mark_synced_at(db: Any, org: str, connection_id: str, at: datetime) -> None:
    """Set ``last_sync_at`` to *at*. The row write of a local connector calls
    it with the time of the last poll (WS-LNK LNK-3b, D9). It changes no
    status, so it clears no ask."""
    await db.execute(text(_MARK_SYNCED_AT_SQL),
                     {"id": str(connection_id), "org": str(org), "at": at})


# ── The static-header family (WS-54 IN-4) ───────────────────────────────────


async def list_by_prefix(
    db: Any,
    org: str,
    prefix: str,
    owning_app: str,
    *,
    scope_kind: str = SCOPE_ORG,
    member_email: str | None = None,
) -> list[Connection]:
    """Every row of *org* whose provider starts with *prefix*. No blob."""
    if not prefix:
        raise ValueError("a provider prefix is not empty")
    params = _key(org, prefix, owning_app, scope_kind, member_email)
    params["prefix"] = params.pop("provider")
    rows = (await db.execute(text(_LIST_PREFIX_SQL), params)).fetchall()
    return [_connection(r) for r in rows]


async def load_headers_by_prefix(
    db: Any,
    org: str,
    prefix: str,
    owning_app: str,
    *,
    scope_kind: str = SCOPE_ORG,
    member_email: str | None = None,
) -> dict[str, dict[str, str] | None]:
    """The decrypted header map of each row of the family, by provider.

    A row with no blob maps to ``{}``. A blob that does not open maps to
    ``None``, so the caller can leave that server out: a server with its auth
    header missing is a broken server, not a public one.
    """
    if not prefix:
        raise ValueError("a provider prefix is not empty")
    params = _key(org, prefix, owning_app, scope_kind, member_email)
    params["prefix"] = params.pop("provider")
    rows = (await db.execute(text(_BLOBS_PREFIX_SQL), params)).fetchall()
    out: dict[str, dict[str, str] | None] = {}
    for row in rows:
        if not row.credentials_encrypted:
            out[row.provider] = {}
            continue
        try:
            out[row.provider] = _unseal_headers(row.credentials_encrypted)
        except Undecryptable as exc:
            _log.warning("connection header blob does not open (%s)", exc)
            out[row.provider] = None
    return out


@dataclass(frozen=True)
class SealedParts:
    """What one blob of a static-header family holds (INT-SEC-1 release 2).

    ``headers`` is the header map of a header row: ``{}`` for no blob, and
    ``None`` for a blob that does not open. An OAuth row holds tokens, so its
    ``headers`` is ``{}`` and no token leaves. ``url`` is the sealed server
    URL, or empty for none and for a blob that does not open.

    ``meta`` is the ``provider_meta`` of the row as the SAME statement read
    it (F2), so a reader pairs ``url`` with the ``url_ref`` of one row
    version. ``None`` when no statement read it (a test double)."""

    headers: dict[str, str] | None = field(default_factory=dict, repr=False)
    url: str = field(default="", repr=False)
    meta: dict[str, Any] | None = field(default=None, repr=False, compare=False)


def _open_parts(blob: str | None, *, oauth: bool) -> SealedParts:
    """Open *blob* ONCE for its headers and its URL. :class:`Undecryptable`
    for a blob that does not open, or a header blob with no header map. The
    key store is fetched outside the ``try``, for the reason that
    :func:`_unseal` gives."""
    if not blob:
        return SealedParts()
    keys = _keys()
    try:
        data = json.loads(keys.decrypt(blob))
        if oauth:
            return SealedParts(headers={}, url=_url_of(data))
        headers = data["headers"]
        if not isinstance(headers, dict):
            raise TypeError("headers")
        return SealedParts(headers=_clean_headers(headers), url=_url_of(data))
    except (InvalidToken, ValueError, KeyError, TypeError, AttributeError) as exc:
        raise Undecryptable(type(exc).__name__) from None


async def load_blobs_by_prefix(
    db: Any,
    org: str,
    prefix: str,
    owning_app: str,
    *,
    scope_kind: str = SCOPE_ORG,
    member_email: str | None = None,
) -> dict[str, SealedParts]:
    """The headers and the sealed URL of each row of the family, by provider.

    INT-SEC-1 release 2 (F2). ONE statement reads each row, in either shape
    and under any status: its blob and its ``provider_meta``. Each blob opens
    ONCE. So the headers, the URL and the meta (``SealedParts.meta``) of a row
    come from one row version. A header row whose blob does not open maps to
    ``headers=None`` and no URL, so the caller leaves it out of a run. An
    OAuth row gives its URL only, never a token.

    P3: one warning line counts the blobs that do not open, and names none.
    """
    if not prefix:
        raise ValueError("a provider prefix is not empty")
    params = _key(org, prefix, owning_app, scope_kind, member_email)
    params["prefix"] = params.pop("provider")
    rows = (await db.execute(text(_ALL_BLOBS_PREFIX_SQL), params)).fetchall()
    out: dict[str, SealedParts] = {}
    failed = 0
    for row in rows:
        oauth = bool(row.oauth)
        meta = row.provider_meta
        if isinstance(meta, str):
            meta = json.loads(meta)
        meta = dict(meta or {})
        try:
            parts = _open_parts(row.credentials_encrypted, oauth=oauth)
        except Undecryptable:
            failed += 1
            parts = SealedParts(headers={} if oauth else None)
        out[row.provider] = replace(parts, meta=meta)
    if failed:
        _log.warning("connection blobs do not open (%d)", failed)
    return out


async def load_sealed_url(
    db: Any, org: str, provider: str, owning_app: str,
) -> str:
    """The sealed server URL of one org row, any status, or empty (INT-SEC-1).

    A writer calls it after :func:`lock_row`, in the same transaction, so the
    blob that it reads is the blob that the lock holds."""
    params = _key(org, provider, owning_app, SCOPE_ORG, None)
    row = (await db.execute(text(_SEALED_URL_SQL), params)).first()
    return _sealed_url(row.credentials_encrypted, warn=True) if row is not None else ""


async def save_headers(
    db: Any,
    org: str,
    provider: str,
    owning_app: str,
    headers: dict[str, Any] | None,
    *,
    provider_meta: dict[str, Any],
    connected_by: str,
    enabled: bool = True,
    only_if_absent: bool = False,
    scope_kind: str = SCOPE_ORG,
    member_email: str | None = None,
    break_hook: bool = True,
    sealed_url: str = "",
) -> Connection | None:
    """Insert a static-header connection, or replace the one that exists.

    The headers go into the blob only. *provider_meta* must hold no secret.
    INT-SEC-1: a non-empty *sealed_url* goes into the blob beside the headers.
    An empty one writes the blob of before, so a replace drops a URL that an
    earlier save sealed.
    *enabled* is the status: ``connected`` or ``disconnected``. A disabled row
    keeps its blob, because the admin may test it or enable it again.

    With *only_if_absent*, a row that exists stays as it is, and the answer is
    ``None``. The move of an old row uses it, so it never replaces a newer
    registration.

    With *break_hook* False, the write calls no :func:`_on_break`. A caller
    sets it only when no row existed before the save, so a new row that is
    saved disabled writes no ``broken`` row (WS-STU I10a-2a).
    """
    params = _key(org, provider, owning_app, scope_kind, member_email)
    params["member_email"] = params.pop("member") or None
    params.update(
        status=STATUS_CONNECTED if enabled else STATUS_DISCONNECTED,
        provider_meta=json.dumps(dict(provider_meta)),
        blob=_seal_headers(headers, sealed_url),
        connected_by=(connected_by or "").strip().lower() or None,
    )
    sql = _UPSERT_HEADERS_SQL.format(
        conflict="NOTHING" if only_if_absent else _HEADERS_REPLACE,
    )
    row = (await db.execute(text(sql), params)).first()
    conn = _connection(row) if row is not None else None
    await _clear_asks(db, conn)
    if break_hook:
        await _on_break(db, conn)
    return conn


@dataclass(frozen=True)
class OAuthAttach:
    """What :func:`attach_oauth_credential` did. ``previous`` is the token
    that the consent replaced, so the caller can revoke it after the commit.
    It is ``None`` when the row held headers or a blob that does not open."""

    before: Connection
    after: Connection
    previous: SourceCredential | None = field(default=None, repr=False)


async def attach_oauth_credential(
    db: Any,
    org: str,
    provider: str,
    owning_app: str,
    credential: SourceCredential,
    *,
    connected_by: str,
    scopes: Sequence[str] = (),
    check: Callable[[Connection], bool] | None = None,
) -> OAuthAttach | None:
    """Seal *credential* on the row that exists, under its row lock (IN-8a).

    ``None`` when *org* holds no such row, or when *check* refuses the row
    that the lock read. The blob becomes the token shape. ``provider_meta`` of
    the row keeps its keys, and ``credential.provider_meta`` plus
    ``auth = 'oauth'`` merge in. ⚠️ That map goes to a PLAIN column, so it
    must hold public facts only. ``credential.client_secret`` goes in the
    blob only, and no SQL parameter reads it.

    INT-SEC-1: *check* reads the row with the URL that a run sends to. A
    server URL sealed in the blob stands in for ``provider_meta.url`` in the
    row that *check* gets. ``before`` keeps the row as it is.
    ``credential.server_url`` goes in the blob only.

    INT-SEC-1 release 2: a row whose meta holds only the mask
    (:data:`URL_SEALED_KEY` true) has its full URL in the blob only. A
    *credential* with no ``server_url`` then takes the URL of the old blob, so
    the new blob keeps it. The URL does not change: *check* proved it.
    """
    params = _key(org, provider, owning_app, SCOPE_ORG, None)
    row = (await db.execute(text(_LOCK_ROW_SQL), params)).first()
    if row is None:
        return None
    before = _connection(row)
    if check is not None and not check(_with_sealed_url(before, row.credentials_encrypted)):
        return None
    if not credential.server_url and before.provider_meta.get(URL_SEALED_KEY) is True:
        kept = _sealed_url(row.credentials_encrypted)
        if kept:
            credential = replace(credential, server_url=kept)
    previous: SourceCredential | None = None
    if before.provider_meta.get("auth") == AUTH_OAUTH and row.credentials_encrypted:
        try:
            previous = _unseal(row.credentials_encrypted)
        except Undecryptable as exc:
            _log.warning("connection blob does not open (%s)", exc)
    meta = {**{str(k): str(v) for k, v in credential.provider_meta.items()},
            "auth": AUTH_OAUTH}
    after_row = (await db.execute(text(_ATTACH_OAUTH_SQL), {
        "id": before.id,
        "org": before.organization_id,
        "blob": _seal(credential),
        "provider_meta": json.dumps(meta),
        "scopes": list(scopes),
        "connected_by": (connected_by or "").strip().lower() or None,
    })).first()
    after = _connection(after_row)
    await _clear_asks(db, after)
    return OAuthAttach(before=before, after=after, previous=previous)


def _with_sealed_url(conn: Connection, blob: str | None) -> Connection:
    """*conn* with the server URL that its blob seals as ``provider_meta.url``
    (INT-SEC-1), or *conn* as it is when the blob seals none. Only a check in
    this module reads the copy. No writer stores it."""
    url = _sealed_url(blob)
    if not url:
        return conn
    return replace(conn, provider_meta={**conn.provider_meta, "url": url})


async def lock_row(
    db: Any, org: str, provider: str, owning_app: str,
) -> tuple[Connection, SourceCredential | None] | None:
    """The org row of *provider*, with ``FOR UPDATE``, or ``None``.

    The second value is the OAuth credential of an OAuth row (``auth =
    'oauth'``), so the caller can revoke it after its commit. It is ``None``
    for a header row, and for a blob that does not open.
    """
    params = _key(org, provider, owning_app, SCOPE_ORG, None)
    row = (await db.execute(text(_LOCK_ROW_SQL), params)).first()
    if row is None:
        return None
    conn = _connection(row)
    credential: SourceCredential | None = None
    if conn.provider_meta.get("auth") == AUTH_OAUTH and row.credentials_encrypted:
        try:
            credential = _unseal(row.credentials_encrypted)
        except Undecryptable as exc:
            _log.warning("connection blob does not open (%s)", exc)
    return conn, credential


async def update_oauth_public(
    db: Any, conn: Connection, extra: dict[str, Any], *, enabled: bool,
    credential: SourceCredential | None = None,
) -> Connection:
    """Merge public keys into an OAuth row that :func:`lock_row` read.

    The blob, ``auth`` and ``connected_by`` stay: the connection still acts
    as the admin who gave the consent (D98). *extra* must hold no secret and
    no ``auth`` key.

    INT-SEC-1: with *credential*, the same statement seals it as the new blob.
    The caller passes the credential that :func:`lock_row` read, with its
    ``server_url`` set, so the tokens and the consent stay. ``None`` keeps the
    blob, as before.
    """
    kept = {str(k): v for k, v in extra.items() if k != "auth"}
    params: dict[str, Any] = {
        "id": conn.id, "org": conn.organization_id,
        "extra": json.dumps(kept), "enabled": bool(enabled),
    }
    sql = _UPDATE_OAUTH_PUBLIC_SQL
    if credential is not None:
        sql = _UPDATE_OAUTH_PUBLIC_SEAL_SQL
        params["blob"] = _seal(credential)
    row = (await db.execute(text(sql), params)).first()
    updated = _connection(row)
    await _clear_asks(db, updated)
    await _on_break(db, updated)
    return updated


#: The answers of :func:`reseal_url`.
RESEAL_SEALED = "sealed"
RESEAL_WOULD = "would_seal"
RESEAL_ALREADY = "already"
RESEAL_UNREADABLE = "unreadable"
RESEAL_NO_URL = "no_url"
RESEAL_ABSENT = "absent"


async def reseal_url(
    db: Any, org: str, provider: str, owning_app: str, *,
    url_of: Callable[[Connection], str], apply: bool,
) -> str:
    """Seal the URL of one org row in its blob, and change nothing else.

    INT-SEC-1 release 2, the backfill of ``scripts/mcp_seal_urls.py``. The
    row is read with ``FOR UPDATE``, and *url_of* reads the URL from THAT
    row, so a save after the caller's list never gets an old URL sealed. The
    blob opens once, in the shape that the row holds: the token shape for an
    OAuth row, else the header shape. The new blob holds the same headers or
    tokens, and the URL. The status, the meta, ``consent_id`` and
    ``updated_at`` stay (:data:`_RESEAL_SQL`).

    * :data:`RESEAL_ALREADY`: the blob seals a URL already. It is never
      replaced, so a second run changes nothing.
    * :data:`RESEAL_UNREADABLE`: the blob does not open, or an OAuth row has
      no blob. The row stays.
    * :data:`RESEAL_NO_URL`: *url_of* gives no URL. The row stays.
    * :data:`RESEAL_WOULD`: with *apply* false, a row that a run would seal.
    * :data:`RESEAL_ABSENT`: *org* holds no such row.
    """
    params = _key(org, provider, owning_app, SCOPE_ORG, None)
    row = (await db.execute(text(_LOCK_ROW_SQL), params)).first()
    if row is None:
        return RESEAL_ABSENT
    conn = _connection(row)
    blob = row.credentials_encrypted
    credential: SourceCredential | None = None
    headers: dict[str, str] | None = None
    try:
        if conn.provider_meta.get("auth") == AUTH_OAUTH:
            if not blob:
                return RESEAL_UNREADABLE
            credential = _unseal(blob)
            sealed = credential.server_url
        else:
            parts = _open_parts(blob, oauth=False)
            headers, sealed = parts.headers, parts.url
    except Undecryptable:
        return RESEAL_UNREADABLE
    if sealed:
        return RESEAL_ALREADY
    url = url_of(conn)
    if not url:
        return RESEAL_NO_URL
    if not apply:
        return RESEAL_WOULD
    new_blob = (_seal(replace(credential, server_url=url)) if credential is not None
                else _seal_headers(headers, url))
    await db.execute(text(_RESEAL_SQL), {
        "id": conn.id, "org": conn.organization_id, "blob": new_blob,
    })
    return RESEAL_SEALED


#: The answers of :func:`strip_url_meta`. A row that *org* does not hold
#: gives :data:`RESEAL_ABSENT`, and a blob that does not open gives
#: :data:`RESEAL_UNREADABLE`.
STRIP_STRIPPED = "stripped"
STRIP_WOULD = "would_strip"
STRIP_ALREADY = "already"
STRIP_NOT_SEALED = "not_sealed"
STRIP_MISMATCH = "mismatch"


def _full_resource(credential: SourceCredential, plain: str) -> str:
    """The full OAuth ``resource`` of a row: the sealed one, else the first
    of the blob meta and the plain meta that holds no mask, else ``""``."""
    if credential.resource_url:
        return credential.resource_url
    for value in (credential.provider_meta.get("resource"), plain):
        text_value = str(value or "")
        if text_value and not holds_mask(text_value):
            return text_value
    return ""


def _resealed_resource(credential: SourceCredential, full: str) -> SourceCredential | None:
    """*credential* with *full* sealed as ``resource_url``, and its own meta
    copy of the resource masked, or ``None`` when nothing changes. The meta
    copy matters: a refresh merges it into the plain column."""
    meta = dict(credential.provider_meta)
    shown = str(meta.get("resource") or "")
    if shown and not holds_mask(shown):
        meta["resource"] = mask_server_url(shown)
    if full == credential.resource_url and meta == dict(credential.provider_meta):
        return None
    return replace(credential, resource_url=full, provider_meta=meta)


async def strip_url_meta(
    db: Any, org: str, provider: str, owning_app: str, *,
    meta_of: Callable[[Connection, str], dict[str, Any] | None], apply: bool,
) -> str:
    """Write the mask-only meta on one org row whose blob seals its URL.

    INT-SEC-1 release 2, the strip of ``scripts/mcp_seal_urls.py --strip``.
    The row is read with ``FOR UPDATE``, and the blob opens once, in the
    shape that the row holds. *meta_of* gets the locked row and the sealed
    URL, and gives the new meta, or ``None`` when the meta URL is another
    URL (the row stays). An OAuth row first seals its full ``resource`` in
    the blob (``resource_url``), and masks the copy in the blob meta. Then
    the plain ``resource`` keeps only its mask. One statement writes the meta
    and the blob (:data:`_STRIP_SQL`). The tokens, the status, the consent
    and ``updated_at`` stay.

    * :data:`STRIP_NOT_SEALED`: the blob seals no URL. The row stays.
    * :data:`STRIP_ALREADY`: nothing would change, so a second run writes
      nothing.
    * :data:`STRIP_WOULD`: with *apply* false, a row that a run would write.
    * :data:`STRIP_MISMATCH`: *meta_of* gave ``None``.
    * :data:`RESEAL_UNREADABLE` and :data:`RESEAL_ABSENT`, as for
      :func:`reseal_url`.
    """
    params = _key(org, provider, owning_app, SCOPE_ORG, None)
    row = (await db.execute(text(_LOCK_ROW_SQL), params)).first()
    if row is None:
        return RESEAL_ABSENT
    conn = _connection(row)
    blob = row.credentials_encrypted
    credential: SourceCredential | None = None
    try:
        if conn.provider_meta.get("auth") == AUTH_OAUTH:
            if not blob:
                return RESEAL_UNREADABLE
            credential = _unseal(blob)
            sealed = credential.server_url
        else:
            sealed = _open_parts(blob, oauth=False).url
    except Undecryptable:
        return RESEAL_UNREADABLE
    if not sealed:
        return STRIP_NOT_SEALED
    meta = meta_of(conn, sealed)
    if meta is None:
        return STRIP_MISMATCH
    resealed: SourceCredential | None = None
    if credential is not None:
        plain = str(conn.provider_meta.get("resource") or "")
        full = _full_resource(credential, plain)
        if full:
            resealed = _resealed_resource(credential, full)
            if plain and not holds_mask(plain):
                meta = {**meta, "resource": mask_server_url(plain)}
    if meta == conn.provider_meta and resealed is None:
        return STRIP_ALREADY
    if not apply:
        return STRIP_WOULD
    await db.execute(text(_STRIP_SQL), {
        "id": conn.id, "org": conn.organization_id, "meta": json.dumps(meta),
        "blob": _seal(resealed) if resealed is not None else None,
    })
    return STRIP_STRIPPED


# ── A short-lived sealed value (WS-54 IN-8a) ────────────────────────────────


def seal_value(value: str) -> str:
    """Fernet ciphertext of *value*, with the one key of this module.

    The MCP OAuth flow seals a DCR ``client_secret`` before the pending flow
    goes to Redis for ten minutes, so no plain secret sits there.
    """
    return _keys().encrypt(value)


def open_value(sealed: str) -> str | None:
    """The plain text of :func:`seal_value`, or ``None`` when it does not open."""
    keys = _keys()
    try:
        return str(keys.decrypt(sealed))
    except (InvalidToken, ValueError, TypeError):
        return None


async def delete(
    db: Any,
    org: str,
    provider: str,
    owning_app: str,
    *,
    scope_kind: str = SCOPE_ORG,
    member_email: str | None = None,
) -> bool:
    """Delete the row and its blob. ``True`` when a row was deleted.

    For a family such as MCP, where the admin removes the server. A provider
    with a sync keeps its row as a record, so it uses :func:`disconnect`.
    The row that went goes to the break hook (I10a-1). With the gate off,
    the row is not read.
    """
    params = _key(org, provider, owning_app, scope_kind, member_email)
    row = (await db.execute(text(_DELETE_SQL), params)).first()
    if row is None:
        return False
    if connection_gate_on(params["org"]):
        await _on_break(db, _connection(row), removed=True)
    return True


_DELETE_BY_ID_SQL = (
    "DELETE FROM integration_connections WHERE id = CAST(:id AS uuid) "
    f"AND organization_id = CAST(:org AS uuid) RETURNING {_PUBLIC_COLUMNS}"
)


async def delete_by_id(db: Any, org: str, connection_id: str) -> bool:
    """Like :func:`delete`, for ONE row by id (CE-10i-2). A member with several
    calendar accounts of one provider has several rows with the same key."""
    params = {"id": str(uuid.UUID(str(connection_id))), "org": str(uuid.UUID(str(org)))}
    row = (await db.execute(text(_DELETE_BY_ID_SQL), params)).first()
    if row is None:
        return False
    if connection_gate_on(params["org"]):
        await _on_break(db, _connection(row), removed=True)
    return True
