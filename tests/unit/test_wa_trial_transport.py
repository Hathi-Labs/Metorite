"""FO-71b part 3: the one answer of Mira to a tag (task 6751).

Spec: ``project-docs/specs/whatsapp_assistant_channel.md`` §19.3, FO-71b part 3.
Code: ``team_channels/answers.py``, ``team_channels/wa_answer.py`` and
``routes/team_chats/answer.py``. The half of the link service is in
``apps/services/wa_group_trial/send_test.go``.

R8, on a REAL Postgres as the NOSUPERUSER NOBYPASSRLS role, with a local fake
link service that checks the signature. No number is paired and nothing is sent.

Mutation table (R7). Each row names a mutation and the test that it breaks.

| # | Mutation | Test that fails |
|---|---|---|
| S1 | ``post`` claims in the session of the send | ``test_the_row_stands_before_the_call`` |
| S2 | ``_INSERT_SQL`` has no ``ON CONFLICT`` key on the message | ``test_one_message_gets_one_answer`` |
| S3 | ``_COUNTS_SQL`` counts ``refused`` too | ``test_the_caps`` |
| S4 | ``_open`` reads no pause of the device | ``test_a_pause_stops_the_next_send`` |
| S5 | ``ready`` skips ``_open`` | ``test_what_ends_between_the_claim_and_the_call_stops_it`` |
| S6 | ``wa_answer`` skips ``message.changed`` | ``test_a_new_person_stops_the_answer`` |
| S7 | ``wa_answer`` takes a run with no claim | ``test_a_run_with_no_tag_posts_nothing`` |
| S8 | a time-out counts as ``refused`` | ``test_an_end_that_nobody_knows_is_unsure`` |
| S9 | ``tags`` reads no answer | ``test_a_reply_to_an_answer_of_unknown_end_is_a_tag`` |
| S10 | the door takes an id of Mira | ``test_a_person_cannot_send_the_id_of_an_answer`` |
| S11 | ``is_linked`` gives False for a link that ended | ``test_a_linked_group_never_reaches_another_adapter`` |
| S12 | the foreign key deletes the row with the message | ``test_a_delete_of_the_tag_resets_no_cap`` |
| S13 | ``_MESSAGE_SQL`` reads ``created_at`` | ``test_an_old_tag_gets_no_answer`` |
| S14 | the table has no RLS | ``test_a_second_org_reads_no_answer`` |
| S15 | ``insight_batch`` reads the messages of Mira | ``test_no_insight_comes_from_mira`` |

Run (real Postgres)::

    bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_wa_trial_transport.py -v -rs

Without the database each R8 test SKIPS. A skip is not a pass.
"""

from __future__ import annotations

import ast
import asyncio
import re
import uuid
from collections.abc import Iterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.team_chats", reason="gateway not installed")

from acb_common import get_settings
from acb_common.db import bind_tenant, release_tenant, tenant_session
from gateway.routes.team_chats import answer
from gateway.team_channels import (
    adapters,
    answers,
    insight_batch,
    policy,
    store,
    wa_control,
    wa_link,
)
from gateway.team_channels.run_tools import open_channel_run, open_tag_run
from sqlalchemy import text

from tests.unit import _r8_lists as r8_lists
from tests.unit import _wa_door_kit as kit
from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_team_channel_unmatched_r8 import (  # noqa: F401
    ASHA,
    ASHA_LID,
    BINA,
    CARL,
    _in_group,
    _link,
    grp,
)
from tests.unit.test_wa_connect_routes_r8 import (  # noqa: F401
    GROUP_A,
    GROUP_B,
    _as,
    _email,
    ns,
    wa,
    world,
)

_ROOT = Path(__file__).resolve().parents[2]
_GATEWAY = _ROOT / "apps" / "services" / "gateway" / "gateway"
TAG = uuid.uuid4().hex[:8]
_REAL_IS_ON = answers.is_on
_admin = kit.admin
HELLO = "The demo is on Friday."


def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    assert "tests/unit/test_wa_trial_transport.py" in r8_lists.must_run()


# ── The structure ───────────────────────────────────────────────────────────

def _calls(name: str) -> dict[str, int]:
    """How often each module of the gateway calls ``<anything>.<name>``."""
    found: dict[str, int] = {}
    for path in sorted(_GATEWAY.rglob("*.py")):
        source = path.read_text(encoding="utf-8-sig")
        if name not in source:
            continue
        n = sum(isinstance(c, ast.Call) and ast.unparse(c.func) == name
                for c in ast.walk(ast.parse(source)))
        if n:
            found[path.relative_to(_GATEWAY).as_posix()] = n
    return found


def test_one_path_reaches_the_send() -> None:
    """Done-when 3. Each step has ONE caller."""
    assert _calls("wa_control.answer") == {"team_channels/wa_answer.py": 1}
    assert _calls("wa_answer.deliver_checked") == {"team_channels/adapters.py": 1}
    assert _calls("answers.claim") == {"routes/team_chats/answer.py": 1}
    # Nobody takes one of them under another name.
    for path in _GATEWAY.rglob("*.py"):
        source = path.read_text(encoding="utf-8-sig")
        if "team_channels" in source or "team_channels" in path.parts:
            taken = {(n.module or "").rsplit(".", 1)[-1] + "." + a.name
                     for n in ast.walk(ast.parse(source)) if isinstance(n, ast.ImportFrom)
                     for a in n.names}
            assert not taken & {"wa_control.answer", "wa_answer.deliver_checked",
                                "answers.claim"}, path.name
            assert not [a for n in ast.walk(ast.parse(source)) if isinstance(n, ast.ImportFrom)
                        for a in n.names if a.name in ("wa_control", "wa_answer") and a.asname
                        ], path.name
    # No other module names the path of the wire.
    named = {p.relative_to(_GATEWAY).as_posix() for p in _GATEWAY.rglob("*.py")
             if '"/v2/answer"' in p.read_text(encoding="utf-8-sig")}
    assert named == {"team_channels/wa_control.py"}


def test_the_send_shares_nothing_with_the_meta_code() -> None:
    """TR3. Neither half names the other."""
    for name in ("team_channels/wa_answer.py", "team_channels/answers.py",
                 "routes/team_chats/answer.py"):
        source = (_GATEWAY / name).read_text(encoding="utf-8")
        assert not re.search(r"whatsapp_ingestion|routes\.whatsapp|whatsapp_channel|cloud_api",
                             source.split('"""', 2)[2]), name


# ── The world ───────────────────────────────────────────────────────────────

@pytest.fixture
async def one(grp, monkeypatch) -> Iterator[Any]:  # noqa: F811 - a fixture
    """One linked group of org A with its answers on and a policy that shares
    nothing, and Asha who tags Mira there."""
    w = grp
    w.on = True

    async def _on(_db: Any, _cid: str) -> bool:
        return w.on

    monkeypatch.setattr(answers, "is_on", _on)
    # The flag of the other channels stays off: a linked group does not ask it.
    monkeypatch.setattr(get_settings(), "team_channels_orgs", "", raising=False)
    w.cid = await _link(w)
    await _policy(w, w.cid)
    w.svc.seen.clear()
    w.audit.clear()
    w.n = 0
    yield w


async def _policy(w: Any, cid: str) -> None:
    """The policy of an admin who shares nothing, with a group that Asha is in."""
    slug = f"send-{TAG}"
    if not _admin(w.p, w.a, "SELECT 1 FROM org_group WHERE organization_id = CAST(:o AS uuid) "
                            "AND slug = :s", s=slug):
        _admin(w.p, w.a, "WITH g AS (INSERT INTO org_group (organization_id, slug, display_name, "
                         "created_by) VALUES (CAST(:o AS uuid), :s, :s, 'seed') RETURNING id) "
                         "INSERT INTO org_group_member (group_id, user_id, role, added_by, "
                         "organization_id) SELECT g.id, CAST(:u AS uuid), 'member', 'seed', "
                         "CAST(:o AS uuid) FROM g", s=slug, u=w.uid["asha"])
    async with _as(w) as db:
        await policy.save_policy(db, cid, group_subject=f"group:{slug}", scope={}, actions=[],
                                 updated_by=_email("admin"))


@asynccontextmanager
async def _bound(w: Any, org: str | None = None) -> Any:
    """The engine and the org of a request, with no session open."""
    token = bind_tenant(org or w.a)
    try:
        async with tenant_engine_scope(w.dsn):
            yield
    finally:
        release_tenant(token)


def _tag(w: Any, *, cid: str | None = None, minutes: float = 0, key: str | None = None,
         org: str | None = None) -> str:
    """A stored message of Asha that tags Mira. Gives its id."""
    w.n += 1
    org = org or w.a
    return str(_admin(
        w.p, org, "WITH m AS (INSERT INTO team_channel_messages (organization_id, channel_id, "
        "source, source_key, sent_at, kind, body, sender_id, sender_address) VALUES "
        "(CAST(:o AS uuid), CAST(:c AS uuid), 'trial', :k, now() - make_interval(secs => :s), "
        "'text', 'Mira, when is the demo?', :l, :ph) RETURNING *) "
        "INSERT INTO team_channel_tags (organization_id, channel_id, message_id, how) "
        "SELECT organization_id, channel_id, id, 'mention' FROM m RETURNING message_id::text",
        c=cid or w.cid, k=key or f"3AAA{w.n:016d}", s=minutes * 60, l=ASHA_LID, ph=ASHA)[0][0])


async def _run(w: Any, cid: str | None = None) -> Any:
    async with _as(w) as db:
        run = await open_tag_run(db, cid or w.cid, "wa_id", ASHA)
    assert run is not None and run.asker == _email("asha")
    return run


async def _post(w: Any, mid: str, body: str = HELLO, run: Any = None) -> tuple[str, str | None]:
    run = run or await _run(w)
    async with _bound(w):
        done = await answer.post(run, mid, body)
    return done.state, done.reason


def _rows(w: Any, org: str | None = None) -> list[tuple[Any, ...]]:
    return [tuple(r) for r in _admin(
        w.p, org or w.a, "SELECT message_key, answer_key, state FROM team_channel_answers "
                         "WHERE organization_id = CAST(:o AS uuid) ORDER BY created_at")]


def _states(w: Any) -> list[str]:
    return [r[2] for r in _rows(w)]


# ── The one answer ──────────────────────────────────────────────────────────

@_DB_GATE
async def test_an_answer_goes_out_once_and_is_stored(one) -> None:
    """Done-when 1, 4, 5, 6 and 12. The service gets the ids of the rows."""
    mid = _tag(one, key="3AAA00000000000000A1")
    assert await _post(one, mid) == ("sent", None)
    # The people come just before the send.
    assert [p for p, _o in one.svc.seen] == ["/v2/people", "/v2/answer"]
    [(org, asked)] = one.svc.posts
    [(key, chosen, state)] = _rows(one)
    assert (org, asked) == (one.a, {"group": GROUP_A, "to": key, "id": chosen, "text": HELLO})
    assert (key, state) == ("3AAA00000000000000A1", "sent")
    assert re.fullmatch(r"3EB0[0-9A-F]{18}", chosen)
    [kept] = _admin(one.p, one.a,
                    "SELECT source_key, from_bot, body, reply_to_key, sender_id, sender_address "
                    "FROM team_channel_messages WHERE organization_id = CAST(:o AS uuid) "
                    "AND from_bot")
    assert tuple(kept) == (chosen, True, HELLO, key, "100000000000009@lid", "15550000001")
    [row] = [e for e in one.audit if e.action == "org.team_chat_answered"]
    assert row.payload["state"] == "sent"
    for secret in (HELLO, GROUP_A, key, chosen, ASHA):
        assert secret not in repr(row)


@_DB_GATE
async def test_the_row_stands_before_the_call(one) -> None:
    """Done-when 5. The service reads the committed row while it posts."""
    seen: list[list[str]] = []

    def _said() -> tuple[int, dict[str, str]]:
        seen.append(_states(one))
        return 200, {"sent_at": "2026-12-24T10:00:00Z", "sender_id": "100000000000009@lid"}

    one.svc.said = _said
    assert (await _post(one, _tag(one)))[0] == "sent"
    assert seen == [["sending"]] and _states(one) == ["sent"]


@_DB_GATE
async def test_one_message_gets_one_answer(one) -> None:
    mid = _tag(one)
    assert (await _post(one, mid))[0] == "sent"
    assert await _post(one, mid) == ("refused", "answered")
    assert len(one.svc.posts) == 1
    # Two at one time too: the lock of the channel makes them take turns.
    other = _tag(one)
    got = await asyncio.gather(_post(one, other), _post(one, other))
    assert sorted(s for s, _r in got) == ["refused", "sent"]
    assert len(one.svc.posts) == 2


@_DB_GATE
@pytest.mark.parametrize(("said", "state", "reason"), [
    ((409, {"error": "too_old"}), "refused", "too_old"),
    ((409, {"error": "store"}), "refused", "store"),
    ((409, {"error": "answered"}), "unsure", "unsure"),
    ((502, {"error": "unsure"}), "unsure", "unsure"),
    # A service from before this route, and an answer that does not fit.
    ((404, {}), "unsure", "unsure"),
    ((200, {"sent_at": "today", "sender_id": "x"}), "unsure", "unsure"),
])
async def test_an_end_that_nobody_knows_is_unsure(one, said, state, reason) -> None:
    """Done-when 6. Nothing sends it again."""
    one.svc.said = said
    mid = _tag(one)
    assert await _post(one, mid) == (state, reason)
    assert _states(one) == [state]
    one.svc.said = (200, {"sent_at": "2026-12-24T10:00:00Z", "sender_id": "1@lid"})
    assert await _post(one, mid) == ("refused", "answered")
    assert len(one.svc.posts) == 1


@_DB_GATE
async def test_a_time_out_and_a_cancel_are_unsure(one, monkeypatch) -> None:
    async def _late(**_kw: Any) -> Any:
        raise wa_control.ControlError("unavailable")

    monkeypatch.setattr(wa_control, "answer", _late)
    assert await _post(one, _tag(one)) == ("unsure", "unsure")

    started = asyncio.Event()

    async def _hang(**_kw: Any) -> Any:
        started.set()
        await asyncio.sleep(30)

    monkeypatch.setattr(wa_control, "answer", _hang)
    task = asyncio.create_task(_post(one, _tag(one)))
    await asyncio.wait_for(started.wait(), 10)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert _states(one) == ["unsure", "unsure"]


@_DB_GATE
async def test_a_fault_of_the_store_never_undoes_sent(one, monkeypatch) -> None:
    async def _broken(*_a: Any, **_kw: Any) -> Any:
        raise RuntimeError("no store")

    monkeypatch.setattr(answer.ingest, "ingest_messages", _broken)
    assert await _post(one, _tag(one)) == ("sent", None)
    assert _states(one) == ["sent"]


# ── What gets no answer ─────────────────────────────────────────────────────

@_DB_GATE
async def test_an_old_tag_gets_no_answer(one) -> None:
    """Done-when 2. The clock is the send time, and the row is new."""
    assert await _post(one, _tag(one, minutes=16)) == ("refused", "too_old")
    plain = str(_admin(
        one.p, one.a, "INSERT INTO team_channel_messages (organization_id, channel_id, source, "
        "source_key, sent_at, kind, body) VALUES (CAST(:o AS uuid), CAST(:c AS uuid), 'trial', "
        "'p1', now(), 'text', 'hello') RETURNING id::text", c=one.cid)[0][0])
    for mid in (plain, str(uuid.uuid4()), "no id"):
        assert await _post(one, mid) == ("refused", "no_tag")
    assert one.svc.posts == [] and _rows(one) == []


@_DB_GATE
async def test_a_run_with_no_tag_posts_nothing(one) -> None:
    """Done-when 8: a standup, a digest and a post of a workflow."""
    async with _as(one) as db:
        run = await open_channel_run(db, one.cid, _email("asha"))
        assert run is not None and run.answer is None
        got = await adapters.send_to_channel(db, run, HELLO)
    assert (got.sent, got.reason) == (False, "no_tag")
    assert await _post(one, _tag(one), run=run) == ("refused", "no_asker")
    assert one.svc.posts == [] and _rows(one) == []


@_DB_GATE
async def test_a_text_that_is_long_or_empty_claims_nothing(one) -> None:
    mid = _tag(one)
    assert await _post(one, mid, "x" * (answers.MAX_TEXT + 1)) == ("refused", "too_long")
    assert await _post(one, mid, " \n ") == ("refused", "empty")
    assert _rows(one) == []
    # The service refuses a NUL, so it goes before the claim.
    assert (await _post(one, mid, "é" * answers.MAX_TEXT + "\x00"))[0] == "sent"
    assert one.svc.posts[-1][1]["text"] == "é" * answers.MAX_TEXT


@_DB_GATE
async def test_a_new_person_stops_the_answer(one) -> None:
    """Done-when 4. The list comes just before the send."""
    run, ben = await _run(one), "300000000000002@lid"
    _in_group(one, {"phone": ASHA, "lid": ASHA_LID}, {"phone": CARL})
    state, reason = await _post(one, _tag(one), run=run)
    assert (state, reason) == ("refused", "paused:outsider")
    # A new person whom an admin matched before changes the audience too.
    _admin(one.p, one.a, "INSERT INTO team_chat_member_matches (organization_id, lid, user_id) "
                         "VALUES (CAST(:o AS uuid), :l, CAST(:u AS uuid))", l=ben, u=one.uid["ben"])
    _in_group(one, {"phone": ASHA, "lid": ASHA_LID}, {"phone": BINA, "lid": ben})
    assert await _post(one, _tag(one), run=run) == ("refused", "audience_changed")
    # No answer of the service about the people.
    one.svc.no_people = True
    assert await _post(one, _tag(one), run=run) == ("refused", "people_unknown")
    assert one.svc.posts == []


@_DB_GATE
async def test_a_pause_stops_the_next_send(one) -> None:
    """Done-when 11, and the switch of the group (part 5)."""
    run = await _run(one)
    async with _as(one) as db:
        assert await store.set_answers_paused(db, one.cid, paused=True)
        assert not await store.set_answers_paused(db, one.cid, paused=True)
    assert await _post(one, _tag(one), run=run) == ("refused", "paused")
    async with _as(one) as db:
        assert await store.set_answers_paused(db, one.cid, paused=False)
        assert await wa_link.set_answers_paused(db, paused=True)
        assert not await wa_link.set_answers_paused(db, paused=True)
    assert await _post(one, _tag(one), run=run) == ("refused", "paused")
    async with _as(one) as db:
        assert await wa_link.set_answers_paused(db, paused=False)
    one.on = False
    assert await _post(one, _tag(one), run=run) == ("refused", "answers_off")
    one.on = True
    assert (await _post(one, _tag(one), run=run))[0] == "sent"


@_DB_GATE
async def test_with_the_answers_off_no_run_opens(one) -> None:
    one.on = False
    async with _as(one) as db:
        assert await open_tag_run(db, one.cid, "wa_id", ASHA) is None
        assert await open_channel_run(db, one.cid, _email("asha")) is None


async def test_with_no_setting_of_part_5_the_answers_are_off() -> None:
    import importlib.util

    if importlib.util.find_spec("gateway.team_channels.answer_settings") is None:
        assert await _REAL_IS_ON(None, str(uuid.uuid4())) is False


@_DB_GATE
@pytest.mark.parametrize(("end", "reason"), [
    ("unlink", "not_linked"), ("flag", "flag_off"), ("device", "not_connected"),
    ("group_pause", "paused"), ("org_pause", "paused"), ("deleted", "no_tag"),
    ("stuck", "no_claim"), ("people", "people_stale"),
])
async def test_what_ends_between_the_claim_and_the_call_stops_it(
        one, monkeypatch, end, reason) -> None:
    run, mid = await _run(one), _tag(one)
    sql = {
        "unlink": "UPDATE team_chat_wa_links SET unlinked_at = now()",
        "device": "UPDATE team_chat_wa_devices SET state = 'disconnected'",
        "group_pause": "UPDATE team_channels SET answers_paused_at = now()",
        "org_pause": "UPDATE team_chat_wa_devices SET answers_paused_at = now()",
        "deleted": "DELETE FROM team_channel_tags",
        "stuck": "UPDATE team_channel_answers SET created_at = now() - interval '3 minutes'",
        "people": "UPDATE team_chat_wa_links SET people_asked_at = now() - interval '61 seconds'",
    }.get(end)
    real = answers.claim

    async def _claim(db: Any, *a: Any) -> str:
        got = await real(db, *a)
        await db.commit()
        if sql:
            _admin(one.p, one.a, sql + " WHERE organization_id = CAST(:o AS uuid)")
        else:
            monkeypatch.setattr(get_settings(), "team_chats_reply_orgs", "", raising=False)
        return got

    monkeypatch.setattr(answers, "claim", _claim)
    assert await _post(one, mid, run=run) == ("refused", reason)
    assert one.svc.posts == [] and _states(one) == ["refused"]


# ── The caps ────────────────────────────────────────────────────────────────

def _old(w: Any, state: str, seconds: int, n: int = 1, cid: str | None = None) -> None:
    _admin(w.p, w.a, "INSERT INTO team_channel_answers (organization_id, channel_id, message_key, "
                     "answer_key, state, created_at) SELECT CAST(:o AS uuid), CAST(:c AS uuid), "
                     "gen_random_uuid()::text, '3EB0' || upper(substr(md5(random()::text), 1, 18)), "
                     ":st, now() - make_interval(secs => :s) FROM generate_series(1, :n)",
           c=cid or w.cid, st=state, s=seconds, n=n)


@_DB_GATE
async def test_the_caps(one) -> None:
    """Done-when 10. ``unsure`` may be in the group, and ``refused`` is not."""
    run = await _run(one)
    _old(one, "refused", 5, 80)
    _old(one, "sent", 5, answers.GROUP_CAP - 2)
    _old(one, "unsure", 5)
    assert (await _post(one, _tag(one), run=run))[0] == "sent"
    assert await _post(one, _tag(one), run=run) == ("refused", "group_cap")
    _admin(one.p, one.a, "UPDATE team_channel_answers SET created_at = now() - interval "
                         "'2 minutes' WHERE organization_id = CAST(:o AS uuid)")
    assert (await _post(one, _tag(one), run=run))[0] == "sent"
    # The other group of the org counts too.
    two = await _link(one, GROUP_B, "Ops")
    _old(one, "sent", 600, answers.ORG_CAP - answers.GROUP_CAP - 1, cid=two)
    assert await _post(one, _tag(one), run=run) == ("refused", "org_cap")
    _admin(one.p, one.a, "UPDATE team_channel_answers SET created_at = now() - interval "
                         "'61 minutes' WHERE organization_id = CAST(:o AS uuid)")
    assert (await _post(one, _tag(one), run=run))[0] == "sent"


@_DB_GATE
async def test_one_answer_at_a_time_and_a_stuck_one_ends(one) -> None:
    run = await _run(one)
    # The device posts one answer at a time, so another group counts too.
    _old(one, "sending", 30, cid=await _link(one, GROUP_B, "Ops"))
    assert await _post(one, _tag(one), run=run) == ("refused", "busy")
    assert _states(one) == ["sending"]
    _admin(one.p, one.a, "UPDATE team_channel_answers SET created_at = now() - interval "
                         "'3 minutes' WHERE organization_id = CAST(:o AS uuid)")
    assert (await _post(one, _tag(one), run=run))[0] == "sent"


@_DB_GATE
async def test_a_delete_of_the_tag_resets_no_cap(one) -> None:
    """Done-when 5. The remove of the group keeps the rows too."""
    mid = _tag(one)
    await _post(one, mid)
    _admin(one.p, one.a, "DELETE FROM team_channel_messages WHERE organization_id = "
                         "CAST(:o AS uuid) AND id = CAST(:m AS uuid)", m=mid)
    assert _states(one) == ["sent"]
    async with _as(one) as db:
        await store.archive_channel(db, one.cid)
    assert _states(one) == ["sent"]
    # The sweep takes a row that no cap reads.
    _old(one, "sent", 31 * 86400)
    async with _as(one) as db:
        assert await answers.delete_old(db) == 1


# ── The way back in ─────────────────────────────────────────────────────────

async def _hear(w: Any, mid: str, *, reply: str = "") -> kit.Answer:
    m = kit.message(mid, sender_id=ASHA_LID, phone=ASHA, name="Asha")
    m["reply_to_id"] = reply
    return await kit.send(w.dsn, kit.INGEST, w.a, kit.batch(
        "15550000001:1@s.whatsapp.net", GROUP_A, m))


@_DB_GATE
async def test_a_reply_to_an_answer_of_unknown_end_is_a_tag(one, monkeypatch) -> None:
    """Done-when 6."""
    monkeypatch.setattr(get_settings(), "wa_group_trial_secret", kit.SECRET, raising=False)
    for n, (said, tagged) in enumerate((
            ((502, {"error": "unsure"}), 1), ((409, {"error": "too_old"}), 0))):
        one.svc.said = said
        await _post(one, _tag(one))
        chosen = _rows(one)[-1][1]
        assert (await _hear(one, f"R{n}", reply=chosen)).status == 200
        assert _admin(one.p, one.a, "SELECT count(*) FROM team_channel_tags t JOIN "
                      "team_channel_messages m ON m.id = t.message_id WHERE m.source_key = :k "
                      "AND t.how = 'reply' AND t.organization_id = CAST(:o AS uuid)",
                      k=f"R{n}")[0][0] == tagged


@_DB_GATE
async def test_a_person_cannot_send_the_id_of_an_answer(one, monkeypatch) -> None:
    """The client of a sender chooses the id of a message."""
    monkeypatch.setattr(get_settings(), "wa_group_trial_secret", kit.SECRET, raising=False)
    one.svc.said = (502, {"error": "unsure"})
    await _post(one, _tag(one))
    chosen = _rows(one)[-1][1]
    # The store takes a NUL out of an id.
    for sent in (chosen, f"{chosen}\x00"):
        got = await _hear(one, sent)
        assert got.status == 200 and got.body["stored"] == []
    assert _admin(one.p, one.a, "SELECT count(*) FROM team_channel_messages WHERE source_key = :k "
                                "AND organization_id = CAST(:o AS uuid)", k=chosen)[0][0] == 0


@_DB_GATE
async def test_no_insight_comes_from_mira(one) -> None:
    await _post(one, _tag(one), "I will send the file on Friday.")
    async with _as(one) as db:
        batch = await insight_batch.read_batch(db, one.cid)
    assert batch is not None
    assert [m.body for m in batch.messages] == ["Mira, when is the demo?"]


# ── The other channels and the other orgs ───────────────────────────────────

@_DB_GATE
async def test_a_linked_group_never_reaches_another_adapter(one, monkeypatch) -> None:
    """Done-when 9 (TR3), with a registered adapter of the same kind."""
    given: list[str] = []

    class _Meta:
        kind = "whatsapp_group"

        async def deliver_checked(self, channel: Any, message: Any, sender: str, *, db: Any) -> None:
            given.append(channel.id)

    monkeypatch.setattr(adapters, "_ADAPTERS", {"whatsapp_group": _Meta()})
    monkeypatch.setattr(get_settings(), "team_channels_orgs", "*", raising=False)
    run = await _run(one)
    assert (await _post(one, _tag(one), run=run))[0] == "sent"
    _admin(one.p, one.a, "UPDATE team_chat_wa_links SET unlinked_at = now() "
                         "WHERE organization_id = CAST(:o AS uuid)")
    async with _as(one) as db:
        got = await adapters.send_to_channel(db, run, HELLO)
        assert (got.sent, got.reason) == (False, "not_linked")
        assert await open_channel_run(db, one.cid, _email("asha")) is None
        assert await open_tag_run(db, one.cid, "wa_id", ASHA) is None
    assert given == [] and len(one.svc.posts) == 1


@_DB_GATE
async def test_a_second_org_reads_no_answer(one) -> None:
    """R5. Org B links the same group, and claims nothing of org A."""
    mid = _tag(one)
    run = await _run(one)
    async with _bound(one, one.b):
        assert (await answer.post(run, mid, HELLO)).reason == "wrong_org"
    async with _bound(one, one.b), tenant_session() as db:
        with pytest.raises(answers.AnswerRefused) as caught:
            await answers.claim(db, one.cid, mid)
        assert caught.value.code == "no_channel"
    await _post(one, mid, run=run)
    async with _as(one, one.b) as db:
        assert (await db.execute(text("SELECT count(*) FROM team_channel_answers"))).scalar() == 0
    assert [org for org, _a in one.svc.posts] == [one.a]


@_DB_GATE
async def test_no_log_line_holds_the_text_or_an_id(one, monkeypatch, caplog) -> None:
    import structlog

    monkeypatch.setattr(answer, "_log", structlog.get_logger("send"))
    with kit.captured(monkeypatch, caplog) as shown:
        await _post(one, _tag(one, key="3AAA00000000000000F1"))
        one.svc.said = (502, {"error": "unsure"})
        await _post(one, _tag(one))
        text_of = shown()
    assert "team_chats.answer" in text_of
    for secret in (HELLO, GROUP_A, "3AAA00000000000000F1", ASHA, ASHA_LID,
                   *(r[1] for r in _rows(one))):
        assert secret not in text_of
