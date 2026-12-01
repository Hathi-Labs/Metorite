"""Task 4829 (HIGH, real mail): a regenerate never makes a second act (R8).

The fault: ``summaries.generate_notes`` deleted only the unclaimed drafts.
It kept each row with a ``dispatch_ref`` (sent, drafted, or claimed and
UNSURE). Then it inserted EVERY extracted item again, with no compare. So
after an email went out, a regenerate (the Regenerate button, a template
change, a re-transcribe, the meeting-bot ingest) put a fresh draft of the
same commitment on the list. A click or approve-all sent the same mail to the
same person again.

The fix (``dispatch.commitment_of`` and ``dispatch.same_commitment``):

* A regenerate does not insert an item that is the same commitment as an
  ACTED row of the meeting. An acted row has a ``dispatch_ref`` (a result or
  a claim), a ``resulting_task_id``, or the status ``created``.
* An email item is the same commitment when the recipient matches and the
  text is near-equal, or when it cites a transcript segment of the acted row.
  A reworded email to the same attendee is the same commitment, and it is
  not inserted.
* ``_dispatch`` and ``approve_action`` check the acted rows again before any
  act. So a copy that a regenerate before this fix left, or a race, acts on
  nothing, and the row says ``DUPLICATE_ITEM``.

The suite runs ``generate_notes`` and the real routes on the phase-4
promoted two-org catalog of ``test_h3_rls_promotion_rehearsal``, as the
NON-privileged app role, so FORCE RLS binds. Only the mailbox, the model, the
blob store and the audit sink are fakes. No mail leaves.

Fences (R7):

* ``notes-regen-sent`` (G1): send, regenerate. No new draft, and a click or
  approve-all sends nothing more.
* ``notes-regen-unsure`` (G2, G3): an UNSURE item, open or closed by reject,
  and a regenerate. Nothing sends again.
* ``notes-regen-reworded`` (G4): a reworded email to the same attendee is
  not inserted.
* ``notes-regen-changed`` (G5): a changed item and an item to another
  attendee still appear, and each sends once.
* ``notes-regen-task-doc`` (G6): a task and a document, then a regenerate.
  No second task and no second document.
* ``notes-regen-in-flight`` (G7): a regenerate while a click holds its
  claim. One mail.
* ``notes-regen-legacy-copy`` (G8): a copy that an old regenerate left acts
  on nothing, on each path.
* ``notes-regen-new-segments`` (G9): a re-transcribe or a bot ingest gives
  new segment ids. The text match still holds.

Run (a PRIVATE ladder database)::

    ~/lanes/r8run timeout 540 uv run pytest \\
        tests/unit/test_notes_regenerate_once_r8.py -q -rs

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
from acb_common.db import bind_tenant, current_tenant, release_tenant
from gateway.routes.notes import actions, dispatch, summaries
from sqlalchemy import text

from tests.unit import _r8_lists as r8_lists
from tests.unit._tenant_ladder import tenant_engine_scope

# ``promoted`` is a fixture, used by name.
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _APP_ROLE,
    _DB_GATE,
    promoted,
)

pytestmark = _DB_GATE

ATTENDEE = "dev@acme-4829.test"
PRIYA = "priya@acme-4829.test"
#: The tenant resolver of a notes job (task 4778). Production grants it to
#: ``acb_app`` only, so the fixture grants it to the suite's app role.
_FN = "public.notes_meeting_org(uuid)"


def _item(description: str, kind: str = "email", *, to: str | None = "Dev",
          refs: list[int] | None = None) -> dict[str, Any]:
    out: dict[str, Any] = {"description": description, "kind": kind,
                           "confidence": 0.95, "refs": refs or [1]}
    if kind == "email" and to:
        out["email_to"] = to
    return out


EMAIL = _item("Send Dev the price list")
#: The same commitment in other words, to the same attendee by address, and
#: citing another segment.
REWORDED = _item("Email the updated price list to Dev", to=ATTENDEE, refs=[2])
#: A changed commitment to the same attendee.
CHANGED = _item("Send Dev the signed contract", refs=[0])
#: The same words to another attendee.
TO_PRIYA = _item("Send Priya the price list", to="Priya")
TASK = _item("Book the venue for the pilot", "task", refs=[0])
DOC = _item("Write the pilot proposal", "document", refs=[2])


class _Mailbox:
    """A fake provider. ``fail_sends`` makes that many sends raise first."""

    def __init__(self) -> None:
        self.sent: list[dict[str, Any]] = []
        self.drafts: list[dict[str, Any]] = []
        self.fail_sends = 0
        self.calls = 0

    async def send_message(self, **kw: Any) -> str:
        self.calls += 1
        await asyncio.sleep(0.05)
        if self.fail_sends:
            self.fail_sends -= 1
            raise RuntimeError("provider refused the send")
        self.sent.append(kw)
        return f"msg-{len(self.sent)}"

    async def create_draft(self, **kw: Any) -> str:
        self.drafts.append(kw)
        return f"draft-{len(self.drafts)}"


@pytest.fixture
def rig(promoted, monkeypatch):  # noqa: F811
    """One meeting in org B with three segments. Fakes: the mailbox, the
    model, the blob store and the audit sink. ``auto_dispatch`` is dark until
    slice B2 of task 4778, so the fixture records its call and acts on
    nothing."""
    import gateway.routes.email.core as email_core
    from acb_memory import blob_store

    p = promoted
    owner = f"member-{uuid.uuid4().hex[:8]}@t4829.test"
    mid = str(uuid.uuid4())
    with p.admin_engine.begin() as c:
        c.execute(text(f"GRANT EXECUTE ON FUNCTION {_FN} TO {_APP_ROLE}"))
        c.execute(text(
            "INSERT INTO app_user (email, display_name, role, status, "
            "organization_id) VALUES (:e, :e, 'employee', 'active', "
            "CAST(:o AS uuid))"), {"e": owner, "o": p.org_b})
        c.execute(text(
            "INSERT INTO meeting (id, organization_id, platform, start_at, title, "
            "status, owner_email, attendees) VALUES (CAST(:m AS uuid), "
            "CAST(:o AS uuid), 'meet', now(), 'Pricing', 'ready', :own, "
            "CAST(:att AS jsonb))"),
            {"m": mid, "o": p.org_b, "own": owner, "att": json.dumps([
                {"name": "Dev", "email": ATTENDEE},
                {"name": "Priya", "email": PRIYA}])})
        _segments(c, p.org_b, mid)
        c.execute(text(
            "INSERT INTO email_accounts (user_id, provider, email_address, "
            "credentials_encrypted, is_default, organization_id) VALUES "
            "(:u, 'microsoft', :e, 'blob-r8', true, CAST(:o AS uuid))"),
            {"u": owner, "e": f"box-{uuid.uuid4().hex[:8]}@t4829.test",
             "o": p.org_b})

    state: dict[str, Any] = {
        "box": _Mailbox(), "notes": {}, "blobs": [], "auto": [],
        "p": p, "owner": owner, "meeting": mid,
    }

    @asynccontextmanager
    async def _session(_db, _user, *, account_id=None, **_kw):
        yield SimpleNamespace(provider=state["box"])

    async def _draft(*_a):
        # Long enough that a regenerate runs while a click holds its claim.
        await asyncio.sleep(0.2)
        return {"subject": "Price list", "body": "Here is the price list."}

    async def _single_pass(*_a, **_kw):
        return json.loads(json.dumps(state["notes"]))

    async def _doc_llm(*_a, **_kw):
        return {"title": "Pilot proposal", "markdown": "# Pilot proposal\n"}

    async def _put_file(*a, **_kw):
        state["blobs"].append(a[1])
        return {"path": a[1]}

    async def _auto(meeting_id: str, triggered_by: str) -> dict:
        state["auto"].append(meeting_id)
        return {"dispatched": 0}

    monkeypatch.setattr(email_core, "provider_session", _session)
    monkeypatch.setattr(dispatch, "_draft_email", _draft)
    monkeypatch.setattr(dispatch, "record", lambda _ev: None, raising=False)
    monkeypatch.setattr(dispatch, "auto_dispatch", _auto)
    monkeypatch.setattr(summaries, "_single_pass", _single_pass)
    monkeypatch.setattr(summaries, "_llm_json", _doc_llm)
    monkeypatch.setattr(blob_store, "put_file", _put_file)

    yield SimpleNamespace(**state, state=state)

    with p.admin_engine.begin() as c:
        c.execute(text("DELETE FROM pm_tasks WHERE lower(created_by) = :e"),
                  {"e": owner})
        c.execute(text("DELETE FROM pm_projects WHERE lower(personal_owner) = :e"),
                  {"e": owner})
        c.execute(text("DELETE FROM meeting WHERE id = CAST(:m AS uuid)"),
                  {"m": mid})
        c.execute(text("DELETE FROM email_accounts WHERE user_id = :u"),
                  {"u": owner})
        c.execute(text("DELETE FROM app_user WHERE email = :e"), {"e": owner})


def _segments(c: Any, org: str, mid: str) -> None:
    for idx, words in enumerate((
        "Dev will book the venue.",
        "Dev, I will send you the price list today.",
        "I will write the proposal and mail it.",
    )):
        c.execute(text(
            "INSERT INTO transcript_segment (meeting_id, organization_id, idx, "
            "start_s, end_s, text, speaker_label) VALUES (CAST(:m AS uuid), "
            "CAST(:o AS uuid), :i, :s, :e, :t, 'S1')"),
            {"m": mid, "o": org, "i": idx, "s": float(idx),
             "e": float(idx + 1), "t": words})


def _user(rig: Any) -> UserContext:
    return UserContext(email=rig.owner, role=UserRole.EMPLOYEE,
                       organization_id=rig.p.org_b)


@asynccontextmanager
async def _member(rig: Any) -> AsyncIterator[None]:
    """A member request: org B bound, the engine on the app role."""
    token = bind_tenant(rig.p.org_b)
    try:
        url = rig.p.app_url.render_as_string(hide_password=False)
        async with tenant_engine_scope(url):
            yield
    finally:
        release_tenant(token)


async def _regenerate(rig: Any, items: list[dict[str, Any]]) -> None:
    """Run ``generate_notes`` as the job runs it: the app role, NO tenant
    bound, so the job binds the tenant of the meeting itself."""
    rig.state["notes"] = {"title": "Pricing", "overview": "We priced it.",
                          "action_items": items}
    with rig.p.admin_engine.begin() as c:
        run = str(c.execute(text(
            "INSERT INTO summary_run (meeting_id, organization_id, kind, "
            "status, stage) VALUES (CAST(:m AS uuid), CAST(:o AS uuid), "
            "'summary', 'queued', 'queued') RETURNING id"),
            {"m": rig.meeting, "o": rig.p.org_b}).scalar_one())
    url = rig.p.app_url.render_as_string(hide_password=False)
    async with tenant_engine_scope(url):
        assert current_tenant() is None
        await summaries.generate_notes(rig.meeting, run, rig.owner)
    with rig.p.admin_engine.connect() as c:
        status, error = c.execute(text(
            "SELECT status, error FROM summary_run WHERE id = CAST(:r AS uuid)"),
            {"r": run}).one()
    assert status == "done", error


def _rows(rig: Any) -> list[Any]:
    with rig.p.admin_engine.connect() as c:
        return list(c.execute(text(
            "SELECT id::text AS id, description, kind, status, dispatch_ref, "
            "dispatch_error FROM action_item WHERE meeting_id = CAST(:m AS uuid) "
            "ORDER BY created_at, description"), {"m": rig.meeting}))


def _open_drafts(rig: Any) -> list[Any]:
    """The rows that a click or approve-all can still act on."""
    return [r for r in _rows(rig)
            if r.status == "draft" and r.dispatch_ref is None]


def _only(rig: Any, description: str) -> str:
    [row] = [r for r in _rows(rig) if r.description == description]
    return row.id


async def _every_path(rig: Any) -> None:
    """A click on each open draft, then approve-all with no confidence floor.
    This is what a member does after a regenerate."""
    async with _member(rig):
        for row in _open_drafts(rig):
            await dispatch.dispatch_action(row.id, user=_user(rig))
        await actions.approve_all(
            rig.meeting, actions.BulkApproveRequest(min_confidence=0.0),
            user=_user(rig))


def _tasks(rig: Any) -> int:
    with rig.p.admin_engine.connect() as c:
        return c.execute(text(
            "SELECT count(*) FROM pm_tasks WHERE lower(created_by) = :e"),
            {"e": rig.owner}).scalar_one()


async def _send_first(rig: Any, items: list[dict[str, Any]]) -> str:
    await _regenerate(rig, items)
    aid = _only(rig, items[0]["description"])
    async with _member(rig):
        res = await dispatch.dispatch_action(aid, user=_user(rig))
    return res.dispatch_ref or res.dispatch_error or ""


# ── G1: send, regenerate ─────────────────────────────────────────────────────


async def test_g1_a_sent_email_then_a_regenerate_never_sends_again(rig) -> None:
    assert await _send_first(rig, [EMAIL]) == "sent:msg-1"
    await _regenerate(rig, [EMAIL])
    new = _open_drafts(rig)
    await _every_path(rig)
    assert len(rig.box.sent) == 1, (
        f"a regenerate made a new draft {[r.description for r in new]} and "
        f"the same mail went {len(rig.box.sent)} times")
    assert new == [], "a regenerate put a sendable copy of a sent email on the list"
    assert rig.box.drafts == []
    assert [(r.description, r.status) for r in _rows(rig)] == [
        (EMAIL["description"], "created")]
    assert rig.auto, "generate_notes did not reach auto_dispatch"


# ── G2, G3: the UNSURE state ─────────────────────────────────────────────────


async def test_g2_an_unsure_email_then_a_regenerate_never_sends(rig) -> None:
    rig.box.fail_sends = 1
    assert await _send_first(rig, [EMAIL]) == dispatch.UNSURE_EMAIL
    await _regenerate(rig, [EMAIL])
    new = _open_drafts(rig)
    await _every_path(rig)
    assert rig.box.calls == 1, (
        f"an UNSURE email was tried again after a regenerate "
        f"({rig.box.calls} send calls)")
    assert new == []
    assert rig.box.drafts == []
    [row] = _rows(rig)
    assert actions.is_claim(row.dispatch_ref)
    assert row.dispatch_error == dispatch.UNSURE_EMAIL


async def test_g3_an_unsure_email_closed_by_reject_then_a_regenerate(rig) -> None:
    rig.box.fail_sends = 1
    await _send_first(rig, [EMAIL])
    async with _member(rig):
        await actions.reject_action(_only(rig, EMAIL["description"]),
                                    user=_user(rig))
    await _regenerate(rig, [EMAIL])
    new = _open_drafts(rig)
    await _every_path(rig)
    assert rig.box.calls == 1, "a closed UNSURE email came back and sent"
    assert new == []
    assert rig.box.drafts == []


# ── G4: a reworded email to the same attendee ────────────────────────────────


async def test_g4_a_reworded_email_to_the_same_attendee_is_not_a_draft(rig) -> None:
    assert await _send_first(rig, [EMAIL]) == "sent:msg-1"
    await _regenerate(rig, [REWORDED])
    new = _open_drafts(rig)
    await _every_path(rig)
    assert len(rig.box.sent) == 1, "a reworded copy of a sent email went again"
    assert new == []
    assert rig.box.drafts == []


# ── G5: a changed item still appears ─────────────────────────────────────────


async def test_g5_a_changed_item_and_another_attendee_still_send(rig) -> None:
    assert await _send_first(rig, [EMAIL]) == "sent:msg-1"
    await _regenerate(rig, [EMAIL, CHANGED, TO_PRIYA])
    assert sorted(r.description for r in _open_drafts(rig)) == sorted(
        [CHANGED["description"], TO_PRIYA["description"]])
    await _every_path(rig)
    assert [s["to"] for s in rig.box.sent] == [[ATTENDEE], [ATTENDEE], [PRIYA]]
    assert _open_drafts(rig) == []
    # A second regenerate adds nothing: all three acted.
    await _regenerate(rig, [EMAIL, CHANGED, TO_PRIYA])
    assert _open_drafts(rig) == []


# ── G6: a task and a document ────────────────────────────────────────────────


async def test_g6_a_task_and_a_document_act_once_over_a_regenerate(rig) -> None:
    await _regenerate(rig, [TASK, DOC])
    async with _member(rig):
        first = await actions.approve_all(
            rig.meeting, actions.BulkApproveRequest(min_confidence=0.0),
            user=_user(rig))
    assert len(first.created) == 2
    assert _tasks(rig) == 1 and len(rig.blobs) == 1
    await _regenerate(rig, [TASK, DOC])
    new = _open_drafts(rig)
    await _every_path(rig)
    assert _tasks(rig) == 1, "a regenerate made a second task"
    assert len(rig.blobs) == 1, "a regenerate made a second document"
    assert new == []


# ── G7: a regenerate while a click holds its claim ───────────────────────────


async def test_g7_a_regenerate_during_a_claimed_send_sends_once(rig) -> None:
    await _regenerate(rig, [EMAIL])
    aid = _only(rig, EMAIL["description"])

    async def _click():
        async with _member(rig):
            return await dispatch.dispatch_action(aid, user=_user(rig))

    async def _regen_soon():
        await asyncio.sleep(0.08)  # the click holds its claim now
        with rig.p.admin_engine.connect() as c:
            ref = c.execute(text(
                "SELECT dispatch_ref FROM action_item WHERE id = CAST(:a AS uuid)"),
                {"a": aid}).scalar_one()
        assert actions.is_claim(ref), ref
        await _regenerate(rig, [EMAIL])

    res, _ = await asyncio.gather(_click(), _regen_soon())
    assert res.dispatch_ref == "sent:msg-1"
    new = _open_drafts(rig)
    await _every_path(rig)
    assert len(rig.box.sent) == 1, "a regenerate during a claimed send sent twice"
    assert new == []


# ── G8: a copy that an old regenerate left ───────────────────────────────────


async def test_g8_a_legacy_copy_acts_on_nothing(rig) -> None:
    from fastapi import HTTPException

    assert await _send_first(rig, [EMAIL]) == "sent:msg-1"
    # The row that a regenerate before this fix inserted.
    copy = str(uuid.uuid4())
    with rig.p.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO action_item (id, meeting_id, organization_id, "
            "description, confidence, status, kind, payload) VALUES "
            "(CAST(:a AS uuid), CAST(:m AS uuid), CAST(:o AS uuid), :d, 0.95, "
            "'draft', 'email', CAST(:p AS jsonb))"),
            {"a": copy, "m": rig.meeting, "o": rig.p.org_b,
             "d": REWORDED["description"],
             "p": json.dumps({"email_to": ATTENDEE})})
    async with _member(rig):
        click = await dispatch.dispatch_action(copy, user=_user(rig))
        bulk = await actions.approve_all(
            rig.meeting, actions.BulkApproveRequest(min_confidence=0.0),
            user=_user(rig))
        # The chat tool ``notes_approve_action`` calls this route.
        try:
            approved: Any = await actions.approve_action(copy, user=_user(rig))
        except HTTPException as exc:
            approved = exc
    assert len(rig.box.sent) == 1, "a legacy copy of a sent email went again"
    assert rig.box.drafts == []
    assert _tasks(rig) == 0, "approve made a task of a legacy copy"
    want = getattr(actions, "DUPLICATE_ITEM", "<DUPLICATE_ITEM is not built>")
    assert click.dispatch_ref is None
    assert click.dispatch_error == want
    assert bulk.created == []
    assert isinstance(approved, HTTPException), approved
    assert (approved.status_code, approved.detail) == (409, want)
    with rig.p.admin_engine.connect() as c:
        row = c.execute(text(
            "SELECT status, dispatch_ref, dispatch_error FROM action_item "
            "WHERE id = CAST(:a AS uuid)"), {"a": copy}).one()
    assert (row.status, row.dispatch_ref, row.dispatch_error) == (
        "draft", None, want)
    # The member closes it with reject.
    async with _member(rig):
        out = await actions.reject_action(copy, user=_user(rig))
    assert out.status == "rejected"


# ── G10: a possible repeat is shown, and never acts ──────────────────────────


async def test_g10_a_possible_repeat_shows_and_never_acts(rig) -> None:
    """Other words, the same attendee, the same transcript line: the member
    sees the item with ``DUPLICATE_ITEM``, and no path sends it."""
    from fastapi import HTTPException

    maybe = _item("Share pricing with Dev", refs=[1])
    assert await _send_first(rig, [EMAIL]) == "sent:msg-1"
    await _regenerate(rig, [maybe])
    want = getattr(actions, "DUPLICATE_ITEM", "<DUPLICATE_ITEM is not built>")
    aid = _only(rig, maybe["description"])
    with rig.p.admin_engine.connect() as c:
        held = c.execute(text(
            "SELECT status, dispatch_ref, dispatch_error FROM action_item "
            "WHERE id = CAST(:a AS uuid)"), {"a": aid}).one()
    await _every_path(rig)
    async with _member(rig):
        try:
            approved: Any = await actions.approve_action(aid, user=_user(rig))
        except HTTPException as exc:
            approved = exc
    assert len(rig.box.sent) == 1, "a possible repeat of a sent email went"
    assert rig.box.drafts == []
    assert _tasks(rig) == 0
    assert (held.status, held.dispatch_ref, held.dispatch_error) == (
        "draft", None, want)
    assert isinstance(approved, HTTPException), approved
    assert approved.status_code == 409


# ── G9: new segment ids (a re-transcribe, the meeting-bot ingest) ────────────


async def test_g9_new_segment_ids_still_match_by_text(rig) -> None:
    assert await _send_first(rig, [EMAIL]) == "sent:msg-1"
    # ``run_transcription`` (the upload, the re-transcribe and the bot
    # ingest) replaces the segments, so the ids of the old row cite nothing.
    with rig.p.admin_engine.begin() as c:
        c.execute(text(
            "DELETE FROM transcript_segment WHERE meeting_id = CAST(:m AS uuid)"),
            {"m": rig.meeting})
        _segments(c, rig.p.org_b, rig.meeting)
    await _regenerate(rig, [EMAIL])
    new = _open_drafts(rig)
    await _every_path(rig)
    assert len(rig.box.sent) == 1
    assert new == []


def test_this_suite_is_in_the_r8_must_run_list() -> None:
    assert "tests/unit/test_notes_regenerate_once_r8.py" in r8_lists.must_run()
