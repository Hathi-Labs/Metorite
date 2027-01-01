"""WS-PKG PKG-5b part 2 — the pure part of the resolve, with no database.

Spec: ``project-docs/specs/package_host.md`` §5.2. Code:
``gateway/package_host/resolve.py`` and ``gateway/routes/shell/manifest.py``.
The R8 twin is ``tests/unit/test_package_host_resolve_r8.py``.

a. One app at two scopes shows the widest: org, then group, then private,
   then the older install, then the lower id.
b. One key of two apps has one winner by the same order. A key of a system
   package stays the system's. ``triggers`` and ``slot`` keep each claim.
c. A feature that the viewer lacks hides the entry. No feature is open, and
   a feature that is not text fails closed. System entries pass the same
   check.
d. ``needs_setup`` follows the needs. A malformed need fails closed. A
   package need is met by a system package that the viewer can use, or by a
   visible install only. A system package counts when one of its entries
   passes the feature check. A sub-app of a gated host shows its setup card.
e. The order in a point: the system entries in file order, then the claims
   by position and key. A payload cannot replace a fixed field.
f. The version is 16 hex digits, stable, and changes with the content.
g. The route sends the ETag, and answers 304 on a match.
h. The SQL reads the one share rule and the one group read, and keeps no
   copy. The route module runs no SQL.

**R7.** Mutations:

* M1. ``resolve.widest_per_app``: keep the narrowest scope.
  ``test_one_app_at_two_scopes_shows_the_widest`` goes red.
* M2. ``resolve.needs_met``: answer True for a need of an unknown kind.
  ``test_a_malformed_need_fails_closed`` goes red.
* M3. ``resolve.resolve``: put the payload after the fixed fields.
  ``test_a_payload_cannot_replace_a_fixed_field`` goes red.
* M4. ``resolve.system_package_ids``: drop the ``feature_ok`` check.
  ``test_a_gated_system_host_is_missing_when_the_viewer_cannot_use_it`` goes
  red.

i. WS-STU I1a. Each name of ``connections`` is one more need, met only by the
   set of the viewer. A value that is not a list of text fails closed.
   ``resolve_for`` reads the set ONCE, and only when a kept install names a
   connection, so an install with none costs no statement. The MCP name rule
   of the manifest equals the rule of the registry. With
   ``STUDIO_CONNECTION_GATE_ORGS`` off for the org, ``connections`` makes no
   need, and nothing reads the registry.

* M5 (I1a). ``resolve.needs_met``: drop the ``connections_met`` check.
  ``test_needs_setup_follows_the_connections`` goes red.
* M6 (I1a). ``resolve.resolve_for``: read the set for each call.
  ``test_an_install_with_no_connection_costs_no_statement`` goes red.
* M7 (I1a). ``resolve.resolve_for``: drop the check of
  ``connection_gate_on``. Both cases of ``test_the_gate_off_changes_nothing_off``
  go red.
"""

from __future__ import annotations

import ast
import asyncio
import inspect
import re
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from acb_auth import UserContext, UserRole, build_access
from acb_common import get_settings
from acb_common.app_manifests.shell_manifest import SystemContribution
from gateway.connections.store import OrgAccount
from gateway.package_host import resolve, sharing
from gateway.package_host.resolve import ClaimRow, InstallRow
from gateway.routes.shell import manifest
from starlette.requests import Request

ROOT = Path(__file__).resolve().parents[2]
T0 = datetime(2026, 11, 1, tzinfo=UTC)
ORG = "11111111-2222-3333-4444-555555555555"


def _inst(iid: str, app: str, kind: str = "org", *, age: int = 0,
          manifest: Any = None, subject: str | None = None,
          review: str | None = None, owner: str | None = None,
          version: int | None = None) -> InstallRow:
    subject = subject or {"org": "org", "group": "group:ops"}.get(kind, "ana@pkg.test")
    return InstallRow(id=iid, app_id=app, scope_kind=kind, scope_subject=subject,
                      created_at=T0 + timedelta(minutes=age),
                      manifest={"id": app} if manifest is None else manifest,
                      review_status=review, owner_email=owner, version=version)


def _org_met(*names: str, scopes: frozenset[str] = frozenset()) -> dict[str, Any]:
    """One connected org row for each of *names*, with an id and a consent id
    (WS-STU I9b-2). :func:`_pins` approves exactly these rows."""
    return {n: (OrgAccount(id=f"row-{n}", consent_id=f"consent-{n}", scopes=frozenset(scopes)),)
            for n in names}


def _pins(*names: str) -> dict[str, resolve.AccountPin]:
    """The approval of the org row of :func:`_org_met` for each of *names*."""
    return {n: resolve.AccountPin(f"row-{n}", f"consent-{n}") for n in names}


def _claim(iid: str, key: str, /, point: str = "jobs", position: int = 0,
           **payload: Any) -> ClaimRow:
    return ClaimRow(install_id=iid, point=point, key=key, payload=payload, position=position)


def _all(_: str) -> bool:
    return True


def _none(_: str) -> bool:
    return False


def _keys(out: dict[str, list[dict]], point: str = "jobs") -> list[tuple[str, str | None]]:
    return [(e["key"], e["install_id"]) for e in out.get(point, [])]


# ── a. One app ─────────────────────────────────────────────────────────────


@pytest.mark.parametrize(("installs", "winner"), [
    ([_inst("p", "q", "private"), _inst("o", "q", "org", age=5)], "o"),
    ([_inst("p", "q", "private"), _inst("g", "q", "group", age=5)], "g"),
    ([_inst("g", "q", "group"), _inst("o", "q", "org", age=5)], "o"),
    ([_inst("g2", "q", "group", age=1, subject="group:b"),
      _inst("g1", "q", "group", age=0, subject="group:a")], "g1"),
    ([_inst("b", "q", "group"), _inst("a", "q", "group")], "a"),
])
def test_one_app_at_two_scopes_shows_the_widest(installs, winner) -> None:
    kept = resolve.widest_per_app(installs)
    assert [i.id for i in kept] == [winner]
    claims = [_claim(i.id, f"k-{i.id}") for i in installs]
    out = resolve.resolve({}, installs, claims, _all)
    assert _keys(out) == [(f"k-{winner}", winner)]


# ── b. One key ─────────────────────────────────────────────────────────────


@pytest.mark.parametrize(("installs", "winner"), [
    ([_inst("p", "a1", "private"), _inst("g", "a2", "group", age=5)], "g"),
    ([_inst("g", "a1", "group"), _inst("o", "a2", "org", age=5)], "o"),
    ([_inst("new", "a1", "group", age=5), _inst("old", "a2", "group")], "old"),
    ([_inst("b", "a1", "private"), _inst("a", "a2", "private")], "a"),
])
def test_one_key_of_two_apps_has_one_winner(installs, winner) -> None:
    claims = [_claim(i.id, "quote", label=i.id) for i in installs]
    out = resolve.resolve({}, installs, claims, _all)
    assert _keys(out) == [("quote", winner)]
    assert out["jobs"][0]["label"] == winner


def test_a_system_key_stays_the_systems() -> None:
    system = {"jobs": (SystemContribution("jobs", "quote", "crm", None),)}
    out = resolve.resolve(system, [_inst("o", "a")], [_claim("o", "quote")], _all)
    assert _keys(out) == [("quote", None)]


@pytest.mark.parametrize("point", ["triggers", "slot"])
def test_triggers_and_slot_keep_each_claim(point: str) -> None:
    installs = [_inst("o", "a1"), _inst("g", "a2", "group")]
    claims = [_claim("o", "k", point), _claim("g", "k", point)]
    out = resolve.resolve({}, installs, claims, _all)
    assert _keys(out, point) == [("k", "o"), ("k", "g")]


def test_a_claim_of_an_install_the_viewer_does_not_see_never_shows() -> None:
    out = resolve.resolve({}, [_inst("o", "a")], [_claim("x", "k")], _all)
    assert out == {}


# ── c. The feature ─────────────────────────────────────────────────────────


def test_a_feature_the_viewer_lacks_hides_the_entry() -> None:
    claims = [_claim("o", "open"), _claim("o", "crm", feature="crm"),
              _claim("o", "bad", feature=7), _claim("o", "blank", feature="")]
    can = {"crm"}.__contains__
    out = resolve.resolve({}, [_inst("o", "a")], claims, can)
    assert [k for k, _ in _keys(out)] == ["crm", "open"]
    out = resolve.resolve({}, [_inst("o", "a")], claims, _none)
    assert [k for k, _ in _keys(out)] == ["open"]


def test_a_system_entry_passes_the_same_check() -> None:
    system = {"nav": (SystemContribution("nav", "/crm", "crm", "crm"),
                      SystemContribution("nav", "/home", "home", None))}
    assert _keys(resolve.resolve(system, [], [], _none), "nav") == [("/home", None)]
    entry = resolve.resolve(system, [], [], _all)["nav"][0]
    assert entry == {"key": "/crm", "source": "system", "install_id": None,
                     "needs_setup": False, "feature": "crm", "package": "crm"}


# ── d. The needs ───────────────────────────────────────────────────────────


@pytest.mark.parametrize(("needs", "setup"), [
    ([], False),
    ([{"feature": "crm"}], False),
    ([{"feature": "hr"}], True),
    ([{"package": "crm"}], False),
    ([{"package": "other"}], False),
    ([{"package": "missing"}], True),
])
def test_needs_setup_follows_the_needs(needs, setup: bool) -> None:
    system = {"nav": (SystemContribution("nav", "/crm", "crm", None),)}
    installs = [_inst("o", "a", manifest={"id": "mine", "needs": needs}),
                _inst("p", "b", "private", manifest={"id": "other"})]
    out = resolve.resolve(system, installs, [_claim("o", "k")], {"crm"}.__contains__)
    assert out["jobs"][0]["needs_setup"] is setup


@pytest.mark.parametrize("manifest", [
    {"id": "m", "needs": [{"connection": "zoho"}]},
    {"id": "m", "needs": [{"feature": "crm", "package": "crm"}]},
    {"id": "m", "needs": [{"feature": 3}]},
    {"id": "m", "needs": [{"feature": ""}]},
    {"id": "m", "needs": ["crm"]},
    {"id": "m", "needs": {"feature": "crm"}},
    "not an object",
    [],
])
def test_a_malformed_need_fails_closed(manifest) -> None:
    out = resolve.resolve({}, [_inst("o", "a", manifest=manifest)], [_claim("o", "k")], _all)
    assert out["jobs"][0]["needs_setup"] is True


def test_a_need_of_an_app_the_viewer_cannot_see_is_unmet() -> None:
    """The R8 suite proves that step 2 leaves out the install. Here the
    resolve gets no row of it, so the need stays unmet."""
    installs = [_inst("o", "a", manifest={"id": "m", "needs": [{"package": "hidden"}]})]
    out = resolve.resolve({}, installs, [_claim("o", "k")], _all)
    assert out["jobs"][0]["needs_setup"] is True


# ── d2. The host of a sub-app (PKG-15a) ───────────────────────────────────

_CRM = {"nav": (SystemContribution("nav", "/crm", "crm", None),)}


def _sub(extends: Any, iid: str = "s", app: str = "sub") -> InstallRow:
    return _inst(iid, app, manifest={"id": app, "extends": extends})


def _sub_out(installs: list[InstallRow], system: Any = None) -> dict[str, Any]:
    out = resolve.resolve(_CRM if system is None else system, installs,
                          [_claim(i.id, f"k-{i.id}") for i in installs], _all)
    return {e["install_id"]: e for e in out["jobs"]}


def test_a_host_that_is_a_system_package_is_met() -> None:
    entry = _sub_out([_sub("crm")])["s"]
    assert entry["needs_setup"] is False
    assert entry["extends"] == "crm"


def test_a_host_that_is_an_active_install_of_the_viewer_is_met() -> None:
    host = _inst("h", "hostapp", "private")
    assert _sub_out([_sub("hostapp"), host], {})["s"]["needs_setup"] is False


def test_a_host_that_is_absent_is_missing() -> None:
    entry = _sub_out([_sub("nohost")])["s"]
    assert entry["needs_setup"] is True
    assert entry["extends"] == "nohost"


# A paused or archived host, and a host that only another org holds, are
# facts of the SQL of step 2. The R8 twins prove them on a database:
# ``test_r8_a_host_in_the_own_org_is_met_until_it_is_paused`` and
# ``test_r8_a_host_that_only_another_org_holds_is_missing``.

_GATED_CRM = {"jobs": (SystemContribution("jobs", "crm.lead", "crm", "crm"),),
              "nav": (SystemContribution("nav", "/crm", "crm", "crm"),)}


def _gated(extends: Any, can_use: Any, system: Any = None) -> dict[str, Any]:
    out = resolve.resolve(_GATED_CRM if system is None else system,
                          [_sub(extends)], [_claim("s", "k-s")], can_use)
    return {e["install_id"]: e for e in out["jobs"]}


def test_a_gated_system_host_is_met_when_the_viewer_can_use_it() -> None:
    entry = _gated("crm", {"crm"}.__contains__)["s"]
    assert entry["needs_setup"] is False
    assert entry["extends"] == "crm"


def test_a_gated_system_host_is_missing_when_the_viewer_cannot_use_it() -> None:
    """The gate hides each CRM entry, so CRM is not present for this viewer.
    The sub-app shows its setup card, and still names its host."""
    out = _gated("crm", _none)
    assert set(out) == {"s"}
    assert out["s"]["needs_setup"] is True
    assert out["s"]["extends"] == "crm"


def test_one_usable_entry_makes_a_system_host_present() -> None:
    system = {"nav": (SystemContribution("nav", "/crm", "crm", "crm"),
                      SystemContribution("nav", "/crm/open", "crm", None))}
    assert _gated("crm", _none, system)["s"]["needs_setup"] is False


def test_a_system_host_with_no_feature_is_met_for_each_viewer() -> None:
    system = {"nav": (SystemContribution("nav", "/home", "home", None),)}
    assert _gated("home", _none, system)["s"]["needs_setup"] is False


def test_a_bad_feature_on_a_system_entry_fails_closed() -> None:
    system = {"nav": (SystemContribution("nav", "/crm", "crm", ""),)}  # type: ignore[arg-type]
    assert _gated("crm", _all, system)["s"]["needs_setup"] is True


@pytest.mark.parametrize(("can_use", "setup"), [({"crm"}.__contains__, False), (_none, True)])
def test_a_package_need_of_a_gated_system_package_follows_the_gate(can_use, setup) -> None:
    man = {"id": "mine", "needs": [{"package": "crm"}]}
    out = resolve.resolve(_GATED_CRM, [_inst("o", "a", manifest=man)], [_claim("o", "k")],
                          can_use)
    assert _keys(out) == ([("crm.lead", None)] if setup is False else []) + [("k", "o")]
    assert out["jobs"][-1]["needs_setup"] is setup


@pytest.mark.parametrize("extends", [3, "", "Bad Id", "UPPER", "a" * 60, ["crm"], {"id": "crm"}, True])
def test_a_malformed_extends_fails_closed(extends: Any) -> None:
    entry = _sub_out([_sub(extends)])["s"]
    assert entry["needs_setup"] is True
    assert "extends" not in entry


def test_a_null_extends_is_no_host() -> None:
    entry = _sub_out([_sub(None)])["s"]
    assert entry["needs_setup"] is False
    assert "extends" not in entry


def test_a_sub_app_is_never_its_own_host() -> None:
    entry = _sub_out([_sub("sub")], {})["s"]
    assert entry["needs_setup"] is True


def test_the_host_adds_one_need_to_the_other_needs() -> None:
    man = {"id": "sub", "extends": "crm", "needs": [{"feature": "hr"}]}
    out = resolve.resolve(_CRM, [_inst("s", "sub", manifest=man)], [_claim("s", "k")],
                          {"crm"}.__contains__)
    assert out["jobs"][0]["needs_setup"] is True


def test_only_an_install_with_extends_carries_the_extends_key() -> None:
    plain = _inst("p", "plain")
    sub = _sub("crm")
    out = _sub_out([plain, sub])
    assert out["p"] == {"key": "k-p", "source": "org", "install_id": "p", "needs_setup": False}
    assert out["s"]["extends"] == "crm"


def test_a_payload_cannot_set_the_extends_key() -> None:
    out = resolve.resolve({}, [_inst("p", "plain")], [_claim("p", "k", extends="crm")], _all)
    assert "extends" not in out["jobs"][0]


def test_the_version_changes_only_for_an_install_with_extends() -> None:
    plain = [_inst("p", "plain")]
    before = resolve.version_of(resolve.resolve({}, plain, [_claim("p", "k")], _all))
    again = resolve.version_of(resolve.resolve({}, plain, [_claim("p", "k")], _all))
    assert before == again
    sub = [_inst("p", "plain", manifest={"id": "plain", "extends": "crm"})]
    assert before != resolve.version_of(resolve.resolve({}, sub, [_claim("p", "k")], _all))


# ── e. The order ───────────────────────────────────────────────────────────


def test_system_first_then_position_then_key() -> None:
    system = {"jobs": (SystemContribution("jobs", "z-sys", "p", None),
                       SystemContribution("jobs", "a-sys", "p", None))}
    installs = [_inst("o", "a1"), _inst("g", "a2", "group")]
    claims = [_claim("o", "b", position=1), _claim("g", "a", position=1),
              _claim("o", "c", position=0), _claim("g", "d", position=-1)]
    out = resolve.resolve(system, installs, claims, _all)
    assert [k for k, _ in _keys(out)] == ["z-sys", "a-sys", "d", "c", "a", "b"]


def test_a_payload_cannot_replace_a_fixed_field() -> None:
    claim = _claim("o", "k", key="other", source="system", install_id=None,
                   needs_setup=False, label="Quotes")
    entry = resolve.resolve({}, [_inst("o", "a", manifest={"id": "m", "needs": ["x"]})],
                            [claim], _all)["jobs"][0]
    assert entry == {"key": "k", "source": "org", "install_id": "o",
                     "needs_setup": True, "label": "Quotes"}


# ── f. The version ─────────────────────────────────────────────────────────


def test_the_version_is_stable_and_follows_the_content() -> None:
    a = {"jobs": [{"key": "k", "label": "A", "n": 1}]}
    same = {"jobs": [{"n": 1, "label": "A", "key": "k"}]}
    other = {"jobs": [{"key": "k", "label": "B", "n": 1}]}
    v = resolve.version_of(a)
    assert re.fullmatch(r"[0-9a-f]{16}", v)
    assert resolve.version_of(same) == v
    assert resolve.version_of(other) != v
    assert resolve.manifest_body(a) == {"version": v, "contributions": a}


@pytest.mark.parametrize(("header", "want"), [
    (None, False), ("", False), ('"abc"', True), ('W/"abc"', True),
    ('"x", "abc"', True), ("*", True), ('"abcd"', False), ("abc", False),
])
def test_etag_matches(header, want: bool) -> None:
    assert resolve.etag_matches(header, "abc") is want


# ── g. The route ───────────────────────────────────────────────────────────


def _user() -> UserContext:
    return UserContext(email="Ana@Pkg.Test", role=UserRole.EMPLOYEE,
                       access=build_access(["feature:crm"]), organization_id=ORG)


def _call(monkeypatch, headers: list[tuple[bytes, bytes]]) -> Any:
    monkeypatch.setattr(get_settings(), "package_host_orgs", "*")
    seen: dict[str, Any] = {}

    class _Session:
        async def __aenter__(self):
            return "db"

        async def __aexit__(self, *_a):
            return False

    async def fake_resolve_for(db, *, viewer, can_use):
        seen.update(db=db, viewer=viewer, crm=can_use("crm"), hr=can_use("hr"))
        return resolve.manifest_body({"jobs": [{"key": "k"}]})

    monkeypatch.setattr(manifest, "_tenant_session", lambda: _Session())
    monkeypatch.setattr(resolve, "resolve_for", fake_resolve_for)
    req = Request({"type": "http", "method": "GET", "path": "/shell/manifest",
                   "headers": headers})
    return asyncio.run(manifest.shell_manifest(req, _user())), seen


def test_the_route_sends_the_body_and_the_etag(monkeypatch) -> None:
    resp, seen = _call(monkeypatch, [])
    version = resolve.version_of({"jobs": [{"key": "k"}]})
    assert resp.status_code == 200
    assert resp.headers["etag"] == f'"{version}"'
    assert resp.headers["cache-control"] == "private, no-cache"
    assert seen == {"db": "db", "viewer": "Ana@Pkg.Test", "crm": True, "hr": False}


def test_the_route_answers_304_on_a_match(monkeypatch) -> None:
    version = resolve.version_of({"jobs": [{"key": "k"}]})
    resp, _ = _call(monkeypatch, [(b"if-none-match", f'"{version}"'.encode())])
    assert resp.status_code == 304
    assert resp.body == b""
    assert resp.headers["etag"] == f'"{version}"'
    resp, _ = _call(monkeypatch, [(b"if-none-match", b'"stale"')])
    assert resp.status_code == 200


# ── h. One copy of each rule ───────────────────────────────────────────────


def test_the_sql_reads_the_one_share_rule() -> None:
    assert f"WHERE {sharing.SHARE_ROW} AND lower(g.subject) = :viewer" in resolve.INSTALLS_SQL
    pkg = ROOT / "apps/services/gateway/gateway/package_host"
    copies = [p.name for p in pkg.glob("*.py")
              if "strpos(g.subject" in p.read_text(encoding="utf-8")]
    assert copies == ["sharing.py"]


def test_the_resolve_reads_the_one_group_read() -> None:
    src = inspect.getsource(resolve)
    assert "from gateway.routes.crm.access import my_groups" in src
    assert "org_group_member" not in src
    assert "_MY_GROUPS_SQL" not in src


def test_the_route_module_runs_no_sql() -> None:
    tree = ast.parse(inspect.getsource(manifest))
    names = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}
    assert "text" not in names
    assert not re.search(r"\bSELECT\b", inspect.getsource(manifest))



# ── i. The connections (WS-STU I1a) ────────────────────────────────────────


@pytest.mark.parametrize(("manifest", "names"), [
    ({"id": "m"}, ()),
    ({"id": "m", "connections": []}, ()),
    ({"id": "m", "connections": ["mcp:tally", "zoho"]}, ("mcp:tally", "zoho")),
    ({"id": "m", "connections": "zoho"}, None),
    ({"id": "m", "connections": ["zoho", 3]}, None),
    ({"id": "m", "connections": None}, None),
    ({"id": "m", "connections": {"zoho": True}}, None),
    ("not an object", ()),
])
def test_connection_names(manifest: Any, names: Any) -> None:
    assert resolve.connection_names(manifest) == names


@pytest.mark.parametrize(("connections", "met", "setup"), [
    ([], frozenset(), False),
    (["mcp:tally"], frozenset(), True),
    (["mcp:tally"], frozenset({"mcp:tally"}), False),
    (["mcp:tally", "zoho"], frozenset({"mcp:tally"}), True),
    (["mcp:tally", "zoho"], frozenset({"zoho", "mcp:tally", "github"}), False),
    ("mcp:tally", frozenset({"mcp:tally"}), True),
    ([None], frozenset({"mcp:tally"}), True),
])
def test_needs_setup_follows_the_connections(connections: Any, met: frozenset[str],
                                             setup: bool) -> None:
    # I9a: a plain name is an `org` need, so the install is an approved org install.
    installs = [_inst("o", "a", review="approved",
                      manifest={"id": "m", "connections": connections})]
    # I9b-2: each org row is approved for this install.
    out = resolve.resolve({}, installs, [_claim("o", "k")], _all, resolve.Met(org=_org_met(*met)),
                          pins={"o": _pins(*met)})
    assert out["jobs"][0]["needs_setup"] is setup


def test_a_connection_need_never_lives_in_needs() -> None:
    """``connections`` is the one place of a connection need. ``needs`` keeps
    its two kinds, so ``{"connection": ...}`` there still fails closed."""
    assert frozenset({"feature", "package"}) == resolve.NEED_KINDS
    manifest = {"id": "m", "needs": [{"connection": "zoho"}]}
    assert resolve.needs_met(manifest, _all, set(), resolve.Met(org=frozenset({"zoho"}))) is False


def test_the_connections_add_to_the_other_needs() -> None:
    manifest = {"id": "m", "needs": [{"feature": "hr"}], "connections": ["zoho"]}
    met = resolve.Met(org=_org_met("zoho"))
    assert resolve.needs_met(manifest, _all, set(), met, _pins("zoho")) is True
    assert resolve.needs_met(manifest, _none, set(), met, _pins("zoho")) is False
    assert resolve.needs_met(manifest, _all, set(), resolve.Met(), _pins("zoho")) is False
    # I9b-2: a bool True holds no pin, so it never meets an org need.
    assert resolve.needs_met(manifest, _all, set(), met, True) is False


class _Answer:
    def __init__(self, value: Any) -> None:
        self._value = value

    def scalar(self) -> Any:
        return self._value

    def all(self) -> Any:
        return self._value


class _CountingDb:
    """A session that answers the two statements of the one read, and counts
    each statement. The installs and the claims are patched."""

    def __init__(self, bound: str | None = ORG, providers: tuple[str, ...] = (),
                 pins: tuple[tuple[str, int, str], ...] = ()) -> None:
        self.bound = bound
        self.providers = providers
        #: WS-STU I9b-2: each approved account, as (app id, version, provider).
        #: It pins the row ``row-<provider>`` of :data:`providers`.
        self.pins = pins
        self.statements: list[tuple[str, dict[str, Any]]] = []

    async def execute(self, stmt: Any, params: dict[str, Any] | None = None) -> Any:
        from gateway.connections import store as connections
        from gateway.studio import account_approvals

        sql = str(stmt)
        self.statements.append((sql, dict(params or {})))
        if sql == resolve.BOUND_ORG_SQL:
            return _Answer(self.bound)
        if sql == account_approvals._PINS_MANY_SQL:
            return _Answer([(a, v, p, f"row-{p}", f"consent-{p}") for a, v, p in self.pins])
        assert sql == connections._MET_SQL, sql[:80]
        rows = []
        for p in self.providers:
            name, kind, scopes = (p if len(p) == 3 else (*p, [])) if isinstance(p, tuple) \
                else (p, "org", [])
            rows.append((name, kind, scopes, f"row-{name}", f"consent-{name}"))
        return _Answer(rows)


def _resolve_for(monkeypatch, db: _CountingDb, installs: list[InstallRow],
                 gate: str = "*") -> dict[str, Any]:
    """``resolve_for`` with the org bound as the auth layer binds it, and the
    gate ``STUDIO_CONNECTION_GATE_ORGS`` set to *gate*."""
    from acb_common.db import bind_tenant, release_tenant

    async def _visible(_db: Any, *, viewer: str) -> list[InstallRow]:
        return resolve.widest_per_app(installs)

    async def _claims(_db: Any, ids: Any) -> list[ClaimRow]:
        return [_claim(i, f"k-{i}") for i in ids]

    async def go() -> dict[str, Any]:
        token = bind_tenant(ORG)
        try:
            return await resolve.resolve_for(db, viewer="Ana@Pkg.Test", can_use=_all)
        finally:
            release_tenant(token)

    monkeypatch.setattr(resolve, "visible_installs", _visible)
    monkeypatch.setattr(resolve, "read_claims", _claims)
    monkeypatch.setattr(resolve, "system_contributions", lambda: {})
    monkeypatch.setattr(get_settings(), "studio_connection_gate_orgs", gate)
    return asyncio.run(go())


@pytest.mark.parametrize("gate", ["", "99999999-2222-3333-4444-555555555555"])
def test_the_gate_off_changes_nothing_off(monkeypatch, gate: str) -> None:
    """``STUDIO_CONNECTION_GATE_ORGS`` empty, or naming another org: the
    resolve is as before I1a. ``connections`` makes no need, and nothing
    reads the registry (mutation M7 drops the gate)."""
    db = _CountingDb(providers=())
    body = _resolve_for(monkeypatch, db, [
        _inst("o", "a", manifest={"id": "a", "connections": ["mcp:tally"]}),
        _inst("p", "b", manifest={"id": "b", "connections": "not a list"})], gate=gate)
    assert db.statements == []
    assert {e["needs_setup"] for e in body["contributions"]["jobs"]} == {False}


def test_with_no_set_the_connections_make_no_need() -> None:
    """The pure part: ``met`` None is the gate off, and it is the default."""
    manifest = {"id": "m", "connections": ["mcp:tally"]}
    assert resolve.needs_met(manifest, _all, set()) is True
    assert resolve.needs_met(manifest, _all, set(), None) is True
    assert resolve.needs_met(manifest, _all, set(), resolve.Met()) is False
    out = resolve.resolve({}, [_inst("o", "a", manifest=manifest)], [_claim("o", "k")], _all)
    assert out["jobs"][0]["needs_setup"] is False


def test_an_install_with_no_connection_costs_no_statement(monkeypatch) -> None:
    """``/auth/me`` calls ``resolve_for`` (``routes/admin/me.py``). An app
    with no connection must add no statement to it."""
    db = _CountingDb()
    body = _resolve_for(monkeypatch, db, [
        _inst("o", "a", manifest={"id": "a"}),
        _inst("p", "b", manifest={"id": "b", "connections": []})])
    assert db.statements == []
    assert {e["needs_setup"] for e in body["contributions"]["jobs"]} == {False}


def test_the_set_is_read_once_for_the_viewer_in_the_bound_org(monkeypatch) -> None:
    from gateway.connections import store as connections
    from gateway.studio import account_approvals

    app_a, app_b = "aaaaaaaa-0000-0000-0000-000000000001", "bbbbbbbb-0000-0000-0000-000000000002"
    db = _CountingDb(providers=("mcp:tally",), pins=((app_a, 1, "mcp:tally"),))
    body = _resolve_for(monkeypatch, db, [
        _inst("o", app_a, review="approved", version=1,
              manifest={"id": "a", "connections": ["mcp:tally"]}),
        _inst("p", app_b, review="approved", version=1,
              manifest={"id": "b", "connections": ["zoho"]}),
        _inst("q", "c", manifest={"id": "c"})])
    # I9b-2: ONE more read, the approved accounts of the approved org installs.
    assert [s for s, _ in db.statements] == [resolve.BOUND_ORG_SQL, connections._MET_SQL,
                                             account_approvals._PINS_MANY_SQL]
    assert db.statements[1][1] == {"org": ORG, "member": "ana@pkg.test"}
    assert db.statements[2][1] == {"apps": [app_a, app_b], "versions": [1, 1]}
    setup = {e["install_id"]: e["needs_setup"] for e in body["contributions"]["jobs"]}
    assert setup == {"o": False, "p": True, "q": False}


def test_a_session_with_no_bound_org_meets_no_connection(monkeypatch) -> None:
    db = _CountingDb(bound=None, providers=("mcp:tally",))
    body = _resolve_for(monkeypatch, db, [
        _inst("o", "a", manifest={"id": "a", "connections": ["mcp:tally"]})])
    assert [s for s, _ in db.statements] == [resolve.BOUND_ORG_SQL]
    assert body["contributions"]["jobs"][0]["needs_setup"] is True


def test_the_mcp_name_rule_of_the_manifest_is_the_registry_rule() -> None:
    from acb_common.studio_manifest import CONNECTION_NAME_RE, MCP_SERVER_NAME
    from gateway.connections import mcp

    assert mcp.NAME_RE.pattern == f"^{MCP_SERVER_NAME}$"
    assert mcp.PREFIX == "mcp:"
    assert CONNECTION_NAME_RE.fullmatch(mcp.provider_for("tally-erp"))


def test_the_met_read_names_no_blob_and_no_other_member() -> None:
    """The one read of the registry. It reads the provider column only, and a
    member row counts only for the member of the read (the R8 twin proves it)."""
    from gateway.connections import store as connections

    sql = connections._MET_SQL
    assert sql.startswith("SELECT provider, scope_kind, scopes, CAST(id AS text), "
                          "CAST(consent_id AS text) FROM integration_connections")
    assert "credentials" not in sql
    assert "status = 'connected'" in sql
    assert "member_email = :member" in sql and "organization_id = CAST(:org AS uuid)" in sql



def test_i1d_both_reads_of_the_met_set_hold_the_mcp_proof() -> None:
    """WS-STU I1d (R7). The three reads of the met set append ``_MCP_PROVEN_SQL``,
    and store.py has no other SELECT that reads ``connected`` rows. A new
    reader of the met set must take the predicate, or this test goes red."""
    from gateway.connections import store as connections

    proof = connections._MCP_PROVEN_SQL
    assert proof.startswith("NOT (provider LIKE 'mcp:%' ")
    for term in ("provider_meta->>'auth'", "provider_meta->'keyless'",
                 "provider_meta->'last_test'->'ok'"):
        assert term in proof
    assert f"AND {proof}" in connections._MET_SQL
    assert f"AND {proof}" in connections._ORG_ACCOUNT_SQL
    # CONN-2 (task 7421): the accounts that an admin can choose from.
    assert f"AND {proof}" in connections._ORG_ACCOUNTS_SQL
    readers = sorted(
        name for name, value in vars(connections).items()
        if isinstance(value, str) and value.lstrip().upper().startswith("SELECT")
        and f"status = '{connections.STATUS_CONNECTED}'" in value)
    assert readers == ["_MET_SQL", "_ORG_ACCOUNTS_SQL", "_ORG_ACCOUNT_SQL"], readers


# ── ii. Whose account a connection need uses (WS-STU I9a) ─────────────────
#
# R7 mutations, run on 2026-11-14:
# * T1. `first_unmet_connection`: test `name in met.org` for a `member` need.
#   The truth table goes red at each "org row" case of a member need.
# * T2. `first_unmet_connection`: drop `org_approved`. The org cases with a
#   pending version, a private install, a group install and a draft go red.
# * T3. `org_install_approved`: drop the `scope_kind` test. The private and
#   the group cases of an approved version go red.

_INSTALLS = {            # name: (scope_kind, review_status)
    "org approved": ("org", "approved"),
    "org pending": ("org", "pending"),
    "org auto": ("org", "auto"),
    "private": ("private", "approved"),
    "group": ("group", "approved"),
    "draft": ("private", None),
}
_ROWS = {                # what the read of the viewer found
    "own row": resolve.Met(member=frozenset({"zoho"})),
    "org row": resolve.Met(org=_org_met("zoho")),
    "both rows": resolve.Met(org=_org_met("zoho"), member=frozenset({"zoho"})),
    # The row of ANOTHER member never reaches the pure rule: `met_providers`
    # drops it in SQL (the R8 twin proves it). So it reads as no row here.
    "another member's row": resolve.Met(),
    "no row": resolve.Met(),
}


def _truth(whose: str, row: str, install: str) -> bool:
    kind, review = _INSTALLS[install]
    need = {"id": "m", "connections": [{"name": "zoho", "as": whose}]}
    # I9b-2: the org row of each case is the approved account of the version.
    return resolve.connections_met(need, _ROWS[row],
                                   resolve.org_approval(kind, review, _pins("zoho")))


@pytest.mark.parametrize("install", list(_INSTALLS))
@pytest.mark.parametrize("row", list(_ROWS))
@pytest.mark.parametrize("whose", ["member", "org"])
def test_the_truth_table_of_a_connection_need(whose: str, row: str, install: str) -> None:
    if whose == "member":
        # A member need is met by the viewer's own row, and by no other row,
        # whatever the install is.
        want = row in ("own row", "both rows")
    else:
        # An org need is met by an org row AND an approved ORG install.
        want = row in ("org row", "both rows") and install == "org approved"
    assert _truth(whose, row, install) is want


def test_the_first_unmet_need_is_named_with_its_account() -> None:
    manifest = {"id": "m", "connections": [
        "zoho", {"name": "google_drive"}, {"name": "github", "as": "member"}]}
    met = resolve.Met(org=_org_met("zoho"), member=frozenset({"google_drive"}))
    assert resolve.first_unmet_connection(manifest, met, _pins("zoho")) == ("github", "member")
    met = resolve.Met(org=_org_met("zoho"), member=frozenset({"google_drive", "github"}))
    assert resolve.first_unmet_connection(manifest, met, _pins("zoho")) is None
    assert resolve.first_unmet_connection(manifest, met, False) == ("zoho", "org")
    # A mail connector defaults to the member's account, never an org row.
    drive = {"id": "m", "connections": ["google_drive"]}
    assert resolve.first_unmet_connection(
        drive, resolve.Met(org=_org_met("google_drive")), _pins("google_drive")) == (
        "google_drive", "member")


@pytest.mark.parametrize("connections", ["zoho", [3], [{"as": "org"}], {"zoho": 1}, None])
def test_a_connections_value_of_a_wrong_shape_fails_closed_with_no_name(connections: Any) -> None:
    manifest = {"id": "m", "connections": connections}
    everything = resolve.Met(org=frozenset({"zoho"}), member=frozenset({"zoho"}))
    assert resolve.first_unmet_connection(manifest, everything, True) == (None, None)
    assert resolve.connections_met(manifest, everything, True) is False


def test_the_sidebar_reads_the_review_status_of_the_install() -> None:
    """`needs_setup` of the resolve follows the same rule as the door."""
    manifest = {"id": "m", "connections": ["zoho"]}
    met = resolve.Met(org=_org_met("zoho"))
    setups = {}
    for name, (kind, review) in _INSTALLS.items():
        row = _inst("i", "a", kind, manifest=manifest, review=review)
        out = resolve.resolve({}, [row], [_claim("i", "k")], _all, met, pins={"i": _pins("zoho")})
        setups[name] = out["jobs"][0]["needs_setup"]
    assert setups == {"org approved": False, "org pending": True, "org auto": True,
                      "private": True, "group": True, "draft": True}


def test_the_installs_sql_reads_the_review_status_of_the_version() -> None:
    assert "v.review_status" in resolve.INSTALLS_SQL


def test_the_sidebar_gives_the_owner_the_answer_of_the_door() -> None:
    """I9a round 2. The door runs the DRAFT for the owner, so an `org` need is
    never met for them. The sidebar must say `needs_setup` for the owner too,
    and `ready` for another member of the same approved org install. A
    `member` need is the same for both."""
    org_need = {"id": "m", "connections": ["zoho"]}
    member_need = {"id": "m", "connections": [{"name": "zoho", "as": "member"}]}
    met = resolve.Met(org=_org_met("zoho"), member=frozenset({"zoho"}))

    def setup(manifest: Any, viewer: str | None) -> bool:
        row = _inst("i", "a", "org", manifest=manifest, review="approved", owner="ana@pkg.test")
        out = resolve.resolve({}, [row], [_claim("i", "k")], _all, met, viewer,
                              pins={"i": _pins("zoho")})
        return out["jobs"][0]["needs_setup"]

    assert setup(org_need, "Ana@Pkg.Test") is True      # the owner, any case
    assert setup(org_need, "ben@pkg.test") is False      # another member
    assert setup(org_need, None) is False
    assert setup(member_need, "ana@pkg.test") is False   # a member need is unchanged
    assert setup(member_need, "ben@pkg.test") is False


def test_the_installs_sql_reads_the_owner_of_the_app() -> None:
    assert "lower(a.owner_email)" in resolve.INSTALLS_SQL


@pytest.mark.parametrize("declared", ["Member", "ORG", "all", "", 1, ["org"]])
def test_a_stored_invalid_as_fails_closed(declared: Any) -> None:
    from acb_common.studio_manifest import connection_item

    manifest = {"id": "m", "connections": [{"name": "zoho", "as": declared}]}
    everything = resolve.Met(org=frozenset({"zoho"}), member=frozenset({"zoho"}))
    assert connection_item({"name": "zoho", "as": declared}) is None
    assert resolve.connection_names(manifest) is None
    assert resolve.first_unmet_connection(manifest, everything, True) == (None, None)


def test_an_empty_member_matches_no_member_row() -> None:
    from gateway.connections import store as connections

    class Db:
        async def execute(self, stmt: Any, params: Any = None) -> Any:
            return _Answer([("zoho", "member", ["a"], "m-1", "k-1"),
                            ("github", "org", [], "o-1", "k-2")])

    github = {"github": (OrgAccount(id="o-1", consent_id="k-2", scopes=frozenset()),)}
    for who in ("", "   ", None):
        got = asyncio.run(connections.met_providers(Db(), ORG, who))  # type: ignore[arg-type]
        assert got == (github, {})
    got = asyncio.run(connections.met_providers(Db(), ORG, "Ana@Pkg.Test"))
    assert got == (github, {"zoho": (frozenset({"a"}),)})


# ---- WS-STU I9b-1: the scope rule and the reasons -----------------------------------------------
# R7 mutations (each turns a NAMED test red; the report lists the result):
# * S1. `need_reason`: `len(row) >= len(scopes)` for the subset test.
# * S2. `need_reason`: fold the case of the scopes.
# * S3. `need_reason`: drop `not org_approved` for an org need.
# * S4. `need_reason`: return `missing` for a fewer-scopes row.
# * S5. `need_reason`: drop the empty-scopes rule (an empty row meets a need with scopes).


def _need(whose: str, scopes: list[str] | None) -> dict[str, Any]:
    item: dict[str, Any] = {"name": "zoho", "as": whose}
    if scopes is not None:
        item["scopes"] = scopes
    return {"connections": [item]}


def _rows(whose: str, *rows: frozenset[str]) -> resolve.Met:
    if whose == "member":
        return resolve.Met(member={"zoho": tuple(rows)} if rows else {})
    # I9b-2: an org row has an id and a consent id. :data:`_APPROVED` pins the first.
    group = {"zoho": tuple(OrgAccount(id=f"row-zoho-{i}", consent_id=f"consent-zoho-{i}",
                                      scopes=r) for i, r in enumerate(rows))} if rows else {}
    return resolve.Met(org=group)


#: The approval of the first org row of :func:`_rows` (WS-STU I9b-2).
_APPROVED = {"zoho": resolve.AccountPin("row-zoho-0", "consent-zoho-0")}


_SCOPES = [
    # (need scopes, row scopes, reason of a MEMBER need)
    (None, frozenset(), None),
    ([], frozenset(), None),
    (["a", "b"], frozenset({"a", "b"}), None),  # equal
    (["a"], frozenset({"a", "b"}), None),  # more
    (["a", "b"], frozenset({"a"}), "reconnect"),  # fewer
    (["a", "b"], frozenset({"c", "d"}), "reconnect"),  # same size, other scopes
    (["Mail.Read"], frozenset({"mail.read"}), "reconnect"),  # case differs
    (["a"], frozenset(), "reconnect"),  # the row holds no scope
    (None, frozenset({"a"}), None),
]


@pytest.mark.parametrize(("need", "row", "reason"), _SCOPES)
def test_i9b1_member_scope_subset_rule(need: Any, row: Any, reason: Any) -> None:
    got = resolve.first_unmet_need(_need("member", need), _rows("member", row))
    assert (got is None) == (reason is None)
    if reason is not None:
        assert got == ("zoho", "member", reason)


@pytest.mark.parametrize(("need", "row", "reason"), _SCOPES)
@pytest.mark.parametrize("approved", [True, False])
def test_i9b1_org_scope_rule_and_approval(need: Any, row: Any, reason: Any, approved: bool) -> None:
    got = resolve.first_unmet_need(_need("org", need), _rows("org", row),
                                   _APPROVED if approved else False)
    # An unapproved org need always says org_approval, whatever the row holds.
    want = reason if approved else "org_approval"
    assert (got[2] if got else None) == want


_ROW_CASES = [
    ((), ["a", "b"]),  # no row
    ((frozenset({"a"}),), ["a", "b"]),  # fewer
    ((frozenset({"a", "b"}),), ["a", "b"]),  # equal
    ((frozenset({"a", "b", "c"}),), ["a", "b"]),  # more
    ((frozenset(),), ["a"]),  # a row with no scope
    ((frozenset({"a"}),), None),  # a wrong shape of scopes
    ((), []),
]


@pytest.mark.parametrize(("rows", "need"), _ROW_CASES)
def test_i9b1_unapproved_org_need_never_says_reconnect_or_missing(rows: Any, need: Any) -> None:
    """The org account stays hidden from a non-admin: for an org need of an install
    that no admin approved, the reason is org_approval for each state of the org rows."""
    manifest = {"connections": [{"name": "zoho", "as": "org", "scopes": need}]}
    got = resolve.first_unmet_need(manifest, _rows("org", *rows), False)
    assert got == ("zoho", "org", "org_approval")
    assert resolve.need_reason("zoho", "org", None if need is None else tuple(need),
                               _rows("org", *rows), False) == "org_approval"


def test_i9b1_missing_row_is_missing_for_each_account_and_approval() -> None:
    for whose in ("member", "org"):
        for approved in (_APPROVED, False):
            got = resolve.first_unmet_need(_need(whose, ["a"]), _rows(whose), approved)
            # An org need hides the org account: org_approval, never missing. I9b-2:
            # an approval whose row is gone (no connected row) says org_approval too.
            want = "org_approval" if whose == "org" else "missing"
            assert got == ("zoho", whose, want)
    # An org row never meets a member need, and a member row never an org need.
    assert resolve.first_unmet_need(_need("member", None), _rows("org", frozenset())) == (
        "zoho", "member", "missing")
    assert resolve.first_unmet_need(_need("org", None), _rows("member", frozenset()),
                                    _APPROVED) == ("zoho", "org", "org_approval")
    assert resolve.first_unmet_need(_need("org", None), _rows("member", frozenset()), False) == (
        "zoho", "org", "org_approval")


def test_i9b1_no_union_of_two_rows() -> None:
    """Two rows with {a} and {b} do not meet a need of {a, b}: no single account holds both."""
    met = _rows("member", frozenset({"a"}), frozenset({"b"}))
    assert resolve.first_unmet_need(_need("member", ["a", "b"]), met) == (
        "zoho", "member", "reconnect")
    met = _rows("member", frozenset({"a"}), frozenset({"a", "b"}))
    assert resolve.first_unmet_need(_need("member", ["a", "b"]), met) is None


def test_i9b1_a_wrong_scopes_shape_is_never_met() -> None:
    for bad in ("a", [1], {"a": 1}):
        manifest = {"connections": [{"name": "zoho", "as": "member", "scopes": bad}]}
        assert resolve.first_unmet_need(manifest, _rows("member", frozenset({"a"}))) == (
            "zoho", "member", "reconnect")


def test_i9b1_the_old_tuple_and_set_shapes_still_work() -> None:
    manifest = _need("org", None)
    assert resolve.first_unmet_connection(manifest, resolve.Met(), True) == ("zoho", "org")
    # I9b-2: an org entry with no id, and a bool True with no pin, never meet an org need.
    assert resolve.first_unmet_connection(
        manifest, resolve.Met(org=frozenset({"zoho"})), True) == ("zoho", "org")
    assert resolve.first_unmet_connection(
        manifest, resolve.Met(org={"zoho": (frozenset(),)}), _APPROVED) == ("zoho", "org")
    assert resolve.first_unmet_connection(manifest, _rows("org", frozenset()), _APPROVED) is None
    assert resolve.first_unmet_need({"connections": [{"as": "org"}]}, resolve.Met()) == (
        None, None, "missing")


def test_i9b1_the_sidebar_needs_setup_follows_the_rule() -> None:
    manifest = _need("member", ["a", "b"])
    assert resolve.needs_met(manifest, _all, set(), _rows("member", frozenset({"a"}))) is False
    assert resolve.needs_met(manifest, _all, set(), _rows("member", frozenset({"a", "b"}))) is True
