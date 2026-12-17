"""CRM slice (S3) of the Aroh manufacturing demo: accounts, contacts, deals.

The slice gives Kaveri Precision Industries a Native CRM: 40 accounts
(``world.CUSTOMERS``), their 80 contacts, 20 open leads, the 8 deal stages of
``world.STAGES`` with their win chances, the 120 deals of ``world.DEALS``
(DL-2041..DL-2160) on their stage, value and owner, the deal contacts and
about 330 calls, meetings and notes.

How it writes. ``seed`` acts through the gateway as the OWNER
(``ctx.api.call``), on the routes of ``gateway/routes/crm``, in this order:

* ``GET /crm/settings``, then ``PATCH /crm/settings`` with ``mode = native``
  and ``access = everyone`` when either differs (``settings.py``). The change from no mode to Native seeds the starting
  stages (``seed.seed_native_pipeline``);
* ``GET/POST/PATCH /crm/statuses/deal`` (``admin.py``): the 8 stages;
* ``GET /crm/statuses/lead`` and ``GET /crm/lost-reasons`` (``admin.py``);
* ``GET/POST/PATCH /crm/organizations``, ``/crm/contacts``, ``/crm/leads``
  and ``/crm/deals`` (``records.py``);
* ``GET/POST /crm/deals/{id}/contacts`` (``deal_contacts.py``);
* ``GET /crm/deals/{id}/timeline``, ``POST /crm/deals/{id}/activities`` and
  ``PATCH /crm/activities/{id}`` (``activities.py``).

No call goes to a mail, form or send route. No body names an organization:
the gateway takes the tenant from the OWNER's session.

The email join. A deal timeline shows each email thread whose sender address
is the address of a contact on the deal (``activities._record_addresses``
and ``activities._email_entries``). So every contact here carries the exact
``world`` address, and every hero deal carries every contact of its customer.
The mailbox must belong to the caller: the email slice (S2) gives the OWNER
the account. Contacts join on EMAIL, never on phone: contact phones repeat.

Idempotent. An account is found by its name, a contact and a lead by their
address, a deal by its name. A record that exists gets a PATCH only when a
value differs (a close date moves with the anchor). An activity carries
``meta.aroh_demo_sid`` = ``ctx.sid("crm-activity", ...)``, and the seed reads
the timeline of an existing deal before it logs one.

Reset. The gateway has a DELETE for each record, so ``reset`` deletes through
it, as the OWNER: the deals (their contacts links and activities go by
cascade), the leads, the contacts, the accounts. It deletes only the records
whose name or address is one of this module's, inside the bound tenant. It
keeps the stages and the settings. It refuses the orgs ``default`` (Kite) and
``northwind-demo``.

The flags. The gateway answers 404 on ``/crm`` unless ``CRM_ENABLED`` is on
and ``CRM_ORGS`` names the org id (or ``*``). On the Aroh test VM the
metadata key ``aroh-crm-orgs`` writes ``CRM_ORGS`` (S7).

Fence (R7): ``tests/unit/test_aroh_mfg_crm.py``.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from . import world
from .knowledge import check_fictional, guard_org, inr

#: The key of ``crm_activities.meta`` that marks a row of this slice.
MARK = "aroh_demo_sid"

#: The most rows one list page holds (``core.MAX_PAGE_SIZE``).
PAGE_SIZE = 100

#: The deal stages that a fresh Native CRM starts with (``seed.DEAL_STATUSES``),
#: and the name each one takes. The renames run only when the CRM holds
#: exactly these six stages and no deal sits on one of them. Else the seed
#: POSTs each missing world stage and renames nothing. Won and Lost are new rows first, so each old
#: closing stage can take an open name. The board then shows the 8 stages in
#: world order, because the two new rows join the default pipeline last.
NATIVE_RENAMES: tuple[tuple[str, str], ...] = (
    ("Qualification", "Enquiry"),
    ("Needs Analysis", "Qualified"),
    ("Proposal", "Technical review"),
    ("Negotiation", "Quotation sent"),
    ("Closed Won", "Negotiation"),
    ("Closed Lost", "PO awaited"),
)

#: The lane colour of each stage, from the CRM's own colour words.
STAGE_COLORS: dict[str, str] = {
    "Enquiry": "gray", "Qualified": "blue", "Technical review": "violet",
    "Quotation sent": "blue", "Negotiation": "amber", "PO awaited": "amber",
    "Won": "green", "Lost": "red",
}


def stage_type(index: int, stage: world.Stage) -> str:
    """The status type of a world stage: the first open stage is ``open``."""
    if stage.kind in ("won", "lost"):
        return stage.kind
    return "open" if index == 0 else "ongoing"


def stage_position(index: int) -> int:
    return (index + 1) * 10


# ── Leads ────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class Lead:
    key: str
    first: str
    last: str
    company: str
    domain: str
    title: str
    industry: str
    city: str
    source: str
    owner: str  # person key
    phone: str

    @property
    def email(self) -> str:
        return f"{self.first.lower()}.{self.last.lower()}@{self.domain}"


_LEAD_PREFIX = ("Tapti", "Mahanadi", "Sabari", "Penna", "Kabini", "Hemavati",
                "Sharavathi", "Netravati", "Vaigai", "Tamiraparani")
_LEAD_SUFFIX = (("Engineering Works", "eng"), ("Process Equipment", "process"))
_LEAD_FIRST = ("Ashwin", "Bindu", "Charan", "Dhanya", "Eshwar", "Gowri",
               "Harsha", "Janaki", "Keshav", "Leela", "Manoj", "Nalini",
               "Pavan", "Rekha", "Satish", "Thara", "Vasanth", "Yashoda",
               "Ganesh", "Sowmya")
_LEAD_LAST = ("Murthy", "Kulkarni", "Reddy", "Shetty", "Rao", "Gowda", "Pai")
_LEAD_SOURCES = ("Website", "Trade show", "Referral", "IndiaMART", "Cold call")
_LEAD_TITLES = ("Purchase Manager", "Maintenance Head", "Plant Head", "Director")
N_LEADS = 20


def _lead_owners() -> tuple[str, ...]:
    keys = {d.owner for d in world.DEALS}
    return tuple(sorted(keys))


def build_leads() -> tuple[Lead, ...]:
    owners = _lead_owners()
    out = []
    for i in range(N_LEADS):
        prefix = _LEAD_PREFIX[i % len(_LEAD_PREFIX)]
        word, short = _LEAD_SUFFIX[i // len(_LEAD_PREFIX)]
        out.append(Lead(
            key=f"lead-{i + 1:02d}",
            first=_LEAD_FIRST[i],
            last=_LEAD_LAST[(i * 3) % len(_LEAD_LAST)],
            company=f"{prefix} {word}",
            domain=f"{prefix.lower()}{short}.example",
            title=_LEAD_TITLES[i % len(_LEAD_TITLES)],
            industry=world.SEGMENTS[(i * 7) % len(world.SEGMENTS)],
            city=world.CITIES[(i * 5) % len(world.CITIES)],
            source=_LEAD_SOURCES[i % len(_LEAD_SOURCES)],
            owner=owners[i % len(owners)],
            phone=world.phone(62 + (i * 3) % 38),
        ))
    return tuple(out)


LEADS: tuple[Lead, ...] = build_leads()


# ── Activities ───────────────────────────────────────────────────────────


@dataclass(frozen=True)
class Activity:
    deal: str  # deal key
    n: int  # index within the deal
    type: str  # note, call or meeting
    subject: str
    body: str
    offset: int  # days from the anchor Monday; always < 0
    hh: int
    mm: int = 0

    @property
    def key(self) -> str:
        return f"{self.deal}:{self.n}"


def _hero(deal: str, rows: tuple[tuple[str, int, int, str, str], ...]) -> tuple[Activity, ...]:
    return tuple(Activity(deal, n, kind, subject, body, offset, hh)
                 for n, (kind, offset, hh, subject, body) in enumerate(rows))


#: The hero deals. Each history tells its storyline summary.
HERO_ACTIVITIES: dict[str, tuple[Activity, ...]] = {
    "DL-2041": _hero("DL-2041", (
        ("meeting", -41, 11, "RFQ walk-through at Nilgiri, Coimbatore",
         "Kavya and Suresh met Raghav Menon. Nilgiri wants 4,000 caliper brackets "
         "a month from the second quarter, machined from SG 450 castings."),
        ("note", -34, 16, "Quotation sent: 4,000 brackets a month",
         "Quoted 32,88,000 a year at the current casting price. Lead time six "
         "weeks after PPAP approval."),
        ("call", -26, 15, "PPAP scope agreed with Shobha Iyengar",
         "Nilgiri quality wants a PPAP level 3 file and a 50-piece sample run "
         "before they sign. Lakshmi owns the file."),
        ("meeting", -17, 10, "Nilgiri plant visit: capacity check",
         "Shobha and Raghav saw the VMC cell. They asked for proof of capacity "
         "at 4,000 a month on two shifts."),
        ("call", -9, 12, "Raghav asks for 6% off",
         "Nilgiri pushes for a 6% price-down for the volume. Kavya said she would "
         "come back after the costing review."),
        ("note", -3, 17, "Counter-offer: 3% volume discount",
         "We offer 3% for 4,000 a month and more. The discount waits for "
         "approval. The PPAP samples are due before Nilgiri signs."),
    )),
    "DL-2042": _hero("DL-2042", (
        ("call", -38, 11, "Shutdown enquiry from Balaji Naidu",
         "Deccan's kiln shutdown is fixed for January. They need a new kiln "
         "inlet seal frame and a set of spherical roller bearings."),
        ("meeting", -30, 14, "Site visit at Deccan, Belagavi",
         "Vikram and Farhan measured the inlet seal. Kishore Rangan wants the "
         "kit on site a week before the shutdown starts."),
        ("note", -21, 16, "Drawing revision B to Madhavi Prasad",
         "The seal frame drawing went to rev B after the site measurements."),
        ("note", -12, 15, "Quotation sent: shutdown kit",
         "Quoted 5,18,400 for the seal frame and the bearings, delivery on "
         "site a week before the shutdown."),
        ("call", -5, 11, "Madhavi asks for rev C and a bearing date",
         "Deccan wants the seal drawing at rev C and a firm delivery date for "
         "the bearings from Orbit."),
    )),
    "DL-2043": _hero("DL-2043", (
        ("meeting", -35, 11, "Pilot scope with Nandini Kapoor",
         "Sahyadri will try our spindle monitoring on 12 machines. A good pilot "
         "opens their other two plants."),
        ("call", -24, 16, "Sensor choice and mounting",
         "Arvind proposed one vibration sensor and one temperature probe on "
         "each spindle, with a live dashboard."),
        ("note", -14, 12, "Technical proposal sent",
         "Sent the pilot plan for 7,80,000: sensors, gateway, dashboard and "
         "three months of support."),
        ("meeting", -6, 15, "Technical review with Sahyadri maintenance",
         "Nandini's team asked for the first week of spindle data from the two "
         "pilot spindles before the full order."),
    )),
    "DL-2044": _hero("DL-2044", (
        ("meeting", -44, 11, "Tender briefing with Sudhir Verma",
         "Tungabhadra bid for the municipal water works. They need filter press "
         "frames and valves if the tender comes through."),
        ("note", -36, 15, "Quotation sent: filter press frames and valves",
         "Quoted 13,92,000 for the filter press frames and the valves."),
        ("call", -20, 12, "Tungabhadra won the municipal tender",
         "Sudhir confirmed the award. The PO will come from Lalitha Chari in "
         "purchase."),
        ("call", -10, 16, "Lalitha asks for 60-day credit",
         "Tungabhadra will send the PO if we accept 60-day credit. Anita is "
         "checking the credit limit."),
        ("note", -4, 17, "Stage moved to PO awaited",
         "The PO is due this week if we accept 60-day credit. Kavya chases "
         "Lalitha daily."),
        ("call", -1, 11, "PO follow-up with Lalitha Chari",
         "Lalitha says the PO is in the approval chain at Tungabhadra. She "
         "expects to release it this week."),
    )),
}

#: The steps of a deal's life, one per stage, as activity templates. A deal
#: gets the last steps up to its stage. ``{c}`` is the contact, ``{o}`` the
#: deal owner, ``{v}`` the value, ``{d}`` the deal title.
_STEPS: tuple[tuple[str, str, str], ...] = (
    ("call", "Enquiry from {c}", "{c} called {o} about {d}."),
    ("meeting", "Qualification meeting with {c}", "{o} confirmed the need, the "
     "budget and the buying date with {c}."),
    ("note", "Technical review", "Drawings and specifications checked. No open "
     "technical point."),
    ("note", "Quotation sent", "Quoted {v} to {c}."),
    ("call", "Negotiation call with {c}", "{c} asked for a better price and "
     "a shorter delivery time."),
    ("call", "PO follow-up with {c}", "{c} says the PO is in their approval chain."),
)
_WON = ("note", "PO received", "{c} sent the PO for {v}. Handed over to planning.")
_LOST = ("note", "Deal lost", "{c} placed the order elsewhere. Price was the reason.")


def _deal_steps(deal: world.Deal) -> list[tuple[str, str, str]]:
    stage = world.stage(deal.stage)
    if stage.kind == "won":
        return [*_STEPS[-2:], _WON]
    if stage.kind == "lost":
        return [*_STEPS[1:3], _LOST]
    index = [s.name for s in world.STAGES].index(deal.stage)
    return list(_STEPS[max(0, index - 2):index + 1])


def build_activities() -> tuple[Activity, ...]:
    out: list[Activity] = []
    for deal in world.DEALS:
        if deal.key in HERO_ACTIVITIES:
            out.extend(HERO_ACTIVITIES[deal.key])
            continue
        contact = world.contact(deal.contact).name
        owner = world.person(deal.owner).name
        steps = _deal_steps(deal)
        num = int(deal.key.split("-")[1])
        # The last step lands 1..14 days before the anchor, each earlier step
        # 6..9 days before the next one.
        offset = -1 - num % 14
        rows = []
        for n in range(len(steps) - 1, -1, -1):
            kind, subject, body = steps[n]
            fill = {"c": contact, "o": owner, "v": inr(deal.value_inr), "d": deal.title}
            rows.append(Activity(deal.key, n, kind, subject.format(**fill),
                                 body.format(**fill), offset, 10 + (num + n) % 8,
                                 15 * ((num + n) % 4)))
            offset -= 6 + (num + n) % 4
        out.extend(reversed(rows))
    return tuple(out)


ACTIVITIES: tuple[Activity, ...] = build_activities()


@dataclass(frozen=True)
class NextStep:
    """The open task that the CRM board reads as the "next step" of a deal.

    ``core.attach_next_activity`` (``NEXT_ACTIVITY_SQL``) gives each deal card
    its open ``crm_activities`` row of type ``task`` with a ``due_at`` (or a
    call or a meeting still ahead). The board draws it through
    ``workbench/control_plane/src/app/crm/lib/nextActivity.ts``
    ``nextActivityChip``. A deal with no such row shows "No next step". So the
    seed gives each OPEN deal one task, written through the same
    ``POST /crm/deals/{id}/activities`` route as its history.
    """

    deal: str  # deal key
    subject: str
    body: str
    due: int  # days from the run day, always >= 0

    @property
    def key(self) -> str:
        return f"{self.deal}:next"


#: What each open stage asks for next: (subject, body, first due day, spread).
#: The due day is ``first + deal number % spread``, so a board shows a spread
#: of dates and no run changes it.
_NEXT_BY_STAGE: dict[str, tuple[str, str, int, int]] = {
    "Enquiry": ("Qualify requirement",
                "Call {c}, confirm the drawing, the quantity and the buying date.", 1, 5),
    "Qualified": ("Collect drawings and specifications",
                  "Ask {c} for the drawings and the material grade.", 2, 5),
    "Technical review": ("Close the technical review",
                         "Clear the open technical points of {d} with {c}.", 2, 6),
    "Quotation sent": ("Follow up on the quotation",
                       "Ask {c} for a decision on the quotation of {v}.", 2, 7),
    "Negotiation": ("Send the revised price",
                    "Send {c} the revised price and the delivery date.", 1, 5),
    "PO awaited": ("Chase the PO",
                   "Chase {c} for the PO of {v}.", 1, 4),
}

#: The hero deals take a step from their storyline: (subject, body, due day).
HERO_NEXT: dict[str, tuple[str, str, int]] = {
    "DL-2041": ("Send the PPAP samples and the 3% counter-offer",
                "Kavya sends the 50-piece sample report and the discount once approved.", 3),
    "DL-2042": ("Send drawing rev C and the bearing date to Deccan",
                "Vikram sends rev C of the seal frame and a firm date for the bearings.", 2),
    "DL-2043": ("Send the first week of spindle data to Sahyadri",
                "Arvind sends the data of the two pilot spindles to Nandini's team.", 4),
    "DL-2044": ("Chase the Tungabhadra PO",
                "Kavya chases Lalitha for the PO. It waits for the 60-day credit.", 1),
}


def build_next_steps() -> tuple[NextStep, ...]:
    """One next step for each OPEN deal. A won or lost deal has none."""
    out: list[NextStep] = []
    for deal in world.DEALS:
        if world.stage(deal.stage).kind != "open":
            continue
        if deal.key in HERO_NEXT:
            subject, body, due = HERO_NEXT[deal.key]
        else:
            subject, body, first, spread = _NEXT_BY_STAGE[deal.stage]
            due = first + int(deal.key.split("-")[1]) % spread
            body = body.format(c=world.contact(deal.contact).name, d=deal.title,
                               v=inr(deal.value_inr))
        out.append(NextStep(deal.key, subject, body, due))
    return tuple(out)


NEXT_STEPS: tuple[NextStep, ...] = build_next_steps()


# ── Small helpers ────────────────────────────────────────────────────────


def _as() -> str:
    return world.OWNER.email


def _call(ctx: Any, method: str, path: str, **kw: Any) -> Any:
    return ctx.api.call(method, path, as_=_as(), **kw)


def _split(name: str) -> tuple[str, str]:
    first, _, last = name.partition(" ")
    return first, last


def _rows(ctx: Any, path: str) -> Iterator[dict]:
    """Every row of one record list, page by page."""
    page = 1
    seen = 0
    while True:
        got = _call(ctx, "GET", path, params={"page": page, "page_size": PAGE_SIZE}) or {}
        rows = got.get("rows") or []
        yield from rows
        seen += len(rows)
        if not rows or seen >= int(got.get("total") or 0):
            return
        page += 1


def _differs(row: dict, want: dict) -> dict:
    """The fields of *want* whose value the stored *row* does not hold."""
    out = {}
    for key, value in want.items():
        have = row.get(key)
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            same = have is not None and float(have) == float(value)
        elif isinstance(value, str) and key.endswith("_date"):
            same = str(have or "")[:10] == value
        elif isinstance(value, str) and key in ("email", "owner_email"):
            same = str(have or "").lower() == value.lower()
        else:
            same = have == value
        if not same:
            out[key] = value
    return out


def _customer_contacts() -> tuple[tuple[world.Customer, world.Contact], ...]:
    return tuple((c, k) for c in world.CUSTOMERS for k in c.contacts)


def _account_owner(customer: world.Customer) -> str:
    for d in world.DEALS:
        if d.customer == customer.key:
            return world.person(d.owner).email
    return world.person("vikram").email


def deal_contact_keys(deal: world.Deal) -> tuple[str, ...]:
    """The contacts on a deal, primary first. A hero deal takes all its
    customer's contacts, so each thread of its storyline joins the timeline."""
    if deal.key in HERO_ACTIVITIES:
        cust = world.customer(deal.customer)
        rest = tuple(c.key for c in cust.contacts if c.key != deal.contact)
        return (deal.contact, *rest)
    return (deal.contact,)


def check_world() -> None:
    """Raise when a text of this slice is not fictional."""
    for _, k in _customer_contacts():
        check_fictional(f"{k.email} {k.phone}")
    for lead in LEADS:
        check_fictional(f"{lead.email} {lead.phone}")
    for a in ACTIVITIES:
        check_fictional(f"{a.subject} {a.body}")


# ── Stages ───────────────────────────────────────────────────────────────


def _stage_values(index: int, stage: world.Stage) -> dict[str, Any]:
    return {"probability": stage.probability, "position": stage_position(index),
            "type": stage_type(index, stage)}


def _stages_hold_deals(ctx: Any, stage_ids: set[str]) -> bool:
    """True when any deal of the CRM sits on one of *stage_ids*."""
    return any(str(r.get("status_id")) in stage_ids for r in _rows(ctx, "/crm/deals"))


def ensure_settings(ctx: Any, stats: dict[str, int]) -> None:
    """Native mode, open to everyone. No write when it holds already."""
    want = {"mode": "native", "access": "everyone"}
    got = _call(ctx, "GET", "/crm/settings") or {}
    if any(got.get(k) != v for k, v in want.items()):
        _call(ctx, "PATCH", "/crm/settings", json=want)
        stats["settings_updated"] += 1


def ensure_stages(ctx: Any, stats: dict[str, int]) -> dict[str, str]:
    """Give the CRM the 8 stages of ``world.STAGES``. Returns name to id."""
    rows = _call(ctx, "GET", "/crm/statuses/deal") or []
    by_name = {r["name"]: r for r in rows}
    targets = [s.name for s in world.STAGES]
    native = {o for o, _ in NATIVE_RENAMES}
    fresh = not set(targets) <= set(by_name) and set(by_name) == native
    if fresh and _stages_hold_deals(ctx, {str(by_name[o]["id"]) for o in native}):
        # A deal sits on a native stage: a rename would move it to another
        # stage name. POST the missing stages instead.
        fresh = False
        stats["stages_rename_skipped"] += 1
    if fresh:
        # A fresh Native CRM: two new closing stages, then the six renames.
        for index, stage in enumerate(world.STAGES):
            if stage.kind in ("won", "lost"):
                made = _call(ctx, "POST", "/crm/statuses/deal", json={
                    "name": stage.name, "color": STAGE_COLORS[stage.name],
                    **_stage_values(index, stage)})
                by_name[stage.name] = made
                stats["stages_created"] += 1
        for old, new in NATIVE_RENAMES:
            index = targets.index(new)
            row = by_name.pop(old)
            made = _call(ctx, "PATCH", f"/crm/statuses/deal/{row['id']}", json={
                "name": new, "color": STAGE_COLORS[new],
                **_stage_values(index, world.STAGES[index])})
            by_name[new] = made
            stats["stages_renamed"] += 1
    for index, stage in enumerate(world.STAGES):
        want = _stage_values(index, stage)
        row = by_name.get(stage.name)
        if row is None:
            by_name[stage.name] = _call(ctx, "POST", "/crm/statuses/deal", json={
                "name": stage.name, "color": STAGE_COLORS[stage.name], **want})
            stats["stages_created"] += 1
            continue
        change = _differs(row, want)
        if change:
            if "type" in change or "probability" in change:
                change.update(type=want["type"], probability=want["probability"])
            by_name[stage.name] = _call(
                ctx, "PATCH", f"/crm/statuses/deal/{row['id']}", json=change)
            stats["stages_updated"] += 1
    return {name: str(by_name[name]["id"]) for name in targets}


# ── seed / reset / verify ────────────────────────────────────────────────


def _ensure(ctx: Any, path: str, existing: dict[str, dict], key: str,
            body: dict, stats: dict[str, int], what: str) -> str:
    """Find a record by *key*, PATCH what differs, or POST it. Returns its id."""
    row = existing.get(key)
    if row is None:
        made = _call(ctx, "POST", path, json=body)
        existing[key] = made
        stats[f"{what}_created"] += 1
        return str(made["id"])
    change = _differs(row, body)
    if change:
        _call(ctx, "PATCH", f"{path}/{row['id']}", json=change)
        stats[f"{what}_updated"] += 1
    return str(row["id"])


def _org_body(c: world.Customer) -> dict:
    return {
        "name": c.name,
        "website": f"https://www.{c.domain}",
        "industry": c.segment,
        "address": {"city": c.city, "country": "India"},
        "description": f"{c.segment} customer in {c.city}.",
        "owner_email": _account_owner(c),
    }


def _contact_body(k: world.Contact, company_id: str, owner: str) -> dict:
    first, last = _split(k.name)
    return {"first_name": first, "last_name": last, "email": k.email,
            "phone": k.phone, "title": k.title, "company_id": company_id,
            "owner_email": owner}


def _lead_body(lead: Lead, status_id: str) -> dict:
    return {
        "first_name": lead.first, "last_name": lead.last, "email": lead.email,
        "phone": lead.phone, "organization_name": lead.company,
        "website": f"https://www.{lead.domain}", "industry": lead.industry,
        "status_id": status_id, "lead_source": lead.source,
        "owner_email": world.person(lead.owner).email,
        "description": f"{lead.title}, {lead.company}, {lead.city}.",
    }


def _deal_body(ctx: Any, d: world.Deal, company_id: str, status_id: str,
               lost_reason: str | None) -> dict:
    products = ", ".join(world.product(s).name for s in d.products)
    body = {
        "name": d.title, "company_id": company_id, "status_id": status_id,
        "amount": d.value_inr, "currency": "INR",
        "expected_close_date": ctx.day(d.close_offset).isoformat(),
        "owner_email": world.person(d.owner).email,
        "description": f"{d.key}. Products: {products}.",
    }
    if lost_reason:
        body["lost_reason_id"] = lost_reason
    return body


def _activity_body(ctx: Any, a: Activity) -> dict:
    return {"type": a.type, "subject": a.subject, "body": a.body,
            "occurred_at": ctx.at(a.offset, a.hh, a.mm).isoformat(),
            "meta": {MARK: str(ctx.sid("crm-activity", a.key))}}


def today_offset(ctx: Any) -> int:
    """Days from the anchor Monday to the run day (``ctx.today``)."""
    return (ctx.today - ctx.anchor).days


def _step_body(ctx: Any, step: NextStep) -> dict:
    """A task, due on a date. The gateway keeps a task's day as 00:00 UTC."""
    day = ctx.day(today_offset(ctx) + step.due)
    return {"type": "task", "subject": step.subject, "body": step.body,
            "due_at": f"{day.isoformat()}T00:00:00+00:00",
            "meta": {MARK: str(ctx.sid("crm-activity", step.key))}}


def _lead_statuses(ctx: Any) -> list[str]:
    rows = _call(ctx, "GET", "/crm/statuses/lead") or []
    open_rows = sorted((r for r in rows if r.get("type") not in ("lost", "won")),
                       key=lambda r: r.get("position", 0))
    if not open_rows:
        raise RuntimeError("the CRM has no open lead status")
    return [str(r["id"]) for r in open_rows]


def _lost_reason(ctx: Any) -> str:
    rows = _call(ctx, "GET", "/crm/lost-reasons") or []
    for r in rows:
        if r.get("label") == "Price":
            return str(r["id"])
    if not rows:
        raise RuntimeError("the CRM has no lost reason")
    return str(rows[0]["id"])


def _new_stats() -> dict[str, int]:
    keys = ("settings_updated", "stages_created", "stages_renamed",
            "stages_rename_skipped", "stages_updated",
            "organizations_created", "organizations_updated",
            "contacts_created", "contacts_updated", "leads_created", "leads_updated",
            "deals_created", "deals_updated", "deal_contacts_linked",
            "activities_created", "activities_updated")
    return dict.fromkeys(keys, 0)


def seed(ctx: Any) -> dict[str, int]:
    """Write the CRM through the gateway, as the OWNER."""
    guard_org(ctx)
    check_world()
    stats = _new_stats()
    ensure_settings(ctx, stats)
    stage_ids = ensure_stages(ctx, stats)
    lead_status = _lead_statuses(ctx)
    lost_reason = _lost_reason(ctx)

    orgs = {r["name"]: r for r in _rows(ctx, "/crm/organizations")}
    org_ids = {c.key: _ensure(ctx, "/crm/organizations", orgs, c.name, _org_body(c),
                              stats, "organizations")
               for c in world.CUSTOMERS}

    contacts = {str(r.get("email") or "").lower(): r for r in _rows(ctx, "/crm/contacts")}
    contact_ids = {}
    for cust, k in _customer_contacts():
        contact_ids[k.key] = _ensure(
            ctx, "/crm/contacts", contacts, k.email.lower(),
            _contact_body(k, org_ids[cust.key], _account_owner(cust)), stats, "contacts")

    leads = {str(r.get("email") or "").lower(): r for r in _rows(ctx, "/crm/leads")}
    for i, lead in enumerate(LEADS):
        _ensure(ctx, "/crm/leads", leads, lead.email.lower(),
                _lead_body(lead, lead_status[i % len(lead_status)]), stats, "leads")

    deals = {r["name"]: r for r in _rows(ctx, "/crm/deals")}
    by_deal: dict[str, list[Activity]] = {}
    for a in ACTIVITIES:
        by_deal.setdefault(a.deal, []).append(a)
    steps = {s.deal: s for s in NEXT_STEPS}
    for d in world.DEALS:
        existed = d.title in deals
        lost = lost_reason if world.stage(d.stage).kind == "lost" else None
        deal_id = _ensure(ctx, "/crm/deals", deals, d.title,
                          _deal_body(ctx, d, org_ids[d.customer], stage_ids[d.stage], lost),
                          stats, "deals")
        _link_contacts(ctx, d, deal_id, contact_ids, existed, stats)
        _log_activities(ctx, deal_id, by_deal.get(d.key, []), existed, stats,
                        steps.get(d.key))
    print(f"  crm: {len(world.CUSTOMERS)} accounts, {len(contact_ids)} contacts, "
          f"{len(LEADS)} leads, {len(world.DEALS)} deals, {len(ACTIVITIES)} activities "
          f"({stats['deals_created']} deals new, {stats['deals_updated']} changed)")
    return stats


def _link_contacts(ctx: Any, d: world.Deal, deal_id: str, contact_ids: dict[str, str],
                   existed: bool, stats: dict[str, int]) -> None:
    held: dict[str, dict] = {}
    if existed:
        got = _call(ctx, "GET", f"/crm/deals/{deal_id}/contacts") or {}
        held = {str(r["contact"]["id"]): r for r in got.get("rows", [])}
    for n, key in enumerate(deal_contact_keys(d)):
        cid = contact_ids[key]
        role = world.contact(key).title
        primary = n == 0
        row = held.get(cid)
        if row and row.get("role") == role and bool(row.get("is_primary")) == primary:
            continue
        _call(ctx, "POST", f"/crm/deals/{deal_id}/contacts",
              json={"contact_id": cid, "role": role, "is_primary": primary})
        stats["deal_contacts_linked"] += 1


def _log_activities(ctx: Any, deal_id: str, acts: list[Activity], existed: bool,
                    stats: dict[str, int], step: NextStep | None = None) -> None:
    held: dict[str, dict] = {}
    if existed:
        got = _call(ctx, "GET", f"/crm/deals/{deal_id}/timeline",
                    params={"limit": 500}) or {}
        for entry in got.get("entries", []):
            act = entry.get("activity") or {}
            mark = (act.get("meta") or {}).get(MARK)
            if entry.get("kind") == "activity" and mark:
                held[str(mark)] = act
    for a in acts:
        body = _activity_body(ctx, a)
        row = held.get(body["meta"][MARK])
        if row is None:
            _call(ctx, "POST", f"/crm/deals/{deal_id}/activities", json=body)
            stats["activities_created"] += 1
            continue
        change = _differs_time(row, {k: v for k, v in body.items()
                                     if k not in ("meta", "type")})
        if change:
            _call(ctx, "PATCH", f"/crm/activities/{row['id']}", json=change)
            stats["activities_updated"] += 1
    if step is not None:
        body = _step_body(ctx, step)
        row = held.get(body["meta"][MARK])
        if row is None:
            _call(ctx, "POST", f"/crm/deals/{deal_id}/activities", json=body)
            stats["activities_created"] += 1
            return
        want = {k: v for k, v in body.items() if k not in ("meta", "type")}
        change = _differs(row, {k: v for k, v in want.items() if k != "due_at"})
        if str(row.get("due_at") or "")[:10] != want["due_at"][:10]:
            change["due_at"] = want["due_at"]
        if change:
            _call(ctx, "PATCH", f"/crm/activities/{row['id']}", json=change)
            stats["activities_updated"] += 1


def _differs_time(row: dict, want: dict) -> dict:
    """Like :func:`_differs`, but an instant compares as an instant."""
    out = {}
    for key, value in want.items():
        have = row.get(key)
        if key == "occurred_at":
            same = bool(have) and (datetime.fromisoformat(str(have))
                                   == datetime.fromisoformat(value))
        else:
            same = have == value
        if not same:
            out[key] = value
    return out


def reset(ctx: Any) -> None:
    """Delete this slice's records through the gateway, as the OWNER."""
    guard_org(ctx)
    titles = {d.title for d in world.DEALS}
    lead_emails = {lead.email.lower() for lead in LEADS}
    emails = {k.email.lower() for _, k in _customer_contacts()}
    names = {c.name for c in world.CUSTOMERS}
    plan = (
        ("/crm/deals", lambda r: r.get("name") in titles),
        ("/crm/leads", lambda r: str(r.get("email") or "").lower() in lead_emails),
        ("/crm/contacts", lambda r: str(r.get("email") or "").lower() in emails),
        ("/crm/organizations", lambda r: r.get("name") in names),
    )
    for path, ours in plan:
        doomed = [str(r["id"]) for r in _rows(ctx, path) if ours(r)]
        for rid in doomed:
            _call(ctx, "DELETE", f"{path}/{rid}")


def verify(ctx: Any) -> dict[str, int]:
    """Count this slice's rows in the bound org."""
    org = str(ctx.org_id)
    conn = ctx.conn
    names = [c.name for c in world.CUSTOMERS]
    emails = [k.email.lower() for _, k in _customer_contacts()]
    lead_emails = [lead.email.lower() for lead in LEADS]
    titles = [d.title for d in world.DEALS]

    def one(sql: str, params: tuple) -> int:
        return int(conn.execute(sql, params).fetchone()[0])

    return {
        "crm_organizations": one(
            "SELECT count(DISTINCT name) FROM crm_companies "
            "WHERE organization_id = %s AND name = ANY(%s)", (org, names)),
        "crm_contacts": one(
            "SELECT count(DISTINCT lower(email)) FROM crm_contacts "
            "WHERE organization_id = %s AND lower(email) = ANY(%s)", (org, emails)),
        "crm_leads": one(
            "SELECT count(DISTINCT lower(email)) FROM crm_leads "
            "WHERE organization_id = %s AND lower(email) = ANY(%s)", (org, lead_emails)),
        "crm_deal_stages": one(
            "SELECT count(*) FROM crm_deal_statuses s "
            "JOIN unnest(%s::text[], %s::int[]) AS w(name, probability) "
            "ON w.name = s.name AND w.probability = s.probability "
            "WHERE s.organization_id = %s",
            ([s.name for s in world.STAGES], [s.probability for s in world.STAGES], org)),
        "crm_deals": one(
            "SELECT count(DISTINCT name) FROM crm_deals "
            "WHERE organization_id = %s AND name = ANY(%s)", (org, titles)),
        "crm_deals_on_stage": one(
            "SELECT count(*) FROM crm_deals d "
            "JOIN crm_deal_statuses s ON s.id = d.status_id "
            "JOIN unnest(%s::text[], %s::text[], %s::numeric[]) AS w(name, stage, amount) "
            "ON w.name = d.name AND w.stage = s.name AND w.amount = d.amount "
            "WHERE d.organization_id = %s",
            (titles, [d.stage for d in world.DEALS], [d.value_inr for d in world.DEALS],
             org)),
        "crm_deal_contacts": one(
            "SELECT count(*) FROM crm_deal_contacts dc "
            "JOIN crm_deals d ON d.id = dc.deal_id "
            "WHERE dc.organization_id = %s AND d.name = ANY(%s)", (org, titles)),
        "crm_activities": one(
            "SELECT count(*) FROM crm_activities "
            f"WHERE organization_id = %s AND meta ? '{MARK}'", (org,)),
    }
