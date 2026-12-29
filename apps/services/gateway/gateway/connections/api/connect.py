"""The connect step of an API template: pure helpers (API-2, D228).

Spec: ``project-docs/specs/api_connections.md`` §2.2 (the row), §2.10 (Zoho
Books) and §2.11 (the connect flow). The routes are in
``gateway/routes/integrations_api_connect.py``. They do the I/O.

* **The scopes.** :data:`ZOHO_BOOKS_SCOPES` are the Books read scopes. The
  CRM's Zoho client asks for them in the consent request. Zoho takes the
  scopes of each request, so the client needs no new registration
  (``docs/ZOHO_OAUTH_SETUP.md`` section 1). Zoho refuses a whole consent for
  one unknown scope, so each name is copied from Zoho's OAuth page.
* **The state.** A Books state is signed with :data:`STATE_PURPOSE`, and it
  carries the public mark :data:`STATE_MARK` before the signed text. The one
  registered Zoho redirect URI is the CRM's. The BFF callback reads the mark
  and sends the state to the Books route. The purpose is only in the MAC, so a
  forged mark changes only where the state goes. The Books route still checks
  the MAC.
* **The context.** :func:`parse_organizations` reads the answer of
  ``GET /books/v3/organizations``. It refuses an id that is not
  :data:`ZOHO_ORG_ID`. The Zoho ``organization_id`` is a context value of the
  connection. It is never a Metorite organization and never a model argument.
* **The row.** :func:`provider_meta` keeps the public facts of §2.2 only:
  :data:`PUBLIC_META_KEYS`. ``grant`` is ``admin``: the API-3 routes and the
  API-4 attach step ask for ``integrations:manage`` too while it is ``admin``.
  Only the admin role holds that permission.
* **The approval (API-10c, D-API-10).** :func:`ops_approved` is THE rule
  that the five call and status sites use. A template is *scoped* when each
  op maps to a consented scope (:func:`scoped`, Zoho Books only). For a
  scoped template, a change of the class A ops needs no new approval: only a
  change of the class B and C ops (:data:`META_WRITE_OPS_HASH`) does. Each
  other template keeps the strict :func:`ops_hash`. :func:`scope_missing`
  refuses only the ops whose scope the row's consent lacks.

This module reads no setting, no environment and no credential store, and
it imports no ``acb_skills.integrations``. Its one side effect is the log
line ``api.ops_soft_change``, which names the template only. Fences:
``tests/unit/test_api_connect_zoho_books.py``,
``tests/unit/test_api_ops_approval.py`` and
``tests/unit/test_api_no_env_credentials.py``.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any
from urllib.parse import urlencode

from acb_common import get_logger

from gateway.connections.api.template import Operation, Template, build, suffix_host
from gateway.crm_sources.base import (
    NeedsReconnect,
    SourceCredential,
    SourceError,
    UntrustedHost,
)
from gateway.crm_sources.zoho.auth import (
    META_ACCOUNTS_SERVER,
    META_API_DOMAIN,
    META_LOCATION,
    META_SCOPES_UNCONFIRMED,
)

#: The purpose of a Books state. A state of another purpose never verifies.
STATE_PURPOSE = "api.zoho_books.connect"

#: The public routing mark before a Books state. It is not secret and it
#: proves nothing. A CRM state starts with the base64url text of a JSON
#: object (``eyJ``), so a CRM state never starts with this mark.
STATE_MARK = "zb."

#: The Books read scopes (§2.10): the READ scope of each of the 15 modules
#: that Zoho's OAuth page lists (https://www.zoho.com/books/api/v3/oauth/,
#: read on 2026-12-05). ``settings`` reads the organizations. One consent
#: asks for all of them (API-10b, task 5217). A token then holds the scope of
#: each later read op. A new class A op asks no new approval either (API-10c,
#: D-API-10, :func:`ops_approved`). Zoho refuses a whole consent for one unknown
#: scope, so each name is copied from that page, and
#: ``test_each_op_has_its_scope`` maps each op of the template to one of them.
#: Reads only: a write scope waits for API-9 (D-API-4).
ZOHO_BOOKS_SCOPES: tuple[str, ...] = (
    "ZohoBooks.settings.READ",
    "ZohoBooks.contacts.READ",
    "ZohoBooks.invoices.READ",
    "ZohoBooks.estimates.READ",
    "ZohoBooks.salesorders.READ",
    "ZohoBooks.customerpayments.READ",
    "ZohoBooks.creditnotes.READ",
    "ZohoBooks.debitnotes.READ",
    "ZohoBooks.expenses.READ",
    "ZohoBooks.bills.READ",
    "ZohoBooks.purchaseorders.READ",
    "ZohoBooks.vendorpayments.READ",
    "ZohoBooks.banking.READ",
    "ZohoBooks.accountants.READ",
    "ZohoBooks.projects.READ",
)

#: The scope that each path of the Books v3 API needs: the first path
#: segment after ``/books/v3/``. Zoho's API reference names the scope of each
#: endpoint. ``test_each_op_has_its_scope`` holds each op of the template to
#: this map, so a new op whose module has no entry fails the test.
ZOHO_BOOKS_SCOPE_OF_MODULE: dict[str, str] = {
    "organizations": "ZohoBooks.settings.READ",
    "contacts": "ZohoBooks.contacts.READ",
    "invoices": "ZohoBooks.invoices.READ",
    # Zoho's items and locations pages name the settings scope (2026-12-05).
    "items": "ZohoBooks.settings.READ",
    "locations": "ZohoBooks.settings.READ",
    # API-10c-2: the scope that each GET of Zoho's OpenAPI file names
    # (openapi-all.zip, read on 2026-12-06). The sales receipts, the recurring
    # invoices and the retainer invoices take the invoices scope. The contact
    # persons are under /contacts, so they take the contacts scope.
    "estimates": "ZohoBooks.estimates.READ",  # estimates.yml
    "salesorders": "ZohoBooks.salesorders.READ",  # sales-order.yml
    "salesreceipts": "ZohoBooks.invoices.READ",  # sales-receipt.yml
    "recurringinvoices": "ZohoBooks.invoices.READ",  # recurring-invoices.yml
    "creditnotes": "ZohoBooks.creditnotes.READ",  # credit-notes.yml
    "customerpayments": "ZohoBooks.customerpayments.READ",  # customer-payments.yml
    "retainerinvoices": "ZohoBooks.invoices.READ",  # retainer-invoices.yml
    # API-10c-3 (task 5391): the purchase reads, from the same files. The
    # recurring expenses take the expenses scope, and the recurring bills the
    # bills scope. Zoho names the vendor credits ``debitnotes`` in its scope.
    # recurring-bills.yml reads one profile on ``/recurring_bills/{id}``, so
    # that module maps to the bills scope too.
    "expenses": "ZohoBooks.expenses.READ",  # expenses.yml
    "recurringexpenses": "ZohoBooks.expenses.READ",  # recurring-expenses.yml
    "purchaseorders": "ZohoBooks.purchaseorders.READ",  # purchase-order.yml
    "bills": "ZohoBooks.bills.READ",  # bills.yml
    "recurringbills": "ZohoBooks.bills.READ",  # recurring-bills.yml
    "recurring_bills": "ZohoBooks.bills.READ",  # recurring-bills.yml, the read of one
    "vendorcredits": "ZohoBooks.debitnotes.READ",  # vendor-credits.yml
    "vendorpayments": "ZohoBooks.vendorpayments.READ",  # vendor-payments.yml
    # API-10c-4 (task 5392): the ledger and settings reads, from the same
    # files. The time entries are under /projects, and the taxes and the
    # currencies under /settings, so their modules are ``projects`` and
    # ``settings``. The two contact reports are under /contacts. No file
    # names a scope outside the 15, so no org connects again.
    "bankaccounts": "ZohoBooks.banking.READ",  # bank-accounts.yml
    "banktransactions": "ZohoBooks.banking.READ",  # bank-transactions.yml
    "chartofaccounts": "ZohoBooks.accountants.READ",  # chart-of-accounts.yml
    "journals": "ZohoBooks.accountants.READ",  # journals.yml
    "projects": "ZohoBooks.projects.READ",  # projects.yml, time-entries.yml
    "users": "ZohoBooks.settings.READ",  # users.yml
    "settings": "ZohoBooks.settings.READ",  # taxes.yml, currency.yml
}

#: The name of each scope of :data:`ZOHO_BOOKS_SCOPES` for a person: the
#: Books module that it reads (FLOW-1, ``integrations_console.md`` §3.11.3).
#: ``missing.scopes`` takes its titles from here, and the UI keeps no second
#: map. ``test_integrations_connections.py`` holds one title for each scope.
ZOHO_BOOKS_SCOPE_TITLES: dict[str, str] = {
    "ZohoBooks.settings.READ": "Settings",
    "ZohoBooks.contacts.READ": "Contacts",
    "ZohoBooks.invoices.READ": "Invoices",
    "ZohoBooks.estimates.READ": "Estimates",
    "ZohoBooks.salesorders.READ": "Sales orders",
    "ZohoBooks.customerpayments.READ": "Customer payments",
    "ZohoBooks.creditnotes.READ": "Credit notes",
    "ZohoBooks.debitnotes.READ": "Debit notes",
    "ZohoBooks.expenses.READ": "Expenses",
    "ZohoBooks.bills.READ": "Bills",
    "ZohoBooks.purchaseorders.READ": "Purchase orders",
    "ZohoBooks.vendorpayments.READ": "Vendor payments",
    "ZohoBooks.banking.READ": "Banking",
    "ZohoBooks.accountants.READ": "Accountants",
    "ZohoBooks.projects.READ": "Projects",
}

#: The id of the template whose ops each map to a consented scope (API-10c).
ZOHO_BOOKS_ID = "zoho_books"

#: The root of each Books v3 path. The module is the segment after it.
ZOHO_BOOKS_PATH_ROOT = "/books/v3/"

_log = get_logger("gateway.api_connect")

#: The context read of the connect step.
ORGANIZATIONS_PATH = "/books/v3/organizations"

#: The op of the test read, and its one argument.
TEST_READ_OP = "list_invoices"
TEST_READ_ARGS: Mapping[str, str] = {"per_page": "1"}

#: The shape of a Zoho Books organization id.
ZOHO_ORG_ID = re.compile(r"[0-9]{1,20}")

#: The most organizations that one answer may name. More reads as unreadable.
MAX_ORGANIZATIONS = 50

#: The longest organization name that the pick shows.
MAX_NAME = 100

#: The default grant of a books connection (D-API-3): the admin role only.
GRANT_ADMIN = "admin"

META_ORGANIZATION_ID = "organization_id"
#: The client id of the customer's own app (API-11). It is public: the
#: secret stays in the sealed blob.
META_CLIENT_ID = "client_id"
META_TEMPLATE_VERSION = "template_version"
META_OPS_HASH = "ops_hash"
#: The hash of the class B and C ops at the connect (API-10c, D-API-10).
#: Public, as ``ops_hash`` is. The soft rule of :func:`ops_approved` reads it.
META_WRITE_OPS_HASH = "write_ops_hash"
META_GRANT = "grant"
#: The Salesforce org id of the token answer (MIR-4, ``crm_connectors.md``
#: §7.4 MR5): the ``00D`` part of the ``id`` URL. A sandbox refresh keeps the
#: host and makes a new org, so the mirror compares this id beside the host.
#: It is public, as the org id of Setup is. It names no member and no secret.
META_SOURCE_ORG_ID = "source_org_id"

#: The public facts of the row (§2.2). No other key reaches ``provider_meta``.
PUBLIC_META_KEYS: tuple[str, ...] = (
    META_LOCATION,
    META_API_DOMAIN,
    META_ACCOUNTS_SERVER,
    META_ORGANIZATION_ID,
    META_CLIENT_ID,
    META_TEMPLATE_VERSION,
    META_OPS_HASH,
    META_WRITE_OPS_HASH,
    META_GRANT,
    META_SOURCE_ORG_ID,
    # FLOW-1: "1" when the token answer named no usable ``scope``.
    META_SCOPES_UNCONFIRMED,
)

# ── Client credentials (API-11, §2.13) ──────────────────────────────────────

#: A client id or a client secret of the customer's app: 8 to 512 printable
#: ASCII characters with no space.
CLIENT_TEXT = re.compile(r"[\x21-\x7e]{8,512}")

#: The life of a token of the client credentials flow. The answer names no
#: ``expires_in``, so the gateway takes 600 seconds, and ``needs_refresh``
#: asks for a new token within 5 minutes of the end.
CLIENT_TOKEN_LIFE = timedelta(seconds=600)

#: The refusals of a token request that only a new connect repairs. The row
#: then reads ``needs_reconnect``, and nothing retries (§2.13).
CLIENT_STOP_CODES: frozenset[str] = frozenset(
    {"invalid_client_id", "invalid_client", "invalid_grant"})

#: The shape of a provider error code that the gateway passes on.
_ERROR_CODE = re.compile(r"[a-z_]{1,40}")

#: The ``id`` URL of a Salesforce token answer ends in ``/id/<org>/<user>``.
#: An org id starts with ``00D`` and a user id with ``005``, each 15 or 18
#: characters long (MIR-4, MR5).
_SALESFORCE_ID_URL = re.compile(
    r"/id/(00D[A-Za-z0-9]{12}(?:[A-Za-z0-9]{3})?)/005[A-Za-z0-9]{12}(?:[A-Za-z0-9]{3})?")


class ContextUnreadable(ValueError):
    """The answer of the context read cannot be used. The text names no value."""


# ── The state mark ──────────────────────────────────────────────────────────


def mark_state(state: str) -> str:
    """The state with its public routing mark."""
    return f"{STATE_MARK}{state}"


def unmark_state(value: str | None) -> str | None:
    """The signed state after the mark, or ``None`` when the mark is absent."""
    if not isinstance(value, str) or not value.startswith(STATE_MARK):
        return None
    return value[len(STATE_MARK):]


# ── The host and the calls ──────────────────────────────────────────────────


def template_host(template: Template, api_domain: str) -> str:
    """*api_domain* when it is a host of *template*, else :class:`UntrustedHost`.

    The token answer names the API domain, so it is input from outside.
    ``exchange_code`` checks it against the Zoho list already. This check
    binds it to the template too (§2.3, step 7). A template with a host
    suffix takes ``https://`` plus a host of ``template.suffix_host``, the
    same rule as ``call.check_host`` (API-11).
    """
    if template.host_suffix:
        host = api_domain.removeprefix("https://") if isinstance(api_domain, str) else ""
        if host == api_domain or suffix_host(host, template.host_suffix) is None:
            raise UntrustedHost("The API domain is not a host of the template")
        return api_domain
    if api_domain not in {origin for _, origin in template.hosts}:
        raise UntrustedHost("The API domain is not a host of the template")
    return api_domain


def admin_host(template: Template, raw: object) -> str | None:
    """The origin of the host that the admin typed, or ``None`` (§2.13).

    It trims spaces, ONE leading ``https://`` and ONE trailing ``/``. It
    never parses the rest as a URL: the rest must pass the one rule of the
    suffix as it is. The origin is ``https://`` plus the matched host.
    """
    if not template.host_suffix or not isinstance(raw, str) or len(raw) > 300:
        return None
    host = raw.strip().removeprefix("https://").removesuffix("/")
    if suffix_host(host, template.host_suffix) is None:
        return None
    return f"https://{host}"


def client_text_ok(value: object) -> bool:
    """True for a client id or secret of :data:`CLIENT_TEXT`."""
    return isinstance(value, str) and CLIENT_TEXT.fullmatch(value) is not None


def token_url(template: Template, origin: str) -> str:
    """The token URL on *origin*, a host that passed the rule (§2.13)."""
    return f"{template_host(template, origin)}{template.sign_in.token_path}"


def token_body(client_id: str, client_secret: str) -> bytes:
    """The form body of a client credentials request. The caller never logs
    it, because it holds the secret."""
    return urlencode({"grant_type": "client_credentials", "client_id": client_id,
                      "client_secret": client_secret}).encode("ascii")


def client_meta(template: Template, origin: str, client_id: str) -> dict[str, str]:
    """The ``provider_meta`` of a client credentials row: the API host, the
    client id, the template version, the op hash and the grant (§2.13). The
    sealed blob holds the same keys, so a refresh reads its host there."""
    meta = {
        META_API_DOMAIN: template_host(template, origin),
        META_CLIENT_ID: client_id,
        META_TEMPLATE_VERSION: str(template.version),
        META_OPS_HASH: ops_hash(template),
        META_GRANT: GRANT_ADMIN,
    }
    return {k: meta[k] for k in PUBLIC_META_KEYS if k in meta}


def client_token(origin: str, status: int, body: bytes, *, now: datetime,
                 provider_meta: Mapping[str, str], client_secret: str) -> SourceCredential:
    """The credential of a token answer of the client credentials flow.

    *origin* is the checked host that the request went to. The answer must
    name ``instance_url`` equal to it, else :class:`UntrustedHost`. A code of
    :data:`CLIENT_STOP_CODES` raises :class:`NeedsReconnect` with that code.
    Each other failure raises :class:`SourceError`. No error text holds a
    token, the secret or the answer.
    """
    try:
        data = json.loads(body)
    except (ValueError, UnicodeDecodeError, RecursionError):
        data = None
    data = data if isinstance(data, dict) else {}
    raw_error = data.get("error")
    error = raw_error if isinstance(raw_error, str) and _ERROR_CODE.fullmatch(raw_error) else ""
    if error in CLIENT_STOP_CODES:
        dead = NeedsReconnect(f"The token request was refused ({error})")
        dead.code = error
        raise dead
    token = data.get("access_token")
    if status >= 300 or error or not isinstance(token, str) or not token:
        failed = SourceError(f"The token request failed ({error or status})")
        failed.code = error
        raise failed
    if data.get("instance_url") != origin:
        raise UntrustedHost("The token answer names another host")
    meta = {k: v for k, v in provider_meta.items() if k != META_SOURCE_ORG_ID}
    org_id = source_org_id(data.get("id"))
    if org_id is not None:
        meta[META_SOURCE_ORG_ID] = org_id
    return SourceCredential(
        access_token=token, refresh_token="", expires_at=now + CLIENT_TOKEN_LIFE,
        provider_meta=meta, client_secret=client_secret)


def source_org_id(id_url: Any) -> str | None:
    """The Salesforce org id of the ``id`` URL of a token answer, in its 15
    character form, or ``None`` (MIR-4, MR5).

    A token answer is the one source of the id. A refresh takes it again, so
    an older id never stays: :func:`client_token` drops the old key first."""
    if not isinstance(id_url, str) or len(id_url) > 400:
        return None
    found = _SALESFORCE_ID_URL.search(id_url)
    return found.group(1)[:15] if found and id_url.endswith(found.group(0)) else None


def organizations_url(host: str) -> str:
    """The URL of the context read on *host*, a checked template host."""
    return f"{host}{ORGANIZATIONS_PATH}"


def call_url(host: str, template: Template, op: str, args: Mapping[str, Any],
             context: Mapping[str, str]) -> str:
    """The URL of *op* on *host*, through the ONE builder (§2.1).

    The builder refuses an argument that names a context key. The gateway then
    sets each context key, after the arguments (§2.3, step 5).
    """
    call = build(template, op, args)
    query = [*call.query, *sorted(context.items())]
    return f"{host}{call.path}" + (f"?{urlencode(query)}" if query else "")


def auth_headers(template: Template, access_token: str) -> dict[str, str]:
    """The headers of one call: the sign-in header and the plain encoding.

    Sign-in ``none`` (API-8a, §2.14) adds no sign-in header, and the token
    never goes. Each other kind sends the header of the template first.
    """
    sign_in = template.sign_in
    plain = {"Accept": "application/json", "Accept-Encoding": "identity"}
    if sign_in.kind == "none":
        return plain
    value = f"{sign_in.scheme} {access_token}" if sign_in.scheme else access_token
    return {sign_in.header: value, **plain}


def _json(body: bytes) -> dict[str, Any]:
    try:
        data = json.loads(body)
    except (ValueError, UnicodeDecodeError):
        raise ContextUnreadable("the answer is not JSON") from None
    if not isinstance(data, dict):
        raise ContextUnreadable("the answer is not a JSON object")
    return data


def _plain_name(value: object) -> str:
    """A short, printable copy of a name that Zoho sent (third-party text)."""
    spaced = " ".join(str(value or "").split())
    return "".join(ch for ch in spaced if ch.isprintable()).strip()[:MAX_NAME]


def parse_organizations(body: bytes) -> list[tuple[str, str]]:
    """The ``(organization_id, name)`` pairs of a ``/organizations`` answer.

    Raises :class:`ContextUnreadable` for an answer that is not a Zoho
    success, or that names an id that is not :data:`ZOHO_ORG_ID`. One bad id
    refuses the whole answer, so a pick never shows an id that a call cannot
    use. An id named twice counts once.
    """
    data = _json(body)
    if data.get("code") not in (0, "0"):
        raise ContextUnreadable("the answer is not a success")
    rows = data.get("organizations")
    if not isinstance(rows, list) or len(rows) > MAX_ORGANIZATIONS:
        raise ContextUnreadable("the answer has no list of organizations")
    out: list[tuple[str, str]] = []
    seen: set[str] = set()
    for row in rows:
        if not isinstance(row, dict):
            raise ContextUnreadable("an organization is not an object")
        raw = row.get("organization_id")
        if isinstance(raw, bool) or not isinstance(raw, str | int):
            raise ContextUnreadable("an organization has no id")
        org_id = str(raw)
        if not ZOHO_ORG_ID.fullmatch(org_id):
            raise ContextUnreadable("an organization id has the wrong shape")
        if org_id in seen:
            continue
        seen.add(org_id)
        out.append((org_id, _plain_name(row.get("name"))))
    return out


def read_answer_ok(template: Template, op: str, body: bytes) -> bool:
    """True when *body* is a JSON object that holds the list of *op*.

    The list key is the ``items`` key of the op's total mark. An op with no
    mark needs only a JSON object. API-11: an op with no mark also takes a
    JSON list, because the Salesforce ``recent`` read answers one.
    """
    row = template.op(op)
    if row is None:
        return False
    try:
        listed = json.loads(body)
    except (ValueError, UnicodeDecodeError, RecursionError):
        return False
    if isinstance(listed, list):
        return row.total is None
    try:
        data = _json(body)
    except ContextUnreadable:
        return False
    if row.total is not None and not isinstance(data.get(row.total.items), list):
        return False
    return data.get("code") in (None, 0, "0")


# ── The row ─────────────────────────────────────────────────────────────────


def _ops_digest(operations: Iterable[Operation]) -> str:
    """The hash of *operations*, in name order. The one hash form of §2.2."""
    ops = [
        {"name": op.name, "method": op.method, "path": op.path, "cls": op.cls,
         "path_shapes": [list(p) for p in op.path_shapes],
         "query": [list(q) for q in op.query],
         # API-10c-P: a choice puts a value of the template in the request,
         # so it is part of what the admin approved. An op with no choice
         # adds no key, so each older hash stays the same.
         **({"choices": [[k, [list(p) for p in pairs]] for k, pairs in op.choices]}
            if op.choices else {})}
        for op in sorted(operations, key=lambda o: o.name)
    ]
    digest = hashlib.sha256(
        json.dumps(ops, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    return f"sha256:{digest}"


def ops_hash(template: Template) -> str:
    """The hash of the approved operations of *template* (§2.2).

    For a T1 template, each op of the reviewed file is approved. A change of
    an op changes the hash, so a later slice can ask the admin again (§2.2,
    the rule of STU-B1b-3).
    """
    return _ops_digest(template.operations)


def _writes(template: Template) -> tuple[Operation, ...]:
    return tuple(op for op in template.operations if op.cls in ("B", "C"))


def write_ops_hash(template: Template) -> str:
    """The hash of the class B and C ops of *template* (API-10c, D-API-10).

    The connect of a scoped template stores it as
    :data:`META_WRITE_OPS_HASH`. A template with no write has the hash of the
    empty list."""
    return _ops_digest(_writes(template))


# ── The scopes of a row (API-10c, task 5219) ────────────────────────────────


def _scope_table(template: Template) -> Mapping[str, str] | None:
    """The module to scope map of *template*, or ``None``.

    Only the T1 Zoho Books template has one. An org template never names a
    client (``template.validate_org``), so it never matches."""
    if template.id == ZOHO_BOOKS_ID and template.sign_in.client == "zoho":
        return ZOHO_BOOKS_SCOPE_OF_MODULE
    return None


def path_scope(path: str) -> str | None:
    """The scope of a Books *path*: the scope of its first segment after
    :data:`ZOHO_BOOKS_PATH_ROOT`, or ``None``."""
    if not isinstance(path, str) or not path.startswith(ZOHO_BOOKS_PATH_ROOT):
        return None
    module = path[len(ZOHO_BOOKS_PATH_ROOT):].split("/", 1)[0]
    return ZOHO_BOOKS_SCOPE_OF_MODULE.get(module)


def op_scope(template: Template, op: Operation) -> str | None:
    """The scope that *op* of *template* needs, or ``None`` for a template
    with no scope table."""
    if _scope_table(template) is None:
        return None
    return path_scope(op.path)


def scoped(template: Template) -> bool:
    """True when each op of *template* maps to a scope that the connect asks
    for. Only then does the soft rule of :func:`ops_approved` apply."""
    if _scope_table(template) is None:
        return False
    asked = set(ZOHO_BOOKS_SCOPES)
    return all(op_scope(template, op) in asked for op in template.operations)


def scope_missing(template: Template, op: Operation, granted: Sequence[str]) -> bool:
    """True when the consent of a row (*granted*) lacks the scope of *op*.

    The call then answers 409 ``needs_reconnect`` and sends nothing. An op of
    a held scope still runs. A template with no scope table is never
    refused here. An op of a scoped template with no scope is refused, so a
    gap in the map fails closed."""
    if _scope_table(template) is None:
        return False
    need = op_scope(template, op)
    return need is None or need not in set(granted or ())


def missing_scopes(template: Template, granted: Sequence[str]) -> tuple[str, ...]:
    """The scopes that the ops of *template* need and *granted* lacks.

    A connected row with one such scope reads ``needs_reconnect`` in the
    status route and in the connection list, so an admin sees "Connect
    again". Empty for a template with no scope table."""
    if _scope_table(template) is None:
        return ()
    held = set(granted or ())
    need = {op_scope(template, op) for op in template.operations}
    return tuple(sorted(s for s in need if s is not None and s not in held))


# ── The approval of the ops (API-10c, D-API-10) ─────────────────────────────

#: The verdicts of :func:`ops_verdict`.
OPS_SAME = "same"
OPS_SOFT = "soft"
OPS_CHANGED = "changed"

#: The pairs of a template id and a stored hash that logged
#: ``api.ops_soft_change`` in this process. At most :data:`_SOFT_SEEN_MAX`.
_soft_seen: set[tuple[str, str]] = set()
_SOFT_SEEN_MAX = 256


def ops_verdict(template: Template, provider_meta: Mapping[str, Any]) -> str:
    """:data:`OPS_SAME`, :data:`OPS_SOFT` or :data:`OPS_CHANGED` for a row.

    The rule (D-API-10):

    1. The stored ``ops_hash`` equals :func:`ops_hash`: same.
    2. The template is not :func:`scoped`, or the row stores no
       ``ops_hash``: changed. Salesforce and each org template stop here.
    3. The row stores :data:`META_WRITE_OPS_HASH`: soft when it equals
       :func:`write_ops_hash`, else changed.
    4. The row stores no write hash: soft while the template has no class B
       or C op, else changed.
    """
    meta = provider_meta or {}
    stored = meta.get(META_OPS_HASH)
    if isinstance(stored, str) and stored == ops_hash(template):
        return OPS_SAME
    if not stored or not scoped(template):
        return OPS_CHANGED
    write = meta.get(META_WRITE_OPS_HASH)
    if write:
        return OPS_SOFT if write == write_ops_hash(template) else OPS_CHANGED
    return OPS_CHANGED if _writes(template) else OPS_SOFT


def ops_approved(template: Template, provider_meta: Mapping[str, Any]) -> bool:
    """True when the row of *provider_meta* may run the ops of *template*.

    THE approval of §2.2. The read route, the chat list, the org read and
    the two status routes call it, and nothing else compares ``ops_hash``. A
    soft change logs ``api.ops_soft_change`` once for each template and
    stored hash in this process. The line names the template only: no
    token, no value."""
    verdict = ops_verdict(template, provider_meta)
    if verdict == OPS_SOFT:
        key = (template.id, str((provider_meta or {}).get(META_OPS_HASH)))
        if key not in _soft_seen and len(_soft_seen) < _SOFT_SEEN_MAX:
            _soft_seen.add(key)
            _log.info("api.ops_soft_change", template=template.id)
    return verdict != OPS_CHANGED


def provider_meta(template: Template, credential_meta: Mapping[str, str], *,
                  organization_id: str) -> dict[str, str]:
    """The ``provider_meta`` of the row: the public facts of §2.2 only.

    The data centre comes from the credential that the code exchange made.
    Each other key of *credential_meta* is dropped. The grant is
    :data:`GRANT_ADMIN`. FLOW-1: the mark :data:`META_SCOPES_UNCONFIRMED` of
    the code exchange stays, with the value ``"1"`` only.
    """
    if not ZOHO_ORG_ID.fullmatch(organization_id or ""):
        raise ContextUnreadable("the organization id has the wrong shape")
    meta = {
        key: str(credential_meta[key])
        for key in (META_LOCATION, META_API_DOMAIN, META_ACCOUNTS_SERVER)
        if credential_meta.get(key)
    }
    meta.update({
        META_ORGANIZATION_ID: organization_id,
        META_TEMPLATE_VERSION: str(template.version),
        META_OPS_HASH: ops_hash(template),
        # API-10c: the write hash, so a later read op needs no new approval.
        META_WRITE_OPS_HASH: write_ops_hash(template),
        META_GRANT: GRANT_ADMIN,
    })
    if credential_meta.get(META_SCOPES_UNCONFIRMED) == "1":
        meta[META_SCOPES_UNCONFIRMED] = "1"
    return {k: meta[k] for k in PUBLIC_META_KEYS if k in meta}


# ── A reconnect (FLOW-4, §2.11) ─────────────────────────────────────────────


def stored_organization(provider_meta: Mapping[str, Any] | None) -> str | None:
    """The Zoho organization id of a row, or ``None`` when it holds no valid one."""
    value = str((provider_meta or {}).get(META_ORGANIZATION_ID) or "")
    return value if ZOHO_ORG_ID.fullmatch(value) else None


def reconnect_pick(stored: str | None, state: str, choices: Sequence[str]) -> str | None:
    """The organization that a consent takes with no pick, or ``None``: ask.

    *stored* is the organization of the row, *state* its :func:`attention`,
    and *choices* the ids of the consent. FLOW-4, §2.11. Pure.

    * No stored one: one choice connects, and several ask.
    * The consent does not hold the stored one: ask, also with one choice,
      because the books of the company would change without a word.
    * The row asks for a sign-in: take the stored one.
    * The row works: one choice connects, and several ask, because an admin
      has no other way to change the organization.
    """
    only = choices[0] if len(choices) == 1 else None
    if stored is None:
        return only
    if stored not in choices:
        return None
    return stored if state != ATTENTION_NONE else only


def keep_grant(meta: Mapping[str, str], old: Mapping[str, Any] | None) -> dict[str, str]:
    """*meta* of a new consent, with the grant of the *old* row (FLOW-4).

    The grant is the one setting of the row. It stays for the same
    organization only: a wide grant must never open the books of another
    one. Each other key is a fact of the consent, the pick or the template.
    """
    out = dict(meta)
    grant = (old or {}).get(META_GRANT)
    same = stored_organization(old) == stored_organization(meta) is not None
    if same and isinstance(grant, str) and grant:
        out[META_GRANT] = grant
    return out


# ── The state of a connection (FLOW-1, integrations_console.md §3.11) ──────

#: The values of ``attention`` (§3.11.2). The list never sends ``finishing``.
ATTENTION_NONE = "none"
ATTENTION_FINISHING = "finishing"
ATTENTION_RECONNECT = "reconnect"
ATTENTION_MORE_ACCESS = "more_access"
ATTENTION_DISCONNECTED = "disconnected"

#: The closed list of reason codes (§3.11.3). The gateway sends no other
#: code. ``new_operations`` belongs to FLOW-2, and this slice never sends it.
REASON_PICK_ORGANIZATION = "pick_organization"
REASON_TOKEN_REFUSED = "token_refused"
REASON_OPERATIONS_CHANGED = "operations_changed"
REASON_NEW_OPERATIONS = "new_operations"
REASON_MISSING_SCOPE = "missing_scope"
REASON_TEMPLATE_UNAVAILABLE = "template_unavailable"
REASON_CONNECTION_ERROR = "connection_error"
REASON_DISCONNECTED = "disconnected"
REASONS: tuple[str, ...] = (
    REASON_PICK_ORGANIZATION, REASON_TOKEN_REFUSED, REASON_OPERATIONS_CHANGED,
    REASON_NEW_OPERATIONS, REASON_MISSING_SCOPE, REASON_TEMPLATE_UNAVAILABLE,
    REASON_CONNECTION_ERROR, REASON_DISCONNECTED,
)

#: The state of each reason. The first state of :data:`_ORDER` wins.
_STATE_OF: Mapping[str, str] = {
    REASON_PICK_ORGANIZATION: ATTENTION_FINISHING,
    REASON_DISCONNECTED: ATTENTION_DISCONNECTED,
    REASON_TOKEN_REFUSED: ATTENTION_RECONNECT,
    REASON_OPERATIONS_CHANGED: ATTENTION_RECONNECT,
    REASON_TEMPLATE_UNAVAILABLE: ATTENTION_RECONNECT,
    REASON_CONNECTION_ERROR: ATTENTION_RECONNECT,
    REASON_MISSING_SCOPE: ATTENTION_MORE_ACCESS,
    REASON_NEW_OPERATIONS: ATTENTION_MORE_ACCESS,
}
_ORDER: tuple[str, ...] = (
    ATTENTION_FINISHING, ATTENTION_DISCONNECTED, ATTENTION_RECONNECT,
    ATTENTION_MORE_ACCESS, ATTENTION_NONE,
)

#: The row status words that this function reads. Each other word that is
#: not ``connected`` reads as an error of the row, so it never reads usable.
_ROW_CONNECTED = "connected"
_ROW_DISCONNECTED = "disconnected"
_ROW_DEAD_TOKEN = frozenset({"needs_reconnect", "needs_reset"})
_ROW_ERROR = "error"


@dataclass(frozen=True)
class Attention:
    """The three keys of §3.11.3 for one connection. No token, no secret and
    no provider text: each id and title comes from the template or a table
    of this module."""

    attention: str
    reasons: tuple[str, ...] = ()
    missing_scopes: tuple[tuple[str, str], ...] = ()
    missing_operations: tuple[tuple[str, str], ...] = ()

    def missing(self) -> dict[str, list[dict[str, str]]]:
        """``{"scopes": [...], "operations": [...]}``, always both keys."""
        return {
            "scopes": [{"id": i, "title": t} for i, t in self.missing_scopes],
            "operations": [{"id": i, "title": t} for i, t in self.missing_operations],
        }

    def keys(self) -> dict[str, Any]:
        """The three keys, as a response model takes them."""
        return {"attention": self.attention, "reasons": list(self.reasons),
                "missing": self.missing()}


def empty_missing() -> dict[str, list[dict[str, str]]]:
    """The ``missing`` of a row with nothing missing."""
    return {"scopes": [], "operations": []}


def attention(status: str | None, last_error: str | None, template: Template | None,
              provider_meta: Mapping[str, Any] | None, scopes: Sequence[str] | None,
              *, finishing: bool = False) -> Attention:
    """THE state of an API connection (§3.11.2, §3.11.3). Pure.

    *status* is ``None`` when the org has no row. *template* is ``None``
    when the template of the row does not load. *finishing* is True only
    for the status route of the admin who started a pending pick. The rule:

    * ``pick_organization`` when *finishing*.
    * ``disconnected`` for a disconnected row.
    * ``token_refused`` for a row whose sign-in died.
    * ``template_unavailable`` when the template does not load, or when the
      row says so. ``connection_error`` for each other row in ``error``.
    * ``operations_changed`` when :func:`ops_verdict` says changed. It reads
      the verdict and never :func:`ops_approved`, which logs.
    * ``missing_scope`` when :func:`missing_scopes` names a scope.

    The first state of the order finishing, disconnected, reconnect,
    more_access, none wins, and ``reasons`` keeps each code. ``missing``
    is empty unless the state is ``more_access``. The mark
    :data:`META_SCOPES_UNCONFIRMED` alone never changes the state.
    """
    reasons: list[str] = []
    if finishing:
        reasons.append(REASON_PICK_ORGANIZATION)
    if status is not None:
        reasons.extend(_row_reasons(status, last_error, template, provider_meta, scopes))
    states = {_STATE_OF[r] for r in reasons}
    state = next(s for s in _ORDER if s in states or s == ATTENTION_NONE)
    if state != ATTENTION_MORE_ACCESS or template is None:
        return Attention(state, tuple(reasons))
    lacking = missing_scopes(template, scopes or ())
    ops = sorted((op.name, op.title) for op in template.operations
                 if scope_missing(template, op, scopes or ()))
    return Attention(
        state, tuple(reasons),
        missing_scopes=tuple((s, ZOHO_BOOKS_SCOPE_TITLES.get(s, s)) for s in lacking),
        missing_operations=tuple(ops),
    )


#: The templates that the console can start a sign-in for: the ``hasConsent``
#: of ``lib/connectionActs.ts``. Only these get a deep link (§3.11.4).
CONSOLE_SIGN_IN: frozenset[str] = frozenset({"zoho_books", "salesforce"})


def connect_href(template_id: object) -> str:
    """THE deep link that opens the connect dialog of *template_id* (FLOW-5,
    §3.11.4), or "" for a template with no sign-in in the console. It is a
    path of the app with no host. The page reads it in ``lib/apiConnect.ts``
    (``connectAsk``). It starts no sign-in and changes no row."""
    if not isinstance(template_id, str) or template_id not in CONSOLE_SIGN_IN:
        return ""
    return f"/integrations?view=apis&connect={template_id}"


def _row_reasons(status: str, last_error: str | None, template: Template | None,
                 provider_meta: Mapping[str, Any] | None,
                 scopes: Sequence[str] | None) -> list[str]:
    """The reason codes of a row that exists, in the order of the states."""
    if status == _ROW_DISCONNECTED:
        return [REASON_DISCONNECTED]
    out: list[str] = []
    if status in _ROW_DEAD_TOKEN:
        out.append(REASON_TOKEN_REFUSED)
    if template is None or last_error == REASON_TEMPLATE_UNAVAILABLE:
        out.append(REASON_TEMPLATE_UNAVAILABLE)
    elif status != _ROW_CONNECTED and status not in _ROW_DEAD_TOKEN:
        out.append(REASON_CONNECTION_ERROR)
    if template is None:
        return out
    if ops_verdict(template, provider_meta or {}) == OPS_CHANGED:
        out.append(REASON_OPERATIONS_CHANGED)
    if missing_scopes(template, scopes or ()):
        out.append(REASON_MISSING_SCOPE)
    return out


# ── The pending pick ────────────────────────────────────────────────────────


@dataclass(frozen=True)
class PendingPick:
    """A consent that found several organizations, until the admin picks one."""

    member: str
    credential: SourceCredential
    choices: tuple[tuple[str, str], ...]


def credential_text(credential: SourceCredential) -> str:
    """The plain JSON of *credential*. The caller seals it before it stores it."""
    return json.dumps({
        "access_token": credential.access_token,
        "refresh_token": credential.refresh_token,
        "expires_at": credential.expires_at.isoformat(),
        "scopes": list(credential.scopes),
        "provider_meta": dict(credential.provider_meta),
    }, separators=(",", ":"))


def credential_from_text(text: str) -> SourceCredential | None:
    """The credential of :func:`credential_text`, or ``None`` for a bad shape."""
    try:
        data = json.loads(text)
        return SourceCredential(
            access_token=str(data["access_token"]),
            refresh_token=str(data["refresh_token"]),
            expires_at=datetime.fromisoformat(str(data["expires_at"])),
            scopes=tuple(str(s) for s in data.get("scopes") or ()),
            provider_meta={str(k): str(v) for k, v in (data.get("provider_meta") or {}).items()},
        )
    except (ValueError, KeyError, TypeError, AttributeError):
        return None


def pending_record(member: str, sealed_credential: str,
                   choices: list[tuple[str, str]]) -> str:
    """The JSON of a pending pick. *sealed_credential* is already sealed."""
    return json.dumps({
        "member": member, "credential": sealed_credential,
        "choices": [[i, n] for i, n in choices],
    }, separators=(",", ":"))


def pending_member(raw: Any) -> str | None:
    """The member of a pending record, with no open of the credential.

    API-5 (gap 3 of §2.11): the pick reads the member first, and it takes the
    entry only for that member. ``None`` for a bad record.
    """
    try:
        member = json.loads(raw)["member"]
    except (TypeError, ValueError, KeyError):
        return None
    return member if isinstance(member, str) else None


def pending_from(raw: Any, open_value: Any) -> PendingPick | None:
    """The pending pick of *raw*, or ``None`` for a bad or unopened record.

    *open_value* opens the sealed credential (``store.open_value``).
    """
    try:
        data = json.loads(raw)
        plain = open_value(str(data["credential"]))
        credential = credential_from_text(plain) if plain else None
        choices = tuple((str(i), str(n)) for i, n in data["choices"])
        if credential is None or not choices:
            return None
        if not all(ZOHO_ORG_ID.fullmatch(i) for i, _ in choices):
            return None
        return PendingPick(member=str(data["member"]), credential=credential,
                           choices=choices)
    except (TypeError, ValueError, KeyError, AttributeError):
        return None


__all__ = [
    "ATTENTION_DISCONNECTED",
    "ATTENTION_FINISHING",
    "ATTENTION_MORE_ACCESS",
    "ATTENTION_NONE",
    "ATTENTION_RECONNECT",
    "CLIENT_STOP_CODES",
    "CLIENT_TEXT",
    "CLIENT_TOKEN_LIFE",
    "GRANT_ADMIN",
    "MAX_ORGANIZATIONS",
    "META_CLIENT_ID",
    "META_GRANT",
    "META_OPS_HASH",
    "META_ORGANIZATION_ID",
    "META_SCOPES_UNCONFIRMED",
    "META_SOURCE_ORG_ID",
    "META_TEMPLATE_VERSION",
    "META_WRITE_OPS_HASH",
    "OPS_CHANGED",
    "OPS_SAME",
    "OPS_SOFT",
    "ORGANIZATIONS_PATH",
    "PUBLIC_META_KEYS",
    "REASONS",
    "STATE_MARK",
    "STATE_PURPOSE",
    "TEST_READ_ARGS",
    "TEST_READ_OP",
    "ZOHO_BOOKS_ID",
    "ZOHO_BOOKS_PATH_ROOT",
    "ZOHO_BOOKS_SCOPES",
    "ZOHO_BOOKS_SCOPE_OF_MODULE",
    "ZOHO_BOOKS_SCOPE_TITLES",
    "ZOHO_ORG_ID",
    "Attention",
    "ContextUnreadable",
    "PendingPick",
    "admin_host",
    "attention",
    "auth_headers",
    "call_url",
    "client_meta",
    "client_text_ok",
    "client_token",
    "connect_href",
    "credential_from_text",
    "credential_text",
    "empty_missing",
    "mark_state",
    "missing_scopes",
    "op_scope",
    "ops_approved",
    "ops_hash",
    "ops_verdict",
    "organizations_url",
    "parse_organizations",
    "path_scope",
    "pending_from",
    "pending_member",
    "pending_record",
    "provider_meta",
    "read_answer_ok",
    "scope_missing",
    "scoped",
    "source_org_id",
    "template_host",
    "token_body",
    "token_url",
    "unmark_state",
    "write_ops_hash",
]
