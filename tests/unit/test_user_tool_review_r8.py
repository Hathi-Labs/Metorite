"""SBX-6b — the run read seam of a stored tool, on a real database (R8).

Spec: ``project-docs/specs/agent_sandbox.md`` §12.7 decisions 5 and 6, and
the done-when 8 to 13 of SBX-6b (task 4800). Code:
``gateway/studio/packages_store.runnable_tool_files`` and
``tool_share_open``. No migration. The hermetic half (done-when 14 and 15,
SBX-F13) is ``tests/unit/test_user_tool_review.py``.

Each read runs as the non-privileged app role of the ``promoted`` fixture
(NOSUPERUSER, NOBYPASSRLS), so FORCE RLS binds. Two orgs, and these members
of org A: the owner OWEN, ANA (an org install reaches her), BEA (a group
install), CAT (a share with people), DAN (his own private install, the
repair pin), NOR (no install) and the approver ABE. ZED is of org B. The
seeds of the members, the groups and one ``published_by`` (a repair version
of SBX-12, which no store writes yet) run as the superuser. Every other
write goes through its own store: ``packages_store``, ``package_host.store``
and ``package_host.promotion``.

Run (a PRIVATE ladder database, one R8 suite at a time, because the
``promoted`` fixture drops ``<db>_h3rls``)::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_user_tool_review_r8.py -v -rs

Without the database every test here SKIPS, and the run reads green. A skip
is not a pass. ``tests/fences.json`` names this file in ``must_run``.

The mutations (R7) are in ``MUTATIONS`` below.
"""

from __future__ import annotations

import asyncio
import copy
import hashlib
import json
import uuid
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import get_settings
from acb_common.db import tenant_session
from gateway.package_host import promotion
from gateway.package_host import store as host
from gateway.studio import packages_store as store
from sqlalchemy import text

from tests.unit._studio_approval import approve_live
from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    promoted,
)
from tests.unit.test_studio_packages_store import MANIFEST

pytestmark = _DB_GATE

TAG = uuid.uuid4().hex[:8]
OWEN = f"owen.{TAG}@sbx6b.test"
ABE = f"abe.{TAG}@sbx6b.test"
ANA = f"ana.{TAG}@sbx6b.test"
BEA = f"bea.{TAG}@sbx6b.test"
CAT = f"cat.{TAG}@sbx6b.test"
DAN = f"dan.{TAG}@sbx6b.test"
NOR = f"nor.{TAG}@sbx6b.test"
ZED = f"zed.{TAG}@sbx6b.test"
OPS = f"group:ops{TAG}"
_LIKE = f"%.{TAG}@sbx6b.test"
_GROUP_LIKE = f"%{TAG}"
_COUNTER = iter(range(10_000))
CATALOG: dict[str, str] = {}

FILES_ONE = {
    "tool.json": json.dumps({"name": "count", "scopes": ["crm.read"]}),
    "main.py": "print('one')\n",
    "requirements.lock": "requests==2.32.3\n",
}
FILES_TWO = {"tool.json": "{}", "main.py": "print('two')\n"}

MUTATIONS = """
Run on 2026-12-02 on the branch of SBX-6b. Each mutation ran the file, and
git checkout restored the code after it. Each named test went red.

* M1. runnable_tool_files skips the owner read and goes to the installs.
  test_the_owner_runs_the_live_version.
* M2. Branch 3 drops the approval check. test_an_install_runs_only_an_approved_version.
* M3. reaching_installs reads with no groups.
  test_an_install_runs_only_an_approved_version.
* M4. _not_running answers None for each state.
  test_a_pause_or_an_archive_gives_its_code.
* M5. The pin check ignores published_by.
  test_the_repair_pin_runs_the_member_s_own_version.
* M6. _not_running gives a code with no reaching install.
  test_a_paused_group_install_shows_only_to_its_group.
* M7. runnable_tool_files skips tool_share_open.
  test_with_the_share_list_empty_only_the_owner_runs.
* M8. tool_share_open reads a fixed org, not the bound org of the session.
  test_a_member_with_no_install_and_another_org_get_not_found.
"""


def _dsn(url: Any) -> str:
    return url.render_as_string(hide_password=False)


def _sha(files: dict[str, str]) -> str:
    canon = json.dumps(files, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canon.encode("utf-8")).hexdigest()


def _manifest(**patch: Any) -> dict[str, Any]:
    d = copy.deepcopy(MANIFEST)
    d["id"] = f"tool{TAG}-{next(_COUNTER)}"
    d.update(patch)
    return d


@pytest.fixture
def world(promoted, monkeypatch):  # noqa: F811
    """Org A and org B, the members and one group of org A, and the share
    list on for org A only."""
    p = promoted
    monkeypatch.setattr(get_settings(), "user_tool_share_orgs", p.org_a)
    monkeypatch.setattr(get_settings(), "self_serve_signup_enabled", "")
    with p.admin_engine.begin() as c:
        users: dict[str, str] = {}
        for email, org in ((OWEN, p.org_a), (ABE, p.org_a), (ANA, p.org_a), (BEA, p.org_a),
                           (CAT, p.org_a), (DAN, p.org_a), (NOR, p.org_a), (ZED, p.org_b)):
            users[email] = str(c.execute(text(
                "INSERT INTO app_user (email, display_name, role, status, organization_id) "
                "VALUES (:e, :e, 'employee', 'active', :org) RETURNING id"),
                {"e": email, "org": org}).scalar_one())
        gid = str(c.execute(text(
            "INSERT INTO org_group (organization_id, slug, display_name) "
            "VALUES (:org, :s, :s) RETURNING id"),
            {"org": p.org_a, "s": OPS.removeprefix("group:")}).scalar_one())
        c.execute(text(
            "INSERT INTO org_group_member (group_id, user_id, organization_id) "
            "VALUES (:g, :u, :org)"), {"g": gid, "u": users[BEA], "org": p.org_a})
    yield SimpleNamespace(p=p, a=p.org_a, b=p.org_b)
    with p.admin_engine.begin() as c:
        ids = [str(r[0]) for r in c.execute(text(
            "SELECT id FROM apps WHERE owner_email LIKE :t"), {"t": _LIKE}).all()]
        for table in ("app_audit", "app_grants", "package_install", "app_versions"):
            c.execute(text(f"DELETE FROM {table} WHERE app_id = ANY(CAST(:ids AS uuid[]))"),
                      {"ids": ids})
        c.execute(text("DELETE FROM app_audit WHERE user_email LIKE :t"), {"t": _LIKE})
        c.execute(text("DELETE FROM apps WHERE owner_email LIKE :t"), {"t": _LIKE})
        c.execute(text("DELETE FROM org_group WHERE slug LIKE :s"), {"s": _GROUP_LIKE})
        c.execute(text("DELETE FROM app_user WHERE email LIKE :e"), {"e": _LIKE})


def _go(world: Any, fn: Any) -> Any:
    async def go() -> Any:
        async with tenant_engine_scope(_dsn(world.p.app_url)):
            return await fn()
    return asyncio.run(go())


async def _tool(org: str, files: dict[str, str] = FILES_ONE) -> str:
    """A package of OWEN, with version 1 published and its files."""
    async with tenant_session(org) as db:
        pkg = await store.create_package(db, OWEN, _manifest(), author=store.NO_HISTORY)
    async with tenant_session(org) as db:
        assert await store.publish_version(db, OWEN, pkg.id, "v1", catalog=CATALOG,
                                           files=files)
    return pkg.id


async def _second(org: str, pid: str) -> None:
    """Version 2 of *pid*, with :data:`FILES_TWO`. It stays ``auto``."""
    async with tenant_session(org) as db:
        found = await store.get_package(db, OWEN, pid)
        assert found is not None
        doc = {**found.manifest, "purpose": "Two."}
        assert await store.update_manifest(db, OWEN, pid, doc, author=store.NO_HISTORY) is not None
    async with tenant_session(org) as db:
        assert await store.publish_version(db, OWEN, pid, "v2", catalog=CATALOG,
                                           files=FILES_TWO)


async def _install(org: str, pid: str, scope: str, by: str = OWEN,
                   version: int = 1) -> str:
    kind = "org" if scope == "org" else "group" if scope.startswith("group:") else "private"
    async with tenant_session(org) as db:
        made = await host.install(db, app_id=pid, version=version, scope_subject=scope,
                                  scope_kind=kind, installed_by=by, ends_at=None,
                                  contributions=[])
    return made.id


async def _share(org: str, install_id: str, people: list[str]) -> None:
    async with tenant_session(org) as db:
        await promotion.share_with_people(db, install_id=install_id, emails=people,
                                          sharer=OWEN)


async def _read(org: str, member: str, pid: str) -> Any:
    async with tenant_session(org) as db:
        return await store.runnable_tool_files(db, member, pid)


def _ran(got: Any) -> tuple[Any, ...]:
    """What runs: the version, the files, the hash, the refusal and the way."""
    return (None,) if got is None else (got.version, got.files, got.files_sha256,
                                        got.refusal, got.via)


def _run_sql(world: Any, sql: str, params: dict[str, Any]) -> None:
    with world.p.admin_engine.begin() as c:
        c.execute(text(sql), params)


# ── Done-when 8 ────────────────────────────────────────────────────────────


def test_the_owner_runs_the_live_version(world) -> None:
    """Done-when 8. The owner runs ``apps.live_version``, never the version
    of an install. An org install pins version 1 (approved), and the owner
    runs version 2 (``auto``). It holds with the share list on and off."""
    a = world.a

    async def go() -> dict[str, Any]:
        pid = await _tool(a)
        await approve_live(a, OWEN, pid, ABE)
        await _install(a, pid, "org")
        await _second(a, pid)
        on = await _read(a, OWEN, pid)
        get_settings().user_tool_share_orgs = ""
        off = await _read(a, OWEN.upper(), pid)
        return {"on": on, "off": off, "ana": await _read(a, ANA, pid)}

    out = _go(world, go)
    want = (2, FILES_TWO, _sha(FILES_TWO), None, store.VIA_OWNER)
    assert _ran(out["on"]) == want
    assert _ran(out["off"]) == want, "the owner runs with the list empty, in lower case"
    assert out["on"].status == "live" and out["on"].paused is False
    assert out["ana"] is None, "with the list off, ANA reads nothing"


# ── Done-when 9 ────────────────────────────────────────────────────────────


def test_an_install_runs_only_an_approved_version(world) -> None:
    """Done-when 9. A member reached by an org install, a group install or a
    share with people runs the installed version, only when it is
    ``approved``. Else the answer is ``not_approved``, with no files."""
    a = world.a

    async def go() -> dict[str, Any]:
        out: dict[str, Any] = {}
        approved = await _tool(a)
        await approve_live(a, OWEN, approved, ABE)
        await _install(a, approved, "org")
        await _second(a, approved)
        out["org"] = await _read(a, ANA, approved)
        group = await _tool(a)
        await approve_live(a, OWEN, group, ABE)
        await _install(a, group, OPS)
        out["group"] = await _read(a, BEA, group)
        out["group_other"] = await _read(a, ANA, group)
        shared = await _tool(a)
        await approve_live(a, OWEN, shared, ABE)
        own = await _install(a, shared, OWEN)
        await _share(a, own, [CAT])
        out["share"] = await _read(a, CAT, shared)
        out["share_other"] = await _read(a, ANA, shared)
        raw = await _tool(a)
        await _install(a, raw, OPS)
        out["group_raw"] = await _read(a, BEA, raw)
        raw_share = await _tool(a)
        mine = await _install(a, raw_share, OWEN)
        await _share(a, mine, [CAT])
        out["share_raw"] = await _read(a, CAT, raw_share)
        return out

    out = _go(world, go)
    v1 = (1, FILES_ONE, _sha(FILES_ONE), None, store.VIA_INSTALL)
    assert _ran(out["org"]) == v1, "the org install pins version 1, not the live 2"
    assert _ran(out["group"]) == v1
    assert out["group_other"] is None, "ANA is not in the group"
    assert _ran(out["share"]) == v1
    assert out["share_other"] is None, "the share names CAT only"
    no = (1, None, None, store.TOOL_NOT_APPROVED, store.VIA_INSTALL)
    assert _ran(out["group_raw"]) == no
    assert _ran(out["share_raw"]) == no


# ── Done-when 10 ───────────────────────────────────────────────────────────


def test_a_pause_or_an_archive_gives_its_code(world) -> None:
    """Done-when 10. A paused package or a paused install gives ``paused``,
    and an archived package gives ``archived``, to a member that an install
    reaches. ``test_a_paused_group_install_shows_only_to_its_group`` holds
    the member whom no install reaches."""
    a = world.a

    async def go() -> dict[str, Any]:
        out: dict[str, Any] = {}
        pid = await _tool(a)
        await approve_live(a, OWEN, pid, ABE)
        inst = await _install(a, pid, "org")
        async with tenant_session(a) as db:
            assert await store.pause_package(db, OWEN, pid) is not None
        out["package_paused"] = await _read(a, ANA, pid)
        async with tenant_session(a) as db:
            assert await store.resume_package(db, OWEN, pid) is not None
        out["resumed"] = await _read(a, ANA, pid)
        async with tenant_session(a) as db:
            assert await host.pause_install(db, install_id=inst)
        out["install_paused"] = await _read(a, ANA, pid)
        async with tenant_session(a) as db:
            assert await host.resume_install(db, install_id=inst)
        _run_sql(world, "UPDATE apps SET status = 'archived' WHERE id = CAST(:i AS uuid)",
                 {"i": pid})
        out["archived"] = await _read(a, ANA, pid)
        out["owner_archived"] = await _read(a, OWEN, pid)
        return out

    out = _go(world, go)
    assert out["package_paused"].refusal == store.TOOL_PAUSED
    assert out["package_paused"].files is None
    assert _ran(out["resumed"]) == (1, FILES_ONE, _sha(FILES_ONE), None, store.VIA_INSTALL)
    assert out["install_paused"].refusal == store.TOOL_PAUSED
    assert out["install_paused"].files is None
    assert out["archived"].refusal == store.TOOL_ARCHIVED
    assert out["archived"].files is None
    assert out["owner_archived"].status == "archived", "the owner path keeps its status"


# ── Done-when 11 ───────────────────────────────────────────────────────────


def test_the_repair_pin_runs_the_member_s_own_version(world) -> None:
    """Done-when 11. DAN has his own private install of a package of OWEN
    (the repair pin). He runs that version when he published it, even when
    it is not approved and an org install gives an approved version 1. A
    pin of a version that OWEN published and nobody approved gives
    ``not_approved``. SBX-12 writes the repair version later. Here the
    superuser sets ``published_by``, because no store writes it yet."""
    a = world.a

    async def go() -> dict[str, Any]:
        out: dict[str, Any] = {}
        pid = await _tool(a)
        await approve_live(a, OWEN, pid, ABE)
        await _install(a, pid, "org")
        await _second(a, pid)
        _run_sql(world, "UPDATE app_versions SET published_by = :d "
                 "WHERE app_id = CAST(:i AS uuid) AND version = 2", {"d": DAN, "i": pid})
        await _install(a, pid, DAN, by=DAN, version=2)
        out["pin"] = await _read(a, DAN, pid)
        out["ana"] = await _read(a, ANA, pid)
        other = await _tool(a)
        await approve_live(a, OWEN, other, ABE)
        await _install(a, other, "org")
        await _second(a, other)
        await _install(a, other, DAN, by=DAN, version=2)
        out["foreign_pin"] = await _read(a, DAN, other)
        return out

    out = _go(world, go)
    assert _ran(out["pin"]) == (2, FILES_TWO, _sha(FILES_TWO), None, store.VIA_PIN)
    assert _ran(out["ana"]) == (1, FILES_ONE, _sha(FILES_ONE), None, store.VIA_INSTALL)
    assert _ran(out["foreign_pin"]) == (2, None, None, store.TOOL_NOT_APPROVED, store.VIA_PIN)


# ── Done-when 12 ───────────────────────────────────────────────────────────


def test_a_member_with_no_install_and_another_org_get_not_found(world) -> None:
    """Done-when 12. NOR, whom no install reaches (a group install of a group
    he is not in), and a session of org B (ZED, ANA and the owner bound to
    org B), read None. The share list opens org B as well, so only RLS and
    the org filter keep org B out. BEA, in the group, is the control."""
    a, b = world.a, world.b
    get_settings().user_tool_share_orgs = f"{a},{b}"

    async def go() -> dict[str, Any]:
        pid = await _tool(a)
        await approve_live(a, OWEN, pid, ABE)
        await _install(a, pid, OPS)
        return {"nor": await _read(a, NOR, pid), "zed": await _read(b, ZED, pid),
                "bea_b": await _read(b, BEA, pid), "owner_b": await _read(b, OWEN, pid),
                "bea": await _read(a, BEA, pid),
                "unknown": await _read(a, BEA, str(uuid.uuid4()))}

    out = _go(world, go)
    assert out["bea"] is not None and out["bea"].refusal is None, "the control reads"
    assert out["nor"] is None
    assert out["zed"] is None and out["bea_b"] is None and out["owner_b"] is None
    assert out["unknown"] is None


def test_a_paused_group_install_shows_only_to_its_group(world) -> None:
    """Done-when 10 and 12 together: NOR is not in the group, so a paused
    group install, a paused package and an archived package give him
    ``not_found``, while BEA, in the group, gets ``paused`` and then
    ``archived``. A pause never tells a member who has no reach."""
    a = world.a

    async def go() -> dict[str, Any]:
        pid = await _tool(a)
        await approve_live(a, OWEN, pid, ABE)
        inst = await _install(a, pid, OPS)
        out = {"nor": await _read(a, NOR, pid), "bea": await _read(a, BEA, pid)}
        async with tenant_session(a) as db:
            assert await host.pause_install(db, install_id=inst)
        out["nor_paused"] = await _read(a, NOR, pid)
        out["bea_paused"] = await _read(a, BEA, pid)
        async with tenant_session(a) as db:
            assert await store.pause_package(db, OWEN, pid) is not None
        out["nor_package_paused"] = await _read(a, NOR, pid)
        _run_sql(world, "UPDATE apps SET status = 'archived' WHERE id = CAST(:i AS uuid)",
                 {"i": pid})
        out["nor_archived"] = await _read(a, NOR, pid)
        out["bea_archived"] = await _read(a, BEA, pid)
        return out

    out = _go(world, go)
    assert out["nor"] is None and out["nor_paused"] is None
    assert out["nor_package_paused"] is None and out["nor_archived"] is None
    assert out["bea_archived"].refusal == store.TOOL_ARCHIVED
    assert out["bea"].refusal is None
    assert out["bea_paused"].refusal == store.TOOL_PAUSED


# ── Done-when 13 ───────────────────────────────────────────────────────────


def test_with_the_share_list_empty_only_the_owner_runs(world) -> None:
    """Done-when 13. With ``user_tool_share_orgs`` empty, branches 2 and 3
    give ``not_found``: the org install, the group install, the share and
    the pin. The owner still runs. A ``*`` opens org A, and a ``*`` while
    signup is on is off again."""
    a = world.a

    async def go() -> dict[str, Any]:
        pid = await _tool(a)
        await approve_live(a, OWEN, pid, ABE)
        await _install(a, pid, "org")
        await _install(a, pid, OPS)
        own = await _install(a, pid, OWEN)
        await _share(a, own, [CAT])
        await _install(a, pid, DAN, by=DAN)
        settings = get_settings()
        out: dict[str, Any] = {}
        for label, value, signup in (("empty", "", ""), ("star", "*", ""),
                                     ("star_signup", "*", "true")):
            settings.user_tool_share_orgs = value
            settings.self_serve_signup_enabled = signup
            out[label] = {who: await _read(a, who, pid) for who in (OWEN, ANA, BEA, CAT, DAN)}
        return out

    out = _go(world, go)
    for label in ("empty", "star_signup"):
        got = out[label]
        assert got[OWEN] is not None and got[OWEN].refusal is None, label
        assert [got[w] for w in (ANA, BEA, CAT, DAN)] == [None] * 4, label
    star = out["star"]
    assert all(star[w] is not None and star[w].refusal is None
               for w in (OWEN, ANA, BEA, CAT, DAN))
    assert star[DAN].via == store.VIA_PIN and star[ANA].via == store.VIA_INSTALL
