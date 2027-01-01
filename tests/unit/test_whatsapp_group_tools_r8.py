"""TC-WA-3b: the WhatsApp group tools with the real gateway and database (task 6231).

Spec: ``project-docs/specs/team_chats.md`` §7.12.7. The hermetic half, with the hold
and the cards, is ``test_whatsapp_group_tools.py``. Here each request of a tool goes
to the real gateway app under FORCE RLS, with the fake link service of
``test_wa_connect_routes_r8.py``. No message leaves the machine.

Mutation table (R7).

| # | Mutation | Test that fails |
|---|---|---|
| M1 | ``kept_groups`` reads each org | ``test_a_link_again_names_the_readers_of_before`` |
| M2 | ``kept_groups`` gives a group with an open link | ``test_a_link_again_names_the_readers_of_before`` |
| M3 | the route drops ``kept_channel_id`` | ``test_a_link_again_names_the_readers_of_before`` |
| M4 | the list of the groups never gives ``files_on`` | ``test_both_cards_name_the_files_on_the_flag`` |

Run (real Postgres)::

    bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_whatsapp_group_tools_r8.py -v -rs

Without the database each R8 test SKIPS, and the run reads green. A skip is not a pass.
"""

from __future__ import annotations

from typing import Any

import pytest

pytest.importorskip("agent_framework", reason="MAF not installed")
pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.team_chats", reason="gateway not installed")

from acb_skills import ask_tools
from acb_skills import tool_packs as tp
from acb_skills.write_artifact import artifact_context
from orchestrator import _tool_injection as ti

from tests.unit import _r8_lists as r8_lists
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401 (fixtures)
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_team_chats_pack_r8 import _run, _used, gateway  # noqa: F401 (a fixture)
from tests.unit.test_team_chats_routes_r8 import (  # noqa: F401 (fixtures)
    _count,
    _email,
    _group,
    _rows,
    ns,
    world,
)
from tests.unit.test_wa_connect_routes_r8 import (  # noqa: F401 (a fixture)
    GROUP_A,
    GROUP_B,
    TITLE,
    _link_body,
    _post,
    seed_files,
    wa,
)

PACK = "whatsapp-groups"


def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    assert "tests/unit/test_whatsapp_group_tools_r8.py" in r8_lists.must_run()


@pytest.fixture
def cards(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    seen: list[str] = []

    async def card(title: str, detail: str = "", context: str = "", **_kw: Any) -> bool:
        seen.append(context)
        return True

    monkeypatch.setattr(ask_tools, "request_confirmation", card)
    monkeypatch.setattr(ask_tools, "confirmation_channel_open", lambda: True, raising=False)
    return seen


@pytest.fixture(autouse=True)
def _directory_engine(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> Any:
    """``GET /chat/directory`` reads through the sync engine of ``acb_graph``. It
    gets the app role of the promoted database here, so FORCE RLS holds."""
    if "wa" not in request.fixturenames:
        yield
        return
    from acb_graph import db as graph_db
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    engine = create_engine(request.getfixturevalue("wa").dsn, future=True)
    factory = sessionmaker(bind=engine, expire_on_commit=False, future=True)
    monkeypatch.setattr(graph_db, "_session_factory", lambda: factory)
    yield
    engine.dispose()


async def _ask(w: Any, who: str, name: str, sid: str = "", **args: Any) -> tuple[Any, str]:
    """One call through the real pack, in a chat of *who*."""
    more = {tp.PACK_RUN_KEY: "key", "chat_marked": False, "batch_thread": False,
            "no_egress": False, "covered_chain": False}
    async with _run(w, who, sid, **more) as chat:
        build = await ti._pack_tools(PACK, artifact_context())
        tool = next(t for t in build.tools if t.__name__ == name)
        return await tool(**args), chat


@_DB_GATE
async def test_an_admin_lists_links_and_unlinks_in_one_chat(wa, gateway, cards) -> None:  # noqa: F811
    wa.svc.connect(wa.a, "Shop", (GROUP_A, TITLE), (GROUP_B, "Other"))
    listed, sid = await _ask(wa, "admin", "whatsapp_groups")
    assert listed["ok"] is True and TITLE in listed["groups"] and listed["total"] == 2
    assert not _used(wa, sid), "the list reads no message, so it marks no chat"
    out, _ = await _ask(wa, "admin", "link_whatsapp_group", sid, group=TITLE,
                        readers=[_email("asha")], keep="30 days")
    assert out["ok"] is True, out
    assert _email("asha") in cards[0]
    assert _count(wa, "team_chat_wa_links") == 1
    assert _rows(wa.p, wa.a, "SELECT keep_days FROM team_channels "
                             "WHERE organization_id = CAST(:o AS uuid)") == [(30,)]
    assert [e.action for e in wa.audit if "team_chat_linked" in e.action]
    out, _ = await _ask(wa, "admin", "unlink_whatsapp_group", sid, group=TITLE)
    assert out["ok"] is True, out
    assert "photos" not in "".join(cards), "off TEAM_CHATS_FILES_ORGS"
    assert _count(wa, "team_chat_wa_links", where="unlinked_at IS NULL") == 0
    assert _count(wa, "team_channels", where="state = 'active'") == 1
    assert not [p for p in gateway.paths if p.endswith(("/whatsapp", "/connect", "/disconnect"))]


@_DB_GATE
async def test_both_cards_name_the_files_on_the_flag(
    wa, gateway, cards, monkeypatch,  # noqa: F811
) -> None:
    from acb_common import get_settings

    monkeypatch.setattr(get_settings(), "team_chats_files_orgs", wa.a, raising=False)
    wa.svc.connect(wa.a, "Shop", (GROUP_A, TITLE))
    out, sid = await _ask(wa, "admin", "link_whatsapp_group", group=TITLE,
                          readers=[_email("asha")])
    assert out["ok"] is True, out
    assert "We keep the messages, the photos and the files." in cards[0]
    # The card of an unlink reads the files that exist, also after the org left the flag.
    [(chat,)] = _rows(wa.p, wa.a, "SELECT id::text FROM team_channels "
                                  "WHERE organization_id = CAST(:o AS uuid)")
    seed_files(wa, wa.a, chat, 3)
    monkeypatch.setattr(get_settings(), "team_chats_files_orgs", "", raising=False)
    out, _ = await _ask(wa, "admin", "unlink_whatsapp_group", sid, group=TITLE)
    assert out["ok"] is True, out
    assert "The 3 photos and files that the number brought to the group are deleted." in cards[1]
    assert _count(wa, "team_channel_files") == 0


@_DB_GATE
async def test_a_member_who_is_not_an_admin_gets_no_title_and_no_card(wa, gateway, cards) -> None:  # noqa: F811
    wa.svc.connect(wa.a, "Shop", (GROUP_A, TITLE))
    for name, args in (("whatsapp_groups", {}),
                       ("link_whatsapp_group", {"group": TITLE, "readers": [_email("asha")]}),
                       ("unlink_whatsapp_group", {"group": TITLE})):
        out, _ = await _ask(wa, "asha", name, **args)
        assert out["ok"] is False and "Only an admin" in out["error"], (name, out)
        assert TITLE not in repr(out)
    assert not cards and _count(wa, "team_channels") == 0


@_DB_GATE
async def test_a_link_again_names_the_readers_of_before(wa, gateway, cards) -> None:  # noqa: F811
    wa.svc.connect(wa.a, "Shop", (GROUP_A, TITLE))
    wa.svc.connect(wa.b, "Shop B", (GROUP_A, TITLE))
    base = "/groups"

    async def kept(who: str) -> Any:
        from tests.unit.test_wa_connect_routes_r8 import _get

        [row] = (await _get(wa, who, base)).json()["groups"]
        return row["kept_channel_id"]

    first = (await _post(wa, "admin", "/link", _link_body(readers=("ben",)))).json()["chat"]
    assert await kept("admin") is None, "an open link is no kept group"
    assert (await _post(wa, "admin", "/unlink", {"group_id": GROUP_A})).status_code == 200
    assert await kept("admin") == first["id"]
    out, _ = await _ask(wa, "admin", "link_whatsapp_group", group=TITLE,
                        readers=[_email("asha")], keep="1 year")
    assert out["ok"] is True, out
    assert _email("ben") in cards[0] and _email("asha") in cards[0]
    assert "Messages are kept for 90 days." in cards[0], "the period of before stays"
    assert out["open"] == f"/team-chats/{first['id']}"
    assert _count(wa, "team_channel_readers") == 2
    assert _rows(wa.p, wa.a, "SELECT keep_days FROM team_channels")[0][0] == 90, "the store too"


@_DB_GATE
async def test_a_kept_group_of_another_org_is_not_here(wa, gateway, cards) -> None:  # noqa: F811
    from tests.unit.test_wa_connect_routes_r8 import _get

    wa.svc.connect(wa.a, "Shop", (GROUP_A, TITLE))
    wa.svc.connect(wa.b, "Shop B", (GROUP_A, TITLE))
    assert (await _post(wa, "admin", "/link", _link_body())).status_code == 200
    assert (await _post(wa, "admin", "/unlink", {"group_id": GROUP_A})).status_code == 200
    [row] = (await _get(wa, "bea", "/groups")).json()["groups"]
    assert row["kept_channel_id"] is None and row["linked"] is False


@_DB_GATE
async def test_a_group_from_a_file_joins_its_history(wa, gateway, cards) -> None:  # noqa: F811
    chat = await _group(wa, "ben", title=TITLE, keep_days=30)
    wa.svc.connect(wa.a, "Shop", (GROUP_A, TITLE))
    out, _ = await _ask(wa, "admin", "link_whatsapp_group", group=TITLE,
                        readers=[_email("asha")])
    assert out["ok"] is True and out["open"] == f"/team-chats/{chat}", out
    assert "history from a file" in cards[0] and _email("ben") in cards[0]
    assert _count(wa, "team_channels") == 1
