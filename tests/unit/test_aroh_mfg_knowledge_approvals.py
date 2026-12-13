"""AROH-DEMO S4 (task 6283): the Knowledge and Approvals slices of the Kaveri demo.

Hermetic tests. A fake connection keeps an in-memory ``pending_actions``, and a
fake gateway keeps in-memory spaces and pages. This file is the fence (R7) of
``scripts/demo_seed/aroh_mfg/knowledge.py`` and ``approvals.py``:

* every seeded action is in ``approvals.ACTIONS``, and ``ACTIONS`` meets no
  name that ``register_action_handler`` takes in ``apps/`` or ``packages/``
  (``approval.record`` aside, which task 6287 registers). It reads the
  fixed list ``HANDLER_SITES``, not a scan of the tree;
* every address in a payload or a page ends in ``.example``, and every phone
  is ``+91 98000 000NN``;
* a second seed writes nothing new, and reset deletes only this slice's rows.
"""

from __future__ import annotations

import json
import re
import uuid
from contextlib import contextmanager
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest

from scripts.demo_seed.aroh_mfg import approvals, knowledge, world
from scripts.demo_seed.aroh_mfg.ctx import Ctx, sid

ROOT = Path(__file__).resolve().parents[2]
ORG = str(world.ORG_ID)
ANCHOR = date(2026, 12, 14)
FAKE_PHONE = re.compile(r"^\+91 98000 000\d\d$")
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")


# ── Fakes ────────────────────────────────────────────────────────────────


class FakeResult:
    def __init__(self, rows):
        self.rows = list(rows)

    def fetchall(self):
        return self.rows

    def fetchone(self):
        return self.rows[0] if self.rows else None


class FakeConn:
    """A bound tenant, an org slug and an in-memory ``pending_actions``."""

    def __init__(self, slug="kaveri-demo", bound=ORG, api=None):
        self.slug = slug
        self.bound = bound
        self.api = api
        self.calls: list[tuple[str, tuple]] = []
        self.actions: dict[str, dict] = {}
        self.foreign = {str(uuid.uuid4()): {"organization_id": "other-org"}}

    @contextmanager
    def transaction(self):
        yield self

    def execute(self, sql, params=None):
        self.calls.append((sql, params))
        if "current_setting('app.tenant_id'" in sql:
            return FakeResult([(self.bound,)])
        if "FROM organization WHERE id" in sql:
            return FakeResult([(self.slug,)])
        if sql.startswith("DELETE FROM pending_actions"):
            org, ids = params
            for i in ids:
                if self.actions.get(i, {}).get("organization_id") == org:
                    del self.actions[i]
            return FakeResult([])
        if sql.startswith("INSERT INTO pending_actions"):
            (rid, org, actor, action, target, payload, authority, disposition,
             status, reviewed_by, reviewed_at, created_at) = params
            assert rid not in self.actions, "an insert met a live row"
            self.actions[rid] = {
                "organization_id": org, "actor": actor, "action": action,
                "target": target, "payload": json.loads(payload),
                "authority": authority, "disposition": disposition,
                "status": status, "reviewed_by": reviewed_by,
                "reviewed_at": reviewed_at, "created_at": created_at,
                "destructive": "true, %s" in sql,
            }
            return FakeResult([])
        if "FROM pending_actions" in sql:
            org, ids = params
            mine = [r for i, r in self.actions.items()
                    if i in ids and r["organization_id"] == org]
            return FakeResult([(
                len(mine),
                sum(r["status"] == "pending" for r in mine),
                sum(r["status"] in ("applied", "rejected") for r in mine),
            )])
        if "FROM kb_pages p JOIN kb_spaces s" in sql and sql.startswith("SELECT count"):
            cid = self.api.company["id"]
            return FakeResult([(sum(p["space_id"] == cid
                                    for p in self.api.pages.values()),)])
        if "FROM kb_pages" in sql and sql.startswith("SELECT count"):
            cid = self.api.company["id"] if self.api else None
            pages = [p for p in (self.api.pages.values() if self.api else [])
                     if p["space_id"] != cid]
            return FakeResult([(len(pages),
                                sum(p["state"] == "published" for p in pages),
                                sum(p["parent_id"] is not None for p in pages))])
        if "FROM kb_spaces WHERE" in sql and sql.startswith("SELECT count"):
            return FakeResult([(len(self.api.spaces) if self.api else 0,)])
        return FakeResult([])


class FakeApi:
    """The ``/knowledge`` routes that the seed calls, in memory."""

    def __init__(self):
        self.calls: list[tuple[str, str, str, dict | None]] = []
        self.spaces: dict[str, dict] = {}
        self.pages: dict[str, dict] = {}
        #: The Company space that GET /knowledge/spaces makes in the real app.
        self.company = {"id": str(uuid.uuid4()), "slug": "company",
                        "kind": "company", "name": "Company"}

    def call(self, method, path, as_=world.OWNER.email, **kw):
        body = kw.get("json")
        self.calls.append((method, path, as_, body))
        if method == "GET" and path == "/knowledge/spaces":
            return {"spaces": [self.company, *self.spaces.values()]}
        if method == "POST" and path == "/knowledge/spaces":
            assert body["slug"] not in {s["slug"] for s in self.spaces.values()}
            sp = {"id": str(uuid.uuid4()), **body}
            self.spaces[sp["id"]] = sp
            return sp
        if method == "GET" and path.startswith("/knowledge/pages?space="):
            space = path.split("=", 1)[1]
            return {"pages": [{k: v for k, v in p.items() if k != "body_md"}
                              for p in self.pages.values() if p["space_id"] == space]}
        if method == "POST" and path == "/knowledge/pages":
            assert body["space_id"] in self.spaces or body["space_id"] == self.company["id"]
            if body["parent_id"] is not None:
                assert self.pages[body["parent_id"]]["space_id"] == body["space_id"]
            pg = {"id": str(uuid.uuid4()), "state": "draft", **body}
            self.pages[pg["id"]] = pg
            return pg
        m = re.fullmatch(r"/knowledge/pages/([0-9a-f-]+)(/publish)?", path)
        if m:
            pg = self.pages[m.group(1)]
            if method == "GET":
                return dict(pg)
            if method == "PATCH":
                pg.update(body)
                return dict(pg)
            if method == "POST" and m.group(2):
                assert pg["state"] == "draft"
                pg["state"] = "published"
                return dict(pg)
        raise AssertionError(f"unexpected call {method} {path}")

    def writes(self):
        return [(m, p) for m, p, _, _ in self.calls if m != "GET"]


def make_ctx(anchor=ANCHOR, slug="kaveri-demo", bound=ORG):
    api = FakeApi()
    conn = FakeConn(slug=slug, bound=bound, api=api)
    return Ctx(conn=conn, api=api, org_id=ORG, anchor=anchor,
               today=anchor + timedelta(days=2))


# ── Knowledge ────────────────────────────────────────────────────────────


def test_knowledge_has_enough_spaces_and_pages():
    assert len(knowledge.SPACES) >= 4
    assert knowledge.page_count() >= 30
    nested = sum(1 for s in knowledge.SPACES for _, parent in knowledge.walk(s.pages)
                 if parent is not None)
    assert nested >= 25
    assert all(s.slug.startswith("team-kaveri-") for s in knowledge.SPACES)
    assert len(set(knowledge.SPACE_SLUGS)) == len(knowledge.SPACES)


def test_knowledge_seed_creates_every_page_as_the_owner():
    ctx = make_ctx()
    knowledge.seed(ctx)
    api = ctx.api
    assert len(api.spaces) == len(knowledge.SPACES)
    assert len(api.pages) == knowledge.page_count() + len(knowledge.COMPANY_PAGES)
    assert all(p["state"] == "published" for p in api.pages.values())
    assert {as_ for _, _, as_, _ in api.calls} == {world.OWNER.email}
    for sp in api.spaces.values():
        assert sp["grants"] == [{"subject": "org", "level": "read"}]
    assert knowledge.verify(ctx) == {
        "kb_company_pages": len(knowledge.COMPANY_PAGES),
        "kb_spaces": len(knowledge.SPACES),
        "kb_pages": knowledge.page_count(),
        "kb_pages_published": knowledge.page_count(),
        "kb_pages_nested": sum(1 for p in api.pages.values() if p["parent_id"]),
    }


def test_knowledge_second_seed_writes_nothing():
    ctx = make_ctx()
    knowledge.seed(ctx)
    before = len(ctx.api.writes())
    knowledge.seed(ctx)
    assert ctx.api.writes()[before:] == []
    assert len(ctx.api.pages) == knowledge.page_count() + len(knowledge.COMPANY_PAGES)


def test_knowledge_new_week_patches_dated_pages_and_creates_none():
    ctx = make_ctx()
    knowledge.seed(ctx)
    before = len(ctx.api.calls)
    later = Ctx(conn=ctx.conn, api=ctx.api, org_id=ORG,
                anchor=ANCHOR + timedelta(days=35))
    knowledge.seed(later)
    methods = [(m, p) for m, p, _, _ in ctx.api.calls[before:] if m != "GET"]
    assert methods, "a dated page did not move with the anchor"
    assert all(m == "PATCH" for m, _ in methods)
    assert len(ctx.api.pages) == knowledge.page_count() + len(knowledge.COMPANY_PAGES)


def test_knowledge_pages_are_fictional():
    ctx = make_ctx()
    for space in knowledge.SPACES:
        for page, _ in knowledge.walk(space.pages):
            body = knowledge.render(page, ctx)
            assert "{{" not in body, page.title
            assert world.OWNER.email not in body
            for email in EMAIL.findall(body):
                assert email.endswith(".example"), (page.title, email)
            for phone in re.findall(r"\+91[\s\d]{6,}\d", body):
                assert FAKE_PHONE.match(phone), (page.title, phone)
    with pytest.raises(ValueError):
        knowledge.check_fictional("Write to someone@gmail.com")
    with pytest.raises(ValueError):
        knowledge.check_fictional("Call +91 99001 23456")


def test_company_pages_are_fictional_and_in_range():
    ctx = make_ctx()
    assert 3 <= len(knowledge.COMPANY_PAGES) <= 5
    assert len(set(knowledge.COMPANY_TITLES)) == len(knowledge.COMPANY_PAGES)
    for page in knowledge.COMPANY_PAGES:
        body = knowledge.render(page, ctx)
        knowledge.check_fictional(body)
        assert "{{" not in body and "{" not in body.replace("{{", ""), page.title
        assert world.OWNER.email not in body
        assert len(body) > 400, page.title


def test_org_chart_lists_every_person_under_their_manager():
    ctx = make_ctx()
    body = knowledge.render(next(p for p in knowledge.COMPANY_PAGES
                                 if p.title == "Org chart"), ctx)
    for p in (world.OWNER, *world.PEOPLE):
        assert p.name in body, p.name
    lines = body.splitlines()
    for p in world.PEOPLE:
        if p.manager and p.manager != "owner":
            mgr = world.person(p.manager)
            mi = next(i for i, ln in enumerate(lines) if f"- {mgr.name}," in ln)
            pi = next(i for i, ln in enumerate(lines) if f"- {p.name}," in ln)
            indent = lambda ln: len(ln) - len(ln.lstrip())  # noqa: E731
            assert pi > mi and indent(lines[pi]) == indent(lines[mi]) + 2, p.name


def test_holiday_list_is_the_indian_year_2026_27():
    body = knowledge.render(next(p for p in knowledge.COMPANY_PAGES
                                 if p.title.startswith("Holiday list")), make_ctx())
    assert "Republic Day" in body and "Independence Day" in body and "Diwali" in body
    for d, _, _ in knowledge._HOLIDAYS:
        assert date(2026, 4, 1) <= d <= date(2027, 3, 31)


def test_company_seed_uses_the_existing_space_and_makes_none():
    ctx = make_ctx()
    knowledge.seed(ctx)
    company_pages = [p for p in ctx.api.pages.values()
                     if p["space_id"] == ctx.api.company["id"]]
    assert sorted(p["title"] for p in company_pages) == sorted(knowledge.COMPANY_TITLES)
    assert all(p["parent_id"] is None for p in company_pages)
    assert all(b["slug"] != "company" for m, pth, _, b in ctx.api.calls
               if (m, pth) == ("POST", "/knowledge/spaces"))
    assert len(ctx.api.spaces) == len(knowledge.SPACES)


def test_company_seed_twice_gives_the_same_counts():
    ctx = make_ctx()
    knowledge.seed(ctx)
    first = knowledge.verify(ctx)
    knowledge.seed(ctx)
    assert knowledge.verify(ctx) == first
    assert first["kb_company_pages"] == len(knowledge.COMPANY_PAGES)


def test_company_seed_refuses_when_the_company_space_is_missing():
    ctx = make_ctx()
    ctx.api.company["kind"] = "team"
    with pytest.raises(RuntimeError, match="Company space"):
        knowledge.seed(ctx)


def _body(title):
    ctx = make_ctx()
    for space in knowledge.SPACES:
        for page, _ in knowledge.walk(space.pages):
            if page.title == title:
                return knowledge.render(page, ctx)
    raise KeyError(title)


def test_price_list_matches_world_products():
    body = _body("Price list")
    for p in world.PRODUCTS:
        line = next(ln for ln in body.splitlines() if ln.startswith(f"| {p.sku} |"))
        gst = p.price_inr * 18 / 100
        assert f"| {knowledge.inr(p.price_inr)} |" in line
        assert f"| {knowledge.inr(p.price_inr + gst)} |" in line


def test_inr_uses_indian_grouping():
    assert knowledge.inr(3288000) == "32,88,000"
    assert knowledge.inr(985) == "985"
    assert knowledge.inr(150000) == "1,50,000"


def test_knowledge_reseed_after_a_reset_creates_no_space():
    """POST /knowledge/spaces writes an audit_event row. A reset that kept
    the spaces lets the next seed find them, so no space and no audit row."""
    ctx = make_ctx()
    knowledge.seed(ctx)
    posts = [c for c in ctx.api.calls if (c[0], c[1]) == ("POST", "/knowledge/spaces")]
    assert len(posts) == len(knowledge.SPACES)
    knowledge.reset(ctx)
    knowledge.seed(ctx)
    posts = [c for c in ctx.api.calls if (c[0], c[1]) == ("POST", "/knowledge/spaces")]
    assert len(posts) == len(knowledge.SPACES)
    assert len(ctx.api.spaces) == len(knowledge.SPACES)


def test_knowledge_reset_touches_only_our_space_slugs_in_the_bound_org():
    ctx = make_ctx()
    knowledge.reset(ctx)
    deletes = [(s, p) for s, p in ctx.conn.calls if s.startswith("DELETE")]
    assert [s.split()[2] for s, _ in deletes] == [
        "kb_chunks", "kb_entities", "kb_pages"] * 2
    # Each space stays: its creation wrote an audit_event row, and none may go.
    assert not any(s.startswith("DELETE FROM kb_spaces") for s, _ in deletes)
    for sql, params in deletes[:3]:
        assert "organization_id = %s" in sql
        assert params[0] == ORG
        assert list(params[-1]) == list(knowledge.SPACE_SLUGS)
        assert "slug = ANY(%s)" in sql
    # The Company pages: the company space, the OWNER as author, our titles.
    for sql, params in deletes[3:]:
        assert "organization_id = %s" in sql
        assert "s.kind = 'company'" in sql and "p.author_email = %s" in sql
        assert "p.parent_id IS NULL" in sql and "p.title = ANY(%s)" in sql
        assert params[0] == params[1] == ORG
        assert params[2] == world.OWNER.email
        assert list(params[3]) == list(knowledge.COMPANY_TITLES)
        assert params[-1] == list(knowledge.COMPANY_TITLES)


@pytest.mark.parametrize("mod", [knowledge, approvals])
@pytest.mark.parametrize("slug", ["default", "northwind-demo"])
def test_slices_refuse_kite_and_northwind(mod, slug):
    ctx = make_ctx(slug=slug)
    for step in (mod.seed, mod.reset):
        with pytest.raises(RuntimeError):
            step(ctx)
    assert not any(s.startswith(("DELETE", "INSERT")) for s, _ in ctx.conn.calls)
    assert ctx.api.writes() == []


@pytest.mark.parametrize("mod", [knowledge, approvals])
def test_slices_refuse_a_wrong_bound_tenant(mod):
    ctx = make_ctx(bound=str(uuid.uuid4()))
    with pytest.raises(RuntimeError):
        mod.seed(ctx)
    assert ctx.api.writes() == []


# ── Approvals ────────────────────────────────────────────────────────────


FORBIDDEN_PREFIXES = ("email.", "whatsapp.", "sms.", "crm.zoho", "workflow.", "app.",
                      "wa_", "notify", "mail", "send")


#: The files that register a broker action handler. The fence reads a fixed
#: list on purpose: a tree scan would make this R8 file a scanner, and the
#: CIV-3d R8 scanner ratchet (``tests/unit/test_affected_tests.py``) refuses
#: one more. A new ``register_action_handler`` site must be added here.
HANDLER_SITES: tuple[str, ...] = (
    "apps/services/gateway/gateway/routes/apps/tools.py",
    "apps/services/gateway/gateway/routes/crm/broker_handlers.py",
    "apps/services/gateway/gateway/routes/workflows/broker_handlers.py",
    "apps/services/gateway/gateway/routes/whatsapp/automation/outbound.py",
)


def _registered_handler_names() -> set[str]:
    """Every action name that a handler takes in the ``HANDLER_SITES`` files."""
    names: set[str] = set()
    literal = re.compile(r"register_action_handler\(\s*[\"']([^\"']+)[\"']")
    for rel in HANDLER_SITES:
        path = ROOT / rel
        assert path.is_file(), f"a handler site moved: {rel}"
        text = path.read_text(encoding="utf-8", errors="replace")
        names.update(literal.findall(text))
        m = re.search(r"CRM_ZOHO_ACTIONS[^=]*=\s*\(([^)]*)\)", text)
        if m:
            names.update(re.findall(r"[\"']([^\"']+)[\"']", m.group(1)))
        m = re.search(r"^WA_BROADCAST\s*=\s*[\"']([^\"']+)[\"']", text, re.M)
        if m:
            names.add(m.group(1))
    return names


def test_the_handler_sites_give_the_known_handlers():
    names = _registered_handler_names()
    assert names
    assert {"whatsapp.broadcast", "workflow.resume_run", "app.publish_review",
            "crm.zoho_create"} <= names


def test_allowlist_meets_no_other_registered_handler():
    forbidden = (_registered_handler_names()
                 | {"email.send", "whatsapp.send", "delete_task", "archive_task"})
    forbidden -= {"approval.record"}
    assert frozenset({"approval.record"}) == approvals.ACTIONS
    assert approvals.ACTIONS & forbidden == set()
    for action in approvals.ACTIONS:
        assert not action.lower().startswith(FORBIDDEN_PREFIXES)


def test_build_has_about_forty_rows_with_every_storyline_target():
    ctx = make_ctx()
    rows = approvals.build(ctx)
    assert 36 <= len(rows) <= 46
    assert sum(r.status == "pending" for r in rows) >= 30
    targets = {r.target for r in rows}
    for story in world.STORYLINES:
        for t in story.approvals:
            assert f"{approvals.PREFIX[t.kind]}:{t.ref}" in targets
            row = next(r for r in rows if r.key == f"{t.kind}:{t.ref}")
            assert row.summary == t.summary
            assert row.args["requested_by"] == t.requested_by
    kinds = {r.kind for r in rows}
    assert {"purchase_order", "leave", "discount", "overtime", "capex",
            "ncr_waiver", "credit_limit"} <= kinds


def test_amounts_sit_above_the_policy_bands():
    for r in approvals.build(make_ctx()):
        a = r.args
        if r.kind == "purchase_order":
            assert a["value_inr"] > 1_50_000, r.ref
        elif r.kind == "discount":
            if a["approval_band"].startswith("Traded"):
                assert a["discount_pct"] > 10, r.ref
            elif "25,00,000" in a["approval_band"]:
                assert a["list_value_inr"] >= 25_00_000, r.ref
            else:
                assert a["discount_pct"] > 3, r.ref
        elif r.kind == "leave":
            assert a["days"] >= 3, r.ref
        elif r.kind == "credit_limit":
            assert a["new_limit_inr"] > 10_00_000 or a["new_terms_days"] > 45, r.ref
        elif r.kind == "capex":
            assert a["amount_inr"] > 5_00_000, r.ref
        elif r.kind == "travel_advance":
            assert a["advance_inr"] > 25_000, r.ref


def test_payloads_are_fictional():
    for r in approvals.build(make_ctx()):
        text = json.dumps(r.payload(), ensure_ascii=False)
        assert world.OWNER.email not in text
        for email in EMAIL.findall(text):
            assert email.endswith(".example"), (r.key, email)
        for phone in re.findall(r"\+91[\s\d]{6,}\d", text):
            assert FAKE_PHONE.match(phone), (r.key, phone)


def test_seed_writes_the_contract_of_task_6287():
    ctx = make_ctx()
    approvals.seed(ctx)
    rows = ctx.conn.actions
    assert len(rows) == len(approvals.build(ctx))
    assert set(rows) == set(approvals.row_ids(ctx))
    now = datetime.now(UTC)
    for r in rows.values():
        assert r["action"] in approvals.ACTIONS
        assert r["organization_id"] == ORG
        assert r["authority"] == "suggest"
        assert r["disposition"] == "needs_approval"
        assert r["destructive"] is True
        assert set(r["payload"]) <= {"kind", "summary", "args", "note"}
        assert r["payload"]["kind"] in approvals.PREFIX
        assert r["target"].startswith(approvals.PREFIX[r["payload"]["kind"]] + ":")
        assert r["actor"].startswith("agent:")
        assert timedelta(0) < now - r["created_at"] < timedelta(days=10)
        if r["status"] == "pending":
            assert r["reviewed_by"] is None and r["reviewed_at"] is None
        else:
            assert r["status"] in ("applied", "rejected")
            assert r["reviewed_by"] == world.OWNER.email
            assert r["created_at"] < r["reviewed_at"] < now
    assert uuid.UUID(next(iter(rows))) in {sid("approval", r.key)
                                           for r in approvals.build(ctx)}


def test_approvals_seed_twice_gives_the_same_rows():
    ctx = make_ctx()
    first = approvals.seed(ctx)
    counts = approvals.verify(ctx)
    approvals.seed(ctx)
    assert approvals.verify(ctx) == counts
    assert counts["approvals"] == first["approvals"]
    assert counts["approvals_pending"] + counts["approvals_decided"] == counts["approvals"]


def test_approvals_reset_deletes_only_our_ids():
    ctx = make_ctx()
    approvals.reset(ctx)  # safe on an empty org
    approvals.seed(ctx)
    ctx.conn.actions.update(ctx.conn.foreign)
    approvals.reset(ctx)
    assert set(ctx.conn.actions) == set(ctx.conn.foreign)
    deletes = [(s, p) for s, p in ctx.conn.calls if s.startswith("DELETE")]
    for sql, (org, ids) in deletes:
        assert "organization_id = %s" in sql
        assert org == ORG
        assert sorted(ids) == sorted(approvals.row_ids(ctx))


def test_payload_dates_follow_the_anchor():
    a = {r.key: r for r in approvals.build(make_ctx())}
    b = {r.key: r for r in approvals.build(make_ctx(anchor=ANCHOR + timedelta(days=7)))}
    assert a.keys() == b.keys()
    leave = next(k for k in a if k.startswith("leave:"))
    assert a[leave].args["from"] != b[leave].args["from"]


# ── R8: the SQL of both slices on a real Postgres ────────────────────────

from tests.unit._projects_clone import clone_url, module_clone  # noqa: E402

_TENANT_URL = clone_url("aroh_mfg_s4")
_s4_clone = module_clone("aroh_mfg_s4")
_r8 = pytest.mark.skipif(
    not _TENANT_URL, reason="TENANT_LADDER_DATABASE_URL unset — R8 requires a REAL Postgres.")


@_r8
def test_r8_approvals_and_knowledge_sql_on_a_real_schema():
    import psycopg

    from scripts.demo_seed.aroh_mfg import run

    dsn = re.sub(r"^postgresql\+\w+://", "postgresql://", _TENANT_URL)
    conn = psycopg.connect(dsn, autocommit=True)
    try:
        ctx = Ctx.open(env={}, today=ANCHOR, conn=conn, api=None)
        run.seed_foundation(ctx)
        ctx.bind()

        # Approvals: reset on an empty org, seed twice, the same counts.
        approvals.reset(ctx)
        first = approvals.seed(ctx)
        counts = approvals.verify(ctx)
        approvals.seed(ctx)
        assert approvals.verify(ctx) == counts
        assert counts["approvals"] == first["approvals"] >= 36
        rows = conn.execute(
            "SELECT DISTINCT action, authority, disposition, destructive "
            "FROM pending_actions WHERE organization_id = %s AND status = 'pending'",
            (ORG,)).fetchall()
        assert rows == [("approval.record", "suggest", "needs_approval", True)]
        kinds = {r[0] for r in conn.execute(
            "SELECT payload->>'kind' FROM pending_actions WHERE organization_id = %s",
            (ORG,)).fetchall()}
        assert kinds <= set(approvals.PREFIX)

        # A row of another proposer in the same org outlives the reset.
        other = str(uuid.uuid4())
        conn.execute(
            "INSERT INTO pending_actions (id, organization_id, actor, action, target, "
            "authority, disposition) VALUES (%s, %s, 'agent:x', 'x.y', 't', "
            "'suggest', 'needs_approval')", (other, ORG))
        approvals.reset(ctx)
        assert approvals.verify(ctx)["approvals"] == 0
        assert conn.execute("SELECT 1 FROM pending_actions WHERE id = %s",
                            (other,)).fetchone()

        # Knowledge: the rows the API would make, then the reset.
        def space(slug):
            return conn.execute(
                "INSERT INTO kb_spaces (organization_id, slug, name, kind, owner_email) "
                "VALUES (%s, %s, %s, 'team', %s) RETURNING id",
                (ORG, slug, slug, world.OWNER.email)).fetchone()[0]

        def page(space_id, parent=None):
            return conn.execute(
                "INSERT INTO kb_pages (organization_id, space_id, parent_id, title, "
                "body_md, state, author_email) VALUES (%s, %s, %s, 'T', 'B', "
                "'published', %s) RETURNING id",
                (ORG, space_id, parent, world.OWNER.email)).fetchone()[0]

        ours = space(knowledge.SPACE_SLUGS[0])
        conn.execute("INSERT INTO kb_space_grants (organization_id, space_id, subject, "
                     "level, created_by) VALUES (%s, %s, 'org', 'read', 'system')",
                     (ORG, ours))
        page(ours, page(ours))
        theirs = space("team-someone-else")
        kept = page(theirs)
        # The Company space as ensure_company_space makes it, with our four
        # pages, a member's page, a member's page that has one of our titles,
        # and a child page of ours.
        company = conn.execute(
            "INSERT INTO kb_spaces (organization_id, slug, name, kind) "
            "VALUES (%s, 'company', 'Company', 'company') RETURNING id",
            (ORG,)).fetchone()[0]

        def cpage(title, author, parent=None):
            return conn.execute(
                "INSERT INTO kb_pages (organization_id, space_id, parent_id, title, "
                "body_md, state, author_email) VALUES (%s, %s, %s, %s, 'B', "
                "'published', %s) RETURNING id",
                (ORG, company, parent, title, author)).fetchone()[0]

        ours_c = [cpage(t, world.OWNER.email) for t in knowledge.COMPANY_TITLES]
        member_page = cpage("Canteen menu", "member@kaveri.example")
        same_title = cpage(knowledge.COMPANY_TITLES[0], "member@kaveri.example")
        child_of_ours = cpage("Sub page", world.OWNER.email, ours_c[0])
        conn.execute(
            "INSERT INTO kb_chunks (organization_id, space_id, source_kind, source_id, "
            "ordinal, raw, content_sha) VALUES (%s, %s, 'page', %s, 0, 'x', 'sha')",
            (ORG, company, ours_c[0]))
        assert knowledge.verify(ctx) == {
            "kb_company_pages": len(knowledge.COMPANY_TITLES),
            "kb_spaces": 1, "kb_pages": 2,
            "kb_pages_published": 2, "kb_pages_nested": 1}
        knowledge.reset(ctx)
        knowledge.reset(ctx)  # safe when nothing is left
        # The pages go and the space stays, so a reseed makes no space.
        assert knowledge.verify(ctx) == {"kb_company_pages": 0, "kb_spaces": 1,
                                         "kb_pages": 0, "kb_pages_published": 0,
                                         "kb_pages_nested": 0}
        # The Company space and every page that is not ours survive.
        assert conn.execute("SELECT 1 FROM kb_spaces WHERE id = %s",
                            (company,)).fetchone()
        for keep in (member_page, same_title):
            assert conn.execute("SELECT 1 FROM kb_pages WHERE id = %s",
                                (keep,)).fetchone()
        # A child of a deleted root page loses its parent, and stays.
        assert conn.execute("SELECT parent_id FROM kb_pages WHERE id = %s",
                            (child_of_ours,)).fetchone() == (None,)
        assert not conn.execute("SELECT 1 FROM kb_chunks WHERE source_id = %s",
                                (ours_c[0],)).fetchone()
        assert conn.execute("SELECT 1 FROM kb_space_grants WHERE space_id = %s",
                            (ours,)).fetchone()
        assert conn.execute("SELECT 1 FROM kb_pages WHERE id = %s", (kept,)).fetchone()
    finally:
        conn.close()
