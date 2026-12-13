"""WhatsApp history of the Kaveri demo: the ``wa_*`` tables, as a sync writes them.

Three numbers:

* the OWNER's own number (a ``member`` account, "My WhatsApp", a preview
  app under D241.18), with categories, labels, a triage status for each
  chat and the promises that customers made;
* the sales number and the service number of the company (``org`` accounts,
  WS-WB). The bots of an org number stay dark behind ``WHATSAPP_BOTS_ORGS``.

The columns follow ``seed_demo.seed_whatsapp``, the Kite seed. The rows look
like the end of a sync: each message is processed by the rules
(``rules_processed_at``) and checked for a promise (``commitment_checked_at``).

**Nothing here can reach Meta or a person.**

* Each account holds the placeholder ``demo-placeholder-not-a-credential``.
  Every provider call decrypts the credential first
  (``routes/whatsapp/core.py`` ``_provider_for_account``), and the
  placeholder is no Fernet token, so the call fails before any request.
* No row is a queued send: each outbound message is ``read`` already, and
  the seed writes no ``wa_ai_drafts``, no ``whatsapp_pending_acts`` and no
  ``wa_event`` row. Each category has ``auto_reply_policy = 'never'``.
* The messages are text only, so the transcription sweep has no voice note
  to fetch.

**Phones.** Contact phones repeat in the world. The tables key some rows on
the phone (``wa_chats.wa_chat_id``, ``wa_contacts.phone_number`` and
``wa_chat_labels``). So each number keeps the FIRST chat for each distinct
phone, in a fixed order, and drops a later chat with the same phone. A chat
never uses the phone of its own number. Every phone is a world phone, so each
one is ``+91 98000 000NN``.

``wa_accounts`` and its children carry no ``organization_id`` in the
numbered migrations. The generated tenancy migration adds it with the default
``app.tenant_id``, so the bound connection stamps each row. ``reset`` deletes
the three accounts by their sid ids. Each child row goes by cascade.
"""

from __future__ import annotations

import hashlib
import json
import random
import uuid
from dataclasses import dataclass, field, replace
from datetime import date, datetime, timedelta, timezone
from typing import Any

IST = timezone(timedelta(hours=5, minutes=30))
WINDOW_DAYS = 90
PLACEHOLDER = "demo-placeholder-not-a-credential"

#: The phone slots of the two org numbers. Contacts share slots 62..99, so a
#: chat with the same phone as its own number is dropped (see the docstring).
SALES_SLOT = 99
SERVICE_SLOT = 98


# ── World accessors (the only place that reads world.py) ─────────────────

def _world():
    from . import world

    return world


def _sid(kind: str, key: str) -> str:
    from . import ctx as _ctx

    return str(_ctx.sid(kind, key))


def clock(today: date, real: datetime | None = None) -> datetime:
    from .chat import clock as _clock

    return _clock(today, real)


def digits(phone: str) -> str:
    return "".join(c for c in phone if c.isdigit())


def _short(name: str) -> str:
    return name.split(" Pvt")[0].split(" Ltd")[0]


def _numeric_id(kind: str, key: str, width: int = 15) -> str:
    """A stable numeric id for a Meta field, such as ``phone_number_id``."""
    n = uuid.UUID(_sid(kind, key)).int % (10 ** (width - 1))
    return str(10 ** (width - 1) + n)


# ── Accounts, categories, labels ─────────────────────────────────────────

@dataclass(frozen=True)
class AccountSpec:
    key: str
    owner_kind: str  # "member" or "org"
    display_name: str
    slot: int | None  # None: the OWNER's own phone


ACCOUNTS = (
    AccountSpec("owner", "member", "Ishaan Pilar", None),
    AccountSpec("sales", "org", "Kaveri Sales", SALES_SLOT),
    AccountSpec("service", "org", "Kaveri Service Desk", SERVICE_SLOT),
)

#: name, icon, notify, auto reply (always never), draft, escalate minutes.
CATEGORIES = (
    ("Key customers", "star", "instant", "never", "always", 120),
    ("Team", "tag", "digest", "never", "on_intent", 1440),
    ("Vendors", "tag", "digest", "never", "on_intent", 1440),
    ("Customers", "tag", "digest", "never", "on_intent", 480),
)

LABELS = (
    ("kpi-hot", "Hot lead", "#25D366"), ("kpi-quote", "Quote sent", "#53BDEB"),
    ("kpi-po", "PO awaited", "#FFD279"), ("kpi-pay", "Payment due", "#FF9DFF"),
    ("kpi-ncr", "Quality issue", "#FF5C5C"), ("kpi-dispatch", "Dispatch", "#A5B4FC"),
)

STATUS_REASON = {
    "NEEDS_REPLY": "they asked a question and await your reply",
    "AWAITING": "you replied and are waiting on them",
    "DONE": "conversation closed",
    "FYI": "no reply needed",
}

# ── Conversations ────────────────────────────────────────────────────────
#
# A message template is (direction, text, intent). "commit" marks an inbound
# promise. The text takes {first}, {me}, {cust}, {deal}, {prod}, {qty}, {po},
# {day} and {value}.

Msg = tuple[str, str, str | None]

#: The hero episodes: (days ago, messages). They follow the four storylines.
HERO_EPISODES: dict[str, tuple[tuple[int, tuple[Msg, ...]], ...]] = {
    "nilgiri": (
        (41, (("in", "Hello Ishaan ji, we are sending an RFQ for 4,000 caliper brackets a month. Please quote by next week.", "quote_request"),
              ("out", "Thank you {first} ji. Kavya will share the quote by Monday.", None))),
        (24, (("in", "Quote received. Price is high compared to two other vendors.", "quote_request"),
              ("out", "We include PPAP level 3 and a dedicated fixture. Let us discuss on a call.", None),
              ("in", "Ok, call at 4 pm tomorrow.", "scheduling"))),
        (12, (("in", "We need 6% off on DL-2041 to close this month.", "quote_request"),
              ("out", "6% is difficult. We can do 3% with a 12-month volume commitment.", None),
              ("in", "Let me check with my MD. Will confirm by Friday.", "commit"))),
    ),
    "deccan": (
        (50, (("in", "Ishaan ji, our kiln shutdown is fixed for January. We need the inlet seal and bearings kit.", "quote_request"),
              ("out", "Noted {first} ji. Vikram will visit your plant this week.", None))),
        (19, (("in", "Please confirm the spherical roller bearings are in stock.", "order_status"),
              ("out", "Orbit confirms delivery in 10 days. We will stage them at Hosur.", None))),
        (5, (("in", "Drawing rev C is final. Please confirm the seal frame date.", "scheduling"),
             ("out", "Frame welding is 60% done. On site one week before the shutdown.", None),
             ("in", "Good. Please share photos when it is ready.", None))),
    ),
    "sahyadri": (
        (58, (("in", "Hi Ishaan, our board approved the spindle monitoring pilot for 12 machines.", None),
              ("out", "Thank you Nandini. Arvind leads it from our side. Kick-off on Monday.", None))),
        (15, (("in", "Your alert caught a bearing issue on S-07. Our maintenance team is impressed.", "social"),
              ("out", "Great to hear. That is exactly what the pilot is for.", None))),
        (3, (("in", "Can you share a plan for our other two plants? I want to take it to the board.", "quote_request"),)),
    ),
    "tungabhadra": (
        (34, (("in", "We won the municipal tender. Please send your best price for filter press frames and valves.", "quote_request"),
              ("out", "Congratulations {first} ji. Kavya sends the revised offer today.", None))),
        (16, (("in", "We need 60-day credit for this order.", "payment"),
              ("out", "Let me check with our CFO and come back.", None))),
        (2, (("in", "PO is ready for signature. Will send it by Thursday if 60-day credit is ok.", "commit"),
             ("out", "Credit is approved at 60 days for this PO. Please go ahead.", None),
             ("in", "Thank you. PO by Thursday.", None))),
    ),
}

MEMBER_EPISODES: tuple[tuple[Msg, ...], ...] = (
    (("in", "Sir, {prod} batch passed inspection. Dispatch tomorrow.", "order_status"),
     ("out", "Good. Inform the customer.", None)),
    (("in", "Sir, can you approve the PO for {prod}? It is in the app.", "payment"),
     ("out", "Approved.", None)),
    (("in", "Call me when free, sir. Small issue with {cust}.", "scheduling"),
     ("out", "Calling in 10 minutes.", None)),
    (("out", "Please send me the weekly numbers by 5 pm.", None),
     ("in", "Sending now, sir.", None)),
    (("in", "Machine VMC-02 is back after the spindle repair.", None),
     ("out", "Thanks for the quick fix.", None)),
    (("in", "Sir, leave for 2 days next week for a family function. Applied in the app.", "scheduling"),
     ("out", "Ok, approved. Hand over to your backup.", None)),
)

MEMBER_TAILS: dict[str, tuple[Msg, ...]] = {
    "NEEDS_REPLY": (("in", "Sir, {cust} asks for a 5% discount on {deal}. Can we agree?", "quote_request"),),
    "AWAITING": (("out", "Please send me the status of {deal} before the review. What is the next step?", None),),
    "DONE": (("in", "Done sir, the report is in your mail.", None), ("out", "Thanks.", None)),
    "FYI": (("in", "FYI sir, {cust} paid {value} today.", None),),
}

SUPPLIER_EPISODES: tuple[tuple[Msg, ...], ...] = (
    (("out", "Please confirm the delivery date for PO-{po}.", None),
     ("in", "Dispatching on {day}. LR copy will follow.", "order_status")),
    (("in", "Price revision from next month: 3% on all items. Letter in your mail.", None),
     ("out", "Noted. Please hold the old price for open POs.", None)),
    (("in", "Payment for invoice of PO-{po} is due. Please release.", "payment"),
     ("out", "Accounts will release it this week.", None)),
    (("out", "Need {qty} nos urgently. Can you send part delivery?", None),
     ("in", "Yes, 50% tomorrow and the rest next week.", "order_status")),
)

SUPPLIER_TAILS: dict[str, tuple[Msg, ...]] = {
    "NEEDS_REPLY": (("in", "Can you confirm the revised order quantity for PO-{po}? We start production on Monday.", "order_status"),),
    "AWAITING": (("out", "Please share the test certificate for PO-{po}. When can you send it?", None),),
    "DONE": (("in", "Material delivered at your Hosur gate.", "order_status"), ("out", "Received, thank you.", None)),
    "FYI": (("in", "Our plant is closed on Saturday for maintenance.", None),),
}

CUSTOMER_EPISODES: tuple[tuple[Msg, ...], ...] = (
    (("in", "Please send your best rate for {qty} nos {prod}.", "quote_request"),
     ("out", "Quote sent in the mail. Valid for 30 days.", None)),
    (("in", "When will our order reach? It was promised for this week.", "order_status"),
     ("out", "It leaves our plant on {day}. I will share the LR.", None)),
    (("out", "Our payment reminder: invoice of {value} is past due. Please arrange.", None),
     ("in", "Will release it this week.", "commit")),
    (("in", "Thank you for the quick delivery. Good quality.", "social"),
     ("out", "Thank you. Happy to help.", None)),
)

CUSTOMER_TAILS: dict[str, tuple[Msg, ...]] = {
    "NEEDS_REPLY": (("in", "Can you do {qty} nos {prod} by month end? Need a confirmation today.", "quote_request"),),
    "AWAITING": (("out", "Revised offer for {deal} sent. Can you confirm the PO date?", None),),
    "DONE": (("in", "Received the goods. All ok.", "order_status"), ("out", "Thank you.", None)),
    "FYI": (("in", "Our purchase head is on leave till Monday.", None),),
}

SALES_EPISODES: tuple[tuple[Msg, ...], ...] = (
    (("in", "Hi, I need a quote for {qty} nos {prod}. Delivery to our plant.", "quote_request"),
     ("out", "Thank you for your enquiry. Our team sends the quote within 24 hours.", None),
     ("out", "Quote sent to your email. Please let us know if you have questions.", None)),
    (("in", "Do you have {prod} in stock?", "order_status"),
     ("out", "Yes, ex-stock from Bengaluru. Price {value} for the lot, GST extra.", None),
     ("in", "Ok, sending the PO.", "commit")),
    (("in", "Please share your catalogue for motors and VFDs.", "quote_request"),
     ("out", "Catalogue sent by email. A sales engineer will call you.", None)),
)

SERVICE_EPISODES: tuple[tuple[Msg, ...], ...] = (
    (("in", "The {prod} you supplied is making noise after 2 weeks. Please help.", "service_issue"),
     ("out", "Sorry for the trouble. Please share the serial number and a photo.", None),
     ("in", "Sent.", None),
     ("out", "Thank you. Our engineer visits on {day} between 10 and 1.", None)),
    (("in", "Motor tripping on overload. Is it under warranty?", "service_issue"),
     ("out", "Yes, it is within 12 months. We will replace it after a check.", None)),
    (("in", "Dashboard login is not working for our maintenance team.", "service_issue"),
     ("out", "We reset the access. Please try again and tell us.", None),
     ("in", "Working now. Thanks.", None)),
)


# ── The rows ─────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class MessageRow:
    id: str
    wa_message_id: str
    direction: str
    text: str
    intent: str | None
    commit: bool
    at: datetime


@dataclass(frozen=True)
class ChatRow:
    id: str
    account: str  # account key
    key: str
    digits: str
    name: str
    category: str | None
    status: str | None
    labels: tuple[str, ...]
    messages: tuple[MessageRow, ...] = field(default=())


@dataclass(frozen=True)
class AccountRow:
    id: str
    key: str
    owner_kind: str
    user_id: str | None
    phone_number: str
    phone_number_id: str
    waba_id: str
    display_name: str


def build_accounts() -> tuple[AccountRow, ...]:
    w = _world()
    out = []
    for spec in ACCOUNTS:
        phone = w.OWNER.phone if spec.slot is None else w.phone(spec.slot)
        out.append(AccountRow(
            id=_sid("wa_account", spec.key), key=spec.key, owner_kind=spec.owner_kind,
            user_id=w.OWNER.email.lower() if spec.owner_kind == "member" else None,
            phone_number="+" + digits(phone),
            phone_number_id=_numeric_id("wa_phone_number_id", spec.key),
            waba_id=_numeric_id("wa_waba_id", "kaveri"),
            display_name=spec.display_name,
        ))
    return tuple(out)


def _counterparts() -> dict[str, list[tuple[str, str, str, str | None, str]]]:
    """For each account: (chat key, phone, display name, category, kind).

    The order is the priority. A later chat with a phone that is taken drops.
    """
    w = _world()
    owner: list[tuple[str, str, str, str | None, str]] = []
    for s in w.STORYLINES:
        cust = w.customer(s.customer)
        for c in cust.contacts:
            kind = f"hero:{cust.key}" if c is cust.contacts[0] else "customer"
            owner.append((f"c:{c.key}", c.phone, f"{c.name} · {_short(cust.name)}",
                          "Key customers", kind))
    for key in ("ramesh", "suresh", "kavya", "vikram", "anita", "arvind", "lakshmi",
                "harish", "manjunath", "priya", "deepa", "ganesh", "farhan", "prakash"):
        p = w.person(key)
        owner.append((f"p:{p.key}", p.phone, p.name, "Team", "member"))
    for key in ("orbit-bearings", "swift-cargo", "sensorika", "jsr-steel",
                "dynamo-motors", "flowline-valves", "anvil-castings"):
        sup = w.supplier(key)
        owner.append((f"s:{sup.contact.key}", sup.contact.phone,
                      f"{sup.contact.name} · {sup.name}", "Vendors", "supplier"))
    plain = [c for c in w.CUSTOMERS if not c.hero]
    for cust in plain[:12]:
        owner.append((f"c:{cust.contact.key}", cust.contact.phone,
                      f"{cust.contact.name} · {_short(cust.name)}", "Customers", "customer"))
    sales = [(f"c:{c.contact.key}", c.contact.phone,
              f"{c.contact.name} · {_short(c.name)}", None, "sales")
             for c in plain[6:30]]
    service = [(f"c:{c.contacts[-1].key}", c.contacts[-1].phone,
                f"{c.contacts[-1].name} · {_short(c.name)}", None, "service")
               for c in (*w.CUSTOMERS[:4], *plain[18:])]
    return {"owner": owner, "sales": sales, "service": service}


#: How many chats each number keeps, at most.
LIMITS = {"owner": 34, "sales": 14, "service": 10}


def _fill(text: str, first: str, rng: random.Random) -> str:
    w = _world()
    d = rng.choice(w.DEALS)
    prod = w.product(d.products[0])
    day = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday")
    return text.format(
        first=first, me=w.OWNER.name.split()[0], cust=_short(w.customer(d.customer).name),
        deal=d.key, prod=prod.name, qty=rng.choice((20, 40, 50, 100, 200, 500)),
        po=7700 + rng.randint(0, 99), day=rng.choice(day),
        value=f"₹{(d.value_inr // 10) / 1_00_000:.1f} lakh")


def _episodes(kind: str) -> tuple[tuple[tuple[Msg, ...], ...], dict[str, tuple[Msg, ...]] | None]:
    return {
        "member": (MEMBER_EPISODES, MEMBER_TAILS),
        "supplier": (SUPPLIER_EPISODES, SUPPLIER_TAILS),
        "customer": (CUSTOMER_EPISODES, CUSTOMER_TAILS),
        "sales": (SALES_EPISODES, None),
        "service": (SERVICE_EPISODES, None),
    }[kind]


_STATUS_CYCLE = ("NEEDS_REPLY", "DONE", "AWAITING", "DONE", "FYI", "NEEDS_REPLY", "DONE")


def _status_of(msgs: list[MessageRow], now: datetime) -> str:
    last = msgs[-1]
    if last.direction == "in" and last.intent in (
            "payment", "order_status", "quote_request", "service_issue", "scheduling"):
        return "NEEDS_REPLY" if now - last.at < timedelta(days=4) else "DONE"
    if last.direction == "in" and last.intent == "commit":
        return "AWAITING"
    if last.direction == "out" and "?" in last.text:
        return "AWAITING"
    if last.direction == "in":
        return "FYI"
    return "DONE"


def _at(now: datetime, days_ago: int, minute: int) -> datetime:
    day = now.date() - timedelta(days=days_ago)
    at = datetime(day.year, day.month, day.day, tzinfo=IST) + timedelta(minutes=minute)
    return at if at < now else now - timedelta(minutes=30)


def strictly_before(msgs: list[MessageRow], now: datetime) -> list[MessageRow]:
    """The messages with each time before *now* and each time later than the
    one before it.

    The +1 minute chain can step past now. A walk from the newest message
    back gives each one at most the time of the next one minus a second, and
    the newest at most *now*. A time only moves back, so the order holds.
    """
    out: list[MessageRow] = []
    limit = now
    for m in reversed(msgs):
        at = min(m.at, limit)
        out.append(m if at == m.at else replace(m, at=at))
        limit = at - timedelta(seconds=1)
    out.reverse()
    return out


def build_chats(now: datetime) -> tuple[ChatRow, ...]:
    """Every chat and its messages, from the world and *now*. Pure."""
    accounts = {a.key: a for a in build_accounts()}
    out: list[ChatRow] = []
    for acct_key, rows in _counterparts().items():
        acct = accounts[acct_key]
        taken = {digits(acct.phone_number)}
        kept = 0
        for idx, (ckey, phone, name, category, kind) in enumerate(rows):
            num = digits(phone)
            if num in taken or kept >= LIMITS[acct_key]:
                continue
            taken.add(num)
            kept += 1
            chat_id = _sid("wa_chat", f"{acct_key}:{ckey}")
            rng = random.Random(f"wa:{acct_key}:{ckey}")
            first = name.split()[0]
            plan: list[tuple[int, tuple[Msg, ...]]] = []
            if kind.startswith("hero:"):
                plan = list(HERO_EPISODES[kind.split(":", 1)[1]])
            else:
                pool, tails = _episodes(kind)
                n_ep = 3 + rng.randint(0, 3)
                days = sorted(rng.sample(range(6, WINDOW_DAYS - 1), n_ep), reverse=True)
                plan = [(d, rng.choice(pool)) for d in days]
                if tails is not None:
                    want = _STATUS_CYCLE[kept % len(_STATUS_CYCLE)]
                    tail_day = rng.randint(0, 2) if want in ("NEEDS_REPLY", "AWAITING") \
                        else rng.randint(3, 5)
                    plan.append((tail_day, tails[want]))
                else:
                    plan.append((rng.randint(0, 3), rng.choice(pool)))
            msgs: list[MessageRow] = []
            for days_ago, episode in plan:
                minute = 9 * 60 + 30 + rng.randint(0, 9 * 60)
                for m, (direction, text, intent) in enumerate(episode):
                    n = len(msgs)
                    at = _at(now, days_ago, minute + m * rng.randint(2, 40))
                    if msgs and at <= msgs[-1].at:
                        at = msgs[-1].at + timedelta(minutes=1)
                    msgs.append(MessageRow(
                        id=_sid("wa_msg", f"{acct_key}:{ckey}:{n}"),
                        wa_message_id="wamid.kpi." + hashlib.sha256(
                            f"{chat_id}:{n}".encode()).hexdigest()[:24],
                        direction=direction,
                        text=_fill(text, first, rng),
                        intent=None if intent == "commit" else intent,
                        commit=intent == "commit",
                        at=at,
                    ))
            msgs = strictly_before(msgs, now)
            labels: list[str] = []
            status = None
            if acct.owner_kind == "member":
                status = _status_of(msgs, now)
                if kind.startswith("hero:") or (kind == "customer" and idx % 3 == 0):
                    labels.append("kpi-hot" if kind.startswith("hero:") else "kpi-quote")
                if kind.startswith("hero:"):
                    labels.append({"nilgiri": "kpi-quote", "deccan": "kpi-dispatch",
                                   "sahyadri": "kpi-hot", "tungabhadra": "kpi-po"}[kind[5:]])
                if kind == "supplier" and idx % 2 == 0:
                    labels.append("kpi-pay")
                labels = list(dict.fromkeys(labels))
            out.append(ChatRow(
                id=chat_id, account=acct_key, key=ckey, digits=num, name=name,
                category=category if acct.owner_kind == "member" else None,
                status=status, labels=tuple(labels), messages=tuple(msgs)))
    return tuple(out)


# ── The module interface ─────────────────────────────────────────────────

def _account_ids() -> list[str]:
    return [_sid("wa_account", a.key) for a in ACCOUNTS]


def reset(ctx: Any) -> None:
    """Delete the three seeded numbers, in the bound org only. Each child row goes by cascade."""
    ctx.conn.execute(
        "DELETE FROM wa_accounts WHERE id = ANY(%s::uuid[]) AND organization_id = %s",
        (_account_ids(), str(ctx.org_id)))


def seed(ctx: Any) -> None:
    reset(ctx)
    now = clock(ctx.today)
    accounts = build_accounts()
    chats = build_chats(now)
    conn = ctx.conn
    owner = _world().OWNER.email.lower()
    has_default = conn.execute(
        "SELECT EXISTS (SELECT 1 FROM wa_accounts WHERE user_id = %s AND is_default)",
        (owner,)).fetchone()[0]
    acct_by_key = {a.key: a for a in accounts}
    n_msgs = 0
    with conn.cursor() as cur:
        for a in accounts:
            cur.execute(
                "INSERT INTO wa_accounts (id, user_id, phone_number, phone_number_id, waba_id, "
                "display_name, credentials_encrypted, quality_rating, sync_status, "
                "initial_sync_done, last_synced_at, is_default, provider, owner_kind, "
                "created_at) VALUES (%s, %s, %s, %s, %s, %s, %s, 'GREEN', 'live', true, "
                "%s, %s, 'cloud_api', %s, %s)",
                (a.id, a.user_id, a.phone_number, a.phone_number_id, a.waba_id,
                 a.display_name, PLACEHOLDER, now,
                 a.owner_kind == "member" and not has_default, a.owner_kind,
                 now - timedelta(days=WINDOW_DAYS + 5)))
        member = acct_by_key["owner"]
        cur.executemany(
            "INSERT INTO wa_categories (id, account_id, name, icon, notify_policy, "
            "auto_reply_policy, draft_policy, escalate_after_mins, sort_order) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
            [(_sid("wa_category", c[0]), member.id, *c, (i + 1) * 10)
             for i, c in enumerate(CATEGORIES)])
        cur.executemany(
            "INSERT INTO wa_labels (id, account_id, wa_label_id, name, color, sync_state, "
            "list_type, sort_order) VALUES (%s, %s, %s, %s, %s, 'synced', 'CUSTOM', %s)",
            [(_sid("wa_label", lid), member.id, lid, name, color, (i + 1) * 10)
             for i, (lid, name, color) in enumerate(LABELS)])
        for chat in chats:
            acct = acct_by_key[chat.account]
            last = chat.messages[-1]
            last_in = max((m.at for m in chat.messages if m.direction == "in"), default=None)
            window = last_in + timedelta(hours=24) if last_in else now - timedelta(hours=1)
            cur.execute(
                "INSERT INTO wa_chats (id, account_id, wa_chat_id, kind, name, participants, "
                "category, service_window_expires_at, last_message_at, created_at) "
                "VALUES (%s, %s, %s, 'dm', %s, %s, %s, %s, %s, %s)",
                (chat.id, acct.id, chat.digits, chat.name,
                 json.dumps([{"wa_id": chat.digits, "name": chat.name}]), chat.category,
                 window, last.at, chat.messages[0].at))
            cur.execute(
                "INSERT INTO wa_contacts (id, account_id, phone_number, wa_id, display_name, "
                "category, category_source, in_address_book) "
                "VALUES (%s, %s, %s, %s, %s, %s, 'user', true)",
                (_sid("wa_contact", f"{chat.account}:{chat.key}"), acct.id, chat.digits,
                 chat.digits, chat.name, chat.category))
            sender_in = json.dumps({"wa_id": chat.digits, "name": chat.name})
            cur.executemany(
                "INSERT INTO wa_messages (id, account_id, chat_id, wa_message_id, direction, "
                "sender, kind, body_text, intent, send_regime, sent_at, synced_at, "
                "delivery_status, rules_processed_at, commitment_checked_at) "
                "VALUES (%s, %s, %s, %s, %s, %s, 'text', %s, %s, %s, %s, %s, %s, %s, %s)",
                [(m.id, acct.id, chat.id, m.wa_message_id, m.direction,
                  sender_in if m.direction == "in" else "{}", m.text, m.intent,
                  "session" if m.direction == "out" else None, m.at, m.at,
                  "read" if m.direction == "out" else None,
                  m.at + timedelta(minutes=1), m.at + timedelta(minutes=1))
                 for m in chat.messages])
            n_msgs += len(chat.messages)
            cur.executemany(
                "INSERT INTO wa_commitments (id, account_id, chat_id, message_id, direction, "
                "text, due_hint, status) VALUES (%s, %s, %s, %s, 'theirs', %s, %s, 'open')",
                [(_sid("wa_commitment", m.id), acct.id, chat.id, m.id, m.text,
                  "by friday" if "Friday" in m.text else
                  "by thursday" if "Thursday" in m.text else "this week")
                 for m in chat.messages if m.commit])
            if chat.status:
                cur.execute(
                    "INSERT INTO wa_chat_status (account_id, chat_id, status, last_message_id, "
                    "last_message_at, reason, classified_at) VALUES (%s, %s, %s, %s, %s, %s, %s)",
                    (acct.id, chat.id, chat.status, last.id, last.at,
                     STATUS_REASON[chat.status], last.at + timedelta(minutes=2)))
            cur.executemany(
                "INSERT INTO wa_chat_labels (account_id, wa_chat_id, wa_label_id) "
                "VALUES (%s, %s, %s)", [(acct.id, chat.digits, lid) for lid in chat.labels])
    print(f"  whatsapp: {len(accounts)} numbers, {len(chats)} chats, {n_msgs} messages")


def verify(ctx: Any) -> dict[str, int]:
    ids = _account_ids()
    q = ctx.conn.execute
    out = {}
    for table, col in (("wa_accounts", "id"), ("wa_categories", "account_id"),
                       ("wa_labels", "account_id"), ("wa_chats", "account_id"),
                       ("wa_contacts", "account_id"), ("wa_messages", "account_id"),
                       ("wa_chat_status", "account_id"), ("wa_commitments", "account_id"),
                       ("wa_chat_labels", "account_id")):
        out[table] = q(f"SELECT count(*) FROM {table} WHERE {col} = ANY(%s::uuid[])",
                       (ids,)).fetchone()[0]
    return out
