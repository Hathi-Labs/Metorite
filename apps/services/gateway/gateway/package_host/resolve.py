"""The resolve of the shell manifest for one viewer (WS-PKG PKG-5b part 2).

Spec: ``project-docs/specs/package_host.md`` §5.2 (the five steps) and the
PKG-5b row of §10. The route is ``GET /shell/manifest`` in
``routes/shell/manifest.py``. This module has two parts:

* **The pure part** (:func:`resolve`, :func:`version_of`,
  :func:`etag_matches`). It reads no database and no clock. It picks the one
  install of each app, the winner of each key, the feature filter, the
  needs, the order and the hash.
* **The SQL part** (:func:`resolve_for`). It reads the installs that the
  viewer sees, and the claims of those installs, in a session that the
  caller opened with ``tenant_session()``. It opens no session and writes
  nothing.

**The steps of §5.2.**

1. The system packages come from
   :func:`acb_common.app_manifests.shell_manifest.load_contributes`. An entry
   holds ``key``, ``source`` ``system``, ``install_id`` None, ``needs_setup``
   False, ``feature`` and ``package``, and no payload.
2. An install shows only when it is ``active``, its ``ends_at`` is NULL or
   in the future, and its app is a Studio package that is not archived and
   not paused (``apps.paused_at``, WS-STU J3a). The pause of a package also
   pauses each install, so this term covers an install that a publish or a
   restore makes active during the pause.
   This read hides an install at its ``ends_at`` with no write. So
   ``store.expire_due`` (PKG-10a) only archives it later, and never has to
   hide it. An ``org`` install shows to each member. A ``group`` install shows to a
   member of the group, by ``routes/crm/access.my_groups``, the one group
   read. A private install shows to its owner, and to each grantee by
   :data:`gateway.package_host.sharing.SHARE_ROW`. A draft (``version``
   NULL) shows to its owner only.
3. A claim whose ``payload.feature`` the viewer does not hold never shows.
   ``user.can_use_feature`` decides, the one entitlement seam. A claim with
   no feature shows to each member. A feature that is not text fails closed.
4. ``needs_setup`` comes from the needs of the manifest, and is never
   stored. A need is ``{"feature": <slug>}`` or ``{"package": <id>}``. Any
   other shape counts as unmet (fail closed). A package need is met only by
   a system package that the viewer can use, or by an install that this
   viewer sees. A system package counts when one of its entries passes the
   feature check of step 3. The ``extends``
   of a sub-app (§8.2, PKG-15a) is one more package need. A host that is
   missing, paused, not text or the sub-app itself leaves the need unmet.
   Each entry of an install with ``extends`` carries ``"extends": <host>``.
   WS-STU I1a: while ``STUDIO_CONNECTION_GATE_ORGS`` holds the bound org
   (``acb_common.studio_flags.connection_gate_on``), each name of the
   manifest's ``connections`` is one more need (:func:`connections_met`).
   WS-STU I9a: a need has an account, ``org`` or ``member`` (``as``). A
   ``member`` need is met only by a ``connected`` member row of THIS viewer.
   An ``org`` need is met only by a ``connected`` org row AND an ``approved``
   version of an ORG install (:func:`org_install_approved`). WS-STU I9b-2:
   AND an approval of the org account of that version and provider
   (``studio/account_approvals.py``) whose ``connection_id`` and
   ``consent_id`` equal those of a connected org row now. A private
   install, a group install and a draft fail closed. A ``connections`` value
   of a wrong shape fails closed. With the
   org off the list, ``connections`` makes no need, as before I1a. ``needs``
   holds no connection need (``NEED_KINDS``).
5. The arrangement of §9 is not in PKG-5b.

**One app.** A viewer can see one app at two scopes (§4 lets them both
claim). The resolve keeps the widest: org, then group, then private, then
the older ``created_at``, then the lower id.

**One key.** Two apps can claim one key in front of one viewer (§5.2). The
same order picks one winner. A key that a system package holds stays the
system's. ``triggers`` and ``slot`` allow many claims, so they pick no
winner.

**The order in a point.** The system entries come first, in the order of
``load_contributes``. The claims of installs follow, by ``position``, then
by key, then by the order of their installs.

**The version** is the first 16 hex digits of the SHA-256 of the canonical
JSON of the viewer's own entries (``sort_keys``, compact separators). So it
needs no column, and it names nothing that the viewer does not see. The
route sends it as the ETag.

Fences: ``tests/unit/test_package_host_resolve.py`` (the pure part, with no
database) and ``tests/unit/test_package_host_resolve_r8.py`` (a real
database, FORCE RLS, two orgs).

**PKG-7.** :func:`install_feature_slugs` reads the feature slugs of the
install claims, and ``/auth/me`` adds them to its lists. Fences:
``tests/unit/test_auth_me_features.py`` and
``tests/unit/test_auth_me_install_features_r8.py``.
"""

from __future__ import annotations

import hashlib
import json
import re
import uuid
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from functools import cache
from typing import Any, NamedTuple

from acb_common.app_manifests.shell_manifest import SystemContribution, load_contributes
from acb_common.db import current_tenant
from acb_common.studio_flags import connection_gate_on, live_preview_on
from acb_common.studio_manifest import connection_item, connection_scopes
from sqlalchemy import text

from gateway.package_host.sharing import SHARE_ROW
from gateway.package_host.store import _BOUND_ORG, MANY_CLAIMS

#: The rank of a scope. A lower rank is a wider scope, and it wins (§5.2).
SCOPE_RANK: dict[str, int] = {"org": 0, "group": 1, "private": 2}
#: The length of the version, in hex digits.
VERSION_HEX = 16
#: The two shapes of a need in PKG-5b (§5.2 step 4).
NEED_KINDS = frozenset({"feature", "package"})

#: The shape of a package id. It is the pattern of ``Manifest.extends``.
PACKAGE_ID = re.compile(r"^[a-z][a-z0-9_-]{0,47}$")

CanUse = Callable[[str], bool]


# ── The rows ────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class InstallRow:
    """One install that the viewer sees after the SQL of step 2.

    ``manifest`` is the manifest of the installed version, or of the app for
    a draft. It can be any JSON value, and the needs check reads it.
    ``version`` is the installed version, and None for a draft. The viewer
    read of ``viewer.py`` (WS-STU J2a) reads it.
    """

    id: str
    app_id: str
    scope_kind: str
    scope_subject: str
    created_at: datetime
    manifest: Any
    version: int | None = None
    #: WS-STU I9a. The ``review_status`` of the installed version
    #: (``app_versions``), or None for a draft. An org need reads it.
    review_status: str | None = None
    #: WS-STU I9a. The owner of the app. The door runs the DRAFT for the owner,
    #: so an `org` need never counts an install for them (:func:`owns`).
    owner_email: str | None = None
    #: SHARE-1a. The roles that ``package_install.role_map`` of THIS install
    #: gives the viewer of the read (:func:`member_roles`). The row never holds
    #: the map, because the map holds the addresses of other members.
    roles: frozenset[str] = frozenset()


@dataclass(frozen=True)
class ClaimRow:
    """One claim of an install at one point."""

    install_id: str
    point: str
    key: str
    payload: Any
    position: int = 0


# ── The pure part ───────────────────────────────────────────────────────────


def order_key(install: InstallRow) -> tuple[int, datetime, str]:
    """The order of two installs: the wider scope, then the older, then the
    lower id. The first one wins."""
    return (SCOPE_RANK.get(install.scope_kind, len(SCOPE_RANK)), install.created_at, install.id)


def widest_per_app(installs: Iterable[InstallRow]) -> list[InstallRow]:
    """One install for each app: the first by :func:`order_key`."""
    best: dict[str, InstallRow] = {}
    for inst in installs:
        cur = best.get(inst.app_id)
        if cur is None or order_key(inst) < order_key(cur):
            best[inst.app_id] = inst
    return sorted(best.values(), key=order_key)


def manifest_id(manifest: Any) -> str | None:
    """The ``id`` of a manifest, or None."""
    if isinstance(manifest, Mapping):
        mid = manifest.get("id")
        if isinstance(mid, str) and mid:
            return mid
    return None


def host_of(manifest: Any) -> str | None:
    """The host package id of a sub-app, or None (§8.2, PKG-15a).

    None means the manifest has no ``extends``, or its ``extends`` is not a
    valid package id. :func:`needs_met` treats the second case as unmet.
    """
    if not isinstance(manifest, Mapping):
        return None
    host = manifest.get("extends")
    if isinstance(host, str) and PACKAGE_ID.fullmatch(host):
        return host
    return None


def host_met(manifest: Mapping[str, Any], packages: frozenset[str] | set[str]) -> bool:
    """True when the ``extends`` of *manifest* is absent or its host is present.

    A null ``extends`` means no host. Any other value that is not a valid
    package id fails closed. The sub-app is never its own host.
    """
    if manifest.get("extends") is None:
        return True
    host = host_of(manifest)
    return host is not None and host != manifest_id(manifest) and host in packages


def connection_names(manifest: Any) -> tuple[str, ...] | None:
    """The names in the ``connections`` of *manifest*, in order (WS-STU I1a).

    No key, or a manifest that is not an object, gives ``()``. An item is a
    text, or an object with a text ``name`` (I9a). A value that is not a list
    of these gives None, and each caller treats None as unmet. Pure, so IN-10
    ("used by") can read the same names."""
    if not isinstance(manifest, Mapping) or "connections" not in manifest:
        return ()
    items = manifest["connections"]
    if not isinstance(items, list):
        return None
    found = [connection_item(i) for i in items]
    if any(f is None for f in found):
        return None
    return tuple(f[0] for f in found if f is not None)


class Met(NamedTuple):
    """The connections that a viewer may use (WS-STU I9a, I9b-1, I9b-2):
    ``org`` holds each provider with a ``connected`` org row, and ``member``
    each provider with a ``connected`` row of the viewer. The two never mix.

    ``member`` is a set of names (no scope known: each row holds none), or a
    map from a provider to the scope set of EACH of its rows. ``org`` is a map
    from a provider to EACH of its org rows, as
    ``connections/store.OrgAccount`` (the id, the ``consent_id`` and the
    scopes, ``connections/store.met_providers``). An org entry with no id (a
    plain set of names, or a scope set) never meets an org need, because the
    rule of I9b-2 compares the id of the row with the approval."""

    org: Mapping[str, Any] | frozenset[str] = frozenset()
    member: Mapping[str, Any] | frozenset[str] = frozenset()


class AccountPin(NamedTuple):
    """The org account that an admin approved for one provider of one version
    (WS-STU I9b-2, ``studio/account_approvals.py``): the id of the org row and
    its ``consent_id`` at the approval."""

    connection_id: str
    consent_id: str


#: The approved accounts of one version: a provider to its :class:`AccountPin`.
Pins = Mapping[str, AccountPin]


def org_install_approved(scope_kind: str | None, review_status: str | None) -> bool:
    """True when an install is an ORG install of an ``approved`` version
    (WS-STU I9a, J2b-1). THE one test that an admin approved the version that
    runs. A private install, a group install, a draft and a preview give
    False, so an ``org`` need fails closed there."""
    return scope_kind == "org" and review_status == "approved"


def org_approval(scope_kind: str | None, review_status: str | None,
                 pins: Pins | None) -> Pins | bool:
    """The ``org_approved`` argument of :func:`need_reason` for one install
    (WS-STU I9b-2): its *pins* when it is an approved ORG install
    (:func:`org_install_approved`), else False. THE one place that joins the
    two tests, so no caller passes the pins of an install that is not
    approved. None, or no pin of a provider, leaves its org need unmet."""
    if not org_install_approved(scope_kind, review_status):
        return False
    return dict(pins or {})


def owns(install: InstallRow, viewer: str | None) -> bool:
    """True when *viewer* owns the app of *install* (WS-STU I9a). The action
    door runs the owner's draft, which is no install, so the sidebar must treat
    an `org` need of the owner as the door does: never approved."""
    return bool(viewer and install.owner_email
                and install.owner_email == viewer.strip().lower())


#: The three reasons that a connection need is unmet (WS-STU I9b-1).
REASON_MISSING = "missing"
REASON_RECONNECT = "reconnect"
REASON_ORG_APPROVAL = "org_approval"


def _rows_of(group: Mapping[str, Any] | frozenset[str], name: str) -> tuple[frozenset[str], ...]:
    """The scope set of each row of *name* in *group*: none when it holds no
    row. A plain set of names gives one row with no scope."""
    if isinstance(group, Mapping):
        return tuple(group.get(name, ()))
    return (frozenset(),) if name in group else ()


def _pinned_rows(group: Mapping[str, Any] | frozenset[str], name: str,
                 pin: AccountPin) -> tuple[frozenset[str], ...]:
    """The scope set of each org row of *name* whose id AND ``consent_id``
    equal those of *pin* (WS-STU I9b-2). A row with no id never matches, and
    neither does a ``consent_id`` of None."""
    if not isinstance(group, Mapping):
        return ()
    return tuple(frozenset(row.scopes) for row in group.get(name, ())
                 if getattr(row, "id", None) == pin.connection_id
                 and getattr(row, "consent_id", None) is not None
                 and getattr(row, "consent_id", None) == pin.consent_id)


def _scope_reason(scopes: tuple[str, ...] | None,
                  rows: tuple[frozenset[str], ...]) -> str | None:
    """``reconnect`` when NO single row of *rows* holds every scope of the
    need, else None (I9b-1). *rows* holds at least one row."""
    if scopes is None or (scopes and not any(set(scopes) <= row for row in rows)):
        return REASON_RECONNECT
    return None


def _owner_rows(group: Mapping[str, Any] | frozenset[str],
                name: str) -> tuple[frozenset[str], ...]:
    """The scope set of each org row of *name* in *group* that has an id
    (WS-STU I9c). A plain set of names holds no id, so it gives no row."""
    if not isinstance(group, Mapping):
        return ()
    return tuple(frozenset(row.scopes) for row in group.get(name, ())
                 if getattr(row, "id", None))


def need_reason(name: str, whose: str, scopes: tuple[str, ...] | None, met: Met,
                org_approved: Pins | bool = False, *,
                preview_owner: frozenset[str] = frozenset()) -> str | None:
    """Why one connection need is unmet, or None when it is met (WS-STU I9b-1,
    the account by I9b-2).

    ``org_approval``: an ``org`` need of an install that is no approved ORG
    install (private, group, draft, preview), OR an approved one with no
    account approval for the provider, OR one whose approved account is not a
    connected org row now. *org_approved* is :func:`org_approval` of the
    install: False, or the pins of its version. A bool True holds no pin, so
    it never meets an org need. The pin is met only by an org row whose id
    AND ``consent_id`` equal those of the approval, so a second org row, a
    connect of another account and a reconnect of the same account each ask
    again. The test comes FIRST and for every such need, whatever the rows
    hold, so a caller who is no admin learns nothing of the org account (not
    that a row exists, not its scopes). Then, for a ``member`` need,
    ``missing``: no connected row of the viewer. ``reconnect``: a row exists
    (for an org need, the approved row), and NO single row holds every scope
    of the need (a subset test, case-sensitive, exact strings). A need with
    no scopes is met by any row, a need WITH scopes is never met by a row
    whose scopes are empty, and a ``scopes`` of a wrong shape (None) is never
    met.

    WS-STU I9c, the one exception (owner decision of 2026-12-06): an ``org``
    need whose *name* is in *preview_owner*, starts with ``mcp:``, and whose
    *org_approved* is False counts each connected org row of *name* that has
    an id. No such row gives ``missing``. Else the scope test decides.
    :func:`preview_owner_names` is the one builder of *preview_owner*, for
    the owner's preview of the owner's own draft only. The ``member`` branch
    never reads it. Pure."""
    if whose != "member":
        if (name in preview_owner and name.startswith("mcp:")
                and org_approved is False):
            owner_rows = _owner_rows(met.org, name)
            if not owner_rows:
                return REASON_MISSING
            return _scope_reason(scopes, owner_rows)
        pin = org_approved.get(name) if isinstance(org_approved, Mapping) else None
        if pin is None:
            return REASON_ORG_APPROVAL
        rows = _pinned_rows(met.org, name, pin)
        if not rows:
            return REASON_ORG_APPROVAL
        return _scope_reason(scopes, rows)
    rows = _rows_of(met.member, name)
    if not rows:
        return REASON_MISSING
    return _scope_reason(scopes, rows)


def first_unmet_need(manifest: Any, met: Met, org_approved: Pins | bool = False, *,
                     preview_owner: frozenset[str] = frozenset(),
                     ) -> tuple[str | None, str | None, str] | None:
    """The first connection need of *manifest* that is not met, as
    ``(provider, as, reason)``, or None when each is met (WS-STU I9b-1).

    THE one rule of a connection need, :func:`need_reason` for each item. A
    ``member`` need is met only by a member row of the viewer, never by an org
    row. An ``org`` need is met only by the org row that *org_approved* pins
    (:func:`org_approval`, I9b-2). A ``connections`` value of a wrong shape
    gives ``(None, None, "missing")``: it fails closed with no name.
    *preview_owner* goes to :func:`need_reason` (WS-STU I9c). Pure."""
    items = manifest.get("connections", []) if isinstance(manifest, Mapping) else []
    if not isinstance(items, list):
        return None, None, REASON_MISSING
    for raw in items:
        item = connection_item(raw)
        if item is None:
            return None, None, REASON_MISSING
        name, whose = item
        reason = need_reason(name, whose, connection_scopes(raw), met, org_approved,
                             preview_owner=preview_owner)
        if reason is not None:
            return name, whose, reason
    return None


def first_unmet_connection(manifest: Any, met: Met, org_approved: Pins | bool = False, *,
                           preview_owner: frozenset[str] = frozenset(),
                           ) -> tuple[str | None, str | None] | None:
    """:func:`first_unmet_need` without the reason: ``(provider, as)``, or None
    (WS-STU I9a). Kept for the callers that need no reason."""
    found = first_unmet_need(manifest, met, org_approved, preview_owner=preview_owner)
    return None if found is None else (found[0], found[1])


def preview_owner_names(org: str | None, manifest: Any, may_use: Any) -> frozenset[str]:
    """The ``preview_owner`` argument of :func:`need_reason` (WS-STU I9c): each
    ``mcp:<server>`` need of *manifest* with ``as`` = ``org`` whose grant
    ``integrations:use:mcp-<server>`` *may_use* allows
    (``mcp_tools.member_may_use``, the one grant seam).

    It is empty while ``STUDIO_LIVE_PREVIEW_ORGS`` does not hold *org*
    (``studio_flags.live_preview_on``), and when *may_use* is not callable.
    *org* is the org of the session, never request input (R5). *may_use* is
    the ``has_permission`` of the session member. Two modules call it, each
    for the owner's own draft only: the preview in
    ``routes/studio/invoke.py`` (I9c-1), and the connections read and ask in
    ``routes/studio/connections.py`` (I9c-2). Fence:
    ``tests/unit/test_studio_preview_owner.py``."""
    if not callable(may_use) or not live_preview_on(org):
        return frozenset()
    items = manifest.get("connections", []) if isinstance(manifest, Mapping) else []
    if not isinstance(items, list):
        return frozenset()
    from gateway.connections import mcp_tools

    out: set[str] = set()
    for raw in items:
        item = connection_item(raw)
        if item is None:
            continue
        name, whose = item
        if whose == "org" and name.startswith("mcp:") and mcp_tools.member_may_use(
                may_use, name[len("mcp:"):]):
            out.add(name)
    return frozenset(out)


def connections_met(manifest: Any, met: Met, org_approved: Pins | bool = False) -> bool:
    """True when each connection that *manifest* names is met (WS-STU I1a,
    I9a): :func:`first_unmet_connection` finds none. :func:`needs_met` and the
    action door (``routes/studio/invoke.py``) both call it. *met* is the answer
    of :func:`met_connections` for the viewer."""
    return first_unmet_connection(manifest, met, org_approved) is None


def needs_met(manifest: Any, can_use: CanUse, packages: frozenset[str] | set[str],
              met: Met | None = None, org_approved: Pins | bool = False) -> bool:
    """True when each need of *manifest* is met (§5.2 step 4).

    A manifest that is not an object, a ``needs`` that is not a list, and a
    need of any other shape are unmet. A need is an object with one key,
    ``feature`` or ``package``, and a text value that is not empty. The
    ``extends`` of the manifest adds one package need (:func:`host_met`).
    WS-STU I1a: when *met* is a set, each name of ``connections`` adds one
    connection need, and *met* holds the connections of the viewer
    (:func:`connections_met`). *org_approved* is :func:`org_approval` of the
    install (I9a, I9b-2). None, the default, is the gate off:
    ``connections`` then makes no need, as before I1a.
    """
    if not isinstance(manifest, Mapping):
        return False
    if not host_met(manifest, packages):
        return False
    if met is not None and not connections_met(manifest, met, org_approved):
        return False
    needs = manifest.get("needs", [])
    if not isinstance(needs, list):
        return False
    for need in needs:
        if not isinstance(need, Mapping) or len(need) != 1:
            return False
        [(kind, value)] = need.items()
        if kind not in NEED_KINDS or not isinstance(value, str) or not value:
            return False
        if kind == "feature" and not can_use(value):
            return False
        if kind == "package" and value not in packages:
            return False
    return True


def feature_ok(feature: Any, can_use: CanUse) -> bool:
    """True when the viewer may see an entry of *feature* (§5.2 step 3).

    No feature means open. A feature that is not text, or is empty, fails
    closed.
    """
    if feature is None:
        return True
    if not isinstance(feature, str) or not feature:
        return False
    return can_use(feature)


def system_package_ids(
    system: Mapping[str, Sequence[SystemContribution]], can_use: CanUse,
) -> frozenset[str]:
    """The id of each system package that the viewer can use (§8.2).

    A system package counts only when at least one of its entries passes
    :func:`feature_ok`, the gate that hides its entries. So a package whose
    entries the viewer cannot see is not present. A package whose entries
    name no feature is present for each viewer.
    """
    return frozenset(c.package for entries in system.values() for c in entries
                     if feature_ok(c.feature, can_use))


def resolve(
    system: Mapping[str, Sequence[SystemContribution]],
    installs: Iterable[InstallRow],
    claims: Iterable[ClaimRow],
    can_use: CanUse,
    met: Met | None = None,
    viewer: str | None = None,
    pins: Mapping[str, Pins] | None = None,
) -> dict[str, list[dict[str, Any]]]:
    """The entries of each point for one viewer, in order (§5.2 steps 1 to 4).

    *installs* are the installs that the viewer sees. *claims* are their
    claims. *can_use* is ``user.can_use_feature`` of the viewer. *met* holds
    the connections of the viewer (WS-STU I1a, :func:`met_connections`), or
    None while the gate is off for the org (:func:`needs_met`). *pins* holds
    the approved org accounts of each install, by install id (WS-STU I9b-2,
    :func:`read_install_pins`). An install with no entry has no approved
    account, so each of its org needs is unmet.
    """
    kept = widest_per_app(installs)
    by_id = {i.id: i for i in kept}
    packages = system_package_ids(system, can_use) | {
        mid for i in kept if (mid := manifest_id(i.manifest)) is not None}
    setup = {i.id: not needs_met(i.manifest, can_use, packages, met,
                                 False if owns(i, viewer) else org_approval(
                                     i.scope_kind, i.review_status, (pins or {}).get(i.id)))
             for i in kept}

    out: dict[str, list[dict[str, Any]]] = {}
    held: set[tuple[str, str]] = set()
    for point, entries in system.items():
        for c in entries:
            held.add((c.point, c.key))
            if feature_ok(c.feature, can_use):
                out.setdefault(point, []).append({
                    "key": c.key, "source": "system", "install_id": None,
                    "needs_setup": False, "feature": c.feature, "package": c.package})

    winners: dict[tuple[str, str], tuple[ClaimRow, InstallRow]] = {}
    many: list[tuple[ClaimRow, InstallRow]] = []
    for c in claims:
        inst = by_id.get(c.install_id)
        if inst is None or not isinstance(c.payload, Mapping):
            continue
        if c.point in MANY_CLAIMS:
            many.append((c, inst))
            continue
        if (c.point, c.key) in held:
            continue
        cur = winners.get((c.point, c.key))
        if cur is None or order_key(inst) < order_key(cur[1]):
            winners[(c.point, c.key)] = (c, inst)

    chosen = [(c, i) for c, i in (*winners.values(), *many)
              if feature_ok(c.payload.get("feature"), can_use)]
    chosen.sort(key=lambda ci: (ci[0].position, ci[0].key, order_key(ci[1])))
    for c, inst in chosen:
        host = host_of(inst.manifest)
        # ``extends`` is reserved. Only the manifest of the install sets it.
        payload = {k: v for k, v in c.payload.items() if k != "extends"}
        out.setdefault(c.point, []).append({
            **payload, "key": c.key, "source": inst.scope_kind,
            "install_id": inst.id, "needs_setup": setup[inst.id],
            **({"extends": host} if host else {})})
    return out


def version_of(contributions: Mapping[str, Any]) -> str:
    """The first 16 hex digits of the SHA-256 of the canonical JSON."""
    canonical = json.dumps(contributions, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:VERSION_HEX]


def manifest_body(contributions: Mapping[str, Any]) -> dict[str, Any]:
    """The answer of ``GET /shell/manifest``: the version and the entries."""
    return {"version": version_of(contributions), "contributions": dict(contributions)}


def install_feature_slugs(resolved: Mapping[str, Any]) -> list[str]:
    """The ``payload.feature`` slugs of the install claims in *resolved*
    (WS-PKG PKG-7, ``package_host.md`` §10).

    *resolved* is the answer of :func:`resolve_for`. ``/auth/me`` adds these
    slugs to the system slugs, and the access set of the member then puts
    each slug in ``features`` or in ``features_denied``. So this list grants
    nothing.

    Each slug shows once, in the order of the points and their entries. A
    system entry adds nothing, because its feature is a system slug. A slug
    that is not text is dropped. A slug is also dropped when
    ``feature:<slug>`` fails ``validate_permission``, when the check changes
    it (upper case or a space), or when it is a wildcard or holds a colon.
    So a claim cannot widen the vocabulary of permissions.
    """
    from acb_auth.permissions import (
        InvalidPermission,
        feature_permission,
        validate_permission,
    )

    out: list[str] = []
    points = resolved.get("contributions") if isinstance(resolved, Mapping) else None
    if not isinstance(points, Mapping):
        return out
    for entries in points.values():
        if not isinstance(entries, list):
            continue
        for entry in entries:
            if not isinstance(entry, Mapping) or entry.get("source") == "system":
                continue
            slug = entry.get("feature")
            if not isinstance(slug, str) or not slug or slug in out:
                continue
            if "*" in slug or ":" in slug:
                continue
            perm = feature_permission(slug)
            try:
                if validate_permission(perm) != perm:
                    continue
            except InvalidPermission:
                continue
            out.append(slug)
    return out


def etag_matches(if_none_match: str | None, version: str) -> bool:
    """True when the ``If-None-Match`` header names *version*, or is ``*``.

    A weak tag (``W/"..."``) matches too, as RFC 9110 §13.1.2 says for this
    header.
    """
    if not if_none_match:
        return False
    want = f'"{version}"'
    for part in if_none_match.split(","):
        tag = part.strip()
        if tag == "*":
            return True
        if tag.startswith("W/"):
            tag = tag[2:]
        if tag == want:
            return True
    return False


# ── The SQL part ────────────────────────────────────────────────────────────

#: The scope rule of an install that reaches the viewer, in any state (§5.2
#: step 2): an org install, a group install of a group of the viewer, the
#: viewer's own private install, or a private install shared with the viewer.
#: It binds ``:viewer`` and ``:groups``. :data:`INSTALLS_SQL` ends with it,
#: and the run read of a stored tool (``studio/packages_store``, SBX-6b) asks
#: it for the state of an install that does not show. So one rule decides
#: who an install reaches.
INSTALL_REACH_SQL = (
    "(package_install.scope_kind = 'org'"
    " OR (package_install.scope_kind = 'group'"
    " AND package_install.scope_subject = ANY(CAST(:groups AS text[])))"
    " OR (package_install.scope_kind = 'private'"
    " AND (package_install.scope_subject = :viewer"
    " OR EXISTS (SELECT 1 FROM app_grants AS g"
    f" WHERE {SHARE_ROW} AND lower(g.subject) = :viewer))))"
)

#: The joins and the filters of an install that shows (§5.2 step 2), with no
#: viewer: an ``active`` install of the bound org that has not ended, of a
#: Studio package that is not archived and not paused. :data:`ORG_INSTALLS_SQL`
#: (and so :data:`INSTALLS_SQL`) and :data:`NAMED_IN_ORG_SQL` all start from
#: it, so one text decides which install is live (WS-STU I10a-1).
INSTALL_LIVE_FROM_SQL = (
    " FROM package_install"
    " JOIN apps AS a ON a.organization_id = package_install.organization_id"
    " AND a.id = package_install.app_id"
    " LEFT JOIN app_versions AS v ON v.organization_id = package_install.organization_id"
    " AND v.app_id = package_install.app_id AND v.version = package_install.version"
    f" WHERE package_install.organization_id = {_BOUND_ORG}"
    " AND package_install.state = 'active'"
    " AND (package_install.ends_at IS NULL OR package_install.ends_at > now())"
    " AND a.format = 'manifest' AND a.status <> 'archived' AND a.paused_at IS NULL"
)

#: Each active install of the bound org, with no rule of who it reaches
#: (WS-54 IN-10a). :data:`INSTALLS_SQL` is this text with the reach rule, so the
#: two never differ in what an active install is. Only the "used by" read of a
#: connection (``connections/used_by.py``) runs it alone, and it shows the name
#: of an app only when :func:`visible_installs` of the caller holds it.
ORG_INSTALLS_SQL = (
    "SELECT CAST(package_install.id AS text), CAST(package_install.app_id AS text),"
    " package_install.scope_kind, package_install.scope_subject,"
    " package_install.created_at,"
    " CASE WHEN package_install.version IS NULL THEN a.manifest ELSE v.manifest END,"
    " package_install.version, v.review_status, lower(a.owner_email),"
    " package_install.role_map"
    + INSTALL_LIVE_FROM_SQL
)

#: The installs that the viewer sees (§5.2 step 2). ``package_install`` has
#: no alias, because :data:`SHARE_ROW` names it so. The resolve adds the
#: viewer to the share rule, and keeps no copy of it.
INSTALLS_SQL = (
    ORG_INSTALLS_SQL
    + " AND (package_install.version IS NOT NULL"
    " OR package_install.scope_subject = :viewer)"
    " AND " + INSTALL_REACH_SQL
)

#: WS-STU I10a-2b. The one filter of a live ORG install: org scope, and a
#: published version. A draft (``version`` NULL), a private install and a group
#: install never count. :data:`NAMED_IN_ORG_SQL` and :data:`OWNERS_NAMING_SQL`
#: both end with it, after :data:`INSTALL_LIVE_FROM_SQL`, so one text decides
#: which org install is live.
ORG_LIVE_FILTER_SQL = (
    " AND package_install.scope_kind = 'org'"
    " AND package_install.version IS NOT NULL"
)

#: WS-STU I10a-1. The manifest of each live ORG install of the bound org: an
#: install that shows (:data:`INSTALL_LIVE_FROM_SQL`), at org scope, of a
#: published version. A draft (``version`` NULL) never counts, and the
#: manifest is the one of the version that the install pins.
NAMED_IN_ORG_SQL = "SELECT v.manifest" + INSTALL_LIVE_FROM_SQL + ORG_LIVE_FILTER_SQL

#: WS-STU I10a-2b. The manifest of each live ORG install of the bound org, with
#: the owner of its app in lower case. It is :data:`NAMED_IN_ORG_SQL` with one
#: more column, and never a copy of the rule.
OWNERS_NAMING_SQL = (
    "SELECT v.manifest, lower(a.owner_email)" + INSTALL_LIVE_FROM_SQL + ORG_LIVE_FILTER_SQL
)

#: WS-STU CONN-2. :data:`ORG_INSTALLS_SQL` for a live ORG install whose version
#: names a connection. Most installs name none, so their manifests never leave
#: the database.
ORG_NEEDS_SQL = (
    ORG_INSTALLS_SQL + ORG_LIVE_FILTER_SQL
    + " AND jsonb_typeof(v.manifest->'connections') = 'array'"
    " AND v.manifest->'connections' <> CAST('[]' AS jsonb)"
)

#: WS-STU B6b. The one install of the id ``:install`` that the viewer sees.
#: It is :data:`INSTALLS_SQL` with one more filter, and never a copy of the
#: rule, so one rule decides who sees an install. :data:`INSTALL_REACH_SQL`
#: is in parentheses, so the added ``AND`` binds the whole rule.
INSTALL_SEEN_SQL = INSTALLS_SQL + " AND package_install.id = CAST(:install AS uuid)"

#: The bound org of the session, as the text of its uuid, or NULL (WS-STU I1a).
BOUND_ORG_SQL = f"SELECT CAST({_BOUND_ORG} AS text)"

#: The claims of the installs that the resolve keeps.
CLAIMS_SQL = (
    "SELECT CAST(install_id AS text), point, key, payload, position"
    " FROM package_contribution"
    f" WHERE organization_id = {_BOUND_ORG}"
    " AND install_id = ANY(CAST(:ids AS uuid[]))"
)


@cache
def system_contributions() -> dict[str, tuple[SystemContribution, ...]]:
    """The entries of the system packages. The files are fixed at release."""
    return load_contributes()


def member_roles(raw: Any, viewer: str, groups: Iterable[str]) -> frozenset[str]:
    """SHARE-1a. The roles that the stored role map *raw* gives *viewer*: each
    role that names the address, a ``group:<slug>`` subject of *groups*, or
    ``org``. The caller sees the install already, so ``org`` holds it.

    Pure. *groups* are the groups that the read of the installs used, so this
    runs no second group query. *raw* is ``{role: [subject, ...]}`` as
    ``store.set_role_map`` wrote it. A map or a list of another shape gives no
    role (fail closed). ``InstalledApp.roles`` keeps only the names that the
    installed version knows."""
    if isinstance(raw, str | bytes):
        try:
            raw = json.loads(raw)
        except ValueError:
            return frozenset()
    if not isinstance(raw, Mapping) or "@" not in viewer:
        return frozenset()
    mine = {viewer, "org", *groups}
    return frozenset(str(role) for role, subjects in raw.items()
                     if isinstance(subjects, list)
                     and any(isinstance(s, str) and s in mine for s in subjects))


def _install_row(r: Any, viewer: str = "", groups: Iterable[str] = ()) -> InstallRow:
    """One row of :data:`INSTALLS_SQL` as an :class:`InstallRow`. SHARE-1a: the
    role map ends here, as the roles of *viewer*."""
    return InstallRow(id=str(r[0]), app_id=str(r[1]), scope_kind=str(r[2]),
                      scope_subject=str(r[3]), created_at=r[4], manifest=r[5],
                      version=None if r[6] is None else int(r[6]),
                      review_status=None if r[7] is None else str(r[7]),
                      owner_email=None if r[8] is None else str(r[8]),
                      roles=member_roles(r[9], viewer, groups) if len(r) > 9 else frozenset())


async def org_installs(db: Any) -> list[InstallRow]:
    """Each active install of the bound org, with no reach rule (IN-10a).
    No caller may show one of these to a member who does not see it."""
    return [_install_row(r) for r in (await db.execute(text(ORG_INSTALLS_SQL))).all()]


async def org_installs_with_needs(db: Any) -> list[InstallRow]:
    """Each live ORG install of the bound org whose version names a connection
    (WS-STU CONN-2). It is :func:`org_installs` with two filters more. Only an
    approver reads it (``studio/account_queue.py``)."""
    return [_install_row(r) for r in (await db.execute(text(ORG_NEEDS_SQL))).all()]


async def read_installs(db: Any, viewer: str, groups: Sequence[str]) -> list[InstallRow]:
    """The installs that *viewer* sees, in the bound org (step 2)."""
    rows = (await db.execute(text(INSTALLS_SQL), {
        "viewer": viewer, "groups": list(groups)})).all()
    return [_install_row(r, viewer, groups) for r in rows]


#: WS-STU D13c. The live version of one Studio package of the bound org: its
#: number, the time of its publish and its manifest. Each table names the
#: bound org. It reads no owner, because a viewer of an install asks it too.
LIVE_SQL = (
    "SELECT v.version, v.published_at, v.manifest FROM apps AS a"
    " JOIN app_versions AS v ON v.organization_id = a.organization_id"
    " AND v.app_id = a.id AND v.version = a.live_version"
    f" WHERE a.organization_id = {_BOUND_ORG} AND a.id = CAST(:app AS uuid)"
    " AND a.format = 'manifest'"
)


@dataclass(frozen=True)
class LiveVersion:
    """The live version of a package (WS-STU D13c): the number, the time of
    its publish, and its manifest as stored (any JSON value)."""

    version: int
    published_at: datetime
    manifest: Any


async def live_version(db: Any, *, app_id: str) -> LiveVersion | None:
    """The live version of the Studio package *app_id* of the bound org, or
    None (no such package, or none published). The render of D13c builds a
    PDF from this version only, and the serve route gives such a file to a
    viewer only at this version (``routes/studio/files.py``)."""
    row = (await db.execute(text(LIVE_SQL), {"app": app_id})).first()
    if row is None or row[0] is None or row[1] is None:
        return None
    return LiveVersion(version=int(row[0]), published_at=row[1], manifest=row[2])


async def read_claims(db: Any, install_ids: Sequence[str]) -> list[ClaimRow]:
    """The claims of *install_ids*, in the bound org."""
    if not install_ids:
        return []
    rows = (await db.execute(text(CLAIMS_SQL), {"ids": list(install_ids)})).all()
    return [ClaimRow(install_id=str(r[0]), point=str(r[1]), key=str(r[2]),
                     payload=r[3], position=int(r[4])) for r in rows]


async def visible_installs(db: Any, *, viewer: str) -> list[InstallRow]:
    """The one install of each app that *viewer* sees (step 2 and the rule of
    one app). :func:`resolve_for` and the viewer read of ``viewer.py`` (WS-STU
    J2a) both call it, so one rule decides which installs a member sees.

    *db* is a session that the caller opened with ``tenant_session()``.
    *viewer* is the address of the session member, never request input.
    """
    # A lazy import: the CRM package is large, and the gateway loads it first.
    from gateway.routes.crm.access import my_groups

    member = (viewer or "").strip().lower()
    groups = sorted(await my_groups(db, member)) if member else []
    return widest_per_app(await read_installs(db, member, groups))


async def reaching_installs(db: Any, *, viewer: str) -> tuple[list[InstallRow], list[str]]:
    """Each install that *viewer* sees, with no pick of one install for each
    app, and the ``group:<slug>`` subjects of the viewer (SBX-6b).

    The run read of a stored tool (``studio/packages_store.runnable_tool_files``)
    needs both: the viewer's own private install (the repair pin) can hide
    behind a wider install in :func:`widest_per_app`, and the groups bind
    :data:`INSTALL_REACH_SQL` again for the state of an install that does not
    show. The rule of who sees an install is :data:`INSTALLS_SQL` with the
    groups of ``routes/crm/access.my_groups``, as :func:`visible_installs`
    reads it. *db* is a session that the caller opened with
    ``tenant_session(org)``. *viewer* is the member of the run binding, never
    request input. A viewer that is not an address reads nothing."""
    from gateway.routes.crm.access import my_groups

    member = (viewer or "").strip().lower()
    if "@" not in member:
        return [], []
    groups = sorted(await my_groups(db, member))
    return await read_installs(db, member, groups), groups


async def install_seen_by(db: Any, *, viewer: str, install_id: str) -> InstallRow | None:
    """The install *install_id* when *viewer* sees it now, else None (WS-STU
    B6a, ``ai_studio.md`` B6a).

    The member of a run with no viewer reads through ONE install: the install
    of the run. So this read keeps the install of that id, and never the
    widest install of the app (:func:`widest_per_app`). The rule of who sees
    an install is :data:`INSTALLS_SQL` with the groups of
    ``routes/crm/access.my_groups``, as :func:`visible_installs` reads it. So
    a paused, an archived or an expired install, a paused or an archived app,
    and a group that the member left each give None. The row holds the
    manifest of the version that the install pins.

    *db* is a session that the caller opened with ``tenant_session(org)``.
    *viewer* is the member that ``package_install.run_as`` names, never
    request input. A viewer that is not an address reads nothing.

    B6b: ONE statement reads the install of the id
    (:data:`INSTALL_SEEN_SQL`), so a member who sees many installs reads
    one row. An id that is not a UUID gives None before the first statement,
    so it never reaches the CAST.
    """
    from gateway.routes.crm.access import my_groups

    member = (viewer or "").strip().lower()
    if "@" not in member:
        return None
    try:
        install = str(uuid.UUID(str(install_id)))
    except (ValueError, TypeError, AttributeError):
        return None
    groups = sorted(await my_groups(db, member))
    row = (await db.execute(text(INSTALL_SEEN_SQL), {
        "viewer": member, "groups": groups, "install": install})).first()
    return None if row is None else _install_row(row, member, groups)


async def named_in_org(db: Any, provider: str) -> bool:
    """True when a live org install of the bound org names *provider* in the
    ``connections`` of its manifest (WS-STU I10a-1).

    "Live" is the rule of :data:`NAMED_IN_ORG_SQL`: an install that shows, at
    org scope, of a published version. A draft, a private install and a group
    install never count. A manifest whose ``connections`` has a wrong shape
    names nothing (:func:`connection_names`). The break hook of
    ``connections/attention.on_break`` is the caller. *db* is a session that
    the caller opened with ``tenant_session(org)``, and a session with no
    bound tenant reads no row."""
    rows = (await db.execute(text(NAMED_IN_ORG_SQL))).all()
    return any(provider in (connection_names(r[0]) or ()) for r in rows)


async def owners_naming(db: Any, providers: Iterable[str]) -> frozenset[tuple[str, str]]:
    """The ``(provider, owner)`` pairs of *providers*: the owner of the app of
    each live org install of the bound org that names the provider in the
    ``connections`` of its manifest (WS-STU I10a-2b).

    "Live" is the rule of :data:`NAMED_IN_ORG_SQL`, through
    :data:`ORG_LIVE_FILTER_SQL`. The owner is ``lower(a.owner_email)``. An
    owner that is NULL or empty gives no pair. An empty *providers* sends no
    statement. The Needs-you source ``studio_connections`` is the caller,
    through ``connections/attention.break_audience``. *db* is a session that
    the caller opened with ``tenant_session(org)``, and a session with no
    bound tenant reads no row."""
    wanted = frozenset(str(p) for p in providers)
    if not wanted:
        return frozenset()
    out: set[tuple[str, str]] = set()
    for row in (await db.execute(text(OWNERS_NAMING_SQL))).all():
        owner = str(row[1] or "").strip().lower()
        if not owner:
            continue
        for name in (connection_names(row[0]) or ()):
            if name in wanted:
                out.add((name, owner))
    return frozenset(out)


async def met_connections(db: Any, *, viewer: str) -> Met:
    """The connections that *viewer* may use now, in the org that *db* binds
    (WS-STU I1a): THE one read of a connection need.

    It reads the bound org of the session, never an org of the caller, and
    asks ``connections/store.met_providers``, the one reader of the registry.
    So the met set and the installs come from one org. A session with no
    bound org gives an empty :class:`Met`, so each connection need fails closed.
    I9a: the answer keeps the org rows and the viewer's own rows apart.

    *db* is a session that the caller opened with ``tenant_session()``.
    *viewer* is the session member, or the ``run_as`` member of an install,
    never request input. The resolve and the action door call it only for a
    manifest that names a connection, so an app with none costs no read."""
    from gateway.connections import store as connections

    org = (await db.execute(text(BOUND_ORG_SQL))).scalar()
    if not org:
        return Met()
    org_met, member_met = await connections.met_providers(db, str(org), viewer)
    return Met(org=org_met, member=member_met)


async def account_pins(db: Any, *, app_id: str, version: int | None) -> dict[str, AccountPin]:
    """The approved org accounts of ONE version of the bound org, by provider
    (WS-STU I9b-2). It asks ``studio/account_approvals.pins_of``, the one
    reader of the table. A draft (no version) has none."""
    if version is None:
        return {}
    from gateway.studio import account_approvals

    return await account_approvals.pins_of(db, app_id=app_id, version=version)


async def install_org_approval(db: Any, *, scope_kind: str | None, review_status: str | None,
                               app_id: str, version: int | None) -> Pins | bool:
    """:func:`org_approval` of one install, with its pins read only when it is
    an approved ORG install (WS-STU I9b-2). The action door calls it, so the
    door and the resolve read the same rule."""
    if not org_install_approved(scope_kind, review_status):
        return False
    return org_approval(scope_kind, review_status,
                        await account_pins(db, app_id=app_id, version=version))


async def read_install_pins(db: Any, installs: Iterable[InstallRow]) -> dict[str, Pins]:
    """The approved org accounts of each approved ORG install of *installs*
    that names a connection, by install id, in ONE read (WS-STU I9b-2). An
    install of another kind reads nothing."""
    wanted = [i for i in installs if i.version is not None and connection_names(i.manifest)
              and org_install_approved(i.scope_kind, i.review_status)]
    if not wanted:
        return {}
    from gateway.studio import account_approvals

    found = await account_approvals.pins_of_many(
        db, [(i.app_id, int(i.version)) for i in wanted if i.version is not None])
    return {i.id: found.get((i.app_id, int(i.version)), {})
            for i in wanted if i.version is not None}


async def resolve_for(db: Any, *, viewer: str, can_use: CanUse) -> dict[str, Any]:
    """The answer of ``GET /shell/manifest`` for *viewer*.

    *db* is a session that the caller opened with ``tenant_session()``.
    *viewer* is the address of the session member, never request input.
    *can_use* is ``user.can_use_feature`` of that member.

    WS-STU I1a: while ``STUDIO_CONNECTION_GATE_ORGS`` holds the bound tenant,
    it reads the connections of the viewer ONCE, and only when a kept install
    names one. ``/auth/me`` calls this function, so an install with no
    connection costs no statement more. With the org off the list, nothing
    reads the registry and ``connections`` makes no need. WS-STU I9b-2: then
    it reads the approved org accounts of the approved org installs that name
    a connection, in ONE more read (:func:`read_install_pins`).
    """
    kept = await visible_installs(db, viewer=viewer)
    claims = await read_claims(db, [i.id for i in kept])
    met: Met | None = None
    pins: dict[str, Pins] = {}
    if connection_gate_on(current_tenant()):
        met = Met()
        if any(connection_names(i.manifest) for i in kept):
            met = await met_connections(db, viewer=viewer)
            pins = await read_install_pins(db, kept)
    return manifest_body(resolve(system_contributions(), kept, claims, can_use, met, viewer,
                                 pins))
