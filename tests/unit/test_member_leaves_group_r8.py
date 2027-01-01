"""Tasks 7246 and 7415, R8: a member who leaves acts as nobody else in a linked
WhatsApp group (``whatsapp_assistant_channel.md`` §5.3 and §19.3).

The verified phone is also the proof of who a person in a group is. A removal and a
purge take that proof away. So each must also end an old match and an old guest mark.

Mutations, each red here:

* drop ``people.before_unlink`` from ``members.unlink_whatsapp``: both tests;
* drop the loop over ``_OUTVOTED_SQL`` from it: the first test;
* drop ``before_remove`` from it: the second test.

⚠️ It SKIPS without ``TENANT_LADDER_DATABASE_URL``, and a skip is not a pass.
"""

from __future__ import annotations

import contextlib
from collections.abc import AsyncIterator
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from gateway.routes.admin import members as admin
from gateway.team_channels.audience import channel_audience
from gateway.team_channels.run_tools import open_tag_run
from sqlalchemy import text

from tests.unit import _r8_lists as r8_lists
from tests.unit.test_team_channel_unmatched_r8 import (  # noqa: F401 - the fixtures too
    _DB_GATE,
    BINA,
    BINA_LID,
    CARL,
    _as,
    _audience,
    _email,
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
