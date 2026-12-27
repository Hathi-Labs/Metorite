"""WS-STU B6a — the reads of a run with no viewer, with no database.

Spec: ``project-docs/specs/ai_studio.md`` §14 B6 and B6a, §19.2 and §19.10
row 10, and ``package_host.md`` §5.1. Code: ``package_host/store.py``
(``run_as_member``, ``set_run_as``, ``read_run_as``),
``resolve.install_seen_by``, the route ``PUT
/studio/packages/{id}/install/run-as`` (``routes/studio/packages.py``
``set_install_run_as``) and ``invoke.run_as_read``. The R8 twin is
``tests/unit/test_studio_run_as_r8.py``.

The checks here:

1. The store: one shape check of the address, each check before the first
   statement, the org lock before the row lock, and the row lock before the
   UPDATE. Each statement names the bound org.
2. The route: the two switches (404, no session), the owner read before the
   body parse, the scope and the address (422), ``studio:publish`` (403),
   then the member (one 422 for each miss). The change and its audit row run
   in one session, in that order. A clear asks no member check. STU-B6c-1:
   the route checks the member again after ``install_at_scope`` takes the
   org lock, and a purge always takes that lock before its first read.
3. The run: no org, a switch that is off, a bad id or a bad action read
   nothing. The install names the member, never the caller. A refusal that
   reaches the install writes its row. Only the object get and list run. The
   whole run has no person present. The row names ``system:package:<id>``.
4. The fences: the run never reads the draft or the widest install, and the
   R8 twin is in both ``--must-run`` lists.

**R7.** The two mutations of the R8 twin also turn this suite red: M1 (skip
``may_run_as``) fails ``test_a_member_who_lost_access_is_refused_with_a_row``,
and M2 (the draft of the owner) fails ``test_the_run_never_reads_the_draft``.
``test_each_read_takes_the_viewer_of_the_member_of_the_install`` fences the
viewer of C8a: each read gets ``Viewer`` of the member of the install, never
a body value. M5 (the read takes ``body["viewer"]`` when the body names one)
turns both cases red (2 failed of 64, run on 2026-11-13). M3 of the twin (the
viewer of the owner) turns it red too, because the fake session runs no SQL.
M4 (every role of the manifest) needs the twin.
"""

from __future__ import annotations

import ast
import asyncio
import inspect
import uuid
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from tests.unit import _r8_lists as r8_lists

pytest.importorskip("sqlalchemy")

from acb_auth import UserContext, UserRole, build_access, get_current_user
from acb_common import get_settings
from acb_common.no_person import no_person_present
from acb_common.studio_access import Viewer
from fastapi import FastAPI
from fastapi.testclient import TestClient
from gateway.package_host import resolve
from gateway.package_host import store as host_store
from gateway.package_host.store import InstallError, InstallNotFound, ScopeRefused
from gateway.routes.studio import actions, invoke, packages
from gateway.studio import packages_store

_ROOT = Path(__file__).resolve().parents[2]
ORG = "00000000-0000-0000-0000-00000000b6a0"
OTHER_ORG = "00000000-0000-0000-0000-00000000b6a1"
OWEN = "owen@b6a.test"
MIA = "mia@b6a.test"
PID = str(uuid.uuid4())
INSTALL = str(uuid.uuid4())
STUDIO = ["feature:studio"]
PUBLISHER = ["feature:studio", "studio:publish"]


def _run(coro: Any) -> Any:
    return asyncio.run(coro)


# ── 1. The store ───────────────────────────────────────────────────────────


class _Result:
    def __init__(self, row: tuple[Any, ...] | None) -> None:
        self._row = row

    def first(self) -> Any:
        return self._row


class _FakeDb:
    """Records each statement. Answers the bound org and the isolation level,
    and the row of the install when *found*."""

    def __init__(self, found: bool = True, old: str | None = None,
                 consented_at: datetime | None = None) -> None:
        self.calls: list[tuple[str, Any]] = []
        self.found = found
        self.old = old
        self.consented_at = consented_at

    async def execute(self, stmt: Any, params: Any = None) -> _Result:
        sql = str(stmt)
        self.calls.append((sql, params))
        if sql.startswith("SELECT CAST(CAST(NULLIF"):
            return _Result((ORG, "read committed"))
        if sql.startswith("SELECT run_as FROM package_install"):
            return _Result((self.old,) if self.found else None)
        if sql.startswith("SELECT CAST(app_id AS text), run_as, state"):
            return _Result((PID, self.old, "active", OWEN, self.consented_at)
                           if self.found else None)
        return _Result(None)


@pytest.mark.parametrize(("value", "want"), [
    (MIA, MIA), ("Mia@B6a.Test", MIA), (" mia@b6a.test ", MIA)])
def test_the_shape_check_folds_an_address(value: str, want: str) -> None:
    assert host_store.run_as_member(value) == want


@pytest.mark.parametrize("value", [
    None, "", "org", "group:ops", "GROUP:ops@b6a.test", "system:package:x@b6a.test",
    "system:workflow:1", "no-at-sign", "a b@b6a.test", "x\x00@b6a.test", 7,
    "a" * 400 + "@b6a.test"])
def test_the_shape_check_refuses_each_value_that_is_no_member(value: Any) -> None:
    with pytest.raises(ScopeRefused) as exc:
        host_store.run_as_member(value)
    assert (exc.value.code, exc.value.status) == ("bad_run_as", 422)


@pytest.mark.parametrize(("kw", "code"), [
    ({"install_id": "nope"}, "bad_install_id"),
    ({"run_as": "group:ops"}, "bad_run_as"),
    ({"set_by": "org"}, "bad_member")])
def test_set_run_as_refuses_before_the_first_statement(kw: dict[str, Any], code: str) -> None:
    db = _FakeDb()
    args = {"install_id": INSTALL, "run_as": MIA, "set_by": OWEN, **kw}
    with pytest.raises(InstallError) as exc:
        _run(host_store.set_run_as(db, **args))
    assert exc.value.code == code
    assert db.calls == []


def test_set_run_as_locks_the_org_then_the_row_then_writes() -> None:
    db = _FakeDb(old="ned@b6a.test")
    was = _run(host_store.set_run_as(db, install_id=INSTALL, run_as="Mia@B6a.test",
                                     set_by="Owen@B6a.test"))
    assert was == "ned@b6a.test"
    sqls = [s for s, _ in db.calls]
    assert sqls[0].startswith("SELECT CAST(CAST(NULLIF")
    assert sqls[1] == host_store._LOCK_SQL
    assert db.calls[1][1] == {"key": f"package_install:{ORG}"}
    assert sqls[2] == host_store._RUN_AS_LOCK_SQL and "FOR UPDATE" in sqls[2]
    assert sqls[3] == host_store._SET_RUN_AS_SQL
    assert db.calls[3][1] == {"install": INSTALL, "run_as": MIA, "by": OWEN,
                              "consented": False}
    for sql in sqls[2:]:
        assert host_store._BOUND_ORG in sql, sql


def test_a_clear_writes_null_and_stamps_the_member() -> None:
    db = _FakeDb(old=MIA)
    assert _run(host_store.set_run_as(db, install_id=INSTALL, run_as=None,
                                      set_by=OWEN)) == MIA
    assert db.calls[-1][1] == {"install": INSTALL, "run_as": None, "by": OWEN,
                               "consented": False}


def test_set_run_as_of_an_unknown_install_writes_nothing() -> None:
    db = _FakeDb(found=False)
    with pytest.raises(InstallNotFound) as exc:
        _run(host_store.set_run_as(db, install_id=INSTALL, run_as=MIA, set_by=OWEN))
    assert exc.value.status == 404
    assert not any(s.startswith("UPDATE") for s, _ in db.calls)


def test_read_run_as_names_the_bound_org_and_takes_no_lock() -> None:
    db = _FakeDb(old=MIA)
    got = _run(host_store.read_run_as(db, install_id=INSTALL))
    assert got == host_store.RunAs(install_id=INSTALL, app_id=PID, run_as=MIA, state="active",
                                   set_by=OWEN, consented_at=None)
    assert got.consented is False
    assert len(db.calls) == 1
    sql = db.calls[0][0]
    assert host_store._BOUND_ORG in sql and "FOR UPDATE" not in sql
    assert _run(host_store.read_run_as(_FakeDb(found=False), install_id=INSTALL)) is None


def test_a_clear_may_stamp_a_system_actor_and_a_set_may_not() -> None:
    """B6b. The operator door purges with no member, so a clear takes the
    stamp ``system:operator``. A set still needs a member."""
    db = _FakeDb(old=MIA)
    assert _run(host_store.set_run_as(db, install_id=INSTALL, run_as=None,
                                      set_by="system:operator")) == MIA
    assert db.calls[-1][1] == {"install": INSTALL, "run_as": None, "by": "system:operator",
                               "consented": False}
    for by in ("system:operator", "System:Operator", "system:", "system:a b"):
        db = _FakeDb()
        with pytest.raises(ScopeRefused):
            _run(host_store.set_run_as(db, install_id=INSTALL, run_as=MIA, set_by=by))
        assert db.calls == []
    for by in ("System:Operator", "system:", "system:a b", "operator"):
        db = _FakeDb()
        with pytest.raises(ScopeRefused):
            _run(host_store.set_run_as(db, install_id=INSTALL, run_as=None, set_by=by))
        assert db.calls == []


class _NoRunAs:
    """A session where no install runs as the member. It answers the bound
    org and the isolation level, as ``_FakeDb`` does."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, Any]] = []

    async def execute(self, stmt: Any, params: Any = None) -> Any:
        sql = str(stmt)
        self.calls.append((sql, params))
        if sql.startswith("SELECT CAST(CAST(NULLIF"):
            return _Result((ORG, "read committed"))
        return _NoRows()


class _NoRows(_Result):
    def __init__(self) -> None:
        super().__init__(None)

    def all(self) -> list[Any]:
        return []


def test_a_purge_clear_with_nothing_to_clear_still_takes_the_org_lock() -> None:
    """STU-B6c-1. The org lock comes BEFORE the first read, also when no
    install names the member. A purge with no lock does not wait for a run_as
    PUT that holds the lock, and that PUT then names the leaver after the
    purge. One read of the bound org follows, with the address folded, and
    no write."""
    db = _NoRunAs()
    assert _run(host_store.clear_run_as_of(db, member=" Mia@B6a.test ", set_by=OWEN)) == []
    sqls = [s for s, _ in db.calls]
    assert sqls[0].startswith("SELECT CAST(CAST(NULLIF")
    assert db.calls[1] == (host_store._LOCK_SQL, {"key": f"package_install:{ORG}"})
    assert db.calls[2:] == [
        (host_store._HOLDS_SUBJECT_SQL, {"subject": MIA, "install": None, "leaver": True})]
    assert host_store._BOUND_ORG in host_store._HOLDS_SUBJECT_SQL
    assert "FOR UPDATE" not in host_store._HOLDS_SUBJECT_SQL
    nothing = _NoRunAs()
    assert _run(host_store.clear_run_as_of(nothing, member="no-at-sign", set_by=OWEN)) == []
    assert nothing.calls == []


# ── 1b. The consent of the member (WS-STU B6c-2, D248.3) ───────────────────


@pytest.mark.parametrize(("run_as", "set_by", "consented"), [
    ("Mia@B6a.test", "mia@b6a.test", True),
    (MIA, OWEN, False),
    (None, MIA, False),
    (None, "system:operator", False)],
    ids=["self", "another-person", "clear-by-the-member", "purge-clear"])
def test_set_run_as_stamps_the_consent_only_when_the_member_names_self(
        run_as: str | None, set_by: str, consented: bool) -> None:
    """D248.3: a person who names self needs no consent. Each other write
    sets the consent NULL: a set by another person, a change and a clear.
    Mutation C1 (drop the NULL on a change or a clear) turns this red."""
    db = _FakeDb(old="ned@b6a.test")
    _run(host_store.set_run_as(db, install_id=INSTALL, run_as=run_as, set_by=set_by))
    assert db.calls[-1][0] == host_store._SET_RUN_AS_SQL
    assert db.calls[-1][1]["consented"] is consented
    assert ("run_as_consented_at = CASE WHEN CAST(:consented AS boolean) THEN now() "
            "ELSE NULL END") in host_store._SET_RUN_AS_SQL


def test_the_consent_write_refuses_a_bad_member_before_the_first_statement() -> None:
    for member in ("org", "group:ops", "system:operator", "no-at-sign", ""):
        db = _FakeDb()
        with pytest.raises(ScopeRefused):
            _run(host_store.set_run_as_consent(db, install_id=INSTALL, member=member,
                                               consent=True))
        assert db.calls == []
    with pytest.raises(InstallError):
        _run(host_store.set_run_as_consent(_FakeDb(), install_id="nope", member=MIA,
                                           consent=True))


class _ConsentDb(_FakeDb):
    """Answers the UPDATE of the consent with one row when *named*."""

    def __init__(self, named: bool) -> None:
        super().__init__()
        self.named = named

    async def execute(self, stmt: Any, params: Any = None) -> _Result:
        sql = str(stmt)
        if sql == host_store._SET_RUN_AS_CONSENT_SQL:
            self.calls.append((sql, params))
            return _Result((1,) if self.named else None)
        return await super().execute(stmt, params)


@pytest.mark.parametrize("consent", [True, False])
def test_the_consent_write_takes_the_org_lock_then_writes_one_column(consent: bool) -> None:
    """B6c-2. The org lock, then ONE UPDATE that names the bound org and the
    member in ``run_as``. It never writes ``run_as`` or ``run_as_set_by``."""
    db = _ConsentDb(named=True)
    assert _run(host_store.set_run_as_consent(db, install_id=INSTALL, member="Mia@B6a.Test",
                                              consent=consent)) is True
    sqls = [s for s, _ in db.calls]
    assert sqls[0].startswith("SELECT CAST(CAST(NULLIF")
    assert db.calls[1] == (host_store._LOCK_SQL, {"key": f"package_install:{ORG}"})
    assert db.calls[2:] == [(host_store._SET_RUN_AS_CONSENT_SQL,
                             {"install": INSTALL, "member": MIA, "consent": consent})]
    sql = host_store._SET_RUN_AS_CONSENT_SQL
    assert host_store._BOUND_ORG in sql and "AND run_as = :member" in sql
    assert sql.startswith("UPDATE package_install SET run_as_consented_at = ")
    assert "run_as_set_by" not in sql and "run_as = :run_as" not in sql
    assert "run_as_set_at" not in sql


def test_the_consent_write_of_a_member_not_named_answers_false() -> None:
    assert _run(host_store.set_run_as_consent(_ConsentDb(named=False), install_id=INSTALL,
                                              member=MIA, consent=True)) is False


@pytest.mark.parametrize(("run_as", "stamp", "want"), [
    (MIA, datetime.now(UTC), True), (MIA, None, False), (None, None, False)])
def test_a_run_as_row_is_consented_only_with_its_stamp(run_as: str | None, stamp: Any,
                                                       want: bool) -> None:
    """A row set before migration 611 (at build) has no stamp, so it fails
    closed, also when its setter is the member."""
    row = host_store.RunAs(install_id=INSTALL, app_id=PID, run_as=run_as, state="active",
                           set_by=run_as, consented_at=stamp)
    assert row.consented is want


# ── 2. The route ───────────────────────────────────────────────────────────


class _World:
    def __init__(self) -> None:
        self.calls: list[str] = []
        self.sessions = 0
        self.owned = True
        self.may = True
        self.found = True
        self.seen = True
        #: STU-B6c-1: the member is still an active member of the org.
        self.in_org = True
        #: B6c-2: the install names the caller in run_as.
        self.named = True
        self.audits: list[dict[str, Any]] = []


@pytest.fixture
def world(monkeypatch: pytest.MonkeyPatch) -> _World:
    w = _World()

    @asynccontextmanager
    async def session() -> Any:
        w.sessions += 1
        yield object()

    async def get_package(db: Any, member: str, pid: str, **_: Any) -> Any:
        w.calls.append("owner")
        return object() if w.owned and member == OWEN and pid == PID else None

    async def may_run_as(member: str, org: str) -> bool:
        w.calls.append(f"may:{member}:{org}")
        return w.may

    async def install_at_scope(db: Any, **kw: Any) -> Any:
        w.calls.append(f"find:{kw['scope_kind']}:{kw['scope_subject']}")
        if not w.found:
            return None
        return host_store.Install(
            id=INSTALL, app_id=kw["app_id"], version=3, scope_kind=kw["scope_kind"],
            scope_subject=kw["scope_subject"], installed_by=OWEN, ends_at=None,
            contributions=())

    async def org_of(db: Any, email: str) -> str | None:
        w.calls.append(f"org:{email}")
        return ORG.upper() if w.in_org else None

    async def install_seen_by(db: Any, *, viewer: str, install_id: str) -> Any:
        w.calls.append(f"seen:{viewer}:{install_id}")
        return object() if w.seen else None

    async def set_run_as(db: Any, **kw: Any) -> str | None:
        w.calls.append(f"set:{kw['run_as']}:{kw['set_by']}")
        return "ned@b6a.test"

    async def audit_in(db: Any, **kw: Any) -> None:
        w.calls.append("audit")
        w.audits.append(kw)

    async def set_run_as_consent(db: Any, **kw: Any) -> bool:
        w.calls.append(f"consent:{kw['member']}:{kw['consent']}")
        return w.named

    monkeypatch.setattr(host_store, "set_run_as_consent", set_run_as_consent)
    monkeypatch.setattr(packages, "_tenant_session", session)
    monkeypatch.setattr(packages, "record_app_audit_in", audit_in)
    monkeypatch.setattr(packages_store, "get_package", get_package)
    monkeypatch.setattr(invoke, "may_run_as", may_run_as)
    monkeypatch.setattr(host_store, "install_at_scope", install_at_scope)
    monkeypatch.setattr(host_store, "set_run_as", set_run_as)
    monkeypatch.setattr(resolve, "install_seen_by", install_seen_by)
    monkeypatch.setattr(packages, "resolve_organization_id", org_of)

    async def holds(db: Any, member: str) -> bool:
        return True

    # SHARE-4: the right again, under the lock. The R8 half is
    # ``test_studio_run_as_access_r8.py``.
    monkeypatch.setattr(packages, "holds_studio", holds)
    monkeypatch.setattr(get_settings(), "studio_orgs", "*")
    monkeypatch.setattr(get_settings(), "package_host_orgs", "*")
    return w


def _put(grants: list[str], body: Any, email: str = OWEN, pid: str = PID) -> Any:
    app = FastAPI()
    app.include_router(actions.router)
    app.dependency_overrides[get_current_user] = lambda: UserContext(
        email=email, role=UserRole.EMPLOYEE, organization_id=ORG, access=build_access(grants))
    return TestClient(app).put(f"/studio/packages/{pid}/install/run-as", json=body)


@pytest.mark.parametrize("flag", ["studio_orgs", "package_host_orgs"])
def test_each_switch_answers_404_with_no_session(world: _World, monkeypatch, flag: str) -> None:
    monkeypatch.setattr(get_settings(), flag, "")
    r = _put(PUBLISHER, {"scope": "org", "run_as": MIA})
    assert r.status_code == 404
    assert (world.calls, world.sessions) == ([], 0)


def test_a_stranger_gets_404_before_the_body_is_parsed(world: _World) -> None:
    r = _put(PUBLISHER, {"scope": "nonsense"}, email="zed@b6a.test")
    assert r.status_code == 404
    assert (world.calls, world.sessions) == (["owner"], 1)


@pytest.mark.parametrize(("body", "code"), [
    ({"scope": "nonsense", "run_as": MIA}, "bad_scope"),
    ({"scope": MIA, "run_as": MIA}, "bad_scope"),
    ({"scope": "org", "run_as": "system:package:x@b6a.test"}, "bad_run_as"),
    ({"scope": "org", "run_as": "group:ops"}, "bad_run_as"),
    ({"scope": "org", "run_as": 7}, "bad_run_as")])
def test_a_bad_scope_or_address_is_422_and_opens_no_session(
        world: _World, body: dict[str, Any], code: str) -> None:
    r = _put(PUBLISHER, body)
    assert r.status_code == 422
    assert r.json()["detail"]["code"] == code
    assert (world.calls, world.sessions) == (["owner"], 1)


def test_a_body_with_no_run_as_is_422(world: _World) -> None:
    r = _put(PUBLISHER, {"scope": "org"})
    assert r.status_code == 422
    assert r.json()["detail"]["message"] == packages.NO_RUN_AS_KEY
    assert (world.calls, world.sessions) == (["owner"], 1)


def test_a_caller_without_the_share_right_gets_403_and_no_member_read(world: _World) -> None:
    r = _put(STUDIO, {"scope": "org", "run_as": MIA})
    assert r.status_code == 403
    assert r.json()["detail"] == {"code": packages.FORBIDDEN,
                                  "message": packages.NO_RUN_AS_RIGHT}
    assert (world.calls, world.sessions) == (["owner"], 1)


def test_each_member_miss_is_the_same_422(world: _World) -> None:
    world.may = False
    lost = _put(PUBLISHER, {"scope": "group:ops", "run_as": MIA})
    world.may, world.seen = True, False
    unseen = _put(PUBLISHER, {"scope": "group:ops", "run_as": MIA})
    want = {"code": packages.RUN_AS_REFUSED, "message": packages.NO_RUN_AS_MEMBER}
    assert (lost.status_code, lost.json()["detail"]) == (422, want)
    assert (unseen.status_code, unseen.json()["detail"]) == (422, want)
    assert not any(c.startswith("set:") or c == "audit" for c in world.calls)
    # The member check runs before the session, with the org of the session.
    assert world.calls[:2] == ["owner", f"may:{MIA}:{ORG}"]


def test_no_install_at_the_scope_is_404(world: _World) -> None:
    world.found = False
    r = _put(PUBLISHER, {"scope": "org", "run_as": MIA})
    assert r.status_code == 404
    assert r.json()["detail"] == {"code": "install_not_found",
                                  "message": packages.NO_INSTALL_FOR_RUN_AS}
    assert world.audits == []


def test_a_change_writes_the_value_then_its_audit_row_in_one_session(world: _World) -> None:
    r = _put(PUBLISHER, {"scope": "GROUP:Ops", "run_as": "Mia@B6a.Test",
                         "organization_id": OTHER_ORG, "set_by": "zed@b6a.test"})
    assert r.status_code == 200, r.text
    assert r.json() == {"install": {"id": INSTALL, "app_id": PID, "version": 3,
                                    "scope_kind": "group", "scope_subject": "group:ops"},
                        "run_as": MIA}
    assert world.calls == ["owner", f"may:{MIA}:{ORG}", "find:group:group:ops",
                           f"org:{MIA}", f"seen:{MIA}:{INSTALL}", f"set:{MIA}:{OWEN}",
                           "audit"]
    # The owner read, then ONE session for the change and its row.
    assert world.sessions == 2
    (row,) = world.audits
    assert (row["app_id"], row["user_email"], row["kind"], row["app_version"]) == (
        PID, OWEN, "action", 3)
    assert row["detail"] == {"op": "package.run_as", "scope_kind": "group",
                             "scope": "group:ops", "install_id": INSTALL, "run_as": MIA,
                             "was": "ned@b6a.test"}


@pytest.mark.parametrize("org_of", [None, OTHER_ORG])
def test_a_member_who_left_after_the_access_check_is_refused_under_the_lock(
        world: _World, monkeypatch, org_of: str | None) -> None:
    """STU-B6c-1. ``may_run_as`` passed, then a purge committed. The route
    reads the member again in its session, after ``install_at_scope`` took
    the org lock. A member with no active row, or a row of another org, gets
    the same 422, and nothing is written."""
    async def moved(db: Any, email: str) -> str | None:
        world.calls.append(f"org:{email}")
        return org_of

    monkeypatch.setattr(packages, "resolve_organization_id", moved)
    r = _put(PUBLISHER, {"scope": "org", "run_as": MIA})
    assert (r.status_code, r.json()["detail"]) == (
        422, {"code": packages.RUN_AS_REFUSED, "message": packages.NO_RUN_AS_MEMBER})
    assert world.calls == ["owner", f"may:{MIA}:{ORG}", "find:org:org", f"org:{MIA}"]
    assert world.audits == []


def test_a_clear_asks_no_member_check(world: _World) -> None:
    r = _put(PUBLISHER, {"scope": "org", "run_as": None})
    assert r.status_code == 200, r.text
    assert r.json()["run_as"] is None
    assert world.calls == ["owner", "find:org:org", f"set:None:{OWEN}", "audit"]
    assert world.sessions == 2
    assert world.audits[0]["detail"]["run_as"] is None


# ── 2b. The consent routes (WS-STU B6c-2, D248.3) ──────────────────────────


def _consent(method: str, body: Any, email: str = MIA, grants: list[str] | None = None,
             pid: str = PID) -> Any:
    app = FastAPI()
    app.include_router(actions.router)
    app.dependency_overrides[get_current_user] = lambda: UserContext(
        email=email, role=UserRole.EMPLOYEE, organization_id=ORG,
        access=build_access(grants or STUDIO))
    return TestClient(app).request(method, f"/studio/packages/{pid}/install/run-as/consent",
                                   json=body)


_CONSENT_REFUSED = {"code": packages.RUN_AS_REFUSED, "message": packages.NO_RUN_AS_CONSENT}


@pytest.mark.parametrize("method", ["POST", "DELETE"])
@pytest.mark.parametrize("flag", ["studio_orgs", "package_host_orgs"])
def test_each_consent_switch_answers_404_with_no_session(world: _World, monkeypatch,
                                                         flag: str, method: str) -> None:
    monkeypatch.setattr(get_settings(), flag, "")
    r = _consent(method, {"scope": "org"})
    assert r.status_code == 404
    assert (world.calls, world.sessions) == ([], 0)


@pytest.mark.parametrize(("method", "consent"), [("POST", True), ("DELETE", False)])
def test_the_named_member_consents_and_withdraws_in_one_session(
        world: _World, method: str, consent: bool) -> None:
    """The member is not the owner, so no owner read runs. A consent runs the
    checks of B6c-1 under the org lock, then the one store write, then one
    audit row. A withdraw skips the three access checks (review P2). A body
    value names no member and no org (R5)."""
    r = _consent(method, {"scope": "GROUP:Ops", "organization_id": OTHER_ORG,
                          "run_as": OWEN, "member": OWEN}, email="Mia@B6a.Test")
    assert r.status_code == 200, r.text
    assert r.json() == {"install": {"id": INSTALL, "app_id": PID, "version": 3,
                                    "scope_kind": "group", "scope_subject": "group:ops"},
                        "run_as": MIA, "consented": consent}
    if consent:
        assert world.calls == [f"may:{MIA}:{ORG}", "find:group:group:ops", f"org:{MIA}",
                               f"seen:{MIA}:{INSTALL}", f"consent:{MIA}:{consent}", "audit"]
    else:
        assert world.calls == ["find:group:group:ops", f"consent:{MIA}:{consent}", "audit"]
    assert world.sessions == 1
    (row,) = world.audits
    assert (row["app_id"], row["user_email"], row["kind"], row["app_version"]) == (
        PID, "Mia@B6a.Test", "action", 3)
    assert row["detail"] == {"op": "package.run_as_consent", "scope_kind": "group",
                             "scope": "group:ops", "install_id": INSTALL, "run_as": MIA,
                             "consent": consent}
    assert not any(c.startswith("set:") for c in world.calls)


@pytest.mark.parametrize(("method", "miss"), [
    ("POST", "may"), ("POST", "found"), ("POST", "in_org"), ("POST", "seen"),
    ("POST", "named"), ("DELETE", "found"), ("DELETE", "named")])
def test_each_consent_miss_is_the_same_422_with_no_write(world: _World, method: str,
                                                         miss: str) -> None:
    """Another person, a member not named, no member named, a member who does
    not see the install, a member who left and no install at the scope: one
    422 with one text, no audit row (mutation C2 drops the compare)."""
    setattr(world, miss, False)
    r = _consent(method, {"scope": "org"})
    assert (r.status_code, r.json()["detail"]) == (422, _CONSENT_REFUSED)
    assert world.audits == []
    if miss != "named":
        assert not any(c.startswith("consent:") for c in world.calls)


@pytest.mark.parametrize("lost", ["may", "in_org", "seen"])
def test_a_member_who_lost_access_can_still_withdraw(world: _World, lost: str) -> None:
    """Review P2. A withdraw only removes a right, so it asks no access
    check. The store still writes only when ``run_as`` is the member."""
    setattr(world, lost, False)
    r = _consent("DELETE", {"scope": "org"})
    assert r.status_code == 200, r.text
    assert r.json()["consented"] is False
    assert world.calls == ["find:org:org", f"consent:{MIA}:False", "audit"]
    assert world.audits[0]["detail"]["consent"] is False


def test_a_bad_consent_scope_is_422_and_opens_no_session(world: _World) -> None:
    r = _consent("POST", {"scope": "nonsense"})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "bad_scope"
    assert (world.calls, world.sessions) == ([], 0)


def test_the_consent_routes_read_the_one_member_rule() -> None:
    named = _names(packages._run_as_consent)
    assert {"may_run_as", "install_at_scope", "_member_in_org", "install_seen_by",
            "set_run_as_consent", "record_app_audit_in"} <= named
    assert "set_run_as" not in named and "SHARE_RIGHT" not in named
    assert "_require_owned" not in named


# ── 3. The run ─────────────────────────────────────────────────────────────


def _row(manifest: dict[str, Any], version: int | None = 1) -> resolve.InstallRow:
    return resolve.InstallRow(id=INSTALL, app_id=PID, scope_kind="group",
                              scope_subject="group:ops", created_at=datetime.now(UTC),
                              manifest=manifest, version=version)


_PINNED = {
    "studio": 1, "id": "b6a-app", "name": "Site visits",
    "objects": [{"name": "visit", "fields": [{"key": "site", "type": "text"}]}],
    "actions": [
        {"id": "find", "uses": "object:visit.list"},
        {"id": "peek", "uses": "object:visit.get"},
        {"id": "add", "uses": "object:visit.create"},
        {"id": "remove", "uses": "object:visit.delete"},
        {"id": "tasks", "uses": "projects.list_tasks"},
        {"id": "flow", "uses": "workflow:" + str(uuid.uuid4())},
        # BRAIN-9a: a run with no viewer reads no export of another app.
        {"id": "stock", "uses": f"app:{uuid.uuid4()}.item.list"},
    ],
}


class _Run:
    def __init__(self) -> None:
        self.calls: list[str] = []
        self.member: str | None = MIA
        self.again: str | None = MIA
        #: B6c-2: the stamp of the consent at the first read and at the second.
        self.consented: datetime | None = datetime.now(UTC)
        self.consented_again: datetime | None = self.consented
        self.may = True
        self.row: resolve.InstallRow | None = _row(_PINNED)
        self.audits: list[dict[str, Any]] = []
        self.marks: list[bool] = []
        #: C8a: the viewer that each read got.
        self.viewers: list[Viewer] = []


@pytest.fixture
def run(monkeypatch: pytest.MonkeyPatch) -> _Run:
    r = _Run()
    reads = iter(range(100))

    @asynccontextmanager
    async def session(org: str | None = None) -> Any:
        r.calls.append(f"session:{org}")
        r.marks.append(no_person_present())
        yield object()

    async def read_run_as(db: Any, *, install_id: str) -> Any:
        first = next(reads) == 0
        r.calls.append("read_run_as")
        member = r.member if first else r.again
        stamp = r.consented if first else r.consented_again
        return host_store.RunAs(install_id=install_id, app_id=PID, run_as=member,
                                state="active", set_by=OWEN,
                                consented_at=None if member is None else stamp)

    async def may_run_as(member: str, org: str) -> bool:
        r.calls.append(f"may:{member}:{org}")
        r.marks.append(no_person_present())
        return r.may

    async def install_seen_by(db: Any, *, viewer: str, install_id: str) -> Any:
        r.calls.append(f"seen:{viewer}:{install_id}")
        return r.row

    # REL-R1 fix round 1: a run with no viewer asks for no names read.
    async def object_list(db: Any, package: Any, ref: Any, raw: bytes, out: Any,
                          viewer: Viewer, *, names: bool = True) -> None:
        assert names is False
        r.calls.append(f"list:{package.id}:{package.version}:{raw.decode()}")
        r.viewers.append(viewer)
        r.marks.append(no_person_present())

    async def object_get(db: Any, package: Any, ref: Any, raw: bytes, out: Any,
                         viewer: Viewer, *, names: bool = True) -> None:
        assert names is False
        r.calls.append(f"get:{raw.decode()}")
        r.viewers.append(viewer)

    async def audit_in(db: Any, **kw: Any) -> None:
        r.calls.append("audit")
        r.audits.append(kw)

    async def catalog(**_k: Any) -> list[Any]:
        r.calls.append("catalog")
        return []

    monkeypatch.setattr(invoke, "_tenant_session", session)
    monkeypatch.setattr(host_store, "read_run_as", read_run_as)
    monkeypatch.setattr(invoke, "may_run_as", may_run_as)
    monkeypatch.setattr(resolve, "install_seen_by", install_seen_by)
    monkeypatch.setattr(invoke, "_run_object_list", object_list)
    monkeypatch.setattr(invoke, "_run_object_get", object_get)
    monkeypatch.setattr(invoke, "record_app_audit_in", audit_in)
    monkeypatch.setattr(actions, "catalog_rows", catalog)
    monkeypatch.setattr(get_settings(), "studio_orgs", "*")
    monkeypatch.setattr(get_settings(), "package_host_orgs", "*")
    return r


def _read(action: str = "find", body: Any = None, org: str = ORG,
          install: str = INSTALL) -> dict[str, Any]:
    return _run(invoke.run_as_read(organization_id=org, install_id=install, action=action,
                                   body=body, run_id="run-7"))


def test_a_read_runs_as_the_member_of_the_install_with_no_person_present(run: _Run) -> None:
    got = _read("find", {"limit": 5})
    # The fake executor fills no page, so the run reads as one that found nothing.
    assert got["outcome"] == "ran" and got["code"] is None
    assert run.calls == [f"session:{ORG}", "read_run_as", f"may:{MIA}:{ORG}",
                         f"session:{ORG}", "read_run_as", f"seen:{MIA}:{INSTALL}",
                         f'list:{PID}:1:{{"limit": 5}}', "audit"]
    assert run.marks == [True, True, True, True]
    assert no_person_present() is False
    # C8a: the read took the viewer of the member, with no role yet (C8b).
    assert run.viewers == [Viewer(MIA)]
    (row,) = run.audits
    assert (row["app_id"], row["user_email"], row["kind"], row["app_version"]) == (
        PID, f"system:package:{PID}", "action", 1)
    assert row["detail"] == {"action": "find", "uses": "object:visit.list", "class": "A",
                             "outcome": "ran", "via": "run_as", "run_as": MIA,
                             "install_id": INSTALL, "run_id": "run-7", "version": 1}


def test_a_get_reads_the_body_id(run: _Run) -> None:
    _read("peek", {"id": "r-1"})
    assert '|'.join(run.calls).count('get:{"id": "r-1"}') == 1
    assert run.viewers == [Viewer(MIA)]


@pytest.mark.parametrize("action", ["find", "peek"])
def test_each_read_takes_the_viewer_of_the_member_of_the_install(run: _Run,
                                                                 action: str) -> None:
    """C8a: the read gets the viewer of the ``run_as`` member, from the
    install row. No caller and no body names it (R5). A body that names
    another member changes nothing (M3 of the R8 twin)."""
    run.member = run.again = "ned@b6a.test"
    _read(action, {"id": "r-1", "viewer": OWEN, "run_as": OWEN, "email": OWEN})
    assert run.viewers == [Viewer("ned@b6a.test")]
    assert run.viewers[0].roles == frozenset()


@pytest.mark.parametrize(("org", "install", "action", "code"), [
    ("", INSTALL, "find", invoke.RUN_AS_NO_ORG),
    ("  ", INSTALL, "find", invoke.RUN_AS_NO_ORG),
    (ORG, "not-a-uuid", "find", invoke.RUN_AS_NOT_FOUND),
    (ORG, INSTALL, "Bad Action!", invoke.RUN_AS_NOT_FOUND)],
    ids=["empty-org", "blank-org", "bad-install", "bad-action"])
def test_a_run_that_names_nothing_reads_nothing(run: _Run, org: str, install: str,
                                                action: str, code: str) -> None:
    got = _read(action, org=org, install=install)
    assert (got["ok"], got["code"], got["result"]) == (False, code, None)
    assert run.calls == []


@pytest.mark.parametrize("flag", ["studio_orgs", "package_host_orgs"])
def test_each_switch_stops_the_run_with_no_session(run: _Run, monkeypatch, flag: str) -> None:
    monkeypatch.setattr(get_settings(), flag, "")
    got = _read()
    assert (got["ok"], got["code"]) == (False, invoke.RUN_AS_OFF)
    assert run.calls == []


def test_an_install_with_no_member_is_refused_with_a_row(run: _Run) -> None:
    run.member = None
    got = _read()
    assert (got["ok"], got["outcome"], got["code"]) == (False, "refused", invoke.RUN_AS_NONE)
    assert run.calls == [f"session:{ORG}", "read_run_as", f"session:{ORG}", "audit"]
    assert run.audits[0]["detail"]["run_as"] is None
    assert run.audits[0]["user_email"] == f"system:package:{PID}"


def test_a_member_who_lost_access_is_refused_with_a_row(run: _Run) -> None:
    run.may = False
    got = _read()
    assert (got["ok"], got["code"]) == (False, invoke.RUN_AS_LOST)
    assert run.calls == [f"session:{ORG}", "read_run_as", f"may:{MIA}:{ORG}",
                         f"session:{ORG}", "audit"]
    assert run.audits[0]["detail"]["reason"] == invoke.RUN_AS_LOST


def test_a_member_who_does_not_see_the_install_is_refused(run: _Run) -> None:
    run.row = None
    got = _read()
    assert (got["ok"], got["code"]) == (False, invoke.RUN_AS_LOST)
    assert not any(c.startswith(("list:", "get:")) for c in run.calls)
    assert run.calls[-1] == "audit"


def test_a_draft_install_is_refused(run: _Run) -> None:
    run.row = _row(_PINNED, version=None)
    assert _read()["code"] == invoke.RUN_AS_LOST


def test_a_member_that_changed_during_the_run_is_refused(run: _Run) -> None:
    run.again = "ned@b6a.test"
    got = _read()
    assert got["code"] == invoke.RUN_AS_CHANGED
    assert not any(c.startswith("seen:") for c in run.calls)


def test_a_member_who_did_not_consent_is_refused_with_a_row(run: _Run) -> None:
    """B6c-2 (D248.3). Another person named Mia, and Mia has not consented.
    The run reads nothing, asks no access, and writes its row like its
    sibling refusals (mutation C3 drops the refusal)."""
    run.consented = None
    got = _read()
    assert (got["ok"], got["outcome"], got["code"]) == (False, "refused",
                                                         invoke.RUN_AS_UNCONSENTED)
    assert run.calls == [f"session:{ORG}", "read_run_as", f"session:{ORG}", "audit"]
    (row,) = run.audits
    assert row["user_email"] == f"system:package:{PID}"
    assert (row["detail"]["reason"], row["detail"]["run_as"]) == (invoke.RUN_AS_UNCONSENTED, MIA)
    assert invoke.RUN_AS_UNCONSENTED == "run_as_unconsented"


def test_a_consent_withdrawn_during_the_run_is_refused(run: _Run) -> None:
    run.consented_again = None
    got = _read()
    assert got["code"] == invoke.RUN_AS_UNCONSENTED
    assert not any(c.startswith(("seen:", "list:", "get:")) for c in run.calls)
    assert run.calls[-1] == "audit"


def test_the_consent_hash_holds_no_run_as() -> None:
    """J6b-1: ``consent_hash`` stays free of ``run_as``, so a consent of the
    member never changes the hash that an install took."""
    from acb_common import studio_consent

    assert "run_as" not in inspect.signature(studio_consent.consent_hash).parameters
    named = studio_consent.consent(_PINNED, run_as=MIA)
    assert named["run_as"] == MIA
    named.pop("run_as")
    assert studio_consent.consent_hash(_PINNED) == studio_consent.manifest_hash(named)


@pytest.mark.parametrize(("action", "code", "cls"), [
    ("add", invoke.RUN_AS_READS_ONLY, "B"),
    ("remove", invoke.RUN_AS_READS_ONLY, "C"),
    ("tasks", invoke.SOURCE_NOT_OPEN, None),
    ("flow", invoke.SOURCE_NOT_OPEN, None),
    ("stock", invoke.SOURCE_NOT_OPEN, None),
    ("nope", invoke.NOT_DECLARED, None)])
def test_only_the_object_get_and_list_run(run: _Run, action: str, code: str,
                                          cls: str | None) -> None:
    got = _read(action, {"data": {"site": "x"}})
    assert (got["ok"], got["code"]) == (False, code)
    assert not any(c.startswith(("list:", "get:", "catalog")) for c in run.calls)
    assert run.audits[0]["detail"]["class"] == cls


def test_a_body_that_is_not_json_is_refused(run: _Run) -> None:
    got = _read("find", {"x": {1, 2}})
    assert (got["ok"], got["code"]) == (False, "bad_input")
    assert not any(c.startswith("list:") for c in run.calls)


def test_a_run_past_the_reader_cap_opens_no_read_session(run: _Run, monkeypatch) -> None:
    monkeypatch.setattr(invoke, "_READS_IN_FLIGHT", {ORG: invoke.READERS_PER_ORG})
    got = _read()
    assert (got["ok"], got["outcome"], got["code"]) == (False, "failed", invoke.STORE_BUSY)
    assert run.calls == [f"session:{ORG}", "read_run_as", f"may:{MIA}:{ORG}"]



# ── 3b. A connection that the member does not have (WS-STU I1a) ────────────
#
# R7. Mutation, run on 2026-11-14: ``_run_as_session``: drop the call of
# ``_needs_connection``. ``test_a_pinned_connection_that_the_member_lacks_is_refused``
# goes red, and so does case p of the R8 twin.


@pytest.fixture
def met(run: _Run, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    state: dict[str, Any] = {"set": resolve.Met(), "reads": []}

    async def _met(db: Any, *, viewer: str) -> resolve.Met:
        run.calls.append(f"met:{viewer}")
        state["reads"].append(viewer)
        return state["set"]

    monkeypatch.setattr(resolve, "met_connections", _met)
    # The gate names the org of the run only.
    monkeypatch.setattr(get_settings(), "studio_connection_gate_orgs", ORG)
    return state


def test_the_gate_off_for_the_org_of_the_run_changes_nothing_off(run: _Run, met,
                                                                monkeypatch) -> None:
    """``STUDIO_CONNECTION_GATE_ORGS`` without the org of the run: the run is
    as before I1a, and it reads no set (mutation R2 drops the gate check)."""
    monkeypatch.setattr(get_settings(), "studio_connection_gate_orgs", OTHER_ORG)
    run.row = _row({**_PINNED, "connections": [_MEMBER_TALLY]})
    assert _read("find", {"limit": 5})["outcome"] == "ran"
    assert met["reads"] == []


#: I9a: a need of the member's own account. The install of these tests is a
#: group install, which never meets an `org` need.
_MEMBER_TALLY = {"name": "mcp:tally", "as": "member"}


def test_a_pinned_connection_that_the_member_lacks_is_refused(run: _Run, met) -> None:
    run.row = _row({**_PINNED, "connections": [_MEMBER_TALLY]})
    got = _read("find", {"limit": 5})
    assert (got["ok"], got["outcome"], got["code"]) == (False, "refused",
                                                         invoke.NEEDS_CONNECTION)
    assert not any(c.startswith(("list:", "get:")) for c in run.calls)
    # The set of the run_as member, never of a caller.
    assert met["reads"] == [MIA]
    (row,) = run.audits
    assert row["detail"]["reason"] == invoke.NEEDS_CONNECTION
    assert row["detail"]["run_as"] == MIA


def test_a_pinned_connection_that_the_member_has_runs_the_read(run: _Run, met) -> None:
    run.row = _row({**_PINNED, "connections": [_MEMBER_TALLY]})
    met["set"] = resolve.Met(member=frozenset({"mcp:tally"}))
    got = _read("find", {"limit": 5})
    assert (got["outcome"], got["code"]) == ("ran", None)
    assert met["reads"] == [MIA]


def test_an_org_need_in_a_group_install_fails_closed(run: _Run, met) -> None:
    """I9a: the install of the run is a group install, so even an org row that
    is connected never meets an `org` need (it waits for I9b)."""
    run.row = _row({**_PINNED, "connections": ["mcp:tally"]})
    met["set"] = resolve.Met(org=frozenset({"mcp:tally"}))
    got = _read("find", {"limit": 5})
    assert (got["ok"], got["outcome"], got["code"]) == (False, "refused",
                                                         invoke.NEEDS_CONNECTION)
    assert not any(c.startswith(("list:", "get:")) for c in run.calls)


def test_a_pinned_manifest_with_no_connection_reads_no_set(run: _Run, met) -> None:
    assert _read("find")["outcome"] == "ran"
    assert met["reads"] == []


# ── 4. The fences ──────────────────────────────────────────────────────────


def _names(fn: Any) -> set[str]:
    tree = ast.parse(inspect.getsource(fn).replace("\r\n", "\n"))
    found: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Name):
            found.add(node.id)
        elif isinstance(node, ast.Attribute):
            found.add(node.attr)
    return found


def test_the_run_never_reads_the_draft() -> None:
    """The run reads the manifest of the version that THIS install pins. The
    door's ``_check`` and ``packages_store.get_package`` read the draft of the
    owner, and ``installed_app`` and ``visible_installs`` take the widest
    install of the app. None of them is in the run (M2)."""
    for fn in (invoke.run_as_read, invoke._run_as_session):
        named = _names(fn)
        for banned in ("_check", "get_package", "installed_app", "visible_installs",
                       "packages_store"):
            assert banned not in named, (fn.__name__, banned)
    named = _names(invoke._run_as_session)
    assert {"install_seen_by", "installed"} <= named
    assert "may_run_as" in _names(invoke.run_as_read)
    assert frozenset({("object", "get"), ("object", "list")}) == invoke.RUN_AS_EXECUTORS


def test_the_run_is_marked_and_names_the_package_as_its_actor() -> None:
    named = _names(invoke.run_as_read)
    assert "no_person_scope" in named
    assert invoke.run_as_actor(PID) == f"system:package:{PID}"


def test_the_route_reads_one_member_rule() -> None:
    """The route and the run ask the same two reads: ``may_run_as`` and
    ``install_seen_by``. The route holds no SQL (``test_studio_package_routes``)."""
    named = _names(packages.set_install_run_as)
    assert {"may_run_as", "install_seen_by", "set_run_as", "install_at_scope",
            "SHARE_RIGHT", "_member_in_org"} <= named
    assert "resolve_organization_id" in _names(packages._member_in_org)


def test_the_r8_twin_is_in_the_must_run_list() -> None:
    must_run = r8_lists.must_run()
    assert "tests/unit/test_studio_run_as_r8.py" in must_run


def test_the_spec_names_the_fence() -> None:
    # CIV-HS slice 2: the row text lives in its own file, section 14 holds the index line.
    row = (_ROOT / "project-docs/specs/ai_studio_rows/B6a.md").read_text(encoding="utf-8")
    assert "🔨 **BUILT, dark" in row
    spec = (_ROOT / "project-docs/specs/ai_studio.md").read_text(encoding="utf-8")
    assert "`tests/unit/test_studio_run_as_r8.py` for the reads (B6a)" in spec


# ── STU-B6c-3b: the list of the named member (GET /studio/run-as/consent) ────


def _list_client(monkeypatch, rows: int, *, flag: str = "*") -> tuple[Any, list[int]]:
    """The route with a fake session and a fake ``runs_named`` that gives
    *rows* installs. *limits* records the limit that the route asked for."""
    limits: list[int] = []
    apps: list[Any] = []

    @asynccontextmanager
    async def session() -> Any:
        yield object()

    async def reaching(db: Any, *, viewer: str) -> tuple[list[Any], list[str]]:
        return [type("Seen", (), {"id": f"i{i}"})() for i in range(rows)], []

    async def runs_named(db: Any, *, member: str, seen: list[str], limit: int,
                         pending_only: bool, app_id: Any = None) -> list[Any]:
        assert pending_only is False and len(seen) == rows
        limits.append(limit)
        apps.append(app_id)
        return [host_store.RunAsNamed(app_id=f"p{i}", scope="org", run_as=member,
                                      set_by=OWEN, set_at=None, consented=False,
                                      declined=i == 0)
                for i in range(min(rows, limit))]

    monkeypatch.setattr(packages, "_tenant_session", session)
    monkeypatch.setattr(host_store, "runs_named", runs_named)
    monkeypatch.setattr(resolve, "reaching_installs", reaching)
    monkeypatch.setattr(get_settings(), "studio_orgs", "*")
    monkeypatch.setattr(get_settings(), "package_host_orgs", "*")
    monkeypatch.setattr(get_settings(), "studio_run_as_consent_orgs", flag)
    app = FastAPI()
    app.include_router(actions.router)
    app.dependency_overrides[get_current_user] = lambda: UserContext(
        email=MIA, role=UserRole.EMPLOYEE, organization_id=ORG,
        access=build_access(["feature:studio"]))
    client = TestClient(app)
    client.apps = apps  # type: ignore[attr-defined]
    return client, limits


@pytest.mark.parametrize(("rows", "cut"), [(50, False), (51, True)])
def test_the_list_says_truncated_only_past_the_cap(monkeypatch, rows: int, cut: bool) -> None:
    """Review V4. The route reads one row more than the cap. Mutation: read
    ``limit=cap`` and test ``>= cap`` -> 50 rows read as cut -> red."""
    client, limits = _list_client(monkeypatch, rows)
    body = client.get("/studio/run-as/consent").json()
    assert limits == [host_store.RUN_AS_NAMED_LIMIT + 1]
    assert (len(body["items"]), body["truncated"]) == (50, cut)
    assert body["items"][0]["declined"] is True and body["items"][1]["declined"] is False


def test_the_package_query_reaches_the_store_before_the_cap(monkeypatch) -> None:
    """STU-B6c-3c. ``?package=`` is the ``app_id`` of the store read, so the
    page of an app finds its install past the newest 50. No query reads every
    app. The SQL holds the filter before ``LIMIT``. Mutation: drop ``app_id``
    from the call of the route -> ``['p9']`` never arrives -> red. Drop the
    ``:app`` line of the statement -> the SQL check goes red."""
    client, _limits = _list_client(monkeypatch, 2)
    assert client.get("/studio/run-as/consent").status_code == 200
    assert client.get("/studio/run-as/consent?package=p9").status_code == 200
    assert client.apps == [None, "p9"]  # type: ignore[attr-defined]
    sql = " ".join(host_store._RUN_AS_NAMED_SQL.split())
    assert "CAST(:app AS text) IS NULL OR CAST(app_id AS text) = :app" in sql
    assert sql.index(":app") < sql.index("LIMIT")
    # A direct call of the handler leaves `package` a Query object. It reads as no filter.
    import asyncio
    user = UserContext(email=MIA, role=UserRole.EMPLOYEE, organization_id=ORG,
                       access=build_access(["feature:studio"]))
    asyncio.run(packages.list_run_as_consent(user=user))
    assert client.apps[-1] is None  # type: ignore[attr-defined]


@pytest.mark.parametrize("flag", ["", "other-org"])
def test_the_list_answers_404_with_the_run_as_flag_off(monkeypatch, flag: str) -> None:
    """STU-B6c-3b repair. ``STUDIO_RUN_AS_CONSENT_ORGS`` gates the route.
    Mutation: drop the flag check of the route -> 200 -> red."""
    client, limits = _list_client(monkeypatch, 1, flag=flag)
    assert client.get("/studio/run-as/consent").status_code == 404
    assert limits == []


# ── STU-B6c-3b review R3: each run-as write moves the My Day cache ─────────


@pytest.mark.parametrize("route", ["put", "consent", "withdraw"])
def test_each_run_as_write_bumps_the_my_day_cache(world: _World, monkeypatch, route: str) -> None:
    """Review R3. After the commit, the PUT, the consent and the withdraw (or
    decline) move the org version and the version of the session member, as
    ``routes/studio/connections._bump`` does. Mutation: drop the
    ``_bump_my_day`` call of ``_run_as_consent`` -> the consent and the
    withdraw cases go red. Drop it from the PUT -> the put case goes red."""
    from gateway.routes.shell import cache as feed_cache

    bumps: list[tuple[str, ...]] = []

    async def org_safe(org: Any) -> None:
        bumps.append(("org", str(org)))

    async def member_safe(org: Any, email: Any) -> None:
        bumps.append(("member", str(org), str(email)))

    monkeypatch.setattr(feed_cache, "bump_org_safe", org_safe)
    monkeypatch.setattr(feed_cache, "bump_member_safe", member_safe)
    world.named = True
    if route == "put":
        r = _put(PUBLISHER, {"scope": "org", "run_as": MIA})
        who = OWEN
    else:
        app = FastAPI()
        app.include_router(actions.router)
        app.dependency_overrides[get_current_user] = lambda: UserContext(
            email=MIA, role=UserRole.EMPLOYEE, organization_id=ORG,
            access=build_access(["feature:studio"]))
        call = TestClient(app).post if route == "consent" else TestClient(app).request
        url = f"/studio/packages/{PID}/install/run-as/consent"
        r = (call(url, json={"scope": "org"}) if route == "consent"
             else call("DELETE", url, json={"scope": "org"}))
        who = MIA
    assert r.status_code == 200, r.text
    assert bumps == [("org", ORG), ("member", ORG, who)]

