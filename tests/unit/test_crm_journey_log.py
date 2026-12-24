"""The journey log of the CRM, with no database (CRX rung 4a, task 6058).

Spec: ``project-docs/specs/crm_complete.md`` §7, "4a. H1, the journey log".
Code: ``gateway/routes/crm/pipeline.py`` (``record_entry``), ``flags.py`` and
``reports.py``. The migration is found by CONTENT. The real-database half is
``test_crm_journey_log_r8.py``.

1. The flag ships OFF, and off means off: a create sends no statement to the
   log, and a move sends the statement of before, word for word.
2. On, a create writes one ``entered`` row and a move writes the ids. An
   entry that fails keeps its record.
3. An ``entered`` row changes no number of the funnel report.
4. The migration is expand only, and it holds its long lock for a short time.
"""

from __future__ import annotations

import re
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from acb_common import get_settings
from acb_common.db import bind_tenant, release_tenant
from acb_common.settings import Settings
from gateway.routes.crm import core as crm_core
from gateway.routes.crm import flags
from gateway.routes.crm import pipeline as crm_pipeline
from gateway.routes.crm import records as crm_records
from gateway.routes.crm import reports as crm_reports
from gateway.routes.crm.core import DEALS, LEADS

from tests.unit import _crm_fakes
from tests.unit._crm_fakes import CRM_TEST_ORG, FakeCrmDB, bind_db, crm_switch_on, crm_user

USER = crm_user()
ROOT = Path(__file__).resolve().parents[2]

#: The INSERT of a move on ``main`` before 4a. Off, a move sends this text.
MOVE_SQL = (
    "INSERT INTO crm_status_changes (entity_type, entity_id, from_status, to_status, "
    "changed_by, changed_at, dwell_seconds) VALUES (:entity_type, :entity_id, "
    ":from_status, :to_status, :changed_by, :changed_at, :dwell_seconds) RETURNING *"
)
#: The columns that the migration adds.
NEW_COLUMNS = ("event", "pipeline_id", "from_status_id", "to_status_id", "to_kind", "origin")


def migration() -> Path:
    hits = [p for p in (ROOT / "infra" / "postgres").glob("[0-9]*_*.sql")
            if "ADD CONSTRAINT crm_status_changes_event" in p.read_text(encoding="utf-8")]
    assert len(hits) == 1, hits
    return hits[0]


@pytest.fixture
def db(monkeypatch: pytest.MonkeyPatch) -> FakeCrmDB:
    fake = FakeCrmDB()
    bind_db(monkeypatch, fake, (crm_core, crm_records, crm_pipeline, crm_reports))
    for name, kind, pos, default in (("New", "open", 10, True), ("Qualified", "won", 40, False)):
        fake.seed("crm_lead_statuses", name=name, type=kind, position=pos, is_default=default)
    for name, kind, pos, default, prob in (
            ("Qualification", "open", 10, True, 10), ("Proposal", "ongoing", 30, False, 50)):
        fake.seed("crm_deal_statuses", name=name, type=kind, position=pos, is_default=default,
                  probability=prob)
    return fake


@pytest.fixture
def org(monkeypatch: pytest.MonkeyPatch) -> Any:
    """The CRM on, and the tenant of a request bound."""
    crm_switch_on(monkeypatch)
    token = bind_tenant(CRM_TEST_ORG)
    yield CRM_TEST_ORG
    release_tenant(token)


@pytest.fixture
def on(monkeypatch: pytest.MonkeyPatch, org: str) -> str:
    monkeypatch.setattr(get_settings(), "crm_journey_log_orgs", org, raising=False)
    return org


def _log(db: FakeCrmDB) -> list[str]:
    return [s for s in db.statements if "crm_status_changes" in s]


def _entered(db: FakeCrmDB) -> list[dict[str, Any]]:
    return [r for r in db.rows("crm_status_changes") if r["event"] == "entered"]


async def _every_path(db: FakeCrmDB) -> dict[str, Any]:
    """A new lead, a new deal, a conversion and a stage move."""
    lead = await crm_records.create_record(LEADS, crm_core.LeadIn(first_name="Ada"), USER)
    deal = await crm_records.create_record(DEALS, crm_core.DealIn(name="Pump"), USER)
    made = await crm_pipeline.convert_lead(lead["id"], None, USER)
    proposal = next(s for s in db.rows("crm_deal_statuses") if s["name"] == "Proposal")
    moved = await crm_records.patch_record(
        DEALS, deal["id"], crm_core.DealIn(status_id=str(proposal["id"])), USER)
    return {"lead": lead, "deal": deal, "made": made.deal, "moved": moved}


# ── The flag ────────────────────────────────────────────────────────────────


def test_the_flag_ships_off_and_takes_a_listed_org_or_a_star(monkeypatch, org) -> None:
    assert Settings.model_fields["crm_journey_log_orgs"].default == ""
    settings = get_settings()
    for value, allowed in (("", False), (org, True), ("*", True),
                           ("11111111-1111-4111-8111-111111111111", False)):
        monkeypatch.setattr(settings, "crm_journey_log_orgs", value, raising=False)
        assert flags.journey_log_allowed(org) is allowed, value
    monkeypatch.setattr(settings, "crm_journey_log_orgs", "*", raising=False)
    assert not flags.journey_log_allowed(None), "no bound tenant, no journey log"
    monkeypatch.setattr(settings, "crm_enabled", False, raising=False)
    assert not flags.journey_log_allowed(org), "the CRM kill switch wins"


# ── Off is off ──────────────────────────────────────────────────────────────


async def test_off_a_create_never_names_the_log_and_a_move_is_the_move_of_before(
    db: FakeCrmDB, org: str, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Mutation: drop the flag check of `record_entry` or of `_move_ids` -> red."""
    monkeypatch.setattr(get_settings(), "crm_journey_log_orgs", "", raising=False)
    await _every_path(db)
    writes = [s for s in _log(db) if s.startswith("INSERT")]
    assert writes == [MOVE_SQL, MOVE_SQL], "the won move of the lead, and the move of the deal"
    reads = [s for s in _log(db) if not s.startswith("INSERT")]
    assert len(reads) == 1 and reads[0].startswith("SELECT max(changed_at)"), (
        "the dwell of the lead, as before")
    assert all(r["event"] == "move" for r in db.rows("crm_status_changes"))


async def test_the_flag_changes_the_log_and_no_other_statement(
    db: FakeCrmDB, on: str, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """On, the journey adds its own statements. Off, the rest is the same."""
    await _every_path(db)
    told_on = [re.sub(r"\s+", " ", s) for s in db.statements]
    fake = FakeCrmDB()
    bind_db(monkeypatch, fake, (crm_core, crm_records, crm_pipeline))
    for table in ("crm_lead_statuses", "crm_deal_statuses"):
        fake.tables[table] = db.tables[table]
    monkeypatch.setattr(get_settings(), "crm_journey_log_orgs", "", raising=False)
    await _every_path(fake)
    told_off = [re.sub(r"\s+", " ", s) for s in fake.statements]
    extra = list(told_on)
    for statement in told_off:
        if statement in extra:
            extra.remove(statement)
        else:
            assert statement == MOVE_SQL, statement
    assert len(told_on) > len(told_off)
    assert all("crm_status_changes" in s or s.startswith(
        ("SELECT mode FROM crm_settings", "SELECT * FROM crm_lead_statuses",
         "SELECT * FROM crm_deal_statuses")) for s in extra), extra


# ── On ──────────────────────────────────────────────────────────────────────


async def test_on_each_create_path_writes_one_entry_and_a_move_writes_the_ids(
    db: FakeCrmDB, on: str,
) -> None:
    made = await _every_path(db)
    by_id = {r["entity_id"]: r for r in _entered(db)}
    assert sorted(by_id) == sorted(made[k]["id"] for k in ("lead", "deal", "made"))
    stages = {s["name"]: str(s["id"]) for t in ("crm_lead_statuses", "crm_deal_statuses")
              for s in db.rows(t)}
    for key, kind, stage in (("lead", "lead", "New"), ("deal", "deal", "Qualification"),
                             ("made", "deal", "Qualification")):
        row = by_id[made[key]["id"]]
        assert (row["entity_type"], row["from_status"], row["to_status"]) == (kind, None, stage)
        assert (row["from_status_id"], row["to_status_id"], row["to_kind"]) == (
            None, stages[stage], "open")
        assert (row["origin"], row["changed_by"], row["dwell_seconds"]) == ("live", USER.email, None)
    moves = [r for r in db.rows("crm_status_changes") if r["event"] == "move"]
    assert [(r["from_status_id"], r["to_status_id"], r["to_kind"], r["origin"]) for r in moves] == [
        (stages["New"], stages["Qualified"], "won", "live"),
        (stages["Qualification"], stages["Proposal"], "ongoing", "live"),
    ]


async def test_the_entry_row_takes_the_clock_of_the_record(db: FakeCrmDB, on: str) -> None:
    """So the first dwell of a lead is the dwell of before."""
    lead = await crm_records.create_record(LEADS, crm_core.LeadIn(first_name="Ada"), USER)
    record = SimpleNamespace(**next(r for r in db.rows("crm_leads") if r["id"] == lead["id"]))
    (entry,) = _entered(db)
    assert entry["changed_at"] == record.created_at
    assert await crm_pipeline._dwell_since(db, LEADS, record) == record.created_at


async def test_an_unknown_origin_is_refused_before_any_statement(db: FakeCrmDB, on: str) -> None:
    with pytest.raises(ValueError, match="not an origin"):
        await crm_pipeline.record_entry(
            db, LEADS, SimpleNamespace(id="x"), actor="a", origin="import")
    assert db.statements == []


async def test_an_entry_with_no_actor_names_the_system(db: FakeCrmDB, on: str) -> None:
    """`changed_by` is NOT NULL, and a raise here would lose the lead of a form."""
    lead = db.seed("crm_leads", lead_name="Ada", pipeline_id=None,
                   status_id=db.rows("crm_lead_statuses")[0]["id"])
    for actor in (None, "", "  "):
        db.tables.pop("crm_status_changes", None)
        assert await crm_pipeline.record_entry(db, LEADS, lead, actor=actor, origin="live")
        assert _entered(db)[0]["changed_by"] == crm_pipeline.SYSTEM_ACTOR


async def test_an_entry_that_fails_keeps_the_record_and_names_no_person(
    db: FakeCrmDB, on: str, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Mutation: take the `try` or the savepoint out of `record_entry` -> red."""
    told: list[tuple[str, dict[str, Any]]] = []
    monkeypatch.setattr(crm_pipeline, "_log", SimpleNamespace(
        warning=lambda event, **kw: told.append((event, kw))))
    db.fail_on("INSERT INTO crm_status_changes")
    lead = await crm_records.create_record(
        LEADS, crm_core.LeadIn(first_name="Ada", email="ada@secret.test"), USER)
    assert [r["id"] for r in db.rows("crm_leads")] == [lead["id"]]
    assert _entered(db) == []
    assert (db.savepoints, db.savepoint_rollbacks) == (1, 1)
    assert told == [("crm.journey.entry_failed", {
        "entity_type": "lead", "record_id": lead["id"], "error_class": "RuntimeError"})]


# ── The readers ─────────────────────────────────────────────────────────────


async def test_an_entry_row_changes_no_number_of_the_funnel(db: FakeCrmDB) -> None:
    """The old funnel reads moves. Mutation: drop `event = 'move'` -> red."""
    first, second = db.rows("crm_deal_statuses")
    deal = db.seed("crm_deals", name="Pump", status_id=str(second["id"]))
    fresh = db.seed("crm_deals", name="Valve", status_id=str(first["id"]))
    db.seed("crm_status_changes", entity_type="deal", entity_id=str(deal.id), dwell_seconds=86400,
            from_status=first["name"], to_status=second["name"], changed_by="a")
    before = await crm_reports.funnel_report(user=USER)
    for record, stage in ((deal, first["name"]), (fresh, "A name that nobody uses now")):
        db.seed("crm_status_changes", entity_type="deal", entity_id=str(record.id), event="entered",
                from_status=None, to_status=stage, changed_by="a", dwell_seconds=None)
    after = await crm_reports.funnel_report(user=USER)
    assert after == before
    assert (before.transitions, before.unmatched) == (1, [])


async def test_an_entry_row_is_no_visit_of_the_old_funnel(db: FakeCrmDB) -> None:
    """The old name of a renamed stage names another stage now. The entry row
    holds that old name, and the deal never went to the new stage."""
    first, _ = db.rows("crm_deal_statuses")
    deal = db.seed("crm_deals", name="Pump", status_id=str(first["id"]))
    db.seed("crm_status_changes", entity_type="deal", entity_id=str(deal.id), event="entered",
            from_status=None, to_status=first["name"], changed_by="a", dwell_seconds=None)
    first["name"], old = "Fresh", first["name"]
    db.seed("crm_deal_statuses", name=old, type="open", position=90, probability=0)
    report = await crm_reports.funnel_report(user=USER)
    assert [(s.status.name, s.entered, s.advanced) for s in report.stages] == [
        ("Fresh", 1, 0), ("Proposal", 0, 0), (old, 0, 0)]
    assert (report.transitions, report.unmatched) == (0, [])


# ── The fake and the migration ──────────────────────────────────────────────


def test_the_fake_gives_a_row_the_event_that_the_database_gives() -> None:
    assert _crm_fakes._DEFAULTS["crm_status_changes"] == {"event": "move"}


def _statements() -> list[str]:
    bare = re.sub(r"--[^\n]*", "", migration().read_text(encoding="utf-8"))
    bare = re.sub(r"\$(\w+)\$(.*?)\$\1\$", lambda m: m.group(2).replace(";", ""), bare, flags=re.S)
    return [re.sub(r"\s+", " ", s).strip() for s in bare.split(";") if s.strip()]


def test_the_migration_is_expand_only() -> None:
    sql = " ; ".join(_statements()).upper()
    for word in ("DROP ", "RENAME", "TRUNCATE", "DELETE ", "UPDATE ", "REFERENCES",
                 "SET NOT NULL", "ALTER COLUMN", "INSERT "):
        assert word not in sql, word
    added = re.findall(r"ADD COLUMN IF NOT EXISTS (\w+)", sql)
    assert tuple(c.lower() for c in added) == NEW_COLUMNS
    assert len(re.findall(r"ADD COLUMN", sql)) == len(added), "each one is guarded"
    # Only `event` is NOT NULL, and its default is a constant: no row is rewritten.
    assert sql.count("NOT NULL") == 1 and "EVENT TEXT NOT NULL DEFAULT 'MOVE'" in sql


def test_the_long_lock_of_the_migration_is_short() -> None:
    """The table takes each move of each company. So the transaction that
    holds ACCESS EXCLUSIVE adds columns and a NOT VALID check, and the scan
    and the two builds come after its COMMIT."""
    told = _statements()
    assert told[0] == "SET lock_timeout = '5s'" and told[1] == "BEGIN"
    commit = told.index("COMMIT")
    assert told.count("BEGIN") == told.count("COMMIT") == 1
    long_lock, after = " ; ".join(told[:commit]), " ; ".join(told[commit:])
    assert "VALIDATE" not in long_lock and "CREATE" not in long_lock
    assert "NOT VALID" in long_lock
    assert after.count("VALIDATE CONSTRAINT crm_status_changes_event") == 1
    assert after.count("INDEX IF NOT EXISTS") == 2
