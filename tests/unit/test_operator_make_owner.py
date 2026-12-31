"""The operator door's make owner (task 6438): the ladder, and the body on R8.

An operator presses "Make owner" on a row of People & seats. The operator
console makes the person a registry owner on the Customer Console, then calls
``POST /internal/operator/organizations/{slug}/members/{email}/make-owner``.
This door adds the tenant ``owner`` role, and the roles the person holds stay.

Two halves:

* **The ladder, on the REAL ``gateway.main.app``**: both tokens, the
  ship-dark 503, the opt-in act (an unset ``GATEWAY_OPERATOR_ACTS`` is 403),
  and the 404 for an unknown slug. Nothing is written on any refusal.
* **The body, against a REAL Postgres** (R8), as the non-privileged role of
  the phase-4 rehearsal. The role write is SQL, and a fake agrees with any
  SQL. A member becomes owner and keeps each role; the other owner stays
  owner; a repeat writes nothing; a non-member is a 404; a removed or
  suspended member is a 409.
"""
from __future__ import annotations

from typing import Any

import pytest

pytest.importorskip("fastapi")

import acb_auth.offboard as offboard
from fastapi.testclient import TestClient
from sqlalchemy import text

from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    promoted,
)
from tests.unit.test_operator_member_add import (  # noqa: F401
    _address,
    _dsn,
    _roles,
    _row,
    _seed,
    world,
)

INTERNAL = "test-internal-token"
OPERATOR = "test-gateway-operator-token"
PERSON = "akram@shaurryatele.test"


# ── The ladder, on the real app ─────────────────────────────────────────────


@pytest.fixture
def ladder(monkeypatch):
    """The real app, with the org lookup and the role writer recorded."""
    from gateway.routes import operator as op

    seen: dict[str, list[Any]] = {"slugs": [], "written": []}

    async def _org_for(slug):
        seen["slugs"].append(slug)
        return None

    async def _set_roles(*a, **kw):  # pragma: no cover — must never run here
        seen["written"].append(a)
        raise AssertionError("the ladder reached the role writer")

    monkeypatch.setattr(offboard, "organization_id_for_slug", _org_for)
    monkeypatch.setattr(op, "set_roles", _set_roles)
    monkeypatch.setenv("GATEWAY_INTERNAL_TOKEN", INTERNAL)
    monkeypatch.setenv("GATEWAY_OPERATOR_TOKEN", OPERATOR)
    monkeypatch.setenv("GATEWAY_OPERATOR_ACTS", "member_add,member_make_owner")
    from gateway.main import app

    return TestClient(app), seen


def _post(client, *, slug="acme", email=PERSON, bearer=INTERNAL, operator=OPERATOR,
          body=None, check=False):
    headers = {}
    if bearer is not None:
        headers["Authorization"] = f"Bearer {bearer}"
    if operator is not None:
        headers["X-Operator-Token"] = operator
    return client.post(
        f"/internal/operator/organizations/{slug}/members/{email}/make-owner"
        + ("?check=true" if check else ""),
        headers=headers,
        json=body,
    )


class TestTheLadder:
    def test_the_app_gate_refuses_first(self, ladder):
        client, seen = ladder
        assert _post(client, bearer=None).status_code == 401
        assert seen["slugs"] == []

    def test_no_operator_token_is_refused(self, ladder):
        client, seen = ladder
        assert _post(client, operator=None).status_code == 401
        assert _post(client, operator="not-it").status_code == 401
        assert seen["slugs"] == []

    def test_ship_dark_an_unset_operator_token_answers_503(self, ladder, monkeypatch):
        client, seen = ladder
        monkeypatch.delenv("GATEWAY_OPERATOR_TOKEN", raising=False)
        assert _post(client).status_code == 503
        assert seen["slugs"] == []

    def test_an_unset_act_list_keeps_the_act_off(self, ladder, monkeypatch):
        """Metorite sets no list, so its door does not change (task 6438)."""
        client, seen = ladder
        monkeypatch.delenv("GATEWAY_OPERATOR_ACTS", raising=False)
        assert _post(client).status_code == 403
        assert seen["slugs"] == []

    def test_a_list_without_the_act_is_403(self, ladder, monkeypatch):
        client, seen = ladder
        monkeypatch.setenv("GATEWAY_OPERATOR_ACTS", "member_add,member_remove")
        assert _post(client).status_code == 403
        assert seen["slugs"] == []

    def test_an_address_with_no_at_is_400(self, ladder):
        client, seen = ladder
        assert _post(client, email="akram").status_code == 400
        assert seen["slugs"] == []

    def test_an_unknown_slug_is_404_and_writes_nothing(self, ladder):
        client, seen = ladder
        r = _post(client, slug="nope")
        assert r.status_code == 404, r.text
        assert seen["slugs"] == ["nope"]
        assert seen["written"] == []


class TestTheCheckModeLadder:
    """Review P1: the check mode has the SAME gate as the write."""

    def test_no_operator_token_is_refused(self, ladder):
        client, seen = ladder
        assert _post(client, operator=None, check=True).status_code == 401
        assert _post(client, operator="not-it", check=True).status_code == 401
        assert seen["slugs"] == []

    def test_the_internal_token_gate_is_first(self, ladder):
        client, seen = ladder
        assert _post(client, bearer=None, check=True).status_code == 401
        assert seen["slugs"] == []

    def test_an_act_left_out_is_403(self, ladder, monkeypatch):
        client, seen = ladder
        monkeypatch.delenv("GATEWAY_OPERATOR_ACTS", raising=False)
        assert _post(client, check=True).status_code == 403
        monkeypatch.setenv("GATEWAY_OPERATOR_ACTS", "member_add")
        assert _post(client, check=True).status_code == 403
        assert seen["slugs"] == []

    def test_an_unknown_slug_is_404_and_writes_nothing(self, ladder):
        client, seen = ladder
        assert _post(client, slug="nope", check=True).status_code == 404
        assert seen["slugs"] == ["nope"]
        assert seen["written"] == []


def test_the_act_is_opt_in_and_every_other_act_is_not(monkeypatch):
    from gateway.routes import operator as op

    monkeypatch.delenv("GATEWAY_OPERATOR_ACTS", raising=False)
    # SGN-8 (task 6621) added the second one: it makes a company and its owner.
    # WN-9 (task 7160) added the third one: a read of the nudge counts of a company.
    assert frozenset({"member_make_owner", "organization_provision", "nudge_report"}) == op.OPT_IN_ACTS
    assert not op._operator_act_enabled("organization_provision")
    assert not op._operator_act_enabled("member_make_owner")
    for act in sorted(op.OPERATOR_ACTS - op.OPT_IN_ACTS):
        assert op._operator_act_enabled(act), act
    monkeypatch.setenv("GATEWAY_OPERATOR_ACTS", "member_make_owner")
    assert op._operator_act_enabled("member_make_owner")


# ── The body, against a real Postgres (R8) ──────────────────────────────────


@pytest.fixture
def owners(world):  # noqa: F811 — a fixture
    """The ``world`` of the add suite, plus an ``admin`` role in org A."""
    with world.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO org_role (organization_id, slug, display_name, is_system, rank) "
            "VALUES (CAST(:o AS uuid), 'admin', 'admin', true, 10) ON CONFLICT DO NOTHING"),
            {"o": world.org_a})
    return world


async def _make(ns, email: str, slug: str = "h3rls-a", *,
                check: bool = False) -> dict[str, Any]:
    from gateway.routes import operator as op

    async with tenant_engine_scope(_dsn(ns)):
        return await op.make_organization_owner(
            slug=slug, email=email, check=check, x_operator_token="t")


def _legacy_role(ns, email: str) -> str:
    with ns.admin_engine.connect() as c:
        return str(c.execute(text(
            "SELECT role FROM app_user WHERE lower(email) = :e"), {"e": email}).scalar_one())


@_DB_GATE
async def test_a_member_becomes_owner_and_keeps_each_role(owners) -> None:
    a = _address("admin")
    _seed(owners, a, owners.org_a, "active", role="admin")
    out = await _make(owners, a)
    assert out["changed"] is True
    assert out["roles"] == ["owner", "admin"]
    # Additive: the roles after are a superset of the roles before.
    assert set(_roles(owners, a)) >= {"admin", "owner"}
    assert _legacy_role(owners, a) == "executive"
    assert a in owners.hops["invalidated"]
    assert owners.hops["audit"][0][0][1] == "org.member_made_owner"


@_DB_GATE
async def test_the_other_owner_stays_owner(owners) -> None:
    founder = _address("founder")
    a = _address("heir")
    _seed(owners, founder, owners.org_a, "active", role="owner")
    _seed(owners, a, owners.org_a, "active", role="member")
    await _make(owners, a)
    assert _roles(owners, founder) == ["owner"]
    assert _row(owners, founder)["status"] == "active"
    assert _roles(owners, a) == ["member", "owner"]


@_DB_GATE
async def test_an_invited_member_takes_the_role_and_stays_invited(owners) -> None:
    a = _address("invited")
    _seed(owners, a, owners.org_a, "invited", role="member")
    out = await _make(owners, a)
    assert out["status"] == "invited"
    assert _row(owners, a)["status"] == "invited"
    assert _roles(owners, a) == ["member", "owner"]


@_DB_GATE
async def test_a_repeat_is_a_no_change_with_no_audit(owners) -> None:
    a = _address("twice")
    _seed(owners, a, owners.org_a, "active", role="member")
    await _make(owners, a)
    owners.hops["audit"].clear()
    out = await _make(owners, a)
    assert out["changed"] is False
    assert owners.hops["audit"] == []
    assert _roles(owners, a) == ["member", "owner"]


@_DB_GATE
async def test_a_non_member_is_404_and_writes_nothing(owners) -> None:
    from fastapi import HTTPException

    a = _address("stranger")
    owners.made.append(a)
    with pytest.raises(HTTPException) as err:
        await _make(owners, a)
    assert err.value.status_code == 404
    assert _row(owners, a) is None
    assert owners.hops["audit"] == []


@_DB_GATE
async def test_a_member_of_another_org_is_404_and_keeps_its_roles(owners) -> None:
    from fastapi import HTTPException

    a = _address("other")
    _seed(owners, a, owners.org_b, "active")
    with pytest.raises(HTTPException) as err:
        await _make(owners, a)
    assert err.value.status_code == 404
    assert _row(owners, a)["org"] == owners.org_b
    assert _roles(owners, a) == []


@_DB_GATE
@pytest.mark.parametrize("held", ["removed", "suspended"])
async def test_a_removed_or_suspended_member_is_409_and_unchanged(owners, held) -> None:
    from fastapi import HTTPException

    a = _address(held)
    _seed(owners, a, owners.org_a, held, role="member")
    with pytest.raises(HTTPException) as err:
        await _make(owners, a)
    assert err.value.status_code == 409
    assert _roles(owners, a) == ["member"]
    assert owners.hops["audit"] == []


# ── The check mode, against a real Postgres (R8, review P1) ─────────────────


@_DB_GATE
async def test_check_answers_eligible_and_writes_nothing(owners) -> None:
    a = _address("check")
    _seed(owners, a, owners.org_a, "active", role="member")
    out = await _make(owners, a, check=True)
    assert out["eligible"] is True
    assert out["already_owner"] is False
    assert _roles(owners, a) == ["member"]
    assert _legacy_role(owners, a) == "employee"
    assert owners.hops["audit"] == []
    assert owners.hops["invalidated"] == []


@_DB_GATE
async def test_check_says_already_owner(owners) -> None:
    a = _address("checkowner")
    _seed(owners, a, owners.org_a, "active", role="owner")
    out = await _make(owners, a, check=True)
    assert out == {"email": a, "eligible": True, "already_owner": True,
                   "status": "active", "roles": ["owner"]}
    assert owners.hops["audit"] == []


@_DB_GATE
async def test_check_of_an_invited_member_is_eligible(owners) -> None:
    a = _address("checkinvited")
    _seed(owners, a, owners.org_a, "invited", role="member")
    out = await _make(owners, a, check=True)
    assert out["eligible"] is True
    assert _roles(owners, a) == ["member"]


@_DB_GATE
async def test_check_of_a_non_member_is_404(owners) -> None:
    from fastapi import HTTPException

    a = _address("checkstranger")
    owners.made.append(a)
    with pytest.raises(HTTPException) as err:
        await _make(owners, a, check=True)
    assert err.value.status_code == 404
    assert _row(owners, a) is None


@_DB_GATE
async def test_check_of_a_member_of_another_org_is_404(owners) -> None:
    from fastapi import HTTPException

    a = _address("checkother")
    _seed(owners, a, owners.org_b, "active", role=None)
    with pytest.raises(HTTPException) as err:
        await _make(owners, a, check=True)
    assert err.value.status_code == 404


@_DB_GATE
@pytest.mark.parametrize("held", ["removed", "suspended"])
async def test_check_of_a_removed_or_suspended_member_is_409(owners, held) -> None:
    from fastapi import HTTPException

    a = _address(f"check{held}")
    _seed(owners, a, owners.org_a, held, role="member")
    with pytest.raises(HTTPException) as err:
        await _make(owners, a, check=True)
    assert err.value.status_code == 409
    assert _roles(owners, a) == ["member"]
    assert owners.hops["audit"] == []
