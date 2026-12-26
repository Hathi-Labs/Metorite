"""Task 6836: the Console's yes-or-no door, ``POST /v1/ai/allowed`` (R8).

Spec: ``project-docs/specs/customer_console.md`` §6A.10d. The door has no rule of
its own: ``ServingCaller`` refuses a closed organization, as on each door that
serves AI. It writes no usage row and no credit row.

R8, on ``CUSTOMER_CONSOLE_DATABASE_URL``. The imported ``pytestmark`` skips without it.
⚠️ Keep the name here: ``affected_tests.py --r8`` reads the text of this file, and it
puts only a file that names it into the release gate (task 6877).
"""
from __future__ import annotations

import uuid

import pytest

pytest.importorskip("fastapi")
from acb_llm import run_errors
from sqlalchemy import text

# ``_schema``, ``_box``, ``client`` and ``db`` are fixtures used by name.
from tests.unit.test_router_deployment_arm import (  # noqa: F401
    OP,
    _box,
    _mint_deployment_key,
    _org_id,
    _provision,
    _schema,
    client,
    db,
    pytestmark,
)

DOOR = "/v1/ai/allowed"
_ROWS = "SELECT (SELECT count(*) FROM usage_event), (SELECT count(*) FROM credit_ledger)"


@pytest.fixture
def org(client, db):  # noqa: F811
    owner = f"o-{uuid.uuid4().hex[:8]}@example.com"
    slug = _provision(client, owner=owner)
    token = client.post("/keys", headers=OP, json={"org_slug": slug}).json()["token"]
    box = _mint_deployment_key(db, capabilities=["serve"])
    return _org_id(db, slug), [
        {"Authorization": f"Bearer {token}"},
        {"Authorization": f"Bearer {box}", "X-CC-Member": owner, "X-CC-Member-Proven": "1"},
    ]


@pytest.mark.parametrize("state,allowed", [
    ("trial", True), ("active", True), ("past_due", True),
    ("suspended", False), ("cancelled", False), ("deleted", False)])
def test_the_door_follows_the_state_with_both_keys(client, db, org, state, allowed):  # noqa: F811
    org_id, both = org
    with db.begin() as c:
        c.execute(text("UPDATE organization SET status = :s WHERE id = :o"),
                  {"s": state, "o": org_id})
        before = c.execute(text(_ROWS)).one()
    for headers in both:
        r = client.post(DOOR, headers=headers)
        if allowed:
            assert (r.status_code, r.json()) == (200, {"use_ai": True})
        else:
            # The gate of the box reads this text. A new text would read "unknown".
            assert run_errors.org_is_closed(r.status_code, r.json()), r.text
    with db.begin() as c:
        assert c.execute(text(_ROWS)).one() == before


def test_a_key_that_may_not_serve_is_refused_and_says_nothing_of_the_state(client, db):  # noqa: F811
    token = _mint_deployment_key(db, capabilities=["resolve"])
    r = client.post(DOOR, headers={"Authorization": f"Bearer {token}",
                                   "X-CC-Member": "a@example.com", "X-CC-Member-Proven": "1"})
    assert r.status_code == 403 and not run_errors.org_is_closed(403, r.json())
    assert client.post(DOOR).status_code == 401
