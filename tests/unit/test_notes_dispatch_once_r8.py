"""Task 4778 (Rung 0, HIGH): a notes action item acts once, and only to an attendee (R8).

Owner answer 2e1a8c31 (2026-12-01): "Fix the two send risks before 3344
merges: two tabs or a retry can send one mail twice, and 'approve all' can
send to an address that the AI model wrote from the transcript."

The fault on main:

1. ``dispatch_action`` read ``dispatch_ref`` with no lock, and ``_mark``
   wrote it after ``send_message``. Two tabs, a retry, or approve-all beside a
   row click each sent the same mail. A failed result write after a send left
   the row a draft with no ref, so the next click sent again.
2. ``resolve_recipient`` passed a literal address from the model output, and
   a click sent to it.

The fix: ``dispatch._claim`` writes ``claim:<uuid>`` into ``dispatch_ref``
with a conditional UPDATE, committed before any outside act. ``_settle``
releases the claim only when no outside act completed. ``check_recipient``
lets a send go only to an attendee or to the owner.

The suite runs the real routes on the phase-4 promoted two-org catalog of
``test_h3_rls_promotion_rehearsal``, as the NON-privileged app role, so FORCE
RLS binds. Only the mailbox, the model and the audit sink are fakes. No mail
leaves, and no real mailbox connects.

Fences (R7):

* ``notes-dispatch-once-tabs`` (C1): two concurrent clicks send once.
* ``notes-dispatch-once-approve-all`` (C2): approve-all that races a row
  click sends once.
* ``notes-dispatch-send-raise-is-unsure`` (C3, review round 1): a send
  call that raised (``ProviderDidNotAnswer``, a timeout, an unknown error)
  can have sent, as HRD-20 says. The row keeps the claim and says
  ``UNSURE_EMAIL``, and no click sends again. RED on afc813713, which
  released the claim and sent again.
* ``notes-dispatch-retry-before-provider`` (C3b): a failure before the
  provider call (no mailbox) releases the claim, and the next click sends.
* ``notes-reject-live-claim`` (J1-J4, review round 1): reject on a live
  claim answers 409 and the item ends ``created``. Reject closes an UNSURE
  claim, and no click sends after it. Reject on a sent email answers 409. A
  late result write never puts ``created`` over the member's reject.
* ``notes-dispatch-look-alike`` (L1-L3, review round 1): ``straße`` and the
  Kelvin sign do not match a stored ASCII address, so the click drafts. An
  ASCII case change matches, and the send goes to the STORED address.
* ``notes-dispatch-no-resend-after-failed-mark`` (C4): the result write
  fails after a send. The row keeps the claim and says ``UNSURE_EMAIL``. No
  click, approve-all or auto_dispatch sends again.
* ``notes-dispatch-dead-claim`` (C5): the process stops after the send with
  no write. A click inside ``CLAIM_STALE_SECONDS`` gets ``CLAIM_BUSY``. A
  click after it gets ``UNSURE_EMAIL`` on the row. Neither sends.
* ``notes-dispatch-recipient-attendee`` (R1-R3): a literal address that is
  not an attendee gets a draft on a click. The owner's own address sends.
* ``notes-approve-all-dispatches`` (A1): approve-all sends each qualifying
  item once, stores ``created``, and a second approve-all sends nothing.
* ``notes-dispatch-persists-rotated-creds`` (P1): the real
  ``provider_session`` persists rotated credentials of the mailbox, in the
  bound tenant, after a click sends.

Run (a PRIVATE ladder database)::

    ~/lanes/r8run timeout 540 uv run pytest \\
        tests/unit/test_notes_dispatch_once_r8.py -q -rs

Without the database every test here SKIPS, and the run reads green. A skip
is not a pass.
"""
from __future__ import annotations

import asyncio
import json
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_auth import UserContext, UserRole
from acb_common.db import bind_tenant, release_tenant
from gateway.routes.notes import actions, dispatch
from sqlalchemy import text

from tests.unit._tenant_ladder import tenant_engine_scope

# ``promoted`` is a fixture, used by name.
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    promoted,
)

pytestmark = _DB_GATE

ATTENDEE = "dev@acme-4778o.test"
OUTSIDER = "outsider@evil-4778o.test"


class _Mailbox:
    """A fake provider. ``fail_sends`` makes that many sends raise first."""

    def __init__(self) -> None:
        self.sent: list[dict[str, Any]] = []
        self.drafts: list[dict[str, Any]] = []
        self.fail_sends = 0
        self.fail_with: Exception = RuntimeError("provider refused the send")
        self.calls = 0

    async def send_message(self, **kw: Any) -> str:
        self.calls += 1
        await asyncio.sleep(0.05)
        if self.fail_sends:
            self.fail_sends -= 1
            raise self.fail_with
        self.sent.append(kw)
        return f"msg-{len(self.sent)}"

    async def create_draft(self, **kw: Any) -> str:
        self.drafts.append(kw)
        return f"draft-{len(self.drafts)}"


def _seed(admin, org: str, owner: str, *, email_to: str = "Dev",
          items: int = 1, attendees: list | None = None,
          mailbox: bool = True) -> dict[str, Any]:
    mid = str(uuid.uuid4())
    aids = [str(uuid.uuid4()) for _ in range(items)]
    with admin.begin() as c:
        c.execute(text(
            "INSERT INTO meeting (id, organization_id, platform, start_at, title, "
            "status, owner_email, attendees) VALUES (CAST(:m AS uuid), "
            "CAST(:o AS uuid), 'meet', now(), 'Pricing', 'ready', :own, "
            "CAST(:att AS jsonb))"),
            {"m": mid, "o": org, "own": owner,
             "att": json.dumps(attendees if attendees is not None
                               else [{"name": "Dev", "email": ATTENDEE}])})
        for n, aid in enumerate(aids):
            c.execute(text(
                "INSERT INTO action_item (id, meeting_id, organization_id, "
                "description, confidence, status, kind, payload) VALUES "
                "(CAST(:a AS uuid), CAST(:m AS uuid), CAST(:o AS uuid), :d, 0.95, "
                "'draft', 'email', CAST(:p AS jsonb))"),
                {"a": aid, "m": mid, "o": org, "d": f"Send Dev the list {n}",
                 "p": json.dumps({"email_to": email_to,
                                  # Task 4829: a first-generate row.
                                  "regen": False})})
    account = _seed_mailbox(admin, org, owner) if mailbox else None
    return {"meeting": mid, "action": aids[0], "actions": aids,
            "account": account}


def _seed_mailbox(admin, org: str, owner: str) -> str:
    with admin.begin() as c:
        return str(c.execute(text(
            "INSERT INTO email_accounts (user_id, provider, email_address, "
            "credentials_encrypted, is_default, organization_id) VALUES "
            "(:u, 'microsoft', :e, 'blob-r8', true, CAST(:o AS uuid)) "
            "RETURNING id"),
            {"u": owner, "e": f"box-{uuid.uuid4().hex[:8]}@t4778o.test",
             "o": org}).scalar_one())


def _row(admin, aid: str) -> Any:
    with admin.connect() as c:
        return c.execute(text(
            "SELECT status, dispatch_ref, dispatch_error FROM action_item "
            "WHERE id = CAST(:a AS uuid)"), {"a": aid}).one()


def _drop(admin, owner: str, mid: str) -> None:
    with admin.begin() as c:
        c.execute(text("DELETE FROM action_item WHERE meeting_id = CAST(:m AS uuid)"),
                  {"m": mid})
        c.execute(text("DELETE FROM meeting WHERE id = CAST(:m AS uuid)"), {"m": mid})
        c.execute(text("DELETE FROM email_accounts WHERE user_id = :u"), {"u": owner})


@pytest.fixture
def rig(monkeypatch):
    """Fake only the mailbox, the model and the audit sink. The flag of
    ``auto_dispatch`` is on for each org (task 4778 slice B2), so the
    background run is a real path in each case."""
    import gateway.routes.email.core as email_core
    from acb_common import get_settings

    state: dict[str, Any] = {"box": _Mailbox()}

    @asynccontextmanager
    async def _session(_db, _user, *, account_id=None, **_kw):
        yield SimpleNamespace(provider=state["box"])

    async def _draft(*_a):
        # Long enough that two racing dispatches both pass their first read.
        await asyncio.sleep(0.2)
        return {"subject": "Price list", "body": "Here is the price list."}

    monkeypatch.setattr(email_core, "provider_session", _session)
    monkeypatch.setattr(dispatch, "_draft_email", _draft)
    monkeypatch.setattr(dispatch, "record", lambda _ev: None, raising=False)
    monkeypatch.setattr(get_settings(), "notes_auto_dispatch_orgs", "*")
    return state


@asynccontextmanager
async def _as_app_role(p, org: str) -> AsyncIterator[None]:
    """Bind ``org`` and point the shared engine at the app role, so FORCE RLS
    binds."""
    token = bind_tenant(org)
    try:
        url = p.app_url.render_as_string(hide_password=False)
        async with tenant_engine_scope(url):
            yield
    finally:
        release_tenant(token)


def _user(owner: str, org: str) -> UserContext:
    return UserContext(email=owner, role=UserRole.EMPLOYEE, organization_id=org)


def _owner() -> str:
    return f"member-{uuid.uuid4().hex[:8]}@t4778o.test"


def _fail_result_write(monkeypatch, *, unsure_too: bool = False) -> dict[str, bool]:
    """Make every result write of a dispatch raise, as a lost database would.
    The release of a claim (an error write) still runs. Set ``down`` False in
    the returned switch to bring the database back."""
    real_mark = dispatch._mark
    real_unsure = getattr(dispatch, "_mark_unsure", None)
    switch = {"down": True}

    async def _mark(action_id, *, ref, task_id, error, bound=False, claim=None):
        if error is None and switch["down"]:
            raise ConnectionError("the database went away after the send")
        kw = {"claim": claim} if claim is not None else {}
        await real_mark(action_id, ref=ref, task_id=task_id, error=error,
                        bound=bound, **kw)

    async def _unsure(*a, **k):
        if switch["down"]:
            raise ConnectionError("the database went away after the send")
        await real_unsure(*a, **k)

    monkeypatch.setattr(dispatch, "_mark", _mark)
    if unsure_too and real_unsure is not None:
        monkeypatch.setattr(dispatch, "_mark_unsure", _unsure)
    return switch


@asynccontextmanager
async def _as_owner_url(p, org: str) -> AsyncIterator[None]:
    """The owner URL, for ``auto_dispatch``. Before slice B2 of task 4778
    its session was unbound, so the app role read no row. Slice B2 binds
    it, and ``test_notes_auto_dispatch_flag_r8.py`` runs it as the app role."""
    token = bind_tenant(org)
    try:
        url = p.admin_engine.url.render_as_string(hide_password=False)
        async with tenant_engine_scope(url):
            yield
    finally:
        release_tenant(token)


# ── C1: two tabs ─────────────────────────────────────────────────────────────


async def test_c1_two_concurrent_clicks_send_once(promoted, rig):  # noqa: F811
    p, owner = promoted, _owner()
    ids = _seed(p.admin_engine, p.org_b, owner)
    user = _user(owner, p.org_b)
    try:
        async with _as_app_role(p, p.org_b):
            a, b = await asyncio.gather(
                dispatch.dispatch_action(ids["action"], user=user),
                dispatch.dispatch_action(ids["action"], user=user),
            )
        assert len(rig["box"].sent) == 1, "two tabs sent one mail twice"
        refs = sorted([a.dispatch_ref or "", b.dispatch_ref or ""])
        assert refs == ["", "sent:msg-1"]
        loser = a if a.dispatch_ref is None else b
        assert loser.dispatch_error == actions.CLAIM_BUSY
        row = _row(p.admin_engine, ids["action"])
        assert (row.status, row.dispatch_ref, row.dispatch_error) == (
            "created", "sent:msg-1", None)
    finally:
        _drop(p.admin_engine, owner, ids["meeting"])


# ── C2: approve-all races a row click ────────────────────────────────────────


async def test_c2_approve_all_racing_a_click_sends_once(promoted, rig):  # noqa: F811
    p, owner = promoted, _owner()
    ids = _seed(p.admin_engine, p.org_b, owner)
    user = _user(owner, p.org_b)
    try:
        async with _as_app_role(p, p.org_b):
            bulk, click = await asyncio.gather(
                actions.approve_all(
                    ids["meeting"], actions.BulkApproveRequest(min_confidence=0.8),
                    user=user),
                dispatch.dispatch_action(ids["action"], user=user),
            )
        assert len(rig["box"].sent) == 1, "approve-all and a click sent twice"
        assert (len(bulk.created) == 1) != (click.dispatch_ref is not None)
        row = _row(p.admin_engine, ids["action"])
        assert (row.status, row.dispatch_ref) == ("created", "sent:msg-1")
    finally:
        _drop(p.admin_engine, owner, ids["meeting"])


# ── C3: a raise of the send call is UNSURE ───────────────────────────────────


def _did_not_answer() -> Exception:
    from email_ingestion.providers.base import ProviderDidNotAnswer

    return ProviderDidNotAnswer("microsoft", "send")


@pytest.mark.parametrize("fail", [
    _did_not_answer, lambda: TimeoutError("read timed out"),
    lambda: RuntimeError("provider refused the send"),
], ids=["did-not-answer", "timeout", "unknown"])
async def test_c3_a_raise_of_the_send_call_never_sends_again(
    promoted, rig, fail,  # noqa: F811
):
    p, owner = promoted, _owner()
    ids = _seed(p.admin_engine, p.org_b, owner)
    user = _user(owner, p.org_b)
    rig["box"].fail_sends = 1
    rig["box"].fail_with = fail()
    try:
        async with _as_app_role(p, p.org_b):
            first = await dispatch.dispatch_action(ids["action"], user=user)
            assert first.dispatch_ref is None
            assert first.dispatch_error == dispatch.UNSURE_EMAIL
            row = _row(p.admin_engine, ids["action"])
            assert row.status == "draft" and actions.is_claim(row.dispatch_ref)
            assert row.dispatch_error == dispatch.UNSURE_EMAIL
            again = await dispatch.dispatch_action(ids["action"], user=user)
            bulk = await actions.approve_all(
                ids["meeting"], actions.BulkApproveRequest(min_confidence=0.0),
                user=user)
        assert again.dispatch_error == dispatch.UNSURE_EMAIL
        assert bulk.created == []
        assert rig["box"].calls == 1, "a send that raised was tried again"
    finally:
        _drop(p.admin_engine, owner, ids["meeting"])


async def test_c3b_a_failure_before_the_provider_releases_the_claim(
    promoted, rig,  # noqa: F811
):
    p, owner = promoted, _owner()
    ids = _seed(p.admin_engine, p.org_b, owner, mailbox=False)
    user = _user(owner, p.org_b)
    try:
        async with _as_app_role(p, p.org_b):
            first = await dispatch.dispatch_action(ids["action"], user=user)
        assert first.dispatch_error == "No email account connected for this user."
        row = _row(p.admin_engine, ids["action"])
        assert (row.status, row.dispatch_ref) == ("draft", None)
        _seed_mailbox(p.admin_engine, p.org_b, owner)
        async with _as_app_role(p, p.org_b):
            again = await dispatch.dispatch_action(ids["action"], user=user)
        assert again.dispatch_ref == "sent:msg-1" and again.dispatch_error is None
        assert len(rig["box"].sent) == 1
    finally:
        _drop(p.admin_engine, owner, ids["meeting"])


# ── J1-J4: reject and a claim ────────────────────────────────────────────────


async def test_j1_reject_during_a_send_answers_409(promoted, rig):  # noqa: F811
    from fastapi import HTTPException

    p, owner = promoted, _owner()
    ids = _seed(p.admin_engine, p.org_b, owner)
    user = _user(owner, p.org_b)

    async def _reject_soon():
        await asyncio.sleep(0.1)  # the click holds its claim now
        try:
            await actions.reject_action(ids["action"], user=user)
        except HTTPException as exc:
            return exc.status_code
        return 200

    try:
        async with _as_app_role(p, p.org_b):
            res, code = await asyncio.gather(
                dispatch.dispatch_action(ids["action"], user=user), _reject_soon())
        assert code == 409, "reject took a row while its mail was sending"
        assert res.dispatch_ref == "sent:msg-1"
        row = _row(p.admin_engine, ids["action"])
        assert (row.status, row.dispatch_ref) == ("created", "sent:msg-1")
    finally:
        _drop(p.admin_engine, owner, ids["meeting"])


async def test_j2_reject_closes_an_unsure_claim(promoted, rig):  # noqa: F811
    p, owner = promoted, _owner()
    ids = _seed(p.admin_engine, p.org_b, owner)
    user = _user(owner, p.org_b)
    rig["box"].fail_sends = 1
    try:
        async with _as_app_role(p, p.org_b):
            await dispatch.dispatch_action(ids["action"], user=user)
            out = await actions.reject_action(ids["action"], user=user)
            again = await dispatch.dispatch_action(ids["action"], user=user)
        assert out.status == "rejected"
        assert again.dispatch_ref is None
        assert _row(p.admin_engine, ids["action"]).status == "rejected"
        assert rig["box"].calls == 1
    finally:
        _drop(p.admin_engine, owner, ids["meeting"])


async def test_j3_reject_refuses_a_sent_email(promoted, rig):  # noqa: F811
    from fastapi import HTTPException

    p, owner = promoted, _owner()
    ids = _seed(p.admin_engine, p.org_b, owner)
    user = _user(owner, p.org_b)
    try:
        async with _as_app_role(p, p.org_b):
            await dispatch.dispatch_action(ids["action"], user=user)
            with pytest.raises(HTTPException) as exc:
                await actions.reject_action(ids["action"], user=user)
        assert exc.value.status_code == 409
        assert exc.value.detail == actions.REJECT_SENT
        assert _row(p.admin_engine, ids["action"]).status == "created"
    finally:
        _drop(p.admin_engine, owner, ids["meeting"])


async def test_j4_a_late_result_write_keeps_the_members_reject(
    promoted, rig,  # noqa: F811
):
    """A dead claim, closed by reject. The old dispatch then wakes up and
    writes its result. The reject stays."""
    p, owner = promoted, _owner()
    ids = _seed(p.admin_engine, p.org_b, owner)
    user = _user(owner, p.org_b)
    claim = f"{actions.CLAIM_PREFIX}{uuid.uuid4()}"
    with p.admin_engine.begin() as c:
        c.execute(text(
            "UPDATE action_item SET dispatch_ref = :c, "
            "dispatched_at = now() - interval '1 hour' WHERE id = CAST(:a AS uuid)"),
            {"c": claim, "a": ids["action"]})
    try:
        async with _as_app_role(p, p.org_b):
            await actions.reject_action(ids["action"], user=user)
            await dispatch._mark(ids["action"], ref="sent:late", task_id=None,
                                 error=None, bound=True, claim=claim)
        row = _row(p.admin_engine, ids["action"])
        assert row.status == "rejected", "the late write put created over a reject"
    finally:
        _drop(p.admin_engine, owner, ids["meeting"])


# ── C4: a failed mark after a send never sends again ─────────────────────────


async def test_c4_a_failed_mark_after_a_send_never_sends_again(
    promoted, rig, monkeypatch,  # noqa: F811
):
    p, owner = promoted, _owner()
    ids = _seed(p.admin_engine, p.org_b, owner)
    user = _user(owner, p.org_b)
    try:
        db = _fail_result_write(monkeypatch)
        async with _as_app_role(p, p.org_b):
            first = await dispatch.dispatch_action(ids["action"], user=user)
            assert len(rig["box"].sent) == 1
            assert first.dispatch_ref is None
            assert first.dispatch_error == dispatch.UNSURE_EMAIL
            row = _row(p.admin_engine, ids["action"])
            assert row.status == "draft"
            assert actions.is_claim(row.dispatch_ref), row.dispatch_ref
            assert row.dispatch_error == dispatch.UNSURE_EMAIL
            # The database is back. Each path still refuses to act again.
            db["down"] = False
            again = await dispatch.dispatch_action(ids["action"], user=user)
            bulk = await actions.approve_all(
                ids["meeting"], actions.BulkApproveRequest(min_confidence=0.0),
                user=user)
        async with _as_owner_url(p, p.org_b):
            await dispatch.auto_dispatch(ids["meeting"], owner)
        assert again.dispatch_ref is None
        assert again.dispatch_error == dispatch.UNSURE_EMAIL
        assert bulk.created == []
        assert len(rig["box"].sent) == 1, "a failed mark after a send sent again"
        assert rig["box"].drafts == []
    finally:
        _drop(p.admin_engine, owner, ids["meeting"])


# ── C5: the process stops after the send ─────────────────────────────────────


async def test_c5_a_dead_claim_never_sends_and_turns_unsure(
    promoted, rig, monkeypatch,  # noqa: F811
):
    p, owner = promoted, _owner()
    ids = _seed(p.admin_engine, p.org_b, owner)
    user = _user(owner, p.org_b)
    try:
        db = _fail_result_write(monkeypatch, unsure_too=True)
        async with _as_app_role(p, p.org_b):
            await dispatch.dispatch_action(ids["action"], user=user)
        assert len(rig["box"].sent) == 1
        row = _row(p.admin_engine, ids["action"])
        assert actions.is_claim(row.dispatch_ref) and row.dispatch_error is None
        db["down"] = False
        async with _as_app_role(p, p.org_b):
            busy = await dispatch.dispatch_action(ids["action"], user=user)
        assert busy.dispatch_error == actions.CLAIM_BUSY
        # The claim ages past CLAIM_STALE_SECONDS.
        with p.admin_engine.begin() as c:
            c.execute(text(
                "UPDATE action_item SET dispatched_at = now() - interval '1 hour' "
                "WHERE id = CAST(:a AS uuid)"), {"a": ids["action"]})
        async with _as_app_role(p, p.org_b):
            late = await dispatch.dispatch_action(ids["action"], user=user)
        assert late.dispatch_error == dispatch.UNSURE_EMAIL
        row = _row(p.admin_engine, ids["action"])
        assert actions.is_claim(row.dispatch_ref)
        assert row.dispatch_error == dispatch.UNSURE_EMAIL
        assert len(rig["box"].sent) == 1, "a dead claim sent again"
    finally:
        _drop(p.admin_engine, owner, ids["meeting"])


# ── R1-R3: the recipient rule ────────────────────────────────────────────────


async def test_r1_a_click_to_a_model_written_address_only_drafts(
    promoted, rig,  # noqa: F811
):
    p, owner = promoted, _owner()
    ids = _seed(p.admin_engine, p.org_b, owner, email_to=OUTSIDER)
    try:
        async with _as_app_role(p, p.org_b):
            res = await dispatch.dispatch_action(
                ids["action"], user=_user(owner, p.org_b))
        assert rig["box"].sent == [], "a click SENT to an address the model wrote"
        assert res.dispatch_ref == "draft:draft-1" and res.dispatch_error is None
        [draft] = rig["box"].drafts
        assert draft["to"] == [OUTSIDER]
        row = _row(p.admin_engine, ids["action"])
        assert (row.status, row.dispatch_ref) == ("created", "draft:draft-1")
    finally:
        _drop(p.admin_engine, owner, ids["meeting"])


async def test_r2_approve_all_to_a_model_written_address_only_drafts(
    promoted, rig,  # noqa: F811
):
    p, owner = promoted, _owner()
    ids = _seed(p.admin_engine, p.org_b, owner, email_to=OUTSIDER)
    try:
        async with _as_app_role(p, p.org_b):
            bulk = await actions.approve_all(
                ids["meeting"], actions.BulkApproveRequest(min_confidence=0.8),
                user=_user(owner, p.org_b))
        assert bulk.created == [ids["action"]]
        assert rig["box"].sent == [], "approve-all SENT to an address the model wrote"
        assert [d["to"] for d in rig["box"].drafts] == [[OUTSIDER]]
    finally:
        _drop(p.admin_engine, owner, ids["meeting"])


async def test_r3_the_owners_own_address_and_a_literal_attendee_send(
    promoted, rig,  # noqa: F811
):
    p, owner = promoted, _owner()
    mine = _seed(p.admin_engine, p.org_b, owner, email_to=owner.upper())
    theirs = _seed(p.admin_engine, p.org_b, f"x{owner}", email_to=ATTENDEE)
    try:
        async with _as_app_role(p, p.org_b):
            a = await dispatch.dispatch_action(
                mine["action"], user=_user(owner, p.org_b))
            b = await dispatch.dispatch_action(
                theirs["action"], user=_user(f"x{owner}", p.org_b))
        assert a.dispatch_ref == "sent:msg-1" and b.dispatch_ref == "sent:msg-2"
        # Review round 1: the send goes to the STORED address, not the text.
        assert [s["to"] for s in rig["box"].sent] == [[owner], [ATTENDEE]]
    finally:
        _drop(p.admin_engine, owner, mine["meeting"])
        _drop(p.admin_engine, f"x{owner}", theirs["meeting"])


# ── L1-L3: a look-alike address ──────────────────────────────────────────────


@pytest.mark.parametrize(("stored", "written"), [
    ("bob@strasse.test", "bob@straße.test"),
    ("kim@acme.test", "\u212aim@acme.test"),
], ids=["sharp-s", "kelvin-sign"])
async def test_l1_a_look_alike_address_only_drafts(
    promoted, rig, stored, written,  # noqa: F811
):
    p, owner = promoted, _owner()
    ids = _seed(p.admin_engine, p.org_b, owner, email_to=written,
                attendees=[{"name": "Bob", "email": stored}])
    try:
        async with _as_app_role(p, p.org_b):
            res = await dispatch.dispatch_action(
                ids["action"], user=_user(owner, p.org_b))
        assert rig["box"].sent == [], f"a click SENT to the look-alike {written!r}"
        assert res.dispatch_ref == "draft:draft-1"
        assert [d["to"] for d in rig["box"].drafts] == [[written]]
    finally:
        _drop(p.admin_engine, owner, ids["meeting"])


async def test_l2_an_ascii_case_change_sends_to_the_stored_address(
    promoted, rig,  # noqa: F811
):
    p, owner = promoted, _owner()
    ids = _seed(p.admin_engine, p.org_b, owner, email_to=ATTENDEE.upper())
    try:
        async with _as_app_role(p, p.org_b):
            res = await dispatch.dispatch_action(
                ids["action"], user=_user(owner, p.org_b))
        assert res.dispatch_ref == "sent:msg-1"
        assert [s["to"] for s in rig["box"].sent] == [[ATTENDEE]]
    finally:
        _drop(p.admin_engine, owner, ids["meeting"])


# ── A1: approve-all ──────────────────────────────────────────────────────────


async def test_a1_approve_all_dispatches_each_item_once(promoted, rig):  # noqa: F811
    p, owner = promoted, _owner()
    ids = _seed(p.admin_engine, p.org_b, owner, items=2)
    user = _user(owner, p.org_b)
    body = actions.BulkApproveRequest(min_confidence=0.8)
    try:
        async with _as_app_role(p, p.org_b):
            first = await actions.approve_all(ids["meeting"], body, user=user)
            second = await actions.approve_all(ids["meeting"], body, user=user)
        assert sorted(first.created) == sorted(ids["actions"])
        assert second.created == []
        assert len(rig["box"].sent) == 2
        for aid in ids["actions"]:
            row = _row(p.admin_engine, aid)
            assert row.status == "created" and row.dispatch_ref.startswith("sent:")
        with p.admin_engine.connect() as c:
            n = c.execute(text(
                "SELECT count(*) FROM audit_event WHERE action = "
                "'notes.actions_bulk_approved' AND target = :t"),
                {"t": f"meeting:{ids['meeting']}"}).scalar_one()
        assert n == 1
    finally:
        _drop(p.admin_engine, owner, ids["meeting"])


# ── P1: the credential persist ───────────────────────────────────────────────


class _RotatingProvider(_Mailbox):
    """A provider whose token rotated during the request."""

    folder_cache_scope = None

    async def authenticate(self) -> bool:
        return True

    def credentials_dirty(self) -> bool:
        return True

    def export_credentials(self) -> dict[str, Any]:
        return {"refresh_token": "rotated-4778"}


class _Store:
    def encrypt(self, raw: str) -> str:
        return f"enc:{raw}"


async def test_p1_a_click_persists_the_rotated_credentials_in_its_tenant(
    promoted, monkeypatch,  # noqa: F811
):
    """The real ``provider_session``: its mailbox read and the persist of the
    rotated token both run in the bound session of org B."""
    import gateway.routes.email.core as email_core

    box = _RotatingProvider()

    async def _draft(*_a):
        return {"subject": "Price list", "body": "Here is the price list."}

    monkeypatch.setattr(email_core, "_decrypt_credentials", lambda _b: ({}, _Store()))
    monkeypatch.setattr(email_core, "_instantiate_provider", lambda _n, _c: box)
    monkeypatch.setattr(dispatch, "_draft_email", _draft)
    monkeypatch.setattr(dispatch, "record", lambda _ev: None, raising=False)

    p, owner = promoted, _owner()
    ids = _seed(p.admin_engine, p.org_b, owner)
    try:
        async with _as_app_role(p, p.org_b):
            res = await dispatch.dispatch_action(
                ids["action"], user=_user(owner, p.org_b))
        assert res.dispatch_ref == "sent:msg-1", res.dispatch_error
        with p.admin_engine.connect() as c:
            acc = c.execute(text(
                "SELECT credentials_encrypted, CAST(organization_id AS text) AS org "
                "FROM email_accounts WHERE id = CAST(:i AS uuid)"),
                {"i": ids["account"]}).one()
        assert acc.credentials_encrypted == 'enc:{"refresh_token": "rotated-4778"}'
        assert acc.org == p.org_b
    finally:
        _drop(p.admin_engine, owner, ids["meeting"])
