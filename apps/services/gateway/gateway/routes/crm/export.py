"""CRM · the filtered-list CSV export (WS-26i-export).

Spec: ``project-docs/specs/crm_app.md`` §9 (WS-26i-export) and §10.

    GET /crm/export/{leads,deals,contacts,organizations}.csv?…the list's filters…

**It exports what you were looking at, or it exports nothing.** Synchronous, on
the sibling ``routes/projects/export.py`` (WS-27ae) exactly: one bounded query,
one ``text/csv`` response, no job row, no polling, no worker. Real need: ~4,000
records whose only export route today is the Zoho UI we are retiring.

Five rules, each because the obvious implementation is wrong:

1. **The filters are the caller's, built by the SAME contract the list endpoint
   uses** (:func:`records.list_query`, over :func:`core.list_contract`). A second
   filter parser would drift, and
   then the file and the screen would disagree about what "Priya's open leads"
   means. The refusals come with it: ``?status_id`` on contacts or
   organizations is a 422 rather than a silent whole-table answer, and an
   unknown sort key is a 422 naming the entity's allowlist.

2. ⚠️ **The page clamp is NOT the export limit.** ``list_contract`` clamps
   ``page_size`` to ``MAX_PAGE_SIZE = 100``. Binding ``ListQuery.limit`` here
   would export the first 100 rows of a 1,516-row lead list with a 200 and no
   warning — the exact silent truncation rule 3 forbids, arriving through the
   door marked "reuse the shared builder". The contract is reused for the WHERE
   clause and the ORDER BY; the LIMIT is :data:`MAX_EXPORT_ROWS`.
   Fence: ``test_crm_export.py::test_a_filter_wider_than_a_page_is_exported_whole``.

3. **It is never truncated. It is complete, or it is refused.** The cap is
   checked with a ``count(*)`` over the same WHERE *before* a single row is
   rendered, and a filter matching more than that answers **422 naming the real
   count and the cap**. A short page announces itself; a short CSV does not —
   nobody scrolls to the bottom of a spreadsheet to check whether it ended
   early.
   ⚠️ **The count alone is not sufficient, so the render re-checks.**
   ``_tenant_session()`` opens one transaction, but Postgres defaults to READ
   COMMITTED: the ``count(*)`` and the row query take different snapshots.
   Count 9,998 → no refusal → a concurrent auto-lead insert adds five matching
   rows → a ``LIMIT`` of exactly :data:`MAX_EXPORT_ROWS` returns exactly
   :data:`MAX_EXPORT_ROWS` → a partial file with a 200 and nobody told. So the
   row query binds ``cap + 1`` and refuses when it comes back with more than the
   cap: the complete-or-refused invariant becomes a property of the bytes about
   to be written rather than of a count taken a moment earlier, and the endpoint
   no longer has to trust that the two agree. The extra row is evidence for a
   refusal and is never rendered — this is not the calendar's
   truncate-and-say-so probe.
   Fence: ``test_crm_export.py::test_a_race_past_the_cap_refuses_rather_than_shipping_exactly_the_cap``.

4. **The columns are the list's own vocabulary** (:data:`COLUMNS`), in the order
   the table draws them. Hand-kept here and READ from
   ``app/crm/lib/columns.ts`` by ``test_crm_export.py``, the mechanism
   ``test_crm_stage_discipline_parity.py`` already uses for ``board.ts``: a
   mirror with no fence goes stale and then lies.
   **The custom fields follow them** (WS-53 CRM-C4a, ``crm_platform.md`` §20.7
   items 11 and 12): each custom field of the entity in the order of the
   layout, under its label. A row with ``is_system`` is not a custom field,
   and a retired or hidden field is left out. A picklist value exports as its
   option label. The Zoho custom fields of a Mirror org export the same way.
   **An empty standard column is left out** (WS-53 CRM-Q17a-1,
   ``crm_platform.md`` §18.9.3): for an org on ``CRM_FILL_RANK_ORGS``, each
   key of ``fill_rank.empty_columns`` leaves the file, but only when each
   exported row renders an empty cell for it (``csv_cell``). Numbers that
   went stale between two runs must never drop a value from a file. The
   layout serves the same set through the same function. :data:`COLUMNS`
   itself never changes.

5. **This endpoint writes NOTHING.** Not a nicety — the Zoho sync loop is
   RUNNING (spec header, corrected 2026-08-11) and ``core.mark_dirty_on_*``
   stamps every native write to the four tracked tables, so a row dirtied here
   would be pushed to the live Zoho tenant within one 600s cycle. It therefore
   imports no writer at all, and ``test_crm_export.py`` asserts both the absent
   imports and that every statement an export issues is a ``SELECT``.

**The path is ``/crm/export/leads.csv``, not ``/crm/leads/export.csv``.** The
obvious spelling would be *shadowed*: ``/crm/leads/{record_id}`` is a template,
so which handler answered would depend on router registration order — the trap
``records.py``'s own docstring says this package does not have. A literal
segment of its own keeps that true, and it is why the four paths are written out
one per entity rather than served by a ``/crm/export/{entity}.csv`` template.

**Tenancy (R5/R11).** A read of tenant data through ``_tenant_session()`` like
every other request handler in this package — no new DB-connection site, no
``get_db()``. The tenant comes from the ambient binding the request already
carries and never from request input. CRM data is org-visible to
``feature:crm`` holders (D-CRM-3), so there is deliberately no owner predicate
here either — the same decision ``core``'s docstring records for the list.

**CSV injection is neutralised, not documented away** — by the shared
``gateway.csv_export`` seam, not a second copy of it.

**The whole CRM as one ZIP (WS-53 CRM-X0, ``crm_platform.md`` §19.11 item 4).**
``GET /crm/export/all.zip`` is the copy an admin takes before a start over.
It holds one CSV for each entity in :data:`ZIP_ENTITIES`, with every column
of the table except ``organization_id``, and every row: there is no cap,
because a partial copy before a delete is the one file that must be whole.
It streams. Each table is read in pages of :data:`ZIP_PAGE_ROWS` by ``id``,
each CSV line comes from ``csv_export.csv_lines`` (the same writer and the
same guard), and the ZIP goes out as it is written. It needs
``admin:access:manage``, and the router's CRM access rule runs first. The
organization is the session's, never the request's (R11), and each read also
names it. Like the rest of this module, it writes nothing.

CRX 10g-1 (task 7089): an org that has a quote gets ``quotes.csv`` and
``quote_lines.csv`` too, because the start over deletes the quotes. No sum is
stored, so ``quotes.copy_pages`` works out each one with ``quote_money``. The two
files hold no ``idem_key``, and no quote of a deal in the Recycle bin. The whole ZIP
reads one snapshot (CRX 10g-3): a save during the copy changes no file of it.
"""

from __future__ import annotations

import io
import json
import zipfile
from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

from acb_auth import UserContext, get_current_user, require_permission
from fastapi import Depends, HTTPException, Query, Request, Response
from fastapi.responses import StreamingResponse
from gateway import xlsx_export
from gateway.csv_export import csv_cell, csv_document, csv_lines
from gateway.routes.crm import places, price_lists, quotes, touch
from gateway.routes.crm.access import ADMIN_PERMISSION
from gateway.routes.crm.core import (
    CONTACTS,
    DEALS,
    FIELD_ENTITY_BY_SLUG,
    LEADS,
    MAX_PAGE_SIZE,
    ORGANIZATIONS,
    Entity,
    _tenant_session,
    count_quotes,
    custom_pairs,
    from_jsonb,
    place_pairs,
    project_joined,
    qualify,
    router,
    row_to_dict,
)
from gateway.routes.crm.fill_rank import empty_columns
from gateway.routes.crm.records import list_query, refuse_nul
from sqlalchemy import text

#: The most rows one export may contain.
#:
#: Reached, the request is **refused** (rule 3 above): this endpoint never hands
#: back a partial file. Ten thousand is "the whole CRM, twice over" — the
#: measured backfill is 3,993 records across all four entities and the largest
#: single list is 1,516 leads — so the cap can only ever refuse a request that
#: is already not what anybody wanted, while never refusing a real one. It is
#: emphatically NOT ``MAX_PAGE_SIZE``; see rule 2.
MAX_EXPORT_ROWS = 10_000

#: Entity slug → the file's columns as ``(model field, header)``, in the order
#: the list draws them.
#:
#: The twin of ``app/crm/lib/columns.ts::COLUMNS``, which is what the screen
#: renders. Held together by ``test_crm_export.py``, which parses the
#: TypeScript rather than restating it — order included, because a spreadsheet
#: whose columns are shuffled relative to the screen is a second opinion about
#: the same rows.
#:
#: The leads list's converted column is a badge with a blank ``<th>``; it
#: exports under the ``exportLabel`` that side declares, because a blank header
#: is a column nobody can name in a formula.
COLUMNS: dict[str, tuple[tuple[str, str], ...]] = {
    "deals": (
        ("name", "Deal"),
        ("status_name", "Stage"),
        ("organization_name", "Company"),
        ("amount", "Amount"),
        ("expected_close_date", "Closing"),
        ("owner_email", "Owner"),
        ("last_activity_at", "Last touched"),
    ),
    "leads": (
        ("lead_name", "Lead"),
        ("status_name", "Status"),
        ("organization_name", "Company"),
        ("email", "Email"),
        ("owner_email", "Owner"),
        ("last_activity_at", "Last touched"),
        ("converted_deal_id", "Converted"),
    ),
    "contacts": (
        ("first_name", "Name"),
        ("title", "Title"),
        ("email", "Email"),
        ("phone", "Phone"),
        ("owner_email", "Owner"),
        ("last_activity_at", "Last touched"),
    ),
    "organizations": (
        ("name", "Company"),
        ("industry", "Industry"),
        ("phone", "Phone"),
        ("owner_email", "Owner"),
        ("last_activity_at", "Last touched"),
    ),
}


class ExportParams:
    """The export's query parameters — ``ListParams`` minus pagination.

    A FastAPI class dependency for the same reason ``records.ListParams`` is
    one: the contract is supposed to be the same for every entity, and the way
    that stops being true is one endpoint quietly growing a different filter.

    ``page``/``page_size`` are absent on purpose. A page is a screen's unit, and
    half a filter's records in a file IS the silent truncation this endpoint
    refuses; the cap is a refusal instead. ``sort``/``dir`` are kept because the
    order on screen is part of what somebody is exporting.

    Fence: ``test_crm_export.py::
    test_every_list_filter_reaches_the_export_or_is_named_as_excluded`` compares
    this parameter set against the list route's, per entity — FastAPI ignores an
    unknown query parameter, so a filter the list gains and this does not would
    silently stop applying the moment somebody pressed Export.
    """

    def __init__(
        self,
        q: str | None = None,
        sort: str | None = None,
        direction: str = Query("desc", alias="dir"),
        status_id: str | None = None,
        owner: str | None = None,
        source: str | None = None,
        include_converted: bool = False,
        pipeline_id: str | None = None,
        company_id: str | None = None,
        contact_id: str | None = None,
        created_from: str | None = None,
        created_to: str | None = None,
        updated_from: str | None = None,
        updated_to: str | None = None,
        close_from: str | None = None,
        close_to: str | None = None,
        closed_from: str | None = None,
        closed_to: str | None = None,
        state: str | None = None,
        request: Request = None,  # type: ignore[assignment]
    ) -> None:
        # CRM-Q25c: the one NUL guard of the list, before any SQL.
        if request is not None:
            refuse_nul(request.query_params.multi_items())
        self.q = q
        self.sort = sort
        self.direction = direction
        self.status_id = status_id
        self.owner = owner
        self.source = source
        self.include_converted = include_converted
        self.pipeline_id = pipeline_id
        self.company_id = company_id
        self.contact_id = contact_id
        # CRM-Q8: the same extra filters as the list, so the file is the list.
        self.created_from = created_from
        self.created_to = created_to
        self.updated_from = updated_from
        self.updated_to = updated_to
        self.close_from = close_from
        self.close_to = close_to
        # AH-4: the deal state and the closed range of the CRM Home links.
        self.closed_from = closed_from
        self.closed_to = closed_to
        self.state = state
        self.custom = tuple(custom_pairs(request.query_params if request else None))
        #: CRX 11a: the place filters, as ``records.ListParams`` reads them.
        self.place = tuple(place_pairs(request.query_params if request else None))
        #: Read by ``records.list_query`` only. The export reads no page: its
        #: cap is a refusal (rule 2 above), and the clamp is never read here.
        self.page = 1
        self.page_size = MAX_PAGE_SIZE


def _cell(entity: Entity, key: str, row: dict[str, Any]) -> Any:
    """One row's value for one column, before ``csv_cell``.

    Almost every column is the stored value, deliberately: ``amount`` exports as
    the number rather than ``format.money``'s "₹1.2L" and ``owner_email`` as the
    whole address rather than ``format.shortEmail``'s initial, because those
    vocabularies live in the browser and copying either here would be a second
    vocabulary that drifts. A spreadsheet wants the number and the full address
    anyway — ``120000`` sums and ``priya@fracktal.in`` is what you paste into a
    mail merge.

    Contacts' ``Name`` is the one exception, and it is not a formatting one: the
    list draws ``first_name last_name`` under that single header, so exporting
    ``first_name`` alone would drop half the value rather than render it
    differently.
    """
    if entity is CONTACTS and key == "first_name":
        return " ".join(
            part for part in (row.get("first_name"), row.get("last_name")) if part
        )
    if key == "place":
        return places.export_cell(row.get("place"))
    return row.get(key)


def _blank_in_each(entity: Entity, key: str, rows: list[dict[str, Any]]) -> bool:
    """True when each row renders an empty cell for *key*, through the same
    ``_cell`` and ``csv_cell`` as the file (CRM-Q17a-1)."""
    return all(csv_cell(_cell(entity, key, row)).strip() == "" for row in rows)


#: The custom fields of one entity, in the order of the layout. The filters
#: are the rule of §20.7 item 11 for the export, and review round 1 adds the
#: hidden fields to what it leaves out.
_CUSTOM_COLUMNS_SQL = (
    "SELECT key, label, options FROM crm_field_defs WHERE entity = :entity "
    "AND NOT is_system AND retired_at IS NULL AND visible "
    "ORDER BY position, key"
)


@dataclass(frozen=True)
class CustomColumn:
    """One custom column of a file: the key, the header, and the label of
    each option value."""

    key: str
    label: str
    options: dict[str, str]


async def custom_columns(db: Any, entity: Entity) -> list[CustomColumn]:
    """Each custom column of *entity*'s file, in the order of the layout."""
    rows = (await db.execute(
        text(_CUSTOM_COLUMNS_SQL), {"entity": FIELD_ENTITY_BY_SLUG[entity.slug]},
    )).fetchall()
    out: list[CustomColumn] = []
    for r in rows:
        options = from_jsonb(r.options)
        labels = {
            str(o["value"]): str(o.get("label") or o["value"])
            for o in (options if isinstance(options, list) else [])
            if isinstance(o, dict) and o.get("value") is not None
        }
        out.append(CustomColumn(key=r.key, label=r.label or r.key, options=labels))
    return out


def custom_cell(value: Any, options: dict[str, str] | None = None) -> Any:
    """One custom value as one cell. A picklist value gives its option label,
    a lookup gives its name, and a list joins with ``; ``."""
    labels = options or {}
    if isinstance(value, dict):
        named = value.get("name")
        return named if isinstance(named, str) else json.dumps(value, sort_keys=True)
    if isinstance(value, list):
        return "; ".join(
            str(item.get("name")) if isinstance(item, dict)
            else labels.get(str(item), str(item))
            for item in value
        )
    if isinstance(value, str):
        return labels.get(value, value)
    return value


def _too_many(entity: Entity, total: int, *, at_least: bool = False) -> HTTPException:
    """The refusal, and the reason it is a refusal — see rule 3.

    It names the real number so the caller can judge how much narrowing is
    needed rather than guessing. ``at_least`` is the render-side form: there the
    endpoint knows the set overflowed but deliberately did not count past the
    cap, and "at least 10001" is honest where a bare "10001" would be a figure
    somebody could quote.
    """
    counted = f"at least {total}" if at_least else str(total)
    return HTTPException(
        status_code=422,
        detail=(
            f"{counted} {entity.slug} match these filters and the export cap "
            f"is {MAX_EXPORT_ROWS}. Narrow the filter (a stage, an owner, a "
            f"search) and export again — this endpoint will not hand back a "
            f"partial file."
        ),
    )


async def read_filtered(
    db: Any, entity: Entity, params: ExportParams, user: Any = None,
) -> list[dict[str, Any]]:
    """Every record that *params* picks, in the list's order, or the refusal of
    rule 3. The one read of the CSV export and of the spreadsheet export
    (``spreadsheet.py``, DOC-6), so both cover exactly the rows of the list.
    """
    # WS-53 CRM-C7: the ONE list builder (``records.list_query``) — the
    # converted-lead rule, the related lists, ``me``, the CRM-Q8 filters,
    # the WHERE clause and the ORDER BY, with each of their 422s. So the
    # file is the list on screen. Its `limit` is the PAGE clamp and is
    # never read here; see rule 2 in the module docstring.
    query = await list_query(db, entity, params, user)
    total = int((await db.execute(
        text(f"SELECT count(*) FROM {entity.table}{query.where}"),
        query.params,
    )).scalar() or 0)
    if total > MAX_EXPORT_ROWS:
        # Cheap and early: refused before a single row is rendered, and the
        # count is exact so the message can name it. It is not the only
        # gate — see the render below.
        raise _too_many(entity, total)

    inner = (
        f"SELECT * FROM {entity.table}{query.where} "
        f"ORDER BY {query.order_by} LIMIT :cap"
    )
    rows = (await db.execute(
        # The same `project_joined` wrapper `core.run_list` uses, so a deal
        # carries its organization's name here exactly as it does on the
        # board. Without it the Company column would be empty on every
        # row, which reads as missing data rather than a missing join.
        text(project_joined(entity, inner, qualify(query.order_by, "base"))),
        # ⚠️ **cap + 1, and the check below is what makes it a refusal.**
        # `_tenant_session()` opens one transaction but Postgres defaults to
        # READ COMMITTED, so the count and this render take DIFFERENT
        # snapshots: count answers 9,998 (no 422), the auto-lead path
        # inserts five matching rows, and a `LIMIT :cap` of exactly
        # MAX_EXPORT_ROWS then returns exactly MAX_EXPORT_ROWS — a partial
        # file with a 200 and no warning, which is the one outcome rule 3
        # forbids. Fetching one row past the cap makes "did this overflow"
        # a property of the rendered set rather than of a count taken
        # earlier, so the invariant no longer depends on the two agreeing.
        # This is NOT the calendar's truncate-and-say-so probe: the extra
        # row is never rendered, it is the evidence for a refusal.
        {**query.params, "cap": MAX_EXPORT_ROWS + 1},
    )).fetchall()
    if len(rows) > MAX_EXPORT_ROWS:
        raise _too_many(entity, len(rows), at_least=True)
    exported = [row_to_dict(r, entity.model) for r in rows]
    return exported


async def _export(
    entity: Entity, params: ExportParams, user: Any = None, fmt: str = "csv",
) -> Response:
    """The caller's current filter, as a CSV file, or with *fmt* ``xlsx`` as
    an Excel file (task 4139). One implementation, four entities — the shape
    ``records._list`` uses for the same reason. Both formats hold the same
    columns and the same rows."""
    async with _tenant_session() as db:
        exported = await read_filtered(db, entity, params, user)
        # CRX 11a-c: a Place column when the org has places.
        has_place = await places.read_for_export(db, entity, exported)
        extra = await custom_columns(db, entity)
        # CRM-Q17a-1: None outside CRM_FILL_RANK_ORGS, so the file keeps each column.
        empty = set(await empty_columns(
            db, getattr(user, "organization_id", None), entity.slug,
        ) or ())

    columns = tuple(
        c for c in COLUMNS[entity.slug]
        if c[0] not in empty or not _blank_in_each(entity, c[0], exported)
    )
    if has_place:
        columns = places.export_columns(columns)
    if fmt == "xlsx":
        # Task 4139: the same header and rows, through the one XLSX writer.
        return xlsx_export.list_workbook(
            [header for _, header in columns] + [c.label for c in extra],
            [
                [_cell(entity, key, row) for key, _ in columns]
                + [custom_cell((row.get("custom") or {}).get(c.key), c.options)
                   for c in extra]
                for row in exported
            ],
            filename=f"crm-{entity.slug}.xlsx", sheet=entity.slug.capitalize(),
        )
    return Response(
        content=csv_document(
            [header for _, header in columns] + [c.label for c in extra],
            (
                [_cell(entity, key, row) for key, _ in columns]
                + [
                    custom_cell((row.get("custom") or {}).get(c.key), c.options)
                    for c in extra
                ]
                for row in exported
            ),
        ),
        media_type="text/csv; charset=utf-8",
        headers={
            # The server owns the filename and builds it from the entity SLUG
            # only — never from a record name, which is free text out of Zoho
            # (quotes, newlines, non-ASCII) and therefore a header-injection
            # surface in a response header.
            "Content-Disposition": (
                f'attachment; filename="crm-{entity.slug}.csv"'
            ),
            # An honest count beside the file, for anything reading this
            # programmatically. The file itself is complete by construction.
            #
            # ⚠️ A response header is only real if the caller can reach it: the
            # BFF proxy forwards a fixed set, and for the first cut of this
            # endpoint that set was `Content-Type` + `Content-Disposition`, so
            # this header existed and nothing could ever read it.
            # `api/crm/[...path]` and `api/projects/[...path]` now forward it
            # too (fence: `src/lib/export.test.ts`, "forwards the server's
            # filename and its row count"). Anything else that fronts this
            # endpoint has to, or the header is a no-op again.
            "X-Export-Rows": str(len(exported)),
        },
    )


@router.get("/export/leads.csv")
async def export_leads_csv(
    params: ExportParams = Depends(),
    user: UserContext = Depends(get_current_user),
) -> Response:
    return await _export(LEADS, params, user)


@router.get("/export/deals.csv")
async def export_deals_csv(
    params: ExportParams = Depends(),
    user: UserContext = Depends(get_current_user),
) -> Response:
    return await _export(DEALS, params, user)


@router.get("/export/contacts.csv")
async def export_contacts_csv(
    params: ExportParams = Depends(),
    user: UserContext = Depends(get_current_user),
) -> Response:
    return await _export(CONTACTS, params, user)


@router.get("/export/organizations.csv")
async def export_organizations_csv(
    params: ExportParams = Depends(),
    user: UserContext = Depends(get_current_user),
) -> Response:
    return await _export(ORGANIZATIONS, params, user)


# Task 4139: the same four exports as Excel files. The filters, the cap and
# the refusal are the CSV's, because both call `_export`.


@router.get("/export/leads.xlsx")
async def export_leads_xlsx(
    params: ExportParams = Depends(),
    user: UserContext = Depends(get_current_user),
) -> Response:
    return await _export(LEADS, params, user, fmt="xlsx")


@router.get("/export/deals.xlsx")
async def export_deals_xlsx(
    params: ExportParams = Depends(),
    user: UserContext = Depends(get_current_user),
) -> Response:
    return await _export(DEALS, params, user, fmt="xlsx")


@router.get("/export/contacts.xlsx")
async def export_contacts_xlsx(
    params: ExportParams = Depends(),
    user: UserContext = Depends(get_current_user),
) -> Response:
    return await _export(CONTACTS, params, user, fmt="xlsx")


@router.get("/export/organizations.xlsx")
async def export_organizations_xlsx(
    params: ExportParams = Depends(),
    user: UserContext = Depends(get_current_user),
) -> Response:
    return await _export(ORGANIZATIONS, params, user, fmt="xlsx")


# ── The whole CRM as one ZIP (CRM-X0) ───────────────────────────────────────

#: ``(file in the ZIP, table)``, in the order the files are written.
ZIP_ENTITIES: tuple[tuple[str, str], ...] = (
    ("leads.csv", "crm_leads"),
    ("contacts.csv", "crm_contacts"),
    ("companies.csv", "crm_companies"),
    ("deals.csv", "crm_deals"),
    ("activities.csv", "crm_activities"),
    ("module_records.csv", "crm_module_records"),
)

#: MIR-1b (``crm_connectors.md`` §4.8): the rows of a table that the ZIP
#: leaves out. The Salesforce mirror is not the CRM's, and a CRM admin may
#: hold no grant of the Salesforce connection (§4.7). The literal matches
#: ``crm_sync.salesforce_mirror.EXT_SOURCE``. Fence:
#: ``tests/unit/test_salesforce_mirror_r8.py``.
ZIP_KEEP: dict[str, str] = {
    "crm_module_records": "ext_source IS DISTINCT FROM 'salesforce'",
}

#: Rows read at a time. The memory of one request holds one page of one table.
ZIP_PAGE_ROWS = 1000

#: The tenant column never leaves the server (R5).
_HIDDEN_COLUMNS = frozenset({"organization_id"})


def _zip_cell(value: Any) -> Any:
    """A stored value as one CSV cell. JSON stays JSON, a time is ISO 8601."""
    if isinstance(value, dict | list):
        return json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)
    if isinstance(value, datetime | date):
        return value.isoformat()
    return value


class _Sink(io.RawIOBase):
    """The bytes that ``zipfile`` writes, kept until the stream takes them.

    It cannot seek, so ``zipfile`` writes a data descriptor after each file
    and never goes back. That is what lets the ZIP stream.
    """

    def __init__(self) -> None:
        self._parts: list[bytes] = []

    def writable(self) -> bool:
        return True

    def write(self, data: Any) -> int:
        self._parts.append(bytes(data))
        return len(data)

    def take(self) -> bytes:
        out = b"".join(self._parts)
        self._parts.clear()
        return out


async def _columns(db: Any, table: str, org: str) -> list[str]:
    # CRX 2a and 11a: an org off the flag gets the file of before.
    hidden = (_HIDDEN_COLUMNS | touch.hidden_columns(org, table)
              | places.hidden_columns(org, table) | price_lists.hidden_columns(org, table))
    result = await db.execute(text(f"SELECT * FROM {table} WHERE false"))
    return [c for c in result.keys() if c not in hidden]  # noqa: SIM118 - a Result, not a dict


async def _pages(db: Any, table: str, org: str) -> AsyncIterator[list[Any]]:
    """Every row of *table* for *org*, a page at a time, in ``id`` order."""
    after: str | None = None
    while True:
        where = "organization_id = CAST(:o AS uuid)"
        if table in ZIP_KEEP:
            where += f" AND {ZIP_KEEP[table]}"
        params: dict[str, Any] = {"o": org, "n": ZIP_PAGE_ROWS}
        if after is not None:
            where += " AND id > CAST(:after AS uuid)"
            params["after"] = after
        rows = (await db.execute(
            text(f"SELECT * FROM {table} WHERE {where} ORDER BY id LIMIT :n"),
            params,
        )).mappings().all()
        if not rows:
            return
        yield list(rows)
        if len(rows) < ZIP_PAGE_ROWS:
            return
        after = str(rows[-1]["id"])


async def _table_pages(
    db: Any, table: str, org: str, columns: list[str],
) -> AsyncIterator[list[list[Any]]]:
    async for page in _pages(db, table, org):
        yield [[_zip_cell(row[c]) for c in columns] for row in page]


async def _files(
    db: Any, org: str,
) -> AsyncIterator[tuple[str, Sequence[str], AsyncIterator[list[list[Any]]]]]:
    """Each file of the ZIP: its name, its header and its rows, a page at a time."""
    for filename, table in ZIP_ENTITIES:
        columns = await _columns(db, table, org)
        yield filename, columns, _table_pages(db, table, org, columns)
    if await count_quotes(db, org):
        yield "quotes.csv", quotes.COPY_QUOTES, quotes.copy_pages(db, org, lines=False)
        yield "quote_lines.csv", quotes.COPY_LINES, quotes.copy_pages(db, org, lines=True)


async def zip_stream(org: str) -> AsyncIterator[bytes]:
    """The ZIP of the whole CRM of *org*, as it is written."""
    sink = _Sink()
    # One snapshot for each file, so a line never names a quote that the ZIP does not
    # hold. The transaction only reads, so it never fails to serialize.
    async with _tenant_session(org, isolation="REPEATABLE READ") as db:
        with zipfile.ZipFile(sink, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            async for filename, columns, pages in _files(db, org):
                with archive.open(filename, "w", force_zip64=True) as member:
                    for line in csv_lines(columns, ()):
                        member.write(line.encode("utf-8"))
                    async for page in pages:
                        member.write("".join(csv_lines(None, page)).encode("utf-8"))
                        chunk = sink.take()
                        if chunk:
                            yield chunk
                chunk = sink.take()
                if chunk:
                    yield chunk
    chunk = sink.take()
    if chunk:
        yield chunk


@router.get(
    "/export/all.zip",
    dependencies=[require_permission(ADMIN_PERMISSION)],
)
async def export_all_zip(
    user: UserContext = Depends(get_current_user),
) -> StreamingResponse:
    """Every record of the CRM, one CSV for each entity, as one ZIP."""
    if not user.organization_id:
        raise HTTPException(status_code=403, detail="Forbidden: you are in no organization.")
    return StreamingResponse(
        zip_stream(str(user.organization_id)),
        media_type="application/zip",
        headers={"Content-Disposition": 'attachment; filename="crm-export.zip"'},
    )


#: Slug → handler, for the tests that exercise all four without a TestClient.
#:
#: The parametrised suites index this by every key of :data:`core.ENTITIES`, so
#: an entity added to the registry without an export handler fails as a
#: ``KeyError`` rather than as a collection that quietly cannot be exported.
HANDLERS = {
    "leads": export_leads_csv,
    "deals": export_deals_csv,
    "contacts": export_contacts_csv,
    "organizations": export_organizations_csv,
}

#: Task 4139: slug → the Excel twin of each handler above.
XLSX_HANDLERS = {
    "leads": export_leads_xlsx,
    "deals": export_deals_xlsx,
    "contacts": export_contacts_xlsx,
    "organizations": export_organizations_xlsx,
}


__all__ = [
    "COLUMNS",
    "HANDLERS",
    "MAX_EXPORT_ROWS",
    "XLSX_HANDLERS",
    "ZIP_ENTITIES",
    "ZIP_KEEP",
    "ZIP_PAGE_ROWS",
    "ExportParams",
    "zip_stream",
]
