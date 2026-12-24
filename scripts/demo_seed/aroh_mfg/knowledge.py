"""Knowledge slice (S4) of the Aroh manufacturing demo: spaces and pages.

The slice writes five team spaces and 42 published pages for Kaveri
Precision Industries. The pages are plant SOPs, a quality manual, the trading
catalogue, the price list, the purchase and credit policies, the HR handbook
and the software team handbook. The price list and the catalogue come from
``world.PRODUCTS``, so they match the prices that the CRM deals use. The
discount bands, the purchase limits, the leave rules and the credit rules match
the rows that ``approvals.py`` seeds.

How it writes. ``seed`` acts through the gateway as the OWNER
(``ctx.api.call``), on the routes of ``gateway/routes/knowledge``:

* ``GET /knowledge/spaces`` and ``POST /knowledge/spaces`` (slug ``team-kaveri-*``,
  an ``org`` read grant, so every member reads the pages);
* ``GET /knowledge/pages?space=<id>``, ``GET /knowledge/pages/<id>``,
  ``POST /knowledge/pages`` (with ``parent_id`` for a nested page),
  ``PATCH /knowledge/pages/<id>`` and ``POST /knowledge/pages/<id>/publish``.

The page body is markdown (``body_md``). Each write appends a version and
re-indexes the page, as an edit in the app does.

Idempotent. A page is found by its title under its parent in its space. A page
that exists with the same body gets no call. A page whose body changed (a
date moved with the anchor) gets one PATCH. A draft gets a publish.

Reset. The API has no delete for a page or a space: archive is the only
removal, and a space cannot be archived. So ``reset`` deletes by SQL, inside
the bound tenant, and only the rows of the five ``team-kaveri-*`` space slugs
of this module: their chunks, their entities and their pages (the versions,
links, favourites and proposals go by cascade). It refuses the orgs
``default`` (Kite) and ``northwind-demo``.

``reset`` KEEPS the five spaces. ``POST /knowledge/spaces`` writes one
``audit_event`` row (``knowledge.space_create``), and nobody may delete an
audit row. A reset that deleted the spaces made ``seed`` create them again, so
each reset+seed added five audit rows for ever. Now ``seed`` finds each space
by its slug in ``GET /knowledge/spaces`` (``_ensure_space``) and makes none, so
a reseed adds no audit row. The pages still go, and ``seed`` writes them again.

Company pages (S8b). ``seed`` also writes four company-wide pages (About
Kaveri, Plant locations, Holiday list, Org chart) into the ``Company`` space
that the app makes for every org (kind ``company``, slug ``company``, made by
``GET /knowledge/spaces``). The slice never makes or archives that space.
``reset`` deletes only the pages that the slice owns there. The page row has
no seed marker, so the marker is the full triple: kind ``company`` space, the
OWNER as author, a root page whose title is in ``COMPANY_TITLES``. A page that
a member made, even one with the same title, has another author or another
parent and stays.

The flags. The gateway answers 404 on ``/knowledge`` unless
``KNOWLEDGE_ENABLED=true`` and ``KNOWLEDGE_ORGS`` names the org id (or ``*``).
On a local ``dev_up`` stack, set both in the gateway environment. On the Aroh
test VM, the metadata key ``aroh-knowledge-orgs`` writes ``KNOWLEDGE_ORGS``
(S7). ``KNOWLEDGE_EMBED`` stays empty, so the index stays lexical. The member
also needs ``feature:knowledge`` and, for a new space, ``knowledge:manage``.
The OWNER role holds both.

Fence (R7): ``tests/unit/test_aroh_mfg_knowledge_approvals.py``.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any

from . import world

#: The org slugs this slice never touches.
FORBIDDEN_ORG_SLUGS = frozenset({"default", "northwind-demo"})

_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_PHONE = re.compile(r"\+91[\s\d]{6,}\d")
_FAKE_PHONE = re.compile(r"^\+91 98000 000\d\d$")


# ── Small helpers ────────────────────────────────────────────────────────

def inr(amount: int | float) -> str:
    """An amount in Indian grouping, with no symbol: 12,34,567."""
    n = round(amount)
    sign = "-" if n < 0 else ""
    s = str(abs(n))
    if len(s) <= 3:
        return sign + s
    head, tail = s[:-3], s[-3:]
    parts = []
    while len(head) > 2:
        parts.insert(0, head[-2:])
        head = head[:-2]
    if head:
        parts.insert(0, head)
    return sign + ",".join(parts) + "," + tail


def day_label(d: date) -> str:
    """A date as "16 Apr 2027" (DESIGN_SYSTEM.md section 10)."""
    return f"{d.day} {d:%b %Y}"


def fiscal_year(d: date) -> str:
    """The Indian financial year of a date, as "2026-27"."""
    start = d.year if d.month >= 4 else d.year - 1
    return f"{start}-{(start + 1) % 100:02d}"


def check_fictional(text: str) -> None:
    """Raise when a text holds a real-looking address or phone number.

    Each address must end in ``.example``. Each phone must be
    ``+91 98000 000NN``. The OWNER's own address is not allowed in a page.
    """
    for email in _EMAIL.findall(text):
        if not email.lower().endswith(".example"):
            raise ValueError(f"a page names a non-.example address: {email}")
    for raw in _PHONE.findall(text):
        if not _FAKE_PHONE.match(raw.strip()):
            raise ValueError(f"a page names a phone outside the fake range: {raw}")


def _tokens(ctx: Any) -> dict[str, str]:
    """The date words that the page bodies use, all from the anchor."""
    anchor: date = ctx.anchor
    return {
        "{{EFFECTIVE}}": day_label(anchor - timedelta(days=63)),
        "{{NEXT_REVIEW}}": day_label(anchor + timedelta(days=119)),
        "{{PRICE_FROM}}": day_label(anchor.replace(day=1)),
        "{{FY}}": fiscal_year(anchor),
        "{{AUDIT_DAY}}": day_label(anchor + timedelta(days=24)),
    }


def _fill(text: str, ctx: Any) -> str:
    for token, value in _tokens(ctx).items():
        text = text.replace(token, value)
    return text.strip() + "\n"


# ── The tree ─────────────────────────────────────────────────────────────

Body = str | Callable[[Any], str]


@dataclass(frozen=True)
class Page:
    title: str
    body: Body
    children: tuple[Page, ...] = ()


@dataclass(frozen=True)
class Space:
    slug: str  # the full slug, with the team- prefix
    name: str
    purpose: str
    icon: str
    pages: tuple[Page, ...] = field(default_factory=tuple)


def render(page: Page, ctx: Any) -> str:
    raw = page.body(ctx) if callable(page.body) else page.body
    return _fill(raw, ctx)


# ── Generated pages: they read world.py ──────────────────────────────────

_TRADED = (
    ("Bearings", "traded bearing",
     "We stock ball, roller, taper and plummer-block bearings from two OEM "
     "distributors. Stock sits in the Bengaluru warehouse. Next-day dispatch "
     "applies to orders placed before 3 pm."),
    ("Motors and drives", "motor",
     "IE3 induction motors, geared motors, flameproof motors and variable "
     "frequency drives. Motors above 15 kW ship from the OEM in 2 to 3 weeks."),
    ("Valves and actuators", "valve",
     "Butterfly, ball, gate and non-return valves, and pneumatic actuators. "
     "Each valve ships with a test certificate. Ask for a 3.1 material "
     "certificate at the quote stage, not after the order."),
    ("MRO supplies", "MRO",
     "Grease, belts, safety gloves and carbide inserts for maintenance teams. "
     "Our own plant buys from this list too, at the transfer price."),
)

#: GST on every catalogue item, per cent.
GST_PCT = 18


def _product_rows(category: str | None = None) -> list[world.Product]:
    return [p for p in world.PRODUCTS if category is None or p.category == category]


def _price_table(products: list[world.Product]) -> str:
    lines = [
        "| SKU | Item | Unit | List price (₹) | GST 18% (₹) | Price with GST (₹) |",
        "|---|---|---|---:|---:|---:|",
    ]
    for p in products:
        gst = p.price_inr * GST_PCT / 100
        lines.append(
            f"| {p.sku} | {p.name} | {p.unit} | {inr(p.price_inr)} | "
            f"{inr(gst)} | {inr(p.price_inr + gst)} |"
        )
    return "\n".join(lines)


def _category_page(title: str, category: str, intro: str) -> Page:
    def body(ctx: Any) -> str:
        rows = _product_rows(category)
        return (
            f"# {title}\n\n{intro}\n\n"
            f"Prices are valid from {{{{PRICE_FROM}}}}. They exclude freight. "
            f"GST is {GST_PCT}% on every item.\n\n"
            f"{_price_table(rows)}\n\n"
            "## How to quote\n\n"
            "1. Check stock in the trading desk sheet before you promise a date.\n"
            "2. Quote the list price. Apply a discount only inside your band "
            "(see *Discount bands and approvals*).\n"
            "3. For a quantity above 50 pieces, ask Procurement for the landed "
            "cost first.\n"
        )
    return Page(title, body)


def _manufactured_page(ctx: Any) -> str:
    rows = [p for p in world.PRODUCTS
            if p.category in ("machined part", "fabricated assembly")]
    return (
        "# Manufactured parts and assemblies\n\n"
        "These are the parts that our Hosur plant makes to the customer's "
        "drawing. The price below is the price of the current approved "
        "revision at the standard batch size. A new revision needs a new "
        "costing from the estimation team.\n\n"
        f"{_price_table(rows)}\n\n"
        "## Lead times\n\n"
        "- Machined parts: 3 weeks for the first batch, then 10 working days.\n"
        "- Fabricated assemblies: 4 to 6 weeks, after the drawing approval.\n"
        "- A PPAP or a first-article report adds 1 week to the first batch.\n"
    )


def _price_list_page(ctx: Any) -> str:
    rows = list(world.PRODUCTS)
    return (
        "# Price list\n\n"
        f"Valid from {{{{PRICE_FROM}}}} for financial year {{{{FY}}}}. "
        f"Every price is in Indian rupees for one unit, ex-works Hosur or "
        f"ex-warehouse Bengaluru. GST is {GST_PCT}% on every line.\n\n"
        f"{_price_table(rows)}\n\n"
        "## Rules\n\n"
        "- Freight is extra, at actuals, unless the quote says otherwise.\n"
        "- Payment terms are 30 days from the invoice for a customer with a "
        "credit limit, and 100% advance for a new customer.\n"
        "- A quote is valid for 15 days. Steel and copper items can change "
        "with the market after that.\n"
        "- A discount follows *Discount bands and approvals*. A discount "
        "outside your band goes to the approval queue before you send the quote.\n"
    )


def _supplier_page(ctx: Any) -> str:
    lines = [
        "| Supplier | City | What they supply | Contact | Email | Phone |",
        "|---|---|---|---|---|---|",
    ]
    for s in world.SUPPLIERS:
        c = s.contact
        lines.append(f"| {s.name} | {s.city} | {s.category} | {c.name} | "
                     f"{c.email} | {c.phone} |")
    table = "\n".join(lines)
    return (
        "# QM-09 Approved supplier list\n\n"
        "We buy production material only from a supplier on this list. "
        "Procurement adds a supplier after a trial order passes incoming "
        "inspection three times in a row. Quality rates each supplier every "
        "quarter on delivery and on rejections.\n\n"
        f"{table}\n\n"
        "## Rating\n\n"
        "- A rating below 70 for two quarters puts the supplier on hold.\n"
        "- A supplier on hold gets no new purchase order without the Quality "
        "Manager's written approval.\n"
    )


def _contacts_page(ctx: Any) -> str:
    out = [
        "# Department contacts\n",
        "Who leads each department, and who to call. Every phone number here "
        "is an internal extension on the plant exchange.\n",
        "| Department | Head | Title | Email | Phone |",
        "|---|---|---|---|---|",
    ]
    for d in world.DEPARTMENTS:
        head = world.person(d.head)
        if head.key == world.OWNER.key:
            out.append(f"| {d.name} | {head.name} | {head.title} | (ask Priya) | - |")
            continue
        out.append(f"| {d.name} | {head.name} | {head.title} | {head.email} | "
                   f"{head.phone} |")
    out.append("\n## Everyone, by department\n")
    for d in world.DEPARTMENTS:
        members = [p for p in world.PEOPLE if p.dept == d.key]
        if not members:
            continue
        out.append(f"### {d.name}\n")
        for p in members:
            out.append(f"- {p.name}, {p.title} ({p.email})")
        out.append("")
    return "\n".join(out)


# ── Static page bodies ───────────────────────────────────────────────────

_PLANT_HOME = """
# Plant operations handbook

This space holds the standard operating procedures (SOPs) of the Hosur plant.
The plant runs two shifts, 06:00 to 14:30 and 14:30 to 23:00, six days a week.
The CNC bay has 9 VMCs, 4 turning centres and the new 5-axis VMC. The
fabrication bay has 3 MIG stations, 1 TIG station, a press brake and a paint
booth.

## Rules that apply to every SOP

- Read the SOP before the first job of the shift. The supervisor signs the
  shift log to show the team read it.
- Wear safety shoes, safety glasses and ear plugs in the CNC bay at all times.
- Stop the work and call the shift supervisor when a step is not possible.
  Never skip a step to keep the machine running.
- Each SOP has an owner. The owner reviews it every 6 months.

Effective from {{EFFECTIVE}}. Next review: {{NEXT_REVIEW}}.
"""

_SOP_STARTUP = """
# SOP-01 CNC machine start-up and shut-down

**Owner:** Production Manager. **Applies to:** every VMC and turning centre.

## Start-up

1. Check the floor around the machine. Remove chips, oil and loose tools.
2. Check the coolant level and the concentration with the refractometer. The
   target is 6% to 8%. Log the reading on the machine card.
3. Check the lubrication oil level. Top up with ISO VG 68 only.
4. Switch on the main isolator, then the machine. Release the emergency stop.
5. Home all axes. Run the spindle warm-up program O9000 for 10 minutes at
   the start of each shift, and for 20 minutes after a weekend.
6. Check the air pressure. It must be 5.5 bar or more.
7. Load the job program. Check the program number against the route card.

## Shut-down

1. Finish the cycle. Never stop a machine in the middle of a cut.
2. Clean the table, the vice and the chip tray. Blow the chips away from the
   way covers, never into them.
3. Move the axes to the park position. Switch off the machine, then the
   isolator.
4. Write the parts count, the rejects and any alarm in the shift log.
"""

_SOP_TOOL = """
# SOP-02 CNC tool change and tool offsets

**Owner:** Shift Supervisor, CNC.

## When to change a tool

- At the tool life on the tool life sheet (the count is in the program).
- When the surface finish or the size drifts toward the tolerance limit.
- After a tool breaks. Then check the last part for damage too.

## Steps

1. Stop the cycle at the tool change point. Put the machine in single block.
2. Take the old tool out. Put it in the red tray for regrind or scrap.
3. Clean the taper with a lint-free cloth. A chip on the taper causes run-out.
4. Fit the new tool. Measure the length on the presetter and write the value.
5. Enter the length and the radius in the offset page. A second person
   checks the entry before the first cut.
6. Run the first part with the feed override at 50%. Measure the part.
7. Record the change on the tool life sheet.

Carbide inserts CNMG 120408 come from the MRO list (TRD-MR-604). Stores
issues them against the tool life sheet only.
"""

_SOP_FAI = """
# SOP-03 First-article inspection

**Owner:** Quality Manager.

A first article is the first part of a new job, a new revision, a new
program, a new fixture or a new setter. It is also the first part after a
tool change on a critical dimension.

## Steps

1. The setter makes one part and stops the machine.
2. The setter fills the first-article report (form QF-07) with the measured
   value of each dimension on the drawing.
3. The inspector checks every dimension again. Critical dimensions go to the
   CMM.
4. The inspector signs the report and puts a green tag on the machine. Only
   then does the batch start.
5. A failed first article gets a red tag. The setter corrects the setting and
   makes a new first article.

Keep the report with the route card. For a customer that asked for a PPAP,
the report goes into the PPAP file too.
"""

_SOP_LOTO = """
# SOP-04 Lockout-tagout (LOTO)

**Owner:** Maintenance Engineer. **This SOP is safety-critical. No deviation
is allowed, and no waiver can be given.**

Apply LOTO before any work inside a guard, on a hydraulic or pneumatic
circuit, or on an electrical panel.

1. Tell the operator and the supervisor that you will isolate the machine.
2. Stop the machine with the normal stop.
3. Switch off the main isolator. Put your own lock and your own tag on it.
   One person, one lock.
4. Release stored energy: bleed the hydraulic accumulator, vent the air,
   block any part that can fall.
5. Try to start the machine. It must not start. This is the zero-energy test.
6. Do the work.
7. Remove your tools. Put the guards back. Tell the people around you.
8. Remove your own lock. Only the person who fitted a lock removes it.

A lost key goes to the Production Manager, who follows the lock removal form.
"""

_SOP_FORKLIFT = """
# SOP-05 Forklift operation

**Owner:** Stores & Logistics Lead.

- Only a trained person with a valid plant forklift card drives a forklift.
- Do the pre-use check each shift: brakes, horn, lights, forks, chains,
  battery charge. Write it on the check card.
- The speed limit inside the plant is 8 km/h, and 5 km/h in the bays.
- Carry the load low, with the mast tilted back. Never carry a person on the
  forks.
- The rated load of our 2.5 t forklift falls at a high lift. Read the load
  chart on the mast before you lift above 3 m.
- Park with the forks down, the brake on and the key out.
- Charge the battery only in the charging bay. The bay has an eye wash and
  no naked flame.
"""

_SOP_SCRAP = """
# SOP-06 Scrap and rework handling

**Owner:** Quality Manager.

## Separate first

- A rejected part gets a red tag at the machine and goes to the red bin.
- The inspector decides: rework, scrap, or hold for a concession (see
  *QM-04 Deviations and concessions*).

## Rework

1. The inspector writes the rework steps on the NCR.
2. The setter reworks the part on a separate route card.
3. The reworked part gets a full inspection, not a sample.

## Scrap

1. Stores weighs the scrap each Friday, by material: MS, EN8, SS304, cast
   iron and aluminium. Never mix them.
2. Finance raises the scrap sale invoice to the approved scrap dealer.
3. A write-off above ₹50,000 in one month goes to the CFO with the NCR list.
"""

_SOP_WELD = """
# SOP-07 Welding and fabrication bay safety

**Owner:** Shift Supervisor, Fabrication.

- Wear the welding helmet, leather gloves, apron and safety shoes. Use a
  screen around the station when others work near.
- Check the cables and the earth clamp before each shift. A cut cable goes
  out of use at once.
- Keep a fire extinguisher (CO2) within 5 m of each station. Hot work
  outside the bay needs a hot work permit.
- Grinding: use the guard. Never use a grinding disc with a crack or past its
  date.
- The paint booth runs only with the exhaust fan on. Store thinner in the
  flammable store, never in the bay.
- Weld procedure (WPS) and welder qualification (WPQ) files sit with the
  Quality Engineer. A new weld joint type needs a new WPS before production.
"""

_SOP_PM = """
# SOP-08 Preventive maintenance

**Owner:** Maintenance Engineer.

| Check | VMC and turning centres | Fabrication bay | Compressor |
|---|---|---|---|
| Daily | Coolant, lube oil, air pressure | Cables, earth clamps | Drain the tank |
| Weekly | Way cover wipers, chip conveyor | Press brake oil | Belt tension |
| Monthly | Spindle run-out, backlash | Booth filters | Air filter |
| Every 6 months | Ball screw lubrication, level check | Press brake calibration | Oil change |

- The planning engineer publishes the PM plan each Monday with the
  production plan, so a PM never meets an urgent job by surprise.
- A machine that misses its PM by more than 7 days gets a yellow tag. Its
  next job waits for the PM.
- Log every breakdown with the start time, the end time and the cause. The
  monthly review reads the mean time between failures from this log.
"""

_SOP_HANDOVER = """
# SOP-09 Shift handover

**Owner:** Production Manager.

The outgoing and the incoming supervisor meet for 10 minutes at the machine
line, at 14:20 and at 22:50. They go through the shift log together:

1. The parts made against the plan, by job.
2. Machines down, and why. The expected time back.
3. Quality: open NCRs, red-tagged parts, a first article that waits.
4. Safety: any near miss, any injury, any guard or LOTO issue.
5. Material: a shortage that stops the next shift.

The incoming supervisor signs the log. An open point gets a task in the Plant
Ops project, with an owner and a due date.
"""

_SOP_5S = """
# SOP-10 5S and housekeeping

- **Sort:** keep only what the job needs at the machine. Red-tag the rest.
- **Set in order:** a marked place for each tool, gauge and bin.
- **Shine:** clean the machine and the floor at the end of each shift.
- **Standardise:** the photo of the clean station hangs at each machine.
- **Sustain:** the 5S audit runs every Saturday. Each bay gets a score out of
  50. The best bay of the month gets the trophy at the town hall.
"""

_QM_HOME = """
# Quality manual

This manual describes the quality management system of Kaveri Precision
Industries. It follows ISO 9001:2015. The scope is the machining,
fabrication and assembly of parts to the customer's drawing at Hosur, and the
trading of bearings, motors, valves and MRO supplies from Bengaluru.

The Quality Manager owns this manual. Each section names its own owner and
its own forms. The next surveillance audit is on {{AUDIT_DAY}}.

Effective from {{EFFECTIVE}}. Next review: {{NEXT_REVIEW}}.
"""

_QM_POLICY = """
# QM-01 Quality policy and objectives

**Our policy:** we deliver parts that meet the drawing, on the promised day,
at the agreed price, and we get better each year.

## Objectives for {{FY}}

| Objective | Target | Measure |
|---|---|---|
| Customer rejections | Below 500 ppm | Returned parts / parts shipped |
| On-time delivery | 95% or more | Lines shipped by the promised date |
| Internal scrap | Below 1.5% of production value | Scrap value / production value |
| Supplier rejections | Below 1,000 ppm | Rejected at incoming inspection |
| Complaint closure | 8D closed in 30 days | Days from complaint to closure |

The management review reads these each quarter.
"""

_QM_NCR = """
# QM-02 Non-conformance reports (NCR)

Raise an NCR for each part, batch or material that does not meet its
requirement, found anywhere: at incoming inspection, in process, at final
inspection, or at the customer.

## Steps

1. Tag and hold the material. Nobody moves a held part except Quality.
2. Write the NCR in the quality register: the part, the batch, the
   quantity, the requirement and the measured value.
3. The Quality Engineer decides the disposition: rework, scrap, return to
   supplier, or use as is under a concession (*QM-04*).
4. A repeat NCR, or any customer NCR, opens a CAPA (*QM-03*).

NCR numbers run in one series: NCR-0001 onward, each year.
"""

_QM_CAPA = """
# QM-03 Corrective and preventive action (CAPA)

We use the 8D method for each customer complaint and each repeat NCR.

1. D1 Form the team. D2 Describe the problem with data.
2. D3 Contain it: sort the stock at the plant, in transit and at the customer.
3. D4 Find the root cause with a 5-why or a fishbone. Prove it.
4. D5 Choose the correction. D6 Put it in place and check that it works.
5. D7 Prevent a repeat: change the control plan, the PFMEA or the SOP.
6. D8 Close it, and thank the team.

The target is 30 days from the complaint to D8.
"""

_QM_WAIVER = """
# QM-04 Deviations and concessions (NCR waivers)

A concession lets us use or ship a part that does not meet the drawing. It is
an exception. It never becomes the normal way.

## Who approves

| Case | Approver |
|---|---|
| Internal part, no effect on fit, form or function | Quality Manager |
| A part that ships to a customer | Customer's written concession, then the Managing Director |
| A safety-critical feature (marked SC on the drawing) | Never. No waiver. |
| A LOTO or guard requirement | Never. No waiver. |

## Steps

1. The Quality Engineer writes the deviation on the NCR: the feature, the
   limit, the measured value and the quantity.
2. Engineering states the effect on fit, form and function.
3. The request goes to the approval queue. It names the NCR number.
4. An approved concession is valid for the named batch only.
"""

_QM_CAL = """
# QM-05 Calibration of measuring equipment

- Every gauge, micrometer, vernier, height gauge and the CMM has an ID and a
  calibration due date on its label.
- Vernier and micrometer: every 6 months. Thread and plug gauges: every 12
  months. CMM: every 12 months by the OEM, with a monthly artefact check.
- An external lab with NABL accreditation calibrates the masters.
- A gauge past its due date goes to the red shelf. Nobody uses it.
- A gauge found out of tolerance triggers a check of the parts it measured
  since its last good calibration.
"""

_QM_INCOMING = """
# QM-06 Incoming inspection

| Material | Check | Sample |
|---|---|---|
| Steel bar stock | Mill test certificate, diameter, hardness | 2 bars per heat |
| Castings | Visual, dimensions on the CMM, hardness | First 5, then 1 in 50 |
| Bearings, motors, valves (traded) | Make, part number, seal, damage | 100% visual |
| Fasteners | Grade marking, thread gauge | AQL 1.0 |
| Paint | Batch, shelf life | Each batch |

A failed lot gets an NCR and goes back to the supplier. The buyer tells the
supplier the same day.
"""

_QM_COMPLAINTS = """
# QM-07 Customer complaints

1. Whoever gets the complaint logs it the same day, with the customer's
   words, the part, the batch and the quantity.
2. The Quality Manager replies within 24 hours with the containment plan.
3. The 8D (*QM-03*) runs to closure. The key account manager sends each step
   to the customer.
4. A credit note or a replacement needs the Head of Sales and the CFO.
"""

_QM_AUDIT = """
# QM-08 Internal audit

- Each process gets an internal audit once a year, by a trained auditor from
  another department.
- The audit plan for {{FY}} sits in the ISO surveillance audit project.
- A finding gets an owner and a due date. A major finding is closed before
  the external audit on {{AUDIT_DAY}}.
"""

_CATALOGUE_HOME = """
# Trading catalogue

The trading arm sells bearings, motors, valves and MRO supplies from the
Bengaluru warehouse to plants across South India. This catalogue lists what we
stock, with the list price of each item. The plant's own parts are under
*Manufactured parts and assemblies*.

- Prices are in Indian rupees, without GST. GST is 18%.
- For a price with GST, and for the rules of a quote, see *Price list*.
- For a discount, see *Discount bands and approvals*.
"""

_DISCOUNTS = """
# Discount bands and approvals

A discount is the cut from the list price on a quote. The person who sends the
quote may give a discount inside their band. A larger discount goes to the
approval queue before the quote goes out. The request names the deal number,
for example DL-2047.

## Traded items (bearings, motors, valves, MRO)

| Discount | Who approves |
|---|---|
| Up to 5% | Sales engineer |
| More than 5%, up to 10% | Head of Sales, Trading |
| More than 10% | Managing Director, in the approval queue |

## Manufactured parts and assemblies

| Case | Who approves |
|---|---|
| Up to 3% on a quote below ₹25,00,000 | Head of Sales, Projects |
| More than 3%, or any discount on a quote of ₹25,00,000 or more | Managing Director, in the approval queue |

## What the request must say

- The deal, the customer and the list value.
- The discount in per cent and in rupees, and the net value.
- The reason: a volume commitment, a competitor price (with proof), or a
  payment term in our favour.
- The margin after the discount. Below 18% gross margin, the CFO reviews too.
"""

_PURCHASE = """
# Purchase policy

Every purchase of material, tools, services or freight goes through a
purchase order (PO). No supplier gets work without a PO number.

## PO approval limits

The limit is on the PO value before GST.

| PO value | Who approves |
|---|---|
| Up to ₹50,000 | Buyer, against an approved indent |
| ₹50,001 to ₹1,50,000 | Procurement Manager |
| More than ₹1,50,000 | Managing Director, in the approval queue |
| More than ₹10,00,000 | Managing Director and CFO, in the approval queue |

## Rules

- Three quotes for any item above ₹1,00,000, unless the supplier is the only
  approved source. Write the reason on the PO.
- Buy production material only from the *QM-09 Approved supplier list*.
- Payment terms: 45 days from the goods receipt for a regular supplier.
- A PO for a customer project names the deal or the project.
- PO numbers run in one series, PO-7700 onward this year.
"""

_CAPEX = """
# Capital expenditure policy

Capital expenditure (capex) is a purchase of a machine, a tool, a building
work or software that we use for more than one year and that costs more than
₹1,00,000.

| Capex value | Who approves |
|---|---|
| Up to ₹5,00,000 | Director, Operations, and the CFO |
| More than ₹5,00,000 | Managing Director, in the approval queue |

The request names the capex number (CPX-26-NNN), the payback in months, the
three quotes and the budget line of {{FY}}. A capex outside the budget needs
a written reason.
"""

_CREDIT = """
# Customer credit policy

- A new customer pays 100% in advance for the first two orders.
- After two orders paid on time, Finance may give a credit limit and 30-day
  terms.
- A credit limit up to ₹10,00,000 needs the CFO. A limit above ₹10,00,000, or
  terms longer than 45 days, needs the Managing Director in the approval queue.
- Finance reviews each limit every quarter with the ageing report. A customer
  more than 30 days past due gets no new dispatch until the Head of Sales and
  the CFO agree a plan.
"""

_HR_HOME = """
# HR handbook

This space holds the people policies of Kaveri Precision Industries. They
apply to every employee at Hosur and Bengaluru. Where the Factories Act or the
Karnataka and Tamil Nadu shops rules give more, the law wins.

HR answers questions in the #hr channel, and on the HR desk at Hosur from
09:30 to 17:30.

Effective from {{EFFECTIVE}}. Next review: {{NEXT_REVIEW}}.
"""

_LEAVE = """
# Leave policy

The leave year is the financial year ({{FY}}).

| Leave | Days a year | Notes |
|---|---|---|
| Earned leave (EL) | 18 | Apply 7 days ahead. Carry forward up to 30 days. |
| Casual leave (CL) | 8 | At most 3 days at a time. |
| Sick leave (SL) | 8 | A medical certificate for more than 2 days. |
| Compensatory off | 1 for each holiday worked | Use within 30 days. |
| Maternity leave | 26 weeks | As the Maternity Benefit Act says. |
| Paternity leave | 5 days | Within 3 months of the birth. |

## Approval

- Up to 2 days: the reporting manager approves in the attendance app.
- 3 days or more in a row: the request goes to the approval queue, with the
  leave type, the dates, the balance and the cover.
- In the plant, the shift supervisor names the cover before the approval.
- Leave in the month-end dispatch week, or in a customer shutdown window,
  needs the department head too.
"""

_OVERTIME = """
# Overtime and shift allowance

- Overtime is work beyond 9 hours in a day or 48 hours in a week.
- We pay overtime at twice the ordinary wage rate, as the Factories Act
  says.
- No worker does more than 50 hours of overtime in a quarter.
- The shift supervisor asks for overtime in the approval queue before the
  week starts: the team, the hours, the reason and the cost.
- Night shift (14:30 to 23:00) earns a shift allowance of ₹75 a shift.
"""

_TRAVEL = """
# Travel and expense policy

| Grade | Train | Air | Hotel a night (metro) | Daily allowance |
|---|---|---|---|---|
| Staff | 3A | Only with the head's approval | ₹2,500 | ₹600 |
| Engineers and executives | 2A | Economy, booked 14 days ahead | ₹4,000 | ₹900 |
| Heads | 1A | Economy | ₹6,500 | ₹1,200 |

- Book through the travel desk (Office Administrator).
- An advance above ₹25,000 goes to the approval queue, with the trip plan.
- Submit the claim within 7 days of the return, with the bills.
"""

_ONBOARDING = """
# New joiner onboarding

## Before day 1

- HR sends the offer, collects the documents and opens the employee record.
- IT makes the email account and the laptop, if the role needs one.
- The manager names a buddy for the first month.

## Day 1

1. Induction with HR: the policies, the pay, the leave and the PF.
2. Safety induction with the plant: PPE, LOTO, fire exits and assembly point.
3. Meet the team. The buddy shows the canteen, the stores and the first-aid room.

## First 30 days

- The skill matrix gets the joiner's level for each machine or tool.
- Plant joiners work only under a trained operator until the supervisor
  signs them off.
- At day 30, the manager and HR hold a short review.
"""

_SW_HOME = """
# Software and IoT handbook

The software and IoT team builds Spindle Watch, our machine monitoring
product. It runs on our own CNC bay and at customer plants. The team also
builds the internal tools that the plant uses.

- Code lives in the company Git server. Each service has a README.
- The team meets for a 15-minute stand-up at 10:00.
- Production incidents go to the on-call engineer first (see
  *Releases and on-call*).
"""

_SW_ARCH = """
# Spindle monitoring: how it works

1. A vibration sensor and a current clamp sit on each spindle. An ESP32 edge
   node reads them at 1 kHz.
2. The edge node computes RMS, peak and the FFT bands every second. It sends
   them over MQTT to the plant gateway.
3. The gateway stores the data in PostgreSQL with TimescaleDB and runs the
   alert rules.
4. The dashboard shows each machine: running, idle, alarm or off, with OEE
   by shift.

## Alert rules

- Vibration RMS above the baseline by 40% for 5 minutes: a warning.
- Above 80%: an alarm, and a message to the shift supervisor.
- A spindle current spike with no cut in the program: a crash suspect.

The Sahyadri pilot uses the same stack on 12 machines.
"""

_SW_RELEASE = """
# Releases and on-call

- We release the gateway and the dashboard every second Thursday after 18:00.
- Each release has a change note and a rollback plan.
- A customer site gets a release only after one week on our own CNC bay.
- One engineer is on call each week, from Monday 09:00. The on-call engineer
  answers an alarm within 30 minutes during plant hours.
"""

_SW_REVIEW = """
# Code review and branching

- Every change goes through a pull request. One review is the minimum, two
  for the edge firmware.
- The main branch always builds. A red build is the team's first job.
- Write tests for each alert rule. A rule with no test does not ship.
- Never commit a secret. Device keys live in the key vault.
"""


# ── Company-wide pages (the app's own Company space) ──────────────────────

#: The slug and the kind of the space that every org gets from the app.
COMPANY_SLUG = "company"

_ABOUT = """
# About Kaveri Precision Industries

{description}

## What we do

- **Machining and fabrication** at Hosur: CNC turned and milled parts,
  welded assemblies and painted frames, made to the customer's drawing.
- **Industrial trading** from Bengaluru: bearings, motors, valves and MRO
  supplies for plants across South India.
- **Software and IoT**: Spindle Watch, a machine monitoring product that runs on
  our own CNC bay and at customer plants.

## How we work

- We hold ISO 9001:2015. The quality manual is in the Quality Manual space.
- The plant runs two shifts, six days a week. The offices work Monday to Friday.
- Each team has a space in Knowledge. This Company space holds what applies to
  everyone: this page, the plant locations, the holiday list and the org chart.

Our people: {people} members in {depts} departments, led by {owner}, {title}.
"""


def _about_page(ctx: Any) -> str:
    return _ABOUT.format(
        description=world.COMPANY.description, people=len(world.PEOPLE) + 1,
        depts=len(world.DEPARTMENTS), owner=world.OWNER.name, title=world.OWNER.title)


_LOCATIONS = """
# Plant locations

| Site | City | What happens there | Hours |
|---|---|---|---|
| Hosur plant | Hosur | CNC bay, fabrication bay, paint booth, quality lab, stores | Shifts 06:00 to 14:30 and 14:30 to 23:00, Monday to Saturday |
| Bengaluru trading office and warehouse | Bengaluru | Trading desk, stock of bearings, motors, valves and MRO | 09:30 to 18:00, Monday to Saturday |
| Head office | Hosur | Leadership, Finance, HR, Procurement | 09:30 to 17:30, Monday to Friday |
| Software and IoT lab | Bengaluru | Spindle Watch development and testing | 10:00 to 18:30, Monday to Friday |

## Who to call

- A gate pass, a visitor or a vehicle: the Office Administrator.
- A stores or dispatch question: the Stores & Logistics Lead.
- A safety question at the plant: the shift supervisor on duty.

Visitors sign in at the gate and wear safety shoes and glasses in the CNC and
fabrication bays.
"""

#: (date, name, note). The festival dates follow the Hindu and Islamic
#: calendars, so HR confirms each one by notice two weeks ahead.
_HOLIDAYS: tuple[tuple[date, str, str], ...] = (
    (date(2026, 4, 14), "Dr. Ambedkar Jayanti", ""),
    (date(2026, 5, 1), "Labour Day", ""),
    (date(2026, 8, 15), "Independence Day", ""),
    (date(2026, 9, 14), "Ganesh Chaturthi", ""),
    (date(2026, 10, 2), "Gandhi Jayanti", ""),
    (date(2026, 10, 19), "Ayudha Puja", "Shop-floor puja, plant closed"),
    (date(2026, 10, 20), "Vijayadashami", ""),
    (date(2026, 11, 9), "Balipadyami (Diwali)", "Diwali day is a Sunday, so the plant closes on the Monday"),
    (date(2026, 12, 25), "Christmas", ""),
    (date(2027, 1, 14), "Makar Sankranti and Pongal", ""),
    (date(2027, 1, 26), "Republic Day", ""),
    (date(2027, 3, 26), "Good Friday", ""),
)


def _holiday_page(ctx: Any) -> str:
    rows = [
        "| Date | Day | Holiday | Note |",
        "|---|---|---|---|",
    ]
    for d, name, note in _HOLIDAYS:
        rows.append(f"| {day_label(d)} | {d:%A} | {name} | {note} |")
    return (
        "# Holiday list 2026-27\n\n"
        "These are the paid company holidays for the financial year 2026-27, for "
        "Hosur and Bengaluru. A holiday on a Saturday or a Sunday has no day in "
        "lieu, except in the plant, where a worker on duty earns a compensatory "
        "off (see *Leave policy* in the People and Policies space).\n\n"
        + "\n".join(rows) + "\n\n"
        "## Notes\n\n"
        "- HR confirms the date of each festival by notice two weeks ahead, because "
        "the date follows the moon.\n"
        "- The plant may run on a holiday to meet a dispatch. The Production "
        "Manager then asks for overtime in the approval queue.\n"
    )


def _org_chart_page(ctx: Any) -> str:
    reports: dict[str, list[Any]] = {}
    for p in world.PEOPLE:
        reports.setdefault(p.manager or "owner", []).append(p)
    depts = {d.key: d.name for d in world.DEPARTMENTS}
    lines = [
        "# Org chart\n",
        "Each line is a person, the title and the department. A person sits under "
        "their manager. The list reads from the Managing Director down.\n",
        f"- **{world.OWNER.name}**, {world.OWNER.title}",
    ]

    def walk_down(key: str, depth: int) -> None:
        for p in sorted(reports.get(key, ()), key=lambda x: (x.dept, x.name)):
            lines.append(f"{'  ' * depth}- {p.name}, {p.title} ({depts[p.dept]})")
            walk_down(p.key, depth + 1)

    walk_down(world.OWNER.key, 1)
    lines.append("")
    return "\n".join(lines)


#: The company pages, in order. Titles are the reset marker (see the docstring).
COMPANY_PAGES: tuple[Page, ...] = (
    Page("About Kaveri", _about_page),
    Page("Plant locations", _LOCATIONS),
    Page("Holiday list 2026-27", _holiday_page),
    Page("Org chart", _org_chart_page),
)
COMPANY_TITLES: tuple[str, ...] = tuple(p.title for p in COMPANY_PAGES)


# ── The spaces ───────────────────────────────────────────────────────────

SPACES: tuple[Space, ...] = (
    Space(
        "team-kaveri-plant-ops", "Plant Operations",
        "SOPs for the Hosur CNC and fabrication bays.", "Factory",
        (Page("Plant operations handbook", _PLANT_HOME, (
            Page("SOP-01 CNC machine start-up and shut-down", _SOP_STARTUP),
            Page("SOP-02 CNC tool change and tool offsets", _SOP_TOOL),
            Page("SOP-03 First-article inspection", _SOP_FAI),
            Page("SOP-04 Lockout-tagout (LOTO)", _SOP_LOTO),
            Page("SOP-05 Forklift operation", _SOP_FORKLIFT),
            Page("SOP-06 Scrap and rework handling", _SOP_SCRAP),
            Page("SOP-07 Welding and fabrication bay safety", _SOP_WELD),
            Page("SOP-08 Preventive maintenance", _SOP_PM),
            Page("SOP-09 Shift handover", _SOP_HANDOVER),
            Page("SOP-10 5S and housekeeping", _SOP_5S),
        )),),
    ),
    Space(
        "team-kaveri-quality", "Quality Manual",
        "The ISO 9001 quality manual: NCR, CAPA, calibration and inspection.",
        "ShieldCheck",
        (Page("Quality manual", _QM_HOME, (
            Page("QM-01 Quality policy and objectives", _QM_POLICY),
            Page("QM-02 Non-conformance reports (NCR)", _QM_NCR),
            Page("QM-03 Corrective and preventive action (CAPA)", _QM_CAPA),
            Page("QM-04 Deviations and concessions (NCR waivers)", _QM_WAIVER),
            Page("QM-05 Calibration of measuring equipment", _QM_CAL),
            Page("QM-06 Incoming inspection", _QM_INCOMING),
            Page("QM-07 Customer complaints", _QM_COMPLAINTS),
            Page("QM-08 Internal audit", _QM_AUDIT),
            Page("QM-09 Approved supplier list", _supplier_page),
        )),),
    ),
    Space(
        "team-kaveri-commercial", "Sales and Purchasing",
        "The trading catalogue, the price list, and the discount, purchase and "
        "credit rules.", "Package",
        (
            Page("Trading catalogue", _CATALOGUE_HOME, (
                *(_category_page(title, cat, intro) for title, cat, intro in _TRADED),
                Page("Manufactured parts and assemblies", _manufactured_page),
            )),
            Page("Price list", _price_list_page, (
                Page("Discount bands and approvals", _DISCOUNTS),
            )),
            Page("Purchase policy", _PURCHASE, (
                Page("Capital expenditure policy", _CAPEX),
            )),
            Page("Customer credit policy", _CREDIT),
        ),
    ),
    Space(
        "team-kaveri-people", "People and Policies",
        "Leave, overtime, travel, onboarding and who to call.", "Users",
        (Page("HR handbook", _HR_HOME, (
            Page("Leave policy", _LEAVE),
            Page("Overtime and shift allowance", _OVERTIME),
            Page("Travel and expense policy", _TRAVEL),
            Page("New joiner onboarding", _ONBOARDING),
            Page("Department contacts", _contacts_page),
        )),),
    ),
    Space(
        "team-kaveri-software", "Software and IoT",
        "The handbook of the software and IoT team.", "Cpu",
        (Page("Software and IoT handbook", _SW_HOME, (
            Page("Spindle monitoring: how it works", _SW_ARCH),
            Page("Releases and on-call", _SW_RELEASE),
            Page("Code review and branching", _SW_REVIEW),
        )),),
    ),
)

SPACE_SLUGS: tuple[str, ...] = tuple(s.slug for s in SPACES)


def walk(pages: tuple[Page, ...], parent: Page | None = None):
    """Each page with its parent, parents first."""
    for page in pages:
        yield page, parent
        yield from walk(page.children, page)


def page_count() -> int:
    return sum(1 for s in SPACES for _ in walk(s.pages))


# ── Guard ────────────────────────────────────────────────────────────────

def guard_org(ctx: Any) -> None:
    """Refuse a run against Kite or Northwind, or with the wrong tenant bound."""
    bound = ctx.conn.execute(
        "SELECT current_setting('app.tenant_id', true)").fetchone()
    if not bound or str(bound[0] or "") != str(ctx.org_id):
        raise RuntimeError("the bound tenant is not ctx.org_id: refusing")
    row = ctx.conn.execute(
        "SELECT slug FROM organization WHERE id = %s", (str(ctx.org_id),)).fetchone()
    if row is None:
        raise RuntimeError(f"no organization {ctx.org_id}: refusing")
    if row[0] in FORBIDDEN_ORG_SLUGS:
        raise RuntimeError(f"org slug {row[0]!r} is not ours: refusing")


# ── seed / reset / verify ────────────────────────────────────────────────

def _as() -> str:
    return world.OWNER.email


def _call(ctx: Any, method: str, path: str, **kw: Any) -> Any:
    return ctx.api.call(method, path, as_=_as(), **kw)


def _ensure_space(ctx: Any, space: Space, existing: dict[str, dict]) -> str:
    found = existing.get(space.slug)
    if found is not None:
        return str(found["id"])
    made = _call(ctx, "POST", "/knowledge/spaces", json={
        "name": space.name,
        "slug": space.slug,
        "purpose": space.purpose,
        "icon": space.icon,
        "grants": [{"subject": "org", "level": "read"}],
    })
    return str(made["id"])


def _ensure_page(ctx: Any, space_id: str, parent_id: str | None, page: Page,
                 existing: dict[tuple[str | None, str], dict],
                 stats: dict[str, int]) -> str:
    body = render(page, ctx)
    check_fictional(body)
    found = existing.get((parent_id, page.title))
    if found is None:
        made = _call(ctx, "POST", "/knowledge/pages", json={
            "space_id": space_id, "parent_id": parent_id,
            "title": page.title, "body_md": body,
        })
        page_id = str(made["id"])
        _call(ctx, "POST", f"/knowledge/pages/{page_id}/publish")
        stats["created"] += 1
        return page_id
    page_id = str(found["id"])
    full = _call(ctx, "GET", f"/knowledge/pages/{page_id}")
    if (full.get("body_md") or "") != body:
        _call(ctx, "PATCH", f"/knowledge/pages/{page_id}", json={"body_md": body})
        stats["updated"] += 1
    if full.get("state") == "draft":
        _call(ctx, "POST", f"/knowledge/pages/{page_id}/publish")
        stats["published"] += 1
    return page_id


def seed(ctx: Any) -> dict[str, int]:
    """Make the spaces and the pages through the gateway, as the OWNER."""
    guard_org(ctx)
    stats = {"created": 0, "updated": 0, "published": 0}
    listed = _call(ctx, "GET", "/knowledge/spaces") or {}
    spaces = {s["slug"]: s for s in listed.get("spaces", [])}
    for space in SPACES:
        space_id = _ensure_space(ctx, space, spaces)
        rows = (_call(ctx, "GET", f"/knowledge/pages?space={space_id}") or {}).get("pages", [])
        existing = {(r.get("parent_id"), r["title"]): r for r in rows}
        ids: dict[int, str] = {}
        for page, parent in walk(space.pages):
            parent_id = ids[id(parent)] if parent is not None else None
            ids[id(page)] = _ensure_page(ctx, space_id, parent_id, page, existing, stats)
    company = spaces.get(COMPANY_SLUG)
    if company is None or company.get("kind") != "company":
        raise RuntimeError("the Company space is missing: GET /knowledge/spaces makes it")
    company_id = str(company["id"])
    rows = (_call(ctx, "GET", f"/knowledge/pages?space={company_id}") or {}).get("pages", [])
    existing = {(r.get("parent_id"), r["title"]): r for r in rows}
    for page in COMPANY_PAGES:
        _ensure_page(ctx, company_id, None, page, existing, stats)
    print(f"  knowledge: {len(SPACES)} spaces, {page_count()} pages, "
          f"{len(COMPANY_PAGES)} company pages "
          f"({stats['created']} new, {stats['updated']} changed)")
    return stats


#: The space ids of this slice, inside the bound org. Every reset statement
#: reads it, so no statement can reach another space.
_OUR_SPACES = (
    "SELECT id FROM kb_spaces WHERE organization_id = %s AND kind = 'team' "
    "AND slug = ANY(%s)"
)


#: The page ids of the company pages, inside the bound org. The parameters are
#: (org, owner email, titles) after the leading org of the outer statement.
_OUR_COMPANY_PAGES = (
    "SELECT p.id FROM kb_pages p JOIN kb_spaces s ON s.id = p.space_id "
    "WHERE s.organization_id = %s AND s.kind = 'company' AND s.slug = 'company' "
    "AND p.parent_id IS NULL AND p.author_email = %s AND p.title = ANY(%s)"
)


def reset(ctx: Any) -> None:
    """Delete this slice's pages by SQL (the API has no delete). Keep the spaces."""
    guard_org(ctx)
    org = str(ctx.org_id)
    slugs = list(SPACE_SLUGS)
    with ctx.conn.transaction():
        ctx.conn.execute(
            f"DELETE FROM kb_chunks WHERE organization_id = %s "
            f"AND space_id IN ({_OUR_SPACES})", (org, org, slugs))
        ctx.conn.execute(
            f"DELETE FROM kb_entities WHERE organization_id = %s "
            f"AND space_id IN ({_OUR_SPACES})", (org, org, slugs))
        ctx.conn.execute(
            f"DELETE FROM kb_pages WHERE organization_id = %s "
            f"AND space_id IN ({_OUR_SPACES})", (org, org, slugs))
        # The Company space stays. Only the root pages that the OWNER wrote
        # with one of our titles go, so a member's page survives.
        args = (org, org, world.OWNER.email, list(COMPANY_TITLES))
        # A page chunk names its page in source_id. A file chunk names it in page_id.
        ctx.conn.execute(
            f"DELETE FROM kb_chunks WHERE organization_id = %s "
            f"AND (source_id IN ({_OUR_COMPANY_PAGES}) "
            f"OR page_id IN ({_OUR_COMPANY_PAGES}))", args + args[1:])
        ctx.conn.execute(
            f"DELETE FROM kb_entities WHERE organization_id = %s "
            f"AND page_id IN ({_OUR_COMPANY_PAGES})", args)
        ctx.conn.execute(
            f"DELETE FROM kb_pages WHERE organization_id = %s "
            f"AND id IN ({_OUR_COMPANY_PAGES})", args)


def verify(ctx: Any) -> dict[str, int]:
    """Count this slice's rows in the bound org."""
    org = str(ctx.org_id)
    slugs = list(SPACE_SLUGS)
    spaces = ctx.conn.execute(
        "SELECT count(*) FROM kb_spaces WHERE organization_id = %s AND kind = 'team' "
        "AND slug = ANY(%s) AND archived_at IS NULL", (org, slugs)).fetchone()[0]
    pages, published, nested = ctx.conn.execute(
        "SELECT count(*), count(*) FILTER (WHERE state = 'published'), "
        "count(*) FILTER (WHERE parent_id IS NOT NULL) "
        f"FROM kb_pages WHERE organization_id = %s AND state <> 'archived' "
        f"AND space_id IN ({_OUR_SPACES})", (org, org, slugs)).fetchone()
    company = ctx.conn.execute(
        "SELECT count(*) FROM kb_pages p JOIN kb_spaces s ON s.id = p.space_id "
        "WHERE p.organization_id = %s AND p.state <> 'archived' "
        "AND s.organization_id = %s AND s.kind = 'company' AND s.slug = 'company' "
        "AND p.parent_id IS NULL AND p.author_email = %s AND p.title = ANY(%s)",
        (org, org, world.OWNER.email, list(COMPANY_TITLES))).fetchone()[0]
    return {
        "kb_company_pages": int(company),
        "kb_spaces": int(spaces),
        "kb_pages": int(pages),
        "kb_pages_published": int(published),
        "kb_pages_nested": int(nested),
    }
