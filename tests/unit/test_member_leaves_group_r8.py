"""Tasks 7246, 7415 and 7530, R8: a member who leaves acts as nobody else in a linked
WhatsApp group (``whatsapp_assistant_channel.md`` §5.3 and §19.3).

The verified phone is also the proof of who a person in a group is. A removal and a
purge take that proof away. So each must also end an old match and an old guest mark.

Mutations, each red here:

* drop ``people.before_unlink`` from ``members.unlink_whatsapp``: both tests;
* drop the loop over ``_OUTVOTED_SQL`` from it: the first test;
* drop ``before_remove`` from it: the second test;
* drop ``before_unlink`` from ``link.remove_whatsapp_link``:
  ``test_a_member_who_removes_the_own_link_is_nobody_in_the_group``;
* drop it from ``company._link``: ``test_an_address_that_moves_to_a_new_phone``;
* drop it from ``inbound._activate``: ``test_a_new_link_of_the_same_phone``;
* move it there before the refusals: ``test_a_refused_code_ends_no_match``;
* drop ``before_group_goes`` from ``whatsapp._unlink`` or from ``archive_channel``, or
  the call from ``people.keep``: ``test_a_group_that_was_the_proof_goes``, one case each;
* take the turn after the lock of the code: ``test_a_new_link_and_a_removal_end``.

⚠️ It SKIPS without ``TENANT_LADDER_DATABASE_URL``, and a skip is not a pass.
"""

from __future__ import annotations

import asyncio
import contextlib
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import get_settings
from gateway.routes.admin import members as admin
from gateway.routes.whatsapp_channel import company, inbound
from gateway.routes.whatsapp_channel.link import code_hash, new_code
from gateway.team_channels.audience import channel_audience
from gateway.team_channels.run_tools import open_tag_run
from sqlalchemy import text

from tests.unit import _r8_lists as r8_lists
from tests.unit.test_h3_rls_promotion_rehearsal import _APP_ROLE
from tests.unit.test_team_channel_unmatched_r8 import (  # noqa: F401 - the fixtures too
    _DB_GATE,
    ASHA,
    ASHA_LID,
    BINA,
    BINA_LID,
    CARL,
    GROUP_A,
    GROUP_B,
    _admin,
    _as,
    _audience,
    _email,
    _http,
    _in_group,
    _link,
    _post,
    _rows,
    _seen,
    _tag_by,
    _verify,
    app_engine,
    grp,
    ns,
    promoted,
    wa,
    world,
)

pytestmark = _DB_GATE

CARL_LID = "300000000000003@lid"


class _Undo(Exception):
    """Rolls the whole removal back, because the tests of the file share the members."""


def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    assert "tests/unit/test_member_leaves_group_r8.py" in r8_lists.must_run()


@contextlib.asynccontextmanager
async def _gone(w: Any, door: str, monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[Any]:
    """Ben leaves by *door*. The body reads inside that transaction."""
    async def _an_owner_stays(*_a: Any, **_kw: Any) -> None:
        return None

    monkeypatch.setattr(admin, "assert_owner_survives", _an_owner_stays)
    uid, status = _rows(w.p, w.a, "SELECT id::text, status FROM app_user WHERE organization_id = "
                                  "CAST(:o AS uuid) AND lower(email) = :e", e=_email("ben"))[0]
    member = {"id": uid, "email": _email("ben"), "status": status, "display_name": "Ben"}
    body = admin.remove_member_rows if door == "remove" else admin.purge_member_rows
    with contextlib.suppress(_Undo):
        async with _as(w) as db:
            await body(db, w.a, member, actor_email=_email("admin"))
            yield db
            raise _Undo


@pytest.mark.parametrize("door", ["remove", "purge"])
@pytest.mark.parametrize("kept_id", [False, True], ids=["phone", "account"])
async def test_an_old_match_never_names_a_member_who_left(
    grp: Any, monkeypatch: pytest.MonkeyPatch, door: str, kept_id: bool,  # noqa: F811
) -> None:
    _in_group(grp, {"phone": BINA, "lid": BINA_LID}, {"phone": CARL, "lid": CARL_LID})
    cid = await _link(grp)
    people = {p["phone"]: p["id"] for p in (await _seen(grp, cid))["people"]}
    for phone in (BINA, CARL):
        r = await _post(grp, "match", person_id=people[phone], member=_email("owner"))
        assert r.status_code == 200, r.text
    _verify(grp, "ben", BINA)
    if kept_id:
        await _post(grp, "refresh", chat_id=cid)
    assert await _tag_by(grp, cid, "wa_id", BINA) == _email("ben")
    before = (await _audience(grp, cid)).participants_version
    async with _gone(grp, door, monkeypatch) as db:
        aud = await channel_audience(db, cid)
        assert aud.reason == "outsider" and aud.participants_version > before
        assert await open_tag_run(db, cid, "wa_id", BINA) is None, "he acts as the owner"
        left = (await db.execute(text("SELECT lid FROM team_chat_member_matches"))).scalars().all()
        assert left == [CARL_LID], "the match of another person ended"


@pytest.mark.parametrize("door", ["remove", "purge"])
async def test_an_old_guest_mark_never_comes_back(
    grp: Any, monkeypatch: pytest.MonkeyPatch, door: str,  # noqa: F811
) -> None:
    _in_group(grp, {"phone": BINA, "lid": BINA_LID})
    cid = await _link(grp)
    pid = (await _seen(grp, cid))["people"][0]["id"]
    assert (await _post(grp, "guest", person_id=pid, guest=True)).status_code == 200
    _verify(grp, "ben", BINA)
    assert (await _audience(grp, cid)).members == (_email("ben"),)
    async with _gone(grp, door, monkeypatch) as db:
        aud = await channel_audience(db, cid)
        assert (aud.reason, aud.members, aud.guests) == ("outsider", (), ())


async def test_the_match_of_the_earlier_owner_of_a_number_stays(
    grp: Any, monkeypatch: pytest.MonkeyPatch,  # noqa: F811
) -> None:
    """Ben gets the number of a person who left that group. His link proves nothing
    of them. Mutation: drop ``s.left_at IS NULL`` from ``_OUTVOTED_SQL`` -> red."""
    _in_group(grp, {"phone": BINA, "lid": BINA_LID}, {"phone": CARL, "lid": CARL_LID})
    cid = await _link(grp)
    pid = next(p["id"] for p in (await _seen(grp, cid))["people"] if p["phone"] == BINA)
    assert (await _post(grp, "match", person_id=pid,
                        member=_email("owner"))).status_code == 200
    _in_group(grp, {"phone": CARL, "lid": CARL_LID})
    await _post(grp, "refresh", chat_id=cid)
    _verify(grp, "ben", BINA)
    async with _gone(grp, "remove", monkeypatch) as db:
        left = (await db.execute(text("SELECT lid FROM team_chat_member_matches"))).scalars().all()
        assert left == [BINA_LID]


# ── The link goes, and the member stays (task 7530) ─────────────────────────

DEVICE = "15550000001:1@s.whatsapp.net"


async def _matched(w: Any, *, kept_id: bool = False) -> str:
    """Bina's phone is Ben's. An admin matched it to the owner before, by mistake."""
    _in_group(w, {"phone": ASHA, "lid": ASHA_LID}, {"phone": BINA, "lid": BINA_LID},
              {"phone": CARL, "lid": CARL_LID})
    cid = await _link(w)
    people = {p["phone"]: p["id"] for p in (await _seen(w, cid))["people"]}
    for phone in (BINA, CARL):
        r = await _post(w, "match", person_id=people[phone], member=_email("owner"))
        assert r.status_code == 200, r.text
    _verify(w, "ben", BINA)
    if kept_id:
        await _post(w, "refresh", chat_id=cid)
    assert await _tag_by(w, cid, "wa_id", BINA) == _email("ben")
    return cid


def _matches(w: Any) -> list[str]:
    return sorted(r[0] for r in _rows(
        w.p, w.a, "SELECT lid FROM team_chat_member_matches WHERE organization_id = "
                  "CAST(:o AS uuid)"))


def _link_id(w: Any, who: str) -> str:
    return str(_rows(w.p, w.a, "SELECT id::text FROM whatsapp_member_links WHERE organization_id "
                               "= CAST(:o AS uuid) AND member_email = :e AND status = 'active'",
                     e=_email(who))[0][0])


@pytest.fixture()
def phone_links(grp: Any) -> None:  # noqa: F811
    """The app role may ask for the links of one phone, as on production."""
    with grp.p.admin_engine.begin() as c:
        c.execute(text("GRANT EXECUTE ON FUNCTION public.whatsapp_member_links_for_phone(text) "
                       f"TO {_APP_ROLE}"))


def _code_of(w: Any, who: str) -> tuple[str, dict[str, Any]]:
    """An open code of the member, and its row as ``inbound`` reads it."""
    code = new_code()
    row = {"id": str(uuid.uuid4()), "status": "pending", "member_email": _email(who),
           "organization_id": w.a}
    _admin(w.p, w.a, "INSERT INTO whatsapp_member_links (id, organization_id, member_email, "
                     "status, code_hash, code_expires_at) VALUES (CAST(:i AS uuid), "
                     "CAST(:o AS uuid), :e, 'pending', :h, now() + interval '15 minutes')",
           i=row["id"], e=_email(who), h=code_hash(code))
    return code, row


@pytest.mark.parametrize("kept_id", [False, True], ids=["phone", "account"])
async def test_a_member_who_removes_the_own_link_is_nobody_in_the_group(
    grp: Any, monkeypatch: pytest.MonkeyPatch, kept_id: bool,  # noqa: F811
) -> None:
    monkeypatch.setattr(get_settings(), "whatsapp_team_number_orgs", grp.a, raising=False)
    cid = await _matched(grp, kept_id=kept_id)
    before = (await _audience(grp, cid)).participants_version
    # The link of another member, and an id that nobody has, change nothing.
    for other in (_link_id(grp, "asha"), str(uuid.uuid4())):
        r = await _http(grp, "ben", "DELETE", f"/me/whatsapp-link/{other}")
        assert r.status_code == 404, r.text
    assert _matches(grp) == [BINA_LID, CARL_LID], "a 404 ended a match"
    assert await _tag_by(grp, cid, "wa_id", BINA) == _email("ben")
    r = await _http(grp, "ben", "DELETE", f"/me/whatsapp-link/{_link_id(grp, 'ben')}")
    assert r.status_code == 204, r.text
    assert await _tag_by(grp, cid, "wa_id", BINA) is None, "he acts as the owner"
    aud = await _audience(grp, cid)
    assert aud.reason == "outsider" and aud.participants_version > before
    assert _matches(grp) == [CARL_LID], "the match of another person ended"
    assert _link_id(grp, "asha"), "the link of another member ended"


async def test_an_address_that_moves_to_a_new_phone_leaves_no_old_match(
    grp: Any, monkeypatch: pytest.MonkeyPatch,  # noqa: F811
) -> None:
    """The WhatsApp address of Ben's link shows another phone now, and Asha links it.
    So the link of Ben goes, and the phone in the group is nobody's."""
    async def _quiet(*_a: Any) -> None:
        return None

    monkeypatch.setattr(company, "_reply", _quiet)
    cid = await _matched(grp)
    sender = "300000000000077@lid"
    _admin(grp.p, grp.a, "UPDATE whatsapp_member_links SET device_jid = :d, sender_id = :s "
                         "WHERE organization_id = CAST(:o AS uuid) AND member_email = :e",
           d=DEVICE, s=sender, e=_email("ben"))
    code, _row = _code_of(grp, "asha")
    async with _as(grp):
        said = await company.take(grp.a, {"kind": "link",
            "device": DEVICE, "sender_id": sender, "phone": "919800000066", "id": "3A7530",
            "forwarded": False, "text": f"Link me: {code}"}, datetime.now(UTC))
        await asyncio.gather(*company._LATER)
    assert said == (company.LINKED, "linked")
    assert await _tag_by(grp, cid, "wa_id", BINA) is None, "he acts as the owner"
    assert _matches(grp) == [CARL_LID]


async def test_a_new_link_of_the_same_phone_leaves_no_old_match(
    grp: Any, phone_links: None,  # noqa: F811
) -> None:
    """The new link does not hold the WhatsApp id that the old one kept. So the old
    match ends with the old link, and not only when the new link goes."""
    cid = await _matched(grp, kept_id=True)
    _code, row = _code_of(grp, "ben")
    async with _as(grp) as db:
        assert await inbound._activate(db, row, BINA) == "linked"
    assert _matches(grp) == [CARL_LID]
    assert await _tag_by(grp, cid, "wa_id", BINA) == _email("ben")


@pytest.mark.parametrize("door", ["bot", "company"])
async def test_a_refused_code_ends_no_match(
    grp: Any, phone_links: None, door: str,  # noqa: F811
) -> None:
    """Ben's code comes from the phone of Asha. No link changes, so nothing else does."""
    cid = await _matched(grp)
    before = (await _audience(grp, cid)).participants_version
    code, row = _code_of(grp, "ben")
    async with _as(grp) as db:
        if door == "bot":
            assert await inbound._activate(db, row, ASHA) == "other_person"
        else:
            assert await company.take(grp.a, {
                "kind": "link", "device": DEVICE, "sender_id": ASHA_LID, "phone": ASHA,
                "id": "3A7532", "forwarded": False, "text": f"Link me: {code}"},
                datetime.now(UTC)) == (company.NONE, "link_other_person")
    assert _matches(grp) == [BINA_LID, CARL_LID], "a refused code ended a match"
    assert (await _audience(grp, cid)).participants_version == before


@pytest.mark.parametrize("door", ["bot", "company"])
async def test_a_new_link_and_a_removal_end_with_no_deadlock(
    grp: Any, phone_links: None, monkeypatch: pytest.MonkeyPatch, door: str,  # noqa: F811
) -> None:
    """A removal holds the turn, then it wants the open code. So a new link takes the
    turn first, and it waits there with no lock on the code."""
    async def _quiet(*_a: Any) -> None:
        return None

    from gateway.team_channels import people

    monkeypatch.setattr(company, "_reply", _quiet)
    await _matched(grp)
    code, row = _code_of(grp, "ben")

    async def _new_link() -> Any:
        from acb_common.db import tenant_session

        if door == "company":
            return await company.take(grp.a, {"kind": "link",
                "device": DEVICE, "sender_id": BINA_LID, "phone": BINA, "id": "3A7531",
                "forwarded": False, "text": f"Link me: {code}"}, datetime.now(UTC))
        async with tenant_session(grp.a) as db:
            return await inbound._activate(db, row, BINA)

    async with _as(grp) as db:
        await people.take_turn(db)
        new = asyncio.create_task(_new_link())
        await asyncio.sleep(0.5)
        assert not new.done(), "the new link took no turn"
        await db.execute(text("SET LOCAL lock_timeout = '3s'"))
        held = (await db.execute(text("SELECT id FROM whatsapp_member_links WHERE id = "
                                      "CAST(:i AS uuid) FOR UPDATE"), {"i": row["id"]})).first()
        assert held is not None
        await db.commit()
        said = await asyncio.wait_for(new, 10)
        await asyncio.gather(*company._LATER)
    assert said in ("linked", (company.LINKED, "linked"))


# ── The group that was the proof goes (task 7555) ───────────────────────────

CARL_ROW = {"phone": CARL, "lid": CARL_LID}


@pytest.mark.parametrize("fresh", [True, False], ids=["account", "phone"])
@pytest.mark.parametrize("door", ["unlink", "remove", "leave", "hide", "moved"])
async def test_a_group_that_was_the_proof_goes(
    grp: Any, door: str, fresh: bool,  # noqa: F811
) -> None:
    """Group A shows the phone of Bina, who is Ben. Group B hides it. An admin matched
    Bina to the owner before. In B only the row of A says that it is Ben."""
    _in_group(grp, {"phone": BINA, "lid": BINA_LID}, CARL_ROW)
    _in_group(grp, {"lid": BINA_LID}, CARL_ROW, group=GROUP_B)
    one, two = await _link(grp), await _link(grp, GROUP_B, "Ops")
    people = {p["phone"]: p["id"] for p in (await _seen(grp, two))["people"]}
    for pid in people.values():
        r = await _post(grp, "match", person_id=pid, member=_email("owner"))
        assert r.status_code == 200, r.text
    _verify(grp, "ben", BINA)
    if fresh:
        await _post(grp, "refresh", chat_id=one)
    assert await _tag_by(grp, two, "wa_user_id", BINA_LID) == (_email("ben") if fresh else None)
    before = (await _audience(grp, two)).participants_version
    if door == "unlink":
        r = await _http(grp, "admin", "POST", "/team-chats/whatsapp/unlink",
                        json={"group_id": GROUP_A})
    elif door == "remove":
        r = await _http(grp, "admin", "DELETE", f"/team-chats/{one}")
    else:
        _in_group(grp, CARL_ROW, *{
            "leave": [], "hide": [{"phone": BINA}],
            "moved": [{"phone": BINA, "lid": "300000000000008@lid"}]}[door])
        r = await _post(grp, "refresh", chat_id=one)
    assert r.status_code == 200, r.text
    assert await _tag_by(grp, two, "wa_user_id", BINA_LID) is None, "Ben acts as the owner"
    aud = await _audience(grp, two)
    assert aud.reason == "outsider" and aud.participants_version > before
    assert _matches(grp) == [CARL_LID], "the match of another person ended"


async def test_a_list_that_still_shows_the_person_ends_no_match(grp: Any) -> None:  # noqa: F811
    """A new list with the same people changes nobody, and a person with no verified
    phone keeps the match when they leave."""
    cid = await _matched(grp)
    await _post(grp, "refresh", chat_id=cid)
    assert _matches(grp) == [BINA_LID, CARL_LID]
    _in_group(grp, {"phone": ASHA, "lid": ASHA_LID}, {"phone": BINA, "lid": BINA_LID})
    await _post(grp, "refresh", chat_id=cid)
    assert _matches(grp) == [BINA_LID, CARL_LID]
