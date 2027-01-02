"""CRM · the import of a CSV or an Excel file (CRX-2, slice 6a).

Spec: ``project-docs/specs/crm_complete.md`` §12 6a. The plan of a row is the
pure ``import_plan.py``. The reader of a file is ``gateway.table_file``.

    POST   /crm/imports?entity=&name=&sheet=   the bytes of a file → a draft and its plan
    GET    /crm/imports                        the newest imports of the company
    GET    /crm/imports/{id}                   one import. A draft holds its plan
    PATCH  /crm/imports/{id}                   the columns, the answers, skip or update
    DELETE /crm/imports/{id}                   remove a draft
    POST   /crm/imports/{id}/start             start it, or go on after a stop
    POST   /crm/imports/{id}/stop              end it, and keep what it made
    POST   /crm/imports/{id}/undo              take back what it made
    GET    /crm/imports/{id}/report.csv        the rows that were left out, with the reason

**The gates.** The CRM router runs the kill switch (404), ``feature:crm`` (403)
and the access rule (403). Then ``flags.require_crm_import`` gives 404 to an org
off ``CRM_IMPORT_ORGS``, before the admin check (403) and before a body is read.
A Mirror CRM gets 409: its records come from Zoho.

**The two tables** (migration 716). ``crm_import_runs`` is one import.
``crm_import_rows`` is one row of its file: the cells, then the outcome, the
reason, and each record that the row wrote. So a lost page loses nothing.

**Safe to run twice (R4).** :func:`write_batch` writes :data:`BATCH` rows in one
transaction, with their outcomes. It locks the run first, so two writers of one
run take turns. A crash leaves whole batches, and the next one goes on. A second
import of the same file finds its own records and skips them.

Two imports of one company also take turns (an advisory lock), so they make no
duplicate of each other. A record that a person or a web form makes in that same
moment can still be a second one. ``import_job.py`` goes on with a run that lost its
writer in a restart, and it cleans up each day.

**One Undo (R5).** The end of an import is one row of the Change history, area
``import``. Its Undo deletes each record that the import made and puts back each
value that it changed, in one transaction. It keeps a record that changed since,
or that another record or a note points to, and it counts those.

**Silent (R7).** It calls ``core.insert_row``, and never ``records.create_record``.
So no CRM event goes out, and no automation and no mail starts. A lead gets its
entry row of today (``pipeline.record_entry``).

**Tenancy (R5 of work_plan.md).** The org is the bound session. No body key and
no cell of the file names it. An owner of the file counts only when it is an
active member.

Fences: ``tests/unit/test_crm_imports_r8.py`` and ``test_crm_import_plan.py``.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import uuid
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import asdict, dataclass, field
from types import SimpleNamespace
from typing import Any, Literal

from acb_auth import UserContext, get_current_user, require_permission
from acb_common import get_logger
from acb_common.db import bind_tenant, release_tenant
from fastapi import Depends, HTTPException, Query, Request, Response
from gateway import table_file
from gateway.csv_export import csv_cell, csv_document
from gateway.routes.crm import change_log, flags, tags
from gateway.routes.crm import import_plan as ip
from gateway.routes.crm.access import ADMIN_PERMISSION
from gateway.routes.crm.change_log import Change, Logged, log_change, quoted
from gateway.routes.crm.core import (
    CONTACTS,
    ENTITIES,
    LEADS,
    ORGANIZATIONS,
    CustomMerge,
    Entity,
    _tenant_session,
    actor,
    assert_writable,
    current_tenant,
    from_jsonb,
    insert_row,
    is_mirror_mode,
    load_default_status,
    load_row,
    refuse_in_mirror_mode,
    router,
    row_to_dict,
    savepoint,
    update_row,
    wire,
)
from gateway.routes.crm.field_sql import crm_zone
from gateway.routes.crm.fields import read_layout
from gateway.routes.crm.form_lead import lead_name
from gateway.routes.crm.form_pictures import clean_name
from gateway.routes.crm.own_modules import _read_body
from gateway.routes.crm.pipeline import ENTITY_TYPES, ORIGIN_LIVE, record_entry, remove_moves
from gateway.routes.crm.records import ACTIVE_MEMBER_RULE, _recompute_lead_name
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import text

_log = get_logger("crm.imports")

#: The area of the Change history.
AREA = "import"
#: The rows of one transaction.
BATCH = 200
#: The rows that a plan shows, and the problems and the duplicates that it lists.
PREVIEW_ROWS = 5
LISTED = 50
#: A run whose writer gave no sign of life for this long is paused.
STALE_SECONDS = 20
#: A draft that nobody started goes after a week. So does the wait for a run that
#: stands still: it ends, with what it made. The rows of a file, which an Undo
#: needs, go after 30 days.
DRAFT_DAYS = 7
ROW_DAYS = 30
#: A run that stands still for longer is not started again by itself.
RESUME_HOURS = 24

_ADMIN = [Depends(flags.require_crm_import), require_permission(ADMIN_PERMISSION)]
_NOUNS = {"leads": ("lead", "leads"), "deals": ("deal", "deals"),
          "contacts": ("person", "people"),
          "organizations": ("company", "companies")}


def _refuse(status: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=status, detail={"code": code, "message": message})


def _org() -> str | None:
    tenant = current_tenant()
    return str(tenant) if tenant else None


# ── The wire ────────────────────────────────────────────────────────────────


class FieldOut(BaseModel):
    key: str
    label: str


class ColumnOut(BaseModel):
    #: The heading of the file.
    heading: str
    #: The field that it goes to, or None when it is left out.
    field: str | None
    #: The first values of the column.
    samples: list[str]


class QuestionOut(BaseModel):
    kind: Literal["dates", "numbers"]
    examples: list[str]
    answer: str | None
    by: str | None


class RowOut(BaseModel):
    n: int
    outcome: Literal["new", "match", "bad"]
    name: str
    #: Why it is a duplicate, or why it is left out.
    why: str | None = None
    #: The values of the row, in the order of ``PlanOut.shown``.
    cells: list[str] = Field(default_factory=list)


class PlanOut(BaseModel):
    fields: list[FieldOut]
    columns: list[ColumnOut]
    questions: list[QuestionOut]
    #: The names of the columns of ``preview``.
    shown: list[str]
    preview: list[RowOut]
    #: The currencies that the numbers of the file name.
    currencies: list[str] = Field(default_factory=list)
    #: ``new``, ``match``, ``in_file`` (a part of ``match``), ``bad``, ``noted``
    #: and ``companies`` (new companies that the people bring).
    counts: dict[str, int]
    matches: list[RowOut]
    problems: list[RowOut]
    #: The file was imported before, at this time.
    before: str | None = None
    #: Why the import cannot start, or None.
    blocked: str | None = None


class ImportOut(BaseModel):
    id: str
    entity: str
    file_name: str
    #: ``draft``, ``running``, ``done`` or ``undone``.
    state: str
    #: True while ``running`` and no writer works on it.
    paused: bool = False
    sheet: str | None = None
    sheets: list[str] = Field(default_factory=list)
    encoding: str | None = None
    on_match: Literal["skip", "update"]
    #: The tag of each record that it adds or updates (CRX 6e).
    tag_id: str | None = None
    total: int
    done: int
    counts: dict[str, int]
    created_by: str
    created_at: str
    finished_at: str | None = None
    #: The row of the Change history whose Undo takes the import back.
    change_id: str | None = None
    #: The Undo works now: the import ended, and its rows are still here.
    can_undo: bool = False
    #: The rows of the file are still here, so the report can say something.
    has_rows: bool = False
    plan: PlanOut | None = None


class ImportsOut(BaseModel):
    imports: list[ImportOut]


class ImportPatch(BaseModel):
    """The body of ``PATCH /crm/imports/{id}``."""

    model_config = ConfigDict(extra="forbid")

    #: The field of each column, in the order of the file.
    mapping: list[str | None] | None = Field(default=None, max_length=table_file.MAX_COLUMNS)
    date_order: Literal["dmy", "mdy"] | None = None
    number_style: Literal["point", "comma"] | None = None
    on_match: Literal["skip", "update"] | None = None
    #: CRX 6e: the tag of each record that it adds or updates. Empty for none.
    tag_id: str | None = Field(default=None, max_length=60)


# ── The store ───────────────────────────────────────────────────────────────

_RUN_COLUMNS = (
    "id, entity, file_name, file_sha, sheet, sheets, encoding, headers, mapping, "
    "date_order, number_style, on_match, state, total, done, counts, created_by, created_at, "
    "started_at, finished_at, change_id, kind, tag_id, "
    f"(state = 'running' AND beat_at < now() - interval '{STALE_SECONDS} seconds') AS paused, "
    f"(state = 'done' AND finished_at > now() - interval '{ROW_DAYS} days') AS fresh"
)
_RUN_SQL = (
    f"SELECT {_RUN_COLUMNS} FROM crm_import_runs "
    "WHERE organization_id = CAST(:org AS uuid) AND id = CAST(:id AS uuid)"
)
_LIST_SQL = (
    f"SELECT {_RUN_COLUMNS} FROM crm_import_runs WHERE organization_id = CAST(:org AS uuid) "
    "AND kind = 'file' ORDER BY created_at DESC, id LIMIT 20"
)
_INSERT_RUN_SQL = (
    "INSERT INTO crm_import_runs (organization_id, id, entity, file_name, file_sha, sheet, "
    "sheets, encoding, headers, mapping, total, created_by) VALUES (CAST(:org AS uuid), "
    "CAST(:id AS uuid), :entity, :file_name, :file_sha, :sheet, CAST(:sheets AS jsonb), "
    ":encoding, CAST(:headers AS jsonb), CAST(:mapping AS jsonb), :total, :who)"
)
_INSERT_ROWS_SQL = (
    "INSERT INTO crm_import_rows (organization_id, run_id, n, cells) "
    "SELECT CAST(:org AS uuid), CAST(:id AS uuid), (r->>'n')::int, r->'c' "
    "FROM jsonb_array_elements(CAST(:rows AS jsonb)) AS r"
)
_ROWS_SQL = (
    "SELECT n, cells, outcome, note FROM crm_import_rows WHERE organization_id = "
    "CAST(:org AS uuid) AND run_id = CAST(:id AS uuid) ORDER BY n"
)
_NEXT_SQL = (
    "SELECT n, cells FROM crm_import_rows WHERE organization_id = CAST(:org AS uuid) "
    "AND run_id = CAST(:id AS uuid) AND outcome IS NULL ORDER BY n LIMIT :limit"
)
_SAVE_ROWS_SQL = (
    "UPDATE crm_import_rows AS t SET outcome = r->>'o', note = r->>'t', "
    # A row that wrote nothing holds NULL, and not the null of JSON.
    "writes = NULLIF(r->'w', 'null'::jsonb) "
    "FROM jsonb_array_elements(CAST(:rows AS jsonb)) AS r WHERE t.organization_id = "
    "CAST(:org AS uuid) AND t.run_id = CAST(:id AS uuid) AND t.n = (r->>'n')::int"
)
_BEAT_SQL = (
    "UPDATE crm_import_runs SET done = done + :n, beat_at = now() "
    "WHERE organization_id = CAST(:org AS uuid) AND id = CAST(:id AS uuid)"
)
_COUNTS_SQL = (
    "SELECT outcome, count(*) AS n, count(note) FILTER (WHERE outcome IN ('made', 'changed')) "
    "AS noted FROM crm_import_rows WHERE organization_id = CAST(:org AS uuid) "
    "AND run_id = CAST(:id AS uuid) AND outcome IS NOT NULL GROUP BY outcome"
)
_FINISH_SQL = (
    "UPDATE crm_import_runs SET state = 'done', finished_at = now(), "
    "counts = CAST(:counts AS jsonb), change_id = CAST(:change AS uuid) "
    "WHERE organization_id = CAST(:org AS uuid) AND id = CAST(:id AS uuid)"
)
#: The cells of a row that came in whole go at the end. The other ones stay for
#: the report.
_FORGET_SQL = (
    "UPDATE crm_import_rows SET cells = NULL WHERE organization_id = CAST(:org AS uuid) "
    "AND run_id = CAST(:id AS uuid) AND outcome IN ('made', 'changed') AND note IS NULL"
)
_SWEEP_SQL = (
    f"DELETE FROM crm_import_runs WHERE organization_id = CAST(:org AS uuid) "
    f"AND state = 'draft' AND created_at < now() - interval '{DRAFT_DAYS} days'",
    # The cells, the reasons and the old values all hold personal data.
    "DELETE FROM crm_import_rows AS t USING crm_import_runs AS r "
    "WHERE t.organization_id = CAST(:org AS uuid) AND r.organization_id = t.organization_id "
    f"AND r.id = t.run_id AND r.finished_at < now() - interval '{ROW_DAYS} days'",
)
#: A file waits for a week, because its card shows "Continue". No screen shows a
#: bulk edit that paused, so it ends after a day, and then it has its Undo.
_STUCK_SQL = (
    "SELECT id FROM crm_import_runs WHERE organization_id = CAST(:org AS uuid) "
    "AND state = 'running' AND COALESCE(beat_at, started_at, created_at) < now() - "
    f"CASE WHEN kind = 'bulk' THEN interval '{RESUME_HOURS} hours' "
    f"ELSE interval '{DRAFT_DAYS} days' END"
)
_LOST_SQL = (
    "SELECT id FROM crm_import_runs WHERE organization_id = CAST(:org AS uuid) "
    f"AND state = 'running' AND beat_at < now() - interval '{STALE_SECONDS} seconds' "
    f"AND beat_at > now() - interval '{RESUME_HOURS} hours' "
    "AND kind = ANY(CAST(:kinds AS text[]))"
)
#: One import of a company at a time, so each one sees what the other one made.
_TURN_SQL = "SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"
_BEFORE_SQL = (
    "SELECT max(finished_at) FROM crm_import_runs WHERE organization_id = CAST(:org AS uuid) "
    "AND entity = :entity AND file_sha = :sha AND state = 'done' AND id <> CAST(:id AS uuid)"
)


#: The two kinds of a run (``crm_import_runs.kind``). Both write in batches, with
#: the same job, the same turn and the same Undo.
FILE = "file"
BULK = "bulk"


def _kinds(org: str | None) -> list[str]:
    """The kinds of run that *org* may write now, each behind its own flag."""
    return [kind for kind, on in ((FILE, flags.import_allowed(org)),
                                  (BULK, flags.bulk_edit_allowed(org))) if on]


async def _run(db: Any, run_id: str, *, lock: bool = False, kind: str | None = FILE) -> Any:
    """One run, or 404. ``lock=True`` reads it FOR UPDATE. ``kind=None`` reads a
    run of any kind: a route names its own kind, so it never opens the other.

    ⚠️ ``lock=True`` holds the settings row first, as the start over does (task 7491). The
    start over deletes the rows of an import before the import, and a writer goes the other
    way. Without it, each can hold what the other wants (40P01)."""
    try:
        uuid.UUID(str(run_id))
    except ValueError:
        raise _refuse(404, "no_import", "There is no such import.") from None
    if lock:
        await is_mirror_mode(db, _org(), lock=True)
    row = (await db.execute(
        text(_RUN_SQL + (" FOR UPDATE" if lock else "")), {"org": _org(), "id": run_id},
    )).first()
    if row is None or (kind is not None and row.kind != kind):
        raise _refuse(404, "no_import", "There is no such import.")
    return row


def _out(run: Any, plan: PlanOut | None = None) -> ImportOut:
    return ImportOut(
        id=str(run.id), entity=run.entity, file_name=run.file_name, state=run.state,
        paused=bool(run.paused), sheet=run.sheet, sheets=from_jsonb(run.sheets) or [],
        encoding=run.encoding, on_match=run.on_match,
        tag_id=str(run.tag_id) if run.tag_id else None, total=run.total, done=run.done,
        counts=from_jsonb(run.counts) or {}, created_by=run.created_by,
        created_at=wire(run.created_at),
        finished_at=wire(run.finished_at) if run.finished_at else None,
        change_id=str(run.change_id) if run.change_id else None,
        can_undo=bool(run.fresh and run.change_id), has_rows=bool(run.fresh), plan=plan,
    )


# ── What a row is read against ──────────────────────────────────────────────


async def _fields(db: Any, entity: str) -> dict[str, ip.ImportField]:
    return ip.import_fields(entity, (await read_layout(db, entity)).fields)


async def _context(db: Any, run: Any) -> ip.Context:
    """The fields, the members and the statuses of now. A field that is gone
    since the admin picked it reads as a column that is left out."""
    fields = await _fields(db, run.entity)
    people = (await db.execute(text(
        f"SELECT lower(email) AS email, lower(btrim(display_name)) AS name FROM app_user "
        f"WHERE {ACTIVE_MEMBER_RULE}"))).fetchall()
    names: dict[str, str | None] = {}
    for p in people:
        if p.name:
            # Two members with one name: the file does not say which one.
            names[p.name] = None if p.name in names else p.email
    stages: dict[str, ip.Stage] = {}
    reasons: dict[str, str] = {}
    if run.entity == "leads":
        for s in (await db.execute(text(
                "SELECT id, name, type FROM crm_lead_statuses ORDER BY position, name"))):
            stages.setdefault(s.name.strip().lower(), ip.Stage(str(s.id), s.name, s.type))
        for r in (await db.execute(text("SELECT id, label FROM crm_lost_reasons"))):
            reasons.setdefault(r.label.strip().lower(), str(r.id))
    return ip.Context(
        entity=run.entity, fields=fields,
        mapping=[k if k in fields else None for k in from_jsonb(run.mapping)],
        headers=from_jsonb(run.headers), date_order=run.date_order,
        number_style=run.number_style, zone=await crm_zone(db, _org()),
        emails=frozenset(p.email for p in people), names=names, stages=stages,
        reasons=reasons,
    )


def _digits(column: str) -> str:
    return f"right(regexp_replace(COALESCE({column}, ''), '[^0-9]', '', 'g'), 10)"


def _folded(column: str) -> str:
    return rf"lower(regexp_replace(btrim(COALESCE({column}, '')), '\s+', ' ', 'g'))"


_PERSON_NAME = "concat_ws(' ', NULLIF(btrim(c.first_name), ''), NULLIF(btrim(c.last_name), ''))"
_KNOWN_LEADS_SQL = (
    "SELECT id, lead_name AS name, email, phone, mobile, organization_name AS company, "
    "concat_ws(' ', NULLIF(btrim(first_name), ''), NULLIF(btrim(last_name), '')) AS person "
    "FROM crm_leads WHERE converted_at IS NULL AND converted_deal_id IS NULL AND (lower(email) = ANY(CAST(:emails AS text[])) "
    f"OR {_digits('phone')} = ANY(CAST(:phones AS text[])) "
    f"OR {_digits('mobile')} = ANY(CAST(:phones AS text[])) "
    f"OR {_folded('lead_name')} = ANY(CAST(:names AS text[]))) ORDER BY created_at DESC, id DESC"
)
_KNOWN_CONTACTS_SQL = (
    f"SELECT c.id, {_PERSON_NAME} AS name, c.email, c.phone, c.mobile, o.name AS company, "
    "'' AS person "
    "FROM crm_contacts c LEFT JOIN crm_companies o ON o.id = c.company_id "
    "WHERE lower(c.email) = ANY(CAST(:emails AS text[])) "
    f"OR {_digits('c.phone')} = ANY(CAST(:phones AS text[])) "
    f"OR {_digits('c.mobile')} = ANY(CAST(:phones AS text[])) "
    f"OR {_folded(_PERSON_NAME)} = ANY(CAST(:names AS text[])) "
    "ORDER BY c.created_at DESC, c.id DESC"
)
_KNOWN_COMPANIES_SQL = (
    "SELECT id, name, website FROM crm_companies "
    f"WHERE {_folded('name')} = ANY(CAST(:names AS text[])) "
    "OR EXISTS (SELECT 1 FROM unnest(CAST(:sites AS text[])) AS s "
    "WHERE strpos(lower(COALESCE(website, '')), s) > 0) ORDER BY created_at, id"
)


async def _index(db: Any, entity: str, rows: Iterable[ip.Row]) -> ip.Index:
    """The records that *rows* can repeat, each one read now."""
    probes = [ip.known_of(entity, r, "") for r in rows]
    index = ip.Index(entity)
    args = {"emails": sorted({p.email for p in probes if p.email}),
            "phones": sorted({k for p in probes for k in p.phones}),
            "names": sorted({ip.fold(p.name) for p in probes if p.name})}
    if entity == "organizations":
        sites = sorted({p.site for p in probes if p.site})
        for r in (await db.execute(text(_KNOWN_COMPANIES_SQL),
                                   {"names": args["names"], "sites": sites})):
            index.add(ip.Known("organizations", str(r.id), r.name, site=ip.site(r.website)))
        return index
    reads = [("contacts", _KNOWN_CONTACTS_SQL)]
    if entity == "leads":
        reads.insert(0, ("leads", _KNOWN_LEADS_SQL))
    for kind, sql in reads:
        for r in (await db.execute(text(sql), args)):
            keys = (ip.phone_key(r.phone), ip.phone_key(r.mobile))
            index.add(ip.Known(
                kind, str(r.id), r.name or r.email or "", (r.email or "").strip().lower(),
                tuple(k for k in keys if len(k) >= ip.PHONE_KEY_MIN), ip.fold(r.company),
                person=r.person))
    return index


async def _companies(db: Any, names: Iterable[str | None]) -> dict[str, str]:
    """The id of each company of *names*, by its folded name. The oldest wins."""
    wanted = sorted({ip.fold(n) for n in names if n})
    out: dict[str, str] = {}
    if wanted:
        for r in (await db.execute(text(_KNOWN_COMPANIES_SQL), {"names": wanted, "sites": []})):
            out.setdefault(ip.fold(r.name), str(r.id))
    return out


# ── The plan ────────────────────────────────────────────────────────────────


@dataclass
class _Planned:
    rows: list[tuple[ip.Row, str, str | None]] = field(default_factory=list)
    in_file: int = 0


def _outcomes(ctx: ip.Context, rows: Sequence[ip.Row], index: ip.Index) -> _Planned:
    """The outcome of each row: ``new``, ``match`` or ``bad``, and why."""
    out = _Planned()
    for row in rows:
        hit = None if row.problems else index.find(row)
        if row.problems:
            out.rows.append((row, "bad", " ".join(row.problems)))
        elif hit is not None:
            out.in_file += hit[0].row is not None
            out.rows.append((row, "match", ip.match_words(*hit)))
        elif row.missing:
            out.rows.append((row, "bad", " ".join(row.missing)))
        else:
            index.add(ip.known_of(ctx.entity, row, ""))
            out.rows.append((row, "new", None))
    return out


def _shown(value: Any) -> str:
    if isinstance(value, bool):
        return "Yes" if value else "No"
    if isinstance(value, list):
        return ", ".join(map(str, value))
    return str(value)[:120]


def _preview_cell(row: ip.Row, key: str, ctx: ip.Context) -> str:
    if key == ip.FULL_NAME:
        return ip.display_name(ctx.entity, row)
    if key == "company_id":
        return row.company or ""
    if key.startswith(ip.CUSTOM):
        value = row.custom.get(key.removeprefix(ip.CUSTOM))
    else:
        value = row.values.get(key)
    if value is None:
        return ""
    if key == "status_id":
        return next((s.name for s in ctx.stages.values() if s.id == value), "")
    if key == "lost_reason_id":
        return next((n for n, i in ctx.reasons.items() if i == value), "")
    return _shown(value)


async def _plan(db: Any, run: Any) -> PlanOut:
    """What the import would do now. It reads, and it writes nothing."""
    org, ctx = _org(), await _context(db, run)
    stored = (await db.execute(text(_ROWS_SQL), {"org": org, "id": str(run.id)})).fetchall()
    cells = [(r.n, from_jsonb(r.cells) or []) for r in stored]
    asked = await asyncio.to_thread(ip.questions, ctx, [c for _, c in cells])
    read = ip.with_answers(ctx, asked)
    rows = await asyncio.to_thread(lambda: [ip.plan_row(n, c, read) for n, c in cells])
    index = await _index(db, run.entity, rows)
    marks = await asyncio.to_thread(ip.money_marks, ctx, [c for _, c in cells])
    planned = await asyncio.to_thread(_outcomes, read, rows, index)
    new = [r for r, what, _ in planned.rows if what == "new"]
    known = await _companies(db, (r.company for r in new))
    counts = {
        "new": len(new), "match": sum(w == "match" for _, w, _ in planned.rows),
        "in_file": planned.in_file, "bad": sum(w == "bad" for _, w, _ in planned.rows),
        "noted": sum(bool(r.notes) for r, w, _ in planned.rows if w == "new"),
        "companies": len({ip.fold(r.company) for r in new if r.company} - known.keys()),
    }
    used = [k for k in ctx.mapping if k is not None]

    def listed(what: str) -> list[RowOut]:
        return [RowOut(n=r.n, outcome=w, name=ip.display_name(run.entity, r), why=why)
                for r, w, why in planned.rows if w == what][:LISTED]

    blocked = None
    if not used:
        blocked = "Pick a field for one column at least."
    elif any(q.answer is None for q in asked):
        blocked = "Answer the question about your file first."
    elif not counts["new"] and not (run.on_match == "update" and counts["match"]):
        blocked = "No row of this file would make a new record."
    before = (await db.execute(text(_BEFORE_SQL), {
        "org": org, "id": str(run.id), "entity": run.entity, "sha": run.file_sha})).scalar()
    return PlanOut(
        fields=[FieldOut(key=f.key, label=f.label) for f in ctx.fields.values()],
        columns=[ColumnOut(heading=h, field=k, samples=[
            ip.cell_text(c[i])[:80] for _, c in cells[:50] if i < len(c) and c[i] != ""][:3])
            for i, (h, k) in enumerate(zip(ctx.headers, ctx.mapping, strict=True))],
        questions=[QuestionOut(**asdict(q)) for q in asked],
        shown=[ctx.fields[k].label for k in used],
        preview=[RowOut(n=r.n, outcome=w, name=ip.display_name(run.entity, r), why=why,
                        cells=[_preview_cell(r, k, read) for k in used])
                 for r, w, why in planned.rows[:PREVIEW_ROWS]],
        currencies=marks, counts=counts, matches=listed("match"), problems=listed("bad"),
        before=wire(before) if before else None, blocked=blocked,
    )


# ── The write ───────────────────────────────────────────────────────────────


@dataclass
class _Batch:
    """What every row of one batch shares."""

    run: Any
    ctx: ip.Context
    entity: Entity
    index: ip.Index
    companies: dict[str, str]
    status_id: str | None
    #: The id of the tag of each record, or None.
    tag: str | None = None
    #: The id and the ``updated_at`` of each record that one row wrote.
    writes: list[dict[str, Any]] = field(default_factory=list)


def _mark(kind: str, row: Any, act: str, **more: Any) -> dict[str, Any]:
    return {"e": kind, "id": str(row.id), "a": act, "at": wire(row.updated_at), **more}


async def _company_id(db: Any, b: _Batch, name: str, owner: str) -> str:
    """The company of a person: the one with that name, or a new one."""
    key = ip.fold(name)
    if key not in b.companies:
        made = await insert_row(db, ORGANIZATIONS.table, {
            "name": name[:200].strip(), "source": "import", "owner_email": owner})
        b.writes.append(_mark("organizations", made, "made"))
        b.companies[key] = str(made.id)
    return b.companies[key]


def _defaults(b: _Batch, row: ip.Row) -> dict[str, Any]:
    out = {f.key.removeprefix(ip.CUSTOM): f.default for f in b.ctx.fields.values()
           if f.key.startswith(ip.CUSTOM) and f.default is not None}
    return {**out, **row.custom}


async def _make(db: Any, b: _Batch, row: ip.Row) -> None:
    """One new record. ``insert_row`` checks the mode, and no event goes out."""
    values = {**row.values, "source": "import"}
    values.setdefault("owner_email", b.run.created_by)
    if b.entity is LEADS:
        values["lead_name"] = lead_name(values)
        values.setdefault("status_id", b.status_id)
    elif b.entity is CONTACTS:
        if not values.get("first_name"):
            values["first_name"] = (values.pop("last_name", None)
                                    or ip.display_name("contacts", row))
        if row.company:
            values["company_id"] = await _company_id(db, b, row.company, values["owner_email"])
    custom = _defaults(b, row)
    if custom:
        values["custom"] = custom
    made = await insert_row(db, b.entity.table, values)
    if b.entity.slug in ENTITY_TYPES:
        # CRX 4a, note B9: an import is a live entry, of today.
        await record_entry(db, b.entity, made, actor=b.run.created_by, origin=ORIGIN_LIVE)
    b.writes.append(_mark(b.entity.slug, made, "made"))
    b.index.add(ip.Known(
        b.entity.slug, str(made.id), ip.display_name(b.entity.slug, row), row.email, row.phones,
        ip.fold(row.company or row.values.get("organization_name")),
        ip.site(row.values.get("website"))))


def _same(old: Any, new: Any) -> bool:
    if isinstance(old, int | float) and isinstance(new, int | float):
        return float(old) == float(new)
    return ip.fold(old) == ip.fold(new)


async def _change(db: Any, b: _Batch, row: ip.Row, hit: ip.Known) -> bool:
    """Put the values of the row on the record that it repeats. False when the
    record holds them already. An empty cell clears nothing, and no stage moves."""
    record = await load_row(db, b.entity.table, hit.id, lock=True)
    if record is None:
        raise ValueError("the record went")
    old = row_to_dict(record, b.entity.model)
    values = {k: v for k, v in row.values.items() if k not in ("status_id", "lost_reason_id")}
    if b.entity is CONTACTS and row.company and not old.get("company_id"):
        values["company_id"] = await _company_id(db, b, row.company, b.run.created_by)
    if b.entity is LEADS:
        _recompute_lead_name(record, values)
    values = {k: v for k, v in values.items() if not _same(old.get(k), v)}
    kept = old.get("custom") or {}
    custom = {k: v for k, v in row.custom.items() if kept.get(k) != v}
    if not values and not custom:
        return False
    sent: dict[str, Any] = dict(values)
    if custom:
        sent["custom"] = CustomMerge(put=custom, drop=())
    new = await update_row(db, b.entity.table, hit.id, sent)
    b.writes.append(_mark(
        b.entity.slug, new, "changed", was=wire(record.updated_at), before={k: wire(old.get(k)) for k in values},
        after={k: wire(getattr(new, k)) for k in values},
        custom_before={k: kept[k] for k in custom if k in kept}, custom_after=custom))
    return True


async def _write_row(db: Any, b: _Batch, row: ip.Row) -> tuple[str, str | None]:
    """``(outcome, note)`` of one row."""
    note = " ".join(row.notes) or None
    if row.problems:
        return "bad", " ".join(row.problems)
    hit = b.index.find(row)
    if hit is None:
        if row.missing:
            return "bad", " ".join(row.missing)
        await _make(db, b, row)
        if b.tag:
            await tags.put(db, b.entity.slug, b.writes[-1]["id"], b.tag)
        return "made", note
    if b.run.on_match == "update" and hit[0].kind == b.entity.slug:
        changed = await _change(db, b, row, hit[0])
        tagged, full = await _tag_known(db, b, hit[0].id) if b.tag else (False, None)
        if changed or tagged:
            return "changed", " ".join(n for n in (note, full) if n) or None
        return "skipped", f"{ip.match_words(*hit)}, which holds the same values."
    return "skipped", f"{ip.match_words(*hit)}."


async def _tag_known(db: Any, b: _Batch, record_id: str) -> tuple[bool, str | None]:
    """Put the tag of the import on a record that was here: ``(new, note)``. The
    mark lets the Undo take it off."""
    record = await load_row(db, b.entity.table, record_id, lock=True)
    done = await tags.put(db, b.entity.slug, record_id, b.tag)
    if done == "put":
        b.writes.append(_mark(b.entity.slug, record, "tagged", tag=b.tag))
    return done == "put", "The record has no place for one more tag." if done == "full" else None


#: The runs that this process said it holds back, such as in Mirror mode.
_HELD: set[str] = set()


async def _may_go_on(org: str, run_id: str) -> bool:
    """False while a bulk edit waits: its admin or its new owner lost the right
    (``bulk_edit.held_back``). It reads before the batch opens its transaction."""
    from gateway.routes.crm import bulk_edit

    async with _tenant_session(org) as db:
        run = await _run(db, run_id, kind=None)
        if run.state != "running" or run.kind != BULK:
            return True
        why = await bulk_edit.held_back(db, run)
    # It opens its own session, so the one above is closed first.
    if why is None and not await bulk_edit.is_admin(org, run.created_by):
        why = "admin"
    if why is None:
        return True
    if run_id not in _HELD:
        _HELD.add(run_id)
        _log.info("crm.bulk_edit.held", run_id=run_id, why=why)
    return False


async def write_batch(org: str, run_id: str) -> bool:
    """Write the next :data:`BATCH` rows of an import, in one transaction. True
    while rows are left. False when the import ended, or stopped."""
    if not await _may_go_on(org, run_id):
        return False
    async with _tenant_session(org) as db:
        run = await _run(db, run_id, lock=True, kind=None)
        if run.state != "running" or run.kind not in _kinds(org):
            return False
        if await is_mirror_mode(db, org, lock=True):
            # The job asks each minute. One line says it, and not one a minute.
            if run_id not in _HELD:
                _HELD.add(run_id)
                _log.info("crm.import.held_by_mirror", run_id=run_id)
            return False
        _HELD.discard(run_id)
        await db.execute(text(_TURN_SQL), {"key": f"crm:import:{org}"})
        args = {"org": org, "id": run_id}
        found = (await db.execute(text(_NEXT_SQL), {**args, "limit": BATCH})).fetchall()
        if not found:
            await _finish(db, run)
            return False
        if run.kind == BULK:
            from gateway.routes.crm import bulk_edit

            saved = await bulk_edit.write_rows(db, run, found)
            await db.execute(text(_SAVE_ROWS_SQL), {**args, "rows": json.dumps(saved)})
            await db.execute(text(_BEAT_SQL), {**args, "n": len(found)})
            return True
        ctx = await _context(db, run)
        rows = [ip.plan_row(r.n, from_jsonb(r.cells) or [], ctx) for r in found]
        entity = ENTITIES[run.entity]
        status = await load_default_status(db, "crm_lead_statuses") if entity is LEADS else None
        b = _Batch(run=run, ctx=ctx, entity=entity, index=await _index(db, run.entity, rows),
                   companies=await _companies(db, (r.company for r in rows)),
                   status_id=str(status.id) if status is not None else None,
                   tag=str(run.tag_id) if await tags.live(db, run.tag_id, hold=True) else None)
        saved = []
        for row in rows:
            b.writes = []
            known = dict(b.companies)
            try:
                async with savepoint(db):
                    outcome, note = await _write_row(db, b, row)
            except Exception as exc:  # one row never loses the batch
                _log.warning("crm.import.row_failed", run_id=run_id, row=row.n,
                             error_class=type(exc).__name__)
                # The savepoint rolled back, so a company that the row made is gone.
                b.companies, b.writes = known, []
                outcome, note = "bad", "The CRM could not save this row. Check its values."
            saved.append({"n": row.n, "o": outcome, "t": note, "w": b.writes or None})
        await db.execute(text(_SAVE_ROWS_SQL), {**args, "rows": json.dumps(saved)})
        await db.execute(text(_BEAT_SQL), {**args, "n": len(rows)})
        return True


async def _counts(db: Any, run: Any) -> dict[str, int]:
    out = {"made": 0, "changed": 0, "skipped": 0, "bad": 0, "noted": 0}
    for r in (await db.execute(text(_COUNTS_SQL), {"org": _org(), "id": str(run.id)})):
        out[r.outcome] = r.n
        out["noted"] += r.noted
    return out


def _number(count: int, entity: str) -> str:
    one, many = _NOUNS[entity]
    return f"{count:,} {one if count == 1 else many}"


async def _finish(db: Any, run: Any) -> None:
    """The end of an import: its counts, and its row of the Change history."""
    counts = await _counts(db, run)
    if run.kind == BULK:
        area, what = "bulk_edit", (
            f"Bulk edit of {_number(counts['changed'], run.entity)}: {run.file_name}")
    else:
        parts = [f"{_number(counts['made'], run.entity)} added"]
        if counts["changed"]:
            parts.append(f"{counts['changed']:,} updated")
        area, what = AREA, f"Import of {quoted(run.file_name)}: {', '.join(parts)}"
    change = await log_change(
        # The admin who started it. A batch runs with no request.
        db, SimpleNamespace(email=run.created_by),
        Change(area, change_log.CREATE, what,
               change_log.COMPANY, str(run.id), after={"entity": run.entity, **counts},
               reversible=bool(counts["made"] or counts["changed"])))
    args = {"org": _org(), "id": str(run.id)}
    await db.execute(text(_FINISH_SQL), {**args, "counts": json.dumps(counts), "change": change})
    await db.execute(text(_FORGET_SQL), args)


#: The imports that this process writes now.
_WRITING: dict[str, asyncio.Task[None]] = {}


async def _drive(org: str, run_id: str) -> None:
    """Every batch of one import. A failure leaves it paused, and "Continue"
    goes on from the next row. ``org`` is the one of the caller that started it."""
    token = bind_tenant(org)
    try:
        while await write_batch(org, run_id):
            pass
    except Exception as exc:
        _log.warning("crm.import.paused", run_id=run_id, error_class=type(exc).__name__)
    finally:
        release_tenant(token)


async def _end_stuck(org: str) -> None:
    """End each run that stands still for too long, with what it made. Each run has its
    own transaction, so one that fails stops no other one, and no clean-up."""
    async with _tenant_session(org) as db:
        stuck = [str(r.id) for r in await db.execute(text(_STUCK_SQL), {"org": org})]
    for run_id in stuck:
        try:
            async with _tenant_session(org) as db:
                run = await _run(db, run_id, lock=True, kind=None)
                if run.state == "running":
                    await _finish(db, run)
        except Exception as exc:
            _log.warning("crm.imports.end_failed", run_id=run_id,
                         error_class=type(exc).__name__)


async def clean_up(org: str) -> None:
    """End each run that stands still for a week, and delete the rows that are
    too old. ``import_job.py`` calls it each day for each company, dark ones too,
    because the rows are personal data."""
    await _end_stuck(org)
    async with _tenant_session(org) as db:
        # The settings row first, as in `_run`.
        await is_mirror_mode(db, org, lock=True)
        for sql in _SWEEP_SQL:
            await db.execute(text(sql), {"org": org})


async def resume_lost(org: str) -> int:
    """Go on with each run of *org* whose writer is gone, as after a restart."""
    await _end_stuck(org)
    async with _tenant_session(org) as db:
        lost = [str(r.id) for r in (await db.execute(text(_LOST_SQL), {"org": org, "kinds": _kinds(org)}))]
    for run_id in lost:
        _spawn(org, run_id)
    return len(lost)


def _spawn(org: str, run_id: str) -> None:
    if run_id in _WRITING:
        return
    task = asyncio.get_running_loop().create_task(_drive(org, run_id), name="crm-import")
    _WRITING[run_id] = task
    task.add_done_callback(lambda _t: _WRITING.pop(run_id, None))


# ── The Undo ────────────────────────────────────────────────────────────────

_WRITES_SQL = (
    "SELECT writes FROM crm_import_rows WHERE organization_id = CAST(:org AS uuid) "
    "AND run_id = CAST(:id AS uuid) AND writes IS NOT NULL ORDER BY n"
)
#: The records that something else points to, so an Undo keeps them. ``:ids`` are
#: the records of one type that the import made.
_HELD_SQL: dict[str, str] = {
    "leads": (
        "SELECT id FROM crm_leads WHERE id = ANY(CAST(:ids AS uuid[])) AND (converted_at IS NOT "
        "NULL OR converted_deal_id IS NOT NULL) "
        "UNION SELECT lead_id FROM crm_deals WHERE lead_id = ANY(CAST(:ids AS uuid[])) "
        "UNION SELECT lead_id FROM crm_activities WHERE lead_id = ANY(CAST(:ids AS uuid[])) "
        "UNION SELECT record_id FROM crm_form_submissions WHERE record_kind = 'lead' "
        "AND record_id = ANY(CAST(:ids AS uuid[]))"
    ),
    "contacts": (
        "SELECT contact_id AS id FROM crm_deal_contacts WHERE contact_id = "
        "ANY(CAST(:ids AS uuid[])) "
        "UNION SELECT converted_contact_id FROM crm_leads WHERE converted_contact_id = "
        "ANY(CAST(:ids AS uuid[])) "
        "UNION SELECT contact_id FROM crm_activities WHERE contact_id = ANY(CAST(:ids AS uuid[])) "
        "UNION SELECT record_id FROM crm_form_submissions WHERE record_kind = 'contact' "
        "AND record_id = ANY(CAST(:ids AS uuid[]))"
    ),
    "organizations": (
        "SELECT company_id AS id FROM crm_contacts WHERE company_id = ANY(CAST(:ids AS uuid[])) "
        "UNION SELECT company_id FROM crm_deals WHERE company_id = ANY(CAST(:ids AS uuid[])) "
        "UNION SELECT converted_organization_id FROM crm_leads WHERE converted_organization_id = "
        "ANY(CAST(:ids AS uuid[])) "
        "UNION SELECT company_id FROM crm_activities WHERE company_id = ANY(CAST(:ids AS uuid[]))"
    ),
}


_POINTING_SQL = (
    "SELECT run_id, n, writes FROM crm_import_rows WHERE organization_id = CAST(:org AS uuid) "
    "AND run_id <> CAST(:id AS uuid) AND EXISTS (SELECT 1 FROM jsonb_array_elements("
    # An error here is an Undo that fails, so a value that is no list reads as none.
    "CASE WHEN jsonb_typeof(writes) = 'array' THEN writes ELSE '[]'::jsonb END) AS w "
    "WHERE w->>'id' = ANY(CAST(:ids AS text[])))"
)
_RESTAMP_SQL = (
    "UPDATE crm_import_rows AS t SET writes = r->'w' FROM jsonb_array_elements("
    "CAST(:rows AS jsonb)) AS r WHERE t.organization_id = CAST(:org AS uuid) "
    "AND t.run_id = (r->>'id')::uuid AND t.n = (r->>'n')::int"
)


async def _restamp(db: Any, run: Any, stamps: Mapping[tuple[str, str], str]) -> None:
    """Tell the earlier imports that a record looks again as they left it.

    *stamps* is ``(record, its time before this import) -> its time now``. With
    no line here, the Undo of an earlier import reads the new time as the work of
    a person, and it keeps a record that nobody touched."""
    if not stamps:
        return
    args = {"org": _org(), "id": str(run.id), "ids": sorted({i for i, _ in stamps})}
    rows = []
    for r in (await db.execute(text(_POINTING_SQL), args)):
        writes = from_jsonb(r.writes)
        for w in writes:
            w["at"] = stamps.get((w["id"], w["at"]), w["at"])
        rows.append({"id": str(r.run_id), "n": r.n, "w": writes})
    if rows:
        await db.execute(text(_RESTAMP_SQL), {"org": _org(), "rows": json.dumps(rows)})


async def _put_back(db: Any, writes: Sequence[Mapping[str, Any]],
                    made: Mapping[tuple[str, str], str], last: Mapping[tuple[str, str], str],
                    ) -> tuple[int, int, dict[tuple[str, str], str]]:
    """Put the old values back, the newest change first. ``(back, kept, stamps)``:
    two counts of records, and :func:`_restamp` for each one that looks as before.
    A value that changed since the import stays."""
    back: set[str] = set()
    kept: set[str] = set()
    touched: set[str] = set()
    ends: dict[str, tuple[str, str]] = {}
    for w in reversed(writes):
        entity = ENTITIES[w["e"]]
        if w["a"] != "changed" or (w["e"], w["id"]) in made:
            continue
        record = await load_row(db, entity.table, w["id"], lock=True)
        if record is None:
            continue
        if w["id"] not in ends and wire(record.updated_at) != last[(w["e"], w["id"])]:
            touched.add(w["id"])
        ends[w["id"]] = (w["was"], wire(record.updated_at))
        values = {k: v for k, v in w["before"].items()
                  if wire(getattr(record, k)) == w["after"][k]}
        stored = from_jsonb(record.custom) or {}
        mine = [k for k, v in w["custom_after"].items() if stored.get(k) == v]
        old = w["custom_before"]
        if len(values) < len(w["before"]) or len(mine) < len(w["custom_after"]):
            kept.add(w["id"])
        sent: dict[str, Any] = dict(values)
        if mine:
            sent["custom"] = CustomMerge(put={k: old[k] for k in mine if k in old},
                                         drop=tuple(k for k in mine if k not in old))
        if sent:
            new = await update_row(db, entity.table, w["id"], sent)
            ends[w["id"]] = (w["was"], wire(new.updated_at))
            back.add(w["id"])
    stamps = {(i, was): now for i, (was, now) in ends.items() if i not in kept | touched}
    return len(back), len(kept), stamps


async def _take_out(db: Any, made: Mapping[tuple[str, str], str],
                    tag: str | None = None) -> tuple[int, int]:
    """Delete the records that the import made. ``(out, kept)``: a record that
    changed since, that a person gave a tag other than the *tag* of the import, or
    that something points to, stays. A company goes after the
    people of it."""
    out = kept = 0
    for slug in ("leads", "contacts", "organizations"):
        ids = [i for (e, i) in made if e == slug]
        if not ids:
            continue
        table = ENTITIES[slug].table
        now = {str(r.id): wire(r.updated_at) for r in (await db.execute(text(
            f"SELECT id, updated_at FROM {table} WHERE id = ANY(CAST(:ids AS uuid[])) "
            "FOR UPDATE"), {"ids": ids}))}
        held = {str(r.id) for r in (await db.execute(text(_HELD_SQL[slug]), {"ids": ids}))}
        held |= await tags.with_other_tag(db, slug, ids, tag)
        going = [i for i in ids if now.get(i) == made[(slug, i)] and i not in held]
        kept += len(now) - len(going)
        if not going:
            continue
        # In Mirror mode Zoho owns the records. This holds the mode to the commit.
        await assert_writable(db, _org(), ENTITIES[slug], creating=True)
        await remove_moves(db, ENTITIES[slug], going)
        await tags.forget(db, slug, going)
        # `quotes` reads the prices, and `prices` imports this module.
        from gateway.routes.crm import quotes

        await quotes.forget(db, slug, going)
        await db.execute(text(f"DELETE FROM {table} WHERE id = ANY(CAST(:ids AS uuid[]))"),
                         {"ids": going})
        out += len(going)
    return out, kept


@change_log.undoes(AREA, "bulk_edit")
async def _undo_import(db: Any, user: Any, logged: Logged) -> None:
    """Take an import or a bulk edit back. See the module doc."""
    run = await _run(db, str(logged.entity_id or ""), lock=True, kind=None)
    if run.state != "done":
        raise change_log.changed_since()
    if not run.fresh:
        raise _refuse(409, "too_old", f"{'A bulk edit' if run.kind == BULK else 'An import'} "
                                      f"can be taken back for {ROW_DAYS} days.")
    await refuse_in_mirror_mode(
        db, "mirror_mode_import",
        _MIRROR if run.kind == FILE else "Your CRM shows a copy of Zoho. Change the records there.")
    # In turn with the imports, before any record lock. The two would else wait
    # for each other, and a batch would name a good row as bad.
    await db.execute(text(_TURN_SQL), {"key": f"crm:import:{_org()}"})
    args = {"org": _org(), "id": str(run.id)}
    writes = [w for r in (await db.execute(text(_WRITES_SQL), args))
              for w in from_jsonb(r.writes) or []]
    # The last thing that the import did to a record says what it looks like untouched.
    last = {(w["e"], w["id"]): w["at"] for w in writes}
    made = {k: last[k] for w in writes if w["a"] == "made" for k in [(w["e"], w["id"])]}
    back, kept_values, stamps = await _put_back(db, writes, made, last)
    await _restamp(db, run, stamps)
    untagged, kept_tags = await tags.undo_marks(db, writes, made)
    out, kept = await _take_out(db, made, str(run.tag_id) if run.tag_id else None)
    if run.kind == BULK:
        back, kept_values = back + untagged, kept_values + kept_tags
    counts = {**(from_jsonb(run.counts) or {}), "out": out, "back": back,
              "kept": kept + kept_values}
    said = f"{out:,} taken out" + (f", {back:,} put back" if back else "")
    what = f"the import of {quoted(run.file_name)}"
    if run.kind == BULK:
        said, what = f"{back:,} put back", f"the bulk edit {quoted(run.file_name)}"
        # A record that somebody deleted since is named too, and never left out in silence.
        ids = sorted({w["id"] for w in writes})
        counts["gone"] = len(ids) - int((await db.execute(text(
            f"SELECT count(*) FROM {ENTITIES[run.entity].table} "
            "WHERE id = ANY(CAST(:ids AS uuid[]))"), {"ids": ids})).scalar() or 0)
    if counts["kept"]:
        said += f", {counts['kept']:,} kept because they changed since"
    if counts.get("gone"):
        said += f", {counts['gone']:,} gone since"
    await log_change(db, user, Change(
        logged.area, change_log.DELETE, f"Undo of {what}: {said}",
        change_log.COMPANY, str(run.id), before={"entity": run.entity, **counts}),
        undoes=logged.id)
    await db.execute(text(
        "UPDATE crm_import_runs SET state = 'undone', counts = CAST(:counts AS jsonb) "
        "WHERE organization_id = CAST(:org AS uuid) AND id = CAST(:id AS uuid)"),
        {**args, "counts": json.dumps(counts)})


# ── The routes ──────────────────────────────────────────────────────────────

_MIRROR = ("Your CRM shows a copy of Zoho, so it takes no import. Import the file in Zoho, or "
           "move the CRM here first.")


async def _bytes(request: Request) -> bytes:
    """The file, read with a cap. A large one stops here, and not in memory."""
    out = bytearray()
    async for chunk in request.stream():
        out += chunk
        if len(out) > table_file.MAX_BYTES:
            raise _refuse(413, "file_too_large",
                          "This file is larger than 20 MB. Split it, and import each part.")
    return bytes(out)


#: The time to send a file, so a slow one does not hold a place for ever.
READ_SECONDS = 90
#: A file takes much memory, so one process receives and reads two at most.
_READERS = asyncio.Semaphore(2)


@router.post("/imports", status_code=201, response_model=ImportOut, dependencies=_ADMIN)
async def upload_import(
    request: Request,
    entity: str = Query(...),
    name: str = Query("", max_length=400),
    sheet: str | None = Query(None, max_length=200),
    user: UserContext = Depends(get_current_user),
) -> ImportOut:
    """Read a file, and keep it as a draft. It makes no record."""
    if entity not in ip.IMPORTABLE:
        raise _refuse(422, "entity", "Pick leads, people or companies.")
    async with _tenant_session() as db:
        await refuse_in_mirror_mode(db, "mirror_mode_import", _MIRROR)
    try:
        async with _READERS:
            async with asyncio.timeout(READ_SECONDS):
                raw = await _bytes(request)
            if not raw:
                raise _refuse(422, "file", "This file is empty.")
            table = await asyncio.to_thread(table_file.read_table, raw, sheet=sheet)
    except table_file.TableFileError as exc:
        raise _refuse(422, "file", str(exc)) from exc
    except TimeoutError:
        raise _refuse(408, "slow", "The file took too long to arrive. Try again.") from None
    org, run_id = _org(), str(uuid.uuid4())
    async with _tenant_session() as db:
        fields = await _fields(db, entity)
        first = ip.first_map(entity, fields, table.headers, table.rows)
        await db.execute(text(_INSERT_RUN_SQL), {
            "org": org, "id": run_id, "entity": entity,
            "file_name": clean_name(name) or "file", "sheet": table.sheet,
            "file_sha": hashlib.sha256(raw + (table.sheet or "").encode()).hexdigest(),
            "sheets": json.dumps(table.sheets), "encoding": table.encoding,
            "headers": json.dumps(table.headers), "mapping": json.dumps([k for k, _ in first]),
            "total": len(table.rows), "who": actor(user).lower(),
        })
        for start in range(0, len(table.rows), 500):
            await db.execute(text(_INSERT_ROWS_SQL), {
                "org": org, "id": run_id, "rows": json.dumps([
                    {"n": n, "c": cells} for n, cells in
                    zip(table.numbers[start:start + 500], table.rows[start:start + 500],
                        strict=True)])})
        run = await _run(db, run_id)
        return _out(run, await _plan(db, run))


@router.get("/imports", response_model=ImportsOut, dependencies=_ADMIN)
async def list_imports(_user: UserContext = Depends(get_current_user)) -> ImportsOut:
    async with _tenant_session() as db:
        rows = (await db.execute(text(_LIST_SQL), {"org": _org()})).fetchall()
    return ImportsOut(imports=[_out(r) for r in rows])


@router.get("/imports/{import_id}", response_model=ImportOut, dependencies=_ADMIN)
async def get_import(import_id: str, _user: UserContext = Depends(get_current_user)) -> ImportOut:
    async with _tenant_session() as db:
        run = await _run(db, import_id)
        return _out(run, await _plan(db, run) if run.state == "draft" else None)


async def _draft(db: Any, import_id: str) -> Any:
    run = await _run(db, import_id, lock=True)
    if run.state != "draft":
        raise _refuse(409, "started", "This import started already.")
    return run


async def _checked_tag(db: Any, tag_id: str) -> str | None:
    """The id of a tag of this company, None for no tag, or 422."""
    if not tag_id:
        return None
    if not flags.tags_allowed(_org()):
        raise _refuse(422, "tag", "Your CRM has no tags now.")
    tag = await tags.live(db, tag_id)
    if tag is None:
        raise _refuse(422, "tag", "This tag was deleted. Pick another one.")
    return str(tag.id)


@router.patch("/imports/{import_id}", response_model=ImportOut, dependencies=_ADMIN)
async def change_import(
    import_id: str, request: Request, _user: UserContext = Depends(get_current_user),
) -> ImportOut:
    body = await _read_body(request, ImportPatch)
    async with _tenant_session() as db:
        run = await _draft(db, import_id)
        sent = body.model_dump(exclude_unset=True, exclude_none=True, exclude={"mapping"})
        if body.tag_id is not None:
            sent["tag_id"] = await _checked_tag(db, body.tag_id)
        if body.mapping is not None:
            try:
                sent["mapping"] = json.dumps(ip.clean_map(
                    await _fields(db, run.entity), from_jsonb(run.headers), body.mapping))
            except ValueError as exc:
                raise _refuse(422, "mapping", str(exc)) from exc
        if sent:
            cast = {"mapping": "CAST(:mapping AS jsonb)", "tag_id": "CAST(:tag_id AS uuid)"}
            sets = ", ".join(f"{k} = {cast.get(k, f':{k}')}" for k in sent)
            await db.execute(text(
                f"UPDATE crm_import_runs SET {sets} WHERE organization_id = CAST(:org AS uuid) "
                "AND id = CAST(:id AS uuid)"), {**sent, "org": _org(), "id": import_id})
        run = await _run(db, import_id)
        return _out(run, await _plan(db, run))


@router.delete("/imports/{import_id}", status_code=204, dependencies=_ADMIN)
async def remove_import(import_id: str, _user: UserContext = Depends(get_current_user)) -> Response:
    """Remove a draft. An import that started stays in the list."""
    async with _tenant_session() as db:
        await _draft(db, import_id)
        await db.execute(text(
            "DELETE FROM crm_import_runs WHERE organization_id = CAST(:org AS uuid) "
            "AND id = CAST(:id AS uuid)"), {"org": _org(), "id": import_id})
    return Response(status_code=204)


@router.post("/imports/{import_id}/start", response_model=ImportOut, dependencies=_ADMIN)
async def start_import(import_id: str, _user: UserContext = Depends(get_current_user)) -> ImportOut:
    """Start a draft, or go on with one that paused. A second call changes nothing."""
    async with _tenant_session() as db:
        await refuse_in_mirror_mode(db, "mirror_mode_import", _MIRROR)
        run = await _run(db, import_id, lock=True)
        if run.state == "draft":
            plan = await _plan(db, run)
            if plan.blocked:
                raise _refuse(409, "blocked", plan.blocked)
            # The tags went off since: it starts with no tag, and the card says so.
            tag = run.tag_id if flags.tags_allowed(_org()) else None
            if tag:
                await _checked_tag(db, str(tag))
            # The answers that the file gave bind the write too.
            answers = {q.kind: q.answer for q in plan.questions}
            await db.execute(text(
                "UPDATE crm_import_runs SET state = 'running', started_at = now(), "
                "beat_at = now(), date_order = :dates, number_style = :numbers, "
                "tag_id = CAST(:tag AS uuid) "
                "WHERE organization_id = CAST(:org AS uuid) AND id = CAST(:id AS uuid)"),
                {"org": _org(), "id": import_id, "tag": str(tag) if tag else None, "dates": answers.get("dates", run.date_order),
                 "numbers": answers.get("numbers", run.number_style)})
        elif run.state == "running":
            await db.execute(text(_BEAT_SQL), {"org": _org(), "id": import_id, "n": 0})
        else:
            raise _refuse(409, "ended", "This import ended already.")
        run = await _run(db, import_id)
    _spawn(str(_org()), import_id)
    return _out(run)


@router.post("/imports/{import_id}/stop", response_model=ImportOut, dependencies=_ADMIN)
async def stop_import(import_id: str, _user: UserContext = Depends(get_current_user)) -> ImportOut:
    """End a running import. The records that it made stay, and Undo is offered."""
    async with _tenant_session() as db:
        run = await _run(db, import_id, lock=True)
        if run.state != "running":
            raise _refuse(409, "ended", "This import does not run now.")
        await _finish(db, run)
        return _out(await _run(db, import_id))


@router.post("/imports/{import_id}/undo", response_model=ImportOut, dependencies=_ADMIN)
async def undo_import(
    import_id: str, user: UserContext = Depends(get_current_user),
) -> ImportOut:
    """Take back one import: the one Undo of its row of the Change history (R5)."""
    async with _tenant_session() as db:
        run = await _run(db, import_id)
    if not run.change_id:
        raise _refuse(409, "not_ended", "This import has nothing to take back yet.")
    await change_log.undo_change(str(run.change_id), user)
    async with _tenant_session() as db:
        return _out(await _run(db, import_id))


_LEFT_OUT = {"bad": "Not imported", "skipped": "Duplicate, left as it was",
             "made": "Imported, check it", "changed": "Updated, check it",
             "match": "Duplicate", "new": "Imports, check it"}


@router.get("/imports/{import_id}/report.csv", dependencies=_ADMIN)
async def import_report(import_id: str, _user: UserContext = Depends(get_current_user)) -> Response:
    """The rows that were left out, and the ones to check, with the reason and
    their cells. ``csv_document`` makes each cell safe for a spreadsheet."""
    async with _tenant_session() as db:
        run = await _run(db, import_id)
        stored = (await db.execute(text(_ROWS_SQL), {"org": _org(), "id": import_id})).fetchall()
        cells = {r.n: from_jsonb(r.cells) or [] for r in stored}
        if run.state == "draft":
            ctx = await _context(db, run)
            asked = await asyncio.to_thread(ip.questions, ctx, cells.values())
            ctx = ip.with_answers(ctx, asked)
            rows = await asyncio.to_thread(
                lambda: [ip.plan_row(n, c, ctx) for n, c in cells.items()])
            index = await _index(db, run.entity, rows)
            found = await asyncio.to_thread(_outcomes, ctx, rows, index)
            said = [(r.n, what, why or " ".join(r.notes)) for r, what, why in found.rows]
        else:
            said = [(r.n, r.outcome, r.note or "") for r in stored if r.outcome]
    headers = from_jsonb(run.headers)
    document = await asyncio.to_thread(
        csv_document,
        # The headings came from the file, so each one is made safe as a cell is.
        ["Row", "What happened", "Why", *map(csv_cell, headers)],
        ([n, _LEFT_OUT[what], why, *(ip.cell_text(c) for c in cells[n])]
         for n, what, why in said if why))
    return Response(document, media_type="text/csv; charset=utf-8", headers={
        "Content-Disposition": 'attachment; filename="import-report.csv"',
        "X-Content-Type-Options": "nosniff"})


__all__ = ["AREA", "BATCH", "write_batch"]
