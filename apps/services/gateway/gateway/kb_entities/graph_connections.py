"""The customers of a Zoho Books connection become graph nodes (WS-KG KG-20).

Spec: ``project-docs/specs/knowledge_graph.md`` §3.1a (the node kind
``connection_record``), §3.4 (what the graph never holds), §4.1 (the relation
``books_customer``) and the KG-20 row of §9. The outside read is
``api_connections.md`` §4.0, rows API-10a and API-10b, and its "Rules for the
first caller of ``org_read``".

**What a node holds.** A node is ``connection_record:<connection id>:<contact
id>``. The edge row holds the two ids, the relation, the provenance and the
confidence. ``label`` stays NULL. No row holds a name, an address, a phone or
any other field value of the customer (§3.4, D236.2). The keys of a customer
live only in the memory of one pass and in the parameters of one statement.

**The pass.** One job of :data:`CONNECTION_KIND` for each org and UTC night,
seeded from :data:`CONNECTION_HOUR_UTC`. It reads the customers with the
class A op ``list_contacts``, one page at a time, through the ONE background
entry ``api_org_read.org_read``. It writes once, at the end.

1. The gate: :func:`pass_allowed`. ``GRAPH_CONNECTION_ORGS``,
   ``GRAPH_SWEEP_ORGS`` and ``API_CONNECTIONS_ORGS`` must each hold the org.
   Off, the job reads no row and sends no call.
2. One short session reads the connection row and the default calling code.
3. The pages. ⚠️ **No session is open during a fetch.** ``org_read`` takes a
   session and holds its transaction open through the fetch. So the pass
   gives it :class:`_ShortReads`: each statement of ``org_read`` runs in its
   own short ``tenant_session(org)``, which closes before the next step. The
   fetch runs with no session at all.
4. A stop. Any refusal of ``org_read`` stops the pass: the share
   (``org_read_share``), the per-minute window, a 503, a changed template. So
   do an answer of a wrong shape, :data:`MAX_PAGES_PER_NIGHT` and
   :data:`PASS_SECONDS`. A stopped pass is PARTIAL.
5. The write, in one short session: the claim of the job, the rows
   (``graph.write_connection_edges``) and ``done``. Only a FULL pass writes.
   It also deletes the rows of a customer that is gone. A PARTIAL pass writes
   nothing and deletes nothing, so an org above the page cap gets no node
   until a cursor that spans nights lands.

**One pass a night.** :func:`seed` enqueues only when no job of this kind
holds the key of the UTC day, in any state (``queue.seen_key``). So a
restart of the gateway after the hour never runs a second pass.

**The keys.** The address, the domain of the address, the host of the website
and the E.164 phone and mobile (``graph.address_key``, ``graph.domain_key``,
``graph.website_key`` and ``graph.e164_keys``). The default calling code is
the one of KG-21 (``graph.org_default_code``). A key that
``graph.SHARED_KEY_MIN`` customers of one pass hold gives no row, and the
form gives no row for a key that as many candidates hold. Two distinct
candidates of one customer, over all its keys, give AMBIGUOUS rows.

**The tax id (KG-21).** With the org on ``GRAPH_KEYS_ORGS``, the GSTIN of
``gst_no`` gives a ``tax_id`` key (``graph.tax_id_keys``). The write meets it
with the GSTIN of the tax id field that an admin certified in the CRM
(``graph.company_tax_keys``, SEM-22). A company is the only target. With the
org off the list, the pass keeps no tax id, and the rows are those of KG-20.

**Who sees a node.** The pass checks no member, because no member asks.
:func:`open_records` is the ``open`` reader of the ``connections`` source of
``retrieval/sources.py``. It reads the connection row as the member, and keeps
a node only when ``routes/api_connections.granted`` passes for that member.
So CI-R1b shows the node only to a member with the grant, and
``kb_entities/visibility.shown_links`` still needs both ends open (KG-31).

**The job effect.** ``own_rows``. The op is class A, and ``org_read``
refuses every class B or C op. So the read changes nothing at Zoho and reaches
no person. The job writes only graph rows and the queue.

Fences: ``tests/unit/test_kg_connection_nodes.py`` and
``tests/unit/test_kg_connection_nodes_r8.py`` (R8).
"""

from __future__ import annotations

import re
import time
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from acb_auth import UserContext
from acb_common import get_logger, get_settings
from acb_common.api_connections_flag import api_connections_allowed

from gateway.db import tenant_session
from gateway.jobs import queue, worker
from gateway.kb_entities import graph

_log = get_logger("gateway.kb_entities.graph_connections")

#: The job kind of the pass, on the shared queue.
CONNECTION_KIND = "graph.connections"
#: The UTC hour from which the seed hook enqueues the pass of the night. It
#: is one hour after the sweep (``graph.SWEEP_HOUR_UTC``).
CONNECTION_HOUR_UTC = 21
#: The template and the op of the read (API-10a).
TEMPLATE = "zoho_books"
LIST_OP = "list_contacts"
#: The node kind of a customer (§3.1a).
NODE_KIND = "connection_record"
#: The pages that one pass reads at most. At 19 customers a page that is 760
#: customers, and 40 calls of the org read share (125 for Books). The pass
#: needs fewer calls than the per-minute window of 100, so a night pass can
#: never fill the window that the chat of the members uses.
MAX_PAGES_PER_NIGHT = 40
#: The seconds that one pass reads at most. It stays well below the handler
#: limit of the worker (``worker.HANDLER_TIMEOUT``), so the write has time.
PASS_SECONDS = 150.0
#: The ``contact_type`` of a customer. A vendor makes no node.
CUSTOMER = "customer"

#: The shape of a record key: a Zoho id is digits. A key of another shape is
#: skipped, so an id never carries text into the graph.
_RECORD_KEY = re.compile(r"[0-9A-Za-z_-]{1,64}")

#: The one generic title of a node of each template. A node never shows a
#: name in this slice: the name is not stored, and no live read runs.
TITLES: dict[str, str] = {TEMPLATE: "A Zoho Books customer"}
#: The title of a node of a template that :data:`TITLES` does not name.
OTHER_TITLE = "An outside record"


# ── The switches ────────────────────────────────────────────────────────────


def connection_allowed(organization_id: str | None) -> bool:
    """True when ``GRAPH_CONNECTION_ORGS`` holds the org, or holds ``*``.
    Default OFF. The one reader of the setting. It reads the setting on each
    call, so a reload takes effect with no restart."""
    if not organization_id:
        return False
    listed = graph._parse_orgs(str(getattr(get_settings(), "graph_connection_orgs", "") or ""))
    return "*" in listed or str(organization_id).strip().lower() in listed


def pass_allowed(organization_id: str | None) -> bool:
    """True when the three switches of the pass hold the org."""
    return (connection_allowed(organization_id) and graph.sweep_allowed(organization_id)
            and api_connections_allowed(organization_id))


# ── The keys of one customer ────────────────────────────────────────────────


#: The field of a Zoho Books contact that holds its GSTIN (the India edition).
TAX_ID_FIELD = "gst_no"


def record_keys(contact: Any, default: graph.DefaultCode | None, *, tax: bool = False,
                ) -> tuple[str, set[tuple[str, str]]] | None:
    """The record key and the ``(kind, key)`` pairs of one contact of the
    answer, or ``None`` for a vendor, a contact of another shape or a bad id.
    Pure. The pairs live in memory only. With *tax* (KG-21, the org on
    ``GRAPH_KEYS_ORGS``), the GSTIN of :data:`TAX_ID_FIELD` gives ``tax_id``
    keys by ``graph.tax_id_keys``."""
    if not isinstance(contact, dict) or contact.get("contact_type") != CUSTOMER:
        return None
    record = contact.get("contact_id")
    if not isinstance(record, str | int) or isinstance(record, bool):
        return None
    record = str(record)
    if not _RECORD_KEY.fullmatch(record):
        return None
    keys: set[tuple[str, str]] = set()
    address = graph.address_key(contact.get("email")) if isinstance(contact.get("email"), str) else ""
    if address:
        keys.add(("address", address))
        if domain := graph.domain_key(address):
            keys.add(("domain", domain))
    if isinstance(contact.get("website"), str) and (host := graph.website_key(contact["website"])):
        keys.add(("domain", host))
    for name in ("phone", "mobile"):
        value = contact.get(name)
        if isinstance(value, str):
            keys.update(("phone", k) for k in graph.e164_keys(value, default))
    if tax:
        keys.update(("tax_id", k) for k in graph.tax_id_keys(contact.get(TAX_ID_FIELD)))
    return record, keys


def shared_dropped(keys: dict[str, set[tuple[str, str]]]) -> list[tuple[str, str, str]]:
    """The ``(record, kind, key)`` triples of one pass, less each key that
    ``graph.SHARED_KEY_MIN`` records or more hold. Pure."""
    holders: dict[tuple[str, str], int] = {}
    for pairs in keys.values():
        for pair in pairs:
            holders[pair] = holders.get(pair, 0) + 1
    return sorted((record, kind, key) for record, pairs in keys.items()
                  for kind, key in pairs if holders[(kind, key)] < graph.SHARED_KEY_MIN)


# ── The pass ────────────────────────────────────────────────────────────────


class _ShortReads:
    """The session that the pass gives to ``org_read``.

    Each ``execute`` runs in its own short ``tenant_session(org)``, which
    commits and closes before it returns. So no transaction stays open while
    ``org_read`` waits on Zoho (API-10b review). The answer of
    ``AsyncSession.execute`` is buffered, so ``.first()`` and ``.scalar()``
    work after the close. It holds no write: ``org_read`` only reads.
    """

    def __init__(self, org: str) -> None:
        self._org = org

    async def execute(self, statement: Any, params: Any = None) -> Any:
        async with tenant_session(self._org) as db:
            if params is None:
                return await db.execute(statement)
            return await db.execute(statement, params)


@dataclass
class PassResult:
    """What one pass read and wrote. Counts and codes only: no id, no key."""

    pages: int = 0
    records: int = 0
    full: bool = False
    stopped: str | None = None
    written: dict[str, int] = field(default_factory=dict)
    deleted: dict[str, int] = field(default_factory=dict)


async def _org_read(org: str, page: int) -> dict[str, Any]:
    """One page of the customers, through the one background entry. A seam
    that a test replaces."""
    from gateway.connections import api_org_read

    return await api_org_read.org_read(_ShortReads(org), org, TEMPLATE, LIST_OP,
                                       {"page": page, "per_page": page_size()})


def page_size() -> int:
    """The page size of ``list_contacts``, from the template."""
    from gateway.connections import api as api_templates

    template = api_templates.template(TEMPLATE)
    op = template.op(LIST_OP) if template is not None else None
    if op is None or op.paging is None:
        raise LookupError(f"{TEMPLATE} has no paged {LIST_OP}")
    return int(op.paging.size)


async def _connection_id(db: Any, org: str) -> str | None:
    """The id of the served org row of the Books connection, or ``None``."""
    from gateway.routes import api_connections

    row = await api_connections.read_row(db, org, TEMPLATE)
    return row.id if api_connections.served(row) else None


async def read_customers(org: str, default: graph.DefaultCode | None,
                         *, clock: Any = time.monotonic, tax: bool = False,
                         ) -> tuple[dict[str, set[tuple[str, str]]], PassResult]:
    """Read the customers of *org*, page by page, with no session open.

    Answers the keys of each record and a :class:`PassResult` with ``full``
    True only when the last page said that no page follows. Any refusal,
    any error and any wrong shape stop the read, with its code in
    ``stopped``. It writes nothing.
    """
    from gateway.connections import api_egress

    keys: dict[str, set[tuple[str, str]]] = {}
    result = PassResult()
    started = clock()
    for page in range(1, MAX_PAGES_PER_NIGHT + 1):
        if clock() - started > PASS_SECONDS:
            result.stopped = "time"
            return keys, result
        try:
            answer = await _org_read(org, page)
        except api_egress.Refused as exc:
            # The share first of all: a loop past it would block the chat.
            result.stopped = exc.code
            return keys, result
        except Exception as exc:
            result.stopped = type(exc).__name__
            return keys, result
        result.pages = page
        data = answer.get("data") if isinstance(answer, dict) else None
        contacts = data.get("contacts") if isinstance(data, dict) else None
        context = data.get("page_context") if isinstance(data, dict) else None
        more = context.get("has_more_page") if isinstance(context, dict) else None
        if not isinstance(contacts, list) or not isinstance(more, bool):
            result.stopped = "bad_answer"
            return keys, result
        for contact in contacts:
            found = record_keys(contact, default, tax=tax)
            if found is not None:
                record, pairs = found
                keys.setdefault(record, set()).update(pairs)
        if not more:
            result.full = True
            return keys, result
    result.stopped = "page_cap"
    return keys, result


async def run_pass(org: str, claim: queue.Claim | None = None,
                   *, now: datetime | None = None) -> PassResult:
    """One pass of *org*. With *claim*, it settles the job: ``done`` with the
    rows, in one transaction. A pass that the switches close reads nothing,
    sends nothing and writes nothing."""
    when = now or datetime.now(UTC)
    if not pass_allowed(org):
        await _settle(org, claim, when)
        return PassResult(stopped="flag_off")
    async with tenant_session(org) as db:
        connection = await _connection_id(db, org)
        default = await graph.org_default_code(db, org)
    if connection is None:
        await _settle(org, claim, when)
        return PassResult(stopped="no_connection")
    keys, result = await read_customers(org, default, tax=graph.keys_allowed(org))
    result.records = len(keys)
    # A partial pass writes NOTHING and deletes nothing (review of KG-20, P2).
    # The shared rule and the count of each customer need every customer, so a
    # row written from a part could stay at 1.0 for good.
    triples = ([(f"{connection}:{record}", kind, key)
                for record, kind, key in shared_dropped(keys)] if result.full else [])
    async with tenant_session(org) as db:
        if claim is not None and not await queue.hold(db, claim):
            _log.info("graph.connections.lease_lost")
            return result
        # The row again: a connection that went away or changed writes nothing.
        if result.full and await _connection_id(db, org) == connection:
            written = await graph.write_connection_edges(db, org, triples)
            result.written, result.deleted = written.written, written.deleted
        elif result.full:
            result.full, result.stopped = False, "connection_changed"
        if claim is not None:
            await queue.complete(db, claim, now=when)
    _log.info("graph.connections.done", pages=result.pages, records=result.records,
              full=result.full, stopped=result.stopped or "",
              written=sum(result.written.values()), deleted=sum(result.deleted.values()))
    return result


async def _settle(org: str, claim: queue.Claim | None, now: datetime) -> None:
    """Settle a pass that writes nothing as ``done``."""
    if claim is None:
        return
    async with tenant_session(org) as db:
        if await queue.hold(db, claim):
            await queue.complete(db, claim, now=now)


# ── The job ─────────────────────────────────────────────────────────────────

#: The day that :func:`seed` last enqueued for each org.
_SEEDED_DAY: dict[str, str] = {}


async def connection_job(org: str, payload: dict[str, Any], claim: queue.Claim) -> None:
    """The ``detached`` handler of :data:`CONNECTION_KIND`. The worker opens
    no session, so the pass holds none during a fetch."""
    await run_pass(str(org), claim)


async def seed(org: str, now: datetime) -> None:
    """The ``worker.seed_hooks`` hook: one job for each org and UTC night."""
    if not pass_allowed(org):
        return
    at = now.astimezone(UTC)
    if at.hour < CONNECTION_HOUR_UTC:
        return
    day = at.date().isoformat()
    if _SEEDED_DAY.get(org) == day:
        return
    key = f"graph_connections:{day}"
    async with tenant_session(org) as db:
        # A restart empties _SEEDED_DAY, and the dedupe key holds only a live
        # job. A job of this day in ANY state stops a second pass, so a
        # restart never spends the share twice (review of KG-20, P2).
        if not await queue.seen_key(db, CONNECTION_KIND, key):
            await queue.enqueue(db, CONNECTION_KIND, {}, dedupe_key=key, now=now,
                                max_attempts=1)
    _SEEDED_DAY[org] = day


def register_jobs(*, replace: bool = False) -> None:
    """Register the kind and the seed hook. Safe to call twice. One try only
    (not idempotent): a second try would spend the share again."""
    worker.register(CONNECTION_KIND, connection_job, mode="detached", idempotent=False,
                    replace=replace, effect="own_rows")
    if seed not in worker.seed_hooks:
        worker.seed_hooks.append(seed)


register_jobs()


# ── The open reader (§6, CI-R1b) ────────────────────────────────────────────


def split_node(node_id: str) -> tuple[str, str] | None:
    """``(connection id, record key)`` of a node id, or ``None``. Pure."""
    connection, sep, record = str(node_id or "").partition(":")
    if not sep or not _RECORD_KEY.fullmatch(record):
        return None
    try:
        return str(uuid.UUID(connection)), record
    except ValueError:
        return None


async def open_records(user: UserContext, ids: list[str]) -> list[tuple[str, str]]:
    """The node ids of *ids* that *user* may see, each with its template id.

    Each connection row is read as the member, in the member's tenant. A node
    stays only when the row is a served org row of an API template, and
    ``routes/api_connections.granted`` passes for the member. It reads no
    record of the outside API, so it spends nothing and sends nothing.
    """
    from gateway.connections import api as api_templates
    from gateway.connections import store
    from gateway.routes import api_connections

    org = str(user.organization_id or "")
    if not org or not connection_allowed(org) or not api_connections_allowed(org):
        return []
    by_connection: dict[str, list[str]] = {}
    for node_id in ids:
        parts = split_node(node_id)
        if parts is not None:
            by_connection.setdefault(parts[0], []).append(f"{parts[0]}:{parts[1]}")
    if not by_connection:
        return []
    allowed: dict[str, str] = {}
    async with tenant_session(org) as db:
        for connection in by_connection:
            row = await store.get_by_id(db, org, connection)
            if row is None or row.scope_kind != store.SCOPE_ORG:
                continue
            if row.owning_app != api_connections.OWNING_APP or not row.provider.startswith("api:"):
                continue
            name = row.provider[len("api:"):]
            if api_templates.template(name) is None or not api_connections.served(row):
                continue
            if api_connections.granted(user.has_permission, name, row):
                allowed[connection] = name
    return [(node_id, allowed[connection]) for connection, mine in by_connection.items()
            if connection in allowed for node_id in dict.fromkeys(mine)]


def title_of(template_id: str) -> str:
    """The generic title of a node of *template_id*."""
    return TITLES.get(template_id, OTHER_TITLE)


__all__ = [
    "CONNECTION_HOUR_UTC",
    "CONNECTION_KIND",
    "MAX_PAGES_PER_NIGHT",
    "NODE_KIND",
    "PASS_SECONDS",
    "TAX_ID_FIELD",
    "PassResult",
    "connection_allowed",
    "open_records",
    "pass_allowed",
    "read_customers",
    "record_keys",
    "run_pass",
    "seed",
    "shared_dropped",
    "split_node",
    "title_of",
]
