"""CRM · the Recycle bin (CRX rung 6d, task 6114). Spec ``crm_complete.md`` §12 6d.

    GET    /crm/recycle?q=&page=        what was deleted in the last 30 days (an admin)
    POST   /crm/recycle/{id}/restore    put one record back (an admin, or who deleted it)
    DELETE /crm/recycle/{id}            remove one for good (an admin)

**The gates.** The CRM router runs the kill switch (404), ``feature:crm`` (403) and
the access rule (403). Then ``flags.require_crm_recycle_bin`` gives 404 to an org off
``CRM_RECYCLE_BIN_ORGS``. A Mirror CRM gets 409, because its records come from Zoho.
An admin can list and erase while rows are there, also off the flag or in Mirror mode.

**The write.** :func:`keep` copies a record, its timeline rows and its links into
``crm_deleted_records`` (migration 727), in the transaction of its delete. So a delete
that rolls back leaves no row here. Off the flag it sends no SQL.

Two paths of a delete call it: ``records.delete_record`` (the route, and the chat's
tool through the route) and the delete that the old two-way sync takes from Zoho
(``sync_zoho``, off today). Four do not, and each one has its reason:

* the Undo of an import. It takes back what one file made, and the file can come in again;
* the start over. It empties the bin too (``core.RESET_TABLES``);
* the Mirror sync. The bin is for a Native CRM;
* a record of a module that the company made. The Studio keeps its old values.

**The restore.** The same id, the same timeline, the same links. It never overwrites:

* a record with that id is there → 409, and nothing changes;
* a value of another record comes back only while that record holds none;
* a column that came later takes its default, and one that went is ignored;
* a stage or a pipeline that is gone → the first stage, as the import does;
* an owner who was a member and left → the person who puts the record back;
* a link to a record that is gone is dropped, and the answer says so. When that record
  is in the bin too, its row remembers the link, so it comes back with it
  (:func:`_hand_over`).

It sends no event, so no automation and no bell hears it.

**The size.** At most :data:`MAX_ROWS` timeline rows and :data:`MAX_BYTES` of them, the
newest first, and :data:`MAX_LINKS` links. The answer and the list say how many rows
were left out. A record of more than :data:`MAX_RECORD` is deleted as it is today.

**The tags** (CRX 6e). They stay while the record is in the bin, so a restore has them.
The delete for good and the daily clean-up remove them.

**The quotes** of a deal (CRX 10g-1) do the same. No route shows one while its deal is
in the bin.

**The old merges** (BRAIN-12b). When a merge leaves the bin by age, :func:`clean_up` keeps
the id that went and the id that stayed in ``crm_merged_ids``, and nothing else. A record of
an app that can never change then still finds the name (:func:`kept_records`). A pair goes
with the first clean-up after its kept record is gone for good.

**Not kept.** The links that a job writes again (:data:`REBUILT_LINKS`). The labels and
the vectors of the notes (they are made again), and the
values that an added app holds for a record. The delete of today drops both.

Fence: ``tests/unit/test_crm_recycle_r8.py``.
"""

from __future__ import annotations

import json
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from typing import Annotated, Any

from acb_auth import UserContext, get_current_user, require_permission
from acb_common import get_logger
from fastapi import Depends, HTTPException, Query, Response
from gateway.routes.crm import change_log, flags
from gateway.routes.crm.access import ADMIN_PERMISSION
from gateway.routes.crm.core import (
    CONTACTS,
    DEALS,
    ENTITIES,
    LEADS,
    ORGANIZATIONS,
    Entity,
    _tenant_session,
    actor,
    assert_writable,
    current_tenant,
    default_pipeline_id,
    from_jsonb,
    is_mirror_mode,
    load_pipeline_start_status,
    load_row,
    refuse_in_mirror_mode,
    router,
    wire,
)
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

_log = get_logger("crm.recycle")

#: How long a deleted record stays. ``clean_up`` removes it after that.
KEEP_DAYS = 30
PAGE_SIZE = 50
MAX_ROWS = 2_000
MAX_BYTES = 4_000_000
MAX_RECORD = 1_000_000
MAX_LINKS = 5_000

#: ``(table, column)`` of each value of another record that names this one. The
#: delete sets it NULL. The fence reads the foreign keys of the database.
LINKS: dict[str, tuple[tuple[str, str], ...]] = {
    "leads": (("crm_deals", "lead_id"),),
    "deals": (("crm_leads", "converted_deal_id"),),
    "contacts": (("crm_leads", "converted_contact_id"),),
    "organizations": (("crm_contacts", "company_id"), ("crm_deals", "company_id"),
                      ("crm_leads", "converted_organization_id")),
}
#: ``(entity, table, column)`` of each value that a delete clears and the bin does NOT
#: hold, because a job writes it again. The nightly ``email.thread_counterparts`` job
#: (MIQ-9) gives a mail thread its company again after a restore. ⚠️ Never move it to
#: :data:`LINKS`. An admin reads the bin, and these are threads of private mailboxes
#: (KG-31b, R-MIQ-7). They would also use up :data:`MAX_LINKS`. No code reads this set.
REBUILT_LINKS: frozenset[tuple[str, str, str]] = frozenset({
    ("organizations", "email_thread_counterparts", "counterpart_company_id"),
})
#: The columns of this record that name another record, and which.
REFS: dict[str, dict[str, str]] = {
    "leads": {"converted_contact_id": "contacts", "converted_organization_id": "organizations",
              "converted_deal_id": "deals"},
    "deals": {"company_id": "organizations", "lead_id": "leads"},
    "contacts": {"company_id": "organizations"},
    "organizations": {},
}
#: The columns of a timeline row that name a record.
TIMELINE_REFS: dict[str, str] = {
    "lead_id": "leads", "deal_id": "deals", "contact_id": "contacts",
    "company_id": "organizations",
}
_PAIR_COLUMN = {"deals": "deal_id", "contacts": "contact_id"}
_NOUNS = {"leads": "lead", "deals": "deal", "contacts": "contact", "organizations": "company"}
_SLUG_OF = {e.table: e.slug for e in (LEADS, DEALS, CONTACTS, ORGANIZATIONS)}

_MIRROR = "Your CRM shows a copy of Zoho, so it has no Recycle bin. Use the one in Zoho."
_FRESH = f"deleted_at > now() - interval '{KEEP_DAYS} days'"
#: A deal ``b`` of the bin that can hold a copy of the touch of the lead ``:record``.
_TOUCHED = (
    "b.organization_id = CAST(:org AS uuid) AND b.entity = 'deals' "
    "AND jsonb_typeof(b.record -> 'first_touch') = 'object' "
    "AND (b.record ->> 'lead_id' = CAST(:record AS text) OR b.links @> jsonb_build_array("
    "jsonb_build_object('t', 'crm_leads', 'c', 'converted_deal_id', "
    "'id', CAST(:record AS text))))"
)
_MINE = "organization_id = CAST(:org AS uuid) AND id = CAST(:id AS uuid)"


def _refuse(status: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=status, detail={"code": code, "message": message})


def _org() -> str | None:
    tenant = current_tenant()
    return str(tenant) if tenant else None


async def _holds_rows(db: Any) -> bool:
    return (await db.execute(text(
        "SELECT 1 FROM crm_deleted_records WHERE organization_id = CAST(:org AS uuid) "
        f"AND {_FRESH} LIMIT 1"), {"org": _org()})).first() is not None


async def _bin_or_rows(user: Annotated[UserContext, Depends(get_current_user)]) -> None:
    """404 to an org off the flag, but not to an admin while the bin holds rows: a
    request to erase a person is possible after the flag goes off, too."""
    if flags.recycle_bin_allowed(user.organization_id):
        return
    if user.email and user.has_permission(ADMIN_PERMISSION):
        async with _tenant_session() as db:
            if await _holds_rows(db):
                return
    raise HTTPException(status_code=404, detail="Not Found")


_ADMIN = [Depends(_bin_or_rows), require_permission(ADMIN_PERMISSION)]


# ── The write ───────────────────────────────────────────────────────────────


def _title(entity: Entity, record: Any) -> str:
    if entity is CONTACTS:
        said = " ".join(str(getattr(record, k, None) or "") for k in ("first_name", "last_name"))
    else:
        said = str(getattr(record, "lead_name" if entity is LEADS else "name", None) or "")
    return " ".join(said.split())[:300] or "No name"


_OWNER_SQL = (
    "EXISTS (SELECT 1 FROM app_user u WHERE COALESCE(u.status, 'active') = 'active' "
    "AND lower(u.email) = lower(rec.j ->> 'owner_email'))"
)


def _keep_sql(entity: Entity) -> str:
    """One statement: the record and all that goes with it, into the bin. The rows
    never pass through Python, so each value comes back as it was."""
    links = [f"SELECT '{t}' AS t, '{c}' AS c, id, NULL::jsonb AS v FROM {t} "
             f"WHERE {c} = CAST(:record AS uuid)" for t, c in LINKS[entity.slug]]
    if entity is LEADS:
        # CRX 2a: the touch that the delete clears on the deals of the lead.
        links.append(
            "SELECT 'crm_deals', 'first_touch', d.id, d.first_touch FROM crm_deals d, rec "
            "WHERE d.first_touch IS NOT NULL AND (d.lead_id = CAST(:record AS uuid) "
            "OR d.id::text = rec.j ->> 'converted_deal_id')")
        # The same of a deal that is in the bin. :func:`forget_touches` clears it there.
        links.append(
            "SELECT 'crm_deals', 'first_touch', b.record_id, b.record -> 'first_touch' "
            f"FROM crm_deleted_records b WHERE {_TOUCHED}")
    pair = _PAIR_COLUMN.get(entity.slug)
    gone = f"GREATEST((SELECT count(*) FROM all_links) - {MAX_LINKS}, 0)"
    if pair:
        gone += (f" + GREATEST((SELECT count(*) FROM crm_deal_contacts WHERE {pair} = "
                 f"CAST(:record AS uuid)) - {MAX_LINKS}, 0)")
    pairs = (f"(SELECT jsonb_agg(to_jsonb(p)) FROM (SELECT * FROM crm_deal_contacts WHERE {pair} "
             f"= CAST(:record AS uuid) LIMIT {MAX_LINKS}) p)") if pair else "NULL"
    names = [f"'owner', {_OWNER_SQL}"]
    if entity.status_table:
        names += [
            f"'stage', (SELECT s.name FROM {entity.status_table} s "
            "WHERE s.id::text = rec.j ->> 'status_id')",
            "'pipeline', (SELECT name FROM crm_pipelines "
            "WHERE id = CAST(rec.j ->> 'pipeline_id' AS uuid))",
            "'reason', (SELECT r.label FROM crm_lost_reasons r "
            "WHERE r.id::text = rec.j ->> 'lost_reason_id')",
        ]
    return (
        f"WITH rec AS (SELECT to_jsonb(t) AS j FROM {entity.table} t "
        "WHERE t.id = CAST(:record AS uuid)), "
        "acts AS (SELECT to_jsonb(a) AS j, row_number() OVER w AS n, "
        "sum(octet_length(to_jsonb(a)::text)) OVER w AS size FROM crm_activities a "
        f"WHERE a.{entity.activity_column} = CAST(:record AS uuid) "
        "WINDOW w AS (ORDER BY COALESCE(a.occurred_at, a.created_at) DESC, a.id)), "
        f"line AS (SELECT count(*) AS n, jsonb_agg(j) AS j FROM acts WHERE n <= {MAX_ROWS} "
        f"AND size <= {MAX_BYTES}), "
        f"all_links AS ({' UNION ALL '.join(links)}), "
        f"link AS (SELECT * FROM all_links LIMIT {MAX_LINKS}) "
        "INSERT INTO crm_deleted_records (organization_id, entity, record_id, title, deleted_by, "
        "batch_id, record, timeline, pairs, links, names, timeline_count, left_out, "
        "links_left_out, merged) SELECT CAST(:org AS uuid), CAST(:entity AS text), CAST(:record AS uuid), "
        "CAST(:title AS text), CAST(:who AS text), "
        "CAST(:batch AS uuid), rec.j, COALESCE(line.j, '[]'::jsonb), "
        f"COALESCE({pairs}, '[]'::jsonb), "
        "COALESCE((SELECT jsonb_agg(jsonb_build_object('t', t, 'c', c, "
        "'id', id) || CASE WHEN v IS NULL THEN '{}'::jsonb ELSE jsonb_build_object('v', v) END) "
        "FROM link), '[]'::jsonb), "
        f"jsonb_strip_nulls(jsonb_build_object({', '.join(names)})), "
        "line.n, (SELECT count(*) FROM acts) - line.n, "
        f"{gone}, CAST(:merged AS jsonb) FROM rec, line "
        f"WHERE octet_length(rec.j::text) <= {MAX_RECORD} RETURNING id"
    )


async def keep(
    db: Any, entity: Entity, record: Any, *, who: str, batch_id: str | None = None,
    merged: dict[str, Any] | None = None,
) -> str | None:
    """Copy *record* into the bin, before its delete, in the same transaction.

    It gives the id of the new row, or None when nothing was kept: an org off the
    flag (no SQL), a Mirror CRM, or a record that is too large. The caller read the
    record ``FOR UPDATE``, so no new timeline row or link comes in before the
    delete. *merged* is what a merge must know for its Undo (6b)."""
    org = _org()
    if not flags.recycle_bin_allowed(org) or await is_mirror_mode(db, org):
        return None
    made = (await db.execute(text(_keep_sql(entity)), {
        "org": org, "entity": entity.slug, "record": str(record.id),
        "title": _title(entity, record), "who": (who or "").strip().lower()[:320],
        "batch": batch_id, "merged": json.dumps(merged) if merged is not None else None,
    })).scalar()
    if not made:
        # It goes for good, so the old values that a merge into it kept go too.
        await _forget_merges(db, str(record.id))
    return str(made) if made else None


async def _forget_merges(db: Any, record_id: str) -> None:
    """A merge into this record kept its old values for an Undo. Clear them."""
    await db.execute(text(
        "UPDATE crm_deleted_records SET merged = NULL WHERE organization_id = "
        "CAST(:org AS uuid) AND merged ->> 'kept' = :record"),
        {"org": _org(), "record": record_id})


async def forget_touches(db: Any, lead_id: str) -> None:
    """Clear the touch of a lead from its deals in the bin (DPDP). ``touch.clear_copies``
    calls it at the delete of the lead. So the touch of a deleted lead is in the row of
    that lead and nowhere else, and it goes when that row goes."""
    await db.execute(text(
        "UPDATE crm_deleted_records AS b SET record = b.record || '{\"first_touch\": null}' "
        f"WHERE {_TOUCHED}"), {"org": _org(), "record": str(lead_id)})


def _kept_id(row: str) -> str:
    """The id of the record that stayed, from ``merged`` of a bin row, or NULL when it is
    no UUID. The CASE runs its test before the cast."""
    return (f"CASE WHEN {row}.merged ->> 'kept' ~* '^[0-9a-f]{{8}}(-[0-9a-f]{{4}}){{3}}-[0-9a-f]{{12}}$' "
            f"THEN CAST({row}.merged ->> 'kept' AS uuid) END")


def _live_sql(entity: str, record: str) -> str:
    return f"CASE {entity} " + " ".join(
        f"WHEN '{slug}' THEN EXISTS (SELECT 1 FROM {ENTITIES[slug].table} x WHERE "
        f"x.organization_id = CAST(:org AS uuid) AND x.id = {record})"
        for slug in _MERGE_SLUGS) + " ELSE true END"


#: The kinds that a merge takes. A deal never merges.
_MERGE_SLUGS = ("leads", "contacts", "organizations")
#: The delete of the old rows, and the pairs of the merges among them, in one statement.
_CLEAN_SQL = (
    "WITH gone AS (DELETE FROM crm_deleted_records WHERE organization_id = CAST(:org AS uuid) "
    f"AND NOT ({_FRESH}) RETURNING entity, record_id, merged, deleted_at), "
    f"pair AS (SELECT g.entity, g.record_id, {_kept_id('g')} AS kept, g.deleted_at FROM gone g "
    f"WHERE g.merged IS NOT NULL AND g.entity IN ({', '.join(repr(s) for s in _MERGE_SLUGS)})), "
    "told AS (INSERT INTO crm_merged_ids AS m (organization_id, entity, gone_id, kept_id, "
    "merged_at) SELECT DISTINCT ON (p.entity, p.record_id) CAST(:org AS uuid), p.entity, "
    "p.record_id, p.kept, p.deleted_at FROM pair p WHERE p.kept <> p.record_id "
    "ORDER BY p.entity, p.record_id, p.deleted_at DESC NULLS LAST "
    "ON CONFLICT (organization_id, entity, gone_id) DO UPDATE SET kept_id = EXCLUDED.kept_id, "
    "merged_at = EXCLUDED.merged_at WHERE m.merged_at <= EXCLUDED.merged_at RETURNING 1) "
    "SELECT entity, record_id FROM gone"
)
#: The pairs whose kept record is gone for good: not live, not in the bin, and not merged on.
_SWEEP_SQL = (
    "DELETE FROM crm_merged_ids m WHERE m.organization_id = CAST(:org AS uuid) "
    f"AND NOT {_live_sql('m.entity', 'm.kept_id')} "
    "AND NOT EXISTS (SELECT 1 FROM crm_deleted_records b WHERE b.organization_id = "
    "CAST(:org AS uuid) AND b.entity = m.entity AND b.record_id = m.kept_id) "
    "AND NOT EXISTS (SELECT 1 FROM crm_merged_ids n WHERE n.organization_id = "
    "CAST(:org AS uuid) AND n.entity = m.entity AND n.gone_id = m.kept_id)"
)


async def clean_up(org: str) -> None:
    """Remove each row that is too old. ``import_job.py`` calls it each day for each
    company, dark ones too, because the rows are personal data. A merge leaves the two ids
    in ``crm_merged_ids`` (BRAIN-12b). ⚠️ A pair must never stop the delete, so a row with
    an odd ``kept`` gives none."""
    async with _tenant_session(org) as db:
        gone = (await db.execute(text(_CLEAN_SQL), {"org": org})).fetchall()
        ids: dict[str, list[str]] = defaultdict(list)
        for row in gone:
            ids[row.entity].append(str(row.record_id))
        for slug, some in ids.items():
            await _forget_rest(db, org, slug, some)
    # Its own transaction, so a fault here never brings a row of the bin back.
    async with _tenant_session(org) as db:
        await db.execute(text(_SWEEP_SQL), {"org": org})


async def _forget_rest(db: Any, org: str | None, slug: str, record_ids: list[str]) -> None:
    """Remove the tags (CRX 6e) and the quotes (CRX 10g-1) of records that left the bin
    for good. A record that is there again, or that has another row in the bin, keeps
    them."""
    # ``tags`` and ``quotes`` import ``records``, and that imports this module.
    from gateway.routes.crm import quotes, tags

    dead = (await db.execute(text(
        "SELECT x.id FROM unnest(CAST(:ids AS uuid[])) AS x(id) WHERE NOT EXISTS "
        f"(SELECT 1 FROM {ENTITIES[slug].table} r WHERE r.id = x.id) AND NOT EXISTS "
        "(SELECT 1 FROM crm_deleted_records d WHERE d.organization_id = CAST(:org AS uuid) "
        "AND d.entity = :entity AND d.record_id = x.id)"),
        {"ids": record_ids, "org": org, "entity": slug})).fetchall()
    await tags.forget(db, slug, [str(r.id) for r in dead], org=org)
    await quotes.forget(db, slug, [str(r.id) for r in dead], org=org)


# ── The restore ─────────────────────────────────────────────────────────────


async def _columns(db: Any, table: str, kept: set[str], special: dict[str, str],
                   ) -> tuple[str, str]:
    """``(columns, values)`` of an INSERT of a kept row ``r`` into *table* as it is now.

    A column that the row does not hold is left out, so it takes its default. A key
    with no column is never read."""
    rows = (await db.execute(text(
        "SELECT a.attname AS name, a.attnotnull AS required, "
        "pg_get_expr(d.adbin, d.adrelid) AS fallback FROM pg_attribute a "
        "LEFT JOIN pg_attrdef d ON d.adrelid = a.attrelid AND d.adnum = a.attnum "
        "WHERE a.attrelid = to_regclass(:t) AND a.attnum > 0 AND NOT a.attisdropped "
        "AND a.attgenerated = ''"), {"t": table})).fetchall()
    names, values = [], []
    for c in rows:
        if c.name not in kept and c.name not in special:
            continue
        said = special.get(c.name) or f'r."{c.name}"'
        if c.required and c.fallback and c.name not in special:
            said = f"COALESCE({said}, {c.fallback})"
        names.append(f'"{c.name}"')
        values.append(said)
    return ", ".join(names), ", ".join(values)


async def _there(db: Any, slug: str, record_id: Any) -> bool:
    return await load_row(db, ENTITIES[slug].table, str(record_id)) is not None


async def _hand_over(db: Any, slug: str, record_id: str, column: str,
                     items: list[dict[str, Any]]) -> str | None:
    """Give *items* to the bin row of a deleted record, so they come back with it.
    *column* is ``links`` or ``pairs``. It gives the title of that row, or None."""
    return (await db.execute(text(
        f"UPDATE crm_deleted_records AS d SET {column} = {column} || COALESCE((SELECT "
        "jsonb_agg(e) FROM jsonb_array_elements(CAST(:items AS jsonb)) AS e "
        f"WHERE NOT d.{column} @> jsonb_build_array(e)), '[]'::jsonb) "
        "WHERE organization_id = CAST(:org AS uuid) AND entity = :entity "
        f"AND record_id = CAST(:record AS uuid) AND {_FRESH} RETURNING title"),
        {"org": _org(), "entity": slug, "record": str(record_id),
         "items": json.dumps(items)})).scalar()


#: The merges that one read follows from a record to the one that stayed.
_MAX_HOPS = 20


async def _merged_into(db: Any, slug: str, record_id: str, table: str, column: str,
                       ids: list[str]) -> str | None:
    """The live record that a merge (6b) put in the place of a record that is gone, or
    None. *ids* are the rows of *table* that name it now. Each merge on the way
    remembers them as moved, so its Undo gives them back."""
    hops: list[str] = []
    now = str(record_id)
    while len(hops) < _MAX_HOPS:
        row = (await db.execute(text(
            "SELECT id, merged ->> 'kept' AS kept FROM crm_deleted_records "
            "WHERE organization_id = CAST(:org AS uuid) AND entity = :entity "
            f"AND record_id = CAST(:record AS uuid) AND {_FRESH} AND merged IS NOT NULL "
            "ORDER BY deleted_at DESC NULLS LAST LIMIT 1 FOR UPDATE"),
            {"org": _org(), "entity": slug, "record": now})).first()
        if row is None:
            return None
        hops.append(str(row.id))
        now = row.kept
        if await _there(db, slug, now):
            await db.execute(text(
                "UPDATE crm_deleted_records SET merged = jsonb_set(merged, '{moved}', "
                "COALESCE(merged -> 'moved', '[]'::jsonb) || CAST(:item AS jsonb)) "
                "WHERE organization_id = CAST(:org AS uuid) AND id = ANY(CAST(:ids AS uuid[]))"),
                {"org": _org(), "ids": hops,
                 "item": json.dumps([{"t": table, "c": column, "ids": ids}])})
            return now
    return None


_KEPT_SQL = (
    "WITH RECURSIVE hop AS (SELECT a.entity, a.id AS sent, a.id AS now, 0 AS n, "
    f"{_live_sql('a.entity', 'a.id')} AS live "
    "FROM jsonb_to_recordset(CAST(:ask AS jsonb)) AS a(entity text, id uuid) "
    f"UNION ALL SELECT h.entity, h.sent, d.kept, h.n + 1, {_live_sql('h.entity', 'd.kept')} "
    f"FROM hop h CROSS JOIN LATERAL (SELECT u.kept FROM (SELECT {_kept_id('b')} AS kept, 0 AS src, "
    # ⚠️ The order stays outside the union. An order in here on `deleted_at` lets Postgres
    # walk the index of the newest rows, so each id that is not there reads the whole bin.
    "b.deleted_at AS at "
    "FROM crm_deleted_records b WHERE b.organization_id = CAST(:org AS uuid) "
    "AND b.entity = h.entity AND b.record_id = h.now AND b.merged IS NOT NULL "
    "UNION ALL SELECT m.kept_id, 1, m.merged_at FROM crm_merged_ids m "
    "WHERE m.organization_id = CAST(:org AS uuid) AND m.entity = h.entity AND m.gone_id = h.now) u "
    f"WHERE u.kept IS NOT NULL ORDER BY u.src, u.at DESC NULLS LAST LIMIT 1) d "
    f"WHERE NOT h.live AND h.n < {_MAX_HOPS}) "
    "SELECT entity, sent::text, now::text FROM hop WHERE live AND n > 0"
)


async def kept_records(db: Any, org: str, asked: Iterable[tuple[str, str]]
                       ) -> dict[tuple[str, str], str]:
    """BRAIN-12d. The live record that stayed, for each ``(slug, id)`` of *asked* that a merge
    took away. A record that is live, or that no merge took, is not in the answer.

    It reads the bin, and then the pairs of the merges that the bin forgot (BRAIN-12b). A row
    of the bin counts at any age, because a day can pass between day 30 and the cleanup.

    One statement, so it sees one state of the two. ⚠️ It takes no lock and writes nothing, as
    :func:`_merged_into` does: the caller holds the org lock of the Studio store, and an Undo
    holds the bin row while it waits for that lock."""
    ask = [{"entity": slug, "id": ident} for slug, ident in asked]
    rows = (await db.execute(text(_KEPT_SQL), {"org": org, "ask": json.dumps(ask)})).all()
    return {(str(r[0]), str(r[1])): str(r[2]) for r in rows}


# ── The repair of older merges (BRAIN-12c) ──────────────────────────────────
#
# ``merge_links_repair.py`` calls these from a command, where no tenant is bound in the
# context. ⚠️ So each one takes the org, and none reads :func:`_org`.

#: One trace for each record that a merge took away, by the rule of :data:`_KEPT_SQL`: the
#: bin before the pairs, and then the newest.
_OLD_MERGES_SQL = (
    "SELECT DISTINCT ON (u.entity, u.gone) u.entity, u.gone::text AS gone, "
    "u.kept::text AS kept, u.said, u.took, u.n FROM ("
    f"SELECT b.entity, b.record_id AS gone, {_kept_id('b')} AS kept, 0 AS src, "
    "b.merged ->> 'at' AS said, b.deleted_at AS took, jsonb_array_length("
    "jsonb_path_query_array(b.merged, '$.moved[*].ids[*]')) AS n FROM crm_deleted_records b "
    "WHERE b.organization_id = CAST(:org AS uuid) AND b.merged IS NOT NULL "
    f"AND b.entity IN ({', '.join(repr(s) for s in _MERGE_SLUGS)}) "
    "UNION ALL SELECT m.entity, m.gone_id, m.kept_id, 1, NULL, m.merged_at, 0 "
    "FROM crm_merged_ids m WHERE m.organization_id = CAST(:org AS uuid)) u "
    "WHERE u.kept IS NOT NULL ORDER BY u.entity, u.gone, u.src, u.took DESC NULLS LAST"
)
_HOLD_SQL = (
    f"SELECT b.id::text AS id, {_kept_id('b')}::text AS kept, b.merged "
    "FROM crm_deleted_records b WHERE b.organization_id = CAST(:org AS uuid) "
    "AND b.entity = :entity AND b.record_id = CAST(:gone AS uuid) AND b.merged IS NOT NULL "
    f"AND {_kept_id('b')} IS NOT NULL ORDER BY b.deleted_at DESC NULLS LAST LIMIT 1 FOR UPDATE"
)


@dataclass(frozen=True)
class OldMerge:
    """One merge that left a trace. *at* only sorts: when it was made. *rows* is the number
    of ids that the trace holds."""

    slug: str
    gone: str
    kept: str
    at: datetime
    rows: int = 0


@dataclass(frozen=True)
class HeldMerge:
    """The trace of one merge, held. *entry* is None for a pair of ``crm_merged_ids``."""

    entry: str | None
    kept: str
    merged: dict[str, Any]


def _made_at(said: str | None, took: datetime) -> datetime:
    """``merged.at`` is the clock under the turn lock. ``deleted_at`` is the start of the
    transaction, so it is only the fallback."""
    try:
        at = datetime.fromisoformat(said or "")
    except ValueError:
        return took
    return at if at.tzinfo else took


async def old_merges(db: Any, org: str) -> list[OldMerge]:
    """Each lead, contact and company of *org* that a merge took away, at any age."""
    return [OldMerge(r.entity, r.gone, r.kept, _made_at(r.said, r.took), int(r.n))
            for r in (await db.execute(text(_OLD_MERGES_SQL), {"org": org})).all()]


async def hold_merge(db: Any, org: str, slug: str, gone: str) -> HeldMerge | None:
    """The trace of the merge that took *gone* away, or None when it is not there. A row of
    the bin is held to the end of the transaction. The pairs come in a second statement, so
    it sees the pair of a cleanup that took the row during the wait."""
    args = {"org": org, "entity": slug, "gone": gone}
    row = (await db.execute(text(_HOLD_SQL), args)).first()
    if row is not None:
        return HeldMerge(row.id, row.kept, from_jsonb(row.merged))
    kept = (await db.execute(text(
        "SELECT kept_id::text FROM crm_merged_ids WHERE organization_id = CAST(:org AS uuid) "
        "AND entity = :entity AND gone_id = CAST(:gone AS uuid)"), args)).scalar()
    return HeldMerge(None, kept, {}) if kept else None


async def add_moved(db: Any, org: str, held: HeldMerge, items: Iterable[dict[str, Any]]) -> None:
    """Add *items* to what the merge moved, so its Undo gives them back. The ids of one
    table, object and column go into one entry, because the Undo joins one entry for each.
    ⚠️ It raises when no row changed: links that moved with no trace never come back."""
    moved = list(held.merged.get("moved") or [])
    place = {(m["t"], m.get("o"), m["c"]): m for m in moved}
    for item in items:
        mine = place.get((item["t"], item.get("o"), item["c"]))
        if mine is None:
            moved.append(item)
        else:
            mine["ids"] = [*mine["ids"], *item["ids"]]
    done = await db.execute(text(
        "UPDATE crm_deleted_records SET merged = jsonb_set(merged, '{moved}', "
        "CAST(:moved AS jsonb)) WHERE organization_id = CAST(:org AS uuid) "
        "AND id = CAST(:id AS uuid)"), {"org": org, "id": held.entry, "moved": json.dumps(moved)})
    if done.rowcount != 1:
        raise RuntimeError("the trace of a merge was not saved")


async def pass_on(db: Any, entry_id: str, merged: dict[str, Any]) -> set[str]:
    """A merge leaves the bin, by its Undo or by an erase: tell the later merges into
    the same record. It gives the keys of the values that a later merge set too.

    A later merge kept the value that this one wrote, as the value before it. From now
    on it keeps the value before this one. Without that, its own Undo would bring back
    a value of a record that is out again. ``at`` is the clock under the turn lock, so it
    is the order of the merges. The caller holds that lock."""
    later = [(str(r.id), from_jsonb(r.merged)) for r in (await db.execute(text(
        "SELECT id, merged FROM crm_deleted_records WHERE organization_id = "
        "CAST(:org AS uuid) AND merged ->> 'kept' = :kept AND id <> CAST(:id AS uuid) "
        "ORDER BY id FOR UPDATE"),
        {"org": _org(), "kept": merged["kept"], "id": entry_id}))]
    later = sorted((x for x in later if x[1]["at"] > merged["at"]), key=lambda x: x[1]["at"])
    held: set[str] = set()
    changed: dict[str, dict[str, Any]] = {}
    for key, value in merged["after"].items():
        for ident, one in later:
            if key not in one["after"]:
                continue
            held.add(key)
            if one["before"].get(key) == value:
                one["before"][key] = merged["before"].get(key)
                changed[ident] = one
            break
    for ident, one in changed.items():
        await db.execute(text(
            f"UPDATE crm_deleted_records SET merged = CAST(:merged AS jsonb) WHERE {_MINE}"),
            {"org": _org(), "id": ident, "merged": json.dumps(one)})
    return held


_TAG = "crm_record_tags"


def _copied(merged: dict[str, Any]) -> list[str]:
    """The tags that a merge copied to the record that stayed."""
    return [i for m in merged.get("moved") or [] if m["t"] == _TAG for i in m["ids"]]


async def _merges_into(db: Any, slug: str, entry_id: str, merged: dict[str, Any],
                       later: bool) -> list[tuple[str, str, dict[str, Any]]]:
    """The other merges into the same record, held, in the order that they were made:
    ``(entry, record that went, merged)``. *later*: the ones after *merged*, else before."""
    rows = [(str(r.id), str(r.record_id), from_jsonb(r.merged)) for r in (await db.execute(text(
        "SELECT id, record_id, merged FROM crm_deleted_records WHERE organization_id = "
        "CAST(:org AS uuid) AND entity = :entity AND merged ->> 'kept' = :kept "
        "AND id <> CAST(:id AS uuid) ORDER BY id FOR UPDATE"),
        {"org": _org(), "entity": slug, "kept": merged["kept"], "id": entry_id}))]
    at = merged.get("at") or ""
    return sorted((r for r in rows if ((r[2].get("at") or "") > at) == later),
                  key=lambda r: r[2].get("at") or "")


async def _held_tags(db: Any, slug: str, record_id: str, ids: Iterable[str]) -> set[str]:
    return {str(i) for i, in await db.execute(text(
        "SELECT tag_id FROM crm_record_tags WHERE organization_id = CAST(:org AS uuid) "
        "AND entity = :entity AND record_id = CAST(:record AS uuid) "
        "AND tag_id = ANY(CAST(:ids AS uuid[]))"),
        {"org": _org(), "entity": slug, "record": record_id, "ids": sorted(ids)})}


async def _save_merged(db: Any, entry_id: str, merged: dict[str, Any]) -> None:
    await db.execute(text(
        f"UPDATE crm_deleted_records SET merged = CAST(:merged AS jsonb) WHERE {_MINE}"),
        {"org": _org(), "id": entry_id, "merged": json.dumps(merged)})


async def pass_tags_on(db: Any, slug: str, entry_id: str, merged: dict[str, Any]) -> set[str]:
    """The Undo of a merge: the tags that it copied, and that stay on the kept record.

    A later merge into the same record copied no tag that the record had already. So
    when the record that went in that later merge holds a tag of this merge, the tag
    stays, and the later merge takes it off at its own Undo. The caller holds the turn
    lock, as for :func:`pass_on`."""
    left = set(_copied(merged))
    stay: set[str] = set()
    for ident, record, one in (await _merges_into(db, slug, entry_id, merged, True)
                               if left else []):
        give = await _held_tags(db, slug, record, left)
        if not give:
            continue
        mine = next((m for m in one["moved"] if m["t"] == _TAG), None)
        if mine is None:
            one["moved"].append(mine := {"t": _TAG, "c": "tag_id", "ids": []})
        mine["ids"] = sorted(set(mine["ids"]) | give)
        await _save_merged(db, ident, one)
        stay |= give
        left -= give
    return stay


async def _keep_tags(db: Any, slug: str, entry_id: str, merged: dict[str, Any],
                     record_id: str) -> None:
    """The erase of a record that a merge took away. A tag that it held stays on the kept
    record for good, so the Undo of an earlier merge does not take it off."""
    for ident, _record, one in await _merges_into(db, slug, entry_id, merged, False):
        mine = next((m for m in one["moved"] if m["t"] == _TAG), None)
        held = await _held_tags(db, slug, record_id, mine["ids"]) if mine else set()
        if held:
            mine["ids"] = [i for i in mine["ids"] if i not in held]
            await _save_merged(db, ident, one)


def _gone(noun: str, title: str | None) -> str:
    if title:
        return (f"Its {noun}, {title}, is in the Recycle bin too. Put it back, and the two "
                "are linked again.")
    return f"Its {noun} is gone, so that link is not back."


async def _plan(db: Any, entity: Entity, entry: Any, old: dict[str, Any], who: str,
                said: list[str]) -> dict[str, Any]:
    """The values of the record that differ from the day of the delete. Each change
    that a person should know adds its sentence to *said*."""
    names = from_jsonb(entry.names) or {}
    over: dict[str, Any] = {"organization_id": _org()}
    for column, slug in REFS[entity.slug].items():
        target = old.get(column)
        if target and not await _there(db, slug, target):
            over[column] = await _merged_into(
                db, slug, target, entity.table, column, [str(entry.record_id)])
            if over[column]:
                said.append(f"Its {_NOUNS[slug]} was merged, so it is with the one that stayed.")
                continue
            items = [{"t": entity.table, "c": column, "id": str(entry.record_id)}]
            if column == "lead_id" and old.get("first_touch"):
                # DPDP: a deal keeps no copy of the touch of a lead that is gone.
                over["first_touch"] = None
                items.append({"t": entity.table, "c": "first_touch",
                              "id": str(entry.record_id), "v": old["first_touch"]})
            title = await _hand_over(db, slug, target, "links", items)
            # The Undo of a merge goes to the Change history, which keeps no name.
            said.append(_gone(_NOUNS[slug], title) if entry.merged is None or not title else
                        f"Its {_NOUNS[slug]} is in the Recycle bin too.")
    await _owner(db, old, names, who, over, said)
    if entity.status_table:
        await _place(db, entity, old, names, over, said)
    await _twin(db, entity, old, over, said)
    return over


async def _owner(db: Any, old: dict[str, Any], names: dict[str, Any], who: str,
                 over: dict[str, Any], said: list[str]) -> None:
    """The rule of the import: an owner who is not a member any more → *who*. An
    owner from Zoho who never was a member stays, because nobody left."""
    owner = str(old.get("owner_email") or "").strip()
    if not owner or not names.get("owner"):
        return
    from gateway.routes.crm.records import ACTIVE_MEMBER_RULE

    if (await db.execute(text(
            f"SELECT 1 FROM app_user WHERE {ACTIVE_MEMBER_RULE} AND lower(email) = lower(:o)"),
            {"o": owner})).first() is None:
        over["owner_email"] = who
        said.append(f"{owner} is not a member of your company now, so you are the owner.")


async def _place(db: Any, entity: Entity, old: dict[str, Any], names: dict[str, Any],
                 over: dict[str, Any], said: list[str]) -> None:
    """The pipeline, the stage and the lost reason, as they are now."""
    from gateway.routes.crm.records import _check_stage_in_pipeline

    lead = entity is LEADS
    pipeline = old.get("pipeline_id")
    if pipeline and (await db.execute(text(
            "SELECT 1 FROM crm_pipelines WHERE id = CAST(:p AS uuid)"),
            {"p": pipeline})).first() is None:
        pipeline = over["pipeline_id"] = None if lead else await default_pipeline_id(db)
        said.append(f"The pipeline {names.get('pipeline') or ''} is gone, so it is in "
                    "the default one.".replace("  ", " "))
    stage = old.get("status_id")
    try:
        status = await load_row(db, entity.status_table, str(stage))
        fits = status is not None
        if fits:
            await _check_stage_in_pipeline(db, pipeline, stage, lead=lead)
    except HTTPException:
        fits = False
    if not fits:
        status = await load_pipeline_start_status(db, entity.status_table, pipeline)
        over["status_id"] = str(status.id)
        over["lost_reason_id"] = None
        if not lead:
            over["closed_at"] = None
            over["status_changed_at"] = (await db.execute(text("SELECT now()::text"))).scalar()
        said.append(f"The stage {names.get('stage') or ''} is gone, so it starts in "
                    f"{status.name}.".replace("  ", " "))
    reason = old.get("lost_reason_id")
    if reason and "lost_reason_id" not in over and (await db.execute(text(
            "SELECT 1 FROM crm_lost_reasons WHERE id = CAST(:r AS uuid)"),
            {"r": reason})).first() is None:
        over["lost_reason_id"] = None
        said.append(f"The lost reason {names.get('reason') or ''} is gone, so it has none."
                    .replace("  ", " "))


async def _twin(db: Any, entity: Entity, old: dict[str, Any], over: dict[str, Any],
                said: list[str]) -> None:
    """The link to Zoho. A delete that Zoho has not heard yet is taken back. After
    Zoho deleted its copy, or when another record has the link now, the record comes
    back as one of Metorite."""
    twin = old.get("zoho_id")
    if twin:
        waits = (await db.execute(text(
            "DELETE FROM crm_zoho_tombstones WHERE organization_id = CAST(:org AS uuid) "
            "AND zoho_id = :z AND entity_type = :e AND pushed_at IS NULL RETURNING id"),
            {"org": _org(), "z": twin, "e": entity.zoho_entity_type})).first()
        taken = (await db.execute(text(
            f"SELECT 1 FROM {entity.table} WHERE zoho_id = :z LIMIT 1"), {"z": twin})).first()
        if waits is None or taken is not None:
            over.update(zoho_id=None, zoho_synced_at=None, zoho_push_error=None,
                        zoho_next_attempt_at=None, zoho_push_attempts=0, zoho_dirty=True)
            said.append("It has no copy in Zoho now.")
    if old.get("ext_source") and old.get("ext_id") and (await db.execute(text(
            f"SELECT 1 FROM {entity.table} WHERE ext_source = :s AND ext_id = :i LIMIT 1"),
            {"s": old["ext_source"], "i": old["ext_id"]})).first() is not None:
        over["ext_source"] = over["ext_id"] = None


async def _put_record(db: Any, entity: Entity, entry: Any, over: dict[str, Any]) -> None:
    # Each key, an empty one too: an empty value is not the default of the column.
    kept = set(from_jsonb(entry.record) or {}) | set(over)
    columns, values = await _columns(db, entity.table, kept, {})
    await db.execute(text(
        f"INSERT INTO {entity.table} ({columns}) SELECT {values} FROM crm_deleted_records d, "
        f"jsonb_populate_record(NULL::{entity.table}, d.record || CAST(:over AS jsonb)) r "
        "WHERE d.id = CAST(:id AS uuid)"),
        {"id": str(entry.id), "over": json.dumps(over)})


async def _put_timeline(db: Any, entity: Entity, entry: Any, said: list[str]) -> None:
    """The timeline rows. One that is there now stays as it is."""
    args = {"id": str(entry.id)}
    rows = ("crm_deleted_records d, jsonb_array_elements(d.timeline) AS e(j), "
            "jsonb_populate_record(NULL::crm_activities, e.j) r WHERE d.id = CAST(:id AS uuid)")
    kept = {k for k, in (await db.execute(text(
        "SELECT DISTINCT jsonb_object_keys(e.j) FROM crm_deleted_records d, "
        "jsonb_array_elements(d.timeline) AS e(j) WHERE d.id = CAST(:id AS uuid)"), args))}
    if not kept:
        return
    special = {"organization_id": "d.organization_id",
               entity.activity_column: "d.record_id",
               "module_record_id": "(SELECT x.id FROM crm_module_records x "
                                   "WHERE x.id = r.module_record_id "
                                   "AND x.ext_source IS DISTINCT FROM 'salesforce')",
               "zoho_id": "CASE WHEN NOT EXISTS (SELECT 1 FROM crm_activities x "
                          "WHERE x.zoho_id = r.zoho_id) THEN r.zoho_id END",
               "ext_id": "CASE WHEN NOT EXISTS (SELECT 1 FROM crm_activities x WHERE "
                         "x.ext_source = r.ext_source AND x.ext_id = r.ext_id) THEN r.ext_id END"}
    lost = 0
    args["into"] = "{}"
    into: dict[str, str] = {}
    for column, slug in TIMELINE_REFS.items():
        if column == entity.activity_column:
            continue
        table = ENTITIES[slug].table
        special[column] = (f"COALESCE((SELECT x.id FROM {table} x WHERE x.id = r.{column}), "
                           f"CAST(CAST(:into AS jsonb) ->> CAST(r.{column} AS text) AS uuid))")
        for miss in (await db.execute(text(
                f"SELECT r.{column} AS target, jsonb_agg(r.id) AS ids FROM {rows} "
                f"AND r.{column} IS NOT NULL AND NOT EXISTS (SELECT 1 FROM {table} x "
                f"WHERE x.id = r.{column}) GROUP BY 1"), args)).fetchall():
            ids = from_jsonb(miss.ids)
            kept_by = await _merged_into(
                db, slug, str(miss.target), "crm_activities", column, ids)
            if kept_by:
                into[str(miss.target)] = kept_by
                continue
            lost += len(ids)
            await _hand_over(db, slug, str(miss.target), "links",
                             [{"t": "crm_activities", "c": column, "id": i} for i in ids])
    args["into"] = json.dumps(into)
    columns, values = await _columns(db, "crm_activities", kept, special)
    await db.execute(text(
        f"INSERT INTO crm_activities ({columns}) SELECT {values} FROM {rows} "
        "ON CONFLICT (id) DO NOTHING"), args)
    if lost:
        said.append(f"{lost:,} timeline {'entry' if lost == 1 else 'entries'} named another "
                    "record that is gone.")
    if entry.left_out:
        said.append(f"The {entry.left_out:,} oldest timeline entries were too many to keep.")


async def _put_pairs(db: Any, entity: Entity, entry: Any, said: list[str]) -> None:
    """The contacts of a deal, or the deals of a contact."""
    pairs = from_jsonb(entry.pairs) or []
    if not pairs:
        return
    other = "contacts" if entity is DEALS else "deals"
    column = _PAIR_COLUMN[other]
    there = {str(i) for i, in await db.execute(text(
        f"SELECT id FROM {ENTITIES[other].table} WHERE id = ANY(CAST(:ids AS uuid[]))"),
        {"ids": sorted({p[column] for p in pairs})})}
    missing = []
    used = {p[column] for p in pairs} & there
    into: dict[str, str] = {}
    for p in (p for p in pairs if p[column] not in there):
        target = p[column]
        kept_by = into.get(target) or await _merged_into(
            db, other, target, "crm_deal_contacts", column, [])
        if kept_by and kept_by not in used:
            # A contact that a merge took away: the deal has the one that stayed.
            used.add(kept_by)
            into[target] = kept_by
            await _merged_into(db, other, target, "crm_deal_contacts", column, [p["deal_id"]])
            continue
        await _hand_over(db, other, target, "pairs", [p])
        if not kept_by:
            missing.append(p)
    columns, values = await _columns(
        db, "crm_deal_contacts", {k for p in pairs for k in p},
        {"organization_id": "d.organization_id",
         column: f"COALESCE(CAST(CAST(:into AS jsonb) ->> CAST(r.{column} AS text) AS uuid), "
                 f"r.{column})",
         # A deal keeps the main contact that it has now.
         "is_primary": "COALESCE(r.is_primary, false) AND NOT EXISTS (SELECT 1 FROM "
                       "crm_deal_contacts x WHERE x.deal_id = r.deal_id AND x.is_primary)"})
    await db.execute(text(
        f"INSERT INTO crm_deal_contacts ({columns}) SELECT {values} FROM crm_deleted_records d, "
        "jsonb_array_elements(d.pairs) AS e(j), "
        "jsonb_populate_record(NULL::crm_deal_contacts, e.j) r WHERE d.id = CAST(:id AS uuid) "
        f"AND r.{_PAIR_COLUMN[entity.slug]} = d.record_id "
        f"AND r.{column} = ANY(CAST(:there AS uuid[])) ON CONFLICT DO NOTHING"),
        {"id": str(entry.id), "there": sorted(there | set(into)), "into": json.dumps(into)})
    if missing:
        noun = _NOUNS[other]
        said.append(f"{len(missing):,} {noun}{'' if len(missing) == 1 else 's'} of it "
                    f"{'is' if len(missing) == 1 else 'are'} gone, so "
                    f"{'that link is' if len(missing) == 1 else 'those links are'} not back.")


def _too_many(count: int) -> str:
    return (f"{count:,} {'link' if count == 1 else 'links'} to other records "
            f"{'was' if count == 1 else 'were'} too many to keep.")


async def _put_links(db: Any, entity: Entity, entry: Any, said: list[str]) -> None:
    """The values of other records that named this one. A record that names another
    one now keeps that, and one in the bin gets its value there."""
    groups: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    allowed = {*LINKS[entity.slug], ("crm_activities", entity.activity_column)}
    if entity is LEADS:
        allowed.add(("crm_deals", "first_touch"))
    for link in from_jsonb(entry.links) or []:
        if (link.get("t"), link.get("c")) in allowed:
            groups[(link["t"], link["c"])].append(link)
    lost = 0
    for (table, column), links in groups.items():
        args = {"org": _org(), "ids": [x["id"] for x in links], "record": str(entry.record_id)}
        if column == "first_touch":
            await db.execute(text(
                "UPDATE crm_deals AS t SET first_touch = e->'v' "
                "FROM jsonb_array_elements(CAST(:items AS jsonb)) AS e "
                "WHERE t.id = (e->>'id')::uuid AND t.first_touch IS NULL"),
                {"items": json.dumps(links)})
            # The same for a deal that is in the bin.
            await db.execute(text(
                "UPDATE crm_deleted_records AS b SET record = jsonb_set(b.record, "
                "'{first_touch}', e->'v') FROM jsonb_array_elements(CAST(:items AS jsonb)) "
                "AS e WHERE b.organization_id = CAST(:org AS uuid) AND b.entity = 'deals' "
                "AND b.record_id = (e->>'id')::uuid "
                "AND jsonb_typeof(b.record -> 'first_touch') IS DISTINCT FROM 'object'"),
                {"org": _org(), "items": json.dumps(links)})
            continue
        # A record that syncs with Zoho sends the link again.
        dirty = (", zoho_dirty = (zoho_dirty OR zoho_id IS NOT NULL)"
                 if table in _SLUG_OF else "")
        back = (await db.execute(text(
            f"UPDATE {table} SET {column} = CAST(:record AS uuid){dirty} "
            f"WHERE id = ANY(CAST(:ids AS uuid[])) AND {column} IS NULL"), args)).rowcount
        waits = 0
        if table in _SLUG_OF:
            waits = (await db.execute(text(
                "UPDATE crm_deleted_records SET record = jsonb_set(record, "
                f"'{{{column}}}', to_jsonb(CAST(:record AS text))) "
                "WHERE organization_id = CAST(:org AS uuid) AND entity = :entity "
                "AND record_id = ANY(CAST(:ids AS uuid[])) "
                f"AND record ->> '{column}' IS NULL"),
                {**args, "entity": _SLUG_OF[table]})).rowcount
        lost += max(0, len(set(args["ids"])) - int(back or 0) - int(waits or 0))
    if entry.links_left_out:
        said.append(_too_many(entry.links_left_out))
    if lost:
        said.append(f"{lost:,} {'record' if lost == 1 else 'records'} that named it "
                    f"{'is' if lost == 1 else 'are'} gone, or "
                    f"{'names' if lost == 1 else 'name'} another one now.")


class RestoreOut(BaseModel):
    entity: str
    record_id: str
    title: str
    #: What is not as it was, as sentences. Empty: all of it is back.
    said: list[str]


async def _entry(db: Any, entry_id: str) -> Any:
    """One row of the bin, held to the end of the transaction, or 404."""
    if await load_row(db, "crm_deleted_records", entry_id) is not None:
        row = (await db.execute(text(
            "SELECT id, entity, record_id, title, deleted_by, record, names, left_out, "
            f"links_left_out, pairs, links, merged FROM crm_deleted_records "
            f"WHERE {_MINE} AND {_FRESH} FOR UPDATE"),
            {"org": _org(), "id": entry_id})).first()
        if row is not None:
            return row
    raise _refuse(404, "not_in_bin", "This record is not in the Recycle bin now.")


async def merged_row(db: Any, entry_id: str) -> Any | None:
    """The row that a merge put in the bin, held to the end of the transaction, or
    None when it is gone (``merge.py``)."""
    return (await db.execute(text(
        f"SELECT entity, record_id, merged FROM crm_deleted_records WHERE {_MINE} "
        f"AND {_FRESH} AND merged IS NOT NULL FOR UPDATE"),
        {"org": _org(), "id": entry_id})).first()


async def restore_in(
    db: Any, entry_id: str, user: UserContext, *, merge: bool = False,
) -> RestoreOut:
    """Put one record back, in the open session *db*. A row of the bin that does not
    hold a record gives 409, and the caller's transaction rolls back. *merge*: the Undo
    of a merge calls, so a merged record comes back too."""
    try:
        return await _restore(db, entry_id, user, merge)
    except (DBAPIError, AttributeError, KeyError, TypeError, ValueError) as exc:
        # The class only. The text of a database error can hold a value.
        _log.warning("crm.recycle.restore_failed",
                     error_class=type(getattr(exc, "orig", exc)).__name__)
        raise _refuse(409, "not_restored", "This record could not be put back. Nothing "
                      "changed.") from None


async def _restore(db: Any, entry_id: str, user: UserContext, merge: bool) -> RestoreOut:
    await refuse_in_mirror_mode(db, "mirror_mode_recycle", _MIRROR, lock=True)
    entry = await _entry(db, entry_id)
    who = actor(user).lower()
    if not user.has_permission(ADMIN_PERMISSION) and (
            entry.deleted_by != who or not user.email):
        raise _refuse(404, "not_in_bin", "This record is not in the Recycle bin now.")
    if entry.merged is not None and not merge:
        raise _refuse(409, "merged", "This record was merged into another one. Undo that "
                      "merge in the Recycle bin.")
    entity = ENTITIES[entry.entity]
    await assert_writable(db, _org(), entity, creating=True)
    if await _there(db, entity.slug, entry.record_id):
        raise _refuse(409, "record_exists", "Your CRM has this record already.")
    # Read only. The INSERT takes each value from the stored row.
    old = {k: v for k, v in (from_jsonb(entry.record) or {}).items() if v is not None}
    said: list[str] = []
    over = await _plan(db, entity, entry, old, who, said)
    await _put_record(db, entity, entry, over)
    await _put_timeline(db, entity, entry, said)
    await _put_pairs(db, entity, entry, said)
    await _put_links(db, entity, entry, said)
    await db.execute(text(f"DELETE FROM crm_deleted_records WHERE {_MINE}"),
                     {"org": _org(), "id": entry_id})
    return RestoreOut(entity=entity.slug, record_id=str(entry.record_id), title=entry.title,
                      said=said)


# ── The routes ──────────────────────────────────────────────────────────────


class RecycleRow(BaseModel):
    id: str
    entity: str
    record_id: str
    title: str
    deleted_by: str
    deleted_at: str
    #: When it goes for good.
    goes_at: str
    timeline_count: int
    left_out: int
    links_left_out: int
    #: The change of the Change history that merged it into another record. The Undo of
    #: that change brings it back.
    merge_id: str | None = None


class RecycleOut(BaseModel):
    total: int
    #: False while the flag is off, or the CRM is a copy of Zoho. Then an admin can
    #: still delete a record for good, and nobody puts one back.
    can_restore: bool
    page: int
    page_size: int
    rows: list[RecycleRow]


@router.get("/recycle", response_model=RecycleOut, dependencies=_ADMIN)
async def list_recycle_bin(
    q: str = Query("", max_length=200), page: int = Query(1, ge=1, le=10_000),
    user: UserContext = Depends(get_current_user),
) -> RecycleOut:
    """What was deleted in the last 30 days, the newest first."""
    # ``records`` imports this module, so the import is here.
    from gateway.routes.crm.records import refuse_nul

    refuse_nul([("q", q)])
    where = f"organization_id = CAST(:org AS uuid) AND {_FRESH}"
    args: dict[str, Any] = {"org": _org()}
    words = " ".join(q.split())
    if words:
        where += " AND strpos(lower(title), lower(:q)) > 0"
        args["q"] = words
    async with _tenant_session() as db:
        can_restore = not await is_mirror_mode(db, _org())
        if not can_restore and not await _holds_rows(db):
            await refuse_in_mirror_mode(db, "mirror_mode_recycle", _MIRROR)
        total = (await db.execute(text(
            f"SELECT count(*) FROM crm_deleted_records WHERE {where}"), args)).scalar()
        rows = (await db.execute(text(
            "SELECT id, entity, record_id, title, deleted_by, deleted_at, timeline_count, left_out, "
            f"links_left_out, merged IS NOT NULL AS merged, "
            f"deleted_at + interval '{KEEP_DAYS} days' AS goes_at FROM crm_deleted_records "
            f"WHERE {where} ORDER BY deleted_at DESC NULLS LAST, id "
            f"LIMIT {PAGE_SIZE} OFFSET :skip"),
            {**args, "skip": (page - 1) * PAGE_SIZE})).fetchall()
        merges = {str(r.id): await change_log.open_change(
            db, "merge", change_log.CHANGE, str(r.id)) for r in rows if r.merged}
    can_restore = can_restore and flags.recycle_bin_allowed(_org())
    return RecycleOut(total=int(total or 0), can_restore=can_restore, page=page, page_size=PAGE_SIZE, rows=[
        RecycleRow(id=str(r.id), entity=r.entity, record_id=str(r.record_id), title=r.title, deleted_by=r.deleted_by,
                   deleted_at=wire(r.deleted_at), goes_at=wire(r.goes_at),
                   timeline_count=r.timeline_count, left_out=r.left_out,
                   links_left_out=r.links_left_out, merge_id=merges.get(str(r.id))) for r in rows])


@router.post("/recycle/{entry_id}/restore", response_model=RestoreOut,
             dependencies=[Depends(flags.require_crm_recycle_bin)])
async def restore_record(
    entry_id: str, user: UserContext = Depends(get_current_user),
) -> RestoreOut:
    """Put one record back. An admin, or the member who deleted it."""
    async with _tenant_session() as db:
        out = await restore_in(db, entry_id, user)
    _log.info("crm.recycle.restored", entity=out.entity, record_id=out.record_id)
    return out


@router.delete("/recycle/{entry_id}", status_code=204, dependencies=_ADMIN)
async def erase_record(
    entry_id: str, user: UserContext = Depends(get_current_user),
) -> Response:
    """Remove one record from the bin for good."""
    async with _tenant_session() as db:
        # In turn with a merge and with its Undo, so `pass_on` reads the last state.
        from gateway.routes.crm.imports import _TURN_SQL

        # The settings row first, as the start over takes it (task 7554).
        await is_mirror_mode(db, _org(), lock=True)
        await db.execute(text(_TURN_SQL), {"key": f"crm:import:{_org()}"})
        entry = await _entry(db, entry_id)
        if entry.merged is not None:
            # No later merge brings a value of this record back.
            await pass_on(db, entry_id, from_jsonb(entry.merged))
            await _keep_tags(db, entry.entity, entry_id, from_jsonb(entry.merged),
                             str(entry.record_id))
        # A merge into this record kept its old values for an Undo. They go too.
        await _forget_merges(db, str(entry.record_id))
        await db.execute(text(f"DELETE FROM crm_deleted_records WHERE {_MINE}"),
                         {"org": _org(), "id": entry_id})
        await _forget_rest(db, _org(), entry.entity, [str(entry.record_id)])
    _log.info("crm.recycle.erased", entry_id=entry_id)
    return Response(status_code=204)


__all__ = ["KEEP_DAYS", "clean_up", "keep", "restore_in"]
