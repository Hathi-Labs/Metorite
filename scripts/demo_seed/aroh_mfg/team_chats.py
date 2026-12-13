"""Team chats of the Kaveri demo: the WhatsApp groups of the company.

A team chat in the app is a WhatsApp group that an admin imports from an
export file (``project-docs/specs/team_chats.md``). So each group here is the
row that an import writes:

* ``team_channels``: kind ``whatsapp_group`` and an ``import:<id>`` provider
  id, as ``gateway/team_channels/store.py`` ``create_channel`` writes it;
* ``team_channel_messages``: source ``export``, a ``wa1:`` key, the sender
  name and the digits of the phone, as ``ingest.py`` ``_INSERT_SQL`` writes it;
* ``team_channel_imports``: one record of the import, as ``record_import``;
* ``team_channel_readers``: the members who may read the group, from the
  bound org's ``app_user`` rows, as ``store._ADD_READERS_SQL``.

The app keeps no read cursor for a team chat, so no group shows "unread".
The readers are the people the admin named, never a cursor.

**No model call, no send.** An imported group has no provider id that a
sender can reach. The insight job reads only the messages after
``insight_seq``, and the seed moves that cursor to the newest message. So the
job finds no new message and makes no model call
(``team_channels/insight_batch.py`` ``_WAITING_SQL``).

Every id is ``ctx.sid(...)``. ``reset`` deletes only the groups with those
ids. The messages, the imports and the readers go by ``ON DELETE CASCADE``.
"""

from __future__ import annotations

import hashlib
import random
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Any

IST = timezone(timedelta(hours=5, minutes=30))
WINDOW_DAYS = 90
TZ = "Asia/Kolkata"
KEEP_DAYS = 365
IMPORT_PREFIX = "import:"
#: The bound org, the same expression as ``team_channels/store.py`` _BOUND_ORG.
_BOUND_ORG = "CAST(NULLIF(current_setting('app.tenant_id', true), '') AS uuid)"


# ── World accessors (the only place that reads world.py) ─────────────────

def _world():
    from . import world

    return world


def _sid(kind: str, key: str) -> str:
    from . import ctx as _ctx

    return str(_ctx.sid(kind, key))


def clock(today: date, real: datetime | None = None) -> datetime:
    """The "now" that the history counts back from (see ``chat.clock``)."""
    from .chat import clock as _clock

    return _clock(today, real)


def digits(phone: str) -> str:
    """The digits of a phone, as the store keeps them: ``919800000012``."""
    return "".join(c for c in phone if c.isdigit())


# ── The groups ───────────────────────────────────────────────────────────

@dataclass(frozen=True)
class GroupSpec:
    key: str
    title: str
    depts: tuple[str, ...]
    extra: tuple[str, ...]  # person keys, "owner" included when wanted
    per_day: tuple[int, int]  # conversations on a working day, low and high
    convs: tuple[tuple[str, ...], ...]  # each a conversation of templates
    days: int = WINDOW_DAYS  # how far back the group goes


_PLANT = (
    ("Good morning team. Day shift plan: {mc} on {prod}, {qty} pcs target.",
     "Noted. Setter is on {mc} from 8:30.",
     "Tool crib, please keep two spare inserts ready."),
    ("{mc} stopped at 10:40. Spindle alarm 1001.",
     "Coming. @{name} please check the coolant level.",
     "Coolant was low. Topped up, machine running again at 11:05."),
    ("First piece of {prod} OK on CMM. Releasing the batch.",
     "Good. Log the report in the job card."),
    ("Night shift output: {qty} pcs of {prod}. 3 rejects, all for burr.",
     "Deburring station, please check the brush.",
     "Brush changed."),
    ("Power cut 14:10 to 14:35. All machines restarted, no damage.",),
    ("Who has the fixture for {prod}?",
     "It is on the rack near {mc}.",
     "Got it, thanks."),
    ("Reminder: 5S audit tomorrow 9:00. Clean your stations before you leave.",
     "Ok sir."),
    ("Material for {cust} job reached the shop floor. Cutting starts after lunch.",
     "Please mark the heat number on each bar."),
    ("{mc} cycle time is 4 min 10 s. Program change saved 25 s per piece.",
     "Great work @{name}.",
     "Thank you sir."),
    ("Overtime list for Saturday: 2 operators, 1 setter. Names by 4 pm please.",
     "I can come.", "Me too."),
)

_QUALITY = (
    ("{ncr} raised: {prod}, bore 0.03 over the limit on 14 pcs. Batch on hold.",
     "Which machine?",
     "{mc}. Insert was due for change at 400, changed at 460.",
     "Start the 8D today. @{name} please own containment."),
    ("CMM is booked 2 to 4 pm for the {cust} PPAP samples.",
     "Ok. We will keep the samples ready by 1:30."),
    ("Incoming inspection: {sup} bars, hardness OK, 2 bars with a surface crack. Rejected.",
     "Inform purchase. They must replace them this week.",
     "Done, mail sent to {sup}."),
    ("Customer complaint from {cust}: wrong marking on 3 boxes.",
     "Pictures please.",
     "Sent. Packing put the old label roll."),
    ("Calibration due this week: 4 micrometers, 1 height gauge.",
     "Send them to the lab on Thursday."),
    ("{ncr} closed. Corrective action verified on 3 batches.",
     "Good. Update the NCR log."),
    ("Audit reminder: ISO surveillance audit next month. Each dept, check your records.",
     "Production records are up to date.",
     "Stores will finish by Friday."),
)

_DISPATCH = (
    ("Today's dispatch: {cust}, {city}. {qty} pcs of {prod}. Truck at 4 pm.",
     "E-way bill done.",
     "Packing list printed."),
    ("Truck from {sup} delayed. New time 6 pm.",
     "Customer informed?",
     "Yes, called the buyer."),
    ("LR copy for {cust} shipment uploaded.",),
    ("Need 2 extra pallets for the {cust} load.",
     "Ok, sending from stores."),
    ("Delivered: {cust} confirmed receipt of {qty} pcs.",
     "Great. Share the POD with accounts."),
    ("Stock check: {prod} only {qty} pcs left in finished goods.",
     "Plan says 2 more batches this week.",
     "Ok, holding the {cust} order till Thursday."),
    ("Courier for {cust} samples booked. AWB shared in the mail.",),
)

_TRADING = (
    ("Enquiry from {cust}: {qty} nos {prod}. Rate please.",
     "Our price {rate} per piece, ex-stock.",
     "Sending the quote now."),
    ("{sup} price increase from 1st: 4% on bearings.",
     "Update the price list before the end of the week.",
     "Ok."),
    ("PO received from {cust}: {prod}, {qty} nos. Dispatch by Friday.",
     "Stock is there. Billing today."),
    ("Who has the {prod} stock at Bengaluru godown?",
     "{qty} nos as of this morning.",
     "Block 20 for {cust}."),
    ("{cust} wants 60 days credit. Present terms 30 days.",
     "Ask finance. @{name}",
     "Not more than 45 days for them."),
    ("Monthly target status: 72% done, 9 working days left.",
     "Motors are slow this month. Push the VFD offers.",
     "Will do."),
    ("Aged stock list shared: {prod}, {qty} nos older than 180 days.",
     "Offer 10% off to the distributors.",),
)

_SALES = (
    ("{deal} update: {cust} wants a revised quote by Monday.",
     "I will send it tomorrow.",
     "Keep the margin above 20%."),
    ("Visit plan this week: {cust} on Tuesday, {cust2} on Thursday.",
     "Take the new catalogue.",),
    ("Lost {deal} on price. {cust} went with a local vendor.",
     "Ask them for feedback on our quote.",
     "Will do."),
    ("{deal} moved to negotiation. Value {value}.",
     "Good. Who is the decision maker?",
     "Their plant head."),
    ("Expo next month at {city}. Who can man the stall?",
     "I can go for 2 days.", "Me for the other 2."),
    ("Pipeline review on Friday 4 pm. Update the CRM before that please.",
     "Ok.", "Done from my side."),
)

_PROCUREMENT = (
    ("PO-{po} released to {sup} for {prod}.",
     "Delivery date?",
     "Next Wednesday."),
    ("{sup} wants advance payment for this order.",
     "No. Our terms are 30 days. Offer 15 days at most.",),
    ("Steel price from {sup} went up 3% this week.",
     "Hold the order for 2 days, check one more vendor.",
     "Ok."),
    ("GRN done for PO-{po}. 2 items short.",
     "Inform the vendor and keep the balance open.",),
    ("Vendor rating for the quarter is due. Please send your scores.",
     "Sent.", "Will send by tomorrow."),
)

_IOT = (
    ("Firmware v1.{n} flashed on the test gateway. MQTT stable for 12 hours.",
     "Nice. Push to the pilot units next week.",),
    ("Dashboard: the spindle temperature graph lags by 2 min.",
     "Kafka consumer is slow. I will add one more partition.",
     "Fixed, lag is under 10 s now."),
    ("PR for the vibration alert rules is up. Please review.",
     "Reviewed, 2 comments.", "Fixed and merged."),
    ("Sensor batch from {sup}: 40 pcs received, 2 dead on arrival.",
     "Raise an RMA."),
    ("Standup notes: gateway OTA done, alert email template pending, demo on Friday.",),
    ("Battery life test: 41 days on the edge node so far.",
     "Target is 60. Let it run."),
)

_FINANCE = (
    ("Collections today: {cust} paid {value}.",
     "Good. Update the ledger."),
    ("GST return for the month filed.",),
    ("{cust} payment overdue 74 days. Calling them today.",
     "Hold new dispatch till we get half.",
     "Noted."),
    ("Salary processing on 28th. HR please send attendance by 25th.",
     "Will do."),
    ("Bank limit utilisation at 68%.",),
)

_HR = (
    ("Holiday notice: plant closed on the coming festival day. Maintenance team on duty.",),
    ("Welcome {name2} who joins us this week. Please make them feel at home.",
     "Welcome!", "Welcome to the team."),
    ("Safety training on Saturday 10 am for all shop floor staff. Attendance is compulsory.",),
    ("Canteen menu changed from Monday. Feedback to HR please.",),
    ("Annual health check-up camp next Wednesday at the plant.",),
)

_MAINT = (
    ("{mc} preventive maintenance today 2 to 5 pm.",
     "Ok, moving the job to the other machine."),
    ("Hydraulic leak on the press brake. Machine stopped.",
     "Coming with the seal kit.",
     "Fixed. Running again."),
    ("Compressor B running hot. Check the oil level.",
     "Oil topped up, filter is due next week."),
    ("Spare spindle bearing order needed for {mc}.",
     "Ask purchase, part no in the machine file.",),
    ("Breakdown log for the week: 3 stops, total 4.5 hours.",
     "{mc} had 2 of them. Plan a full check on Sunday."),
)

_LEADERSHIP = (
    ("Monthly numbers: plant output at 94% of plan, trading at 78% of target.",
     "Trading will close the gap in the last 2 weeks.",
     "Let us review on Monday."),
    ("Cash position is fine. 2 big receivables due this week.",),
    ("Board meeting on the 20th. Each head, send 3 slides by the 17th.",
     "Ok.", "Will do."),
    ("New VMC arrives on Thursday. Foundation is ready.",
     "Good. Plan the trial runs with {cust} parts."),
    ("Hiring status: 2 CNC operators joined, 1 quality engineer offer pending.",),
)

_WAR_ROOM = (
    ("PPAP status: dimensional report done, material cert pending from {sup}.",
     "Chase them today please.",
     "Called, they send it tomorrow."),
    ("50-piece sample run done on VMC-01. All dimensions OK.",
     "Great. Pack 10 for Nilgiri with the CMM reports."),
    ("Nilgiri asks for a capacity proof for 4,000 a month.",
     "Run-at-rate on Saturday, 8 hours.",
     "Ok, I will plan it."),
    ("Price push: Nilgiri wants 6% off. We can give 3% max.",
     "Agreed. I will tell Raghav on the call."),
)

GROUPS: tuple[GroupSpec, ...] = (
    GroupSpec("plant-floor", "Plant Floor Hosur", ("production",), ("ramesh", "owner"),
              (1, 3), _PLANT),
    GroupSpec("quality", "Quality & NCRs", ("quality",),
              ("suresh", "ganesh", "farhan", "ramesh", "owner"), (0, 2), _QUALITY),
    GroupSpec("dispatch", "Dispatch & Logistics", ("stores",),
              ("vikram", "kavya", "suresh", "anita"), (1, 2), _DISPATCH),
    GroupSpec("trading-desk", "Trading Desk Bengaluru", ("sales_trading",),
              ("harish", "anita", "manjunath"), (1, 2), _TRADING),
    GroupSpec("sales", "Sales Huddle", ("sales_trading", "sales_projects"),
              ("owner",), (0, 2), _SALES),
    GroupSpec("procurement", "Purchase & Vendors", ("procurement",),
              ("manjunath", "suresh", "anita"), (0, 2), _PROCUREMENT),
    GroupSpec("iot-dev", "IoT Dev Team", ("software",), ("kavya",), (0, 2), _IOT),
    GroupSpec("finance", "Finance & Collections", ("finance",),
              ("vikram", "kavya", "owner"), (0, 1), _FINANCE),
    GroupSpec("hr", "Kaveri Announcements",
              ("leadership", "sales_trading", "sales_projects", "production",
               "quality", "procurement", "stores", "finance", "hr", "software"),
              ("owner",), (0, 1), _HR),
    GroupSpec("maintenance", "Maintenance Crew", (),
              ("suresh", "ganesh", "farhan", "prakash", "meena"), (0, 2), _MAINT),
    GroupSpec("leadership", "Leadership Team", (),
              ("owner", "ramesh", "anita", "vikram", "kavya", "arvind", "deepa"),
              (0, 1), _LEADERSHIP),
    GroupSpec("nilgiri-ppap", "Nilgiri PPAP War Room", (),
              ("kavya", "lakshmi", "suresh", "ganesh", "owner"), (0, 2), _WAR_ROOM,
              days=45),
)

#: Hand-written storyline lines: (days ago, group, speaker, text). They tie the
#: groups to the four hero storylines and deals DL-2041..2044.
STORY_LINES: tuple[tuple[int, str, str, str], ...] = (
    (40, "sales", "kavya", "DL-2041: Nilgiri sent the RFQ for 4,000 caliper brackets a month."),
    (38, "nilgiri-ppap", "owner", "This is our biggest machining order this year. Let us not miss a date."),
    (30, "plant-floor", "ganesh", "Nilgiri bracket fixture trial on VMC-01 done. Cycle 2 min 40 s."),
    (21, "quality", "lakshmi", "Nilgiri PPAP level 3 file is 80% ready. MSA study pending."),
    (12, "sales", "kavya", "@Ishaan Nilgiri asks for 6% off on DL-2041. I propose 3% with a volume slab."),
    (11, "leadership", "owner", "Ok on 3% for Nilgiri if they commit 12 months. Kavya, put it for approval."),
    (3, "nilgiri-ppap", "lakshmi", "PPAP samples packed with CMM reports. Courier today."),
    (52, "sales", "vikram", "DL-2042: Deccan Cement wants a kiln inlet seal and bearings kit for the January shutdown."),
    (33, "procurement", "harish", "PO-7731 for spherical roller bearings to Orbit, for the Deccan kit. Waiting for approval."),
    (18, "dispatch", "manjunath", "Deccan bearings: Orbit confirms delivery in 10 days."),
    (9, "plant-floor", "farhan", "Deccan kiln seal frame: welding 60% done. Drawing rev C received."),
    (4, "dispatch", "vikram", "Deccan wants the kit on site one week before the shutdown. Please book the truck."),
    (60, "iot-dev", "arvind", "DL-2043: Sahyadri pilot approved for 12 spindles. Kick-off on Monday."),
    (44, "iot-dev", "arvind", "First 4 sensors fitted at Sahyadri. Data coming in."),
    (26, "iot-dev", "arvind", "PO-7735 for 40 vibration sensors from Sensorika raised. Needs approval."),
    (15, "leadership", "arvind", "Sahyadri found a bearing issue on spindle S-07 with our alert. Their MD is happy."),
    (6, "iot-dev", "kavya", "Sahyadri wants to see the plan for their other two plants."),
    (35, "sales", "kavya", "DL-2044: Tungabhadra won the municipal tender. Filter press frames and valves."),
    (17, "finance", "anita", "Tungabhadra asks 60-day credit. Our limit for them is 10 lakh. I propose 15."),
    (8, "finance", "owner", "Ok to raise Tungabhadra to 15 lakh once the PO is in hand."),
    (2, "sales", "kavya", "Tungabhadra PO expected this week. Chasing their purchase manager daily."),
    (1, "plant-floor", "suresh", "Filter press frame slots for Tungabhadra kept free for the next 3 weeks."),
)

#: The machines of the plant, for the templates.
MACHINES = ("VMC-01", "VMC-02", "HMC-01", "CNC Lathe L-03", "CNC Lathe L-04", "Press brake PB-1")


@dataclass(frozen=True)
class MessageRow:
    id: str
    source_key: str
    sent_at: datetime
    kind: str
    sender_label: str | None
    sender_address: str | None
    body: str


@dataclass(frozen=True)
class GroupRow:
    id: str
    key: str
    title: str
    provider_id: str
    import_id: str
    readers: tuple[str, ...]  # emails
    messages: tuple[MessageRow, ...]


def members_of(spec: GroupSpec) -> list:
    """The people of one group: the departments, then the named extras."""
    w = _world()
    out = [p for p in w.PEOPLE if p.dept in spec.depts]
    if "leadership" in spec.depts:
        out.insert(0, w.OWNER)
    for key in spec.extra:
        p = w.person(key)
        if p not in out:
            out.append(p)
    return out


#: The groups that talk about what the plant makes, and the one that sells
#: traded goods. Each other group names the product of its deal.
_MADE = ("plant-floor", "quality", "maintenance", "nilgiri-ppap", "dispatch")
_TRADED = ("trading-desk",)


def _fill(text: str, rng: random.Random, people: list, n: int, group: str) -> str:
    w = _world()
    hero_deals = [d for d in w.DEALS[:4]]
    deal = rng.choice(hero_deals if rng.random() < 0.3 else w.DEALS)
    cust = w.customer(deal.customer)
    prod = w.product(deal.products[0])
    if group in _MADE:
        prod = rng.choice([p for p in w.PRODUCTS if p.sku.startswith("KPI-")])
    elif group in _TRADED:
        prod = rng.choice([p for p in w.PRODUCTS if p.sku.startswith("TRD-")])
    vals = {
        "cust": cust.name.split(" Pvt")[0].split(" Ltd")[0],
        "cust2": rng.choice(w.CUSTOMERS).name.split(" Pvt")[0].split(" Ltd")[0],
        "city": cust.city,
        "deal": deal.key,
        "value": f"₹{deal.value_inr / 1_00_000:.1f} lakh",
        "prod": prod.name,
        "qty": str(rng.choice((40, 60, 120, 200, 250, 400, 500, 800))),
        "rate": f"₹{prod.price_inr:,}",
        "sup": rng.choice(w.SUPPLIERS).name,
        "po": str(7700 + rng.randint(0, 99)),
        "ncr": f"NCR-{2600 + rng.randint(0, 40)}",
        "mc": rng.choice(MACHINES),
        "name": rng.choice(people).name.split()[0],
        "name2": rng.choice(w.PEOPLE).name,
        "n": str(n % 9 + 1),
    }
    return text.format(**vals)


def _key(group_id: str, n: int) -> str:
    """The ``wa1:`` key of the export parser: 32 hex digits of a hash."""
    return "wa1:" + hashlib.sha256(f"{group_id}|{n}".encode()).hexdigest()[:32]


def _place(now: datetime, days_ago: int, minute_of_day: int) -> datetime | None:
    day = now.date() - timedelta(days=days_ago)
    at = datetime(day.year, day.month, day.day, tzinfo=IST) + timedelta(minutes=minute_of_day)
    return at if at < now else None


def build_groups(now: datetime) -> tuple[GroupRow, ...]:
    """Every group and its messages, from the world and *now*. Pure."""
    w = _world()
    out = []
    for spec in GROUPS:
        gid = _sid("team_channel", spec.key)
        people = members_of(spec)
        talkers = [p for p in people if p is not w.OWNER] or people
        raw: list[tuple[datetime, Any, str, str]] = []
        for days_ago in range(spec.days - 1, -1, -1):
            day = now.date() - timedelta(days=days_ago)
            rng = random.Random(f"{spec.key}:{day.isoformat()}")
            lo, hi = spec.per_day
            if day.weekday() == 6:  # Sunday: a quiet day
                lo, hi = 0, 1 if rng.random() < 0.2 else 0
            for c in range(rng.randint(lo, hi)):
                conv = rng.choice(spec.convs)
                start = 8 * 60 + 30 + rng.randint(0, 10 * 60)
                speakers = rng.sample(talkers, k=min(len(talkers), 3))
                for i, template in enumerate(conv):
                    at = _place(now, days_ago, start + i * rng.randint(1, 9))
                    if at is None:
                        break
                    who = speakers[i % len(speakers)]
                    raw.append((at, who, "text", _fill(template, rng, people, c, spec.key)))
        for days_ago, gkey, pkey, text in STORY_LINES:
            if gkey != spec.key or days_ago >= spec.days:
                continue
            at = _place(now, days_ago, 11 * 60 + 5 * len(text) % 300)
            if at is not None:
                raw.append((at, w.person(pkey), "text", text))
        first = min(r[0] for r in raw) if raw else now - timedelta(days=spec.days)
        maker = w.person(spec.extra[0]) if spec.extra else people[0]
        raw.append((first - timedelta(minutes=5), None, "system",
                    f"{maker.name} created group \"{spec.title}\""))
        raw.sort(key=lambda r: r[0])
        msgs = []
        for n, (at, who, kind, body) in enumerate(raw):
            msgs.append(MessageRow(
                id=_sid("team_msg", f"{spec.key}:{n}"),
                source_key=_key(gid, n),
                sent_at=at,
                kind=kind,
                sender_label=who.name if who else None,
                sender_address=digits(who.phone) if who else None,
                body=body,
            ))
        out.append(GroupRow(
            id=gid, key=spec.key, title=spec.title,
            provider_id=f"{IMPORT_PREFIX}{gid}",
            import_id=_sid("team_import", spec.key),
            # The OWNER reads every group, so the page that lists the groups
            # of a member (``readable_channels``, chat_read.py) shows all of
            # them. A member who is not in ``team_channel_readers`` sees
            # nothing, whatever the group says of its people. The OWNER does
            # not talk in a group that names him no part, so no message and
            # no random draw changes.
            readers=tuple(dict.fromkeys(
                p.email.lower() for p in [w.OWNER, *people])),
            messages=tuple(msgs),
        ))
    return tuple(out)


# ── The module interface ─────────────────────────────────────────────────

def _ids() -> list[str]:
    return [_sid("team_channel", g.key) for g in GROUPS]


def reset(ctx: Any) -> None:
    """Delete the seeded groups, in the bound org only. Each child row goes by cascade."""
    ctx.conn.execute(
        "DELETE FROM team_channels WHERE id = ANY(%s::uuid[]) AND organization_id = %s",
        (_ids(), str(ctx.org_id)))


def seed(ctx: Any) -> None:
    reset(ctx)
    groups = build_groups(clock(ctx.today))
    owner = _world().OWNER.email.lower()
    total = 0
    with ctx.conn.cursor() as cur:
        for g in groups:
            first = g.messages[0].sent_at
            last = g.messages[-1].sent_at
            cur.execute(
                "INSERT INTO team_channels (id, organization_id, kind, provider_id, title, "
                f"created_by, keep_days, created_at, updated_at) VALUES (%s, {_BOUND_ORG}, "
                "'whatsapp_group', %s, %s, %s, %s, %s, %s)",
                (g.id, g.provider_id, g.title, owner, KEEP_DAYS, first, last))
            cur.executemany(
                "INSERT INTO team_channel_messages (id, organization_id, channel_id, source, "
                "source_key, sent_at, kind, sender_label, sender_address, body, edited, "
                f"from_bot, import_id) VALUES (%s, {_BOUND_ORG}, %s, 'export', %s, %s, %s, "
                "%s, %s, %s, false, false, %s)",
                [(m.id, g.id, m.source_key, m.sent_at, m.kind, m.sender_label,
                  m.sender_address, m.body, g.import_id) for m in g.messages])
            cur.execute(
                "INSERT INTO team_channel_imports (id, organization_id, channel_id, "
                "imported_by, tz, read, added, skipped, too_old, first_sent_at, "
                f"last_sent_at) VALUES (%s, {_BOUND_ORG}, %s, %s, %s, %s, %s, 0, 0, %s, %s)",
                (g.import_id, g.id, owner, TZ, len(g.messages), len(g.messages),
                 first, last))
            cur.execute(
                "INSERT INTO team_channel_readers (organization_id, channel_id, user_id, "
                f"added_by) SELECT {_BOUND_ORG}, %s, u.id, %s FROM app_user u "
                f"WHERE u.organization_id = {_BOUND_ORG} AND u.status = 'active' "
                "AND lower(u.email) = ANY(%s) "
                "ON CONFLICT (organization_id, channel_id, user_id) DO NOTHING",
                (g.id, owner, list(g.readers)))
            # The insight job reads only after this cursor. At the top, it
            # finds no new message and makes no model call.
            cur.execute(
                "UPDATE team_channels SET insight_seq = (SELECT max(seq) FROM "
                "team_channel_messages WHERE channel_id = %s) WHERE id = %s",
                (g.id, g.id))
            total += len(g.messages)
    print(f"  team chats: {len(groups)} groups, {total} messages")


def verify(ctx: Any) -> dict[str, int]:
    ids = _ids()
    q = ctx.conn.execute

    def count(table: str, col: str) -> int:
        return q(f"SELECT count(*) FROM {table} WHERE {col} = ANY(%s::uuid[])",
                 (ids,)).fetchone()[0]

    return {
        "team_channels": count("team_channels", "id"),
        "team_channel_messages": count("team_channel_messages", "channel_id"),
        "team_channel_imports": count("team_channel_imports", "channel_id"),
        "team_channel_readers": count("team_channel_readers", "channel_id"),
    }
