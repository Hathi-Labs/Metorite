"""WS-STU I9b-2 — the approval of the org ACCOUNT, and its pin, on a real database (R8).

Spec: ``project-docs/specs/ai_studio_rows/I9b-2.md``. Code: the migration that
adds ``studio_org_account_approvals`` (620 at build),
``gateway/studio/account_approvals.py`` (the one SQL of the table),
``gateway/connections/store.py`` (``consent_id``, ``met_providers``,
``org_account``), ``gateway/package_host/resolve.py`` (``need_reason``, the
one rule) and ``gateway/routes/studio/packages.py``
(``POST /studio/packages/{id}/versions/{n}/approval/account``). The hermetic
twin is ``tests/unit/test_studio_account_approval.py``.

The real handlers run on a phase-4 promoted scratch database, as the
non-privileged app role, so FORCE RLS binds each statement. It reuses the world
of ``test_studio_connections_whose_r8.py``: org A has Owen (the owner and the
publisher), Ada (an admin) and Mel (a member). Org B has Zed (the owner of
its app) and Yan (an admin). ``STUDIO_CONNECTION_GATE_ORGS`` is on.

Run (a PRIVATE ladder database, one R8 suite at a time)::

    export TENANT_LADDER_DATABASE_URL=<the DSN of your private database>
    uv run pytest tests/unit/test_studio_account_approval_r8.py -v -rs -p no:randomly

Without the database every test here SKIPS, and the run reads green. A skip
is not a pass.

**The mutations of the row.** Each ran on 2026-12-04, and the build report
names the red test of each.

* P1. The migration: the connection key on ``connection_id`` only (drop the
  ``organization_id`` of the pin). ``test_org_b_never_meets_org_a_approval``
  goes red.
* P2. ``resolve._pinned_rows``: drop the ``consent_id`` test.
  ``test_same_account_reconnect_asks_again`` goes red.
* P3. ``packages_store.review_for_account``: drop the refusal of the
  publisher and the owner. ``test_publisher_and_owner_cannot_approve_account``
  goes red.
* P4. ``packages_store._REVIEW_READ_SQL``: drop ``FOR UPDATE OF v``.
  ``test_account_approval_waits_for_the_version_lock`` goes red.
* P5. ``account_approvals._PINS_SQL``: ``version <= :v`` (a widened version
  keeps the old approval). ``test_widened_version_asks_again`` goes red.
* P6. The migration: drop ``ON DELETE CASCADE`` of the connection key.
  ``test_deleted_connection_cascades_unmet`` goes red.
* P7 (review P2). ``account_approvals.approve_account``: drop the test of the
  consent of the body. ``test_reconnect_between_read_and_approve_409`` goes
  red.
"""

from __future__ import annotations

import threading
import time
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common.db import tenant_session
from gateway.connections import store as connections_store
from sqlalchemy import exc as sa_exc
from sqlalchemy import text

from tests.unit._tenant_ladder import HARNESS_POLICY
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    promoted,
)
from tests.unit.test_studio_connections_whose_r8 import (
    _MIDS,
    _WAITS,
    TALLY,
    _approve_account,
    _door,
    _installed,
    _live,
    _manifest,
    _run,
    _sidebar,
)
from tests.unit.test_studio_connections_whose_r8 import (
    _pkg_call as _pkg_call,
)
from tests.unit.test_studio_connections_whose_r8 import world as _whose_world  # noqa: F401
from tests.unit.test_studio_package_approval_routes_r8 import (
    ADA,
    MEL,
    OWEN,
    TAG,
    ZED,
    _ask,
    _decide,
    _install_org,
)
from tests.unit.test_studio_package_approval_routes_r8 import (  # noqa: F401
    world as _base_world,
)

pytestmark = _DB_GATE

TABLE = "studio_org_account_approvals"
YAN = f"yan.{TAG}@j2b1.test"
PUBLISHER = ("feature:studio", "studio:publish")
#: The one sentence of an org need that waits for an admin, with its keys.
WAITS = {**_WAITS, "provider": TALLY, "as": "org"}


@pytest.fixture
def world(_whose_world):  # noqa: F811
    """The world of ``test_studio_connections_whose_r8.py`` (the gate on, a spy on
    the list action), and Yan, an admin of org B. The base teardown removes Yan."""
    w = _whose_world
    with w.p.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO app_user (email, display_name, role, status, organization_id) "
            "VALUES (:e, :e, 'employee', 'active', :org)"), {"e": YAN, "org": w.b})
    return w


def _need(scopes: list[str] | None = None) -> list[Any]:
    item: dict[str, Any] = {"name": TALLY, "as": "org"}
    if scopes is not None:
        item["scopes"] = scopes
    return [item]


async def _connect(org: str, *, owning_app: str = "integrations",
                   scopes: tuple[str, ...] = ()) -> tuple[str, str]:
    """Connect an org row of :data:`TALLY` through the REAL writer
    (``save_no_secret``), and give its id and its consent id."""
    async with tenant_session(org) as db:
        row = await connections_store.save_no_secret(
            db, org, TALLY, owning_app, provider_meta={"r8": "i9b2"},
            connected_by=ADA, scopes=scopes)
        consent = (await db.execute(text(
            "SELECT CAST(consent_id AS text) FROM integration_connections "
            "WHERE id = CAST(:i AS uuid)"), {"i": row.id})).scalar_one()
    return row.id, str(consent)


def _rows(world: Any, org: str, pid: str | None = None) -> list[tuple[Any, ...]]:
    """The approval rows of *org* (and of *pid*), read as the superuser."""
    sql = (f"SELECT CAST(app_id AS text), version, provider, CAST(connection_id AS text), "
           f"CAST(consent_id AS text), approved_scopes, approved_by FROM {TABLE} "
           "WHERE organization_id = CAST(:o AS uuid)")
    params: dict[str, Any] = {"o": org}
    if pid is not None:
        sql += " AND app_id = CAST(:p AS uuid)"
        params["p"] = pid
    with world.p.admin_engine.begin() as c:
        return [tuple(r) for r in c.execute(text(sql + " ORDER BY version"), params).all()]


def _state(world: Any, pid: str, v: int = 1) -> str:
    with world.p.admin_engine.begin() as c:
        return str(c.execute(text(
            "SELECT review_status FROM app_versions WHERE app_id = CAST(:p AS uuid) "
            "AND version = :v"), {"p": pid, "v": v}).scalar_one())


def _audits(world: Any, pid: str) -> list[dict[str, Any]]:
    with world.p.admin_engine.begin() as c:
        return [r[0] for r in c.execute(text(
            "SELECT detail FROM app_audit WHERE app_id = CAST(:p AS uuid) "
            "AND detail->>'op' = 'package.review' AND detail ? 'account' ORDER BY id"),
            {"p": pid}).all()]


# ── The rule: one org, one account, one consent, one version ──────────────


def test_org_b_never_meets_org_a_approval(world) -> None:
    """The approval of org A never meets a need of org B. Org B cannot name a
    version or an org row of org A, through the route or by SQL as the app role."""
    async def go() -> dict[str, Any]:
        pid_a = await _installed(world.a, OWEN, _need())
        row_a, _ = await _connect(world.a)
        approved_a = await _approve_account(world, world.a, pid_a, 1)
        mel_a = await _door(world.a, MEL, pid_a)
        # Org B: its own app, approved by Yan and installed for the org, and its own row.
        pid_b = await _live(world.b, ZED, _need())
        assert (await _ask(world.b, pid_b, 1, ZED))[0] == 202
        assert (await _decide("approve", world.b, pid_b, 1, who=YAN))[0] == 200
        install = await _pkg_call("install_package", world.b, ZED, package_id=pid_b,
                                  payload={"scope": "org"})
        await _connect(world.b)
        yan_b = await _door(world.b, YAN, pid_b)
        # Yan names the version of org A, and the org row of org A.
        other_version = await _approve_account(world, world.b, pid_a, 1, who=YAN,
                                               connection_id=row_a)
        other_row = await _approve_account(world, world.b, pid_b, 1, who=YAN,
                                           connection_id=row_a)
        return {"approved_a": approved_a, "mel_a": mel_a, "install": install,
                "yan_b": yan_b, "other_version": other_version, "other_row": other_row,
                "pid_a": pid_a, "pid_b": pid_b, "row_a": row_a}

    got = _run(world, go)
    assert got["approved_a"][0] == 200 and got["mel_a"][0] == 200
    assert got["install"][0] == 201, got["install"]
    assert got["yan_b"] == (409, WAITS), "org B has no approval: org A's never counts"
    assert got["other_version"][0] == 404
    assert got["other_row"][0] == 422, got["other_row"]
    assert _rows(world, world.b) == []
    # As the app role, bound to org B: org A's rows are not there, and a row of
    # org B that names the org row of org A fails the key that holds the org.
    from sqlalchemy import create_engine

    eng = create_engine(world.p.app_url, future=True)
    try:
        with eng.begin() as c:
            c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": world.b})
            assert c.execute(text(f"SELECT count(*) FROM {TABLE}")).scalar_one() == 0
        with pytest.raises(sa_exc.IntegrityError), eng.begin() as c:
            c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": world.b})
            c.execute(text(
                f"INSERT INTO {TABLE} (app_id, version, provider, connection_id, consent_id, "
                "approved_by) VALUES (CAST(:p AS uuid), 1, :pr, CAST(:c AS uuid), "
                "gen_random_uuid(), 'yan@x.test')"),
                {"p": got["pid_b"], "pr": TALLY, "c": got["row_a"]})
    finally:
        eng.dispose()
    assert world.ran == [1], world.ran


def test_account_b_after_approval_of_a_unmet(world) -> None:
    """The admin approved account A. A second org row (account B) does not meet
    the need once A is gone, until an admin approves B."""
    async def go() -> dict[str, Any]:
        pid = await _installed(world.a, OWEN, _need())
        row_a, _ = await _connect(world.a)
        row_b, _ = await _connect(world.a, owning_app="other")
        out = {"a": await _approve_account(world, world.a, pid, 1, connection_id=row_a)}
        out["both"] = await _door(world.a, MEL, pid)
        async with tenant_session(world.a) as db:
            await connections_store.disconnect(db, world.a, row_a)
        out["only_b"] = await _door(world.a, MEL, pid)
        out["side_b"] = await _sidebar(world.a, MEL)
        out["approve_b"] = await _approve_account(world, world.a, pid, 1, connection_id=row_b)
        out["after"] = await _door(world.a, MEL, pid)
        out["rows"] = _rows(world, world.a, pid)
        out["row_b"] = row_b
        return out

    got = _run(world, go)
    assert got["a"][0] == 200 and got["both"][0] == 200
    assert got["only_b"] == (409, WAITS)
    assert got["side_b"] is True
    assert got["approve_b"][0] == 200 and got["after"][0] == 200
    (row,) = got["rows"]
    assert row[3] == got["row_b"]


def test_same_account_reconnect_asks_again(world) -> None:
    """A write that is not a connect keeps the consent id, so the approval
    holds. A connect of the SAME row writes a new consent id, so the admin
    approves again. The second approval keeps the version ``approved``."""
    async def go() -> dict[str, Any]:
        pid = await _installed(world.a, OWEN, _need())
        row, first = await _connect(world.a)
        out = {"approve": await _approve_account(world, world.a, pid, 1)}
        out["met"] = await _door(world.a, MEL, pid)
        async with tenant_session(world.a) as db:
            await connections_store.merge_provider_meta(db, world.a, row, {"edition": "x"})
        out["kept"] = await _door(world.a, MEL, pid)
        again_row, second = await _connect(world.a)
        out["same_row"], out["consents"] = again_row == row, (first, second)
        out["asks"] = await _door(world.a, MEL, pid)
        out["again"] = await _approve_account(world, world.a, pid, 1)
        out["after"] = await _door(world.a, MEL, pid)
        out["rows"] = _rows(world, world.a, pid)
        return out

    got = _run(world, go)
    assert got["approve"][0] == 200 and got["approve"][1]["review_status"] == "approved"
    assert got["met"][0] == 200 and got["kept"][0] == 200
    assert got["same_row"] and got["consents"][0] != got["consents"][1]
    assert got["asks"] == (409, WAITS)
    assert got["again"][0] == 200 and got["again"][1]["review_status"] == "approved"
    assert got["after"][0] == 200
    (row,) = got["rows"]
    assert row[4] == got["consents"][1] and row[6] == ADA.lower()
    assert _state(world, row[0]) == "approved"
    audits = _audits(world, row[0])
    assert len(audits) == 2 and {a["review"] for a in audits} == {"approved"}
    assert all(a["account"]["provider"] == TALLY and a["by"] == ADA.lower() for a in audits)


def test_fewer_scopes_unmet_reconnect(world) -> None:
    async def go() -> tuple[tuple[int, Any], tuple[int, Any]]:
        pid = await _installed(world.a, OWEN, _need(["read", "write"]))
        await _connect(world.a, scopes=("read",))
        approve = await _approve_account(world, world.a, pid, 1)
        return approve, await _door(world.a, MEL, pid)

    approve, door = _run(world, go)
    assert approve[0] == 200 and approve[1]["approved_scopes"] == ["read"]
    assert door[0] == 409 and door[1]["reason"] == "reconnect"
    assert door[1]["message"] == (
        f"Ask an admin to reconnect {TALLY.removeprefix('mcp:')} with the scopes this app needs.")
    assert world.ran == []


def test_more_scopes_met(world) -> None:
    async def go() -> tuple[int, Any]:
        pid = await _installed(world.a, OWEN, _need(["read"]))
        await _connect(world.a, scopes=("read", "write", "admin"))
        assert (await _approve_account(world, world.a, pid, 1))[0] == 200
        return await _door(world.a, MEL, pid)

    status, _ = _run(world, go)
    assert status == 200 and world.ran == [1]


def test_widened_version_asks_again(world) -> None:
    """An approval names ONE version. A version that widens the scopes is a new
    version: its review and its account each wait for an admin."""
    async def go() -> dict[str, Any]:
        pid = await _installed(world.a, OWEN, _need(["read"]))
        await _connect(world.a, scopes=("read", "write"))
        assert (await _approve_account(world, world.a, pid, 1))[0] == 200
        out = {"v1": await _door(world.a, MEL, pid)}
        saved = await _pkg_call("save_draft", world.a, OWEN, package_id=pid,
                                payload=_manifest(_MIDS[pid], _need(["read", "write"]), "Wider."))
        published = await _pkg_call("publish", world.a, OWEN, package_id=pid, payload={})
        assert saved[0] == 200 and published[0] == 200
        assert (await _install_org(world.a, pid))[0] == 202
        assert (await _decide("approve", world.a, pid, 2))[0] == 200
        # The install pins version 2 (the install of a later slice does so).
        with world.p.admin_engine.begin() as c:
            c.execute(text("UPDATE package_install SET version = 2 "
                           "WHERE app_id = CAST(:p AS uuid) AND scope_kind = 'org'"), {"p": pid})
        out["v2"] = await _door(world.a, MEL, pid)
        out["approve_v2"] = await _approve_account(world, world.a, pid, 2)
        out["after"] = await _door(world.a, MEL, pid)
        out["rows"] = [(r[1], r[2]) for r in _rows(world, world.a, pid)]
        return out

    got = _run(world, go)
    assert got["v1"][0] == 200
    assert got["v2"] == (409, WAITS)
    assert got["approve_v2"][0] == 200 and got["after"][0] == 200
    assert got["rows"] == [(1, TALLY), (2, TALLY)]


# ── The route ─────────────────────────────────────────────────────────────


def test_publisher_and_owner_cannot_approve_account(world) -> None:
    async def go() -> dict[str, Any]:
        pid = await _live(world.a, OWEN, _need())
        assert (await _ask(world.a, pid, 1))[0] == 202
        await _connect(world.a)
        out = {"owner": await _approve_account(world, world.a, pid, 1, who=OWEN)}
        out["state"] = _state(world, pid)
        out["rows"] = _rows(world, world.a, pid)
        out["ada"] = await _approve_account(world, world.a, pid, 1)
        return out

    got = _run(world, go)
    assert got["owner"][0] == 403 and got["owner"][1]["code"] == "forbidden"
    assert got["state"] == "pending" and got["rows"] == []
    # A holder who is not the publisher moves the pending version to approved.
    assert got["ada"][0] == 200 and got["ada"][1]["review_status"] == "approved"
    assert _state(world, got["ada"][1]["package_id"]) == "approved"


def test_non_holder_403(world) -> None:
    async def go() -> dict[str, Any]:
        pid = await _installed(world.a, OWEN, _need())
        await _connect(world.a)
        out = {"mel": await _approve_account(world, world.a, pid, 1, who=MEL,
                                             grants=("feature:studio",))}
        out["bad_body"] = await _approve_account(world, world.a, pid, 1, who=MEL,
                                                 grants=("feature:studio",),
                                                 connection_id="not-a-uuid")
        out["rows"] = _rows(world, world.a, pid)
        return out

    got = _run(world, go)
    assert got["mel"][0] == 403 and got["bad_body"][0] == 403
    assert got["rows"] == []


def test_reconnect_between_read_and_approve_409(world) -> None:
    """I9b-2 review P2. The admin reads the org row and its consent. A connect
    of the same row (another account) writes a new consent. The approval with
    the consent that the admin read is 409 ``account_changed``. It writes no
    record and no audit row, and the version keeps its state. An approval of
    the consent now succeeds."""
    async def go() -> dict[str, Any]:
        pid = await _live(world.a, OWEN, _need())
        assert (await _ask(world.a, pid, 1))[0] == 202
        row, read = await _connect(world.a)                     # the read of the admin
        again, now = await _connect(world.a)                    # account B, same row
        out: dict[str, Any] = {"same_row": again == row, "consents": (read, now)}
        out["stale"] = await _approve_account(world, world.a, pid, 1, connection_id=row,
                                              consent_id=read)
        out["state"] = _state(world, pid)
        out["rows"] = _rows(world, world.a, pid)
        out["audits"] = _audits(world, pid)
        out["fresh"] = await _approve_account(world, world.a, pid, 1, connection_id=row,
                                              consent_id=now)
        out["pid"] = pid
        return out

    got = _run(world, go)
    assert got["same_row"] and got["consents"][0] != got["consents"][1]
    status, detail = got["stale"]
    assert status == 409 and detail["code"] == "account_changed", got["stale"]
    assert detail["message"].startswith("This account was connected again")
    assert got["state"] == "pending" and got["rows"] == [] and got["audits"] == []
    assert got["fresh"][0] == 200 and got["fresh"][1]["consent_id"] == got["consents"][1]
    assert _state(world, got["pid"]) == "approved"
    (row,) = _rows(world, world.a, got["pid"])
    assert row[4] == got["consents"][1]


def test_account_approval_waits_for_the_version_lock(world) -> None:
    """The route reads the version row ``FOR UPDATE OF v``. A writer that holds
    the row and rejects the version makes the route wait, then answer 409 with
    the new state, and write nothing."""
    async def setup() -> str:
        pid = await _installed(world.a, OWEN, _need())
        await _connect(world.a)
        return pid

    pid = _run(world, setup)
    held = threading.Event()

    def writer() -> None:
        with world.p.admin_engine.begin() as c:
            c.execute(text("UPDATE app_versions SET review_status = 'rejected' "
                           "WHERE app_id = CAST(:p AS uuid) AND version = 1"), {"p": pid})
            held.set()
            time.sleep(1.5)

    t = threading.Thread(target=writer)
    t.start()
    assert held.wait(10)

    async def go() -> tuple[int, Any]:
        return await _approve_account(world, world.a, pid, 1)

    status, detail = _run(world, go)
    t.join(10)
    assert status == 409 and detail["review_status"] == "rejected", (status, detail)
    assert _rows(world, world.a, pid) == []


def test_draft_private_group_org_need_text(world, monkeypatch) -> None:
    """An approval of the account never opens a draft, a private install or a
    group install: each keeps the reason ``org_approval`` and its sentence."""
    from gateway.routes.crm import access

    group = f"group:ops-{TAG}"

    async def _groups(_db: Any, email: str) -> set[str]:
        return {group} if email.strip().lower() == MEL.lower() else set()

    monkeypatch.setattr(access, "my_groups", _groups)

    async def go() -> dict[str, Any]:
        pid = await _installed(world.a, OWEN, _need())
        await _connect(world.a)
        assert (await _approve_account(world, world.a, pid, 1))[0] == 200
        out = {"org": await _door(world.a, MEL, pid), "draft": await _door(world.a, OWEN, pid)}
        for before, kind, subject in (("org", "group", group), ("group", "private", MEL.lower())):
            with world.p.admin_engine.begin() as c:
                # The org install of version 1 becomes a group install of
                # Mel's group, then a private install of Mel. Each other
                # install of the package stays.
                c.execute(text(
                    "UPDATE package_install SET scope_kind = :k, scope_subject = :s, "
                    "installed_by = :b WHERE app_id = CAST(:p AS uuid) AND version = 1 "
                    "AND scope_kind = :before"),
                    {"k": kind, "s": subject, "before": before,
                     "b": MEL.lower() if kind == "private" else OWEN.lower(), "p": pid})
            out[kind] = await _door(world.a, MEL, pid)
            out[kind + "_side"] = await _sidebar(world.a, MEL)
        return out

    got = _run(world, go)
    assert got["org"][0] == 200
    for case in ("draft", "group", "private"):
        assert got[case] == (409, WAITS), (case, got[case])
    assert got["group_side"] is True and got["private_side"] is True


def test_deleted_connection_cascades_unmet(world) -> None:
    async def go() -> dict[str, Any]:
        pid = await _installed(world.a, OWEN, _need())
        await _connect(world.a)
        assert (await _approve_account(world, world.a, pid, 1))[0] == 200
        out = {"met": await _door(world.a, MEL, pid), "before": len(_rows(world, world.a, pid))}
        async with tenant_session(world.a) as db:
            out["deleted"] = await connections_store.delete(db, world.a, TALLY, "integrations")
        out["after"] = len(_rows(world, world.a, pid))
        out["gone"] = await _door(world.a, MEL, pid)
        await _connect(world.a)                                  # a new row: a new id
        out["new_row"] = await _door(world.a, MEL, pid)
        return out

    got = _run(world, go)
    assert got["met"][0] == 200 and got["before"] == 1
    assert got["deleted"] is True and got["after"] == 0
    assert got["gone"] == (409, WAITS) and got["new_row"] == (409, WAITS)


def test_rls_forced_on_new_table(world) -> None:
    with world.p.admin_engine.begin() as c:
        rls, force = c.execute(text(
            "SELECT relrowsecurity, relforcerowsecurity FROM pg_class "
            "WHERE oid = to_regclass(:t)"), {"t": TABLE}).one()
        # The harness policy of owner parity is not a product policy (AROH-1i).
        policies = c.execute(text(
            "SELECT qual, with_check FROM pg_policies WHERE tablename = :t "
            "AND policyname <> :harness"), {"t": TABLE, "harness": HARNESS_POLICY}).all()
    assert rls is True and force is True
    assert len(policies) == 1
    assert all("NULLIF" in p[0] and "NULLIF" in p[1] for p in policies)

    async def go() -> None:
        pid = await _installed(world.a, OWEN, _need())
        await _connect(world.a)
        assert (await _approve_account(world, world.a, pid, 1))[0] == 200

    _run(world, go)
    assert len(_rows(world, world.a)) == 1
    from sqlalchemy import create_engine

    eng = create_engine(world.p.app_url, future=True)
    try:
        with eng.begin() as c:
            assert c.execute(text(f"SELECT count(*) FROM {TABLE}")).scalar_one() == 0
            c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": world.b})
            assert c.execute(text(f"SELECT count(*) FROM {TABLE}")).scalar_one() == 0
            c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": world.a})
            assert c.execute(text(f"SELECT count(*) FROM {TABLE}")).scalar_one() == 1
    finally:
        eng.dispose()


def test_the_backfill_and_the_default_give_each_row_a_consent_id(world) -> None:
    """The column default gives a row of the OLD writer (no ``consent_id``) a value."""
    with world.p.admin_engine.begin() as c:
        c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": world.a})
        consent = c.execute(text(
            "INSERT INTO integration_connections (organization_id, provider, owning_app, "
            "scope_kind, status, scopes) VALUES (CAST(:o AS uuid), :p, 'old', 'org', "
            "'connected', '{}') RETURNING consent_id"), {"o": world.a, "p": TALLY}).scalar_one()
        nulls = c.execute(text(
            "SELECT count(*) FROM integration_connections WHERE consent_id IS NULL")).scalar_one()
    assert consent is not None and nulls == 0
