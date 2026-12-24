"""R8 — the assistant profile, ``/auth/me/assistant-profile`` (WS-63 PZ-1).

Migration 294 adds ``user_settings.assistant_profile``. The routes in
``routes/admin/assistant_profile.py`` read and write it through the tenant
session. Spec: ``personalization.md`` §4.

What this proves against a REAL Postgres (R8), as the NON-privileged role of
the phase-4 rehearsal (``acb_app_h3rls``: no superuser, no BYPASSRLS), on a
database with the whole ladder (so 239, 240, 259, 284 and 294) and two
organizations:

- a layout save, a My Day save and a number-system save keep the profile,
  and a profile save keeps each of them;
- a second key does not erase the first, because the write merges one key
  with ``jsonb_set``;
- a member with no settings row gets the calendar seed with the new row;
- another organization neither reads nor writes the member's profile, and
  one address in two organizations has two profiles (D15);
- a fact or an alias is edited and deleted in place, and an absent id is 404;
- concurrent adds lose nothing, because each add is one statement;
- a write over a cap rolls back, so the stored profile does not change;
- "forget everything" sets the column NULL and keeps the row;
- the column is nullable with no default (R6).

A hermetic fake agrees with any SQL it is handed, so none of these could be
proved without the database.
"""
from __future__ import annotations

import asyncio
import contextlib
import uuid

import pytest

pytest.importorskip("sqlalchemy")

from acb_auth import UserContext, UserRole, build_access
from acb_common.db import bind_tenant, release_tenant
from fastapi import HTTPException
from sqlalchemy import text

from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

# ⚠️ Every test here needs the real database. Without this gate the suite
# ERRORS where no ladder URL is set (the deploy run), and the deploy stops.
pytestmark = _DB_GATE


def _address() -> str:
    return f"profile.{uuid.uuid4().hex[:8]}@pz1.test"


@pytest.fixture
def db(promoted):  # noqa: F811 — a fixture
    """The promoted catalog, with this module's rows removed after."""
    made: list[str] = []
    promoted.made = made
    yield promoted
    with promoted.admin_engine.begin() as c:
        for email in made:
            c.execute(text("DELETE FROM user_settings WHERE user_id = :u"), {"u": email})
            c.execute(text("DELETE FROM people WHERE email = :u"), {"u": email})


@contextlib.contextmanager
def _tenant(org: str):
    token = bind_tenant(org)
    try:
        yield
    finally:
        release_tenant(token)


def _app_dsn(ns) -> str:
    return ns.app_url.render_as_string(hide_password=False)


def _member(email: str) -> UserContext:
    return UserContext(
        email=email, role=UserRole.EMPLOYEE,
        access=build_access(["feature:tasks", "feature:projects"], roles=["member"]),
    )


def _ap():
    from gateway.routes.admin import assistant_profile

    return assistant_profile


async def _get(org: str, user: UserContext) -> dict:
    with _tenant(org):
        out = await _ap().get_assistant_profile(user=user)
    # PZ-25: ``enabled`` is an answer, not part of the stored profile. So is
    # ``apps``, the app settings over their defaults (BR-2a-1).
    assert isinstance(out.pop("enabled"), bool)
    assert isinstance(out.pop("summaries_enabled"), bool)
    out.pop("apps")
    return out


async def _get_apps(org: str, user: UserContext) -> dict:
    with _tenant(org):
        return (await _ap().get_assistant_profile(user=user))["apps"]


async def _put(org: str, user: UserContext, key: str, value: object) -> dict:
    with _tenant(org):
        return await _ap().put_assistant_profile(body={"key": key, "value": value}, user=user)


async def _add_fact(org: str, user: UserContext, text_: str, kind: str = "about") -> dict:
    with _tenant(org):
        return await _ap().add_fact(body={"text": text_, "kind": kind}, user=user)


def _stored(ns, email: str) -> list[tuple[str, object]]:
    with ns.admin_engine.connect() as c:
        return [tuple(r) for r in c.execute(text(
            "SELECT organization_id::text, assistant_profile FROM user_settings "
            "WHERE user_id = :u ORDER BY 1"), {"u": email})]


_LAYOUT = {"preset": "engineer", "answered": "answered", "pins": ["/projects", "/tasks"]}
_ADDRESS = {"name": "VJ", "formality": "casual", "greeting": "brief"}


# ── The other columns of the row keep each other ───────────────────────────


async def test_the_layout_my_day_and_number_system_saves_keep_the_profile(db) -> None:
    from gateway.routes.admin.me import get_my_shell, put_my_shell
    from gateway.routes.settings import MemberNumberSystemPut, put_member_number_system
    from gateway.routes.shell.prefs import get_feed_prefs, put_feed_prefs

    email = _address()
    db.made.append(email)
    user = _member(email)
    async with tenant_engine_scope(_app_dsn(db)):
        await _put(db.org_a, user, "address", _ADDRESS)
        await _add_fact(db.org_a, user, "Travels every Friday", "routine")
        with _tenant(db.org_a):
            await put_my_shell(body=_LAYOUT, user=user)
            await put_feed_prefs(body={"key": "mutes", "value": ["overdue"]}, user=user)
            await put_member_number_system(
                body=MemberNumberSystemPut(value="international"), user=user)
        profile = await _get(db.org_a, user)
        # And the profile write keeps each of them.
        await _put(db.org_a, user, "learning", False)
        with _tenant(db.org_a):
            shell = await get_my_shell(user=user)
            prefs = await get_feed_prefs(user=user)
    assert profile["address"] == _ADDRESS
    assert [f["text"] for f in profile["facts"]] == ["Travels every Friday"]
    assert (shell["preset"], shell["pins"]) == ("engineer", ["/projects", "/tasks"])
    assert prefs == {"mutes": ["overdue"]}
    with db.admin_engine.connect() as c:
        number = c.execute(text(
            "SELECT number_system FROM user_settings WHERE user_id = :u"),
            {"u": email}).scalar()
    assert number == "international"


async def test_a_second_key_does_not_erase_the_first(db) -> None:
    email = _address()
    db.made.append(email)
    user = _member(email)
    async with tenant_engine_scope(_app_dsn(db)):
        await _put(db.org_a, user, "address", _ADDRESS)
        await _put(db.org_a, user, "style", {"length": "short", "notes": ["Hinglish is fine"]})
        answer = await _put(db.org_a, user, "learning", False)
        again = await _put(db.org_a, user, "address", {"name": "Vijay"})
        read = await _get(db.org_a, user)
    assert answer["address"] == _ADDRESS
    assert answer["style"] == {"length": "short", "notes": ["Hinglish is fine"]}
    assert again == read
    assert read["address"] == {"name": "Vijay"}
    assert read["style"] == {"length": "short", "notes": ["Hinglish is fine"]}
    assert read["learning"] is False
    [(org, stored)] = _stored(db, email)
    assert org == db.org_a
    assert stored["v"] == 1
    assert stored["learning"] is False


async def test_a_member_with_no_row_gets_the_calendar_seed(db) -> None:
    from gateway.routes.tasks.settings import get_user_settings

    email = _address()
    db.made.append(email)
    user = _member(email)
    with db.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO people (id, name, email, status, skills, source, "
            "source_key, organization_id, updated_by, updated_at, working_hours) "
            "VALUES (gen_random_uuid(), 'Profile Seed', :e, 'active', ARRAY[]::text[], "
            "'manual', :k, CAST(:o AS uuid), 'test', now(), "
            "CAST(:wh AS jsonb))"),
            {"e": email, "k": f"manual:{email}", "o": db.org_a,
             "wh": '{"start": "11:00", "end": "15:00"}'})
    assert _stored(db, email) == []
    async with tenant_engine_scope(_app_dsn(db)):
        await _add_fact(db.org_a, user, "First fact")
        with _tenant(db.org_a):
            after = await get_user_settings(user=user)
    # The seed is not the column default, or this test would prove nothing.
    assert (after.day_start_hour, after.day_end_hour) == (10, 16)
    [(org, stored)] = _stored(db, email)
    assert org == db.org_a
    assert stored["v"] == 1
    assert [f["text"] for f in stored["facts"]] == ["First fact"]


# ── The tenant wall ────────────────────────────────────────────────────────


async def test_another_organization_neither_reads_nor_writes_the_profile(
    db, app_engine,  # noqa: F811
) -> None:
    email = _address()
    db.made.append(email)
    user = _member(email)
    async with tenant_engine_scope(_app_dsn(db)):
        await _put(db.org_a, user, "address", _ADDRESS)
        fact = await _add_fact(db.org_a, user, "Org A fact")
        # The same address in org B has the empty profile there.
        assert await _get(db.org_b, user) == _ap().empty_profile()
        # Org B cannot edit or delete org A's fact by its id.
        for call in (
            lambda: _ap().edit_fact(fact["id"], body={"text": "taken"}, user=user),
            lambda: _ap().delete_fact(fact["id"], user=user),
        ):
            with _tenant(db.org_b), pytest.raises(HTTPException) as exc:
                await call()
            assert exc.value.status_code == 404
        # A save in org B makes org B's own row, and org A's stays.
        await _put(db.org_b, user, "address", {"name": "Bee"})
        a = await _get(db.org_a, user)
        b = await _get(db.org_b, user)
    assert a["address"] == _ADDRESS
    assert [f["text"] for f in a["facts"]] == ["Org A fact"]
    assert b["address"] == {"name": "Bee"} and b["facts"] == []
    assert [org for org, _ in _stored(db, email)] == sorted([db.org_a, db.org_b])

    # A raw session bound to org B sees no row of org A, and cannot change it.
    with app_engine.begin() as c:
        c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": db.org_b})
        seen = c.execute(text(
            "SELECT count(*) FROM user_settings "
            "WHERE user_id = :u AND organization_id = CAST(:a AS uuid)"),
            {"u": email, "a": db.org_a}).scalar()
        changed = c.execute(text(
            "UPDATE user_settings SET assistant_profile = NULL "
            "WHERE user_id = :u AND organization_id = CAST(:a AS uuid)"),
            {"u": email, "a": db.org_a}).rowcount
    assert (seen, changed) == (0, 0)
    assert dict(_stored(db, email))[db.org_a]["address"] == _ADDRESS


async def test_forget_in_one_org_keeps_the_other_org_s_profile(db) -> None:
    email = _address()
    db.made.append(email)
    user = _member(email)
    async with tenant_engine_scope(_app_dsn(db)):
        await _put(db.org_a, user, "address", {"name": "Ay"})
        await _put(db.org_b, user, "address", {"name": "Bee"})
        with _tenant(db.org_b):
            await _ap().delete_assistant_profile(user=user)
        a = await _get(db.org_a, user)
        b = await _get(db.org_b, user)
    assert a["address"] == {"name": "Ay"}
    assert b == _ap().empty_profile()
    stored = dict(_stored(db, email))
    assert stored[db.org_b] is None
    assert stored[db.org_a]["address"] == {"name": "Ay"}


# ── Items ──────────────────────────────────────────────────────────────────


async def test_a_fact_and_an_alias_are_edited_and_deleted_in_place(db) -> None:
    email = _address()
    db.made.append(email)
    user = _member(email)
    # PZ-5: an alias address must be a person of the org.
    raj, moved_to = _address(), _address()
    db.made += [raj, moved_to]
    with db.admin_engine.begin() as c:
        for who in (raj, moved_to):
            c.execute(text(
                "INSERT INTO people (id, name, email, status, skills, source, "
                "source_key, organization_id, updated_by, updated_at) "
                "VALUES (gen_random_uuid(), 'Raj', :e, 'active', ARRAY[]::text[], "
                "'manual', :k, CAST(:o AS uuid), 'test', now())"),
                {"e": who, "k": f"manual:{who}", "o": db.org_a})
    async with tenant_engine_scope(_app_dsn(db)):
        one = await _add_fact(db.org_a, user, "One", "about")
        two = await _add_fact(db.org_a, user, "Two", "work")
        three = await _add_fact(db.org_a, user, "Three", "routine")
        with _tenant(db.org_a):
            edited = await _ap().edit_fact(two["id"], body={"kind": "preference"}, user=user)
            await _ap().delete_fact(one["id"], user=user)
            with pytest.raises(HTTPException) as gone:
                await _ap().delete_fact(one["id"], user=user)
            with pytest.raises(HTTPException) as absent:
                await _ap().edit_fact("f-none", body={"text": "x"}, user=user)
            alias = await _ap().add_alias(body={"alias": "Raj", "email": raj}, user=user)
            moved = await _ap().edit_alias(alias["id"], body={"email": moved_to}, user=user)
        read = await _get(db.org_a, user)
        with _tenant(db.org_a):
            await _ap().delete_alias(alias["id"], user=user)
        after = await _get(db.org_a, user)
    assert (gone.value.status_code, absent.value.status_code) == (404, 404)
    assert edited == {**two, "kind": "preference"}
    # The order stays, and the third fact is untouched.
    assert read["facts"] == [{**two, "kind": "preference"}, three]
    assert moved == {"id": alias["id"], "alias": "Raj", "email": moved_to}
    assert read["aliases"] == [moved]
    assert after["aliases"] == []
    assert after["facts"] == read["facts"]


async def test_concurrent_adds_lose_nothing(db) -> None:
    """Each add is one statement under the row lock. A read-modify-write
    across two statements would lose some of these."""
    email = _address()
    db.made.append(email)
    user = _member(email)
    async with tenant_engine_scope(_app_dsn(db)):
        # The first wave races the INSERT of the row itself.
        await asyncio.gather(*(_add_fact(db.org_a, user, f"fact {i}") for i in range(6)))
        await asyncio.gather(*(_add_fact(db.org_a, user, f"fact {i}") for i in range(6, 12)))
        read = await _get(db.org_a, user)
    assert sorted(f["text"] for f in read["facts"]) == sorted(f"fact {i}" for i in range(12))
    assert len({f["id"] for f in read["facts"]}) == 12
    [(_, stored)] = _stored(db, email)
    assert len(stored["facts"]) == 12


async def test_a_write_over_a_cap_rolls_back(db) -> None:
    email = _address()
    db.made.append(email)
    user = _member(email)
    async with tenant_engine_scope(_app_dsn(db)):
        # 15 facts of 300 characters hold about 5,500 characters.
        for i in range(15):
            await _add_fact(db.org_a, user, f"{i:02d}" + "x" * 298)
        before = _stored(db, email)
        with pytest.raises(HTTPException) as over:
            for i in range(15, 20):
                await _add_fact(db.org_a, user, f"{i:02d}" + "x" * 298)
        after_add = _stored(db, email)
        n = len(after_add[0][1]["facts"])
        with pytest.raises(HTTPException) as style:
            await _put(db.org_a, user, "style", {"notes": ["y" * 200] * 5})
    assert over.value.status_code == 422
    assert over.value.detail == "profile exceeds 6000 characters"
    assert 15 <= n < 20
    assert len(before[0][1]["facts"]) == 15
    assert _ap().profile_size(after_add[0][1]) <= _ap().PROFILE_MAX
    assert style.value.status_code == 422
    assert _stored(db, email) == after_add


# ── Forget everything ──────────────────────────────────────────────────────


async def test_forget_sets_the_column_null_and_keeps_the_row(db) -> None:
    from gateway.routes.shell.prefs import put_feed_prefs

    email = _address()
    db.made.append(email)
    user = _member(email)
    async with tenant_engine_scope(_app_dsn(db)):
        await _put(db.org_a, user, "address", _ADDRESS)
        with _tenant(db.org_a):
            await put_feed_prefs(body={"key": "mutes", "value": ["overdue"]}, user=user)
            await _ap().delete_assistant_profile(user=user)
        read = await _get(db.org_a, user)
    assert read == _ap().empty_profile()
    with db.admin_engine.connect() as c:
        row = c.execute(text(
            "SELECT assistant_profile, my_day_prefs FROM user_settings "
            "WHERE user_id = :u"), {"u": email}).one()
    assert tuple(row) == (None, {"mutes": ["overdue"]})


async def test_an_app_setting_merges_and_the_brief_reads_it(db) -> None:
    """BR-2a-1 repair round 1, P1-3. ``PUT`` of ``apps`` merges the keys of
    the one app, keeps the other keys and the words, and the brief's one
    reader (``member_app_prefs``) reads the value that the member set."""
    from acb_common import assistant_profile

    email = _address()
    db.made.append(email)
    user = _member(email)
    async with tenant_engine_scope(_app_dsn(db)):
        await _put(db.org_a, user, "address", _ADDRESS)
        await _put(db.org_a, user, "apps", {"brief": {"enabled": False}})
        answer = await _put(db.org_a, user, "apps", {"brief": {"brief_time": "06:45"}})
        apps = await _get_apps(db.org_a, user)
        read = await _get(db.org_a, user)
        with _tenant(db.org_a):
            from gateway.db import tenant_session

            async with tenant_session() as session:
                prefs = await assistant_profile.member_app_prefs(
                    session, db.org_a, email.upper(), "brief")
    want = {"enabled": False, "brief_time": "06:45", "closeout_time": "18:30"}
    assert answer["apps"]["brief"] == apps["brief"] == prefs == want
    assert read["address"] == _ADDRESS
    [(_org, stored)] = _stored(db, email)
    assert stored["apps"] == {"brief": {"enabled": False, "brief_time": "06:45"}}


async def test_forget_keeps_the_app_settings(db) -> None:
    """BR-2a-1 repair round 1, P1-3. Forget-all takes the member's words,
    and keeps the app settings: an opt-out of the brief stays an opt-out."""
    email = _address()
    db.made.append(email)
    user = _member(email)
    async with tenant_engine_scope(_app_dsn(db)):
        await _put(db.org_a, user, "address", _ADDRESS)
        await _add_fact(db.org_a, user, "Travels every Friday", "routine")
        await _put(db.org_a, user, "apps", {"brief": {"enabled": False}})
        with _tenant(db.org_a):
            await _ap().delete_assistant_profile(user=user)
        read = await _get(db.org_a, user)
        apps = await _get_apps(db.org_a, user)
    assert read == _ap().empty_profile()
    assert apps["brief"]["enabled"] is False
    assert _stored(db, email) == [(db.org_a, {"v": 1, "apps": {"brief": {"enabled": False}}})]


async def test_the_follow_up_setting_is_stored_for_one_member_of_one_org(db) -> None:
    """Task 4002. ``apps.chat.follow_up_suggestions`` is off until the member
    stores true. It merges beside the summaries switch, Forget keeps it, and
    no other member and no other org reads it."""
    email, other = _address(), _address()
    db.made.extend([email, other])
    user = _member(email)
    unset = {"summaries": True, "follow_up_suggestions": False, "voice_language": "auto"}
    on = {"summaries": False, "follow_up_suggestions": True, "voice_language": "auto"}
    async with tenant_engine_scope(_app_dsn(db)):
        assert (await _get_apps(db.org_a, user))["chat"] == unset
        await _put(db.org_a, user, "apps", {"chat": {"summaries": False}})
        answer = await _put(db.org_a, user, "apps",
                            {"chat": {"follow_up_suggestions": True}})
        assert answer["apps"]["chat"] == on
        assert (await _get_apps(db.org_a, user))["chat"] == on
        assert (await _get_apps(db.org_a, _member(other)))["chat"] == unset
        assert (await _get_apps(db.org_b, user))["chat"] == unset
        with _tenant(db.org_a):
            await _ap().delete_assistant_profile(user=user)
        assert (await _get_apps(db.org_a, user))["chat"] == on
        await _put(db.org_a, user, "apps", {"chat": {"follow_up_suggestions": False}})
        assert (await _get_apps(db.org_a, user))["chat"] == {
            "summaries": False, "follow_up_suggestions": False, "voice_language": "auto"}
    [(org, stored)] = _stored(db, email)
    assert org == db.org_a
    assert stored["apps"] == {"chat": {"summaries": False, "follow_up_suggestions": False}}


def test_an_unbound_write_is_refused(db, app_engine) -> None:  # noqa: F811
    ap = _ap()
    from gateway.routes.tasks.settings import upsert_settings_sql
    from sqlalchemy.exc import DBAPIError

    email = _address()
    db.made.append(email)
    sql = upsert_settings_sql(["assistant_profile"], lambda k: ap._NEW_KEY,
                              update=["assistant_profile"],
                              merge={"assistant_profile": ap._MERGE_KEY})
    with pytest.raises(DBAPIError), app_engine.begin() as c:
        c.execute(text(sql), {"uid": email, "pkey": "learning", "pval": "false"})
    assert _stored(db, email) == []


# ── The column ─────────────────────────────────────────────────────────────


def test_the_column_is_nullable_jsonb_with_no_default(db) -> None:
    with db.admin_engine.connect() as c:
        row = c.execute(text(
            "SELECT data_type, is_nullable, column_default "
            "FROM information_schema.columns "
            "WHERE table_name = 'user_settings' AND column_name = 'assistant_profile'"
        )).one()
    assert tuple(row) == ("jsonb", "YES", None)


# ── A write from the chat (PZ-6a, X-Profile-Via) ───────────────────────────


def _person(db, email: str) -> None:
    with db.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO people (id, name, email, status, skills, source, "
            "source_key, organization_id, updated_by, updated_at) "
            "VALUES (gen_random_uuid(), 'Raj', :e, 'active', ARRAY[]::text[], "
            "'manual', :k, CAST(:o AS uuid), 'test', now())"),
            {"e": email, "k": f"manual:{email}", "o": db.org_a})


async def test_a_chat_write_refuses_with_learning_off_and_a_settings_write_works(db) -> None:
    """The header can only restrict: with ``learning`` off every chat write
    is a 409 and the stored profile does not move. Settings (no header)
    still writes, and labels its fact ``settings``."""
    email, raj = _address(), _address()
    db.made += [email, raj]
    _person(db, raj)
    user = _member(email)
    async with tenant_engine_scope(_app_dsn(db)):
        kept = await _add_fact(db.org_a, user, "Kept", "about")
        with _tenant(db.org_a):
            alias = await _ap().add_alias(body={"alias": "Raj", "email": raj}, user=user)
        await _put(db.org_a, user, "learning", False)
        before = _stored(db, email)
        ap = _ap()
        refused: list[int] = []
        with _tenant(db.org_a):
            for call in (
                lambda: ap.add_fact(body={"text": "New", "kind": "about"}, user=user,
                                    x_profile_via="chat"),
                lambda: ap.edit_fact(kept["id"], body={"text": "x"}, user=user,
                                     x_profile_via="chat"),
                lambda: ap.delete_fact(kept["id"], user=user, x_profile_via="whatsapp"),
                lambda: ap.put_assistant_profile(
                    body={"key": "style", "value": {"length": "short"}}, user=user,
                    x_profile_via="chat"),
                lambda: ap.add_alias(body={"alias": "Sam", "email": raj}, user=user,
                                     x_profile_via="chat"),
                lambda: ap.edit_alias(alias["id"], body={"alias": "R"}, user=user,
                                      x_profile_via="chat"),
                lambda: ap.delete_alias(alias["id"], user=user, x_profile_via="chat"),
            ):
                with pytest.raises(HTTPException) as exc:
                    await call()
                refused.append(exc.value.status_code)
                assert exc.value.detail == "learning_off"
        assert _stored(db, email) == before
        settings = await _add_fact(db.org_a, user, "From Settings", "work")
    assert refused == [409] * 7
    assert settings["source"] == "settings"
    assert _stored_learning(db, email) is False


def _stored_learning(db, email: str) -> object:
    ((_org, stored),) = _stored(db, email)
    return stored.get("learning")


async def test_a_chat_write_sets_the_voice_language_and_no_other_app_key(db) -> None:
    """VLANG-1 (task 4553). With the chat header, ``apps.chat.voice_language``
    merges into the row beside the other keys. Every other key of ``apps``
    stays a Settings act (a 422), and the wrong value is a 422. The chat write
    records its own ``last_change`` (the next test undoes it).

    Mutation: let the gate pass ``summaries`` -> the 422 below is a 200 -> red.
    Mutation: rebuild ``apps`` from the chat value alone -> the kept
    ``summaries`` key drops -> red."""
    email = _address()
    db.made.append(email)
    user = _member(email)
    async with tenant_engine_scope(_app_dsn(db)):
        await _put(db.org_a, user, "apps", {"chat": {"summaries": False}})
        ap = _ap()
        with _tenant(db.org_a):
            answer = await ap.put_assistant_profile(
                body={"key": "apps", "value": {"chat": {"voice_language": "hi-IN"}}},
                user=user, x_profile_via="chat")
        assert answer["apps"]["chat"]["voice_language"] == "hi-IN"
        assert answer["apps"]["chat"]["summaries"] is False
        for body in (
            {"key": "apps", "value": {"chat": {"summaries": True}}},
            {"key": "apps", "value": {"brief": {"enabled": False}}},
            {"key": "apps", "value": {"chat": {"voice_language": "fr-FR"}}},
            {"key": "apps", "value": {"chat": {"voice_language": "hi-IN", "summaries": True}}},
        ):
            with _tenant(db.org_a), pytest.raises(HTTPException) as exc:
                await ap.put_assistant_profile(body=body, user=user, x_profile_via="chat")
            assert exc.value.status_code == 422
        # Settings sets it too, with no header.
        await _put(db.org_a, user, "apps", {"chat": {"voice_language": "hinglish"}})
        assert (await _get_apps(db.org_a, user))["chat"]["voice_language"] == "hinglish"
    ((_org, stored),) = _stored(db, email)
    assert stored["apps"] == {"chat": {"summaries": False, "voice_language": "hinglish"}}
    assert stored["last_change"]["key"] == "apps"


async def _chat_put(org: str, user: UserContext, key: str, value: object, via: str = "chat") -> dict:
    with _tenant(org):
        return await _ap().put_assistant_profile(
            body={"key": key, "value": value}, user=user, x_profile_via=via)


async def _undo(org: str, user: UserContext) -> dict:
    with _tenant(org):
        return await _ap().undo_assistant_profile(user=user, x_profile_via="chat")


async def test_undo_after_a_voice_change_restores_the_voice_and_keeps_the_name(db) -> None:
    """VLANG-1 P1. "Call me VJ", then "voice Hindi", then "undo that": the voice
    goes back, and the name stays. A chat write of ``apps`` records its own undo.

    Mutation: record no ``last_change`` for ``apps`` -> the undo reverts the
    name and Hindi stays -> red."""
    email = _address()
    db.made.append(email)
    user = _member(email)
    async with tenant_engine_scope(_app_dsn(db)):
        await _chat_put(db.org_a, user, "address", {"name": "VJ"})
        await _chat_put(db.org_a, user, "apps", {"chat": {"voice_language": "hi-IN"}})
        assert (await _get_apps(db.org_a, user))["chat"]["voice_language"] == "hi-IN"
        out = await _undo(db.org_a, user)
        assert out["undone"]["key"] == "apps"
        assert (await _get_apps(db.org_a, user))["chat"]["voice_language"] == "auto"
        assert (await _get(db.org_a, user))["address"]["name"] == "VJ"
    ((_org, stored),) = _stored(db, email)
    assert "voice_language" not in stored["apps"]["chat"]
    assert "last_change" not in stored


async def test_undo_of_a_voice_change_alone_restores_the_old_value(db) -> None:
    """A Settings value Hindi, a chat change to Tamil, then undo: Hindi again.
    A second undo finds nothing, and a later Settings edit blocks the undo."""
    email = _address()
    db.made.append(email)
    user = _member(email)
    async with tenant_engine_scope(_app_dsn(db)):
        await _put(db.org_a, user, "apps", {"chat": {"summaries": False, "voice_language": "hi-IN"}})
        await _chat_put(db.org_a, user, "apps", {"chat": {"voice_language": "ta-IN"}})
        await _undo(db.org_a, user)
        chat = (await _get_apps(db.org_a, user))["chat"]
        assert chat["voice_language"] == "hi-IN"
        assert chat["summaries"] is False
        with pytest.raises(HTTPException) as nothing:
            await _undo(db.org_a, user)
        assert nothing.value.status_code == 404
        await _chat_put(db.org_a, user, "apps", {"chat": {"voice_language": "ta-IN"}})
        await _put(db.org_a, user, "apps", {"chat": {"voice_language": "te-IN"}})
        with pytest.raises(HTTPException) as changed:
            await _undo(db.org_a, user)
        assert changed.value.status_code == 404
        assert (await _get_apps(db.org_a, user))["chat"]["voice_language"] == "te-IN"


async def test_undo_with_two_rows_of_two_cases_never_reverts_the_name(db) -> None:
    """VLANG-1. The member has two settings rows that differ only in case. The
    row that holds ``apps`` is the upper one, and the session's row is the
    lower one, with a recent name change. The chat write of the voice language
    lands in the upper row, and it clears ``last_change`` of the session's row.
    So "undo that" answers nothing to undo, and the name stays.

    Mutation: skip the clear -> the undo reverts the name -> red."""
    import json
    import time

    email = _address()
    upper = email.upper()
    db.made += [email, upper]
    user = _member(email)
    named = {"v": 1, "address": {"name": "VJ"},
             "last_change": {"op": "put", "key": "address", "after": {"name": "VJ"},
                             "prior": {}, "at": int(time.time())}}
    with db.admin_engine.begin() as c:
        for uid, prof in ((email, named), (upper, {"v": 1, "apps": {"chat": {"summaries": False}}})):
            c.execute(text(
                "INSERT INTO user_settings (user_id, organization_id, assistant_profile) "
                "VALUES (:u, CAST(:org AS uuid), CAST(:p AS jsonb))"),
                {"u": uid, "org": db.org_a, "p": json.dumps(prof)})
    async with tenant_engine_scope(_app_dsn(db)):
        await _chat_put(db.org_a, user, "apps", {"chat": {"voice_language": "hi-IN"}})
        with pytest.raises(HTTPException) as nothing:
            await _undo(db.org_a, user)
        assert nothing.value.status_code == 404
    rows = {uid: prof for uid, prof in _rows_of(db, email)}
    assert rows[email]["address"] == {"name": "VJ"}
    assert "last_change" not in rows[email]
    assert rows[upper]["apps"]["chat"]["voice_language"] == "hi-IN"


def _rows_of(ns, email: str) -> list[tuple[str, dict]]:
    with ns.admin_engine.connect() as c:
        return [(r[0], r[1]) for r in c.execute(text(
            "SELECT user_id, assistant_profile FROM user_settings "
            "WHERE lower(user_id) = lower(:u)"), {"u": email})]


async def test_the_route_reads_the_stored_voice_language_and_sends_it(db, monkeypatch) -> None:
    """VLANG-2 on a real database. The member's stored ``apps.chat.voice_language``
    reaches the Console as the form field ``language``. Only the HTTP call to
    the Console is stubbed: ``_voice_language`` is the real read.

    Mutation: read the preference of another member or org -> auto -> red."""
    import httpx
    from acb_auth import console_resolve
    from acb_common import tenant_redis
    from acb_common.settings import get_settings
    from gateway.routes import chat_transcribe as ct
    from starlette.requests import Request

    from tests.unit.test_chat_transcribe import FakeConsole, FakeRedis, wav_clip

    email = _address()
    db.made.append(email)
    user = UserContext(email=email, role=UserRole.EMPLOYEE, organization_id=db.org_a,
                       access=build_access(["feature:chat"], roles=["member"]))
    console, redis = FakeConsole(), FakeRedis()
    monkeypatch.setenv("CUSTOMER_CONSOLE_URL", "https://console.metorite.test")
    monkeypatch.setenv("CUSTOMER_CONSOLE_ORG_KEY", "cc_live_abcd_secretsecretsecret")
    monkeypatch.setenv("ROUTER_SERVING_ENABLED", "true")
    monkeypatch.setenv("CHAT_VOICE_ORGS", db.org_a)
    get_settings.cache_clear()
    monkeypatch.setattr(console_resolve, "_new_http_client", console.client)
    monkeypatch.setattr(tenant_redis, "get_tenant_redis", lambda **_: redis)

    def _request() -> Request:
        built = httpx.Request("POST", "http://gw.test/chat/transcribe",
                              files={"file": ("clip.wav", wav_clip(3), "audio/wav")})
        body = built.read()
        sent = {"done": False}

        async def receive() -> dict:
            if sent["done"]:
                return {"type": "http.disconnect"}
            sent["done"] = True
            return {"type": "http.request", "body": body, "more_body": False}

        scope = {"type": "http", "method": "POST", "path": "/chat/transcribe",
                 "headers": [(k.lower().encode(), v.encode()) for k, v in built.headers.items()]}
        return Request(scope, receive)

    form = 'name="language"' + chr(13) + chr(10) + chr(13) + chr(10)
    try:
        async with tenant_engine_scope(_app_dsn(db)):
            with _tenant(db.org_a):
                await ct.transcribe(_request(), user=user)
            assert form + "auto" + chr(13) in console.requests[0].content.decode("latin-1")
            await _put(db.org_a, user, "apps", {"chat": {"voice_language": "hi-IN"}})
            with _tenant(db.org_a):
                await ct.transcribe(_request(), user=user)
            assert form + "hi-IN" + chr(13) in console.requests[1].content.decode("latin-1")
            # Another org holds no value for this address: auto.
            with _tenant(db.org_b):
                assert await ct._voice_language(db.org_b, email) == "auto"
    finally:
        get_settings.cache_clear()


async def test_a_chat_fact_takes_its_channel_as_source(db) -> None:
    email = _address()
    db.made.append(email)
    user = _member(email)
    async with tenant_engine_scope(_app_dsn(db)):
        with _tenant(db.org_a):
            chat = await _ap().add_fact(body={"text": "A", "kind": "about"}, user=user,
                                        x_profile_via="chat")
            wa = await _ap().add_fact(body={"text": "B", "kind": "about"}, user=user,
                                      x_profile_via="whatsapp")
            with pytest.raises(HTTPException) as bad:
                await _ap().add_fact(body={"text": "C", "kind": "about"}, user=user,
                                     x_profile_via="settings")
            with pytest.raises(HTTPException) as switch:
                await _ap().put_assistant_profile(body={"key": "learning", "value": True},
                                                  user=user, x_profile_via="chat")
        read = await _get(db.org_a, user)
    assert (chat["source"], wa["source"]) == ("chat", "whatsapp")
    assert (bad.value.status_code, switch.value.status_code) == (422, 422)
    assert [f["text"] for f in read["facts"]] == ["A", "B"]



# ── PZ-6a fix round 1: forget-all, the no-row race, and the last change ────


async def test_a_chat_forget_all_is_a_422_and_changes_nothing(db) -> None:
    email = _address()
    db.made.append(email)
    user = _member(email)
    async with tenant_engine_scope(_app_dsn(db)):
        await _add_fact(db.org_a, user, "Kept", "about")
        before = _stored(db, email)
        with _tenant(db.org_a), pytest.raises(HTTPException) as exc:
            await _ap().delete_assistant_profile(user=user, x_profile_via="chat")
    assert exc.value.status_code == 422
    assert _stored(db, email) == before


async def test_a_chat_write_never_lands_on_a_row_with_learning_off(db, monkeypatch) -> None:
    """The no-row race: the gate reads no row (learning defaults to true),
    then a Settings write makes the row with the switch off. The chat
    upsert carries the guard, so it changes nothing and is a 409."""
    email = _address()
    db.made.append(email)
    user = _member(email)
    ap = _ap()
    real_gate = ap._learning_gate

    async def _gate_then_switch_off(dbs, uid, via) -> None:
        await real_gate(dbs, uid, via)
        with db.admin_engine.begin() as c:
            c.execute(text(
                "INSERT INTO user_settings (organization_id, user_id, assistant_profile) "
                "VALUES (CAST(:o AS uuid), :u, CAST('{\"learning\": false}' AS jsonb))"),
                {"o": db.org_a, "u": email})

    monkeypatch.setattr(ap, "_learning_gate", _gate_then_switch_off)
    async with tenant_engine_scope(_app_dsn(db)):
        with _tenant(db.org_a), pytest.raises(HTTPException) as exc:
            await ap.add_fact(body={"text": "Raced", "kind": "about"}, user=user,
                              x_profile_via="chat")
    assert (exc.value.status_code, exc.value.detail) == (409, "learning_off")
    ((_org, stored),) = _stored(db, email)
    assert stored == {"learning": False}


async def _chat(call, org: str):
    with _tenant(org):
        return await call()


async def _undo(org: str, user: UserContext) -> dict:
    return await _chat(lambda: _ap().undo_assistant_profile(user=user, x_profile_via="chat"),
                       org)


async def test_set_then_undo_restores_the_prior_whole_object(db) -> None:
    email = _address()
    db.made.append(email)
    user = _member(email)
    ap = _ap()
    async with tenant_engine_scope(_app_dsn(db)):
        await _put(db.org_a, user, "style", {"length": "short", "language": "en"})
        await _chat(lambda: ap.put_assistant_profile(
            body={"key": "style", "value": {"length": "detailed"}}, user=user,
            x_profile_via="chat"), db.org_a)
        ((_o, mid),) = _stored(db, email)
        # PZ-52: the write adds the list of one beside ``language``.
        assert mid["last_change"]["prior"] == {
            "length": "short", "language": "en", "languages": ["en"]}
        assert "last_change" not in await _get(db.org_a, user)
        done = await _undo(db.org_a, user)
        read = await _get(db.org_a, user)
    assert done == {"undone": {"op": "put", "key": "style"}}
    assert read["style"] == {"length": "short", "language": "en", "languages": ["en"]}
    ((_o, stored),) = _stored(db, email)
    assert "last_change" not in stored


async def test_alias_change_and_remove_then_undo_restore(db) -> None:
    email, raj, raj2 = _address(), _address(), _address()
    db.made += [email, raj, raj2]
    _person(db, raj)
    _person(db, raj2)
    user = _member(email)
    ap = _ap()
    async with tenant_engine_scope(_app_dsn(db)):
        with _tenant(db.org_a):
            alias = await ap.add_alias(body={"alias": "Raj", "email": raj}, user=user)
        await _chat(lambda: ap.edit_alias(alias["id"], body={"email": raj2}, user=user,
                                          x_profile_via="chat"), db.org_a)
        await _undo(db.org_a, user)
        changed_back = (await _get(db.org_a, user))["aliases"]
        await _chat(lambda: ap.delete_alias(alias["id"], user=user, x_profile_via="chat"),
                    db.org_a)
        assert (await _get(db.org_a, user))["aliases"] == []
        await _undo(db.org_a, user)
        removed_back = (await _get(db.org_a, user))["aliases"]
    assert changed_back == [{"id": alias["id"], "alias": "Raj", "email": raj}]
    assert removed_back == changed_back


async def test_forget_then_undo_re_adds_the_text(db) -> None:
    email = _address()
    db.made.append(email)
    user = _member(email)
    ap = _ap()
    async with tenant_engine_scope(_app_dsn(db)):
        fact = await _chat(lambda: ap.add_fact(body={"text": "I work from Pune", "kind": "work"},
                                               user=user, x_profile_via="chat"), db.org_a)
        await _chat(lambda: ap.delete_fact(fact["id"], user=user, x_profile_via="chat"),
                    db.org_a)
        await _undo(db.org_a, user)
        read = await _get(db.org_a, user)
    assert [(f["id"], f["text"], f["source"]) for f in read["facts"]] == [
        (fact["id"], "I work from Pune", "chat")]


async def test_a_stale_change_and_a_second_undo_refuse(db) -> None:
    email = _address()
    db.made.append(email)
    user = _member(email)
    ap = _ap()
    async with tenant_engine_scope(_app_dsn(db)):
        await _chat(lambda: ap.add_fact(body={"text": "One", "kind": "about"}, user=user,
                                        x_profile_via="chat"), db.org_a)
        two = await _chat(lambda: ap.add_fact(body={"text": "Two", "kind": "about"},
                                              user=user, x_profile_via="chat"), db.org_a)
        await _undo(db.org_a, user)
        assert [f["text"] for f in (await _get(db.org_a, user))["facts"]] == ["One"]
        with pytest.raises(HTTPException) as again:
            await _undo(db.org_a, user)
        await _chat(lambda: ap.add_fact(body={"text": "Three", "kind": "about"}, user=user,
                                        x_profile_via="chat"), db.org_a)
        with db.admin_engine.begin() as c:
            c.execute(text(
                "UPDATE user_settings SET assistant_profile = jsonb_set(assistant_profile, "
                "ARRAY['last_change', 'at'], to_jsonb(1)) WHERE user_id = :u"), {"u": email})
        with pytest.raises(HTTPException) as stale:
            await _undo(db.org_a, user)
        with pytest.raises(HTTPException) as web:
            await _chat(lambda: ap.undo_assistant_profile(user=user), db.org_a)
        read = await _get(db.org_a, user)
    assert two["text"] == "Two"
    assert (again.value.status_code, again.value.detail) == (404, "nothing_to_undo")
    assert (stale.value.status_code, stale.value.detail) == (404, "too_old")
    assert web.value.status_code == 422
    assert [f["text"] for f in read["facts"]] == ["One", "Three"]


async def test_an_undo_after_a_settings_edit_of_the_saved_fact_refuses(db) -> None:
    """PZ-6a fix round 2 (P2): the chat saved a fact, then the member
    edited it in Settings. A spoken undo must not delete the edited fact.
    The record holds the item as written, and the undo compares it."""
    email = _address()
    db.made.append(email)
    user = _member(email)
    ap = _ap()
    async with tenant_engine_scope(_app_dsn(db)):
        fact = await _chat(lambda: ap.add_fact(body={"text": "I like tea", "kind": "preference"},
                                               user=user, x_profile_via="chat"), db.org_a)
        mid = _stored(db, email)[0][1]
        assert mid["last_change"]["after"] == fact
        await _chat(lambda: ap.edit_fact(fact["id"], body={"text": "I like green tea"},
                                         user=user), db.org_a)
        with pytest.raises(HTTPException) as changed:
            await _undo(db.org_a, user)
        read = await _get(db.org_a, user)
    assert (changed.value.status_code, changed.value.detail) == (404, "changed_since")
    assert [(f["id"], f["text"]) for f in read["facts"]] == [(fact["id"], "I like green tea")]


async def test_an_undo_of_an_unchanged_saved_fact_removes_it(db) -> None:
    email = _address()
    db.made.append(email)
    user = _member(email)
    ap = _ap()
    async with tenant_engine_scope(_app_dsn(db)):
        await _chat(lambda: ap.add_fact(body={"text": "I like tea", "kind": "preference"},
                                        user=user, x_profile_via="chat"), db.org_a)
        await _undo(db.org_a, user)
        read = await _get(db.org_a, user)
    assert read["facts"] == []


async def test_a_chat_replace_then_undo_restores_the_old_text(db) -> None:
    """WS-63 PZ-6b: ``profile_remember(replaces=...)`` PATCHes the fact
    from the chat. The spoken undo puts the old text and kind back."""
    email = _address()
    db.made.append(email)
    user = _member(email)
    ap = _ap()
    async with tenant_engine_scope(_app_dsn(db)):
        fact = await _chat(lambda: ap.add_fact(body={"text": "I work from Pune", "kind": "work"},
                                               user=user, x_profile_via="chat"), db.org_a)
        await _chat(lambda: ap.edit_fact(fact["id"], body={"text": "I work from Mumbai",
                                                           "kind": "about"},
                                         user=user, x_profile_via="whatsapp"), db.org_a)
        mid = (await _get(db.org_a, user))["facts"]
        ((_o, stored),) = _stored(db, email)
        done = await _undo(db.org_a, user)
        read = await _get(db.org_a, user)
    assert [(f["id"], f["text"], f["kind"]) for f in mid] == [
        (fact["id"], "I work from Mumbai", "about")]
    assert stored["last_change"]["op"] == "patch"
    assert stored["last_change"]["prior"]["text"] == "I work from Pune"
    assert done == {"undone": {"op": "patch", "list": "facts"}}
    assert [(f["id"], f["text"], f["kind"]) for f in read["facts"]] == [
        (fact["id"], "I work from Pune", "work")]
