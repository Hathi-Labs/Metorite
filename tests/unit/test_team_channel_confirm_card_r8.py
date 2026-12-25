"""FO-71b part 6, FO-76: the card of a request from a linked group (task 5109).

Spec: ``project-docs/specs/whatsapp_assistant_channel.md`` §19.3, FO-71b part 6.
The card is of FO-43c-2 (``test_team_channel_write_as_asker_r8.py``). This suite
holds what a linked WhatsApp group adds: its own flag, the push, and the line
with the link in the group.

R8, on a REAL Postgres as the NOSUPERUSER NOBYPASSRLS role, with a local fake
link service. No number is paired and nothing is sent.

Mutation table (R7). Each row names a mutation and the test that it breaks.

| # | Mutation | Test that fails |
|---|---|---|
| C1 | ``park_act`` asks ``team_channels_allowed`` | ``test_a_request_waits_on_one_card_of_the_asker`` |
| C2 | ``settle_allowed`` asks ``team_channels_allowed`` | ``test_a_yes_makes_the_task_as_the_asker`` |
| C3 | ``_PARKED_SQL`` drops the CASE of the flags | ``test_each_kind_of_channel_asks_its_own_flag`` |
| C4 | ``park_act`` skips ``is_open`` | ``test_a_group_that_an_admin_turned_off_parks_nothing``, ``test_each_kind_of_channel_asks_its_own_flag`` |
| C5 | the line goes before the send check | ``test_the_group_hears_that_it_waits`` |
| C6 | ``_with_waiting`` cuts the line and not the words | ``test_a_long_answer_keeps_its_link`` |
| C8 | ``_PARKED_SQL`` drops the branch of a removed channel | ``test_a_yes_counts_after_the_group_is_removed`` |
| C9 | ``_with_waiting`` skips ``read_act`` | ``test_a_card_that_a_rollback_took_gets_no_line`` |
| C10 | the place is taken after the await | ``test_calls_at_one_time_share_the_limit`` |
| C11 | ``_shown_name`` gives the name as it is | ``test_the_line_takes_one_clean_name`` |
| C12 | the run of a tag holds no task tool | ``test_a_tag_that_asks_for_a_task_makes_a_card`` |
| C13 | a run with a card and no words is ``empty`` | ``test_a_tag_that_asks_for_a_task_makes_a_card`` |
| C15 | a fault after the card ends the run | ``test_a_fault_after_the_card_still_posts_its_line`` |
| C14 | the run holds the tool with no choice of the admin | ``test_a_group_with_no_task_choice_gives_the_run_no_task_tool`` |
| C7 | the subject task is no private task | ``test_the_link_shows_another_member_nothing`` |

Run (real Postgres)::

    bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_team_channel_confirm_card_r8.py -v -rs

Without the database each R8 test SKIPS. A skip is not a pass.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import Iterator
from types import SimpleNamespace
from typing import Any

import httpx
import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.team_chats", reason="gateway not installed")

from acb_auth.access import invalidate as invalidate_access
from acb_common import get_settings
from acb_common.brand import branded
from gateway.routes.team_chats import answer, tag_run
from gateway.team_channel_settle_pass import settle_pass
from gateway.team_channels import acts, answers, run_tools, settle, store
from gateway.team_channels.run_tools import MAX_PARKED, NOT_PARKED_TEXT, PARKED_TEXT
from gateway.team_channels.send_check import NOT_HERE

from tests.unit import _r8_lists as r8_lists
from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_team_channel_unmatched_r8 import grp  # noqa: F401 - a fixture
from tests.unit.test_team_chats_routes_r8 import _http
from tests.unit.test_wa_connect_routes_r8 import _as, _email, ns, wa, world  # noqa: F401
from tests.unit.test_wa_trial_transport import _admin, _bound, _post, _run, _tag, one  # noqa: F401

ASK = "create_task_for_asker"


def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    assert "tests/unit/test_team_channel_confirm_card_r8.py" in r8_lists.must_run()


@pytest.fixture
def card(one, monkeypatch) -> Iterator[Any]:  # noqa: F811 - a fixture
    """The linked group of ``one``. Its admin lets people ask for a task, and
    ``TEAM_CHANNELS_ORGS`` stays off."""
    monkeypatch.setattr(get_settings(), "decisions_orgs", one.a, raising=False)
    monkeypatch.setenv("WORKBENCH_PUBLIC_URL", "https://app.example.test")
    _admin(one.p, one.a, "UPDATE team_channel_policies SET actions = ARRAY['create_task'], "
                         "scope = '{\"apps\": [\"projects\"]}' WHERE channel_id = "
                         "CAST(:c AS uuid) RETURNING channel_id", c=one.cid)
    # The write needs the Projects app, as each write of a person does.
    _admin(one.p, one.a, "INSERT INTO org_role_permission (role_id, permission) SELECT role_id, "
                         "'feature:projects' FROM user_role WHERE user_id = CAST(:u AS uuid) "
                         "ON CONFLICT DO NOTHING RETURNING role_id", u=one.uid["asha"])
    invalidate_access()
    yield one
    _admin(one.p, one.a, "DELETE FROM pm_projects WHERE personal_owner = :e RETURNING id",
           e=_email("asha"))


async def _ask(w: Any, run: Any, title: str = "Call the hauler") -> str:
    async with _bound(w), _as(w) as db:
        return await run.write_tools[ASK](db, title=title, description="")


def _count(w: Any, sql: str, **params: Any) -> int:
    return int(_admin(w.p, w.a, f"SELECT count(*) FROM {sql}", **params)[0][0])


def _made(w: Any, title: str = "Call the hauler") -> int:
    return _count(w, "pm_tasks WHERE title = :t", t=title)


async def _settle(w: Any) -> list[Any]:
    async with _bound(w):
        return await settle_pass(w.a)


async def _yes(w: Any, decision_id: str) -> None:
    r = await _http(w, "asha", "POST", f"/projects/decisions/{decision_id}/answer",
                    json={"answer_key": "yes"})
    assert r.status_code == 200, r.text


@_DB_GATE
async def test_a_request_waits_on_one_card_of_the_asker(card) -> None:
    run = await _run(card)
    assert await _ask(card, run) == PARKED_TEXT
    [act] = run.parked
    assert _made(card) == 0, "nothing is made before the answer"
    [(decider, source, heard)] = _admin(
        card.p, card.a, "SELECT d.decider, d.source, (SELECT count(*) FROM pm_notifications n "
                        "WHERE n.task_id = d.subject_id AND n.kind = 'decision' "
                        "AND n.recipient = d.decider) FROM pm_decisions d "
                        "WHERE d.id = CAST(:d AS uuid)", d=act.decision_id)
    assert (decider, source, heard) == (_email("asha"), "channel", 1)


@_DB_GATE
async def test_the_asker_gets_a_push(card, monkeypatch) -> None:
    """The bell row of the card plans the push. No second path sends one."""
    from gateway.reach import interrupt_push

    planned: list[str] = []

    async def _plan(_db: Any, *, member: str, bell_kind: str, **_kw: Any) -> None:
        planned.append(f"{bell_kind} {member}")

    monkeypatch.setattr(interrupt_push, "plan_bell_push", _plan)
    assert await _ask(card, await _run(card)) == PARKED_TEXT
    assert planned == [f"decision {_email('asha')}"]
    assert "decision" in interrupt_push.PUSHED


@_DB_GATE
async def test_the_group_hears_that_it_waits(card) -> None:
    run = await _run(card)
    await _ask(card, run)
    [act] = run.parked
    assert await _post(card, _tag(card), "I can do that.", run) == ("sent", None)
    [(_org, sent)] = card.svc.posts
    link = f"https://app.example.test/projects?task={act.subject_task_id}&org={card.a}"
    words, _, line = sent["text"].partition("\n\n")
    assert words == "I can do that."
    assert line.endswith(link) and "confirm in " in line.lower()
    assert "hauler" not in sent["text"] and "@" not in line, "no title and no address"
    # Words of the model with that link lose it: only the server adds one.
    other = await _run(card)
    assert await _post(card, _tag(card), f"Done.\nLook: {link}", other) == ("sent", None)
    assert card.svc.posts[-1][1]["text"] == f"Done.\n\n{NOT_HERE}"


@_DB_GATE
async def test_a_long_answer_keeps_its_link(card) -> None:
    run = await _run(card)
    await _ask(card, run)
    assert await _post(card, _tag(card), "x" * (answer.MAX_BODY + 1), run) == ("sent", None)
    sent = card.svc.posts[-1][1]["text"]
    assert len(sent) <= answers.MAX_TEXT
    assert sent.endswith(f"{run.parked[0].subject_task_id}&org={card.a}")


def _cards(w: Any) -> set[str]:
    """The subject tasks of the cards of Asha. Another test can have made one."""
    return {str(r[0]) for r in _admin(
        w.p, w.a, "SELECT subject_id FROM pm_decisions WHERE decider = :e", e=_email("asha"))}


async def _work(w: Any, monkeypatch, tmp_path, text: str) -> list[dict[str, Any]]:
    """The REAL loop and worker on one tag. The model asks for a task, then writes *text*."""
    from tests.unit import _subagent_harness as h

    bodies: list[dict[str, Any]] = []

    class Wire(h.HeaderWire):
        async def __call__(self, request: Any) -> Any:
            await super().__call__(request)
            bodies.append(json.loads(request.content))
            first = len(bodies) == 1
            return httpx.Response(200, json=h.completion(
                calls=[(ASK, '{"title": "Call the hauler"}')]) if first else h.completion(text=text))

    async def yes(asker: str, org: str) -> bool:
        return True

    monkeypatch.setattr(tag_run, "_may_run", yes)
    h.route_worker_runs(monkeypatch, tmp_path, Wire())
    _tag(w)
    async with tenant_engine_scope(w.dsn):
        assert await tag_run.work_org(w.a) == 1
    return bodies


@_DB_GATE
@pytest.mark.parametrize("text", ["It waits for your Yes.", ""])
async def test_a_tag_that_asks_for_a_task_makes_a_card(card, monkeypatch, tmp_path, text) -> None:
    """From the tag to the group. A run with no words still posts the line of its card."""
    before = _cards(card)
    asked, told = await _work(card, monkeypatch, tmp_path, text)
    assert ASK in {f["function"]["name"] for f in asked["tools"]}
    assert tag_run.TASK_RULES.strip() in json.dumps(asked["messages"], ensure_ascii=False).replace(
        "\\n", "\n")
    assert PARKED_TEXT in next(str(m["content"]) for m in told["messages"] if m["role"] == "tool")
    [subject] = _cards(card) - before
    [(_org, sent)] = card.svc.posts
    assert sent["text"].startswith(text) and sent["text"].count("\n") == (2 if text else 0)
    assert sent["text"].endswith(f"task={subject}&org={card.a}")
    assert _made(card) == 0


@_DB_GATE
@pytest.mark.parametrize("fault", ["raises", "slow"])
async def test_a_fault_after_the_card_still_posts_its_line(card, monkeypatch, fault) -> None:
    async def runner(run: Any, _message: str, tools: Any, _run_id: str) -> str:
        assert await next(f for f in tools if f.__name__ == ASK)(title="Call the hauler") == PARKED_TEXT
        if fault == "slow":
            await asyncio.sleep(60)
        raise RuntimeError("no credits")

    async def yes(asker: str, org: str) -> bool:
        return True

    monkeypatch.setattr(tag_run, "_may_run", yes)
    monkeypatch.setattr(tag_run, "RUN_CAP_S", 8.0)
    before = _cards(card)
    _tag(card)
    async with tenant_engine_scope(card.dsn):
        assert await tag_run.work_org(card.a, runner=runner) == 1
    [subject] = _cards(card) - before
    [(_org, sent)] = card.svc.posts
    assert sent["text"].endswith(f"task={subject}&org={card.a}") and "credits" not in sent["text"]


@_DB_GATE
async def test_a_group_with_no_task_choice_gives_the_run_no_task_tool(
        card, monkeypatch, tmp_path) -> None:
    _admin(card.p, card.a, "UPDATE team_channel_policies SET actions = '{}' WHERE channel_id = "
                           "CAST(:c AS uuid) RETURNING channel_id", c=card.cid)
    before = _cards(card)
    asked, _told = await _work(card, monkeypatch, tmp_path, "Ask me in the app.")
    assert ASK not in {f["function"]["name"] for f in asked["tools"]}
    assert "One thing more" not in json.dumps(asked["messages"])
    assert _cards(card) == before
    assert card.svc.posts[-1][1]["text"] == "Ask me in the app."


@_DB_GATE
async def test_the_link_shows_another_member_nothing(card) -> None:
    run = await _run(card)
    await _ask(card, run)
    path = f"/projects/tasks/{run.parked[0].subject_task_id}"
    # The owner of the org holds every permission, and still sees nothing.
    for who in ("nochat", "owner"):
        r = await _http(card, who, "GET", path)
        assert r.status_code == 404, (who, r.text)
        assert "hauler" not in r.text
    assert (await _http(card, "asha", "GET", path)).status_code == 200


@_DB_GATE
async def test_a_yes_makes_the_task_as_the_asker(card) -> None:
    run = await _run(card)
    await _ask(card, run)
    assert await _settle(card) == [], "an open card waits"
    await _yes(card, run.parked[0].decision_id)
    [done] = await _settle(card)
    assert (done.state, done.reason) == ("done", settle.MADE)
    assert _count(card, "pm_tasks WHERE title = 'Call the hauler' AND created_by = :e",
                  e=_email("asha")) == 1


@_DB_GATE
async def test_a_yes_counts_after_the_group_is_unlinked(card) -> None:
    run = await _run(card)
    await _ask(card, run)
    _admin(card.p, card.a, "UPDATE team_chat_wa_links SET unlinked_at = now() WHERE channel_id = "
                           "CAST(:c AS uuid) RETURNING id", c=card.cid)
    await _yes(card, run.parked[0].decision_id)
    assert [s.state for s in await _settle(card)] == ["done"]


@_DB_GATE
@pytest.mark.parametrize("on", ["team_chats_reply_orgs", "team_channels_orgs"])
async def test_a_yes_counts_after_the_group_is_removed(card, monkeypatch, on) -> None:
    run = await _run(card)
    await _ask(card, run)
    async with _as(card) as db:
        assert await store.archive_channel(db, card.cid) is not None
    await _yes(card, run.parked[0].decision_id)
    for flag in ("team_chats_reply_orgs", "team_channels_orgs"):
        monkeypatch.setattr(get_settings(), flag, card.a if flag == on else "", raising=False)
    assert [s.state for s in await _settle(card)] == ["done"]


@_DB_GATE
async def test_a_card_that_a_rollback_took_gets_no_line(card) -> None:
    run = await _run(card)
    with pytest.raises(RuntimeError):
        async with _bound(card), _as(card) as db:
            assert await run.write_tools[ASK](db, title="Lost", description="") == PARKED_TEXT
            raise RuntimeError("the commit failed")
    assert await _post(card, _tag(card), "I can do that.", run) == ("sent", None)
    assert card.svc.posts[-1][1]["text"] == "I can do that."


async def test_calls_at_one_time_share_the_limit(monkeypatch) -> None:
    act = acts.ParkedAct("a", "d", "t", "p", "w")

    async def _slow(*_a: Any, **_k: Any) -> Any:
        await asyncio.sleep(0.01)
        return act

    monkeypatch.setattr(acts, "park_act", _slow)
    monkeypatch.setattr(run_tools, "write_tool_admitted", lambda *_a: True)
    run = SimpleNamespace(parked=[], parking=0)
    said = await asyncio.gather(*(run_tools.create_task_for_asker(None, run=run, title="x")
                                  for _ in range(MAX_PARKED * 3)))
    assert said.count(PARKED_TEXT) == len(run.parked) == MAX_PARKED


@_DB_GATE
async def test_each_kind_of_channel_asks_its_own_flag(card, monkeypatch) -> None:
    """The flag of the other channels opens no card of a linked group."""
    run = await _run(card)
    await _ask(card, run)
    await _yes(card, run.parked[0].decision_id)
    s = get_settings()
    monkeypatch.setattr(s, "team_channels_orgs", card.a, raising=False)
    monkeypatch.setattr(s, "team_chats_reply_orgs", "", raising=False)
    assert settle.settle_allowed(card.a)
    assert await _settle(card) == [] and _made(card) == 0
    assert await _ask(card, run, "Another") == NOT_PARKED_TEXT
    monkeypatch.setattr(s, "team_channels_orgs", "", raising=False)
    assert not settle.settle_allowed(card.a)
    monkeypatch.setattr(s, "team_chats_reply_orgs", card.a, raising=False)
    assert [r.state for r in await _settle(card)] == ["done"]


@_DB_GATE
async def test_a_group_that_an_admin_turned_off_parks_nothing(card) -> None:
    run = await _run(card)
    card.on = False
    assert await _ask(card, run) == NOT_PARKED_TEXT
    assert run.parked == [] and _count(card, "team_channel_acts WHERE channel_id = "
                                             "CAST(:c AS uuid)", c=card.cid) == 0


@_DB_GATE
async def test_one_run_parks_only_a_few_cards(card) -> None:
    run = await _run(card)
    said = [await _ask(card, run, f"Task {n}") for n in range(MAX_PARKED + 1)]
    assert said == [PARKED_TEXT] * MAX_PARKED + [NOT_PARKED_TEXT]


def test_the_line_takes_one_clean_name(monkeypatch) -> None:
    monkeypatch.setenv("WORKBENCH_PUBLIC_URL", "https://app.example.test")
    act = acts.ParkedAct("a", "d", "11111111-1111-1111-1111-111111111111", "p", "w")
    line = acts.waiting_line("Asha\n\nRao " + "x" * 200, act, "org-1")
    assert line.startswith("Asha Rao x") and "\n" not in line
    assert len(line.split(", confirm")[0]) <= acts.NAME_MAX
    for bad in ("", "ben@acme.example", "*URGENT* evil.example/login", "Go to evil.example",
                "evil*.com", "evil\u200b.com", "x.com", "evil-x.com",
                "evil.c\u034fom", "evil.\ufe0fcom", "x.\u092d\u093e\u0930\u0924", "10.0.0.1", "1. ",
                "Asha 9800000003", "Asha +91 98000-00003",
                "Asha \u2468\u2467\u24ea\u24ea\u24ea\u24ea\u2462", "Asha \u2079\u2078\u2070\u2070\u2070\u2070\u00b3"):
        assert acts.waiting_line(bad, act, "org-1").startswith(
            f"Confirm in {branded('Metorite')}: "), bad
    for name, shown in (("*Asha* _Rao_", "Asha Rao"), ("Asha\u202e Rao", "Asha Rao"),
                        ("- Asha", "Asha"), ("1. Asha", "Asha"), ("Asha 2", "Asha 2"),
                        ("A.P.J. O\u2019Neil-Rao", "A.P.J. O\u2019Neil-Rao"),
                        ("\u0935\u093f\u091c\u092f", "\u0935\u093f\u091c\u092f")):
        assert acts.waiting_line(name, act, "org-1").startswith(f"{shown}, confirm"), name
