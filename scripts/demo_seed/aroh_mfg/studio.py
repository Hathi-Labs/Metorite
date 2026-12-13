"""Studio slice (S9) of the Aroh manufacturing demo: five draft Studio apps.

The OWNER of Kaveri Precision Industries holds five draft apps in AI Studio.
Each app ties to one storyline of ``world.STORYLINES``:

* ``kaveri-rfq-intake``: the RFQ intake form of the Nilgiri bracket ramp;
* ``kaveri-ncr-tracker``: the NCR tracker of the Nilgiri PPAP and quality work;
* ``kaveri-dispatch-checklist``: the dispatch checklist of the Deccan shutdown kit;
* ``kaveri-spindle-pilot``: the sensor log of the Sahyadri spindle pilot;
* ``kaveri-po-followup``: the PO and credit follow-up of Tungabhadra.

How it writes. ``seed`` acts through the gateway as the OWNER
(``ctx.api.call``), on the routes of ``gateway/routes/studio/packages.py``:

* ``POST /studio/packages`` with a hand-written manifest. The store makes a
  PRIVATE DRAFT: one ``apps`` row and one ``studio_draft_revisions`` row;
* ``GET /studio/packages``, ``GET /studio/packages/<id>/delete-preview`` and
  ``DELETE /studio/packages/<id>`` for ``reset``.

The gateway gives each package a new id, so the seed finds its own rows by
the manifest id (``MANIFEST_IDS``) in the OWNER's own list. The list holds
only the packages of the caller in the bound org. Last, ``seed`` sets the
``created_at`` and ``updated_at`` of its own rows to dates before the run day,
by SQL inside the bound tenant, so the library shows "3d ago" and not
"just now".

The flag. Each route answers 404 unless ``STUDIO_ORGS`` holds the org id (or
``*``). Default: empty, so off. ``scripts/dev_up.sh`` sets ``STUDIO_ORGS=*``.
On the Aroh test VM, S7 must set ``STUDIO_ORGS`` to ``world.ORG_ID``. The page
``/studio`` itself needs only the member grant ``feature:studio``. Without the
flag, the Apps section shows its empty state.

Nothing publishes. Proof, by construction and by test:

* the seed calls only the four routes above. It never calls a publish
  (``/versions``), an install, a share, a template create (which publishes),
  a keep, an approval or the action door;
* each manifest holds only ``studio``, ``id``, ``name``, ``purpose``,
  ``team``, ``objects``, ``actions`` (``object:*`` only) and ``views``. It
  holds no ``connections``, ``workflows``, ``skill``, ``shell``, ``runtime``,
  ``contributes``, ``logo`` or ``samples``, no ``url`` field and no URL text;
* ``verify`` counts the versions, installs and grants of the seeded rows. The
  tests require each count to be 0, so no worker, door or chat skill can act
  on a seeded app.

No model call. The manifests are Python literals in this file. The seed calls
no assistant route, no Mira tool and no builder chat, and it reads no model
key. ``tests/unit/test_aroh_mfg_studio.py`` records each gateway call and
fails on any path outside the four routes.

Fence (R7): ``tests/unit/test_aroh_mfg_studio.py``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from . import world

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
    ("GET", "/studio/packages/{id}/delete-preview"),
    ("DELETE", "/studio/packages/{id}"),
)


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


def seed(ctx: Any) -> dict[str, int]:
    """Make the five draft apps through the gateway, as the OWNER."""
    guard_org(ctx)
    reset(ctx)
    made: dict[str, str] = {}
    for item in build_items():
        out = _call(ctx, "POST", "/studio/packages", json=item.manifest) or {}
        made[item.key] = str(out["package"]["id"])
    # The store stamps now(). Each draft is as old as its storyline needs.
    with ctx.conn.transaction():
        for item in build_items():
            at = ctx.at((ctx.today - ctx.anchor).days - item.days_ago, 10, 30)
            ctx.conn.execute(
                "UPDATE apps SET created_at = %s, updated_at = %s WHERE id = %s "
                "AND organization_id = %s AND lower(owner_email) = lower(%s) "
                "AND manifest->>'id' = %s",
                (at, at, made[item.key], str(ctx.org_id), world.OWNER.email,
                 item.manifest["id"]))
    print(f"  studio: {len(made)} draft apps")
    return {"created": len(made)}


#: The seeded rows of the bound org, by manifest id and OWNER.
_OURS = (
    "SELECT id FROM apps WHERE organization_id = %s AND format = 'manifest' "
    "AND lower(owner_email) = lower(%s) AND manifest->>'id' = ANY(%s)"
)


def verify(ctx: Any) -> dict[str, int]:
    """Count this slice's rows in the bound org."""
    org = str(ctx.org_id)
    args = (org, world.OWNER.email, list(MANIFEST_IDS))
    q = ctx.conn.execute
    apps, drafts = q(
        "SELECT count(*), count(*) FILTER (WHERE status = 'draft' AND "
        "visibility = 'private' AND live_version IS NULL) "
        "FROM apps WHERE organization_id = %s AND format = 'manifest' "
        "AND lower(owner_email) = lower(%s) AND manifest->>'id' = ANY(%s)",
        args).fetchone()
    out = {"studio_packages": int(apps), "studio_private_drafts": int(drafts)}
    for name, table in (("studio_revisions", "studio_draft_revisions"),
                        ("studio_versions", "app_versions"),
                        ("studio_installs", "package_install"),
                        ("studio_grants", "app_grants")):
        out[name] = int(q(f"SELECT count(*) FROM {table} WHERE app_id IN ({_OURS})",
                          args).fetchone()[0])
    return out
