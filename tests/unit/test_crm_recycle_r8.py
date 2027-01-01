"""R8 — the Recycle bin of the CRM (CRX rung 6d, task 6114).

Spec: ``project-docs/specs/crm_complete.md`` §12 6d. Code: ``routes/crm/recycle.py``.

What this proves against a REAL Postgres, as the NON-privileged role of the phase-4
rehearsal, through the real ``/crm`` router, with two organizations:

1. The migration runs again with no change, the table holds FORCE RLS, and the link
   lists of the code are the foreign keys of the database.
2. Dark: off the flag a delete is the delete of before and keeps nothing, each path is
   404, and ``GET /crm/mode`` says nothing.
3. A delete and a restore give each row of the record back as it was, on random CRMs.
4. A link to a record that is gone is dropped and named. It comes back with the record.
5. No list, search, board, report or count sees a deleted record.
6. Who: an admin, or the member who deleted it. Another org sees and changes nothing.
7. A restore overwrites nothing, and it uses the rule of the import for a stage, a
   pipeline or an owner that is gone.
8. A column that came later, or one that went, breaks no restore.
9. One entry has a size bound, and a row goes after 30 days.
10. A Mirror CRM has no bin. The delete that waits for Zoho is taken back.

Without the database every test here SKIPS, and the run reads green. A skip is not a
pass. The mutations that turn this file red are in the pull request.
"""

# ruff: noqa: F811 - the fixtures come in by import and are used as arguments
from __future__ import annotations

import asyncio
import json
import random
import subprocess
import uuid
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import get_settings
from gateway.routes.crm import recycle
from gateway.routes.crm.core import ENTITIES
from sqlalchemy import text

from tests.unit._tenant_ladder import HARNESS_POLICY, tenant_engine_scope
from tests.unit.test_crm_product_r8 import _admin, _app_dsn, _call, _member, _scalar
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

_ROOT = Path(__file__).resolve().parents[2]
BIN = "/crm/recycle"
_RECORDS = ("crm_leads", "crm_deals", "crm_contacts", "crm_companies")
_WIPE = ("crm_deleted_records", "crm_merged_ids", "crm_zoho_tombstones", "crm_status_changes", "crm_activities",
         "crm_deal_contacts", "crm_leads", "crm_deals", "crm_contacts", "crm_companies",
         "crm_pipeline_stages", "crm_lead_pipeline_stages", "crm_pipelines",
         "crm_lead_statuses", "crm_deal_statuses", "crm_lost_reasons", "crm_settings")


def _flag(monkeypatch: Any, value: str) -> None:
    monkeypatch.setattr(get_settings(), "crm_recycle_bin_orgs", value, raising=False)


@pytest.fixture
def ns(promoted, monkeypatch):
    """Two Native orgs with the CRM and the bin on, each with a set of stages."""
    from tests.unit._crm_fakes import crm_switch_on

    crm_switch_on(monkeypatch, "*")
    _flag(monkeypatch, "*")
    monkeypatch.setattr(get_settings(), "crm_touch_orgs", "*", raising=False)
    orgs = (promoted.org_a, promoted.org_b)

    def wipe(c: Any) -> None:
        for org in orgs:
            for table in _WIPE:
                c.execute(text(f"DELETE FROM {table} WHERE organization_id = "
                               "CAST(:o AS uuid)"), {"o": org})
            c.execute(text("DELETE FROM app_user WHERE email LIKE '%@bin.test'"))

    with promoted.admin_engine.begin() as c:
        wipe(c)
        for org in orgs:
            o = {"o": org}
            for sql in (
                "INSERT INTO crm_settings (organization_id, mode, access) "
                "VALUES (CAST(:o AS uuid), 'native', 'everyone')",
                "INSERT INTO crm_lead_statuses (organization_id, name, position, type, is_default)"
                " VALUES (CAST(:o AS uuid), 'New', 0, 'open', true), "
                "(CAST(:o AS uuid), 'Talking', 1, 'ongoing', false)",
                "INSERT INTO crm_deal_statuses (organization_id, name, position, type, is_default)"
                " VALUES (CAST(:o AS uuid), 'Qualify', 0, 'open', true), "
                "(CAST(:o AS uuid), 'Offer', 1, 'ongoing', false), "
                "(CAST(:o AS uuid), 'Won', 2, 'won', false)",
                "INSERT INTO crm_lost_reasons (organization_id, label) "
                "VALUES (CAST(:o AS uuid), 'Price')",
                "INSERT INTO crm_pipelines (organization_id, name, is_default) "
                "VALUES (CAST(:o AS uuid), 'Sales', true), (CAST(:o AS uuid), 'Service', false)",
            ):
                c.execute(text(sql), o)
            c.execute(text(
                "INSERT INTO crm_pipeline_stages (organization_id, pipeline_id, status_id, "
                "position) SELECT p.organization_id, p.id, s.id, s.position FROM crm_pipelines p "
                "JOIN crm_deal_statuses s ON s.organization_id = p.organization_id "
                "WHERE p.organization_id = CAST(:o AS uuid)"), o)
    yield promoted
    with promoted.admin_engine.begin() as c:
        wipe(c)


# ── The helpers ─────────────────────────────────────────────────────────────


def _run(p: Any, sql: str, **args: Any) -> Any:
    with p.admin_engine.begin() as c:
        got = c.execute(text(sql), args)
        return got.fetchall() if got.returns_rows else None


def _id(p: Any, org: str, table: str, name: str) -> str:
    column = "label" if table == "crm_lost_reasons" else "name"
    return str(_scalar(p, f"SELECT id FROM {table} WHERE organization_id = CAST(:o AS uuid) "
                          f"AND {column} = :n", o=org, n=name))


def _make(p: Any, org: str, table: str, **values: Any) -> str:
    """One record as the superuser, so it can hold any value."""
    if table == "crm_leads":
        values.setdefault("lead_name", "Asha")
        values.setdefault("status_id", _id(p, org, "crm_lead_statuses", "New"))
    elif table == "crm_deals":
        values.setdefault("name", "Pump")
        values.setdefault("status_id", _id(p, org, "crm_deal_statuses", "Qualify"))
        values.setdefault("pipeline_id", _id(p, org, "crm_pipelines", "Sales"))
    elif table == "crm_contacts":
        values.setdefault("first_name", "Ravi")
    elif table == "crm_companies":
        values.setdefault("name", "Acme")
    elif table == "crm_activities":
        values.setdefault("type", "note")
        values.setdefault("created_by", "a@x.test")
    values["organization_id"] = org
    kinds = {r[0]: r[1] for r in _run(
        p, "SELECT a.attname, format_type(a.atttypid, a.atttypmod) FROM pg_attribute a "
           "WHERE a.attrelid = to_regclass(:t) AND a.attnum > 0", t=table)}
    args = {k: json.dumps(v) if isinstance(v, dict) else v for k, v in values.items()}
    return str(_run(p, f"INSERT INTO {table} ({', '.join(args)}) VALUES "
                       f"({', '.join(f'CAST(:{k} AS {kinds[k]})' for k in args)}) "
                       f"RETURNING {'id' if table != 'crm_deal_contacts' else 'deal_id'}",
                    **args)[0][0])


def _row(p: Any, table: str, record_id: str) -> dict[str, Any] | None:
    found = _run(p, f"SELECT to_jsonb(t) FROM {table} t WHERE id = CAST(:i AS uuid)", i=record_id)
    return found[0][0] if found else None


#: What may differ after a restore: the sync sends a link again.
_SYNC = {"zoho_dirty"}


def _snapshot(p: Any, org: str) -> dict[str, list[Any]]:
    """Each row of the records, the timeline and the links of one org."""
    out = {}
    for table in (*_RECORDS, "crm_activities", "crm_deal_contacts", "crm_status_changes"):
        rows = [r[0] for r in _run(
            p, f"SELECT to_jsonb(t) FROM {table} t WHERE organization_id = CAST(:o AS uuid)",
            o=org)]
        out[table] = sorted(json.dumps({k: v for k, v in r.items() if k not in _SYNC},
                                       sort_keys=True) for r in rows)
    return out


async def _ok(p: Any, user: Any, method: str, path: str, status: int = 200) -> Any:
    r = await _call(p, user, method, path)
    assert r.status_code == status, r.text
    return r.json() if r.content else None


async def _delete(p: Any, org: str, slug: str, record_id: str, user: Any = None) -> str:
    """Delete through the route, and the id of the bin row."""
    done = await _ok(p, user or _admin(org), "DELETE", f"/crm/{slug}/{record_id}")
    return done["recycle_id"]


async def _back(p: Any, org: str, entry: str, user: Any = None) -> dict[str, Any]:
    return await _ok(p, user or _admin(org), "POST", f"{BIN}/{entry}/restore")


def _bin(p: Any, org: str) -> int:
    return int(_scalar(p, "SELECT count(*) FROM crm_deleted_records WHERE organization_id = "
                          "CAST(:o AS uuid)", o=org))


def _user(p: Any, org: str, email: str, status: str = "active") -> None:
    _run(p, "INSERT INTO app_user (email, display_name, status, organization_id) VALUES "
            "(:e, 'M', :s, CAST(:o AS uuid))", e=email, s=status, o=org)


# ── 1. The schema ───────────────────────────────────────────────────────────


@pytest.mark.parametrize("table", ["crm_deleted_records", "crm_merged_ids"])
def test_r8_the_migration_runs_again_and_forces_rls(ns, table) -> None:
    files = [f for f in (_ROOT / "infra" / "postgres").glob("*.sql")
             if f"CREATE TABLE IF NOT EXISTS {table}" in f.read_text(encoding="utf-8")]
    assert len(files) == 1
    dsn = ns.admin_engine.url.set(drivername="postgresql").render_as_string(hide_password=False)
    for _ in range(2):
        done = subprocess.run(["psql", dsn, "-v", "ON_ERROR_STOP=1", "-q", "-f", str(files[0])],
                              capture_output=True, text=True, check=False)
        assert done.returncode == 0, done.stderr
    flags = _run(ns, "SELECT relrowsecurity, relforcerowsecurity FROM pg_class "
                     "WHERE oid = to_regclass(:t)", t=table)[0]
    assert tuple(flags) == (True, True)
    policies = {r[0] for r in _run(ns, "SELECT policyname FROM pg_policies "
                                       "WHERE tablename = :t", t=table)}
    assert policies & {f"{table}_tenant_isolation", HARNESS_POLICY}


def test_r8_the_links_of_the_code_are_the_links_of_the_database(ns) -> None:
    """A new foreign key to a record fails here. Then a delete takes or clears rows
    that a restore does not give back. ``REBUILT_LINKS`` names the ones that a job
    writes again, and the bin never holds those."""
    keys = _run(ns, "SELECT c.conrelid::regclass::text, a.attname, "
                    "c.confrelid::regclass::text, c.confdeltype::text FROM pg_constraint c "
                    "JOIN pg_attribute a ON a.attrelid = c.conrelid AND a.attnum = c.conkey[1] "
                    "WHERE c.contype = 'f' AND c.confrelid::regclass::text = ANY(:t)",
                t=list(_RECORDS))
    slug = {e.table: s for s, e in ENTITIES.items()}
    cleared = {(slug[to], t, c) for t, c, to, how in keys if how == "n"}
    kept = {(s, t, c) for s, pairs in recycle.LINKS.items() for t, c in pairs}
    assert not kept & recycle.REBUILT_LINKS
    assert cleared == kept | recycle.REBUILT_LINKS
    assert {t for _, t, _ in recycle.REBUILT_LINKS} == {"email_thread_counterparts"}
    assert kept == {(to, ENTITIES[s].table, c) for s, refs in recycle.REFS.items()
                       for c, to in refs.items()}
    taken = {(slug[to], t, c) for t, c, to, how in keys if how == "c"}
    assert taken == {
        *((s, "crm_activities", c) for c, s in recycle.TIMELINE_REFS.items()),
        *((s, "crm_deal_contacts", c) for s, c in recycle._PAIR_COLUMN.items()),
    }
    assert {h for *_, h in keys} == {"n", "c"}


# ── 2. Dark ─────────────────────────────────────────────────────────────────


async def test_r8_off_the_flag_a_delete_is_the_delete_of_before(
        ns, app_engine, monkeypatch) -> None:
    """Mutations: no flag check in `keep`; the answer names the key off the flag."""
    lead = _make(ns, ns.org_a, "crm_leads")
    _flag(monkeypatch, ns.org_b)
    seen: list[str] = []
    real = recycle._keep_sql
    monkeypatch.setattr(recycle, "_keep_sql", lambda e: seen.append(e.slug) or real(e))
    done = await _ok(ns, _admin(ns.org_a), "DELETE", f"/crm/leads/{lead}")
    assert done == {"deleted": lead, "entity": "leads", "cascaded": {"crm_activities": 0},
                    "zoho_delete_queued": False}
    assert seen == [] and _bin(ns, ns.org_a) == 0
    for user in (_admin(ns.org_a), _member(ns.org_a)):
        for method, path in (("GET", BIN), ("POST", f"{BIN}/{uuid.uuid4()}/restore"),
                             ("DELETE", f"{BIN}/{uuid.uuid4()}")):
            assert (await _call(ns, user, method, path)).status_code == 404
    assert "recycle" not in await _ok(ns, _admin(ns.org_a), "GET", "/crm/mode")
    assert (await _ok(ns, _admin(ns.org_b), "GET", "/crm/mode"))["recycle"] is True


# ── 3. The same again ───────────────────────────────────────────────────────


def _crm(p: Any, org: str, rng: random.Random) -> dict[str, list[str]]:
    """A random CRM with each kind of link."""
    ids: dict[str, list[str]] = {"organizations": [], "contacts": [], "leads": [], "deals": []}

    def pick(slug: str) -> str | None:
        return rng.choice([*ids[slug], None]) if ids[slug] else None

    for n in range(3):
        ids["organizations"].append(_make(
            p, org, "crm_companies", name=f"Co {n}", address={"city": "Pune"},
            annual_revenue="987654321012.34"))
    for n in range(4):
        ids["contacts"].append(_make(p, org, "crm_contacts", first_name=f"P{n}",
                                     company_id=pick("organizations"), custom={"k": [1, "é"]}))
    for n in range(4):
        ids["leads"].append(_make(
            p, org, "crm_leads", lead_name=f"L{n}", lead_source="Web",
            first_touch={"tag": "web", "at": "2026-10-01T00:00:00+00:00"},
            latest_touch={"tag": "expo", "at": "2026-10-02T00:00:00+00:00"},
            converted_contact_id=pick("contacts"),
            converted_organization_id=pick("organizations")))
    for n in range(4):
        ids["deals"].append(_make(
            p, org, "crm_deals", name=f"D{n}", amount="999999999999.99", currency="INR",
            lead_id=pick("leads"), company_id=pick("organizations"),
            closed_at="2026-11-01T10:11:12.123456+00:00", lost_note="x\ny"))
    for deal in ids["deals"]:
        for n, contact in enumerate(rng.sample(ids["contacts"], rng.randint(0, 3))):
            _make(p, org, "crm_deal_contacts", deal_id=deal, contact_id=contact,
                  is_primary=n == 0, role="Buyer")
    # The touch that a convert copies from the lead to its deal (CRX 2a).
    _run(p, "UPDATE crm_deals d SET first_touch = l.first_touch FROM crm_leads l "
            "WHERE l.id = d.lead_id AND d.organization_id = CAST(:o AS uuid)", o=org)
    for lead in ids["leads"]:
        _run(p, "UPDATE crm_leads SET converted_deal_id = CAST(:d AS uuid) WHERE id = "
                "CAST(:i AS uuid)", d=pick("deals"), i=lead)
    for _ in range(12):
        links = {"lead_id": pick("leads"), "deal_id": pick("deals"),
                 "contact_id": pick("contacts"), "company_id": pick("organizations")}
        if any(links.values()):
            _make(p, org, "crm_activities", subject="Call", body="it's « 100% »",
                  meta={"a": 1.50}, **links)
    _run(p, "INSERT INTO crm_status_changes (organization_id, entity_type, entity_id, to_status, "
            "changed_by, event) VALUES (CAST(:o AS uuid), 'lead', CAST(:i AS uuid), 'New', "
            "'x', 'entered')", o=org, i=ids["leads"][0])
    return ids


@pytest.mark.parametrize("seed", [1, 2, 3, 4])
async def test_r8_a_restore_gives_each_row_back_as_it_was(ns, app_engine, seed) -> None:
    """One record of each kind, out and in. Mutations: no timeline, no pairs, no links,
    no touch; a new id; a value through Python (the revenue loses its last digits)."""
    rng = random.Random(seed)
    ids = _crm(ns, ns.org_a, rng)
    _crm(ns, ns.org_b, random.Random(seed))
    before, other = _snapshot(ns, ns.org_a), _snapshot(ns, ns.org_b)
    for slug in ("leads", "deals", "contacts", "organizations"):
        for record in ids[slug]:
            entry = await _delete(ns, ns.org_a, slug, record)
            assert _row(ns, ENTITIES[slug].table, record) is None
            assert _snapshot(ns, ns.org_a) != before
            got = await _back(ns, ns.org_a, entry)
            assert got["record_id"] == record and got["entity"] == slug
            assert got["said"] == []
            assert _snapshot(ns, ns.org_a) == before, (slug, seed)
    assert _bin(ns, ns.org_a) == 0 and _snapshot(ns, ns.org_b) == other


@pytest.mark.parametrize("seed", range(6))
async def test_r8_many_deletes_come_back_in_any_order(ns, app_engine, seed) -> None:
    """Records that name each other go and come back in two random orders. Each link of
    a record to a record is there again. Mutation: no `_hand_over`."""
    rng = random.Random(seed)
    ids = _crm(ns, ns.org_a, rng)
    links = ("crm_contacts", "crm_deals", "crm_leads", "crm_companies", "crm_deal_contacts")
    before = {t: v for t, v in _snapshot(ns, ns.org_a).items() if t in links}
    going = [(s, r) for s in ids for r in rng.sample(ids[s], 2)]
    rng.shuffle(going)
    entries = [await _delete(ns, ns.org_a, s, r) for s, r in going]
    rng.shuffle(entries)
    for entry in entries:
        await _back(ns, ns.org_a, entry)
    after = _snapshot(ns, ns.org_a)

    def plain(rows: list[str]) -> list[str]:
        # The touch of a deal, and which contact is the main one, depend on the order.
        return sorted(json.dumps({k: v for k, v in json.loads(r).items()
                                  if k not in ("first_touch", "is_primary")}) for r in rows)

    for table in links:
        assert plain(after[table]) == plain(before[table]), (table, seed)


# ── 4. A link that is gone ──────────────────────────────────────────────────


async def test_r8_a_link_to_a_record_that_is_gone_is_dropped_and_named(ns, app_engine) -> None:
    company = _make(ns, ns.org_a, "crm_companies")
    contact = _make(ns, ns.org_a, "crm_contacts", company_id=company)
    deal = _make(ns, ns.org_a, "crm_deals", company_id=company)
    _make(ns, ns.org_a, "crm_deal_contacts", deal_id=deal, contact_id=contact)
    note = _make(ns, ns.org_a, "crm_activities", deal_id=deal, contact_id=contact)
    entry = await _delete(ns, ns.org_a, "deals", deal)
    gone = [await _delete(ns, ns.org_a, "organizations", company),
            await _delete(ns, ns.org_a, "contacts", contact)]
    # One waits in the bin, and one goes for good.
    await _ok(ns, _admin(ns.org_a), "DELETE", f"{BIN}/{gone[1]}", 204)
    got = await _back(ns, ns.org_a, entry)
    assert got["said"] == [
        "Its company, Acme, is in the Recycle bin too. Put it back, and the two are linked again.",
        "1 timeline entry named another record that is gone.",
        "1 contact of it is gone, so that link is not back.",
    ]
    assert _row(ns, "crm_deals", deal)["company_id"] is None
    assert _row(ns, "crm_activities", note)["contact_id"] is None
    assert _row(ns, "crm_activities", note)["deal_id"] == deal
    # The contact of the company is the one that went for good.
    assert (await _back(ns, ns.org_a, gone[0]))["said"] == [
        "1 record that named it is gone, or names another one now."]
    assert _row(ns, "crm_deals", deal)["company_id"] == company


async def test_r8_a_link_of_another_record_is_never_overwritten(ns, app_engine) -> None:
    """Mutation: no `IS NULL` in the write of a link."""
    first, second = (_make(ns, ns.org_a, "crm_companies", name=n) for n in "AB")
    contact = _make(ns, ns.org_a, "crm_contacts", company_id=first)
    entry = await _delete(ns, ns.org_a, "organizations", first)
    _run(ns, "UPDATE crm_contacts SET company_id = CAST(:c AS uuid) WHERE id = CAST(:i AS uuid)",
         c=second, i=contact)
    got = await _back(ns, ns.org_a, entry)
    assert got["said"] == ["1 record that named it is gone, or names another one now."]
    assert _row(ns, "crm_contacts", contact)["company_id"] == second


@pytest.mark.parametrize("by", ["lead_id", "converted_deal_id"])
@pytest.mark.parametrize("end", ["erased", "back"])
async def test_r8_the_touch_of_an_erased_lead_is_nowhere(ns, app_engine, by, end) -> None:
    """DPDP. The deal goes first, then its lead. The copy in the row of the deal goes to
    the row of the lead. So an erase of the lead leaves no copy, and a restore of both
    gives it back. Mutations: no `forget_touches`; no read of the deals in the bin."""
    o, touch = ns.org_a, {"tag": "secret-tag", "at": "2026-10-01T00:00:00+00:00"}
    lead = _make(ns, o, "crm_leads", first_touch=touch)
    other = _make(ns, o, "crm_deals", first_touch={"tag": "own", "at": touch["at"]})
    deal = _make(ns, o, "crm_deals", first_touch=touch,
                 **({"lead_id": lead} if by == "lead_id" else {}))
    if by == "converted_deal_id":
        _run(ns, "UPDATE crm_leads SET converted_deal_id = CAST(:d AS uuid) "
                 "WHERE id = CAST(:i AS uuid)", d=deal, i=lead)
    d = await _delete(ns, o, "deals", deal)
    d2 = await _delete(ns, o, "deals", other)
    gone = await _delete(ns, o, "leads", lead)
    held = ("SELECT entity FROM crm_deleted_records WHERE "
            "strpos(record::text || links::text, 'secret-tag') > 0")
    assert [r[0] for r in _run(ns, held)] == ["leads"]
    if end == "erased":
        await _ok(ns, _admin(o), "DELETE", f"{BIN}/{gone}", 204)
        await _back(ns, o, d)
        assert _row(ns, "crm_deals", deal)["first_touch"] is None
    else:
        await _back(ns, o, gone)
        await _back(ns, o, d)
        assert _row(ns, "crm_deals", deal)["first_touch"] == touch
    await _back(ns, o, d2)
    assert _row(ns, "crm_deals", other)["first_touch"]["tag"] == "own"


async def test_r8_a_touch_in_an_old_bin_row_does_not_come_back(ns, app_engine) -> None:
    """The belt of the restore: the lead is gone, and the row of the deal still holds
    the touch. Mutation: no check of `lead_id` in the plan."""
    o, touch = ns.org_a, {"tag": "t", "at": "2026-10-01T00:00:00+00:00"}
    for erased in (True, False):
        lead = _make(ns, o, "crm_leads")  # with no touch, so nothing clears the copy
        deal = _make(ns, o, "crm_deals", lead_id=lead, first_touch=touch)
        d = await _delete(ns, o, "deals", deal)
        gone = await _delete(ns, o, "leads", lead)
        if erased:
            await _ok(ns, _admin(o), "DELETE", f"{BIN}/{gone}", 204)
        await _back(ns, o, d)
        assert _row(ns, "crm_deals", deal)["first_touch"] is None
        if not erased:
            await _back(ns, o, gone)
            assert _row(ns, "crm_deals", deal)["first_touch"] == touch
            assert _row(ns, "crm_deals", deal)["lead_id"] == lead


async def test_r8_a_note_in_flight_waits_and_is_kept(ns, app_engine) -> None:
    """A note that another session writes just before the delete is in the bin.
    Mutation: `lock=binned` out of `records.delete_record`."""
    o = ns.org_a
    lead = _make(ns, o, "crm_leads")
    with ns.admin_engine.connect() as c:
        tx = c.begin()
        c.execute(text("INSERT INTO crm_activities (organization_id, lead_id, type, created_by) "
                       "VALUES (CAST(:o AS uuid), CAST(:l AS uuid), 'note', 'x')"),
                  {"o": o, "l": lead})
        going = asyncio.ensure_future(_call(ns, _admin(o), "DELETE", f"/crm/leads/{lead}"))
        # Until the delete waits for a lock, or it is done.
        for _ in range(200):
            if going.done() or _scalar(ns, "SELECT count(*) FROM pg_locks l JOIN "
                                           "pg_stat_activity a USING (pid) WHERE NOT l.granted "
                                           "AND a.datname = current_database()"):
                break
            await asyncio.sleep(0.05)
        tx.commit()
        r = await asyncio.wait_for(going, 60)
    assert r.status_code == 200, r.text
    assert _scalar(ns, "SELECT timeline_count FROM crm_deleted_records") == 1


@pytest.mark.parametrize("broken", [
    "record = '[1]'", "record = '\"x\"'", "pairs = '[{\"deal_id\": \"x\"}]'", "pairs = '[1]'",
    "links = '[1]'", "timeline = '{}'"])
async def test_r8_a_broken_row_gives_409(ns, app_engine, broken) -> None:
    """Mutations: a narrower `except` in `restore_in`."""
    o = ns.org_a
    lead = _make(ns, o, "crm_leads")
    entry = await _delete(ns, o, "leads", lead)
    _run(ns, f"UPDATE crm_deleted_records SET {broken}")
    r = await _call(ns, _admin(o), "POST", f"{BIN}/{entry}/restore")
    assert r.status_code == 409, r.text
    assert _row(ns, "crm_leads", lead) is None and _bin(ns, o) == 1


async def test_r8_a_record_comes_back_to_the_org_of_the_caller(ns, app_engine) -> None:
    """Mutation: no `organization_id` in `_plan`."""
    o = ns.org_a
    lead = _make(ns, o, "crm_leads")
    entry = await _delete(ns, o, "leads", lead)
    _run(ns, "UPDATE crm_deleted_records SET record = record || "
             "jsonb_build_object('organization_id', CAST(:b AS text))", b=ns.org_b)
    await _back(ns, o, entry)
    assert _row(ns, "crm_leads", lead)["organization_id"] == o


# ── 5. Nothing sees it ──────────────────────────────────────────────────────


async def test_r8_no_read_sees_a_deleted_record(ns, app_engine) -> None:
    deal = _make(ns, ns.org_a, "crm_deals", name="Zebra pump", amount=700)
    lead = _make(ns, ns.org_a, "crm_leads", lead_name="Zebra lead")
    for slug, record in (("deals", deal), ("leads", lead)):
        assert await _delete(ns, ns.org_a, slug, record)
    reads = ["/crm/deals?q=Zebra", "/crm/leads?q=Zebra", "/crm/pipeline", "/crm/reports/pipeline",
             "/crm/reports/win-loss", "/crm/reports/owners", "/crm/home",
             "/crm/aggregate?entity=deals&metric=count"]
    answers = [await _call(ns, _admin(ns.org_a), "GET", path) for path in reads]
    assert answers[0].status_code == answers[1].status_code == 200
    for path, r in zip(reads, answers, strict=True):
        assert "Zebra" not in r.text and deal not in r.text and lead not in r.text, path
    for slug, record in (("deals", deal), ("leads", lead)):
        assert (await _call(ns, _admin(ns.org_a), "GET",
                            f"/crm/{slug}/{record}")).status_code == 404


# ── 6. Who ──────────────────────────────────────────────────────────────────


async def test_r8_an_admin_or_who_deleted_it(ns, app_engine) -> None:
    """Mutations: no admin gate on the list or on the erase; a member may restore what
    another person deleted."""
    admin, member = _admin(ns.org_a), _member(ns.org_a)
    mine = await _delete(ns, ns.org_a, "leads", _make(ns, ns.org_a, "crm_leads"), member)
    theirs = await _delete(ns, ns.org_a, "leads", _make(ns, ns.org_a, "crm_leads"))
    assert (await _call(ns, member, "GET", BIN)).status_code == 403
    assert (await _call(ns, member, "DELETE", f"{BIN}/{mine}")).status_code == 403
    assert (await _call(ns, member, "POST", f"{BIN}/{theirs}/restore")).status_code == 404
    await _back(ns, ns.org_a, mine, member)
    again = await _delete(ns, ns.org_a, "leads", _make(ns, ns.org_a, "crm_leads"), member)
    await _back(ns, ns.org_a, again, admin)
    page = await _ok(ns, admin, "GET", BIN)
    assert [r["id"] for r in page["rows"]] == [theirs] and page["total"] == 1
    row = page["rows"][0]
    assert row["deleted_by"] == admin.email and row["title"] == "Asha"
    assert row["goes_at"][:10] > row["deleted_at"][:10]
    assert (await _ok(ns, admin, "GET", f"{BIN}?q=ash"))["total"] == 1
    assert (await _ok(ns, admin, "GET", f"{BIN}?q=100%25"))["total"] == 0


async def test_r8_another_org_sees_and_changes_nothing(ns, app_engine) -> None:
    lead = _make(ns, ns.org_a, "crm_leads")
    entry = await _delete(ns, ns.org_a, "leads", lead)
    other = _admin(ns.org_b)
    assert (await _ok(ns, other, "GET", BIN))["rows"] == []
    assert (await _call(ns, other, "POST", f"{BIN}/{entry}/restore")).status_code == 404
    assert (await _call(ns, other, "DELETE", f"{BIN}/{entry}")).status_code == 404
    assert _bin(ns, ns.org_a) == 1 and _bin(ns, ns.org_b) == 0
    await _back(ns, ns.org_a, entry)
    assert _row(ns, "crm_leads", lead)["organization_id"] == ns.org_a


@pytest.mark.parametrize("how", ["off", "mirror"])
async def test_r8_an_admin_can_erase_while_the_bin_is_closed(
        ns, app_engine, monkeypatch, how) -> None:
    """A request to erase a person works after the flag goes off, and after a move to
    Mirror. Nothing comes back then. A member, and another org, get what they got."""
    o = ns.org_a
    entry = await _delete(ns, o, "leads", _make(ns, o, "crm_leads"), _member(o))
    if how == "off":
        _flag(monkeypatch, "")
    else:
        _run(ns, "UPDATE crm_settings SET mode = 'mirror' WHERE organization_id = "
                 "CAST(:o AS uuid)", o=o)
    page = await _ok(ns, _admin(o), "GET", BIN)
    assert page["can_restore"] is False and [r["id"] for r in page["rows"]] == [entry]
    closed = 404 if how == "off" else 409
    for user in (_admin(o), _member(o)):
        r = await _call(ns, user, "POST", f"{BIN}/{entry}/restore")
        assert r.status_code == closed
    for method, path in (("GET", BIN), ("DELETE", f"{BIN}/{entry}")):
        assert (await _call(ns, _member(o), method, path)).status_code in (403, 404)
        if how == "off":
            assert (await _call(ns, _admin(ns.org_b), method, path)).status_code == 404
    assert _bin(ns, o) == 1
    await _ok(ns, _admin(o), "DELETE", f"{BIN}/{entry}", 204)
    assert (await _call(ns, _admin(o), "GET", BIN)).status_code == closed


async def test_r8_an_admin_erases_one_record_at_once(ns, app_engine) -> None:
    entry = await _delete(ns, ns.org_a, "leads", _make(ns, ns.org_a, "crm_leads"))
    stays = await _delete(ns, ns.org_a, "leads", _make(ns, ns.org_a, "crm_leads"))
    await _ok(ns, _admin(ns.org_a), "DELETE", f"{BIN}/{entry}", 204)
    assert [str(r[0]) for r in _run(ns, "SELECT id FROM crm_deleted_records WHERE "
                                        "organization_id = CAST(:o AS uuid)", o=ns.org_a)] == [stays]
    for path in (entry, "nonsense", str(uuid.uuid4())):
        for method, tail in (("DELETE", ""), ("POST", "/restore")):
            r = await _call(ns, _admin(ns.org_a), method, f"{BIN}/{path}{tail}")
            assert r.status_code == 404, (path, r.text)


# ── 7. The state of now ─────────────────────────────────────────────────────


async def test_r8_a_second_restore_and_a_record_that_is_there(ns, app_engine) -> None:
    """Mutation: no check for a record with that id."""
    lead = _make(ns, ns.org_a, "crm_leads")
    entry = await _delete(ns, ns.org_a, "leads", lead)
    await _back(ns, ns.org_a, entry)
    r = await _call(ns, _admin(ns.org_a), "POST", f"{BIN}/{entry}/restore")
    assert r.status_code == 404 and r.json()["detail"]["code"] == "not_in_bin"
    entry = await _delete(ns, ns.org_a, "leads", lead)
    _make(ns, ns.org_a, "crm_leads", id=lead, lead_name="New one")
    r = await _call(ns, _admin(ns.org_a), "POST", f"{BIN}/{entry}/restore")
    assert r.status_code == 409 and r.json()["detail"]["code"] == "record_exists"
    assert _row(ns, "crm_leads", lead)["lead_name"] == "New one" and _bin(ns, ns.org_a) == 1
    # The id is of another company: the row level security hides it from the check.
    _run(ns, "UPDATE crm_leads SET organization_id = CAST(:o AS uuid), status_id = "
             "CAST(:s AS uuid) WHERE id = CAST(:i AS uuid)", o=ns.org_b, i=lead,
         s=_id(ns, ns.org_b, "crm_lead_statuses", "New"))
    r = await _call(ns, _admin(ns.org_a), "POST", f"{BIN}/{entry}/restore")
    assert r.status_code == 409 and r.json()["detail"]["code"] == "not_restored"
    assert _row(ns, "crm_leads", lead)["lead_name"] == "New one" and _bin(ns, ns.org_a) == 1


async def test_r8_a_stage_a_pipeline_and_a_reason_that_are_gone(ns, app_engine) -> None:
    o = ns.org_a
    service, won = _id(ns, o, "crm_pipelines", "Service"), _id(ns, o, "crm_deal_statuses", "Won")
    reason = _id(ns, o, "crm_lost_reasons", "Price")
    deal = _make(ns, o, "crm_deals", pipeline_id=service, status_id=won, lost_reason_id=reason,
                 closed_at="2026-11-01T00:00:00+00:00")
    other = _make(ns, o, "crm_deals", lost_reason_id=reason)
    lead = _make(ns, o, "crm_leads", status_id=_id(ns, o, "crm_lead_statuses", "Talking"))
    entries = [await _delete(ns, o, s, r) for s, r in
               (("deals", deal), ("deals", other), ("leads", lead))]
    for sql in ("DELETE FROM crm_pipelines WHERE name = 'Service'",
                "DELETE FROM crm_pipeline_stages WHERE status_id = CAST(:w AS uuid)",
                "DELETE FROM crm_deal_statuses WHERE id = CAST(:w AS uuid)",
                "DELETE FROM crm_lost_reasons WHERE id = CAST(:r AS uuid)",
                "DELETE FROM crm_lead_statuses WHERE name = 'Talking' AND organization_id = "
                "CAST(:o AS uuid)"):
        _run(ns, sql, **{k: v for k, v in (("w", won), ("r", reason), ("o", o))
                         if f":{k} " in sql})
    assert (await _back(ns, o, entries[0]))["said"] == [
        "The pipeline Service is gone, so it is in the default one.",
        "The stage Won is gone, so it starts in Qualify."]
    row = _row(ns, "crm_deals", deal)
    assert row["pipeline_id"] == _id(ns, o, "crm_pipelines", "Sales")
    assert row["status_id"] == _id(ns, o, "crm_deal_statuses", "Qualify")
    assert row["closed_at"] is None and row["lost_reason_id"] is None
    assert (await _back(ns, o, entries[1]))["said"] == [
        "The lost reason Price is gone, so it has none."]
    assert (await _back(ns, o, entries[2]))["said"] == [
        "The stage Talking is gone, so it starts in New."]


async def test_r8_a_stage_that_its_pipeline_dropped(ns, app_engine) -> None:
    """Mutation: only the stage itself is checked."""
    o = ns.org_a
    offer = _id(ns, o, "crm_deal_statuses", "Offer")
    entry = await _delete(ns, o, "deals", _make(ns, o, "crm_deals", status_id=offer))
    _run(ns, "DELETE FROM crm_pipeline_stages WHERE status_id = CAST(:s AS uuid)", s=offer)
    got = await _back(ns, o, entry)
    assert got["said"] == ["The stage Offer is gone, so it starts in Qualify."]


async def test_r8_an_owner_who_left_and_one_who_never_was_a_member(ns, app_engine) -> None:
    """Mutations: the owner stays; an owner of Zoho changes too."""
    o = ns.org_a
    _user(ns, o, "left@bin.test")
    _user(ns, o, "here@bin.test")
    leads = {e: _make(ns, o, "crm_leads", owner_email=e)
             for e in ("Left@bin.test", "here@bin.test", "zoho@bin.test")}
    entries = {e: await _delete(ns, o, "leads", i) for e, i in leads.items()}
    _run(ns, "UPDATE app_user SET status = 'removed' WHERE email = 'left@bin.test'")
    said = {e: (await _back(ns, o, x))["said"] for e, x in entries.items()}
    assert said == {"Left@bin.test": ["Left@bin.test is not a member of your company now, so "
                                      "you are the owner."],
                    "here@bin.test": [], "zoho@bin.test": []}
    owners = {e: _row(ns, "crm_leads", i)["owner_email"] for e, i in leads.items()}
    assert owners == {"Left@bin.test": _admin(o).email.lower(), "here@bin.test": "here@bin.test",
                      "zoho@bin.test": "zoho@bin.test"}


# ── 8. The columns of now ───────────────────────────────────────────────────


async def test_r8_a_column_that_came_or_went_breaks_no_restore(ns, app_engine) -> None:
    """The bin row holds a column that is gone, and it lacks two that came later: one
    with a default and NOT NULL, one with none. Mutation: each key of the row is a
    column of the INSERT."""
    o = ns.org_a
    lead = _make(ns, o, "crm_leads")
    _make(ns, o, "crm_activities", lead_id=lead)
    entry = await _delete(ns, o, "leads", lead)
    # `source` was empty then, and it may not be empty now.
    _run(ns, "UPDATE crm_deleted_records SET record = (record - 'custom' - 'latest_touch') "
             "|| '{\"old_column\": 5, \"source\": null}'::jsonb, timeline = jsonb_build_array("
             "(timeline->0) - 'custom' || '{\"old_column\": 5}'::jsonb)")
    _run(ns, "ALTER TABLE crm_leads ADD COLUMN zz_later TEXT DEFAULT 'x'")
    try:
        got = await _back(ns, o, entry)
        row = _row(ns, "crm_leads", lead)
    finally:
        _run(ns, "ALTER TABLE crm_leads DROP COLUMN zz_later")
    assert got["said"] == [] and "old_column" not in row and row["zz_later"] == "x"
    assert (row["source"], row["custom"], row["latest_touch"]) == ("manual", {}, None)
    assert _run(ns, "SELECT custom FROM crm_activities WHERE lead_id = CAST(:i AS uuid)",
                i=lead)[0][0] == {}


# ── 9. The size, and the clean-up ───────────────────────────────────────────


async def test_r8_one_entry_has_a_bound(ns, app_engine, monkeypatch) -> None:
    """Mutations: no row bound, no byte bound, no bound of the record."""
    o = ns.org_a
    monkeypatch.setattr(recycle, "MAX_ROWS", 3)

    def lead_with(count: int, body: str = "x") -> str:
        lead = _make(ns, o, "crm_leads")
        for n in range(count):
            _make(ns, o, "crm_activities", lead_id=lead, subject=f"N{n}", body=body,
                  occurred_at=f"2026-10-{n + 1:02d}T00:00:00+00:00")
        return lead

    lead = lead_with(5)
    entry = await _delete(ns, o, "leads", lead)
    row = (await _ok(ns, _admin(o), "GET", BIN))["rows"][0]
    assert (row["timeline_count"], row["left_out"]) == (3, 2)
    assert (await _back(ns, o, entry))["said"] == [
        "The 2 oldest timeline entries were too many to keep."]
    assert sorted(r[0] for r in _run(ns, "SELECT subject FROM crm_activities WHERE lead_id = "
                                         "CAST(:i AS uuid)", i=lead)) == ["N2", "N3", "N4"]
    monkeypatch.setattr(recycle, "MAX_BYTES", 5_000)
    await _delete(ns, o, "leads", lead_with(3, "y" * 2_000))
    row = (await _ok(ns, _admin(o), "GET", BIN))["rows"][0]
    assert (row["timeline_count"], row["left_out"]) == (1, 2)
    # The links of a company, and the contacts of a deal.
    monkeypatch.setattr(recycle, "MAX_LINKS", 2)
    company, deal = _make(ns, o, "crm_companies"), _make(ns, o, "crm_deals")
    for _ in range(3):
        person = _make(ns, o, "crm_contacts", company_id=company)
        _make(ns, o, "crm_deal_contacts", deal_id=deal, contact_id=person)
    for slug, record in (("organizations", company), ("deals", deal)):
        entry = await _delete(ns, o, slug, record)
        row = (await _ok(ns, _admin(o), "GET", BIN))["rows"][0]
        assert row["links_left_out"] == 1
        assert (await _back(ns, o, entry))["said"] == [
            "1 link to other records was too many to keep."]
    monkeypatch.setattr(recycle, "MAX_RECORD", 100)
    was = _bin(ns, o)
    lead = _make(ns, o, "crm_leads")
    done = await _ok(ns, _admin(o), "DELETE", f"/crm/leads/{lead}")
    assert "recycle_id" not in done and _bin(ns, o) == was
    assert _row(ns, "crm_leads", lead) is None


async def test_r8_a_row_goes_after_thirty_days(ns, app_engine, monkeypatch) -> None:
    """A row of 30 days does not show and does not come back. The daily job removes it,
    in a company off the flag too, and when the work before it fails."""
    from gateway.routes.crm import import_job, imports

    old = await _delete(ns, ns.org_a, "leads", _make(ns, ns.org_a, "crm_leads"))
    new = await _delete(ns, ns.org_a, "leads", _make(ns, ns.org_a, "crm_leads"))
    await _delete(ns, ns.org_b, "leads", _make(ns, ns.org_b, "crm_leads"))
    _run(ns, "UPDATE crm_deleted_records SET deleted_at = now() - interval '30 days 1 minute' "
             "WHERE id = CAST(:i AS uuid) OR organization_id = CAST(:b AS uuid)",
         i=old, b=ns.org_b)
    _run(ns, "UPDATE crm_deleted_records SET deleted_at = now() - interval '29 days' "
             "WHERE id = CAST(:i AS uuid)", i=new)
    assert [r["id"] for r in (await _ok(ns, _admin(ns.org_a), "GET", BIN))["rows"]] == [new]
    assert (await _call(ns, _admin(ns.org_a), "POST", f"{BIN}/{old}/restore")).status_code == 404
    _flag(monkeypatch, "")

    async def orgs() -> list[str]:
        return [ns.org_a, ns.org_b]

    async def fails(_org: str) -> None:
        raise RuntimeError("no")

    monkeypatch.setattr(import_job, "_orgs", orgs)
    monkeypatch.setattr(imports, "clean_up", fails)
    async with tenant_engine_scope(_app_dsn(ns)):
        await import_job.run_tick(clean=False)
        assert _bin(ns, ns.org_a) == 2
        await import_job.run_tick(clean=True)
    assert _bin(ns, ns.org_a) == 1 and _bin(ns, ns.org_b) == 0


def _pairs(p: Any, org: str) -> dict[str, str]:
    """BRAIN-12b: the ids of the merges that the bin forgot."""
    return {str(g): str(k) for g, k in _run(p, "SELECT gone_id, kept_id FROM crm_merged_ids "
                                               "WHERE organization_id = CAST(:o AS uuid)", o=org)}


def _old_merge(p: Any, org: str, gone: str, kept: Any, days: int = 31) -> None:
    """A row of the bin that a merge of *days* ago left."""
    _run(p, "INSERT INTO crm_deleted_records (organization_id, entity, record_id, title, "
            "deleted_by, record, merged, deleted_at) VALUES (CAST(:o AS uuid), 'leads', "
            "CAST(:g AS uuid), 'A', 'a@bin.test', '{}'::jsonb, "
            "jsonb_build_object('kept', CAST(:k AS text)), now() - CAST(:d AS int) * interval '1 day')",
         o=org, g=gone, k=kept, d=days)


async def _clean(p: Any, *orgs: str) -> None:
    async with tenant_engine_scope(_app_dsn(p)):
        for org in orgs:
            await recycle.clean_up(org)


async def test_r8_the_cleanup_keeps_the_ids_of_a_merge(ns, app_engine, monkeypatch) -> None:
    """BRAIN-12b. An org off each flag too. A row with no merge or with an odd ``kept`` leaves
    nothing, and it never stops the delete. Of two merges of one id, the newest counts.
    Mutations: no test of the UUID; no DISTINCT; the older one wins; no time in the conflict."""
    _flag(monkeypatch, "")
    o, live, other = ns.org_a, _make(ns, ns.org_a, "crm_leads"), _make(ns, ns.org_a, "crm_leads")
    gone, twice, odd, none, self_, fresh = (str(uuid.uuid4()) for _ in range(6))
    _old_merge(ns, o, gone, live)
    _old_merge(ns, o, twice, other, 40)
    _old_merge(ns, o, twice, live, 35)
    _old_merge(ns, o, odd, "no id")
    _old_merge(ns, o, none, None)
    _old_merge(ns, o, self_, self_)
    _old_merge(ns, o, fresh, live, 29)
    # A deal never merges, so its row leaves nothing. A contact does.
    deal, person = str(uuid.uuid4()), str(uuid.uuid4())
    _old_merge(ns, o, deal, live)
    _run(ns, "UPDATE crm_deleted_records SET entity = 'deals' WHERE record_id = CAST(:i AS uuid)", i=deal)
    friend = _make(ns, o, "crm_contacts")
    _old_merge(ns, o, person, friend)
    _run(ns, "UPDATE crm_deleted_records SET entity = 'contacts' WHERE record_id = CAST(:i AS uuid)", i=person)
    theirs = _make(ns, ns.org_b, "crm_leads")
    _old_merge(ns, ns.org_b, gone, theirs)
    await _clean(ns, o)
    assert _bin(ns, o) == 1 and _bin(ns, ns.org_b) == 1
    assert _pairs(ns, o) == {gone: live, twice: live, person: friend} and _pairs(ns, ns.org_b) == {}
    # An older merge of the same id that the cleanup meets later changes nothing. A newer does.
    _old_merge(ns, o, gone, other, 50)
    _old_merge(ns, o, twice, other, 33)
    await _clean(ns, o, o)
    assert _pairs(ns, o) == {gone: live, twice: other, person: friend}
    _run(ns, "DELETE FROM crm_contacts WHERE id = CAST(:i AS uuid)", i=friend)
    await _clean(ns, o)
    assert _pairs(ns, o) == {gone: live, twice: other}


async def test_r8_the_read_takes_the_bin_first_and_the_newest(ns, app_engine) -> None:
    """BRAIN-12b. A row of the bin wins over a pair of the same id, and the newest row wins. A
    row with an odd ``kept`` breaks no read. Mutations: `src` or `at` the other way; no order;
    a cast with no test."""
    o = ns.org_a
    old, middle, new = (_make(ns, o, "crm_leads") for _ in range(3))
    gone, odd = str(uuid.uuid4()), str(uuid.uuid4())
    _old_merge(ns, o, gone, old, 60)
    await _clean(ns, o)
    assert _pairs(ns, o) == {gone: old}
    # The pair is made newer than the rows, so only the source decides.
    _run(ns, "UPDATE crm_merged_ids SET merged_at = now()")
    # The older row goes in first, so a read with no order takes the wrong one.
    _old_merge(ns, o, gone, middle, 3)
    _old_merge(ns, o, gone, new, 1)
    _old_merge(ns, o, odd, "no id")
    async with tenant_engine_scope(_app_dsn(ns)), recycle._tenant_session(o) as db:
        found = await recycle.kept_records(db, o, [("leads", gone), ("leads", odd)])
    assert found == {("leads", gone): new}


async def test_r8_a_pair_goes_with_its_kept_record(ns, app_engine) -> None:
    """BRAIN-12b. A kept record that waits in the bin keeps the pair, and so does one that a
    later merge took. An erase, or a delete with no bin, takes it at the next cleanup.
    Mutations: no sweep; no test of the bin; no test of the next pair."""
    o = ns.org_a
    waits, erased, plain, end = (_make(ns, o, "crm_leads") for _ in range(4))
    middle = str(uuid.uuid4())
    kept = {str(uuid.uuid4()): k for k in (waits, erased, plain, middle)}
    kept[middle] = end
    for gone, k in kept.items():
        _old_merge(ns, o, gone, k)
    await _clean(ns, o)
    assert _pairs(ns, o) == kept
    await _delete(ns, o, "leads", waits)
    entry = await _delete(ns, o, "leads", erased)
    await _ok(ns, _admin(o), "DELETE", f"{BIN}/{entry}", 204)
    _run(ns, "DELETE FROM crm_leads WHERE id = CAST(:i AS uuid)", i=plain)
    await _clean(ns, o)
    assert _pairs(ns, o) == {g: k for g, k in kept.items() if k not in (erased, plain)}
    _run(ns, "DELETE FROM crm_leads WHERE id = CAST(:i AS uuid)", i=end)
    await _clean(ns, o, o)
    assert _pairs(ns, o) == {g: k for g, k in kept.items() if k == waits}


async def test_r8_a_sweep_that_fails_brings_no_row_back(ns, app_engine, monkeypatch) -> None:
    """BRAIN-12b. Mutation: the sweep inside the transaction of the delete."""
    from sqlalchemy.exc import DBAPIError

    o, live = ns.org_a, _make(ns, ns.org_a, "crm_leads")
    _old_merge(ns, o, str(uuid.uuid4()), live)
    monkeypatch.setattr(recycle, "_SWEEP_SQL", "SELECT 1 / 0 WHERE :org <> ''")
    with pytest.raises(DBAPIError):
        await _clean(ns, o)
    assert _bin(ns, o) == 0 and list(_pairs(ns, o).values()) == [live]


# ── 10. Mirror and Zoho ─────────────────────────────────────────────────────


async def test_r8_a_mirror_crm_has_no_bin(ns, app_engine) -> None:
    """Mutations: no mode check in the write, in the list, in the restore."""
    o = ns.org_a
    entry = await _delete(ns, o, "leads", _make(ns, o, "crm_leads"))
    lead = _make(ns, o, "crm_leads")
    _run(ns, "UPDATE crm_settings SET mode = 'mirror' WHERE organization_id = CAST(:o AS uuid)",
         o=o)
    done = await _ok(ns, _admin(o), "DELETE", f"/crm/leads/{lead}")
    assert "recycle_id" not in done and _bin(ns, o) == 1
    assert "recycle" not in await _ok(ns, _admin(o), "GET", "/crm/mode")
    r = await _call(ns, _admin(o), "POST", f"{BIN}/{entry}/restore")
    assert r.status_code == 409 and r.json()["detail"]["code"] == "mirror_mode_recycle"
    await _ok(ns, _admin(o), "DELETE", f"{BIN}/{entry}", 204)
    r = await _call(ns, _admin(o), "GET", BIN)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "mirror_mode_recycle"


@pytest.mark.parametrize("pushed", [False, True])
async def test_r8_the_delete_that_waits_for_zoho(ns, app_engine, pushed) -> None:
    """The delete leaves its note for Zoho, as before. A restore takes back a note that
    Zoho has not heard. After that, the record has no copy there. Mutation: the note
    stays, so a later sync deletes the live record in Zoho."""
    o = ns.org_a
    lead = _make(ns, o, "crm_leads", zoho_id="Z1", zoho_dirty=False)
    _make(ns, o, "crm_activities", lead_id=lead, zoho_id="ZA")
    entry = await _delete(ns, o, "leads", lead)
    notes = "SELECT count(*) FROM crm_zoho_tombstones WHERE zoho_id = 'Z1' AND pushed_at IS NULL"
    assert _scalar(ns, notes) == 1
    if pushed:
        _run(ns, "UPDATE crm_zoho_tombstones SET pushed_at = now() WHERE zoho_id = 'Z1'")
    got = await _back(ns, o, entry)
    row = _row(ns, "crm_leads", lead)
    assert _scalar(ns, notes) == 0
    if pushed:
        assert got["said"] == ["It has no copy in Zoho now."]
        assert row["zoho_id"] is None and row["zoho_dirty"] is True
    else:
        assert got["said"] == [] and row["zoho_id"] == "Z1" and row["zoho_dirty"] is False


async def test_r8_a_copy_that_came_again_keeps_its_link(ns, app_engine) -> None:
    """The import brought the record again, with the same id of Zoho and the same note.
    Mutation: no check, so the unique key refuses the restore."""
    o = ns.org_a
    lead = _make(ns, o, "crm_leads", zoho_id="Z2", ext_source="zoho", ext_id="Z2")
    note = _make(ns, o, "crm_activities", lead_id=lead, zoho_id="ZN", ext_source="zoho",
                 ext_id="ZN")
    entry = await _delete(ns, o, "leads", lead)
    again = _make(ns, o, "crm_leads", zoho_id="Z2", ext_source="zoho", ext_id="Z2")
    _make(ns, o, "crm_activities", lead_id=again, zoho_id="ZN", ext_source="zoho", ext_id="ZN")
    assert (await _back(ns, o, entry))["said"] == ["It has no copy in Zoho now."]
    assert _row(ns, "crm_leads", again)["zoho_id"] == "Z2"
    row = _row(ns, "crm_leads", lead)
    assert (row["zoho_id"], row["ext_source"], row["ext_id"]) == (None, None, None)
    assert _row(ns, "crm_activities", note)["ext_id"] is None


async def test_r8_a_delete_that_rolls_back_leaves_no_row(ns, app_engine, monkeypatch) -> None:
    """The write is in the transaction of the delete."""
    from gateway.routes.crm import touch

    async def fails(*_a: Any) -> None:
        raise RuntimeError("no")

    lead = _make(ns, ns.org_a, "crm_leads")
    monkeypatch.setattr(touch, "clear_copies", fails)
    with pytest.raises(RuntimeError):
        await _call(ns, _admin(ns.org_a), "DELETE", f"/crm/leads/{lead}")
    assert _bin(ns, ns.org_a) == 0 and _row(ns, "crm_leads", lead) is not None
