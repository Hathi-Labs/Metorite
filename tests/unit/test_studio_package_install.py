"""WS-PKG PKG-8b — the org and group install of a Studio app, with no database.

Spec: ``project-docs/specs/package_host.md`` §4 (PKG-Q6, the org wins),
§5.5, §6.1 and the PKG-8b row of §10. Decision: D180.3 (``studio:publish``
gates the share to others). Code: the route
``POST /studio/packages/{id}/install`` (``routes/studio/packages.py``
``install_package``), ``package_host/studio_app.py`` (``install_scope`` and
``keep_scope_install``), ``package_host/store.py`` (``group_exists`` and
``OVERLAP``) and ``studio/packages_store.py`` (``lock_for_install``). The R8
twin is ``tests/unit/test_studio_package_install_r8.py``.

The checks here:

1. The scope of the body is ``org`` or ``group:<slug>``, in any case. Each
   other value is a 422, and the route reads nothing. ``version`` is a whole
   number from 1, or absent.
2. The two switches answer 404 and open no session.
3. Who installs (D180.3, §6.1): each scope needs ``studio:publish``, and the
   check fails closed. A group install also needs a group of that name in
   the bound org. A member of the group is not enough, and a holder of the
   verb need not be a member. A refusal is 403, and the route locks nothing
   and writes nothing.
4. The order of one session: the group check, the row lock, the live
   version, the install, then the audit row. A draft with no live version is
   409 ``not_published``. A body that names another version is 409
   ``version_changed``, and nothing is written.
5. A new install is 201, and a move is 200. A store refusal is its
   ``detail_for`` of the member. The audit row names who, the scope and the
   version.
6. The lock statement is ``FOR KEY SHARE`` on a live package of the member
   in the bound org. ``group_exists`` reads the group list of the bound org,
   and reads nothing for a value that is not a group.
7. The R8 twin is in the ``--must-run`` lists of both workflows.
8. WS-STU J6b-1, the consent. A first install and a move that widens need
   the ``consent_hash`` of the live consent. A missing or another hash is
   409 ``consent_changed`` before the approval ask, and nothing is written.
   A move that adds nothing needs no hash. The audit row holds the hash.
   ``GET .../install/consent`` keeps the checks of the install.

**R7.** The build report of task 1963 holds the result of each mutation.
M1: drop the ``studio:publish`` check of a group install. Check 3 goes red.
M2: drop the group check. Check 3 goes red. M3: skip the lock call. Check 4
goes red. M4: drop the version check. Check 4 goes red.
"""

from __future__ import annotations

import ast
import asyncio
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from tests.unit import _r8_lists as r8_lists

pytest.importorskip("sqlalchemy")

from acb_auth import UserContext, UserRole, build_access, get_current_user
from acb_common import get_settings
from acb_common.db import TenantUnbound
from acb_common.studio_consent import consent, consent_hash, widens
from fastapi import FastAPI
from fastapi.testclient import TestClient
from gateway.package_host import store as host_store
from gateway.package_host import studio_app
from gateway.routes.studio import actions, packages
from gateway.studio import objects_store
from gateway.studio import packages_store as store

ROOT = Path(__file__).resolve().parents[2]
ORG = str(uuid.uuid4())
OWEN = "owen@pkg8b.test"
BEN = "ben@pkg8b.test"
PID = str(uuid.uuid4())
STUDIO = ["feature:studio"]
PUBLISHER = ["feature:studio", "studio:publish"]
NOT_FOUND = {"detail": "Not found"}
#: The live manifest of the fake world, and the hash of its consent (J6b-1).
LIVE = {"name": "Visits"}
WIDER = {"name": "Visits", "actions": [{"id": "drop", "uses": "object:visit.delete"}]}
HASH = consent_hash(LIVE)


# ── The fake world ─────────────────────────────────────────────────────────


class _World:
    """The calls that the route makes, in order. ``live`` is the live version
    of the package, ``groups`` are the groups of the org, ``moved`` makes
    ``keep_scope_install`` answer a move, and ``refuse`` is a store refusal
    that it raises. ``audits`` holds each audit row."""

    def __init__(self) -> None:
        self.calls: list[str] = []
        self.sessions = 0
        self.owned = True
        self.live: int | None = 3
        self.groups: set[str] = {"group:ops"}
        self.moved = False
        self.refuse: host_store.InstallError | None = None
        self.audits: list[dict[str, Any]] = []
        #: J2b-1: the review state of the live version, and the pause.
        self.review = "approved"
        self.paused = False
        #: J6b-1: the version of the install at the scope (None: no install),
        #: the manifest of each version, and the run_as of the install.
        self.installed: int | None = None
        self.manifests: dict[int, dict[str, Any]] = {}
        self.run_as: str | None = None
        #: STU-CF-1a: the files hash of the live version, and the self move:
        #: a version, a refusal to raise, ``"closed"`` for a tool version, or
        #: ``"kept"`` for a version that was approved already under the lock.
        self.files_sha: str | None = None
        self.self_answer: Any = "approved"
        self.self_calls: list[dict[str, Any]] = []


async def _no_objects(db: Any, package_id: str) -> list[Any]:
    return []  # no field has a level


def _self_fakes(w: _World, monkeypatch: pytest.MonkeyPatch) -> None:
    """STU-CF-1a: the files hash read of the consent, and the self move."""

    async def version_files_sha256(db: Any, member: str, pid: str, version: int) -> Any:
        w.calls.append(f"files_sha:{version}")
        return w.files_sha

    async def self_approve_for_org(db: Any, member: str, pid: str, version: int,
                                   **kw: Any) -> Any:
        w.calls.append(f"self:{version}")
        w.self_calls.append({"member": member, "pid": pid, "version": version, **kw})
        if w.self_answer == "closed":
            raise store.SelfApproveClosed(pid)
        if isinstance(w.self_answer, Exception):
            raise w.self_answer
        if w.self_answer is None:
            return None
        w.review = "approved"
        return store.SelfApproval(version=store.PackageVersion(
            package_id=pid, version=version, manifest=None, bundle_sha256="0",
            release_notes="", published_by=member, published_at=None,
            review_status="approved"), moved=w.self_answer != "kept")

    monkeypatch.setattr(store, "version_files_sha256", version_files_sha256)
    monkeypatch.setattr(store, "self_approve_for_org", self_approve_for_org)


async def _no_levels(_db: Any, _member: str, _pid: str, _version: int) -> dict[str, Any]:
    """No app of this file has a level. ``test_studio_package_routes_r8.py`` reads the real ones."""
    return {}


@pytest.fixture
def world(monkeypatch: pytest.MonkeyPatch) -> _World:
    w = _World()

    @asynccontextmanager
    async def session() -> Any:
        w.sessions += 1
        yield object()

    async def get_package(db: Any, member: str, pid: str, **_: Any) -> Any:
        w.calls.append("owner")
        if not (w.owned and member == OWEN and pid == PID):
            return None
        return SimpleNamespace(live_version=w.live)

    async def group_exists(db: Any, *, group: str) -> bool:
        w.calls.append(f"group_exists:{group}")
        return group in w.groups

    async def lock_for_install(db: Any, member: str, pid: str) -> Any:
        w.calls.append("lock")
        return store.InstallTarget(package_id=pid, live_version=w.live, paused=w.paused)

    async def get_version(db: Any, member: str, pid: str, version: int) -> Any:
        w.calls.append(f"version:{version}")
        return store.PackageVersion(
            package_id=pid, version=version, manifest=w.manifests.get(version, LIVE),
            bundle_sha256="0", release_notes="", published_by=member, published_at=None,
            review_status=w.review)

    async def install_at_scope(db: Any, *, app_id: str, scope_kind: str,
                               scope_subject: str, lock: bool = True) -> Any:
        # The read before the lock (SHARE-2c-2c) writes nothing and decides nothing.
        w.calls += ["at_scope"] * lock
        if w.installed is None:
            return None
        return host_store.Install(
            id="install-1", app_id=app_id, version=w.installed, scope_kind=scope_kind,
            scope_subject=scope_subject, installed_by=OWEN, ends_at=None, contributions=())

    async def read_run_as(db: Any, *, install_id: str) -> Any:
        w.calls.append("run_as")
        return host_store.RunAs(install_id=install_id, app_id=PID, run_as=w.run_as,
                                state="active")

    async def request_org_approval(db: Any, member: str, pid: str, version: int, *,
                                   code_approval: bool = False, code_screens: bool = False) -> Any:
        assert code_approval is False
        w.calls.append(f"ask:{version}")
        if w.review in ("approved", "rejected"):
            raise store.ApprovalConflict("decided", w.review)
        w.review = "pending"
        return store.PackageVersion(
            package_id=pid, version=version, manifest=None, bundle_sha256="0",
            release_notes="", published_by=member, published_at=None, review_status="pending")

    async def keep(db: Any, **kw: Any) -> tuple[host_store.Install, bool]:
        w.calls.append(f"keep:{kw['scope_kind']}:{kw['scope_subject']}:{kw['version']}")
        if w.refuse is not None:
            raise w.refuse
        made = host_store.Install(
            id="install-1", app_id=kw["app_id"], version=kw["version"],
            scope_kind=kw["scope_kind"], scope_subject=kw["scope_subject"],
            installed_by=kw["member"], ends_at=None, contributions=())
        return made, not w.moved

    async def audit_in(db: Any, **kw: Any) -> None:
        w.calls.append("audit")
        w.audits.append(kw)

    monkeypatch.setattr(packages, "_tenant_session", session)
    monkeypatch.setattr(objects_store, "list_objects", _no_objects)
    monkeypatch.setattr(packages, "record_app_audit_in", audit_in)
    monkeypatch.setattr(store, "get_package", get_package)
    monkeypatch.setattr(store, "lock_for_install", lock_for_install)
    monkeypatch.setattr(store, "get_version", get_version)
    monkeypatch.setattr(store, "request_org_approval", request_org_approval)
    _self_fakes(w, monkeypatch)
    monkeypatch.setattr(host_store, "group_exists", group_exists)
    monkeypatch.setattr(host_store, "install_at_scope", install_at_scope)
    monkeypatch.setattr(store, "declared_levels", _no_levels)
    monkeypatch.setattr(host_store, "read_run_as", read_run_as)
    monkeypatch.setattr(studio_app, "keep_scope_install", keep)
    monkeypatch.setattr(get_settings(), "studio_orgs", "*")
    monkeypatch.setattr(get_settings(), "package_host_orgs", "*")
    return w


def _client(grants: list[str], email: str = OWEN) -> TestClient:
    app = FastAPI()
    app.include_router(actions.router)
    app.dependency_overrides[get_current_user] = lambda: UserContext(
        email=email, role=UserRole.EMPLOYEE, organization_id=ORG, access=build_access(grants))
    return TestClient(app)


def _install(grants: list[str], body: Any, email: str = OWEN, pid: str = PID,
             agree: bool = True) -> Any:
    """POST the install. With *agree*, a dict body takes the hash of the live
    consent when it holds none, as a client that read the GET sends."""
    if agree and isinstance(body, dict) and "consent_hash" not in body:
        body = {**body, "consent_hash": HASH}
    return _client(grants, email).post(f"/studio/packages/{pid}/install", json=body)


def _handler() -> ast.AsyncFunctionDef:
    tree = ast.parse(Path(packages.__file__).read_text(encoding="utf-8"))
    return next(n for n in ast.walk(tree)
                if isinstance(n, ast.AsyncFunctionDef) and n.name == "install_package")


# ── 1. The scope and the version ───────────────────────────────────────────


@pytest.mark.parametrize(("raw", "want"), [
    ("org", ("org", "org")),
    (" org ", ("org", "org")),
    ("Org", ("org", "org")),
    ("ORG", ("org", "org")),
    ("group:Ops", ("group", "group:ops")),
    ("group: ops ", ("group", "group:ops")),
    ("GROUP:ops", ("group", "group:ops")),
    ("Group:OPS", ("group", "group:ops")),
])
def test_the_scope_is_org_or_a_group_in_any_case(raw: str, want: tuple[str, str]) -> None:
    """The case of each form folds the same way: ``Org`` and ``GROUP:Ops``
    both pass, as a slug is lower case."""
    assert studio_app.install_scope(raw) == want


@pytest.mark.parametrize("raw", [
    None, 7, "", "  ", "private", "ana@x.test", "Ana@X.test", "group:", "agent:x",
    "group:a\x00b", "group:\ud800", "group:" + "x" * 400, ["org"]])
def test_each_other_scope_is_refused(raw: Any) -> None:
    with pytest.raises(host_store.ScopeRefused) as exc:
        studio_app.install_scope(raw)
    assert exc.value.code == "bad_scope" and exc.value.status == 422


@pytest.mark.parametrize("body", [{}, {"scope": "me@pkg8b.test"}, {"scope": None},
                                  {"scope": "private"}])
def test_a_bad_scope_is_422_and_locks_nothing(world: _World, body: dict[str, Any]) -> None:
    r = _install(PUBLISHER, body)
    assert r.status_code == 422, r.text
    assert r.json()["detail"]["code"] == "bad_scope"
    assert world.calls == ["owner"]


@pytest.mark.parametrize("version", [0, -1, True, "3", 3.0, 2**31, [3]])
def test_a_bad_version_is_422_and_locks_nothing(world: _World, version: Any) -> None:
    r = _install(PUBLISHER, {"scope": "org", "version": version})
    assert r.status_code == 422, r.text
    assert r.json()["detail"]["errors"][0]["path"] == "$.version"
    assert world.calls == ["owner"]


def test_a_body_that_is_not_a_json_object_is_422(world: _World) -> None:
    r = _client(PUBLISHER).post(f"/studio/packages/{PID}/install", content=b"[1]",
                                headers={"content-type": "application/json"})
    assert r.status_code == 422
    assert world.calls == ["owner"]


# ── 2. The switches ────────────────────────────────────────────────────────


@pytest.mark.parametrize("off", ["studio_orgs", "package_host_orgs"])
def test_each_switch_off_is_404_and_opens_no_session(
    world: _World, monkeypatch: pytest.MonkeyPatch, off: str,
) -> None:
    monkeypatch.setattr(get_settings(), off, "")
    r = _client(PUBLISHER).post(f"/studio/packages/{PID}/install", content=b"{not json",
                                headers={"content-type": "application/json"})
    assert (r.status_code, r.json()) == (404, NOT_FOUND)
    assert world.sessions == 0 and world.calls == []


def test_the_switches_come_first_in_the_handler() -> None:
    body = _handler().body[1:]  # the docstring
    tests = [ast.unparse(s.test) for s in body[:2] if isinstance(s, ast.If)]
    assert tests == ["not flags.studio_allowed(user.organization_id)",
                     "not package_host_allowed(user.organization_id)"]


def test_a_package_of_another_member_is_404_before_the_body_is_read(world: _World) -> None:
    world.owned = False
    r = _install(PUBLISHER, {"scope": "nope"})
    assert (r.status_code, r.json()) == (404, NOT_FOUND)
    assert world.calls == ["owner"]


# ── 3. Who installs (D180.3, §6.1) ─────────────────────────────────────────


@pytest.mark.parametrize("scope", ["org", "group:ops"])
def test_each_scope_needs_the_share_verb(world: _World, scope: str) -> None:
    """D180.3: ``studio:publish`` gates the share to others, for the org and
    for a group. A member of the group with ``feature:studio`` only gets 403,
    and the route reads no group and locks nothing."""
    r = _install(STUDIO, {"scope": scope})
    assert r.status_code == 403, r.text
    assert r.json()["detail"] == {"code": "forbidden", "message": packages.NO_SHARE_RIGHT}
    assert world.calls == ["owner"]
    assert world.sessions == 1     # the owner read only
    assert world.audits == []


def test_a_group_that_does_not_exist_is_403(world: _World) -> None:
    r = _install(PUBLISHER, {"scope": "group:eng"})
    assert r.status_code == 403, r.text
    assert r.json()["detail"] == {"code": "unknown_group", "message": packages.NO_SUCH_GROUP}
    assert world.calls == ["owner", "group_exists:group:eng"]


def test_a_holder_of_the_verb_installs_for_a_group(world: _World) -> None:
    """The route never asks whether the caller is a member of the group. An
    owner or an admin installs for a group that they are not in."""
    r = _install(PUBLISHER, {"scope": "Group:OPS"})
    assert r.status_code == 201, r.text
    assert world.calls == ["owner", "group_exists:group:ops", "lock", "version:3",
                           "at_scope", "keep:group:group:ops:3", "audit"]
    source = ast.unparse(_handler())
    assert "in_group" not in source and "my_groups" not in source


def test_an_org_install_reads_no_group(world: _World) -> None:
    r = _install(PUBLISHER, {"scope": "org"})
    assert r.status_code == 201, r.text
    assert world.calls == ["owner", "lock", "version:3", "at_scope", "keep:org:org:3",
                           "audit"]


# ── 4. One session, in order ───────────────────────────────────────────────


def test_a_draft_with_no_live_version_is_409_and_installs_nothing(world: _World) -> None:
    world.live = None
    r = _install(PUBLISHER, {"scope": "org"})
    assert r.status_code == 409
    assert r.json()["detail"] == {"code": "not_published", "message": packages.NOT_LIVE}
    assert world.calls == ["owner", "lock"]


def test_another_version_than_the_live_one_is_409_and_installs_nothing(world: _World) -> None:
    """The ``based_on`` idiom of STU-G1c: the caller approves one version. A
    publish between the read and the call moves the live version, and the
    route then writes nothing."""
    r = _install(PUBLISHER, {"scope": "org", "version": 2})
    assert r.status_code == 409, r.text
    assert r.json()["detail"] == {"code": "version_changed", "message": packages.LIVE_MOVED,
                                  "live_version": 3}
    assert world.calls == ["owner", "lock"]
    ok = _install(PUBLISHER, {"scope": "org", "version": 3})
    assert ok.status_code == 201, ok.text


def test_the_lock_comes_before_the_install_in_the_source() -> None:
    """``lock_for_install`` runs in the session of the install, before
    ``keep_scope_install``: the lock order of §5.5. The audit row follows the
    install in the same session."""
    lines = {ast.unparse(c.func): c.lineno for c in ast.walk(_handler())
             if isinstance(c, ast.Call)}
    assert lines["host_store.group_exists"] < lines["store.lock_for_install"]
    assert lines["store.lock_for_install"] < lines["store.get_version"]
    assert lines["store.get_version"] < lines["studio_app.keep_scope_install"]
    assert lines["studio_app.keep_scope_install"] < lines["record_app_audit_in"]


# ── 5. The answers and the audit ───────────────────────────────────────────


def test_a_new_install_is_201_and_a_move_is_200(world: _World) -> None:
    first = _install(PUBLISHER, {"scope": "org"})
    assert first.status_code == 201
    assert first.json() == {"created": True, "install": {
        "id": "install-1", "app_id": PID, "version": 3, "scope_kind": "org",
        "scope_subject": "org"}}
    world.moved, world.installed = True, 3
    again = _install(PUBLISHER, {"scope": "org"})
    assert again.status_code == 200
    assert again.json()["created"] is False
    assert [a["detail"]["created"] for a in world.audits] == [True, False]


def test_the_audit_row_names_who_the_scope_and_the_version(world: _World) -> None:
    assert _install(PUBLISHER, {"scope": "group:ops"}).status_code == 201
    [row] = world.audits
    assert row == {"app_id": PID, "user_email": OWEN, "kind": "action", "app_version": 3,
                   "detail": {"op": "package.install", "scope_kind": "group",
                              "scope": "group:ops", "version": 3, "created": True,
                              "consent_hash": HASH}}


def test_a_store_refusal_is_its_detail_for_the_member(world: _World) -> None:
    """Ben's private install holds the key. The answer for Owen names a
    private install, and never Ben, his app or his install."""
    secret_app = str(uuid.uuid4())
    world.refuse = host_store.ClaimTaken("nav", f"/apps/{PID}", host_store.Holder(
        source="private", package=secret_app, install_id="install-9", scope_subject=BEN))
    r = _install(PUBLISHER, {"scope": "org"})
    assert r.status_code == 409
    assert r.json()["detail"]["holder"] == {"source": "private"}
    for secret in (BEN, secret_app, "install-9"):
        assert secret not in r.text
    assert world.audits == []


# ── 5b. The org branch of J2b-1 (path A) ───────────────────────────────────


@pytest.mark.parametrize("review", ["auto", "pending"])
def test_an_org_install_without_an_approval_asks_and_installs_nothing(
    world: _World, review: str,
) -> None:
    """Path A (owner, 2026-11-13): the org install needs the live version
    approved. Else the route asks for the approval: 202, no install and no
    install audit row. The store writes the review audit row itself."""
    world.review = review
    r = _install(PUBLISHER, {"scope": "org"})
    assert r.status_code == 202, r.text
    assert r.json() == {"install": None, "created": False, "review_status": "pending",
                        "version": 3}
    assert world.calls == ["owner", "lock", "version:3", "at_scope", "ask:3"]
    assert world.audits == []


def test_a_rejected_live_version_is_409_and_installs_nothing(world: _World) -> None:
    world.review = "rejected"
    r = _install(PUBLISHER, {"scope": "org"})
    assert r.status_code == 409, r.text
    assert r.json()["detail"]["code"] == "review_conflict"
    assert r.json()["detail"]["review_status"] == "rejected"
    assert world.calls == ["owner", "lock", "version:3", "at_scope", "ask:3"]
    assert world.audits == []


@pytest.mark.parametrize("review", ["approved", "auto"])
def test_a_paused_package_is_423_for_an_org_install(world: _World, review: str) -> None:
    """An approval survives a pause, and the org install still refuses the
    paused package, with the code of the door of J3a. It asks for nothing."""
    world.review, world.paused = review, True
    r = _install(PUBLISHER, {"scope": "org"})
    assert r.status_code == 423, r.text
    assert r.json()["detail"] == {"code": "package_paused", "message": packages.PAUSED_TEXT}
    assert world.calls == ["owner", "lock", "version:3", "at_scope"]
    assert world.audits == []


def test_a_group_install_reads_no_review(world: _World) -> None:
    """The group branch does not change in J2b-1."""
    world.review = "auto"
    r = _install(PUBLISHER, {"scope": "group:ops"})
    assert r.status_code == 201, r.text
    assert "ask:3" not in world.calls


def test_the_lock_reads_the_pause() -> None:
    assert "paused_at IS NOT NULL" in store._INSTALL_LOCK_SQL


# ── 6. The statements ──────────────────────────────────────────────────────


def test_the_lock_is_key_share_on_a_live_package_of_the_member() -> None:
    """SBX-6c reads the live version in a second statement, so the lock
    reads ``apps`` only and joins nothing (the race of the SBX-6c review)."""
    sql = store._INSTALL_LOCK_SQL
    assert sql.endswith("FOR KEY SHARE"), sql
    assert "JOIN" not in sql.upper() and "app_versions" not in sql
    for part in (f"organization_id = {store._BOUND_ORG}", "format = 'manifest'",
                 "owner_email = :m", "id = CAST(:id AS uuid)", "status <> 'archived'"):
        assert part in sql, part
    state = store._LIVE_STATE_SQL
    for part in (f"v.organization_id = {store._BOUND_ORG}", "v.app_id = CAST(:id AS uuid)",
                 "v.version = :v"):
        assert part in state, part


class _NoDb:
    async def execute(self, *_a: Any, **_k: Any) -> Any:
        raise AssertionError("group_exists read the database")


@pytest.mark.parametrize("group", [
    "org", "ben@pkg8b.test", "", "group:", "group:a\x00b", "group:" + "x" * 400])
def test_group_exists_reads_nothing_for_a_value_that_is_not_a_group(group: str) -> None:
    assert asyncio.run(host_store.group_exists(_NoDb(), group=group)) is False


class _OrgDb:
    """Answers the read of the bound org only."""

    def __init__(self, org: str | None) -> None:
        self.org = org

    async def execute(self, stmt: Any, params: Any = None) -> Any:
        assert str(stmt) == host_store._ORG_SQL, str(stmt)
        row = (self.org, "read committed")
        return SimpleNamespace(first=lambda: row)


def test_group_exists_reads_the_group_list_of_the_bound_org(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The one group list of the grant routes, with the bound org and never
    an org of the request. A slug matches in any case."""
    seen: list[str] = []

    async def org_groups(db: Any, organization_id: Any) -> list[dict[str, str]]:
        seen.append(str(organization_id))
        return [{"slug": "Ops", "display_name": "Ops"}]

    monkeypatch.setattr(host_store, "org_groups", org_groups)
    assert asyncio.run(host_store.group_exists(_OrgDb(ORG), group="group:OPS")) is True
    assert asyncio.run(host_store.group_exists(_OrgDb(ORG), group="group:eng")) is False
    assert seen == [ORG, ORG]
    with pytest.raises(TenantUnbound):
        asyncio.run(host_store.group_exists(_OrgDb(None), group="group:ops"))


def test_keep_scope_install_moves_first_and_writes_only_when_nothing_moved(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[str] = []
    moved: list[host_store.Install | None] = [None]

    async def set_version(db: Any, **kw: Any) -> host_store.Install | None:
        calls.append(f"set_version:{kw['scope_kind']}:{kw['scope_subject']}:{kw['version']}")
        return moved[0]

    async def install(db: Any, **kw: Any) -> host_store.Install:
        calls.append(f"install:{kw['scope_kind']}:{kw['installed_by']}:{kw['ends_at']}")
        return host_store.Install(
            id="new", app_id=kw["app_id"], version=kw["version"], scope_kind=kw["scope_kind"],
            scope_subject=kw["scope_subject"], installed_by=kw["installed_by"], ends_at=None,
            contributions=tuple(kw["contributions"]))

    monkeypatch.setattr(host_store, "set_version", set_version)
    monkeypatch.setattr(host_store, "install", install)

    def keep() -> tuple[host_store.Install, bool]:
        return asyncio.run(studio_app.keep_scope_install(
            object(), app_id=PID, version=2, scope_kind="org", scope_subject="org",
            member=OWEN, manifest={"name": "Visits"}))

    made, created = keep()
    assert created is True and made.contributions == tuple(studio_app.claims_of(
        PID, {"name": "Visits"}))
    assert calls == ["set_version:org:org:2", f"install:org:{OWEN}:None"]
    calls.clear()
    moved[0] = made
    assert keep() == (made, False)
    assert calls == ["set_version:org:org:2"]
    with pytest.raises(host_store.ScopeRefused):
        asyncio.run(studio_app.keep_scope_install(
            object(), app_id=PID, version=2, scope_kind="private", scope_subject=OWEN,
            member=OWEN, manifest={}))


def test_set_version_checks_the_overlap_of_new_keys_only() -> None:
    """PKG-8b fix round 1: a kept key stays its own. The source reads the
    keys that the install holds, and passes only the other claims to
    ``_check_held``. Each claim still meets ``_check_system``. The R8 twin
    holds the behaviour."""
    import inspect

    src = inspect.getsource(host_store.set_version)
    assert "_KEPT_KEYS_SQL" in src
    assert "_check_system(wanted)" in src
    assert "not in kept" in src
    sql = host_store._KEPT_KEYS_SQL
    assert f"organization_id = {host_store._BOUND_ORG}" in sql
    assert "install_id = CAST(:install AS uuid)" in sql


# ── 8. The consent (WS-STU J6b-1) ──────────────────────────────────────────


@pytest.mark.parametrize("scope", ["org", "group:ops"])
def test_a_first_install_with_no_hash_is_409_and_writes_nothing(
    world: _World, scope: str,
) -> None:
    """A first install needs the consent hash. The 409 comes before the
    approval ask, so the store asks for nothing and the route writes no
    audit row."""
    world.review = "auto"
    r = _install(PUBLISHER, {"scope": scope}, agree=False)
    assert r.status_code == 409, r.text
    assert r.json()["detail"] == {"code": "consent_changed", "message": packages.CONSENT_MOVED,
                                  "widens": None, "installed_version": None}
    assert world.calls[-1] == "at_scope"
    assert world.audits == []


def test_another_hash_is_409_even_on_a_move_that_adds_nothing(world: _World) -> None:
    world.installed, world.moved = 3, True
    r = _install(PUBLISHER, {"scope": "org", "consent_hash": "0" * 64})
    assert r.status_code == 409, r.text
    assert r.json()["detail"]["code"] == "consent_changed"
    assert r.json()["detail"]["widens"] == []
    assert world.audits == []


def test_a_move_that_widens_needs_the_hash(world: _World) -> None:
    """The install holds version 2, and the live version 3 adds a delete.
    With no hash the move is 409 with the lines. With the hash it is 200."""
    world.installed, world.moved = 2, True
    world.manifests = {3: WIDER}
    lines = widens(LIVE, WIDER)
    assert lines
    r = _install(PUBLISHER, {"scope": "org"}, agree=False)
    assert r.status_code == 409, r.text
    assert r.json()["detail"]["widens"] == lines
    assert r.json()["detail"]["installed_version"] == 2
    assert "keep:org:org:3" not in world.calls and world.audits == []
    ok = _install(PUBLISHER, {"scope": "org", "consent_hash": consent_hash(WIDER).upper()})
    assert ok.status_code == 200, ok.text
    assert world.audits[-1]["detail"]["consent_hash"] == consent_hash(WIDER)


def test_a_move_that_adds_nothing_needs_no_hash(world: _World) -> None:
    world.installed, world.moved = 2, True
    r = _install(PUBLISHER, {"scope": "group:ops"}, agree=False)
    assert r.status_code == 200, r.text
    assert world.audits[-1]["detail"]["consent_hash"] == HASH


@pytest.mark.parametrize("bad", ["", "abc", "g" * 64, 7, ["x"], True])
def test_a_bad_consent_hash_is_422_and_locks_nothing(world: _World, bad: Any) -> None:
    r = _install(PUBLISHER, {"scope": "org", "consent_hash": bad})
    assert r.status_code == 422, r.text
    assert r.json()["detail"]["errors"][0]["path"] == "$.consent_hash"
    assert world.calls == ["owner"]


def test_the_consent_check_comes_before_the_approval_ask_in_the_source() -> None:
    lines = {ast.unparse(c.func): c.lineno for c in ast.walk(_handler())
             if isinstance(c, ast.Call)}
    assert lines["store.get_version"] < lines["_check_consent"] < lines["_org_gate"]


def _consent(grants: list[str], scope: str | None = "org", email: str = OWEN) -> Any:
    url = f"/studio/packages/{PID}/install/consent"
    return _client(grants, email).get(url, params={} if scope is None else {"scope": scope})


def test_the_consent_read_answers_the_consent_the_hash_and_the_run_as(world: _World) -> None:
    world.installed, world.run_as = 2, "sam@pkg8b.test"
    world.manifests = {3: WIDER}
    r = _consent(PUBLISHER)
    assert r.status_code == 200, r.text
    assert r.json() == {
        "scope_kind": "org", "scope": "org", "version": 3, "installed_version": 2,
        "consent": consent(WIDER, run_as="sam@pkg8b.test"),
        "consent_hash": consent_hash(WIDER), "widens": widens(LIVE, WIDER),
        "files_sha256": None, "apps": {}, "copy_blocked": []}
    assert world.audits == []


def test_the_consent_read_answers_the_files_hash_of_the_live_version(world: _World) -> None:
    """STU-CF-1a: the owner reads the hash that the install sends back."""
    world.files_sha = "c" * 64
    r = _consent(PUBLISHER)
    assert r.status_code == 200, r.text
    assert r.json()["files_sha256"] == "c" * 64
    assert "files_sha:3" in world.calls and world.audits == []


def test_the_consent_read_of_a_first_install_has_no_widens(world: _World) -> None:
    r = _consent(PUBLISHER, "Group:Ops")
    assert r.status_code == 200, r.text
    got = r.json()
    assert (got["installed_version"], got["widens"], got["consent"]["run_as"]) == (
        None, None, None)
    assert got["consent_hash"] == HASH
    assert world.calls == ["owner", "group_exists:group:ops", "owner", "version:3",
                           "files_sha:3", "at_scope"]


@pytest.mark.parametrize("off", ["studio_orgs", "package_host_orgs"])
def test_the_consent_read_switch_off_is_404_and_opens_no_session(
    world: _World, monkeypatch: pytest.MonkeyPatch, off: str,
) -> None:
    monkeypatch.setattr(get_settings(), off, "")
    r = _consent(PUBLISHER)
    assert (r.status_code, r.json()) == (404, NOT_FOUND)
    assert world.sessions == 0


def test_the_consent_read_keeps_the_checks_of_the_install(world: _World) -> None:
    assert _consent(STUDIO).json()["detail"] == {"code": "forbidden",
                                                 "message": packages.NO_SHARE_RIGHT}
    assert _consent(PUBLISHER, "group:eng").json()["detail"]["code"] == "unknown_group"
    assert _consent(PUBLISHER, None).json()["detail"]["code"] == "bad_scope"
    assert _consent(PUBLISHER, "ben@pkg8b.test").status_code == 422
    world.owned = False
    assert _consent(PUBLISHER).status_code == 404
    world.owned, world.live = True, None
    assert _consent(PUBLISHER).json()["detail"]["code"] == "not_published"
    assert world.audits == []


# ── 7. The R8 twin runs in CI ──────────────────────────────────────────────


def test_the_r8_twin_is_in_the_must_run_list() -> None:
    must_run = r8_lists.must_run()
    assert "tests/unit/test_studio_package_install_r8.py" in must_run
