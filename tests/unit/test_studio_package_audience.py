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
    name: str,
    *,
    install: str = "own",
    shared: bool = True,
    status: str = "active",
    teams: tuple[str, ...] = (),
    email: str | None = None,
) -> AudiencePerson:
    return AudiencePerson(
        install_id=install,
        email=email or f"{name.split()[0].lower()}@s3a1.test",
        name=name,
        status=status,
        shared=shared,
        teams=teams,
    )


ME = _person("Owen Owner", shared=False, email=OWEN)


def _out(
    *installs: AudienceInstall,
    people: tuple[AudiencePerson, ...] = (),
    live: int | None = 3,
    paused: bool = False,
) -> dict[str, Any]:
    return audience.audience_out(AudienceRows(live, paused, installs, (ME, *people)), OWEN)


def _by(out: dict[str, Any], name: str) -> dict[str, Any]:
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
        "The teams Operations and Sales can use this app.",
        "The team Sales stays on version 2. The newest version is 3.",
        "Priya Shah can use this app.",
        "Ben Ito gets this app through a team, at the version of that team.",
    ]
    ben, priya = out["people"]
    assert (ben["version"], ben["through"], ben["shared_by_you"]) == (2, "Sales", True)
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
        "Everyone in the company can use this app.",
        "Everyone stays on version 2. The newest version is 3.",
        "The team Sales has its own install, but it is hidden, because everyone in the "
        "company has the app.",
        "Priya Shah also has a personal share, but it is hidden, because everyone in the "
        "company has the app.",
    ]
    assert [i["hidden_reason"] for i in out["installs"]] == [
        None,
        audience.IN_FRONT,
        audience.IN_FRONT,
    ]


def test_an_ended_org_install_hides_nothing() -> None:
    out = _out(_team("sales", "Sales"), _org(ended=True, live=False, ends_at=T0))
    assert out["words"] == [
        "The team Sales can use this app.",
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
    out = _out(
        _own(),
        _inst("pin", "private", "sus@s3a1.test"),
        people=(
            _person("Sus Pended", status="suspended"),
            _person("Sus Pended", install="pin", shared=False, status="suspended"),
        ),
    )
    assert out["people"] == [] and out["people_without_access"] == 1
    assert out["words"][-1] == (
        "1 person has a share but no access, because the account is not active."
    )
    assert "sus" not in repr(out).lower()


# ── 2. The caps, the order and the names ───────────────────────────────────


def test_the_answer_has_a_cap_a_count_and_a_stable_order() -> None:
    people = tuple(_person(f"P{i:04d} X") for i in range(5000))
    teams = tuple(_team(f"t{i:03d}", f"Team {i:03d}") for i in range(300))
    out = _out(_own(created_at=T0 + timedelta(days=9)), *teams, people=people)
    assert len(out["people"]) == audience.MAX_PEOPLE_SHOWN
    assert out["people_more"] == 5000 - audience.MAX_PEOPLE_SHOWN
    assert len(out["installs"]) == audience.MAX_INSTALLS_SHOWN
    assert out["installs_more"] == 301 - audience.MAX_INSTALLS_SHOWN
    assert out["installs"][0]["yours"] is True  # the cap never drops the own install
    assert out["words"] == [
        "The teams Team 000, Team 001, Team 002, Team 003, Team 004 and 295 more teams can "
        "use this app.",
        "P0000 X, P0001 X, P0002 X, P0003 X, P0004 X and 4995 more people can use this app.",
    ]
    again = audience.audience_out(
        AudienceRows(
            3,
            False,
            tuple(reversed((_own(created_at=T0 + timedelta(days=9)), *teams))),
            tuple(reversed((ME, *people))),
        ),
        OWEN,
    )
    assert again == out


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
    monkeypatch.setattr(store, "read_audience", read)
    monkeypatch.setattr(get_settings(), "studio_orgs", "*")
    monkeypatch.setattr(get_settings(), "package_host_orgs", "*")
    return seen


def _get(user: UserContext, pid: str = PID) -> tuple[int, Any]:
    try:
        return 200, asyncio.run(packages.package_audience(pid, user=user))
    except HTTPException as exc:
        return exc.status_code, exc.detail


def test_a_plain_owner_reads_with_no_share_right(reads: list[dict[str, Any]]) -> None:
    status, got = _get(_user())
    assert status == 200 and got["package_id"] == PID
    assert reads == [{"app_id": PID, "owner": OWEN}]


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


def test_the_read_is_one_statement_with_the_org_in_each_table_and_no_lock() -> None:
    calls = [
        ast.unparse(c)
        for c in ast.walk(_function(store, "read_audience"))
        if isinstance(c, ast.Call) and ast.unparse(c.func) == "db.execute"
    ]
    assert len(calls) == 1
    sql = store._audience_sql()
    bound = f"organization_id = {store._BOUND_ORG}"
    # The installs, the holders, the shares, and the live rule of the resolve.
    assert sql.count(f"package_install.{bound}") == 4
    for part in (
        f"JOIN app_grants AS g ON g.{bound}",
        f"JOIN app_user AS u ON u.{bound}",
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
