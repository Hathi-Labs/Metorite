"""STU-B6c-3b — the list of the named member and its needs row, on a real
database (R8).

Spec: ``project-docs/specs/ai_studio_rows/B6c-3.md`` (task 5054, D248.3).
Code: ``package_host/store.runs_named``, the route ``GET
/studio/run-as/consent`` (``routes/studio/packages.py::list_run_as_consent``)
and the Studio needs source (``routes/shell/needs.py::_studio_approvals``).
The hermetic half is ``TestTheStudioApprovalSource`` in
``tests/unit/test_shell_needs.py``.

The world is the world of ``test_studio_run_as_r8.py``: the real create,
publish, install, route and consent handlers, on a phase-4 promoted scratch
database, as the non-privileged app role, so FORCE RLS binds each
statement. Org A has Owen (the owner, a holder of ``studio:publish``), Mia in
``ops`` and Ned in ``eng``. Org B has Zed. Mia and Ned hold
``feature:studio`` only.

Run (a PRIVATE ladder database, one R8 suite at a time)::

    export TENANT_LADDER_DATABASE_URL=postgresql+psycopg://acb:acb@127.0.0.1:<port>/<db>
    uv run pytest tests/unit/test_studio_run_as_waits_r8.py -v -rs

Without the database every test here SKIPS, and the run reads green. A skip
is not a pass.

**Acceptance and the mutation that each case catches (R7).**

a. Owen names Mia on two installs. Mia lists the two, with Owen as the
   setter and no consent, and gets one needs row for each, with no
   ``studio:publish``. Ned lists none and gets no row. Mutation: drop
   ``AND run_as = :member`` from ``store._RUN_AS_NAMED_SQL`` -> Ned lists
   the installs -> red. Mutation: put ``permission=STUDIO_APPROVAL_RIGHT``
   back on the registry -> Mia's source reads ``absent`` -> red.
b. The install of org B names the address of Mia (written as the
   superuser). Mia, bound to org A, never lists it. Mutation: read through a
   session that is not bound to the org (the superuser engine) -> the org B
   install shows -> red. Dropping only the org filter of the SQL stays green,
   because FORCE RLS still binds the row: the two layers hold it together.
c. Owen names himself. The list shows the install as consented, and no
   needs row comes. Then the superuser clears the stamp, as on a row set
   before migration 611, and still no row comes. Mutation: drop the
   ``_same_person`` check in ``needs._studio_run_as_rows`` -> a row comes
   -> red.
d. Mia consents. The list shows ``consented`` true, and the needs row goes.
   Mutation: drop the ``consented`` check in ``_studio_run_as_rows`` -> the
   row stays -> red.
e. ``PACKAGE_HOST_ORGS`` does not hold org A: the route answers 404, and the
   needs source of Mia reads ``absent`` with no row. ``STUDIO_ORGS`` off
   gives the same. Mutation: drop the host check of the route -> 200 ->
   red (the ``package_host_orgs`` case).
f. A paused install leaves the list. Mutation: drop ``AND state =
   'active'`` -> red.

**R7: the mutations ran on 2026-12-04, on a scratch slot of ``r8run``.**
Each line names the mutation and what went red in this file (7 tests).

* M1 (case a): drop ``AND run_as = :member`` from ``_RUN_AS_NAMED_SQL``.
  5 failed.
* M2 (case a): put ``permission=STUDIO_APPROVAL_RIGHT`` back on the
  registry. Cases a and d, 2 failed.
* M3 (case b): drop the org filter of ``_RUN_AS_NAMED_SQL``. 0 failed, as
  the note of case b says: FORCE RLS still binds the row.
* M4 (case c): drop the ``_same_person`` check. Case c, 1 failed.
* M5 (case d): drop the ``consented`` check. Case d, 1 failed.
* M6 (case e): drop the host check of the route. 1 failed.
* M7: read the run-as rows with the host off. 0 failed here, because a
  member with no right and the host off is ``absent`` first. The hermetic
  twin ``test_with_the_host_off_a_holder_reads_no_run_as_list`` holds it.
* M8 (case f): drop ``AND state = 'active'``. 1 failed.
"""

from __future__ import annotations

from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import get_settings
from acb_common.db import bind_tenant, release_tenant
from gateway.routes.shell import needs as shell
from sqlalchemy import text

from tests.unit.test_studio_run_as_r8 import (  # noqa: F401
    MIA,
    MIA_LOW,
    NED,
    OPS,
    OWEN,
    PUBLISHER,
    STUDIO,
    _admin,
    _call,
    _consent,
    _run,
    _set,
    _user,
    app_engine,
    promoted,
    world,
)
from tests.unit.test_studio_run_as_r8 import pytestmark as _DB

pytestmark = _DB

ROW = shell.RUN_AS_ROW + ":"


async def _list(org: str, email: str, grants: tuple[str, ...] = STUDIO) -> tuple[int, Any]:
    """The route of STU-B6c-3b, as *email* in *org*."""
    return await _call("list_run_as_consent", org, email, grants=grants)


async def _needs(org: str, email: str, grants: tuple[str, ...] = STUDIO) -> dict[str, Any]:
    """The needs answer of *email* in *org*, through the real route."""
    token = bind_tenant(org)
    try:
        return await shell.shell_needs(limit=50, user=_user(org, email, grants))
    finally:
        release_tenant(token)


def _rows(answer: dict[str, Any]) -> list[dict[str, Any]]:
    return sorted((i for i in answer["items"] if i["id"].startswith(ROW)),
                  key=lambda i: i["id"])


@pytest.fixture(autouse=True)
def _slow_box(monkeypatch):
    """A shared box can be slow. The budget is not under test here."""
    monkeypatch.setattr(shell, "PROVIDER_TIMEOUT_S", 30.0)
    monkeypatch.setattr(shell, "TOTAL_BUDGET_S", 90.0)


class TestTheListOfTheNamedMember:
    def test_a_member_lists_only_the_installs_that_name_them(self, world):  # noqa: F811
        """Case a."""
        async def go() -> None:
            assert (await _set(world, OPS, MIA, consent=False))[0] == 200
            assert (await _set(world, "org", MIA, consent=False))[0] == 200
            status, got = await _list(world.a, MIA)
            assert status == 200, got
            items = sorted(got["items"], key=lambda i: i["scope"])
            assert [(i["package_id"], i["scope"], i["run_as"], i["set_by"], i["consented"])
                    for i in items] == [
                (world.pid, OPS, MIA_LOW, OWEN, False),
                (world.pid, "org", MIA_LOW, OWEN, False)]
            assert all(i["set_at"] for i in items) and got["truncated"] is False
            # Ned is named by no install.
            status, got = await _list(world.a, NED)
            assert (status, got["items"]) == (200, [])
            # Mia holds no studio:publish, and still gets the two rows.
            mia = await _needs(world.a, MIA)
            assert mia["sources"]["studio"] == "ok"
            rows = _rows(mia)
            assert [r["id"] for r in rows] == sorted(
                [f"{ROW}{world.pid}:{OPS}", f"{ROW}{world.pid}:org"])
            assert {r["href"] for r in rows} == {
                shell.run_as_href(world.pid, OPS), shell.run_as_href(world.pid, "org")}
            assert all(r["kind"] == "approval" and r["app"] == "studio" for r in rows)
            assert not _rows(await _needs(world.a, NED))
        _run(world, go)

    def test_an_install_of_another_org_never_shows(self, world):  # noqa: F811
        """Case b. The superuser writes the address of Mia into the org B
        install, so only the bound org keeps it out."""
        _admin(world, "UPDATE package_install SET run_as = :m, run_as_set_by = :z, "
               "run_as_set_at = now() WHERE id = CAST(:i AS uuid)",
               m=MIA_LOW, z="zed.someone@b6a.test", i=world.q_install)
        with world.p.admin_engine.connect() as c:
            assert c.execute(text(
                "SELECT count(*) FROM package_install WHERE run_as = :m"),
                {"m": MIA_LOW}).scalar_one() == 1

        async def go() -> None:
            status, got = await _list(world.a, MIA)
            assert (status, got["items"]) == (200, [])
            assert not _rows(await _needs(world.a, MIA))
        _run(world, go)

    def test_a_self_named_install_gives_no_needs_row(self, world):  # noqa: F811
        """Case c."""
        async def go() -> None:
            assert (await _set(world, OPS, OWEN, consent=False))[0] == 200
            status, got = await _list(world.a, OWEN, PUBLISHER)
            assert status == 200, got
            assert [(i["scope"], i["set_by"], i["consented"]) for i in got["items"]] == [
                (OPS, OWEN, True)]
            owen = await _needs(world.a, OWEN, PUBLISHER)
            assert owen["sources"]["studio"] == "ok"
            assert not _rows(owen)
        _run(world, go)
        # A row set before migration 611 has no stamp. The setter alone
        # keeps it out of the needs list.
        _admin(world, "UPDATE package_install SET run_as_consented_at = NULL "
               "WHERE id = CAST(:i AS uuid)", i=world.ops)

        async def again() -> None:
            status, got = await _list(world.a, OWEN, PUBLISHER)
            assert status == 200, got
            assert [(i["set_by"], i["consented"]) for i in got["items"]] == [(OWEN, False)]
            assert not _rows(await _needs(world.a, OWEN, PUBLISHER))
        _run(world, again)

    def test_a_consented_install_gives_no_needs_row(self, world):  # noqa: F811
        """Case d."""
        async def go() -> None:
            assert (await _set(world, OPS, MIA, consent=False))[0] == 200
            assert [r["id"] for r in _rows(await _needs(world.a, MIA))] == [
                f"{ROW}{world.pid}:{OPS}"]
            assert (await _consent(world, OPS, MIA))[0] == 200
            status, got = await _list(world.a, MIA)
            assert status == 200, got
            assert [(i["scope"], i["consented"]) for i in got["items"]] == [(OPS, True)]
            assert not _rows(await _needs(world.a, MIA))
        _run(world, go)

    @pytest.mark.parametrize("setting", ["package_host_orgs", "studio_orgs"])
    def test_an_org_off_the_flag_gets_nothing(self, world, monkeypatch, setting):  # noqa: F811
        """Case e."""
        async def name() -> None:
            assert (await _set(world, OPS, MIA, consent=False))[0] == 200
        _run(world, name)
        monkeypatch.setattr(get_settings(), setting, str(world.b))

        async def go() -> None:
            status, _ = await _list(world.a, MIA)
            assert status == 404
            mia = await _needs(world.a, MIA)
            assert mia["sources"]["studio"] == "absent"
            assert not _rows(mia)
        _run(world, go)

    def test_a_paused_install_leaves_the_list(self, world):  # noqa: F811
        """Case f."""
        async def name() -> None:
            assert (await _set(world, OPS, MIA, consent=False))[0] == 200
        _run(world, name)
        _admin(world, "UPDATE package_install SET state = 'paused' WHERE id = CAST(:i AS uuid)",
               i=world.ops)

        async def go() -> None:
            status, got = await _list(world.a, MIA)
            assert (status, got["items"]) == (200, [])
        _run(world, go)
