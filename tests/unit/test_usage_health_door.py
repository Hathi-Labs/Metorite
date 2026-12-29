"""The shape of the health push, with no database. USG-6 (task 7054).

Spec: ``project-docs/specs/operator_usage_analytics.md`` §4.4. What the door writes
is in ``test_usage_health_r8.py``.

The failure modes:

  1. **A word outside the closed list gets in**, or comes back in an answer.
  2. **A total of people says nothing about how many people are behind it.**
  3. **The key list of the Console and the CHECK of the table differ.**
"""
from __future__ import annotations

import json
import re
from datetime import date, timedelta
from pathlib import Path

import pytest

pytest.importorskip("fastapi")
from customer_console import main, usage_days, usage_health, usage_keys

from tests.unit.test_usage_days_door import client  # noqa: F401  (a fixture)

DOOR = "/registry/usage/health"


def row(kind="record", key="task", **more):
    makers = {} if kind in ("answer", "error") else {"makers": 6}
    return {"kind": kind, "key": key, "count": 9, **makers, **more}


def body(*rows, measured=None, **more):
    kinds = measured if measured is not None else sorted({r["kind"] for r in rows})
    return {"org_slug": "acme", "day": date.today().isoformat(),
            "measured": kinds, "rows": list(rows), **more}


#: ⚠️ Each refused word holds ``leak``, so one scan finds an echo.
BAD = {
    "a field of the body": body(row(), leak="leak"),
    "a field of a row": body(row(leak_title="leak")),
    "an unknown kind": body(row(kind="leak")),
    "an unknown measured kind": body(measured=["leak"]),
    "a kind that is measured twice": body(measured=["vote", "vote"]),
    "an unknown key": body(row(key="leak")),
    "a key of another kind": body(row(key="up")),
    "a CRM record, which names no maker": body(row(key="lead")),
    "an unknown module": body(row("answer", "ok", module="leak")),
    "a module on a record": body(row(module="crm")),
    "a department before USG-4": body(row(department="leak")),
    "a row of a kind that is not measured": body(row(), measured=["vote"]),
    "a record that says no number of people": body(row(makers=None)),
    "an answer that says a number of people": body(row("answer", "ok", makers=6)),
    "more people than acts": body(row(count=5)),
    "acts of nobody": body(row(makers=0)),
    "a count under 0": body(row(count=-1)),
    "a count over the column": body(row(count=2**64)),
    "the same row twice": body(row(), row()),
    "a day that is no day": body(row(), day="leak"),
    "too many rows": body(*[row()] * (usage_health.MAX_ROWS + 1)),
}


@pytest.mark.parametrize("sent", [pytest.param(b, id=n) for n, b in BAD.items()])
def test_a_refused_body_gets_422_with_no_value_of_it(client, caplog, sent):  # noqa: F811
    r = client.post(DOOR, content=json.dumps(sent), headers={"Content-Type": "application/json"})
    assert r.status_code == 422, r.text
    assert all(set(e) == {"type", "loc"} for e in r.json()["detail"])
    assert "leak" not in r.text and "leak" not in caplog.text


@pytest.mark.parametrize("back", [-1, usage_days.MAX_AGE_DAYS + 1])
def test_a_day_outside_the_window_is_refused_before_the_database(client, back):  # noqa: F811
    day = (usage_days.today() - timedelta(days=back)).isoformat()
    assert client.post(DOOR, json=body(row(), day=day)).status_code == 422


def test_off_the_door_and_the_read_do_nothing(client, monkeypatch):  # noqa: F811
    monkeypatch.setenv("CUSTOMER_CONSOLE_OPERATOR_TOKEN", "test-operator-token")
    monkeypatch.delenv("OPERATOR_USAGE")
    staff = {"Authorization": "Bearer test-operator-token"}
    for r in (client.post(DOOR, json=body(row())),
              client.get("/admin/usage/health?org_slug=acme", headers=staff)):
        assert (r.status_code, r.json()["detail"]) == (404, "usage_off")


def test_the_read_takes_a_fixed_window_only(client, monkeypatch):  # noqa: F811
    """Fixed windows only (§7.1)."""
    monkeypatch.setenv("CUSTOMER_CONSOLE_OPERATOR_TOKEN", "test-operator-token")
    staff = {"Authorization": "Bearer test-operator-token"}
    r = client.get("/admin/usage/health?org_slug=acme&days=8", headers=staff)
    assert r.status_code == 422
    names = {p.name for p in main.app.routes if getattr(p, "path", "") == "/admin/usage/health"
             for p in p.dependant.query_params}
    assert names == {"org_slug", "days", "older"}


def test_the_kinds_are_the_kinds_of_the_two_tables():
    sql = (Path(__file__).parents[2] / "infra/customer_console/057_usage_health.sql").read_text("utf-8")
    checks = re.findall(r"CHECK \(kind IN \(([^)]*)\)\)", sql)
    assert len(checks) == 2
    for found in checks:
        assert set(re.findall(r"'(\w+)'", found)) == set(usage_keys.HEALTH_KEYS)
    assert set(usage_keys.HEALTH_KEYS) - usage_keys.PEOPLE_KINDS == {"answer", "error"}


def test_an_error_key_is_a_surface_of_the_failure_log():
    sql = (Path(__file__).parents[2] / "infra/postgres").glob("466_*.sql")
    found = re.search(r"surface\s+IN\s*\(([^)]*)\)", next(sql).read_text("utf-8"))
    assert set(re.findall(r"'(\w+)'", found[1])) == usage_keys.HEALTH_KEYS["error"]


def test_no_answer_model_has_a_place_for_a_person():
    fields = {n for m in (main.HealthView, main.HealthKind, main.HealthTotal) for n in m.model_fields}
    assert fields == {"windowDays", "kinds", "kind", "measured", "rows", "key", "module", "count", "partial"}
