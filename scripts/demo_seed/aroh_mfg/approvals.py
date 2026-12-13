"""Approvals slice (S4) of the Aroh manufacturing demo: the approval queue.

The slice writes 42 rows into ``pending_actions`` for Kaveri Precision
Industries: purchase orders, leave, quote discounts, overtime, capex, NCR
waivers, credit-limit raises and travel advances. 36 rows wait for a person.
6 rows are history (``applied`` or ``rejected``), so the shell's Handled group
has content. The first rows come from the ``approvals`` of each
``world.STORYLINES`` entry. Templates over ``world.SUPPLIERS``,
``world.PEOPLE``, ``world.DEALS`` and ``world.CUSTOMERS`` make the rest. The
amounts and the bands match the policy pages of ``knowledge.py``.

SAFETY. Every row has ``action = "approval.record"`` and nothing else
(``ACTIONS``). The business kind is ``payload.kind``. The payload is
``{"kind", "summary", "args", "note"?}``.

* Until task 6287 merges, no handler has that name. Then Approve on
  ``/approvals`` shows "no handler registered for action 'approval.record'"
  and the broker marks the row ``failed``. Nothing runs.
* After task 6287 merges, the ``approval.record`` handler records the
  decision in the stack. It calls nothing outside the stack: no mail, no
  WhatsApp, no SMS, no call.

No row names an action with another registered handler (``email.*``,
``whatsapp.*``, ``crm.zoho_*``, ``workflow.*``, ``app.*``). A pending row has
``status 'pending'``, ``disposition 'needs_approval'``, ``authority 'suggest'``
and ``destructive true`` (the contract of task 6287). The slice writes by SQL
INSERT only. It never calls ``broker.submit`` or ``enqueue``, so no handler
runs with no person present. A history row gets ``reviewed_by`` and
``reviewed_at``, and no handler runs for it either.

Every address in a payload ends in ``.example``, and every phone is
``+91 98000 000NN``. ``seed`` raises before a write if one does not.

Ids. Each row id is ``ctx.sid("approval", "<kind>:<ref>")``. ``reset``
deletes exactly those ids in the bound org, and ``seed`` is that delete
followed by the inserts, in one transaction. A second seed gives the same rows.
It refuses the orgs ``default`` (Kite) and ``northwind-demo``.

Times. ``created_at`` counts back from the run's clock, over the last 10 days.
The dates inside a payload (a leave start, a needed-by day) count from
``ctx.anchor``. So a reset stays fresh.

Fence (R7): ``tests/unit/test_aroh_mfg_knowledge_approvals.py``. It checks
the action allowlist against every ``register_action_handler`` name in the
fixed file list ``HANDLER_SITES`` of that test. Add a new registration site
there.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any

from . import world
from .knowledge import check_fictional, day_label, guard_org, inr

#: The one action every seeded row names. Task 6287 registers its handler,
#: which records the decision in the stack and calls nothing outside.
ACTION = "approval.record"
ACTIONS: frozenset[str] = frozenset({ACTION})

#: The proposer authority and the disposition of a pending row (task 6287).
AUTHORITY = "suggest"
DISPOSITION = "needs_approval"

#: The target prefix of each kind. The target reads "<prefix>:<ref>".
PREFIX = {
    "purchase_order": "po",
    "discount": "deal",
    "leave": "leave",
    "credit_limit": "customer",
    "overtime": "overtime",
    "capex": "capex",
    "ncr_waiver": "ncr",
    "travel_advance": "travel",
}

#: The proposer of each kind, as the Approvals queue shows it.
ACTOR = {
    "purchase_order": "agent:procurement",
    "discount": "agent:sales",
    "leave": "agent:hr",
    "credit_limit": "agent:finance",
    "overtime": "agent:plant",
    "capex": "agent:finance",
    "ncr_waiver": "agent:quality",
    "travel_advance": "agent:hr",
}

#: The GST rate on a purchase order, per cent.
GST_PCT = 18
#: The overtime cost of one hour: twice the ordinary rate of ₹115.
OT_RATE_INR = 230


@dataclass(frozen=True)
class Approval:
    kind: str
    ref: str
    summary: str
    args: dict[str, Any]
    status: str = "pending"  # pending | applied | rejected
    note: str | None = None

    @property
    def key(self) -> str:
        return f"{self.kind}:{self.ref}"

    @property
    def target(self) -> str:
        return f"{PREFIX[self.kind]}:{self.ref}"

    @property
    def actor(self) -> str:
        return ACTOR[self.kind]

    @property
    def action(self) -> str:
        """Every row names the one allowed action (``ACTIONS``)."""
        return ACTION

    def payload(self) -> dict[str, Any]:
        out: dict[str, Any] = {"kind": self.kind, "summary": self.summary,
                               "args": self.args}
        if self.note:
            out["note"] = self.note
        return out


# ── Helpers ──────────────────────────────────────────────────────────────

def _who(key: str) -> dict[str, str]:
    p = world.person(key)
    return {"requested_by": p.key, "requester": p.name, "requester_title": p.title}


def _manager_of(key: str) -> str:
    p = world.person(key)
    return world.person(p.manager).name if p.manager else world.OWNER.name


def _po_band(value: int) -> str:
    if value > 10_00_000:
        return "Above ₹10,00,000: Managing Director and CFO"
    return "Above ₹1,50,000: Managing Director"


def _po(ctx: Any, ref: str, supplier_key: str, lines: list[tuple[str, int, str, int]],
        requester: str, why: str, needed_in: int, summary: str | None = None,
        status: str = "pending", note: str | None = None) -> Approval:
    s = world.supplier(supplier_key)
    value = sum(qty * price for _, qty, _, price in lines)
    gst = value * GST_PCT / 100
    return Approval(
        kind="purchase_order", ref=ref,
        summary=summary or f"{ref}: {lines[0][0]} from {s.name}, ₹{inr(value)}",
        args={
            "po_number": ref,
            "supplier": s.name,
            "supplier_contact": s.contact.name,
            "supplier_email": s.contact.email,
            "lines": [{"item": item, "qty": qty, "unit": unit, "rate_inr": price,
                       "amount_inr": qty * price} for item, qty, unit, price in lines],
            "value_inr": value,
            "gst_inr": round(gst),
            "total_inr": round(value + gst),
            "approval_band": _po_band(value),
            "needed_by": day_label(ctx.day(needed_in)),
            "reason": why,
            **_who(requester),
        },
        status=status, note=note,
    )


def _discount(ctx: Any, deal: world.Deal, pct: float, why: str,
              summary: str | None = None, requester: str | None = None,
              status: str = "pending", note: str | None = None) -> Approval:
    cust = world.customer(deal.customer)
    contact = world.contact(deal.contact)
    traded = all(sku.startswith("TRD-") for sku in deal.products)
    off = round(deal.value_inr * pct / 100)
    if traded:
        band = "Traded items above 10%: Managing Director"
    elif deal.value_inr >= 25_00_000:
        band = "Manufactured, quote of ₹25,00,000 or more: Managing Director"
    else:
        band = "Manufactured, above 3%: Managing Director"
    return Approval(
        kind="discount", ref=deal.key,
        summary=summary or f"{pct:g}% discount for {cust.name} on {deal.key}",
        args={
            "deal": deal.key,
            "deal_title": deal.title,
            "customer": cust.name,
            "customer_contact": contact.name,
            "customer_email": contact.email,
            "stage": deal.stage,
            "list_value_inr": deal.value_inr,
            "discount_pct": pct,
            "discount_inr": off,
            "net_value_inr": deal.value_inr - off,
            "approval_band": band,
            "reason": why,
            **_who(requester or deal.owner),
        },
        status=status, note=note,
    )


def _leave(ctx: Any, ref: str, key: str, kind: str, days: int, start_in: int,
           balance: int, cover: str | None, summary: str | None = None,
           status: str = "pending", note: str | None = None) -> Approval:
    p = world.person(key)
    start = ctx.day(start_in)
    end = start + timedelta(days=days - 1)
    return Approval(
        kind="leave", ref=ref,
        summary=summary or f"{p.name}: {days} days {kind.lower()}",
        args={
            "leave_ref": ref,
            "employee": p.name,
            "title": p.title,
            "department": world.department(p.dept).name,
            "leave_type": kind,
            "from": day_label(start),
            "to": day_label(end),
            "days": days,
            "balance_after_days": balance,
            "manager": _manager_of(key),
            "cover": world.person(cover).name if cover else "Not needed",
            **_who(key),
        },
        status=status, note=note,
    )


def _week(ctx: Any, offset_weeks: int) -> str:
    start: date = ctx.day(7 * offset_weeks)
    return f"{day_label(start)} to {day_label(start + timedelta(days=5))}"


# ── The rows ─────────────────────────────────────────────────────────────

def _from_storylines(ctx: Any) -> list[Approval]:
    """One row for each ApprovalTarget of each storyline."""
    out: list[Approval] = []
    for story in world.STORYLINES:
        for t in story.approvals:
            if t.kind == "discount":
                deal = world.deal(t.ref)
                pct = round((t.amount_inr or 0) * 100 / deal.value_inr, 1)
                out.append(_discount(
                    ctx, deal, pct,
                    "Volume commitment of 4,000 pieces a month for 12 months. "
                    "Nilgiri asked for 6%. We offer 3%.",
                    summary=t.summary, requester=t.requested_by))
            elif t.kind == "purchase_order":
                sup = next(s for s in world.SUPPLIERS
                           if s.name.split()[0].lower() in t.summary.lower())
                lines = _STORY_PO_LINES.get(t.ref) or [
                    (t.summary, 1, "lot", t.amount_inr or 0)]
                out.append(_po(ctx, t.ref, sup.key, lines, t.requested_by,
                               f"For the {world.customer(story.customer).name} "
                               f"storyline ({story.deal}).", 10, summary=t.summary))
            elif t.kind == "credit_limit":
                cust = world.customer(t.ref)
                out.append(Approval(
                    kind="credit_limit", ref=t.ref, summary=t.summary,
                    args={
                        "customer": cust.name,
                        "customer_contact": cust.contact.name,
                        "customer_email": cust.contact.email,
                        "current_limit_inr": 6_00_000,
                        "new_limit_inr": t.amount_inr,
                        "current_terms_days": 30,
                        "new_terms_days": 60,
                        "approval_band": "Above ₹10,00,000 or above 45 days: "
                                         "Managing Director",
                        "deal": story.deal,
                        "reason": "Tungabhadra won the municipal tender. The PO "
                                  "comes this week if we accept 60-day credit.",
                        **_who(t.requested_by),
                    }))
            elif t.kind == "leave":
                out.append(_leave(ctx, t.ref, t.requested_by, "Earned leave", 3, 7,
                                  9, "ganesh", summary=t.summary))
            else:
                out.append(Approval(kind=t.kind, ref=t.ref, summary=t.summary,
                                    args={"amount_inr": t.amount_inr,
                                          **_who(t.requested_by)}))
    return out


#: The lines of the storyline POs, by PO number.
_STORY_PO_LINES: dict[str, list[tuple[str, int, str, int]]] = {
    "PO-7731": [("Spherical roller bearing 22220 E", 16, "pc", 11_800),
                ("Plummer block SNL 516", 16, "pc", 6_700)],
    "PO-7735": [("Triaxial vibration sensor, 10 kHz", 40, "pc", 4_600)],
}


def _buyers() -> list[str]:
    return [p.key for p in world.PEOPLE if p.dept == "procurement" and p.key != "harish"]


def _fill_pos(ctx: Any) -> list[Approval]:
    b = _buyers()
    return [
        _po(ctx, "PO-7732", "jsr-steel",
            [("EN8 bright bar, 40 mm", 2_400, "kg", 78),
             ("SS304 round bar, 60 mm", 650, "kg", 265)],
            b[0], "Bar stock for pump shafts and flange adaptors, next 4 weeks.", 6),
        _po(ctx, "PO-7733", "anvil-castings",
            [("Gearbox housing casting, EN-GJL-250", 760, "pc", 1_450)],
            "harish", "Castings for the gearbox housing order book, two months.", 12),
        _po(ctx, "PO-7734", "sharp-edge",
            [("Carbide insert CNMG 120408 (box of 10)", 150, "box", 2_950),
             ("Solid carbide end mill 12 mm, 4 flute", 60, "pc", 2_100)],
            b[1 % len(b)], "Tooling for the new 5-axis VMC and the quarter's consumption.", 5),
        _po(ctx, "PO-7736", "thermotreat",
            [("Induction hardening, spindle nose", 300, "pc", 420),
             ("Case carburising, pump shaft", 1_200, "pc", 95)],
            b[0], "Heat treatment for the December batches.", 9),
        _po(ctx, "PO-7737", "plateline",
            [("CRCA sheet, 2 mm", 4_500, "kg", 72)],
            b[2 % len(b)], "Sheet for the Deccan kiln seal and the guard enclosures.", 8),
        _po(ctx, "PO-7738", "hydropower-sys",
            [("Hydraulic power pack, 7.5 kW", 1, "set", 2_85_000)],
            "harish", "Power pack for the Tungabhadra filter press frames (DL-2044).", 15),
        _po(ctx, "PO-7739", "dynamo-motors",
            [("IE3 motor 22 kW 4-pole", 6, "pc", 84_000)],
            "vikram", "Trading stock: two cement plants asked for 22 kW motors.", 11),
        _po(ctx, "PO-7740", "swift-cargo",
            [("Truck, Hosur to Belagavi or Coimbatore, 9 t", 14, "trip", 18_500)],
            "manjunath", "December dispatch trips for Deccan and Nilgiri.", 3,
            status="applied", note="Approved by the MD on the Monday review."),
    ]


def _leave_people() -> list[str]:
    pool = [p.key for p in world.PEOPLE
            if p.manager not in (None, "owner") and p.key != "farhan"]
    return pool[::7][:8]


_LEAVE_PLAN = (
    # leave type, days, start offset, balance after, note for history
    ("Earned leave", 3, 4, 12),
    ("Sick leave", 4, 1, 4),
    ("Earned leave", 5, 10, 8),
    ("Casual leave", 3, 6, 3),
    ("Compensatory off", 3, 2, 0),
    ("Earned leave", 6, 14, 10),
    ("Paternity leave", 5, 3, 0),
    ("Earned leave", 4, 18, 6),
)


def _fill_leave(ctx: Any) -> list[Approval]:
    people = _leave_people()
    out = []
    for i, (key, (kind, days, start_in, balance)) in enumerate(zip(people, _LEAVE_PLAN, strict=True)):
        p = world.person(key)
        peers = [q.key for q in world.PEOPLE if q.manager == p.manager and q.key != key]
        status, note = "pending", None
        if i == 6:
            status, note = "applied", "Approved. Cover is in the shift plan."
        elif i == 7:
            status, note = ("rejected",
                            "Rejected: this falls in the month-end dispatch week. "
                            "Please move it by one week.")
        out.append(_leave(ctx, f"LV-{413 + i:04d}", key, kind, days, start_in,
                          balance, peers[0] if peers else None,
                          status=status, note=note))
    return out


def _fill_discounts(ctx: Any) -> list[Approval]:
    stages = ("Quotation sent", "Negotiation", "PO awaited")
    heroes = {s.deal for s in world.STORYLINES}
    deals = [d for d in world.DEALS if d.stage in stages and d.key not in heroes][:7]
    reasons = (
        "A competitor quoted 9% below our list price. The customer sent the quote.",
        "The customer pays 50% in advance.",
        "Annual rate contract for 12 months, with a monthly schedule.",
        "Aged stock: the item has sat in the warehouse for more than 9 months.",
        "The customer adds two more items to the order if we match the price.",
        "First order from a new plant of an existing customer.",
        "Repeat order. The customer asks for last year's price.",
    )
    out = []
    for i, deal in enumerate(deals):
        traded = all(sku.startswith("TRD-") for sku in deal.products)
        pct = float(11 + i % 4) if traded else float(4 + i % 3)
        status, note = "pending", None
        if i == 6:
            status, note = ("rejected",
                            "Rejected: the margin after this discount is below 18%. "
                            "Offer 5% with 50% advance.")
        out.append(_discount(ctx, deal, pct, reasons[i], status=status, note=note))
    return out


def _fill_overtime(ctx: Any) -> list[Approval]:
    plan = (
        ("OT-0901", "CNC bay, shift A", "ganesh", 8, 10,
         "Nilgiri caliper bracket sample batch and PPAP run (DL-2041)."),
        ("OT-0902", "Fabrication bay", "farhan", 5, 12,
         "Deccan kiln inlet seal must leave a week before the shutdown (DL-2042)."),
        ("OT-0903", "Fabrication bay, Sunday", "farhan", 4, 8,
         "Tungabhadra filter press frames, first two sets (DL-2044)."),
        ("OT-0904", "CNC bay, shift B", "ganesh", 6, 6,
         "Month-end dispatch of gearbox housings."),
    )
    out = []
    for i, (ref, team, sup, workers, hours, why) in enumerate(plan):
        cost = workers * hours * OT_RATE_INR
        status, note = ("applied", "Approved for this week only.") if i == 3 else ("pending", None)
        out.append(Approval(
            kind="overtime", ref=ref,
            summary=f"{team}: {workers} people x {hours} hours overtime",
            args={
                "team": team,
                "supervisor": world.person(sup).name,
                "workers": workers,
                "hours_each": hours,
                "week": _week(ctx, 1 if i < 3 else 0),
                "rate_inr_per_hour": OT_RATE_INR,
                "cost_inr": cost,
                "quarter_limit": "50 hours a worker. Nobody on this list goes past it.",
                "reason": why,
                **_who(sup),
            },
            status=status, note=note))
    return out


def _fill_capex(ctx: Any) -> list[Approval]:
    plan = (
        ("CPX-26-014", "Central coolant filtration unit for the CNC bay", 6_80_000,
         18, "suresh", "Coolant life goes from 3 to 9 months. Fewer tool breaks."),
        ("CPX-26-015", "Scanning probe upgrade for the CMM", 9_40_000, 24, "lakshmi",
         "The PPAP for Nilgiri needs a full profile report. Today we send it out."),
        ("CPX-26-016", "Fibre laser marking machine", 5_60_000, 20, "ramesh",
         "Two customers ask for part traceability marking from next quarter."),
    )
    return [Approval(
        kind="capex", ref=ref, summary=f"{ref}: {what}, ₹{inr(amount)}",
        args={
            "capex_ref": ref,
            "item": what,
            "amount_inr": amount,
            "payback_months": payback,
            "quotes": 3,
            "budget_line": f"Plant capex {world.COMPANY.city}",
            "approval_band": "Above ₹5,00,000: Managing Director",
            "reason": why,
            **_who(who),
        }) for ref, what, amount, payback, who, why in plan]


def _fill_ncr(ctx: Any) -> list[Approval]:
    qe = [p.key for p in world.PEOPLE if p.dept == "quality" and p.key != "lakshmi"]
    plan = (
        ("NCR-0318", "KPI-MP-103", 140, "Bore diameter 50.02 mm, limit 50.00 +0.015",
         "Use as is. The mating part has a 0.05 clearance. The customer agreed in writing."),
        ("NCR-0322", "KPI-FA-204", 6, "Paint thickness 52 microns, specification 60 minimum",
         "Use as is for indoor use. A top coat at the customer site adds 20 microns."),
        ("NCR-0325", "KPI-MP-102", 320, "Hardness 48 HRC, specification 50 to 55 HRC",
         "Waiver asked to ship 80 pieces now. Rework of the other 240 at Thermotreat."),
    )
    out = []
    for i, (ref, sku, qty, finding, ask) in enumerate(plan):
        prod = world.product(sku)
        out.append(Approval(
            kind="ncr_waiver", ref=ref,
            summary=f"{ref}: concession for {qty} x {prod.name}",
            args={
                "ncr": ref,
                "part": f"{prod.sku} {prod.name}",
                "quantity": qty,
                "finding": finding,
                "request": ask,
                "safety_critical": False,
                "approval_band": "Ships to a customer: customer concession, then "
                                 "Managing Director",
                **_who(qe[i % len(qe)] if qe else "lakshmi"),
            }))
    return out


def _fill_credit(ctx: Any) -> list[Approval]:
    plain = [c for c in world.CUSTOMERS if not c.hero]
    picks = (plain[0], plain[5])
    plan = ((8_00_000, 12_00_000, 30, 45), (5_00_000, 7_50_000, 30, 60))
    out = []
    for cust, (old, new, old_days, new_days) in zip(picks, plan, strict=True):
        out.append(Approval(
            kind="credit_limit", ref=cust.key,
            summary=f"Raise {cust.name} credit to ₹{inr(new)}, {new_days} days",
            args={
                "customer": cust.name,
                "customer_contact": cust.contact.name,
                "customer_email": cust.contact.email,
                "current_limit_inr": old,
                "new_limit_inr": new,
                "current_terms_days": old_days,
                "new_terms_days": new_days,
                "approval_band": "Above ₹10,00,000 or above 45 days: Managing Director",
                "reason": "Paid on time for 4 quarters. The order book for next "
                          "quarter is twice this quarter's.",
                **_who("anita"),
            }))
    return out


def _fill_travel(ctx: Any) -> list[Approval]:
    sw = [p.key for p in world.PEOPLE if p.dept == "software"][:2]
    st = [p.key for p in world.PEOPLE if p.dept == "sales_trading"][:1]
    plan = (
        ("TR-0091", "arvind", "Pune, Sahyadri Pharma Machines", 4, 38_000,
         "Fit the pilot sensors on 12 spindles with two engineers.",
         [world.person(k).name for k in sw], "pending", None),
        ("TR-0092", st[0] if st else "vikram", "Belagavi, Deccan Cement Works", 2,
         27_500, "Check the bearing stock list with the Deccan maintenance team.",
         [], "applied", "Approved. Book the train, not the flight."),
    )
    return [Approval(
        kind="travel_advance", ref=ref,
        summary=f"Travel advance ₹{inr(amount)}: {where}",
        args={
            "trip": where,
            "from": day_label(ctx.day(8)),
            "days": days,
            "advance_inr": amount,
            "travellers": [world.person(who).name, *team],
            "purpose": why,
            "approval_band": "Advance above ₹25,000: approval queue",
            **_who(who),
        },
        status=status, note=note,
    ) for ref, who, where, days, amount, why, team, status, note in plan]


def build(ctx: Any) -> list[Approval]:
    """Every row of the slice, the storyline rows first. Pure: no I/O."""
    rows = [
        *_from_storylines(ctx),
        *_fill_pos(ctx),
        *_fill_leave(ctx),
        *_fill_discounts(ctx),
        *_fill_overtime(ctx),
        *_fill_capex(ctx),
        *_fill_ncr(ctx),
        *_fill_credit(ctx),
        *_fill_travel(ctx),
    ]
    keys = [r.key for r in rows]
    if len(keys) != len(set(keys)):
        raise ValueError("two approval rows share a key")
    for r in rows:
        if r.kind not in PREFIX:
            raise ValueError(f"unknown approval kind {r.kind!r}")
        check_fictional(json.dumps(r.payload(), ensure_ascii=False))
    return rows


def row_ids(ctx: Any, rows: list[Approval] | None = None) -> list[str]:
    return [str(ctx.sid("approval", r.key)) for r in (rows if rows is not None else build(ctx))]


# ── seed / reset / verify ────────────────────────────────────────────────

_INSERT = (
    "INSERT INTO pending_actions (id, organization_id, actor, action, target, "
    "payload, authority, destructive, disposition, status, reviewed_by, "
    "reviewed_at, created_at) VALUES "
    "(%s, %s, %s, %s, %s, %s::jsonb, %s, true, %s, %s, %s, %s, %s)"
)
_DELETE = "DELETE FROM pending_actions WHERE organization_id = %s AND id = ANY(%s::uuid[])"


def _times(rows: list[Approval], now: datetime) -> list[tuple[datetime, datetime | None]]:
    """created_at and reviewed_at of each row, over the last 10 days."""
    out = []
    pending = decided = 0
    for r in rows:
        if r.status == "pending":
            created = now - timedelta(minutes=25 + pending * 397)
            pending += 1
            out.append((created, None))
        else:
            created = now - timedelta(minutes=2_900 + decided * 1_510)
            decided += 1
            out.append((created, created + timedelta(minutes=185)))
    return out


def seed(ctx: Any) -> dict[str, int]:
    """Replace this slice's rows in the bound org, in one transaction."""
    guard_org(ctx)
    rows = build(ctx)
    ids = row_ids(ctx, rows)
    org = str(ctx.org_id)
    now = datetime.now(UTC)
    with ctx.conn.transaction():
        ctx.conn.execute(_DELETE, (org, ids))
        for r, rid, (created, reviewed) in zip(rows, ids, _times(rows, now), strict=True):
            if r.action not in ACTIONS:  # pragma: no cover - a guard
                raise RuntimeError(f"action {r.action!r} is not allowed")
            ctx.conn.execute(_INSERT, (
                rid, org, r.actor, r.action, r.target,
                json.dumps(r.payload(), ensure_ascii=False),
                AUTHORITY, DISPOSITION, r.status,
                world.OWNER.email if reviewed else None, reviewed, created,
            ))
    pending = sum(1 for r in rows if r.status == "pending")
    print(f"  approvals: {len(rows)} rows ({pending} pending)")
    return {"approvals": len(rows), "approvals_pending": pending}


def reset(ctx: Any) -> None:
    """Delete exactly this slice's rows (by their sid ids) in the bound org."""
    guard_org(ctx)
    ctx.conn.execute(_DELETE, (str(ctx.org_id), row_ids(ctx)))


def verify(ctx: Any) -> dict[str, int]:
    total, pending, decided = ctx.conn.execute(
        "SELECT count(*), count(*) FILTER (WHERE status = 'pending'), "
        "count(*) FILTER (WHERE status IN ('applied', 'rejected')) "
        "FROM pending_actions WHERE organization_id = %s AND id = ANY(%s::uuid[])",
        (str(ctx.org_id), row_ids(ctx)),
    ).fetchone()
    return {"approvals": int(total), "approvals_pending": int(pending),
            "approvals_decided": int(decided)}

