"""R8 — WS-MIQ: a derived row of mail is as private as its mail (R-MIQ-2, R-MIQ-3).

Spec: ``project-docs/specs/mail_intelligence.md`` §4. Two organizations, three
members and one shared mailbox, on a REAL Postgres, as a role with no
BYPASSRLS. MIQ-2 (task 5656) wrote it for ``email_attachment_texts``.

⚠️ **A later slice adds its table to** :data:`TABLES`: MIQ-4, MIQ-8, MIQ-9 and
MIQ-10. Each entry names the table and a function that writes one row for a
mail. The tests of the rows then cover it. A slice with a read of its own adds
a test of that read, as :func:`test_r8_a_shared_mailbox_follows_its_grant`.

⚠️ It SKIPS without ``TENANT_LADDER_DATABASE_URL``::

    eval "$(METORITE_SCRATCH_SLOT=18 bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_mail_intel_privacy_r8.py -p no:xdist -v -rs
"""
from __future__ import annotations

import uuid
from collections.abc import Callable
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import get_settings
from fastapi import HTTPException
from gateway.routes.email.transport import attachments as att_mod
from sqlalchemy import text

from tests.unit import _miq_mail_files as h
from tests.unit.test_email_keep_separate import _assert_non_priv
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

BODY = "[Page 1]\nOrder PO-1187"


def _file_text(p: Any, org: str, account: str, mid: str) -> str:
    """One stored file text of the mail. It gives the id of the file."""
    att = h.attach(p, org, mid, "PO-1187.pdf")
    h.seed(p, "INSERT INTO email_attachment_texts (organization_id, account_id, "
           "message_id, attachment_id, status, kind, text, chars) VALUES "
           "(CAST(:o AS uuid), CAST(:a AS uuid), CAST(:m AS uuid), CAST(:f AS uuid), "
           "'done', 'pdf', :t, :n)", o=org, a=account, m=mid, f=att, t=BODY, n=len(BODY))
    return att


def _counterpart(p: Any, org: str, account: str, mid: str) -> str:
    """The row of the thread of the mail (MIQ-9a). It gives its id."""
    return str(h.seed(
        p, "INSERT INTO email_thread_counterparts (organization_id, account_id, "
        "thread_key, basis_message_id, counterpart_key, outcome) VALUES "
        "(CAST(:o AS uuid), CAST(:a AS uuid), CAST(:m AS text), CAST(:m AS uuid), 'acme.example', "
        "'none') RETURNING id", o=org, a=account, m=mid))


#: Each table of derived mail rows, with the writer of one row for a mail.
TABLES: tuple[tuple[str, Callable[[Any, str, str, str], str]], ...] = (
    ("email_attachment_texts", _file_text),
    ("email_thread_counterparts", _counterpart),
)


@pytest.fixture
def world(promoted, app_engine, monkeypatch):  # noqa: F811 — fixtures
    """Org A: a private box of ``mia``, and a shared box that she connected,
    with a read grant for ``rita``. ``noah`` has no grant. Org B: ``zed``."""
    _assert_non_priv(app_engine)
    p = promoted
    h.wipe(p)
    h.switches(monkeypatch)
    monkeypatch.setattr(get_settings(), "email_shared_mailbox", True, raising=False)
    tag = uuid.uuid4().hex[:8]
    w = SimpleNamespace(p=p, a=p.org_a, b=p.org_b, ids={}, **{
        n: f"{n}-{tag}{h.SUFFIX}" for n in ("mia", "rita", "noah", "zed", "chief")})
    for name in ("mia", "rita", "noah", "chief"):
        w.ids[name] = str(h.seed(
            p, "INSERT INTO app_user (email, display_name, role, status, organization_id) "
            "VALUES (:e, :e, 'employee', 'active', CAST(:o AS uuid)) RETURNING id",
            e=getattr(w, name), o=w.a))
    w.private = h.account(p, w.a, w.mia)
    w.shared = h.account(p, w.a, w.mia, provider="gmail")
    h.seed(p, "UPDATE email_accounts SET shared_since = now() WHERE id = "
           "CAST(:a AS uuid)", a=w.shared)
    h.seed(p, "INSERT INTO email_mailbox_grants (organization_id, account_id, subject, "
           "level, created_by) VALUES (CAST(:o AS uuid), CAST(:a AS uuid), :s, 'read', "
           "'admin@miq2.test')", o=w.a, a=w.shared, s=w.rita)
    w.private_mail = h.mail(p, w.a, w.private)
    w.shared_mail = h.mail(p, w.a, w.shared)

    async def _no_call(*_a: Any, **_k: Any) -> Any:
        raise AssertionError("the route called the mail provider")

    monkeypatch.setattr(att_mod, "_bytes_of_row", _no_call)
    try:
        yield w
    finally:
        h.wipe(p)
        h.seed(p, "DELETE FROM app_user WHERE email LIKE :s", s=f"%-{tag}{h.SUFFIX}")


async def _open(w: Any, org: str, who: str, att: str) -> str:
    """The text of the route for this member, or its status code."""
    async with h.as_app(w.p, org):
        try:
            got = await att_mod.attachment_text(att, user=h.user(who, org), offset=0, ocr=True)
        except HTTPException as exc:
            return str(exc.status_code)
    return got.text


def _count(w: Any, table: str, account: str) -> int:
    return h.rows(w.p, f"SELECT count(*) FROM {table} WHERE account_id = "
                  "CAST(:a AS uuid)", a=account)[0][0]


# ── The reads ───────────────────────────────────────────────────────────────


async def test_r8_a_private_file_text_opens_for_its_member_only(world) -> None:
    w = world
    att = _file_text(w.p, w.a, w.private, w.private_mail)
    assert await _open(w, w.a, w.mia, att) == BODY
    for org, who in ((w.a, w.rita), (w.a, w.noah), (w.b, w.zed), (w.b, w.mia)):
        assert await _open(w, org, who, att) == "404"


async def test_r8_a_shared_mailbox_follows_its_grant(world) -> None:
    w = world
    att = _file_text(w.p, w.a, w.shared, w.shared_mail)
    assert await _open(w, w.a, w.rita, att) == BODY
    # The other member, the connector with no grant (D-SM-3) and the other org.
    for org, who in ((w.a, w.noah), (w.a, w.mia), (w.b, w.zed), (w.b, w.rita)):
        assert await _open(w, org, who, att) == "404"
    h.seed(w.p, "DELETE FROM email_mailbox_grants WHERE account_id = CAST(:a AS uuid)",
           a=w.shared)
    assert await _open(w, w.a, w.rita, att) == "404", "a withdrawn grant reads nothing"


# ── The rows ────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(("table", "write"), TABLES)
async def test_r8_a_second_org_reads_and_writes_no_row(world, table, write) -> None:
    w = world
    write(w.p, w.a, w.private, w.private_mail)
    count = text(f"SELECT count(*) FROM {table}")
    async with h.as_app(w.p, w.b), att_mod._tenant_session() as db:
        assert (await db.execute(count)).scalar_one() == 0
        gone = await db.execute(text(f"DELETE FROM {table}"))
        assert gone.rowcount == 0
    async with h.as_app(w.p, w.a), att_mod._tenant_session() as db:
        assert (await db.execute(count)).scalar_one() == 1


@pytest.mark.parametrize(("table", "write"), TABLES)
async def test_r8_a_member_purge_removes_the_rows_of_that_member(world, table, write) -> None:
    from gateway.routes.admin import members

    w = world
    # Invariant 1 of the purge: an owner stays.
    h.seed(w.p, "INSERT INTO org_role (organization_id, slug, display_name, is_system, "
           "rank) VALUES (CAST(:o AS uuid), 'owner', 'Owner', true, 0) "
           "ON CONFLICT DO NOTHING", o=w.a)
    h.seed(w.p, "INSERT INTO user_role (user_id, role_id, organization_id) SELECT "
           "CAST(:u AS uuid), id, organization_id FROM org_role WHERE organization_id = "
           "CAST(:o AS uuid) AND slug = 'owner'", u=w.ids["chief"], o=w.a)
    other = h.account(w.p, w.a, w.noah)
    write(w.p, w.a, w.private, w.private_mail)
    write(w.p, w.a, other, h.mail(w.p, w.a, other))
    async with h.as_app(w.p, w.a), att_mod._tenant_session() as db:
        await members.purge_member_rows(
            db, w.a, {"id": w.ids["mia"], "email": w.mia}, actor_email=w.chief)
    assert _count(w, table, w.private) == 0
    assert _count(w, table, other) == 1


@pytest.mark.parametrize(("table", "write"), TABLES)
@pytest.mark.parametrize("parent", ["email_accounts", "email_messages"])
def test_r8_a_disconnect_and_a_removed_mail_take_the_rows(world, table, write, parent) -> None:
    w = world
    write(w.p, w.a, w.private, w.private_mail)
    target = w.private if parent == "email_accounts" else w.private_mail
    h.seed(w.p, f"DELETE FROM {parent} WHERE id = CAST(:i AS uuid)", i=target)
    assert _count(w, table, w.private) == 0
