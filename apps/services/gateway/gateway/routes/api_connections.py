"""API connections: the four call routes of the chat (API-3, D228).

Spec: ``project-docs/specs/api_connections.md`` §2.3, §2.3a, §2.7 and §2.8.
The pure steps are in ``gateway/connections/api/call.py``.

    GET   /connections/api/{name}/ops?q=      find ops by words
    GET   /connections/api/{name}/ops/{op}    describe one op
    POST  /connections/api/{name}/read        {op, args, total}: class A only
    POST  /connections/api/{name}/write       {op, args}: refuses every call

⚠️ **Dark by org.** The router's one dependency is the flag dependency of
API-2 (``require_api_connections``). While ``API_CONNECTIONS_ORGS`` does not
hold the org of the session, each route answers 404 as if it did not exist.

**The caller (§2.3a, decision e).** The org and the member come from the
session (``get_current_user``, which runs ``resolve_identity``). No org is
read from the body, the query or a header. The body model forbids each key
that it does not name.

**The steps of read and write**, in the order of §2.3:

1. and 2. :func:`_resolve`: the grant and the row, in ONE code path. A
   refused name, a missing grant and an unknown name give the same 404, and
   each one reads the row (§2.3a, decision a). Then the approved ops:
   ``connect.ops_approved`` (§2.2, D-API-10).
3. The class of the op comes from the template. ``read`` refuses B and C.
   ``write`` refuses A, and then refuses every other call with
   :data:`WRITES_OFF`. No setting opens it (D-API-4).
4. :func:`_spend`: one call of the limiter of the Studio live read, in its
   own namespace :data:`API_NAMESPACE`, then one call of the daily budget
   (:data:`BUDGET_NAMESPACE`). Over a limit is 429 with ``Retry-After``.
   Redis down fails closed with 503.
5. ``template.build`` checks each argument against the row. The builder
   percent-encodes each path value, and ``connect.call_url`` sets the
   context keys after the arguments.
6. ``shared_token.fresh_credential`` with the refresh of the template's
   client. For Zoho, the CRM's client: ``routes/crm/connection.py
   zoho_oauth_config`` is its one reader, as in API-2 (§2.3a, decision i).
7. ``call.check_host``, then ``outbound_guard.request_https`` with
   ``connect.auth_headers`` (``Accept-Encoding: identity``).
8. A cut answer (``Answer.cut``) is refused. Hidden characters and the
   secret fields go. The row's cap holds.
9. Each credential form goes from the answer and from each error text.
10. One ``api.call`` log line: the connection id, the template, the op, the
    status, the time and the size. Never an argument value, a header or a
    token.

⚠️ **One egress seam (API-10b).** Steps 5 to 9 and the counter of the daily
budget run in ``gateway/connections/api_egress.py``. This route only turns its
:class:`~gateway.connections.api_egress.Refused` into the same
``HTTPException`` as before (:func:`_http`). The background org read
(``connections/api_org_read.py``) calls the same functions, so no second copy
of the guard, the host check, the secret forms or the scrub exists.

**The gateway total.** ``read`` with ``total`` reads the pages of a list op
with a total mark, through :func:`_walk` (§2.3a, decision d). A bound stops
the walk, and the answer says ``incomplete`` with no ``total``. API-10c-P:
each currency has its own sum in ``currencies``, and a list of more than one
currency is no longer refused.

**The summary walk (API-10c-P).** ``read`` with ``summary: {field, by}`` walks
the pages of a list op with a summary, through the same :func:`_walk` as the
total. A walk is ONE call of the member's limiter. Each later page is one
call of the daily budget of the connection only. Three bounds stop a walk:
the rows (``WALK_MAX_ROWS``), the raw bytes (``WALK_MAX_BYTES``) and the
seconds. A spent daily budget and a 429 of the API stop it too. It answers
the sum of the field for each currency and group, the age buckets and a short
top list, with ``partial`` when a bound stopped it. The model never gets the
rows. Only the chat tool asks for the rows of the walk (``rows_out``), and it
writes them to an Excel file through :func:`workbook`, the one XLSX writer of
DOC-6.

**The chat tools (API-4, §2.4).** :func:`find_for`, :func:`describe_for` and
:func:`read_for` hold the body of each route. The route calls them with the
session user, and the chat tools of ``orchestrator/api_tools.py`` call them in
process with a :class:`ChatCaller`: the org and the verified member of the run
binding, and the folded permission check of the run. So one code path serves
both, with the same grant, the same 404, the same limits and the same
``api.call`` line. :func:`chat_connections` lists the connections that a chat
caller may use, with the same row read, status rule and grant.

Fences: ``tests/unit/test_api_call_egress.py``,
``tests/unit/test_api_call_limits.py``,
``tests/unit/test_api_connections_r8.py`` (R8),
``tests/unit/test_api_chat_tools.py`` and
``tests/unit/test_api_no_env_credentials.py``.
"""

from __future__ import annotations

import re
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Annotated, Any, TypeAlias

from acb_auth import UserContext, get_current_user
from acb_auth.permissions import integration_use_permission
from acb_common import get_logger, tenant_redis
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from gateway.connections import api as api_templates
from gateway.connections import api_egress, api_org_templates, mcp_tools, store
from gateway.connections.api import call, connect
from gateway.connections.api.template import (
    MAX_WALK_SECONDS,
    TEMPLATE_ID_PATTERN,
    WALK_MAX_BYTES,
    WALK_MAX_ROWS,
    WALK_SECONDS,
    GroupBy,
    Operation,
    Summary,
    Template,
)
from gateway.db import tenant_session
from gateway.routes.integrations_api_connect import (
    MANAGE_PERMISSION,
    OWNING_APP,
    require_api_connections,
)
from pydantic import BaseModel, ConfigDict, Field, ValidationError

_log = get_logger("gateway.api_connections")

#: The namespace of the limiter counters of an API call. The Studio live read
#: keeps ``mcp_tools.LIVE_NAMESPACE``, so the two never share a counter.
API_NAMESPACE = api_egress.API_NAMESPACE
#: The namespace of the daily budget of each connection (one value, in the
#: shared egress seam).
BUDGET_NAMESPACE = api_egress.BUDGET_NAMESPACE

#: The refusal of every call of the write route (D-API-4). It is a constant:
#: no setting, flag or column opens writes in API-3.
WRITES_OFF = "writes_off"

#: The one answer of a name that the caller may not see.
NOT_FOUND = "Not Found"

#: The most ops that one find answers. A find with no words lists each op, so
#: the chat can see each op of a template. So this is above the op count of
#: each T1 template, and above ``template.MAX_ORG_OPS`` (50) of an org
#: template. The Zoho Books template has 57 ops after the ledger and settings
#: reads of API-10c-4 (task 5392), so 60 left room for 3. API-10c-4 raised it
#: to 80. ``template.MAX_ORG_OPS`` stays at most this value. A find with no
#: words of the 57 ops is near 8.5 KiB, near 2,200 tokens, and the fence
#: holds it under 16 KiB.
#: Fence: ``test_api_zoho_books_projection.py``
#: (``test_a_find_with_no_words_lists_each_op_of_each_template``).
MAX_FIND = 80
#: The most argument keys of one call.
MAX_ARGS = api_egress.MAX_ARGS

_TEMPLATE_ID = re.compile(TEMPLATE_ID_PATTERN)
_WORD = re.compile(r"[a-z0-9]+")

#: The values of ``provider_meta.grant`` that the gateway knows. Each one, and
#: each unknown value, asks for ``integrations:manage`` today (D-API-3).
_GRANTS: tuple[str, ...] = (connect.GRANT_ADMIN,)

router = APIRouter(
    prefix="/connections/api", tags=["integrations"],
    # The flag runs first, so a dark route is a 404 for every caller. There
    # is no feature gate: the member role holds no ``feature:integrations``,
    # and a member reads through the chat (§2.3a).
    dependencies=[Depends(require_api_connections)],
)


class SummaryIn(BaseModel):
    """The summary walk of a read (API-10c-P): the number field to add, and
    the word of the grouping. Each one must be a name of the op's summary."""

    model_config = ConfigDict(extra="forbid")

    field: str = Field(min_length=1, max_length=32)
    by: str = Field(min_length=1, max_length=24)


class CallIn(BaseModel):
    """The body of ``read`` and ``write``. No org, no host, no path."""

    model_config = ConfigDict(extra="forbid")

    op: str = Field(min_length=1, max_length=64)
    args: dict[str, Any] = Field(default_factory=dict)
    #: The gateway total of a list op with a total mark (``read`` only).
    total: bool = False
    #: The summary walk of a list op with a summary (``read`` only).
    summary: SummaryIn | None = None


# ── Seams that a test replaces ──────────────────────────────────────────────


def _redis() -> tenant_redis.TenantRedis:
    """The tenant-prefixed client of the daily budget."""
    return tenant_redis.get_tenant_redis()


def _utcnow() -> datetime:
    return datetime.now(UTC)


# ── Refusals ────────────────────────────────────────────────────────────────


def _not_found() -> HTTPException:
    return HTTPException(status_code=404, detail=NOT_FOUND)


def _refused(http_status: int, code: str, /, **extra: Any) -> HTTPException:
    return HTTPException(status_code=http_status, detail={"code": code, **extra})


def _limited(retry_after: int, code: str) -> HTTPException:
    return HTTPException(status_code=429, detail={"code": code, "retry_after": retry_after},
                         headers={"Retry-After": str(retry_after)})


# ── Steps 1 and 2: the caller, the grant and the row ────────────────────────


@dataclass(frozen=True)
class ChatCaller:
    """The caller of a chat tool (API-4, §2.4): the org and the verified
    member of the run binding, and the folded permission check of the run.

    It has the three fields of a ``UserContext`` that :func:`_resolve` and
    :func:`_granted` read, so the route and the chat take one code path. The
    chat tools build it from the run binding only, never from an argument.
    """

    organization_id: str
    email: str
    has_permission: Callable[[str], bool] = field(repr=False)


#: The caller of a route or of a chat tool.
Caller: TypeAlias = "UserContext | ChatCaller"


@dataclass(frozen=True)
class _Found:
    org: str
    member: str
    template: Template
    row: store.Connection


#: The statuses of a row that :func:`_resolve` serves. Each other status is
#: the one 404.
SERVED_STATUSES: tuple[str, ...] = (store.STATUS_CONNECTED, store.STATUS_NEEDS_RECONNECT)


async def read_row(db: Any, org: str, name: str) -> store.Connection | None:
    """The org-scope row of the connection *name* in *org*, or ``None``.

    The one read of :func:`_resolve`. The self view of ACC-3
    (``routes/admin/my_integrations.py``) calls it too.
    """
    return await store.get(db, org, f"api:{name}", OWNING_APP)


def served(row: store.Connection | None) -> bool:
    """True when *row* exists and its status is one that the routes serve."""
    return row is not None and row.status in SERVED_STATUSES


def ops_approved(row: store.Connection, template: Template | None) -> bool:
    """True when *row* approved the ops that *template* has now (§2.2, D-API-10).

    False for a template that does not load (fail closed). :func:`_resolve`
    and :func:`chat_connections` read it, and so do the two views that list a
    connection: the console list and the self view of ACC-3 (API-10a-ui).
    """
    return template is not None and connect.ops_approved(template, row.provider_meta or {})


def needs_manage(row: store.Connection) -> bool:
    """True when the grant mark of *row* asks for ``integrations:manage``.

    ``grant = admin`` asks for it, and so does each value that is not in
    :data:`_GRANTS` (D-API-3).
    """
    grant = row.provider_meta.get(connect.META_GRANT)
    return grant == connect.GRANT_ADMIN or grant not in _GRANTS


def granted(has: Callable[[str], bool], name: str, row: store.Connection) -> bool:
    """THE grant of §2.3a, decision a, over one permission check *has*.

    *has* is ``user.has_permission`` here. The self view of ACC-3 calls it with
    the same check, and with the fresh narrowed access. No other code repeats
    the grant.
    """
    if not has(integration_use_permission(f"api-{name}")):
        return False
    return not needs_manage(row) or has(MANAGE_PERMISSION)


def _granted(user: Caller, name: str, row: store.Connection) -> bool:
    """The grant of §2.3a, decision a, for the caller."""
    return granted(user.has_permission, name, row)


async def _resolve(user: Caller, name: str) -> _Found:
    """The connection *name* of the caller's org, or the one 404.

    ⚠️ ONE code path for every refusal. A name of the right shape always
    reads the row in the caller's tenant session, also when the template is
    unknown or the grant is missing. So the time and the text do not tell a
    member which connections exist.

    API-8a (§2.14): the template comes from ``api_org_templates.load`` in
    the same tenant session. A T1 id answers the T1 object, and an org id
    loads only while ``API_DISCOVERY_ORGS`` holds the org.
    """
    org = str(user.organization_id or "")
    member = (user.email or "").strip().lower()
    shaped = bool(org and member and isinstance(name, str) and _TEMPLATE_ID.fullmatch(name))
    row: store.Connection | None = None
    template: Template | None = None
    if shaped:
        async with tenant_session(org) as db:
            row = await read_row(db, org, name)
            template = await api_org_templates.load(db, org, name)
    if template is None or row is None or not served(row) or not _granted(user, name, row):
        raise _not_found()
    if not ops_approved(row, template):
        # §2.2 and D-API-10: a changed template asks the admin again. No op
        # is approved. A scoped template asks only for a change of a write.
        raise _refused(409, "operations_changed")
    return _Found(org=org, member=member, template=template, row=row)


def _visible_op(template: Template, name: str) -> Operation | None:
    """An op that the model may see: class A only, while writes are off."""
    op = template.op(name)
    return op if op is not None and op.cls == "A" else None


# ── Step 4: the limiter and the daily budget ────────────────────────────────


def _http(refused: api_egress.Refused) -> HTTPException:
    """The ``HTTPException`` of one refusal of the shared egress seam. It is
    the same answer that the route gave before API-10b."""
    if refused.code == api_egress.NOT_FOUND:
        return _not_found()
    if refused.retry_after is not None:
        return _limited(refused.retry_after, refused.code)
    return _refused(refused.status, refused.code, **refused.extra)


async def _spend_limiter(found: _Found) -> None:
    try:
        await mcp_tools._spend(found.org, found.member, namespace=API_NAMESPACE,
                               member_cap=api_egress.API_MEMBER_CALLS_PER_MINUTE,
                               org_cap=api_egress.API_ORG_CALLS_PER_MINUTE)
    except mcp_tools.LiveLimited as exc:
        raise _limited(exc.retry_after, "rate_limit") from None
    except mcp_tools.ListFailed:
        raise _refused(503, "limiter_unavailable") from None


async def _spend_day(found: _Found) -> None:
    """One call of the connection's daily budget (``api_egress.spend_day``).

    API-10c-P (review P2, fix round 2): the connection counter counts first,
    with the cap of the members (``api_egress.members_budget``, code
    ``daily_budget``), which keeps the reserve of the nightly org read. Then
    the member's own share (``api_egress.member_budget``, code
    ``member_budget``). A refused step gives its own count back
    (``spend_day``), and a refused member share also gives back the
    connection call (``refund_day``). So a refused call costs no budget, and
    one member, or one long walk, never spends the whole day."""
    now = _utcnow()
    connection = str(found.row.id)
    try:
        await api_egress.spend_day(
            found.org, _redis, now, namespace=BUDGET_NAMESPACE,
            counter=connection, cap=api_egress.members_budget(found.template),
            code="daily_budget")
        try:
            await api_egress.spend_day(
                found.org, _redis, now, namespace=api_egress.MEMBER_BUDGET_NAMESPACE,
                counter=f"{connection}:{mcp_tools._member_part(found.member)}",
                cap=api_egress.member_budget(found.template), code="member_budget")
        except api_egress.Refused:
            await api_egress.refund_day(found.org, _redis, now,
                                        namespace=BUDGET_NAMESPACE, counter=connection)
            raise
    except api_egress.Refused as exc:
        raise _http(exc) from None


async def _spend(found: _Found) -> None:
    await _spend_limiter(found)
    await _spend_day(found)


# ── Steps 5 to 9: the shared egress seam (API-10b) ──────────────────────────


def _check_args(found: _Found, op: Operation, args: dict[str, Any]) -> None:
    """Step 5, through ``api_egress.check_args``."""
    try:
        api_egress.check_args(found.template, op, args)
    except api_egress.Refused as exc:
        raise _http(exc) from None


async def _ready(found: _Found, op: Operation) -> api_egress.Ready:
    """Steps 6 and 7, through ``api_egress.ready``."""
    try:
        return await api_egress.ready(found.org, found.template, found.row, op)
    except api_egress.Refused as exc:
        raise _http(exc) from None


def _too_large(op: Operation) -> HTTPException:
    return _http(api_egress.too_large(op))


#: The facts of the one ``api.call`` line. No value of the caller.
_Record = api_egress.Record


async def _fetch(ready: api_egress.Ready, args: dict[str, Any], record: _Record, *,
                 exact: bool = False) -> Any:
    """Steps 7 to 9 for one request, through ``api_egress.fetch``."""
    try:
        return await api_egress.fetch(ready, args, record, exact=exact)
    except api_egress.Refused as exc:
        raise _http(exc) from None


#: The stop codes of a walk (API-10c-P). Each one says ``partial``.
TIME_LIMIT = "time_limit"
ROW_LIMIT = "row_limit"
BYTE_LIMIT = "byte_limit"
#: The walk spent its share of the daily budget (``api_egress.walk_budget``).
WALK_BUDGET = "walk_budget"
#: Zoho answered 429 to a later page of a walk.
PROVIDER_LIMIT = "provider_rate_limit"
#: A page held no row, and its ``page_context`` said that more pages come
#: (API-10c-2). The walk stops, so it never loops on an empty page.
EMPTY_PAGE = "empty_page"


def _has_more(data: Any) -> bool | None:
    """``page_context.has_more_page`` of a page when it is a bool, else
    ``None`` (API-10c-2). Zoho names it on each list answer, and a
    projection keeps ``page_context``."""
    context = data.get("page_context") if isinstance(data, dict) else None
    more = context.get("has_more_page") if isinstance(context, dict) else None
    return more if isinstance(more, bool) else None


#: The answer of :func:`_after_page` when the list ends.
_LIST_ENDS = ""


def _after_page(data: Any, count: int, size: int) -> str | None:
    """What a walk does after a page of *count* rows: ``None`` reads the next
    page, :data:`_LIST_ENDS` ends the list, and :data:`EMPTY_PAGE` stops the
    walk (API-10c-2, the rule of :func:`_walk`)."""
    more = _has_more(data)
    if more is False or (more is None and count < size):
        return _LIST_ENDS
    if more is True and count == 0:
        return EMPTY_PAGE
    return None

#: The most seconds of one page of a walk: the deadline of the guard
#: (``outbound_guard.TOTAL_TIMEOUT_S``). A walk starts no page that could end
#: past its time. ``test_api_projection.py`` checks that the two agree.
PAGE_SECONDS_MOST = 10.0

#: The refusal of a page or an answer of a walk over the cap. The walk sets
#: the page size itself, so it names no page argument: the caller narrows
#: the filter.
WALK_TOO_LARGE = "walk_too_large"

#: The most rows of a walk that go to the file of the chat tool. It equals
#: ``xlsx_export.MAX_EXPORT_ROWS``, the row cap of the DOC-6 writer, so the
#: walk never keeps more rows than the writer takes. The sums count each row
#: of the walk. The file then says that it holds the first rows only.
FILE_MAX_ROWS = 10_000


def _monotonic() -> float:
    """The clock of the time bound of a walk. A test replaces it."""
    return time.monotonic()


async def _walk(found: _Found, ready: api_egress.Ready, args: dict[str, Any],
                record: _Record, *, max_rows: int, seconds: float,
                on_page: Callable[[Any], int]) -> str | None:
    """THE page walk of the gateway total and of the summary (API-10c-P).

    It reads the pages of the paged op of *ready* from page 1, each one
    through the one egress seam (``_fetch``). *on_page* takes the page and
    gives the count of its rows. Returns ``None`` when the list ends. Else it
    returns the code of the bound that stopped it.

    **The end of the list (API-10c-2).** A page whose ``page_context`` holds
    ``has_more_page`` as a bool decides the end. ``False`` ends the list.
    ``True`` reads page n + 1, also after a short page, because an API may
    give fewer rows than the asked size. The API pages by page number, so
    page n + 1 follows the rows of page n at the size of the API. ``True``
    on a page with no row stops the walk with :data:`EMPTY_PAGE`. A page
    with no such field ends the list when it holds fewer rows than the size.

    **The meter.** The walk is ONE call of the member's limiter: page 1
    spent it, with one call of the daily budget, before the walk. Each later
    page spends one call of the daily budget only (``_spend_day``: the
    member's share, then the connection, less the reserve of the org read).
    One walk spends at most ``api_egress.walk_budget`` calls
    (:data:`WALK_BUDGET`). A spent share stops the walk with its code.

    **The bounds.** Before each later page: the rows (the next full page
    must fit *max_rows*, :data:`ROW_LIMIT`), the raw bytes (the next page at
    its raw cap must fit ``WALK_MAX_BYTES``, :data:`BYTE_LIMIT`) and the
    time (the next page must end by *seconds*, :data:`TIME_LIMIT`). A 429 of
    Zoho on a later page stops it too (:data:`PROVIDER_LIMIT`). No bound
    counts pages. A page over the cap is :data:`WALK_TOO_LARGE`.

    **The memory.** The walk holds one raw page at a time. *on_page* keeps
    sums, and the summary keeps at most :data:`FILE_MAX_ROWS` projected rows
    for the file.
    """
    op = ready.op
    if op.paging is None:
        raise _refused(422, "no_total")
    size = op.paging.size
    started = _monotonic()
    share = api_egress.walk_budget(found.template)
    rows = 0
    page = 0
    while True:
        page += 1
        if page > 1:
            if rows + size > max_rows:
                return ROW_LIMIT
            if record.size + api_egress.raw_read_cap(op) > WALK_MAX_BYTES:
                return BYTE_LIMIT
            if _monotonic() - started + PAGE_SECONDS_MOST > seconds:
                return TIME_LIMIT
            if page > share:  # page 1 was the first call of the share
                return WALK_BUDGET
            try:
                await _spend_day(found)
            except HTTPException as exc:
                if exc.status_code != 429:
                    raise
                detail: dict[str, Any] = exc.detail if isinstance(exc.detail, dict) else {}
                return str(detail.get("code") or "daily_budget")
        page_args = {**args, op.paging.page_key: str(page), op.paging.size_key: str(size)}
        try:
            data = await _fetch(ready, page_args, record, exact=True)
        except HTTPException as exc:
            detail = exc.detail if isinstance(exc.detail, dict) else {}
            if (page > 1 and detail.get("code") == "upstream_error"
                    and detail.get("status") == 429):
                return PROVIDER_LIMIT
            if detail.get("code") == "answer_too_large":
                raise _refused(422, WALK_TOO_LARGE) from None
            raise
        try:
            count = on_page(data)
        except call.AnswerRefused as exc:
            raise _refused(422 if exc.code == "not_exact" else 502, exc.code) from None
        rows += count
        after = _after_page(data, count, size)
        if after is not None:
            return after or None


async def _total(found: _Found, ready: api_egress.Ready, args: dict[str, Any],
                 record: _Record, seconds: float) -> dict[str, Any]:
    """The gateway total (§2.3a, decision d). Page 1 has spent already.
    API-10c-P: it walks with the bounds of :func:`_walk`, and gives one sum
    for each currency."""
    op = ready.op
    if op.total is None or op.paging is None:
        raise _refused(422, "no_total")
    adder = call.Adder(op.total)
    stopped = await _walk(found, ready, args, record,
                          max_rows=min(op.total.max_rows, WALK_MAX_ROWS),
                          seconds=seconds, on_page=adder.add_page)
    try:
        out = adder.answer(incomplete=stopped is not None, stopped_by=stopped)
    except call.AnswerRefused as exc:
        raise _refused(422, exc.code) from None
    if call.size_of(out) > op.answer_cap:
        raise _refused(422, WALK_TOO_LARGE)
    return out


def _summary_of(op: Operation, want: SummaryIn) -> tuple[Summary, GroupBy]:
    """The summary of *op* and the grouping that *want* names, or 422.

    The refusal names the fields and the words of the op's summary: names of
    the reviewed template, never a value of the caller."""
    summ = op.summary
    if summ is None or op.projection is None or op.paging is None:
        raise _refused(422, "no_summary")
    group = next((g for g in summ.by if g.word == want.by), None)
    if want.field not in summ.fields or group is None:
        raise _refused(422, "bad_summary", fields=list(summ.fields),
                       by=[g.word for g in summ.by])
    return summ, group


async def _summary(found: _Found, ready: api_egress.Ready, args: dict[str, Any],
                   record: _Record, want: SummaryIn,
                   rows_out: list[dict[str, Any]] | None, seconds: float) -> dict[str, Any]:
    """The summary walk (API-10c-P). Page 1 has spent already.

    The walk reads the pages through :func:`_walk`, with its bounds. Each
    currency has its own sum. The answer holds the sums, the age buckets and
    a short top list, never the rows. *rows_out*, when a list, gets at most
    :data:`FILE_MAX_ROWS` projected rows of the walk, with the days past due
    and the bucket of each. ``file_rows`` and ``file_complete`` say how many
    it holds. Only the chat tool passes it, for the file (DOC-6). The route
    never does, so no row leaves in an HTTP answer."""
    op = ready.op
    summ, group = _summary_of(op, want)
    assert op.projection is not None  # _summary_of checked it
    items = op.projection.items
    as_of = _utcnow().date()
    adder = call.Summarizer(summary=summ, items=items, amount=want.field, group=group,
                            as_of=as_of)

    def _on_page(data: Any) -> int:
        count = adder.add_page(data)
        if rows_out is not None:
            for row in data[items][:max(0, FILE_MAX_ROWS - len(rows_out))]:
                extra: dict[str, Any] = {}
                if summ.age_from:
                    bucket, days = call.age_bucket(row.get(summ.age_from), as_of)
                    extra = {"days_past_due": days, "age_bucket": bucket}
                rows_out.append({**row, **extra})
        return count

    stopped = await _walk(found, ready, args, record,
                          max_rows=min(summ.max_rows, WALK_MAX_ROWS),
                          seconds=min(seconds, float(summ.max_seconds), float(MAX_WALK_SECONDS)),
                          on_page=_on_page)
    try:
        out = adder.answer(partial=stopped is not None, stopped_by=stopped)
    except call.AnswerRefused as exc:
        raise _refused(422, exc.code) from None
    if rows_out is not None:
        out["file_rows"] = len(rows_out)
        out["file_complete"] = stopped is None and len(rows_out) == out["rows"]
    if call.size_of(out) > op.answer_cap:
        raise _refused(422, WALK_TOO_LARGE)
    return out


#: The columns that the file of a summary walk adds after the projected
#: fields, when the summary has age buckets (API-10c-P).
FILE_AGE_COLUMNS: tuple[str, ...] = ("days_past_due", "age_bucket")

#: The mark of an amount that is not a plain number (``call.plain_number``).
#: The cell keeps the text with this mark, so the writer reads no number from
#: it, and the file adds what the summary adds.
NOT_A_NUMBER = " (not a number)"


def _file_amount(value: Any) -> Any:
    """An amount of the file, by the rule of the summary: a plain number is a
    number, an empty value is empty, and any other value is its text with
    :data:`NOT_A_NUMBER`. So ``1e5`` is no number in the file either."""
    if value is None or value == "":
        return None
    number = call.plain_number(value)
    return number if number is not None else f"{value}{NOT_A_NUMBER}"


def workbook(op: Operation, rows: list[dict[str, Any]]) -> Any:
    """The Excel file of the rows of a summary walk, through the ONE XLSX
    writer of DOC-6 (``gateway.xlsx_export``). Returns its ``Built``.

    The columns are the projected fields of *op*, then
    :data:`FILE_AGE_COLUMNS`. Each summed field follows the number rule of
    the summary (:func:`_file_amount`). With a currency field, the rows group
    by currency, each currency gets its own total line, and no line adds two
    currencies. With none, one totals line. The days past due are whole
    numbers that no line adds. Each cell passes the cell guard of the
    writer. The caller saves the file through
    ``acb_skills.documents.save_outputs``. This function sends nothing."""
    from gateway import xlsx_export as xe

    if op.projection is None or op.summary is None:
        raise xe.SpreadsheetError("this operation has no summary")
    summ = op.summary
    keys = [*op.projection.fields, *(FILE_AGE_COLUMNS if summ.age_from else ())]
    types = {**dict.fromkeys(summ.fields, "number"),
             # "text" keeps an int an int, and the writer adds no text column.
             **({summ.age_from: "date", "days_past_due": "text"} if summ.age_from else {})}
    table = xe.Table(
        fields=[xe.Field(k, k) for k in keys],
        rows=[{k: (_file_amount(row.get(k)) if k in summ.fields else row.get(k)) for k in keys}
              for row in rows],
        noun=("row", "rows"))
    by_currency = bool(summ.currency)
    plan = xe.SheetPlan(name=xe.sheet_names([op.projection.items.capitalize()])[0], source={},
                        columns=tuple(xe.Column(field=k, type=types.get(k, "")) for k in keys),
                        group_by=summ.currency if by_currency else "",
                        # A grouped sheet adds the number columns of each
                        # group, and with ``False`` it adds no grand total.
                        totals=False if by_currency else tuple(summ.fields))
    return xe.build([plan], [table])


# ── The log line ────────────────────────────────────────────────────────────


def _log_call(found: _Found | None, op: str | None, record: _Record, started: float) -> None:
    """Step 10: ONE ``api.call`` line. Ids and counts only."""
    _log.info(
        "api.call",
        connection=str(found.row.id) if found else "",
        template=found.template.id if found else "",
        op=op or "",
        status=record.status,
        upstream=record.upstream,
        ms=int((time.monotonic() - started) * 1000),
        bytes=record.size,
    )


def _known_op(found: _Found | None, op: str) -> str | None:
    """The op name for the log line, only when the template names it."""
    return op if found is not None and found.template.op(op) is not None else None


# ── The body of a route ─────────────────────────────────────────────────────


async def _body(request: Request) -> CallIn:
    """The body of ``read`` and ``write``, read AFTER the flag dependency.

    A ``CallIn`` parameter makes FastAPI parse the body before any
    dependency runs, so a dark route would answer 422 for a bad body. Here
    the router dependency runs first, so a dark route is 404 for ANY body
    (§2.3a). An error names the place and the type, never the input.
    """
    raw = await request.body()
    try:
        return CallIn.model_validate_json(raw or b"null")
    except ValidationError as exc:
        errors = [{"loc": list(e.get("loc", ())), "type": e.get("type")}
                  for e in exc.errors(include_url=False, include_input=False)]
        raise _refused(422, "bad_body", errors=errors[:10]) from None


def _words(text: str) -> set[str]:
    return set(_WORD.findall(text.lower().replace("_", " ")))


# ── The shared bodies of the routes and the chat tools (API-4) ─────────────


async def find_for(user: Caller, name: str, q: str) -> dict[str, Any]:
    """The body of the find route, for a route user or a chat caller."""
    found = await _resolve(user, name)
    await _spend_limiter(found)
    wanted = _words(q)
    scored: list[tuple[int, Operation]] = []
    for op in found.template.operations:
        if _visible_op(found.template, op.name) is None:
            continue
        hits = len(wanted & (_words(op.name) | _words(op.title)))
        if hits or not wanted:
            scored.append((hits, op))
    scored.sort(key=lambda pair: (-pair[0], pair[1].name))
    return {
        "connection": found.template.id,
        "label": found.template.label,
        "summary": found.template.summary,
        "operations": [{"op": op.name, "class": op.cls, "title": op.title}
                       for _, op in scored[:MAX_FIND]],
    }


async def describe_for(user: Caller, name: str, op: str) -> dict[str, Any]:
    """The body of the describe route, for a route user or a chat caller."""
    found = await _resolve(user, name)
    await _spend_limiter(found)
    row = _visible_op(found.template, op)
    if row is None:
        raise _refused(404, "operation_not_found")
    choices = {key: [word for word, _ in pairs] for key, pairs in row.choices}
    arguments = [
        *({"name": key, "in": "path", "shape": shape, "required": True}
          for key, shape in row.path_shapes),
        *({"name": key, "in": "query", "shape": shape, "required": False,
           **({"choices": choices[key]} if key in choices else {})}
          for key, shape in row.query),
    ]
    out: dict[str, Any] = {
        "connection": found.template.id,
        "op": row.name, "class": row.cls, "title": row.title,
        "arguments": arguments,
        "paging": ({"page": row.paging.page_key, "size": row.paging.size_key,
                    "page_size": row.paging.size} if row.paging else None),
        "total": ({"field": row.total.field, "currency": row.total.currency or None}
                  if row.total else None),
    }
    # API-10c-P: the kept fields and the summary are new keys, so the answer
    # of an op with neither stays as it was.
    if row.projection is not None:
        out["fields"] = list(row.projection.fields)
    if row.summary is not None:
        out["summary"] = {"fields": list(row.summary.fields),
                          "by": [g.word for g in row.summary.by],
                          "age_from": row.summary.age_from or None}
    return out


async def read_for(user: Caller, name: str,
                   body_of: Callable[[], Awaitable[CallIn]], *,
                   rows_out: list[dict[str, Any]] | None = None,
                   walk_seconds: float | None = None) -> dict[str, Any]:
    """The body of the read route (§2.3), for a route user or a chat caller.

    *body_of* gives the body AFTER the grant and the row, so a dark or
    refused name is the one 404 for any body. The route reads the request
    (:func:`_body`), and a chat tool checks its own arguments
    (:func:`chat_body`). With ``total``, the gateway total. With
    ``summary``, the summary walk (API-10c-P), and *rows_out* gets the rows
    of the walk for the file of the chat tool. *walk_seconds* can only
    shorten the time of a walk (``WALK_SECONDS``): the chat tool passes the
    time that its own tool limit leaves. ONE ``api.call`` line in each
    case. An op with a projection answers its rows as columns and rows."""
    started = time.monotonic()
    record = _Record()
    found: _Found | None = None
    op_name = ""
    try:
        found = await _resolve(user, name)
        body = await body_of()
        op_name = body.op
        # A hidden op (class B or C while writes are off) is the same 404 as
        # an unknown op, so a member cannot list the write ops.
        op = _visible_op(found.template, body.op)
        if op is None:
            raise _refused(404, "operation_not_found")
        if op.cls != "A":
            raise _refused(403, "wrong_class")
        if body.total and (op.total is None or op.paging is None):
            raise _refused(422, "no_total")
        if body.total and body.summary is not None:
            raise _refused(422, "total_or_summary")
        if body.summary is not None:
            _summary_of(op, body.summary)
        await _spend(found)
        args = dict(body.args)
        walks = body.total or body.summary is not None
        if walks and op.paging is not None:
            args.update({op.paging.page_key: "1", op.paging.size_key: str(op.paging.size)})
        _check_args(found, op, args)
        ready = await _ready(found, op)
        seconds = float(WALK_SECONDS if walk_seconds is None
                        else max(0.0, min(float(walk_seconds), WALK_SECONDS)))
        if body.total:
            out = {"connection": found.template.id, "op": op.name,
                   **await _total(found, ready, dict(body.args), record, seconds)}
        elif body.summary is not None:
            out = {"connection": found.template.id, "op": op.name,
                   **await _summary(found, ready, dict(body.args), record, body.summary,
                                    rows_out, seconds)}
        else:
            data = await _fetch(ready, args, record)
            if op.projection is not None:
                data = call.table(data, op.projection)
            out = {"connection": found.template.id, "op": op.name,
                   "status": record.upstream, "data": data}
        record.status = 200
        return out
    except HTTPException as exc:
        record.status = exc.status_code
        raise
    except Exception:
        record.status = 500
        raise
    finally:
        _log_call(found, _known_op(found, op_name), record, started)


def chat_body(op: object, args: object, total: object,
              summary: object = None) -> Callable[[], Awaitable[CallIn]]:
    """The body of a chat read, checked by the model of the route.

    A value of the wrong type is the same 422 ``bad_body`` as the route
    gives, and the error names no input."""

    async def _of() -> CallIn:
        try:
            return CallIn.model_validate({"op": op, "args": {} if args is None else args,
                                          "total": total, "summary": summary})
        except ValidationError as exc:
            errors = [{"loc": list(e.get("loc", ())), "type": e.get("type")}
                      for e in exc.errors(include_url=False, include_input=False)]
            raise _refused(422, "bad_body", errors=errors[:10]) from None

    return _of


@dataclass(frozen=True)
class ChatConnection:
    """One connection that a chat caller may use (API-4, §2.4).

    ``usable`` is False for a row whose ops changed or that needs a
    reconnect. Such a row gets no tool and one fixed brief line. ``ops`` are
    the op names that the model may see (class A while writes are off).
    ``first_party`` is True for a T1 template (``api.is_first_party``). It
    holds no host, no client id and no credential."""

    name: str
    label: str
    summary: str
    ops: tuple[str, ...]
    usable: bool
    first_party: bool


async def chat_connections(user: Caller) -> list[ChatConnection]:
    """The connections of the caller's org that the caller may use, in name
    order. The same row read, status rule and grant as :func:`_resolve`.

    It reads the rows in ONE tenant session of the caller's org, and in a
    constant number of queries (S3c): the ids, ONE read of the connection
    rows and ONE read of the template rows. A row that is not served, and a
    name that the grant refuses, give nothing, so a member never learns of
    them.

    API-8a (§2.14): the names are the T1 ids and the ids of the org
    templates (``api_org_templates.org_ids``), and the templates come from
    ``api_org_templates.load_many``, in the same session. An org template is
    never first party, so its text is framed."""
    org = str(user.organization_id or "")
    member = (user.email or "").strip().lower()
    if not org or not member:
        return []
    async with tenant_session(org) as db:
        names = sorted(set(api_templates.TEMPLATES) | set(await api_org_templates.org_ids(db, org)))
        found = await store.get_many(db, org, [f"api:{n}" for n in names], OWNING_APP)
        rows: dict[str, store.Connection | None] = {n: found.get(f"api:{n}") for n in names}
        templates = await api_org_templates.load_many(db, org, names)
    out: list[ChatConnection] = []
    for name in names:
        template = templates.get(name)
        row = rows[name]
        if template is None or row is None or not served(row) or not _granted(user, name, row):
            continue
        usable = row.status == store.STATUS_CONNECTED and ops_approved(row, template)
        out.append(ChatConnection(
            name=name, label=template.label, summary=template.summary,
            ops=tuple(op.name for op in template.operations
                      if _visible_op(template, op.name) is not None),
            usable=usable, first_party=api_templates.is_first_party(template),
        ))
    return out


# ── Routes ──────────────────────────────────────────────────────────────────


@router.get("/{name}/ops")
async def find_operations(
    name: str,
    user: Annotated[UserContext, Depends(get_current_user)],
    q: str = Query(default="", max_length=200),
) -> dict[str, Any]:
    """The approved ops of the connection that match the words of *q*."""
    return await find_for(user, name, q)


@router.get("/{name}/ops/{op}")
async def describe_operation(
    name: str, op: str,
    user: Annotated[UserContext, Depends(get_current_user)],
) -> dict[str, Any]:
    """The arguments of one approved op, with their shapes."""
    return await describe_for(user, name, op)


@router.post("/{name}/read")
async def read_operation(
    name: str,
    request: Request,
    user: Annotated[UserContext, Depends(get_current_user)],
) -> dict[str, Any]:
    """Run one class A op (§2.3). With ``total``, the gateway total."""
    return await read_for(user, name, lambda: _body(request))


@router.post("/{name}/write")
async def write_operation(
    name: str,
    request: Request,
    user: Annotated[UserContext, Depends(get_current_user)],
) -> dict[str, Any]:
    """Steps 1 to 3, then the refusal of every call (D-API-4).

    It spends one call of the limiter, so a loop cannot probe op names
    fast. A hidden op is the same 404 as an unknown op. A class A op is 403
    ``wrong_class``. ⚠️ Nothing here sends a request. No setting, flag or
    column opens this route in API-3. API-9 builds writes.
    """
    started = time.monotonic()
    record = _Record()
    found: _Found | None = None
    op_name = ""
    try:
        found = await _resolve(user, name)
        body = await _body(request)
        op_name = body.op
        await _spend_limiter(found)
        op = _visible_op(found.template, body.op)
        if op is None:
            raise _refused(404, "operation_not_found")
        if op.cls == "A":
            raise _refused(403, "wrong_class")
        raise _refused(403, WRITES_OFF)
    except HTTPException as exc:
        record.status = exc.status_code
        raise
    except Exception:
        record.status = 500
        raise
    finally:
        _log_call(found, _known_op(found, op_name), record, started)


__all__ = [
    "API_NAMESPACE",
    "BUDGET_NAMESPACE",
    "BYTE_LIMIT",
    "FILE_AGE_COLUMNS",
    "FILE_MAX_ROWS",
    "NOT_A_NUMBER",
    "PAGE_SECONDS_MOST",
    "PROVIDER_LIMIT",
    "ROW_LIMIT",
    "TIME_LIMIT",
    "WALK_BUDGET",
    "WALK_TOO_LARGE",
    "WRITES_OFF",
    "ChatCaller",
    "ChatConnection",
    "SummaryIn",
    "chat_body",
    "chat_connections",
    "describe_for",
    "find_for",
    "read_for",
    "router",
    "workbook",
]
