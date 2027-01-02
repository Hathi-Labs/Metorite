"""WS-STU BRAIN-1: the index of Studio apps on a real database (R8).

Spec: ``project-docs/specs/ai_studio_rows/BRAIN-1.md``. FORCE RLS, two orgs,
and the world of ``test_studio_package_viewer_r8.py``: Owen owns, Ana and Ben
are in ``ops``, Cat is in ``eng``. Run it with a scratch database::

    eval "$(METORITE_SCRATCH_SLOT=<n> bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_studio_app_index_r8.py

Mutations that turn a case red:

* R1. ``app_index.index_rows``: take ``p.status`` out of the filter -> the
  archived case.
* R2. ``app_index.live_apps``: read ``list_packages`` (the draft) -> the draft
  case.
* R3. ``_tool_injection._turn_with_skills``: move the read of the index after
  ``list_loadable`` -> the fault case.
* R4. ``_tool_injection._viewer_app_skill_rows``: drop *installs* -> the case
  that counts the reads.
"""

from __future__ import annotations

import contextlib
import json
from collections.abc import Iterator
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("agent_framework", reason="MAF not installed")

from acb_common import get_settings
from acb_common.db import tenant_session
from acb_skills import tool_packs as tp
from gateway.studio import packages_store
from sqlalchemy import text

from tests.unit import test_package_skill_packs_r8 as f10
from tests.unit import test_studio_package_viewer_r8 as vr
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_package_skill_packs_r8 import vworld  # noqa: F401
from tests.unit.test_studio_package_viewer_r8 import world as _viewer_world  # noqa: F401

pytestmark = _DB_GATE

#: Words that name no app.
WORDS = "how many are open this month?"


@pytest.fixture
def iworld(vworld, monkeypatch):  # noqa: F811
    """The viewer world with the index on for org A only."""
    monkeypatch.setattr(get_settings(), "studio_app_index_orgs", vworld.a, raising=False)
    return vworld


def _index(w: Any, monkeypatch: Any, member: str, *, org: str = "", words: str = WORDS,
           allow: frozenset[str] | None = None) -> str:
    """The block that one turn of *member* gives through the real
    ``_turn_with_skills``."""
    from orchestrator import _app_index
    from orchestrator import _tool_injection as ti

    f10._as(monkeypatch, member)
    org = org or w.a
    packs = tp.with_followers({"studio"}) if allow is None else allow

    async def go() -> str:
        with f10._tenant(org), _app_index.scope() as holder:
            await ti._turn_with_skills(f10._turn(org, member, words), allow=packs)
        return holder[0] if holder else ""

    return f10._go(w, go)


def _sql(w: Any, sql: str, **args: Any) -> None:
    with w.p.admin_engine.begin() as c:
        c.execute(text(sql), args)


def test_r8_a_turn_that_names_no_app_holds_the_owned_and_the_installed_app(
    iworld, monkeypatch,
) -> None:
    w = iworld
    shared = f10._go(w, lambda: f10._shared(w, "Shared claims"))
    mine = f10._go(w, lambda: f10._own(w, vr.ANA_LOW, "My claims"))
    text_ = _index(w, monkeypatch, vr.ANA)
    for part in (shared, "Shared claims", mine, "My claims", '"objects":["claim"]',
                 "Track expense claims."):
        assert part in text_
    owner = _index(w, monkeypatch, vr.OWEN)
    assert owner.count(shared) == 1 and mine not in owner


def test_r8_another_org_and_a_member_with_no_install_get_no_line(iworld, monkeypatch) -> None:
    w = iworld
    monkeypatch.setattr(get_settings(), "studio_app_index_orgs", "*", raising=False)
    monkeypatch.setattr(get_settings(), "package_host_orgs", "*", raising=False)
    ops = f10._go(w, lambda: f10._shared(w, "Ops claims", scope="group"))
    assert ops in _index(w, monkeypatch, vr.ANA)
    assert ops not in _index(w, monkeypatch, vr.CAT)
    assert ops not in _index(w, monkeypatch, vr.ANA, org=w.b)


def test_r8_a_purpose_that_no_admin_approved_does_not_show(iworld, monkeypatch) -> None:
    w = iworld
    pid = f10._go(w, lambda: f10._shared(w, "Pending claims", review="pending"))
    got = _index(w, monkeypatch, vr.ANA)
    assert pid in got and "Track expense claims." not in got


def test_r8_a_draft_a_paused_and_an_archived_app_give_no_line(iworld, monkeypatch) -> None:
    """Mutations R1 and R2 -> red."""
    w = iworld

    async def draft() -> str:
        async with tenant_session(w.a) as db:
            made = await packages_store.create_package(
                db, vr.OWEN, f10._manifest(vr._mid(), "Only a draft"),
                author=packages_store.NO_HISTORY)
        return made.id

    only = f10._go(w, draft)
    live = f10._go(w, lambda: f10._own(w, vr.OWEN, "Live claims"))
    _sql(w, "UPDATE apps SET name = 'Renamed draft claims', manifest = jsonb_set(manifest, '{name}', "
            "'\"Renamed draft claims\"') WHERE id = CAST(:i AS uuid)", i=live)
    got = _index(w, monkeypatch, vr.OWEN)
    assert live in got and "Live claims" in got
    assert only not in got and "Renamed draft claims" not in got
    _sql(w, "UPDATE apps SET paused_at = now() WHERE id = CAST(:i AS uuid)", i=live)
    assert live not in _index(w, monkeypatch, vr.OWEN)
    _sql(w, "UPDATE apps SET paused_at = NULL, status = 'archived' "
            "WHERE id = CAST(:i AS uuid)", i=live)
    assert live not in _index(w, monkeypatch, vr.OWEN)


@contextlib.contextmanager
def _statements(w: Any, monkeypatch: Any) -> Iterator[list[str]]:
    """Each call of the two reads of the index and of the installs."""
    from gateway.package_host import resolve

    calls: list[str] = []
    live, seen = packages_store.list_live_packages, resolve.visible_installs

    async def _live(*a: Any, **k: Any) -> Any:
        calls.append("live")
        return await live(*a, **k)

    async def _seen(*a: Any, **k: Any) -> Any:
        calls.append("installs")
        return await seen(*a, **k)

    with monkeypatch.context() as m:
        m.setattr(packages_store, "list_live_packages", _live)
        m.setattr(resolve, "visible_installs", _seen)
        yield calls


def test_r8_one_turn_reads_the_installs_once_and_the_flag_off_reads_nothing_new(
    iworld, monkeypatch,
) -> None:
    """Mutation R4 -> the installs are read twice -> red."""
    w = iworld
    pid = f10._go(w, lambda: f10._shared(w, "Shared claims"))
    with _statements(w, monkeypatch) as calls:
        assert pid in _index(w, monkeypatch, vr.ANA)
    assert calls == ["installs", "live"]
    for flag, value in (("studio_app_index_orgs", ""), ("studio_app_index_orgs", w.b)):
        monkeypatch.setattr(get_settings(), flag, value, raising=False)
        with _statements(w, monkeypatch) as calls:
            assert _index(w, monkeypatch, vr.ANA) == ""
        assert calls == ["installs"]  # the read of F10b-3, as before


def test_r8_no_studio_more_and_no_package_host_close_their_half(iworld, monkeypatch) -> None:
    w = iworld
    pid = f10._go(w, lambda: f10._shared(w, "Shared claims"))
    assert _index(w, monkeypatch, vr.ANA, allow=frozenset({"studio"})) == ""
    monkeypatch.setattr(get_settings(), "package_host_orgs", "", raising=False)
    assert _index(w, monkeypatch, vr.ANA) == ""
    assert pid in _index(w, monkeypatch, vr.OWEN)


def test_r8_a_fault_of_the_skills_keeps_the_block_and_a_fault_of_the_index_keeps_the_skills(
    iworld, monkeypatch,
) -> None:
    """Mutation R3 -> red."""
    from gateway.studio import app_index, skills_store
    from orchestrator import _app_index
    from orchestrator import _tool_injection as ti

    w = iworld
    pid = f10._go(w, lambda: f10._shared(w, "Shared claims"))

    async def boom(*_a: Any, **_k: Any) -> Any:
        raise RuntimeError("secret value")

    with monkeypatch.context() as m:
        m.setattr(skills_store, "list_loadable", boom)
        assert pid in _index(w, m, vr.ANA)

    async def bad_sql(db: Any, *_a: Any, **_k: Any) -> Any:
        await db.execute(text("SELECT * FROM no_such_table"))

    with monkeypatch.context() as m:
        m.setattr(app_index, "index_rows", bad_sql)
        f10._as(m, vr.ANA)

        async def go() -> Any:
            with f10._tenant(w.a), _app_index.scope() as holder:
                turn = await ti._turn_with_skills(
                    f10._turn(w.a, vr.ANA, "show the Shared claims"),
                    allow=tp.with_followers({"studio"}))
            return list(holder), turn.skills

        holder, skills = f10._go(w, go)
    assert holder == [] and len(skills) == 1


def test_r8_the_whole_apply_holds_the_block_and_marks_no_app_turn(iworld, monkeypatch) -> None:
    """The index loads no pack, and the turn is no app turn (F10b)."""
    from orchestrator import _app_index

    w = iworld
    pid = f10._go(w, lambda: f10._shared(w, "Shared claims"))
    with _app_index.scope() as holder:
        applied, names, _persona = f10._apply(w, monkeypatch, w.a, vr.ANA, WORDS)
    assert holder and pid in holder[0]
    assert applied is None or (not applied.skills and not applied.app_records)
    assert not [n for n in names if n.startswith("studio_record")]


def test_r8_the_list_route_gives_the_installed_apps_only_for_seen_and_with_the_flag(
    iworld, monkeypatch,
) -> None:
    from gateway.routes.studio import packages as route

    w = iworld
    pid = f10._go(w, lambda: f10._shared(w, "Shared claims"))

    async def ask(scope: str | None, member: str = vr.ANA) -> Any:
        with f10._tenant(w.a):
            return await route.list_packages(scope=scope, user=f10._user(w.a, member))

    got = f10._go(w, lambda: ask("seen"))
    row = next(r for r in got["installed"] if r["id"] == pid)
    assert row == {"id": pid, "name": "Shared claims", "version": 1, "objects": ["claim"],
                   "purpose": "Track expense claims.", "access": "viewer"}
    assert "installed" not in f10._go(w, lambda: ask(None))
    assert pid not in str(f10._go(w, lambda: ask("seen", vr.OWEN))["installed"])
    monkeypatch.setattr(get_settings(), "studio_app_index_orgs", "", raising=False)
    assert f10._go(w, lambda: ask("seen")) == f10._go(w, lambda: ask(None))


def test_r8_a_slow_or_failed_read_gives_no_block_and_keeps_the_session(iworld, monkeypatch) -> None:
    """Review findings P2-3 and P3-2: the read has a time limit, the limit ends with the
    read, and a fault of the installs keeps the list of the member's own apps."""
    from gateway.package_host import resolve
    from gateway.studio import app_index
    from orchestrator import _app_index

    w = iworld
    mine = f10._go(w, lambda: f10._own(w, vr.ANA_LOW, "My claims"))

    async def read() -> tuple[list[str], str]:
        async with tenant_session(w.a) as db:
            with _app_index.scope() as holder:
                await _app_index.read(db, vr.ANA_LOW, w.a)
            left = await db.execute(text("SELECT current_setting('statement_timeout')"))
            return list(holder), str(left.scalar_one())

    held, before = f10._go(w, read)
    assert mine in held[0]

    async def slow(db: Any, *_a: Any, **_k: Any) -> Any:
        await db.execute(text("SELECT pg_sleep(5)"))

    monkeypatch.setattr(app_index, "index_rows", slow)
    monkeypatch.setattr(_app_index, "STATEMENT_MS", 50)
    held, after = f10._go(w, read)
    assert held == [] and after == before != "50ms"

    async def slow_installs(db: Any, **_k: Any) -> Any:
        await db.execute(text("SELECT pg_sleep(5)"))

    async def twice() -> Any:
        async with tenant_session(w.a) as db:
            with _app_index.scope():
                return await _app_index.read(db, vr.ANA_LOW, w.a)

    monkeypatch.setattr(resolve, "visible_installs", slow_installs)
    assert f10._go(w, twice) == []  # F10b-3 runs no second slow read
    monkeypatch.undo()

    async def broken(db: Any, **_k: Any) -> Any:
        await db.execute(text("SELECT no_such_column"))

    monkeypatch.setattr(get_settings(), "studio_orgs", "*", raising=False)
    monkeypatch.setattr(get_settings(), "package_host_orgs", "*", raising=False)
    monkeypatch.setattr(get_settings(), "studio_app_index_orgs", "*", raising=False)
    monkeypatch.setattr(resolve, "visible_installs", broken)

    async def listed() -> Any:
        token = vr.bind_tenant(w.a)
        try:
            return await vr.packages.list_packages(scope="seen", user=vr._user(w.a, vr.ANA_LOW))
        finally:
            vr.release_tenant(token)

    out = f10._go(w, listed)
    assert [p["id"] for p in out["packages"]] == [mine] and "installed" not in out


def test_r8_with_the_switch_on_an_installed_app_and_another_publisher_get_a_short_row(
        iworld, monkeypatch) -> None:
    """Task 7410. ``packages_store.version_publishers`` on the real tables. The name has more than 60
    characters. Mutations: compare with ``apps.owner_email``, or read the publisher of an installed
    app -> red."""
    w = iworld
    name = "Shared claims of each site, with the photos, the dates and the amounts"
    shared = f10._go(w, lambda: f10._shared(w, name))
    mine = f10._go(w, lambda: f10._own(w, vr.ANA_LOW, "My claims"))

    def rows() -> dict[str, dict[str, Any]]:
        got = _index(w, monkeypatch, vr.ANA)
        found = [json.loads(line) for line in got.splitlines() if line.startswith("{")]
        return {r["id"]: r for r in found if r["id"] in (shared, mine)}

    def published(pid: str, by: str) -> None:
        _sql(w, "UPDATE app_versions SET published_by = :by WHERE app_id = CAST(:i AS uuid)",
             by=by, i=pid)

    before = rows()
    assert before[shared]["name"] == name and before[shared]["purpose"] == "Track expense claims."
    monkeypatch.setattr(get_settings(), "studio_shared_text_ask_orgs", w.b, raising=False)
    assert rows() == before, "another org is on the switch"
    monkeypatch.setattr(get_settings(), "studio_shared_text_ask_orgs", w.a, raising=False)
    on = rows()
    assert on[mine] == before[mine]
    assert on[shared] == {"id": shared, "name": name[:59].rstrip() + "…", "objects": ["claim"]}
    published(shared, vr.ANA)   # the app of Owen, and Ana published the version
    published(mine, vr.OWEN)    # the app of Ana, and Owen published the version
    swapped = rows()
    assert swapped[shared] == on[shared]
    assert "purpose" not in swapped[mine] and swapped[mine]["name"] == "My claims"


def test_r8_the_publishers_of_another_org_stay_out(iworld) -> None:
    """Task 7410. The session of org B reads no version of org A."""
    w = iworld
    pid = f10._go(w, lambda: f10._shared(w, "Shared claims"))

    async def read(org: str) -> Any:
        async with tenant_session(org) as db:
            return await packages_store.version_publishers(db, [(pid, 1), (pid, 9)])

    assert f10._go(w, lambda: read(w.a)) == {(pid, 1): vr.OWEN.lower()}
    assert f10._go(w, lambda: read(w.b)) == {}
