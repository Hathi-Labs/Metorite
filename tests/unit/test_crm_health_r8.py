"""DIG-6a — the CRM store in the hourly health check, on a real database (R8).

Spec: ``project-docs/specs/email_app_master_plan.md`` §24.2a and §24.3 (D254,
task 5257). Code: ``gateway/mail_health.py``, the store ``crm`` of ``STORES``.

The harness is the one of ``test_mail_health_r8.py``: a phase-4 promoted
scratch catalog, the role ``acb_app_h3rls`` (not the owner, not a superuser,
not BYPASSRLS). Org A is the operator org. Org B is the customer. Both hold
one broken row of each class, so a read across the tenant boundary doubles a
count.

Run (a private ladder database)::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_crm_health_r8.py -q -rs

A skip is not a pass. The hermetic tests at the top run with no database.

**Mutations (R7).** Run on 2026-12-06, each one red.

* M1. ``_crm_rows`` drops ``crm_module_records`` -> ``test_each_class_...``.
* M2. ``finding_ref`` drops the store from the input -> ``test_the_ref_...``.
* M3. ``check_org`` scans each store with no flag check ->
  ``test_with_the_crm_flag_off_...``.
"""

from __future__ import annotations

import asyncio
import uuid
from datetime import UTC, datetime
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import get_settings
from gateway import mail_health as mh
from sqlalchemy import text

from tests.unit import _github_r8 as g
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_mail_health_r8 import W, _Rec, _run, _tasks, seed_health_project

NOW = datetime(2026, 12, 6, 10, 7, tzinfo=UTC)
SECRET = "Secret Corp Zeta"
_TABLES = ("crm_activities", "crm_contacts", "crm_companies", "crm_module_records",
           "crm_sync_runs")
#: The count of each class that the seed of one org gives.
EXPECTED = {"empty_row": 1, "duplicate": 2, "bad_id_form": 1, "no_date": 1, "run_stalled": 1}


# ══ Hermetic ════════════════════════════════════════════════════════════════


def test_the_crm_flag_fails_closed(monkeypatch) -> None:
    s = get_settings()
    org = str(uuid.uuid4())
    monkeypatch.setattr(s, "crm_health_orgs", "", raising=False)
    assert not mh.crm_org_enabled(org)
    monkeypatch.setattr(s, "crm_health_orgs", f" {org.upper()} ", raising=False)
    assert mh.crm_org_enabled(org) and not mh.crm_org_enabled(str(uuid.uuid4()))
    monkeypatch.setattr(s, "crm_health_orgs", "*", raising=False)
    assert mh.crm_org_enabled(org) and not mh.crm_org_enabled("")


def test_the_crm_classes_are_one_list_and_each_is_log() -> None:
    assert [k for k, _ in mh.CRM_CHECKS] == list(mh.CRM_RULES) == list(mh.CRM_SEVERITY)
    assert set(mh.CRM_SEVERITY.values()) == {mh.LOG}


def test_the_ref_holds_the_store_and_the_mail_ref_keeps_its_input() -> None:
    org = str(uuid.uuid4())
    import hashlib

    old = hashlib.sha256(f"{org}:zoho:no_date".encode()).hexdigest()[:32]
    assert mh.finding_ref(org, "zoho", "no_date") == old
    assert mh.finding_ref(org, "zoho", "no_date", mh.CRM) != old


def test_with_each_flag_off_the_seed_reads_nothing(monkeypatch) -> None:
    s = get_settings()
    monkeypatch.setattr(s, "mail_health_orgs", "", raising=False)
    monkeypatch.setattr(s, "crm_health_orgs", "", raising=False)

    def boom(*_a: Any, **_k: Any) -> Any:
        raise AssertionError("no session with each flag off")

    monkeypatch.setattr(mh, "tenant_session", boom)
    org = str(uuid.uuid4())
    asyncio.run(mh.seed(org, NOW))
    assert asyncio.run(mh.check_org(org, NOW)) is None


# ══ R8: a real database ═════════════════════════════════════════════════════


@pytest.fixture
def world(promoted, app_engine, monkeypatch):  # noqa: F811
    p = promoted
    project, lanes = seed_health_project(p, p.org_a)
    w = W(p=p, a=p.org_a, b=p.org_b, project=project, lanes=lanes, log=_Rec())
    _clear(w)
    s = get_settings()
    monkeypatch.setattr(s, "mail_health_orgs", "", raising=False)
    monkeypatch.setattr(s, "crm_health_orgs", w.b, raising=False)
    monkeypatch.setattr(s, "mail_health_org_id", w.a, raising=False)
    monkeypatch.setattr(s, "mail_health_project_id", project, raising=False)
    monkeypatch.setattr(mh, "_log", w.log)

    async def record(name: str, payload: dict[str, Any]) -> None:
        w.events.append({"name": name, **payload})

    from gateway.routes.projects import core

    monkeypatch.setattr(core, "emit", record)
    yield w
    _clear(w)


def _clear(w: W) -> None:
    with w.p.admin_engine.begin() as c:
        c.execute(text("DELETE FROM jobs"))
        for table in _TABLES:
            c.execute(text(f"DELETE FROM {table} WHERE organization_id = "
                           "ANY(CAST(:o AS uuid[]))"), {"o": [w.a, w.b]})


def _seed(w: W, org: str) -> dict[str, str]:
    """One broken row of each class in *org*, beside clean rows. Answers the
    id of each row by name."""
    ids: dict[str, str] = {}

    def add(name: str, sql: str, **kw: Any) -> None:
        with w.p.admin_engine.begin() as c:
            ids[name] = str(c.execute(text(sql + " RETURNING id"),
                                      {"o": org, **kw}).scalar_one())

    company = ("INSERT INTO crm_companies (organization_id, name, phone, ext_source, ext_id, "
               "ext_modified_at) VALUES (CAST(:o AS uuid), :n, :ph, 'zoho', :e, :at)")
    record = ("INSERT INTO crm_module_records (organization_id, module, ext_source, ext_id, "
              "name, fields, ext_modified_at) VALUES (CAST(:o AS uuid), :m, 'zoho', :e, :n, "
              "'{\"Code\": 1}'::jsonb, :at)")
    add("clean", company, n="Acme", ph="+1 555", e="4150868000000001000", at=NOW)
    add("empty", company, n="Account 4150868000000001001", ph=None, e="4150868000000001001", at=NOW)
    add("dup_a", company, n=SECRET, ph="+1 556", e="4150868000000001002", at=NOW)
    add("dup_b", record, m="Vendors", e="4150868000000001002", n=SECRET, at=NOW)
    add("bad_id", ("INSERT INTO crm_contacts (organization_id, first_name, email, ext_source, "
                   "ext_id, ext_modified_at) VALUES (CAST(:o AS uuid), :n, 'ann@dig6.test', "
                   "'zoho', 'Z/4150868000000001003', :at)"), n=SECRET, at=NOW)
    add("no_date", record, m="Products", e="4150868000000001004", n="Widget", at=None)
    add("note", ("INSERT INTO crm_activities (organization_id, type, subject, company_id, "
                 "created_by, ext_source, ext_id, ext_modified_at) VALUES (CAST(:o AS uuid), "
                 "'note', 'Call back', CAST(:c AS uuid), 'sync', 'zoho', '4150868000000001005', :at)"),
        c=ids["clean"], at=NOW)
    add("run_old", ("INSERT INTO crm_sync_runs (organization_id, kind, status, started_at, "
                    "heartbeat_at) VALUES (CAST(:o AS uuid), 'incremental', 'running', "
                    "now() - interval '2 hours', now() - interval '1 hour')"))
    add("run_ok", ("INSERT INTO crm_sync_runs (organization_id, kind, status, started_at, "
                   "finished_at, heartbeat_at) VALUES (CAST(:o AS uuid), 'import', 'ok', "
                   "now() - interval '3 hours', now() - interval '3 hours', "
                   "now() - interval '3 hours')"))
    return ids


def _check(w: W) -> Any:
    return _run(w, lambda: mh.check_org(w.b, NOW))


def _crm_findings(w: W) -> dict[str, dict[str, Any]]:
    lines = [f for f in w.log.events("mail_health.finding") if f.get("store") == mh.CRM]
    by_class: dict[str, dict[str, Any]] = {}
    for line in lines:
        assert line["class"] not in by_class, f"{line['class']} reported twice"
        by_class[line["class"]] = line
    return by_class


def _all_file(monkeypatch) -> None:
    for klass in mh.CRM_SEVERITY:
        monkeypatch.setitem(mh.CRM_SEVERITY, klass, mh.FILE)


@_DB_GATE
def test_each_class_reports_its_seeded_rows_once_and_reads_one_tenant(world) -> None:
    w = world
    b = _seed(w, w.b)
    _seed(w, w.a)  # the same rows in the other tenant: a read across doubles a count
    result = _check(w)
    found = _crm_findings(w)
    assert {k: f["count"] for k, f in found.items()} == EXPECTED
    for f in found.values():
        assert f["subject"] == "zoho" and f["severity"] == mh.LOG and f["org"] == w.b
        assert f["ref"] == mh.finding_ref(w.b, "zoho", f["class"], mh.CRM)
    assert set(found["duplicate"]["sample"]) == {b["dup_a"], b["dup_b"]}
    assert found["empty_row"]["sample"] == [b["empty"]]
    assert found["bad_id_form"]["sample"] == [b["bad_id"]]
    assert found["no_date"]["sample"] == [b["no_date"]]
    assert found["run_stalled"]["sample"] == [b["run_old"]]
    assert not w.log.events("mail_health.class_failed")
    # Each CRM class is log, so no task is filed.
    assert result.filed == 0 and _tasks(w) == []


@_DB_GATE
def test_a_clean_crm_store_logs_one_clean_line(world) -> None:
    w = world
    _check(w)
    assert w.log.events("mail_health.clean") == [{"org": w.b, "store": mh.CRM}]


@_DB_GATE
def test_a_file_class_files_once_and_the_task_holds_no_id_and_no_value(
        world, monkeypatch) -> None:
    w = world
    b = _seed(w, w.b)
    _all_file(monkeypatch)
    first = _check(w)
    tasks = _tasks(w)
    assert first.filed == len(EXPECTED) == len(tasks)
    refs = {mh.finding_ref(w.b, "zoho", k, mh.CRM) for k in EXPECTED}
    assert {t.source_ref for t in tasks} == refs
    for t in tasks:
        assert t.source == mh.SOURCE and t.wrapper_by == mh.ACTOR
        assert t.title.startswith("CRM health: ")
        words = f"{t.title}\n{t.description}"
        for value in (w.b, *b.values(), SECRET, "Acme", "Widget", "Z/4150868000000001003", "4150868000000001002",
                      "Vendors", "dig6.test"):
            assert value not in words
    second = _check(w)
    assert second.filed == 0 and second.open == len(EXPECTED)
    assert len(_tasks(w)) == len(EXPECTED)


@_DB_GATE
def test_with_the_crm_flag_off_the_run_reads_no_crm_row(world, monkeypatch) -> None:
    w = world
    _seed(w, w.b)
    monkeypatch.setattr(get_settings(), "crm_health_orgs", "", raising=False)
    monkeypatch.setattr(get_settings(), "mail_health_orgs", w.b, raising=False)
    _check(w)
    assert not [e for _, _, e in w.log.lines if e.get("store") == mh.CRM]
    monkeypatch.setattr(get_settings(), "mail_health_orgs", "", raising=False)
    assert _check(w) is None


@_DB_GATE
def test_the_crm_flag_alone_seeds_the_one_job(world) -> None:
    w = world
    _run(w, lambda: mh.seed(w.b, NOW))
    _run(w, lambda: mh.seed(w.b, NOW.replace(minute=40)))
    assert int(g.scalar(w.p, "SELECT count(*) FROM jobs WHERE kind = :k AND "
                        "organization_id = CAST(:o AS uuid)", k=mh.KIND, o=w.b)) == 1
