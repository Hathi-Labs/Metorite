"""Task 4728 (Rung 0): a background notes dispatch only makes a draft.

Owner decision (2026-12-01, answer 4d494cb7): "Fix now: a background run only
makes a draft, for every mailbox."

The fault on main: after notes generation, ``auto_dispatch`` called
``_dispatch(background=True)``. Only a Gmail mailbox was draft-only (G1). For
an Outlook, IMAP or any other mailbox, ``_dispatch_email`` called
``provider.send_message``. ``resolve_recipient`` takes a literal address from
the model output, and ``auto_dispatch_emails`` defaults to True. So speech in a
transcript could make the product mail an outsider with no click.

Fences (R7), each hermetic:

* ``notes-background-never-sends``: a background email dispatch calls
  ``create_draft`` and never ``send_message``, for Gmail, Outlook, IMAP and a
  provider name that does not exist yet. RED on main for each non-Gmail case.
* ``notes-background-fails-closed``: a provider that cannot draft, or a draft
  call that raises, sends nothing, records ``dispatch_error`` and reports no
  ref. The item stays a draft.
* ``notes-click-still-sends``: a member's click (``background=False``) with a
  recipient that is an attendee sends, as before, on each provider. Task 4778:
  a literal address that is not an attendee gets a draft, also on a click.
* ``notes-background-callers``: ``auto_dispatch`` is the only caller that
  passes ``background=True``. The two member routes pass nothing. The rule
  reads no provider name.

The R8 half is ``tests/unit/test_notes_background_draft_only_r8.py``.
"""
from __future__ import annotations

import ast
import inspect
from contextlib import asynccontextmanager
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from email_ingestion.providers.base import BaseEmailProvider
from gateway.routes.notes import actions, dispatch

from tests.unit._sql_match import hits

OWNER = "owner@t4728.test"
ACC = "acc-4728"
OUTSIDER = "outsider@evil.test"
ATTENDEE = "dev@acme-4728.test"

#: Gmail and the two others that ship, plus a name that no provider has yet.
PROVIDERS = ("gmail", "microsoft", "imap", "future-provider")


class _Res:
    def __init__(self, rows: list[Any]) -> None:
        self._rows = list(rows)

    def fetchone(self) -> Any:
        return self._rows[0] if self._rows else None

    def fetchall(self) -> list[Any]:
        return list(self._rows)

    def scalar(self) -> Any:
        row = self.fetchone()
        return row[0] if isinstance(row, tuple) else row


class _FakeDb:
    def __init__(self, answers: list[tuple[str, list[Any]]]) -> None:
        self.answers = answers

    async def execute(self, clause: Any, params: Any = None) -> _Res:
        sql = str(clause)
        for frag, rows in self.answers:
            if hits(sql, frag):
                return _Res(rows)
        return _Res([])

    async def commit(self) -> None: ...

    async def rollback(self) -> None: ...

    async def close(self) -> None: ...


class _Mailbox:
    """A provider that records each send and each draft."""

    def __init__(self) -> None:
        self.sent: list[dict[str, Any]] = []
        self.drafts: list[dict[str, Any]] = []

    async def send_message(self, **kw: Any) -> str:
        self.sent.append(kw)
        return "msg-1"

    async def create_draft(self, **kw: Any) -> str:
        self.drafts.append(kw)
        return "draft-1"


class _NoDraftMailbox(_Mailbox):
    """A provider with no draft support: the base class raises."""

    create_draft = BaseEmailProvider.create_draft  # type: ignore[assignment]


class _BrokenDraftMailbox(_Mailbox):
    async def create_draft(self, **kw: Any) -> str:
        raise RuntimeError("drafts folder is gone")


def _rig(monkeypatch, provider: str, box: _Mailbox | None = None) -> _Mailbox:
    import gateway.routes.email.core as email_core

    box = box or _Mailbox()
    db = _FakeDb([
        ("FROM email_accounts WHERE user_id", [SimpleNamespace(id=ACC)]),
        # Main read the provider name here. The fix reads none.
        ("SELECT provider FROM email_accounts", [SimpleNamespace(provider=provider)]),
        ("FROM email_assistant_settings", [SimpleNamespace(signature="")]),
        # Task 4778: the claim of `_dispatch` finds a free row.
        ("UPDATE action_item SET dispatch_ref", [SimpleNamespace(id="a-1")]),
    ])

    async def _db() -> _FakeDb:
        return db

    @asynccontextmanager
    async def _session(_db, _user, *, account_id=None, **_kw):
        assert account_id == ACC
        yield SimpleNamespace(provider=box)

    async def _draft(*_a):
        return {"subject": "The deck", "body": "Here is the deck."}

    async def _segments(*_a):
        return []

    # Task 4778: the email step opens `_dispatch_session(bound)`, the one
    # session seam of the notes dispatch. It no longer opens the email
    # package's `_get_db`.
    @asynccontextmanager
    async def _dispatch_session(_bound: bool):
        yield await _db()

    monkeypatch.setattr(dispatch, "_dispatch_session", _dispatch_session)
    monkeypatch.setattr(email_core, "provider_session", _session)
    monkeypatch.setattr(dispatch, "_draft_email", _draft)
    monkeypatch.setattr(dispatch, "_segment_texts", _segments)
    return box


def _action() -> Any:
    # The model wrote a literal outside address, so resolve_recipient takes it.
    return SimpleNamespace(
        id="a-1", meeting_id="m-1", description="Send them the price list",
        segment_ids=[], kind="email", payload={"email_to": OUTSIDER})


def _meeting() -> Any:
    return SimpleNamespace(
        id="m-1", owner_email=OWNER, title="Weekly", start_at=None,
        summary_md="", attendees=[{"name": "Dev", "email": ATTENDEE}])


@pytest.fixture
def marks(monkeypatch) -> list[dict[str, Any]]:
    got: list[dict[str, Any]] = []

    async def _mark(action_id, **kw):
        got.append({"id": action_id, **kw})

    async def _audit(*_a, **_k):
        return None

    monkeypatch.setattr(dispatch, "_mark", _mark)
    monkeypatch.setattr(dispatch, "_audit", _audit)
    return got


# ── notes-background-never-sends ─────────────────────────────────────────────


@pytest.mark.parametrize("provider", PROVIDERS)
async def test_a_background_dispatch_only_drafts(monkeypatch, provider) -> None:
    box = _rig(monkeypatch, provider)
    ref = await dispatch._dispatch_email(
        _action(), _meeting(), OWNER, OWNER, background=True)
    assert box.sent == [], f"a background dispatch SENT from a {provider} mailbox"
    assert ref == "draft:draft-1"
    [draft] = box.drafts
    assert draft["to"] == [OUTSIDER]
    assert draft["subject"] == "The deck"


@pytest.mark.parametrize("provider", PROVIDERS)
async def test_auto_dispatch_through_the_seam_records_a_draft(
    monkeypatch, marks, provider,
) -> None:
    """The whole background seam, ``_dispatch(background=True)``: the stored
    ref says draft, and nothing was sent."""
    box = _rig(monkeypatch, provider)
    ref, error = await dispatch._dispatch(
        _action(), _meeting(), OWNER, background=True)
    assert (ref, error) == ("draft:draft-1", None)
    assert box.sent == []
    assert [m["ref"] for m in marks] == ["draft:draft-1"]
    assert not ref.startswith("sent:")


# ── notes-background-fails-closed ────────────────────────────────────────────


@pytest.mark.parametrize("box_cls", [_NoDraftMailbox, _BrokenDraftMailbox])
@pytest.mark.parametrize("provider", PROVIDERS)
async def test_a_failed_draft_sends_nothing(monkeypatch, marks, provider, box_cls) -> None:
    box = _rig(monkeypatch, provider, box_cls())
    ref, error = await dispatch._dispatch(
        _action(), _meeting(), OWNER, background=True)
    assert box.sent == [], "a failed draft fell back to a send"
    assert ref is None and error
    # One mark, and it is the error: the row stays a draft with no ref.
    assert [(m["ref"], bool(m["error"])) for m in marks] == [(None, True)]


# ── notes-click-still-sends ──────────────────────────────────────────────────


@pytest.mark.parametrize("provider", PROVIDERS)
async def test_a_click_still_sends(monkeypatch, provider) -> None:
    """A click sends to an attendee of the meeting (task 4778 narrows it)."""
    box = _rig(monkeypatch, provider)
    action = _action()
    action.payload = {"email_to": ATTENDEE}
    ref = await dispatch._dispatch_email(
        action, _meeting(), OWNER, OWNER, background=False)
    assert ref == "sent:msg-1"
    assert len(box.sent) == 1 and box.drafts == []
    assert box.sent[0]["to"] == [ATTENDEE]


@pytest.mark.parametrize("provider", PROVIDERS)
async def test_a_click_to_an_outside_address_only_drafts(monkeypatch, provider) -> None:
    """Task 4778: the model wrote a literal address that is not an attendee.
    A click makes a draft to it, and sends nothing."""
    box = _rig(monkeypatch, provider)
    ref = await dispatch._dispatch_email(
        _action(), _meeting(), OWNER, OWNER, background=False)
    assert ref == "draft:draft-1"
    assert box.sent == [], "a click SENT to an address the model wrote"
    [draft] = box.drafts
    assert draft["to"] == [OUTSIDER]


async def test_a_click_with_no_recipient_still_drafts(monkeypatch) -> None:
    box = _rig(monkeypatch, "microsoft")
    action = _action()
    action.payload = {"email_to": "Somebody"}
    ref = await dispatch._dispatch_email(
        action, _meeting(), OWNER, OWNER, background=False)
    assert ref == "draft:draft-1" and box.sent == []


# ── notes-background-callers ─────────────────────────────────────────────────


def _calls(fn: Any, name: str) -> list[ast.Call]:
    tree = ast.parse(inspect.getsource(fn).lstrip())
    return [n for n in ast.walk(tree) if isinstance(n, ast.Call)
            and getattr(n.func, "id", getattr(n.func, "attr", "")) == name]


def _kw(call: ast.Call, name: str) -> Any:
    for kw in call.keywords:
        if kw.arg == name:
            return ast.literal_eval(kw.value) if isinstance(
                kw.value, ast.Constant) else ast.unparse(kw.value)
    return None


def test_only_auto_dispatch_is_background() -> None:
    [auto] = _calls(dispatch.auto_dispatch, "_dispatch")
    assert _kw(auto, "background") is True
    for member_route in (dispatch.dispatch_action, actions.approve_all):
        found = _calls(member_route, "_dispatch")
        assert found, member_route.__name__
        for call in found:
            assert _kw(call, "background") is None, member_route.__name__
            assert _kw(call, "bound") is True, member_route.__name__
    [email] = _calls(dispatch._dispatch, "_dispatch_email")
    assert _kw(email, "background") == "background"
    # Task 4778: the email step takes the `bound` of its caller.
    assert _kw(email, "bound") == "bound"


def test_the_rule_reads_no_provider_name() -> None:
    """A list of draft-only providers would let a new provider send."""
    src = inspect.getsource(dispatch._dispatch_email)
    body = src[src.index('"""', src.index('"""') + 3) + 3:]
    assert "_account_provider" not in body
    for name in ('"gmail"', '"microsoft"', '"imap"', "'gmail'"):
        assert name not in body, f"the send rule names the provider {name}"
    assert "draft_only = background" in body
