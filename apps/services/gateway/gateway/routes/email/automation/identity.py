"""Automation · sender identity & direction.

The single primitive both the rule classifier and the sender categorizer use to
decide whether a message's sender is the mailbox owner (``self``), the owner's
ORGANISATION (``internal`` — same email domain, or a configured extra domain), or
``external``.

Why it exists: classification looks at one email in isolation, so an OUTBOUND
business document — e.g. an invoice your sales team sent a customer — reads like a
RECEIVED ``Receipt``. Knowing the sender is you / your org lets the classifier
refuse the receive-only categories (Receipt / Newsletter / Marketing / Cold
Email) for your own outbound/internal mail and treat it as FYI instead.

``extra_domains`` carries the OPTIONAL ``org_domains`` setting (extra domains
beyond the account's own); when none are configured, detection is same-domain
only and needs no setup.

**Self covers each mailbox of the member (D-EM-27, WS-17 EM-T8e-1).** A member
can connect several mailboxes. "Self" is any address of a mailbox of the member
in this organization, so mail between two of them is not external.
:data:`SELF_ADDRESSES_SQL` and :func:`resolve_self` are the one SQL helper for
that set. The internal domain stays the domain of the current mailbox.
Fence: ``tests/unit/test_email_ai_context.py`` (``email-self-each-mailbox``).

**Two mailboxes PAIR when neither is separate (D-EM-30, WS-17 EM-T8g-3).**
:data:`PAIRED_MAILBOX_IDS_SQL` is the one rule of the pair set. "Also in"
(:func:`also_in_by_message`) and the draft dedupe (:func:`draft_skip_in_pair`)
read only that set. The self set above still keeps a separate mailbox.
Fence: ``tests/unit/test_email_duplicates.py``.
"""
from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any
from uuid import uuid4

from gateway.routes.email.core import IN_ALL_INBOXES_SQL, NOT_A_COPY_FOLDERS
from gateway.routes.email.mailbox_access import _bound_org, private_predicate
from gateway.routes.email.mailbox_identity import display_labels
from sqlalchemy import text


def _domain_of(addr: str) -> str:
    addr = (addr or "").strip().lower()
    return addr.rsplit("@", 1)[1] if "@" in addr else ""


def normalize_domain(raw: str) -> str:
    """A user-entered domain → bare lowercase host: strips a leading ``@``, an
    ``email@`` local-part, a trailing path, and surrounding whitespace. '' if
    empty."""
    d = (raw or "").strip().lower().lstrip("@")
    if "@" in d:  # someone pasted a full address
        d = d.rsplit("@", 1)[1]
    return d.split("/")[0].strip()  # drop any trailing path


async def resolve_org_domains(db: Any, account_id: str) -> frozenset[str]:
    """The account's configured EXTRA org domains (``email_assistant_settings.
    org_domains``), normalized. The account's own domain is always internal via
    ``sender_scope`` regardless, so this is purely additive. Returns an empty set
    on any error / no config / pre-migration (column absent), so callers degrade
    to same-domain detection."""
    try:
        row = (await db.execute(text(
            "SELECT org_domains FROM email_assistant_settings "
            "WHERE account_id = :aid"
        ), {"aid": account_id})).fetchone()
    except Exception:  # noqa: BLE001 — column may not exist yet / DB hiccup
        return frozenset()
    vals = getattr(row, "org_domains", None) if row else None
    if not vals:
        return frozenset()
    try:
        return frozenset(
            nd for v in vals
            if isinstance(v, str) and (nd := normalize_domain(v)))
    except TypeError:  # vals not iterable (e.g. a mock) → no config
        return frozenset()


#: A bind name such as ``:aid``, or a column of the caller's query such as
#: ``m.account_id``. Nothing else may anchor the FROM clause below. ``a.`` and
#: ``o.`` are the aliases of that clause itself: ``a.id = a.id`` binds no
#: mailbox and gives the set of each member (EM-T8g-3 review round 1, F4).
_ANCHOR = re.compile(r":[a-z_]+|(?![ao]\.)[a-z_]+\.[a-z_]+")


def _member_mailboxes_from(anchor: str) -> str:
    """The mailboxes of the member who owns the mailbox ``anchor``.

    ``a`` is that mailbox and ``o`` is each mailbox of the same member, ``a``
    included. Row level security binds the organization. Two predicates repeat
    that bind for a role that bypasses row level security. ``o`` shares the
    organization of ``a``, and ``a`` is in the bound tenant (R5, H-334c and
    H-334d). So a mailbox of the same member in another organization is never
    ``o``, and an ``anchor`` of another organization gives no row. ``anchor``
    is code, never a value from a request, and any other shape raises.

    Every reader takes the tenant predicate from here: the self set, the
    rows of :func:`resolve_self` and the pair set. So all of them agree for
    every role. Each caller reads inside ``tenant_session``, which raises
    ``TenantUnbound`` with no tenant bound. A session with no
    ``app.tenant_id`` compares to NULL, so each set is empty. It is never a
    set of another tenant. Fence: ``tests/unit/test_email_self_reader_tenant_fence.py``.

    A shared mailbox is never "self" for any member (D-SM-5, WS-65 SM-2).
    ``user_id`` of a shared row is only the member who connected it, so a
    shared ``a`` pairs with itself alone, and a shared ``o`` never joins a
    private ``a``. The rule needs no flag: with no shared row, the set is the
    set of before WS-65."""
    if not _ANCHOR.fullmatch(anchor):
        raise ValueError(f"not a bind name or a column: {anchor!r}")
    return (
        "FROM email_accounts a "
        "JOIN email_accounts o ON (o.id = a.id OR (o.user_id = a.user_id "
        "AND o.shared_since IS NULL AND a.shared_since IS NULL)) "
        "AND o.organization_id IS NOT DISTINCT FROM a.organization_id "
        f"WHERE a.id = {anchor} AND a.organization_id = {_bound_org()}")


#: The FROM clause over ``:aid``. The tenant predicate comes from
#: :func:`_member_mailboxes_from`, so :data:`SELF_ADDRESSES_SQL`,
#: :data:`SELF_MAILBOX_IDS_SQL`, ``_MEMBER_MAILBOXES_SQL`` and the pair set
#: read one clause and agree for every role (H-334d).
_MEMBER_MAILBOXES_FROM = _member_mailboxes_from(":aid")

#: The lower-case address of each mailbox of the member who owns ``:aid``
#: (D-EM-27). A SQL caller puts it in its own text as a subquery, for example
#: ``LOWER(em.from_address->>'email') NOT IN (<this>)``, with ``:aid`` bound.
#: ``email_address`` is NOT NULL, so ``NOT IN`` never meets a NULL here.
SELF_ADDRESSES_SQL = f"SELECT LOWER(o.email_address) AS addr {_MEMBER_MAILBOXES_FROM}"

#: The id of each mailbox of the member who owns ``:aid``, ``:aid`` included.
SELF_MAILBOX_IDS_SQL = f"SELECT o.id {_MEMBER_MAILBOXES_FROM}"


def paired_mailbox_ids_sql(anchor: str = ":aid") -> str:
    """The id of each mailbox that PAIRS with the mailbox ``anchor``
    (WS-17 EM-T8g-3 item 4, D-EM-30).

    A paired mailbox is ANOTHER mailbox of the same member in the same
    organization, and neither of the two is separate. So the set leaves out
    each separate mailbox, and it is empty when ``anchor`` is separate.
    "Also in" and the draft dedupe read only this set. ``anchor`` is ``:aid``
    for one mailbox, or a column such as ``m.account_id`` for a page of mail.

    The FROM clause names the bound tenant on ``a`` (H-334d). So an anchor of
    another organization gives no pair for a role that bypasses RLS, and an
    unbound session reads an empty set.
    """
    return (f"SELECT o.id {_member_mailboxes_from(anchor)} "
            f"AND o.id <> a.id AND a.{IN_ALL_INBOXES_SQL} "
            f"AND o.{IN_ALL_INBOXES_SQL}")


#: The paired mailboxes of ``:aid``: the one rule of the pair set (EM-T8g-3).
#: The self set above keeps a separate mailbox, and this set does not.
PAIRED_MAILBOX_IDS_SQL = paired_mailbox_ids_sql(":aid")


def _not_a_copy_sql(alias: str) -> str:
    """The mail ``alias`` is a copy: it is outside drafts, junk and trash
    (``core.NOT_A_COPY_FOLDERS``, bound as ``:not_a_copy``)."""
    return f"LOWER(COALESCE({alias}.folder, '')) <> ALL(:not_a_copy)"


def _same_sender_sql(copy: str, mail: str) -> str:
    """The mail ``copy`` has the sender address of the mail ``mail``.

    The sender sets the Message-ID, and every reply names it in
    ``References``. So an outsider can send a DIFFERENT mail with the same
    Message-ID to another mailbox of the member. A copy must also come from
    the same address (EM-T8g-3 review round 1, F3). A NULL address pairs with
    nothing. ⚠️ A forged mail from the SAME address still pairs. That is the
    accepted risk of §11.6 edge case 26."""
    return (f"LOWER({copy}.from_address->>'email') "
            f"= LOWER({mail}.from_address->>'email')")


#: "Also in" for a page of mail (EM-T8g-3 item 1, §11.6 edge case 10). One
#: row for each mail of ``:ids`` and each paired mailbox that holds a copy of
#: it. A copy has the same ``internet_message_id``, not empty, and the same
#: sender address, and it is outside drafts, junk and trash. A row in those
#: three folders names no copy either (review round 1, F3). A mail with an
#: empty id pairs with nothing. ``:uid`` keeps the read to the mailboxes of
#: the caller. The LATERAL pair set takes the mailbox of each mail.
#: ``idx_email_messages_internet_message_id`` (migration 89, partial: ``WHERE
#: internet_message_id IS NOT NULL``, on ``(account_id, internet_message_id)``)
#: serves each lookup of a copy as an index condition, because the equality
#: implies the NOT NULL. Measured on 40,000 rows after ANALYZE, so the read
#: needs no new index.
#: ⚠️ Outlook stores ``internet_message_id``, and Gmail does too since WS-17
#: EM-G2. IMAP stores none, so an IMAP mailbox pairs with nothing. EM-G9
#: proves a Gmail and Outlook pair (spec §12.3.11).
# "Also in" pairs the member's private mailboxes (D-EM-30). A shared
# mailbox is never "self" and never pairs (D-SM-5, WS-65 SM-2).
ALSO_IN_SQL = f"""
    SELECT m.id::text AS id, p.id::text AS other
      FROM email_messages m
      CROSS JOIN LATERAL ({paired_mailbox_ids_sql("m.account_id")}) AS p (id)
     WHERE m.id = ANY(CAST(:ids AS uuid[]))
       AND m.account_id IN (SELECT id FROM email_accounts
                             WHERE {private_predicate(uid="uid")})
       AND COALESCE(m.internet_message_id, '') <> ''
       AND {_not_a_copy_sql("m")}
       AND EXISTS (
             SELECT 1 FROM email_messages c
              WHERE c.account_id = p.id
                AND c.internet_message_id = m.internet_message_id
                AND {_same_sender_sql("c", "m")}
                AND {_not_a_copy_sql("c")})
     ORDER BY 1, 2"""


async def also_in_by_message(
    db: Any, message_ids: Iterable[Any], owner: str,
) -> dict[str, list[str]]:
    """``also_in`` of each mail of ONE page, in ONE read (EM-T8g-3 item 1).

    Maps a mail id to the ids of the paired mailboxes that hold a copy, in id
    order. A mail with no copy is absent, and the caller reads that as an
    empty list. An empty page runs no read. ``fetchall()`` of a real session
    gives a list. Any other answer, or a row that is not a mapping with these
    names (a hermetic test double), counts as no row."""
    ids = sorted({str(i) for i in message_ids if i})
    if not ids or not owner:
        return {}
    rows = (await db.execute(text(ALSO_IN_SQL), {
        "ids": ids, "uid": owner, "not_a_copy": list(NOT_A_COPY_FOLDERS),
    })).fetchall()
    out: dict[str, list[str]] = {}
    for r in rows if isinstance(rows, list | tuple) else ():
        mid, other = getattr(r, "id", None), getattr(r, "other", None)
        if isinstance(mid, str) and isinstance(other, str):
            out.setdefault(mid, []).append(other)
    return out


#: The four parts that name one mail of one member, as text. The try-lock and
#: the claim of an automatic draft both hash it (see the two notes below).
_DRAFT_KEY_SQL = """jsonb_build_array(
               'email-draft',
               CAST(box.organization_id AS text),
               LOWER(box.user_id),
               LOWER(m.from_address->>'email'),
               m.internet_message_id)::text"""

#: The mail ``:mid`` of ``:aid``, when it can have a copy in a paired mailbox.
_PAIRED_MAIL_SQL = f"""m.id = :mid AND m.account_id = :aid
       AND COALESCE(m.internet_message_id, '') <> ''
       AND EXISTS ({PAIRED_MAILBOX_IDS_SQL})"""

#: The try-lock of an automatic draft (EM-T8g-3 item 5). The key holds four
#: parts: the organization, the member, the sender address and the
#: Message-ID. So the two runs for the two copies of one mail ask for ONE
#: lock, and nothing else shares it. A JSON array keeps the parts apart, so no
#: two keys run together. The sender is in the key since review round 1 (F3),
#: so a forged mail with the same Message-ID from another address never holds
#: off the real draft. The lock is transaction-scoped: it holds until the block
#: commits: the whole run for a caller that keeps one block, and the claim for
#: the rules job (:class:`DraftClaim`). No row
#: means no pair: the Message-ID is empty, the member has no paired mailbox,
#: or ``:aid`` is separate. Then the run takes no lock.
_DRAFT_LOCK_SQL = f"""
    SELECT pg_try_advisory_xact_lock(hashtextextended(
             {_DRAFT_KEY_SQL}, 0)
           ) AS got
      FROM email_messages m
      JOIN email_accounts box ON box.id = m.account_id
     WHERE {_PAIRED_MAIL_SQL}"""

#: The question of the draft dedupe (EM-T8g-3 item 3, §11.6 edge case 11).
#: Does a paired mailbox hold a copy of ``:mid`` whose thread holds a draft or
#: a sent mail NEWER than the copy? A copy has the same sender address too
#: (review round 1, F3). An older draft does not count (review round 1, P1):
#: the member can send a draft from Outlook desktop, and its local row stays.
#: A copy with no thread id has no thread to read. Measured on 40,000 rows
#: after ANALYZE: migration 89's partial index serves the copy and
#: ``idx_email_messages_thread`` (migration 17) serves the thread read.
_ANSWERED_SQL = f"""EXISTS (
      SELECT 1
        FROM email_messages m
        JOIN email_messages c ON c.internet_message_id = m.internet_message_id
       WHERE m.id = :mid AND m.account_id = :aid
         AND COALESCE(m.internet_message_id, '') <> ''
         AND c.account_id IN ({PAIRED_MAILBOX_IDS_SQL})
         AND {_same_sender_sql("c", "m")}
         AND {_not_a_copy_sql("c")}
         AND EXISTS (
               SELECT 1 FROM email_messages t
                WHERE t.account_id = c.account_id
                  AND t.thread_id = c.thread_id
                  AND LOWER(COALESCE(t.folder, '')) IN ('drafts', 'sent')
                  AND t.received_at > c.received_at)
    ) AS answered"""
_ANSWERED_IN_PAIR_SQL = f"SELECT {_ANSWERED_SQL}"

#: The claim of an automatic draft (EM-T4a-3 PR 4b, §10.4.6). The rules job
#: drafts with no session open, so it cannot hold the try-lock. Its claim is a
#: row of ``email_ai_drafts`` under ``claim:`` and the hash of the lock parts,
#: in the lowest mailbox of the pair, so each run for the mail meets ONE primary
#: key. ``draft_text`` holds the token of the run. No reader of that table looks
#: up such a key: each one names a thread id or ``template:`` and a thread id.
DRAFT_CLAIM_PREFIX = "claim:"
#: A claim that is older is free, so a stop never holds a mail for good. The
#: clock is the one of the database. The run renews it before it saves.
_CLAIM_LIVE_SQL = "created_at > now() - interval '15 minutes'"
_CLAIM_KEY_SQL = (f"'{DRAFT_CLAIM_PREFIX}' || encode(sha256(convert_to("
                  f"{_DRAFT_KEY_SQL}, 'UTF8')), 'hex')")
_CLAIM_BOX_SQL = (f"LEAST(m.account_id, (SELECT p.id FROM ({PAIRED_MAILBOX_IDS_SQL}) "
                  "AS p (id) ORDER BY p.id LIMIT 1))")
#: Take the claim. No row means that another run holds it.
_TAKE_CLAIM_SQL = f"""
    INSERT INTO email_ai_drafts AS k (account_id, thread_id, draft_text)
    SELECT {_CLAIM_BOX_SQL}, {_CLAIM_KEY_SQL}, CAST(:token AS text)
      FROM email_messages m
      JOIN email_accounts box ON box.id = m.account_id
     WHERE {_PAIRED_MAIL_SQL}
    ON CONFLICT (account_id, thread_id) DO UPDATE
       SET draft_text = EXCLUDED.draft_text, created_at = now()
     WHERE k.draft_text = EXCLUDED.draft_text OR NOT (k.{_CLAIM_LIVE_SQL})
    RETURNING k.account_id, k.thread_id"""
_OWN_CLAIM_SQL = "account_id = :box AND thread_id = :key AND draft_text = :token"
_RENEW_CLAIM_SQL = (f"UPDATE email_ai_drafts SET created_at = now() "
                    f"WHERE {_OWN_CLAIM_SQL} AND {_CLAIM_LIVE_SQL} RETURNING thread_id")
_DROP_CLAIM_SQL = f"DELETE FROM email_ai_drafts WHERE {_OWN_CLAIM_SQL}"

#: The two questions of a caller that keeps one block, in ONE statement. The
#: rules job writes its draft and drops its claim in one commit, so one
#: snapshot always shows the claim or the draft.
_ANSWERED_OR_CLAIMED_SQL = f"""
    SELECT {_ANSWERED_SQL}, EXISTS (
      SELECT 1
        FROM email_messages m
        JOIN email_accounts box ON box.id = m.account_id
        JOIN email_ai_drafts k ON k.account_id = {_CLAIM_BOX_SQL}
                              AND k.thread_id = {_CLAIM_KEY_SQL}
       WHERE {_PAIRED_MAIL_SQL} AND k.{_CLAIM_LIVE_SQL}
    ) AS claimed"""


async def draft_skip_in_pair(
    db: Any, account_id: str, message_id: str,
) -> str | None:
    """Why the automatic draft of ``message_id`` in ``account_id`` must not
    start, or None to draft (EM-T8g-3 items 3 and 5).

    - ``"busy"``: another run holds the try-lock on the member and the
      Message-ID, or the rules job holds a live claim on it
      (:class:`DraftClaim`). Two overlapping runs make one draft at most.
    - ``"answered"``: a paired mailbox holds a copy, and the thread of that
      copy holds a draft or a sent mail, newer than the copy.

    The rule path calls this BEFORE its thread check (review round 1, F1), so
    a run that skips trashes no draft and writes nothing.

    Two statements, on purpose. READ COMMITTED takes a new snapshot for each
    statement, so the check after the lock sees each draft that a run
    committed before it released the lock. One statement would read a
    snapshot from before the lock. A mail with no pair takes no lock and
    reads nothing more. A row that is not a real row (a hermetic test double)
    counts as no answer, so the draft goes on as before."""
    if not account_id or not message_id:
        return None
    params = {"aid": account_id, "mid": message_id}
    lock = (await db.execute(text(_DRAFT_LOCK_SQL), params)).fetchone()
    if lock is None:
        return None
    if getattr(lock, "got", None) is False:
        return "busy"
    row = (await db.execute(text(_ANSWERED_OR_CLAIMED_SQL), {
        **params, "not_a_copy": list(NOT_A_COPY_FOLDERS)})).fetchone()
    if getattr(row, "claimed", None) is True:
        return "busy"
    return "answered" if getattr(row, "answered", None) is True else None


@dataclass
class DraftClaim:
    """The right of ONE run to draft the reply of a mail that sits in two
    mailboxes of the member (EM-T4a-3 PR 4b, §10.4.6). The rules job holds it
    with no session open. Each method runs in a short block of the caller.

    ``take`` and ``renew`` answer as :func:`draft_skip_in_pair` does: a reason
    to end the draft, or None to go on. A mail with no pair takes no claim."""

    account_id: str
    message_id: str
    token: str = field(default_factory=lambda: uuid4().hex)
    #: The mailbox and the key of the row that this run wrote.
    _row: tuple[str, str] | None = None

    @property
    def held(self) -> bool:
        return self._row is not None

    @property
    def _own(self) -> dict[str, str]:
        box, key = self._row or ("", "")
        return {"box": box, "key": key, "token": self.token}

    async def take(self, db: Any) -> str | None:
        """Take the claim under the try-lock, and ask the pair after it. The
        lock keeps out a caller that holds it for its whole run."""
        params = {"aid": self.account_id, "mid": self.message_id}
        lock = (await db.execute(text(_DRAFT_LOCK_SQL), params)).fetchone()
        if lock is None:
            return None
        if lock.got is False:
            return "busy"
        row = (await db.execute(
            text(_TAKE_CLAIM_SQL), {**params, "token": self.token})).fetchone()
        if row is None:
            return "busy"
        self._row = (str(row.account_id), row.thread_id)
        return await self._answered(db)

    async def renew(self, db: Any) -> str | None:
        """Start the 15 minutes again. A claim that ended, or that never
        landed, is taken again when it is free."""
        if self._row and (await db.execute(
                text(_RENEW_CLAIM_SQL), self._own)).fetchone() is not None:
            return await self._answered(db)
        return await self.take(db)

    async def drop(self, db: Any) -> None:
        """Delete the row, while it still holds the token of this run."""
        if self._row:
            await db.execute(text(_DROP_CLAIM_SQL), self._own)

    async def _answered(self, db: Any) -> str | None:
        """In a statement after the claim, so it sees each draft that a run
        committed before it dropped its own claim."""
        row = (await db.execute(text(_ANSWERED_IN_PAIR_SQL), {
            "aid": self.account_id, "mid": self.message_id,
            "not_a_copy": list(NOT_A_COPY_FOLDERS)})).fetchone()
        return "answered" if row.answered else None


def recipient_lists_sql(alias: str) -> str:
    """The To, Cc and Bcc lists of the mail ``alias`` as one JSON array.

    A list that is NULL or not an array counts as empty, so one NULL list
    never makes the whole array NULL. The Sent-copy proof and the rule of a
    thread with only the member's mailboxes both read recipients here."""
    return (
        f"CASE WHEN jsonb_typeof({alias}.to_addresses) = 'array' "
        f"THEN {alias}.to_addresses ELSE '[]'::jsonb END "
        f"|| CASE WHEN jsonb_typeof({alias}.cc_addresses) = 'array' "
        f"THEN {alias}.cc_addresses ELSE '[]'::jsonb END "
        f"|| CASE WHEN jsonb_typeof({alias}.bcc_addresses) = 'array' "
        f"THEN {alias}.bcc_addresses ELSE '[]'::jsonb END")

#: A Sent copy proves that the member sent the mail ``:mid`` of the mailbox
#: ``:aid`` from ANOTHER of their mailboxes (EM-T8e-1 review rounds 1 and 2).
#: Four tests, and each one refuses a forgery:
#:
#: - the same ``internet_message_id``, which is not empty
#: - the ``sent`` folder: a forged mail to both mailboxes puts a copy with the
#:   same Message-ID in the INBOX of the other mailbox
#: - a mailbox of the member that is not ``:aid``
#: - the copy names the address of ``:aid`` in To, Cc or Bcc: an outsider who
#:   got a real mail of B can replay its Message-ID to A, and B's Sent copy of
#:   that mail names the outsider, not A (round 2)
#:
#: ``idx_email_messages_internet_message_id`` (migration 89) serves the join.
#: ⚠️ Outlook stores ``internet_message_id``, and Gmail does too since WS-17
#: EM-G2. IMAP stores none, so the proof never holds for an IMAP mailbox
#: (§11.6 edge case 26). EM-G9 proves it from Gmail to Outlook and back.
_PROVEN_OWN_SEND_SQL = f"""
    SELECT 1
      FROM email_messages m
      JOIN email_messages s
        ON s.internet_message_id = m.internet_message_id
     WHERE m.id = :mid AND m.account_id = :aid
       AND COALESCE(m.internet_message_id, '') <> ''
       AND s.account_id <> m.account_id
       AND LOWER(COALESCE(s.folder, '')) = 'sent'
       AND s.account_id IN ({SELF_MAILBOX_IDS_SQL})
       AND EXISTS (
             SELECT 1 FROM jsonb_array_elements({recipient_lists_sql("s")}) AS r(addr)
              WHERE LOWER(r.addr->>'email') = (
                    SELECT LOWER(ea.email_address) FROM email_accounts ea
                     WHERE ea.id = m.account_id))
     LIMIT 1"""

#: The same mailboxes as rows, for :func:`resolve_self`. One FROM clause, and
#: it names the bound tenant (H-334c, H-334d). So the set in SQL and the set in Python
#: agree, also for a role that bypasses RLS. An unbound session reads no row,
#: so the identity is empty: it fails closed.
_MEMBER_MAILBOXES_SQL = (
    "SELECT o.id::text AS id, o.email_address AS address, o.label AS label "
    f"{_MEMBER_MAILBOXES_FROM} ORDER BY o.created_at, o.id")


@dataclass(frozen=True)
class SelfIdentity:
    """Who the mailbox ``account_id`` speaks as, and who "self" is.

    ``address`` and ``label`` name the mailbox itself, for the drafter
    (MB-14). ``self_addresses`` holds the lower-case address of each mailbox
    of the member, this one included (D-EM-27). Each field is empty when the
    mailbox row is not visible.
    """

    address: str = ""
    label: str = ""
    self_addresses: frozenset[str] = frozenset()


async def resolve_self(db: Any, account_id: str) -> SelfIdentity:
    """The identity of the mailbox ``account_id``, in one read.

    The label is the display label of ``mailbox_identity.display_labels``,
    the one place that decides a label. The read uses the session of the
    caller, so the tenant bind of that session applies. A row that is not a
    mapping with these names (a hermetic test double) counts as no row.
    """
    rows = (await db.execute(
        text(_MEMBER_MAILBOXES_SQL), {"aid": account_id})).fetchall()
    boxes: list[tuple[str, str, str | None]] = []
    for r in rows or []:
        box_id, address = getattr(r, "id", None), getattr(r, "address", None)
        if isinstance(box_id, str) and isinstance(address, str) and address:
            label = getattr(r, "label", None)
            boxes.append((box_id, address, label if isinstance(label, str) else None))
    if not boxes:
        return SelfIdentity()
    labels = display_labels(boxes)
    want = str(account_id or "").strip().lower()
    own = next(((i, a) for i, a, _ in boxes if i.lower() == want), ("", ""))
    return SelfIdentity(
        address=own[1], label=labels.get(own[0], "") if own[0] else "",
        self_addresses=frozenset(a.strip().lower() for _, a, _ in boxes))


async def resolve_self_addresses(db: Any, account_id: str) -> frozenset[str]:
    """The lower-case address of each mailbox of the member who owns
    ``account_id`` (D-EM-27). Empty when the mailbox row is not visible."""
    return (await resolve_self(db, account_id)).self_addresses


async def proven_own_send(db: Any, account_id: str, message_id: str) -> bool:
    """True when a Sent copy in another mailbox of the member proves that the
    member sent the mail ``message_id`` of ``account_id``.

    The From header alone is not proof, because an outside sender can forge
    it. The cold check skips a mail only with this proof (EM-T8e-1 review
    round 1). Without a Sent copy, for example before the other mailbox
    syncs, the answer is False and the cold check runs as it did before."""
    if not account_id or not message_id:
        return False
    row = (await db.execute(text(_PROVEN_OWN_SEND_SQL),
                            {"aid": account_id, "mid": message_id})).fetchone()
    return row is not None


def own_addresses(
    self_email: str, self_addresses: Iterable[str] = (),
) -> frozenset[str]:
    """``self_email`` and ``self_addresses``, lower case, with no blank entry.

    A caller that has one address still gets the right answer, because the
    set then holds that address only."""
    found = {(a or "").strip().lower() for a in (self_addresses or ())}
    found.add((self_email or "").strip().lower())
    found.discard("")
    return frozenset(found)


def sender_scope(
    from_email: str,
    self_email: str,
    extra_domains: frozenset[str] | set[str] = frozenset(),
    *,
    self_addresses: Iterable[str] = (),
) -> str:
    """Classify a sender's provenance relative to the mailbox owner.

    Returns one of:
    - ``"self"``     — the owner's own address sent it (you personally), or the
      address of another mailbox of the owner (``self_addresses``, D-EM-27).
    - ``"internal"`` — same email domain as the owner, or one of ``extra_domains``
      (your organisation, but not you).
    - ``"external"`` — anyone else.

    Fails SAFE to ``"external"`` on empty/garbage input, so we never suppress a
    genuine receive-category for mail we couldn't identify. ``self_email`` with no
    domain (shouldn't happen) yields same-domain matching off the empty string,
    i.e. only an exact ``self`` match counts.

    ``self_addresses`` is keyword-only and optional, so a caller with ONE
    address (``routes/crm/auto_lead.py``) keeps working unchanged. The
    internal domain stays the domain of ``self_email``, the current mailbox.
    """
    frm = (from_email or "").strip().lower()
    me = (self_email or "").strip().lower()
    if not frm or "@" not in frm:
        return "external"
    if frm in own_addresses(me, self_addresses):
        return "self"
    own_domain = _domain_of(me)
    domains = {d for d in ({own_domain} | {
        (e or "").strip().lower().lstrip("@") for e in extra_domains}) if d}
    return "internal" if (_domain_of(frm) in domains) else "external"


def is_own_mail(
    from_email: str,
    self_email: str,
    extra_domains: frozenset[str] | set[str] = frozenset(),
    *,
    self_addresses: Iterable[str] = (),
) -> bool:
    """True when the sender is you or your organisation (``self``/``internal``) —
    i.e. NOT external mail you received from an outside party."""
    return sender_scope(from_email, self_email, extra_domains,
                        self_addresses=self_addresses) != "external"
