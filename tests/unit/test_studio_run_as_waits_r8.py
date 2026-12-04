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
   gives the same, and so does ``STUDIO_RUN_AS_CONSENT_ORGS`` off (repair
   round 1). Mutation: drop the host check of the route -> 200 -> red (the
   ``package_host_orgs`` case).
f. A paused install leaves the list. Mutation: drop ``AND state =
   'active'`` -> red.
g. Migration 613 (at build) adds ``run_as_declined_at``, nullable with no
   default. Its CHECK refuses a refusal with a consent, and a refusal with
   no member.
h. Mia consents, then withdraws. The list says declined, the needs row stays
   away, and the run stays ``run_as_unconsented``.
i. Mia declines before a consent. The needs row goes.
j. Owen names Mia again after a decline. Both stamps are NULL, and the row
   comes back.
k. Mia consents after a decline. The refusal clears, and the run reads.
l. Bound to org B, a decline of the org A install gets 422 and writes
   nothing.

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

**Repair round 1 (2026-12-04, one ``r8run`` hold).** Each run took this
file, ``test_studio_run_as.py`` and ``test_shell_needs.py`` (246 tests).

* R-c: drop the ``_same_person`` check. Case c and the hermetic twin, 2
  failed.
* R-d: drop the ``consented`` check. Cases d and k and the twin, 3 failed.
* R-e1: drop the ``STUDIO_RUN_AS_CONSENT_ORGS`` check of the route. Case e
  (that flag) and the 2 hermetic route cases, 3 failed.
* R-e2: read the run-as rows with that flag off. Case e (that flag) and
  ``test_with_the_run_as_flag_off_a_plain_member_reads_absent``, 2 failed.
* R-e3: read the run-as rows with the host off. Case e (host) and 3 twin
  cases, 4 failed.
* R-g: drop the ``declined`` check of ``_studio_run_as_rows``. Cases h, i
  and j and the twin, 4 failed.
* R-h: leave the refusal out of ``_SET_RUN_AS_CONSENT_SQL``. Cases h, i and
  j, 3 failed.
* R-j: drop ``run_as_declined_at = NULL`` from ``_SET_RUN_AS_SQL``. Case j,
  1 failed.
* R-k: stamp the refusal on a consent too. Cases d, h and k, 3 failed (the
  CHECK refuses the write).
* R-n: test ``>= cap`` for ``truncated``. The hermetic case with 50 rows, 1
  failed.

**Repair round 2 (2026-12-04, one ``r8run`` hold).** Each run took this
file, ``test_studio_run_as.py``, ``test_shell_needs.py`` and
``test_my_day_cache.py``, with ``-x``, so each line names the first red test.

m. Owen names Mia on ops and on the org install. Mia leaves ops. Only the
   org install stays in her list and her needs. Org B shows none.
n. 51 newer consented group installs name Mia, and ops waits, the oldest.
   The list cuts at 50 and leaves ops out. The needs row of ops still comes.

* S1 (case m): drop the ``seen`` filter of ``_RUN_AS_NAMED_SQL``. Case m
  failed.
* S2 (case n): call ``read_run_as_named`` with ``pending_only`` False in
  the needs source. Case n and the hermetic needs fake failed.
* S3 (case n): make ``pending_only`` keep every row in the SQL. Case n
  failed.
* B1: drop ``_bump_my_day`` from ``_run_as_consent``.
  ``test_each_run_as_write_bumps_the_my_day_cache[consent]`` failed.
* B2: drop ``_bump_my_day`` from the PUT. The ``[put]`` case failed.
* H1: leave ``run_as_consent=1`` out of ``features_hash``.
  ``TestTheRunAsConsentFlagInTheKey`` failed.
"""

from __future__ import annotations

from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import get_settings
from acb_common.db import bind_tenant, release_tenant
from gateway.routes.shell import needs as shell
from gateway.routes.studio import invoke
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from tests.unit.test_studio_run_as_r8 import (  # noqa: F401
    _ROOT,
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
    _read,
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
    """A shared box can be slow. The budget is not under test here. The
    third switch of the slice is on for each org, as the world turns on the
    other two."""
    monkeypatch.setattr(shell, "PROVIDER_TIMEOUT_S", 30.0)
    monkeypatch.setattr(shell, "TOTAL_BUDGET_S", 90.0)
    monkeypatch.setattr(get_settings(), "studio_run_as_consent_orgs", "*")


def _stamps(w: Any, install: str) -> tuple[Any, Any]:
    """``run_as_consented_at`` and ``run_as_declined_at`` of *install*, read
    as the superuser."""
    with w.p.admin_engine.connect() as c:
        row = c.execute(text(
            "SELECT run_as_consented_at, run_as_declined_at FROM package_install "
            "WHERE id = CAST(:i AS uuid)"), {"i": install}).one()
    return row[0], row[1]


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

    @pytest.mark.parametrize("setting", ["package_host_orgs", "studio_orgs",
                                         "studio_run_as_consent_orgs"])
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


class TestTheRefusal:
    """Repair round 1 (V1, V2): migration 613 (at build) adds
    ``run_as_declined_at``. A withdraw and a decline stamp it, and the needs
    row goes. A consent clears it. A new name clears both stamps."""

    def test_the_migration_adds_one_column_and_its_check(self, world):  # noqa: F811
        """Case g. Found by content, never by number (R1)."""
        found = [p for p in (_ROOT / "infra" / "postgres").glob("*.sql")
                 if "ADD COLUMN IF NOT EXISTS run_as_declined_at" in p.read_text(encoding="utf-8")]
        assert len(found) == 1, found
        with world.p.admin_engine.connect() as c:
            col = c.execute(text(
                "SELECT is_nullable, column_default FROM information_schema.columns "
                "WHERE table_name = 'package_install' AND column_name = 'run_as_declined_at'")).one()
        assert (col[0], col[1]) == ("YES", None)
        # A row never holds a consent and a refusal together.
        with pytest.raises(IntegrityError):
            _admin(world, "UPDATE package_install SET run_as = :m, run_as_set_by = :o, "
                   "run_as_set_at = now(), run_as_consented_at = now(), "
                   "run_as_declined_at = now() WHERE id = CAST(:i AS uuid)",
                   m=MIA_LOW, o=OWEN, i=world.ops)
        # A refusal with no member.
        with pytest.raises(IntegrityError):
            _admin(world, "UPDATE package_install SET run_as_declined_at = now() "
                   "WHERE id = CAST(:i AS uuid)", i=world.org_install)

    def test_a_withdraw_clears_the_row(self, world):  # noqa: F811
        """Case h. Mutation: leave ``run_as_declined_at`` out of
        ``_SET_RUN_AS_CONSENT_SQL`` -> the row comes back -> red."""
        async def go() -> None:
            assert (await _set(world, OPS, MIA, consent=False))[0] == 200
            assert (await _consent(world, OPS, MIA))[0] == 200
            assert (await _consent(world, OPS, MIA, withdraw=True))[0] == 200
            status, got = await _list(world.a, MIA)
            assert status == 200, got
            assert [(i["consented"], i["declined"]) for i in got["items"]] == [(False, True)]
            assert not _rows(await _needs(world.a, MIA))
            # The run reads the consent only, so it stays refused.
            got = await _read(world.a, world.ops, "find", {})
            assert got.get("code") == invoke.RUN_AS_UNCONSENTED, got
        _run(world, go)
        consented, declined = _stamps(world, world.ops)
        assert consented is None and declined is not None

    def test_a_decline_before_a_consent_clears_the_row(self, world):  # noqa: F811
        """Case i. Mutation: drop the ``declined`` check of
        ``needs._studio_run_as_rows`` -> the row stays -> red."""
        async def go() -> None:
            assert (await _set(world, OPS, MIA, consent=False))[0] == 200
            assert _rows(await _needs(world.a, MIA))
            assert (await _consent(world, OPS, MIA, withdraw=True))[0] == 200
            assert not _rows(await _needs(world.a, MIA))
        _run(world, go)
        assert _stamps(world, world.ops)[1] is not None

    def test_a_new_name_brings_the_row_back(self, world):  # noqa: F811
        """Case j. Mutation: drop ``run_as_declined_at = NULL`` from
        ``_SET_RUN_AS_SQL`` -> the row stays away -> red."""
        async def go() -> None:
            assert (await _set(world, OPS, MIA, consent=False))[0] == 200
            assert (await _consent(world, OPS, MIA, withdraw=True))[0] == 200
            assert not _rows(await _needs(world.a, MIA))
            assert (await _set(world, OPS, MIA, consent=False))[0] == 200
            assert [r["id"] for r in _rows(await _needs(world.a, MIA))] == [
                f"{ROW}{world.pid}:{OPS}"]
        _run(world, go)
        assert _stamps(world, world.ops) == (None, None)

    def test_a_consent_after_a_decline_works(self, world):  # noqa: F811
        """Case k. Mutation: keep the refusal on a consent -> the CHECK
        refuses the write -> red."""
        async def go() -> None:
            assert (await _set(world, OPS, MIA, consent=False))[0] == 200
            assert (await _consent(world, OPS, MIA, withdraw=True))[0] == 200
            assert (await _consent(world, OPS, MIA))[0] == 200
            status, got = await _list(world.a, MIA)
            assert status == 200, got
            assert [(i["consented"], i["declined"]) for i in got["items"]] == [(True, False)]
            assert not _rows(await _needs(world.a, MIA))
            got = await _read(world.a, world.ops, "find", {})
            assert got.get("ok") is True, got
        _run(world, go)
        consented, declined = _stamps(world, world.ops)
        assert consented is not None and declined is None

    def test_org_b_cannot_stamp_a_refusal_in_org_a(self, world):  # noqa: F811
        """Case l. Bound to org B, the decline of the org A install finds no
        install, gets 422 and writes nothing."""
        async def go() -> None:
            assert (await _set(world, OPS, MIA, consent=False))[0] == 200
            status, _ = await _consent(world, OPS, MIA, withdraw=True, org=world.b)
            assert status == 422
            assert _rows(await _needs(world.a, MIA))
        _run(world, go)
        assert _stamps(world, world.ops) == (None, None)



class TestWhatTheMemberSees:
    """Repair round 2. Review R2: the list keeps only the installs that the
    member sees now (``resolve.reaching_installs``). Review item a: the needs
    source reads pending rows only, so consented rows never fill the cap."""

    def test_a_member_who_left_the_group_gets_no_row(self, world):  # noqa: F811
        """Case m. Owen names Mia on the ops install and the org install.
        Mia leaves ops. The ops install leaves her list and her needs, and
        the org install stays. Org B never shows either. Mutation: pass every
        install id as ``seen`` (drop the filter) -> the ops row stays -> red."""
        async def name() -> None:
            assert (await _set(world, OPS, MIA, consent=False))[0] == 200
            assert (await _set(world, "org", MIA, consent=False))[0] == 200
        _run(world, name)
        _admin(world, "DELETE FROM org_group_member WHERE user_id = CAST(:u AS uuid)",
               u=world.users[MIA])

        async def go() -> None:
            status, got = await _list(world.a, MIA)
            assert status == 200, got
            assert [i["scope"] for i in got["items"]] == ["org"]
            assert [r["id"] for r in _rows(await _needs(world.a, MIA))] == [
                f"{ROW}{world.pid}:org"]
            status, got = await _list(world.b, MIA)
            assert (status, got["items"]) == (200, [])
            assert not _rows(await _needs(world.b, MIA))
        _run(world, go)

    def test_consented_rows_never_hide_a_pending_one(self, world):  # noqa: F811
        """Case n. Mia waits on the ops install, the oldest. 51 newer group
        installs name her with her consent. The list cuts at 50 and leaves
        ops out, but the needs row of ops still comes. Mutation: read the
        needs source with ``pending_only`` False -> no row -> red."""
        _run(world, lambda: _set(world, OPS, MIA, consent=False))
        with world.p.admin_engine.begin() as c:
            cols = [r[0] for r in c.execute(text(
                "SELECT column_name FROM information_schema.columns "
                "WHERE table_name = 'package_install' ORDER BY ordinal_position")).all()]
            fixed = {"id": "gen_random_uuid()", "scope_subject": ":s",
                     "run_as_set_at": "now() + make_interval(secs => :n)",
                     "run_as_consented_at": "now()", "run_as_declined_at": "NULL"}
            pick = ", ".join(fixed.get(col, col) for col in cols)
            for n in range(1, 52):
                slug = f"many{n}x{OPS.removeprefix('group:ops')}"
                gid = c.execute(text(
                    "INSERT INTO org_group (organization_id, slug, display_name) "
                    "VALUES (:o, :s, :s) RETURNING id"), {"o": world.a, "s": slug}).scalar_one()
                c.execute(text(
                    "INSERT INTO org_group_member (group_id, user_id, organization_id) "
                    "VALUES (:g, CAST(:u AS uuid), :o)"),
                    {"g": gid, "u": world.users[MIA], "o": world.a})
                c.execute(text(
                    f"INSERT INTO package_install ({', '.join(cols)}) SELECT {pick} "
                    "FROM package_install WHERE id = CAST(:i AS uuid)"),
                    {"s": f"group:{slug}", "n": n, "i": world.ops})

        async def go() -> None:
            status, got = await _list(world.a, MIA)
            assert status == 200, got
            assert (len(got["items"]), got["truncated"]) == (50, True)
            assert OPS not in [i["scope"] for i in got["items"]]
            assert [r["id"] for r in _rows(await _needs(world.a, MIA))] == [
                f"{ROW}{world.pid}:{OPS}"]
        _run(world, go)
