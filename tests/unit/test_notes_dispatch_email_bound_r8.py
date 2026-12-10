"""Task 4778 (Rung 0, slice A): the member's email click reads in its tenant (R8).

The fault on main: ``POST /notes/actions/{id}/dispatch`` and
``POST /notes/meetings/{id}/actions/approve-all`` pass ``bound=True`` to
``_dispatch``. The task, the document and the mark then run in the tenant of
the request. But ``_dispatch_email`` opened the unbound ``_get_db`` of the
email package. As the app role under FORCE RLS, that session has no
``app.tenant_id``. So ``_default_email_account`` fails on the cast of ``""``
to uuid, or reads no rows. The member clicks "send email", and nothing sends.

The fix: ``_dispatch_email`` takes ``bound`` and opens
``_dispatch_session(bound)``. The background path (``bound=False``) keeps its
unbound session. Slice B2 of task 4778 owns that path.

The suite runs the real ``dispatch_action`` on the phase-4 promoted two-org
catalog of ``test_h3_rls_promotion_rehearsal``, as the NON-privileged app
role, so FORCE RLS binds. Only the mailbox, the model and the audit sink are
fakes. No mail leaves, and no real mailbox connects.

Fences (R7):

* ``notes-click-email-bound`` (A1): the member of org B clicks dispatch on an
  email item. Her mailbox is in org B. The route returns a ``sent:`` ref, and
  the row stores ``status='created'``. RED on main.
* ``notes-click-email-other-org`` (A2): the same member has a mailbox row in
  org A only. Her click in org B gets "No email account connected", and the
  org A mailbox never reaches ``provider_session``.

Run (a PRIVATE ladder database)::

    ~/lanes/r8run timeout 540 uv run pytest \\
        tests/unit/test_notes_dispatch_email_bound_r8.py -q -rs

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
from gateway.routes.notes import dispatch
from sqlalchemy import text

from tests.unit._tenant_ladder import tenant_engine_scope

# ``promoted`` is a fixture, used by name.
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    promoted,
)

pytestmark = _DB_GATE

RECIPIENT = "dev@acme-4778.test"


class _Mailbox:
    def __init__(self) -> None:
        self.sent: list[dict[str, Any]] = []
        self.drafts: list[dict[str, Any]] = []

    async def send_message(self, **kw: Any) -> str:
        self.sent.append(kw)
        return "msg-4778"

    async def create_draft(self, **kw: Any) -> str:
        self.drafts.append(kw)
        return "draft-4778"


def _seed_meeting(admin, org: str, owner: str) -> dict[str, str]:
    mid, aid = str(uuid.uuid4()), str(uuid.uuid4())
    with admin.begin() as c:
        c.execute(text(
            "INSERT INTO meeting (id, organization_id, platform, start_at, title, "
            "status, owner_email, attendees) VALUES (CAST(:m AS uuid), "
            "CAST(:o AS uuid), 'meet', now(), 'Pricing', 'ready', :own, "
            "CAST(:att AS jsonb))"),
            {"m": mid, "o": org, "own": owner,
             "att": json.dumps([{"name": "Dev", "email": RECIPIENT}])})
        c.execute(text(
            "INSERT INTO action_item (id, meeting_id, organization_id, description, "
            "confidence, status, kind, payload) VALUES (CAST(:a AS uuid), "
            "CAST(:m AS uuid), CAST(:o AS uuid), 'Send Dev the price list', 0.95, "
            "'draft', 'email', CAST(:p AS jsonb))"),
            {"a": aid, "m": mid, "o": org, "p": json.dumps({"email_to": "Dev",
                                          # Task 4829: a first-generate row.
                                          "regen": False})})
    return {"meeting": mid, "action": aid}


def _seed_mailbox(admin, org: str, owner: str) -> str:
    with admin.begin() as c:
        return str(c.execute(text(
            "INSERT INTO email_accounts (user_id, provider, email_address, "
            "credentials_encrypted, is_default, organization_id) VALUES "
            "(:u, 'microsoft', :e, 'blob-r8', true, CAST(:o AS uuid)) "
            "RETURNING id"),
            {"u": owner, "e": f"box-{uuid.uuid4().hex[:8]}@t4778.test",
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
    """Fake only the mailbox, the model and the audit sink."""
    import gateway.routes.email.core as email_core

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


async def test_a1_the_click_sends_from_the_mailbox_of_its_org(
    promoted, rig,  # noqa: F811
):
    p = promoted
    owner = f"member-{uuid.uuid4().hex[:8]}@t4778.test"
    ids = _seed_meeting(p.admin_engine, p.org_b, owner)
    account = _seed_mailbox(p.admin_engine, p.org_b, owner)
    try:
        async with _as_app_role(p, p.org_b):
            res = await dispatch.dispatch_action(
                ids["action"], user=_user(owner, p.org_b))
        assert res.dispatch_error is None, res.dispatch_error
        assert res.dispatch_ref == "sent:msg-4778"
        assert rig["accounts"] == [account]
        assert len(rig["box"].sent) == 1 and rig["box"].drafts == []
        assert rig["box"].sent[0]["to"] == [RECIPIENT]
        row = _row(p.admin_engine, ids["action"])
        assert (row.status, row.dispatch_ref, row.dispatch_error) == (
            "created", "sent:msg-4778", None)
    finally:
        _drop(p.admin_engine, owner, ids["meeting"])


async def test_a2_a_click_in_org_b_never_reads_a_mailbox_of_org_a(
    promoted, rig,  # noqa: F811
):
    p = promoted
    owner = f"member-{uuid.uuid4().hex[:8]}@t4778.test"
    ids = _seed_meeting(p.admin_engine, p.org_b, owner)
    _seed_mailbox(p.admin_engine, p.org_a, owner)
    try:
        async with _as_app_role(p, p.org_b):
            res = await dispatch.dispatch_action(
                ids["action"], user=_user(owner, p.org_b))
        assert res.dispatch_ref is None
        assert res.dispatch_error == "No email account connected for this user."
        assert rig["accounts"] == [], "the click reached the org A mailbox"
        assert rig["box"].sent == [] and rig["box"].drafts == []
        row = _row(p.admin_engine, ids["action"])
        assert row.status == "draft" and row.dispatch_ref is None
        assert row.dispatch_error == "No email account connected for this user."
    finally:
        _drop(p.admin_engine, owner, ids["meeting"])
