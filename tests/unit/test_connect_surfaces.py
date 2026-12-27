"""OB-15a: the rows of "Connect your work" (``onboarding.md`` §12.4).

Hermetic. The rows of the registry are real ``Row`` objects of the console, so
a field that the console renames fails here. The R8 half is
``test_connect_surfaces_r8.py``. It proves:

- the flag is off by default, and the route answers 404 with no read;
- each state comes from a registry row, and a colleague's row never counts;
- a source that did not answer reads ``unknown``, never "not connected";
- a member gets no page for an act of the org, and never sees the import;
- the module holds no connection query and no path of a connect flow.
"""
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest
from acb_auth import UserContext, UserRole, build_access
from acb_common import get_settings
from fastapi import HTTPException
from gateway import connect_surfaces as cs
from gateway.routes import integrations_connections as registry

ORG = "00000000-0000-0000-0000-0000000000a1"
ME, OTHER = "me@ob15.test", "other@ob15.test"
FEATURES = ("email", "tasks", "whatsapp", "integrations", "crm", "knowledge", "projects")
ADMIN = "admin:access:manage"


def _user(*perms: str, features: tuple[str, ...] = FEATURES, email: str = ME) -> UserContext:
    return UserContext(
        email=email, role=UserRole.EMPLOYEE, organization_id=ORG,
        access=build_access([*(f"feature:{f}" for f in features), *perms], roles=["member"]))


def _row(provider: str, scope: str = "member", owner: str | None = ME,
         status: str = "connected", **more: object) -> registry.Row:
    return registry.Row(id=f"{provider}:1", kind="oauth", provider=provider, label="secret-label",
                        owning_app="email", scope=scope, owner=owner, status=status, **more)


@pytest.fixture
def world(monkeypatch):
    """Every surface is live. ``rows`` and ``down`` are what the registry answers."""
    state = SimpleNamespace(rows=[], down=[], native=False, crm_open=True, asked=None)

    async def _build(org, user, *, sources=None):
        assert org == ORG
        state.asked = sources
        return list(state.rows), list(state.down)

    async def _native(_org):
        return state.native

    async def _opens(_user):
        return state.crm_open

    monkeypatch.setattr(registry, "build_rows", _build)
    monkeypatch.setattr(cs, "_native_crm", _native)
    monkeypatch.setattr(cs, "_crm_opens", _opens)
    monkeypatch.setattr(cs, "_live", lambda *_a: True)
    monkeypatch.setattr(get_settings(), "connect_surfaces_orgs", "*", raising=False)
    return state


async def _rows(user: UserContext) -> dict[str, dict]:
    return {r["id"]: r for r in await cs.connect_surfaces(ORG, user)}


def test_the_flag_is_off_by_default_and_reads_a_list(monkeypatch) -> None:
    from acb_common.flag_registry import FlagRegistry

    assert FlagRegistry.model_fields["connect_surfaces_orgs"].default == ""
    for value, on in (("", False), (ORG.upper(), True), (f"x, {ORG}", True), ("*", True), ("x", False)):
        monkeypatch.setattr(get_settings(), "connect_surfaces_orgs", value, raising=False)
        assert cs.surfaces_on(ORG) is on, value
    monkeypatch.setattr(get_settings(), "connect_surfaces_orgs", "*", raising=False)
    assert cs.surfaces_on(None) is False


async def test_the_route_answers_404_when_dark_and_for_an_agent(world, monkeypatch) -> None:
    from gateway.routes.shell.setup import get_connect

    assert [r["id"] for r in (await get_connect(user=_user()))["surfaces"]] == [
        "mail", "calendar", "crm", "documents"]
    world.asked = None
    agent = _user()
    object.__setattr__(agent, "agent", SimpleNamespace(name="x"))
    with pytest.raises(HTTPException) as refused:
        await get_connect(user=agent)
    assert refused.value.status_code == 404
    monkeypatch.setattr(get_settings(), "connect_surfaces_orgs", "", raising=False)
    with pytest.raises(HTTPException) as dark:
        await get_connect(user=_user())
    assert dark.value.status_code == 404
    assert world.asked is None


@pytest.mark.parametrize(("surface", "provider", "scope"), [
    ("mail", "gmail", "member"), ("mail", "outlook", "member"), ("mail", "imap", "member"),
    ("calendar", "google_calendar", "member"), ("calendar", "outlook_calendar", "member"),
    ("documents", "google_drive", "member"),
    ("crm", "zoho", "org"),
])
async def test_each_state_comes_from_the_registry_row(world, surface, provider, scope) -> None:
    owner = ME.upper() if scope == "member" else "boss@ob15.test"
    assert (await _rows(_user()))[surface]["state"] == "not_connected"
    for status, state in (("connected", "connected"), ("needs_reconnect", "attention"),
                          ("error", "attention"), ("disconnected", "not_connected")):
        world.rows = [_row(provider, scope, owner, status)]
        got = await _rows(_user())
        assert got[surface]["state"] == state, status
        assert all(r["state"] == "not_connected" for i, r in got.items() if i != surface)


async def test_a_row_that_needs_work_wins_over_a_healthy_one(world) -> None:
    world.rows = [_row("gmail"), _row("imap", status="needs_reconnect")]
    assert (await _rows(_user()))["mail"]["state"] == "attention"


async def test_no_row_connects_the_whatsapp_of_a_person(world) -> None:
    """D241.14. The page of an old number only disconnects it, and deletes its chats."""
    world.rows = [_row("whatsapp"), _row("whatsapp", status="needs_reconnect")]
    got = await _rows(_user(ADMIN))
    assert "whatsapp" not in repr(got) and got["mail"]["state"] == "not_connected"
    wa = {s.connector for s in cs.SURFACES} | {p for s in cs.SURFACES for p in s.providers}
    assert "whatsapp" not in wa


async def test_a_fault_of_the_crm_mode_costs_that_row_only(world, monkeypatch) -> None:
    async def _boom(_org):
        raise RuntimeError("down")

    monkeypatch.setattr(cs, "_native_crm", _boom)
    world.rows = [_row("gmail")]
    got = await _rows(_user())
    assert got["crm"]["state"] == "unknown" and got["mail"]["state"] == "connected"


async def test_a_colleague_and_a_row_with_no_owner_never_count_and_no_label_leaves(world) -> None:
    world.rows = [_row("gmail", owner=OTHER), _row("google_drive", owner=OTHER),
                  _row("google_calendar", owner=None)]
    got = await cs.connect_surfaces(ORG, _user())
    assert {r["state"] for r in got} == {"not_connected"}
    assert all(set(r) == {"id", "who", "state", "href"} for r in got)
    assert "secret-label" not in repr(got) and OTHER not in repr(got)


async def test_a_source_that_failed_reads_unknown(world) -> None:
    world.down = ["registry"]
    got = await _rows(_user())
    assert {i: r["state"] for i, r in got.items()} == {
        "mail": "not_connected", "calendar": "unknown",
        "crm": "unknown", "documents": "unknown"}


async def test_a_member_never_sees_an_org_act_they_cannot_do(world) -> None:
    member, admin = await _rows(_user()), await _rows(_user(ADMIN))
    assert member["crm"] == {"id": "crm", "who": "admin", "state": "not_connected", "href": None}
    assert "import" not in member
    assert admin["crm"]["who"] == "you" and admin["crm"]["href"] == "/crm"
    assert admin["import"] == {"id": "import", "who": "you", "state": None,
                               "href": "/projects?app=settings"}


async def test_each_page_is_the_one_of_the_console(world) -> None:
    """One map of connect pages (D96.1). Mutation: write a path here -> red."""
    got = await _rows(_user(ADMIN))
    for s in cs.SURFACES:
        if s.connector:
            assert got[s.id]["href"] == registry.setup_href_for(s.connector), s.id


def test_each_surface_asks_for_a_feature_that_exists() -> None:
    """No member holds a feature outside the catalog, so its row would show to nobody
    but a holder of ``*``. The calendar routes and the nav ask for ``feature:tasks``."""
    from acb_auth.permissions import FEATURES as CATALOG

    assert {f for s in cs.SURFACES for f in s.features} <= set(CATALOG)


async def test_a_feature_or_a_live_flag_that_is_off_hides_the_row(world, monkeypatch) -> None:
    assert list(await _rows(_user(features=("email", "whatsapp")))) == ["mail"]
    monkeypatch.setattr(cs, "_live", lambda sid, *_a: sid != "calendar")
    assert "calendar" not in await _rows(_user())


LIVE = {
    "calendar": {"calendar_sync_read": ORG},
    "crm": {"crm_enabled": True, "crm_orgs": ORG, "crm_mirror": True, "crm_mirror_orgs": ORG},
    "documents": {"knowledge_enabled": True, "knowledge_orgs": ORG, "knowledge_sources": ORG, "knowledge_source_google": ORG},
    "import": {},
}


@pytest.mark.parametrize("surface", list(LIVE))
def test_a_surface_is_live_only_with_the_real_flags_of_its_app(monkeypatch, surface) -> None:
    """The real ``_live``, against the real readers. No fake stands between them."""
    for flags in LIVE.values():
        for name, value in flags.items():
            monkeypatch.setattr(get_settings(), name, False if value is True else "", raising=False)
    monkeypatch.setattr(get_settings(), "calendar_sync_members", "", raising=False)
    monkeypatch.delenv("PROJECTS_IMPORT", raising=False)
    assert not cs._live(surface, ORG, ME)
    for name, value in LIVE[surface].items():
        monkeypatch.setattr(get_settings(), name, value, raising=False)
    if surface == "import":
        monkeypatch.setenv("PROJECTS_IMPORT", "1")
    assert cs._live(surface, ORG, ME)
    assert [s for s in LIVE if cs._live(s, ORG, ME)] == [surface]
    for name, value in LIVE[surface].items():  # each flag alone turns the row off
        with monkeypatch.context() as one:
            one.setattr(get_settings(), name, False if value is True else "", raising=False)
            assert not cs._live(surface, ORG, ME), name
    if surface == "calendar":
        monkeypatch.setattr(get_settings(), "calendar_sync_members", "other@ob15.test", raising=False)
        assert not cs._live(surface, ORG, ME)
    assert set(LIVE) | {"mail"} == {s.id for s in cs.SURFACES}


async def test_the_calendar_row_needs_the_router_of_its_consent(world) -> None:
    """Both consents come back to ``/email/oauth/{provider}/callback``."""
    assert "calendar" not in await _rows(_user(features=("tasks",)))
    assert "calendar" in await _rows(_user(features=("tasks", "email")))


async def test_a_member_outside_the_crm_rule_has_no_crm_row(world) -> None:
    world.crm_open = False
    world.rows = [_row("zoho", "org", "boss@ob15.test")]
    got = await _rows(_user())
    assert "crm" not in got and "mail" in got


async def test_the_crm_row_asks_the_gate_of_the_router(monkeypatch) -> None:
    """A refusal and a fault both cost the row. The panel never fails."""
    from gateway.routes.crm import access

    answers = {"yes": None, "refused": HTTPException(403), "fault": RuntimeError("db")}
    for name, raised in answers.items():
        async def _gate(_user, raised=raised):
            if raised:
                raise raised

        monkeypatch.setattr(access, "require_crm_access", _gate)
        assert await cs._crm_opens(_user()) is (name == "yes"), name


async def test_an_org_in_its_own_crm_has_no_crm_row(world) -> None:
    world.native = True
    assert "crm" not in await _rows(_user(ADMIN))


async def test_only_the_sources_of_the_shown_rows_are_read(world) -> None:
    await _rows(_user(features=("email",)))
    assert world.asked == frozenset({"mailboxes"})
    await _rows(_user())
    assert world.asked == frozenset({"mailboxes", "registry"})


async def test_build_rows_reads_only_the_named_sources(monkeypatch) -> None:
    """A name of a source that ``build_rows`` does not know would read nothing."""
    async def _boom(*_a, **_k):
        raise AssertionError("not asked for")

    monkeypatch.setattr(registry, "_mcp_rows", _boom)
    monkeypatch.setattr(registry, "_key_rows", _boom)
    monkeypatch.setattr(registry, "tenant_session", _boom)
    names = {s.source for s in cs.SURFACES if s.source}
    rows, down = await registry.build_rows(ORG, _user(), sources=names)
    assert rows == [] and set(down) == names


def test_the_step_shows_only_with_the_flag_and_a_surface_of_the_member(world, monkeypatch) -> None:
    from gateway.setup_status import visible_steps

    def _ids(*features: str) -> list[str]:
        return [s.id for s in visible_steps(
            ORG, ME, permission=lambda _p: False, feature=lambda f: f in features)]

    assert cs.STEP_ID in _ids("tasks", "email")
    assert cs.STEP_ID not in _ids("email")  # mail has its own step
    assert cs.STEP_ID not in _ids("crm", "projects")  # only an admin can do these
    monkeypatch.setattr(get_settings(), "connect_surfaces_orgs", "", raising=False)
    assert cs.STEP_ID not in _ids("tasks", "email")


def test_each_connector_is_in_the_one_list_with_the_same_scope() -> None:
    from acb_common.connector_list import connector

    for s in cs.SURFACES:
        if s.connector:
            row = connector(s.connector)
            assert row is not None and row["scope"] == s.scope, s.id


def test_the_module_holds_no_query_and_no_connect_flow() -> None:
    src = Path(cs.__file__).read_text(encoding="utf-8")
    code = src.split('"""', 2)[2]
    for word in ("tenant_session", "text(", "SELECT", "/callback", "consent_url", "oauth_start"):
        assert word not in code, word
