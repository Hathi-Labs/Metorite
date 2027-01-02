"""WN-6, R8: an admin invites the team to WhatsApp, on a REAL Postgres with two orgs
(``proactive_reach.md`` §20.7, task 7157).

The REAL admin routes, the SQL of ``whatsapp_channel/team.py`` and the bell source run
here as the non-privileged app role, with RLS forced. Nothing leaves: no provider, no
mail and no push is in the path, and the last test reads the source for one.

⚠️ It SKIPS without ``TENANT_LADDER_DATABASE_URL``, and a skip is not a pass.
"""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import pytest

pytest.importorskip("sqlalchemy")

from acb_auth import UserContext, UserRole, build_access, get_current_user
from acb_common import get_settings
from acb_common.db import bind_tenant, release_tenant
from fastapi import FastAPI
from gateway.brief import gather
from gateway.routes.admin import router
from gateway.routes.shell import feed, feed_rank, needs
from gateway.routes.whatsapp_channel import team
from sqlalchemy import text

from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_wac_bot_link_r8 import (  # noqa: F401  (fixtures used by name)
    _DB_GATE,
    app_engine,
    granted,
    promoted,
)

pytestmark = _DB_GATE

TAG = uuid.uuid4().hex[:8]
_REPO = Path(__file__).resolve().parents[2]
READ = "/admin/whatsapp-team"
INVITE = "/admin/whatsapp-team/invites"


def _mail(name: str) -> str:
    return f"wn6-{name}-{TAG}@wn6.test"


ADMIN, BEE, CEE, GONE = _mail("admin"), _mail("bee"), _mail("cee"), _mail("gone")
OTHER = _mail("other")


def _wipe(p: Any) -> None:
    with p.admin_engine.begin() as c:
        c.execute(text("DELETE FROM whatsapp_member_links WHERE lower(member_email) LIKE :m"),
                  {"m": f"%{TAG}@wn6.test"})
        c.execute(text("DELETE FROM team_chat_wa_devices WHERE device_jid LIKE :m"), {"m": f"{TAG}:%"})
        c.execute(text("DELETE FROM app_user WHERE email LIKE :m"), {"m": f"%{TAG}@wn6.test"})


@pytest.fixture()
def world(granted: Any, monkeypatch: pytest.MonkeyPatch) -> Iterator[Any]:  # noqa: F811
    s = get_settings()
    both = f"{granted.org_a},{granted.org_b}"
    for name, value in (("whatsapp_team_invite_orgs", both), ("reach_settings_orgs", both),
                        ("whatsapp_assistant_enabled", True), ("whatsapp_assistant_orgs", both),
                        ("whatsapp_assistant_display_number", "919800000000")):
        monkeypatch.setattr(s, name, value, raising=False)
    _wipe(granted)
    with granted.admin_engine.begin() as c:
        for org, email, status in ((granted.org_a, ADMIN, "active"), (granted.org_a, BEE, "active"),
                                   (granted.org_a, CEE, "active"), (granted.org_a, GONE, "suspended"),
                                   (granted.org_b, OTHER, "active")):
            c.execute(text("INSERT INTO app_user (organization_id, email, display_name, status) "
                           "VALUES (CAST(:o AS uuid), :e, 'N', :s)"),
                      {"o": org, "e": email, "s": status})
    yield SimpleNamespace(p=granted, a=str(granted.org_a), b=str(granted.org_b))
    _wipe(granted)


def _user(org: str, email: str, *permissions: str) -> UserContext:
    return UserContext(email=email, role=UserRole.EMPLOYEE, organization_id=org,
                       access=build_access(list(permissions)))


ADMIN_RIGHTS = ("admin:members:read", "admin:members:invite")


async def _call(w: Any, method: str, path: str, body: Any = None, *, org: str | None = None,
                email: str = ADMIN, rights: tuple[str, ...] = ADMIN_RIGHTS) -> httpx.Response:
    org = org or w.a
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_current_user] = lambda: _user(org, email, *rights)
    async with tenant_engine_scope(w.p.app_url.render_as_string(hide_password=False)):
        token = bind_tenant(org)
        try:
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                         base_url="http://t") as client:
                return await client.request(method, path, json=body)
        finally:
            release_tenant(token)


def _link(w: Any, org: str, email: str, status: str = "active") -> None:
    with w.p.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO whatsapp_member_links (organization_id, member_email, wa_id, status, "
            "is_current, linked_at) VALUES (CAST(:o AS uuid), :m, :wa, :s, false, now())"),
            {"o": org, "m": email, "wa": "93" + str(uuid.uuid4().int)[:10], "s": status})


def _age(w: Any, email: str, days: int) -> None:
    with w.p.admin_engine.begin() as c:
        c.execute(text("UPDATE app_user SET whatsapp_invited_at = now() - make_interval(days => :d) "
                       "WHERE email = :e"), {"d": days, "e": email})


def _invited(w: Any) -> dict[str, Any]:
    with w.p.admin_engine.connect() as c:
        return dict(c.execute(text(
            "SELECT email, whatsapp_invited_by FROM app_user WHERE email LIKE :m "
            "AND whatsapp_invited_at IS NOT NULL"), {"m": f"%{TAG}@wn6.test"}).all())


async def _bell(w: Any, email: str, org: str | None = None) -> list[dict[str, Any]]:
    org = org or w.a
    async with tenant_engine_scope(w.p.app_url.render_as_string(hide_password=False)):
        token = bind_tenant(org)
        try:
            found = await needs._whatsapp_invite(_user(org, email, "feature:chat"))
        finally:
            release_tenant(token)
    cards = [(c.signal_id, c.title, c.href) for c in (found.signals or list)()]
    assert cards == [(r["id"], r["title"], r["href"]) for r in found.rows], "a row and no card"
    return found.rows


async def _card(w: Any, email: str) -> Any:
    async with tenant_engine_scope(w.p.app_url.render_as_string(hide_password=False)):
        token = bind_tenant(w.a)
        try:
            return await needs._whatsapp_invite(_user(w.a, email, "feature:chat"))
        finally:
            release_tenant(token)


def _mine(body: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """The rows of this file. The two orgs hold members of other suites too."""
    return {m["email"]: m for m in body["members"] if TAG in m["email"]}


class TestTheMigration:
    def test_it_only_adds_two_nullable_columns_and_runs_twice(self, promoted: Any) -> None:  # noqa: F811
        found = [f for f in (_REPO / "infra/postgres").glob("[0-9]*_*.sql")
                 if "ADD COLUMN IF NOT EXISTS whatsapp_invited_at" in f.read_text(encoding="utf-8")]
        assert len(found) == 1, found
        sql = "\n".join(line for line in found[0].read_text(encoding="utf-8").splitlines()
                        if not line.startswith("--"))
        words = [" ".join(s.split()) for s in sql.split(";") if s.strip()]
        assert words == ["BEGIN", "ALTER TABLE app_user ADD COLUMN IF NOT EXISTS whatsapp_invited_at "
                         "TIMESTAMPTZ, ADD COLUMN IF NOT EXISTS whatsapp_invited_by TEXT", "COMMIT"]
        with promoted.admin_engine.begin() as c:
            for _ in range(2):
                c.execute(text(words[1]))
            cols = c.execute(text(
                "SELECT is_nullable, column_default FROM information_schema.columns WHERE "
                "table_name = 'app_user' AND column_name LIKE 'whatsapp_invited%'")).all()
        assert [tuple(r) for r in cols] == [("YES", None)] * 2


class TestTheRead:
    async def test_an_admin_sees_linked_or_not_of_the_own_org_and_nothing_more(self, world: Any) -> None:
        _link(world, world.a, BEE.upper())
        _link(world, world.b, CEE)  # the other org says nothing about this one
        _link(world, world.a, CEE, status="revoked")
        rows = _mine((await _call(world, "GET", READ)).json())
        assert {e: m["linked"] for e, m in rows.items()} == {ADMIN: False, BEE: True, CEE: False}
        # No phone, no yes or no, no setting. A new key here is a new thing that an admin sees.
        assert set(rows[BEE]) == {"email", "display_name", "linked", "invited_at"}

    @pytest.mark.parametrize("rights", [(), ("admin:members:read",), ("admin:members:invite",)])
    async def test_both_rights_are_needed(self, world: Any, rights: tuple[str, ...]) -> None:
        for method, path, body in (("GET", READ, None), ("POST", INVITE, {"everyone": True})):
            assert (await _call(world, method, path, body, rights=rights)).status_code == 403
        assert _invited(world) == {}

    async def test_off_the_flag_each_route_is_a_404(self, world: Any, monkeypatch) -> None:
        monkeypatch.setattr(get_settings(), "whatsapp_team_invite_orgs", world.b)
        assert (await _call(world, "GET", READ)).status_code == 404
        assert (await _call(world, "POST", INVITE, {"everyone": True})).status_code == 404
        assert _invited(world) == {}


class TestTheInvite:
    async def test_everyone_is_each_active_member_of_the_own_org_who_did_not_link(
            self, world: Any) -> None:
        _link(world, world.a, BEE)
        got = (await _call(world, "POST", INVITE, {"everyone": True})).json()
        assert [e for e in got["invited"] if TAG in e] == sorted([ADMIN, CEE])
        assert _invited(world) == {ADMIN: ADMIN, CEE: ADMIN}  # not the suspended one, not org B
        assert _mine(got["team"])[CEE]["invited_at"]

    async def test_an_invite_moves_the_feed_of_the_org_and_an_empty_one_does_not(
            self, world: Any, monkeypatch) -> None:
        from gateway.routes.shell import cache

        moved: list[str] = []

        async def bump(org: Any) -> None:
            moved.append(str(org))

        monkeypatch.setattr(cache, "bump_org_safe", bump)
        for _ in range(2):
            await _call(world, "POST", INVITE, {"emails": [CEE]})
        assert moved == [world.a]

    async def test_one_invite_in_seven_days_and_then_again(self, world: Any) -> None:
        body = {"emails": [CEE.upper()]}
        assert (await _call(world, "POST", INVITE, body)).json()["invited"] == [CEE]
        _age(world, CEE, 6)
        assert (await _call(world, "POST", INVITE, body)).json()["invited"] == []
        _age(world, CEE, 8)
        assert (await _call(world, "POST", INVITE, body)).json()["invited"] == [CEE]

    async def test_two_admins_at_once_invite_a_member_one_time(self, world: Any) -> None:
        url = world.p.app_url.render_as_string(hide_password=False)
        async with tenant_engine_scope(url):
            from gateway.db import tenant_session

            async def one() -> list[str]:
                async with tenant_session(world.a) as db:
                    return await team.invite(db, world.a, by=ADMIN, emails=[CEE])

            assert sorted(await asyncio.gather(one(), one())) == [[], [CEE]]

    def test_each_statement_holds_the_org_also_without_rls(self, world: Any) -> None:
        """The superuser reads past RLS, so only the org clause is left. Mutation: drop
        the clause of one statement, and this fails."""
        _link(world, world.b, CEE)  # the same address in the other org
        # BEE of org A has a link that names the device of org B. That is no link.
        _link(world, world.a, BEE)
        with world.p.admin_engine.begin() as c:
            c.execute(text("DELETE FROM team_chat_wa_devices WHERE organization_id = "
                           "CAST(:o AS uuid)"), {"o": world.b})
            c.execute(text("INSERT INTO team_chat_wa_devices (organization_id, device_jid, state) "
                           "VALUES (CAST(:o AS uuid), :d, 'connected')"),
                      {"o": world.b, "d": f"{TAG}:1@s.whatsapp.net"})
            c.execute(text("UPDATE whatsapp_member_links SET device_jid = :d WHERE "
                           "member_email = :m"), {"d": f"{TAG}:1@s.whatsapp.net", "m": BEE})
            rows = c.execute(text(team._ROSTER_SQL), {"org": world.a, "team": True}).mappings().all()
            mine = {r["email"]: r["linked"] for r in rows if TAG in r["email"]}
            assert mine == {ADMIN: False, BEE: False, CEE: False}
            got = c.execute(text(team._INVITE_SQL), {
                "org": world.a, "team": True, "by": ADMIN, "everyone": False,
                "emails": [OTHER, CEE]}).scalars().all()
            assert got == [CEE]
            bell = text(team._OPEN_SQL)
            assert c.execute(bell, {"org": world.a, "team": True, "email": CEE}).scalar() is not None
            assert c.execute(bell, {"org": world.b, "team": True, "email": CEE}).scalar() is None
            # CEE linked in org B after this invite. That answers nothing in org A.
            c.execute(text("UPDATE whatsapp_member_links SET linked_at = now() + interval "
                           "'1 minute' WHERE member_email = :m"), {"m": CEE})
            assert c.execute(bell, {"org": world.a, "team": True, "email": CEE}).scalar() is not None

    async def test_an_address_of_another_org_answers_as_an_unknown_one(self, world: Any) -> None:
        for email in (OTHER, _mail("nobody"), GONE):
            res = await _call(world, "POST", INVITE, {"emails": [email]})
            assert (res.status_code, res.json()["invited"]) == (200, [])
        assert _invited(world) == {}

    @pytest.mark.parametrize("body", [
        {}, {"everyone": False}, {"everyone": True, "emails": ["a@x.test"]}, {"emails": []},
        {"everyone": True, "phone": "919800000001"}, {"everyone": True, "org": "x"},
        {"emails": ["a@x.test"] * 201}])
    async def test_a_phone_an_org_or_a_double_target_is_refused(self, world: Any, body: Any) -> None:
        assert (await _call(world, "POST", INVITE, body)).status_code == 422
        assert _invited(world) == {}

    @pytest.mark.parametrize("name", ["whatsapp_assistant_orgs", "reach_settings_orgs",
                                      "whatsapp_assistant_display_number"])
    async def test_no_invite_while_a_member_cannot_link(self, world: Any, monkeypatch, name) -> None:
        monkeypatch.setattr(get_settings(), name, "")
        assert (await _call(world, "GET", READ)).json()["open"] is False
        assert (await _call(world, "POST", INVITE, {"everyone": True})).status_code == 409
        assert _invited(world) == {}

    async def test_an_invite_is_no_link_and_no_yes(self, world: Any) -> None:
        await _call(world, "POST", INVITE, {"everyone": True})
        with world.p.admin_engine.connect() as c:
            assert c.execute(text("SELECT count(*) FROM whatsapp_member_links WHERE member_email "
                                  "LIKE :m"), {"m": f"%{TAG}@wn6.test"}).scalar_one() == 0


class TestTheBell:
    async def test_only_the_invited_member_gets_the_row_until_the_link(self, world: Any) -> None:
        assert await _bell(world, CEE) == []
        await _call(world, "POST", INVITE, {"emails": [CEE]})
        [row] = await _bell(world, CEE)
        assert (row["kind"], row["href"]) == ("whatsapp_invite", "/settings/notifications")
        assert await _bell(world, BEE) == [] and await _bell(world, OTHER, world.b) == []
        # The same address with the session of the other org reads nothing.
        assert await _bell(world, CEE, world.b) == []
        _link(world, world.a, CEE)
        assert await _bell(world, CEE) == []

    async def test_a_phone_that_was_linked_before_the_invite_hides_the_row(self, world: Any) -> None:
        """An old phone can become active again in a race with the invite."""
        await _call(world, "POST", INVITE, {"emails": [CEE]})
        _link(world, world.a, CEE)
        with world.p.admin_engine.begin() as c:
            c.execute(text("UPDATE whatsapp_member_links SET linked_at = now() - interval '1 day' "
                           "WHERE member_email = :m"), {"m": CEE})
        assert await _bell(world, CEE) == []

    async def test_a_removed_phone_does_not_bring_the_invite_back(self, world: Any) -> None:
        _link(world, world.a, CEE, status="revoked")  # an older phone answers no new invite
        with world.p.admin_engine.begin() as c:
            c.execute(text("UPDATE whatsapp_member_links SET linked_at = now() - interval '1 day' "
                           "WHERE member_email = :m"), {"m": CEE})
        await _call(world, "POST", INVITE, {"emails": [CEE]})
        assert len(await _bell(world, CEE)) == 1
        _link(world, world.a, CEE, status="revoked")
        assert await _bell(world, CEE) == []

    async def test_my_day_has_a_card_with_one_act_and_the_brief_can_claim_it(
            self, world: Any) -> None:
        await _call(world, "POST", INVITE, {"emails": [CEE]})
        found = await _card(world, CEE)
        [card] = found.signals()
        assert [(a["label"], a["way"], a["href"]) for a in card.acts] == [
            ("Link", "open", "/settings/notifications")]
        now = datetime.now(UTC)
        assert 0 < (datetime.fromisoformat(found.next_edge) - now).total_seconds() <= 60
        assert feed_rank.group(card.kind, card.facts, now, now.date()) == "needs_you"
        assert feed._whatsapp_invite_line(card.facts) == found.rows[0]["detail"]
        assert gather.source_app(card.signal_id) == "whatsapp"
        first = card.facts["waiting_since"]
        _age(world, CEE, 8)
        await _call(world, "POST", INVITE, {"emails": [CEE]})
        [again] = (await _card(world, CEE)).signals()
        assert again.facts["waiting_since"] > first, "a new invite is a new card"

    async def test_the_row_goes_after_seven_days(self, world: Any) -> None:
        await _call(world, "POST", INVITE, {"emails": [CEE]})
        _age(world, CEE, 8)
        assert await _bell(world, CEE) == []

    @pytest.mark.parametrize("name", ["whatsapp_team_invite_orgs", "whatsapp_assistant_orgs",
                                      "reach_settings_orgs"])
    async def test_a_flag_that_goes_off_hides_an_open_invite(self, world: Any, monkeypatch, name) -> None:
        await _call(world, "POST", INVITE, {"emails": [CEE]})
        monkeypatch.setattr(get_settings(), name, "")
        with pytest.raises(needs.SourceAbsent):
            await _bell(world, CEE)


class TestTheNumberOfTheCompany:
    """WN-10: a member can link with the number of the company, and no bot."""

    DEV = "919811100001:7@s.whatsapp.net"
    NEW = "919811100001:8@s.whatsapp.net"
    OF_B = "919811100002:7@s.whatsapp.net"

    @pytest.fixture()
    def paired(self, world: Any, monkeypatch: pytest.MonkeyPatch) -> Iterator[Any]:
        """Org A has a healthy number with its switch on. No bot, and org B has nothing."""
        s, org = get_settings(), {"o": world.a}
        for name, value in (("whatsapp_assistant_orgs", ""), ("whatsapp_assistant_display_number", ""),
                            ("team_chats_orgs", world.a), ("team_chats_connect_orgs", world.a),
                            ("whatsapp_team_number_orgs", world.a)):
            monkeypatch.setattr(s, name, value, raising=False)
        gone = text("DELETE FROM team_chat_wa_devices WHERE organization_id = CAST(:o AS uuid) "
                    "OR device_jid = :b")
        org["b"] = self.OF_B
        with world.p.admin_engine.begin() as c:
            c.execute(gone, org)
            c.execute(text("INSERT INTO team_chat_wa_devices (organization_id, device_jid, state, "
                           "team_send_jid) VALUES (CAST(:o AS uuid), :d, 'connected', :d)"),
                      {**org, "d": self.DEV})
        yield world
        with world.p.admin_engine.begin() as c:
            c.execute(gone, org)

    def _linked_with(self, w: Any, email: str, device: str) -> None:
        _link(w, w.a, email)
        self._run(w, "UPDATE whatsapp_member_links SET device_jid = :d WHERE member_email = :m",
                  d=device, m=email)

    @staticmethod
    def _run(w: Any, sql: str, **params: str) -> None:
        with w.p.admin_engine.begin() as c:
            c.execute(text(sql), params)

    async def _linked(self, w: Any) -> dict[str, bool]:
        members = (await _call(w, "GET", READ)).json()["members"]
        return {m["email"]: m["linked"] for m in members if TAG in m["email"]}

    async def test_an_admin_can_invite_with_no_bot(self, paired: Any, monkeypatch) -> None:
        assert (await _call(paired, "GET", READ)).json()["open"] is True
        assert (await _call(paired, "POST", INVITE, {"emails": [CEE]})).json()["invited"] == [CEE]
        assert len(await _bell(paired, CEE)) == 1
        # The number belongs to org A. Org B is on the flag too, and it has no number.
        both = f"{paired.a},{paired.b}"
        for name in ("team_chats_orgs", "team_chats_connect_orgs", "whatsapp_team_number_orgs"):
            monkeypatch.setattr(get_settings(), name, both)
        other = await _call(paired, "GET", READ, org=paired.b, email=OTHER)
        assert other.json()["open"] is False

    @pytest.mark.parametrize("sql", [
        "UPDATE team_chat_wa_devices SET state = 'disconnected' WHERE device_jid = :d",
        "UPDATE team_chat_wa_devices SET team_send_jid = NULL WHERE device_jid = :d",
    ], ids=["no line", "the switch is off"])
    async def test_no_invite_while_the_number_cannot_write(self, paired: Any, sql: str) -> None:
        self._run(paired, sql, d=self.DEV)
        assert (await _call(paired, "GET", READ)).json()["open"] is False
        assert (await _call(paired, "POST", INVITE, {"everyone": True})).status_code == 409

    async def test_a_new_pairing_makes_each_member_link_again(self, paired: Any) -> None:
        self._linked_with(paired, CEE, self.DEV)
        assert await self._linked(paired) == {ADMIN: False, BEE: False, CEE: True}
        assert (await _call(paired, "POST", INVITE, {"emails": [CEE]})).json()["invited"] == []
        self._run(paired, "UPDATE team_chat_wa_devices SET device_jid = :n, team_send_jid = :n "
                          "WHERE device_jid = :d", n=self.NEW, d=self.DEV)
        assert await self._linked(paired) == {ADMIN: False, BEE: False, CEE: False}
        self._run(paired, "UPDATE whatsapp_member_links SET linked_at = now() - interval '1 day' "
                          "WHERE member_email = :m", m=CEE)
        assert (await _call(paired, "POST", INVITE, {"emails": [CEE]})).json()["invited"] == [CEE]
        assert len(await _bell(paired, CEE)) == 1

    @pytest.mark.parametrize("state", ["logged_out", "banned"])
    async def test_a_banned_or_logged_out_number_makes_each_member_link_again(
        self, paired: Any, monkeypatch: pytest.MonkeyPatch, state: str,
    ) -> None:
        """WN-12. A short loss of the line changes nothing, and the number of org B
        does not move."""
        both = f"{paired.a},{paired.b}"
        for name in ("team_chats_orgs", "team_chats_connect_orgs", "whatsapp_team_number_orgs"):
            monkeypatch.setattr(get_settings(), name, both)
        # The bot is on, so an admin can invite also with no number.
        monkeypatch.setattr(get_settings(), "whatsapp_assistant_orgs", both)
        monkeypatch.setattr(get_settings(), "whatsapp_assistant_display_number", "919800000000")
        self._run(paired, "INSERT INTO team_chat_wa_devices (organization_id, device_jid, state, "
                          "team_send_jid) VALUES (CAST(:o AS uuid), :d, 'connected', :d)",
                  o=paired.b, d=self.OF_B)
        self._linked_with(paired, CEE, self.DEV)
        _link(paired, paired.b, OTHER)
        self._run(paired, "UPDATE whatsapp_member_links SET device_jid = :d WHERE member_email = :m",
                  d=self.OF_B, m=OTHER)
        self._run(paired, "UPDATE whatsapp_member_links SET linked_at = now() - interval '9 days' "
                          "WHERE member_email = ANY(ARRAY[:m, :o])", m=CEE, o=OTHER)

        async def linked_of_b() -> bool:
            got = await _call(paired, "GET", READ, org=paired.b, email=OTHER)
            return {m["email"]: m["linked"] for m in got.json()["members"]}[OTHER]

        move = "UPDATE team_chat_wa_devices SET state = :s WHERE device_jid = :d"
        self._run(paired, move, s="disconnected", d=self.DEV)
        assert await self._linked(paired) == {ADMIN: False, BEE: False, CEE: True}
        self._run(paired, move, s=state, d=self.DEV)
        assert await self._linked(paired) == {ADMIN: False, BEE: False, CEE: False}
        assert await linked_of_b() is True
        got = await _call(paired, "POST", INVITE, {"everyone": True})
        assert CEE in got.json()["invited"]
        assert len(await _bell(paired, CEE)) == 1
        self._run(paired, move, s="connected", d=self.DEV)
        assert await self._linked(paired) == {ADMIN: False, BEE: False, CEE: True}

    async def test_off_the_flag_a_company_link_is_no_link_and_a_bot_link_stays(
        self, paired: Any, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        self._linked_with(paired, CEE, self.DEV)
        _link(paired, paired.a, BEE)
        assert await self._linked(paired) == {ADMIN: False, BEE: True, CEE: True}
        monkeypatch.setattr(get_settings(), "whatsapp_team_number_orgs", "")
        assert await self._linked(paired) == {ADMIN: False, BEE: True, CEE: False}
        # The bot is on for the org, so the invite is open. It reads the same rule.
        monkeypatch.setattr(get_settings(), "whatsapp_assistant_orgs", paired.a)
        monkeypatch.setattr(get_settings(), "whatsapp_assistant_display_number", "919800000000")
        self._run(paired, "UPDATE whatsapp_member_links SET linked_at = now() - interval '1 day' "
                          "WHERE member_email = :m", m=CEE)
        got = await _call(paired, "POST", INVITE, {"emails": [BEE, CEE]})
        assert got.json()["invited"] == [CEE]
        assert len(await _bell(paired, CEE)) == 1

    async def test_a_link_with_the_company_ends_the_bell_row(self, paired: Any) -> None:
        """The phone was linked before the invite, so only the live link can hide it."""
        await _call(paired, "POST", INVITE, {"emails": [CEE]})
        self._linked_with(paired, CEE, self.DEV)
        self._run(paired, "UPDATE whatsapp_member_links SET linked_at = now() - interval '1 day' "
                          "WHERE member_email = :m", m=CEE)
        assert await _bell(paired, CEE) == []

    async def test_the_admin_routes_hold_one_connection(self, paired: Any, monkeypatch) -> None:
        """A second session inside the first one used up the pool at 11 calls at once."""
        from gateway.reach import team_number

        def second(_org: str) -> Any:
            raise AssertionError("a second session inside the session of the route")

        monkeypatch.setattr(team_number, "tenant_session", second)
        assert (await _call(paired, "GET", READ)).json()["open"] is True
        assert (await _call(paired, "POST", INVITE, {"emails": [CEE]})).status_code == 200


def test_nothing_of_the_invite_can_send() -> None:
    """R7. A mail, a push or a WhatsApp message to a member who said no yes is what
    §20.3 forbids. Mutation: import a sender in either file, and this fails."""
    for name in ("admin/whatsapp_team.py", "whatsapp_channel/team.py"):
        src = (_REPO / "apps/services/gateway/gateway/routes" / name).read_text(encoding="utf-8")
        for word in ("send_text", "whatsapp_ingestion", "web_push", "outbox", "smtp", "notify("):
            assert word not in src, (name, word)


async def test_a_purge_of_the_admin_takes_the_name_off_each_invite(
    world: Any, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Task 7484: the invite and its time stay, and the other org keeps its row.
    Mutation: drop ``forget_inviter`` from ``purge_member_rows``, and this is red."""
    from acb_common.db import tenant_session
    from gateway.routes.admin import members

    async def _an_owner_stays(*_a: Any, **_kw: Any) -> None:
        return None

    monkeypatch.setattr(members, "assert_owner_survives", _an_owner_stays)
    w = world
    with w.p.admin_engine.begin() as c:
        for email, by in ((BEE, ADMIN.capitalize()), (CEE, GONE), (OTHER, ADMIN)):
            c.execute(text("UPDATE app_user SET whatsapp_invited_at = now(), "
                           "whatsapp_invited_by = :by WHERE email = :e"), {"e": email, "by": by})
    async with tenant_engine_scope(w.p.app_url.render_as_string(hide_password=False)):
        token = bind_tenant(w.a)
        try:
            async with tenant_session(w.a) as db:
                member = await members.get_member(db, w.a, ADMIN)
                await members.purge_member_rows(db, w.a, member, actor_email=GONE)
        finally:
            release_tenant(token)
    assert _invited(w) == {BEE: None, CEE: GONE, OTHER: ADMIN}
    with w.p.admin_engine.begin() as c:  # the owner role bypasses RLS: the clause alone
        c.execute(text("UPDATE app_user SET whatsapp_invited_by = :a WHERE email = :b"),
                  {"a": ADMIN, "b": BEE})
        assert c.execute(text(team._FORGET_INVITER_SQL),
                         {"org": w.a, "email": ADMIN}).rowcount == 1
    assert _invited(w) == {BEE: None, CEE: GONE, OTHER: ADMIN}
