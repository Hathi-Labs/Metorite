"""The graph of pointers: its relations, its sweep, its read and its removal.

Spec: ``project-docs/specs/knowledge_graph.md`` §3.2 (the table), §4.1 (the
relations), §4.2 (provenance), §4.3 (the evidence rule), §4.4 (removal) and
the KG-4 row of §9. Migration ``kb_links_graph_edges`` (found by content,
R1) widens ``kb_links``.

**Two forms of one table.** A page row has a ``page_id``. Its one writer is
``routes/knowledge/backlinks.sync_page_links``, and the graph reads it as
``links_to``. A graph row has ``page_id`` NULL, a source, a relation, a
provenance and a confidence. Its one writer is :func:`_write_edges` here.
The page reads key on ``page_id``, so a graph row never reaches them.

**The relations are a closed code list.** :data:`RELATIONS` of
``acb_common.edge_vocabulary`` (CI-R1a) holds each relation that a writer of
today writes, with the node kinds and the edge codes of find. The database
holds no CHECK on ``relation``, so a later slice adds its relation there and
needs no migration. ``tests/unit/test_kg_links_writer.py`` pins the list to the
table of §4.1.

**The sweep (KG-4).** :func:`sweep_org` writes the structural edges of one
org from stored ids, with no model. Each statement is
``INSERT ... SELECT ... ON CONFLICT DO NOTHING`` on the partial unique index
``kb_links_graph_key``. So a second sweep writes 0 rows, and a removed row
keeps its key, so no sweep writes that edge again (§4.4). The sweep reads
ids and writes ids. It never builds a name or a snippet (§6).

**The identifier forms (KG-5).** :data:`RESOLVE_FORMS` match one exact
identifier, with no model: an email address or a WhatsApp phone to a person
or a contact (``participant``), a sender domain to a CRM company
(``domain_company``), and an address of ``meeting.attendees`` to a person
(``attendee``). One candidate gives EXTRACTED at 1.0. Two or more give one
AMBIGUOUS row for each candidate, at 1/n (§4.2). The candidates are directory
fields only, never a private field of ``people``. A company domain is the
host of its website. A free-mail domain of ``CONSUMER_DOMAINS``, a host of
:data:`SITE_HOSTS` and a host that two companies share map to no company.
The sweep makes no entity and writes no alias for a company (KG-31b). An
entity that only an org mail made would tell a member who cannot read that
mail that the mail exists. The ``domain_company`` edge holds the match.

**The exact keys grow (KG-21).** Behind ``GRAPH_KEYS_ORGS``, the phone
form reads each phone in E.164 form (:data:`KEY_FORMS`). A national number
takes the calling code of the org's own WhatsApp numbers, and a key that
:data:`SHARED_KEY_MIN` records or more hold links nothing. With the org off
the list, the sweep runs :data:`SWEEP_FORMS` as it did before KG-21. On the
same list, a GSTIN of a Books customer meets the GSTIN of the certified tax
id field of a CRM company (:func:`tax_id_keys`, :func:`company_tax_keys`).
That match runs in the pass of KG-20, because only that pass holds the keys
of a Books customer.

**The Studio records (WS-STU BRAIN-7).** Behind ``GRAPH_STUDIO_ORGS``
(:func:`studio_allowed`), :data:`STUDIO_FORMS` write ``studio_relation``: a
relation field of a Studio record to the core record that it names. The rows
hold the two ids only. ``gateway/studio/graph_records.py`` opens a node as the
member, and ``visibility.shown_links`` keeps the link only while the record,
as the member reads it, still names the other end.

**Identifier rows follow the data.** An identifier row carries ``created_by``
:data:`RESOLVER`. Each sweep sets its provenance and confidence to the match
of today and deletes it when the match is gone (:func:`_reconcile`). A
removed row (§4.4), a structural row and a page row never change.

**When it runs.** The job kind :data:`SWEEP_KIND` runs on the shared job
queue. :func:`seed` is a ``worker.seed_hooks`` hook. It enqueues one job for
each org and UTC night, from :data:`SWEEP_HOUR_UTC`, only for an org that
``GRAPH_SWEEP_ORGS`` names. The worker needs ``JOB_QUEUE`` on too. The
sweep starts no loop of its own and adds no unbound database read.

**The read and the removal.** :func:`read_edges` answers the edges of one
record, in both directions, as ids only. The caller opens each end through
its app as the member (§6, KG-6). :func:`remove_edge` sets ``removed_at`` on
a graph row for a holder of ``knowledge:manage``.

**The review (KG-23a).** :func:`review_page` reads the candidate sets of the
org, one page of sources at a time, as ids. A set is the candidates of one
identifier (:func:`row_keys`). :func:`confirm_edge` keeps one candidate at EXTRACTED 1.0 with
the manager's address in ``created_by``, so the sweep owns it no more, and
removes the others of its set. :func:`unconfirm_edge` and :func:`restore_edge`
undo. ``routes/knowledge/graph_review.py`` opens each end as the member
first, behind ``GRAPH_REVIEW_ORGS`` (:func:`review_allowed`).

**The name match (KG-22a, KG-V1).** Behind ``GRAPH_NAME_MATCH_ORGS``
(:func:`name_match_allowed`), :func:`sweep_job` runs :func:`score_names`
after :func:`sweep_org`, in the same session. It reads each AMBIGUOUS set of
an email ``participant`` row: the candidates of one address of one mail,
from the tables. ``kb_entities/probable.py`` scores the set with fixed
weights and no model. The pick row stays AMBIGUOUS, and only its
``confidence`` takes the score. :func:`is_probable` derives a pick, so no
column holds a reason (§13.5). Search drops each AMBIGUOUS row, so it shows
no pick. Each sweep sets the row back to 1/n first, so the scorer writes
the pick again each night, and with the flag off the next sweep clears it.

**The neighbour read of search (CI-R1b).** :func:`neighbour_edges` reads the
edges of the hits of ``GET /search/company`` in one statement, in its own
tenant session, so ``gateway/retrieval/`` holds no SQL. It drops each
AMBIGUOUS edge, each removed edge and each INFERRED edge below
:data:`INFERRED_FLOOR` (§4.2, §4.4). It answers ids only and checks no
visibility. :func:`search_allowed` is the one reader of ``GRAPH_SEARCH_ORGS``.

**The counterpart of a mail thread (WS-MIQ MIQ-9a).** :data:`THREAD_COUNTERPARTS_SQL`
answers the outside party of each thread of ONE mailbox and the CRM company
that the edges give it (``mail_intelligence.md`` §6.2). It reads ids and one
key, writes nothing, and makes no entity (KG-31b). Its one caller is
``routes/email/automation/thread_counterparts.py``.

**The tenant comes from the session (R5, R11).** The sweep runs in the
tenant session of the job, and each statement also names the org. A read
and a removal take the org from ``user.organization_id`` beside row level
security, never from request input.
"""

from __future__ import annotations

import functools
import re
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from acb_auth import UserContext
from acb_common import get_logger, get_settings
from acb_common.edge_vocabulary import (
    APP_KINDS,
    EXTRACTED_CONFIDENCE,
    NODE_KINDS,
    PROVENANCES,
    RELATIONS,
    Relation,
)
from acb_common.studio_fields import (
    CORE_BARE_TARGETS,
    CORE_RELATION_TARGETS,
    CORE_TARGET_ALIASES,
    core_record_kind,
)
from sqlalchemy import text

from gateway.db import current_tenant, tenant_session
from gateway.jobs import queue, worker
from gateway.kb_entities import probable
from gateway.routes.email.automation.identity import recipient_lists_sql
from gateway.routes.email.mailbox_identity import CONSUMER_DOMAINS
from gateway.routes.knowledge import core

_log = get_logger("gateway.kb_entities.graph")

# ── The vocabulary ──────────────────────────────────────────────────────────

#: The ``created_by`` of a row that the sweep writes.
SYSTEM = "system"


# ── The sweep: one form for each edge it writes ─────────────────────────────

#: A UUID in its text form. The origin of a task holds the email id as text.
_UUID_RE = "^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"


@dataclass(frozen=True)
class EdgeForm:
    """One statement of the sweep. ``select`` answers the columns ``s`` and
    ``t``, the ids of the two ends, and names ``:org`` in its own WHERE.

    An ``identifier`` form (KG-5) also answers ``n``: the number of
    candidates of the identifier that gave the row. Its rows carry
    ``created_by`` :data:`RESOLVER`, and each sweep sets them to the match of
    today (:func:`_reconcile`). A structural row never changes.

    An ``ambiguous`` form keeps the lowest ``n`` of each pair of ends.
    ``n`` = 1 gives EXTRACTED at 1.0, and more gives AMBIGUOUS at 1/n
    (§4.2). A form that is not ``ambiguous`` writes EXTRACTED only.

    A ``calling`` form (KG-21) also binds ``:cc`` and ``:nsn``, the default
    calling code of the org (:func:`_calling_params`).

    An ``ambiguous`` form of KG-5 or KG-21 also names its ``identifiers``
    (rows ``s`` and ``k``) and its ``candidates`` (rows ``tk``, ``t`` and
    ``k``), and ``shared_min`` when it has one. The review of KG-23a reads
    them again to find which identifier joined a row (:func:`row_keys`). A
    form of KG-20 names none: its count is for each source."""

    relation: str
    source_kind: str
    target_kind: str
    select: str
    ambiguous: bool = False
    identifier: bool = False
    calling: bool = False
    identifiers: str = ""
    candidates: str = ""
    shared_min: int | None = None


#: The ids of `meeting.attendee_ids` that are a row of `people` in the org.
#: The column has no foreign key, so each id is checked (§4.1).
_ATTENDEE_IDS = (
    "SELECT m.id::text AS s, p.id::text AS t FROM meeting m "
    "CROSS JOIN LATERAL unnest(m.attendee_ids) AS a(pid) "
    "JOIN people p ON p.id = a.pid AND p.organization_id = m.organization_id "
    "WHERE m.organization_id = CAST(:org AS uuid)"
)

#: The message ``m`` belongs to a MEMBER number. WS-WB WB-1a
#: (``whatsapp_bots.md`` §6.2): an org number has no member owner, and its
#: threads reach a member only through the team grant of the route. So no
#: graph edge reads its messages. ``_ORG_NUMBERS_SQL`` keeps every number,
#: because an org number still names the org's calling code. Always on, with
#: no flag. Fence: tests/unit/test_wa_event_pipeline_r8.py.
_MEMBER_NUMBER_MESSAGE = (
    "m.account_id IN (SELECT wa.id FROM wa_accounts wa "
    "WHERE wa.owner_kind = 'member')"
)

#: Each structural edge of KG-4, from a stored id (§4.1). The source end of
#: each form holds the id, or the CRM app holds both ends (§4.3).
STRUCTURAL_FORMS: tuple[EdgeForm, ...] = (
    EdgeForm("deal_contact", "deal", "contact",
             "SELECT dc.deal_id::text AS s, dc.contact_id::text AS t "
             "FROM crm_deal_contacts dc "
             "WHERE dc.organization_id = CAST(:org AS uuid)"),
    EdgeForm("deal_company", "deal", "company",
             "SELECT d.id::text AS s, d.company_id::text AS t FROM crm_deals d "
             "WHERE d.organization_id = CAST(:org AS uuid) AND d.company_id IS NOT NULL"),
    EdgeForm("contact_company", "contact", "company",
             "SELECT c.id::text AS s, c.company_id::text AS t FROM crm_contacts c "
             "WHERE c.organization_id = CAST(:org AS uuid) AND c.company_id IS NOT NULL"),
    # One activity names up to three records. Each pair gets one edge, in the
    # order deal, contact, company, so a pair never gets two directions.
    EdgeForm("activity_on", "deal", "contact",
             "SELECT a.deal_id::text AS s, a.contact_id::text AS t FROM crm_activities a "
             "WHERE a.organization_id = CAST(:org AS uuid) "
             "AND a.deal_id IS NOT NULL AND a.contact_id IS NOT NULL"),
    EdgeForm("activity_on", "deal", "company",
             "SELECT a.deal_id::text AS s, a.company_id::text AS t FROM crm_activities a "
             "WHERE a.organization_id = CAST(:org AS uuid) "
             "AND a.deal_id IS NOT NULL AND a.company_id IS NOT NULL"),
    EdgeForm("activity_on", "contact", "company",
             "SELECT a.contact_id::text AS s, a.company_id::text AS t FROM crm_activities a "
             "WHERE a.organization_id = CAST(:org AS uuid) "
             "AND a.contact_id IS NOT NULL AND a.company_id IS NOT NULL"),
    # Email capture writes the id of the email row in `origin.email_id`.
    EdgeForm("origin", "task", "email",
             "SELECT t.id::text AS s, t.origin->>'email_id' AS t FROM pm_tasks t "
             "WHERE t.organization_id = CAST(:org AS uuid) AND t.origin IS NOT NULL "
             "AND t.origin->>'kind' = 'email' "
             f"AND t.origin->>'email_id' ~ '{_UUID_RE}'"),
    # WhatsApp capture writes the chat id and the provider's message id, and
    # no row id. So the form finds the one message of that chat by both.
    EdgeForm("origin", "task", "whatsapp",
             "SELECT t.id::text AS s, m.id::text AS t FROM pm_tasks t "
             "JOIN wa_messages m ON m.organization_id = t.organization_id "
             "AND m.chat_id::text = t.origin->>'chat_id' "
             "AND m.wa_message_id = t.origin->>'wa_message_id' "
             "WHERE t.organization_id = CAST(:org AS uuid) AND t.origin IS NOT NULL "
             "AND t.origin->>'kind' = 'whatsapp' "
             f"AND {_MEMBER_NUMBER_MESSAGE}"),
    EdgeForm("task_link", "task", "task",
             "SELECT l.source_task_id::text AS s, l.target_task_id::text AS t "
             "FROM pm_task_links l WHERE l.organization_id = CAST(:org AS uuid)"),
    EdgeForm("attendee", "meeting", "person", _ATTENDEE_IDS),
)

# ── The KG-5 forms: one exact identifier to its records ─────────────────────
#
# An identifier is an email address, a phone or a domain (§4.2). Each form
# joins the record that holds the identifier to the records that hold the
# same one, and to nothing else. So no third record joins the two ends
# (§4.3). Each form counts the candidates of each identifier in the org, and
# two or more give AMBIGUOUS rows, never a guess. A form reads no private
# field of `people`: `phone`, `personal_email`, `birthday` and
# `emergency_contact` are the private tier (`routes/tasks/people.py`
# PRIVATE_FIELDS). `people.email` is a directory field.

#: The ``created_by`` of a row that an identifier form writes. Only these
#: rows change after they are written (:func:`_reconcile`).
RESOLVER = "system:identifier"


#: An address in its match form: trimmed and in lower case, never casefolded
#: (PZ-5, as ``resolver.resolve_person`` and the email app compare it).
def _address_key(expr: str) -> str:
    return f"lower(btrim({expr}))"


#: The domain of an address, after its last ``@`` (``identity._domain_of``).
def _domain_of_sql(expr: str) -> str:
    return f"substring({_address_key(expr)} from '@([^@]+)$')"


#: A phone in its match form: its digits only. A WhatsApp ``wa_id`` is the
#: digits of the international number, so ``+91 98765 43210`` matches it.
def _phone_key(expr: str) -> str:
    return f"regexp_replace(coalesce({expr}, ''), '[^0-9]', '', 'g')"


#: The E.164 bounds of ``routes/email/transport/contacts._normalize_phone``.
#: A shorter run is an extension, and a longer run is no phone.
_PHONE_OK = "BETWEEN 8 AND 15"

#: Hosts that many companies share for a profile, a page or a site, and
#: hosts that send mail for many orgs. A website there names no company. A
#: host under one of them is left out too. The list is a floor, not a proof:
#: a member removes a wrong edge with ``knowledge:manage`` (§4.4).
SITE_HOSTS: frozenset[str] = frozenset({
    # Profiles and site builders.
    "linkedin.com", "facebook.com", "instagram.com", "twitter.com", "x.com",
    "youtube.com", "sites.google.com", "wixsite.com", "business.site",
    "github.io", "wordpress.com", "medium.com", "linktr.ee", "behance.net",
    "dribbble.com", "pinterest.com", "tiktok.com", "quora.com",
    "vercel.app", "netlify.app", "herokuapp.com",
    # Platforms and tools that send mail for many orgs.
    "github.com", "gitlab.com", "bitbucket.org", "google.com", "goo.gl",
    "docs.google.com", "drive.google.com", "play.google.com", "notion.so",
    "slack.com", "zoom.us", "calendly.com", "apple.com", "microsoft.com",
    "office.com", "live.com", "outlook.com", "amazon.com", "amazonaws.com",
    "cloudfront.net",
    # Directories, job boards and marketplaces.
    "crunchbase.com", "glassdoor.com", "indeed.com", "naukri.com",
    "justdial.com", "indiamart.com", "tradeindia.com",
    # Messengers and short links.
    "whatsapp.com", "t.me", "telegram.me", "wa.me", "bit.ly", "tinyurl.com",
})


def _host_list(hosts: frozenset[str]) -> str:
    """*hosts* as a SQL list. Each one is a plain host, checked here."""
    for d in hosts:
        if not re.fullmatch(r"[a-z0-9.-]+", d):
            raise ValueError(f"not a plain host: {d!r}")
    return ", ".join(f"'{d}'" for d in sorted(hosts))


#: ``CONSUMER_DOMAINS`` as a SQL list. Imported, never copied (§4.2).
_CONSUMER_SQL = _host_list(CONSUMER_DOMAINS)
_SITE_SQL = _host_list(SITE_HOSTS)

#: The host of a CRM company website: lower case first, then no scheme, no
#: ``www.``, no port and no path.
_WEBSITE_HOST = (
    "regexp_replace(regexp_replace(lower(btrim(co.website)), "
    "'^[a-z][a-z0-9+.-]*://', ''), '^www[.]|[/:?#].*$', '', 'g')"
)

#: The addresses that an email row holds: its sender, and To, Cc and Bcc
#: through the one recipient seam of the email app.
_EMAIL_ADDRESSES = (
    "SELECT m.id::text AS s, " + _address_key("m.from_address->>'email'") + " AS k "
    "FROM email_messages m WHERE m.organization_id = CAST(:org AS uuid) "
    "AND jsonb_typeof(m.from_address) = 'object' "
    "UNION SELECT m.id::text, " + _address_key("r.v->>'email'") + " "
    "FROM email_messages m CROSS JOIN LATERAL jsonb_array_elements("
    + recipient_lists_sql("m") + ") AS r(v) "
    "WHERE m.organization_id = CAST(:org AS uuid) AND jsonb_typeof(r.v) = 'object'"
)

#: The address candidates of the org: people and CRM contacts. A person and
#: a contact with one address are two candidates.
_ADDRESS_CANDIDATES = (
    "SELECT 'person' AS tk, p.id::text AS t, " + _address_key("p.email") + " AS k "
    "FROM people p WHERE p.organization_id = CAST(:org AS uuid) AND p.email LIKE '%_@_%' "
    "UNION SELECT 'contact', c.id::text, " + _address_key("c.email") + " "
    "FROM crm_contacts c WHERE c.organization_id = CAST(:org AS uuid) "
    "AND c.email LIKE '%_@_%'"
)

#: The phone candidates of the org: CRM contacts by phone and by mobile. One
#: contact with both numbers is one candidate. ``people.phone`` is private,
#: so it is never a candidate.
_PHONE_CANDIDATES = (
    "SELECT x.tk, x.t, x.k FROM ("
    "SELECT 'contact' AS tk, c.id::text AS t, " + _phone_key("c.phone") + " AS k "
    "FROM crm_contacts c WHERE c.organization_id = CAST(:org AS uuid) "
    "UNION SELECT 'contact', c.id::text, " + _phone_key("c.mobile") + " "
    "FROM crm_contacts c WHERE c.organization_id = CAST(:org AS uuid)"
    f") AS x WHERE length(x.k) {_PHONE_OK}"
)

#: The sender phone of each WhatsApp message.
_WHATSAPP_PHONES = (
    "SELECT m.id::text AS s, " + _phone_key("m.sender->>'wa_id'") + " AS k "
    "FROM wa_messages m WHERE m.organization_id = CAST(:org AS uuid) "
    "AND jsonb_typeof(m.sender) = 'object' "
    f"AND {_MEMBER_NUMBER_MESSAGE}"
)

#: The attendee addresses of each meeting (``meeting.attendees``, migration 99).
_MEETING_ADDRESSES = (
    "SELECT m.id::text AS s, " + _address_key("a.v->>'email'") + " AS k "
    "FROM meeting m CROSS JOIN LATERAL jsonb_array_elements("
    "CASE WHEN jsonb_typeof(m.attendees) = 'array' THEN m.attendees "
    "ELSE '[]'::jsonb END) AS a(v) "
    "WHERE m.organization_id = CAST(:org AS uuid) AND jsonb_typeof(a.v) = 'object'"
)

#: The sender domain of each email, never a free-mail domain (§4.2).
_SENDER_DOMAINS = (
    "SELECT x.s, x.k FROM (SELECT m.id::text AS s, "
    + _domain_of_sql("m.from_address->>'email'") + " AS k "
    "FROM email_messages m WHERE m.organization_id = CAST(:org AS uuid) "
    "AND jsonb_typeof(m.from_address) = 'object') AS x "
    f"WHERE x.k LIKE '%_._%' AND x.k NOT IN ({_CONSUMER_SQL})"
)

#: The website host of each CRM company of the org. Never a free-mail
#: domain, and never a host of :data:`SITE_HOSTS` or under one.
_COMPANY_HOSTS = (
    "SELECT h.t, h.k FROM (SELECT co.id::text AS t, " + _WEBSITE_HOST + " AS k "
    "FROM crm_companies co WHERE co.organization_id = CAST(:org AS uuid) "
    "AND co.website IS NOT NULL) AS h "
    f"WHERE h.k LIKE '%_._%' AND h.k NOT IN ({_CONSUMER_SQL}) "
    f"AND h.k NOT IN ({_SITE_SQL}) AND NOT EXISTS (SELECT 1 FROM "
    f"unnest(ARRAY[{_SITE_SQL}]) AS sh(v) WHERE h.k LIKE '%.' || sh.v)"
)

#: Each host that exactly one company of the org holds. A host that two
#: companies share names no company, so it gives no edge.
_ONE_COMPANY_HOSTS = (
    f"SELECT min(c.t) AS t, c.k FROM ({_COMPANY_HOSTS}) AS c "
    "GROUP BY c.k HAVING count(DISTINCT c.t) = 1"
)

#: The web domain of a CRM company, by the rule of KG-5 (§4.1): the host of
#: its website, never a free-mail host of ``CONSUMER_DOMAINS``, never a host of
#: :data:`SITE_HOSTS` or under one, and never a host that two companies of the
#: org share. Rows ``t`` (the company id as text) and ``k`` (the host). It
#: binds ``:org``. The related step of the company search reads the rule here
#: (FIND-3, ``find_engine.md`` §3.1 rung 4), so the rule has one copy.
ONE_COMPANY_HOSTS_SQL = _ONE_COMPANY_HOSTS

#: Each host that two companies of the org or more hold.
_SHARED_HOSTS = (
    f"SELECT c.k FROM ({_COMPANY_HOSTS}) AS c GROUP BY c.k HAVING count(DISTINCT c.t) > 1"
)


def _resolve_select(identifiers: str, candidates: str, target_kind: str,
                    shared_min: int | None = None) -> str:
    """The rows ``s``, ``t`` and ``n`` of one identifier form.

    *identifiers* answers ``s`` (the record that holds the identifier) and
    ``k`` (the identifier). *candidates* answers ``tk``, ``t`` and ``k``.
    ``n`` counts the candidates of ``k`` across every target kind, and the
    form keeps the rows of *target_kind*. Both are code constants.

    With *shared_min* (KG-21), a key that *shared_min* candidates or more
    hold gives no row at all, not even an AMBIGUOUS row.
    """
    shared = "" if shared_min is None else f" AND c.n < {int(shared_min)}"
    return (
        f"WITH ids AS ({identifiers}), cand AS ({candidates}), "
        "counted AS (SELECT c.tk, c.t, c.k, count(*) OVER (PARTITION BY c.k) AS n "
        "FROM cand c WHERE c.k <> '') "
        "SELECT i.s AS s, c.t AS t, c.n AS n FROM ids i "
        f"JOIN counted c ON c.k = i.k WHERE c.tk = '{target_kind}'{shared}"
    )


#: The address candidates of a meeting: people only.
_PERSON_ADDRESSES = (
    "SELECT 'person' AS tk, p.id::text AS t, " + _address_key("p.email")
    + " AS k FROM people p WHERE p.organization_id = CAST(:org AS uuid) "
    "AND p.email LIKE '%_@_%'"
)

#: The address half of `attendee`, with the id half at ``n`` = 1. So a person
#: that `attendee_ids` names stays EXTRACTED, and its row is never stale.
_ATTENDEE_SELECT = (
    "SELECT r.s AS s, r.t AS t, r.n AS n FROM ("
    + _resolve_select(_MEETING_ADDRESSES, _PERSON_ADDRESSES, "person")
    + ") AS r UNION ALL SELECT i.s, i.t, 1 FROM (" + _ATTENDEE_IDS + ") AS i"
)

#: Each KG-5 form (§4.1). The source end holds the identifier (§4.3).
RESOLVE_FORMS: tuple[EdgeForm, ...] = (
    EdgeForm("participant", "email", "person",
             _resolve_select(_EMAIL_ADDRESSES, _ADDRESS_CANDIDATES, "person"),
             ambiguous=True, identifier=True,
             identifiers=_EMAIL_ADDRESSES, candidates=_ADDRESS_CANDIDATES),
    EdgeForm("participant", "email", "contact",
             _resolve_select(_EMAIL_ADDRESSES, _ADDRESS_CANDIDATES, "contact"),
             ambiguous=True, identifier=True,
             identifiers=_EMAIL_ADDRESSES, candidates=_ADDRESS_CANDIDATES),
    _PHONE_FORM := EdgeForm("participant", "whatsapp", "contact",
                            _resolve_select(_WHATSAPP_PHONES, _PHONE_CANDIDATES, "contact"),
                            ambiguous=True, identifier=True,
                            identifiers=_WHATSAPP_PHONES, candidates=_PHONE_CANDIDATES),
    # A shared host gives no row at all, so this form is never AMBIGUOUS.
    EdgeForm("domain_company", "email", "company",
             f"SELECT d.s AS s, o.t AS t, 1 AS n FROM ({_SENDER_DOMAINS}) AS d "
             f"JOIN ({_ONE_COMPANY_HOSTS}) AS o ON o.k = d.k",
             identifier=True),
    # It runs after the id half of KG-4, so a person that `attendee_ids`
    # names keeps its structural row.
    EdgeForm("attendee", "meeting", "person", _ATTENDEE_SELECT,
             ambiguous=True, identifier=True,
             identifiers=_MEETING_ADDRESSES, candidates=_PERSON_ADDRESSES),
)

#: Every form of the sweep, in order: the stored ids first, then KG-5.
SWEEP_FORMS: tuple[EdgeForm, ...] = STRUCTURAL_FORMS + RESOLVE_FORMS

# ── The KG-21 keys: a phone in E.164 form, behind GRAPH_KEYS_ORGS ───────────
#
# KG-5 matches a phone by its digits only, so the national number
# `098765 43210` never meets the WhatsApp id `919876543210`. KG-21 writes
# each phone of a candidate in E.164 digits first. It never guesses for one
# number, and it calls no model (D128). With the org off `GRAPH_KEYS_ORGS`,
# the sweep runs the KG-5 phone form, so its output is the same as before.

#: The calling codes of one and of two digits (ITU-T E.164). Each other
#: code has three digits. The plan is prefix-free, so the first digits of an
#: international number name exactly one code.
_CODES_ONE = frozenset({"1", "7"})
_CODES_TWO = frozenset({
    "20", "27", "30", "31", "32", "33", "34", "36", "39", "40", "41", "43", "44",
    "45", "46", "47", "48", "49", "51", "52", "53", "54", "55", "56", "57", "58",
    "60", "61", "62", "63", "64", "65", "66", "81", "82", "84", "86", "90", "91",
    "92", "93", "94", "95", "98",
})

#: The national length when the org has no default. Such a number then
#: gives only its digits as written, the KG-5 key (:func:`e164_keys`).
NATIONAL_DIGITS = 10

#: A phone key that this many candidate records of the org or more hold
#: links NOTHING, not even AMBIGUOUS rows. Two to four records on one number
#: is a household, a small office or a contact that an import made twice,
#: and a member can review that many AMBIGUOUS rows. Five or more is a
#: switchboard or a test number, and it must never join unrelated companies.
SHARED_KEY_MIN = 5


def calling_code(digits: str) -> str | None:
    """The calling code of an international number in digits, or None for
    a run that is no international number."""
    if not digits.isdigit() or not 8 <= len(digits) <= 15 or digits[0] == "0":
        return None
    if digits[0] in _CODES_ONE:
        return digits[0]
    if digits[:2] in _CODES_TWO:
        return digits[:2]
    return digits[:3]


@dataclass(frozen=True)
class DefaultCode:
    """The default calling code of an org, and the length of a national
    number under it."""

    code: str
    national: int


#: The leading white space that both twins trim: the six ASCII spaces only.
#: Python and Postgres read this class the same way. A non-breaking space
#: stays, in both.
_LEAD_SPACE = r"^[ \t\n\r\f\v]+"


def _trimmed(raw: str | None) -> str:
    """*raw* with no leading :data:`_LEAD_SPACE`, as :func:`_e164_keys_sql`
    trims it."""
    return re.sub(_LEAD_SPACE, "", str(raw or ""))


def _digits(raw: str) -> str:
    """The ASCII digits of *raw*, as :func:`_phone_key` keeps them."""
    return re.sub(r"[^0-9]", "", raw)


def default_code(numbers: list[str]) -> DefaultCode | None:
    """The default calling code of an org, from its own WhatsApp numbers.

    The source is ``wa_accounts.phone_number``, the number of each WhatsApp
    account of the org. No org setting holds a country, and these numbers
    are data that the org owns. The field is free text, so only a number
    that starts with ``+`` or ``00`` counts. An empty value is skipped: a
    pairing row of the bridge holds ``''`` until the pairing ends. Any other
    value with no ``+`` or ``00`` gives no default (fail closed). Each number
    must give the same code and the same national length, or there is no
    default. No number gives no default too.
    """
    found: set[tuple[str, int]] = set()
    for raw in numbers:
        text_ = _trimmed(raw).rstrip()
        if not text_:
            continue
        if text_.startswith("+"):
            digits = _digits(text_)
        elif text_.startswith("00"):
            digits = _digits(text_)[2:]
        else:
            return None
        code = calling_code(digits)
        if code is None:
            return None
        found.add((code, len(digits) - len(code)))
    if len(found) != 1:
        return None
    ((code, national),) = found
    return DefaultCode(code, national)


def e164_keys(raw: str | None, default: DefaultCode | None) -> frozenset[str]:
    """The E.164 keys of one phone. The Python twin of
    :func:`_e164_keys_sql`, so a test pins the rule with no database.

    A number with ``+`` or ``00`` gives its digits. A number with a trunk
    ``0`` takes the default code, and with no default it gives no key.

    A number of the national length with no ``+`` and no ``0`` is read two
    ways, and gives both keys. One is the digits as written, the KG-5 key,
    so ``65 9123 4567`` still meets the Singapore sender ``6591234567``. The
    other is the default code and the digits. The match counts candidates
    for each key, so a sender that two contacts meet, by either reading,
    gives AMBIGUOUS rows, and the shared rule holds.

    Each other number gives its digits. A key outside 8 to 15 digits is
    dropped.
    """
    text_ = _trimmed(raw)
    digits = _digits(text_)
    nsn = default.national if default else NATIONAL_DIGITS
    cc = default.code if default else None
    keys: list[str | None]
    if text_.startswith("+"):
        keys = [digits]
    elif digits.startswith("00"):
        keys = [digits[2:]]
    elif digits.startswith("0"):
        keys = [cc + digits[1:] if cc else None]
    elif len(digits) == nsn:
        keys = [cc + digits if cc else None, digits]
    else:
        keys = [digits]
    return frozenset(k for k in keys if k is not None and 8 <= len(k) <= 15)


def _e164_keys_sql(raw: str, digits: str) -> tuple[str, str]:
    """The SQL of :func:`e164_keys`: the main key and the second key of a
    number of the national length, each NULL when it does not exist. *raw*
    is the stored phone and *digits* its :func:`_phone_key`. It binds
    ``:cc`` (NULL with no default) and ``:nsn``. A NULL key matches
    nothing."""
    cc = "CAST(:cc AS text)"
    nsn = "CAST(:nsn AS integer)"
    plus = f"regexp_replace(coalesce({raw}, ''), '{_LEAD_SPACE}', '') LIKE '+%'"
    main = (
        f"CASE WHEN {plus} THEN {digits} "
        f"WHEN {digits} LIKE '00%' THEN substr({digits}, 3) "
        f"WHEN {digits} LIKE '0%' THEN {cc} || substr({digits}, 2) "
        f"WHEN length({digits}) = {nsn} THEN {cc} || {digits} "
        f"ELSE {digits} END"
    )
    second = (
        f"CASE WHEN NOT ({plus}) AND {digits} NOT LIKE '0%' "
        f"AND length({digits}) = {nsn} THEN {digits} END"
    )
    return main, second


_MAIN_KEY, _SECOND_KEY = _e164_keys_sql("y.raw", "y.d")

#: The phone candidates of KG-21: CRM contacts by phone and by mobile, in
#: E.164 digits. ``DISTINCT`` makes one row for each contact and key. So a
#: contact with two numbers that give one key is one candidate of that key,
#: and a contact is never its own second candidate. The two keys of one
#: number differ in length, so they never meet one sender together.
#: ``people.phone`` is private, so it is never a candidate.
_E164_CANDIDATES = (
    "SELECT DISTINCT x.tk, x.t, x.k FROM (SELECT y.tk, y.t, kk.k FROM ("
    "SELECT 'contact' AS tk, c.id::text AS t, c.phone AS raw, "
    + _phone_key("c.phone") + " AS d "
    "FROM crm_contacts c WHERE c.organization_id = CAST(:org AS uuid) "
    "UNION ALL SELECT 'contact', c.id::text, c.mobile, " + _phone_key("c.mobile") + " "
    "FROM crm_contacts c WHERE c.organization_id = CAST(:org AS uuid)"
    f") AS y CROSS JOIN LATERAL (VALUES ({_MAIN_KEY}), ({_SECOND_KEY})) AS kk(k)"
    f") AS x WHERE length(x.k) {_PHONE_OK}"
)

#: The KG-21 forms. Each one takes the place of the KG-5 form with the same
#: ends while ``GRAPH_KEYS_ORGS`` holds the org. A WhatsApp ``wa_id`` is the
#: E.164 digits of the sender already, so :data:`_WHATSAPP_PHONES` stays.
KEY_FORMS: tuple[EdgeForm, ...] = (
    _KEYED_PHONE_FORM := EdgeForm(
        "participant", "whatsapp", "contact",
        _resolve_select(_WHATSAPP_PHONES, _E164_CANDIDATES, "contact",
                        shared_min=SHARED_KEY_MIN),
        ambiguous=True, identifier=True, calling=True,
        identifiers=_WHATSAPP_PHONES, candidates=_E164_CANDIDATES,
        shared_min=SHARED_KEY_MIN),
)

#: The KG-5 form that each KG-21 form replaces.
_REPLACES: dict[EdgeForm, EdgeForm] = {_PHONE_FORM: _KEYED_PHONE_FORM}

#: The WhatsApp numbers of the org: the source of its default code.
_ORG_NUMBERS_SQL = (
    "SELECT a.phone_number FROM wa_accounts a "
    "WHERE a.organization_id = CAST(:org AS uuid) ORDER BY a.phone_number"
)


async def org_default_code(db: Any, org: str) -> DefaultCode | None:
    """The default calling code of *org*, from its own WhatsApp numbers
    (:func:`default_code`). KG-20 reads it for the phones of a Books customer."""
    rows = (await db.execute(text(_ORG_NUMBERS_SQL), {"org": org})).fetchall()
    return default_code([str(r[0] or "") for r in rows])


async def _calling_params(db: Any, org: str) -> dict[str, Any]:
    """``:cc`` and ``:nsn`` of a ``calling`` form for *org*."""
    found = await org_default_code(db, org)
    return {"cc": found.code if found else None,
            "nsn": found.national if found else NATIONAL_DIGITS}


def keys_allowed(organization_id: str | None) -> bool:
    """True when ``GRAPH_KEYS_ORGS`` holds the org, or holds ``*``. Default
    OFF. The one reader of the setting. It reads the setting on each call,
    so a reload takes effect with no restart."""
    if not organization_id:
        return False
    listed = _parse_orgs(str(getattr(get_settings(), "graph_keys_orgs", "") or ""))
    return "*" in listed or str(organization_id).strip().lower() in listed


# ── The Studio forms: a relation field that names a core record (BRAIN-7) ───
#
# The relation field of a Studio record holds the id of the core record, so
# the record is the evidence (§4.3). A form reads the id and nothing else of
# the record. Each form is an identifier form, so its rows follow the data: a
# changed relation moves the edge, and a deleted record loses it. A form has no
# ambiguous row, because a stored id names one record.

#: The table of each core target. Its row must be there, in the same org.
_STUDIO_TARGET_TABLES: dict[str, str] = {
    "crm.lead": "crm_leads", "crm.contact": "crm_contacts",
    "crm.company": "crm_companies", "crm.deal": "crm_deals",
    "task": "pm_tasks", "project": "pm_projects", "person": "people",
}


def _studio_form(target: str) -> EdgeForm:
    """The form of the core target *target* (``studio_fields``). It reads each
    spelling of the target. A bare name that is an object of the same app
    means that object, so it gives no row (``studio_fields.core_kind_of``)."""
    spellings = (target, *(a for a, t in CORE_TARGET_ALIASES.items() if t == target))
    names = ", ".join(f"'{s}'" for s in spellings)
    own = ("" if target not in CORE_BARE_TARGETS else
           " AND NOT EXISTS (SELECT 1 FROM studio_objects o "
           "JOIN studio_objects d ON d.organization_id = o.organization_id "
           f"AND d.package_id = o.package_id AND d.name = '{target}' "
           "WHERE o.organization_id = f.organization_id AND o.id = f.object_id)")
    return EdgeForm(
        "studio_relation", "studio_record", core_record_kind(target),
        "SELECT r.id::text AS s, t.id::text AS t, 1 AS n FROM studio_object_fields f "
        "JOIN studio_records r ON r.organization_id = f.organization_id "
        "AND r.object_id = f.object_id "
        "CROSS JOIN LATERAL jsonb_array_elements(CASE jsonb_typeof(r.data -> f.key) "
        "WHEN 'array' THEN r.data -> f.key ELSE jsonb_build_array(r.data -> f.key) END) AS v(one) "
        f"JOIN {_STUDIO_TARGET_TABLES[target]} t ON t.organization_id = f.organization_id "
        "AND replace(t.id::text, '-', '') = replace(lower(v.one ->> 'id'), '-', '') "
        "WHERE f.organization_id = CAST(:org AS uuid) AND f.type = 'relation' "
        f"AND f.spec ->> 'to' IN ({names}){own}",
        identifier=True)


#: One form for each core target, because the reconcile of a form owns every
#: row of its ends and its relation.
STUDIO_FORMS: tuple[EdgeForm, ...] = tuple(_studio_form(t) for t in CORE_RELATION_TARGETS)


def studio_allowed(organization_id: str | None) -> bool:
    """True when ``GRAPH_STUDIO_ORGS`` holds the org, or holds ``*``. Default
    OFF. The one reader of the setting. It reads the setting on each call, so
    a reload takes effect with no restart. Off, the sweep runs no Studio form
    and the ``studio`` source opens no node."""
    if not organization_id:
        return False
    listed = _parse_orgs(str(getattr(get_settings(), "graph_studio_orgs", "") or ""))
    return "*" in listed or str(organization_id).strip().lower() in listed


#: The most seconds that the Studio forms of one sweep take together.
STUDIO_SWEEP_MAX_S = 60.0
#: The seconds of the worker's limit that they leave to the rest of the job.
STUDIO_MARGIN_S = 30.0
#: With less time than this left, a Studio form does not run.
STUDIO_MIN_S = 3.0
#: The statements of one identifier form: the update, the delete, the insert.
_FORM_STATEMENTS = 3


def studio_budget(elapsed: float, spent: float) -> float:
    """The seconds that the next Studio form may take, after *elapsed* seconds
    of the sweep and *spent* seconds of its Studio forms. The worker cancels a
    job at ``worker.HANDLER_TIMEOUT``, and that rolls back every edge of the
    night, so the forms stop :data:`STUDIO_MARGIN_S` before it."""
    return min(STUDIO_SWEEP_MAX_S - spent, worker.HANDLER_TIMEOUT - elapsed - STUDIO_MARGIN_S)


def sweep_forms(organization_id: str | None) -> tuple[EdgeForm, ...]:
    """The forms of the sweep of one org. With the org off
    ``GRAPH_KEYS_ORGS`` and ``GRAPH_STUDIO_ORGS`` it is :data:`SWEEP_FORMS`,
    the same tuple."""
    forms = SWEEP_FORMS
    if keys_allowed(organization_id):
        forms = tuple(_REPLACES.get(f, f) for f in SWEEP_FORMS)
    return (*forms, *STUDIO_FORMS) if studio_allowed(organization_id) else forms

# ── The KG-20 forms: the customers of a Books connection ────────────────────
#
# The keys of a Books customer come from an outside read, never from a table.
# So each form reads them from bound arrays, and the keys live only in the
# memory of the pass and in the parameters of one statement. No row holds a
# key, a name or any field value: a row holds the two ids only (§3.4).
# ``gateway/kb_entities/graph_connections.py`` runs the pass.

def address_key(raw: Any) -> str:
    """An address in its match form, as :func:`_address_key` makes it:
    trimmed of spaces and in lower case. Empty unless it is ``LIKE
    '%_@_%'``, the test of the address candidates."""
    key = str(raw or "").strip(" ").lower()
    return key if re.search(r".@.", key, re.S) else ""


def domain_key(address: str) -> str:
    """The domain of an address key, after its last ``@``
    (:func:`_domain_of_sql`). Empty for a free-mail domain or no domain."""
    found = re.search(r"@([^@]+)$", address or "")
    host = found.group(1) if found else ""
    if not re.fullmatch(r".+[.].+", host) or host in CONSUMER_DOMAINS:
        return ""
    return host


def website_key(raw: Any) -> str:
    """The host of a website, as :data:`_WEBSITE_HOST` reads it: lower case
    first, then no scheme, no ``www.``, no port and no path."""
    host = str(raw or "").strip(" ").lower()
    host = re.sub(r"^[a-z][a-z0-9+.-]*://", "", host, count=1)
    host = re.sub(r"^www[.]|[/:?#].*$", "", host)
    if not re.fullmatch(r".+[.].+", host) or host in CONSUMER_DOMAINS:
        return ""
    return host


# ── The KG-21 tax id: an Indian GSTIN, behind GRAPH_KEYS_ORGS ───────────────
#
# A tax id joins a Books customer to a CRM company (``books_customer``). The
# CRM side is the one text field of ``crm_companies.custom`` that an admin
# certified as ``tax_id`` (SEM-22, ``routes/crm/questions.certified_tax_id_field``).
# Only Python normalises a tax id, on both sides, so no SQL twin can disagree:
# the statement compares the keys that :func:`tax_id_keys` made.
#
# The rule is strict on purpose. A wrong link joins two companies, and a
# missed link costs only a review. So a value links only when it is a GSTIN
# of the standard form with a correct check character.

#: The 36 characters of the GSTIN check sum, in their order of value.
_GSTIN_ALPHABET = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
#: The standard GSTIN: a state code, a PAN, an entity number, ``Z`` and the
#: check character. The forms of a TDS deductor, a non-resident and a UN body
#: do not fit, so they link nothing.
_GSTIN_SHAPE = re.compile(r"[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]")
#: The state codes of a GSTIN: 01 to 38, and 97 for the other territory.
_GSTIN_STATES: frozenset[str] = frozenset(
    {f"{n:02d}" for n in range(1, 39)} | {"97"})
#: A value longer than this is free text, not a tax id field. It links nothing.
TAX_ID_MAX_TEXT = 1000
#: The characters that end one id in a list of ids.
_TAX_SEGMENT = re.compile(r"[,;/|\r\n\t]+")
#: The space that ends one word: a space, a form feed, a vertical tab or a
#: no-break space. A tab and a new line end a part already.
_TAX_WORD = re.compile(r"[ \f\v\u00a0]+")
#: The characters that a member writes inside one id: a space, a no-break
#: space, a hyphen and a full stop.
_TAX_JOINER = re.compile(r"[ \u00a0.-]")
#: A run of 15 ASCII letters and digits, with no letter or digit next to it.
_TAX_RUN = re.compile(r"(?<![0-9A-Z])[0-9A-Z]{15}(?![0-9A-Z])")
#: A label from a closed list at the start of a part, then a separator: one
#: or more of ``.``, ``:``, ``#`` or ``-``, or a space. The label is
#: ``GSTIN``, ``GSTN``, ``GST`` or ``GST IN``, with an optional ``NO``,
#: ``NUMBER``, ``NUM`` or ``ID``. A label glued to the id (``GSTIN27...``)
#: has no separator, so it does not match.
_TAX_LABEL = re.compile(
    r"^[ \f\v\u00a0]*(?:GSTIN|GSTN|GST(?:[ \u00a0]*IN)?)"
    r"(?:[ \u00a0]*(?:NUMBER|NUM|NO|ID))?"
    r"(?:[ \f\v\u00a0]*[.:#-]+[ \f\v\u00a0]*|[ \f\v\u00a0]+)")
#: One note in brackets at the end of a part, such as ``(Maharashtra)``.
_TAX_NOTE = re.compile(r"[ \f\v\u00a0]*\([^()]*\)[ \f\v\u00a0]*$")
#: ASCII ``a`` to ``z`` to upper case, and nothing else. ``str.upper`` maps
#: some letters outside ASCII to ASCII (U+0131 to ``I``), so it is not used.
_ASCII_UPPER = str.maketrans("abcdefghijklmnopqrstuvwxyz", "ABCDEFGHIJKLMNOPQRSTUVWXYZ")


def gstin_check(first14: str) -> str:
    """The check character of the first 14 characters of a GSTIN (the
    modulus 36 rule of the GST network)."""
    total = 0
    for i, ch in enumerate(first14):
        product = _GSTIN_ALPHABET.index(ch) * (1 if i % 2 == 0 else 2)
        total += product // 36 + product % 36
    return _GSTIN_ALPHABET[(36 - total % 36) % 36]


def valid_gstin(key: str) -> bool:
    """True when *key* is a GSTIN of the standard form: the shape, a known
    state code, the check character, and no placeholder PAN (five equal
    letters, or the digits ``0000``)."""
    if not isinstance(key, str) or not _GSTIN_SHAPE.fullmatch(key):
        return False
    if key[:2] not in _GSTIN_STATES:
        return False
    letters, digits = key[2:7], key[7:11]
    if len(set(letters)) == 1 or digits == "0000":
        return False
    return gstin_check(key[:14]) == key[14]


def tax_id_keys(raw: Any) -> frozenset[str]:
    """The GSTIN keys of one stored value, in upper case with no space,
    hyphen or full stop. Pure. Empty when the value holds no valid GSTIN.

    A comma, a semicolon, a slash, a bar, a tab or a new line ends one part.
    Each part is tried in two steps, and no step joins characters of two
    words unless the whole rest of the part is one id:

    1. The part less one label of :data:`_TAX_LABEL` at its start and one
       note of :data:`_TAX_NOTE` at its end. With each joiner removed, that
       rest must be exactly one valid GSTIN
       (``GSTIN: 27 AAPFU 0939 F1ZV (Maharashtra)``, ``GST No.27AAPFU0939F1ZV``).
    2. Else each word alone, with its joiners removed. A run of 15 letters
       and digits with no letter or digit next to it must be a valid GSTIN.

    So an unknown label (``Ref 27 AAPFU 0939 F1ZV``), more text after the id,
    or an id cut by a comma links nothing.

    Two GSTINs with different PANs name two legal entities. So the value
    links nothing when :func:`pans_anywhere` finds any PAN shape in it other
    than the PAN of the ids that the two steps found. That check sees every
    id of the value, also one that the two steps do not take. A value longer
    than :data:`TAX_ID_MAX_TEXT` links nothing.
    """
    if not isinstance(raw, str) or len(raw) > TAX_ID_MAX_TEXT:
        return frozenset()
    found: set[str] = set()
    for part in _TAX_SEGMENT.split(raw.translate(_ASCII_UPPER)):
        rest = _TAX_NOTE.sub("", _TAX_LABEL.sub("", part, count=1), count=1)
        whole = _TAX_JOINER.sub("", rest)
        if valid_gstin(whole):
            found.add(whole)
            continue
        for word in _TAX_WORD.split(part):
            for run in _TAX_RUN.findall(_TAX_JOINER.sub("", word)):
                if valid_gstin(run):
                    found.add(run)
    pans = {k[2:12] for k in found}
    if len(pans) != 1:
        return frozenset()
    # The refusal is loose on purpose: it can only cause a missed link.
    if pans_anywhere(raw) - pans:
        return frozenset()
    return frozenset(found)


#: Each character that is not an ASCII letter or digit, after upper case.
_NOT_ALNUM = re.compile(r"[^0-9A-Z]+")
#: A PAN shape that starts at any place, so the runs can overlap.
_PAN_ANYWHERE = re.compile(r"(?=([A-Z]{5}[0-9]{4}[A-Z]))")


def pans_anywhere(raw: str) -> set[str]:
    """Each PAN shape (five letters, four digits, a letter) at any place of
    *raw* after ASCII upper case and with EVERY other character removed.
    Pure. It is the loose detector of :func:`tax_id_keys`: it joins all the
    words, so it also sees an id with spaces, hyphens or full stops, an id in
    a note, and an id with a wrong check character. It can find a shape that
    is no id (``SUITE1201B`` from ``Suite 1201 B``). That only refuses a
    value, so it can only cause a missed link."""
    glued = _NOT_ALNUM.sub("", raw.translate(_ASCII_UPPER))
    return {m.group(1) for m in _PAN_ANYWHERE.finditer(glued)}


#: The text of the certified tax id field of each CRM company of the org. Only
#: a JSON string counts. :func:`company_tax_keys` normalises it in Python.
_COMPANY_TAX_SQL = (
    "SELECT co.id::text AS t, co.custom ->> CAST(:field AS text) AS v "
    "FROM crm_companies co WHERE co.organization_id = CAST(:org AS uuid) "
    "AND jsonb_typeof(co.custom -> CAST(:field AS text)) = 'string'"
)


async def company_tax_keys(db: Any, org: str) -> list[tuple[str, str]]:
    """The ``(company id, GSTIN key)`` pairs of *org*, or ``[]``.

    *db* is the tenant session of the job, and *org* is the org of the job.
    It is ``[]`` with the org off ``GRAPH_KEYS_ORGS``, and when
    ``certified_tax_id_field`` gives None: no answer, a removed answer, a gone
    field, or the SEM-22 switches off. Then no tax id links, and the next full
    pass deletes each tax id row of before (an identifier row follows the
    data). A removed row stays removed (§4.4)."""
    if not keys_allowed(org):
        return []
    from gateway.routes.crm.questions import certified_tax_id_field

    field_key = await certified_tax_id_field(db, org)
    if not field_key:
        return []
    rows = (await db.execute(text(_COMPANY_TAX_SQL), {"org": org, "field": field_key})).fetchall()
    return sorted({(str(r[0]), key) for r in rows for key in tax_id_keys(r[1])})


#: The kinds of key of a Books customer, and the prefix of each in the
#: contact form. The prefix keeps an address and a phone apart. A ``tax_id``
#: key joins a company only (KG-21).
CONNECTION_KEY_KINDS: tuple[str, ...] = ("address", "phone", "domain", "tax_id")

#: The source end and its keys of the contact form: two bound arrays.
_CONNECTION_IDS = (
    "SELECT i.s AS s, i.k AS k FROM unnest(CAST(:conn_s AS text[]), "
    "CAST(:conn_k AS text[])) AS i(s, k) WHERE CAST(:org AS uuid) IS NOT NULL"
)

#: The candidates of the contact form: the address candidates of KG-5 and the
#: E.164 phone candidates of KG-21, each key with its prefix.
_CONNECTION_CANDIDATES = (
    "SELECT a.tk, a.t, 'a:' || a.k AS k FROM (" + _ADDRESS_CANDIDATES + ") AS a "
    "UNION ALL SELECT p.tk, p.t, 'p:' || p.k FROM (" + _E164_CANDIDATES + ") AS p"
)

#: The rows of the contact form. Two counts, two rules:
#:
#: * ``c.n`` counts the candidates of ONE key. A key that
#:   :data:`SHARED_KEY_MIN` candidates or more hold gives no row (KG-21).
#: * ``n`` counts the DISTINCT candidates of one customer across ALL its keys,
#:   as the company form does. One national phone gives two keys (the digits
#:   as written and the default code with them), and an address is one more
#:   key. Counted by key, each key could meet one other record at n = 1, and
#:   one customer would link two records at 1.0 (review of KG-20, P1). Counted
#:   by customer, two candidates give AMBIGUOUS rows for each. A person counts
#:   as a candidate too, as in KG-5, and the form keeps the contacts.
_CONNECTION_CONTACTS = (
    f"WITH ids AS ({_CONNECTION_IDS}), cand AS ({_CONNECTION_CANDIDATES}), "
    "counted AS (SELECT c.tk, c.t, c.k, count(*) OVER (PARTITION BY c.k) AS n "
    "FROM cand c WHERE c.k <> ''), "
    "met AS (SELECT DISTINCT i.s, c.tk, c.t FROM ids i JOIN counted c ON c.k = i.k "
    f"WHERE c.n < {int(SHARED_KEY_MIN)}), "
    "per AS (SELECT m.s, m.tk, m.t, count(*) OVER (PARTITION BY m.s) AS n FROM met m) "
    "SELECT p.s AS s, p.t AS t, p.n AS n FROM per p WHERE p.tk = 'contact'"
)

#: The GSTIN keys of the CRM companies of the org (:func:`company_tax_keys`),
#: each with ``n``: the companies that hold the key. A row names a company of
#: the org only, so a bound id of another org gives no row.
_TAX_COMPANIES = (
    "SELECT c.t, c.k, count(*) OVER (PARTITION BY c.k) AS n FROM ("
    "SELECT DISTINCT x.t, x.k FROM unnest(CAST(:tax_ct AS text[]), "
    "CAST(:tax_ck AS text[])) AS x(t, k) "
    "JOIN crm_companies co ON co.id = CAST(x.t AS uuid) "
    "AND co.organization_id = CAST(:org AS uuid)) AS c"
)

#: Each company that a domain or a tax id of a customer names. The domain
#: takes the one KG-5 host rule. A GSTIN that :data:`SHARED_KEY_MIN`
#: companies or more hold names no company (KG-21). ``n`` counts the DISTINCT
#: companies of one customer over BOTH kinds of key, so a domain that names
#: one company and a tax id that names another give AMBIGUOUS rows for both,
#: never two rows at 1.0 (as the contact form, review of KG-20, P1).
_CONNECTION_COMPANIES = (
    "SELECT m.s AS s, m.t AS t, count(*) OVER (PARTITION BY m.s) AS n FROM ("
    "SELECT i.s, o.t FROM unnest(CAST(:conn_ds AS text[]), "
    "CAST(:conn_dk AS text[])) AS i(s, k) "
    f"JOIN ({_ONE_COMPANY_HOSTS}) AS o ON o.k = i.k "
    "WHERE CAST(:org AS uuid) IS NOT NULL "
    "UNION SELECT j.s, c.t FROM unnest(CAST(:conn_ts AS text[]), "
    "CAST(:conn_tk AS text[])) AS j(s, k) "
    f"JOIN ({_TAX_COMPANIES}) AS c ON c.k = j.k WHERE c.n < {int(SHARED_KEY_MIN)}"
    ") AS m"
)

#: The two forms of ``books_customer`` (§4.1). One form for each target kind,
#: because the reconcile of a form owns every row of its ends and relation.
CONNECTION_FORMS: tuple[EdgeForm, ...] = (
    EdgeForm("books_customer", "connection_record", "contact", _CONNECTION_CONTACTS,
             ambiguous=True, identifier=True, calling=True),
    EdgeForm("books_customer", "connection_record", "company", _CONNECTION_COMPANIES,
             ambiguous=True, identifier=True),
)


async def write_connection_edges(db: Any, org: str,
                                 keys: list[tuple[str, str, str]]) -> SweepResult:
    """Write the ``books_customer`` rows of one FULL pass of *org* (KG-20).

    *keys* holds ``(source id, key kind, key)`` triples, the source id being
    ``<connection id>:<record key>``. A key kind is one of
    :data:`CONNECTION_KEY_KINDS`. *db* is a session bound to *org*.

    ⚠️ Call it only after a read of EVERY record of the source. A pass that
    stopped early writes nothing and calls no writer (review of KG-20, P2):
    the shared rule and the counts need every customer. Each form first
    reconciles its own rows: a row whose record or match is gone is deleted,
    and each other row takes the count of today. A removed row keeps its key,
    so no pass writes it again (§4.4).

    KG-21: a ``tax_id`` key meets the GSTIN keys of the certified CRM field
    (:func:`company_tax_keys`). With the org off ``GRAPH_KEYS_ORGS``, or no
    certified field, the tax ids meet nothing, so the company form gives
    what KG-20 gave. The row of a tax id match is a ``books_customer`` row
    like each other: the relation, the provenance and the confidence are its
    reason (§13.5). No row holds the tax id.
    """
    contact_s: list[str] = []
    contact_k: list[str] = []
    domain_s: list[str] = []
    domain_k: list[str] = []
    tax_s: list[str] = []
    tax_k: list[str] = []
    for source_id, kind, key in keys:
        if not source_id or not key:
            continue
        if kind == "address":
            contact_s.append(source_id)
            contact_k.append("a:" + key)
        elif kind == "phone":
            contact_s.append(source_id)
            contact_k.append("p:" + key)
        elif kind == "domain":
            domain_s.append(source_id)
            domain_k.append(key)
        elif kind == "tax_id":
            if valid_gstin(key):  # a caller key of another shape links nothing
                tax_s.append(source_id)
                tax_k.append(key)
        else:
            raise ValueError(f"not a key kind: {kind!r}")
    # KG-21: the tax ids of the CRM side. With no Books tax id there is
    # nothing to meet, so the certified field is not read. A failed read
    # skips the company form, so its rows of before stay as they are.
    companies: list[tuple[str, str]] = []
    skip_company = False
    if tax_s:
        try:
            async with db.begin_nested():
                companies = await company_tax_keys(db, org)
        except Exception as exc:
            _log.warning("graph.connections.tax_read_failed", error=type(exc).__name__)
            skip_company = True
    if not companies:
        tax_s, tax_k = [], []
    extra = await _calling_params(db, org) | {
        "conn_s": contact_s, "conn_k": contact_k,
        "conn_ds": domain_s, "conn_dk": domain_k,
        "conn_ts": tax_s, "conn_tk": tax_k,
        "tax_ct": [t for t, _ in companies], "tax_ck": [k for _, k in companies]}
    result = SweepResult()
    for form in CONNECTION_FORMS:
        check_form(form)  # a bad form is a code defect: it raises, never logs
        name = f"{form.relation}:{form.target_kind}"
        if skip_company and form.target_kind == "company":
            continue
        try:
            async with db.begin_nested():
                updated, deleted = await _reconcile(db, org, form, extra)
                made = await _write_edges(db, org, form, extra)
        except Exception as exc:  # one form must not stop the other
            _log.warning("graph.connections.form_failed", relation=form.relation,
                         target_kind=form.target_kind, error=type(exc).__name__)
            continue
        result.written[name] = made
        result.updated[name] = updated
        result.deleted[name] = deleted
    return result


#: The pairs of one form, with the lowest ``n`` of each pair. ``{count}`` is
#: ``1`` for a form that is not ``ambiguous``, or ``x.n``.
_PAIRS = "SELECT x.s, x.t, min({count}) AS n FROM ({select}) AS x GROUP BY x.s, x.t"
_PROV = "CASE WHEN e.n > 1 THEN 'AMBIGUOUS' ELSE CAST(:prov AS text) END"
_CONF = "CAST(CAST(:conf AS real) / GREATEST(e.n, 1) AS real)"

#: The one INSERT of a graph row. ``page_id`` is always NULL. The conflict
#: target is the partial unique index ``kb_links_graph_key``.
_INSERT_EDGES_SQL = (
    "INSERT INTO kb_links (organization_id, page_id, source_kind, source_id, "
    "relation, target_kind, target_id, provenance, confidence, created_by) "
    "SELECT DISTINCT CAST(:org AS uuid), CAST(NULL AS uuid), :sk, e.s, :rel, :tk, e.t, "
    f"CAST({_PROV} AS text), {_CONF}, :by "
    f"FROM ({_PAIRS}) AS e WHERE e.s IS NOT NULL AND e.t IS NOT NULL "
    "ON CONFLICT (organization_id, source_kind, source_id, relation, target_kind, "
    "target_id) WHERE page_id IS NULL DO NOTHING"
)

#: The rows of one identifier form that the sweep may change: its own rows,
#: never a removed row (§4.4), never a structural or a page row.
_OWN_ROWS = (
    "l.organization_id = CAST(:org AS uuid) AND l.page_id IS NULL "
    "AND l.removed_at IS NULL AND l.created_by = :by AND l.source_kind = :sk "
    "AND l.relation = :rel AND l.target_kind = :tk"
)

#: Set the provenance and the confidence of today on each row that still
#: matches. A row that holds them already is not touched.
_UPDATE_EDGES_SQL = (
    f"UPDATE kb_links l SET provenance = {_PROV}, confidence = {_CONF} "
    f"FROM ({_PAIRS}) AS e WHERE {_OWN_ROWS} "
    "AND l.source_id = e.s AND l.target_id = e.t "
    f"AND (l.provenance IS DISTINCT FROM {_PROV} OR l.confidence IS DISTINCT FROM {_CONF})"
)

#: Delete each row whose match no longer holds. ``NOT EXISTS`` lets
#: Postgres plan a hash anti-join over the form, never a row by row scan.
_DELETE_STALE_SQL = (
    f"DELETE FROM kb_links l WHERE {_OWN_ROWS} "
    "AND NOT EXISTS (SELECT 1 FROM ({select}) AS x "
    "WHERE x.s = l.source_id AND x.t = l.target_id)"
)


def check_form(form: EdgeForm) -> Relation:
    """The relation of *form*. Raises ``ValueError`` for a relation outside
    :data:`RELATIONS`, for ``links_to`` (a page row), and for an end whose
    kind the relation does not take."""
    rel = RELATIONS.get(form.relation)
    if rel is None:
        raise ValueError(f"relation {form.relation!r} is not in RELATIONS")
    if rel.name == "links_to":
        raise ValueError("links_to is a page row, and only sync_page_links writes it")
    if form.source_kind not in rel.sources or form.target_kind not in rel.targets:
        raise ValueError(
            f"{form.relation} does not join {form.source_kind} to {form.target_kind}")
    if form.ambiguous and not rel.ambiguous:
        raise ValueError(f"{form.relation} is never AMBIGUOUS, so no form may count candidates")
    if form.ambiguous and not form.identifier:
        raise ValueError("only an identifier form counts candidates")
    if form.calling and not form.identifier:
        raise ValueError("only an identifier form reads the calling code")
    return rel


def _params(org: str, form: EdgeForm, rel: Relation) -> dict[str, Any]:
    return {"org": org, "sk": form.source_kind, "rel": rel.name, "tk": form.target_kind,
            "prov": rel.provenance, "conf": EXTRACTED_CONFIDENCE,
            "by": RESOLVER if form.identifier else SYSTEM}


def _sql(template: str, form: EdgeForm) -> str:
    return template.format(select=form.select, count="x.n" if form.ambiguous else "1")


async def _write_edges(db: Any, org: str, form: EdgeForm,
                       extra: dict[str, Any] | None = None) -> int:
    """Write the edges of one form for *org*. Answers the rows written.
    *extra* holds the parameters of a ``calling`` form."""
    rel = check_form(form)
    params = _params(org, form, rel) | (extra or {})
    result = await db.execute(text(_sql(_INSERT_EDGES_SQL, form)), params)
    return int(result.rowcount or 0)


async def _reconcile(db: Any, org: str, form: EdgeForm,
                     extra: dict[str, Any] | None = None) -> tuple[int, int]:
    """Bring the rows of one identifier form to the match of today.

    It deletes each own row whose match no longer holds, and it sets the
    provenance and the confidence of each other own row to 1/n of today.
    A removed row and a structural row are never touched. Answers
    ``(updated, deleted)``.
    """
    rel = check_form(form)
    if not form.identifier:
        raise ValueError("only an identifier form changes its rows")
    params = _params(org, form, rel) | (extra or {})
    deleted = await db.execute(text(_sql(_DELETE_STALE_SQL, form)), params)
    updated = await db.execute(text(_sql(_UPDATE_EDGES_SQL, form)), params)
    return int(updated.rowcount or 0), int(deleted.rowcount or 0)


@dataclass
class SweepResult:
    """What one sweep of one org changed. Counts only.

    ``written``, ``updated`` and ``deleted`` count edges by relation.
    ``total`` counts the edges written. ``changes`` counts every row that
    the sweep changed, so a sweep with no change gives 0. ``failed`` holds
    the relation of each form that failed (KG-22a-2)."""

    written: dict[str, int] = field(default_factory=dict)
    updated: dict[str, int] = field(default_factory=dict)
    deleted: dict[str, int] = field(default_factory=dict)
    failed: set[str] = field(default_factory=set)

    @property
    def total(self) -> int:
        return sum(self.written.values())

    @property
    def changes(self) -> int:
        return self.total + sum(self.updated.values()) + sum(self.deleted.values())


async def sweep_org(db: Any, org: str) -> SweepResult:
    """Bring the graph rows of *org* to today.

    A structural form writes each edge that is not in ``kb_links`` yet. An
    identifier form first reconciles its own rows, then writes. *db* is a
    session bound to *org*. :func:`sweep_forms` picks the forms (KG-21).
    Each form runs in a savepoint, so a form whose
    source table is absent or fails loses its own rows only.

    BRAIN-7: a Studio form reads whole objects, so it runs only in the time of
    :func:`studio_budget`, with a ``statement_timeout``. A big app then loses
    its own edges of one night, and never the sweep.
    """
    result = SweepResult()
    started, studio_from = time.monotonic(), 0.0
    for form in sweep_forms(org):
        check_form(form)  # a bad form is a code defect: it raises, never logs
        studio, left = form.relation == "studio_relation", 0.0
        if studio:
            now = time.monotonic()
            studio_from = studio_from or now
            left = studio_budget(now - started, now - studio_from)
            if left < STUDIO_MIN_S:
                _log.warning("graph.sweep.studio_skipped", target_kind=form.target_kind)
                result.failed.add(form.relation)
                continue
        try:
            old = (str((await db.execute(text(_TIMEOUT_READ_SQL))).scalar_one())
                   if studio else "")
            async with db.begin_nested():
                if studio:
                    ms = max(1, int(left * 1000 / _FORM_STATEMENTS))
                    await db.execute(text(_TIMEOUT_SQL), {"ms": str(ms)})
                updated = deleted = 0
                extra = await _calling_params(db, org) if form.calling else None
                if form.identifier:
                    updated, deleted = await _reconcile(db, org, form, extra)
                made = await _write_edges(db, org, form, extra)
                if studio:  # a LOCAL setting outlives a released savepoint
                    await db.execute(text(_TIMEOUT_SQL), {"ms": old})
        except Exception as exc:  # one form must not stop the others
            _log.warning("graph.sweep.form_failed", relation=form.relation,
                         source_kind=form.source_kind, target_kind=form.target_kind,
                         error=type(exc).__name__)
            result.failed.add(form.relation)
            continue
        name = form.relation
        result.written[name] = result.written.get(name, 0) + made
        if form.identifier:
            result.updated[name] = result.updated.get(name, 0) + updated
            result.deleted[name] = result.deleted.get(name, 0) + deleted
    return result


# ── The switch and the job ──────────────────────────────────────────────────

#: The job kind of the sweep, on the shared queue.
SWEEP_KIND = "graph.sweep"
#: The UTC hour from which the seed hook enqueues the sweep of the night.
SWEEP_HOUR_UTC = 20
#: The day that :func:`seed` last enqueued for each org. A restart empties it,
#: and the dedupe key keeps one live job.
_SEEDED_DAY: dict[str, str] = {}


@functools.lru_cache(maxsize=16)
def _parse_orgs(raw: str) -> frozenset[str]:
    """The entries of a comma list, trimmed and in lower case."""
    return frozenset(p.strip().lower() for p in raw.split(",") if p.strip())


def sweep_allowed(organization_id: str | None) -> bool:
    """True when ``GRAPH_SWEEP_ORGS`` holds the org, or holds ``*``. Default
    OFF. The one reader of the setting. It reads the setting on each call,
    so a reload takes effect with no restart."""
    if not organization_id:
        return False
    listed = _parse_orgs(str(getattr(get_settings(), "graph_sweep_orgs", "") or ""))
    return "*" in listed or str(organization_id).strip().lower() in listed


async def sweep_job(db: Any, payload: dict[str, Any]) -> None:
    """The ``session`` handler of :data:`SWEEP_KIND`. The worker binds the
    org. With the org off the switch, it writes nothing.

    The scorer runs after the sweep, under the time that the worker leaves
    (:func:`name_match_budget`). It does not run when a ``participant``
    form failed, because its sets would read the rows of yesterday
    (KG-22a-2)."""
    started = time.monotonic()
    org = current_tenant()
    if not sweep_allowed(org):
        return
    result = await sweep_org(db, str(org))
    _log.info("graph.sweep.done", total=result.total, changes=result.changes,
              **result.written)
    if not name_match_allowed(org):
        return
    if "participant" in result.failed:
        _log.warning("graph.name_match.skipped", reason="form_failed")
        return
    budget = name_match_budget(time.monotonic() - started)
    if budget < NAME_MATCH_MIN_S:
        _log.warning("graph.name_match.skipped", reason="no_time", budget_s=round(budget, 1))
        return
    await _name_match_step(db, str(org), budget)


async def seed(org: str, now: datetime) -> None:
    """The ``worker.seed_hooks`` hook: one :data:`SWEEP_KIND` job for each
    org and UTC night (Q4). The dedupe key holds the day."""
    if not sweep_allowed(org):
        return
    at = now.astimezone(UTC)
    if at.hour < SWEEP_HOUR_UTC:
        return
    day = at.date().isoformat()
    if _SEEDED_DAY.get(org) == day:
        return
    async with tenant_session(org) as db:
        await queue.enqueue(db, SWEEP_KIND, {}, dedupe_key=f"graph_sweep:{day}", now=now)
    _SEEDED_DAY[org] = day


def register_jobs(*, replace: bool = False) -> None:
    """Register the kind and the seed hook. Safe to call twice."""
    worker.register(SWEEP_KIND, sweep_job, replace=replace, effect="own_rows")
    if seed not in worker.seed_hooks:
        worker.seed_hooks.append(seed)


register_jobs()

# ── The read and the removal (§4.4) ─────────────────────────────────────────


@dataclass(frozen=True)
class Edge:
    """One edge, as ids only. A page row reads as ``links_to`` from its page."""

    id: str
    source_kind: str
    source_id: str
    relation: str
    target_kind: str
    target_id: str
    provenance: str
    confidence: float
    removed: bool
    #: A kept row of the review (KG-23a): a confirm left an address on it.
    kept: bool = False


#: The most edges that one read answers.
MAX_EDGES = 200

# A page row reads as `links_to`, from `page:<page_id>`. Its provenance is
# EXTRACTED until the tightening half sets the column (§3.2).
_EDGES_SQL = (
    "SELECT l.id::text AS id, "
    "COALESCE(l.source_kind, 'page') AS source_kind, "
    "COALESCE(l.source_id, l.page_id::text) AS source_id, "
    "COALESCE(l.relation, 'links_to') AS relation, "
    "l.target_kind, l.target_id, "
    "COALESCE(l.provenance, 'EXTRACTED') AS provenance, "
    "COALESCE(l.confidence, 1.0) AS confidence, "
    "(l.removed_at IS NOT NULL) AS removed "
    "FROM kb_links l WHERE l.organization_id = CAST(:org AS uuid) "
    "AND ((l.page_id IS NULL AND ((l.source_kind = :kind AND l.source_id = :rid) "
    "OR (l.target_kind = :kind AND l.target_id = :rid))) "
    "OR (l.page_id IS NOT NULL AND ((:kind = 'page' AND l.page_id::text = :rid) "
    "OR (l.target_kind = :kind AND l.target_id = :rid)))) "
    "AND (:with_removed OR l.removed_at IS NULL) "
    "ORDER BY l.created_at, l.id LIMIT :n"
)


async def read_edges(
    db: Any, user: UserContext, kind: str, record_id: str, *,
    with_removed: bool = False, limit: int = MAX_EDGES,
) -> list[Edge]:
    """The edges of ``<kind>:<record_id>``, in both directions, as ids only.

    A removed edge is left out unless *with_removed* is set (the admin view
    of §4.4). The read checks no visibility of either end. The caller opens
    each end through its app as the member (§6), and an end the member
    cannot open is the same as no edge.
    """
    if kind not in NODE_KINDS:
        raise ValueError(f"kind {kind!r} is not a node kind")
    rows = (await db.execute(text(_EDGES_SQL), {
        "org": core.org_of(user), "kind": kind, "rid": str(record_id),
        "with_removed": bool(with_removed), "n": max(1, min(int(limit), MAX_EDGES)),
    })).fetchall()
    return [Edge(id=r.id, source_kind=r.source_kind, source_id=r.source_id,
                 relation=r.relation, target_kind=r.target_kind, target_id=r.target_id,
                 provenance=r.provenance, confidence=float(r.confidence),
                 removed=bool(r.removed)) for r in rows]


_REMOVE_SQL = (
    "UPDATE kb_links SET removed_at = now(), removed_by = :by "
    "WHERE organization_id = CAST(:org AS uuid) AND id = CAST(:eid AS uuid) "
    "AND page_id IS NULL AND removed_at IS NULL RETURNING id"
)


async def remove_edge(db: Any, user: UserContext, edge_id: str) -> bool:
    """Remove one graph edge (§4.4). True when this call removed it.

    Only a holder of ``knowledge:manage`` may remove an edge, and anyone
    else gets 403. The row stays with ``removed_at`` and ``removed_by``, so
    the sweep never writes the edge again. A page row is never removed here,
    because its page writes it again on each save: a member edits the page.
    """
    if not core.is_manager(user):
        raise core.forbidden("Removing a graph edge needs knowledge:manage.")
    eid = core.parse_id(edge_id)
    if eid is None:
        return False
    row = (await db.execute(text(_REMOVE_SQL), {
        "org": core.org_of(user), "eid": eid, "by": core.viewer_email(user),
    })).fetchone()
    return row is not None


# ── The review of KG-23a: the candidate sets, confirm and their undo ────────
#
# A candidate set is the candidates of ONE identifier of one source (§4.2):
# one address, one phone, or for KG-20 one customer. No column holds the
# identifier, so the review reads it again from the form that wrote the row
# (:func:`row_keys`). The key of a row is each identifier of its source that
# its target holds today. Rows of one source and relation that share a key
# are one set (:func:`group_rows`). So one mail from alice@ to bob@ gives
# two sets, and a confirm of alice's candidate never touches bob's.
#
# * A relation of SETS_BY_TARGET_KIND (KG-20) counts the candidates of each
#   source, so its identifier is the source, for each target kind.
# * A row whose identifier is gone has no key. It is in no set, no confirm
#   takes it, and the next sweep deletes it.
# * A kept row (EXTRACTED, with an address in `created_by`) joins the set of
#   its identifier. The read shows it with `kept`, and a confirm of another
#   candidate of that set refuses. A new candidate of a confirmed identifier
#   so never becomes a second EXTRACTED link. Unconfirm the kept row first.
#
# A confirm keeps one row: EXTRACTED at 1.0, with `created_by` the address
# of the manager. The sweep owns only the rows of `created_by` RESOLVER
# (_OWN_ROWS), so it never changes or deletes the kept row again. Each other
# candidate of its set gets `removed_at`, and `removed_by` CONFIRM_MARK and
# the id of the kept row. The unconfirm finds exactly those rows by that
# mark, with no migration. Each act locks its rows in id order first, so two
# acts on one set never wait on each other in a cycle.

#: The prefix of ``removed_by`` on a row that a confirm removed. The id of
#: the kept row follows it.
CONFIRM_MARK = "confirm:"

#: The relations whose identifier forms count the candidates of each source
#: and target kind, so the source is the identifier. ``test_kg_link_confirm.py``
#: pins it to the forms.
SETS_BY_TARGET_KIND: frozenset[str] = frozenset({"books_customer"})

#: ``(source kind, relation, target kind)`` of each identifier form. Only a
#: row of these ends was a RESOLVER row, so only such a row unconfirms.
IDENTIFIER_ENDS: frozenset[tuple[str, str, str]] = frozenset(
    (f.source_kind, f.relation, f.target_kind)
    for f in RESOLVE_FORMS + KEY_FORMS + CONNECTION_FORMS if f.identifier)

#: The sources that one page of the review read takes.
REVIEW_PAGE_SOURCES = 25
#: A source with more candidate rows than this is left out of the read, so
#: one page stays bounded. It fails closed: such a set never shows.
MAX_SOURCE_ROWS = 200
#: The most rows that one review request reads, over all its pages.
MAX_REVIEW_SCAN = 5000


def review_allowed(organization_id: str | None) -> bool:
    """True when ``GRAPH_REVIEW_ORGS`` holds the org, or holds ``*``. Default
    OFF. The one reader of the setting. It reads the setting on each call, so
    a reload takes effect with no restart. Off, the review routes answer 404."""
    if not organization_id:
        return False
    listed = _parse_orgs(str(getattr(get_settings(), "graph_review_orgs", "") or ""))
    return "*" in listed or str(organization_id).strip().lower() in listed


def _keys_sql(form: EdgeForm) -> str:
    """The rows ``s``, ``tk``, ``t`` and ``k`` of one keyed form: each target
    that holds an identifier of a source of ``:srcs``. It counts the
    candidates of each key as the form does, so the shared rule of KG-21
    holds here too."""
    shared = "" if form.shared_min is None else f" AND c.n < {int(form.shared_min)}"
    return (
        f"WITH ids AS (SELECT x.s, x.k FROM ({form.identifiers}) AS x "
        "WHERE x.s = ANY(CAST(:srcs AS text[]))), "
        f"cand AS ({form.candidates}), "
        "counted AS (SELECT c.tk, c.t, c.k, count(*) OVER (PARTITION BY c.k) AS n "
        "FROM cand c WHERE c.k <> '') "
        "SELECT DISTINCT i.s AS s, c.tk AS tk, c.t AS t, c.k AS k FROM ids i "
        f"JOIN counted c ON c.k = i.k WHERE c.k IS NOT NULL{shared}"
    )


def _keyed_form(org: str, relation: str, source_kind: str) -> EdgeForm | None:
    """The form of today that writes *relation* from *source_kind* and names
    its identifiers, or None (:func:`sweep_forms`, so KG-21 counts)."""
    for f in sweep_forms(org):
        if f.relation == relation and f.source_kind == source_kind and f.identifiers:
            return f
    return None


async def row_keys(db: Any, org: str, rows: list[Edge]) -> dict[str, frozenset[str]]:
    """The identifier keys of each row of *rows*, by edge id. The keys stay
    in this module and never reach an answer. A row whose identifier is gone
    gets an empty set."""
    out: dict[str, frozenset[str]] = {}
    asks: dict[tuple[str, str], list[Edge]] = {}
    for e in rows:
        if e.relation in SETS_BY_TARGET_KIND:
            out[e.id] = frozenset({"source:" + e.target_kind})
        else:
            asks.setdefault((e.relation, e.source_kind), []).append(e)
    for (relation, source_kind), group in asks.items():
        form = _keyed_form(org, relation, source_kind)
        if form is None:
            out.update({e.id: frozenset() for e in group})
            continue
        params: dict[str, Any] = {"org": org, "srcs": sorted({e.source_id for e in group})}
        if form.calling:
            params |= await _calling_params(db, org)
        found: dict[tuple[str, str, str], set[str]] = {}
        # By name through the mapping: ``Row.t`` is the tuple of the row.
        for r in (await db.execute(text(_keys_sql(form)), params)).mappings():
            found.setdefault((r["s"], r["tk"], r["t"]), set()).add(str(r["k"]))
        for e in group:
            out[e.id] = frozenset(found.get((e.source_id, e.target_kind, e.target_id), ()))
    return out


def _root(parent: dict[str, str], x: str) -> str:
    """The root of key *x* in the union of *parent*."""
    parent.setdefault(x, x)
    while parent[x] != x:
        x = parent[x]
    return x


def group_rows(rows: list[Edge], keys: dict[str, frozenset[str]]) -> list[tuple[Edge, ...]]:
    """The sets of *rows*: rows of one source and relation that share a key.
    Pure. A row with no key is in no set. The order of *rows* stays."""
    parts: dict[tuple[str, str, str], list[Edge]] = {}
    for e in rows:
        if keys.get(e.id):
            parts.setdefault((e.source_kind, e.source_id, e.relation), []).append(e)
    out: list[tuple[Edge, ...]] = []
    for part in parts.values():
        parent: dict[str, str] = {}
        for e in part:
            first, *rest = sorted(keys[e.id])
            for k in rest:
                parent[_root(parent, k)] = _root(parent, first)
        groups: dict[str, list[Edge]] = {}
        for e in part:
            groups.setdefault(_root(parent, min(keys[e.id])), []).append(e)
        out.extend(tuple(g) for g in groups.values())
    return out


@dataclass(frozen=True)
class ReviewSet:
    """One candidate set, as ids and codes only. ``candidates`` holds the
    rows of the set. A row with ``kept`` is a confirmed row of the set."""

    source_kind: str
    source_id: str
    relation: str
    confidence: float
    candidates: tuple[Edge, ...]

    @property
    def refs(self) -> tuple[str, ...]:
        return (f"{self.source_kind}:{self.source_id}",
                *(f"{c.target_kind}:{c.target_id}" for c in self.candidates))


def review_sets_of(rows: list[Edge], keys: dict[str, frozenset[str]]) -> list[ReviewSet]:
    """The sets of *rows* that hold an AMBIGUOUS candidate. Pure."""
    out: list[ReviewSet] = []
    for group in group_rows(rows, keys):
        open_rows = [e for e in group if not e.kept and e.provenance == "AMBIGUOUS"]
        if not open_rows:
            continue
        e0 = group[0]
        out.append(ReviewSet(source_kind=e0.source_kind, source_id=e0.source_id,
                             relation=e0.relation,
                             confidence=min(e.confidence for e in open_rows),
                             candidates=group))
    return out


_EDGE_COLUMNS = (
    "l.id::text AS id, l.source_kind, l.source_id, l.relation, l.target_kind, "
    "l.target_id, l.provenance, l.confidence, (l.removed_at IS NOT NULL) AS removed"
)

#: Row ``l`` is a kept row: a confirm left the manager's address on it.
_KEPT = "(l.provenance = 'EXTRACTED' AND l.created_by LIKE '%@%')"

#: Row ``l`` is a live candidate of the resolver, or a live kept row.
_IN_A_SET = (
    "l.page_id IS NULL AND l.removed_at IS NULL "
    f"AND ((l.created_by = :resolver AND l.provenance = 'AMBIGUOUS') OR {_KEPT})"
)


def _edge(r: Any) -> Edge:
    kept = bool(getattr(r, "kept", False))
    if kept and (r.source_kind, r.relation, r.target_kind) not in IDENTIFIER_ENDS:
        kept = False
    return Edge(id=r.id, source_kind=r.source_kind, source_id=r.source_id,
                relation=r.relation, target_kind=r.target_kind, target_id=r.target_id,
                provenance=r.provenance, confidence=float(r.confidence),
                removed=bool(r.removed), kept=kept)


#: The next sources after the cursor that hold a live AMBIGUOUS candidate.
_REVIEW_SOURCES_SQL = (
    "SELECT l.source_kind, l.source_id FROM kb_links l "
    "WHERE l.organization_id = CAST(:org AS uuid) AND l.page_id IS NULL "
    "AND l.removed_at IS NULL AND l.created_by = :resolver "
    "AND l.provenance = 'AMBIGUOUS' "
    "AND (l.source_kind, l.source_id) > (CAST(:ak AS text), CAST(:aid AS text)) "
    "GROUP BY l.source_kind, l.source_id ORDER BY l.source_kind, l.source_id LIMIT :n"
)

#: The candidates and the kept rows of the sources of one page. A source
#: with more than ``:cap`` rows gives none.
_REVIEW_ROWS_SQL = (
    "WITH src AS (SELECT s.k, s.i FROM unnest(CAST(:ks AS text[]), "
    "CAST(:ids AS text[])) AS s(k, i)), "
    f"r AS (SELECT {_EDGE_COLUMNS}, {_KEPT} AS kept, "
    "count(*) OVER (PARTITION BY l.source_kind, l.source_id) AS m "
    "FROM kb_links l JOIN src ON l.source_kind = src.k AND l.source_id = src.i "
    f"WHERE l.organization_id = CAST(:org AS uuid) AND {_IN_A_SET}) "
    "SELECT * FROM r WHERE r.m <= :cap "
    "ORDER BY r.source_kind, r.source_id, r.relation, r.target_kind, r.target_id"
)


@dataclass(frozen=True)
class ReviewPage:
    """One page of the review read. ``sources`` holds the sources of the
    page in cursor order, and ``sets`` the sets of each. ``end`` is true when
    no source follows the page."""

    sources: tuple[tuple[str, str], ...]
    sets: dict[tuple[str, str], list[ReviewSet]]
    rows: int
    end: bool


async def review_page(db: Any, user: UserContext, *,
                      after: tuple[str, str] | None = None,
                      sources: int | None = None) -> ReviewPage:
    """The candidate sets of the next *sources* sources after *after* (None
    is :data:`REVIEW_PAGE_SOURCES`, read at call time), in
    ``(source_kind, source_id)`` order. 403 without ``knowledge:manage``.

    It answers ids and codes only, and checks no visibility. The review route
    shows a set only when the manager opens its source and every candidate
    (§13.5, D236.2), and pages on with the last source as its cursor."""
    if not core.is_manager(user):
        raise core.forbidden("Reviewing the graph needs knowledge:manage.")
    org = core.org_of(user)
    ak, aid = after or ("", "")
    n = max(1, int(sources or REVIEW_PAGE_SOURCES))
    srcs = (await db.execute(text(_REVIEW_SOURCES_SQL), {
        "org": org, "resolver": RESOLVER, "ak": str(ak), "aid": str(aid), "n": n,
    })).fetchall()
    if not srcs:
        return ReviewPage(sources=(), sets={}, rows=0, end=True)
    rows = (await db.execute(text(_REVIEW_ROWS_SQL), {
        "org": org, "resolver": RESOLVER, "cap": MAX_SOURCE_ROWS,
        "ks": [r.source_kind for r in srcs], "ids": [r.source_id for r in srcs],
    })).fetchall()
    edges = [_edge(r) for r in rows]
    keys = await row_keys(db, org, edges)
    by_source: dict[tuple[str, str], list[ReviewSet]] = {}
    for s in review_sets_of(edges, keys):
        by_source.setdefault((s.source_kind, s.source_id), []).append(s)
    return ReviewPage(sources=tuple((r.source_kind, r.source_id) for r in srcs),
                      sets=by_source, rows=len(rows), end=len(srcs) < n)


@dataclass(frozen=True)
class EdgeSet:
    """One graph row and the rows that a review act on it touches, as ids.

    ``siblings`` holds the other live candidates of its identifier, ``kept``
    the kept rows of that identifier, and ``marked`` the rows that a confirm
    of this row removed. ``resolver`` is true for a row that the sweep owns.
    ``stale`` is true for a candidate whose identifier is gone."""

    edge: Edge
    resolver: bool
    siblings: tuple[Edge, ...] = ()
    kept: tuple[Edge, ...] = ()
    marked: tuple[Edge, ...] = ()
    stale: bool = False

    @property
    def others(self) -> tuple[str, ...]:
        return tuple(m.id for m in self.siblings)

    @property
    def members(self) -> tuple[Edge, ...]:
        return (self.edge, *self.siblings, *self.kept, *self.marked)

    @property
    def refs(self) -> tuple[str, ...]:
        out: list[str] = []
        for m in self.members:
            for ref in (f"{m.source_kind}:{m.source_id}", f"{m.target_kind}:{m.target_id}"):
                if ref not in out:
                    out.append(ref)
        return tuple(out)


#: One graph row of the org, with what an act needs to know of it.
_EDGE_ROW_SQL = (
    f"SELECT {_EDGE_COLUMNS}, {_KEPT} AS kept, (l.created_by = :resolver) AS mine "
    "FROM kb_links l WHERE l.organization_id = CAST(:org AS uuid) "
    "AND l.id = CAST(:eid AS uuid) AND l.page_id IS NULL"
)

#: The rows that the confirm of ``:eid`` removed.
_MARKED_SQL = (
    f"SELECT {_EDGE_COLUMNS} FROM kb_links l "
    "WHERE l.organization_id = CAST(:org AS uuid) AND l.page_id IS NULL "
    "AND l.removed_by = CAST(:mark AS text) || CAST(:eid AS text) "
    "ORDER BY l.target_kind, l.target_id LIMIT :cap"
)

#: The live candidates and the kept rows of one source and relation.
_SOURCE_ROWS_SQL = (
    f"SELECT {_EDGE_COLUMNS}, {_KEPT} AS kept FROM kb_links l "
    "WHERE l.organization_id = CAST(:org AS uuid) AND l.source_kind = :sk "
    f"AND l.source_id = :sid AND l.relation = :rel AND {_IN_A_SET} "
    "ORDER BY l.target_kind, l.target_id LIMIT :cap"
)


async def edge_set(db: Any, user: UserContext, edge_id: str) -> EdgeSet | None:
    """Graph row *edge_id* of the caller's org and the rows that a review act
    on it touches. None for a bad id, a page row or a row of another org.

    It checks no visibility. The review routes open :attr:`EdgeSet.refs` as
    the member, and a hidden end is the same as no row (§13.5)."""
    eid = core.parse_id(edge_id)
    if eid is None:
        return None
    org = core.org_of(user)
    row = (await db.execute(text(_EDGE_ROW_SQL), {
        "org": org, "eid": eid, "resolver": RESOLVER})).fetchone()
    if row is None:
        return None
    edge = _edge(row)
    marked = tuple(_edge(r) for r in (await db.execute(text(_MARKED_SQL), {
        "org": org, "eid": eid, "mark": CONFIRM_MARK, "cap": MAX_SOURCE_ROWS})).fetchall())
    mine = bool(row.mine)
    if edge.removed or not (edge.kept or (mine and edge.provenance in ("AMBIGUOUS", "EXTRACTED"))):
        return EdgeSet(edge=edge, resolver=mine, marked=marked)
    rows = [_edge(r) for r in (await db.execute(text(_SOURCE_ROWS_SQL), {
        "org": org, "sk": edge.source_kind, "sid": edge.source_id, "rel": edge.relation,
        "resolver": RESOLVER, "cap": MAX_SOURCE_ROWS})).fetchall()]
    if all(r.id != edge.id for r in rows):
        rows.append(edge)
    keys = await row_keys(db, org, rows)
    group = next((g for g in group_rows(rows, keys) if any(e.id == edge.id for e in g)), ())
    return EdgeSet(
        edge=edge, resolver=mine, marked=marked, stale=not group,
        siblings=tuple(e for e in group if e.id != edge.id and not e.kept
                       and e.provenance == "AMBIGUOUS"),
        kept=tuple(e for e in group if e.id != edge.id and e.kept))


@dataclass(frozen=True)
class ReviewAct:
    """What one confirm or unconfirm changed: the row, and the ids of the
    other rows that it removed or restored."""

    edge_id: str
    changed: tuple[str, ...]


def _manager_address(user: UserContext) -> str:
    """The address of a holder of ``knowledge:manage``. 403 for anyone else,
    and for a principal with no address: the address marks a kept row."""
    if not core.is_manager(user):
        raise core.forbidden("Reviewing a graph edge needs knowledge:manage.")
    who = core.viewer_email(user)
    if "@" not in who:
        raise core.forbidden("Reviewing a graph edge needs a member address.")
    return who


#: Lock rows ``:ids`` in id order, so two acts never wait in a cycle.
_LOCK_SQL = (
    "SELECT id::text AS id, (removed_at IS NULL) AS live, "
    "(created_by = :resolver) AS mine, provenance FROM kb_links "
    "WHERE organization_id = CAST(:org AS uuid) AND page_id IS NULL "
    "AND id = ANY(CAST(:ids AS uuid[])) ORDER BY id FOR UPDATE"
)

_REMOVE_IDS_SQL = (
    "UPDATE kb_links SET removed_at = now(), "
    "removed_by = CAST(:mark AS text) || CAST(:eid AS text) "
    "WHERE organization_id = CAST(:org AS uuid) AND id = ANY(CAST(:ids AS uuid[])) "
    "AND page_id IS NULL AND removed_at IS NULL"
)

#: The kept row: EXTRACTED at 1.0, and no longer a row of the resolver.
_KEEP_SQL = (
    "UPDATE kb_links SET provenance = 'EXTRACTED', confidence = :conf, created_by = :by "
    "WHERE organization_id = CAST(:org AS uuid) AND id = CAST(:eid AS uuid) "
    "AND page_id IS NULL RETURNING id"
)


async def confirm_edge(db: Any, user: UserContext, edge_id: str, *,
                       siblings: list[str] | tuple[str, ...] | None = None,
                       ) -> ReviewAct | None:
    """Keep graph row *edge_id* and remove the other candidates of its
    identifier.

    Only a holder of ``knowledge:manage`` with an address may confirm, and
    anyone else gets 403. The row must be a live row of the resolver,
    AMBIGUOUS or EXTRACTED, of the caller's org, with an identifier of today.
    A set that holds a kept row refuses. Any refusal gives None and changes
    nothing. The rows lock in id order, then change in one transaction.

    *siblings*, when given, holds the only ids that may be removed: the
    route passes the rows it opened, so a candidate that a sweep wrote after
    the open check stays as it is. None removes each sibling.
    """
    who = _manager_address(user)
    eid = core.parse_id(edge_id)
    if eid is None:
        return None
    org = core.org_of(user)
    found = await edge_set(db, user, eid)
    if (found is None or not found.resolver or found.edge.removed or found.stale
            or found.kept or found.edge.provenance not in ("AMBIGUOUS", "EXTRACTED")):
        return None
    allowed = None if siblings is None else {str(s) for s in siblings}
    take = [s for s in found.others if allowed is None or s in allowed]
    locked = {r.id: r for r in (await db.execute(text(_LOCK_SQL), {
        "org": org, "ids": [eid, *take], "resolver": RESOLVER})).fetchall()}
    kept = locked.get(eid)
    if kept is None or not kept.live or not kept.mine \
            or kept.provenance not in ("AMBIGUOUS", "EXTRACTED"):
        return None
    removed = sorted(i for i in take if i in locked and locked[i].live
                     and locked[i].mine and locked[i].provenance == "AMBIGUOUS")
    if removed:
        await db.execute(text(_REMOVE_IDS_SQL), {
            "org": org, "eid": eid, "mark": CONFIRM_MARK, "ids": removed})
    await db.execute(text(_KEEP_SQL), {
        "org": org, "eid": eid, "by": who, "conf": EXTRACTED_CONFIDENCE})
    _log.info("graph.review.confirm", removed=len(removed))
    return ReviewAct(edge_id=eid, changed=tuple(removed))


#: The kept row ``:eid`` and the rows that its confirm removed, locked in id
#: order.
_LOCK_CONFIRMED_SQL = (
    "SELECT id::text AS id, source_kind, relation, target_kind, provenance, "
    "created_by, (removed_at IS NULL) AS live, removed_by FROM kb_links "
    "WHERE organization_id = CAST(:org AS uuid) AND page_id IS NULL "
    "AND (id = CAST(:eid AS uuid) "
    "OR removed_by = CAST(:mark AS text) || CAST(:eid AS text)) "
    "ORDER BY id FOR UPDATE"
)

#: The rows that the confirm of ``:eid`` removed, live again.
_RESTORE_SIBLINGS_SQL = (
    "UPDATE kb_links SET removed_at = NULL, removed_by = NULL "
    "WHERE organization_id = CAST(:org AS uuid) AND page_id IS NULL "
    "AND removed_at IS NOT NULL AND removed_by = CAST(:mark AS text) || CAST(:eid AS text) "
    "RETURNING id::text AS id, confidence"
)

#: The kept row, a row of the resolver again. AMBIGUOUS hides it from search
#: until the next sweep sets the provenance and the confidence of today.
_UNKEEP_SQL = (
    "UPDATE kb_links SET provenance = 'AMBIGUOUS', confidence = :conf, "
    "created_by = :resolver WHERE organization_id = CAST(:org AS uuid) "
    "AND id = CAST(:eid AS uuid) AND page_id IS NULL RETURNING id"
)


async def unconfirm_edge(db: Any, user: UserContext, edge_id: str) -> ReviewAct | None:
    """Undo the confirm of graph row *edge_id*.

    The row goes back to the resolver, AMBIGUOUS, and each row that its
    confirm removed is live again. The rows hold the confidence of the
    confirm, and the kept row takes it too (1.0 when no row comes back). The
    next sweep sets the provenance and the confidence of today, or deletes a
    row whose match is gone. A row that is not a live kept row of an
    identifier form gives None and changes nothing. 403 as for a confirm.
    """
    _manager_address(user)
    eid = core.parse_id(edge_id)
    if eid is None:
        return None
    org = core.org_of(user)
    locked = (await db.execute(text(_LOCK_CONFIRMED_SQL), {
        "org": org, "eid": eid, "mark": CONFIRM_MARK})).fetchall()
    row = next((r for r in locked if r.id == eid), None)
    if (row is None or not row.live or row.provenance != "EXTRACTED"
            or "@" not in str(row.created_by or "")
            or (row.source_kind, row.relation, row.target_kind) not in IDENTIFIER_ENDS):
        return None
    back = (await db.execute(text(_RESTORE_SIBLINGS_SQL), {
        "org": org, "eid": eid, "mark": CONFIRM_MARK})).fetchall()
    conf = min((float(r.confidence) for r in back), default=EXTRACTED_CONFIDENCE)
    await db.execute(text(_UNKEEP_SQL), {
        "org": org, "eid": eid, "conf": conf, "resolver": RESOLVER})
    _log.info("graph.review.unconfirm", restored=len(back))
    return ReviewAct(edge_id=eid, changed=tuple(sorted(r.id for r in back)))


#: A row that an admin removed. A row that a confirm removed comes back only
#: through the unconfirm of its kept row, so the set stays whole.
_RESTORE_SQL = (
    "UPDATE kb_links SET removed_at = NULL, removed_by = NULL "
    "WHERE organization_id = CAST(:org AS uuid) AND id = CAST(:eid AS uuid) "
    "AND page_id IS NULL AND removed_at IS NOT NULL "
    "AND (removed_by IS NULL OR removed_by NOT LIKE CAST(:mark AS text) || '%') RETURNING id"
)


async def restore_edge(db: Any, user: UserContext, edge_id: str) -> bool:
    """Bring back a graph row that :func:`remove_edge` removed (§4.4). True
    when this call restored it. 403 without ``knowledge:manage``.

    A row of the resolver is the sweep's again, so the next sweep keeps it
    while its match holds and deletes it when the match is gone."""
    if not core.is_manager(user):
        raise core.forbidden("Restoring a graph edge needs knowledge:manage.")
    eid = core.parse_id(edge_id)
    if eid is None:
        return False
    row = (await db.execute(text(_RESTORE_SQL), {
        "org": core.org_of(user), "eid": eid, "mark": CONFIRM_MARK})).fetchone()
    return row is not None


# ── The name match of KG-22a (KG-V1, semantic_model.md §15.8) ──────────────
#
# A set is the candidates of one address of one mail, read from the tables and
# not from the rows. So a removed winner gives no pick, and the runner-up never
# becomes the pick. A set that holds a kept row gives no pick. Only the pick
# row changes: it stays AMBIGUOUS, and its confidence takes the score. The
# names stay in the memory of the job, and no log line holds one.

#: The most rows that one run reads. Over it, the run writes nothing.
NAME_MATCH_MAX_ROWS = 100_000
#: The most seconds that one run of the scorer may take (KG-22a-2).
NAME_MATCH_MAX_S = 120.0
#: The seconds of the worker's limit that the scorer leaves to the rest of
#: the job, so a slow scorer never makes the worker cancel the sweep.
NAME_MATCH_MARGIN_S = 30.0
#: With less time than this left, the scorer does not run.
NAME_MATCH_MIN_S = 10.0

#: The LOCAL ``statement_timeout`` of the scorer, as ``studio/objects_store.py``
#: sets it.
_TIMEOUT_READ_SQL = "SELECT current_setting('statement_timeout')"
_TIMEOUT_SQL = "SELECT set_config('statement_timeout', :ms, true)"


def name_match_budget(elapsed: float) -> float:
    """The seconds that the scorer may take, after *elapsed* seconds of the
    job. ``worker.HANDLER_TIMEOUT`` covers the sweep and the scorer, and its
    cancel rolls back the whole job, so the scorer stops
    :data:`NAME_MATCH_MARGIN_S` before it."""
    return min(NAME_MATCH_MAX_S, worker.HANDLER_TIMEOUT - elapsed - NAME_MATCH_MARGIN_S)


def name_match_allowed(organization_id: str | None) -> bool:
    """True when ``GRAPH_NAME_MATCH_ORGS`` holds the org, or holds ``*``.
    Default OFF. The one reader of the setting. It reads the setting on each
    call, so a reload takes effect with no restart. The scorer also needs
    ``GRAPH_SWEEP_ORGS``, because only the sweep job runs it."""
    if not organization_id:
        return False
    listed = _parse_orgs(str(getattr(get_settings(), "graph_name_match_orgs", "") or ""))
    return "*" in listed or str(organization_id).strip().lower() in listed


#: Each address of each mail that holds a live AMBIGUOUS ``participant`` row
#: of the resolver, with its display name, and each candidate of that address
#: in the org, with its name, its company and the website of the company.
#: ``edge_id`` is the live graph row of the pair, ``mine`` is true for a live
#: AMBIGUOUS row of the resolver, and ``kept`` for a kept row (KG-23a).
_NAME_SETS_SQL = (
    "WITH amb AS (SELECT DISTINCT l.source_id AS s FROM kb_links l "
    "WHERE l.organization_id = CAST(:org AS uuid) AND l.page_id IS NULL "
    "AND l.removed_at IS NULL AND l.created_by = :resolver "
    "AND l.provenance = 'AMBIGUOUS' AND l.source_kind = 'email' "
    "AND l.relation = 'participant'), "
    "shown AS (SELECT m.id::text AS s, " + _address_key("m.from_address->>'email'") + " AS k, "
    "m.from_address->>'name' AS dn FROM email_messages m JOIN amb ON amb.s = m.id::text "
    "WHERE m.organization_id = CAST(:org AS uuid) "
    "AND jsonb_typeof(m.from_address) = 'object' "
    "UNION SELECT m.id::text, " + _address_key("r.v->>'email'") + ", r.v->>'name' "
    "FROM email_messages m JOIN amb ON amb.s = m.id::text "
    "CROSS JOIN LATERAL jsonb_array_elements(" + recipient_lists_sql("m") + ") AS r(v) "
    "WHERE m.organization_id = CAST(:org AS uuid) AND jsonb_typeof(r.v) = 'object'), "
    "cand AS (SELECT 'person' AS tk, p.id::text AS t, " + _address_key("p.email") + " AS k, "
    "p.name AS nm, CAST(NULL AS text) AS co, CAST(NULL AS text) AS web "
    "FROM people p WHERE p.organization_id = CAST(:org AS uuid) AND p.email LIKE '%_@_%' "
    "UNION SELECT 'contact', c.id::text, " + _address_key("c.email") + ", "
    "concat_ws(' ', c.first_name, c.last_name), co.name, co.website "
    "FROM crm_contacts c LEFT JOIN crm_companies co ON co.id = c.company_id "
    "AND co.organization_id = CAST(:org AS uuid) "
    "WHERE c.organization_id = CAST(:org AS uuid) AND c.email LIKE '%_@_%'), "
    "counted AS (SELECT c.tk, c.t, c.k, c.nm, c.co, c.web, "
    "count(*) OVER (PARTITION BY c.k) AS n FROM cand c WHERE c.k <> '') "
    "SELECT sh.s, sh.k, sh.dn, c.tk, c.t AS tid, c.nm, c.co, c.web, c.n, l.id::text AS edge_id, "
    "COALESCE(l.created_by = :resolver AND l.provenance = 'AMBIGUOUS', false) AS mine, "
    f"COALESCE({_KEPT}, false) AS kept "
    "FROM shown sh JOIN counted c ON c.k = sh.k "
    "LEFT JOIN kb_links l ON l.organization_id = CAST(:org AS uuid) AND l.page_id IS NULL "
    "AND l.removed_at IS NULL AND l.source_kind = 'email' AND l.source_id = sh.s "
    "AND l.relation = 'participant' AND l.target_kind = c.tk AND l.target_id = c.t "
    "WHERE c.n BETWEEN :least AND :most "
    "ORDER BY sh.s, sh.k, c.tk, c.t, sh.dn LIMIT :cap"
)

#: The score of each pick, on a live AMBIGUOUS row of the resolver only.
_NAME_PICKS_SQL = (
    "UPDATE kb_links l SET confidence = u.score "
    "FROM unnest(CAST(:ids AS uuid[]), CAST(:scores AS real[])) AS u(id, score) "
    "WHERE l.organization_id = CAST(:org AS uuid) AND l.id = u.id AND l.page_id IS NULL "
    "AND l.removed_at IS NULL AND l.created_by = :resolver AND l.provenance = 'AMBIGUOUS' "
    "AND l.source_kind = 'email' AND l.relation = 'participant'"
)


@dataclass
class NameMatchResult:
    """What one run of the scorer did. Counts only, never a name."""

    sets: int = 0
    picks: int = 0
    written: int = 0
    capped: bool = False
    late: bool = False


def _company_host(raw: Any) -> str:
    """The website host of a company, or empty. A host of :data:`SITE_HOSTS`
    or under one names no company."""
    host = website_key(raw)
    if not host or host in SITE_HOSTS or any(host.endswith("." + h) for h in SITE_HOSTS):
        return ""
    return host


async def _arm(db: Any, deadline: float | None) -> bool:
    """Set the LOCAL ``statement_timeout`` to the time left before
    *deadline*. False, and nothing set, when no time is left. A wait for a
    lock counts toward the timeout."""
    if deadline is None:
        return True
    left = deadline - time.monotonic()
    if left <= 0:
        return False
    await db.execute(text(_TIMEOUT_SQL), {"ms": str(max(1, int(left * 1000)))})
    return True


async def score_names(db: Any, org: str, *, deadline: float | None = None) -> NameMatchResult:
    """Score each AMBIGUOUS set of an email ``participant`` row of *org*,
    and write the score of each pick on its row. *db* is a session bound to
    *org*. It calls no model and no network. Over
    :data:`NAME_MATCH_MAX_ROWS` rows it writes nothing.

    With a *deadline* (``time.monotonic``), each statement runs under a
    LOCAL ``statement_timeout`` of the time left. Past the deadline before
    the write, it writes nothing and answers ``late``."""
    if not await _arm(db, deadline):
        return NameMatchResult(late=True)
    rows = (await db.execute(text(_NAME_SETS_SQL), {
        "org": org, "resolver": RESOLVER, "least": probable.MIN_CANDIDATES,
        "most": probable.MAX_CANDIDATES, "cap": NAME_MATCH_MAX_ROWS + 1,
    })).fetchall()
    if len(rows) > NAME_MATCH_MAX_ROWS:
        return NameMatchResult(capped=True)
    sets: dict[tuple[str, str], tuple[set[str], dict[str, Any], int]] = {}
    for r in rows:
        names, cands, _ = sets.setdefault((r.s, r.k), (set(), {}, int(r.n)))
        names.add(str(r.dn or "").strip())
        # ``tid``, because ``Row.t`` is the tuple of the row.
        cands[f"{r.tk}:{r.tid}"] = r
    result = NameMatchResult()
    ids: list[str] = []
    scores: list[float] = []
    for (_, key), (names, cands, n) in sorted(sets.items()):
        # The loop holds the event loop, so the worker cannot cancel it.
        # Past the deadline, it stops and writes nothing.
        if deadline is not None and time.monotonic() > deadline:
            return NameMatchResult(sets=result.sets, picks=result.picks, late=True)
        if not any(r.mine for r in cands.values()):
            continue
        result.sets += 1
        shown = sorted(x for x in names if x)
        # A kept row closes the set (KG-23a). Two names of one address are
        # no single name. A set that the read cut is no whole set.
        if any(r.kept for r in cands.values()) or len(shown) > 1 or len(cands) != n:
            continue
        pick, score = probable.score_set(
            shown[0] if shown else "", domain_key(key),
            [probable.Candidate(id=ref, kind=r.tk, name=r.nm, company=r.co,
                                company_host=_company_host(r.web))
             for ref, r in cands.items()])
        row = cands.get(pick) if pick else None
        if row is None or not row.mine or not row.edge_id:
            continue
        result.picks += 1
        ids.append(str(row.edge_id))
        scores.append(score[pick])
    if ids:
        if not await _arm(db, deadline):
            result.late = True
            return result
        done = await db.execute(text(_NAME_PICKS_SQL), {
            "org": org, "resolver": RESOLVER, "ids": ids, "scores": scores})
        result.written = int(done.rowcount or 0)
    return result


async def _name_match_step(db: Any, org: str, budget_s: float) -> None:
    """The scorer in a savepoint of the sweep job, for *budget_s* seconds at
    most. A fault or a timeout loses the picks of one night, and never the
    sweep. The log holds counts only.

    A timeout raises SQLSTATE 57014, and the savepoint rolls back, its
    ``statement_timeout`` too. After a success the old timeout comes back
    inside the savepoint, because a LOCAL setting of a released savepoint
    holds to the end of the job's transaction, and ``queue.complete`` runs
    in it. A timeout of that restore also rolls back the savepoint only, and
    the RELEASE runs under the old timeout."""
    deadline = time.monotonic() + budget_s
    try:
        old = str((await db.execute(text(_TIMEOUT_READ_SQL))).scalar_one())
        async with db.begin_nested():
            got = await score_names(db, org, deadline=deadline)
            await db.execute(text(_TIMEOUT_SQL), {"ms": old})
    except Exception as exc:  # the scorer must not stop the sweep
        _log.warning("graph.name_match.failed", error=type(exc).__name__)
        return
    if got.capped:
        _log.warning("graph.name_match.capped", max_rows=NAME_MATCH_MAX_ROWS)
    if got.late:
        _log.warning("graph.name_match.late", budget_s=round(budget_s, 1))
    _log.info("graph.name_match.done", sets=got.sets, picks=got.picks,
              written=got.written, capped=got.capped)


def is_probable(edge: Edge) -> bool:
    """True when *edge* is a pick of the scorer: a live AMBIGUOUS row that
    no confirm kept, at ``probable.PICK_THRESHOLD`` or more. A sibling holds
    1/n, so 0.5 at most. The column is a ``real``, so the test reads the
    score at its stored places."""
    return (edge.provenance == "AMBIGUOUS" and not edge.kept and not edge.removed
            and round(float(edge.confidence), probable.SCORE_PLACES)
            >= probable.PICK_THRESHOLD)


def suggestion_of(s: ReviewSet) -> str | None:
    """The edge id of the one pick of set *s*, or None: "no clear match".
    A set with a kept row, or with two rows that read as a pick, has none.
    Only the caller knows when the scorer is on for the org (KG-22a-2), so
    ``graph_review.set_dict`` asks this only when ``name_match_allowed``."""
    if any(c.kept for c in s.candidates):
        return None
    picks = [c.id for c in s.candidates if is_probable(c)]
    return picks[0] if len(picks) == 1 else None


# ── The neighbour read of search (CI-R1b, §5) ───────────────────────────────

#: The least confidence of an INFERRED edge that search uses (§4.2).
INFERRED_FLOOR = 0.5
#: The most edges that the read answers for one node and one kind of the other
#: end. Find keeps 3 for each node, after each app drops the ones that the
#: member cannot open. The cap counts each kind apart, so many edges of one
#: kind cannot push out the others (review of 2026-11-28, P2).
NEIGHBOUR_EDGES_PER_NODE = 30
#: The most nodes that one read takes.
MAX_NEIGHBOUR_NODES = 10


def search_allowed(organization_id: str | None) -> bool:
    """True when ``GRAPH_SEARCH_ORGS`` holds the org, or holds ``*``. Default
    OFF. The one reader of the setting. It reads the setting on each call, so
    a reload takes effect with no restart. Off, search reads no edge."""
    if not organization_id:
        return False
    listed = _parse_orgs(str(getattr(get_settings(), "graph_search_orgs", "") or ""))
    return "*" in listed or str(organization_id).strip().lower() in listed


@dataclass(frozen=True)
class Neighbour:
    """One edge of a node, from the side of the node, as ids only.

    ``node_kind`` and ``node_id`` name the node asked for. ``kind`` and ``id``
    name the other end. ``order`` is the place of the edge among the node's
    edges: EXTRACTED first, then INFERRED by confidence, then the newer edge.
    """

    node_kind: str
    node_id: str
    kind: str
    id: str
    relation: str
    provenance: str
    confidence: float
    order: int


# Three arms, one shape: a graph row read from its source, a row of either form
# read from its target, and a page row read from its page. A page row reads as
# `links_to`, EXTRACTED, until the tightening half sets its columns (§3.2).
# The filter of §4.2 and §4.4 runs on the shaped row. A provenance that is not
# EXTRACTED or INFERRED gives nothing, so it fails closed. Only an edge to a
# kind in `:open_kinds` counts, BEFORE the cap of each node, so edges to a kind
# that no app opens cannot push out the others.
_NEIGHBOURS_SQL = (
    "WITH n AS (SELECT k.kind, k.rid FROM unnest(CAST(:kinds AS text[]), "
    "CAST(:rids AS text[])) AS k(kind, rid)), "
    "e AS ("
    "SELECT n.kind AS node_kind, n.rid AS node_id, l.target_kind AS kind, "
    "l.target_id AS rid, l.relation, l.provenance, l.confidence, l.created_at, "
    "l.removed_at, l.id "
    "FROM kb_links l JOIN n ON l.source_kind = n.kind AND l.source_id = n.rid "
    "WHERE l.organization_id = CAST(:org AS uuid) AND l.page_id IS NULL "
    "UNION ALL "
    "SELECT n.kind, n.rid, COALESCE(l.source_kind, 'page'), "
    "COALESCE(l.source_id, l.page_id::text), COALESCE(l.relation, 'links_to'), "
    "COALESCE(l.provenance, 'EXTRACTED'), COALESCE(l.confidence, 1.0), "
    "l.created_at, l.removed_at, l.id "
    "FROM kb_links l JOIN n ON l.target_kind = n.kind AND l.target_id = n.rid "
    "WHERE l.organization_id = CAST(:org AS uuid) "
    "UNION ALL "
    "SELECT n.kind, n.rid, l.target_kind, l.target_id, "
    "COALESCE(l.relation, 'links_to'), COALESCE(l.provenance, 'EXTRACTED'), "
    "COALESCE(l.confidence, 1.0), l.created_at, l.removed_at, l.id "
    "FROM kb_links l JOIN n ON n.kind = 'page' AND l.page_id::text = n.rid "
    "WHERE l.organization_id = CAST(:org AS uuid) AND l.page_id IS NOT NULL"
    "), "
    "kept AS ("
    "SELECT e.*, row_number() OVER (PARTITION BY e.node_kind, e.node_id, e.kind ORDER BY "
    "(e.provenance = 'EXTRACTED') DESC, e.confidence DESC, e.created_at DESC, e.id) AS k "
    "FROM e WHERE e.removed_at IS NULL "
    "AND e.kind = ANY(CAST(:open_kinds AS text[])) "
    "AND e.provenance IN ('EXTRACTED', 'INFERRED') "
    "AND (e.provenance = 'EXTRACTED' OR e.confidence >= :floor) "
    "AND NOT (e.kind = e.node_kind AND e.rid = e.node_id)"
    ") "
    "SELECT node_kind, node_id, kind, rid, relation, provenance, confidence, k "
    "FROM kept WHERE k <= :per ORDER BY k, node_kind, node_id"
)


async def neighbour_edges(
    user: UserContext, nodes: list[tuple[str, str]], *, kinds: tuple[str, ...] | list[str],
    per_node: int = NEIGHBOUR_EDGES_PER_NODE,
) -> list[Neighbour]:
    """The usable edges of each node of *nodes*, in both directions, one hop.

    *nodes* holds ``(kind, id)`` pairs. The read opens its own tenant session.
    Row level security binds the tenant of the request, and the statement also
    names ``user.organization_id``. The org never comes from input.

    It answers ids only and checks no visibility. The caller opens each other
    end through its app, as the member (§6). *kinds* names the kinds the caller
    can open, from its sources, so the list cannot drift. The answer takes each
    node's best edge first, then each node's second, and so on.
    """
    pairs = [(str(k), str(i)) for k, i in nodes if k in NODE_KINDS and str(i or "")]
    pairs = list(dict.fromkeys(pairs))[:MAX_NEIGHBOUR_NODES]
    open_kinds = sorted({str(k) for k in kinds or () if k in NODE_KINDS})
    if not pairs or not open_kinds:
        return []
    org = core.org_of(user)
    async with tenant_session() as db:
        rows = (await db.execute(text(_NEIGHBOURS_SQL), {
            "org": org, "kinds": [k for k, _ in pairs], "rids": [i for _, i in pairs],
            "floor": INFERRED_FLOOR, "per": max(1, int(per_node)),
            "open_kinds": open_kinds,
        })).fetchall()
    return [Neighbour(node_kind=r.node_kind, node_id=r.node_id, kind=r.kind, id=str(r.rid),
                      relation=r.relation, provenance=r.provenance,
                      confidence=float(r.confidence), order=int(r.k)) for r in rows]


# ── The counterpart of a mail thread (WS-MIQ MIQ-9a) ────────────────────────
#
# ``mail_intelligence.md`` §6.2 holds the rule. One statement resolves every
# thread of one mailbox, so 56,000 mails cost one scan and no loop. The steps
# stop at the first answer: a contact, a domain, a connection. AMBIGUOUS stops
# the resolve too, and never falls through to the domain.

#: The folders that name no counterpart, in lower case.
_NOT_COUNTERPART_FOLDERS = "('drafts', 'draft', 'junk', 'spam', 'trash', 'deleted')"


def _graph_row(alias: str, *, live: bool = True) -> str:
    """The graph row *alias* of ``:org``: live, or removed by a person (§4.4)."""
    gone = "IS NULL" if live else "IS NOT NULL"
    return (f"{alias}.organization_id = CAST(:org AS uuid) AND {alias}.page_id IS NULL "
            f"AND {alias}.removed_at {gone}")


def _is_address(expr: str) -> str:
    return f"COALESCE({expr}, '') LIKE '%_@_%'"


def _of_the_members_side(expr: str, aliases: str) -> str:
    """*expr* is an address of the member (``:self``), an alias of the member in
    this thread (*aliases*, an array), or an address on a domain of the
    organization (``:own``).

    It tests one ADDRESS. The folder goes first: a mail in Sent is the
    member's own whatever its From says, as ``replyzero._msg_scope`` decides
    it. The CTE ``sided`` asks the folder before it asks this."""
    return (f"({expr} = ANY(CAST(:self AS text[])) "
            f"OR {expr} = ANY(COALESCE({aliases}, CAST('{{}}' AS text[]))) "
            f"OR COALESCE({_domain_of_sql(expr)}, '') = ANY(CAST(:own AS text[])))")


def _to_list(alias: str) -> str:
    return (f"CASE WHEN jsonb_typeof({alias}.to_addresses) = 'array' "
            f"THEN {alias}.to_addresses ELSE '[]'::jsonb END")


#: The counterpart of each thread of the mailbox ``:aid``. Columns:
#: ``thread_key``, ``basis_message_id``, ``counterpart_company_id``,
#: ``counterpart_key`` and ``outcome``. Binds: ``:org``, ``:aid``, ``:self``
#: (the addresses of the member) and ``:own`` (the domains of the org).
#:
#: * ``pick`` is the first mail that names an outside party in From or To. A
#:   Cc address is never read, so a Cc contact is never the counterpart.
#: * With two mails at one time, the Sent row goes first. An inbox copy of
#:   the member's own mail has the same time.
#: * ``alias_of`` holds the From addresses of the Sent mails of ONE thread: an
#:   alias, a second domain, ``me+x@``. ⚠️ Keep it to the thread. A received
#:   mail can sit in Sent, and for the whole mailbox its sender would then
#:   stop being a customer. A Sent mail with the member in To proves nothing.
#:   Cc and Bcc do not count, because a member can copy each mail to himself.
#: * ``edge`` is the one record that the ``participant`` edge of THAT mail
#:   names, and the record must hold the address. With two holders of the
#:   address, only a row that a person kept counts (KG-23a), so an EXTRACTED
#:   row from before the second holder never links.
#: * The company of a contact is ``crm_contacts.company_id`` of today, and a
#:   live edge must agree. An old edge of a contact that moved links nothing.
#: * ``barred`` holds each company whose ``domain_company`` edge a person
#:   removed in this mailbox. The host rule of an outbound mail obeys it.
THREAD_COUNTERPARTS_SQL = (
    "WITH mail AS MATERIALIZED ("
    "SELECT em.id, COALESCE(em.thread_id, em.id::text) AS thread_key, em.received_at, "
    + _address_key("em.from_address->>'email'") + " AS sender, em.to_addresses, "
    "LOWER(COALESCE(em.folder, '')) = 'sent' AS sent "
    "FROM email_messages em WHERE em.organization_id = CAST(:org AS uuid) "
    "AND em.account_id = CAST(:aid AS uuid) "
    f"AND LOWER(COALESCE(em.folder, '')) NOT IN {_NOT_COUNTERPART_FOLDERS}"
    "), alias_of AS MATERIALIZED ("
    "SELECT m.thread_key, array_agg(DISTINCT m.sender) AS addrs FROM mail m "
    f"WHERE m.sent AND {_is_address('m.sender')} AND NOT EXISTS ("
    f"SELECT 1 FROM jsonb_array_elements({_to_list('m')}) AS r(v) "
    f"WHERE {_address_key("r.v->>'email'")} = ANY(CAST(:self AS text[]))) "
    "GROUP BY m.thread_key"
    "), sided AS ("
    "SELECT m.*, al.addrs AS aliases, "
    f"CASE WHEN m.sent THEN 'ours' WHEN NOT {_is_address('m.sender')} THEN 'unknown' "
    f"WHEN {_of_the_members_side('m.sender', 'al.addrs')} THEN 'ours' ELSE 'theirs' END "
    "AS side FROM mail m LEFT JOIN alias_of al ON al.thread_key = m.thread_key"
    "), party AS ("
    "SELECT s.id, s.thread_key, s.received_at, s.sent, s.side, "
    "CASE WHEN s.side = 'theirs' THEN s.sender ELSE t.addr END AS addr, "
    "(s.side = 'unknown' OR (s.side = 'ours' AND COALESCE(t.n, 0) = 0)) AS unread "
    "FROM sided s LEFT JOIN LATERAL ("
    "SELECT count(*) AS n, (array_agg(x.k ORDER BY x.pos) "
    f"FILTER (WHERE NOT {_of_the_members_side('x.k', 's.aliases')}))[1] AS addr "
    "FROM (SELECT " + _address_key("e.v->>'email'") + " AS k, e.pos "
    f"FROM jsonb_array_elements({_to_list('s')}) WITH ORDINALITY AS e(v, pos)) AS x "
    f"WHERE {_is_address('x.k')}) AS t ON s.side = 'ours'"
    "), pick AS MATERIALIZED ("
    "SELECT DISTINCT ON (p.thread_key) p.thread_key, p.id, p.side, p.addr, "
    + _domain_of_sql("p.addr") + " AS host, "
    "bool_or(p.unread) OVER (PARTITION BY p.thread_key) AS unread "
    "FROM party p ORDER BY p.thread_key, (p.addr IS NULL), "
    "p.received_at NULLS LAST, p.sent DESC, p.id"
    "), cand AS MATERIALIZED (" + _ADDRESS_CANDIDATES + "), held AS ("
    "SELECT c.k, count(*) AS n, count(*) FILTER (WHERE c.tk = 'contact') AS contacts "
    "FROM cand c GROUP BY c.k"
    "), edge AS ("
    "SELECT p.thread_key, count(*) AS n, min(l.target_kind) AS kind, min(l.target_id) AS t "
    "FROM pick p JOIN held h ON h.k = p.addr "
    "JOIN kb_links l ON l.source_kind = 'email' AND l.source_id = p.id::text "
    "AND l.relation = 'participant' "
    "JOIN cand c ON c.tk = l.target_kind AND c.t = l.target_id AND c.k = p.addr "
    f"WHERE {_graph_row('l')} AND l.provenance = 'EXTRACTED' "
    "AND (h.n = 1 OR l.created_by LIKE '%@%') GROUP BY p.thread_key"
    "), first_step AS ("
    "SELECT p.*, CASE WHEN h.k IS NULL THEN 'open' "
    "WHEN e.n = 1 AND e.kind = 'contact' THEN 'contact' "
    "WHEN h.contacts = 0 AND (h.n = 1 OR e.n = 1) THEN 'open' "
    "WHEN h.n > 1 AND COALESCE(e.n, 0) <> 1 THEN 'ambiguous' "
    "ELSE 'stop' END AS step, CASE WHEN e.kind = 'contact' THEN e.t END AS contact "
    "FROM pick p LEFT JOIN held h ON h.k = p.addr "
    "LEFT JOIN edge e ON e.thread_key = p.thread_key"
    "), known AS ("
    "SELECT f.*, c.company_id AS now_company, EXISTS (SELECT 1 FROM kb_links l "
    "WHERE l.source_kind = 'contact' AND l.source_id = f.contact "
    "AND l.relation = 'contact_company' AND l.target_kind = 'company' "
    "AND l.target_id = c.company_id::text "
    f"AND {_graph_row('l')} AND l.provenance = 'EXTRACTED') AS agreed "
    "FROM first_step f LEFT JOIN crm_contacts c ON f.step = 'contact' "
    "AND c.id::text = f.contact AND c.organization_id = CAST(:org AS uuid)"
    "), hosts AS MATERIALIZED (" + _ONE_COMPANY_HOSTS + "), barred AS MATERIALIZED ("
    "SELECT DISTINCT l.target_id AS t FROM kb_links l "
    "JOIN email_messages em ON em.id::text = l.source_id "
    "AND em.account_id = CAST(:aid AS uuid) AND em.organization_id = CAST(:org AS uuid) "
    "WHERE l.source_kind = 'email' AND l.relation = 'domain_company' "
    f"AND l.target_kind = 'company' AND {_graph_row('l', live=False)}"
    "), by_host AS ("
    "SELECT k.thread_key, o.t FROM known k JOIN hosts o ON o.k = k.host "
    "WHERE CASE WHEN k.side = 'theirs' THEN EXISTS (SELECT 1 FROM kb_links l "
    "WHERE l.source_kind = 'email' AND l.source_id = k.id::text "
    "AND l.relation = 'domain_company' AND l.target_kind = 'company' AND l.target_id = o.t "
    f"AND {_graph_row('l')} AND l.provenance = 'EXTRACTED') "
    "ELSE NOT EXISTS (SELECT 1 FROM barred b WHERE b.t = o.t) END"
    "), by_books AS ("
    # One Books customer names the contact and the company. An AMBIGUOUS half
    # makes the whole step ambiguous.
    "SELECT a.target_id AS contact, count(DISTINCT co.id) AS n, min(co.id::text) AS t, "
    "bool_or(a.provenance <> 'EXTRACTED' OR b.provenance <> 'EXTRACTED') AS vague "
    "FROM kb_links a JOIN kb_links b ON b.source_kind = a.source_kind "
    "AND b.source_id = a.source_id AND b.relation = a.relation AND b.target_kind = 'company' "
    "JOIN crm_companies co ON co.id::text = b.target_id "
    "AND co.organization_id = CAST(:org AS uuid) "
    "WHERE a.source_kind = 'connection_record' AND a.relation = 'books_customer' "
    f"AND a.target_kind = 'contact' AND {_graph_row('a')} AND {_graph_row('b')} "
    "GROUP BY a.target_id"
    "), decided AS ("
    "SELECT k.thread_key, k.id, k.addr, k.host, "
    "CASE WHEN k.addr IS NULL THEN CASE WHEN k.unread THEN 'none' ELSE 'internal' END "
    "WHEN k.step = 'ambiguous' THEN 'ambiguous' "
    "WHEN k.step = 'stop' THEN 'none' "
    "WHEN k.now_company IS NOT NULL THEN CASE WHEN k.agreed THEN 'contact' ELSE 'none' END "
    "WHEN h.t IS NOT NULL THEN 'domain' "
    "WHEN b.vague OR b.n > 1 THEN 'ambiguous' "
    "WHEN b.n = 1 THEN 'connection' ELSE 'none' END AS outcome, "
    "k.now_company, h.t AS host_company, b.t AS books_company "
    "FROM known k LEFT JOIN by_host h ON h.thread_key = k.thread_key "
    "LEFT JOIN by_books b ON b.contact = k.contact) "
    "SELECT d.thread_key, d.id AS basis_message_id, "
    "CASE d.outcome WHEN 'contact' THEN d.now_company "
    "WHEN 'domain' THEN CAST(d.host_company AS uuid) "
    "WHEN 'connection' THEN CAST(d.books_company AS uuid) END AS counterpart_company_id, "
    f"CASE WHEN d.host IN ({_CONSUMER_SQL}) THEN d.addr ELSE COALESCE(d.host, d.addr) END "
    "AS counterpart_key, d.outcome FROM decided d"
)


__all__ = [
    "APP_KINDS",
    "CONFIRM_MARK",
    "CONNECTION_FORMS",
    "CONNECTION_KEY_KINDS",
    "IDENTIFIER_ENDS",
    "INFERRED_FLOOR",
    "KEY_FORMS",
    "MAX_EDGES",
    "MAX_REVIEW_SCAN",
    "MAX_SOURCE_ROWS",
    "NAME_MATCH_MARGIN_S",
    "NAME_MATCH_MAX_ROWS",
    "NAME_MATCH_MAX_S",
    "NAME_MATCH_MIN_S",
    "NATIONAL_DIGITS",
    "NODE_KINDS",
    "ONE_COMPANY_HOSTS_SQL",
    "PROVENANCES",
    "RELATIONS",
    "RESOLVER",
    "RESOLVE_FORMS",
    "REVIEW_PAGE_SOURCES",
    "SETS_BY_TARGET_KIND",
    "SHARED_KEY_MIN",
    "SITE_HOSTS",
    "STRUCTURAL_FORMS",
    "SWEEP_FORMS",
    "SWEEP_KIND",
    "TAX_ID_MAX_TEXT",
    "THREAD_COUNTERPARTS_SQL",
    "DefaultCode",
    "Edge",
    "EdgeForm",
    "EdgeSet",
    "NameMatchResult",
    "Neighbour",
    "Relation",
    "ReviewAct",
    "ReviewPage",
    "ReviewSet",
    "SweepResult",
    "address_key",
    "calling_code",
    "check_form",
    "company_tax_keys",
    "confirm_edge",
    "default_code",
    "domain_key",
    "e164_keys",
    "edge_set",
    "group_rows",
    "gstin_check",
    "is_probable",
    "keys_allowed",
    "name_match_allowed",
    "name_match_budget",
    "neighbour_edges",
    "org_default_code",
    "pans_anywhere",
    "read_edges",
    "remove_edge",
    "restore_edge",
    "review_allowed",
    "review_page",
    "review_sets_of",
    "row_keys",
    "score_names",
    "search_allowed",
    "seed",
    "suggestion_of",
    "sweep_allowed",
    "sweep_forms",
    "sweep_job",
    "sweep_org",
    "tax_id_keys",
    "unconfirm_edge",
    "valid_gstin",
    "website_key",
    "write_connection_edges",
]
