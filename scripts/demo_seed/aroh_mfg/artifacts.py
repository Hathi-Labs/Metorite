"""Files of the Kaveri demo: quotes, plans, reports, price lists and dashboards.

Each file is what the assistant wrote in one of the OWNER's chats (``chat.py``),
or what the OWNER uploaded to one. The write path is the one of an agent
write (``acb_memory/blob_store.py`` ``_sync_put``):

1. ``agent_blob``: the bytes, under ``outputs/<thread slug>/`` or
   ``inputs/<thread slug>/``, in the tenant dir ``o:<org>`` of the assistant;
2. ``agent_file_history``: one ``create`` row;
3. ``artifacts``: the registry row, through ``acb_memory.artifacts``
   ``register_in_session``, the ONE writer of that table
   (``tests/unit/test_artifact_registry.py``).

The library takes a SQLAlchemy session. ``_Session`` gives it the bound
psycopg connection of the seed instead, so the registry row is in the same
tenant and the same transaction as the blob row.

The registry writes nothing while ``ARTIFACT_REGISTRY_ENABLED`` is off in THIS
process. That flag gates the app, not the data, so the seed turns it on for
its own process only, through ``install_settings``, and puts it back after.

No file leaves the database. Nothing here sends a file, a link or a mail.

``reset`` deletes only the paths that this module makes. Each path holds the
sid of its chat, so no other row can match.
"""

from __future__ import annotations

import csv
import hashlib
import io
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

AGENT = "orchestrator"

# ── World accessors (the only place that reads world.py) ─────────────────


def _world():
    from . import world

    return world


def _chat():
    from . import chat

    return chat


def clock(today: date, real: datetime | None = None) -> datetime:
    return _chat().clock(today, real)


def _inr(n: int) -> str:
    return _chat().inr(n)


def _story(customer_key: str):
    return _chat().story_of(_world(), customer_key)


# ── The contents ─────────────────────────────────────────────────────────

def _csv(rows: list[list[Any]]) -> bytes:
    buf = io.StringIO()
    csv.writer(buf, lineterminator="\n").writerows(rows)
    return buf.getvalue().encode("utf-8")


def _quote(customer_key: str) -> bytes:
    w = _world()
    s = _story(customer_key)
    d = w.deal(s.deal)
    cust = w.customer(customer_key)
    c = cust.contact
    lines = []
    total = 0
    for i, sku in enumerate(d.products):
        p = w.product(sku)
        qty = max(1, d.value_inr // len(d.products) // p.price_inr)
        amount = qty * p.price_inr
        total += amount
        lines.append(f"| {i + 1} | {sku} | {p.name} | {qty:,} {p.unit} | "
                     f"{_inr(p.price_inr)} | {_inr(amount)} |")
    gst = total * 18 // 100
    return (
        f"# Quotation Q-{d.key[3:]}-R2\n\n"
        f"**{w.COMPANY.name}**, {w.COMPANY.city}\n\n"
        f"**To:** {c.name}, {c.title}, {cust.name}, {cust.city}\n\n"
        f"**Reference:** {d.key} · {d.title}\n\n"
        "| # | SKU | Item | Qty | Rate | Amount |\n|---|---|---|---|---|---|\n"
        + "\n".join(lines)
        + f"\n\n| | |\n|---|---|\n| Sub-total | {_inr(total)} |\n"
        f"| GST 18% | {_inr(gst)} |\n| **Total** | **{_inr(total + gst)}** |\n\n"
        "## Terms\n\n- Prices ex-works Hosur. Freight at actuals.\n"
        "- Delivery: 3 to 4 weeks from the PO and the approved drawing.\n"
        "- Payment: 30 days from the invoice.\n- Validity: 30 days.\n\n"
        f"{s.summary}\n"
    ).encode("utf-8")


def _capacity_csv() -> bytes:
    rows = [["machine", "shift_hours_per_month", "booked_hours", "free_hours",
             "next_free_slot"]]
    for i, m in enumerate(("VMC-01", "VMC-02", "HMC-01", "CNC Lathe L-03",
                           "CNC Lathe L-04", "5-axis VMC (new)")):
        total = 520 if i < 5 else 300
        booked = (410, 470, 300, 380, 260, 0)[i]
        rows.append([m, total, booked, total - booked, ("week 2", "week 3", "week 1",
                                                        "week 2", "now", "next month")[i]])
    return _csv(rows)


def _capacity_md() -> bytes:
    w = _world()
    p = w.product("KPI-MP-105")
    return (
        "# Capacity plan: caliper brackets for Nilgiri\n\n"
        f"Part: {p.name} ({p.sku}), 4,000 a month.\n\n"
        "| Machine | Cycle time | Pieces per shift | Shifts needed |\n|---|---|---|---|\n"
        "| VMC-01 | 2 min 40 s | 160 | 13 |\n| VMC-02 | 2 min 55 s | 145 | 14 |\n\n"
        "## Decision\n\nRun both VMCs on the day shift. Add 8 Saturday shifts in the "
        "first month. The new 5-axis VMC takes the load of the gearbox housings from "
        "next month, and VMC-02 is then free for the brackets.\n"
    ).encode()


def _ncr(n: int) -> bytes:
    w = _world()
    cust = w.CUSTOMERS[(n * 3) % len(w.CUSTOMERS)]
    p = w.PRODUCTS[(n * 5) % 6]
    return (
        f"# NCR-{2611 + n}: {p.name}\n\n"
        f"**Customer:** {cust.name}  \n**Part:** {p.sku}  \n"
        f"**Owner:** {w.person('lakshmi').name}\n\n"
        "## D2 Problem\n\nBore diameter 0.03 mm over the upper limit on 14 of 400 pieces.\n\n"
        "## D3 Containment\n\n386 pieces in stores checked 100%. All within limits.\n\n"
        "## D4 Root cause\n\nThe boring insert on VMC-02 ran 460 pieces. The planned "
        "change is at 400. The count sheet was not filled on the night shift.\n\n"
        "## D5 Corrective action\n\nChange at 80% of the rated life. First piece on the "
        "CMM after each change. A weekly audit of the count sheets.\n\n"
        "## Status\n\nOpen. The verification runs on the next 3 batches.\n"
    ).encode()


def _price_list(category: str, discount: int) -> bytes:
    w = _world()
    rows = [["sku", "item", "unit", "list_price_inr", f"price_after_{discount}pct_inr"]]
    for p in w.PRODUCTS:
        if p.category == category:
            rows.append([p.sku, p.name, p.unit, p.price_inr,
                         p.price_inr * (100 - discount) // 100])
    return _csv(rows)


def _checklist(kind: str) -> bytes:
    if kind == "incoming":
        items = ("Check the heat number against the mill certificate",
                 "Hardness on 2 bars of each lot", "Visual check for surface cracks",
                 "Diameter with a calibrated micrometer", "Tag and store in the green bay")
    else:
        items = ("First piece on the CMM", "Bore diameter every 25 pieces",
                 "Surface finish Ra 1.6 or better", "Burr check on all edges",
                 "Marking and packing as per the customer standard")
    title = "Incoming inspection" if kind == "incoming" else "In-process inspection"
    body = "\n".join(f"- [ ] {i}" for i in items)
    return f"# {title} checklist\n\n{body}\n\nSigned: ________  Date: ________\n".encode()


def _pipeline_html() -> bytes:
    w = _world()
    rows = []
    for st in w.STAGES:
        ds = [d for d in w.DEALS if d.stage == st.name]
        value = sum(d.value_inr for d in ds)
        rows.append(f"<tr><td>{st.name}</td><td>{len(ds)}</td><td>{_inr(value)}</td></tr>")
    top = sorted((d for d in w.DEALS if w.stage(d.stage).kind == "open"),
                 key=lambda d: -d.value_inr)[:8]
    tops = "".join(f"<tr><td>{d.key}</td><td>{d.title}</td><td>{_inr(d.value_inr)}</td>"
                   f"<td>{d.stage}</td></tr>" for d in top)
    return (
        "<!doctype html><html><head><meta charset=\"utf-8\"><title>Sales pipeline"
        "</title><style>body{font-family:sans-serif;margin:24px}table{border-collapse:"
        "collapse;margin-bottom:24px}td,th{border:1px solid #ccc;padding:6px 10px}"
        "</style></head><body><h1>Sales pipeline</h1>"
        "<table><tr><th>Stage</th><th>Deals</th><th>Value</th></tr>"
        + "".join(rows) + "</table><h2>Biggest open deals</h2><table><tr><th>Deal</th>"
        "<th>Title</th><th>Value</th><th>Stage</th></tr>" + tops + "</table></body></html>"
    ).encode("utf-8")


def _stock_html() -> bytes:
    w = _world()
    rows = "".join(
        f"<tr><td>{p.sku}</td><td>{p.name}</td><td>{4 + (i * 7) % 20}</td>"
        f"<td>{10 + (i * 5) % 15}</td></tr>"
        for i, p in enumerate(x for x in w.PRODUCTS if x.sku.startswith("TRD-")))
    return (
        "<!doctype html><html><head><meta charset=\"utf-8\"><title>Trading stock</title>"
        "</head><body><h1>Trading stock against reorder levels</h1><table border=\"1\">"
        "<tr><th>SKU</th><th>Item</th><th>On hand</th><th>Reorder at</th></tr>"
        + rows + "</table></body></html>"
    ).encode("utf-8")


def _po(customer_key: str | None, n: int) -> bytes:
    w = _world()
    if customer_key:
        s = _story(customer_key)
        a = next(x for x in s.approvals if x.kind == "purchase_order")
        ref, summary, amount = a.ref, a.summary, a.amount_inr or 0
        who = w.person(a.requested_by).name
    else:
        sup = w.SUPPLIERS[n % len(w.SUPPLIERS)]
        ref, summary, amount = f"PO-{7740 + n}", f"MRO items from {sup.name}", 64_800
        who = w.person("harish").name
    return (
        f"# Purchase order summary: {ref}\n\n- **What:** {summary}\n"
        f"- **Value:** {_inr(amount)} plus GST\n- **Raised by:** {who}\n"
        "- **Terms:** 30 days from the GRN\n- **Status:** waiting for approval\n\n"
        "The rates match the last order within 2%.\n"
    ).encode()


def _receivables() -> bytes:
    w = _world()
    rows = [["customer", "invoice", "amount_inr", "days_past_due"]]
    for i, c in enumerate(w.CUSTOMERS[:14]):
        rows.append([c.name, f"KPI/{2600 + i * 3}", 1_20_000 + (i * 83_500) % 9_00_000,
                     15 + (i * 11) % 90])
    return _csv(rows)


def _dispatch() -> bytes:
    w = _world()
    rows = [["order", "customer", "city", "day", "transporter"]]
    won = [d for d in w.DEALS if d.stage == "Won"][:8]
    for i, d in enumerate(won):
        c = w.customer(d.customer)
        rows.append([d.key, c.name, c.city, ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat")[i % 6],
                     w.supplier("swift-cargo").name])
    return _csv(rows)


def _agenda() -> bytes:
    return (
        b"# Monday plant review\n\n09:30, 45 minutes\n\n"
        b"1. Safety: one near miss on the press brake\n2. Output against plan\n"
        b"3. Open NCRs and the 8D status\n4. Nilgiri PPAP sample run\n"
        b"5. Deccan kiln seal frame and bearings\n6. Commissioning of the 5-axis VMC\n"
    )


def _board() -> bytes:
    w = _world()
    lines = "\n".join(f"- **{s.deal}** {w.customer(s.customer).name}: {s.summary}"
                      for s in w.STORYLINES)
    return (
        "# Board update: outline\n\n## 1. Numbers\n\nPlant output at 94% of plan. "
        "Trading at 78% of the target.\n\n## 2. The four big accounts\n\n"
        f"{lines}\n\n## 3. Capex\n\nThe new 5-axis VMC arrives this month.\n\n"
        "## 4. People\n\n2 CNC operators joined. 1 quality engineer offer pending.\n"
    ).encode()


def _compare() -> bytes:
    w = _world()
    a, b = w.supplier("orbit-bearings"), w.supplier("mro-mart")
    return (
        f"# Quote comparison: {a.name} and {b.name}\n\n"
        f"| | {a.name} | {b.name} |\n|---|---|---|\n"
        "| Price | ₹1,42,000 | ₹1,36,500 |\n| Lead time | 7 days | 12 days |\n"
        "| Payment | 30 days | Advance |\n| Rating | 4.2 / 5 | 3.6 / 5 |\n\n"
        f"Recommendation: {a.name}.\n"
    ).encode()


def _iot_report() -> bytes:
    w = _world()
    s = _story("sahyadri")
    return (
        f"# {w.customer('sahyadri').name}: spindle monitoring pilot, weekly report\n\n"
        f"{s.summary}\n\n| Item | Status |\n|---|---|\n| Sensors fitted | 8 of 12 |\n"
        "| Gateway uptime | 99.2% |\n| Alerts | 3, all checked |\n\n"
        "## Finding\n\nSpindle S-07 showed a rise in bearing temperature. Their team "
        "changed the bearing in a planned stop.\n"
    ).encode()


def _vendor_price_list() -> bytes:
    w = _world()
    rows = [["supplier_part", "description", "rate_inr", "moq"]]
    for p in w.PRODUCTS:
        if p.category == "traded bearing":
            rows.append([f"OB-{p.sku[-3:]}", p.name, p.price_inr * 78 // 100, 10])
    return _csv(rows)


# ── The files ────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class FileSpec:
    key: str
    name: str
    topic: str  # a chat topic of chat._OWNER_CYCLE: the file goes in such a chat
    mime: str
    build: Callable[[], bytes]
    upload: bool = False  # True: the OWNER uploaded it to the chat
    org: bool = False  # True: shared with the whole company
    customer: str | None = None  # a hero customer: the file goes in its storyline chat


FILES: tuple[FileSpec, ...] = (
    FileSpec("q-nilgiri", "quotation-DL-2041-nilgiri.md", "story", "text/markdown",
             lambda: _quote("nilgiri"), customer="nilgiri", org=True),
    FileSpec("q-deccan", "quotation-DL-2042-deccan.md", "story", "text/markdown",
             lambda: _quote("deccan"), customer="deccan"),
    FileSpec("q-sahyadri", "quotation-DL-2043-sahyadri.md", "story", "text/markdown",
             lambda: _quote("sahyadri"), customer="sahyadri"),
    FileSpec("q-tungabhadra", "quotation-DL-2044-tungabhadra.md", "story", "text/markdown",
             lambda: _quote("tungabhadra"), customer="tungabhadra"),
    FileSpec("cap-csv", "machine-capacity.csv", "capacity", "text/csv", _capacity_csv),
    FileSpec("cap-md", "capacity-plan-nilgiri-brackets.md", "capacity", "text/markdown",
             _capacity_md, org=True),
    FileSpec("ncr-1", "NCR-2611.md", "ncr", "text/markdown", lambda: _ncr(0)),
    FileSpec("ncr-2", "NCR-2615.md", "ncr", "text/markdown", lambda: _ncr(4)),
    FileSpec("ncr-3", "NCR-2620.md", "ncr", "text/markdown", lambda: _ncr(9)),
    FileSpec("pl-motor", "price-list-motors.csv", "pricing", "text/csv",
             lambda: _price_list("motor", 8)),
    FileSpec("pl-bearing", "price-list-bearings.csv", "pricing", "text/csv",
             lambda: _price_list("traded bearing", 8), org=True),
    FileSpec("pl-valve", "price-list-valves.csv", "pricing", "text/csv",
             lambda: _price_list("valve", 6)),
    FileSpec("pl-mro", "price-list-mro.csv", "trading", "text/csv",
             lambda: _price_list("MRO", 5)),
    FileSpec("chk-incoming", "incoming-inspection-checklist.md", "ncr", "text/markdown",
             lambda: _checklist("incoming")),
    FileSpec("chk-process", "in-process-inspection-checklist.md", "ncr", "text/markdown",
             lambda: _checklist("process"), org=True),
    FileSpec("dash-pipeline", "sales-pipeline.html", "pipeline", "text/html", _pipeline_html),
    FileSpec("dash-stock", "trading-stock.html", "trading", "text/html", _stock_html),
    FileSpec("po-7731", "PO-7731-summary.md", "trading", "text/markdown",
             lambda: _po("deccan", 0)),
    FileSpec("po-7735", "PO-7735-summary.md", "iot", "text/markdown",
             lambda: _po("sahyadri", 1)),
    FileSpec("po-mro", "PO-7742-summary.md", "compare", "text/markdown",
             lambda: _po(None, 2)),
    FileSpec("recv", "receivables-ageing.csv", "collections", "text/csv", _receivables),
    FileSpec("dispatch", "dispatch-plan.csv", "dispatch", "text/csv", _dispatch),
    FileSpec("agenda", "monday-plant-review.md", "agenda", "text/markdown", _agenda),
    FileSpec("board", "board-update-outline.md", "pipeline", "text/markdown", _board),
    FileSpec("compare", "quote-comparison-bearings.md", "compare", "text/markdown", _compare),
    FileSpec("iot", "sahyadri-pilot-weekly.md", "iot", "text/markdown", _iot_report),
    FileSpec("up-orbit", "orbit-price-list.csv", "compare", "text/csv", _vendor_price_list,
             upload=True),
    FileSpec("up-capacity", "machine-capacity-last-month.csv", "capacity", "text/csv",
             _capacity_csv, upload=True),
    FileSpec("q-nilgiri-r1", "quotation-DL-2041-nilgiri-r1.md", "deal", "text/markdown",
             lambda: _quote("nilgiri")),
    FileSpec("pipeline-csv", "open-deals.csv", "pipeline", "text/csv",
             lambda: _csv([["deal", "title", "value_inr", "stage"]] + [
                 [d.key, d.title, d.value_inr, d.stage] for d in _world().DEALS
                 if _world().stage(d.stage).kind == "open"])),
)


@dataclass(frozen=True)
class FileRow:
    key: str
    session_id: str
    path: str
    folder: str
    data: bytes
    sha256: str
    mime: str
    upload: bool
    org: bool
    at: datetime


def _owner_sessions(now: datetime) -> dict[str, list]:
    """The OWNER's chats by topic, from ``chat.build_sessions``."""
    by_topic: dict[str, list] = {}
    for s in _chat().build_sessions(now):
        if s.key.startswith("owner-"):
            by_topic.setdefault(s.topic, []).append(s)
    return by_topic


def build_files(now: datetime) -> tuple[FileRow, ...]:
    """Every file, its chat and its path, from the world and *now*. Pure."""
    from acb_skills.agent_paths import thread_slug

    by_topic = _owner_sessions(now)
    used: dict[str, int] = {}
    out = []
    for spec in FILES:
        chats = by_topic.get(spec.topic) or by_topic["story"]
        if spec.customer:
            stories = _world().STORYLINES
            chats = [c for c in chats
                     if stories[c.topic_n % len(stories)].customer == spec.customer] or chats
        k = used.get(spec.topic, 0)
        used[spec.topic] = k + 1
        s = chats[k % len(chats)]
        folder = "inputs" if spec.upload else "outputs"
        data = spec.build()
        at = s.messages[1].at if spec.upload else s.messages[-1].at
        out.append(FileRow(
            key=spec.key, session_id=s.id,
            path=f"{folder}/{thread_slug(s.id)}/{spec.name}", folder=folder,
            data=data, sha256=hashlib.sha256(data).hexdigest(), mime=spec.mime,
            upload=spec.upload, org=spec.org, at=at))
    return tuple(out)


# ── The database ─────────────────────────────────────────────────────────

class _Session:
    """The bound psycopg connection, in the shape that ``acb_memory.artifacts``
    asks for: ``begin_nested()`` and ``execute(text(sql), params)``."""

    def __init__(self, conn: Any) -> None:
        self.conn = conn

    def begin_nested(self) -> Any:
        return self.conn.transaction()

    def execute(self, clause: Any, params: dict[str, Any] | None = None) -> Any:
        from sqlalchemy.dialects.postgresql import psycopg as _pg

        sql = str(clause.compile(dialect=_pg.dialect()))
        return self.conn.execute(sql, params or {})


@contextmanager
def registry_on() -> Iterator[None]:
    """Turn the registry on in this process, and put it back after."""
    from acb_common import settings as _settings
    from acb_memory import artifacts as _artifacts

    if _artifacts.enabled():
        yield
        return
    old = _settings.get_settings()
    _settings.install_settings(old.model_copy(update={"artifact_registry_enabled": True}))
    try:
        yield
    finally:
        _settings.install_settings(old)


def _instance(ctx: Any) -> str:
    from acb_skills.agent_paths import tenant_instance

    return tenant_instance(ctx.org_id)


def _paths(ctx: Any) -> list[str]:
    return [f.path for f in build_files(clock(ctx.today))]


#: The keys of the files, in the shape of ``blob_store._KEYS``: ``m`` with
#: the agent, the instance and the path.
_KEYS = ("(SELECT CAST(:a AS text) AS a, CAST(:i AS text) AS i, p "
         "FROM unnest(CAST(:p AS text[])) AS p) m")


def reset(ctx: Any) -> None:
    from acb_memory import artifacts as _artifacts
    from sqlalchemy import text

    inst, paths = _instance(ctx), _paths(ctx)
    conn = ctx.conn
    with conn.transaction():
        _artifacts.drop_in_session(_Session(conn), keys_sql=_KEYS,
                                   params={"a": AGENT, "i": inst, "p": paths})
        for table in ("agent_file_history", "agent_blob"):
            _Session(conn).execute(
                text(f"DELETE FROM {table} WHERE agent_name = :a AND instance = :i "
                     "AND path = ANY(CAST(:p AS text[]))"),
                {"a": AGENT, "i": inst, "p": paths})


def seed(ctx: Any) -> None:
    from acb_memory import artifacts as _artifacts

    reset(ctx)
    files = build_files(clock(ctx.today))
    inst = _instance(ctx)
    owner = _world().OWNER.email.lower()
    conn = ctx.conn
    registered = 0
    with registry_on():
        for f in files:
            with conn.transaction():
                conn.execute(
                    "INSERT INTO agent_blob (agent_name, instance, path, folder, content, "
                    "sha256, size, mime_type, created_at, updated_at) "
                    "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
                    (AGENT, inst, f.path, f.folder, f.data, f.sha256, len(f.data), f.mime,
                     f.at, f.at))
                conn.execute(
                    "INSERT INTO agent_file_history (agent_name, instance, path, folder, "
                    "sha256, size, mime_type, action, run_id, session_id, actor, created_at) "
                    "VALUES (%s, %s, %s, %s, %s, %s, %s, 'create', NULL, %s, %s, %s)",
                    (AGENT, inst, f.path, f.folder, f.sha256, len(f.data), f.mime,
                     f.session_id, "user" if f.upload else "agent", f.at))
                prov = _artifacts.Provenance(
                    owner_email=owner,
                    made_by="member" if f.upload else AGENT,
                    via="upload" if f.upload else "chat",
                    session_id=f.session_id,
                )
                aid = _artifacts.register_in_session(
                    _Session(conn), agent_name=AGENT, instance=inst, path=f.path,
                    data=f.data, sha256=f.sha256, mime_type=f.mime, prov=prov)
                if aid is None:
                    raise RuntimeError(f"the registry refused {f.path}")
                registered += 1
                # The registry stamps now(). The file is as old as its chat.
                conn.execute(
                    "UPDATE artifacts SET created_at = %s, updated_at = %s, "
                    "last_activity_at = %s, scope = %s WHERE id = %s",
                    (f.at, f.at, f.at, "org" if f.org else "personal", aid))
    print(f"  artifacts: {len(files)} files, {registered} registered")


def verify(ctx: Any) -> dict[str, int]:
    inst, paths = _instance(ctx), _paths(ctx)
    q = ctx.conn.execute
    out = {}
    for table in ("agent_blob", "agent_file_history", "artifacts"):
        out[table] = q(f"SELECT count(*) FROM {table} WHERE agent_name = %s "
                       "AND instance = %s AND path = ANY(%s)",
                       (AGENT, inst, paths)).fetchone()[0]
    return out
