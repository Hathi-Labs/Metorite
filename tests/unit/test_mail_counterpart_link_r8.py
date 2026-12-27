"""R8 — WS-MIQ MIQ-9 (tasks 5663 and 6456): the customer of a mail thread.

Spec: ``project-docs/specs/mail_intelligence.md`` §6.2. Code:
``kb_entities/graph.THREAD_COUNTERPARTS_SQL`` and
``routes/email/automation/thread_counterparts.py``. Against a REAL Postgres
with the whole ladder, as a role with no BYPASSRLS. The edges come from the
REAL sweep (``graph.sweep_org``) and the real writer of KG-20.

1. the MIQ-1 fixture: each thread of a known customer links, and no other one.
   It prints the exact share (run with ``-s``);
2. AMBIGUOUS never links and never falls through to the domain. A confirm links;
3. a Cc contact is never the counterpart;
4. a contact that moved company links to the new one only;
5. a free-mail host, a site host and a shared host give no domain link;
6. an edge that a manager removed never links again;
7. step 3 needs two EXTRACTED halves of one Books customer;
8. a re-thread, a CRM merge and a company delete;
9. a second pass changes 0 rows;
10. a match makes no entity, so another member learns nothing;
11. org B and another member's mailbox (the purges: ``test_mail_intel_privacy_r8``);
12. the flag off: no session and no row. The seed, the job and the share script;
13. MIQ-9b, ``GET /email/insights`` by customer: the totals, the CRM gate, the
    mailbox of the reader, the fold, and the flag off;
14. MIQ-9c, the facts of a period: one year of a customer, a fact counts once,
    and the demo question through the real tool.

⚠️ It SKIPS without ``TENANT_LADDER_DATABASE_URL``, and a skip is not a pass::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_mail_counterpart_link_r8.py -p no:xdist -rs -q
"""
from __future__ import annotations

import importlib.util
import json
import uuid
from collections import Counter
from contextlib import asynccontextmanager
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import get_settings
from email_ingestion import imap_threads
from fastapi import HTTPException
from gateway.jobs import worker
from gateway.kb_entities import graph, visibility
from gateway.routes.crm import access as crm_access
from gateway.routes.crm import records as crm_records
from gateway.routes.email.automation import identity
from gateway.routes.email.automation import insights as facts
from gateway.routes.email.automation import thread_counterparts as job
from sqlalchemy import text

from evals.search_company import mail_intel as mi
from tests.unit import _miq_mail_files as h
from tests.unit.test_crm_merge_r8 import _merge
from tests.unit.test_crm_recycle_r8 import _back, _delete
from tests.unit.test_crm_recycle_r8 import ns as crm_ns  # noqa: F401 — a fixture
from tests.unit.test_email_keep_separate import _assert_non_priv
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_kc_entities_r8 import (  # noqa: F401
    CRM,
    _add_member,
    _address,
    _listed,
    _principal,
    _set_crm_access,
    ns,
)

pytestmark = _DB_GATE

NAME = "miq9-"
START = datetime(2026, 11, 2, 9, 0, tzinfo=UTC)


class World:
    """One org with one mailbox. The rows go in as the admin role, and each
    pass runs as the app role in the tenant session of the org."""

    def __init__(self, p: Any, org: str, address: str = "") -> None:
        self.p, self.org, self.tag = p, org, uuid.uuid4().hex[:8]
        self.me = address or f"sales@our-{self.tag}.test"
        self.aid = self.box(self.me)
        self.clock = 0

    def box(self, address: str, owner: str = "") -> str:
        return str(h.seed(
            self.p, "INSERT INTO email_accounts (user_id, provider, email_address, "
            "credentials_encrypted, organization_id, initial_sync_done, import_phase, "
            "import_since) VALUES (:u, 'microsoft', :a, 'x', CAST(:o AS uuid), true, 'done', "
            "'2020-01-01T00:00:00Z') RETURNING id",
            u=(owner or f"mia-{self.tag}") + h.SUFFIX, a=address, o=self.org))

    def at(self, host: str, who: str = "buyer") -> str:
        return f"{who}@{host}-{self.tag}.test"

    def mail(self, thread: str | None, sender: str, to: str | list[str], *, cc: tuple = (),
             folder: str = "inbox", aid: str = "", mid: str = "",
             refs: list[str] | None = None, same_time: bool = False,
             at: datetime | None = None) -> str:
        self.clock += not same_time

        def many(found: Any) -> str:
            return json.dumps([{"name": "x", "email": a} for a in found])

        return str(h.seed(
            self.p, "INSERT INTO email_messages (account_id, provider_message_id, thread_id, "
            "folder, from_address, to_addresses, cc_addresses, subject, received_at, "
            "internet_message_id, thread_refs, organization_id) VALUES (CAST(:a AS uuid), :pm, "
            ":th, :fo, CAST(:f AS jsonb), CAST(:t AS jsonb), CAST(:c AS jsonb), 'Hi', :r, :im, "
            "CAST(:refs AS text[]), CAST(:o AS uuid)) RETURNING id",
            a=aid or self.aid, pm=uuid.uuid4().hex, th=thread, fo=folder, o=self.org,
            f=json.dumps({"name": "x", "email": sender}),
            t=many([to] if isinstance(to, str) else to), c=many(cc), im=mid or None, refs=refs,
            r=at or START + timedelta(minutes=self.clock)))

    def company(self, host: str = "", *, website: str = "") -> str:
        site = website or (f"https://www.{host}-{self.tag}.test/about" if host else None)
        return str(h.seed(
            self.p, "INSERT INTO crm_companies (name, website, organization_id) VALUES "
            "(:n, :w, CAST(:o AS uuid)) RETURNING id",
            n=f"{NAME}{uuid.uuid4().hex[:8]}", w=site, o=self.org))

    def contact(self, address: str, company: str | None = None) -> str:
        return str(h.seed(
            self.p, "INSERT INTO crm_contacts (first_name, email, company_id, organization_id) "
            "VALUES (:n, :e, CAST(:c AS uuid), CAST(:o AS uuid)) RETURNING id",
            n=f"{NAME}{uuid.uuid4().hex[:8]}", e=address, c=company, o=self.org))

    def person(self, address: str) -> str:
        return str(h.seed(
            self.p, "INSERT INTO people (name, email, source, organization_id) VALUES "
            "(:n, :e, 'miq9', CAST(:o AS uuid)) RETURNING id",
            n=f"{NAME}person", e=address, o=self.org))

    async def run(self, fn: Any, org: str = "") -> Any:
        async with h.as_app(self.p, org or self.org), \
                job._tenant_session(org or self.org) as db:
            return await fn(db)

    async def sweep(self) -> None:
        await self.run(lambda db: graph.sweep_org(db, self.org))

    async def books(self, *keys: tuple[str, str, str]) -> None:
        await self.run(lambda db: graph.write_connection_edges(db, self.org, list(keys)))

    async def go(self, *, sweep: bool = True) -> job.Result:
        if sweep:
            await self.sweep()
        return await self.run(lambda db: job.reconcile(db, self.org, self.aid))

    def rows(self, aid: str = "") -> dict[str, tuple[str | None, str | None, str]]:
        """``thread -> (company, key, outcome)``."""
        return {r.thread_key: (r.co, r.counterpart_key, r.outcome) for r in h.rows(
            self.p, "SELECT thread_key, counterpart_company_id::text AS co, counterpart_key, "
            "outcome FROM email_thread_counterparts WHERE account_id = CAST(:a AS uuid)",
            a=aid or self.aid)}

    def edge(self, source: str, relation: str, target: str = "") -> str:
        return str(h.rows(
            self.p, "SELECT id FROM kb_links WHERE source_id = :s AND relation = :r "
            "AND page_id IS NULL AND (:t = '' OR target_id = :t)",
            s=source, r=relation, t=target)[0][0])

    async def remove(self, edge: str) -> None:
        boss = _principal(f"boss-{self.tag}{h.SUFFIX}", self.org, "knowledge:manage")
        assert await self.run(lambda db: graph.remove_edge(db, boss, edge))


def _wipe(p: Any) -> None:
    h.wipe(p)
    with p.admin_engine.begin() as c:
        c.execute(text("DELETE FROM jobs WHERE kind = :k"), {"k": job.KIND})
        c.execute(text("DELETE FROM kb_links WHERE page_id IS NULL"))
        for sql in ("crm_contacts WHERE first_name", "crm_companies WHERE name",
                    "people WHERE name"):
            c.execute(text(f"DELETE FROM {sql} LIKE :n"), {"n": f"{NAME}%"})


@pytest.fixture
def w(promoted, app_engine, monkeypatch):  # noqa: F811 — fixtures
    _assert_non_priv(app_engine)
    _wipe(promoted)
    monkeypatch.setattr(get_settings(), "email_thread_counterparts_orgs", "*", raising=False)
    monkeypatch.setattr(job, "_SEEDED_DAY", {})
    yield World(promoted, promoted.org_a)
    _wipe(promoted)


# ── 1. The fixture of MIQ-1 ─────────────────────────────────────────────────


async def test_r8_each_fixture_thread_of_a_known_customer_links(w, capsys) -> None:
    fx = mi.build()
    w.aid = w.box("sales@ourshop.example")
    for m in fx.mails:
        w.mail(m.thread, m.sender, m.recipient, folder=m.folder)
    # Twelve of the twenty counterparts are in the CRM. Five have a contact
    # with a company, five have a company website only, and two have a contact
    # that only Zoho Books joins to a company.
    known: dict[str, tuple[str, str]] = {}
    for i, cp in enumerate(fx.counterparts[:12]):
        if i < 5:
            known[cp.key] = (w.company(), "contact")
            w.contact(cp.person.upper(), known[cp.key][0])
        elif i < 10:
            known[cp.key] = (w.company(website=f"https://{cp.domain}"), "domain")
        else:
            site = f"books-{i}-{w.tag}.test"
            known[cp.key] = (w.company(website=site), "connection")
            w.contact(cp.person)
            await w.books(*[k for n in range(10, i + 1) for k in (
                (f"conn:{n}", "address", fx.counterparts[n].person),
                (f"conn:{n}", "domain", f"books-{n}-{w.tag}.test"))])
    got = await w.go()
    rows = w.rows()
    threads = {m.thread: m for m in reversed(fx.mails)}  # the first mail of each
    assert set(rows) == set(threads)
    outbound = 0
    for thread, m in threads.items():
        cp = next(c for c in fx.counterparts if c.key == m.counterpart)
        company, outcome = known.get(cp.key, (None, "none"))
        assert rows[thread] == (company, cp.domain, outcome), (thread, m.folder)
        outbound += m.folder == "sent" and company is not None
    assert outbound > 20, "the threads that the member started link too"
    linked = sum(1 for r in rows.values() if r[0])
    assert job.share(got.outcomes) == linked / len(rows)
    with capsys.disabled():
        print(f"\nMIQ-9a linked share on the MIQ-1 fixture: {linked} of {len(rows)} "
              f"threads ({linked / len(rows):.1%}), 12 of 20 customers known, "
              f"by step {dict(sorted(Counter(r[2] for r in rows.values()).items()))}")


# ── 2. AMBIGUOUS ────────────────────────────────────────────────────────────


@pytest.mark.parametrize("second", ["contact", "person"])
async def test_r8_an_ambiguous_address_never_links_until_a_confirm(w, second) -> None:
    host, twin = w.at("client").split("@")[1], w.at("client")
    first, site = w.company(), w.company("client")
    one = w.contact(twin, first)
    if second == "contact":
        w.contact(twin.title(), w.company())
    else:
        w.person(twin)
    inbound = w.mail("in", twin, w.me)
    w.mail("out", w.me, twin, folder="sent")
    await w.go()
    # The domain names a company too, and it never answers for the address.
    assert w.rows() == {t: (None, host, "ambiguous") for t in ("in", "out")}
    assert site
    boss = _principal(f"boss-{w.tag}{h.SUFFIX}", w.org, "knowledge:manage")
    edge = w.edge(inbound, "participant", one)
    assert await w.run(lambda db: graph.confirm_edge(db, boss, edge))
    await w.go()
    assert w.rows()["in"] == (first, host, "contact")
    assert w.rows()["out"] == (None, host, "ambiguous"), "a confirm is of one mail"


async def test_r8_an_edge_from_before_the_second_holder_never_links(w) -> None:
    """The sweep wrote EXTRACTED for one contact. A second one takes the
    address before the next sweep."""
    a = w.at("client")
    company = w.company()
    w.contact(a, company)
    w.mail("t", a, w.me)
    await w.go()
    assert w.rows()["t"][0] == company
    w.contact(a, w.company())
    await w.go(sweep=False)
    assert w.rows()["t"][::2] == (None, "ambiguous")


# ── 3. The Cc contact, and the direction ────────────────────────────────────


async def test_r8_a_cc_contact_is_never_the_counterpart(w) -> None:
    other = w.company("other")
    cc = w.at("other")
    w.contact(cc, other)
    stranger = w.at("stranger")
    w.mail("in", stranger, w.me, cc=(cc,))
    w.mail("out", w.me, stranger, cc=(cc,), folder="sent")
    w.mail("cc-only", w.me, w.me.replace("sales", "ravi"), cc=(cc,), folder="sent")
    await w.go()
    key = stranger.split("@")[1]
    assert w.rows() == {"in": (None, key, "none"), "out": (None, key, "none"),
                        "cc-only": (None, None, "internal")}


async def test_r8_the_first_outside_party_names_the_thread(w) -> None:
    client, vendor = w.company("client"), w.company("vendor")
    ravi = w.me.replace("sales", "ravi")
    # Colleagues first, then the client. The later vendor does not count.
    w.mail("t", ravi, w.me)
    w.mail("t", w.me, [ravi, w.at("client"), w.at("vendor")], folder="sent")
    w.mail("t", w.at("vendor"), w.me)
    w.mail("colleagues", ravi, w.me)
    w.mail("no-address", "", w.me)
    # A draft and a junk mail name nobody.
    w.mail("d", w.me, w.at("vendor"), folder="drafts")
    w.mail("j", w.at("vendor"), w.me, folder="JUNK")
    lone = w.mail(None, w.at("vendor"), w.me)
    await w.go()
    rows = w.rows()
    assert rows.pop("t")[::2] == (client, "domain")
    assert rows.pop(lone)[::2] == (vendor, "domain"), "a mail with no thread is its own"
    assert rows == {"colleagues": (None, None, "internal"), "no-address": (None, None, "none")}


async def test_r8_the_side_is_the_one_of_sender_scope(w) -> None:
    """The SQL and ``identity.sender_scope`` agree, for the member's other
    mailbox and an extra domain of the org too."""
    second = f"me@second-{w.tag}.test"
    w.box(second)
    extra = f"extra-{w.tag}.test"
    h.seed(w.p, "INSERT INTO email_assistant_settings (account_id, org_domains, "
           "organization_id) VALUES (CAST(:a AS uuid), CAST(:d AS text[]), CAST(:o AS uuid))",
           a=w.aid, d=[extra], o=w.org)
    senders = [w.me.upper(), w.me.replace("sales", "ravi"), second, f"x@{extra}",
               f"y@sub.{extra}", second.replace("me@", "other@"), w.at("client")]
    for s in senders:
        w.mail(s, s, w.me)
    await w.go()
    mine = await w.run(lambda db: identity.resolve_self_addresses(db, w.aid))
    for s in senders:
        scope = identity.sender_scope(s, w.me, {extra}, self_addresses=mine)
        assert (w.rows()[s][2] == "internal") == (scope != "external"), s


async def test_r8_a_sent_mail_is_ours_whatever_its_from_says(w) -> None:
    client, own = w.company("client"), w.company("alias")
    alias, a, ravi = w.at("alias", "mia"), w.at("client"), w.me.replace("sales", "ravi")
    host = a.split("@")[1]
    w.mail("sent", alias, a, folder="SENT")
    # A reply to all that names the alias first, an inbox copy of a mail from
    # the alias, and a thread with only the alias. A Sent mail of the SAME
    # thread shows the alias.
    w.mail("to-all", ravi, [alias, a])
    w.mail("to-all", alias, a, folder="sent")
    w.mail("copy", alias, [w.me, a])
    w.mail("copy", alias, a, folder="sent")
    w.mail("only-us", ravi, alias)
    w.mail("only-us", alias, ravi, folder="sent")
    await w.go()
    rows = w.rows()
    assert own not in {r[0] for r in rows.values()}, "the member's alias is no customer"
    assert rows.pop("only-us") == (None, None, "internal")
    assert rows == {t: (client, host, "domain") for t in ("sent", "to-all", "copy")}


async def test_r8_a_sent_mail_with_no_sender_reads_its_recipient(w) -> None:
    client, a = w.company("client"), w.at("client")
    w.mail("no-from", "", a, folder="sent")
    await w.go()
    assert w.rows() == {"no-from": (client, a.split("@")[1], "domain")}


async def test_r8_a_plus_address_of_a_free_mail_member_is_ours(w) -> None:
    w.me = f"mia-{w.tag}@gmail.com"
    w.aid = w.box(w.me)
    plus, a, client = f"mia-{w.tag}+shop@gmail.com", w.at("client"), w.company("client")
    w.mail("out", plus, a, folder="sent")
    w.mail("in", a, plus)
    w.mail("note", plus, plus, folder="sent")
    await w.go()
    host = a.split("@")[1]
    assert w.rows() == {"out": (client, host, "domain"), "in": (client, host, "domain"),
                        "note": (None, None, "internal")}


async def test_r8_a_received_mail_moved_to_sent_makes_no_alias(w) -> None:
    client, a = w.company("client"), w.at("client")
    w.mail("moved", a, w.me, folder="sent")
    w.mail("in", a, w.me)
    w.mail("in", a, w.me, folder="sent")
    await w.go()
    assert w.rows()["in"][::2] == (client, "domain"), "the client stays a client"
    assert w.rows()["moved"] == (None, None, "internal")


async def test_r8_an_odd_row_in_sent_costs_one_thread_at_most(w) -> None:
    """A received mail to a list of the org sits in Sent, for example after a
    drag in Outlook. Its sender stays a customer in each other thread."""
    client, a = w.company("client"), w.at("client")
    w.mail("odd", a, w.me.replace("sales", "info"), folder="sent")
    w.mail("in", a, w.me)
    await w.go()
    assert w.rows()["in"][::2] == (client, "domain")
    assert w.rows()["odd"][0] is None


async def test_r8_a_member_who_copies_himself_keeps_his_alias(w) -> None:
    client, own = w.company("client"), w.company("alias")
    alias, a = w.at("alias", "mia"), w.at("client")
    w.mail("earlier", alias, a, cc=(w.me,))
    w.mail("earlier", alias, a, cc=(w.me,), folder="sent")
    w.mail("same", alias, a, cc=(w.me,))
    w.mail("same", alias, a, cc=(w.me,), folder="sent", same_time=True)
    # The member in To proves no alias, so only the Sent row can answer. It
    # goes first at one time. The ids are random, so eight threads ask.
    ties = [f"tie-{i}" for i in range(8)]
    for t in ties:
        w.mail(t, alias, [w.me, a])
        w.mail(t, alias, [w.me, a], folder="sent", same_time=True)
    await w.go()
    assert {t: r[::2] for t, r in w.rows().items()} == dict.fromkeys(
        ("earlier", "same", *ties), (client, "domain"))
    assert own


async def test_r8_a_free_mail_mailbox_keeps_its_free_mail_customers(w) -> None:
    w.me = f"mia-{w.tag}@gmail.com"
    w.aid = w.box(w.me)
    buyer, company = f"buyer-{w.tag}@gmail.com", w.company()
    w.contact(buyer, company)
    w.mail("t", buyer, w.me)
    w.mail("self", w.me, w.me)
    await w.go()
    assert w.rows() == {"t": (company, buyer, "contact"), "self": (None, None, "internal")}


# ── 4 and 5. The company of today, and the hosts that name nobody ───────────


async def test_r8_a_contact_that_moved_links_to_the_new_company_only(w) -> None:
    old, new, a = w.company(), w.company(), w.at("client")
    cid = w.contact(a, old)
    w.mail("t", a, w.me)
    await w.go()
    assert w.rows()["t"][0] == old
    h.seed(w.p, "UPDATE crm_contacts SET company_id = CAST(:c AS uuid) WHERE id = "
           "CAST(:i AS uuid)", c=new, i=cid)
    # Before the sweep no edge agrees, so the thread names nobody.
    await w.go(sweep=False)
    assert w.rows()["t"][::2] == (None, "none")
    await w.go()
    assert w.rows()["t"][::2] == (new, "contact")
    assert len(h.rows(w.p, "SELECT 1 FROM kb_links WHERE source_id = :s AND relation = "
                      "'contact_company' AND removed_at IS NULL", s=cid)) == 2, "KG-4 keeps both"


async def test_r8_a_host_of_many_companies_gives_no_domain_link(w) -> None:
    w.company(website="https://gmail.com")
    w.company(website="https://github.com/acme")
    w.company("shared")
    w.company("shared")
    for name in ("ann", "bob"):
        a = f"{name}-{w.tag}@gmail.com"
        w.mail(f"in-{name}", a, w.me)
        w.mail(f"out-{name}", w.me, a, folder="sent")
    for host, a in (("github.com", "bot@github.com"),
                    (f"shared-{w.tag}.test", w.at("shared"))):
        w.mail(f"in-{host}", a, w.me)
        w.mail(f"out-{host}", w.me, a, folder="sent")
    await w.go()
    rows = w.rows()
    assert len(rows) == 8 and {(r[0], r[2]) for r in rows.values()} == {(None, "none")}
    # Two strangers on one free-mail host are two parties.
    assert rows["in-ann"][1] == rows["out-ann"][1] == f"ann-{w.tag}@gmail.com"
    assert rows["in-bob"][1] == f"bob-{w.tag}@gmail.com"
    assert rows["in-github.com"][1] == "github.com"


# ── 6. A removed edge ───────────────────────────────────────────────────────


async def test_r8_a_removed_contact_edge_never_links_again(w) -> None:
    company, other = w.company("client"), w.company("other")
    a, b = w.at("client"), w.at("other")
    w.contact(a, company)
    cid = w.contact(b, other)
    first = w.mail("one", a, w.me)
    w.mail("two", a, w.me)
    w.mail("moved", b, w.me)
    await w.go()
    assert [w.rows()[t][0] for t in ("one", "two", "moved")] == [company, company, other]
    await w.remove(w.edge(first, "participant"))
    await w.remove(w.edge(cid, "contact_company"))
    for _ in range(2):  # the sweep never writes a removed row again
        await w.go()
        assert w.rows()["one"][::2] == (None, "none"), "nor by the domain"
        assert w.rows()["moved"][::2] == (None, "none")
        assert w.rows()["two"][0] == company


async def test_r8_a_removed_domain_edge_bars_the_host_rule_of_that_mailbox(w) -> None:
    company, a = w.company("client"), w.at("client")
    first = w.mail("in", a, w.me)
    w.mail("out", w.me, a, folder="sent")
    second = w.box(f"rita@our-{w.tag}.test", owner=f"rita-{w.tag}")
    w.mail("theirs", f"rita@our-{w.tag}.test", a, folder="sent", aid=second)
    await w.go()
    assert w.rows()["in"][::2] == w.rows()["out"][::2] == (company, "domain")
    await w.remove(w.edge(first, "domain_company"))
    await w.go()
    assert w.rows()["in"][::2] == w.rows()["out"][::2] == (None, "none")
    await w.run(lambda db: job.reconcile(db, w.org, second))
    assert w.rows(second)["theirs"][0] == company, "another mailbox hears nothing of it"


# ── 7. The connection ───────────────────────────────────────────────────────


async def test_r8_step_3_needs_one_whole_extracted_pair(w) -> None:
    company = w.company("site")
    names = ("whole", "vague", "two")
    for n in names:
        w.contact(w.at(n))
        w.mail(n, w.at(n), w.me)
    w.contact(w.at("twin"))
    w.company("second")
    await w.books(
        ("c:1", "address", w.at("whole")), ("c:1", "domain", f"site-{w.tag}.test"),
        # The customer meets two contacts, so its contact half is AMBIGUOUS.
        ("c:2", "address", w.at("vague")), ("c:2", "address", w.at("twin")),
        ("c:2", "domain", f"site-{w.tag}.test"),
        # Two customers name one contact and two companies.
        ("c:3", "address", w.at("two")), ("c:3", "domain", f"site-{w.tag}.test"),
        ("c:4", "address", w.at("two")), ("c:4", "domain", f"second-{w.tag}.test"))
    await w.go()
    assert {n: w.rows()[n][::2] for n in names} == {
        "whole": (company, "connection"), "vague": (None, "ambiguous"),
        "two": (None, "ambiguous")}


# ── 8 and 9. The rows follow the mail and the CRM ───────────────────────────


async def test_r8_a_re_thread_leaves_no_orphan(w) -> None:
    company, a = w.company("client"), w.at("client")
    one, two = f"<1@{w.tag}>", f"<2@{w.tag}>"
    w.mail(one, w.me, a, folder="sent", mid=one, refs=[])
    w.mail(two, w.at("other"), w.me, mid=two, refs=[one])
    await w.go()
    assert set(w.rows()) == {one, two}
    await w.run(lambda db: imap_threads.join_threads(db, w.aid, apply=True))
    await w.go()
    now = h.rows(w.p, "SELECT DISTINCT thread_id FROM email_messages WHERE account_id = "
                 "CAST(:a AS uuid)", a=w.aid)
    assert len(now) == 1, "the join gave one thread"
    assert {t: r[::2] for t, r in w.rows().items()} == {now[0][0]: (company, "domain")}


async def test_r8_a_second_pass_changes_nothing(w) -> None:
    w.company("client")
    w.contact(w.at("loose"))
    for i, a in enumerate((w.at("client"), w.at("stranger"), w.at("loose"), w.me)):
        w.mail(f"t{i}", a, w.me)
    assert (await w.go()).written == 4
    snap = "SELECT to_jsonb(t) || jsonb_build_object('x', t.xmin::text) FROM " \
           "email_thread_counterparts t ORDER BY thread_key"
    before = h.rows(w.p, snap)
    assert (await w.go()).changes == 0
    assert h.rows(w.p, snap) == before, "resolved_at and the row version stay"

    settings = text("SELECT current_setting('enable_nestloop'), current_setting('jit')")

    async def plan(db: Any) -> tuple[str, str]:
        await job.reconcile(db, w.org, w.aid)
        return tuple((await db.execute(settings)).one())

    # A bad row estimate took a mailbox of 56,000 mails past 200 s. With that
    # setting alone, Postgres compiled the statement for 3 s on each run.
    assert await w.run(plan) == ("off", "off")

    async def after(db: Any) -> tuple[str, str]:
        await job.reconcile(db, w.org, w.aid)
        await db.commit()
        return tuple((await db.execute(settings)).one())

    # Both settings end with the transaction, so no other user of the connection has them.
    assert await w.run(after) == ("on", "on")
    # A mail that goes to the trash takes its thread out.
    h.seed(w.p, "UPDATE email_messages SET folder = 'trash' WHERE thread_id = 't0'")
    got = await w.go()
    assert (got.written, got.deleted) == (0, 1)


async def test_r8_a_company_delete_gives_null_and_no_error(w) -> None:
    company, a = w.company("client"), w.at("client")
    w.contact(a, company)
    w.mail("t", a, w.me)
    await w.go()
    assert w.rows()["t"][::2] == (company, "contact")
    h.seed(w.p, "DELETE FROM crm_companies WHERE id = CAST(:c AS uuid)", c=company)
    assert w.rows()["t"][0] is None
    await w.go()
    assert w.rows()["t"][::2] == (None, "none")


@pytest.mark.parametrize("swept", [False, True])
async def test_r8_a_restored_company_gets_its_threads_from_the_job(
        crm_ns, w, swept) -> None:  # noqa: F811
    """The bin holds no trace of a mail thread (``recycle.REBUILT_LINKS``). *swept*:
    a night passes while the company is in the bin."""
    by_contact, by_host = w.company("client"), w.company("other")
    w.contact(w.at("client"), by_contact)
    threads = {f"t-contact-{w.tag}": (by_contact, "contact"),
               f"t-host-{w.tag}": (by_host, "domain")}
    w.mail(f"t-contact-{w.tag}", w.at("client"), w.me)
    w.mail(f"t-host-{w.tag}", w.at("other"), w.me)
    await w.go()
    assert {t: r[::2] for t, r in w.rows().items()} == threads
    entries = [await _delete(w.p, w.org, "organizations", c) for c in (by_contact, by_host)]
    assert {r[0] for r in w.rows().values()} == {None}
    held = h.rows(w.p, "SELECT to_jsonb(d)::text AS j, links_left_out AS n "
                  "FROM crm_deleted_records d WHERE organization_id = CAST(:o AS uuid)", o=w.org)
    assert len(held) == 2 and [r.n for r in held] == [0, 0]
    for r in held:
        for word in ("email_thread_counterparts", "counterpart_company_id", "t-contact", "t-host",
                     w.aid, w.me):
            assert word not in r.j
    if swept:
        await w.go()
        assert {r[0] for r in w.rows().values()} == {None}
    for entry in entries:
        await _back(w.p, w.org, entry)
    assert {r[0] for r in w.rows().values()} == {None}, "the restore writes no thread"
    # A sweep in between dropped an edge, so then the sweep must run first, as
    # it does each night. With no sweep in between, the job alone is enough.
    await w.go(sweep=swept)
    assert {t: r[::2] for t, r in w.rows().items()} == threads


async def test_r8_a_crm_merge_moves_the_link(crm_ns, w, monkeypatch) -> None:  # noqa: F811
    monkeypatch.setattr(get_settings(), "crm_merge_orgs", "*", raising=False)
    kept, other, a = w.company("client"), w.company("client"), w.at("client")
    w.contact(a, other)
    w.mail("t", a, w.me)
    await w.go()
    assert w.rows()["t"][0] == other
    await _merge(w.p, w.org, "organizations", kept, other)
    await w.go()
    assert w.rows()["t"][::2] == (kept, "contact")


# ── 10 and 11. Who learns what ──────────────────────────────────────────────


async def test_r8_a_match_tells_another_member_nothing(ns, w) -> None:  # noqa: F811
    matched, plain = w.company("client"), w.company("quiet")
    w.contact(w.at("client"), matched)
    w.mail("t", w.at("client"), w.me)
    member = _address("member")
    _add_member(ns, w.org, member)
    _set_crm_access(ns, w.org, "everyone", [])
    await w.sweep()
    # The sweep writes as ``system``, so only the rows before the job can show
    # an edge of the job.
    edges = "SELECT to_jsonb(l) || jsonb_build_object('x', l.xmin::text) FROM kb_links l " \
            "ORDER BY id"
    before = h.rows(w.p, edges)
    assert before
    await w.go(sweep=False)
    assert h.rows(w.p, edges) == before, "the job writes no edge, under any name"
    assert w.rows()["t"][0] == matched
    listed = {e["ref_id"]: e for e in await _listed(
        ns, _principal(member, w.org, CRM), "customer")}
    for company in (matched, plain):
        assert listed[company]["id"] is None and listed[company]["page_id"] is None
    assert h.rows(w.p, "SELECT 1 FROM kb_entities WHERE ref_table = 'crm_companies'") == []


async def test_r8_each_org_and_each_mailbox_keeps_its_own(w) -> None:
    a, company = w.at("client"), w.company("client")
    w.mail("t", a, w.me)
    second = w.box(f"rita@our-{w.tag}.test", owner=f"rita-{w.tag}")
    w.mail("t", a, w.me, aid=second)
    b = World(w.p, w.p.org_b)
    b.tag = w.tag
    b.mail("t", a, b.me)
    await w.go()
    assert w.rows()["t"][0] == company and w.rows(second) == {}, "one mailbox for a pass"
    await b.go()
    assert b.rows()["t"][::2] == (None, "none"), "the company is of org A"
    # Org B resolves and reads nothing of org A, also with the id of A's box.
    got = await w.run(lambda db: job.reconcile(db, w.p.org_b, w.aid), org=w.p.org_b)
    assert got == job.Result() and w.rows()["t"][0] == company
    seen = await w.run(lambda db: db.execute(text(
        "SELECT account_id::text FROM email_thread_counterparts")), org=w.p.org_b)
    assert [r[0] for r in seen.fetchall()] == [b.aid]


# ── 12. The flag, the seed, the job and the share ───────────────────────────


async def test_r8_the_flag_off_opens_no_session_and_writes_no_row(w, monkeypatch) -> None:
    w.mail("t", w.at("client"), w.me)
    monkeypatch.setattr(get_settings(), "email_thread_counterparts_orgs", w.p.org_b,
                        raising=False)

    def _no(*_a: Any, **_k: Any) -> Any:
        raise AssertionError("the flag is off")

    monkeypatch.setattr(job, "_tenant_session", _no)
    await job.seed(w.org, START.replace(hour=23))
    async with h.as_app(w.p, w.org):
        await job.counterparts_job(object(), {"account_id": w.aid})
    assert w.rows() == {}


async def _run_due(w: World, at: datetime) -> str | None:
    saved = dict(worker._HANDLERS)
    worker._HANDLERS.clear()
    job.register_jobs(replace=True)
    try:
        async with h.as_app(w.p, w.org):
            return await worker.run_one(w.org, at)
    finally:
        worker._HANDLERS.clear()
        worker._HANDLERS.update(saved)


async def test_r8_one_job_for_each_mailbox_and_night(w, monkeypatch) -> None:
    company = w.company("client")
    w.mail("t", w.at("client"), w.me)
    second = w.box(f"rita@our-{w.tag}.test", owner=f"rita-{w.tag}")
    await w.sweep()

    def queued() -> set[str]:
        return {r[0] for r in h.rows(w.p, "SELECT payload->>'account_id' FROM jobs WHERE "
                                     "kind = :k AND state = 'queued'", k=job.KIND)}

    night = datetime.now(UTC).replace(hour=22, minute=5)
    async with h.as_app(w.p, w.org):
        await job.seed(w.org, night.replace(hour=21))
        assert queued() == set()
        await job.seed(w.org, night)
        assert {w.aid, second} <= queued()
    boxes = len(queued())
    for _ in range(boxes):
        assert await _run_due(w, night) == "done"
    assert w.rows()["t"][0] == company
    # A restart of the gateway forgets the day, and the queue does not.
    job._SEEDED_DAY.clear()
    async with h.as_app(w.p, w.org):
        await job.seed(w.org, night.replace(minute=30))
    assert queued() == set()


async def test_r8_a_failed_run_stores_no_address(w, monkeypatch) -> None:
    w.mail("t", w.at("client"), w.me)
    monkeypatch.setattr(job, "_RECONCILE_SQL", text(
        "SELECT CAST(:aid AS uuid), CAST(:self AS text[]), CAST(:own AS text[]), "
        "CAST(:org AS uuid), 1 / 0"))
    night = datetime.now(UTC).replace(hour=22, minute=5)
    async with h.as_app(w.p, w.org):
        await job.seed(w.org, night)
    while (done := await _run_due(w, night)) == "done":
        pass
    assert done == "retry"
    errors = [r[0] for r in h.rows(w.p, "SELECT last_error FROM jobs WHERE kind = :k "
                                   "AND last_error IS NOT NULL", k=job.KIND)]
    assert errors and all(e.startswith("ResolveFailed: ") and "@" not in e
                          and w.tag not in e for e in errors)


async def test_r8_the_share_script_prints_counts_and_writes_nothing(w, monkeypatch) -> None:
    path = Path(__file__).resolve().parents[2] / "scripts/mail_counterpart_share.py"
    spec = importlib.util.spec_from_file_location("mail_counterpart_share", path)
    assert spec and spec.loader
    share = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(share)
    w.company("client")
    for t, a in (("a", w.at("client")), ("b", w.at("stranger")), ("c", w.me)):
        w.mail(t, a, w.me)
    await w.sweep()
    # Before the flip: the flag is off.
    monkeypatch.setattr(get_settings(), "email_thread_counterparts_orgs", "", raising=False)
    async with h.as_app(w.p, w.org):
        boxes = await share.run(w.org, w.aid)
    assert boxes == [{"domain": 1, "none": 1, "internal": 1}]
    line = share.line("mailbox 1", boxes[0])
    assert line == ("mailbox 1: threads=3 contact=0 domain=1 connection=0 ambiguous=0 "
                    "none=1 internal=1 share=50.0% (internal threads left out: 1)")
    assert w.rows() == {}
    assert share.line("total", {"internal": 2}).endswith("share=n/a (internal threads left out: 2)")


# ── 13. The facts of a customer (MIQ-9b) ────────────────────────────────────

#: The keys of a row of ``GET /email/insights`` before MIQ-9b.
ROW_KEYS = {"id", "account_id", "message_id", "attachment_id", "domain", "fact_type",
            "direction", "title", "counterpart", "counterpart_email", "ref", "amount",
            "currency", "due_on", "quote", "confidence", "state"}
KINDS = {"quote": "sales", "order": "sales", "invoice": "finance",
         "purchase_order": "finance"}


class Facts:
    """The facts of a :class:`World`, and the route as one of its members."""

    def __init__(self, w: World, ns: Any) -> None:  # noqa: F811
        self.w, self.mia = w, f"mia-{w.tag}{h.SUFFIX}"
        _set_crm_access(ns, w.org, "everyone", [])

    def add(self, mid: str, amount: str = "100.00", *, currency: str = "INR",
            kind: str = "invoice", aid: str = "", key: str = "") -> str:
        """One fact with no name in its text, so only the link can match one."""
        return str(h.seed(
            self.w.p, "INSERT INTO email_insights (organization_id, account_id, message_id, "
            "domain, fact_type, direction, title, amount, currency, quote, confidence, "
            "extractor_version, dedupe_key) VALUES (CAST(:o AS uuid), CAST(:a AS uuid), "
            "CAST(:m AS uuid), :d, :k, 'receivable', 'A fact', CAST(:n AS numeric), :c, "
            "'q', 0.9, 'fin-1', :key) RETURNING id",
            o=self.w.org, a=aid or self.w.aid, m=mid, d=KINDS[kind], k=kind, n=amount,
            c=currency, key=key or uuid.uuid4().hex))

    def name(self, company: str) -> str:
        return str(h.rows(self.w.p, "SELECT name FROM crm_companies WHERE id = "
                          "CAST(:c AS uuid)", c=company)[0][0])

    async def read(self, who: str | None = None, *, member: str = "",
                   perms: tuple[str, ...] = (CRM,), **over: Any) -> dict[str, Any]:
        args = {"account_id": None, "domain": None, "fact_type": None, "window": "all",
                "state": "all", "limit": 500, "offset": 0, "since": None, "until": None, **over}
        user = _principal(member or self.mia, self.w.org, "feature:email", *perms)
        async with h.as_app(self.w.p, self.w.org):
            return await facts.list_insights(counterpart=who, user=user, **args)


def _ids(body: dict[str, Any]) -> set[str]:
    assert body["total_count"] == len(body["rows"])
    return {row["id"] for row in body["rows"]}


def _sums(body: dict[str, Any]) -> dict[str, tuple[str, int]]:
    assert {t["direction"] for t in body["totals"]} <= {"receivable"}
    return {t["currency"]: (t["amount"], t["count"]) for t in body["totals"]}


@pytest.fixture
def f(ns, w, monkeypatch):  # noqa: F811
    monkeypatch.setattr(get_settings(), "email_insights", True, raising=False)
    monkeypatch.setattr(get_settings(), "email_insights_orgs", "*", raising=False)
    return Facts(w, ns)


async def test_r8_the_total_of_a_customer_is_the_sum_of_its_facts(f) -> None:
    fx, w = mi.build(), f.w
    w.aid = w.box("sales@ourshop.example")
    mids = {m.key: w.mail(m.thread, m.sender, m.recipient, folder=m.folder) for m in fx.mails}
    known = {}
    for cp in fx.counterparts[:3]:
        known[cp.key] = w.company()
        w.contact(cp.person, known[cp.key])
    want: dict[str, dict[str, list[Decimal]]] = {k: {} for k in known}
    sent = Counter()
    for i, m in enumerate(fx.mails):
        if m.amount is None:
            continue
        cur = "USD" if i % 3 == 0 else "INR"
        f.add(mids[m.key], f"{m.amount}.25", currency=cur, kind=m.kind)
        if m.counterpart in known:
            want[m.counterpart].setdefault(cur, []).append(Decimal(f"{m.amount}.25"))
            sent[m.counterpart] += m.folder == "sent" and m.kind == "quote"
    await w.go()
    for cp, company in known.items():
        assert sent[cp] and len(want[cp]) == 2, "own sent quotes, in two currencies"
        got = await f.read(f.name(company))
        assert _sums(got) == {c: (str(sum(v)), len(v)) for c, v in want[cp].items()}
        assert {json.dumps(row["customer"]) for row in got["rows"]} == {
            json.dumps({"id": company, "name": f.name(company)})}
    every = await f.read()
    assert every["total_count"] == sum(1 for m in fx.mails if m.amount is not None)
    named = Counter(row["customer"] and row["customer"]["id"] for row in every["rows"])
    assert {named[c] for c in known.values()} == {
        sum(map(len, want[k].values())) for k in known} and named[None] > 0


async def test_r8_two_contacts_of_one_company_sum_together(f) -> None:
    w = f.w
    company, other = w.company(), w.company()
    for host in ("one", "two"):
        w.contact(w.at(host), company)
    w.contact(w.at("other"), other)
    a = f.add(w.mail("t1", w.at("one"), w.me), "10.10")
    # A mail with no thread is a thread of its own.
    b = f.add(w.mail(None, w.me, w.at("two"), folder="sent"), "20.20", kind="quote")
    f.add(w.mail("t3", w.at("other"), w.me), "5.00")
    await w.go()
    name = f.name(company)
    got = await f.read(name.upper()[2:])
    assert _ids(got) == {a, b} and _sums(got) == {"INR": ("30.30", 2)}
    # The name is plain text: neither sign is a wildcard.
    for odd in (name.replace("-", "_"), "miq9%"):
        assert _ids(await f.read(odd)) == set()
    # The filter goes with the other ones, and the old match still works.
    assert _ids(await f.read(name, fact_type="quote")) == {b}
    h.seed(w.p, "UPDATE email_insights SET counterpart = 'Other Words' WHERE id = "
           "CAST(:i AS uuid)", i=a)
    assert _ids(await f.read("other w")) == {a}
    # A page of one row names the customer of that row, and the total is whole.
    page = await f.read(name, limit=1)
    assert len(page["rows"]) == 1 and page["total_count"] == 2 and page["truncated"]
    assert page["rows"][0]["customer"] == {"id": company, "name": name}


async def test_r8_an_ambiguous_thread_adds_nothing(f) -> None:
    w = f.w
    company, twin = w.company("client"), w.at("client")
    w.contact(twin, company)
    w.contact(twin, w.company())
    w.contact(w.at("clear"), company)
    vague = f.add(w.mail("vague", twin, w.me), "999.00")
    clear = f.add(w.mail("clear", w.at("clear"), w.me), "1.00")
    await w.go()
    got = await f.read(f.name(company))
    assert _ids(got) == {clear} and _sums(got) == {"INR": ("1.00", 1)}
    rows = {r["id"]: r["customer"] for r in (await f.read())["rows"]}
    assert rows[vague] is None and rows[clear]["id"] == company


@pytest.mark.parametrize("closed", ["feature", "rule", "switch"])
async def test_r8_no_crm_access_gives_no_name_and_no_match(f, ns, closed, monkeypatch) -> None:  # noqa: F811
    w = f.w
    company = w.company("client")
    fact = f.add(w.mail("t", w.at("client"), w.me))
    await w.go()
    name = f.name(company)
    assert _ids(await f.read(name)) == {fact}, "with access the link answers"
    perms = () if closed == "feature" else (CRM,)
    if closed == "rule":
        _set_crm_access(ns, w.org, "admins", [])
    if closed == "switch":
        monkeypatch.setattr(get_settings(), "crm_orgs", w.p.org_b, raising=False)
    every = await f.read(perms=perms)
    assert [r["customer"] for r in every["rows"]] == [None] and _ids(every) == {fact}
    # A match alone would show that the link exists. So the answer is the one
    # for a company that nobody has.
    got = await f.read(name, perms=perms)
    assert got == await f.read(f"{NAME}nobody", perms=perms)
    assert got["rows"] == got["totals"] == [] and got["total_count"] == 0


async def test_r8_a_company_that_does_not_open_gives_nothing(f, monkeypatch) -> None:
    """The answer follows ``open_refs`` for EACH company, never one gate for all."""
    w = f.w
    seen, shut = w.company("seen"), w.company("shut")
    a = f.add(w.mail("a", w.at("seen"), w.me), "1.00")
    b = f.add(w.mail("b", w.at("shut"), w.me), "2.00")
    await w.go()
    real = visibility.open_refs

    async def _one(user: Any, refs: Any, **k: Any) -> set[str]:
        return await real(user, refs, **k) - {f"company:{shut}"}

    monkeypatch.setattr(visibility, "open_refs", _one)
    got = await f.read(NAME)
    assert _ids(got) == {a} and _sums(got) == {"INR": ("1.00", 1)}
    rows = {r["id"]: r["customer"] for r in (await f.read())["rows"]}
    assert rows == {a: {"id": seen, "name": f.name(seen)}, b: None}


async def test_r8_a_second_member_gets_nothing_of_the_link(f, monkeypatch) -> None:
    """Row level security binds the org only. Rita is of the same org and she
    opens the same CRM. One thread key is in both mailboxes, as an IMAP root."""
    w = f.w
    company = w.company("client")
    rita, name = f"rita-{w.tag}{h.SUFFIX}", f.name(company)
    second = w.box(f"rita@our-{w.tag}.test", owner=f"rita-{w.tag}")
    mine = f.add(w.mail("root", w.at("client"), w.me), "7.00")
    hers = f.add(w.mail("root", w.at("stranger"), w.me, aid=second), "9.00", aid=second)
    await w.go()
    await w.run(lambda db: job.reconcile(db, w.org, second))
    assert w.rows()["root"][0] == company and w.rows(second)["root"][0] is None
    asked: list[str] = []
    real = visibility.open_refs

    async def _spy(user: Any, refs: Any, **k: Any) -> set[str]:
        asked.extend(refs)
        return await real(user, refs, **k)

    monkeypatch.setattr(visibility, "open_refs", _spy)
    # Rita gets no match, no name, and no question about the company.
    for over in ({}, {"account_id": second}, {"account_id": w.aid}):
        assert _ids(await f.read(name, member=rita, **over)) == set()
    every = await f.read(member=rita)
    assert _ids(every) == {hers} and every["rows"][0]["customer"] is None
    nobody = f"no-box-{w.tag}{h.SUFFIX}"
    assert _ids(await f.read(name, member=nobody)) == set()
    assert asked == [], "the thread of another member is never read"
    # Mia gets her own facts only.
    got = await f.read(name)
    assert _ids(got) == {mine} and _sums(got) == {"INR": ("7.00", 1)}
    assert asked == [f"company:{company}"], "the filter opened it, so the row asks no more"


@pytest.mark.parametrize("second", ["own", "shared"])
async def test_r8_one_thread_key_in_two_mailboxes_of_the_reader(f, second, monkeypatch) -> None:
    """Mia reads both mailboxes. The thread key is one, and only one mailbox
    links it. The link of a mailbox never answers for a fact of the other."""
    w = f.w
    company = w.company("client")
    owner = f"mia-{w.tag}" if second == "own" else f"rita-{w.tag}"
    other = w.box(f"info@our-{w.tag}.test", owner=owner)
    if second == "shared":
        monkeypatch.setattr(get_settings(), "email_shared_mailbox", True, raising=False)
        h.seed(w.p, "UPDATE email_accounts SET shared_since = now() WHERE id = "
               "CAST(:a AS uuid)", a=other)
        h.seed(w.p, "INSERT INTO email_mailbox_grants (organization_id, account_id, subject, "
               "level, created_by) VALUES (CAST(:o AS uuid), CAST(:a AS uuid), :s, 'read', "
               "'admin@miq9.test')", o=w.org, a=other, s=f.mia.lower())
    linked = f.add(w.mail("root", w.at("client"), w.me), "7.00")
    bare = f.add(w.mail("root", w.at("stranger"), w.me, aid=other), "9.00", aid=other)
    await w.go()
    await w.run(lambda db: job.reconcile(db, w.org, other))
    assert w.rows()["root"][0] == company and w.rows(other)["root"][0] is None
    name = f.name(company)
    every = await f.read()
    assert {r["id"]: r["customer"] for r in every["rows"]} == {
        linked: {"id": company, "name": name}, bare: None}, "Mia reads both facts"
    got = await f.read(name)
    assert _ids(got) == {linked} and _sums(got) == {"INR": ("7.00", 1)}
    assert _ids(await f.read(name, account_id=other)) == set()


@pytest.mark.parametrize("why", ["refused", "failed"])
async def test_r8_a_row_that_matches_by_its_text_names_no_shut_company(
        f, monkeypatch, why) -> None:
    """One row matches by the company that opened, and one by its mail text. The
    second is of a company that does not open, or whose check failed."""
    w = f.w
    seen, shut = w.company("seen"), w.company("shut")
    a = f.add(w.mail("a", w.at("seen"), w.me), "1.00")
    b = f.add(w.mail("b", w.at("shut"), w.me), "2.00")
    await w.go()
    name = f.name(seen)
    h.seed(w.p, "UPDATE email_insights SET counterpart = :n WHERE id = CAST(:i AS uuid)",
           i=b, n=name)
    real = visibility.open_refs

    async def _one(user: Any, refs: Any, **k: Any) -> set[str]:
        if f"company:{shut}" in refs and why == "failed":
            raise RuntimeError(shut)
        return await real(user, refs, **k) - {f"company:{shut}"}

    monkeypatch.setattr(visibility, "open_refs", _one)
    said: list[Any] = []
    monkeypatch.setattr(facts, "_log", SimpleNamespace(
        warning=lambda *a, **k: said.append((a, k))))
    got = await f.read(name)
    assert _sums(got) == {"INR": ("3.00", 2)}
    assert len(said) == (why == "failed") and shut not in str(said), "no id in the log"
    assert {r["id"]: r["customer"] for r in got["rows"]} == {
        a: {"id": seen, "name": name}, b: None}


async def test_r8_one_invoice_in_two_mailboxes_counts_once(f) -> None:
    w = f.w
    company = w.company("client")
    second = w.box(f"info@our-{w.tag}.test")
    one = f.add(w.mail("t", w.at("client"), w.me), "50.00", key="invoice|inv-1")
    two = f.add(w.mail("t", w.at("client"), w.me, aid=second), "50.00", aid=second,
                key="invoice|inv-1")
    await w.go()
    await w.run(lambda db: job.reconcile(db, w.org, second))
    name = f.name(company)
    pooled = await f.read(name)
    assert _ids(pooled) == {one} and _sums(pooled) == {"INR": ("50.00", 1)}
    assert _ids(await f.read(name, account_id=second)) == {two}


def _many(f: Facts, n: int, name: str = "miq9-many") -> None:
    """*n* companies, each with one thread and one fact of INR 1."""
    h.seed(f.w.p, "WITH co AS (INSERT INTO crm_companies (name, organization_id) SELECT "
           ":name || ' ' || i, CAST(:o AS uuid) FROM generate_series(1, :n) i RETURNING id), "
           "num AS (SELECT id, row_number() OVER () AS i FROM co), "
           "em AS (INSERT INTO email_messages (account_id, provider_message_id, thread_id, "
           "folder, from_address, to_addresses, subject, received_at, organization_id) SELECT "
           "CAST(:a AS uuid), :name || i, :name || i, 'inbox', '{}', '[]', 's', now(), "
           "CAST(:o AS uuid) FROM num RETURNING id, thread_id), "
           "tc AS (INSERT INTO email_thread_counterparts (organization_id, account_id, "
           "thread_key, basis_message_id, counterpart_company_id, outcome) SELECT "
           "CAST(:o AS uuid), CAST(:a AS uuid), em.thread_id, em.id, num.id, 'contact' "
           "FROM em JOIN num ON em.thread_id = :name || num.i RETURNING 1) "
           "INSERT INTO email_insights (organization_id, account_id, message_id, domain, "
           "fact_type, direction, title, amount, currency, quote, confidence, "
           "extractor_version, dedupe_key) SELECT CAST(:o AS uuid), CAST(:a AS uuid), em.id, "
           "'finance', 'invoice', 'receivable', 'x', 1, 'INR', 'q', 0.9, 'fin-1', "
           "em.thread_id FROM em", a=f.w.aid, o=f.w.org, n=n, name=name)


def _count_steps(monkeypatch: Any, shut: int = 0) -> list[list[str]]:
    """The refs of each ``open_refs`` call. The first *shut* calls open nothing."""
    steps: list[list[str]] = []
    real = visibility.open_refs

    async def _spy(user: Any, refs: Any, **k: Any) -> set[str]:
        steps.append(list(refs))
        return set() if len(steps) <= shut else await real(user, refs, **k)

    monkeypatch.setattr(visibility, "open_refs", _spy)
    return steps


async def test_r8_more_companies_than_one_page_of_the_crm_all_count(f, monkeypatch) -> None:
    """The CRM opens 100 records for each call and drops the rest with no word."""
    n = facts._MAX_CUSTOMERS
    _many(f, n)
    steps = _count_steps(monkeypatch)
    got = await f.read("miq9-many")
    assert _sums(got) == {"INR": (f"{n}.00", n)}
    assert None not in [r["customer"] for r in got["rows"]]
    assert [len(x) for x in steps] == [100] * 5


async def test_r8_a_name_of_too_many_companies_is_refused_and_never_cut(f, monkeypatch) -> None:
    n = facts._MAX_CUSTOMERS + 1
    _many(f, n)
    steps = _count_steps(monkeypatch)
    with pytest.raises(HTTPException) as err:
        await f.read("miq9-many")
    assert (err.value.status_code, err.value.detail) == (422, facts._TOO_WIDE)
    assert "miq9" not in err.value.detail and "compan" not in err.value.detail
    assert len(steps) == 1, "one check is enough to refuse"
    assert _sums(await f.read("miq9-many 77")) == {"INR": ("1.00", 1)}


async def test_r8_too_wide_is_refused_when_only_a_later_company_opens(f, monkeypatch) -> None:
    _many(f, facts._MAX_CUSTOMERS + 1)
    steps = _count_steps(monkeypatch, shut=5)
    with pytest.raises(HTTPException):
        await f.read("miq9-many")
    assert len(steps) == 6


async def test_r8_too_wide_tells_a_member_with_no_crm_nothing(f) -> None:
    _many(f, facts._MAX_CUSTOMERS + 1)
    got = await f.read("miq9-many", perms=())
    assert got == await f.read(f"{NAME}nobody", perms=())
    assert got["total_count"] == 0


async def test_r8_only_a_company_with_a_fact_of_the_request_is_checked(f, monkeypatch) -> None:
    w = f.w
    with_fact, bare = w.company("client"), w.company("bare")
    f.add(w.mail("t", w.at("client"), w.me))
    w.mail("u", w.at("bare"), w.me)
    await w.go()
    assert w.rows()["u"][0] == bare
    steps = _count_steps(monkeypatch)
    # An invoice is finance, it is open, and it has no due date.
    for over in ({"domain": "sales"}, {"fact_type": "order"}, {"state": "done"},
                 {"window": "overdue"}):
        assert _ids(await f.read(NAME, **over)) == set()
    assert steps == []
    assert len(_ids(await f.read(NAME))) == 1
    assert steps == [[f"company:{with_fact}"]]


async def _http(f: Facts, who: str) -> Any:
    return await _route(f, "/email/insights", {
        "counterpart": who, "window": "all", "state": "all", "limit": 500})


async def _route(f: Facts, path: str, params: dict[str, Any]) -> Any:
    """A GET through the router and the 503 of ``main.py``."""
    import httpx
    from acb_auth import get_current_user
    from fastapi import FastAPI
    from gateway.main import _db_unavailable
    from gateway.routes.email import router

    app = FastAPI()
    app.add_exception_handler(Exception, _db_unavailable)
    app.include_router(router)
    user = _principal(f.mia, f.w.org, "feature:email", CRM)
    app.dependency_overrides[get_current_user] = lambda: user
    transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
    async with h.as_app(f.w.p, f.w.org), httpx.AsyncClient(
            transport=transport, base_url="http://t.test") as client:
        return await client.get(path, params=params)


@pytest.mark.parametrize("fails", ["first", "second", "gate"])
async def test_r8_a_check_that_failed_is_a_503_and_never_a_low_total(
        f, monkeypatch, fails) -> None:
    """The fault starts in the CRM's own read, so each layer above must let it
    through: the gates, the source, ``open_refs`` and the route."""
    from sqlalchemy.exc import TimeoutError as PoolTimeout

    _many(f, 150)
    fine = await _http(f, "miq9-many")
    assert fine.status_code == 200 and fine.json()["total_count"] == 150
    module, name = (crm_access, "read_settings") if fails == "gate" else (
        crm_records, "open_records")
    real, calls = getattr(module, name), []

    async def _fault(*a: Any, **k: Any) -> Any:
        calls.append(1)
        if len(calls) == (2 if fails == "second" else 1):
            raise PoolTimeout("QueuePool limit reached, connection timed out")
        return await real(*a, **k)

    monkeypatch.setattr(module, name, _fault)
    got = await _http(f, "miq9-many")
    assert got.status_code == 503 and got.json()["code"] == "db_busy"
    assert got.headers["retry-after"] == "3"
    assert "miq9" not in got.text and "compan" not in got.text.lower()
    assert len(calls) == (2 if fails == "second" else 1)


async def test_r8_a_fault_of_the_label_leaves_the_totals_alone(f, monkeypatch) -> None:
    w = f.w
    w.company("client")
    f.add(w.mail("t", w.at("client"), w.me), "7.00")
    await w.go()
    fine = await f.read()

    async def _fault(*_a: Any, **_k: Any) -> Any:
        raise RuntimeError("the check failed")

    monkeypatch.setattr(crm_records, "open_records", _fault)
    got = await f.read()
    assert fine["rows"][0].pop("customer") is not None
    assert got["rows"][0].pop("customer") is None
    assert got == fine
    # The other callers of ``open_refs`` keep their answer.
    async with h.as_app(w.p, w.org):
        user = _principal(f.mia, w.org, CRM)
        ref = f"company:{uuid.uuid4()}"
        assert await visibility.open_refs(user, [ref]) == set()
        with pytest.raises(RuntimeError):
            await visibility.open_refs(user, [ref], strict=True)


async def test_r8_the_flag_off_is_the_answer_of_before(f, monkeypatch) -> None:
    w = f.w
    company = w.company("client")
    f.add(w.mail("t", w.at("client"), w.me))
    text_match = f.add(w.mail("u", w.at("stranger"), w.me), "3.00")
    h.seed(w.p, "UPDATE email_insights SET counterpart = :n WHERE id = CAST(:i AS uuid)",
           i=text_match, n=f.name(company))
    await w.go()
    ran: list[str] = []
    real = facts._tenant_session

    @asynccontextmanager
    async def _spy(*a: Any, **k: Any) -> Any:
        async with real(*a, **k) as db:
            class Db:
                async def execute(self, sql: Any, *args: Any) -> Any:
                    ran.append(str(sql))
                    return await db.execute(sql, *args)

                def begin_nested(self) -> Any:
                    return db.begin_nested()

            yield Db()

    monkeypatch.setattr(facts, "_tenant_session", _spy)
    on = await f.read()
    asked = len(ran)
    monkeypatch.setattr(get_settings(), "email_thread_counterparts_orgs", w.p.org_b,
                        raising=False)

    async def _no(*_a: Any, **_k: Any) -> Any:
        raise AssertionError("the flag is off for this org")

    monkeypatch.setattr(visibility, "open_refs", _no)
    ran.clear()
    off = await f.read()
    named = await f.read(f.name(company))
    # Eight for each read: the four of before MIQ-9b, and the mails with more files with
    # its time limit (MIQ-9q).
    assert len(ran) == 16 and asked == 9, "no statement of the link with the flag off"
    assert not [q for q in ran if "counterparts" in q or "crm_companies" in q
                or "customers" in q]
    assert ran[9] == ran[1].replace(
        " ORDER BY em.dedupe_key", " AND (em.counterpart ILIKE :who ESCAPE '\\' "
        "OR em.counterpart_email ILIKE :who ESCAPE '\\') ORDER BY em.dedupe_key")
    assert _ids(named) == {text_match}, "the name in the mail text still matches"
    assert {frozenset(r) for r in off["rows"]} == {frozenset(ROW_KEYS)}
    for row in on["rows"]:
        assert row.pop("customer", "absent") != "absent"
    assert json.dumps(on) == json.dumps(off), "byte for byte, but for the new key"


# ── 14. The facts of a period (MIQ-9c) ──────────────────────────────────────

Y25 = {"since": "2025-01-01", "until": "2025-12-31"}
Y26 = {"since": "2026-01-01", "until": "2026-12-31"}
MAY25, MAY26 = datetime(2025, 5, 1, tzinfo=UTC), datetime(2026, 5, 1, tzinfo=UTC)


async def test_r8_one_year_of_a_customer_holds_that_year_only(f) -> None:
    w = f.w
    company, other = w.company("client"), w.company("other")
    want: dict[str, set[str]] = {"25": set(), "26": set()}
    n = 0
    for year, at in (("25", MAY25), ("26", MAY26)):
        for cur in ("INR", "INR", "USD"):
            n += 1
            want[year].add(f.add(
                w.mail(f"t{n}", w.at("client"), w.me, at=at + timedelta(days=n)),
                f"{10 ** n}.00", currency=cur, kind="purchase_order"))
        f.add(w.mail(f"o{year}", w.at("other"), w.me, at=at), "5.00", kind="purchase_order")
        # An invoice of the same sale never adds to the orders.
        f.add(w.mail(f"i{year}", w.at("client"), w.me, at=at), "7.00")
    await w.go()
    assert other
    name = f.name(company)
    sums = {"25": {"INR": ("110.00", 2), "USD": ("1000.00", 1)},
            "26": {"INR": ("110000.00", 2), "USD": ("1000000.00", 1)}}
    for year, days in (("25", Y25), ("26", Y26)):
        got = await f.read(name, fact_type="purchase_order", **days)
        assert _ids(got) == want[year] and _sums(got) == sums[year]
        assert {r["customer"]["id"] for r in got["rows"]} == {company}
        # A page of one row, and each page: the count and the totals are whole.
        for skip in range(3):
            page = await f.read(name, fact_type="purchase_order", limit=1, offset=skip, **days)
            assert [r["id"] for r in page["rows"]] == [got["rows"][skip]["id"]]
            assert page["total_count"] == 3 and _sums(page) == sums[year]
            assert page["truncated"] is (skip < 2)


@pytest.mark.parametrize("first", [MAY25, MAY26], ids=["old-first", "new-first"])
async def test_r8_the_periods_add_up_and_a_fact_counts_once(f, first) -> None:
    """One key in two mailboxes, in two years. The survivor is the row that was
    written first, and only the date of ITS mail counts."""
    w = f.w
    company = w.company("client")
    second = w.box(f"info@our-{w.tag}.test")
    later = MAY26 if first == MAY25 else MAY25
    one = f.add(w.mail("t", w.at("client"), w.me, at=first), "50.00", key="invoice|inv-1")
    f.add(w.mail("t", w.at("client"), w.me, aid=second, at=later), "50.00", aid=second,
          key="invoice|inv-1")
    alone = {MAY25: f.add(w.mail("a", w.at("client"), w.me, at=MAY25), "1.00"),
             MAY26: f.add(w.mail("b", w.at("client"), w.me, at=MAY26), "2.00")}
    lost = w.mail("c", w.at("client"), w.me)
    f.add(lost, "4.00")
    h.seed(w.p, "UPDATE email_messages SET received_at = NULL WHERE id = CAST(:i AS uuid)",
           i=lost)
    await w.go()
    await w.run(lambda db: job.reconcile(db, w.org, second))
    days = {MAY25: Y25, MAY26: Y26}
    for who in (None, f.name(company)):
        mine, twin = await f.read(who, **days[first]), await f.read(who, **days[later])
        every = await f.read(who)
        assert _ids(mine) == {one, alone[first]}
        assert _ids(twin) == {alone[later]}
        assert mine["undated"] == twin["undated"] == 1
        assert mine["total_count"] + twin["total_count"] + 1 == every["total_count"] == 4
        assert _sums(every) == {"INR": ("57.00", 4)}
        assert sum(Decimal(_sums(b)["INR"][0]) for b in (mine, twin)) == Decimal("53.00")


async def test_r8_a_customer_match_in_one_mailbox_never_moves_a_fact_to_two_years(f) -> None:
    """The first row of the key matches by its LINK, and its twin by its TEXT.
    With the dates in the search for the customers, the year of the twin finds
    no company. The first row then leaves the fold, and the twin counts too."""
    w = f.w
    company = w.company("client")
    second = w.box(f"info@our-{w.tag}.test")
    name = f.name(company)
    one = f.add(w.mail("t", w.at("client"), w.me, at=MAY25), "50.00", key="invoice|inv-1")
    two = f.add(w.mail("t", w.at("stranger"), w.me, aid=second, at=MAY26), "50.00",
                aid=second, key="invoice|inv-1")
    await w.go()
    await w.run(lambda db: job.reconcile(db, w.org, second))
    assert w.rows()["t"][0] == company and w.rows(second)["t"][0] is None
    for by_text in (False, True):
        if by_text:
            h.seed(w.p, "UPDATE email_insights SET counterpart = :n WHERE id = "
                   "CAST(:i AS uuid)", i=two, n=name)
        assert _ids(await f.read(name)) == {one}
        assert _ids(await f.read(name, **Y25)) == {one}
        year = await f.read(name, **Y26)
        assert _ids(year) == set() and year["totals"] == [] and year["undated"] == 0
    # The second mailbox alone holds its own fact, in its own year.
    assert _ids(await f.read(name, account_id=second, **Y26)) == {two}


async def test_r8_dates_open_no_fact_of_another_member(f) -> None:
    w = f.w
    company = w.company("client")
    rita, name = f"rita-{w.tag}{h.SUFFIX}", f.name(company)
    hers_box = w.box(f"rita@our-{w.tag}.test", owner=f"rita-{w.tag}")
    apart = w.box(f"nda@our-{w.tag}.test")
    h.seed(w.p, "UPDATE email_accounts SET in_all_inboxes = false WHERE id = "
           "CAST(:a AS uuid)", a=apart)
    mine = f.add(w.mail("t", w.at("client"), w.me, at=MAY26), "7.00")
    hers = f.add(w.mail("t", w.at("client"), w.me, aid=hers_box, at=MAY26), "9.00",
                 aid=hers_box)
    nda = f.add(w.mail("t", w.at("client"), w.me, aid=apart, at=MAY26), "3.00", aid=apart)
    # An undated mail of each one: a count tells about another mailbox too.
    for box in (hers_box, apart):
        lost = w.mail("u", w.at("client"), w.me, aid=box)
        f.add(lost, aid=box)
        h.seed(w.p, "UPDATE email_messages SET received_at = NULL WHERE id = "
               "CAST(:i AS uuid)", i=lost)
    await w.go()
    for box in (hers_box, apart):
        await w.run(lambda db, box=box: job.reconcile(db, w.org, box))
    for who in (None, name):
        got = await f.read(who, **Y26)
        assert _ids(got) == {mine} and _sums(got) == {"INR": ("7.00", 1)}
        assert got["undated"] == 0
        theirs = await f.read(who, member=rita, **Y26)
        assert _ids(theirs) == {hers} and theirs["undated"] == 1
        shut = await f.read(who, account_id=hers_box, **Y26)
        assert shut["rows"] == shut["totals"] == [] and shut["undated"] == 0
        own = await f.read(who, account_id=apart, **Y26)
        assert _ids(own) == {nda} and own["undated"] == 1
    # A member with no CRM access: no name, and no match by it.
    every = await f.read(perms=(), **Y26)
    assert _ids(every) == {mine} and every["rows"][0]["customer"] is None
    named = await f.read(name, perms=(), **Y26)
    assert named == await f.read(f"{NAME}nobody", perms=(), **Y26)
    assert named["total_count"] == named["undated"] == 0


async def test_r8_the_demo_question_through_the_real_tool(f, monkeypatch) -> None:
    """"What did customer Z order from us this year?" on the fixture of MIQ-1:
    the REAL tool, its real ``_get``, the real route and the real SQL. Only the
    network is a fake. It does not prove that a model picks these arguments."""
    from zoneinfo import ZoneInfo

    from tests.unit.test_email_insights_route import agents

    fx, w = mi.build(), f.w
    w.aid = w.box("sales@ourshop.example")
    # The customer with orders in both years, and the most of them.
    zed = max(fx.counterparts, key=lambda c: min(sum(
        m.counterpart == c.key and m.kind == "order" and m.received_at.startswith(y)
        for m in fx.mails) for y in ("2025", "2026")))
    company = w.company()
    w.contact(zed.person, company)
    want: dict[int, list[Decimal]] = {}
    for m in fx.mails:
        at = datetime.fromisoformat(m.received_at)
        mid = w.mail(m.thread, m.sender, m.recipient, folder=m.folder, at=at)
        if m.kind not in ("order", "invoice"):
            continue
        # The extractor writes an order as ``finance`` and ``purchase_order``.
        f.add(mid, f"{m.amount}.00",
              kind="purchase_order" if m.kind == "order" else "invoice")
        if m.kind == "order" and m.counterpart == zed.key:
            want.setdefault(at.astimezone(ZoneInfo("Asia/Kolkata")).year, []).append(
                Decimal(m.amount))
    assert want[2026] and want[2025], "the fixture has orders in both years"
    await w.go()

    async def _request(method: str, path: str, *, params: dict[str, Any],
                       **_kw: Any) -> Any:
        resp = await _route(f, path, params)
        agents._raise_if_error(resp, method, path)
        return resp

    monkeypatch.setattr(agents, "_request", _request)
    name = f.name(company)

    async def ask(**days: str) -> str:
        return await agents.query_insights(
            "finance", fact_type="purchase_order", window="all", counterpart=name,
            limit=500, **days)

    for year in (2025, 2026):
        out = (await ask(since=date(year, 1, 1).isoformat(),
                         until=date(year, 12, 31).isoformat())).splitlines()
        n = len(want[year])
        assert out[0] == f"Facts from mail (window all): {n} of {n} shown."
        assert out[1] == f"Period: mail of {year}-01-01 to {year}-12-31 (Asia/Kolkata)."
        assert [x for x in out if x.startswith("•")] == [
            f"• INR receivable: {sum(want[year])}.00 ({n} facts)"]
        assert sum(f"customer {name}" in x for x in out) == n
    every = (await ask()).splitlines()
    assert every[1] == "Period: mail of all dates."
    amounts = [a for year in want.values() for a in year]
    assert f"• INR receivable: {sum(amounts)}.00 ({len(amounts)} facts)" in every
