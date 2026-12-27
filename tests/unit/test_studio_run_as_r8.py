"""WS-STU B6a — the reads of a run with no viewer, on a real database (R8).

Spec: ``project-docs/specs/ai_studio.md`` §14 B6 and B6a, §19.2 and §19.10
row 10, and ``package_host.md`` §5.1. Code: migration 439 (at build, found
here by content), ``package_host/store.py`` (``set_run_as``, ``read_run_as``),
``resolve.install_seen_by``, the route ``PUT
/studio/packages/{id}/install/run-as`` (``routes/studio/packages.py``) and
``invoke.run_as_read``. The hermetic twin is
``tests/unit/test_studio_run_as.py``.

The real create, publish, install, route and run handlers run on a phase-4
promoted scratch database, as the non-privileged app role, so FORCE RLS binds
each statement. Org A has Owen (the owner, a holder of ``studio:publish``) and
Mia in ``ops``, and Ned in ``eng``. Org B has Zed. Each member holds
``feature:studio`` through one override row. Owen's app is installed for
``ops`` and for the org at version 1, and then his draft gains the action
``extra``.

Run (a PRIVATE ladder database, one R8 suite at a time, because the
``promoted`` fixture drops ``<db>_h3rls``)::

    export TENANT_LADDER_DATABASE_URL=postgresql+psycopg://acb:acb@127.0.0.1:<port>/<private db>
    uv run pytest tests/unit/test_studio_run_as_r8.py -v -rs

Without the database every test here SKIPS, and the run reads green. A skip
is not a pass.

**Acceptance (B6a).**

a. Mia, in ``ops``, is the member of the ``ops`` install. A run lists and
   gets the records, and its audit row names ``system:package:<id>`` and Mia.
   The route writes one ``package.run_as`` row.
b. Ned (not in ``ops``), Zed (org B) and an unknown address each get the same
   422, and nothing is stored.
c. A caller without ``studio:publish`` gets 403, and nothing is stored.
d. An org B id in the body changes nothing in org B.
e. Mia leaves ``ops``: the run is refused, reads no record, and keeps its row.
f. Mia is suspended: the run of the org install is refused.
g. An override denies Mia ``feature:studio``: the run is refused.
h. An undeclared action and an object create are refused, and no record
   changes.
i. An action that only the draft declares is refused (the version pin).
j. A paused install and a paused package are refused.
k. An install of org B is not found from org A, and writes no row.
l. An install with no member is refused, and a clear stops the run.
m. ``no_person_present()`` holds during the read, and not after it.
n. Migration 439: three nullable columns with no default, and the CHECKs
   refuse a system actor and an address in upper case.
o. C8a: each read takes the viewer of the member (``invoke._row_viewer``).
   With no role (before C8b), Mia reads no slip of app R, and Owen, the
   owner, reads each one. With the roles of one map, Mia reads her own slip
   with ``bank_account`` hidden and cannot filter on it, and Ned (``hr``)
   reads both. Ned's grant and Owen's scope never reach Mia's run.
p. WS-STU I1a: the pinned version names a connection. The run of Mia is
   refused with ``needs_connection`` while only Owen holds a row, or while
   her own row is ``needs_reconnect``. Her own ``connected`` row runs it.
   With ``STUDIO_CONNECTION_GATE_ORGS`` off for org A, the run reads as
   before I1a.

**Acceptance (B6b).**

q. A member purge of Mia clears the install that runs as Mia. The row has
   ``run_as`` NULL, the actor in ``run_as_set_by`` and a new time. One
   ``package.run_as`` audit row names the install, Mia (``was``) and the
   actor. The install that runs as Owen, its stamp that names Mia (D63), and
   the same address in org B stay. The run then answers ``no_run_as``. A
   purge that invariant 1 refuses leaves ``run_as`` as it was. The operator
   door clears with the stamp ``system:operator``.
r. ``resolve.install_seen_by`` runs one statement, with ``:install`` bound.
   Owen sees two installs and reads only the one named. Ned sees the org
   install and gets None for the ``ops`` install. An id that is not a UUID
   gives None with no statement.

**Acceptance (STU-B6c-1, task 5023).**

s. ``may_run_as`` passes, then a purge of Mia commits before the PUT takes
   the org lock. The PUT checks Mia again under the lock and gets 422
   ``run_as_refused``. ``run_as`` keeps its old value, and no row names Mia.
t. A purge of Ned, whom no install names, takes the org lock of
   ``package_install`` before its first read of the installs.
u. The PUT holds the org lock with its change not committed. The purge of
   Mia waits for the lock (``pg_locks``), then clears the value. ``run_as``
   ends NULL, with one ``member_purged`` row.

**Acceptance (STU-B6c-2, task 5024, D248.3).** ``_set`` lets the named
member consent after a PUT that names another member, so the cases above
run as before. The cases below pass ``consent=False``.

v. Owen names Mia. Each run is ``run_as_unconsented`` until Mia consents
   through ``POST .../install/run-as/consent``. Then the run reads.
w. Owen names himself. The run reads at once, with no consent call.
x. A change of member, a second set of the same member by Owen, a clear and
   a purge each drop the consent.
y. Bound to org B, the app role cannot read or write the stamp of org A.
z. Another admin, a member not named, the named member who does not see the
   install, and the member of an install that names nobody each get the
   same 422, with no stamp and no audit row.
aa. A withdraw clears the stamp and writes its row. ``run_as`` stays.
ab. A consent that waits for the lock of a PUT that names Ned gets 422.
ac. migration 611 (at build): the CHECK refuses a stamp with no member.
ad. Review P2: Mia consents, then leaves ``ops``, loses ``feature:studio``
    or is suspended. Her withdraw still clears the stamp and writes its row.
    Her access comes back, and the run stays ``run_as_unconsented``.
ae. A withdraw by Owen, by Ned, or on an install that names nobody gets the
    same 422, and the stamp stays.
af. A withdraw that waits for the lock of a PUT that names Ned gets 422.

**J2b-1 (path A).** An org install needs an approved live version, so
``_install`` asks and approves it first, with Amy as the approver
(``_studio_approval.approve_live``).

**R7: red first, then mutate.** Each mutation ran on 2026-11-13, on this file
and its hermetic twin together (85 tests), on the private ladder database.

* M1. ``invoke.run_as_read``: skip the access check (``may_run_as``). Cases f
  and g go red, and 4 tests of the twin (6 failed of 85). Case e stays
  green, because the sight of the group install stops that run too.
* M2. ``invoke._run_as_session``: read the declaration from the draft of the
  owner (``packages_store.get_package``) in place of the pinned version.
  Case i goes red, and 9 tests of the twin (10 failed of 85).

Case o (C8a) ran its mutations on 2026-11-13, on this file and its twin
(89 tests), after the merge of C8a and the move to migration 439.

* M3. ``invoke._run_as_session``: give the read the viewer of the package
  owner, who passes every rule. Both case o tests go red: Mia reads both
  slips. 4 tests of the twin go red too, because the fake session runs no
  SQL (6 failed of 89).
* M4. ``invoke._run_as_session``: give the read the member with every role
  of the manifest. Both case o tests go red: Mia reads both slips (2 failed
  of 89). The twin stays green, because its pinned manifest has no roles.

Cases q and r (B6b) ran their mutations on 2026-12-02, on the private ladder
database.

* M5. ``members.purge_member_rows``: drop the call of
  ``purge_package_run_as``. The two clear cases of q go red, and two tests
  of ``test_admin_member_purge.py`` (4 failed of 96 selected).
* M6. ``resolve.INSTALL_SEEN_SQL``: drop the ``:install`` filter. Both
  case r tests that name an install go red, and 3 cases of B6a (5 failed of
  35).
* M7. ``resolve.install_seen_by``: drop the UUID check. Each case of the
  bad id goes red (4 failed).

Cases s, t and u (STU-B6c-1) ran their mutations on 2026-12-04, on this file,
its hermetic twin and ``test_admin_member_purge.py`` (203 tests), on the
private ladder database.

* M8. ``store.clear_run_as_of``: read the installs before the lock, and take
  no lock when none names the member. Cases t and u go red, and one test
  each of the twin and of ``test_admin_member_purge.py`` (4 failed of 203).
* M9. ``packages.set_install_run_as``: drop the check of the member under
  the lock. Case s goes red, and 4 tests of the twin (5 failed of 203).

Cases v to ac (STU-B6c-2) ran their mutations on 2026-12-04, on this file,
its hermetic twin and ``test_admin_member_purge.py`` (246 tests), on a
scratch slot of ``r8run``.

* C1. ``store._SET_RUN_AS_SQL``: drop the write of ``run_as_consented_at``,
  so a change or a clear keeps the stamp. Cases w and x go red, 4 old cases
  go red on the CHECK of 611, and 5 tests of the twin and the purge file
  (11 failed of 246).
* C2. ``store._SET_RUN_AS_CONSENT_SQL``: drop ``AND run_as = :member``, the
  compare of the consent route. Case z (Owen, Ned, nobody named) and case
  ab go red, and 2 tests of the twin (6 failed of 246). The member who does
  not see the install stays refused by ``install_seen_by``.
* C3. ``invoke.run_as_read`` and ``_run_as_session``: drop the refusal
  ``run_as_unconsented``. Cases v, x and aa go red, and 2 tests of the twin
  (5 failed of 246).
* C4 (review P2, 2026-12-04). ``packages._run_as_consent``: put
  ``may_run_as``, ``_member_in_org`` and ``install_seen_by`` back on the
  withdraw. The 3 tests of case ad go red, and 4 tests of the twin (7
  failed of 253).
"""

from __future__ import annotations

import asyncio
import json
import uuid
from collections.abc import Awaitable, Callable
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_auth import UserContext, UserRole, build_access
from acb_common import get_settings
from acb_common.db import bind_tenant, release_tenant, tenant_session
from acb_common.no_person import no_person_present
from acb_common.studio_access import Viewer
from fastapi import HTTPException, Response
from gateway.routes.studio import invoke, packages
from gateway.studio import objects_store
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from tests.unit._install_consent import with_consent
from tests.unit._studio_approval import approve_live
from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

_ROOT = Path(__file__).resolve().parents[2]
TAG = uuid.uuid4().hex[:8]
OWEN = f"owen.{TAG}@b6a.test"
#: Mixed case in ``app_user``, so each read folds it.
MIA = f"Mia.{TAG}@b6a.test"
MIA_LOW = MIA.lower()
NED = f"ned.{TAG}@b6a.test"
ZED = f"zed.{TAG}@b6a.test"
NOBODY = f"nobody.{TAG}@b6a.test"
#: J2b-1 (path A): the approver of each org install. Not the owner.
AMY = f"amy.{TAG}@b6a.test"
OPS = f"group:ops{TAG}"
ENG = f"group:eng{TAG}"
EXT = f"group:ext{TAG}"
_EMAIL_LIKE = f"%.{TAG}@b6a.test"
_GROUP_LIKE = f"%{TAG}"
_SLUG_LIKE = f"b6a{TAG}-%"
_COUNTER = iter(range(10_000))
STUDIO = ("feature:studio",)
PUBLISHER = ("feature:studio", "studio:publish")
_DATA = ({"site": "Plant 4, Hosur"}, {"site": "Plant 7, Pune"})


def _manifest(mid: str, extra: list[dict[str, str]] | None = None) -> dict[str, Any]:
    return {
        "studio": 1, "id": mid, "name": "Site visits", "purpose": "Track the visits to a site.",
        "objects": [{"name": "visit", "fields": [{"key": "site", "type": "text"}]}],
        "actions": [
            {"id": "peek", "uses": "object:visit.get"},
            {"id": "find", "uses": "object:visit.list"},
            {"id": "add", "uses": "object:visit.create"},
            {"id": "remove", "uses": "object:visit.delete"},
            *(extra or []),
        ],
    }


def _user(org: str, email: str, grants: tuple[str, ...] = STUDIO) -> UserContext:
    return UserContext(email=email, role=UserRole.EMPLOYEE,
                       access=build_access(list(grants)), organization_id=org)


class _Request:
    """The parts of a request that the handlers read: the body stream, the
    method, the path, the headers and the query."""

    def __init__(self, payload: Any = None) -> None:
        self._raw = b"" if payload is None else json.dumps(payload).encode("utf-8")
        self.method, self.headers = "PUT", {}
        self.url = SimpleNamespace(path="/studio/packages/x/install/run-as")
        self.query_params: dict[str, str] = {}

    async def stream(self) -> Any:
        yield self._raw


async def _call(route: str, org: str, email: str, pid: str | None = None,
                payload: Any = None, grants: tuple[str, ...] = STUDIO) -> tuple[int, Any]:
    """Call the real package handler *route* with *org* bound."""
    handler = getattr(packages, route)
    if route == "install_package":
        # J6b-1: the hash of the live consent, as a client that read it sends.
        payload = await with_consent(org, email, pid, payload)
    kwargs: dict[str, Any] = {"user": _user(org, email, grants)}
    if pid is not None:
        kwargs["package_id"] = pid
    if route in ("create_package", "save_draft", "publish", "install_package",
                 "set_install_run_as", "consent_run_as", "withdraw_run_as_consent"):
        kwargs["request"] = _Request(payload)
    response = Response()
    response.status_code = None  # type: ignore[assignment]
    if route == "install_package":
        kwargs["response"] = response
    token = bind_tenant(org)
    try:
        got = await handler(**kwargs)
        default = 201 if route == "install_package" else 200
        return response.status_code or default, got
    except HTTPException as exc:
        return exc.status_code, exc.detail
    finally:
        release_tenant(token)


async def _set(w: Any, scope: str, run_as: Any, *, email: str = OWEN,
               grants: tuple[str, ...] = PUBLISHER, extra: dict[str, Any] | None = None,
               pid: str | None = None, consent: bool = True) -> tuple[int, Any]:
    """The route of B6a, as *email* in org A.

    B6c-2 (D248.3): when the PUT names another member and *consent* holds,
    that member then consents through the route of B6c-2, so each case of
    B6a and B6b runs as before. The cases of B6c-2 pass ``consent=False``."""
    body = {"scope": scope, "run_as": run_as, **(extra or {})}
    got = await _call("set_install_run_as", w.a, email, pid or w.pid, payload=body,
                      grants=grants)
    if (consent and got[0] == 200 and isinstance(run_as, str)
            and run_as.lower() != email.lower()):
        agreed = await _consent(w, scope, run_as, pid=pid)
        assert agreed[0] == 200, agreed
    return got


async def _consent(w: Any, scope: str, email: str, *, pid: str | None = None,
                   withdraw: bool = False, org: str | None = None,
                   grants: tuple[str, ...] = STUDIO) -> tuple[int, Any]:
    """The consent route of B6c-2 (or its withdraw), as *email*."""
    route = "withdraw_run_as_consent" if withdraw else "consent_run_as"
    return await _call(route, org or w.a, email, pid or w.pid, payload={"scope": scope},
                       grants=grants)


async def _read(org: str, install: str, action: str, body: Any = None,
                run_id: str = "run-1") -> dict[str, Any]:
    """The run of B6a. No tenant is bound: the run binds its own org."""
    return await invoke.run_as_read(organization_id=org, install_id=install, action=action,
                                    body=body, run_id=run_id)


def _run(world: Any, fn: Callable[[], Awaitable[Any]]) -> Any:
    """Run ``fn()`` in a new event loop, on the app role's engine."""
    async def go() -> Any:
        async with tenant_engine_scope(world.p.app_url.render_as_string(hide_password=False)):
            return await fn()
    return asyncio.run(go())


async def _live(org: str, email: str, mid: str,
                manifest: dict[str, Any] | None = None) -> str:
    """A new package of *email*, published once."""
    status, got = await _call("create_package", org, email,
                              payload=manifest or _manifest(mid))
    assert status == 200, got
    pid = str(got["package"]["id"])
    status, got = await _call("publish", org, email, pid, payload={})
    assert status == 200, got
    return pid


async def _record(org: str, pid: str, data: dict[str, Any], name: str = "visit") -> str:
    """One record of the object *name*, written by Owen. C8a: the owner passes
    each row rule, so his viewer writes each record."""
    async with tenant_session(org) as db:
        obj = await objects_store.get_object_by_name(db, name, package_id=pid)
        assert obj is not None
        rec = await objects_store.create_record(db, OWEN, obj.id, data, package_id=pid,
                                                viewer=Viewer(OWEN))
        assert rec is not None
    return rec.id


async def _install(org: str, email: str, pid: str, scope: str) -> str:
    if scope == "org":
        # J2b-1 (path A): an org install needs an approved live version.
        await approve_live(org, email, pid, AMY)
    status, got = await _call("install_package", org, email, pid, payload={"scope": scope},
                              grants=PUBLISHER)
    assert status == 201, got
    return str(got["install"]["id"])


@pytest.fixture
def world(promoted, monkeypatch):  # noqa: F811
    """Org A and org B, with Studio and the package host on for both. Owen
    publishes app P with two records, installs it for ``ops`` and for the
    org at version 1, then saves a draft that declares ``extra``. Zed
    publishes app Q in org B and installs it for his org."""
    p = promoted
    monkeypatch.setattr(get_settings(), "studio_orgs", "*")
    monkeypatch.setattr(get_settings(), "package_host_orgs", f"{p.org_a},{p.org_b}")
    with p.admin_engine.begin() as c:
        users: dict[str, str] = {}
        for email, org in ((OWEN, p.org_a), (MIA, p.org_a), (NED, p.org_a), (ZED, p.org_b)):
            users[email] = str(c.execute(text(
                "INSERT INTO app_user (email, display_name, role, status, organization_id) "
                "VALUES (:e, :e, 'employee', 'active', :org) RETURNING id"),
                {"e": email, "org": org}).scalar_one())
            c.execute(text(
                "INSERT INTO user_permission_override (user_id, permission, effect, reason, "
                "set_by, organization_id) VALUES (:u, 'feature:studio', 'allow', 'B6a R8', "
                "'seed', :org)"), {"u": users[email], "org": org})
        for group, org, members in ((OPS, p.org_a, (OWEN, MIA)), (ENG, p.org_a, (NED,)),
                                    (EXT, p.org_b, (ZED,))):
            gid = str(c.execute(text(
                "INSERT INTO org_group (organization_id, slug, display_name) "
                "VALUES (:org, :s, :s) RETURNING id"),
                {"org": org, "s": group.removeprefix("group:")}).scalar_one())
            for email in members:
                c.execute(text(
                    "INSERT INTO org_group_member (group_id, user_id, organization_id) "
                    "VALUES (:g, :u, :org)"), {"g": gid, "u": users[email], "org": org})
    w = SimpleNamespace(p=p, a=p.org_a, b=p.org_b, users=users)

    async def setup() -> None:
        mid = f"b6a{TAG}-app{next(_COUNTER)}"
        w.pid = await _live(w.a, OWEN, mid)
        w.recs = [await _record(w.a, w.pid, d) for d in _DATA]
        w.ops = await _install(w.a, OWEN, w.pid, OPS)
        w.org_install = await _install(w.a, OWEN, w.pid, "org")
        draft = _manifest(mid, [{"id": "extra", "uses": "object:visit.list"}])
        status, got = await _call("save_draft", w.a, OWEN, w.pid, payload=draft)
        assert status == 200, got
        w.qid = await _live(w.b, ZED, f"b6a{TAG}-app{next(_COUNTER)}")
        w.q_install = await _install(w.b, ZED, w.qid, "org")

    _run(w, setup)
    yield w
    invoke._READS_IN_FLIGHT.clear()
    with p.admin_engine.begin() as c:
        ids = [str(r[0]) for r in c.execute(text(
            "SELECT id FROM apps WHERE slug LIKE :t"), {"t": _SLUG_LIKE}).all()]
        for table, col in (("app_audit", "app_id"), ("studio_objects", "package_id"),
                           ("app_versions", "app_id")):
            c.execute(text(f"DELETE FROM {table} WHERE {col} = ANY(CAST(:ids AS uuid[]))"),
                      {"ids": ids})
        c.execute(text("DELETE FROM apps WHERE slug LIKE :t"), {"t": _SLUG_LIKE})
        c.execute(text("DELETE FROM org_group WHERE slug LIKE :s"), {"s": _GROUP_LIKE})
        c.execute(text(
            "DELETE FROM user_permission_override WHERE user_id IN "
            "(SELECT id FROM app_user WHERE email LIKE :e)"), {"e": _EMAIL_LIKE})
        c.execute(text("DELETE FROM app_user WHERE email LIKE :e"), {"e": _EMAIL_LIKE})


def _admin(world: Any, sql: str, **params: Any) -> None:
    with world.p.admin_engine.begin() as c:
        c.execute(text(sql), params)


def _run_as_of(world: Any, install: str) -> tuple[Any, Any, Any]:
    """``run_as``, ``run_as_set_by`` and ``run_as_set_at`` of *install*, read
    as the superuser."""
    with world.p.admin_engine.connect() as c:
        row = c.execute(text(
            "SELECT run_as, run_as_set_by, run_as_set_at FROM package_install "
            "WHERE id = CAST(:i AS uuid)"), {"i": install}).one()
    return row[0], row[1], row[2]


def _stamp(world: Any, install: str) -> Any:
    """``run_as_consented_at`` of *install* (B6c-2), read as the superuser."""
    with world.p.admin_engine.connect() as c:
        return c.execute(text(
            "SELECT run_as_consented_at FROM package_install WHERE id = CAST(:i AS uuid)"),
            {"i": install}).scalar_one()


def _audits(world: Any, pid: str, email: str) -> list[dict[str, Any]]:
    """The rows of *email* for *pid*, oldest first, read as the superuser."""
    with world.p.admin_engine.connect() as c:
        rows = c.execute(text(
            "SELECT organization_id::text, detail FROM app_audit "
            "WHERE app_id = CAST(:p AS uuid) AND user_email = :e ORDER BY id"),
            {"p": pid, "e": email}).all()
    return [{"org": r[0], **(r[1] if isinstance(r[1], dict) else json.loads(r[1]))}
            for r in rows]


def _runs(world: Any) -> list[dict[str, Any]]:
    """The rows of the runs of app P: the actor is the package."""
    return _audits(world, world.pid, invoke.run_as_actor(world.pid))


def _records(world: Any, pid: str) -> int:
    with world.p.admin_engine.connect() as c:
        return int(c.execute(text(
            "SELECT count(*) FROM studio_records r JOIN studio_objects o ON o.id = r.object_id "
            "WHERE o.package_id = CAST(:p AS uuid)"), {"p": pid}).scalar_one())


# ── a. The member of the group reads, and the rows name both ───────────────


def test_r8_a_member_of_the_group_reads_and_the_row_names_both(world) -> None:
    async def go() -> tuple[Any, ...]:
        named = await _set(world, OPS, MIA)
        found = await _read(world.a, world.ops, "find", {}, run_id="run-a")
        one = await _read(world.a, world.ops, "peek", {"id": world.recs[0]}, run_id="run-b")
        return named, found, one

    named, found, one = _run(world, go)
    assert named[0] == 200, named
    assert named[1]["run_as"] == MIA_LOW
    assert named[1]["install"]["id"] == world.ops
    run_as, set_by, set_at = _run_as_of(world, world.ops)
    assert (run_as, set_by) == (MIA_LOW, OWEN) and set_at is not None
    assert found["ok"] is True and found["outcome"] == "ran", found
    assert sorted(r["data"]["site"] for r in found["result"]["records"]) == sorted(
        d["site"] for d in _DATA)
    # A viewer reads no writer of a record (J2a), and neither does the run.
    assert {r["created_by"] for r in found["result"]["records"]} == {""}
    assert one["ok"] is True and one["result"]["record"]["id"] == world.recs[0], one
    rows = _runs(world)
    assert [r["outcome"] for r in rows] == ["ran", "ran"]
    for row, run_id in zip(rows, ("run-a", "run-b"), strict=True):
        assert row["org"] == world.a
        assert (row["via"], row["run_as"], row["install_id"], row["run_id"]) == (
            invoke.RUN_AS_VIA, MIA_LOW, world.ops, run_id)
        assert row["version"] == 1
        assert "records" not in json.dumps(row) and "Hosur" not in json.dumps(row)
    changes = [r for r in _audits(world, world.pid, OWEN) if r.get("op") == "package.run_as"]
    assert len(changes) == 1
    assert (changes[0]["run_as"], changes[0]["was"], changes[0]["install_id"]) == (
        MIA_LOW, None, world.ops)


# ── b, c. Who cannot be the member, and who cannot name one ────────────────


@pytest.mark.parametrize("who", [NED, ZED, NOBODY], ids=["ned", "zed", "nobody"])
def test_r8_a_member_who_cannot_run_the_install_gets_one_422(world, who: str) -> None:
    status, got = _run(world, lambda: _set(world, OPS, who))
    assert (status, got) == (422, {"code": packages.RUN_AS_REFUSED,
                                   "message": packages.NO_RUN_AS_MEMBER})
    assert _run_as_of(world, world.ops) == (None, None, None)
    assert not [r for r in _audits(world, world.pid, OWEN) if r.get("op") == "package.run_as"]


def test_r8_a_caller_without_the_share_right_gets_403(world) -> None:
    status, got = _run(world, lambda: _set(world, OPS, MIA, grants=STUDIO))
    assert status == 403, got
    assert got["message"] == packages.NO_RUN_AS_RIGHT
    assert _run_as_of(world, world.ops) == (None, None, None)


def test_r8_a_member_of_another_owner_gets_404(world) -> None:
    """Mia does not own app P, so the route names nothing, also with the right."""
    status, got = _run(world, lambda: _set(world, OPS, MIA, email=MIA))
    assert (status, got) == (404, packages.NOT_FOUND)
    assert _run_as_of(world, world.ops) == (None, None, None)


# ── d. An org B id in the body changes nothing ─────────────────────────────


def test_r8_an_org_b_id_in_the_body_changes_nothing(world) -> None:
    extra = {"organization_id": world.b, "install_id": world.q_install, "set_by": ZED}
    status, got = _run(world, lambda: _set(world, OPS, MIA, extra=extra))
    assert status == 200, got
    assert _run_as_of(world, world.ops)[:2] == (MIA_LOW, OWEN)
    assert _run_as_of(world, world.q_install) == (None, None, None)
    # Org A has no install of app Q, so a scope call on it from org A is 404.
    status, got = _run(world, lambda: _set(world, "org", MIA, pid=world.qid))
    assert (status, got) == (404, packages.NOT_FOUND)


# ── e, f, g. The run stops at its next call ────────────────────────────────


def _then_refused(world: Any, install: str, change: Callable[[], None]) -> tuple[Any, Any]:
    """One read that runs, then *change*, then one more read."""
    before = _run(world, lambda: _read(world.a, install, "find", {}))
    change()
    after = _run(world, lambda: _read(world.a, install, "find", {}))
    return before, after


def _assert_stopped(world: Any, before: dict[str, Any], after: dict[str, Any]) -> None:
    assert before["ok"] is True, before
    assert after == {"ok": False, "outcome": "refused", "code": invoke.RUN_AS_LOST,
                     "result": None}, after
    rows = _runs(world)
    assert [r["outcome"] for r in rows] == ["ran", "refused"]
    assert (rows[-1]["reason"], rows[-1]["run_as"]) == (invoke.RUN_AS_LOST, MIA_LOW)


def test_r8_the_run_stops_when_the_member_leaves_the_group(world) -> None:
    status, got = _run(world, lambda: _set(world, OPS, MIA))
    assert status == 200, got
    before, after = _then_refused(world, world.ops, lambda: _admin(
        world, "DELETE FROM org_group_member WHERE user_id = CAST(:u AS uuid)",
        u=world.users[MIA]))
    _assert_stopped(world, before, after)


def test_r8_the_run_stops_when_the_member_is_suspended(world) -> None:
    """The org install shows to each caller, so only the access check stops
    this run (M1)."""
    status, got = _run(world, lambda: _set(world, "org", MIA))
    assert status == 200, got
    before, after = _then_refused(world, world.org_install, lambda: _admin(
        world, "UPDATE app_user SET status = 'suspended' WHERE id = CAST(:u AS uuid)",
        u=world.users[MIA]))
    _assert_stopped(world, before, after)


def test_r8_the_run_stops_when_an_override_denies_the_feature(world) -> None:
    """Mia stays an active member of ``ops``, so only the access check stops
    this run (M1)."""
    status, got = _run(world, lambda: _set(world, OPS, MIA))
    assert status == 200, got
    before, after = _then_refused(world, world.ops, lambda: _admin(
        world, "UPDATE user_permission_override SET effect = 'deny' "
        "WHERE permission = 'feature:studio' AND user_id = CAST(:u AS uuid)",
        u=world.users[MIA]))
    _assert_stopped(world, before, after)


# ── h. The run reads only ──────────────────────────────────────────────────


def test_r8_an_undeclared_action_and_an_object_write_are_refused(world) -> None:
    status, got = _run(world, lambda: _set(world, OPS, MIA))
    assert status == 200, got
    count = _records(world, world.pid)

    async def go() -> list[dict[str, Any]]:
        return [await _read(world.a, world.ops, "nope", {}),
                await _read(world.a, world.ops, "add", {"data": {"site": "Plant 9"}}),
                await _read(world.a, world.ops, "remove", {"id": world.recs[0]})]

    nope, add, remove = _run(world, go)
    assert (nope["code"], add["code"], remove["code"]) == (
        invoke.NOT_DECLARED, invoke.RUN_AS_READS_ONLY, invoke.RUN_AS_READS_ONLY)
    assert not any(r["ok"] for r in (nope, add, remove))
    assert _records(world, world.pid) == count
    rows = _runs(world)
    assert [(r["outcome"], r["reason"]) for r in rows] == [
        ("refused", invoke.NOT_DECLARED), ("refused", invoke.RUN_AS_READS_ONLY),
        ("refused", invoke.RUN_AS_READS_ONLY)]
    assert (rows[1]["class"], rows[2]["class"]) == ("B", "C")


# ── i. The version pin ─────────────────────────────────────────────────────


def test_r8_an_action_of_the_draft_only_is_refused(world) -> None:
    """Owen owns the app and names himself for the org install. His draft
    declares ``extra``, and the install pins version 1, which does not (M2)."""
    status, got = _run(world, lambda: _set(world, "org", OWEN))
    assert status == 200, got

    async def go() -> list[dict[str, Any]]:
        return [await _read(world.a, world.org_install, "extra", {}),
                await _read(world.a, world.org_install, "find", {})]

    extra, find = _run(world, go)
    assert (extra["ok"], extra["code"]) == (False, invoke.NOT_DECLARED), extra
    assert find["ok"] is True, find


# ── j. A paused install or package ─────────────────────────────────────────


def test_r8_a_paused_install_and_a_paused_package_are_refused(world) -> None:
    status, got = _run(world, lambda: _set(world, OPS, MIA))
    assert status == 200, got
    _admin(world, "UPDATE package_install SET state = 'paused' WHERE id = CAST(:i AS uuid)",
           i=world.ops)
    paused_install = _run(world, lambda: _read(world.a, world.ops, "find", {}))
    _admin(world, "UPDATE package_install SET state = 'active' WHERE id = CAST(:i AS uuid)",
           i=world.ops)
    _admin(world, "UPDATE apps SET paused_at = now(), paused_by = 'admin' "
           "WHERE id = CAST(:p AS uuid)", p=world.pid)
    paused_app = _run(world, lambda: _read(world.a, world.ops, "find", {}))
    for got in (paused_install, paused_app):
        assert (got["ok"], got["code"]) == (False, invoke.RUN_AS_LOST), got


# ── k. An install of another org ───────────────────────────────────────────


def test_r8_an_install_of_another_org_is_not_found(world) -> None:
    _admin(world, "UPDATE package_install SET run_as = :m, run_as_set_by = :m, "
           "run_as_set_at = now() WHERE id = CAST(:i AS uuid)", m=ZED, i=world.q_install)

    async def go() -> list[dict[str, Any]]:
        return [await _read(world.a, world.q_install, "find", {}),
                await _read(world.b, world.ops, "find", {})]

    for got in _run(world, go):
        assert got == {"ok": False, "outcome": "not_found", "code": invoke.RUN_AS_NOT_FOUND,
                       "result": None}, got
    assert _audits(world, world.qid, invoke.run_as_actor(world.qid)) == []
    assert _runs(world) == []


# ── l. No member, and a clear ──────────────────────────────────────────────


def test_r8_an_install_with_no_member_is_refused_and_a_clear_stops_the_run(world) -> None:
    async def go() -> list[Any]:
        none = await _read(world.a, world.ops, "find", {})
        named = await _set(world, OPS, MIA)
        ran = await _read(world.a, world.ops, "find", {})
        cleared = await _set(world, OPS, None)
        stopped = await _read(world.a, world.ops, "find", {})
        return [none, named, ran, cleared, stopped]

    none, named, ran, cleared, stopped = _run(world, go)
    assert (none["ok"], none["code"]) == (False, invoke.RUN_AS_NONE), none
    assert named[0] == 200 and ran["ok"] is True
    assert cleared == (200, {"install": cleared[1]["install"], "run_as": None}), cleared
    assert (stopped["ok"], stopped["code"]) == (False, invoke.RUN_AS_NONE), stopped
    run_as, set_by, set_at = _run_as_of(world, world.ops)
    assert (run_as, set_by) == (None, OWEN) and set_at is not None
    rows = _runs(world)
    assert [(r["outcome"], r.get("reason"), r["run_as"]) for r in rows] == [
        ("refused", invoke.RUN_AS_NONE, None), ("ran", None, MIA_LOW),
        ("refused", invoke.RUN_AS_NONE, None)]
    changes = [r for r in _audits(world, world.pid, OWEN) if r.get("op") == "package.run_as"]
    assert [(c["run_as"], c["was"]) for c in changes] == [(MIA_LOW, None), (None, MIA_LOW)]


# ── m. No person is present ────────────────────────────────────────────────


def test_r8_the_run_has_no_person_present(world, monkeypatch) -> None:
    seen: list[bool] = []
    real = invoke._run_object_list

    async def spy(*args: Any, **kwargs: Any) -> None:
        seen.append(no_person_present())
        await real(*args, **kwargs)

    monkeypatch.setattr(invoke, "_run_object_list", spy)
    status, got = _run(world, lambda: _set(world, OPS, MIA))
    assert status == 200, got

    async def go() -> tuple[dict[str, Any], bool]:
        got = await _read(world.a, world.ops, "find", {})
        return got, no_person_present()

    found, after = _run(world, go)
    assert found["ok"] is True, found
    assert seen == [True]
    assert after is False


# ── o. The row rules of C8a bind the run as they bind its member ───────────


def _slips(mid: str) -> dict[str, Any]:
    """App R: a ``slip`` names its ``employee``. ``hr`` reads all, and
    ``employee`` reads the slips where ``employee = $me``, with
    ``bank_account`` hidden."""
    return {
        "studio": 1, "id": mid, "name": "Pay slips", "purpose": "Hold the pay slip of each person.",
        "roles": ["hr", "employee"],
        "objects": [{"name": "slip", "fields": [
            {"key": "site", "type": "text"},
            {"key": "employee", "type": "person", "hot": True},
            {"key": "bank_account", "type": "text"}],
            "access": [
                {"role": "hr", "read": "all"},
                {"role": "employee", "read": {"where": "employee = $me"},
                 "hide": ["bank_account"]}]}],
        "actions": [{"id": "peek", "uses": "object:slip.get"},
                    {"id": "find", "uses": "object:slip.list"}],
    }


@pytest.fixture
def ruled(world):
    """Owen publishes app R (:func:`_slips`) with one slip of Mia and one of
    Ned, and installs it for ``ops`` and for the org. Mia runs the ``ops``
    install. Ned runs the org install."""
    async def setup() -> SimpleNamespace:
        r = SimpleNamespace()
        mid = f"b6a{TAG}-app{next(_COUNTER)}"
        r.pid = await _live(world.a, OWEN, mid, _slips(mid))
        r.mia = await _record(world.a, r.pid, {"site": "Plant 4, Hosur", "employee": MIA_LOW,
                                               "bank_account": "IN-1111"}, "slip")
        r.ned = await _record(world.a, r.pid, {"site": "Plant 7, Pune", "employee": NED,
                                               "bank_account": "IN-2222"}, "slip")
        r.ops = await _install(world.a, OWEN, r.pid, OPS)
        r.org = await _install(world.a, OWEN, r.pid, "org")
        for scope, member in ((OPS, MIA), ("org", NED)):
            status, got = await _set(world, scope, member, pid=r.pid)
            assert status == 200, got
        return r

    return _run(world, setup)


def _sites(got: dict[str, Any]) -> list[str]:
    assert got["ok"] is True and got["outcome"] == "ran", got
    return sorted(r["data"]["site"] for r in got["result"]["records"])


def _keys(got: dict[str, Any]) -> set[str]:
    return {k for r in got["result"]["records"] for k in r["data"]}


def test_r8_the_run_reads_with_the_scope_of_its_member_and_never_the_owner(world,
                                                                          ruled) -> None:
    """C8b gives a member the roles of the install, so until then Mia holds
    no role, and the grants of app R give her nothing. The run reads as Mia:
    no slip, also her own. Owen owns app R and passes every rule, and his
    scope does not leak into her run (M3, M4)."""
    async def go() -> list[dict[str, Any]]:
        return [await _read(world.a, ruled.ops, "find", {}),
                await _read(world.a, ruled.ops, "peek", {"id": ruled.mia}),
                await _set(world, "org", OWEN, pid=ruled.pid),
                await _read(world.a, ruled.org, "find", {}),
                await _read(world.a, ruled.ops, "find", {})]

    mia, mia_own, named, owen, mia_again = _run(world, go)
    assert _sites(mia) == [] and mia["result"]["total"] == 0, mia
    assert (mia_own["ok"], mia_own["outcome"], mia_own["result"]) == (False, "not_found", None)
    assert named[0] == 200, named
    assert _sites(owen) == ["Plant 4, Hosur", "Plant 7, Pune"]
    assert "bank_account" in _keys(owen)
    assert _sites(mia_again) == []
    rows = _audits(world, ruled.pid, invoke.run_as_actor(ruled.pid))
    assert [(r["run_as"], r["outcome"]) for r in rows] == [
        (MIA_LOW, "ran"), (MIA_LOW, "not_found"), (OWEN, "ran"), (MIA_LOW, "ran")]
    assert "IN-1111" not in json.dumps(rows) and "IN-2222" not in json.dumps(rows)


def test_r8_the_run_applies_the_row_rules_and_the_hides_of_its_member(world, ruled,
                                                                      monkeypatch) -> None:
    """The roles of C8b, given here by one map over ``_row_viewer``: Mia holds
    ``employee`` and Ned holds ``hr``. Mia's run reads her slip only, with
    ``bank_account`` hidden, and cannot filter on it. Ned's run reads both
    slips. His grant never reaches Mia's run, and the run never asks for the
    viewer of Owen, who named both members (M3, M4). When Mia loses the
    role, her next run reads nothing."""
    roles: dict[str, frozenset[str]] = {MIA_LOW: frozenset({"employee"}),
                                        NED: frozenset({"hr"})}
    asked: list[str] = []
    real = invoke._row_viewer

    def row_viewer(member: str, *_: Any) -> Viewer:
        asked.append(member)
        return Viewer(real(member).email, roles.get(member, frozenset()))

    monkeypatch.setattr(invoke, "_row_viewer", row_viewer)
    hidden = {"filter": [{"field": "bank_account", "op": "eq", "value": "IN-2222"}]}

    async def go() -> list[dict[str, Any]]:
        return [await _read(world.a, ruled.ops, "find", {}),
                await _read(world.a, ruled.ops, "peek", {"id": ruled.mia}),
                await _read(world.a, ruled.ops, "peek", {"id": ruled.ned}),
                await _read(world.a, ruled.ops, "find", hidden),
                await _read(world.a, ruled.org, "find", {}),
                await _read(world.a, ruled.org, "find", hidden),
                await _read(world.a, ruled.ops, "find", {})]

    mia, own, other, probe, ned, ned_probe, mia_again = _run(world, go)
    assert _sites(mia) == ["Plant 4, Hosur"]
    assert _keys(mia) == {"site", "employee"}
    assert own["ok"] is True and own["result"]["record"]["id"] == ruled.mia
    assert "bank_account" not in own["result"]["record"]["data"]
    assert (other["ok"], other["outcome"], other["result"]) == (False, "not_found", None)
    assert (probe["ok"], probe["outcome"]) == (False, "refused"), probe
    assert _sites(ned) == ["Plant 4, Hosur", "Plant 7, Pune"]
    assert _keys(ned) == {"site", "employee", "bank_account"}
    assert _sites(ned_probe) == ["Plant 7, Pune"]
    assert _sites(mia_again) == ["Plant 4, Hosur"]
    assert asked == [MIA_LOW, MIA_LOW, MIA_LOW, MIA_LOW, NED, NED, MIA_LOW]
    assert OWEN not in asked

    roles[MIA_LOW] = frozenset()
    lost = _run(world, lambda: _read(world.a, ruled.ops, "find", {}))
    assert _sites(lost) == []
    rows = _audits(world, ruled.pid, invoke.run_as_actor(ruled.pid))
    assert "IN-1111" not in json.dumps(rows) and "IN-2222" not in json.dumps(rows)



# ── p. A connection that the member of the run lacks (WS-STU I1a) ──────────
#
# R7. Mutation R1, run on 2026-11-14: ``invoke._run_as_session``: drop the
# call of ``_needs_connection``. This case goes red, and so does section 3b
# of the hermetic twin. R2 (the review fix): ``invoke._needs_connection``:
# drop the check of ``connection_gate_on``. Run ``run-p0`` goes red.

#: A provider of the registry that no other suite names.
TALLY = f"mcp:tally-{TAG}"


def _connect(world: Any, member: str, status: str = "connected") -> str:
    with world.p.admin_engine.begin() as c:
        return str(c.execute(text(
            "INSERT INTO integration_connections (organization_id, provider, owning_app, "
            "scope_kind, member_email, status) VALUES (CAST(:o AS uuid), :p, 'integrations', "
            "'member', :m, :s) RETURNING id"),
            {"o": world.a, "p": TALLY, "m": member.lower(), "s": status}).scalar_one())


@pytest.fixture
def tally(world):
    yield world
    _admin(world, "DELETE FROM integration_connections WHERE provider = :p", p=TALLY)


def test_r8_a_connection_that_the_member_lacks_refuses_the_run(tally, monkeypatch) -> None:
    world = tally
    _admin(world, "UPDATE app_versions SET manifest = manifest || CAST(:m AS jsonb) "
                  "WHERE app_id = CAST(:p AS uuid) AND version = 1",
           m=json.dumps({"connections": [{"name": TALLY, "as": "member"}]}), p=world.pid)

    def find(run_id: str) -> dict[str, Any]:
        return _run(world, lambda: _read(world.a, world.ops, "find", {}, run_id=run_id))

    named = _run(world, lambda: _set(world, OPS, MIA))
    assert named[0] == 200, named
    # The gate off for org A: the run is as before I1a (mutation R2 drops it).
    monkeypatch.setattr(get_settings(), "studio_connection_gate_orgs", world.b)
    assert find("run-p0")["outcome"] == "ran"
    monkeypatch.setattr(get_settings(), "studio_connection_gate_orgs", world.a)
    assert find("run-p1")["code"] == invoke.NEEDS_CONNECTION
    _connect(world, OWEN)                         # the owner holds it, Mia does not
    assert find("run-p2")["code"] == invoke.NEEDS_CONNECTION
    rid = _connect(world, MIA, status="needs_reconnect")
    assert find("run-p3")["code"] == invoke.NEEDS_CONNECTION
    _admin(world, "UPDATE integration_connections SET status = 'connected' "
                  "WHERE id = CAST(:i AS uuid)", i=rid)
    ran = find("run-p4")
    assert (ran["ok"], ran["outcome"]) == (True, "ran"), ran
    rows = [r for r in _runs(world) if r["run_id"].startswith("run-p")]
    assert [r.get("reason") for r in rows] == [None] + [invoke.NEEDS_CONNECTION] * 3 + [None]
    assert {r["run_as"] for r in rows} == {MIA_LOW}


# ── n. Migration 439 ───────────────────────────────────────────────────────


def _migration() -> Path:
    found = [p for p in (_ROOT / "infra" / "postgres").glob("[0-9]*_*.sql")
             if "package_install_run_as_member" in p.read_text(encoding="utf-8")]
    assert len(found) == 1, found
    return found[0]


def test_r8_the_migration_adds_three_nullable_columns_with_no_default(world) -> None:
    text_ = _migration().read_text(encoding="utf-8")
    assert "SET lock_timeout" in text_ and "NOT VALID" in text_ and "VALIDATE CONSTRAINT" in text_
    with world.p.admin_engine.connect() as c:
        cols = {r[0]: (r[1], r[2]) for r in c.execute(text(
            "SELECT column_name, is_nullable, column_default FROM information_schema.columns "
            "WHERE table_name = 'package_install' AND column_name LIKE 'run_as%'")).all()}
        valid = {r[0]: r[1] for r in c.execute(text(
            "SELECT conname, convalidated FROM pg_constraint "
            "WHERE conname LIKE 'package_install_run_as_%'")).all()}
    assert cols == {"run_as": ("YES", None), "run_as_set_by": ("YES", None),
                    "run_as_set_at": ("YES", None),
                    # B6c-2: the consent, with no default and no backfill.
                    "run_as_consented_at": ("YES", None),
                    # B6c-3b: the refusal, with no default and no backfill.
                    "run_as_declined_at": ("YES", None)}
    assert valid == {"package_install_run_as_member": True,
                     "package_install_run_as_stamp": True,
                     "package_install_run_as_consent": True,
                     "package_install_run_as_declined": True}


@pytest.mark.parametrize(("run_as", "set_by"), [
    ("system:package:x@b6a.test", OWEN), ("Mia@b6a.test", OWEN), ("group:ops@b6a.test", OWEN),
    ("no-at-sign", OWEN), ("mia@b6a.test", None), ("mia@b6a.test", "Owen@b6a.test")],
    ids=["system-member", "upper-case-member", "group-member", "no-at-sign",
         "no-stamp", "upper-case-stamp"])
def test_r8_the_checks_refuse_a_bad_member_or_stamp(world, run_as: str, set_by: Any) -> None:
    with pytest.raises(IntegrityError):
        _admin(world, "UPDATE package_install SET run_as = :r, run_as_set_by = :b, "
               "run_as_set_at = CASE WHEN CAST(:b AS text) IS NULL THEN NULL ELSE now() END "
               "WHERE id = CAST(:i AS uuid)", r=run_as, b=set_by, i=world.ops)
    assert _run_as_of(world, world.ops) == (None, None, None)


# ── q. B6b: a member purge clears the leaver from run_as ───────────────────


def _owner(world: Any, email: str) -> None:
    """*email* holds the role ``owner`` in org A, so a purge of another
    member passes invariant 1 (``assert_owner_survives``)."""
    with world.p.admin_engine.begin() as c:
        role = c.execute(text(
            "INSERT INTO org_role (organization_id, slug, display_name, is_system, rank) "
            "VALUES (CAST(:o AS uuid), 'owner', 'Owner', true, 0) "
            "ON CONFLICT DO NOTHING RETURNING id"), {"o": world.a}).scalar()
        if role is None:
            role = c.execute(text(
                "SELECT id FROM org_role WHERE organization_id = CAST(:o AS uuid) "
                "AND slug = 'owner'"), {"o": world.a}).scalar()
        c.execute(text(
            "INSERT INTO user_role (user_id, role_id, organization_id) "
            "VALUES (CAST(:u AS uuid), :r, CAST(:o AS uuid)) ON CONFLICT DO NOTHING"),
            {"u": world.users[email], "r": role, "o": world.a})


@pytest.fixture
def purge(world, monkeypatch):
    """The member purge of org A, with the hops off Postgres stubbed, as
    ``test_chat_pin_r8.py`` does. It answers a call that purges one member
    with one actor in one transaction of org A."""
    from gateway.routes.admin import members
    from gateway.routes.crm import questions

    async def _no_keys(org: str, email: str) -> int:
        return 0

    monkeypatch.setattr(members, "record_admin_change", lambda *a, **k: None)
    monkeypatch.setattr(questions, "forget_member_keys", _no_keys)

    def go(email: str, actor: str) -> Any:
        from gateway.routes.admin._common import get_member

        async def body() -> Any:
            async with tenant_session(world.a) as db:
                member = await get_member(db, world.a, email)
                return await members.purge_member_rows(db, world.a, member, actor_email=actor)

        return _run(world, body)

    return go


def _purge_rows(world: Any, pid: str, actor: str) -> list[dict[str, Any]]:
    """The ``package.run_as`` rows that a purge wrote for *pid* as *actor*."""
    return [r for r in _audits(world, pid, actor)
            if r.get("op") == "package.run_as" and r.get("reason") == "member_purged"]


def _named_in_org(world: Any, org: str, member: str) -> int:
    with world.p.admin_engine.connect() as c:
        return int(c.execute(text(
            "SELECT count(*) FROM package_install WHERE organization_id = CAST(:o AS uuid) "
            "AND run_as = :m"), {"o": org, "m": member}).scalar_one())


def _seed_others(world: Any) -> tuple[tuple[Any, ...], tuple[Any, ...]]:
    """The org install runs as Owen, with a stamp that names Mia (D63). The
    install of org B runs as the same address as Mia. Answers both rows."""
    _admin(world, "UPDATE package_install SET run_as = :r, run_as_set_by = :b, "
           "run_as_set_at = now() WHERE id = CAST(:i AS uuid)",
           r=OWEN, b=MIA_LOW, i=world.org_install)
    _admin(world, "UPDATE package_install SET run_as = :r, run_as_set_by = :b, "
           "run_as_set_at = now() WHERE id = CAST(:i AS uuid)",
           r=MIA_LOW, b=ZED, i=world.q_install)
    return _run_as_of(world, world.org_install), _run_as_of(world, world.q_install)


def test_r8_a_purge_clears_the_leaver_in_this_org_only(world, purge) -> None:
    """B6b. A purge of Mia clears the install that runs as Mia, stamps the
    actor, and writes one audit row. The install that runs as Owen, its stamp
    that names Mia, and the same address in org B stay. The run then has no
    member."""
    _owner(world, OWEN)
    status, got = _run(world, lambda: _set(world, OPS, MIA))
    assert status == 200, got
    before = _run_as_of(world, world.ops)
    org_install, org_b = _seed_others(world)

    purge(MIA, OWEN.upper())

    run_as, set_by, set_at = _run_as_of(world, world.ops)
    assert (run_as, set_by) == (None, OWEN)
    assert set_at is not None and set_at >= before[2]
    assert _named_in_org(world, world.a, MIA_LOW) == 0
    assert _run_as_of(world, world.org_install) == org_install
    assert _run_as_of(world, world.q_install) == org_b
    rows = _purge_rows(world, world.pid, OWEN)
    assert len(rows) == 1
    assert rows[0]["org"] == world.a
    assert (rows[0]["install_id"], rows[0]["was"], rows[0]["run_as"]) == (
        world.ops, MIA_LOW, None)
    assert (rows[0]["scope_kind"], rows[0]["scope"]) == ("group", OPS)
    assert _purge_rows(world, world.qid, OWEN) == []
    got = _run(world, lambda: _read(world.a, world.ops, "find", {}))
    assert (got["ok"], got["code"]) == (False, invoke.RUN_AS_NONE), got


def test_r8_a_refused_purge_leaves_run_as_as_it_was(world, purge) -> None:
    """B6b. Mia is the only owner of org A, so invariant 1 refuses the purge.
    The clear runs in the same transaction, so it rolls back with it."""
    from gateway.routes.admin._common import owner_count

    _owner(world, MIA)
    status, got = _run(world, lambda: _set(world, OPS, MIA))
    assert status == 200, got
    before = _run_as_of(world, world.ops)

    async def others() -> int:
        async with tenant_session(world.a) as db:
            return await owner_count(db, world.a, excluding_user_id=world.users[MIA])

    assert _run(world, others) == 0
    with pytest.raises(HTTPException) as exc:
        purge(MIA, OWEN)
    assert exc.value.status_code == 409
    assert _run_as_of(world, world.ops) == before
    assert _purge_rows(world, world.pid, OWEN) == []


def test_r8_the_operator_door_purge_clears_with_a_system_stamp(world, purge) -> None:
    """B6b. The operator door runs the same body with ``operator`` as the
    actor, which is no member. The clear stamps ``system:operator``."""
    import inspect

    from gateway.routes import operator

    assert "actor_email=_OPERATOR_ACTOR" in inspect.getsource(
        operator.remove_organization_member)
    _owner(world, OWEN)
    status, got = _run(world, lambda: _set(world, OPS, MIA))
    assert status == 200, got

    purge(MIA, operator._OPERATOR_ACTOR)

    run_as, set_by, set_at = _run_as_of(world, world.ops)
    assert (run_as, set_by) == (None, "system:operator") and set_at is not None
    rows = _purge_rows(world, world.pid, "system:operator")
    assert [(r["install_id"], r["was"]) for r in rows] == [(world.ops, MIA_LOW)]


# ── r. B6b: install_seen_by reads one install ──────────────────────────────


class _Spy:
    """A session that records each statement and its bound parameters."""

    def __init__(self, db: Any) -> None:
        self.db, self.seen = db, []

    async def execute(self, stmt: Any, params: Any = None) -> Any:
        self.seen.append((str(stmt), dict(params or {})))
        return await self.db.execute(stmt, params)


def _seen(world: Any, viewer: str, install: Any) -> tuple[Any, list[tuple[str, dict]]]:
    from gateway.package_host import resolve

    async def go() -> Any:
        async with tenant_session(world.a) as db:
            spy = _Spy(db)
            row = await resolve.install_seen_by(spy, viewer=viewer, install_id=install)
            return row, spy.seen

    return _run(world, go)


def test_r8_a_member_who_sees_two_installs_reads_only_the_one_named(world) -> None:
    """B6b. Owen sees the ``ops`` install and the org install. The read names
    the id in the one statement, so each call reads one row."""
    from gateway.package_host import resolve

    for install in (world.ops, world.org_install):
        row, seen = _seen(world, OWEN, install)
        assert row is not None and row.id == install
        reads = [p for s, p in seen if "FROM package_install" in s]
        assert len(reads) == 1
        assert reads[0]["install"] == install
        assert [s for s, _ in seen if "FROM package_install" in s] == [
            resolve.INSTALL_SEEN_SQL]


def test_r8_a_member_who_does_not_see_the_install_gets_none(world) -> None:
    """B6b. Ned is not in ``ops``. He sees the org install, and still gets
    None for the ``ops`` install."""
    row, _ = _seen(world, NED, world.org_install)
    assert row is not None and row.id == world.org_install
    row, seen = _seen(world, NED, world.ops)
    assert row is None
    assert [p["install"] for s, p in seen if "FROM package_install" in s] == [world.ops]


@pytest.mark.parametrize("bad", ["nope", "", None, "1' OR '1'='1"])
def test_r8_an_id_that_is_no_uuid_gives_none_with_no_statement(world, bad: Any) -> None:
    row, seen = _seen(world, OWEN, bad)
    assert row is None
    assert seen == []


# ── s, t, u. STU-B6c-1: the run_as PUT and the purge under one org lock ────

#: The advisory lock of *key* that this backend holds now. ``pg_locks`` splits
#: the bigint key into ``classid`` (high half) and ``objid`` (low half).
_HELD_SQL = (
    "SELECT count(*) FROM pg_locks WHERE locktype = 'advisory' AND granted "
    "AND pid = pg_backend_pid() AND objsubid = 1 "
    "AND ((CAST(classid AS bigint) << 32) | CAST(objid AS bigint)) "
    "= hashtextextended(:key, 0)"
)

#: The backends that wait for the advisory lock of *key* in this database,
#: read by the superuser. An advisory lock names its database, so a worker
#: of another database never counts.
_WAITING_SQL = (
    "SELECT count(*) FROM pg_locks WHERE locktype = 'advisory' AND NOT granted "
    "AND database = (SELECT oid FROM pg_database WHERE datname = current_database()) "
    "AND objsubid = 1 "
    "AND ((CAST(classid AS bigint) << 32) | CAST(objid AS bigint)) "
    "= hashtextextended(:key, 0)"
)


def _put_rows(world: Any, member: str) -> list[dict[str, Any]]:
    """The ``package.run_as`` rows of the route that named *member*."""
    return [r for r in _audits(world, world.pid, OWEN)
            if r.get("op") == "package.run_as" and r.get("run_as") == member
            and r.get("reason") is None]


async def _purge_in_org(world: Any, email: str, actor: str) -> Any:
    """The member purge of org A in one transaction, in the event loop of
    the caller. The ``purge`` fixture stubs the hops off Postgres."""
    from gateway.routes.admin import members
    from gateway.routes.admin._common import get_member

    async with tenant_session(world.a) as db:
        member = await get_member(db, world.a, email)
        return await members.purge_member_rows(db, world.a, member, actor_email=actor)


def test_r8_s_a_member_purged_after_the_access_check_is_refused_under_the_lock(
        world, purge, monkeypatch) -> None:
    """STU-B6c-1 (i). ``may_run_as`` passes, then a purge of Mia commits,
    before the PUT takes the org lock. The PUT reads Mia again under the
    lock, in its own session. Mia has no active row, so the PUT gets the
    same 422, and the org install keeps its old value with no new row."""
    _owner(world, OWEN)
    status, got = _run(world, lambda: _set(world, "org", OWEN))
    assert status == 200, got
    before = _run_as_of(world, world.org_install)
    assert before[0] == OWEN

    purge(MIA, OWEN)

    async def passes(member: str, org: str) -> bool:
        return True

    monkeypatch.setattr(invoke, "may_run_as", passes)
    status, got = _run(world, lambda: _set(world, "org", MIA))
    assert (status, got) == (422, {"code": packages.RUN_AS_REFUSED,
                                   "message": packages.NO_RUN_AS_MEMBER})
    assert _run_as_of(world, world.org_install) == before
    assert _put_rows(world, MIA_LOW) == []
    assert len(_put_rows(world, OWEN)) == 1


def test_r8_t_a_purge_that_clears_nothing_still_takes_the_org_lock(
        world, purge, monkeypatch) -> None:
    """STU-B6c-1 (ii). No install names Ned. The purge of Ned takes the org
    lock of ``package_install`` before its first read of the installs, and
    the backend holds that lock after the clear."""
    from gateway.package_host import store as host_store

    real = host_store.clear_run_as_of
    seen: dict[str, Any] = {}

    async def spied(db: Any, *, member: str, set_by: str) -> Any:
        spy = _Spy(db)
        got = await real(spy, member=member, set_by=set_by)
        held = (await db.execute(text(_HELD_SQL), {
            "key": f"package_install:{world.a}"})).scalar_one()
        seen.update(statements=spy.seen, held=int(held), got=got)
        return got

    monkeypatch.setattr(host_store, "clear_run_as_of", spied)
    _owner(world, OWEN)
    assert _named_in_org(world, world.a, NED) == 0

    purge(NED, OWEN)

    assert seen["got"] == []
    sqls = [s for s, _ in seen["statements"]]
    assert host_store._LOCK_SQL in sqls, sqls
    lock = sqls.index(host_store._LOCK_SQL)
    assert seen["statements"][lock][1] == {"key": f"package_install:{world.a}"}
    assert [i for i, s in enumerate(sqls) if s == host_store._HOLDS_SUBJECT_SQL] == [lock + 1]
    assert seen["held"] == 1


def test_r8_u_a_put_that_commits_first_is_cleared_by_a_purge_that_waits(
        world, purge, monkeypatch) -> None:
    """STU-B6c-1 (iii). The PUT names Mia on the org install and holds the
    org lock with its change not committed. The purge of Mia waits for that
    lock. The PUT commits, and the purge then reads the install and clears
    it. The install ends with ``run_as`` NULL and one ``member_purged`` row."""
    _owner(world, OWEN)
    key = f"package_install:{world.a}"
    real_audit = packages.record_app_audit_in
    hold = asyncio.Event()
    holding = asyncio.Event()

    async def held_audit(db: Any, **kw: Any) -> Any:
        holding.set()
        await hold.wait()
        return await real_audit(db, **kw)

    monkeypatch.setattr(packages, "record_app_audit_in", held_audit)

    def waiting() -> int:
        with world.p.admin_engine.connect() as c:
            return int(c.execute(text(_WAITING_SQL), {"key": key}).scalar_one())

    async def go() -> tuple[Any, Any, int]:
        # B6c-2: no consent call, so the race stays the PUT and the purge.
        put = asyncio.create_task(_set(world, "org", MIA, consent=False))
        await asyncio.wait_for(holding.wait(), 30)
        gone = asyncio.create_task(_purge_in_org(world, MIA, OWEN))
        waiters = 0
        for _ in range(200):
            await asyncio.sleep(0.05)
            waiters = waiting()
            if waiters or gone.done():
                break
        hold.set()
        return (await asyncio.wait_for(put, 30), await asyncio.wait_for(gone, 30), waiters)

    put, _gone, waiters = _run(world, go)
    assert put[0] == 200, put
    # The purge waited for the lock of the PUT, and did not pass it.
    assert waiters == 1
    run_as, set_by, set_at = _run_as_of(world, world.org_install)
    assert (run_as, set_by) == (None, OWEN) and set_at is not None
    assert len(_put_rows(world, MIA_LOW)) == 1
    rows = _purge_rows(world, world.pid, OWEN)
    assert [(r["install_id"], r["was"], r["run_as"]) for r in rows] == [
        (world.org_install, MIA_LOW, None)]
    assert _named_in_org(world, world.a, MIA_LOW) == 0


# ── v to ab. WS-STU B6c-2 (D248.3): the named member consents ──────────────


def _consent_rows(world: Any, email: str, pid: str | None = None) -> list[dict[str, Any]]:
    """The ``package.run_as_consent`` rows that *email* wrote for app P."""
    return [r for r in _audits(world, pid or world.pid, email)
            if r.get("op") == packages.RUN_AS_CONSENT_OP]


_CONSENT_REFUSED = (422, {"code": packages.RUN_AS_REFUSED,
                          "message": packages.NO_RUN_AS_CONSENT})


def test_r8_v_an_admin_who_names_a_member_waits_for_the_consent(world) -> None:
    """B6c-2 (a). Owen names Mia. Each run is ``run_as_unconsented`` and
    reads nothing, with its row, until Mia consents. Then the run reads, and
    one ``package.run_as_consent`` row names Mia (mutation C3)."""
    async def go() -> list[Any]:
        named = await _set(world, OPS, MIA, consent=False)
        first = await _read(world.a, world.ops, "find", {}, run_id="run-v1")
        again = await _read(world.a, world.ops, "find", {}, run_id="run-v2")
        agreed = await _consent(world, OPS, MIA)
        ran = await _read(world.a, world.ops, "find", {}, run_id="run-v3")
        return [named, first, again, agreed, ran]

    named, first, again, agreed, ran = _run(world, go)
    assert named[0] == 200, named
    for got in (first, again):
        assert got == {"ok": False, "outcome": "refused", "code": invoke.RUN_AS_UNCONSENTED,
                       "result": None}, got
    assert agreed[0] == 200, agreed
    assert agreed[1] == {"install": agreed[1]["install"], "run_as": MIA_LOW, "consented": True}
    assert ran["ok"] is True, ran
    assert _stamp(world, world.ops) is not None
    assert _run_as_of(world, world.ops)[:2] == (MIA_LOW, OWEN)
    rows = _runs(world)
    assert [(r["outcome"], r.get("reason"), r["run_as"]) for r in rows] == [
        ("refused", invoke.RUN_AS_UNCONSENTED, MIA_LOW),
        ("refused", invoke.RUN_AS_UNCONSENTED, MIA_LOW), ("ran", None, MIA_LOW)]
    (row,) = _consent_rows(world, MIA)
    assert (row["org"], row["install_id"], row["run_as"], row["consent"]) == (
        world.a, world.ops, MIA_LOW, True)


def test_r8_w_a_member_who_names_self_runs_at_once(world) -> None:
    """B6c-2 (b). Owen names himself for the org install. The write stamps
    the consent, so the run reads with no consent call and no consent row."""
    status, got = _run(world, lambda: _set(world, "org", OWEN, consent=False))
    assert status == 200, got
    assert _stamp(world, world.org_install) is not None
    ran = _run(world, lambda: _read(world.a, world.org_install, "find", {}))
    assert ran["ok"] is True, ran
    assert _consent_rows(world, OWEN) == []


def test_r8_x_a_change_a_clear_and_a_purge_each_drop_the_consent(world, purge) -> None:
    """B6c-2 (c). Mia consents to the org install. A change to Ned drops the
    consent, and so does a second set of Mia by Owen. A clear drops it. A
    purge of Mia drops it with ``run_as`` (mutation C1)."""
    _owner(world, OWEN)

    def consented_mia() -> None:
        status, got = _run(world, lambda: _set(world, "org", MIA))
        assert status == 200, got
        assert _stamp(world, world.org_install) is not None

    def unconsented() -> dict[str, Any]:
        return _run(world, lambda: _read(world.a, world.org_install, "find", {}))

    consented_mia()
    status, got = _run(world, lambda: _set(world, "org", NED, consent=False))
    assert status == 200, got
    assert _stamp(world, world.org_install) is None
    assert unconsented()["code"] == invoke.RUN_AS_UNCONSENTED

    consented_mia()
    status, got = _run(world, lambda: _set(world, "org", MIA, consent=False))
    assert status == 200, got
    assert _stamp(world, world.org_install) is None
    assert unconsented()["code"] == invoke.RUN_AS_UNCONSENTED

    consented_mia()
    status, got = _run(world, lambda: _set(world, "org", None))
    assert status == 200, got
    assert (_run_as_of(world, world.org_install)[0], _stamp(world, world.org_install)) == (
        None, None)

    consented_mia()
    purge(MIA, OWEN)
    assert (_run_as_of(world, world.org_install)[0], _stamp(world, world.org_install)) == (
        None, None)
    assert unconsented()["code"] == invoke.RUN_AS_NONE


def test_r8_y_org_b_cannot_read_or_write_the_stamp_of_org_a(world) -> None:
    """B6c-2 (d). As the app role bound to org B, the install of org A has
    no row: the read finds nothing, the store write answers False, and a raw
    UPDATE changes no row. Zed of org B gets the same 422 on app P."""
    from gateway.package_host import store as host_store

    status, got = _run(world, lambda: _set(world, OPS, MIA))
    assert status == 200, got
    before = _stamp(world, world.ops)
    assert before is not None

    async def from_b() -> tuple[Any, ...]:
        async with tenant_session(world.b) as db:
            seen = await host_store.read_run_as(db, install_id=world.ops)
            wrote = await host_store.set_run_as_consent(
                db, install_id=world.ops, member=MIA_LOW, consent=False)
            raw = await db.execute(text(
                "UPDATE package_install SET run_as_consented_at = NULL "
                "WHERE id = CAST(:i AS uuid)"), {"i": world.ops})
            peek = (await db.execute(text(
                "SELECT run_as_consented_at FROM package_install WHERE id = CAST(:i AS uuid)"),
                {"i": world.ops})).all()
        zed = await _consent(world, OPS, ZED, org=world.b)
        return seen, wrote, raw.rowcount, peek, zed

    seen, wrote, changed, peek, zed = _run(world, from_b)
    assert (seen, wrote, changed, peek) == (None, False, 0, [])
    assert zed == _CONSENT_REFUSED
    assert _stamp(world, world.ops) == before
    assert _consent_rows(world, ZED) == []


@pytest.mark.parametrize("who", ["owen", "ned", "mia-unseen", "nobody-named"])
def test_r8_z_only_the_named_member_consents(world, who: str) -> None:
    """B6c-2 (e). Another admin, a member not named, the named member who
    does not see the install, and the member of an install that names nobody
    each get the same 422, with no stamp and no audit row (mutation C2)."""
    install = world.org_install if who in ("owen", "ned", "nobody-named") else world.ops
    scope = "org" if install == world.org_install else OPS
    if who != "nobody-named":
        status, got = _run(world, lambda: _set(world, scope, MIA, consent=False))
        assert status == 200, got
    if who == "mia-unseen":
        _admin(world, "DELETE FROM org_group_member WHERE user_id = CAST(:u AS uuid)",
               u=world.users[MIA])
    email, grants = {"owen": (OWEN, PUBLISHER), "ned": (NED, STUDIO),
                     "mia-unseen": (MIA, STUDIO), "nobody-named": (MIA, STUDIO)}[who]
    # Review P2: a withdraw of the named member skips the sight check, so
    # Mia's withdraw is case ad. The consent stays refused.
    for withdraw in (False,) if who == "mia-unseen" else (False, True):
        got = _run(world, lambda w=withdraw: _consent(world, scope, email, grants=grants,
                                                      withdraw=w))
        assert got == _CONSENT_REFUSED, (who, withdraw, got)
    assert _stamp(world, install) is None
    assert _consent_rows(world, email) == []


def test_r8_aa_a_withdraw_clears_the_stamp_and_writes_its_row(world) -> None:
    """B6c-2 (f). Mia consents, then withdraws. The stamp is NULL, the run is
    ``run_as_unconsented``, and two rows name the consent and the withdraw.
    ``run_as`` and its stamp stay as Owen set them."""
    status, got = _run(world, lambda: _set(world, OPS, MIA))
    assert status == 200, got
    before = _run_as_of(world, world.ops)
    gone = _run(world, lambda: _consent(world, OPS, MIA, withdraw=True))
    assert gone[0] == 200 and gone[1]["consented"] is False, gone
    assert _stamp(world, world.ops) is None
    assert _run_as_of(world, world.ops) == before
    got = _run(world, lambda: _read(world.a, world.ops, "find", {}))
    assert (got["ok"], got["code"]) == (False, invoke.RUN_AS_UNCONSENTED), got
    assert [r["consent"] for r in _consent_rows(world, MIA)] == [True, False]


def test_r8_ab_a_consent_after_a_change_of_member_is_refused(world, monkeypatch) -> None:
    """B6c-2 (g). Owen names Mia, then a PUT that names Ned holds the org
    lock with its change not committed. Mia's consent waits for that lock
    (``pg_locks``). The PUT commits, and the consent reads ``run_as`` again
    under the lock: Ned, so the same 422 and no stamp (mutation C2)."""
    status, got = _run(world, lambda: _set(world, "org", MIA, consent=False))
    assert status == 200, got
    key = f"package_install:{world.a}"
    real_audit = packages.record_app_audit_in
    hold = asyncio.Event()
    holding = asyncio.Event()

    async def held_audit(db: Any, **kw: Any) -> Any:
        if kw.get("detail", {}).get("op") == "package.run_as":
            holding.set()
            await hold.wait()
        return await real_audit(db, **kw)

    monkeypatch.setattr(packages, "record_app_audit_in", held_audit)

    def waiting() -> int:
        with world.p.admin_engine.connect() as c:
            return int(c.execute(text(_WAITING_SQL), {"key": key}).scalar_one())

    async def go() -> tuple[Any, Any, int]:
        put = asyncio.create_task(_set(world, "org", NED, consent=False))
        await asyncio.wait_for(holding.wait(), 30)
        late = asyncio.create_task(_consent(world, "org", MIA))
        waiters = 0
        for _ in range(200):
            await asyncio.sleep(0.05)
            waiters = waiting()
            if waiters or late.done():
                break
        hold.set()
        return (await asyncio.wait_for(put, 30), await asyncio.wait_for(late, 30), waiters)

    put, late, waiters = _run(world, go)
    assert put[0] == 200, put
    assert waiters == 1
    assert late == _CONSENT_REFUSED
    assert _run_as_of(world, world.org_install)[0] == NED
    assert _stamp(world, world.org_install) is None
    assert _consent_rows(world, MIA) == []


def test_r8_ac_the_check_refuses_a_stamp_with_no_member(world) -> None:
    """B6c-2. migration 611 (at build): ``package_install_run_as_consent``
    refuses a consent on an install that names nobody."""
    with pytest.raises(IntegrityError):
        _admin(world, "UPDATE package_install SET run_as_consented_at = now() "
               "WHERE id = CAST(:i AS uuid)", i=world.ops)
    assert _stamp(world, world.ops) is None
    found = [p for p in (_ROOT / "infra" / "postgres").glob("[0-9]*_*.sql")
             if "ADD CONSTRAINT package_install_run_as_consent" in p.read_text(encoding="utf-8")]
    assert len(found) == 1, found
    body = found[0].read_text(encoding="utf-8")
    assert "SET lock_timeout" in body and "NOT VALID" in body and "VALIDATE CONSTRAINT" in body
    code = "\n".join(line for line in body.splitlines() if not line.lstrip().startswith("--"))
    assert "ADD COLUMN IF NOT EXISTS run_as_consented_at TIMESTAMPTZ NULL;" in code
    assert "DEFAULT" not in code.upper() and "UPDATE PACKAGE_INSTALL" not in code.upper()


# ── ad to af. B6c-2 review P2: a withdraw skips the access gates ───────────


def _deny_studio(world: Any, email: str, effect: str) -> None:
    _admin(world, "UPDATE user_permission_override SET effect = :e "
           "WHERE permission = 'feature:studio' AND user_id = CAST(:u AS uuid)",
           e=effect, u=world.users[email])


def _ops_member(world: Any, email: str, keep: bool) -> None:
    if keep:
        _admin(world, "INSERT INTO org_group_member (group_id, user_id, organization_id) "
               "SELECT id, CAST(:u AS uuid), organization_id FROM org_group WHERE slug = :s",
               u=world.users[email], s=OPS.removeprefix("group:"))
    else:
        _admin(world, "DELETE FROM org_group_member WHERE user_id = CAST(:u AS uuid)",
               u=world.users[email])


def _suspend(world: Any, email: str, status: str) -> None:
    _admin(world, "UPDATE app_user SET status = :s WHERE id = CAST(:u AS uuid)",
           s=status, u=world.users[email])


#: How Mia loses access, and how she gets it back.
_LOSS: dict[str, tuple[Callable[[Any], None], Callable[[Any], None]]] = {
    "left-group": (lambda w: _ops_member(w, MIA, False), lambda w: _ops_member(w, MIA, True)),
    "feature-denied": (lambda w: _deny_studio(w, MIA, "deny"),
                       lambda w: _deny_studio(w, MIA, "allow")),
    "suspended": (lambda w: _suspend(w, MIA, "suspended"),
                  lambda w: _suspend(w, MIA, "active")),
}


@pytest.mark.parametrize("loss", sorted(_LOSS))
def test_r8_ad_a_member_who_lost_access_still_withdraws(world, loss: str) -> None:
    """Review P2 (1) and (2). Mia consents, then loses access. Her withdraw
    still clears the stamp and writes its row, and ``run_as`` stays. When
    her access comes back, the run stays ``run_as_unconsented`` (mutation
    C4 puts the gates back on the withdraw). The handler runs with no router
    gate here: over HTTP, ``require_feature_router("studio")`` still answers
    403 to a member with no ``feature:studio``."""
    lose, regain = _LOSS[loss]
    status, got = _run(world, lambda: _set(world, OPS, MIA))
    assert status == 200, got
    assert _stamp(world, world.ops) is not None
    before = _run_as_of(world, world.ops)
    lose(world)
    gone = _run(world, lambda: _consent(world, OPS, MIA, withdraw=True))
    assert gone[0] == 200, gone
    assert gone[1]["consented"] is False and gone[1]["run_as"] == MIA_LOW
    assert _stamp(world, world.ops) is None
    assert _run_as_of(world, world.ops) == before
    assert [r["consent"] for r in _consent_rows(world, MIA)] == [True, False]
    regain(world)
    got = _run(world, lambda: _read(world.a, world.ops, "find", {}))
    assert (got["ok"], got["code"]) == (False, invoke.RUN_AS_UNCONSENTED), got


@pytest.mark.parametrize("who", ["owen", "ned", "nobody-named"])
def test_r8_ae_a_withdraw_by_another_caller_is_the_same_422(world, who: str) -> None:
    """Review P2 (3). Mia consents to the org install. A withdraw by Owen,
    who named her, or by Ned, or by Mia on an install that names nobody,
    gets the same 422. The stamp stays, and no row is written."""
    status, got = _run(world, lambda: _set(world, "org", MIA))
    assert status == 200, got
    if who == "nobody-named":
        install, scope, email, grants = world.ops, OPS, MIA, STUDIO
    else:
        install, scope = world.org_install, "org"
        email, grants = {"owen": (OWEN, PUBLISHER), "ned": (NED, STUDIO)}[who]
    before = _stamp(world, install)
    rows = len(_consent_rows(world, email))
    got = _run(world, lambda: _consent(world, scope, email, grants=grants, withdraw=True))
    assert got == _CONSENT_REFUSED, got
    assert _stamp(world, install) == before
    assert _stamp(world, world.org_install) is not None
    assert len(_consent_rows(world, email)) == rows


def test_r8_af_a_withdraw_after_a_change_of_member_is_refused(world, monkeypatch) -> None:
    """Review P2 (4). Mia consents to the org install. A PUT that names Ned
    holds the org lock with its change not committed. Mia's withdraw waits
    for that lock, then finds Ned in ``run_as``: the same 422, no error and
    no row. The change already set the stamp NULL."""
    status, got = _run(world, lambda: _set(world, "org", MIA))
    assert status == 200, got
    key = f"package_install:{world.a}"
    real_audit = packages.record_app_audit_in
    hold = asyncio.Event()
    holding = asyncio.Event()

    async def held_audit(db: Any, **kw: Any) -> Any:
        if kw.get("detail", {}).get("op") == "package.run_as":
            holding.set()
            await hold.wait()
        return await real_audit(db, **kw)

    monkeypatch.setattr(packages, "record_app_audit_in", held_audit)

    def waiting() -> int:
        with world.p.admin_engine.connect() as c:
            return int(c.execute(text(_WAITING_SQL), {"key": key}).scalar_one())

    async def go() -> tuple[Any, Any, int]:
        put = asyncio.create_task(_set(world, "org", NED, consent=False))
        await asyncio.wait_for(holding.wait(), 30)
        late = asyncio.create_task(_consent(world, "org", MIA, withdraw=True))
        waiters = 0
        for _ in range(200):
            await asyncio.sleep(0.05)
            waiters = waiting()
            if waiters or late.done():
                break
        hold.set()
        return (await asyncio.wait_for(put, 30), await asyncio.wait_for(late, 30), waiters)

    put, late, waiters = _run(world, go)
    assert put[0] == 200, put
    assert waiters == 1
    assert late == _CONSENT_REFUSED
    assert _run_as_of(world, world.org_install)[0] == NED
    assert _stamp(world, world.org_install) is None
    assert [r["consent"] for r in _consent_rows(world, MIA)] == [True]
