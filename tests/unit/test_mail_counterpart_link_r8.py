"""R8 — WS-MIQ MIQ-9a (task 5663): the customer of a mail thread.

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
12. the flag off: no session and no row. The seed, the job and the share script.

⚠️ It SKIPS without ``TENANT_LADDER_DATABASE_URL``, and a skip is not a pass::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_mail_counterpart_link_r8.py -p no:xdist -rs -q
"""
from __future__ import annotations

import importlib.util
import json
import uuid
from collections import Counter
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import get_settings
from email_ingestion import imap_threads
from gateway.jobs import worker
from gateway.kb_entities import graph
from gateway.routes.email.automation import identity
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
            "credentials_encrypted, organization_id) VALUES (:u, 'microsoft', :a, 'x', "
            "CAST(:o AS uuid)) RETURNING id",
            u=(owner or f"mia-{self.tag}") + h.SUFFIX, a=address, o=self.org))

    def at(self, host: str, who: str = "buyer") -> str:
        return f"{who}@{host}-{self.tag}.test"

    def mail(self, thread: str | None, sender: str, to: str | list[str], *, cc: tuple = (),
             folder: str = "inbox", aid: str = "", mid: str = "",
             refs: list[str] | None = None, same_time: bool = False) -> str:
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
            r=START + timedelta(minutes=self.clock)))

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

    async def plan(db: Any) -> str:
        await job.reconcile(db, w.org, w.aid)
        return (await db.execute(text("SHOW enable_nestloop"))).scalar_one()

    # A bad row estimate took a mailbox of 56,000 mails past 200 s.
    assert await w.run(plan) == "off"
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
    await w.go()
    assert w.rows()["t"][0] == matched
    listed = {e["ref_id"]: e for e in await _listed(
        ns, _principal(member, w.org, CRM), "customer")}
    for company in (matched, plain):
        assert listed[company]["id"] is None and listed[company]["page_id"] is None
    assert h.rows(w.p, "SELECT 1 FROM kb_entities WHERE ref_table = 'crm_companies'") == []
    assert h.rows(w.p, "SELECT 1 FROM kb_links WHERE created_by NOT IN ('system', :r)",
                  r=graph.RESOLVER) == [], "the job writes no edge"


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
