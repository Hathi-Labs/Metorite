"""FO-71a, as widened by D272: the door of the gateway for the live WhatsApp
device (TC-WA-1, task 4485).

Spec: ``project-docs/specs/team_chats.md`` §7.10 and §7.12.2. Code:
``gateway/routes/team_chats/wa_door.py``, ``gateway/team_channels/wa_wire.py``,
``wa_link.py``, ``ingest.py`` and ``store.py``.

Two halves.

* **Hermetic** (no database): the mount, Caddy and the order of the steps.
* **R8** (a REAL Postgres): the phase-4 catalog of
  ``test_h3_rls_promotion_rehearsal``, as its NOSUPERUSER NOBYPASSRLS role.
  Each request goes through the REAL gateway app, sealed and signed by
  ``tests/unit/_wa_door_kit.py`` with its own crypto. Org B is the second org.
  No SIM is needed.

Each item of §7.10 has a test named ``test_item<N>_...``.

Mutation table (R7). Each row names a mutation and the test that it breaks.

| # | Mutation | Test that fails |
|---|---|---|
| M1 | ``_loopback`` is always True | ``test_item1_a_peer_that_is_not_loopback_gets_a_plain_404`` |
| M2 | ``_loopback`` ignores the headers of a proxy | ``test_item1_a_peer_that_is_not_loopback_gets_a_plain_404`` |
| M3 | the door skips the flag | ``test_item2_an_org_off_the_flags_gets_a_signed_404_and_nothing_changes`` |
| M4 | ``fresh`` takes any time | ``test_item3_a_time_more_than_300_seconds_away_gets_a_401`` |
| M5 | the door verifies a parsed body, not the raw bytes | ``test_item3_the_signature_covers_the_raw_bytes`` |
| M6 | a 401 carries the answer header | ``test_item5_each_2xx_and_404_carries_the_answer_header_and_a_401_none`` |
| M7 | ``linked_channel`` drops ``unlinked_at IS NULL`` | ``test_item6_an_unlinked_or_removed_group_stores_nothing`` |
| M8 | ``link_group`` takes a link with no notice | ``test_item7_a_link_needs_a_reader_and_the_notice`` |
| M9 | ``_EDIT_SQL`` drops the sender check | ``test_item9_an_edit_applies_only_from_the_sender_of_the_target`` |
| M10 | ``_DELETE_SQL`` drops the sender check | ``test_item9_a_delete_applies_from_the_sender_or_with_by_admin`` |
| M11 | the door puts ``sender_id`` in ``sender_address`` | ``test_item10_a_lid_is_never_stored_as_a_phone`` |
| M12 | a row fault answers a 4xx | ``test_item11_a_store_fault_is_a_signed_200_and_no_row`` |
| M13 | a database fault answers 200 | ``test_item11_a_database_fault_is_a_signed_503`` |
| M14 | an offline gap writes one row only | ``test_item12_an_offline_gap_covers_each_linked_group`` |
| M15 | ``close_gaps`` closes nothing | ``test_item12_a_message_with_the_id_of_a_gap_closes_it`` |
| M16 | the door logs the body | ``test_item13_no_log_line_holds_a_text_a_name_a_phone_or_a_group`` |
| M17 | an edit or a delete keeps the insights | ``test_item9_a_delete_or_an_edit_takes_the_insights_of_the_old_text`` |
| M18 | ``bad_key`` carries no row failure | ``test_item11_a_message_that_the_store_cannot_hold_is_a_row_fault`` |

Run (real Postgres)::

    bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_wa_trial_ingest_r8.py -v -rs

Without the database each R8 test SKIPS, and the run reads green. A skip is
not a pass.
"""

from __future__ import annotations

import time
import uuid
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.team_chats", reason="gateway not installed")

from gateway.routes.team_chats import wa_door
from gateway.team_channels import ingest, store, wa_link
from gateway.team_channels.ingest import IngestError

from tests.unit import _r8_lists as r8_lists
from tests.unit import _wa_door_kit as kit
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

_ROOT = Path(__file__).resolve().parents[2]
TAG = uuid.uuid4().hex[:8]


def _email(key: str) -> str:
    return f"{key}.{TAG}@wa-door.test"


# ── Hermetic ────────────────────────────────────────────────────────────────

def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    assert "tests/unit/test_wa_trial_ingest_r8.py" in r8_lists.must_run()


def test_item1_the_gateway_serves_the_door_and_caddy_routes_no_internal_path() -> None:
    """``main.py`` swallows a failed import, so this tells a lost mount from a
    shut door. Caddy answers each ``/internal/*`` path itself."""
    from fastapi.routing import iter_route_contexts
    from gateway.main import PUBLIC_ROUTES, app

    served = {ctx.path for ctx in iter_route_contexts(app.routes)
              if ctx.path.startswith("/internal/team-chats")}
    assert served == {kit.INGEST, kit.EVENT}
    assert {kit.INGEST, kit.EVENT} <= PUBLIC_ROUTES
    for name in ("Caddyfile", "Caddyfile.staging"):
        caddy = (_ROOT / "deploy" / "hostinger" / "caddy" / name).read_text(encoding="utf-8")
        assert "@internal path /internal/*" in caddy and "respond @internal 404" in caddy


def test_wa_group_trial_org_is_gone_from_the_gateway() -> None:
    """§7.12.4 item 2. The org comes from the signed header and a row."""
    for base in ("apps/services/gateway", "packages/acb_common"):
        for path in (_ROOT / base).rglob("*.py"):
            assert "WA_GROUP_TRIAL_ORG" not in path.read_text(encoding="utf-8"), path
            assert "wa_group_trial_org" not in path.read_text(encoding="utf-8"), path


# ── R8: the world ───────────────────────────────────────────────────────────

@pytest.fixture(scope="module")
def world(promoted):  # noqa: F811 - a fixture
    p = promoted
    w = SimpleNamespace(p=p, a=p.org_a, b=p.org_b, uid={},
                        dsn=p.app_url.render_as_string(hide_password=False))
    for key, org in (("admin", w.a), ("asha", w.a), ("bea", w.b)):
        w.uid[key] = kit.person(p, org, _email(key))
    yield w
    for org in (w.a, w.b):
        kit.admin(p, org, "DELETE FROM team_chat_wa_devices WHERE organization_id = CAST(:o AS uuid)")
        kit.admin(p, org, "DELETE FROM team_channels WHERE organization_id = CAST(:o AS uuid)")
        kit.admin(p, org, "DELETE FROM app_user WHERE email LIKE :t", t=f"%.{TAG}@%")


@pytest.fixture
def ns(world, monkeypatch):
    """Both orgs on both flags, a device in each org, and no group."""
    world.redis = kit.open_door(monkeypatch, world.a, world.b)
    for org, device in ((world.a, kit.DEVICE_A), (world.b, kit.DEVICE_B)):
        kit.admin(world.p, org, "INSERT INTO team_chat_wa_devices (organization_id, state, "
                                "device_jid) VALUES (CAST(:o AS uuid), 'connected', :d)", d=device)
    yield world
    for org in (world.a, world.b):
        kit.admin(world.p, org, "DELETE FROM team_chat_wa_devices "
                                "WHERE organization_id = CAST(:o AS uuid)")
        kit.admin(world.p, org, "DELETE FROM team_channels WHERE organization_id = CAST(:o AS uuid)")


async def _link(w: Any, org: str | None = None, group: str = kit.GROUP, who: str = "admin",
                readers: tuple[str, ...] = ("asha",)) -> str:
    org = org or w.a
    async with kit.bound(w.dsn, org) as db:
        linked = await wa_link.link_group(
            db, _email(who), group, "Pune sales", [_email(r) for r in readers],
            notice_confirmed=True)
    return linked.channel_id


async def _send(w: Any, body: Any, org: str | None = None, path: str = kit.INGEST,
                **kw: Any) -> kit.Answer:
    return await kit.send(w.dsn, path, org or w.a, body, **kw)


def _rows(w: Any, cid: str, org: str | None = None) -> list[tuple[Any, ...]]:
    return [tuple(r) for r in kit.admin(
        w.p, org or w.a, "SELECT source_key, kind, body, sender_address, sender_id, edited "
                         "FROM team_channel_messages WHERE channel_id = CAST(:c AS uuid) "
                         "ORDER BY seq", c=cid)]


# ── R8: item 1, a loopback peer ─────────────────────────────────────────────

@_DB_GATE
@pytest.mark.parametrize("peer, headers", [
    ("10.0.0.5", {}), ("203.0.113.9", {}),
    ("127.0.0.1", {"X-Forwarded-For": "203.0.113.9"}),
    ("127.0.0.1", {"Forwarded": "for=203.0.113.9"}),
])
async def test_item1_a_peer_that_is_not_loopback_gets_a_plain_404(
        ns, peer: str, headers: dict[str, str]) -> None:
    cid = await _link(ns)
    got = await _send(ns, kit.batch(kit.DEVICE_A, kit.GROUP, kit.message("L1")),
                      peer=peer, headers=headers)
    assert (got.status, got.has_header) == (404, False)
    assert _rows(ns, cid) == []


# ── R8: item 2, the flags ───────────────────────────────────────────────────

@_DB_GATE
@pytest.mark.parametrize("which", ["connect", "chats", "secret"])
async def test_item2_an_org_off_the_flags_gets_a_signed_404_and_nothing_changes(
        ns, monkeypatch, which: str) -> None:
    from acb_common import get_settings

    cid = await _link(ns)
    if which == "connect":
        monkeypatch.setattr(get_settings(), "team_chats_connect_orgs", ns.b, raising=False)
    elif which == "chats":
        monkeypatch.setattr(get_settings(), "team_chats_orgs", ns.b, raising=False)
    else:
        monkeypatch.setattr(get_settings(), "wa_group_trial_secret", "", raising=False)
    got = await _send(ns, kit.batch(kit.DEVICE_A, kit.GROUP, kit.message("F1")))
    ev = await _send(ns, kit.event(kit.DEVICE_A, "banned"), path=kit.EVENT)
    if which == "secret":
        # No secret: no key to sign with, so a plain 404.
        assert (got.status, got.has_header, ev.status) == (404, False, 404)
    else:
        assert (got.status, got.signed, got.body) == (404, True, {})
        assert (ev.status, ev.signed, ev.body) == (404, True, {})
    assert _rows(ns, cid) == []
    assert kit.admin(ns.p, ns.a, "SELECT state FROM team_chat_wa_devices"
                                 " WHERE organization_id = CAST(:o AS uuid)")[0][0] == "connected"


# ── R8: items 3 and 5, the signature and the answer ────────────────────────

@_DB_GATE
@pytest.mark.parametrize("away", [301, -301, 100000])
async def test_item3_a_time_more_than_300_seconds_away_gets_a_401(ns, away: int) -> None:
    cid = await _link(ns)
    got = await _send(ns, kit.batch(kit.DEVICE_A, kit.GROUP, kit.message("T1")),
                      at=int(time.time()) + away)
    assert (got.status, got.has_header) == (401, False)
    ok = await _send(ns, kit.batch(kit.DEVICE_A, kit.GROUP, kit.message("T2")),
                     at=int(time.time()) - 290)
    assert ok.status == 200
    assert [r[0] for r in _rows(ns, cid)] == ["T2"]


@_DB_GATE
async def test_item3_the_signature_covers_the_raw_bytes(ns) -> None:
    """A request whose envelope was parsed and written again keeps no
    signature: the door checks the bytes it got."""
    cid = await _link(ns)
    t = str(int(time.time()))
    aad = f"{t}.{kit.INGEST}.{ns.a}".encode()
    import json as _json

    env = kit.seal(_json.dumps(kit.batch(kit.DEVICE_A, kit.GROUP, kit.message("R1"))).encode(),
                   aad)
    sig = kit.mac(aad + b"." + env)
    respaced = _json.dumps(_json.loads(env)).encode()  # the same JSON, other bytes
    assert respaced != env
    got = await _send(ns, b"", at=int(t), envelope=respaced, signature=sig)
    assert (got.status, got.has_header) == (401, False)
    flipped = bytearray(env)
    flipped[-5] ^= 1
    got = await _send(ns, b"", at=int(t), envelope=bytes(flipped), signature=sig)
    assert (got.status, got.has_header) == (401, False)
    good = await _send(ns, b"", at=int(t), envelope=env, signature=sig)
    assert good.status == 200 and [r[0] for r in _rows(ns, cid)] == ["R1"]


@_DB_GATE
async def test_item3_a_body_sealed_for_another_org_gets_a_401(ns) -> None:
    """The org is in the additional data, so a body of org B never opens as
    org A, even with a good signature over the header of org A."""
    t = int(time.time())
    aad_b = f"{t}.{kit.INGEST}.{ns.b}".encode()
    env = kit.seal(b'{"device":"x@s.whatsapp.net","gap":{}}', aad_b)
    sig = kit.mac(f"{t}.{kit.INGEST}.{ns.a}".encode() + b"." + env)
    got = await _send(ns, b"", at=t, envelope=env, signature=sig)
    assert (got.status, got.has_header) == (401, False)


@_DB_GATE
async def test_item5_each_2xx_and_404_carries_the_answer_header_and_a_401_none(
        ns, monkeypatch) -> None:
    from acb_common import get_settings

    await _link(ns)
    ok = await _send(ns, kit.batch(kit.DEVICE_A, kit.GROUP, kit.message("H1")))
    assert (ok.status, ok.signed, ok.body) == (200, True, {"stored": ["H1"]})
    bad = await _send(ns, kit.batch(kit.DEVICE_A, kit.GROUP, kit.message("H2")),
                      signature="sha256=" + "0" * 64)
    assert (bad.status, bad.has_header) == (401, False)
    shape = await _send(ns, {"device": kit.DEVICE_A, "group_id": kit.GROUP, "messages": []})
    assert (shape.status, shape.has_header) == (422, False)
    monkeypatch.setattr(get_settings(), "team_chats_connect_orgs", ns.b, raising=False)
    off = await _send(ns, kit.batch(kit.DEVICE_A, kit.GROUP, kit.message("H3")))
    assert (off.status, off.signed, off.body) == (404, True, {})


@_DB_GATE
async def test_a_body_over_the_cap_gets_a_413_and_no_row(ns) -> None:
    cid = await _link(ns)
    got = await _send(ns, b"x" * (wa_door.MAX_BODY + 1))
    assert (got.status, got.has_header) == (413, False)
    assert _rows(ns, cid) == []


# ── R8: items 6 and 7, the links ────────────────────────────────────────────

@_DB_GATE
async def test_item6_a_group_that_no_admin_linked_stores_nothing(ns) -> None:
    got = await _send(ns, kit.batch(kit.DEVICE_A, kit.GROUP_2, kit.message("U1")))
    assert (got.status, got.signed, got.body) == (200, True, {"stored": []})
    assert kit.count(ns.p, ns.a, "team_channel_messages") == 0


@_DB_GATE
async def test_item6_an_unlinked_or_removed_group_stores_nothing(ns) -> None:
    cid = await _link(ns)
    async with kit.bound(ns.dsn, ns.a) as db:
        assert await wa_link.unlink_group(db, kit.GROUP)
    got = await _send(ns, kit.batch(kit.DEVICE_A, kit.GROUP, kit.message("U2")))
    assert (got.status, got.body) == (200, {"stored": []})
    cid2 = await _link(ns)
    assert cid2 == cid  # a link again uses the same channel
    async with kit.bound(ns.dsn, ns.a) as db:
        assert await store.archive_channel(db, cid) is not None
    got = await _send(ns, kit.batch(kit.DEVICE_A, kit.GROUP, kit.message("U3")))
    assert (got.status, got.body) == (200, {"stored": []})
    assert kit.count(ns.p, ns.a, "team_channel_messages") == 0


@_DB_GATE
async def test_item6_a_group_of_another_org_stores_nothing(ns) -> None:
    await _link(ns, org=ns.b, who="bea", readers=("bea",))
    got = await _send(ns, kit.batch(kit.DEVICE_A, kit.GROUP, kit.message("O1")))
    assert (got.status, got.body) == (200, {"stored": []})
    for org in (ns.a, ns.b):
        assert kit.count(ns.p, org, "team_channel_messages") == 0


@_DB_GATE
async def test_item7_a_link_needs_a_reader_and_the_notice(ns) -> None:
    async with kit.bound(ns.dsn, ns.a) as db:
        with pytest.raises(wa_link.WaLinkError) as caught:
            await wa_link.link_group(db, _email("admin"), kit.GROUP, "Pune", [_email("asha")],
                                     notice_confirmed=False)
        assert caught.value.code == "no_notice"
        with pytest.raises(store.ReaderError) as caught_r:
            await wa_link.link_group(db, _email("admin"), kit.GROUP, "Pune", [],
                                     notice_confirmed=True)
        assert caught_r.value.code == "no_readers"
    assert kit.count(ns.p, ns.a, "team_chat_wa_links") == 0
    assert kit.count(ns.p, ns.a, "team_channels") == 0
    cid = await _link(ns)
    assert kit.admin(ns.p, ns.a, "SELECT provider_id, kind, keep_days FROM team_channels "
                                 "WHERE id = CAST(:c AS uuid)", c=cid)[0] == (
        f"wal:{ns.a}:{kit.GROUP}", "whatsapp_group", 365)
    readers = kit.admin(ns.p, ns.a, "SELECT user_id::text FROM team_channel_readers "
                                    "WHERE channel_id = CAST(:c AS uuid)", c=cid)
    assert [r[0] for r in readers] == [ns.uid["asha"]]
    link = kit.admin(ns.p, ns.a, "SELECT linked_by::text, notice_confirmed_at IS NOT NULL "
                                 "FROM team_chat_wa_links WHERE organization_id = CAST(:o AS uuid)")
    assert link == [(ns.uid["admin"], True)]
    async with kit.bound(ns.dsn, ns.a) as db:
        with pytest.raises(wa_link.WaLinkError) as again:
            await wa_link.link_group(db, _email("admin"), kit.GROUP, "Pune", [_email("asha")],
                                     notice_confirmed=True)
    assert again.value.code == "linked"


# ── R8: item 8, a new message ───────────────────────────────────────────────

@_DB_GATE
async def test_item8_a_message_comes_in_once_with_the_source_trial(ns) -> None:
    cid = await _link(ns)
    body = kit.batch(kit.DEVICE_A, kit.GROUP, kit.message("N1"), kit.message("N2"))
    first = await _send(ns, body)
    again = await _send(ns, body)
    assert first.body == again.body == {"stored": ["N1", "N2"]}
    assert kit.admin(ns.p, ns.a, "SELECT DISTINCT source FROM team_channel_messages"
                                 " WHERE organization_id = CAST(:o AS uuid)") == [
        ("trial",)]
    assert [r[0] for r in _rows(ns, cid)] == ["N1", "N2"]
    last = kit.admin(ns.p, ns.a, "SELECT last_message_at IS NOT NULL FROM team_chat_wa_devices"
                                 " WHERE organization_id = CAST(:o AS uuid)")
    assert last == [(True,)]


# ── R8: item 9, an edit and a delete ────────────────────────────────────────

@_DB_GATE
async def test_item9_an_edit_applies_only_from_the_sender_of_the_target(ns) -> None:
    cid = await _link(ns)
    await _send(ns, kit.batch(kit.DEVICE_A, kit.GROUP, kit.message("E1", body="first")))
    other = await _send(ns, kit.batch(kit.DEVICE_A, kit.GROUP, kit.message(
        "E2", op="edit", target="E1", body="forged", sender_id="15559990000@s.whatsapp.net",
        phone="15559990000")))
    assert other.body == {"stored": []}
    assert _rows(ns, cid)[0][1:3] == ("text", "first")
    # The same person as a LID, with the phone of the target.
    own = await _send(ns, kit.batch(kit.DEVICE_A, kit.GROUP, kit.message(
        "E3", op="edit", target="E1", body="second", sender_id="1234@lid")))
    assert own.body == {"stored": ["E3"]}
    row = _rows(ns, cid)[0]
    assert (row[1], row[2], row[5]) == ("text", "second", True)
    assert [r[0] for r in _rows(ns, cid)] == ["E1"]


@_DB_GATE
async def test_item9_a_delete_applies_from_the_sender_or_with_by_admin(ns) -> None:
    cid = await _link(ns)
    await _send(ns, kit.batch(kit.DEVICE_A, kit.GROUP, kit.message("D1", body="one"),
                              kit.message("D2", body="two")))
    stranger = {"sender_id": "15559990000@s.whatsapp.net", "phone": "15559990000"}
    no = await _send(ns, kit.batch(kit.DEVICE_A, kit.GROUP, kit.message(
        "D3", op="delete", target="D1", **stranger)))
    assert no.body == {"stored": []}
    own = await _send(ns, kit.batch(kit.DEVICE_A, kit.GROUP, kit.message(
        "D4", op="delete", target="D1")))
    by_admin = await _send(ns, kit.batch(kit.DEVICE_A, kit.GROUP, kit.message(
        "D5", op="delete", target="D2", by_admin=True, **stranger)))
    assert own.body == {"stored": ["D4"]} and by_admin.body == {"stored": ["D5"]}
    assert [r[1:3] for r in _rows(ns, cid)] == [("deleted", ""), ("deleted", "")]
    # An edit of a deleted row brings no text back.
    await _send(ns, kit.batch(kit.DEVICE_A, kit.GROUP, kit.message(
        "D6", op="edit", target="D1", body="back")))
    assert _rows(ns, cid)[0][1:3] == ("deleted", "")


async def _insight_of(w: Any, cid: str, key: str) -> None:
    """One insight of the message *key*, as the job writes it."""
    from gateway.team_channels import insights

    mid = kit.admin(w.p, w.a, "SELECT id::text FROM team_channel_messages "
                              "WHERE channel_id = CAST(:c AS uuid) AND source_key = :k",
                    c=cid, k=key)[0][0]
    async with kit.bound(w.dsn, w.a) as db:
        assert await insights.add(db, cid, [insights.NewInsight(
            message_id=mid, kind="promise", label="Send the quote", due_on=None,
            sure=True)]) == 1


async def _seen(w: Any, who: str) -> tuple[int, int]:
    """(insights, items of My Day) that *who* reads now."""
    from gateway.team_channels import insights, my_day
    from gateway.team_channels.chat_read import readable_channels

    async with kit.bound(w.dsn, w.a) as db:
        channels = await readable_channels(db, _email(who))
        found = [i for c in channels for i in await insights.read(db, c)]
        return len(found), len(await my_day.items(db, channels, _email(who)))


@_DB_GATE
@pytest.mark.parametrize("op", ["delete", "edit"])
async def test_item9_a_delete_or_an_edit_takes_the_insights_of_the_old_text(
        ns, op: str) -> None:
    """D-TCH-9: an insight goes with its message. An UPDATE fires no cascade,
    so the writer drops the insights itself. The marks go by their cascade."""
    cid = await _link(ns)
    await _send(ns, kit.batch(kit.DEVICE_A, kit.GROUP, kit.message("I1", body="I will send it"),
                              kit.message("I2", body="other")))
    await _insight_of(ns, cid, "I1")
    await _insight_of(ns, cid, "I2")
    kit.admin(ns.p, ns.a, "INSERT INTO team_channel_insight_marks (organization_id, "
                          "insight_id, user_id, state) SELECT organization_id, id, "
                          "CAST(:u AS uuid), 'not_needed' FROM team_channel_insights "
                          "WHERE organization_id = CAST(:o AS uuid)", u=ns.uid["admin"])
    assert await _seen(ns, "asha") == (2, 2)
    got = await _send(ns, kit.batch(kit.DEVICE_A, kit.GROUP, kit.message(
        "I3", op=op, target="I1", body="new words")))
    assert got.body == {"stored": ["I3"]}
    assert await _seen(ns, "asha") == (1, 1)
    left = kit.admin(ns.p, ns.a, "SELECT m.source_key FROM team_channel_insights i "
                                 "JOIN team_channel_messages m ON m.id = i.message_id "
                                 "WHERE i.organization_id = CAST(:o AS uuid)")
    assert [r[0] for r in left] == ["I2"]
    assert kit.count(ns.p, ns.a, "team_channel_insight_marks") == 1


def test_item9_the_rule_of_an_admin_delete_is_one_function() -> None:
    assert ingest.admin_delete_erases() is True


# ── R8: item 10, a LID ──────────────────────────────────────────────────────

@_DB_GATE
async def test_item10_a_lid_is_never_stored_as_a_phone(ns) -> None:
    cid = await _link(ns)
    await _send(ns, kit.batch(
        kit.DEVICE_A, kit.GROUP, kit.message("P1", sender_id=kit.SECRET_LID, phone=""),
        kit.message("P2", sender_id="15551110000@s.whatsapp.net", phone="15551110000")))
    rows = {r[0]: r for r in _rows(ns, cid)}
    assert rows["P1"][3] is None and rows["P1"][4] == kit.SECRET_LID
    assert rows["P2"][3] == "15551110000"


# ── R8: item 11, a fault ────────────────────────────────────────────────────

@_DB_GATE
async def test_item11_a_store_fault_is_a_signed_200_and_no_row(ns, monkeypatch) -> None:
    cid = await _link(ns)
    real = ingest.ingest_messages

    async def refuse(db: Any, *args: Any, **kw: Any) -> Any:
        await real(db, *args, **kw)
        raise IngestError("ingest_failed", "x", "DataError:22001")

    monkeypatch.setattr(ingest, "ingest_messages", refuse)
    got = await _send(ns, kit.batch(kit.DEVICE_A, kit.GROUP, kit.message("S1")))
    assert (got.status, got.signed, got.body) == (200, True, {"stored": []})
    assert _rows(ns, cid) == []


@_DB_GATE
async def test_item11_a_database_fault_is_a_signed_503(ns, monkeypatch) -> None:
    cid = await _link(ns)

    async def down(*_a: Any, **_kw: Any) -> Any:
        raise IngestError("ingest_failed", "x", "OperationalError:57014")

    monkeypatch.setattr(ingest, "ingest_messages", down)
    got = await _send(ns, kit.batch(kit.DEVICE_A, kit.GROUP, kit.message("S2")))
    assert (got.status, got.signed, got.body) == (503, True, {})
    assert _rows(ns, cid) == []


@_DB_GATE
async def test_item11_a_message_that_the_store_cannot_hold_is_a_row_fault(ns) -> None:
    """A key that is empty after the clean of the text fails the check of
    ``ingest._row``. It must never hold the line: a signed 200, no row."""
    cid = await _link(ns)
    got = await _send(ns, kit.batch(kit.DEVICE_A, kit.GROUP, kit.message("\u0000"),
                                    kit.message("OK1")))
    assert (got.status, got.signed, got.body) == (200, True, {"stored": []})
    assert _rows(ns, cid) == []


# ── R8: item 12, the holes ──────────────────────────────────────────────────

def _gaps(w: Any, org: str) -> list[tuple[Any, ...]]:
    return [tuple(r) for r in kit.admin(
        w.p, org, "SELECT channel_id::text, reason, message_key, closed_at IS NOT NULL "
                  "FROM team_channel_gaps WHERE organization_id = CAST(:o AS uuid) ORDER BY channel_id, reason")]


@_DB_GATE
async def test_item12_an_offline_gap_covers_each_linked_group(ns) -> None:
    one = await _link(ns)
    two = await _link(ns, group=kit.GROUP_2)
    got = await _send(ns, kit.gap(kit.DEVICE_A))
    assert (got.status, got.body) == (200, {"stored": []})
    again = await _send(ns, kit.gap(kit.DEVICE_A))
    assert again.status == 200
    assert sorted(_gaps(ns, ns.a)) == sorted([(one, "offline", "", False),
                                              (two, "offline", "", False)])


@_DB_GATE
async def test_item12_a_message_with_the_id_of_a_gap_closes_it(ns) -> None:
    cid = await _link(ns)
    got = await _send(ns, kit.gap(kit.DEVICE_A, "undecryptable", kit.GROUP, "G1"))
    assert got.status == 200
    assert _gaps(ns, ns.a) == [(cid, "undecryptable", "G1", False)]
    await _send(ns, kit.batch(kit.DEVICE_A, kit.GROUP, kit.message("G2")))
    assert _gaps(ns, ns.a) == [(cid, "undecryptable", "G1", False)]
    await _send(ns, kit.batch(kit.DEVICE_A, kit.GROUP, kit.message("G1")))
    assert _gaps(ns, ns.a) == [(cid, "undecryptable", "G1", True)]


@_DB_GATE
async def test_item12_an_undecryptable_gap_of_an_unlinked_group_writes_nothing(ns) -> None:
    await _link(ns)
    got = await _send(ns, kit.gap(kit.DEVICE_A, "undecryptable", kit.GROUP_2, "G9"))
    assert (got.status, got.body) == (200, {"stored": []})
    assert _gaps(ns, ns.a) == []


# ── R8: item 13, the logs ───────────────────────────────────────────────────

@_DB_GATE
async def test_item13_no_log_line_holds_a_text_a_name_a_phone_or_a_group(
        ns, monkeypatch, caplog) -> None:
    await _link(ns)
    secret = {"body": kit.SECRET_TEXT, "name": kit.SECRET_NAME, "phone": kit.SECRET_PHONE,
              "sender_id": f"{kit.SECRET_PHONE}@s.whatsapp.net"}
    with kit.captured(monkeypatch, caplog) as shown:
        await _send(ns, kit.batch(kit.DEVICE_A, kit.GROUP, kit.message("Z1", **secret)))
        await _send(ns, kit.batch(kit.DEVICE_A, kit.GROUP_2, kit.message("Z2", **secret)))
        await _send(ns, kit.batch(kit.DEVICE_B, kit.GROUP, kit.message("Z3", **secret)))
        await _send(ns, kit.batch(kit.DEVICE_A, kit.GROUP, kit.message("Z4", **secret)),
                    signature="sha256=" + "1" * 64)
        await _send(ns, kit.gap(kit.DEVICE_A, "undecryptable", kit.GROUP, "Z5"))
        await _send(ns, kit.event(kit.DEVICE_A, "connected", kit.SECRET_NUMBER_NAME),
                    path=kit.EVENT)
        text = shown()
    assert "team_chats.wa_door" in text
    assert kit.leaks(text) == []
