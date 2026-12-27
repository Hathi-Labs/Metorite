"""WS-17 SG-2 — the signature settings table and the resolver under FORCE RLS (R8).

Spec: ``project-docs/specs/email_app_master_plan.md`` §23.2 (D-EM-64,
D-EM-66, D-EM-71), §23.3.3, §23.4 and §23.7.

Runs against a REAL Postgres, through the phase-4-promoted catalog of
``test_h3_rls_promotion_rehearsal.py``, as the non-privileged app role (no
superuser, no BYPASSRLS). It pins:

* ``email_signature_settings`` has ENABLE and FORCE row level security and one
  policy. Organization B cannot read a row of organization A, and the table
  refuses a row stamped with another org (WITH CHECK).
* The CHECKs hold the modes, the layouts and the reply modes, and a row goes
  with its mailbox (ON DELETE CASCADE).
* The resolver's SQL on a real database: a mailbox with no row gives the
  stored bytes unchanged, with the flag off and on (rule 7). A template row
  renders while the flag holds the org, and a row of another org is never
  read. The settings GET and the PUT answer carry the same bytes as main.
* The writer of SG-3a (``signature_settings.py``, §23.3.10) on a real
  database. Organization A cannot write or read a row of organization B. A
  ``send`` grantee of a shared mailbox reads the row and cannot write it. The
  writer refuses an image address of another org, and a value that a CHECK
  refuses is a 422 that writes nothing. The tenant comes from the bound
  session, and the send carries what the PUT answered.

Each database class skips cleanly without ``TENANT_LADDER_DATABASE_URL``
(``_DB_GATE``). The migration check and the CI list check need no database.
The migration is found by CONTENT, never by number (R1).
"""
from __future__ import annotations

import asyncio
import json
import uuid
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from acb_auth.permissions import EffectiveAccess
from acb_auth.roles import UserContext, UserRole
from acb_common import get_settings
from acb_common.db import bind_tenant, release_tenant
from fastapi import HTTPException
from gateway.routes.email import AssistantSettingsModel, signature_render
from gateway.routes.email import signature as sig
from gateway.routes.email import signature_settings as writer
from gateway.routes.email.automation import assistant as assistant_mod
from gateway.routes.email.automation import drafting
from gateway.routes.email.core import _tenant_session
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from tests.unit import _r8_lists as r8_lists
from tests.unit._tenant_ladder import exec_ladder_files, tenant_engine_scope
from tests.unit.test_email_scheduler_tenancy import _assert_non_priv, _seed_account

# ``promoted`` and ``app_engine`` are used by name for fixture injection, so
# the import is load-bearing even though it reads as unused.
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

_ROOT = Path(__file__).resolve().parents[2]
_FIELDS = {"name": "Jane Doe", "title": "Head of Sales", "company": "Acme Works",
           "phone": "+91 98450 12345"}
_STORED = "-- \nJane Doe\nAcme Works ✓"


def _migration() -> str:
    [path] = [
        p for p in (_ROOT / "infra" / "postgres").glob("[0-9]*_*.sql")
        if "CREATE TABLE IF NOT EXISTS email_signature_settings"
        in p.read_text(encoding="utf-8")
    ]
    return path.read_text(encoding="utf-8")


def test_the_migration_is_tenant_scoped_with_force_rls() -> None:
    body = _migration()
    assert "ALTER TABLE email_signature_settings ENABLE ROW LEVEL SECURITY" in body
    assert "ALTER TABLE email_signature_settings FORCE  ROW LEVEL SECURITY" in body
    assert "USING      (organization_id = current_setting('app.tenant_id', true)::uuid)" in body
    assert "WITH CHECK (organization_id = current_setting('app.tenant_id', true)::uuid)" in body
    assert "account_id       UUID NOT NULL REFERENCES email_accounts (id) ON DELETE CASCADE" in body
    assert "mode IN ('custom', 'template', 'company')" in body
    assert "reply_mode IN ('full', 'short', 'none')" in body
    assert "reply_mode       TEXT NOT NULL DEFAULT 'full'" in body
    # Rule 7: no backfill, and the old store stays as it is.
    assert "INSERT INTO" not in body and "UPDATE " not in body
    assert "email_assistant_settings ADD" not in body and "DROP COLUMN" not in body


def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    """An R8 suite that CI does not list still skips in silence when the
    database gate is disarmed. Match the argument line, not a mention. The
    release gate in deploy.yml holds a copy of the list."""
    for name in ("pr-check.yml", "deploy.yml"):
        assert "tests/unit/test_email_signature_settings_r8.py" in r8_lists.must_run(), name


def _app_dsn(promoted) -> str:  # noqa: F811
    return promoted.app_url.render_as_string(hide_password=False)


def _seed_settings(admin_engine, *, org: str, account_id: str, mode: str = "template",
                   layout: str | None = "classic", reply_mode: str = "full",
                   fields: dict | None = None) -> None:
    with admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO email_signature_settings (account_id, organization_id, mode, "
            "layout, fields, reply_mode) VALUES (CAST(:a AS uuid), CAST(:o AS uuid), "
            ":m, :l, CAST(:f AS jsonb), :r)"),
            {"a": account_id, "o": org, "m": mode, "l": layout,
             "f": json.dumps(_FIELDS if fields is None else fields), "r": reply_mode})


def _seed_stored(admin_engine, *, org: str, account_id: str, signature: str | None) -> None:
    with admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO email_assistant_settings (account_id, signature, organization_id) "
            "VALUES (CAST(:a AS uuid), :s, CAST(:o AS uuid))"),
            {"a": account_id, "s": signature, "o": org})


def _box(promoted) -> tuple[str, str]:  # noqa: F811
    owner = f"owner-{uuid.uuid4().hex[:8]}@sg2.test"
    return owner, _seed_account(promoted.admin_engine, org=promoted.org_b, owner=owner)


def _flag(monkeypatch, value: str) -> None:
    monkeypatch.setattr(get_settings(), "email_signature_templates_orgs", value,
                        raising=False)


async def _resolve(promoted, org: str, account_id: str, kind: str) -> str:  # noqa: F811
    token = bind_tenant(org)
    try:
        async with tenant_engine_scope(_app_dsn(promoted)), _tenant_session() as db:
            return await sig.resolve_signature(db, account_id, kind)
    finally:
        release_tenant(token)


@_DB_GATE
class TestTheTableUnderForceRls:

    def test_the_catalog_forces_rls_with_one_policy(self, promoted, app_engine):  # noqa: F811
        with promoted.admin_engine.connect() as c:
            row = c.execute(text(
                "SELECT relrowsecurity, relforcerowsecurity FROM pg_class "
                "WHERE oid = 'email_signature_settings'::regclass")).one()
            policies = c.execute(text(
                "SELECT policyname FROM pg_policies "
                "WHERE policyname <> 'r8_owner_parity' AND tablename = 'email_signature_settings'")).scalars().all()
        assert tuple(row) == (True, True)
        assert policies == ["email_signature_settings_tenant_isolation"]

    def test_org_b_cannot_read_a_row_of_org_a(self, promoted, app_engine):  # noqa: F811
        _assert_non_priv(app_engine)
        owner = f"owner-{uuid.uuid4().hex[:8]}@sg2.test"
        acc = _seed_account(promoted.admin_engine, org=promoted.org_a, owner=owner)
        _seed_settings(promoted.admin_engine, org=promoted.org_a, account_id=acc)
        query = text("SELECT count(*) FROM email_signature_settings "
                     "WHERE account_id = CAST(:a AS uuid)")
        for org, want in ((promoted.org_b, 0), (promoted.org_a, 1)):
            with app_engine.begin() as c:
                c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": org})
                assert c.execute(query, {"a": acc}).scalar_one() == want, org

    def test_a_row_stamped_with_another_org_is_refused(self, promoted, app_engine):  # noqa: F811
        _, acc = _box(promoted)
        with app_engine.begin() as c:
            c.execute(text("SELECT set_config('app.tenant_id', :o, true)"),
                      {"o": promoted.org_b})
            with pytest.raises(DBAPIError):
                c.execute(text(
                    "INSERT INTO email_signature_settings (account_id, organization_id) "
                    "VALUES (CAST(:a AS uuid), CAST(:o AS uuid))"),
                    {"a": acc, "o": promoted.org_a})

    def test_a_new_row_is_custom_and_full_by_default(self, promoted, app_engine):  # noqa: F811
        _, acc = _box(promoted)
        with app_engine.begin() as c:
            c.execute(text("SELECT set_config('app.tenant_id', :o, true)"),
                      {"o": promoted.org_b})
            c.execute(text("INSERT INTO email_signature_settings (account_id) "
                           "VALUES (CAST(:a AS uuid))"), {"a": acc})
            row = c.execute(text(
                "SELECT organization_id::text, mode, layout, fields, reply_mode "
                "FROM email_signature_settings WHERE account_id = CAST(:a AS uuid)"),
                {"a": acc}).one()
        assert tuple(row) == (promoted.org_b, "custom", None, {}, "full")

    @pytest.mark.parametrize(("column", "value"), [
        ("mode", "'html'"), ("reply_mode", "'half'"), ("layout", "'fancy'"),
        ("fields", "'[]'::jsonb"), ("fields", "'\"x\"'::jsonb"),
    ])
    def test_the_checks_refuse_a_bad_row(self, promoted, app_engine, column, value):  # noqa: F811
        _, acc = _box(promoted)
        with promoted.admin_engine.begin() as c, pytest.raises(DBAPIError):
            c.execute(text(
                f"INSERT INTO email_signature_settings (account_id, organization_id, "
                f"{column}) VALUES (CAST(:a AS uuid), CAST(:o AS uuid), {value})"),
                {"a": acc, "o": promoted.org_b})

    def test_a_template_needs_a_layout(self, promoted, app_engine):  # noqa: F811
        _, acc = _box(promoted)
        with pytest.raises(DBAPIError):
            _seed_settings(promoted.admin_engine, org=promoted.org_b, account_id=acc,
                           layout=None)

    def test_the_row_goes_with_its_mailbox(self, promoted, app_engine):  # noqa: F811
        _, acc = _box(promoted)
        _seed_settings(promoted.admin_engine, org=promoted.org_b, account_id=acc)
        with promoted.admin_engine.begin() as c:
            c.execute(text("DELETE FROM email_accounts WHERE id = CAST(:a AS uuid)"),
                      {"a": acc})
            left = c.execute(text(
                "SELECT count(*) FROM email_signature_settings "
                "WHERE account_id = CAST(:a AS uuid)"), {"a": acc}).scalar_one()
        assert left == 0


@_DB_GATE
class TestTheResolverOnRealSql:

    @pytest.mark.parametrize("flag", ["", "*"])
    async def test_no_row_resolves_to_the_stored_bytes(
        self, promoted, app_engine, monkeypatch, flag,  # noqa: F811
    ):
        _flag(monkeypatch, flag)
        _, acc = _box(promoted)
        _seed_stored(promoted.admin_engine, org=promoted.org_b, account_id=acc,
                     signature=_STORED)
        for kind in sig.SIGNATURE_KINDS:
            assert await _resolve(promoted, promoted.org_b, acc, kind) == _STORED
        _, bare = _box(promoted)
        assert await _resolve(promoted, promoted.org_b, bare, "new") == ""

    async def test_with_the_flag_off_a_template_row_is_not_read(
        self, promoted, app_engine, monkeypatch,  # noqa: F811
    ):
        _flag(monkeypatch, "")
        _, acc = _box(promoted)
        _seed_stored(promoted.admin_engine, org=promoted.org_b, account_id=acc,
                     signature=_STORED)
        _seed_settings(promoted.admin_engine, org=promoted.org_b, account_id=acc,
                       reply_mode="none")
        for kind in sig.SIGNATURE_KINDS:
            assert await _resolve(promoted, promoted.org_b, acc, kind) == _STORED

    async def test_a_template_row_renders_while_the_flag_holds_the_org(
        self, promoted, app_engine, monkeypatch,  # noqa: F811
    ):
        _flag(monkeypatch, promoted.org_b)
        _, acc = _box(promoted)
        _seed_stored(promoted.admin_engine, org=promoted.org_b, account_id=acc,
                     signature=_STORED)
        _seed_settings(promoted.admin_engine, org=promoted.org_b, account_id=acc,
                       reply_mode="short")
        full = signature_render.render("classic", _FIELDS)[0]
        short = signature_render.render("compact", _FIELDS)[0]
        assert await _resolve(promoted, promoted.org_b, acc, "new") == full
        assert await _resolve(promoted, promoted.org_b, acc, "reply") == short
        assert await _resolve(promoted, promoted.org_b, acc, "forward") == short
        # The flag names org B only, so org A reads the stored bytes.
        _flag(monkeypatch, promoted.org_a)
        assert await _resolve(promoted, promoted.org_b, acc, "new") == _STORED

    async def test_a_row_of_another_org_is_never_read(
        self, promoted, app_engine, monkeypatch,  # noqa: F811
    ):
        _flag(monkeypatch, "*")
        owner = f"owner-{uuid.uuid4().hex[:8]}@sg2.test"
        acc = _seed_account(promoted.admin_engine, org=promoted.org_a, owner=owner)
        _seed_stored(promoted.admin_engine, org=promoted.org_a, account_id=acc,
                     signature=_STORED)
        _seed_settings(promoted.admin_engine, org=promoted.org_a, account_id=acc)
        assert await _resolve(promoted, promoted.org_a, acc, "new") == (
            signature_render.render("classic", _FIELDS)[0])
        assert await _resolve(promoted, promoted.org_b, acc, "new") == ""

    @pytest.mark.parametrize("stored", [None, "", _STORED, "<p>Jane <b>Doe</b></p>"])
    async def test_rule_7_the_draft_readers_and_the_settings_answers(
        self, promoted, app_engine, monkeypatch, stored,  # noqa: F811
    ):
        """No row and the flag off: each reader gets the stored bytes, as on
        main. The GET and the PUT answer carry them too. One change from main:
        for a NULL signature the GET answers ``""``, where main answered
        ``null``. Every reader maps both to ``""`` (§23.6)."""
        _flag(monkeypatch, "")
        owner, acc = _box(promoted)
        _seed_stored(promoted.admin_engine, org=promoted.org_b, account_id=acc,
                     signature=stored)
        main = stored or ""
        user = UserContext(
            email=owner, role=UserRole.EMPLOYEE, organization_id=promoted.org_b,
            access=EffectiveAccess(role_granted=frozenset({"feature:email"})))
        token = bind_tenant(promoted.org_b)
        try:
            async with tenant_engine_scope(_app_dsn(promoted)):
                async with _tenant_session() as db:
                    drafted = drafting.draft_form(
                        await drafting._account_forms(db, acc), "", "reply")
                    _, about_forms = await assistant_mod._load_assistant_about(db, acc)
                got = await assistant_mod.get_assistant_settings(account_id=acc, user=user)
                put = await assistant_mod.put_assistant_settings(
                    AssistantSettingsModel(account_id=acc, signature=main), user=user)
        finally:
            release_tenant(token)
        assert drafted == about_forms.of("reply") == main
        assert got["signature"] == main
        assert got["signature_text"] == put["signature_text"] == sig.signature_text(main)
        # SG-5b: with the flag off, the text of a reply and of a forward is
        # the text of new mail.
        for body in (got, put):
            assert {body[f"signature_text_{k}"] for k in ("reply", "forward")} == {
                body["signature_text"]}

    async def test_the_settings_answers_seed_the_template_text(
        self, promoted, app_engine, monkeypatch,  # noqa: F811
    ):
        """With the flag on, the editor keeps the stored free HTML, and the
        composer seeds the text of the layout signature."""
        _flag(monkeypatch, "*")
        owner, acc = _box(promoted)
        _seed_stored(promoted.admin_engine, org=promoted.org_b, account_id=acc,
                     signature=_STORED)
        _seed_settings(promoted.admin_engine, org=promoted.org_b, account_id=acc)
        user = UserContext(
            email=owner, role=UserRole.EMPLOYEE, organization_id=promoted.org_b,
            access=EffectiveAccess(role_granted=frozenset({"feature:email"})))
        token = bind_tenant(promoted.org_b)
        try:
            async with tenant_engine_scope(_app_dsn(promoted)):
                got = await assistant_mod.get_assistant_settings(account_id=acc, user=user)
        finally:
            release_tenant(token)
        assert got["signature"] == _STORED
        assert got["signature_text"] == signature_render.render("classic", _FIELDS)[1]

    @pytest.mark.parametrize("reply_mode", ["full", "short", "none"])
    async def test_the_settings_answers_carry_the_text_of_a_reply_and_a_forward(
        self, promoted, app_engine, monkeypatch, reply_mode,  # noqa: F811
    ):
        """SG-5b, §23.3.6 decision 11. The GET and the PUT give the text of
        each kind, and the text of new mail stays the full layout."""
        _flag(monkeypatch, "*")
        owner, acc = _box(promoted)
        _seed_settings(promoted.admin_engine, org=promoted.org_b, account_id=acc,
                       reply_mode=reply_mode)
        user = UserContext(
            email=owner, role=UserRole.EMPLOYEE, organization_id=promoted.org_b,
            access=EffectiveAccess(role_granted=frozenset({"feature:email"})))
        token = bind_tenant(promoted.org_b)
        try:
            async with tenant_engine_scope(_app_dsn(promoted)):
                got = await assistant_mod.get_assistant_settings(account_id=acc, user=user)
                put = await assistant_mod.put_assistant_settings(
                    AssistantSettingsModel(account_id=acc, signature=_STORED), user=user)
        finally:
            release_tenant(token)
        full = signature_render.render("classic", _FIELDS)[1]
        short = signature_render.render(signature_render.SHORT_LAYOUT, _FIELDS)[1]
        assert full != short
        want = {"full": full, "short": short, "none": ""}[reply_mode]
        for body in (got, put):
            assert (body["signature_text"], body["signature_text_reply"],
                    body["signature_text_forward"]) == (full, want, want)
        # Each form that a stored draft can hold, in every mode. The PUT stored
        # the free signature, so its answer names that one too.
        assert got["signature_texts_held"] == [full, short]
        assert put["signature_texts_held"] == [full, short, sig.signature_text(_STORED)]


# ── The writer of SG-3a (§23.3.10) ──────────────────────────────────────────

_BASE = "https://api.sg3a.test"
_TOKEN = "B" * 43


def _member(owner: str, org: str) -> UserContext:
    return UserContext(
        email=owner, role=UserRole.EMPLOYEE, organization_id=org,
        access=EffectiveAccess(role_granted=frozenset({"feature:email"})))


def _body(account_id: str, **over) -> writer.SignatureSettingsRequest:
    return writer.SignatureSettingsRequest(**{
        "account_id": account_id, "mode": "template", "layout": "classic",
        "fields": dict(_FIELDS), "reply_mode": "full", **over})


def _logo(org: str) -> dict:
    return {"url": f"{_BASE}/email/signature-image/{org}/{_TOKEN}.png",
            "width": 120, "height": 60}


async def _as(promoted, org: str, call):  # noqa: F811
    """Run ``call`` as a request bound to ``org``, through the app role."""
    token = bind_tenant(org)
    try:
        async with tenant_engine_scope(_app_dsn(promoted)):
            return await call()
    finally:
        release_tenant(token)


def _row(admin_engine, account_id: str):
    with admin_engine.connect() as c:
        row = c.execute(text(
            "SELECT organization_id::text, mode, layout, fields, reply_mode, "
            "created_at, updated_at FROM email_signature_settings "
            "WHERE account_id = CAST(:a AS uuid)"), {"a": account_id}).first()
    return tuple(row) if row else None


@_DB_GATE
class TestTheWriterOnRealSql:

    async def test_a_put_stores_the_row_of_the_bound_tenant_and_the_send_carries_it(
        self, promoted, app_engine, monkeypatch,  # noqa: F811
    ):
        _assert_non_priv(app_engine)
        _flag(monkeypatch, promoted.org_b)
        monkeypatch.setenv("GATEWAY_PUBLIC_URL", _BASE)
        owner, acc = _box(promoted)
        _seed_stored(promoted.admin_engine, org=promoted.org_b, account_id=acc,
                     signature=_STORED)
        me = _member(owner, promoted.org_b)
        fields = {**_FIELDS, "logo": _logo(promoted.org_b)}
        put = await _as(promoted, promoted.org_b, lambda: writer.put_signature_settings(
            _body(acc, fields=fields, reply_mode="short"), user=me))
        html, text_form = signature_render.render("classic", fields)
        assert (put["html"], put["text"]) == (html, text_form)
        assert _logo(promoted.org_b)["url"] in put["html"]
        org, mode, layout, stored, reply_mode, created, updated = _row(
            promoted.admin_engine, acc)
        assert (org, mode, layout, stored, reply_mode) == (
            promoted.org_b, "template", "classic", fields, "short")
        assert await _resolve(promoted, promoted.org_b, acc, "new") == put["html"]
        got = await _as(promoted, promoted.org_b, lambda: writer.get_signature_settings(
            account_id=acc, user=me))
        assert (got["mode"], got["layout"], got["fields"], got["reply_mode"]) == (
            "template", "classic", fields, "short")
        assert got["image_upload"] is True
        # A second PUT updates the one row, and moves updated_at only.
        await _as(promoted, promoted.org_b, lambda: writer.put_signature_settings(
            _body(acc, mode="custom", reply_mode="none"), user=me))
        after = _row(promoted.admin_engine, acc)
        assert after[1] == "custom" and after[4] == "none"
        assert after[5] == created and after[6] >= updated
        assert await _resolve(promoted, promoted.org_b, acc, "new") == _STORED

    async def test_org_a_cannot_write_or_read_a_row_of_org_b(
        self, promoted, app_engine, monkeypatch,  # noqa: F811
    ):
        """The same member in two organizations. Bound to A, a PUT and a GET
        of the mailbox of B answer 404, and B's row does not change. A PUT
        of the member's mailbox in A writes a row of A only."""
        _flag(monkeypatch, "*")
        owner, acc_b = _box(promoted)
        _seed_settings(promoted.admin_engine, org=promoted.org_b, account_id=acc_b,
                       reply_mode="short")
        acc_a = _seed_account(promoted.admin_engine, org=promoted.org_a, owner=owner)
        before = _row(promoted.admin_engine, acc_b)
        me_in_a = _member(owner, promoted.org_a)
        for call in (
            lambda: writer.put_signature_settings(
                _body(acc_b, mode="custom", reply_mode="none"), user=me_in_a),
            lambda: writer.get_signature_settings(account_id=acc_b, user=me_in_a),
        ):
            with pytest.raises(HTTPException) as caught:
                await _as(promoted, promoted.org_a, call)
            assert caught.value.status_code == 404
        assert _row(promoted.admin_engine, acc_b) == before
        put = await _as(promoted, promoted.org_a, lambda: writer.put_signature_settings(
            _body(acc_a), user=me_in_a))
        assert put["account_id"] == acc_a
        assert _row(promoted.admin_engine, acc_a)[0] == promoted.org_a
        assert _row(promoted.admin_engine, acc_b) == before

    async def test_a_member_with_no_send_access_gets_404(
        self, promoted, app_engine, monkeypatch,  # noqa: F811
    ):
        _flag(monkeypatch, "*")
        _, acc = _box(promoted)
        stranger = _member(f"stranger-{uuid.uuid4().hex[:8]}@sg2.test", promoted.org_b)
        for call in (
            lambda: writer.put_signature_settings(_body(acc), user=stranger),
            lambda: writer.get_signature_settings(account_id=acc, user=stranger),
        ):
            with pytest.raises(HTTPException) as caught:
                await _as(promoted, promoted.org_b, call)
            assert caught.value.status_code == 404
        assert _row(promoted.admin_engine, acc) is None

    async def test_a_send_grantee_of_a_shared_mailbox_reads_but_cannot_write(
        self, promoted, app_engine, monkeypatch,  # noqa: F811
    ):
        """``shared_mailbox.md`` §4.3: a ``send`` member may not change the
        signature. The PUT needs ``manage``, so the ``send`` grantee gets 404
        and the row does not change. The GET needs ``send``, so the same
        grantee reads the row. A ``manage`` grantee writes it."""
        _flag(monkeypatch, "*")
        monkeypatch.setattr(get_settings(), "email_shared_mailbox", True, raising=False)
        tag = uuid.uuid4().hex[:8]
        sender, manager = f"sam-{tag}@sg3a.test", f"mia-{tag}@sg3a.test"
        with promoted.admin_engine.begin() as c:
            acc = str(c.execute(text(
                "INSERT INTO email_accounts (user_id, provider, email_address, "
                "credentials_encrypted, initial_sync_done, organization_id, shared_since) "
                "VALUES (:u, 'microsoft', :a, 'x', true, CAST(:o AS uuid), now()) "
                "RETURNING id"),
                {"u": f"own-{tag}@sg3a.test", "a": f"sales-{tag}@sg3a.test",
                 "o": promoted.org_b}).scalar_one())
            for subject, level in ((sender, "send"), (manager, "manage")):
                c.execute(text(
                    "INSERT INTO email_mailbox_grants (organization_id, account_id, "
                    "subject, level, created_by) VALUES (CAST(:o AS uuid), "
                    "CAST(:a AS uuid), :s, :l, 'admin@sg3a.test')"),
                    {"o": promoted.org_b, "a": acc, "s": subject, "l": level})
        try:
            _seed_settings(promoted.admin_engine, org=promoted.org_b, account_id=acc,
                           reply_mode="short")
            before = _row(promoted.admin_engine, acc)
            with pytest.raises(HTTPException) as caught:
                await _as(promoted, promoted.org_b, lambda: writer.put_signature_settings(
                    _body(acc, mode="custom", reply_mode="none"),
                    user=_member(sender, promoted.org_b)))
            assert caught.value.status_code == 404
            assert _row(promoted.admin_engine, acc) == before
            got = await _as(promoted, promoted.org_b, lambda: writer.get_signature_settings(
                account_id=acc, user=_member(sender, promoted.org_b)))
            assert (got["mode"], got["reply_mode"]) == ("template", "short")
            put = await _as(promoted, promoted.org_b, lambda: writer.put_signature_settings(
                _body(acc, mode="custom", reply_mode="none"),
                user=_member(manager, promoted.org_b)))
            assert (put["mode"], put["reply_mode"]) == ("custom", "none")
            assert _row(promoted.admin_engine, acc)[1:5] == (
                "custom", "classic", _FIELDS, "none")
        finally:
            # The grants and the signature row go with the mailbox (ON DELETE CASCADE).
            with promoted.admin_engine.begin() as c:
                c.execute(text("DELETE FROM email_accounts WHERE id = CAST(:a AS uuid)"),
                          {"a": acc})

    async def test_an_image_address_of_another_org_is_a_422(
        self, promoted, app_engine, monkeypatch,  # noqa: F811
    ):
        _flag(monkeypatch, "*")
        monkeypatch.setenv("GATEWAY_PUBLIC_URL", _BASE)
        owner, acc = _box(promoted)
        me = _member(owner, promoted.org_b)
        for key in ("logo", "photo"):
            body = _body(acc, fields={**_FIELDS, key: _logo(promoted.org_a)})
            with pytest.raises(HTTPException) as caught:
                await _as(promoted, promoted.org_b,
                          lambda body=body: writer.put_signature_settings(body, user=me))
            assert caught.value.status_code == 422
            assert "not an image of your organization" in caught.value.detail
        assert _row(promoted.admin_engine, acc) is None

    async def test_a_value_that_a_check_refuses_is_a_422_that_writes_nothing(
        self, promoted, app_engine, monkeypatch,  # noqa: F811
    ):
        """Postgres writes ``1e300`` with every digit, so 60 of them pass the
        bound of the model and fail the CHECK on ``octet_length(fields::text)``."""
        _flag(monkeypatch, "*")
        owner, acc = _box(promoted)
        body = _body(acc, mode="custom", layout=None, fields={"x": [1e300] * 60})
        with pytest.raises(HTTPException) as caught:
            await _as(promoted, promoted.org_b, lambda: writer.put_signature_settings(
                body, user=_member(owner, promoted.org_b)))
        assert (caught.value.status_code, caught.value.detail) == (422, writer.TOO_LARGE)
        assert _row(promoted.admin_engine, acc) is None

    async def test_with_the_flag_off_nothing_writes_the_table(
        self, promoted, app_engine, monkeypatch,  # noqa: F811
    ):
        _flag(monkeypatch, promoted.org_a)
        owner, acc = _box(promoted)
        _seed_stored(promoted.admin_engine, org=promoted.org_b, account_id=acc,
                     signature=_STORED)
        with pytest.raises(HTTPException) as caught:
            await _as(promoted, promoted.org_b, lambda: writer.put_signature_settings(
                _body(acc), user=_member(owner, promoted.org_b)))
        assert caught.value.status_code == 404
        assert _row(promoted.admin_engine, acc) is None
        for kind in sig.SIGNATURE_KINDS:
            assert await _resolve(promoted, promoted.org_b, acc, kind) == _STORED


# ── SG-3d: the earlier signatures of a mailbox (§23.3.10) ───────────────────


def _earlier(admin_engine, account_id: str):
    with admin_engine.connect() as c:
        return c.execute(text(
            "SELECT earlier_renders FROM email_signature_settings "
            "WHERE account_id = CAST(:a AS uuid)"), {"a": account_id}).scalar()


def _entry(**over) -> dict:
    return {"layout": "classic", "fields": {**_FIELDS, **over}}


def _earlier_migration() -> Path:
    [path] = [p for p in (_ROOT / "infra" / "postgres").glob("[0-9]*_*.sql")
              if "ADD COLUMN IF NOT EXISTS earlier_renders" in p.read_text(encoding="utf-8")]
    return path


def test_the_earlier_migration_is_expand_only() -> None:
    sql = "\n".join(line.split("--")[0] for line in _earlier_migration().read_text(
        encoding="utf-8").splitlines())
    assert "SET lock_timeout" in sql and "NOT VALID" in sql and "VALIDATE CONSTRAINT" in sql
    for word in ("DROP", "RENAME", "NOT NULL", "DEFAULT", "UPDATE ", "INSERT "):
        assert word not in sql.upper().replace("IF NOT EXISTS", ""), word


@_DB_GATE
class TestTheEarlierSignatures:

    def test_the_migration_runs_two_times(self, promoted):  # noqa: F811
        """From a table with no column, inside one transaction that rolls back."""
        with promoted.admin_engine.connect() as c:
            c.execute(text("ALTER TABLE email_signature_settings DROP COLUMN earlier_renders"))
            for _ in range(2):
                exec_ladder_files(c, [str(_earlier_migration())])
                assert tuple(c.execute(text(
                    "SELECT data_type, is_nullable, column_default"
                    " FROM information_schema.columns WHERE table_schema = 'public'"
                    " AND table_name = 'email_signature_settings'"
                    " AND column_name = 'earlier_renders'")).one()) == ("jsonb", "YES", None)
                assert c.execute(text(
                    "SELECT convalidated FROM pg_constraint WHERE conname ="
                    " 'email_signature_settings_earlier_renders'")).scalars().all() == [True]
            c.rollback()

    @pytest.mark.parametrize(("value", "ok"), [
        (None, True), ("[]", True), (json.dumps([{}] * 3), True),
        # Three entries of the most that the CHECK of ``fields`` lets in.
        (json.dumps([{"layout": "classic", "fields": {"x": "a" * 16375}}] * 3), True),
        (json.dumps([{}] * 4), False), ("{}", False), ('"x"', False), ("null", False),
        (json.dumps(["a" * 51200]), False),
    ])
    def test_the_check_holds_the_type_the_count_and_the_size(
            self, promoted, value, ok):  # noqa: F811
        _, acc = _box(promoted)
        _seed_settings(promoted.admin_engine, org=promoted.org_b, account_id=acc)

        def write() -> None:
            with promoted.admin_engine.begin() as c:
                c.execute(text("UPDATE email_signature_settings SET earlier_renders ="
                               " CAST(:v AS jsonb) WHERE account_id = CAST(:a AS uuid)"),
                          {"v": value, "a": acc})
        if ok:
            write()
        else:
            with pytest.raises(DBAPIError):
                write()

    async def _put(self, promoted, acc, owner, entry, **over):  # noqa: F811
        return await _as(promoted, promoted.org_b, lambda: writer.put_signature_settings(
            _body(acc, **{**entry, **over}), user=_member(owner, promoted.org_b)))

    async def test_an_edit_keeps_the_old_signature_of_the_bound_tenant(
        self, promoted, app_engine, monkeypatch,  # noqa: F811
    ):
        _assert_non_priv(app_engine)
        _flag(monkeypatch, "*")
        owner, acc = _box(promoted)
        entries = [_entry(title=f"Title {n}") for n in range(5)]
        await self._put(promoted, acc, owner, entries[0])
        await self._put(promoted, acc, owner, entries[0], reply_mode="short")
        assert _earlier(promoted.admin_engine, acc) is None
        for entry in entries[1:]:
            await self._put(promoted, acc, owner, entry)
        assert _earlier(promoted.admin_engine, acc) == entries[3:0:-1]
        with app_engine.begin() as c:
            c.execute(text("SELECT set_config('app.tenant_id', :o, true)"),
                      {"o": promoted.org_a})
            assert c.execute(text("SELECT count(*) FROM email_signature_settings "
                                  "WHERE account_id = CAST(:a AS uuid)"), {"a": acc}).scalar() == 0

    async def test_a_refused_save_keeps_the_list_and_the_row(
        self, promoted, app_engine, monkeypatch,  # noqa: F811
    ):
        _flag(monkeypatch, "*")
        owner, acc = _box(promoted)
        await self._put(promoted, acc, owner, _entry())
        before = _row(promoted.admin_engine, acc)
        with pytest.raises(HTTPException):
            await self._put(promoted, acc, owner,
                            {"fields": {**_FIELDS, "x": [1e300] * 60}}, mode="custom")
        assert _row(promoted.admin_engine, acc) == before
        assert _earlier(promoted.admin_engine, acc) is None

    async def test_old_code_keeps_the_list(self, promoted, app_engine, monkeypatch):  # noqa: F811
        """The upsert of main names its columns, so it never clears the list."""
        _flag(monkeypatch, "*")
        owner, acc = _box(promoted)
        await self._put(promoted, acc, owner, _entry())
        await self._put(promoted, acc, owner, _entry(title="Director"))
        with promoted.admin_engine.begin() as c:
            c.execute(text(
                "INSERT INTO email_signature_settings (account_id, organization_id, mode, layout,"
                " fields, reply_mode) VALUES (CAST(:a AS uuid), CAST(:o AS uuid), 'custom', NULL,"
                " '{}', 'full') ON CONFLICT (account_id) DO UPDATE SET mode = EXCLUDED.mode,"
                " layout = EXCLUDED.layout, fields = EXCLUDED.fields, reply_mode ="
                " EXCLUDED.reply_mode, updated_at = now()"), {"a": acc, "o": promoted.org_b})
        assert _earlier(promoted.admin_engine, acc) == [_entry()]

    @pytest.mark.parametrize("has_row", [True, False])
    async def test_two_saves_at_one_time_lose_no_signature(
        self, promoted, app_engine, monkeypatch, has_row,  # noqa: F811
    ):
        """The second save waits at the lock, and then it sees the first one."""
        _flag(monkeypatch, "*")
        owner, acc = _box(promoted)
        if has_row:
            await self._put(promoted, acc, owner, _entry())
        locked, go = asyncio.Event(), asyncio.Event()
        real, calls = sig._next_earlier, []

        def seen(before, **new):
            calls.append((before.mode, before.fields.get("title")))
            return real(before, **new)

        monkeypatch.setattr(sig, "_next_earlier", seen)

        async def save(title: str, hold: bool) -> None:
            async with _tenant_session() as db:
                if hold:
                    await db.execute(text(sig.LOCK_SETTINGS_SQL), {"aid": acc})
                    locked.set()
                    await go.wait()
                await sig.save_settings(db, acc, reply_mode="full", mode="template",
                                        **_entry(title=title))

        async def both() -> None:
            first = asyncio.create_task(save("First", True))
            await locked.wait()
            second = asyncio.create_task(save("Second", False))
            # The database says that the second save waits for the row.
            while not _waits(promoted.admin_engine):
                await asyncio.sleep(0.02)
            assert calls == []
            go.set()
            await asyncio.gather(first, second)

        await asyncio.wait_for(_as(promoted, promoted.org_b, both), 60)
        assert calls[1] == ("template", "First")
        assert _earlier(promoted.admin_engine, acc) == [
            _entry(title="First"), *([_entry()] if has_row else [])]


def _html(text_: str, pad: int = 0) -> str:
    """A pasted signature with an address. ``pad`` is the size of a link."""
    return "<br>".join(["<b>Jane Doe</b>", *text_.split("\n"), "jane@acme.test"]) + (
        f'<br><a href="https://x.test/{"a" * pad}">Site</a>' if pad else "")


@_DB_GATE
class TestTheEarlierPastedSignatures:
    """SG-3e: ``PUT /email/assistant/settings`` on the real table."""

    @pytest.fixture(autouse=True)
    def _on(self, monkeypatch):
        _flag(monkeypatch, "*")
        monkeypatch.setattr(get_settings(), "email_signature_earlier_custom_orgs", "*",
                            raising=False)

    async def _paste(self, promoted, acc, owner, signature, **over):  # noqa: F811
        return await _as(promoted, promoted.org_b, lambda: assistant_mod.put_assistant_settings(
            AssistantSettingsModel(account_id=acc, signature=signature, **over),
            user=_member(owner, promoted.org_b)))

    async def _answers(self, promoted, acc, owner):  # noqa: F811
        async def both():
            me = _member(owner, promoted.org_b)
            return (await assistant_mod.get_assistant_settings(account_id=acc, user=me),
                    await writer.get_signature_settings(account_id=acc, user=me))
        return await _as(promoted, promoted.org_b, both)

    async def test_an_edit_keeps_the_last_three_newest_first(
        self, promoted, app_engine,  # noqa: F811
    ):
        _assert_non_priv(app_engine)
        owner, acc = _box(promoted)
        a, b, c, d = (_html(x) for x in "ABCD")
        for signature in (a, b, c, d):
            await self._paste(promoted, acc, owner, signature)
        assert _earlier(promoted.admin_engine, acc) == [{"html": x} for x in (c, b, a)]
        # A return to an old one takes it out, and the third push drops none.
        out = await self._paste(promoted, acc, owner, b)
        assert _earlier(promoted.admin_engine, acc) == [{"html": x} for x in (d, c, a)]
        assert set(out["signature_texts_earlier"]) == {
            sig.signature_text(x) for x in (d, c, a)}

    async def test_the_new_row_changes_no_answer(self, promoted, app_engine):  # noqa: F811
        owner, acc = _box(promoted)
        await self._paste(promoted, acc, owner, _html("Old"))
        await self._paste(promoted, acc, owner, _html("Now"))
        row = _row(promoted.admin_engine, acc)
        assert row[:5] == (promoted.org_b, "custom", None, {}, "full")
        with_row = await self._answers(promoted, acc, owner)
        kinds = [await _resolve(promoted, promoted.org_b, acc, k) for k in sig.SIGNATURE_KINDS]
        with promoted.admin_engine.begin() as c:
            c.execute(text("DELETE FROM email_signature_settings WHERE account_id ="
                           " CAST(:a AS uuid)"), {"a": acc})
        no_row = await self._answers(promoted, acc, owner)
        assert kinds == [_html("Now")] * 3 == [
            await _resolve(promoted, promoted.org_b, acc, k) for k in sig.SIGNATURE_KINDS]
        assert with_row[1] == no_row[1]
        assert with_row[0].pop("signature_texts_earlier") == [
            "Jane Doe\nOld\njane@acme.test"]
        assert no_row[0].pop("signature_texts_earlier") == []
        assert with_row[0] == no_row[0]

    @pytest.mark.parametrize(("old", "new"), [
        (_html("A"), _html("A")),
        # Another look with the same text: the draft gets the new look.
        (_html("A"), _html("A").replace("<b>", "<i>").replace("</b>", "</i>")),
        ("Jane Doe", _html("A")), ("<b>Jane | Lead</b>", _html("A")),
        ('<img src="https://x.test/a.png">', _html("A")), (None, _html("A")), ("", ""),
        ('Best regards,<br>Jane Doe<img src="https://x.test/7.png">', _html("A")),
    ], ids=["same", "look", "name", "one-line", "image", "null", "empty", "sign-off"])
    async def test_a_save_with_nothing_to_keep_makes_no_row(
        self, promoted, app_engine, old, new,  # noqa: F811
    ):
        owner, acc = _box(promoted)
        _seed_stored(promoted.admin_engine, org=promoted.org_b, account_id=acc, signature=old)
        await self._paste(promoted, acc, owner, new, about="changed")
        assert _row(promoted.admin_engine, acc) is None

    @pytest.mark.parametrize("off", ["email_signature_earlier_custom_orgs",
                                     "email_signature_templates_orgs"])
    async def test_with_a_flag_off_nothing_is_stored_and_no_new_sql_runs(
        self, promoted, app_engine, monkeypatch, off,  # noqa: F811
    ):
        owner, acc = _box(promoted)
        await self._paste(promoted, acc, owner, _html("A"))
        monkeypatch.setattr(get_settings(), off, "", raising=False)
        read = []
        monkeypatch.setattr(sig, "_pasted_html", read.append)
        out = await self._paste(promoted, acc, owner, _html("B"))
        assert (out["signature"], out["signature_texts_earlier"], read) == (_html("B"), [], [])
        assert _row(promoted.admin_engine, acc) is None

    async def test_a_move_to_a_layout_and_back_keeps_both_kinds(
        self, promoted, app_engine, monkeypatch,  # noqa: F811
    ):
        owner, acc = _box(promoted)
        me = _member(owner, promoted.org_b)

        async def layout(**over):
            await _as(promoted, promoted.org_b, lambda: writer.put_signature_settings(
                _body(acc, **over), user=me))

        await self._paste(promoted, acc, owner, _html("A"))
        await layout()
        assert _earlier(promoted.admin_engine, acc) == [{"html": _html("A")}]
        await self._paste(promoted, acc, owner, _html("B"))
        assert _earlier(promoted.admin_engine, acc) == [{"html": _html("A")}]
        await layout(fields={**_FIELDS, "title": "Director"})
        assert _earlier(promoted.admin_engine, acc) == [_entry(), {"html": _html("A")}]
        # No mail of a layout mailbox carries the pasted one, so no edit of it
        # pushes a layout out of the list.
        for name in "CDEB":
            await self._paste(promoted, acc, owner, _html(name))
        assert _earlier(promoted.admin_engine, acc) == [_entry(), {"html": _html("A")}]
        await layout(mode="custom")
        assert _earlier(promoted.admin_engine, acc) == [
            _entry(title="Director"), _entry(), {"html": _html("A")}]
        # A change of the reply mode alone is no move.
        await layout(mode="custom", reply_mode="none")
        assert _earlier(promoted.admin_engine, acc) == [
            _entry(title="Director"), _entry(), {"html": _html("A")}]
        # Off, a layout save drops the pasted entries, as the code of SG-3d.
        monkeypatch.setattr(get_settings(), "email_signature_earlier_custom_orgs", "")
        await layout()
        assert _earlier(promoted.admin_engine, acc) == [_entry(title="Director")]

    @pytest.mark.parametrize(("sizes", "want"), [
        ((40_000,), [0]), ((40_000, 5_000), [1, 0]), ((5_000, 5_000, 40_000), [2, 1, 0]),
        # The oldest goes out first, and one that never fits goes out alone.
        ((40_000, 40_000), [1]), ((20_000, 20_000, 20_000), [2, 1]),
        ((5_000, 60_000), [0]), ((60_000,), None),
    ])
    async def test_a_large_signature_never_stops_a_save(
        self, promoted, app_engine, sizes, want,  # noqa: F811
    ):
        owner, acc = _box(promoted)
        made = [_html(f"No {n}", size) for n, size in enumerate(sizes)]
        for signature in [*made, _html("Now")]:
            assert (await self._paste(promoted, acc, owner, signature))["signature"] == signature
        got = _earlier(promoted.admin_engine, acc)
        assert got == (want and [{"html": made[n]} for n in want])

    async def test_a_move_to_a_layout_drops_what_does_not_fit(
        self, promoted, app_engine,  # noqa: F811
    ):
        owner, acc = _box(promoted)
        a, b = _html("A", 40_000), _html("B", 40_000)
        await self._paste(promoted, acc, owner, a)
        await self._paste(promoted, acc, owner, b)
        await _as(promoted, promoted.org_b, lambda: writer.put_signature_settings(
            _body(acc), user=_member(owner, promoted.org_b)))
        assert _row(promoted.admin_engine, acc)[1] == "template"
        assert _earlier(promoted.admin_engine, acc) == [{"html": b}]

    @pytest.mark.parametrize("over", [0, 1])
    async def test_the_size_is_the_one_that_the_check_counts(
        self, promoted, app_engine, over,  # noqa: F811
    ):
        """Quotes, Devanagari and an emoji take another number of bytes in
        Python. One byte too many, and the oldest goes out."""
        owner, acc = _box(promoted)
        start = 'Jane "J" Doe +91 98450 12345\n\u091c\u0947\u0928 \U0001f600 '
        first = {"html": _html("First")}
        used = len(json.dumps([{"html": start}, first], ensure_ascii=False).encode())
        old = start + "x" * (sig.EARLIER_BYTES - used + over)
        for signature in (first["html"], old, "Now"):
            await self._paste(promoted, acc, owner, signature)
        assert _earlier(promoted.admin_engine, acc) == [{"html": old}, *([] if over else [first])]

    async def test_a_signature_of_the_most_that_fits_is_kept(
        self, promoted, app_engine,  # noqa: F811
    ):
        owner, acc = _box(promoted)
        old = "a\n98450 12345 "
        old += "x" * (sig.EARLIER_BYTES - len(json.dumps([{"html": old}])))
        await self._paste(promoted, acc, owner, old)
        await self._paste(promoted, acc, owner, "Now")
        assert _earlier(promoted.admin_engine, acc) == [{"html": old}]

    @pytest.mark.parametrize("empty", [None, "", "  ", "<p><br></p>", '<img src="http://x.test/a">'])
    async def test_a_cleared_signature_leaves_no_pasted_entry(
        self, promoted, app_engine, empty,  # noqa: F811
    ):
        owner, acc = _box(promoted)
        _, other = _box(promoted)
        for a in (acc, other):
            _seed_settings(promoted.admin_engine, org=promoted.org_b, account_id=a, mode="custom",
                           layout=None, fields={})
            with promoted.admin_engine.begin() as c:
                c.execute(text("UPDATE email_signature_settings SET earlier_renders ="
                               " CAST(:e AS jsonb) WHERE account_id = CAST(:a AS uuid)"),
                          {"a": a, "e": json.dumps([_entry(), {"html": _html("X")},
                                                    _entry(title="CEO")])})
        await self._paste(promoted, acc, owner, _html("A"))
        assert {"html": _html("X")} in _earlier(promoted.admin_engine, acc)
        out = await self._paste(promoted, acc, owner, empty)
        assert _earlier(promoted.admin_engine, acc) == [_entry(), _entry(title="CEO")]
        assert len(out["signature_texts_earlier"]) == 4
        assert len(_earlier(promoted.admin_engine, other)) == 3

    @pytest.mark.parametrize("old", [_html("A"), '<img src="https://x.test/a.png">'],
                             ids=["text", "image"])
    @pytest.mark.parametrize("clear_first", [True, False], ids=["clear-first", "move-first"])
    async def test_a_clear_and_a_move_to_a_layout_wait_for_each_other(
        self, promoted, app_engine, clear_first, old,  # noqa: F811
    ):
        """Two sessions, and no row at the start. The one that comes second
        waits, so the cleared signature never stays in the list."""
        owner, acc = _box(promoted)
        me = _member(owner, promoted.org_b)
        await self._paste(promoted, acc, owner, old)
        held, go = asyncio.Event(), asyncio.Event()

        async def clear(db) -> None:
            await sig.keep_pasted(db, acc, "")
            await db.execute(text("UPDATE email_assistant_settings SET signature = NULL"
                                  " WHERE account_id = CAST(:a AS uuid)"), {"a": acc})

        async def move(db) -> None:
            await sig.save_settings(db, acc, mode="template", layout="classic",
                                    fields=_FIELDS, reply_mode="full")

        async def first() -> None:
            async with _tenant_session() as db:
                await (clear if clear_first else move)(db)
                held.set()
                await go.wait()

        async def both() -> None:
            one = asyncio.create_task(first())
            await held.wait()
            two = asyncio.create_task(
                writer.put_signature_settings(_body(acc), user=me) if clear_first
                else assistant_mod.put_assistant_settings(
                    AssistantSettingsModel(account_id=acc, signature=""), user=me))
            while not two.done() and not _waits(promoted.admin_engine):
                await asyncio.sleep(0.02)
            assert not two.done(), "the second save did not wait"
            go.set()
            await asyncio.gather(one, two)

        await asyncio.wait_for(_as(promoted, promoted.org_b, both), 60)
        assert _earlier(promoted.admin_engine, acc) is None
        assert _row(promoted.admin_engine, acc)[1] == "template"

    async def test_the_clears_the_edits_and_the_moves_never_deadlock(
        self, promoted, app_engine, monkeypatch,  # noqa: F811
    ):
        owner, acc = _box(promoted)
        me, warned = _member(owner, promoted.org_b), []
        monkeypatch.setattr(sig._log, "warning", lambda event, **k: warned.append((event, k)))

        def paste(signature):
            return assistant_mod.put_assistant_settings(
                AssistantSettingsModel(account_id=acc, signature=signature), user=me)

        def layout(**over):
            return writer.put_signature_settings(_body(acc, **over), user=me)

        async def rounds() -> None:
            for n in range(10):
                await layout(mode="custom")
                await paste(_html(f"R{n}"))
                await asyncio.gather(paste(""), layout(), paste(_html(f"S{n}")),
                                     layout(mode="custom"), paste(None),
                                     layout(fields={**_FIELDS, "title": f"T{n}"}))
            await paste("")

        await asyncio.wait_for(_as(promoted, promoted.org_b, rounds), 120)
        assert warned == []
        assert not any("html" in e for e in _earlier(promoted.admin_engine, acc) or [])

    @pytest.mark.parametrize("name", ["LOCK_STORED_SQL", "LOCK_SETTINGS_SQL", "CLEAR_PASTED_SQL"])
    async def test_a_clear_that_fails_says_so_and_the_next_one_repairs_it(
        self, promoted, app_engine, monkeypatch, name,  # noqa: F811
    ):
        owner, acc = _box(promoted)
        for signature in (_html("Secret"), _html("Now")):
            await self._paste(promoted, acc, owner, signature)
        warned = []
        with monkeypatch.context() as broken:
            broken.setattr(sig, name, "SELECT 1/0")
            broken.setattr(sig._log, "warning", lambda event, **k: warned.append((event, k)))
            out = await self._paste(promoted, acc, owner, "", about="saved")
        assert (out["signature"], out["about"]) == ("", "saved")
        [(event, said)] = warned
        assert event == "email.signature_clear_failed"
        assert said == {"account_id": acc, "org": promoted.org_b, "error": said["error"]}
        assert said["error"].isidentifier()
        assert _earlier(promoted.admin_engine, acc) == [{"html": _html("Secret")}]
        await self._paste(promoted, acc, owner, "")
        assert _earlier(promoted.admin_engine, acc) is None

    async def test_a_cleared_signature_with_only_pasted_entries_leaves_null(
        self, promoted, app_engine,  # noqa: F811
    ):
        owner, acc = _box(promoted)
        for signature in (_html("A"), _html("B"), ""):
            await self._paste(promoted, acc, owner, signature)
        assert _earlier(promoted.admin_engine, acc) is None

    async def test_a_signature_of_only_an_image_is_not_empty(
        self, promoted, app_engine, monkeypatch,  # noqa: F811
    ):
        """The editor sends a ``data:`` image, and the save stores a hosted one.
        The seam reads what the save stores."""
        from gateway.routes.email import signature_images

        owner, acc = _box(promoted)
        await self._paste(promoted, acc, owner, _html("A"))
        monkeypatch.setattr(signature_images, "signature_for_save", AsyncMock(
            return_value=('<img src="https://x.test/hosted.png">', [])))
        await self._paste(promoted, acc, owner, '<img src="data:image/png;base64,AAAA">')
        assert _earlier(promoted.admin_engine, acc) == [{"html": _html("A")}]

    async def test_a_push_changes_no_other_column(self, promoted, app_engine):  # noqa: F811
        owner, acc = _box(promoted)
        for name in "AB":
            await self._paste(promoted, acc, owner, _html(name))
        before = _row(promoted.admin_engine, acc)
        await self._paste(promoted, acc, owner, _html("C"))
        assert len(_earlier(promoted.admin_engine, acc)) == 2
        assert _row(promoted.admin_engine, acc) == before

    @pytest.mark.parametrize("name", ["STORED_SIGNATURE_SQL", "_ENTRY_BYTES_SQL"])
    async def test_a_fault_of_the_list_never_stops_a_layout_save(
        self, promoted, app_engine, monkeypatch, name,  # noqa: F811
    ):
        owner, acc = _box(promoted)

        async def layout(**over):
            await _as(promoted, promoted.org_b, lambda: writer.put_signature_settings(
                _body(acc, **over), user=_member(owner, promoted.org_b)))

        await layout()
        await layout(mode="custom")
        await self._paste(promoted, acc, owner, _html("A"))
        monkeypatch.setattr(sig, name, "SELECT 1/0")
        await layout(fields={**_FIELDS, "title": "Director"})
        row = _row(promoted.admin_engine, acc)
        assert (row[1], row[3]["title"]) == ("template", "Director")
        assert _earlier(promoted.admin_engine, acc) == [_entry()]

    @pytest.mark.parametrize("name", ["LOCK_SETTINGS_SQL", "SAVE_EARLIER_SQL", "_ENTRY_BYTES_SQL"])
    async def test_a_fault_of_the_list_never_stops_the_save(
        self, promoted, app_engine, monkeypatch, name,  # noqa: F811
    ):
        owner, acc = _box(promoted)
        await self._paste(promoted, acc, owner, _html("A"))
        monkeypatch.setattr(sig, name, "SELECT 1/0")
        warned = []
        monkeypatch.setattr(sig._log, "warning", lambda event, **k: warned.append(event))
        out = await self._paste(promoted, acc, owner, _html("B"), about="saved")
        assert warned == ["email.signature_earlier_not_kept"]
        assert (out["signature"], out["about"]) == (_html("B"), "saved")
        stored = await self._answers(promoted, acc, owner)
        assert (stored[0]["signature"], stored[0]["about"]) == (_html("B"), "saved")
        assert _row(promoted.admin_engine, acc) is None

    async def test_two_saves_at_one_time_lose_no_signature(
        self, promoted, app_engine, monkeypatch,  # noqa: F811
    ):
        """The second save waits at the stored row. Then it reads the first one."""
        owner, acc = _box(promoted)
        await self._paste(promoted, acc, owner, _html("A"))
        held, go = asyncio.Event(), asyncio.Event()
        real, calls = sig._distinct, []

        def seen(entries, now):
            calls.append(entries[0])
            return real(entries, now)

        monkeypatch.setattr(sig, "_distinct", seen)

        async def first() -> None:
            async with _tenant_session() as db:
                await sig.keep_pasted(db, acc, _html("B"))
                await db.execute(text("UPDATE email_assistant_settings SET signature = :s"
                                      " WHERE account_id = CAST(:a AS uuid)"),
                                 {"s": _html("B"), "a": acc})
                held.set()
                await go.wait()

        async def both() -> None:
            one = asyncio.create_task(first())
            await held.wait()
            two = asyncio.create_task(assistant_mod.put_assistant_settings(
                AssistantSettingsModel(account_id=acc, signature=_html("C")),
                user=_member(owner, promoted.org_b)))
            while not _waits(promoted.admin_engine, "SELECT signature FROM%FOR UPDATE"):
                await asyncio.sleep(0.02)
            assert len(calls) == 1
            go.set()
            await asyncio.gather(one, two)

        await asyncio.wait_for(_as(promoted, promoted.org_b, both), 60)
        assert _earlier(promoted.admin_engine, acc) == [{"html": _html("B")}, {"html": _html("A")}]

    async def test_another_org_and_a_send_member_write_no_list(
        self, promoted, app_engine,  # noqa: F811
    ):
        owner, acc = _box(promoted)
        await self._paste(promoted, acc, owner, _html("A"))
        stranger = f"x-{uuid.uuid4().hex[:8]}@sg3e.test"
        for org, who in ((promoted.org_a, owner), (promoted.org_b, stranger)):
            with pytest.raises(HTTPException):
                await _as(promoted, org, lambda org=org, who=who: (
                    assistant_mod.put_assistant_settings(
                        AssistantSettingsModel(account_id=acc, signature=_html("B")),
                        user=_member(who, org))))

        async def direct() -> None:
            async with _tenant_session() as db:
                await sig.keep_pasted(db, acc, _html("B"))

        await _as(promoted, promoted.org_a, direct)
        assert _row(promoted.admin_engine, acc) is None


def _waits(admin_engine, query: str = "INSERT INTO email_signature_settings%") -> bool:
    with admin_engine.connect() as c:
        return bool(c.execute(text(
            "SELECT count(*) FROM pg_stat_activity WHERE wait_event_type = 'Lock' "
            "AND datname = current_database() "
            "AND query LIKE :q"), {"q": query}).scalar())
