"""DIG-6d — the Salesforce store in the hourly health check, on a real database (R8).

Spec: ``project-docs/specs/email_app_master_plan.md`` §24.2c and §24.3 (D254,
task 5257). Code: ``gateway/mail_health.py``, the store ``salesforce`` of ``STORES``.

The harness is the one of ``test_mail_health_r8.py``: a phase-4 promoted
scratch catalog, the role ``acb_app_h3rls`` (not the owner, not a superuser,
not BYPASSRLS). Org A is the operator org. Org B is the customer. Both hold
one broken row of each class, so a read across the tenant boundary doubles a
count.

Run (a private ladder database)::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_salesforce_health_r8.py -q -rs

A skip is not a pass. The hermetic tests at the top run with no database.

**Mutations (R7).** Run on 2026-12-06, each one red.

* M1. ``_SF_RUN_SQL`` drops the ``run_id`` test -> ``test_a_finished_run_...``.
* M2. ``_SF_ROWS`` takes every ``ext_source`` -> ``test_each_class_...``.
* M3. ``check_org`` scans each store with no flag check ->
  ``test_with_the_salesforce_flag_off_...``.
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
_TABLES = ("crm_module_records", "crm_sync_cursors")
#: The count of each class that the seed of one org gives.
EXPECTED = {"empty_row": 1, "duplicate": 2, "bad_id_form": 1, "no_date": 1, "run_stalled": 1}


# ══ Hermetic ════════════════════════════════════════════════════════════════


def test_the_salesforce_flag_fails_closed(monkeypatch) -> None:
    s = get_settings()
    org = str(uuid.uuid4())
    monkeypatch.setattr(s, "salesforce_health_orgs", "", raising=False)
    assert not mh.salesforce_org_enabled(org)
    monkeypatch.setattr(s, "salesforce_health_orgs", f" {org.upper()} ", raising=False)
    assert mh.salesforce_org_enabled(org) and not mh.salesforce_org_enabled(str(uuid.uuid4()))
    monkeypatch.setattr(s, "salesforce_health_orgs", "*", raising=False)
    assert mh.salesforce_org_enabled(org) and not mh.salesforce_org_enabled("")


def test_the_salesforce_classes_are_one_list_and_each_is_log() -> None:
    assert [k for k, _ in mh.SF_CHECKS] == list(mh.SF_RULES) == list(mh.SF_SEVERITY)
    assert set(mh.SF_SEVERITY.values()) == {mh.LOG}


def test_the_ref_holds_the_store_and_the_mail_ref_keeps_its_input() -> None:
    org = str(uuid.uuid4())
    import hashlib

    old = hashlib.sha256(f"{org}:salesforce:no_date".encode()).hexdigest()[:32]
    assert mh.finding_ref(org, "salesforce", "no_date") == old
    assert mh.finding_ref(org, "salesforce", "no_date", mh.SALESFORCE) != old


def test_with_each_flag_off_the_seed_reads_nothing(monkeypatch) -> None:
    s = get_settings()
    monkeypatch.setattr(s, "mail_health_orgs", "", raising=False)
    monkeypatch.setattr(s, "crm_health_orgs", "", raising=False)
    monkeypatch.setattr(s, "calendar_health_orgs", "", raising=False)
    monkeypatch.setattr(s, "salesforce_health_orgs", "", raising=False)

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
    monkeypatch.setattr(s, "crm_health_orgs", "", raising=False)
    monkeypatch.setattr(s, "calendar_health_orgs", "", raising=False)
    monkeypatch.setattr(s, "salesforce_health_orgs", w.b, raising=False)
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


def _put(w: W, org: str, sql: str, **kw: Any) -> None:
    with w.p.admin_engine.begin() as c:
        c.execute(text(sql), {"o": org, **kw})


def _lock(w: W, org: str, state: dict[str, Any]) -> None:
    import json

    _put(w, org, "INSERT INTO crm_sync_cursors (organization_id, module, last_run_at, "
                 "last_status, cursor_state) VALUES (CAST(:o AS uuid), 'salesforce:lock', now(), "
                 "'running', CAST(:s AS jsonb)) ON CONFLICT (organization_id, module) DO UPDATE "
                 "SET cursor_state = EXCLUDED.cursor_state", s=json.dumps(state))


def _beat(minutes: int) -> str:
    from datetime import timedelta

    return (datetime.now(UTC) - timedelta(minutes=minutes)).isoformat()


def _seed(w: W, org: str) -> dict[str, str]:
    """One broken row of each class in *org*, beside clean rows and Zoho rows
    that break each rule and never count. Answers the id of each row by name."""
    ids: dict[str, str] = {}

    def add(name: str, mod: str, ext_id: str, nm: str | None, fields: str, at: Any,
            src: str = "salesforce") -> None:
        with w.p.admin_engine.begin() as c:
            ids[name] = str(c.execute(text(
                "INSERT INTO crm_module_records (organization_id, module, ext_source, ext_id, "
                "name, fields, ext_modified_at) VALUES (CAST(:o AS uuid), :m, :src, :e, :n, "
                "CAST(:f AS jsonb), :at) RETURNING id"),
                {"o": org, "m": mod, "src": src, "e": ext_id, "n": nm, "f": fields,
                 "at": at}).scalar_one())

    ok = '{"Id": "x"}'
    add("clean", "SF_Account", "001B00000000001AAA", "Acme", ok, NOW)
    add("empty", "SF_Account", "001B00000000002AAA", None, "{}", NOW)
    add("dup_a", "SF_Account", "001B00000000003AAA", SECRET, ok, NOW)
    add("dup_b", "SF_Contact", "001B00000000003", SECRET, ok, NOW)
    add("bad_id", "SF_Account", "001B0000000000", SECRET, ok, NOW)
    add("no_date", "SF_Account", "001B00000000005AAA", "Widget", ok, None)
    # Zoho rows break each rule, and the Salesforce store reads none of them.
    add("zoho_bad", "Vendors", "Z/1", None, "{}", None, src="zoho")
    add("zoho_dup_a", "Vendors", "4150868000000001000", "Z", ok, NOW, src="zoho")
    add("zoho_dup_b", "Products", "4150868000000001000", "Z", ok, NOW, src="zoho")
    _lock(w, org, {"run_id": "run-dead", "heartbeat": _beat(60)})
    ids["lock"] = "salesforce:lock"
    return ids


def _check(w: W) -> Any:
    return _run(w, lambda: mh.check_org(w.b, NOW))


def _findings(w: W) -> dict[str, dict[str, Any]]:
    lines = [f for f in w.log.events("mail_health.finding") if f.get("store") == mh.SALESFORCE]
    by_class: dict[str, dict[str, Any]] = {}
    for line in lines:
        assert line["class"] not in by_class, f"{line['class']} reported twice"
        by_class[line["class"]] = line
    return by_class


def _all_file(monkeypatch) -> None:
    for klass in mh.SF_SEVERITY:
        monkeypatch.setitem(mh.SF_SEVERITY, klass, mh.FILE)


@_DB_GATE
def test_each_class_reports_its_seeded_rows_once_and_reads_one_tenant(world) -> None:
    w = world
    b = _seed(w, w.b)
    _seed(w, w.a)  # the same rows in the other tenant: a read across doubles a count
    result = _check(w)
    found = _findings(w)
    assert {k: f["count"] for k, f in found.items()} == EXPECTED
    for f in found.values():
        assert f["subject"] == "salesforce" and f["severity"] == mh.LOG and f["org"] == w.b
        assert f["ref"] == mh.finding_ref(w.b, "salesforce", f["class"], mh.SALESFORCE)
    assert set(found["duplicate"]["sample"]) == {b["dup_a"], b["dup_b"]}
    assert found["empty_row"]["sample"] == [b["empty"]]
    assert found["bad_id_form"]["sample"] == [b["bad_id"]]
    assert found["no_date"]["sample"] == [b["no_date"]]
    assert found["run_stalled"]["sample"] == ["salesforce:lock"]
    assert not w.log.events("mail_health.class_failed")
    # Each Salesforce class is log, so no task is filed.
    assert result.filed == 0 and _tasks(w) == []


@_DB_GATE
def test_a_clean_salesforce_store_logs_one_clean_line(world) -> None:
    w = world
    _check(w)
    assert w.log.events("mail_health.clean") == [{"org": w.b, "store": mh.SALESFORCE}]


@_DB_GATE
def test_a_finished_run_and_a_live_run_are_not_stalled(world) -> None:
    w = world
    _lock(w, w.b, {"run_id": None, "heartbeat": _beat(600)})  # finished: run_id freed
    _check(w)
    assert "run_stalled" not in _findings(w)
    w.log.lines.clear()
    _lock(w, w.b, {"run_id": "run-live", "heartbeat": _beat(2)})
    _check(w)
    assert "run_stalled" not in _findings(w)
    w.log.lines.clear()
    _lock(w, w.b, {"run_id": "run-dead", "heartbeat": _beat(16)})
    _check(w)
    assert _findings(w)["run_stalled"]["count"] == 1


@_DB_GATE
def test_a_file_class_files_once_and_the_task_holds_no_id_and_no_value(
        world, monkeypatch) -> None:
    w = world
    b = _seed(w, w.b)
    _all_file(monkeypatch)
    first = _check(w)
    tasks = _tasks(w)
    assert first.filed == len(EXPECTED) == len(tasks)
    refs = {mh.finding_ref(w.b, "salesforce", k, mh.SALESFORCE) for k in EXPECTED}
    assert {t.source_ref for t in tasks} == refs
    for t in tasks:
        assert t.source == mh.SOURCE and t.wrapper_by == mh.ACTOR
        assert t.title.startswith("Salesforce health: ")
        words = f"{t.title}\n{t.description}"
        for value in (w.b, *b.values(), SECRET, "Acme", "Widget", "001B00000000003AAA",
                      "001B0000000000", "run-dead"):
            assert value not in words
    second = _check(w)
    assert second.filed == 0 and second.open == len(EXPECTED)
    assert len(_tasks(w)) == len(EXPECTED)


@_DB_GATE
def test_with_the_salesforce_flag_off_the_run_reads_no_salesforce_row(world, monkeypatch) -> None:
    w = world
    _seed(w, w.b)
    monkeypatch.setattr(get_settings(), "salesforce_health_orgs", "", raising=False)
    monkeypatch.setattr(get_settings(), "mail_health_orgs", w.b, raising=False)
    _check(w)
    assert not [e for _, _, e in w.log.lines if e.get("store") == mh.SALESFORCE]
    monkeypatch.setattr(get_settings(), "mail_health_orgs", "", raising=False)
    assert _check(w) is None


@_DB_GATE
def test_the_salesforce_flag_alone_seeds_the_one_job(world) -> None:
    w = world
    _run(w, lambda: mh.seed(w.b, NOW))
    _run(w, lambda: mh.seed(w.b, NOW.replace(minute=40)))
    assert int(g.scalar(w.p, "SELECT count(*) FROM jobs WHERE kind = :k AND "
                        "organization_id = CAST(:o AS uuid)", k=mh.KIND, o=w.b)) == 1
