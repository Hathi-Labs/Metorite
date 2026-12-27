"""The one list of free mail hosts, and its effect at each reader (task 6468).

Spec: ``project-docs/specs/knowledge_graph.md`` §4.1. Code:
``routes/email/mailbox_identity.CONSUMER_DOMAINS``.

R7 fence ``free-mail-hosts``: the list is exactly :data:`BEFORE` and
:data:`ADDED`, so a host that somebody adds or drops fails here first. The
cleaner, the drafter and the reply card read this list and hold no list of their
own (tasks 6670 and 6903).

The list is a part of two stored things, and a longer list must repair both in
place:

* ``email_thread_counterparts.counterpart_key``: the same row takes the new key.
* the ``domain_company`` edges of the graph: the sweep deletes them.

The dedupe key of ``email_insights`` never reads the list, so an old fact and a
new read of its mail keep one key.

⚠️ The R8 half SKIPS without ``TENANT_LADDER_DATABASE_URL``, and a skip is not
a pass::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_free_mail_hosts.py -p no:xdist -rs -q
"""
from __future__ import annotations

import ast
import inspect
import re
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

pytest.importorskip("sqlalchemy")

from gateway.kb_entities import graph
from gateway.kb_entities import graph_connections as gc
from gateway.routes.email.automation import cleanup, drafting, learning, reply_card
from gateway.routes.email.automation import insights_store as store
from gateway.routes.email.mailbox_identity import (
    CONSUMER_DOMAINS,
    display_labels,
    work_domain,
)
from gateway.routes.email.transport.contacts import _org_from_domain
from gateway.routes.email.transport.search import _clean_keys
from sqlalchemy import text

from tests.unit import _miq_mail_files as h
from tests.unit._email_fakes import bind_db
from tests.unit.test_mail_counterpart_link_r8 import (  # noqa: F401 — fixtures
    _DB_GATE,
    app_engine,
    promoted,
    w,
)

#: The list of before task 6468.
_BEFORE_TEXT = """
outlook.com hotmail.com live.com msn.com passport.com outlook.in hotmail.co.uk
live.in gmail.com googlemail.com yahoo.com yahoo.co.in ymail.com icloud.com
me.com mac.com proton.me protonmail.com aol.com zoho.com gmx.com
"""
BEFORE = frozenset(_BEFORE_TEXT.split())

#: Each host that task 6468 added.
_ADDED_TEXT = """
windowslive.com
outlook.at outlook.be outlook.cl outlook.co.id outlook.co.il outlook.co.nz
outlook.co.th outlook.com.au outlook.com.br outlook.com.pe outlook.com.tr
outlook.com.vn outlook.cz outlook.de outlook.dk outlook.es outlook.fr
outlook.hu outlook.ie outlook.it outlook.my outlook.ph outlook.pt outlook.sg
outlook.sk
hotmail.be hotmail.ca hotmail.ch hotmail.co.il hotmail.co.in hotmail.co.jp
hotmail.co.kr hotmail.co.nz hotmail.co.th hotmail.co.za hotmail.com.au
hotmail.com.br hotmail.com.tr hotmail.cz hotmail.de hotmail.dk hotmail.es
hotmail.fi hotmail.fr hotmail.gr hotmail.hu hotmail.it hotmail.my hotmail.nl
hotmail.no hotmail.ph hotmail.se hotmail.sg
live.at live.be live.ca live.cl live.cn live.co.kr live.co.uk live.co.za
live.com.ar live.com.au live.com.mx live.com.sg live.de live.dk live.fr
live.ie live.it live.nl live.no live.ru live.se
rocketmail.com
yahoo.at yahoo.be yahoo.ca yahoo.co.id yahoo.co.il yahoo.co.jp yahoo.co.kr
yahoo.co.nz yahoo.co.th yahoo.co.uk yahoo.co.za yahoo.com.ar yahoo.com.au
yahoo.com.br yahoo.com.co yahoo.com.hk yahoo.com.mx yahoo.com.my yahoo.com.ph
yahoo.com.sg yahoo.com.tr yahoo.com.tw yahoo.com.vn yahoo.cz yahoo.de yahoo.dk
yahoo.es yahoo.fi yahoo.fr yahoo.gr yahoo.hu yahoo.ie yahoo.in yahoo.it
yahoo.nl yahoo.no yahoo.pl yahoo.pt yahoo.ro yahoo.se
aol.co.uk aol.de aol.fr aim.com
rediffmail.com zohomail.com zohomail.in
pm.me tutanota.com tutanota.de tutamail.com tuta.io tuta.com keemail.me
hushmail.com fastmail.com fastmail.fm hey.com
gmx.net gmx.de gmx.at gmx.ch gmx.us gmx.co.uk gmx.fr gmx.es web.de mail.com
freenet.de laposte.net libero.it seznam.cz wp.pl o2.pl
yandex.com yandex.ru ya.ru mail.ru inbox.ru list.ru bk.ru rambler.ru ukr.net
qq.com foxmail.com 163.com 126.com yeah.net sina.com sohu.com naver.com
hanmail.net daum.net uol.com.br bol.com.br
"""

#: Each host that task 6670 added. The proof is its MX record of 2026-12-26:
#: ``{apc,nam,eur}.olc.protection.outlook.com`` for each Microsoft host,
#: ``mta5.am0.yahoodns.net`` for the hosts of Peru and Venezuela, and
#: ``europe.mta.mail.yahoo.com`` for Ukraine, as for ``yahoo.de``.
_ADDED_6670_TEXT = """
live.co.in live.jp
outlook.jp outlook.kr outlook.sa outlook.com.ar outlook.com.gr
hotmail.co.id hotmail.com.ar hotmail.com.hk hotmail.com.vn hotmail.ie hotmail.pt
yahoo.com.pe yahoo.com.ua yahoo.com.ve
"""
ADDED = frozenset(_ADDED_TEXT.split()) | frozenset(_ADDED_6670_TEXT.split())

#: Real companies, near names, and country forms that belong to other people.
NOT_FREE = (
    "fracktal.in", "hathilabs.com", "acme.co.uk",
    "myrediffmail.com", "rediffmail.com.example", "mail.rediffmail.com",
    "rediff.com", "zohocorp.com", "yahoo-inc.com",
    "notgmail.com", "gmail.co", "webmail.de", "comcast.net",
    "outlook.co.uk", "outlook.ch", "outlook.se", "hotmail.pl", "live.com.sa",
    # No proof: Rediff serves its mail, but nothing shows that a stranger gets
    # an address there. Rediff also sells work mail.
    "rediffmail.in",
)

#: One host of each group for the reads that need a database.
SAMPLE = ("rediffmail.com", "yahoo.in", "yahoo.co.uk")


# ── The list ────────────────────────────────────────────────────────────────


def test_the_list_is_exactly_the_named_hosts() -> None:
    assert not BEFORE & ADDED
    assert BEFORE | ADDED == CONSUMER_DOMAINS


@pytest.mark.parametrize("host", NOT_FREE)
def test_a_company_host_and_a_near_name_stay_companies(host) -> None:
    address = f"dana@{host}"
    assert host not in CONSUMER_DOMAINS
    assert work_domain(address) == host
    assert display_labels([("a", address, None)]) != {"a": "Personal"}
    assert graph.domain_key(address) == graph.website_key(host) == host
    assert _clean_keys([], [host]) == ([], [host])


# ── The readers with no database ────────────────────────────────────────────


@pytest.mark.parametrize("host", sorted(ADDED))
def test_each_added_host_names_nobody_at_each_reader(host) -> None:
    address = f"dana@{host.upper()}"
    # The mailbox: its label, and the domain that the composer warns about.
    assert display_labels([("a", address, "Outlook")]) == {"a": "Personal"}
    assert work_domain(address) is None
    # The contact card.
    assert _org_from_domain(host) is None
    # The related mail of the company search.
    assert _clean_keys([address], [host.upper(), "fracktal.in"]) == (
        [address.lower()], ["fracktal.in"])
    # The keys of a Books customer: the address stays, the domain goes.
    _, keys = gc.record_keys({"contact_id": "7", "contact_type": "customer",
                              "email": address, "website": f"https://www.{host}/"}, None)
    assert keys == {("address", address.lower())}
    # The SQL of the graph.
    (form,) = [f for f in graph.RESOLVE_FORMS if f.relation == "domain_company"]
    for sql in (form.select, graph.ONE_COMPANY_HOSTS_SQL, graph.THREAD_COUNTERPARTS_SQL):
        assert f"'{host}'" in sql


def test_a_label_that_the_member_chose_stays() -> None:
    """A default label changes ("Rediffmail" to "Personal"). A chosen one never does."""
    assert display_labels([("a", "dana@rediffmail.com", "Rediffmail")]) == {"a": "Rediffmail"}
    assert display_labels([
        ("a", "dana@rediffmail.com", None), ("b", "dana.v@gmail.com", None),
    ]) == {"a": "Dana", "b": "Dana.v"}


def test_two_personal_mailboxes_with_one_local_part_show_their_address() -> None:
    assert display_labels([
        ("a", "dana@gmail.com", None), ("b", "dana@yahoo.co.uk", None),
    ]) == {"a": "dana@gmail.com", "b": "dana@yahoo.co.uk"}


def test_the_dedupe_key_of_a_fact_never_reads_the_list() -> None:
    """The keys of before the list grew. A stored fact at one of these hosts and
    a second read of its mail must keep one key, else one order counts twice."""
    from decimal import Decimal

    def key(ref: str | None) -> str:
        return store.dedupe_key(
            {"fact_type": "purchase_order", "ref": ref, "amount": Decimal("5000"),
             "currency": "INR", "quote": "q"},
            message_id="m", counterpart_email="Ravi@Rediffmail.com")

    assert key("PO-7") == "purchase_order|po-7|5000.00|inr|rediffmail.com"
    assert key(None) == "purchase_order||5000.00|inr|ravi@rediffmail.com"


# ── The cleaner and the drafter (task 6670) ─────────────────────────────────

#: Three hosts that one old copy or both did not hold, and one new host.
STRANGERS = (*SAMPLE, "live.co.in")


async def _tallies(host: str) -> tuple[dict, dict]:
    """Four labelled mails of one person at the host."""
    res = MagicMock()
    res.fetchall.return_value = [
        SimpleNamespace(email=f"ann@{host}", label="marketing", n=4)]
    return await cleanup._label_tallies(
        SimpleNamespace(execute=AsyncMock(return_value=res)), "acc")


def _verdict(address: str, by_domain: dict) -> tuple[str, str] | None:
    row = SimpleNamespace(from_address={"email": address}, subject="Hi",
                          unsubscribe_link=None)
    return cleanup._decide(row, {}, {}, {}, by_domain)


@pytest.mark.parametrize("host", STRANGERS)
async def test_the_tally_keeps_no_domain_row_of_a_free_host(host) -> None:
    by_sender, by_domain = await _tallies(host)
    assert by_sender == {f"ann@{host}": {"Marketing": 4}}
    assert by_domain == {}


@pytest.mark.parametrize("host", STRANGERS)
def test_a_stranger_at_a_free_host_gets_no_category_of_another_person(host) -> None:
    """The second place: the tally has a row for the host all the same."""
    assert _verdict(f"Dana@{host.upper()}", {host: {"Marketing": 50}}) is None


async def test_a_company_domain_still_gives_its_category() -> None:
    _, by_domain = await _tallies("acme.co.uk")
    assert by_domain == {"acme.co.uk": {"Marketing": 4}}
    assert _verdict("Dana@Acme.co.uk", by_domain) == (
        "Marketing", "domain history (acme.co.uk)")


async def _learned_scope(monkeypatch, sender: str) -> tuple[str, str]:
    """The scope of the row that one DOMAIN memory of a sent reply writes."""
    res = MagicMock()
    res.fetchone.return_value = SimpleNamespace(
        draft_text="Dear Dana, thank you.", from_address={"email": sender},
        body_text="Hi", snippet="", user_id="")
    db = AsyncMock()
    db.execute.return_value = res
    monkeypatch.setattr(drafting, "_tenant_session", bind_db(db))
    monkeypatch.setattr(drafting, "_account_forms",
                        AsyncMock(return_value=drafting._NO_FORMS))
    monkeypatch.setattr(drafting, "_maybe_refresh_learned_style", AsyncMock())
    monkeypatch.setattr(drafting, "_llm_extract_reply_memories", AsyncMock(return_value=[
        {"content": "Offer the old price.", "kind": "FACT", "scope": "DOMAIN", "topic": ""}]))
    await drafting._learn_from_sent("acc", "t", "Hi Dana, the old price holds.")
    (binds,) = [c.args[1] for c in db.execute.await_args_list
                if "INSERT INTO email_learned_patterns" in str(c.args[0])]
    return binds["st"], binds["sv"]


@pytest.mark.parametrize("host", STRANGERS)
async def test_no_domain_memory_is_stored_for_a_free_host(monkeypatch, host) -> None:
    """The memory stays with the one person that it came from."""
    assert await _learned_scope(monkeypatch, f"Dana@{host.upper()}") == (
        "SENDER", f"dana@{host}")


async def test_a_company_domain_still_stores_its_memory(monkeypatch) -> None:
    assert await _learned_scope(monkeypatch, "Dana@Acme.co.uk") == (
        "DOMAIN", "acme.co.uk")


@pytest.mark.parametrize(("address", "domain"), [
    *((f"Dana@{host.upper()}", "") for host in STRANGERS),
    ("Dana@Acme.co.uk", "acme.co.uk"),
])
async def test_the_read_of_the_drafter_asks_for_no_free_host(address, domain) -> None:
    """``:domain <> ''`` guards the DOMAIN arm of the query, so an empty domain
    matches no stored row. The R8 test below shows it on real rows."""
    res = MagicMock()
    res.fetchall.return_value = []
    db = SimpleNamespace(execute=AsyncMock(return_value=res))
    await drafting._fetch_reply_memories(db, "acc", {"from": address})
    binds = db.execute.await_args.args[1]
    assert (binds["sender"], binds["domain"]) == (address.lower(), domain)


#: A name with a dot in it, such as `gmail.com`.
_HOST = re.compile(r"[a-z0-9-]+(?:\.[a-z0-9-]+)+")


def _own_hosts(source: str) -> set[str]:
    """The free hosts that a module holds as data: one string that is a host, or
    one string that names two or more, with ``\\.`` read as a dot.

    A docstring is not data, and a string can name one host in prose. Known
    limit: a grouped pattern such as ``(gmail|aol)\\.com`` names no whole host,
    so this fence does not see it."""
    tree = ast.parse(source)
    docstrings = {id(node.value) for node in ast.walk(tree) if isinstance(node, ast.Expr)}
    found: set[str] = set()
    for node in ast.walk(tree):
        if (isinstance(node, ast.Constant) and isinstance(node.value, str)
                and id(node) not in docstrings):
            # A dot of a pattern is a dot. Another escape, such as `\\b`, is a gap.
            words = re.sub(r"\\[a-z]", " ", node.value.lower().replace("\\.", "."))
            hosts = set(_HOST.findall(words)) & CONSUMER_DOMAINS
            if len(hosts) > 1 or words.strip(" @.^$%*,()") in CONSUMER_DOMAINS:
                found |= hosts
    return found


def test_the_readers_in_the_automation_hold_no_host_list() -> None:
    """R7 fence (tasks 6670 and 6903). The cleaner and the drafter had a copy of
    the list, and each copy went stale. To add a host, add it to
    ``CONSUMER_DOMAINS``. ``learning.py`` is out: its prompt names three hosts as
    examples for the model."""
    for module in (cleanup, drafting, reply_card):
        assert not _own_hosts(inspect.getsource(module)), module.__name__
        assert module.CONSUMER_DOMAINS is CONSUMER_DOMAINS
    # The name that `learning.py` reads for the sender pin.
    assert cleanup._SHARED_DOMAINS is CONSUMER_DOMAINS
    state, _ = learning._sender_pin_question(
        "News@Rediffmail.com", {"name": "Newsletter"}, [])
    assert state["sender"]["public_mail_domain"] is True


@pytest.mark.parametrize(("source", "hosts"), [
    ('X = {"gmail.com", "acme.co.uk"}', {"gmail.com"}),
    ('X = ("@gmail.com",)', {"gmail.com"}),
    ('X = "%@gmail.com"', {"gmail.com"}),
    ('X = "*@gmail.com,"', {"gmail.com"}),
    (r'X = r"(gmail\.com)"', {"gmail.com"}),
    ('X = "gmail.com aol.com me.com".split()', {"gmail.com", "aol.com", "me.com"}),
    ('X = "Gmail.com aol.com".split()', {"gmail.com", "aol.com"}),
    ('X = "gmail.com,aol.com,me.com".split(",")', {"gmail.com", "aol.com", "me.com"}),
    (r'X = r"gmail\.com|aol\.com"', {"gmail.com", "aol.com"}),
    (r'X = r"\bgmail\.com\b|\byahoo\.co\.uk$"', {"gmail.com", "yahoo.co.uk"}),
    (r'X = r"@gmail\.com$"', {"gmail.com"}),
    # Not a list: one host in prose, a docstring, and a longer name.
    ('X = "Each contact shares gmail.com."', set()),
    ('"""gmail.com and aol.com are free."""', set()),
    ('def f():\n    """gmail.com and aol.com are free."""', set()),
    ('X = "notgmail.com, gmail.com.example"', set()),
])
def test_the_fence_sees_a_list_in_each_form(source, hosts) -> None:
    assert _own_hosts(source) == hosts


# ── The stored rows (R8) ────────────────────────────────────────────────────


@_DB_GATE
async def test_r8_two_strangers_at_one_host_are_two_parties(w) -> None:  # noqa: F811
    for host in SAMPLE:
        # A company whose website is a free mail host names nobody.
        w.company(website=f"https://{host}")
        for name in ("ann", "bob"):
            w.mail(f"{name}@{host}", f"{name}-{w.tag}@{host}", w.me)
    w.company("client")
    w.mail("client", w.at("client"), w.me)
    await w.go()
    rows = w.rows()
    for host in SAMPLE:
        for name in ("ann", "bob"):
            assert rows[f"{name}@{host}"] == (None, f"{name}-{w.tag}@{host}", "none")
    # A company host still gives the domain, and its company.
    assert rows["client"][1:] == (f"client-{w.tag}.test", "domain")


@_DB_GATE
@pytest.mark.parametrize("host", SAMPLE)
async def test_r8_a_mailbox_at_the_host_keeps_its_customers(w, host) -> None:  # noqa: F811
    """Before, the host counted as the domain of the organization, so each
    customer there was internal."""
    w.me = f"mia-{w.tag}@{host}"
    w.aid = w.box(w.me)
    buyer, company = f"buyer-{w.tag}@{host}", w.company()
    w.contact(buyer, company)
    w.mail("known", buyer, w.me)
    w.mail("stranger", f"other-{w.tag}@{host}", w.me)
    w.mail("self", w.me, w.me)
    await w.go()
    assert w.rows() == {
        "known": (company, buyer, "contact"),
        "stranger": (None, f"other-{w.tag}@{host}", "none"),
        "self": (None, None, "internal"),
    }


@_DB_GATE
async def test_r8_a_free_host_in_the_org_domains_makes_nobody_internal(w) -> None:  # noqa: F811
    """A member can save ``yahoo.in`` as a domain of the organization."""
    h.seed(w.p, "INSERT INTO email_assistant_settings (account_id, org_domains, "
           "organization_id) VALUES (CAST(:a AS uuid), CAST(:d AS text[]), CAST(:o AS uuid))",
           a=w.aid, d=["yahoo.in", f"extra-{w.tag}.test"], o=w.org)
    w.mail("free", f"ann-{w.tag}@yahoo.in", w.me)
    w.mail("ours", w.at("extra"), w.me)
    await w.go()
    assert w.rows() == {"free": (None, f"ann-{w.tag}@yahoo.in", "none"),
                        "ours": (None, None, "internal")}


@_DB_GATE
async def test_r8_the_rows_of_before_change_in_place(w) -> None:  # noqa: F811
    """The state that the shorter list left: a company at the host, an edge for
    the mail, and a thread keyed by the domain. One sweep and one pass repair
    it. No thread gets a second row, and a second run changes nothing."""
    company = w.company(website="https://rediffmail.com")
    buyer = f"buyer-{w.tag}@rediffmail.com"
    mail = w.mail("t", buyer, w.me)
    await w.go()
    h.seed(w.p, "UPDATE email_thread_counterparts SET counterpart_key = 'rediffmail.com', "
           "outcome = 'domain', counterpart_company_id = CAST(:c AS uuid) "
           "WHERE account_id = CAST(:a AS uuid)", c=company, a=w.aid)
    h.seed(w.p, "INSERT INTO kb_links (organization_id, source_kind, source_id, relation, "
           "target_kind, target_id, provenance, confidence, created_by) VALUES "
           "(CAST(:o AS uuid), 'email', :s, 'domain_company', 'company', :t, 'EXTRACTED', "
           "1.0, :by)", o=w.org, s=mail, t=company, by=graph.RESOLVER)
    assert w.rows() == {"t": (company, "rediffmail.com", "domain")}
    before = h.rows(w.p, "SELECT id FROM email_thread_counterparts WHERE account_id = "
                    "CAST(:a AS uuid)", a=w.aid)

    # Before the sweep of the night the thread is right already.
    await w.go(sweep=False)
    assert w.rows() == {"t": (None, buyer, "none")}
    swept = await w.run(lambda db: graph.sweep_org(db, w.org))
    assert swept.deleted["domain_company"] == 1
    assert not h.rows(w.p, "SELECT 1 FROM kb_links WHERE source_id = :s "
                      "AND relation = 'domain_company'", s=mail)
    assert (await w.go()).changes == 0
    assert h.rows(w.p, "SELECT id FROM email_thread_counterparts WHERE account_id = "
                  "CAST(:a AS uuid)", a=w.aid) == before


@_DB_GATE
async def test_r8_the_company_rule_of_the_search_gives_no_free_host(w) -> None:  # noqa: F811
    for host in SAMPLE:
        w.company(website=f"http://www.{host}/shop")
    real = w.company("real")
    got = await w.run(lambda db: _hosts(db, w.org))
    assert (real, f"real-{w.tag}.test") in got
    assert not {k for _, k in got} & CONSUMER_DOMAINS


@_DB_GATE
async def test_r8_a_stored_domain_memory_of_a_free_host_reaches_no_draft(w) -> None:  # noqa: F811
    """The rows of before stay. The read leaves out the DOMAIN row of the free
    host. A SENDER row there and the DOMAIN row of a company still reach."""
    for scope, value, note in (
        ("DOMAIN", "rediffmail.com", "OF-ANOTHER-PERSON"),
        ("SENDER", "ann@rediffmail.com", "OF-ANN"),
        ("DOMAIN", "acme.co.uk", "OF-ACME"),
    ):
        h.seed(w.p, "INSERT INTO email_learned_patterns (account_id, pattern, kind, "
               "scope_type, scope_value, organization_id) VALUES (CAST(:a AS uuid), :n, "
               "'FACT', :s, :v, CAST(:o AS uuid))",
               a=w.aid, n=note, s=scope, v=value, o=w.org)

    async def read(address: str) -> str:
        return await w.run(lambda db: drafting._fetch_reply_memories(
            db, w.aid, {"from": address, "subject": "Hi", "body": ""}))

    assert await read("Dana@Rediffmail.com") == ""
    assert await read("ann@rediffmail.com") == "- [FACT/SENDER] OF-ANN"
    assert await read("Dana@Acme.co.uk") == "- [FACT/DOMAIN] OF-ACME"
    assert h.rows(w.p, "SELECT count(*) AS n FROM email_learned_patterns "
                  "WHERE account_id = CAST(:a AS uuid)", a=w.aid)[0].n == 3


@_DB_GATE
async def test_r8_the_real_tally_gives_a_stranger_nothing(w) -> None:  # noqa: F811
    for host in ("rediffmail.com", f"client-{w.tag}.test"):
        for _ in range(4):
            mid = w.mail(None, f"Ann@{host}", w.me)
            h.seed(w.p, "UPDATE email_messages SET categories = ARRAY['Marketing'] "
                   "WHERE id = CAST(:m AS uuid)", m=mid)
    by_sender, by_domain = await w.run(lambda db: cleanup._label_tallies(db, w.aid))
    assert by_sender["ann@rediffmail.com"] == {"Marketing": 4}
    assert by_domain == {f"client-{w.tag}.test": {"Marketing": 4}}
    assert _verdict("dana@rediffmail.com", by_domain) is None


async def _hosts(db, org: str) -> set[tuple[str, str]]:
    rows = await db.execute(text(
        f"SELECT o.t AS company, o.k AS host FROM ({graph.ONE_COMPANY_HOSTS_SQL}) AS o"),
        {"org": org})
    return {(r.company, r.host) for r in rows.fetchall()}
