"""AROH-DEMO S3 (task 6282): the CRM slice of the Kaveri demo.

Hermetic tests. A fake gateway keeps the ``/crm`` routes that the seed calls
in memory, with the rules of the real routes that the seed meets: the Native
mode seeds 6 stages, a stage name is unique, the only won stage keeps its
type, a lost deal needs a lost reason, and a DELETE of a deal takes its links
and activities. A fake connection answers the counts of ``verify`` from the
same memory. This file is the fence (R7) of ``scripts/demo_seed/aroh_mfg/crm.py``:

* the settings PATCH is the first call, and every call acts as the OWNER;
* 40 accounts, the contacts of ``world.CUSTOMERS`` unique by email, 120 deals
  on their stage and value, 8 stages, DL-2044 at "PO awaited" for 13,92,000;
* a hero deal carries every contact of its customer, so its mail joins;
* a second seed writes nothing, and reset deletes only this slice's records;
* no call goes to a mail, form or send route, and no body names an org.
"""

from __future__ import annotations

import re
import uuid
from contextlib import contextmanager
from datetime import date, datetime, timedelta

import pytest

from scripts.demo_seed.aroh_mfg import crm, world
from scripts.demo_seed.aroh_mfg.ctx import Ctx

ORG = str(world.ORG_ID)
ANCHOR = date(2026, 12, 14)
ENTITIES = ("organizations", "contacts", "leads", "deals")


# ── Fakes ────────────────────────────────────────────────────────────────


class FakeResult:
    def __init__(self, rows):
        self.rows = list(rows)

    def fetchall(self):
        return self.rows

    def fetchone(self):
        return self.rows[0] if self.rows else None


class FakeApi:
    """The ``/crm`` routes that the seed calls, in memory."""

    NATIVE = (("Qualification", "open", 10), ("Needs Analysis", "ongoing", 25),
              ("Proposal", "ongoing", 50), ("Negotiation", "ongoing", 75),
              ("Closed Won", "won", 100), ("Closed Lost", "lost", 0))

    def __init__(self):
        self.calls: list[tuple[str, str, str, dict | None, dict | None]] = []
        self.mode = None
        self.access = "admins"
        self.stages: dict[str, dict] = {}
        self.lead_statuses: dict[str, dict] = {}
        self.reasons: dict[str, dict] = {}
        self.records: dict[str, dict[str, dict]] = {e: {} for e in ENTITIES}
        self.links: dict[tuple[str, str], dict] = {}
        self.activities: dict[str, dict] = {}

    @staticmethod
    def _id():
        return str(uuid.uuid4())

    def _native(self):
        for pos, (name, kind, prob) in enumerate(self.NATIVE):
            sid = self._id()
            self.stages[sid] = {"id": sid, "name": name, "type": kind,
                                "probability": prob, "position": (pos + 1) * 10,
                                "hidden": False}
        for pos, (name, kind) in enumerate((("New", "open"), ("Contacted", "ongoing"),
                                            ("Nurture", "ongoing"), ("Qualified", "won"),
                                            ("Lost", "lost"))):
            sid = self._id()
            self.lead_statuses[sid] = {"id": sid, "name": name, "type": kind,
                                       "position": (pos + 1) * 10}
        for label in ("Price", "Competitor", "No budget"):
            rid = self._id()
            self.reasons[rid] = {"id": rid, "label": label}

    def _stage_write(self, row, body):
        names = {s["name"] for s in self.stages.values() if s is not row}
        assert body.get("name", row.get("name")) not in names, "stage name taken"
        if row.get("type") == "won" and body.get("type", "won") != "won":
            others = [s for s in self.stages.values() if s is not row and s["type"] == "won"]
            assert others, "the only won stage lost its type"
        row.update(body)
        return dict(row)

    def _check_deal(self, row):
        stage = self.stages[row["status_id"]]
        if stage["type"] == "lost":
            assert row.get("lost_reason_id") in self.reasons, "a lost deal needs a reason"
        assert row.get("company_id") in self.records["organizations"]

    def call(self, method, path, as_=world.OWNER.email, **kw):
        body = kw.get("json")
        params = kw.get("params")
        self.calls.append((method, path, as_, body, params))
        for handler in (self._settings, self._statuses, self._records,
                        self._deal_parts, self._activity):
            found, out = handler(method, path, body, params)
            if found:
                return out
        raise AssertionError(f"unexpected call {method} {path}")

    def _settings(self, method, path, body, params):
        if path == "/crm/settings" and method == "GET":
            return True, {"mode": self.mode, "access": self.access}
        if path != "/crm/settings" or method != "PATCH":
            return False, None
        if self.mode is None and body.get("mode") == "native":
            self._native()
        self.mode = body.get("mode", self.mode)
        self.access = body.get("access", self.access)
        return True, {"mode": self.mode, "access": self.access}

    def _statuses(self, method, path, body, params):
        if path == "/crm/statuses/deal" and method == "GET":
            return True, sorted((dict(s) for s in self.stages.values()),
                                key=lambda s: s["position"])
        if path == "/crm/statuses/deal" and method == "POST":
            row = {"id": self._id(), "type": "open", "hidden": False}
            self.stages[row["id"]] = row
            return True, self._stage_write(row, body)
        m = re.fullmatch(r"/crm/statuses/deal/([0-9a-f-]+)", path)
        if m and method == "PATCH":
            return True, self._stage_write(self.stages[m.group(1)], body)
        if path == "/crm/statuses/lead" and method == "GET":
            return True, [dict(s) for s in self.lead_statuses.values()]
        if path == "/crm/lost-reasons" and method == "GET":
            return True, [dict(r) for r in self.reasons.values()]
        return False, None

    def _records(self, method, path, body, params):
        m = re.fullmatch(r"/crm/(organizations|contacts|leads|deals)(?:/([0-9a-f-]+))?", path)
        if not m:
            return False, None
        entity, rid = m.group(1), m.group(2)
        table = self.records[entity]
        if method == "GET" and rid is None:
            rows = sorted(table.values(), key=lambda r: r["seq"])
            page, size = params["page"], params["page_size"]
            assert size <= 100
            return True, {"rows": [dict(r) for r in rows[(page - 1) * size:page * size]],
                          "total": len(rows)}
        if method == "POST":
            row = {"id": self._id(), "seq": len(self.calls), **body}
            if entity == "deals":
                self._check_deal(row)
            table[row["id"]] = row
            return True, dict(row)
        if method == "PATCH":
            table[rid].update(body)
            if entity == "deals":
                self._check_deal(table[rid])
            return True, dict(table[rid])
        assert method == "DELETE"
        del table[rid]
        if entity == "deals":
            self.links = {k: v for k, v in self.links.items() if k[0] != rid}
            self.activities = {k: v for k, v in self.activities.items()
                               if v["deal_id"] != rid}
        if entity == "contacts":
            self.links = {k: v for k, v in self.links.items() if k[1] != rid}
        return True, {"deleted": rid}

    def _deal_parts(self, method, path, body, params):
        m = re.fullmatch(r"/crm/deals/([0-9a-f-]+)/(contacts|timeline|activities)", path)
        if not m:
            return False, None
        deal, part = m.group(1), m.group(2)
        assert deal in self.records["deals"]
        if (part, method) == ("contacts", "GET"):
            return True, {"rows": [{"contact": dict(self.records["contacts"][c]), **v}
                                   for (d, c), v in self.links.items() if d == deal]}
        if (part, method) == ("contacts", "POST"):
            cid = body["contact_id"]
            assert cid in self.records["contacts"]
            if body.get("is_primary"):
                for (d, _), v in self.links.items():
                    if d == deal:
                        v["is_primary"] = False
            self.links[(deal, cid)] = {"role": body.get("role"),
                                       "is_primary": bool(body.get("is_primary"))}
            return True, {}
        if (part, method) == ("timeline", "GET"):
            return True, {"entries": [{"kind": "activity", "activity": dict(a)}
                                      for a in self.activities.values()
                                      if a["deal_id"] == deal]}
        assert (part, method) == ("activities", "POST")
        assert body["type"] in ("note", "call", "meeting", "task")
        row = {"id": self._id(), "deal_id": deal, **body}
        self.activities[row["id"]] = row
        return True, dict(row)

    def _activity(self, method, path, body, params):
        m = re.fullmatch(r"/crm/activities/([0-9a-f-]+)", path)
        if not (m and method == "PATCH"):
            return False, None
        self.activities[m.group(1)].update(body)
        return True, dict(self.activities[m.group(1)])

    def writes(self):
        return [(m, p, b) for m, p, _, b, _ in self.calls if m != "GET"]


class FakeConn:
    """A bound tenant, an org slug, and the counts of ``verify`` from the API."""

    def __init__(self, api, slug="kaveri-demo", bound=ORG):
        self.api = api
        self.slug = slug
        self.bound = bound
        self.calls: list[tuple[str, tuple]] = []

    @contextmanager
    def transaction(self):
        yield self

    def execute(self, sql, params=None):
        self.calls.append((sql, params))
        if "current_setting('app.tenant_id'" in sql:
            return FakeResult([(self.bound,)])
        if "FROM organization WHERE id" in sql:
            return FakeResult([(self.slug,)])
        api = self.api
        recs = api.records
        if "FROM crm_companies" in sql:
            org, names = params
            assert org == ORG
            return FakeResult([(len({r["name"] for r in recs["organizations"].values()
                                     if r["name"] in names}),)])
        if "FROM crm_contacts" in sql:
            org, emails = params
            assert org == ORG
            return FakeResult([(len({r["email"].lower() for r in recs["contacts"].values()
                                     if r["email"].lower() in emails}),)])
        if "FROM crm_leads" in sql:
            org, emails = params
            assert org == ORG
            return FakeResult([(len({r["email"].lower() for r in recs["leads"].values()
                                     if r["email"].lower() in emails}),)])
        if "FROM crm_deal_statuses s" in sql:
            names, probs, org = params
            assert org == ORG
            want = set(zip(names, probs, strict=True))
            return FakeResult([(sum((s["name"], s["probability"]) in want
                                    for s in api.stages.values()),)])
        if "FROM crm_deal_contacts" in sql:
            org, titles = params
            assert org == ORG
            return FakeResult([(sum(recs["deals"][d]["name"] in titles
                                    for d, _ in api.links),)])
        if "FROM crm_deals d" in sql:
            titles, stages, amounts, org = params
            assert org == ORG
            want = set(zip(titles, stages, amounts, strict=True))
            return FakeResult([(sum((r["name"], api.stages[r["status_id"]]["name"],
                                     r["amount"]) in want
                                    for r in recs["deals"].values()),)])
        if "FROM crm_deals" in sql:
            org, titles = params
            assert org == ORG
            return FakeResult([(len({r["name"] for r in recs["deals"].values()
                                     if r["name"] in titles}),)])
        if "FROM crm_activities" in sql:
            assert params == (ORG,)
            return FakeResult([(sum(crm.MARK in (a.get("meta") or {})
                                    for a in api.activities.values()),)])
        raise AssertionError(f"unexpected SQL {sql}")


def make_ctx(anchor=ANCHOR, slug="kaveri-demo", bound=ORG, api=None):
    api = api or FakeApi()
    conn = FakeConn(api, slug=slug, bound=bound)
    return Ctx(conn=conn, api=api, org_id=ORG, anchor=anchor,
               today=anchor + timedelta(days=2))


N_CONTACTS = sum(len(c.contacts) for c in world.CUSTOMERS)
N_LINKS = sum(len(crm.deal_contact_keys(d)) for d in world.DEALS)
EXPECTED = {
    "crm_organizations": len(world.CUSTOMERS),
    "crm_contacts": N_CONTACTS,
    "crm_leads": crm.N_LEADS,
    "crm_deal_stages": len(world.STAGES),
    "crm_deals": len(world.DEALS),
    "crm_deals_on_stage": len(world.DEALS),
    "crm_deal_contacts": N_LINKS,
    "crm_activities": len(crm.ACTIVITIES) + len(crm.NEXT_STEPS),
}


@pytest.fixture
def seeded():
    ctx = make_ctx()
    crm.seed(ctx)
    return ctx


# ── The world of the slice ───────────────────────────────────────────────


def test_the_world_sizes():
    assert len(world.CUSTOMERS) == 40
    assert len(world.DEALS) == 120
    assert [d.key for d in world.DEALS] == [f"DL-{n}" for n in range(2041, 2161)]
    assert len(world.STAGES) == 8
    assert 300 <= len(crm.ACTIVITIES) <= 400
    assert len({a.key for a in crm.ACTIVITIES}) == len(crm.ACTIVITIES)


def test_every_activity_is_in_the_past_and_moves_with_the_anchor():
    for a in crm.ACTIVITIES:
        assert a.offset < 0, a.key
        assert a.type in ("note", "call", "meeting")
    later = make_ctx(anchor=ANCHOR + timedelta(days=7))
    a = crm.ACTIVITIES[0]
    first = crm._activity_body(make_ctx(), a)["occurred_at"]
    second = crm._activity_body(later, a)["occurred_at"]
    assert (datetime.fromisoformat(second) - datetime.fromisoformat(first)).days == 7


def test_hero_deals_get_a_richer_history_that_tells_the_storyline():
    counts = {}
    for a in crm.ACTIVITIES:
        counts[a.deal] = counts.get(a.deal, 0) + 1
    plain = max(n for k, n in counts.items() if k not in crm.HERO_ACTIVITIES)
    for story in world.STORYLINES:
        assert counts[story.deal] >= 4
        assert counts[story.deal] > plain - 1
    text = " ".join(a.body for a in crm.HERO_ACTIVITIES["DL-2044"])
    assert "60-day credit" in text and "PO" in text
    text = " ".join(a.body for a in crm.HERO_ACTIVITIES["DL-2041"])
    assert "6%" in text and "PPAP" in text


def _open_deals():
    return [d for d in world.DEALS if world.stage(d.stage).kind == "open"]


def test_each_open_deal_has_one_next_step_and_a_closed_deal_has_none():
    """The board reads an open ``task`` activity with a ``due_at`` as the next
    step (``core.NEXT_ACTIVITY_SQL``). A deal with none shows "No next step"."""
    steps = {s.deal: s for s in crm.NEXT_STEPS}
    assert len(steps) == len(crm.NEXT_STEPS) == len(_open_deals()) > 60
    assert set(steps) == {d.key for d in _open_deals()}
    for s in steps.values():
        assert s.subject and s.body and s.due >= 0
    assert steps["DL-2044"].subject == "Chase the Tungabhadra PO"
    assert "PPAP" in steps["DL-2041"].subject
    by_stage = {}
    for d in _open_deals():
        if d.key not in crm.HERO_NEXT:
            by_stage.setdefault(d.stage, set()).add(steps[d.key].subject)
    assert by_stage["Enquiry"] == {"Qualify requirement"}
    assert by_stage["PO awaited"] == {"Chase the PO"}


def test_the_seed_writes_the_next_steps_as_open_dated_tasks(seeded):
    tasks = [a for a in seeded.api.activities.values() if a["type"] == "task"]
    assert len(tasks) == len(crm.NEXT_STEPS)
    deals_with = {a["deal_id"] for a in tasks}
    assert len(deals_with) == len(_open_deals())
    for a in tasks:
        assert a["due_at"].endswith("T00:00:00+00:00") and "completed_at" not in a
        assert date.fromisoformat(a["due_at"][:10]) >= seeded.today
    share = 1 - len(deals_with) / len(_open_deals())
    assert share < 0.10


def test_a_second_seed_writes_no_next_step_and_a_later_day_moves_its_date(seeded):
    before = len(seeded.api.calls)
    crm.seed(seeded)
    assert [c for c in seeded.api.calls[before:] if c[0] != "GET"] == []
    later = make_ctx(api=seeded.api)
    later.today = later.anchor + timedelta(days=5)
    before = len(seeded.api.calls)
    crm.seed(later)
    writes = [(m, p) for m, p, _, _, _ in seeded.api.calls[before:] if m != "GET"]
    assert writes and {m for m, _ in writes} == {"PATCH"}
    assert crm.verify(later) == EXPECTED


def test_leads_are_fictional_and_meet_no_world_address():
    emails = {lead.email for lead in crm.LEADS}
    assert len(emails) == crm.N_LEADS
    assert not emails & {e.lower() for e in world.all_emails()}
    assert all(e.endswith(".example") for e in emails)
    crm.check_world()


# ── The seed ─────────────────────────────────────────────────────────────


def test_settings_come_first_and_every_call_is_the_owner(seeded):
    calls = seeded.api.calls
    assert calls[0][:2] == ("GET", "/crm/settings")
    assert calls[1][:2] == ("PATCH", "/crm/settings")
    assert calls[1][3] == {"mode": "native", "access": "everyone"}
    assert {as_ for _, _, as_, _, _ in calls} == {world.OWNER.email}


def test_the_order_is_settings_stages_accounts_contacts_leads_deals(seeded):
    firsts = {}
    for i, (method, path, _, _, _) in enumerate(seeded.api.calls):
        if method != "POST":
            continue
        parts = path.split("/")
        kind = parts[-1] if parts[2] == "deals" and len(parts) > 3 else parts[2]
        firsts.setdefault(kind, i)
    assert (firsts["statuses"] < firsts["organizations"] < firsts["contacts"]
            < firsts["leads"] < firsts["deals"])
    assert firsts["deals"] < firsts["activities"]


def test_the_counts(seeded):
    assert crm.verify(seeded) == EXPECTED
    assert len(seeded.api.records["organizations"]) == 40
    assert len(seeded.api.records["deals"]) == 120


def test_eight_stages_in_world_order_with_their_win_chance(seeded):
    rows = sorted(seeded.api.stages.values(), key=lambda s: s["position"])
    assert [(s["name"], s["probability"]) for s in rows] == [
        (s.name, s.probability) for s in world.STAGES]
    types = [s["type"] for s in rows]
    assert types[0] == "open" and types[-2:] == ["won", "lost"]
    assert set(types[1:6]) == {"ongoing"}


def test_dl_2044_is_po_awaited_for_13_92_000(seeded):
    deals = seeded.api.records["deals"].values()
    row = next(r for r in deals if r["name"] == "Tungabhadra: filter press frames and valves")
    assert seeded.api.stages[row["status_id"]]["name"] == "PO awaited"
    assert row["amount"] == 13_92_000
    assert row["owner_email"] == world.person("kavya").email
    assert row["description"].startswith("DL-2044.")


def test_every_deal_sits_on_its_world_stage_value_and_owner(seeded):
    by_name = {r["name"]: r for r in seeded.api.records["deals"].values()}
    for d in world.DEALS:
        row = by_name[d.title]
        assert seeded.api.stages[row["status_id"]]["name"] == d.stage
        assert row["amount"] == d.value_inr
        assert row["owner_email"] == world.person(d.owner).email
        assert row["expected_close_date"] == (ANCHOR + timedelta(days=d.close_offset)).isoformat()
        org = seeded.api.records["organizations"][row["company_id"]]
        assert org["name"] == world.customer(d.customer).name


def test_contacts_are_unique_by_email_and_equal_world(seeded):
    rows = list(seeded.api.records["contacts"].values())
    emails = [r["email"] for r in rows]
    assert len(emails) == len(set(e.lower() for e in emails))
    want = {k.email for c in world.CUSTOMERS for k in c.contacts}
    assert set(emails) == want
    assert set(emails) <= set(world.all_emails())
    # Phones repeat in the world, so nothing may join on one.
    phones = [k.phone for c in world.CUSTOMERS for k in c.contacts]
    assert len(set(phones)) < len(phones)


def test_a_hero_deal_carries_every_contact_of_its_customer(seeded):
    api = seeded.api
    deal_id = {r["name"]: i for i, r in api.records["deals"].items()}
    for story in world.STORYLINES:
        d = world.deal(story.deal)
        held = {api.records["contacts"][c]["email"]: v
                for (dl, c), v in api.links.items() if dl == deal_id[d.title]}
        want = {k.email for k in world.customer(d.customer).contacts}
        assert set(held) == want
        primary = [e for e, v in held.items() if v["is_primary"]]
        assert primary == [world.contact(d.contact).email]


def test_a_second_seed_writes_nothing(seeded):
    before = len(seeded.api.writes())
    crm.seed(seeded)
    assert seeded.api.writes()[before:] == []
    assert crm.verify(seeded) == EXPECTED


def test_settings_patch_only_what_differs():
    api = FakeApi()
    api.call("PATCH", "/crm/settings", json={"mode": "native"})
    ctx = make_ctx(api=api)
    before = len(api.calls)
    crm.ensure_settings(ctx, crm._new_stats())
    assert [(m, p, b) for m, p, _, b, _ in api.calls[before:]] == [
        ("GET", "/crm/settings", None),
        ("PATCH", "/crm/settings", {"mode": "native", "access": "everyone"})]
    before = len(api.calls)
    crm.ensure_settings(ctx, crm._new_stats())
    assert [m for m, *_ in api.calls[before:]] == ["GET"]


NATIVE_NAMES = {old for old, _ in crm.NATIVE_RENAMES}
WORLD_NAMES = [s.name for s in world.STAGES]


def _stage_writes(api, before):
    return [(m, p, b) for m, p, _, b, _ in api.calls[before:]
            if p.startswith("/crm/statuses/deal") and m != "GET"]


def _assert_no_rename_and_missing_posted(api, before):
    writes = _stage_writes(api, before)
    assert not [b for m, _, b in writes if m == "PATCH" and "name" in b]
    posted = [b["name"] for m, _, b in writes if m == "POST"]
    assert posted == [n for n in WORLD_NAMES if n not in NATIVE_NAMES]
    names = {s["name"] for s in api.stages.values()}
    assert names >= NATIVE_NAMES
    assert set(WORLD_NAMES) <= names


def test_a_member_stage_beside_the_native_ones_stops_the_renames():
    api = FakeApi()
    api.call("PATCH", "/crm/settings", json={"mode": "native", "access": "everyone"})
    api.call("POST", "/crm/statuses/deal", json={"name": "Site survey", "position": 70,
                                                   "probability": 30})
    ctx = make_ctx(api=api)
    before = len(api.calls)
    stats = crm.seed(ctx)
    assert stats["stages_renamed"] == 0
    _assert_no_rename_and_missing_posted(api, before)
    assert "Site survey" in {s["name"] for s in api.stages.values()}
    assert crm.verify(ctx) == EXPECTED


def test_a_deal_on_a_native_stage_stops_the_renames():
    api = FakeApi()
    api.call("PATCH", "/crm/settings", json={"mode": "native", "access": "everyone"})
    proposal = next(i for i, s in api.stages.items() if s["name"] == "Proposal")
    org = api.call("POST", "/crm/organizations", json={"name": "Someone Else Ltd"})["id"]
    theirs = api.call("POST", "/crm/deals", json={
        "name": "Not ours", "company_id": org, "status_id": proposal, "amount": 1})["id"]
    ctx = make_ctx(api=api)
    before = len(api.calls)
    stats = crm.seed(ctx)
    assert stats["stages_renamed"] == 0
    assert stats["stages_rename_skipped"] == 1
    _assert_no_rename_and_missing_posted(api, before)
    deal = api.records["deals"][theirs]
    assert api.stages[deal["status_id"]]["name"] == "Proposal"
    assert crm.verify(ctx) == EXPECTED


def test_a_fresh_native_crm_renames_the_six_stages(seeded):
    renames = [b["name"] for m, p, _, b, _ in seeded.api.calls
               if m == "PATCH" and p.startswith("/crm/statuses/deal/") and "name" in b]
    assert renames == [new for _, new in crm.NATIVE_RENAMES]


def test_a_new_week_moves_dates_and_creates_nothing(seeded):
    before = len(seeded.api.calls)
    later = make_ctx(anchor=ANCHOR + timedelta(days=7), api=seeded.api)
    crm.seed(later)
    writes = [(m, p) for m, p, _, _, _ in seeded.api.calls[before:] if m != "GET"]
    assert {m for m, _ in writes} == {"PATCH"}
    assert any(p.startswith("/crm/activities/") for _, p in writes)
    assert crm.verify(later) == EXPECTED


def test_reset_then_seed_gives_the_same_counts(seeded):
    crm.reset(seeded)
    assert crm.verify(seeded) == {**EXPECTED, **dict.fromkeys(
        ("crm_organizations", "crm_contacts", "crm_leads", "crm_deals",
         "crm_deals_on_stage", "crm_deal_contacts", "crm_activities"), 0)}
    crm.seed(seeded)
    assert crm.verify(seeded) == EXPECTED


def test_reset_deletes_only_this_slices_records(seeded):
    api = seeded.api
    keep = {}
    for entity, body in (
        ("organizations", {"name": "Someone Else Ltd"}),
        ("contacts", {"first_name": "Other", "email": "other.person@else.example"}),
        ("leads", {"first_name": "Other", "email": "lead@else.example"}),
    ):
        keep[entity] = api.call("POST", f"/crm/{entity}", json=body)["id"]
    stage = next(iter(api.stages))
    org = keep["organizations"]
    keep["deals"] = api.call("POST", "/crm/deals", json={
        "name": "Not ours", "company_id": org, "status_id": stage, "amount": 1})["id"]
    crm.reset(seeded)
    for entity in ENTITIES:
        assert list(api.records[entity]) == [keep[entity]], entity
    deletes = [p for m, p, _ in api.writes() if m == "DELETE"]
    assert len(deletes) == 40 + N_CONTACTS + crm.N_LEADS + 120
    crm.reset(seeded)  # safe when nothing is left


def test_no_call_goes_to_a_mail_or_send_route_or_names_an_org(seeded):
    crm.reset(seeded)
    crm.seed(seeded)
    other_orgs = {"default", "northwind-demo"}
    for _, path, _, body, params in seeded.api.calls:
        assert path.startswith("/crm/"), path
        assert not re.search(r"mail|send|forms|whatsapp|sms|zoho|import|reset",
                             path, re.I), path
        text = repr((body, params))
        assert "organization_id" not in text and "org_id" not in text
        assert not any(o in text for o in other_orgs)
        assert ORG not in text


@pytest.mark.parametrize("slug", ["default", "northwind-demo"])
def test_refuses_kite_and_northwind(slug):
    ctx = make_ctx(slug=slug)
    for step in (crm.seed, crm.reset):
        with pytest.raises(RuntimeError):
            step(ctx)
    assert ctx.api.calls == []


def test_refuses_a_wrong_bound_tenant():
    ctx = make_ctx(bound=str(uuid.uuid4()))
    with pytest.raises(RuntimeError):
        crm.seed(ctx)
    assert ctx.api.calls == []


def test_verify_returns_integer_counts(seeded):
    assert all(isinstance(v, int) for v in crm.verify(seeded).values())
    for sql, params in seeded.conn.calls:
        if "crm_" in sql:
            assert "organization_id = %s" in sql
            assert ORG in params


def test_no_hard_coded_calendar_date_in_the_module():
    from pathlib import Path

    text = Path(crm.__file__).read_text(encoding="utf-8")
    assert not re.search(r"\b20\d\d-\d\d-\d\d\b", text)


# ── R8: the SQL of verify on a real Postgres ─────────────────────────────

from tests.unit._projects_clone import clone_url, module_clone  # noqa: E402

_TENANT_URL = clone_url("aroh_mfg_s3")
_s3_clone = module_clone("aroh_mfg_s3")
_r8 = pytest.mark.skipif(
    not _TENANT_URL, reason="TENANT_LADDER_DATABASE_URL unset — R8 requires a REAL Postgres.")


@_r8
def test_r8_verify_sql_on_a_real_schema():
    """The rows that the API would make, by SQL, then the counts of verify.

    No gateway runs here, so the seed itself does not. This proves the SQL of
    ``verify`` on the real schema and its tenant scope."""
    import psycopg

    from scripts.demo_seed.aroh_mfg import run

    dsn = re.sub(r"^postgresql\+\w+://", "postgresql://", _TENANT_URL)
    conn = psycopg.connect(dsn, autocommit=True)
    try:
        ctx = Ctx.open(env={}, today=ANCHOR, conn=conn, api=None)
        run.seed_foundation(ctx)
        ctx.bind()
        zero = crm.verify(ctx)
        assert set(zero) == set(EXPECTED)

        def one(sql, params):
            return conn.execute(sql, params).fetchone()[0]

        hero = world.deal("DL-2044")
        cust = world.customer(hero.customer)
        stage = one("INSERT INTO crm_deal_statuses (organization_id, name, type, position, "
                    "probability) VALUES (%s, 'PO awaited', 'ongoing', 60, 90) RETURNING id",
                    (ORG,))
        company = one("INSERT INTO crm_companies (organization_id, name) VALUES (%s, %s) "
                      "RETURNING id", (ORG, cust.name))
        contact = one("INSERT INTO crm_contacts (organization_id, first_name, email, "
                      "company_id) VALUES (%s, 'X', %s, %s) RETURNING id",
                      (ORG, cust.contacts[0].email.upper(), company))
        deal = one("INSERT INTO crm_deals (organization_id, name, company_id, status_id, "
                   "amount) VALUES (%s, %s, %s, %s, %s) RETURNING id",
                   (ORG, hero.title, company, stage, hero.value_inr))
        conn.execute("INSERT INTO crm_deal_contacts (organization_id, deal_id, contact_id) "
                     "VALUES (%s, %s, %s)", (ORG, deal, contact))
        conn.execute("INSERT INTO crm_activities (organization_id, type, deal_id, "
                     "created_by, meta) VALUES (%s, 'note', %s, %s, %s::jsonb)",
                     (ORG, deal, world.OWNER.email, f'{{"{crm.MARK}": "x"}}'))
        conn.execute("INSERT INTO crm_activities (organization_id, type, deal_id, "
                     "created_by) VALUES (%s, 'note', %s, %s)",
                     (ORG, deal, world.OWNER.email))
        lead_status = one("INSERT INTO crm_lead_statuses (organization_id, name, type, "
                          "position) VALUES (%s, 'New', 'open', 10) RETURNING id", (ORG,))
        conn.execute("INSERT INTO crm_leads (organization_id, lead_name, email, status_id) "
                     "VALUES (%s, 'L', %s, %s)", (ORG, crm.LEADS[0].email, lead_status))
        got = crm.verify(ctx)
        assert {k: got[k] - zero[k] for k in got} == {
            "crm_organizations": 1, "crm_contacts": 1, "crm_leads": 1,
            "crm_deal_stages": 1, "crm_deals": 1, "crm_deals_on_stage": 1,
            "crm_deal_contacts": 1, "crm_activities": 1,
        }
    finally:
        conn.close()
