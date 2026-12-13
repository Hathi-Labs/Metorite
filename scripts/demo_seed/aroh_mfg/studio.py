"""Studio slice (S9, S9b) of the Aroh manufacturing demo: five live Studio apps.

The OWNER of Kaveri Precision Industries holds five apps in AI Studio. Each
app has one published version and 12 to 26 records. Each app ties to one
storyline of ``world.STORYLINES``:

* ``kaveri-rfq-intake``: the RFQ intake form of the Nilgiri bracket ramp;
* ``kaveri-ncr-tracker``: the NCR tracker of the Nilgiri PPAP and quality work;
* ``kaveri-dispatch-checklist``: the dispatch checklist of the Deccan shutdown kit;
* ``kaveri-spindle-pilot``: the sensor log of the Sahyadri spindle pilot;
* ``kaveri-po-followup``: the PO and credit follow-up of Tungabhadra.

How it writes. ``seed`` acts through the gateway as the OWNER
(``ctx.api.call``), on the routes of ``gateway/routes/studio/packages.py``:

* ``POST /studio/packages`` with a hand-written manifest. The store makes a
  PRIVATE DRAFT: one ``apps`` row and one ``studio_draft_revisions`` row;
* ``POST /studio/packages/<id>/versions`` publishes the draft as version 1.
  In one transaction the store writes the ``app_versions`` row, sets
  ``apps.status = 'live'``, projects the object into ``studio_objects`` and
  ``studio_object_fields``, and writes an ``app_audit`` row. While
  ``PACKAGE_HOST_ORGS`` holds the org, it also keeps the PRIVATE install of
  the OWNER (``package_install``, scope ``private``). It makes no share
  (``app_grants``), no org or group install, and it keeps
  ``apps.visibility = 'private'``;
* ``GET /studio/packages``, ``GET /studio/packages/<id>/delete-preview`` and
  ``DELETE /studio/packages/<id>`` for ``reset``. The delete purges the
  records, and the cascade from ``apps`` takes the version, the objects, the
  install and the history.

The gateway gives each package a new id, so the seed finds its own rows by
the manifest id (``MANIFEST_IDS``) in the OWNER's own list. The list holds
only the packages of the caller in the bound org. Then ``seed`` sets the
``created_at`` and ``updated_at`` of its own rows to dates before the run day,
by SQL inside the bound tenant, so the library shows "3d ago" and not
"just now".

The records. The record routes refuse a script on purpose: a write through
the action door (``/studio/apps/<id>/actions/<id>``) or the CSV import needs
the signed ``X-Studio-Direct`` proof of the browser, and only the BFF holds
its key. So ``seed`` writes each record by SQL, in the bound tenant, through
``ctx.conn``. It writes the rows that ``objects_store.apply_writes`` writes
for a create: one ``studio_records`` row, its ``studio_record_hot`` rows and
one ``studio_record_changes`` row. The library code of the store
(``acb_common.studio_fields``) checks and encodes each value, and the field
list comes from the stored ``studio_object_fields`` of the published object.
Each record id is ``sid("studio-record", "<manifest id>:<n>")``. The org lock
of the store is held during the writes.

The flag. Each route answers 404 unless ``STUDIO_ORGS`` holds the org id (or
``*``). Default: empty, so off. ``scripts/dev_up.sh`` sets ``STUDIO_ORGS=*``.
On the Aroh test VM, S7 must set ``STUDIO_ORGS`` to ``world.ORG_ID``. The page
``/studio`` itself needs only the member grant ``feature:studio``. Without the
flag, the Apps section shows its empty state.

Nothing reaches outside the stack. Proof, by construction and by test:

* the seed calls only the five routes of :data:`ROUTES`. It never calls an
  install, a share, a template create, a keep, an approval or the action door;
* the publish and the SQL writes emit no record event and no form event. Only
  the action door emits them, so no workflow starts on a seeded record;
* each manifest holds only ``studio``, ``id``, ``name``, ``purpose``,
  ``team``, ``objects``, ``actions`` (``object:*`` only) and ``views``. It
  holds no ``connections``, ``workflows``, ``skill``, ``shell``, ``runtime``,
  ``contributes``, ``logo`` or ``samples``, no ``url`` field and no URL text;
* ``verify`` counts the shares, the installs that are not the OWNER's private
  install, and the apps that are not private. The tests require each to be 0.

No model call. The manifests and the records are Python literals and
templates in this file. The seed calls no assistant route, no Mira tool and
no builder chat, and it reads no model key. The publish of the store runs no
model and no lint service. ``tests/unit/test_aroh_mfg_studio.py`` records
each gateway call and fails on any path outside :data:`ROUTES`.

Fence (R7): ``tests/unit/test_aroh_mfg_studio.py``.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any

from . import world
from .ctx import sid

#: The org slugs this slice never touches.
FORBIDDEN_ORG_SLUGS = frozenset({"default", "northwind-demo"})

#: The top-level manifest keys that the seed may write. Any other key could
#: reach outside the draft (a connection, a workflow, a chat skill, a nav entry).
ALLOWED_KEYS = frozenset({"studio", "id", "name", "purpose", "team", "objects",
                          "actions", "views"})

#: The routes that the seed may call. Fence: the recording Api of the test.
ROUTES = (
    ("POST", "/studio/packages"),
    ("GET", "/studio/packages"),
    ("POST", "/studio/packages/{id}/versions"),
    ("GET", "/studio/packages/{id}/delete-preview"),
    ("DELETE", "/studio/packages/{id}"),
)

#: The release notes of the one version of each app.
RELEASE_NOTES = "First version for the Kaveri team."


# ── The apps ─────────────────────────────────────────────────────────────

def _field(key: str, type_: str, **extra: Any) -> dict[str, Any]:
    return {"key": key, "type": type_, **extra}


def _select(key: str, options: tuple[str, ...], **extra: Any) -> dict[str, Any]:
    return {"key": key, "type": "select", "options": list(options), **extra}


def _crud(obj: str) -> list[dict[str, str]]:
    """The five record actions of one object, as the store templates name them."""
    return [
        {"id": "find", "uses": f"object:{obj}.list"},
        {"id": f"{obj}_get", "uses": f"object:{obj}.get"},
        {"id": f"{obj}_create", "uses": f"object:{obj}.create"},
        {"id": f"{obj}_update", "uses": f"object:{obj}.update"},
        {"id": f"{obj}_delete", "uses": f"object:{obj}.delete"},
    ]


def _views(obj: str, group_by: str, title: str, meta: list[str],
           columns: list[str], form: list[str]) -> list[dict[str, Any]]:
    """A board, a table, a record page and a form of one object."""
    return [
        {"id": "board", "block": "board", "source": {"object": obj},
         "group_by": group_by, "card": {"title": title, "meta": meta}},
        {"id": "list", "block": "table", "source": {"object": obj}, "columns": columns},
        {"id": f"{obj}_page", "block": "detail", "object": obj,
         "fields": columns + [k for k in form if k not in columns]},
        {"id": "new", "block": "form", "object": obj, "fields": form,
         "submit": f"{obj}_create"},
    ]


def _app(mid: str, name: str, purpose: str, team: str, obj: str,
         fields: list[dict[str, Any]], group_by: str, title: str, meta: list[str],
         columns: list[str], form: list[str]) -> dict[str, Any]:
    return {
        "studio": 1, "id": mid, "name": name, "purpose": purpose, "team": team,
        "objects": [{"name": obj, "fields": fields}],
        "actions": _crud(obj),
        "views": _views(obj, group_by, title, meta, columns, form),
    }


def _rfq_intake() -> dict[str, Any]:
    c = world.customer("nilgiri")
    return _app(
        "kaveri-rfq-intake", "RFQ intake",
        f"Log each RFQ, as the {c.name} bracket enquiry, and move it from new to quoted.",
        "sales", "rfq",
        [_field("title", "text", required=True), _field("customer", "text", required=True),
         _field("contact", "text"), _field("part", "text"), _field("drawing_rev", "text"),
         _field("qty_per_month", "number"), _field("target_price", "money"),
         _field("quote_due", "date"),
         _select("stage", ("new", "costing", "quoted", "won", "lost")),
         _field("notes", "longText")],
        "stage", "title", ["customer", "quote_due"],
        ["title", "customer", "part", "qty_per_month", "quote_due", "stage"],
        ["title", "customer", "contact", "part", "drawing_rev", "qty_per_month",
         "target_price", "quote_due", "notes"])


def _ncr_tracker() -> dict[str, Any]:
    c = world.customer("nilgiri")
    return _app(
        "kaveri-ncr-tracker", "NCR tracker",
        f"Track each non-conformance through the 8D steps, as the {c.name} PPAP findings.",
        "quality", "ncr",
        [_field("title", "text", required=True), _field("ncr_no", "text"),
         _field("customer", "text"), _field("part", "text"),
         _field("qty_affected", "number"), _field("raised_on", "date"),
         _select("stage", ("D2 problem", "D3 containment", "D4 root cause",
                           "D5 action", "D7 verify", "closed")),
         _select("severity", ("minor", "major", "critical")),
         _field("root_cause", "longText"), _field("action", "longText")],
        "stage", "title", ["customer", "severity"],
        ["title", "ncr_no", "customer", "part", "severity", "stage"],
        ["title", "ncr_no", "customer", "part", "qty_affected", "raised_on",
         "severity", "root_cause", "action"])


def _dispatch_checklist() -> dict[str, Any]:
    c = world.customer("deccan")
    s = world.supplier("orbit-bearings")
    return _app(
        "kaveri-dispatch-checklist", "Dispatch checklist",
        f"Check each dispatch before the truck leaves, as the {c.name} shutdown kit "
        f"with bearings from {s.name}.",
        "operations", "dispatch",
        [_field("title", "text", required=True), _field("order_ref", "text"),
         _field("customer", "text"), _field("ship_on", "date"),
         _field("transporter", "text"), _field("bearings_received", "checkbox"),
         _field("drawing_rev_checked", "checkbox"), _field("packed_and_tagged", "checkbox"),
         _field("invoice_ready", "checkbox"),
         _select("status", ("planned", "packing", "ready", "shipped")),
         _field("notes", "longText")],
        "status", "title", ["customer", "ship_on"],
        ["title", "order_ref", "customer", "ship_on", "transporter", "status"],
        ["title", "order_ref", "customer", "ship_on", "transporter",
         "bearings_received", "drawing_rev_checked", "packed_and_tagged",
         "invoice_ready", "notes"])


def _spindle_pilot() -> dict[str, Any]:
    c = world.customer("sahyadri")
    return _app(
        "kaveri-spindle-pilot", "Spindle pilot log",
        f"Log the sensor fit and the alerts of each spindle in the {c.name} pilot.",
        "software", "spindle",
        [_field("title", "text", required=True), _field("machine", "text"),
         _field("sensor_id", "text"), _field("fitted_on", "date"),
         _field("bearing_temp_c", "number"), _field("vibration_mm_s", "number"),
         _select("state", ("to fit", "fitted", "watch", "alert", "fixed")),
         _field("notes", "longText")],
        "state", "title", ["machine", "sensor_id"],
        ["title", "machine", "sensor_id", "fitted_on", "state"],
        ["title", "machine", "sensor_id", "fitted_on", "bearing_temp_c",
         "vibration_mm_s", "notes"])


def _po_followup() -> dict[str, Any]:
    c = world.customer("tungabhadra")
    return _app(
        "kaveri-po-followup", "PO and credit follow-up",
        f"Follow each customer PO and its credit terms, as the {c.name} tender order.",
        "finance", "followup",
        [_field("title", "text", required=True), _field("customer", "text"),
         _field("deal_ref", "text"), _field("po_value", "money"),
         _field("credit_days", "number"), _field("next_call", "date"),
         _select("stage", ("waiting for PO", "terms agreed", "PO received",
                           "credit approved", "closed")),
         _field("notes", "longText")],
        "stage", "title", ["customer", "next_call"],
        ["title", "customer", "deal_ref", "po_value", "next_call", "stage"],
        ["title", "customer", "deal_ref", "po_value", "credit_days", "next_call",
         "notes"])


@dataclass(frozen=True)
class Item:
    key: str
    storyline: str  # a key of world.STORYLINES
    days_ago: int  # the age of the draft, from the run day
    manifest: dict[str, Any]


def build_items() -> tuple[Item, ...]:
    """The five apps, from the world. Pure and deterministic."""
    return (
        Item("rfq-intake", "nilgiri-ramp", 12, _rfq_intake()),
        Item("ncr-tracker", "nilgiri-ramp", 9, _ncr_tracker()),
        Item("dispatch-checklist", "deccan-shutdown", 6, _dispatch_checklist()),
        Item("spindle-pilot", "sahyadri-iot", 4, _spindle_pilot()),
        Item("po-followup", "tungabhadra-po", 2, _po_followup()),
    )


#: The manifest ids of this slice. ``reset`` and ``verify`` read only these.
MANIFEST_IDS: tuple[str, ...] = tuple(i.manifest["id"] for i in build_items())


# ── The records ──────────────────────────────────────────────────────────

@dataclass(frozen=True)
class Rec:
    """One record of one app. ``data`` holds the values as the door takes them."""

    key: str  # "<manifest id>:<n>", the key of its sid
    storyline: str  # a key of world.STORYLINES
    hero: bool  # True for a record that names a fact of the storyline itself
    author: str  # a person key, or "owner"
    data: dict[str, Any]


def _day(today: date, offset: int) -> str:
    return (today + timedelta(days=offset)).isoformat()


def _friday_after(d: date) -> date:
    """The rule of the email slice, so the RFQ due date agrees with the mail."""
    return d + timedelta(days=(4 - d.weekday()) % 7 or 7)


def _inr(rupees: int) -> dict[str, Any]:
    return {"minor": rupees * 100, "currency": "INR"}


def _plain_customers() -> list[world.Customer]:
    return [c for c in world.CUSTOMERS if not c.hero]


def _rfq_records(today: date) -> list[Rec]:
    """24 RFQs. The first two are the Nilgiri bracket RFQ of Raghav."""
    mid, story = "kaveri-rfq-intake", "nilgiri-ramp"
    nilgiri, deccan = world.customer("nilgiri"), world.customer("deccan")
    tbw, sahyadri = world.customer("tungabhadra"), world.customer("sahyadri")
    raghav = nilgiri.contacts[0].name
    bracket = world.product("KPI-MP-105")
    friday = _friday_after(today - timedelta(days=1))
    out = [
        Rec(f"{mid}:01", story, True, "kavya", {
            "title": f"Nilgiri: {bracket.name} {bracket.sku}, 4,500 a month",
            "customer": nilgiri.name, "contact": raghav,
            "part": f"{bracket.sku} {bracket.name}", "drawing_rev": "B",
            "qty_per_month": 4500, "target_price": _inr(bracket.price_inr),
            "quote_due": friday.isoformat(), "stage": "costing",
            "notes": ("Revised quote for the new volume. Q-2431 was for 4,000 a month. "
                      "Raghav also wants the PPAP sample date before their sourcing "
                      "meeting.")}),
        Rec(f"{mid}:02", story, True, "kavya", {
            "title": f"Nilgiri: {bracket.name} {bracket.sku}, 4,000 a month",
            "customer": nilgiri.name, "contact": raghav,
            "part": f"{bracket.sku} {bracket.name}", "drawing_rev": "B",
            "qty_per_month": 4000, "target_price": _inr(bracket.price_inr),
            "quote_due": _day(today, -10), "stage": "quoted",
            "notes": ("Q-2431 sent. Tooling 1,85,000 one time. PPAP level 3 in 5 weeks "
                      "from the sample approval.")}),
        Rec(f"{mid}:03", "deccan-shutdown", True, "vikram", {
            "title": "Deccan: kiln inlet seal and bearings shutdown kit",
            "customer": deccan.name, "contact": deccan.contacts[0].name,
            "part": "KPI-FA-202 Kiln inlet seal assembly", "drawing_rev": "C",
            "qty_per_month": 1, "target_price": _inr(world.deal("DL-2042").value_inr),
            "quote_due": _day(today, -35), "stage": "won",
            "notes": "Q-2398 accepted. On site a week before the January shutdown."}),
        Rec(f"{mid}:04", "tungabhadra-po", True, "kavya", {
            "title": "Tungabhadra: filter press frames and valves",
            "customer": tbw.name, "contact": tbw.contacts[0].name,
            "part": "KPI-FA-205 Filter press frame", "drawing_rev": "A",
            "qty_per_month": 6, "target_price": _inr(world.deal("DL-2044").value_inr),
            "quote_due": _day(today, -22), "stage": "quoted",
            "notes": "Q-2420 sent. The PO waits on 60-day credit terms."}),
        Rec(f"{mid}:05", "sahyadri-iot", True, "arvind", {
            "title": "Sahyadri: spindle nose, hardened, for the pilot machines",
            "customer": sahyadri.name, "contact": sahyadri.contacts[0].name,
            "part": "KPI-MP-106 Spindle nose, hardened", "drawing_rev": "A",
            "qty_per_month": 12, "target_price": _inr(world.product("KPI-MP-106").price_inr),
            "quote_due": _day(today, 6), "stage": "new",
            "notes": "Spare spindle noses for the 12 pilot machines."}),
    ]
    parts = [p for p in world.PRODUCTS if p.sku.startswith(("KPI-MP", "KPI-FA"))]
    stages = ("new", "costing", "quoted", "quoted", "won", "lost", "costing", "new")
    qtys = (250, 400, 600, 800, 1200, 1500, 2000, 3000)
    authors = ("kavya", "vikram", "kavya", "owner")
    for i, c in enumerate(_plain_customers()[:19]):
        p = parts[(i * 3) % len(parts)]
        stage = stages[i % len(stages)]
        due = (-(3 + i % 15)) if stage in ("won", "lost", "quoted") else (2 + i % 12)
        out.append(Rec(f"{mid}:{len(out) + 1:02d}", story, False, authors[i % len(authors)], {
            "title": f"{c.name}: {p.name}", "customer": c.name,
            "contact": c.contacts[0].name, "part": f"{p.sku} {p.name}",
            "drawing_rev": "ABC"[i % 3], "qty_per_month": qtys[i % len(qtys)],
            "target_price": _inr(p.price_inr), "quote_due": _day(today, due),
            "stage": stage,
            "notes": f"Enquiry from {c.city}. Same intake as the Nilgiri RFQ."}))
    return out


def _ncr_records(today: date) -> list[Rec]:
    """16 NCRs. The first two are the Nilgiri burrs of lot S-0412."""
    mid, story = "kaveri-ncr-tracker", "nilgiri-ramp"
    nilgiri = world.customer("nilgiri")
    bracket = world.product("KPI-MP-105")
    thursday = _friday_after(today - timedelta(days=1)) - timedelta(days=1)
    out = [
        Rec(f"{mid}:01", story, True, "lakshmi", {
            "title": "Burrs on the bore edge, lot S-0412", "ncr_no": "NCR-0412-A",
            "customer": nilgiri.name, "part": f"{bracket.sku} {bracket.name}",
            "qty_affected": 7, "raised_on": _day(today, -4), "stage": "D4 root cause",
            "severity": "major",
            "root_cause": "The deburring step was skipped on the second VMC.",
            "action": (f"Replace all 50 samples with pieces inspected 100%. 8D report "
                       f"to Nilgiri quality by {thursday.isoformat()}.")}),
        Rec(f"{mid}:02", story, True, "lakshmi", {
            "title": "Bore 0.04 mm oversize, lot S-0412", "ncr_no": "NCR-0412-B",
            "customer": nilgiri.name, "part": f"{bracket.sku} {bracket.name}",
            "qty_affected": 2, "raised_on": _day(today, -4), "stage": "D3 containment",
            "severity": "major",
            "root_cause": "Under study. The boring tool offset is the first suspect.",
            "action": "Remaining stock on hold. Check each bore with the air gauge."}),
    ]
    defects = (
        ("Burr on the cross hole", "minor", "The deburring checks on VMC-2 were skipped."),
        ("Thread gauge no-go fails", "major", "Worn tap. The tool life count was not kept."),
        ("Weld spatter on the frame", "minor", "The anti-spatter spray ran out on shift 2."),
        ("Paint thickness below 80 microns", "minor", "The spray gun pressure dropped."),
        ("Wrong drawing revision used", "critical", "The old print stayed at the machine."),
        ("Hardness below the drawing", "major", "The furnace soak time was short."),
        ("Dent on the flange face", "minor", "No separator in the bin during transit."),
    )
    stages = ("closed", "D7 verify", "D5 action", "closed", "D4 root cause", "closed", "D2 problem")
    parts = [p for p in world.PRODUCTS if p.sku.startswith(("KPI-MP", "KPI-FA"))]
    plain = _plain_customers()
    for i in range(14):
        title, severity, cause = defects[i % len(defects)]
        p = parts[(i * 5 + 1) % len(parts)]
        c = plain[(i * 4 + 2) % len(plain)]
        stage = stages[i % len(stages)]
        raised = -(5 + i * 3)
        out.append(Rec(f"{mid}:{len(out) + 1:02d}", story, False, "lakshmi", {
            "title": f"{title}, {p.sku}", "ncr_no": f"NCR-{2390 + i}",
            "customer": c.name, "part": f"{p.sku} {p.name}",
            "qty_affected": 3 + (i * 7) % 40, "raised_on": _day(today, raised),
            "stage": stage, "severity": severity, "root_cause": cause,
            "action": ("Closed after the check of three lots." if stage == "closed"
                       else "Containment in place. The 8D runs as for lot S-0412.")}))
    return out


def _dispatch_records(today: date) -> list[Rec]:
    """20 dispatches. The first three are the Deccan kit and PO-7731."""
    mid, story = "kaveri-dispatch-checklist", "deccan-shutdown"
    deccan = world.customer("deccan")
    orbit = world.supplier("orbit-bearings").name
    truck = next(s.name for s in world.SUPPLIERS if s.category.startswith("Freight"))
    part_day, balance_day = today + timedelta(days=2), today + timedelta(days=9)
    out = [
        Rec(f"{mid}:01", story, True, "harish", {
            "title": "Deccan shutdown kit: kiln inlet seal, rev C",
            "order_ref": "Q-2398", "customer": deccan.name,
            "ship_on": _day(today, 11), "transporter": truck,
            "bearings_received": False, "drawing_rev_checked": True,
            "packed_and_tagged": False, "invoice_ready": False, "status": "packing",
            "notes": (f"The kit cannot leave without the 20 bearings 22220 E of PO-7731. "
                      f"{orbit} is late. Ship to Belagavi a week before the shutdown.")}),
        Rec(f"{mid}:02", story, True, "harish", {
            "title": "PO-7731: 8 bearings 22220 E, part dispatch from Orbit",
            "order_ref": "PO-7731", "customer": deccan.name,
            "ship_on": part_day.isoformat(), "transporter": truck,
            "bearings_received": False, "drawing_rev_checked": False,
            "packed_and_tagged": False, "invoice_ready": False, "status": "planned",
            "notes": f"{orbit} dispatches 8 pieces. Ask for the docket number."}),
        Rec(f"{mid}:03", story, True, "harish", {
            "title": "PO-7731: balance 12 bearings 22220 E",
            "order_ref": "PO-7731", "customer": deccan.name,
            "ship_on": balance_day.isoformat(), "transporter": truck,
            "bearings_received": False, "drawing_rev_checked": False,
            "packed_and_tagged": False, "invoice_ready": False, "status": "planned",
            "notes": "After customs clearance at Chennai port. Harish tracks the date."}),
    ]
    traded = [p for p in world.PRODUCTS if p.sku.startswith("TRD-")]
    plain = _plain_customers()
    for i in range(17):
        p = traded[(i * 3) % len(traded)]
        c = plain[(i * 5 + 1) % len(plain)]
        shipped = i < 11
        status = "shipped" if shipped else ("ready", "packing", "planned")[i % 3]
        out.append(Rec(f"{mid}:{len(out) + 1:02d}", story, False, "harish", {
            "title": f"{c.name}: {p.name}", "order_ref": f"SO-{5120 + i}",
            "customer": c.name,
            "ship_on": _day(today, -(2 + i * 2) if shipped else 1 + i % 6),
            "transporter": truck, "bearings_received": True,
            "drawing_rev_checked": shipped or status == "ready",
            "packed_and_tagged": shipped or status == "ready",
            "invoice_ready": shipped, "status": status,
            "notes": f"Delivered to {c.city}." if shipped else f"For {c.city}."}))
    return out


def _spindle_records(today: date) -> list[Rec]:
    """12 spindles, one for each pilot machine. Spindle 4 had the worn belt."""
    mid, story = "kaveri-spindle-pilot", "sahyadri-iot"
    out: list[Rec] = []
    for n in range(1, 13):
        data: dict[str, Any] = {
            "title": f"Spindle {n}", "machine": f"Sahyadri Pune, VMC-{n:02d}"}
        if n == 1:
            data.update(sensor_id="SNS-0001", fitted_on=_day(today, -10),
                        bearing_temp_c=41, vibration_mm_s=1.8, state="fitted",
                        notes="Pilot sensor. Normal readings for the first week.")
        elif n == 4:
            data.update(sensor_id="SNS-0004", fitted_on=_day(today, -10),
                        bearing_temp_c=47, vibration_mm_s=6.4, state="fixed",
                        notes=("Vibration rise above 9,000 rpm. Sahyadri maintenance "
                               "found a worn belt and changed it."))
        else:
            data.update(state="to fit", notes="Fit in the next phase of the pilot.")
        out.append(Rec(f"{mid}:{n:02d}", story, n in (1, 4), "arvind", data))
    return out


def _followup_records(today: date) -> list[Rec]:
    """18 follow-ups. The first two are the Tungabhadra PO and its credit."""
    mid, story = "kaveri-po-followup", "tungabhadra-po"
    tbw, dl44 = world.customer("tungabhadra"), world.deal("DL-2044")
    out = [
        Rec(f"{mid}:01", story, True, "anita", {
            "title": "Tungabhadra: PO for filter press frames and valves",
            "customer": tbw.name, "deal_ref": dl44.key, "po_value": _inr(dl44.value_inr),
            "credit_days": 60, "next_call": _day(today, 1), "stage": "waiting for PO",
            "notes": ("They won the municipal tender. The PO is ready and waits only "
                      "on 60-day credit terms.")}),
        Rec(f"{mid}:02", story, True, "anita", {
            "title": "Tungabhadra: credit limit to 15 lakh",
            "customer": tbw.name, "deal_ref": dl44.key, "po_value": _inr(dl44.value_inr),
            "credit_days": 60, "next_call": _day(today, 2), "stage": "terms agreed",
            "notes": ("Payment record is good: 52 days on average. The credit limit "
                      "approval waits for Ishaan.")}),
    ]
    stage_of = {"PO awaited": "waiting for PO", "Negotiation": "terms agreed",
                "Won": "PO received"}
    heroes = {s.deal for s in world.STORYLINES}
    deals = [d for d in world.DEALS if d.key not in heroes and d.stage in stage_of]
    for i, d in enumerate(deals[:16]):
        stage = stage_of[d.stage]
        if stage == "PO received" and i % 2:
            stage = ("credit approved", "closed")[i % 4 == 3]
        out.append(Rec(f"{mid}:{len(out) + 1:02d}", story, False,
                       ("anita", "kavya", "vikram")[i % 3], {
                           "title": f"{world.customer(d.customer).name}: {d.title}",
                           "customer": world.customer(d.customer).name,
                           "deal_ref": d.key, "po_value": _inr(d.value_inr),
                           "credit_days": (30, 45, 60)[i % 3],
                           "next_call": _day(today, 1 + i % 10), "stage": stage,
                           "notes": "Same follow-up as the Tungabhadra order."}))
    return out


_BUILDERS: dict[str, Callable[[date], list[Rec]]] = {
    "rfq-intake": _rfq_records,
    "ncr-tracker": _ncr_records,
    "dispatch-checklist": _dispatch_records,
    "spindle-pilot": _spindle_records,
    "po-followup": _followup_records,
}


def build_records(today: date) -> dict[str, tuple[Rec, ...]]:
    """The records of each app, by item key. Pure and deterministic."""
    return {key: tuple(make(today)) for key, make in _BUILDERS.items()}


# ── The gateway ──────────────────────────────────────────────────────────

def _call(ctx: Any, method: str, path: str, **kw: Any) -> Any:
    try:
        return ctx.api.call(method, path, **kw)
    except RuntimeError as exc:
        if "-> 404" in str(exc) and path == "/studio/packages":
            raise RuntimeError(
                f"studio: the gateway answers 404 on {path}. STUDIO_ORGS must hold "
                f"{world.ORG_ID} (or *)") from exc
        raise


def _own(ctx: Any) -> list[dict[str, Any]]:
    """The OWNER's packages of this slice, by manifest id."""
    listed = (_call(ctx, "GET", "/studio/packages") or {}).get("packages", [])
    return [p for p in listed if p.get("manifest_id") in MANIFEST_IDS]


def guard_org(ctx: Any) -> None:
    """Refuse a run against Kite or Northwind, or with the wrong tenant bound."""
    if str(ctx.org_id) != str(world.ORG_ID):
        raise RuntimeError("ctx.org_id is not the Kaveri org: refusing")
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

def reset(ctx: Any) -> None:
    """Delete the OWNER's packages of this slice through the delete route."""
    guard_org(ctx)
    for p in _own(ctx):
        pid = p["id"]
        preview = _call(ctx, "GET", f"/studio/packages/{pid}/delete-preview") or {}
        out = _call(ctx, "DELETE", f"/studio/packages/{pid}",
                    json={"confirm": preview.get("confirm")}) or {}
        if out.get("deleted") is not True:
            raise RuntimeError(f"studio: the delete of {p.get('manifest_id')} did not end: {out}")


def _publish(ctx: Any, pid: str, mid: str) -> None:
    """Publish the draft of *pid* as version 1, through the publish route."""
    out = _call(ctx, "POST", f"/studio/packages/{pid}/versions",
                json={"notes": RELEASE_NOTES}) or {}
    version = (out.get("version") or {}).get("version")
    if version != 1:
        raise RuntimeError(f"studio: the publish of {mid} gave version {version}, not 1")


#: The org lock of ``objects_store`` (``_ORG_LOCK_SQL``). Each record write of
#: the store takes it, so the seed takes it too.
_ORG_LOCK = (
    "SELECT pg_advisory_xact_lock(hashtextextended('studio_objects:' || "
    "CAST(CAST(NULLIF(current_setting('app.tenant_id', true), '') AS uuid) AS text), 0))"
)

#: The object of a package and its stored fields, in the order of the form.
_FIELDS = (
    "SELECT o.id::text, f.key, f.type, f.spec, f.hot FROM studio_objects o "
    "JOIN studio_object_fields f ON f.organization_id = o.organization_id "
    "AND f.object_id = o.id "
    "WHERE o.organization_id = %s AND o.package_id = %s AND o.name = %s "
    "ORDER BY f.position, f.key"
)

#: One record, its hot rows and its history row: the rows of a create of
#: ``objects_store._apply_write``, in one statement.
_INSERT_RECORD = (
    "WITH r AS (INSERT INTO studio_records "
    "(id, object_id, data, created_by, updated_by, created_at, updated_at) "
    "VALUES (%(id)s, %(oid)s, CAST(%(data)s AS jsonb), %(who)s, %(who)s, %(at)s, %(at)s) "
    "RETURNING object_id, id), "
    "h AS (INSERT INTO studio_record_hot "
    "(object_id, record_id, field_key, v_text, v_num, v_ts, v_bool) "
    "SELECT r.object_id, r.id, x.k, x.t, x.n, x.ts, x.b FROM r "
    "CROSS JOIN jsonb_to_recordset(CAST(%(hot)s AS jsonb)) "
    "AS x(k text, t text, n numeric, ts timestamptz, b boolean) RETURNING 1) "
    "INSERT INTO studio_record_changes (object_id, record_id, op, actor, changes, at) "
    "SELECT r.object_id, r.id, 'create', %(who)s, CAST(%(changes)s AS jsonb), %(at)s FROM r"
)


def stored_object(ctx: Any, pid: str, name: str) -> tuple[str, list[Any]]:
    """The id of the object *name* of package *pid*, and its stored fields."""
    from acb_common.studio_fields import stored_field

    rows = ctx.conn.execute(_FIELDS, (str(ctx.org_id), pid, name)).fetchall()
    if not rows:
        raise RuntimeError(f"studio: the publish of {pid} made no object {name!r}")
    return str(rows[0][0]), [stored_field(str(r[1]), str(r[2]), _spec(r[3]), bool(r[4]))
                             for r in rows]


def _spec(raw: Any) -> dict[str, Any]:
    """A jsonb spec. A driver may give it as text."""
    return json.loads(raw) if isinstance(raw, str | bytes) else dict(raw or {})


def encode(fields: list[Any], data: dict[str, Any]) -> tuple[str, str, str]:
    """The data, the hot rows and the history of one create, as JSON text.

    ``acb_common.studio_fields`` checks each value, as the store does. A value
    that the field refuses raises here, before any write."""
    from acb_common.studio_fields import hot_value, record_json, validate_record

    clean = validate_record(fields, data)
    hot = [row for f in fields if (row := hot_value(f, clean.get(f.key))) is not None]
    changes = {k: {"old": None, "new": clean[k]} for k in sorted(clean)}
    return (record_json(clean), json.dumps(hot, ensure_ascii=False),
            json.dumps(changes, ensure_ascii=False))


def _record_times(ctx: Any, days_ago: int, n: int) -> list[datetime]:
    """*n* times, evenly from the creation of the app to last evening."""
    start = ctx.at((ctx.today - ctx.anchor).days - days_ago, 11, 0)
    end = ctx.at((ctx.today - ctx.anchor).days - 1, 19, 0)
    step = (end - start) / (n + 1)
    return [start + step * (i + 1) for i in range(n)]


def _write_records(ctx: Any, item: Item, pid: str, recs: tuple[Rec, ...]) -> int:
    """Write the records of one app by SQL, in one transaction of the bound tenant."""
    obj = item.manifest["objects"][0]["name"]
    oid, fields = stored_object(ctx, pid, obj)
    rows = []
    for rec, at in zip(recs, _record_times(ctx, item.days_ago, len(recs)), strict=True):
        data, hot, changes = encode(fields, rec.data)
        who = (world.OWNER.email if rec.author == "owner"
               else world.person(rec.author).email).lower()
        rows.append({"id": str(sid("studio-record", rec.key)), "oid": oid, "data": data,
                     "hot": hot, "changes": changes, "who": who, "at": at})
    with ctx.conn.transaction():
        ctx.conn.execute(_ORG_LOCK)
        for row in rows:
            ctx.conn.execute(_INSERT_RECORD, row)
    return len(rows)


def seed(ctx: Any) -> dict[str, int]:
    """Make the five apps through the gateway as the OWNER, publish each once,
    and write the records of each by SQL."""
    guard_org(ctx)
    reset(ctx)
    made: dict[str, str] = {}
    for item in build_items():
        out = _call(ctx, "POST", "/studio/packages", json=item.manifest) or {}
        made[item.key] = str(out["package"]["id"])
    for item in build_items():
        _publish(ctx, made[item.key], item.manifest["id"])
    records = build_records(ctx.today)
    written = sum(_write_records(ctx, item, made[item.key], records[item.key])
                  for item in build_items())
    # The store stamps now(). Each app is as old as its storyline needs.
    with ctx.conn.transaction():
        for item in build_items():
            at = ctx.at((ctx.today - ctx.anchor).days - item.days_ago, 10, 30)
            ctx.conn.execute(
                "UPDATE apps SET created_at = %s, updated_at = %s WHERE id = %s "
                "AND organization_id = %s AND lower(owner_email) = lower(%s) "
                "AND manifest->>'id' = %s",
                (at, at, made[item.key], str(ctx.org_id), world.OWNER.email,
                 item.manifest["id"]))
            ctx.conn.execute(
                "UPDATE app_versions SET published_at = %s WHERE app_id = %s "
                "AND organization_id = %s AND version = 1",
                (at + timedelta(minutes=20), made[item.key], str(ctx.org_id)))
    print(f"  studio: {len(made)} live apps, {written} records")
    return {"created": len(made), "records": written}


#: The seeded rows of the bound org, by manifest id and OWNER.
_OURS = (
    "SELECT id FROM apps WHERE organization_id = %s AND format = 'manifest' "
    "AND lower(owner_email) = lower(%s) AND manifest->>'id' = ANY(%s)"
)


def verify(ctx: Any) -> dict[str, int]:
    """Count this slice's rows in the bound org.

    ``studio_installs`` counts the OWNER's private installs. It is 5 while
    ``PACKAGE_HOST_ORGS`` holds the org, else 0. Each ``*_outside`` count and
    ``studio_grants`` must be 0: a share, an org or group install, an install
    of another member, or an app that is not private."""
    org = str(ctx.org_id)
    owner = world.OWNER.email.lower()
    args = (org, owner, list(MANIFEST_IDS))
    q = ctx.conn.execute
    apps, live, not_private = q(
        "SELECT count(*), count(*) FILTER (WHERE status = 'live' AND "
        "visibility = 'private' AND live_version = 1), "
        "count(*) FILTER (WHERE visibility <> 'private') "
        "FROM apps WHERE organization_id = %s AND format = 'manifest' "
        "AND lower(owner_email) = lower(%s) AND manifest->>'id' = ANY(%s)",
        args).fetchone()
    out = {"studio_packages": int(apps), "studio_live_private": int(live),
           "studio_public_outside": int(not_private)}
    for name, table in (("studio_revisions", "studio_draft_revisions"),
                        ("studio_versions", "app_versions"),
                        ("studio_grants", "app_grants")):
        out[name] = int(q(f"SELECT count(*) FROM {table} WHERE app_id IN ({_OURS})",
                          args).fetchone()[0])
    mine, other = q(
        "SELECT count(*) FILTER (WHERE scope_kind = 'private' AND scope_subject = %s), "
        "count(*) FILTER (WHERE NOT (scope_kind = 'private' AND scope_subject = %s)) "
        f"FROM package_install WHERE organization_id = %s AND app_id IN ({_OURS})",
        (owner, owner, org, *args)).fetchone()
    out["studio_installs"], out["studio_installs_outside"] = int(mine), int(other)
    rec_of = (
        "FROM studio_records r JOIN studio_objects o ON o.organization_id = r.organization_id "
        f"AND o.id = r.object_id WHERE r.organization_id = %s AND o.package_id IN ({_OURS})")
    out["studio_records"] = int(q(f"SELECT count(*) {rec_of}", (org, *args)).fetchone()[0])
    out["studio_record_history"] = int(q(
        "SELECT count(*) FROM studio_record_changes c JOIN studio_objects o "
        "ON o.organization_id = c.organization_id AND o.id = c.object_id "
        f"WHERE c.organization_id = %s AND o.package_id IN ({_OURS})",
        (org, *args)).fetchone()[0])
    ids = [str(sid("studio-record", r.key)) for recs in build_records(ctx.today).values()
           for r in recs]
    out["studio_records_by_sid"] = int(q(
        "SELECT count(*) FROM studio_records WHERE organization_id = %s "
        "AND id = ANY(CAST(%s AS uuid[]))", (org, ids)).fetchone()[0])
    return out
