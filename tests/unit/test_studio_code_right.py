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
9. No draft save and no publish reads the code right (scan here, the real
   calls in the R8 half).

**The mutations (R7).** The build report lists each mutation and the tests
that went red.
"""

from __future__ import annotations

import ast
import asyncio
import contextlib
import json
import uuid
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


class FakeDB:
    """One org's ``org_settings`` row and the groups of each member. *fail*
    names the reads that raise: ``read``, ``groups``, ``org``."""

    def __init__(self, value: Any = None, groups: dict[str, list[str]] | None = None,
                 org: str | None = ORG, fail: set[str] | None = None) -> None:
        self.row = None if value is None else SimpleNamespace(
            value=value, updated_by="seed@j7a.test", updated_at=None)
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
                                           updated_by=params["by"], updated_at=None)
            return _Result()
        if sql.startswith("SELECT value"):
            assert params["key"] == "studio_code"
            if "read" in self.fail:
                raise RuntimeError("setting read failed")
            return _Result(first=self.row)
        if sql.startswith("UPDATE org_settings"):
            self.row = SimpleNamespace(value=json.loads(params["value"]),
                                       updated_by=params["by"], updated_at=None)
            return _Result()
        raise AssertionError(f"unexpected SQL: {sql[:80]}")


@pytest.fixture
def studio(monkeypatch: pytest.MonkeyPatch) -> dict[str, bool | None]:
    """The answer of the feature check for each member. A member not named
    holds the feature. ``members_holding_studio`` is the one rule."""
    held: dict[str, bool | None] = {}

    async def _held(members: Any, org: str) -> dict[str, bool | None]:
        assert org == ORG
        return {str(m).lower(): held.get(str(m).lower(), True) for m in members}

    monkeypatch.setattr(code_right, "members_holding_studio", _held)
    return held


def _gate(db: FakeDB, member: str, **kw: Any) -> Any:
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


def test_a_caller_may_pass_the_feature_answer(monkeypatch: pytest.MonkeyPatch) -> None:
    async def _never(*_a: Any, **_k: Any) -> Any:
        raise AssertionError("asked the resolver")

    monkeypatch.setattr(code_right, "members_holding_studio", _never)
    db = FakeDB(_doc([ANA]))
    assert _gate(db, ANA, studio_held=True) is None
    assert _gate(db, ANA, studio_held=False) == "code_off"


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


def test_the_switch_is_read_before_the_feature_and_the_list(
        monkeypatch: pytest.MonkeyPatch) -> None:
    async def _never(*_a: Any, **_k: Any) -> Any:
        raise AssertionError("asked the resolver")

    monkeypatch.setattr(code_right, "members_holding_studio", _never)
    db = FakeDB(_doc([ANA], paused=True), groups={GUS: ["group:coders"]})
    assert _gate(db, ANA) == "code_paused"
    assert not any("org_group_member" in s for s in db.sql)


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


def test_a_session_with_no_bound_org_never_answers_none(
        studio: dict[str, bool | None]) -> None:
    assert _gate(FakeDB(_doc([ANA]), org=None), ANA) == "code_off"


def test_a_resolver_that_raises_never_answers_none(monkeypatch: pytest.MonkeyPatch) -> None:
    async def _boom(*_a: Any, **_k: Any) -> Any:
        raise RuntimeError("resolver down")

    monkeypatch.setattr(code_right, "members_holding_studio", _boom)
    assert _gate(FakeDB(_doc([ANA])), ANA) == "code_off"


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


def test_a_write_that_fails_writes_no_audit_line(api: SimpleNamespace) -> None:
    api.db = FakeDB({"writers": "x"})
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


def test_no_draft_save_or_publish_reads_the_code_right() -> None:
    """Acceptance 9, the scan half. Each Studio member builds with blocks
    (D180.1). The R8 half saves and publishes as a member without the right."""
    for rel in ("apps/services/gateway/gateway/routes/studio/packages.py",
                "apps/services/gateway/gateway/studio/packages_store.py",
                "apps/services/gateway/gateway/studio/objects_store.py"):
        src = (_ROOT / rel).read_text(encoding="utf-8")
        assert "code_right" not in src and "code_refusal" not in src, rel
