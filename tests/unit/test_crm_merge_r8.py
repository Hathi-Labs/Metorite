"""R8 — duplicates and merge in the CRM (CRX rung 6b, task 6131).

Spec: ``project-docs/specs/crm_complete.md`` §12 6b. Code: ``routes/crm/merge.py``.

What this proves against a REAL Postgres, as the NON-privileged role of the phase-4
rehearsal, through the real ``/crm`` router, with two organizations:

1. Dark and the gates: the flag (404), the Recycle bin (404), a member (403), a Mirror
   CRM (409), a record of another org (404).
2. The list: the pairs that the matcher of an import calls the same, in pages.
3. A merge loses no row and doubles none, and Undo gives each row back as it was, on
   random CRMs, for leads, people and companies.
4. An Undo overwrites nothing that a person changed since, and it names what stayed.
5. The lists and the funnel count the pair once. The older first visit stays.
6. The bin, the erase and the link to Zoho follow the rules of a delete.
7. Two merges at once: one is done and one is refused.

Without the database every test here SKIPS, and the run reads green. A skip is not a
pass. The mutations that turn this file red are in the pull request.
"""

# ruff: noqa: F811 - the fixtures come in by import and are used as arguments
from __future__ import annotations

import asyncio
import itertools
import random
import uuid
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import get_settings
from gateway.routes.crm import import_plan as ip
from gateway.routes.crm import merge, recycle
from sqlalchemy import text

from tests.unit.test_crm_product_r8 import _admin, _call, _member, _scalar
from tests.unit.test_crm_recycle_r8 import (  # noqa: F401
    _bin,
    _crm,
    _delete,
    _flag,
    _id,
    _make,
    _ok,
    _row,
    _run,
    _snapshot,
    ns,
)
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

_ROOT = Path(__file__).resolve().parents[2]
DUP = "/crm/duplicates"
UNDO = "/crm/merges/{}/undo"
TABLE = {"leads": "crm_leads", "contacts": "crm_contacts", "organizations": "crm_companies"}
_EXTRA = ("crm_consents", "crm_form_submissions", "crm_forms", "crm_change_log",
          "crm_field_defs")


@pytest.fixture
def ms(ns, monkeypatch):
    monkeypatch.setattr(get_settings(), "crm_merge_orgs", "*", raising=False)

    def wipe() -> None:
        for table in _EXTRA:
            _run(ns, f"DELETE FROM {table} WHERE organization_id IN (CAST(:a AS uuid), "
                     "CAST(:b AS uuid))", a=ns.org_a, b=ns.org_b)

    wipe()
    yield ns
    wipe()


async def _pairs(p: Any, org: str, slug: str, page: int = 1) -> dict[str, Any]:
    return await _ok(p, _admin(org), "GET", f"{DUP}/{slug}?page={page}")


async def _compare(p: Any, org: str, slug: str, keep: str, other: str) -> dict[str, Any]:
    return await _ok(p, _admin(org), "GET", f"{DUP}/{slug}/compare?keep={keep}&other={other}")


async def _merge(p: Any, org: str, slug: str, keep: str, other: str, *picks: str) -> dict:
    seen = (await _compare(p, org, slug, keep, other))["seen"]
    r = await _call(p, _admin(org), "POST", f"/crm/{slug}/{keep}/merge",
                    {"other": other, "picks": list(picks), "seen": seen})
    assert r.status_code == 200, r.text
    return r.json()


async def _undo(p: Any, org: str, change: str) -> Any:
    return await _call(p, _admin(org), "POST", UNDO.format(change))


def _summary(p: Any, org: str) -> str:
    return str(_scalar(p, "SELECT summary FROM crm_change_log WHERE organization_id = "
                          "CAST(:o AS uuid) AND undoes_id IS NOT NULL", o=org))


# ── 1. The gates ────────────────────────────────────────────────────────────


@pytest.mark.parametrize("off", ["crm_merge_orgs", "crm_recycle_bin_orgs"])
async def test_r8_dark_is_404(ms, app_engine, monkeypatch, off) -> None:
    """Mutations: no flag on a route; the flag does not ask for the bin."""
    o = ms.org_a
    a, b = _make(ms, o, "crm_leads"), _make(ms, o, "crm_leads")
    monkeypatch.setattr(get_settings(), off, ms.org_b, raising=False)
    for user in (_admin(o), _member(o)):
        for method, path, body in (
                ("GET", f"{DUP}/leads", None),
                ("GET", f"{DUP}/leads/compare?keep={a}&other={b}", None),
                ("POST", f"/crm/leads/{a}/merge", {"other": b, "seen": ["1", "2"]})):
            assert (await _call(ms, user, method, path, body)).status_code == 404
    assert "merge" not in await _ok(ms, _admin(o), "GET", "/crm/mode")
    if off == "crm_merge_orgs":
        assert (await _ok(ms, _admin(ms.org_b), "GET", "/crm/mode"))["merge"] is True


async def test_r8_only_an_admin_of_a_native_crm(ms, app_engine) -> None:
    """Mutations: no admin gate; no Mirror check on one of the three."""
    o = ms.org_a
    a, b = (_make(ms, o, "crm_leads", email="a@x.test") for _ in range(2))
    calls = (("GET", f"{DUP}/leads", None),
             ("GET", f"{DUP}/leads/compare?keep={a}&other={b}", None),
             ("POST", f"/crm/leads/{a}/merge", {"other": b, "seen": ["1", "2"]}))
    for call in calls:
        assert (await _call(ms, _member(o), *call)).status_code == 403
    for slug in ("deals", "views"):
        assert (await _call(ms, _admin(o), "GET", f"{DUP}/{slug}")).status_code == 422
    _run(ms, "UPDATE crm_settings SET mode = 'mirror' WHERE organization_id = "
             "CAST(:o AS uuid)", o=o)
    for call in calls:
        r = await _call(ms, _admin(o), *call)
        assert r.status_code == 409 and r.json()["detail"]["code"] == "mirror_mode_merge"
    assert "merge" not in await _ok(ms, _admin(o), "GET", "/crm/mode")


async def test_r8_another_org_is_404(ms, app_engine) -> None:
    """Mutation: a read past the row level security."""
    a, b = ms.org_a, ms.org_b
    mine = [_make(ms, a, "crm_leads", email="x@x.test") for _ in range(2)]
    theirs = _make(ms, b, "crm_leads", email="x@x.test")
    assert (await _pairs(ms, a, "leads"))["total"] == 1
    assert (await _pairs(ms, b, "leads"))["total"] == 0
    for keep, other in ((mine[0], theirs), (theirs, mine[0])):
        for method, path, body in (
                ("GET", f"{DUP}/leads/compare?keep={keep}&other={other}", None),
                ("POST", f"/crm/leads/{keep}/merge", {"other": other, "seen": ["1", "2"]})):
            r = await _call(ms, _admin(a), method, path, body)
            assert r.status_code == 404, r.text
    done = await _merge(ms, a, "leads", *mine)
    assert (await _undo(ms, b, done["change_id"])).status_code == 404
    assert _row(ms, "crm_leads", theirs) is not None


# ── 2. The list ─────────────────────────────────────────────────────────────


async def test_r8_the_list_is_the_matcher_of_the_import(ms, app_engine) -> None:
    """Mutations: a key left out of the SQL; one way only; a converted lead."""
    o = ms.org_a

    def lead(name: str, **v: Any) -> str:
        return _make(ms, o, "crm_leads", lead_name=name, **v)

    lead("Asha", email="Asha@x.test ")
    lead("A. Rao", email="asha@X.test")
    # An office: one phone, two people. Then the same person by that phone.
    lead("Ravi", phone="+91 98450 12345", email="r@x.test")
    lead("Meena", phone="9845012345", email="m@x.test", organization_name="Acme")
    lead("Meena", mobile="098450-12345")
    # A name alone, and the older one has an email.
    lead("Kiran Shah", organization_name="Acme", email="k@x.test")
    lead("kiran  shah", organization_name="ACME")
    lead("Kiran Shah", organization_name="Other")
    # A converted lead is not here.
    lead("Asha", email="asha@x.test", converted_at="2026-10-01T00:00:00+00:00")
    got = await _pairs(ms, o, "leads")
    said = {(r["a"]["title"], r["b"]["title"], r["why"]) for r in got["rows"]}
    assert said == {("Asha", "A. Rao", "Same email"), ("Meena", "Meena", "Same phone"),
                    ("Kiran Shah", "kiran  shah", "Same name")}
    assert got["total"] == 3 and got["capped"] is False
    assert got["rows"][0]["why"] == "Same email"

    co = _make(ms, o, "crm_companies", name="Acme Ltd", website="https://www.acme.test/about")
    _make(ms, o, "crm_companies", name="Acme India", website="acme.test")
    _make(ms, o, "crm_companies", name="acme  ltd")
    _make(ms, o, "crm_companies", name="Other", website="https://linkedin.com/company/x")
    _make(ms, o, "crm_companies", name="Third", website="https://linkedin.com/company/x")
    rows = (await _pairs(ms, o, "organizations"))["rows"]
    assert {(r["a"]["title"], r["b"]["title"], r["why"]) for r in rows} == {
        ("Acme Ltd", "Acme India", "Same web address"), ("Acme Ltd", "acme  ltd", "Same name")}

    _make(ms, o, "crm_contacts", first_name="Ravi", last_name="K", company_id=co)
    _make(ms, o, "crm_contacts", first_name="Ravi K", company_id=co)
    _make(ms, o, "crm_contacts", first_name="Ravi K")
    rows = (await _pairs(ms, o, "contacts"))["rows"]
    assert [(r["a"]["company"], r["b"]["company"], r["why"]) for r in rows] == [
        ("Acme Ltd", "Acme Ltd", "Same name")]


async def test_r8_the_list_has_pages_and_bounds(ms, app_engine, monkeypatch) -> None:
    """Mutations: no page; a key of an office makes 1,275 pairs."""
    o = ms.org_a
    for n in range(30):
        for _ in range(2):
            _make(ms, o, "crm_leads", email=f"p{n}@x.test")
    for _ in range(merge.MAX_GROUP + 1):
        _make(ms, o, "crm_leads", lead_name="Desk", email="info@x.test")
    first, second = await _pairs(ms, o, "leads"), await _pairs(ms, o, "leads", 2)
    assert (first["total"], len(first["rows"]), len(second["rows"])) == (30, 25, 5)
    seen = [r["a"]["id"] for r in first["rows"] + second["rows"]]
    assert len(set(seen)) == 30
    monkeypatch.setattr(merge, "MAX_RECORDS", 10)
    capped = await _pairs(ms, o, "leads")
    # Whole groups: the bound cuts no pair in two.
    assert capped["capped"] is True and capped["total"] == 5


async def test_r8_no_place_for_what_cannot_match(ms, app_engine, monkeypatch) -> None:
    """P2. Mutations: a phone or a name that the matcher refuses takes a place of the
    bound, and the pairs are not in the list."""
    o = ms.org_a
    for n in range(8):
        # One phone of an office with two emails, and one name with two emails.
        for k in "ab":
            _make(ms, o, "crm_leads", lead_name=f"O{n}{k}", phone=f"98450 1000{n}",
                  email=f"o{n}{k}@x.test")
            _make(ms, o, "crm_leads", lead_name=f"Same{n}", email=f"s{n}{k}@x.test")
        # The same phone, with no email and one more name.
        _make(ms, o, "crm_leads", lead_name=f"O{n}c", phone=f"98450 1000{n}")
    for k in range(2):
        _make(ms, o, "crm_leads", lead_name="Zed", phone="98450 99999")
        _make(ms, o, "crm_leads", lead_name="zed", organization_name="Z")
        _make(ms, o, "crm_leads", lead_name=f"P{k}", first_name="Pia", last_name="Q",
              mobile="98450 77777")
    ids = _run(ms, merge._groups_sql("leads"))
    assert len(ids) == 6
    monkeypatch.setattr(merge, "MAX_RECORDS", 6)
    got = await _pairs(ms, o, "leads")
    assert got["total"] == 3 and got["capped"] is False


def test_the_matcher_is_the_one_of_the_import() -> None:
    """A pair that the matcher calls the same only one way round is in the list."""
    a = ip.Known("leads", "1", "Asha", email="a@x.test")
    b = ip.Known("leads", "2", "Asha")
    assert merge.pairs("leads", [a, b]) == merge.pairs("leads", [a, b, ip.Known(
        "leads", "3", "Other")]) == [("1", "2", "name")]
    assert merge.pairs("leads", [b, a]) == [("2", "1", "name")]


# ── 3. The same rows, and back ──────────────────────────────────────────────


def _submission(p: Any, org: str, kind: str, record: str) -> None:
    sub = str(uuid.uuid4())
    with p.admin_engine.begin() as c:
        form = str(c.execute(text(
            "INSERT INTO crm_forms (organization_id, name, owner_rule, thank_you, created_by) "
            "VALUES (CAST(:o AS uuid), 'F', '{\"kind\": \"member\"}', '{\"kind\": \"message\"}', "
            "'a@x.test') RETURNING id"), {"o": org}).scalar())
        c.execute(text("INSERT INTO crm_form_submissions (id, organization_id, form_id, outcome, "
                       "record_kind, record_id) VALUES (CAST(:s AS uuid), CAST(:o AS uuid), "
                       "CAST(:f AS uuid), 'created', :k, CAST(:r AS uuid))"),
                  {"f": form, "s": sub, "o": org, "k": kind, "r": record})
        c.execute(text("INSERT INTO crm_consents (organization_id, form_id, submission_id, "
                       "purpose, wording_version, wording_text, record_kind, record_id) VALUES "
                       "(CAST(:o AS uuid), CAST(:f AS uuid), CAST(:s AS uuid), "
                       "'enquiry_notice', 'v1', 'x', :k, CAST(:r AS uuid))"),
                  {"f": form, "s": sub, "o": org, "k": kind, "r": record})


def _whole(p: Any, org: str) -> dict[str, list[Any]]:
    """Each row of one org, but the time of the last write of a record."""
    out = _snapshot(p, org)
    for table in ("crm_form_submissions", "crm_consents"):
        out[table] = sorted(str(r[0]) for r in _run(
            p, f"SELECT to_jsonb(t) FROM {table} t WHERE organization_id = CAST(:o AS uuid)",
            o=org))
    return {t: [r for r in rows] if t not in TABLE.values() else sorted(
        str({k: v for k, v in __import__("json").loads(r).items() if k != "updated_at"})
        for r in rows) for t, rows in out.items()}


def _count(p: Any, org: str) -> dict[str, int]:
    return {t: len(rows) for t, rows in _whole(p, org).items()}


@pytest.mark.parametrize("seed", [1, 2, 3, 4])
@pytest.mark.parametrize("slug", ["leads", "contacts", "organizations"])
async def test_r8_a_merge_loses_no_row_and_undo_gives_each_back(ms, app_engine, slug, seed) -> None:
    """Mutations: a table out of `MOVES`; the delete before the moves; no `_move_back`."""
    o, rng = ms.org_a, random.Random(seed)
    ids = _crm(ms, o, rng)
    ids["contacts"] += [_make(ms, o, "crm_contacts", first_name=f"Q{n}") for n in range(2)]
    _run(ms, "UPDATE crm_leads SET converted_deal_id = NULL, converted_at = NULL")
    for kind, name in (("lead", "leads"), ("contact", "contacts")):
        for record in ids[name]:
            _submission(ms, o, kind, record)
    other_org = _crm(ms, ms.org_b, rng)
    kept, gone = rng.sample(ids[slug], 2)
    for n in range(3):
        _make(ms, o, "crm_activities", **{merge.MOVES[slug][0][1]: gone}, subject=f"N{n}")
    before, theirs = _whole(ms, o), _whole(ms, ms.org_b)
    done = await _merge(ms, o, slug, kept, gone)
    counts, was = _count(ms, o), {t: len(r) for t, r in before.items()}
    for table in was:
        if table == TABLE[slug]:
            assert counts[table] == was[table] - 1
        elif table == "crm_deal_contacts":
            assert counts[table] <= was[table]
        else:
            assert counts[table] == was[table], table
    for table, column in merge.MOVES[slug]:
        assert not _scalar(ms, f"SELECT count(*) FROM {table} WHERE {column} = "
                               "CAST(:g AS uuid)", g=gone)
    if slug in ("leads", "contacts"):
        assert not _scalar(ms, "SELECT count(*) FROM crm_form_submissions WHERE record_id = "
                               "CAST(:g AS uuid)", g=gone)
    assert _row(ms, TABLE[slug], gone) is None
    r = await _undo(ms, o, done["change_id"])
    assert r.status_code == 200, r.text
    after = _whole(ms, o)
    for table in before:
        assert after[table] == before[table], table
    assert _whole(ms, ms.org_b) == theirs and other_org and _bin(ms, o) == 0
    again = await _undo(ms, o, done["change_id"])
    assert again.status_code == 409 and again.json()["detail"]["code"] == "already_undone"


async def test_r8_a_person_on_the_same_deal_is_one_person(ms, app_engine) -> None:
    """Mutations: no NOT EXISTS in the move; the main contact is lost or doubled."""
    o = ms.org_a
    kept, gone = _make(ms, o, "crm_contacts"), _make(ms, o, "crm_contacts")
    both, one = _make(ms, o, "crm_deals"), _make(ms, o, "crm_deals")
    _make(ms, o, "crm_deal_contacts", deal_id=both, contact_id=kept, role="User")
    _make(ms, o, "crm_deal_contacts", deal_id=both, contact_id=gone, role="Buyer",
          is_primary=True)
    _make(ms, o, "crm_deal_contacts", deal_id=one, contact_id=gone, is_primary=True)
    before = _whole(ms, o)
    done = await _merge(ms, o, "contacts", kept, gone)
    rows = _run(ms, "SELECT deal_id::text, contact_id::text, role, is_primary "
                    "FROM crm_deal_contacts")
    assert {tuple(r) for r in rows} == {(both, kept, "User", True), (one, kept, None, True)}
    assert (await _undo(ms, o, done["change_id"])).status_code == 200
    assert _whole(ms, o) == before


# ── 4. An Undo overwrites nothing ───────────────────────────────────────────


async def test_r8_undo_keeps_what_a_person_changed_since(ms, app_engine) -> None:
    """Mutations: no check of the value; no check of the record that a row names; the
    summary does not name what stayed."""
    o = ms.org_a
    kept = _make(ms, o, "crm_companies", name="Acme", phone="1", industry="Old",
                 custom={"tier": "A"})
    gone = _make(ms, o, "crm_companies", name="Acme Ltd", phone="2", industry="New",
                 custom={"old_key": "x"}, address={"city": "Pune"})
    third = _make(ms, o, "crm_companies", name="Third")
    stays, back = (_make(ms, o, "crm_deals", company_id=gone) for _ in range(2))
    done = await _merge(ms, o, "organizations", kept, gone, "name", "phone", "industry")
    now = _row(ms, "crm_companies", kept)
    assert (now["name"], now["phone"], now["industry"]) == ("Acme Ltd", "2", "New")
    # A value with no row on the screen is filled, and nothing is overwritten.
    assert now["custom"] == {"tier": "A", "old_key": "x"} and now["address"] == {"city": "Pune"}
    assert done["moved"] == 2
    _run(ms, "UPDATE crm_companies SET phone = '3' WHERE id = CAST(:i AS uuid)", i=kept)
    _run(ms, "UPDATE crm_deals SET company_id = CAST(:t AS uuid) WHERE id = CAST(:i AS uuid)",
         t=third, i=stays)
    assert (await _undo(ms, o, done["change_id"])).status_code == 200
    now = _row(ms, "crm_companies", kept)
    assert (now["name"], now["phone"], now["industry"]) == ("Acme", "3", "Old")
    assert now["custom"] == {"tier": "A"} and now["address"] is None
    assert _row(ms, "crm_deals", stays)["company_id"] == third
    assert _row(ms, "crm_deals", back)["company_id"] == gone
    said = _summary(ms, o)
    assert "1 row went back" in said and "1 stayed because they changed since" in said
    assert "Phone" in said and "Industry" not in said


async def test_r8_undo_needs_the_kept_record_and_the_bin(ms, app_engine) -> None:
    """Mutations: no check of the kept record; the Undo of an erased record passes."""
    o = ms.org_a

    async def two() -> tuple[str, str, dict]:
        a, b = _make(ms, o, "crm_leads"), _make(ms, o, "crm_leads", lead_name="Bina")
        _make(ms, o, "crm_activities", lead_id=b)
        return a, b, await _merge(ms, o, "leads", a, b)

    a, b, done = await two()
    entry = await _delete(ms, o, "leads", a)
    r = await _undo(ms, o, done["change_id"])
    assert r.status_code == 409 and r.json()["detail"]["code"] == "kept_gone"
    await _ok(ms, _admin(o), "POST", f"/crm/recycle/{entry}/restore")
    assert (await _undo(ms, o, done["change_id"])).status_code == 200
    assert _scalar(ms, "SELECT count(*) FROM crm_activities WHERE lead_id = "
                       "CAST(:b AS uuid)", b=b) == 1

    a, b, done = await two()
    entry = str(_scalar(ms, "SELECT id FROM crm_deleted_records WHERE merged IS NOT NULL"))
    row = (await _ok(ms, _admin(o), "GET", "/crm/recycle"))["rows"][0]
    assert row["merge_id"] == done["change_id"]
    r = await _call(ms, _admin(o), "POST", f"/crm/recycle/{entry}/restore")
    assert r.status_code == 409 and r.json()["detail"]["code"] == "merged"
    await _ok(ms, _admin(o), "DELETE", f"/crm/recycle/{entry}", 204)
    r = await _undo(ms, o, done["change_id"])
    assert r.status_code == 409 and r.json()["detail"]["code"] == "too_old"


async def test_r8_an_erase_of_the_kept_record_takes_its_old_values(ms, app_engine) -> None:
    """A request to erase a person. Mutation: no UPDATE in `recycle.erase_record`."""
    o = ms.org_a
    a = _make(ms, o, "crm_leads", email="secret@x.test")
    b = _make(ms, o, "crm_leads", email="b@x.test")
    await _merge(ms, o, "leads", a, b, "email")
    entry = await _delete(ms, o, "leads", a)
    held = ("SELECT count(*) FROM crm_deleted_records t "
            "WHERE strpos(to_jsonb(t)::text, 'secret@') > 0")
    assert _scalar(ms, held) == 1
    await _ok(ms, _admin(o), "DELETE", f"/crm/recycle/{entry}", 204)
    assert _scalar(ms, held) == 0 and _bin(ms, o) == 1


def _tier(p: Any, org: str) -> None:
    _run(p, "INSERT INTO crm_field_defs (organization_id, entity, key, label, type, source) "
            "VALUES (CAST(:o AS uuid), 'lead', 'tier', 'Tier', 'text', 'manual')", o=org)


def _chain(p: Any, org: str, count: int) -> tuple[str, list[str]]:
    """The record that stays, and *count* to merge into it. Each has an older first
    visit, a later visit and later work than the one before it."""
    def lead(name: str, day: int) -> str:
        touch = {"tag": f"{name}-{{}}", "at": "2026-10-{:02d}T00:00:00+00:00"}
        return _make(
            p, org, "crm_leads", lead_name=name, phone=f"{name}-phone",
            custom={"tier": f"{name}-tier"},
            first_touch={"tag": f"{name}-first", "at": touch["at"].format(10 - day)},
            latest_touch={"tag": f"{name}-last", "at": touch["at"].format(10 + day)},
            last_activity_at=touch["at"].format(10 + day))

    return lead("kept", 0), [lead(f"gone{n}", n + 1) for n in range(count)]


def _mine(p: Any, record: str) -> dict[str, Any]:
    row = _row(p, "crm_leads", record)
    return {k: row[k] for k in ("phone", "custom", "first_touch", "latest_touch",
                                "last_activity_at")}


_ORDERS = [list(p) for n in (2, 3) for p in itertools.permutations(range(n))]


@pytest.mark.parametrize("order", _ORDERS)
async def test_r8_each_undo_order_of_merges_into_one_record(ms, app_engine, order) -> None:
    """P1-2. Mutation: an Undo that tells the later merges nothing."""
    o = ms.org_a
    _tier(ms, o)
    kept, gone = _chain(ms, o, len(order))
    before = _whole(ms, o)
    changes = [(await _merge(ms, o, "leads", kept, g, "phone", "custom.tier"))["change_id"]
               for g in gone]
    top = _mine(ms, kept)
    assert top["phone"] == f"gone{len(gone) - 1}-phone"
    assert top["custom"] == {"tier": f"gone{len(gone) - 1}-tier"}
    left = list(range(len(order)))
    for n in order:
        assert (await _undo(ms, o, changes[n])).status_code == 200
        left.remove(n)
        # The last merge that still holds decides, and no record that is out again.
        name = f"gone{left[-1]}" if left else "kept"
        now = _mine(ms, kept)
        assert (now["phone"], now["custom"]["tier"]) == (f"{name}-phone", f"{name}-tier")
        assert (now["first_touch"]["tag"], now["latest_touch"]["tag"]) == (
            f"{name}-first", f"{name}-last")
    assert _whole(ms, o) == before


@pytest.mark.parametrize("count,erased,order", [
    (n, e, list(p)) for n in (2, 3) for e in range(n)
    for p in itertools.permutations([x for x in range(n) if x != e])])
async def test_r8_an_erase_between_the_merges(ms, app_engine, count, erased, order) -> None:
    """P1-2. No value of the erased record comes back, and no merge row keeps one.
    The last merge stays as it is: its values are the ones of the kept record now."""
    o = ms.org_a
    _tier(ms, o)
    kept, gone = _chain(ms, o, count)
    start = _mine(ms, kept)
    changes = [(await _merge(ms, o, "leads", kept, g, "phone", "custom.tier"))["change_id"]
               for g in gone]
    entry = _scalar(ms, "SELECT id FROM crm_deleted_records WHERE record_id = "
                        "CAST(:r AS uuid)", r=gone[erased])
    await _ok(ms, _admin(o), "DELETE", f"/crm/recycle/{entry}", 204)
    held = ("SELECT count(*) FROM crm_deleted_records t "
            "WHERE strpos(to_jsonb(t)::text, :name) > 0")
    assert _scalar(ms, held, name=f"gone{erased}-") == 0
    for n in order:
        r = await _undo(ms, o, changes[n])
        assert r.status_code == 200, r.text
        if erased < count - 1:
            assert f"gone{erased}-" not in str(_mine(ms, kept))
    if erased < count - 1:
        assert _mine(ms, kept) == start
    else:
        assert _mine(ms, kept)["phone"] == f"gone{erased}-phone"


async def test_r8_a_value_that_comes_round_again(ms, app_engine) -> None:
    """The third merge writes the value of the first. Mutation: the Undo looks at the
    value only, and not at the later merges."""
    o = ms.org_a
    kept = _make(ms, o, "crm_leads", phone="0")
    changes = []
    for phone in ("1", "2", "1"):
        other = _make(ms, o, "crm_leads", phone=phone)
        changes.append((await _merge(ms, o, "leads", kept, other, "phone"))["change_id"])
    for n, want in ((0, "1"), (2, "2"), (1, "0")):
        assert (await _undo(ms, o, changes[n])).status_code == 200
        assert _row(ms, "crm_leads", kept)["phone"] == want


async def test_r8_only_the_next_merge_hears_of_an_undo(ms, app_engine) -> None:
    """A person puts the value of the first merge back after the second. The third one
    found the value of that person. Mutation: no `break` in `pass_on`."""
    o = ms.org_a
    kept = _make(ms, o, "crm_leads", phone="0")
    changes = []
    for phone in ("1", "2", "3"):
        if phone == "3":
            _run(ms, "UPDATE crm_leads SET phone = '1' WHERE id = CAST(:k AS uuid)", k=kept)
        other = _make(ms, o, "crm_leads", phone=phone)
        changes.append((await _merge(ms, o, "leads", kept, other, "phone"))["change_id"])
    for n in (0, 1, 2):
        assert (await _undo(ms, o, changes[n])).status_code == 200
    assert _row(ms, "crm_leads", kept)["phone"] == "1"


async def test_r8_a_person_between_two_merges_wins(ms, app_engine) -> None:
    """Mutation: `pass_on` with no look at the value that the later merge found."""
    o = ms.org_a
    kept = _make(ms, o, "crm_leads", phone="0")
    one = await _merge(ms, o, "leads", kept, _make(ms, o, "crm_leads", phone="1"), "phone")
    _run(ms, "UPDATE crm_leads SET phone = 'mine' WHERE id = CAST(:k AS uuid)", k=kept)
    two = await _merge(ms, o, "leads", kept, _make(ms, o, "crm_leads", phone="2"), "phone")
    for done in (one, two):
        assert (await _undo(ms, o, done["change_id"])).status_code == 200
    assert _row(ms, "crm_leads", kept)["phone"] == "mine"


async def test_r8_a_kept_record_too_large_for_the_bin_leaves_no_value(
        ms, app_engine, monkeypatch) -> None:
    """P3. Its delete is for good. Mutation: `recycle.keep` clears no merge."""
    o = ms.org_a
    a, b = (_make(ms, o, "crm_leads", email=f"{n}@x.test") for n in ("secret", "b"))
    await _merge(ms, o, "leads", a, b, "email")
    monkeypatch.setattr(recycle, "MAX_RECORD", 10)
    await _ok(ms, _admin(o), "DELETE", f"/crm/leads/{a}")
    assert _scalar(ms, "SELECT count(*) FROM crm_deleted_records t "
                       "WHERE strpos(to_jsonb(t)::text, 'secret@') > 0") == 0


# ── 4b. A record in the bin that names a merged one ─────────────────────────


@pytest.mark.parametrize("hops", [1, 2])
async def test_r8_a_restore_names_the_record_that_stayed(ms, app_engine, hops) -> None:
    """P2. The company, the lead, the contact and the timeline of a deal in the bin.
    Mutations: a restore that does not ask for the merge; an Undo that leaves it."""
    o = ms.org_a
    cos = [_make(ms, o, "crm_companies", name=f"Co{n}") for n in range(hops + 1)]
    people = [_make(ms, o, "crm_contacts", first_name=f"P{n}") for n in range(hops + 1)]
    leads = [_make(ms, o, "crm_leads", lead_name=f"L{n}") for n in range(hops + 1)]
    deal = _make(ms, o, "crm_deals", company_id=cos[0], lead_id=leads[0])
    _run(ms, "INSERT INTO crm_deal_contacts (organization_id, deal_id, contact_id, is_primary) "
             "VALUES (CAST(:o AS uuid), CAST(:d AS uuid), CAST(:c AS uuid), true)",
         o=o, d=deal, c=people[0])
    note = _make(ms, o, "crm_activities", deal_id=deal, contact_id=people[0], company_id=cos[0])
    entry = await _delete(ms, o, "deals", deal)
    changes = []
    for slug, ids in (("organizations", cos), ("contacts", people), ("leads", leads)):
        for a, b in zip(ids[1:], ids, strict=False):
            changes.append((await _merge(ms, o, slug, a, b))["change_id"])

    def named() -> tuple[Any, ...]:
        d, a = _row(ms, "crm_deals", deal), _row(ms, "crm_activities", note)
        pairs = _run(ms, "SELECT contact_id, is_primary FROM crm_deal_contacts "
                         "WHERE deal_id = CAST(:d AS uuid)", d=deal)
        return (d["company_id"], d["lead_id"], a["contact_id"], a["company_id"],
                [(str(c), p) for c, p in pairs])

    await _ok(ms, _admin(o), "POST", f"/crm/recycle/{entry}/restore")
    assert named() == (cos[-1], leads[-1], people[-1], cos[-1], [(people[-1], True)])
    for change in reversed(changes):
        r = await _undo(ms, o, change)
        assert r.status_code == 200, r.text
    assert named() == (cos[0], leads[0], people[0], cos[0], [(people[0], True)])


async def test_r8_a_restore_of_a_deal_with_both_people(ms, app_engine) -> None:
    """The deal had the two. Mutation: the Undo takes the row of the kept person."""
    o = ms.org_a
    kept, gone = (_make(ms, o, "crm_contacts", first_name=n) for n in ("K", "G"))
    deal = _make(ms, o, "crm_deals")
    for c in (kept, gone):
        _run(ms, "INSERT INTO crm_deal_contacts (organization_id, deal_id, contact_id) VALUES "
                 "(CAST(:o AS uuid), CAST(:d AS uuid), CAST(:c AS uuid))", o=o, d=deal, c=c)
    entry = await _delete(ms, o, "deals", deal)
    done = await _merge(ms, o, "contacts", kept, gone)
    await _ok(ms, _admin(o), "POST", f"/crm/recycle/{entry}/restore")

    def there() -> set[str]:
        return {str(c) for c, in _run(ms, "SELECT contact_id FROM crm_deal_contacts "
                                          "WHERE deal_id = CAST(:d AS uuid)", d=deal)}

    assert there() == {kept}
    assert (await _undo(ms, o, done["change_id"])).status_code == 200
    assert there() == {kept, gone}


# ── 5. Once in each count ───────────────────────────────────────────────────


async def test_r8_the_pair_counts_once(ms, app_engine, monkeypatch) -> None:
    """The list, and the two logs of a lead. Mutation: the stage log moves to the kept
    record, so its history has two births."""
    o = ms.org_a
    new = _id(ms, o, "crm_lead_statuses", "New")
    leads = [_make(ms, o, "crm_leads", lead_name="Asha") for _ in range(2)]
    for lead in leads:
        _run(ms, "INSERT INTO crm_status_changes (organization_id, entity_type, entity_id, "
                 "to_status, changed_by, event, to_status_id, to_kind, origin) VALUES "
                 "(CAST(:o AS uuid), 'lead', CAST(:l AS uuid), 'New', 'x', 'entered', "
                 "CAST(:s AS uuid), 'open', 'live')", o=o, l=lead, s=new)
    await _merge(ms, o, "leads", *leads)
    assert (await _ok(ms, _admin(o), "GET", "/crm/leads"))["total"] == 1
    live = ("SELECT count(*) FROM crm_status_changes m JOIN crm_leads l ON l.id = m.entity_id")
    assert _scalar(ms, live) == 1


@pytest.mark.parametrize("mine,theirs,first,latest", [
    ("2026-10-02", "2026-10-01", "theirs", "mine"),
    ("2026-10-01", "2026-10-02", "mine", "theirs"),
    (None, "2026-10-01", "theirs", "theirs"), ("2026-10-01", None, "mine", "mine"),
])
async def test_r8_the_older_first_visit_stays(
        ms, app_engine, mine, theirs, first, latest) -> None:
    """Mutations: the newer first visit wins; the first visit is overwritten always."""
    o = ms.org_a

    def visit(tag: str, day: str | None) -> dict[str, Any]:
        t = {"tag": tag, "at": f"{day}T00:00:00+00:00"}
        return {"first_touch": t, "latest_touch": t} if day else {}

    a = _make(ms, o, "crm_leads", **visit("mine", mine))
    b = _make(ms, o, "crm_leads", **visit("theirs", theirs))
    before = _whole(ms, o)
    done = await _merge(ms, o, "leads", a, b)
    now = _row(ms, "crm_leads", a)
    assert (now["first_touch"]["tag"], now["latest_touch"]["tag"]) == (first, latest)
    assert (await _undo(ms, o, done["change_id"])).status_code == 200
    assert _whole(ms, o) == before


# ── 6. The values, and the refusals ─────────────────────────────────────────


async def test_r8_the_compare_and_the_picks(ms, app_engine) -> None:
    """Mutations: a pick of a field that is not offered; the name of a lead stays old."""
    o = ms.org_a
    a = _make(ms, o, "crm_leads", lead_name="Asha Rao", first_name="Asha", last_name="Rao",
              email="a@x.test", annual_revenue="100.50")
    b = _make(ms, o, "crm_leads", lead_name="Bina", first_name="Bina", email="b@x.test",
              zoho_id="Z9", status_id=_id(ms, o, "crm_lead_statuses", "New"))
    _make(ms, o, "crm_activities", lead_id=b)
    _make(ms, o, "crm_deals", lead_id=b)
    _submission(ms, o, "lead", b)
    got = await _compare(ms, o, "leads", a, b)
    fields = {f["key"]: (f["keep"], f["other"]) for f in got["fields"]}
    assert fields["first_name"] == ("Asha", "Bina") and fields["annual_revenue"] == ("100.5", "")
    assert "status_id" not in fields and "phone" not in fields
    assert got["moves"] == ["1 timeline entry", "1 deal", "1 form entry", "1 consent"]
    assert any("Zoho" in n for n in got["notes"]) and any("two email" in n for n in got["notes"])
    for picks in (["status_id"], ["zoho_id"], ["custom.no"]):
        r = await _call(ms, _admin(o), "POST", f"/crm/leads/{a}/merge",
                        {"other": b, "picks": picks, "seen": got["seen"]})
        assert r.status_code == 422, r.text
    done = await _merge(ms, o, "leads", a, b, "first_name", "last_name")
    assert done["title"] == "Bina" == _row(ms, "crm_leads", a)["lead_name"]
    # The rule of a delete: Zoho hears of it, and the Undo takes that back.
    sent = "SELECT count(*) FROM crm_zoho_tombstones WHERE zoho_id = 'Z9'"
    assert _scalar(ms, sent) == 1
    assert (await _undo(ms, o, done["change_id"])).status_code == 200
    assert _scalar(ms, sent) == 0 and _row(ms, "crm_leads", b)["zoho_id"] == "Z9"
    assert _row(ms, "crm_leads", a)["lead_name"] == "Asha Rao"


async def test_r8_a_merge_is_refused(ms, app_engine, monkeypatch) -> None:
    """Mutations: no check of the state on the screen; a converted lead merges; no
    bound of the size; a record that is too large for the bin is lost."""
    o = ms.org_a
    a, b = _make(ms, o, "crm_leads"), _make(ms, o, "crm_leads")
    seen = (await _compare(ms, o, "leads", a, b))["seen"]

    async def refused(status: int, keep: str = a, other: str = b, **more: Any) -> Any:
        r = await _call(ms, _admin(o), "POST", f"/crm/leads/{keep}/merge",
                        {"other": other, "seen": seen, **more})
        assert r.status_code == status, r.text
        assert _row(ms, "crm_leads", a) and _row(ms, "crm_leads", b) and _bin(ms, o) == 0

    # Each spelling of one id. Mutation: a compare of the text that came in.
    for same in (a.upper(), a.replace("-", ""), f"{{{a}}}", f"urn:uuid:{a}"):
        await refused(422, a, same)
        await refused(422, same, a)
    await refused(404, a, str(uuid.uuid4()))
    await refused(404, a, "x")
    await refused(409, seen=["2020-01-01T00:00:00+00:00", seen[1]])
    await refused(422, organization_id=ms.org_b)
    _make(ms, o, "crm_activities", lead_id=b)
    monkeypatch.setattr(merge, "MAX_MOVES", 0)
    await refused(409)
    monkeypatch.undo()
    for flag in ("crm_merge_orgs", "crm_recycle_bin_orgs"):
        monkeypatch.setattr(get_settings(), flag, "*", raising=False)
    from tests.unit._crm_fakes import crm_switch_on

    crm_switch_on(monkeypatch, "*")
    monkeypatch.setattr(recycle, "MAX_RECORD", 10)
    await refused(409)
    assert _scalar(ms, "SELECT count(*) FROM crm_activities WHERE lead_id = "
                       "CAST(:b AS uuid)", b=b) == 1
    monkeypatch.setattr(recycle, "MAX_RECORD", 1_000_000)
    _run(ms, "UPDATE crm_leads SET converted_at = now() WHERE id = CAST(:b AS uuid)", b=b)
    await refused(409)
    assert "converted" in (await _compare(ms, o, "leads", a, b))["refusal"]


async def test_r8_two_merges_at_once(ms, app_engine) -> None:
    """A into B and B into A at the same time: one is done, and one is refused."""
    o = ms.org_a
    a, b = _make(ms, o, "crm_leads"), _make(ms, o, "crm_leads")
    _make(ms, o, "crm_activities", lead_id=a)
    _make(ms, o, "crm_activities", lead_id=b)
    s = (await _compare(ms, o, "leads", a, b))["seen"]
    got = await asyncio.gather(
        _call(ms, _admin(o), "POST", f"/crm/leads/{a}/merge", {"other": b, "seen": s}),
        _call(ms, _admin(o), "POST", f"/crm/leads/{b}/merge", {"other": a, "seen": s[::-1]}))
    assert sorted(r.status_code for r in got) in ([200, 404], [200, 409])
    assert _scalar(ms, "SELECT count(*) FROM crm_leads") == 1
    assert _scalar(ms, "SELECT count(*) FROM crm_activities") == 2


async def test_r8_a_merge_waits_for_a_change_and_for_an_import(ms, app_engine) -> None:
    """A change in flight is on the record before the merge reads it, so the merge is
    refused. A batch of an import is done first. Mutations: no `FOR UPDATE`; no turn."""
    o = ms.org_a
    a, b = _make(ms, o, "crm_leads"), _make(ms, o, "crm_leads")
    seen = (await _compare(ms, o, "leads", a, b))["seen"]
    for sql, status in (
            ("UPDATE crm_leads SET phone = '9', updated_at = now() WHERE id = "
             "CAST(:b AS uuid) AND :k <> ''", 409),
            ("SELECT pg_advisory_xact_lock(hashtextextended(:k, 0)), CAST(:b AS uuid)", 200)):
        with ms.admin_engine.connect() as c:
            tx = c.begin()
            c.execute(text(sql), {"b": b, "k": f"crm:import:{o}"})
            going = asyncio.ensure_future(_call(
                ms, _admin(o), "POST", f"/crm/leads/{a}/merge", {"other": b, "seen": seen}))
            for _ in range(200):
                waits = _scalar(ms, "SELECT count(*) FROM pg_locks l JOIN pg_stat_activity s "
                                    "USING (pid) WHERE NOT l.granted AND "
                                    "s.datname = current_database()")
                if going.done() or waits:
                    break
                await asyncio.sleep(0.05)
            assert not going.done()
            tx.commit()
            r = await asyncio.wait_for(going, 60)
        assert r.status_code == status, r.text
        if status == 409:
            seen = (await _compare(ms, o, "leads", a, b))["seen"]


async def test_r8_the_undo_route_takes_a_merge_only(ms, app_engine, monkeypatch) -> None:
    """A change of another area is a 404, and a member gets a 403. The Change history
    takes a merge back too, and both work with the merge flag off."""
    o = ms.org_a
    other = _scalar(ms, "INSERT INTO crm_change_log (organization_id, actor_email, via, "
                        "ladder_level, area, action, summary, before, after, reversible) VALUES (CAST(:o AS uuid), 'a@x.test',"
                        " 'ui', 'company', 'field', 'change', 's', '{}', '{}', true) RETURNING id", o=o)
    r = await _call(ms, _member(o), "POST", UNDO.format(other))
    assert r.status_code == 403
    assert (await _undo(ms, o, str(other))).status_code == 404
    assert (await _undo(ms, o, "x")).status_code in (404, 422)
    for path in (UNDO, "/crm/change-history/{}/undo"):
        a, b = _make(ms, o, "crm_leads"), _make(ms, o, "crm_leads")
        done = await _merge(ms, o, "leads", a, b)
        monkeypatch.setattr(get_settings(), "crm_merge_orgs", "", raising=False)
        r = await _call(ms, _admin(o), "POST", path.format(done["change_id"]))
        monkeypatch.setattr(get_settings(), "crm_merge_orgs", "*", raising=False)
        assert r.status_code == 200, r.text
        assert _row(ms, "crm_leads", b)


async def test_r8_the_latest_work_of_the_two_stays(ms, app_engine) -> None:
    """Mutation: the time of the record that goes always wins."""
    o, old, new = ms.org_a, "2026-10-01T00:00:00+00:00", "2026-10-05T00:00:00+00:00"
    for mine, theirs in ((old, new), (new, old), (None, new)):
        a = _make(ms, o, "crm_leads", last_activity_at=mine)
        b = _make(ms, o, "crm_leads", last_activity_at=theirs)
        done = await _merge(ms, o, "leads", a, b)
        assert _row(ms, "crm_leads", a)["last_activity_at"].startswith("2026-10-05")
        assert (await _undo(ms, o, done["change_id"])).status_code == 200
        now = _row(ms, "crm_leads", a)["last_activity_at"]
        assert (now or "")[:10] == (mine or "")[:10]


async def test_r8_a_change_of_the_mode_does_not_lose_the_undo(ms, app_engine) -> None:
    """A merge before the CRM has a mode, then Native; and Native, Mirror, Native.
    Mutation: no `any_mode` at the Undo of a merge."""
    o = ms.org_a
    _run(ms, "DELETE FROM crm_settings WHERE organization_id = CAST(:o AS uuid)", o=o)
    b = _make(ms, o, "crm_leads")
    done = await _merge(ms, o, "leads", _make(ms, o, "crm_leads"), b)
    _run(ms, "INSERT INTO crm_settings (organization_id, mode, access) VALUES "
             "(CAST(:o AS uuid), 'mirror', 'everyone')", o=o)
    assert (await _undo(ms, o, done["change_id"])).status_code == 409
    _run(ms, "UPDATE crm_settings SET mode = 'native' WHERE organization_id = "
             "CAST(:o AS uuid)", o=o)
    rows = (await _ok(ms, _admin(o), "GET", "/crm/change-history"))["rows"]
    assert [r["can_undo"] for r in rows if r["id"] == done["change_id"]] == [True]
    r = await _undo(ms, o, done["change_id"])
    assert r.status_code == 200, r.text
    assert _row(ms, "crm_leads", b)


async def test_r8_the_change_history_holds_no_name(ms, app_engine) -> None:
    """An erase does not reach that log. Mutations: the title in a summary; the title
    of a record of the bin in the sentence of an Undo; a long list of labels."""
    o = ms.org_a
    co = _make(ms, o, "crm_companies", name="Secret Works")
    kept = _make(ms, o, "crm_contacts", first_name="Secret", last_name="Person")
    gone = _make(ms, o, "crm_contacts", first_name="Secret", last_name="Other", company_id=co)
    done = await _merge(ms, o, "contacts", kept, gone)
    assert done["title"] == "Secret Person"
    await _delete(ms, o, "organizations", co)
    assert (await _undo(ms, o, done["change_id"])).status_code == 200
    log = str([r[0] for r in _run(
        ms, "SELECT to_jsonb(t)::text FROM crm_change_log t WHERE area = 'merge'")])
    assert "Secret" not in log and "company is in the Recycle bin too" in log, log
    said = merge._few([f"{'x' * 60}{n}" for n in range(40)])
    assert len(said) < 260 and said.endswith("and 35 more")


async def test_r8_a_mirror_crm_takes_no_undo(ms, app_engine) -> None:
    o = ms.org_a
    done = await _merge(ms, o, "leads", _make(ms, o, "crm_leads"), _make(ms, o, "crm_leads"))
    _run(ms, "UPDATE crm_settings SET mode = 'mirror' WHERE organization_id = "
             "CAST(:o AS uuid)", o=o)
    assert (await _undo(ms, o, done["change_id"])).status_code == 409
    assert _bin(ms, o) == 1


async def test_r8_undo_works_after_the_flag_goes_off(ms, app_engine, monkeypatch) -> None:
    """Mutation: the Undo asks for the flag. A member never undoes a merge."""
    o = ms.org_a
    done = await _merge(ms, o, "leads", _make(ms, o, "crm_leads"), _make(ms, o, "crm_leads"))
    monkeypatch.setattr(get_settings(), "crm_merge_orgs", "", raising=False)
    r = await _call(ms, _member(o), "POST", UNDO.format(done["change_id"]))
    assert r.status_code in (403, 404)
    assert (await _undo(ms, o, done["change_id"])).status_code == 200


def test_a_merge_is_silent() -> None:
    """No event and no mail: the module names neither, and one matcher decides."""
    source = (_ROOT / "apps/services/gateway/gateway/routes/crm/merge.py").read_text(
        encoding="utf-8")
    for word in ("record_events", "emit", "send_mail", "notify", "def same_person", "httpx"):
        assert word not in source
