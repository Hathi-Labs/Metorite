"""EM-T4a-4 slice 4e (task 599): an unsubscribe, the filters of a sender and the
Rules screen hold no database session at the mail provider or at the site of the
sender (``email_app_master_plan.md`` §10.4.6).

A real database (R8): it needs ``TENANT_LADDER_DATABASE_URL``, and a skip is not
a pass. Every name and address is made up.

Mutations (R7). Each one turns the named tests red:

* Put a ``signed_in_provider`` block, or the web request, inside the session
  above it: ``no_session``.
* Drop the ``delete_filter`` of ``_create_block_filter``: ``with_no_place``.
* Drop ``status <> 'APPROVED'``: ``with_no_place[approved]``.
* Drop ``auto_archive_filter_id = :fid`` from the clear: ``a_newer_filter``.
* Drop a ``once_more``: ``one_busy_moment``.

Run: ``uv run pytest tests/unit/test_email_sender_filter_no_session_r8.py -q``
"""
from __future__ import annotations

from contextlib import asynccontextmanager
from typing import Any

import pytest

pytest.importorskip("asyncpg")

import httpx
from acb_common.db import tenant_session
from email_ingestion.providers.base import ProviderSignInUnchecked
from fastapi import BackgroundTasks, HTTPException
from gateway.routes.email.automation import rules, senders
from sqlalchemy import text
from sqlalchemy.exc import TimeoutError as PoolTimeout
from structlog.testing import capture_logs

from tests.unit import _miq_mail_files as h
from tests.unit.test_email_attachment_no_session_r8 import (  # noqa: F401
    _idle,
    _token,
    box,
    post,
)
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

NEWS = "news@shop.example"
WEB, MAILTO = "https://shop.example/out", "mailto:leave@shop.example?subject=Stop"
DOWN = httpx.ConnectError("the provider is down")


class _Box:
    """The mail provider, and the site of the sender. Each step fails when a
    session is open."""

    def __init__(self, w: Any) -> None:
        self.w, self.steps, self.sent = w, [], []
        self.signs_in: Any = True
        self.made: Any = "f-1"
        self.errors: dict[str, Exception] = {}
        #: What to do while the provider holds a step.
        self.during: dict[str, Any] = {}

    def _step(self, name: str) -> None:
        _idle(self.w, name)
        self.steps.append(name)
        if name in self.during:
            self.during[name]()
        if name in self.errors:
            raise self.errors[name]

    async def authenticate(self) -> bool:
        self._step("sign-in")
        if isinstance(self.signs_in, Exception):
            raise self.signs_in
        return self.signs_in

    async def create_filter(self, **kw: Any) -> Any:
        self._step("create")
        assert (kw["from_email"], kw["archive"]) == (NEWS, True)
        return self.made

    async def delete_filter(self, fid: str) -> None:
        self._step(f"delete {fid}")

    async def list_filters(self) -> list[dict[str, Any]]:
        self._step("list")
        return [{"id": "f-1", "name": "Ours"}, {"id": "f-2", "name": "Mine"}]

    async def send_message(self, **kw: Any) -> str:
        self._step("send")
        self.sent.append(kw)
        return "sent-1"

    async def web(self, url: str) -> tuple[bool, str]:
        self._step("web")
        self.sent.append(url)
        return True, "one-click-post"

    async def close_open_connection(self) -> None:
        return None

    def credentials_dirty(self) -> bool:
        return self.w.mail.credentials_dirty()

    def export_credentials(self) -> dict[str, str]:
        return self.w.mail.export_credentials()


@pytest.fixture
def sender(post, monkeypatch):  # noqa: F811 — the fixture of slice 3
    """A mailbox with one blocked sender and one inbox mail of that sender."""
    w = post
    w.patch, w.sender, w.faults = monkeypatch, _Box(w), []
    for module in (senders, rules):
        real = module._tenant_session

        @asynccontextmanager
        async def _counted(*a: Any, _real: Any = real, **kw: Any):
            if w.faults:
                raise w.faults.pop(0)
            async with _real(*a, **kw) as db:
                w.mail.open_sessions += 1
                try:
                    yield db
                finally:
                    w.mail.open_sessions -= 1

        monkeypatch.setattr(module, "_tenant_session", _counted)
    monkeypatch.setattr(senders, "_http_unsubscribe", lambda url: w.sender.web(url))
    w.news = h.mail(w.p, w.org, w.aid, folder="inbox")
    h.seed(w.p, "UPDATE email_messages SET from_address = CAST(:f AS jsonb) "
           "WHERE id = CAST(:m AS uuid)", f=f'{{"email": "{NEWS}"}}', m=w.news)
    h.seed(w.p, "INSERT INTO email_newsletters (account_id, email, status, organization_id) "
           "VALUES (CAST(:a AS uuid), :e, 'AUTO_ARCHIVED', CAST(:o AS uuid))",
           a=w.aid, e=NEWS, o=w.org)
    return w


def _set(w: Any, **cols: Any) -> None:
    names = ", ".join(f"{c} = :{c}" for c in cols)
    h.seed(w.p, f"UPDATE email_newsletters SET {names} "
           "WHERE account_id = CAST(:a AS uuid)", a=w.aid, **cols)


def _news(w: Any) -> Any:
    """``(status, filter id)`` of the sender, or None."""
    found = h.rows(w.p, "SELECT status, auto_archive_filter_id FROM email_newsletters "
                   "WHERE account_id = CAST(:a AS uuid)", a=w.aid)
    return tuple(found[0]) if found else None


def _folder(w: Any) -> str:
    return h.rows(w.p, "SELECT folder FROM email_messages WHERE id = CAST(:m AS uuid)",
                  m=w.news)[0][0]


async def _leave(w: Any, link: str | None, **by: Any) -> Any:
    w.background = BackgroundTasks()
    return await senders.unsubscribe_sender(
        senders.UnsubscribeRequest(account_id=w.aid, email=NEWS, unsubscribe_link=link),
        w.background, user=h.user(by.get("who") or w.owner, by.get("org") or w.org))


async def _mailto(w: Any, **by: Any) -> Any:
    return await _leave(w, MAILTO, **by)


async def _web(w: Any, **by: Any) -> Any:
    return await _leave(w, WEB, **by)


async def _policies(w: Any, **by: Any) -> Any:
    return await rules.rule_policies(
        account_id=w.aid, user=h.user(by.get("who") or w.owner, by.get("org") or w.org))


async def _create(w: Any) -> Any:
    return await senders._create_block_filter(w.aid, NEWS)


async def _remove(w: Any) -> Any:
    return await senders._remove_block_filter(w.aid, NEWS)


#: name → (the call, the steps outside Metorite in order).
ACTS = {
    "mailto": (_mailto, ["sign-in", "send"]),
    "web": (_web, ["web"]),
    "create": (_create, ["sign-in", "create"]),
    "remove": (_remove, ["sign-in", "delete f-0"]),
    "policies": (_policies, ["sign-in", "list"]),
}


async def _run(w: Any, name: str, **by: Any) -> Any:
    async with h.as_app(w.p, by.get("org") or w.org):
        return await ACTS[name][0](w, **by)


def _jobs(w: Any) -> list[str]:
    return [t.func.__name__ for t in w.background.tasks]


# ── 1: no session, and the token ────────────────────────────────────────────


@pytest.mark.parametrize("name", ACTS)
async def test_r8_no_session_is_open_at_the_provider(sender, name) -> None:
    sender.mail.dirty = True
    if name in ("remove", "policies"):
        _set(sender, auto_archive_filter_id="f-0" if name == "remove" else "f-1")
    got = await _run(sender, name)
    assert sender.sender.steps == ACTS[name][1] and sender.mail.open_sessions == 0
    assert ("rotated" in _token(sender)) is (name != "web")
    if name in ("mailto", "web"):
        assert got == {"ok": True, "detail": "mailto" if name == "mailto" else "one-click-post",
                       "method": "mailto" if name == "mailto" else "one-click",
                       "status": "UNSUBSCRIBED", "archived": 1,
                       "unsubscribe_link": MAILTO if name == "mailto" else WEB}
        assert _news(sender) == ("UNSUBSCRIBED", None) and _folder(sender) == "archive"
        assert _jobs(sender) == ["_bulk_reconcile_provider"]
    elif name == "policies":
        assert got == {
            "cold_email_blocker": "OFF", "dispositions": {"AUTO_ARCHIVED": 1},
            "filters_active": 1, "provider_rules_supported": True,
            "provider_rules": [{"id": "f-1", "name": "Ours", "managed": True},
                               {"id": "f-2", "name": "Mine", "managed": False}]}
    else:
        assert _news(sender) == ("AUTO_ARCHIVED", "f-1" if name == "create" else None)


async def test_r8_the_row_keeps_the_name_and_the_link(sender) -> None:
    async with h.as_app(sender.p, sender.org):
        await senders.unsubscribe_sender(senders.UnsubscribeRequest(
            account_id=sender.aid, email=NEWS, name="Shop news", unsubscribe_link=MAILTO),
            BackgroundTasks(), user=h.user(sender.owner, sender.org))
    assert [tuple(r) for r in h.rows(
        sender.p, "SELECT name, unsubscribe_link FROM email_newsletters "
        "WHERE account_id = CAST(:a AS uuid)", a=sender.aid)] == [("Shop news", MAILTO)]


async def test_r8_the_rules_screen_names_the_cold_email_mode(sender) -> None:
    h.seed(sender.p, "INSERT INTO email_assistant_settings (account_id, cold_email_blocker, "
           "organization_id) VALUES (CAST(:a AS uuid), 'LABEL', CAST(:o AS uuid)) "
           "ON CONFLICT (account_id) DO UPDATE SET cold_email_blocker = 'LABEL'",
           a=sender.aid, o=sender.org)
    assert (await _run(sender, "policies"))["cold_email_blocker"] == "LABEL"


async def test_r8_the_mail_goes_to_the_address_of_the_link(sender) -> None:
    await _run(sender, "mailto")
    assert sender.sender.sent == [{"to": ["leave@shop.example"], "subject": "Stop",
                                   "body_text": "Please unsubscribe me from this list."}]


@pytest.mark.parametrize("name", ACTS)
async def test_r8_the_fence_can_fail(sender, name) -> None:
    """The companion: with a session of the caller open, no act is done."""
    _set(sender, auto_archive_filter_id="f-0")
    said = ""
    async with h.as_app(sender.p, sender.org), tenant_session() as db:
        await db.execute(text("SELECT 1"))
        with capture_logs() as logs:
            try:
                await ACTS[name][0](sender)
            except AssertionError as exc:
                said = str(exc)
    # The jobs and the Rules screen catch the error and log it.
    assert "connections are out across the" in said or any(
        "connections are out across the" in str(e.get("error")) for e in logs)
    assert sender.sender.steps == [] and sender.sender.sent == []


# ── 2: a mailbox that does not sign in, and a provider that fails ───────────


@pytest.mark.parametrize("answer", [
    False, ProviderSignInUnchecked("microsoft", "token", "no answer")],
    ids=["refused", "unchecked"])
@pytest.mark.parametrize("name", [n for n in ACTS if n != "web"])
async def test_r8_no_sign_in_goes_on_as_before(sender, name, answer) -> None:
    """The unsubscribe becomes a block, the clear still runs, and the Rules
    screen shows the rules of Metorite."""
    sender.sender.signs_in, sender.mail.dirty = answer, True
    _set(sender, auto_archive_filter_id="f-0")
    with capture_logs() as logs:
        got = await _run(sender, name)
    assert not [e for e in logs if e["event"].endswith("_failed")]
    assert sender.sender.steps == ["sign-in"] and "rotated" in _token(sender)
    if name == "mailto":
        assert (got["ok"], got["method"], got["detail"], got["status"]) == (
            False, "blocked", "auth-failed", "AUTO_ARCHIVED")
        assert _jobs(sender) == ["_bulk_reconcile_provider", "_create_block_filter"]
    elif name == "policies":
        assert (got["provider_rules"], got["provider_rules_supported"]) == ([], False)
        assert got["dispositions"] == {"AUTO_ARCHIVED": 1}
    assert _news(sender) == ("AUTO_ARCHIVED", None if name == "remove" else "f-0")


@pytest.mark.parametrize("name,step", [
    ("mailto", "send"), ("create", "create"), ("remove", "delete f-0"), ("policies", "list")])
async def test_r8_a_fault_at_the_provider(sender, name, step) -> None:
    """A failed delete keeps the id, so that the filter is not forgotten."""
    sender.sender.errors[step], sender.mail.dirty = DOWN, True
    _set(sender, auto_archive_filter_id="f-0")
    got = await _run(sender, name)
    assert sender.sender.steps == ["sign-in", step] and "rotated" in _token(sender)
    assert _news(sender) == ("AUTO_ARCHIVED", "f-0")
    if name == "mailto":
        assert (got["ok"], got["status"], got["detail"]) == (False, "AUTO_ARCHIVED", str(DOWN))
    elif name == "policies":
        assert (got["provider_rules"], got["provider_rules_supported"]) == ([], False)


async def test_r8_a_provider_with_no_filters_writes_nothing(sender) -> None:
    sender.sender.made = None
    await _run(sender, "create")
    assert sender.sender.steps == ["sign-in", "create"]
    assert _news(sender) == ("AUTO_ARCHIVED", None)


# ── 3: what happens while the provider answers ──────────────────────────────


@pytest.mark.parametrize("why", ["approved", "gone", "busy", "fault"])
async def test_r8_a_filter_with_no_place_goes_again(sender, why) -> None:
    """A filter that no row names would hide the mail of the sender for ever."""
    def _during() -> None:
        if why == "approved":
            _set(sender, status="APPROVED")
        elif why == "gone":
            h.seed(sender.p, "DELETE FROM email_newsletters WHERE account_id = "
                   "CAST(:a AS uuid) RETURNING id", a=sender.aid)
        else:
            sender.faults += ([PoolTimeout(), PoolTimeout()] if why == "busy"
                              else [ValueError("a fault of the code")])

    sender.sender.during["create"] = _during
    await _run(sender, "create")
    assert sender.sender.steps == ["sign-in", "create", "delete f-1"]
    assert _news(sender) == {"approved": ("APPROVED", None), "gone": None}.get(
        why, ("AUTO_ARCHIVED", None))


async def test_r8_a_filter_that_does_not_go_again_is_in_the_log(sender) -> None:
    """No row names it, so the log is the one place with its id."""
    sender.sender.during["create"] = lambda: _set(sender, status="APPROVED")
    sender.sender.errors["delete f-1"], sender.mail.dirty = DOWN, True
    with capture_logs() as logs:
        await _run(sender, "create")
    [left] = [e for e in logs if e["event"] == "email.block_filter_left"]
    assert (left["filter_id"], left["error"]) == ("f-1", "ConnectError")
    assert "rotated" in _token(sender)


async def test_r8_a_newer_filter_of_the_sender_stays(sender) -> None:
    _set(sender, auto_archive_filter_id="f-0")
    sender.sender.during["delete f-0"] = lambda: _set(sender, auto_archive_filter_id="f-9")
    await _run(sender, "remove")
    assert _news(sender) == ("AUTO_ARCHIVED", "f-9")


@pytest.mark.parametrize("name", ["mailto", "web", "create", "remove"])
async def test_r8_one_busy_moment_loses_no_record(sender, name) -> None:
    """The act is done once, and its record lands at the second try."""
    _set(sender, auto_archive_filter_id="f-0")
    act = ACTS[name][1][-1]
    sender.sender.during[act] = lambda: sender.faults.append(PoolTimeout())
    await _run(sender, name)
    assert sender.sender.steps == ACTS[name][1] and sender.faults == []
    if name in ("mailto", "web"):
        assert _news(sender)[0] == "UNSUBSCRIBED"
        assert _jobs(sender) == ["_bulk_reconcile_provider"]
    else:
        assert _news(sender)[1] == ("f-1" if name == "create" else None)


# ── 4: who may do it ────────────────────────────────────────────────────────


@pytest.mark.parametrize("by", ["member", "organization"])
@pytest.mark.parametrize("name", ["mailto", "web", "policies"])
async def test_r8_a_foreign_mailbox_is_404_with_no_act(sender, name, by) -> None:
    who = {"who": f"noah{h.SUFFIX}"} if by == "member" else {"org": sender.p.org_b}
    with pytest.raises(HTTPException) as err:
        await _run(sender, name, **who)
    assert err.value.status_code == 404
    assert sender.sender.steps == [] and _news(sender) == ("AUTO_ARCHIVED", None)


async def test_r8_a_mailbox_that_does_not_load(sender) -> None:
    """The Rules screen still shows its own part. No filter job does a thing."""
    async def _gone(*_a: Any, **_k: Any) -> Any:
        raise HTTPException(status_code=404, detail="Account not found")

    _set(sender, auto_archive_filter_id="f-0")
    sender.patch.setattr(rules, "_provider_for_account", _gone)
    sender.patch.setattr(senders, "_provider_for_account_any", _gone)
    got = await _run(sender, "policies")
    assert (got["filters_active"], got["provider_rules_supported"]) == (1, False)
    await _run(sender, "create")
    await _run(sender, "remove")
    assert sender.sender.steps == [] and _news(sender) == ("AUTO_ARCHIVED", "f-0")
