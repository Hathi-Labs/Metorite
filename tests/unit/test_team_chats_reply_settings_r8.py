"""FO-71b part 5 (task 6753): what Mira answers in a linked WhatsApp group.

Spec: ``project-docs/specs/whatsapp_assistant_channel.md`` §19.3, FO-71b.
Code: ``team_channels/answer_settings.py``, ``policy.set_answers_on`` and
``routes/team_chats/answers.py``.

R8 (a REAL Postgres): the two orgs, the real gateway app and the fake link
service of ``test_wa_connect_routes_r8.py``. No WhatsApp number is real.

Mutation table (R7). Each row names a mutation and the test that it breaks.

| # | Mutation | Test that fails |
|---|---|---|
| S1 | the notice check of ``_write`` goes | ``test_no_notice_no_answer`` |
| S2 | ``answers_on`` reads only that a policy row exists | ``test_a_policy_row_alone_turns_nothing_on`` |
| S3 | ``answers_on`` drops the time of the link | ``test_a_new_link_starts_off_again`` |
| S4 | ``_write`` drops the ``seen`` check | ``test_an_old_page_never_saves_over_a_newer_one`` |
| S4b | off keeps the policy row | ``test_the_answers_are_off_until_an_admin_turns_them_on`` |
| S4c | the unlink keeps the policy row | ``test_a_new_link_starts_off_again`` |
| S4d | ``_turn_on`` keeps the actions of a policy that was not on | ``test_a_policy_row_alone_turns_nothing_on`` |
| S5 | the router drops ``MANAGE`` | ``test_a_member_who_is_no_admin_sees_and_changes_nothing`` |
| S6 | the router drops ``require_reply`` | ``test_off_the_flag_there_is_nothing`` |
| S7 | ``_policy_refusal`` gives the text of the error | ``test_no_refusal_and_no_word_shows_an_id`` |
| S8 | ``states`` drops the guest or the people check | ``test_the_list_says_when_mira_waits`` |
| S10 | ``is_on`` is always True | ``test_a_run_opens_only_while_the_switch_is_on`` |
| S11 | the read of the run drops ``live`` | ``test_an_archived_project_leaves_the_page_and_the_run`` |
| S12 | the PUT of FO-43b takes a linked group | ``test_the_other_writer_leaves_a_linked_group_alone`` |
| S13 | ``_write`` drops the lock of the channel | ``test_two_saves_at_one_time_take_turns`` |
| S14 | ``states`` drops the cap or the device | ``test_the_list_says_when_the_number_is_away_or_a_cap_is_reached`` |
| S9 | ``_scope`` takes a detail that the page does not offer | ``test_what_the_team_can_open_is_what_an_admin_can_share`` |

Run (real Postgres)::

    bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_team_chats_reply_settings_r8.py -v -rs

Without the database each R8 test SKIPS. A skip is not a pass.
"""

from __future__ import annotations

import asyncio
import re
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.team_chats", reason="gateway not installed")

from acb_common import get_settings
from gateway.routes.team_chats import answers as routes
from gateway.team_channels import answers, policy, store
from gateway.team_channels.answer_settings import answers_on, linked_answers
from gateway.team_channels.read_scope import channel_read_scope
from gateway.team_channels.run_tools import open_tag_run

from tests.unit import _r8_lists as r8_lists
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_team_channel_unmatched_r8 import (  # noqa: F401 - the fixture too
    ASHA,
    ASHA_LID,
    BINA,
    _in_group,
    _link,
    _post,
    _seen,
    grp,
)
from tests.unit.test_team_chats_routes_r8 import (  # noqa: F401 - the fixtures too
    _admin,
    _as,
    _code,
    _email,
    _http,
    _rows,
    ns,
    world,
)
from tests.unit.test_wa_connect_routes_r8 import GROUP_A, wa  # noqa: F401 - the fixture too

_REAL_IS_ON = answers.is_on
TEAM, OTHER = "sales-fo71b", "ops-fo71b"
UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}")


def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    assert "tests/unit/test_team_chats_reply_settings_r8.py" in r8_lists.must_run()


def test_the_gateway_serves_the_routes_behind_each_gate() -> None:
    from fastapi.routing import APIRoute, iter_route_contexts
    from gateway.main import app
    from gateway.routes.team_chats import core, people, whatsapp

    served = {(m, ctx.path) for ctx in iter_route_contexts(app.routes)
              if isinstance(getattr(ctx, "original_route", None), APIRoute)
              for m in ctx.methods if "/answers" in ctx.path
              and ctx.path.startswith("/team-chats")}
    path = "/team-chats/{chat_id}/answers"
    assert served == {("GET", path), ("POST", path), ("POST", f"{path}/pause")}
    deps = [d.dependency for d in routes.router.dependencies]
    order = [core.require_team_chats, whatsapp.require_connect, people.require_reply,
             core.MANAGE.dependency]
    assert [d for d in deps if d in order] == order
    assert all(r.body_field is None for r in routes.router.routes)


def test_each_detail_that_the_page_offers_is_a_core_field() -> None:
    assert set(routes.DETAILS) == set(policy.CRM_KINDS)
    for kind, details in routes.DETAILS.items():
        names = {n for n, _ in details}
        assert names | {routes._WITH[n] for n in names if n in routes._WITH} <= (
            policy.crm_core_fields(kind)), kind
        for _, label in details:
            assert "_" not in label and label[0].isupper(), label


def test_nothing_chosen_is_the_empty_scope() -> None:
    assert routes._scope(routes._Share(), False) == {}
    assert routes._scope(routes._Share(), True) == {"apps": ["projects"]}


# ── The world ───────────────────────────────────────────────────────────────

@pytest.fixture
def ans(grp, monkeypatch):  # noqa: F811 - a fixture
    """Two teams in org A. Sales can open the project Atlas, and not Secret.
    The CRM is open for sales only."""
    w = grp
    # ``grp`` turns the switch on for its own suites. Here the real one reads.
    monkeypatch.setattr(answers, "is_on", _REAL_IS_ON)
    w.project = {}
    _clear(w)
    for slug, name in ((TEAM, "Sales"), (OTHER, "Operations")):
        _admin(w.p, w.a, "INSERT INTO org_group (organization_id, slug, display_name, created_by) "
                         "VALUES (CAST(:o AS uuid), :s, :n, 'x@example.test')", s=slug, n=name)
    for name in ("Atlas", "Secret"):
        w.project[name] = _admin(
            w.p, w.a, "INSERT INTO pm_projects (organization_id, name, created_by, "
                      "owns_statuses) VALUES (CAST(:o AS uuid), :n, 'x@example.test', true) RETURNING id::text", n=name)[0]
    _admin(w.p, w.a, "INSERT INTO pm_project_grants (organization_id, project_id, subject, "
                     "created_by) VALUES (CAST(:o AS uuid), CAST(:pid AS uuid), :s, "
                     "'x@example.test')", pid=w.project["Atlas"], s=f"group:{TEAM}")
    _admin(w.p, w.a, "DELETE FROM crm_settings WHERE organization_id = CAST(:o AS uuid)")
    _admin(w.p, w.a, "INSERT INTO crm_settings (organization_id, access, access_groups) VALUES "
                     "(CAST(:o AS uuid), 'groups', ARRAY[:s])", s=f"group:{TEAM}")
    yield w
    _clear(w)


def _clear(w: Any) -> None:
    for sql in ("DELETE FROM team_channel_policies WHERE organization_id = CAST(:o AS uuid)",
                "DELETE FROM pm_projects WHERE created_by = 'x@example.test'",
                "DELETE FROM org_group WHERE slug LIKE '%-fo71b'",
                "DELETE FROM crm_settings WHERE organization_id = CAST(:o AS uuid)"):
        _admin(w.p, w.a, sql)


async def _get(w: Any, cid: str, who: str = "admin", team: str | None = None) -> Any:
    return await _http(w, who, "GET", f"/team-chats/{cid}/answers",
                       params={"team": team} if team else None)


async def _save(w: Any, cid: str, who: str = "admin", **over: Any) -> Any:
    """Save, as a page that read the settings just now."""
    if "seen" not in over:
        r = await _get(w, cid)
        over["seen"] = r.json()["seen"] if r.status_code == 200 else None
    body = {"on": True, "team": TEAM, "share": {}, "notice_confirmed": True, **over}
    return await _http(w, who, "POST", f"/team-chats/{cid}/answers", json=body)


async def _pause(w: Any, cid: str, where: str, paused: bool, who: str = "admin") -> Any:
    return await _http(w, who, "POST", f"/team-chats/{cid}/answers/pause",
                       json={"where": where, "paused": paused})


async def _on(w: Any, cid: str, org: str | None = None) -> bool:
    async with _as(w, org) as db:
        return await answers_on(db, cid)


def _policies(w: Any, cid: str) -> int:
    return len(_rows(w.p, w.a, "SELECT 1 FROM team_channel_policies WHERE channel_id = "
                               "CAST(:c AS uuid)", c=cid))


def _policy_row(w: Any, cid: str) -> tuple[Any, ...]:
    return _rows(w.p, w.a, "SELECT group_subject, scope, actions, answers_on_at IS NOT NULL FROM "
                           "team_channel_policies WHERE channel_id = CAST(:c AS uuid)", c=cid)[0]


async def _state(w: Any, cid: str, who: str = "admin") -> Any:
    r = await _http(w, who, "GET", "/team-chats")
    return next(c for c in r.json()["chats"] if c["id"] == cid).get("answers", "no key")


# ── Off, then on ────────────────────────────────────────────────────────────

@_DB_GATE
async def test_the_answers_are_off_until_an_admin_turns_them_on(ans) -> None:
    """Done-when 1 to 3: off by default, and on saves an empty scope."""
    cid = await _link(ans)
    first = await _get(ans, cid)
    assert first.status_code == 200 and first.headers["cache-control"] == "no-store", first.text
    page = first.json()
    assert (page["on"], page["seen"], page["team"]) == (False, None, None)
    assert page["share"] == {"projects": [], "records": {}}
    assert [t["name"] for t in page["teams"] if t["slug"].endswith("fo71b")] == [
        "Operations", "Sales"]
    assert not await _on(ans, cid) and await _state(ans, cid) == "off"

    saved = await _save(ans, cid)
    assert saved.status_code == 200, saved.text
    assert (saved.json()["on"], saved.json()["team"]) == (True, TEAM)
    assert _policy_row(ans, cid) == (f"group:{TEAM}", {}, [], True)
    assert await _on(ans, cid) and await _state(ans, cid) == "on"

    # Off needs no team and no fresh page, and it ends the policy.
    off = await _http(ans, "admin", "POST", f"/team-chats/{cid}/answers", json={"on": False})
    assert off.status_code == 200, off.text
    assert (off.json()["on"], off.json()["seen"], off.json()["team"]) == (False, None, None)
    assert not await _on(ans, cid) and _policies(ans, cid) == 0
    acts = [e for e in ans.audit if "org.team_chat_answers_set" in str(e)]
    assert len(acts) == 2


@_DB_GATE
async def test_no_notice_no_answer(ans) -> None:
    cid = await _link(ans)
    r = await _save(ans, cid, notice_confirmed=False)
    assert (r.status_code, _code(r)) == (422, "no_notice")
    assert not await _on(ans, cid) and _policies(ans, cid) == 0
    # On already: a change of the settings asks for no new notice.
    assert (await _save(ans, cid)).status_code == 200
    assert (await _save(ans, cid, notice_confirmed=False)).status_code == 200
    assert await _on(ans, cid)
    # Off and on again: a new notice.
    assert (await _save(ans, cid, on=False)).status_code == 200
    assert _code(await _save(ans, cid, notice_confirmed=False)) == "no_notice"


@_DB_GATE
async def test_a_policy_row_alone_turns_nothing_on(ans) -> None:
    """The policy route of FO-43b has no notice, so it never means "on"."""
    cid = await _link(ans)
    scope = {"apps": ["projects"], "projects": [ans.project["Atlas"]]}

    async def put(what: dict[str, Any]) -> None:
        async with _as(ans) as db:
            await policy.save_policy(db, cid, group_subject=f"group:{TEAM}", scope=what,
                                     actions=["create_task"] if what else [],
                                     updated_by=_email("admin"))

    await put(scope)
    assert not await _on(ans, cid) and await _state(ans, cid) == "off"
    page = (await _get(ans, cid)).json()
    assert (page["on"], page["team"], page["share"]["projects"]) == (False, None, [])
    # The turn-on shares only what the page showed, and takes no old action.
    assert (await _save(ans, cid, share={"projects": [ans.project["Atlas"]]})).status_code == 200
    assert _policy_row(ans, cid)[2] == []
    # A save of the other writer keeps the answers on. A remove ends them.
    await put({})
    assert await _on(ans, cid)
    async with _as(ans) as db:
        await policy.delete_policy(db, cid)
    assert not await _on(ans, cid)


@_DB_GATE
async def test_a_new_link_starts_off_again(ans) -> None:
    cid = await _link(ans)
    assert (await _save(ans, cid)).status_code == 200
    await _http(ans, "admin", "POST", "/team-chats/whatsapp/unlink", json={"group_id": GROUP_A})
    assert not await _on(ans, cid) and _policies(ans, cid) == 0
    for r in (await _get(ans, cid), await _save(ans, cid, seen=None)):
        assert (r.status_code, _code(r)) == (404, "not_linked")
    assert await _link(ans) == cid
    # A policy that came between the two links is older than the new one.
    _admin(ans.p, ans.a, "INSERT INTO team_channel_policies (organization_id, channel_id, "
                         "group_subject, scope, actions, updated_by, answers_on_at) SELECT "
                         "organization_id, channel_id, :s, '{}', '{}', 'x@example.test', "
                         "linked_at - interval '1 second' FROM team_chat_wa_links WHERE "
                         "channel_id = CAST(:c AS uuid) AND unlinked_at IS NULL",
           c=cid, s=f"group:{TEAM}")
    assert not await _on(ans, cid)
    page = (await _get(ans, cid)).json()
    assert (page["on"], page["team"]) == (False, None)
    assert _code(await _save(ans, cid, notice_confirmed=False)) == "no_notice"
    assert (await _save(ans, cid)).status_code == 200 and await _on(ans, cid)


@_DB_GATE
async def test_the_list_of_the_groups_says_where_an_unlink_ends_the_answers(ans, monkeypatch) -> None:
    """Task 7439. Only for an admin, while the answers are on, and off the flag too."""
    from acb_common import get_settings

    async def listed(who: str = "admin") -> tuple[Any, Any]:
        r = await _http(ans, who, "GET", "/team-chats/whatsapp/groups")
        assert r.status_code == 200, r.text
        row = next((g for g in r.json()["groups"] if g["id"] == GROUP_A), {})
        return row.get("answers_on", "no key"), r.json().get("answers_open", "no key")

    cid = await _link(ans)
    assert await listed() == ("no key", True)
    assert (await _save(ans, cid)).status_code == 200
    assert await listed() == (True, True)
    # A pause is not off: an unlink still ends the settings.
    assert (await _pause(ans, cid, "group", True)).status_code == 200
    assert await listed() == (True, True)
    assert (await _http(ans, "asha", "GET", "/team-chats/whatsapp/groups")).status_code == 403
    monkeypatch.setattr(get_settings(), "team_chats_reply_orgs", "", raising=False)
    assert await listed() == (True, "no key")
    await _http(ans, "admin", "POST", "/team-chats/whatsapp/unlink", json={"group_id": GROUP_A})
    assert await listed() == ("no key", "no key")


# ── What Mira may share ─────────────────────────────────────────────────────

@_DB_GATE
async def test_what_the_team_can_open_is_what_an_admin_can_share(ans) -> None:
    cid = await _link(ans)
    atlas, secret = ans.project["Atlas"], ans.project["Secret"]
    choices = (await _get(ans, cid, team=TEAM)).json()["choices"]
    names = [p["name"] for p in choices["projects"]]
    assert "Atlas" in names and "Secret" not in names and choices["records"] is True
    other = (await _get(ans, cid, team=OTHER)).json()["choices"]
    assert atlas not in [p["id"] for p in other["projects"]] and other["records"] is False

    share = {"projects": [atlas], "records": {"deals": ["amount", "next_step"], "leads": []}}
    r = await _save(ans, cid, share=share)
    assert r.status_code == 200, r.text
    assert r.json()["share"] == share
    assert _policy_row(ans, cid)[1] == {
        "apps": ["projects", "crm"], "projects": [atlas], "crm_kinds": ["deals", "leads"],
        "fields": {"deals": ["amount", "currency", "next_step"], "leads": []}}

    for bad in ({"projects": [secret]}, {"projects": [atlas, secret]}):
        assert _code(await _save(ans, cid, share=bad)) == "team_cannot_open"
    assert _code(await _save(ans, cid, team=OTHER, share=share)) == "team_cannot_open"
    for bad in ({"records": {"deals": ["lost_note"]}}, {"records": {"deals": ["custom"]}},
                {"records": {"tickets": []}}, {"projects": ["x"]}, {"other": 1}):
        assert _code(await _save(ans, cid, share=bad)) == "bad_request", bad
    assert _code(await _save(ans, cid, team="nobody-has-this")) == "no_team"
    for nobody in ("nobody-has-this", "a\x00b"):
        assert _code(await _get(ans, cid, team=nobody)) == "no_team"
    assert (await _get(ans, cid)).json()["share"] == share, "a refused save changes nothing"

    # A project that the team lost leaves the page, and a save does not fail on it.
    _admin(ans.p, ans.a, "DELETE FROM pm_project_grants WHERE project_id = CAST(:pid AS uuid)",
           pid=atlas)
    assert (await _get(ans, cid)).json()["share"]["projects"] == []


@_DB_GATE
async def test_an_old_page_keeps_the_choice_of_part_6(ans) -> None:
    """A save with no ``tasks`` keeps it, and it needs no shared project."""
    cid = await _link(ans)
    share = {"projects": [ans.project["Atlas"]]}
    assert (await _save(ans, cid, share=share)).status_code == 200
    _admin(ans.p, ans.a, "UPDATE team_channel_policies SET actions = ARRAY['create_task'] "
                         "WHERE channel_id = CAST(:c AS uuid)", c=cid)
    assert (await _save(ans, cid, share=share)).status_code == 200
    assert _policy_row(ans, cid)[2] == ["create_task"]
    assert (await _save(ans, cid, share={})).status_code == 200
    assert _policy_row(ans, cid)[1:3] == ({"apps": ["projects"]}, ["create_task"])
    assert (await _save(ans, cid, share={}, tasks=False)).status_code == 200
    assert _policy_row(ans, cid)[1:3] == ({}, [])


@_DB_GATE
async def test_no_save_starts_a_task_choice_while_the_org_has_no_cards(ans, monkeypatch) -> None:
    """Mutation: the save drops ``decisions_allowed`` -> red."""
    cid = await _link(ans)
    monkeypatch.setattr(get_settings(), "decisions_orgs", "", raising=False)
    assert (await _get(ans, cid)).json()["tasks"] is None, "the page hides the choice"
    assert (await _save(ans, cid, tasks=True)).status_code == 200
    assert _policy_row(ans, cid)[2] == []
    monkeypatch.setattr(get_settings(), "decisions_orgs", ans.a, raising=False)
    assert (await _get(ans, cid)).json()["tasks"] is False, "off is the start"
    assert (await _save(ans, cid, tasks=True)).status_code == 200
    assert _policy_row(ans, cid)[2] == ["create_task"]


@_DB_GATE
async def test_an_old_page_never_saves_over_a_newer_one(ans) -> None:
    cid = await _link(ans)
    share = {"projects": [ans.project["Atlas"]]}
    old = (await _save(ans, cid, share=share)).json()["seen"]
    assert (await _save(ans, cid, share={})).status_code == 200
    for seen in (old, None, "x"):
        r = await _save(ans, cid, share=share, seen=seen)
        assert (r.status_code, _code(r)) == (409, "changed")
    assert _policy_row(ans, cid)[1] == {}


# ── Who may, and where ──────────────────────────────────────────────────────

@_DB_GATE
async def test_a_member_who_is_no_admin_sees_and_changes_nothing(ans) -> None:
    """Done-when 4."""
    cid = await _link(ans)
    for r in (await _get(ans, cid, "asha"), await _save(ans, cid, "asha"),
              await _pause(ans, cid, "group", True, "asha")):
        assert (r.status_code, _code(r)) == (403, "not_allowed")
    assert await _state(ans, cid, "asha") == "no key"
    assert not await _on(ans, cid)


@_DB_GATE
async def test_off_the_flag_there_is_nothing(ans, monkeypatch) -> None:
    cid = await _link(ans)
    monkeypatch.setattr(get_settings(), "team_chats_reply_orgs", ans.b, raising=False)
    for who in ("admin", "asha"):
        for r in (await _get(ans, cid, who), await _save(ans, cid, who, seen=None),
                      await _pause(ans, cid, "company", True, who)):
            assert (r.status_code, _code(r)) == (404, "not_found")
    assert await _state(ans, cid) == "no key"


@_DB_GATE
async def test_an_admin_of_b_reaches_no_group_of_a(ans) -> None:
    cid = await _link(ans)
    for r in (await _get(ans, cid, "bea"), await _save(ans, cid, "bea", seen=None),
              await _pause(ans, cid, "group", True, "bea")):
        assert (r.status_code, _code(r)) == (404, "not_linked")
    assert (await _save(ans, cid)).status_code == 200
    assert not await _on(ans, cid, ans.b)
    async with _as(ans, ans.b) as db:
        assert await linked_answers(db, cid) is None
    theirs = await _link(ans, who="bea", readers=("bea",))
    page = (await _get(ans, theirs, "bea")).json()
    assert TEAM not in [t["slug"] for t in page["teams"]] and page["on"] is False
    assert _code(await _get(ans, theirs, "bea", team=TEAM)) == "no_team"


@_DB_GATE
async def test_a_bad_id_and_a_group_of_a_file_are_not_linked(ans) -> None:
    for cid in ("x", "00000000-0000-0000-0000-000000000000"):
        for r in (await _get(ans, cid), await _save(ans, cid, seen=None),
                  await _pause(ans, cid, "group", True)):
            assert (r.status_code, _code(r)) == (404, "not_linked")


@_DB_GATE
async def test_no_refusal_and_no_word_shows_an_id(ans) -> None:
    """Done-when 1: no flag name and no id in a sentence."""
    cid = await _link(ans)
    got = [await _save(ans, cid, share={"projects": [ans.project["Secret"]]}),
           await _save(ans, cid, team="nobody-has-this"), await _save(ans, cid, seen="x"),
           await _save(ans, cid, notice_confirmed=False), await _get(ans, "x")]
    for r in got:
        words = r.json()["detail"]["message"]
        assert not UUID.search(words) and "ORGS" not in words and "group:" not in words, words


# ── The pauses ──────────────────────────────────────────────────────────────

@_DB_GATE
async def test_an_admin_pauses_one_group_or_every_group(ans) -> None:
    """Done-when 5. A pause keeps the settings, and it is not "off"."""
    cid = await _link(ans)
    share = {"projects": [ans.project["Atlas"]], "records": {}}
    assert (await _save(ans, cid, share=share)).status_code == 200
    for where in ("group", "company"):
        r = await _pause(ans, cid, where, True)
        assert r.status_code == 200, r.text
        other = "company" if where == "group" else "group"
        assert r.json()["paused"] == {where: True, other: False}
        assert (r.json()["on"], r.json()["share"]) == (True, share)
        assert await _state(ans, cid) == "paused"
        assert (await _pause(ans, cid, where, True)).status_code == 200, "again changes nothing"
        r = await _pause(ans, cid, where, False)
        assert r.json()["paused"] == {"group": False, "company": False}
        assert await _state(ans, cid) == "on"
    assert len([e for e in ans.audit if "org.team_chat_answers_paused" in str(e)]) == 4
    for bad in ({"where": "all", "paused": True}, {"where": "group"}, {"where": "group",
                "paused": 1}):
        r = await _http(ans, "admin", "POST", f"/team-chats/{cid}/answers/pause", json=bad)
        assert _code(r) == "bad_request", bad


# ── The people ──────────────────────────────────────────────────────────────

@_DB_GATE
async def test_the_list_says_when_mira_waits(ans) -> None:
    """An unknown person or an unknown list means silence, and the admin sees it."""
    cid = await _link(ans)
    assert (await _save(ans, cid)).status_code == 200
    _in_group(ans, {"phone": ASHA, "lid": ASHA_LID}, {"phone": BINA})
    assert (await _post(ans, "refresh", chat_id=cid)).status_code == 200
    assert await _state(ans, cid) == "waiting"
    bina = next(p for p in (await _seen(ans, cid))["people"] if p["phone"] == BINA)
    await _post(ans, "guest", person_id=bina["id"], guest=True)
    assert await _state(ans, cid) == "on"
    # The guest links the number after the mark and leaves: the mark is old.
    _admin(ans.p, ans.a, "INSERT INTO whatsapp_member_links (organization_id, member_email, "
                         "wa_id, status, linked_at) VALUES (CAST(:o AS uuid), :m, :w, "
                         "'revoked', now() + interval '1 second') RETURNING id",
           m=_email("ben"), w=BINA)
    assert await _state(ans, cid) == "waiting"
    _in_group(ans, {"phone": ASHA, "lid": ASHA_LID}, whole=False)
    await _post(ans, "refresh", chat_id=cid)
    assert await _state(ans, cid) == "waiting"


@_DB_GATE
async def test_a_match_shows_the_name_of_the_member(ans) -> None:
    cid = await _link(ans)
    _in_group(ans, {"phone": BINA, "lid": "777000111@lid"})
    await _post(ans, "refresh", chat_id=cid)
    person = (await _seen(ans, cid))["people"][0]
    assert (person["member"], person["member_name"]) == (None, None)
    await _post(ans, "match", person_id=person["id"], member=_email("ben"))
    person = (await _seen(ans, cid))["people"][0]
    assert (person["member"], person["member_name"]) == (_email("ben"), "Ben Member")


# ── What a run reads ────────────────────────────────────────────────────────

@_DB_GATE
async def test_a_run_opens_only_while_the_switch_is_on(ans) -> None:
    """The real ``answers.is_on``, which the other suites of FO-71b replace."""
    cid = await _link(ans)

    async def opens() -> bool:
        async with _as(ans) as db:
            return await open_tag_run(db, cid, "wa_id", ASHA) is not None

    assert not await opens()
    assert (await _save(ans, cid)).status_code == 200
    assert await opens()
    assert (await _save(ans, cid, on=False)).status_code == 200
    assert not await opens()


@_DB_GATE
async def test_an_archived_project_leaves_the_page_and_the_run(ans) -> None:
    cid = await _link(ans)
    atlas = ans.project["Atlas"]
    share = {"projects": [atlas]}
    assert (await _save(ans, cid, share=share)).status_code == 200
    _admin(ans.p, ans.a, "INSERT INTO org_role_permission (role_id, permission) SELECT role_id, "
                         "'feature:projects' FROM user_role WHERE user_id = CAST(:u AS uuid) "
                         "ON CONFLICT DO NOTHING RETURNING role_id", u=ans.uid["owner"])

    async def read() -> set[str]:
        async with _as(ans) as db:
            return set((await channel_read_scope(db, cid, _email("owner"))).projects)

    assert await read() == {atlas}
    _admin(ans.p, ans.a, "UPDATE pm_projects SET archived_at = now() WHERE id = "
                         "CAST(:pid AS uuid) RETURNING id", pid=atlas)
    assert (await _get(ans, cid)).json()["share"]["projects"] == []
    assert await read() == set()
    r = await _save(ans, cid, share=share)
    assert (r.status_code, _code(r)) == (422, "team_cannot_open"), "an old page"


@_DB_GATE
async def test_the_other_writer_leaves_a_linked_group_alone(ans, monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "team_channels_orgs", ans.a, raising=False)
    cid = await _link(ans)
    assert (await _save(ans, cid)).status_code == 200
    r = await _http(ans, "admin", "PUT", f"/admin/team-channels/{cid}/policy", json={
        "group_subject": f"group:{TEAM}",
        "scope": {"apps": ["crm"], "crm_kinds": ["deals"], "fields": {"deals": ["lost_note"]}}})
    assert r.status_code == 409, r.text
    assert _policy_row(ans, cid)[1] == {}


@_DB_GATE
async def test_two_saves_at_one_time_take_turns(ans) -> None:
    cid = await _link(ans)
    seen = (await _save(ans, cid)).json()["seen"]
    share = {"projects": [ans.project["Atlas"]]}
    async with _as(ans) as db:
        # Another admin holds the group, and changes the settings.
        await store.lock_channel(db, cid)
        waits = asyncio.create_task(_save(ans, cid, share=share, seen=seen))
        await asyncio.sleep(0.5)
        assert not waits.done(), "the save waits for the lock"
        await policy.save_policy(db, cid, group_subject=f"group:{TEAM}", scope={}, actions=[],
                                 updated_by=_email("admin"))
        await db.commit()
    r = await waits
    assert (r.status_code, _code(r)) == (409, "changed")
    assert _policy_row(ans, cid)[1] == {}


@_DB_GATE
async def test_the_list_says_when_the_number_is_away_or_a_cap_is_reached(ans) -> None:
    """Done-when 7. A refused answer counts for no cap."""
    cid = await _link(ans)
    assert (await _save(ans, cid)).status_code == 200

    def answered(n: int, state: str, age: str) -> None:
        _admin(ans.p, ans.a,
               "INSERT INTO team_channel_answers (organization_id, channel_id, "
               "message_key, answer_key, state, created_at) SELECT CAST(:o AS uuid), "
               "CAST(:c AS uuid), gen_random_uuid()::text, '3EB0' || "
               "upper(substr(md5(gen_random_uuid()::text), 1, 18)), :st, "
               "now() - CAST(:age AS interval) FROM generate_series(1, :n) RETURNING id",
               c=cid, st=state, age=age, n=n)

    def forget() -> None:
        _admin(ans.p, ans.a, "DELETE FROM team_channel_answers WHERE organization_id = "
                             "CAST(:o AS uuid) RETURNING id")

    try:
        answered(answers.GROUP_CAP, "refused", "1 second")
        answered(answers.GROUP_CAP - 1, "sent", "1 second")
        assert await _state(ans, cid) == "on"
        answered(1, "sent", "1 second")
        assert await _state(ans, cid) == "capped"
        forget()
        answered(answers.ORG_CAP, "sent", "10 minutes")
        assert await _state(ans, cid) == "capped"
    finally:
        forget()
    _admin(ans.p, ans.a, "UPDATE team_chat_wa_devices SET state = 'logged_out' WHERE "
                         "organization_id = CAST(:o AS uuid) RETURNING id")
    assert await _state(ans, cid) == "away"
