"""S2 email: the OWNER's mailbox of the Kaveri demo, sorted and triaged.

One mailbox, ``ishaan@kaveri.example``, owned by the OWNER (``user_id`` is his
sign-in address, as every email reader compares it). About 400 threads over
the last 89 days: customer RFQs and purchase orders, supplier quotes, delivery
delays, quality complaints, invoices and payment reminders, internal mail
between the members, newsletters and some noise. Every thread carries a label
(``email_messages.categories``) and a priority (``importance``). The business
threads carry a Reply Zero status (``email_thread_status``: NEEDS_REPLY is
"waiting on me", AWAITING is "waiting on them"). The module also writes the
sender categories (``email_senders``), the insight cards (``email_insights``),
the rule history (``email_executed_rules``) and a few AI drafts
(``email_ai_drafts`` plus the matching row in the drafts folder).

The hero threads follow ``world.STORYLINES`` (thread keys, deal keys and
contacts) and the S6 prompts: Orbit is late on ``deccan-bearing-delivery``,
Nilgiri has a quality complaint, and Raghav (``nilgiri-1``) sent the latest
RFQ. Each inbound mail names its sender by the world address, so the CRM
timeline (S3) finds the threads by contact address.

Volume comes from code templates and one ``random.Random`` with a fixed string
seed, never the wall clock. Times count back from :func:`clock`, so a reset
stays fresh. Every id is ``ctx.sid(...)``. ``reset`` deletes only rows with
those ids, in the bound tenant.

**Nothing can send, fetch or call out.** How the code proves it:

1. ``sync_enabled = false``. The sync sweep reads only ``WHERE sync_enabled =
   true`` (``email_ingestion/scheduler.py`` ``_sweep_one_org``). Every
   post-sync hook (rules, Reply Zero, follow-ups, digest, Insights job,
   auto-lead, embeddings, body backfill) runs only after a sync of that
   mailbox, so none of them runs.
2. No push channel. ``webhook_subscription_id``, ``webhook_client_state`` and
   ``last_history_id`` stay NULL, so no Graph or Gmail push maps to the row.
3. The credential is a placeholder in the stored shape (url-safe base64), and
   it is not a Fernet token. ``acb_llm.key_store.decrypt`` raises
   ``InvalidToken`` on it. Each path that builds a provider (send, sync now,
   undo, approve, trash, draft clean-up) decrypts first, so it fails before
   any network call. The blob holds no OAuth token and no password.
4. No queue. The module writes no ``email_scheduled_sends`` row (the
   send-later loop reads only that table), no ``email_rules`` or
   ``email_actions`` row, no ``email_send_log`` row, and no PENDING row in
   ``email_executed_rules`` (only PENDING offers Approve). The rule history
   holds APPLIED and SKIPPED rows of past runs only.
5. The sweeps that read messages skip these rows. ``rules_processed_at`` and
   ``insights_at`` carry a time, ``invite_tries`` stays NULL, and
   ``preset_rules_seeded_at`` carries a time, so no preset rule seed runs.
   Each business thread has a stored status, so the Reply Zero cold-start
   classify never runs.
6. An AI draft is a row in ``email_ai_drafts`` plus a local row in the
   drafts folder. A draft goes out only when the member presses Send, and
   then point 3 stops it.

The tenant: ``ctx.bind()`` set ``app.tenant_id``. ``email_accounts`` and
``email_insights`` name ``organization_id`` = ``ctx.org_id``. The other tables
take the bound tenant from the column default, and FORCE RLS refuses a row
for another tenant. This module opens no connection of its own.
"""

from __future__ import annotations

import base64
import json
import random
import zlib
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from typing import Any

IST = timezone(timedelta(hours=5, minutes=30))

#: The oldest mail is this many days back. The HTML window of the app is 90
#: days, so a fresh seed holds no "cold" mail.
WINDOW_DAYS = 89
PROVIDER = "imap"
MAILBOX_LABEL = "Kaveri"
#: The stored shape of a credential (url-safe base64), but not a Fernet
#: token, so ``key_store.decrypt`` refuses it. It holds no secret.
PLACEHOLDER_CREDENTIAL = base64.urlsafe_b64encode(
    b"AROH-DEMO-PLACEHOLDER. Not a credential. The Fernet check refuses it."
).decode("ascii")
SEED = "aroh-demo-email-v1"
EXTRACTOR_VERSION = "demo-1"

#: The Reply Zero status and its conversation label.
STATUS_LABEL = {
    "NEEDS_REPLY": "Needs Reply",
    "AWAITING": "Awaiting Reply",
    "FYI": "FYI",
    "DONE": "Done",
}
#: The business label of each thread, and the rule that "wrote" it.
RULE_OF_LABEL = {
    "RFQ": "Customer RFQs",
    "Purchase Order": "Customer POs",
    "Quality": "Quality complaints",
    "Pricing": "Pricing requests",
    "Customer Projects": "Customer projects",
    "Supplier Quote": "Supplier quotes",
    "Delivery": "Delivery updates",
    "Invoice": "Supplier invoices",
    "Payment": "Payment reminders",
    "Finance": "Finance",
    "Internal": "Internal mail",
    "Newsletter": "Newsletters",
    "Marketing": "Marketing",
    "Notification": "Notifications",
    "Receipt": "Receipts",
    "Calendar": "Calendar",
    "Cold Email": "Cold email",
}
NOISE_LABELS = ("Newsletter", "Marketing", "Notification", "Receipt", "Calendar",
                "Cold Email")
IMPORTANCE = ("high", "normal", "low")


# ── World accessors (the only place that reads world.py) ─────────────────

def _world():
    from . import world

    return world


def _sid(kind: str, key: str) -> str:
    from . import ctx as _ctx

    return str(_ctx.sid(kind, key))


def mailbox_address() -> str:
    return f"ishaan@{_world().DOMAIN}"


def owner_user_id() -> str:
    """``email_accounts.user_id``: the OWNER's sign-in address, lower case."""
    return _world().OWNER.email.lower()


def account_id() -> str:
    return _sid("email_account", "owner")


# ── Time and money ───────────────────────────────────────────────────────

def clock(today: date, real: datetime | None = None) -> datetime:
    """The "now" that the mailbox counts back from.

    In the working day it is the real time. At night it is 18:30 IST of the
    last working evening. A test that names another day gets 18:30 of it.
    """
    real = (real or datetime.now(IST)).astimezone(IST)
    if real.date() != today:
        return datetime(today.year, today.month, today.day, 18, 30, tzinfo=IST)
    if 9 <= real.hour < 21:
        return real.replace(second=0, microsecond=0)
    evening = real.replace(hour=18, minute=30, second=0, microsecond=0)
    if real.hour < 9:
        evening -= timedelta(days=1)
    return evening


def inr(amount: int) -> str:
    """Rupees in the Indian grouping: 3288000 gives "₹32,88,000"."""
    digits = str(abs(int(amount)))
    head, tail = digits[:-3], digits[-3:]
    groups = []
    while len(head) > 2:
        groups.insert(0, head[-2:])
        head = head[:-2]
    if head:
        groups.insert(0, head)
    return "₹" + (",".join([*groups, tail]) if groups else tail)


def day_text(d: date) -> str:
    """"18 Dec": portable, with no platform-only strftime code."""
    return f"{d.day} {d:%b}"


def _at(now: datetime, days_ago: int, hh: int, mm: int) -> datetime:
    d = now.date() - timedelta(days=days_ago)
    return datetime(d.year, d.month, d.day, hh, mm, tzinfo=IST)


def _friday_after(d: date) -> date:
    return d + timedelta(days=(4 - d.weekday()) % 7 or 7)


# ── The rows ─────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class Addr:
    name: str
    email: str

    def as_dict(self) -> dict[str, str]:
        return {"name": self.name, "email": self.email}


@dataclass(frozen=True)
class Message:
    key: str
    folder: str  # inbox, archive, sent, drafts
    sender: Addr
    to: tuple[Addr, ...]
    cc: tuple[Addr, ...]
    subject: str
    body: str
    at: datetime
    is_read: bool
    is_starred: bool
    is_flagged: bool
    importance: str
    categories: tuple[str, ...]

    @property
    def id(self) -> str:
        return _sid("email_msg", self.key)

    @property
    def provider_id(self) -> str:
        return f"aroh-demo:{self.key}"

    @property
    def internet_id(self) -> str:
        return f"<{self.id}@{_world().DOMAIN}>"

    @property
    def snippet(self) -> str:
        return " ".join(self.body.split())[:200]

    @property
    def inbound(self) -> bool:
        return self.folder in ("inbox", "archive")


@dataclass(frozen=True)
class Insight:
    key: str
    message_key: str
    fact_type: str
    domain: str
    title: str
    quote: str
    counterpart: str | None = None
    counterpart_email: str | None = None
    ref: str | None = None
    amount: int | None = None
    direction: str | None = None
    due_on: date | None = None
    state: str = "open"
    confidence: float = 0.9

    @property
    def id(self) -> str:
        return _sid("email_insight", self.key)

    @property
    def currency(self) -> str | None:
        return "INR" if self.amount is not None else None

    @property
    def dedupe_key(self) -> str:
        """The shape of ``insights_store.dedupe_key``, with the seed key, so
        two seeded cards never share one."""
        amount = f"{self.amount:.2f}" if self.amount is not None else ""
        who = (self.counterpart_email or "").split("@")[-1]
        return "|".join((self.fact_type, self.ref or "", amount,
                         self.currency or "", who, self.key)).lower()


@dataclass(frozen=True)
class Thread:
    key: str
    kind: str  # customer, supplier, internal, noise
    label: str
    status: str | None
    reason: str
    importance: str
    messages: tuple[Message, ...]
    party: str | None = None  # customer or supplier key
    hero: bool = False
    draft: str | None = None  # AI draft text of the reply
    insights: tuple[Insight, ...] = ()

    @property
    def id(self) -> str:
        return _sid("email_thread", self.key)

    @property
    def last(self) -> Message:
        return [m for m in self.messages if m.folder != "drafts"][-1]


@dataclass(frozen=True)
class RuleRun:
    key: str
    rule_name: str
    message: Message
    thread_id: str
    status: str  # APPLIED or SKIPPED
    actions: tuple[str, ...]
    reason: str
    match_source: str

    @property
    def id(self) -> str:
        return _sid("email_rule_run", self.key)


@dataclass(frozen=True)
class Sender:
    email: str
    name: str
    category: str

    @property
    def id(self) -> str:
        return _sid("email_sender", self.email.lower())


@dataclass
class Mailbox:
    threads: list[Thread] = field(default_factory=list)

    @property
    def messages(self) -> list[Message]:
        return [m for t in self.threads for m in t.messages]

    @property
    def insights(self) -> list[Insight]:
        return [i for t in self.threads for i in t.insights]

    @property
    def drafts(self) -> list[Thread]:
        return [t for t in self.threads if t.draft]

    @property
    def senders(self) -> list[Sender]:
        """One row for each inbound sender, in first-seen order."""
        out: dict[str, Sender] = {}
        for t in self.threads:
            for m in t.messages:
                if not m.inbound:
                    continue
                key = m.sender.email.lower()
                if key in out:
                    continue
                cat = t.label if t.kind == "noise" else "Conversation"
                out[key] = Sender(key, m.sender.name, cat)
        return list(out.values())

    @property
    def rule_runs(self) -> list[RuleRun]:
        """One run on the first inbound mail of each labelled thread."""
        out = []
        for n, t in enumerate(self.threads):
            first = next((m for m in t.messages if m.inbound), None)
            if first is None:
                continue
            rule = RULE_OF_LABEL[t.label]
            if n % 29 == 7:
                out.append(RuleRun(t.key, rule, first, t.id, "SKIPPED", (),
                                   "An earlier rule already labelled this mail.",
                                   "static"))
                continue
            acts = ["LABEL"]
            if all(m.folder == "archive" for m in t.messages if m.inbound) \
                    and t.kind == "noise":
                acts.append("ARCHIVE")
            if t.draft:
                acts.append("DRAFT_EMAIL")
            source = "static" if t.kind == "noise" else (
                "pattern" if n % 3 == 0 else "ai")
            out.append(RuleRun(t.key, rule, first, t.id, "APPLIED", tuple(acts),
                               _rule_reason(t), source))
        return out


def _rule_reason(t: Thread) -> str:
    return {
        "customer": "The sender is a customer contact, and the mail asks for action.",
        "supplier": "The sender is a supplier contact on an open purchase order.",
        "internal": "The sender is a colleague at kaveri.example.",
        "noise": "The sender sends bulk mail. The rule matches the sender address.",
    }[t.kind]


# ── The thread builder ───────────────────────────────────────────────────

@dataclass(frozen=True)
class Step:
    """One mail of a thread. ``at`` is the time, or ``gap`` the minutes after
    the mail before it."""

    sender: Addr
    to: tuple[Addr, ...]
    body: str
    cc: tuple[Addr, ...] = ()
    at: datetime | None = None
    gap: int = 0


def _owner() -> Addr:
    return Addr(_world().OWNER.name, mailbox_address())


def _p(key: str) -> Addr:
    p = _world().person(key)
    return Addr(p.name, p.email)


def _c(key: str) -> Addr:
    c = _world().contact(key)
    return Addr(c.name, c.email)


def _first(addr: Addr) -> str:
    return addr.name.split()[0]


def _derive_status(msgs: list[Message], asks: bool, now: datetime) -> str:
    """The Reply Zero status from the last mail, as the classifier reads it."""
    last = msgs[-1]
    age = (now - last.at).days
    owner = mailbox_address()
    if last.sender.email == owner:
        return "AWAITING" if age < 30 else "DONE"
    if asks and any(a.email == owner for a in last.to) and age < 21:
        return "NEEDS_REPLY"
    return "FYI" if age < 10 else "DONE"


def _thread(key: str, kind: str, label: str, subject: str, steps: list[Step],
            now: datetime, *, start: datetime | None = None, asks: bool = True,
            status: str | None = "derive", reason: str = "",
            importance: str = "normal", archived: bool = False,
            starred: bool = False, flagged: bool = False, unread: bool | None = None,
            party: str | None = None, hero: bool = False, draft: str | None = None,
            insights: tuple[Insight, ...] = ()) -> Thread:
    owner = mailbox_address()
    times: list[datetime] = []
    t = start
    for s in steps:
        if s.at is not None:
            t = s.at
        else:
            assert t is not None, key
            t = t + timedelta(minutes=s.gap)
        times.append(t)
    cap = now - timedelta(minutes=7)
    if times[-1] > cap:
        # A spread from the key, so two moved threads never share a minute.
        spread = timedelta(minutes=zlib.crc32(key.encode()) % 420)
        shift = times[-1] - cap + spread
        times = [x - shift for x in times]
    floor = now - timedelta(days=WINDOW_DAYS)
    if times[0] < floor:
        shift = floor - times[0]
        times = [x + shift for x in times]
    n = len(steps)
    # The status first, from the plain messages, then the labels.
    plain = []
    for i, (s, at) in enumerate(zip(steps, times, strict=True)):
        plain.append(Message(
            key=f"{key}:{i}", folder="inbox", sender=s.sender, to=s.to, cc=s.cc,
            subject=subject if i == 0 else f"Re: {subject}", body=s.body, at=at,
            is_read=True, is_starred=False, is_flagged=False,
            importance="normal", categories=()))
    if status == "derive":
        status = _derive_status(plain, asks, now)
    conv = STATUS_LABEL.get(status or "")
    if unread is None:
        unread = (now - times[-1]).days < 2 and status != "DONE"
    msgs = []
    for i, m in enumerate(plain):
        sent = m.sender.email == owner
        last = i == n - 1
        folder = "sent" if sent else ("archive" if archived else "inbox")
        # Each mail of a thread carries its conversation label, so no
        # business mail reads as "uncategorized".
        cats = (label,) if label else ()
        if conv and kind != "noise":
            cats = (*cats, conv)
        msgs.append(Message(
            key=m.key, folder=folder, sender=m.sender, to=m.to, cc=m.cc,
            subject=m.subject, body=m.body, at=m.at,
            is_read=sent or not (last and unread),
            is_starred=starred and last and not sent,
            is_flagged=flagged and last and not sent,
            importance="normal" if sent else importance,
            categories=cats))
    if draft:
        last = msgs[-1]
        assert last.inbound, f"{key}: a draft answers an inbound mail"
        msgs.append(Message(
            key=f"{key}:draft", folder="drafts", sender=_owner(),
            to=(last.sender,), cc=(), subject=f"Re: {subject}", body=draft,
            at=min(last.at + timedelta(minutes=3), cap + timedelta(minutes=5)),
            is_read=True, is_starred=False, is_flagged=False,
            importance="normal", categories=()))
    return Thread(key=key, kind=kind, label=label, status=status if kind != "noise"
                  else None, reason=reason, importance=importance,
                  messages=tuple(msgs), party=party, hero=hero, draft=draft,
                  insights=insights)


# ── The hero threads (world.STORYLINES and the S6 prompts) ────────────────

def _sign(addr: Addr, title: str, org: str) -> str:
    return f"Regards,\n{addr.name}\n{title}, {org}"


def _owner_sign() -> str:
    w = _world()
    return f"Regards,\n{w.OWNER.name}\n{w.OWNER.title}, {w.COMPANY.name}"


def hero_threads(now: datetime) -> list[Thread]:
    w = _world()
    me = _owner()
    today = now.date()
    raghav, shobha = _c("nilgiri-1"), _c("nilgiri-2")
    balaji, madhavi, kishore = _c("deccan-1"), _c("deccan-2"), _c("deccan-3")
    nandini = _c("sahyadri-1")
    sudhir, lalitha = _c("tungabhadra-1"), _c("tungabhadra-2")
    orbit_sup = w.supplier("orbit-bearings")
    orbit = Addr(orbit_sup.contact.name, orbit_sup.contact.email)
    kavya, lakshmi, vikram = _p("kavya"), _p("lakshmi"), _p("vikram")
    harish, farhan, arvind, anita = _p("harish"), _p("farhan"), _p("arvind"), _p("anita")
    nilgiri, deccan = w.customer("nilgiri").name, w.customer("deccan").name
    sahyadri, tbw = w.customer("sahyadri").name, w.customer("tungabhadra").name
    bracket = w.product("KPI-MP-105")
    dl41, dl42, dl43, dl44 = (w.deal(k) for k in ("DL-2041", "DL-2042", "DL-2043",
                                                   "DL-2044"))
    friday = _friday_after(today - timedelta(days=1))
    thursday = friday - timedelta(days=1)
    out: list[Thread] = []

    # 1. Raghav's RFQ: the latest RFQ from Nilgiri.
    rfq_draft = (
        f"Dear {_first(raghav)},\n\nThank you for the update on the March volume. "
        f"We will send a revised quote for 4,500 pieces a month by {day_text(friday)}. "
        f"Kavya will share it.\n\nOur 50-piece sample batch runs this week, so the "
        "PPAP samples reach your quality team within 10 days.\n\n" + _owner_sign())
    out.append(_thread(
        "nilgiri-rfq-brackets", "customer", "RFQ",
        f"RFQ: brake caliper brackets {bracket.sku}, 4,000 per month", [
            Step(raghav, (me,), cc=(kavya,), at=_at(now, 13, 10, 5), body=(
                f"Dear Ishaan,\n\nWe plan to add a second source for the brake caliper "
                f"bracket (your {bracket.sku}) from April. Please quote for 4,000 "
                "pieces a month on a 12-month schedule.\n\nPlease include the piece "
                "price, the tooling cost, the PPAP level 3 timeline and the monthly "
                f"capacity you can commit.\n\n{_sign(raghav, 'Purchase Manager', nilgiri)}")),
            Step(me, (raghav,), cc=(kavya,), at=_at(now, 13, 12, 20), body=(
                f"Dear {_first(raghav)},\n\nThank you. Kavya Reddy leads this for us "
                "and will send the offer this week. We can run a 50-piece sample "
                f"batch first.\n\n{_owner_sign()}")),
            Step(kavya, (raghav,), cc=(me,), at=_at(now, 10, 16, 45), body=(
                f"Dear {_first(raghav)},\n\nOur offer Q-2431 for {bracket.sku}: "
                f"{inr(bracket.price_inr)} a piece, ex-works Hosur, GST extra. "
                "Tooling ₹1,85,000, one time. PPAP level 3 in 5 weeks from the "
                "sample approval. Capacity: 4,500 pieces a month on two VMCs.\n\n"
                f"Regards,\n{kavya.name}\nHead of Sales, Projects")),
            Step(raghav, (me,), cc=(kavya,), at=_at(now, 1, 11, 30), body=(
                f"Dear Ishaan,\n\nThanks for Q-2431. Our volume is now 4,500 pieces "
                "a month from March. Please send a revised quote for the new volume "
                f"by {day_text(friday)}, with your best price.\n\nWe also need the PPAP "
                "sample date confirmed before our sourcing meeting.\n\n"
                f"{_sign(raghav, 'Purchase Manager', nilgiri)}")),
        ], now, reason=f"{raghav.name} asks for a revised quote by {day_text(friday)}.",
        importance="high", starred=True, party="nilgiri", hero=True, draft=rfq_draft,
        insights=(Insight(
            "nilgiri-rfq-brackets", "nilgiri-rfq-brackets:3", "lead", "sales",
            f"RFQ from {nilgiri}: 4,500 caliper brackets a month",
            "Please send a revised quote for the new volume", nilgiri,
            raghav.email, "Q-2431", dl41.value_inr, due_on=friday),)))

    # 2. The PPAP samples: waiting on Nilgiri quality.
    out.append(_thread(
        "nilgiri-ppap-samples", "customer", "Quality",
        f"PPAP samples: caliper bracket {bracket.sku}", [
            Step(shobha, (lakshmi,), cc=(me,), at=_at(now, 9, 9, 40), body=(
                f"Dear {_first(lakshmi)},\n\nPlease send 50 samples with the full "
                "dimensional report, the material certificate and the control plan. "
                "Our lab tests them for two weeks.\n\n"
                f"{_sign(shobha, 'Quality Head', nilgiri)}")),
            Step(lakshmi, (shobha,), cc=(me,), at=_at(now, 8, 15, 10), body=(
                f"Dear {_first(shobha)},\n\nWe start the sample batch on the second "
                "VMC this week. The dimensional report covers all 50 pieces.\n\n"
                f"Regards,\n{lakshmi.name}\nQuality Manager")),
            Step(me, (shobha,), cc=(lakshmi,), at=_at(now, 2, 17, 25), body=(
                f"Dear {_first(shobha)},\n\nThe replacement samples left our plant "
                "today with the dimensional report. Please confirm when your lab "
                f"test starts.\n\n{_owner_sign()}")),
        ], now, reason=f"Waiting for {shobha.name} to start the lab test.",
        party="nilgiri", hero=True))

    # 3. Nilgiri's 6% price push.
    out.append(_thread(
        "nilgiri-price-push", "customer", "Pricing",
        "Price review: caliper brackets, 6% reduction from April", [
            Step(raghav, (me,), cc=(kavya,), at=_at(now, 6, 10, 15), body=(
                "Dear Ishaan,\n\nOur management asks every supplier for a 6% price "
                "reduction on the brackets from April. With the higher volume we "
                "expect this from you too. Please confirm.\n\n"
                f"{_sign(raghav, 'Purchase Manager', nilgiri)}")),
            Step(kavya, (me,), at=_at(now, 5, 9, 30), body=(
                "Ishaan,\n\n6% takes us below our cost on this part. I suggest 3% "
                "for the volume, tied to the 12-month schedule. I raised a discount "
                f"approval for 3% on {dl41.key}.\n\nKavya")),
            Step(raghav, (me,), cc=(kavya,), at=_at(now, 3, 14, 50), body=(
                "Dear Ishaan,\n\nA reminder on the 6% price reduction. We close the "
                f"supplier list next week.\n\n{_sign(raghav, 'Purchase Manager', nilgiri)}")),
        ], now, reason="Nilgiri wants 6% off. Kavya proposes 3%.", importance="high",
        party="nilgiri", hero=True, insights=(Insight(
            "nilgiri-price-push", "nilgiri-price-push:0", "deal_signal", "sales",
            "Nilgiri asks for a 6% price reduction on the brackets",
            "Our management asks every supplier for a 6% price reduction",
            nilgiri, raghav.email, dl41.key, dl41.value_inr),)))

    # 4. The Nilgiri quality complaint.
    qc_draft = (
        f"Dear {_first(shobha)},\n\nI am sorry for the burrs on lot S-0412. The "
        "replacement samples are 100% inspected and leave our plant this week. "
        f"Lakshmi sends the 8D report by {day_text(thursday)}, and I will review "
        "it with her first.\n\n" + _owner_sign())
    out.append(_thread(
        "nilgiri-quality-complaint", "customer", "Quality",
        "Quality complaint: burrs on caliper bracket samples, lot S-0412", [
            Step(shobha, (me,), cc=(lakshmi,), at=_at(now, 4, 11, 20), body=(
                "Dear Ishaan,\n\nOur incoming inspection rejected 7 of the 50 samples "
                "from lot S-0412. There are burrs on the bore edge, and two pieces "
                "have the bore 0.04 mm oversize. The photos and the report are in "
                "our supplier portal.\n\nPlease send a containment plan and an 8D "
                f"report by {day_text(thursday)}. We cannot approve the PPAP until "
                f"this is closed.\n\n{_sign(shobha, 'Quality Head', nilgiri)}")),
            Step(lakshmi, (me,), at=_at(now, 4, 13, 5), body=(
                "Ishaan,\n\nWe checked the retained samples. The deburring step was "
                "skipped on the second VMC. I put the remaining stock on hold and "
                "started the 8D. The containment goes out today.\n\nLakshmi")),
            Step(lakshmi, (shobha,), cc=(me,), at=_at(now, 4, 16, 40), body=(
                f"Dear {_first(shobha)},\n\nContainment: we replace all 50 samples "
                "with pieces that we inspect 100%. You get the 8D report by "
                f"{day_text(thursday)}.\n\nRegards,\n{lakshmi.name}\nQuality Manager")),
            Step(shobha, (me,), cc=(lakshmi,), at=_at(now, 1, 10, 5), body=(
                f"Dear Ishaan,\n\nThanks, {_first(lakshmi)}. Please confirm the "
                "date of the replacement samples yourself. Our purchase team "
                f"watches this complaint.\n\n{_sign(shobha, 'Quality Head', nilgiri)}")),
        ], now, reason="Nilgiri quality wants the replacement date from you.",
        importance="high", flagged=True, party="nilgiri", hero=True, draft=qc_draft,
        insights=(Insight(
            "nilgiri-quality-complaint", "nilgiri-quality-complaint:0", "request",
            "projects", "8D report for Nilgiri: burrs on lot S-0412",
            "Please send a containment plan and an 8D report", nilgiri,
            shobha.email, "S-0412", due_on=thursday),)))

    # 5. The Deccan shutdown enquiry, closed.
    out.append(_thread(
        "deccan-shutdown-enquiry", "customer", "RFQ",
        "Enquiry: kiln inlet seal and bearings for the January shutdown", [
            Step(balaji, (me,), cc=(vikram,), at=_at(now, 40, 10, 0), body=(
                "Dear Ishaan,\n\nOur kiln shutdown is in January. We need a new kiln "
                "inlet seal assembly, 20 spherical roller bearings 22220 E and 6 "
                "plummer blocks SNL 516 on site a week before. Please send an offer."
                f"\n\n{_sign(balaji, 'Maintenance Head', deccan)}")),
            Step(me, (balaji,), cc=(vikram,), at=_at(now, 39, 12, 0), body=(
                f"Dear {_first(balaji)},\n\nThank you. Vikram Shetty visits your "
                f"plant this week to measure the seal.\n\n{_owner_sign()}")),
            Step(vikram, (balaji,), cc=(me,), at=_at(now, 35, 17, 0), body=(
                f"Dear {_first(balaji)},\n\nOur offer Q-2398 for the shutdown kit: "
                f"{inr(dl42.value_inr)} plus GST, delivered to Belagavi.\n\n"
                f"Regards,\n{vikram.name}\nHead of Sales, Trading")),
            Step(madhavi, (vikram,), cc=(me, balaji), at=_at(now, 33, 10, 30), body=(
                f"Dear {_first(vikram)},\n\nWe accept Q-2398, subject to delivery on "
                "site a week before the shutdown. Our order follows.\n\n"
                f"{_sign(madhavi, 'Senior Buyer', deccan)}")),
        ], now, reason="Deccan accepted Q-2398.", party="deccan", hero=True))

    # 6. Orbit is late on the Deccan bearings.
    first_due = today - timedelta(days=4)
    part_date = today + timedelta(days=2)
    balance_date = today + timedelta(days=9)
    orbit_draft = (
        f"Dear {_first(orbit)},\n\nThank you for the update. Please dispatch the 8 "
        f"pieces on {day_text(part_date)} and send us the docket number. Harish "
        f"tracks the balance 12 pieces for {day_text(balance_date)}. The Deccan kit "
        "cannot leave without them.\n\n" + _owner_sign())
    out.append(_thread(
        "deccan-bearing-delivery", "supplier", "Delivery",
        "PO-7731: spherical roller bearings 22220 E, delivery date", [
            Step(harish, (orbit,), cc=(me,), at=_at(now, 16, 11, 0), body=(
                f"Dear {_first(orbit)},\n\nPlease confirm the dispatch of 20 spherical "
                f"roller bearings 22220 E on PO-7731 by {day_text(first_due)}. They "
                f"go into the {deccan} kiln shutdown kit.\n\n"
                f"Regards,\n{harish.name}\nProcurement Manager")),
            Step(orbit, (harish,), cc=(me,), at=_at(now, 15, 16, 30), body=(
                f"Dear {_first(harish)},\n\nConfirmed. Dispatch on "
                f"{day_text(first_due)}.\n\n"
                f"{_sign(orbit, 'Sales Manager', orbit_sup.name)}")),
            Step(orbit, (harish,), cc=(me,), at=_at(now, 5, 12, 10), body=(
                f"Dear {_first(harish)},\n\nSorry. The 22220 E shipment from our "
                "principal is held at Chennai port for customs. The dispatch is "
                f"late: the revised date is {day_text(balance_date)}. We try for a "
                f"part dispatch.\n\n{_sign(orbit, 'Sales Manager', orbit_sup.name)}")),
            Step(harish, (orbit,), cc=(me,), at=_at(now, 5, 15, 0), body=(
                f"Dear {_first(orbit)},\n\nThis delay hurts us. The Deccan kit must "
                "reach Belagavi a week before the shutdown. Please send at least 8 "
                "pieces this week, and confirm the balance date in writing.\n\n"
                f"Regards,\n{harish.name}")),
            Step(balaji, (me,), at=_at(now, 2, 10, 45), body=(
                "Dear Ishaan,\n\nOur planning team heard that the bearings are late. "
                "Are they still on track for the shutdown? Please confirm.\n\n"
                f"{_sign(balaji, 'Maintenance Head', deccan)}")),
            Step(orbit, (me,), cc=(harish,), at=_at(now, 0, 9, 50), body=(
                f"Dear Ishaan,\n\nAn update on PO-7731: 8 pieces dispatch on "
                f"{day_text(part_date)}. The balance 12 pieces follow by "
                f"{day_text(balance_date)}, after customs clearance. Sorry for the "
                f"late delivery.\n\n{_sign(orbit, 'Sales Manager', orbit_sup.name)}")),
        ], now, reason=f"{orbit_sup.name} is late on PO-7731. Deccan asks for a date.",
        importance="high", starred=True, party="orbit-bearings", hero=True,
        draft=orbit_draft, insights=(
            Insight("deccan-bearing-delivery", "deccan-bearing-delivery:5", "delivery",
                    "projects", f"{orbit_sup.name}: 22220 E bearings on PO-7731 are late",
                    "The balance 12 pieces follow by", orbit_sup.name, orbit.email,
                    "PO-7731", due_on=balance_date),
            Insight("deccan-bearing-blocker", "deccan-bearing-delivery:2", "blocker",
                    "projects", "The Deccan shutdown kit waits on the Orbit bearings",
                    "The dispatch is late", orbit_sup.name, orbit.email, dl42.key,
                    due_on=balance_date),
        )))

    # 7. The Deccan drawing revision.
    out.append(_thread(
        "deccan-drawing-revision", "customer", "Customer Projects",
        "Kiln inlet seal drawing, rev C", [
            Step(kishore, (me,), cc=(farhan,), at=_at(now, 8, 11, 30), body=(
                "Dear Ishaan,\n\nThe seal segment plate changes from 10 mm to 12 mm. "
                "Rev C is in our portal. Please build to rev C.\n\n"
                f"{_sign(kishore, 'Plant Head', deccan)}")),
            Step(farhan, (me,), at=_at(now, 7, 10, 0), body=(
                "Ishaan,\n\nRev C adds about 18 kg of plate and one day of welding. "
                "It still fits the dispatch date.\n\nFarhan")),
        ], now, asks=False, reason="Rev C fits the dispatch date.", party="deccan",
        hero=True))

    # 8. Sahyadri pilot scope: waiting on Sahyadri.
    out.append(_thread(
        "sahyadri-pilot-scope", "customer", "Customer Projects",
        "Spindle monitoring pilot: scope for 12 machines", [
            Step(nandini, (me,), cc=(arvind,), at=_at(now, 21, 10, 0), body=(
                "Dear Ishaan,\n\nWe want to try your spindle monitoring on 12 "
                "machines in our Pune plant. Please send the scope and the price.\n\n"
                f"{_sign(nandini, 'Director', sahyadri)}")),
            Step(arvind, (nandini,), cc=(me,), at=_at(now, 20, 15, 0), body=(
                f"Dear {_first(nandini)},\n\nScope: a vibration sensor on each "
                "spindle, one gateway, and a live dashboard, in 6 weeks. Price "
                f"{inr(dl43.value_inr)}.\n\nRegards,\n{arvind.name}\n"
                "Head of Software & IoT")),
            Step(me, (nandini,), cc=(arvind,), at=_at(now, 6, 11, 0), body=(
                f"Dear {_first(nandini)},\n\nThe pilot sensors run on two spindles "
                "now. Could you confirm a date for the review with your plant team?"
                f"\n\n{_owner_sign()}")),
        ], now, reason=f"Waiting for {nandini.name} to fix the review date.",
        party="sahyadri", hero=True))

    # 9. Sahyadri sensor data.
    out.append(_thread(
        "sahyadri-sensor-data", "customer", "Customer Projects",
        "First week of spindle data", [
            Step(arvind, (nandini,), cc=(me,), at=_at(now, 3, 18, 10), body=(
                f"Dear {_first(nandini)},\n\nThe first week of data is on the "
                "dashboard. Spindle 4 shows a vibration rise above 9,000 rpm. "
                "Please ask maintenance to check the belt.\n\nArvind")),
            Step(nandini, (arvind,), cc=(me,), at=_at(now, 2, 9, 25), body=(
                f"Dear {_first(arvind)},\n\nVery useful. Our maintenance team found "
                "a worn belt on spindle 4. Please plan the other 10 machines.\n\n"
                f"{_sign(nandini, 'Director', sahyadri)}")),
        ], now, asks=False, reason="Sahyadri likes the pilot data.", party="sahyadri",
        hero=True, insights=(Insight(
            "sahyadri-sensor-data", "sahyadri-sensor-data:1", "deal_signal", "sales",
            "Sahyadri asks to plan the other 10 machines",
            "Please plan the other 10 machines", sahyadri, nandini.email, dl43.key,
            dl43.value_inr),)))

    # 10. Tungabhadra won its tender.
    out.append(_thread(
        "tungabhadra-tender", "customer", "Customer Projects",
        "We won the Hyderabad municipal water tender", [
            Step(sudhir, (me,), at=_at(now, 25, 10, 0), body=(
                "Dear Ishaan,\n\nGood news: we won the municipal water treatment "
                "tender. Your filter press frames are in our bid.\n\n"
                f"{_sign(sudhir, 'Project Manager', tbw)}")),
            Step(me, (sudhir,), cc=(kavya,), at=_at(now, 25, 12, 30), body=(
                f"Dear {_first(sudhir)},\n\nCongratulations. Kavya Reddy sends the "
                f"fabrication plan this week.\n\n{_owner_sign()}")),
            Step(sudhir, (me,), cc=(kavya,), at=_at(now, 24, 10, 0), body=(
                "Dear Ishaan,\n\nThe bill of quantities: 6 filter press frames, 24 "
                "butterfly valves DN150 and 12 pneumatic actuators.\n\n"
                f"{_sign(sudhir, 'Project Manager', tbw)}")),
            Step(kavya, (sudhir, lalitha), cc=(me,), at=_at(now, 22, 17, 0), body=(
                f"Dear {_first(sudhir)},\n\nOur offer Q-2420 for the bill of "
                f"quantities: {inr(dl44.value_inr)} plus GST, delivered to Hyderabad "
                "in 8 weeks from your PO. We wait for your purchase order.\n\n"
                f"Regards,\n{kavya.name}\nHead of Sales, Projects")),
        ], now, asks=False, reason="Kavya sent Q-2420. The PO is awaited.",
        party="tungabhadra", hero=True))

    # 11. The Tungabhadra PO: waiting on them.
    out.append(_thread(
        "tungabhadra-po-followup", "customer", "Purchase Order",
        f"PO for filter press frames and valves ({dl44.key})", [
            Step(me, (lalitha,), cc=(kavya,), at=_at(now, 9, 10, 0), body=(
                f"Dear {_first(lalitha)},\n\nWhen can we expect the PO? We hold "
                f"fabrication slots for you from {day_text(today + timedelta(days=7))}."
                f"\n\n{_owner_sign()}")),
            Step(lalitha, (me,), cc=(kavya,), at=_at(now, 8, 16, 0), body=(
                f"Dear Ishaan,\n\nOur PO for {inr(dl44.value_inr)} is ready. Finance "
                "holds it until you accept 60-day credit terms. Please see my "
                f"separate mail.\n\n{_sign(lalitha, 'Purchase Manager', tbw)}")),
            Step(me, (lalitha,), at=_at(now, 2, 12, 0), body=(
                f"Dear {_first(lalitha)},\n\nAnita replies on the credit terms this "
                "week. Please keep the PO ready, so it goes out the same day.\n\n"
                f"{_owner_sign()}")),
        ], now, reason=f"Waiting for the {tbw} PO.", party="tungabhadra", hero=True))

    # 12. Tungabhadra asks for 60-day credit.
    ct_draft = (
        f"Dear {_first(lalitha)},\n\nWe accept 60-day credit from the invoice date "
        "for this order, with a credit limit of ₹15 lakh. Anita Deshpande, our CFO, "
        "sends the confirmation today. Please release the PO.\n\n" + _owner_sign())
    out.append(_thread(
        "tungabhadra-credit-terms", "customer", "Finance",
        "Credit terms: 60 days for the filter press order", [
            Step(lalitha, (me,), cc=(anita,), at=_at(now, 8, 16, 20), body=(
                "Dear Ishaan,\n\nOur finance policy for municipal projects asks for "
                "60-day credit from the invoice date, and a credit limit of ₹15 "
                f"lakh. Please confirm, so we can release the PO for "
                f"{inr(dl44.value_inr)}.\n\n{_sign(lalitha, 'Purchase Manager', tbw)}")),
            Step(anita, (me,), at=_at(now, 7, 11, 0), body=(
                "Ishaan,\n\nI own this one. Their payment record is good (52 days on "
                "average). I propose 60 days with a ₹15 lakh limit, and I raised the "
                "credit limit approval. Please approve it. Then I reply to "
                f"{_first(lalitha)}.\n\nAnita")),
            Step(lalitha, (me,), cc=(anita,), at=_at(now, 1, 15, 40), body=(
                "Dear Ishaan,\n\nAny update on the 60-day credit terms? Our PO waits "
                f"only on this.\n\n{_sign(lalitha, 'Purchase Manager', tbw)}")),
        ], now, reason="Tungabhadra waits on 60-day credit. Anita owns it.",
        importance="high", party="tungabhadra", hero=True, draft=ct_draft,
        insights=(
            Insight("tungabhadra-credit-terms", "tungabhadra-credit-terms:0",
                    "deal_signal", "sales",
                    "Tungabhadra releases the PO after 60-day credit",
                    "asks for 60-day credit from the invoice date", tbw,
                    lalitha.email, dl44.key, dl44.value_inr),
        )))
    return out


# ── Generated business threads ────────────────────────────────────────────

def _days_ago(rng: random.Random, lo: int = 0, hi: int = 85) -> int:
    """Skewed to recent days: about one thread in four is in the last week."""
    return min(hi, lo + int((hi - lo + 1) * rng.random() ** 1.8))


def _start(rng: random.Random, now: datetime, days_ago: int,
           business: bool = True) -> datetime:
    d = now.date() - timedelta(days=days_ago)
    if business and d.weekday() == 6:  # Sunday mail moves to Saturday
        d -= timedelta(days=1)
    return datetime(d.year, d.month, d.day, 9 + rng.randrange(9), rng.randrange(60),
                    tzinfo=IST)


def _plain_deals():
    w = _world()
    return [d for d in w.DEALS if not w.customer(d.customer).hero]


def _qty(deal, product) -> int:
    q = max(1, deal.value_inr // max(1, product.price_inr))
    return q if q < 50 else q - q % 10


def gen_rfqs(rng: random.Random, now: datetime, n: int) -> list[Thread]:
    w = _world()
    me = _owner()
    deals = _plain_deals()
    out = []
    for i in range(n):
        deal = deals[(i * 5) % len(deals)]
        cust = w.customer(deal.customer)
        contact = _c(deal.contact)
        title = w.contact(deal.contact).title
        sales = _p(deal.owner)
        prod = w.product(deal.products[0])
        qty = _qty(deal, prod)
        days = _days_ago(rng)
        start = _start(rng, now, days)
        due = start.date() + timedelta(days=5 + i % 4)
        steps = [
            Step(contact, (me,), cc=(sales,), body=(
                f"Dear Mr Pilar,\n\nPlease quote for {qty} {prod.unit} of {prod.name} "
                f"({prod.sku}), delivered to our {cust.city} plant. We need the quote "
                f"by {day_text(due)}. Please include the lead time, GST and freight."
                f"\n\n{_sign(contact, title, cust.name)}")),
            Step(me, (contact,), cc=(sales,), gap=40 + rng.randrange(160), body=(
                f"Dear {_first(contact)},\n\nThank you for the enquiry. {sales.name} "
                f"sends our quotation by {day_text(due)}.\n\n{_owner_sign()}")),
        ]
        price = int(prod.price_inr * (0.95 + rng.random() * 0.1))
        if rng.random() < 0.85:
            steps.append(Step(sales, (contact,), cc=(me,), gap=900 + rng.randrange(1800),
                              body=(
                f"Dear {_first(contact)},\n\nOur offer Q-{2440 + i}: {prod.name} at "
                f"{inr(price)} per {prod.unit}, lead time {2 + i % 5} weeks, valid "
                f"for 30 days. GST extra.\n\nRegards,\n{sales.name}")))
            if rng.random() < 0.6:
                steps.append(Step(contact, (me,), cc=(sales,),
                                  gap=1200 + rng.randrange(2400), body=(
                    f"Dear Mr Pilar,\n\nThanks for Q-{2440 + i}. Can you improve the "
                    "price by 3% for a repeat order? Please reply this week.\n\n"
                    f"{_sign(contact, title, cust.name)}")))
        key = f"rfq-{i:03d}"
        ins = ()
        if i % 2 == 0:
            ins = (Insight(key, f"{key}:0", "lead", "sales",
                           f"RFQ from {cust.name}: {prod.name}"[:120],
                           f"Please quote for {qty} {prod.unit} of {prod.name}"[:200],
                           cust.name, contact.email, f"RFQ-{key}", deal.value_inr,
                           due_on=due, state="open" if days < 20 else "done"),)
        draft = None
        if i in (1, 4) and len(steps) == 4:
            draft = (f"Dear {_first(contact)},\n\nThank you. For a repeat order we "
                     f"can offer 2% off Q-{2440 + i}, with the same lead time. "
                     f"{sales.name} confirms it in writing.\n\n{_owner_sign()}")
        t = _thread(key, "customer", "RFQ", f"RFQ: {prod.name}, {qty} {prod.unit}",
                    steps, now, start=start,
                    reason=f"{contact.name} asks for a quote.",
                    importance="high" if i % 6 == 0 else "normal",
                    starred=i % 11 == 0, party=cust.key, insights=ins, draft=draft)
        if draft and t.status != "NEEDS_REPLY":
            t = _thread(key, "customer", "RFQ", f"RFQ: {prod.name}, {qty} {prod.unit}",
                        steps, now, start=start, reason=f"{contact.name} asks for a quote.",
                        importance="high" if i % 6 == 0 else "normal",
                        starred=i % 11 == 0, party=cust.key, insights=ins)
        out.append(t)
    return out


def gen_pos(rng: random.Random, now: datetime, n: int) -> list[Thread]:
    w = _world()
    me = _owner()
    deals = [d for d in _plain_deals() if d.stage in ("Won", "PO awaited", "Negotiation")]
    out = []
    for i in range(n):
        deal = deals[(i * 3) % len(deals)]
        cust = w.customer(deal.customer)
        contact = _c(deal.contact)
        title = w.contact(deal.contact).title
        sales = _p(deal.owner)
        prod = w.product(deal.products[0])
        qty = _qty(deal, prod)
        total = qty * prod.price_inr
        po = f"{cust.key.split('-')[0][:3].upper()}/PO/{4500 + i * 7}"
        start = _start(rng, now, _days_ago(rng))
        deliver = start.date() + timedelta(days=14 + i % 21)
        steps = [
            Step(contact, (me,), cc=(sales,), body=(
                f"Dear Mr Pilar,\n\nPlease note our purchase order {po}: {qty} "
                f"{prod.unit} of {prod.name} at {inr(prod.price_inr)} per {prod.unit}, "
                f"total {inr(total)} plus GST. Delivery by {day_text(deliver)}. "
                f"Please acknowledge.\n\n{_sign(contact, title, cust.name)}")),
            Step(sales, (contact,), cc=(me,), gap=60 + rng.randrange(600), body=(
                f"Dear {_first(contact)},\n\nWe acknowledge PO {po}. Dispatch is "
                f"planned for {day_text(deliver - timedelta(days=2))}.\n\n"
                f"Regards,\n{sales.name}")),
        ]
        if rng.random() < 0.6:
            steps.append(Step(me, (sales,), gap=30 + rng.randrange(200), body=(
                f"{_first(sales)}, thanks. Please keep {cust.name} posted on the "
                "dispatch.\n\nIshaan")))
        key = f"po-{i:03d}"
        ins = (Insight(key, f"{key}:0", "order", "sales",
                       f"PO {po} from {cust.name}"[:120],
                       f"Please note our purchase order {po}", cust.name, contact.email,
                       po, total, due_on=deliver,
                       state="done" if deliver < now.date() else "open"),)
        out.append(_thread(key, "customer", "Purchase Order",
                           f"Purchase order {po}: {prod.name}", steps, now, start=start,
                           asks=False, reason=f"PO {po} acknowledged.",
                           archived=i % 3 == 0, party=cust.key, insights=ins))
    return out


_COMPLAINTS = (
    ("burrs on the bore edge", "deburring"),
    ("an undersize OD on 12 pieces", "the turning offset"),
    ("paint peeling after two weeks", "the surface preparation"),
    ("the wrong bearing clearance class (C3 needed, C0 supplied)", "the picking check"),
    ("rust spots on the machined faces", "the oiling before packing"),
    ("no test certificate with the lot", "the dispatch checklist"),
)


def gen_quality(rng: random.Random, now: datetime, n: int) -> list[Thread]:
    w = _world()
    me = _owner()
    lakshmi = _p("lakshmi")
    deals = _plain_deals()
    out = []
    for i in range(n):
        deal = deals[(i * 11 + 3) % len(deals)]
        cust = w.customer(deal.customer)
        contact = _c(cust.contacts[-1].key)
        title = cust.contacts[-1].title
        prod = w.product(deal.products[0])
        issue, cause = _COMPLAINTS[i % len(_COMPLAINTS)]
        inv = f"KPI/{2600 + i * 13}"
        start = _start(rng, now, _days_ago(rng, 2))
        due = start.date() + timedelta(days=4)
        steps = [
            Step(contact, (me,), cc=(lakshmi,), body=(
                f"Dear Mr Pilar,\n\nWe found {issue} on {prod.name} from invoice {inv}. "
                f"We put the lot on hold. Please send your containment and an 8D "
                f"report by {day_text(due)}.\n\n{_sign(contact, title, cust.name)}")),
            Step(lakshmi, (contact,), cc=(me,), gap=120 + rng.randrange(400), body=(
                f"Dear {_first(contact)},\n\nSorry for this. The cause points to "
                f"{cause}. We replace the lot, and the 8D report reaches you by "
                f"{day_text(due)}.\n\nRegards,\n{lakshmi.name}\nQuality Manager")),
        ]
        if i % 3 != 0:
            steps.append(Step(contact, (me,), cc=(lakshmi,), gap=1500 + rng.randrange(2000),
                              body=(
                f"Dear Mr Pilar,\n\nWe got the 8D. Please confirm the date of the "
                f"replacement lot.\n\n{_sign(contact, title, cust.name)}")))
        key = f"quality-{i:03d}"
        ins = (Insight(key, f"{key}:0", "request", "projects",
                       f"8D report for {cust.name}: {issue}"[:120],
                       "Please send your containment and an 8D report", cust.name,
                       contact.email, inv, due_on=due,
                       state="open" if due >= now.date() - timedelta(days=3) else "done"),)
        out.append(_thread(key, "customer", "Quality",
                           f"Complaint: {issue} on {prod.name}"[:140], steps, now,
                           start=start, reason=f"{cust.name} complains about {issue}.",
                           importance="high", flagged=i % 4 == 0, party=cust.key,
                           insights=ins))
    return out


def _suppliers(exclude: tuple[str, ...] = ()):
    return [s for s in _world().SUPPLIERS if s.key not in exclude]



def _buyer(i: int) -> Addr:
    w = _world()
    procurement = [p.key for p in w.PEOPLE if p.dept == "procurement"]
    keys = ["harish", *procurement]
    return _p(keys[i % len(keys)])


def gen_supplier_quotes(rng: random.Random, now: datetime, n: int) -> list[Thread]:
    me = _owner()
    sups = _suppliers()
    out = []
    for i in range(n):
        s = sups[(i * 7) % len(sups)]
        rep = Addr(s.contact.name, s.contact.email)
        buyer = _buyer(i)
        start = _start(rng, now, _days_ago(rng))
        amount = 25_000 + (i * 37_919) % 6_00_000
        steps = [
            Step(buyer, (rep,), cc=(me,), body=(
                f"Dear {_first(rep)},\n\nPlease quote for our next lot of "
                f"{s.category.lower()}: quantities and drawings as per our "
                f"enquiry E-{870 + i}. We need the price by this week.\n\n"
                f"Regards,\n{buyer.name}")),
            Step(rep, (buyer,), cc=(me,), gap=600 + rng.randrange(2400), body=(
                f"Dear {_first(buyer)},\n\nOur quote for enquiry E-{870 + i}: "
                f"{inr(amount)} plus GST, delivery in {1 + i % 4} weeks, payment 45 "
                f"days.\n\n{_sign(rep, 'Sales Manager', s.name)}")),
        ]
        if rng.random() < 0.4:
            steps.append(Step(buyer, (me,), gap=60 + rng.randrange(300), body=(
                f"Ishaan,\n\n{s.name} is 4% above the last lot. I will negotiate "
                "before I raise the PO.\n\n" + _first(buyer))))
        key = f"squote-{i:03d}"
        out.append(_thread(key, "supplier", "Supplier Quote",
                           f"Quote request E-{870 + i}: {s.category}", steps, now,
                           start=start, asks=False,
                           reason=f"{s.name} quoted on E-{870 + i}.",
                           archived=i % 4 == 0, party=s.key))
    return out


def gen_invoices(rng: random.Random, now: datetime, n: int) -> list[Thread]:
    me = _owner()
    anita = _p("anita")
    sups = _suppliers()
    out = []
    for i in range(n):
        s = sups[(i * 4 + 1) % len(sups)]
        rep = Addr(s.contact.name, s.contact.email)
        start = _start(rng, now, _days_ago(rng))
        amount = 18_000 + (i * 52_361) % 4_80_000
        inv = f"{s.key.split('-')[0][:4].upper()}-INV-{3100 + i * 9}"
        po = f"PO-{7600 + i * 3}"
        due = start.date() + timedelta(days=30 + (i % 3) * 15)
        steps = [
            Step(rep, (me,), cc=(anita,), body=(
                f"Dear Sir,\n\nOur invoice {inv} against {po}: {inr(amount)} including "
                f"GST, due on {day_text(due)}.\n\n{_sign(rep, 'Sales Manager', s.name)}")),
        ]
        if rng.random() < 0.65:
            steps.append(Step(anita, (rep,), cc=(me,), gap=300 + rng.randrange(1500),
                              body=(
                f"Dear {_first(rep)},\n\nReceived. {inv} is booked for payment on "
                f"{day_text(due)}.\n\nRegards,\n{anita.name}\nChief Financial Officer")))
        key = f"invoice-{i:03d}"
        paid = due < now.date()
        ins = (Insight(key, f"{key}:0", "invoice", "finance",
                       f"Invoice {inv} from {s.name}"[:120],
                       f"Our invoice {inv} against {po}", s.name, rep.email, inv, amount,
                       direction="payable", due_on=due, state="done" if paid else "open"),)
        out.append(_thread(key, "supplier", "Invoice",
                           f"Invoice {inv} for {po}", steps, now, start=start, asks=False,
                           reason=f"Invoice {inv}, due {day_text(due)}.",
                           archived=i % 2 == 0, party=s.key, insights=ins))
    return out


def gen_reminders(rng: random.Random, now: datetime, n: int) -> list[Thread]:
    me = _owner()
    anita = _p("anita")
    sups = _suppliers()
    out = []
    for i in range(n):
        s = sups[(i * 5 + 2) % len(sups)]
        rep = Addr(s.contact.name, s.contact.email)
        start = _start(rng, now, _days_ago(rng))
        amount = 40_000 + (i * 71_113) % 3_60_000
        inv = f"{s.key.split('-')[0][:4].upper()}-INV-{2900 + i * 11}"
        late = 7 + (i * 5) % 30
        steps = [
            Step(rep, (me,), cc=(anita,), body=(
                f"Dear Sir,\n\nA reminder: our invoice {inv} for {inr(amount)} is "
                f"overdue by {late} days. Please release the payment this week.\n\n"
                f"{_sign(rep, 'Sales Manager', s.name)}")),
        ]
        if i % 3 != 2:
            steps.append(Step(anita, (rep,), cc=(me,), gap=200 + rng.randrange(1500),
                              body=(
                f"Dear {_first(rep)},\n\nThe payment of {inv} goes out on Friday. "
                f"Sorry for the delay.\n\nRegards,\n{anita.name}")))
        key = f"reminder-{i:03d}"
        ins = (Insight(key, f"{key}:0", "payment_request", "finance",
                       f"{s.name}: {inv} is {late} days overdue"[:120],
                       f"our invoice {inv} for {inr(amount)} is overdue", s.name,
                       rep.email, inv, amount, direction="payable",
                       due_on=start.date() + timedelta(days=4),
                       state="open" if i % 3 == 2 else "done"),)
        out.append(_thread(key, "supplier", "Payment",
                           f"Payment reminder: invoice {inv}", steps, now, start=start,
                           reason=f"{s.name} asks for payment of {inv}.",
                           importance="high" if late > 25 else "normal", party=s.key,
                           insights=ins))
    return out


_DELAY_REASONS = (
    "a power cut at our plant for two days",
    "the transporter strike on the Chennai highway",
    "a rejected heat lot at the mill",
    "the late arrival of raw material",
    "a breakdown of our furnace",
    "the e-way bill portal outage",
)


def gen_delays(rng: random.Random, now: datetime, n: int) -> list[Thread]:
    w = _world()
    me = _owner()
    sups = _suppliers(exclude=("orbit-bearings",))
    deals = _plain_deals()
    out = []
    for i in range(n):
        s = sups[(i * 3 + 1) % len(sups)]
        rep = Addr(s.contact.name, s.contact.email)
        buyer = _buyer(i + 1)
        # Most delays are older than a week. Two are this week.
        days = (1 + i) if i < 2 else _days_ago(rng, 8)
        start = _start(rng, now, days)
        po = f"PO-{7400 + i * 7}"
        revised = start.date() + timedelta(days=5 + i % 9)
        cust = w.customer(deals[(i * 7) % len(deals)].customer)
        steps = [
            Step(rep, (buyer,), cc=(me,), body=(
                f"Dear {_first(buyer)},\n\nOur dispatch of {s.category.lower()} on "
                f"{po} is late because of {_DELAY_REASONS[i % len(_DELAY_REASONS)]}. "
                f"The revised dispatch date is {day_text(revised)}.\n\n"
                f"{_sign(rep, 'Sales Manager', s.name)}")),
            Step(buyer, (rep,), cc=(me,), gap=60 + rng.randrange(400), body=(
                f"Dear {_first(rep)},\n\nThis holds up our order for {cust.name}. "
                "Please expedite, and send a part dispatch if you can.\n\n"
                f"Regards,\n{buyer.name}")),
        ]
        if rng.random() < 0.5:
            steps.append(Step(rep, (buyer,), cc=(me,), gap=900 + rng.randrange(1800),
                              body=(
                f"Dear {_first(buyer)},\n\nA part dispatch leaves today. The balance "
                f"follows on {day_text(revised)}.\n\n{_sign(rep, 'Sales Manager', s.name)}")))
        key = f"delay-{i:03d}"
        ins = (Insight(key, f"{key}:0", "delivery", "projects",
                       f"{s.name}: dispatch on {po} is late"[:120],
                       f"The revised dispatch date is {day_text(revised)}", s.name,
                       rep.email, po, due_on=revised,
                       state="open" if revised >= now.date() else "done"),)
        out.append(_thread(key, "supplier", "Delivery",
                           f"Delay: {s.category} on {po}", steps, now, start=start,
                           asks=False, reason=f"{s.name} is late on {po}.",
                           importance="high" if i < 2 else "normal", party=s.key,
                           insights=ins))
    return out


def gen_receivables(rng: random.Random, now: datetime, n: int) -> list[Thread]:
    w = _world()
    me = _owner()
    fin = [_p("anita"), *(_p(p.key) for p in w.PEOPLE if p.dept == "finance")]
    custs = [c for c in w.CUSTOMERS if not c.hero]
    out = []
    for i in range(n):
        who = fin[i % len(fin)]
        cust = custs[(i * 9) % len(custs)]
        contact = Addr(cust.contact.name, cust.contact.email)
        start = _start(rng, now, _days_ago(rng))
        owed = 1_20_000 + (i * 2_31_557) % 18_00_000
        late = 15 + (i * 11) % 60
        steps = [
            Step(who, (me,), body=(
                f"Ishaan,\n\nCollections: {cust.name} owes {inr(owed)}, {late} days "
                f"overdue. I called {contact.name} twice. May I hold their next "
                f"dispatch?\n\n{_first(who)}")),
        ]
        if i % 4 != 3:
            steps.append(Step(me, (who,), gap=30 + rng.randrange(240), body=(
                f"{_first(who)}, yes. Hold the dispatch until half of it comes in. "
                f"I will call {_first(contact)} too.\n\nIshaan")))
        key = f"receivable-{i:03d}"
        ins = (Insight(key, f"{key}:0", "payment_request", "finance",
                       f"{cust.name} owes {inr(owed)}"[:120],
                       f"{cust.name} owes {inr(owed)}, {late} days overdue", cust.name,
                       who.email, f"AR-{cust.key}", owed, direction="receivable",
                       state="open" if i % 4 == 3 else "done"),)
        out.append(_thread(key, "internal", "Finance",
                           f"Collections: {cust.name}, {late} days overdue", steps, now,
                           start=start, reason=f"{_first(who)} asks to hold dispatch.",
                           insights=ins))
    return out


# Internal mail templates: (sender key or "*dept", subject, body, reply, asks).
# The body and the reply take {n}, {x}, {d} and {who}.
_INTERNAL = (
    ("suresh", "Daily production report, {d}",
     "OEE yesterday {n}%. VMC-3 was down {h} hours for a spindle alarm. {x} jobs "
     "left for dispatch.", None, False),
    ("ramesh", "Weekly operations review: agenda",
     "Agenda for Monday: capacity for the Nilgiri brackets, the 5-axis VMC "
     "commissioning, and overtime in fabrication.", "Add the ISO audit, please.",
     True),
    ("anita", "Cash position this week",
     "Collections {L1} this week, payables {L2} due. The bank balance covers "
     "it with a margin of {n} lakh.", "Thanks. Hold the Anvil payment to next week.",
     True),
    ("deepa", "Hiring: CNC operator shortlist",
     "Three candidates passed the trade test. Can you meet the first two on {d}?",
     "Yes, at 11:00. Please send their CVs.", True),
    ("deepa", "Leave request: {who}, {h} days",
     "{who} asks for {h} days of leave from {d}. Their supervisor agrees.",
     "Approved.", True),
    ("harish", "Steel price increase from JSR",
     "JSR raises EN8 bar prices by {h}% from next month. I propose a 3-month "
     "order now at the old price.", "Agreed. Keep the stock within 2 months.",
     True),
    ("manjunath", "Dispatch plan for {d}",
     "{x} dispatches tomorrow: Coimbatore, Pune and two local. Trucks are booked.",
     None, False),
    ("lakshmi", "Customer complaints this month: {h} open",
     "{h} complaints are open. The deburring checks on VMC-2 cause most of them. "
     "The 8D reports are on track.", None, False),
    ("arvind", "Sprint update: spindle monitoring",
     "The edge firmware now sends data every 10 seconds. The dashboard shows "
     "alarms by machine. Next: the Sahyadri pilot report.", None, False),
    ("vikram", "Trading desk weekly: bearings sales {L1}",
     "Bearings sales {L1} this week, motors {L2}. Aged motor stock is down {h}%.",
     "Good. Push the aged motor stock this month.", True),
    ("kavya", "Pipeline review: {x} quotes open",
     "{x} quotes are open, {L1} in total. Nilgiri and Tungabhadra are the big two.",
     "Let us review Nilgiri first on Monday.", True),
    ("priya", "Your travel to Coimbatore on {d}",
     "Your train leaves at 06:10. The Nilgiri visit is at 11:00, and the hotel "
     "is booked.", "Thanks, Priya.", True),
    ("priya", "Board papers: draft for review",
     "The draft board papers for the quarter are on the shared drive. Anita "
     "added the cash flow.", "I will read them tonight.", True),
    ("ganesh", "Night shift: tool breakage on VMC-2",
     "A drill broke at 02:30 on VMC-2. We lost {h} hours. The new tool life "
     "limit is in the program now.", None, False),
    ("farhan", "Welding fixture for the conveyor frames is ready",
     "The new fixture cuts the setup time by {h} minutes for each frame.",
     "Well done. Share it with Suresh.", False),
    ("ramesh", "Capex request: second deburring machine, {L1}",
     "A second deburring machine removes our main cause of complaints. Payback "
     "is about {h} months.", "Send it to Anita for the budget check.", True),
    ("anita", "GST return filed for the month",
     "GSTR-3B is filed. The input credit is {L1}.", None, False),
    ("deepa", "Safety: near miss in the press shop",
     "A guard was open on the press brake. Nobody was hurt. We retrained the "
     "shift today.", "Please add a guard interlock this week.", True),
    ("arvind", "Cloud cost for the IoT platform",
     "The platform costs {L1} a month now. With the Sahyadri pilot it rises "
     "about 20%.", None, False),
    ("harish", "Vendor rating: quarter scores",
     "The vendor scores are ready. Orbit and Anvil fell below 80 on delivery.",
     "Call both of them in for a review.", True),
    ("*", "Training request: {skill}",
     "May I attend a two-day course on {skill} next month? The cost is {L2}.",
     "Yes. Ask Deepa to book it.", True),
    ("*", "Expense claim for {d}",
     "My expense claim for the site visit is {L2}. The bills are with accounts.",
     None, True),
    ("*", "Idea: shorter setup on the night shift",
     "We can pre-set the tools for the night shift in the day. That saves about "
     "{h} minutes each night.", "Good idea. Try it next week with Ganesh.", True),
)

#: The OWNER's own asks: (person key, subject, body).
_ASKS = (
    ("ramesh", "Capacity for 4,500 brackets a month",
     "Can we hold 4,500 brackets a month from March without overtime? Please "
     "send me the numbers by Friday."),
    ("anita", "Credit exposure on the top 10 customers",
     "Please send me the credit exposure of the top 10 customers before the "
     "board meeting."),
    ("vikram", "Aged stock list",
     "Please send me the motors and bearings older than 180 days, with values."),
    ("kavya", "Lost deals this quarter",
     "Which deals did we lose this quarter, and why? A short list is enough."),
    ("suresh", "VMC commissioning date",
     "When does the 5-axis VMC finish its trials? I want to tell Nilgiri."),
    ("lakshmi", "ISO audit readiness",
     "Where do we stand on last year's audit findings?"),
    ("arvind", "Pilot price for other customers",
     "What price can we offer the next three IoT pilots?"),
    ("deepa", "Attrition this year",
     "How many people left this year, and from which teams?"),
)


def gen_internal(rng: random.Random, now: datetime, n: int) -> list[Thread]:
    w = _world()
    me = _owner()
    staff = list(w.PEOPLE)
    out = []
    for i in range(n):
        start = _start(rng, now, _days_ago(rng))
        key = f"internal-{i:03d}"
        if i % 6 == 5:  # the OWNER asks
            pk, subject, body = _ASKS[(i // 6) % len(_ASKS)]
            who = _p(pk)
            steps = [Step(me, (who,), body=f"{_first(who)},\n\n{body}\n\nIshaan")]
            if rng.random() < 0.7:
                steps.append(Step(who, (me,), gap=120 + rng.randrange(1800), body=(
                    f"Ishaan,\n\nHere it is. The short answer is in the sheet on the "
                    f"shared drive. I can walk you through it tomorrow.\n\n{_first(who)}")))
            out.append(_thread(key, "internal", "Internal", subject, steps, now,
                               start=start, asks=False,
                               reason=f"You asked {who.name}."))
            continue
        tpl = _INTERNAL[(i * 7) % len(_INTERNAL)]
        sk, subject, body, reply, asks = tpl
        if sk == "*":
            p = staff[(i * 13) % len(staff)]
            sender = Addr(p.name, p.email)
            cc = (_p(p.manager),) if p.manager and p.manager != "owner" else ()
        else:
            sender, cc = _p(sk), ()
        who = staff[(i * 5) % len(staff)]
        skill = who.skills[i % len(who.skills)]
        fill = {
            "n": 62 + (i * 7) % 25, "h": 2 + (i * 3) % 9, "x": 3 + (i * 5) % 14,
            "d": day_text(start.date() + timedelta(days=1 + i % 6)),
            "who": who.name, "skill": skill,
            "L1": inr(2_00_000 + (i * 91_237) % 40_00_000),
            "L2": inr(4_000 + (i * 2_713) % 45_000),
        }
        steps = [Step(sender, (me,), cc=cc,
                      body=f"Ishaan,\n\n{body.format(**fill)}\n\n{_first(sender)}")]
        if reply and rng.random() < 0.75:
            steps.append(Step(me, (sender,), gap=20 + rng.randrange(300),
                              body=f"{_first(sender)},\n\n{reply}\n\nIshaan"))
            if rng.random() < 0.6:
                steps.append(Step(sender, (me,), gap=15 + rng.randrange(240),
                                  body=f"Ishaan,\n\nNoted. I will do that.\n\n"
                                       f"{_first(sender)}"))
        out.append(_thread(key, "internal", "Internal", subject.format(**fill), steps,
                           now, start=start, asks=asks,
                           reason=f"{sender.name} wrote to you.",
                           importance="high" if i % 17 == 0 else "normal",
                           starred=i % 23 == 0))
    return out


# ── Noise ────────────────────────────────────────────────────────────────

#: (label, sender name, address, subjects, importance). Every address is
#: fictional and ends in ``.example``.
_NOISE = (
    ("Newsletter", "Bearings Weekly", "news@bearingsweekly.example",
     ("Bearings Weekly: steel prices and lead times", "Bearings Weekly: the new "
      "sealed range explained", "Bearings Weekly: how to read a clearance class"),
     "low"),
    ("Newsletter", "Machining Today", "digest@machiningtoday.example",
     ("Machining Today: five-axis tips", "Machining Today: tool life on stainless",
      "Machining Today: coolant that lasts"), "low"),
    ("Newsletter", "Hosur Industries Association", "events@hosurindustries.example",
     ("HIA monthly: power tariff update", "HIA monthly: skill centre courses"),
     "low"),
    ("Newsletter", "Steel Price Tracker", "prices@steeltracker.example",
     ("Steel tracker: EN8 and EN19 this week", "Steel tracker: plate prices ease"),
     "low"),
    ("Marketing", "ToolMart", "offers@toolmart.example",
     ("20% off carbide inserts this week", "Year-end sale on measuring tools"),
     "low"),
    ("Marketing", "Hosur Industrial Expo", "hello@hosurexpo.example",
     ("Book your stall at the Hosur Industrial Expo", "Last week to register"),
     "low"),
    ("Marketing", "CAMsoft", "sales@camsoft.example",
     ("Try CAMsoft 2027 free for 30 days", "Webinar: faster toolpaths"), "low"),
    ("Notification", "Tax Portal (demo)", "noreply@taxportal.example",
     ("Your return is filed", "A notice is waiting in your account"), "normal"),
    ("Notification", "Hosur Cooperative Bank", "alerts@hosurcoopbank.example",
     ("Payment of a supplier is processed", "Your account statement is ready"),
     "normal"),
    ("Notification", "Freight Tracker", "track@freighttracker.example",
     ("Shipment delivered: Coimbatore", "Shipment in transit: Pune"), "normal"),
    ("Receipt", "CloudHost", "billing@cloudhost.example",
     ("Your CloudHost receipt", "Payment received, thank you"), "normal"),
    ("Receipt", "Office Supply Co", "orders@officesupply.example",
     ("Order delivered: printer paper and toner",), "normal"),
    ("Calendar", "Kaveri Calendar", "calendar@kaveri.example",
     ("Invitation: weekly operations review", "Invitation: board meeting",
      "Updated: quality review"), "normal"),
    ("Cold Email", "LeadGen Pro", "growth@leadgenpro.example",
     ("1,000 new buyers for your parts?", "Quick question about your sales team"),
     "low"),
    ("Cold Email", "ERP Cloud", "sales@erpcloud.example",
     ("Is your ERP slowing you down?",), "low"),
)

#: How many mails of each label.
NOISE_COUNTS = {"Newsletter": 50, "Marketing": 30, "Notification": 25, "Receipt": 8,
                "Calendar": 6, "Cold Email": 10}


def gen_noise(rng: random.Random, now: datetime) -> list[Thread]:
    me = _owner()
    out = []
    for label, count in NOISE_COUNTS.items():
        senders = [s for s in _NOISE if s[0] == label]
        for i in range(count):
            _lab, name, addr, subjects, imp = senders[i % len(senders)]
            subject = subjects[(i // len(senders)) % len(subjects)]
            start = _start(rng, now, _days_ago(rng), business=False)
            body = (f"{subject}.\n\nThis is the {name} mail for this week. Read the "
                    "full issue in your account.\n\nYou get this mail because you "
                    f"signed up with {mailbox_address()}.")
            key = f"noise-{label.lower().replace(' ', '-')}-{i:03d}"
            archived = label == "Marketing" and i % 2 == 0
            out.append(_thread(
                key, "noise", label, subject, [Step(Addr(name, addr), (me,), body=body)],
                now, start=start, status=None, reason="", importance=imp,
                archived=archived, unread=rng.random() < 0.4))
    return out


# ── The mailbox ──────────────────────────────────────────────────────────

#: How many generated threads of each kind.
COUNTS = {"rfq": 45, "po": 30, "quality": 12, "squote": 25, "invoice": 25,
          "reminder": 12, "delay": 18, "receivable": 10, "internal": 108}


def build_mailbox(now: datetime) -> Mailbox:
    """The whole mailbox, from the world and *now*. Pure and deterministic."""
    rng = random.Random(SEED)
    box = Mailbox()
    box.threads.extend(hero_threads(now))
    box.threads.extend(gen_rfqs(rng, now, COUNTS["rfq"]))
    box.threads.extend(gen_pos(rng, now, COUNTS["po"]))
    box.threads.extend(gen_quality(rng, now, COUNTS["quality"]))
    box.threads.extend(gen_supplier_quotes(rng, now, COUNTS["squote"]))
    box.threads.extend(gen_invoices(rng, now, COUNTS["invoice"]))
    box.threads.extend(gen_reminders(rng, now, COUNTS["reminder"]))
    box.threads.extend(gen_delays(rng, now, COUNTS["delay"]))
    box.threads.extend(gen_receivables(rng, now, COUNTS["receivable"]))
    box.threads.extend(gen_internal(rng, now, COUNTS["internal"]))
    box.threads.extend(gen_noise(rng, now))
    return box


# ── The SQL ──────────────────────────────────────────────────────────────

INSERT_ACCOUNT = (
    "INSERT INTO email_accounts (id, organization_id, user_id, provider, "
    "email_address, label, avatar_color, credentials_encrypted, sync_enabled, "
    "sync_interval_secs, last_synced_at, last_history_id, sync_status, sync_error, "
    "webhook_subscription_id, webhook_client_state, webhook_expires_at, "
    "initial_sync_done, is_default, onboarding_done_at, in_all_inboxes, "
    "preset_rules_seeded_at, created_at, updated_at) "
    "VALUES (%s, %s, %s, %s, %s, %s, '#0f766e', %s, false, 300, %s, NULL, 'idle', "
    "NULL, NULL, NULL, NULL, true, "
    "NOT EXISTS (SELECT 1 FROM email_accounts o WHERE o.organization_id = %s "
    "AND o.user_id = %s AND o.is_default), %s, true, %s, %s, %s)"
)

INSERT_MESSAGE = (
    "INSERT INTO email_messages (id, account_id, provider_message_id, "
    "internet_message_id, thread_id, folder, labels, from_address, to_addresses, "
    "cc_addresses, subject, body_text, snippet, has_attachments, is_read, "
    "is_starred, is_flagged, importance, categories, received_at, synced_at, "
    "created_at, updated_at, rules_processed_at, insights_at) "
    "VALUES (%s, %s, %s, %s, %s, %s, '{}'::text[], %s::jsonb, %s::jsonb, %s::jsonb, "
    "%s, %s, %s, false, %s, %s, %s, %s, %s::text[], %s, %s, %s, %s, %s, %s)"
)

INSERT_SENDER = (
    "INSERT INTO email_senders (id, account_id, email, name, category, "
    "category_source, categorized_at, created_at, updated_at) "
    "VALUES (%s, %s, %s, %s, %s, 'rule', %s, %s, %s)"
)

INSERT_STATUS = (
    "INSERT INTO email_thread_status (account_id, thread_id, status, "
    "last_message_id, last_message_at, reason, classified_at) "
    "VALUES (%s, %s, %s, %s, %s, %s, %s)"
)

INSERT_INSIGHT = (
    "INSERT INTO email_insights (id, organization_id, account_id, message_id, "
    "domain, fact_type, direction, title, counterpart, counterpart_email, ref, "
    "amount, currency, due_on, quote, confidence, extractor_version, dedupe_key, "
    "state, created_at, updated_at) "
    "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, "
    "%s, %s, %s, %s)"
)

INSERT_RULE_RUN = (
    "INSERT INTO email_executed_rules (id, account_id, rule_id, rule_name, "
    "message_id, provider_message_id, thread_id, subject, from_address, status, "
    "automated, actions_taken, reason, created_at, match_source, action_errors) "
    "VALUES (%s, %s, NULL, %s, %s, %s, %s, %s, %s, %s, true, %s::jsonb, %s, %s, "
    "%s, '[]'::jsonb)"
)

INSERT_DRAFT = (
    "INSERT INTO email_ai_drafts (account_id, thread_id, draft_text, created_at) "
    "VALUES (%s, %s, %s, %s)"
)


def _all_ids(box: Mailbox) -> dict[str, list[str]]:
    """The ids of every row. They depend on the world only, never the clock."""
    return {
        "messages": [m.id for m in box.messages],
        "threads": [t.id for t in box.threads],
        "senders": [s.id for s in box.senders],
        "insights": [i.id for i in box.insights],
        "rule_runs": [r.id for r in box.rule_runs],
    }


def _ids(ctx: Any) -> dict[str, list[str]]:
    return _all_ids(build_mailbox(clock(ctx.today)))


def reset(ctx: Any) -> None:
    """Delete the seeded rows, by their ids, in the bound tenant only.

    Each child table goes first by its own ids. The account goes last, and its
    ``ON DELETE CASCADE`` takes any row that a member added to the demo mailbox
    in the app.
    """
    ids = _ids(ctx)
    acct = account_id()
    org = str(ctx.org_id)
    q = ctx.conn.execute
    # Each delete names the bound org too (S11): the ids are fixed, and an
    # owner role that bypasses RLS would otherwise reach another org's rows.
    q("DELETE FROM email_ai_drafts WHERE account_id = %s AND thread_id = ANY(%s) "
      "AND organization_id = %s", (acct, ids["threads"], org))
    q("DELETE FROM email_insights WHERE id = ANY(%s::uuid[]) AND organization_id = %s",
      (ids["insights"], org))
    q("DELETE FROM email_executed_rules WHERE id = ANY(%s::uuid[]) AND organization_id = %s",
      (ids["rule_runs"], org))
    q("DELETE FROM email_thread_status WHERE account_id = %s AND thread_id = ANY(%s) "
      "AND organization_id = %s", (acct, ids["threads"], org))
    q("DELETE FROM email_senders WHERE id = ANY(%s::uuid[]) AND organization_id = %s",
      (ids["senders"], org))
    q("DELETE FROM email_messages WHERE id = ANY(%s::uuid[]) AND organization_id = %s",
      (ids["messages"], org))
    q("DELETE FROM email_accounts WHERE id = %s AND organization_id = %s", (acct, org))


def _addrs(addrs: tuple[Addr, ...]) -> str:
    return json.dumps([a.as_dict() for a in addrs])


def seed(ctx: Any) -> dict[str, int]:
    reset(ctx)
    now = clock(ctx.today)
    box = build_mailbox(now)
    acct = account_id()
    org = str(ctx.org_id)
    uid = owner_user_id()
    first = min(m.at for m in box.messages)
    conn = ctx.conn
    conn.execute(INSERT_ACCOUNT, (
        acct, org, uid, PROVIDER, mailbox_address(), MAILBOX_LABEL,
        PLACEHOLDER_CREDENTIAL, now, org, uid, first, first, first, now))
    msgs = box.messages
    runs = box.rule_runs
    with conn.cursor() as cur:
        cur.executemany(INSERT_MESSAGE, [(
            m.id, acct, m.provider_id, m.internet_id, t.id, m.folder,
            json.dumps(m.sender.as_dict()), _addrs(m.to), _addrs(m.cc), m.subject,
            m.body, m.snippet, m.is_read, m.is_starred, m.is_flagged, m.importance,
            list(m.categories), m.at, m.at + timedelta(minutes=1), m.at, m.at,
            m.at + timedelta(minutes=1), m.at + timedelta(minutes=2),
        ) for t in box.threads for m in t.messages])
        first_seen: dict[str, datetime] = {}
        for m in msgs:
            if m.inbound:
                first_seen.setdefault(m.sender.email.lower(), m.at)
        cur.executemany(INSERT_SENDER, [(
            s.id, acct, s.email, s.name, s.category,
            first_seen[s.email] + timedelta(minutes=2), first_seen[s.email],
            first_seen[s.email] + timedelta(minutes=2)) for s in box.senders])
        cur.executemany(INSERT_STATUS, [(
            acct, t.id, t.status, t.last.id, t.last.at, t.reason,
            t.last.at + timedelta(minutes=2)) for t in box.threads if t.status])
        by_key = {m.key: m for m in msgs}
        cur.executemany(INSERT_INSIGHT, [(
            i.id, org, acct, by_key[i.message_key].id, i.domain, i.fact_type,
            i.direction, i.title, i.counterpart, i.counterpart_email, i.ref,
            i.amount, i.currency, i.due_on, i.quote, i.confidence, EXTRACTOR_VERSION,
            i.dedupe_key, i.state, by_key[i.message_key].at + timedelta(minutes=3),
            by_key[i.message_key].at + timedelta(minutes=3),
        ) for i in box.insights])
        cur.executemany(INSERT_RULE_RUN, [(
            r.id, acct, r.rule_name, r.message.id, r.message.provider_id, r.thread_id,
            r.message.subject, r.message.sender.email, r.status, json.dumps(r.actions),
            r.reason, r.message.at + timedelta(minutes=1), r.match_source,
        ) for r in runs])
        cur.executemany(INSERT_DRAFT, [(
            acct, t.id, t.draft, t.messages[-1].at) for t in box.drafts])
    counts = {"threads": len(box.threads), "messages": len(msgs),
              "insights": len(box.insights), "rule_runs": len(runs),
              "drafts": len(box.drafts)}
    print(f"  email: {counts}")
    return counts


class EmailSeedError(RuntimeError):
    """A seeded row breaks an invariant that the UI or the safety needs."""


def verify(ctx: Any) -> dict[str, int]:
    """Counts of each table for the demo mailbox, and the invariants.

    After a reset every count is 0 and nothing raises. With the mailbox
    present, a broken invariant raises :class:`EmailSeedError`.
    """
    acct = account_id()
    ids = _ids(ctx)
    q = ctx.conn.execute

    def one(sql: str, params: tuple) -> int:
        return int(q(sql, params).fetchone()[0])

    counts = {
        "email_accounts": one("SELECT count(*) FROM email_accounts WHERE id = %s",
                              (acct,)),
        "email_messages": one(
            "SELECT count(*) FROM email_messages WHERE id = ANY(%s::uuid[])",
            (ids["messages"],)),
        "email_threads": one(
            "SELECT count(DISTINCT thread_id) FROM email_messages "
            "WHERE id = ANY(%s::uuid[])", (ids["messages"],)),
        "email_senders": one(
            "SELECT count(*) FROM email_senders WHERE id = ANY(%s::uuid[])",
            (ids["senders"],)),
        "email_thread_status": one(
            "SELECT count(*) FROM email_thread_status WHERE account_id = %s "
            "AND thread_id = ANY(%s)", (acct, ids["threads"])),
        "email_insights": one(
            "SELECT count(*) FROM email_insights WHERE id = ANY(%s::uuid[])",
            (ids["insights"],)),
        "email_executed_rules": one(
            "SELECT count(*) FROM email_executed_rules WHERE id = ANY(%s::uuid[])",
            (ids["rule_runs"],)),
        "email_ai_drafts": one(
            "SELECT count(*) FROM email_ai_drafts WHERE account_id = %s "
            "AND thread_id = ANY(%s)", (acct, ids["threads"])),
    }
    if counts["email_accounts"] == 0:
        return counts
    bad: list[str] = []
    row = q("SELECT sync_enabled, credentials_encrypted, webhook_subscription_id, "
            "last_history_id, user_id, organization_id::text FROM email_accounts "
            "WHERE id = %s", (acct,)).fetchone()
    if row[0] is not False:
        bad.append("sync_enabled is not false")
    if row[1] != PLACEHOLDER_CREDENTIAL:
        bad.append("the credential is not the placeholder")
    if row[2] is not None or row[3] is not None:
        bad.append("a push channel or a sync cursor is set")
    if row[4] != owner_user_id() or row[5] != str(ctx.org_id):
        bad.append("the account has the wrong owner or tenant")
    # Every thread has a label and a priority, on its mail.
    unlabelled = one(
        "SELECT count(*) FROM (SELECT thread_id FROM email_messages "
        "WHERE id = ANY(%s::uuid[]) GROUP BY thread_id "
        "HAVING NOT bool_or(cardinality(categories) > 0)) x", (ids["messages"],))
    if unlabelled:
        bad.append(f"{unlabelled} threads have no label")
    holes = one(
        "SELECT count(*) FROM email_messages WHERE id = ANY(%s::uuid[]) AND ("
        "importance NOT IN ('high', 'normal', 'low') OR received_at IS NULL "
        "OR coalesce(body_text, '') = '' OR coalesce(snippet, '') = '' "
        "OR coalesce(subject, '') = '' OR thread_id IS NULL "
        "OR rules_processed_at IS NULL OR insights_at IS NULL "
        "OR invite_tries IS NOT NULL)", (ids["messages"],))
    if holes:
        bad.append(f"{holes} messages miss a value that the UI or a sweep needs")
    pending = one(
        "SELECT count(*) FROM email_executed_rules WHERE account_id = %s "
        "AND status NOT IN ('APPLIED', 'SKIPPED')", (acct,))
    if pending:
        bad.append(f"{pending} rule runs are not APPLIED or SKIPPED")
    queued = one("SELECT count(*) FROM email_scheduled_sends WHERE account_id = %s",
                 (acct,))
    if queued:
        bad.append(f"{queued} scheduled sends exist for the demo mailbox")
    if bad:
        raise EmailSeedError("; ".join(bad))
    return counts
