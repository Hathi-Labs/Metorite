"""WN-5 PR 1 (Metorite task 7156), R8: the rules job stores the notice answer.

Spec: ``project-docs/specs/email_app_master_plan.md`` §28. The real automatic
run on a real Postgres with two organizations, as the non-owner role under FORCE
RLS. Only ``acb_llm.decide`` and the mail provider are fakes, so each answer is
synthetic.

With no ``TENANT_LADDER_DATABASE_URL`` the suite skips, and a skip is no pass.

Run::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_email_notify_flag_r8.py -v -rs
"""
from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
import structlog
from acb_common.db import tenant_session
from email_ingestion.persist import _EMPTY_OTHER_MAIL
from gateway.routes.email.automation import notify_flag as nf
from gateway.routes.email.automation import runner as runner_mod
from gateway.routes.email.automation import senders as snd
from sqlalchemy import event, text
from sqlalchemy.engine import Engine

from tests.unit.test_email_automation_tenancy import (
    _FakeProvider,
    _patch_providers,
    _seed_message,
    _seed_settings,
)
from tests.unit.test_email_decide_on import (  # noqa: F401
    _as_app,
    _clean,
    _fake,
    _modes,
    _seed_rule,
)
from tests.unit.test_email_scheduler_tenancy import _assert_non_priv, _seed_account
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

HOSTS = "email.rule_match=on,email.thread_status=on"
NOTIFY = {"notify", "notify_reason"}
SENDER = "ann@client.example"


class _Box:
    """One mailbox of one organization, with one rule that asks the model."""

    def __init__(self, p: Any, org: str, *, rule: str = "Receipt") -> None:
        self.p, self.org = p, org
        self.owner = f"owner-{uuid.uuid4().hex[:8]}@notify.test"
        self.acc = _seed_account(p.admin_engine, org=org, owner=self.owner)
        self.rule = _seed_rule(
            p.admin_engine, org=org, account_id=self.acc, name=rule, instructions="Receipts.",
            created_at=datetime.now(UTC) - timedelta(days=2))

    def mail(self, *, ago: timedelta = timedelta(minutes=5), **kw: Any) -> str:
        kw.setdefault("thread_id", f"t-{uuid.uuid4().hex[:8]}")
        kw.setdefault("sender", SENDER)
        return _seed_message(self.p.admin_engine, org=self.org, account_id=self.acc,
                             received_at=datetime.now(UTC) - ago, **kw)

    def sql(self, statement: str, **params: Any) -> Any:
        with self.p.admin_engine.begin() as c:
            return c.execute(text(statement), {"a": self.acc, "o": self.org, **params})

    def stored(self) -> dict[str, tuple[Any, ...]]:
        """``{mail: (answer, reason, asked, stamped)}``."""
        return {r.id: (r.notify_answer, r.notify_reason, r.notify_asked_at is not None,
                       r.rules_processed_at is not None) for r in self.sql(
            "SELECT id::text AS id, notify_answer, notify_reason, notify_asked_at, "
            "rules_processed_at FROM email_messages WHERE account_id = CAST(:a AS uuid) "
            "AND folder = 'inbox'")}

    async def run(self, user: str = "scheduler") -> None:
        async with _as_app(self.p, self.org):
            await runner_mod._run_rules_job(self.acc, 50, False, user)


NOW = ("now", "money", True, True)
STAMPED = (None, None, False, True)


@pytest.fixture
def world(promoted, app_engine, monkeypatch):  # noqa: F811
    _assert_non_priv(app_engine)
    _patch_providers(monkeypatch, _FakeProvider())
    return promoted


def _say(monkeypatch: Any, modes: str, **choices: str) -> Any:
    _modes(monkeypatch, modes, "*")
    return _fake(monkeypatch, p=0.92, choices={
        "status": "REPLY", "notify": "now", "notify_reason": "money", **choices})


def _asks(fake: Any) -> list[set[str]]:
    return [set(c["questions"]) for c in fake.calls]


def test_the_columns_are_nullable_with_no_default(world) -> None:
    with world.admin_engine.connect() as c:
        got = {r.column_name: (r.data_type, r.is_nullable, r.column_default)
               for r in c.execute(text(
                   "SELECT column_name, data_type, is_nullable, column_default "
                   "FROM information_schema.columns WHERE table_schema = 'public' "
                   "AND table_name = 'email_messages' AND column_name LIKE 'notify%'"))}
    assert got == {
        "notify_answer": ("text", "YES", None), "notify_reason": ("text", "YES", None),
        "notify_asked_at": ("timestamp with time zone", "YES", None)}


@pytest.mark.parametrize("mode", ["shadow", "on"])
async def test_a_mail_stores_its_answer_on_the_rule_match(world, monkeypatch, mode) -> None:
    box = _Box(world, world.org_b)
    mid = box.mail()
    fake = _say(monkeypatch, f"{HOSTS},email.notify={mode}")
    await box.run()
    await box.run()  # the second run finds the mail stamped
    assert box.stored() == {mid: NOW}
    assert _asks(fake) == [{"r0", *NOTIFY}]
    assert box.sql("SELECT count(*) FROM reach_outbox WHERE organization_id = "
                   "CAST(:o AS uuid)").scalar() == 0, "PR 1 tells nobody"


async def test_a_conversation_asks_on_the_status_request(world, monkeypatch) -> None:
    box = _Box(world, world.org_b, rule="Needs Reply")
    box.mail(folder="sent", thread_id="t-conv", ago=timedelta(hours=1))
    mid = box.mail(thread_id="t-conv")
    fake = _say(monkeypatch, f"{HOSTS},email.notify=on", notify="brief", notify_reason="deadline")
    await box.run()
    assert _asks(fake)[0] == {"status", *NOTIFY}
    assert [a & NOTIFY for a in _asks(fake)].count(NOTIFY) == 1
    assert box.stored() == {mid: ("brief", "deadline", True, True)}


async def test_a_static_rule_mail_asks_alone(world, monkeypatch) -> None:
    box = _Box(world, world.org_b)
    box.sql("UPDATE email_rules SET instructions = NULL, subject_pattern = 'hello' "
            "WHERE account_id = CAST(:a AS uuid)")
    mid = box.mail()
    fake = _say(monkeypatch, f"{HOSTS},email.notify=shadow", notify="none")
    await box.run()
    assert _asks(fake) == [NOTIFY] and fake.calls[0]["member"] == box.owner
    assert box.stored() == {mid: ("none", None, True, True)}


async def test_off_writes_nothing_and_adds_no_statement(world, monkeypatch) -> None:
    """The statements of ``off`` are those of the job with each notice step taken
    out. ``shadow`` adds the ownership read, and the exclusion read in a
    savepoint, and it writes the answer in the stamp."""
    async def run(modes: str, *, without: bool = False) -> tuple[list[str], Any, dict]:
        box = _Box(world, world.org_b)
        box.mail()
        fake = _say(monkeypatch, modes)
        seen: list[str] = []

        def watch(conn, cursor, statement, parameters, context, executemany):
            seen.append(" ".join(statement.split()))
        with monkeypatch.context() as m:
            if without:
                async def none(*a: Any, **kw: Any) -> None:
                    return None
                m.setattr(nf, "start_job", none)
                m.setattr(nf, "plan", none)
                m.setattr(nf, "ask_alone", none)
            async with _as_app(box.p, box.org):
                event.listen(Engine, "before_cursor_execute", watch)
                try:
                    await runner_mod._run_rules_job(box.acc, 50, False, "scheduler")
                finally:
                    event.remove(Engine, "before_cursor_execute", watch)
        return seen, fake, box.stored()

    base, base_fake, _ = await run(HOSTS, without=True)
    off, off_fake, stored = await run(HOSTS)
    shadow, *_ = await run(f"{HOSTS},email.notify=shadow")
    assert base and off == base
    assert _asks(off_fake) == _asks(base_fake) == [{"r0"}]
    assert list(stored.values()) == [STAMPED]
    assert not [s for s in off if "notify" in s]
    added = [s for s in shadow if s not in base and "SAVEPOINT" not in s]
    assert len([s for s in added if s.startswith("SELECT 1 FROM email_accounts")]) == 1
    assert len([s for s in added if "email_newsletters" in s]) == 1
    assert len([s for s in added if "notify_answer" in s]) == 1 and len(added) == 3


async def test_a_shared_mailbox_asks_nothing(world, monkeypatch) -> None:
    box = _Box(world, world.org_b)
    mid = box.mail()
    box.sql("UPDATE email_accounts SET shared_since = now() WHERE id = CAST(:a AS uuid)")
    fake = _say(monkeypatch, f"{HOSTS},email.notify=on")
    await box.run()
    assert _asks(fake) == [{"r0"}] and box.stored() == {mid: STAMPED}


async def test_a_manual_run_asks_nothing(world, monkeypatch) -> None:
    box = _Box(world, world.org_b)
    mid = box.mail()
    fake = _say(monkeypatch, f"{HOSTS},email.notify=on")
    await box.run(box.owner)
    assert _asks(fake) == [{"r0"}] and box.stored() == {mid: STAMPED}


@pytest.mark.parametrize("case", ["old", "link", "newsletter", "cold", "answered", "history"])
async def test_code_excludes_the_mail_before_the_question(world, monkeypatch, case) -> None:
    box = _Box(world, world.org_b)
    kw: dict[str, Any] = {"old": {"ago": timedelta(hours=5)},
                          "link": {"unsubscribe": "https://x.test/unsubscribe?u=1"}}.get(case, {})
    mid = box.mail(thread_id="t-x", **kw)
    if case == "newsletter":
        box.sql("INSERT INTO email_newsletters (account_id, email, status, organization_id) "
                "VALUES (CAST(:a AS uuid), 'Ann@Client.example', 'UNSUBSCRIBED', CAST(:o AS uuid))")
    if case == "cold":
        box.sql("INSERT INTO email_cold_senders (account_id, from_email, status, "
                "organization_id) VALUES (CAST(:a AS uuid), :e, 'AI_LABELED_COLD', "
                "CAST(:o AS uuid))", e=SENDER)
    if case == "answered":
        box.mail(folder="sent", thread_id="t-x", ago=timedelta(minutes=1))
    if case == "history":
        box.sql("UPDATE email_accounts SET history_before = now(), history_set_at = "
                "now() - interval '1 day' WHERE id = CAST(:a AS uuid)")
    fake = _say(monkeypatch, f"{HOSTS},email.notify=on")
    await box.run()
    assert not [a for a in _asks(fake) if a & NOTIFY], case
    # The select leaves a history mail out, so the job does not stamp it.
    assert box.stored() == {mid: (None, None, False, case != "history")}


@pytest.mark.parametrize("case", [
    "kept-sender", "preferences-link", "reply-to-the-owner", "reply-to-a-mail-service"])
async def test_a_link_alone_does_not_hide_a_mail_that_matters(world, monkeypatch, case) -> None:
    """The ingestion also takes the link from the HTML of the mail, with the
    quoted text. So a customer who answers our own campaign carries our link."""
    box = _Box(world, world.org_b)
    link = "https://x.test/settings/email" if case == "preferences-link" else (
        "https://x.test/unsubscribe?u=1")
    if case == "kept-sender":
        box.sql("INSERT INTO email_newsletters (account_id, email, status, organization_id) "
                "VALUES (CAST(:a AS uuid), :e, 'APPROVED', CAST(:o AS uuid))", e=SENDER)
    if case == "reply-to-the-owner":
        own = box.sql("SELECT email_address FROM email_accounts "
                      "WHERE id = CAST(:a AS uuid)").scalar()
        box.mail(folder="sent", thread_id="t-x", sender=own, ago=timedelta(hours=1))
    # A mail service sent the campaign, so the thread holds no mail of the owner.
    mid = box.mail(thread_id="t-x", unsubscribe=link)
    if case == "reply-to-a-mail-service":
        box.sql("UPDATE email_messages SET subject = 'Re: Our news' WHERE id = CAST(:m AS uuid)",
                m=mid)
    fake = _say(monkeypatch, f"{HOSTS},email.notify=on")
    await box.run()
    assert [a & NOTIFY for a in _asks(fake)].count(NOTIFY) == 1
    assert box.stored() == {mid: NOW}


async def test_one_thread_asks_about_its_newest_mail_only(world, monkeypatch) -> None:
    box = _Box(world, world.org_b)
    older = box.mail(thread_id="t-two", ago=timedelta(minutes=30))
    newest = box.mail(thread_id="t-two")
    fake = _say(monkeypatch, f"{HOSTS},email.notify=on")
    await box.run()
    assert [a & NOTIFY for a in _asks(fake)].count(NOTIFY) == 1
    assert box.stored() == {newest: NOW, older: STAMPED}


@pytest.mark.parametrize("folder", ["drafts", "trash"])
async def test_a_newer_draft_does_not_stop_the_question(world, monkeypatch, folder) -> None:
    """A draft is no message of the thread, also after a discard."""
    box = _Box(world, world.org_b)
    mid = box.mail(thread_id="t-draft", ago=timedelta(minutes=30))
    draft = box.mail(thread_id="t-draft", ago=timedelta(minutes=20), folder=folder)
    box.sql("UPDATE email_messages SET draft_kind = 'reply' WHERE id = CAST(:m AS uuid)", m=draft)
    fake = _say(monkeypatch, f"{HOSTS},email.notify=on")
    await box.run()
    assert [a & NOTIFY for a in _asks(fake)].count(NOTIFY) == 1
    assert box.stored() == {mid: NOW}


async def test_a_mail_that_the_cold_check_labels_stores_nothing(world, monkeypatch) -> None:
    box = _Box(world, world.org_b)
    mid = box.mail()
    _seed_settings(world.admin_engine, org=box.org, account_id=box.acc,
                   cold_email_blocker="LABEL")

    async def cold(*a: Any, **kw: Any) -> tuple[bool, str]:
        return True, "cold"
    monkeypatch.setattr(snd, "_llm_is_cold", cold)
    fake = _say(monkeypatch, f"{HOSTS},email.notify=on")
    fake.p = 0.0  # no rule matches, so the cold check runs
    await box.run()
    assert _asks(fake) == [{"r0", *NOTIFY}]
    assert box.stored() == {mid: STAMPED}


async def test_org_a_never_reads_the_answer_of_org_b(world, monkeypatch) -> None:
    b, a = _Box(world, world.org_b), _Box(world, world.org_a)
    mid = b.mail()
    _say(monkeypatch, f"{HOSTS},email.notify=on")
    await b.run()
    assert b.stored() == {mid: NOW}
    read = text("SELECT notify_answer FROM email_messages WHERE id = CAST(:m AS uuid)")
    stored = {}
    for org in (world.org_a, world.org_b):
        async with _as_app(world, org), tenant_session(org) as db:
            stored[org] = (await db.execute(read, {"m": mid})).scalar()
    assert stored == {world.org_a: None, world.org_b: "now"}
    # A run of org A on the mailbox of org B sees no mail and no mailbox.
    with structlog.testing.capture_logs() as caps:
        async with _as_app(world, world.org_a):
            assert await nf.start_job(auto=True, account_id=b.acc, owner=b.owner,
                                      provider=object()) is None
            assert await nf.start_job(auto=True, account_id=a.acc, owner=a.owner,
                                      provider=object()) is not None
    assert [c["reason"] for c in caps if c["event"] == "email.notify_skipped"] \
        == ["not_own_mailbox"]


async def test_a_row_that_gets_another_mail_loses_the_answer(world, monkeypatch) -> None:
    """An IMAP server can give the id of the row to a new mail."""
    box = _Box(world, world.org_b)
    mid = box.mail()
    _say(monkeypatch, f"{HOSTS},email.notify=on")
    await box.run()
    pmid = box.sql("UPDATE email_messages SET internet_message_id = '<old@x>' "
                   "WHERE id = CAST(:m AS uuid) RETURNING provider_message_id", m=mid).scalar()
    async with _as_app(world, box.org), tenant_session(box.org) as db:
        await db.execute(text(_EMPTY_OTHER_MAIL), {
            "account_id": box.acc, "provider_id": pmid, "imid": "<new@x>"})
    assert box.stored() == {mid: STAMPED}
