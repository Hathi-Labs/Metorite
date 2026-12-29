"""The tools of Mira's answers with the real gateway and database (task 6764).

Spec: ``project-docs/specs/whatsapp_assistant_channel.md`` §19.3. The hermetic half, with
the hold and the cards, is ``test_whatsapp_answer_tools.py``. Here each request of a tool
goes to the real gateway app under FORCE RLS, with a local fake link service. No message
leaves the machine.

Mutation table (R7).

| # | Mutation | Test that fails |
|---|---|---|
| M1 | the tool sends another shape than the route takes | ``test_an_admin_runs_a_group_from_the_chat`` |
| M2 | a tool reads with no check of the right | ``test_a_member_who_is_no_admin_gets_nothing`` |

Run (real Postgres)::

    bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_whatsapp_answer_tools_r8.py -v -rs

Without the database each R8 test SKIPS. A skip is not a pass.
"""

from __future__ import annotations

from typing import Any

import pytest

pytest.importorskip("agent_framework", reason="MAF not installed")
pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.team_chats", reason="gateway not installed")

from acb_skills import tool_packs as tp
from acb_skills.write_artifact import artifact_context
from orchestrator import _tool_injection as ti

from tests.unit import _r8_lists as r8_lists
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401 (fixtures)
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_team_channel_unmatched_r8 import (  # noqa: F401 (a fixture)
    ASHA,
    ASHA_LID,
    BINA,
    _in_group,
    _link,
    grp,
)
from tests.unit.test_team_chats_pack_r8 import _run, gateway  # noqa: F401 (a fixture)
from tests.unit.test_team_chats_reply_settings_r8 import (  # noqa: F401 (a fixture)
    _on,
    _policy_row,
    ans,
)
from tests.unit.test_team_chats_routes_r8 import _email, ns, world  # noqa: F401 (fixtures)
from tests.unit.test_wa_connect_routes_r8 import TITLE, wa  # noqa: F401 (a fixture)
from tests.unit.test_whatsapp_group_tools_r8 import _directory_engine, cards  # noqa: F401

PACK = "whatsapp-answers"


def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    assert "tests/unit/test_whatsapp_answer_tools_r8.py" in r8_lists.must_run()


async def _ask(w: Any, email: str, name: str, /, **args: Any) -> Any:
    """One call through the real pack, in a chat of the member *email*."""
    more = {tp.PACK_RUN_KEY: "key", "chat_marked": False, "batch_thread": False,
            "no_egress": False, "covered_chain": False}
    async with _run(w, email, "", **more):
        build = await ti._pack_tools(PACK, artifact_context())
        return await next(t for t in build.tools if t.__name__ == name)(**args)


@_DB_GATE
async def test_an_admin_runs_a_group_from_the_chat(ans, gateway, cards) -> None:  # noqa: F811
    cid = await _link(ans)
    out = await _ask(ans, "admin", "set_whatsapp_answers", group=TITLE, on=True, team="Sales",
                     projects=["Atlas"], records=["Deals: Next step"])
    assert out["ok"] is True, out
    assert "The notice: Our AI, Mira, reads this group" in cards[0]
    assert await _on(ans, cid)
    assert _policy_row(ans, cid)[1] == {
        "apps": ["projects", "crm"], "projects": [ans.project["Atlas"]], "crm_kinds": ["deals"],
        "fields": {"deals": ["next_step"]}}
    read = await _ask(ans, "admin", "whatsapp_answers", group=TITLE)
    assert "Atlas" in read["groups"] and "Deals: the name, next step" in read["groups"], read

    assert (await _ask(ans, "admin", "pause_whatsapp_answers", paused=True))["ok"] is True
    assert '"state":"paused"' in (await _ask(ans, "admin", "whatsapp_answers"))["groups"]
    assert (await _ask(ans, "admin", "pause_whatsapp_answers", paused=False))["ok"] is True
    assert (await _ask(ans, "admin", "set_whatsapp_answers", group=TITLE, on=False))["ok"] is True
    assert not await _on(ans, cid)


@_DB_GATE
async def test_an_admin_says_who_a_person_is(ans, gateway, cards) -> None:  # noqa: F811
    cid = await _link(ans)
    _in_group(ans, {"phone": ASHA, "lid": ASHA_LID}, {"phone": BINA, "lid": "777000111@lid"})
    seen = await _ask(ans, "admin", "whatsapp_people", group=cid, ask_again=True)
    assert seen["ok"] is True and BINA not in seen["groups"] and '"not_known":1' in seen["groups"]
    pid = next(p["id"] for p in await _persons(ans) if p["phone"] == BINA)
    for who, more, now in (("member", {"member": _email("ben")}, "matched by an admin"),
                           ("not known", {}, '"is":"not known"'), ("guest", {}, '"is":"a guest"')):
        out = await _ask(ans, "admin", "say_who_is", person_id=pid, who=who, **more)
        assert out["ok"] is True, (who, out)
        assert now in (await _ask(ans, "admin", "whatsapp_people"))["groups"], who


async def _persons(w: Any) -> list[dict[str, Any]]:
    from tests.unit.test_team_chats_routes_r8 import _http

    r = await _http(w, "admin", "GET", "/team-chats/people")
    return [p for g in r.json()["groups"] for p in g["people"]]


@_DB_GATE
async def test_a_member_who_is_no_admin_gets_nothing(ans, gateway, cards) -> None:  # noqa: F811
    cid = await _link(ans)
    pid = (await _persons(ans))[0]["id"]
    for name, args in (("whatsapp_answers", {}), ("whatsapp_people", {}),
                       ("set_whatsapp_answers", {"group": TITLE, "on": True, "team": "Sales"}),
                       ("pause_whatsapp_answers", {"paused": True}),
                       ("say_who_is", {"person_id": pid, "who": "guest"})):
        out = await _ask(ans, "asha", name, **args)
        assert out["ok"] is False and "Only an admin" in out["error"], (name, out)
        assert TITLE not in repr(out)
    assert not cards and not await _on(ans, cid)
