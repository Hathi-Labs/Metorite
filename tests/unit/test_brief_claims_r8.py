"""WS-BRIEF BR-4e — no line of a stored brief lacks a claim row (R8).

Spec: ``project-docs/specs/core_brief.md`` §10 row 3, third clause: "A
``delivered`` run with a line that has no claim row fails the R8 test."
The first two clauses (a sentence that cites no claim, a number that no
cited claim holds) are pure, in ``test_brief_claim_fence.py``.

The suite runs the real gather and run path (``brief.run``) on a fixture
day, with the ``world`` fixture of ``test_brief_run_r8.py`` (a real
database, a fake feed). Then it reads each ``ready`` and ``delivered`` run
the way the member does: the body of ``GET /brief/today`` and the pills of
the chat turn (``chat_brief.stored_parts``). Every line that the member
reads must be the text of a ``brief_claims`` row of the run, and the lead
must rest on rows: a template lead counts the line rows, and a model lead
cites rows of its own run.

**The mutations (R7).** Commit before each, and restore with git after.

* M1. ``run._gather``: ``await store.add_claims(db, member, run.id,
  claims[1:])``. ``test_r8_each_line_a_member_reads_has_a_claim_row`` goes red.
* M2. ``gather.claims``: ``if claim is not None: out.append(claim)`` becomes
  ``out.append(claim)`` after a ``dataclasses.replace(claim, text="x")``.
  The same test goes red: the line is not the text of a row.
"""

# ruff: noqa: F811  (the world fixture is imported, and the helpers take it by name)

from __future__ import annotations

from datetime import timedelta
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common.db import bind_tenant, release_tenant
from gateway.brief import flags, gather
from gateway.brief import store as brief_store
from gateway.routes import brief_today, chat_brief
from sqlalchemy import text

from tests.unit.test_brief_run_r8 import (  # noqa: F401
    ANA,
    BEN,
    T1,
    _claims,
    _go,
    _runs,
    _seed_and_run,
    app_engine,
    card,
    promoted,
    world,
)
from tests.unit.test_h3_rls_promotion_rehearsal import _DB_GATE

pytestmark = _DB_GATE


def _cards() -> list[dict]:
    return [card("tasks:0042", "block_soon", group="now"), card("email:acc:t1"),
            card("tasks:0043", "overdue", fingerprint=None),
            card("approvals:7", "approval_waiting")]


def _stored(world: Any, run: Any) -> list[Any]:
    """The claim rows of *run*, as the table holds them (admin read)."""
    return _claims(world, str(run.id), numbers=True)


def _member_reads(world: Any, run: Any, org: str) -> tuple[list[str], list[str]]:
    """The lines of *run* as ``GET /brief/today`` and the chat turn give
    them to the member."""
    from acb_auth import UserContext, UserRole, build_access

    user = UserContext(email=run.member_email, role=UserRole.EMPLOYEE, organization_id=org,
                       access=build_access(["feature:chat"], roles=["member"]))

    async def go() -> tuple[list[str], list[str]]:
        token = bind_tenant(org)
        try:
            body = await brief_today.get_today(kind="brief", user=user)
            from gateway.db import tenant_session

            async with tenant_session() as db:
                claims = await brief_store.read_claims(db, run.member_email, str(run.id))
        finally:
            release_tenant(token)
        got = chat_brief.stored_parts(
            brief_store.Run(
                id=str(run.id), member_email=run.member_email, kind=run.kind,
                local_date=run.local_date, slot_at=run.slot_at, state=run.state,
                lead=run.lead, lead_source=run.lead_source,
                lead_claim_ids=tuple(str(i) for i in (run.lead_claim_ids or ())),
                model_request_id=None, unattended_run_id=None, error=run.error,
                created_at=run.created_at, ready_at=run.ready_at,
                delivered_at=run.delivered_at), claims)
        pills = list(got[1].lines) if got is not None else []
        return [c["text"] for c in body["claims"] if c["section"] != "numbers"], pills

    return _go(world, go)


def _check_run(world: Any, run: Any, org: str) -> None:
    rows = _stored(world, run)
    lines = [r for r in rows if r.section != "numbers"]
    texts = {r.text for r in rows}
    assert lines, f"{run.member_email}: a {run.state} run has no line claim"
    api_lines, pills = _member_reads(world, run, org)
    for line in [*api_lines, *pills]:
        assert line in texts, f"a line the member reads has no claim row: {line!r}"
    assert len(api_lines) == len(lines) == len(pills)
    if run.lead_source == "template":
        # "Your day, Tue 10 Mar. N things need you." counts the line rows.
        n = int(run.lead.rsplit(". ", 1)[1].split()[0])
        assert n == len(lines), f"the lead counts {n} things, the rows hold {len(lines)}"
    else:
        ids = {str(r.id) for r in rows}
        assert run.lead_claim_ids and {str(i) for i in run.lead_claim_ids} <= ids


def _served(world: Any, monkeypatch: pytest.MonkeyPatch) -> list[Any]:
    monkeypatch.setattr(flags, "get_settings", lambda: SimpleNamespace(
        brief_enabled=True, brief_orgs=world.p.org_a, brief_in_app=True))
    monkeypatch.setattr(brief_today, "_now", lambda: T1 + timedelta(minutes=30))
    world.cards[ANA] = _cards()
    world.cards[BEN] = [card("email:acc:t9", "needs_reply")]
    _seed_and_run(world)
    runs = [r for r in _runs(world) if r.state in ("ready", "delivered")]
    assert {r.member_email for r in runs} == {ANA, BEN}
    return runs


def test_r8_each_line_a_member_reads_has_a_claim_row(world, monkeypatch) -> None:
    """Acceptance (§10 row 3, clause 3): the real run makes ``delivered``
    runs, and each line of each run has a ``brief_claims`` row."""
    runs = _served(world, monkeypatch)
    assert all(r.state == "delivered" for r in runs)
    for run in runs:
        _check_run(world, run, world.p.org_a)


def test_r8_a_ready_run_has_a_claim_row_for_each_line(world, monkeypatch) -> None:
    """The same, with the in-app surface off: the run ends ``ready``."""
    monkeypatch.setattr(flags, "get_settings", lambda: SimpleNamespace(
        brief_enabled=True, brief_orgs=world.p.org_a, brief_in_app=False))
    world.cards[ANA] = _cards()
    world.cards[BEN] = []
    _seed_and_run(world)
    runs = [r for r in _runs(world) if r.state == "ready"]
    assert [r.member_email for r in runs] == [ANA]
    rows = _stored(world, runs[0])
    assert {r.text for r in rows if r.section != "numbers"} >= {
        c.text for c in gather.claims(_cards(), T1)}
    assert len([r for r in rows if r.section != "numbers"]) == len(gather.shown(_cards()))


def test_r8_the_mutated_pipeline_is_caught(world, monkeypatch) -> None:
    """Shows the check bites: a gather that drops a claim row (M1, in the
    test process) leaves the lead with a line that no row backs."""
    from gateway.brief import run as brief_run

    real = brief_store.add_claims

    async def drop_first(db: Any, member: str, run_id: str, claims: list) -> list[str]:
        return await real(db, member, run_id, claims[1:])

    monkeypatch.setattr(brief_run.store, "add_claims", drop_first)
    runs = _served(world, monkeypatch)
    with pytest.raises(AssertionError, match="the lead counts"):
        _check_run(world, next(r for r in runs if r.member_email == ANA), world.p.org_a)


def test_r8_the_check_reads_the_table(world, monkeypatch) -> None:
    """A row that is deleted after the run leaves the line with no row."""
    runs = _served(world, monkeypatch)
    ana = next(r for r in runs if r.member_email == ANA)
    with world.p.admin_engine.begin() as c:
        c.execute(text("DELETE FROM brief_claims WHERE run_id = CAST(:r AS uuid) "
                       "AND position = 0"), {"r": str(ana.id)})
    with pytest.raises(AssertionError):
        _check_run(world, ana, world.p.org_a)


@pytest.mark.xfail(strict=True, reason=(
    "FINDING (BR-4e): a shown card with no in-app href makes no claim row, but the "
    "template lead still counts it ('N things need you', plan.brief_parts over all "
    "cards). So the lead states a count that has one item with no claim row behind it."))
def test_r8_a_card_with_no_in_app_href_does_not_inflate_the_lead(world, monkeypatch) -> None:
    monkeypatch.setattr(flags, "get_settings", lambda: SimpleNamespace(
        brief_enabled=True, brief_orgs=world.p.org_a, brief_in_app=True))
    monkeypatch.setattr(brief_today, "_now", lambda: T1 + timedelta(minutes=30))
    world.cards[ANA] = [card("email:acc:t1"), card("tasks:0043", "overdue", href="https://x.test/a")]
    world.cards[BEN] = []
    _seed_and_run(world)
    ana = next(r for r in _runs(world) if r.member_email == ANA)
    assert ana.state == "delivered"
    _check_run(world, ana, world.p.org_a)
