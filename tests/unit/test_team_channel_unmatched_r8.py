"""FO-77 (task 5110): the people of a linked WhatsApp group, FO-71b part 2.

Spec: ``project-docs/specs/whatsapp_assistant_channel.md`` §19.3, FO-71b.
Code: ``team_channels/people.py``, ``audience.py``, ``store.set_people`` and
``routes/team_chats/people.py``.

R8 (a REAL Postgres): the two orgs, the real gateway app and the fake link
service of ``test_wa_connect_routes_r8.py``. No WhatsApp number is real.

Mutation table (R7). Each row names a mutation and the test that it breaks.

| # | Mutation | Test that fails |
|---|---|---|
| P1 | a list that is not whole counts as known | ``test_a_list_that_is_not_whole_pauses_the_group`` |
| P2 | an error of the service keeps the old answer | ``test_no_answer_of_the_service_pauses_the_group`` |
| P3 | ``MEMBER_SQL`` takes the match before the verified link | ``test_a_verified_phone_wins_over_a_match`` |
| P4 | ``match`` skips the verified check | ``test_a_verified_phone_wins_over_a_match`` |
| P5 | a LID goes in as a phone | ``test_a_lid_is_never_a_phone`` |
| P6 | ``set_guest`` marks the person in each group | ``test_a_guest_is_a_guest_of_one_group`` |
| P7 | ``match`` raises no version | ``test_a_match_holds_in_each_group_and_raises_each_version`` |
| P8 | ``people.ask`` drops its flag | ``test_off_the_flag_nothing_is_asked_and_nothing_is_stored`` |
| P9 | ``people_heard`` takes an older answer | ``test_an_older_answer_never_replaces_a_newer_one`` |
| P11 | ``_same_person`` keeps a row whose LID went | ``test_the_store_holds_what_the_newest_list_shows`` |
| P12 | ``MATCHED_SQL`` ignores a LID that differs | ``test_the_next_owner_of_a_number_gets_no_match_and_no_guest_mark`` |
| P13 | ``VERIFIED_SQL`` reads no other group | ``test_one_person_in_two_groups_is_one_person`` |
| P14 | ``match`` leaves the guest mark | ``test_a_match_ends_the_guest_mark_and_a_member_is_no_guest`` |
| P15 | ``whole_people`` takes one address twice | ``test_a_list_that_does_not_say_who_is_there_pauses`` |
| P16 | ``_addresses`` gives a match no LID from another group | ``test_a_match_keeps_the_id_that_another_group_shows`` |
| P18 | ``GUEST_SQL`` reads ``guest_at`` alone | ``test_no_guest_mark_comes_back_after_a_verified_member_goes`` |
| P19 | ``keep`` ends no guest mark | ``test_a_match_that_learns_the_id_ends_the_guest_mark`` |
| P20 | ``MATCHED_SQL`` gives the first of two members | ``test_two_matches_that_disagree_name_nobody`` |
| P21 | ``_addresses`` reads an old list | ``test_an_old_list_gives_no_id_to_a_match`` |
| P22 | ``_ALIASES_SQL`` reads a group with no open link | ``test_an_unlinked_group_gives_no_id_to_a_match`` |
| P23 | ``MATCHED_SQL`` reads no LID of another group | ``test_a_match_keeps_the_id_that_another_group_shows`` |
| P17 | ``VERIFIED_SQL`` reads a group with no open link | ``test_an_unlinked_group_blocks_nobody_in_another_one`` |
| P10 | the remove of a group keeps its people | ``test_the_remove_of_a_group_takes_the_people`` |

Run (real Postgres)::

    bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_team_channel_unmatched_r8.py -v -rs

Without the database each R8 test SKIPS. A skip is not a pass.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.team_chats", reason="gateway not installed")

from acb_common import get_settings
from gateway.routes.team_chats.people_refresh import refresh
from gateway.team_channels import people, store, wa_link
from gateway.team_channels.audience import channel_audience
from gateway.team_channels.run_tools import open_tag_run

from tests.unit import _r8_lists as r8_lists
from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_team_chats_routes_r8 import (  # noqa: F401 - the fixtures too
    _admin,
    _as,
    _code,
    _count,
    _email,
    _http,
    _rows,
    ns,
    world,
)
from tests.unit.test_wa_connect_routes_r8 import (  # noqa: F401 - the fixture too
    GROUP_A,
    GROUP_B,
    TITLE,
    _link_body,
    wa,
)

BASE = "/team-chats/people"
ASHA, BINA, CARL = "919800000001", "919800000002", "919800000003"
ASHA_LID, HIDDEN_LID = "300000000000001@lid", "300000000000009@lid"


def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    assert "tests/unit/test_team_channel_unmatched_r8.py" in r8_lists.must_run()


def test_the_gateway_serves_the_five_routes_before_the_chat_routes() -> None:
    from fastapi.routing import APIRoute, iter_route_contexts
    from gateway.main import app
    from gateway.routes.team_chats import core, whatsapp
    from gateway.routes.team_chats import people as routes

    served = [(m, ctx.path) for ctx in iter_route_contexts(app.routes)
              if isinstance(getattr(ctx, "original_route", None), APIRoute)
              for m in ctx.methods]
    mine = {(m, p) for m, p in served if p.startswith(BASE)}
    assert mine == {("GET", BASE), *(("POST", f"{BASE}/{n}")
                                     for n in ("refresh", "match", "unmatch", "guest"))}
    paths = [p for _m, p in served]
    assert paths.index(BASE) < paths.index("/team-chats")
    deps = [d.dependency for d in routes.router.dependencies]
    order = [core.require_team_chats, whatsapp.require_connect, routes.require_reply,
             core.MANAGE.dependency]
    assert [d for d in deps if d in order] == order
    assert all(r.body_field is None for r in routes.router.routes)


# ── The world ───────────────────────────────────────────────────────────────

@pytest.fixture
def grp(wa, monkeypatch):  # noqa: F811 - a fixture
    """Both orgs on the reply flag, one connected number in each, and Asha with
    a verified phone. The groups of A hold Asha only."""
    s = get_settings()
    monkeypatch.setattr(s, "team_chats_reply_orgs", f"{wa.a},{wa.b}", raising=False)
    monkeypatch.setattr(s, "team_channels_orgs", f"{wa.a},{wa.b}", raising=False)
    for org in (wa.a, wa.b):
        wa.svc.connect(org, "Acme", (GROUP_A, TITLE), (GROUP_B, "Ops"))
        _admin(wa.p, org, "INSERT INTO team_chat_wa_devices (organization_id, state, device_jid) "
                          "VALUES (CAST(:o AS uuid), 'connected', '15550000001:1@s.whatsapp.net')")
    _verify(wa, "asha", ASHA)
    _in_group(wa, {"phone": ASHA, "lid": ASHA_LID})
    yield wa
    for org in (wa.a, wa.b):
        for table in ("whatsapp_member_links", "team_chat_member_matches"):
            _admin(wa.p, org, f"DELETE FROM {table} WHERE organization_id = CAST(:o AS uuid)")


def _verify(w: Any, who: str, phone: str) -> None:
    _admin(w.p, w.a, "INSERT INTO whatsapp_member_links (organization_id, member_email, wa_id, "
                     "status) VALUES (CAST(:o AS uuid), :e, :ph, 'active')",
           e=_email(who), ph=phone)


def _in_group(w: Any, *persons: dict[str, str], group: str = GROUP_A, whole: bool = True,
              org: str | None = None) -> None:
    w.svc.device(org or w.a).setdefault("people", {})[group] = {
        "people": list(persons), "whole": whole}


async def _link(w: Any, group: str = GROUP_A, title: str = TITLE, who: str = "admin",
                readers: tuple[str, ...] = ("asha",)) -> str:
    r = await _http(w, who, "POST", "/team-chats/whatsapp/link",
                    json=_link_body(group, readers=readers, title=title))
    assert r.status_code == 200, r.text
    return r.json()["chat"]["id"]


async def _post(w: Any, name: str, who: str = "admin", **body: Any) -> Any:
    return await _http(w, who, "POST", f"{BASE}/{name}", json=body)


async def _seen(w: Any, cid: str, who: str = "admin") -> dict[str, Any]:
    r = await _http(w, who, "GET", BASE)
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store", r.text
    return next(g for g in r.json()["groups"] if g["chat_id"] == cid)


async def _audience(w: Any, cid: str) -> Any:
    async with _as(w) as db:
        return await channel_audience(db, cid)


async def _tag_by(w: Any, cid: str, kind: str, address: str) -> str | None:
    """Who Mira answers for: the member of the run that the tag opens."""
    async with _as(w) as db:
        run = await open_tag_run(db, cid, kind, address)
    return run.asker if run else None


# ── The list ────────────────────────────────────────────────────────────────

@_DB_GATE
async def test_the_link_keeps_the_people_and_a_verified_phone_is_a_member(grp) -> None:
    cid = await _link(grp)
    assert ("/v2/people", grp.a) in grp.svc.seen and grp.svc.group == GROUP_A
    seen = await _seen(grp, cid)
    assert seen["known"] is True and seen["unmatched"] == 0
    assert [(p["phone"], p["member"], p["how"]) for p in seen["people"]] == [
        (ASHA, _email("asha"), "verified")]
    aud = await _audience(grp, cid)
    assert not aud.paused and aud.members == (_email("asha"),)
    # The tag names the phone, or only the id of the same person.
    assert await _tag_by(grp, cid, "wa_id", ASHA) == _email("asha")
    assert await _tag_by(grp, cid, "wa_user_id", ASHA_LID) == _email("asha")


@_DB_GATE
async def test_a_person_with_no_match_pauses_the_group_until_the_admin_matches(grp) -> None:
    """Done-when 5 and 7. The name of a member is no match."""
    cid = await _link(grp)
    _in_group(grp, {"phone": ASHA, "lid": ASHA_LID}, {"phone": BINA})
    assert (await _post(grp, "refresh", chat_id=cid)).status_code == 200
    _admin(grp.p, grp.a, "INSERT INTO team_channel_messages (organization_id, channel_id, source, "
                         "source_key, sent_at, kind, body, sender_label, sender_address) VALUES "
                         "(CAST(:o AS uuid), CAST(:c AS uuid), 'trial', 'm1', now(), 'text', "
                         "'hello', :n, :ph)", c=cid, n="Ben", ph=BINA)
    seen = await _seen(grp, cid)
    assert seen["unmatched"] == 1
    bina = next(p for p in seen["people"] if p["phone"] == BINA)
    assert (bina["name"], bina["member"], bina["guest"]) == ("Ben", None, False)
    aud = await _audience(grp, cid)
    assert (aud.paused, aud.reason) == (True, "outsider")
    assert await _tag_by(grp, cid, "wa_id", ASHA) is None

    grp.audit.clear()
    r = await _post(grp, "match", person_id=bina["id"], member=_email("ben"))
    assert r.status_code == 200, r.text
    assert await _tag_by(grp, cid, "wa_id", BINA) == _email("ben")
    assert await _tag_by(grp, cid, "wa_id", ASHA) == _email("asha")
    # The audit names no phone and no name of WhatsApp.
    assert len(grp.audit) == 1 and BINA not in repr(grp.audit)

    assert (await _post(grp, "unmatch", person_id=bina["id"])).status_code == 200
    assert (await _audience(grp, cid)).paused


@_DB_GATE
async def test_a_person_who_leaves_no_longer_pauses(grp) -> None:
    _in_group(grp, {"phone": ASHA}, {"phone": CARL})
    cid = await _link(grp)
    before = await _audience(grp, cid)
    assert before.paused
    _in_group(grp, {"phone": ASHA})
    await _post(grp, "refresh", chat_id=cid)
    after = await _audience(grp, cid)
    assert not after.paused and after.participants_version > before.participants_version
    # The same list again changes nothing.
    await _post(grp, "refresh", chat_id=cid)
    assert (await _audience(grp, cid)).participants_version == after.participants_version


@_DB_GATE
async def test_a_list_that_is_not_whole_pauses_the_group(grp) -> None:
    cid = await _link(grp)
    _in_group(grp, {"phone": ASHA}, whole=False)
    await _post(grp, "refresh", chat_id=cid)
    assert (await _audience(grp, cid)).reason == "people_unknown"
    seen = await _seen(grp, cid)
    # The people of the last whole list still show.
    assert seen["known"] is False and len(seen["people"]) == 1
    assert await _tag_by(grp, cid, "wa_id", ASHA) is None


@_DB_GATE
@pytest.mark.parametrize("fault", ["not_connected", "not_in_group", "old_service", "bad_phone"])
async def test_no_answer_of_the_service_pauses_the_group(grp, fault) -> None:
    cid = await _link(grp)
    assert not (await _audience(grp, cid)).paused
    if fault == "not_connected":
        grp.svc.device(grp.a)["state"] = "disconnected"
    elif fault == "not_in_group":
        grp.svc.device(grp.a)["people"] = {}
    elif fault == "old_service":
        grp.svc.no_people = True
    else:
        # It fits the wire and not the store: a phone has 6 digits or more.
        _in_group(grp, {"phone": "123"})
    r = await _post(grp, "refresh", chat_id=cid)
    assert r.status_code == 200, r.text
    assert (await _audience(grp, cid)).reason == "people_unknown"


@_DB_GATE
async def test_a_link_stands_when_the_people_do_not_come(grp) -> None:
    grp.svc.no_people = True
    cid = await _link(grp)
    assert (await _audience(grp, cid)).reason == "people_unknown"


@_DB_GATE
async def test_a_group_with_no_open_link_is_paused(grp) -> None:
    cid = await _link(grp)
    await _http(grp, "admin", "POST", "/team-chats/whatsapp/unlink", json={"group_id": GROUP_A})
    assert (await _audience(grp, cid)).reason == "people_unknown"
    assert (await _post(grp, "refresh", chat_id=cid)).status_code == 404


@_DB_GATE
async def test_an_older_answer_never_replaces_a_newer_one(grp) -> None:
    cid = await _link(grp)
    async with _as(grp) as db:
        _group, now = await wa_link.people_ask(db, cid)
        # Both asks are after the link, so only the order of the asks decides.
        late, early = now + timedelta(seconds=9), now + timedelta(seconds=5)
        assert await wa_link.people_heard(db, cid, late, whole=False)
        assert not await wa_link.people_heard(db, cid, early, whole=True)
        # The caller hears that this answer did not count.
        assert await people.keep(db, cid, early, [(ASHA, None)]) is False
    assert (await _audience(grp, cid)).reason == "people_unknown"


# ── The id with no phone ────────────────────────────────────────────────────

@_DB_GATE
async def test_a_lid_is_never_a_phone(grp) -> None:
    """The digits of the id equal the verified phone of Asha."""
    _in_group(grp, {"lid": f"{ASHA}@lid"})
    cid = await _link(grp)
    aud = await _audience(grp, cid)
    assert aud.reason == "outsider" and aud.outsiders[0].address_kind == "wa_user_id"
    person = (await _seen(grp, cid))["people"][0]
    assert person["phone"] is None and person["member"] is None
    # An admin matches the person by that id.
    assert (await _post(grp, "match", person_id=person["id"],
                        member=_email("ben"))).status_code == 200
    assert await _tag_by(grp, cid, "wa_user_id", f"{ASHA}@lid") == _email("ben")
    assert await _tag_by(grp, cid, "wa_id", ASHA) is None


@_DB_GATE
async def test_the_store_holds_what_the_newest_list_shows(grp) -> None:
    """WhatsApp can hide the phone or the id. The gateway remembers neither one,
    because a number can move. A match of the person holds through both."""
    cid = await _link(grp)
    _in_group(grp, {"lid": ASHA_LID})
    await _post(grp, "refresh", chat_id=cid)
    assert (await _audience(grp, cid)).reason == "outsider"
    _in_group(grp, {"phone": ASHA, "lid": ASHA_LID})
    await _post(grp, "refresh", chat_id=cid)
    assert (await _audience(grp, cid)).members == (_email("asha"),)

    _in_group(grp, {"phone": BINA, "lid": BINA_LID})
    await _post(grp, "refresh", chat_id=cid)
    pid = (await _seen(grp, cid))["people"][0]["id"]
    await _post(grp, "match", person_id=pid, member=_email("ben"))
    for shown in ({"phone": BINA}, {"lid": BINA_LID}):
        _in_group(grp, shown)
        await _post(grp, "refresh", chat_id=cid)
        aud = await _audience(grp, cid)
        assert aud.members == (_email("ben"),)
        assert await _tag_by(grp, cid, "wa_user_id", BINA_LID) == (
            _email("ben") if "lid" in shown else None)


# ── The match and the guest ─────────────────────────────────────────────────

@_DB_GATE
async def test_a_verified_phone_wins_over_a_match(grp) -> None:
    """A tag run acts as the mapped member, so an admin cannot make a verified
    phone act as another person. That holds for a match from before too."""
    cid = await _link(grp)
    asha = (await _seen(grp, cid))["people"][0]
    r = await _post(grp, "match", person_id=asha["id"], member=_email("owner"))
    assert (r.status_code, _code(r)) == (409, "verified")

    _in_group(grp, {"phone": ASHA}, {"phone": BINA})
    await _post(grp, "refresh", chat_id=cid)
    bina = next(p for p in (await _seen(grp, cid))["people"] if p["phone"] == BINA)
    await _post(grp, "match", person_id=bina["id"], member=_email("owner"))
    assert await _tag_by(grp, cid, "wa_id", BINA) == _email("owner")
    _verify(grp, "ben", BINA)
    assert await _tag_by(grp, cid, "wa_id", BINA) == _email("ben")
    # Ben goes. His verified phone then maps to no one, and not to the match.
    _admin(grp.p, grp.a, "UPDATE app_user SET status = 'suspended' WHERE lower(email) = :e",
           e=_email("ben"))
    try:
        assert (await _audience(grp, cid)).reason == "outsider"
    finally:
        _admin(grp.p, grp.a, "UPDATE app_user SET status = 'active' WHERE lower(email) = :e",
               e=_email("ben"))


@_DB_GATE
async def test_a_match_holds_in_each_group_and_raises_each_version(grp) -> None:
    for group in (GROUP_A, GROUP_B):
        _in_group(grp, {"phone": BINA}, group=group)
    one, two = await _link(grp), await _link(grp, GROUP_B, "Ops")
    before = [(await _audience(grp, c)).participants_version for c in (one, two)]
    bina = (await _seen(grp, one))["people"][0]
    await _post(grp, "match", person_id=bina["id"], member=_email("ben"))
    now = [await _audience(grp, c) for c in (one, two)]
    assert [a.members for a in now] == [(_email("ben"),)] * 2
    assert all(a.participants_version > b for a, b in zip(now, before, strict=True))


@_DB_GATE
async def test_a_match_to_a_member_who_is_not_active_fails_and_ends(grp) -> None:
    _in_group(grp, {"phone": BINA})
    cid = await _link(grp)
    bina = (await _seen(grp, cid))["people"][0]
    for member in ("nobody@else.test", _email("bea"), ""):
        r = await _post(grp, "match", person_id=bina["id"], member=member)
        assert (r.status_code, _code(r)) == (422, "not_active"), member
    await _post(grp, "match", person_id=bina["id"], member=_email("ben"))
    _admin(grp.p, grp.a, "UPDATE app_user SET status = 'suspended' WHERE lower(email) = :e",
           e=_email("ben"))
    try:
        assert (await _audience(grp, cid)).paused
    finally:
        _admin(grp.p, grp.a, "UPDATE app_user SET status = 'active' WHERE lower(email) = :e",
               e=_email("ben"))


@_DB_GATE
async def test_a_guest_is_a_guest_of_one_group(grp) -> None:
    """An invite link can bring the same person to another group, where no admin
    looked. A guest opens no run."""
    for group in (GROUP_A, GROUP_B):
        _in_group(grp, {"phone": ASHA}, {"phone": BINA}, group=group)
    one, two = await _link(grp), await _link(grp, GROUP_B, "Ops")
    bina = next(p for p in (await _seen(grp, one))["people"] if p["phone"] == BINA)
    assert (await _post(grp, "guest", person_id=bina["id"], guest=True)).status_code == 200
    a, b = await _audience(grp, one), await _audience(grp, two)
    assert not a.paused and [g.address for g in a.guests] == [BINA] and a.outsiders == ()
    assert b.reason == "outsider"
    assert (await _seen(grp, one))["unmatched"] == 0
    assert await _tag_by(grp, one, "wa_id", BINA) is None
    assert await _tag_by(grp, one, "wa_id", ASHA) == _email("asha")

    # The guest leaves and comes back. An admin looks again.
    _in_group(grp, {"phone": ASHA})
    await _post(grp, "refresh", chat_id=one)
    _in_group(grp, {"phone": ASHA}, {"phone": BINA})
    await _post(grp, "refresh", chat_id=one)
    assert (await _audience(grp, one)).reason == "outsider"


@_DB_GATE
async def test_each_change_of_a_person_raises_the_version(grp) -> None:
    _in_group(grp, {"phone": BINA})
    cid = await _link(grp)
    pid = (await _seen(grp, cid))["people"][0]["id"]
    last = (await _audience(grp, cid)).participants_version
    for name, body in (("guest", {"guest": True}), ("guest", {"guest": False}),
                       ("match", {"member": _email("ben")}), ("unmatch", {})):
        assert (await _post(grp, name, person_id=pid, **body)).status_code == 200
        now = (await _audience(grp, cid)).participants_version
        assert now > last, name
        last = now
    # A repeat changes nothing.
    await _post(grp, "unmatch", person_id=pid)
    assert (await _audience(grp, cid)).participants_version == last


@_DB_GATE
async def test_the_admin_sees_the_last_name_also_with_no_phone(grp) -> None:
    _in_group(grp, {"lid": HIDDEN_LID}, {"phone": CARL})
    cid = await _link(grp)
    for key, ago, name, lid, phone in (("n1", 9, "Old", HIDDEN_LID, None),
                                       ("n2", 5, "Dana", HIDDEN_LID, None),
                                       ("n3", 7, "Carl", "3000007@lid", CARL)):
        _admin(grp.p, grp.a, "INSERT INTO team_channel_messages (organization_id, channel_id, "
                             "source, source_key, sent_at, kind, body, sender_label, sender_id, "
                             "sender_address) VALUES (CAST(:o AS uuid), CAST(:c AS uuid), 'trial', "
                             ":k, now() - make_interval(mins => :m), 'text', 'x', :n, :l, :ph)",
               c=cid, k=key, m=ago, n=name, l=lid, ph=phone)
    seen = (await _seen(grp, cid))["people"]
    assert [(p["name"], p["phone"]) for p in seen] == [("Carl", CARL), ("Dana", None)]


# ── One person, two addresses ───────────────────────────────────────────────

BINA_LID, NEW_LID = "300000000000002@lid", "300000000000008@lid"


@_DB_GATE
@pytest.mark.parametrize("turned", [False, True])
async def test_a_number_that_moved_never_hides_a_person(grp, turned) -> None:
    """The account of Asha's old id is still there with no phone, and a new
    account has the phone. That is two people."""
    cid = await _link(grp)
    now = [{"phone": ASHA, "lid": NEW_LID}, {"lid": ASHA_LID}]
    _in_group(grp, *(reversed(now) if turned else now))
    await _post(grp, "refresh", chat_id=cid)
    seen = (await _seen(grp, cid))["people"]
    assert sorted(str(p["phone"]) for p in seen) == [ASHA, "None"]
    assert (await _audience(grp, cid)).reason == "outsider"


@_DB_GATE
async def test_the_next_owner_of_a_number_gets_no_match_and_no_guest_mark(grp) -> None:
    _in_group(grp, {"phone": BINA}, {"phone": CARL, "lid": HIDDEN_LID})
    cid = await _link(grp)
    who = {p["phone"]: p["id"] for p in (await _seen(grp, cid))["people"]}
    await _post(grp, "match", person_id=who[BINA], member=_email("ben"))
    await _post(grp, "guest", person_id=who[CARL], guest=True)
    # The match had no id yet. It learns the one that WhatsApp shows.
    _in_group(grp, {"phone": BINA, "lid": BINA_LID}, {"phone": CARL, "lid": HIDDEN_LID})
    await _post(grp, "refresh", chat_id=cid)
    assert not (await _audience(grp, cid)).paused
    assert await _tag_by(grp, cid, "wa_id", BINA) == _email("ben")
    _in_group(grp, {"phone": BINA, "lid": NEW_LID}, {"phone": CARL, "lid": "3000001@lid"})
    await _post(grp, "refresh", chat_id=cid)
    aud = await _audience(grp, cid)
    assert {o.address for o in aud.outsiders} == {BINA, CARL} and aud.guests == ()
    assert await _tag_by(grp, cid, "wa_id", BINA) is None


@_DB_GATE
async def test_one_person_in_two_groups_is_one_person(grp) -> None:
    """WhatsApp shows the phone in one group and hides it in the other."""
    _in_group(grp, {"phone": BINA, "lid": BINA_LID})
    _in_group(grp, {"lid": BINA_LID}, group=GROUP_B)
    one, two = await _link(grp), await _link(grp, GROUP_B, "Ops")
    hidden = (await _seen(grp, two))["people"][0]["id"]

    async def members() -> list[tuple[str, ...]]:
        return [(await _audience(grp, c)).members for c in (one, two)]

    await _post(grp, "match", person_id=hidden, member=_email("ben"))
    assert await members() == [(_email("ben"),)] * 2
    await _post(grp, "match", person_id=(await _seen(grp, one))["people"][0]["id"],
                member=_email("owner"))
    assert await members() == [(_email("owner"),)] * 2
    await _post(grp, "unmatch", person_id=hidden)
    assert await members() == [(), ()]

    # Ben verifies the phone. The match of an admin counts no more, also where
    # the phone is hidden.
    await _post(grp, "match", person_id=hidden, member=_email("owner"))
    _verify(grp, "ben", BINA)
    # The list of the first group is from before that, so the second one waits.
    assert await members() == [(_email("ben"),), ()]
    assert (await _audience(grp, two)).paused
    assert _code(await _post(grp, "match", person_id=hidden, member=_email("owner"))) == "verified"
    await _post(grp, "refresh", chat_id=one)
    assert await members() == [(_email("ben"),)] * 2


@_DB_GATE
@pytest.mark.parametrize("end", ("suspended", "revoked"))
@pytest.mark.parametrize("shown", ({"phone": BINA}, {"lid": BINA_LID}), ids=("phone", "lid"))
async def test_no_guest_mark_comes_back_after_a_verified_member_goes(
        grp, request, end, shown) -> None:
    """The admin approved a stranger. The stranger was a member, who then goes."""
    def status(to: str) -> None:
        _admin(grp.p, grp.a, "UPDATE app_user SET status = :s WHERE organization_id = "
                             "CAST(:o AS uuid) AND lower(email) = :e", s=to, e=_email("ben"))

    # Each test of this file shares the members.
    request.addfinalizer(lambda: status("active"))
    _in_group(grp, shown)
    _in_group(grp, {"phone": BINA, "lid": BINA_LID}, group=GROUP_B)
    cid = await _link(grp)
    pid = (await _seen(grp, cid))["people"][0]["id"]
    await _post(grp, "guest", person_id=pid, guest=True)
    _verify(grp, "ben", BINA)
    await _link(grp, GROUP_B, "Ops")
    assert (await _audience(grp, cid)).members == (_email("ben"),)
    if end == "revoked":
        _admin(grp.p, grp.a, "UPDATE whatsapp_member_links SET status = 'revoked' "
                             "WHERE organization_id = CAST(:o AS uuid)")
    else:
        status("suspended")
    aud = await _audience(grp, cid)
    assert (aud.reason, aud.members, aud.guests) == ("outsider", (), ())
    assert not (await _seen(grp, cid))["people"][0]["guest"]
    # An admin who knows it can approve the person again.
    assert (await _post(grp, "guest", person_id=pid, guest=True)).status_code == 200
    assert not (await _audience(grp, cid)).paused


@_DB_GATE
async def test_a_match_that_learns_the_id_ends_the_guest_mark(grp) -> None:
    _in_group(grp, {"phone": BINA})
    _in_group(grp, {"lid": BINA_LID}, group=GROUP_B)
    one, two = await _link(grp), await _link(grp, GROUP_B, "Ops")
    pid = (await _seen(grp, two))["people"][0]["id"]
    await _post(grp, "guest", person_id=pid, guest=True)
    pid = (await _seen(grp, one))["people"][0]["id"]
    await _post(grp, "match", person_id=pid, member=_email("ben"))
    _in_group(grp, {"phone": BINA, "lid": BINA_LID})
    before = (await _audience(grp, two)).participants_version
    await _post(grp, "refresh", chat_id=one)
    aud = await _audience(grp, two)
    assert aud.members == (_email("ben"),) and aud.participants_version > before
    await _post(grp, "unmatch", person_id=pid)
    aud = await _audience(grp, two)
    assert (aud.reason, aud.guests) == ("outsider", ())


@_DB_GATE
async def test_a_match_keeps_the_id_that_another_group_shows(grp) -> None:
    """WhatsApp hides the id in the first group. The next owner of the number
    gets no match, also when no list came between the two."""
    _in_group(grp, {"phone": BINA})
    _in_group(grp, {"phone": BINA, "lid": BINA_LID}, group=GROUP_B)
    one, two = await _link(grp), await _link(grp, GROUP_B, "Ops")
    pid = (await _seen(grp, one))["people"][0]["id"]
    await _post(grp, "match", person_id=pid, member=_email("ben"))
    assert (await _audience(grp, two)).members == (_email("ben"),)
    _in_group(grp, {"phone": BINA, "lid": NEW_LID}, group=GROUP_B)
    await _post(grp, "refresh", chat_id=two)
    assert (await _audience(grp, two)).reason == "outsider"
    # The first group still hides the id. The other one shows who has the number.
    await _post(grp, "refresh", chat_id=one)
    assert (await _audience(grp, one)).reason == "outsider"


@_DB_GATE
async def test_an_old_list_gives_no_id_to_a_match(grp) -> None:
    """The number moved from Dana to Carl. Only an old list still shows Dana's id
    beside it. Dana is in a third group with the id alone."""
    three = "120363000000000003@g.us"
    grp.svc.device(grp.a)["groups"].append({"id": three, "title": "Third", "size": 2})
    _in_group(grp, {"phone": BINA, "lid": BINA_LID}, group=GROUP_B)
    _in_group(grp, {"lid": BINA_LID}, group=three)
    old, dana = await _link(grp, GROUP_B, "Ops"), await _link(grp, three, "Third")
    guest = (await _seen(grp, dana))["people"][0]["id"]
    await _post(grp, "guest", person_id=guest, guest=True)
    _in_group(grp, {"phone": BINA})
    one = await _link(grp)
    pid = (await _seen(grp, one))["people"][0]["id"]
    r = await _post(grp, "match", person_id=pid, member=_email("ben"))
    assert (r.status_code, _code(r)) == (409, "unclear")
    # Dana left the old group, and the new list says so.
    _in_group(grp, {"phone": BINA}, group=GROUP_B)
    await _post(grp, "refresh", chat_id=old)
    assert (await _post(grp, "match", person_id=pid, member=_email("ben"))).status_code == 200
    assert (await _audience(grp, one)).members == (_email("ben"),)
    aud = await _audience(grp, dana)
    assert aud.members == () and [g.address for g in aud.guests] == [BINA_LID]


@_DB_GATE
async def test_an_unlinked_group_gives_no_id_to_a_match(grp) -> None:
    _in_group(grp, {"phone": BINA, "lid": BINA_LID}, group=GROUP_B)
    await _link(grp, GROUP_B, "Ops")
    await _http(grp, "admin", "POST", "/team-chats/whatsapp/unlink", json={"group_id": GROUP_B})
    _in_group(grp, {"phone": BINA})
    one = await _link(grp)
    pid = (await _seen(grp, one))["people"][0]["id"]
    assert (await _post(grp, "match", person_id=pid, member=_email("ben"))).status_code == 200
    rows = _rows(grp.p, grp.a, "SELECT phone, lid FROM team_chat_member_matches "
                               "WHERE organization_id = CAST(:o AS uuid)")
    assert rows == [(BINA, None)]


@_DB_GATE
async def test_an_old_list_gives_no_phone_to_a_match(grp) -> None:
    """Dana had the number. The match of Dana's id is not of the next owner."""
    _in_group(grp, {"phone": BINA, "lid": BINA_LID}, group=GROUP_B)
    await _link(grp, GROUP_B, "Ops")
    _in_group(grp, {"lid": BINA_LID})
    one = await _link(grp)
    pid = (await _seen(grp, one))["people"][0]["id"]
    assert (await _post(grp, "match", person_id=pid, member=_email("ben"))).status_code == 200
    rows = _rows(grp.p, grp.a, "SELECT phone, lid FROM team_chat_member_matches "
                               "WHERE organization_id = CAST(:o AS uuid)")
    assert rows == [(None, BINA_LID)]


@_DB_GATE
async def test_a_phone_with_two_accounts_gets_no_match(grp) -> None:
    three = "120363000000000003@g.us"
    grp.svc.device(grp.a)["groups"].append({"id": three, "title": "Third", "size": 2})
    # The first list is the oldest, so both of the others are fresh.
    _in_group(grp, {"phone": BINA})
    _in_group(grp, {"phone": BINA, "lid": BINA_LID}, group=GROUP_B)
    _in_group(grp, {"phone": BINA, "lid": NEW_LID}, group=three)
    one = await _link(grp)
    await _link(grp, GROUP_B, "Ops")
    await _link(grp, three, "Third")
    pid = (await _seen(grp, one))["people"][0]["id"]
    r = await _post(grp, "match", person_id=pid, member=_email("ben"))
    assert (r.status_code, _code(r)) == (409, "unclear")


@_DB_GATE
async def test_two_matches_that_disagree_name_nobody(grp) -> None:
    _in_group(grp, {"phone": BINA})
    cid = await _link(grp)
    for phone, lid, who in ((BINA, None, "ben"), (CARL, BINA_LID, "owner")):
        _admin(grp.p, grp.a, "INSERT INTO team_chat_member_matches (organization_id, phone, lid, "
                             "user_id) VALUES (CAST(:o AS uuid), :ph, :l, CAST(:u AS uuid))",
               ph=phone, l=lid, u=grp.uid[who])
    assert (await _audience(grp, cid)).members == (_email("ben"),)
    _in_group(grp, {"phone": BINA, "lid": BINA_LID})
    await _post(grp, "refresh", chat_id=cid)
    assert (await _audience(grp, cid)).reason == "outsider"


@_DB_GATE
async def test_an_unlinked_group_blocks_nobody_in_another_one(grp) -> None:
    _in_group(grp, {"phone": BINA, "lid": BINA_LID})
    _in_group(grp, {"lid": BINA_LID}, group=GROUP_B)
    await _link(grp)
    two = await _link(grp, GROUP_B, "Ops")
    _verify(grp, "ben", BINA)
    await _http(grp, "admin", "POST", "/team-chats/whatsapp/unlink", json={"group_id": GROUP_A})
    pid = (await _seen(grp, two))["people"][0]["id"]
    assert (await _post(grp, "match", person_id=pid, member=_email("ben"))).status_code == 200
    assert (await _audience(grp, two)).members == (_email("ben"),)


@_DB_GATE
async def test_a_match_ends_the_guest_mark_and_a_member_is_no_guest(grp) -> None:
    _in_group(grp, {"phone": BINA})
    cid = await _link(grp)
    bina = (await _seen(grp, cid))["people"][0]["id"]
    await _post(grp, "guest", person_id=bina, guest=True)
    await _post(grp, "match", person_id=bina, member=_email("ben"))
    r = await _post(grp, "guest", person_id=bina, guest=True)
    assert (r.status_code, _code(r)) == (409, "is_member")
    await _post(grp, "unmatch", person_id=bina)
    aud = await _audience(grp, cid)
    assert aud.reason == "outsider" and aud.guests == ()


@_DB_GATE
@pytest.mark.parametrize("persons", [
    [{"phone": BINA, "lid": BINA_LID}, {"phone": CARL, "lid": BINA_LID}],
    [{"phone": BINA, "lid": BINA_LID}, {"phone": BINA, "lid": NEW_LID}],
    [{"lid": "3" * 251 + "@lid"}],
])
async def test_a_list_that_does_not_say_who_is_there_pauses(grp, persons) -> None:
    cid = await _link(grp)
    assert not (await _audience(grp, cid)).paused
    _in_group(grp, *persons)
    await _post(grp, "refresh", chat_id=cid)
    assert (await _audience(grp, cid)).reason == "people_unknown"


# ── Dark, the right, the other org, and the end ─────────────────────────────

@_DB_GATE
async def test_off_the_flag_nothing_is_asked_and_nothing_is_stored(grp, monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "team_chats_reply_orgs", "", raising=False)
    cid = await _link(grp)
    assert "/v2/people" not in {p for p, _o in grp.svc.seen}
    assert _count(grp, "team_channel_participants") == 0
    for who in ("admin", "asha"):
        got = [await _http(grp, who, "GET", BASE), await _post(grp, "refresh", who, chat_id=cid),
               await _post(grp, "match", who, person_id=cid, member=_email("ben")),
               await _post(grp, "unmatch", who, person_id=cid),
               await _post(grp, "guest", who, person_id=cid, guest=True)]
        assert {(r.status_code, _code(r)) for r in got} == {(404, "not_found")}, who
    # The writer holds the flag too, not only the routes.
    from acb_common.db import bind_tenant, release_tenant

    token = bind_tenant(grp.a)
    try:
        async with tenant_engine_scope(grp.dsn):
            assert await refresh(cid) is None
    finally:
        release_tenant(token)
    assert "/v2/people" not in {p for p, _o in grp.svc.seen}


@_DB_GATE
async def test_only_an_admin_reads_and_changes_the_people(grp) -> None:
    cid = await _link(grp)
    person = (await _seen(grp, cid))["people"][0]["id"]
    got = [await _http(grp, "asha", "GET", BASE),
           await _post(grp, "refresh", "asha", chat_id=cid),
           await _post(grp, "match", "asha", person_id=person, member=_email("asha")),
           await _post(grp, "unmatch", "asha", person_id=person),
           await _post(grp, "guest", "asha", person_id=person, guest=True)]
    assert {(r.status_code, _code(r)) for r in got} == {(403, "not_allowed")}
    for name, body in (("refresh", {}), ("match", {"person_id": person}),
                       ("guest", {"person_id": person, "guest": "yes"}),
                       ("unmatch", {"person_id": person, "x": 1})):
        assert _code(await _post(grp, name, **body)) == "bad_request", name


@_DB_GATE
async def test_an_admin_of_b_sees_and_changes_no_person_of_a(grp) -> None:
    """Both companies are in the same WhatsApp group."""
    _in_group(grp, {"phone": BINA})
    _in_group(grp, {"phone": BINA}, org=grp.b)
    cid = await _link(grp)
    other = await _link(grp, who="bea", readers=("bea",))
    bina = (await _seen(grp, cid))["people"][0]
    r = await _http(grp, "bea", "GET", BASE)
    assert [g["chat_id"] for g in r.json()["groups"]] == [other]
    assert bina["id"] not in r.text
    for name, body in (("match", {"member": _email("bea")}), ("unmatch", {}),
                       ("guest", {"guest": True})):
        got = await _post(grp, name, "bea", person_id=bina["id"], **body)
        assert (got.status_code, _code(got)) == (404, "no_person"), name
    assert (await _post(grp, "refresh", "bea", chat_id=cid)).status_code == 404
    # A match in A says nothing in B.
    await _post(grp, "match", person_id=bina["id"], member=_email("ben"))
    async with _as(grp, grp.b) as db:
        assert (await channel_audience(db, other)).reason == "outsider"
        assert await channel_audience(db, cid) is None


@_DB_GATE
async def test_the_remove_of_a_group_takes_the_people(grp) -> None:
    cid = await _link(grp)
    assert _count(grp, "team_channel_participants") == 1
    async with _as(grp) as db:
        assert await store.archive_channel(db, cid) is not None
    assert _count(grp, "team_channel_participants") == 0


@_DB_GATE
async def test_the_purge_of_an_admin_keeps_the_match_with_no_name(grp) -> None:
    _in_group(grp, {"phone": BINA}, {"phone": CARL})
    cid = await _link(grp)
    by_phone = {p["phone"]: p for p in (await _seen(grp, cid))["people"]}
    bina, carl = by_phone[BINA], by_phone[CARL]
    await _post(grp, "match", person_id=bina["id"], member=_email("ben"))
    await _post(grp, "guest", person_id=carl["id"], guest=True)
    async with _as(grp) as db:
        assert await people.forget_member(db, grp.uid["admin"]) == 2
    assert _rows(grp.p, grp.a, "SELECT set_by FROM team_chat_member_matches") == [(None,)]
    assert not (await _audience(grp, cid)).paused


@_DB_GATE
async def test_no_log_line_holds_a_phone_an_id_or_a_name(grp, monkeypatch, caplog) -> None:
    import structlog

    shown: list[str] = []

    class _Log:
        def __getattr__(self, level: str) -> Any:
            return lambda event, **kw: shown.append(f"{level} {event} {kw}")

    monkeypatch.setattr(people, "_log", _Log())
    with structlog.testing.capture_logs() as lines:
        cid = await _link(grp)
        grp.svc.device(grp.a)["people"] = {}
        await _post(grp, "refresh", chat_id=cid)
    text = repr(lines) + repr(shown) + caplog.text
    assert shown and "team_chats.people" in shown[0]
    for secret in (ASHA, ASHA_LID, GROUP_A, TITLE):
        assert secret not in text, secret
