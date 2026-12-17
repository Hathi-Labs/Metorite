"""S1 work: the projects, tasks, My Tasks lens and calendar of Kaveri.

Everything goes through the gateway as the OWNER (Ishaan), the same routes
that the app uses (``seed_demo.seed_projects`` and ``seed_my_tasks`` are the
pattern). Comments go in as the member who wrote them, always an assignee
of that task. Volume comes from templates in code, never from a random
number, so two runs give the same rows. Every date counts from ``ctx.anchor``
(the Monday of the run week) or from ``ctx.today`` (:func:`today_shift`). No
date is hard-coded.

What it writes:

* the three spaces of ``world.SPACES``, each with two custom statuses;
* the six projects of ``world.PROJECTS`` and ten more of this module, about
  250 tasks with statuses, importance, tags, estimates, assignees and
  descriptions, and about 300 comments;
* the storyline tasks of ``world.STORYLINES`` in the project of their
  customer, due before the close of their deal;
* sixteen team tasks for the OWNER, due from two days before the run day to
  six days after it, so My Day has rows on each of those days;
* the OWNER's own lens: about 160 calendar blocks on each working day from
  ``anchor - 28`` to ``anchor + 13`` (Monday to Saturday), next actions with
  contexts, an inbox, waiting items on named members and someday items.

Idempotency (the scheme):

1. ``run.py`` calls ``reset`` and then ``seed``. ``seed`` calls ``reset``
   too, so a direct call of ``seed`` is also safe. After the reset of
   ``run.py``, that second reset finds no space and no title, and deletes
   nothing.
2. ``reset`` deletes, by SQL in the bound tenant only (every statement names
   ``organization_id = ctx.org_id``), the root spaces whose names are in
   ``world.SPACES`` and that the OWNER made. It deletes their tasks first,
   then the spaces. The cascade takes the sub-projects, statuses, comments,
   assignees and overlays.
3. In the OWNER's personal project it deletes only the tasks whose title is
   in :func:`personal_titles` and that the OWNER made. It never deletes the
   personal project, and never a row of another member or organization.

The gateway gives each row a server id, so a ``ctx.sid`` id is not possible
here. The names and titles above are the identity.

Side effects on the stack (checked in the handlers): a task create or an
assignment writes a bell row (``pm_notifications``) and plans one
``web_push`` outbox row for each assignee (``reach/interrupt_push``). The
push goes only to a registered device, and a seeded member has none. A
comment writes a bell row only. No route sends mail. ``emit`` feeds the
workflow triggers of the org, and the demo org has no workflow.
"""

from __future__ import annotations

import hashlib
from contextlib import nullcontext
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Any

IST = timezone(timedelta(hours=5, minutes=30))

#: The durable mark of every space, project and task that this module makes:
#: ``pm_projects.source`` and ``pm_tasks.source`` (a client source of
#: ``core.CLIENT_TASK_SOURCES``). ``reset`` requires it as well as the name.
SOURCE = "import"

# ── Adapter: the only names this module takes from S0 ────────────────────
# world: OWNER, PEOPLE, SPACES, PROJECTS (key, name, space, lead, members,
#        customer, description), STORYLINES (key, customer, deal,
#        task_titles), CUSTOMERS (key, name, hero), SUPPLIERS (name),
#        person(key), customer(key), deal(key).close_offset,
#        department(key).head.
# ctx:   api.call(method, path, as_=email, json=...), conn (tenant bound),
#        org_id, anchor (a Monday).


def _world():
    from . import world

    return world


def _owner(world) -> str:
    return world.OWNER.email


def _call(ctx, method: str, path: str, as_: str, **kw) -> Any:
    return ctx.api.call(method, path, as_=as_, **kw)


# ── Small helpers ────────────────────────────────────────────────────────


def _h(*parts: object) -> int:
    """A stable hash. ``hash()`` changes from run to run, and this must not."""
    raw = "|".join(str(p) for p in parts).encode("utf-8")
    return int.from_bytes(hashlib.sha256(raw).digest()[:8], "big")


def _day(ctx, offset: int) -> date:
    return ctx.anchor + timedelta(days=offset)


def _at(ctx, offset: int, hh: int, mm: int = 0) -> datetime:
    d = _day(ctx, offset)
    return datetime(d.year, d.month, d.day, hh, mm, tzinfo=IST)


def ymd(day: date) -> str:
    """A due time of 18:00 IST, as ``seed_demo.ymd``. A bare date reads as
    midnight, so a task due today would show as overdue all day."""
    return f"{day.isoformat()}T18:00:00+05:30"


def today_shift(ctx) -> int:
    """Days from the anchor Monday to the run day (0 to 6).

    Team task due dates and the done blocks count from the run day. The
    calendar weeks and the storyline dates count from the anchor, as the
    deals of ``world`` do.
    """
    today = getattr(ctx, "today", None) or ctx.anchor
    return max(0, min(6, (today - ctx.anchor).days))


def _tx(conn):
    tx = getattr(conn, "transaction", None)
    return tx() if callable(tx) else nullcontext()


# ── The spaces ───────────────────────────────────────────────────────────


@dataclass(frozen=True)
class SpaceMeta:
    prefix: str
    lead: str  # person key
    description: str
    #: (name, colour, category, position). Colours are of ``skill_projects.hues``.
    statuses: tuple[tuple[str, str, str, int], ...]


SPACE_META = {
    "Plant Ops": SpaceMeta(
        "OPS", "ramesh",
        "The Hosur plant: CNC, fabrication, assembly, quality and maintenance.",
        (("QC hold", "amber", "in_progress", 35),
         ("Waiting for material", "red", "in_progress", 36)),
    ),
    "Customer Projects": SpaceMeta(
        "CPJ", "kavya",
        "Engineered orders and pilots for named customers.",
        (("Customer review", "violet", "in_progress", 35),
         ("Awaiting customer PO", "amber", "todo", 25)),
    ),
    "Trading Desk": SpaceMeta(
        "TRD", "vikram",
        "Bearings, motors, valves and MRO supplies, with dispatch and the dealer portal.",
        (("Awaiting customer PO", "amber", "todo", 25),
         ("Ready to dispatch", "blue", "in_progress", 35)),
    ),
}


def _space_meta(name: str) -> SpaceMeta:
    if name in SPACE_META:
        return SPACE_META[name]
    prefix = "".join(w[0] for w in name.split()).upper()[:4] or "SP"
    return SpaceMeta(prefix, "owner", name, ())


# ── The projects ─────────────────────────────────────────────────────────


@dataclass(frozen=True)
class ProjectSpec:
    key: str
    name: str
    space: str
    lead: str
    members: tuple[str, ...]
    customer: str | None
    description: str


#: Extra projects of this module, on top of ``world.PROJECTS``. Members are
#: rules over ``world.PEOPLE`` (department, manager or title words), so a
#: change of names in the world does not break them.
#: key, name, space, lead, (depts, managers, title words), customer, description
_EXTRA_PROJECTS = (
    ("pj-cnc-line2", "CNC machining cell, Line 2", "Plant Ops", "ganesh",
     ((), ("ganesh",), ()), None,
     "Daily output, cycle time and first-pass yield of the six CNC machines on Line 2."),
    ("pj-fabrication", "Fabrication shop", "Plant Ops", "farhan",
     ((), ("farhan",), ()), None,
     "Cutting, bending, welding and painting of frames, guards and enclosures."),
    ("pj-gearbox-assembly", "Gearbox assembly line", "Plant Ops", "suresh",
     ((), (), ("assembly", "planning", "painter")), None,
     "Final assembly, run-in test and packing of the GB series gearboxes."),
    ("pj-tpm", "Maintenance and TPM", "Plant Ops", "prakash",
     ((), ("suresh",), ("maintenance",)), None,
     "Preventive maintenance, breakdown analysis and autonomous maintenance."),
    ("pj-iot-platform", "Machine monitoring and ERP integration", "Plant Ops", "arvind",
     (("software",), (), ()), None,
     "Our own monitoring app on the shop floor, and the link to the ERP."),
    ("pj-tungabhadra-frames", "Tungabhadra filter press frames", "Customer Projects",
     "kavya", (("sales_projects",), (), ("welder",)), "tungabhadra",
     "24 filter press frames and the valve package for the municipal plant."),
    ("pj-bearings-motors", "Bearings, motors and drives", "Trading Desk", "vikram",
     (("sales_trading",), (), ()), None,
     "Quotes, stock and margins for the bearings, motors and drives lines."),
    ("pj-valves-mro", "Valves and MRO orders", "Trading Desk", "harish",
     (("procurement",), (), ()), None,
     "Valve enquiries, MRO rate contracts and the purchase side of trading."),
    ("pj-dispatch", "Dispatch and logistics", "Trading Desk", "manjunath",
     (("stores",), (), ()), None,
     "Transport, packing, e-way bills and proof of delivery for every order."),
    ("pj-dealer-portal", "Dealer portal", "Trading Desk", "arvind",
     (("software",), (), ("key account",)), None,
     "A portal where dealers check stock, place orders and track dispatch."),
)


def _team(world, lead: str, depts, managers, words, cap: int = 6) -> tuple[str, ...]:
    out = [lead]
    for p in world.PEOPLE:
        t = p.title.lower()
        if (p.dept in depts or p.manager in managers
                or any(w in t for w in words)) and p.key not in out:
            out.append(p.key)
    return tuple(out[:cap])


def _lead_or(world, key: str, fallback: str) -> str:
    try:
        world.person(key)
        return key
    except KeyError:
        return fallback


def projects(world) -> list[ProjectSpec]:
    """``world.PROJECTS`` first, then the extra projects of this module."""
    out = [ProjectSpec(p.key, p.name, p.space, p.lead, tuple(p.members),
                       p.customer, p.description) for p in world.PROJECTS]
    known = {p.key for p in out}
    for key, name, space, lead, rule, cust, desc in _EXTRA_PROJECTS:
        if key in known or space not in world.SPACES:
            continue
        lead = _lead_or(world, lead, world.department("production").head)
        out.append(ProjectSpec(key, name, space, lead,
                               _team(world, lead, *rule), cust, desc))
    return out


# ── Task titles ──────────────────────────────────────────────────────────

#: Fixed titles of each project. A project of the world that is not here
#: takes GENERIC_TITLES.
TITLES: dict[str, tuple[str, ...]] = {
    "pj-vmc-commission": (
        "Foundation and levelling for the 5-axis VMC",
        "Power supply and earthing check for the VMC",
        "Unpack and inspect the machine against the packing list",
        "Laser alignment and ballbar test",
        "Install the chiller and coolant system",
        "Trial cut on an aluminium test block",
        "Trial cut on the KPI-MP-101 housing in cast iron",
        "Train two operators on the 5-axis controls",
        "Post-processor setup for 5-axis CAM",
        "Receive the tool holder and probe kit",
        "Safety guarding and interlock sign-off",
        "Final acceptance with the machine supplier",
    ),
    "pj-iso-audit": (
        "Close last year's minor finding on calibration records",
        "Update the quality manual to the current revision",
        "Internal audit of production and stores",
        "Internal audit of purchase and HR",
        "Management review meeting minutes",
        "Customer satisfaction survey summary",
        "Training records check for all operators",
        "Supplier evaluation records for the year",
        "Retire obsolete work instructions",
        "Corrective action log review",
        "Audit plan and auditor hosting schedule",
        "Mock audit walk-through with each department",
    ),
    "pj-nilgiri-ppap": (
        "Process flow diagram for the caliper bracket",
        "PFMEA for the bracket machining line",
        "Control plan for the caliper bracket",
        "Fixture for the bracket OP10 and OP20",
        "Gauge R&R on the bracket bore gauge",
        "Capacity study for 4,000 brackets a month",
        "Material certificates for the sample batch",
        "Dimensional report for five samples",
        "Packaging proposal for the brackets",
        "Initial process study (Cpk) on the critical bores",
        "Part submission warrant draft",
        "Customer visit to the Hosur plant",
    ),
    "pj-deccan-shutdown": (
        "Site measurement of the kiln inlet seal",
        "Material order for the seal frame plates",
        "Cutting and rolling of the seal segments",
        "Welding of the seal frame",
        "Stress relieving of the welded frame",
        "Machining of the seal mounting faces",
        "Painting and marking of the segments",
        "Trial assembly at the Hosur yard",
        "Bearing kit packing list for the shutdown",
        "Installation method statement for the site",
        "Site supervisor deputation plan",
        "Shutdown day plan with the Deccan maintenance team",
    ),
    "pj-sahyadri-iot": (
        "Pilot scope document for 12 spindles",
        "Sensor mounting bracket design",
        "Edge gateway configuration for the pilot",
        "Network survey at the Sahyadri plant",
        "Vibration threshold tuning",
        "Live dashboard for spindle health",
        "Alert rules for spindle overload",
        "Weekly pilot report template",
        "Data privacy note for the customer",
        "Training session for the Sahyadri maintenance team",
        "Pilot success criteria sign-off",
        "Commercial proposal for the other two plants",
    ),
    "pj-trading-q4": (
        "Clear aged bearing stock older than 180 days",
        "Distributor incentive scheme for the quarter",
        "Weekly sales review with the trading team",
        "Motor price revision letter to customers",
        "Target versus actual dashboard for trading",
        "Top 20 customer visit plan",
        "Collect overdue payments above 90 days",
        "Combo offer: motor plus VFD",
        "Stock check of fast-moving bearings",
        "Credit limit review for trading customers",
        "Quarter-end dispatch plan",
        "Lost order analysis for the quarter",
    ),
    "pj-cnc-line2": (
        "Spindle vibration check on VMC-03",
        "Prove out the CAM program for the gearbox housing",
        "Cut the flange OP20 cycle time from 6.5 to 5 minutes",
        "Tool life study for carbide inserts on HMC-01",
        "Replace the way covers on CNC lathe L-07",
        "Fixture redesign for the pump body OP10",
        "First article inspection for shaft batch 2214",
        "Coolant concentration log for Line 2",
        "Train the second shift on probe cycles",
        "Chip conveyor jam on VMC-05",
    ),
    "pj-fabrication": (
        "Weld procedure qualification for MS base frames",
        "Plasma cutting nesting plan for 10 mm plates",
        "Fit-up jig for conveyor side frames",
        "Fume extraction duct repair in bay 3",
        "Powder coating thickness audit",
        "Welder certification renewals for three welders",
        "Scrap reduction on sheet-metal guards",
        "Press brake die change checklist",
        "Paint booth filter replacement",
        "Rework 12 skid frames with weld porosity",
    ),
    "pj-gearbox-assembly": (
        "Line balancing for the GB-200 gearbox",
        "Torque audit on final assembly station 4",
        "Poka-yoke for oil seal orientation",
        "Run-in test bench calibration",
        "Kanban bins for fasteners at stations 1 to 6",
        "Noise test rejects: root cause",
        "Update the work instructions for GB-350",
        "Shift handover board for the assembly line",
        "Pilot build of 20 GB-120 units",
        "Paint touch-up area layout",
    ),
    "pj-tpm": (
        "Preventive maintenance plan for the Line 2 machines",
        "Air compressor leak survey",
        "Replace the hydraulic hoses on the 200 t press",
        "Reorder level for spare spindle bearings",
        "Autonomous maintenance step 2 on the assembly line",
        "MTBF and MTTR report for the month",
        "DG set load test",
        "Thermography of the main LT panel",
        "Lubrication chart for the fabrication bay",
        "Overhead crane annual inspection",
    ),
    "pj-iot-platform": (
        "Install the edge gateway on VMC-03 and VMC-05",
        "OEE dashboard: fix the availability calculation",
        "Downtime reason codes with the plant team",
        "Spindle load alerts in the monitoring app",
        "Shift report PDF for the plant head",
        "MQTT broker upgrade",
        "Energy meter integration for Line 2",
        "Sync the item master from the ERP every hour",
        "GST invoice export check",
        "Stock ledger reconciliation script",
    ),
    "pj-tungabhadra-frames": (
        "Read the tender drawings for the filter press frames",
        "Bill of materials for 24 frames",
        "Steel plate booking with the supplier",
        "Welding procedure for the frame joints",
        "Third-party inspection agency booking",
        "Valve package selection for the filter press",
        "Hydro test plan for the manifold",
        "Paint specification check: epoxy system",
        "Delivery schedule in three lots",
        "Erection support quote",
        "Drawing approval from the consultant",
        "Performance bank guarantee draft",
    ),
    "pj-bearings-motors": (
        "Quote taper roller bearings for a sugar mill",
        "Restock 6205-2RS deep groove ball bearings",
        "Distributor margin review for bearings",
        "Counterfeit check on the last import lot of bearings",
        "IE3 motor price revision from the principal",
        "VFD commissioning support at a pump house",
        "Stock plan for 7.5 kW and 11 kW motors",
        "Warranty claim for a burnt 15 kW motor",
        "Coupling selection guide for the sales team",
        "Monthly sales forecast for bearings and motors",
    ),
    "pj-valves-mro": (
        "Add SS316 sizes to the ball valve range",
        "Pressure test certificate for the gate valve lot",
        "Actuated valve package for a dairy plant",
        "Rate contract renewal for MRO consumables",
        "Reorder alerts for the top 50 MRO items",
        "Safety shoes and PPE bulk order",
        "Onboard two new fastener suppliers",
        "Remove duplicate item codes from the MRO catalogue",
        "Return the rejected lot of check valves",
        "Price list for solenoid valves",
    ),
    "pj-dispatch": (
        "Transporter rate contract for the Chennai route",
        "E-way bill process check",
        "Packing standard for export gearboxes",
        "Loading bay schedule for next week",
        "Damaged-in-transit claim follow-up",
        "Courier tie-up for urgent spares",
        "On-time delivery report for the month",
        "Pallet and crate stock plan",
        "Returnable packaging tracker",
        "Forklift operator refresher training",
    ),
    "pj-dealer-portal": (
        "Dealer login with OTP",
        "Order tracking page for dealers",
        "Stock availability widget",
        "Bulk order upload from Excel",
        "Dealer onboarding form",
        "Price list download by dealer tier",
        "Mobile layout fixes",
        "Usage analytics for the dealer portal",
        "Security review before launch",
        "Feedback session with five dealers",
    ),
}

#: Three more titles for each extra project, each with one customer or
#: supplier from the world.
TEMPLATES: dict[str, tuple[str, ...]] = {
    "pj-cnc-line2": ("Machine 500 flanges for {customer}",
                     "Setup sheet for the {customer} shaft order",
                     "Rework of oversize bores on {customer} housings"),
    "pj-fabrication": ("Fabricate 24 base frames for {customer}",
                       "Cut list for the {customer} enclosure order",
                       "Weld inspection report for {customer}"),
    "pj-gearbox-assembly": ("Assemble 40 GB-200 gearboxes for {customer}",
                            "Pack and label the gearbox order for {customer}",
                            "Noise complaint from {customer}: tear-down"),
    "pj-tpm": ("AMC renewal with {supplier}",
               "Spares order to {supplier}",
               "Service visit report from {supplier}"),
    "pj-iot-platform": ("Connect the {customer} test rig to the monitoring app",
                        "OEE report for the {customer} plant visit",
                        "Map the {customer} price list in the ERP"),
    "pj-bearings-motors": ("Quote a bearings kit for {customer}",
                           "Quote motors and VFDs for {customer}",
                           "Follow up the PO from {customer}"),
    "pj-valves-mro": ("Technical offer for the {customer} valve enquiry",
                      "Chase {supplier} for a delayed shipment",
                      "MRO order for {customer}"),
    "pj-dispatch": ("Dispatch plan for the {customer} order",
                    "Proof of delivery for {customer}",
                    "Credit note request to {supplier}"),
    "pj-dealer-portal": ("Dealer portal demo for {customer}",
                         "Credit limit display for {customer}",
                         "Onboard {customer} as a pilot dealer"),
}

GENERIC_TITLES = (
    "Kick-off meeting and scope note", "Resource plan for the next month",
    "Risk list and owners", "Weekly status report", "Budget check",
    "Vendor quotes comparison", "Drawing and document register",
    "Customer update call", "Quality checkpoint", "Close-out report",
)

#: Tags by project, plus a tag for a word in the title.
PROJECT_TAG = {
    "pj-vmc-commission": "capex", "pj-iso-audit": "iso-9001",
    "pj-nilgiri-ppap": "ppap", "pj-deccan-shutdown": "shutdown",
    "pj-sahyadri-iot": "iot-pilot", "pj-trading-q4": "q4-target",
    "pj-cnc-line2": "cnc", "pj-fabrication": "fabrication",
    "pj-gearbox-assembly": "assembly", "pj-tpm": "maintenance",
    "pj-iot-platform": "software", "pj-tungabhadra-frames": "tender",
    "pj-bearings-motors": "bearings", "pj-valves-mro": "mro",
    "pj-dispatch": "dispatch", "pj-dealer-portal": "dealer-portal",
}
WORD_TAGS = (
    ("quote", "quote"), ("po ", "po"), ("safety", "safety"), ("audit", "audit"),
    ("train", "training"), ("weld", "welding"), ("inspect", "quality"),
    ("ppap", "quality"), ("cost", "cost"), ("stock", "inventory"),
    ("dispatch", "dispatch"), ("customer", "customer"), ("erp", "erp"),
)


def _customers(world) -> list[Any]:
    """The customers that templates name: the plain ones, not the heroes."""
    plain = [c for c in world.CUSTOMERS if not getattr(c, "hero", False)]
    return plain or list(world.CUSTOMERS)


def project_titles(world, spec: ProjectSpec, index: int) -> list[str]:
    titles = list(TITLES.get(spec.key, GENERIC_TITLES))
    custs = _customers(world)
    sups = list(world.SUPPLIERS)
    for k, tpl in enumerate(TEMPLATES.get(spec.key, ())):
        c = custs[(index * 3 + k) % len(custs)].name if custs else "a customer"
        s = sups[(index * 2 + k) % len(sups)].name if sups else "a supplier"
        titles.append(tpl.format(customer=c, supplier=s))
    return list(dict.fromkeys(titles))


# ── Task attributes ──────────────────────────────────────────────────────


@dataclass
class TaskPlan:
    project: str  # project key
    title: str
    status: str  # a status name
    due: int | None  # day offset from the anchor
    importance: int
    estimate: int
    tags: tuple[str, ...]
    assignees: tuple[str, ...]  # emails
    description: str | None = None
    comments: int = 0


IMPORTANCE = (3, 3, 2, 2, 2, 1, 1, 1, 0, 0)
ESTIMATES = (30, 60, 90, 120, 180, 240, 360, 480, 720, 960)


def _status_and_due(h: int, customs: tuple[str, ...]) -> tuple[str, int | None]:
    bucket, rest = h % 100, h // 100
    if bucket < 28:
        return "Done", -(2 + rest % 26)
    if bucket < 50:
        return "In progress", -2 + rest % 12
    if bucket < 60 and customs:
        return customs[rest % len(customs)], -3 + rest % 10
    if bucket < 80:
        return "To do", 3 + rest % 19
    return "Backlog", (None if rest % 3 == 0 else 15 + rest % 30)


def _tags(spec_key: str, title: str) -> tuple[str, ...]:
    out = [PROJECT_TAG.get(spec_key, "general")]
    low = f"{title.lower()} "
    for word, tag in WORD_TAGS:
        if word in low and tag not in out:
            out.append(tag)
            break
    return tuple(out)


def _description(spec: ProjectSpec, title: str, lead_name: str) -> str:
    return (
        f"{title}. This is part of {spec.name}. {spec.description} "
        f"{lead_name} leads the project and reviews the result. Put the "
        "drawings, test reports and photos on this task, and say in a comment "
        "when it is ready for review."
    )


def plan_tasks(world, specs: list[ProjectSpec], shift: int = 0) -> list[TaskPlan]:
    """The generated tasks of every project, without the OWNER's own.

    ``shift`` is :func:`today_shift`. A due date counts from the run day, so a
    run late in the week does not make the whole board overdue.
    """
    out: list[TaskPlan] = []
    for index, spec in enumerate(specs):
        customs = tuple(s[0] for s in _space_meta(spec.space).statuses)
        team = [world.person(k) for k in spec.members] or [world.person(spec.lead)]
        lead_name = world.person(spec.lead).name
        for title in project_titles(world, spec, index):
            h = _h(spec.key, title)
            status, due = _status_and_due(h, customs)
            due = None if due is None else due + shift
            pick = (h // 23) % len(team)
            who = [team[pick].email]
            if (h // 19) % 3 == 0 and len(team) > 1:
                who.append(team[(pick + 1) % len(team)].email)
            imp = IMPORTANCE[(h // 13) % 10]
            if status in ("Done", "In progress") or status in customs:
                n_comments = 1 + (h // 29) % 3
            else:
                n_comments = 1 if (h // 29) % 4 == 0 else 0
            out.append(TaskPlan(
                project=spec.key, title=title, status=status, due=due,
                importance=imp, estimate=ESTIMATES[(h // 17) % 10],
                tags=_tags(spec.key, title), assignees=tuple(who),
                description=_description(spec, title, lead_name) if imp == 3 else None,
                comments=n_comments,
            ))
    return out


def plan_storyline_tasks(world, specs: list[ProjectSpec]) -> list[TaskPlan]:
    """Each storyline task in the project of its customer, due before the
    close of its deal (``Deal.close_offset``). The deal owner is the first
    assignee."""
    by_customer = {s.customer: s for s in specs if s.customer}
    owner = _owner(world)
    out = []
    for story in world.STORYLINES:
        spec = by_customer.get(story.customer)
        if spec is None:
            continue
        cust = world.customer(story.customer)
        close = world.deal(story.deal).close_offset
        n = len(story.task_titles)
        end = max(3, min(close, 14))
        team = [world.person(k) for k in spec.members]
        for i, title in enumerate(story.task_titles):
            due = end - 2 * (n - 1 - i) - 1
            status = "Done" if due < -2 else ("In progress" if due <= 7 else "To do")
            person = team[(i + 1) % len(team)] if len(team) > 1 else team[0]
            # The deal owner leads each task of the storyline, so the first
            # assignee is the member whom the CRM shows on the deal.
            who = [world.person(world.deal(story.deal).owner).email]
            if 0 <= due <= 6:
                who.append(owner)
            who.append(person.email)
            who = list(dict.fromkeys(who))
            out.append(TaskPlan(
                project=spec.key, title=title, status=status, due=due,
                importance=3, estimate=ESTIMATES[3 + i % 4],
                tags=(PROJECT_TAG.get(spec.key, "customer"), story.deal.lower(),
                      "key-account"),
                assignees=tuple(who),
                description=(
                    f"{title}. Customer: {cust.name}. Deal {story.deal}. "
                    f"{story.summary} Keep the deal owner in the loop on every step."
                ),
                comments=2,
            ))
    return out


#: The OWNER's team tasks, so My Day has rows on the run day and each of the
#: six days after it.
#: title, project key, day offset, status
OWNER_TASKS = (
    ("Approve the capex note for a second HMC", "pj-cnc-line2", -2, "In progress"),
    ("Reply to the auditor on calibration records", "pj-iso-audit", -1, "To do"),
    ("Approve the VMC-03 spindle rebuild quote", "pj-cnc-line2", 0, "To do"),
    ("Sign off the GB-200 line balancing plan", "pj-gearbox-assembly", 0, "In progress"),
    ("Review the 8D for the bore diameter NCR", "pj-iso-audit", 1, "To do"),
    ("Approve the transporter rate contract", "pj-dispatch", 1, "In progress"),
    ("Decide IE3 motor stocking levels", "pj-bearings-motors", 2, "To do"),
    ("Review the dealer portal launch checklist", "pj-dealer-portal", 2, "In progress"),
    ("Approve the preventive maintenance budget", "pj-tpm", 3, "To do"),
    ("Sign off the 5-axis VMC acceptance plan", "pj-vmc-commission", 3, "In progress"),
    ("Review bearings distributor margins", "pj-bearings-motors", 4, "To do"),
    ("Approve the welder certification renewals", "pj-fabrication", 4, "In progress"),
    ("Review the OEE pilot results with the plant head", "pj-iot-platform", 5, "To do"),
    ("Approve the valve principal visit agenda", "pj-valves-mro", 5, "In progress"),
    ("Sign off the MRO rate contract renewal", "pj-valves-mro", 6, "To do"),
    ("Review the weekly on-time delivery report", "pj-dispatch", 6, "In progress"),
)


def plan_owner_tasks(world, specs: list[ProjectSpec], shift: int = 0) -> list[TaskPlan]:
    """The OWNER's team tasks, due from two days before the run day to six
    days after it. ``shift`` is :func:`today_shift`."""
    keys = {s.key: s for s in specs}
    owner = _owner(world)
    out = []
    for i, (title, pkey, due, status) in enumerate(OWNER_TASKS):
        spec = keys.get(pkey)
        if spec is None:
            continue
        lead = world.person(spec.lead)
        out.append(TaskPlan(
            project=pkey, title=title, status=status, due=due + shift,
            importance=3 if i % 3 == 0 else 2, estimate=ESTIMATES[1 + i % 4],
            tags=(PROJECT_TAG.get(pkey, "general"), "md-review"),
            assignees=(owner, lead.email) if lead.email != owner else (owner,),
            description=_description(spec, title, lead.name),
            comments=1,
        ))
    return out


# ── Comments ─────────────────────────────────────────────────────────────

COMMENTS_OPEN = (
    "Started on this today. First results by tomorrow evening.",
    "Material is in stores. Setting up the job on the second shift.",
    "Spoke to the customer. They are fine with the revised date.",
    "Half done. Waiting for the gauge from the calibration lab.",
    "Drawings checked against the latest revision. No change needed.",
    "Need one more day: the machine was down for two hours this morning.",
    "Shared the draft with the lead for a quick look.",
    "Trial run went well. Will run the full lot after QC clears the first piece.",
    "Supplier confirmed dispatch for Thursday. I will track it.",
    "Updated the sheet with today's numbers.",
    "Found a small gap in the plan. Added a step for the final check.",
    "Booked the slot with the stores team for the issue of material.",
)
COMMENTS_HOLD = (
    "On hold until the inspection report comes back.",
    "Holding this: the customer has not confirmed the quantity yet.",
    "Raw material short by 40 kg. Purchase is chasing the supplier.",
    "QC found two pieces out of tolerance. Segregated the lot for review.",
)
COMMENTS_DONE = (
    "Done. Report attached and shared with the customer.",
    "Closed. The numbers are in the weekly review sheet.",
    "Completed and checked by the shift supervisor.",
    "All done. Handed over to stores for packing.",
    "Finished. Lessons noted for the next lot.",
    "Signed off by quality. Closing this.",
)
COMMENTS_TODO = (
    "Will pick this up after the current order ships.",
    "Collected the inputs. Starting next week.",
    "Need the latest drawing before I start.",
)


def comment_texts(plan: TaskPlan, customs: tuple[str, ...]) -> list[tuple[str, str]]:
    """``(author email, text)`` for each comment of a task. The author is
    always an assignee, so the gateway lets them see the task."""
    if plan.status == "Done":
        bank = COMMENTS_DONE
    elif plan.status in customs:
        bank = COMMENTS_HOLD
    elif plan.status in ("To do", "Backlog"):
        bank = COMMENTS_TODO
    else:
        bank = COMMENTS_OPEN
    people = list(plan.assignees)
    out = []
    for i in range(plan.comments):
        h = _h(plan.project, plan.title, "comment", i)
        out.append((people[i % len(people)], bank[h % len(bank)]))
    return out


# ── The OWNER's own lens ─────────────────────────────────────────────────

#: Calendar range, in days from the anchor Monday. Every day has blocks.
CAL_FIRST, CAL_LAST = -28, 13

#: Past personal blocks that stay open (``open_past_blocks``). Every other
#: past block is done. The Calendar shows no done task, so the past weeks show
#: the calendar events of :func:`calendar_events` instead (decision of
#: ishaan-orch, 13 Dec, under Ishaan's standing rule).
OPEN_PAST_BLOCKS = 5


@dataclass(frozen=True)
class Block:
    offset: int
    title: str
    context: str
    start: tuple[int, int]
    end: tuple[int, int]
    project: str | None = None  # a project key: the block is a team task


def _names(world) -> dict[str, Any]:
    owner = world.OWNER.key
    reports = [p for p in world.PEOPLE if p.manager == owner] or list(world.PEOPLE[:3])

    def head(dept: str, fallback: str) -> str:
        try:
            return world.person(world.department(dept).head).name
        except KeyError:
            return fallback

    return {
        "reports": [p.name for p in reports],
        "sales": [head("sales_trading", "the trading head"),
                  head("sales_projects", "the projects sales head")],
        "cfo": head("finance", "Finance"),
        "software": head("software", "the software team"),
        "ops": head("production", "the plant head"),
        "quality": head("quality", "the quality head"),
        "customers": [c.name for c in world.CUSTOMERS] or ["a customer"],
        "suppliers": [s.name for s in world.SUPPLIERS] or ["a supplier"],
    }


def _week_blocks(n: dict[str, Any], weekday: int, w: int) -> list[tuple]:
    """(title, context, start, end, project) of one day. ``w`` counts weeks
    from the first calendar week, so names rotate the same way every run."""
    cust = n["customers"]
    standup = ("Plant stand-up: Line 2 and fabrication", "@plant", (9, 0), (9, 30), None)
    days = {
        0: [standup,
            ("Weekly production review", "@office", (10, 0), (11, 0), "pj-cnc-line2"),
            (f"Sales pipeline review with {n['sales'][w % 2]}", "@office",
             (14, 0), (15, 0), None),
            ("Deep work: plant capacity plan", "@computer", (16, 0), (17, 30), None),
            ("Clear approvals and mail", "@computer", (17, 30), (18, 0), None)],
        1: [standup,
            ("Plant walk: CNC and fabrication", "@plant", (10, 30), (11, 30), None),
            (f"Customer call: {cust[(w * 3) % len(cust)]}", "@calls",
             (12, 0), (12, 30), None),
            (f"Supplier review: {n['suppliers'][w % len(n['suppliers'])]}", "@office",
             (15, 0), (16, 0), None),
            ("Trading orders awaiting PO", "@computer", (16, 30), (17, 15), None)],
        2: [standup,
            ("Quality review: NCRs and complaints", "@office", (10, 0), (11, 0),
             "pj-iso-audit"),
            (f"Call {cust[(w * 3 + 1) % len(cust)]} about the delivery schedule",
             "@calls", (12, 0), (12, 20), None),
            (f"Software and IoT demo with {n['software']}", "@office",
             (14, 30), (15, 30), None),
            ("Deep work: capex plan for next year", "@computer", (16, 0), (17, 30), None)],
        3: [standup,
            ("Plant walk: assembly and stores", "@plant", (10, 30), (11, 30), None),
            (f"Customer call: {cust[(w * 3 + 2) % len(cust)]}", "@calls",
             (12, 0), (12, 30), None),
            (f"Cash-flow review with {n['cfo']}", "@office", (15, 0), (16, 0), None),
            (f"1:1 with {n['reports'][w % len(n['reports'])]}", "@office",
             (16, 30), (17, 0), None)],
        4: [standup,
            ("Dispatch plan for next week", "@office", (10, 0), (10, 45), "pj-dispatch"),
            ("Safety walk with the shift supervisors", "@plant", (11, 0), (11, 30), None),
            ("Trading margin review", "@office", (12, 0), (13, 0), None),
            ("Weekly review and plan", "@computer", (16, 0), (16, 45), None)],
        5: [("Saturday plant walk", "@plant", (10, 0), (11, 0), None),
            (f"MIS review with {n['ops']}", "@office", (11, 30), (12, 30), None)],
        # Sunday: the demo may run on any day, so the Day view of a Sunday has
        # rows too. A short weekend set: fewer blocks, and shorter.
        6: [("Sunday: plan the week ahead", "@computer", (10, 0), (10, 45), None),
            ("Sunday: clear approvals and mail", "@computer", (11, 0), (11, 30), None)],
    }
    return days.get(weekday, [])


#: English month names. ``%b`` follows the locale of the process, and the
#: title of a block must not change with the box it runs on.
MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun",
          "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def _raw_blocks(world) -> list[Block]:
    """The blocks by offset, with no date in them. The anchor is a Monday,
    so ``offset % 7`` is the weekday (0 is Monday, 6 is Sunday)."""
    n = _names(world)
    out = []
    for offset in range(CAL_FIRST, CAL_LAST + 1):
        w = (offset - CAL_FIRST) // 7
        for title, ctx_, start, end, project in _week_blocks(n, offset % 7, w):
            out.append(Block(offset, title, ctx_, start, end, project))
    return out


def calendar_blocks(world, anchor: date) -> list[Block]:
    """Every block from ``anchor + CAL_FIRST`` to ``anchor + CAL_LAST``.

    A block that is a team task names its week in the title, because the
    board shows one such task for each week.
    """
    out = []
    for b in _raw_blocks(world):
        if b.project is None:
            out.append(b)
            continue
        # The Monday of the block's week, so the three team blocks of one week
        # (Monday, Wednesday, Friday) carry one label.
        monday = anchor + timedelta(days=b.offset - b.offset % 7)
        label = f"{monday.day} {MONTHS[monday.month - 1]}"
        out.append(Block(b.offset, f"{b.title} (week of {label})",
                         b.context, b.start, b.end, b.project))
    return out


# ── Calendar events (calendar_entries) ──────────────────────────────────

#: The last line of the notes of each event this module makes. ``reset``
#: deletes an event only when its notes end with it.
EVENT_MARK = "Kaveri demo seed."

#: The location of a plant meeting.
PLANT = "Hosur Works, Unit 1"
#: The location of a call.
CALL = "Phone"


@dataclass(frozen=True)
class Event:
    offset: int
    title: str
    start: tuple[int, int]
    end: tuple[int, int]
    location: str
    notes: str


def _hero_stories(world) -> list[tuple[str, str, str, str]]:
    """(customer name, deal key, deal owner name, contact line) of each
    storyline."""
    out = []
    for story in world.STORYLINES:
        cust = world.customer(story.customer)
        deal = world.deal(story.deal)
        contacts = ", ".join(f"{c.name} ({c.title})" for c in cust.contacts[:2])
        out.append((cust.name, story.deal, world.person(deal.owner).name,
                    f"{contacts}. {story.summary}"))
    return out


def _event_rows(world, n: dict[str, Any], weekday: int, w: int,
                past: bool) -> list[tuple[str, tuple[int, int], tuple[int, int], str, str]]:
    """(title, start, end, location, notes) of the events of one day.

    A past day has the full set: the task blocks of that day are done, and
    the Calendar shows no done task. A day from today on has one light event
    in the lunch slot, which no task block uses.
    """
    stories = _hero_stories(world) or [("a customer", "", "", "")]
    sups = n["suppliers"]
    reps = n["reports"]
    hero = stories[w % len(stories)]
    hero2 = stories[(w + 2) % len(stories)]

    def review(s):
        cust, deal, owner_name, line = s
        title = f"Customer review: {cust} ({deal})" if deal else f"Customer review: {cust}"
        return (title, f"With {owner_name}, the deal owner, and {line}")

    standup = ("Production stand-up: Line 2", (9, 0), (9, 30), PLANT,
               "Output, rejects and breakdowns of the last shift. With "
               f"{n['ops']} and the shift supervisors.")
    if not past:
        light = {
            0: [(f"1:1 with {reps[(w + 3) % len(reps)]}", (13, 0), (13, 30), PLANT,
                 "Goals for the week, blockers and help needed.")],
            1: [(*review(hero)[:1], (13, 0), (13, 45), CALL, review(hero)[1])],
            3: [(f"Supplier call: {sups[(w * 2 + 1) % len(sups)]}", (13, 0), (13, 30), CALL,
                 "Delivery dates, open purchase orders and the next price list.")],
            6: [("Sunday: call with the plant head", (14, 0), (14, 20), CALL,
                 f"Output of the week and the plan for Monday. With {n['ops']}.")],
        }
        return light.get(weekday, [])
    days = {
        0: [standup,
            ("Weekly production review", (10, 0), (11, 0), PLANT,
             "Plan against actual for each line, and the capacity for next week."),
            (f"1:1 with {reps[w % len(reps)]}", (16, 30), (17, 0), PLANT,
             "Goals for the week, blockers and help needed.")],
        1: [standup,
            (f"Supplier call: {sups[(w * 2) % len(sups)]}", (12, 0), (12, 30), CALL,
             "Delivery dates, open purchase orders and the next price list."),
            (review(hero)[0], (15, 0), (16, 0), CALL, review(hero)[1])],
        2: [standup,
            ("QA review: NCRs and customer complaints", (10, 0), (11, 0), PLANT,
             f"Open NCRs, 8D status and complaints of the week. With {n['quality']}."),
            (f"1:1 with {reps[(w + 1) % len(reps)]}", (16, 30), (17, 0), PLANT,
             "Goals for the week, blockers and help needed.")],
        3: [standup,
            (review(hero2)[0], (11, 0), (12, 0), PLANT, review(hero2)[1]),
            (f"Supplier call: {sups[(w * 2 + 1) % len(sups)]}", (15, 0), (15, 30), CALL,
             "Delivery dates, open purchase orders and the next price list.")],
        4: [standup,
            ("QA review: weekly quality numbers", (10, 0), (10, 45), PLANT,
             f"First-pass yield, scrap cost and audit actions. With {n['quality']}."),
            (f"Customer call: {n['customers'][(w * 3 + 4) % len(n['customers'])]}",
             (12, 0), (12, 30), CALL, "Open orders, payments due and the next enquiry.")],
        5: [("Saturday plant walk", (10, 0), (11, 0), PLANT,
             "Housekeeping, safety and the stores, with the shift supervisors.")],
        6: [("Sunday: call with the plant head", (14, 0), (14, 20), CALL,
             f"Output of the week and the plan for Monday. With {n['ops']}.")],
    }
    return days.get(weekday, [])


def calendar_events(world, shift: int) -> list[Event]:
    """The events from ``anchor + CAL_FIRST`` to ``anchor + CAL_LAST``. A day
    before the run day (``shift``) is past. Titles name no date."""
    n = _names(world)
    out = []
    for offset in range(CAL_FIRST, CAL_LAST + 1):
        w = (offset - CAL_FIRST) // 7
        for title, start, end, loc, notes in _event_rows(world, n, offset % 7, w,
                                                         offset < shift):
            out.append(Event(offset, title, start, end, loc,
                             f"{notes}\n\n{EVENT_MARK}"))
    return out


def event_titles(world) -> set[str]:
    """Every title that :func:`calendar_events` can give, for any run day."""
    titles: set[str] = set()
    for shift in range(7):
        titles |= {e.title for e in calendar_events(world, shift)}
    return titles


NEXT_ACTIONS = (
    ("Call the bank about the working capital limit", "@calls", 3),
    ("Review the draft trading price list", "@computer", 2),
    ("Walk the stores and check the slow-moving stock", "@plant", 1),
    ("Reply to the industry association about the panel talk", "@computer", 0),
    ("Sign the insurance renewal papers", "@office", 2),
    ("Collect the calibration certificates from the lab", "@errands", 1),
    ("Read the energy audit report", "@computer", 1),
    ("Check the new CNC operator training plan", "@office", 1),
    ("Approve the canteen contract renewal", "@office", 0),
    ("Draft the board note on next year's capex", "@computer", 2),
    ("Visit the paint booth after the filter change", "@plant", 1),
    ("Buy the gift for the dealer meet winners", "@errands", 0),
)

INBOX = (
    "Idea: a second shift for the fabrication bay",
    "Look at the robotic welding brochure",
    "GST notice from the tax consultant",
    "Venue options for the dealer meet",
    "Solar rooftop quote for the plant",
    "Check the forklift battery lease",
    "Price hike letter from the steel supplier",
    "Ask about ISO 14001 certification",
)

#: title, department key of the person it waits on, days since, days until
WAITING = (
    ("Revised quote for the VMC-03 spindle rebuild", "production", 6, 2),
    ("Cash-flow forecast for next month", "finance", 4, 3),
    ("Dealer portal launch date", "software", 9, 1),
    ("Updated calibration records for the auditor", "quality", 3, 4),
    ("Transporter contract draft", "stores", 5, 2),
    ("Leave policy update for the plant", "hr", 8, 5),
    ("Bearing stock report by size", "sales_trading", 2, 1),
    ("Steel price forecast from the buyers", "procurement", 7, 3),
)

SOMEDAY = (
    "A second plant in a new industrial park",
    "A robotic welding cell for base frames",
    "Rooftop solar for the whole plant",
    "An apprentice training school with the local ITI",
    "Our own fleet of delivery trucks",
    "A showroom for customers to see Industry 4.0 on our floor",
)


def personal_titles(world) -> set[str]:
    """Every title that this module puts in the OWNER's personal project.

    It does not depend on the anchor, so ``reset`` finds last week's rows too.
    """
    titles = {b.title for b in _raw_blocks(world) if b.project is None}
    titles |= {t for t, _c, _i in NEXT_ACTIONS}
    titles |= set(INBOX)
    titles |= {t for t, *_ in WAITING}
    titles |= set(SOMEDAY)
    return titles


# ── seed ─────────────────────────────────────────────────────────────────


def _create_spaces(ctx, world, owner: str) -> dict[str, dict[str, Any]]:
    """Each space with its status map: ``{name: {"id", "statuses"}}``."""
    out = {}
    for name in world.SPACES:
        meta = _space_meta(name)
        lead = _lead_or(world, meta.lead, world.OWNER.key)
        space = _call(ctx, "POST", "/projects/nodes", owner, json={
            "name": name, "description": meta.description,
            "lead": world.person(lead).email, "task_prefix": meta.prefix,
            "source": SOURCE,
        })
        sid = space["id"]
        for sname, colour, category, position in meta.statuses:
            _call(ctx, "POST", f"/projects/nodes/{sid}/statuses", owner, json={
                "name": sname, "color": colour, "position": position,
                "category": category,
            })
        rows = _call(ctx, "GET", f"/projects/nodes/{sid}/statuses", owner)["rows"]
        out[name] = {"id": sid, "statuses": {r["name"]: r["id"] for r in rows}}
    return out


def _status_id(statuses: dict[str, str], name: str) -> str:
    if name in statuses:
        return statuses[name]
    for fallback in ("To do", "In progress", "Backlog"):
        if fallback in statuses:
            return statuses[fallback]
    return next(iter(statuses.values()))


@dataclass
class _Made:
    tasks: list[tuple[str, datetime, datetime | None]]
    comments: list[tuple[str, datetime]]


def _created_at(ctx, plan: TaskPlan) -> datetime:
    ref = min(plan.due if plan.due is not None else 0, 0)
    h = _h(plan.project, plan.title, "created")
    return _at(ctx, ref - 5 - h % 20, 9 + h % 8, (h // 8) % 60)


def _comment_at(ctx, plan: TaskPlan, i: int, created: datetime) -> datetime:
    ref = _at(ctx, min(plan.due if plan.due is not None else -1, -1), 17, 0)
    span = max((ref - created).total_seconds(), 3600.0)
    step = span / (plan.comments + 1)
    return created + timedelta(seconds=step * (i + 1))


def _make_task(ctx, owner: str, project_id: str, statuses: dict[str, str],
               plan: TaskPlan, customs: tuple[str, ...], made: _Made) -> str:
    body: dict[str, Any] = {
        "project_id": project_id, "title": plan.title, "source": SOURCE,
        "status_id": _status_id(statuses, plan.status),
        "importance": plan.importance, "estimate_mins": plan.estimate,
        "tags": list(plan.tags), "assignees": list(plan.assignees),
    }
    if plan.due is not None:
        body["due_at"] = ymd(_day(ctx, plan.due))
    if plan.description:
        body["description"] = plan.description
    task = _call(ctx, "POST", "/projects/tasks", owner, json=body)
    tid = str(task["id"])
    created = _created_at(ctx, plan)
    done_at = (_at(ctx, plan.due, 17, 30)
               if plan.status == "Done" and plan.due is not None else None)
    made.tasks.append((tid, created, done_at))
    for i, (author, text) in enumerate(comment_texts(plan, customs)):
        row = _call(ctx, "POST", f"/projects/tasks/{tid}/comments", author,
                    json={"body": text})
        if row and row.get("id"):
            made.comments.append((str(row["id"]), _comment_at(ctx, plan, i, created)))
    return tid


def _backdate(ctx, made: _Made) -> None:
    """Move the made-at times into the past, as a real team made them.

    The gateway stamps ``now()``. Only rows that this run made, by their
    server id, inside the bound tenant.
    """
    org = str(ctx.org_id)
    conn = ctx.conn
    if made.tasks:
        conn.execute(
            "UPDATE pm_tasks SET created_at = v.at "
            "FROM unnest(%s::uuid[], %s::timestamptz[]) AS v(id, at) "
            "WHERE pm_tasks.organization_id = %s AND pm_tasks.id = v.id",
            ([t for t, _c, _d in made.tasks], [c for _t, c, _d in made.tasks], org),
        )
        done = [(t, d) for t, _c, d in made.tasks if d is not None]
        if done:
            conn.execute(
                "UPDATE pm_tasks SET completed_at = v.at "
                "FROM unnest(%s::uuid[], %s::timestamptz[]) AS v(id, at) "
                "WHERE pm_tasks.organization_id = %s AND pm_tasks.id = v.id",
                ([t for t, _d in done], [d for _t, d in done], org),
            )
    if made.comments:
        conn.execute(
            "UPDATE pm_activities SET created_at = v.at, updated_at = v.at "
            "FROM unnest(%s::uuid[], %s::timestamptz[]) AS v(id, at) "
            "WHERE pm_activities.organization_id = %s AND pm_activities.id = v.id",
            ([a for a, _t in made.comments], [t for _a, t in made.comments], org),
        )


def _seed_team(ctx, world, owner: str) -> tuple[dict, dict, _Made, dict[str, int]]:
    specs = projects(world)
    spaces = _create_spaces(ctx, world, owner)
    pids: dict[str, str] = {}
    for spec in specs:
        if spec.space not in spaces:
            continue
        lead = world.person(spec.lead).email
        node = _call(ctx, "POST", "/projects/nodes", owner, json={
            "name": spec.name, "parent_project_id": spaces[spec.space]["id"],
            "lead": lead, "description": spec.description, "source": SOURCE,
        })
        pids[spec.key] = str(node["id"])
    by_key = {s.key: s for s in specs}
    shift = today_shift(ctx)
    plans = (plan_tasks(world, specs, shift) + plan_storyline_tasks(world, specs)
             + plan_owner_tasks(world, specs, shift))
    made = _Made([], [])
    for plan in plans:
        spec = by_key[plan.project]
        if plan.project not in pids:
            continue
        space = spaces[spec.space]
        customs = tuple(s[0] for s in _space_meta(spec.space).statuses)
        _make_task(ctx, owner, pids[plan.project], space["statuses"], plan,
                   customs, made)
    counts = {"spaces": len(spaces), "projects": len(pids),
              "team_tasks": len(made.tasks), "comments": len(made.comments)}
    return spaces, {k: (pids[k], by_key[k]) for k in pids}, made, counts


def _personal(ctx, owner: str, task_id: str, **overlay) -> None:
    _call(ctx, "PATCH", f"/projects/tasks/{task_id}/personal", owner, json=overlay)


def _capture(ctx, owner: str, body: dict[str, Any], importance: int | None = None) -> str:
    """A capture in the OWNER's personal project, marked ``source = import``.

    ``POST /projects/my/tasks`` always writes ``source = manual``, so a PATCH
    sets the mark (``TaskPatchIn.source``, a client source). ``reset`` deletes
    a personal task only when it carries the mark AND one of this module's
    titles.
    """
    task = _call(ctx, "POST", "/projects/my/tasks", owner, json=body)
    patch: dict[str, Any] = {"source": SOURCE}
    if importance is not None:
        patch["importance"] = importance
    _call(ctx, "PATCH", f"/projects/tasks/{task['id']}", owner, json=patch)
    return str(task["id"])


def open_past_blocks(world, shift: int) -> set[tuple[int, str]]:
    """The past personal blocks that stay open: about five, from the last
    three working days before the run day. The Calendar shows them in its
    "unfinished tasks from earlier" bar. Every other past block is done."""
    days = [o for o in range(shift - 1, CAL_FIRST - 1, -1) if o % 7 != 6][:3]
    events = [e for e in calendar_events(world, shift) if e.offset in days]

    def clashes(b: Block) -> bool:
        # An open block beside an event at the same time reads as a double
        # booking, so such a block is done like the rest.
        return any(e.offset == b.offset and e.start < b.end and b.start < e.end
                   for e in events)

    pool = [b for b in _raw_blocks(world)
            if b.project is None and b.offset in days and not clashes(b)]
    pool.sort(key=lambda b: _h("open", b.offset, b.title))
    return {(b.offset, b.title) for b in pool[:OPEN_PAST_BLOCKS]}


def _seed_lens(ctx, world, owner: str, spaces: dict, pids: dict,
               made: _Made) -> dict[str, int]:
    _call(ctx, "POST", "/projects/my/project", owner)
    shift = today_shift(ctx)
    keep_open = open_past_blocks(world, shift)
    blocks = linked = completed = left_open = 0
    for b in calendar_blocks(world, ctx.anchor):
        start = _at(ctx, b.offset, *b.start).isoformat()
        end = _at(ctx, b.offset, *b.end).isoformat()
        past = b.offset < shift
        if b.project and b.project in pids:
            pid, spec = pids[b.project]
            lead = world.person(spec.lead).email
            task = _call(ctx, "POST", "/projects/tasks", owner, json={
                "project_id": pid, "title": b.title, "source": SOURCE,
                "status_id": _status_id(spaces[spec.space]["statuses"],
                                        "Done" if past else "To do"),
                "importance": 2, "due_at": ymd(_day(ctx, b.offset)),
                "estimate_mins": (b.end[0] * 60 + b.end[1]) - (b.start[0] * 60 + b.start[1]),
                "tags": [PROJECT_TAG.get(b.project, "general"), "review"],
                "assignees": [owner] + ([lead] if lead != owner else []),
            })
            tid = str(task["id"])
            created = _at(ctx, min(b.offset - 7, -1), 9, 0)
            made.tasks.append((tid, created, _at(ctx, b.offset, *b.end) if past else None))
            # A stated NEXT on a done task moves it back to To do (the
            # overlay of personal.py reopens it). A past block states no
            # disposition, so it stays done and leaves the Calendar.
            overlay: dict[str, Any] = {"context": b.context, "next_action": b.title,
                                       "scheduled_start": start, "scheduled_end": end}
            if not past:
                overlay["disposition"] = "NEXT"
            _personal(ctx, owner, tid, **overlay)
            linked += 1
        elif b.project is None:
            tid = _capture(ctx, owner, {
                "title": b.title, "context": b.context, "next_action": b.title,
                "scheduled_start": start, "scheduled_end": end,
            })
            if past and (b.offset, b.title) in keep_open:
                left_open += 1
            elif past:
                _call(ctx, "POST", f"/projects/tasks/{tid}/complete", owner)
                completed += 1
        else:
            continue
        blocks += 1

    for title, context, imp in NEXT_ACTIONS:
        tid = _capture(ctx, owner, {"title": title, "context": context,
                                    "next_action": title}, importance=imp)
        _personal(ctx, owner, tid, disposition="NEXT", context=context,
                  next_action=title)

    for title in INBOX:
        _capture(ctx, owner, {"title": title})

    for title, dept, since, until in WAITING:
        try:
            who = world.person(world.department(dept).head)
        except KeyError:
            who = world.PEOPLE[0]
        tid = _capture(ctx, owner, {"title": title, "due_at": ymd(_day(ctx, until))})
        _personal(ctx, owner, tid, disposition="WAITING",
                  waiting_on={"name": who.name, "email": who.email},
                  delegated_at=_at(ctx, -since, 11, 0).isoformat(),
                  expected_by=_at(ctx, until, 18, 0).isoformat())

    for title in SOMEDAY:
        tid = _capture(ctx, owner, {"title": title})
        _personal(ctx, owner, tid, disposition="SOMEDAY")

    return {"blocks": blocks, "linked_blocks": linked, "completed_blocks": completed,
            "open_past_blocks": left_open,
            "next_actions": len(NEXT_ACTIONS), "inbox": len(INBOX),
            "waiting": len(WAITING), "someday": len(SOMEDAY)}


def events_on(ctx) -> bool:
    """True when the gateway takes calendar events (``CALENDAR_EVENTS``).

    With the switch off, ``POST /tasks/calendar/entries`` answers 404. The
    seed then makes no event and says so, and the rest of the run goes on.

    Only a clean answer with ``calendar_events`` false or absent gives False.
    Any error (a network fault, a 500) prints its class and message, then
    goes up, so a seed fault fails the run.
    """
    try:
        body = _call(ctx, "GET", "/version", _owner(_world()))
    except Exception as exc:
        print(f"  calendar events: GET /version failed: {type(exc).__name__}: {exc}")
        raise
    return bool((body or {}).get("calendar_events"))


def _seed_events(ctx, world, owner: str) -> dict[str, int]:
    """The OWNER's events, through ``POST /tasks/calendar/entries``.

    The body names no ``guests``, ``connection_id`` or ``call``, so the route
    makes a plain event with the OWNER's organizer row only, and sends
    nothing (``entries.py::create_entry``). The route takes no other
    attendee, so the notes name the people.
    """
    if not events_on(ctx):
        print("  calendar events: CALENDAR_EVENTS is off on the gateway, no event made")
        return {"events": 0}
    n = 0
    for e in calendar_events(world, today_shift(ctx)):
        _call(ctx, "POST", "/tasks/calendar/entries", owner, json={
            "title": e.title, "notes": e.notes, "location": e.location,
            "starts_at": _at(ctx, e.offset, *e.start).isoformat(),
            "ends_at": _at(ctx, e.offset, *e.end).isoformat(),
            "tz": "Asia/Kolkata",
        })
        n += 1
    return {"events": n}


def seed(ctx) -> dict[str, int]:
    world = _world()
    owner = _owner(world)
    reset(ctx)
    spaces, pids, made, counts = _seed_team(ctx, world, owner)
    counts.update(_seed_lens(ctx, world, owner, spaces, pids, made))
    counts.update(_seed_events(ctx, world, owner))
    _backdate(ctx, made)
    counts["tasks_backdated"] = len(made.tasks)
    return counts


# ── reset ────────────────────────────────────────────────────────────────

#: A root space of this module: in the org, not personal, one of
#: ``world.SPACES``, made by the OWNER, and marked with :data:`SOURCE`.
SELECT_SPACES = (
    "SELECT id::text FROM pm_projects WHERE organization_id = %s "
    "AND parent_project_id IS NULL AND personal_owner IS NULL "
    "AND name = ANY(%s) AND lower(created_by) = lower(%s) AND source = %s"
)
#: Every task in such a space. The space is the seed's, so its tasks are too.
#: A task that a person adds to it by hand goes with it. The pm_tasks status
#: key is RESTRICT, so a task left behind would stop the space delete.
DELETE_SPACE_TASKS = (
    "DELETE FROM pm_tasks WHERE organization_id = %s "
    "AND root_project_id = ANY(%s::uuid[]) RETURNING id::text"
)
DELETE_SPACES = (
    "DELETE FROM pm_projects WHERE organization_id = %s AND id = ANY(%s::uuid[])"
)
#: A task in the OWNER's personal project with one of this module's titles,
#: made by the OWNER, and marked with :data:`SOURCE`.
DELETE_PERSONAL = (
    "DELETE FROM pm_tasks WHERE organization_id = %s "
    "AND project_id IN (SELECT id FROM pm_projects WHERE organization_id = %s "
    "AND lower(personal_owner) = lower(%s)) "
    "AND title = ANY(%s) AND lower(created_by) = lower(%s) AND source = %s "
    "RETURNING id::text"
)
#: The delete tombstone of a task that this module deleted. Migration 168's
#: trigger ``trg_pm_tasks_tombstone`` writes one row for each deleted
#: ``pm_tasks`` row, keyed by ``task_id`` (the task id, a random uuid from the
#: gateway, so ``ctx.sid`` cannot name it). Without this delete, each reset
#: adds one row for each task it removes, and the table grows for ever. The
#: ids are the ones that the two task deletes above returned, and the tenant
#: key bounds them again, so no other org's or person's row can go.
DELETE_TOMBSTONES = (
    "DELETE FROM pm_task_tombstones WHERE organization_id = %s "
    "AND task_id = ANY(%s::uuid[])"
)
#: An OWNER's own event (``kind = 'event'``, ``source = 'metorite'``) with one
#: of this module's titles, whose notes end with :data:`EVENT_MARK`. The
#: attendee rows go by their CASCADE key (migration 331).
DELETE_EVENTS = (
    "DELETE FROM calendar_entries WHERE organization_id = %s "
    "AND lower(owner_email) = lower(%s) AND kind = 'event' "
    "AND source = 'metorite' AND title = ANY(%s) AND notes LIKE %s"
)


def reset(ctx) -> None:
    """Delete what this module made, in the bound tenant only.

    The tasks go first, so the RESTRICT key of ``pm_tasks.status_id`` never
    meets a status that the project cascade removes. Every other key into
    ``pm_tasks`` and ``pm_projects`` is CASCADE or SET NULL, and the tables on
    the CASCADE side are all ``pm_*`` rows of these tasks.
    """
    world = _world()
    owner = _owner(world)
    org = str(ctx.org_id)
    conn = ctx.conn
    with _tx(conn):
        rows = conn.execute(SELECT_SPACES, (org, list(world.SPACES), owner,
                                            SOURCE)).fetchall()
        ids = [r[0] for r in rows]
        gone: list[str] = []
        if ids:
            gone += [r[0] for r in conn.execute(DELETE_SPACE_TASKS, (org, ids)).fetchall()]
            conn.execute(DELETE_SPACES, (org, ids))
        gone += [r[0] for r in conn.execute(
            DELETE_PERSONAL, (org, org, owner, sorted(personal_titles(world)),
                              owner, SOURCE)).fetchall()]
        if gone:
            conn.execute(DELETE_TOMBSTONES, (org, gone))
        conn.execute(DELETE_EVENTS, (org, owner, sorted(event_titles(world)),
                                     f"%{EVENT_MARK}"))


# ── verify ───────────────────────────────────────────────────────────────


def verify(ctx) -> dict[str, int]:
    world = _world()
    owner = _owner(world)
    org = str(ctx.org_id)
    conn = ctx.conn

    def one(sql: str, params: tuple) -> int:
        row = conn.execute(sql, params).fetchone()
        return int(row[0]) if row and row[0] is not None else 0

    spaces = f"({SELECT_SPACES})"
    sp = (org, list(world.SPACES), owner, SOURCE)
    shift = today_shift(ctx)
    return {
        "spaces": one(f"SELECT count(*) FROM {spaces} s", sp),
        "projects": one(
            "SELECT count(*) FROM pm_projects WHERE organization_id = %s "
            f"AND parent_project_id::text IN {spaces}", (org, *sp)),
        "tasks": one(
            "SELECT count(*) FROM pm_tasks WHERE organization_id = %s "
            f"AND root_project_id::text IN {spaces}", (org, *sp)),
        "comments": one(
            "SELECT count(*) FROM pm_activities a JOIN pm_tasks t ON t.id = a.task_id "
            "WHERE a.organization_id = %s AND a.type = 'comment' "
            f"AND t.organization_id = %s AND t.root_project_id::text IN {spaces}",
            (org, org, *sp)),
        "owner_tasks_next_7_days": one(
            "SELECT count(*) FROM pm_tasks t JOIN pm_task_assignees a ON a.task_id = t.id "
            "WHERE t.organization_id = %s AND lower(a.assignee) = lower(%s) "
            "AND t.due_at >= %s AND t.due_at < %s "
            f"AND t.root_project_id::text IN {spaces}",
            (org, owner, _at(ctx, today_shift(ctx), 0),
             _at(ctx, today_shift(ctx) + 7, 0), *sp)),
        "personal_tasks": one(
            "SELECT count(*) FROM pm_tasks WHERE organization_id = %s "
            "AND project_id IN (SELECT id FROM pm_projects WHERE organization_id = %s "
            "AND lower(personal_owner) = lower(%s)) AND title = ANY(%s) AND source = %s",
            (org, org, owner, sorted(personal_titles(world)), SOURCE)),
        "scheduled_blocks": one(
            "SELECT count(*) FROM pm_task_personal p JOIN pm_tasks t ON t.id = p.task_id "
            "WHERE p.organization_id = %s AND t.organization_id = %s "
            "AND lower(p.member_email) = lower(%s) AND p.scheduled_start >= %s "
            "AND p.scheduled_start < %s",
            (org, org, owner, _at(ctx, CAL_FIRST, 0), _at(ctx, CAL_LAST + 1, 0))),
        "open_past_blocks": one(
            "SELECT count(*) FROM pm_task_personal p JOIN pm_tasks t ON t.id = p.task_id "
            "JOIN pm_task_statuses st ON st.id = t.status_id "
            "WHERE p.organization_id = %s AND t.organization_id = %s "
            "AND lower(p.member_email) = lower(%s) AND p.scheduled_end < %s "
            "AND p.scheduled_start >= %s AND st.category NOT IN ('done', 'cancelled')",
            (org, org, owner, _at(ctx, shift, 0), _at(ctx, CAL_FIRST, 0))),
        "events": one(
            "SELECT count(*) FROM calendar_entries WHERE organization_id = %s "
            "AND lower(owner_email) = lower(%s) AND kind = 'event' "
            "AND source = 'metorite' AND title = ANY(%s) AND notes LIKE %s",
            (org, owner, sorted(event_titles(world)), f"%{EVENT_MARK}")),
    }
