"""R8 — a concern of the member profile is the member's own (WS-63 PZ-54).

Spec: ``personalization.md`` §20.1 items 1, 2 and 5 (D235.1). A concern is
what the member worries about, or asks Metorite to watch. Only the member
sees it, and a row exists only after the yes on the offer card.

What this proves against a REAL Postgres (R8), as the NON-privileged role of
the phase-4 rehearsal (``acb_app_h3rls``: no superuser, no BYPASSRLS), on a
database with the whole ladder and two organizations:

- C1 the offer card write of member A stores a concern, and A reads it in
  the GET and in the export. Member B of the same org reads no concern of
  A, and the same address in org B has no profile at all;
- C2 an admin route reads no concern of A: the roster, the access of A, and
  the admin's own profile. The block of A (the brief and "What the
  assistant sees" read it, as the executor does) holds the plain fact and
  no concern;
- C3 with ``ASSISTANT_PROFILE_CONCERNS_ORGS`` off, and from Settings with it
  on, a concern writes nothing;
- C4 the guard of a fact PATCH runs in Postgres: a chat PATCH of a concern
  and a Settings change of its kind change no row, and a PATCH of a plain
  fact still works;
- C5 a concern counts in the 40 facts;
- C6 (PZ-55, "What I watch") member A edits the text of A's own concern in
  Settings. Member B of the same org and the same address in org B get a
  404 for the id of A, and A's concern stays as A wrote it. The chat PATCH
  of the same text stays refused.

A hermetic fake agrees with any SQL it is handed, so the guard of C4 could
not be proved without the database.
"""
from __future__ import annotations

import contextlib
import json
import uuid
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_auth import UserContext, UserRole, build_access
from acb_common.db import bind_tenant, release_tenant
from fastapi import HTTPException
from sqlalchemy import text

from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    promoted,
)

# ⚠️ Every test here needs the real database. Without this gate the suite
# ERRORS where no ladder URL is set (the deploy run), and the deploy stops.
pytestmark = _DB_GATE

#: The words of the concern. No answer of another reader may hold them.
WORRY = "overdue invoices from Acme"
PLAIN = "Travels every Friday"


def _address(tag: str) -> str:
    return f"{tag}.{uuid.uuid4().hex[:8]}@pz54.test"


@pytest.fixture
def db(promoted, monkeypatch):  # noqa: F811 — a fixture
    """The promoted catalog with an owner in org A, the concerns on for org A,
    and this module's rows removed after."""
    from acb_common import get_settings

    monkeypatch.setattr(get_settings(), "assistant_profile_concerns_orgs", promoted.org_a,
                        raising=False)
    monkeypatch.setattr(get_settings(), "assistant_profile_enabled", True, raising=False)
    monkeypatch.setattr(get_settings(), "assistant_profile_orgs", "", raising=False)
    with promoted.admin_engine.begin() as c:
        role = c.execute(text(
            "INSERT INTO org_role (organization_id, slug, display_name, is_system, rank) "
            "VALUES (CAST(:o AS uuid), 'owner', 'Owner', true, 0) "
            "ON CONFLICT DO NOTHING RETURNING id"), {"o": promoted.org_a}).scalar()
        if role is None:
            role = c.execute(text(
                "SELECT id FROM org_role WHERE organization_id = CAST(:o AS uuid) "
                "AND slug = 'owner'"), {"o": promoted.org_a}).scalar()
        c.execute(text(
            "INSERT INTO user_role (user_id, role_id, organization_id) "
            "SELECT id, :r, CAST(:o AS uuid) FROM app_user WHERE email = :e "
            "ON CONFLICT DO NOTHING"),
            {"r": role, "e": promoted.owner_email, "o": promoted.org_a})
    made: list[str] = []
    promoted.made = made
    yield promoted
    with promoted.admin_engine.begin() as c:
        for email in made:
            c.execute(text("DELETE FROM user_settings WHERE lower(user_id) = :u"),
                      {"u": email})
            c.execute(text("DELETE FROM app_user WHERE lower(email) = :u"), {"u": email})


def _seed_member(ns: Any, email: str, org: str) -> None:
    ns.made.append(email)
    with ns.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO app_user (email, display_name, role, status, organization_id) "
            "VALUES (:e, :e, 'employee', 'active', CAST(:o AS uuid))"),
            {"e": email, "o": org})


@contextlib.contextmanager
def _tenant(org: str):
    token = bind_tenant(org)
    try:
        yield
    finally:
        release_tenant(token)


def _app_dsn(ns: Any) -> str:
    return ns.app_url.render_as_string(hide_password=False)


def _member(email: str, org: str) -> UserContext:
    return UserContext(email=email, role=UserRole.EMPLOYEE, organization_id=org,
                       access=build_access(["feature:tasks"], roles=["member"]))


def _owner(ns: Any) -> UserContext:
    return UserContext(email=ns.owner_email, role=UserRole.EXECUTIVE,
                       organization_id=ns.org_a,
                       access=build_access(["*"], roles=["owner"]))


def _ap():
    from gateway.routes.admin import assistant_profile

    return assistant_profile


async def _add(org: str, user: UserContext, body: dict[str, Any], *,
               via: str | None = None, offer: str | None = None) -> dict[str, Any]:
    with _tenant(org):
        return await _ap().add_fact(body=body, user=user, x_profile_via=via,
                                    x_profile_offer=offer)


async def _offer_concern(org: str, user: UserContext, words: str = WORRY) -> dict[str, Any]:
    """The write of the offer card, as ``profile_tools`` sends it after the yes."""
    return await _add(org, user, {"text": words, "kind": "concern"}, via="chat", offer="1")


async def _get(org: str, user: UserContext) -> dict[str, Any]:
    with _tenant(org):
        return await _ap().get_assistant_profile(user=user)


def _stored(ns: Any, email: str) -> dict[str, Any]:
    """Each stored profile of *email*, by org, as the superuser sees it."""
    with ns.admin_engine.connect() as c:
        return {str(r[0]): r[1] for r in c.execute(text(
            "SELECT organization_id, assistant_profile FROM user_settings "
            "WHERE lower(user_id) = :u"), {"u": email})}


def _kinds(profile: dict[str, Any]) -> list[str]:
    return [f["kind"] for f in profile.get("facts") or []]


async def test_c1_member_a_reads_the_concern_and_member_b_reads_none(db) -> None:
    a, b = _address("a"), _address("b")
    db.made += [a, b]
    user_a, user_b = _member(a, db.org_a), _member(b, db.org_a)
    async with tenant_engine_scope(_app_dsn(db)):
        await _add(db.org_a, user_a, {"text": PLAIN, "kind": "routine"})
        kept = await _offer_concern(db.org_a, user_a)
        await _add(db.org_a, user_b, {"text": "Likes tea", "kind": "preference"})
        own = await _get(db.org_a, user_a)
        with _tenant(db.org_a):
            export = await _ap().export_assistant_profile(user=user_a, format="json")
        other = await _get(db.org_a, user_b)
        with _tenant(db.org_a):
            other_export = await _ap().export_assistant_profile(user=user_b, format="json")
        # The same address in the other org: another tenant, no profile.
        elsewhere = await _get(db.org_b, _member(a, db.org_b))
    assert (kept["kind"], kept["text"], kept["source"]) == ("concern", WORRY, "chat")
    # A stored concern round-trips through Postgres and the lenient read.
    [(org, stored)] = _stored(db, a).items()
    assert org == db.org_a and _kinds(stored) == ["routine", "concern"]
    assert _kinds(own) == ["routine", "concern"]
    body = json.loads(export.body)
    assert _kinds(body["profile"]) == ["routine", "concern"]
    assert f"{WORRY} (concern" in body["text"]
    # Member B reads their own fact and nothing of A.
    assert _kinds(other) == ["preference"]
    # PZ-55: the read of B names the flag of the org (``concerns_enabled``),
    # which is no word of A. Every other key holds no concern.
    assert other.pop("concerns_enabled") is True
    for answer in (json.dumps(other), other_export.body.decode()):
        assert WORRY not in answer and "concern" not in answer
    assert elsewhere["facts"] == [] and WORRY not in json.dumps(elsewhere)


async def test_c2_an_admin_route_reads_no_concern_of_a(db) -> None:
    from gateway.brief import phrase
    from gateway.db import tenant_session
    from gateway.routes.admin.members import get_member_access, list_members

    a = _address("a")
    _seed_member(db, a, db.org_a)
    user_a = _member(a, db.org_a)
    owner = _owner(db)
    async with tenant_engine_scope(_app_dsn(db)):
        await _add(db.org_a, user_a, {"text": PLAIN, "kind": "routine"})
        await _offer_concern(db.org_a, user_a)
        with _tenant(db.org_a):
            roster = await list_members(include_removed=True, admin=owner)
            access = await get_member_access(email=a, admin=owner)
            # The admin's own profile route answers the admin's profile only.
            admin_own = await _ap().get_assistant_profile(user=owner)
            # What the assistant sees: the block of A, through the executor's
            # own statements and `member_block`.
            seen = await _ap().get_assistant_profile_block(user=user_a)
        async with tenant_session(db.org_a) as session:
            brief_block = await phrase.member_block(session, db.org_a, a)
    assert a in [m.email for m in roster]
    for answer in (json.dumps([m.model_dump() for m in roster], default=str),
                   json.dumps(access, default=str), json.dumps(admin_own)):
        assert WORRY not in answer
    assert admin_own["facts"] == []
    seen_text = json.loads(seen.body)["text"]
    for block in (seen_text, brief_block):
        assert PLAIN in block, block
        assert WORRY not in block and "concern" not in block, block


async def test_c3_no_concern_writes_without_the_flag_or_the_card(db) -> None:
    from acb_common import get_settings

    a = _address("a")
    db.made.append(a)
    user_a = _member(a, db.org_a)
    body = {"text": WORRY, "kind": "concern"}
    async with tenant_engine_scope(_app_dsn(db)):
        for via, offer in ((None, None), (None, "1"), ("chat", None), ("whatsapp", "1")):
            with pytest.raises(HTTPException) as exc:
                await _add(db.org_a, user_a, body, via=via, offer=offer)
            assert exc.value.status_code == 422
            assert exc.value.detail == _ap().CONCERN_OFFER_ONLY
        get_settings().assistant_profile_concerns_orgs = ""
        with pytest.raises(HTTPException) as off:
            await _offer_concern(db.org_a, user_a)
        # The member of org B: the list names org A only.
        get_settings().assistant_profile_concerns_orgs = db.org_a
        with pytest.raises(HTTPException) as other_org:
            await _offer_concern(db.org_b, _member(a, db.org_b))
    assert off.value.status_code == 422 and off.value.detail != _ap().CONCERN_OFFER_ONLY
    assert other_org.value.status_code == 422
    assert _stored(db, a) == {}


async def test_c4_a_patch_never_changes_a_concern(db) -> None:
    a = _address("a")
    db.made.append(a)
    user_a = _member(a, db.org_a)
    async with tenant_engine_scope(_app_dsn(db)):
        plain = await _add(db.org_a, user_a, {"text": PLAIN, "kind": "routine"})
        concern = await _offer_concern(db.org_a, user_a)
        before = _stored(db, a)[db.org_a]
        # PZ-55: only the member's own text edit in Settings changes a concern
        # (C6). Every chat PATCH, and a Settings change of the kind, does not.
        for via, patch in ((None, {"kind": "work"}), (None, {"text": "x", "kind": "about"}),
                           ("chat", {"text": "late invoices"}), ("chat", {"kind": "work"})):
            with _tenant(db.org_a), pytest.raises(HTTPException) as exc:
                await _ap().edit_fact(fact_id=concern["id"], body=patch, user=user_a,
                                      x_profile_via=via)
            assert exc.value.status_code == 422
            assert exc.value.detail == _ap().CONCERN_OFFER_ONLY
        assert _stored(db, a)[db.org_a] == before
        # The guard leaves a plain fact free to change, from both paths.
        with _tenant(db.org_a):
            edited = await _ap().edit_fact(fact_id=plain["id"], body={"kind": "work"},
                                           user=user_a, x_profile_via=None)
            chat = await _ap().edit_fact(fact_id=plain["id"], body={"text": "Flies Fridays"},
                                         user=user_a, x_profile_via="chat")
        # An absent fact is still a 404.
        with _tenant(db.org_a), pytest.raises(HTTPException) as gone:
            await _ap().edit_fact(fact_id="fnothere", body={"text": "x"}, user=user_a,
                                  x_profile_via=None)
        # A delete forgets the concern.
        with _tenant(db.org_a):
            await _ap().delete_fact(fact_id=concern["id"], user=user_a, x_profile_via=None)
    assert edited["kind"] == "work" and chat["text"] == "Flies Fridays"
    assert gone.value.status_code == 404
    assert _kinds(_stored(db, a)[db.org_a]) == ["work"]


async def test_c5_a_concern_counts_in_the_40_facts(db) -> None:
    a = _address("a")
    db.made.append(a)
    user_a = _member(a, db.org_a)
    facts = [{"id": f"f{i:03d}", "text": f"fact {i}", "kind": "about"}
             for i in range(_ap().FACTS_MAX - 1)]
    with db.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO user_settings (organization_id, user_id, assistant_profile) "
            "VALUES (CAST(:o AS uuid), :e, CAST(:p AS jsonb))"),
            {"o": db.org_a, "e": a, "p": json.dumps({"v": 1, "facts": facts})})
    async with tenant_engine_scope(_app_dsn(db)):
        await _offer_concern(db.org_a, user_a)
        with pytest.raises(HTTPException) as full:
            await _add(db.org_a, user_a, {"text": "one more", "kind": "about"})
    assert full.value.detail == f"at most {_ap().FACTS_MAX} facts"
    stored = _stored(db, a)[db.org_a]
    assert len(stored["facts"]) == _ap().FACTS_MAX and stored["facts"][-1]["kind"] == "concern"


async def test_c6_only_the_member_edits_the_text_of_a_concern(db) -> None:
    """PZ-55: the guard opens for the member's own Settings text edit only."""
    a, b = _address("a"), _address("b")
    db.made += [a, b]
    user_a, user_b = _member(a, db.org_a), _member(b, db.org_a)
    async with tenant_engine_scope(_app_dsn(db)):
        await _add(db.org_a, user_a, {"text": PLAIN, "kind": "routine"})
        concern = await _offer_concern(db.org_a, user_a)
        await _add(db.org_a, user_b, {"text": "Likes tea", "kind": "preference"})
        # Member B, and A's address in org B, cannot reach the id of A.
        for org, other in ((db.org_a, user_b), (db.org_b, _member(a, db.org_b))):
            with _tenant(org), pytest.raises(HTTPException) as exc:
                await _ap().edit_fact(fact_id=concern["id"], body={"text": "B wrote this"},
                                      user=other, x_profile_via=None)
            assert exc.value.status_code == 404
        # The chat path stays closed for the same edit.
        with _tenant(db.org_a), pytest.raises(HTTPException) as chat:
            await _ap().edit_fact(fact_id=concern["id"], body={"text": "chat wrote this"},
                                  user=user_a, x_profile_via="chat")
        assert chat.value.detail == _ap().CONCERN_OFFER_ONLY
        assert [f["text"] for f in _stored(db, a)[db.org_a]["facts"]] == [PLAIN, WORRY]
        # Member A edits the text in Settings.
        with _tenant(db.org_a):
            edited = await _ap().edit_fact(fact_id=concern["id"],
                                           body={"text": "late invoices from Acme"},
                                           user=user_a, x_profile_via=None)
        own = await _get(db.org_a, user_a)
        other = await _get(db.org_a, user_b)
    assert (edited["kind"], edited["text"]) == ("concern", "late invoices from Acme")
    stored = _stored(db, a)
    assert list(stored) == [db.org_a]
    facts = stored[db.org_a]["facts"]
    assert [(f["kind"], f["text"]) for f in facts] == [
        ("routine", PLAIN), ("concern", "late invoices from Acme")]
    # A Settings write records no change: the record is still the offer post.
    assert stored[db.org_a]["last_change"]["op"] == "post"
    assert own["concerns_enabled"] is True
    assert "late invoices from Acme" not in json.dumps(other)
    # Member B's own row holds no word of A.
    assert [f["text"] for f in _stored(db, b)[db.org_a]["facts"]] == ["Likes tea"]
