"""WS-STU CE-4c-2 — ``run_module`` runs an approved module as the viewer, on a real database (R8).

Spec: ``project-docs/specs/ai_studio_rows/CE-4.md``, section "CE-4c
decisions", subsection "CE-4c-2, the run entry" (task 5046). Code:
``run_module`` and ``ToolBuild.show_cards`` of
``acb_skills/user_tool_build.py``, and ``packages_store.runnable_module_files``.
The flag is ``STUDIO_MODULE_ACTIONS_ORGS``. No migration and no route.

The store read runs on a phase-4 promoted scratch database as the
non-privileged app role, so FORCE RLS binds. The broker is ``FakeBroker``,
and ``mint``, ``revoke_step``, ``door_counts`` and ``record_run`` are the
recorders of the ``engine`` fixture (``test_user_tool_build.py``). The meter
is the fake Console of ``test_sandbox_metering.py``.

Run (a PRIVATE ladder database)::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_studio_module_action_r8.py -v -rs

Without the database every test here SKIPS, and the run reads green. A skip
is not a pass. ``tests/fences.json`` names this file in ``must_run``.

**Done when (CE-4c-2).**

a. The viewer runs an approved module. The mint and the run row name the
   viewer, not the author.
b. With ``show_cards`` false, no watcher starts, and ``watch_report`` stays
   None. The recorders over ``sandbox_held.watch_held``, ``sandbox_held._act``
   and ``ask_tools.request_confirmation`` get no call.
c. The mint got a write scope, so the test is not empty. No store row changes.
d. One ``acquire_tool`` inside ``metered_step("run")``, and the run row takes
   ``step.billed``. ``run_module`` takes no member argument.
e. It refuses with no install, a version that is not approved, another org
   and the flag off. A bad hash runs nothing.
"""

from __future__ import annotations

import ast
import contextlib
import inspect
import uuid
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import db as common_db
from acb_common import get_settings
from acb_common.db import bind_tenant, release_tenant, tenant_session
from fastapi import HTTPException
from gateway.studio import packages_store as store
from sqlalchemy import text

from tests.unit._tenant_ladder import triggers_off
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_sandbox_metering import BILLED, FakeConsole, console  # noqa: F401
from tests.unit.test_studio_code_approval_r8 import _approve, _ask
from tests.unit.test_studio_package_install_r8 import _seed
from tests.unit.test_studio_publish_files_r8 import (  # noqa: F401 - fixtures
    TAG,
    _assert_non_priv,
    _create,
    _each,
    _publish,
    _run,
    _user,
    _versions,
    world,
)
from tests.unit.test_user_tool_build import (  # noqa: F401 - fixtures
    FakeBroker,
    _texts,
    _tool,
    bound_run,
    engine,
    package_files,
    passing,
)

pytestmark = _DB_GATE

ROOT = Path(__file__).resolve().parents[2]
#: The real tenant session. ``engine`` puts a fake in its place.
REAL_TENANT_SESSION = tenant_session
#: The module of each package: a valid package with one write scope of the
#: door, so the run mints a write scope. An empty lock runs no install.
MODULE = _texts(package_files(lock="", tool_json=_tool(write_scopes=["crm:write"])))
INPUTS = {"n": 3}
_KEYS = iter(range(100_000))


def _key() -> str:
    return f"/m4c{TAG}/{next(_KEYS)}"


@pytest.fixture(autouse=True)
def _flags(world: Any, monkeypatch: pytest.MonkeyPatch) -> Any:  # noqa: F811
    """Both Studio flags hold org A. Each test starts and ends with no
    install of this suite."""
    monkeypatch.setattr(get_settings(), "studio_code_approval_orgs", world.a)
    monkeypatch.setattr(get_settings(), "studio_module_actions_orgs", world.a)
    _drop_installs(world)
    yield
    _drop_installs(world)


def _drop_installs(w: Any) -> None:
    with w.p.admin_engine.begin() as c:
        c.execute(text(
            "DELETE FROM package_install WHERE app_id IN (SELECT id FROM apps "
            "WHERE owner_email LIKE :t)"), {"t": f"%.{TAG}@%"})


@pytest.fixture
def viewer(engine: Any, world: Any, monkeypatch: pytest.MonkeyPatch) -> Any:  # noqa: F811
    """The step engine of ``engine`` with the real tenant session, and the
    gate of a module run open for org A. ``v.bind(org, member)`` binds a run
    and the tenant, with a new ``FakeBroker``. The recorders over the card
    path are in ``v.cards``."""
    from types import SimpleNamespace

    from acb_skills import ask_tools, sandbox_held

    monkeypatch.setattr(common_db, "tenant_session", REAL_TENANT_SESSION)
    s = engine.settings
    monkeypatch.setattr(s, "user_tool_find_enabled", True)
    monkeypatch.setattr(s, "sandbox_door_orgs", world.a)
    cards: list[str] = []

    async def watch_held(*a: Any, **k: Any) -> Any:
        cards.append("watch_held")

    async def act(*a: Any, **k: Any) -> bool:
        cards.append("_act")
        return True

    async def request_confirmation(*a: Any, **k: Any) -> Any:
        cards.append("request_confirmation")
        return True

    monkeypatch.setattr(sandbox_held, "watch_held", watch_held)
    monkeypatch.setattr(sandbox_held, "_act", act)
    monkeypatch.setattr(ask_tools, "request_confirmation", request_confirmation)
    v = SimpleNamespace(ute=engine.ute, stores=engine.stores, cards=cards, broker=None,
                        thread="", runs=[])

    real_start = engine.ute.start_run

    @contextlib.asynccontextmanager
    async def start_run(**kw: Any) -> Any:
        async with real_start(**kw) as run:
            v.runs.append(run)
            yield run

    monkeypatch.setattr(engine.ute, "start_run", start_run)

    @contextlib.contextmanager
    def bind(org: str, member: str, tenant: str | None = None) -> Any:
        from orchestrator import sandbox_broker as sb

        v.thread = str(uuid.uuid4())
        with bound_run(org, member=member, thread=v.thread):
            v.broker = FakeBroker(sb.read_tool_binding().tool_data)
            passing(v.broker)
            monkeypatch.setattr(engine.ute, "_broker", lambda: v.broker)
            token = bind_tenant(tenant or org)
            try:
                yield v
            finally:
                release_tenant(token)

    v.bind = bind
    return v


def _acquires(v: Any) -> int:
    return sum(1 for c in v.broker.calls if c[0] == "acquire")


async def _package(w: Any, owner: Any, admin: Any, *, approve: bool = True) -> str:
    """A package of *owner* whose version 1 holds the module ``count``. With
    *approve*, it is asked and approved with its ``files_sha256`` (CE-4a)."""
    pid = await _create(owner)
    async with tenant_session(w.a) as db:
        merged = await store.merge_module_files(db, owner.email, pid, "count", MODULE,
                                                based_on=None, studio_held=True)
    published = await _publish(owner, pid, files_based_on=merged.sha256)
    assert not isinstance(published, HTTPException), published.detail
    if approve:
        asked = await _ask(owner, pid)
        assert not isinstance(asked, HTTPException), asked.detail
        approved = await _approve(admin, pid, {"files_sha256": _versions(w, pid)[0][2]})
        assert not isinstance(approved, HTTPException), approved.detail
    return pid


def _store_rows(w: Any, pid: str) -> list[str]:
    """Each row of the store for *pid*, as JSON text."""
    with w.p.admin_engine.connect() as c:
        return [str(r[0]) for r in c.execute(text(
            "SELECT to_jsonb(a)::text FROM apps a WHERE a.id = CAST(:p AS uuid) "
            "UNION ALL SELECT to_jsonb(v)::text FROM app_versions v "
            "WHERE v.app_id = CAST(:p AS uuid) "
            "UNION ALL SELECT to_jsonb(i)::text FROM package_install i "
            "WHERE i.app_id = CAST(:p AS uuid)"), {"p": pid}).all()]


def _people(w: Any) -> tuple[Any, Any, Any]:
    return _user("ana", w.a), _user("bob", w.a), _user("admin", w.a, publish_right=True)


# ── a, b, c. The viewer runs the module, with no card and no store write ───


def test_r8_the_viewer_runs_an_approved_module_with_no_card(
        world, app_engine, viewer) -> None:  # noqa: F811
    """Mutation: drop ``and self.show_cards`` from the run step -> the
    watcher starts, ``watch_held`` gets a call -> red."""
    _assert_non_priv(app_engine)
    ana, bob, admin = _people(world)

    async def setup() -> str:
        pid = await _package(world, ana, admin)
        await _seed(world.a, app=pid, scope="org", member=admin.email, key=_key())
        return pid

    pid = _run(world, setup)
    before = _store_rows(world, pid)
    with viewer.bind(world.a, bob.email):
        told = _run(world, lambda: viewer.ute.run_module(pid, "count", INPUTS))
    assert told.startswith(f"The module count of version 1 of the package {pid} ran."), told
    (mint,) = viewer.stores.mints
    assert mint["member"] == bob.email and mint["org"] == world.a
    assert mint["phase"] == "run" and mint["thread_id"] == viewer.thread
    assert tuple(mint["write_scopes"]) == ("crm:write",), "the test is not empty"
    assert (mint["app_id"], mint["version"]) == (pid, 1)
    (row,) = viewer.stores.rows
    assert row["member"] == bob.email and row["phase"] == "run"
    assert (row["app_id"], row["version"]) == (pid, 1)
    assert ana.email not in {mint["member"], row["member"]}, "never the author"
    (run,) = viewer.runs
    assert run.show_cards is False and run.watch_report is None
    assert viewer.cards == [], "no watcher, no act and no card"
    assert _acquires(viewer) == 1
    assert _store_rows(world, pid) == before, "no row of the store changes"


# ── d. The meter, through start_run ────────────────────────────────────────


def test_r8_the_run_takes_one_metered_lease_and_the_billed_credits(
        world, viewer, console: FakeConsole) -> None:  # noqa: F811
    """Mutation: open the run with its own ``acquire_tool`` outside
    ``start_run`` -> two acquires, or no record -> red."""
    from acb_auth import console_resolve
    from acb_common import bind_run_context, run_context_scope

    ana, bob, admin = _people(world)

    async def setup() -> str:
        pid = await _package(world, ana, admin)
        await _seed(world.a, app=pid, scope="org", member=admin.email, key=_key())
        return pid

    pid = _run(world, setup)
    with viewer.bind(world.a, bob.email), run_context_scope():
        bind_run_context(user=bob.email, thread_id=viewer.thread, member_verified=True)
        told = _run(world, lambda: viewer.ute.run_module(pid, "count", INPUTS))
    assert "ran." in told, told
    assert _acquires(viewer) == 1
    kinds = [b.get("kind") for p, _h, b in console.requests
             if p == console_resolve.SANDBOX_ADMIT_DOOR]
    assert kinds == ["run"], "one admit of the run step"
    assert len(console.records()) == 1
    assert [(r["phase"], r.get("credits")) for r in viewer.stores.rows] == [
        ("run", Decimal(BILLED))]


def test_run_module_takes_no_member_and_starts_only_through_start_run() -> None:
    """``run_module`` has no member parameter, names ``start_run`` and never
    names ``acquire_tool`` (gcp-sbx condition a and b)."""
    from acb_skills import user_tool_build as ute

    assert list(inspect.signature(ute.run_module).parameters) == [
        "package_id", "name", "inputs"]
    source = (ROOT / "packages/acb_skills/acb_skills/user_tool_build.py").read_text(
        encoding="utf-8")
    fn = next(n for n in ast.walk(ast.parse(source))
              if isinstance(n, ast.AsyncFunctionDef) and n.name == "run_module")
    names = {n.id for n in ast.walk(fn) if isinstance(n, ast.Name)}
    attrs = {n.attr for n in ast.walk(fn) if isinstance(n, ast.Attribute)}
    assert "start_run" in names
    assert "acquire_tool" not in names | attrs


# ── e. The refusals ────────────────────────────────────────────────────────


def _refused(v: Any, told: str) -> None:
    assert _acquires(v) == 0, told
    assert v.stores.mints == [] and v.stores.rows == [], told


def test_r8_no_install_refuses(world, viewer) -> None:  # noqa: F811
    ana, bob, admin = _people(world)
    pid = _run(world, lambda: _package(world, ana, admin))
    with viewer.bind(world.a, bob.email):
        told = _run(world, lambda: viewer.ute.run_module(pid, "count", INPUTS))
    assert told == viewer.ute.MODULE_REFUSED.format(module="count", package=pid,
                                                    why="not_found")
    _refused(viewer, told)


def test_r8_a_version_that_is_not_approved_refuses(world, viewer) -> None:  # noqa: F811
    ana, bob, admin = _people(world)

    async def setup() -> str:
        pid = await _package(world, ana, admin, approve=False)
        await _seed(world.a, app=pid, scope="org", member=admin.email, key=_key())
        return pid

    pid = _run(world, setup)
    assert _versions(world, pid)[0][3] == "auto"
    with viewer.bind(world.a, bob.email):
        told = _run(world, lambda: viewer.ute.run_module(pid, "count", INPUTS))
    assert told == viewer.ute.MODULE_REFUSED.format(module="count", package=pid,
                                                    why="not_approved")
    _refused(viewer, told)


def test_r8_another_org_refuses(world, viewer, monkeypatch) -> None:  # noqa: F811
    """A viewer of org B reads nothing of org A (RLS). A binding of org A
    with the tenant of org B refuses before any read (R5)."""
    monkeypatch.setattr(get_settings(), "studio_module_actions_orgs", "*")
    monkeypatch.setattr(get_settings(), "sandbox_door_orgs", "*")
    ana, bob, admin = _people(world)
    outsider = _user("bob", world.b)

    async def setup() -> str:
        pid = await _package(world, ana, admin)
        await _seed(world.a, app=pid, scope="org", member=admin.email, key=_key())
        return pid

    pid = _run(world, setup)
    with viewer.bind(world.b, outsider.email):
        told = _run(world, lambda: viewer.ute.run_module(pid, "count", INPUTS))
    assert told == viewer.ute.MODULE_REFUSED.format(module="count", package=pid,
                                                    why="not_found")
    _refused(viewer, told)
    with viewer.bind(world.a, bob.email, tenant=world.b):
        told = _run(world, lambda: viewer.ute.run_module(pid, "count", INPUTS))
    assert told == viewer.ute.MODULE_REFUSED_OFF
    _refused(viewer, told)


def test_r8_the_flag_off_refuses(world, viewer, monkeypatch) -> None:  # noqa: F811
    ana, bob, admin = _people(world)

    async def setup() -> str:
        pid = await _package(world, ana, admin)
        await _seed(world.a, app=pid, scope="org", member=admin.email, key=_key())
        return pid

    pid = _run(world, setup)
    monkeypatch.setattr(get_settings(), "studio_module_actions_orgs", "")
    with viewer.bind(world.a, bob.email):
        told = _run(world, lambda: viewer.ute.run_module(pid, "count", INPUTS))
    assert told == viewer.ute.MODULE_REFUSED_OFF
    _refused(viewer, told)


def test_r8_a_bad_hash_runs_nothing(world, viewer) -> None:  # noqa: F811
    """The hash of the whole version differs from ``files_sha256``. Mutation:
    drop the hash check of ``_module_copy`` -> the run starts -> red."""
    ana, bob, admin = _people(world)

    async def setup() -> str:
        pid = await _package(world, ana, admin)
        await _seed(world.a, app=pid, scope="org", member=admin.email, key=_key())
        return pid

    pid = _run(world, setup)
    # A trigger keeps the files of a stored version. ``triggers_off`` skips
    # it, so the row holds bytes that the hash does not match, as a fault at
    # rest would.
    with world.p.admin_engine.begin() as c, triggers_off(c, "app_versions"):
        c.execute(text(
            "UPDATE app_versions SET files = jsonb_set(files, '{modules/count/main.py}', "
            "'\"print(2)\"'::jsonb, false) WHERE app_id = CAST(:p AS uuid)"), {"p": pid})
    with viewer.bind(world.a, bob.email):
        told = _run(world, lambda: viewer.ute.run_module(pid, "count", INPUTS))
    assert told == viewer.ute.MODULE_REFUSED.format(module="count", package=pid,
                                                    why="files_hash_mismatch")
    _refused(viewer, told)
