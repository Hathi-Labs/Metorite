"""CRM · duplicates and merge (CRX rung 6b, task 6131). Spec ``crm_complete.md`` §12 6b.

    GET   /crm/duplicates/{entity}?page=             the pairs that look the same
    GET   /crm/duplicates/{entity}/compare?keep=&other=   the two, side by side
    POST  /crm/{entity}/{id}/merge                   merge ``other`` into ``id``
    POST  /crm/merges/{change_id}/undo               take a merge back

**The gates.** The CRM router runs the kill switch (404), ``feature:crm`` (403) and
the access rule (403). Then ``flags.require_crm_merge`` gives 404 to an org off
``CRM_MERGE_ORGS``, and only a CRM admin passes (403). A Mirror CRM gets 409. Row
level security binds the org, so a record of another org is a 404. No chat tool.

**The list.** :class:`import_plan.Index` is the one matcher: this module has no rule
of its own. The SQL only picks the records that share a key with another one, so the
matcher reads at most :data:`MAX_RECORDS` of them. A key that more than
:data:`MAX_GROUP` records share says nothing (the phone of an office), and it is left
out. A converted lead is not in the list, as in the import.

**The merge** is one transaction, in this order: the turn lock of the imports, the two
records ``FOR UPDATE`` in the order of their ids, the rows that name the other record
(:data:`MOVES`), then ``recycle.keep``, the delete, and the values of the kept record.
So the other record is in the Recycle bin, and its row there remembers what moved
(``merged``). Nothing is sent: no event, no mail, no automation.

* The stage, the ``created_at`` and the entry of the kept record stay. The stage log of
  the other record (``crm_status_changes``) stays under its own id. A report joins it to
  a live record, so the pair counts once. Two logs under one id would make stays in a
  stage that nobody made.
* Of two first visits (``first_touch``) the older one stays. Of two latest visits, the
  newer one.
* A value of the kept record with no row on the screen (an address, a retired field) is
  filled from the other record when it is empty.
* A record that Zoho holds too follows the rule of the delete
  (``core.record_zoho_tombstone``).

**The Undo** (:func:`_undo_merge`) is the one of the Change history. It puts the other
record back with the rows that moved, and the kept record gets its old values. It
overwrites no later work: a row that names another record now stays, and so does a value
that changed since. The summary names them. It works for as long as the bin holds the
row (30 days).

**The links of the Studio apps** (BRAIN-12a, task 6846,
``project-docs/specs/ai_studio_rows/BRAIN-12.md``). For an org on
``CRM_MERGE_APP_LINKS_ORGS``, a relation of an app record that names the other record
moves too (``objects_store.move_core_links``). It is the last move, because it takes the
lock of the store. A record that can never change (append-only) stays. The Undo reads no
flag. A busy store gives 409, and nothing changes. A save of an app record that still names
the record that went follows the merge (12d): the store asks :func:`_kept_records`.

Fence: ``tests/unit/test_crm_merge_r8.py``, ``tests/unit/test_crm_merge_studio_links_r8.py``.
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Container, Iterable
from contextlib import asynccontextmanager
from decimal import Decimal
from typing import Any, Literal
from uuid import UUID

from acb_auth import UserContext, get_current_user, require_permission
from acb_common import get_logger
from acb_common.studio_query import QueryError
from fastapi import Depends, HTTPException, Query
from gateway.routes.crm import change_log, flags, imports, price_lists, recycle, tags
from gateway.routes.crm import import_plan as ip
from gateway.routes.crm.access import ADMIN_PERMISSION
from gateway.routes.crm.change_log import Change, Logged, log_change
from gateway.routes.crm.core import (
    ENTITIES,
    JSONB_COLUMNS,
    LEADS,
    ORGANIZATIONS,
    SYSTEM_FIELDS,
    CustomMerge,
    Entity,
    _tenant_session,
    actor,
    assert_writable,
    checked_uuid,
    current_tenant,
    from_jsonb,
    load_row,
    record_zoho_tombstone,
    refuse_in_mirror_mode,
    router,
    update_row,
    wire,
)
from gateway.routes.crm.fields import read_layout
from gateway.routes.crm.records import _recompute_lead_name, refuse_nul
from gateway.studio import objects_store
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

_log = get_logger("crm.merge")

#: The area of the Change history.
AREA = "merge"
PAGE_SIZE = 25
#: The records that one read of the list compares, and the records of one key.
MAX_RECORDS = 4_000
MAX_GROUP = 50
#: The rows that one merge can move.
MAX_MOVES = 20_000

Mergeable = Literal["leads", "contacts", "organizations"]

#: ``(table, column)`` of each value that moves to the kept record.
MOVES: dict[str, tuple[tuple[str, str], ...]] = {
    slug: (("crm_activities", ENTITIES[slug].activity_column), *recycle.LINKS[slug])
    for slug in ip.IMPORTABLE
}
#: The tables with a ``record_kind`` and a ``record_id``, and the kind of each record.
_FILED = ("crm_form_submissions", "crm_consents")
_KIND = {"leads": "lead", "contacts": "contact"}
_WORDS = {
    "crm_activities": ("timeline entry", "timeline entries"),
    "crm_deals": ("deal", "deals"),
    "crm_leads": ("lead", "leads"),
    "crm_contacts": ("person", "people"),
    "crm_deal_contacts": ("deal", "deals"),
    "crm_form_submissions": ("form entry", "form entries"),
    "crm_consents": ("consent", "consents"),
    "crm_record_tags": ("tag", "tags"),
    "studio_records": ("app record", "app records"),
}
#: BRAIN-12a. The ``t`` of the links of the Studio apps in ``moved``. Its ``c`` is a key
#: that a member chose, so each reader of ``moved`` tests ``t`` before ``c``.
_APPS = "studio_records"
#: A field that the screen does not offer. The stage and its reason stay.
_NOT_OFFERED = frozenset({"status_id", "lost_reason_id", "lost_note"})
_HOST_KIND = {"leads": "crm.lead", "contacts": "crm.contact", "organizations": "crm.company"}

_ADMIN = [Depends(flags.require_crm_merge), require_permission(ADMIN_PERMISSION)]
_MIRROR = ("Your CRM shows a copy of Zoho. Merge the two in Zoho, and the change comes here "
           "with the sync.")


def _refuse(status: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=status, detail={"code": code, "message": message})


def _org() -> str | None:
    return current_tenant()


async def _gate(db: Any, *, lock: bool = False) -> None:
    await refuse_in_mirror_mode(db, "mirror_mode_merge", _MIRROR, lock=lock)


# ── The list ────────────────────────────────────────────────────────────────


def _groups_sql(entity: str) -> str:
    """The ids of the records of *entity* that share a key with another one. A key
    that the matcher cannot use is left out, so it takes no place in the bound. The
    records of one key are side by side, so the bound cuts no pair but the last one."""
    digits, folded = imports._digits, imports._folded
    if entity == "organizations":
        source = "crm_companies c"
        where = "TRUE"
        # The same cut as `import_plan.site`, which decides.
        domain = (r"split_part(regexp_replace(regexp_replace(lower(btrim(COALESCE(c.website, "
                  r"''))), '^(https?://)?(www\.)?', ''), '[/?#:].*$', ''), ' ', 1)")
        keys = [("a", domain, "true"), ("c", folded("c.name"), "true")]
    else:
        if entity == "leads":
            source, where = "crm_leads c", ("c.converted_at IS NULL "
                                            "AND c.converted_deal_id IS NULL")
            name, company = "c.lead_name", "c.organization_name"
        else:
            source = "crm_contacts c LEFT JOIN crm_companies o ON o.id = c.company_id"
            where, name, company = "TRUE", imports._PERSON_NAME, "o.name"
        email = "lower(btrim(COALESCE(c.email, '')))"
        called = folded(f"COALESCE(NULLIF({name}, ''), c.email)")
        keys = [("a", email, "true")]
        # One phone is one person only with one name, and one of the two with no email.
        for phone in (digits("c.phone"), digits("c.mobile")):
            for said in (called, folded(imports._PERSON_NAME) if entity == "leads" else None):
                if said:
                    keys.append(("b", f"CASE WHEN length({phone}) >= {ip.PHONE_KEY_MIN} THEN "
                                      f"{phone} || chr(10) || NULLIF({said}, '') END",
                                 f"{email} = ''"))
        # One name is one person only when one of the two has no email and no phone.
        bare = " AND ".join([f"{email} = ''", *(
            f"length(COALESCE({digits(c)}, '')) < {ip.PHONE_KEY_MIN}"
            for c in ("c.phone", "c.mobile"))])
        keys.append(("c", f"NULLIF({folded(name)}, '') || chr(10) || {folded(company)}", bare))
    union = " UNION ALL ".join(
        f"SELECT id, '{kind}' AS kind, key{n} AS key, can{n} AS can FROM base"
        for n, (kind, _, _) in enumerate(keys))
    columns = ", ".join(f"{sql} AS key{n}, ({can}) AS can{n}"
                        for n, (_, sql, can) in enumerate(keys))
    return (
        f"WITH base AS MATERIALIZED (SELECT c.id, {columns} FROM {source} WHERE {where}), "
        f"k AS (SELECT id, kind, key, can FROM ({union}) u WHERE key <> ''), "
        "g AS (SELECT kind, key FROM k GROUP BY kind, key "
        f"HAVING count(DISTINCT id) BETWEEN 2 AND {MAX_GROUP} "
        "AND bool_or(can)) "
        "SELECT k.id FROM k JOIN g USING (kind, key) GROUP BY k.id "
        "ORDER BY min(k.kind || k.key), k.id "
        f"LIMIT {MAX_RECORDS + 1}"
    )


_SHARED = "c.id, c.email, c.owner_email, c.created_at, c.last_activity_at, c.zoho_id"
_READ_SQL: dict[str, str] = {
    "leads": (
        f"SELECT {_SHARED}, c.lead_name AS name, c.phone, c.mobile, "
        "c.organization_name AS company, '' AS website, concat_ws(' ', "
        "NULLIF(btrim(c.first_name), ''), NULLIF(btrim(c.last_name), '')) AS person "
        "FROM crm_leads c "),
    "contacts": (
        f"SELECT {_SHARED}, {imports._PERSON_NAME} AS name, c.phone, c.mobile, "
        "o.name AS company, '' AS website, '' AS person "
        "FROM crm_contacts c LEFT JOIN crm_companies o ON o.id = c.company_id "),
    "organizations": (
        f"SELECT {_SHARED}, c.name, c.phone, NULL AS mobile, NULL AS company, c.website, "
        "'' AS person FROM crm_companies c "),
}
_ORDER = {"email": 0, "site": 1, "phone": 2, "name": 3}


def _known(entity: str, r: Any) -> ip.Known:
    """One record, as the index of an import holds it (``imports._index``)."""
    if entity == "organizations":
        return ip.Known(entity, str(r.id), r.name, site=ip.site(r.website))
    keys = (ip.phone_key(r.phone), ip.phone_key(r.mobile))
    return ip.Known(
        entity, str(r.id), r.name or r.email or "", (r.email or "").strip().lower(),
        tuple(dict.fromkeys(k for k in keys if len(k) >= ip.PHONE_KEY_MIN)),
        ip.fold(r.company), person=r.person)


def pairs(entity: str, known: Iterable[ip.Known]) -> list[tuple[str, str, str]]:
    """``(older, newer, why)`` of each two records that the matcher of an import calls
    the same. *known* is the oldest first. The matcher asks the later record, and the
    answer can differ the other way round, so it runs both ways."""
    rows = list(known)
    place = {k.id: n for n, k in enumerate(rows)}
    found: dict[tuple[str, str], str] = {}
    for run in (rows, rows[::-1]):
        index = ip.Index(entity)
        for k in run:
            hit = index.find_known(k)
            if hit is not None:
                a, b = sorted((k.id, hit[0].id), key=place.__getitem__)
                found.setdefault((a, b), hit[1])
            index.add(k)
    return sorted(((a, b, why) for (a, b), why in found.items()),
                  key=lambda p: (_ORDER[p[2]], -place[p[1]], place[p[0]]))


class RecordOut(BaseModel):
    id: str
    title: str
    email: str | None = None
    phone: str | None = None
    company: str | None = None
    website: str | None = None
    owner_email: str | None = None
    created_at: str
    last_activity_at: str | None = None


class PairOut(BaseModel):
    #: The older record, and the newer one.
    a: RecordOut
    b: RecordOut
    #: "Same email".
    why: str


class DuplicatesOut(BaseModel):
    total: int
    page: int
    page_size: int
    #: True when there are more records with a shared key than one read compares.
    capped: bool
    rows: list[PairOut]


def _record_out(r: Any) -> RecordOut:
    return RecordOut(
        id=str(r.id), title=r.name or r.email or "No name", email=r.email,
        phone=r.phone or r.mobile, company=r.company, website=r.website or None,
        owner_email=r.owner_email, created_at=wire(r.created_at),
        last_activity_at=wire(r.last_activity_at))


@router.get("/duplicates/{entity}", response_model=DuplicatesOut, dependencies=_ADMIN)
async def list_duplicates(
    entity: Mergeable, page: int = Query(1, ge=1, le=10_000),
    user: UserContext = Depends(get_current_user),
) -> DuplicatesOut:
    """The pairs of *entity* that look the same, 25 on a page."""
    async with _tenant_session() as db:
        await _gate(db)
        ids = [str(i) for i, in (await db.execute(text(_groups_sql(entity))))]
        capped = len(ids) > MAX_RECORDS
        # Read one by one, so one key of a record tells the next page the same order.
        rows = (await db.execute(text(
            _READ_SQL[entity] + "WHERE c.id = ANY(CAST(:ids AS uuid[])) "
            "ORDER BY c.created_at, c.id"), {"ids": ids[:MAX_RECORDS]})).fetchall()
    found = pairs(entity, [_known(entity, r) for r in rows])
    by_id = {str(r.id): r for r in rows}
    start = (page - 1) * PAGE_SIZE
    return DuplicatesOut(
        total=len(found), page=page, page_size=PAGE_SIZE, capped=capped,
        rows=[PairOut(a=_record_out(by_id[a]), b=_record_out(by_id[b]), why=ip.SAME[why])
              for a, b, why in found[start:start + PAGE_SIZE]])


# ── The two, side by side ───────────────────────────────────────────────────


class FieldOut(BaseModel):
    key: str
    label: str
    #: What each record holds, as a person reads it. ``""``: nothing.
    keep: str
    other: str


class CompareOut(BaseModel):
    keep: RecordOut
    other: RecordOut
    #: The fields where one of the two holds a value.
    fields: list[FieldOut]
    #: "2 deals", "14 timeline entries": what moves to the kept record.
    moves: list[str]
    #: What an admin should know before the merge.
    notes: list[str]
    #: Why the two cannot merge, or None.
    refusal: str | None = None
    #: The state that the screen shows. The merge sends it back.
    seen: list[str]


async def _two(db: Any, entity: Entity, keep: str, other: str, *, lock: bool) -> tuple[Any, Any]:
    """The two records, or 404. With *lock*, held in the order of their ids."""
    # One spelling for each id. `{A}`, `a` and an id with no dashes are one record.
    try:
        ids = [str(UUID(v)) for v in (keep, other)]
    except ValueError:
        raise _refuse(404, "record_gone", "One of these records is not in your CRM now.") from None
    if ids[0] == ids[1]:
        raise _refuse(422, "same_record", "Pick two records.")
    rows = {i: await load_row(db, entity.table, i, lock=lock) for i in sorted(ids)}
    if any(r is None for r in rows.values()):
        raise _refuse(404, "record_gone", "One of these records is not in your CRM now.")
    return rows[ids[0]], rows[ids[1]]


async def _fields(db: Any, entity: Entity) -> dict[str, str]:
    """``key → label`` of each field that the screen offers, in its order."""
    system = {f.key for f in SYSTEM_FIELDS[entity.slug]} - _NOT_OFFERED
    out: dict[str, str] = {}
    for f in (await read_layout(db, entity.slug)).fields:
        if f.is_system and f.key in system:
            out[f.key] = f.label
        elif not f.is_system and not f.retired and f.type != "lookup":
            out[ip.CUSTOM + f.key] = f.label
    return out


def _value(record: Any, key: str) -> Any:
    """One value as JSON holds it."""
    if key.startswith(ip.CUSTOM):
        return (from_jsonb(record.custom) or {}).get(key.removeprefix(ip.CUSTOM))
    value = getattr(record, key, None)
    return from_jsonb(value) if key in JSONB_COLUMNS else wire(value)


def _empty(value: Any) -> bool:
    return value is None or value == "" or value == [] or value == {}


def _words(value: Any) -> str:
    if _empty(value):
        return ""
    if isinstance(value, bool):
        return "Yes" if value else "No"
    if isinstance(value, list):
        return ", ".join(map(str, value))
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)[:2_000]


async def _read_out(db: Any, entity: Entity, record_id: str) -> RecordOut:
    return _record_out((await db.execute(text(
        _READ_SQL[entity.slug] + "WHERE c.id = CAST(:id AS uuid)"), {"id": record_id})).first())


async def _counts(db: Any, entity: Entity, record_id: str) -> list[tuple[str, int]]:
    """``(table, rows)`` of what a merge would move."""
    selects = [f"SELECT '{t}' AS kind, count(*) AS n FROM {t} WHERE {c} = CAST(:id AS uuid)"
               for t, c in MOVES[entity.slug]]
    if entity.slug in _KIND:
        selects += [f"SELECT '{t}', count(*) FROM {t} WHERE record_kind = "
                    f"'{_KIND[entity.slug]}' AND record_id = CAST(:id AS uuid)" for t in _FILED]
    if entity.slug == "contacts":
        selects.append("SELECT 'crm_deal_contacts', count(*) FROM crm_deal_contacts "
                       "WHERE contact_id = CAST(:id AS uuid)")
    rows = (await db.execute(text(" UNION ALL ".join(selects)), {"id": record_id})).fetchall()
    return [(r.kind, int(r.n)) for r in rows]


def _moved_words(counts: Iterable[tuple[str, int]]) -> list[str]:
    return [f"{n:,} {_WORDS[t][0 if n == 1 else 1]}" for t, n in counts if n]


@asynccontextmanager
async def _store() -> AsyncIterator[None]:
    """A store that is busy, or that takes too long, gives 409, and nothing changes."""
    try:
        yield
    except objects_store.StoreBusy:
        raise _conflict() from None
    except QueryError as exc:
        raise _refuse(409, "merge_conflict", f"{exc} Nothing changed.") from None


async def _kept_records(db: Any, org: str, asked: Iterable[tuple[str, str]]
                        ) -> dict[tuple[str, str], str]:
    """BRAIN-12d. The read that the store asks in a save (``objects_store.CoreFollow``)."""
    if not flags.app_links_allowed(org):
        return {}
    slugs = {kind: slug for slug, kind in _HOST_KIND.items()}
    found = await recycle.kept_records(db, org, [(slugs[t], i) for t, i in asked])
    return {(_HOST_KIND[slug], i): kept for (slug, i), kept in found.items()}


objects_store.set_core_follow(objects_store.CoreFollow(
    targets=frozenset(_HOST_KIND.values()), on=flags.some_app_links, read=_kept_records))


async def _app_links(db: Any, entity: Entity, record_id: str) -> tuple[int, int]:
    """``(moves, stays)``: the app records that link to this one. ``(0, 0)`` off the flag."""
    if not flags.app_links_allowed(_org()):
        return 0, 0
    async with _store():
        return await objects_store.count_core_links(db, _HOST_KIND[entity.slug], record_id)


async def _notes(db: Any, user: UserContext, entity: Entity, kept: Any, other: Any,
                 fixed: int = 0) -> list[str]:
    said: list[str] = []
    if fixed:
        said.append(f"{fixed:,} app {'record' if fixed == 1 else 'records'} can never change, so "
                    f"{'it keeps its' if fixed == 1 else 'they keep their'} link to the record "
                    "that goes.")
    if (other.zoho_id or "").strip():
        said.append("Zoho holds a copy of the record that goes. A sync with Zoho deletes that "
                    "copy too, as a delete does.")
    mails = [str(r.email or "").strip().lower() for r in (kept, other)]
    if entity is not ORGANIZATIONS and all(mails) and mails[0] != mails[1]:
        said.append("These have two email addresses. The record then shows the mail of the "
                    "address that you keep.")
    if entity is LEADS:
        stage = await load_row(db, "crm_lead_statuses", str(kept.status_id))
        if stage is not None and other.status_id != kept.status_id:
            said.append(f"The stage stays {stage.name}.")
        if flags.touch_allowed(_org()) and all(
                isinstance(_value(r, "first_touch"), dict) for r in (kept, other)):
            said.append("The older first visit stays as the place that the lead came from.")
    if entity is ORGANIZATIONS and (words := await price_lists.list_words(db, user, kept, other)):
        said.append(words)
    held = (await db.execute(text(
        "SELECT count(*) FROM package_field_value WHERE record_kind = :k "
        "AND record_id = CAST(:id AS uuid)"),
        {"k": _HOST_KIND[entity.slug], "id": str(other.id)})).scalar()
    if held:
        said.append(f"{held} {'value' if held == 1 else 'values'} of an added app on the record "
                    "that goes will be lost. Undo does not bring that back.")
    return said


def _refusal(kept: Any, other: Any, counts: Iterable[tuple[str, int]]) -> str | None:
    for r in (kept, other):
        if getattr(r, "converted_at", None) or getattr(r, "converted_deal_id", None):
            return "A converted lead cannot merge. Work in its deal and its person."
    if sum(n for _, n in counts) > MAX_MOVES:
        return f"More than {MAX_MOVES:,} rows name this record, so it is too large to merge."
    return None


def _seen(*records: Any) -> list[str]:
    """What the admin saw. A write of the price list of a company leaves ``updated_at`` alone,
    so the list stands beside it (10k-2): else a merge drops a new list with no word."""
    lists = [getattr(r, "price_list_id", None) for r in records]
    return [wire(r.updated_at) + (f"|{held}" if held else "")
            for r, held in zip(records, lists, strict=True)]


@router.get("/duplicates/{entity}/compare", response_model=CompareOut, dependencies=_ADMIN)
async def compare_records(
    entity: Mergeable, keep: str = Query(..., max_length=64),
    other: str = Query(..., max_length=64), user: UserContext = Depends(get_current_user),
) -> CompareOut:
    """The two records, what moves, and what an admin should know first."""
    kind = ENTITIES[entity]
    refuse_nul([("keep", keep), ("other", other)])
    async with _tenant_session() as db:
        await _gate(db)
        kept, gone = await _two(db, kind, keep, other, lock=False)
        slow = None
        try:
            links, fixed = await _app_links(db, kind, str(gone.id))
        except HTTPException as exc:
            # The admin still sees the two records, and why they cannot merge.
            links, fixed, slow = 0, 0, str(exc.detail["message"])
        counts = [*await _counts(db, kind, str(gone.id)), (_APPS, links)]
        names: dict[str, str] = {}
        if entity == "contacts":
            ids = [str(r.company_id) for r in (kept, gone) if r.company_id]
            names = {str(r.id): r.name for r in (await db.execute(text(
                "SELECT id, name FROM crm_companies WHERE id = ANY(CAST(:ids AS uuid[]))"),
                {"ids": ids}))}
        fields = []
        for key, label in (await _fields(db, kind)).items():
            a, b = (_words(_value(r, key)) for r in (kept, gone))
            if a or b:
                fields.append(FieldOut(key=key, label=label, keep=names.get(a, a),
                                       other=names.get(b, b)))
        return CompareOut(
            keep=await _read_out(db, kind, str(kept.id)),
            other=await _read_out(db, kind, str(gone.id)), fields=fields,
            moves=_moved_words([*counts, ("crm_record_tags", await tags.to_copy(
                db, kind.slug, str(gone.id), str(kept.id)))]), notes=await _notes(
                db, user, kind, kept, gone, fixed),
            refusal=_refusal(kept, gone, counts) or slow, seen=_seen(kept, gone))


# ── The merge ───────────────────────────────────────────────────────────────


class MergeIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    other: str = Field(max_length=64)
    #: The fields whose value comes from the other record.
    picks: list[str] = Field(default_factory=list, max_length=500)
    #: ``seen`` of the compare read.
    seen: list[str] = Field(min_length=2, max_length=2)


class MergeOut(BaseModel):
    id: str
    title: str
    #: The row of the Change history, for the Undo.
    change_id: str
    #: The rows that moved.
    moved: int


def _dirty(table: str) -> str:
    """A record that syncs with Zoho sends its link again, as a restore does."""
    return (", zoho_dirty = (zoho_dirty OR zoho_id IS NOT NULL)"
            if table in recycle._SLUG_OF else "")


async def _move(db: Any, entity: Entity, kept: str, other: str,
                who: str) -> list[dict[str, Any]]:
    """Point each row of *other* at *kept*. It gives the ids of what moved."""
    args = {"kept": kept, "other": other}
    out: list[dict[str, Any]] = []

    async def run(table: str, column: str, sql: str) -> None:
        ids = [str(i) for i, in (await db.execute(text(sql), args))]
        if ids:
            out.append({"t": table, "c": column, "ids": ids})

    # CRX 6e: the tags are copied, and never moved. The links of *other* stay while it
    # is in the bin. So `_move_back` takes off *kept* only what this merge added.
    copied = await tags.copy(db, entity.slug, other, kept)
    if copied:
        out.append({"t": "crm_record_tags", "c": "tag_id", "ids": copied})
    for table, column in MOVES[entity.slug]:
        await run(table, column,
                  f"UPDATE {table} SET {column} = CAST(:kept AS uuid){_dirty(table)} "
                  f"WHERE {column} = CAST(:other AS uuid) RETURNING id")
    if entity.slug in _KIND:
        for table in _FILED:
            await run(table, "record_id",
                      f"UPDATE {table} SET record_id = CAST(:kept AS uuid) WHERE record_kind = "
                      f"'{_KIND[entity.slug]}' AND record_id = CAST(:other AS uuid) RETURNING id")
    if entity.slug == "contacts":
        # A deal that has both keeps the row of the kept person. The other row goes to
        # the bin with the record.
        await run("crm_deal_contacts", "contact_id",
                  "UPDATE crm_deal_contacts t SET contact_id = CAST(:kept AS uuid) "
                  "WHERE contact_id = CAST(:other AS uuid) AND NOT EXISTS (SELECT 1 FROM "
                  "crm_deal_contacts k WHERE k.deal_id = t.deal_id "
                  "AND k.contact_id = CAST(:kept AS uuid)) RETURNING deal_id")
        # The kept person is the main one where the other one was.
        await run("crm_deal_contacts", "is_primary",
                  "UPDATE crm_deal_contacts t SET is_primary = true WHERE contact_id = "
                  "CAST(:kept AS uuid) AND NOT is_primary AND EXISTS (SELECT 1 FROM "
                  "crm_deal_contacts k WHERE k.deal_id = t.deal_id AND k.contact_id = "
                  "CAST(:other AS uuid) AND k.is_primary) RETURNING deal_id")
    if flags.app_links_allowed(_org()):
        # Last, because it takes the org lock of the store after the CRM rows.
        async with _store():
            out += [{"t": _APPS, **m} for m in await objects_store.move_core_links(
                db, who, _HOST_KIND[entity.slug], other, kept)]
    return out


def _touches(kept: Any, other: Any) -> dict[str, Any]:
    """The first visit of the two, and the latest one. Write-once holds: the kept
    record takes a first visit only when that one is older."""
    out: dict[str, Any] = {}
    for key, later in (("first_touch", False), ("latest_touch", True)):
        mine, theirs = _value(kept, key), _value(other, key)
        if not isinstance(theirs, dict):
            continue
        a, b = (str((t or {}).get("at") or "") for t in (mine, theirs))
        if not isinstance(mine, dict) or (b > a if later else "" < b < a):
            out[key] = theirs
    return out


def _take(kept: Any, other: Any, entity: Entity, offered: Iterable[str],
          picks: Iterable[str]) -> dict[str, Any]:
    """The new values of the kept record, as JSON holds them, by field key."""
    out = {key: _value(other, key) for key in picks}
    shown = set(offered)
    if entity is ORGANIZATIONS and _empty(_value(kept, "address")):
        out["address"] = _value(other, "address")
    # CRX 11a: the place of the other record when the kept one has none, as the
    # address. Off the flag, nothing.
    from gateway.routes.crm import places

    place = places.merge_values(entity, kept, other)
    out.update(place)
    mine = from_jsonb(kept.custom) or {}
    for key, value in (from_jsonb(other.custom) or {}).items():
        if ip.CUSTOM + key not in shown and _empty(mine.get(key)) and not _empty(value):
            out[ip.CUSTOM + key] = value
    if entity is LEADS:
        out.update(_touches(kept, other))
        plain = {k: v for k, v in out.items() if not k.startswith(ip.CUSTOM)}
        _recompute_lead_name(kept, plain)
        out.update(plain)
    if other.last_activity_at and (
            kept.last_activity_at is None or other.last_activity_at > kept.last_activity_at):
        out["last_activity_at"] = wire(other.last_activity_at)
    # The ten place columns are one value: each one goes in `after` and so in
    # `before`, also an empty one, so an Undo puts back all ten or none.
    return {k: v for k, v in out.items() if k in place or v != _value(kept, k)}


def _as_row(values: dict[str, Any], gone: Iterable[str] = ()) -> dict[str, Any]:
    """*values* as ``core.update_row`` takes them. *gone*: the own fields to remove."""
    out: dict[str, Any] = {}
    put: dict[str, Any] = {}
    for key, value in values.items():
        if key.startswith(ip.CUSTOM):
            put[key.removeprefix(ip.CUSTOM)] = value
        else:
            # The point of a place (CRX 11a) is a double, never a numeric.
            out[key] = (Decimal(str(value)) if isinstance(value, float)
                        and key not in ("lat", "lng") else value)
    drop = tuple(k.removeprefix(ip.CUSTOM) for k in gone)
    if put or drop:
        out["custom"] = CustomMerge(put=put, drop=drop)
    return out


_NOUNS = {"leads": "leads", "contacts": "people", "organizations": "companies"}


async def _merge(db: Any, user: UserContext, entity: Entity, keep_id: str,
                 body: MergeIn) -> MergeOut:
    await _gate(db, lock=True)
    # In turn with the imports and with each other merge, before any record lock.
    await db.execute(text(imports._TURN_SQL), {"key": f"crm:import:{_org()}"})
    kept, other = await _two(db, entity, keep_id, body.other, lock=True)
    for r in (kept, other):
        await assert_writable(db, _org(), entity, None, row=r)
    if _seen(kept, other) != body.seen:
        raise _refuse(409, "changed_since", "One of these records changed since you opened "
                      "this. Look at the two again.")
    kept_id, other_id = str(kept.id), str(other.id)
    why = _refusal(kept, other, [*await _counts(db, entity, other_id),
                                 (_APPS, (await _app_links(db, entity, other_id))[0])])
    if why:
        raise _refuse(409, "not_mergeable", why)
    offered = await _fields(db, entity)
    if not set(body.picks) <= set(offered):
        raise _refuse(422, "unknown_field", "A field that you picked is gone. Open the two again.")
    after = _take(kept, other, entity, offered, body.picks)
    before = {k: _value(kept, k) for k in after}
    main_title = recycle._title(entity, kept)

    who = actor(user)
    moved = await _move(db, entity, kept_id, other_id, who)
    entry = await recycle.keep(db, entity, other, who=who, merged={
        "at": (await db.execute(text("SELECT clock_timestamp()"))).scalar().isoformat(
            timespec="microseconds"),
        "kept": kept_id, "title": main_title, "moved": moved, "before": before, "after": after})
    if entry is None:
        raise _refuse(409, "not_mergeable", "This record is too large to merge.")
    await record_zoho_tombstone(db, entity, other, deleted_by=who)
    await db.execute(text(f"DELETE FROM {entity.table} WHERE id = CAST(:id AS uuid)"),
                     {"id": other_id})
    new = await update_row(db, entity.table, kept_id, _as_row(after))
    title, count = recycle._title(entity, new), sum(len(m["ids"]) for m in moved)
    change = await log_change(db, user, Change(
        AREA, change_log.CHANGE, f"Merged two {_NOUNS[entity.slug]}",
        change_log.COMPANY, entry, before={"entity": entity.slug, "records": 2},
        after={"entity": entity.slug, "records": 1, "record_id": kept_id, "moved": count}))
    return MergeOut(id=kept_id, title=title, change_id=change, moved=count)


def _conflict() -> HTTPException:
    return _refuse(409, "merge_conflict", "Someone changed this at the same moment. Nothing "
                   "changed. Try again.")


@router.post("/{entity}/{record_id}/merge", response_model=MergeOut, dependencies=_ADMIN)
async def merge_records(
    entity: Mergeable, record_id: str, body: MergeIn,
    user: UserContext = Depends(get_current_user),
) -> MergeOut:
    """Merge ``body.other`` into the record. See the module doc."""
    try:
        async with _tenant_session() as db:
            out = await _merge(db, user, ENTITIES[entity], record_id, body)
    except DBAPIError as exc:
        if not change_log._LOCK_STATES & change_log._sqlstates(exc):
            raise
        raise _conflict() from None
    _log.info("crm.merge.done", entity=entity, record_id=out.id, moved=out.moved)
    return out


# ── The Undo ────────────────────────────────────────────────────────────────


async def _move_back(db: Any, entity: Entity, kept: str, other: str,
                     moved: Iterable[dict[str, Any]], who: str,
                     later: Iterable[dict[str, Any]]) -> tuple[int, int, int]:
    """``(back, stayed, tags off)``. A row goes back only while it still names *kept*."""
    back = stayed = off = 0
    links: list[dict[str, Any]] = []
    for m in moved:
        table, column, ids = m["t"], m["c"], m["ids"]
        if table == _APPS:
            links.append(m)
            continue
        if column == "is_primary":
            continue
        args = {"kept": kept, "other": other, "ids": ids}
        if table == "crm_record_tags":
            # A tag that a person took off since is off already. The record that comes
            # back has its own links, so nothing stayed.
            for tag in ids:
                off += int(await tags.take_off(db, entity.slug, [kept], tag) or 0)
            continue
        if table == "crm_deal_contacts":
            sql = ("UPDATE crm_deal_contacts t SET contact_id = CAST(:other AS uuid) WHERE "
                   "contact_id = CAST(:kept AS uuid) AND deal_id = ANY(CAST(:ids AS uuid[])) "
                   "AND NOT EXISTS (SELECT 1 FROM crm_deal_contacts k WHERE k.deal_id = "
                   "t.deal_id AND k.contact_id = CAST(:other AS uuid))")
        elif table in _FILED and column == "record_id":
            sql = (f"UPDATE {table} SET record_id = CAST(:other AS uuid) WHERE record_kind = "
                   f"'{_KIND[entity.slug]}' AND record_id = CAST(:kept AS uuid) "
                   "AND id = ANY(CAST(:ids AS uuid[]))")
        elif (table, column) in MOVES[entity.slug]:
            sql = (f"UPDATE {table} SET {column} = CAST(:other AS uuid){_dirty(table)} WHERE "
                   f"{column} = CAST(:kept AS uuid) AND id = ANY(CAST(:ids AS uuid[]))")
        else:
            continue
        n = int((await db.execute(text(sql), args)).rowcount or 0)
        back += n
        stayed += len(ids) - n
    if links:
        async with _store():
            done = await objects_store.move_core_links(
                db, who, _HOST_KIND[entity.slug], kept, other, only=links,
                later=[m for m in later if m["t"] == _APPS])
        n = sum(len(m["ids"]) for m in done)
        back += n
        stayed += sum(len(m["ids"]) for m in links) - n
    return back, stayed, off


async def _values_back(db: Any, entity: Entity, record: Any, before: dict[str, Any],
                       after: dict[str, Any], later: Container[str]) -> list[str]:
    """Give the kept record its old values. It returns the label of each one that a
    person changed since, or that a merge after this one set (*later*), so it stayed."""
    mine = [k for k in after if k not in later and _value(record, k) == after[k]]
    # CRX 11a: the ten place columns are one value. All go back, or none when
    # the record changed its place since the merge.
    from gateway.routes.crm.places import PLACE_COLUMNS

    placed = [k for k in after if k in PLACE_COLUMNS]
    place_kept = bool(placed) and not all(k in mine for k in placed)
    if place_kept:
        mine = [k for k in mine if k not in PLACE_COLUMNS]
    gone = [k for k in mine if k.startswith(ip.CUSTOM) and before.get(k) is None]
    values = {k: before.get(k) for k in mine if k not in gone}
    await update_row(db, entity.table, str(record.id), _as_row(values, gone))
    labels = await _fields(db, entity)
    kept = [labels[k] for k in after if k not in mine and k in labels]
    return [*kept, "Place"] if place_kept else kept


def _few(labels: list[str]) -> str:
    """The first labels. The Change history cuts a long sentence."""
    more = len(labels) - 5
    return ", ".join(x[:40] for x in labels[:5]) + (f" and {more} more" if more > 0 else "")


# The check of the mode is :func:`_gate`. The CRM that got its mode after the merge can
# still take the merge back, and the bin gives the record back in no other way.
@change_log.undoes(AREA, any_mode=True)
async def _undo_merge(db: Any, user: Any, logged: Logged) -> None:
    """Take a merge back. See the module doc."""
    entry_id = str(logged.entity_id or "")
    await _gate(db, lock=True)
    await db.execute(text(imports._TURN_SQL), {"key": f"crm:import:{_org()}"})
    row = await recycle.merged_row(db, entry_id)
    if row is None:
        raise _refuse(409, "too_old", "The merged record is not in the Recycle bin now, so this "
                      f"merge cannot be undone. The bin keeps it for {recycle.KEEP_DAYS} days.")
    entity, other_id = ENTITIES[row.entity], str(row.record_id)
    held = from_jsonb(row.merged)
    kept = await load_row(db, entity.table, held["kept"], lock=True)
    if kept is None:
        raise _refuse(409, "kept_gone", f"{held['title']}, the record that stayed, is not in your "
                      "CRM now. Put it back first, then undo this merge.")
    kept_id = str(kept.id)
    main = [i for m in held["moved"]
            if m["t"] != _APPS and m["c"] == "is_primary" for i in m["ids"]]
    if main:
        # Before the restore, so the person who comes back is the main one again.
        await db.execute(text(
            "UPDATE crm_deal_contacts SET is_primary = false WHERE contact_id = "
            "CAST(:kept AS uuid) AND deal_id = ANY(CAST(:ids AS uuid[]))"),
            {"kept": kept_id, "ids": main})
    # A tag that a later merge brought too stays on the kept record.
    tags_stay = await recycle.pass_tags_on(db, entity.slug, entry_id, held)
    moved = [m if m["t"] != "crm_record_tags" else
             {**m, "ids": [i for i in m["ids"] if i not in tags_stay]} for m in held["moved"]]
    after = [m for _, _, one in await recycle._merges_into(
        db, entity.slug, entry_id, held, later=True) for m in one.get("moved") or []]
    back = await recycle.restore_in(db, entry_id, user, merge=True)
    count, stayed, off = await _move_back(
        db, entity, kept_id, other_id, moved, actor(user), after)
    later = await recycle.pass_on(db, entry_id, held)
    changed = await _values_back(db, entity, kept, held["before"], held["after"], later)
    said = [f"{count:,} {'row' if count == 1 else 'rows'} went back"] if count or not off else []
    if off:
        said.append(f"{off:,} {'tag' if off == 1 else 'tags'} that it copied came off")
    if stayed:
        said.append(f"{stayed:,} stayed because they changed since")
    if changed:
        said.append(f"these values stayed because they changed since: {_few(changed)}")
    # No name and no title: an erase of the record does not reach the Change history.
    summary = (f"Undo of a merge of two {_NOUNS[entity.slug]}: {', '.join(said)}. "
               + " ".join(back.said))
    await log_change(db, user, Change(
        AREA, change_log.CHANGE, summary, change_log.COMPANY, entry_id,
        before={"entity": entity.slug, "records": 1},
        after={"entity": entity.slug, "records": 2, "back": count, "stayed": stayed}),
        undoes=logged.id)


@router.post("/merges/{change_id}/undo", response_model=change_log.UndoOut,
             dependencies=recycle._ADMIN)
async def undo_merge(
    change_id: str, user: UserContext = Depends(get_current_user),
) -> change_log.UndoOut:
    """The Undo of the screen: the Undo of the Change history, for a merge only. Its
    gate is the one of the Recycle bin, so a merge can go back after the flag is off."""
    async with _tenant_session() as db:
        await _gate(db)
        area = (await db.execute(text(
            "SELECT area FROM crm_change_log WHERE id = CAST(:id AS uuid) "
            "AND organization_id = CAST(:o AS uuid)"),
            {"id": checked_uuid(change_id, "change_id"), "o": _org()})).scalar()
    if area != AREA:
        raise _refuse(404, "no_change", "There is no such merge.")
    return await change_log.undo_change(change_id, user)


__all__ = ["AREA", "MOVES", "pairs"]
