"""R8 — MIQ-5a (task 5690): email search finds a mail by meaning, on a REAL Postgres.

Spec: ``project-docs/specs/mail_intelligence.md`` §5.4 and the MIQ-5a row of
§9.2. With ``EMAIL_SEARCH_MEANING_ORGS`` on, ``GET /email/search`` with
``hybrid`` and words adds the nearest mail of the member's own mailboxes to
the keyword hits, fused by rank. Each test runs as the NON-privileged app role
under FORCE ROW LEVEL SECURITY, through the real route function. The embed is
a FAKE: no test here calls a model.

* (1) A mail that does not match the words, near in meaning, is returned and marked
  ``related`` with the flag on. With the flag off it is not, and no row
  carries ``related``. A keyword hit that is also near is never ``related``.
* (2) The mail of a second member of the same org, and the mail of another
  org, are never returned, though their vectors equal the query. A mailbox
  that the member keeps separate stays out of All inboxes, and its own
  ``account_id`` reaches it.
* (3) The folder, the label, the sender, the recipient and the date filters
  bind to the hits by meaning, on the EXACT and the INDEX path.
* (4) One search makes one embed call. A member with no vector makes none.
  Page 2 adds no hit by meaning. ``total`` counts the keyword hits on each
  page, and ``related_count`` counts the related hits of page 1.
* (5) With the org flag on and ``EMAIL_SEMANTIC_SEARCH_ENABLED`` off, the
  route makes no embed and adds nothing, and ``hybrid`` keeps the FS-2
  windows open (no 0.5 blend).
* (6) ``invoice -acme`` returns no mail that holds "acme", and no related hit.

⚠️ It SKIPS without ``TENANT_LADDER_DATABASE_URL``, and a skip is not a pass.
Run (real Postgres)::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_email_search_meaning_r8.py -p no:xdist -v -rs
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_auth import UserContext, UserRole, build_access
from acb_common.db import bind_tenant, release_tenant
from sqlalchemy import text

from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_email_keep_separate import _assert_non_priv
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

DIM = 1536
QUERY = [1.0] + [0.0] * (DIM - 1)

_SEARCH: dict[str, Any] = {
    "account_id": None, "folder": "all", "label": None, "labels": None,
    "uncategorized": False, "from_addr": None, "to_addr": None,
    "received_after": None, "received_before": None, "is_read": None,
    "is_starred": None, "has_attachments": None, "sender_category": None,
    "attachment_name": None, "importance": None, "hybrid": True, "light": True,
    "page": 1, "page_size": 25, "with_total": True, "q": "invoice",
    "broaden": True, "newest_first_budget_ms": 0,
}


def _vec(*lead: float) -> str:
    return "[" + ",".join(str(x) for x in [*lead, *([0.0] * (DIM - len(lead)))]) + "]"


def _user(email: str, org: str) -> UserContext:
    return UserContext(email=email, role=UserRole.EMPLOYEE, organization_id=org,
                       access=build_access(["feature:email"]))


class _Embed:
    """The fake email embed. It counts its calls."""

    def __init__(self) -> None:
        self.calls = 0

    async def __call__(self, _words: str, _org: Any = None) -> list[float] | None:
        self.calls += 1
        return QUERY


@asynccontextmanager
async def _as(w: Any, org: str) -> AsyncIterator[None]:
    token = bind_tenant(org)
    try:
        async with tenant_engine_scope(w.p.app_url.render_as_string(hide_password=False)):
            yield
    finally:
        release_tenant(token)


@pytest.fixture
def embed(monkeypatch) -> _Embed:
    """Semantic search on, the meaning flag on for every org, and the fake embed."""
    from acb_common import get_settings
    from email_ingestion import email_embeddings

    fake = _Embed()
    monkeypatch.setattr(get_settings(), "email_semantic_search_enabled", True, raising=False)
    monkeypatch.setattr(get_settings(), "email_search_meaning_orgs", "*", raising=False)
    monkeypatch.setattr(email_embeddings, "embed_query", fake)
    return fake


@pytest.fixture(params=["exact", "index", "bits"])
def path(request, monkeypatch) -> str:
    """Each filter test runs on each path. The INDEX path takes any scope, and
    the BITS path (task 6214) takes its place with its two flags on."""
    from gateway.routes.email.transport import search as email_search

    if request.param != "exact":
        monkeypatch.setattr(email_search, "VECTOR_EXACT_MAX", 0)
    if request.param == "bits":
        from acb_common import get_settings

        monkeypatch.setattr(get_settings(), "mail_search_vector_orgs", "*", raising=False)
        monkeypatch.setattr(get_settings(), "mail_search_bits_orgs", "*", raising=False)
    return request.param


@pytest.fixture
def world(promoted, app_engine):  # noqa: F811 — fixtures
    _assert_non_priv(app_engine)
    p = promoted
    tag = uuid.uuid4().hex[:8]
    me, other, zed, bare = (f"{n}-{tag}@miq5a.test" for n in ("me", "other", "zed", "bare"))
    ids: dict[str, str] = {}
    accts: list[str] = []
    with p.admin_engine.begin() as c:
        def box(owner: str, org: str, pooled: bool = True) -> str:
            acct = str(c.execute(text(
                "INSERT INTO email_accounts (user_id, provider, email_address, "
                "credentials_encrypted, initial_sync_done, in_all_inboxes, organization_id) "
                "VALUES (:u, 'microsoft', :a, 'x', true, :pool, CAST(:o AS uuid)) RETURNING id"),
                {"u": owner, "a": f"box-{uuid.uuid4().hex[:6]}@miq5a.test", "pool": pooled,
                 "o": org}).scalar_one())
            accts.append(acct)
            return acct

        def mail(acct: str, org: str, subject: str, body: str, vector: str | None, *,
                 folder: str = "inbox", labels: list[str] | None = None,
                 sender: str = "sam@vendor.test", to: str = "me@miq5a.test",
                 days_ago: int = 0) -> str:
            mid = str(c.execute(text(
                "INSERT INTO email_messages (account_id, provider_message_id, folder, labels, "
                "from_address, to_addresses, subject, body_text, snippet, received_at, "
                "organization_id) VALUES (CAST(:a AS uuid), :pid, :f, :l, "
                "jsonb_build_object('name', 'Sender', 'email', CAST(:s AS text)), "
                "jsonb_build_array(jsonb_build_object('name', 'To', 'email', CAST(:t AS text))), "
                ":sub, :b, :b, now() - make_interval(days => :d), CAST(:o AS uuid)) RETURNING id"),
                {"a": acct, "pid": f"miq5a-{uuid.uuid4().hex[:8]}", "f": folder,
                 "l": labels or [], "s": sender, "t": to, "sub": subject, "b": body,
                 "d": days_ago, "o": org}).scalar_one())
            if vector is not None:
                c.execute(text(
                    "INSERT INTO email_embeddings (message_id, account_id, embedding, model, "
                    "content_hash, organization_id) VALUES (CAST(:m AS uuid), CAST(:a AS uuid), "
                    "CAST(:v AS vector), 'm', 'h', CAST(:o AS uuid))"),
                    {"m": mid, "a": acct, "v": vector, "o": org})
            return mid

        a_me = box(me, p.org_a)
        a_sep = box(me, p.org_a, pooled=False)
        a_other, a_zed, a_bare = box(other, p.org_a), box(zed, p.org_b), box(bare, p.org_a)
        # A keyword hit that is also near in meaning (sim 0.71).
        ids["kw"] = mail(a_me, p.org_a, "Invoice March", "The invoice for March.", _vec(1.0, 1.0))
        # No query word, and the nearest mail of all.
        ids["near"] = mail(a_me, p.org_a, "Blade edges", "The edges came chipped.", _vec(1.0))
        # No query word, and far: below the floor of 0.30.
        ids["far"] = mail(a_me, p.org_a, "Lunch menu", "Soup on Friday.", _vec(0.0, 1.0))
        # Near mails that only a filter keeps out.
        ids["archived"] = mail(a_me, p.org_a, "Edges again", "More chips.", _vec(1.0),
                               folder="archive")
        ids["labelled"] = mail(a_me, p.org_a, "Edge claim", "A claim.", _vec(1.0),
                               labels=["Clients"])
        ids["boss"] = mail(a_me, p.org_a, "Edge note", "From the boss.", _vec(1.0),
                           sender="boss@acme.test")
        ids["to_ria"] = mail(a_me, p.org_a, "Edge reply", "To Ria.", _vec(1.0),
                             to="ria@buyer.test")
        ids["old"] = mail(a_me, p.org_a, "Old edges", "Last year.", _vec(1.0), days_ago=400)
        # A separate mailbox of the same member.
        ids["separate"] = mail(a_sep, p.org_a, "Edge in a separate box", "Kept apart.",
                               _vec(1.0))
        # The same vector in the mailbox of another member, and of another org.
        ids["other"] = mail(a_other, p.org_a, "Their edges", "Not yours.", _vec(1.0))
        ids["zed"] = mail(a_zed, p.org_b, "Org B edges", "Not your org.", _vec(1.0))
        # A member with mail but no vector.
        ids["bare"] = mail(a_bare, p.org_a, "Bare invoice", "An invoice.", None)
    try:
        yield SimpleNamespace(p=p, me=me, other=other, zed=zed, bare=bare, ids=ids,
                              a_sep=a_sep)
    finally:
        with p.admin_engine.begin() as c:
            for t in ("email_embeddings", "email_messages"):
                c.execute(text(f"DELETE FROM {t} WHERE account_id = ANY(CAST(:a AS uuid[]))"),
                          {"a": accts})
            c.execute(text("DELETE FROM email_accounts WHERE id = ANY(CAST(:a AS uuid[]))"),
                      {"a": accts})


async def _search(w: Any, who: str, org: str, **kw: Any) -> dict[str, Any]:
    from gateway.routes.email.transport import search as search_mod

    async with _as(w, org):
        return await search_mod.search_messages(user=_user(who, org), **{**_SEARCH, **kw})


def _ids(answer: dict[str, Any]) -> list[str]:
    return [str(e["id"]) for e in answer["emails"]]


def _related(answer: dict[str, Any]) -> set[str]:
    return {str(e["id"]) for e in answer["emails"] if e.get("related") is True}


def _name(w: Any, ids: Any) -> set[str]:
    back = {v: k for k, v in w.ids.items()}
    return {back.get(i, i) for i in ids}


@pytest.mark.asyncio
async def test_r8_a_mail_near_in_meaning_is_returned_and_marked_related(world, embed) -> None:
    w = world
    got = await _search(w, w.me, w.p.org_a)
    assert got["hybrid"] is True
    assert _name(w, _ids(got)) == {"kw", "near", "archived", "labelled", "boss", "to_ria",
                                   "old"}
    assert _name(w, _related(got)) == {"near", "archived", "labelled", "boss", "to_ria", "old"}
    kw = next(e for e in got["emails"] if str(e["id"]) == w.ids["kw"])
    assert kw["related"] is False and kw["sim"] == pytest.approx(2 ** -0.5, abs=1e-4)
    # The keyword hit is in both lists, so the fusion puts it first.
    assert _ids(got)[0] == w.ids["kw"]
    near = next(e for e in got["emails"] if str(e["id"]) == w.ids["near"])
    assert near["snippet"] == "The edges came chipped." and near["highlight"] == ""
    assert near["sim"] == pytest.approx(1.0)
    # `total` counts the keyword hits only. The related hits count apart.
    assert got["total"] == 1 and got["related_count"] == 6
    assert embed.calls == 1


@pytest.mark.asyncio
async def test_r8_with_the_flag_off_no_mail_is_added_and_none_is_related(
        world, embed, monkeypatch) -> None:
    from acb_common import get_settings

    w = world
    monkeypatch.setattr(get_settings(), "email_search_meaning_orgs", "", raising=False)
    got = await _search(w, w.me, w.p.org_a)
    assert _ids(got) == [w.ids["kw"]]
    assert all("related" not in e for e in got["emails"])
    assert got["total"] == 1 and "related_count" not in got
    # The flag lists another org only: the same answer.
    monkeypatch.setattr(get_settings(), "email_search_meaning_orgs", w.p.org_b, raising=False)
    again = await _search(w, w.me, w.p.org_a)
    assert _ids(again) == [w.ids["kw"]] and all("related" not in e for e in again["emails"])
    # Hybrid off with the flag on: no hit by meaning and no embed.
    monkeypatch.setattr(get_settings(), "email_search_meaning_orgs", "*", raising=False)
    calls = embed.calls
    plain = await _search(w, w.me, w.p.org_a, hybrid=False)
    assert _ids(plain) == [w.ids["kw"]] and embed.calls == calls
    assert all("related" not in e for e in plain["emails"])


@pytest.mark.asyncio
async def test_r8_never_the_mail_of_another_member_or_another_org(world, embed, path) -> None:
    w = world
    mine = set(_ids(await _search(w, w.me, w.p.org_a)))
    assert not mine & {w.ids["other"], w.ids["zed"], w.ids["separate"], w.ids["bare"]}, path
    theirs = await _search(w, w.other, w.p.org_a)
    assert _ids(theirs) == [w.ids["other"]] and _related(theirs) == {w.ids["other"]}
    zed = await _search(w, w.zed, w.p.org_b)
    assert _ids(zed) == [w.ids["zed"]]
    # Zed under the org A tenant (the wrong one) gets nothing of org A.
    assert _ids(await _search(w, w.zed, w.p.org_a)) == []
    # The separate mailbox: out of All inboxes, in with its own account_id.
    own = await _search(w, w.me, w.p.org_a, account_id=w.a_sep)
    assert _ids(own) == [w.ids["separate"]] and _related(own) == {w.ids["separate"]}


@pytest.mark.asyncio
async def test_r8_the_filters_bind_to_the_hits_by_meaning(world, embed, path) -> None:
    w = world
    inbox = await _search(w, w.me, w.p.org_a, folder="inbox")
    assert w.ids["archived"] not in _ids(inbox) and w.ids["near"] in _ids(inbox), path
    labelled = await _search(w, w.me, w.p.org_a, labels=["Clients"])
    assert _ids(labelled) == [w.ids["labelled"]], path
    boss = await _search(w, w.me, w.p.org_a, from_addr="boss")
    assert _ids(boss) == [w.ids["boss"]], path
    ria = await _search(w, w.me, w.p.org_a, to_addr="ria")
    assert _ids(ria) == [w.ids["to_ria"]], path
    after = (datetime.now(UTC) - timedelta(days=7)).isoformat()
    recent = await _search(w, w.me, w.p.org_a, received_after=after)
    assert w.ids["old"] not in _ids(recent) and w.ids["near"] in _ids(recent), path
    before = (datetime.now(UTC) - timedelta(days=7)).isoformat()
    old = await _search(w, w.me, w.p.org_a, received_before=before)
    assert _ids(old) == [w.ids["old"]], path


@pytest.mark.asyncio
async def test_r8_one_embed_page_two_adds_nothing_and_a_bare_mailbox_makes_no_call(
        world, embed) -> None:
    w = world
    first = await _search(w, w.me, w.p.org_a, page_size=1)
    # page_size 1 adds at most one hit by meaning. Five mails tie at sim 1.0.
    assert _ids(first)[0] == w.ids["kw"] and len(first["emails"]) == 2
    assert _name(w, _related(first)) <= {"near", "archived", "labelled", "boss", "to_ria", "old"}
    assert len(_related(first)) == 1
    assert first["total"] == 1 and first["related_count"] == 1 and embed.calls == 1
    second = await _search(w, w.me, w.p.org_a, page_size=1, page=2)
    # Page 2 gives the same keyword `total` as page 1, and no related count.
    assert _ids(second) == [] and second["total"] == 1 and embed.calls == 1
    assert "related_count" not in second
    bare = await _search(w, w.bare, w.p.org_a)
    assert _ids(bare) == [w.ids["bare"]] and embed.calls == 1
    assert all("related" not in e for e in bare["emails"])


@pytest.mark.asyncio
async def test_r8_semantic_off_keeps_the_windows_and_adds_nothing(
        world, embed, monkeypatch) -> None:
    """The org flag on and EMAIL_SEMANTIC_SEARCH_ENABLED off: no embed, no
    related hit, and the chat read keeps its windows (``total_exact``). With
    the org flag off too, ``hybrid`` blends as before and takes no window."""
    from acb_common import get_settings

    w = world
    monkeypatch.setattr(get_settings(), "email_semantic_search_enabled", False, raising=False)
    monkeypatch.setattr(get_settings(), "mail_search_windows_orgs", "*", raising=False)
    got = await _search(w, w.me, w.p.org_a, newest_first_budget_ms=12000)
    assert _ids(got) == [w.ids["kw"]] and embed.calls == 0
    assert all("related" not in e for e in got["emails"]) and "related_count" not in got
    assert "total_exact" in got and got["hybrid"] is False
    monkeypatch.setattr(get_settings(), "email_search_meaning_orgs", "", raising=False)
    before = await _search(w, w.me, w.p.org_a, newest_first_budget_ms=12000)
    assert _ids(before) == [w.ids["kw"]] and "total_exact" not in before


@pytest.mark.asyncio
async def test_r8_an_excluded_word_never_comes_back_as_related(world, embed) -> None:
    """The Acme invoice is near in meaning and fails ``invoice -acme``. Without
    the check of ``_excludes`` it returns as a related hit."""
    w = world
    with w.p.admin_engine.begin() as c:
        acme = str(c.execute(text(
            "INSERT INTO email_messages (account_id, provider_message_id, folder, labels, "
            "from_address, to_addresses, subject, body_text, snippet, received_at, "
            "organization_id) SELECT account_id, :pid, folder, labels, from_address, "
            "to_addresses, 'Acme invoice', 'The invoice of Acme.', 'The invoice of Acme.', "
            "received_at, organization_id FROM email_messages WHERE id = CAST(:kw AS uuid) "
            "RETURNING id"),
            {"pid": f"miq5a-{uuid.uuid4().hex[:8]}", "kw": w.ids["kw"]}).scalar_one())
        c.execute(text(
            "INSERT INTO email_embeddings (message_id, account_id, embedding, model, "
            "content_hash, organization_id) SELECT CAST(:m AS uuid), account_id, "
            "CAST(:v AS vector), 'm', 'h', organization_id FROM email_messages "
            "WHERE id = CAST(:m AS uuid)"), {"m": acme, "v": _vec(1.0)})
    # The mail is in the scope: with no exclusion it is a keyword hit.
    assert acme in _ids(await _search(w, w.me, w.p.org_a))
    calls = embed.calls
    got = await _search(w, w.me, w.p.org_a, q="invoice -acme")
    assert _ids(got) == [w.ids["kw"]] and acme not in _ids(got)
    assert _related(got) == set() and got["total"] == 1
    assert not any("acme" in str(e).lower() for e in got["emails"])
    # The search makes no embed for such a query.
    assert embed.calls == calls
    # A quote excludes nothing, so it keeps the hits by meaning.
    quoted = await _search(w, w.me, w.p.org_a, q='"invoice for March"')
    assert w.ids["near"] in _related(quoted)
