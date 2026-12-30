"""The operator door's member add (task 6348) — the ladder, and the body on R8.

Ishaan seated a person on an Aroh company on 2026-12-15 (operator.aroh.si,
People & seats, "Seat a person by email"). The Console wrote a seat, and the
person still saw the no-company screen of the app: ``POST /billing/seats``
writes a ``seat_assignment`` and no membership on either plane. The fix is
``POST /internal/operator/organizations/{slug}/members``, which the operator
console calls after the seat.

Two halves:

* **The ladder, on the REAL ``gateway.main.app``** (the reason
  ``test_operator_door.py`` gives): both tokens, the ship-dark 503, the 422
  for a body that names a role, and the 404 for an unknown slug. Nothing is
  written on any refusal.
* **The body, against a REAL Postgres** (R8), as the non-privileged role of
  the phase-4 rehearsal. ``provision_member`` is SQL, and a fake agrees with
  any SQL. A new person becomes ``active`` with the ``member`` role; a repeat
  writes nothing; an ``invited`` member becomes ``active`` and keeps their
  roles; a ``removed`` member is a 409 and stays removed; a member of another
  org is a 404 and gains no row here.
"""
from __future__ import annotations

import uuid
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

INTERNAL = "test-internal-token"
OPERATOR = "test-gateway-operator-token"
AKRAM = "akram@shaurryatele.test"


# ── The ladder, on the real app ─────────────────────────────────────────────


@pytest.fixture
def ladder(monkeypatch):
    """The real app, with the org lookup and the writer recorded."""
    from gateway.routes import operator as op

    seen: dict[str, list[Any]] = {"slugs": [], "provisioned": []}

    async def _org_for(slug):
        seen["slugs"].append(slug)
        return None

    async def _provision(*a, **kw):  # pragma: no cover — must never run here
        seen["provisioned"].append(kw)
        raise AssertionError("the ladder reached the writer")

    monkeypatch.setattr(offboard, "organization_id_for_slug", _org_for)
    monkeypatch.setattr(op, "provision_member", _provision)
    monkeypatch.setenv("GATEWAY_INTERNAL_TOKEN", INTERNAL)
    monkeypatch.setenv("GATEWAY_OPERATOR_TOKEN", OPERATOR)
    from gateway.main import app

    return TestClient(app), seen


def _post(client, body=None, *, slug="acme", bearer=INTERNAL, operator=OPERATOR):
    headers = {}
    if bearer is not None:
        headers["Authorization"] = f"Bearer {bearer}"
    if operator is not None:
        headers["X-Operator-Token"] = operator
    return client.post(
        f"/internal/operator/organizations/{slug}/members",
        json={"email": AKRAM} if body is None else body,
        headers=headers,
    )


class TestTheLadder:
    def test_the_app_gate_refuses_first(self, ladder):
        client, seen = ladder
        r = _post(client, bearer=None)
        assert r.status_code == 401, r.text
        assert seen["slugs"] == []

    def test_the_internal_token_alone_is_refused(self, ladder):
        client, seen = ladder
        assert _post(client, operator=None).status_code == 401
        assert _post(client, operator="not-it").status_code == 401
        assert seen["slugs"] == []

    def test_ship_dark_an_unset_operator_token_answers_503(self, ladder, monkeypatch):
        client, seen = ladder
        monkeypatch.delenv("GATEWAY_OPERATOR_TOKEN", raising=False)
        assert _post(client).status_code == 503
        assert seen["slugs"] == []

    @pytest.mark.parametrize("extra", [{"role": "owner"}, {"status": "active"},
                                       {"organization_id": "x"}])
    def test_a_body_that_names_more_than_the_person_is_422(self, ladder, extra):
        client, seen = ladder
        r = _post(client, {"email": AKRAM, **extra})
        assert r.status_code == 422, r.text
        assert seen["slugs"] == []

    def test_an_address_with_no_at_is_400(self, ladder):
        client, seen = ladder
        assert _post(client, {"email": "akram"}).status_code == 400
        assert seen["slugs"] == []

    def test_an_unknown_slug_is_404_and_writes_nothing(self, ladder):
        client, seen = ladder
        r = _post(client, slug="nope")
        assert r.status_code == 404, r.text
        assert seen["slugs"] == ["nope"]
        assert seen["provisioned"] == []


# ── The body, against a real Postgres (R8) ──────────────────────────────────


def _address(tag: str) -> str:
    return f"{tag}.{uuid.uuid4().hex[:8]}@seat6348.test"


@pytest.fixture
def world(promoted, monkeypatch):  # noqa: F811 — a fixture
    """Org A with its ``owner`` and ``member`` roles, the hops that leave
    Postgres recorded, and this module's rows removed after."""
    from gateway.routes import operator as op

    for slug, rank in (("owner", 0), ("member", 50)):
        with promoted.admin_engine.begin() as c:
            c.execute(text(
                "INSERT INTO org_role (organization_id, slug, display_name, is_system, rank) "
                "VALUES (CAST(:o AS uuid), :s, :s, true, :r) ON CONFLICT DO NOTHING"),
                {"o": promoted.org_a, "s": slug, "r": rank})

    hops: dict[str, list[Any]] = {"mirrors": [], "status": [], "audit": [], "invalidated": []}

    async def _mirror(**kw):
        hops["mirrors"].append(kw)

    async def _status(**kw):
        hops["status"].append(kw)

    async def _org_for(slug: str):
        return {"h3rls-a": promoted.org_a, "h3rls-b": promoted.org_b}.get(slug)

    monkeypatch.setattr(op, "_require_operator_token", lambda *_a: None)
    monkeypatch.setattr(offboard, "organization_id_for_slug", _org_for)
    monkeypatch.setattr(op, "mirror_identity_membership", _mirror)
    monkeypatch.setattr(op, "mirror_membership_status", _status)
    monkeypatch.setattr(op, "invalidate_for", lambda *e: hops["invalidated"].extend(e))
    monkeypatch.setattr(op, "record_admin_change",
                        lambda *a, **k: hops["audit"].append((a, k)))
    made: list[str] = []
    promoted.made = made
    promoted.hops = hops
    yield promoted
    with promoted.admin_engine.begin() as c:
        for email in made:
            c.execute(text(
                "DELETE FROM user_role WHERE user_id IN "
                "(SELECT id FROM app_user WHERE lower(email) = :e)"), {"e": email})
            c.execute(text("DELETE FROM app_user WHERE lower(email) = :e"), {"e": email})


def _row(ns, email: str) -> dict[str, Any] | None:
    with ns.admin_engine.connect() as c:
        r = c.execute(text(
            "SELECT organization_id::text AS org, status, joined_at FROM app_user "
            "WHERE lower(email) = :e"), {"e": email}).mappings().first()
    return dict(r) if r else None


def _roles(ns, email: str) -> list[str]:
    with ns.admin_engine.connect() as c:
        return sorted(c.execute(text(
            "SELECT r.slug FROM user_role ur JOIN org_role r ON r.id = ur.role_id "
            "JOIN app_user u ON u.id = ur.user_id WHERE lower(u.email) = :e"),
            {"e": email}).scalars().all())


def _seed(ns, email: str, org: str, status: str, role: str | None = None) -> None:
    ns.made.append(email)
    with ns.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO app_user (email, display_name, role, status, organization_id) "
            "VALUES (:e, :e, 'employee', :s, CAST(:o AS uuid))"),
            {"e": email, "s": status, "o": org})
        if role:
            c.execute(text(
                "INSERT INTO user_role (user_id, role_id, organization_id) "
                "SELECT u.id, r.id, CAST(:o AS uuid) FROM app_user u, org_role r "
                "WHERE u.email = :e AND r.organization_id = CAST(:o AS uuid) "
                "AND r.slug = :role"), {"e": email, "o": org, "role": role})


def _dsn(ns) -> str:
    return ns.app_url.render_as_string(hide_password=False)


async def _add(ns, email: str, slug: str = "h3rls-a") -> dict[str, Any]:
    from gateway.routes import operator as op

    async with tenant_engine_scope(_dsn(ns)):
        return await op.add_organization_member(
            slug=slug, body=op.MemberSeat(email=email), x_operator_token="t")


@_DB_GATE
async def test_a_new_person_becomes_an_active_member(world) -> None:
    a = _address("new")
    world.made.append(a)
    out = await _add(world, a)
    assert out == {"email": a, "created": True, "status": "active", "roles": ["member"]}
    row = _row(world, a)
    assert row["org"] == world.org_a
    assert row["status"] == "active"
    assert row["joined_at"] is not None
    assert _roles(world, a) == ["member"]
    # The post-commit mirrors ran, and the cached access was dropped.
    assert world.hops["mirrors"][0]["status"] == "active"
    assert world.hops["status"] == [{"email": a, "org_id": world.org_a, "status": "active"}]
    assert a in world.hops["invalidated"]
    assert world.hops["audit"][0][0][1] == "org.member_added"


@_DB_GATE
async def test_a_repeat_writes_nothing(world) -> None:
    a = _address("again")
    world.made.append(a)
    await _add(world, a)
    world.hops["audit"].clear()
    out = await _add(world, a)
    assert out == {"email": a, "created": False, "status": "active", "already_member": True}
    assert world.hops["audit"] == []
    assert _roles(world, a) == ["member"]


@_DB_GATE
async def test_an_active_admin_is_never_demoted(world) -> None:
    a = _address("admin")
    _seed(world, a, world.org_a, "active", role="owner")
    out = await _add(world, a)
    assert out["already_member"] is True
    assert _roles(world, a) == ["owner"]


@_DB_GATE
async def test_an_invited_member_becomes_active_and_keeps_their_roles(world) -> None:
    a = _address("invited")
    _seed(world, a, world.org_a, "invited", role="owner")
    out = await _add(world, a)
    assert out["created"] is False
    assert out["status"] == "active"
    assert _row(world, a)["status"] == "active"
    assert _roles(world, a) == ["owner"]


@_DB_GATE
@pytest.mark.parametrize("held", ["removed", "suspended"])
async def test_a_removed_or_suspended_member_is_409_and_unchanged(world, held) -> None:
    from fastapi import HTTPException

    a = _address(held)
    _seed(world, a, world.org_a, held, role="member")
    with pytest.raises(HTTPException) as err:
        await _add(world, a)
    assert err.value.status_code == 409
    assert err.value.detail["status"] == held
    assert _row(world, a)["status"] == held
    assert world.hops["audit"] == []


@_DB_GATE
async def test_a_member_of_another_org_is_404_and_gains_no_row_here(world) -> None:
    from fastapi import HTTPException

    a = _address("other")
    _seed(world, a, world.org_b, "active")
    with pytest.raises(HTTPException) as err:
        await _add(world, a)
    assert err.value.status_code == 404
    row = _row(world, a)
    assert row["org"] == world.org_b, "the add moved a member of another org"
    # Postgres 16.16 refuses the upsert with 42501, where 16.13 skips the row.
    # Both minors must answer 404, with no mirror and no audit entry.
    assert world.hops["mirrors"] == []
    assert world.hops["audit"] == []


@_DB_GATE
async def test_an_org_made_by_signup_has_the_member_role_the_door_gives(world, monkeypatch) -> None:
    """The fixture seeds its own roles, so this case proves the real path: an
    Aroh company is made by ``provision_organization`` (the signup mirror and
    ``provision_local_organization``), and that seeds ``member``. Without it
    the door would answer 400 "Unknown role(s)" on production."""
    slug = f"seat6348-{uuid.uuid4().hex[:8]}"
    founder = _address("founder")
    with world.admin_engine.begin() as c:
        org = str(c.execute(text(
            "SELECT provision_organization(CAST(:s AS TEXT), CAST(:n AS TEXT), "
            "CAST(:o AS TEXT))"), {"s": slug, "n": "Shaurrya", "o": founder}).scalar_one())

    async def _org_for(s: str):
        return org if s == slug else None

    monkeypatch.setattr(offboard, "organization_id_for_slug", _org_for)
    a = _address("akram")
    world.made.extend([a, founder])
    out = await _add(world, a, slug=slug)
    assert out["status"] == "active"
    assert out["roles"] == ["member"]
    assert _row(world, a)["org"] == org
    assert _roles(world, a) == ["member"]


# ── GATEWAY_OPERATOR_ACTS: the per-deployment act list (task 6348) ──────────

def _arm(monkeypatch, acts: str | None) -> None:
    monkeypatch.setenv("GATEWAY_OPERATOR_TOKEN", "t" * 40)
    if acts is None:
        monkeypatch.delenv("GATEWAY_OPERATOR_ACTS", raising=False)
    else:
        monkeypatch.setenv("GATEWAY_OPERATOR_ACTS", acts)


def test_unset_act_list_allows_every_act(monkeypatch):
    from fastapi import HTTPException  # noqa: F401
    from gateway.routes import operator as op

    _arm(monkeypatch, None)
    # Task 6438: an opt-in act needs an explicit entry, so it is left out here.
    for act in sorted(op.OPERATOR_ACTS - op.OPT_IN_ACTS):
        op._require_operator_token("t" * 40, act)


def test_blank_act_list_allows_every_act(monkeypatch):
    from gateway.routes import operator as op

    _arm(monkeypatch, "  ")
    op._require_operator_token("t" * 40, "purge")


def test_act_list_refuses_a_left_out_act_with_403(monkeypatch):
    import pytest
    from fastapi import HTTPException
    from gateway.routes import operator as op

    _arm(monkeypatch, "member_add, rename")
    op._require_operator_token("t" * 40, "member_add")
    with pytest.raises(HTTPException) as e:
        op._require_operator_token("t" * 40, "purge")
    assert e.value.status_code == 403


def test_bad_token_is_401_before_the_act_check(monkeypatch):
    import pytest
    from fastapi import HTTPException
    from gateway.routes import operator as op

    _arm(monkeypatch, "member_add")
    with pytest.raises(HTTPException) as e:
        op._require_operator_token("x" * 40, "purge")
    assert e.value.status_code == 401


def test_aroh_template_leaves_purge_out():
    from pathlib import Path

    text = Path(__file__).resolve().parents[2].joinpath(
        "deploy/gcp/env/app.env.template").read_text(encoding="utf-8")
    line = next(ln for ln in text.splitlines() if ln.startswith("GATEWAY_OPERATOR_ACTS="))
    acts = {a.strip() for a in line.split("=", 1)[1].split(",")}
    assert "purge" not in acts
    assert "member_add" in acts
    # SGN-8: an opt-in act is off until the list names it.
    assert "organization_provision" in acts
    from gateway.routes import operator as op

    assert acts <= op.OPERATOR_ACTS, "the template names an act that does not exist"


def test_every_door_route_names_a_known_act():
    import re
    from pathlib import Path

    from gateway.routes import operator as op

    src = Path(op.__file__).read_text(encoding="utf-8")
    named = re.findall(r'_require_operator_token\(x_operator_token, "([a-z_]+)"\)', src)
    assert len(named) == 10 and set(named) == op.OPERATOR_ACTS


# ── The hidden-conflict test of provision_member (task 6348, fix round) ─────


class _Orig(Exception):
    def __init__(self, message: str, sqlstate: str) -> None:
        super().__init__(message)
        self.sqlstate = sqlstate


def _dbapi_error(message: str, sqlstate: str):
    from sqlalchemy.exc import DBAPIError

    return DBAPIError("INSERT INTO app_user ...", {}, _Orig(message, sqlstate))


def test_a_using_refusal_on_the_conflict_row_is_a_hidden_conflict():
    from gateway.routes.admin._common import _is_hidden_conflict

    err = _dbapi_error(
        "new row violates row-level security policy (USING expression) "
        "for table \"app_user\"", "42501")
    assert _is_hidden_conflict(err) is True


@pytest.mark.parametrize(("message", "sqlstate"), [
    # A WITH CHECK refusal of the NEW row: a session bound to the wrong tenant.
    ('new row violates row-level security policy for table "app_user"', "42501"),
    # A missing grant has the same code and is a defect too.
    ("permission denied for table app_user", "42501"),
    # Another error that names USING is not a row-security refusal.
    ("(USING expression) in some other text", "23505"),
])
def test_every_other_error_stays_an_error(message, sqlstate):
    from gateway.routes.admin._common import _is_hidden_conflict

    assert _is_hidden_conflict(_dbapi_error(message, sqlstate)) is False
