"""R8 — the "Who can see" panel of a Knowledge space (WS-61 KB-2r1, task 836).

Spec: ``project-docs/specs/knowledge_base.md`` §5.1, §5.2 and the KB-2r1
row of the slice table.

What this proves against a REAL Postgres, through the real ``/knowledge``
router, as the non-privileged role of the phase-4 rehearsal (no superuser,
no BYPASSRLS):

- the done-when: a manager limits HR policies to ``group:hr``. A member
  outside HR gets 404 on the space and on each published page, and search
  finds none of them. A member of HR reads them all;
- a draft keeps today's rule: its author and its named reviewers still see
  it after the space is limited (no change to the seam);
- ``GET /knowledge/spaces/{id}/grants``: 404 for a space the caller cannot
  open, 403 for a reader, 422 for a ``me`` space, and the grants, groups and
  members for a manager;
- a ``PUT`` refuses an unknown group and an email that is not an active
  member of the org with 422. A group or a member of the other org counts
  as unknown;
- a grant whose subject no longer exists can stay at its level, go lower,
  or go. It cannot go higher;
- two ``PUT`` calls at the same time give no 500 and leave one of the two
  sets, never a mix.
"""

from __future__ import annotations

from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from sqlalchemy import text

from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    _URL,
    app_engine,
    promoted,
)
from tests.unit.test_kb_pages_r8 import (  # noqa: F401
    CAPABILITY,
    _add_group,
    _add_member,
    _address,
    _assert_non_priv,
    _call,
    _calls,
    _ok,
    _principal,
    _space,
    ns,
)
from tests.unit.test_kb_search_r8 import (  # noqa: F401
    _found,
    _page,
    _search,
    kb,
)

# ⚠️ Every test here needs the real database. Without this gate the suite
# ERRORS where no ladder URL is set (the deploy run), and the deploy stops.
pytestmark = _DB_GATE


def _grants_path(space_id: str) -> str:
    return f"/knowledge/spaces/{space_id}/grants"


def _stored(p: Any, space_id: str) -> list[tuple[str, str]]:
    with p.admin_engine.connect() as c:
        rows = c.execute(text(
            "SELECT subject, level FROM kb_space_grants "
            "WHERE space_id = CAST(:s AS uuid) ORDER BY subject"), {"s": space_id}).all()
    return [tuple(r) for r in rows]


def _group_id(p: Any, org: str, slug: str) -> str:
    with p.admin_engine.connect() as c:
        return str(c.execute(text(
            "SELECT id FROM org_group WHERE organization_id = CAST(:o AS uuid) "
            "AND slug = :s"), {"o": org, "s": slug}).scalar())


# ── The done-when ───────────────────────────────────────────────────────────

async def test_a_manager_limits_hr_policies_to_the_hr_group(kb, app_engine) -> None:  # noqa: F811
    _assert_non_priv(app_engine)
    admin = _principal(_address("admin"), kb.org_a, CAPABILITY)
    hr_email, sales_email = _address("hr"), _address("sales")
    hr_id = _add_member(kb, kb.org_a, hr_email)
    _add_member(kb, kb.org_a, sales_email)
    _add_group(kb, kb.org_a, "hr", [hr_id])
    hr_member = _principal(hr_email, kb.org_a)
    outsider = _principal(sales_email, kb.org_a)

    # Before: the whole org reads the space.
    space = await _space(kb, admin, "HR policies", [{"subject": "org", "level": "read"}])
    pages = [
        await _page(kb, admin, space, "Leave policy", "Annual leave is 24 days of holiday."),
        await _page(kb, admin, space, "Payroll calendar", "Salaries go out on the last day."),
    ]
    assert (await _call(kb, outsider, "GET", f"/knowledge/pages/{pages[0]}")).status_code == 200

    # The manager opens the panel and limits the space to group:hr.
    panel = await _ok(kb, admin, "GET", _grants_path(space))
    assert [g["subject"] for g in panel["grants"]] == ["org"]
    assert {"slug": "hr", "display_name": "hr"} in panel["groups"]
    assert panel["can_change_org"] is True
    saved = await _ok(kb, admin, "PUT", _grants_path(space),
                      {"grants": [{"subject": "group:hr", "level": "read"}]})
    assert [(g["subject"], g["level"]) for g in saved["grants"]] == [("group:hr", "read")]

    # A member outside HR: 404 on the space and on each published page.
    assert (await _call(kb, outsider, "GET", _grants_path(space))).status_code == 404
    assert (await _call(kb, outsider, "PATCH", f"/knowledge/spaces/{space}",
                        {"name": "x"})).status_code == 404
    listed = await _ok(kb, outsider, "GET", "/knowledge/spaces")
    assert space not in {s["id"] for s in listed["spaces"]}
    for pid in pages:
        assert (await _call(kb, outsider, "GET", f"/knowledge/pages/{pid}")).status_code == 404
    listed_pages = await _ok(kb, outsider, "GET", "/knowledge/pages")
    assert not {p["id"] for p in listed_pages["pages"]} & set(pages)
    # Search finds none of them.
    for words in ("annual leave holiday", "salaries last day"):
        assert _found(await _search(kb, outsider, words)) == []

    # A member of HR reads each page, and search finds it.
    for pid in pages:
        assert (await _call(kb, hr_member, "GET", f"/knowledge/pages/{pid}")).status_code == 200
    assert _found(await _search(kb, hr_member, "annual leave holiday")) == [pages[0]]


async def test_a_draft_keeps_its_author_and_reviewers(kb, app_engine) -> None:  # noqa: F811
    """Today's rule, unchanged by KB-2r1: a draft shows to its author and to
    the reviewers it names, whatever the grants of the space say."""
    _assert_non_priv(app_engine)
    admin = _principal(_address("admin"), kb.org_a, CAPABILITY)
    author_email, reviewer_email = _address("author"), _address("reviewer")
    _add_member(kb, kb.org_a, author_email)
    _add_member(kb, kb.org_a, reviewer_email)
    hr_id = _add_member(kb, kb.org_a, _address("hr"))
    _add_group(kb, kb.org_a, "hr", [hr_id])
    author = _principal(author_email, kb.org_a)
    reviewer = _principal(reviewer_email, kb.org_a)

    space = await _space(kb, admin, "HR policies", [{"subject": "org", "level": "write"}])
    draft = await _ok(kb, author, "POST", "/knowledge/pages",
                      {"space_id": space, "title": "New leave rule",
                       "reviewers": [reviewer_email]}, status=201)
    await _ok(kb, admin, "PUT", _grants_path(space),
              {"grants": [{"subject": "group:hr", "level": "write"}]})

    assert (await _call(kb, author, "GET", f"/knowledge/pages/{draft['id']}")).status_code == 200
    assert (await _call(kb, reviewer, "GET", f"/knowledge/pages/{draft['id']}")).status_code == 200
    stranger = _principal(_address("stranger"), kb.org_a)
    assert (await _call(kb, stranger, "GET", f"/knowledge/pages/{draft['id']}")).status_code == 404


# ── The read of the panel ───────────────────────────────────────────────────

async def test_the_panel_read_needs_manage_on_the_space(ns, app_engine) -> None:  # noqa: F811
    _assert_non_priv(app_engine)
    admin = _principal(_address("admin"), ns.org_a, CAPABILITY)
    reader_email, lead_email = _address("reader"), _address("lead")
    _add_member(ns, ns.org_a, reader_email)
    _add_member(ns, ns.org_a, lead_email)
    space = await _space(ns, admin, "Ops", [
        {"subject": reader_email, "level": "write"},
        {"subject": lead_email, "level": "manage"},
    ])
    reader = _principal(reader_email, ns.org_a)
    lead = _principal(lead_email, ns.org_a)

    # Readable, not manage: 403. Not readable at all: 404.
    assert (await _call(ns, reader, "GET", _grants_path(space))).status_code == 403
    stranger = _principal(_address("stranger"), ns.org_a)
    assert (await _call(ns, stranger, "GET", _grants_path(space))).status_code == 404
    other_org = _principal(_address("admin-b"), ns.org_b, CAPABILITY)
    assert (await _call(ns, other_org, "GET", _grants_path(space))).status_code == 404
    assert (await _call(ns, admin, "GET", _grants_path("not-a-uuid"))).status_code == 404

    # A `manage` grant reads the panel, and may not change `org`.
    panel = await _ok(ns, lead, "GET", _grants_path(space))
    assert {(g["subject"], g["level"], g["known"]) for g in panel["grants"]} == {
        (reader_email, "write", True), (lead_email, "manage", True)}
    assert panel["can_change_org"] is False
    emails = {m["email"] for m in panel["members"]}
    assert {reader_email, lead_email} <= emails
    assert all(set(m) == {"email", "display_name"} for m in panel["members"])

    # A `me` space has no panel.
    await _ok(ns, reader, "POST", "/knowledge/pages", {"title": "Mine"}, status=201)
    me_space = next(s for s in (await _ok(ns, reader, "GET", "/knowledge/spaces"))["spaces"]
                    if s["kind"] == "me")
    assert (await _call(ns, reader, "GET", _grants_path(me_space["id"]))).status_code == 422


async def test_the_panel_lists_only_the_callers_org(ns, app_engine) -> None:  # noqa: F811
    _assert_non_priv(app_engine)
    admin = _principal(_address("admin"), ns.org_a, CAPABILITY)
    b_email = _address("b-member")
    b_id = _add_member(ns, ns.org_b, b_email)
    _add_group(ns, ns.org_b, "finance-b", [b_id])
    space = await _space(ns, admin, "Ops", [])
    panel = await _ok(ns, admin, "GET", _grants_path(space))
    assert b_email not in {m["email"] for m in panel["members"]}
    assert "finance-b" not in {g["slug"] for g in panel["groups"]}


# ── The checks of a save ────────────────────────────────────────────────────

async def test_a_save_refuses_an_unknown_group_and_a_non_member(ns, app_engine) -> None:  # noqa: F811
    _assert_non_priv(app_engine)
    admin = _principal(_address("admin"), ns.org_a, CAPABILITY)
    member_email = _address("member")
    _add_member(ns, ns.org_a, member_email)
    _add_group(ns, ns.org_a, "sales", [])
    b_email = _address("b-member")
    b_id = _add_member(ns, ns.org_b, b_email)
    _add_group(ns, ns.org_b, "finance", [b_id])
    space = await _space(ns, admin, "Ops", [])
    path = _grants_path(space)

    for subject in ("group:nobody", "group:finance", "stranger@kb1-r8.test", b_email):
        refused = await _call(ns, admin, "PUT", path,
                              {"grants": [{"subject": subject, "level": "read"}]})
        assert refused.status_code == 422, (subject, refused.text)
    unknown = await _call(ns, admin, "PUT", path,
                          {"grants": [{"subject": "group:nobody", "level": "read"}]})
    assert "There is no group called nobody" in unknown.json()["detail"]
    assert "sales" in unknown.json()["detail"]
    assert _stored(ns, space) == []

    # An invited member is not active.
    invited = _address("invited")
    _add_member(ns, ns.org_a, invited)
    with ns.admin_engine.begin() as c:
        c.execute(text("UPDATE app_user SET status = 'invited' WHERE lower(email) = :e"),
                  {"e": invited.lower()})
    refused = await _call(ns, admin, "PUT", path,
                          {"grants": [{"subject": invited, "level": "read"}]})
    assert refused.status_code == 422, refused.text

    # A known group and a member, in any case, save.
    await _ok(ns, admin, "PUT", path, {"grants": [
        {"subject": "group:SALES", "level": "write"},
        {"subject": member_email.upper(), "level": "read"},
    ]})
    assert _stored(ns, space) == sorted([("group:sales", "write"), (member_email, "read")])


async def test_a_stale_subject_can_stay_or_go_and_never_rise(ns, app_engine) -> None:  # noqa: F811
    _assert_non_priv(app_engine)
    admin = _principal(_address("admin"), ns.org_a, CAPABILITY)
    gone_email = _address("gone")
    _add_member(ns, ns.org_a, gone_email)
    _add_group(ns, ns.org_a, "temp", [])
    space = await _space(ns, admin, "Ops", [])
    path = _grants_path(space)
    await _ok(ns, admin, "PUT", path, {"grants": [
        {"subject": "group:temp", "level": "write"},
        {"subject": gone_email, "level": "write"},
    ]})
    # The group and the member leave the org.
    with ns.admin_engine.begin() as c:
        c.execute(text("DELETE FROM org_group WHERE id = CAST(:g AS uuid)"),
                  {"g": _group_id(ns, ns.org_a, "temp")})
        c.execute(text("UPDATE app_user SET status = 'suspended' WHERE lower(email) = :e"),
                  {"e": gone_email.lower()})

    panel = await _ok(ns, admin, "GET", path)
    assert {g["subject"]: g["known"] for g in panel["grants"]} == {
        "group:temp": False, gone_email: False}

    # Keep both at their level: the save works.
    await _ok(ns, admin, "PUT", path, {"grants": [
        {"subject": "group:temp", "level": "write"},
        {"subject": gone_email, "level": "write"},
    ]})
    # A raise is refused.
    for subject in ("group:temp", gone_email):
        raised = await _call(ns, admin, "PUT", path, {"grants": [
            {"subject": subject, "level": "manage"}]})
        assert raised.status_code == 422, (subject, raised.text)
        assert "no longer exists" in raised.json()["detail"]
    # Lower one, remove the other.
    await _ok(ns, admin, "PUT", path, {"grants": [{"subject": "group:temp", "level": "read"}]})
    assert _stored(ns, space) == [("group:temp", "read")]
    # Once gone, it cannot come back.
    back = await _call(ns, admin, "PUT", path, {"grants": [
        {"subject": "group:temp", "level": "read"}, {"subject": gone_email, "level": "read"}]})
    assert back.status_code == 422, back.text
    assert _stored(ns, space) == [("group:temp", "read")]


async def test_a_space_manager_still_cannot_change_org(ns, app_engine) -> None:  # noqa: F811
    _assert_non_priv(app_engine)
    admin = _principal(_address("admin"), ns.org_a, CAPABILITY)
    lead_email = _address("lead")
    _add_member(ns, ns.org_a, lead_email)
    lead = _principal(lead_email, ns.org_a)
    space = await _space(ns, admin, "Team", [
        {"subject": "org", "level": "read"}, {"subject": lead_email, "level": "manage"}])
    path = _grants_path(space)
    lead_grant = {"subject": lead_email, "level": "manage"}
    refused = await _call(ns, lead, "PUT", path, {"grants": [lead_grant]})
    assert refused.status_code == 403, refused.text
    assert ("org", "read") in _stored(ns, space)


# ── Two saves at the same time ──────────────────────────────────────────────

async def test_two_saves_at_once_give_no_500_and_no_mix(ns, app_engine) -> None:  # noqa: F811
    _assert_non_priv(app_engine)
    admin = _principal(_address("admin"), ns.org_a, CAPABILITY)
    one, two, three = _address("one"), _address("two"), _address("three")
    for email in (one, two, three):
        _add_member(ns, ns.org_a, email)
    _add_group(ns, ns.org_a, "eng", [])
    space = await _space(ns, admin, "Ops", [])
    path = _grants_path(space)
    first = [{"subject": one, "level": "read"}, {"subject": "group:eng", "level": "write"}]
    second = [{"subject": two, "level": "read"}, {"subject": "group:eng", "level": "read"},
              {"subject": three, "level": "manage"}]
    sets = {
        tuple(sorted((g["subject"], g["level"]) for g in first)),
        tuple(sorted((g["subject"], g["level"]) for g in second)),
    }
    for _round in range(5):
        answers = await _calls(ns, admin, [
            ("PUT", path, {"grants": first}), ("PUT", path, {"grants": second}),
            ("PUT", path, {"grants": first}), ("PUT", path, {"grants": second}),
        ])
        assert [r.status_code for r in answers] == [200] * 4, [r.text for r in answers]
        assert tuple(_stored(ns, space)) in sets
