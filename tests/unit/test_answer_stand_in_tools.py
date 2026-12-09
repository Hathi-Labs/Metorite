"""WS-MCP SW-121c (task 5039): the chat tools of the stand-in record.

Spec: ``project-docs/specs/agent_coordination.md`` §5.13.8, "The chat surface
(SW-121c)" and the SW-121c row. Code: ``skill_projects/stand_ins.py``.

* ``answer_stand_ins`` (class A) lists ``mine`` and ``for_others``.
* ``add_answer_stand_in`` (class C) names one admin and an optional end date,
  with ``via`` ``chat``. One card.
* ``remove_answer_stand_in`` (class C) ends one record of the member. One card.

A stand-in is a grant, so D169 keeps both writes off a held chat, as it keeps
``grant_access`` and ``revoke_access`` off.

The gateway is a fake here. The R8 case that runs the tool against the real
routes and FORCE RLS is
``test_answer_stand_ins_r8.py::test_the_chat_tool_writes_one_record_with_via_chat``.

**Mutations (R7).** Commit first, restore with ``git checkout -- <file>``.

* M1. ``add_answer_stand_in``: drop the ``no_person_present()`` check.
  ``test_a_run_with_no_person_present_writes_nothing``.
* M2. ``add_answer_stand_in``: post before ``_confirm``.
  ``test_a_decline_writes_nothing`` and ``test_each_write_shows_one_card_before_its_write``.
* M3. ``add_answer_stand_in``: send ``via`` ``settings``.
  ``test_approve_writes_one_record_with_via_chat``.
* M4. ``_one_candidate``: take the first close match.
  ``test_a_name_that_two_admins_share_is_refused_before_any_card``.
* M5. ``_route_refusal``: drop the 409 and 422 branch.
  ``test_the_route_refusals_surface_as_their_message``.
* M6. ``_read_list``: drop the 404 branch.
  ``test_with_the_flag_off_each_tool_says_so_and_writes_nothing``.
* M7. ``egress.HELD_CARD_WRITE_TOOLS``: pin ``add_answer_stand_in`` again,
  and mark the tool ``card_write=True``. The pin alone keeps the tool off, as
  for any tool with no card mark. ``test_a_held_chat_neither_offers_nor_runs_a_write``.
* M8. ``_day``: cut the ISO text, and take no zone.
  ``test_a_member_west_of_utc_reads_the_day_that_was_written``.
"""

from __future__ import annotations

import asyncio
import inspect
import sys
import uuid
from typing import Any

import pytest

pytest.importorskip("skill_projects", reason="skill-projects not installed")

import skill_projects
from acb_common.no_person import NO_PERSON_TEXT, no_person_scope
from skill_projects import manifest, stand_ins

from tests.unit._projects_agent_fakes import FakeResponse, approve, deny, fake_gateway, writes

ME = "pm@fracktal.in"
RECORD = str(uuid.uuid4())
GIVEN = str(uuid.uuid4())
MADE = str(uuid.uuid4())
LIST = "/projects/answer-stand-ins"
CANDIDATES = "/projects/answer-stand-ins/candidates"
_WAIT = 30

#: Priya answers for the member. The member answers for Omar.
MINE = {"id": RECORD, "giver": ME, "stand_in": "priya@x.io", "display_name": "Priya Rao",
        "created_at": "2026-12-01T10:00:00+00:00", "created_via": "settings",
        "expires_at": None, "revoked_at": None, "holds_role": True}
THEIRS = {"id": GIVEN, "giver": "omar@x.io", "stand_in": ME, "display_name": "Omar Ali",
          "created_at": "2026-12-02T10:00:00+00:00", "created_via": "card",
          "expires_at": "2026-12-31T18:29:59+00:00", "revoked_at": None}
ADMINS = [
    {"email": "priya@x.io", "display_name": "Priya Rao"},
    {"email": "ravi@x.io", "display_name": "Ravi Kumar"},
    {"email": "ravi.k@x.io", "display_name": "Ravi Kumar"},
    {"email": "lena@x.io", "display_name": "Lena Park"},
]


def _run(coro: Any) -> Any:
    return asyncio.run(asyncio.wait_for(coro, _WAIT))


def _gateway(monkeypatch, *, off: bool = False, mine=None, theirs=None, post=None,
             delete=None, zone: str | None = "Asia/Kolkata") -> list[dict]:
    def answer(call: dict) -> Any:
        path, method = call["path"], call["method"]
        if off and path.startswith(LIST):
            return FakeResponse({"detail": "Not Found"}, 404)
        if path == LIST and method == "GET":
            return {"mine": [MINE] if mine is None else mine,
                    "for_others": [THEIRS] if theirs is None else theirs}
        if path == CANDIDATES and method == "GET":
            return {"rows": ADMINS}
        if path == LIST and method == "POST":
            if post is not None:
                return post
            return {"id": MADE, "giver": ME, "stand_in": call["json"]["stand_in"],
                    "created_via": call["json"]["via"],
                    "expires_at": call["json"].get("expires_at"), "revoked_at": None}
        if path.startswith(f"{LIST}/") and method == "DELETE":
            return delete if delete is not None else {"id": path.rsplit("/", 1)[-1]}
        if path == "/projects/my/today":
            return {"today": "2026-12-09", "timezone": zone or "UTC", "stored": zone is not None,
                    "valid": True, "day_start_hour": 6}
        return {"rows": [], "total": 0}

    return fake_gateway(monkeypatch, answer, user=ME)


# ── The manifest and the shape ──────────────────────────────────────────────


def test_the_manifest_maps_the_four_routes_and_the_door_has_no_op() -> None:
    rows = {(r.method, r.path): r for r in manifest.MANIFEST}
    got = {pair: (rows[pair].tool, rows[pair].cls) for pair in (
        ("GET", LIST), ("GET", CANDIDATES), ("POST", LIST), ("DELETE", f"{LIST}/{{record_id}}"))}
    assert got == {
        ("GET", LIST): ("answer_stand_ins", "A"),
        ("GET", CANDIDATES): ("answer_stand_ins", "A"),
        ("POST", LIST): ("add_answer_stand_in", "C"),
        ("DELETE", f"{LIST}/{{record_id}}"): ("remove_answer_stand_in", "C"),
    }
    for pair in got:
        assert rows[pair].op == "" and "Q24f" in rows[pair].off_door, pair
    assert {"answer_stand_ins", "add_answer_stand_in", "remove_answer_stand_in"} <= set(
        skill_projects.__all__)


def test_no_tool_takes_a_giver() -> None:
    """R5: the session of the member names the giver. Mutation: add a
    ``giver`` parameter to a tool -> red."""
    for tool in (stand_ins.answer_stand_ins, stand_ins.add_answer_stand_in,
                 stand_ins.remove_answer_stand_in):
        params = set(inspect.signature(tool).parameters)
        assert not params & {"giver", "member", "email", "organization", "organization_id",
                             "via"}, (tool.__name__, params)


def test_the_add_body_names_no_giver(monkeypatch) -> None:
    calls = _gateway(monkeypatch)
    approve(monkeypatch)
    _run(skill_projects.add_answer_stand_in("Lena Park"))
    (sent,) = writes(calls)
    assert set(sent["json"]) == {"stand_in", "via"}


# ── The read ────────────────────────────────────────────────────────────────


def test_the_read_lists_mine_and_for_others(monkeypatch) -> None:
    calls = _gateway(monkeypatch)
    out = _run(skill_projects.answer_stand_ins())
    assert "They answer for you (1):" in out and "You answer for (1):" in out
    assert "«Priya Rao» («priya@x.io»)" in out and "no end date" in out
    assert "«Omar Ali» («omar@x.io»)" in out and "until 2026-12-31" in out
    assert f"record_id: {RECORD}" in out and f"record_id: {GIVEN}" in out
    assert [c["path"] for c in calls] == [LIST, "/projects/my/today"]
    assert writes(calls) == []


def test_the_read_lists_the_candidates_on_request(monkeypatch) -> None:
    calls = _gateway(monkeypatch)
    out = _run(skill_projects.answer_stand_ins(candidates=True))
    assert "Admins who can answer for you (4):" in out and "«lena@x.io»" in out
    assert [c["path"] for c in calls] == [LIST, "/projects/my/today", CANDIDATES]


def test_an_empty_read_and_a_lost_role_say_so(monkeypatch) -> None:
    _gateway(monkeypatch, mine=[{**MINE, "holds_role": False}], theirs=[])
    out = _run(skill_projects.answer_stand_ins())
    assert "No longer an admin. They cannot answer." in out
    assert "Nobody lets you answer for them." in out
    _gateway(monkeypatch, mine=[], theirs=[])
    out = _run(skill_projects.answer_stand_ins())
    assert "Only you can answer the questions that agents address to you." in out


# ── The writes: one card, Approve, Decline ──────────────────────────────────


def test_approve_writes_one_record_with_via_chat(monkeypatch) -> None:
    calls = _gateway(monkeypatch)
    asked = approve(monkeypatch)
    out = _run(skill_projects.add_answer_stand_in("lena@x.io"))
    assert len(asked) == 1
    (sent,) = writes(calls)
    assert (sent["method"], sent["path"]) == ("POST", LIST)
    assert sent["json"] == {"stand_in": "lena@x.io", "via": "chat"}
    assert "can now answer agent questions" in out and f"record_id: {MADE}" in out


def test_the_card_names_the_giver_the_stand_in_the_end_and_the_effect(monkeypatch) -> None:
    _gateway(monkeypatch)
    asked = approve(monkeypatch)
    _run(skill_projects.add_answer_stand_in("Lena Park", until="2099-12-31"))
    (card,) = asked
    body = card["context"]
    assert body.split("\n")[1].startswith("impact: 1 stand-in record.")
    assert "«Lena Park» can then answer agent questions that are addressed to you." in body
    assert f"giver: «{ME}» (you)" in body
    assert "stand_in: «Lena Park» («lena@x.io»)" in body
    assert "ends: «2099-12-31, end of the day (Asia/Kolkata)»" in body


def test_the_end_date_is_the_end_of_the_day_in_the_member_zone(monkeypatch) -> None:
    calls = _gateway(monkeypatch)
    approve(monkeypatch)
    _run(skill_projects.add_answer_stand_in("Lena Park", until="2099-12-31"))
    (sent,) = writes(calls)
    assert sent["json"]["expires_at"] == "2099-12-31T23:59:59+05:30"
    calls = _gateway(monkeypatch, zone=None)
    asked = approve(monkeypatch)
    _run(skill_projects.add_answer_stand_in("Lena Park", until="2099-12-31"))
    (sent,) = writes(calls)
    assert sent["json"]["expires_at"] == "2099-12-31T23:59:59+00:00"
    assert "(UTC)" in asked[0]["context"]


@pytest.mark.parametrize("until", ["2001-01-01", "31/12/2099", "soon"])
def test_a_bad_end_date_is_refused_before_any_card(monkeypatch, until: str) -> None:
    calls = _gateway(monkeypatch)
    asked = approve(monkeypatch)
    out = _run(skill_projects.add_answer_stand_in("Lena Park", until=until))
    assert out.startswith("until must be") and "Nothing was changed." in out
    assert asked == [] and writes(calls) == []


def test_a_decline_writes_nothing(monkeypatch) -> None:
    calls = _gateway(monkeypatch)
    asked = deny(monkeypatch)
    _run(skill_projects.add_answer_stand_in("Lena Park"))
    _run(skill_projects.remove_answer_stand_in(record_id=RECORD))
    assert len(asked) == 2 and writes(calls) == []


@pytest.mark.parametrize(("tool", "kwargs", "write"), [
    ("add_answer_stand_in", {"stand_in": "Lena Park"}, ("POST", LIST)),
    ("remove_answer_stand_in", {"record_id": RECORD}, ("DELETE", f"{LIST}/{RECORD}")),
])
def test_each_write_shows_one_card_before_its_write(monkeypatch, tool, kwargs, write) -> None:
    import acb_skills.ask_tools as ask_tools

    calls = _gateway(monkeypatch)

    async def marker(**card: Any) -> bool:
        calls.append({"method": "CARD", "path": "", "json": card})
        return True

    monkeypatch.setattr(ask_tools, "request_confirmation", marker)
    _run(getattr(skill_projects, tool)(**kwargs))
    cards = [i for i, c in enumerate(calls) if c["method"] == "CARD"]
    assert len(cards) == 1
    assert all(c["method"] == "GET" for c in calls[:cards[0]])
    assert [(c["method"], c["path"]) for c in calls[cards[0] + 1:]] == [write]


def test_an_active_pair_is_not_written_twice(monkeypatch) -> None:
    calls = _gateway(monkeypatch)
    asked = approve(monkeypatch)
    out = _run(skill_projects.add_answer_stand_in("Priya Rao"))
    assert "already answers for you" in out and f"record_id: {RECORD}" in out
    assert asked == [] and writes(calls) == []


def test_a_run_with_no_person_present_writes_nothing(monkeypatch) -> None:
    calls = _gateway(monkeypatch)
    asked = approve(monkeypatch)

    async def both() -> list[str]:
        with no_person_scope():
            return [await skill_projects.add_answer_stand_in("Lena Park"),
                    await skill_projects.remove_answer_stand_in(record_id=RECORD)]

    for out in _run(both()):
        assert out.startswith("Refused:") and NO_PERSON_TEXT in out
    assert calls == [] and asked == []


# ── The name of the admin ───────────────────────────────────────────────────


def test_a_name_that_two_admins_share_is_refused_before_any_card(monkeypatch) -> None:
    calls = _gateway(monkeypatch)
    asked = approve(monkeypatch)
    out = _run(skill_projects.add_answer_stand_in("ravi kumar"))
    assert "names more than one admin" in out
    assert "«ravi@x.io»" in out and "«ravi.k@x.io»" in out
    assert asked == [] and writes(calls) == []


@pytest.mark.parametrize(("named", "words"), [
    ("Ravi", "Close matches"),
    ("Zed", "is not an admin who can answer for you"),
    ("zed@x.io", "is not an admin who can answer for you"),
    ("", "needs the name or the email of one admin"),
])
def test_no_exact_admin_is_a_question_not_a_guess(monkeypatch, named: str, words: str) -> None:
    calls = _gateway(monkeypatch)
    asked = approve(monkeypatch)
    out = _run(skill_projects.add_answer_stand_in(named))
    assert words in out and "Nothing was changed." in out
    assert asked == [] and writes(calls) == []


# ── The flag and the route's refusals ───────────────────────────────────────


def test_with_the_flag_off_each_tool_says_so_and_writes_nothing(monkeypatch) -> None:
    calls = _gateway(monkeypatch, off=True)
    asked = approve(monkeypatch)
    assert _run(skill_projects.answer_stand_ins()) == stand_ins.STAND_INS_OFF
    for out in (_run(skill_projects.add_answer_stand_in("Lena Park")),
                _run(skill_projects.remove_answer_stand_in(record_id=RECORD))):
        assert out == f"{stand_ins.STAND_INS_OFF} Nothing was changed."
    assert "not on for this organization" in stand_ins.STAND_INS_OFF
    assert asked == [] and writes(calls) == []


@pytest.mark.parametrize(("status", "detail"), [
    (422, {"error": "stand_in_refused",
           "message": "A stand-in must be another active member of your organization who"
                      " holds the role owner or admin."}),
    (409, {"error": "stand_in_cap", "message": "You can have at most 5. Remove one first."}),
])
def test_the_route_refusals_surface_as_their_message(monkeypatch, status, detail) -> None:
    _gateway(monkeypatch, post=FakeResponse({"detail": detail}, status))
    approve(monkeypatch)
    out = _run(skill_projects.add_answer_stand_in("Lena Park"))
    assert out == f"Refused: {detail['message']} Nothing was changed."


def test_a_flag_turned_off_after_the_card_says_so(monkeypatch) -> None:
    _gateway(monkeypatch, post=FakeResponse({"detail": "Not Found"}, 404))
    approve(monkeypatch)
    out = _run(skill_projects.add_answer_stand_in("Lena Park"))
    assert out == f"{stand_ins.STAND_INS_OFF} Nothing was changed."


# ── The remove ──────────────────────────────────────────────────────────────


def test_remove_ends_a_record_of_mine_by_name(monkeypatch) -> None:
    calls = _gateway(monkeypatch)
    asked = approve(monkeypatch)
    out = _run(skill_projects.remove_answer_stand_in(person="Priya Rao"))
    (sent,) = writes(calls)
    assert (sent["method"], sent["path"]) == ("DELETE", f"{LIST}/{RECORD}")
    body = asked[0]["context"]
    assert "can then no longer answer agent questions that are addressed to you" in body
    assert f"giver: «{ME}» (you)" in body and "stand_in: «Priya Rao» («priya@x.io»)" in body
    assert out.startswith("Ended.")


def test_remove_ends_a_record_that_names_me(monkeypatch) -> None:
    calls = _gateway(monkeypatch)
    asked = approve(monkeypatch)
    _run(skill_projects.remove_answer_stand_in(person="omar@x.io"))
    (sent,) = writes(calls)
    assert sent["path"] == f"{LIST}/{GIVEN}"
    body = asked[0]["context"]
    assert "You can then no longer answer agent questions that are addressed to «Omar Ali»" in body
    assert "ends: «2026-12-31»" in body


@pytest.mark.parametrize("kwargs", [{"person": "Lena Park"}, {"record_id": MADE}, {}])
def test_remove_of_no_record_is_refused_before_any_card(monkeypatch, kwargs) -> None:
    calls = _gateway(monkeypatch)
    asked = approve(monkeypatch)
    out = _run(skill_projects.remove_answer_stand_in(**kwargs))
    assert "Nothing was changed." in out
    assert asked == [] and writes(calls) == []


def test_remove_after_the_record_went_says_so(monkeypatch) -> None:
    _gateway(monkeypatch, delete=FakeResponse({"detail": "Not Found"}, 404))
    approve(monkeypatch)
    out = _run(skill_projects.remove_answer_stand_in(record_id=RECORD))
    assert "The record is gone, or it is not yours" in out


# ── The member's day (P2 of the review of 543baaf491) ───────────────────────


def test_a_member_west_of_utc_reads_the_day_that_was_written(monkeypatch) -> None:
    """A record written until 2026-12-20 in America/Los_Angeles ends at
    2026-12-20T23:59:59-08:00. The route sends that time in UTC, on 2026-12-21.
    The list and the remove card show 2026-12-20."""
    written = {**MINE, "expires_at": "2026-12-21T07:59:59+00:00",
               "created_at": "2026-12-02T06:00:00+00:00"}
    _gateway(monkeypatch, mine=[written], theirs=[], zone="America/Los_Angeles")
    out = _run(skill_projects.answer_stand_ins())
    assert "until 2026-12-20" in out and "2026-12-21" not in out
    assert "since 2026-12-01" in out
    asked = approve(monkeypatch)
    _run(skill_projects.remove_answer_stand_in(record_id=RECORD))
    assert "ends: «2026-12-20»" in asked[0]["context"]


def test_the_add_and_the_list_agree_on_the_day(monkeypatch) -> None:
    calls = _gateway(monkeypatch, zone="America/Los_Angeles")
    approve(monkeypatch)
    _run(skill_projects.add_answer_stand_in("Lena Park", until="2099-12-20"))
    (sent,) = writes(calls)
    assert sent["json"]["expires_at"] == "2099-12-20T23:59:59-08:00"


# ── A held chat (D169): a stand-in is a grant ───────────────────────────────


async def test_a_held_chat_neither_offers_nor_runs_a_write(monkeypatch) -> None:
    """The chat read outside mail, and ``HELD_CARD_WRITES_ORGS`` names the org.
    A pack built then holds the read and neither write. A write tool that
    joined the run before the mark answers the held text: no card, no call."""
    pytest.importorskip("agent_framework", reason="MAF not installed")
    from acb_common import get_settings
    from acb_skills import egress as eg
    from acb_skills import tool_packs as tp

    from tests.unit._egress_mark_store import install_memory_mark_store
    from tests.unit.test_held_card_writes import _build, _mark_chat
    from tests.unit.test_tool_packs_choice import _bound, _name, _run_ctx, _tenant

    monkeypatch.setattr(get_settings(), "held_card_writes_orgs", "*")
    install_memory_mark_store(monkeypatch)
    calls = _gateway(monkeypatch)
    asked = approve(monkeypatch)
    pair = {"add_answer_stand_in", "remove_answer_stand_in"}
    joined = {_name(t): t for t in (await _build("projects-authority")).tools}
    assert pair <= set(joined), "non-vacuity: an open chat holds both writes"

    await _mark_chat()
    held = await _build("projects-authority")
    names = {_name(t) for t in held.tools}
    assert held.held is True
    assert "answer_stand_ins" in names and not names & pair
    assert pair <= set(held.dropped)
    for name in pair:
        assert eg.is_held_card_write(joined[name]) is False
        assert eg.is_held_chat_off(joined[name]) is True

    with _tenant(), _bound(**_run_ctx(), **{tp.PACK_RUN_KEY: "rk-rx1"}):
        added = await joined["add_answer_stand_in"].func(stand_in="Lena Park")
        ended = await joined["remove_answer_stand_in"].func(record_id=RECORD)
    assert added == eg.EGRESS_HELD_PACK_ANSWER_OTHER.format(name="add_answer_stand_in")
    assert ended == eg.EGRESS_HELD_PACK_ANSWER_OTHER.format(name="remove_answer_stand_in")
    assert asked == [] and calls == []


def test_a_long_refusal_names_the_total_and_where_the_rest_is(monkeypatch) -> None:
    """A refusal names the first 8 admins through ``acb_common.paging``. It
    says how many exist, and that ``answer_stand_ins`` lists each one."""
    many = [{"email": f"admin{i:02d}@x.io", "display_name": f"Admin {i:02d}"} for i in range(11)]
    monkeypatch.setattr(sys.modules[__name__], "ADMINS", many)
    calls = _gateway(monkeypatch)
    asked = approve(monkeypatch)
    out = _run(skill_projects.add_answer_stand_in("Zed"))
    assert "«admin07@x.io»" in out and "admin08@x.io" not in out
    assert "and 3 more of 11. answer_stand_ins with candidates true lists each one" in out
    listed = _run(skill_projects.answer_stand_ins(candidates=True))
    assert "«admin10@x.io»" in listed
    assert asked == [] and writes(calls) == []
