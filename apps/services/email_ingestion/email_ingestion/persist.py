"""Shared persistence for a normalized provider message (C1 consolidation).

ONE ``INSERT ... ON CONFLICT`` for the ``email_messages`` upsert, plus its
attachment metadata. This SQL used to be copy-pasted into four ingest paths — the
manual-sync route (``transport/sync.py``), the background scheduler
(``scheduler.py``), the on-demand history backfill (``core._upsert_message``) and
the inbound SMTP/webhook handler (``inbound.py``). The copies drifted:

* ``unsubscribe_link`` was added to only two of them (a background-synced
  marketing email lost its one-click-unsubscribe link and was Reply-Zero
  classified differently than the same mail pulled by a manual sync);
* the scheduler/webhook stored the body *untruncated* while the sync/backfill
  paths truncated it;
* the backfill clobbered ``snippet`` with an empty re-send while the others
  preserved it.

Consolidating removes the drift surface: a schema/column change now lands once
and every ingest path stays identical. ``email_ingestion`` is the LOWER layer, so
this module imports nothing from the gateway — the gateway (higher layer) imports
DOWN into here (see ``core._upsert_message``).
"""
from __future__ import annotations

import json
import logging
import re
from typing import Any
from uuid import uuid4

from acb_common.pg_text import storable
from sqlalchemy import text

from email_ingestion import html_tier, imap_threads
from email_ingestion.body_backfill import _html_to_text
from email_ingestion.draft_stale import draft_stale_body_on

logger = logging.getLogger(__name__)

# Bound the stored body. Mirrors the gateway read-path caps
# (``core.MAX_BODY_*_BYTES``): a provider that lists headers-only re-sends an
# empty body, and the rare oversized body is capped here so the reading pane's
# "load full message" backfill stays the single escape hatch.
MAX_BODY_TEXT_BYTES = 500 * 1024       # 500 KB
MAX_BODY_HTML_BYTES = 2 * 1024 * 1024  # 2 MB
#: The end of a body that :func:`truncate_body` cut. A reader that writes a
#: stored body back to the provider must treat such a body as absent
#: (WS-17 EM-G3a-f7, ``drafting._html_to_keep``).
TRUNCATION_MARKER = " ... [truncated]"


def truncate_body(value: str | None, max_bytes: int) -> str | None:
    """Truncate UTF-8 text to fit within ``max_bytes``, appending a marker.

    Returns the input unchanged when it already fits (or is falsy — so a ``None``
    ``body_html`` stays ``None``). The trailing ``" ... [truncated]"`` marker lets
    the UI offer a "Load full message" action.
    """
    if not value:
        return value
    encoded = value.encode("utf-8", errors="replace")
    if len(encoded) <= max_bytes:
        return value
    marker = TRUNCATION_MARKER.encode()
    # Back up off any continuation byte so we never split a multi-byte char.
    cut = max_bytes - len(marker)
    while cut > 0 and (encoded[cut] & 0xC0) == 0x80:
        cut -= 1
    return encoded[:cut].decode("utf-8", errors="replace") + marker.decode()


_INSERT = """INSERT INTO email_messages
    (id, account_id, provider_message_id, internet_message_id, thread_id,
     folder, labels, categories, importance,
     from_address, to_addresses,
     cc_addresses, bcc_addresses, subject,
     body_text, body_html, snippet,
     has_attachments, is_read, is_starred, is_flagged,
     unsubscribe_link, received_at, synced_at, invite_tries, thread_refs)
   VALUES
    (:id, :account_id, :provider_id, :internet_message_id, :thread_id,
     :folder, :labels, :categories, :importance,
     :from_addr, :to_addrs,
     :cc_addrs, :bcc_addrs, :subject,
     :body_text, :body_html, :snippet,
     :has_attachments, :is_read, :is_starred, :is_flagged,
     :unsubscribe_link, :received_at, now(), :invite_tries,
     CAST(:thread_refs AS text[]))
"""

#: Task 6416 (``draft_stale.py``): the stored body of a draft goes stale when
#: the member edits it in Outlook, because the list of Graph carries no body.
#: Under ``EMAIL_DRAFT_STALE_BODY_ORGS`` (the ``:draft_stale_clear`` bind),
#: the SET empties the body of a draft when ALL of these hold: the incoming
#: text and HTML are empty, the date is no estimate, and the date moved more
#: than :data:`DRAFT_STALE_MARGIN` past the stored one. The date of an Outlook
#: draft is its last change. The margin absorbs the clock of the provider: a
#: local copy that Metorite saves takes ``clock_timestamp()`` after the
#: provider write, so its own save is no edit. With the bind false, each CASE
#: gives the value of before. The guard compares the same CASE, so a second
#: tick with an equal date writes nothing.
DRAFT_STALE_MARGIN = "interval '10 seconds'"
_DRAFT_STALE = (
    "(:draft_stale_clear AND LOWER(EXCLUDED.folder) IN ('drafts', 'draft') "
    "AND NULLIF(EXCLUDED.body_text, '') IS NULL "
    "AND NULLIF(EXCLUDED.body_html, '') IS NULL "
    "AND NOT :received_at_estimated "
    f"AND EXCLUDED.received_at > email_messages.received_at + {DRAFT_STALE_MARGIN})"
)

# On re-sync, refresh every column from the provider EXCEPT keep an already-stored
# body / snippet / unsubscribe link when the incoming row is empty. Outlook lists
# headers-only (empty body) on every tick, which would otherwise clobber a body
# the user had lazily hydrated or the search backfill had filled.
#
# ``categories`` is the same class of hazard but far more destructive, so it gets
# an explicit opt-in instead of an emptiness check: it is the column the RULE
# ENGINE writes its labels to (Newsletter / Marketing / Notification / …), and
# it is what the Email Cleaner, the category chips and the quick filters all read.
# A provider that simply doesn't report categories (generic IMAP; Gmail before it
# resolved user-label IDs to names) would send ``{}`` on every tick and erase the
# lot — permanently, because ``rules_processed_at`` is already stamped so the
# rules never re-apply. Only a provider that genuinely round-trips labels sets
# ``categories_authoritative``, and only then does an empty array mean "the user
# cleared them". See EmailMessage.categories_authoritative.
#
#: The columns a re-sync refreshes, each with the value the SET writes. ONE
#: list feeds both the SET and the "changed?" guard below, so a column added to
#: one cannot be left out of the other.
_SYNCED_COLUMNS: tuple[tuple[str, str], ...] = (
    ("internet_message_id",
     "COALESCE(EXCLUDED.internet_message_id, email_messages.internet_message_id)"),
    # Task 5648 (§25, D-EM-76): under EMAIL_IMAP_THREADING_ORGS a stored IMAP
    # row keeps its thread. Only the late-parent pull and the re-thread job
    # move it, so a re-sync never splits a joined thread. A row that task
    # 6029 emptied for another mail at its UID has no Message-ID any more, so
    # the new mail takes its own thread and never the thread of the old mail.
    ("thread_id", "CASE WHEN :keep_thread "
                  "AND email_messages.internet_message_id IS NOT NULL "
                  "THEN COALESCE(email_messages.thread_id, EXCLUDED.thread_id) "
                  "ELSE EXCLUDED.thread_id END"),
    ("thread_refs", "COALESCE(EXCLUDED.thread_refs, email_messages.thread_refs)"),
    ("folder", "EXCLUDED.folder"),
    ("labels", "EXCLUDED.labels"),
    ("categories", "CASE WHEN :categories_authoritative "
                   "THEN EXCLUDED.categories "
                   "ELSE email_messages.categories END"),
    ("importance", "EXCLUDED.importance"),
    ("from_address", "EXCLUDED.from_address"),
    ("to_addresses", "EXCLUDED.to_addresses"),
    ("cc_addresses", "EXCLUDED.cc_addresses"),
    ("bcc_addresses", "EXCLUDED.bcc_addresses"),
    ("subject", "EXCLUDED.subject"),
    # A text that `_bodies` made from the HTML (EM-S3) never replaces a stored
    # text that is not empty. A text that the provider sent replaces it, as
    # before. The guard compares this same CASE, so it sees no change.
    ("body_text", f"CASE WHEN {_DRAFT_STALE} THEN '' "
                  "WHEN :body_text_derived "
                  "THEN COALESCE(NULLIF(email_messages.body_text, ''), "
                  "NULLIF(EXCLUDED.body_text, ''), email_messages.body_text) "
                  "ELSE COALESCE(NULLIF(EXCLUDED.body_text, ''), "
                  "email_messages.body_text) END"),
    ("body_html", f"CASE WHEN {_DRAFT_STALE} THEN NULL "
                  "ELSE COALESCE(NULLIF(EXCLUDED.body_html, ''), "
                  "email_messages.body_html) END"),
    ("snippet", "COALESCE(NULLIF(EXCLUDED.snippet, ''), email_messages.snippet)"),
    # Task 6040: a list of Graph gives ``hasAttachments`` false for a mail whose
    # only file is an inline PDF. So a stored file keeps the flag. A draft can
    # lose a file, so its flag follows the provider. The look at the files runs
    # only when the flag would go from true to false.
    ("has_attachments",
     "CASE WHEN email_messages.has_attachments AND NOT EXCLUDED.has_attachments "
     "AND LOWER(EXCLUDED.folder) NOT IN ('drafts', 'draft') "
     "THEN EXISTS (SELECT 1 FROM email_attachments f"
     " WHERE f.message_id = email_messages.id) "
     "ELSE EXCLUDED.has_attachments END"),
    ("is_read", "EXCLUDED.is_read"),
    ("is_starred", "EXCLUDED.is_starred"),
    ("is_flagged", "EXCLUDED.is_flagged"),
    ("unsubscribe_link",
     "COALESCE(EXCLUDED.unsubscribe_link, email_messages.unsubscribe_link)"),
    # DIG-4a (task 5378): a NULL never replaces a stored date, and an
    # estimate (``received_at_estimated``) never replaces one either. A date
    # that the provider gave still replaces it, as before.
    ("received_at", "CASE WHEN :received_at_estimated "
                    "THEN COALESCE(email_messages.received_at, EXCLUDED.received_at) "
                    "ELSE COALESCE(EXCLUDED.received_at, email_messages.received_at) END"),
)

# 🔴 **The "changed?" guard. Measured on production, 2026-10-07.** Without it
# the sync rewrote EVERY listed message on EVERY pass: 915,108 upserts in one
# day, 2.92 M updates and 874 autovacuums on `email_messages` for 39.7 k live
# rows, and 312 MB of a 351 MB database. Each rewrite made a new row version,
# new index entries, and a new TOAST copy of the body. The WAL from that
# starved the IO budget of the instance, and then sign-in timed out.
#
# So the UPDATE runs only when a value the SET would write differs from the
# stored one. The guard compares the stored row with the SAME expressions the
# SET writes, not with raw EXCLUDED values. Outlook lists headers only, so
# `EXCLUDED.body_text` is '' on each tick, and a raw compare would see a change
# on every row and guard nothing.
#
# ⚠️ `updated_at` is NOT in the guard. The SET always writes now() to it, so
# with it in the compare every row differs and the guard does nothing. It now
# moves only when the provider changed the message. Its readers want exactly
# that: `reconcile.py` skips rows written after a sweep started, and the
# drafts lens orders by it. Nothing reads it as "last seen". `synced_at` is
# written on INSERT only, as before.
#
# A skipped row is still LOCKED by ON CONFLICT, so it costs a small WAL lock
# record. It makes no new row version, no dead tuple and no index write.
#
# Fence: tests/unit/test_email_upsert_guard.py (R8, `xmin` on a real database).
_ON_CONFLICT_UPDATE = "".join((
    "\n   ON CONFLICT (account_id, provider_message_id) DO UPDATE SET\n     ",
    ",\n     ".join(f"{col} = {expr}" for col, expr in _SYNCED_COLUMNS),
    ",\n     updated_at = now()",
    "\n   WHERE (",
    ", ".join(f"email_messages.{col}" for col, _ in _SYNCED_COLUMNS),
    ")\n     IS DISTINCT FROM (",
    ", ".join(expr for _, expr in _SYNCED_COLUMNS),
    ")\n",
))

# ── A provider id that names another mail now (task 6029) ───────────────────
# An IMAP server that builds a folder again gives the UIDs to other mails. The
# upsert keeps what a re-sync left empty, so the row of the UID then held the
# NEW mail's subject with the OLD mail's HTML, and a forward sent it out.
#
# So a row with another Message-ID is emptied first. The upsert after it, in
# the same transaction, then writes the new mail and keeps nothing. Only a mail
# with ``provider_id_reusable`` comes here, so Gmail and Outlook never do.
#
# ⚠️ `rules_processed_at` stays. Without it, the rules run again on each mail
# of the rebuilt folder, and a rule can send mail out. Fence: the R8 tests of
# tests/unit/test_email_row_of_another_mail_r8.py.

#: Only two ids of this form say that two mails differ. Python cuts an odd id.
_USABLE_MESSAGE_ID = re.compile(r"<[^<>]+>")

_EMPTY_OTHER_MAIL = """UPDATE email_messages
   SET internet_message_id = NULL, body_text = NULL, body_html = NULL,
       snippet = NULL, unsubscribe_link = NULL, received_at = NULL,
       categories = '{}', snoozed_until = NULL, invite_tries = NULL,
       insights_at = NULL, insights_tries = 0, insights_busy_since = NULL
 WHERE account_id = :account_id AND provider_message_id = :provider_id
   AND internet_message_id ~ '<[^<>]+>' AND internet_message_id <> :imid
 RETURNING id"""

#: What the old mail left on the id of the row. The approve and the undo of a
#: rule run act on the PROVIDER id that the run holds, which names the new mail
#: now. So the run keeps neither id, and one that waits for an answer is closed.
_DROP_OTHER_MAIL = (
    *(f"DELETE FROM {table} WHERE message_id = :id"
      for table in ("email_insights", "email_attachments", "email_embeddings")),
    "UPDATE email_executed_rules SET message_id = NULL, provider_message_id = NULL,"
    " status = CASE WHEN status = 'PENDING' THEN 'SKIPPED' ELSE status END"
    " WHERE message_id = :id",
)


async def _empty_row_of_another_mail(db: Any, account_id: str, msg: Any) -> None:
    """Empty the stored row of *msg*'s provider id when it holds another mail."""
    imid = strip_nul(getattr(msg, "internet_message_id", None) or "")
    if not _USABLE_MESSAGE_ID.search(imid):
        return
    res = await db.execute(text(_EMPTY_OTHER_MAIL), {
        "account_id": account_id, "provider_id": strip_nul(msg.provider_message_id),
        "imid": imid})
    try:
        ids = [row.id for row in res.fetchall()]
    except Exception:  # a test fake with no rows API
        ids = []
    for row_id in ids:
        logger.info("email.row_of_another_mail account=%s", account_id)
        for sql in _DROP_OTHER_MAIL:
            await db.execute(text(sql), {"id": row_id})


# Insert-only: never touch an existing row (inbound SMTP/webhook — the message is
# authoritative on first arrival and later reconciled by the sync paths).
_ON_CONFLICT_NOTHING = (
    "\n   ON CONFLICT (account_id, provider_message_id) DO NOTHING"
)

# A row comes back only when the statement inserted or updated one. The sync
# loop uses that to run its new-mail pipeline only on a real change: it counted
# every listed message before, so the pipeline ran on each 5-minute cycle of
# each mailbox (2026-10-28, about 92,000 sweep reads in nine days).
_RETURNING = "\n   RETURNING id"

#: Task 5779. The one write of an attachment row, for the sync path and the
#: two hydrate paths of the gateway. ``{message_id}`` is the SQL that gives
#: the id of the mail: a bind, or the look-up by provider id.
#:
#: The key is the PART of the mail (``provider_part_id``), never the Gmail
#: ``attachmentId``: Gmail gives a new one on each fetch, so the key of
#: migration 88 never matched, and each re-fetch added a copy.
#:
#: 1. ``hit`` finds the row of this part: a row with this part id, else a
#:    legacy row (NULL part id, from before migration 660) with this handle,
#:    or with this file name and size. ⚠️ An inline file never takes a legacy
#:    row by its name and size (task 6040): that row is an attachment of the
#:    same name and size, and a stored id would then serve other bytes. A file
#:    with no part id at all still does. Else each fetch of it adds a row,
#:    because Gmail gives a new handle each time.
#: 2. ``upd`` writes the part id and the newest handle on that row. It skips
#:    the write when another row of the mail holds the handle, so the 88
#:    index never refuses the statement.
#: 3. The INSERT runs only when no row was found. The bare ``ON CONFLICT DO
#:    NOTHING`` takes a race on either unique index (88 or 660).
_ATTACHMENT_UPSERT_TEMPLATE = """WITH m AS (SELECT {message_id} AS id),
hit AS (
  SELECT x.id
    FROM email_attachments x, m
   WHERE x.message_id = m.id
     AND (x.provider_part_id = CAST(:provider_part_id AS text)
          OR (x.provider_part_id IS NULL
              AND (x.provider_attachment_id = CAST(:provider_attachment_id AS text)
                   OR ((NOT CAST(:inline AS boolean)
                        OR CAST(:provider_part_id AS text) IS NULL)
                       AND x.filename = CAST(:filename AS text)
                       AND x.size_bytes IS NOT DISTINCT FROM
                           CAST(:size_bytes AS bigint)))))
   ORDER BY (x.provider_part_id IS NULL),
            (x.provider_attachment_id IS DISTINCT FROM
             CAST(:provider_attachment_id AS text)),
            x.created_at ASC NULLS LAST, x.id
   LIMIT 1
),
upd AS (
  UPDATE email_attachments ea
     SET provider_part_id = COALESCE(CAST(:provider_part_id AS text),
                                     ea.provider_part_id),
         provider_attachment_id = CAST(:provider_attachment_id AS text)
    FROM hit, m
   WHERE ea.id = hit.id
     AND (ea.provider_part_id IS NULL
          OR ea.provider_part_id = CAST(:provider_part_id AS text))
     -- No dead row when nothing changes (an IMAP or Outlook re-fetch).
     AND (ea.provider_part_id IS DISTINCT FROM
              COALESCE(CAST(:provider_part_id AS text), ea.provider_part_id)
          OR ea.provider_attachment_id IS DISTINCT FROM
              CAST(:provider_attachment_id AS text))
     AND NOT EXISTS (
           SELECT 1 FROM email_attachments y
            WHERE y.message_id = m.id
              AND y.provider_attachment_id = CAST(:provider_attachment_id AS text)
              AND y.id <> ea.id)
  RETURNING ea.id
)
INSERT INTO email_attachments
       (message_id, filename, mime_type, size_bytes, provider_attachment_id,
        provider_part_id)
SELECT m.id, CAST(:filename AS text), CAST(:mime_type AS text),
       CAST(:size_bytes AS bigint), CAST(:provider_attachment_id AS text),
       CAST(:provider_part_id AS text)
  FROM m
 WHERE m.id IS NOT NULL
   AND NOT EXISTS (SELECT 1 FROM hit)
ON CONFLICT DO NOTHING"""

#: The sync path: the mail is found by its provider id.
_ATTACHMENT_INSERT = _ATTACHMENT_UPSERT_TEMPLATE.format(
    message_id="(SELECT id FROM email_messages"
               " WHERE account_id = :account_id"
               " AND provider_message_id = :provider_id)")

#: The hydrate paths of the gateway: the id of the mail is known.
ATTACHMENT_UPSERT_BY_ID = _ATTACHMENT_UPSERT_TEMPLATE.format(
    message_id="CAST(:message_id AS uuid)")


def attachment_params(att: Any) -> dict[str, Any]:
    """The binds of one attachment for :data:`ATTACHMENT_UPSERT_BY_ID` and the
    sync insert. NUL bytes go, because Postgres refuses them in text."""
    part = getattr(att, "provider_part_id", None)
    return {
        "filename": strip_nul(att.filename),
        "mime_type": strip_nul(att.mime_type),
        "size_bytes": att.size_bytes,
        "provider_attachment_id": strip_nul(att.provider_attachment_id),
        "provider_part_id": strip_nul(part) if part is not None else None,
        "inline": bool(getattr(att, "inline", False)),
    }


# Renamed conversation-status labels, canonicalised AT INGEST. On a
# categories-authoritative provider (Outlook) the mirror is overwritten from the
# provider every sync, so a one-time DB rewrite alone would be resurrected by
# the old category still sitting on provider messages — mapping here makes the
# rename stick while the reconciler replaces provider-side labels over time.
_RENAMED_LABELS = {"Reply": "Needs Reply", "To Reply": "Needs Reply",
                   "Actioned": "Done"}


def _canon_categories(cats: Any) -> list:
    # "Uncategorized" is a state (no known label), never a label — if it ever
    # exists provider-side (hand-created, or leaked before the writers guarded
    # it; see gateway core.RESERVED_INDICATORS), drop it at ingest so the
    # indicator can't masquerade as a real category in the mirror.
    return [
        _RENAMED_LABELS.get(c, c) for c in (cats or [])
        if (c or "").strip().lower() != "uncategorized"
    ]


def _bodies(msg: Any) -> tuple[str | None, str | None, bool]:
    """``(body_text, body_html, text_derived)`` to bind, each body cut to its cap.

    🔴 **No cold HTML (WS-17 EM-S3, §14.4.3 item 1).** When
    ``html_tier.drops_html`` is true for the message, the HTML binds as
    ``None``. The INSERT then stores NULL. The SET keeps a stored value
    through its ``COALESCE``, so a re-sync never writes HTML back, and the
    guard of #709 sees no change. This never clears stored HTML. EM-S4 does.
    Before the HTML goes, an empty text is filled from it, so the AI and
    search still read the body (D-EM-48). ``text_derived`` is then true, and
    the SET keeps a stored text that is not empty (fix round 1).
    """
    body_text = truncate_body(msg.body_text, MAX_BODY_TEXT_BYTES)
    body_html = truncate_body(msg.body_html, MAX_BODY_HTML_BYTES)
    derived = False
    if body_html and html_tier.drops_html(msg.received_at):
        if not (body_text or "").strip():
            body_text = truncate_body(_html_to_text(msg.body_html), MAX_BODY_TEXT_BYTES)
            derived = True
        body_html = None
    return body_text, body_html, derived


def strip_nul(value: Any) -> Any:
    """*value* with each character that Postgres refuses removed.

    Task 5395 removed NUL (``\\x00``). Task 5528 removes each lone surrogate
    too, because asyncpg cannot encode one and ``jsonb`` refuses its escape.
    One old mail that held such a character failed a whole download. The
    rule is ``acb_common.pg_text.storable``, with the empty replacement, so
    this module keeps no second copy of it. It walks strings, lists, tuples
    and dicts (keys too), and returns every other value as it is. The persist
    seam applies it to each bound field of a mail, so no provider cleans its
    own text, and a batch writes with no savepoint for each mail."""
    return storable(value, replacement="")


def _message_params(
    account_id: str, msg: Any, *, mark_invite: bool = False,
) -> dict[str, Any]:
    """Bind params for one message row. Attribute access is duck-typed so both the
    provider :class:`EmailMessage` dataclass and the gateway's message model work;
    ``getattr`` guards the fields older/inbound messages may omit."""
    body_text, body_html, text_derived = _bodies(msg)
    params = {
        # Bound for the insert-only path too, as `categories_authoritative` is.
        "body_text_derived": text_derived,
        # DIG-4a: bound for the insert-only path too, as the flag above is.
        "received_at_estimated": bool(getattr(msg, "received_at_estimated", False)),
        # CE-16b: 0 marks a new row whose invite waits. The INSERT is the only
        # writer, so a history replay never marks a mail again.
        "invite_tries": 0 if mark_invite and getattr(msg, "has_invite_part", False)
        else None,
        "id": str(uuid4()),
        "account_id": account_id,
        "provider_id": strip_nul(msg.provider_message_id),
        "internet_message_id": getattr(msg, "internet_message_id", None),
        "thread_id": msg.thread_id,
        # Task 5648: bound for the insert-only path too. ``upsert_message``
        # sets the IMAP thread and ``keep_thread`` under the flag.
        "thread_refs": (list(strip_nul(msg.thread_refs))
                        if getattr(msg, "thread_refs", None) is not None
                        else None),
        "keep_thread": False,
        # Task 6416: bound for the insert-only path too. ``upsert_message``
        # sets it under EMAIL_DRAFT_STALE_BODY_ORGS.
        "draft_stale_clear": False,
        "folder": msg.folder or "INBOX",
        "labels": msg.labels,
        "categories": _canon_categories(getattr(msg, "categories", [])),
        # Opt-in flag guarding the ON CONFLICT categories replace (see above).
        # Bound for the insert-only path too — the param must exist either way.
        "categories_authoritative": bool(
            getattr(msg, "categories_authoritative", False)
        ),
        "importance": getattr(msg, "importance", "normal") or "normal",
        # The four address fields hold objects here. They are cleaned of NUL
        # and turned into JSON text below (task 5395), because the JSON text
        # of a NUL is the escape ``\u0000``, which jsonb refuses.
        "from_addr": {
            "name": msg.from_address.name if msg.from_address else "",
            "email": msg.from_address.email if msg.from_address else "",
        },
        "to_addrs": [{"name": a.name, "email": a.email}
                     for a in msg.to_addresses],
        "cc_addrs": [{"name": a.name, "email": a.email}
                     for a in msg.cc_addresses],
        "bcc_addrs": [{"name": a.name, "email": a.email}
                      for a in msg.bcc_addresses],
        "subject": msg.subject,
        "body_text": body_text,
        "body_html": body_html,
        "snippet": msg.snippet[:200] if msg.snippet else "",
        "has_attachments": msg.has_attachments,
        "is_read": msg.is_read,
        "is_starred": msg.is_starred,
        "is_flagged": msg.is_flagged,
        "unsubscribe_link": getattr(msg, "unsubscribe_link", None),
        "received_at": msg.received_at,
    }
    params = strip_nul(params)
    for key in ("from_addr", "to_addrs", "cc_addrs", "bcc_addrs"):
        params[key] = json.dumps(params[key])
    return params


#: The subject that each parser gives a mail with no subject (Gmail, Outlook,
#: IMAP and the inbound receiver).
NO_SUBJECT = "(no subject)"

#: The class key of a refused message. It is also a class of §24.2.
EMPTY_SHELL = "empty_shell"


def refusal_class(msg: Any) -> str | None:
    """The class key when :func:`upsert_message` refuses *msg*, else None.

    DIG-1 (task 5252, ``email_app_master_plan.md`` §24.4). A message is an
    empty shell when ALL of these are true: ``received_at`` is None, the
    ``internet_message_id`` is empty, the sender address is empty, the
    subject is empty or ``(no subject)``, ``body_text``, ``body_html`` and
    ``snippet`` are each empty, no recipient (To, Cc or Bcc) has an
    address, and the message has no attachment (``attachments`` and
    ``has_attachments``). One field with a value keeps the message, so a
    real draft passes. The rule reads no provider and no id
    form. It is pure: it reads only the attributes of *msg*."""
    if getattr(msg, "received_at", None) is not None:
        return None
    if getattr(msg, "internet_message_id", None):
        return None
    sender = getattr(msg, "from_address", None)
    if sender is not None and getattr(sender, "email", None):
        return None
    if getattr(msg, "subject", None) not in (None, "", NO_SUBJECT):
        return None
    for field in ("body_text", "body_html", "snippet"):
        if getattr(msg, field, None):
            return None
    for field in ("to_addresses", "cc_addresses", "bcc_addresses"):
        if any(getattr(a, "email", None)
               for a in (getattr(msg, field, None) or [])):
            return None
    if getattr(msg, "attachments", None) or getattr(msg, "has_attachments", False):
        return None
    return EMPTY_SHELL


async def upsert_message(
    db: Any, account_id: str, msg: Any, *, on_conflict: str = "update",
    reclaim: bool = False, mark_invite: bool = False,
) -> bool:
    """Insert or update one normalized provider message + its attachment metadata.

    Returns True when it inserted or updated the message row, and False when
    the row was already current (the guard skipped it) or ``DO NOTHING`` hit.
    It also returns False, and runs no SQL, for an empty shell
    (:func:`refusal_class`, DIG-1). A refusal never raises.

    The single ingest write path shared by manual sync, the background scheduler,
    the history backfill and the inbound handler.

    * ``mark_invite`` marks a NEW row that holds a calendar invite
      (CE-16b, ``mail_invites``). Only the sync passes it.
    * ``on_conflict="update"`` (default) refreshes an existing row, preserving a
      non-empty stored body / snippet / unsubscribe link.
    * ``on_conflict="nothing"`` inserts brand-new mail only and never touches an
      existing row (inbound SMTP/webhook).
    * ``reclaim=True`` runs the re-key reclaim below, on the update path only.
      Pass the ``REKEYS_MESSAGE_IDS`` attribute of the provider. The default
      is false, so a caller that does not name it never moves a row (D-EM-34).

    The caller owns the transaction (``db.commit()``).
    """
    # Provider re-key dedupe: Outlook changes provider_message_id when a message
    # moves folders, so the same logical message arrives under a new id and would
    # INSERT a duplicate ghost. Before inserting, reclaim the existing row for
    # this stable Message-ID by pointing it at the new provider id; the upsert
    # below then conflicts on (account_id, new id) and refreshes it in place, so
    # the message keeps its ONE row — categories and the rules_processed_at
    # watermark ride along, and it is not re-classified.
    #
    # Guarded to be collision-free on the hot path: rename ONLY when exactly one
    # row carries this id and nothing already holds the new provider id, so the
    # UPDATE can never collapse two rows onto the same (account_id, provider id)
    # and trip its unique index. A rare pre-existing multi-ghost (both rows
    # already carrying the id) is left untouched for the one-off merge pass.
    #
    # The gate (WS-17 EM-G1, D-EM-34): the reclaim runs only when the caller
    # passes ``reclaim=True``, which is the ``REKEYS_MESSAGE_IDS`` attribute of
    # its provider. Only Outlook sets it. Gmail never changes an id, and two
    # Gmail messages can hold one Message-ID (a list copy and a direct copy of
    # one mail). Without the gate, the second one would take the row of the
    # first, and the row would swap its id at each sync (GM-2). Known limit
    # EM-G1-f1: on Outlook, the Sent copy and the Inbox copy of a mail that a
    # member sends to their own address hold one Message-ID, so this folds them.
    if getattr(msg, "update_only", False):
        return await _update_known_state(db, account_id, msg)

    # DIG-1 (task 5252, §24.4): an empty shell adds no row, for each
    # provider. It comes after the stub branch, so an Outlook stub keeps its
    # state write. It comes before the reclaim, so a refused shell never
    # re-keys a row and never writes an attachment.
    refused = refusal_class(msg)
    if refused is not None:
        logger.info("email.upsert_refused account=%s class=%s",
                    account_id, refused)
        return False

    imid = getattr(msg, "internet_message_id", None)
    if reclaim and on_conflict == "update" and imid:
        await db.execute(text(
            "UPDATE email_messages SET provider_message_id = :new_pmid, "
            "updated_at = now() "
            "WHERE account_id = :aid AND internet_message_id = :imid "
            "  AND provider_message_id <> :new_pmid "
            "  AND NOT EXISTS (SELECT 1 FROM email_messages e "
            "        WHERE e.account_id = :aid "
            "          AND e.provider_message_id = :new_pmid) "
            "  AND (SELECT COUNT(*) FROM email_messages c "
            "        WHERE c.account_id = :aid "
            "          AND c.internet_message_id = :imid) = 1"),
            {"new_pmid": strip_nul(msg.provider_message_id), "aid": account_id,
             "imid": strip_nul(imid)})

    if on_conflict == "update" and getattr(msg, "provider_id_reusable", False) is True:
        await _empty_row_of_another_mail(db, account_id, msg)

    params = _message_params(account_id, msg, mark_invite=mark_invite)
    # Task 5648 (§25, D-EM-76): the thread of an IMAP mail is the root of its
    # conversation. Only the IMAP parse sets ``thread_refs``.
    own = None
    threaded = params["thread_refs"] is not None and imap_threads.imap_threading_on()
    if threaded:
        # Review P2 (2026-12-17): the cleaned id, so a NUL never reaches
        # a thread key (tasks 5395 and 5528).
        own = imap_threads.own_ref(params["internet_message_id"])
        params["thread_id"] = await imap_threads.key_for(
            db, account_id, own, params["thread_refs"], params["thread_id"])
        params["keep_thread"] = True
    # Task 6416: the org is the bound tenant of the sync, never an input.
    params["draft_stale_clear"] = draft_stale_body_on()
    conflict = _ON_CONFLICT_UPDATE if on_conflict == "update" else _ON_CONFLICT_NOTHING
    res = await db.execute(text(_INSERT + conflict + _RETURNING), params)
    written = _returned_a_row(res)
    if threaded and written:
        await imap_threads.pull_late_replies(
            db, account_id, params["provider_id"], own)
    for att in msg.attachments:
        await db.execute(
            text(_ATTACHMENT_INSERT),
            {
                "account_id": account_id,
                "provider_id": strip_nul(msg.provider_message_id),
                **attachment_params(att),
            },
        )
    return written


#: Task 5248. The one write of an ``update_only`` item: it changes the state
#: fields that the item carries on a stored row, and it never inserts. A NULL
#: bind keeps the stored value. The guard skips a row that is current.
_UPDATE_KNOWN_STATE = """UPDATE email_messages
   SET is_read = COALESCE(CAST(:is_read AS boolean), is_read),
       is_flagged = COALESCE(CAST(:is_flagged AS boolean), is_flagged),
       updated_at = now()
 WHERE account_id = :account_id AND provider_message_id = :provider_id
   AND (is_read, is_flagged) IS DISTINCT FROM
       (COALESCE(CAST(:is_read AS boolean), is_read),
        COALESCE(CAST(:is_flagged AS boolean), is_flagged))
 RETURNING id"""


async def _update_known_state(db: Any, account_id: str, msg: Any) -> bool:
    """Write an ``update_only`` item (task 5248). True when a row changed.

    The Outlook parse marks an item with no ``receivedDateTime`` and no
    ``internetMessageId``, or with an id in the EWS alphabet. Such an item
    once became an empty row with no date, which sorted first in the list.
    Now it adds no row. When it carries ``isRead`` or ``flag``, it updates
    a row that is already stored under its id, and nothing else. The log
    line holds the account and the reason, and no value of the mail."""
    state = dict(getattr(msg, "known_state", None) or {})
    logger.info("email.upsert_insert_refused account=%s state_fields=%d",
                account_id, len(state))
    if not state:
        return False
    res = await db.execute(text(_UPDATE_KNOWN_STATE), {
        "account_id": account_id,
        "provider_id": strip_nul(msg.provider_message_id),
        "is_read": state.get("is_read"),
        "is_flagged": state.get("is_flagged"),
    })
    return _returned_a_row(res)


def _returned_a_row(res: Any) -> bool:
    """True when the upsert returned its row: it inserted or updated one.

    The guard of ``_ON_CONFLICT_UPDATE`` and ``DO NOTHING`` return no row
    when they skip. A result with no rows API (a test fake) counts as
    written, so a caller never misses a change because of it."""
    try:
        return res.first() is not None
    except Exception:  # noqa: BLE001
        return True
