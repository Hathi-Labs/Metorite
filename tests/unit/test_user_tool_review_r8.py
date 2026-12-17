"""SBX-6b and SBX-6c — the review of a stored tool, on a real database (R8).

Spec: ``project-docs/specs/agent_sandbox.md`` §12.7 decisions 5 and 6, and
the done-when 8 to 13 of SBX-6b (task 4800). Code:
``gateway/studio/packages_store.runnable_tool_files`` and
``tool_share_open``. No migration. The hermetic half (done-when 14 and 15,
SBX-F13) is ``tests/unit/test_user_tool_review.py``.

SBX-12c (task 4889, owner answer q1a, 2026-12-10) amends branch 2 of the
read, and adds D4, D7 and D13 at the end of this file. A repair pin of a
member runs only while another active install still reaches the member, and
only above the version of the widest such install. The writer of the pin is
``packages_store.persist_member_repair``. DAN is the author of the repair.

SBX-6c (task 4801), decisions 7 and 11, the done-when 16 to 18: the group
install and the share with people of a code package need an approved live
version (``routes/studio/packages._approval_gate`` over
``InstallTarget.approval_required``), and ``tool_version_for_review`` and
``GET /studio/approvals/{id}/versions/{n}`` give the approver one pending
version. These tests call the real route handlers with the org bound, as
the auth layer does. The rows of ``user_tool_runs`` are seeds of the
superuser, because their writer needs a chat of the org.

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

from acb_auth import UserContext, UserRole, build_access
from acb_common import get_settings
from acb_common.db import bind_tenant, release_tenant, tenant_session
from fastapi import HTTPException, Response
from gateway.package_host import promotion, resolve
from gateway.package_host import store as host
from gateway.routes.studio import packages as routes
from gateway.studio import packages_store as store
from sqlalchemy import text

from tests.unit._install_consent import with_consent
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

SBX-6c, run on 2026-12-02 on the branch of SBX-6c in the same way:

* M9. install_package skips _approval_gate on the group branch.
  test_a_code_package_goes_to_a_group_or_to_people_only_when_approved.
* M10. share_package skips _approval_gate.
  test_a_code_package_goes_to_a_group_or_to_people_only_when_approved.
* M11. InstallTarget.approval_required ignores live_holds_code.
  test_a_declarative_package_keeps_the_behaviour_of_today.
* M12. _REVIEW_VERSION_SQL drops the pending filter.
  test_the_approver_reads_one_pending_version_and_nothing_else.
* M13. _LAST_RUNS_SQL drops the app_id filter.
  test_the_approver_reads_one_pending_version_and_nothing_else.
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
        for table in ("app_audit", "app_grants", "package_install", "app_versions",
                      "user_tool_runs"):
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
    # SBX-12c (q1a): the pin of DAN is at version 1, and the org install is at
    # version 1 too. The pin runs only above the install, so the install runs.
    assert star[DAN].via == store.VIA_INSTALL and star[ANA].via == store.VIA_INSTALL


# ── SBX-6c: the approval at each scope (done-when 16 and 17) ──────────────

PUBLISHER = ("feature:studio", "studio:publish")
STUDIO = ("feature:studio",)


@pytest.fixture
def routes_on(world, monkeypatch):
    """Studio and the package host on for org A only."""
    monkeypatch.setattr(get_settings(), "studio_orgs", "*")
    monkeypatch.setattr(get_settings(), "package_host_orgs", world.a)
    return world


def _user(org: str, email: str, grants: tuple[str, ...] = PUBLISHER) -> UserContext:
    return UserContext(email=email, role=UserRole.EMPLOYEE,
                       access=build_access(list(grants)), organization_id=org)


class _Body:
    """The body stream that a package handler reads."""

    def __init__(self, payload: Any) -> None:
        self._raw = json.dumps(payload).encode("utf-8")

    async def stream(self) -> Any:
        yield self._raw


async def _route(org: str, fn: Any, **kwargs: Any) -> tuple[int, Any]:
    """Call the real handler *fn* with *org* bound. Answers the status and
    the answer, or the status and the detail of a refusal."""
    response = Response()
    response.status_code = None  # type: ignore[assignment]
    if fn is routes.install_package:
        kwargs["response"] = response
    token = bind_tenant(org)
    try:
        got = await fn(**kwargs)
        default = 201 if fn is routes.install_package else 200
        return response.status_code or default, got
    except HTTPException as exc:
        return exc.status_code, exc.detail
    finally:
        release_tenant(token)


async def _group(org: str, pid: str, scope: str = OPS) -> tuple[int, Any]:
    body = await with_consent(org, OWEN, pid, {"scope": scope})
    return await _route(org, routes.install_package, package_id=pid, request=_Body(body),
                        user=_user(org, OWEN))


async def _people(org: str, pid: str, people: list[str]) -> tuple[int, Any]:
    return await _route(org, routes.share_package, package_id=pid,
                        request=_Body({"people": people}), user=_user(org, OWEN))


def _writes(world: Any, pid: str) -> dict[str, Any]:
    """What the routes wrote for *pid*, read as the superuser: the group
    installs and their versions, the share rows, and the ops of the audit."""
    with world.p.admin_engine.connect() as c:
        groups = [(str(r[0]), r[1]) for r in c.execute(text(
            "SELECT scope_subject, version FROM package_install "
            "WHERE app_id = CAST(:p AS uuid) AND scope_kind = 'group'"), {"p": pid}).all()]
        grants = c.execute(text(
            "SELECT count(*) FROM app_grants WHERE app_id = CAST(:p AS uuid)"),
            {"p": pid}).scalar_one()
        ops = [str(r[0]) for r in c.execute(text(
            "SELECT detail->>'op' FROM app_audit WHERE app_id = CAST(:p AS uuid) "
            "AND detail->>'op' IN ('package.install', 'package.share') ORDER BY id"),
            {"p": pid}).all()]
    return {"groups": groups, "grants": int(grants), "ops": ops}


async def _ask(org: str, pid: str, version: int) -> None:
    async with tenant_session(org) as db:
        assert await store.request_org_approval(db, OWEN, pid, version) is not None


def test_a_code_package_goes_to_a_group_or_to_people_only_when_approved(routes_on) -> None:
    """Done-when 16 (decision 7). A group install and a share with people of
    a code package whose live version is ``auto`` or ``pending`` get 409
    ``approval_required``. Each refusal writes no install, no grant and no
    audit row. After the approval of another holder (ABE), both pass. A
    later version that holds code moves the group pin only once approved,
    and the 409 keeps the install at its approved version (decision 8)."""
    w = routes_on
    a = w.a

    async def go() -> dict[str, Any]:
        out: dict[str, Any] = {}
        pid = await _tool(a)
        await _install(a, pid, OWEN)
        out["group_auto"] = await _group(a, pid)
        out["share_auto"] = await _people(a, pid, [CAT])
        out["after_auto"] = _writes(w, pid)
        await _ask(a, pid, 1)
        out["group_pending"] = await _group(a, pid)
        out["share_pending"] = await _people(a, pid, [CAT])
        out["after_pending"] = _writes(w, pid)
        async with tenant_session(a) as db:
            assert await store.approve_version(db, ABE, pid, 1, can_publish=True)
        out["group_ok"] = await _group(a, pid)
        out["share_ok"] = await _people(a, pid, [CAT])
        await _second(a, pid)
        out["move_auto"] = await _group(a, pid)
        out["after_move"] = _writes(w, pid)
        await approve_live(a, OWEN, pid, ABE)
        out["move_ok"] = await _group(a, pid)
        out["after_ok"] = _writes(w, pid)
        out["org_b"] = await _route(w.b, routes.install_package, package_id=pid,
                                    request=_Body({"scope": OPS}), user=_user(w.b, ZED))
        return out

    out = _go(w, go)
    for key, state in (("group_auto", "auto"), ("share_auto", "auto"),
                       ("group_pending", "pending"), ("share_pending", "pending")):
        status, detail = out[key]
        assert status == 409, (key, detail)
        assert detail == {"code": routes.APPROVAL_REQUIRED, "message": routes.NEEDS_APPROVAL,
                          "version": 1, "review_status": state}, key
    nothing = {"groups": [], "grants": 0, "ops": []}
    assert out["after_auto"] == nothing
    assert out["after_pending"] == nothing
    assert out["group_ok"][0] == 201, out["group_ok"]
    assert out["share_ok"] == (200, {"people": [CAT]})
    status, detail = out["move_auto"]
    assert status == 409 and detail["version"] == 2 and detail["review_status"] == "auto"
    assert out["after_move"]["groups"] == [(OPS, 1)], "the 409 keeps the approved pin"
    assert out["after_move"]["ops"] == ["package.install", "package.share"]
    assert out["move_ok"][0] == 200, out["move_ok"]
    assert out["after_ok"]["groups"] == [(OPS, 2)]
    assert out["org_b"][0] == 404, "org B reaches no package of org A"


def test_a_declarative_package_keeps_the_behaviour_of_today(routes_on) -> None:
    """Done-when 17. A package whose live version holds no files installs
    for a group and shares with people at an ``auto`` version, as before.
    Each act writes its one audit row."""
    w = routes_on
    a = w.a

    async def go() -> dict[str, Any]:
        async with tenant_session(a) as db:
            pkg = await store.create_package(db, OWEN, _manifest(), author=store.NO_HISTORY)
        async with tenant_session(a) as db:
            assert await store.publish_version(db, OWEN, pkg.id, "v1", catalog=CATALOG)
        await _install(a, pkg.id, OWEN)
        return {"group": await _group(a, pkg.id), "share": await _people(a, pkg.id, [CAT]),
                "writes": _writes(w, pkg.id)}

    out = _go(w, go)
    assert out["group"][0] == 201, out["group"]
    assert out["share"] == (200, {"people": [CAT]})
    assert out["writes"] == {"groups": [(OPS, 1)], "grants": 1,
                             "ops": ["package.install", "package.share"]}


# ── SBX-6c: the approver's read (done-when 18) ────────────────────────────

TOOL_FILES = {
    "SKILL.md": "---\nname: count\n---\nCount the deals.\n",
    "tool.json": json.dumps({"input_schema": {"type": "object"},
                             "output_schema": {"type": "object"},
                             "read_scopes": ["crm.read"], "write_scopes": []}),
    "main.py": "print('count')\n",
    "requirements.lock": "requests==2.32.3 --hash=sha256:" + "0" * 64 + "\n",
    "smoke.json": json.dumps({"input": {}}),
}
PINS = {"kind": "packages", "packages": {"requests": "2.32.3"}}


def _seed_runs(world: Any, org: str, pid: str, count: int, *, outcome: str = "succeeded",
               first_minute: int = 0) -> None:
    """*count* rows of ``user_tool_runs`` for *pid* in *org*, one a minute
    apart, as the superuser. The newest has the highest minute."""
    with world.p.admin_engine.begin() as c:
        for i in range(count):
            c.execute(text(
                "INSERT INTO user_tool_runs (organization_id, app_id, version, member_email, "
                "run_id, phase, backend, outcome, wall_ms, api_reads, started_at, ended_at) "
                "VALUES (:org, CAST(:p AS uuid), 1, :m, :r, 'run', 'docker-runc', :o, :w, 2, "
                "now() - make_interval(mins => :ago), now() - make_interval(mins => :ago))"),
                {"org": org, "p": pid, "m": ANA, "r": f"run-{TAG}-{i}", "o": outcome,
                 "w": first_minute + i, "ago": 100 - first_minute - i})


def test_the_approver_reads_one_pending_version_and_nothing_else(routes_on) -> None:
    """Done-when 18 (decision 11). ``tool_version_for_review`` gives the five
    files, the ``tool.json`` scopes, the ``runtime.packages`` and the 5
    newest runs of the package to a holder (ABE). Only a ``pending`` version
    shows: an ``auto`` and an ``approved`` version give None. A caller with
    no right raises before any statement. Org B and an id that names nothing
    give None, and a run row of org B or of another package never shows.
    The route answers 200, 403 and 404 for the same cases."""
    w = routes_on
    a, b = w.a, w.b

    async def go() -> dict[str, Any]:
        out: dict[str, Any] = {}
        async with tenant_session(a) as db:
            pkg = await store.create_package(db, OWEN, _manifest(runtime=PINS),
                                             author=store.NO_HISTORY)
        async with tenant_session(a) as db:
            assert await store.publish_version(db, OWEN, pkg.id, "v1", catalog=CATALOG,
                                               files=TOOL_FILES)
        pid = pkg.id
        other = await _tool(a)
        _seed_runs(w, a, pid, 6)
        _seed_runs(w, a, other, 1, outcome="failed", first_minute=50)
        _seed_runs(w, b, pid, 1, outcome="timeout", first_minute=60)

        async def read(org: str, version: int, can: Any = True, p: str = pid) -> Any:
            async with tenant_session(org) as db:
                return await store.tool_version_for_review(db, p, version, can)

        out["auto"] = await read(a, 1)
        await _ask(a, pid, 1)
        out["pending"] = await read(a, 1)
        for label, can in (("false", False), ("truthy", "yes"), ("none", None)):
            try:
                await read(a, 1, can)
                out[label] = "read"
            except store.ApprovalRefused:
                out[label] = "refused"
        out["org_b"] = await read(b, 1)
        out["unknown"] = await read(a, 1, p=str(uuid.uuid4()))
        out["no_version"] = await read(a, 9)

        def get(org: str, who: str, grants: tuple[str, ...] = PUBLISHER,
                version: str = "1") -> Any:
            return _route(org, routes.read_approval, package_id=pid, version=version,
                          user=_user(org, who, grants))

        out["route_ok"] = await get(a, ABE)
        out["route_owner"] = await get(a, OWEN)
        out["route_plain"] = await get(a, ANA, STUDIO)
        out["route_b"] = await get(b, ZED)
        async with tenant_session(a) as db:
            assert await store.approve_version(db, ABE, pid, 1, can_publish=True)
        out["approved"] = await read(a, 1)
        out["route_approved"] = await get(a, ABE)
        return out

    out = _go(w, go)
    assert out["auto"] is None, "an auto version never shows"
    got = out["pending"]
    assert got is not None
    assert got.files == TOOL_FILES and got.files_sha256 == _sha(TOOL_FILES)
    assert (got.read_scopes, got.write_scopes) == (("crm.read",), ())
    assert got.packages == {"requests": "2.32.3"}
    assert len(got.runs) == 5, "at most 5 runs"
    assert [r.wall_ms for r in got.runs] == [5, 4, 3, 2, 1], "newest first, of this package"
    assert {r.outcome for r in got.runs} == {"succeeded"}, "no run of org B or another package"
    assert (got.owner_email, got.published_by, got.version) == (OWEN, OWEN, 1)
    assert out["false"] == out["truthy"] == out["none"] == "refused"
    assert out["org_b"] is None and out["unknown"] is None and out["no_version"] is None
    status, body = out["route_ok"]
    assert status == 200, body
    assert body["files"] == TOOL_FILES
    assert body["scopes"] == {"read": ["crm.read"], "write": []}
    assert body["packages"] == {"requests": "2.32.3"}
    assert [r["wall_ms"] for r in body["runs"]] == [5, 4, 3, 2, 1]
    assert not any(ANA in json.dumps(r) for r in body["runs"]), "a run names no member"
    assert out["route_owner"][0] == 200, "a holder who owns it reads it too"
    assert out["route_plain"] == (403, {"code": "forbidden", "message": routes.NO_REVIEW_RIGHT})
    assert out["route_b"][0] == 404
    assert out["approved"] is None, "an approved version never shows"
    assert out["route_approved"][0] == 404


# ── SBX-6c repair round 1 ──────────────────────────────────────────────────


def test_a_publish_that_lands_during_the_lock_wait_cannot_pass_the_gate(routes_on) -> None:
    """Repair round 1 (verifier, HIGH): the race of the install lock.

    Version 1 is approved and live. Version 2 holds code and is ``pending``.
    Session 1 (the superuser, as a publish does) takes the ``apps`` row FOR
    UPDATE and moves ``live_version`` to 2. Session 2 runs the real group
    install. Its lock waits for session 1. Session 1 commits. The install
    must then read version 2 as it is, so the gate answers 409
    ``approval_required`` and nothing is written.

    R7, run on 2026-12-02. With the lock of the first build (one statement:
    ``apps a LEFT JOIN app_versions v ... FOR KEY SHARE OF a``), the waiting
    lock re-checks the new ``apps`` row against the old version row. The
    join gives no version, the gate passes, and this test goes red: the
    install answers 201 and pins the group to version 2. With
    ``_LIVE_STATE_SQL`` as a second statement it is green."""
    w = routes_on
    a = w.a

    async def go() -> dict[str, Any]:
        pid = await _tool(a)
        await approve_live(a, OWEN, pid, ABE)
        await _second(a, pid)
        await _ask(a, pid, 2)
        _run_sql(w, "UPDATE apps SET live_version = 1 WHERE id = CAST(:p AS uuid)", {"p": pid})
        body = await with_consent(a, OWEN, pid, {"scope": OPS})
        conn = w.p.admin_engine.connect()
        try:
            tx = conn.begin()
            conn.execute(text("SELECT 1 FROM apps WHERE id = CAST(:p AS uuid) FOR UPDATE"),
                         {"p": pid})
            conn.execute(text("UPDATE apps SET live_version = 2 WHERE id = CAST(:p AS uuid)"),
                         {"p": pid})
            task = asyncio.create_task(_route(
                a, routes.install_package, package_id=pid, request=_Body(body),
                user=_user(a, OWEN)))
            await asyncio.sleep(1.5)
            waited = not task.done()
            tx.commit()
        finally:
            conn.close()
        got = await asyncio.wait_for(task, timeout=30)
        return {"pid": pid, "waited": waited, "got": got, "writes": _writes(w, pid)}

    out = _go(w, go)
    assert out["waited"], "the install lock must wait for the publish"
    status, detail = out["got"]
    assert status == 409, detail
    assert detail["code"] == routes.APPROVAL_REQUIRED, detail
    assert (detail["version"], detail["review_status"]) == (2, "pending")
    assert out["writes"] == {"groups": [], "grants": 0, "ops": []}


SCREEN_FILES = {"src/App.tsx": "export default function App() { return null }\n"}


def test_a_screen_package_gets_the_text_of_the_screen_review(routes_on) -> None:
    """Repair round 1 (review). A package whose live version holds TS screen
    files gets 409 ``approval_required`` at a group install and at a share,
    with the one text ``SCREEN_REVIEW_WAITS``: no approver can approve a
    screen before L1b. Nothing is written."""
    w = routes_on
    a = w.a

    async def go() -> dict[str, Any]:
        pid = await _tool(a, SCREEN_FILES)
        await _install(a, pid, OWEN)
        return {"group": await _group(a, pid), "share": await _people(a, pid, [CAT]),
                "writes": _writes(w, pid)}

    out = _go(w, go)
    for key in ("group", "share"):
        status, detail = out[key]
        assert status == 409, (key, detail)
        assert detail == {"code": routes.APPROVAL_REQUIRED,
                          "message": store.SCREEN_REVIEW_WAITS,
                          "version": 1, "review_status": "auto"}, key
    assert out["writes"] == {"groups": [], "grants": 0, "ops": []}


def test_a_holder_reads_no_pending_version_of_an_archived_package(routes_on) -> None:
    """Repair round 1 (review). An archived package shows no pending version
    to the approver: the store gives None and the route gives 404."""
    w = routes_on
    a = w.a

    async def go() -> dict[str, Any]:
        pid = await _tool(a)
        await _ask(a, pid, 1)
        async with tenant_session(a) as db:
            before = await store.tool_version_for_review(db, pid, 1, True)
        _run_sql(w, "UPDATE apps SET status = 'archived' WHERE id = CAST(:p AS uuid)",
                 {"p": pid})
        async with tenant_session(a) as db:
            after = await store.tool_version_for_review(db, pid, 1, True)
        route = await _route(a, routes.read_approval, package_id=pid, version="1",
                             user=_user(a, ABE))
        return {"before": before, "after": after, "route": route}

    out = _go(w, go)
    assert out["before"] is not None, "the control reads"
    assert out["after"] is None
    assert out["route"][0] == 404


# ── SBX-12c: the repair pin of a member (D4, D7 and D13) ───────────────────

FILES_FIXED = {**FILES_ONE, "main.py": "print('fixed by dan')\n"}


async def _repair_by(org: str, member: str, pid: str, *, base_version: int = 1,
                     base_files: dict[str, str] = FILES_ONE,
                     via: str = store.VIA_INSTALL,
                     files: dict[str, str] = FILES_FIXED) -> Any:
    """The repair of *member*: version N+1 in the package of the owner, and a
    private pin of the member. ``persist_member_repair`` is the writer."""
    async with tenant_session(org) as db:
        return await store.persist_member_repair(
            db, member, pid, base_version=base_version, base_sha256=_sha(base_files),
            base_via=via, files=files, catalog=CATALOG, gates=lambda: True,
            repair_of=str(uuid.uuid4()))


async def _menu(org: str, member: str) -> list[tuple[str, int | None]]:
    """The installs that the menu of *member* shows: one for each app, the
    widest. Each row is the scope kind and the version."""
    async with tenant_session(org) as db:
        rows = await resolve.visible_installs(db, viewer=member)
    return [(r.scope_kind, r.version) for r in rows]


def test_version_n_plus_1_runs_for_its_author_only(world) -> None:
    """SBX-12c D4 (SBX-F17, level (b), q1a). An org install pins the approved
    version 1. DAN repairs it, and version 2 is his pin. DAN runs version 2 by
    ``VIA_PIN``. The owner OWEN runs ``live_version`` (version 1). ANA, the
    third member, runs the approved version 1 by ``VIA_INSTALL``. The menu of
    DAN and the menu of ANA show the widest install: the org install at
    version 1.

    Mutations: let the pin of DAN move the org install, run version 2 for
    ANA, or show the pin in the menu of DAN -> red."""
    a = world.a

    async def go() -> dict[str, Any]:
        pid = await _tool(a)
        await approve_live(a, OWEN, pid, ABE)
        await _install(a, pid, "org")
        before = await _read(a, DAN, pid)
        stored = await _repair_by(a, DAN, pid)
        return {"before": before, "stored": stored,
                "dan": await _read(a, DAN, pid), "owen": await _read(a, OWEN, pid),
                "ana": await _read(a, ANA, pid), "cat": await _read(a, CAT, pid),
                "menu_dan": await _menu(a, DAN), "menu_ana": await _menu(a, ANA)}

    out = _go(world, go)
    assert _ran(out["before"]) == (1, FILES_ONE, _sha(FILES_ONE), None, store.VIA_INSTALL)
    assert out["stored"].version == 2
    assert _ran(out["dan"]) == (2, FILES_FIXED, _sha(FILES_FIXED), None, store.VIA_PIN)
    assert _ran(out["owen"]) == (1, FILES_ONE, _sha(FILES_ONE), None, store.VIA_OWNER)
    for who in ("ana", "cat"):
        assert _ran(out[who]) == (1, FILES_ONE, _sha(FILES_ONE), None, store.VIA_INSTALL), who
    assert out["menu_dan"] == [("org", 1)] and out["menu_ana"] == [("org", 1)]


def test_a_pin_with_no_other_reach_does_not_run(world) -> None:
    """SBX-12c D7 (q1a). The pin of DAN runs only while another active install
    still reaches him. After an uninstall of the org install, DAN reads
    ``not_found``. While the org install is paused, DAN reads ``paused`` with
    no files, because a paused install gives its code to a member that it
    reaches. After the resume the pin runs again. The owner is unaffected.

    Mutations: run the pin with no other install, or answer None for a pause
    -> red."""
    a = world.a

    async def go() -> dict[str, Any]:
        pid = await _tool(a)
        await approve_live(a, OWEN, pid, ABE)
        org = await _install(a, pid, "org")
        assert (await _repair_by(a, DAN, pid)).version == 2
        out: dict[str, Any] = {"pinned": await _read(a, DAN, pid)}
        async with tenant_session(a) as db:
            assert await host.pause_install(db, install_id=org)
        out["paused"] = await _read(a, DAN, pid)
        async with tenant_session(a) as db:
            assert await host.resume_install(db, install_id=org)
        out["resumed"] = await _read(a, DAN, pid)
        async with tenant_session(a) as db:
            assert await host.remove_install(db, install_id=org)
        out["gone"] = await _read(a, DAN, pid)
        out["owen"] = await _read(a, OWEN, pid)
        return out

    out = _go(world, go)
    assert _ran(out["pinned"])[0] == 2 and out["pinned"].via == store.VIA_PIN
    assert _ran(out["paused"]) == (None, None, None, store.TOOL_PAUSED, store.VIA_INSTALL)
    assert _ran(out["resumed"])[0] == 2 and out["resumed"].via == store.VIA_PIN
    assert out["gone"] is None, "no other active install reaches DAN, so the pin reads not_found"
    assert out["owen"].via == store.VIA_OWNER and out["owen"].version == 1


def test_a_newer_approved_install_wins_over_the_pin(world) -> None:
    """SBX-12c D7 (q1a). The pin of DAN (version 2) runs while the org install
    is at version 1. The owner publishes version 3 (the number after the
    repair), another holder approves it, and the org install moves to it. Then
    DAN and ANA both run version 3 by ``VIA_INSTALL``. The boundary: on a
    second package, the org install moves to the version of the pin (an
    approved version 2). The version of the pin is not above it, so the
    install runs for DAN, with the same files.

    Mutations: compare with ``<`` in place of ``<=``, or let the pin win
    over a newer install -> red."""
    a = world.a

    async def go() -> dict[str, Any]:
        out: dict[str, Any] = {}
        pid = await _tool(a)
        await approve_live(a, OWEN, pid, ABE)
        org = await _install(a, pid, "org")
        assert (await _repair_by(a, DAN, pid)).version == 2
        out["pin"] = await _read(a, DAN, pid)
        await _second(a, pid)
        await approve_live(a, OWEN, pid, ABE)
        async with tenant_session(a) as db:
            assert await host.set_version(db, app_id=pid, version=3, scope_subject="org",
                                          scope_kind="org", contributions=[]) is not None
        out["dan"], out["ana"] = await _read(a, DAN, pid), await _read(a, ANA, pid)
        out["org_id"] = org

        eq = await _tool(a)
        await approve_live(a, OWEN, eq, ABE)
        eq_org = await _install(a, eq, "org")
        assert (await _repair_by(a, DAN, eq)).version == 2
        async with tenant_session(a) as db:
            assert await store.request_org_approval(db, OWEN, eq, 2) is not None
        async with tenant_session(a) as db:
            assert await store.approve_version(db, ABE, eq, 2, can_publish=True)
        async with tenant_session(a) as db:
            assert await host.set_version(db, app_id=eq, version=2, scope_subject="org",
                                          scope_kind="org", contributions=[]) is not None
        out["equal"] = await _read(a, DAN, eq)
        out["eq_org"] = eq_org
        return out

    out = _go(world, go)
    assert _ran(out["pin"])[:1] == (2,) and out["pin"].via == store.VIA_PIN
    want = (3, FILES_TWO, _sha(FILES_TWO), None, store.VIA_INSTALL)
    assert _ran(out["dan"]) == want and _ran(out["ana"]) == want
    assert _ran(out["equal"]) == (2, FILES_FIXED, _sha(FILES_FIXED), None, store.VIA_INSTALL)


def test_only_the_install_that_runs_ends_the_pin(world) -> None:
    """SBX-12c P2-2 and the re-check P1 (q1a, as read in the build notes).
    "That install" is the install that runs for the member without the pin:
    the widest one that reaches them. It ends the pin only when it is approved
    and at or above the version of the pin.

    Case (a): OWEN shares his own private install (version 1, approved) with
    DAN, and DAN repairs it (pin version 2). With no org or group install,
    that private install is the widest install that reaches DAN. OWEN then
    publishes version 3 (it stays ``auto``) and moves the install to it. An
    install that is not approved never ends the pin, so DAN still runs
    version 2 by his pin, and not ``not_approved``.

    Case (b): BEA, who is in the group, repairs version 1 of the org install
    (pin version 2). Then an APPROVED version 3 goes to the group install. The
    install that runs is the org install, at version 1, which is below the
    pin. A narrower install at a newer version does not end the pin, so BEA
    keeps running her repair, version 2, and never the failed version 1.

    Mutations: end the pin by ANY approved install at or above it, in any
    scope (the form of the first re-check), by the widest install with no
    approval test, or by the widest install by scope only -> red."""
    a = world.a

    async def go() -> dict[str, Any]:
        out: dict[str, Any] = {}
        one = await _tool(a)
        await approve_live(a, OWEN, one, ABE)
        private = await _install(a, one, OWEN)
        await _share(a, private, [DAN])
        assert (await _repair_by(a, DAN, one)).version == 2
        await _second(a, one)
        async with tenant_session(a) as db:
            assert await host.set_version(db, app_id=one, version=3, scope_subject=OWEN,
                                          scope_kind="private", contributions=[]) is not None
        out["a"] = await _read(a, DAN, one)

        two = await _tool(a)
        await approve_live(a, OWEN, two, ABE)
        await _install(a, two, "org")
        assert (await _repair_by(a, BEA, two)).version == 2
        out["b_pin"] = await _read(a, BEA, two)
        await _second(a, two)
        await approve_live(a, OWEN, two, ABE)
        await _install(a, two, OPS, version=3)
        out["b"] = await _read(a, BEA, two)
        return out

    out = _go(world, go)
    assert _ran(out["a"]) == (2, FILES_FIXED, _sha(FILES_FIXED), None, store.VIA_PIN)
    assert out["b_pin"].version == 2 and out["b_pin"].via == store.VIA_PIN
    assert _ran(out["b"]) == (2, FILES_FIXED, _sha(FILES_FIXED), None, store.VIA_PIN)


def test_a_share_never_gives_version_n_plus_1(routes_on) -> None:
    """SBX-12c D13 (SBX-F17). The share route of DAN, the author of a repair,
    answers 404 and writes no ``app_grants`` row: the package is not his, so
    ``lock_for_install`` gives None. A share row that the superuser writes
    with ``granted_by`` = DAN names CAT. When an org install reaches CAT, CAT
    runs version 1 by the install. When only the pin of DAN reaches CAT (the
    owner shared a private install with DAN, and no org install exists), CAT
    reads ``not_approved`` with no files. Version 2 never runs for CAT.

    Mutations: let the share route find a package of another member, or run an
    unapproved version of a pin that is not CAT's own -> red."""
    w = routes_on
    a = w.a

    def grant(pid: str, person: str, by: str) -> None:
        with w.p.admin_engine.begin() as c:
            c.execute(text(
                "INSERT INTO app_grants (app_id, subject, role, granted_by, organization_id) "
                "VALUES (CAST(:p AS uuid), :s, 'use', :b, CAST(:o AS uuid))"),
                {"p": pid, "s": person, "b": by, "o": a})

    async def go() -> dict[str, Any]:
        out: dict[str, Any] = {}
        pid = await _tool(a)
        await approve_live(a, OWEN, pid, ABE)
        await _install(a, pid, "org")
        assert (await _repair_by(a, DAN, pid)).version == 2
        out["route"] = await _route(a, routes.share_package, package_id=pid,
                                    request=_Body({"people": [CAT]}), user=_user(a, DAN))
        out["grants_after_route"] = _writes(w, pid)["grants"]
        grant(pid, CAT, DAN)
        out["cat_org"] = await _read(a, CAT, pid)

        alone = await _tool(a)
        await approve_live(a, OWEN, alone, ABE)
        own = await _install(a, alone, OWEN)
        await _share(a, own, [DAN])
        assert (await _read(a, DAN, alone)).via == store.VIA_INSTALL
        assert (await _repair_by(a, DAN, alone)).version == 2
        out["dan_alone"] = await _read(a, DAN, alone)
        out["cat_before"] = await _read(a, CAT, alone)
        grant(alone, CAT, DAN)
        out["cat_alone"] = await _read(a, CAT, alone)
        out["ana_alone"] = await _read(a, ANA, alone)
        return out

    out = _go(w, go)
    status, _detail = out["route"]
    assert status == 404 and out["grants_after_route"] == 0
    assert _ran(out["cat_org"]) == (1, FILES_ONE, _sha(FILES_ONE), None, store.VIA_INSTALL)
    assert _ran(out["dan_alone"])[:1] == (2,) and out["dan_alone"].via == store.VIA_PIN
    assert out["cat_before"] is None, "CAT has no reach before the row"
    assert _ran(out["cat_alone"]) == (2, None, None, store.TOOL_NOT_APPROVED,
                                      store.VIA_INSTALL), "no files of version 2 for CAT"
    assert out["ana_alone"] is None


def test_the_menus_do_not_change_when_the_pin_goes(world) -> None:
    """SBX-12d D6 (``agent_sandbox.md`` §12.12). An org install pins the
    approved version 1. DAN repairs it, so version 2 is his pin. The menu of
    DAN shows the widest install, the org install at version 1, with the pin
    and again after the removal. The menu of ANA, the third member, shows the
    same row at each step. The removal changes what DAN runs (version 2 to
    version 1), and the menu never listed the pin.

    Mutations: show the pin in the menu of its author, or let the removal
    move the org install -> red."""
    a = world.a

    async def go() -> dict[str, Any]:
        pid = await _tool(a)
        await approve_live(a, OWEN, pid, ABE)
        await _install(a, pid, "org")
        assert (await _repair_by(a, DAN, pid)).version == 2
        out: dict[str, Any] = {"dan_pin": await _menu(a, DAN), "ana_pin": await _menu(a, ANA),
                               "run_pin": await _read(a, DAN, pid)}
        async with tenant_session(a) as db:
            out["removed"] = await store.remove_member_pin(db, DAN, pid)
        out.update(dan_after=await _menu(a, DAN), ana_after=await _menu(a, ANA),
                   run_after=await _read(a, DAN, pid))
        return out

    out = _go(world, go)
    assert out["removed"] == 2
    for key in ("dan_pin", "ana_pin", "dan_after", "ana_after"):
        assert out[key] == [("org", 1)], (key, out[key])
    assert out["run_pin"].version == 2 and out["run_pin"].via == store.VIA_PIN
    assert _ran(out["run_after"]) == (1, FILES_ONE, _sha(FILES_ONE), None, store.VIA_INSTALL)
