"""Task 4829 (HIGH, real mail): a regenerate never sends an email twice (R8).

The fault: ``summaries.generate_notes`` deleted only the unclaimed drafts.
It kept each row with a ``dispatch_ref`` (sent, drafted, or claimed and
UNSURE). Then it inserted EVERY extracted item again. So after an email went
out, a regenerate (the Regenerate button, a template change, a re-transcribe,
the meeting-bot ingest) put a fresh draft of the same email on the list. A
click or approve-all sent the same mail to the same person again.

The fix (``dispatch.hold_email``, review round 1 of task 4829): when an email
row of the meeting acted already, a regenerate inserts a new email item to
the same recipient, or to a recipient that ``check_recipient`` does not
know, as a HELD draft. Its ``dispatch_error`` is ``DUPLICATE_ITEM``. The
claim never takes a held row, and approve refuses it. The rule reads no
text and no segment id, so a rewording, another language, a changed item
and a re-transcribe are all held. A held item is never dropped: the member
sees it and decides. The first generate holds nothing. A task or a document
item is never held, because a second task or a draft document reaches no
person.

The suite runs ``generate_notes`` and the real routes on the phase-4
promoted two-org catalog of ``test_h3_rls_promotion_rehearsal``, as the
NON-privileged app role, so FORCE RLS binds. Only the mailbox, the model, the
blob store and the audit sink are fakes. No mail leaves.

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
#: A second, real commitment to the same attendee, from the same line.
SAME_LINE = _item("Send Dev the signed contract", refs=[1])
#: Another wording from another line.
OTHER_LINE = _item("Share pricing with Dev", refs=[0])
#: The same words to another attendee.
TO_PRIYA = _item("Send Priya the price list", to="Priya")
TASK = _item("Book the venue for the pilot", "task", refs=[0])
DOC = _item("Write the pilot proposal", "document", refs=[2])


class _Mailbox:
    """A fake provider. ``fail_sends`` makes that many sends raise first.

    ``in_send`` is set when a send starts, so the click holds its claim then.
    When a test sets ``hold``, a send waits on it in place of the short sleep
    (task 5212: G7 waits on these, not on a fixed sleep)."""

    def __init__(self) -> None:
        self.sent: list[dict[str, Any]] = []
        self.drafts: list[dict[str, Any]] = []
        self.fail_sends = 0
        self.calls = 0
        self.in_send: asyncio.Event | None = None
        self.hold: asyncio.Event | None = None

    async def send_message(self, **kw: Any) -> str:
        self.calls += 1
        if self.in_send is not None:
            self.in_send.set()
        if self.hold is not None:
            await asyncio.wait_for(self.hold.wait(), timeout=30)
        else:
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
    model, the blob store and the audit sink. Inside ``generate_notes`` the
    fixture records the call of ``auto_dispatch`` and acts on nothing.
    ``_auto_run`` runs the real one. Slice B2 of task 4778 put it behind
    ``NOTES_AUTO_DISPATCH_ORGS``, so the fixture turns the flag on for each
    org: the background run must still act on no held row."""
    import gateway.routes.email.core as email_core
    from acb_common import get_settings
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
        # The background run wants every kind, so a held row would act if
        # the run could take it.
        c.execute(text(
            "INSERT INTO copilot_config (organization_id, owner_email, "
            "auto_dispatch_tasks, auto_dispatch_emails, auto_dispatch_docs) "
            "VALUES (CAST(:o AS uuid), :e, false, true, false)"),
            {"o": p.org_b, "e": owner})
        c.execute(text(
            "INSERT INTO email_accounts (user_id, provider, email_address, "
            "credentials_encrypted, is_default, organization_id) VALUES "
            "(:u, 'microsoft', :e, 'blob-r8', true, CAST(:o AS uuid))"),
            {"u": owner, "e": f"box-{uuid.uuid4().hex[:8]}@t4829.test",
             "o": p.org_b})

    state: dict[str, Any] = {
        "box": _Mailbox(), "notes": {}, "blobs": [], "auto": [],
        "p": p, "owner": owner, "meeting": mid,
        "real_auto": dispatch.auto_dispatch,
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
    monkeypatch.setattr(get_settings(), "notes_auto_dispatch_orgs", "*")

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
        c.execute(text("DELETE FROM copilot_config WHERE owner_email = :e"),
                  {"e": owner})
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


#: The text that a member reads on a held row.
_HELD = getattr(actions, "DUPLICATE_ITEM", "<DUPLICATE_ITEM is not built>")


def _is_held(err: str | None) -> bool:
    """The stored marker of a held row (the token since review round 2)."""
    test = getattr(actions, "is_held", None)
    return test(err) if test else err == _HELD


def _drafts(rig: Any) -> list[Any]:
    """Every draft with no ref: open and held."""
    return [r for r in _rows(rig)
            if r.status == "draft" and r.dispatch_ref is None]


def _open_drafts(rig: Any) -> list[Any]:
    """The drafts that a click can act on: not held."""
    return [r for r in _drafts(rig) if not _is_held(r.dispatch_error)]


def _held(rig: Any) -> list[str]:
    """The descriptions of the held drafts."""
    return sorted(r.description for r in _drafts(rig)
                  if _is_held(r.dispatch_error))


def _only(rig: Any, description: str) -> str:
    [row] = [r for r in _rows(rig) if r.description == description]
    return row.id


async def _every_path(rig: Any) -> None:
    """What a member can do after a regenerate: a click on EVERY draft (held
    too), approve-all with no confidence floor, the chat tool's approve on
    each held draft, and the background run."""
    from fastapi import HTTPException

    held = [r.id for r in _drafts(rig) if _is_held(r.dispatch_error)]
    async with _member(rig):
        for row in _drafts(rig):
            await dispatch.dispatch_action(row.id, user=_user(rig))
        await actions.approve_all(
            rig.meeting, actions.BulkApproveRequest(min_confidence=0.0),
            user=_user(rig))
        for aid in held:
            with pytest.raises(HTTPException):
                await actions.approve_action(aid, user=_user(rig))
    await _auto_run(rig)


async def _auto_run(rig: Any) -> None:
    """The real ``auto_dispatch``, as ``generate_notes`` runs it: org B
    bound, the app role, FORCE RLS. Since slice B2 of task 4778 it binds the
    org of the meeting and opens ``_tenant_session()``."""
    token = bind_tenant(rig.p.org_b)
    try:
        url = rig.p.app_url.render_as_string(hide_password=False)
        async with tenant_engine_scope(url):
            await rig.real_auto(rig.meeting, rig.owner)
    finally:
        release_tenant(token)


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
    held = _held(rig)
    await _every_path(rig)
    assert len(rig.box.sent) == 1, (
        f"a regenerate put a sendable copy on the list and the same mail "
        f"went {len(rig.box.sent)} times")
    assert rig.box.drafts == []
    assert held == [EMAIL["description"]], "the copy is not held, or was dropped"
    assert rig.auto, "generate_notes did not reach auto_dispatch"


# ── G2, G3: the UNSURE state ─────────────────────────────────────────────────


async def test_g2_an_unsure_email_then_a_regenerate_never_sends(rig) -> None:
    rig.box.fail_sends = 1
    assert await _send_first(rig, [EMAIL]) == dispatch.UNSURE_EMAIL
    await _regenerate(rig, [EMAIL])
    held = _held(rig)
    await _every_path(rig)
    assert rig.box.calls == 1, (
        f"an UNSURE email was tried again after a regenerate "
        f"({rig.box.calls} send calls)")
    assert rig.box.drafts == []
    assert held == [EMAIL["description"]]


async def test_g3_an_unsure_email_closed_by_reject_then_a_regenerate(rig) -> None:
    rig.box.fail_sends = 1
    await _send_first(rig, [EMAIL])
    async with _member(rig):
        await actions.reject_action(_only(rig, EMAIL["description"]),
                                    user=_user(rig))
    await _regenerate(rig, [EMAIL])
    held = _held(rig)
    await _every_path(rig)
    assert rig.box.calls == 1, "a closed UNSURE email came back and sent"
    assert rig.box.drafts == []
    assert held == [EMAIL["description"]]


# ── G4, P5: other words to the same attendee ─────────────────────────────────


@pytest.mark.parametrize("item", [REWORDED, OTHER_LINE],
                         ids=["reworded-by-address", "other-line"])
async def test_g4_p5_other_words_to_the_same_attendee_are_held(rig, item) -> None:
    assert await _send_first(rig, [EMAIL]) == "sent:msg-1"
    await _regenerate(rig, [item])
    held = _held(rig)
    await _every_path(rig)
    assert len(rig.box.sent) == 1, "a reworded copy of a sent email went again"
    assert rig.box.drafts == []
    assert held == [item["description"]], "the reworded item is not held, or dropped"


# ── G5, P4: a changed item to the same person is held, never dropped ─────────


async def test_g5_a_changed_item_is_held_and_another_attendee_sends(rig) -> None:
    assert await _send_first(rig, [EMAIL]) == "sent:msg-1"
    await _regenerate(rig, [EMAIL, CHANGED, TO_PRIYA])
    held = _held(rig)
    assert [r.description for r in _open_drafts(rig)] == [TO_PRIYA["description"]]
    await _every_path(rig)
    assert [s["to"] for s in rig.box.sent] == [[ATTENDEE], [PRIYA]]
    assert held == sorted([EMAIL["description"], CHANGED["description"]])


async def test_p4_q4_after_q3_is_held_and_visible(rig) -> None:
    q3 = _item("Send Dev the Q3 pricing deck")
    q4 = _item("Send Dev the Q4 pricing deck")
    assert await _send_first(rig, [q3]) == "sent:msg-1"
    await _regenerate(rig, [q3, q4])
    held = _held(rig)
    await _every_path(rig)
    assert len(rig.box.sent) == 1
    assert held == sorted([q3["description"], q4["description"]]), (
        "the Q4 item was dropped or is sendable")


# ── P1, P2: the first generate holds nothing ─────────────────────────────────


async def test_p1_two_emails_to_one_attendee_from_one_line_both_send(rig) -> None:
    await _regenerate(rig, [EMAIL, SAME_LINE])
    await _every_path(rig)
    assert [s["to"] for s in rig.box.sent] == [[ATTENDEE], [ATTENDEE]], (
        "the first generate refused a real second email")
    assert _held(rig) == []


async def test_p2_emails_to_two_attendees_both_send(rig) -> None:
    await _regenerate(rig, [EMAIL, TO_PRIYA])
    await _every_path(rig)
    assert sorted(s["to"][0] for s in rig.box.sent) == sorted([ATTENDEE, PRIYA])
    assert _held(rig) == []


# ── P7: a look-alike or an unknown recipient after an act ────────────────────


@pytest.mark.parametrize("to", [
    "dev@acme-4829.t\u0435st",  # a Cyrillic e
    "someone from finance",
    "outsider@evil-4829.test",
    None,
], ids=["look-alike", "unresolvable-name", "outsider", "no-recipient"])
async def test_p7_an_unknown_recipient_is_held_after_an_act(rig, to) -> None:
    item = _item("Send the price list", to=to)
    assert await _send_first(rig, [EMAIL]) == "sent:msg-1"
    await _regenerate(rig, [item])
    held = _held(rig)
    await _every_path(rig)
    assert len(rig.box.sent) == 1 and rig.box.drafts == []
    assert held == [item["description"]]


# ── Any language ─────────────────────────────────────────────────────────────


@pytest.mark.parametrize("words", [
    "देव को मूल्य सूची भेजें",
    "给Dev发送价格表",
    "Dev die Preisliste schicken",
], ids=["hindi", "cjk", "german"])
async def test_another_language_to_the_same_attendee_is_held(rig, words) -> None:
    item = _item(words, refs=[2])
    assert await _send_first(rig, [EMAIL]) == "sent:msg-1"
    await _regenerate(rig, [item])
    held = _held(rig)
    await _every_path(rig)
    assert len(rig.box.sent) == 1 and rig.box.drafts == []
    assert held == [words], "the item was dropped or is sendable"


# ── G6: a task and a document are not held ───────────────────────────────────


async def test_g6_a_task_and_a_document_are_not_held(rig) -> None:
    """A second task or a draft document reaches no person, so a regenerate
    does not hold them. Approve-all makes a second one. That is the rule."""
    await _regenerate(rig, [TASK, DOC])
    async with _member(rig):
        first = await actions.approve_all(
            rig.meeting, actions.BulkApproveRequest(min_confidence=0.0),
            user=_user(rig))
    assert len(first.created) == 2
    assert _tasks(rig) == 1 and len(rig.blobs) == 1
    await _regenerate(rig, [TASK, DOC])
    assert _held(rig) == []
    assert sorted(r.description for r in _open_drafts(rig)) == sorted(
        [TASK["description"], DOC["description"]])
    async with _member(rig):
        again = await actions.approve_all(
            rig.meeting, actions.BulkApproveRequest(min_confidence=0.0),
            user=_user(rig))
    assert len(again.created) == 2
    assert _tasks(rig) == 2 and len(rig.blobs) == 2
    assert rig.box.sent == [] and rig.box.drafts == []


async def test_g6b_a_task_after_a_sent_email_is_not_held(rig) -> None:
    assert await _send_first(rig, [EMAIL]) == "sent:msg-1"
    await _regenerate(rig, [EMAIL, TASK])
    assert _held(rig) == [EMAIL["description"]]
    assert [r.description for r in _open_drafts(rig)] == [TASK["description"]]


# ── G7: a regenerate while a click holds its claim ───────────────────────────


async def test_g7_a_regenerate_during_a_claimed_send_sends_once(rig) -> None:
    await _regenerate(rig, [EMAIL])
    aid = _only(rig, EMAIL["description"])
    # The send waits on ``hold``, so the claim stays until the regenerate ends.
    # A fixed sleep raced under load (task 5212).
    rig.box.in_send, rig.box.hold = asyncio.Event(), asyncio.Event()

    async def _click():
        async with _member(rig):
            return await dispatch.dispatch_action(aid, user=_user(rig))

    async def _regen_during_the_send():
        try:
            await asyncio.wait_for(rig.box.in_send.wait(), timeout=30)
            with rig.p.admin_engine.connect() as c:
                ref = c.execute(text(
                    "SELECT dispatch_ref FROM action_item"
                    " WHERE id = CAST(:a AS uuid)"), {"a": aid}).scalar_one()
            assert actions.is_claim(ref), ref
            await _regenerate(rig, [EMAIL])
        finally:
            rig.box.hold.set()

    res, _ = await asyncio.gather(_click(), _regen_during_the_send())
    assert res.dispatch_ref == "sent:msg-1"
    held = _held(rig)
    await _every_path(rig)
    assert len(rig.box.sent) == 1, "a regenerate during a claimed send sent twice"
    assert held == [EMAIL["description"]]


# ── G8: a copy that an old regenerate left ───────────────────────────────────


async def test_g8_a_legacy_copy_is_held_by_the_next_regenerate(rig) -> None:
    """A regenerate before this fix left an open copy. The next regenerate
    deletes it, as an open draft, and inserts the item again HELD."""
    assert await _send_first(rig, [EMAIL]) == "sent:msg-1"
    with rig.p.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO action_item (meeting_id, organization_id, "
            "description, confidence, status, kind, payload) VALUES "
            "(CAST(:m AS uuid), CAST(:o AS uuid), :d, 0.95, 'draft', 'email', "
            "CAST(:p AS jsonb))"),
            {"m": rig.meeting, "o": rig.p.org_b, "d": REWORDED["description"],
             "p": json.dumps({"email_to": ATTENDEE})})
    await _regenerate(rig, [REWORDED])
    held = _held(rig)
    await _every_path(rig)
    assert len(rig.box.sent) == 1, "a legacy copy of a sent email went again"
    assert held == [REWORDED["description"]]


# ── G9, P6: a re-transcribe or the meeting-bot ingest ────────────────────────


async def test_g9_p6_new_segment_ids_and_new_words_are_held(rig) -> None:
    assert await _send_first(rig, [EMAIL]) == "sent:msg-1"
    # ``run_transcription`` (the upload, the re-transcribe and the bot
    # ingest) replaces the segments, so the ids of the old row cite nothing.
    with rig.p.admin_engine.begin() as c:
        c.execute(text(
            "DELETE FROM transcript_segment WHERE meeting_id = CAST(:m AS uuid)"),
            {"m": rig.meeting})
        _segments(c, rig.p.org_b, rig.meeting)
    await _regenerate(rig, [REWORDED])
    held = _held(rig)
    await _every_path(rig)
    assert len(rig.box.sent) == 1
    assert held == [REWORDED["description"]]


# ── G10: what each path answers on a held row ────────────────────────────────


async def test_g10_each_path_refuses_a_held_row_and_reject_closes_it(rig) -> None:
    from fastapi import HTTPException

    assert await _send_first(rig, [EMAIL]) == "sent:msg-1"
    await _regenerate(rig, [CHANGED])
    aid = _only(rig, CHANGED["description"])
    async with _member(rig):
        click = await dispatch.dispatch_action(aid, user=_user(rig))
        bulk = await actions.approve_all(
            rig.meeting, actions.BulkApproveRequest(min_confidence=0.0),
            user=_user(rig))
        # The chat tool ``notes_approve_action`` calls this route.
        try:
            approved: Any = await actions.approve_action(aid, user=_user(rig))
        except HTTPException as exc:
            approved = exc
    await _auto_run(rig)
    assert len(rig.box.sent) == 1 and rig.box.drafts == []
    assert _tasks(rig) == 0, "approve made a task of a held item"
    assert (click.dispatch_ref, click.dispatch_error) == (None, _HELD)
    assert bulk.created == []
    assert isinstance(approved, HTTPException), approved
    assert (approved.status_code, approved.detail) == (409, _HELD)
    assert _held(rig) == [CHANGED["description"]], "a path cleared the marker"
    async with _member(rig):
        out = await actions.reject_action(aid, user=_user(rig))
    assert out.status == "rejected"


# ── Review round 2: the address of an act is stored at the claim ─────────────


def _payload(rig: Any, aid: str) -> dict:
    with rig.p.admin_engine.connect() as c:
        return c.execute(text(
            "SELECT payload FROM action_item WHERE id = CAST(:a AS uuid)"),
            {"a": aid}).scalar_one()


def _attendees(rig: Any, people: list[dict[str, str]]) -> None:
    with rig.p.admin_engine.begin() as c:
        c.execute(text(
            "UPDATE meeting SET attendees = CAST(:a AS jsonb) "
            "WHERE id = CAST(:m AS uuid)"),
            {"a": json.dumps(people), "m": rig.meeting})


async def test_v13_an_attendee_edit_after_a_send_still_holds(rig) -> None:
    """F1: the member adds "Dev Shah" after the send, so the old hint "Dev"
    no longer resolves. The address of the act must still hold the next
    email to Dev."""
    assert await _send_first(rig, [EMAIL]) == "sent:msg-1"
    _attendees(rig, [{"name": "Dev", "email": ATTENDEE},
                     {"name": "Dev Shah", "email": "devshah@acme-4829.test"},
                     {"name": "Priya", "email": PRIYA}])
    await _regenerate(rig, [REWORDED])
    held = _held(rig)
    await _every_path(rig)
    assert len(rig.box.sent) == 1, (
        "an attendee edit let a second mail go to the same person")
    assert held == [REWORDED["description"]]


async def test_v14_an_act_with_no_address_holds_every_later_email(rig) -> None:
    """F2: an acted draft to "the team" has no provable address, so each
    later email item of the meeting is held (fail closed)."""
    team = _item("Send the team the price list", to="the team")
    assert (await _send_first(rig, [team])).startswith("draft:")
    await _regenerate(rig, [team, EMAIL, TO_PRIYA])
    held = _held(rig)
    await _every_path(rig)
    assert rig.box.sent == [], "an email went after an act with no address"
    assert len(rig.box.drafts) == 1
    assert held == sorted([team["description"], EMAIL["description"],
                           TO_PRIYA["description"]])


def _legacy_sent(rig: Any, to: str) -> None:
    """An email row that a dispatch before this fix sent: no ``acted_to``."""
    with rig.p.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO action_item (meeting_id, organization_id, description, "
            "confidence, status, kind, payload, dispatch_ref, dispatched_at) "
            "VALUES (CAST(:m AS uuid), CAST(:o AS uuid), 'Old send', 0.95, "
            "'created', 'email', CAST(:p AS jsonb), 'sent:legacy', now())"),
            {"m": rig.meeting, "o": rig.p.org_b,
             "p": json.dumps({"email_to": to})})


async def test_legacy_act_resolves_by_todays_attendees(rig) -> None:
    _legacy_sent(rig, "Dev")
    await _regenerate(rig, [EMAIL, TO_PRIYA])
    assert _held(rig) == [EMAIL["description"]]
    await _every_path(rig)
    assert [s["to"] for s in rig.box.sent] == [[PRIYA]]


async def test_legacy_act_that_no_longer_resolves_fails_closed(rig) -> None:
    _legacy_sent(rig, "Dev")
    _attendees(rig, [{"name": "Dev", "email": ATTENDEE},
                     {"name": "Dev Shah", "email": "devshah@acme-4829.test"},
                     {"name": "Priya", "email": PRIYA}])
    await _regenerate(rig, [REWORDED, TO_PRIYA])
    held = _held(rig)
    await _every_path(rig)
    assert rig.box.sent == [], "a legacy act with no address let a mail go"
    assert held == sorted([REWORDED["description"], TO_PRIYA["description"]])


async def test_a_row_held_with_the_old_text_stays_held(rig) -> None:
    """F4: a row that 5aa5937dd held carries the old display text only."""
    old = getattr(actions, "_HELD_LEGACY_TEXT", _HELD)
    aid = str(uuid.uuid4())
    with rig.p.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO action_item (id, meeting_id, organization_id, "
            "description, confidence, status, kind, payload, dispatch_error) "
            "VALUES (CAST(:a AS uuid), CAST(:m AS uuid), CAST(:o AS uuid), :d, "
            "0.95, 'draft', 'email', CAST(:p AS jsonb), :e)"),
            {"a": aid, "m": rig.meeting, "o": rig.p.org_b,
             "d": EMAIL["description"], "e": old,
             "p": json.dumps({"email_to": "Dev"})})
    await _every_path(rig)
    assert rig.box.sent == [] and rig.box.drafts == []
    assert _held(rig) == [EMAIL["description"]]


async def test_the_claim_stores_the_address_before_the_send(rig) -> None:
    """F1: the claim writes ``acted_to``. A send that raises (UNSURE) still
    leaves it, so the act holds the next email to that address."""
    await _regenerate(rig, [EMAIL])
    aid = _only(rig, EMAIL["description"])
    seen: list[Any] = []
    real = rig.box.send_message

    async def _peek(**kw: Any) -> str:
        seen.append(_payload(rig, aid).get("acted_to"))
        return await real(**kw)

    rig.box.send_message = _peek
    rig.box.fail_sends = 1
    async with _member(rig):
        res = await dispatch.dispatch_action(aid, user=_user(rig))
    assert res.dispatch_error == dispatch.UNSURE_EMAIL
    assert seen == [ATTENDEE], "the address was not stored before the send"
    assert _payload(rig, aid).get("acted_to") == ATTENDEE
    _attendees(rig, [{"name": "Dev", "email": ATTENDEE},
                     {"name": "Dev Shah", "email": "devshah@acme-4829.test"}])
    await _regenerate(rig, [EMAIL, REWORDED])
    await _every_path(rig)
    assert rig.box.calls == 1
    assert _held(rig) == sorted([EMAIL["description"], REWORDED["description"]])


# ── Review round 3: an address that changed after the act ───────────────────

DEV_NEW = "dev.new@acme-4829.test"


async def test_changed_addr_an_attendee_address_change_holds(rig) -> None:
    """F1 (CHANGED-ADDR): the mail went to dev@. The member then changes the
    address of Dev to dev.new@. The same item after a regenerate must not
    send to the new address."""
    assert await _send_first(rig, [EMAIL]) == "sent:msg-1"
    _attendees(rig, [{"name": "Dev", "email": DEV_NEW},
                     {"name": "Priya", "email": PRIYA}])
    await _regenerate(rig, [EMAIL])
    held = _held(rig)
    await _every_path(rig)
    assert len(rig.box.sent) == 1, "an address change let a second mail go"
    assert held == [EMAIL["description"]]


async def test_changed_addr_an_owner_address_change_holds(rig) -> None:
    """F1: the mail went to the owner. The owner's address then changes. A
    new item to the new owner address must not send."""
    old_owner = rig.owner
    new_owner = f"new-{old_owner}"
    to_me = _item("Send me the price list", to=old_owner)
    assert await _send_first(rig, [to_me]) == "sent:msg-1"
    with rig.p.admin_engine.begin() as c:
        c.execute(text("UPDATE meeting SET owner_email = :n "
                       "WHERE id = CAST(:m AS uuid)"),
                  {"n": new_owner, "m": rig.meeting})
        c.execute(text("UPDATE email_accounts SET user_id = :n WHERE user_id = :o"),
                  {"n": new_owner, "o": old_owner})
    rig.owner = new_owner
    try:
        again = _item("Send me the updated price list", to=new_owner)
        await _regenerate(rig, [again])
        held = _held(rig)
        await _every_path(rig)
        assert len(rig.box.sent) == 1, "an owner address change let a second mail go"
        assert held == [again["description"]]
    finally:
        rig.owner = old_owner
        with rig.p.admin_engine.begin() as c:
            c.execute(text("UPDATE email_accounts SET user_id = :o WHERE user_id = :n"),
                      {"n": new_owner, "o": old_owner})


async def test_still_valid_address_another_attendee_sends(rig) -> None:
    """Nothing changed: the item to Dev is held, the item to Priya sends."""
    assert await _send_first(rig, [EMAIL]) == "sent:msg-1"
    await _regenerate(rig, [EMAIL, TO_PRIYA])
    held = _held(rig)
    await _every_path(rig)
    assert [s["to"] for s in rig.box.sent] == [[ATTENDEE], [PRIYA]]
    assert held == [EMAIL["description"]]


def _acted_with(rig: Any, payload: dict) -> None:
    with rig.p.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO action_item (meeting_id, organization_id, description, "
            "confidence, status, kind, payload, dispatch_ref, dispatched_at) "
            "VALUES (CAST(:m AS uuid), CAST(:o AS uuid), 'Old send', 0.95, "
            "'created', 'email', CAST(:p AS jsonb), 'sent:old', now())"),
            {"m": rig.meeting, "o": rig.p.org_b, "p": json.dumps(payload)})


@pytest.mark.parametrize("bad", [123, {"a": 1}, None, [ATTENDEE], "not-an-address"],
                         ids=["number", "object", "null", "list", "no-at-sign"])
async def test_a_bad_stored_address_fails_closed(rig, bad) -> None:
    """F2: ``acted_to`` counts only as a text that is an email address."""
    _acted_with(rig, {"email_to": "Dev", "acted_to": bad})
    await _regenerate(rig, [TO_PRIYA])
    held = _held(rig)
    await _every_path(rig)
    assert rig.box.sent == [], f"acted_to={bad!r} let a mail go"
    assert held == [TO_PRIYA["description"]]


async def test_the_same_hint_is_held(rig) -> None:
    """F1 (b): the same ``email_to`` hint as an act is held, whatever the
    address resolves to today."""
    # The act went to P Sharma, an attendee still. Today "Priya" names
    # another attendee, so only the hint ties the new item to the act.
    _acted_with(rig, {"email_to": " PRIYA ",
                      "acted_to": "p.sharma@acme-4829.test"})
    _attendees(rig, [{"name": "Dev", "email": ATTENDEE},
                     {"name": "P Sharma", "email": "p.sharma@acme-4829.test"},
                     {"name": "Priya", "email": PRIYA}])
    await _regenerate(rig, [TO_PRIYA, EMAIL])
    held = _held(rig)
    await _every_path(rig)
    assert held == [TO_PRIYA["description"]]
    assert [s["to"] for s in rig.box.sent] == [[ATTENDEE]]


async def test_an_email_item_approved_as_a_task_is_not_an_email_act(rig) -> None:
    """Review P2: the chat tool approves an email item into a task. That made
    no mail and no draft, so later emails are normal drafts."""
    vendor = _item("Email the vendor the spec", to="the vendor")
    await _regenerate(rig, [vendor])
    async with _member(rig):
        out = await actions.approve_action(_only(rig, vendor["description"]),
                                           user=_user(rig))
    assert out.status == "created" and _tasks(rig) == 1
    await _regenerate(rig, [EMAIL, TO_PRIYA])
    assert _held(rig) == []
    await _every_path(rig)
    assert sorted(s["to"][0] for s in rig.box.sent) == sorted([ATTENDEE, PRIYA])


async def test_the_claim_takes_a_row_whose_payload_is_not_an_object(rig) -> None:
    """A payload that is not a JSON object does not break the claim."""
    aid = str(uuid.uuid4())
    with rig.p.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO action_item (id, meeting_id, organization_id, "
            "description, confidence, status, kind, payload) VALUES "
            "(CAST(:a AS uuid), CAST(:m AS uuid), CAST(:o AS uuid), 'Mail it', "
            "0.95, 'draft', 'email', CAST('\"text\"' AS jsonb))"),
            {"a": aid, "m": rig.meeting, "o": rig.p.org_b})
    async with _member(rig):
        res = await dispatch.dispatch_action(aid, user=_user(rig))
    assert res.dispatch_error is None, res.dispatch_error
    assert res.dispatch_ref == "draft:draft-1" and rig.box.sent == []
    assert _payload(rig, aid) == {"acted_to": "", "acted_known": False}


# ── Review round 4: the hold is checked again at the click ───────────────────

KUMAR = "dkumar@acme-4829.test"
_DEV_AND_KUMAR = [{"name": "Dev", "email": ATTENDEE},
                  {"name": "D. Kumar", "email": KUMAR},
                  {"name": "Priya", "email": PRIYA}]
TO_KUMAR = _item("Send Kumar the contract", to="Kumar", refs=[0])


async def test_r4_an_attendee_edit_after_the_insert_is_checked_at_the_click(
    rig,
) -> None:
    """The reviewer's probe: "Kumar" is D. Kumar at the insert, so the item
    is a normal draft. Then the member removes D. Kumar and renames Dev to
    "Dev Kumar". At the click, "Kumar" is dev@, and dev@ got the mail."""
    _attendees(rig, _DEV_AND_KUMAR)
    assert await _send_first(rig, [EMAIL]) == "sent:msg-1"
    await _regenerate(rig, [TO_KUMAR])
    assert _held(rig) == []
    _attendees(rig, [{"name": "Dev Kumar", "email": ATTENDEE},
                     {"name": "Priya", "email": PRIYA}])
    aid = _only(rig, TO_KUMAR["description"])
    async with _member(rig):
        res = await dispatch.dispatch_action(aid, user=_user(rig))
    await _every_path(rig)
    assert len(rig.box.sent) == 1, "the click sent a second mail to dev@"
    assert rig.box.drafts == []
    assert (res.dispatch_ref, res.dispatch_error) == (None, _HELD)
    assert _held(rig) == [TO_KUMAR["description"]], "the row is not marked held"


async def test_r4_the_click_resolves_to_the_owner_who_got_the_mail(rig) -> None:
    """The same sequence, to the owner: the mail went to the owner. Later
    the member gives D. Kumar the owner's address."""
    _attendees(rig, _DEV_AND_KUMAR)
    to_me = _item("Send me the price list", to=rig.owner)
    assert await _send_first(rig, [to_me]) == "sent:msg-1"
    await _regenerate(rig, [TO_KUMAR])
    assert _held(rig) == []
    _attendees(rig, [{"name": "Dev", "email": ATTENDEE},
                     {"name": "D. Kumar", "email": rig.owner}])
    await _every_path(rig)
    assert len(rig.box.sent) == 1, "the click sent a second mail to the owner"
    assert _held(rig) == [TO_KUMAR["description"]]


TO_DKUMAR = _item("Email D. Kumar the signed copy", to="D. Kumar", refs=[2])


async def test_r4_two_racing_clicks_to_one_address_send_once(rig) -> None:
    """Two regenerated items resolve to dkumar@, and both are clicked at the
    same time. Exactly one sends."""
    _attendees(rig, _DEV_AND_KUMAR)
    assert await _send_first(rig, [TO_PRIYA]) == "sent:msg-1"
    await _regenerate(rig, [TO_KUMAR, TO_DKUMAR])
    assert _held(rig) == []
    a = _only(rig, TO_KUMAR["description"])
    b = _only(rig, TO_DKUMAR["description"])

    # One engine scope for both clicks, as in the dispatch-once suite.
    async with _member(rig):
        first, second = await asyncio.gather(
            dispatch.dispatch_action(a, user=_user(rig)),
            dispatch.dispatch_action(b, user=_user(rig)))
    assert [s["to"] for s in rig.box.sent] == [[PRIYA], [KUMAR]], (
        "two racing clicks sent two mails to one address")
    assert sorted([first.dispatch_error or "", second.dispatch_error or ""]) == [
        "", _HELD]


async def test_r4_approve_all_sends_one_of_two_items_to_one_address(rig) -> None:
    _attendees(rig, _DEV_AND_KUMAR)
    assert await _send_first(rig, [TO_PRIYA]) == "sent:msg-1"
    await _regenerate(rig, [TO_KUMAR, TO_DKUMAR])
    async with _member(rig):
        bulk = await actions.approve_all(
            rig.meeting, actions.BulkApproveRequest(min_confidence=0.0),
            user=_user(rig))
    assert len(bulk.created) == 1
    assert [s["to"] for s in rig.box.sent] == [[PRIYA], [KUMAR]]
    assert len(_held(rig)) == 1


async def test_r4_an_act_to_an_outside_address_holds_only_that_address(rig) -> None:
    """P2: a draft went to vendor@ext.test, a valid address that is no
    attendee. A later email to Dev is a normal draft. A repeat to the vendor
    is held."""
    vendor = _item("Send the vendor the spec", to="vendor@ext.test")
    assert (await _send_first(rig, [vendor])).startswith("draft:")
    again = _item("Send the vendor the updated spec", to="vendor@ext.test")
    await _regenerate(rig, [again, EMAIL])
    held = _held(rig)
    await _every_path(rig)
    assert held == [again["description"]]
    assert [s["to"] for s in rig.box.sent] == [[ATTENDEE]]
    assert len(rig.box.drafts) == 1


# ── Review round 5: a row that the old code inserted has no regen key ────────


def _legacy_draft(rig: Any, description: str, to: str) -> str:
    """An email draft that a regenerate before review round 4 inserted: no
    ``regen`` key in its payload."""
    aid = str(uuid.uuid4())
    with rig.p.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO action_item (id, meeting_id, organization_id, "
            "description, confidence, status, kind, payload) VALUES "
            "(CAST(:a AS uuid), CAST(:m AS uuid), CAST(:o AS uuid), :d, 0.95, "
            "'draft', 'email', CAST(:p AS jsonb))"),
            {"a": aid, "m": rig.meeting, "o": rig.p.org_b, "d": description,
             "p": json.dumps({"email_to": to})})
    return aid


async def test_r5_a_legacy_row_to_the_same_address_is_held_at_the_click(
    rig,
) -> None:
    assert await _send_first(rig, [EMAIL]) == "sent:msg-1"
    aid = _legacy_draft(rig, "Email Dev the list again", ATTENDEE)
    async with _member(rig):
        res = await dispatch.dispatch_action(aid, user=_user(rig))
    await _every_path(rig)
    assert len(rig.box.sent) == 1, "a legacy row with no regen key sent again"
    assert rig.box.drafts == []
    assert (res.dispatch_ref, res.dispatch_error) == (None, _HELD)
    assert _held(rig) == ["Email Dev the list again"]


async def test_r5_a_legacy_row_to_another_attendee_sends(rig) -> None:
    assert await _send_first(rig, [EMAIL]) == "sent:msg-1"
    aid = _legacy_draft(rig, "Email Priya the list", PRIYA)
    async with _member(rig):
        res = await dispatch.dispatch_action(aid, user=_user(rig))
    assert res.dispatch_ref == "sent:msg-2", res.dispatch_error
    assert [s["to"] for s in rig.box.sent] == [[ATTENDEE], [PRIYA]]


async def test_r5_the_first_generate_writes_regen_false(rig) -> None:
    await _regenerate(rig, [EMAIL, SAME_LINE, TASK])
    flags = {}
    for r in _rows(rig):
        flags[r.description] = _payload(rig, r.id).get("regen", "missing")
    assert flags == {EMAIL["description"]: False, SAME_LINE["description"]: False,
                     TASK["description"]: "missing"}


def test_this_suite_is_in_the_r8_must_run_list() -> None:
    assert "tests/unit/test_notes_regenerate_once_r8.py" in r8_lists.must_run()
