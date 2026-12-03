"""Task 4728 (Rung 0), R8: a background notes dispatch only makes a draft.

The hermetic half is ``tests/unit/test_notes_background_draft_only.py``. This
half runs the real ``auto_dispatch`` and the real member route
``dispatch_action`` on the phase-4 promoted two-org catalog of
``test_h3_rls_promotion_rehearsal``. The real SQL reads the meeting, the action
items, the notes settings (no row, so ``auto_dispatch_emails`` is the default
True), the default mailbox and the signature, and writes ``action_item``. Only
the mailbox and the model are fakes. No mail leaves.

⚠️ **The two background tests connect as the catalog owner, not the app
role.** The thing under test is the send rule and the row it writes, not
tenancy. Slice B2 of task 4778 binds the background path to the org of the
meeting, behind ``NOTES_AUTO_DISPATCH_ORGS``. The fixture turns the flag on.
``tests/unit/test_notes_auto_dispatch_flag_r8.py`` runs that path as the app
role under FORCE RLS.

The click test connects as the app role, so FORCE RLS binds. Since task 4778
the email step of a click opens ``_dispatch_session(bound=True)``, in the
tenant of the request. ``tests/unit/test_notes_dispatch_email_bound_r8.py``
holds the tenancy fences of that step.

Fences (R7):

* ``notes-background-draft-row``: ``auto_dispatch`` through a Gmail, Outlook,
  IMAP or unknown mailbox stores ``status='created'`` and a ``draft:`` ref,
  and calls no ``send_message``. RED on main for each non-Gmail mailbox.
* ``notes-background-fail-closed-row``: a mailbox that cannot draft stores
  ``dispatch_error``, keeps ``status='draft'`` and no ref, and sends nothing.
* ``notes-click-sends-row``: the member's click on the same kind of item
  still sends and stores a ``sent:`` ref.

Run (a PRIVATE ladder database)::

    ~/lanes/r8run timeout 540 uv run pytest \\
        tests/unit/test_notes_background_draft_only_r8.py -q -rs

Without the database every test here SKIPS, and the run reads green. A skip
is not a pass.
"""
from __future__ import annotations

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
from email_ingestion.providers.base import BaseEmailProvider
from gateway.routes.notes import dispatch
from sqlalchemy import text

from tests.unit._tenant_ladder import tenant_engine_scope

# ``promoted`` is a fixture, used by name.
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    promoted,
)

pytestmark = _DB_GATE

OUTSIDER = "outsider@evil-4728.test"


class _Mailbox:
    def __init__(self) -> None:
        self.sent: list[dict[str, Any]] = []
        self.drafts: list[dict[str, Any]] = []

    async def send_message(self, **kw: Any) -> str:
        self.sent.append(kw)
        return "msg-4728"

    async def create_draft(self, **kw: Any) -> str:
        self.drafts.append(kw)
        return "draft-4728"


class _NoDraftMailbox(_Mailbox):
    create_draft = BaseEmailProvider.create_draft  # type: ignore[assignment]


def _seed(admin, org: str, owner: str, provider: str,
          email_to: str = OUTSIDER) -> dict[str, str]:
    mid, aid = str(uuid.uuid4()), str(uuid.uuid4())
    with admin.begin() as c:
        c.execute(text(
            "INSERT INTO meeting (id, organization_id, platform, start_at, title, "
            "status, owner_email, attendees) VALUES (CAST(:m AS uuid), "
            "CAST(:o AS uuid), 'meet', now(), 'Pricing', 'ready', :own, "
            "CAST(:att AS jsonb))"),
            {"m": mid, "o": org, "own": owner,
             "att": json.dumps([{"name": "Dev", "email": "dev@acme-4728.test"}])})
        # The model wrote a literal outside address into the item.
        c.execute(text(
            "INSERT INTO action_item (id, meeting_id, organization_id, description, "
            "confidence, status, kind, payload) VALUES (CAST(:a AS uuid), "
            "CAST(:m AS uuid), CAST(:o AS uuid), 'Send them the price list', 0.95, "
            "'draft', 'email', CAST(:p AS jsonb))"),
            {"a": aid, "m": mid, "o": org, "p": json.dumps({"email_to": email_to,
                                          # Task 4829: a first-generate row.
                                          "regen": False})})
        acc = str(c.execute(text(
            "INSERT INTO email_accounts (user_id, provider, email_address, "
            "credentials_encrypted, is_default, organization_id) VALUES "
            "(:u, :p, :e, 'blob-r8', true, CAST(:o AS uuid)) RETURNING id"),
            {"u": owner, "p": provider, "e": f"box-{aid[:8]}@t4728.test",
             "o": org}).scalar_one())
    return {"meeting": mid, "action": aid, "account": acc}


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
    """Fake only the mailbox and the model. Returns a setter for the box.
    The flag of ``auto_dispatch`` is on for each org (task 4778 slice B2)."""
    import gateway.routes.email.core as email_core
    from acb_common import get_settings

    state: dict[str, Any] = {"box": _Mailbox(), "accounts": []}

    @asynccontextmanager
    async def _session(_db, _user, *, account_id=None, **_kw):
        state["accounts"].append(account_id)
        yield SimpleNamespace(provider=state["box"])

    async def _draft(*_a):
        return {"subject": "Price list", "body": "Here is the price list."}

    monkeypatch.setattr(email_core, "provider_session", _session)
    monkeypatch.setattr(dispatch, "_draft_email", _draft)
    monkeypatch.setattr(dispatch, "record", lambda _ev: None, raising=False)
    monkeypatch.setattr(get_settings(), "notes_auto_dispatch_orgs", "*")
    return state


@asynccontextmanager
async def _as_tenant(p) -> AsyncIterator[None]:
    token = bind_tenant(p.org_b)
    try:
        # The owner URL: see the module docstring.
        url = p.admin_engine.url.render_as_string(hide_password=False)
        async with tenant_engine_scope(url):
            yield
    finally:
        release_tenant(token)


@asynccontextmanager
async def _as_app_role(p) -> AsyncIterator[None]:
    """Bind org B and point the shared engine at the app role (task 4778)."""
    token = bind_tenant(p.org_b)
    try:
        url = p.app_url.render_as_string(hide_password=False)
        async with tenant_engine_scope(url):
            yield
    finally:
        release_tenant(token)


@pytest.mark.parametrize("provider", ["gmail", "microsoft", "imap", "future-provider"])
async def test_auto_dispatch_stores_a_draft_and_sends_nothing(
    promoted, rig, provider,  # noqa: F811
):
    p = promoted
    owner = f"member-{uuid.uuid4().hex[:8]}@t4728.test"
    ids = _seed(p.admin_engine, p.org_b, owner, provider)
    try:
        async with _as_tenant(p):
            got = await dispatch.auto_dispatch(ids["meeting"], owner)
        box = rig["box"]
        assert box.sent == [], f"auto_dispatch SENT from a {provider} mailbox"
        assert rig["accounts"] == [ids["account"]]
        [draft] = box.drafts
        assert draft["to"] == [OUTSIDER]
        assert got == {"dispatched": 1, "failed": 0, "skipped": 0}
        row = _row(p.admin_engine, ids["action"])
        assert (row.status, row.dispatch_ref, row.dispatch_error) == (
            "created", "draft:draft-4728", None)
    finally:
        _drop(p.admin_engine, owner, ids["meeting"])


async def test_a_mailbox_that_cannot_draft_fails_closed(
    promoted, rig,  # noqa: F811
):
    p = promoted
    owner = f"member-{uuid.uuid4().hex[:8]}@t4728.test"
    ids = _seed(p.admin_engine, p.org_b, owner, "future-provider")
    rig["box"] = _NoDraftMailbox()
    try:
        async with _as_tenant(p):
            got = await dispatch.auto_dispatch(ids["meeting"], owner)
        assert rig["box"].sent == [], "a failed draft fell back to a send"
        assert got == {"dispatched": 0, "failed": 1, "skipped": 0}
        row = _row(p.admin_engine, ids["action"])
        assert row.status == "draft" and row.dispatch_ref is None
        assert row.dispatch_error and "draft" in row.dispatch_error.lower()
    finally:
        _drop(p.admin_engine, owner, ids["meeting"])


async def test_the_members_click_still_sends(
    promoted, rig,  # noqa: F811
):
    p = promoted
    owner = f"member-{uuid.uuid4().hex[:8]}@t4728.test"
    # Task 4778: a click sends only to an attendee, so the item names Dev.
    ids = _seed(p.admin_engine, p.org_b, owner, "microsoft", email_to="Dev")
    user = UserContext(email=owner, role=UserRole.EMPLOYEE, organization_id=p.org_b)
    try:
        async with _as_app_role(p):
            res = await dispatch.dispatch_action(ids["action"], user=user)
        assert res.dispatch_ref == "sent:msg-4728" and res.dispatch_error is None
        assert len(rig["box"].sent) == 1 and rig["box"].drafts == []
        row = _row(p.admin_engine, ids["action"])
        assert (row.status, row.dispatch_ref) == ("created", "sent:msg-4728")
    finally:
        _drop(p.admin_engine, owner, ids["meeting"])
