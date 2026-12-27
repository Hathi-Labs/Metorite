"""``members_with_feature`` against ``resolve_access_in_org`` (SHARE-3a-1, R8).

The batch must give, for each member and each feature, the answer of the single
read. The org is mixed: each system role, a role with and one without AI Studio,
two roles, an allow, a deny, a member who is invited, suspended or removed, one
with no role, and a member of another org. A rule of the org for an integration
is on in one case, because the single read applies it and the batch does not.

An override has no end date in this schema (migration 130), so no case holds an
expired one. A plan is no input of either read.

Run::

    bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_access_of_members_r8.py -v -rs
"""

from __future__ import annotations

import asyncio
import json
import uuid
from collections.abc import Awaitable, Callable, Iterator
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_auth import FEATURES
from acb_auth.access import members_with_feature, org_with_feature, resolve_access_in_org
from acb_common.db import get_session_factory, tenant_session
from sqlalchemy import text

from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

TAG = uuid.uuid4().hex[:8]
WITH, WITHOUT = f"with{TAG}", f"without{TAG}"
#: key: (org, status, roles, overrides). A capital letter tests the fold.
PEOPLE: dict[str, tuple[str, str, tuple[str, ...], dict[str, str]]] = {
    "Owner": ("a", "active", ("owner",), {}),
    "admin": ("a", "active", ("admin",), {}),
    "manager": ("a", "active", ("manager",), {}),
    "member": ("a", "active", ("member",), {}),
    "guest": ("a", "active", ("guest",), {}),
    "with": ("a", "active", (WITH,), {}),
    "without": ("a", "active", (WITHOUT,), {}),
    "two": ("a", "active", (WITHOUT, WITH), {}),
    "allow": ("a", "active", ("guest",), {"feature:studio": "allow"}),
    "deny": ("a", "active", (WITH, "admin"), {"feature:studio": "deny"}),
    "denyall": ("a", "active", ("admin",), {"feature:*": "deny", "feature:chat": "allow"}),
    # One permission with each separator of a list in it. It denies no feature.
    "separator": ("a", "active", (WITH,), {
        f"integrations:use:x{sep}feature:studio": "deny" for sep in ("\x1f", " ", ",", "=", "\n")}),
    "norole": ("a", "active", (), {}),
    "invited": ("a", "invited", (WITH,), {}),
    "suspended": ("a", "suspended", (WITH,), {}),
    "removed": ("a", "removed", (WITH,), {}),
    "otherorg": ("b", "active", ("owner",), {}),
}
MAIL = {k: f"{k}.{TAG}@aom.test" for k in PEOPLE}
NOBODY = f"nobody.{TAG}@aom.test"


def _run(w: Any, fn: Callable[[], Awaitable[Any]], url: Any = None) -> Any:
    async def go() -> Any:
        async with tenant_engine_scope((url or w.p.app_url).render_as_string(False)):
            return await fn()

    return asyncio.run(go())


@pytest.fixture(scope="module")
def world(promoted) -> Iterator[Any]:  # noqa: F811
    w = SimpleNamespace(p=promoted, a=promoted.org_a, b=promoted.org_b)
    with promoted.admin_engine.begin() as c:
        for org in (w.a, w.b):
            c.execute(text("SELECT provision_org_roles(:o)"), {"o": org})
        for slug, perms in (
            (WITH, ("feature:studio", "feature:chat")),
            (WITHOUT, ("feature:projects",)),
        ):
            rid = c.execute(
                text(
                    "INSERT INTO org_role (organization_id, slug, display_name, is_system, rank) "
                    "VALUES (CAST(:o AS uuid), :s, :s, false, 50) RETURNING id"
                ),
                {"o": w.a, "s": slug},
            ).scalar_one()
            for perm in perms:
                c.execute(
                    text(
                        "INSERT INTO org_role_permission (role_id, permission, organization_id) "
                        "VALUES (:r, :p, CAST(:o AS uuid))"
                    ),
                    {"r": rid, "p": perm, "o": w.a},
                )
        for key, (org, status, roles, overrides) in PEOPLE.items():
            oid = getattr(w, org)
            uid = c.execute(
                text(
                    "INSERT INTO app_user (email, display_name, role, status, organization_id) "
                    "VALUES (:e, :e, 'employee', :s, CAST(:o AS uuid)) RETURNING id"
                ),
                {"e": MAIL[key], "s": status, "o": oid},
            ).scalar_one()
            for role in roles:
                made = c.execute(
                    text(
                        "INSERT INTO user_role (user_id, role_id, organization_id) SELECT :u, id, "
                        "organization_id FROM org_role "
                        "WHERE organization_id = CAST(:o AS uuid) AND slug = :s"
                    ),
                    {"u": uid, "o": oid, "s": role},
                )
                assert made.rowcount == 1, role
            for perm, effect in overrides.items():
                c.execute(
                    text(
                        "INSERT INTO user_permission_override "
                        "(user_id, permission, effect, organization_id) "
                        "VALUES (:u, :p, :x, CAST(:o AS uuid))"
                    ),
                    {"u": uid, "p": perm, "x": effect, "o": oid},
                )
    yield w
    with promoted.admin_engine.begin() as c:
        c.execute(text("DELETE FROM app_user WHERE email LIKE :e"), {"e": f"%.{TAG}@aom.test"})
        c.execute(text("DELETE FROM org_role WHERE slug LIKE :s"), {"s": f"with%{TAG}"})


async def _batch(org: str | None, slug: str) -> frozenset[str]:
    """The two batch forms. The one over the whole org names no address, so the other
    members of the org are left out of the compare."""
    mine = {e.lower() for e in MAIL.values()}
    async with tenant_session(org) as db:
        named = await members_with_feature(db, [*MAIL.values(), NOBODY], slug)
        assert mine & await org_with_feature(db, slug) == named
    return named


async def _single(org: str) -> dict[str, frozenset[str]]:
    """Each feature, and who holds it, by ``resolve_access_in_org``."""
    seen = {
        e.lower(): await resolve_access_in_org(e, org, strict=True)
        for e in (*MAIL.values(), NOBODY)
    }
    return {f: frozenset(e for e, a in seen.items() if a.can_use_feature(f)) for f in FEATURES}


def _equal(w: Any, org: str) -> dict[str, frozenset[str]]:
    async def go() -> Any:
        return await _single(org), {f: await _batch(org, f) for f in FEATURES}

    one, many = _run(w, go)
    assert many == one
    return many


def _who(*keys: str) -> set[str]:
    return {MAIL[k].lower() for k in keys}


def test_r8_the_batch_equals_the_single_read_for_each_member_and_feature(world) -> None:
    got = _equal(world, world.a)
    # The comparison is not between two empty answers.
    assert _who("Owner", "with", "two", "allow", "separator") <= got["studio"]
    out = ("guest", "without", "deny", "denyall", "norole", "invited", "suspended", "removed")
    assert not got["studio"] & _who(*out, "otherorg")
    assert _who("denyall", "deny") <= got["chat"]
    assert len({v for v in got.values()}) > 2


def test_r8_the_other_org_sees_its_own_member_only(world) -> None:
    got = _equal(world, world.b)
    assert got["studio"] == _who("otherorg")


def test_r8_a_rule_of_the_org_for_an_integration_moves_no_feature(world) -> None:
    before = _equal(world, world.a)

    def store(value: Any) -> None:
        with world.p.admin_engine.begin() as c:
            c.execute(
                text(
                    "UPDATE organization SET settings = COALESCE(settings, '{}'::jsonb) || "
                    "CAST(:v AS jsonb) WHERE id = CAST(:o AS uuid)"
                ),
                {"v": json.dumps({"integration_access": value}), "o": world.a},
            )

    try:
        store({"api-books": {"subjects": [MAIL["with"]]}})

        async def rules() -> Any:
            return await resolve_access_in_org(MAIL["two"], world.a, strict=True)

        # The rule is live in the single read.
        assert "integrations:use:api-books" in _run(world, rules).denied
        assert _equal(world, world.a) == before
        store("no rule that the code can read")
        assert _equal(world, world.a) == before
    finally:
        store({})


def test_r8_the_org_of_the_session_binds_with_no_rls(world) -> None:
    """The admin bypasses row security, so the predicate alone keeps org B out.
    A session with no org finds nobody."""

    async def unbound() -> frozenset[str]:
        async with get_session_factory()() as db:
            return await org_with_feature(db, "studio") | await members_with_feature(
                db, list(MAIL.values()), "studio")

    admin = world.p.admin_engine.url
    assert _run(world, lambda: _batch(world.b, "studio"), admin) == _who("otherorg")
    assert MAIL["otherorg"] not in _run(world, lambda: _batch(world.a, "studio"), admin)
    assert _run(world, unbound, admin) == frozenset()
