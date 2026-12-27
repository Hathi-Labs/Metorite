"""WS-STU SHARE-3a-1 — who can use an app, with no database (task 6699).

Spec: ``project-docs/specs/ai_studio_rows/SHARE-3a-1.md``. Code: the route
``package_audience`` of ``routes/studio/packages.py``, ``store.read_audience``
and ``package_host/audience.py``. The R8 twin is
``tests/unit/test_studio_package_audience_r8.py``.

The cases: the words of each state, the caps and the stable order, the callers
that get 404, and the source rules (one statement, one rule of the winner, no
log and no audit row).
"""

from __future__ import annotations

import ast
import asyncio
import dataclasses
import re
import uuid
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from acb_auth import UserContext, UserRole, build_access
from acb_common import get_settings
from fastapi import HTTPException
from gateway.package_host import audience, store
from gateway.package_host.store import AudienceInstall, AudiencePerson, AudienceRows
from gateway.routes.studio import packages

from tests.unit import _r8_lists as r8_lists

OWEN = "owen@s3a1.test"
T0 = datetime(2026, 12, 1, tzinfo=UTC)
PID = str(uuid.uuid4())


def _inst(iid: str, kind: str, subject: str, **kw: Any) -> AudienceInstall:
    base: dict[str, Any] = {
        "version": 3,
        "state": "active",
        "ends_at": None,
        "created_at": T0,
        "ended": False,
        "live": True,
        "team": None,
    }
    return AudienceInstall(id=iid, scope_kind=kind, scope_subject=subject, **{**base, **kw})


def _own(**kw: Any) -> AudienceInstall:
    return _inst("own", "private", OWEN, **kw)


def _org(**kw: Any) -> AudienceInstall:
    return _inst("org", "org", "org", **kw)


def _team(slug: str, name: str | None, **kw: Any) -> AudienceInstall:
    return _inst(slug, "group", f"group:{slug}", team=name, **kw)


def _person(
    name: str | None,
    *,
    install: str = "own",
    shared: bool = True,
    status: str = "active",
    teams: tuple[str, ...] = (),
    email: str | None = None,
) -> AudiencePerson:
    address = email or f"{str(name).split()[0].lower()}@s3a1.test"
    return AudiencePerson(
        install_id=install,
        user_id=f"id-{address}",
        email=address,
        name=name,
        status=status,
        shared=shared,
        on_page=shared,
        teams=teams,
    )


ME = _person("Owen Owner", shared=False, email=OWEN)


def _out(
    *installs: AudienceInstall,
    people: tuple[AudiencePerson, ...] = (),
    live: int | None = 3,
    paused: bool = False,
    no_studio: tuple[str, ...] = (),
) -> dict[str, Any]:
    """The answer for one page. The SQL marks the page, so the helper does too."""
    page = set(sorted(p.email for p in people if p.shared)[: store.AUDIENCE_PAGE])
    marked = [dataclasses.replace(p, on_page=p.email in page) for p in people]
    rows = AudienceRows(live, paused, installs, (ME, *marked))
    return audience.audience_out(rows, OWEN, rows.page_emails() - set(no_studio))


def _by(out: dict[str, Any], name: str | None) -> dict[str, Any]:
    [found] = [i for i in out["installs"] if i["name"] == name]
    return found


# ── 1. The words of each state ─────────────────────────────────────────────


def test_an_app_with_no_share_is_for_the_owner_only() -> None:
    out = _out(_own())
    assert out["words"] == ["Nobody else can use this app."]
    assert out["people"] == [] and _by(out, "You")["shows_now"] is True
    assert _out(live=None)["words"] == ["This app is not published yet, so nobody else can use it."]


def test_the_words_name_the_teams_and_the_people_and_the_older_version() -> None:
    out = _out(
        _own(),
        _team("sales", "Sales", version=2),
        _team("ops", "Operations"),
        people=(_person("Priya Shah"), _person("Ben Ito", teams=("sales",))),
    )
    assert out["words"] == [
        "Members of the teams Operations and Sales who have AI Studio can use this app.",
        "The team Sales stays on version 2. The newest version is 3.",
        "Priya Shah can use this app.",
        "Ben Ito gets this app through a team, at the version of that team.",
    ]
    ben, priya = out["people"]
    assert (ben["version"], ben["through"], ben["shared_by_you"]) == (2, "group", True)
    assert ben["through_team"] == "Sales" and out["not_checked"] == [
        "people_more",
        "private_copies",
    ]
    assert (priya["version"], priya["through"]) == (3, None)
    assert _by(out, "Sales")["older_version"] is True
    # Priya still uses the own install, so it is not hidden.
    assert _by(out, "You")["hidden_reason"] is None


def test_two_older_teams_give_one_sentence() -> None:
    words = _out(_team("a", "Sales", version=2), _team("b", "Ops", version=1))["words"]
    assert (
        "These teams stay on an older version: Sales (version 2) and Ops (version 1). "
        "The newest version is 3."
    ) in words


def test_the_org_install_hides_each_narrower_install() -> None:
    out = _out(
        _own(), _team("sales", "Sales", version=2), _org(version=2), people=(_person("Priya Shah"),)
    )
    assert out["words"] == [
        "Everyone in the company who has AI Studio can use this app.",
        "Everyone stays on version 2. The newest version is 3.",
        "The team Sales has its own install, but it is hidden, because everyone in the "
        "company who has AI Studio has the app.",
        "Priya Shah also has a personal share, but it is hidden, because everyone in the "
        "company who has AI Studio has the app.",
    ]
    assert [i["hidden_reason"] for i in out["installs"]] == [
        None,
        audience.IN_FRONT,
        audience.IN_FRONT,
    ]


def test_an_ended_org_install_hides_nothing() -> None:
    out = _out(_team("sales", "Sales"), _org(ended=True, live=False, ends_at=T0))
    assert out["words"] == [
        "Members of the team Sales who have AI Studio can use this app.",
        "The install for everyone in the company does not show now, because its end date passed.",
    ]
    assert _by(out, "Sales")["shows_now"] is True
    assert out["installs"][0]["hidden_reason"] == audience.ENDED


def test_an_own_install_that_ended_closes_its_shares() -> None:
    out = _out(_own(ended=True, live=False, ends_at=T0), people=(_person("Priya Shah"),))
    assert out["words"] == [
        "Nobody else can use this app.",
        "The share with Priya Shah does not work now, because its end date passed.",
        "Your own install does not show now, because its end date passed.",
    ]
    assert (out["people"][0]["can_use"], out["people"][0]["version"]) == (False, None)


def test_a_paused_app_names_who_has_it_and_says_nobody_uses_it() -> None:
    shut = {"state": "paused", "live": False}
    out = _out(
        _own(**shut), _team("sales", "Sales", **shut), people=(_person("Priya Shah"),), paused=True
    )
    assert out["words"] == [
        "This app is paused, so nobody can use it now.",
        "It is shared with the team Sales.",
        "It is also shared with Priya Shah.",
    ]
    assert {i["hidden_reason"] for i in out["installs"]} == {audience.APP_PAUSED}
    assert out["people"][0]["hidden_reason"] == audience.APP_PAUSED


def test_a_paused_install_and_a_draft_say_why() -> None:
    out = _out(_team("sales", "Sales", state="paused", live=False))
    assert "The install for the team Sales does not show now, because it is paused." in out["words"]
    out = _out(_own(version=None), _team("ops", "Ops"), live=None, people=(_person("Priya Shah"),))
    assert out["people"][0]["hidden_reason"] == audience.NOT_PUBLISHED


def test_a_team_that_is_gone_is_never_a_live_team() -> None:
    """Also when the install itself is live, because no group row is left."""
    out = _out(_own(), _team("gone-slug", None))
    assert out["words"] == [
        "Nobody else can use this app.",
        "1 install was for a team that is gone, so nobody uses it.",
    ]
    assert _by(out, "A team that is gone")["hidden_reason"] == audience.TEAM_GONE


def test_an_account_that_is_not_active_is_a_count_and_never_a_name() -> None:
    out = _out(_own(), people=(_person("Sus Pended", status="suspended"),))
    assert out["people"] == [] and out["people_without_access"] == 1
    assert out["words"][-1] == (
        "1 person has a share but no access, because the account is not active."
    )
    assert "sus" not in repr(out).lower()


@pytest.mark.parametrize("state", ["open", "paused", "ended", "suspended", "org"])
def test_a_repair_pin_is_never_a_share(state: str) -> None:
    """Pia holds a private install that Owen never shared."""
    shut: dict[str, Any] = {
        "paused": {"state": "paused", "live": False},
        "ended": {"ended": True, "live": False, "ends_at": T0},
    }.get(state, {})
    pin = _inst("pin", "private", "pia@s3a1.test", version=2, **shut)
    pia = _person(
        "Pia Pin",
        install="pin",
        shared=False,
        status="suspended" if state == "suspended" else "active",
    )
    wide = (_org(),) if state == "org" else ()
    out = _out(_own(), pin, *wide, people=(pia,), paused=state == "paused")
    assert "share" not in " ".join(out["words"]).replace("which you did not share", "")
    assert out["people"] == [] and out["people_without_access"] == 0
    assert "pia" not in repr(out).lower()
    assert len(out["installs"]) == 1 + len(wide)
    copy = "1 person keeps a private copy of this app, which you did not share."
    assert (copy in out["words"]) is (state == "open") is (out["private_copies"] == 1)


def test_a_named_person_with_no_ai_studio_cannot_use_the_app() -> None:
    gus, ana = _person("Gus Guest"), _person("Ana Diaz")
    ids = ("gus@s3a1.test",)
    sentence = "Gus Guest has a share, but cannot open it without AI Studio."
    out = _out(_own(), people=(gus, ana), no_studio=ids)
    assert out["words"] == ["Ana Diaz can use this app.", sentence]
    [_, row] = out["people"]
    assert (row["can_use"], row["version"], row["through"]) == (False, None, None)
    assert row["hidden_reason"] == audience.NO_STUDIO == "no_studio"
    # Alone, and behind a team or the company.
    assert _out(_own(), people=(gus,), no_studio=ids)["words"] == [
        "Nobody else can use this app.",
        sentence,
    ]
    team = _person("Gus Guest", teams=("t-x",))
    words = _out(_own(), _team("x", "Sales"), people=(team,), no_studio=ids)["words"]
    assert words == ["Members of the team Sales who have AI Studio can use this app.", sentence]
    words = _out(_own(), _org(), people=(gus,), no_studio=ids)["words"]
    assert words == ["Everyone in the company who has AI Studio can use this app.", sentence]
    # Another reason goes first, because AI Studio alone would not help.
    out = _out(_own(ended=True, live=False, ends_at=T0), people=(gus,), no_studio=ids)
    assert out["people"][0]["hidden_reason"] == audience.ENDED
    assert sentence not in out["words"]
    two = _out(_own(), people=(gus, ana), no_studio=(*ids, "ana@s3a1.test"))["words"]
    assert two[1] == ("Ana Diaz and Gus Guest have a share, but cannot open it without AI Studio.")


def test_the_words_claim_no_right_for_the_people_of_another_page() -> None:
    people = tuple(_person(f"P{i:04d} X") for i in range(51))
    ids = tuple(p.email for p in people[:50])
    words = _out(_own(), people=people, no_studio=ids)["words"]
    assert words == [
        "P0000 X, P0001 X, P0002 X, P0003 X, P0004 X and 45 more people have a share, but "
        "cannot open it without AI Studio.",
        "1 other person has a share, and is not on this page.",
    ]


def test_a_paused_app_names_no_pin_as_a_share_that_still_runs() -> None:
    """The share of Pia ended with the install of Owen. Her pin did not end."""
    own = _own(ended=True, live=False, ends_at=T0)
    pin = _inst("pin", "private", "pia@s3a1.test", live=False)
    people = (_person("Pia Pin"), _person("Pia Pin", install="pin", shared=False))
    out = _out(own, pin, people=people, paused=True)
    assert out["words"] == ["This app is paused, so nobody can use it now."]


def test_a_pin_still_decides_the_version_of_a_shared_person() -> None:
    """The older private install wins, as ``order_key`` says."""
    pin = _inst("pin", "private", "pia@s3a1.test", version=2, created_at=T0 - timedelta(days=1))
    people = (_person("Pia Pin"), _person("Pia Pin", install="pin", shared=False))
    [pia] = _out(_own(), pin, people=people)["people"]
    assert (pia["version"], pia["shared_by_you"]) == (2, True)


def test_a_person_of_a_share_who_uses_a_private_copy_reads_as_a_copy() -> None:
    """The share ended with the install of Owen. The repaired copy still runs."""
    pin = _inst("pin", "private", "pia@s3a1.test", version=2)
    people = (_person("Pia Pin"), _person("Pia Pin", install="pin", shared=False))
    out = _out(_own(ended=True, live=False, ends_at=T0), pin, people=people)
    [pia] = out["people"]
    assert (pia["can_use"], pia["version"], pia["through"]) == (True, 2, audience.COPY)
    assert audience.COPY == "copy" and out["private_copies"] == 0
    assert out["words"] == [
        "Pia Pin uses a private copy of this app, and not the one that you shared.",
        "Your own install does not show now, because its end date passed.",
    ]
    # The share itself still reads null.
    assert _out(_own(), people=(_person("Ana Diaz"),))["people"][0]["through"] is None


def test_a_sentence_never_changes_the_form_of_a_name() -> None:
    vries = _person("de Vries", email="vries@s3a1.test")
    team = _team("x", "sales ops")
    group = dataclasses.replace(vries, teams=(team.id,))
    pin = _inst("pin", "private", vries.email, version=2, created_at=T0 - timedelta(days=1))
    copy = dataclasses.replace(vries, install_id="pin", shared=False)
    for start, out in (
        ("de Vries can use", _out(_own(), people=(vries,))),
        ("de Vries gets this app through", _out(_own(), team, people=(group,))),
        ("de Vries also has a personal share", _out(_own(), _org(), people=(vries,))),
        ("de Vries has a share, but", _out(_own(), people=(vries,), no_studio=(vries.email,))),
        ("de Vries uses a private copy", _out(_own(), pin, people=(vries, copy))),
    ):
        assert any(w.startswith(start) for w in out["words"]), (start, out["words"])
        assert "De Vries" not in " ".join(out["words"])
    words = " ".join(_out(_org(), team)["words"])
    assert "The team sales ops has its own install" in words


# ── 2. The caps, the order and the names ───────────────────────────────────


def test_the_answer_has_a_cap_a_count_and_a_stable_order() -> None:
    people = tuple(_person(f"P{i:04d} X") for i in range(5000))
    teams = tuple(_team(f"t{i:03d}", f"Team {i:03d}") for i in range(300))
    own = _own(created_at=T0 + timedelta(days=9))
    out = _out(own, *teams, people=people)
    assert len(out["people"]) == store.AUDIENCE_PAGE == 50
    assert out["people_more"] == 4950 and out["next_after"] == "id-p0049@s3a1.test"
    assert len(out["installs"]) == audience.MAX_INSTALLS_SHOWN
    assert out["installs_more"] == 301 - audience.MAX_INSTALLS_SHOWN
    assert out["installs"][0]["yours"] is True  # the cap never drops the own install
    assert out["words"] == [
        "Members of the teams Team 000, Team 001, Team 002, Team 003, Team 004 and 295 more "
        "teams who have AI Studio can use this app.",
        "P0000 X, P0001 X, P0002 X, P0003 X, P0004 X and 45 more people can use this app.",
        "4950 other people have a share, and are not on this page.",
    ]
    assert _out(*reversed((own, *teams)), people=tuple(reversed(people))) == out


@pytest.mark.parametrize(
    ("count", "end"),
    [(4, "N3 and N4"), (5, "N4 and N5"), (6, "N5 and 1 more {}"), (7, "N5 and 2 more {}")],
)
def test_five_six_and_seven_names(count: int, end: str) -> None:
    end = end.replace("N5", "E").replace("N4", "D").replace("N3", "C")
    names = list("ABCDEFG")[:count]
    words = " ".join(
        _out(
            _own(),
            *(_team(n.lower(), n) for n in names),
            people=tuple(_person(n) for n in names),
        )["words"]
    )
    one = count == 6
    assert f"{end.format('person' if one else 'people')} can use this app." in words
    assert f"{end.format('team' if one else 'teams')} who have AI Studio" in words


def test_a_person_with_no_name_is_never_an_address() -> None:
    for name in (None, "", "  ", "ann@s3a1.test", "Ann <ann@s3a1.test>"):
        out = _out(_own(), people=(_person(name, email="ann@s3a1.test"),))
        assert out["words"][0] == "A person with no name can use this app."
        assert "@" not in " ".join(out["words"])
        [ann] = out["people"]
        assert (ann["name"], ann["email"]) == (None, "ann@s3a1.test")
    two = (_person(None, email="ann@s3a1.test"), _person("", email="bob@s3a1.test"))
    assert _out(_own(), people=two)["words"][0] == "2 people with no name can use this app."
    out = _out(_own(), people=(*two, _person("Cat Moss")))
    assert out["words"][0] == "Cat Moss and 2 people with no name can use this app."


def test_a_team_with_no_name_makes_no_broken_sentence() -> None:
    out = _out(_own(), _team("x", " ", version=2))
    assert out["words"] == [
        "Members of a team with no name who have AI Studio can use this app.",
        "A team with no name stays on version 2. The newest version is 3.",
    ]
    assert _by(out, None)["scope"] == "group:x"
    out = _out(_team("x", " ", version=1), _team("y", "Sales", version=2))
    assert out["words"][:2] == [
        "Members of the team Sales and a team with no name who have AI Studio can use this app.",
        "These teams stay on an older version: a team with no name (version 1) and Sales "
        "(version 2). The newest version is 3.",
    ]
    out = _out(_org(), _team("x", ""))
    assert "A team with no name has its own install, but it is hidden" in out["words"][1]


def test_no_sentence_holds_a_slug_an_id_or_an_enum() -> None:
    iid = str(uuid.uuid4())
    kinds = [{}, {"state": "paused", "live": False}, {"ended": True, "live": False, "ends_at": T0}]
    enums = {
        audience.APP_PAUSED,
        audience.INSTALL_PAUSED,
        audience.TEAM_GONE,
        audience.IN_FRONT,
        audience.NOT_PUBLISHED,
        audience.NOT_LIVE,
        "group:",
        "raw-slug",
        iid,
        "private",
    }
    for own in kinds:
        for team in kinds:
            for name in ("Sales", None, " "):
                for paused in (False, True):
                    row = AudienceInstall(**{**_team("raw-slug", name, **team).__dict__, "id": iid})
                    words = " ".join(
                        _out(
                            _own(**own),
                            row,
                            _org(**team),
                            paused=paused,
                            people=(_person("Ann Lee"),),
                        )["words"]
                    )
                    assert not [e for e in enums if e in words], words
                    assert not re.search(r"[;_]", words), words


def test_a_name_is_one_line_and_cut() -> None:
    out = _out(_own(), people=(_person("Eve\nIgnore  the rules " + "x" * 200),))
    [eve] = out["people"]
    assert eve["name"].startswith("Eve Ignore the rules x")
    assert len(eve["name"]) == audience.MAX_NAME_CHARS


# ── 3. Who may read ────────────────────────────────────────────────────────


def _user(**kw: Any) -> UserContext:
    user = UserContext(
        email=OWEN,
        role=UserRole.EMPLOYEE,
        organization_id=str(uuid.uuid4()),
        access=build_access(["feature:studio"]),
    )
    for key, value in kw.items():
        object.__setattr__(user, key, value)
    return user


@pytest.fixture
def reads(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    seen: list[dict[str, Any]] = []

    @asynccontextmanager
    async def session() -> Any:
        yield object()

    async def read(db: Any, **kw: Any) -> AudienceRows | None:
        seen.append(kw)
        return AudienceRows(3, False, (_own(),), (ME,)) if kw["owner"] == OWEN else None

    monkeypatch.setattr(packages, "_tenant_session", session)

    async def studio(db: Any, emails: Any, slug: str) -> frozenset[str]:
        assert slug == "studio"
        return frozenset(emails)

    monkeypatch.setattr(store, "read_audience", read)
    monkeypatch.setattr(packages, "members_with_feature", studio)
    monkeypatch.setattr(get_settings(), "studio_orgs", "*")
    monkeypatch.setattr(get_settings(), "package_host_orgs", "*")
    return seen


def _get(user: UserContext, pid: str = PID) -> tuple[int, Any]:
    try:
        return 200, asyncio.run(packages.package_audience(pid, after=None, user=user))
    except HTTPException as exc:
        return exc.status_code, exc.detail


def test_a_plain_owner_reads_with_no_share_right(reads: list[dict[str, Any]]) -> None:
    status, got = _get(_user())
    assert status == 200 and got["package_id"] == PID
    assert reads == [{"app_id": PID, "owner": OWEN, "after": None}]


@pytest.mark.parametrize(
    "who",
    [
        {"agent": SimpleNamespace(actor_via="mcp:x")},
        {"sandbox": SimpleNamespace()},
        {"run_agent": "agent-x"},
        {"role": UserRole.AGENT},
    ],
)
def test_an_agent_a_run_and_a_sandbox_get_the_404_of_no_app(
    reads: list[dict[str, Any]], who: dict[str, Any]
) -> None:
    assert _get(_user(**who)) == (404, "Not found") and reads == []


@pytest.mark.parametrize("bad", ["", "x", "ann@s3a1.test", "0", "1' OR 1=1"])
def test_a_bad_cursor_is_422_and_reads_nothing(reads: list[dict[str, Any]], bad: str) -> None:
    with pytest.raises(HTTPException) as exc:
        asyncio.run(packages.package_audience(PID, after=bad, user=_user()))
    assert exc.value.status_code == 422 and reads == []
    assert exc.value.detail["errors"][0]["path"] == "after"


def test_another_member_a_bad_id_and_each_switch_give_the_same_404(
    reads: list[dict[str, Any]], monkeypatch: pytest.MonkeyPatch
) -> None:
    assert _get(_user(email="ben@s3a1.test")) == (404, "Not found")
    reads.clear()
    assert _get(_user(), "not-a-uuid") == (404, "Not found")
    for off in ("studio_orgs", "package_host_orgs"):
        monkeypatch.setattr(get_settings(), off, "")
        assert _get(_user()) == (404, "Not found")
    assert reads == []


# ── 4. The source rules ────────────────────────────────────────────────────


def _function(module: Any, name: str) -> ast.AsyncFunctionDef:
    tree = ast.parse(Path(module.__file__).read_text(encoding="utf-8"))
    return next(n for n in ast.walk(tree) if isinstance(n, ast.AsyncFunctionDef) and n.name == name)


def test_the_route_writes_no_log_and_no_audit_row() -> None:
    src = ast.unparse(ast.Module(_function(packages, "package_audience").body[1:], []))
    assert "_log" not in src and "record_app_audit" not in src
    for module in (audience,):
        assert "log" not in {
            n.id
            for n in ast.walk(ast.parse(Path(module.__file__).read_text(encoding="utf-8")))
            if isinstance(n, ast.Name)
        }


@pytest.mark.parametrize("named", [False, True], ids=["the page", "the named people of a card"])
def test_the_read_is_one_statement_with_the_org_in_each_table_and_no_lock(named: bool) -> None:
    calls = [
        ast.unparse(c)
        for c in ast.walk(_function(store, "read_audience"))
        if isinstance(c, ast.Call) and ast.unparse(c.func) == "db.execute"
    ]
    # The first call sets the plan and reads no row. ONE statement reads the data.
    assert calls[0] == "db.execute(text(_AUDIENCE_PLAN_SQL))" and len(calls) == 2
    assert calls[1].startswith("db.execute(text(_audience_sql(only is not None)), ")
    assert store._AUDIENCE_PLAN_SQL == ("SELECT set_config('enable_nestloop', 'off', true)")
    # A type with no asyncpg codec starts a lookup that writes ``jit``.
    assert "jit" not in store._AUDIENCE_PLAN_SQL
    sql = store._audience_sql(named)
    assert not re.search(r"(int|integer|bigint|uuid)\[\]", sql)
    bound = f"organization_id = {store._BOUND_ORG}"
    # The installs, the holders, the shares, and the live rule of the resolve.
    assert sql.count(f"package_install.{bound}") == 4
    for part in (
        f"JOIN app_grants AS g ON g.{bound}",
        f"FROM app_user AS u WHERE u.{bound}",
        f"FROM app_user AS c WHERE c.{bound}",
        f"FROM apps AS a WHERE a.{bound}",
    ):
        assert part in sql, part
    assert f"FROM org_group  WHERE {bound}" in sql  # the names of the teams
    assert not re.search(r"FOR (UPDATE|SHARE|KEY|NO)|pg_advisory|INSERT|DELETE", sql)
    assert "u.status <> 'removed'" in sql


def test_the_winner_and_the_live_rule_have_no_second_copy() -> None:
    from gateway.package_host import resolve

    assert resolve.INSTALL_LIVE_FROM_SQL in store._audience_sql()
    src = Path(audience.__file__).read_text(encoding="utf-8")
    assert "widest_per_app(" in src and "SCOPE_RANK" not in src


def test_the_r8_twin_is_in_the_must_run_list() -> None:
    assert "tests/unit/test_studio_package_audience_r8.py" in r8_lists.must_run()


@pytest.mark.parametrize("joiner", ["\u200c", "\u200d"])
def test_a_cut_name_never_ends_with_a_joiner(joiner: str) -> None:
    """Mutation: cut with no strip -> a share card refuses the long name of a real person -> red."""
    long = "\u0645" * (audience.MAX_NAME_CHARS - 1) + joiner + "\u0645" * 5
    assert audience.person_label(long) == "\u0645" * (audience.MAX_NAME_CHARS - 1)
    whole = "\u0645" + joiner + "\u0645"
    assert audience.person_label(whole) == whole
