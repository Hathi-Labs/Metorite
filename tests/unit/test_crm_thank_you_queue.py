"""CRM-FORMS S13b (task 5349): the thank-you mail block and its queue. No send.

Spec: ``project-docs/specs/crm_conversational.md`` CRM-M12 and "S13 build
notes" B1 to B9, and the Forms UX rows FX-46 to FX-49 and FX-66. Code:
``gateway/routes/crm/form_mail.py``, ``forms.py``, ``public_form.py`` and
migration 644.

The static half runs everywhere:

1. The block: ``ConfirmationMailIn`` refuses a server key, a subject with a
   line break, a merge field other than ``{org}`` and ``{form}``, and a lone
   brace. The approval holds only while the hash matches, and any change of
   the member keys clears it (B2).
2. Only ``form_mail.py`` runs SQL on ``crm_form_mails``, and it never reads
   ``crm_consents`` or ``confirmed_at`` (B4).
3. ``public_form._store`` calls the enqueue after the consent rows and before
   the commit of the savepoint. A fault in the enqueue never raises.
4. ``CRM_FORMS_MAIL_ORGS`` has one reader, needs ``CRM_FORMS_ORGS``, and is
   empty and owner-only.
5. Migration 644 is found by content, sets ``lock_timeout``, scopes the
   table with FORCE RLS, and drops nothing.

The R8 half runs against a REAL Postgres, as the NON-privileged role, through
the real ``/crm`` router and the real door routes:

6. The save (B1, B8, B9): only a CRM admin who owns the private mailbox sets
   it. A mailbox of another member or of company B is 403
   ``not_mailbox_owner``. A block that is on with no mailbox is 422
   ``mailbox_required``. With the flag off a change is 409 ``mail_off``, and
   a change that stops the mail passes.
7. The approval (B2): the owner approves, another admin gets 403, and a
   change of the subject clears it. A change of another key keeps it.
8. The queue: one ``queued`` row with the address and its hash. The caps of
   B3 under the lock (form, org, mailbox, the 24-hour window). The
   suppression gate (B5). No email, no approval, the flag off and the block
   off. A duplicate and a honeypot hit queue nothing. The answer to the
   visitor is the same bytes each time.
9. Two posts at the same time of one address queue one mail. A fault in the
   enqueue keeps the submission. Company B reads no row of company A.
10. Migration 644 replays with no change.
11. UX-8 (task 5018, FX-47): only ``queued`` rows with ``sign_in_failed``,
    2 tries or more and an age under 7 days count, and only while the
    mailbox needs a reconnect (``auth_failure.needs_reconnect``, the rule of
    the Email page). A healthy mailbox gives nothing, and a reconnect ends
    the row at once. The count is for each private mailbox of one member in
    the bound org. A shared box, the box of
    another member and a row of company B give nothing. The bell row goes to
    the owner with the Email app only, with or without the admin right, and
    holds no visitor address and no mail text.

Without the database the R8 tests SKIP, and the run reads green. A skip is
not a pass.
"""

from __future__ import annotations

import asyncio
import re
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.crm", reason="gateway not installed")

from acb_common import get_settings
from pydantic import ValidationError
from sqlalchemy import text

from tests.unit import _r8_lists as r8_lists

_ROOT = Path(__file__).resolve().parents[2]
_GATEWAY = _ROOT / "apps" / "services" / "gateway" / "gateway"
_TABLE = "crm_form_mails"

SUBJECT = "Thanks from {org}"
BODY = "We got your answer to {form}. We will write to you soon."


def _migration() -> tuple[Path, str]:
    hits = [p for p in (_ROOT / "infra" / "postgres").glob("[0-9]*_*.sql")
            if f"CREATE TABLE IF NOT EXISTS {_TABLE} (" in p.read_text(encoding="utf-8")]
    assert len(hits) == 1, hits
    return hits[0], hits[0].read_text(encoding="utf-8")


def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    assert "tests/unit/test_crm_thank_you_queue.py" in r8_lists.must_run()


# ── 1. The block ────────────────────────────────────────────────────────────


def test_the_block_takes_the_member_keys_only() -> None:
    from gateway.routes.crm.form_mail import ConfirmationMailIn

    ok = ConfirmationMailIn(enabled=True, subject=f"  {SUBJECT} ", body=BODY + "\r\nBye",
                            mailbox_account_id=str(uuid.uuid4()).upper())
    assert ok.subject == SUBJECT and "\r" not in ok.body
    assert ok.mailbox_account_id == ok.mailbox_account_id.lower()
    for bad in (
        {"approved_hash": "x"}, {"approved_by": "a@b.test"},
        {"subject": "Hi\r\nBcc: x@evil.test"}, {"subject": "Hi\nthere"},
        {"subject": "Hi {name}"}, {"body": "Hello {first_name}"}, {"body": "A { lone"},
        {"body": "A } lone"}, {"subject": ""}, {"body": "  "}, {"mailbox_account_id": "nope"},
        {"body": "x" * 4001}, {"subject": "x" * 151}, {"body": "bell\x07"},
    ):
        with pytest.raises(ValidationError):
            ConfirmationMailIn.model_validate({"subject": SUBJECT, "body": BODY, **bad})


def test_the_approval_holds_only_while_the_hash_matches() -> None:
    from gateway.routes.crm import form_mail as fm

    given = fm.ConfirmationMailIn(enabled=True, subject=SUBJECT, body=BODY,
                                  mailbox_account_id=str(uuid.uuid4()))
    block = fm.new_block(given, None)
    assert block is not None and not fm.approved(block)
    signed = fm.approve_block(block, "admin@shop.test")
    assert fm.approved(signed)
    assert fm.approval_out(signed)["approved_by"] == "admin@shop.test"
    assert fm.mail_hash(SUBJECT, BODY) == signed["approved_hash"]
    assert fm.mail_hash(SUBJECT, BODY + " ") != fm.mail_hash(SUBJECT, BODY)
    # The same member keys keep the stored block and its approval.
    assert fm.new_block(given, signed) is signed
    # Any change of a member key clears it (B2).
    for change in ({"subject": "Other"}, {"body": "Other"}, {"enabled": False},
                   {"mailbox_account_id": str(uuid.uuid4())}):
        changed = fm.new_block(given.model_copy(update=change), signed)
        assert changed is not None and not fm.approved(changed), change
        assert changed["approved_by"] is None
    # A hand edit of the stored text breaks the approval.
    assert not fm.approved({**signed, "body": "Buy now"})
    assert fm.new_block(None, signed) is None
    assert fm.approval_out(None) is None


def test_the_form_answer_splits_the_member_keys_from_the_approval() -> None:
    from gateway.routes.crm import form_mail as fm
    from gateway.routes.crm import forms

    assert "confirmation_mail" in forms.FORM_KEYS
    assert "confirmation_mail_approval" not in forms.FORM_KEYS
    assert tuple(fm.ConfirmationMailIn.model_fields) == fm.INPUT_KEYS
    signed = fm.approve_block(fm.new_block(fm.ConfirmationMailIn(
        subject=SUBJECT, body=BODY), None), "a@b.test")
    assert set(fm.input_of(signed)) == set(fm.INPUT_KEYS)


# ── 2. The SQL ──────────────────────────────────────────────────────────────


def _py_files() -> list[Path]:
    return sorted(p for p in _GATEWAY.rglob("*.py") if "__pycache__" not in p.parts)


def test_only_form_mail_runs_sql_on_the_queue() -> None:
    pattern = re.compile(rf"\b(?:FROM|INTO|UPDATE|JOIN|TABLE)\s+{_TABLE}\b", re.I)
    hits = {p.relative_to(_GATEWAY).as_posix() for p in _py_files()
            if pattern.search(p.read_text(encoding="utf-8"))}
    assert hits == {"routes/crm/form_mail.py"}


def test_the_queue_never_reads_the_consent_record() -> None:
    """B4: the permission for this one mail is D175.2. A tick is no permission."""
    src = (_GATEWAY / "routes" / "crm" / "form_mail.py").read_text(encoding="utf-8")
    code = src.split('"""', 2)[2]
    assert "crm_consents" not in code and "confirmed_at" not in code


def test_the_store_enqueues_inside_the_savepoint_after_the_consent_rows() -> None:
    import inspect

    from gateway.routes.crm import public_form

    # UX-4 (task 5014): the write of a post is ONE helper, ``write_post``,
    # which the door calls inside its savepoint, before the commit.
    src = inspect.getsource(public_form.write_post)
    at = src.index("form_mail.enqueue(")
    assert src.index("await _consent_rows(") < at
    assert "made.outcome" in src[at:at + 200]
    store = inspect.getsource(public_form._store)
    assert (store.index("outer = await db.begin_nested()") < store.index("await write_post(")
            < store.index("await outer.commit()"))


async def test_a_fault_in_the_enqueue_never_raises(monkeypatch) -> None:
    from gateway.routes.crm import flags
    from gateway.routes.crm import form_mail as fm

    monkeypatch.setattr(flags, "forms_mail_allowed", lambda org: True)

    class _Db:
        @asynccontextmanager
        async def _nested(self):
            yield self

        def begin_nested(self):
            return self._nested()

        async def execute(self, *a, **k):
            raise RuntimeError("the database is gone")

    signed = fm.approve_block(fm.new_block(fm.ConfirmationMailIn(
        enabled=True, subject=SUBJECT, body=BODY, mailbox_account_id=str(uuid.uuid4())),
        None), "a@b.test")
    form = SimpleNamespace(id=str(uuid.uuid4()), confirmation_mail=signed)
    fields = [{"key": "email", "type": "email"}]
    got = await fm.enqueue(_Db(), str(uuid.uuid4()), form, str(uuid.uuid4()), "created",
                           fields, {"email": "asha@shop.test"})
    assert got is None
    for outcome in ("duplicate", "failed"):
        assert await fm.enqueue(_Db(), str(uuid.uuid4()), form, str(uuid.uuid4()), outcome,
                                fields, {"email": "asha@shop.test"}) is None


# ── 4. The flag ─────────────────────────────────────────────────────────────


def test_the_mail_flag_needs_the_forms_flag(monkeypatch) -> None:
    from gateway.routes.crm import flags

    from tests.unit._crm_fakes import crm_switch_on

    crm_switch_on(monkeypatch, "*")
    org = str(uuid.uuid4())
    settings = get_settings()
    monkeypatch.setattr(settings, "crm_forms_orgs", "", raising=False)
    monkeypatch.setattr(settings, "crm_forms_mail_orgs", "*", raising=False)
    assert flags.forms_mail_allowed(org) is False
    monkeypatch.setattr(settings, "crm_forms_orgs", "*", raising=False)
    assert flags.forms_mail_allowed(org) is True
    monkeypatch.setattr(settings, "crm_forms_mail_orgs", "", raising=False)
    assert flags.forms_mail_allowed(org) is False
    monkeypatch.setattr(settings, "crm_forms_mail_orgs", org.upper(), raising=False)
    assert flags.forms_mail_allowed(org) is True
    assert flags.forms_mail_allowed(None) is False


def test_the_mail_flag_has_one_reader_and_stays_owner_only() -> None:
    from acb_common.flag_registry import OWNER_ONLY_FLAGS, FlagRegistry

    assert FlagRegistry.model_fields["crm_forms_mail_orgs"].default == ""
    assert "crm_forms_mail_orgs" in OWNER_ONLY_FLAGS
    readers = {p.relative_to(_GATEWAY).as_posix() for p in _py_files()
               if "crm_forms_mail_orgs" in p.read_text(encoding="utf-8")}
    assert readers == {"routes/crm/flags.py"}


# ── 5. The migration ────────────────────────────────────────────────────────


def test_the_migration_is_expand_only_and_scopes_the_queue() -> None:
    path, sql = _migration()
    assert path.name.split("_", 1)[0].isdigit()
    assert "SET lock_timeout" in sql
    assert f"ALTER TABLE {_TABLE} FORCE  ROW LEVEL SECURITY" in sql
    assert "ADD COLUMN IF NOT EXISTS confirmation_mail JSONB NULL" in sql
    assert not re.search(r"\bDROP\s+(TABLE|COLUMN)\b", sql, re.I)
    assert "REFERENCES crm_form_submissions (organization_id, id) ON DELETE NO ACTION" in sql


# ── R8 ──────────────────────────────────────────────────────────────────────

from tests.unit.test_crm_forms_r8 import (  # noqa: E402
    _admin,
    _admin_email,
    _app_dsn,
    _call,
    _code,
    _exec,
    _principal,
    _q,
    _rep,
    _rep_email,
)
from tests.unit.test_crm_public_form_r8 import _form, _submit, ns  # noqa: E402,F401 — the fixture
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: E402,F401
    _DB_GATE,
    app_engine,
    promoted,
)

ADMIN_PERMS = ("feature:crm", "admin:access:manage")


def _other_admin_email(org: str) -> str:
    return f"other.{org[:8]}@s13b-r8.test"


def _other_admin(org: str) -> Any:
    return _principal(_other_admin_email(org), org, *ADMIN_PERMS)


def _mailbox(p: Any, org: str, owner: str, *, shared: bool = False) -> str:
    """One mailbox of *owner* in *org*: private, or shared (WS-65)."""
    with p.admin_engine.begin() as c:
        return str(c.execute(text(
            "INSERT INTO email_accounts (user_id, provider, email_address, credentials_encrypted, "
            "sync_enabled, organization_id, shared_since) VALUES (:u, 'microsoft', :a, 'x', true, "
            "CAST(:o AS uuid), CASE WHEN :s THEN now() ELSE NULL END) RETURNING id"),
            {"u": owner, "a": f"box-{uuid.uuid4().hex[:6]}@s13b-r8.test", "o": org,
             "s": shared}).scalar())


@pytest.fixture
def mail(ns, monkeypatch):  # noqa: F811 — a fixture
    """The form suite, with the mail flag on for every org, and a private
    mailbox of the admin of each org. The rows of this suite go after each test."""
    monkeypatch.setattr(get_settings(), "crm_forms_mail_orgs", "*", raising=False)
    ns.box = {org: _mailbox(ns, org, _admin_email(org)) for org in (ns.org_a, ns.org_b)}
    for org in (ns.org_a, ns.org_b):
        _exec(ns, "INSERT INTO app_user (email, display_name, role, status, organization_id) "
                  "VALUES (:e, :e, 'employee', 'active', CAST(:o AS uuid)) ON CONFLICT DO NOTHING",
              e=_other_admin_email(org), o=org)
    yield ns
    with ns.admin_engine.begin() as c:
        for org in (ns.org_a, ns.org_b):
            o = {"o": org}
            for table in (_TABLE, "mail_suppressions", "email_accounts"):
                c.execute(text(f"DELETE FROM {table} WHERE organization_id = CAST(:o AS uuid)"), o)
            c.execute(text("DELETE FROM app_user WHERE email = :e"), {"e": _other_admin_email(org)})


def _block(p: Any, org: str, **over: Any) -> dict[str, Any]:
    return {"enabled": True, "subject": SUBJECT, "body": BODY,
            "mailbox_account_id": p.box[org], **over}


async def _patch(p: Any, user: Any, form: dict[str, Any], **keys: Any) -> Any:
    now = (await _call(p, _admin(user.organization_id), "GET", f"/forms/{form['id']}")).json()
    return await _call(p, user, "PATCH", f"/forms/{form['id']}", {"version": now["version"], **keys})


async def _approve(p: Any, user: Any, form: dict[str, Any]) -> Any:
    now = (await _call(p, _admin(user.organization_id), "GET", f"/forms/{form['id']}")).json()
    return await _call(p, user, "POST", f"/forms/{form['id']}/confirmation-mail/approve",
                       {"version": now["version"]})


async def _mail_form(p: Any, org: str, **block: Any) -> dict[str, Any]:
    """A live form of *org* with an approved mail block from the admin's mailbox."""
    form = await _form(p, org)
    res = await _patch(p, _admin(org), form, confirmation_mail=_block(p, org, **block))
    assert res.status_code == 200, res.text
    res = await _approve(p, _admin(org), form)
    assert res.status_code == 200, res.text
    assert res.json()["confirmation_mail_approval"]["approved"] is True
    return res.json()


def _rows(p: Any, org: str, form_id: str | None = None) -> list[Any]:
    sql = (f"SELECT * FROM {_TABLE} WHERE organization_id = CAST(:o AS uuid) "
           + ("AND form_id = CAST(:f AS uuid) " if form_id else "") + "ORDER BY created_at, id")
    return _q(p, sql, o=org, f=form_id)


def _seed(p: Any, org: str, form_id: str, *, address: str, mailbox: str,
          hours: float = 1.0, status: str = "sent") -> None:
    """One old queue row of *form_id*, with its own submission, *hours* ago."""
    from gateway import mail_suppression as ms

    with p.admin_engine.begin() as c:
        sub = c.execute(text(
            "INSERT INTO crm_form_submissions (organization_id, form_id, outcome) "
            "VALUES (CAST(:o AS uuid), CAST(:f AS uuid), 'created') RETURNING id"),
            {"o": org, "f": form_id}).scalar()
        c.execute(text(
            f"INSERT INTO {_TABLE} (organization_id, form_id, submission_id, status, "
            "mailbox_account_id, to_address, address_hash, created_at) VALUES (CAST(:o AS uuid), "
            "CAST(:f AS uuid), :s, :st, CAST(:m AS uuid), :a, :h, "
            "now() - make_interval(secs => :age))"),
            {"o": org, "f": form_id, "s": sub, "st": status, "m": mailbox, "a": address,
             "h": ms.address_hash(org, address), "age": hours * 3600})


def _who(n: int = 0) -> dict[str, Any]:
    return {"first_name": f"Asha{n}", "email": "Asha@Shop.test", "phone": f"+91 98450 1{n:04d}"}


@_DB_GATE
class TestTheBlock:

    async def test_only_the_admin_who_owns_the_mailbox_sets_it(self, mail) -> None:
        a, b = mail.org_a, mail.org_b
        form = await _form(mail, a)
        assert form["confirmation_mail"] is None and form["confirmation_mail_approval"] is None
        # Another admin of the org, and a mailbox of company B.
        res = await _patch(mail, _other_admin(a), form, confirmation_mail=_block(mail, a))
        assert (res.status_code, _code(res)) == (403, "not_mailbox_owner")
        res = await _patch(mail, _admin(a), form,
                           confirmation_mail=_block(mail, a, mailbox_account_id=mail.box[b]))
        assert (res.status_code, _code(res)) == (403, "not_mailbox_owner")
        shared = _mailbox(mail, a, _admin_email(a), shared=True)
        res = await _patch(mail, _admin(a), form,
                           confirmation_mail=_block(mail, a, mailbox_account_id=shared))
        assert (res.status_code, _code(res)) == (403, "not_mailbox_owner"), "never a shared box"
        res = await _patch(mail, _admin(a), form, confirmation_mail=_block(mail, a))
        assert res.status_code == 200, res.text
        out = res.json()
        assert out["confirmation_mail"] == _block(mail, a)
        assert out["confirmation_mail_approval"] == {
            "approved": False, "approved_by": None, "approved_at": None}

    async def test_a_rep_cannot_pick_a_mailbox_on_a_draft(self, mail) -> None:
        a = mail.org_a
        draft = (await _call(mail, _rep(a), "POST", "/forms", {
            "name": "Draft", "confirmation_mail": _block(mail, a)}))
        assert (draft.status_code, _code(draft)) == (403, "not_crm_admin")
        res = await _call(mail, _rep(a), "POST", "/forms", {
            "name": "Draft", "confirmation_mail": _block(mail, a, mailbox_account_id=None,
                                                         enabled=False)})
        assert res.status_code == 201, res.text

    async def test_on_with_no_mailbox_is_422(self, mail) -> None:
        form = await _form(mail, mail.org_a)
        res = await _patch(mail, _admin(mail.org_a), form,
                           confirmation_mail=_block(mail, mail.org_a, mailbox_account_id=None))
        assert (res.status_code, _code(res)) == (422, "mailbox_required")

    async def test_the_flag_off_refuses_a_change_but_not_a_stop(self, mail, monkeypatch) -> None:
        a = mail.org_a
        form = await _mail_form(mail, a)
        monkeypatch.setattr(get_settings(), "crm_forms_mail_orgs", "", raising=False)
        res = await _patch(mail, _admin(a), form,
                           confirmation_mail=_block(mail, a, subject="New words"))
        assert (res.status_code, _code(res)) == (409, "mail_off")
        res = await _approve(mail, _admin(a), form)
        assert (res.status_code, _code(res)) == (409, "mail_off")
        # Another key with the same block passes, and so does a stop.
        res = await _patch(mail, _admin(a), form, name="Renamed")
        assert res.status_code == 200 and res.json()["confirmation_mail_approval"]["approved"]
        res = await _patch(mail, _admin(a), form,
                           confirmation_mail=_block(mail, a, enabled=False))
        assert res.status_code == 200, res.text
        res = await _patch(mail, _admin(a), form, confirmation_mail=None)
        assert res.status_code == 200 and res.json()["confirmation_mail"] is None


@_DB_GATE
class TestTheApproval:

    async def test_the_owner_approves_and_a_change_clears_it(self, mail) -> None:
        a = mail.org_a
        form = await _form(mail, a)
        res = await _approve(mail, _admin(a), form)
        assert (res.status_code, _code(res)) == (422, "mailbox_required")
        assert (await _patch(mail, _admin(a), form,
                             confirmation_mail=_block(mail, a))).status_code == 200
        res = await _approve(mail, _other_admin(a), form)
        assert (res.status_code, _code(res)) == (403, "not_mailbox_owner")
        res = await _call(mail, _rep(a), "POST", f"/forms/{form['id']}/confirmation-mail/approve",
                          {"version": 1})
        assert (res.status_code, _code(res)) == (403, "not_crm_admin")
        res = await _call(mail, _admin(a), "POST",
                          f"/forms/{form['id']}/confirmation-mail/approve", {"version": 1})
        assert (res.status_code, _code(res)) == (409, "version_conflict")
        res = await _approve(mail, _admin(a), form)
        assert res.status_code == 200, res.text
        approval = res.json()["confirmation_mail_approval"]
        assert approval["approved"] is True and approval["approved_by"] == _admin_email(a)
        stored = _q(mail, "SELECT confirmation_mail FROM crm_forms WHERE id = CAST(:f AS uuid)",
                    f=form["id"])[0].confirmation_mail
        from gateway.routes.crm.form_mail import mail_hash

        assert stored["approved_hash"] == mail_hash(SUBJECT, BODY)
        res = await _patch(mail, _admin(a), form, daily_cap=40)
        assert res.json()["confirmation_mail_approval"]["approved"] is True
        res = await _patch(mail, _admin(a), form,
                           confirmation_mail=_block(mail, a, body="New words for {form}."))
        assert res.status_code == 200
        assert res.json()["confirmation_mail_approval"]["approved"] is False


@_DB_GATE
class TestTheQueue:

    async def test_a_post_queues_one_mail_and_the_answer_does_not_change(self, mail) -> None:
        from gateway import mail_suppression as ms

        a = mail.org_a
        form = await _mail_form(mail, a)
        first = await _submit(mail, form, _who(1))
        assert first.status_code == 200, first.text
        [row] = _rows(mail, a, form["id"])
        assert (row.status, row.skip_reason, row.to_address) == ("queued", None, "asha@shop.test")
        assert row.address_hash == ms.address_hash(a, "asha@shop.test")
        assert str(row.mailbox_account_id) == mail.box[a]
        assert row.optout_link_id is None and row.attempts == 0
        sub = _q(mail, "SELECT id FROM crm_form_submissions WHERE form_id = CAST(:f AS uuid)",
                 f=form["id"])
        assert [str(s.id) for s in sub] == [str(row.submission_id)]
        # B3: one mail for each address and form in 24 hours.
        second = await _submit(mail, form, {**_who(2), "email": "asha@SHOP.test"})
        assert (second.status_code, second.content) == (200, first.content)
        rows = _rows(mail, a, form["id"])
        assert [(r.status, r.skip_reason, r.to_address) for r in rows] == [
            ("queued", None, "asha@shop.test"), ("skipped", "cap_address_form", None)]
        assert rows[1].address_hash is None

    async def test_the_caps_of_the_org_and_the_mailbox_and_the_window(self, mail) -> None:
        a = mail.org_a
        other = await _form(mail, a)
        form = await _mail_form(mail, a)
        box = mail.box[a]
        # 3 sends to one address in the org, from another form.
        for _ in range(3):
            _seed(mail, a, other["id"], address="asha@shop.test", mailbox=box)
        await _submit(mail, form, _who(1))
        assert [(r.status, r.skip_reason) for r in _rows(mail, a, form["id"])] == [
            ("skipped", "cap_address_org")]
        # A row older than 24 hours does not count. A skipped row does not count.
        _exec(mail, f"UPDATE {_TABLE} SET created_at = now() - interval '25 hours' "
                    "WHERE organization_id = CAST(:o AS uuid) AND form_id = CAST(:f AS uuid)",
              o=a, f=other["id"])
        await _submit(mail, form, _who(2))
        assert [(r.status, r.skip_reason) for r in _rows(mail, a, form["id"])] == [
            ("skipped", "cap_address_org"), ("queued", None)]
        # 100 sends from the mailbox in 24 hours.
        for n in range(99):
            _seed(mail, a, other["id"], address=f"p{n}@shop.test", mailbox=box)
        await _submit(mail, form, {"first_name": "Ravi", "email": "ravi@shop.test"})
        assert _rows(mail, a, form["id"])[-1].skip_reason == "cap_mailbox"

    async def test_a_suppressed_address_and_no_email_skip_with_no_address(self, mail) -> None:
        from gateway import mail_suppression as ms
        from gateway.db import tenant_session

        from tests.unit._tenant_ladder import tenant_engine_scope

        a = mail.org_a
        form = await _mail_form(mail, a)
        async with tenant_engine_scope(_app_dsn(mail)), tenant_session(a) as db:
            await ms.suppress(db, a, "asha@shop.test", "unsubscribe")
            await db.commit()
        await _submit(mail, form, _who(1))
        await _submit(mail, form, {"first_name": "Nobody", "phone": "+91 98450 99999"})
        rows = _rows(mail, a, form["id"])
        assert [(r.status, r.skip_reason, r.to_address, r.address_hash) for r in rows] == [
            ("skipped", "suppressed", None, None), ("skipped", "no_email", None, None)]

    async def test_no_approval_skips_and_the_flag_or_the_block_off_writes_nothing(
            self, mail, monkeypatch) -> None:
        a = mail.org_a
        form = await _form(mail, a)
        assert (await _patch(mail, _admin(a), form,
                             confirmation_mail=_block(mail, a))).status_code == 200
        first = await _submit(mail, form, _who(1))
        assert [(r.status, r.skip_reason) for r in _rows(mail, a, form["id"])] == [
            ("skipped", "not_approved")]
        assert (await _approve(mail, _admin(a), form)).status_code == 200
        monkeypatch.setattr(get_settings(), "crm_forms_mail_orgs", "", raising=False)
        off = await _submit(mail, form, {**_who(2), "email": "ravi@shop.test"})
        monkeypatch.setattr(get_settings(), "crm_forms_mail_orgs", "*", raising=False)
        assert (await _patch(mail, _admin(a), form,
                             confirmation_mail=_block(mail, a, enabled=False))).status_code == 200
        disabled = await _submit(mail, form, {**_who(3), "email": "mina@shop.test"})
        assert len(_rows(mail, a, form["id"])) == 1
        assert first.content == off.content == disabled.content

    async def test_a_duplicate_and_a_honeypot_hit_queue_nothing(self, mail) -> None:
        a = mail.org_a
        form = await _mail_form(mail, a)
        who = _who(1)
        await _submit(mail, form, who)
        await _submit(mail, form, who)
        await _submit(mail, form, {**_who(2), "email": "ravi@shop.test"}, hp="bot")
        outcomes = [s.outcome for s in _q(mail, "SELECT outcome FROM crm_form_submissions "
                                                "WHERE form_id = CAST(:f AS uuid) "
                                                "ORDER BY created_at", f=form["id"])]
        assert outcomes == ["created", "duplicate"]
        assert [r.status for r in _rows(mail, a, form["id"])] == ["queued"]

    async def test_two_posts_at_once_of_one_address_queue_one_mail(self, mail) -> None:
        a = mail.org_a
        form = await _mail_form(mail, a)
        res = await asyncio.gather(_submit(mail, form, _who(1)), _submit(mail, form, _who(2)))
        assert [r.status_code for r in res] == [200, 200]
        assert sorted(r.status for r in _rows(mail, a, form["id"])) == ["queued", "skipped"]

    async def test_a_fault_in_the_enqueue_keeps_the_submission(self, mail, monkeypatch) -> None:
        from gateway.routes.crm import form_mail

        async def broken(*a: Any, **k: Any) -> Any:
            raise RuntimeError("boom")

        a = mail.org_a
        form = await _mail_form(mail, a)
        monkeypatch.setattr(form_mail, "_decide", broken)
        res = await _submit(mail, form, _who(1))
        assert res.status_code == 200 and res.json()["ok"] is True
        assert len(_q(mail, "SELECT id FROM crm_form_submissions WHERE form_id = CAST(:f AS uuid)",
                      f=form["id"])) == 1
        assert _rows(mail, a, form["id"]) == []

    async def test_company_b_reads_no_row_of_company_a(self, mail) -> None:
        from gateway.db import tenant_session

        from tests.unit._tenant_ladder import tenant_engine_scope

        a, b = mail.org_a, mail.org_b
        form = await _mail_form(mail, a)
        await _submit(mail, form, _who(1))
        assert len(_rows(mail, a)) == 1 and _rows(mail, b) == []
        async with tenant_engine_scope(_app_dsn(mail)), tenant_session(b) as db:
            seen = (await db.execute(text(f"SELECT count(*) FROM {_TABLE}"))).scalar_one()
        assert seen == 0

    def test_the_migration_replays_with_no_change(self, mail) -> None:
        _path, sql = _migration()

        def shape() -> tuple[Any, ...]:
            return tuple(_q(mail, (
                "SELECT (SELECT count(*) FROM pg_constraint WHERE conname LIKE 'crm_form_mails%' "
                "OR conname = 'crm_forms_confirmation_mail') AS checks, "
                "(SELECT count(*) FROM pg_indexes WHERE tablename = 'crm_form_mails') AS idx, "
                "(SELECT count(*) FROM pg_policies WHERE tablename = 'crm_form_mails' "
                "AND policyname <> 'r8_owner_parity') AS pol"))[0])

        before = shape()
        with mail.admin_engine.connect() as c:
            c.exec_driver_sql(sql)
            c.commit()
        assert shape() == before
        assert before[1] >= 5 and before[2] == 1


# ── 11. The mail that waits for a reconnect (UX-8, task 5018, FX-47) ────────


def _waiting(p: Any, org: str, form_id: str, *, mailbox: str, attempts: int = 2,
             code: str | None = "sign_in_failed", status: str = "queued",
             days: float = 0.0, address: str = "asha@shop.test") -> None:
    """One queue row of *form_id* in *org*, with its own submission, as the
    send job leaves it after *attempts* tries. A skipped row keeps no address."""
    from gateway import mail_suppression as ms

    skipped = status == "skipped"
    with p.admin_engine.begin() as c:
        sub = c.execute(text(
            "INSERT INTO crm_form_submissions (organization_id, form_id, outcome) "
            "VALUES (CAST(:o AS uuid), CAST(:f AS uuid), 'created') RETURNING id"),
            {"o": org, "f": form_id}).scalar()
        c.execute(text(
            f"INSERT INTO {_TABLE} (organization_id, form_id, submission_id, status, "
            "skip_reason, mailbox_account_id, to_address, address_hash, attempts, error_code, "
            "created_at) VALUES (CAST(:o AS uuid), CAST(:f AS uuid), :s, :st, :r, "
            "CAST(:m AS uuid), :a, :h, :n, :code, now() - make_interval(secs => :age))"),
            {"o": org, "f": form_id, "s": sub, "st": status,
             "r": "cap_mailbox" if skipped else None, "m": mailbox,
             "a": None if skipped else address,
             "h": None if skipped else ms.address_hash(org, address),
             "n": attempts, "code": code, "age": days * 86400 + 60})


async def _count(p: Any, org: str, member: str) -> list[dict[str, Any]]:
    """``form_mail.waiting_for_reconnect`` as the app role, in *org*."""
    from gateway.db import tenant_session
    from gateway.routes.crm import form_mail

    from tests.unit._tenant_ladder import tenant_engine_scope

    async with tenant_engine_scope(_app_dsn(p)), tenant_session(org) as db:
        return await form_mail.waiting_for_reconnect(db, org, member, limit=10)


def _waits(answer: dict[str, Any]) -> list[dict[str, Any]]:
    return [i for i in answer["items"] if i["id"].startswith("crm_forms:mail_wait:")]


#: A sync error that ``auth_failure.needs_reconnect`` reads as a sign-in failure.
SIGN_IN_ERROR = "Provider authentication failed"


def _box_state(p: Any, box: str, status: str, error: str | None) -> None:
    """Set the sync state of a mailbox, as the sync loop and the reconnect do."""
    _exec(p, "UPDATE email_accounts SET sync_status = :s, sync_error = :e "
             "WHERE id = CAST(:i AS uuid)", s=status, e=error, i=box)


def _broken(p: Any, box: str) -> None:
    """The mailbox needs a reconnect, by the rule of the Email page."""
    _box_state(p, box, "error", SIGN_IN_ERROR)


def _reconnect(p: Any, box: str) -> None:
    """The write of a reconnect in ``transport/oauth.py``."""
    _box_state(p, box, "idle", None)


def _emailer(email: str, org: str, *admin: str) -> Any:
    """A member with CRM and Email. *admin* adds the admin right."""
    return _principal(email, org, "feature:crm", "feature:email", *admin)


@_DB_GATE
class TestTheWaitingMail:
    """UX-8: the count of the mails that wait for a reconnect, and the bell
    row of the owner of the mailbox, as the app role with no BYPASSRLS. A
    mailbox counts only while ``needs_reconnect`` holds for it."""

    async def test_only_the_rows_that_wait_count(self, mail) -> None:
        a = mail.org_a
        form = await _form(mail, a)
        box = mail.box[a]
        _broken(mail, box)
        for n in range(2):
            _waiting(mail, a, form["id"], mailbox=box, address=f"w{n}@shop.test")
        # None of these count (criterion 3).
        _waiting(mail, a, form["id"], mailbox=box, attempts=1)
        _waiting(mail, a, form["id"], mailbox=box, code="mailbox_not_found")
        _waiting(mail, a, form["id"], mailbox=box, code=None)
        for status in ("sent", "failed", "dropped", "skipped", "sending"):
            _waiting(mail, a, form["id"], mailbox=box, status=status)
        _waiting(mail, a, form["id"], mailbox=box, days=7.0)
        assert len(_rows(mail, a, form["id"])) == 11, "non-vacuity: each row is real"

        (got,) = await _count(mail, a, _admin_email(a))
        assert (got["mailbox_id"], got["waiting"]) == (box, 2)
        assert got["address"].startswith("box-") and set(got) == {
            "mailbox_id", "address", "waiting", "last_at"}

    async def test_a_healthy_mailbox_gives_no_row(self, mail) -> None:
        """``sign_in_failed`` also marks a timeout, a 429 or a 5xx, and a claim
        counts a pause. With a mailbox that signs in, nothing counts."""
        a = mail.org_a
        form = await _form(mail, a)
        box = mail.box[a]
        # Two short faults, then pauses and one fault.
        _waiting(mail, a, form["id"], mailbox=box, attempts=2, address="t1@shop.test")
        _waiting(mail, a, form["id"], mailbox=box, attempts=6, address="t2@shop.test")
        for status, error in (("idle", None), ("syncing", None),
                              ("error", "Server error '503 Service Unavailable'"),
                              ("error", "Client error '429 Too Many Requests'")):
            _box_state(mail, box, status, error)
            assert await _count(mail, a, _admin_email(a)) == [], (status, error)
        _broken(mail, box)
        (got,) = await _count(mail, a, _admin_email(a))
        assert got["waiting"] == 2, "non-vacuity: the same rows count for a box that needs it"

    async def test_the_other_org_the_other_member_and_a_shared_box_give_nothing(
            self, mail) -> None:
        a, b = mail.org_a, mail.org_b
        form_a, form_b = await _form(mail, a), await _form(mail, b)
        # Company B: its own admin, and a box in company B under my address.
        _waiting(mail, b, form_b["id"], mailbox=mail.box[b])
        mine_in_b = _mailbox(mail, b, _admin_email(a))
        _waiting(mail, b, form_b["id"], mailbox=mine_in_b)
        # Another member of my org, and a shared box that I connected.
        theirs = _mailbox(mail, a, _other_admin_email(a))
        _waiting(mail, a, form_a["id"], mailbox=theirs)
        shared = _mailbox(mail, a, _admin_email(a), shared=True)
        _waiting(mail, a, form_a["id"], mailbox=shared)
        for box in (mail.box[b], mine_in_b, theirs, shared):
            _broken(mail, box)

        assert await _count(mail, a, _admin_email(a)) == [], "nothing of mine waits in A"
        (other,) = await _count(mail, a, _other_admin_email(a))
        assert other["mailbox_id"] == theirs
        (own_b,) = await _count(mail, b, _admin_email(b))
        assert own_b["mailbox_id"] == mail.box[b]
        # My address in company B reads only through company B.
        (in_b,) = await _count(mail, b, _admin_email(a))
        assert in_b["mailbox_id"] == mine_in_b

    async def test_the_owner_gets_one_bell_row_and_nobody_else_does(
            self, mail, monkeypatch) -> None:
        from tests.unit.test_crm_form_bell_r8 import _needs

        a, b = mail.org_a, mail.org_b
        form = await _form(mail, a)
        box = mail.box[a]
        _broken(mail, box)
        for n in range(2):
            _waiting(mail, a, form["id"], mailbox=box, address=f"visitor{n}@shop.test")
        address = _q(mail, "SELECT email_address FROM email_accounts "
                           "WHERE id = CAST(:i AS uuid)", i=box)[0].email_address
        owner = _emailer(_admin_email(a), a, "admin:access:manage")

        answer = await _needs(mail, owner)
        assert answer["sources"]["crm_forms"] == "ok"
        (row,) = _waits(answer)
        assert row["id"] == f"crm_forms:mail_wait:{box}"
        assert row["title"] == "Reconnect your mailbox. 2 thank-you mails wait."
        assert (row["detail"], row["href"]) == (address, f"/email?account={box}")
        stored = {r.to_address for r in _rows(mail, a, form["id"])}
        assert stored == {"visitor0@shop.test", "visitor1@shop.test"}
        assert not any(s in str(row) for s in stored), "no visitor address"
        assert "visitor" not in str(row) and SUBJECT not in str(row) and BODY not in str(row)

        # The owner without the Email app, an admin who does not own the box,
        # and company B see no wait row.
        assert _waits(await _needs(mail, _admin(a))) == []
        assert _waits(await _needs(mail, _emailer(
            _other_admin_email(a), a, "admin:access:manage"))) == []
        assert _waits(await _needs(mail, _emailer(_admin_email(b), b))) == []
        # With the mail flag off, the row goes.
        monkeypatch.setattr(get_settings(), "crm_forms_mail_orgs", "", raising=False)
        assert _waits(await _needs(mail, owner)) == []

    async def test_a_member_with_no_admin_right_gets_the_row_of_own_box(self, mail) -> None:
        from tests.unit.test_crm_form_bell_r8 import _needs

        a = mail.org_a
        form = await _form(mail, a)
        box = _mailbox(mail, a, _rep_email(a))
        _broken(mail, box)
        _waiting(mail, a, form["id"], mailbox=box, attempts=5)
        (row,) = _waits(await _needs(mail, _emailer(_rep_email(a), a)))
        assert row["id"] == f"crm_forms:mail_wait:{box}"
        assert row["title"] == "Reconnect your mailbox. 1 thank-you mail waits."
        assert _waits(await _needs(mail, _emailer(_admin_email(a), a))) == []

    async def test_a_reconnect_or_a_send_clears_the_row_at_once(self, mail) -> None:
        from tests.unit.test_crm_form_bell_r8 import _needs

        a = mail.org_a
        form = await _form(mail, a)
        box = mail.box[a]
        owner = _emailer(_admin_email(a), a)
        _broken(mail, box)
        _waiting(mail, a, form["id"], mailbox=box)
        assert len(_waits(await _needs(mail, owner))) == 1
        _reconnect(mail, box)
        assert _waits(await _needs(mail, owner)) == [], "the reconnect ends the row"
        assert len(_rows(mail, a, form["id"])) == 1, "the mail still waits for its try"
        _broken(mail, box)
        assert len(_waits(await _needs(mail, owner))) == 1
        _exec(mail, f"UPDATE {_TABLE} SET status = 'sent', error_code = NULL "
                    "WHERE organization_id = CAST(:o AS uuid)", o=a)
        assert _waits(await _needs(mail, owner)) == []
