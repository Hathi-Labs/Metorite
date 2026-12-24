"""STU-CE-3b-1 — a Studio build merges a module into a real draft (R8).

Spec: ``project-docs/specs/ai_studio_rows/CE-3.md``, the section "CE-3b-1
decisions (audit of 2026-12-04)" (task 4958). Code:
``acb_skills/user_tool_build.py`` (``build_tool``, ``_studio_draft_refusal``
and ``_studio_merge``). The hermetic half is
``tests/unit/test_user_tool_build_studio.py``.

``build_tool`` runs on the fake broker and the fake model of
``test_user_tool_build.py``. The store reads and the merge are REAL:
``members_holding_studio``, ``get_draft_files`` and ``merge_module_files``
run on a phase-4 promoted scratch database as the non-privileged app role,
so FORCE RLS binds. The world, the people and the code right come from
``test_studio_publish_files_r8.py`` (G8b).

Run (a PRIVATE ladder database)::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_user_tool_build_studio_r8.py -v -rs

Without the database every test here SKIPS, and the run reads green. A skip
is not a pass. ``tests/fences.json`` names this file in ``must_run``.
"""

from __future__ import annotations

import contextlib
import uuid
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common.db import bind_tenant, release_tenant, tenant_session
from gateway.studio import packages_store as store
from sqlalchemy import text

from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_studio_publish_files_r8 import (  # noqa: F401 - fixtures
    APP,
    TOOL,
    _assert_non_priv,
    _create,
    _draft,
    _each,
    _put,
    _run,
    _sha,
    _store_publish,
    _user,
    world,
)
from tests.unit.test_user_tool_build import (
    DOOR_TOKEN,
    FakeBroker,
    bound_run,
    package_files,
    passing,
    stub_pypi,
    write_package,
)

pytestmark = _DB_GATE

MODULE = "count"


def _files() -> dict[str, str]:
    return {k: v.decode("utf-8") for k, v in package_files().items()}


def _under(name: str, files: dict[str, str]) -> dict[str, str]:
    return {f"modules/{name}/{k}": v for k, v in files.items()}


def _revs(w: Any, pid: str) -> list[tuple[Any, ...]]:
    """Each revision of a package, as the superuser, oldest first."""
    with w.p.admin_engine.connect() as c:
        return [tuple(r) for r in c.execute(text(
            "SELECT seq, author_kind, files, files_sha256 FROM studio_draft_revisions "
            "WHERE app_id = CAST(:i AS uuid) ORDER BY seq"), {"i": pid}).all()]


async def _no_mail(org: str, token_sha256: str) -> int:
    """SBX-2b-1: the run step reads the mail count. The R8 world has no Redis."""
    return 0


async def _no_dry(org: str, token_sha256: str) -> Any:
    """No dry write and no dry refusal (SBX-5c2a)."""
    from acb_auth import sandbox_dry_writes

    return sandbox_dry_writes.DryWrites()


@pytest.fixture
def builder(world: Any, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Any:  # noqa: F811
    """A driver of ``build_tool`` in a web pack turn of the orchestrator.

    The broker, the model session, the capability stores, the run rows, the
    card and the host package check are fakes. ``tenant_session`` is REAL,
    so each store read and the merge run on the database. ``drive(member,
    org, script=None, **kw)`` binds the run for *member* in *org* and calls
    ``build_tool(**kw)``. *script* runs as the build session, and the default
    writes a good package and passes one smoke round."""
    from types import SimpleNamespace

    from acb_auth import sandbox_capabilities, sandbox_door_faults, sandbox_dry_writes
    from acb_skills import ask_tools, egress, user_tool_pkgcheck
    from acb_skills import user_tool_build as ute
    from acb_skills.tool_packs import PACK_RUN_KEY
    from acb_skills.write_artifact import derive_artifact_context
    from gateway.studio import user_tool_runs
    from orchestrator import sandbox_broker as sb

    from tests.unit._sandbox_broker_fakes import configure_env

    env = configure_env(monkeypatch, tmp_path)
    s = env["settings"]
    for name, value in {"maf_coding_scope": "tools:*", "sandbox_egress_enabled": True,
                        "sandbox_egress_door_upstream": "10.0.0.5:8080",
                        "user_tool_find_enabled": True,
                        "sandbox_door_orgs": f"{world.a},{world.b}",
                        "sandbox_approval_timeout_seconds": 60}.items():
        monkeypatch.setattr(s, name, value)
    w = SimpleNamespace(cards=[], rows=[], sessions=[], broker=None)

    async def mint(**kw: Any) -> Any:
        return sandbox_capabilities.Minted(token=DOOR_TOKEN, expires_at=None)  # type: ignore[arg-type]

    async def revoke_step(**kw: Any) -> int:
        return 0

    async def door_counts(org: str, token_sha256: str) -> Any:
        return sandbox_capabilities.DoorCounts(calls=2, refusals=0)

    async def door_faults(org: str, token_sha256: str) -> int:
        return 0

    async def refusal_marked(org: str, run_id: str) -> bool:
        return False


    async def record_run(db: Any, **kw: Any) -> str:
        w.rows.append(kw)
        return "row"

    async def check_lock(lock: Any, **kw: Any) -> Any:
        return user_tool_pkgcheck.OK

    async def request_confirmation(title: str, detail: str = "", context: str = "",
                                   **kw: Any) -> bool:
        w.cards.append(title)
        return True

    async def session_is_marked(ctx: Any = None) -> bool:
        return False

    async def good(build: Any) -> None:
        passing(w.broker)
        write_package(build.tool_data / "pkg", package_files())
        await build.run_smoke()

    w.script = good

    async def session(build: Any, *, need: str, brief: str, scopes: Any) -> None:
        w.sessions.append(need)
        await w.script(build)

    monkeypatch.setattr(sandbox_capabilities, "mint", mint)
    monkeypatch.setattr(sandbox_capabilities, "revoke_step", revoke_step)
    monkeypatch.setattr(sandbox_capabilities, "door_counts", door_counts)
    monkeypatch.setattr(sandbox_capabilities, "refusal_marked", refusal_marked)
    monkeypatch.setattr(sandbox_door_faults, "door_faults", door_faults)
    monkeypatch.setattr(sandbox_door_faults, "door_mail_reads", _no_mail)
    monkeypatch.setattr(sandbox_dry_writes, "dry_writes", _no_dry)
    monkeypatch.setattr(user_tool_runs, "record_run", record_run)
    monkeypatch.setattr(user_tool_pkgcheck, "check_lock", check_lock)
    monkeypatch.setattr(ask_tools, "request_confirmation", request_confirmation)
    monkeypatch.setattr(egress, "session_is_marked", session_is_marked)
    monkeypatch.setattr(ute, "_build_session", session)
    monkeypatch.setattr(ute, "_broker", lambda: w.broker)
    # Task 5539: the resolve of the lock asks a stub of PyPI.
    stub_pypi(monkeypatch)

    @contextlib.contextmanager
    def bound(member: str, org: str) -> Any:
        thread = str(uuid.uuid4())
        token = bind_tenant(org)
        try:
            with bound_run(org, "orchestrator", member=member, thread=thread):
                derive_artifact_context(run_id="run-ce3b1", **{PACK_RUN_KEY: "key-ce3b1"})
                w.broker = FakeBroker(sb.read_tool_binding().tool_data)
                yield
        finally:
            release_tenant(token)

    def drive(member: str, org: str, script: Any = None, **kw: Any) -> str:
        w.script = script or good
        args = {"read_scopes": ["crm:read"], "brief": "Count the leads.", "module": MODULE,
                **kw}
        with bound(member, org):
            return _run(world, lambda: ute.build_tool(**args))

    w.ute, w.drive = ute, drive
    return w


# ── a. A good smoke run merges the module and one mira revision ────────────


def test_r8_a_studio_build_merges_the_module_into_the_draft(
        world, app_engine, builder) -> None:  # noqa: F811
    _assert_non_priv(app_engine)
    ana = _user("ana", world.a)
    pid = _run(world, lambda: _create(ana))
    saved = _run(world, lambda: _put(ana, pid, APP))
    before = _revs(world, pid)
    told = builder.drive(ana.email, world.a, package_id=pid,
                         based_on=saved["draft_files_sha256"])
    want = {**APP, **_under(MODULE, _files())}
    assert told == builder.ute.STUDIO_SAVED.format(
        module=MODULE, rounds=1, package=pid, based_on=_sha(want)), told
    assert builder.cards == [builder.ute.STUDIO_CARD_TITLE]
    assert _draft(world, pid) == (want, _sha(want))
    revs = _revs(world, pid)
    assert len(revs) == len(before) + 1
    assert revs[-1][1:] == ("mira", want, _sha(want))
    assert all(r["app_id"] == pid and r["gap_id"] is None for r in builder.rows)


# ── b. A failed smoke run or a stale based_on writes nothing ───────────────


def test_r8_a_failed_smoke_run_writes_nothing(world, builder) -> None:  # noqa: F811
    ana = _user("ana", world.a)
    pid = _run(world, lambda: _create(ana))
    saved = _run(world, lambda: _put(ana, pid, APP))
    before = (_draft(world, pid), _revs(world, pid))

    async def silent(build: Any) -> None:
        write_package(build.tool_data / "pkg", package_files())

    told = builder.drive(ana.email, world.a, script=silent, package_id=pid,
                         based_on=saved["draft_files_sha256"])
    assert told.startswith(f"The build of the module {MODULE} failed"), told
    assert (_draft(world, pid), _revs(world, pid)) == before


def test_r8_a_stale_based_on_and_a_race_write_nothing(world, builder) -> None:  # noqa: F811
    ana = _user("ana", world.a)
    pid = _run(world, lambda: _create(ana))
    saved = _run(world, lambda: _put(ana, pid, APP))
    sha = saved["draft_files_sha256"]
    before = (_draft(world, pid), _revs(world, pid))
    stale = builder.drive(ana.email, world.a, package_id=pid, based_on="empty")
    assert stale == builder.ute.STUDIO_STALE
    assert builder.sessions == [] and (_draft(world, pid), _revs(world, pid)) == before
    other = {"screens/App.tsx": "export default function App() { return 3 }\n"}

    async def racing(build: Any) -> None:
        passing(builder.broker)
        write_package(build.tool_data / "pkg", package_files())
        await build.run_smoke()
        moved = await _put(ana, pid, other, based_on=sha)
        assert isinstance(moved, dict), moved

    told = builder.drive(ana.email, world.a, script=racing, package_id=pid, based_on=sha)
    assert told == builder.ute.STUDIO_DRAFT_CHANGED
    assert _draft(world, pid) == (other, _sha(other))
    assert all(r[1] != "mira" for r in _revs(world, pid))


# ── c. R5: another member, another org ─────────────────────────────────────


def test_r8_another_members_or_orgs_package_is_refused_before_the_card(
        world, builder) -> None:  # noqa: F811
    ana, bob = _user("ana", world.a), _user("bob", world.a)
    bobs = _run(world, lambda: _create(bob))
    put = _run(world, lambda: _put(bob, bobs, APP))
    before = (_draft(world, bobs), _revs(world, bobs))
    as_ana = builder.drive(ana.email, world.a, package_id=bobs,
                           based_on=put["draft_files_sha256"])
    anas = _run(world, lambda: _create(ana))
    from_b = builder.drive(ana.email, world.b, package_id=anas, based_on="empty")
    assert as_ana == builder.ute.STUDIO_NOT_YOURS
    assert from_b == builder.ute.STUDIO_NOT_YOURS
    assert builder.cards == [] and builder.sessions == []
    assert (_draft(world, bobs), _revs(world, bobs)) == before
    assert _draft(world, anas) == (None, None)


# ── d. J7 and a stored tool ────────────────────────────────────────────────


def test_r8_no_code_right_is_refused_before_the_card(world, builder) -> None:  # noqa: F811
    from acb_common.studio_limits import ERROR_CODES

    out = _user("out", world.a)
    pid = _run(world, lambda: _create(out))
    told = builder.drive(out.email, world.a, package_id=pid, based_on="empty")
    assert told == builder.ute.STUDIO_CODE.format(why=ERROR_CODES["code_off"])
    assert builder.cards == [] and _draft(world, pid) == (None, None)


def test_r8_a_stored_tool_refuses_the_module(world, builder) -> None:  # noqa: F811
    ana = _user("ana", world.a)
    pid = _run(world, lambda: _create(ana))
    published = _run(world, lambda: _store_publish(world.a, ana.email, pid, TOOL))
    assert published is not None
    before = (_draft(world, pid), _revs(world, pid))
    told = builder.drive(ana.email, world.a, package_id=pid, based_on="empty")
    # Task 6028: the refusal names its next step.
    assert told == f"{store.TOOL_MODULE_REFUSED_TEXT} {builder.ute.STUDIO_TOOL_PACKAGE_NEXT}"
    # The review of CE-3b-1 moved the refusal before the card.
    assert builder.cards == [] and builder.sessions == []
    assert (_draft(world, pid), _revs(world, pid)) == before


# ── e. CE-3b-2: the catalog read of the session, on the real route ─────────


def test_r8_the_session_catalog_read_shows_only_the_members_packages(
        world, builder, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    """CE-3b-2 (task 5020). Inside a Studio build of Ana, the session tool
    ``studio_list_actions`` reads the REAL route ``GET /studio/actions`` on
    the database, as the member of the chat tools. The fake transport passes
    only the ``X-User-Email`` header and the bound org to the handler, as the
    auth layer does. Ana sees the rows of her package. Bob's package is not
    visible, by ``app`` or in the whole list.

    Mutation: let the wrapper read as another member, or drop the owner
    bound of ``packages_store._ACTIONS_SQL`` -> red."""
    import json

    import httpx
    from acb_auth import UserContext, UserRole, build_access
    from acb_common import get_settings
    from acb_common.db import current_tenant
    from acb_common.tool_refusals import data
    from acb_skills import memory_tools
    from acb_skills import studio_tools as st
    from gateway.routes.studio import actions

    monkeypatch.setattr(get_settings(), "studio_orgs", "*")
    ana, bob = _user("ana", world.a), _user("bob", world.a)
    anas = _run(world, lambda: _create(ana))
    # Bob's package has an object name of its own, so a leak of one row shows.
    secret = f"bobonly{uuid.uuid4().hex[:8]}"
    bob_row = f"object:{secret}.list"

    async def bob_package() -> str:
        token = bind_tenant(world.a)
        try:
            async with tenant_session(world.a) as db:
                made = await store.create_package(db, bob.email, {
                    "studio": 1, "id": f"{secret}-app", "name": "Bob", "purpose": "Bob only.",
                    "objects": [{"name": secret, "fields": [{"key": "t", "type": "text"}]}],
                    "actions": []}, author=store.NO_HISTORY)
            return str(made.id)
        finally:
            release_tenant(token)

    async def as_bob() -> list[str]:
        token = bind_tenant(world.a)
        try:
            body = await actions.list_actions(bob, app=None)
            return [r["id"] for r in body["actions"]]
        finally:
            release_tenant(token)

    bobs = _run(world, bob_package)
    assert bob_row in _run(world, as_bob), "non-vacuity: Bob sees his own row"
    sent: list[str] = []
    names: list[str | None] = []

    class _Route:
        def __init__(self, **_kw: Any) -> None:
            pass

        async def __aenter__(self) -> Any:
            return self

        async def __aexit__(self, *a: Any) -> bool:
            return False

        async def get(self, url: str, headers: Any = None) -> Any:
            from urllib.parse import parse_qs, urlsplit

            email = dict(headers or {})["X-User-Email"]
            sent.append(email)
            query = parse_qs(urlsplit(url).query)
            app = query.get("app", [None])[0]
            # CE-4c-1: the build session asks for own names only.
            names.append(query.get("names", [None])[0])
            user = UserContext(email=email, role=UserRole.EMPLOYEE,
                               access=build_access(["feature:studio"]),
                               organization_id=current_tenant())
            body = await actions.list_actions(user, app=app, names=names[-1])
            return httpx.Response(200, json=body, request=httpx.Request("GET", url))

    monkeypatch.setattr(st.httpx, "AsyncClient", _Route)
    seen: dict[str, Any] = {}

    def rows(answer: str) -> list[str]:
        head = builder.ute.STUDIO_READ_DATA.format(tool="studio_list_actions", result="")
        assert answer.startswith(head), answer
        framed = answer[len(head):]
        assert data(framed[1:-1]) == framed
        return [r["id"] for r in json.loads(framed[1:-1])["actions"]]

    async def reading(build: Any) -> None:
        tools = {t.name: t for t in builder.ute._studio_session_tools(build)}

        async def call(**kw: Any) -> list[str]:
            return rows(await tools["studio_list_actions"].invoke(arguments=kw,
                                                                   skip_parsing=True))

        seen["own"] = await call(app=anas)
        seen["bobs"] = await call(app=bobs, member=bob.email)
        seen["all"] = await call(limit=30, query=secret)
        seen["visit"] = await call(limit=30, query="visit")
        passing(builder.broker)
        write_package(build.tool_data / "pkg", package_files())
        await build.run_smoke()

    token = memory_tools._memory_user_id.set(ana.email)
    try:
        told = builder.drive(ana.email, world.a, script=reading, package_id=anas,
                             based_on="empty")
    finally:
        memory_tools._memory_user_id.reset(token)
    assert told.startswith(f"The module {MODULE} passed its smoke test"), told
    assert "object:visit.list" in seen["own"] and "find" in seen["own"]
    assert seen["bobs"] == [], "Bob's package is not visible to Ana"
    assert seen["all"] == [], "no row of Bob's package is in Ana's whole list"
    assert "object:visit.list" in seen["visit"], "non-vacuity: the query reads Ana's rows"
    assert sent and set(sent) == {ana.email}
    assert names and set(names) == {"own"}, names
