"""The API templates of one org: the store, the loader and the connect plan
(API-8a S3b, D228).

Spec: ``project-docs/specs/api_connections.md`` §2.14. A T1 template is a
reviewed file (``connections/api.TEMPLATES``). A template that an admin of an
org approved lives in the table ``api_org_templates`` (migration 591), and
each reader that must see one loads it through :func:`load`. This module
holds each statement of that table, so no second module reads or writes it.

**The loader** (:func:`load`):

1. A T1 id answers the object of ``TEMPLATES``. The store is not read, so an
   org row never takes the place of a T1 template.
2. **The kill switch.** An org id loads only while ``API_DISCOVERY_ORGS``
   holds the org. :func:`org_ids` follows the same rule, and ``closed_list``
   and ``chat_connections`` read it. With the flag off, no org row is read.
3. The row comes from the caller's tenant session. :func:`template_from_body`
   builds the ``Template``: the id and the version from the columns, one host
   from the host column, no context and :data:`ORG_TEMPLATE_LIMITS`. Each op
   comes from ``template.preset_operation`` only. A body key outside the
   draft shape (a pattern, ``limits``, ``version``, ``id``, ``hosts``,
   ``answer_cap``, ``paging``, ``secret_fields``) fails the load. Then
   ``validate_org`` and the text rule run again.
4. ``ops_hash`` of the template must equal the ``ops_hash`` column, and
   :func:`body_hash` must equal the ``body_hash`` column. ``ops_hash`` does
   not cover the sign-in, the host or the label, and ``body_hash`` does. So a
   body that another writer changed loads as nothing until an admin connects
   again. The connect route is the only writer of ``body``.
5. A row that fails answers ``None``, and the log line
   ``api.template_invalid`` names the id only.

A loaded org template is never ``api.is_first_party``, so the chat frames its
text (§2.4).

**The connect plan** (:func:`plan_connect`) is the pure part of
``POST /integrations/api/org/connect``: the body, the id rule, the reserved
ids, the host rule, the approved ops, the caps and the key. It builds the
template with :func:`template_from_body`, the SAME builder as the loader, so
the route and the loader never disagree. A refusal raises :class:`Refused`,
whose code and rule hold no input value.

This module sends nothing: no egress step, no ``httpx`` and no guard
(``test_api_call_egress.py`` holds it). It reads no environment and imports
no ``acb_skills.integrations`` (``test_api_no_env_credentials.py``). Fences:
``tests/unit/test_api_org_templates.py`` and
``tests/unit/test_api_org_templates_r8.py`` (R8).
"""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

from acb_common import get_logger
from acb_common.api_connections_flag import api_discovery_allowed
from acb_skills.hidden_text import strip_hidden
from sqlalchemy import text

from gateway.connections import api as api_templates
from gateway.connections.api import connect
from gateway.connections.api.template import (
    MAX_ORG_OPS,
    MAX_ORG_QUERY_KEYS,
    MAX_TEXT,
    ORG_SIGN_INS,
    TEMPLATE_ID_PATTERN,
    Limits,
    SignIn,
    Template,
    TemplateError,
    preset_operation,
    validate_org,
)

_log = get_logger("gateway.api_org_templates")

#: The call limits of every org template (§2.14). The stored body holds no
#: limits. With no daily cap, the daily budget is ``call.DEFAULT_DAILY_BUDGET``.
ORG_TEMPLATE_LIMITS = Limits(per_minute=60, per_day=None)

#: The most org templates of one org. One more is 409 ``too_many_templates``.
MAX_ORG_TEMPLATES = 25

#: The largest connect body, and the largest stored body. The stored body is
#: measured as Postgres writes ``body::text`` (:func:`stored_size`), so the
#: code and the CHECK ``api_org_templates_body_size`` take one number.
MAX_BODY_BYTES = 64 * 1024

#: The key of the advisory lock of the org templates of one org. The connect
#: and the disconnect take it FIRST, then the lock of the provider, so the cap
#: of :data:`MAX_ORG_TEMPLATES` counts under it and no two connects race.
ORG_LOCK_PREFIX = "api.org_templates:"

#: The longest ``source_url``.
MAX_SOURCE_URL = 500

#: The sources of a draft: an OpenAPI document (T2) or the model (T3).
SOURCES: tuple[str, ...] = ("openapi", "ai")

#: The one region of an org template. Its origin is ``https://`` plus the host.
REGION = "main"

#: The keys of a stored body, and no other. Each one is required.
BODY_KEYS: frozenset[str] = frozenset({"label", "summary", "sign_in", "operations"})
#: The keys of the sign-in of a body or a draft. ``kind`` is required.
SIGN_IN_KEYS: frozenset[str] = frozenset({"kind", "header", "scheme"})
#: The keys of an op of a body or a draft. The two maps may be absent.
OP_KEYS: frozenset[str] = frozenset({"name", "path", "title", "path_keys", "query_keys"})
_OP_REQUIRED: frozenset[str] = frozenset({"name", "path", "title"})

#: The keys of a draft (the wire shape of S3, S4 and S5). ``source_url`` may
#: be absent.
DRAFT_KEYS: frozenset[str] = frozenset({
    "service_id", "label", "summary", "host", "sign_in", "source", "source_url", "operations"})
_DRAFT_REQUIRED: frozenset[str] = DRAFT_KEYS - {"source_url"}

#: The keys of a connect body. ``key`` may be absent.
CONNECT_KEYS: frozenset[str] = frozenset({"draft", "approved", "test_op", "confirmed_host", "key"})
_CONNECT_REQUIRED: frozenset[str] = CONNECT_KEYS - {"key"}

#: The rules of ``validate`` and ``validate_org`` that a host breaks.
_HOST_RULES: frozenset[str] = frozenset({"http_host", "private_host", "foreign_host"})

#: The control characters of the text rule: Cc, the line and paragraph
#: separators, and a lone surrogate.
_CONTROL: frozenset[str] = frozenset({"Cc", "Zl", "Zp", "Cs"})

_ID = re.compile(TEMPLATE_ID_PATTERN)
_NOT_ID = re.compile(r"[^a-z0-9_]")
#: The host part of a document address: ASCII letters, digits, dots and
#: hyphens, with no user name and no port.
_NETLOC = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9.-]{0,252})")

_READ_SQL = (
    "SELECT template_id, version, body, ops_hash, body_hash, host "
    "FROM api_org_templates "
    "WHERE organization_id = CAST(:org AS uuid) AND template_id = :id"
)
# No LIMIT on purpose: the cap holds under the org lock, and a row past the
# cap (an older race) must still list, or its access rule cannot be written.
_IDS_SQL = (
    "SELECT template_id FROM api_org_templates "
    "WHERE organization_id = CAST(:org AS uuid) ORDER BY template_id"
)
_ROOM_SQL = (
    "SELECT count(*) AS held, "
    "coalesce(bool_or(template_id = :id), false) AS mine "
    "FROM api_org_templates WHERE organization_id = CAST(:org AS uuid)"
)
_SAVE_SQL = (
    "INSERT INTO api_org_templates "
    "(organization_id, template_id, version, body, ops_hash, body_hash, source, "
    "source_url, host, approved_by, approved_at, updated_at) "
    "VALUES (CAST(:org AS uuid), :id, 1, CAST(:body AS jsonb), :ops_hash, :body_hash, "
    ":source, :source_url, :host, lower(:approved_by), now(), now()) "
    "ON CONFLICT (organization_id, template_id) DO UPDATE SET "
    "version = api_org_templates.version + 1, body = EXCLUDED.body, "
    "ops_hash = EXCLUDED.ops_hash, body_hash = EXCLUDED.body_hash, "
    "source = EXCLUDED.source, source_url = EXCLUDED.source_url, host = EXCLUDED.host, "
    "approved_by = EXCLUDED.approved_by, approved_at = now(), updated_at = now() "
    "RETURNING version"
)
_DELETE_SQL = (
    "DELETE FROM api_org_templates "
    "WHERE organization_id = CAST(:org AS uuid) AND template_id = :id"
)


class BodyError(ValueError):
    """A body or a draft that does not fit its shape. ``rule`` names the
    rule, and the text holds no value."""

    def __init__(self, rule: str) -> None:
        super().__init__(rule)
        self.rule = rule


class Refused(Exception):
    """A refusal of the connect plan. ``status`` is the HTTP status, ``code``
    names the reason and ``rule`` names the rule of the validator, or is
    empty. No field holds an input value."""

    def __init__(self, status: int, code: str, rule: str = "") -> None:
        super().__init__(code)
        self.status = status
        self.code = code
        self.rule = rule

    def detail(self) -> dict[str, str]:
        """The ``detail`` of the HTTP answer: the code, and the rule if any."""
        return {"code": self.code, **({"rule": self.rule} if self.rule else {})}


@dataclass(frozen=True)
class Stored:
    """One row of ``api_org_templates``, as the loader reads it."""

    template_id: str
    version: int
    body: Any
    ops_hash: str
    body_hash: str
    host: str


@dataclass(frozen=True)
class Plan:
    """A connect that passed every pure check. ``key`` is the API key, or
    ``None`` for sign-in ``none``. The caller never logs it."""

    template: Template
    body: dict[str, Any]
    host: str
    source: str
    source_url: str | None
    test_op: str
    key: str | None
    ops_hash: str
    body_hash: str

    @property
    def origin(self) -> str:
        """The origin of the one host: ``https://`` plus the bare host."""
        return f"https://{self.host}"


# ── The text rule and the hashes ────────────────────────────────────────────


def text_ok(value: object, most: int = MAX_TEXT) -> bool:
    """True for a text of at most *most* characters that equals
    ``strip_hidden(value)`` and holds no control character (§2.14)."""
    return (isinstance(value, str) and len(value) <= most and strip_hidden(value) == value
            and not any(unicodedata.category(ch) in _CONTROL for ch in value))


def _check_texts(node: object) -> None:
    """Each key and each text of *node* passes :func:`text_ok`. A value that
    is not a text, a map or a list fails as ``shape``."""
    if isinstance(node, str):
        if not text_ok(node):
            raise BodyError("text")
    elif isinstance(node, Mapping):
        for key, value in node.items():
            if not isinstance(key, str) or not text_ok(key):
                raise BodyError("text")
            _check_texts(value)
    elif isinstance(node, list):
        for value in node:
            _check_texts(value)
    else:
        raise BodyError("shape")


def _canonical(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode()


def stored_size(body: Any) -> int:
    """The bytes of ``body::text`` as Postgres writes a JSONB value: the
    separators ``", "`` and ``": "``, and UTF-8 with no ASCII escape. The
    text rule refuses each control character, so no other escape differs."""
    return len(json.dumps(body, ensure_ascii=False, separators=(", ", ": ")).encode("utf-8"))


def org_lock_key(org: str) -> str:
    """The key of the org lock (:data:`ORG_LOCK_PREFIX`)."""
    return f"{ORG_LOCK_PREFIX}{org}"


def body_hash(template_id: str, host: str, body: Any) -> str:
    """The hash of the id, the host and the body (§2.14). Unlike
    ``connect.ops_hash`` it covers the sign-in, the label and the host."""
    digest = hashlib.sha256(_canonical({"id": template_id, "host": host, "body": body}))
    return f"sha256:{digest.hexdigest()}"


# ── The one builder of an org template ──────────────────────────────────────


def _closed(node: object, allowed: frozenset[str], required: frozenset[str]) -> Mapping[str, Any]:
    if not isinstance(node, Mapping) or not set(node) <= allowed or not set(node) >= required:
        raise BodyError("shape")
    return node


def _key_map(value: object) -> Mapping[str, str]:
    if value is None:
        return {}
    if not isinstance(value, Mapping) or not all(isinstance(v, str) for v in value.values()):
        raise BodyError("shape")
    return value


def template_from_body(template_id: str, version: int, host: str, body: Any) -> Template:
    """The ``Template`` of a stored body (§2.14), or :class:`BodyError` and
    :class:`TemplateError`.

    The id and the version come from the columns. The hosts are
    ``((REGION, "https://" + host),)``. The context is empty, and the limits
    are :data:`ORG_TEMPLATE_LIMITS`. Each op comes from
    ``template.preset_operation``, so a stored row never holds a pattern. A
    body key outside :data:`BODY_KEYS`, :data:`SIGN_IN_KEYS` or
    :data:`OP_KEYS` fails as ``shape``. Then the text rule and
    ``validate_org`` run.
    """
    if (not isinstance(host, str) or len(_canonical(body)) > MAX_BODY_BYTES
            or stored_size(body) > MAX_BODY_BYTES):
        raise BodyError("over_cap")
    data = _closed(body, BODY_KEYS, BODY_KEYS)
    _check_texts(data)
    sign_in = _closed(data["sign_in"], SIGN_IN_KEYS, frozenset({"kind"}))
    ops = data["operations"]
    if not isinstance(ops, list) or not ops or len(ops) > MAX_ORG_OPS:
        raise BodyError("over_cap" if isinstance(ops, list) and ops else "shape")
    operations = []
    for raw in ops:
        op = _closed(raw, OP_KEYS, _OP_REQUIRED)
        query_keys = _key_map(op.get("query_keys"))
        if len(query_keys) > MAX_ORG_QUERY_KEYS:
            raise BodyError("over_cap")
        operations.append(preset_operation(op["name"], op["path"], op["title"],
                                           _key_map(op.get("path_keys")), query_keys))
    template = Template(
        id=template_id, label=data["label"], summary=data["summary"],
        hosts=((REGION, f"https://{host}"),),
        sign_in=SignIn(kind=sign_in["kind"], header=sign_in.get("header", ""),
                       scheme=sign_in.get("scheme", "")),
        context=(), operations=tuple(operations), limits=ORG_TEMPLATE_LIMITS,
        version=version,
    )
    validate_org(template, api_templates.CLIENT_HOSTS)
    return template


# ── The loader ──────────────────────────────────────────────────────────────


def from_stored(stored: Stored) -> Template | None:
    """The template of one row, or ``None`` when it fails a rule or a hash.
    The log line names the id only."""
    try:
        body = json.loads(stored.body) if isinstance(stored.body, str) else stored.body
        template = template_from_body(stored.template_id, stored.version, stored.host, body)
    except (BodyError, TemplateError, ValueError, TypeError, KeyError):
        _log.warning("api.template_invalid", template=stored.template_id)
        return None
    if (connect.ops_hash(template) != stored.ops_hash
            or body_hash(stored.template_id, stored.host, body) != stored.body_hash):
        _log.warning("api.template_invalid", template=stored.template_id)
        return None
    return template


async def _read(db: Any, org: str, template_id: str) -> Stored | None:
    """The row of *template_id* in the caller's tenant session, or ``None``."""
    row = (await db.execute(text(_READ_SQL), {"org": str(org), "id": template_id})).first()
    if row is None:
        return None
    return Stored(template_id=row.template_id, version=int(row.version), body=row.body,
                  ops_hash=str(row.ops_hash), body_hash=str(row.body_hash), host=str(row.host))


async def load(db: Any, org: str, name: object) -> Template | None:
    """THE loader of a template for *org* (§2.14), in the session *db*.

    A T1 id answers ``api.template`` and reads no row. An org id answers
    ``None`` while ``API_DISCOVERY_ORGS`` does not hold *org*, with no read.
    Else the row of *db*, through :func:`from_stored`.
    """
    if not isinstance(name, str) or not _ID.fullmatch(name):
        return None
    if name in api_templates.TEMPLATES:
        return api_templates.template(name)
    if not api_discovery_allowed(org):
        return None
    stored = await _read(db, org, name)
    return from_stored(stored) if stored is not None else None


async def holds(db: Any, org: str, template_id: str) -> bool:
    """True when *org* holds a template row of *template_id*, in the
    caller's tenant session. The draft route (S4a) sets
    ``replaces_existing`` from it. It reads the row only and builds nothing,
    so a row that fails a rule still counts."""
    if not isinstance(template_id, str) or not _ID.fullmatch(template_id):
        return False
    return await _read(db, org, template_id) is not None


async def org_ids(db: Any, org: str) -> list[str]:
    """The ids of the org templates of *org*, in id order, and no T1 id.
    Empty, with no read, while ``API_DISCOVERY_ORGS`` does not hold *org*."""
    if not api_discovery_allowed(org):
        return []
    return [tid for tid in await _read_ids(db, org)
            if _ID.fullmatch(tid) and tid not in api_templates.TEMPLATES]


async def _read_ids(db: Any, org: str) -> list[str]:
    """The ids of every row of *org*. A row past the cap still lists."""
    rows = (await db.execute(text(_IDS_SQL), {"org": str(org)})).fetchall()
    return [str(r.template_id) for r in rows]


# ── The writes (the connect route and the disconnect only) ──────────────────


async def has_room(db: Any, org: str, template_id: str) -> bool:
    """True when *org* may save *template_id*: it holds it already, or it
    holds fewer than :data:`MAX_ORG_TEMPLATES`. The save counts under the
    org lock (:func:`org_lock_key`), so two connects cannot both pass."""
    row = (await db.execute(text(_ROOM_SQL), {"org": str(org), "id": template_id})).first()
    return bool(row.mine) or int(row.held) < MAX_ORG_TEMPLATES


async def save(db: Any, org: str, plan: Plan, *, approved_by: str) -> int:
    """Write the template row of *plan*, and give its new version: 1 for a
    new row, the old value plus 1 at each connect. The caller holds the
    connect lock, and writes the connection row in the same transaction.
    ``approved_by`` goes through ``lower()`` in SQL, so the CHECK of the
    column always holds."""
    row = (await db.execute(text(_SAVE_SQL), {
        "org": str(org), "id": plan.template.id, "body": json.dumps(plan.body),
        "ops_hash": plan.ops_hash, "body_hash": plan.body_hash, "source": plan.source,
        "source_url": plan.source_url, "host": plan.host,
        "approved_by": (approved_by or "").strip().lower() or None,
    })).first()
    return int(row.version)


async def delete(db: Any, org: str, template_id: str) -> None:
    """Delete the template row of *template_id*. The disconnect calls it
    under the connect lock, in the transaction that drops the sealed key."""
    await db.execute(text(_DELETE_SQL), {"org": str(org), "id": template_id})


# ── The connect plan (pure) ─────────────────────────────────────────────────


def template_id_of(service_id: object) -> str | None:
    """The template id of a ``service_id`` (§2.14): lower case, each
    character outside ``[a-z0-9_]`` changed to ``_``, cut to 32 characters.
    ``None`` when the result does not start with a letter."""
    if not isinstance(service_id, str) or not text_ok(service_id):
        return None
    candidate = _NOT_ID.sub("_", service_id.lower())[:32]
    return candidate if _ID.fullmatch(candidate) else None


def plain_https_url(value: object, most: int = MAX_SOURCE_URL) -> bool:
    """True for the address of a document: the ONE rule of ``source_url``
    and of the ``document_url`` of the draft route (§2.14, S3c and S4a).

    It starts with exactly ``https://`` (the CHECK of the column is a LIKE
    that sees case). It holds no space, no control character, no backslash,
    no user name, no port, no query and no fragment, and it is at most
    *most* characters. The host is ASCII letters, digits, dots and hyphens
    only, so an ``@`` in the authority (a user name) is refused. An ``@`` in
    the path, such as ``/npm/x@1.2/openapi.yaml``, is allowed. ``urlsplit``
    alone lower-cases the scheme and strips a leading space, so it is only
    the last check. A key in an address hides in a user name, a query or a
    fragment, so the rule refuses all three.
    """
    if (not isinstance(value, str) or not text_ok(value, most)
            or not value.startswith("https://") or not value.isprintable()
            or any(ch.isspace() for ch in value)
            or any(ch in value for ch in "\\?#")):
        return False
    try:
        parts = urlsplit(value)
    except ValueError:
        return False
    return (parts.scheme == "https" and bool(parts.hostname) and not parts.query
            and not parts.fragment and _NETLOC.fullmatch(parts.netloc) is not None)


def _source_url(value: object) -> str | None:
    """The ``source_url`` of a draft, exactly as it is stored, or ``None``.
    A value off :func:`plain_https_url` is 400 ``bad_source_url`` (S3c,
    task 4876). The route stores the value that it checked, unchanged."""
    if value is None:
        return None
    if not plain_https_url(value):
        raise Refused(400, "bad_source_url")
    return value


def _read_json(raw: bytes) -> Mapping[str, Any]:
    if len(raw) > MAX_BODY_BYTES:
        raise Refused(413, "body_too_large")
    try:
        data = json.loads(raw) if raw else None
    except (ValueError, UnicodeDecodeError, RecursionError):
        data = None
    if not isinstance(data, dict) or not set(data) <= CONNECT_KEYS or not set(data) >= _CONNECT_REQUIRED:
        raise Refused(422, "bad_body")
    return data


def _draft(value: object) -> Mapping[str, Any]:
    if not isinstance(value, dict) or not set(value) <= DRAFT_KEYS or not set(value) >= _DRAFT_REQUIRED:
        raise Refused(422, "bad_draft")
    ops = value["operations"]
    if not isinstance(ops, list) or not ops:
        raise Refused(422, "bad_draft")
    if len(ops) > MAX_ORG_OPS:
        raise Refused(400, "too_many_ops")
    for op in ops:
        if not isinstance(op, dict) or not set(op) <= OP_KEYS or not set(op) >= _OP_REQUIRED:
            raise Refused(422, "bad_draft")
        if isinstance(op.get("query_keys"), dict) and len(op["query_keys"]) > MAX_ORG_QUERY_KEYS:
            raise Refused(400, "too_many_query_keys")
    try:
        _check_texts({k: v for k, v in value.items() if k != "source_url"})
    except BodyError as exc:
        raise Refused(400 if exc.rule == "text" else 422,
                      "bad_text" if exc.rule == "text" else "bad_draft") from None
    return value


def _approved(draft: Mapping[str, Any], approved: object, test_op: object) -> list[Mapping[str, Any]]:
    ops = draft["operations"]
    names = [op["name"] for op in ops]
    if len(names) != len(set(names)):
        raise Refused(422, "bad_draft")
    if (not isinstance(approved, list) or not approved or len(approved) > MAX_ORG_OPS
            or not all(isinstance(a, str) for a in approved)
            or len(set(approved)) != len(approved) or not set(approved) <= set(names)):
        raise Refused(400, "bad_approved")
    kept = [op for op in ops if op["name"] in set(approved)]
    test = next((op for op in kept if op["name"] == test_op), None)
    if test is None or test.get("path_keys"):
        raise Refused(400, "bad_test_op")
    return kept


def _key(kind: object, key: object) -> str | None:
    """The key of the connect (§2.14). ``none`` refuses each key. A
    ``key_header`` connect carries a key each time, also a reconnect, and it
    passes ``connect.client_text_ok``: 8 to 512 printable ASCII characters."""
    if kind == "none":
        if key is not None:
            raise Refused(400, "key_not_allowed")
        return None
    if key is None:
        raise Refused(400, "key_required")
    if not connect.client_text_ok(key):
        raise Refused(400, "bad_key")
    return str(key)


def plan_connect(raw: bytes) -> Plan:
    """The pure checks of the connect route, in the order of §2.14.

    1. The body: at most :data:`MAX_BODY_BYTES`, JSON with the keys of
       :data:`CONNECT_KEYS`. The draft has the keys of :data:`DRAFT_KEYS`, at
       most :data:`MAX_ORG_OPS` ops and :data:`MAX_ORG_QUERY_KEYS` query keys
       an op, and each text passes :func:`text_ok`.
    2. The id rule (400 ``bad_id``) and the reserved T1 ids (409
       ``id_reserved``).
    3. The host rule: ``confirmed_host`` equals the host of the draft (400
       ``host_not_confirmed``). The origin rule runs in step 4 (400
       ``bad_host``). The route runs ``check_mcp_url`` after this.
    4. The approved ops only, by presets, through :func:`template_from_body`
       and ``validate_org`` (400 ``bad_template`` with the rule).
    5. The key rule of :func:`_key`.

    No refusal holds an input value.
    """
    data = _read_json(raw)
    draft = _draft(data["draft"])
    template_id = template_id_of(draft["service_id"])
    if template_id is None:
        raise Refused(400, "bad_id")
    if template_id in api_templates.TEMPLATES:
        raise Refused(409, "id_reserved")
    host = draft["host"]
    if not isinstance(host, str) or data["confirmed_host"] != host:
        raise Refused(400, "host_not_confirmed")
    source = draft["source"]
    if source not in SOURCES:
        raise Refused(422, "bad_draft")
    source_url = _source_url(draft.get("source_url"))
    kept = _approved(draft, data["approved"], data["test_op"])
    sign_in = draft["sign_in"]
    if not isinstance(sign_in, dict) or not set(sign_in) <= SIGN_IN_KEYS or "kind" not in sign_in:
        raise Refused(422, "bad_draft")
    if sign_in["kind"] not in ORG_SIGN_INS:
        raise Refused(400, "bad_template", "sign_in")
    body = {
        "label": draft["label"], "summary": draft["summary"], "sign_in": dict(sign_in),
        "operations": [{k: op[k] for k in OP_KEYS if k in op} for op in kept],
    }
    try:
        template = template_from_body(template_id, 1, host, body)
    except TemplateError as exc:
        if exc.rule in _HOST_RULES:
            raise Refused(400, "bad_host") from None
        raise Refused(400, "bad_template", exc.rule) from None
    except BodyError as exc:
        raise Refused(400, "bad_template", exc.rule) from None
    key = _key(sign_in["kind"], data.get("key"))
    return Plan(template=template, body=body, host=host, source=source, source_url=source_url,
                test_op=str(data["test_op"]), key=key, ops_hash=connect.ops_hash(template),
                body_hash=body_hash(template_id, host, body))


__all__ = [
    "BODY_KEYS",
    "CONNECT_KEYS",
    "DRAFT_KEYS",
    "MAX_BODY_BYTES",
    "MAX_ORG_TEMPLATES",
    "MAX_SOURCE_URL",
    "OP_KEYS",
    "ORG_LOCK_PREFIX",
    "ORG_TEMPLATE_LIMITS",
    "SIGN_IN_KEYS",
    "SOURCES",
    "BodyError",
    "Plan",
    "Refused",
    "Stored",
    "body_hash",
    "delete",
    "from_stored",
    "has_room",
    "holds",
    "load",
    "org_ids",
    "org_lock_key",
    "plain_https_url",
    "plan_connect",
    "save",
    "stored_size",
    "template_from_body",
    "template_id_of",
    "text_ok",
]
