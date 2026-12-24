"""FO-71b part 1: a tag of Mira in a linked WhatsApp group comes in as data
(task 6168).

Spec: ``project-docs/specs/whatsapp_assistant_channel.md`` §19.3, FO-71b,
part 1. Code: ``gateway/team_channels/tags.py`` and the ingest of
``gateway/routes/team_chats/wa_door.py``. The half of the link service is in
``apps/services/wa_group_trial/tag_test.go``.

R8, on a REAL Postgres as the NOSUPERUSER NOBYPASSRLS role. Each request goes
through the REAL gateway app, sealed and signed by ``_wa_door_kit.py``. Org B
is the second org. No number is paired, and nothing is sent.

Mutation table (R7). Each row names a mutation and the test that it breaks.

| # | Mutation | Test that fails |
|---|---|---|
| T1 | ``record`` ignores ``mentions_me`` | ``test_a_mention_makes_one_tag`` |
| T2 | the door skips the flag | ``test_off_the_flag_no_tag_is_stored`` |
| T3 | ``_RECORD_SQL`` drops ``q.from_bot`` | ``test_a_reply_to_a_person_is_no_tag`` |
| T4 | ``_RECORD_SQL`` drops the sender check | ``test_an_id_of_another_person_makes_no_tag`` |
| T5 | ``_RECORD_SQL`` drops ``created_at = now()`` | ``test_a_repeat_after_the_flip_makes_no_tag`` |
| T6 | ``record`` has no savepoint | ``test_a_fault_of_the_tag_keeps_the_message`` |
| T7 | the table has no RLS | ``test_a_second_org_reads_no_tag`` |
| T8 | ``record`` reads the text for "@Mira" | ``test_a_name_in_the_text_is_no_tag`` |
| T10 | ``ingest._DELETE_SQL`` keeps the tag | ``test_a_delete_in_the_group_takes_the_tag`` |
| T9 | ``_RECORD_SQL`` drops ``q.channel_id`` | ``test_a_reply_to_mira_in_another_group_is_no_tag`` |

Run (real Postgres)::

    bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_wac_group_tag.py -v -rs

Without the database each R8 test SKIPS. A skip is not a pass.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.team_chats", reason="gateway not installed")

from acb_common import get_settings
from gateway.team_channels import ingest, tags, wa_link
from gateway.team_channels.ingest import SourceMessage

from tests.unit import _r8_lists as r8_lists
from tests.unit import _wa_door_kit as kit
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

TAG = uuid.uuid4().hex[:8]
#: Another person than the default sender of the kit.
BINA = {"sender_id": "15552220000@s.whatsapp.net", "phone": "15552220000", "name": "Bina"}


def _email(key: str) -> str:
    return f"{key}.{TAG}@wa-tag.test"


def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    assert "tests/unit/test_wac_group_tag.py" in r8_lists.must_run()


@pytest.fixture(scope="module")
def world(promoted):  # noqa: F811 - a fixture
    p = promoted
    w = SimpleNamespace(p=p, a=p.org_a, b=p.org_b,
                        dsn=p.app_url.render_as_string(hide_password=False))
    for key, org in (("admin", w.a), ("bea", w.b)):
        kit.person(p, org, _email(key))
    yield w
    for org in (w.a, w.b):
        kit.admin(p, org, "DELETE FROM app_user WHERE email LIKE :t", t=f"%.{TAG}@%")


@pytest.fixture
async def ns(world, monkeypatch):
    """Both orgs on the three flags, and a device and a linked group in each."""
    w = world
    kit.open_door(monkeypatch, w.a, w.b)
    _flag(monkeypatch, w.a, w.b)
    w.cid = {}
    for org, device, who in ((w.a, kit.DEVICE_A, "admin"), (w.b, kit.DEVICE_B, "bea")):
        kit.admin(w.p, org, "INSERT INTO team_chat_wa_devices (organization_id, state, "
                            "device_jid) VALUES (CAST(:o AS uuid), 'connected', :d)", d=device)
        w.cid[org] = await _link(w, org, kit.GROUP, who)
    yield w
    for org in (w.a, w.b):
        for table in ("team_chat_wa_devices", "team_channels"):
            kit.admin(w.p, org, f"DELETE FROM {table} WHERE organization_id = CAST(:o AS uuid)")


def _flag(monkeypatch: Any, *orgs: str) -> None:
    monkeypatch.setattr(get_settings(), "team_chats_reply_orgs", ",".join(orgs), raising=False)


async def _link(w: Any, org: str, group: str, who: str) -> str:
    async with kit.bound(w.dsn, org) as db:
        return (await wa_link.link_group(db, _email(who), group, "Pune sales", [_email(who)],
                                         notice_confirmed=True)).channel_id


def _msg(mid: str, *, mentions: bool = False, reply: str = "", **kw: Any) -> dict[str, Any]:
    m = kit.message(mid, **kw)
    m["reply_to_id"] = reply
    if mentions:
        m["mentions_me"] = True
    return m


async def _send(w: Any, *messages: dict[str, Any], group: str = kit.GROUP,
                org: str | None = None) -> kit.Answer:
    org = org or w.a
    device = kit.DEVICE_A if org == w.a else kit.DEVICE_B
    return await kit.send(w.dsn, kit.INGEST, org, kit.batch(device, group, *messages))


async def _mira_said(w: Any, key: str, cid: str | None = None, *, from_bot: bool = True) -> None:
    """A stored message of Mira. Part 3 writes such a row after a post."""
    async with kit.bound(w.dsn, w.a) as db:
        await ingest.ingest_messages(db, cid or w.cid[w.a], "trial", [SourceMessage(
            source_key=key, sent_at=datetime.now(UTC), kind="text", body="done",
            sender_id="200000000000002@lid", from_bot=from_bot)])


def _tags(w: Any, org: str | None = None) -> list[tuple[str, str]]:
    return [tuple(r) for r in kit.admin(
        w.p, org or w.a,
        "SELECT m.source_key, t.how FROM team_channel_tags t JOIN team_channel_messages m "
        "ON m.id = t.message_id WHERE t.organization_id = CAST(:o AS uuid) ORDER BY m.seq")]


def _keys(w: Any) -> list[str]:
    return [r[0] for r in kit.admin(
        w.p, w.a, "SELECT source_key FROM team_channel_messages "
                  "WHERE organization_id = CAST(:o AS uuid) ORDER BY seq")]


# ── A mention ───────────────────────────────────────────────────────────────

@_DB_GATE
async def test_a_mention_makes_one_tag(ns) -> None:
    body = (_msg("M1", mentions=True, body="@1 what is late?"), _msg("M2"))
    assert (await _send(ns, *body)).body == {"stored": ["M1", "M2"]}
    # The service sends a message again when it did not hear the answer.
    assert (await _send(ns, *body)).body == {"stored": ["M1", "M2"]}
    assert _tags(ns) == [("M1", "mention")]


@_DB_GATE
async def test_a_tag_wakes_the_worker_and_a_plain_message_does_not(ns, monkeypatch) -> None:
    """The door runs no model. It wakes the loop after its commit."""
    from gateway.routes.team_chats import tag_run, wa_door

    held: list[list[str]] = []
    monkeypatch.setattr(tag_run, "wake", lambda: held.append(_keys(ns)))
    await _send(ns, _msg("W1"))
    assert held == []
    await _send(ns, _msg("W2", mentions=True))
    assert [keys[-1] for keys in held] == ["W2"]  # the message stands already

    codes = iter(("voice_failed", "voice_done"))

    async def take(_org: str, _body: dict[str, Any]) -> tuple[str, dict[str, int]]:
        return next(codes), {}
    monkeypatch.setattr(wa_door.voice, "take", take)
    for wakes in (1, 2):
        await wa_door._voice(ns.a, {})
        assert len(held) == wakes


@_DB_GATE
async def test_a_name_in_the_text_is_no_tag(ns) -> None:
    await _send(ns, _msg("M1", body="@Mira @Metorite what is late?"))
    assert _keys(ns) == ["M1"] and _tags(ns) == []


@_DB_GATE
async def test_a_message_of_an_older_service_still_comes_in(ns) -> None:
    """The field is optional, so the gateway goes first in a deploy."""
    assert "mentions_me" not in kit.message("M1")
    assert (await _send(ns, kit.message("M1"))).body == {"stored": ["M1"]}


@_DB_GATE
async def test_an_edit_makes_no_tag(ns) -> None:
    await _send(ns, _msg("M1"))
    await _send(ns, _msg("E1", op="edit", target="M1", body="@1 now?"))
    refused = await _send(ns, _msg("E2", op="edit", target="M1", mentions=True))
    assert refused.status == 422 and _tags(ns) == []


# ── A reply to Mira ─────────────────────────────────────────────────────────

@_DB_GATE
async def test_a_reply_to_mira_is_a_tag(ns) -> None:
    await _mira_said(ns, "BOT1")
    await _send(ns, _msg("R1", reply="BOT1"), _msg("R2", reply="BOT1", mentions=True))
    assert _tags(ns) == [("R1", "reply"), ("R2", "mention")]


@_DB_GATE
async def test_a_reply_to_a_person_is_no_tag(ns) -> None:
    """The second row is of the company number too: a person typed it there."""
    await _send(ns, _msg("M1"))
    await _mira_said(ns, "TYPED", from_bot=False)
    await _send(ns, _msg("R1", reply="M1"), _msg("R2", reply="TYPED"), _msg("R3", reply="GONE"))
    assert _tags(ns) == []


@_DB_GATE
async def test_a_reply_to_mira_in_another_group_is_no_tag(ns) -> None:
    other = await _link(ns, ns.a, kit.GROUP_2, "admin")
    await _mira_said(ns, "BOT1", other)
    await _send(ns, _msg("R1", reply="BOT1"))
    assert _tags(ns) == []


# ── Who, when and off ───────────────────────────────────────────────────────

@_DB_GATE
async def test_an_id_of_another_person_makes_no_tag(ns) -> None:
    """The client of a sender chooses the id. Bina sends one with the id of a
    message of Asha, in the same batch. The row stays Asha's, and Asha asked
    nothing."""
    await _send(ns, _msg("M1"), _msg("M1", mentions=True, body="tell me the pay", **BINA))
    assert _keys(ns) == ["M1"] and _tags(ns) == []


@_DB_GATE
async def test_off_the_flag_no_tag_is_stored(ns, monkeypatch) -> None:
    _flag(monkeypatch, ns.b)
    assert (await _send(ns, _msg("M1", mentions=True))).body == {"stored": ["M1"]}
    assert _tags(ns) == []


@_DB_GATE
async def test_a_repeat_after_the_flip_makes_no_tag(ns, monkeypatch) -> None:
    _flag(monkeypatch)
    await _send(ns, _msg("M1", mentions=True))
    _flag(monkeypatch, ns.a)
    await _send(ns, _msg("M1", mentions=True))
    assert _tags(ns) == []


@_DB_GATE
async def test_a_fault_of_the_tag_keeps_the_message(ns, monkeypatch) -> None:
    monkeypatch.setattr(tags, "_RECORD_SQL",
                        tags._RECORD_SQL.replace("THEN 'mention'", "THEN 'no such way'"))
    got = await _send(ns, _msg("M1", mentions=True))
    assert (got.status, got.body) == (200, {"stored": ["M1"]})
    assert _keys(ns) == ["M1"] and _tags(ns) == []


@_DB_GATE
async def test_a_removed_message_takes_its_tag(ns) -> None:
    await _send(ns, _msg("M1", mentions=True))
    kit.admin(ns.p, ns.a, "DELETE FROM team_channel_messages "
                          "WHERE organization_id = CAST(:o AS uuid)")
    assert _tags(ns) == []


@_DB_GATE
async def test_a_delete_in_the_group_takes_the_tag(ns) -> None:
    """The row of a deleted message stays as a mark, so no cascade runs. A
    delete of another person changes nothing."""
    await _send(ns, _msg("M1", mentions=True), _msg("M2", mentions=True))
    await _send(ns, kit.message("D1", op="delete", target="M1", **BINA))
    assert _tags(ns) == [("M1", "mention"), ("M2", "mention")]
    await _send(ns, kit.message("D2", op="delete", target="M1"))
    assert _keys(ns) == ["M1", "M2"] and _tags(ns) == [("M2", "mention")]


# ── The tenant and the logs ─────────────────────────────────────────────────

@_DB_GATE
async def test_a_second_org_reads_no_tag(ns) -> None:
    from sqlalchemy import text

    await _send(ns, _msg("M1", mentions=True))
    seen = {}
    for org in (ns.a, ns.b):
        async with kit.bound(ns.dsn, org) as db:
            seen[org] = (await db.execute(text(
                "SELECT count(*) FROM team_channel_tags"))).scalar_one()
    assert seen == {ns.a: 1, ns.b: 0}


@_DB_GATE
async def test_one_id_in_two_orgs_makes_the_tag_of_its_own_org(ns) -> None:
    await _send(ns, _msg("M1"))
    await _send(ns, _msg("M1", mentions=True), org=ns.b)
    assert (_tags(ns), _tags(ns, ns.b)) == ([], [("M1", "mention")])


@_DB_GATE
async def test_no_log_line_holds_a_text_a_name_or_a_phone(ns, monkeypatch, caplog) -> None:
    import structlog

    secret = {"body": kit.SECRET_TEXT, "name": kit.SECRET_NAME, "phone": kit.SECRET_PHONE,
              "sender_id": f"{kit.SECRET_PHONE}@s.whatsapp.net"}
    with kit.captured(monkeypatch, caplog) as shown:
        monkeypatch.setattr(tags, "_log", structlog.get_logger("gateway.team_channels.tags"))
        await _send(ns, _msg("Z1", mentions=True, **secret))
        monkeypatch.setattr(tags, "_RECORD_SQL",
                            tags._RECORD_SQL.replace("THEN 'mention'", "THEN 'no such way'"))
        await _send(ns, _msg("Z2", mentions=True, **secret))
        text = shown()
    assert "team_chats.tag_failed" in text
    assert kit.leaks(text) == []
