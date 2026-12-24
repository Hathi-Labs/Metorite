"""SBX-F14 — each act on a tool package writes exactly one audit row (R8).

Spec: ``project-docs/specs/agent_sandbox.md`` §12.7 decision 12 and the
done-when 20 of SBX-6d (task 4802). Each act on a tool package writes
exactly ONE ``app_audit`` row. The row names the actor (``user_email``), the
package (``app_id``), the version (``app_version``) and the op
(``detail.op``). The acts are request, approve, reject, install, share,
unshare, pause, resume and uninstall. SBX-12c (task 4889, done-when D8) adds
the act ``member_repair``: ``packages_store.persist_member_repair`` writes
exactly one row, with the op ``package.repair_pin``, the member who repaired
as ``user_email`` and the new version as ``app_version``.

SBX-6 adds no audit writer. Each act writes its row through its own seam:
the review moves through ``packages_store._audit`` (op ``package.review``),
the install, the uninstall, the share and the unshare through
``record_app_audit_in`` in ``routes/studio/packages.py``, and the pause and
the resume through ``packages_store._audit`` (ops ``package.pause`` and
``package.resume``). SBX-6d gave the share and the unshare row its
version: the live version, which the private install of the owner holds.

The request, the approve, the reject, the install, the uninstall, the share
and the unshare call the real route handlers with the org bound, as the auth
layer does. No route pauses a package yet (J3 owns it, §12.7 non-goals), so
the pause and the resume call the store, as that route will.

Each act runs as the non-privileged app role of the ``promoted`` fixture
(NOSUPERUSER, NOBYPASSRLS), so FORCE RLS binds. The seeds of the members and
the group, and the read of the audit rows, run as the superuser.

Run (a PRIVATE ladder database, one R8 suite at a time, because the
``promoted`` fixture drops ``<db>_h3rls``)::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_user_tool_audit.py -v -rs

Without the database the R8 tests SKIP, and the run reads green. A skip is
not a pass. ``tests/fences.json`` names this file in ``must_run``.

The mutations (R7) are in ``MUTATIONS`` below.
"""

from __future__ import annotations

import asyncio
import copy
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
from gateway.package_host import store as host
from gateway.routes.studio import packages as routes
from gateway.studio import packages_store as store
from sqlalchemy import text

from tests.unit import _r8_lists
from tests.unit._install_consent import with_consent
from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    promoted,
)
from tests.unit.test_studio_packages_store import MANIFEST

TAG = uuid.uuid4().hex[:8]
OWEN = f"owen.{TAG}@sbx6d.test"
ABE = f"abe.{TAG}@sbx6d.test"
CAT = f"cat.{TAG}@sbx6d.test"
ZED = f"zed.{TAG}@sbx6d.test"
OPS = f"group:ops{TAG}"
_LIKE = f"%.{TAG}@sbx6d.test"
_GROUP_LIKE = f"%{TAG}"
_COUNTER = iter(range(10_000))
CATALOG: dict[str, str] = {}

PUBLISHER = ("feature:studio", "studio:publish")

FILES_ONE = {
    "tool.json": json.dumps({"name": "count", "scopes": ["crm.read"]}),
    "main.py": "print('one')\n",
}
FILES_TWO = {"tool.json": "{}", "main.py": "print('two')\n"}

#: The nine acts of done-when 20, as (act, op, review) of their audit row.
#: ``review`` is the new ``review_status`` of a review move, else None.
ACTS: tuple[tuple[str, str, str | None], ...] = (
    ("request", store.REVIEW_OP, "pending"),
    ("reject", store.REVIEW_OP, "rejected"),
    ("approve", store.REVIEW_OP, "approved"),
    ("install", "package.install", None),
    ("share", "package.share", None),
    ("unshare", "package.unshare", None),
    ("pause", store.PAUSE_OP, None),
    ("resume", store.RESUME_OP, None),
    ("uninstall", "package.uninstall", None),
    ("member_repair", store.REPAIR_PIN_OP, None),
    ("pin_remove", store.REPAIR_PIN_REMOVE_OP, None),
)

MUTATIONS = """
Run on 2026-12-04 on the branch of SBX-6d. Each mutation ran the file, and
git checkout restored the code after it. Each named test went red.

* M1. share_package drops app_version=target.live_version from its audit row.
  test_each_act_on_a_tool_package_writes_exactly_one_audit_row.
* M2. unshare_package drops app_version=target.live_version from its audit row.
  test_each_act_on_a_tool_package_writes_exactly_one_audit_row.
* M3. uninstall_package writes its audit row twice.
  test_each_act_on_a_tool_package_writes_exactly_one_audit_row.
* M4. _review_move writes no audit row.
  test_each_act_on_a_tool_package_writes_exactly_one_audit_row.
* M5. resume_package writes its audit row with user_email = the owner of the
  package, not the actor.
  test_each_act_on_a_tool_package_writes_exactly_one_audit_row.
* M6. The entry of this file leaves the must_run list of tests/fences.json.
  test_this_suite_is_named_in_the_ci_skip_guard.
"""


def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    """The R8 guard of CI needs this file in a report, so a skip of the whole
    suite turns the run red (``tests/fences.json``, key ``r8``)."""
    assert "tests/unit/test_user_tool_audit.py" in _r8_lists.must_run()


def _dsn(url: Any) -> str:
    return url.render_as_string(hide_password=False)


def _manifest() -> dict[str, Any]:
    d = copy.deepcopy(MANIFEST)
    d["id"] = f"audit{TAG}-{next(_COUNTER)}"
    return d


@pytest.fixture
def world(promoted, monkeypatch):  # noqa: F811
    """Org A and org B, the members and one group of org A. Studio and the
    package host are on for org A only."""
    p = promoted
    monkeypatch.setattr(get_settings(), "studio_orgs", "*")
    monkeypatch.setattr(get_settings(), "package_host_orgs", p.org_a)
    monkeypatch.setattr(get_settings(), "self_serve_signup_enabled", "")
    # SBX-12c: the repair of a member reads the run read, which needs the list.
    monkeypatch.setattr(get_settings(), "user_tool_share_orgs", p.org_a)
    with p.admin_engine.begin() as c:
        users: dict[str, str] = {}
        for email, org in ((OWEN, p.org_a), (ABE, p.org_a), (CAT, p.org_a), (ZED, p.org_b)):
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
            "VALUES (:g, :u, :org)"), {"g": gid, "u": users[CAT], "org": p.org_a})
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


def _user(org: str, email: str) -> UserContext:
    return UserContext(email=email, role=UserRole.EMPLOYEE,
                       access=build_access(list(PUBLISHER)), organization_id=org)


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
        return response.status_code or 200, got
    except HTTPException as exc:
        return exc.status_code, exc.detail
    finally:
        release_tenant(token)


def _rows(world: Any, pid: str) -> list[tuple[str, str, int | None, dict[str, Any]]]:
    """Each audit row of *pid*, oldest first, read as the superuser: the
    org, the actor, the version and the detail."""
    with world.p.admin_engine.connect() as c:
        return [(str(r[0]), str(r[1]), None if r[2] is None else int(r[2]), dict(r[3]))
                for r in c.execute(text(
                    "SELECT organization_id::text, user_email, app_version, detail "
                    "FROM app_audit WHERE app_id = CAST(:p AS uuid) ORDER BY id"),
                    {"p": pid}).all()]


@_DB_GATE
def test_each_act_on_a_tool_package_writes_exactly_one_audit_row(world) -> None:
    """Done-when 20 (SBX-F14). OWEN owns a tool package. He asks for the
    approval of version 1, and ABE rejects it. OWEN publishes version 2 and
    asks again, and ABE approves it. OWEN installs it for a group, shares it
    with CAT and takes the share back. ABE pauses and resumes the package,
    and OWEN removes the group install.

    Each act adds exactly one ``app_audit`` row of org A. The row names the
    actor, the package, the version of the act and the op. A request of
    version 2 is a second ``request``, so the test checks it as its own act.
    Org B sees no row, and an act of org B on the package writes none."""
    w = world
    a = w.a
    marks: list[tuple[str, int]] = []

    async def go() -> dict[str, Any]:
        out: dict[str, Any] = {}

        def mark(act: str) -> None:
            marks.append((act, len(_rows(w, pid))))

        async with tenant_session(a) as db:
            pkg = await store.create_package(db, OWEN, _manifest(), author=store.NO_HISTORY)
        pid = pkg.id
        out["pid"] = pid
        async with tenant_session(a) as db:
            assert await store.publish_version(db, OWEN, pid, "v1", catalog=CATALOG,
                                               files=FILES_ONE)
        out["start"] = len(_rows(w, pid))

        out["request"] = await _route(a, routes.request_approval, package_id=pid,
                                      version="1", user=_user(a, OWEN))
        mark("request")
        out["reject"] = await _route(a, routes.reject_approval, package_id=pid,
                                     version="1", user=_user(a, ABE))
        mark("reject")
        async with tenant_session(a) as db:
            found = await store.get_package(db, OWEN, pid)
            assert found is not None
            doc = {**found.manifest, "purpose": "Two."}
            assert await store.update_manifest(db, OWEN, pid, doc,
                                               author=store.NO_HISTORY) is not None
        async with tenant_session(a) as db:
            assert await store.publish_version(db, OWEN, pid, "v2", catalog=CATALOG,
                                               files=FILES_TWO)
        # The route of a publish moves the private install of the owner. The
        # store call above does not, so the install store writes it here.
        async with tenant_session(a) as db:
            await host.install(db, app_id=pid, version=2, scope_subject=OWEN,
                               scope_kind="private", installed_by=OWEN, ends_at=None,
                               contributions=[])
        out["publish_2"] = len(_rows(w, pid))
        out["request_2"] = await _route(a, routes.request_approval, package_id=pid,
                                        version="2", user=_user(a, OWEN))
        mark("request_2")
        out["approve"] = await _route(a, routes.approve_approval, package_id=pid,
                                      version="2", request=_Body({}), user=_user(a, ABE))
        mark("approve")
        body = await with_consent(a, OWEN, pid, {"scope": OPS})
        out["install"] = await _route(a, routes.install_package, package_id=pid,
                                      request=_Body(body), user=_user(a, OWEN))
        mark("install")
        out["share"] = await _route(a, routes.share_package, package_id=pid,
                                    request=_Body({"people": [CAT]}), user=_user(a, OWEN))
        mark("share")
        out["unshare"] = await _route(a, routes.unshare_package, package_id=pid,
                                      email=CAT, user=_user(a, OWEN))
        mark("unshare")
        # SBX-12c: CAT runs version 2 by the group install, and repairs it.
        async with tenant_session(a) as db:
            out["member_repair"] = await store.persist_member_repair(
                db, CAT, pid, base_version=2, base_sha256=store.check_files(FILES_TWO)[1],
                base_via=store.VIA_INSTALL, files={**FILES_TWO, "main.py": "print('cat')\n"},
                catalog=CATALOG, gates=lambda: True, repair_of=str(uuid.uuid4()))
        mark("member_repair")
        async with tenant_session(a) as db:
            out["pause"] = await store.pause_package(db, ABE, pid)
        mark("pause")
        async with tenant_session(a) as db:
            out["resume"] = await store.resume_package(db, ABE, pid)
        mark("resume")
        out["uninstall"] = await _route(a, routes.uninstall_package, package_id=pid,
                                        request=_Body({"scope": OPS}), user=_user(a, OWEN))
        mark("uninstall")
        # SBX-12d: CAT removes the pin that the repair made.
        async with tenant_session(a) as db:
            out["pin_remove"] = await store.remove_member_pin(db, CAT, pid)
        mark("pin_remove")
        async with tenant_session(w.b) as db:
            out["org_b_pause"] = await store.pause_package(db, ZED, pid)
        out["org_b_share"] = await _route(w.b, routes.share_package, package_id=pid,
                                          request=_Body({"people": [ZED]}),
                                          user=_user(w.b, ZED))
        return out

    async def run() -> dict[str, Any]:
        async with tenant_engine_scope(_dsn(w.p.app_url)):
            return await go()

    out = asyncio.run(run())
    pid = out["pid"]
    for act in ("request", "reject", "request_2", "approve", "install", "share", "unshare",
                "uninstall"):
        assert out[act][0] in (200, 201, 202), (act, out[act])
    assert out["member_repair"].version == 3 and out["member_repair"].published_by == CAT
    assert out["pin_remove"] == 3
    assert out["pause"] is not None and out["pause"].changed
    assert out["resume"] is not None and out["resume"].changed

    rows = _rows(w, pid)
    # Each act adds exactly one row, and the publish of version 2 adds its own.
    counts = [n for _, n in marks]
    before = [out["start"], counts[0], out["publish_2"], *counts[2:-1]]
    deltas = {act: n - b for (act, n), b in zip(marks, before, strict=True)}
    assert deltas == {act: 1 for act, _ in marks}, deltas

    acts = {act: rows[n - 1] for act, n in marks}
    want: dict[str, tuple[str, int, str, str | None]] = {
        "request": (OWEN, 1, store.REVIEW_OP, "pending"),
        "reject": (ABE, 1, store.REVIEW_OP, "rejected"),
        "request_2": (OWEN, 2, store.REVIEW_OP, "pending"),
        "approve": (ABE, 2, store.REVIEW_OP, "approved"),
        "install": (OWEN, 2, "package.install", None),
        "share": (OWEN, 2, "package.share", None),
        "unshare": (OWEN, 2, "package.unshare", None),
        "pause": (ABE, 2, store.PAUSE_OP, None),
        "resume": (ABE, 2, store.RESUME_OP, None),
        "uninstall": (OWEN, 2, "package.uninstall", None),
        "member_repair": (CAT, 3, store.REPAIR_PIN_OP, None),
        "pin_remove": (CAT, 3, store.REPAIR_PIN_REMOVE_OP, None),
    }
    for act, (actor, version, op, review) in want.items():
        org, who, got_version, detail = acts[act]
        assert org == w.a, act
        assert who == actor, (act, who)
        assert got_version == version, (act, got_version)
        assert detail.get("op") == op, (act, detail)
        if review is not None:
            assert detail.get("review") == review, (act, detail)
    # The nine acts of done-when 20 each have their row above.
    assert {op for _, op, _ in ACTS} == {op for _, _, op, _ in want.values()}

    # Org B reaches no package of org A, so its acts write nothing.
    assert out["org_b_pause"] is None
    assert out["org_b_share"][0] == 404, out["org_b_share"]
    assert len(_rows(w, pid)) == len(rows)
    assert {org for org, _, _, _ in rows} == {w.a}
