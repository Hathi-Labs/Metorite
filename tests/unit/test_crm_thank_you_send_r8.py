"""CRM-FORMS S13c (task 5350): the send job against a REAL Postgres (R8).

Spec: ``project-docs/specs/crm_conversational.md`` "S13c build notes" N1 to
N8. The static half is ``test_crm_thank_you_send.py``.

Each test makes a real form with an approved mail block through the real
``/crm`` routes, posts it through the real door, and runs the real tick of
``form_mail_job`` as the NON-privileged role. The real mailbox loader and
the real ``signed_in_provider`` run, with the owner predicate. Only the decrypt and the provider are fakes,
so no mail leaves the test (N8). The directory read of ``send_later._member``
is a fake too, so a test sets a member active or not.

1. The demo (N8): one captured mail with the org name, no visitor text, plain
   text only, and a link that ``mail_suppression.suppress_by_link`` accepts.
   One audit row with no address (N7). A second tick sends nothing.
2. Two claimers take one row once.
3. The flag off gives zero provider calls. The same setup with the flag on
   gives one.
4. The checks of N2: suppressed, a changed hash, a deleted form, a Mirror
   org, no privacy contact, a deleted mailbox, an owner who is not active.
5. Back-off and expiry (N3, N6): a sign-in failure holds the row and the
   next try mints a new link. A raise after the send never retries. A stuck
   ``sending`` row fails. A row older than 7 days drops. No forms host holds.
6. Company B never claims a row of company A.
7. EM-T4a-4 slice 4a (task 599, ``email_app_master_plan.md`` §10.4.6): no
   session is open while the provider signs in and sends, and a token store
   that fails or hangs after the send never ends the row ``failed``.

Without the database these tests SKIP, and the run reads green. A skip is
not a pass.
"""

from __future__ import annotations

import asyncio
import re
import time
from types import SimpleNamespace
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.crm", reason="gateway not installed")

import asyncpg
from acb_common import get_settings
from acb_common.db import bind_tenant, get_engine, release_tenant, tenant_session
from sqlalchemy import text

from tests.unit import _r8_lists as r8_lists
from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_crm_forms_r8 import _admin_email, _app_dsn, _exec, _q, _set_mode
from tests.unit.test_crm_public_form_r8 import _submit, ns  # noqa: F401 — the fixture
from tests.unit.test_crm_thank_you_queue import (  # noqa: F401 — the fixture
    _mail_form,
    _rows,
    _who,
    mail,
)
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

FORMS = "https://forms.s13c-r8.test"
_URL_RE = re.compile(r"https://forms\.s13c-r8\.test/f/[A-Za-z0-9_-]+\?u=[A-Za-z0-9_-]+")


def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    assert "tests/unit/test_crm_thank_you_send_r8.py" in r8_lists.must_run()


#: The fake cipher of a rotated token.
_STORE = SimpleNamespace(encrypt=lambda value: "sealed:" + value)


class _Provider:
    """A fake provider that records each send. No mail leaves the test.

    ``open`` holds each step with the count of the database connections that
    are out of the pool at that time. ``then`` runs when the mail has gone."""

    def __init__(self, state: dict[str, Any]) -> None:
        self.state = state

    def _step(self, name: str) -> None:
        self.state["open"].append((name, get_engine().sync_engine.pool.checkedout()))

    async def authenticate(self) -> bool:
        self._step("sign-in")
        return bool(self.state["auth"])

    def credentials_dirty(self) -> bool:
        return bool(self.state["dirty"])

    def export_credentials(self) -> dict[str, str]:
        self.state["dirty"] = False
        return {"refresh_token": "rotated"}

    async def send_message(self, **kw: Any) -> str:
        self._step("send")
        self.state["sends"].append(kw)
        if self.state["then"] is not None:
            self.state["then"]()
        if self.state["raise"] is not None:
            raise self.state["raise"]
        return f"provider-{len(self.state['sends'])}"


@pytest.fixture
def job(mail, monkeypatch):  # noqa: F811 — a fixture
    """The thank-you suite, with a forms host, a fake provider, a fake
    directory and a recorded audit. The links of this suite go after each test."""
    import acb_audit
    from acb_auth import access as acc
    from acb_auth.permissions import EffectiveAccess
    from gateway.routes.crm import form_mail_job
    from gateway.routes.email import core

    state: dict[str, Any] = {"auth": True, "raise": None, "sends": [], "inactive": set(),
                             "audit": [], "open": [], "dirty": False, "then": None}
    monkeypatch.setattr(get_settings(), "forms_public_base_url", FORMS, raising=False)
    monkeypatch.setattr(core, "_decrypt_credentials", lambda blob: ({}, _STORE))
    monkeypatch.setattr(core, "_instantiate_provider", lambda name, creds: _Provider(state))

    async def orgs() -> list[str]:
        return [mail.org_a, mail.org_b]

    homes = {_admin_email(o): o for o in (mail.org_a, mail.org_b)}

    async def access(email: str, **kw: Any) -> Any:
        return EffectiveAccess(is_active=email not in state["inactive"])

    async def identity(email: str) -> Any:
        return "u-" + email, homes.get(email)

    monkeypatch.setattr(form_mail_job, "_orgs", orgs)
    monkeypatch.setattr(acc, "resolve_access", access)
    monkeypatch.setattr(acc, "resolve_identity", identity)
    monkeypatch.setattr(acc, "role_read_failed", lambda: False)
    monkeypatch.setattr(acc, "identity_read_failed", lambda: False)
    monkeypatch.setattr(acb_audit, "record", lambda event: state["audit"].append(event))
    mail.state = state
    yield mail
    with mail.admin_engine.begin() as c:
        for org in (mail.org_a, mail.org_b):
            c.execute(text("DELETE FROM mail_optout_links WHERE organization_id = CAST(:o AS uuid)"),
                      {"o": org})


async def _tick(p: Any) -> dict[str, int]:
    from gateway.routes.crm import form_mail_job

    async with tenant_engine_scope(_app_dsn(p)):
        return await form_mail_job.run_tick()


async def _queued(p: Any, org: str | None = None, **block: Any) -> tuple[dict[str, Any], Any]:
    """A live form of *org* with an approved block, and one queued row."""
    org = org or p.org_a
    form = await _mail_form(p, org, **block)
    res = await _submit(p, form, _who(1))
    assert res.status_code == 200, res.text
    [row] = _rows(p, org, form["id"])
    assert row.status == "queued"
    return form, row


def _row(p: Any, row_id: Any) -> Any:
    return _q(p, "SELECT * FROM crm_form_mails WHERE id = CAST(:i AS uuid)", i=str(row_id))[0]


def _due_now(p: Any, row_id: Any) -> None:
    _exec(p, "UPDATE crm_form_mails SET next_attempt_at = now() WHERE id = CAST(:i AS uuid)",
          i=str(row_id))


def _org_name(p: Any, org: str) -> str:
    return str(_q(p, "SELECT display_name FROM organization WHERE id = CAST(:o AS uuid)",
                  o=org)[0].display_name or "").strip()


def _audits(p: Any) -> list[tuple[str, str, Any]]:
    return [(e.action, e.payload["row_id"], e.payload["error_code"]) for e in p.state["audit"]]


@_DB_GATE
class TestTheDemo:

    async def test_one_queued_mail_goes_once_with_its_link(self, job) -> None:
        from gateway import mail_suppression as ms
        from gateway.db import tenant_session

        a = job.org_a
        form, row = await _queued(job, a)
        assert await _tick(job) == {a: 1}
        [sent] = job.state["sends"]
        # N8: the captured mail.
        print("\nThe captured mail of S13c:", sent, sep="\n")
        assert sent["to"] == ["asha@shop.test"] and sent["body_html"] is None
        assert set(sent) == {"to", "subject", "body_text", "body_html"}
        name = _org_name(job, a)
        assert sent["subject"] == f"Thanks from {name}"
        body = sent["body_text"]
        assert f"We got your answer to {form['name']}." in body
        assert "{org}" not in body and "{form}" not in body and name in body
        for visitor in ("Asha1", "98450", "shop.test/contact"):
            assert visitor not in body, visitor
        assert "<" not in body and ">" not in body
        [url] = _URL_RE.findall(body)
        done = _row(job, row.id)
        assert (done.status, done.error_code, done.attempts) == ("sent", None, 1)
        assert done.sent_at is not None and done.optout_link_id is not None
        # The link works: the door act puts the address on the list.
        u = parse_qs(urlsplit(url).query)["u"][0]
        async with tenant_engine_scope(_app_dsn(job)), tenant_session(a) as db:
            assert await ms.suppress_by_link(db, a, u) is True
            await db.commit()
        async with tenant_engine_scope(_app_dsn(job)), tenant_session(a) as db:
            assert await ms.is_suppressed(db, a, "asha@shop.test") is True
        # N7: one audit row, with no address and no text.
        assert _audits(job) == [("crm.form_mail.sent", str(row.id), None)]
        payload = repr(job.state["audit"][0].payload)
        assert "asha" not in payload and "Thanks" not in payload
        # A second tick sends nothing.
        assert await _tick(job) == {}
        assert len(job.state["sends"]) == 1

    async def test_two_claimers_take_one_row_once(self, job) -> None:
        from gateway.routes.crm import form_mail_job

        a = job.org_a
        _form, row = await _queued(job, a)
        async with tenant_engine_scope(_app_dsn(job)):
            got = await asyncio.gather(form_mail_job._prepare(a), form_mail_job._prepare(a))
        ready = [g for g in got if g is not None]
        assert len(ready) == 1 and isinstance(ready[0], form_mail_job._Ready)
        assert ready[0].row_id == str(row.id)
        assert _row(job, row.id).status == "sending"
        # Two ticks at once send the row once.
        _exec(job, "UPDATE crm_form_mails SET status = 'queued', attempts = 0 "
                   "WHERE id = CAST(:i AS uuid)", i=str(row.id))
        await asyncio.gather(_tick(job), _tick(job))
        assert len(job.state["sends"]) == 1
        assert _row(job, row.id).status == "sent"


@_DB_GATE
class TestTheFlag:

    async def test_the_flag_off_gives_zero_provider_calls(self, job, monkeypatch) -> None:
        """The guard that keeps a mail from a real person. Mutation: remove
        the flag checks of the tick, and this test sends."""
        a = job.org_a
        _form, row = await _queued(job, a)
        monkeypatch.setattr(get_settings(), "crm_forms_mail_orgs", "", raising=False)
        assert await _tick(job) == {}
        assert job.state["sends"] == []
        held = _row(job, row.id)
        assert (held.status, held.attempts, held.optout_link_id) == ("queued", 0, None)
        # The forms flag off stops it too.
        monkeypatch.setattr(get_settings(), "crm_forms_mail_orgs", "*", raising=False)
        monkeypatch.setattr(get_settings(), "crm_forms_orgs", "", raising=False)
        assert await _tick(job) == {}
        assert job.state["sends"] == []
        # The same setup with the flags on sends once.
        monkeypatch.setattr(get_settings(), "crm_forms_orgs", "*", raising=False)
        assert await _tick(job) == {a: 1}
        assert len(job.state["sends"]) == 1

    async def test_company_b_never_claims_a_row_of_company_a(self, job, monkeypatch) -> None:
        from gateway.routes.crm import form_mail_job

        a, b = job.org_a, job.org_b
        _form, row = await _queued(job, a)
        async with tenant_engine_scope(_app_dsn(job)):
            assert await form_mail_job._prepare(b) is None
        monkeypatch.setattr(get_settings(), "crm_forms_mail_orgs", b, raising=False)
        assert await _tick(job) == {}
        assert job.state["sends"] == []
        held = _row(job, row.id)
        assert (held.status, held.attempts) == ("queued", 0)


@_DB_GATE
class TestTheChecks:

    async def _no_send(self, p: Any, row_id: Any) -> Any:
        assert await _tick(p) == {}
        assert p.state["sends"] == []
        return _row(p, row_id)

    async def test_a_suppressed_address_fails_with_no_call(self, job) -> None:
        from gateway import mail_suppression as ms
        from gateway.db import tenant_session

        a = job.org_a
        _form, row = await _queued(job, a)
        async with tenant_engine_scope(_app_dsn(job)), tenant_session(a) as db:
            await ms.suppress(db, a, "asha@shop.test", "unsubscribe")
            await db.commit()
        done = await self._no_send(job, row.id)
        assert (done.status, done.error_code) == ("failed", "suppressed")
        assert _audits(job) == [("crm.form_mail.failed", str(row.id), "suppressed")]

    async def test_a_queued_odd_spelling_of_an_opted_out_address_sends_nothing(self, job) -> None:
        """S13c review: a row that S13b queued before ``normalize_address`` was
        strict can hold ``<asha@shop.test>``. The address is opted out. The job
        ends the row ``bad_address`` and makes no provider call. Mutation: send
        to the raw ``to_address`` -> a call, red."""
        from gateway import mail_suppression as ms
        from gateway.db import tenant_session

        a = job.org_a
        _form, row = await _queued(job, a)
        async with tenant_engine_scope(_app_dsn(job)), tenant_session(a) as db:
            await ms.suppress(db, a, "asha@shop.test", "unsubscribe")
            await db.commit()
        _exec(job, "UPDATE crm_form_mails SET to_address = '<asha@shop.test>' "
                   "WHERE id = CAST(:i AS uuid)", i=str(row.id))
        done = await self._no_send(job, row.id)
        assert (done.status, done.error_code) == ("failed", "bad_address")
        assert _audits(job) == [("crm.form_mail.failed", str(row.id), "bad_address")]

    async def test_a_changed_hash_holds_the_row(self, job) -> None:
        a = job.org_a
        form, row = await _queued(job, a)
        _exec(job, "UPDATE crm_forms SET confirmation_mail = jsonb_set(confirmation_mail, "
                   "'{body}', to_jsonb('Buy now'::text)) WHERE id = CAST(:f AS uuid)",
              f=form["id"])
        held = await self._no_send(job, row.id)
        assert (held.status, held.error_code, held.attempts) == ("queued", "not_approved", 1)
        assert held.optout_link_id is None
        late = _q(job, "SELECT next_attempt_at > now() + interval '1 minute' AS late "
                       "FROM crm_form_mails WHERE id = CAST(:i AS uuid)", i=str(row.id))
        assert late[0].late is True
        assert _audits(job) == []

    async def test_a_deleted_form_fails_and_a_closed_form_sends(self, job) -> None:
        a = job.org_a
        form, row = await _queued(job, a)
        _exec(job, "UPDATE crm_forms SET deleted_at = now() WHERE id = CAST(:f AS uuid)",
              f=form["id"])
        done = await self._no_send(job, row.id)
        assert (done.status, done.error_code) == ("failed", "form_deleted")
        # B9: a closed form still sends the mail that is queued.
        other, row2 = await _queued(job, job.org_b)
        _exec(job, "UPDATE crm_forms SET closes_at = now() - interval '1 hour' "
                   "WHERE id = CAST(:f AS uuid)", f=other["id"])
        assert await _tick(job) == {job.org_b: 1}
        assert _row(job, row2.id).status == "sent"

    async def test_a_form_that_our_staff_took_down_sends_nothing(self, job) -> None:
        """Task 5900. A bad form has thank-you mails in the queue, and they hold the
        words of the form. A close by the company keeps its mails (B9). Mutation:
        no look at the door -> a mail goes -> red."""
        from acb_common.db import tenant_session
        from gateway.routes.crm import forms

        form, row = await _queued(job, job.org_a)
        _exec(job, "UPDATE crm_forms SET status = 'closed' WHERE id = CAST(:f AS uuid)", f=form["id"])
        other, row2 = await _queued(job, job.org_b)
        _exec(job, "UPDATE crm_forms SET status = 'closed' WHERE id = CAST(:f AS uuid)", f=other["id"])
        bound = bind_tenant(job.org_a)
        try:
            async with tenant_engine_scope(_app_dsn(job)), tenant_session(str(job.org_a)) as db:
                done = await forms.take_down(db, form["id"], "It copies a bank")
        finally:
            release_tenant(bound)
        assert done is not None and done["already_closed"] is False
        assert await _tick(job) == {job.org_b: 1}
        assert (_row(job, row.id).status, _row(job, row.id).error_code) == ("failed", "form_taken_down")
        assert _row(job, row2.id).status == "sent"

    async def test_a_mirror_org_holds_the_row_untouched(self, job) -> None:
        a = job.org_a
        _form, row = await _queued(job, a)
        _set_mode(job, a, "mirror")
        held = await self._no_send(job, row.id)
        assert (held.status, held.attempts, held.error_code) == ("queued", 0, None)

    async def test_no_privacy_contact_holds_the_row(self, job) -> None:
        a = job.org_a
        form, row = await _queued(job, a)
        _exec(job, "UPDATE crm_forms SET privacy_contact = NULL WHERE id = CAST(:f AS uuid)",
              f=form["id"])
        held = await self._no_send(job, row.id)
        assert (held.status, held.error_code) == ("queued", "no_privacy_contact")

    async def test_a_deleted_mailbox_fails(self, job) -> None:
        a = job.org_a
        _form, row = await _queued(job, a)
        _exec(job, "DELETE FROM email_accounts WHERE id = CAST(:m AS uuid)",
              m=str(row.mailbox_account_id))
        done = await self._no_send(job, row.id)
        assert (done.status, done.error_code) == ("failed", "mailbox_deleted")

    async def test_a_shared_mailbox_fails(self, job) -> None:
        a = job.org_a
        _form, row = await _queued(job, a)
        _exec(job, "UPDATE email_accounts SET shared_since = now() WHERE id = CAST(:m AS uuid)",
              m=str(row.mailbox_account_id))
        done = await self._no_send(job, row.id)
        assert (done.status, done.error_code) == ("failed", "not_mailbox_owner")

    async def test_an_owner_who_is_not_active_sends_nothing(self, job) -> None:
        a = job.org_a
        _form, row = await _queued(job, a)
        job.state["inactive"].add(_admin_email(a))
        done = await self._no_send(job, row.id)
        assert (done.status, done.error_code) == ("failed", "owner_inactive")
        assert _audits(job) == [("crm.form_mail.failed", str(row.id), "owner_inactive")]


@_DB_GATE
class TestTheRetry:

    async def test_a_sign_in_failure_holds_and_the_next_try_mints_a_new_link(self, job) -> None:
        a = job.org_a
        _form, row = await _queued(job, a)
        job.state["auth"] = False
        assert await _tick(job) == {}
        assert job.state["sends"] == []
        held = _row(job, row.id)
        assert (held.status, held.error_code, held.attempts) == ("queued", "sign_in_failed", 1)
        first_link = held.optout_link_id
        assert first_link is not None
        gap = _q(job, "SELECT extract(epoch FROM next_attempt_at - now()) AS s "
                      "FROM crm_form_mails WHERE id = CAST(:i AS uuid)", i=str(row.id))[0].s
        assert 60 < float(gap) <= 120, gap
        # The row is not due yet, so a tick does not take it.
        job.state["auth"] = True
        assert await _tick(job) == {}
        _due_now(job, row.id)
        assert await _tick(job) == {a: 1}
        done = _row(job, row.id)
        assert (done.status, done.attempts) == ("sent", 2)
        assert done.optout_link_id != first_link
        links = _q(job, "SELECT count(*) AS n FROM mail_optout_links "
                        "WHERE organization_id = CAST(:o AS uuid)", o=a)[0].n
        assert links == 2, "the old link row stays valid"

    async def test_a_raise_after_the_send_fails_and_never_retries(self, job) -> None:
        from email_ingestion.providers.base import ProviderDidNotAnswer

        a = job.org_a
        _form, row = await _queued(job, a)
        job.state["raise"] = ProviderDidNotAnswer("gmail", "send")
        assert await _tick(job) == {}
        assert len(job.state["sends"]) == 1
        done = _row(job, row.id)
        assert (done.status, done.error_code) == ("failed", "send_unknown")
        job.state["raise"] = None
        _due_now(job, row.id)
        assert await _tick(job) == {}
        assert len(job.state["sends"]) == 1
        assert _audits(job) == [("crm.form_mail.failed", str(row.id), "send_unknown")]

    async def test_a_stuck_sending_row_fails(self, job) -> None:
        a = job.org_a
        _form, row = await _queued(job, a)
        _exec(job, "UPDATE crm_form_mails SET status = 'sending', "
                   "claimed_at = now() - interval '16 minutes' WHERE id = CAST(:i AS uuid)",
              i=str(row.id))
        assert await _tick(job) == {}
        assert job.state["sends"] == []
        done = _row(job, row.id)
        assert (done.status, done.error_code) == ("failed", "send_unknown")
        assert _audits(job) == [("crm.form_mail.failed", str(row.id), "send_unknown")]

    async def test_a_row_older_than_seven_days_drops(self, job) -> None:
        a = job.org_a
        _form, row = await _queued(job, a)
        _exec(job, "UPDATE crm_form_mails SET created_at = now() - interval '8 days' "
                   "WHERE id = CAST(:i AS uuid)", i=str(row.id))
        assert await _tick(job) == {}
        assert job.state["sends"] == []
        assert _row(job, row.id).status == "dropped"
        assert _audits(job) == []

    async def test_no_forms_host_holds_the_row(self, job, monkeypatch) -> None:
        from gateway import mail_suppression as ms

        a = job.org_a
        _form, row = await _queued(job, a)
        monkeypatch.setattr(ms, "forms_base_url", lambda: "")
        assert await _tick(job) == {}
        assert job.state["sends"] == []
        held = _row(job, row.id)
        assert (held.status, held.error_code, held.optout_link_id) == (
            "queued", "forms_host_missing", None)
        assert _q(job, "SELECT count(*) AS n FROM mail_optout_links "
                       "WHERE organization_id = CAST(:o AS uuid)", o=a)[0].n == 0


# ── EM-T4a-4 slice 4a (task 599): no session across the provider ────────────

#: The errors of a database that goes away after the send.
_FAULTS = {
    "no-connection": lambda: asyncpg.exceptions.ConnectionDoesNotExistError("closed"),
    "refused": lambda: OSError("connect call failed"),
    "timeout": lambda: TimeoutError(),
}


def _token(p: Any, row: Any) -> str:
    return str(_q(p, "SELECT credentials_encrypted AS c FROM email_accounts "
                     "WHERE id = CAST(:m AS uuid)", m=str(row.mailbox_account_id))[0].c)


async def _never_again(p: Any, row_id: Any) -> None:
    """The row has ended: a due time in the past gives no second send."""
    p.state["raise"], p.state["then"] = None, None
    _due_now(p, row_id)
    assert await _tick(p) == {}
    assert len(p.state["sends"]) == 1


@_DB_GATE
class TestNoSessionAcrossTheProvider:
    """Mutations (R7). Put the ``signed_in_provider`` block of
    ``send_plain_as_owner`` inside its session, or give the job its session
    back: the first test goes red. Use ``provider_session`` again: the tests
    of the token store go red. Drop the ``asyncio.timeout`` of
    ``signed_in_provider``: the hung store goes red."""

    async def test_the_sign_in_and_the_send_see_no_open_session(self, job) -> None:
        _form, row = await _queued(job)
        job.state["dirty"] = True
        assert await _tick(job) == {job.org_a: 1}
        assert job.state["open"] == [("sign-in", 0), ("send", 0)]
        assert _row(job, row.id).status == "sent"
        assert _token(job, row).startswith("sealed:") and "rotated" in _token(job, row)

    async def test_the_session_fence_can_fail(self, job) -> None:
        """The companion: a caller that holds a session shows in the count."""
        from gateway.routes.email.transport.send import send_plain_as_owner

        _form, row = await _queued(job)
        bound = bind_tenant(job.org_a)
        try:
            async with tenant_engine_scope(_app_dsn(job)), tenant_session(job.org_a):
                await send_plain_as_owner(_admin_email(job.org_a), str(row.mailbox_account_id),
                                          "asha@shop.test", "S", "B")
        finally:
            release_tenant(bound)
        assert job.state["open"] == [("sign-in", 1), ("send", 1)]

    @pytest.mark.parametrize("fault", _FAULTS)
    async def test_a_failed_token_store_after_the_send_keeps_it_sent(
            self, job, monkeypatch, fault) -> None:
        from gateway.routes.email import core

        _form, row = await _queued(job)
        before = _token(job, row)
        job.state["dirty"] = True
        tried: list[str] = []

        def _refuse(*_a: Any, **_k: Any) -> Any:
            tried.append("store")
            raise _FAULTS[fault]()

        monkeypatch.setattr(core, "_tenant_session", _refuse)
        assert await _tick(job) == {job.org_a: 1}
        assert tried == ["store"] and _token(job, row) == before
        done = _row(job, row.id)
        assert (done.status, done.error_code) == ("sent", None)
        await _never_again(job, row.id)

    async def test_a_hung_token_store_after_the_send_keeps_it_sent(
            self, job, monkeypatch) -> None:
        """Another session locks the mailbox row, so the real UPDATE waits."""
        from gateway.routes.email import core

        _form, row = await _queued(job)
        before = _token(job, row)
        job.state["dirty"] = True
        monkeypatch.setattr(core, "TOKEN_STORE_LIMIT_S", 0.5)
        logged: list[tuple[str, dict[str, Any]]] = []
        monkeypatch.setattr(core, "_log", SimpleNamespace(
            warning=lambda event, **kw: logged.append((event, kw))))
        with job.admin_engine.connect() as lock:
            def _hold_the_row() -> None:
                lock.execute(text("SELECT 1 FROM email_accounts WHERE id = CAST(:m AS uuid) "
                                  "FOR UPDATE"), {"m": str(row.mailbox_account_id)})

            job.state["then"] = _hold_the_row
            start = time.monotonic()
            got = await asyncio.wait_for(_tick(job), timeout=20)
            took = time.monotonic() - start
            lock.rollback()
        assert got == {job.org_a: 1} and 0.5 <= took < 10
        assert logged == [("email.creds_persist_failed", {
            "account_id": str(row.mailbox_account_id), "error": "TimeoutError"})]
        assert _token(job, row) == before
        assert _row(job, row.id).status == "sent"
        await _never_again(job, row.id)

    async def test_a_raise_of_the_send_stores_the_token_and_never_retries(self, job) -> None:
        _form, row = await _queued(job)
        job.state.update({"dirty": True, "raise": OSError("the line dropped")})
        assert await _tick(job) == {}
        done = _row(job, row.id)
        assert (done.status, done.error_code) == ("failed", "send_unknown")
        assert "rotated" in _token(job, row)
        await _never_again(job, row.id)

    async def test_a_failed_load_holds_the_row_and_the_next_tick_sends(
            self, job, monkeypatch) -> None:
        from gateway.routes.email.transport import send as transport

        _form, row = await _queued(job)

        def _refuse(*_a: Any, **_k: Any) -> Any:
            raise OSError("connect call failed")

        with monkeypatch.context() as patch:
            patch.setattr(transport, "_tenant_session", _refuse)
            assert await _tick(job) == {}
        held = _row(job, row.id)
        assert (held.status, held.error_code) == ("queued", "sign_in_failed")
        assert job.state["open"] == [] and job.state["sends"] == []
        _due_now(job, row.id)
        assert await _tick(job) == {job.org_a: 1}

    async def test_a_mailbox_of_another_member_or_company_sends_nothing(self, job) -> None:
        from gateway.routes.email.transport.send import PlainSendNotStarted, send_plain_as_owner

        a, b = job.org_a, job.org_b
        _form, row = await _queued(job, a)
        account = str(row.mailbox_account_id)
        for org, owner in ((a, "noah@shop.test"), (a, _admin_email(b)), (b, _admin_email(a))):
            bound = bind_tenant(org)
            try:
                async with tenant_engine_scope(_app_dsn(job)):
                    with pytest.raises(PlainSendNotStarted) as err:
                        await send_plain_as_owner(owner, account, "asha@shop.test", "S", "B")
            finally:
                release_tenant(bound)
            assert err.value.code == "mailbox_not_found"
        assert job.state["open"] == [] and job.state["sends"] == []
