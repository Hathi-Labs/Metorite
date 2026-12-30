"""The code right of AI Studio and the code switch of the org (WS-STU J7a), hermetic.

Spec: ``project-docs/specs/ai_studio_rows/J7.md`` (section J7a). Code:
``gateway/studio/code_right.py`` (the store and the one gate) and
``gateway/routes/studio/code_settings.py`` (the four admin routes). The R8
half is ``test_studio_code_right_r8.py``.

**Acceptance (J7a).**

1. With no stored setting, the gate answers ``code_off`` for each member, an
   admin too (``test_the_code_right_is_off_by_default``).
2. None for a member named by email and for a member of a listed group.
   ``code_off`` for a member who left the group (next call), an inactive
   member and a member without ``feature:studio``.
3. With the switch on, each member gets ``code_paused``, a listed member
   too. A resume restores the answers (the gate half of
   ``test_the_org_code_switch_stops_each_code_path``).
4. A fault of a read never answers None.
5. ``PUT`` refuses ``org``, an empty subject and a bad email with 422. It
   stores folded subjects with no twins.
6. A member with ``feature:studio`` but without ``admin:access:manage`` gets
   403 on each route. An org that ``STUDIO_ORGS`` leaves out gets 404.
8. Each write that changes the value writes one audit line. Only
   ``routes/studio/code_settings.py`` calls the store writers (scan).
9. No draft save and no publish reads the code right (scan here, by scope
   since G8a, the real calls in the R8 half).

**The mutations (R7).** The build report lists each mutation and the tests
that went red.
"""

from __future__ import annotations

import ast
import asyncio
import contextlib
import inspect
import itertools
import json
import re
import uuid
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from acb_auth import UserContext, UserRole, build_access, get_current_user
from acb_common import get_settings
from acb_common.studio_limits import ERROR_CODES
from fastapi import FastAPI
from fastapi.testclient import TestClient
from gateway.routes.projects import core as projects_core
from gateway.routes.studio import actions, code_settings
from gateway.studio import code_right

_ROOT = Path(__file__).resolve().parents[2]
_STORE = _ROOT / "apps/services/gateway/gateway/studio/code_right.py"
_ROUTES = _ROOT / "apps/services/gateway/gateway/routes/studio/code_settings.py"

ORG = str(uuid.uuid4())
ADMIN = "admin@j7a.test"
ANA = "ana@j7a.test"
GUS = "gus@j7a.test"
OUT = "out@j7a.test"

ROUTES = (
    ("GET", "/studio/settings/code"),
    ("PUT", "/studio/settings/code"),
    ("POST", "/studio/settings/code/pause"),
    ("POST", "/studio/settings/code/resume"),
)


# ── A fake session ─────────────────────────────────────────────────────────


class _Result:
    def __init__(self, first: Any = None, rows: list[Any] | None = None,
                 scalar: Any = None) -> None:
        self._first, self._rows, self._scalar = first, rows or [], scalar

    def first(self) -> Any:
        return self._first

    def fetchall(self) -> list[Any]:
        return self._rows

    def scalar(self) -> Any:
        return self._scalar


_CLOCK = itertools.count(1)


def _now() -> datetime:
    """A new instant at each call, as ``now()`` of a new transaction."""
    return datetime(2026, 12, 1, tzinfo=UTC) + timedelta(seconds=next(_CLOCK))


class FakeDB:
    """One org's ``org_settings`` row and the groups of each member. *fail*
    names the reads that raise: ``read``, ``groups``, ``org``."""

    def __init__(self, value: Any = None, groups: dict[str, list[str]] | None = None,
                 org: str | None = ORG, fail: set[str] | None = None) -> None:
        self.row = None if value is None else SimpleNamespace(
            value=value, updated_by="seed@j7a.test", updated_at=_now())
        self.groups = groups or {}
        self.org = org
        self.fail = fail or set()
        self.sql: list[str] = []

    @contextlib.asynccontextmanager
    async def begin_nested(self) -> Any:
        yield self

    async def execute(self, stmt: Any, params: dict[str, Any] | None = None) -> _Result:
        sql = " ".join(str(stmt).split())
        params = params or {}
        self.sql.append(sql)
        if "org_group_member" in sql:
            if "groups" in self.fail:
                raise RuntimeError("groups read failed")
            return _Result(rows=[SimpleNamespace(subject=g)
                                 for g in self.groups.get(params["email"], [])])
        if sql.startswith("SELECT NULLIF(current_setting"):
            if "org" in self.fail:
                raise RuntimeError("org read failed")
            return _Result(scalar=self.org)
        if sql.startswith("INSERT INTO org_settings"):
            assert params["key"] == "studio_code"
            if self.row is None:
                self.row = SimpleNamespace(value=json.loads(params["value"]),
                                           updated_by=params["by"], updated_at=_now())
            return _Result()
        if sql.startswith("SELECT value"):
            assert params["key"] == "studio_code"
            if "read" in self.fail:
                raise RuntimeError("setting read failed")
            return _Result(first=self.row)
        if sql.startswith("UPDATE org_settings"):
            self.row = SimpleNamespace(value=json.loads(params["value"]),
                                       updated_by=params["by"], updated_at=_now())
            assert sql.endswith("RETURNING updated_by, updated_at")
            return _Result(first=self.row)
        raise AssertionError(f"unexpected SQL: {sql[:80]}")


#: The answer of the feature check for each member, as a caller passes it
#: (``studio_held``). A member not named holds the feature.
_HELD: dict[str, bool | None] = {}


@pytest.fixture
def studio() -> dict[str, bool | None]:
    """The answer of ``members_holding_studio`` for each member. The caller
    asks it and passes it to the gate."""
    _HELD.clear()
    yield _HELD
    _HELD.clear()


def _gate(db: FakeDB, member: Any, **kw: Any) -> Any:
    """The gate as a caller calls it: with the feature answer of *member*."""
    kw.setdefault("studio_held", _HELD.get(str(member or "").strip().lower(), True))
    return asyncio.run(code_right.code_refusal(db, member, **kw))


def _doc(writers: list[str], paused: bool = False) -> dict[str, Any]:
    return {"writers": writers, "paused_at": "2026-12-01T00:00:00+00:00" if paused else None,
            "paused_by": ADMIN if paused else None}


# ── 1. Off by default ──────────────────────────────────────────────────────


def test_the_code_right_is_off_by_default(studio: dict[str, bool | None]) -> None:
    db = FakeDB()
    for member in (ADMIN, ANA, GUS, OUT):
        assert _gate(db, member) == "code_off", member
    assert _gate(db, ADMIN, studio_held=True) == "code_off"
    # An empty list that an admin stored is off too.
    assert _gate(FakeDB(_doc([])), ANA) == "code_off"


def test_the_two_refusals_are_codes_of_the_golden_table() -> None:
    assert code_right.CODE_OFF in ERROR_CODES
    assert code_right.CODE_PAUSED in ERROR_CODES


# ── 2. The list ────────────────────────────────────────────────────────────


def test_a_member_named_by_email_or_by_a_group_may_write_code(
        studio: dict[str, bool | None]) -> None:
    db = FakeDB(_doc([ANA, "group:coders"]), groups={GUS: ["group:coders"],
                                                    OUT: ["group:sales"]})
    assert _gate(db, ANA) is None
    assert _gate(db, ANA.upper()) is None
    assert _gate(db, GUS) is None
    assert _gate(db, OUT) == "code_off"


def test_a_member_who_leaves_the_group_is_refused_at_the_next_call(
        studio: dict[str, bool | None]) -> None:
    db = FakeDB(_doc(["group:coders"]), groups={GUS: ["group:coders"]})
    assert _gate(db, GUS) is None
    db.groups[GUS] = []
    assert _gate(db, GUS) == "code_off"


def test_the_groups_are_read_at_each_call_with_the_one_query(
        studio: dict[str, bool | None]) -> None:
    db = FakeDB(_doc(["group:coders"]), groups={GUS: ["group:coders"]})
    _gate(db, GUS)
    _gate(db, GUS)
    want = " ".join(projects_core._MY_GROUPS_SQL.split())
    assert db.sql.count(want) == 2


@pytest.mark.parametrize("state", [False, None])
def test_an_inactive_member_or_one_without_studio_is_refused(
        studio: dict[str, bool | None], state: bool | None) -> None:
    db = FakeDB(_doc([ANA, "group:coders"]), groups={GUS: ["group:coders"]})
    studio[ANA] = state
    studio[GUS] = state
    assert _gate(db, ANA) == "code_off"
    assert _gate(db, GUS) == "code_off"
    assert _gate(db, ANA, studio_held=False) == "code_off"


def test_the_caller_must_pass_the_feature_answer() -> None:
    """Finding 6: the gate opens no second pool connection. ``studio_held``
    has no default, and the store does not import the resolver."""
    param = inspect.signature(code_right.code_refusal).parameters["studio_held"]
    assert param.default is inspect.Parameter.empty
    assert param.kind is inspect.Parameter.KEYWORD_ONLY
    assert not hasattr(code_right, "members_holding_studio")
    with pytest.raises(TypeError):
        asyncio.run(code_right.code_refusal(FakeDB(_doc([ANA])), ANA))
    db = FakeDB(_doc([ANA]))
    assert _gate(db, ANA, studio_held=True) is None
    assert _gate(db, ANA, studio_held=False) == "code_off"
    assert _gate(db, ANA, studio_held=None) == "code_off"


# ── 3. The switch ──────────────────────────────────────────────────────────


def test_the_org_code_switch_stops_each_code_path(studio: dict[str, bool | None]) -> None:
    """The gate half. G8, G16, L1 and B5 call this gate (J7.md, deferred)."""
    db = FakeDB(_doc([ANA, "group:coders"]), groups={GUS: ["group:coders"]})
    assert (_gate(db, ANA), _gate(db, GUS), _gate(db, OUT)) == (None, None, "code_off")
    asyncio.run(code_right.pause_code(db, by=ADMIN))
    for member in (ANA, GUS, OUT, ADMIN):
        assert _gate(db, member) == "code_paused", member
    # The switch comes first: a member without the feature reads paused too.
    studio[OUT] = False
    assert _gate(db, OUT) == "code_paused"
    asyncio.run(code_right.resume_code(db, by=ADMIN))
    assert (_gate(db, ANA), _gate(db, GUS), _gate(db, OUT)) == (None, None, "code_off")


def test_the_switch_is_read_before_the_feature_and_the_list() -> None:
    db = FakeDB(_doc([ANA], paused=True), groups={GUS: ["group:coders"]})
    assert _gate(db, ANA, studio_held=False) == "code_paused"
    assert _gate(db, GUS, studio_held=None) == "code_paused"
    assert not any("org_group_member" in s for s in db.sql)


def test_a_paused_org_with_an_empty_list_answers_paused() -> None:
    """Finding 2: the switch comes before the check of the list."""
    db = FakeDB(_doc([], paused=True))
    for member in (ANA, ADMIN):
        assert _gate(db, member, studio_held=True) == "code_paused", member


@pytest.mark.parametrize("member", ["", None, "no-at-sign", "  "])
def test_a_paused_org_answers_paused_for_a_member_with_a_bad_address(member: Any) -> None:
    """Finding 2: the switch comes before the check of the address."""
    assert _gate(FakeDB(_doc([ANA], paused=True)), member,
                 studio_held=True) == "code_paused"


def test_a_pause_keeps_the_list_and_a_list_edit_keeps_the_pause(
        studio: dict[str, bool | None]) -> None:
    db = FakeDB(_doc([ANA]))
    asyncio.run(code_right.pause_code(db, by=ADMIN))
    asyncio.run(code_right.save_writers(db, writers=[GUS], by=ADMIN))
    assert db.row.value["writers"] == [GUS]
    assert db.row.value["paused_by"] == ADMIN and db.row.value["paused_at"]
    asyncio.run(code_right.resume_code(db, by=ADMIN))
    assert db.row.value == {"writers": [GUS], "paused_at": None, "paused_by": None}


def test_a_second_pause_keeps_the_first_time_and_writes_nothing() -> None:
    db = FakeDB(_doc([ANA], paused=True))
    old, new = asyncio.run(code_right.pause_code(db, by="other@j7a.test"))
    assert new is old
    assert not any(s.startswith("UPDATE") for s in db.sql)


def test_each_write_locks_the_row_before_it_reads() -> None:
    db = FakeDB()
    asyncio.run(code_right.save_writers(db, writers=[ANA], by=ADMIN))
    kinds = [s.split(" ")[0] for s in db.sql]
    assert kinds == ["INSERT", "SELECT", "UPDATE"], db.sql
    assert db.sql[1].endswith("FOR UPDATE")
    assert "ON CONFLICT (organization_id, key) DO NOTHING" in db.sql[0]


# ── 4. A fault never answers None ──────────────────────────────────────────


@pytest.mark.parametrize("fail", ["read", "org", "groups"])
def test_a_read_fault_never_answers_none(studio: dict[str, bool | None], fail: str) -> None:
    db = FakeDB(_doc(["group:coders"]), groups={GUS: ["group:coders"]}, fail={fail})
    assert _gate(db, GUS) == "code_off"


@pytest.mark.parametrize("value", [
    "not json",
    json.dumps(_doc([ANA])) + "x",
    [ANA],
    {"writers": ANA},
    {"writers": [ANA.upper()]},
    {"writers": ["org"]},
    {"writers": [ANA, ANA]},
    {"writers": [ANA], "paused_at": 5},
    {"writers": [ANA], "paused_at": ""},
    {"writers": [ANA], "paused_by": 7},
    {"writers": [7]},
])
def test_a_stored_value_of_another_shape_never_answers_none(
        studio: dict[str, bool | None], value: Any) -> None:
    db = FakeDB(value)
    assert _gate(db, ANA) == "code_off"


def test_a_session_with_no_bound_org_never_answers_none() -> None:
    """The ``not org`` guard. A listed member that the caller says holds the
    feature still gets ``code_off`` when no org is bound."""
    for org in (None, ""):
        assert _gate(FakeDB(_doc([ANA]), org=org), ANA, studio_held=True) == "code_off"


def test_a_stored_value_that_is_not_an_object_is_corrupt() -> None:
    """The ``isinstance(raw, dict)`` guard. Without it, a list raises
    ``AttributeError``, and a write answers 500, not 503."""
    for raw in ([ANA], "[1]", 5):
        with pytest.raises(code_right.CodeSettingCorrupt):
            code_right._parse(SimpleNamespace(value=raw, updated_by=None, updated_at=None))


@pytest.mark.parametrize("member", ["", None, "no-at-sign", "  "])
def test_a_member_that_is_not_an_address_is_refused(
        studio: dict[str, bool | None], member: Any) -> None:
    assert _gate(FakeDB(_doc([ANA])), member) == "code_off"


# ── 5. The store folds the subjects ────────────────────────────────────────


def test_fold_subjects_folds_and_removes_twins() -> None:
    got = code_right.fold_subjects([" Ana@J7A.test", "ana@j7a.test", "group:Coders",
                                    "group:coders", GUS])
    assert got == (ANA, "group:coders", GUS)


@pytest.mark.parametrize("bad", ["org", "", "   ", "bad@", "a b@x.test", "group:", "sales", 7])
def test_fold_subjects_refuses_a_bad_subject(bad: Any) -> None:
    with pytest.raises(code_right.CodeSettingError):
        code_right.fold_subjects([bad])


def test_fold_subjects_refuses_a_list_over_the_cap() -> None:
    with pytest.raises(code_right.CodeSettingError):
        code_right.fold_subjects([f"m{i}@j7a.test" for i in range(code_right.MAX_WRITERS + 1)])


# ── The routes ─────────────────────────────────────────────────────────────


@pytest.fixture
def api(monkeypatch: pytest.MonkeyPatch) -> SimpleNamespace:
    """The real Studio router over one fake row. ``STUDIO_ORGS`` holds every
    org. ``box.grants`` sets the caller's grants. ``box.audits`` holds each
    audit event, and ``box.sessions`` counts each session."""
    box = SimpleNamespace(db=FakeDB(), grants=["feature:studio", "admin:access:manage"],
                          audits=[], sessions=0)
    monkeypatch.setattr(get_settings(), "studio_orgs", "*")

    @contextlib.asynccontextmanager
    async def _session(*_a: Any, **_k: Any) -> Any:
        box.sessions += 1
        yield box.db

    monkeypatch.setattr(code_settings, "_tenant_session", _session)
    monkeypatch.setattr(code_settings, "record", box.audits.append)
    app = FastAPI()
    app.include_router(actions.router)
    app.dependency_overrides[get_current_user] = lambda: UserContext(
        email=ADMIN, role=UserRole.EMPLOYEE, organization_id=ORG,
        access=build_access(box.grants))
    box.client = TestClient(app, raise_server_exceptions=False)
    return box


def _put(api: SimpleNamespace, body: Any) -> Any:
    if isinstance(body, bytes | str):
        return api.client.put("/studio/settings/code", content=body,
                              headers={"content-type": "application/json"})
    return api.client.put("/studio/settings/code", json=body)


def test_get_answers_the_default_with_no_row(api: SimpleNamespace) -> None:
    r = api.client.get("/studio/settings/code")
    assert r.status_code == 200, r.text
    assert r.json()["writers"] == [] and r.json()["paused"] is False


def test_get_answers_503_on_a_fault_and_never_the_empty_default(api: SimpleNamespace) -> None:
    api.db = FakeDB(_doc([ANA]), fail={"read"})
    r = api.client.get("/studio/settings/code")
    assert r.status_code == 503
    assert r.json()["detail"]["code"] == "setting_unreadable"
    api.db = FakeDB({"writers": "x"})
    assert api.client.get("/studio/settings/code").status_code == 503


def test_put_stores_folded_subjects_with_no_twins(api: SimpleNamespace) -> None:
    r = _put(api, {"writers": [" Ana@J7A.test", "ana@j7a.test", "group:Coders",
                               "group:coders"]})
    assert r.status_code == 200, r.text
    assert r.json()["writers"] == [ANA, "group:coders"]
    assert api.db.row.value["writers"] == [ANA, "group:coders"]
    assert r.json()["changed"] is True


def test_put_takes_an_empty_list(api: SimpleNamespace) -> None:
    api.db = FakeDB(_doc([ANA]))
    r = _put(api, {"writers": []})
    assert r.status_code == 200, r.text
    assert api.db.row.value["writers"] == []


def test_each_write_answers_the_stored_writer_and_time(api: SimpleNamespace) -> None:
    """Finding 4: a write answers ``updated_by`` and ``updated_at`` of the row."""
    for send in (lambda: _put(api, {"writers": [ANA]}),
                 lambda: api.client.post("/studio/settings/code/pause"),
                 lambda: api.client.post("/studio/settings/code/resume")):
        r = send()
        assert r.status_code == 200, r.text
        assert r.json()["changed"] is True
        assert r.json()["updated_by"] == ADMIN
        assert r.json()["updated_at"] == api.db.row.updated_at.isoformat()
    assert api.client.get("/studio/settings/code").json()["updated_at"] == \
        api.db.row.updated_at.isoformat()


def test_a_write_with_no_change_answers_the_stored_time(api: SimpleNamespace) -> None:
    api.db = FakeDB(_doc([ANA]))
    r = _put(api, {"writers": [ANA]})
    assert r.json()["changed"] is False
    assert r.json()["updated_by"] == "seed@j7a.test"
    assert r.json()["updated_at"] == api.db.row.updated_at.isoformat()


def _put_if(api: SimpleNamespace, body: Any, token: str) -> Any:
    return api.client.put("/studio/settings/code", json=body, headers={"If-Match": token})


def test_put_with_the_read_time_writes(api: SimpleNamespace) -> None:
    api.db = FakeDB(_doc([ANA]))
    token = api.client.get("/studio/settings/code").json()["updated_at"]
    r = _put_if(api, {"writers": [ANA, GUS]}, token)
    assert r.status_code == 200, r.text
    assert api.db.row.value["writers"] == [ANA, GUS]
    # The quoted ETag spelling of the repo idiom is the same token.
    r = _put_if(api, {"writers": [GUS]}, f'"{r.json()["updated_at"]}"')
    assert r.status_code == 200, r.text


def test_a_stale_put_answers_412_and_writes_nothing(api: SimpleNamespace) -> None:
    """Finding 5: a stale page never puts back a writer that another admin
    removed."""
    api.db = FakeDB(_doc([ANA, GUS]))
    stale = api.client.get("/studio/settings/code").json()["updated_at"]
    assert _put(api, {"writers": [ANA]}).status_code == 200  # the other admin
    audits = len(api.audits)
    r = _put_if(api, {"writers": [ANA, GUS, OUT]}, stale)
    assert r.status_code == 412, r.text
    detail = r.json()["detail"]
    assert detail["code"] == detail["error"] == "precondition_failed"
    assert detail["current"]["writers"] == [ANA]
    assert api.db.row.value["writers"] == [ANA]
    assert len(api.audits) == audits
    # A pause moves the time too, so a token from before it is stale.
    fresh = api.client.get("/studio/settings/code").json()["updated_at"]
    assert api.client.post("/studio/settings/code/pause").status_code == 200
    assert _put_if(api, {"writers": [GUS]}, fresh).status_code == 412
    assert api.db.row.value["writers"] == [ANA]


def test_a_put_with_no_row_and_a_token_answers_412() -> None:
    db = FakeDB()
    with pytest.raises(code_right.CodeSettingStale):
        asyncio.run(code_right.save_writers(db, writers=[ANA], by=ADMIN,
                                            if_match=_now()))
    assert not any(s.startswith("UPDATE") for s in db.sql)


@pytest.mark.parametrize("token", ["yesterday", "2026-12-01T00:00:00", ""])
def test_a_bad_token_answers_400_and_opens_no_session(api: SimpleNamespace, token: str) -> None:
    r = _put_if(api, {"writers": [ANA]}, token)
    assert r.status_code == 400, r.text
    assert api.sessions == 0 and api.audits == []


@pytest.mark.parametrize("body", [
    {"writers": ["org"]},
    {"writers": [""]},
    {"writers": ["   "]},
    {"writers": ["bad@"]},
    {"writers": ["a b@x.test"]},
    {"writers": ["sales"]},
    {"writers": ["group:"]},
    {"writers": [ANA, "org"]},
    {"writers": ["x" * 400 + "@j7a.test"]},
    {"writers": "ana@j7a.test"},
    {"writers": [7]},
    {"writers": [ANA], "organization_id": ORG},
    {},
    [ANA],
    b"not json",
    b"",
])
def test_put_refuses_a_bad_body_with_422_and_writes_nothing(
        api: SimpleNamespace, body: Any) -> None:
    api.db = FakeDB(_doc([GUS]))
    r = _put(api, body)
    assert r.status_code == 422, (body, r.status_code, r.text)
    assert api.db.row.value == _doc([GUS])
    assert api.audits == []
    assert api.sessions == 0


def test_put_refuses_a_list_over_the_cap(api: SimpleNamespace) -> None:
    r = _put(api, {"writers": [f"m{i}@j7a.test" for i in range(code_right.MAX_WRITERS + 1)]})
    assert r.status_code == 422
    assert api.sessions == 0


def test_put_refuses_a_body_past_the_cap_with_413(api: SimpleNamespace) -> None:
    r = _put(api, b'{"writers": ["' + b"a" * (code_settings.MAX_BODY_BYTES + 1) + b'"]}')
    assert r.status_code == 413
    assert api.sessions == 0


@pytest.mark.parametrize("method,path", ROUTES)
def test_a_studio_member_without_the_admin_right_gets_403(
        api: SimpleNamespace, method: str, path: str) -> None:
    api.grants = ["feature:studio", "admin:members:manage", "studio:publish"]
    r = api.client.request(method, path, json={"writers": [ANA]})
    assert r.status_code == 403, (method, path, r.status_code)
    assert r.json()["detail"]["code"] == "forbidden"
    assert api.sessions == 0 and api.audits == []


@pytest.mark.parametrize("method,path", ROUTES)
def test_an_org_outside_studio_orgs_gets_404_before_the_403(
        api: SimpleNamespace, monkeypatch: pytest.MonkeyPatch, method: str, path: str) -> None:
    monkeypatch.setattr(get_settings(), "studio_orgs", "")
    for grants in (["feature:studio"], ["feature:studio", "admin:access:manage"], ["*"]):
        api.grants = grants
        r = api.client.request(method, path, content=b"not json",
                               headers={"content-type": "application/json"})
        assert r.status_code == 404, (method, path, grants, r.status_code)
        assert r.json() == {"detail": "Not found"}
    assert api.sessions == 0 and api.audits == []


@pytest.mark.parametrize("method,path", ROUTES)
def test_the_owner_passes_the_admin_gate(api: SimpleNamespace, method: str, path: str) -> None:
    api.grants = ["*"]
    r = api.client.request(method, path, json={"writers": [ANA]})
    assert r.status_code == 200, (method, path, r.status_code, r.text)


# ── 8. One audit line for each write ───────────────────────────────────────


def test_each_write_writes_one_audit_line(api: SimpleNamespace) -> None:
    assert _put(api, {"writers": [ANA]}).status_code == 200
    assert api.client.post("/studio/settings/code/pause").status_code == 200
    assert api.client.post("/studio/settings/code/resume").status_code == 200
    assert [e.action for e in api.audits] == [
        "studio.code_right.writers", "studio.code_right.pause", "studio.code_right.resume"]
    first = api.audits[0]
    assert first.actor == f"user:{ADMIN}"
    assert first.organization_id == ORG
    assert first.payload["by"] == ADMIN
    assert first.payload["old"] == {"writers": [], "paused_at": None, "paused_by": None}
    assert first.payload["new"] == {"writers": [ANA], "paused_at": None, "paused_by": None}
    pause = api.audits[1]
    assert pause.payload["old"]["paused_at"] is None
    assert pause.payload["new"]["paused_by"] == ADMIN
    assert pause.payload["new"]["writers"] == [ANA]


def test_a_write_with_no_change_writes_no_audit_line(api: SimpleNamespace) -> None:
    api.db = FakeDB(_doc([ANA], paused=True))
    r = _put(api, {"writers": ["ANA@j7a.test"]})
    assert r.status_code == 200 and r.json()["changed"] is False
    assert api.client.post("/studio/settings/code/pause").json()["changed"] is False
    assert api.audits == []
    assert not any(s.startswith("UPDATE") for s in api.db.sql)


@pytest.mark.parametrize("stored", [{"writers": "x"}, [ANA]])
def test_a_write_that_fails_writes_no_audit_line(api: SimpleNamespace, stored: Any) -> None:
    api.db = FakeDB(stored)
    assert _put(api, {"writers": [ANA]}).status_code == 503
    assert api.client.post("/studio/settings/code/pause").status_code == 503
    assert api.audits == []


def test_the_admin_and_the_org_come_from_the_session() -> None:
    src = _ROUTES.read_text(encoding="utf-8")
    assert "organization_id=str(user.organization_id)" in src
    assert "request.query_params" not in src and "request.headers" not in src


# ── 8. The scan fences ─────────────────────────────────────────────────────

_WRITERS = {"save_writers", "pause_code", "resume_code"}


def _python_files() -> list[Path]:
    out: list[Path] = []
    for top in ("apps", "packages"):
        out += [p for p in (_ROOT / top).rglob("*.py")
                if ".venv" not in p.parts and "node_modules" not in p.parts]
    return out


def writer_callers(sources: dict[str, str]) -> list[str]:
    """Each file that reaches a store writer: ``code_right.<writer>`` or an
    import of a writer from the store."""
    found: set[str] = set()
    for name, src in sources.items():
        if "code_right" not in src:
            continue
        tree = ast.parse(src)
        for node in ast.walk(tree):
            if isinstance(node, ast.Attribute) and node.attr in _WRITERS and \
                    isinstance(node.value, ast.Name) and node.value.id == "code_right":
                found.add(name)
            if isinstance(node, ast.ImportFrom) and (node.module or "").endswith("code_right") \
                    and any(a.name in _WRITERS for a in node.names):
                found.add(name)
    return sorted(found)


def test_only_the_admin_routes_call_the_store_writers() -> None:
    store = _STORE.relative_to(_ROOT).as_posix()
    sources = {p.relative_to(_ROOT).as_posix(): p.read_text(encoding="utf-8")
               for p in _python_files()}
    sources.pop(store)
    assert writer_callers(sources) == [_ROUTES.relative_to(_ROOT).as_posix()]


def test_a_second_caller_of_a_writer_fails_the_scan() -> None:
    """Non-vacuity: the scan sees both forms of a call."""
    one = {"x.py": "from gateway.studio import code_right\n"
                   "async def f(db):\n    await code_right.pause_code(db, by='a@b.c')\n"}
    two = {"y.py": "from gateway.studio.code_right import save_writers\n"}
    assert writer_callers(one) == ["x.py"]
    assert writer_callers(two) == ["y.py"]


def test_only_the_store_names_the_setting_key() -> None:
    hits = []
    for path in _python_files():
        src = path.read_text(encoding="utf-8")
        if "studio_code" not in src:
            continue
        for node in ast.walk(ast.parse(src)):
            if isinstance(node, ast.Constant) and node.value == "studio_code":
                hits.append(path.relative_to(_ROOT).as_posix())
    assert hits == [_STORE.relative_to(_ROOT).as_posix()]
    assert code_right.SETTING_KEY == "studio_code"


def test_the_store_imports_the_one_groups_query_and_never_load_org_setting() -> None:
    assert code_right._MY_GROUPS_SQL is projects_core._MY_GROUPS_SQL
    src = _STORE.read_text(encoding="utf-8")
    tree = ast.parse(src)
    names = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}
    names |= {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)}
    assert "load_org_setting" not in names and "save_org_setting" not in names
    consts = [n.value for n in ast.walk(tree) if isinstance(n, ast.Constant)
              and isinstance(n.value, str)]
    assert not any("org_group" in c for c in consts), "a copy of the groups query"


#: G8a (task 4857). The scan of acceptance 9 reads three files. For each file
#: it names the scopes that may name the gate (``code_right`` or
#: ``code_refusal``), and the scopes that may name a draft-files function
#: (``get_draft_files`` or ``save_draft_files``). A scope is a top-level
#: function, ``Class.method``, a class body (``Class``) or ``<module>``. So
#: only the two store functions call the gate, only the two file routes call
#: them, and no draft save and no publish reaches the gate through them.
#:
#: G8b (task 4858) widens the store on purpose: ``publish_version`` asks the
#: gate again for a draft that holds files, and ``rollback`` asks it for a
#: target with TS files. No other function of the store, no helper and no
#: route names the gate. A manifest publish never reaches it, because the
#: store asks only when the draft holds files (the R8 half of acceptance 9).
#:
#: G17b (task 4866) widens it once more: ``revert_to_revision`` restores the
#: files of a revision, so it asks the gate when the restored map is not empty.
#:
#: CE-3a (task 4957) moves the gate of a save into ONE private writer,
#: ``_write_draft_files``. ``save_draft_files`` (the member path) and
#: ``merge_module_files`` (the module path) are its only two callers, and the
#: scan watches both names. No route names ``merge_module_files``.
_GATE = frozenset({"code_right", "code_refusal"})
_DRAFT_FILES = frozenset({"get_draft_files", "save_draft_files"})
_PUBLISH_GATE = frozenset({"publish_version", "rollback", "revert_to_revision"})
_FILE_WRITER = "_write_draft_files"
_MODULE_MERGE = "merge_module_files"
#: The names that the scan watches as a draft-files function.
_WATCHED_FILES = _DRAFT_FILES | {_FILE_WRITER, _MODULE_MERGE}
#: The store scopes that name the gate.
#: L1b (task 4877) widens the store gate by ONE scope: ``screen_paused``, the
#: pause read of the viewer screen route. It reads ``read_setting`` only and
#: never ``code_refusal``, and no draft save or publish calls it.
#: ONE-3 (task 5275, ``ai_studio.md`` §6.5 rule 5) widens it by ONE more scope:
#: ``save_draft_tree``, the save of the draft as a folder. It asks the gate only
#: when the file map changed and is not empty, so a member without the code
#: right still saves ``app.json``.
_TREE_SAVE = "save_draft_tree"
#: STU-ONE-5 review P2b widens it by ONE more scope: ``tree_code_refusal``,
#: the gate of ``save_draft_tree`` for the two folder checks. It writes
#: nothing, so a check and a push agree.
_TREE_CHECK = "tree_code_refusal"
#: STU-MCP S3d (task 6516) adds one scope: ``make_live``, the press on a prepared
#: version. It asks the gate again, because the right can go after the prepare.
_MAKE_LIVE = "make_live"
_STORE_GATE = (frozenset({"get_draft_files", _FILE_WRITER, "screen_paused", _TREE_SAVE,
                          _TREE_CHECK, _MAKE_LIVE})
               | _PUBLISH_GATE)
_PACKAGES = "apps/services/gateway/gateway/routes/studio/packages.py"
_PACKAGES_STORE = "apps/services/gateway/gateway/studio/packages_store.py"
_OBJECTS_STORE = "apps/services/gateway/gateway/studio/objects_store.py"
#: G16a (task 4787) widens the scan by exactly ONE scope: the read route
#: ``get_my_code_right`` of ``routes/studio/code_settings.py``. That file names
#: the module ``code_right`` in many scopes (the admin routes read and write
#: the setting), so for that file the scan watches ``code_refusal`` alone.
_CODE_SETTINGS = "apps/services/gateway/gateway/routes/studio/code_settings.py"
#: CE-3b-1 (task 4958) widens the scan by ONE file: the build engine. Its
#: Studio form reads the draft before the card (``_studio_draft_refusal``,
#: through ``get_draft_files``) and writes the module after a good smoke run
#: (``_studio_merge``, through ``merge_module_files``). No other scope of it
#: names a draft-files function, and none names the gate.
_USER_TOOL_BUILD = "packages/acb_skills/acb_skills/user_tool_build.py"
#: G16c-1 (task 4902) widens the routes by ONE scope: ``_checked_draft``, the
#: read of the draft of the two check routes. It reads the answer of the gate
#: through ``get_draft_files`` and names no gate itself.
_CHECK_READ = "_checked_draft"
#: Task 5554 (STU-CF-EX) widens the routes by ONE scope: ``_create_template_draft``, the install
#: of a reference app. It saves and reads the draft files through ``save_draft_files`` and
#: ``get_draft_files``, so the store asks the gate, and it names no gate itself.
_TEMPLATE_DRAFT = "_create_template_draft"
#: STU-ISO-1: the session function of the route ``save_draft_files``.
_FILES_SAVE = "_put_files"
_SCAN: dict[str, tuple[frozenset[str], frozenset[str]]] = {
    # (the scopes that name the gate, the scopes that name a draft-files function)
    _PACKAGES: (frozenset(), frozenset({"get_draft_files", _FILES_SAVE, _CHECK_READ, _TEMPLATE_DRAFT})),
    _PACKAGES_STORE: (_STORE_GATE, frozenset({"save_draft_files", _MODULE_MERGE})),
    _OBJECTS_STORE: (frozenset(), frozenset()),
    _CODE_SETTINGS: (frozenset({"get_my_code_right"}), frozenset()),
    _USER_TOOL_BUILD: (frozenset(), frozenset({"_studio_draft_refusal", "_studio_merge"})),
}
#: The names that the scan watches as the gate, for each file. The default is
#: :data:`_GATE`.
_GATE_NAMES: dict[str, frozenset[str]] = {_CODE_SETTINGS: frozenset({"code_refusal"})}
#: The ONE import of the gate in each file: ``(file, module, name, asname, at
#: the module level)``. The admin routes import the module for the store.
_ALLOWED_GATE_IMPORTS = frozenset({
    (_PACKAGES_STORE, "gateway.studio", "code_right", None, True),
    (_CODE_SETTINGS, "gateway.studio", "code_right", None, True),
})
#: G16a. Each file of ``apps`` and ``packages`` that names ``code_refusal``:
#: the store of the gate, and the two scanned files that call it.
_GATE_FILES = frozenset({
    "apps/services/gateway/gateway/studio/code_right.py", _PACKAGES_STORE, _CODE_SETTINGS})


def _gate_imports(tree: ast.Module) -> list[tuple[str, str, str | None, bool]]:
    """Each import of the gate or of a draft-files function in *tree*, at any
    depth: ``(module, name, asname, at the module level)``."""
    top = {id(n) for n in tree.body}
    found: list[tuple[str, str, str | None, bool]] = []
    watched = _GATE | _WATCHED_FILES
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                if set(a.name.split(".")) & watched:
                    found.append(("", a.name, a.asname, id(node) in top))
        elif isinstance(node, ast.ImportFrom):
            module = node.module or ""
            for a in node.names:
                if a.name in watched or set(module.split(".")) & watched:
                    found.append((module, a.name, a.asname, id(node) in top))
    return found


def _scopes(tree: ast.Module) -> list[tuple[str, ast.AST]]:
    """The scopes of *tree*: each top-level function, each method and each
    other statement of a class body, and each other module statement. The
    imports are left out, because :func:`_gate_imports` reads them."""
    out: list[tuple[str, ast.AST]] = []
    for top in tree.body:
        if isinstance(top, ast.Import | ast.ImportFrom):
            continue
        if isinstance(top, ast.FunctionDef | ast.AsyncFunctionDef):
            out.append((top.name, top))
        elif isinstance(top, ast.ClassDef):
            for part in (*top.decorator_list, *top.bases, *top.keywords):
                out.append((top.name, part))
            for item in top.body:
                if isinstance(item, ast.FunctionDef | ast.AsyncFunctionDef):
                    out.append((f"{top.name}.{item.name}", item))
                else:
                    out.append((top.name, item))
        else:
            out.append(("<module>", top))
    return out


def _naming(src: str, names: frozenset[str]) -> set[str]:
    """Each scope of *src* that names one of *names*, or a local name that an
    import gives to one of them (``import ... as``)."""
    tree = ast.parse(src)
    watched = set(names)
    for module, name, asname, _top in _gate_imports(tree):
        if asname and (name in names or set(module.split(".")) & names
                       or set(name.split(".")) & names):
            watched.add(asname)
    found: set[str] = set()
    for scope, node in _scopes(tree):
        for sub in ast.walk(node):
            name = (sub.id if isinstance(sub, ast.Name)
                    else sub.attr if isinstance(sub, ast.Attribute) else None)
            if name in watched:
                found.add(scope)
    return found


def code_right_readers(src: str, names: frozenset[str] = _GATE) -> set[str]:
    """Each scope of *src* that names the gate (``code_right``,
    ``code_refusal`` or an alias of either). *names* narrows the watched names
    for one file (:data:`_GATE_NAMES`)."""
    return _naming(src, names)


def draft_files_callers(src: str) -> set[str]:
    """Each scope of *src* that names ``get_draft_files``,
    ``save_draft_files``, ``_write_draft_files`` or ``merge_module_files``
    (or an alias of one)."""
    return _naming(src, _WATCHED_FILES)


def bad_gate_imports(rel: str, src: str) -> list[tuple[str, str, str | None, bool]]:
    """Each import of the gate or of a draft-files function in *src* that is
    not the one allowed import."""
    return [i for i in _gate_imports(ast.parse(src)) if (rel, *i) not in _ALLOWED_GATE_IMPORTS]


def test_no_draft_save_or_publish_reads_the_code_right() -> None:
    """Acceptance 9, the scan half. Each Studio member builds with blocks
    (D180.1). The R8 half saves and publishes as a member without the right.

    G8a narrows the scan from the file to the scope. Only the store
    functions of the draft files name the gate, and only the two file routes
    name those functions. The one import of the gate is the module-level
    ``from gateway.studio import code_right`` of the store. Each other import
    of the gate fails, and an alias (``as``) fails too."""
    for rel, (gate_scopes, file_scopes) in _SCAN.items():
        src = (_ROOT / rel).read_text(encoding="utf-8")
        assert bad_gate_imports(rel, src) == [], rel
        assert code_right_readers(src, _GATE_NAMES.get(rel, _GATE)) == set(gate_scopes), rel
        assert draft_files_callers(src) == set(file_scopes), rel


def gate_files(sources: dict[str, str]) -> set[str]:
    """Each file of *sources* that names ``code_refusal`` in its syntax tree
    (a name, an attribute, a def or an import)."""
    found: set[str] = set()
    for rel, src in sources.items():
        if "code_refusal" not in src:
            continue
        for node in ast.walk(ast.parse(src)):
            name = (node.id if isinstance(node, ast.Name)
                    else node.attr if isinstance(node, ast.Attribute)
                    else node.name if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef)
                    else None)
            if name == "code_refusal" or (isinstance(node, ast.ImportFrom) and any(
                    a.name == "code_refusal" for a in node.names)):
                found.add(rel)
    return found


def test_only_the_scanned_files_name_the_gate() -> None:
    """G16a: no file outside the scan names ``code_refusal``. So a new reader
    in another file fails here, and the scan above reads each scope of the
    files that may name it."""
    sources = {p.relative_to(_ROOT).as_posix(): p.read_text(encoding="utf-8")
               for p in _python_files()}
    assert gate_files(sources) == set(_GATE_FILES)


def test_a_second_reader_of_the_gate_fails_the_scan() -> None:
    """G16a non-vacuity: a call of the gate in an admin route of
    ``code_settings.py``, an alias import there, and a reader in a new file
    each fail."""
    src = (_ROOT / _CODE_SETTINGS).read_text(encoding="utf-8")
    head = "    _admin_gate(user)\n    try:\n        async with _tenant_session() as db:\n"
    assert src.count(head) == 1
    mutated = src.replace(head, head + "            await code_right.code_refusal("
                                       "db, user.email, studio_held=True)\n", 1)
    readers = code_right_readers(mutated, _GATE_NAMES[_CODE_SETTINGS])
    assert readers == {"get_my_code_right", "get_code_setting"}
    aliased = "from gateway.studio.code_right import code_refusal as _cr\n" + src
    assert bad_gate_imports(_CODE_SETTINGS, aliased) == [
        ("gateway.studio.code_right", "code_refusal", "_cr", True)]
    other = {"apps/x.py": "from gateway.studio import code_right\n"
                          "async def f(db):\n"
                          "    return await code_right.code_refusal(db, 'a@b.c', studio_held=True)\n"}
    assert gate_files(other) == {"apps/x.py"}


def _store_src() -> str:
    return (_ROOT / _PACKAGES_STORE).read_text(encoding="utf-8")


_UPDATE_MANIFEST_BODY = ("    encoded = await studio_child.manifest(manifest, held=asked, package_id=pid)\n"
                         "    current = await get_package(")


def _in_update_manifest(src: str, line: str) -> str:
    assert src.count(_UPDATE_MANIFEST_BODY) == 1
    return src.replace(_UPDATE_MANIFEST_BODY, line + "\n" + _UPDATE_MANIFEST_BODY, 1)


def test_a_manifest_save_that_reads_the_code_right_fails_the_scan() -> None:
    """Non-vacuity: a call of the gate in ``update_manifest`` is a reader."""
    mutated = _in_update_manifest(
        _store_src(), "    await code_right.code_refusal(db, m, studio_held=True)")
    assert "update_manifest" in code_right_readers(mutated)


def test_an_aliased_import_of_the_gate_fails_the_scan() -> None:
    """Non-vacuity: ``from gateway.studio.code_right import code_refusal as
    _cr`` and a call of ``_cr`` in ``update_manifest``. The import fails, and
    the call is a reader too."""
    src = _in_update_manifest(_store_src(), "    await _cr(db, m, studio_held=True)")
    names = "from gateway.studio import code_right, data_backups, objects_store, tool_gaps\n"
    src = src.replace(names, names +
                      "from gateway.studio.code_right import code_refusal as _cr\n", 1)
    assert "_cr" in src and "code_refusal as _cr" in src
    assert bad_gate_imports(_PACKAGES_STORE, src) == [
        ("gateway.studio.code_right", "code_refusal", "_cr", True)]
    assert "update_manifest" in code_right_readers(src)
    # The routes file: any import of the gate fails, with or without an alias.
    routes = (_ROOT / _PACKAGES).read_text(encoding="utf-8")
    for line in ("from gateway.studio import code_right\n",
                 "from gateway.studio import code_right as _gate\n",
                 "import gateway.studio.code_right as _gate\n"):
        assert bad_gate_imports(_PACKAGES, line + routes), line


def test_a_class_method_or_module_code_that_reads_the_gate_fails_the_scan() -> None:
    """Non-vacuity: the scan reads a class body and the module level too."""
    base = _store_src()
    method = base + ("\n\nclass _Probe:\n    async def run(self, db):\n"
                     "        return await code_right.code_refusal(db, 'a@b.c', studio_held=True)\n")
    assert "_Probe.run" in code_right_readers(method)
    body = base + "\n\nclass _Probe2:\n    gate = code_right.code_refusal\n"
    assert "_Probe2" in code_right_readers(body)
    module = base + "\n_GATE = code_right.code_refusal\n"
    assert "<module>" in code_right_readers(module)


def test_the_g8b_widening_is_exact_and_each_other_store_function_still_fails() -> None:
    """Non-vacuity of the G8b widening. The store names the gate in exactly
    the scopes of ``_STORE_GATE`` (G17b adds ``revert_to_revision``, ONE-3 adds
    ``save_draft_tree``). A call of the gate in another store function (the helper of
    the version INSERT, ``persist_tool``, ``approve_version`` or the shared
    file check) is a reader that the scan names. A gate dropped from
    ``publish_version`` or ``rollback`` also changes the set, so the scan
    names that too."""
    src = _store_src()
    assert code_right_readers(src) == set(_STORE_GATE)
    for fn, anchor in (
            ("_append_version", "    params: dict[str, Any] = {\n        \"id\": pid, \"manifest\""),
            ("persist_tool", "    m = _member(member)\n    known = _catalog(catalog)\n"),
            ("approve_version", "    a = _member(approver)\n")):
        assert src.count(anchor) == 1, fn
        mutated = src.replace(anchor, "    code_right.code_refusal\n" + anchor, 1)
        assert fn in code_right_readers(mutated), fn
    # The gate dropped from publish_version: the set changes, and the scan fails.
    call = "            refusal = await code_right.code_refusal(db, m, studio_held=studio_held)\n"
    assert src.count(call) == 1, "publish_version holds the one deeper call"
    dropped = src.replace(call, "            refusal = None\n", 1)
    assert "publish_version" not in code_right_readers(dropped)
    # A route that names the gate fails: the routes file names it nowhere.
    routes = (_ROOT / _PACKAGES).read_text(encoding="utf-8")
    probe = routes.replace("    held = await _studio_held(user)\n    async with _tenant_session() as db:\n"
                           "        with _store_errors():\n            if first_of",
                           "    held = await _studio_held(user)\n    _g = store.code_right\n"
                           "    async with _tenant_session() as db:\n"
                           "        with _store_errors():\n            if first_of", 1)
    assert probe != routes
    assert "_publish_draft" in code_right_readers(probe)


def test_a_manifest_save_through_get_draft_files_fails_the_scan() -> None:
    """Non-vacuity: ``update_manifest`` that calls ``get_draft_files`` reaches
    the gate through it, so the scan names it."""
    mutated = _in_update_manifest(
        _store_src(), "    await get_draft_files(db, m, pid, studio_held=True)")
    assert "update_manifest" in draft_files_callers(mutated)
    routes = (_ROOT / _PACKAGES).read_text(encoding="utf-8")
    called = routes.replace("async def _publish_draft(", "async def _publish_draft_probe():\n"
                            "    return store.save_draft_files\n\n\nasync def _publish_draft(", 1)
    assert called != routes
    assert "_publish_draft_probe" in draft_files_callers(called)


def module_writers(src: str) -> dict[str, list[object]]:
    """Each scope of *src* that calls ``_write_draft_files``, with the value
    of its ``modules`` keyword (a constant, or the source text)."""
    found: dict[str, list[object]] = {}
    for scope, node in _scopes(ast.parse(src)):
        for sub in ast.walk(node):
            if not (isinstance(sub, ast.Call) and isinstance(sub.func, ast.Name)
                    and sub.func.id == _FILE_WRITER):
                continue
            value = next((k.value for k in sub.keywords if k.arg == "modules"), None)
            found.setdefault(scope, []).append(
                value.value if isinstance(value, ast.Constant) else ast.unparse(value)
                if value is not None else None)
    return found


def test_only_the_merge_writes_a_module() -> None:
    """CE-3a decision 4 (R7 fence). ``save_draft_files`` calls the writer with
    ``modules=False``, and only ``merge_module_files`` passes ``modules=True``.
    No other store scope calls the writer. CE-3b-1 (task 4958) widens the
    list by ONE file: the build engine ``user_tool_build.py`` is the one
    caller of ``merge_module_files`` outside the store, and only its scope
    ``_studio_merge`` names it (the scan of :data:`_SCAN`). No route names
    it."""
    src = _store_src()
    assert module_writers(src) == {"save_draft_files": [False], _MODULE_MERGE: [True]}
    sources = {p.relative_to(_ROOT).as_posix(): p.read_text(encoding="utf-8")
               for p in _python_files()}
    naming = {rel for rel, text_ in sources.items() if _MODULE_MERGE in text_}
    assert naming == {_PACKAGES_STORE, _USER_TOOL_BUILD}
    engine = sources[_USER_TOOL_BUILD]
    assert _naming(engine, frozenset({_MODULE_MERGE})) == {"_studio_merge"}


def test_a_second_module_writer_fails_the_fence() -> None:
    """Non-vacuity: ``save_draft_files`` with ``modules=True``, or a new
    store function that calls the writer, changes the map."""
    src = _store_src()
    flag = "modules=False)"
    assert src.count(flag) == 1
    opened = src.replace(flag, flag.replace("modules=False", "modules=True"), 1)
    assert module_writers(opened)["save_draft_files"] == [True]
    extra = src + ("\n\nasync def _probe(db):\n"
                   "    return await _write_draft_files(db, 'a@b.c', 'x', {}, author=None, "
                   "expected_hash=None, studio_held=True, modules=True)\n")
    assert "_probe" in module_writers(extra)
    routes = (_ROOT / _PACKAGES).read_text(encoding="utf-8")
    probe = routes + "\n\nasync def _probe():\n    return store.merge_module_files\n"
    assert "_probe" in draft_files_callers(probe)


#: CE-3c (task 5021). The two statements that write ``apps.draft_files``.
_DRAFT_FILE_WRITES = frozenset({"_DRAFT_FILES_UPDATE_SQL", "_DRAFT_FILES_ROLLBACK_SQL"})
#: CE-3c. The store scopes that may name one of :data:`_DRAFT_FILE_WRITES`.
#: ``_check_restored_files`` checks and never writes, so it is not here.
#: ONE-3 (task 5275): ``save_draft_tree`` writes the files of a folder save,
#: after the module check, the gate and ``check_draft_files`` of rule 5.
_DRAFT_FILE_WRITERS = frozenset({_FILE_WRITER, "revert_to_revision", "rollback", _TREE_SAVE})
#: CE-3c review. An UPDATE of ``apps`` that sets ``draft_files``, in any
#: case, with an alias or not. The table may carry ``ONLY``, the schema
#: ``public`` and double quotes. ``apps_x`` and ``app_versions`` do not match.
_DRAFT_FILES_WRITE_RE = re.compile(
    r'UPDATE\s+(?:ONLY\s+)?(?:(?:"public"|public)\s*\.\s*)?(?:"apps"|apps\b)'
    r"[^;]*?\bSET\b[^;]*?\bdraft_files\b",
    re.IGNORECASE | re.DOTALL)


def draft_file_write_scopes(src: str) -> set[str]:
    """Each scope of *src* that reads one of :data:`_DRAFT_FILE_WRITES` (a
    name or an attribute). The module-level definition of a constant is a
    store, not a read, so it does not count."""
    found: set[str] = set()
    for scope, node in _scopes(ast.parse(src)):
        for sub in ast.walk(node):
            if (isinstance(sub, ast.Name) and isinstance(sub.ctx, ast.Load)
                    and sub.id in _DRAFT_FILE_WRITES) or (
                    isinstance(sub, ast.Attribute) and sub.attr in _DRAFT_FILE_WRITES):
                found.add(scope)
    return found


def _string_text(node: ast.AST) -> str | None:
    """The text of a string expression: a literal, an f-string (each value
    reads as a space) or a ``+`` of the two. None for any other node."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.JoinedStr):
        return "".join(v.value if isinstance(v, ast.Constant) else " " for v in node.values)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        left, right = _string_text(node.left), _string_text(node.right)
        return None if left is None or right is None else left + right
    return None


def draft_file_write_literals(src: str) -> set[str]:
    """Each string expression of *src* that matches
    :data:`_DRAFT_FILES_WRITE_RE`, by its owner. A module-level assignment
    names its target, and each other place names its scope. A docstring
    does not count. The scan reads every literal, not only ``_*_SQL``.

    It catches each literal form of the table: ``apps``, ``"apps"``,
    ``public.apps`` and ``ONLY apps``. A static scan cannot see a table name
    that the code builds at run time, such as ``f"UPDATE {T} ..."`` or ``%``
    formatting. That form stays out of reach of this fence."""
    found: set[str] = set()
    for scope, node in _scopes(ast.parse(src)):
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant):
            continue
        targets = ([t.id for t in node.targets if isinstance(t, ast.Name)]
                   if scope == "<module>" and isinstance(node, ast.Assign) else [])
        docs = {id(b.value) for sub in ast.walk(node)
                if isinstance(sub, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef)
                for b in sub.body[:1] if isinstance(b, ast.Expr)}
        covered: set[int] = set()
        for sub in ast.walk(node):
            if id(sub) in covered or id(sub) in docs:
                continue
            text_ = _string_text(sub)
            if text_ is None:
                continue
            covered.update(id(d) for d in ast.walk(sub))
            if _DRAFT_FILES_WRITE_RE.search(text_):
                found.update(targets or [scope])
    return found


def files_writing_draft_files(sources: dict[str, str]) -> set[str]:
    """Each file of *sources* that names one of :data:`_DRAFT_FILE_WRITES`,
    or holds a string that matches :data:`_DRAFT_FILES_WRITE_RE`."""
    found: set[str] = set()
    for rel, src in sources.items():
        named = any(n in src for n in _DRAFT_FILE_WRITES)
        if named or ("draft_files" in src.lower() and draft_file_write_literals(src)):
            found.add(rel)
    return found


@pytest.mark.parametrize("sql", [
    "UPDATE apps SET draft_files = NULL", "update apps a set name = 'x', draft_files = null",
    "UPDATE public.apps SET draft_files = NULL", 'UPDATE "apps" SET draft_files = NULL',
    'UPDATE "public"."apps" SET draft_files = NULL', "UPDATE ONLY apps SET draft_files = NULL",
    "UPDATE ONLY public . apps SET draft_files = NULL"])
def test_the_draft_files_pattern_matches_each_literal_form(sql: str) -> None:
    assert _DRAFT_FILES_WRITE_RE.search(sql)


@pytest.mark.parametrize("sql", [
    "UPDATE apps_x SET draft_files = NULL", "UPDATE app_versions SET files = NULL",
    "SELECT draft_files FROM apps", "UPDATE apps SET name = 'x'; SELECT draft_files FROM apps"])
def test_the_draft_files_pattern_skips_other_tables_and_reads(sql: str) -> None:
    assert not _DRAFT_FILES_WRITE_RE.search(sql)


def test_only_listed_scopes_write_draft_files() -> None:
    """CE-3c (R7 fence). Only ``_write_draft_files``, ``revert_to_revision``
    and ``rollback`` name a statement that writes ``draft_files``. No other
    string of the store, a literal inside a function or a constant of any
    name, writes ``draft_files``. No other file of ``apps`` or ``packages``
    names the two statements or holds such a string. So each write of the
    draft passes the checks of one of the listed scopes."""
    src = _store_src()
    assert draft_file_write_scopes(src) == set(_DRAFT_FILE_WRITERS)
    assert draft_file_write_literals(src) == set(_DRAFT_FILE_WRITES)
    sources = {p.relative_to(_ROOT).as_posix(): p.read_text(encoding="utf-8")
               for p in _python_files()}
    assert files_writing_draft_files(sources) == {_PACKAGES_STORE}


def test_an_unlisted_draft_files_writer_fails_the_fence() -> None:
    """Non-vacuity of the CE-3c fence. Each probe below fails it: a new store
    function that runs ``_DRAFT_FILES_UPDATE_SQL``, a write added inside
    ``_check_restored_files``, an inline ``text(...)`` UPDATE, a constant
    with no ``_SQL`` suffix, an alias (``UPDATE apps a SET``), lower case,
    and another file that holds the statement or imports a constant."""
    src = _store_src()
    probe = src + ("\n\nasync def _probe(db):\n"
                   "    await db.execute(text(_DRAFT_FILES_UPDATE_SQL), {})\n")
    assert "_probe" in draft_file_write_scopes(probe)
    head = "    if not restored:\n        return\n"
    assert src.count(head) == 1
    inside = src.replace(head, head + "    await db.execute(text(_DRAFT_FILES_ROLLBACK_SQL), {})\n", 1)
    assert "_check_restored_files" in draft_file_write_scopes(inside)
    known = set(_DRAFT_FILE_WRITES)
    for extra, owner in (
            ("async def _inline(db):\n    await db.execute(text("
             "\"UPDATE apps SET draft_files = NULL WHERE id = :id\"))\n", "_inline"),
            ("_PROBE = (\"UPDATE apps a \"\n    f\"SET draft_files = NULL WHERE "
             "a.organization_id = {_BOUND_ORG}\")\n", "_PROBE"),
            ("_LOWER_SQL = \"update apps set name = 'x', draft_files = null\"\n", "_LOWER_SQL"),
            ("_JOINED_SQL = \"UPDATE apps \" + \"SET draft_files = NULL\"\n", "_JOINED_SQL"),
            ("_SCHEMA_SQL = \"UPDATE public.apps SET draft_files = NULL\"\n", "_SCHEMA_SQL"),
            ("_QUOTED_SQL = 'UPDATE \"apps\" SET draft_files = NULL'\n", "_QUOTED_SQL"),
            ("_ONLY_SQL = \"UPDATE ONLY apps SET draft_files = NULL\"\n", "_ONLY_SQL")):
        assert draft_file_write_literals(src + "\n\n" + extra) == known | {owner}, owner
    other = {_PACKAGES_STORE: src,
             _PACKAGES: "from gateway.studio.packages_store import _DRAFT_FILES_ROLLBACK_SQL\n",
             "apps/x.py": "async def f(db):\n    await db.execute(text("
                          "\"UPDATE apps SET draft_files = NULL\"))\n",
             "packages/y.py": "Q = \"SELECT draft_files FROM apps\"\n"}
    assert files_writing_draft_files(other) == {_PACKAGES_STORE, _PACKAGES, "apps/x.py"}


# ── Finding 1: each statement names the bound org ──────────────────────────


def bound_org_gaps(module: Any) -> list[str]:
    """Each ``_*_SQL`` of *module* on ``org_settings`` that does not name the
    bound org beside RLS. A read, the lock and the update filter on it. The
    ensure inserts it."""
    bound = module._BOUND_ORG
    gaps = []
    for name in sorted(vars(module)):
        sql = getattr(module, name)
        if not (name.startswith("_") and name.endswith("_SQL") and isinstance(sql, str)):
            continue
        if "org_settings" not in sql:
            continue
        if sql.startswith("INSERT"):
            ok = f"VALUES ({bound}, :key" in sql
        else:
            ok = f"WHERE organization_id = {bound} AND key = :key" in sql
        if not ok:
            gaps.append(name)
    return gaps


def test_each_statement_names_the_bound_org() -> None:
    names = {n for n in vars(code_right) if n.startswith("_") and n.endswith("_SQL")
             and "org_settings" in str(getattr(code_right, n))}
    assert names == {"_READ_SQL", "_ENSURE_SQL", "_LOCK_SQL", "_UPDATE_SQL"}
    assert bound_org_gaps(code_right) == []
    assert "app.tenant_id" in code_right._BOUND_ORG


def test_a_statement_without_the_bound_org_fails_the_fence() -> None:
    """Non-vacuity: a statement that drops the clause is a gap."""
    fake = SimpleNamespace(
        _BOUND_ORG=code_right._BOUND_ORG,
        _READ_SQL=code_right._READ_SQL,
        _LOCK_SQL="SELECT value FROM org_settings WHERE key = :key FOR UPDATE",
        _UPDATE_SQL=code_right._UPDATE_SQL.replace(
            f"organization_id = {code_right._BOUND_ORG} AND ", ""),
        _ENSURE_SQL=code_right._ENSURE_SQL)
    assert bound_org_gaps(fake) == ["_LOCK_SQL", "_UPDATE_SQL"]


# ── Finding 6: each caller of the gate passes studio_held ──────────────────


def gate_calls_without_studio_held(sources: dict[str, str]) -> list[str]:
    """Each file with a call of ``code_refusal`` that does not pass
    ``studio_held`` by name. ``**kwargs`` does not count."""
    found: set[str] = set()
    for name, src in sources.items():
        if "code_refusal" not in src:
            continue
        for node in ast.walk(ast.parse(src)):
            if not isinstance(node, ast.Call):
                continue
            fn = node.func
            called = fn.attr if isinstance(fn, ast.Attribute) else getattr(fn, "id", None)
            if called != "code_refusal":
                continue
            if not any(k.arg == "studio_held" for k in node.keywords):
                found.add(name)
    return sorted(found)


def test_each_caller_of_the_gate_passes_studio_held() -> None:
    """A caller asks ``members_holding_studio`` before it opens its session,
    then passes the answer. G8, G16, L1 and B5 meet this scan."""
    sources = {p.relative_to(_ROOT).as_posix(): p.read_text(encoding="utf-8")
               for p in _python_files()}
    # This file calls the gate without the answer on purpose (the TypeError
    # test), so the scan reads the R8 file and leaves this one out.
    r8 = Path(__file__).with_name("test_studio_code_right_r8.py")
    sources[r8.name] = r8.read_text(encoding="utf-8")
    assert gate_calls_without_studio_held(sources) == []


def test_a_call_without_studio_held_fails_the_scan() -> None:
    """Non-vacuity: both forms of a call, and a ``**kwargs`` call."""
    one = {"x.py": "async def f(db):\n    await code_right.code_refusal(db, 'a@b.c')\n"}
    two = {"y.py": "async def f(db, kw):\n    await code_refusal(db, 'a@b.c', **kw)\n"}
    ok = {"z.py": "async def f(db):\n"
                  "    await code_refusal(db, 'a@b.c', studio_held=True)\n"}
    assert gate_calls_without_studio_held(one) == ["x.py"]
    assert gate_calls_without_studio_held(two) == ["y.py"]
    assert gate_calls_without_studio_held(ok) == []


def test_the_if_match_compare_is_of_instants_not_strings():
    """J7a: an equal instant in another spelling (``Z``, another offset) is the
    same time. A string compare would answer a false 412."""
    at = datetime(2026, 12, 1, 10, 30, 0, 123456, tzinfo=UTC)
    assert code_right._same_time(at.isoformat(), at)
    assert code_right._same_time(at.isoformat().replace("+00:00", "Z"), at)
    other = at.astimezone(timezone(timedelta(hours=5, minutes=30)))
    assert other.isoformat() != at.isoformat()
    assert code_right._same_time(other.isoformat(), at)
    assert not code_right._same_time((at + timedelta(microseconds=1)).isoformat(), at)
    assert not code_right._same_time(None, at)
    assert not code_right._same_time("not a time", at)


# ── Task 5540, D258: code opens to each holder of Studio (dark) ────────────


@pytest.fixture
def open_flag(monkeypatch: pytest.MonkeyPatch) -> Any:
    """``STUDIO_ORGS`` and ``STUDIO_CODE_OPEN_ORGS`` for the org of the test.
    The test sets the second one again to turn the flag off."""
    monkeypatch.setattr(get_settings(), "studio_orgs", "*")
    monkeypatch.setattr(get_settings(), "studio_code_open_orgs", ORG)

    def _set(value: str) -> None:
        monkeypatch.setattr(get_settings(), "studio_code_open_orgs", value)

    return _set


def test_the_open_flag_off_keeps_the_gate_as_before(
        studio: dict[str, bool | None], open_flag: Any) -> None:
    """Flag off: no row and an empty list are nobody, and a stored
    ``restricted: false`` opens nothing. Mutation: drop the flag check in
    ``code_open`` -> red."""
    open_flag("")
    assert _gate(FakeDB(), ANA) == "code_off"
    assert _gate(FakeDB(_doc([])), ANA) == "code_off"
    assert _gate(FakeDB({**_doc([]), "restricted": False}), ANA) == "code_off"
    db = FakeDB({**_doc([ANA]), "restricted": False})
    assert (_gate(db, ANA), _gate(db, OUT)) == (None, "code_off")


def test_the_open_flag_lets_each_studio_holder_write_code(
        studio: dict[str, bool | None], open_flag: Any) -> None:
    """Flag on, not restricted: each holder of the feature passes, with no
    read of the groups. Mutation: return None before the feature check -> red
    (the member without the feature)."""
    for value in (None, _doc([]), {**_doc([]), "restricted": False},
                  {**_doc([ANA]), "restricted": False}):
        db = FakeDB(value)
        for member in (ANA, GUS, OUT, ADMIN):
            assert _gate(db, member) is None, (value, member)
        assert not any("org_group_member" in q for q in db.sql), value
    studio[OUT] = False
    assert _gate(FakeDB(), OUT) == "code_off"
    studio[OUT] = None
    assert _gate(FakeDB(), OUT) == "code_off"
    for member in ("", None, "no-at-sign"):
        assert _gate(FakeDB(), member) == "code_off", member
    # The open default is the bound org only: another org reads as before.
    assert _gate(FakeDB(org=str(uuid.uuid4())), ANA) == "code_off"
    assert _gate(FakeDB(org=None), ANA) == "code_off"


def test_the_open_flag_keeps_the_switch_first(
        studio: dict[str, bool | None], open_flag: Any) -> None:
    """A paused org answers ``code_paused``, also when it is open."""
    for value in (_doc([], paused=True), {**_doc([], paused=True), "restricted": False}):
        for member in (ANA, OUT, "no-at-sign"):
            assert _gate(FakeDB(value), member) == "code_paused", (value, member)


def test_a_stored_list_with_names_and_no_key_is_restricted(
        studio: dict[str, bool | None], open_flag: Any) -> None:
    """The read rule. An org that named a writer before the flag keeps its
    restriction. Mutation: read an absent key as False -> red."""
    db = FakeDB(_doc([ANA, "group:coders"]), groups={GUS: ["group:coders"]})
    assert (_gate(db, ANA), _gate(db, GUS), _gate(db, OUT)) == (None, None, "code_off")
    assert code_right._parse(db.row).is_restricted is True
    assert code_right.CodeSetting().is_restricted is False


def test_a_restricted_org_reads_the_list_and_an_empty_list_is_nobody(
        studio: dict[str, bool | None], open_flag: Any) -> None:
    db = FakeDB({**_doc([]), "restricted": True})
    for member in (ANA, OUT, ADMIN):
        assert _gate(db, member) == "code_off", member
    db = FakeDB({**_doc(["group:coders"]), "restricted": True}, groups={GUS: ["group:coders"]})
    assert (_gate(db, GUS), _gate(db, OUT)) == (None, "code_off")


def test_a_fault_of_the_open_flag_never_answers_none(
        studio: dict[str, bool | None], open_flag: Any,
        monkeypatch: pytest.MonkeyPatch) -> None:
    from gateway.routes.studio import flags

    def _boom(_org: Any) -> bool:
        raise RuntimeError("flag read failed")

    monkeypatch.setattr(flags, "code_open_allowed", _boom)
    assert _gate(FakeDB(), ANA) == "code_off"
    assert _gate(FakeDB(fail={"read"}), ANA) == "code_off"


@pytest.mark.parametrize("value", [
    {"writers": [], "restricted": "yes"},
    {"writers": [], "restricted": 1},
])
def test_a_stored_restricted_of_another_type_never_answers_none(
        studio: dict[str, bool | None], open_flag: Any, value: Any) -> None:
    with pytest.raises(code_right.CodeSettingCorrupt):
        code_right._parse(SimpleNamespace(value=value, updated_by=None, updated_at=None))
    assert _gate(FakeDB(value), ANA) == "code_off"


def test_a_stored_admins_removed_key_is_ignored(
        studio: dict[str, bool | None], open_flag: Any) -> None:
    """The key of the withdrawn admins default reads with no fault, and the
    next write drops it."""
    db = FakeDB({**_doc([ANA]), "admins_removed": True})
    assert _gate(db, ANA) is None
    asyncio.run(code_right.save_writers(db, writers=[ANA, GUS], by=ADMIN))
    assert "admins_removed" not in db.row.value


def test_a_save_without_restricted_keeps_the_effective_value() -> None:
    """For an open org, a save that does not send ``restricted`` stores the
    effective value. A remove of the last name never opens the org. Off the
    flag, the stored bytes stay as today. Mutation: keep ``old.restricted``
    for an open org -> red."""
    db = FakeDB(_doc([ANA]))
    asyncio.run(code_right.save_writers(db, writers=[], by=ADMIN, open_org=True))
    assert db.row.value == {"writers": [], "paused_at": None, "paused_by": None,
                            "restricted": True}
    db = FakeDB()
    asyncio.run(code_right.save_writers(db, writers=[ANA], by=ADMIN, open_org=True))
    assert db.row.value["restricted"] is True, "a first name on an empty open list restricts"
    db = FakeDB({**_doc([]), "restricted": False})
    asyncio.run(code_right.save_writers(db, writers=[ANA, GUS], by=ADMIN, open_org=True))
    assert db.row.value["restricted"] is True
    db = FakeDB({**_doc([ANA]), "restricted": False})
    asyncio.run(code_right.save_writers(db, writers=[ANA, GUS], by=ADMIN, open_org=True))
    assert db.row.value["restricted"] is False, "an add to a kept list of an open org stays open"
    db = FakeDB({**_doc([]), "restricted": False})
    asyncio.run(code_right.save_writers(db, writers=[], by=ADMIN, open_org=True))
    assert db.row.value["restricted"] is False, "an empty save of an open org stays open"
    db = FakeDB(_doc([ANA]))
    asyncio.run(code_right.save_writers(db, writers=[], by=ADMIN))
    assert db.row.value == {"writers": [], "paused_at": None, "paused_by": None}
    with pytest.raises(code_right.CodeSettingError):
        asyncio.run(code_right.save_writers(FakeDB(), writers=[], by=ADMIN, restricted=True))


def test_restricted_survives_each_write() -> None:
    """A pause, a resume and a save off the flag keep the stored key. A
    value without the key keeps its bytes."""
    db = FakeDB()
    asyncio.run(code_right.save_writers(db, writers=[ANA], by=ADMIN, restricted=True,
                                        open_org=True))
    assert db.row.value["restricted"] is True
    asyncio.run(code_right.pause_code(db, by=ADMIN))
    assert db.row.value["restricted"] is True
    asyncio.run(code_right.resume_code(db, by=ADMIN))
    assert db.row.value["restricted"] is True
    asyncio.run(code_right.save_writers(db, writers=[ANA, GUS], by=ADMIN))
    assert db.row.value["restricted"] is True
    asyncio.run(code_right.save_writers(db, writers=[ANA], by=ADMIN, restricted=False,
                                        open_org=True))
    assert db.row.value["restricted"] is False
    assert code_right.CodeSetting(writers=(ANA,)).doc() == {
        "writers": [ANA], "paused_at": None, "paused_by": None}


def test_the_routes_send_restricted_only_with_the_flag(
        api: SimpleNamespace, open_flag: Any) -> None:
    """Flag off: no key in the answer, and a body with the key is 422 at any
    value. Flag on: the answer holds it, and a PUT sets it."""
    open_flag("")
    r = api.client.get("/studio/settings/code")
    assert r.status_code == 200 and "restricted" not in r.json()
    for value in (False, True, None):
        r = _put(api, {"writers": [], "restricted": value})
        assert r.status_code == 422 and r.json()["detail"]["code"] == "bad_body", value
    assert api.db.row is None, "a refused body writes nothing"
    r = _put(api, {"writers": [ANA]})
    assert r.status_code == 200 and "restricted" not in r.json()
    assert api.db.row.value == {"writers": [ANA], "paused_at": None, "paused_by": None}
    open_flag(ORG)
    r = api.client.get("/studio/settings/code")
    assert r.json()["restricted"] is True, "a named writer keeps the restriction"
    r = _put(api, {"writers": [ANA], "restricted": False})
    assert r.status_code == 200, r.text
    assert r.json()["restricted"] is False and r.json()["writers"] == [ANA]
    assert api.audits and api.audits[-1].payload["new"]["restricted"] is False
    r = _put(api, {"writers": [], "restricted": None})
    assert r.status_code == 422, "a null is no answer"
    # A PUT with no key keeps the open org open.
    r = _put(api, {"writers": [ANA, GUS]})
    assert r.json()["restricted"] is False
    r = _put(api, {"writers": [], "restricted": True})
    assert r.json()["restricted"] is True and r.json()["writers"] == []
    # A pause and a resume keep it, and their answers carry it.
    assert api.client.post("/studio/settings/code/pause").json()["restricted"] is True
    assert api.client.post("/studio/settings/code/resume").json()["restricted"] is True


def test_mine_answers_writable_for_a_studio_holder_of_an_open_org(
        api: SimpleNamespace, open_flag: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    """``GET /settings/code/mine``, the route that the chat reads. Flag on:
    a holder of the feature with no name on a list gets writable. Without the
    feature, or with the org paused, it does not."""
    held: dict[str, bool | None] = {"v": True}

    async def _held(_user: Any) -> bool | None:
        return held["v"]

    monkeypatch.setattr(code_settings, "_studio_held", _held)
    assert api.client.get("/studio/settings/code/mine").json() == {
        "writable": True, "code": None}
    held["v"] = False
    assert api.client.get("/studio/settings/code/mine").json() == {
        "writable": False, "code": "code_off"}
    held["v"] = True
    api.client.post("/studio/settings/code/pause")
    assert api.client.get("/studio/settings/code/mine").json() == {
        "writable": False, "code": "code_paused"}
    api.client.post("/studio/settings/code/resume")
    open_flag("")
    assert api.client.get("/studio/settings/code/mine").json() == {
        "writable": False, "code": "code_off"}
