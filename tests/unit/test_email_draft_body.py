"""Task 6224 PR 2 — the open reads the body of an unsent draft.

``gateway/routes/email/draft_body.py`` holds the cause and the fix. With
``EMAIL_DRAFT_LIVE_BODY_ORGS`` on, the open (``transport/messages.py::
get_message``) reads a draft live at each open, with the body alone, and an
open that fetched HTML only stores a text made from that HTML.

R7 fences named here:

* ``draft-body-flag`` (:class:`TestTheFlag`). The reader fails closed and
  reads ``*``, a list and the bound tenant.
* ``draft-body-r8`` (:class:`TestTheOpenOnARealDatabase`, R8). The open of a
  draft with no body stores the text made from the HTML. A second open after
  an edit stores the new body. The files flag stays. The flag off keeps the
  open of before.

Run::

    export METORITE_SCRATCH_SLOT=17 && eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_email_draft_body.py -v -rs
"""
from __future__ import annotations

import json
import uuid
from datetime import datetime
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from acb_common import tenant_redis as tr
from acb_common.settings import get_settings
from acb_common.tenant_redis import TenantRedis
from fastapi import HTTPException
from gateway.routes.email import core, draft_body
from gateway.routes.email.transport import messages as m
from sqlalchemy import text

from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_email_html_hot_only import (
    HOT,
    _assert_non_priv,
    _bodies,
    _bound,
    _purge,
    _seed_account,
    _TextRedis,
    _user,
)

# ``promoted`` and ``app_engine`` are fixtures, used by name.
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

ORG = "22222222-2222-4222-8222-222222222222"
HTML = "<p>I will send the <b>bills</b> to you by Friday.</p><div>Regards</div>"


def _flag(monkeypatch: pytest.MonkeyPatch, value: str) -> None:
    monkeypatch.setattr(get_settings(), "email_draft_live_body_orgs", value,
                        raising=False)


@pytest.fixture(autouse=True)
def _clean(monkeypatch: pytest.MonkeyPatch):
    _flag(monkeypatch, "*")
    settings = get_settings()
    monkeypatch.setattr(settings, "email_html_from_provider", True, raising=False)
    monkeypatch.setattr(settings, "email_html_hot_only", True, raising=False)
    token = tr._ORGANIZATION_ID.set(None)
    try:
        yield
    finally:
        tr._ORGANIZATION_ID.reset(token)


# ── 1. The flag ─────────────────────────────────────────────────────────────


class TestTheFlag:

    def test_empty_is_off(self, monkeypatch) -> None:
        _flag(monkeypatch, "")
        assert draft_body.draft_live_body_on(ORG) is False

    def test_star_is_on(self) -> None:
        assert draft_body.draft_live_body_on(ORG) is True

    def test_a_list_holds_its_org_only(self, monkeypatch) -> None:
        _flag(monkeypatch, ORG)
        assert draft_body.draft_live_body_on(ORG) is True
        assert draft_body.draft_live_body_on(str(uuid.uuid4())) is False

    def test_a_list_with_no_tenant_is_off(self, monkeypatch) -> None:
        _flag(monkeypatch, ORG)
        assert draft_body.draft_live_body_on(None) is False

    def test_a_fault_is_off(self, monkeypatch) -> None:
        def _boom() -> Any:
            raise RuntimeError("no settings")
        monkeypatch.setattr("acb_common.get_settings", _boom)
        assert draft_body.draft_live_body_on(ORG) is False

    @pytest.mark.parametrize(("folder", "want"), [
        ("drafts", True), ("Drafts", True), ("draft", True),
        ("sent", False), ("inbox", False), (None, False), ("", False)])
    def test_is_draft(self, folder, want) -> None:
        assert draft_body.is_draft(folder) is want


# ── 2. R8: the open on a real database ──────────────────────────────────────


def _seed(admin, *, org: str, account: str, folder: str, received_at: datetime,
          body_text: str = "", body_html: str | None = None,
          has_attachments: bool = False) -> str:
    with admin.begin() as c:
        return str(c.execute(text(
            "INSERT INTO email_messages (account_id, provider_message_id, thread_id, "
            "folder, from_address, to_addresses, subject, body_text, body_html, "
            "snippet, has_attachments, received_at, organization_id) VALUES "
            "(CAST(:a AS uuid), :pm, :t, :fo, CAST(:f AS jsonb), '[]'::jsonb, "
            "'Cost sharing', :bt, :bh, 'I will send the bills to you by', :ha, :r, "
            "CAST(:o AS uuid)) RETURNING id"),
            {"a": account, "pm": f"pm-{uuid.uuid4().hex[:12]}",
             "t": f"t-{uuid.uuid4().hex[:8]}", "fo": folder,
             "f": json.dumps({"email": "me@contoso.test", "name": "Me"}),
             "bt": body_text, "bh": body_html, "ha": has_attachments,
             "r": received_at, "o": org}).scalar_one())


def _has_attachments(admin, message_id: str) -> bool:
    with admin.connect() as c:
        return bool(c.execute(text(
            "SELECT has_attachments FROM email_messages WHERE id = CAST(:m AS uuid)"),
            {"m": message_id}).scalar_one())


@pytest.fixture()
def world(promoted, app_engine, monkeypatch):  # noqa: F811
    """One Outlook mailbox of org B and a fake provider. The SQL is real and
    runs as ``acb_app_h3rls``. Torn down by deleting the mailbox."""
    _assert_non_priv(app_engine)
    p = promoted
    owner = f"o-{uuid.uuid4().hex[:8]}@draft-body.test"
    account = _seed_account(p.admin_engine, org=p.org_b, owner=owner)
    state: dict[str, Any] = {"html": HTML, "text": "", "full": 0, "body": 0}

    class _Provider:
        async def authenticate(self) -> bool:
            return True

        async def get_message(self, _pmid: str) -> Any:
            state["full"] += 1
            return SimpleNamespace(body_text=state["text"], body_html=state["html"],
                                   has_attachments=False, attachments=[])

        async def get_message_body(self, _pmid: str) -> Any:
            # Graph `$select=id,body`: no files, so the flag reads false.
            state["body"] += 1
            if state.get("error") is not None:
                raise state["error"]
            if state.get("before_answer") is not None:
                state["before_answer"]()
            return SimpleNamespace(body_text=state["text"], body_html=state["html"],
                                   has_attachments=False, attachments=[])

        def credentials_dirty(self) -> bool:
            return False

    for mod in (core, m):
        monkeypatch.setattr(mod, "_decrypt_credentials", lambda _blob: ({}, object()))
        monkeypatch.setattr(mod, "_instantiate_provider", lambda _n, _c: _Provider())
    monkeypatch.setattr(m, "get_tenant_redis",
                        lambda *, binary=False: TenantRedis(_TextRedis()))
    yield SimpleNamespace(
        admin=p.admin_engine, org=p.org_b, owner=owner, account=account,
        dsn=p.app_url.render_as_string(hide_password=False), state=state,
    )
    _purge(p.admin_engine, account)


async def _open(w, mid: str) -> Any:
    async with tenant_engine_scope(w.dsn):
        with _bound(w.org):
            return await m.get_message(mid, user=_user(w.owner, w.org),
                                       mark_read=False, trim=True)


@_DB_GATE
class TestTheOpenOnARealDatabase:

    async def test_a_draft_with_no_body_stores_the_text_of_its_html(self, world) -> None:
        mid = _seed(world.admin, org=world.org, account=world.account,
                    folder="drafts", received_at=HOT)
        msg = await _open(world, mid)
        assert "send the bills to you by Friday" in msg.body_text
        body_text, body_html = _bodies(world.admin, mid)
        assert "send the bills to you by Friday" in body_text
        assert body_html == HTML
        assert world.state["body"] == 1 and world.state["full"] == 0

    async def test_a_second_open_after_an_edit_reads_the_new_body(self, world) -> None:
        mid = _seed(world.admin, org=world.org, account=world.account,
                    folder="drafts", received_at=HOT)
        await _open(world, mid)
        world.state["html"] = "<p>Edited: the bills go out on Monday.</p>"
        msg = await _open(world, mid)
        assert "the bills go out on Monday" in msg.body_text
        assert "the bills go out on Monday" in _bodies(world.admin, mid)[0]
        assert world.state["body"] == 2

    @pytest.mark.parametrize("stale_body, want", [
        ("*", "Hi.  Call me"), ("", "P {margin-top:0;} Hi.\xa0 Call me")])
    async def test_the_stored_text_of_a_draft_holds_no_css(
        self, world, monkeypatch, stale_body, want
    ) -> None:
        """Task 6457: Outlook puts CSS in the head, and NBSP in the text. With
        ``EMAIL_DRAFT_STALE_BODY_ORGS`` off, the text is the one of main: only
        a send with that flag finds a signature in the other spacing."""
        monkeypatch.setattr(
            get_settings(), "email_draft_stale_body_orgs", stale_body, raising=False)
        mid = _seed(world.admin, org=world.org, account=world.account,
                    folder="drafts", received_at=HOT, body_text="old text")
        world.state["html"] = ("<html><head><style> P {margin-top:0;} </style></head><body>"
                               "<p>Hi.&nbsp; Call me</p>\r\n</body></html>")
        msg = await _open(world, mid)
        assert msg.body_text == _bodies(world.admin, mid)[0] == want

    async def test_the_live_read_keeps_the_files_flag(self, world) -> None:
        mid = _seed(world.admin, org=world.org, account=world.account,
                    folder="drafts", received_at=HOT, body_text="old text",
                    has_attachments=True)
        monkey_files: list[Any] = []

        async def _no_files(_db: Any, _mid: str) -> list[Any]:
            return monkey_files

        async def _hydrate(_mid: str, _owner: str) -> tuple[list[Any], bool]:
            return [], True

        m_fetch, m_hydrate = m._fetch_attachments, m._hydrate_attachments
        m._fetch_attachments, m._hydrate_attachments = _no_files, _hydrate
        try:
            msg = await _open(world, mid)
        finally:
            m._fetch_attachments, m._hydrate_attachments = m_fetch, m_hydrate
        assert msg.has_attachments is True
        assert _has_attachments(world.admin, mid) is True
        assert "send the bills" in _bodies(world.admin, mid)[0]

    async def test_a_mail_in_the_inbox_with_a_body_is_not_read_again(self, world) -> None:
        mid = _seed(world.admin, org=world.org, account=world.account,
                    folder="inbox", received_at=HOT, body_text="stored body")
        msg = await _open(world, mid)
        assert msg.body_text == "stored body"
        assert world.state["body"] == 0 and world.state["full"] == 0

    async def test_the_flag_off_keeps_the_open_of_before(self, world, monkeypatch) -> None:
        _flag(monkeypatch, "")
        stale = _seed(world.admin, org=world.org, account=world.account,
                      folder="drafts", received_at=HOT, body_text="stale text")
        msg = await _open(world, stale)
        assert msg.body_text == "stale text"
        assert world.state["body"] == 0 and world.state["full"] == 0
        empty = _seed(world.admin, org=world.org, account=world.account,
                      folder="drafts", received_at=HOT)
        await _open(world, empty)
        assert world.state["full"] == 1, "off: the full read of before"
        assert _bodies(world.admin, empty) == ("", HTML), (
            "off: a hot HTML-only open stores no text, as before")

    # Review round 1.

    async def test_a_save_during_the_read_is_not_overwritten(self, world) -> None:
        mid = _seed(world.admin, org=world.org, account=world.account,
                    folder="drafts", received_at=HOT, body_text="v0")

        def _save_v2() -> None:
            with world.admin.begin() as c:
                c.execute(text("UPDATE email_messages SET body_text = 'v2 saved' "
                               "WHERE id = CAST(:m AS uuid)"), {"m": mid})

        world.state["before_answer"] = _save_v2
        await _open(world, mid)
        assert _bodies(world.admin, mid)[0] == "v2 saved", (
            "the open wrote an older provider body over a newer save")

    async def test_a_provider_404_shows_the_stored_body(self, world) -> None:
        mid = _seed(world.admin, org=world.org, account=world.account,
                    folder="drafts", received_at=HOT, body_text="stored draft")
        req = httpx.Request("GET", "https://graph.test/me/messages/x")
        world.state["error"] = httpx.HTTPStatusError(
            "gone", request=req, response=httpx.Response(404, request=req))
        msg = await _open(world, mid)
        assert msg.body_text == "stored draft"
        assert _bodies(world.admin, mid)[0] == "stored draft"

    async def test_a_lookup_refusal_still_opens_a_draft_with_a_body(
        self, world, monkeypatch,
    ) -> None:
        """A `read` grant on a shared mailbox passes the open and fails the
        `manage` lookup of the provider. The draft still opens."""
        async def _refuse(*_a: Any, **_k: Any) -> Any:
            raise HTTPException(status_code=404, detail="Message not found")

        monkeypatch.setattr(m, "_provider_for_message", _refuse)
        mid = _seed(world.admin, org=world.org, account=world.account,
                    folder="drafts", received_at=HOT, body_text="stored draft")
        msg = await _open(world, mid)
        assert msg.body_text == "stored draft"
        empty = _seed(world.admin, org=world.org, account=world.account,
                      folder="drafts", received_at=HOT)
        with pytest.raises(HTTPException):
            await _open(world, empty)

    async def test_a_checked_mailbox_keeps_its_stored_draft(self, world, monkeypatch) -> None:
        real = m._provider_for_message

        async def _checked(*a: Any, **k: Any) -> Any:
            found = await real(*a, **k)
            found[0].READS_CHECK_STORED_MAIL = True
            return found

        monkeypatch.setattr(m, "_provider_for_message", _checked)
        mid = _seed(world.admin, org=world.org, account=world.account,
                    folder="drafts", received_at=HOT, body_text="stored draft")
        msg = await _open(world, mid)
        assert msg.body_text == "stored draft"
        assert world.state["body"] == 0 and world.state["full"] == 0
