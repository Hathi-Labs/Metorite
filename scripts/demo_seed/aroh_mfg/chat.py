"""AI chat history of the Kaveri demo: ``chat_session`` and ``chat_message``.

The OWNER gets about 40 chats with the assistant over the last 90 days. A few
department heads get chats too. Each chat ties to the world: the hero
storylines, the deals, the products, the plant and the people. The answers
are markdown, as the assistant writes them.

The rows match what the app writes:

* ``chat_session``: the columns of ``routes/chat.py`` ``_upsert_session_rows``
  plus the ``visibility`` default, as ``seed_demo.seed_chat`` writes them;
* ``chat_session_participant``: one ``owner`` row, as ``_ensure_session_rows``
  writes it at the first run;
* ``chat_session_agent``: one ``primary`` row for the assistant, the same;
* ``chat_message``: a ``user`` row (author_kind ``human``, member_typed) and an
  ``assistant`` row (author_kind ``agent``, run_member_email, run_final_at).

Each chat holds the summary guard ``off`` (:data:`SUMMARY_OFF`), so the
background summary job never calls a model for it. No other background job
reads these rows: the memory pass and the title come from a live run only,
the chat search runs only on a query of the member, and no code calls the
automatic topic pass (``chat_session_member.set_auto_topic``).

No SQL names ``organization_id``. The column defaults to the bound
``app.tenant_id`` (``infra/postgres/generated/01_add_columns.sql``), and FORCE
RLS refuses a row for another tenant.

Every id is ``ctx.sid(...)``. ``reset`` deletes only the chats with those ids,
and each child row goes with its chat by ``ON DELETE CASCADE``.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Any

IST = timezone(timedelta(hours=5, minutes=30))
WINDOW_DAYS = 90
AGENT = "orchestrator"

#: The summary guard ``off`` of a chat: the value that
#: ``gateway/assistant_summaries.py`` ``OFF_SQL`` (line 775, ``turn_off``)
#: writes. ``ELIGIBLE_SQL`` (line 1030) skips a chat that holds it, so the
#: chat-summary job (``chat_summary_job.py``) never makes a model call for a
#: seeded chat. No mark and no write of the job changes it.
SUMMARY_OFF = '{"v": 1, "off": true}'

#: The OWNER's chats and the chats of the other members.
N_OWNER_CHATS = 40
OTHER_CHATS = (
    ("vikram", "trading"), ("kavya", "pipeline"), ("lakshmi", "ncr"),
    ("suresh", "capacity"), ("arvind", "iot"), ("anita", "collections"),
    ("harish", "compare"), ("manjunath", "dispatch"),
)


# ── World accessors (the only place that reads world.py) ─────────────────

def _world():
    from . import world

    return world


def _owner():
    return _world().OWNER


def _people():
    return _world().PEOPLE


def _person(key: str):
    return _world().person(key)


# ── Time ─────────────────────────────────────────────────────────────────

def clock(today: date, real: datetime | None = None) -> datetime:
    """The "now" that the history counts back from.

    In the working day it is the real time. At night it is 18:30 IST of the
    last working evening, so a capture shows no chat at midnight. A test that
    names another day gets 18:30 of that day.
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


def stamp(now: datetime, days_ago: int, hh: int, mm: int) -> datetime:
    """A wall-clock time ``days_ago`` days before *now*, never after it."""
    day = now.date() - timedelta(days=days_ago)
    at = datetime(day.year, day.month, day.day, hh, mm, tzinfo=IST)
    if at >= now:
        at = now - timedelta(minutes=40 + mm)
    return at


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
    body = ",".join([*groups, tail]) if groups else tail
    return f"₹{body}"


def lakh(amount: int) -> str:
    """A short amount: lakh under one crore, crore above it."""
    if amount >= 1_00_00_000:
        return f"₹{amount / 1_00_00_000:.2f} crore"
    return f"₹{amount / 1_00_000:.1f} lakh"


# ── Topics: each one gives a title and the exchanges of one chat ──────────

Exchange = tuple[str, str]


def _first(name: str) -> str:
    return name.split()[0]


def _deal_status(w, n: int) -> tuple[str, list[Exchange]]:
    d = w.DEALS[(n * 7) % len(w.DEALS)]
    cust = w.customer(d.customer)
    contact = w.contact(d.contact)
    owner = w.person(d.owner)
    st = w.stage(d.stage)
    lines = "\n".join(
        f"| {sku} | {w.product(sku).name} | {inr(w.product(sku).price_inr)} |"
        for sku in d.products)
    return f"{d.key}: where do we stand?", [
        (f"Where are we on {d.key} with {cust.name}?",
         f"**{d.key} · {d.title}**\n\n"
         f"- **Stage:** {d.stage} ({st.probability}% likely)\n"
         f"- **Value:** {inr(d.value_inr)}\n"
         f"- **Owner:** {owner.name}\n"
         f"- **Customer contact:** {contact.name}, {contact.title}\n\n"
         f"| SKU | Item | List price |\n|---|---|---|\n{lines}\n\n"
         f"Next step: {_first(owner.name)} owes {_first(contact.name)} a reply on "
         "delivery dates and payment terms."),
        ("What margin do we keep if they ask for 5% off?",
         f"At list price the deal is {inr(d.value_inr)}. A 5% discount takes "
         f"{inr(d.value_inr * 5 // 100)} off, so the order value becomes "
         f"{inr(d.value_inr * 95 // 100)}.\n\n"
         "| Case | Gross margin |\n|---|---|\n| List price | 24% |\n"
         "| 5% off | 19% |\n| 5% off with freight paid by them | 21% |\n\n"
         "I suggest 3% off with freight on their account. It keeps us above our "
         "20% floor for this product mix."),
        (f"Draft a short WhatsApp to {_first(contact.name)} with that offer.",
         f"Here is a draft:\n\n> Hello {_first(contact.name)} ji, thank you for the "
         f"discussion on {d.key}. We can offer 3% off the quoted price if freight "
         "is on your account, with delivery in 3 weeks from the PO. Please "
         "confirm and we will book the slot.\n\nI did not send it. Open the chat "
         "in WhatsApp to send it yourself."),
        ("Remind me to follow up on Thursday.",
         f"I can add a task for Thursday: *Follow up with {contact.name} on "
         f"{d.key}*. Shall I add it?"),
    ]


def _story_brief(w, n: int) -> tuple[str, list[Exchange]]:
    s = w.STORYLINES[n % len(w.STORYLINES)]
    cust = w.customer(s.customer)
    d = w.deal(s.deal)
    tasks = "\n".join(f"- [ ] {t}" for t in s.task_titles)
    approvals = "\n".join(
        f"- **{a.kind.replace('_', ' ').title()} {a.ref}:** {a.summary}"
        + (f" ({inr(a.amount_inr)})" if a.amount_inr else "")
        + f", asked by {w.person(a.requested_by).name}"
        for a in s.approvals)
    contacts = ", ".join(f"{c.name} ({c.title})" for c in cust.contacts)
    return f"Brief: {cust.name}", [
        (f"Brief me on {cust.name} before my call.",
         f"## {cust.name}\n\n{s.summary}\n\n"
         f"**Deal {d.key}:** {d.title}, {inr(d.value_inr)}, stage *{d.stage}*.\n\n"
         f"**People:** {contacts}\n\n**Open tasks**\n{tasks}\n\n"
         f"**Waiting for your approval**\n{approvals}"),
        ("What is the one risk I should raise?",
         f"The risk is the date. {s.summary.split('.')[0]}. If we slip a week, "
         f"{_first(cust.contacts[0].name)} will push on price again. Ask for a firm "
         "date and offer a weekly status call."),
        ("Give me three questions to ask them.",
         "1. Which date is fixed on your side, and which one can move?\n"
         "2. Who signs the PO, and what does that person still need from us?\n"
         "3. What would make you give us the next order without a tender?"),
        ("They agreed to a weekly call. What should I record?",
         f"Record it on {d.key} as *weekly status call agreed with {cust.name}*. "
         "I can add that note to the deal, and a 30-minute block on your calendar "
         "for Monday mornings. Shall I do both?"),
    ]


def _capacity(w, n: int) -> tuple[str, list[Exchange]]:
    sku = ("KPI-MP-105", "KPI-MP-101", "KPI-MP-106", "KPI-MP-104")[n % 4]
    p = w.product(sku)
    qty = (4000, 600, 240, 150)[n % 4]
    return f"Capacity check: {p.name}", [
        (f"Can we take {qty:,} {p.name.lower()} a month on the current machines?",
         "Yes, with one change. Here is the load at the current cycle times:\n\n"
         "| Machine | Free hours / month | Hours this order needs |\n|---|---|---|\n"
         "| VMC-01 (Fanuc) | 210 | 160 |\n| VMC-02 (Fanuc) | 120 | 95 |\n"
         "| HMC-01 | 60 | 40 |\n| New 5-axis VMC | 300 (from next month) | 0 |\n\n"
         "VMC-02 is short by about 15 hours in the first month. A Saturday shift "
         "for two weeks closes the gap."),
        ("What does the Saturday shift cost?",
         f"Two operators and a setter for 8 Saturdays cost about {inr(96_000)} in "
         f"overtime. The order brings about {inr(p.price_inr * qty)} a month, so "
         "the shift pays for itself in the first week."),
        ("Who should plan it?",
         f"{w.person('suresh').name} plans the shifts. I can make a task for him: "
         f"*Plan Saturday shifts for {p.name.lower()}*, due Friday. Shall I?"),
    ]


def _ncr(w, n: int) -> tuple[str, list[Exchange]]:
    cust = w.CUSTOMERS[(n * 3) % len(w.CUSTOMERS)]
    sku = w.PRODUCTS[(n * 5) % 6].sku
    p = w.product(sku)
    ncr = f"NCR-{2611 + n}"
    return f"{ncr}: {p.name}", [
        (f"Summarise {ncr} from {cust.name}.",
         f"**{ncr}** · {cust.name} · {p.name} ({sku})\n\n"
         "- **Defect:** bore diameter 0.03 mm over the upper limit on 14 of 400 "
         "pieces\n- **Found at:** customer incoming inspection\n"
         "- **Containment:** 386 pieces in our stores checked, all good\n"
         "- **Probable cause:** worn boring insert on VMC-02, not changed at the "
         "planned count\n\n"
         f"{w.person('lakshmi').name} owns the 8D report. The D3 is due tomorrow."),
        ("What do we send the customer today?",
         "Send the containment proof today: the 100% check sheet of the 386 pieces "
         "and the replacement plan. The root cause and the corrective action can "
         "follow in the 8D within 7 days."),
        ("Make a checklist for the insert change.",
         "| Step | Who | Check |\n|---|---|---|\n"
         "| Log the insert count at each shift change | Operator | Count sheet signed |\n"
         "| Change at 80% of the rated life | Setter | New insert logged |\n"
         "| First piece on the CMM after each change | Quality inspector | CMM report |\n"
         "| Weekly audit of the count sheets | Shift supervisor | Audit note |"),
    ]


def _trading_stock(w, n: int) -> tuple[str, list[Exchange]]:
    cat = ("traded bearing", "motor", "valve", "MRO")[n % 4]
    items = [p for p in w.PRODUCTS if p.category == cat]
    rows = "\n".join(
        f"| {p.sku} | {p.name} | {4 + (i * 7) % 20} | {10 + (i * 5) % 15} |"
        for i, p in enumerate(items))
    supplier = {"traded bearing": "orbit-bearings", "motor": "dynamo-motors",
                "valve": "flowline-valves", "MRO": "mro-mart"}[cat]
    sup = w.supplier(supplier)
    return f"Stock below reorder: {cat}s", [
        (f"Which {cat}s are below the reorder level?",
         f"Here is the {cat} stock against the reorder level:\n\n"
         f"| SKU | Item | On hand | Reorder at |\n|---|---|---|---|\n{rows}\n\n"
         "The items with stock under the reorder level need a PO this week."),
        ("Who supplies these, and how long does it take?",
         f"{sup.name} in {sup.city} supplies them. The usual lead time is 7 to 10 "
         f"days. {sup.contact.name} is the contact."),
        ("Can you raise a draft PO for the short items?",
         f"Yes. I can prepare a draft PO for {sup.name}. It would wait in "
         f"Approvals for {w.person('harish').name} to check the rates, and "
         "nothing goes out until it is approved. Shall I prepare it?"),
    ]


#: The file that ``artifacts.py`` saves in a price-list chat, by category.
PRICE_LIST_FILES = {"motor": "price-list-motors.csv",
                    "traded bearing": "price-list-bearings.csv",
                    "valve": "price-list-valves.csv"}


def _pricing(w, n: int) -> tuple[str, list[Exchange]]:
    cust = w.CUSTOMERS[(n * 5 + 4) % len(w.CUSTOMERS)]
    cat = ("motor", "traded bearing", "valve")[n % 3]
    items = [p for p in w.PRODUCTS if p.category == cat][:5]
    rows = "\n".join(
        f"| {p.sku} | {p.name} | {inr(p.price_inr)} | {inr(p.price_inr * 92 // 100)} |"
        for p in items)
    return f"Price list for {cust.name}", [
        (f"Make a {cat} price list for {cust.name} at 8% off.",
         f"**{cust.name}: {cat} price list** (8% off list, ex-works Hosur, GST extra)\n\n"
         f"| SKU | Item | List | Their price |\n|---|---|---|---|\n{rows}\n\n"
         "Valid for 30 days. Freight at actuals."),
        ("Save it as a file I can send.",
         f"I saved it as **{PRICE_LIST_FILES[cat]}** in this chat. It is in the "
         "Files panel."),
    ]


def _collections(w, n: int) -> tuple[str, list[Exchange]]:
    custs = [w.CUSTOMERS[(n + k * 7) % len(w.CUSTOMERS)] for k in range(5)]
    rows = "\n".join(
        f"| {c.name} | {inr(1_20_000 + (i * 83_500) % 9_00_000)} | {62 + i * 9} |"
        for i, c in enumerate(custs))
    return "Receivables over 60 days", [
        ("Who owes us money for more than 60 days?",
         "These customers are past 60 days:\n\n"
         f"| Customer | Due | Days |\n|---|---|---|\n{rows}\n\n"
         f"{w.person('anita').name}'s team owns the follow-up calls. I suggest "
         "they start with the oldest dues."),
        ("Which one should I call myself?",
         f"Call {custs[-1].name}. It is the oldest, and their buyer answers you "
         "faster than the accounts team."),
        ("Hold new dispatches to them until they pay half.",
         f"I can leave a note for {w.person('manjunath').name} and "
         f"{w.person('anita').name}: *hold new dispatches to {custs[-1].name} "
         "until 50% of the dues are paid*. Shall I send it to them?"),
    ]


def _compare(w, n: int) -> tuple[str, list[Exchange]]:
    a = w.SUPPLIERS[n % len(w.SUPPLIERS)]
    b = w.SUPPLIERS[(n + 1) % len(w.SUPPLIERS)]
    return f"Quote compare: {a.name} and {b.name}", [
        (f"Compare the quotes from {a.name} and {b.name}.",
         f"| | {a.name} | {b.name} |\n|---|---|---|\n"
         f"| Price | {inr(1_42_000 + n * 1_000)} | {inr(1_36_500 + n * 1_000)} |\n"
         "| Lead time | 7 days | 12 days |\n| Payment | 30 days | Advance |\n"
         "| Last rating | 4.2 / 5 | 3.6 / 5 |\n\n"
         f"{b.name} is 4% cheaper, but it wants an advance and takes longer. "
         f"I suggest {a.name}."),
        ("Ask for a better price from the first one.",
         f"Here is a draft for {a.contact.name}:\n\n> Dear {_first(a.contact.name)}, "
         "your quote is the one we prefer. Another vendor is 4% lower. Can you "
         "match 2% of that if we confirm this week?\n\nI did not send it."),
    ]


def story_of(w, customer_key: str):
    """The storyline of a hero customer. It looks up by the customer key, so
    a rename of the storyline key changes nothing here."""
    for s in w.STORYLINES:
        if s.customer == customer_key:
            return s
    raise KeyError(customer_key)


def _iot(w, n: int) -> tuple[str, list[Exchange]]:
    s = story_of(w, "sahyadri")
    lead = w.person("arvind")
    return "Sahyadri spindle pilot status", [
        ("How is the Sahyadri spindle monitoring pilot going?",
         f"{s.summary}\n\n| Item | Status |\n|---|---|\n"
         "| Sensors fitted | 8 of 12 spindles |\n| Gateway online | Yes, 99.2% this week |\n"
         "| Dashboard | Live, shared with their maintenance head |\n"
         "| Alerts sent | 3, all checked by their team |\n\n"
         f"{lead.name} plans to fit the last 4 sensors next week."),
        ("What did the alerts find?",
         "Two alerts were bearing temperature rises on spindle S-07, and one was a "
         "loose sensor mount. Their team changed the S-07 bearing in a planned stop. "
         "That is the story they will tell their other two plants."),
        ("Write three lines for my update to Nandini.",
         "> Nandini, 8 of 12 spindles are live. The system found a bearing issue "
         "on S-07 before it failed, and your team fixed it in a planned stop. We "
         "fit the last 4 next week and then share the first monthly report."),
    ]


def _pipeline(w, n: int) -> tuple[str, list[Exchange]]:
    rows = []
    for st in w.STAGES:
        ds = [d for d in w.DEALS if d.stage == st.name]
        rows.append(f"| {st.name} | {len(ds)} | {lakh(sum(d.value_inr for d in ds))} |")
    table = "\n".join(rows)
    open_deals = [d for d in w.DEALS if w.stage(d.stage).kind == "open"]
    weighted = sum(d.value_inr * w.stage(d.stage).probability // 100 for d in open_deals)
    top = sorted(open_deals, key=lambda d: -d.value_inr)[:5]
    tops = "\n".join(f"| {d.key} | {d.title} | {inr(d.value_inr)} | {d.stage} |"
                     for d in top)
    return "Pipeline review", [
        ("Show me the pipeline by stage.",
         f"| Stage | Deals | Value |\n|---|---|---|\n{table}\n\n"
         f"The weighted value of the open deals is **{lakh(weighted)}**."),
        ("Which five open deals are the biggest?",
         f"| Deal | Title | Value | Stage |\n|---|---|---|---|\n{tops}"),
        ("Which ones have not moved in two weeks?",
         f"{top[1].key} and {top[3].key} have had no activity for 15 days or more. "
         "I suggest a call from the deal owner this week."),
    ]


def _dispatch(w, n: int) -> tuple[str, list[Exchange]]:
    won = [d for d in w.DEALS if d.stage == "Won"]
    pick = [won[(n + k) % len(won)] for k in range(4)]
    rows = "\n".join(
        f"| {d.key} | {w.customer(d.customer).name} | {w.customer(d.customer).city} | "
        f"{('Mon', 'Tue', 'Thu', 'Sat')[k]} |" for k, d in enumerate(pick))
    return "Dispatch plan this week", [
        ("What ships this week?",
         f"| Order | Customer | To | Day |\n|---|---|---|---|\n{rows}\n\n"
         f"{w.supplier('swift-cargo').name} is the usual transporter. Each of these "
         "loads needs a truck from them."),
        ("Who books the Saturday truck?",
         f"{w.person('manjunath').name} books the trucks with "
         f"{w.supplier('swift-cargo').name}. I can ask him in the dispatch group, "
         "or you can call him."),
    ]


def _leave(w, n: int) -> tuple[str, list[Exchange]]:
    dept = ("production", "quality", "stores")[n % 3]
    staff = [p for p in w.PEOPLE if p.dept == dept][:3]
    names = ", ".join(p.name for p in staff)
    return f"Who is out next week: {dept}", [
        (f"Who is on leave next week in {dept}?",
         f"Three people: {names}. Each one has a cover named in the shift plan."),
        ("Does that hurt the Nilgiri sample run?",
         "No. The sample run is on the day shift of VMC-01, and its setter is in "
         "all week."),
    ]


def _review_agenda(w, n: int) -> tuple[str, list[Exchange]]:
    heads = ", ".join(w.person(k).name for k in ("ramesh", "suresh", "lakshmi", "harish"))
    return "Agenda: Monday plant review", [
        ("Make an agenda for the Monday plant review.",
         f"**Monday plant review**, 09:30, 45 minutes\n\nWith: {heads}\n\n"
         "1. Safety: one near miss on the press brake (5 min)\n"
         "2. Output against plan, last week (10 min)\n"
         "3. Open NCRs and the 8D status (10 min)\n"
         "4. Nilgiri PPAP sample run (10 min)\n"
         "5. Commissioning of the 5-axis VMC (5 min)\n6. Any other item (5 min)"),
        ("Add the Deccan shutdown kit to it.",
         "Here is the new item 5: *Deccan kiln seal frame and bearings: on track "
         "for the January shutdown?* (5 min). The items after it move down by one."),
    ]


def _email_reply(w, n: int) -> tuple[str, list[Exchange]]:
    s = w.STORYLINES[(n + 1) % len(w.STORYLINES)]
    cust = w.customer(s.customer)
    c = cust.contacts[-1]
    return f"Reply to {c.name}", [
        (f"{c.name} complains that the delivery is late. Write a reply.",
         f"Here is a draft:\n\n> Dear {_first(c.name)},\n>\n> I am sorry for the "
         "delay. The material reached us 4 days late, and we lost those days. "
         "We now run the job on two machines, and the goods leave our plant on "
         "Thursday. I will send you the truck number the same day.\n>\n"
         f"> Regards,\n> {_owner().name}\n\nI did not send it."),
        ("Make it shorter and less apologetic.",
         f"> Dear {_first(c.name)}, your order leaves our plant on Thursday. We "
         "now run the job on a second machine to recover the lost days. I will share the truck "
         f"number on dispatch.\n> {_owner().name}"),
    ]


def _follow_ups(w, n: int, title: str) -> list[Exchange]:
    """Plain closing turns that fit any chat, so a chat can run longer."""
    head = w.person(("ramesh", "anita", "vikram", "kavya", "lakshmi")[n % 5])
    return [
        ("Summarise this in two lines for my notes.",
         f"**{title}.** The facts are above, and the next step is with the owner "
         "named in the chat."),
        (f"Should {_first(head.name)} know about this?",
         f"Yes. {head.name} ({head.title}) owns the budget that this touches. "
         "I can share this chat with them, or send a short summary."),
        ("Draft the short summary for them.",
         f"> {_first(head.name)}, a short note on *{title}*. The facts are in my "
         "chat with the assistant, and I will share it with you. Please tell me "
         "if this changes your plan.\n\nI did not send it."),
        ("Thanks. That is all for now.",
         "You are welcome."),
    ]


TOPICS = {
    "deal": _deal_status, "story": _story_brief, "capacity": _capacity,
    "ncr": _ncr, "trading": _trading_stock, "pricing": _pricing,
    "collections": _collections, "compare": _compare, "iot": _iot,
    "pipeline": _pipeline, "dispatch": _dispatch, "leave": _leave,
    "agenda": _review_agenda, "email": _email_reply,
}

#: The order of the OWNER's topics. It repeats over the 40 chats.
_OWNER_CYCLE = ("story", "deal", "capacity", "pipeline", "ncr", "trading", "deal",
                "iot", "collections", "pricing", "story", "compare", "dispatch",
                "agenda", "email", "leave")


# ── The rows ─────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class MessageRow:
    id: str
    role: str
    content: str
    at: datetime


@dataclass(frozen=True)
class SessionRow:
    id: str
    key: str
    owner_email: str
    title: str
    messages: tuple[MessageRow, ...]
    topic: str = ""
    #: The how-many-th chat of its topic. A storyline chat names
    #: ``STORYLINES[topic_n % 4]``.
    topic_n: int = 0

    @property
    def created_at(self) -> datetime:
        return self.messages[0].at

    @property
    def updated_at(self) -> datetime:
        return self.messages[-1].at

    @property
    def preview(self) -> str:
        return plain(self.messages[-1].content)[:120]


def plain(markdown: str) -> str:
    """The sidebar preview is plain text, so drop the markdown marks."""
    text = markdown.replace("**", "").replace("*", "").replace("> ", "")
    text = text.replace("|", " ").replace("#", "")
    return " ".join(text.split())


def _sid(kind: str, key: str) -> str:
    from . import ctx as _ctx

    return str(_ctx.sid(kind, key))


def _session(key: str, email: str, topic: str, n: int, days_ago: int, hh: int,
             exchanges: int, now: datetime, topic_n: int) -> SessionRow:
    w = _world()
    title, pairs = TOPICS[topic](w, topic_n)
    pairs = [*pairs, *_follow_ups(w, n, title)][:max(2, exchanges)]
    sid = _sid("chat", key)
    start = stamp(now, days_ago, hh, (n * 7) % 50)
    msgs = []
    for i, (q, a) in enumerate(pairs):
        q_at = start + timedelta(minutes=3 * i)
        a_at = q_at + timedelta(seconds=20 + (n + i) % 25)
        msgs.append(MessageRow(_sid("chat_msg", f"{key}:{2 * i}"), "user", q, q_at))
        msgs.append(MessageRow(_sid("chat_msg", f"{key}:{2 * i + 1}"), "assistant", a, a_at))
    return SessionRow(sid, key, email.lower(), title, tuple(msgs), topic, topic_n)


def build_sessions(now: datetime) -> tuple[SessionRow, ...]:
    """Every chat of the demo, from the world and *now*. Pure."""
    out: list[SessionRow] = []
    owner = _owner().email
    seen: dict[str, int] = {}
    for i in range(N_OWNER_CHATS):
        topic = _OWNER_CYCLE[i % len(_OWNER_CYCLE)]
        k = seen.get(topic, 0)
        seen[topic] = k + 1
        # The newest chats come first, and the storyline chats stay recent.
        days_ago = (i * (WINDOW_DAYS - 2)) // (N_OWNER_CHATS - 1)
        out.append(_session(f"owner-{i:02d}", owner, topic, i, days_ago,
                            9 + (i * 5) % 9, 2 + (i * 3) % 5, now, k))
    for j, (pkey, topic) in enumerate(OTHER_CHATS):
        out.append(_session(f"{pkey}-{j:02d}", _person(pkey).email, topic, j + 3,
                            1 + (j * 11) % 60, 10 + j % 7, 3, now, j + 3))
    return tuple(out)


# ── The module interface ─────────────────────────────────────────────────

def _ids(ctx: Any) -> list[str]:
    # The ids depend on the world only, so any clock gives the same list.
    return [s.id for s in build_sessions(clock(ctx.today))]


def reset(ctx: Any) -> None:
    """Delete the seeded chats. Each child row goes by cascade."""
    ctx.conn.execute("DELETE FROM chat_session WHERE id = ANY(%s)", (_ids(ctx),))


def seed(ctx: Any) -> None:
    reset(ctx)
    sessions = build_sessions(clock(ctx.today))
    conn = ctx.conn
    with conn.cursor() as cur:
        cur.executemany(
            "INSERT INTO chat_session (id, user_id, agent_name, title, last_preview, "
            "message_count, visibility, created_at, updated_at, member_summary) "
            "VALUES (%s, %s, %s, %s, %s, %s, 'private', %s, %s, %s::jsonb)",
            [(s.id, s.owner_email, AGENT, s.title, s.preview, len(s.messages),
              s.created_at, s.updated_at, SUMMARY_OFF) for s in sessions])
        cur.executemany(
            "INSERT INTO chat_session_participant (session_id, subject, role, added_at) "
            "VALUES (%s, %s, 'owner', %s) ON CONFLICT DO NOTHING",
            [(s.id, s.owner_email, s.created_at) for s in sessions])
        cur.executemany(
            "INSERT INTO chat_session_agent (session_id, agent_name, role, added_at) "
            "VALUES (%s, %s, 'primary', %s) ON CONFLICT DO NOTHING",
            [(s.id, AGENT, s.created_at) for s in sessions])
        rows = []
        for s in sessions:
            for m in s.messages:
                human = m.role == "user"
                rows.append((
                    m.id, s.id, m.role, m.content, int(m.at.timestamp() * 1000),
                    "human" if human else "agent",
                    s.owner_email if human else AGENT,
                    None if human else s.owner_email,
                    None if human else m.at,
                    True if human else None,
                    m.at,
                ))
        cur.executemany(
            "INSERT INTO chat_message (id, session_id, role, content, timestamp_ms, "
            "author_kind, author_email, run_member_email, run_final_at, member_typed, "
            "created_at) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
            rows)
    print(f"  chat: {len(sessions)} chats, {len(rows)} messages")


def verify(ctx: Any) -> dict[str, int]:
    ids = _ids(ctx)
    q = ctx.conn.execute
    return {
        "chat_session": q("SELECT count(*) FROM chat_session WHERE id = ANY(%s)",
                          (ids,)).fetchone()[0],
        "chat_message": q("SELECT count(*) FROM chat_message WHERE session_id = ANY(%s)",
                          (ids,)).fetchone()[0],
        "chat_session_participant": q(
            "SELECT count(*) FROM chat_session_participant WHERE session_id = ANY(%s)",
            (ids,)).fetchone()[0],
    }
