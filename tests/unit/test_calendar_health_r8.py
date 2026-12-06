"""DIG-6b — the Calendar store in the hourly health check, on a real database (R8).

Spec: ``project-docs/specs/email_app_master_plan.md`` §24.2b and §24.3 (D254,
task 5257). Code: ``gateway/mail_health.py``, the store ``calendar`` of
``STORES``.

The harness is the one of ``test_crm_health_r8.py``: a phase-4 promoted scratch
catalog, the role ``acb_app_h3rls`` (not the owner, not a superuser, not
BYPASSRLS). Org A is the operator org. Org B is the customer. Both hold one
broken row of each class, so a read across the tenant boundary doubles a count.

Run (a private ladder database)::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_calendar_health_r8.py -q -rs

A skip is not a pass. The hermetic tests at the top run with no database.

**Mutations (R7).** Run on 2026-12-06, each one red.

* M1. ``_CAL_SYNCED`` drops ``kind = 'external'`` -> ``test_each_class_...``
  (the member-made rows count).
* M2. ``_cal_stalled`` drops the sync flag check ->
  ``test_a_connection_of_an_org_with_the_sync_flag_off_is_not_stalled``.
* M3. ``check_org`` scans each store with no flag check ->
  ``test_with_the_calendar_flag_off_...`` (the CRM test holds the same mutation).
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

from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_mail_health_r8 import W, _Rec, _run, _tasks, seed_health_project

NOW = datetime(2026, 12, 6, 10, 7, tzinfo=UTC)
SECRET = "Secret Quarterly Zeta"
#: The count of each class that the seed of one org gives.
EXPECTED = {"empty_row": 1, "duplicate": 2, "bad_id_form": 1, "no_date": 1, "run_stalled": 1}


# ══ Hermetic ════════════════════════════════════════════════════════════════


def test_the_calendar_flag_fails_closed(monkeypatch) -> None:
    s = get_settings()
    org = str(uuid.uuid4())
    monkeypatch.setattr(s, "calendar_health_orgs", "", raising=False)
    assert not mh.calendar_org_enabled(org)
    monkeypatch.setattr(s, "calendar_health_orgs", f" {org.upper()} ", raising=False)
    assert mh.calendar_org_enabled(org) and not mh.calendar_org_enabled(str(uuid.uuid4()))
    monkeypatch.setattr(s, "calendar_health_orgs", "*", raising=False)
    assert mh.calendar_org_enabled(org) and not mh.calendar_org_enabled("")


def test_the_calendar_classes_are_one_list_and_each_is_log() -> None:
    assert [k for k, _ in mh.CAL_CHECKS] == list(mh.CAL_RULES) == list(mh.CAL_SEVERITY)
    assert set(mh.CAL_SEVERITY.values()) == {mh.LOG}


def test_the_ref_holds_the_store() -> None:
    org, conn = str(uuid.uuid4()), str(uuid.uuid4())
    refs = {mh.finding_ref(org, conn, "empty_row", st) for st in (mh.MAIL, mh.CRM, mh.CALENDAR)}
    assert len(refs) == 3


def test_with_each_flag_off_the_seed_reads_nothing(monkeypatch) -> None:
    s = get_settings()
    for flag in ("mail_health_orgs", "crm_health_orgs", "calendar_health_orgs"):
        monkeypatch.setattr(s, flag, "", raising=False)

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
    monkeypatch.setattr(s, "calendar_health_orgs", w.b, raising=False)
    monkeypatch.setattr(s, "calendar_sync_read", w.b, raising=False)
    monkeypatch.setattr(s, "calendar_sync_members", "", raising=False)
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
        for table in ("calendar_entries", "integration_connections"):
            extra = " AND owning_app = 'calendar'" if table == "integration_connections" else ""
            c.execute(text(f"DELETE FROM {table} WHERE organization_id = "
                           f"ANY(CAST(:o AS uuid[])){extra}"), {"o": [w.a, w.b]})


def _seed(w: W, org: str) -> dict[str, str]:
    """One broken row of each class in *org*, beside clean rows and rows that
    the sync did not write. Answers the id of each row and connection by name."""
    ids: dict[str, str] = {}

    def add(name: str, sql: str, **kw: Any) -> None:
        with w.p.admin_engine.begin() as c:
            ids[name] = str(c.execute(text(sql + " RETURNING id"),
                                      {"o": org, **kw}).scalar_one())

    conn = ("INSERT INTO integration_connections (organization_id, provider, owning_app, "
            "scope_kind, member_email, status, last_sync_at) VALUES (CAST(:o AS uuid), :p, "
            "'calendar', 'member', :m, 'connected', now() - make_interval(secs => :age))")
    add("g", conn, p="google_calendar", m="g@dig6b.test", age=60)
    add("o", conn, p="outlook_calendar", m="o@dig6b.test", age=60)
    add("stale", conn, p="google_calendar", m="stale@dig6b.test", age=7200)
    timed = ("INSERT INTO calendar_entries (organization_id, owner_email, kind, title, notes, "
             "starts_at, ends_at, source, connection_id, external_id, ical_uid, recurrence_id) "
             "VALUES (CAST(:o AS uuid), :m, :k, :t, :n, :s, :s + interval '1 hour', :src, "
             "CAST(:c AS uuid), :e, :u, :r)")
    base = {"m": "g@dig6b.test", "k": "external", "n": "x", "s": NOW, "src": "google",
            "c": ids["g"], "u": None, "r": None}

    def entry(name: str, **kw: Any) -> None:
        add(name, timed, **{**base, **kw})

    entry("clean", t="Standup", e="abcde12345", u="uid-clean")
    entry("empty", t="(No title)", n=None, e="abcde12346")
    entry("dup_a", t=SECRET, e="abcde12347", u="uid-dup")
    entry("dup_b", t=SECRET, e="abcde12348", u="uid-dup")
    entry("bad_id", t=SECRET, e="bad id/!")
    entry("no_date", t="Old", e="AAMkAD-abc=", src="outlook", c=ids["o"], m="o@dig6b.test",
          s=datetime(1, 1, 1, tzinfo=UTC))
    # Rows that the sync did not write: a member-made event, empty, and one
    # that Metorite wrote out. Each breaks a rule of the sync rows, and none counts.
    entry("own", t="(No title)", n=None, k="event", src="metorite", e="ownevent1", c=ids["g"])
    entry("own_dup_a", t="Twin", k="event", src="metorite", e="ownevent2", u="uid-own")
    entry("own_dup_b", t="Twin", k="event", src="metorite", e="ownevent3", u="uid-own")
    return ids


def _check(w: W) -> Any:
    return _run(w, lambda: mh.check_org(w.b, NOW))


def _findings(w: W) -> dict[str, dict[str, Any]]:
    lines = [f for f in w.log.events("mail_health.finding") if f.get("store") == mh.CALENDAR]
    by_class: dict[str, dict[str, Any]] = {}
    for line in lines:
        assert line["class"] not in by_class, f"{line['class']} reported twice"
        by_class[line["class"]] = line
    return by_class


def _all_file(monkeypatch) -> None:
    for klass in mh.CAL_SEVERITY:
        monkeypatch.setitem(mh.CAL_SEVERITY, klass, mh.FILE)


@_DB_GATE
def test_each_class_reports_its_seeded_rows_once_and_reads_one_tenant(world) -> None:
    w = world
    b = _seed(w, w.b)
    _seed(w, w.a)  # the same rows in the other tenant: a read across doubles a count
    result = _check(w)
    found = _findings(w)
    assert {k: f["count"] for k, f in found.items()} == EXPECTED
    for f in found.values():
        assert f["severity"] == mh.LOG and f["org"] == w.b
        assert f["ref"] == mh.finding_ref(w.b, f["subject"], f["class"], mh.CALENDAR)
    assert found["empty_row"]["sample"] == [b["empty"]]
    assert set(found["duplicate"]["sample"]) == {b["dup_a"], b["dup_b"]}
    assert found["bad_id_form"]["sample"] == [b["bad_id"]]
    assert found["no_date"]["sample"] == [b["no_date"]]
    assert found["run_stalled"]["sample"] == [b["stale"]]
    assert (found["empty_row"]["subject"], found["empty_row"]["provider"]) == (b["g"], "google")
    assert (found["no_date"]["subject"], found["no_date"]["provider"]) == (b["o"], "outlook")
    assert found["run_stalled"]["subject"] == b["stale"]
    assert not w.log.events("mail_health.class_failed")
    assert result.filed == 0 and _tasks(w) == []


@_DB_GATE
def test_a_clean_calendar_store_logs_one_clean_line(world) -> None:
    w = world
    _check(w)
    assert w.log.events("mail_health.clean") == [{"org": w.b, "store": mh.CALENDAR}]


@_DB_GATE
def test_a_file_class_files_once_and_the_task_holds_no_id_and_no_value(
        world, monkeypatch) -> None:
    w = world
    b = _seed(w, w.b)
    _all_file(monkeypatch)
    first = _check(w)
    tasks = _tasks(w)
    assert first.filed == len(EXPECTED) == len(tasks)
    found = _findings(w)
    assert {t.source_ref for t in tasks} == {f["ref"] for f in found.values()}
    for t in tasks:
        assert t.source == mh.SOURCE and t.wrapper_by == mh.ACTOR
        assert t.title.startswith("Calendar health: ")
        words = f"{t.title}\n{t.description}"
        for value in (w.b, *b.values(), SECRET, "Standup", "bad id/!", "uid-dup",
                      "abcde12348", "AAMkAD-abc=", "dig6b.test"):
            assert value not in words
    second = _check(w)
    assert second.filed == 0 and second.open == len(EXPECTED)
    assert len(_tasks(w)) == len(EXPECTED)


@_DB_GATE
def test_with_the_calendar_flag_off_the_run_reads_no_calendar_row(world, monkeypatch) -> None:
    w = world
    _seed(w, w.b)
    monkeypatch.setattr(get_settings(), "calendar_health_orgs", "", raising=False)
    monkeypatch.setattr(get_settings(), "mail_health_orgs", w.b, raising=False)
    _check(w)
    assert not [e for _, _, e in w.log.lines if e.get("store") == mh.CALENDAR]
    monkeypatch.setattr(get_settings(), "mail_health_orgs", "", raising=False)
    assert _check(w) is None


@_DB_GATE
def test_a_connection_of_an_org_with_the_sync_flag_off_is_not_stalled(world, monkeypatch) -> None:
    w = world
    _seed(w, w.b)
    monkeypatch.setattr(get_settings(), "calendar_sync_read", "", raising=False)
    _check(w)
    assert "run_stalled" not in _findings(w)


@_DB_GATE
def test_a_member_outside_the_sync_members_is_not_stalled(world, monkeypatch) -> None:
    """F1 of the DIG-6b review: ``scheduler.is_due`` never takes a member
    outside ``CALENDAR_SYNC_MEMBERS``, so that connection never counts."""
    w = world
    _seed(w, w.b)
    _check(w)
    assert _findings(w)["run_stalled"]["count"] == 1
    w.log.lines.clear()
    monkeypatch.setattr(get_settings(), "calendar_sync_members", "only@elsewhere.test",
                        raising=False)
    _check(w)
    assert "run_stalled" not in _findings(w)


@_DB_GATE
def test_a_never_synced_connection_reads_stalled_after_an_hour(world) -> None:
    w = world
    with w.p.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO integration_connections (organization_id, provider, owning_app, "
            "scope_kind, member_email, status, last_sync_at, created_at) VALUES "
            "(CAST(:o AS uuid), 'outlook_calendar', 'calendar', 'member', 'n@dig6b.test', "
            "'connected', NULL, now() - interval '3 hours'), "
            "(CAST(:o AS uuid), 'google_calendar', 'calendar', 'member', 'm@dig6b.test', "
            "'needs_reconnect', now() - interval '3 hours', now() - interval '3 hours')"),
            {"o": w.b})
    _check(w)
    found = _findings(w)
    assert found["run_stalled"]["count"] == 1 and found["run_stalled"]["provider"] == "outlook"


@_DB_GATE
def test_the_calendar_flag_alone_seeds_the_one_job(world) -> None:
    from tests.unit import _github_r8 as g

    w = world
    _run(w, lambda: mh.seed(w.b, NOW))
    _run(w, lambda: mh.seed(w.b, NOW.replace(minute=40)))
    assert int(g.scalar(w.p, "SELECT count(*) FROM jobs WHERE kind = :k AND "
                        "organization_id = CAST(:o AS uuid)", k=mh.KIND, o=w.b)) == 1
