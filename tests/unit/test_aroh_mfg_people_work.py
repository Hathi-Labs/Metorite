"""AROH-DEMO S1 (task 6280): the people and work modules of the Kaveri demo seed.

Hermetic. The real ``world`` loads, and a fake ``ctx`` records each gateway
call and each SQL statement. No database, no network.
"""

from __future__ import annotations

import re
from collections import Counter
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest

from scripts.demo_seed.aroh_mfg import people, work, world
from scripts.demo_seed.aroh_mfg.ctx import Ctx, monday_of

ROOT = Path(__file__).resolve().parents[2]
ORG = str(world.ORG_ID)
OWNER = world.OWNER.email
DEFAULT_LANES = ("Backlog", "To do", "In progress", "Done")
ID_RE = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
PHONE_RE = re.compile(r"^\+91 98000 000\d\d$")


class FakeCursor:
    def __init__(self, rows=(), rowcount=1):
        self.rows = list(rows)
        self.rowcount = rowcount

    def fetchall(self):
        return self.rows

    def fetchone(self):
        return self.rows[0] if self.rows else None


class FakeConn:
    """Records each statement. The space lookup of ``reset`` finds one row."""

    def __init__(self):
        self.calls: list[tuple[str, tuple]] = []

    def execute(self, sql, params=()):
        self.calls.append((sql, tuple(params)))
        if sql.startswith("SELECT id::text FROM pm_projects"):
            return FakeCursor([("11111111-1111-4111-8111-111111111111",)])
        if "count(*)" in sql:
            return FakeCursor([(0,)])
        return FakeCursor(rowcount=1)

    @contextmanager
    def transaction(self):
        yield


class FakeApi:
    """A gateway that hands out ids and keeps the lanes of each space."""

    def __init__(self):
        self.calls: list[tuple[str, str, str, dict | None, dict | None]] = []
        self.n = 0
        self.lanes: dict[str, list[str]] = {}

    def call(self, method, path, as_=OWNER, **kw):
        body = kw.get("json")
        out: dict | None = {}
        if method == "GET" and path.endswith("/statuses"):
            node = path.split("/")[3]
            names = list(DEFAULT_LANES) + self.lanes.get(node, [])
            out = {"rows": [{"name": n, "id": f"lane-{node}-{n}"} for n in names]}
        elif method == "POST":
            self.n += 1
            out = {"id": f"00000000-0000-4000-8000-{self.n:012d}"}
            if path.endswith("/statuses"):
                self.lanes.setdefault(path.split("/")[3], []).append(body["name"])
        self.calls.append((method, path, as_, body, out))
        return out


def make_ctx(anchor: date | None = None) -> Ctx:
    anchor = anchor or monday_of(date.today())
    return Ctx(conn=FakeConn(), api=FakeApi(), org_id=ORG, anchor=anchor,
               today=anchor + timedelta(days=2))


@pytest.fixture(scope="module")
def seeded():
    ctx = make_ctx()
    counts = work.seed(ctx)
    return ctx, counts


def calls(ctx, method, path=None):
    return [c for c in ctx.api.calls
            if c[0] == method and (path is None or c[1] == path)]


def norm(path: str) -> str:
    return ID_RE.sub("{id}", path)


def day_of(stamp: str) -> date:
    return datetime.fromisoformat(stamp).date()


# ── Counts ───────────────────────────────────────────────────────────────


def test_three_spaces_and_the_projects_of_the_world(seeded):
    ctx, counts = seeded
    nodes = calls(ctx, "POST", "/projects/nodes")
    spaces = [c for c in nodes if "parent_project_id" not in c[3]]
    projects = [c for c in nodes if "parent_project_id" in c[3]]
    assert sorted(c[3]["name"] for c in spaces) == sorted(world.SPACES)
    names = {c[3]["name"] for c in projects}
    assert {p.name for p in world.PROJECTS} <= names
    assert 12 <= len(projects) <= 18
    assert counts["spaces"] == 3 and counts["projects"] == len(projects)


def test_about_250_tasks_and_a_few_hundred_comments(seeded):
    ctx, counts = seeded
    tasks = calls(ctx, "POST", "/projects/tasks")
    assert 230 <= len(tasks) <= 290
    comments = [c for c in ctx.api.calls if c[1].endswith("/comments")]
    assert 200 <= len(comments) <= 400
    assert counts["comments"] == len(comments)


def test_each_space_has_custom_lanes_and_tasks_use_them(seeded):
    ctx, _ = seeded
    assert all(len(v) >= 1 for v in ctx.api.lanes.values())
    assert len(ctx.api.lanes) == 3
    custom_ids = {f"lane-{node}-{n}" for node, names in ctx.api.lanes.items()
                  for n in names}
    used = Counter(c[3]["status_id"] for c in calls(ctx, "POST", "/projects/tasks"))
    assert sum(used[i] for i in custom_ids) >= 5
    for lane in DEFAULT_LANES:
        assert sum(n for i, n in used.items() if i.endswith(f"-{lane}")) >= 10, lane


def test_storyline_tasks_land_in_the_project_of_their_customer(seeded):
    ctx, _ = seeded
    titles = {c[3]["title"]: c[3] for c in calls(ctx, "POST", "/projects/tasks")}
    node_of = {c[4]["id"]: c[3]["name"] for c in calls(ctx, "POST", "/projects/nodes")}
    for story in world.STORYLINES:
        for title in story.task_titles:
            assert title in titles, title
            body = titles[title]
            assert story.deal.lower() in body["tags"]
            project = node_of[body["project_id"]]
            cust = world.customer(story.customer).name.split()[0]
            assert cust in project, (title, project)


# ── The calendar and My Day ──────────────────────────────────────────────


def block_bodies(ctx):
    out = []
    for method, _path, _as, body, _out in ctx.api.calls:
        if body and body.get("scheduled_start") and method in ("POST", "PATCH"):
            out.append(body)
    return out


def test_calendar_covers_every_working_day_from_minus_28_to_plus_13(seeded):
    ctx, _ = seeded
    per_day = Counter(day_of(b["scheduled_start"]) for b in block_bodies(ctx))
    want = {ctx.anchor + timedelta(days=o) for o in range(-28, 14)
            if (ctx.anchor + timedelta(days=o)).weekday() != 6}
    assert set(per_day) == want
    for d, n in per_day.items():
        if d.weekday() < 5:
            assert 4 <= n <= 6, (d, n)


def test_blocks_are_ist_and_end_after_they_start(seeded):
    ctx, _ = seeded
    for b in block_bodies(ctx):
        assert b["scheduled_start"].endswith("+05:30")
        assert b["scheduled_end"].endswith("+05:30")
        assert datetime.fromisoformat(b["scheduled_end"]) > datetime.fromisoformat(
            b["scheduled_start"])
    for c in ctx.api.calls:
        if c[3] and c[3].get("due_at"):
            assert c[3]["due_at"].endswith("T18:00:00+05:30")


def test_the_owner_has_team_tasks_due_on_the_run_day_and_the_six_after(seeded):
    ctx, _ = seeded
    days = Counter()
    for c in calls(ctx, "POST", "/projects/tasks"):
        if OWNER in c[3].get("assignees", []) and c[3].get("due_at"):
            days[day_of(c[3]["due_at"])] += 1
    for o in range(7):
        assert days[ctx.today + timedelta(days=o)] >= 1, o


def test_open_team_tasks_count_from_the_run_day():
    """A run on a Sunday gives the same share of late tasks as a Monday run."""
    def late(ctx):
        n = 0
        for c in calls(ctx, "POST", "/projects/tasks"):
            if c[3].get("due_at") and not c[3]["status_id"].endswith("-Done"):
                n += day_of(c[3]["due_at"]) < ctx.today
        return n

    mon, sun = make_ctx(), make_ctx()
    sun.today = sun.anchor + timedelta(days=6)
    mon.today = mon.anchor
    work.seed(mon)
    work.seed(sun)
    assert abs(late(sun) - late(mon)) <= 10
    assert work.today_shift(sun) == 6 and work.today_shift(mon) == 0


def test_the_lens_has_next_inbox_waiting_and_someday(seeded):
    ctx, counts = seeded
    patches = [c[3] for c in ctx.api.calls if c[1].endswith("/personal")]
    disp = Counter(p.get("disposition") for p in patches)
    assert disp["WAITING"] == len(work.WAITING) and disp["SOMEDAY"] == len(work.SOMEDAY)
    assert disp["NEXT"] >= len(work.NEXT_ACTIONS)
    for p in patches:
        if p.get("disposition") == "WAITING":
            assert p["waiting_on"]["email"].endswith(".example")
            assert p["delegated_at"] < p["expected_by"]
    assert counts["inbox"] == len(work.INBOX)
    assert len(calls(ctx, "POST", "/projects/my/project")) == 1


def test_past_personal_blocks_are_completed(seeded):
    ctx, counts = seeded
    done = [c for c in ctx.api.calls if c[1].endswith("/complete")]
    assert len(done) == counts["completed_blocks"] > 80


def test_every_personal_capture_is_a_title_that_reset_finds(seeded):
    ctx, _ = seeded
    known = work.personal_titles(world)
    for c in calls(ctx, "POST", "/projects/my/tasks"):
        assert c[3]["title"] in known


# ── Identity and data rules ──────────────────────────────────────────────


def test_every_address_is_example_or_the_owner(seeded):
    ctx, _ = seeded

    def ok(e):
        return e.endswith(".example") or e == OWNER

    for _m, _p, as_, body, _o in ctx.api.calls:
        assert ok(as_), as_
        body = body or {}
        for e in body.get("assignees", []):
            assert ok(e), e
        if body.get("lead"):
            assert ok(body["lead"])


def test_a_comment_comes_from_an_assignee_of_its_task(seeded):
    ctx, _ = seeded
    assignees = {c[4]["id"]: set(c[3].get("assignees", []))
                 for c in calls(ctx, "POST", "/projects/tasks")}
    comments = [c for c in ctx.api.calls if c[1].endswith("/comments")]
    assert comments
    for _m, path, as_, body, _o in comments:
        tid = path.split("/")[3]
        assert as_ in assignees[tid]
        assert "@" not in body["body"] and "#" not in body["body"]


def test_no_text_makes_a_mention_or_a_task_link(seeded):
    ctx, _ = seeded
    for c in ctx.api.calls:
        for key in ("title", "description", "next_action"):
            text = (c[3] or {}).get(key) or ""
            assert "@" not in text and "#" not in text, text


def test_people_rows_carry_fake_phones_and_the_org():
    ctx = make_ctx()
    out = people.seed(ctx)
    updates = [p for s, p in ctx.conn.calls if s == people.UPDATE_PERSON]
    assert len(updates) == len(world.PEOPLE) + 1
    for p in updates:
        assert PHONE_RE.match(p[3]), p[3]
        assert p[-2] == ORG
        assert p[-1].endswith(".example") or p[-1] == OWNER
    skills = [p for s, p in ctx.conn.calls if s == people.UPSERT_SKILL]
    assert len(skills) == sum(len(p.skills) for p in (world.OWNER, *world.PEOPLE))
    assert out["people_updated"] == len(updates)
    for _s, p in ctx.conn.calls:
        for v in p:
            assert v not in ("default", "northwind-demo")


# ── Tenant scope ─────────────────────────────────────────────────────────


def writes(conn_calls):
    return [(s, p) for s, p in conn_calls
            if s.lstrip().split()[0].upper() in ("INSERT", "UPDATE", "DELETE")]


def all_statements():
    ctx = make_ctx()
    work.seed(ctx)
    work.reset(ctx)
    work.verify(ctx)
    people.seed(ctx)
    people.reset(ctx)
    people.verify(ctx)
    return ctx.conn.calls


def test_every_statement_names_the_org_and_passes_it():
    stmts = all_statements()
    assert writes(stmts)
    for sql, params in stmts:
        n = sql.count("organization_id = %s")
        assert n >= 1, sql
        assert sum(1 for v in params if v == ORG) >= n, sql
        assert "'default'" not in sql and "northwind" not in sql


def test_reset_deletes_only_inside_the_org():
    ctx = make_ctx()
    work.reset(ctx)
    people.reset(ctx)
    deletes = [(s, p) for s, p in ctx.conn.calls if s.startswith("DELETE")]
    assert len(deletes) == 4
    for sql, params in deletes:
        assert "WHERE organization_id = %s" in sql
        assert params[0] == ORG
    # The space delete names only ids that the org-scoped lookup found.
    ids = {p[1][0] for s, p in ctx.conn.calls if s == work.DELETE_SPACES}
    assert ids == {"11111111-1111-4111-8111-111111111111"}
    personal = next(p for s, p in ctx.conn.calls if s == work.DELETE_PERSONAL)
    assert personal[2] == OWNER and personal[4] == OWNER
    assert set(personal[3]) == work.personal_titles(world)


def test_seed_runs_reset_first_and_twice_gives_the_same_calls():
    ctx = make_ctx()
    work.seed(ctx)
    first_api = Counter((m, norm(p)) for m, p, *_ in ctx.api.calls)
    first_sql = Counter(s for s, _ in ctx.conn.calls)
    assert ctx.conn.calls[0][0] == work.SELECT_SPACES
    ctx.api.calls.clear()
    ctx.conn.calls.clear()
    work.seed(ctx)
    assert Counter((m, norm(p)) for m, p, *_ in ctx.api.calls) == first_api
    assert Counter(s for s, _ in ctx.conn.calls) == first_sql


def test_people_seed_twice_gives_the_same_statements():
    ctx = make_ctx()
    a = people.seed(ctx)
    first = list(ctx.conn.calls)
    ctx.conn.calls.clear()
    b = people.seed(ctx)
    assert a == b and ctx.conn.calls == first


# ── Dates ────────────────────────────────────────────────────────────────


def stamps(ctx):
    out = []
    for c in ctx.api.calls:
        for key in ("due_at", "scheduled_start", "scheduled_end",
                    "delegated_at", "expected_by"):
            v = (c[3] or {}).get(key)
            if v:
                out.append(datetime.fromisoformat(v))
    return out


def test_every_date_moves_with_the_anchor():
    a = make_ctx()
    b = make_ctx(a.anchor + timedelta(days=21))
    work.seed(a)
    work.seed(b)
    sa, sb = stamps(a), stamps(b)
    assert len(sa) == len(sb) > 300
    assert all(y - x == timedelta(days=21) for x, y in zip(sa, sb, strict=True))
    ba = [p for s, p in a.conn.calls if "unnest" in s]
    bb = [p for s, p in b.conn.calls if "unnest" in s]
    for pa, pb in zip(ba, bb, strict=True):
        assert all(y - x == timedelta(days=21) for x, y in zip(pa[1], pb[1], strict=True))


def test_backdated_rows_are_in_the_past():
    ctx = make_ctx()
    work.seed(ctx)
    monday = datetime(ctx.anchor.year, ctx.anchor.month, ctx.anchor.day,
                      tzinfo=work.IST)
    for sql, params in ctx.conn.calls:
        if "unnest" in sql and "created_at" in sql:
            assert all(t < monday for t in params[1]), sql


def test_no_hard_coded_calendar_date_in_the_modules():
    for name in ("people.py", "work.py"):
        src = (ROOT / "scripts" / "demo_seed" / "aroh_mfg" / name).read_text(
            encoding="utf-8")
        assert not re.search(r"20\d\d-\d\d-\d\d", src), name
        assert not re.search(r"date\(\s*\d{4}\s*,", src), name


def test_verify_returns_integer_counts():
    ctx = make_ctx()
    for mod in (work, people):
        out = mod.verify(ctx)
        assert out and all(isinstance(v, int) for v in out.values())


def test_a_week_label_uses_english_months_in_any_locale():
    ctx = make_ctx()
    blocks = work.calendar_blocks(world, ctx.anchor)
    linked = [b.title for b in blocks if b.project]
    assert linked
    for title in linked:
        label = title.rsplit("(week of ", 1)[1].rstrip(")")
        day, month = label.split()
        assert day.isdigit() and month in work.MONTHS


def test_the_order_of_run_py_gives_the_same_rows_as_a_direct_seed():
    """run.py calls reset, then seed, then verify. seed resets again, and that
    second reset only repeats the same scoped statements."""
    direct = make_ctx()
    work.seed(direct)
    ordered = make_ctx()
    work.reset(ordered)
    n_reset = len(ordered.conn.calls)
    work.seed(ordered)
    assert Counter(s for s, _ in ordered.conn.calls[n_reset:]) == Counter(
        s for s, _ in direct.conn.calls)
    assert len(ordered.api.calls) == len(direct.api.calls)
