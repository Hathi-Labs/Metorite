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


TASK_A = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
TASK_B = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"
TASK_C = "cccccccc-cccc-4ccc-8ccc-cccccccccccc"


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
        if sql == work.DELETE_SPACE_TASKS:
            return FakeCursor([(TASK_A,), (TASK_B,)])
        if sql == work.DELETE_PERSONAL:
            return FakeCursor([(TASK_C,)])
        return FakeCursor(rowcount=1)

    @contextmanager
    def transaction(self):
        yield


class FakeApi:
    """A gateway that hands out ids and keeps the lanes of each space."""

    def __init__(self, events=True):
        self.calls: list[tuple[str, str, str, dict | None, dict | None]] = []
        self.n = 0
        self.lanes: dict[str, list[str]] = {}
        self.events = events

    def call(self, method, path, as_=OWNER, **kw):
        body = kw.get("json")
        out: dict | None = {}
        if method == "GET" and path == "/version":
            out = {"env": "dev", "calendar_events": self.events}
        elif method == "GET" and path.endswith("/statuses"):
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


def test_the_deal_owner_is_the_first_assignee_of_each_storyline_task(seeded):
    ctx, _ = seeded
    titles = {c[3]["title"]: c[3] for c in calls(ctx, "POST", "/projects/tasks")}
    for story in world.STORYLINES:
        lead = world.person(world.deal(story.deal).owner).email
        for title in story.task_titles:
            who = titles[title]["assignees"]
            assert who[0] == lead, (title, who)
            assert len(who) == len(set(who))
    want = {"DL-2041": "kavya", "DL-2042": "vikram", "DL-2043": "arvind",
            "DL-2044": "kavya"}
    for deal, key in want.items():
        assert world.deal(deal).owner == key


def test_every_space_project_and_task_carries_the_source_mark(seeded):
    ctx, _ = seeded
    for c in calls(ctx, "POST", "/projects/nodes"):
        assert c[3]["source"] == work.SOURCE == "import"
    for c in calls(ctx, "POST", "/projects/tasks"):
        assert c[3]["source"] == work.SOURCE
    marked = {c[1].split("/")[3] for c in calls(ctx, "PATCH")
              if c[3] and c[3].get("source") == work.SOURCE}
    for c in calls(ctx, "POST", "/projects/my/tasks"):
        assert c[4]["id"] in marked


# ── The calendar and My Day ──────────────────────────────────────────────


def block_bodies(ctx):
    out = []
    for method, _path, _as, body, _out in ctx.api.calls:
        if body and body.get("scheduled_start") and method in ("POST", "PATCH"):
            out.append(body)
    return out


def test_calendar_covers_every_day_from_minus_28_to_plus_13(seeded):
    ctx, _ = seeded
    per_day = Counter(day_of(b["scheduled_start"]) for b in block_bodies(ctx))
    want = {ctx.anchor + timedelta(days=o) for o in range(-28, 14)}
    assert set(per_day) == want
    for d, n in per_day.items():
        if d.weekday() < 5:
            assert 4 <= n <= 6, (d, n)
        else:
            assert 1 <= n <= 2, (d, n)  # a lighter weekend, a Sunday included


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
    """A run on a Sunday has the same late tasks as a Monday run. Only a
    storyline task can add to the list, because its due date follows the
    close of its deal and not the run day."""
    def late(ctx):
        out = set()
        for c in calls(ctx, "POST", "/projects/tasks"):
            body = c[3]
            if (body.get("due_at") and not body["status_id"].endswith("-Done")
                    and day_of(body["due_at"]) < ctx.today):
                out.add(body["title"])
        return out

    mon, sun = make_ctx(), make_ctx()
    sun.today = sun.anchor + timedelta(days=6)
    mon.today = mon.anchor
    work.seed(mon)
    work.seed(sun)
    story = {t for s in world.STORYLINES for t in s.task_titles}
    assert late(mon) <= late(sun)
    assert late(sun) - late(mon) <= story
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


def test_past_personal_blocks_are_completed_but_five_from_the_last_days(seeded):
    ctx, counts = seeded
    done = [c for c in ctx.api.calls if c[1].endswith("/complete")]
    assert len(done) == counts["completed_blocks"] > 80
    shift = work.today_shift(ctx)
    past = [b for b in work._raw_blocks(world) if b.project is None and b.offset < shift]
    assert counts["open_past_blocks"] == work.OPEN_PAST_BLOCKS == 5
    assert counts["completed_blocks"] + counts["open_past_blocks"] == len(past)
    days = sorted({o for o in range(shift - 1, work.CAL_FIRST - 1, -1)
                   if o % 7 != 6}, reverse=True)[:3]
    for offset, _title in work.open_past_blocks(world, shift):
        assert offset in days


def test_a_past_linked_block_states_no_disposition(seeded):
    """A stated NEXT on a done task reopens it (personal.reopen_if_closed), and
    the Calendar then counts it as unfinished."""
    ctx, _ = seeded
    done_ids = {c[4]["id"] for c in calls(ctx, "POST", "/projects/tasks")
                if c[3]["status_id"].endswith("-Done")}
    for c in ctx.api.calls:
        if c[1].endswith("/personal") and c[1].split("/")[3] in done_ids:
            assert "disposition" not in c[3], c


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
        for key in ("title", "description", "next_action", "notes", "location"):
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
    assert len(deletes) == 6
    for sql, params in deletes:
        assert "WHERE organization_id = %s" in sql
        assert params[0] == ORG
    # The space delete names only ids that the org-scoped lookup found.
    ids = {p[1][0] for s, p in ctx.conn.calls if s == work.DELETE_SPACES}
    assert ids == {"11111111-1111-4111-8111-111111111111"}
    personal = next(p for s, p in ctx.conn.calls if s == work.DELETE_PERSONAL)
    assert personal == (ORG, ORG, OWNER, personal[3], OWNER, work.SOURCE)
    assert set(personal[3]) == work.personal_titles(world)
    space = next(p for s, p in ctx.conn.calls if s == work.SELECT_SPACES)
    assert space == (ORG, list(world.SPACES), OWNER, work.SOURCE)
    events = next(p for s, p in ctx.conn.calls if s == work.DELETE_EVENTS)
    assert events == (ORG, OWNER, events[2], f"%{work.EVENT_MARK}")
    assert set(events[2]) == work.event_titles(world)
    clear = next(p for s, p in ctx.conn.calls if s == people.CLEAR_SKILLS)
    assert clear == (ORG, people.MARK)


def test_reset_removes_the_tombstones_of_its_own_tasks_only():
    """Migration 168's trigger writes a tombstone for each deleted task. Reset
    deletes exactly the tombstones of the task ids that its two task deletes
    returned, inside the bound org, so the table stays flat across resets."""
    ctx = make_ctx()
    work.reset(ctx)
    sqls = [s for s, _ in ctx.conn.calls]
    assert work.DELETE_TOMBSTONES in sqls
    params = next(p for s, p in ctx.conn.calls if s == work.DELETE_TOMBSTONES)
    assert params[0] == ORG
    assert sorted(params[1]) == sorted([TASK_A, TASK_B, TASK_C])
    # The tombstones go after the tasks, and the statement is scoped.
    assert sqls.index(work.DELETE_TOMBSTONES) > sqls.index(work.DELETE_PERSONAL)
    sql = squash(work.DELETE_TOMBSTONES)
    assert "WHERE organization_id = %s" in sql and "task_id = ANY(%s::uuid[])" in sql
    assert sql.count("%s") == 2 and " OR " not in sql.upper()


def test_a_reset_that_deletes_no_task_deletes_no_tombstone():
    ctx = make_ctx()
    ctx.conn.execute = lambda sql, params=(): (
        ctx.conn.calls.append((sql, tuple(params))) or FakeCursor([]))
    work.reset(ctx)
    assert work.DELETE_TOMBSTONES not in [s for s, _ in ctx.conn.calls]


def test_every_day_of_the_window_has_blocks_and_events_sunday_the_lightest():
    """The demo may run on any day, so the Calendar Day view of a Sunday has
    rows. A weekend has fewer and shorter blocks than a weekday."""
    blocks = work.calendar_blocks(world, monday_of(date(2026, 12, 14)))
    by_day = Counter(b.offset for b in blocks)
    for off in range(work.CAL_FIRST, work.CAL_LAST + 1):
        assert by_day[off] >= 1, off
    sundays = [o for o in range(work.CAL_FIRST, work.CAL_LAST + 1) if o % 7 == 6]
    assert len(sundays) == 6
    for shift in (0, 6):
        ev = Counter(e.offset for e in work.calendar_events(world, shift))
        for o in sundays:
            assert ev[o] >= 1, (shift, o)

    def mins(b):
        return (b.end[0] * 60 + b.end[1]) - (b.start[0] * 60 + b.start[1])
    for o in sundays:
        sun = [b for b in blocks if b.offset == o]
        wk = [b for b in blocks if b.offset == o - 5]
        assert len(sun) < len(wk) and sum(map(mins, sun)) < sum(map(mins, wk))


def squash(sql: str) -> str:
    return " ".join(sql.split())


#: Each clause that keeps reset on this module's own rows. A statement that
#: loses one of them fails here.
RESET_CLAUSES = {
    "SELECT_SPACES": (
        "organization_id = %s", "parent_project_id IS NULL",
        "personal_owner IS NULL", "name = ANY(%s)",
        "lower(created_by) = lower(%s)", "source = %s"),
    "DELETE_SPACE_TASKS": ("organization_id = %s", "root_project_id = ANY(%s::uuid[])"),
    "DELETE_SPACES": ("organization_id = %s", "id = ANY(%s::uuid[])"),
    "DELETE_PERSONAL": (
        "WHERE organization_id = %s",
        "SELECT id FROM pm_projects WHERE organization_id = %s",
        "lower(personal_owner) = lower(%s)", "title = ANY(%s)",
        "lower(created_by) = lower(%s)", "source = %s"),
    "DELETE_TOMBSTONES": ("WHERE organization_id = %s", "task_id = ANY(%s::uuid[])"),
    "DELETE_EVENTS": (
        "organization_id = %s", "lower(owner_email) = lower(%s)",
        "kind = 'event'", "source = 'metorite'", "title = ANY(%s)",
        "notes LIKE %s"),
}


@pytest.mark.parametrize("name", sorted(RESET_CLAUSES))
def test_each_reset_statement_keeps_every_scope_clause(name):
    sql = squash(getattr(work, name))
    for clause in RESET_CLAUSES[name]:
        assert clause in sql, (name, clause)
    # One placeholder for each parameter that reset passes.
    assert sql.count("%s") == {"SELECT_SPACES": 4, "DELETE_SPACE_TASKS": 2,
                               "DELETE_SPACES": 2, "DELETE_PERSONAL": 6,
                               "DELETE_TOMBSTONES": 2, "DELETE_EVENTS": 4}[name]
    assert " OR " not in sql.upper()


def test_people_reset_statements_keep_the_org_and_the_mark():
    for sql in (people.DELETE_SKILLS, people.CLEAR_SKILLS):
        s = squash(sql)
        assert "WHERE organization_id = %s" in s and "updated_by = %s" in s
        assert s.count("%s") == 2 and " OR " not in s.upper()
    assert "skills = '{}'" in people.CLEAR_SKILLS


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
                    "delegated_at", "expected_by", "starts_at", "ends_at"):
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


def test_a_week_label_names_the_monday_of_its_week():
    ctx = make_ctx()
    blocks = [b for b in work.calendar_blocks(world, ctx.anchor) if b.project]
    weeks: dict[date, set[str]] = {}
    for b in blocks:
        day = ctx.anchor + timedelta(days=b.offset)
        monday = day - timedelta(days=day.weekday())
        label = b.title.rsplit("(week of ", 1)[1].rstrip(")")
        assert label == f"{monday.day} {work.MONTHS[monday.month - 1]}", b.title
        weeks.setdefault(monday, set()).add(label)
    assert all(len(v) == 1 for v in weeks.values())


@pytest.mark.parametrize(("title", "level"), [
    ("Managing Director", "principal"),
    ("Director, Operations", "principal"),
    ("Plant Head", "lead"),
    ("Production Manager", "lead"),
    ("Assistant Manager - Stores", "mid"),
    ("Deputy Manager, Quality", "mid"),
    ("Key Account Manager", "senior"),
    ("Quality Engineer", "senior"),
    ("Stores Assistant", "junior"),
    ("Sales Coordinator", "junior"),
    ("Machinist", "mid"),
])
def test_seniority_takes_the_first_matching_rule(title, level):
    assert people.seniority(title) == level


# ── Calendar events ──────────────────────────────────────────────────────


def event_calls(ctx):
    return calls(ctx, "POST", "/tasks/calendar/entries")


def test_events_fill_the_past_weeks_and_lightly_the_next_two(seeded):
    ctx, counts = seeded
    ev = event_calls(ctx)
    assert counts["events"] == len(ev)
    per_day = Counter(day_of(c[3]["starts_at"]) for c in ev)
    run = ctx.today
    past_days = [run - timedelta(days=d) for d in range(1, 29)]
    for d in past_days:
        if d < ctx.anchor + timedelta(days=work.CAL_FIRST):
            continue
        if d.weekday() < 5:
            assert per_day[d] == 3, d
        elif d.weekday() >= 5:
            assert per_day[d] == 1, d
    ahead = sum(n for d, n in per_day.items() if d >= run)
    assert 1 <= ahead <= 8
    for d, n in per_day.items():
        if d >= run:
            assert n <= 1, d
    sundays = [d for d in per_day if d.weekday() == 6]
    assert len(sundays) == 6  # the Day view of a Sunday has a row


def test_events_are_the_owners_own_and_invite_nobody(seeded):
    """No guest, connection or call: entries.create_entry then makes a plain
    event with the organizer row only, and sends nothing."""
    ctx, _ = seeded
    for _m, _p, as_, body, _o in event_calls(ctx):
        assert as_ == OWNER
        assert not {"guests", "connection_id", "call", "attendees"} & set(body)
        assert body["notes"].endswith(work.EVENT_MARK)
        assert body["title"] in work.event_titles(world)
        assert body["starts_at"].endswith("+05:30") and body["ends_at"].endswith("+05:30")
        assert body["starts_at"] < body["ends_at"]
        assert len(body["title"]) <= 200


def test_customer_reviews_name_the_hero_deals(seeded):
    ctx, _ = seeded
    titles = " ".join(c[3]["title"] for c in event_calls(ctx))
    for story in world.STORYLINES:
        assert story.deal in titles, story.deal
    kinds = ("Customer review", "Supplier call", "Production stand-up",
             "QA review", "1:1 with")
    for k in kinds:
        assert k in titles, k


def test_no_event_when_the_gateway_has_the_switch_off():
    ctx = make_ctx()
    ctx.api.events = False
    counts = work.seed(ctx)
    assert counts["events"] == 0 and not event_calls(ctx)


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


@pytest.mark.parametrize("shift", range(7))
def test_an_open_past_block_meets_no_event(shift):
    events = work.calendar_events(world, shift)
    blocks = {(b.offset, b.title): b for b in work._raw_blocks(world)}
    open_ = work.open_past_blocks(world, shift)
    assert len(open_) == work.OPEN_PAST_BLOCKS
    for key in open_:
        b = blocks[key]
        for e in events:
            if e.offset == b.offset:
                assert not (e.start < b.end and b.start < e.end), (b, e)


@pytest.mark.parametrize("answer", [{"calendar_events": False}, {"env": "dev"}, {}])
def test_events_on_is_false_only_on_a_clean_answer(answer):
    ctx = make_ctx()
    ctx.api.call = lambda method, path, as_=OWNER, **kw: answer
    assert work.events_on(ctx) is False


def test_events_on_raises_and_names_the_error(capsys):
    ctx = make_ctx()

    def boom(method, path, as_=OWNER, **kw):
        raise RuntimeError("GET /version -> 500: down")

    ctx.api.call = boom
    with pytest.raises(RuntimeError, match="500"):
        work.events_on(ctx)
    out = capsys.readouterr().out
    assert "RuntimeError: GET /version -> 500: down" in out
    assert "is off" not in out
    # In a whole seed, only /version fails, and the run fails with it.
    full = make_ctx()
    real = full.api.call

    def version_down(method, path, as_=OWNER, **kw):
        if path == "/version":
            return boom(method, path, as_, **kw)
        return real(method, path, as_=as_, **kw)

    full.api.call = version_down
    with pytest.raises(RuntimeError, match="500"):
        work.seed(full)
    assert not event_calls(full)
