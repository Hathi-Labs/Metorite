"""WN-4, R8: the link of a Reach message opens its item, for its member only,
on a REAL Postgres (``proactive_reach.md`` §9.4).

The real route runs behind FastAPI, with the real providers of My Day and the
real ``outbox.plan``. It connects as the NON-privileged role with RLS forced,
on the whole ladder, with two organizations.

Mutations, each red here (commit first, restore with git after):

* in ``outbox._SIGNAL_OF_KEY_SQL`` drop the member predicate:
  ``test_the_lookup_reads_the_messages_of_the_member_only``;
* in ``open_item._task_href`` answer with no ``load_visible_task``:
  ``test_a_lost_grant_opens_nothing``;
* in ``requests._HREF_OF_SQL`` drop the member predicate:
  ``test_a_request_opens_its_own_link``.

⚠️ It SKIPS without ``TENANT_LADDER_DATABASE_URL``, and a skip is not a pass.
"""
from __future__ import annotations

import uuid

import pytest

pytest.importorskip("sqlalchemy")

import httpx
from acb_auth import UserContext, UserRole, build_access, get_current_user
from acb_common import get_settings
from fastapi import FastAPI
from gateway.reach import outbox, requests
from gateway.reach.item_link import item_key
from gateway.routes.shell import feed, item_chat, needs, open_item, state
from sqlalchemy import text

from tests.unit._reach_members import move_member
from tests.unit.test_chat_sessions_is_brief_r8 import graph_as_app, world  # noqa: F401
from tests.unit.test_shell_needs_r8 import (  # noqa: F401
    _DB_GATE,
    ME,
    OTHER,
    TAG,
    _as_member,
    _one_instant,
    app_engine,
    promoted,
    queue,
    seeded,
)

pytestmark = _DB_GATE

FEATURES = ("feature:chat", "feature:projects", "feature:tasks", "feature:email")
ADMIN = (*FEATURES, "feature:approvals", needs.ADMIN_PERMISSION)


@pytest.fixture
def on(promoted, seeded, monkeypatch):  # noqa: F811
    """Reach is on for both organizations, and the item chat is off."""
    s = get_settings()
    monkeypatch.setattr(s, "reach_enabled", True)
    monkeypatch.setattr(s, "reach_orgs", f"{promoted.org_a},{promoted.org_b}")
    monkeypatch.setattr(s, "item_chat_orgs", "")
    for mod, name in ((needs, "PROVIDER_TIMEOUT_S"), (needs, "TOTAL_BUDGET_S"),
                      (needs, "MAILBOX_TIMEOUT_S"), (feed, "FEED_PROVIDER_TIMEOUT_S"),
                      (feed, "FEED_BUDGET_S"), (feed, "FEED_TOTAL_S"),
                      (state, "STATE_TIMEOUT_S")):
        monkeypatch.setattr(mod, name, 60.0)
    return promoted


async def _sent(p, signal_id: str, *, member: str = ME, org: str | None = None) -> str:
    """Plan one message that names the item, as the loop does. The key."""
    org = org or p.org_b
    async with _as_member(p, org):
        row = await outbox.plan(org, member, kind="interrupt", signal_ids=[signal_id],
                                key=uuid.uuid4().hex, body="x", local_date=needs._now().date())
    assert row is not None
    return item_key(signal_id)


async def _open(p, key: str, *, member: str = ME, org: str | None = None, features=FEATURES):
    org = org or p.org_b
    user = UserContext(email=member, role=UserRole.EMPLOYEE, organization_id=org,
                       access=build_access(list(features), roles=["member"]))
    app = FastAPI()
    app.include_router(open_item.router)
    app.dependency_overrides[get_current_user] = lambda: user
    async with (_as_member(p, org),
                httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                  base_url="http://t") as http):
        return await http.post("/shell/feed/open-item", json={"item": key})


async def test_an_email_a_task_and_an_approval_open_at_the_item(on, seeded, queue):  # noqa: F811
    for signal_id, part in (
        (f"tasks:{seeded['overdue']}", seeded["overdue"]),
        (f"email:{seeded['mine']}:th-mine-{TAG}", seeded["mail_mine"]),
        (f"approvals:{queue['mine']}", queue["mine"]),
    ):
        got = await _open(on, await _sent(on, signal_id), features=ADMIN)
        assert got.status_code == 200, (signal_id, got.text)
        assert part in got.json()["href"], (signal_id, got.json())
        assert got.json()["href"].startswith("/")


async def test_a_key_opens_for_its_own_member_only(on, seeded):  # noqa: F811
    sid = f"tasks:{seeded['overdue']}"
    key = await _sent(on, sid)
    assert (await _open(on, key)).status_code == 200
    wrong = await _open(on, item_key("tasks:never-sent"))
    # Another member of the company, then the same address in another company.
    for got in (await _open(on, key, member=OTHER), await _open(on, key, org=on.org_a), wrong):
        assert (got.status_code, got.json()) == (404, {"detail": item_chat.GONE})
    # The item of the OTHER company, planned there for this same address.
    move_member(on, ME, on.org_a)  # the address is in one company at a time
    far = f"tasks:{seeded['elsewhere']}"
    try:
        key = await _sent(on, far, org=on.org_a)
    finally:
        move_member(on, ME, on.org_b)
    assert (await _open(on, key)).status_code == 404


async def test_the_lookup_reads_the_messages_of_the_member_only(on, seeded):  # noqa: F811
    """The next read hides an item of another member, so test the lookup alone."""
    sid = f"tasks:{seeded['overdue']}"
    key = await _sent(on, sid)
    async with _as_member(on, on.org_b):
        assert await outbox.signal_of_key(on.org_b, ME, key) == sid
        assert await outbox.signal_of_key(on.org_b, OTHER, key) is None


async def test_a_lost_grant_opens_nothing(on, seeded):  # noqa: F811
    key = await _sent(on, f"tasks:{seeded['their_private']}")
    got = await _open(on, key)
    assert got.status_code == 404, got.text
    assert "href" not in got.json()


@pytest.mark.parametrize("chat", [False, True])
async def test_a_task_opens_after_its_card_ended(on, seeded, monkeypatch, chat,  # noqa: F811
                                                 graph_as_app):  # noqa: F811
    """A block started, or the member read the mention: no card, an open task."""
    async def no_card(user, signal_id, now):
        return feed.ItemRead(None, False, False)

    monkeypatch.setattr(feed, "read_item", no_card)
    if chat:
        monkeypatch.setattr(get_settings(), "item_chat_orgs", on.org_b)
    task = seeded["later"]
    key = await _sent(on, f"tasks:{task}")
    got = await _open(on, key)
    assert (got.status_code, got.json().get("href")) == (200, needs.task_href(task))
    # No Projects, no task. A private task of another member stays hidden.
    assert (await _open(on, key, features=("feature:chat", "feature:email"))).status_code == 404
    hidden = await _open(on, await _sent(on, f"tasks:{seeded['their_private']}"))
    assert (hidden.status_code, hidden.json()) == (404, {"detail": item_chat.GONE})


async def test_a_real_task_with_no_card_opens(on, seeded):  # noqa: F811
    """The real feed gives no card for this task, and the link still opens it."""
    sid = f"tasks:{seeded['later']}"
    async with _as_member(on, on.org_b):
        user = UserContext(email=ME, role=UserRole.EMPLOYEE, organization_id=on.org_b,
                           access=build_access(list(FEATURES), roles=["member"]))
        assert (await feed.read_item(user, sid, needs._now())).card is None
    got = await _open(on, await _sent(on, sid))
    assert (got.status_code, got.json()["href"]) == (200, needs.task_href(seeded["later"]))


async def test_an_old_message_opens_nothing(on, seeded):  # noqa: F811
    sid = f"tasks:{seeded['today']}"
    key = await _sent(on, sid)
    with on.admin_engine.begin() as c:
        c.execute(text("UPDATE reach_outbox SET created_at = now() - interval '31 days' "
                       "WHERE :s = ANY(signal_ids)"), {"s": sid})
    assert (await _open(on, key)).status_code == 404


async def test_a_batch_card_opens_my_day(on):
    got = await _open(on, await _sent(on, "questions:mine"))
    assert (got.status_code, got.json()["href"]) == (200, "/")


async def test_a_request_opens_its_own_link(on):
    async with _as_member(on, on.org_b):
        rid = await requests.tell_me(on.org_b, ME, source="chat", title="Call the bank",
                                     requested_by=ME, href="/email?email=m1&account=a1")
    sid = f"request:{rid}"
    got = await _open(on, await _sent(on, sid))
    assert (got.status_code, got.json()["href"]) == (200, "/email?email=m1&account=a1")
    # A message to another member never opens the request of this one.
    got = await _open(on, await _sent(on, sid, member=OTHER), member=OTHER)
    assert got.status_code == 404, got.text


async def test_with_the_item_chat_on_the_link_opens_the_chat(on, seeded,  # noqa: F811
                                                             graph_as_app,  # noqa: F811
                                                             monkeypatch):
    monkeypatch.setattr(get_settings(), "item_chat_orgs", on.org_b)
    key = await _sent(on, f"tasks:{seeded['overdue']}")
    first, again = await _open(on, key), await _open(on, key)
    assert first.status_code == 200, first.text
    chat = first.json()["session_id"]
    assert chat and again.json()["session_id"] == chat
    assert first.json()["href"] == f"/chat?do=open-chat&fill.session={chat}"
    # A member with no Chat still lands on the task.
    got = await _open(on, key, features=FEATURES[1:])
    assert (got.status_code, got.json()["session_id"]) == (200, None)
    assert seeded["overdue"] in got.json()["href"]


async def test_a_source_that_fails_is_not_a_closed_item(on, seeded, monkeypatch):  # noqa: F811
    async def unread(user, signal_id, now):
        return feed.ItemRead(None, True, False)

    monkeypatch.setattr(feed, "read_item", unread)
    got = await _open(on, await _sent(on, f"email:{seeded['mine']}:th-mine-{TAG}"))
    assert got.status_code == 503, got.text
