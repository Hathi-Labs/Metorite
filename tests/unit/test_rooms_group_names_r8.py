"""R8: the rooms routes show the groups of the caller's own company (task 6042).

Module: ``gateway/routes/rooms.py``. ``org_group`` has row level
security since migration 776, and a role that bypasses RLS reads every
company, so each statement on it must name the organization. Two did not:

* ``GET /chat/directory``, the share picker, listed the groups of every
  company;
* ``GET /chat/sessions/{id}/room`` joined a participant ``group:<slug>`` to
  each group with that slug, in any company. It showed the name of another
  company, or a second row for the one participant.

What this proves on a real Postgres, as the NON-privileged role of the phase-4
rehearsal. Org A and org B each hold a group ``t6042-team``, with different
names, and only org B holds ``t6042-only-b``:

1. the directory of each org lists its own groups and no other, with no query
   and with a query that matches a group of the other org;
2. with no organization the directory lists no group. ``tenant_session``
   refuses, and the statement itself reads nothing on a session that binds no
   tenant;
3. the room of each org shows one row for ``group:t6042-team``, with its own
   name. A slug that only the other org holds shows as the plain subject.

Mutations, each red here: drop the organization from the directory statement,
drop the brackets round its ``OR``, and drop the organization from the join of
the room. The source half is ``test_org_group_reads_name_the_org.py``.
"""

from __future__ import annotations

from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("httpx")

from sqlalchemy import text

from tests.unit import _r8_lists as r8_lists
from tests.unit.test_chat_pin_r8 import (  # noqa: F401 (fixtures)
    _ALICE,
    _BOB,
    _CAROL,
    _chat,
    _user,
    db,
    world,
)
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401 (fixtures)
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

#: Both organizations hold a group with this slug, each with its own name.
_SLUG = "t6042-team"
_NAME_A = "Alpha crew"
_NAME_B = "Bravo crew"
#: Only org B holds this one.
_ONLY_B = "t6042-only-b"
_NAME_ONLY_B = "Merger with Zenith"


@pytest.fixture
def teams(db):  # noqa: F811 (a fixture)
    """The groups, seeded as the superuser. Alice and Bob are in the group of
    org A. Carol is in both groups of org B."""
    with db.admin_engine.begin() as c:
        for org, slug, name, members in (
            (db.org_a, _SLUG, _NAME_A, (_ALICE, _BOB)),
            (db.org_b, _SLUG, _NAME_B, (_CAROL,)),
            (db.org_b, _ONLY_B, _NAME_ONLY_B, (_CAROL,)),
        ):
            gid = c.execute(text(
                "INSERT INTO org_group (organization_id, slug, display_name) "
                "VALUES (CAST(:o AS uuid), :s, :n) RETURNING id"),
                {"o": org, "s": slug, "n": name}).scalar_one()
            for email in members:
                c.execute(text(
                    "INSERT INTO org_group_member (group_id, user_id, organization_id) "
                    "SELECT :g, id, organization_id FROM app_user WHERE email = :e"),
                    {"g": gid, "e": email})
    try:
        yield db
    finally:
        with db.admin_engine.begin() as c:
            c.execute(text("DELETE FROM org_group WHERE slug IN (:a, :b)"),
                      {"a": _SLUG, "b": _ONLY_B})


def _client(email: str, org: str | None, monkeypatch):
    """The real rooms routes behind FastAPI, for one member. Redis and the
    capability cap are not under test, so each answers nothing."""
    from acb_auth import get_current_user
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from gateway.routes import rooms as room_routes

    async def _no_presence(*_a: Any, **_k: Any) -> list[Any]:
        return []

    async def _no_cap(*_a: Any, **_k: Any) -> dict[str, Any]:
        return {"capped": [], "inactive": [], "degraded": False}

    monkeypatch.setattr(room_routes, "read_presence", _no_presence)
    monkeypatch.setattr(room_routes, "_capability_cap", _no_cap)
    app = FastAPI()
    app.get("/chat/directory")(room_routes.directory)
    app.get("/chat/sessions/{session_id}/room")(room_routes.get_room)
    app.dependency_overrides[get_current_user] = lambda: _user(email, org)
    return TestClient(app)


def _listed(client, q: str | None = None) -> list[tuple[str, str, int]]:
    """The groups of the directory: the subject, the name and the count."""
    res = client.get("/chat/directory", params={} if q is None else {"q": q})
    assert res.status_code == 200, res.text
    return [(g["subject"], g["displayName"], g["memberCount"]) for g in res.json()["groups"]]


def _group_row(ns, sid: str, slug: str, org: str) -> None:
    with ns.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO chat_session_participant (session_id, subject, role, "
            "organization_id) VALUES (:s, :g, 'member', CAST(:o AS uuid))"),
            {"s": sid, "g": f"group:{slug}", "o": org})


def test_this_suite_is_on_the_must_run_list() -> None:
    assert "tests/unit/test_rooms_group_names_r8.py" in r8_lists.must_run()


# ── 1. The directory of each organization ───────────────────────────────────


@pytest.mark.parametrize("q", [None, "", "t6042", "crew"])
def test_1_the_directory_of_org_a_lists_only_its_own_group(teams, monkeypatch, q) -> None:
    alice = _client(_ALICE, teams.org_a, monkeypatch)
    assert _listed(alice, q) == [(f"group:{_SLUG}", _NAME_A, 2)]


@pytest.mark.parametrize("q", ["bravo", "only-b", "zenith", "merger with zenith"])
def test_1_a_query_for_a_group_of_org_b_finds_nothing_in_org_a(
    teams, monkeypatch, q: str,
) -> None:
    """Each query matches a slug or a name of org B alone. The name comes
    after the ``OR`` of the statement, so this is the case of the brackets."""
    assert _listed(_client(_ALICE, teams.org_a, monkeypatch), q) == []


def test_1_the_directory_of_org_b_lists_both_of_its_groups(teams, monkeypatch) -> None:
    """Non-vacuity: each query above does match a group, for its own company."""
    carol = _client(_CAROL, teams.org_b, monkeypatch)
    both = [(f"group:{_SLUG}", _NAME_B, 1), (f"group:{_ONLY_B}", _NAME_ONLY_B, 1)]
    assert _listed(carol) == both
    assert _listed(carol, "bravo") == both[:1]
    for q in ("only-b", "zenith", "merger with zenith"):
        assert _listed(carol, q) == both[1:]
    assert _listed(carol, "alpha") == []


@pytest.mark.parametrize("name", ["Équipe Díaz", "E\u0301quipe Di\u0301az", "Equipe Diaz"],
                         ids=["composed", "decomposed", "plain"])
@pytest.mark.parametrize("q", ["diaz", "DÍAZ", "di\u0301az", "équipe d"])
def test_1_an_accent_hides_no_person_and_no_group(teams, monkeypatch, name: str, q: str) -> None:
    """Task 7520. Mutation: ``lower()`` alone on one side of the search."""
    with teams.admin_engine.begin() as c:
        old = c.execute(text("SELECT display_name FROM app_user WHERE email = :e"), {"e": _BOB}).scalar_one()
        c.execute(text("UPDATE app_user SET display_name = :n WHERE email = :e"), {"n": name, "e": _BOB})
        c.execute(text("UPDATE org_group SET display_name = :n WHERE slug = :s "
                       "AND organization_id = CAST(:o AS uuid)"), {"n": name, "s": _SLUG, "o": teams.org_a})
    try:
        alice = _client(_ALICE, teams.org_a, monkeypatch)
        assert _listed(alice, q) == [(f"group:{_SLUG}", name, 2)]
        people = alice.get("/chat/directory", params={"q": q}).json()["people"]
        assert [(p["subject"], p["displayName"]) for p in people] == [(_BOB, name)]
        carol = _client(_CAROL, teams.org_b, monkeypatch).get("/chat/directory", params={"q": q}).json()
        assert carol == {"people": [], "groups": []}
    finally:
        with teams.admin_engine.begin() as c:
            c.execute(text("UPDATE app_user SET display_name = :n WHERE email = :e"), {"n": old, "e": _BOB})


# ── 2. No organization ──────────────────────────────────────────────────────


@pytest.mark.parametrize("org", [None, ""])
def test_2_with_no_organization_the_directory_refuses(teams, monkeypatch, org) -> None:
    from acb_common.db import TenantUnbound

    nobody = _client(_ALICE, org, monkeypatch)
    for q in (None, "t6042", "zenith"):
        with pytest.raises(TenantUnbound):
            _listed(nobody, q)


@pytest.mark.parametrize("q", ["", "t6042", "zenith"])
def test_2_with_no_organization_the_statement_itself_reads_no_group(
    teams, monkeypatch, q: str,
) -> None:
    """The second wall: on a session that binds no tenant, the statement finds
    no group. So a later change of the session does not open the read again."""
    import acb_graph
    from gateway.routes import rooms as room_routes

    monkeypatch.setattr(acb_graph, "tenant_session", lambda _org: acb_graph.get_session())
    assert room_routes._directory(q, None) == {"people": [], "groups": []}


# ── 3. The room page ────────────────────────────────────────────────────────


@pytest.mark.parametrize("side", ["a", "b"])
def test_3_the_room_shows_one_row_for_a_group_with_the_name_of_its_own_org(
    teams, monkeypatch, side: str,
) -> None:
    org, owner, name = {
        "a": (teams.org_a, _ALICE, _NAME_A), "b": (teams.org_b, _CAROL, _NAME_B),
    }[side]
    sid = _chat(teams, org=org, owner=owner, visibility="people")
    _group_row(teams, sid, _SLUG, org)
    res = _client(owner, org, monkeypatch).get(f"/chat/sessions/{sid}/room")
    assert res.status_code == 200, res.text
    people = res.json()["participants"]
    assert sorted(p["subject"] for p in people) == sorted([owner, f"group:{_SLUG}"])
    [group] = [p for p in people if p["kind"] == "group"]
    assert group["displayName"] == name


def test_3_a_slug_that_only_the_other_org_holds_shows_as_the_plain_subject(
    teams, monkeypatch,
) -> None:
    """The row stays, because the join is a LEFT JOIN. The name does not cross."""
    sid = _chat(teams, org=teams.org_a, owner=_ALICE, visibility="people")
    _group_row(teams, sid, _ONLY_B, teams.org_a)
    res = _client(_ALICE, teams.org_a, monkeypatch).get(f"/chat/sessions/{sid}/room")
    assert res.status_code == 200, res.text
    shown = {p["subject"]: p["displayName"] for p in res.json()["participants"]}
    assert set(shown) == {_ALICE, f"group:{_ONLY_B}"}
    assert shown[f"group:{_ONLY_B}"] == f"group:{_ONLY_B}"
