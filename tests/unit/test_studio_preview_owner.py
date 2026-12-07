"""WS-STU I9c-1 and I9c-2 — the owner's preview counts the org MCP row, with no database.

Spec: ``project-docs/specs/ai_studio_rows/I9c.md`` (decisions D1 to D9). Code:
``gateway/package_host/resolve.py`` (``need_reason``, ``first_unmet_need``,
``first_unmet_connection`` and the one builder ``preview_owner_names``) and
``gateway/routes/studio/invoke.py`` (``_needs_connection``, ``_check``,
``_held_live_read``, ``_live_unmet``, ``_run_live``). I9c-2 (D9) adds
``gateway/routes/studio/connections.py`` (``_need_reason``,
``_preview_owner``, ``_owned_draft``, ``connection_rows``, ``_check_member``
and the read and the ask routes). The R8 twin is
``tests/unit/test_studio_preview_owner_r8.py``.

a. The truth table of ``need_reason``. An ``org`` need counts an org row
   with an id only when its name is in ``preview_owner``, starts with
   ``mcp:``, and ``org_approved`` is False. No such row gives ``missing``.
   Else the scope test decides. Each other case keeps the I9b-2 pin rule.
   The ``member`` branch never reads ``preview_owner``.
b. ``preview_owner_names`` gives each ``mcp:`` need with ``as: org`` that the
   grant allows, and only while ``STUDIO_LIVE_PREVIEW_ORGS`` holds the org.
c. ``_needs_connection`` builds the set only for a preview with no install.
d. The structural fence: outside ``resolve.py``, only ``invoke.py`` and
   ``connections.py`` name ``preview_owner=`` or ``preview_owner_names(``.
   In ``resolve.py`` only the three rule functions and the builder name
   them. In ``invoke.py`` only ``_needs_connection`` and ``_live_unmet``
   name them. In ``connections.py`` only ``_need_reason`` and
   ``_preview_owner`` name them (I9c-2). The fences went red when a comment
   that names the seam was added to ``routes/studio/drafts.py``, to
   ``resolve.resolve`` and to ``connections._check_member``.
e. I9c-2. The line of the read and the ask of ``connections.py`` read the
   same set. The owner's met line reads ``met`` True and ``reason`` ``ok``,
   and an ask of it answers ``already_met``. The set comes from the session
   org and ``has_permission`` of the owner only. D10: an unmet line of a name
   in the set reads ``can_connect`` False. Only the read and the ask routes
   take the set (F2 fence).

**The mutations (R7), each ran by hand on 2026-12-06.**

* N1. ``_needs_connection``: drop ``install is None``.
  ``test_needs_connection_builds_the_set_only_for_a_draft_preview`` goes red
  (the case of a private install, whose ``org_approved`` is False).
* N2. ``preview_owner_names``: drop the grant test.
  ``test_the_builder_needs_the_grant`` goes red.
* N3. ``preview_owner_names``: drop the flag test.
  ``test_the_builder_needs_the_flag`` goes red.
* N4. ``need_reason``: drop the ``mcp:`` prefix test.
  ``test_a_name_that_is_not_mcp_keeps_the_pin_rule`` goes red.
* N4b. ``preview_owner_names``: drop the ``mcp:`` prefix test.
  ``test_the_builder_gives_each_mcp_org_need_with_the_grant`` goes red.
* N5. ``need_reason``: drop the ``org_approved is False`` test.
  ``test_an_install_keeps_the_pin_rule`` goes red.
* N6. ``_needs_connection``: drop the ``preview`` test.
  ``test_needs_connection_builds_the_set_only_for_a_draft_preview`` goes red.

**The mutations of I9c-2 (R7), each ran by hand on 2026-12-06.**

* C1. ``connections._need_reason``: drop ``preview_owner=owner``.
  ``test_i9c2_the_owner_line_is_met_with_the_grant`` and
  ``test_i9c2_an_ask_of_a_met_owner_line_answers_already_met`` go red, and
  so does the R8 ``test_r8_i9c2_the_owner_with_the_grant_reads_a_met_line``.
* C1b. ``package_connections``: drop ``owner`` from the call of
  ``connection_rows``. The R8 ``test_r8_i9c2_the_owner_with_the_grant_reads_a_met_line``
  goes red, with five negative R8 lines that then read ``org_approval``.
* C2. ``preview_owner_names``: drop the grant test.
  ``test_i9c2_the_route_set_needs_the_grant`` goes red, and so does the R8
  ``test_r8_i9c2_the_owner_without_the_grant_reads_org_approval``.
* C3. ``_owner_line_connect``: drop the owner-set guard (D10).
  ``test_i9c2_the_owner_set_never_opens_connect``,
  ``test_i9c2_the_route_line_of_an_owner_admin_offers_no_connect`` and the R8
  ``test_r8_i9c2_an_owner_admin_with_no_row_gets_no_connect`` go red.
* C4. ``package_connections``: drop ``owner`` from the ``unmet`` list.
  ``test_i9c2_the_route_reads_no_ask_of_a_met_owner_line`` goes red. The
  row masks ``asked`` with ``reason is not None``, so the answer itself
  does not change. The test holds the read of the asks to the unmet names.
"""

from __future__ import annotations

import ast
import asyncio
from pathlib import Path
from typing import Any

import pytest
from acb_common import get_settings
from gateway.connections.store import OrgAccount
from gateway.package_host import resolve
from gateway.routes.studio import invoke

from tests.unit.test_studio_connect_in_place import (  # noqa: F401
    world as _i8a_world,
)

ROOT = Path(__file__).resolve().parents[2]
GH = "mcp:github"
GRANT = "integrations:use:mcp-github"
ORG = "11111111-1111-1111-1111-111111111111"


def _row(rid: str | None = "row-1", scopes: frozenset[str] = frozenset()) -> OrgAccount:
    return OrgAccount(id=rid or "", consent_id="consent-1", scopes=scopes)


def _met(*rows: OrgAccount, name: str = GH) -> resolve.Met:
    return resolve.Met(org={name: rows} if rows else {}, member=frozenset())


OWNER = frozenset({GH})


@pytest.fixture
def live_on(monkeypatch):
    monkeypatch.setattr(get_settings(), "studio_live_preview_orgs", "*")


# ── a. The truth table of need_reason ──────────────────────────────────────


def test_the_owner_counts_an_org_row_with_an_id() -> None:
    assert resolve.need_reason(GH, "org", (), _met(_row()), False, preview_owner=OWNER) is None


def test_no_row_and_a_row_with_no_id_give_missing() -> None:
    assert resolve.need_reason(GH, "org", (), _met(), False,
                               preview_owner=OWNER) == resolve.REASON_MISSING
    assert resolve.need_reason(GH, "org", (), _met(_row(None)), False,
                               preview_owner=OWNER) == resolve.REASON_MISSING
    plain = resolve.Met(org=frozenset({GH}), member=frozenset())
    assert resolve.need_reason(GH, "org", (), plain, False,
                               preview_owner=OWNER) == resolve.REASON_MISSING


def test_the_scope_test_still_decides() -> None:
    met = _met(_row(scopes=frozenset({"read"})))
    assert resolve.need_reason(GH, "org", ("read",), met, False, preview_owner=OWNER) is None
    assert resolve.need_reason(GH, "org", ("read", "write"), met, False,
                               preview_owner=OWNER) == resolve.REASON_RECONNECT
    assert resolve.need_reason(GH, "org", None, met, False,
                               preview_owner=OWNER) == resolve.REASON_RECONNECT


def test_a_name_not_in_the_set_keeps_org_approval() -> None:
    assert resolve.need_reason(GH, "org", (), _met(_row()), False) == resolve.REASON_ORG_APPROVAL
    assert resolve.need_reason(GH, "org", (), _met(_row()), False,
                               preview_owner=frozenset({"mcp:other"})) == (
        resolve.REASON_ORG_APPROVAL)


def test_a_name_that_is_not_mcp_keeps_the_pin_rule() -> None:
    met = _met(_row(), name="zoho")
    assert resolve.need_reason("zoho", "org", (), met, False,
                               preview_owner=frozenset({"zoho"})) == resolve.REASON_ORG_APPROVAL


def test_an_install_keeps_the_pin_rule() -> None:
    """``org_approved`` that is not the literal False (pins, an empty map, a
    bool True) keeps the I9b-2 rule, whatever ``preview_owner`` holds."""
    met = _met(_row())
    other_pin = {GH: resolve.AccountPin("row-2", "consent-2")}
    for approved in (other_pin, {}, True):
        assert resolve.need_reason(GH, "org", (), met, approved, preview_owner=OWNER) == (
            resolve.REASON_ORG_APPROVAL), approved
    good_pin = {GH: resolve.AccountPin("row-1", "consent-1")}
    assert resolve.need_reason(GH, "org", (), met, good_pin, preview_owner=OWNER) is None


def test_the_member_branch_never_reads_the_set() -> None:
    met = resolve.Met(org={GH: (_row(),)}, member=frozenset())
    assert resolve.need_reason(GH, "member", (), met, False,
                               preview_owner=OWNER) == resolve.REASON_MISSING


def test_the_two_wrappers_pass_the_set_on() -> None:
    manifest = {"connections": [GH]}
    met = _met(_row())
    assert resolve.first_unmet_need(manifest, met, False) == (GH, "org", "org_approval")
    assert resolve.first_unmet_need(manifest, met, False, preview_owner=OWNER) is None
    assert resolve.first_unmet_connection(manifest, met, False) == (GH, "org")
    assert resolve.first_unmet_connection(manifest, met, False, preview_owner=OWNER) is None


def test_the_default_is_the_empty_set() -> None:
    for fn in (resolve.need_reason, resolve.first_unmet_need, resolve.first_unmet_connection):
        import inspect

        param = inspect.signature(fn).parameters["preview_owner"]
        assert param.kind is inspect.Parameter.KEYWORD_ONLY
        assert param.default == frozenset()


# ── b. The one builder ─────────────────────────────────────────────────────


def _allow(*grants: str) -> Any:
    return lambda perm: perm in grants


def test_the_builder_gives_each_mcp_org_need_with_the_grant(live_on) -> None:
    manifest = {"connections": [GH, {"name": "mcp:jira", "as": "org"},
                                {"name": "mcp:notes", "as": "member"}, "zoho"]}
    got = resolve.preview_owner_names(ORG, manifest, _allow(GRANT, "integrations:use:mcp-jira",
                                                            "integrations:use:mcp-notes",
                                                            "integrations:use:zoho"))
    assert got == frozenset({GH, "mcp:jira"})
    # A check that allows each permission still gives no name that is not mcp.
    assert resolve.preview_owner_names(ORG, manifest, lambda _p: True) == frozenset(
        {GH, "mcp:jira"})


def test_the_builder_needs_the_grant(live_on) -> None:
    manifest = {"connections": [GH]}
    assert resolve.preview_owner_names(ORG, manifest, _allow()) == frozenset()
    assert resolve.preview_owner_names(ORG, manifest, _allow("integrations:use:mcp-jira")) == (
        frozenset())
    assert resolve.preview_owner_names(ORG, manifest, _allow(GRANT)) == OWNER


def test_the_builder_needs_the_flag(monkeypatch) -> None:
    manifest = {"connections": [GH]}
    monkeypatch.setattr(get_settings(), "studio_live_preview_orgs", "")
    assert resolve.preview_owner_names(ORG, manifest, _allow(GRANT)) == frozenset()
    monkeypatch.setattr(get_settings(), "studio_live_preview_orgs", "22222222-2222-2222-2222-222222222222")
    assert resolve.preview_owner_names(ORG, manifest, _allow(GRANT)) == frozenset()
    assert resolve.preview_owner_names(None, manifest, _allow(GRANT)) == frozenset()
    monkeypatch.setattr(get_settings(), "studio_live_preview_orgs", ORG)
    assert resolve.preview_owner_names(ORG, manifest, _allow(GRANT)) == OWNER


def test_the_builder_fails_closed(live_on) -> None:
    assert resolve.preview_owner_names(ORG, {"connections": [GH]}, None) == frozenset()
    assert resolve.preview_owner_names(ORG, {"connections": [GH]}, "yes") == frozenset()

    def _boom(_perm: str) -> bool:
        raise RuntimeError("the check failed")

    assert resolve.preview_owner_names(ORG, {"connections": [GH]}, _boom) == frozenset()
    for bad in (None, [], {"connections": "mcp:github"}, {"connections": [{"as": "org"}]}):
        assert resolve.preview_owner_names(ORG, bad, _allow(GRANT)) == frozenset()


def test_the_builder_uses_the_one_grant_seam(live_on, monkeypatch) -> None:
    from gateway.connections import mcp_tools

    seen: list[str] = []

    def _spy(may_use: Any, server: str) -> bool:
        seen.append(server)
        return True

    monkeypatch.setattr(mcp_tools, "member_may_use", _spy)
    assert resolve.preview_owner_names(ORG, {"connections": [GH]}, _allow()) == OWNER
    assert seen == ["github"]


# ── c. The door builds the set only for the owner's draft preview ─────────


MANIFEST = {"connections": [GH], "actions": [{"id": "issue_a", "uses": "mcp:github.get_issue"}]}


@pytest.fixture
def door(monkeypatch, live_on):
    monkeypatch.setattr(get_settings(), "studio_connection_gate_orgs", "*")

    async def _met_connections(_db: Any, *, viewer: str) -> Any:
        return _met(_row())

    async def _no_pins(_db: Any, *, scope_kind: Any, review_status: Any, **_k: Any) -> Any:
        # The real rule of an install with no approved account: the pins of
        # an approved ORG install are empty, and any other install is False.
        return resolve.org_approval(scope_kind, review_status, {})

    monkeypatch.setattr(invoke._resolve, "met_connections", _met_connections)
    monkeypatch.setattr(invoke._resolve, "install_org_approval", _no_pins)


def _needs(preview: bool, install: Any = None, may_use: Any = None) -> Any:
    return asyncio.run(invoke._needs_connection(
        object(), "ana@example.test", MANIFEST, "issue_a", preview, org=ORG, install=install,
        may_use=may_use))


def test_needs_connection_builds_the_set_only_for_a_draft_preview(door) -> None:
    from types import SimpleNamespace

    allow = _allow(GRANT)
    assert _needs(True, None, allow) is None
    assert _needs(False, None, allow) == invoke._Unmet(GH, "org", "org_approval")
    install = SimpleNamespace(scope_kind="org", review_status="approved", id="app-1", version=1)
    assert _needs(True, install, allow) == invoke._Unmet(GH, "org", "org_approval")
    # A private install (or a pending version) gives ``org_approved`` False,
    # so only the ``install is None`` test keeps the set out (N1).
    private = SimpleNamespace(scope_kind="private", review_status=None, id="app-2", version=1)
    assert _needs(True, private, allow) == invoke._Unmet(GH, "org", "org_approval")
    assert _needs(True, None, _allow()) == invoke._Unmet(GH, "org", "org_approval")
    assert _needs(True, None, None) == invoke._Unmet(GH, "org", "org_approval")


def test_live_unmet_reads_the_same_set(live_on) -> None:
    met = resolve.Met(org={GH: (_row(),)}, member=frozenset({GH}))
    assert invoke._live_unmet({"connections": [GH]}, met, org=ORG, may_use=_allow(GRANT)) is None
    assert invoke._live_unmet({"connections": [GH]}, met, org=ORG) == (GH, "org", "org_approval")
    member = {"connections": [{"name": GH, "as": "member"}]}
    assert invoke._live_unmet(member, met, org=ORG, may_use=_allow(GRANT)) == (
        GH, "member", "missing")
    by_scope = resolve.Met(org={GH: (_row(),)}, member={GH: (frozenset(),)})
    assert invoke._live_unmet(member, by_scope, org=ORG, may_use=_allow(GRANT)) == (
        GH, "member", "missing")


# ── d. The structural fence ────────────────────────────────────────────────


_NAMES = ("preview_owner=", "preview_owner_names(")
_RESOLVE = "apps/services/gateway/gateway/package_host/resolve.py"
_INVOKE = "apps/services/gateway/gateway/routes/studio/invoke.py"
_CONNECTIONS = "apps/services/gateway/gateway/routes/studio/connections.py"
#: The functions of ``resolve.py`` that may name the seam: the rule and the builder.
_RESOLVE_OWNERS = {"need_reason", "first_unmet_need", "first_unmet_connection",
                   "preview_owner_names"}
#: The functions of ``invoke.py`` that may name the seam (D4).
_INVOKE_OWNERS = {"_needs_connection", "_live_unmet"}
#: The functions of ``connections.py`` that may name the seam (D9): the one
#: rule of the line and the one call of the builder.
_CONNECTIONS_OWNERS = {"_need_reason", "_preview_owner"}


def _named_in(path: Path) -> bool:
    raw = path.read_text(encoding="utf-8")
    return any(n in raw for n in _NAMES)


def test_only_invoke_and_connections_name_the_seam_outside_resolve() -> None:
    found = []
    for top in ("apps", "packages"):
        for path in (ROOT / top).rglob("*.py"):
            rel = path.relative_to(ROOT).as_posix()
            if ("node_modules" in rel or "/.venv/" in rel
                    or rel in (_RESOLVE, _INVOKE, _CONNECTIONS)):
                continue
            if _named_in(path):
                found.append(rel)
    assert found == []


def _functions_naming(rel: str) -> set[str]:
    raw = (ROOT / rel).read_text(encoding="utf-8")
    lines = raw.splitlines()
    out: set[str] = set()
    for node in ast.walk(ast.parse(raw)):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            body = "\n".join(lines[node.lineno - 1:node.end_lineno])
            if any(n in body for n in _NAMES):
                out.add(node.name)
    return out


def test_in_resolve_only_the_rule_and_the_builder_name_the_seam() -> None:
    assert _functions_naming(_RESOLVE) <= _RESOLVE_OWNERS
    # D8: the install readers never name it.
    for reader in ("resolve", "resolve_for", "needs_met", "connections_met",
                   "install_org_approval"):
        assert reader not in _functions_naming(_RESOLVE)


def test_in_invoke_only_the_draft_preview_names_the_seam() -> None:
    assert _functions_naming(_INVOKE) == _INVOKE_OWNERS


def test_in_connections_only_the_rule_and_the_builder_call_name_the_seam() -> None:
    """D9: the module-level text outside a function never names the seam
    either, so a second call cannot hide at the top level."""
    assert _functions_naming(_CONNECTIONS) == _CONNECTIONS_OWNERS
    tree = ast.parse((ROOT / _CONNECTIONS).read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Expr)):
            continue
        assert not any(n in ast.unparse(node) for n in _NAMES), ast.unparse(node)


# ── e. I9c-2: the read and the ask of connections.py ──────────────────────


def _session_user(email: str = "owen@example.test", grants: tuple[str, ...] = (GRANT,)) -> Any:
    from acb_auth import UserContext, UserRole, build_access

    return UserContext(email=email, role=UserRole.EMPLOYEE, organization_id=ORG,
                       access=build_access(["feature:studio", *grants]))


def _needs_of(manifest: dict[str, Any]) -> Any:
    from gateway.routes.studio import connections

    return connections.connection_needs(manifest)


def test_i9c2_the_owner_line_is_met_with_the_grant(live_on) -> None:
    from gateway.routes.studio import connections

    manifest = {"connections": [GH]}
    user = _session_user()
    owner = connections._preview_owner(user, manifest)
    assert owner == OWNER
    rows = connections.connection_rows(_needs_of(manifest), _met(_row()), user, owner=owner)
    assert [(r["name"], r["met"], r["reason"], r["asked"]) for r in rows] == [
        (GH, True, "ok", False)]
    # With no set, the line is the I9b-1 line.
    rows = connections.connection_rows(_needs_of(manifest), _met(_row()), user)
    assert [(r["met"], r["reason"]) for r in rows] == [(False, "org_approval")]


def test_i9c2_the_route_set_needs_the_grant(live_on) -> None:
    from gateway.routes.studio import connections

    manifest = {"connections": [GH]}
    assert connections._preview_owner(_session_user(grants=()), manifest) == frozenset()
    assert connections._preview_owner(
        _session_user(grants=("integrations:use:mcp-jira",)), manifest) == frozenset()
    assert connections._preview_owner(_session_user(), manifest) == OWNER


def test_i9c2_the_route_set_needs_the_flag(monkeypatch) -> None:
    from gateway.routes.studio import connections

    monkeypatch.setattr(get_settings(), "studio_live_preview_orgs", "")
    assert connections._preview_owner(_session_user(), {"connections": [GH]}) == frozenset()


def test_i9c2_the_set_comes_from_the_session(live_on, monkeypatch) -> None:
    """R5: the org and the grant check are those of the session user."""
    from gateway.routes.studio import connections

    seen: list[Any] = []

    def _spy(org: Any, manifest: Any, may_use: Any) -> frozenset[str]:
        seen.append((org, manifest, may_use))
        return OWNER

    monkeypatch.setattr(connections.host_resolve, "preview_owner_names", _spy)
    user = _session_user()
    assert connections._preview_owner(user, {"connections": [GH]}) == OWNER
    assert seen == [(ORG, {"connections": [GH]}, user.has_permission)]


@pytest.mark.parametrize("label,need,met", [
    ("a row with no id", GH, _met(_row(None))),
    ("no row", GH, _met()),
    ("a zoho org need", "zoho", _met(_row(), name="zoho")),
    ("an mcp need as member", {"name": GH, "as": "member"}, _met(_row())),
    ("more scopes than the row", {"name": GH, "as": "org", "scopes": ["admin"]}, _met(_row())),
])
def test_i9c2_each_negative_line_reads_as_before(live_on, label: str, need: Any,
                                                 met: resolve.Met) -> None:
    """With the full set, each negative line reads what the I9b-1 rule
    reads for it, except that a missing org row reads ``missing`` (D2)."""
    from gateway.routes.studio import connections

    manifest = {"connections": [need]}
    user = _session_user(grants=(GRANT, "integrations:use:*"))
    owner = connections._preview_owner(user, manifest)
    rows = connections.connection_rows(_needs_of(manifest), met, user, owner=owner)
    assert rows[0]["met"] is False, label
    expected = {"a row with no id": "missing", "no row": "missing",
                "a zoho org need": "org_approval", "an mcp need as member": "missing",
                "more scopes than the row": "reconnect"}[label]
    assert rows[0]["reason"] == expected, label


def test_i9c2_an_ask_of_a_met_owner_line_answers_already_met(live_on) -> None:
    from fastapi import HTTPException
    from gateway.routes.studio import connections

    manifest = {"connections": [GH]}
    user = _session_user()
    needs = _needs_of(manifest)
    owner = connections._preview_owner(user, manifest)
    with pytest.raises(HTTPException) as exc:
        connections._check_member(GH, needs, _met(_row()), user, owner)
    assert exc.value.status_code == 409
    assert exc.value.detail["code"] == connections.ALREADY_MET
    # With no set, the same line is unmet (I9b-1), and the ask of an admin passes.
    assert connections._check_member(GH, needs, _met(_row()), user) is None


def test_i9c2_the_draft_read_builds_the_set_for_the_owner_only(live_on, monkeypatch) -> None:
    """``_owned_draft`` reads the package with ``get_package`` and the
    session email, so a member who is not the owner gets 404 and no set."""
    from datetime import UTC, datetime

    from fastapi import HTTPException
    from gateway.routes.studio import connections
    from gateway.studio import packages_store as store

    asked: list[str] = []
    now = datetime(2026, 12, 6, tzinfo=UTC)

    async def get_package(_db: Any, member: str, pid: str, **_k: Any) -> Any:
        asked.append(member)
        if member != "owen@example.test":
            return None
        return store.Package(id=pid, slug="app-1", name="App", description="",
                             owner_email=member, visibility="private", status="draft",
                             manifest={"connections": [GH]}, live_version=None,
                             created_at=now, updated_at=now)

    monkeypatch.setattr(connections.store, "get_package", get_package)
    needs, owner = asyncio.run(connections._owned_draft(object(), _session_user(), "p-1"))
    assert owner == OWNER and [n[0] for n in needs] == [GH]
    with pytest.raises(HTTPException) as exc:
        asyncio.run(connections._owned_draft(object(), _session_user("mel@example.test"), "p-1"))
    assert exc.value.status_code == 404
    assert asked == ["owen@example.test", "mel@example.test"]


# ── f. D10: the owner set never opens Connect ─────────────────────────────


_MANAGE = (GRANT, "integrations:manage")


@pytest.mark.parametrize("met,reason", [
    (_met(), "missing"),
    (_met(_row(None)), "missing"),
    (_met(_row()), "reconnect"),
])
def test_i9c2_the_owner_set_never_opens_connect(live_on, met: resolve.Met, reason: str) -> None:
    """An owner who holds the grant AND ``integrations:manage`` reads an
    unmet owner line with ``can_connect`` False, so ``connect.ts`` draws the
    ask line (I8f is parked). The scope case needs ``admin`` that no row holds."""
    from gateway.routes.studio import connections

    manifest = {"connections": [{"name": GH, "as": "org", "scopes": ["admin"]}
                                if reason == "reconnect" else GH]}
    user = _session_user(grants=_MANAGE)
    owner = connections._preview_owner(user, manifest)
    assert owner == OWNER
    row = connections.connection_rows(_needs_of(manifest), met, user, owner=owner)[0]
    assert (row["met"], row["reason"], row["can_connect"]) == (False, reason, False), row
    # With no set, the same admin keeps the I9b-1 line: org_approval, can_connect True.
    row = connections.connection_rows(_needs_of(manifest), met, user)[0]
    assert (row["reason"], row["can_connect"]) == ("org_approval", True), row


def test_i9c2_a_met_owner_line_keeps_its_can_connect(live_on) -> None:
    from gateway.routes.studio import connections

    manifest = {"connections": [GH]}
    user = _session_user(grants=_MANAGE)
    owner = connections._preview_owner(user, manifest)
    row = connections.connection_rows(_needs_of(manifest), _met(_row()), user, owner=owner)[0]
    assert (row["met"], row["can_connect"]) == (True, True), row


def test_i9c2_the_ask_of_an_unmet_owner_line_reads_the_same_rule(live_on) -> None:
    """The owner admin's ask of an unmet owner line is not refused with
    ``can_connect``, because the line shows no Connect (D10)."""
    from gateway.routes.studio import connections

    manifest = {"connections": [GH]}
    user = _session_user(grants=_MANAGE)
    owner = connections._preview_owner(user, manifest)
    assert connections._check_member(GH, _needs_of(manifest), _met(), user, owner) is None


def _route_get(i8a: Any, grants: list[str]) -> list[dict[str, Any]]:
    r = i8a._client(i8a._user(grants=grants)).get(i8a.PATH)
    assert r.status_code == 200, r.text
    return r.json()["connections"]


def test_i9c2_the_route_line_of_an_owner_admin_offers_no_connect(live_on, _i8a_world) -> None:  # noqa: F811
    """Through the route: the owner holds the grant and the right to manage,
    and org A holds no row. The line reads ``missing`` with no Connect."""
    import tests.unit.test_studio_connect_in_place as i8a

    _i8a_world.names = [GH]
    _i8a_world.met_org = {}
    rows = _route_get(i8a, ["feature:studio", *_MANAGE])
    assert [(r["met"], r["reason"], r["can_connect"]) for r in rows] == [
        (False, "missing", False)]
    _i8a_world.met_org = {GH: (_row(),)}
    rows = _route_get(i8a, ["feature:studio", *_MANAGE])
    assert [(r["met"], r["reason"]) for r in rows] == [(True, "ok")]


def test_i9c2_the_route_reads_no_ask_of_a_met_owner_line(live_on, _i8a_world) -> None:  # noqa: F811
    """The met owner line is not in the read of the asks (C4)."""
    import tests.unit.test_studio_connect_in_place as i8a

    _i8a_world.names = [GH, "mcp:other"]
    _i8a_world.met_org = {GH: (_row(),)}
    _route_get(i8a, ["feature:studio", GRANT])
    assert _i8a_world.asked_reads == [(i8a.OWEN, ["mcp:other"])]


# ── g. F2: only the read and the ask take the set ─────────────────────────


def _calls_in(rel: str) -> dict[str, list[ast.Call]]:
    tree = ast.parse((ROOT / rel).read_text(encoding="utf-8"))
    out: dict[str, list[ast.Call]] = {}
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            out[node.name] = [c for c in ast.walk(node) if isinstance(c, ast.Call)]
    return out


def _callers(calls: dict[str, list[ast.Call]], target: str) -> set[str]:
    return {fn for fn, cs in calls.items()
            if any(ast.unparse(c.func) == target for c in cs)}


def test_only_the_read_and_the_ask_take_the_owner_set() -> None:
    calls = _calls_in(_CONNECTIONS)
    assert _callers(calls, "_preview_owner") == {"_owned_draft"}
    assert _callers(calls, "_owned_draft") == {"package_connections", "ask_admin", "_owned_needs"}
    # ``_owned_needs`` drops the set: it returns item 0 only.
    src = ast.unparse(next(n for n in ast.walk(ast.parse(
        (ROOT / _CONNECTIONS).read_text(encoding="utf-8")))
        if isinstance(n, ast.AsyncFunctionDef) and n.name == "_owned_needs"))
    assert "return (await _owned_draft(db, user, pid))[0]" in src
    # Only the read passes a set to ``connection_rows``, and only the ask to ``_check_member``.
    rows = {fn for fn, cs in calls.items() for c in cs
            if ast.unparse(c.func) == "connection_rows"
            and (len(c.args) > 5 or any(k.arg == "owner" for k in c.keywords))}
    assert rows == {"package_connections"}
    checks = {fn for fn, cs in calls.items() for c in cs
              if ast.unparse(c.func) == "_check_member"
              and (len(c.args) > 4 or any(k.arg == "owner" for k in c.keywords))}
    assert checks == {"ask_admin"}


def test_no_other_module_reads_the_owner_set_of_connections() -> None:
    found = []
    for top in ("apps", "packages"):
        for path in (ROOT / top).rglob("*.py"):
            rel = path.relative_to(ROOT).as_posix()
            if "node_modules" in rel or "/.venv/" in rel or rel == _CONNECTIONS:
                continue
            raw = path.read_text(encoding="utf-8")
            if "_preview_owner(" in raw or "_owned_draft(" in raw or "_owner_line_connect(" in raw:
                found.append(rel)
    assert found == []
