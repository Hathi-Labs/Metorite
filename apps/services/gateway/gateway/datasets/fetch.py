"""The fetch of an API op into a dataset (WS-DATA DATA-2b, task 5409).

Spec: ``project-docs/specs/datasets.md`` §4.1, §4.4, §11.2, §12 and §14, and
``project-docs/specs/api_connections.md`` §2.15.

**One walk.** The walk is the walk of task 5396
(``routes/api_connections._walk``), through :func:`routes.fetch_for`. That
function holds the grant, the one 404, the mail class of the source, the
egress seam, the wire cap, the limiter of :data:`routes.FETCH_NAMESPACE` and
the share of the daily budget. This module holds the set: it makes the set
before the first request, writes the rows of each page through the one
writer (``store.append_rows``), and ends the set. It sends nothing itself.

**The tenant (R5).** The org, the member and the folded permission check come
from *caller*, which the chat tool builds from the run binding only. *run* is
``store.bound_run()``: the bound artifact context of the run, never a tool
argument. The store compares it with the bound context again.

**Mail (§4.4).** Before the store writes, this module asks
``egress.run_holds_mail`` on the bound context (point 1), and the store asks
it again. The route refuses a source of the mail class (point 2).

**Small appends.** Each page is one append, so the org advisory lock of the
store lasts for one page. The page size bounds the rows of an append:
``template.MAX_PAGE_SIZE``, 200 rows. ``bounds.ROWS_PER_STATEMENT`` (5,000) is
the larger bound of one statement of the store.

**The end.** A short page ends the walk, and the set reads ``ready``. A bound
of the walk (rows, bytes, time, the limiter, the budget, a 429 of the API) or
of the set (``rows``, ``bytes``, ``org_bytes``) ends it ``partial``, and the
set names the bound in ``stopped_by``. A refusal or a fault after the set was
made ends it ``failed``, and the sweep deletes it (§14).

**The answer (§11.2).** The handle, the state, the row count, the columns and
at most :data:`bounds.FETCH_PREVIEW_ROWS` preview rows, in at most
:data:`bounds.FETCH_ANSWER_BYTES` bytes of data. A wide set loses preview
rows, then columns, and says so. The chat tool frames it as untrusted data.

Fences: ``tests/unit/test_data_fetch.py`` and
``tests/unit/test_data_fetch_r8.py`` (R8).
"""

from __future__ import annotations

import asyncio
import contextlib
import json
from collections.abc import Awaitable, Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from acb_common import get_logger

from gateway.datasets import bounds, store

_log = get_logger("gateway.datasets.fetch")

#: The text of a fetch that failed for a reason that is not the caller's.
FAILED_TEXT = "The fetch failed. Say so, and do not guess its data."

#: The fallback column types of a projected field with no type of its own
#: (§6.1). A field of a summary or of a total is ``money``, and the date of
#: the age buckets is ``date``. Each other field is ``text``. A type of
#: ``Projection.types`` (DATA-3a) wins over this rule.
MONEY_TYPE = "money"
DATE_TYPE = "date"
TEXT_TYPE = "text"

#: The longest text of a preview value, in characters, before the answer
#: must cut harder.
PREVIEW_VALUE_CHARS = 40


def columns_of(op: Any) -> list[dict[str, str]]:
    """The columns of a set of *op*: each projected field, in order, with
    its type (§6.1). The type of ``Projection.types`` comes first (DATA-3a).
    A field with none falls back to the summary rule: the summary fields and
    the total field are money, and the date of the age buckets is a date.
    Each other field is text. A secret field never reaches the projection
    (``template`` rule ``projection``), so it is no column."""
    projection = getattr(op, "projection", None)
    if projection is None:
        return []
    declared = dict(getattr(projection, "types", ()) or ())
    money: set[str] = set()
    dates: set[str] = set()
    summary = getattr(op, "summary", None)
    if summary is not None:
        money.update(summary.fields)
        if summary.age_from:
            dates.add(summary.age_from)
    total = getattr(op, "total", None)
    if total is not None:
        money.add(total.field)
    return [{"name": name,
             "type": declared.get(name) or (
                 MONEY_TYPE if name in money else DATE_TYPE if name in dates else TEXT_TYPE)}
            for name in projection.fields]


@dataclass(frozen=True)
class Outcome:
    """The end of one fetch: an answer, or a refusal.

    ``body`` is the answer of §11.2. ``refusal`` is a fixed text of the
    store or of this module. ``http`` is the ``HTTPException`` of a refusal
    of the route, and the chat tool turns its code into a fixed text.
    ``code`` is a short word for the log line."""

    body: dict[str, Any] | None
    refusal: str | None
    code: str
    http: Any = None


def _cut(value: Any, limit: int) -> Any:
    if isinstance(value, str) and len(value) > limit:
        return f"{value[:limit]}…"
    return value


def _size(body: Mapping[str, Any]) -> int:
    return len(json.dumps(body, ensure_ascii=True, default=str).encode("utf-8"))


def answer(found: store.DataSet, columns: Sequence[Mapping[str, Any]],
           preview: Sequence[Mapping[str, Any]], *, connection: str, op: str) -> dict[str, Any]:
    """The answer of one fetch (§11.2), at most :data:`bounds.FETCH_ANSWER_BYTES`.

    The preview is a list of rows in the order of ``columns``. A value is cut
    at :data:`PREVIEW_VALUE_CHARS`, then at 16 characters. Then preview rows
    go from the end, and then columns go from the end (the wide-column
    edge). ``preview_rows`` and ``columns_shown`` say what is left. The
    answer holds no SQL and no argument value."""
    names = [str(c.get("name")) for c in columns if isinstance(c, Mapping)]
    kinds = {str(c.get("name")): str(c.get("type") or TEXT_TYPE)
             for c in columns if isinstance(c, Mapping)}
    partial = found.state == "partial"
    rows = list(preview)[:bounds.FETCH_PREVIEW_ROWS]

    def _body(shown: list[str], limit: int, take: int) -> dict[str, Any]:
        body: dict[str, Any] = {
            "dataset": found.handle,
            "connection": connection,
            "op": op,
            "state": "partial" if partial else "complete",
            "stopped_by": found.stopped_by if partial else None,
            "rows": found.row_count,
            "columns": {n: kinds.get(n, TEXT_TYPE) for n in shown},
            "preview": [[_cut(r.get(n), limit) for n in shown] for r in rows[:take]],
        }
        if len(shown) < len(names):
            body["columns_shown"] = f"{len(shown)} of {len(names)}"
        if take < len(rows):
            body["preview_rows"] = f"{take} of {len(rows)}"
        return body

    shown = list(names)
    take = len(rows)
    body = _body(shown, PREVIEW_VALUE_CHARS, take)
    if _size(body) > bounds.FETCH_ANSWER_BYTES:
        body = _body(shown, 16, take)
    while _size(body) > bounds.FETCH_ANSWER_BYTES and take > 0:
        take -= 1
        body = _body(shown, 16, take)
    while _size(body) > bounds.FETCH_ANSWER_BYTES and shown:
        shown = shown[:-1]
        body = _body(shown, 16, take)
    return body


async def _end(caller: Any, handle: str, state: str, stopped_by: str | None) -> str | None:
    """End the set, and never raise. The state that it holds, or None."""
    try:
        return await store.finish_set(caller, handle, state, stopped_by=stopped_by)
    except Exception as exc:  # the class only
        _log.warning("datasets.fetch_finish_failed", error=type(exc).__name__)
        return None


async def run_fetch(caller: Any, run: store.RunRef | None, connection: Any, op: Any, args: Any,
                    *, walk_seconds: float,
                    body_of: Callable[[Any, Any], Any] | None = None,
                    on_wait: Callable[[float], Awaitable[object]] | None = None) -> Outcome:
    """Fetch the class A list op *op* of the API connection *connection* into
    a new dataset of the caller (§4.1). It never raises, except that a
    cancel marks the set ``failed`` and goes on (task 5517).

    With ``DATASETS_ORGS`` off it refuses with ``off`` and sends nothing.
    *body_of* is ``routes.chat_body`` (a test can pass its own): the model of
    the route checks *op* and *args*, so a value of the wrong type is the
    route's ``bad_body``. With *on_wait*, the walk waits for a busy API and
    sends the page one more time (task 6024)."""
    from fastapi import HTTPException

    from gateway.routes import api_connections as routes

    org = str(getattr(caller, "organization_id", "") or "")
    if not store.datasets_allowed(org):
        return Outcome(None, store.OFF_TEXT, "off")
    if not isinstance(connection, str):
        return Outcome(None, None, "not_found", http=HTTPException(status_code=404))
    made: dict[str, Any] = {}
    preview: list[dict[str, Any]] = []

    async def _open(source: Any) -> None:
        # §4.4 point 1: the caller asks the predicate before it asks the
        # store to write. The predicate reads the bound artifact context of
        # the run (``ctx=None``). The store asks it again.
        from acb_skills import egress

        with _tenant_of(org) as bound:
            if (not bound or run is None
                    or await egress.run_holds_mail(run.agent_name, None)):
                raise store.DataSetRefused("mail", store.mail_refused())
        found = await store.create_data_set(
            caller, run, source_kind="api", connection_id=source.connection_id,
            op=source.op.name, args=dict(args) if isinstance(args, Mapping) else {},
            columns=columns_of(source.op))
        made["set"] = found
        made["columns"] = columns_of(source.op)

    async def _rows(rows: list[dict[str, Any]]) -> None:
        got = await store.append_rows(caller, made["set"].handle, rows)
        if len(preview) < bounds.FETCH_PREVIEW_ROWS:
            # Only rows that the set holds go to the preview.
            preview.extend(rows[:min(got.written, bounds.FETCH_PREVIEW_ROWS - len(preview))])
        if got.stopped_by:
            raise routes.WalkStop(got.stopped_by)

    make_body = body_of or (lambda o, a: routes.chat_body(o, a, False, None))
    try:
        fetched = await routes.fetch_for(
            caller, connection, make_body(op, args), open_set=_open, on_rows=_rows,
            walk_seconds=walk_seconds, max_rows=bounds.FETCH_MAX_ROWS,
            wire_cap=bounds.FETCH_PAGE_WIRE_CAP, max_seconds=float(bounds.FETCH_SECONDS),
            on_wait=on_wait)
    except store.DataSetRefused as exc:
        await _fail(caller, made)
        return Outcome(None, exc.text, exc.reason)
    except store.DataSetNotFound:
        await _fail(caller, made)
        return Outcome(None, store.NOT_FOUND, "not_found")
    except HTTPException as exc:
        await _fail(caller, made)
        detail = exc.detail if isinstance(exc.detail, dict) else {}
        return Outcome(None, None, str(detail.get("code") or exc.status_code), http=exc)
    except asyncio.CancelledError:
        # The member stopped the run, or the tool watchdog cancelled the
        # walk (task 5517). The set must not stay ``fetching``, because it
        # then holds a live slot and its org bytes until the sweep. The
        # shield lets the write finish, and the cancel goes on.
        _log.warning("datasets.fetch_cancelled")
        with contextlib.suppress(BaseException):
            await asyncio.shield(_fail(caller, made))
        raise
    except Exception as exc:  # the class only: a text can hold a value
        _log.warning("datasets.fetch_failed", error=type(exc).__name__)
        await _fail(caller, made)
        return Outcome(None, FAILED_TEXT, "failed")
    handle = made["set"].handle
    state = "partial" if fetched.stopped_by else "ready"
    ended = await _end(caller, handle, state, fetched.stopped_by)
    found = await _read(caller, handle)
    if ended is None or found is None:
        return Outcome(None, store.NOT_FOUND, "not_found")
    body = answer(found, made["columns"], preview, connection=fetched.connection, op=fetched.op)
    _log.info("datasets.fetched", handle=handle, rows=found.row_count, state=found.state,
              stopped_by=found.stopped_by)
    return Outcome(body, None, "partial" if found.state == "partial" else "ok")


@contextlib.contextmanager
def _tenant_of(org: str) -> Iterator[bool]:
    """Bind *org* as the tenant of this frame when none is bound. Yields False
    when another org is bound, and the caller then refuses (fail closed)."""
    from acb_common.db import bind_tenant, current_tenant, release_tenant

    bound = current_tenant()
    if bound and str(bound) != org:
        yield False
        return
    token = None if bound else bind_tenant(org)
    try:
        yield True
    finally:
        release_tenant(token)


async def _fail(caller: Any, made: Mapping[str, Any]) -> None:
    found = made.get("set")
    if found is not None:
        await _end(caller, found.handle, "failed", None)


async def _read(caller: Any, handle: str) -> store.DataSet | None:
    try:
        return await store.read_set(caller, handle)
    except Exception as exc:  # the class only
        _log.warning("datasets.fetch_read_failed", error=type(exc).__name__)
        return None


__all__ = [
    "FAILED_TEXT",
    "Outcome",
    "answer",
    "columns_of",
    "run_fetch",
]
