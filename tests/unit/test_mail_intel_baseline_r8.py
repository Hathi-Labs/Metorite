"""R8 — MIQ-1 (task 5654): the baseline of the mail measurement, on a REAL Postgres.

Seeds the made-up fixture of ``evals/search_company/mail_intel.py`` into one org
and asks today's read (``/email/search``, keyword) the 40 questions. It scores
them with the pure scorer and prints the report. Run with ``-s`` to read it.

Today's reader, so the baseline is the same for each later slice:

* meaning, file, zero: the top 5 hits of ``q=keywords``. A file answer names no page.
* follow-up: the sent hits of ``q=keywords`` (up to 50).
* count: ``total`` of ``q=keywords``.
* customer: the subject and snippet of the top 5 hits.

No model runs, so the cost is zero. ⚠️ It SKIPS without ``TENANT_LADDER_DATABASE_URL``::

    eval "$(METORITE_SCRATCH_18=18 bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_mail_intel_baseline_r8.py -v -s -rs
"""
from __future__ import annotations

import time
import uuid
from contextlib import asynccontextmanager
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_auth import UserContext, UserRole, build_access
from acb_common.db import bind_tenant, release_tenant
from sqlalchemy import text

from evals.search_company import mail_intel as mi
from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_email_keep_separate import _assert_non_priv
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

_SEARCH: dict[str, Any] = {
    "account_id": None, "folder": "all", "label": None, "labels": None,
    "uncategorized": False, "from_addr": None, "to_addr": None,
    "received_after": None, "received_before": None, "is_read": None,
    "is_starred": None, "has_attachments": None, "sender_category": None,
    "attachment_name": None, "importance": None, "hybrid": False, "light": False,
    "page": 1, "page_size": 5, "with_total": True, "q": None, "broaden": False,
}


@asynccontextmanager
async def _as(p: Any, org: str):
    token = bind_tenant(org)
    try:
        async with tenant_engine_scope(p.app_url.render_as_string(hide_password=False)):
            yield
    finally:
        release_tenant(token)


@pytest.fixture
def seeded(promoted, app_engine):  # noqa: F811 — fixtures
    _assert_non_priv(app_engine)
    p, fx = promoted, mi.build()
    owner = f"miq1-{uuid.uuid4().hex[:8]}@miq1.test"
    with p.admin_engine.begin() as c:
        acct = str(c.execute(text(
            "INSERT INTO email_accounts (user_id, provider, email_address, "
            "credentials_encrypted, initial_sync_done, organization_id) VALUES (:u, "
            "'microsoft', :a, 'x', true, CAST(:o AS uuid)) RETURNING id"),
            {"u": owner, "a": f"box-{uuid.uuid4().hex[:6]}@miq1.test", "o": p.org_a}
        ).scalar_one())
        files = {f.key: f for f in fx.files}
        for m in fx.mails:
            sender = m.sender
            mid = str(c.execute(text(
                "INSERT INTO email_messages (account_id, provider_message_id, thread_id, "
                "folder, from_address, to_addresses, subject, body_text, snippet, "
                "received_at, has_attachments, organization_id) VALUES (CAST(:a AS uuid), "
                ":pid, :th, :f, jsonb_build_object('name', CAST(:sn AS text), 'email', "
                "CAST(:sn AS text)), jsonb_build_array(jsonb_build_object('name', "
                "CAST(:rc AS text), 'email', CAST(:rc AS text))), :s, :b, :b, "
                "CAST(:t AS timestamptz), CAST(:h AS boolean), CAST(:o AS uuid)) "
                "RETURNING id"),
                {"a": acct, "pid": m.key, "th": m.thread, "f": m.folder, "sn": sender,
                 "rc": m.recipient, "s": m.subject, "b": m.body, "t": m.received_at,
                 "h": bool(m.files), "o": p.org_a}).scalar_one())
            for fk in m.files:
                c.execute(text(
                    "INSERT INTO email_attachments (message_id, filename, "
                    "provider_attachment_id, organization_id) VALUES (CAST(:m AS uuid), "
                    ":f, :p, CAST(:o AS uuid))"),
                    {"m": mid, "f": files[fk].name, "p": fk, "o": p.org_a})
    try:
        yield p, fx, owner
    finally:
        with p.admin_engine.begin() as c:
            c.execute(text("DELETE FROM email_attachments WHERE organization_id = "
                           "CAST(:o AS uuid) AND message_id IN (SELECT id FROM email_messages "
                           "WHERE account_id = CAST(:a AS uuid))"), {"o": p.org_a, "a": acct})
            c.execute(text("DELETE FROM email_messages WHERE account_id = CAST(:a AS uuid)"),
                      {"a": acct})
            c.execute(text("DELETE FROM email_accounts WHERE id = CAST(:a AS uuid)"),
                      {"a": acct})


@pytest.mark.asyncio
async def test_r8_the_baseline_of_the_mail_measurement(seeded) -> None:
    from gateway.routes.email.transport import search as search_mod

    p, fx, owner = seeded
    user = UserContext(email=owner, role=UserRole.EMPLOYEE, organization_id=p.org_a,
                       access=build_access(["feature:email"]))
    async def ask(q: mi.Question, **kw: Any) -> dict[str, Any]:
        async with _as(p, p.org_a):
            return await search_mod.search_messages(
                user=user, **{**_SEARCH, "q": q.keywords, **kw})

    def keys(res: dict[str, Any]) -> tuple[str, ...]:
        return tuple(str(e["provider_message_id"]) for e in res["emails"])

    answers: dict[str, mi.Answer] = {}
    for q in fx.questions:
        began = time.monotonic()
        if q.cls == "followup":
            res = await ask(q, folder="sent", page_size=50)
            got = keys(res)
            ans = mi.Answer(mails=got)
        elif q.cls == "count":
            res = await ask(q)
            ans = mi.Answer(number=int(res["total"]))
        elif q.cls == "customer":
            res = await ask(q)
            ans = mi.Answer(text=" ".join(
                f"{e['subject']} {e.get('snippet') or ''}" for e in res["emails"]))
        else:
            res = await ask(q)
            ans = mi.Answer(mails=keys(res))
        answers[q.id] = mi.Answer(
            **{**ans.__dict__, "millis": int((time.monotonic() - began) * 1000)})
    s = mi.score(fx, answers)
    print("\n" + mi.report(s))
    # A sanity floor, not a quality bar: the scorer ran on all 40 answers, and
    # a keyword read finds a mail whose subject holds the words.
    assert s.questions == 40 and len(answers) == 40
    assert s.per_class["zero"] == 1.0
