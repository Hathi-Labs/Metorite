"""DIG-6c — the Zoho Books dataset store in the hourly health check, on a real database (R8).

Spec: ``project-docs/specs/email_app_master_plan.md`` §24.2d and §24.3 (D254,
task 5480). Code: ``gateway/mail_health.py``, the store ``zoho_books`` of
``STORES``, and the reads ``HEALTH_SQL`` of ``gateway/datasets/store.py``.

The harness is the one of ``test_mail_health_r8.py``: a phase-4 promoted
scratch catalog, the role ``acb_app_h3rls`` (not the owner, not a superuser,
not BYPASSRLS). Org A is the operator org. Org B is the customer. Both hold
one broken row of each class, so a read across the tenant boundary doubles a
count.

Run (a private ladder database)::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_zoho_books_health_r8.py -q -rs

A skip is not a pass. The hermetic tests at the top run with no database.

**Mutations (R7).** Run on 2026-12-07, each one red.

* M1. ``HEALTH_SQL["duplicate"]`` partitions by the id alone, not the set ->
  ``test_one_record_in_two_sets_is_no_duplicate``.
* M2. ``_books_context`` takes every connection, not ``api:zoho_books`` ->
  ``test_each_class_reports_its_seeded_rows_once_and_reads_one_tenant``.
* M3. ``check_org`` scans each store with no flag check ->
  ``test_with_the_books_flag_off_the_run_reads_no_dataset_row``.
"""

from __future__ import annotations

import asyncio
import json
import secrets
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

NOW = datetime(2026, 12, 7, 10, 7, tzinfo=UTC)
SECRET = "Secret Corp Zeta"
PROVIDER = "api:zoho_books"
OTHER_PROVIDER = "api:other_books"
#: The count of each class that the seed of one org gives.
EXPECTED = {"empty_row": 1, "duplicate": 2, "bad_id_form": 1, "no_date": 1, "fetch_stalled": 1}


# ══ Hermetic ════════════════════════════════════════════════════════════════


def test_the_books_flag_fails_closed(monkeypatch) -> None:
    s = get_settings()
    org = str(uuid.uuid4())
    monkeypatch.setattr(s, "zoho_books_health_orgs", "", raising=False)
    assert not mh.zoho_books_org_enabled(org)
    monkeypatch.setattr(s, "zoho_books_health_orgs", f" {org.upper()} ", raising=False)
    assert mh.zoho_books_org_enabled(org) and not mh.zoho_books_org_enabled(str(uuid.uuid4()))
    monkeypatch.setattr(s, "zoho_books_health_orgs", "*", raising=False)
    assert mh.zoho_books_org_enabled(org) and not mh.zoho_books_org_enabled("")


def test_the_books_classes_are_one_list_and_each_is_log() -> None:
    from gateway.datasets import store

    assert [k for k, _ in mh.BOOKS_CHECKS] == list(mh.BOOKS_RULES) == list(mh.BOOKS_SEVERITY)
    assert set(mh.BOOKS_SEVERITY.values()) == {mh.LOG}
    assert set(store.HEALTH_SQL) == set(mh.BOOKS_RULES)


def test_each_list_op_of_the_template_has_an_id_key() -> None:
    """The keys come from the template, so a new list op gets its keys with
    no line in ``mail_health``. Each id key ends in ``_id``."""
    keys = mh.books_keys()
    assert keys["list_invoices"] == ("invoice_id", "date")
    assert keys["list_contacts"] == ("contact_id", "")
    assert keys["list_items"] == ("item_id", "")
    assert all(idk.endswith("_id") for idk, _ in keys.values()), keys
    assert all(dk in ("", "date") for _, dk in keys.values())


def test_with_each_flag_off_the_seed_reads_nothing(monkeypatch) -> None:
    s = get_settings()
    for flag in ("mail_health_orgs", "crm_health_orgs", "calendar_health_orgs",
                 "salesforce_health_orgs", "zoho_books_health_orgs"):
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
    monkeypatch.setattr(s, "calendar_health_orgs", "", raising=False)
    monkeypatch.setattr(s, "salesforce_health_orgs", "", raising=False)
    monkeypatch.setattr(s, "zoho_books_health_orgs", w.b, raising=False)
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
        c.execute(text("DELETE FROM data_sets WHERE organization_id = ANY(CAST(:o AS uuid[]))"),
                  {"o": [w.a, w.b]})
        c.execute(text("DELETE FROM integration_connections WHERE provider = ANY(:p) "
                       "AND organization_id = ANY(CAST(:o AS uuid[]))"),
                  {"p": [PROVIDER, OTHER_PROVIDER], "o": [w.a, w.b]})


def _connect(w: W, org: str, provider: str = PROVIDER) -> str:
    """One org API connection through the real writer. Answers its id."""
    from acb_common.db import tenant_session
    from gateway.connections import store as connections
    from gateway.routes.api_connections import OWNING_APP

    async def go() -> str:
        async with tenant_session(org) as db:
            row = await connections.save_no_secret(
                db, org, provider, OWNING_APP, provider_meta={"grant": "use"},
                connected_by="admin@books.test")
            return str(row.id)

    return _run(w, go)


def _set(w: W, org: str, cid: str, op: str, rows: list[dict[str, Any]], *,
         state: str = "ready", age_minutes: int = 1) -> str:
    """One set of *op* with *rows*, made *age_minutes* ago. Answers the handle."""
    handle = f"dset_{secrets.token_hex(16)}"
    with w.p.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO data_sets (id, organization_id, member_email, source_kind, "
            "connection_id, op, row_count, state, created_at, expires_at) VALUES "
            "(:h, CAST(:o AS uuid), 'alice@books.test', 'api', CAST(:c AS uuid), :op, :n, "
            ":st, now() - make_interval(mins => :age), now() + interval '1 day')"),
            {"h": handle, "o": org, "c": cid, "op": op, "n": len(rows), "st": state,
             "age": age_minutes})
        for i, row in enumerate(rows):
            c.execute(text("INSERT INTO data_set_rows (organization_id, data_set_id, ord, row) "
                           "VALUES (CAST(:o AS uuid), :h, :i, CAST(:r AS jsonb))"),
                      {"o": org, "h": handle, "i": i, "r": json.dumps(row)})
    return handle


def _inv(invoice_id: Any, date: Any = "2026-12-01", name: str = "Acme") -> dict[str, Any]:
    return {"invoice_id": invoice_id, "customer_name": name, "date": date, "total": 10}


def _seed(w: W, org: str) -> dict[str, str]:
    """One broken row of each class in *org*, beside clean rows and rows of
    another connection that break each rule and never count. Answers the
    sample ref of each broken row by name."""
    cid = _connect(w, org)
    other = _connect(w, org, OTHER_PROVIDER)
    inv = _set(w, org, cid, "list_invoices", [
        _inv("460000000001"),                         # 0 clean
        {"invoice_id": None, "date": "", "customer_name": ""},  # 1 empty
        _inv("460000000003", name=SECRET),            # 2 dup a
        _inv("460000000003", name=SECRET),            # 3 dup b
        _inv("INV-04/x", name=SECRET),                # 4 bad id
        _inv("460000000005", date=None, name="Widget"),  # 5 no date
    ])
    # The same record in a second set is no duplicate. A contact has no date
    # key, so a row with no date is clean.
    _set(w, org, cid, "list_invoices", [_inv("460000000001")])
    _set(w, org, cid, "list_contacts", [{"contact_id": "460000000099", "contact_name": "C"}])
    stalled = _set(w, org, cid, "list_invoices", [_inv("460000000006")],
                   state="fetching", age_minutes=60)
    _set(w, org, cid, "list_invoices", [_inv("460000000007")], state="fetching", age_minutes=2)
    _set(w, org, cid, "list_invoices", [_inv("460000000008")], state="partial", age_minutes=60)
    # Another connection breaks each rule, and the Books store reads none of it.
    _set(w, org, other, "list_invoices", [{}, _inv("x/1", None), _inv("x/1", None)],
         state="fetching", age_minutes=60)
    return {"cid": cid, "empty": f"{inv}:1", "dup_a": f"{inv}:2", "dup_b": f"{inv}:3",
            "bad_id": f"{inv}:4", "no_date": f"{inv}:5", "stalled": stalled}


def _check(w: W) -> Any:
    return _run(w, lambda: mh.check_org(w.b, NOW))


def _findings(w: W) -> dict[str, dict[str, Any]]:
    lines = [f for f in w.log.events("mail_health.finding") if f.get("store") == mh.ZOHO_BOOKS]
    by_class: dict[str, dict[str, Any]] = {}
    for line in lines:
        assert line["class"] not in by_class, f"{line['class']} reported twice"
        by_class[line["class"]] = line
    return by_class


def _all_file(monkeypatch) -> None:
    for klass in mh.BOOKS_SEVERITY:
        monkeypatch.setitem(mh.BOOKS_SEVERITY, klass, mh.FILE)


@_DB_GATE
def test_each_class_reports_its_seeded_rows_once_and_reads_one_tenant(world) -> None:
    w = world
    b = _seed(w, w.b)
    _seed(w, w.a)  # the same rows in the other tenant: a read across doubles a count
    result = _check(w)
    found = _findings(w)
    assert {k: f["count"] for k, f in found.items()} == EXPECTED
    for f in found.values():
        assert f["subject"] == b["cid"] and f["provider"] == mh.ZOHO_BOOKS
        assert f["severity"] == mh.LOG and f["org"] == w.b
        assert f["ref"] == mh.finding_ref(w.b, b["cid"], f["class"], mh.ZOHO_BOOKS)
    assert set(found["duplicate"]["sample"]) == {b["dup_a"], b["dup_b"]}
    assert found["empty_row"]["sample"] == [b["empty"]]
    assert found["bad_id_form"]["sample"] == [b["bad_id"]]
    assert found["no_date"]["sample"] == [b["no_date"]]
    assert found["fetch_stalled"]["sample"] == [b["stalled"]]
    assert not w.log.events("mail_health.class_failed")
    # Each Books class is log, so no task is filed.
    assert result.filed == 0 and _tasks(w) == []


@_DB_GATE
def test_one_record_in_two_sets_is_no_duplicate(world) -> None:
    w = world
    cid = _connect(w, w.b)
    _set(w, w.b, cid, "list_invoices", [_inv("460000000001"), _inv("460000000002")])
    _set(w, w.b, cid, "list_invoices", [_inv("460000000001"), _inv("460000000002")])
    _check(w)
    assert _findings(w) == {}


@_DB_GATE
def test_a_clean_books_store_logs_one_clean_line(world) -> None:
    w = world
    _connect(w, w.b)
    _check(w)
    assert w.log.events("mail_health.clean") == [{"org": w.b, "store": mh.ZOHO_BOOKS}]


@_DB_GATE
def test_a_file_class_files_once_and_the_task_holds_no_id_and_no_value(
        world, monkeypatch) -> None:
    w = world
    b = _seed(w, w.b)
    _all_file(monkeypatch)
    first = _check(w)
    tasks = _tasks(w)
    assert first.filed == len(EXPECTED) == len(tasks)
    refs = {mh.finding_ref(w.b, b["cid"], k, mh.ZOHO_BOOKS) for k in EXPECTED}
    assert {t.source_ref for t in tasks} == refs
    for t in tasks:
        assert t.source == mh.SOURCE and t.wrapper_by == mh.ACTOR
        assert t.title.startswith("Zoho Books health: ")
        words = f"{t.title}\n{t.description}"
        for value in (w.b, *b.values(), SECRET, "Acme", "Widget", "460000000003",
                      "INV-04/x"):
            assert value not in words
    second = _check(w)
    assert second.filed == 0 and second.open == len(EXPECTED)
    assert len(_tasks(w)) == len(EXPECTED)


@_DB_GATE
def test_with_the_books_flag_off_the_run_reads_no_dataset_row(world, monkeypatch) -> None:
    w = world
    _seed(w, w.b)
    monkeypatch.setattr(get_settings(), "zoho_books_health_orgs", "", raising=False)
    monkeypatch.setattr(get_settings(), "mail_health_orgs", w.b, raising=False)
    _check(w)
    assert not [e for _, _, e in w.log.lines if e.get("store") == mh.ZOHO_BOOKS]
    monkeypatch.setattr(get_settings(), "mail_health_orgs", "", raising=False)
    assert _check(w) is None


@_DB_GATE
def test_the_books_flag_alone_seeds_the_one_job(world) -> None:
    w = world
    _run(w, lambda: mh.seed(w.b, NOW))
    _run(w, lambda: mh.seed(w.b, NOW.replace(minute=40)))
    assert int(g.scalar(w.p, "SELECT count(*) FROM jobs WHERE kind = :k AND "
                        "organization_id = CAST(:o AS uuid)", k=mh.KIND, o=w.b)) == 1
