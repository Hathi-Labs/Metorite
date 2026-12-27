"""Transport · search — reliable, ranked full-text search across ALL email.

This is the dedicated search surface (``GET /email/search``), distinct from the
folder-oriented ``/email/messages`` list:

  • It searches the WHOLE message — subject + body_text + sender name + email —
    through the stored vector ``em.fts`` (migration 314). Under FORCE RLS no
    index serves the app role, so a cheap test of each row is the speed-up.
  • It ranks by relevance (``ts_rank_cd``), not just recency, so the best match
    surfaces first — with recency as the tie-break.
  • It searches ACROSS folders and (optionally) across all of the user's
    accounts by default — "search all emails" means all of them, not just the
    open inbox.
  • It returns a highlighted snippet (``ts_headline``) so the UI can show WHY a
    message matched.
  • It accepts ``websearch_to_tsquery`` syntax: bare words are AND-ed, "quoted
    phrases" match adjacency, ``OR`` unions, and a leading ``-`` excludes — the
    grammar users already expect from web search.

The additive filters (folder, date range, read/starred/attachments, sender
category) mirror ``/email/messages`` so search composes with filtering.

``q`` is OPTIONAL: this is the whole query surface, not just the text one. The
UI's search bar composes a text query with closable filter pills (tags, from/to,
unread/starred/attachments), and a pills-only search — "show me everything
tagged Newsletter" with no words typed — is a first-class case. With no ``q``
the FTS predicate is simply skipped and results come back recency-ordered
(there is no relevance to rank by); every other filter applies identically. A
call with neither ``q`` nor any filter is just a folder listing.

Phase 2 (semantic re-ranking over pgvector embeddings) layers ON TOP of this via
``hybrid=true`` — see ``semantic.py``. With semantics off, this endpoint is a
complete, reliable lexical search on its own.

**Find by meaning** (MIQ-5a, task 5690, ``mail_intelligence.md`` §5.4). With
``EMAIL_SEARCH_MEANING_ORGS`` on for the org, ``hybrid`` with words no longer
re-orders the keyword hits by the 0.5 blend. The keyword half is the plain
lexical read, so the FS-2 windows and the FS-5b index stay open to it. Page 1
then adds the nearest mail of the same scope (the mailboxes, the folder and
every filter) and fuses the two lists by reciprocal rank, as company search
does (``kb_index.query.rrf_scores``). A hit that does not match all the
words carries ``related: true``. A search with a leading ``-`` gets no hit by
meaning (:func:`_excludes`). See :func:`_add_meaning`. With the flag
off, the answer is the one of before, byte for byte.
"""

from __future__ import annotations

import asyncio
import functools
import re
import time
from contextlib import asynccontextmanager
from typing import Any

from acb_auth import UserContext, get_current_user
from acb_common import get_logger
from acb_common.db import current_tenant, statement_ms
from acb_common.email_search_meaning_flag import (
    email_search_meaning_on,
    email_search_meaning_ready,
)
from fastapi import Depends, Query
from gateway.routes.email.account_ref import resolve_account_filter
from gateway.routes.email.core import (
    KNOWN_LABELS_LOWER,
    NOT_OUTBOUND_SQL,
    UNCATEGORIZED_SQL,
    _account_scope,
    _owned_accounts_sql,
    _row_to_message,
    _tenant_session,
    folder_scope,
    router,
)
from gateway.routes.email.transport.fts_index import narrow_to_index
from gateway.routes.email.transport.messages import _also_in_by_message
from gateway.routes.email.transport.recipient_filters import (
    attachment_name_clause,
    recipient_clause,
)
from gateway.routes.email.transport.windows import read_windowed, windows_allowed
from sqlalchemy import text

_log = get_logger("gateway.email.search")

# The tsvector expression — MUST stay byte-for-byte identical to the trigger of
# migration 314, which fills ``em.fts`` with it. ``backfill_fts`` below writes
# it too. No index holds it: under FORCE RLS the app role cannot use an
# expression index (``docs/rls_and_indexes.md``), and ``_FTS_MATCH`` is not
# this expression. So ``email_messages_drop_fts_gin`` (FS-4, task 5831)
# dropped the GIN index of migration 72. The search reads ``_FTS_MATCH``.
_FTS_VECTOR = (
    "to_tsvector('english', "
    "coalesce(em.subject,'') || ' ' || "
    "coalesce(em.body_text,'') || ' ' || "
    "coalesce(em.from_address->>'name','') || ' ' || "
    "coalesce(em.from_address->>'email',''))"
)

# What the match and the rank read (WS-KG KG-3a, migration 314). The stored
# column first, and the expression for a row that the backfill has not
# reached. Under FORCE RLS no index serves the app role
# (``docs/rls_and_indexes.md``), so the cost of the test of each row is the
# cost of the search. A stored vector is cheap, and the expression parses the
# whole body. The trigger of 314 keeps the column equal to the expression, so
# a row gives the same answer either way.
_FTS_MATCH = f"COALESCE(em.fts, {_FTS_VECTOR})"

# What the highlighter runs over — subject + body only (sender is shown
# separately on the card, no need to highlight it inside the snippet).
_HEADLINE_SOURCE = (
    "coalesce(em.subject,'') || ' — ' || coalesce(em.body_text, em.snippet, '')"
)


def _parse_dt(value: str | None) -> Any:
    if not value:
        return None
    try:
        from datetime import datetime
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except Exception:
        return None


def _tag_filters(
    where: list[str], params: dict[str, Any],
    label: str | None, labels: list[str] | None,
) -> None:
    """AND one predicate per tag pill.

    ``label`` (single, legacy) and ``labels`` (the pills) are both matched against
    user labels OR assigned categories, so a rule-engine tag ("Newsletter",
    "Reply") and a user's own label are searchable the same way. Stacked pills
    AND together — each narrows the result set, which is how a row of filter
    chips reads."""
    tags = [t for t in ([label] if label else []) + (labels or []) if t and t.strip()]
    for i, tag in enumerate(tags):
        key = f"tag_{i}"
        # Case- and whitespace-insensitive. The rule engine stores the rule's
        # label VERBATIM, so an exact `= ANY(...)` silently returned nothing
        # whenever a rule's name differed by case or a stray space — the same
        # trap the Email Cleaner's own tally already had to fix, which is why
        # this is normalised in both places rather than trusted at one.
        where.append(
            f"(EXISTS (SELECT 1 FROM unnest(COALESCE(em.labels, '{{}}')) AS l"
            f" WHERE LOWER(TRIM(l)) = :{key})"
            f" OR EXISTS (SELECT 1 FROM unnest(COALESCE(em.categories, '{{}}'))"
            f" AS c WHERE LOWER(TRIM(c)) = :{key}))")
        params[key] = tag.strip().lower()


def _address_filters(
    where: list[str], params: dict[str, Any],
    from_addr: str | None, to_addr: str | None,
) -> None:
    """``from:``/``to:`` pills — substring match on an address or display name."""
    if from_addr:
        where.append("(LOWER(em.from_address->>'email') LIKE :from_addr"
                     " OR LOWER(em.from_address->>'name') LIKE :from_addr)")
        params["from_addr"] = f"%{from_addr.strip().lower()}%"
    clause = recipient_clause(params, to_addr)
    if clause:
        # Cc counts as "to": a user looking for mail addressed to someone means
        # it, whichever header carried them.
        where.append(clause)


def _state_filters(
    where: list[str], params: dict[str, Any], flags: dict[str, Any],
) -> None:
    """Date-range, read/starred/attachment and sender-category filters — the
    additive predicates shared with ``/email/messages``."""
    dt_after = _parse_dt(flags.get("received_after"))
    dt_before = _parse_dt(flags.get("received_before"))
    if dt_after is not None:
        where.append("em.received_at >= :received_after")
        params["received_after"] = dt_after
    if dt_before is not None:
        where.append("em.received_at <= :received_before")
        params["received_before"] = dt_before
    for col in ("is_read", "is_starred", "has_attachments"):
        if flags.get(col) is not None:
            where.append(f"em.{col} = :{col}")
            params[col] = flags[col]
    if flags.get("sender_category"):
        where.append("EXISTS (SELECT 1 FROM email_senders se "
                     "WHERE se.account_id = em.account_id "
                     "AND LOWER(se.email) = LOWER(em.from_address->>'email') "
                     "AND LOWER(se.category) = LOWER(:sender_category))")
        params["sender_category"] = flags["sender_category"]
    if flags.get("importance"):
        # Provider importance ('high'/'normal'/'low') — "show me what senders
        # flagged important". Case-insensitive so a stored 'High' still matches.
        where.append("LOWER(em.importance) = LOWER(:importance)")
        params["importance"] = flags["importance"]


# ── The text query: prefix forms and the broader retry ──────────────────────

_WORD = re.compile(r"[^\W_]+")
_MAX_WORDS = 8


def _excludes(q: str) -> bool:
    """True when *q* has a leading ``-``: the member keeps a word out.

    Postgres also reads the ``-`` right after a closing quote as one
    (``"blade edges"-acme``)."""
    return re.search(r'(?:^|[\s"])-', q) is not None


def _bare_words(q: str) -> list[str]:
    """The words of a bare-word query, each cut to letters and digits.

    A query with a websearch operator (a quote, ``or``, a leading ``-``) has no
    bare words: it keeps its ``websearch_to_tsquery`` meaning. A word holds
    letters and digits only, so no input can raise a tsquery syntax error.
    """
    if '"' in q or _excludes(q) or re.search(
            r"(?:^|\s)or(?:\s|$)", q, re.IGNORECASE):
        return []
    return _WORD.findall(q)[:_MAX_WORDS]


def _broadenable(q: str) -> bool:
    return len(_bare_words(q)) >= 2


def _tsquery_sql(params: dict[str, Any], q: str, broadened: bool) -> tuple[str, str]:
    """The tsquery SQL for the match, and for the rank and the highlight.

    Normal: ``websearch_to_tsquery(q) || (w1:* & w2:*)``, so "Aroh" finds a mail
    that holds only the token ``aroh.si``. A mail that the websearch query
    matches keeps its old rank and highlight. The rest use the prefix query.
    Broadened: ``w1:* | w2:*`` only. Each prefix form binds as a parameter.
    """
    ws = "websearch_to_tsquery('english', :q)"
    words = _bare_words(q)
    if not words:
        return ws, ws
    if broadened:
        params["por"] = " | ".join(f"{w}:*" for w in words)
        both = "to_tsquery('english', :por)"
        return both, both
    params["pand"] = " & ".join(f"{w}:*" for w in words)
    prefix = "to_tsquery('english', :pand)"
    return (f"({ws} || {prefix})",
            f"(CASE WHEN {_FTS_MATCH} @@ {ws} THEN {ws} ELSE {prefix} END)")


#: Where the page SQL takes the clause of one window (FS-2).
_WINDOW_MARK = "/*window*/"


def _with_window(page_sql: str, extra: str) -> str:
    """*page_sql* with the clause of one window of ``received_at``."""
    return page_sql.replace(_WINDOW_MARK, f" AND {extra}")


@router.get("/search")
async def search_messages(
    q: str | None = Query(
        None, description="Search text (websearch syntax); omit for filters-only"),
    account_id: str | None = Query(None, description="Limit to one account"),
    folder: str | None = Query(
        None, description="Scope: a folder key, 'all', or 'starred'"),
    label: str | None = Query(None),
    labels: list[str] | None = Query(
        None, description="Tag pills — repeatable; a message must carry ALL"),
    uncategorized: bool = Query(
        False, description="Only mail carrying none of the rule-engine labels"),
    from_addr: str | None = Query(
        None, description="Substring match on the sender name or address"),
    to_addr: str | None = Query(
        None, description="Substring match on any To/Cc recipient"),
    received_after: str | None = Query(None),
    received_before: str | None = Query(None),
    is_read: bool | None = Query(None),
    is_starred: bool | None = Query(None),
    has_attachments: bool | None = Query(None),
    sender_category: str | None = Query(None),
    attachment_name: str | None = Query(
        None, description="Substring match on a file name of the message"),
    importance: str | None = Query(
        None, description="Provider importance: high | normal | low"),
    # APR-4 (task 6427): only the mail of marked Needs Reply threads. Empty
    # for an org that EMAIL_APPROVAL_ASK_ORGS does not list. A plain
    # default, so a direct call that leaves it out gets False.
    approval: bool = False,
    hybrid: bool = Query(
        False, description="Blend semantic (vector) similarity into the ranking"),
    light: bool = Query(
        False,
        description="Omit message bodies — for callers that only render "
                    "subject/snippet (list rows). Cuts the payload by orders "
                    "of magnitude on HTML-heavy mail."),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    broaden: bool = Query(
        True,
        description="When 2 or more bare words find no mail on page 1, search "
                    "again with ANY word and answer ``broadened: true``. "
                    "Company retrieval sets it False: KR-ZERO broadens there."),
    with_total: bool = Query(
        True,
        description="Count every match for ``total``. Company retrieval sets "
                    "it False: it reads one page and never the count."),
    user: UserContext = Depends(get_current_user),
    # FS-2 (task 5829). A plain default. Only the chat's `query_inbox` with
    # `everywhere=true` sends it, and only an org of MAIL_SEARCH_WINDOWS_ORGS
    # takes the path (`transport/windows.py`).
    newest_first_budget_ms: int = 0,
):
    """Ranked search over the user's email — the query surface behind the search
    bar. Returns messages each with a ``rank`` and a highlighted ``highlight``
    snippet, plus ``total`` for paging.

    ``q`` is optional: with search text, results are relevance-ranked; with only
    filters (tag pills, from/to, unread/…), the text predicate is skipped and
    results come back newest-first. ``folder`` scopes the search — a folder key,
    ``all`` (everything but junk/trash), or ``starred``; omit it to span every
    folder. Unless ``account_id`` narrows it, the search spans all the user's
    accounts, except a mailbox that the member keeps separate (EM-T8g-1)."""
    # MIQ-5a: with EMAIL_SEARCH_MEANING_ORGS on, `hybrid` with words adds the
    # nearest mail on page 1 (`_add_meaning`), and the 0.5 blend is off on
    # every page, so the pages keep one keyword order. The blend is off for
    # each org of the flag, also with EMAIL_SEMANTIC_SEARCH_ENABLED off, so a
    # call that gains no hit by meaning keeps the windows and the index. Off,
    # `blend` is `hybrid` and each statement below is the one of before.
    meaning = _meaning_wanted(hybrid, q, user)
    blend = hybrid and not email_search_meaning_on(getattr(user, "organization_id", None))
    async with _tenant_session() as db:
        uid = user.email or "anonymous"
        account_id = await resolve_account_filter(db, account_id, uid)
        text_q = (q or "").strip()
        broadened = False
        began = time.monotonic()
        for attempt in (0, 1):
            params: dict[str, Any] = {"uid": uid, "q": text_q}
            match_q, rank_q = _tsquery_sql(params, text_q, broadened)

            # Search in All inboxes leaves out a separate mailbox. Its own
            # account_id still searches it (EM-T8g-1, D-EM-30).
            where = [_account_scope(account_id, params, pooled_only=True, level="read")]
            # Filters-only search: no text ⇒ no FTS predicate and nothing to rank.
            fts_clause = f"{_FTS_MATCH} @@ {match_q}"
            if text_q:
                where.append(fts_clause)

            # Search is the one place "all" spans sent mail too: the browse view
            # excludes it (All shows what arrived), but "what did I tell them?" is
            # a routine search, and a scope labelled "All folders" that skipped the
            # user's own replies would quietly fail the query it exists to serve.
            folder_sql = folder_scope(folder, params, include_sent=True)
            if folder_sql:
                where.append(folder_sql)
            _tag_filters(where, params, label, labels)
            if uncategorized:
                # The complement of every tag pill. Defined in core so the inbox
                # chip and the Email Cleaner's Uncategorized tab mean the same mail.
                where.append(UNCATEGORIZED_SQL)
                params["known_labels"] = KNOWN_LABELS_LOWER
            _address_filters(where, params, from_addr, to_addr)
            if clause := attachment_name_clause(params, attachment_name):
                where.append(clause)
            _state_filters(where, params, {
                "received_after": received_after,
                "received_before": received_before,
                "is_read": is_read,
                "is_starred": is_starred,
                "has_attachments": has_attachments,
                "sender_category": sender_category,
                "importance": importance,
            })
            if approval:
                # APR-4 (§26.4 item 5): the clause of the list, from its one
                # home. No mail for an org that the flag does not list.
                from gateway.routes.email.automation.approval_ask import (
                    filter_clause,
                )

                where.append(filter_clause())
            # MIQ-5a: the scope of the vector half. Every clause but the
            # keyword match, taken before the FS-5b clause of the index ids.
            scope_where = [c for c in where if c is not fts_clause]
            # FS-5b (task 5873, D264): with MAIL_SEARCH_INDEX_ORGS, a text
            # query takes its candidates from the GIN index of migration 671,
            # through the one SECURITY DEFINER function of 670. It gives the
            # function this attempt's own match (`match_q`), so the prefix
            # form and the broadened retry keep their meaning. The SQL below
            # stays as it is, with one more clause. A cut or failed list
            # keeps the old read.
            indexed = await narrow_to_index(
                db, where, params,
                organization_id=getattr(user, "organization_id", None),
                uid=uid, account_id=account_id, pooled_only=True,
                tsquery_sql=None if blend or not text_q else match_q,
                received_after=_parse_dt(received_after),
                received_before=_parse_dt(received_before))

            where_sql = " AND ".join(where)

            # The count visits every match. The Email app shows it, so it is on by
            # default. Company retrieval turns it off (WS-KG KG-3a): it reads k
            # hits, and the count doubled the time of each search. Off, ``total``
            # is None.
            # FS-2: a chat read of a text query goes in windows of received_at,
            # newest first (best match first inside each window), so the read
            # uses the index and ends in a time budget. It reads no COUNT.
            # FS-5b: a read with the full list of index ids needs no windows.
            windowed = (
                bool(text_q) and newest_first_budget_ms > 0 and not blend
                and not indexed
                and windows_allowed(getattr(user, "organization_id", None)))
            total: int | None = None
            if with_total and not windowed:
                total = (await db.execute(text(
                    f"SELECT COUNT(*) FROM email_messages em WHERE {where_sql}"
                ), params)).scalar() or 0

            params["limit"] = page_size
            params["offset"] = (page - 1) * page_size

            # Hybrid re-ranking (Phase 2, opt-in): when requested AND semantic search
            # is enabled AND the query embeds, blend the lexical rank with cosine
            # similarity to the query vector. Recall stays LEXICAL — every FTS match
            # is still returned; hybrid only re-ORDERS them by semantic closeness, so
            # a reliability-first search never drops a keyword hit. If the query can't
            # be embedded (flag off, embed error), we fall through to pure lexical.
            semantic_select = "0.0 AS sim"
            # Filters-only: nothing to rank against, so newest-first is the only
            # meaningful order (and hybrid re-ranking has no query to embed).
            # DIG-3: NULLS LAST, so a mail with no date never leads the list.
            order_sql = ("rank DESC, em.received_at DESC NULLS LAST, em.id DESC"
                         if text_q else "em.received_at DESC NULLS LAST, em.id DESC")
            join_sql = ""
            if blend and text_q:
                qvec = None
                try:
                    from email_ingestion.email_embeddings import embed_query
                    qvec = await embed_query(text_q)
                except Exception:
                    qvec = None
                if qvec is not None:
                    params["qvec"] = "[" + ",".join(f"{x:.7f}" for x in qvec) + "]"
                    # 0.5·lexical (capped to 1) + 0.5·cosine-similarity. A message
                    # with no embedding yet (sim NULL → 0) still ranks on its lexical
                    # score, so unembedded mail is never hidden.
                    join_sql = ("LEFT JOIN email_embeddings ee "
                                "ON ee.message_id = em.id")
                    semantic_select = (
                        "COALESCE(1 - (ee.embedding <=> CAST(:qvec AS vector)), 0)"
                        " AS sim")
                    order_sql = (
                        "(LEAST(ts_rank_cd(" + _FTS_MATCH +
                        ", " + rank_q + "), 1.0) * 0.5"
                        " + COALESCE(1 - (ee.embedding <=> CAST(:qvec AS vector)),"
                        " 0) * 0.5) DESC, em.received_at DESC NULLS LAST, em.id DESC")

            # ts_rank_cd rewards cover density (matches close together rank higher);
            # recency breaks ties so equally-relevant hits surface newest-first.
            # With no search text there is nothing to rank or highlight: ts_headline
            # against an empty tsquery would return the head of the body with no
            # <mark> in it, which the list would render as a "match" snippet that
            # matched nothing. Emit an empty highlight instead so the card falls back
            # to its normal preview.
            rank_select = (f"ts_rank_cd({_FTS_MATCH},"
                           f" {rank_q}) AS rank"
                           if text_q else "0.0 AS rank")
            headline_select = (
                f"""ts_headline('english', {_HEADLINE_SOURCE},
                        {rank_q},
                        'StartSel=<mark>, StopSel=</mark>, MaxFragments=2, '
                        'MaxWords=18, MinWords=5, FragmentDelimiter=" … "'
                    ) AS highlight"""
                if text_q else "'' AS highlight")
            # ``light``: keep the SELECT's SHAPE (every consumer, _row_to_message
            # included, reads these two columns) but return empty bodies. A list row
            # renders subject + snippet only, so shipping body_html for 25 marketing
            # mails was megabytes of HTML parsed on the main thread and then thrown
            # away — the Email Cleaner's sender drill-down froze the page on it.
            body_select = (
                "'' AS body_text, NULL AS body_html" if light
                else "em.body_text, em.body_html")
            page_sql = f"""SELECT em.id, em.provider_message_id, em.thread_id,
                           em.account_id, em.folder, em.labels,
                           em.from_address, em.to_addresses,
                           em.cc_addresses, em.bcc_addresses,
                           em.subject, {body_select},
                           em.snippet, em.has_attachments,
                           em.is_read, em.is_starred, em.is_flagged,
                           em.importance, em.categories,
                           em.received_at, em.synced_at,
                           {rank_select},
                           {semantic_select},
                           {headline_select}
                      FROM email_messages em
                      {join_sql}
                     WHERE {where_sql}{_WINDOW_MARK}
                     ORDER BY {order_sql}
                     LIMIT :limit OFFSET :offset"""
            sql_for = functools.partial(_with_window, page_sql)

            window_meta: dict[str, Any] = {}
            if windowed:
                rows, total, window_meta = await read_windowed(
                    db, sql_for=sql_for, params=params,
                    ranked=True,
                    offset=params["offset"], page_size=page_size,
                    # The second try spends what the first left of the budget.
                    budget_ms=newest_first_budget_ms - int((time.monotonic() - began) * 1000))
                rows = list(rows)
            else:
                rows = (await db.execute(text(page_sql.replace(_WINDOW_MARK, "")), params)).fetchall()
            # Criterion 3: no mail holds every word, so search again with ANY.
            # A windowed read that the budget cut short found no mail yet, but
            # it did not read the whole mailbox, so a second read would only
            # spend the budget again.
            if (attempt == 0 and broaden is not False and page == 1 and not rows
                    and _broadenable(text_q)
                    and (not windowed or window_meta.get("total_exact"))):
                broadened = True
                continue
            break

        # "Also in" (EM-T8g-3 item 1): one read for the page, as in the list.
        also_in = await _also_in_by_message(db, [row.id for row in rows], uid)

        emails_out = []
        for row in rows:
            m = _row_to_message(row)
            if light:
                # The light read selects `NULL AS body_html`, so the row
                # cannot say where its HTML is (EM-S1 fix round 1).
                m.html_remote = False
            d = m.model_dump()
            d["rank"] = float(getattr(row, "rank", 0.0) or 0.0)
            d["sim"] = float(getattr(row, "sim", 0.0) or 0.0)
            d["highlight"] = getattr(row, "highlight", "") or ""
            d["thread_count"] = 1
            d["also_in"] = also_in.get(m.id, [])
            emails_out.append(d)

        answer = {
            "emails": emails_out,
            "total": total,
            "page": page,
            "page_size": page_size,
            "query": text_q,
            "hybrid": bool(join_sql),
            "broadened": broadened,
            **{k: v for k, v in window_meta.items() if k != "windows_run"},
        }
        # MIQ-5a: page 1 only. The related hits are not paged.
        near_scope = await _near_scope(
            db, account_id, scope_where, params, wanted=meaning and page == 1)
    await _add_meaning(
        answer, user=user, words=text_q, match_q=match_q, scope=near_scope,
        light=light, k=max(1, min(MEANING_HITS, page_size)))
    return answer


# ── Find by meaning in the search of the Email app (MIQ-5a, task 5690) ──────

#: The most hits by meaning that page 1 adds to the keyword hits.
MEANING_HITS = 10
#: Seconds the embed of the query may take. The budget of the one embed of a
#: company-search turn (``retrieval.company.EMBED_BUDGET_S``).
MEANING_EMBED_S = 2.5


def _meaning_wanted(hybrid: bool, q: str | None, user: UserContext) -> bool:
    """True when this search adds hits by meaning: ``hybrid``, words, no
    excluded word, and :func:`meaning_allowed` for the org of the session.

    A related hit is a mail that the keyword query does not match. With
    ``invoice -acme``, an Acme invoice is such a mail, so the exclusion would
    bring back the mail that it keeps out (:func:`_excludes`). A quote and
    ``or`` exclude nothing, so they keep the hits by meaning.
    """
    return bool(hybrid and (q or "").strip() and not _excludes(q or "")
                and meaning_allowed(getattr(user, "organization_id", None)))


def meaning_allowed(organization_id: str | None) -> bool:
    """True when the search may add hits by meaning for the org (MIQ-5a).

    ``EMAIL_SEARCH_MEANING_ORGS`` must hold the org, and
    ``EMAIL_SEMANTIC_SEARCH_ENABLED`` must be on: the mail vectors exist only
    then. The org comes from the session (R5). It fails closed. The one
    check is ``acb_common.email_search_meaning_flag.email_search_meaning_ready``,
    which ``query_inbox`` asks too.
    """
    return email_search_meaning_ready(organization_id)


@asynccontextmanager
async def _undone(db: Any):
    """A SAVEPOINT that is always rolled back.

    The LOCAL settings of a vector read (``vector_settings``,
    ``vector_scope_size``) then end with the savepoint, so no later statement
    of the session runs under them. A statement that fails or that Postgres
    cancels rolls back only the savepoint, and the session goes on. Only a
    real ``AsyncSession`` gets the savepoint, as ``core._savepoint`` does.
    """
    from sqlalchemy.ext.asyncio import AsyncSession

    if not isinstance(db, AsyncSession):
        yield
        return
    nested = await db.begin_nested()
    try:
        yield
    finally:
        await nested.rollback()


async def _near_scope(
    db: Any, account_id: str | None, scope_where: list[str], params: dict[str, Any],
    *, wanted: bool,
) -> dict[str, Any] | None:
    """The scope of the vector half of page 1, or ``None`` when it has no vector.

    With *wanted* false it runs no statement and gives ``None``.

    *scope_where* holds the account scope and every filter of the search, and
    no keyword clause. A count of the vectors of the member's mailboxes picks
    the path of :func:`vector_read_sql`. With none, the search makes no model
    call. The count runs in :func:`_undone`, so its LOCAL limit ends there. A
    failed count gives ``None``, and the keyword answer stands.
    """
    if not wanted:
        return None
    owned = _owned_accounts_sql(account_id, params, pooled_only=True, level="read")
    where_sql = " AND ".join(scope_where)
    try:
        async with _undone(db):
            count = await vector_scope_size(
                db, owned, where_sql, params, dated=len(scope_where) > 1)
    except Exception as exc:
        _log.warning("email.search_meaning_skipped", step="count", error=type(exc).__name__)
        return None
    if count == 0:
        return None
    return {"owned": owned, "where": where_sql, "params": params,
            "indexed": count > VECTOR_EXACT_MAX}


async def _meaning_vector(organization_id: str | None, words: str) -> list[float] | None:
    """The vector of *words*, or ``None``. No session is open while it runs.

    Inside a company-search turn, the vector of the turn is reused
    (``retrieval.turn_vector``), so a turn makes one embed call. Else one call
    of the email embed (``email_embeddings.embed_query``), the model of the
    stored mail vectors, within :data:`MEANING_EMBED_S`.
    """
    from gateway.retrieval import turn_vector

    kept = turn_vector.recall(organization_id, words)
    if kept is not None:
        return kept
    try:
        from email_ingestion.email_embeddings import embed_query

        vector = await asyncio.wait_for(embed_query(words, organization_id), MEANING_EMBED_S)
    except Exception as exc:  # a late or failed embed: the keyword answer stands
        _log.warning("email.search_meaning_skipped", step="embed", error=type(exc).__name__)
        return None
    turn_vector.remember(organization_id, words, vector)
    return vector


#: The mail of the hits by meaning, in the shape of the page of
#: :func:`search_messages`. ``matched`` says whether the keyword query matches
#: the mail. ``{scope}`` is the scope of the search again, so the read gives no
#: mail outside it.
_MEANING_ROWS_SQL = """SELECT em.id, em.provider_message_id, em.thread_id,
       em.account_id, em.folder, em.labels,
       em.from_address, em.to_addresses,
       em.cc_addresses, em.bcc_addresses,
       em.subject, {body},
       em.snippet, em.has_attachments,
       em.is_read, em.is_starred, em.is_flagged,
       em.importance, em.categories,
       em.received_at, em.synced_at,
       0.0 AS rank,
       ({fts} @@ {match}) AS matched
  FROM email_messages em
 WHERE em.id = ANY(CAST(:meaning_ids AS uuid[])) AND {scope}"""


async def _add_meaning(
    answer: dict[str, Any], *, user: UserContext, words: str, match_q: str,
    scope: dict[str, Any] | None, light: bool, k: int,
) -> None:
    """Add the hits by meaning to page 1 of *answer* (MIQ-5a). In place.

    With no *scope* (:func:`_near_scope` gave ``None``) it does nothing.

    1. The embed runs with no session open (:func:`_meaning_vector`).
    2. One tenant session reads the *k* nearest mails of the scope, on the
       path of the scope (:func:`_nearest_rows`), in
       :func:`_undone`. The floor :data:`VECTOR_MIN_SIM` drops the far ones.
    3. A nearest mail that is not on the page is read again with the scope.
       A mail that the keyword query matches is a keyword hit of another
       page, so it is left out. The rest are the related hits.
    4. :func:`rrf_scores` fuses the keyword page and the nearest mails, and a
       tie goes to the keyword hit. Each keyword hit stays.

    A related hit carries ``related: true``, its snippet and an empty
    highlight. ``total`` stays the count of the keyword hits on every page,
    and ``related_count`` gives the related hits of page 1 apart. So a client
    that pages compares ``total`` with its keyword rows only. A failure of
    any step leaves *answer* as the keyword answer.
    """
    if scope is None:
        return
    from gateway.kb_index.query import rrf_scores

    org = getattr(user, "organization_id", None)
    vector = await _meaning_vector(org, words)
    if vector is None:
        return
    params = scope["params"]
    params["qvec"] = "[" + ",".join(f"{x:.7f}" for x in vector) + "]"
    params["limit"] = k
    emails = answer["emails"]
    on_page = {str(d["id"]) for d in emails}
    related: dict[str, dict[str, Any]] = {}
    try:
        async with _tenant_session() as db:
            async with _undone(db):
                near = await _nearest_rows(
                    db, scope["where"], scope["owned"], params, indexed=scope["indexed"],
                    bits=vector_read_allowed(org) and bits_read_allowed(org))
            sims = {str(r.id): float(r.sim) for r in _near_rows(near)}
            fresh = [i for i in sims if i not in on_page]
            rows: list[Any] = []
            if fresh:
                params["meaning_ids"] = fresh
                body = ("'' AS body_text, NULL AS body_html" if light
                        else "em.body_text, em.body_html")
                rows = [r for r in (await db.execute(text(_MEANING_ROWS_SQL.format(
                    body=body, fts=_FTS_MATCH, match=match_q, scope=scope["where"])),
                    params)).fetchall() if not r.matched]
            also_in = await _also_in_by_message(
                db, [r.id for r in rows], user.email or "anonymous") if rows else {}
    except Exception as exc:
        _log.warning("email.search_meaning_skipped", step="read", error=type(exc).__name__)
        return
    for row in rows:
        m = _row_to_message(row)
        if light:
            m.html_remote = False
        d = m.model_dump()
        d["rank"] = 0.0
        d["sim"] = sims[str(row.id)]
        d["highlight"] = ""
        d["thread_count"] = 1
        d["also_in"] = also_in.get(m.id, [])
        d["related"] = True
        related[str(row.id)] = d
    by_id = {str(d["id"]): d for d in emails}
    for key, d in by_id.items():
        d["related"] = False
        if key in sims:
            d["sim"] = sims[key]
    nearest = [by_id.get(i) or related[i] for i in sims if i in by_id or i in related]
    scores, items = rrf_scores((emails, nearest), key=lambda d: str(d["id"]))
    # `sorted` is stable, so the first seen wins a tie: the keyword hit.
    answer["emails"] = [items[i] for i in sorted(items, key=lambda i: -scores[i])]
    answer["hybrid"] = True
    answer["related_count"] = len(related)


# ── The vector half of company search (WS-KG KG-3b) ─────────────────────────

#: The lowest cosine similarity of a vector hit. The nearest mail to a query
#: is always there, even when it has nothing to do with it, so a floor keeps
#: the unrelated out. A default, tuned by the eval after the KG-2 backfill.
VECTOR_MIN_SIM = 0.30

# ── How the vector read finds its rows (task 6027) ──────────────────────────
#
# Behind ``MAIL_SEARCH_VECTOR_ORGS`` (default OFF). With the flag off,
# :func:`semantic_messages` sends the SQL of before, byte for byte
# (:func:`_semantic_messages_before`).
#
# Production, 2026-12-12, one mailbox of 57,000 vectors (153,000 in the
# table), read under the tenant policy. The old read joined the mail to its
# vectors and ordered by distance. The planner thought the mailbox held 566
# rows, so it computed the distance of all 57,366 and sorted them: 10.9 s.
# The read has about 2.4 s. The ivfflat index of migration 73 does not help:
# it was built on an empty table, so its lists are uneven. One probe read
# 6,274 pages (4.8 s cold, 0.5 s from the OS cache) and another read 21,948
# pages (11.3 s, on two runs).
#
# With the flag on, the read has two paths. Each keeps the whole scope of the
# search (the mailboxes, the folders and the date) INSIDE a MATERIALIZED CTE
# over `email_embeddings` joined to `email_messages`. No filter runs after a
# cut, so a search with `after` never loses the mail of its range to older
# mail that is nearer.
#
# * EXACT: a scope of at most VECTOR_EXACT_MAX vectors. The CTE computes each
#   distance. No index can serve a CTE scan, so the answer is always exact.
# * INDEX: a larger scope. The CTE orders by the Hamming distance of the
#   binary-quantized vectors. The HNSW index of migration 733 serves that
#   order. The scope filters each row that the index gives, and the iterative
#   scan goes on until VECTOR_CANDIDATES rows pass, or until it has read
#   VECTOR_MAX_SCAN rows. The candidates then get their exact cosine
#   distance. A scan that finds no row raises VectorScanShort, so company
#   search counts a failed read of Email (`meaning_why`, with this flag on).
#
# The path follows the size of the scope. One count reads the vectors of the
# member's mailboxes (12 ms on the large mailbox). With `after`, and more than
# VECTOR_EXACT_MAX of them, a second count reads the scope with the date and
# the folders, so a narrow range takes the EXACT path.
#
# ⚠️ The undated count has no folder filter, and the embed job embeds junk and
# trash. A large mailbox that is mostly junk or trash takes the INDEX path,
# and its scan can give fewer than k hits while `meaning` reads `ran`.
# Measure the share of junk and trash before a flip (the PR of task 6027).
#
# * BITS (task 6214): with ``MAIL_SEARCH_BITS_ORGS`` on too, this read takes
#   the place of the INDEX path. Production, 2026-12: the HNSW index held
#   82.5% of the exact top 10 at 57,000 vectors, and a wider scan
#   (`ef_search` 400, or 200 candidates) held 102 and 104 of 120. The exact
#   nearest 80 by Hamming distance held 119 of 120. So the BITS read computes
#   the Hamming distance of EACH vector of the mailboxes, from the 192-byte
#   copies of `email_embedding_bits`. It takes the nearest VECTOR_BITS_WINDOW,
#   keeps the ones of the scope, and ranks the nearest VECTOR_BITS_POOL by
#   the exact cosine distance. When the window gives fewer than
#   VECTOR_BITS_MIN mails of the scope, it reads again with no window
#   (:func:`_bits_rows`). So no filter loses a mail, junk and trash too.

#: A scope with at most this many vectors takes the EXACT path. Each vector
#: costs one TOAST read. Production, 2026-12-12, the EXACT CTE on the large
#: mailbox, on the first read of each date range: 5,000 vectors in 0.81 s
#: (5,202 pages read), 10,000 in 0.66 s (10,450 pages read). The read has
#: about 2.4 s. A fully cold disk is slower: at the random-read rate of the
#: ivfflat probes (1,300 to 2,000 pages a second), 4,000 to 5,000 vectors can
#: take 2 to 4 s. Then the meaning half reads `timed_out`, which is no worse
#: than the read before task 6027.
VECTOR_EXACT_MAX = 5000
#: The candidates of the INDEX path that get their exact distance.
#: Production, 2026-12-12, at the scope of 57,366 vectors, 12 queries: the 80
#: nearest by Hamming distance held 119 of the 120 exact top-10 hits, and the
#: 40 nearest held 114.
VECTOR_CANDIDATES = 80
#: ``hnsw.ef_search`` of the INDEX path. It must be at least VECTOR_CANDIDATES,
#: or the index gives fewer candidates than the read asks for.
VECTOR_EF_SEARCH = 100
#: ``hnsw.max_scan_tuples`` of the INDEX path: the most rows that the
#: iterative scan reads to fill VECTOR_CANDIDATES (the pgvector default).
VECTOR_MAX_SCAN = 20000
#: The limit of the vector read, in ms, set LOCAL. Company search stops its
#: wait for the meaning half before 4 s (``TOTAL_BUDGET_S`` less
#: ``MEANING_RESERVE_S``), so its wait ends first and names the end
#: ``timed_out``. This limit stops a statement that nobody waits for.
VECTOR_STATEMENT_MS = 4000
#: The limit of each count of :func:`vector_scope_size`, in ms, set LOCAL in
#: the session of the counts. Production, 2026-12-12: the mailbox count took
#: 12 ms and the full-scope count 59 ms on the largest mailbox.
VECTOR_COUNT_MS = 1000
#: The limit of each count of :func:`nearest_sent`, in ms. Its scope is the
#: Sent mail only, so its count can join each mail of a large mailbox and
#: never reach the cap. A cold cache then takes longer than the counts above.
#: A count past this limit costs the draft its examples (task 6178).
SENT_COUNT_MS = 3000
#: The dimension of ``email_embeddings.embedding``. The index expression of
#: migration 733 names it, and the INDEX path must name the same expression.
VECTOR_DIM = 1536

#: The vectors nearest by Hamming distance that the BITS read tests against
#: the scope (task 6214). Each one costs a lookup of its mail by key.
VECTOR_BITS_WINDOW = 1000
#: The most candidates of the BITS read that get their exact cosine distance.
#: From 80 to 200 costs up to 23% more pages (`find_engine.md` §3.2).
VECTOR_BITS_POOL = 200
#: The fewest candidates that one window may give. The window is in the order
#: of the distance, so the candidates it gives are the nearest of the scope.
#: The nearest 80 held 119 of the 120 exact top-10 hits (VECTOR_CANDIDATES).
VECTOR_BITS_MIN = 80

#: The binary-quantized form of a vector, as the index of migration 733 holds it.
_QUANTIZED = "binary_quantize({vector})::bit(" + str(VECTOR_DIM) + ")"

#: The settings of the vector read, LOCAL to its transaction. ``set_config``
#: takes a bind, and ``SET`` does not (``_RELATED_LIMIT_SQL``).
#: * ``enable_sort`` off: a sort of the whole scope by Hamming distance is the
#:   only other plan of the INDEX path, and it costs seconds. The planner
#:   cannot price that, because it does not see the cost of a large vector.
#:   The sort of the few rows of the outer query still runs.
#: * ``jit`` off: ``enable_sort`` off adds a large cost to the plan, and that
#:   cost starts JIT where it is on. JIT then adds about 200 ms to a read of
#:   about 5 ms (Postgres 16, 2026-12-12). Production has JIT off.
#: * ``hnsw.iterative_scan``: the tenant policy and the scope filter the rows
#:   that the index gives. The scan goes on until it has enough rows, up to
#:   ``hnsw.max_scan_tuples`` (pgvector 0.8).
_VECTOR_LIMIT_SQL = "SELECT set_config('statement_timeout', :ms, true)"
_VECTOR_INDEX_SQL = (
    "SELECT set_config('statement_timeout', :ms, true),"
    " set_config('enable_sort', 'off', true),"
    " set_config('jit', 'off', true),"
    " set_config('hnsw.ef_search', :ef, true),"
    " set_config('hnsw.iterative_scan', 'relaxed_order', true),"
    " set_config('hnsw.max_scan_tuples', :scan, true)"
)
#: The settings of the BITS read. ``enable_sort`` stays on: the read sorts the
#: Hamming distances. The planner cannot know the few rows, so JIT stays off.
_VECTOR_BITS_SQL = (
    "SELECT set_config('statement_timeout', :ms, true),"
    " set_config('jit', 'off', true)"
)

#: The columns of a hit, as :func:`search_messages` selects them.
_VECTOR_HIT_COLUMNS = """em.id, em.provider_message_id, em.thread_id,
       em.account_id, em.folder, em.labels,
       em.from_address, em.to_addresses,
       em.cc_addresses, em.bcc_addresses,
       em.subject, '' AS body_text, NULL AS body_html,
       em.snippet, em.has_attachments,
       em.is_read, em.is_starred, em.is_flagged,
       em.importance, em.categories,
       em.received_at, em.synced_at,
       0.0 AS rank,
       1 - top.dist AS sim"""


class VectorScanShort(RuntimeError):
    """The INDEX path found no row in a scope that holds some (task 6027).

    The iterative scan read ``VECTOR_MAX_SCAN`` rows and none passed the
    scope. Company search takes it as a failed read, so ``meaning`` does not
    read ``ran``. The text holds no word and no id.
    """


def vector_read_allowed(organization_id: str | None) -> bool:
    """True when ``MAIL_SEARCH_VECTOR_ORGS`` holds the org, or holds ``*``.

    Default OFF. The ONE reader of the flag. The org comes from the session,
    never from request input (R5). A SIGHUP reload applies a change
    (``docs/flag_reload.md``).
    """
    return _listed("mail_search_vector_orgs", organization_id)


def sent_vector_allowed(organization_id: str | None) -> bool:
    """True when ``MAIL_SENT_VECTOR_ORGS`` holds the org, or holds ``*``
    (task 6178). Default OFF. The ONE reader of the flag, with the rules of
    :func:`vector_read_allowed`. It is its own flag, so an operator can stop
    the Sent read of a draft and keep the read of company search.
    """
    return _listed("mail_sent_vector_orgs", organization_id)


def bits_read_allowed(organization_id: str | None) -> bool:
    """True when ``MAIL_SEARCH_BITS_ORGS`` holds the org, or holds ``*``
    (task 6214). Default OFF. The ONE reader of the flag, with the rules of
    :func:`vector_read_allowed`. It turns on no read by itself: it only
    changes how a flagged read of a large scope finds its candidates.
    """
    return _listed("mail_search_bits_orgs", organization_id)


def _listed(setting: str, organization_id: str | None) -> bool:
    """True when the comma list *setting* holds the org, or holds ``*``."""
    if not organization_id:
        return False
    from acb_common import get_settings

    raw = str(getattr(get_settings(), setting, "") or "")
    listed = {p.strip().lower() for p in raw.split(",") if p.strip()}
    return "*" in listed or str(organization_id).strip().lower() in listed


def vector_count_sql(owned_sql: str, where_sql: str | None = None) -> str:
    """The SQL that counts the vectors of a scope, up to ``:cap``. Pure.

    With no *where_sql*, it counts the vectors of the member's mailboxes
    (*owned_sql*) and reads no mail. With *where_sql*, it counts the vectors
    of the full scope of the search.
    """
    if where_sql is None:
        inner = ("SELECT 1 FROM email_embeddings ee"
                 f" WHERE ee.account_id IN ({owned_sql}) LIMIT :cap")
    else:
        inner = ("SELECT 1 FROM email_embeddings ee"
                 " JOIN email_messages em ON em.id = ee.message_id"
                 f" WHERE ee.account_id IN ({owned_sql}) AND {where_sql} LIMIT :cap")
    return f"SELECT count(*) FROM ({inner}) AS s"


def _near_sql(where_sql: str, owned_sql: str, *, indexed: bool) -> str:
    """The candidates of a vector read, with the whole scope inside. Pure."""
    near = (
        "SELECT ee.message_id, ee.embedding <=> CAST(:qvec AS vector) AS dist"
        " FROM email_embeddings ee"
        " JOIN email_messages em ON em.id = ee.message_id"
        f" WHERE ee.account_id IN ({owned_sql}) AND {where_sql}"
    )
    if indexed:
        near += (
            " ORDER BY " + _QUANTIZED.format(vector="ee.embedding")
            + " <~> " + _QUANTIZED.format(vector="CAST(:qvec AS vector)")
            + " LIMIT :pool"
        )
    return near


def vector_read_sql(
    where_sql: str, owned_sql: str, *, indexed: bool,
    columns: str = _VECTOR_HIT_COLUMNS,
) -> str:
    """The SQL of the vector read (task 6027). Pure. *columns* is code, never
    request input.

    *owned_sql* is the subquery of the member's mailboxes
    (``core._owned_accounts_sql``), and *where_sql* is the full scope of the
    search on ``em``. Both filter INSIDE the CTE. *indexed* picks the INDEX
    path, else the EXACT path. Binds ``:qvec`` and ``:limit``, and ``:pool``
    with *indexed*. The outer query reads the mail of the ``:limit`` nearest
    only, and applies *where_sql* again.
    """
    near = _near_sql(where_sql, owned_sql, indexed=indexed)
    return f"WITH near AS MATERIALIZED ({near})" + _nearest_of(where_sql, columns)


def _nearest_of(where_sql: str, columns: str) -> str:
    """The outer query of a vector read, over the CTE ``near``. Pure."""
    return (
        f" SELECT {columns}"
        " FROM (SELECT near.message_id, near.dist FROM near"
        " ORDER BY near.dist LIMIT :limit) AS top"
        " JOIN email_messages em ON em.id = top.message_id"
        f" WHERE {where_sql}"
        " ORDER BY top.dist"
    )


def vector_bits_sql(
    where_sql: str, owned_sql: str, *, windowed: bool,
    columns: str = _VECTOR_HIT_COLUMNS,
) -> str:
    """The SQL of the BITS read (task 6214). Pure.

    ``win`` computes the Hamming distance of each vector of the mailboxes.
    With *windowed* it holds the ``:window`` nearest only. ``cand`` keeps the
    ones of the full scope, nearest first, ``:pool`` at most. ``near`` gives
    those their exact cosine distance. Each row of the answer carries
    ``cand_rows``, the count that :func:`_bits_rows` needs.

    ``win`` is a sub-select and not a CTE. So Postgres knows its order, and
    it can stop the lookups of the mail when the pool is full. The answer does
    not depend on that plan, and no test proves it on a large scope. The vector of the
    query is quantized in a sub-select of its own, so Postgres does it once
    and not once for each row, on a generic plan too.
    """
    query = "(SELECT " + _QUANTIZED.format(vector="CAST(:qvec AS vector)") + ")"
    win = (
        f"SELECT b.message_id, b.bits <~> {query} AS ham"
        " FROM email_embedding_bits b"
        f" WHERE b.account_id IN ({owned_sql})"
    )
    if windowed:
        win += " ORDER BY ham LIMIT :window"
    return (
        f"WITH cand AS MATERIALIZED (SELECT win.message_id FROM ({win}) AS win"
        " JOIN email_messages em ON em.id = win.message_id"
        f" WHERE {where_sql} ORDER BY win.ham LIMIT :pool),"
        " near AS MATERIALIZED (SELECT ee.message_id,"
        " ee.embedding <=> CAST(:qvec AS vector) AS dist"
        " FROM cand JOIN email_embeddings ee ON ee.message_id = cand.message_id)"
    ) + _nearest_of(where_sql, columns + ", (SELECT count(*) FROM cand) AS cand_rows")


async def _bits_rows(
    db: Any, where_sql: str, owned_sql: str, params: dict[str, Any], columns: str,
) -> list[Any]:
    """The rows of the BITS read (task 6214).

    The first read tests one window against the scope. A window that gives too
    few candidates can hide a mail of the scope behind a nearer mail out of
    it, such as an old mail of a dated search. The second read then has no
    window, so it loses no mail. A first read with no row carries no count, so
    it reads again too. Both reads share the one limit
    :data:`VECTOR_STATEMENT_MS`. A second read that passes it keeps the rows
    of the first, when they fill the answer.
    """
    began = time.monotonic()
    limit = int(params["limit"])
    pool = max(VECTOR_BITS_POOL, limit)
    params.update(pool=pool, window=max(VECTOR_BITS_WINDOW, pool))
    await db.execute(text(_VECTOR_BITS_SQL), {"ms": str(VECTOR_STATEMENT_MS)})
    rows = (await db.execute(text(vector_bits_sql(
        where_sql, owned_sql, windowed=True, columns=columns)), params)).fetchall()
    if rows and rows[0].cand_rows >= min(pool, max(VECTOR_BITS_MIN, limit)):
        return list(rows)
    left = VECTOR_STATEMENT_MS - int((time.monotonic() - began) * 1000)
    try:
        # A savepoint, so a cancelled second read leaves the transaction whole.
        async with db.begin_nested():
            await db.execute(text(_VECTOR_BITS_SQL), {"ms": statement_ms(left / 1000)})
            return list((await db.execute(text(vector_bits_sql(
                where_sql, owned_sql, windowed=False, columns=columns)),
                params)).fetchall())
    except Exception as exc:
        from gateway.retrieval.names import _cancelled

        # The first rows are the nearest of the scope, because the window is
        # in Hamming order. With enough of them for the answer, keep them.
        if not _cancelled(exc) or len(rows) < limit:
            raise
        # Fewer candidates than the least pool can cost recall. So say it.
        _log.warning("email.search.bits_second_read_cancelled",
                     candidates=int(rows[0].cand_rows), least=VECTOR_BITS_MIN)
        return list(rows)


async def _nearest_rows(
    db: Any, where_sql: str, owned_sql: str, params: dict[str, Any], *,
    indexed: bool, bits: bool, **columns: str,
) -> list[Any]:
    """The rows of a vector read: the EXACT, the INDEX or the BITS path.

    It sets the LOCAL settings of the path on *db*. *params* holds ``qvec``
    and ``limit``. *bits* changes a read with *indexed* only. *columns* is
    the one key ``columns``, or nothing for the columns of a search hit.
    """
    if indexed and bits:
        return await _bits_rows(db, where_sql, owned_sql, params,
                                columns.get("columns", _VECTOR_HIT_COLUMNS))
    await vector_settings(db, indexed=indexed)
    if indexed:
        params["pool"] = max(VECTOR_CANDIDATES, int(params["limit"]))
    return list((await db.execute(text(vector_read_sql(
        where_sql, owned_sql, indexed=indexed, **columns)), params)).fetchall())


async def vector_scope(
    db: Any, uid: str, received_after: str | None,
) -> tuple[str, str, dict[str, Any]]:
    """The scope of the vector read of *uid* (task 6027).

    It returns the full scope of the search on ``em`` (the account scope, the
    folder scope and the date filter of :func:`search_messages` with
    ``folder="all"``), the subquery of the member's mailboxes, and the binds
    of both.
    """
    account_id = await resolve_account_filter(db, None, uid)
    params: dict[str, Any] = {"uid": uid}
    where = [_account_scope(account_id, params, pooled_only=True, level="read")]
    folder_sql = folder_scope("all", params, include_sent=True)
    if folder_sql:
        where.append(folder_sql)
    _state_filters(where, params, {"received_after": received_after})
    owned = _owned_accounts_sql(account_id, params, pooled_only=True, level="read")
    return " AND ".join(where), owned, params


async def vector_settings(db: Any, *, indexed: bool) -> None:
    """Set the LOCAL settings of the vector read on *db* (task 6027)."""
    if indexed:
        await db.execute(text(_VECTOR_INDEX_SQL), {
            "ms": str(VECTOR_STATEMENT_MS), "ef": str(VECTOR_EF_SEARCH),
            "scan": str(VECTOR_MAX_SCAN)})
    else:
        await db.execute(text(_VECTOR_LIMIT_SQL), {"ms": str(VECTOR_STATEMENT_MS)})


async def vector_scope_size(
    db: Any, owned_sql: str, where_sql: str, params: dict[str, Any], *, dated: bool,
    limit_ms: int | None = None,
) -> int:
    """The vectors of the scope, up to ``VECTOR_EXACT_MAX + 1`` (task 6027).

    The first count reads the member's mailboxes only. With *dated* (an
    ``after``) and more than ``VECTOR_EXACT_MAX`` of them, a second count
    reads the full scope. With no date, the folders leave out junk and
    trash only, so the first count stands for the scope.

    It sets the LOCAL limit *limit_ms* (:data:`VECTOR_COUNT_MS` with none) on
    *db* first, so a slow count ends at that limit.
    """
    await db.execute(text(_VECTOR_LIMIT_SQL), {"ms": str(limit_ms or VECTOR_COUNT_MS)})
    params["cap"] = VECTOR_EXACT_MAX + 1
    count = (await db.execute(text(vector_count_sql(owned_sql)), params)).scalar() or 0
    if count > VECTOR_EXACT_MAX and dated:
        count = (await db.execute(
            text(vector_count_sql(owned_sql, where_sql)), params)).scalar() or 0
    return int(count)


def _near_rows(rows: Any) -> list[Any]:
    """The rows at or above :data:`VECTOR_MIN_SIM`, nearest first.

    The floor and the tie-break run here, on the few rows of the answer: a
    second sort key or a WHERE on the distance would stop Postgres from using
    an ordering scan.
    """
    return sorted(
        (r for r in rows if float(getattr(r, "sim", 0.0) or 0.0) >= VECTOR_MIN_SIM),
        key=lambda r: (-float(r.sim), -(r.received_at.timestamp() if r.received_at else 0.0),
                       str(r.id)),
    )


def _vector_hits(rows: Any) -> list[dict[str, Any]]:
    """The hits at or above :data:`VECTOR_MIN_SIM`, nearest first
    (:func:`_near_rows`), in the shape of the search."""
    out = []
    for row in _near_rows(rows):
        m = _row_to_message(row)
        m.html_remote = False
        d = m.model_dump()
        d["rank"] = 0.0
        d["sim"] = float(getattr(row, "sim", 0.0) or 0.0)
        d["highlight"] = ""
        out.append(d)
    return out


async def semantic_messages(
    *, user: UserContext, words: str, k: int, received_after: str | None,
    embed: Any,
) -> list[dict[str, Any]]:
    """The mail nearest in meaning to *words*, as the lexical search shapes it.

    The same account scope, folder scope and date filter as
    :func:`search_messages` with ``folder="all"``: the vector half adds no read
    path around the gate. FORCE RLS binds both reads (the tenant session).

    With ``MAIL_SEARCH_VECTOR_ORGS`` off for the org, this is
    :func:`_semantic_messages_before`. With it on:

    1. A first read counts the vectors of the scope, up to
       :data:`VECTOR_EXACT_MAX` + 1 (:func:`vector_scope_size`). With none,
       this returns ``[]`` and *embed* is NOT called: an org that was never
       backfilled costs no model call.
    2. *embed* (``async (words) -> vector | None``) runs with no session open.
       ``None`` gives ``[]``.
    3. A second read finds the nearest mail by cosine distance, on the EXACT
       or the INDEX path (see the note above :data:`VECTOR_EXACT_MAX`), or
       with ``MAIL_SEARCH_BITS_ORGS`` on, the BITS path in its place. It
       keeps the hits at or above :data:`VECTOR_MIN_SIM`. An INDEX scan that
       finds no row raises :class:`VectorScanShort`.

    A count or a read that Postgres cancels at its LOCAL limit
    (:data:`VECTOR_COUNT_MS`, :data:`VECTOR_STATEMENT_MS`) raises
    ``TimeoutError``, so company search reads it as ``timed_out``.
    """
    if not vector_read_allowed(getattr(user, "organization_id", None)):
        return await _semantic_messages_before(
            user=user, words=words, k=k, received_after=received_after, embed=embed)
    text_q = (words or "").strip()
    if not text_q:
        return []
    try:
        return await _vector_read(user, text_q, k, received_after, embed)
    except Exception as exc:
        # The one detector of a statement that Postgres cancelled (SQLSTATE
        # 57014), the one that the names read uses. A count or a read past
        # its LOCAL limit then ends as a late read does: `timed_out`.
        from gateway.retrieval.names import _cancelled

        if _cancelled(exc):
            raise TimeoutError("a vector read passed its statement limit") from exc
        raise


async def _vector_read(
    user: UserContext, text_q: str, k: int, received_after: str | None, embed: Any,
) -> list[dict[str, Any]]:
    """The two paths of :func:`semantic_messages` with the flag on (task 6027)."""
    uid = user.email or "anonymous"

    async with _tenant_session() as db:
        where_sql, owned, params = await vector_scope(db, uid, received_after)
        count = await vector_scope_size(
            db, owned, where_sql, params, dated="received_after" in params)
    if count == 0:
        return []
    qvec = await embed(text_q)
    if qvec is None:
        return []
    indexed = count > VECTOR_EXACT_MAX
    async with _tenant_session() as db:
        where_sql, owned, params = await vector_scope(db, uid, received_after)
        params["qvec"] = "[" + ",".join(f"{x:.7f}" for x in qvec) + "]"
        params["limit"] = max(1, int(k))
        rows = await _nearest_rows(
            db, where_sql, owned, params, indexed=indexed,
            bits=bits_read_allowed(getattr(user, "organization_id", None)))
    if indexed and not rows:
        raise VectorScanShort("the vector read gave no row of the scope")
    return _vector_hits(rows)


async def _semantic_messages_before(
    *, user: UserContext, words: str, k: int, received_after: str | None,
    embed: Any,
) -> list[dict[str, Any]]:
    """The vector read of before task 6027, with ``MAIL_SEARCH_VECTOR_ORGS`` off.

    Its SQL is the SQL of before, byte for byte.

    1. A first read asks whether any vector of this member's scope exists. With
       none, this returns ``[]`` and *embed* is NOT called: an org that was
       never backfilled costs no model call.
    2. *embed* (``async (words) -> vector | None``) runs with no session open.
       ``None`` gives ``[]``.
    3. A second read orders by cosine distance and keeps the hits at or above
       :data:`VECTOR_MIN_SIM`.
    """
    text_q = (words or "").strip()
    if not text_q:
        return []
    uid = user.email or "anonymous"

    async def scope(db: Any) -> tuple[str, dict[str, Any]]:
        account_id = await resolve_account_filter(db, None, uid)
        params: dict[str, Any] = {"uid": uid}
        where = [_account_scope(account_id, params, pooled_only=True, level="read")]
        folder_sql = folder_scope("all", params, include_sent=True)
        if folder_sql:
            where.append(folder_sql)
        _state_filters(where, params, {"received_after": received_after})
        return " AND ".join(where), params

    async with _tenant_session() as db:
        where_sql, params = await scope(db)
        present = (await db.execute(text(
            "SELECT 1 FROM email_messages em "
            "JOIN email_embeddings ee ON ee.message_id = em.id "
            f"WHERE {where_sql} LIMIT 1"
        ), params)).first()
    if present is None:
        return []
    qvec = await embed(text_q)
    if qvec is None:
        return []
    async with _tenant_session() as db:
        where_sql, params = await scope(db)
        params["qvec"] = "[" + ",".join(f"{x:.7f}" for x in qvec) + "]"
        params["limit"] = max(1, int(k))
        rows = (await db.execute(text(
            f"""SELECT em.id, em.provider_message_id, em.thread_id,
                       em.account_id, em.folder, em.labels,
                       em.from_address, em.to_addresses,
                       em.cc_addresses, em.bcc_addresses,
                       em.subject, '' AS body_text, NULL AS body_html,
                       em.snippet, em.has_attachments,
                       em.is_read, em.is_starred, em.is_flagged,
                       em.importance, em.categories,
                       em.received_at, em.synced_at,
                       0.0 AS rank,
                       1 - (ee.embedding <=> CAST(:qvec AS vector)) AS sim
                  FROM email_messages em
                  JOIN email_embeddings ee ON ee.message_id = em.id
                 WHERE {where_sql}
                 ORDER BY ee.embedding <=> CAST(:qvec AS vector)
                 LIMIT :limit"""
        ), params)).fetchall()
    return _vector_hits(rows)


#: The scope of :func:`nearest_sent`: the Sent mail of one mailbox, without
#: the thread that the draft answers.
_SENT_SCOPE = ("em.account_id = :aid AND LOWER(COALESCE(em.folder, '')) = 'sent'"
               " AND (:extid = '' OR COALESCE(em.thread_id, '') <> :extid)")


async def nearest_sent(
    db: Any, account_id: str, qvec: list[float], *,
    exclude_thread_id: str | None = None, limit: int = 3,
) -> list[Any]:
    """The Sent mail of *account_id* nearest to *qvec*: ``body_text`` and
    ``snippet``, nearest first (task 6178).

    It is the vector read of :func:`semantic_messages` over another scope: the
    same count, the same two paths and the same read limit. The caller asks
    :func:`sent_vector_allowed` first, and it owns the access check of
    *account_id*.

    The INDEX path reads the ``VECTOR_MAX_SCAN`` mails nearest to *qvec*, of
    each folder. When few of them are Sent mail of this mailbox, the answer
    holds fewer than *limit* rows. That is a shorter list of examples, not a
    fault. With ``MAIL_SEARCH_BITS_ORGS`` on for the bound tenant, the BITS
    read takes its place, and it finds each Sent mail (task 6214).

    It runs in the session of the caller. So it runs in a savepoint that
    ALWAYS rolls back: the read writes nothing, and the rollback ends each
    LOCAL setting (``enable_sort`` off, the statement limit). A read that
    fails or passes its limit also leaves the transaction of the caller whole.
    It raises on a failure, and it raises :class:`VectorScanShort` when the
    index gives no row of a scope that holds some.
    """
    from sqlalchemy.ext.asyncio import AsyncSession

    if not isinstance(db, AsyncSession):  # a hermetic double has no transaction
        return await _nearest_sent_rows(db, account_id, qvec, exclude_thread_id, limit)
    async with db.begin_nested() as savepoint:
        rows = await _nearest_sent_rows(db, account_id, qvec, exclude_thread_id, limit)
        await savepoint.rollback()
    return rows


async def _nearest_sent_rows(
    db: Any, account_id: str, qvec: list[float],
    exclude_thread_id: str | None, limit: int,
) -> list[Any]:
    """The statements of :func:`nearest_sent`."""
    owned = "CAST(:aid AS uuid)"
    params: dict[str, Any] = {"aid": str(account_id), "extid": exclude_thread_id or ""}
    count = await vector_scope_size(db, owned, _SENT_SCOPE, params, dated=True,
                                    limit_ms=SENT_COUNT_MS)
    if count == 0:
        return []
    indexed = count > VECTOR_EXACT_MAX
    params["qvec"] = "[" + ",".join(f"{x:.7f}" for x in qvec) + "]"
    params["limit"] = max(1, int(limit))
    rows = await _nearest_rows(
        db, _SENT_SCOPE, owned, params, indexed=indexed,
        bits=bits_read_allowed(current_tenant()), columns="em.body_text, em.snippet")
    if indexed and not rows:
        raise VectorScanShort("the vector read gave no row of the scope")
    return rows


# ── The related mail of company search (WS-FIND FIND-3) ─────────────────────

#: The limit of each read of :func:`related_mail` and :func:`open_mail`, in
#: milliseconds: a little more than ``RELATED_BUDGET_S`` of the step (1.0 s).
#: The step stops waiting at its budget. This limit stops the statement, so a
#: scan of a large mailbox never runs on with no one to read it (FIND-3 fix
#: round, P2-3).
RELATED_STATEMENT_MS = 1500

#: ``SET LOCAL``: it ends with the read's transaction. ``set_config`` takes a
#: bind, and ``SET`` does not (``crm/aggregate.py``, ``shell/feed_measure.py``).
_RELATED_LIMIT_SQL = "SELECT set_config('statement_timeout', :ms, true)"

#: The sender address of the mail ``em``, in its match form: trimmed and in
#: lower case, as the KG-5 forms compare an address.
_SENDER_KEY = "lower(btrim(em.from_address->>'email'))"
#: The host of that sender, after its last ``@``.
_SENDER_HOST = f"substring({_SENDER_KEY} from '@([^@]+)$')"

#: The mail of each address and of each web domain, in the mailboxes that
#: ``:uid`` may read: the scope and the folders of :func:`search_messages`
#: (``{scope}``, ``{folder}``). ``mail_from`` is the mail from an address,
#: ``mail_to`` the mail to it in To, Cc or Bcc, and ``mail_domain`` the mail
#: from a host. Each match is exact, never a substring. One mail for each
#: thread, the newest, and at most ``:per`` of one key and one edge.
_RELATED_MAIL_SQL = """
WITH m AS (
    SELECT em.id, COALESCE(em.thread_id, em.id::text) AS thread, em.received_at,
           {sender} AS sender, {host} AS host, {recipients} AS rcpt
      FROM email_messages em
     WHERE {scope} AND {folder}
       AND ({sender} = ANY(CAST(:addrs AS text[])) OR {host} = ANY(CAST(:hosts AS text[]))
            OR EXISTS (SELECT 1 FROM jsonb_array_elements({recipients}) AS r(v)
                        WHERE jsonb_typeof(r.v) = 'object'
                          AND lower(btrim(r.v->>'email')) = ANY(CAST(:addrs AS text[]))))
),
links AS (
    SELECT 'address:' || m.sender AS key, 'mail_from' AS edge, m.id, m.thread, m.received_at
      FROM m WHERE m.sender = ANY(CAST(:addrs AS text[]))
    UNION ALL
    SELECT DISTINCT 'address:' || lower(btrim(r.v->>'email')), 'mail_to', m.id, m.thread,
           m.received_at
      FROM m CROSS JOIN LATERAL jsonb_array_elements(m.rcpt) AS r(v)
     WHERE jsonb_typeof(r.v) = 'object' AND lower(btrim(r.v->>'email')) = ANY(CAST(:addrs AS text[]))
    UNION ALL
    SELECT 'domain:' || m.host, 'mail_domain', m.id, m.thread, m.received_at
      FROM m WHERE m.host = ANY(CAST(:hosts AS text[]))
),
threads AS (
    SELECT DISTINCT ON (key, edge, thread) key, edge, id, received_at
      FROM links ORDER BY key, edge, thread, received_at DESC NULLS LAST, id
)
SELECT key, edge, id FROM (
    SELECT t.key, t.edge, t.id, row_number() OVER (
        PARTITION BY t.key, t.edge ORDER BY t.received_at DESC NULLS LAST, t.id) AS n
      FROM threads t
) x WHERE x.n <= :per ORDER BY key, edge, n
"""


def _clean_keys(addresses: list[str], domains: list[str]) -> tuple[list[str], list[str]]:
    """The addresses and hosts of a related read, in their match form.

    A host of ``CONSUMER_DOMAINS`` (``mailbox_identity.py``, the one list of
    KG-5) is left out: a free-mail domain names no company, so its mail is
    never the mail of one. Pure."""
    from gateway.routes.email.mailbox_identity import CONSUMER_DOMAINS

    addrs = list(dict.fromkeys(a.strip().lower() for a in addresses if "@" in (a or "")))
    hosts = list(dict.fromkeys(
        h.strip().lower() for h in domains
        if (h or "").strip() and h.strip().lower() not in CONSUMER_DOMAINS
    ))
    return addrs, hosts


async def related_mail(
    user: UserContext, addresses: list[str], domains: list[str], per: int,
) -> list[tuple[str, str, str]]:
    """The mail of each address and web domain, as triples of the related
    step of company search (FIND-3, ``find_engine.md`` §3.1 rung 4).

    No route: ``retrieval/sources.py`` calls it for a member who holds
    ``feature:email``. The mailboxes are the ones of :func:`search_messages`:
    those that the member may read, with no separate mailbox
    (``pooled_only``), and no junk or trash. So the mail of a contact in the
    mailbox of another member never answers. Triples of a key, an edge and
    ``email:<id>``: ids only, no text.
    """
    addrs, hosts = _clean_keys(addresses, domains)
    if not addrs and not hosts:
        return []
    from gateway.routes.email.automation.identity import recipient_lists_sql

    uid = user.email or "anonymous"
    params: dict[str, Any] = {"uid": uid, "addrs": addrs, "hosts": hosts, "per": max(1, per)}
    scope = _account_scope(None, params, pooled_only=True, level="read")
    folder = folder_scope("all", params, include_sent=True) or "true"
    sql = _RELATED_MAIL_SQL.format(
        sender=_SENDER_KEY, host=_SENDER_HOST, recipients=recipient_lists_sql("em"),
        scope=scope, folder=folder,
    )
    async with _tenant_session() as db:
        await db.execute(text(_RELATED_LIMIT_SQL), {"ms": str(RELATED_STATEMENT_MS)})
        rows = (await db.execute(text(sql), params)).fetchall()
    return [(str(r.key), str(r.edge), f"email:{r.id}") for r in rows]


async def open_mail(user: UserContext, ids: list[str]) -> list[dict[str, Any]]:
    """The mails of *ids* that the member may read, in the shape of the
    search, with no body (FIND-3, ``knowledge_graph.md`` §6).

    The mailboxes and the folders are the ones of :func:`related_mail`, the
    scope of the search: those that the member may read, with no separate
    mailbox, and no junk or trash. So ``open`` never shows a mail that the
    related read could not give, also when the id comes from a stored edge
    (CI-R1b). Unlike
    ``get_message``, it marks nothing read and calls no provider. A mail of
    another member, or of another tenant, gives no row.
    """
    if not ids:
        return []
    params: dict[str, Any] = {"uid": user.email or "anonymous", "ids": ids}
    scope = _account_scope(None, params, pooled_only=True, level="read")
    folder = folder_scope("all", params, include_sent=True) or "true"
    async with _tenant_session() as db:
        await db.execute(text(_RELATED_LIMIT_SQL), {"ms": str(RELATED_STATEMENT_MS)})
        rows = (await db.execute(text(
            f"""SELECT em.id, em.provider_message_id, em.thread_id,
                       em.account_id, em.folder, em.labels,
                       em.from_address, em.to_addresses,
                       em.cc_addresses, em.bcc_addresses,
                       em.subject, '' AS body_text, NULL AS body_html,
                       em.snippet, em.has_attachments,
                       em.is_read, em.is_starred, em.is_flagged,
                       em.importance, em.categories,
                       em.received_at, em.synced_at
                  FROM email_messages em
                 WHERE em.id = ANY(CAST(:ids AS uuid[])) AND {scope} AND {folder}
                 ORDER BY em.received_at DESC NULLS LAST, em.id"""
        ), params)).fetchall()
    out = []
    for row in rows:
        m = _row_to_message(row)
        m.html_remote = False
        d = m.model_dump()
        d["highlight"] = ""
        out.append(d)
    return out


# ── The mail senders of one name (WS-FIND FIND-5) ───────────────────────────

#: The limit of each read of :func:`named_mail`, in milliseconds: a little more
#: than the deadline of ``GET /search/names`` (``retrieval.names.
#: NAMES_BUDGET_S``, 1.0 s). The route stops waiting there. This limit stops
#: the statement, so a scan of a large mailbox never runs on with no one to
#: read it.
NAMED_STATEMENT_MS = 1500

#: The newest mails from a sender whose address or name holds ``:held``, in
#: the mailboxes that ``:uid`` may read (``{scope}``), with no junk or trash
#: (``{folder}``) and no outbound mail (``{outbound}``): the member wrote it.
#: The pattern is plain text: ``ESCAPE`` reads the backslash of ``like_escape``.
_NAMED_MAIL_SQL = """
SELECT em.id, em.from_address->>'name' AS name, em.from_address->>'email' AS email
  FROM email_messages em
 WHERE {scope} AND {folder} AND {outbound}
   AND (LOWER(em.from_address->>'email') LIKE :held ESCAPE '\\'
        OR LOWER(em.from_address->>'name') LIKE :held ESCAPE '\\')
 ORDER BY em.received_at DESC NULLS LAST, em.id
 LIMIT :lim
"""


async def named_mail(user: UserContext, word: str, limit: int) -> list[dict[str, str]]:
    """The newest mails from a sender whose address or name holds *word*, for
    ``resolve_name`` (FIND-5, ``find_engine.md`` §5.2).

    No route: ``retrieval/sources.py`` calls it for a member who holds
    ``feature:email``. The mailboxes are the ones of :func:`search_messages`:
    those that the member may read, with no separate mailbox
    (``pooled_only``), and no junk or trash. Outbound mail
    (``core.NOT_OUTBOUND_SQL``: sent, drafts, outbox) gives no row, because
    the member wrote it. ``%`` and ``_`` in *word* match as plain text. The
    read sets a LOCAL ``statement_timeout`` of :data:`NAMED_STATEMENT_MS`
    first. Each row holds the id, the sender name and the sender address.
    :func:`search_messages` does not change for its other callers.
    """
    held = " ".join(str(word or "").split()).lower()
    if not held:
        return []
    from gateway.routes.projects.filters import like_escape

    params: dict[str, Any] = {"uid": user.email or "anonymous",
                              "held": f"%{like_escape(held)}%", "lim": max(1, int(limit))}
    scope = _account_scope(None, params, pooled_only=True, level="read")
    folder = folder_scope("all", params, include_sent=True) or "true"
    sql = _NAMED_MAIL_SQL.format(scope=scope, folder=folder, outbound=NOT_OUTBOUND_SQL)
    async with _tenant_session() as db:
        await db.execute(text(_RELATED_LIMIT_SQL), {"ms": str(NAMED_STATEMENT_MS)})
        rows = (await db.execute(text(sql), params)).fetchall()
    return [{"id": str(r.id), "name": str(r.name or ""), "email": str(r.email or "")}
            for r in rows]


# ── The backfill of the stored vector (WS-KG KG-3a, migration 314) ──────────

#: The rows that one transaction of the backfill fills.
BACKFILL_BATCH = 1000

_NO_ID = "00000000-0000-0000-0000-000000000000"


async def backfill_fts(
    org: str, *, batch: int = BACKFILL_BATCH, pause_s: float = 0.2,
    max_batches: int | None = None,
) -> dict[str, int]:
    """Fill ``email_messages.fts`` for each row of *org* that has none.

    Each batch is one short transaction through the tenant seam, so FORCE RLS
    binds *org*. The batches walk the primary key, so a batch never reads a
    row twice. A second run finds no NULL and writes nothing. A run that stops
    keeps its committed batches, and the next run takes the rest.

    The UPDATE sets only ``fts``, so the trigger of 314 does not fire. It
    writes ``_FTS_VECTOR``, the expression of the trigger. *pause_s* is the
    sleep between batches, so a sync does not wait behind the backfill.
    *max_batches* stops the run early, for a test. Returns ``batches`` and
    ``filled``.
    """
    counts = {"batches": 0, "filled": 0}
    last = _NO_ID
    while max_batches is None or counts["batches"] < max_batches:
        async with _tenant_session(org) as db:
            ids = (await db.execute(text(
                "WITH b AS (SELECT em.id FROM email_messages em"
                " WHERE em.organization_id = CAST(:org AS uuid)"
                " AND em.fts IS NULL AND em.id > CAST(:last AS uuid)"
                " ORDER BY em.id LIMIT :n FOR UPDATE)"
                f" UPDATE email_messages em SET fts = {_FTS_VECTOR}"
                " FROM b WHERE em.id = b.id RETURNING em.id"),
                {"org": org, "last": last, "n": batch},
            )).scalars().all()
        if not ids:
            break
        counts["batches"] += 1
        counts["filled"] += len(ids)
        last = str(max(ids, key=str))
        if pause_s > 0:
            await asyncio.sleep(pause_s)
    return counts
