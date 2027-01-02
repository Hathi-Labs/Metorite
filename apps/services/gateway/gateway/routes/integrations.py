"""Integration management endpoints.

Endpoints
---------
GET  /integrations/status?agent={name}
    Returns per-integration status (configured / missing) for a given agent.
    Also returns setup guides (links, required env vars) for unconfigured ones.

POST /integrations/configure
    Writes one or more credentials to the credential store of the caller's
    organization. It writes nothing to ``os.environ`` or to the env file
    (WS-54 IN-0, D96.3). It needs the executive or agent role and
    ``integrations:manage``.

GET  /integrations/test?service={name}
    Tests the key that the caller's organization saved for one service. It
    needs ``integrations:manage``. Returns {service, ok, detail}.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlsplit

import httpx
from acb_auth import (
    UserContext,
    UserRole,
    get_current_user,
    require_feature_router,
    require_permission,
    require_role,
)
from acb_common import env_guard, get_logger, get_settings
from acb_common.brand import branded, product_name
from acb_common.url_mask import mask_server_url
from acb_llm.key_store import (
    CUSTOM_INTEGRATION_TYPE,
    INTEGRATION_ENV_MAP,
    StoredKeyUnreadableError,
)
from fastapi import APIRouter, Depends, HTTPException, status
from gateway import outbound_guard
from gateway.connections import github as github_connection
from gateway.connections import profile_trigger
from gateway.connections import store as connection_store
from gateway.db import current_tenant, tenant_session
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    StrictStr,
    field_validator,
    model_validator,
)
from sqlalchemy import text

_log = get_logger("gateway.integrations")

router = APIRouter(
    prefix="/integrations", tags=["integrations"],
    dependencies=[require_feature_router("integrations")],
)

#: The gate of every route here that writes (WS-54 IN-0). A read stays on
#: the router gate `feature:integrations`, except `GET /test`: it spends a saved
#: key, so it needs this right too (IN-14). `routes/oauth.py` uses the same
#: permission. Fence: the route walk in `tests/unit/test_integrations_in0.py`.
MANAGE_PERMISSION = "integrations:manage"
_REQUIRE_MANAGE = require_permission(MANAGE_PERMISSION)

# ── MT-1j slice 5 · the tenant on this surface ─────────────────────────
#
# Every `provider_keys` call in this module passes
# ``organization_id=current_tenant()`` — the SAME idiom `routes/settings.py`
# uses, not a second one (`saas_multitenancy.md` §11 MT-1j slice 5 ratchet
# round 2 · R5 · `user_management_contract.md` R11). The value comes from one
# place: the tenant `acb_auth.deps._with_resolved_access` bound from the
# authenticated session. Never from `req.service`, a header, a query parameter
# or any other request input — an org taken from the request is R11's forbidden
# move and would let a caller name somebody else's tenant.
#
# Only `/integrations/oauth/callback/{service}` is in `main.PUBLIC_ROUTES`, and
# it touches none of these calls; each threaded site is reached
# through the app-wide `require_authenticated`, so the binding is in context.
#
# ``None`` outside a bound session is deliberate and is NOT a fallback: it hands
# `key_store._resolve_org` exactly the argument it receives today, so MT-0d's
# sole-org resolution and its fail-closed arm at org #2 are unchanged. What
# changes is that an authenticated caller now resolves to THEIR organization.
#
# 🔒 **No route in this module writes `os.environ` or the env file** (WS-54
# IN-0, D96.3, 2026-10-11). A process env var and one `.env` file have one
# value for the whole deployment. So when org #2 saved `ZOHO_CLIENT_ID`, it
# replaced the value of org #1 for every caller. Configure, `PUT` and `DELETE
# /integrations/keys` now write the store of the caller's organization only.
# `connect-cli` and the GitHub device flow answer 410 (WS-54 GH-7), and the OAuth routes
# of `routes/oauth.py` are retired. The fence is
# `tests/unit/test_integrations_in0.py`, an AST scan of both files. Do not
# restore an env write here, because it is a cross-tenant write.
#
# ⚠️ **The cost, and why it is small.** A key that a member saves here stops
# reaching an agent until IN-3 gives the resolvers per-run credentials. The
# startup copy (`ProviderKeyStore.configure_integrations`) stays until IN-5
# (gate f). It reads untenanted, so with two or more organizations
# `_resolve_org(None)` fails closed, and the copy reads nothing. Production
# has more than one organization. On a box with one organization, that
# organization is the only tenant, so the copy crosses no tenant line.
# `_is_configured` and `missing_keys` below still read the env, so the
# `configured` and `env-file` columns of `/integrations/status` stay
# deployment-wide until IN-1. Two exceptions read the org's row in the
# registry instead: GitHub (IN-7) and each tile in `APP_OWNED_SERVICES`,
# which is Zoho CRM today.
#
# 🔒 **Every writer needs `integrations:manage`** (`_REQUIRE_MANAGE`, IN-0).
# The router gate `feature:integrations` still covers each read. The fence is
# the route walk in `tests/unit/test_integrations_in0.py`.
#
# 🔒 **Three layers check each key and value before the store write**
# (security fix, 2026-10-05, round 1). They only remove ability. The rule for
# A and B lives in ONE module, `acb_common.env_guard`.
#   A. A key or a value with a control character or a line separator is 400.
#      So is a value over 4096 bytes, and a value that the shell reads as
#      code under `source`.
#   B. A platform name (`env_guard.is_platform_env`) or an operator-only guide
#      key (`OPERATOR_ONLY_ENV_KEYS`: a URL, host, domain, port or path) is
#      403, on configure, put, delete, custom registration and the GitHub
#      writers.
#      The keys of the mail apps are platform names, so no tenant can aim
#      the mail connect at a client of their own (WS-17 EM-G7, O-GM-5).
#   C. THE GATE. Only a key in `BUILTIN_ENV_KEYS`, which a built-in guide
#      declares, is stored as an `integration` row. A key that a custom
#      integration declares is stored as a `custom` row. Any other key is
#      422. The deny list of B can never be complete, so C does not depend
#      on it.
# The BYOK gate covers GITHUB_TOKEN on put, delete and the GitHub writers.
# Each route checks the WHOLE request before its first write. The fence is
# `tests/unit/test_integrations_env_hardening.py`.

# ---------------------------------------------------------------------------
# Static setup guides — one entry per registered integration.
# Surfaced to the Control Plane wizard so users get direct links & instructions.
# ---------------------------------------------------------------------------

_SETUP_GUIDES: dict[str, dict[str, Any]] = {
    # 🔒 The CRM owns the Zoho connect flow (D96.1, CRM-Z2). A customer never
    # makes a Self Client or pastes a key, so this guide has no steps and no
    # links. The status offers no form for it (`APP_OWNED_SERVICES`). The
    # `env_vars` stay only because the key sets of layers B and C below are
    # derived from them, and `test_integrations_env_hardening.py` pins those.
    "zoho-crm": {
        "label": "Zoho CRM",
        "description": "Deal management, contacts, accounts, and pipeline.",
        "setup_url": "",
        "docs_url": "",
        "instructions": "",
        "env_vars": [
            {"key": "ZOHO_CLIENT_ID", "label": "Client ID", "sensitive": False},
            {"key": "ZOHO_CLIENT_SECRET", "label": "Client Secret", "sensitive": True},
            {"key": "ZOHO_REFRESH_TOKEN", "label": "Refresh Token", "sensitive": True},
            {"key": "ZOHO_API_DOMAIN", "label": "API Domain (default: zohoapis.com)", "sensitive": False},
            {"key": "ZOHO_ACCOUNTS_URL", "label": "Accounts URL (default: accounts.zoho.com)", "sensitive": False},
            {"key": "ZOHO_REGION", "label": "Region (in/eu/us, default: in)", "sensitive": False},
        ],
    },
    "apollo": {
        "label": "Apollo.io",
        "description": "Contact enrichment and prospecting database.",
        "setup_url": "https://developer.apollo.io/keys/",
        "docs_url": "https://apolloio.github.io/apollo-api-docs/",
        "instructions": (
            "1. Log in to Apollo.io.\n"
            "2. Navigate to Settings → Integrations → API Keys.\n"
            "3. Copy the Master API Key."
        ),
        "env_vars": [
            {"key": "APOLLO_API_KEY", "label": "Master API Key", "sensitive": True},
        ],
    },
    "google-maps": {
        "label": "Google Maps / Places API",
        "description": "Business discovery and location data for prospecting.",
        "setup_url": "https://console.cloud.google.com/apis/credentials",
        "docs_url": "https://developers.google.com/maps/documentation/places/web-service/overview",
        "instructions": (
            "1. Open Google Cloud Console → APIs & Services → Enable 'Places API (New)'.\n"
            "2. Go to Credentials → Create Credentials → API Key.\n"
            "3. Restrict the key to Places API for security."
        ),
        "env_vars": [
            {"key": "GOOGLE_MAPS_API_KEY", "label": "API Key", "sensitive": True},
        ],
    },
    "instantly": {
        "label": "Instantly.ai",
        "description": "Cold email sequencing and outbound campaign management.",
        "setup_url": "https://app.instantly.ai/app/settings/integrations",
        "docs_url": "https://developer.instantly.ai/",
        "instructions": (
            "1. Log in to Instantly.ai.\n"
            "2. Go to Settings → API Keys.\n"
            "3. Copy your API key (or create a new one)."
        ),
        "env_vars": [
            {"key": "INSTANTLY_API_KEY", "label": "API Key", "sensitive": True},
        ],
    },
    # ⚠️ NO `gmail` AND NO `gmail-send` ENTRY (WS-17 EM-G11b, 2026-10-14).
    # They were the service-account Gmail path, with a second set of Gmail
    # scopes. A member connects Gmail in the Email app, and the app asks for
    # `GMAIL_SCOPES` only (D-EM-31). Both ids stay reserved
    # (`RETIRED_SERVICE_IDS`). Fence: `tests/unit/test_gmail_one_scope_set.py`.
    "whatsapp": {
        "label": "WhatsApp Business",
        "description": "The WhatsApp Business numbers that are connected "
        "through Meta's official Cloud API. Each one is stored with its own "
        "encrypted token.",
        # No setup link and no steps: no app offers a person a new WhatsApp
        # connection (D241.14, QW-4, 2026-11-30).
        "setup_url": "",
        "docs_url": "https://developers.facebook.com/docs/whatsapp/cloud-api",
        "instructions": "",
        # NO env_vars: WhatsApp is multi-account (wa_accounts,
        # per-account encrypted tokens) via /whatsapp/accounts — not a
        # process-wide credential. The APIs tab renders a dedicated connector
        # (list numbers + disconnect).
        "env_vars": [],
    },
    "smtp": {
        "label": "SMTP (email relay)",
        "description": "Generic outbound email via SMTP.",
        "setup_url": "",
        "docs_url": "",
        "instructions": (
            "The operator sets the SMTP host and port on the server.\n"
            "Enter the username and the password here.\n"
            "Paste an app password without its spaces (Google shows them in "
            "groups of four).\n"
            "A value cannot hold a space, a quote, a backslash, or any of "
            "$ ` ; & | < > ( ). It cannot start with ~ or #."
        ),
        "env_vars": [
            {"key": "SMTP_HOST", "label": "Host", "sensitive": False},
            {"key": "SMTP_PORT", "label": "Port (default 587)", "sensitive": False},
            {"key": "SMTP_USERNAME", "label": "Username", "sensitive": False},
            {"key": "SMTP_PASSWORD", "label": "Password", "sensitive": True},
        ],
    },
    "github": {
        "label": "GitHub",
        # WS-54 GH-3 and GH-7 (github_integration.md §7). The GitHub card
        # connects the Metorite GitHub App, and a pasted token is the
        # Advanced path. The customer-made OAuth App and its client id are
        # retired, so the guide declares the token only. ⚠️ Configure and
        # `PUT /keys` refuse `GITHUB_TOKEN` with 422: its one writer is
        # `PUT /integrations/github/token`.
        "description": (
            branded("Pull requests and checks on your tasks, through the Metorite "
            "GitHub App. A personal access token is the advanced path, for "
            "private agent repositories.")
        ),
        "uses": ["Pull requests", "Checks", "Repo access"],
        # No "Get credentials" link: the GitHub card is the way in (GH-7).
        "setup_url": "",
        "docs_url": "https://docs.github.com/en/apps/using-github-apps/installing-a-github-app-from-a-third-party",
        "instructions": (
            branded("Press Connect GitHub, pick the GitHub account and the "
            "repositories, and confirm in Metorite.\n\n"
            "Advanced: paste a personal access token with the `repo` scope "
            "when an agent must read a private repository.")
        ),
        "env_vars": [
            {"key": "GITHUB_TOKEN", "label": "Personal access token (Advanced)", "sensitive": True},
        ],
    },
    "serpapi": {
        "label": "SerpAPI (Google Search)",
        "description": "Real-time Google search results for research and discovery.",
        "setup_url": "https://serpapi.com/dashboard",
        "docs_url": "https://serpapi.com/search-api",
        "instructions": (
            "1. Log in to SerpAPI.\n"
            "2. Go to Dashboard — your API key is shown at the top.\n"
            "3. Copy the key."
        ),
        "env_vars": [
            {"key": "SERPAPI_API_KEY", "label": "API Key", "sensitive": True},
        ],
    },
    "apify": {
        "label": "Apify (web scraping)",
        "description": "Web scraping and automation actors for data extraction.",
        "setup_url": "https://console.apify.com/account/integrations",
        "docs_url": "https://docs.apify.com/api/v2",
        "instructions": (
            "1. Log in to Apify Console.\n"
            "2. Navigate to Account → Integrations.\n"
            "3. Copy your Personal API Token."
        ),
        "env_vars": [
            {"key": "APIFY_API_TOKEN", "label": "Personal API Token", "sensitive": True},
        ],
    },
    "anymailfinder": {
        "label": "AnyMailFinder",
        "description": "Find and verify professional email addresses.",
        "setup_url": "https://anymailfinder.com/account",
        "docs_url": "https://anymailfinder.com/docs",
        "instructions": (
            "1. Log in to AnyMailFinder.\n"
            "2. Go to Account → API Key.\n"
            "3. Copy the API key."
        ),
        "env_vars": [
            {"key": "ANYMAILFINDER_API_KEY", "label": "API Key", "sensitive": True},
        ],
    },
    # ⚠️ NO `gmail-oauth` ENTRY (WS-17 EM-G7, O-GM-5). Metorite owns ONE
    # Google mail app for every organization (D-EM-1, D-EM-5 amended), and an
    # operator sets it in the env file of the box (`email_app_master_plan.md`
    # §12.4). Layer B (`env_guard.is_platform_env`) refuses each
    # `GMAIL_OAUTH_*`, `MSFT_OAUTH_*` and `AUTH_MICROSOFT_ENTRA_ID_*` key on
    # every route here. The id stays reserved (`RESERVED_SERVICE_IDS`).
    # `microsoft-oauth` stays for its status, which the banner of the
    # Integrations page reads. It gives no setup step and no link.
    "microsoft-oauth": {
        "label": "Microsoft OAuth (Email)",
        # WS-17 EM-G7 review round 1: no setup step and no link. Metorite owns
        # this app (D-EM-1), and an operator sets it in the env file of the box
        # (`email_app_master_plan.md` §10.5). The status route lists the three
        # keys read-only under `operator_env_vars`, because layer B refuses
        # each one. Fence: `tests/unit/test_integrations_mail_app_keys.py`.
        "description": (
            branded("Outlook and Microsoft 365 mail. Metorite owns this app, and the "
            "operator sets it on the server.")
        ),
        "setup_url": "",
        "docs_url": "",
        "instructions": "",
        "env_vars": [
            {"key": "MSFT_OAUTH_CLIENT_ID", "label": "Application (client) ID", "sensitive": False},
            {"key": "MSFT_OAUTH_CLIENT_SECRET", "label": "Client secret", "sensitive": True},
            {"key": "MICROSOFT_TENANT_ID", "label": "Directory (tenant) ID", "sensitive": False},
        ],
    },
    "google-sheets": {
        "label": "Google Sheets",
        "description": "Read and write Google Sheets for data export and reporting.",
        "setup_url": "https://console.cloud.google.com/iam-admin/serviceaccounts",
        "docs_url": "https://developers.google.com/sheets/api/guides/authorizing",
        "instructions": (
            "1. Create a service account in Google Cloud Console.\n"
            "2. Enable the Google Sheets API for your project.\n"
            "3. Share your target Sheets with the service account email.\n"
            "4. Download the JSON key file and set its path below."
        ),
        "env_vars": [
            {"key": "GOOGLE_SHEETS_SA_JSON_PATH", "label": "Service Account Key Path (JSON file)", "sensitive": False},
        ],
    },
}


# ---------------------------------------------------------------------------
# Service categories — drives tile grid + filter tabs on the frontend
# ---------------------------------------------------------------------------

_GUIDE_CATEGORIES: dict[str, str] = {
    "github":           "core",
    "microsoft-oauth":  "communication",
    "zoho-crm":         "crm",
    "apollo":         "prospecting",
    "google-maps":    "prospecting",
    "instantly":      "email",
    "whatsapp":       "communication",
    "smtp":           "email",
    "serpapi":        "search",
    "apify":          "search",
    "anymailfinder":  "prospecting",
    "google-sheets":  "productivity",
}


async def _db_query(sql: str, **params: Any) -> list[dict[str, Any]]:
    """Execute SQL via the key store's Postgres connection."""
    from acb_llm.key_store import get_key_store  # noqa: PLC0415
    return await get_key_store()._execute(sql, **params)


async def _custom_api_sql(sql: str, **params: Any) -> list[dict[str, Any]]:
    """Run one statement on ``custom_api_definitions`` in the caller's tenant.

    INT-FIX-1 (R5). The statement runs in ``tenant_session()`` of the bound
    tenant, so FORCE RLS shows and changes only the rows of that org. With no
    bound tenant, ``tenant_session`` raises ``TenantUnbound``. A statement with
    no result rows answers ``[]``.
    """
    org = current_tenant()
    async with tenant_session(str(org) if org else None) as db:
        result = await db.execute(text(sql), params)
        if not result.returns_rows:
            return []
        return [dict(row) for row in result.mappings().all()]


#: The one message of a failed custom API statement. The browser never gets
#: the database text (INT-FIX-1). The server log names the exception class.
CUSTOM_API_STORE_ERROR = "The custom API store is not available. Try again later."


def _custom_api_failed(op: str, exc: Exception) -> HTTPException:
    """Log a failed custom API statement by its class, and make the fixed 500."""
    _log.warning("integrations.custom_store_failed", op=op, error=type(exc).__name__)
    return HTTPException(500, CUSTOM_API_STORE_ERROR)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

#: The tiles whose connection an app owns (D96.1), and the registry key of
#: that connection, ``(provider, owning_app)`` in ``integration_connections``.
#: In the tile view (no ``agent``), such a tile is configured when the bound
#: org holds that org row with the status ``connected``. The status offers no
#: key form for it in either mode. AGENT mode keeps the env check of
#: ``_is_configured``, because the agent runtime reads the env until IN-3. ``tests/unit/test_integrations_zoho_tile.py``
#: pins the CRM key to ``routes/crm/connection.py``. The client mirror is
#: ``APP_OWNED_TILES`` in ``src/app/integrations/lib/connections.ts``.
APP_OWNED_SERVICES: dict[str, tuple[str, str]] = {
    "zoho-crm": ("zoho", "crm"),
}

#: What the Zoho CRM test says when the org has no live CRM connection.
ZOHO_CRM_NOT_CONNECTED = (
    "Zoho is not connected for your organization. Connect it in CRM settings."
)

#: Bug 3766 (S1a): what ``/test`` says for a custom API of the org. No checker
#: exists for it, so the test never reads its keys.
CUSTOM_API_NOT_TESTABLE = branded(
    "Metorite cannot test a custom API yet, and the chat cannot use it. To use "
    "this service in the chat, add its MCP server in Integrations."
)


def _is_configured(service_name: str, settings: Any) -> bool:
    """Return True if all required env vars for *service_name* are non-empty."""
    checkers: dict[str, Any] = {
        # ⚠️ Read in AGENT mode only (`integration_status(agent=...)`). The
        # agent runtime (`acb_skills.integrations._zoho_crm`) still reads the
        # operator's ZOHO_* env, so the agent gate must report what a run
        # uses. IN-3 owns moving that runtime onto the org's CRM connection.
        # The tile view reads the CRM row instead (`APP_OWNED_SERVICES`).
        "zoho-crm":      lambda s: bool(s.zoho_client_id and s.zoho_client_secret and s.zoho_refresh_token),
        "apollo":       lambda s: bool(s.apollo_api_key),
        "google-maps":   lambda s: bool(s.google_maps_api_key),
        "instantly":     lambda s: bool(s.instantly_api_key),
        "gmail-oauth":     lambda s: bool(s.gmail_oauth_client_id and s.gmail_oauth_client_secret),
        "microsoft-oauth": lambda s: bool(
            (s.msft_oauth_client_id and s.msft_oauth_client_secret)
            or (os.getenv("AUTH_MICROSOFT_ENTRA_ID_ID") and os.getenv("AUTH_MICROSOFT_ENTRA_ID_SECRET"))
        ),
        # WhatsApp is multi-account (wa_accounts) — its "connected" state is
        # NOT a process-wide env token, so the server-side env check is
        # deliberately False and the APIs-tab tile overrides `configured` from
        # the connected-number count on the client.
        "whatsapp":      lambda s: False,

        "smtp":          lambda s: bool(s.smtp_host and s.smtp_username),
        # IN-7: GitHub is a per-org connection. The deployment token is the
        # operator's, so it never reads as "configured" for a customer.
        # `integrations_status` and `/test` ask the org connection.
        "github":        lambda s: False,
        "serpapi":       lambda s: bool(getattr(s, "serpapi_api_key", "") or os.getenv("SERPAPI_API_KEY", "")),
        "apify":         lambda s: bool(getattr(s, "apify_api_token", "") or os.getenv("APIFY_API_TOKEN", "")),
        "anymailfinder": lambda s: bool(getattr(s, "anymailfinder_api_key", "") or os.getenv("ANYMAILFINDER_API_KEY", "")),
        # EM-G11b: its own key only. The Gmail service-account key is gone.
        "google-sheets": lambda s: bool(
            getattr(s, "google_sheets_sa_json_path", "") or os.getenv("GOOGLE_SHEETS_SA_JSON_PATH", "")
        ),
    }
    checker = checkers.get(service_name)
    if checker is None:
        # IN-D8 (WS-54 IN-1): an unknown service is NOT configured. It used to
        # answer True, so a typo or a service with no checker read as set up.
        return False
    try:
        return checker(settings)
    except Exception:  # noqa: BLE001
        return False


# ---------------------------------------------------------------------------
# .env file writer (dev / bare-metal deployments)
# ---------------------------------------------------------------------------

# 🔒 Layer C: ONLY a built-in guide key reaches the env file (security fix
# round 1, 2026-10-05). These three sets are derived from `_SETUP_GUIDES` and
# pinned by `tests/unit/test_integrations_env_hardening.py`.
#
# * `GUIDE_ENV_KEYS`: every key that a built-in guide declares.
# * `OPERATOR_ONLY_ENV_KEYS`: a guide key whose value is a URL, a host, a
#   domain, a port, a file path or an endpoint. A tenant route refuses it
#   with 403, and the operator sets it in the env file of the box. A
#   redirected Zoho accounts URL or SMTP host receives the deployment's
#   secrets on the next refresh. One key is named, not matched by a
#   suffix. ZOHO_REGION picks the Zoho data-centre domain.
#   GMAIL_DEFAULT_USER was the second named key (round 2). WS-17 EM-G11b
#   removed the Gmail guides that declared it, and `env_guard` still
#   refuses the name.
# * `BUILTIN_ENV_KEYS`: the allowlist. The guide keys minus the operator-only
#   keys minus the platform names (the mail-app keys). Configure and
#   `PUT /integrations/keys` store these keys as `integration` rows of the
#   organization. A key that a CUSTOM integration declares is stored as a
#   `custom` row. No route here writes the env (IN-0).
#   SMTP_USERNAME stays here on purpose. It is half of a credential pair with
#   SMTP_PASSWORD, and it names an account on the host that the operator
#   chose. It routes no request to a new host, and it selects no mailbox.
# * `RESERVED_SERVICE_IDS`: no custom integration may take one of these ids
#   (round 2). Configure stores a custom key under `custom:<service_id>:<key>`
#   with credential_type 'custom', and startup loads only 'integration' rows.
#
# The LLM provider keys left this path. Their writer is the BYOK-gated
# `POST /settings/llm/key` (`routes/settings.py`).
GUIDE_ENV_KEYS: frozenset[str] = frozenset(
    var["key"]
    for guide in _SETUP_GUIDES.values()
    for var in guide["env_vars"]
)
_OPERATOR_SUFFIXES = ("_URL", "_HOST", "_DOMAIN", "_PATH", "_ENDPOINT", "_DIR", "_PORT")
_OPERATOR_NAMED = frozenset({"ZOHO_REGION"})
OPERATOR_ONLY_ENV_KEYS: frozenset[str] = frozenset(
    k for k in GUIDE_ENV_KEYS if k.endswith(_OPERATOR_SUFFIXES) or k in _OPERATOR_NAMED
)
BUILTIN_ENV_KEYS: frozenset[str] = frozenset(
    k for k in GUIDE_ENV_KEYS
    if k not in OPERATOR_ONLY_ENV_KEYS and not env_guard.is_platform_env(k)
)
#: Each built-in env var, and the ``(service, suffix)`` of its store row. It is
#: read from ``acb_llm.key_store.INTEGRATION_ENV_MAP``, which the startup copy
#: also reads, so a key that configure or ``PUT /keys`` stores lands under the
#: one name that a reader uses (WS-54 IN-0 fix round 1). The old rule took the
#: suffix from the guide key and stripped ``<service>_``. That never matched a
#: service id with a hyphen, so ``ZOHO_CLIENT_ID`` went to
#: ``zoho-crm:zoho_client_id`` and no reader found it. Fence:
#: ``test_integrations_in0.py::test_configure_stores_the_name_the_startup_copy_reads``.
BUILTIN_PROVIDER: dict[str, tuple[str, str]] = {
    env: (svc, suffix)
    for svc, key_map in INTEGRATION_ENV_MAP.items()
    for suffix, env in key_map.items()
    if env in BUILTIN_ENV_KEYS
}
#: The ids of the mail apps (WS-17 EM-G7, O-GM-5). No tile offers a key of
#: either one, and the key store loads neither at startup. They stay
#: reserved, so a custom integration cannot take the name of a mail app.
MAIL_APP_SERVICE_IDS: frozenset[str] = frozenset({"gmail-oauth", "microsoft-oauth"})
#: The ids of the retired service-account Gmail path (WS-17 EM-G11b). No
#: guide, store row or resolver uses them now. They stay reserved, so a
#: custom integration cannot take the name of a Gmail service.
RETIRED_SERVICE_IDS: frozenset[str] = frozenset({"gmail", "gmail-send"})
#: The ids of the built-in integrations: the setup guides, the services
#: that the key store loads at startup, the mail apps and the retired ids.
#: A custom integration may not take one.
RESERVED_SERVICE_IDS: frozenset[str] = (
    frozenset(_SETUP_GUIDES) | frozenset(INTEGRATION_ENV_MAP)
    | MAIL_APP_SERVICE_IDS | RETIRED_SERVICE_IDS
)


def _find_env_file() -> Path:
    """Locate the repo-root .env file (next to the workspace pyproject.toml)."""
    # Walk up from this file's location.  The WORKSPACE root pyproject.toml
    # contains [tool.uv.workspace], distinguishing it from package-level ones.
    candidate = Path(__file__).resolve()
    for _ in range(10):
        candidate = candidate.parent
        pyproject = candidate / "pyproject.toml"
        if pyproject.exists():
            try:
                content = pyproject.read_text(encoding="utf-8")
                if "[tool.uv.workspace]" in content:
                    return candidate / ".env"
            except OSError:
                pass
    # Fallback: cwd
    return Path.cwd() / ".env"


def _upsert_env_var(env_path: Path, key: str, value: str) -> None:
    """Add or update KEY=VALUE in the .env file.  Creates the file if absent.

    🔒 It refuses first: ``env_guard.check_env_write`` raises
    ``EnvWriteRefused`` for a bad key, a value the file cannot hold, or a
    platform name. A route checks before this, to answer 400 or 403. This
    second check means a caller that forgets still cannot write.

    It splits the file on ``\\n`` only, and it reads and writes bytes, so no
    newline translation runs. ``str.splitlines`` also splits on U+2028,
    U+0085, ``\\r``, ``\\x0b`` and ``\\x0c``. With it, a line that already
    holds one of them became two real lines on the next rewrite of any key.
    """
    env_guard.check_env_write(key, value)
    text = env_path.read_bytes().decode("utf-8") if env_path.exists() else ""
    lines = text.split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    updated = False
    new_lines: list[str] = []
    for line in lines:
        stripped = line.strip()
        # Match KEY= or KEY =  (with optional surrounding quotes / spaces)
        if re.match(rf"^{re.escape(key)}\s*=", stripped):
            new_lines.append(f"{key}={value}")
            updated = True
        else:
            new_lines.append(line)
    if not updated:
        new_lines.append(f"{key}={value}")
    env_path.write_bytes(("\n".join(new_lines) + "\n").encode("utf-8"))


# ---------------------------------------------------------------------------
# Env-write hardening — layers A and B for a route, C for configure
# ---------------------------------------------------------------------------

#: What a caller reads when a write names a platform key (layer B).
PLATFORM_KEY_REFUSAL = (
    "These are platform settings of the deployment, and Integrations cannot "
    "set or remove them for any organization: {keys}. An operator sets them "
    "on the box."
)


def _is_platform_key(key: str) -> bool:
    """Layer B, for one key: no tenant route may write it. The save refuses it,
    and the discovery never offers it (task 7128)."""
    return env_guard.is_platform_env(key) or key.strip().upper() in OPERATOR_ONLY_ENV_KEYS


def _refuse_unsafe_env_writes(
    pairs: Iterable[tuple[str, str]], *, actor: str | None = None,
) -> None:
    """Refuse the whole request before any write. Layers A (400) and B (403).

    ``pairs`` holds each ``(env var name, value)`` that the route would write.
    Pass ``""`` as the value when the route writes no value (a delete, or a
    custom registration). The detail and the log name the keys and a
    character code, never a value, because a value is a credential.
    """
    pairs = [(str(k), str(v)) for k, v in pairs]
    malformed: list[str] = []
    for key, value in pairs:
        problem = env_guard.control_problem(key)
        where = "key"
        if problem is None:
            problem = env_guard.value_problem(value)
            where = "value"
        if problem:
            malformed.append(f"{key!r} ({where}: {problem})")
    if malformed:
        _log.warning(
            "integrations.env_write_refused", layer="A", refused=malformed, actor=actor,
        )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                "The env file cannot hold these writes: " + "; ".join(malformed)
                + ". Use printable ASCII with no space, quote, backslash or "
                "shell character."
            ),
        )
    platform = sorted({k.strip().upper() for k, _ in pairs if _is_platform_key(k)})
    if platform:
        _log.warning(
            "integrations.env_write_refused", layer="B", refused=platform, actor=actor,
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=PLATFORM_KEY_REFUSAL.format(keys=", ".join(platform)),
        )


#: WS-54 GH-7 (§7.6): the words of the 422 for a GitHub token sent to the
#: generic writers. The one writer is ``PUT /integrations/github/token``.
GITHUB_TOKEN_REFUSAL = "Connect GitHub in Integrations."


def _refuse_github_token_here(names: Iterable[str]) -> None:
    """422 when a configure or ``PUT /keys`` names ``GITHUB_TOKEN`` (GH-7).

    It runs before every other check of the route, so the answer is the same
    422 with BYOK on or off.
    """
    if any(str(n).strip().upper() == "GITHUB_TOKEN" for n in names):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=GITHUB_TOKEN_REFUSAL,
        )


def _refuse_provider_key_without_byok(names: Iterable[str]) -> None:
    """403 while BYOK is off, when a write names an LLM provider variable.

    The same guard as ``POST /settings/llm/key`` (``refuse_if_byok_disabled``).
    ``GITHUB_TOKEN`` is in ``_PROVIDER_ENV_MAP``, because it also routes the
    Copilot models, so the GitHub writers and ``PUT``/``DELETE`` take it too.
    """
    from gateway.routes.settings import _PROVIDER_ENV_MAP, refuse_if_byok_disabled

    _provider_vars = {v for v in _PROVIDER_ENV_MAP.values() if v}
    if any(str(n).strip().upper() in _provider_vars for n in names):
        refuse_if_byok_disabled()


def _guide_env_var(service: str, key_name: str) -> str | None:
    """The env var that a setup guide maps ``key_name`` to, or None.

    ``key_name`` is first read as a suffix of ``INTEGRATION_ENV_MAP``, the
    name of the store row (``client_id`` for ``ZOHO_CLIENT_ID``). The old
    guide suffix rule (``zoho_client_id``) still resolves, so a row that an
    older write named that way can still be found and deleted.
    """
    mapped = INTEGRATION_ENV_MAP.get(service, {}).get(key_name)
    guide_keys = {v["key"] for v in _SETUP_GUIDES.get(service, {}).get("env_vars", [])}
    if mapped and mapped in guide_keys:
        return str(mapped)
    for var in _SETUP_GUIDES.get(service, {}).get("env_vars", []):
        suffix = var["key"].lower().removeprefix(
            f"{service}_".upper().lower()
        ).replace("-", "_")
        if suffix == key_name:
            return var["key"]
    return None


async def _custom_key_services() -> dict[str, str]:
    """Each key that a registered custom integration declares, and its service.

    Layer C. A custom key goes to the per-organization store under
    ``custom:<service_id>:<key in lower case>`` with credential_type
    ``custom``, and NEVER to ``os.environ`` or the env file. When two
    definitions declare one key, the oldest one names it. It runs the SAME
    query as ``integration_status`` and ``list_custom_apis``. A failed read
    answers an empty map, so a custom key is refused and never accepted on a
    guess.

    🔒 A row whose ``service_id`` is a built-in id (``RESERVED_SERVICE_IDS``)
    is skipped (round 2). Registration refuses such an id, so only a row
    written straight into the table, or before the fix, can hold one.
    """
    try:
        rows = await _custom_api_sql(
            "SELECT * FROM custom_api_definitions ORDER BY created_at"
        )
    except Exception as exc:
        _log.warning("integrations.custom_keys_unreadable", error=str(exc))
        return {}
    services: dict[str, str] = {}
    for row in rows:
        if str(row.get("service_id", "")) in RESERVED_SERVICE_IDS:
            _log.warning(
                "integrations.custom_row_reserved_id", service_id=row.get("service_id"),
            )
            continue
        for var in _keyed_entries(row.get("env_vars")):
            services.setdefault(var["key"], str(row.get("service_id", "")))
    return services


# ---------------------------------------------------------------------------
# Request / response models
# ---------------------------------------------------------------------------

class IntegrationVar(BaseModel):
    key: str
    value: str


class ConfigureRequest(BaseModel):
    vars: list[IntegrationVar]


class DevicePollRequest(BaseModel):
    device_code: str


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

@router.get("/status")
async def integration_status(
    agent: str | None = None,
    user: UserContext = Depends(get_current_user),
) -> list[dict[str, Any]]:
    """Return integration status for a named agent (or all integrations).

    Query params:
        agent: bare agent name (e.g. "sales-prospector").
               If omitted, returns status for all registered integrations.

    Response items:
        {service, label, configured, description, setup_url, docs_url,
         instructions, env_vars, missing_keys}
    """
    settings = get_settings()

    # Determine which services to check
    if agent:
        from gateway.routes.agent import _AGENT_REGISTRY  # noqa: PLC0415
        from gateway.routes.agent import _load_dynamic_agents

        # Search static registry first, then dynamic agents from agents.json
        entry = next((e for e in _AGENT_REGISTRY if e["name"] == agent), None)
        if entry is None:
            entry = next((e for e in _load_dynamic_agents() if e["name"] == agent), None)
        if entry is None:
            raise HTTPException(
                status_code=404,
                detail=f"Agent {agent!r} not in registry.",
            )
        agent_services = entry.get("integrations", [])
        optional_services: set[str] = set(entry.get("optional_integrations", []))
        # github is always a system-level prerequisite — every agent needs repo cloning.
        # Show it first so users set it up before other integrations.
        services = ["github"] + [s for s in agent_services if s != "github"]
        # Include optional integrations at the end
        for svc in entry.get("optional_integrations", []):
            if svc not in services:
                services.append(svc)
    else:
        services = list(_SETUP_GUIDES.keys())
        optional_services = set()

    # Fetch all integration keys from the encrypted DB store for source tracking
    try:
        from acb_llm.key_store import get_key_store
        store = get_key_store()
        db_keys_by_service: dict[str, list[str]] = {}
        all_int_keys = await store.get_by_type(
            "integration", organization_id=current_tenant()
        )
        for provider in all_int_keys:
            if ":" in provider:
                svc, suffix = provider.split(":", 1)
                db_keys_by_service.setdefault(svc, []).append(suffix)
        custom_keys_by_service = await _stored_custom_keys(store)
    except Exception:
        db_keys_by_service = {}
        custom_keys_by_service = {}

    result = []
    for svc in services:
        guide = _SETUP_GUIDES.get(svc, {})
        configured = _is_configured(svc, settings)
        github_coverage: dict[str, Any] | None = None
        if svc == "github":
            configured = await _github_connected()
            # Fix round 1, item 3: "configured" is for each USE. The App reads
            # pull requests and checks, but not a private agent repository
            # (G-9). So the agent wizard asks: can this org read the agent's
            # repository? Only a token row can.
            github_coverage = {"pull_requests": configured}
            if agent:
                reach = await _github_agent_repo_reach()
                github_coverage.update(reach)
                configured = bool(reach["agent_repo"])
        app_owned = svc in APP_OWNED_SERVICES
        # The tile view reads the app's row. AGENT mode keeps the env check,
        # because the agent runtime still reads the operator env until IN-3.
        if app_owned and not agent:
            configured = await _app_connected(svc)
        # 🔒 A form offers only the keys that a tenant may write
        # (`BUILTIN_ENV_KEYS`). The rest go to `operator_env_vars`, which the
        # Integrations page shows read-only: the operator sets them on the box.
        # Without the split, the agent wizard and the setup card, which save
        # only when every field is filled, would send a key that layer B
        # refuses, and the whole save would fail.
        tenant_vars = [
            v for v in guide.get("env_vars", []) if v["key"] in BUILTIN_ENV_KEYS
        ]
        operator_vars = [
            {"key": v["key"], "label": v["label"]}
            for v in guide.get("env_vars", []) if v["key"] not in BUILTIN_ENV_KEYS
        ]
        # GitHub connects through its card (WS-54 GH-3, GH-7), never a key
        # form, so the tile names no missing key.
        if svc == "github":
            missing_keys = []
        else:
            missing_keys = (
                []
                if configured
                else [
                    v["key"]
                    for v in tenant_vars
                    if not os.getenv(v["key"], "").strip()
                ]
            )
        # The app connects it, so the tile offers no key and names no key.
        if app_owned:
            tenant_vars, operator_vars, missing_keys = [], [], []

        # Determine which keys are stored in the encrypted DB
        db_stored_keys = [] if app_owned else db_keys_by_service.get(svc, [])

        # Determine storage source for display
        if app_owned and not agent:
            storage = "app" if configured else "none"
        elif db_stored_keys:
            storage = "encrypted-db"
        elif configured:
            storage = "env-file"
        else:
            storage = "none"

        result.append(
            {
                "service": svc,
                "label": guide.get("label", svc),
                "configured": configured,
                "mandatory": svc not in optional_services,
                "description": guide.get("description", ""),
                "uses": guide.get("uses", []),
                "setup_url": guide.get("setup_url", ""),
                "docs_url": guide.get("docs_url", ""),
                "instructions": guide.get("instructions", ""),
                "env_vars": tenant_vars,
                "operator_env_vars": operator_vars,
                "missing_keys": missing_keys,
                "db_keys": db_stored_keys,
                "storage": storage,
                "category": _GUIDE_CATEGORIES.get(svc, "custom"),
                "is_custom": False,
                **({"github_coverage": github_coverage} if github_coverage is not None else {}),
            }
        )

    # Merge user-added custom API definitions from DB
    try:
        custom_rows = await _custom_api_sql(
            "SELECT * FROM custom_api_definitions ORDER BY created_at"
        )
        known = {r["service"] for r in result} | RESERVED_SERVICE_IDS
        for row in custom_rows:
            if row["service_id"] in known:
                continue  # skip if service_id conflicts with built-in
            result.append(_custom_status_row(row, custom_keys_by_service))
    except Exception:
        pass  # graceful degradation if table doesn't exist yet

    return result


async def _stored_custom_keys(store: Any) -> dict[str, list[str]]:
    """The custom keys that this organization holds, by service id.

    They are the rows of credential_type ``custom``, named
    ``custom:<service_id>:<key in lower case>`` (round 2).
    """
    keys: dict[str, list[str]] = {}
    rows = await store.get_by_type(CUSTOM_INTEGRATION_TYPE, organization_id=current_tenant())
    for provider in rows:
        parts = provider.split(":", 2)
        if len(parts) == 3 and parts[0] == "custom":
            keys.setdefault(parts[1], []).append(parts[2])
    return keys


#: API-6 (task 3792) and API-6b (bug 3766). A custom row from "Add API" stores
#: keys, and no chat path reads them. Each custom row says so, for each org and
#: with no flag. The text names the way that works: an MCP server.
CUSTOM_ROW_CHAT_USE: dict[str, Any] = {
    "usable": False,
    "note": (
        "The chat cannot use a custom API yet. To use this service in the chat, "
        "add its MCP server in Integrations."
    ),
}


#: Bug 3766 (S1f): the 400 of a definition with an entry that names no key.
CUSTOM_API_ENTRY_WITHOUT_KEY = (
    "Each entry of env_vars must have a key name, such as ACME_API_KEY. Add the "
    "key name, or remove the entry."
)


def _has_key_name(entry: Any) -> bool:
    """True when one ``env_vars`` entry names a key."""
    if not isinstance(entry, dict):
        return False
    key = entry.get("key")
    return isinstance(key, str) and bool(key.strip())


def _keyed_entries(stored: Any) -> list[dict[str, Any]]:
    """The entries of a stored ``env_vars`` value that name a key.

    A stored value that is not a list has no entry. So one bad row raises no
    error in a reader.
    """
    if not isinstance(stored, list):
        return []
    return [entry for entry in stored if _has_key_name(entry)]


def _custom_status_row(
    row: dict[str, Any], custom_keys_by_service: dict[str, list[str]],
) -> dict[str, Any]:
    """The status of one custom integration.

    🔒 A custom key lives in the store of the organization
    (``custom:<service_id>:<key in lower case>``), and never in the env since
    2026-10-05. A value that an older env write left still counts.

    A definition with no key (a public API) needs nothing, so it is
    configured, and its storage is ``none``.

    🔒 Each row carries ``chat_use`` with ``usable`` false. So ``configured``
    true never reads as usable in the chat (bug 3766).
    """
    svc = row["service_id"]
    stored = row.get("env_vars") or []
    # A stored entry with no key name is skipped, so one bad entry removes no
    # row from the list. A row with only bad entries is not set up.
    env_vars = _keyed_entries(stored)
    custom_db = custom_keys_by_service.get(svc, [])

    def _held(key: str) -> bool:
        return key.lower() in custom_db or bool(os.getenv(key, ""))

    configured = bool(env_vars or not stored) and all(_held(v["key"]) for v in env_vars)
    missing = [v["key"] for v in env_vars if not _held(v["key"])]
    in_env = bool(env_vars) and configured
    storage = "encrypted-db" if custom_db else ("env-file" if in_env else "none")
    return {
        "service": svc,
        "label": row.get("label", svc),
        "configured": configured,
        "mandatory": False,
        "description": row.get("description", ""),
        "domain": row.get("domain", ""),
        "uses": [],
        "setup_url": row.get("setup_url", ""),
        "docs_url": row.get("docs_url", ""),
        "instructions": row.get("instructions", ""),
        "env_vars": env_vars,
        "operator_env_vars": [],
        "missing_keys": missing,
        "db_keys": custom_db,
        "storage": storage,
        "category": row.get("category", "custom"),
        "is_custom": True,
        "chat_use": dict(CUSTOM_ROW_CHAT_USE),
    }


@router.post(
    "/configure",
    dependencies=[require_role(UserRole.EXECUTIVE, UserRole.AGENT), _REQUIRE_MANAGE],
)
async def configure_integrations(
    req: ConfigureRequest,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Write integration credentials to the store of the caller's organization.

    Credentials are encrypted at rest with the same ACB_MASTER_KEY used
    for LLM provider keys. 🔒 Nothing goes to ``os.environ`` or to the env
    file (WS-54 IN-0, D96.3). A failed store write answers 503, because the
    store is the only place a value goes.

    🔒 Layers A (400), B (403) and C (422) refuse the WHOLE request before
    any write (2026-10-05). A value is stored with its surrounding space
    removed.

    🔒 Layer C, round 1: a key in ``BUILTIN_ENV_KEYS`` is stored as an
    ``integration`` row, and the answer lists it under ``written``. A key that
    a registered CUSTOM integration declares is stored as a ``custom`` row,
    and the answer lists it under ``store_only``. Any other key is 422.

    WS-54 GH-7: ``GITHUB_TOKEN`` is 422 here, before any other check. The
    one writer of a pasted token is ``PUT /integrations/github/token``.
    """
    _refuse_github_token_here(v.key for v in req.vars)
    # Layers A and B, over every key and value of the request.
    _refuse_unsafe_env_writes(
        ((v.key, v.value.strip()) for v in req.vars), actor=user.email,
    )

    # Validate all keys — allow known keys OR any valid SCREAMING_SNAKE_CASE name
    # (custom APIs define their own env var names)
    _env_var_re = re.compile(r"^[A-Z][A-Z0-9_]{1,100}$")
    illegal = [
        v.key for v in req.vars
        if v.key not in BUILTIN_ENV_KEYS and not _env_var_re.fullmatch(v.key)
    ]
    if illegal:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=(
                f"Invalid env var key(s): {illegal}. "
                "Keys must be SCREAMING_SNAKE_CASE (A-Z, 0-9, underscore)."
            ),
        )

    # Layer C: a key outside the built-in allowlist must be declared by a
    # registered custom integration, and then it goes to the store only. The
    # custom read runs only when a key is outside the allowlist.
    custom_services: dict[str, str] = {}
    if any(v.key not in BUILTIN_ENV_KEYS for v in req.vars):
        custom_services = await _custom_key_services()
    undeclared = sorted({
        v.key for v in req.vars
        if v.key not in BUILTIN_ENV_KEYS and v.key not in custom_services
    })
    if undeclared:
        _log.warning(
            "integrations.env_write_refused", layer="C", refused=undeclared,
            actor=user.email,
        )
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=(
                f"No integration declares these keys: {undeclared}. Register "
                "a custom integration that declares a key before you set it."
            ),
        )

    # ── BYOK off: this is the SECOND door to a provider key ────────────────
    #
    # `POST /settings/llm/key` is the front door, and this endpoint is a
    # second door to the same provider variables. The workbench route that
    # once sent the front door's misses here (`api/settings/llm/key/route.ts`)
    # was deleted in #145. A direct gateway call still reaches both doors, so
    # guarding only the front door would leave this one open.
    #
    # Only the LLM provider variables are refused. Every other integration
    # credential (Slack, GitHub OAuth, WhatsApp and the rest) is untouched,
    # because BYOK is about who supplies the MODEL, not about integrations.
    # One helper holds the rule for every route here
    # (`_refuse_provider_key_without_byok`).
    _refuse_provider_key_without_byok(v.key for v in req.vars)


    written: list[str] = []
    db_written: list[str] = []
    store_only: list[str] = []
    from acb_llm.key_store import get_key_store
    store = get_key_store()

    for var in req.vars:
        value = var.value.strip()
        if not value:
            continue  # skip empties

        # 0. A custom key: the store of this organization, as a `custom` row.
        #    A failed put is an error, because the store is the only place
        #    the value goes. The `custom:` name and the 'custom' type keep it
        #    out of every built-in slot, and the startup load reads only
        #    'integration' rows (round 2).
        if var.key not in BUILTIN_ENV_KEYS:
            custom_svc = custom_services[var.key]
            provider = f"custom:{custom_svc}:{var.key.lower()}"
            try:
                await store.put(
                    provider,
                    value,
                    credential_type=CUSTOM_INTEGRATION_TYPE,
                    service=custom_svc,
                    organization_id=current_tenant(),
                )
            except Exception as exc:
                _log.warning(
                    "integrations.custom_store_failed", key=var.key, error=str(exc),
                )
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail=f"Could not store {var.key} for this organization.",
                ) from None
            db_written.append(provider)
            store_only.append(var.key)
            _log.info("integrations.configure_custom", key=var.key, actor=user.email)
            continue

        # 1. A built-in key: the store of this organization, as an
        #    `integration` row. 🔒 IN-0: nothing goes to `os.environ` or the
        #    env file, because each has one value for the whole deployment.
        #    So a failed put answers 503. Before IN-0 it was swallowed, and
        #    the env write carried the value. Now a swallowed failure would
        #    answer 200 with nothing written. Layer C makes every key here a
        #    built-in key, so `BUILTIN_PROVIDER` always holds it, under the
        #    name that the startup copy reads. `GITHUB_TOKEN` never reaches
        #    here: `_refuse_github_token_here` refused it above (GH-7).
        svc, suffix = BUILTIN_PROVIDER[var.key]
        provider = f"{svc}:{suffix}"
        try:
            await store.put(
                provider,
                value,
                credential_type="integration",
                service=svc,
                organization_id=current_tenant(),
            )
        except Exception as exc:
            _log.warning(
                "integrations.db_write_failed",
                key=var.key,
                provider=provider,
                error=str(exc),
            )
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=f"Could not store {var.key} for this organization.",
            ) from None
        db_written.append(provider)
        written.append(var.key)
        _log.info(
            "integrations.configure",
            key=var.key,
            actor=user.email,
        )

    return {
        "written": written,
        "db_stored": db_written,
        "store_only": store_only,
        "storage": "Credentials stored in encrypted Postgres for this organization.",
    }


# ---------------------------------------------------------------------------
# /integrations/keys — individual credential CRUD (mirrors /settings/llm/key)
# ---------------------------------------------------------------------------

class IntegrationKeyRequest(BaseModel):
    service: str        # e.g. "zoho-crm", "apollo"
    key_name: str       # e.g. "client_id", "api_token", "api_key"
    value: str          # plain-text credential value


class IntegrationKeyDelete(BaseModel):
    service: str
    key_name: str


@router.get("/keys")
async def list_integration_keys(
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """List all stored integration credentials (values NOT revealed).

    Returns {service: [key_names], ...} — which services have which keys
    stored in the encrypted DB.  Values are never returned by this endpoint.
    """
    from acb_llm.key_store import get_key_store
    store = get_key_store()
    all_integration_keys = await store.get_by_type(
        "integration", organization_id=current_tenant()
    )

    # Group by service
    by_service: dict[str, list[str]] = {}
    for provider in all_integration_keys:
        if ":" in provider:
            svc, suffix = provider.split(":", 1)
            by_service.setdefault(svc, []).append(suffix)

    return {
        "services": by_service,
        "total_keys": len(all_integration_keys),
        "storage": "encrypted-postgres",
    }


@router.put("/keys", dependencies=[_REQUIRE_MANAGE])
async def put_integration_key(
    req: IntegrationKeyRequest,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Store or update a single integration credential in the encrypted DB.

    🔒 It writes the store of the caller's organization only, and never
    ``os.environ`` or the env file (WS-54 IN-0, D96.3).

    🔒 Layers A (400) and B (403) run before the store write (2026-10-05).
    The value is written with its surrounding space removed.
    """
    value = req.value.strip()
    if not value:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="value cannot be empty",
        )

    # Validate the service is known
    if req.service not in _SETUP_GUIDES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"Unknown service: {req.service!r}. "
                f"Known: {sorted(_SETUP_GUIDES.keys())}"
            ),
        )

    # Find the env var for this key
    guide = _SETUP_GUIDES[req.service]
    env_var = _guide_env_var(req.service, req.key_name)

    if env_var is None:
        known_keys = [
            BUILTIN_PROVIDER[v["key"]][1]
            for v in guide["env_vars"] if v["key"] in BUILTIN_PROVIDER
        ]
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"Unknown key_name {req.key_name!r} for service "
                f"{req.service!r}. Known keys: {known_keys}"
            ),
        )

    # WS-54 GH-7: a pasted GitHub token has ONE writer,
    # `PUT /integrations/github/token`. Refused before any other check.
    _refuse_github_token_here([env_var])
    # Layers A and B, before the store write. Then the BYOK gate.
    _refuse_unsafe_env_writes([(env_var, value)], actor=user.email)
    _refuse_provider_key_without_byok([env_var])

    # Store in encrypted DB, for this organization only. 🔒 IN-0: the env var
    # and the env file are NOT written. Each has one value for the whole
    # deployment, so that write replaced the key of every other organization.
    # The row takes the name that the startup copy reads (`BUILTIN_PROVIDER`).
    # Layer B passed, so `env_var` is a built-in key.
    if env_var not in BUILTIN_PROVIDER:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"{env_var} is not a key that an integration can store.",
        )
    svc, suffix = BUILTIN_PROVIDER[env_var]
    provider = f"{svc}:{suffix}"
    from acb_llm.key_store import get_key_store
    store = get_key_store()
    await store.put(
        provider,
        value,
        credential_type="integration",
        service=svc,
        organization_id=current_tenant(),
    )

    _log.info(
        "integrations.key_put",
        service=req.service,
        key_name=req.key_name,
        provider=provider,
        actor=user.email,
    )

    return {
        "ok": True,
        "service": req.service,
        "key_name": req.key_name,
        "provider": provider,
        "env_var": env_var,
        "storage": "encrypted-postgres",
    }


@router.delete("/keys", dependencies=[_REQUIRE_MANAGE])
async def delete_integration_key(
    req: IntegrationKeyDelete,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Remove a single integration credential from the encrypted DB.

    🔒 It deletes the row of the caller's organization only. It does not
    unset the env var (WS-54 IN-0), because that unset the value for every
    organization on the box.

    🔒 Layer B (403) runs before the store delete (2026-10-05). A platform
    name such as a mail-app key is refused, and nothing is deleted.
    """
    if req.service not in _SETUP_GUIDES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unknown service: {req.service!r}",
        )

    popped = _guide_env_var(req.service, req.key_name)
    if popped is not None:
        _refuse_unsafe_env_writes([(popped, "")], actor=user.email)
        _refuse_provider_key_without_byok([popped])

    provider = f"{req.service}:{req.key_name}"
    if popped == "GITHUB_TOKEN":
        # IN-7: the token is the org connection. This deletes it, and any old row.
        await github_connection.disconnect(_github_org())
    else:
        from acb_llm.key_store import get_key_store
        store = get_key_store()
        await store.delete(provider, organization_id=current_tenant())

    _log.info(
        "integrations.key_deleted",
        service=req.service,
        key_name=req.key_name,
        actor=user.email,
    )

    return {
        "ok": True,
        "service": req.service,
        "key_name": req.key_name,
        "deleted": True,
    }


# ---------------------------------------------------------------------------
# /integrations/discover — AI-powered API credential schema discovery
# ---------------------------------------------------------------------------

class DiscoverRequest(BaseModel):
    query: str  # e.g. "Notion", "Slack", "HubSpot"


@router.post("/discover", dependencies=[_REQUIRE_MANAGE])
async def discover_api(
    req: DiscoverRequest,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Use LLM (+ optional web search) to generate an API integration schema.

    The returned definition can be reviewed, then saved via
    POST /integrations/custom and credentials entered via
    POST /integrations/configure.

    The model call goes through the Console (``acb_llm.client.complete``),
    never to a vendor directly (task 2449 A6, D90 clause 3).

    **API-8a S4b** (``api_connections.md`` §2.14, task 4891). For each org,
    the call names the app :data:`DISCOVER_APP` and the feature
    :data:`DISCOVER_FEATURE` on the meter, and a 402 of the Router answers
    402 ``no_credits``. With ``API_DISCOVERY_ORGS`` off, the answer does not
    change. With it on, each result also has ``host`` (a bare public host,
    else empty) and ``openapi_url`` (an address that passes rule 1 of the
    fetch, else empty). The route fetches neither. Fences:
    ``tests/unit/test_integrations_discover_routed.py`` and
    ``tests/unit/test_api_discovery_ai.py``.
    """
    from acb_common.api_connections_flag import api_discovery_allowed

    extended = api_discovery_allowed(user.organization_id)
    if not req.query.strip():
        raise HTTPException(status_code=400, detail="query cannot be empty")

    query = req.query.strip()

    # 1. Optional web search enhancement via SerpAPI
    web_context = ""
    settings_obj = get_settings()
    serpapi_key = (
        getattr(settings_obj, "serpapi_api_key", "")
        or os.getenv("SERPAPI_API_KEY", "")
    )
    if serpapi_key:
        try:
            async with httpx.AsyncClient(timeout=8) as client:
                r = await client.get(
                    "https://serpapi.com/search.json",
                    params={
                        "q": f"{query} API developer documentation authentication",
                        "num": 3,
                        "api_key": serpapi_key,
                    },
                )
                data = r.json()
                results = data.get("organic_results", [])[:3]
                web_context = "\n".join(
                    f"- {res.get('title', '')}: {res.get('snippet', '')} — "
                    f"{res.get('link', '')}"
                    for res in results
                )
        except Exception as exc:
            _log.debug("discover.web_search_failed", error=str(exc))

    # 2. Build LLM prompt — request array to support multi-API companies
    web_section = f"\nRelevant search results:\n{web_context}\n" if web_context else ""
    prompt = (
        f'You are an API integration expert. The user wants to connect to: "{query}".\n'
        + web_section
        + r"""Return ONLY a valid JSON array of 1-6 relevant API integration definitions.

Rules for the query:
- If the query is a specific product ("Notion", "Stripe") → return 1-2 results
- If it is a company with multiple APIs ("Google", "Microsoft", "Atlassian", "Meta")
  → return their major distinct APIs (e.g. Google: Sheets, Maps, Gmail, Drive, Calendar)
- Include only genuinely distinct APIs that require separate credentials

Each item in the array must have EXACTLY these fields:
{
  "service_id": "lowercase-hyphens, e.g. google-sheets",
  "label": "Human Readable Name",
  "category": "crm|email|productivity|search|prospecting|analytics|communication|payments|storage|custom",
  "description": "One sentence what this API does",
  "domain": "main domain for logo, e.g. sheets.google.com or notion.so",
  "setup_url": "https://... URL to get credentials",
  "docs_url": "https://... URL to API documentation",
  "instructions": "Numbered steps to get the API key",
  "env_vars": [
    {"key": "SERVICE_API_KEY", "label": "API Key", "sensitive": true}
  ]
}

- env var keys: SCREAMING_SNAKE_CASE, e.g. NOTION_API_TOKEN, SLACK_BOT_TOKEN
- env_vars: use [] for a public API that needs no key
- sensitive=true for secrets/tokens; sensitive=false for plain URLs/IDs
- env_vars: list each value that the service needs, also the address of the customer's own server
- domain: base domain only, no https://, used for logo fetching
- Return ONLY the JSON array, no markdown fences, no extra text"""
    )
    if extended:
        prompt += _DISCOVER_DRAFT_FIELDS

    # 3. Call the model through the Console (task 2449 A6).
    #
    # 🔴 This was a direct `litellm.acompletion` loop over four hard-coded
    # models. The tenant plane holds no provider key (owner rule, 2026-11-08),
    # so all four failed, and the member read the vendor's raw 401: "x-api-key
    # header is required". `complete` sends the TIER to the Console, which
    # owns the keys, the failover across models and the bill.
    from acb_common._log import automation_agent_scope, bind_run_context, run_context_scope
    from acb_llm.client import LLMTier, complete
    from acb_llm.routed import RoutedRefusal

    try:
        # S4b: the app and the feature of the call reach the usage row of the
        # Console. The member stays as the session bound it.
        with run_context_scope():
            bind_run_context(app=DISCOVER_APP)
            with automation_agent_scope(DISCOVER_FEATURE):
                content = await complete(
                    tier=LLMTier.TIER_2,
                    messages=[{"role": "user", "content": prompt}],
                    max_tokens=2400,
                    job="structured",
                )
    except RoutedRefusal as exc:
        if exc.status != 402:
            raise _discover_failed(exc, query, user.email) from exc
        _log.warning("integrations.discover_no_credits", actor=user.email)
        raise HTTPException(
            status_code=402,
            detail={"code": "no_credits", "message": DISCOVER_NO_CREDITS},
        ) from None
    except Exception as exc:
        # ⚠️ The vendor text goes to the log, never to the member. `ref` lets
        # an operator find this line from what the member reads out.
        raise _discover_failed(exc, query, user.email) from exc

    left_out: list[str] = []
    results = _discovered_definitions(content, left_out)
    if not results and left_out:
        # Each definition asked only for keys that the save refuses. "Try
        # again" would send the member in a circle (task 7128).
        _log.info("integrations.discover_none_can_save", query=query, actor=user.email)
        raise HTTPException(status_code=422, detail=DISCOVER_NONE_CAN_SAVE)
    if not results:
        _log.warning(
            "integrations.discover_unreadable",
            query=query,
            answer_head=(content or "")[:200],
            actor=user.email,
        )
        raise HTTPException(
            status_code=502,
            detail=(
                "AI discovery could not make an API list for that name. "
                "Try again, or type the product name, such as \"Salesforce CRM\"."
            ),
        )
    _log.info(
        "integrations.discover",
        query=query,
        count=len(results),
        service_ids=[r.get("service_id") for r in results],
        actor=user.email,
    )
    if extended:
        results = [_with_draft_fields(r) for r in results]
    return {
        "ok": True,
        "results": results,
        "query": query,
        "web_enhanced": bool(web_context),
        # The services that need only values that the save refuses.
        "left_out": left_out,
        # A saved key does not connect the chat, and the window says so.
        "chat_use": dict(CUSTOM_ROW_CHAT_USE),
    }


#: Task 7128: the service needs only values that no member may save here. An
#: address is one cause, and a key of the platform is another, so it names none.
DISCOVER_NONE_CAN_SAVE = (
    "This form cannot save the values that this service needs. "
    "If the service has an MCP server, add that server in Integrations."
)


#: The app and the feature of the discovery call on the meter (API-8a S4b).
DISCOVER_APP = "integrations"
DISCOVER_FEATURE = "integrations.discover"
DISCOVER_NO_CREDITS = (
    "Your organization has no AI credits left, so AI discovery made no list. "
    "An admin can add credits."
)
#: The two fields that the prompt asks for with ``API_DISCOVERY_ORGS`` on.
_DISCOVER_DRAFT_FIELDS = (
    "\n\nEach item also has two more fields:\n"
    '- "host": the host name of the API only, such as api.notion.com, or ""\n'
    '- "openapi_url": the https address of the OpenAPI document of the API, or ""'
)


def _with_draft_fields(item: dict[str, Any]) -> dict[str, Any]:
    """*item* with ``host`` and ``openapi_url`` (API-8a S4b). ``host`` is a
    bare public host (``api_document.public_host``), else empty.
    ``openapi_url`` passes rule 1 of the fetch (``plain_https_url``), else
    empty. Nothing fetches either value."""
    from gateway.connections.api_document import public_host
    from gateway.connections.api_org_rules import plain_https_url

    host, url = item.get("host"), item.get("openapi_url")
    return {
        **item,
        "host": str(host).lower() if public_host(host) else "",
        "openapi_url": url if isinstance(url, str) and plain_https_url(url) else "",
    }


def _discover_failed(exc: Exception, query: str, actor: str | None) -> HTTPException:
    """The 502 of a discovery call that failed. The vendor text goes to the
    log, never to the member."""
    from acb_llm.run_errors import classify_run_error, run_ref

    ref = run_ref()
    _log.warning(
        "integrations.discover_failed",
        ref=ref,
        code=classify_run_error(exc),
        error=str(exc)[:500],
        query=query,
        actor=actor,
    )
    return HTTPException(
        status_code=502,
        detail=(
            "AI discovery could not reach the AI model just now. "
            f"Try again in a minute. Reference: {ref}."
        ),
    )


def _discovered_definitions(
    content: str, left_out: list[str] | None = None,
) -> list[dict[str, Any]]:
    """The model's answer as a list of API definitions. Empty when unreadable.

    The model may wrap the JSON in a markdown fence, and it may answer one
    object in place of an array. An item without ``service_id`` and ``label``
    is dropped, and so is an item with no ``env_vars`` list. An empty list is
    legal: a public API needs no key. An entry with no key name is dropped. An
    item whose entries are all dropped goes too, so it does not read as public.

    🔒 An entry whose key the save refuses is dropped (task 7128), by the one rule
    of the save: ``env_guard`` and ``_is_platform_key``. Its label goes to
    ``not_saved`` of the item, so the window can say that it does not ask for
    it. *left_out* collects the label of each item with no entry left.
    """
    body = "\n".join(
        ln for ln in (content or "").splitlines() if not ln.strip().startswith("```")
    ).strip()
    try:
        parsed = json.loads(body)
    except json.JSONDecodeError:
        return []
    if isinstance(parsed, dict):
        parsed = [parsed]
    if not isinstance(parsed, list):
        return []
    found: list[dict[str, Any]] = []
    for item in parsed:
        if not (
            isinstance(item, dict)
            and item.get("service_id") and item.get("label")
            and isinstance(item.get("env_vars"), list)
        ):
            continue
        named = [v for v in item["env_vars"] if _has_key_name(v)]
        entries = [v for v in named if _can_save_key(v["key"])]
        blocked = [v for v in named if not _can_save_key(v["key"])]
        if blocked and not entries and left_out is not None:
            left_out.append(str(item["label"])[:80])
        if entries or not item["env_vars"]:
            # A `not_saved` of the model never passes.
            clean = {k: v for k, v in item.items() if k != "not_saved"}
            if blocked:
                clean["not_saved"] = [str(v.get("label") or v["key"])[:80] for v in blocked]
            found.append(_without_unsafe_links({**clean, "env_vars": entries}))
    return found


def _can_save_key(key: str) -> bool:
    """True when ``create_custom_api`` takes *key*: layers A and B."""
    return env_guard.control_problem(key) is None and not _is_platform_key(key)


# ---------------------------------------------------------------------------
# The links of a definition (bug 3766, S1c)
# ---------------------------------------------------------------------------
# A model writes `setup_url`, `docs_url` and `domain`. The console puts the two
# URLs in `href`, and it puts the domain in the logo URLs.

_HOST_LABEL = r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
_BARE_HOST_RE = re.compile(rf"{_HOST_LABEL}(?:\.{_HOST_LABEL})*")


def _is_https_url(value: str) -> bool:
    """True for an ``https://`` URL with a host, no space and no backslash.

    The host part is ASCII, with no ``@`` and no ``%``. User information such as
    ``https://good.com@evil.com/`` hides the real host, and so do an encoded
    character and a letter that looks like another letter.
    """
    if "\\" in value or any(ch.isspace() or not ch.isprintable() for ch in value):
        return False
    try:
        parts = urlsplit(value)
        host = parts.hostname
    except ValueError:
        return False
    netloc = parts.netloc
    if "@" in netloc or "%" in netloc or not netloc.isascii():
        return False
    return parts.scheme == "https" and bool(host)


def _is_bare_host(value: str) -> bool:
    """True for a host name only: no scheme, port, path, query or user."""
    return len(value) <= 253 and _BARE_HOST_RE.fullmatch(value) is not None


#: Each link field, its check, and the words of the 400. Empty is always legal.
_LINK_FIELDS: tuple[tuple[str, Any, str], ...] = (
    ("setup_url", _is_https_url,
     "The setup URL must start with https://. Type a full https address, or "
     "leave the field empty."),
    ("docs_url", _is_https_url,
     "The documentation URL must start with https://. Type a full https "
     "address, or leave the field empty."),
    ("domain", _is_bare_host,
     "The domain must be a host name only, such as notion.so. Remove https://, "
     "each path and each port, or leave the field empty."),
)


def _without_unsafe_links(item: dict[str, Any]) -> dict[str, Any]:
    """A discovered definition with each unsafe link field set to empty.

    So the console never draws an unsafe link, and the save of a discovered
    definition does not fail on a link that the model wrote badly.
    """
    clean = dict(item)
    for field, is_safe, _words in _LINK_FIELDS:
        if field in clean:
            value = clean[field]
            value = value.strip() if isinstance(value, str) else ""
            clean[field] = value if value and is_safe(value) else ""
    return clean


# ---------------------------------------------------------------------------
# /integrations/custom — CRUD for user-defined API definitions
# ---------------------------------------------------------------------------

class CustomApiDef(BaseModel):
    service_id: str
    label: str
    category: str = "custom"
    description: str = ""
    domain: str = ""
    setup_url: str = ""
    docs_url: str = ""
    instructions: str = ""
    env_vars: list[dict[str, Any]] = []


async def _key_of_another_custom_api(req: CustomApiDef) -> tuple[str, str] | None:
    """``(key, service_id)`` when another custom definition of the bound org
    declares a key of *req*, or None.

    Bug 3766 (S1e). One key name has one owner, the oldest definition
    (``_custom_key_services``). So the key of a second API went into the slot
    of the first one. A failed read answers the fixed store message, and
    nothing is saved.
    """
    keys = {v["key"] for v in req.env_vars}
    if not keys:
        return None
    try:
        rows = await _custom_api_sql(
            "SELECT service_id, env_vars FROM custom_api_definitions ORDER BY created_at"
        )
    except Exception as exc:
        raise _custom_api_failed("create", exc) from None
    for row in rows:
        other = str(row.get("service_id", ""))
        # A row with a built-in id owns no key (`_custom_key_services`).
        if other == req.service_id or other in RESERVED_SERVICE_IDS:
            continue
        for var in _keyed_entries(row.get("env_vars")):
            if var["key"] in keys:
                return var["key"], other
    return None


@router.get("/custom")
async def list_custom_apis(
    user: UserContext = Depends(get_current_user),
) -> list[dict[str, Any]]:
    """List all user-defined custom API definitions."""
    try:
        rows = await _custom_api_sql(
            "SELECT * FROM custom_api_definitions ORDER BY created_at"
        )
        return [
            {
                "service_id": r["service_id"],
                "label": r["label"],
                "category": r.get("category", "custom"),
                "description": r.get("description", ""),
                "domain": r.get("domain", ""),
                "setup_url": r.get("setup_url", ""),
                "docs_url": r.get("docs_url", ""),
                "instructions": r.get("instructions", ""),
                "env_vars": r.get("env_vars") or [],
                "created_at": (
                    r["created_at"].isoformat() if r.get("created_at") else None
                ),
            }
            for r in rows
        ]
    except Exception as exc:
        raise _custom_api_failed("list", exc) from None


@router.post("/custom", dependencies=[_REQUIRE_MANAGE])
async def create_custom_api(
    req: CustomApiDef,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Save a custom API definition (upsert on service_id).

    🔒 A definition declares the keys that layer C lets configure write. So a
    key with a control character is 400, and a platform name is 403, before
    the row is saved (2026-10-05).

    🔒 A ``service_id`` that is a built-in id (``RESERVED_SERVICE_IDS``) is 400
    (round 2). A custom ``github`` with the key ``TOKEN`` used to take the
    slot ``github:token`` of the built-in GitHub token.

    🔒 ``setup_url`` and ``docs_url`` are empty or ``https://``, and ``domain``
    is empty or a bare host. Each other value is 400 (bug 3766).

    🔒 A key that another custom definition of the org declares is 409 (bug
    3766). A save of the same ``service_id`` again is legal.
    """
    import json as _json  # noqa: PLC0415

    if not re.fullmatch(r"[a-z][a-z0-9-]{0,60}", req.service_id):
        raise HTTPException(
            400,
            "service_id must be lowercase letters, numbers, and hyphens.",
        )
    if req.service_id in RESERVED_SERVICE_IDS:
        _log.warning(
            "integrations.custom_reserved_id", service_id=req.service_id, actor=user.email,
        )
        raise HTTPException(
            400,
            f"{req.service_id!r} is a built-in integration. Choose another service_id.",
        )
    links: dict[str, str] = {}
    for field, is_safe, words in _LINK_FIELDS:
        links[field] = str(getattr(req, field)).strip()
        if links[field] and not is_safe(links[field]):
            raise HTTPException(400, words)
    if not all(_has_key_name(v) for v in req.env_vars):
        raise HTTPException(400, CUSTOM_API_ENTRY_WITHOUT_KEY)
    _refuse_unsafe_env_writes(
        ((v["key"], "") for v in req.env_vars), actor=user.email,
    )
    clash = await _key_of_another_custom_api(req)
    if clash:
        key, other = clash
        raise HTTPException(
            409,
            f"The custom API '{other}' already declares the key {key}. Use "
            f"another key name for this API, or delete '{other}' first.",
        )
    org = current_tenant()
    try:
        # The org comes from the session (R5), never from the request. With no
        # bound org, the session refuses. The conflict target is per org, so
        # two orgs can each save one id.
        await _custom_api_sql(
            """
            INSERT INTO custom_api_definitions
                (organization_id, service_id, label, category, description,
                 domain, setup_url, docs_url, instructions, env_vars)
            VALUES
                (CAST(:organization_id AS uuid), :service_id, :label, :category,
                 :description, :domain, :setup_url, :docs_url, :instructions,
                 CAST(:env_vars AS jsonb))
            ON CONFLICT (organization_id, service_id) DO UPDATE SET
                label        = EXCLUDED.label,
                category     = EXCLUDED.category,
                description  = EXCLUDED.description,
                domain       = EXCLUDED.domain,
                setup_url    = EXCLUDED.setup_url,
                docs_url     = EXCLUDED.docs_url,
                instructions = EXCLUDED.instructions,
                env_vars     = EXCLUDED.env_vars,
                updated_at   = now()
            """,
            organization_id=str(org) if org else None,
            service_id=req.service_id,
            label=req.label,
            category=req.category,
            description=req.description,
            domain=links["domain"],
            setup_url=links["setup_url"],
            docs_url=links["docs_url"],
            instructions=req.instructions,
            env_vars=_json.dumps(req.env_vars),
        )
        _log.info(
            "integrations.custom_created",
            service_id=req.service_id,
            actor=user.email,
        )
        return {"ok": True, "service_id": req.service_id}
    except Exception as exc:
        raise _custom_api_failed("create", exc) from None


@router.delete("/custom/{service_id}", dependencies=[_REQUIRE_MANAGE])
async def delete_custom_api(
    service_id: str,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Delete a custom API definition and its stored keys.

    🔒 It removes the ``custom:<service_id>:*`` keys of the caller's
    organization (bug 3766). So a later definition with the same id starts with
    no key. The keys go first. If that step fails, the definition stays, and
    the admin can delete it again. With no bound tenant, it removes nothing.
    """
    org = current_tenant()
    try:
        if org:
            from acb_llm.key_store import get_key_store

            await get_key_store().delete_custom_service(
                service_id, organization_id=str(org),
            )
        await _custom_api_sql(
            "DELETE FROM custom_api_definitions WHERE service_id = :service_id",
            service_id=service_id,
        )
        _log.info(
            "integrations.custom_deleted",
            service_id=service_id,
            actor=user.email,
        )
        return {"ok": True, "service_id": service_id, "deleted": True}
    except Exception as exc:
        raise _custom_api_failed("delete", exc) from None


async def _github_connected() -> bool:
    """True when the bound organization holds a live GitHub connection.

    WS-54 GH-3: an ``app`` row answers from its ``status`` and makes no
    installation token, because a status read must not spend a GitHub call.
    """
    try:
        org = current_tenant()
        if not org:
            return False
        row = await github_connection.connection(str(org))
        if github_connection.is_app_row(row):
            return github_connection.installation_of(row) is not None
        return bool(await github_connection.token_or_none(str(org)))
    except Exception as exc:
        _log.warning("github.status_unreadable", error=type(exc).__name__)
        return False


async def _github_agent_repo_reach() -> dict[str, Any]:
    """Can the bound org read a PRIVATE agent repository? (fix round 1, item 3)

    ``{"auth": "app" | "token" | None, "agent_repo": bool}``. Only a ``token``
    row can: the App asks for no Contents permission (G-9), and an org with no
    connection reads public repositories only.
    """
    try:
        org = current_tenant()
        if not org:
            return {"auth": None, "agent_repo": False}
        row = await github_connection.connection(str(org))
        if github_connection.is_app_row(row):
            return {"auth": github_connection.AUTH_APP, "agent_repo": False}
        token = await github_connection.stored_token_or_none(str(org))
        auth = github_connection.AUTH_TOKEN if row is not None else None
        return {"auth": auth, "agent_repo": bool(token)}
    except Exception as exc:
        _log.warning("github.reach_unreadable", error=type(exc).__name__)
        return {"auth": None, "agent_repo": False}


async def _test_github_app(row: Any, user: UserContext) -> dict[str, Any]:
    """Test an ``app`` row (GH-3). GitHub refuses ``GET /user`` for an
    installation token, so the test lists one repository of the installation."""
    from gateway.connections import github_app

    if not github_app.app_enabled():
        # The kill switch (F5): no token is made while the flag is off.
        return {"ok": False, "detail": "The GitHub App is turned off on this server."}
    installation = github_connection.installation_of(row)
    if installation is None:
        return {"ok": False, "detail": github_connection.NOT_CONNECTED}
    try:
        answer = await github_app.installation_call(
            installation, "GET", "/installation/repositories?per_page=1",
        )
    except github_app.GitHubAppNotConfigured:
        return {"ok": False, "detail": "The GitHub App is not configured on this server."}
    except github_app.GitHubCallFailed as exc:
        return {"ok": False, "detail": f"GitHub did not answer ({exc.code})."}
    _log.info("integrations.test", service="github", mode="app",
              ok=answer.status == 200, actor=user.email)
    if answer.status == 200:
        login = row.provider_meta.get("account_login") or "?"
        return {"ok": True, "detail": f"The {product_name()} GitHub App is installed on '{login}'."}
    return {"ok": False, "detail": f"GitHub answered status {answer.status}."}


async def _test_github(user: UserContext) -> dict[str, Any]:
    """Test the GitHub token of the caller's organization. Never the operator's."""
    org = _github_org()
    try:
        row = await github_connection.connection(org)
        if github_connection.is_app_row(row):
            return await _test_github_app(row, user)
        token = await github_connection.token_or_none(org)
    except Exception as exc:
        _log.warning("github.test_unreadable", error=type(exc).__name__)
        return {"ok": False, "detail": "The GitHub connection could not be read."}
    if not token:
        return {"ok": False, "detail": github_connection.NOT_CONNECTED}
    async with httpx.AsyncClient(timeout=8) as client:
        resp = await client.get(
            "https://api.github.com/user",
            headers={
                "Authorization": f"token {token}",
                "Accept": "application/vnd.github.v3+json",
            },
        )
    _log.info("integrations.test", service="github", ok=resp.status_code == 200, actor=user.email)
    if resp.status_code == 200:
        login = resp.json().get("login", "?")
        return {"ok": True, "detail": f"Authenticated as GitHub user '{login}'."}
    return {"ok": False, "detail": f"GitHub answered status {resp.status_code}."}


async def _app_connection(service: str) -> connection_store.Connection | None:
    """The org row of an app-owned tile, read in the bound tenant's session.

    ``None`` with no bound organization. The organization comes from the
    authenticated session only (R5), never from the request.
    """
    org = current_tenant()
    if not org:
        return None
    provider, owning_app = APP_OWNED_SERVICES[service]
    async with tenant_session(str(org)) as db:
        return await connection_store.get(db, str(org), provider, owning_app)


async def _app_connected(service: str) -> bool:
    """True when the bound org holds the app's org row with status connected."""
    try:
        row = await _app_connection(service)
    except Exception as exc:
        _log.warning("integrations.app_status_unreadable", service=service, error=type(exc).__name__)
        return False
    return bool(row and row.status == connection_store.STATUS_CONNECTED)


_ZOHO_CRM_RECONNECT = "Zoho needs a new consent. Connect it again in CRM settings."


async def _test_crm_zoho() -> dict[str, Any]:
    """Test the org's CRM Zoho connection through the CRM's own credential path.

    It reads the row first, so an org with no live row opens no lock and calls
    no provider. A live row goes through ``fresh_zoho_credential``, which
    refreshes the token only when it is due. The operator's ZOHO_* keys are
    never read. No reply holds a token or a provider message.
    """
    try:
        row = await _app_connection("zoho-crm")
    except Exception as exc:
        _log.warning("integrations.zoho_crm_test_unreadable", error=type(exc).__name__)
        return {"ok": False, "detail": "The CRM Zoho connection could not be read."}
    if row is None or row.status == connection_store.STATUS_DISCONNECTED:
        return {"ok": False, "detail": ZOHO_CRM_NOT_CONNECTED}
    if row.status != connection_store.STATUS_CONNECTED:
        return {"ok": False, "detail": _ZOHO_CRM_RECONNECT}

    from gateway.crm_sources.base import NeedsReconnect, SourceError
    from gateway.routes.crm import connection as crm_connection

    try:
        credential = await crm_connection.fresh_zoho_credential(row.organization_id)
    except NeedsReconnect:
        return {"ok": False, "detail": _ZOHO_CRM_RECONNECT}
    except HTTPException:
        # `zoho_oauth_config` answers 503 when Metorite's own Zoho client is unset.
        return {"ok": False, "detail": "This server has no Zoho client. An operator must set it."}
    except SourceError:
        return {"ok": False, "detail": "Zoho did not answer the token refresh. Try again later."}
    except Exception as exc:
        _log.warning("integrations.zoho_crm_test_failed", error=type(exc).__name__)
        return {"ok": False, "detail": "The CRM Zoho connection could not be read."}
    if credential is None:
        return {"ok": False, "detail": ZOHO_CRM_NOT_CONNECTED}
    return {"ok": True, "detail": "The CRM holds a live Zoho connection."}


async def _is_custom_api(service: str) -> bool:
    """True when the bound org holds a custom API definition with this id.

    A built-in id is never custom, and it costs no read. A failed read answers
    the fixed ``CUSTOM_API_STORE_ERROR``.
    """
    if service in RESERVED_SERVICE_IDS:
        return False
    try:
        rows = await _custom_api_sql(
            "SELECT service_id FROM custom_api_definitions WHERE service_id = :service_id",
            service_id=service,
        )
    except Exception as exc:
        raise _custom_api_failed("test", exc) from None
    return any(r.get("service_id") == service for r in rows)


#: The services whose saved key ``/test`` can try, and the suffix of its store
#: row (``<service>:<suffix>``, as ``INTEGRATION_ENV_MAP`` names it).
_KEY_TESTS: dict[str, str] = {
    "apollo": "api_key",
    "google-maps": "api_key",
    "instantly": "api_key",
}


async def _org_service_key(service: str) -> str:
    """The key that the caller's organization saved for *service*, or ``""``.

    🔒 Task 6668: ``/test`` reads this key and never the settings or the env of
    the deployment, which hold the operator's key. With no bound tenant it asks
    nothing, because the store reads ``None`` as "the sole organization".
    Task 6805: a saved key that does not decrypt raises
    ``StoredKeyUnreadableError``, so it never reads as "no key saved".
    """
    org = current_tenant()
    if not org:
        return ""
    from acb_llm.key_store import get_key_store

    return (await get_key_store().get(
        f"{service}:{_KEY_TESTS[service]}", organization_id=str(org), strict=True,
    )).strip()


def _service_label(service: str) -> str:
    return str(_SETUP_GUIDES.get(service, {}).get("label") or service)


@router.get("/test", dependencies=[_REQUIRE_MANAGE])
async def test_integration(
    service: str,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Test one service with the key of the caller's organization.

    Returns {service, ok, detail}. 🔒 It spends a customer key, so it needs
    ``integrations:manage``. No answer and no log line holds a key, a URL or
    the text of a provider (task 6668).
    """

    if service == "github":
        # The test spends the token of the organization on a GitHub request, so it
        # needs the same right as the writers (IN-7 review). The route asks for
        # it too. This check also holds for a direct call.
        if not user.has_permission(MANAGE_PERMISSION):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Forbidden: missing permission(s) ['{MANAGE_PERMISSION}'].",
            )
        result = await _test_github(user)
        return {"service": service, **result}

    if service == "zoho-crm":
        # The CRM owns Zoho. A refresh writes the org's row, so the test needs
        # the manage right too, as GitHub's does.
        if not user.has_permission(MANAGE_PERMISSION):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Forbidden: missing permission(s) ['{MANAGE_PERMISSION}'].",
            )
        result = await _test_crm_zoho()
        _log.info("integrations.test", service=service, ok=result.get("ok"), actor=user.email)
        return {"service": service, **result}

    if await _is_custom_api(service):
        return {"service": service, "ok": False, "detail": CUSTOM_API_NOT_TESTABLE}

    api_key = ""
    if service in _KEY_TESTS:
        try:
            api_key = await _org_service_key(service)
        except StoredKeyUnreadableError:
            return {
                "service": service,
                "ok": False,
                "detail": f"The saved {_service_label(service)} key cannot be read. "
                          "Save the key again, then test it.",
            }
        except Exception as exc:  # the class only: a DB message can echo a value
            _log.warning("integrations.test_key_unreadable", service=service,
                         error=type(exc).__name__)
            return {"service": service, "ok": False, "detail": "The saved key could not be read."}
        if not api_key:
            return {
                "service": service,
                "ok": False,
                "detail": f"No {_service_label(service)} key is saved for your organization. "
                          "Save the key first, then test it.",
            }
    elif service not in MAIL_APP_SERVICE_IDS:
        return {
            "service": service,
            "ok": False,
            "detail": branded("Metorite cannot test {label} yet.").format(
                label=_service_label(service)),
        }

    try:
        result = await _run_test(service, get_settings(), api_key)
    except Exception as exc:  # the class only: the text can hold the URL, and so the key
        _log.warning("integrations.test_failed", service=service, error=type(exc).__name__)
        result = {
            "ok": False,
            "detail": f"{_service_label(service)} did not answer the test. Try again later.",
        }

    _log.info("integrations.test", service=service, ok=result.get("ok"), actor=user.email)
    return {"service": service, **result}


def _key_verdict(service: str, status_code: int) -> dict[str, Any]:
    """The answer for the status of a provider. It never repeats the body,
    because a provider can echo the key in it."""
    label = _service_label(service)
    if status_code in (200, 204):
        return {"ok": True, "detail": f"{label} accepts the saved key."}
    if status_code in (401, 403):
        return {"ok": False, "detail": f"{label} refused the saved key."}
    return {"ok": False, "detail": f"{label} answered with status {status_code}."}


async def _run_test(service: str, settings: Any, api_key: str) -> dict[str, Any]:
    """Ask the provider. *api_key* is the key of the organization.

    ⚠️ *settings* gives a base URL, never a key of a customer service. The one
    exception is the two mail apps (``MAIL_APP_SERVICE_IDS``): Metorite owns
    them (D-EM-1), no organization has a key for them, and this read-only probe
    checks the app of the deployment.
    """
    async with httpx.AsyncClient(timeout=10) as client:
        # zoho-crm never reaches here: `test_integration` tests the CRM's
        # connection, and the operator's ZOHO_* keys test no customer.
        if service == "apollo":
            resp = await client.get(
                f"{settings.apollo_base_url}/auth/health",
                headers={"Cache-Control": "no-cache", "X-Api-Key": api_key},
            )
            # Apollo answers 200 for a wrong key too, and puts the verdict in the body.
            if resp.status_code == 200 and resp.json().get("is_logged_in") is not True:
                return _key_verdict(service, 401)
            return _key_verdict(service, resp.status_code)

        if service == "google-maps":
            # The API of our own setup guide. A key that the guide restricts to
            # Places fails on every other Google API. The mask asks for ids only.
            resp = await client.post(
                "https://places.googleapis.com/v1/places:searchText",
                headers={"X-Goog-Api-Key": api_key, "X-Goog-FieldMask": "places.id"},
                json={"textQuery": "Eiffel Tower", "pageSize": 1},
            )
            # The request never changes, so a 400 is about the key too.
            if resp.status_code in (400, 401, 403):
                return {"ok": False, "detail": (
                    "Google refused the saved key. Check the key, its restrictions, and "
                    "that Places API (New) is on.")}
            if resp.status_code == 429:
                return {"ok": False, "detail": "The saved Google key is over its quota."}
            return _key_verdict(service, resp.status_code)

        if service == "instantly":
            resp = await client.get(
                f"{settings.instantly_base_url}/campaign/list",
                params={"api_key": api_key, "limit": 1, "skip": 0},
            )
            return _key_verdict(service, resp.status_code)

        if service == "gmail-oauth":
            client_id = (
                settings.gmail_oauth_client_id
                or os.environ.get("GMAIL_OAUTH_CLIENT_ID", "")
            )
            client_secret = (
                settings.gmail_oauth_client_secret
                or os.environ.get("GMAIL_OAUTH_CLIENT_SECRET", "")
            )
            if not client_id or not client_secret:
                return {"ok": False, "detail": "The Google mail app is not set on this server."}
            # Validate by attempting token exchange with a dummy code.
            # Valid credentials → Google returns "invalid_grant" (expected).
            # Invalid credentials → Google returns "invalid_client".
            resp = await client.post(
                "https://oauth2.googleapis.com/token",
                data={
                    "client_id": client_id,
                    "client_secret": client_secret,
                    "code": "dummy_test_code",
                    "grant_type": "authorization_code",
                    "redirect_uri": "http://localhost:3001/api/email/oauth/gmail/callback",
                },
            )
            err = (resp.json() or {}).get("error", "")
            if err == "invalid_grant":
                return {"ok": True, "detail": "Credentials valid — ready for user OAuth flow."}
            if err == "invalid_client":
                return {"ok": False, "detail": "Invalid client ID or secret. Check your Google Cloud OAuth credentials."}
            return {"ok": False, "detail": f"The sign-in provider answered with status {resp.status_code}."}

        if service == "microsoft-oauth":
            client_id = (
                settings.msft_oauth_client_id
                or os.environ.get("MSFT_OAUTH_CLIENT_ID", "")
                or os.environ.get("AUTH_MICROSOFT_ENTRA_ID_ID", "")
            )
            client_secret = (
                settings.msft_oauth_client_secret
                or os.environ.get("MSFT_OAUTH_CLIENT_SECRET", "")
                or os.environ.get("AUTH_MICROSOFT_ENTRA_ID_SECRET", "")
            )
            if not client_id or not client_secret:
                return {"ok": False, "detail": "The Microsoft mail app is not set on this server."}
            # Validate by attempting token exchange with a dummy code.
            # Valid credentials → Microsoft returns "invalid_grant" (expected).
            # Invalid credentials → Microsoft returns "invalid_client".
            resp = await client.post(
                "https://login.microsoftonline.com/common/oauth2/v2.0/token",
                data={
                    "client_id": client_id,
                    "client_secret": client_secret,
                    "code": "dummy_test_code",
                    "grant_type": "authorization_code",
                    "redirect_uri": "http://localhost:3001/api/email/oauth/microsoft/callback",
                },
            )
            err = (resp.json() or {}).get("error", "")
            if err == "invalid_grant":
                return {"ok": True, "detail": "Credentials valid — ready for user OAuth flow."}
            if err == "invalid_client":
                return {"ok": False, "detail": "Invalid client ID or secret. Check your Azure app registration credentials."}
            return {"ok": False, "detail": f"The sign-in provider answered with status {resp.status_code}."}

    return {"ok": False, "detail": f"No test is defined for {_service_label(service)}."}


# ---------------------------------------------------------------------------
# MCP Server Registry — CRUD + connection test
# ---------------------------------------------------------------------------

#: Task 5186: the 409 of an add whose name the org already uses.
MCP_NAME_TAKEN = "name_taken"
_MCP_NAME_TAKEN_TEXT = (
    "A server with this name is already connected. Choose another name, or replace it."
)


class McpServerRequest(BaseModel):
    name: str
    label: str = ""
    description: str = ""
    transport: str = "http-sse"  # "stdio" | "http-sse"
    command: str | None = None   # stdio only
    url: str | None = None       # http-sse only
    env_vars: dict[str, str] = {}
    headers: dict[str, str] = {}
    agent_scope: list[str] = ["*"]
    enabled: bool = True
    #: H-300: every tool of the server needs the member's card, whatever its
    #: hints say. MCP-NC1 (task 3603): a new server is off unless the admin
    #: turns it on, so a member's run calls each tool with no card. A body
    #: with no key keeps the switch of a row that exists (``None``), so a
    #: re-register never turns a stored ``true`` off.
    #: Strict, as the PATCH is: "false", "off" or 0 is 422, never "off".
    always_confirm: StrictBool | None = None
    #: MCP-C2 (item 32): the admin says the key can only read, so no tool of
    #: the server waits for the card. Off for a new server. A register is a
    #: full register, so a body with no key turns it off. Strict too.
    read_only_key: StrictBool = False
    #: Task 5186: an add asks for a new name only. A server of that name
    #: answers 409 ``name_taken``, and nothing is written. A body with no key
    #: adds or replaces, as before. Strict, so "false" is 422, never a replace.
    create_only: StrictBool = False


#: CSY-7: the longest description that the PATCH stores. The chat reads at
#: most 400 characters of it (``chat_connected_systems.md`` §3.2).
MCP_DESCRIPTION_MAX = 400


class McpSwitchesRequest(BaseModel):
    """The body of ``PATCH /integrations/mcp/{name}`` (H-300, MCP-C2, CSY-7).

    Either switch, the description, or any of them. A body with none is 422,
    and so is a switch that is not a JSON boolean. A body with only
    ``always_confirm`` is the H-300 body, and it behaves as it did. The
    description is trimmed and holds 400 characters at most (the chat reads
    it, ``chat_connected_systems.md`` §3.2). An empty one clears it."""

    always_confirm: StrictBool | None = None
    read_only_key: StrictBool | None = None
    description: StrictStr | None = Field(default=None, max_length=MCP_DESCRIPTION_MAX)

    @field_validator("description", mode="after")
    @classmethod
    def _trim_description(cls, value: str | None) -> str | None:
        return value.strip() if value is not None else None

    @model_validator(mode="after")
    def _one_field_at_least(self) -> McpSwitchesRequest:
        if self.always_confirm is None and self.read_only_key is None and self.description is None:
            raise ValueError("Send always_confirm, read_only_key, description, or any of them.")
        return self


def _mcp_switch_refusal(exc: Exception) -> HTTPException:
    """The 422 of a write that ``gateway.connections.mcp.McpSwitchRefused``
    refuses (MCP-C2, item 32). The words name the reason, and no value."""
    from gateway.connections import mcp as mcp_registry

    words = {
        mcp_registry.SWITCHES_BOTH_ON: (
            "A server cannot be set to always confirm and to a read-only key at the "
            "same time. Turn one switch off."),
        mcp_registry.SWITCHES_OAUTH: (
            "This server is connected over OAuth. It acts as the admin who connected "
            "it, so the read-only key switch does not apply to it."),
    }
    return HTTPException(
        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        detail=words.get(getattr(exc, "reason", ""), "The switches of this server cannot change."),
    )


def audit_integration(
    user: UserContext, org: str, target: str, *, action: str, **payload: Any,
) -> None:
    """One audit event of the console: who, what, when, which organization.

    ``specs/integrations_console.md`` §4.4. The one helper of the Integrations
    routes. A disconnect and the H-300 switch both write through it. A
    payload holds no secret.
    """
    try:
        from acb_audit import AuditEvent, record  # noqa: PLC0415

        record(AuditEvent(
            actor=f"user:{user.email}",
            action=action,
            target=target,
            payload={"organization_id": org, **payload},
            organization_id=org,
        ))
    except Exception as exc:  # an audit backend that is down must not block this
        _log.warning("connections.audit_failed", error=type(exc).__name__)


def mcp_out(server: Any) -> dict[str, Any]:
    """One server of the MCP list. Header NAMES only, never a value (IN-0).

    The shape stays as it was before IN-4, so the console needs no change.
    No stdio server is stored (D85), so ``command`` is ``None`` and no env
    var name is listed. A URL can hold a key (a Zoho path key, a query key, a
    user and a password), so ``url`` is the display mask of the stored URL
    (task 5154, ``acb_common.url_mask``). A save that sends the mask back keeps
    the stored URL (``gateway.connections.mcp.save``).
    """
    return {
        "name": server.name, "label": server.label, "description": server.description,
        "transport": server.transport, "command": None, "url": mask_server_url(server.url),
        "env_var_names": [], "header_names": list(server.header_names),
        "agent_scope": list(server.agent_scope), "enabled": server.enabled,
        "always_confirm": bool(server.always_confirm),
        # MCP-C2: the one parse of the registry (``StoredServer``).
        "read_only_key": bool(server.read_only_key),
        "created_at": str(server.created_at) if server.created_at else None,
        "updated_at": str(server.updated_at) if server.updated_at else None,
    }


@router.get("/mcp", summary="List registered MCP servers")
async def list_mcp_servers(
    user: UserContext = Depends(get_current_user),
) -> list[dict[str, Any]]:
    """Return the MCP servers of the caller's organization (enabled + disabled).

    🔒 WS-54 IN-4. The servers live in the connection registry. The read goes
    through ``gateway.connections.mcp`` inside ``tenant_session(org)``, so row
    level security binds the tenant. With no tenant bound, the answer is
    empty, and no row of any organization is read. It returns the NAMES of
    the headers, never a value, because a value is a credential (IN-0).
    """
    org = current_tenant()
    if not org:
        return []
    try:
        from gateway.connections import mcp as mcp_registry  # noqa: PLC0415

        return [mcp_out(s) for s in await mcp_registry.list_servers(org)]
    except Exception as exc:
        # The class of the error only: a DB message can echo a bound value.
        _log.warning("mcp.list_failed", error=type(exc).__name__)
        raise HTTPException(500, "The MCP servers could not be read.") from exc

@router.get(
    "/mcp/{name}/use", summary="The chat use of one MCP server in the last 7 days",
    dependencies=[_REQUIRE_MANAGE],
)
async def read_mcp_use(
    name: str,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """CSY-8 (task 3408, spec ``chat_connected_systems.md`` §3.7): the use panel's counts.

    The chat calls of each of the last 7 days (today and the 6 before, zero-filled),
    the turns that left the server out by reason, and the last call. The org comes
    from the session, and the server must be a server of that org, or it is 404
    (never a count of another org). A Redis fault answers zeros with
    ``available: false``. It returns names and counts only.
    """
    org = current_tenant()
    if not org:
        raise HTTPException(404, f"MCP server '{name}' not found.")
    try:
        from gateway.connections import mcp as mcp_registry  # noqa: PLC0415

        found = any(s.name == name for s in await mcp_registry.list_servers(org))
    except Exception as exc:  # the class only: a DB message can echo a value
        _log.warning("mcp.use_failed", error=type(exc).__name__)
        raise HTTPException(500, "The MCP server could not be read.") from exc
    if not found:
        raise HTTPException(404, f"MCP server '{name}' not found.")
    from acb_common import mcp_use  # noqa: PLC0415
    from acb_skills import server_brief  # noqa: PLC0415

    return await mcp_use.read_use(org, name, server_brief.REASONS)


@router.get(
    "/mcp/{name}/brief", summary="What the chat reads about one MCP server",
    dependencies=[_REQUIRE_MANAGE],
)
async def read_mcp_brief(
    name: str,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """CSY-9 (task 3409, spec ``chat_connected_systems.md`` §3.7): the brief for the panel.

    The text comes from ``server_brief.server_brief``, the one builder that the chat
    uses (CSY-1), with the label, the name, the admin's description and the remote
    tool names. The tool names come from the cached ``tools/list`` of the server
    (``mcp_tools.skill_tools``). This read never calls the server, so the server's own
    instructions (CSY-6) are not in the text, and ``instructions_shown`` says so. The
    summary of the APPROVED model (SEM-14) is in it, as the chat reads it
    (``_tool_injection._mcp_models``): ``semantic_model.read_approved`` in
    ``tenant_session(org)``, only a body that is not of untrusted origin, within
    :data:`_BRIEF_MODEL_S`. ``model_shown`` says whether a summary went in. ``destructive_tools`` names each cached tool
    whose ``destructiveHint`` is true, for the read-only nudge. A server that is off
    or not connected gets no brief, as the chat attaches no tool of it. The org comes
    from the session, and a server of another org is 404. A Redis fault gives
    ``tools_listed: false`` and no tool names.
    """
    org = current_tenant()
    if not org:
        raise HTTPException(404, f"MCP server '{name}' not found.")
    try:
        from gateway.connections import mcp as mcp_registry

        found = next((s for s in await mcp_registry.list_servers(org) if s.name == name), None)
    except Exception as exc:  # the class only: a DB message can echo a value
        _log.warning("mcp.brief_failed", error=type(exc).__name__)
        raise HTTPException(500, "The MCP server could not be read.") from exc
    if found is None:
        raise HTTPException(404, f"MCP server '{name}' not found.")
    from acb_skills import server_brief
    from gateway.connections import mcp_tools

    in_chat = bool(found.enabled) and found.status == connection_store.STATUS_CONNECTED
    tools: list[dict[str, Any]] = []
    listed = False
    if in_chat:
        try:
            cached = await mcp_tools.skill_tools(org, [found])
            listed = name in cached
            tools = cached.get(name, [])
        except Exception as exc:  # the class only, as above
            _log.warning("mcp.brief_tools_unavailable", error=type(exc).__name__)
    names = [str(t["name"]) for t in tools if t.get("name")]
    destructive = sorted({
        str(t["name"]) for t in tools
        if t.get("name") and isinstance(t.get("annotations"), dict)
        and t["annotations"].get("destructiveHint") is True
    })
    model = await _approved_model(org, found) if in_chat else None
    brief = (server_brief.server_brief(str(found.label or found.name), str(found.name),
                                       str(found.description or ""), names, None, model)
             if in_chat else "")
    return {
        "server": name, "in_chat": in_chat, "brief": brief,
        "tools_listed": listed, "instructions_shown": False,
        "model_shown": model is not None,
        "destructive_tools": destructive,
    }


#: The most seconds that the panel waits for the approved model, as the chat does.
_BRIEF_MODEL_S = 2.0


async def _approved_model(org: str, server: Any) -> dict[str, Any] | None:
    """CSY-9: the body of the approved model of *server*, as the chat reads it
    (``_tool_injection._mcp_models``), or None. ``read_approved`` checks
    ``CONNECTION_MODEL_ORGS`` itself. A body of untrusted origin gives None. A
    fault or the time limit gives None, and the panel still answers."""
    import asyncio

    if not getattr(server, "connection_id", ""):
        return None
    try:
        from gateway.connections import semantic_model

        if not semantic_model.connection_model_allowed(org):
            return None
        async with asyncio.timeout(_BRIEF_MODEL_S), tenant_session(org) as db:
            approved = await semantic_model.read_approved(db, server.connection_id)
    except Exception as exc:  # the class only: a DB message can echo a value
        _log.warning("mcp.brief_model_unavailable", error=type(exc).__name__)
        return None
    if approved is None or approved.untrusted_origin is not False:
        return None
    return dict(approved.body)


# ── SEM-16a: the model panel of an MCP server (semantic_model.md §10.14) ─────
#
# 🔒 Each route needs ``integrations:manage`` (D-SEM-4). The org comes from the
# session, and the connection id from the registry row of the server NAME in
# that org, never from the body. A name that the org does not hold is 404. The
# admin sends ids only: the server builds each change from the STORED draft, so
# an admin never writes ``code`` text. The read leaves out each figure
# (:data:`_HIDDEN_KEYS`). The routes call ``read_model_row`` (a draft read), and
# no chat path reaches them (D-SEM-11). Fences: ``test_connection_model_panel.py``,
# ``test_connection_model_panel_r8.py`` (R8) and ``test_semantic_shape_only.py``.

#: The keys of an item that the panel never shows, and that its id leaves out:
#: the figures of §10.9 (``catalogue.FIGURE_KEYS``), the old ``records``, and the
#: join figures of §10.12. SEM-16c may show the figures later.
_JOIN_FIGURES = frozenset({"matched", "checked"})
_MODEL_REFUSED_404 = frozenset({"off", "connection", "version"})
_MODEL_REFUSED_409 = frozenset({"not_draft", "stale"})
#: The order of the parts on the panel. Each section shows the parts it may hold.
_PART_ORDER = ("entities", "fields", "joins", "measures", "tax_marks", "synonyms",
               "samples", "queries", "instructions")
#: The keys of an ``admin`` join that "Yes, they link" copies from a ``code`` join.
_JOIN_COPY = ("module", "field", "target", "target_field")


def _hidden_keys() -> frozenset[str]:
    from gateway.crm_sync.catalogue import FIGURE_KEYS

    return FIGURE_KEYS | _JOIN_FIGURES | {"records"}


def _shown_item(item: Mapping[str, Any]) -> dict[str, Any]:
    """*item* without each hidden key."""
    hidden = _hidden_keys()
    return {k: v for k, v in item.items() if k not in hidden}


def model_item_id(item: Mapping[str, Any]) -> str:
    """The id of an item on the panel: the first 16 hex characters of the
    SHA-256 of its sorted JSON, without the hidden keys. So no figure comes
    back through the id."""
    raw = json.dumps(_shown_item(item), sort_keys=True, ensure_ascii=False,
                     separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def _part_items(body: Any, section: str, key: str) -> list[dict[str, Any]]:
    parts = body.get(section) if isinstance(body, Mapping) else None
    items = parts.get(key) if isinstance(parts, Mapping) else None
    return [dict(i) for i in items if isinstance(i, Mapping)] if isinstance(items, list) else []


def _is_join_verdict(section: str, key: str, item: Mapping[str, Any]) -> bool:
    """A ``code`` join with a verdict of §10.12. The two lists show it, not the diff."""
    return section == "code" and key == "joins" and "verdict" in item


def _model_sections(draft: Mapping[str, Any], base: Mapping[str, Any]) -> list[dict[str, Any]]:
    """The diff of *draft* against *base* (the approved body, or ``{}``), by
    section and part. An item is ``new`` or ``same``. A base item that the
    draft lost is in ``removed``."""
    from gateway.crm_sync.catalogue import MODEL_SECTIONS, SECTION_PARTS

    out: list[dict[str, Any]] = []
    for section in MODEL_SECTIONS:
        parts: list[dict[str, Any]] = []
        for key in (k for k in _PART_ORDER if k in SECTION_PARTS[section]):
            now = [i for i in _part_items(draft, section, key)
                   if not _is_join_verdict(section, key, i)]
            old = [i for i in _part_items(base, section, key)
                   if not _is_join_verdict(section, key, i)]
            old_ids = {model_item_id(i) for i in old}
            now_ids = {model_item_id(i) for i in now}
            items = [{"id": model_item_id(i), "item": _shown_item(i),
                      "change": "same" if model_item_id(i) in old_ids else "new"} for i in now]
            removed = [{"id": model_item_id(i), "item": _shown_item(i)}
                       for i in old if model_item_id(i) not in now_ids]
            if items or removed:
                parts.append({"key": key, "items": items, "removed": removed})
        if parts:
            out.append({"section": section, "parts": parts})
    return out


def _join_rows(draft: Mapping[str, Any], verdict: str) -> list[dict[str, Any]]:
    """The ``code`` joins of *draft* with *verdict*, for the two lists of §10.12."""
    return [{"id": model_item_id(i), **{k: i[k] for k in _JOIN_COPY if k in i}}
            for i in _part_items(draft, "code", "joins") if i.get("verdict") == verdict]


def _model_refusal(exc: Exception) -> HTTPException:
    """The answer of a refused write. The detail is the short code only."""
    code = str(getattr(exc, "code", "") or "refused")
    if code in _MODEL_REFUSED_404:
        return HTTPException(status.HTTP_404_NOT_FOUND, code)
    if code in _MODEL_REFUSED_409:
        return HTTPException(status.HTTP_409_CONFLICT, code)
    return HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, code)


async def _model_server(name: str) -> tuple[str, Any]:
    """The org of the session and its MCP server *name*, with the flag on.
    404 with no org, with the flag off, or for a name that the org does not
    hold."""
    from gateway.connections import semantic_model

    org = current_tenant()
    if not org:
        raise HTTPException(404, f"MCP server '{name}' not found.")
    if not semantic_model.connection_model_allowed(str(org)):
        raise HTTPException(404, "off")
    try:
        from gateway.connections import mcp as mcp_registry

        found = next((s for s in await mcp_registry.list_servers(str(org)) if s.name == name),
                     None)
    except Exception as exc:  # the class only: a DB message can echo a value
        _log.warning("mcp.model_failed", error=type(exc).__name__)
        raise HTTPException(500, "The MCP server could not be read.") from exc
    if found is None or not getattr(found, "connection_id", ""):
        raise HTTPException(404, f"MCP server '{name}' not found.")
    return str(org), found


@router.get(
    "/mcp/{name}/model", summary="The draft and the approved model of one MCP server",
    dependencies=[_REQUIRE_MANAGE],
)
async def read_mcp_model(
    name: str,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """SEM-16a (task 3746, ``semantic_model.md`` §10.14): the model panel's read.

    The highest version, when it is a draft, as a diff against the approved
    version, by section and part, and the two join lists of §10.12. With the
    flag off it answers ``state: off`` and reads no row. No item holds a key
    of :func:`_hidden_keys`.
    """
    from gateway.connections import semantic_model

    org = current_tenant()
    if org and not semantic_model.connection_model_allowed(str(org)):
        return {"server": name, "state": "off"}
    org, server = await _model_server(name)
    try:
        async with tenant_session(org) as db:
            top = await semantic_model.read_model_row(db, server.connection_id)
            approved = await semantic_model.read_approved(db, server.connection_id)
    except Exception as exc:  # the class only, as above
        _log.warning("mcp.model_read_failed", error=type(exc).__name__)
        raise HTTPException(500, "The model could not be read.") from exc
    draft = top if top is not None and top.state == semantic_model.STATE_DRAFT else None
    body = draft.body if draft is not None else {}
    return {
        "server": name,
        "state": "draft" if draft else "approved" if approved else "none",
        "draft": {"version": draft.version, "made_by": draft.made_by,
                  "untrusted_origin": bool(getattr(draft, "untrusted_origin", False))}
        if draft else None,
        "approved": {
            "version": approved.version, "approved_role": approved.approved_role,
            "approved_at": approved.approved_at.isoformat() if approved.approved_at else None,
            "untrusted_origin": approved.untrusted_origin,
        } if approved else None,
        "sections": _model_sections(body, approved.body if approved else {}) if draft else [],
        "links": _join_rows(body, "confirmed"),
        "questions": _join_rows(body, "question"),
    }


class McpModelVerdict(BaseModel):
    """The admin's verdict on one item of a draft. Ids only: a body with
    any other key, item content too, is 422."""

    model_config = ConfigDict(extra="forbid")

    section: StrictStr = Field(max_length=16)
    key: StrictStr = Field(max_length=32)
    item_id: StrictStr = Field(pattern=r"^[0-9a-f]{16}$")
    verdict: Literal["accept", "reject"]


def _join_names(join: Mapping[str, Any], part: str, item: Mapping[str, Any]) -> bool:
    """True when the ``code`` join *join* names the code entity or the code
    field *item* of *part*, on either side."""
    if part == "entities":
        return item.get("key") in (join.get("module"), join.get("target"))
    sides = {(join.get("module"), join.get("field")), (join.get("target"), join.get("target_field"))}
    return (item.get("entity"), item.get("key")) in sides


async def _apply_verdict(db: Any, cid: str, version: int, req: McpModelVerdict) -> None:
    """Build the change from the stored draft *version*, and write it with
    ``accept_part``. Each write passes the items it read as ``expected``, so
    a write of another admin in between refuses with ``stale``."""
    from gateway.connections import semantic_model as sm
    from gateway.crm_sync.catalogue import FIGURE_KEYS, MODEL_SECTIONS, SECTION_PARTS

    if req.section not in MODEL_SECTIONS or req.key not in SECTION_PARTS[req.section]:
        raise sm.ModelRefused("part")
    row = await sm.read_model_row(db, cid, version)
    if row is None:
        raise sm.ModelRefused("version")
    if row.state != sm.STATE_DRAFT:
        raise sm.ModelRefused("not_draft")
    items = _part_items(row.body, req.section, req.key)
    at = next((n for n, i in enumerate(items) if model_item_id(i) == req.item_id), None)
    if at is None:
        raise sm.ModelRefused("item")
    item = items[at]
    if req.verdict == "reject":
        if req.section == "code" and req.key in ("entities", "fields"):
            # SEM-19 (§10.12.4): a code join must name two code entities and
            # their fields. The joins that name the item leave first, so the
            # body still passes ``shape_only`` when the item leaves.
            joins = _part_items(row.body, "code", "joins")
            kept = [j for j in joins if not _join_names(j, req.key, item)]
            if kept != joins:
                await sm.accept_part(db, cid, version, "code", "joins", kept or None,
                                     expected=joins)
        if req.section == "code" and req.key == "entities":
            # §10.9: the entity leaves with its sample, so its fields drop each figure.
            fields = _part_items(row.body, "code", "fields")
            bare = [{k: v for k, v in f.items() if k not in FIGURE_KEYS}
                    if f.get("entity") == item.get("key") else f for f in fields]
            if bare != fields:
                await sm.accept_part(db, cid, version, "code", "fields", bare, expected=fields)
        rest = items[:at] + items[at + 1:]
        await sm.accept_part(db, cid, version, req.section, req.key, rest or None,
                             expected=items)
        return
    if req.section == "code" and req.key == "joins":
        # §10.12 "Yes, they link": an admin join with the four keys of the code join.
        joins = _part_items(row.body, "admin", "joins")
        link = {"kind": "join", **{k: item[k] for k in _JOIN_COPY if k in item}}
        if not any(all(j.get(k) == link.get(k) for k in _JOIN_COPY) for j in joins):
            await sm.accept_part(db, cid, version, "admin", "joins", [*joins, link],
                                 expected=joins)
    await sm.accept_part(db, cid, version, req.section, req.key, items, expected=items)


@router.post(
    "/mcp/{name}/model/{version}/part", summary="Accept or reject one item of a draft",
    dependencies=[_REQUIRE_MANAGE],
)
async def set_mcp_model_part(
    name: str,
    version: int,
    req: McpModelVerdict,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """SEM-16a: accept or reject one item of the draft *version*. A reject
    removes exactly that item. An accept keeps it. An id that the stored
    draft does not hold is 422. A version that is not a draft is 409."""
    from gateway.connections import semantic_model

    org, server = await _model_server(name)
    try:
        async with tenant_session(org) as db:
            await _apply_verdict(db, str(server.connection_id), version, req)
    except semantic_model.ModelRefused as exc:
        raise _model_refusal(exc) from None
    audit_integration(user, org, f"mcp:{name}", action="integrations.mcp_model.part",
                      version=version, section=req.section, key=req.key,
                      verdict=req.verdict)
    return {"ok": True, "version": version}


@router.post(
    "/mcp/{name}/model/{version}/approve", summary="Approve a draft of the model",
    dependencies=[_REQUIRE_MANAGE],
)
async def approve_mcp_model(
    name: str,
    version: int,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """SEM-16a: approve the draft *version*. The old approved row becomes
    archived in the same savepoint. The role comes from the session. A
    version that is not a draft is 409."""
    from gateway.connections import semantic_model

    org, server = await _model_server(name)
    role = str(getattr(user.role, "value", user.role))
    try:
        async with tenant_session(org) as db:
            await semantic_model.approve(db, server.connection_id, version, role)
    except semantic_model.ModelRefused as exc:
        raise _model_refusal(exc) from None
    audit_integration(user, org, f"mcp:{name}", action="integrations.mcp_model.approve",
                      version=version)
    return {"ok": True, "version": version}


@router.post(
    "/mcp/{name}/model/read-again", summary="Read the MCP server again for its model",
    dependencies=[_REQUIRE_MANAGE],
)
async def read_mcp_model_again(
    name: str,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """SEM-16a: the admin's "Read it again". One job with the key
    ``profile:<id>:admin``, due now. A second press while that job is live
    adds no job and answers ``live``. 409 when the worker is off, 503 on a
    fault of the queue."""
    org, server = await _model_server(name)
    outcome = await profile_trigger.request_profile(org, server.connection_id)
    if outcome == profile_trigger.FAILED:
        raise HTTPException(503, "The read could not start. Try again later.")
    if outcome == profile_trigger.OFF:
        raise HTTPException(409, "off")
    return {"state": outcome}


#: D85: an MCP server over stdio starts a process on the host.
_MCP_STDIO_REFUSED = (
    branded("Metorite does not run MCP servers over stdio. Use an http-sse server.")
)


@router.post(
    "/mcp", status_code=status.HTTP_201_CREATED,
    summary="Register or update an MCP server", dependencies=[_REQUIRE_MANAGE],
)
async def register_mcp_server(
    req: McpServerRequest,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Add or update an MCP server of the caller's organization.

    WS-54 IN-4. The server is one org row of the connection registry, keyed
    ``mcp:<name>``. It is written through ``gateway.connections.mcp`` inside
    ``tenant_session(org)``, and the headers go into the encrypted blob only.
    Two orgs can hold one name, and a second register of a name updates the
    row of the caller's org only. With no tenant bound, it is 403 and nothing
    is written. Nothing goes to ``mcp_servers`` any more (R6 expand).

    A stdio server starts a process on the host, so it is 422 (D85).
    """
    from gateway.connections import mcp as mcp_registry  # noqa: PLC0415

    if not mcp_registry.NAME_RE.match(req.name):
        raise HTTPException(
            422,
            "MCP server name must be 2-50 lowercase letters, digits, "
            "or hyphens.",
        )
    if req.transport == "stdio":
        raise HTTPException(422, _MCP_STDIO_REFUSED)
    if req.transport not in ("http-sse", "http"):
        raise HTTPException(422, "MCP transport must be 'http-sse'.")
    if not req.url:
        raise HTTPException(422, "http-sse transport requires a 'url'.")
    org = current_tenant()
    if not org:
        raise HTTPException(403, "No organization is bound to this session.")
    # WS-8c review round 2 (P0): the URL is customer input, and a stored row
    # reaches an agent. It passes the MCP rule of the one URL guard (https,
    # port 443, public addresses only) before any row is written. The run
    # checks it again and pins it, because DNS can change after this.
    if req.url:
        try:
            await outbound_guard.check_mcp_url(req.url)
        except outbound_guard.OutboundRefused as exc:
            _log.warning(
                "mcp.register_refused", name=req.name, host=exc.host, reason=exc.reason,
                actor=user.email,
            )
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=(f"{product_name()} does not connect to this URL. "
                        f"{outbound_guard.refusal_advice(exc.reason)}"),
            ) from None

    try:
        saved = await mcp_registry.save(
            org, name=req.name, url=req.url or "", headers=req.headers,
            connected_by=user.email, label=req.label or req.name,
            description=req.description, transport=req.transport,
            agent_scope=req.agent_scope, enabled=req.enabled,
            always_confirm=req.always_confirm, read_only_key=req.read_only_key,
            create_only=req.create_only,
        )
    except mcp_registry.McpSwitchRefused as exc:
        # MCP-C2: both switches on, or the read-only key on an OAuth row.
        raise _mcp_switch_refusal(exc) from None
    except mcp_registry.LinkRowConflict:
        # LNK-1a (§3.8.7 rule a): a local connector holds this name, and a
        # ``link`` row never takes a URL. The row stays as it was.
        _log.info("mcp.register_link_conflict", name=req.name, actor=user.email)
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A local connector uses this name, and a local connector has no URL. "
                   "Use a different name, or remove the connector first.",
        ) from None
    except mcp_registry.MaskedUrlRefused:
        # Task 5154 (G6): the URL holds the display mask, and it is not the
        # mask of the stored URL. The mask is never stored as a URL, so the
        # row stays as it was.
        _log.info("mcp.register_masked_url", name=req.name, actor=user.email)
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The address shows a hidden key. Paste the full address.",
        ) from None
    except mcp_registry.McpNameTaken:
        # Task 5186: an add with ``create_only`` named a server that the org
        # has. The row stays as it was. The console reads the code and asks
        # the member before a replace.
        _log.info("mcp.register_name_taken", name=req.name, actor=user.email)
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={"code": MCP_NAME_TAKEN, "message": _MCP_NAME_TAKEN_TEXT},
        ) from None
    except mcp_registry.OAuthUrlChange:
        # WS-54 IN-8a (review of #931): the token of an OAuth server is for
        # its URL. A new URL is another server, so the admin disconnects it
        # first. The row stays as it was.
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This server is connected over OAuth. Disconnect it first "
                   "to change its URL.",
        ) from None
    except Exception as exc:
        # The class of the error only: a DB message can echo a bound header.
        _log.warning("mcp.register_failed", name=req.name, error=type(exc).__name__)
        raise HTTPException(500, "The MCP server could not be saved.") from exc
    # H-300: a register can turn the switch off, on a new server or on a
    # re-POST of one that exists, so it writes an audit event as the PATCH
    # does. The insert sets both stamps to one now(). An update keeps
    # ``created_at``. No header and no url go into the payload.
    # MCP-C2: the event records both switches, because a re-POST with no
    # ``read_only_key`` turns that switch off too. MCP-NC1 (F7): a body with
    # no ``always_confirm`` keeps the stored switch, so the event records the
    # switch as saved, never the body's ``None``.
    stamp = getattr(saved, "created_at", None)
    created = stamp is not None and stamp == getattr(saved, "updated_at", None)
    always_saved = bool(getattr(saved, "always_confirm", req.always_confirm))
    audit_integration(user, org, f"mcp:{req.name}", action="integration.mcp.registered",
                      always_confirm=always_saved, read_only_key=req.read_only_key,
                      outcome="created" if created else "updated")
    _log.info("mcp.registered", name=req.name, actor=user.email,
              always_confirm=always_saved, read_only_key=req.read_only_key)
    # SEM-13e-3: queue a profile of the server, due 90 s later. Dark behind
    # CONNECTION_MODEL_ORGS and JOB_QUEUE. The org is of the session. The
    # trigger guards the import and the call, so a fault never changes this
    # answer.
    await profile_trigger.queue_profile(org, req.name, profile_trigger.CONNECT)
    return {"ok": True, "name": req.name}


@router.patch(
    "/mcp/{name}", summary="Set the always-confirm and read-only-key switches of an MCP server",
    dependencies=[_REQUIRE_MANAGE],
)
async def set_mcp_switches(
    name: str,
    req: McpSwitchesRequest,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Turn a switch of one server of the caller's org on or off.

    H-300 (``agent_architecture.md`` §12.2 WS-8c, item 31): with "always
    confirm" on, every tool of the server waits for the member's card,
    whatever hints the server sends. MCP-C2 (item 32): with the read-only
    key on, no tool of the server waits for the card. The body names either
    switch or both. The change goes through ``gateway.connections.mcp``
    inside ``tenant_session(org)``, so a name that another organization holds
    is 404, and its row stays. It changes the named switches only: the
    headers, the URL and the status stay. With no tenant bound, it is 404 and
    nothing is written.

    The gateway checks the row as it would be AFTER the change. A change
    that would leave both switches on is 422, and so is the read-only key
    on an OAuth row. Each named switch writes one audit event:
    ``integration.mcp.always_confirm`` and ``integration.mcp.read_only_key``.
    The answer names the switches of the body, so a body with only
    ``always_confirm`` gets the H-300 answer.
    """
    org = current_tenant()
    if not org:
        raise HTTPException(404, f"MCP server '{name}' not found.")
    from gateway.connections import mcp as mcp_registry  # noqa: PLC0415

    try:
        server = await mcp_registry.set_switches(
            org, name, always_confirm=req.always_confirm, read_only_key=req.read_only_key,
            description=req.description,
        )
    except mcp_registry.McpSwitchRefused as exc:
        _log.info("mcp.switches_refused", name=name, actor=user.email, reason=exc.reason)
        raise _mcp_switch_refusal(exc) from None
    except Exception as exc:
        # The class of the error only: a DB message can echo a bound value.
        _log.warning("mcp.always_confirm_failed", error=type(exc).__name__)
        raise HTTPException(500, "The MCP server could not be changed.") from exc
    if server is None:
        raise HTTPException(404, f"MCP server '{name}' not found.")
    out: dict[str, Any] = {"ok": True, "name": server.name}
    if req.always_confirm is not None:
        audit_integration(user, org, f"mcp:{server.name}",
                          action="integration.mcp.always_confirm",
                          always_confirm=server.always_confirm)
        _log.info("mcp.always_confirm_set", name=server.name, actor=user.email,
                  always_confirm=server.always_confirm)
        out["always_confirm"] = server.always_confirm
    if req.read_only_key is not None:
        audit_integration(user, org, f"mcp:{server.name}",
                          action="integration.mcp.read_only_key",
                          read_only_key=server.read_only_key)
        _log.info("mcp.read_only_key_set", name=server.name, actor=user.email,
                  read_only_key=server.read_only_key)
        out["read_only_key"] = server.read_only_key
    if req.description is not None:
        # The audit event holds the length, never the text.
        audit_integration(user, org, f"mcp:{server.name}",
                          action="integration.mcp.description",
                          description_length=len(server.description))
        _log.info("mcp.description_set", name=server.name, actor=user.email,
                  description_length=len(server.description))
        out["description"] = server.description
    return out


@router.delete(
    "/mcp/{name}", summary="Remove an MCP server", dependencies=[_REQUIRE_MANAGE],
)
async def remove_mcp_server(
    name: str,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Delete an MCP server of the caller's organization from the registry.

    🔒 WS-54 IN-4. The delete runs inside ``tenant_session(org)``, so a name
    that another organization holds is 404 here, and its row stays. The old
    ``mcp_servers`` row of the caller's org goes too, or the next read would
    move it back. With no tenant bound, it is 404 and nothing is deleted.
    """
    org = current_tenant()
    if not org:
        raise HTTPException(404, f"MCP server '{name}' not found.")
    try:
        from gateway.connections import mcp as mcp_registry  # noqa: PLC0415

        removed = await mcp_registry.remove(org, name, actor=user.email)
    except Exception as exc:
        # The class of the error only: a DB message can echo a bound value.
        _log.warning("mcp.remove_failed", error=type(exc).__name__)
        raise HTTPException(500, "The MCP server could not be removed.") from exc
    if not removed:
        raise HTTPException(404, f"MCP server '{name}' not found.")
    _log.info("mcp.removed", name=name, actor=user.email)
    return {"ok": True, "deleted": name}


@router.post(
    "/mcp/test", summary="Test connectivity to an MCP server",
    dependencies=[_REQUIRE_MANAGE],
)
async def test_mcp_server(
    req: McpServerRequest,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Perform a lightweight connectivity check for an MCP server.

    For http-sse: makes a GET to the URL to verify reachability.
    For stdio: 422, because Metorite runs no stdio server (D85, WS-8c).
    Returns {ok, detail}.

    🔒 WS-54 IN-0. The URL is customer input, so the GET goes through the
    gateway's one URL guard, ``gateway/outbound_guard.py``. A private,
    loopback, link-local or metadata address is 422, and no request goes
    out. A 3xx answer is a refusal too, because its target never passed the
    check.
    """
    if req.transport == "http-sse" and req.url:
        headers = dict(req.headers)
        headers.setdefault("Accept", "application/json")
        # The guard keeps raw bytes and decodes no content encoding.
        headers["Accept-Encoding"] = "identity"
        try:
            answer = await outbound_guard.request("GET", req.url, headers=headers)
        except outbound_guard.OutboundRefused as exc:
            _log.warning(
                "mcp.test_refused", host=exc.host, reason=exc.reason, actor=user.email,
            )
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=(f"{product_name()} does not connect to this URL. "
                        f"{outbound_guard.refusal_advice(exc.reason)}"),
            ) from None
        except httpx.ConnectError:
            # Task 5154: the URL can hold a key, so the answer names its mask.
            return {"ok": False, "detail": f"Could not connect to {mask_server_url(req.url)}."}
        except Exception as exc:  # task 4625: the class only, never the message
            _log.warning("mcp.test_failed", error=type(exc).__name__)
            return {"ok": False, "detail": "The test failed. Check the address."}
        if answer.status_code < 500:
            return {"ok": True, "detail": f"Server reachable (HTTP {answer.status_code})."}
        return {"ok": False, "detail": f"Server returned HTTP {answer.status_code}."}
    if req.transport == "stdio":
        # D85 (WS-8c): no stdio server runs, so there is nothing to test, and
        # a tenant may not probe the PATH of the host.
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=_MCP_STDIO_REFUSED,
        )
    return {"ok": False, "detail": "No URL to test."}


# ---------------------------------------------------------------------------
# Plugin Registry — install from manifest URL, list, remove
# ---------------------------------------------------------------------------

class PluginInstallRequest(BaseModel):
    manifest_url: str


#: WS-8c (IN-D6): the upsert of ONE organization's plugin. Migration 158
#: replaced ``plugins_name_key`` with the unique index ``plugins_org_name_key``
#: on ``(organization_id, name)``, so that pair is the conflict key.
_PLUGIN_INSTALL_SQL = (
    "INSERT INTO plugins (organization_id, name, label, description, "
    "manifest_url, openapi_url, logo_url, auth_type, auth_config, manifest, "
    "openapi_spec, tools_generated, enabled, version, updated_at) VALUES "
    "(:org, :name, :label, :description, :manifest_url, :openapi_url, "
    ":logo_url, :auth_type, CAST(:auth_config AS jsonb), "
    "CAST(:manifest AS jsonb), CAST(:openapi_spec AS jsonb), "
    "CAST(:tools_generated AS jsonb), :enabled, :version, now()) "
    "ON CONFLICT (organization_id, name) DO UPDATE SET "
    "label = EXCLUDED.label, description = EXCLUDED.description, "
    "manifest_url = EXCLUDED.manifest_url, openapi_url = EXCLUDED.openapi_url, "
    "logo_url = EXCLUDED.logo_url, auth_type = EXCLUDED.auth_type, "
    "auth_config = EXCLUDED.auth_config, manifest = EXCLUDED.manifest, "
    "openapi_spec = EXCLUDED.openapi_spec, "
    "tools_generated = EXCLUDED.tools_generated, "
    "enabled = EXCLUDED.enabled, version = EXCLUDED.version, updated_at = now()"
)


@router.get("/plugins", summary="List installed plugins")
async def list_plugins(
    user: UserContext = Depends(get_current_user),
) -> list[dict[str, Any]]:
    """Return the plugins of the caller's organization.

    H-201: ``plugins`` has FORCE RLS, so the read binds the tenant. With no
    tenant the list is empty, and no unbound session opens.
    """
    org = current_tenant()
    if not org:
        return []
    try:
        from acb_graph import tenant_session as _graph_tenant_session  # noqa: PLC0415
        with _graph_tenant_session(str(org)) as s:
            rows = s.execute(
                text("SELECT id, name, label, description, manifest_url, openapi_url, "
                "logo_url, auth_type, auth_config, manifest, openapi_spec, "
                "tools_generated, enabled, version, created_at, updated_at "
                "FROM plugins ORDER BY created_at")
            ).fetchall()
        result: list[dict[str, Any]] = []
        for r in rows:
            result.append({
                "id": str(r[0]), "name": r[1], "label": r[2],
                "description": r[3], "manifest_url": r[4],
                "openapi_url": r[5], "logo_url": r[6],
                "auth_type": r[7], "auth_config": r[8] or {},
                "manifest": r[9] or {}, "openapi_spec": r[10] or {},
                "tools_generated": r[11] or [],
                "enabled": r[12], "version": r[13],
                "created_at": str(r[14]) if r[14] else None,
                "updated_at": str(r[15]) if r[15] else None,
            })
        return result
    except Exception as exc:
        _log.warning("plugins.list_failed", error=str(exc))
        raise HTTPException(500, f"DB error: {exc}") from exc


@router.post("/plugins/install", status_code=status.HTTP_201_CREATED,
             summary="Install a plugin from a manifest URL",
             dependencies=[_REQUIRE_MANAGE])
async def install_plugin(
    req: PluginInstallRequest,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Fetch the plugin manifest + OpenAPI spec from a URL and register it.

    The manifest URL should point to an ai-plugin.json file.
    The OpenAPI spec URL is read from the manifest's ``api.url`` field.

    🔒 WS-54 IN-0. Both URLs are customer input, so both fetches go through
    the gateway's one URL guard, ``gateway/outbound_guard.py``. A refused
    manifest URL is 422, and no request goes out. A refused ``api.url`` is
    logged and skipped. The guard keeps at most
    ``outbound_guard.MAX_ANSWER_BYTES`` of an answer, so a longer spec does
    not parse and is skipped too.
    """
    manifest_url = req.manifest_url.strip()
    if not manifest_url.startswith(("https://", "http://")):
        raise HTTPException(422, "Manifest URL must start with http:// or https://.")
    # WS-8c (IN-D6): the row belongs to the caller's org. With no tenant, no
    # fetch goes out and no row is written.
    org = current_tenant()
    if not org:
        raise HTTPException(403, "No organization is bound to this session.")

    # 1. Fetch the manifest
    try:
        manifest_resp = await outbound_guard.request(
            "GET", manifest_url,
            # The guard keeps raw bytes and decodes no gzip, so ask for none.
            headers={"Accept": "application/json", "Accept-Encoding": "identity"},
        )
    except outbound_guard.OutboundRefused as exc:
        _log.warning(
            "plugins.manifest_refused", host=exc.host, reason=exc.reason, actor=user.email,
        )
        raise HTTPException(
            422, f"{product_name()} does not fetch from this URL. "
                 f"{outbound_guard.refusal_advice(exc.reason)}",
        ) from None
    except Exception as exc:  # task 4625: the class only, never the message
        _log.warning("plugins.manifest_unreachable", error=type(exc).__name__)
        raise HTTPException(422, "The manifest address did not answer.") from exc
    if manifest_resp.status_code != 200:
        raise HTTPException(422, f"Failed to fetch manifest: HTTP {manifest_resp.status_code}")
    try:
        manifest: dict[str, Any] = json.loads(manifest_resp.body)
    except ValueError as exc:
        raise HTTPException(422, "That address did not give a plugin manifest in JSON.") from exc
    if not isinstance(manifest, dict):
        raise HTTPException(422, "The manifest is not a JSON object.")

    # 2. Validate required fields
    plugin_name = (manifest.get("name_for_model") or manifest.get("name") or "").strip()
    if not plugin_name:
        raise HTTPException(422, "Manifest missing 'name_for_model' or 'name' field.")

    label = (manifest.get("name_for_human") or plugin_name).strip()
    description = (manifest.get("description_for_model") or manifest.get("description_for_human") or "").strip()
    auth_type = (manifest.get("auth", {}) or {}).get("type", "none")
    api_url = (manifest.get("api", {}) or {}).get("url", "")
    logo_url = (manifest.get("logo_url") or "").strip()
    version = (manifest.get("schema_version") or "0.0.0").strip()

    # 3. Fetch OpenAPI spec if provided
    openapi_spec: dict[str, Any] = {}
    tools_generated: list[dict[str, Any]] = []
    if api_url:
        try:
            spec_resp = await outbound_guard.request(
                "GET", str(api_url),
                headers={
                    "Accept": "application/json, application/yaml",
                    "Accept-Encoding": "identity",
                },
            )
            if spec_resp.status_code == 200:
                # The guard gives no headers, so JSON first, then YAML.
                try:
                    openapi_spec = json.loads(spec_resp.body)
                except ValueError:
                    import yaml  # noqa: PLC0415
                    openapi_spec = yaml.safe_load(spec_resp.body.decode("utf-8")) or {}
                # Generate tool definitions from OpenAPI paths
                tools_generated = _openapi_to_tool_defs(plugin_name, openapi_spec)
        except outbound_guard.OutboundRefused as exc:
            _log.warning(
                "plugins.openapi_refused", name=plugin_name, host=exc.host, reason=exc.reason,
            )
        except Exception as exc:
            _log.warning("plugins.openapi_fetch_failed", name=plugin_name, error=str(exc))

    # 4. Store in DB. ``plugins`` has FORCE RLS (phase 4), so the write binds
    # the tenant. An unbound session would write nothing once RLS applies.
    try:
        from acb_graph import tenant_session  # noqa: PLC0415
        with tenant_session(org) as s:
            s.execute(
                text(_PLUGIN_INSTALL_SQL),
                {
                    "org": org, "name": plugin_name, "label": label,
                    "description": description, "manifest_url": manifest_url,
                    "openapi_url": api_url, "logo_url": logo_url,
                    "auth_type": auth_type,
                    "auth_config": json.dumps(manifest.get("auth", {}) or {}),
                    "manifest": json.dumps(manifest),
                    "openapi_spec": json.dumps(openapi_spec),
                    "tools_generated": json.dumps(tools_generated),
                    "enabled": True, "version": version,
                },
            )
        _log.info("plugin.installed", name=plugin_name, actor=user.email)
        return {
            "ok": True, "name": plugin_name, "label": label,
            "tools_count": len(tools_generated),
            "auth_type": auth_type,
        }
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(500, f"DB error: {exc}") from exc


@router.delete(
    "/plugins/{plugin_id}", summary="Remove an installed plugin",
    dependencies=[_REQUIRE_MANAGE],
)
async def remove_plugin(
    plugin_id: str,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Delete a plugin from the registry."""
    try:
        import uuid as _uuid  # noqa: PLC0415
        pid = _uuid.UUID(plugin_id)
    except ValueError:
        raise HTTPException(422, "Invalid plugin ID format.") from None
    # H-201: the delete binds the tenant. Another org's plugin is not visible,
    # so it is 404. With no tenant it is 404 too, and nothing is deleted.
    org = current_tenant()
    if not org:
        raise HTTPException(404, f"Plugin '{plugin_id}' not found.")
    try:
        from acb_graph import tenant_session as _graph_tenant_session  # noqa: PLC0415
        with _graph_tenant_session(str(org)) as s:
            result = s.execute(text("DELETE FROM plugins WHERE id = :id"), {"id": pid})
            if result.rowcount == 0:
                raise HTTPException(404, f"Plugin '{plugin_id}' not found.")
        _log.info("plugin.removed", id=plugin_id, actor=user.email)
        return {"ok": True, "deleted": plugin_id}
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(500, f"DB error: {exc}") from exc


def _openapi_to_tool_defs(plugin_name: str, spec: dict[str, Any]) -> list[dict[str, Any]]:
    """Convert OpenAPI paths to Metorite tool definitions.

    Each operation becomes a tool the agent can call.  Returns a list of
    dicts with {name, description, parameters (JSON Schema), method, path}.
    """
    tools: list[dict[str, Any]] = []
    paths = spec.get("paths", {}) if isinstance(spec, dict) else {}
    for path_url, methods in paths.items():
        if not isinstance(methods, dict):
            continue
        for method, op in methods.items():
            if not isinstance(op, dict) or method not in ("get", "post", "put", "delete", "patch"):
                continue
            op_id = op.get("operationId", f"{method}_{path_url.strip('/').replace('/', '_')}")
            tool_name = f"{plugin_name}_{op_id}".lower().replace("-", "_")[:64]
            summary = op.get("summary", "") or op.get("description", "") or op_id
            description = f"{summary} — {method.upper()} {path_url}"
            # Build JSON Schema for parameters
            params_schema: dict[str, Any] = {"type": "object", "properties": {}, "required": []}
            for param in op.get("parameters", []) or []:
                pname = param.get("name", "")
                pdesc = param.get("description", "")
                pschema = param.get("schema", {"type": "string"})
                params_schema["properties"][pname] = {
                    "description": pdesc, **pschema,
                }
                if param.get("required"):
                    params_schema["required"].append(pname)
            # Request body as a single "body" param
            if op.get("requestBody"):
                rb = op["requestBody"]
                rb_desc = (rb.get("description") or "Request body")
                content = (rb.get("content", {}) or {})
                json_content = content.get("application/json", {})
                rb_schema = json_content.get("schema", {"type": "object"})
                params_schema["properties"]["body"] = {
                    "description": rb_desc, **rb_schema,
                }
                if rb.get("required"):
                    params_schema["required"].append("body")

            tools.append({
                "name": tool_name,
                "description": description,
                "parameters": params_schema,
                "method": method.upper(),
                "path": path_url,
            })
    return tools


# ---------------------------------------------------------------------------
# GitHub OAuth Device Flow
# ---------------------------------------------------------------------------

#: WS-54 GH-7 (§7.6): the device flow needed the customer's own OAuth App
#: client id (an org row of the key store), and BYOK blocked its poll. The
#: Metorite GitHub App replaces it, and a pasted token stays as the Advanced
#: path (`PUT /integrations/github/token`). Both routes stay as a 410, so an
#: old client gets a clear answer. Nothing reads the client id any more.
DEVICE_FLOW_GONE = (
    "The GitHub device flow is retired. Connect GitHub in Integrations, or "
    "paste a personal access token under Advanced."
)


@router.post("/github/device/start", dependencies=[_REQUIRE_MANAGE])
async def github_device_start(
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Retired (WS-54 GH-7). It answers 410 and calls nothing."""
    _log.info("github.device_start_retired", actor=user.email)
    raise HTTPException(status_code=status.HTTP_410_GONE, detail=DEVICE_FLOW_GONE)


@router.post("/github/device/poll", dependencies=[_REQUIRE_MANAGE])
async def github_device_poll(
    req: DevicePollRequest,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Retired (WS-54 GH-7). It answers 410, calls nothing and stores nothing."""
    _log.info("github.device_poll_retired", actor=user.email)
    raise HTTPException(status_code=status.HTTP_410_GONE, detail=DEVICE_FLOW_GONE)


# ---------------------------------------------------------------------------
# GitHub account info & CLI import
# ---------------------------------------------------------------------------

def _github_org() -> str:
    """The organization of the request, from the bound tenant (R5). 403 if none."""
    org = current_tenant()
    if not org:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="No organization is bound.",
        )
    return str(org)


@router.get("/github/account")
async def github_account(
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Return the GitHub connection of the caller's organization.

    🔒 WS-54 IN-7 (IN-D18). It reads the org connection and nothing else. It
    never reads the deployment ``GITHUB_TOKEN`` and never runs ``gh``, so a
    member never sees the account of the operator. No token is in the answer.

    Response fields:
        connected (bool)       — the organization holds a live connection
        status (str)           — connected, needs_reconnect, disconnected or not_connected
        login (str?)           — the GitHub user or org name
        scopes (list)          — the token scopes
        connected_by (str?)    — the member who connected it
        token_configured, token_login, token_scopes, token_has_copilot —
            the same facts under the names that the account badge reads
        gh_cli_*               — always empty. The CLI import is retired.
    """
    from gateway.connections import github_app

    org = _github_org()
    summary = await github_connection.account_summary(org)
    scopes: list[str] = summary["scopes"]
    try:
        # WS-54 GH-3: the card offers Connect GitHub only when the App can run.
        # SW-53: and only when GITHUB_APP_ORGS holds this org, so an org off
        # the list never sees a button that the connect route refuses.
        app_available = github_app.github_app_org_allowed(org) and bool(github_app.slug())
    except github_app.GitHubAppNotConfigured:
        app_available = False
    return {
        **summary,
        "app_available": app_available,
        "token_configured": summary["connected"],
        "token_login": summary["login"],
        "token_scopes": scopes,
        "token_has_copilot": "copilot" in scopes,
        "gh_cli_available": False,
        "gh_cli_authenticated": False,
        "gh_cli_login": None,
        "gh_cli_scopes": [],
        "gh_cli_has_copilot": False,
    }


@router.delete("/github", dependencies=[_REQUIRE_MANAGE])
async def github_disconnect(
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Disconnect GitHub for the caller's organization.

    🔒 WS-54 IN-7. It deletes the stored token and sets ``disconnected``.
    Metorite cannot revoke a pasted personal access token at GitHub, so the
    answer says so (``revoked_at_github: false``) and names
    https://github.com/settings/tokens. For an ``app`` row (GH-3, GH-E10) it
    uninstalls nothing at GitHub and answers the installation page instead.
    """
    org = _github_org()
    before = await github_connection.connection(org)
    if github_connection.is_app_row(before):
        # WS-54 GH-3 (§7.5, GH-E10): the row goes, and Metorite does NOT
        # uninstall the App at GitHub. The answer gives the admin the link.
        summary = await github_connection.account_summary(org)
        removed = await github_connection.disconnect(org)
        _log.info("github.disconnected", actor=user.email, removed=removed, mode="app")
        return {
            "disconnected": True,
            "removed": removed,
            "revoked_at_github": False,
            "installation_url": summary.get("installation_url"),
            "note": (
                branded("Metorite no longer reads this GitHub account. The Metorite App "
                "stays installed at GitHub. To remove it, open the installation "
                "page and uninstall it there.")
            ),
        }
    removed = await github_connection.disconnect(org)
    _log.info("github.disconnected", actor=user.email, removed=removed)
    return {
        "disconnected": True,
        "removed": removed,
        "revoked_at_github": False,
        "note": (
            branded("The token is deleted from Metorite. Metorite cannot revoke a "
            "personal access token at GitHub, so revoke it at "
            "https://github.com/settings/tokens.")
        ),
    }


@router.post(
    "/github/connect-cli",
    dependencies=[require_role(UserRole.EXECUTIVE, UserRole.AGENT), _REQUIRE_MANAGE],
)
async def github_connect_cli(
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Retired (WS-54 IN-0). It answers 410 and runs no ``gh`` subprocess.

    It read the token of the ``gh`` CLI on the box, which is the operator's
    own GitHub identity, and wrote it to ``GITHUB_TOKEN`` for the whole
    deployment. To store that token in a tenant row would give the
    operator's identity to that tenant, so it writes nothing at all. A member
    connects GitHub with the GitHub card (WS-54 GH-3, GH-7). It stays as a 410
    so that an old client gets a clear answer.

    🔒 The BYOK gate still runs first, so the answer with BYOK off stays 403.
    """
    _refuse_provider_key_without_byok(["GITHUB_TOKEN"])
    _log.info("github.connect_cli_retired", actor=user.email)
    raise HTTPException(
        status_code=status.HTTP_410_GONE,
        detail=(
            "Import from the GitHub CLI is retired. Connect GitHub in "
            "Integrations instead."
        ),
    )
