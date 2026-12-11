"""Task 6040: the sync gives old IMAP mail its inline files, by itself.

``transport/imap_inline_files.fill_old_mail`` is a post-sync hook. Each test
runs it on a real database as the role of the application (R8), with a fake
IMAP server and a fake Redis. ``test_email_imap_files.py::TestTheBackfill``
runs the same scan through the script.

Owning spec: ``project-docs/specs/email_app_master_plan.md`` §10.4.12.
Run: ``uv run pytest tests/unit/test_email_imap_inline_backfill.py -q -rs``
"""
from __future__ import annotations

import asyncio
import imaplib
import json
import threading
import uuid
from contextlib import suppress
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any

import pytest
from acb_common.tenant_redis import TenantRedis
from email_ingestion import scheduler
from email_ingestion.post_sync import PostSyncHooks
from gateway.routes.email import core
from gateway.routes.email.transport import imap_inline_files as fill
from sqlalchemy import text

from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_email_attachment_text import (  # noqa: F401
    _DB_GATE,
    _assert_non_priv,
    _bound,
    _BytesRedis,
    _purge,
    _unbound,
    app_engine,
    promoted,
)
from tests.unit.test_email_imap_files import PDF, _add, _inline_files, _mail, _Mailbox

NEW = datetime(2026, 12, 1, tzinfo=UTC)


def _with_pdf(tag: str) -> Any:
    """A mail with one inline PDF."""
    mail = _add(_mail(tag), f"{tag}.pdf", PDF)
    part = mail.get_payload()[-1]
    part.replace_header("Content-Disposition", f'inline; filename="{tag}.pdf"')
    return mail


class _Box:
    """One stored mailbox: mail 1 is the newest."""

    def __init__(self, monkeypatch: Any, ladder: Any, mails: list[Any]) -> None:
        self.mailbox = _Mailbox(monkeypatch, *mails)
        monkeypatch.undo()  # the real session, SQL and seam
        self.redis, self.admin, self.org = _BytesRedis(), ladder.admin_engine, ladder.org_a
        self.dsn = ladder.app_url.render_as_string(hide_password=False)
        self.lines: list[dict[str, Any]] = []
        monkeypatch.setattr(core, "_decrypt_credentials", lambda _blob: ({}, None))
        monkeypatch.setattr(core, "_instantiate_provider",
                            lambda *_a: self.mailbox.provider())
        monkeypatch.setattr(fill, "get_tenant_redis", lambda: TenantRedis(self.redis))
        monkeypatch.setattr(fill, "STORED_BEFORE", datetime(2100, 1, 1, tzinfo=UTC))
        monkeypatch.setattr(fill, "_DONE", set())
        monkeypatch.setattr(fill, "_log", SimpleNamespace(
            info=lambda event, **kw: self.lines.append({"event": event, **kw}),
            warning=lambda event, **kw: self.lines.append({"event": event, **kw})))
        with self.admin.begin() as c:
            self.acc = str(c.execute(text(
                "INSERT INTO email_accounts (user_id, provider, email_address, "
                "credentials_encrypted, organization_id) VALUES (:u, 'imap', :u, 'x', "
                "CAST(:o AS uuid)) RETURNING id"),
                {"u": f"fill-{uuid.uuid4().hex[:8]}@em-t11.test", "o": self.org}).scalar_one())
            self.ids = [str(c.execute(text(
                "INSERT INTO email_messages (account_id, provider_message_id, "
                "internet_message_id, folder, from_address, to_addresses, subject, body_text, "
                "received_at, organization_id) VALUES (CAST(:a AS uuid), :p, :t, 'inbox', "
                "'{}'::jsonb, '[]'::jsonb, 's', 'b', :r, CAST(:o AS uuid)) RETURNING id"),
                {"a": self.acc, "p": str(n), "t": mail["Message-ID"], "o": self.org,
                 "r": NEW - timedelta(days=n)}).scalar_one())
                for n, mail in enumerate(mails, start=1)]

    async def cycle(self) -> None:
        """One sync cycle of a gateway that started again."""
        fill._DONE.clear()
        async with tenant_engine_scope(self.dsn):
            with _bound(self.org):
                await fill.fill_old_mail(self.acc)

    def files(self) -> list[tuple[int, str]]:
        """The mail (1 is the newest) and the name of each stored file."""
        with self.admin.begin() as c:
            return sorted((self.ids.index(str(r.message_id)) + 1, r.filename)
                          for r in c.execute(text(
                              "SELECT message_id, filename FROM email_attachments WHERE "
                              "message_id = ANY(CAST(:m AS uuid[]))"), {"m": self.ids}))

    def state(self) -> dict[str, Any]:
        [value] = self.redis.store.values()
        return json.loads(value)


@pytest.fixture()
def make(monkeypatch, promoted, app_engine):  # noqa: F811
    _assert_non_priv(app_engine)
    boxes: list[_Box] = []

    def _make(*mails: Any) -> _Box:
        boxes.append(_Box(monkeypatch, promoted, list(mails)))
        return boxes[-1]

    yield _make
    _purge(promoted.admin_engine, [b.acc for b in boxes])


@_DB_GATE
class TestTheShare:
    async def test_old_mail_gets_its_files_and_the_mailbox_is_done(self, make) -> None:
        box = make(_inline_files(), _mail("plain"), _with_pdf("C"))
        await box.cycle()
        assert [f for f in box.files() if f[0] == 3] == [(3, "C.pdf")]
        assert [n for m, n in box.files() if m == 1] == [
            "inline.pdf", "last.pdf", "photo.png", "quote.pdf", "scan.xls"]
        assert box.mailbox.server.whole_reads() == 2, "the plain mail was read whole"
        assert box.mailbox.open_at_read == [0, 0]
        assert all(not flags for _b, flags in box.mailbox.server.boxes["INBOX"].values())
        assert box.state() == {"done": True}
        [line] = box.lines
        assert line == {"event": "email.inline_files_filled", "account_id": box.acc,
                        "done": True, "day_limit": False, "read": 3, "bytes": line["bytes"], "with_files": 2,
                        "files": 4, "no_file": 1}
        # A mailbox that is done costs nothing.
        box.mailbox.server.log.clear()
        before = box.files()
        await box.cycle()
        assert box.mailbox.server.log == [] and box.files() == before and len(box.lines) == 1
        # With the place lost, the work runs again and doubles no row.
        box.redis.store.clear()
        await box.cycle()
        assert box.files() == before

    async def test_a_share_is_bounded_and_the_next_goes_on(self, make, monkeypatch) -> None:
        box = make(*(_with_pdf(t) for t in "ABCDE"))
        monkeypatch.setattr(fill, "MAILS", 2)
        seen = []
        for _ in range(3):
            await box.cycle()
            seen.append([m for m, _n in box.files()])
            if len(seen) < 3:
                last = box.ids[2 * len(seen) - 1]
                assert (box.state()["id"], box.state()["tries"]) == (last, 0)
        assert seen == [[1, 2], [1, 2, 3, 4], [1, 2, 3, 4, 5]], "not the newest first"
        assert box.mailbox.server.whole_reads() == 5, "a restart read a mail again"
        assert box.state() == {"done": True}

    @pytest.mark.parametrize(("bound", "value"), [("SHARE_S", -1.0), ("SHARE_BYTES", 10)])
    async def test_the_time_and_the_bytes_end_a_share(
        self, make, monkeypatch, bound, value,
    ) -> None:
        box = make(*(_with_pdf(t) for t in "AB"))
        monkeypatch.setattr(fill, bound, value)
        await box.cycle()
        assert [m for m, _n in box.files()] == [1]
        await box.cycle()
        assert [m for m, _n in box.files()] == [1, 2]

    async def test_another_mail_at_the_uid_gets_nothing(self, make) -> None:
        box = make(_with_pdf("A"), _with_pdf("B"), _with_pdf("C"))
        inbox = box.mailbox.server.boxes["INBOX"]
        inbox[1], inbox[2] = inbox[2], inbox[1]
        del inbox[3]
        await box.cycle()
        assert box.files() == []
        assert (box.lines[0]["other_mail"], box.lines[0]["moved"]) == (2, 1)
        assert box.state() == {"done": True}

    async def test_a_row_that_changed_during_the_read_gets_nothing(self, make) -> None:
        box = make(_with_pdf("A"))

        def _other() -> None:
            with box.admin.begin() as c:
                c.execute(text("UPDATE email_messages SET internet_message_id = '<new@test>' "
                               "WHERE id = CAST(:i AS uuid)"), {"i": box.ids[0]})

        box.mailbox.server.on_fetch = _other
        await box.cycle()
        assert box.files() == []

    @pytest.mark.parametrize("crash", [False, True], ids=["a-fault", "the-process-ends"])
    async def test_one_bad_mail_never_stops_the_rest(self, make, monkeypatch, crash) -> None:
        box = make(_with_pdf("A"), _with_pdf("B"), _with_pdf("C"))
        real, tries = fill._read_mail, []

        class _End(BaseException):
            pass

        def _read(imap: Any, pid: str, *a: Any) -> Any:
            if pid == "2":
                tries.append(pid)
                raise _End if crash else ValueError("a bad mail")
            return real(imap, pid, *a)

        monkeypatch.setattr(fill, "_read_mail", _read)
        for _ in range(fill.TRIES + 1):
            assert box.files() in ([], [(1, "A.pdf")])
            with suppress(_End):
                await box.cycle()
        assert len(tries) == fill.TRIES
        assert box.files() == [(1, "A.pdf"), (3, "C.pdf")]
        assert box.state() == {"done": True}
        assert box.lines[-1]["given_up"] == 1

    @pytest.mark.parametrize(("refuse", "command"), [
        ("select", b"[UNAVAILABLE] try later"), ("RFC822.SIZE", b"[INUSE] try later")])
    async def test_a_temporary_refusal_is_no_mail_that_moved(
        self, make, refuse, command,
    ) -> None:
        box = make(_with_pdf("A"))
        server = box.mailbox.server
        select, uid = server.select, server.uid
        server.select = lambda *a, **k: (
            ("NO", [command]) if refuse == "select" else select(*a, **k))
        server.uid = lambda *a: ("NO", [command]) if refuse in str(a) else uid(*a)
        await box.cycle()
        assert box.files() == [] and box.state()["tries"] == 1
        server.select, server.uid = select, uid
        await box.cycle()
        assert box.files() == [(1, "A.pdf")]

    async def test_a_folder_that_is_gone_is_passed(self, make) -> None:
        box = make(_with_pdf("A"), _with_pdf("B"))
        server = box.mailbox.server
        server.select = lambda *_a, **_k: ("NO", [b"[NONEXISTENT] Unknown Mailbox"])
        await box.cycle()
        assert box.state() == {"done": True} and box.lines[0]["moved"] == 2

    async def test_a_server_with_no_bodystructure_gives_the_whole_mail(self, make) -> None:
        box = make(_with_pdf("A"))
        uid = box.mailbox.server.uid

        def _uid(*a: Any) -> Any:
            if "BODYSTRUCTURE" in str(a):
                raise imaplib.IMAP4.error("BAD unknown item")
            return uid(*a)

        box.mailbox.server.uid = _uid
        await box.cycle()
        assert box.files() == [(1, "A.pdf")]

    @pytest.mark.parametrize("where", ["sign-in", "read"])
    async def test_a_share_that_hangs_ends_and_writes_nothing(
        self, make, monkeypatch, where,
    ) -> None:
        """The slot is free again. The thread that is left reads its mail to the
        end, and nothing of it is written."""
        box = make(_with_pdf("A"))
        go, left, shut = threading.Event(), threading.Event(), []
        real = fill._read_mail

        def _slow(*a: Any) -> Any:
            go.wait(60)
            try:
                return real(*a)
            finally:
                left.set()

        async def _never(*_a: Any) -> None:
            await asyncio.Event().wait()

        monkeypatch.setattr(fill, "SHARE_MAX_S", 6.0)
        with monkeypatch.context() as patch:
            patch.setattr(fill, "_shut", shut.append)
            if where == "read":
                patch.setattr(fill, "_read_mail", _slow)
            else:
                patch.setattr(fill, "_sign_in", _never)
            with pytest.raises(TimeoutError):
                await box.cycle()
            assert fill._busy is False
            go.set()
            if where == "read":
                assert await asyncio.to_thread(left.wait, 60)
                assert shut == [box.mailbox.server], "the socket stays open"
        assert box.files() == []
        monkeypatch.setattr(fill, "SHARE_MAX_S", 120.0)
        await box.cycle()
        assert box.files() == [(1, "A.pdf")]

    @pytest.mark.parametrize("answer", [
        [None], [b"1 (UID 1 BODYSTRUCTURE NIL)"], [b"1 (UID 1 BODYSTRUCTURE (("],
        [b'1 (UID 1 BODYSTRUCTURE ("application" "pdf" NIL NIL NIL "base64" 9))'],
        [(b"1 (UID 1 BODYSTRUCTURE (\"application\" \"pdf\" ({4}", b"name"), b" \"x\")"],
    ], ids=["nothing", "nil", "cut", "no-disposition", "a-literal"])
    async def test_a_structure_that_says_too_little_gives_the_whole_mail(
        self, make, answer,
    ) -> None:
        box = make(_with_pdf("A"))
        uid = box.mailbox.server.uid
        box.mailbox.server.uid = lambda *a: (
            ("OK", answer) if "BODYSTRUCTURE" in str(a) else uid(*a))
        await box.cycle()
        assert box.files() == [(1, "A.pdf")]

    async def test_a_mail_with_attachments_only_is_not_read_whole(self, make) -> None:
        """Its files have their rows. A mail inside a mail can hold an inline
        file, and the envelope of it fools no one."""
        holds, not_holds = _mail("H"), _mail("N")
        holds.add_attachment(_with_pdf("inner"))
        not_holds.add_attachment(_add(_mail("inner"), "x.pdf", PDF))
        box = make(_add(_mail("A"), "a.pdf", PDF), not_holds, holds)
        await box.cycle()
        assert box.mailbox.server.whole_reads() == 1
        assert box.lines[0]["no_file"] == 2 and box.lines[0]["with_files"] == 1

    async def test_a_day_has_a_limit_of_bytes(self, make, monkeypatch) -> None:
        box = make(*(_with_pdf(t) for t in "ABC"))
        monkeypatch.setattr(fill, "MAILS", 1)
        size = len(box.mailbox.server.boxes["INBOX"][1][0])
        # Room for the largest mail after one read, and not after two.
        monkeypatch.setattr(
            fill, "DAY_BYTES", fill.imap_mod.FILE_MAIL_MAX_BYTES + size)
        monkeypatch.setattr(fill, "_today", lambda: "2026-12-11")
        for _ in range(4):
            await box.cycle()
        assert [m for m, _n in box.files()] == [1, 2]
        assert box.state()["bytes"] == 2 * size
        assert [line["day_limit"] for line in box.lines] == [False, True]
        box.mailbox.server.log.clear()
        await box.cycle()
        assert box.mailbox.server.log == [], "it asked the mail server"
        monkeypatch.setattr(fill, "_today", lambda: "2026-12-12")
        await box.cycle()
        assert [m for m, _n in box.files()] == [1, 2, 3]

    async def test_a_read_that_fails_counts_as_the_largest_mail(
        self, make, monkeypatch,
    ) -> None:
        box = make(_with_pdf("A"))

        def _fails(*_a: Any) -> Any:
            raise OSError("dropped")

        with monkeypatch.context() as patch:
            patch.setattr(fill, "_read_mail", _fails)
            await box.cycle()
            await box.cycle()
        assert box.state()["tries"] == 2
        assert box.state()["bytes"] == fill.imap_mod.FILE_MAIL_MAX_BYTES

    async def test_a_redis_that_is_down_changes_nothing(self, make, monkeypatch) -> None:
        box = make(_with_pdf("A"))

        def _down() -> Any:
            raise ConnectionError("down")

        monkeypatch.setattr(fill, "get_tenant_redis", _down)
        with pytest.raises(ConnectionError):
            await box.cycle()
        assert box.files() == [] and box.mailbox.server.log == []
        assert fill._busy is False

    async def test_mail_that_the_new_import_stored_is_left_alone(
        self, make, monkeypatch,
    ) -> None:
        box = make(_with_pdf("A"))
        monkeypatch.setattr(fill, "STORED_BEFORE", datetime(2020, 1, 1, tzinfo=UTC))
        await box.cycle()
        assert box.mailbox.server.log == [] and box.state() == {"done": True}


async def test_one_share_runs_at_a_time(monkeypatch) -> None:
    ran: list[str] = []

    async def _share(_org: str, mailbox: str) -> None:
        ran.append(mailbox)
        with _bound(str(uuid.uuid4())):
            await fill.fill_old_mail(str(uuid.uuid4()))

    monkeypatch.setattr(fill, "_share", _share)
    with _bound(str(uuid.uuid4())):
        await fill.fill_old_mail(str(uuid.uuid4()))
        await fill.fill_old_mail(str(uuid.uuid4()))
    assert len(ran) == 2


class _Stop(Exception):
    pass


@pytest.mark.parametrize(("result", "runs"), [
    ({"synced": 0}, 1), ({"error": "no"}, 0), ({"synced": 1, "resume_soon": True}, 0)])
async def test_the_loop_runs_it_after_a_healthy_cycle_and_waits_less(
    monkeypatch, result, runs,
) -> None:
    """The time of the share comes off the wait, so the next sync is not late.
    A fault of it does not end the loop."""
    ran: list[str] = []
    waits: list[float] = []
    clock = [1000.0]

    async def _fill(account_id: str) -> None:
        ran.append(account_id)
        clock[0] += 40
        raise RuntimeError("the server is down")

    async def _cycle(*_a: Any, **_k: Any) -> dict[str, Any]:
        return result

    async def _none(*_a: Any, **_k: Any) -> None:
        return None

    async def _sleep(seconds: float) -> None:
        waits.append(seconds)
        raise _Stop

    monkeypatch.setattr(scheduler, "hooks", PostSyncHooks(fill_old_mail=_fill))
    monkeypatch.setattr(scheduler, "_sync_account", _cycle)
    monkeypatch.setattr(scheduler, "_wait_out_sign_in", _none)
    monkeypatch.setattr(scheduler, "_get_account_sync_interval", _none)
    monkeypatch.setattr(scheduler, "time", SimpleNamespace(monotonic=lambda: clock[0]))
    monkeypatch.setattr(scheduler.asyncio, "sleep", _sleep)
    with pytest.raises(_Stop):
        await scheduler._account_sync_loop("acc-1", 300, organization_id=str(uuid.uuid4()))
    assert len(ran) == runs
    if runs:
        assert waits == [260]


def test_the_gateway_registers_it() -> None:
    import inspect

    from gateway.routes.email import scheduler_hooks

    assert "fill_old_mail=fill_old_mail," in inspect.getsource(
        scheduler_hooks.register_email_post_sync_hooks)


@pytest.mark.parametrize(("fault", "raised"), [
    (imaplib.IMAP4.error("no"), fill.SignInFailed),
    (imaplib.IMAP4.abort("dropped"), imaplib.IMAP4.abort), (OSError("slow"), OSError)])
async def test_the_sign_in_has_a_limit(fault, raised) -> None:
    asked: dict[str, Any] = {}

    async def _connect(**kw: Any) -> None:
        asked.update(kw)
        raise fault

    with pytest.raises(raised):
        await fill._sign_in(SimpleNamespace(_connect_imap=_connect))
    assert asked["total_s"] == fill.SIGN_IN_S and asked["executor"] is not None
