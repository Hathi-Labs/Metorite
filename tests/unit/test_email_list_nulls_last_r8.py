"""DIG-3 (Metorite task 5254, incident 5248), R8: a mail with no date comes
LAST in the mail list, on a REAL Postgres.

Empty Outlook rows had a NULL ``received_at``. A plain ``ORDER BY
received_at DESC`` puts NULL first, so those rows took the top of each
folder. The list reads now order ``received_at DESC NULLS LAST``.

The seed: one mailbox in org B with three inbox mails. One is 5 minutes old,
one is 60 minutes old, and one has a NULL ``received_at``. Each read runs as
the NOSUPERUSER NOBYPASSRLS app role of the promoted catalog
(``test_h3_rls_promotion_rehearsal``), with org B bound.

* ``list_messages``: the newest order, the collapsed (conversation) order
  and the importance order each end on the mail with no date.
* ``search_messages`` with filters only ends on it too.
* The contact card lists it last among the recent mails of the sender.
* The plan: with ``enable_seqscan`` off, the list read of one mailbox scans
  ``idx_email_messages_received_nl`` (migration 628) and needs no Sort.

R7: take ``NULLS LAST`` out of ``list_messages`` and the first test fails.
Drop the index of migration 628 and the plan test fails.

⚠️ It SKIPS without ``TENANT_LADDER_DATABASE_URL``, and a skip is not a pass::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_email_list_nulls_last_r8.py -v -rs
"""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_auth.roles import UserContext, UserRole
from gateway.routes.email.transport import contacts as contacts_mod
from gateway.routes.email.transport import messages as messages_mod
from gateway.routes.email.transport import search as search_mod
from sqlalchemy import text

# Fixtures are used by name, so the import is load-bearing.
from tests.unit.test_email_keep_separate import (  # noqa: F401
    _DB_GATE,
    _LIST_OFF,
    _SEARCH_OFF,
    _account,
    _as_member,
    _assert_non_priv,
    _purge,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

TAG = uuid.uuid4().hex[:8]
OWNER = f"dig3-owner-{TAG}@dig3.test"
SENDER = f"sender-{TAG}@dig3.test"


def _insert(admin, *, org: str, account_id: str, subject: str,
            received_at: datetime | None) -> str:
    with admin.begin() as c:
        return str(c.execute(text(
            "INSERT INTO email_messages (account_id, provider_message_id, "
            "thread_id, folder, from_address, to_addresses, subject, body_text, "
            "received_at, is_read, organization_id) VALUES (CAST(:a AS uuid), "
            ":p, :t, 'inbox', CAST(:frm AS jsonb), '[]'::jsonb, :s, 'b', :r, "
            "false, CAST(:o AS uuid)) RETURNING id"),
            {"a": account_id, "p": f"pm-{uuid.uuid4().hex[:10]}",
             "t": f"t-{uuid.uuid4().hex[:8]}",
             "frm": json.dumps({"name": "N", "email": SENDER}),
             "s": subject, "r": received_at, "o": org}).scalar_one())


@pytest.fixture(scope="module")
def seeded(promoted):  # noqa: F811
    p = promoted
    box = _account(p.admin_engine, org=p.org_b, owner=OWNER)
    now = datetime.now(UTC)
    ids = {
        "new": _insert(p.admin_engine, org=p.org_b, account_id=box,
                       subject="new", received_at=now - timedelta(minutes=5)),
        "nodate": _insert(p.admin_engine, org=p.org_b, account_id=box,
                          subject="nodate", received_at=None),
        "old": _insert(p.admin_engine, org=p.org_b, account_id=box,
                       subject="old", received_at=now - timedelta(minutes=60)),
    }
    yield {"box": box, **ids}
    _purge(p.admin_engine, OWNER)


def _me(p) -> UserContext:
    return UserContext(email=OWNER, role=UserRole.EMPLOYEE, organization_id=p.org_b)


def _order(out: dict[str, Any]) -> list[str]:
    return [str(e["id"]) for e in out["emails"]]


class TestTheMailWithNoDateComesLast:
    async def test_the_list_orders_ends_on_the_mail_with_no_date(
        self, promoted, app_engine, seeded,  # noqa: F811
    ):
        _assert_non_priv(app_engine)
        p, s = promoted, seeded
        want = [s["new"], s["old"], s["nodate"]]
        base = {**_LIST_OFF, "account_id": s["box"]}
        async with _as_member(p, p.org_b):
            newest = await messages_mod.list_messages(user=_me(p), **base)
            collapsed = await messages_mod.list_messages(
                user=_me(p), **{**base, "collapse": True})
            by_importance = await messages_mod.list_messages(
                user=_me(p), **{**base, "sort": "importance"})
        assert _order(newest) == want
        assert _order(collapsed) == want
        assert _order(by_importance) == want
        last = newest["emails"][-1]
        assert last["received_at"] is None

    async def test_the_filter_search_ends_on_the_mail_with_no_date(
        self, promoted, app_engine, seeded,  # noqa: F811
    ):
        p, s = promoted, seeded
        async with _as_member(p, p.org_b):
            found = await search_mod.search_messages(
                user=_me(p), **{**_SEARCH_OFF, "account_id": s["box"]})
        assert _order(found) == [s["new"], s["old"], s["nodate"]]

    async def test_the_contact_card_lists_it_last(
        self, promoted, app_engine, seeded,  # noqa: F811
    ):
        p, s = promoted, seeded
        async with _as_member(p, p.org_b):
            card = await contacts_mod.contact_card(
                email=SENDER, account_id=s["box"], limit=10, name=None,
                user=_me(p))
        recent = [str(r.id) for r in card.recent]
        assert recent == [s["new"], s["old"], s["nodate"]]


class TestThePlan:
    def test_the_list_read_scans_the_nulls_last_index(
        self, promoted, app_engine, seeded,  # noqa: F811
    ):
        """The read of one mailbox, in the shape of ``list_messages``."""
        _assert_non_priv(app_engine)
        p, s = promoted, seeded
        with app_engine.begin() as c:
            c.execute(text("SELECT set_config('app.tenant_id', :o, true)"),
                      {"o": p.org_b})
            c.execute(text("SET LOCAL enable_seqscan = off"))
            plan = "\n".join(r[0] for r in c.execute(text(
                "EXPLAIN SELECT em.id FROM email_messages em"
                " JOIN email_accounts ea ON em.account_id = ea.id"
                " WHERE em.account_id = CAST(:a AS uuid)"
                " AND LOWER(em.folder) = LOWER('INBOX')"
                " ORDER BY em.received_at DESC NULLS LAST, em.id DESC"
                " LIMIT 50"), {"a": s["box"]}))
        assert "idx_email_messages_received_nl" in plan, plan
        assert "Sort" not in plan, plan
