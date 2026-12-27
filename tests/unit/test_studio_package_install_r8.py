"""WS-PKG PKG-8b — the org and group install of a Studio app, on a real
database (R8).

Spec: ``project-docs/specs/package_host.md`` §4 (PKG-Q6, the org wins),
§5.2, §5.5, §6.1 and the PKG-8b row of §10. Decision: D180.3
(``studio:publish`` gates the share to others). Code: ``install_package`` of
``gateway/routes/studio/packages.py``, ``package_host/studio_app.py``,
``package_host/store.py`` (``OVERLAP``, ``group_exists`` and
``set_version``) and ``studio/packages_store.lock_for_install``. The
hermetic twin is ``tests/unit/test_studio_package_install.py``.

The real install, publish and ``GET /shell/manifest`` handlers run on a
phase-4 promoted scratch database, as the non-privileged app role, so FORCE
RLS binds each statement. Each call binds its org as the auth layer does.
Org A has five members: Owen, Ana and Ben are in ``ops``, Cat is in ``eng``,
and Dan was in ``ops`` until an admin removed him. Org B has Zed and a group
``ext<tag>``.

Run (a PRIVATE ladder database, one R8 suite at a time, because the
``promoted`` fixture drops ``<db>_h3rls``)::

    eval "$(bash scripts/dev_db.sh --export)"
    export TENANT_LADDER_DATABASE_URL="${TENANT_LADDER_DATABASE_URL%/*}/<private db>"
    uv run pytest tests/unit/test_studio_package_install_r8.py -v -rs

Without the database every test here SKIPS, and the run reads green. A skip
is not a pass.

**Acceptance (PKG-8b and fix round 1).**

a. Ana holds a private nav claim of app X on the key of app Y. Owen's org
   install of Y goes in. Ana and each other member of org A see Y at that
   key, with the source ``org``. Ana's install of X stays.
b. The same for a group install: a member of the group sees Y, and a member
   outside it sees nothing of Y. A holder of ``studio:publish`` who is not in
   the group installs for it.
c. Ana's private install of app Z on a key that an org or a group install
   holds is refused (409).
d. Org B sees nothing of org A, and its member cannot install an app of org
   A. A group of org B is no group of org A.
e. An org claim still meets another org claim and a group claim, and a group
   claim still meets an org claim (409).
f. No answer of the route names Ana or her app.
g. The route refuses a scope that D180.3 and §6.1 do not give the member
   (403 or 422), and the refusal writes nothing. A member of the group with
   ``feature:studio`` only gets 403. A draft is 409 ``not_published``.
h. A second call moves the install to the live version (200). A publish
   alone does not move it. A call that names another version than the live
   one is 409 ``version_changed`` and writes nothing.
i. The install locks the ``apps`` row before the org lock of the install
   store, so it never holds that lock while it waits for a publish.
j. Each install and each move writes one ``app_audit`` row: who, the scope
   and the version. A refusal writes none.
k. After the org wins, Ana still publishes her app: the key that her install
   kept stays hers, and the resolve shows the wider claim. A new key that an
   org claim holds is still 409.

**WS-STU J2b-1 (path A).** An org install needs the live version approved.
So ``_install`` first asks and approves the live version for an org scope,
through the one writer, with Ben as the approver (``_studio_approval.approve_live``). The
gate itself is fenced in ``test_studio_package_approval_routes_r8.py``.

**WS-STU J6b-1, the consent.** ``_install`` sends the ``consent_hash`` of
the live consent (``tests/unit/_install_consent.py``), unless a case sends
none on purpose. Section J6 holds the cases:

l. An org move to a version that widens, with no hash, is 409
   ``consent_changed`` with the lines. The install stays at its version, the
   route asks for no approval, and it writes no audit row.
m. With the hash of ``GET .../install/consent``, the same move is 200.
n. A move that adds nothing needs no hash.
o. A first install with no hash is 409, and nothing is written.
p. Org B gets 404 on the read, by its own member and by a member of org A
   bound to org B.
q. The read shows the ``run_as`` member of the install.

**R7: red first, then mutate.** Each mutation ran on 2026-11-07 or
2026-11-08, and the build report of task 1963 holds the counts.

* M1. ``install_package``: read ``studio:publish`` for an org install only.
  The 403 case of a group install without the verb goes red.
* M2. ``install_package``: drop the ``group_exists`` check. The 403 cases of
  a group that does not exist and a group of org B go red.
* M3. ``packages_store._INSTALL_LOCK_SQL``: drop ``FOR KEY SHARE``. The lock
  order test goes red: the install waits on its INSERT, and it holds the org
  lock.
* M4. ``store.OVERLAP["org"]``: set it back to ``TRUE``. The org install of
  case a goes red with 409 ``claim_taken``.
* M5. ``install_package``: drop the version check. Case h goes red.
* M6. ``store.set_version``: check the overlap of every claim again. Case k
  goes red: the second publish of Ana is 409.
"""

from __future__ import annotations

import asyncio
import json
import time
import uuid
from collections.abc import Awaitable, Callable
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_auth import UserContext, UserRole, build_access
from acb_common import get_settings
from acb_common.db import bind_tenant, release_tenant, tenant_session
from fastapi import HTTPException, Response
from gateway.package_host import store
from gateway.routes.shell import manifest as shell_manifest
from gateway.routes.studio import packages
from sqlalchemy import text
from starlette.requests import Request

from tests.unit._install_consent import with_consent
from tests.unit._studio_approval import approve_live
from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

TAG = uuid.uuid4().hex[:8]
OWEN = f"owen.{TAG}@pkg8b.test"
#: Mixed case in ``app_user``, so the group read folds it.
ANA = f"Ana.{TAG}@pkg8b.test"
ANA_LOW = ANA.lower()
BEN = f"ben.{TAG}@pkg8b.test"
CAT = f"cat.{TAG}@pkg8b.test"
DAN = f"dan.{TAG}@pkg8b.test"
ZED = f"zed.{TAG}@pkg8b.test"
OPS = f"group:ops{TAG}"
ENG = f"group:eng{TAG}"
#: A group of org B. Org A has no group of this name.
EXT = f"group:ext{TAG}"
_EMAIL_LIKE = f"%.{TAG}@pkg8b.test"
_GROUP_LIKE = f"%{TAG}"
_SLUG_LIKE = f"p8b{TAG}-%"
_COUNTER = iter(range(10_000))
STUDIO = ("feature:studio",)
PUBLISHER = ("feature:studio", "studio:publish")


def _manifest(mid: str, name: str = "Site visits",
              jobs: list[dict[str, str]] | None = None) -> dict[str, Any]:
    out: dict[str, Any] = {
        "studio": 1, "id": mid, "name": name, "purpose": "Track the visits to a site.",
        "objects": [{"name": "visit", "fields": [{"key": "site", "type": "text"}]}],
        "actions": [{"id": "find", "uses": "object:visit.list"}],
    }
    if jobs is not None:
        out["views"] = [{"id": j["view"], "block": "markdown", "text": "x"} for j in jobs]
        out["shell"] = {"jobs": jobs}
    return out


def _mid() -> str:
    return f"p8b{TAG}-app{next(_COUNTER)}"


def _user(org: str, email: str, grants: tuple[str, ...] = STUDIO) -> UserContext:
    return UserContext(email=email, role=UserRole.EMPLOYEE,
                       access=build_access(list(grants)), organization_id=org)


class _Request:
    """The body stream that a package handler reads."""

    def __init__(self, payload: Any = None) -> None:
        self._raw = b"" if payload is None else json.dumps(payload).encode("utf-8")

    async def stream(self) -> Any:
        yield self._raw


async def _call(route: str, org: str, email: str, pid: str | None = None,
                payload: Any = None, grants: tuple[str, ...] = STUDIO) -> tuple[int, Any]:
    """Call the real package handler *route* with *org* bound. Answers the
    status and the answer, or the status and the detail of a refusal."""
    handler = getattr(packages, route)
    kwargs: dict[str, Any] = {"user": _user(org, email, grants)}
    if pid is not None:
        kwargs["package_id"] = pid
    if route in ("create_package", "save_draft", "publish", "install_package"):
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


async def _new(org: str, email: str, name: str = "Site visits") -> str:
    status, got = await _call("create_package", org, email, payload=_manifest(_mid(), name))
    assert status == 200, got
    return str(got["package"]["id"])


async def _live(org: str, email: str, name: str = "Site visits",
                jobs: list[dict[str, str]] | None = None) -> str:
    """A new package of *email*, published once."""
    if jobs is not None:
        made, got = await _call("create_package", org, email,
                                payload=_manifest(_mid(), name, jobs))
        assert made == 200, got
        pid = str(got["package"]["id"])
    else:
        pid = await _new(org, email, name)
    status, got = await _call("publish", org, email, pid, payload={})
    assert status == 200, got
    return pid


async def _install(org: str, email: str, pid: str, scope: Any,
                   grants: tuple[str, ...] = PUBLISHER,
                   version: int | None = None, approve: bool = True,
                   agree: bool = True, consent_hash: str | None = None) -> tuple[int, Any]:
    """Call the install. With *agree*, the body holds the hash of the live
    consent (J6b-1), or *consent_hash* when the case gives one."""
    payload: dict[str, Any] = {"scope": scope}
    if version is not None:
        payload["version"] = version
    if consent_hash is not None:
        payload["consent_hash"] = consent_hash
    if approve and isinstance(scope, str) and scope.strip().lower() == "org":
        await approve_live(org, email, pid, BEN)
    if agree:
        payload = await with_consent(org, email, pid, payload)
    return await _call("install_package", org, email, pid, payload=payload, grants=grants)


async def _consent_read(org: str, email: str, pid: str, scope: str | None,
                        grants: tuple[str, ...] = PUBLISHER) -> tuple[int, Any]:
    """Call the real ``GET .../install/consent`` with *org* bound."""
    token = bind_tenant(org)
    try:
        return 200, await packages.install_consent(
            package_id=pid, scope=scope, user=_user(org, email, grants))
    except HTTPException as exc:
        return exc.status_code, exc.detail
    finally:
        release_tenant(token)


async def _seed(org: str, *, app: str, scope: str, member: str, key: str,
                label: str = "Squat", version: int | None = 1) -> store.Install:
    """One install of *app* at *scope* that claims the nav key *key*, as the
    app role. A hand-made claim, because the claim of a publish is the href
    of its own app."""
    kind = "org" if scope == "org" else "group" if scope.startswith("group:") else "private"
    async with tenant_session(org) as db:
        return await store.install(
            db, app_id=app, version=version, scope_subject=scope, scope_kind=kind,
            installed_by=member, ends_at=None, contributions=[store.Contribution(
                point="nav", key=key, payload={"href": key, "label": label,
                                               "feature": "studio"})])


def _run(world: Any, fn: Callable[[], Awaitable[Any]]) -> Any:
    """Run ``fn()`` in a new event loop, on the app role's engine."""
    async def go() -> Any:
        async with tenant_engine_scope(world.p.app_url.render_as_string(hide_password=False)):
            return await fn()
    return asyncio.run(go())


@pytest.fixture
def world(promoted, monkeypatch):  # noqa: F811
    """Org A and org B, with Studio and the package host on for org A only.
    The members and the groups are seeded as the superuser. Every package
    that a test makes has a slug that starts with ``p8b<tag>``, and the
    teardown removes it. The installs and the claims go by cascade."""
    p = promoted
    monkeypatch.setattr(get_settings(), "studio_orgs", "*")
    monkeypatch.setattr(get_settings(), "package_host_orgs", p.org_a)
    with p.admin_engine.begin() as c:
        users: dict[str, str] = {}
        for email, org, status in ((OWEN, p.org_a, "active"), (ANA, p.org_a, "active"),
                                   (BEN, p.org_a, "active"), (CAT, p.org_a, "active"),
                                   (DAN, p.org_a, "removed"), (ZED, p.org_b, "active")):
            users[email] = str(c.execute(text(
                "INSERT INTO app_user (email, display_name, role, status, organization_id) "
                "VALUES (:e, :e, 'employee', :s, :org) RETURNING id"),
                {"e": email, "s": status, "org": org}).scalar_one())
        for group, org, members in ((OPS, p.org_a, (OWEN, ANA, BEN, DAN)),
                                    (ENG, p.org_a, (CAT,)), (EXT, p.org_b, (ZED,))):
            gid = str(c.execute(text(
                "INSERT INTO org_group (organization_id, slug, display_name) "
                "VALUES (:org, :s, :s) RETURNING id"),
                {"org": org, "s": group.removeprefix("group:")}).scalar_one())
            for email in members:
                c.execute(text(
                    "INSERT INTO org_group_member (group_id, user_id, organization_id) "
                    "VALUES (:g, :u, :org)"), {"g": gid, "u": users[email], "org": org})
    yield SimpleNamespace(p=p, a=p.org_a, b=p.org_b)
    with p.admin_engine.begin() as c:
        ids = [str(r[0]) for r in c.execute(text(
            "SELECT id FROM apps WHERE slug LIKE :t"), {"t": _SLUG_LIKE}).all()]
        for table, col in (("app_audit", "app_id"), ("studio_objects", "package_id"),
                           ("app_versions", "app_id")):
            c.execute(text(f"DELETE FROM {table} WHERE {col} = ANY(CAST(:ids AS uuid[]))"),
                      {"ids": ids})
        c.execute(text("DELETE FROM apps WHERE slug LIKE :t"), {"t": _SLUG_LIKE})
        c.execute(text("DELETE FROM org_group WHERE slug LIKE :s"), {"s": _GROUP_LIKE})
        c.execute(text("DELETE FROM app_user WHERE email LIKE :e"), {"e": _EMAIL_LIKE})


# ── Readers (as the superuser, so RLS hides nothing) ───────────────────────


def _installs(world: Any, pid: str) -> list[dict[str, Any]]:
    with world.p.admin_engine.connect() as c:
        rows = c.execute(text(
            "SELECT id::text, organization_id::text, version, scope_kind, scope_subject, "
            "installed_by, state FROM package_install "
            "WHERE app_id = CAST(:p AS uuid) ORDER BY created_at"), {"p": pid}).all()
    keys = ("id", "org", "version", "kind", "subject", "by", "state")
    return [dict(zip(keys, r, strict=True)) for r in rows]


def _shared(world: Any, pid: str) -> list[dict[str, Any]]:
    """The org and group installs of *pid*."""
    return [i for i in _installs(world, pid) if i["kind"] != "private"]


def _label(world: Any, install_id: str) -> str:
    with world.p.admin_engine.connect() as c:
        return str(c.execute(text(
            "SELECT payload->>'label' FROM package_contribution "
            "WHERE install_id = CAST(:i AS uuid)"), {"i": install_id}).scalar_one())


def _view(world: Any, who: str, org: str) -> Any:
    """Call the real ``GET /shell/manifest`` as *who* in *org*. Answers the
    status and the nav entries of installs, by key."""
    user = _user(org, who)
    req = Request({"type": "http", "method": "GET", "path": "/shell/manifest", "headers": []})

    async def go() -> Any:
        token = bind_tenant(org)
        try:
            return await shell_manifest.shell_manifest(req, user)
        except HTTPException as exc:
            return SimpleNamespace(status_code=exc.status_code, body=b"")
        finally:
            release_tenant(token)

    resp = _run(world, go)
    if resp.status_code != 200:
        return SimpleNamespace(status=resp.status_code, nav={}, jobs={})
    body = json.loads(resp.body)
    nav = {e["key"]: e for e in body["contributions"].get("nav", [])
           if e["install_id"] is not None}
    jobs = {e["key"]: e for e in body["contributions"].get("jobs", [])
            if e["install_id"] is not None}
    return SimpleNamespace(status=200, nav=nav, jobs=jobs)


# ── a, f. The org wins over a private claim ────────────────────────────────


def test_r8_an_org_install_goes_in_over_a_private_claim_and_shows_to_each_member(world) -> None:
    async def go() -> tuple[str, str, store.Install, tuple[int, Any]]:
        y = await _live(world.a, OWEN)
        x = await _new(world.a, ANA)
        held = await _seed(world.a, app=x, scope=ANA, member=ANA, key=f"/apps/{y}",
                           version=None)
        return y, x, held, await _install(world.a, OWEN, y, "org")

    y, x, held, (status, got) = _run(world, go)
    assert status == 201, got
    assert got["created"] is True
    assert got["install"]["scope_kind"] == "org" and got["install"]["version"] == 1
    # f. The answer names neither Ana nor her app.
    seen = json.dumps(got).lower()
    for secret in (ANA_LOW, x, held.id):
        assert secret not in seen, secret
    [org_install] = _shared(world, y)
    assert (org_install["kind"], org_install["subject"], org_install["by"]) == (
        "org", "org", OWEN)
    href = f"/apps/{y}"
    for who in (ANA, BEN, CAT, OWEN):
        entry = _view(world, who, world.a).nav[href]
        assert (entry["source"], entry["install_id"], entry["label"]) == (
            "org", org_install["id"], "Site visits"), who
    # Ana's install of X stays, and its claim still holds the key.
    [kept] = _installs(world, x)
    assert kept["id"] == held.id and _label(world, held.id) == "Squat"


# ── b. A group install, for the members of the group only ──────────────────


def test_r8_a_group_install_shows_to_the_members_of_the_group_only(world) -> None:
    async def go() -> tuple[str, tuple[int, Any]]:
        y = await _live(world.a, OWEN)
        x = await _new(world.a, ANA)
        await _seed(world.a, app=x, scope=ANA, member=ANA, key=f"/apps/{y}", version=None)
        # D180.3: a group install needs the share verb too. The case folds.
        return y, await _install(world.a, OWEN, y, OPS.upper())

    y, (status, got) = _run(world, go)
    assert status == 201, got
    assert (got["install"]["scope_kind"], got["install"]["scope_subject"]) == ("group", OPS)
    [group_install] = _shared(world, y)
    href = f"/apps/{y}"
    for who in (ANA, BEN):
        entry = _view(world, who, world.a).nav[href]
        assert (entry["source"], entry["install_id"]) == ("group", group_install["id"]), who
    # Cat is in eng, not in ops. Owen's private install shows to Owen only.
    assert href not in _view(world, CAT, world.a).nav
    assert ANA_LOW not in json.dumps(got).lower()


# ── PKG-8c. The jobs of the manifest follow the scope of the install ───────

_JOBS = [{"verb": "Log a visit", "view": "visits"}]


def test_r8_the_jobs_of_an_org_install_show_to_each_member_of_the_org(world, monkeypatch) -> None:
    async def go() -> tuple[str, tuple[int, Any]]:
        y = await _live(world.a, OWEN, jobs=_JOBS)
        return y, await _install(world.a, OWEN, y, "org")

    y, (status, got) = _run(world, go)
    assert status == 201, got
    [org_install] = _shared(world, y)
    for who in (ANA, BEN, CAT, OWEN):
        entry = _view(world, who, world.a).jobs[f"{y}:visits"]
        assert (entry["label"], entry["href"], entry["source"], entry["install_id"]) == (
            "Log a visit", f"/apps/{y}", "org", org_install["id"]), who
    # Org B has the host on too, so the read answers 200 and a leak would show.
    monkeypatch.setattr(get_settings(), "package_host_orgs", f"{world.a},{world.b}")
    other = _view(world, ZED, world.b)
    assert other.status == 200 and other.jobs == {} and other.nav == {}


def test_r8_the_jobs_of_a_group_install_show_to_the_members_of_the_group_only(world) -> None:
    async def go() -> tuple[str, tuple[int, Any]]:
        y = await _live(world.a, OWEN, jobs=_JOBS)
        return y, await _install(world.a, OWEN, y, OPS)

    y, (status, got) = _run(world, go)
    assert status == 201, got
    for who in (ANA, BEN, OWEN):
        assert f"{y}:visits" in _view(world, who, world.a).jobs, who
    # Cat is in eng, not in ops, so Cat sees no job.
    assert _view(world, CAT, world.a).jobs == {}


def test_r8_a_holder_of_the_verb_installs_for_a_group_that_they_are_not_in(world) -> None:
    """Cat is in eng, not in ops, and she holds ``studio:publish``. Her group
    install of her own app for ops goes in. The members of ops see it with the
    source ``group``. Cat sees her own private install, which the publish
    keeps."""
    async def go() -> tuple[str, tuple[int, Any]]:
        y = await _live(world.a, CAT)
        return y, await _install(world.a, CAT, y, OPS)

    y, (status, got) = _run(world, go)
    assert status == 201, got
    [group_install] = _shared(world, y)
    assert (group_install["subject"], group_install["by"]) == (OPS, CAT)
    href = f"/apps/{y}"
    for who in (ANA, BEN, OWEN):
        assert _view(world, who, world.a).nav[href]["source"] == "group", who
    assert _view(world, CAT, world.a).nav[href]["source"] == "private"


def test_r8_a_group_member_without_the_verb_gets_403_and_nothing_is_written(world) -> None:
    """D180.3: ``feature:studio`` and a membership of the group are not
    enough. Owen is in ops and owns the app, and he holds no share verb."""
    async def go() -> tuple[str, tuple[int, Any]]:
        y = await _live(world.a, OWEN)
        return y, await _install(world.a, OWEN, y, OPS, grants=STUDIO)

    y, (status, got) = _run(world, go)
    assert status == 403 and got["code"] == "forbidden", got
    assert _shared(world, y) == []
    assert _audits(world, y) == []


# ── c. A private claim cannot take a key that an org or a group holds ──────


def test_r8_a_private_install_on_a_held_key_is_refused(world) -> None:
    async def go() -> list[Any]:
        y_org = await _live(world.a, OWEN)
        y_ops = await _live(world.a, OWEN)
        assert (await _install(world.a, OWEN, y_org, "org"))[0] == 201
        assert (await _install(world.a, OWEN, y_ops, OPS))[0] == 201
        out: list[Any] = []
        for who, key in ((ANA, y_org), (ANA, y_ops), (CAT, y_ops)):
            z = await _new(world.a, who)
            try:
                out.append(await _seed(world.a, app=z, scope=who, member=who,
                                       key=f"/apps/{key}", version=None))
            except store.InstallError as exc:
                out.append(exc)
        return out

    org_held, ops_held, cat = _run(world, go)
    for refused, source in ((org_held, "org"), (ops_held, "group")):
        assert isinstance(refused, store.ClaimTaken), refused
        assert (refused.status, refused.holder.source) == (409, source)
    # Cat is not in ops, so the ops claim does not meet hers.
    assert isinstance(cat, store.Install), cat


# ── d. Org B ───────────────────────────────────────────────────────────────


def test_r8_org_b_sees_nothing_of_org_a_and_cannot_install_its_app(world, monkeypatch) -> None:
    y = _run(world, lambda: _live(world.a, OWEN))
    assert _run(world, lambda: _install(world.a, OWEN, y, "org"))[0] == 201
    monkeypatch.setattr(get_settings(), "package_host_orgs", f"{world.a},{world.b}")
    other = _view(world, ZED, world.b)
    assert other.status == 200 and f"/apps/{y}" not in other.nav
    for who in (ZED, OWEN):
        status, got = _run(world, lambda who=who: _install(world.b, who, y, "org"))
        assert (status, got) == (404, "Not found"), who
    assert len(_shared(world, y)) == 1


def test_r8_an_org_outside_the_package_host_gets_404_and_no_row(world) -> None:
    async def go() -> tuple[str, tuple[int, Any]]:
        y = await _live(world.b, ZED)
        return y, await _install(world.b, ZED, y, "org")

    y, (status, got) = _run(world, go)
    assert (status, got) == (404, "Not found")
    assert _installs(world, y) == []


# ── e. An org claim still meets an org and a group claim ───────────────────


def test_r8_an_org_or_group_claim_still_blocks_an_org_or_group_install(world) -> None:
    async def go() -> list[tuple[str, str, store.Install, tuple[int, Any]]]:
        out = []
        for held_scope, new_scope in (("org", "org"), (OPS, "org"), ("org", OPS)):
            y = await _live(world.a, OWEN)
            w = await _live(world.a, OWEN, "Other app")
            held = await _seed(world.a, app=w, scope=held_scope, member=OWEN,
                               key=f"/apps/{y}")
            out.append((y, w, held, await _install(world.a, OWEN, y, new_scope)))
        return out

    for y, w, held, (status, got) in _run(world, go):
        assert status == 409, got
        assert got["code"] == "claim_taken" and got["key"] == f"/apps/{y}"
        assert got["holder"]["package"] == w and got["holder"]["install_id"] == held.id
        assert _shared(world, y) == []


# ── g. The refusals of the route write nothing ─────────────────────────────


def test_r8_the_route_refuses_a_scope_that_the_member_lacks(world) -> None:
    async def go() -> dict[str, Any]:
        mine = await _live(world.a, OWEN)
        cats = await _live(world.a, CAT)
        return {
            "pids": (mine, cats),
            "org without the verb": await _install(world.a, OWEN, mine, "org", STUDIO),
            "group without the verb": await _install(world.a, CAT, cats, ENG, STUDIO),
            "no such group": await _install(world.a, OWEN, mine, f"group:none{TAG}"),
            "a group of org B": await _install(world.a, OWEN, mine, EXT),
            "an address": await _install(world.a, OWEN, mine, OWEN),
            "no scope": await _call("install_package", world.a, OWEN, mine, {}, PUBLISHER),
            "a bad version": await _install(world.a, OWEN, mine, "org", version=0),
            "not the owner": await _install(world.a, BEN, mine, "org"),
        }

    got = _run(world, go)
    pids = got.pop("pids")
    want = {"org without the verb": 403, "group without the verb": 403, "no such group": 403,
            "a group of org B": 403, "an address": 422, "no scope": 422,
            "a bad version": 422, "not the owner": 404}
    assert {k: s for k, (s, _) in got.items()} == want, got
    for case in ("org without the verb", "group without the verb"):
        assert got[case][1]["code"] == "forbidden", case
    for case in ("no such group", "a group of org B"):
        assert got[case][1]["code"] == "unknown_group", case
    assert got["an address"][1]["code"] == "bad_scope"
    for pid in pids:
        assert _shared(world, pid) == [], pid
        assert _audits(world, pid) == [], pid


def test_r8_a_draft_is_409_not_published_and_writes_nothing(world) -> None:
    async def go() -> tuple[str, tuple[int, Any]]:
        pid = await _new(world.a, OWEN)
        return pid, await _install(world.a, OWEN, pid, "org")

    pid, (status, got) = _run(world, go)
    assert status == 409 and got["code"] == "not_published", got
    assert _installs(world, pid) == []


# ── h. A second call moves the install ─────────────────────────────────────


def test_r8_a_second_call_moves_the_install_to_the_live_version(world) -> None:
    mid = _mid()

    async def go() -> tuple[str, list[tuple[int, Any]]]:
        status, made = await _call("create_package", world.a, OWEN, payload=_manifest(mid))
        assert status == 200, made
        pid = str(made["package"]["id"])
        assert (await _call("publish", world.a, OWEN, pid, payload={}))[0] == 200
        first = await _install(world.a, OWEN, pid, "org")
        saved = await _call("save_draft", world.a, OWEN, pid, _manifest(mid, "Field visits"))
        assert saved[0] == 200, saved
        assert (await _call("publish", world.a, OWEN, pid, payload={}))[0] == 200
        return pid, [first, await _install(world.a, OWEN, pid, "org")]

    pid, (first, second) = _run(world, go)
    assert first[0] == 201 and first[1]["install"]["version"] == 1, first
    assert second[0] == 200 and second[1]["created"] is False, second
    assert second[1]["install"]["version"] == 2
    [org_install] = _shared(world, pid)
    assert org_install["version"] == 2 and org_install["id"] == second[1]["install"]["id"]
    assert _label(world, org_install["id"]) == "Field visits"


def test_r8_a_publish_alone_leaves_the_org_install_at_its_version(world) -> None:
    mid = _mid()

    async def go() -> str:
        status, made = await _call("create_package", world.a, OWEN, payload=_manifest(mid))
        assert status == 200, made
        pid = str(made["package"]["id"])
        assert (await _call("publish", world.a, OWEN, pid, payload={}))[0] == 200
        assert (await _install(world.a, OWEN, pid, "org"))[0] == 201
        assert (await _call("publish", world.a, OWEN, pid, payload={}))[0] == 200
        return pid

    pid = _run(world, go)
    by_kind = {i["kind"]: i["version"] for i in _installs(world, pid)}
    assert by_kind == {"private": 2, "org": 1}


def test_r8_a_call_for_another_version_is_409_and_writes_nothing(world) -> None:
    """The caller approves one version (D180, the ``based_on`` idiom of
    STU-G1c). A publish after the read moves the live version, and the call
    for the old one writes nothing."""
    async def go() -> tuple[str, list[tuple[int, Any]]]:
        pid = await _live(world.a, OWEN)
        first = await _install(world.a, OWEN, pid, "org", version=1)
        assert (await _call("publish", world.a, OWEN, pid, payload={}))[0] == 200
        stale = await _install(world.a, OWEN, pid, "org", version=1)
        newer = await _install(world.a, OWEN, pid, "org", version=3)
        fresh = await _install(world.a, OWEN, pid, "org", version=2)
        return pid, [first, stale, newer, fresh]

    pid, (first, stale, newer, fresh) = _run(world, go)
    assert first[0] == 201 and first[1]["install"]["version"] == 1, first
    for refused in (stale, newer):
        assert refused[0] == 409, refused
        assert refused[1]["code"] == "version_changed" and refused[1]["live_version"] == 2
    assert fresh[0] == 200 and fresh[1]["install"]["version"] == 2, fresh
    [org_install] = _shared(world, pid)
    assert org_install["version"] == 2
    assert [a["detail"]["version"] for a in _audits(world, pid)] == [1, 2]


def _audits(world: Any, pid: str) -> list[dict[str, Any]]:
    """The audit rows of the install route for *pid*, oldest first."""
    with world.p.admin_engine.connect() as c:
        rows = c.execute(text(
            "SELECT user_email, kind, app_version, detail FROM app_audit "
            "WHERE app_id = CAST(:p AS uuid) AND detail->>'op' = 'package.install' "
            "ORDER BY id"), {"p": pid}).all()
    return [{"by": r[0], "kind": r[1], "app_version": r[2],
             "detail": r[3] if not isinstance(r[3], str) else json.loads(r[3])} for r in rows]


def test_r8_each_install_and_move_writes_one_audit_row(world) -> None:
    async def go() -> str:
        pid = await _live(world.a, OWEN)
        assert (await _install(world.a, OWEN, pid, OPS))[0] == 201
        assert (await _install(world.a, OWEN, pid, OPS))[0] == 200
        return pid

    pid = _run(world, go)
    rows = _audits(world, pid)
    assert rows == [
        {"by": OWEN, "kind": "action", "app_version": 1, "detail": {
            "op": "package.install", "scope_kind": "group", "scope": OPS, "version": 1,
            "created": created, "consent_hash": rows[0]["detail"]["consent_hash"]}}
        for created in (True, False)]
    assert len(rows[0]["detail"]["consent_hash"]) == 64


@pytest.mark.parametrize("wider", ["org", "ops"])
def test_r8_a_publish_keeps_a_key_that_a_wider_install_took(world, wider: str) -> None:
    """Ana's private install of her app B holds ``/apps/B``. A wider install
    of another app takes that key, as the org wins. Ana's next publish still
    moves her install, and her claim stays. The resolve shows her the wider
    claim. Before fix round 1 this publish was 409 and went back."""
    scope = "org" if wider == "org" else OPS

    async def go() -> tuple[str, store.Install, tuple[int, Any]]:
        b = await _live(world.a, ANA)
        w = await _live(world.a, OWEN, "Other app")
        taker = await _seed(world.a, app=w, scope=scope, member=OWEN, key=f"/apps/{b}")
        return b, taker, await _call("publish", world.a, ANA, b, payload={})

    b, taker, (status, got) = _run(world, go)
    assert status == 200, got
    [mine] = _installs(world, b)
    assert (mine["kind"], mine["version"]) == ("private", 2)
    assert _label(world, mine["id"]) == "Site visits"
    entry = _view(world, ANA, world.a).nav[f"/apps/{b}"]
    assert (entry["source"], entry["install_id"]) == (taker.scope_kind, taker.id)


def test_r8_a_move_that_adds_a_key_held_by_the_org_is_still_409(world) -> None:
    """A kept key stays its own, and a NEW key meets the full overlap."""
    async def go() -> tuple[str, Any]:
        b = await _live(world.a, ANA)
        w = await _live(world.a, OWEN, "Other app")
        await _seed(world.a, app=w, scope="org", member=OWEN, key="/apps/held-by-org")
        try:
            async with tenant_session(world.a) as db:
                return b, await store.set_version(
                    db, app_id=b, version=1, scope_subject=ANA, scope_kind="private",
                    contributions=[store.Contribution(point="nav", key=f"/apps/{b}"),
                                   store.Contribution(point="nav", key="/apps/held-by-org")])
        except store.InstallError as exc:
            return b, exc

    b, got = _run(world, go)
    assert isinstance(got, store.ClaimTaken), got
    assert (got.status, got.key, got.holder.source) == (409, "/apps/held-by-org", "org")
    [mine] = _installs(world, b)
    with world.p.admin_engine.connect() as c:
        keys = [r[0] for r in c.execute(text(
            "SELECT key FROM package_contribution WHERE install_id = CAST(:i AS uuid)"),
            {"i": mine["id"]}).all()]
    assert keys == [f"/apps/{b}"]


# ── J6. The consent of an install (WS-STU J6b-1) ───────────────────────────


def _wider(mid: str) -> dict[str, Any]:
    """The manifest of :func:`_manifest` with one more object. A draft save
    gives it its record actions, so the app then reads and writes it."""
    out = _manifest(mid)
    out["objects"] = [*out["objects"],
                      {"name": "note", "fields": [{"key": "text", "type": "text"}]}]
    return out


def _review(world: Any, pid: str, version: int) -> str:
    with world.p.admin_engine.connect() as c:
        return str(c.execute(text(
            "SELECT review_status FROM app_versions "
            "WHERE app_id = CAST(:p AS uuid) AND version = :v"),
            {"p": pid, "v": version}).scalar_one())


async def _two_versions(org: str, second: dict[str, Any], mid: str,
                        scope: str = "org") -> str:
    """A package of Owen at version 1, installed at *scope* with the hash,
    then version 2 with the manifest *second*, live and not installed. Each
    version goes through a draft save, so each holds its record actions."""
    status, made = await _call("create_package", org, OWEN, payload=_manifest(mid))
    assert status == 200, made
    pid = str(made["package"]["id"])
    assert (await _call("save_draft", org, OWEN, pid, _manifest(mid)))[0] == 200
    assert (await _call("publish", org, OWEN, pid, payload={}))[0] == 200
    first = await _install(org, OWEN, pid, scope)
    assert first[0] == 201, first
    assert (await _call("save_draft", org, OWEN, pid, second))[0] == 200
    assert (await _call("publish", org, OWEN, pid, payload={}))[0] == 200
    return pid


def test_r8_a_move_that_widens_needs_the_hash_of_the_read(world) -> None:
    """Cases l and m. The org install holds version 1. Version 2 adds the
    object ``note``. With no hash the move is 409 ``consent_changed``: the install
    stays at 1, version 2 stays ``auto`` (no ask), and no audit row comes.
    With the hash of the read, the move is 200."""
    mid = _mid()

    async def go() -> tuple[str, Any, Any, Any]:
        pid = await _two_versions(world.a, _wider(mid), mid)
        refused = await _install(world.a, OWEN, pid, "org", approve=False, agree=False)
        read = await _consent_read(world.a, OWEN, pid, "org")
        return pid, refused, read, None

    pid, refused, read, _ = _run(world, go)
    assert refused[0] == 409, refused
    assert refused[1]["code"] == "consent_changed"
    lines = refused[1]["widens"]
    assert any(line.startswith("Writes `note`") for line in lines), lines
    assert refused[1]["installed_version"] == 1
    assert "consent_hash" not in refused[1]
    [org_install] = _shared(world, pid)
    assert org_install["version"] == 1
    assert _review(world, pid, 2) == "auto"
    assert [a["detail"]["version"] for a in _audits(world, pid)] == [1]
    status, got = read
    assert status == 200, got
    assert (got["version"], got["installed_version"]) == (2, 1)
    assert got["widens"] == lines
    assert "note" in {w["object"] for w in got["consent"]["writes"]}

    async def move() -> Any:
        return await _install(world.a, OWEN, pid, "org", agree=False,
                              consent_hash=got["consent_hash"])

    moved = _run(world, move)
    assert moved[0] == 200 and moved[1]["install"]["version"] == 2, moved
    [org_install] = _shared(world, pid)
    assert org_install["version"] == 2
    assert _audits(world, pid)[-1]["detail"]["consent_hash"] == got["consent_hash"]


def test_r8_a_move_that_adds_nothing_needs_no_hash(world) -> None:
    """Case n. Version 2 changes the name only, so the move asks nothing."""
    mid = _mid()

    async def go() -> tuple[str, Any, Any]:
        pid = await _two_versions(world.a, _manifest(mid, "Field visits"), mid, OPS)
        read = await _consent_read(world.a, OWEN, pid, OPS)
        return pid, read, await _install(world.a, OWEN, pid, OPS, agree=False)

    pid, read, moved = _run(world, go)
    assert read[0] == 200 and read[1]["widens"] == [], read
    assert moved[0] == 200 and moved[1]["install"]["version"] == 2, moved
    assert _audits(world, pid)[-1]["detail"]["consent_hash"] == read[1]["consent_hash"]


@pytest.mark.parametrize("scope", ["org", "ops"])
def test_r8_a_first_install_with_no_hash_is_409_and_writes_nothing(world, scope: str) -> None:
    """Case o. No install at the scope: the installer agrees to the whole
    consent, so the hash is required. The org branch asks for no approval."""
    at = "org" if scope == "org" else OPS

    async def go() -> tuple[str, Any, Any]:
        pid = await _live(world.a, OWEN)
        refused = await _install(world.a, OWEN, pid, at, approve=False, agree=False)
        bad = await _install(world.a, OWEN, pid, at, approve=False, agree=False,
                             consent_hash="0" * 64)
        return pid, refused, bad

    pid, refused, bad = _run(world, go)
    for answer in (refused, bad):
        assert answer[0] == 409, answer
        assert answer[1]["code"] == "consent_changed"
        assert (answer[1]["widens"], answer[1]["installed_version"]) == (None, None)
    assert _shared(world, pid) == []
    assert _audits(world, pid) == []
    assert _review(world, pid, 1) == "auto"


def test_r8_org_b_gets_404_on_the_read(world, monkeypatch) -> None:
    """Case p. The host is on for org B too, so the 404 comes from the
    tenancy and not from the switch."""
    monkeypatch.setattr(get_settings(), "package_host_orgs", f"{world.a},{world.b}")

    async def go() -> tuple[Any, Any, Any]:
        pid = await _live(world.a, OWEN)
        return (await _consent_read(world.b, ZED, pid, "org"),
                await _consent_read(world.b, OWEN, pid, "org"),
                await _consent_read(world.a, OWEN, pid, "org"))

    zed, owen_in_b, owen = _run(world, go)
    assert zed == (404, packages.NOT_FOUND), zed
    assert owen_in_b == (404, packages.NOT_FOUND), owen_in_b
    assert owen[0] == 200 and owen[1]["installed_version"] is None, owen


def test_r8_the_read_shows_the_run_as_of_the_install(world) -> None:
    """Case q. The store writes the member of the group install. The read
    shows it in the consent, and the hash does not change with it."""
    async def go() -> tuple[Any, Any]:
        pid = await _live(world.a, OWEN)
        assert (await _install(world.a, OWEN, pid, OPS))[0] == 201
        before = await _consent_read(world.a, OWEN, pid, OPS)
        async with tenant_session(world.a) as db:
            found = await store.install_at_scope(
                db, app_id=pid, scope_kind="group", scope_subject=OPS)
            assert found is not None
            await store.set_run_as(db, install_id=found.id, run_as=ANA_LOW, set_by=OWEN)
        return before, await _consent_read(world.a, OWEN, pid, OPS)

    before, after = _run(world, go)
    assert before[0] == 200 and before[1]["consent"]["run_as"] is None, before
    assert after[0] == 200 and after[1]["consent"]["run_as"] == ANA_LOW, after
    assert after[1]["consent_hash"] == before[1]["consent_hash"]
    assert after[1]["widens"] == [] and after[1]["installed_version"] == 1


# ── i. The lock order ──────────────────────────────────────────────────────


def _waiting(world: Any, holder: int) -> list[tuple[int, str]]:
    """The backends of the scratch database, other than *holder*, that wait
    on a lock. Each with the text of its statement."""
    with world.p.admin_engine.connect() as c:
        return [(int(r[0]), str(r[1])) for r in c.execute(text(
            "SELECT pid, query FROM pg_stat_activity WHERE datname = current_database() "
            "AND wait_event_type = 'Lock' AND pid <> :h"), {"h": holder}).all()]


def _org_lock_free(world: Any) -> bool:
    """True when no session holds the org lock of the install store."""
    with world.p.admin_engine.begin() as c:
        return bool(c.execute(text(
            "SELECT pg_try_advisory_xact_lock(hashtextextended(:k, 0))"),
            {"k": f"package_install:{world.a}"}).scalar_one())


def test_r8_the_install_locks_the_app_row_before_the_org_lock(world) -> None:
    """A publish holds the ``apps`` row ``FOR UPDATE``, then takes the org lock
    of the install store. Here a session holds the row, as a publish does.
    The install must wait for the row BEFORE it takes the org lock. Else it
    holds the org lock and waits for the row in the FK check of its INSERT,
    and the publish then waits for the org lock: a deadlock (M3)."""
    y = _run(world, lambda: _live(world.a, OWEN))

    async def go() -> SimpleNamespace:
        held, release = asyncio.Event(), asyncio.Event()
        holder: dict[str, int] = {}

        async def publish_like() -> None:
            async with tenant_session(world.a) as db:
                holder["pid"] = int((await db.execute(text(
                    "SELECT pg_backend_pid()"))).scalar_one())
                await db.execute(text(
                    "SELECT 1 FROM apps WHERE id = CAST(:p AS uuid) FOR UPDATE"), {"p": y})
                held.set()
                await release.wait()

        one = asyncio.create_task(publish_like())
        await asyncio.wait_for(held.wait(), 30)
        two = asyncio.create_task(_install(world.a, OWEN, y, "org"))
        waits: list[tuple[int, str]] = []
        end = time.monotonic() + 30
        while not waits and time.monotonic() < end and not two.done():
            waits = await asyncio.to_thread(_waiting, world, holder["pid"])
            if not waits:
                await asyncio.sleep(0.02)
        free = await asyncio.to_thread(_org_lock_free, world)
        release.set()
        await one
        return SimpleNamespace(waits=waits, free=free, answer=await two)

    out = _run(world, go)
    assert len(out.waits) == 1, out.waits
    assert "FOR KEY SHARE" in out.waits[0][1], out.waits[0][1]
    assert out.free, "the install held the org lock while it waited for the apps row"
    assert out.answer[0] == 201, out.answer
    assert len(_shared(world, y)) == 1


# ── SHARE-1a: the roles of an install ──────────────────────────────────────

_ROLED = ["clerk", "reader"]


async def _roles_app(org: str, *, scope: str | None = OPS) -> str:
    """An app of Owen with two roles, published, and installed at *scope*."""
    doc = {**_manifest(_mid()), "roles": _ROLED}
    status, got = await _call("create_package", org, OWEN, payload=doc)
    assert status == 200, got
    pid = str(got["package"]["id"])
    assert (await _call("publish", org, OWEN, pid, payload={}))[0] == 200
    if scope is not None:
        status, got = await _install(org, OWEN, pid, scope)
        assert status == 201, got
    return pid


async def _roles(org: str, email: str, pid: str, body: Any = None, *, scope: str = OPS,
                 grants: tuple[str, ...] = PUBLISHER) -> tuple[int, Any]:
    """The GET, or the PUT when *body* is given."""
    token = bind_tenant(org)
    user = _user(org, email, grants)
    try:
        if body is None:
            return 200, await packages.read_install_roles(package_id=pid, scope=scope, user=user)
        return 200, await packages.set_install_roles(
            package_id=pid, request=_Request(body), user=user)
    except HTTPException as exc:
        return exc.status_code, exc.detail
    finally:
        release_tenant(token)


@pytest.fixture
def rworld(world, monkeypatch):
    monkeypatch.setattr(get_settings(), "studio_app_roles_orgs", world.a)
    return world


def _map_of(world: Any, pid: str, kind: str = "group") -> Any:
    with world.p.admin_engine.connect() as c:
        return c.execute(text("SELECT role_map FROM package_install WHERE app_id = "
                              "CAST(:p AS uuid) AND scope_kind = :k"), {"p": pid, "k": kind}).scalar()


def test_r8_the_owner_maps_roles_at_each_scope_and_the_audit_holds_counts(rworld) -> None:
    async def go() -> dict[str, Any]:
        pid = await _roles_app(rworld.a)
        return {
            "pid": pid, "empty": await _roles(rworld.a, OWEN, pid),
            "group": await _roles(rworld.a, OWEN, pid, {"scope": OPS.upper().replace(
                "GROUP", "group"), "role_map": {"clerk": [ANA, OPS, ANA_LOW], "+editor": [ENG],
                                                "reader": []}}),
            "private": await _roles(rworld.a, OWEN, pid, {
                "scope": "private", "role_map": {"reader": ["org"]}}),
            "read": await _roles(rworld.a, OWEN, pid),
            "clear": await _roles(rworld.a, OWEN, pid, {"scope": OPS, "role_map": None}),
        }

    got = _run(rworld, go)
    # SHARE-1g-1 adds keys beside these, and `test_studio_install_roles_r8.py` holds them.
    new = {"map_hash", "gone", "can", "core", "changed", "reach"}
    for name in ("empty", "group", "private", "read", "clear"):
        assert new <= set(got[name][1])
        got[name] = (got[name][0], {k: v for k, v in got[name][1].items() if k not in new})
    base = {"scope": OPS, "version": 1, "roles": [*_ROLED, "+editor"]}
    assert got["empty"] == (200, {**base, "role_map": {}})
    want = {"clerk": sorted([ANA_LOW, OPS]), "+editor": [ENG]}
    assert got["group"] == got["read"] == (200, {**base, "role_map": want})
    assert got["private"] == (200, {**base, "scope": "private", "role_map": {"reader": ["org"]}})
    assert got["clear"] == (200, {**base, "role_map": {}})
    # One map for each install, and a clear is NULL.
    assert _map_of(rworld, got["pid"]) is None
    assert _map_of(rworld, got["pid"], "private") == {"reader": ["org"]}
    rows = [d for d in _role_audits(rworld, got["pid"])]
    assert [(r["scope_kind"], r["scope"], r["roles"], r["was"]) for r in rows] == [
        ("group", OPS, {"clerk": 2, "+editor": 1}, {}), ("private", "private", {"reader": 1}, {}),
        ("group", OPS, {}, {"clerk": 2, "+editor": 1})]
    assert "@" not in json.dumps(rows)


def _role_audits(world: Any, pid: str) -> list[dict[str, Any]]:
    with world.p.admin_engine.connect() as c:
        rows = c.execute(text("SELECT detail FROM app_audit WHERE app_id = CAST(:p AS uuid) "
                              "AND detail->>'op' = 'package.roles' ORDER BY id"), {"p": pid}).all()
    return [r[0] for r in rows]


@pytest.mark.parametrize(("role_map", "code"), [
    ({"ghost": [ANA]}, "unknown_role"),
    ({"clerk": ["group:nobody"]}, "unknown_group"),
    # A group of org B is unknown in org A.
    ({"clerk": [EXT]}, "unknown_group"),
    ({"clerk": ["not-a-subject"]}, "bad_role_map"),
    ({"clerk": ANA}, "bad_role_map"),
    ({"clerk": [f"m{i}@x.test" for i in range(201)]}, "bad_role_map"),
    ({f"r{i}": [ANA] for i in range(21)}, "bad_role_map"),
])
def test_r8_a_bad_role_map_is_refused_and_writes_nothing(rworld, role_map: Any, code: str) -> None:
    async def go() -> tuple[str, Any]:
        pid = await _roles_app(rworld.a)
        assert (await _roles(rworld.a, OWEN, pid, {"scope": OPS, "role_map": {"clerk": [ANA]}}))[0] == 200
        return pid, await _roles(rworld.a, OWEN, pid, {"scope": OPS, "role_map": role_map})

    pid, (status, detail) = _run(rworld, go)
    assert status == 422 and detail["code"] == code and "@" not in detail["message"], detail
    assert _map_of(rworld, pid) == {"clerk": [ANA_LOW]} and len(_role_audits(rworld, pid)) == 1


def test_r8_only_the_owner_with_the_share_verb_reaches_the_map(rworld, monkeypatch) -> None:
    put = {"scope": OPS, "role_map": {"clerk": [ANA]}}

    async def go() -> dict[str, tuple[int, Any]]:
        pid = await _roles_app(rworld.a)
        out = {}
        for name, body in (("get", None), ("put", put)):
            out[f"{name}_no_verb"] = await _roles(rworld.a, OWEN, pid, body, grants=STUDIO)
            out[f"{name}_other"] = await _roles(rworld.a, ANA, pid, body)
        out["no_key"] = await _roles(rworld.a, OWEN, pid, {"scope": OPS})
        for bad in (ANA_LOW, None, "team"):
            out[f"scope_{bad}"] = await _roles(rworld.a, OWEN, pid, {**put, "scope": bad})
        out["no_install"] = await _roles(rworld.a, OWEN, pid, {**put, "scope": ENG})
        # Org B is on the two switches, and the app is of org A.
        monkeypatch.setattr(get_settings(), "studio_app_roles_orgs", "*")
        monkeypatch.setattr(get_settings(), "package_host_orgs", "*")
        out["org_b_get"] = await _roles(rworld.b, ZED, pid)
        out["org_b_put"] = await _roles(rworld.b, ZED, pid, put)
        out["org_b_as_owner"] = await _roles(rworld.b, OWEN, pid, put)
        monkeypatch.setattr(get_settings(), "studio_app_roles_orgs", "")
        out["off_get"] = await _roles(rworld.a, OWEN, pid)
        out["off_put"] = await _roles(rworld.a, OWEN, pid, put)
        out["pid"] = pid  # type: ignore[assignment]
        return out

    got = _run(rworld, go)
    pid = got.pop("pid")
    want = {"get_no_verb": 403, "put_no_verb": 403, "no_key": 422, "no_install": 404}
    for name, (status, detail) in got.items():
        assert status == want.get(name, 422 if name.startswith("scope_") else 404), (name, detail)
    assert _map_of(rworld, pid) is None and _role_audits(rworld, pid) == []


def test_r8_the_check_of_the_column_refuses_a_map_of_another_shape(rworld) -> None:
    pid = _run(rworld, lambda: _roles_app(rworld.a))
    for bad in ("[]", '"x"', "{}", json.dumps({"a": ["x" * 140_000]})):
        with pytest.raises(Exception, match="package_install_role_map"), \
                rworld.p.admin_engine.begin() as c:
            c.execute(text("UPDATE package_install SET role_map = CAST(:m AS jsonb) "
                           "WHERE app_id = CAST(:p AS uuid)"), {"m": bad, "p": pid})


# ── SHARE-1d: a subject that goes loses its roles ──────────────────────────

FOLK = {"clerk": [ANA_LOW, BEN], "reader": [ANA_LOW], "+editor": [ENG, OPS, ANA_LOW]}


@pytest.fixture
def gone(rworld, monkeypatch):
    """The same map in org A and in org B, and a call of a real admin writer as
    Owen, an owner of org A. The hops off Postgres are stubbed."""
    from gateway.routes.admin import _run_as, groups, members
    from gateway.routes.admin._common import get_member
    from gateway.routes.crm import questions

    async def nothing(*a: Any, **k: Any) -> int:
        return 0

    for module in (members, groups):
        monkeypatch.setattr(module, "record_admin_change", lambda *a, **k: None)
    monkeypatch.setattr(members, "mirror_membership_status", nothing)
    monkeypatch.setattr(members, "_mirror_removal_to_console", nothing)
    monkeypatch.setattr(questions, "forget_member_keys", nothing)
    monkeypatch.setattr(get_settings(), "package_host_orgs", "*")
    w = rworld
    with w.p.admin_engine.begin() as c:
        c.execute(text("INSERT INTO org_role (organization_id, slug, display_name, is_system, "
                       "rank) VALUES (CAST(:o AS uuid), 'owner', 'Owner', true, 0) "
                       "ON CONFLICT DO NOTHING"), {"o": w.a})
        c.execute(text("INSERT INTO user_role (user_id, role_id, organization_id) "
                       "SELECT u.id, r.id, u.organization_id FROM app_user u JOIN org_role r "
                       "ON r.organization_id = u.organization_id AND r.slug = 'owner' "
                       "WHERE u.email = :e"), {"e": OWEN})
        # An org deletes only an empty group.
        c.execute(text("DELETE FROM org_group_member WHERE group_id IN "
                       "(SELECT id FROM org_group WHERE slug = :s)"),
                  {"s": ENG.removeprefix("group:")})

    async def setup() -> None:
        w.pid = await _roles_app(w.a)
        assert (await _roles(w.a, OWEN, w.pid, {"scope": OPS, "role_map": FOLK}))[0] == 200
        assert (await _roles(w.a, OWEN, w.pid, {
            "scope": "private", "role_map": {"reader": [ANA_LOW]}}))[0] == 200
        w.other = await _roles_app(w.b, scope=EXT)
    _run(w, setup)
    with w.p.admin_engine.begin() as c:
        c.execute(text("UPDATE package_install SET role_map = CAST(:m AS jsonb) "
                       "WHERE app_id = CAST(:p AS uuid)"), {"m": json.dumps(FOLK), "p": w.other})

    async def act(name: str) -> None:
        owen = _user(w.a, OWEN, ("*",))
        token = bind_tenant(w.a)
        try:
            if name == "purge":
                async with tenant_session(w.a) as db:
                    await members.purge_member_rows(
                        db, w.a, await get_member(db, w.a, ANA), actor_email=OWEN)
            elif name == "delete":
                await members.remove_member(ANA, owen)
            elif name == "group":
                await groups.delete_group(ENG.removeprefix("group:"), owen)
            else:
                await members.update_member(ANA, members.MemberPatch(status=name), owen)
        finally:
            release_tenant(token)

    w.act, w.drop = act, _run_as.drop_app_roles
    return w


@pytest.mark.parametrize("how", ["purge", "delete", "removed"])
def test_r8_a_member_who_goes_leaves_each_map_of_that_org_only(gone, how: str) -> None:
    """Three doors. A role with no subject left goes, and an empty map is NULL.
    Mutation: drop the call of one door, and its case goes red."""
    _run(gone, lambda: gone.act(how))
    assert _map_of(gone, gone.pid) == {"clerk": [BEN], "+editor": sorted([ENG, OPS])}
    assert _map_of(gone, gone.pid, "private") is None
    assert _map_of(gone, gone.other) == FOLK
    rows = [r for r in _role_audits(gone, gone.pid) if r.get("reason") == "subject_removed"]
    assert sorted((r["scope"], r["was"], r["roles"]) for r in rows) == [
        (OPS, {"+editor": 3, "clerk": 2, "reader": 1}, {"+editor": 2, "clerk": 1}),
        ("private", {"reader": 1}, {})]
    assert "@" not in json.dumps(rows)


def test_r8_a_deleted_group_leaves_the_map_and_a_new_one_gets_no_role(gone) -> None:
    _run(gone, lambda: gone.act("group"))
    assert _map_of(gone, gone.pid) == {**FOLK, "+editor": sorted([OPS, ANA_LOW])}
    assert _map_of(gone, gone.other) == FOLK


def test_r8_a_deleted_group_clears_the_map_of_its_own_installs(gone) -> None:
    """``org`` in the map of an install at ``eng`` meant the members of ``eng``. A
    new group with that slug gets no role, and the other installs keep ``org``."""
    async def go() -> None:
        assert (await _install(gone.a, OWEN, gone.pid, ENG))[0] == 201
        for scope in (ENG, OPS):
            assert (await _roles(gone.a, OWEN, gone.pid, {
                "scope": scope, "role_map": {"+editor": ["org"]}}))[0] == 200
        await gone.act("group")
    _run(gone, go)
    with gone.p.admin_engine.connect() as c:
        left = dict(c.execute(text(
            "SELECT scope_subject, role_map FROM package_install WHERE app_id = "
            "CAST(:p AS uuid) AND scope_kind = 'group'"), {"p": gone.pid}).all())
    assert left == {ENG: None, OPS: {"+editor": ["org"]}}
    rows = [r for r in _role_audits(gone, gone.pid) if r.get("reason") == "subject_removed"]
    assert [(r["scope"], r["was"], r["roles"]) for r in rows] == [(ENG, {"+editor": 1}, {})]


def test_r8_a_suspend_and_a_rollback_keep_the_map(gone) -> None:
    class _Stop(Exception):
        pass

    async def go() -> None:
        await gone.act("suspended")
        with pytest.raises(_Stop):
            async with tenant_session(gone.a) as db:
                assert await gone.drop(db, subject=ANA, actor_email=OWEN) == 2
                assert await gone.drop(db, subject="org", actor_email=OWEN) == 0
                raise _Stop
    _run(gone, go)
    assert _map_of(gone, gone.pid) == {r: sorted(s) for r, s in FOLK.items()}
    assert len(_role_audits(gone, gone.pid)) == 2


@pytest.mark.parametrize("how", ["purge", "delete", "removed", "suspended"])
def test_r8_a_stale_save_brings_no_leaver_back(gone, how: str) -> None:
    """The text names the place in the map as the caller sent it. A suspended
    member stays valid, and a member of org B is no member here."""
    async def go() -> tuple[Any, Any]:
        await gone.act(how)
        stale = {"scope": OPS, "role_map": {"reader": ["org"], "clerk": [OPS, BEN, BEN, ANA]}}
        return (await _roles(gone.a, OWEN, gone.pid, stale),
                await _roles(gone.a, OWEN, gone.pid, {"scope": OPS, "role_map": {"clerk": [ZED]}}))

    (status, got), foreign = _run(gone, go)
    assert foreign[0] == 422 and foreign[1]["code"] == "not_a_member"
    if how == "suspended":
        assert status == 200 and got["role_map"]["clerk"] == sorted([ANA_LOW, BEN, OPS])
        return
    assert (status, got) == (422, {
        "code": "not_a_member", "place": {"role": "clerk", "position": 4},
        "message": "Entry 4 of the role `clerk` is a person who is not in your organization. "
                   "Remove that person, then save again."})
    assert _map_of(gone, gone.pid) == {"clerk": [BEN], "+editor": sorted([ENG, OPS])}


# ── SHARE-1f: a refusal names the place, and a gone group takes no map ─────


def test_r8_a_refused_map_names_the_role_and_the_position_and_no_address(rworld, capsys) -> None:
    """The dialog marks the entry from ``place``. The position counts what the caller
    sent. A role that is no role name, such as an address, never comes back, and no
    address goes to a log line."""
    ghost = f"ghost.{TAG}@nowhere.test"
    cases = {
        "leaver": {"reader": [ANA], "clerk": ["org", ANA, ANA, ghost]},
        "group": {"+editor": [OPS, "group:nobody"]},
        "shape": {"clerk": [ANA, "not a subject"]},
        "role": {ghost: [ANA, "not a subject"]},
        "unknown role": {ghost: [ANA]},
    }

    async def go() -> dict[str, Any]:
        pid = await _roles_app(rworld.a)
        capsys.readouterr()
        return {name: await _roles(rworld.a, OWEN, pid, {"scope": OPS, "role_map": m})
                for name, m in cases.items()}

    got = _run(rworld, go)
    logged = capsys.readouterr()
    assert {n: (s, d["code"], d.get("place")) for n, (s, d) in got.items()} == {
        "leaver": (422, "not_a_member", {"role": "clerk", "position": 4}),
        "group": (422, "unknown_group", {"role": "+editor", "position": 2}),
        "shape": (422, "bad_role_map", {"role": "clerk", "position": 2}),
        "role": (422, "bad_role_map", {"role": None, "position": 2}),
        "unknown role": (422, "unknown_role", None),
    }
    assert "@" not in json.dumps(got) and ghost not in logged.out + logged.err


def test_r8_an_old_save_gives_a_new_group_of_the_same_slug_no_role(gone) -> None:
    """The install at ``eng`` outlives its group. A screen from before the delete saves
    its map, and then a new ``eng`` starts with Cat in it. Mutation: drop the check of
    the scope group in ``set_role_map``, and Cat gets the role."""
    from gateway.package_host import resolve

    old = {"scope": ENG, "role_map": {"+editor": ["org"], "clerk": [CAT]}}

    async def go() -> dict[str, Any]:
        assert (await _install(gone.a, OWEN, gone.pid, ENG))[0] == 201
        assert (await _roles(gone.a, OWEN, gone.pid, old))[0] == 200
        await gone.act("group")
        out = {"save": await _roles(gone.a, OWEN, gone.pid, old),
               "clear": await _roles(gone.a, OWEN, gone.pid, {"scope": ENG, "role_map": None}),
               "other": await _roles(gone.a, OWEN, gone.pid, {
                   "scope": OPS, "role_map": {"clerk": [BEN]}})}
        with gone.p.admin_engine.begin() as c:
            c.execute(text(
                "WITH g AS (INSERT INTO org_group (organization_id, slug, display_name) "
                "VALUES (CAST(:o AS uuid), :s, :s) RETURNING id, organization_id) "
                "INSERT INTO org_group_member (group_id, user_id, organization_id) "
                "SELECT g.id, u.id, g.organization_id FROM g, app_user u WHERE u.email = :e"),
                {"o": gone.a, "s": ENG.removeprefix("group:"), "e": CAT})
        async with tenant_session(gone.a) as db:
            rows = await resolve.visible_installs(db, viewer=CAT)
        out["roles"] = [r.roles for r in rows if r.app_id == gone.pid]
        out["again"] = await _roles(gone.a, OWEN, gone.pid, old)
        return out

    got = _run(gone, go)
    status, detail = got["save"]
    assert (status, detail["code"]) == (422, "unknown_group") and "place" not in detail, detail
    assert "is gone" in detail["message"]
    assert got["clear"][0] == got["other"][0] == 200
    assert got["roles"] == [frozenset()]
    # The new group exists, so a new save takes the map.
    assert got["again"][0] == 200
