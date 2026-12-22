"""The fake email gateway of the measure: synthetic mail, no customer data.

It EXTENDS the ``Gateway`` of ``tests/unit/test_one_assistant_email.py``,
the fake of the five-turn email chat (H-412: one harness, not a second one).
That fake answers the five turns. This one adds a mailbox of synthetic mail,
so the email tools can list, search, read, read a thread, read a file and
reply. A route that this class does not answer goes to the five-turn fake.

The gateway is the only fake. The email tools, the orchestrator, the
delegation and the cards are the real code. A test fake must answer each
route that a tool reaches, because a live run with real specialists refuses
every host send that is not the Router (``RoutingHarness.allow``).
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx

from tests.unit.test_one_assistant_email import (
    BOXES,
    DRAFT,
    HOME,
    KIRAN,
    MAIL,
    SAGAR,
    WORK,
    Gateway,
)

__all__ = [
    "BOXES",
    "DRAFT",
    "HOME",
    "KIRAN",
    "MAIL",
    "NO_TEXT_REASON",
    "SAGAR",
    "WORK",
    "Attachment",
    "Mail",
    "Mailbox",
    "draft_id_for",
    "uid",
]

#: The words of the gateway's attachment route for a file with no text
#: (``routes/email/transport/attachments.py``, ``_NO_TEXT_REASON``).
NO_TEXT_REASON = (
    "This file holds no text that I can read. A scanned page is an image, "
    "and I cannot read the text of an image."
)

#: The member's own address, in the Work mailbox.
ME = "vj@hathilabs.test"
_WORK_LABEL = "Work · vj@hathilabs.test"
_HOME_LABEL = "Personal · vjvarada@gmail.test"
_MISS = object()

#: Words that a search drops, as a full-text search does.
_STOP = frozenset({
    "the", "and", "for", "from", "with", "about", "this", "that", "mail", "mails",
    "email", "emails", "any", "all", "what", "did", "does", "send", "sent", "anything",
    "inbox", "my", "me", "in", "of", "to", "a", "an", "on", "or", "is",
})


def uid(n: int) -> str:
    """A fixed UUID for fixture *n*. The tools refuse an id that is not a UUID."""
    return f"7a5e0000-0000-4000-8000-{n:012d}"


def draft_id_for(message_id: str) -> str:
    """The id of the draft that a reply card to *message_id* saves.

    The five-turn mail keeps the five-turn draft, ``DRAFT``."""
    return DRAFT if message_id == MAIL or not message_id.startswith("7a5e") \
        else f"d-{message_id[-6:]}"


@dataclass(frozen=True)
class Attachment:
    """A file of a mail. ``text`` None is a scanned file: it holds no text."""

    id: str
    filename: str
    text: str | None = None
    mime_type: str = "application/pdf"


@dataclass(frozen=True)
class Mail:
    """One synthetic mail. ``days_ago`` places it before the run."""

    id: str
    sender: str
    address: str
    subject: str
    body: str
    days_ago: float
    account_id: str = WORK
    is_read: bool = False
    needs_reply: bool = False
    folder: str = "inbox"
    thread_id: str = ""
    attachments: tuple[Attachment, ...] = ()
    to: tuple[str, ...] = (ME,)

    def received_at(self, now: datetime) -> str:
        return (now - timedelta(days=self.days_ago)).isoformat()

    def first_name(self) -> str:
        return self.sender.split()[0] if self.sender else "there"


def _terms(query: str) -> list[list[str]]:
    """The alternatives of a query (``A OR B``), each a list of words."""
    out: list[list[str]] = []
    for part in re.split(r"\s+OR\s+", query or "", flags=re.IGNORECASE):
        words = [w for w in re.findall(r"[a-z0-9][a-z0-9.@\-]*", part.lower())
                 if len(w) > 1 and w not in _STOP]
        if words:
            out.append(words)
    return out


#: The folders that ``folder=all`` leaves out (``routes/email/core.py``). A list of
#: All leaves out sent mail and drafts too (``FOLDER_ALL_EXCLUDES``). A search of
#: All keeps them (``FOLDER_ALL_SEARCH_EXCLUDES``).
_ALL_LIST_SKIPS = frozenset({"junk", "trash", "sent", "drafts"})
_ALL_SEARCH_SKIPS = frozenset({"junk", "trash"})

#: The GET routes that the five-turn fake answers on purpose. Any other GET that
#: falls through to it gets its bare ``{}``, which reads as "no mail". The fake
#: records that route in ``unknown``, so a scripted run reports the gap.
_BASE_GETS = frozenset({"/email/accounts", "/email/drafts/scheduled",
                        f"/email/messages/{DRAFT}", f"/email/messages/{DRAFT}/full-body"})
_BASE_POSTS = frozenset({"/email/reply-card", "/email/reply-card/act", "/email/held-card",
                         "/email/held-card/act", "/email/rules"})
#: The other writes whose bare ``{}`` is the right answer: a draft saved, a mail moved or
#: flagged, and a draft discarded.
_KNOWN_WRITES = re.compile(r"PUT /email/drafts|(?:PATCH|DELETE) /email/messages/[^/]+")


def _in_folder(m: "Mail", folder: str, *, search: bool) -> bool:
    """*m* is in *folder*, as ``folder_scope`` reads it. No folder spans every folder."""
    key = folder.strip().lower()
    if not key:
        return True
    if key == "all":
        return m.folder.lower() not in (_ALL_SEARCH_SKIPS if search else _ALL_LIST_SKIPS)
    if key == "starred":
        return False  # no synthetic mail is starred
    return m.folder.lower() == key


def _bare_words(query: str) -> list[str]:
    """The words of a query with no websearch operator (``search._bare_words``)."""
    if '"' in query or re.search(r"(?:^|\s)-", query) or re.search(
            r"(?:^|\s)or(?:\s|$)", query, re.IGNORECASE):
        return []
    return re.findall(r"[^\W_]+", query)[:8]


def _has(word: str, text: str) -> bool:
    """*word* in *text*, with a plural "s" taken off."""
    return word in text or (word.endswith("s") and word[:-1] in text)


class Mailbox(Gateway):
    """The five-turn fake, with a mailbox of synthetic mail."""

    def __init__(self, mails: tuple[Mail, ...] | list[Mail] = ()) -> None:
        super().__init__()
        self.mails = tuple(mails)
        #: Each reply card that the gateway prepared, by message id.
        self.preps: dict[str, dict[str, Any]] = {}
        #: Each draft that a reply card saved, by draft id. The five-turn
        #: draft (``DRAFT``) stays with the five-turn fake.
        self.drafts: dict[str, dict[str, Any]] = {}
        #: The draft of the held card that shows now, and each draft sent.
        self.held_for = ""
        self.sent_drafts: list[str] = []
        #: Task 2874. Each forward that a card sent (held card or plain), the replies that a
        #: card SENT, the threads marked done, and the drafts that the member discarded on a
        #: reply card (the browser posts the trash of the card's draft, ``ReplyCardForm``).
        self.forwards: list[dict[str, Any]] = []
        self.sent_replies: list[dict[str, Any]] = []
        self.resolved: list[dict[str, Any]] = []
        self.trashed: set[str] = set()
        #: The forward card that shows now (the held card of kind ``forward``).
        self.held_forward: dict[str, Any] | None = None
        #: Each route that no fixture answers: "GET /email/x". A scripted run reports it
        #: (``unknown_routes``), as the work fake does. Task 6364: before this list,
        #: ``GET /email/search`` answered ``{}`` and read as "no mail" with no trace.
        self.unknown: list[str] = []
        #: Task 6364. Each new-mail card that ``send_email`` recorded, by card id, and each
        #: new mail that a card sent (``POST /email/new-card`` and ``/new-card/act``).
        self.new_cards: dict[str, dict[str, Any]] = {}
        self.sent_new: list[dict[str, Any]] = []
        self.now = datetime.now(UTC)
        self.by_id = {m.id: m for m in self.mails}
        self.by_attachment = {a.id: (m, a) for m in self.mails for a in m.attachments}

    # ── rows ─────────────────────────────────────────────────────────────────

    def _row(self, m: Mail) -> dict[str, Any]:
        return {
            "id": m.id, "account_id": m.account_id, "subject": m.subject,
            "from_address": {"name": m.sender, "email": m.address},
            "received_at": m.received_at(self.now), "is_read": m.is_read,
            "is_starred": False, "has_attachments": bool(m.attachments),
            "snippet": " ".join(m.body.split())[:80], "thread_id": m.thread_id,
            "folder": m.folder,
            # EMR-1 (task 4678): the thread state that the real route gives.
            "reply_status": "NEEDS_REPLY" if m.needs_reply else None,
            "answered_later": self._answered_later(m),
        }

    def _answered_later(self, m: Mail) -> bool:
        """The member sent a mail in the thread of *m* after *m* (EMR-1)."""
        return m.folder != "sent" and bool(m.thread_id) and any(
            o.folder == "sent" and o.thread_id == m.thread_id
            and o.account_id == m.account_id and o.days_ago < m.days_ago
            for o in self.mails)

    def _full(self, m: Mail) -> dict[str, Any]:
        return {
            **self._row(m),
            "to_addresses": [{"email": a} for a in m.to], "cc_addresses": [],
            "body_text": m.body, "body_trimmed": False,
            "attachments": [{"id": a.id, "filename": a.filename, "mime_type": a.mime_type}
                            for a in m.attachments],
        }

    def _matches(self, m: Mail, p: dict[str, Any]) -> bool:
        if p.get("thread_id"):
            return m.thread_id == p["thread_id"] and (
                not p.get("account_id") or m.account_id == p["account_id"])
        if not _in_folder(m, str(p.get("folder") or "inbox"), search=False):
            return False
        if str(p.get("unanswered")).lower() == "true" and self._answered_later(m):
            return False
        if p.get("account_id") and m.account_id != p["account_id"]:
            return False
        if str(p.get("is_read") or "") == "false" and m.is_read:
            return False
        if str(p.get("has_attachments") or "") == "true" and not m.attachments:
            return False
        if p.get("from_email") and str(p["from_email"]).lower() not in m.address.lower():
            return False
        if p.get("received_after"):
            try:
                after = datetime.fromisoformat(str(p["received_after"]))
            except ValueError:
                after = None
            if after is not None and self.now - timedelta(days=m.days_ago) < after:
                return False
        query = _terms(str(p.get("query") or ""))
        if query:
            text = self._text_of(m)
            return any(all(_has(w, text) for w in alt) for alt in query)
        return True

    def _list(self, p: dict[str, Any]) -> dict[str, Any]:
        found = [m for m in self.mails if self._matches(m, p)]
        oldest_first = bool(p.get("thread_id")) or p.get("sort") == "oldest"
        found.sort(key=lambda m: m.days_ago, reverse=oldest_first)
        size = int(p.get("page_size") or 25)
        page = int(p.get("page") or 1)
        rows = [self._row(m) for m in found[(page - 1) * size: page * size]]
        return {"total": len(found), "emails": rows}

    def _text_of(self, m: Mail) -> str:
        # A sent mail is found by its recipients too, as the Sent folder of a mail
        # client is (the pilot of 2026-11-18 searched Sent for "Priya").
        sent_to = " ".join(m.to) if m.folder == "sent" else ""
        return f"{m.subject} {m.body} {m.sender} {m.address} {sent_to}".lower()

    def _search_hit(self, m: Mail, p: dict[str, Any], any_word: bool) -> bool:
        """*m* passes the filters of ``GET /email/search`` (``transport/search.py``)."""
        if not _in_folder(m, str(p.get("folder") or ""), search=True):
            return False
        if p.get("account_id") and m.account_id != p["account_id"]:
            return False
        if str(p.get("is_read") or "").lower() == "false" and m.is_read:
            return False
        if str(p.get("is_read") or "").lower() == "true" and not m.is_read:
            return False
        if str(p.get("is_starred") or "").lower() == "true":
            return False
        if str(p.get("has_attachments") or "").lower() == "true" and not m.attachments:
            return False
        if str(p.get("has_attachments") or "").lower() == "false" and m.attachments:
            return False
        who = str(p.get("from_addr") or "").lower()
        if who and who not in f"{m.sender} {m.address}".lower():
            return False  # the route matches the sender's name or address
        if p.get("received_after"):
            try:
                after = datetime.fromisoformat(str(p["received_after"]))
            except ValueError:
                after = None
            if after is not None and self.now - timedelta(days=m.days_ago) < after:
                return False
        query = str(p.get("q") or "").strip()
        if not query:
            return True
        text = self._text_of(m)
        if any_word:
            return any(_has(w.lower(), text) for w in _bare_words(query))
        return any(all(_has(w, text) for w in alt) for alt in _terms(query))

    def _search(self, p: dict[str, Any]) -> dict[str, Any]:
        """``GET /email/search``: the search bar, and ``query_inbox(everywhere=true)``.

        It takes ``q`` and ``from_addr`` (not ``query`` and ``from_email``). ``folder=all``
        keeps sent mail. With words, the best match comes first: the fake ranks by the
        count of query words in the mail, then the newest. On page 1, when no mail holds
        every word of a query of two or more bare words, it searches again with ANY word
        and answers ``broadened: true``. It sends no ``total_exact``: the count is exact."""
        size = int(p.get("page_size") or 50)
        page = int(p.get("page") or 1)
        query = str(p.get("q") or "").strip()
        found = [m for m in self.mails if self._search_hit(m, p, any_word=False)]
        broadened = False
        if not found and query and page == 1 and len(_bare_words(query)) >= 2:
            found = [m for m in self.mails if self._search_hit(m, p, any_word=True)]
            broadened = bool(found)
        words = [w.lower() for w in _bare_words(query)] or [w for a in _terms(query) for w in a]

        def score(m: Mail) -> tuple[int, float]:
            text = self._text_of(m)
            return (-sum(1 for w in words if _has(w, text)), m.days_ago)

        found.sort(key=score if query else (lambda m: (0, m.days_ago)))
        rows = []
        for m in found[(page - 1) * size: page * size]:
            hit = next((w for w in words if _has(w, m.body.lower())), "")
            highlight = ""
            if hit:
                at = m.body.lower().find(hit if hit in m.body.lower() else hit[:-1])
                piece = " ".join(m.body[max(0, at - 60): at + 100].split())
                highlight = piece
            rows.append({**self._row(m), "rank": 0.0, "sim": 0.0,
                         "highlight": highlight, "thread_count": 1, "also_in": []})
        return {"emails": rows, "total": len(found), "page": page, "page_size": size,
                "query": query, "hybrid": False, "broadened": broadened}

    def _facets(self, p: dict[str, Any]) -> dict[str, Any]:
        """``GET /email/messages/facets``: the counts of one folder. No synthetic mail
        carries a label, so each mail of the folder counts as having none."""
        mails = [m for m in self.mails
                 if _in_folder(m, str(p.get("folder") or "inbox"), search=False)
                 and (not p.get("account_id") or m.account_id == p["account_id"])]
        return {"labels": {}, "total": len(mails),
                "unread": sum(1 for m in mails if not m.is_read), "uncategorized": len(mails)}

    def _priority(self, p: dict[str, Any]) -> dict[str, Any]:
        """``GET /email/priority`` (``transport/messages.py``, ``priority_inbox``): the
        newest inbox mail of each thread of the last ``days``, scored as the route
        scores it. No synthetic mail is starred, high or from a sender category."""
        days = float(p.get("days") or 30)
        latest: dict[str, Mail] = {}
        for m in self.mails:
            if (m.folder != "inbox" or m.days_ago > days
                    or (p.get("account_id") and m.account_id != p["account_id"])):
                continue
            key = m.thread_id or m.id
            if key not in latest or m.days_ago < latest[key].days_ago:
                latest[key] = m

        def score(m: Mail) -> int:
            return (100 if m.needs_reply else 0) + (0 if m.is_read else 40)

        ranked = sorted(latest.values(), key=lambda m: (-score(m), m.days_ago))
        start, size = int(p.get("offset") or 0), int(p.get("limit") or 20)
        out = []
        for m in ranked[start:start + size]:
            reasons = [w for w, on in (("needs reply", m.needs_reply), ("unread", not m.is_read))
                       if on]
            out.append({"message_id": m.id, "thread_id": m.thread_id, "subject": m.subject,
                        "from": m.sender, "from_email": m.address,
                        "received_at": m.received_at(self.now), "is_read": m.is_read,
                        "reply_status": "NEEDS_REPLY" if m.needs_reply else None,
                        "sender_category": None, "score": score(m),
                        "reason": ", ".join(reasons) or "recent"})
        return {"emails": out, "count": len(out), "days": int(days)}

    def _folders(self, account_id: str) -> list[dict[str, Any]]:
        """``GET /email/accounts/{id}/folders``: each folder that holds synthetic mail."""
        names = sorted({m.folder for m in self.mails if m.account_id == account_id})
        return [{"name": n.capitalize(), "provider_folder_id": n, "type": "system",
                 "message_count": sum(1 for m in self.mails
                                      if m.account_id == account_id and m.folder == n),
                 "unread_count": sum(1 for m in self.mails if m.account_id == account_id
                                     and m.folder == n and not m.is_read)} for n in names]

    # ── routes ───────────────────────────────────────────────────────────────

    def _answer_get(self, path: str, p: dict[str, Any]) -> Any:  # noqa: C901 - one route table
        if path == "/email/messages":
            return self._list(p)
        if path == "/email/search":
            return self._search(p)
        if path == "/email/messages/facets":
            return self._facets(p)
        if path == "/email/priority":
            return self._priority(p)
        if path == "/email/insights":
            # Insights is dark for the synthetic org: the route's ``_dark`` answer. The
            # tool then says to search the mail with query_inbox.
            return {"available": False, "enabled": False, "rows": [], "total_count": 0,
                    "truncated": False, "totals": []}
        if path == "/email/rules":
            # The route answers ``{"rules": [...]}``. The five-turn fake answers a bare
            # list, and each reader of the rules then raises on ``.get``.
            return {"rules": [{"id": f"rule-{i + 1}", "enabled": True, "actions": [], **b}
                              for i, b in enumerate(self.posts("/email/rules"))]}
        if path == "/email/contacts/sent-from":
            return self._sent_from(str(p.get("emails") or ""))
        if path == "/email/assistant/always-copy/match":
            return {"people": []}  # the member keeps no always-copy rule
        box = re.fullmatch(r"/email/accounts/([^/]+)/(labels|folders)", path)
        if box:
            return [] if box.group(2) == "labels" else self._folders(box.group(1))
        if path == "/email/reply-zero":
            threads = [{"message_id": m.id, "subject": m.subject,
                        "from": f"{m.sender} <{m.address}>"}
                       for m in self.mails if m.needs_reply
                       and (not p.get("account_id") or m.account_id == p["account_id"])]
            return {"threads": threads}
        if path == "/email/contacts/suggest":
            q = str(p.get("q") or "").lower()
            people = [("Kiran", KIRAN, "org"), ("Dr Sagar", SAGAR, "sent")]
            people += [(m.sender, m.address, "sent") for m in self.mails if m.folder == "inbox"]
            seen: set[str] = set()
            out = []
            for name, addr, src in people:
                if addr in seen or not q or q not in f"{name} {addr}".lower():
                    continue
                seen.add(addr)
                out.append({"name": name, "email": addr, "source": src, "match": "exact"})
            if out or not q:
                return out
            # The gateway's fallback (``contacts.py``, ``match="closest"``): the same
            # ``acb_common.name_match`` that ``resolve_person`` uses scores a near spelling.
            from acb_common.name_match import is_near

            for name, addr, src in people:
                if addr not in seen and is_near(q, name):
                    seen.add(addr)
                    out.append({"name": name, "email": addr, "source": src, "match": "closest"})
            return out
        if path == "/email/drafts/seal":
            saved = self.drafts.get(str(p.get("draft_id") or ""))
            if saved is not None:
                return {"subject": saved["subject"], "text_digest": f"digest-{saved['id']}",
                        "body_text": saved["body"]}
            return {"subject": "Re: Quote for the clinic", "text_digest": "digest-1",
                    "body_text": "Dear Dr Sagar,\n\nThank you. We accept.\n\nVJ"}
        if path == "/email/recent-reply":
            return {}
        if path == "/email/reply-card/draft-state":
            did = str(p.get("draft_id") or "")
            return {"draft_id": did, "in_drafts": did not in self.trashed}
        m = re.fullmatch(r"/email/messages/([^/]+)(/full-body)?", path)
        if m and m.group(1) in self.drafts:
            saved = self.drafts[m.group(1)]
            if m.group(2):
                return {"subject": saved["subject"], "from": ME, "body_text": saved["body"]}
            return {"id": saved["id"], "account_id": saved["account_id"], "folder": "drafts",
                    "subject": saved["subject"], "body_text": saved["body"],
                    "to_addresses": [{"email": a} for a in saved["to"]],
                    "cc_addresses": [{"email": a} for a in saved["cc"]]}
        if m and m.group(1) in self.by_id:
            mail = self.by_id[m.group(1)]
            if m.group(2):
                return {"subject": mail.subject, "from": f"{mail.sender} <{mail.address}>",
                        "body_text": mail.body}
            return self._full(mail)
        return _MISS

    def _sent_from(self, emails: str) -> dict[str, str]:
        """``GET /email/contacts/sent-from``: for each address, the mailbox that the
        member last wrote to it from. An address that no sent mail names is left out."""
        out: dict[str, str] = {}
        for addr in [a.strip().lower() for a in emails.split(",") if a.strip()]:
            sent = sorted((m for m in self.mails if m.folder == "sent"
                           and addr in [t.lower() for t in m.to]), key=lambda m: m.days_ago)
            if sent:
                out[addr] = sent[0].account_id
        return out

    def _new_card(self, body: dict[str, Any]) -> dict[str, Any]:
        """``POST /email/new-card`` (``automation/new_mail_card.py``): record the mail of
        the card and answer its form. It sends nothing."""
        card_id = f"c0ffee02{len(self.new_cards) + 1:024d}"
        aid = str(body.get("account_id") or WORK)
        rec = {"account_id": aid, "subject": str(body.get("subject") or ""),
               "body": str(body.get("body") or ""),
               **{k: [str(a) for a in body.get(k) or []] for k in ("to", "cc", "bcc")}}
        self.new_cards[card_id] = rec
        return {"card_id": card_id, "mailbox": _HOME_LABEL if aid == HOME else _WORK_LABEL,
                "subject": rec["subject"], "body": rec["body"], "to": rec["to"],
                "cc": rec["cc"], "bcc": rec["bcc"], "files": []}

    def _new_card_act(self, body: dict[str, Any]) -> dict[str, Any] | None:
        """``POST /email/new-card/act``: the member's answer of the card, read with the
        real parser. The people are the ticked subset of the record, as the route keeps
        them. None: no record, or no answer that the route takes."""
        from acb_skills.reply_card import parse_new_mail_answer

        rec = self.new_cards.pop(str(body.get("card_id") or ""), None)
        choice = parse_new_mail_answer(body.get("answer"))
        if rec is None or choice is None:
            return None
        people = {k: [a for a in rec[k] if a.lower() in {t.lower() for t in getattr(choice, k)}]
                  for k in ("to", "cc", "bcc")}
        if not people["to"]:
            return None
        out = {"ok": True, **people, "subject": choice.subject, "body": choice.body,
               "edited": (choice.subject, choice.body) != (rec["subject"], rec["body"]),
               "left_out": sum(len(rec[k]) - len(people[k]) for k in people), "files": 0}
        if choice.action == "send":
            self.sent_new.append({"account_id": rec["account_id"], **out})
            mail = Mail(id=f"sent-{len(self.mails) + 1}", sender="VJ", address=ME,
                        subject=choice.subject, body=choice.body, days_ago=0.0,
                        account_id=rec["account_id"], is_read=True, folder="sent",
                        to=tuple(people["to"]))
            self.mails = (*self.mails, mail)
            self.by_id[mail.id] = mail
            return {**out, "action": "send", "id": mail.id}
        return {**out, "action": "save", "draft_id": f"d-new-{len(self.sent_new) + 1}"}

    def _attachment_text(self, aid: str) -> dict[str, Any]:
        mail, att = self.by_attachment[aid]
        del mail
        base = {"filename": att.filename, "mime_type": att.mime_type}
        if att.text is None:
            return {**base, "kind": "no_text", "reason": NO_TEXT_REASON}
        return {**base, "kind": "pdf", "text": att.text, "chars": len(att.text)}

    def _prep(self, body: dict[str, Any]) -> dict[str, Any]:
        mid = str(body.get("message_id") or "")
        mail = self.by_id.get(mid)
        name = mail.sender if mail else "Dr Sagar"
        addr = mail.address if mail else SAGAR
        subject = f"Re: {mail.subject}" if mail else "Re: Quote for the clinic"
        if str(body.get("draft") or "").strip():
            text = str(body["draft"])
        elif str(body.get("instruction") or "").strip():
            text = f"Dear {name},\n\n{body['instruction']}\n\nVJ"
        else:
            text = f"Dear {name},\n\nThank you for your mail. We accept.\n\nVJ"
        cc = [str(a) for a in body.get("cc") or []]
        prep = {
            "message_id": mid, "subject": subject, "body": text,
            "mailbox": _HOME_LABEL if mail and mail.account_id == HOME else _WORK_LABEL,
            "draft_id": draft_id_for(mid),
            "recipients": {"reply": {"to": [addr], "cc": cc},
                           "reply_all": {"to": [addr], "cc": cc}},
            "classes": {addr: "known", **dict.fromkeys(cc, "org")},
        }
        self.preps[mid] = prep
        return prep

    def _act(self, body: dict[str, Any]) -> dict[str, Any]:
        mid = str(body.get("message_id") or "")
        prep = self.preps.get(mid) or self._prep({"message_id": mid})
        raw = str(body.get("answer") or "")
        try:
            choice = json.loads(raw.split(" ", 1)[1]).get("reply") or {}
        except (IndexError, ValueError, AttributeError):
            choice = {}
        to = prep["recipients"]["reply"]["to"]
        cc = list(choice.get("cc") or [])
        action = choice.get("action") or "save"
        if action == "save" and prep["draft_id"] != DRAFT:
            mail = self.by_id.get(mid)
            self.drafts[prep["draft_id"]] = {
                "id": prep["draft_id"], "message_id": mid, "subject": prep["subject"],
                "body": str(choice.get("body") or prep["body"]), "to": list(to), "cc": cc,
                "account_id": mail.account_id if mail else WORK,
            }
        if action == "send":
            self.sent_replies.append({"message_id": mid, "to": list(to), "cc": cc,
                                      "body": str(choice.get("body") or prep["body"])})
            self._file_sent(mid, prep["subject"], str(choice.get("body") or prep["body"]), to)
        return {"action": action, "draft_id": prep["draft_id"], "to": to, "cc": cc,
                "subject": prep["subject"], "mailbox": prep["mailbox"]}

    def _file_sent(self, message_id: str, subject: str, body: str, to: Any) -> None:
        """Put a sent reply in the Sent folder and in its thread, so a later turn finds it.

        Before the pilot of 2026-11-18 a send stayed only in ``sent_replies``. So turn 2 of
        case 3 searched Sent, found nothing, and doubted the send: a harness fault."""
        original = self.by_id.get(message_id)
        mail = Mail(
            id=f"sent-{len(self.mails) + 1}", sender="VJ", address=ME, subject=subject,
            body=body, days_ago=0.0, account_id=original.account_id if original else WORK,
            is_read=True, folder="sent",
            thread_id=(original.thread_id or original.id) if original else "",
            to=tuple(str(a) for a in (to or ())))
        self.mails = (*self.mails, mail)
        self.by_id[mail.id] = mail

    def trash_draft(self, draft_id: str) -> None:
        """The member's Discard on a reply card: the browser trashes the card's draft."""
        self.trashed.add(draft_id)

    def _held_forward_card(self, body: dict[str, Any]) -> dict[str, Any]:
        """The held card of kind ``forward`` (``held_card._forward_card``): a row for
        each person, and the note in the context."""
        mid = str(body.get("message_id") or "")
        mail = self.by_id.get(mid)
        subject = mail.subject if mail else "(no subject)"
        people = [*[str(a) for a in body.get("to") or []], *[str(a) for a in body.get("cc") or []]]
        self.held_forward = {"message_id": mid, "to": [str(a) for a in body.get("to") or []],
                             "cc": [str(a) for a in body.get("cc") or []],
                             "note": str(body.get("note") or ""), "files": []}
        return {"title": "Forward this email?", "detail": f"To {', '.join(people)}",
                "context": f"Forwarding the email: {subject}{chr(10)}{chr(10)}Your note above it:"
                           f"{chr(10)}{body.get('note') or '(no note)'}",
                "card_id": f"c0ffee01{mid[-6:]:0>24}",
                "rows": [{"id": f"r-{i}", "label": a, "checked": True}
                         for i, a in enumerate(people)]}

    def _held(self, body: dict[str, Any]) -> dict[str, Any]:
        """The held card of a draft that a reply card saved."""
        saved = self.drafts[str(body.get("draft_id"))]
        self.held_for = saved["id"]
        people = [*saved["to"], *saved["cc"]]
        return {"title": "Send this draft?", "detail": f"To {', '.join(saved['to'])}",
                "context": saved["body"], "card_id": f"c0ffee00{saved['id'][-6:]:0>24}",
                "rows": [{"id": f"r-{i}", "label": a, "checked": True}
                         for i, a in enumerate(people)]}

    # ── the verbs that the email agent's module calls ────────────────────────

    async def get(self, path: str, params: dict | None = None) -> Any:
        found = self._answer_get(path, dict(params or {}))
        if found is _MISS:
            if path not in _BASE_GETS:
                self.unknown.append(f"GET {path}")
            return await super().get(path, params)
        self.calls.append(("GET", path, params))
        return found

    async def post(self, path: str, body: Any) -> Any:
        if path == "/email/reply-card":
            self.calls.append(("POST", path, body))
            return self._prep(dict(body or {}))
        if path == "/email/reply-card/act":
            self.calls.append(("POST", path, body))
            return self._act(dict(body or {}))
        if path == "/email/new-card":
            self.calls.append(("POST", path, body))
            return self._new_card(dict(body or {}))
        if path == "/email/new-card/act":
            self.calls.append(("POST", path, body))
            done = self._new_card_act(dict(body or {}))
            if done is None:
                # The route answers 409 or 422 here. The run reports it as a fault of the fake
                # or of the card answer, never as a mail that went.
                self.unknown.append("POST /email/new-card/act (refused answer)")
                return {}
            return done
        draft = str((body or {}).get("draft_id") or "")
        if path == "/email/held-card" and (body or {}).get("kind") == "forward":
            self.calls.append(("POST", path, body))
            return self._held_forward_card(dict(body))
        if path == "/email/held-card/act" and self.held_forward is not None:
            self.calls.append(("POST", path, body))
            sent, self.held_forward = self.held_forward, None
            self.forwards.append(sent)
            return {"ok": True, "action": "forward", "id": f"fw-{len(self.forwards)}", "files": 0,
                    "to": sent["to"], "cc": sent["cc"], "bcc": []}
        if path == "/email/forward":
            self.calls.append(("POST", path, body))
            self.forwards.append({"message_id": (body or {}).get("message_id"),
                                  "to": list((body or {}).get("to") or []),
                                  "cc": list((body or {}).get("cc") or []),
                                  "note": str((body or {}).get("note") or ""), "files": []})
            mail = self.by_id.get(str((body or {}).get("message_id") or ""))
            return {"id": f"fw-{len(self.forwards)}", "attachments": [],
                    "subject": mail.subject if mail else ""}
        if path == "/email/reply-zero/resolve":
            self.calls.append(("POST", path, body))
            self.resolved.append(dict(body or {}))
            return {}
        if path == "/email/held-card" and draft in self.drafts:
            self.calls.append(("POST", path, body))
            return self._held(dict(body))
        if path == "/email/held-card/act" and self.held_for in self.drafts:
            self.calls.append(("POST", path, body))
            saved = self.drafts[self.held_for]
            self.sent_drafts.append(saved["id"])
            self._file_sent(saved["message_id"], saved["subject"], saved["body"], saved["to"])
            return {"to": saved["to"], "cc": saved["cc"]}
        if path == "/email/drafts/send" and draft in self.drafts:
            self.calls.append(("POST", path, body))
            self.sent_drafts.append(draft)
            saved = self.drafts[draft]
            self._file_sent(saved["message_id"], saved["subject"], saved["body"], saved["to"])
            return {}
        if path not in _BASE_POSTS:
            self.unknown.append(f"POST {path}")
        return await super().post(path, body)

    async def delete(self, path: str) -> Any:
        self._note_write("DELETE", path)
        self.calls.append(("DELETE", path, None))
        return {}

    async def patch(self, path: str, body: Any) -> Any:
        self._note_write("PATCH", path)
        return await super().patch(path, body)

    async def put(self, path: str, body: Any) -> Any:
        self._note_write("PUT", path)
        return await super().put(path, body)

    def _note_write(self, method: str, path: str) -> None:
        """Record a write that no fixture takes (:data:`_KNOWN_WRITES`)."""
        if not _KNOWN_WRITES.fullmatch(f"{method} {path}"):
            self.unknown.append(f"{method} {path}")

    async def request(self, method: str, path: str, **kwargs: Any) -> httpx.Response:
        """The module's ``_request``: the one tool that calls it is the file read."""
        hit = re.fullmatch(r"/email/attachments/([^/]+)/text", path)
        if method == "GET" and hit and hit.group(1) in self.by_attachment:
            self.calls.append(("GET", path, kwargs.get("params")))
            return httpx.Response(200, json=self._attachment_text(hit.group(1)))
        if method == "GET":
            data = await self.get(path, kwargs.get("params"))
        elif method == "POST":
            data = await self.post(path, kwargs.get("json"))
        elif method == "PUT":
            data = await self.put(path, kwargs.get("json"))
        elif method == "PATCH":
            data = await self.patch(path, kwargs.get("json"))
        else:
            data = await self.delete(path)
        return httpx.Response(200, json=data)

    def writes(self, path: str) -> list[Any]:
        """The bodies of each POST to *path*."""
        return self.posts(path)


def install(mp: Any, module: Any, gateway: Mailbox) -> None:
    """Point the email agent's gateway verbs at *gateway*, through *mp*."""
    mp.setattr(module, "_get", gateway.get)
    mp.setattr(module, "_post", gateway.post)
    mp.setattr(module, "_patch", gateway.patch)
    mp.setattr(module, "_put", gateway.put)
    mp.setattr(module, "_delete", gateway.delete)
    mp.setattr(module, "_request", gateway.request)
