"""The OAuth vocabulary of outside-agent access — both halves share it (WS-55 EA-2a).

Spec: ``project-docs/specs/external_agent_access.md`` §5.3, §5.5, §8 and §15
EA-2a · decision D97.

**What this module is.** The pure rules that the two halves of the
authorization server must agree on: the scope vocabulary, the fixed addresses,
the PKCE check, the shape of a Client ID Metadata Document URL, the redirect
URI rules and the redirect that carries a code. It does no I/O.

**The two halves.** The public half is the edge unit
(``apps/services/agent_edge``): the metadata documents, ``token`` and
``revoke``. The authenticated half is the gateway route
``gateway/routes/agent_access.py``: validate an authorize request, then approve
it. A rule that only one half kept would let the halves disagree, so each rule
lives here once. ``acb_auth.agent_tokens`` is the store, and this module never
touches it.

**The flag.** :func:`enabled` is the one reader of ``agent_access_enabled``.
While it is false, every EA-2a route answers 404.

**The organization allowlist (EA-10p).** :func:`org_allowed` is the one
reader of ``agent_access_orgs``. Agent access is live for an organization
only when the flag is on AND the list allows it. The default allows none.
Four doors check it (spec §10.6): the consent routes, the store's token
issue, the edge bearer check and the connection read of branch 0.
:func:`change_access_allowed` is the one reader of
``agent_change_access_orgs``, the dark switch of Change access (EA-17c-1,
spec §10.8). :func:`image_upload_allowed` is the one reader of
``mcp_image_upload_orgs``, the dark switch of the images of an agent
(CIV-14b, spec §12.9). :func:`file_upload_allowed` is the one reader of
``mcp_file_upload_orgs``, the dark switch of the files of an agent (FORGE-W6).

**First-party clients (D-EA-11, spec §10.7).** :func:`is_first_party` is
the one reader of ``agent_first_party_client_ids``, and
:func:`first_party_redirect_allowed` is the one redirect rule of the path
with no consent click. The default list is empty, so it trusts no client.

**The MCP surface (EA-3a, EA-6a).** :data:`MCP_ROUTES` is the one allowlist of
gateway routes an outside agent may reach. :data:`MCP_WRITE_ROUTES` names its
write pairs, and :func:`writes_enabled` is the one reader of the writes flag. :func:`actor_via_for` gives the
``mcp:<host>:<slug>`` stamp of a connection (EA-13a). :data:`ACTOR_VIA_PATTERN`
is the one shape of that stamp, and the Projects routes import it from here.
:data:`CLIENT_LABELS` and :func:`client_label` give the name of a stamp.
EA-19b adds the box stamp ``mcp:box:<slug>-<8 hex>`` (spec §10.9), and
:func:`box_tokens_enabled` is the one reader of the box-token flag.
SW-77a adds the box scope :data:`BOX_RUNNER`, its pairs
:data:`BOX_WRITE_ROUTES`, the rules of the heartbeat body, and
:func:`box_health_allowed`, the one reader of ``agent_box_health_orgs``.
SW-108b-1 adds :func:`dispatch_record_allowed`, the one reader of
``agent_dispatch_record_orgs``.

**The app door (MCP-P1a, spec §19).** The app scopes come from
``acb_common.app_manifests`` (:data:`APP_SCOPES`), and :func:`covered_scopes`
is the one cover rule. :func:`door_apps` is the one reader of
``agent_door_apps``. :func:`door_route` gives the door op of a pair from the
manifests, and no hand list holds a door pair (AD-3).

**What a token may do (EA-17c-3, spec §10.8).** :func:`effective_scopes` is
the ONE rule: the token scope intersected with the connection scopes.
:func:`granted_scope` names it for a token answer, and :func:`mint_scope`
gives the scope that ``approve`` mints.

Fences: ``tests/unit/test_agent_oauth_server.py``,
``tests/unit/test_mcp_edge_signing.py`` and
``tests/unit/test_mcp_edge_coverage.py``.
"""
from __future__ import annotations

import base64
import datetime as _dt
import functools
import hashlib
import hmac
import json
import math
import re
import unicodedata
import uuid
from collections.abc import Iterable, Mapping
from types import MappingProxyType
from typing import Any, NamedTuple
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from acb_common import BOX_TOKEN_RE, app_manifests, get_settings
from acb_common import brand as _brand
from acb_common.studio_flags import app_exports_on

# ── Scopes (spec §8) ────────────────────────────────────────────────────────

PROJECTS_READ = "projects:read"
PROJECTS_WRITE = "projects:write"
#: STU-ONE-5 (``ai_studio.md`` §6.5 rule 11, owner answer 0b9c93d6 on task
#: 5277). The scope of the three Studio folder tools of the edge
#: (``studio_pull``, ``studio_check`` and ``studio_push``). No other scope
#: gives it: ``projects:write`` does not imply it, and it implies no read
#: scope, because no ``studio:read`` exists (:func:`covered_scopes`). Branch 0
#: refuses each pair of :data:`STUDIO_ROUTES` without it. Fence:
#: ``tests/unit/test_mcp_edge_studio_folder.py``.
STUDIO_WRITE = "studio:write"
#: STU-MCP S1 (``ai_studio.md`` §6.9). The scope of ``studio_publish``. A
#: member who granted :data:`STUDIO_WRITE` read "You publish them yourself", so
#: that scope never gives this one, and this one never gives it. Branch 0 asks
#: for it on the publish route (:func:`studio_scope_of`). ⚠️ It is not the
#: member permission ``studio:publish``, which gates a share and an approval.
#: The route checks the permissions of the member as it does for the page.
STUDIO_RELEASE = "studio:release"
CONTEXT_READ = "context:read"
OFFLINE_ACCESS = "offline_access"

#: The five fixed scopes of the resource. STU-ONE-5 puts ``studio:write``
#: beside ``projects:write``, and STU-MCP S1 puts ``studio:release`` after it.
FIXED_RESOURCE_SCOPES: tuple[str, ...] = (
    PROJECTS_READ, PROJECTS_WRITE, STUDIO_WRITE, STUDIO_RELEASE, CONTEXT_READ)

#: MCP-P1a (spec §19.6). The scopes of the app door, from the manifests:
#: ``<app>:read`` for each app with a door op, and ``<app>:write`` for each
#: app with a door op of class B or C. Knowledge gives ``knowledge:read`` and
#: ``knowledge:write``.
APP_SCOPES: tuple[str, ...] = app_manifests.app_scopes()

#: Every scope the server knows, in the order a consent screen shows them.
#: The app scopes come after the three fixed scopes (§19.6).
SUPPORTED_SCOPES: tuple[str, ...] = (
    *FIXED_RESOURCE_SCOPES, *APP_SCOPES, OFFLINE_ACCESS)

#: The scopes the resource itself needs. ``offline_access`` is not one: the MCP
#: specification says a resource does not advertise it (spec §8).
RESOURCE_SCOPES: tuple[str, ...] = (*FIXED_RESOURCE_SCOPES, *APP_SCOPES)

#: SW-77a (``agent_coordination.md`` SW-77a, Q18). The scope of a box runner.
#: ⚠️ It is a BOX scope, not a resource scope. It is not in
#: :data:`SUPPORTED_SCOPES`, so :func:`parse_scope` drops it, and
#: ``/authorize``, the consent page and ``/oauth/token`` never grant it.
#: :func:`read_only` drops it too. Only the box mint takes it
#: (:func:`parse_box_scope`), and it stands alone on its token
#: (:data:`BOX_RUNNER_ALONE`). :func:`effective_scopes` counts it only for a
#: token of credential ``box``. It covers the pairs of
#: :data:`BOX_WRITE_ROUTES` and nothing else. Fence:
#: ``tests/unit/test_agent_box_health_r8.py``.
BOX_RUNNER = "box:runner"

#: Every box scope, in the canonical order.
BOX_SCOPES: tuple[str, ...] = (BOX_RUNNER,)

#: SW-77a. The 422 code of a box mint that names :data:`BOX_RUNNER` with
#: another scope. The runner token is a second token with this scope alone.
BOX_RUNNER_ALONE = "box_runner_alone"


def covered_by(scope: str) -> str | None:
    """The cover rule (spec §7.1 step 4, §19.6): ``<x>:write`` covers
    ``<x>:read``. The read scope that *scope* covers, or ``None``. The ONE
    copy of the rule: :func:`covered_scopes` and :func:`scope_holds` call it."""
    head, sep, tail = scope.rpartition(":")
    return f"{head}:read" if sep and head and tail == "write" else None


def covered_scopes(scopes: Iterable[str]) -> set[str]:
    """The resource scopes that *scopes* hold, with each read scope that a
    write scope among them covers. :func:`effective_scopes` calls it on
    each side of the intersection."""
    held = {s for s in scopes if s in RESOURCE_SCOPES}
    held |= {c for s in held if (c := covered_by(s)) in RESOURCE_SCOPES}
    return held


def scope_holds(scopes: Iterable[str], required: str) -> bool:
    """True when *scopes* hold *required*, or a write scope that covers it.

    Branch 0 calls it on the scopes of the connection row (AD-4). It does
    not filter by :data:`RESOURCE_SCOPES`: the consent page already did, when
    the member granted the scopes."""
    held = set(scopes)
    return required in held or any(covered_by(s) == required for s in held)


#: SW-34b (``agent_coordination.md``). The read scopes of the resource:
#: ``projects:read``, ``context:read`` and each ``<app>:read``. A scope that
#: covers another scope (a write scope) is never one.
READ_SCOPES: tuple[str, ...] = tuple(
    s for s in RESOURCE_SCOPES if covered_by(s) is None and s.endswith(":read"))


def read_only(scopes: Iterable[str]) -> frozenset[str]:
    """The read scopes among *scopes* (SW-34b). The ONE narrowing rule of the
    read-only door ``/mcp/readonly``. Call it on scopes that the cover rule
    already expanded, so ``projects:write`` has given ``projects:read``. It
    only removes a scope, so it can never widen a token. STU-ONE-5:
    ``studio:write`` is a write scope, so the read-only door drops it, and
    that door lists no Studio folder tool.

    Fence: ``tests/unit/test_mcp_edge_readonly.py``."""
    return frozenset(s for s in scopes if s in READ_SCOPES)


#: The longest ``scope`` string the server reads.
MAX_SCOPE_CHARS = 1024

#: A scope token per RFC 6749 §3.3: printable ASCII except space, ``"`` and ``\\``.
_SCOPE_TOKEN = re.compile(r"^[\x21\x23-\x5B\x5D-\x7E]+$")


def parse_scope(value: str | None) -> tuple[str, ...]:
    """The supported scopes that *value* names, in the canonical order.

    An unknown scope is dropped, because the server never grants what it does
    not know. A malformed token raises ``ValueError``. ``None`` and an empty
    string give an empty tuple.
    """
    if value is None:
        return ()
    if len(value) > MAX_SCOPE_CHARS:
        raise ValueError("scope is too long")
    tokens = value.split(" ")
    named = set()
    for token in tokens:
        if token == "":
            continue
        if not _SCOPE_TOKEN.fullmatch(token):
            raise ValueError("scope holds a bad token")
        named.add(token)
    return tuple(s for s in SUPPORTED_SCOPES if s in named)


def scope_string(scopes: Iterable[str]) -> str:
    """The space-separated form of *scopes*, in the canonical order."""
    wanted = set(scopes)
    return " ".join(s for s in SUPPORTED_SCOPES if s in wanted)


def box_scopes_in(value: str | Iterable[str] | None) -> tuple[str, ...]:
    """The box scopes that *value* names, in the canonical order (SW-77a).

    *value* is a space-separated scope string or a list of scopes. Any other
    word is ignored, so the answer is a subset of :data:`BOX_SCOPES`.
    """
    if value is None:
        return ()
    words = value.split(" ") if isinstance(value, str) else [str(v) for v in value]
    named = set(words)
    return tuple(s for s in BOX_SCOPES if s in named)


def parse_box_scope(value: str | None) -> tuple[str, ...]:
    """:func:`parse_scope` of a box mint, then each box scope that *value*
    names (SW-77a). Only the box mint calls it. A malformed token still
    raises ``ValueError``."""
    return (*parse_scope(value), *box_scopes_in(value))


def box_scope_string(scopes: Iterable[str]) -> str:
    """:func:`scope_string`, then each box scope of *scopes* (SW-77a). The
    mint and the rotation of a box token write their token scope with it."""
    held = list(scopes)
    return " ".join(w for w in (scope_string(held), *box_scopes_in(held)) if w)


# ── What a token may do (EA-17c-3, D-EA-13 rule 2, spec §7.1 step 4) ────────
#
# ⚠️ A token minted at ``approve`` carries every resource scope that the agent
# ASKED for, and the connection row holds what the member GRANTED. So the
# token scope alone can be wider than the grant. Every reader of
# ``agent_token.scope`` takes it through :func:`effective_scopes` or
# :func:`granted_scope`, which intersect it with the connection scopes. A
# reader that took the token scope alone would give an agent a scope that the
# member cleared. Fence: ``tests/unit/test_agent_change_access.py``
# (``TestTheMintAtTheRequestedScopes``).


def _token_scopes(token_scope: str | None) -> set[str]:
    """The supported scopes that *token_scope* names. A malformed one names
    none, so it fails closed."""
    try:
        return set(parse_scope(token_scope))
    except ValueError:
        return set()


def effective_scopes(
    token_scope: str | None, connection_scopes: Iterable[str], *,
    credential: str | None = None,
) -> frozenset[str]:
    """The resource scopes that a token may use NOW. The ONE rule.

    The token scope intersected with the scopes of the connection row, each
    side with the cover rule (:func:`covered_scopes`), so a
    ``projects:write`` token on a ``projects:read`` connection may read. A
    malformed token scope gives no scope. ``offline_access`` is never in the
    answer. The edge bearer check calls it on each call, and
    :func:`granted_scope` and ``agent_tokens.ceiling_of`` build on it.

    SW-77a (Q18): a box scope (:data:`BOX_SCOPES`) counts only when
    *credential* is :data:`BOX_CREDENTIAL` and the token AND the connection
    both name it. Then it stands alone: the answer holds the box scopes and
    no resource scope. A token of any other credential never holds one,
    whatever its rows say. ``granted_scope`` and ``ceiling_of`` pass no
    credential, so a box scope never reaches a token answer or a ceiling.
    """
    held = list(connection_scopes)
    if credential == BOX_CREDENTIAL and _well_formed(token_scope):
        boxed = set(box_scopes_in(token_scope)) & set(box_scopes_in(held))
        if boxed:
            return frozenset(boxed)
    return frozenset(covered_scopes(_token_scopes(token_scope)) & covered_scopes(held))


def _well_formed(token_scope: str | None) -> bool:
    """True when :func:`parse_scope` reads *token_scope* with no error."""
    try:
        parse_scope(token_scope)
    except ValueError:
        return False
    return True


def granted_scope(token_scope: str | None, connection_scopes: Iterable[str]) -> str:
    """The scope string that a token may use now, as an issue names it.

    RFC 6749 §5.1: the token answer names the scope of the token. The
    answer holds each scope of the connection that is effective, then each
    effective scope of the token that those do not cover, and
    ``offline_access`` only when the token AND the connection hold it. So
    the cover of the answer equals :func:`effective_scopes`, and the answer
    never names a scope that the member cleared. A token whose scope equals
    the connection scopes gives that scope string.

    The token endpoint names this string in its answer and in the scope check
    of a refresh. The store gives a refresh token only when it holds
    ``offline_access``.
    """
    live = effective_scopes(token_scope, connection_scopes)
    token = _token_scopes(token_scope)
    connection = set(connection_scopes)
    named = {s for s in connection if s in live}
    named |= {s for s in token if s in live and not scope_holds(named, s)}
    if OFFLINE_ACCESS in token and OFFLINE_ACCESS in connection:
        named.add(OFFLINE_ACCESS)
    return scope_string(named)


def mint_scope(requested: Iterable[str], granted: Iterable[str]) -> str:
    """The scope of the code that ``approve`` mints (EA-17c-3).

    Every resource scope that the agent asked for, so the connection scopes
    alone narrow the token. Then a scope that the member cleared at the
    connect can turn on with Change access and no reconnect (D-EA-13 rule
    2). ``offline_access`` is the member's choice: it is in the answer only
    when *granted* holds it, so a cleared ``offline_access`` never gives a
    refresh token. A scope outside *requested* is never in the answer.
    """
    kept = {s for s in requested if s in RESOURCE_SCOPES}
    if OFFLINE_ACCESS in set(granted):
        kept.add(OFFLINE_ACCESS)
    return scope_string(kept)


# ── The flag and the fixed addresses (spec §5.5) ────────────────────────────


def enabled() -> bool:
    """True when ``agent_access_enabled`` is on. The ONE reader of the flag."""
    return bool(get_settings().agent_access_enabled)


def writes_enabled() -> bool:
    """True when ``agent_access_writes_enabled`` is on (EA-6a, EA3-29).

    The ONE reader of the writes flag, for both units. The edge leaves the
    write tools out of ``tools/list`` and refuses a call of one while it is
    false. Branch 0 refuses every signed write with
    :data:`WRITES_DISABLED_CODE`. It does not read :func:`enabled`: a write
    needs both.
    """
    return bool(get_settings().agent_access_writes_enabled)


def runs_enabled() -> bool:
    """True when ``agent_runs_enabled`` is on (EA-12a and EA-12b, spec §12.1).

    The ONE reader of the agent-runs flag, for both units. The gateway
    answers 404 on each agent-runs route while it is false. The edge leaves
    the six agent-run tools out of ``tools/list`` and makes no request for
    ``agent_runs`` in ``get_task``. So both units need the same value.
    """
    return bool(get_settings().agent_runs_enabled)


#: Task 1045a (``agent_coordination.md`` §3.2). What a ``waiting`` line of an
#: agent run may wait on. ONE copy for both units: the gateway checks the
#: input against it, and the edge offers it as the enum of the tool. The CHECK
#: ``pm_agent_runs_waiting_on`` of the migration lists the same five. It lives
#: here because the edge's ``tools.py`` may not hold the word as a literal
#: (rule 15 of the edge's AGENTS.md).
#: The wait is on work that is not the agent's own (owner, 2026-11-07). While
#: the agent's own sub-agents work, the run is working, so no value names
#: them. ``agent`` is another (external) agent.
RUN_WAITING_ON: tuple[str, ...] = ("ci", "review", "deploy", "member", "agent")
#: The longest wait, in minutes (D140.8). A shorter lease lowers it.
RUN_WAITING_MAX_MIN = 120
#: SW-117 (``agent_coordination.md`` §3.12.12). The kinds of holder that a
#: wait may name: another run, an open job of the same run, a member, and an
#: open question on the task. ONE copy for both units, as
#: :data:`RUN_WAITING_ON`. The CHECK of the migration ``agent_run_wait_ref``
#: lists the same four. A holder grants nothing: it is display data.
RUN_WAITING_REF_KINDS: tuple[str, ...] = ("run", "job", "member", "question")
#: SW-117. The longest target of a holder, in characters, as the CHECK holds.
RUN_WAITING_REF_TARGET_MAX = 254
#: SW-117. The code of the 422 of a holder that the gateway refuses. The edge
#: maps it to one fixed text.
RUN_WAITING_REF_REFUSED = "waiting_ref_refused"
#: SW-118 (``agent_coordination.md`` §3.12.12). The kinds of taker that a
#: handoff note may name in ``handoff.to``: another task run, a session label
#: of the same member (a lane), and a member. ONE copy for both units. A
#: taker grants nothing: it is display data.
RUN_HANDOFF_TO_KINDS: tuple[str, ...] = ("run", "lane", "member")
#: SW-118. The code of the 422 of a taker that the gateway refuses. The detail
#: names the kind too, and the edge maps each kind to one fixed text.
RUN_HANDOFF_TO_REFUSED = "handoff_to_refused"
#: AP-16 (``waiting_on_me.md`` §4.5, D239). The longest address in ``for`` of
#: ``ask_on_task``: the person that the question is for.
RUN_ASK_FOR_MAX = 254
#: AP-16. The code of the 422 of a ``for`` that the gateway refuses. The edge
#: maps it to one fixed text, and no text echoes the input.
RUN_ASK_FOR_REFUSED = "ask_for_refused"
#: SW-121f (task 5042). The code of the 422 of an ``also_for`` that the gateway
#: refuses: a second named person who fails a test of ``for``, the run's
#: member, or the person in ``for``. The edge maps it to one fixed text.
RUN_ALSO_FOR_REFUSED = "also_for_refused"
#: WS-MCP SW-108b-1 (``agent_coordination.md`` §3.12.10, "The dispatch
#: record"). The codes of the two coded refusals of
#: ``POST /projects/agent-runs/{run_id}/dispatches``. The 403 is a run that
#: is not the caller's own: another member, client, connection or session.
#: The 409 is an own run that ended. ONE copy for both units, and the edge
#: maps each code to one fixed text.
RUN_DISPATCH_NOT_OWN = "dispatch_run_not_own"
RUN_DISPATCH_NOT_OPEN = "dispatch_run_not_open"


def answer_change_enabled() -> bool:
    """True when ``agent_answer_change_enabled`` is on (SW-43).

    The ONE reader of the flag. While it is false, the withdraw route of an
    answer answers 404 and the runs wire has no ``answer`` field.
    """
    return bool(get_settings().agent_answer_change_enabled)


def task_checks_enabled() -> bool:
    """True when ``agent_task_checks_enabled`` is on (SW-23).

    The ONE reader of the flag, for both units. While it is false, the
    gateway answers 404 on the report route of a Check, refuses a task write
    that sends ``check_text``, and puts no ``check`` key on a task row. The
    edge leaves ``report_check`` and the ``check`` input out of
    ``tools/list``. So both units need the same value.
    """
    return bool(get_settings().agent_task_checks_enabled)


def agent_review_enabled() -> bool:
    """True when ``agent_review_enabled`` is on (SW-18a).

    The ONE reader of the flag, for both units. While it is false, the
    gateway answers 404 on the approve route (``POST /projects/tasks/{id}/
    agent-review``), and an agent's move to done goes to done whatever the
    policy ``review_required`` says. The edge leaves the review sentences and
    the review note out of its tool texts and results. So both units need the
    same value.
    """
    return bool(get_settings().agent_review_enabled)


@functools.lru_cache(maxsize=16)
def _parse_door_apps(raw: str) -> frozenset[str]:
    """The door app ids that *raw* names. An entry that names no door app
    allows nothing. Cached on the raw value and on nothing else, so it holds
    for any registry."""
    return frozenset(p.strip().lower() for p in raw.split(",") if p.strip())


def door_apps() -> frozenset[str]:
    """The apps that ``agent_door_apps`` names and that have a door manifest
    (MCP-P1a, AD-15). Empty, the default, serves no app.

    The ONE reader of the flag, for both units. The edge leaves the four
    door tools out of ``tools/list`` while it serves no app, and refuses a
    call for an app it does not name. Branch 0 refuses a door call for such
    an app with the coded 403 of :data:`APP_OFF_CODE`.
    """
    named = _parse_door_apps(str(get_settings().agent_door_apps or ""))
    return frozenset(a.id for a in app_manifests.APPS if a.id in named)


def door_serves(app_id: object) -> bool:
    """True when the door flag names the door app *app_id*."""
    return isinstance(app_id, str) and app_id in door_apps()


# ── Company search on the MCP (WS-KG KG-8, ``knowledge_graph.md`` §9) ───────
#
# ``search_company`` and ``get_entity`` read every app at once. One scope for
# each app stays true (D124.1, MCP-Q7 of ``external_agent_access.md``
# §19.14): a record of an app leaves the edge only when the connection holds
# the read scope of that app. :func:`search_apps_open` is the ONE rule, and
# the edge calls it. Fence: ``tests/unit/test_mcp_company_search.py``.

#: The source keys of ``gateway.retrieval.sources.REGISTRY`` that
#: ``left_out`` may name. Two keys are not here. ``chat``: the edge never
#: sends ``current_chat``, so the past chats are never asked. ``studio``: it
#: is dark while ``STUDIO_SEARCH_ORGS`` holds no org, and no text names a
#: dark source (``company._never_open``). No scope opens either. A copy,
#: because ``acb_auth`` may not import the gateway.
SEARCH_APP_KEYS: tuple[str, ...] = (
    "tasks", "email", "people", "crm", "artifacts", "whatsapp", "knowledge")

#: The search app that ``projects:read`` opens. Projects is a typed-tool app,
#: not a door app.
SEARCH_TASKS_APP = "tasks"

#: Each search app that a door app opens, mapped to the id of the door app.
#: Its scope is ``<id>:read`` (spec §19.6). CRM and Email join the door in
#: MCP-P2a, and their search then opens with no change here.
SEARCH_APP_DOORS: Mapping[str, str] = MappingProxyType({
    "knowledge": "knowledge", "crm": "crm", "email": "email"})

#: The kinds of ``GET /search/names`` (``names.KINDS``), each mapped to the
#: search app of its record. ``alias`` is a saved name of the member. No scope
#: opens it, so it maps to no app, and the edge never asks for it.
NAME_KIND_APPS: Mapping[str, str | None] = MappingProxyType({
    "alias": None, "person": "people", "member": "people", "contact": "crm",
    "lead": "crm", "company": "crm", "sender": "email"})

#: The kinds that a card can be of (``find.RELATED_KINDS``). A copy.
CARD_KINDS: frozenset[str] = frozenset({"deal", "lead", "contact", "person", "company"})

#: The search app of each kind of a card record, for the counts of ``more``.
#: A kind that is not here leaves no count.
CARD_KIND_APPS: Mapping[str, str] = MappingProxyType({
    "task": "tasks", "email": "email", "person": "people", "deal": "crm", "lead": "crm",
    "contact": "crm", "company": "crm", "artifact": "artifacts", "whatsapp": "whatsapp",
    "page": "knowledge"})


def search_apps_open(scopes: Iterable[str]) -> frozenset[str]:
    """The search apps whose records may leave the edge for *scopes*.

    Tasks need ``projects:read``. A door app needs ``<id>:read``, a resource
    scope of the server, while the door flag serves the app. No other app
    opens, so a new source of the gateway stays closed until a slice gives it
    a scope here (D124.1, MCP-Q7)."""
    held = set(scopes)
    opened: set[str] = set()
    if scope_holds(held, PROJECTS_READ):
        opened.add(SEARCH_TASKS_APP)
    for app, door in SEARCH_APP_DOORS.items():
        scope = f"{door}:read"
        if scope in RESOURCE_SCOPES and door_serves(door) and scope_holds(held, scope):
            opened.add(app)
    return frozenset(opened)


def search_left_out(opened: Iterable[str]) -> list[str]:
    """Each search app that *opened* leaves out, in the order of the gateway.
    The list depends on the scopes only, never on what an app holds."""
    kept = set(opened)
    return [app for app in SEARCH_APP_KEYS if app not in kept]


def name_kinds_open(opened: Iterable[str]) -> list[str]:
    """The kinds of ``GET /search/names`` whose app is in *opened*, in order."""
    kept = set(opened)
    return [k for k, app in NAME_KIND_APPS.items() if app is not None and app in kept]


def advertised_resource_scopes() -> tuple[str, ...]:
    """The resource scopes that the metadata documents name, and that an
    authorize request with no ``scope`` asks for (MCP-P1a).

    The fixed scopes, then the scopes of each app that the door flag
    names. ``studio:write`` shows only while ``STUDIO_FOLDER_ORGS`` is not
    empty (STU-ONE-5), and ``studio:release`` only while
    ``STUDIO_MCP_PUBLISH_ORGS`` is not empty too (STU-MCP S1). So the scope of an app that ships dark never shows on the
    consent page or in ``scopes_supported``. :data:`SUPPORTED_SCOPES` still
    holds every app scope, so a token of a client that asked for one by name
    keeps it.
    """
    served = door_apps()
    fixed = tuple(s for s in FIXED_RESOURCE_SCOPES
                  if (s != STUDIO_WRITE or studio_folder_on())
                  and (s != STUDIO_RELEASE or studio_publish_on()))
    return (*fixed,
            *(s for a in app_manifests.APPS if a.id in served for s in a.scopes))


#: STU-ONE-5 review P2a. The scopes that a client gets only when it asks for
#: them by name. An authorize request with no ``scope`` never asks for one,
#: so a first-party client that sends no scope keeps its silent continue.
#: Fence: ``tests/unit/test_mcp_edge_studio_folder.py``.
OPT_IN_SCOPES: frozenset[str] = frozenset({STUDIO_WRITE, STUDIO_RELEASE})


def default_resource_scopes() -> tuple[str, ...]:
    """The scopes of an authorize request with no ``scope``:
    :func:`advertised_resource_scopes` without :data:`OPT_IN_SCOPES`."""
    return tuple(s for s in advertised_resource_scopes() if s not in OPT_IN_SCOPES)


def advertised_scopes() -> tuple[str, ...]:
    """:func:`advertised_resource_scopes` and ``offline_access``."""
    return (*advertised_resource_scopes(), OFFLINE_ACCESS)


def mcp_sessions_enabled() -> bool:
    """True when ``agent_mcp_sessions_enabled`` is on (SW-7, spec §12.5).

    The ONE reader of the session flag. Only the edge reads it. While it is
    false, ``initialize`` answers no ``Mcp-Session-Id``, an id that a client
    sends is read as no session, and no ``X-Agent-Session`` is signed. The
    gateway needs no flag: with no signed session it behaves as before SW-7.
    """
    return bool(get_settings().agent_mcp_sessions_enabled)


def mcp_2026_enabled() -> bool:
    """True when ``agent_mcp_2026_enabled`` is on (EA-3c-1, spec §5.3a).

    The ONE reader of the flag of the MCP revision ``2026-07-28``. Only the
    edge reads it. While it is false, ``server/discover`` gets ``-32601``, a
    ``2026-07-28`` header gets 400, and the edge behaves as before EA-3c-1.
    """
    return bool(get_settings().agent_mcp_2026_enabled)


def mcp_tools_hint_enabled() -> bool:
    """True when ``agent_mcp_tools_hint_enabled`` is on (task 2474, spec
    §12.5b).

    The ONE reader of the flag of the tool-list hint. Only the edge reads
    it. While it is false, ``initialize`` mints the ``Mcp-Session-Id`` of
    before, with no fingerprint, and no tool result gets the hint.
    """
    return bool(get_settings().agent_mcp_tools_hint_enabled)


#: WS-55 EA-7a (spec §15). The numbers of the request counts on
#: ``/oauth/token`` and ``/oauth/revoke``. Each route has its own count of a
#: source, with the same numbers. An IPv6 source is its /64. A client refreshes
#: about once an hour, so one source has room for a whole office behind one
#: address, and for the agents of one vendor.
OAUTH_LIMIT_SOURCE_PER_MINUTE = 3_000
OAUTH_LIMIT_SOURCE_PER_HOUR = 30_000
#: The requests of one IPv6 /48, the network of one site, in one minute.
OAUTH_LIMIT_SITE_PER_MINUTE = 4 * OAUTH_LIMIT_SOURCE_PER_MINUTE
#: The count of all sources is for the operator: past this number in one
#: minute, the edge logs one line.
OAUTH_ALARM_ALL_PER_MINUTE = 9_000


def oauth_limit_enabled() -> bool:
    """True when ``agent_oauth_limit_enabled`` is on (EA-7a, spec §15).

    The ONE reader of the setting. ``agent_edge.oauth_limit`` and
    ``agent_edge.oauth_turn`` call it, and nothing else does.
    """
    return bool(get_settings().agent_oauth_limit_enabled)


#: WS-MCP EA-7b (spec §15). The numbers of the request counts on ``/mcp`` and on
#: the pairing poll. Each has its own count of a source. A request with a live
#: token does not stay in the count of ``/mcp``. A program polls 12 times a
#: minute and for 10 minutes, so one source has room for 250 pairings an hour.
DOOR_LIMIT_SOURCE_PER_MINUTE = 3_000
DOOR_LIMIT_SOURCE_PER_HOUR = 30_000
#: The requests of one IPv6 /48, the network of one site, in one minute.
DOOR_LIMIT_SITE_PER_MINUTE = 4 * DOOR_LIMIT_SOURCE_PER_MINUTE
#: EA-7c: the three routes of a machine. ⚠️ Only a minute, and no hour: each
#: minute has room again, because an order to stop must not wait for an hour. A
#: machine with a live token takes no room, and one source has 600 others.
DOOR_LIMIT_MACHINE_PER_MINUTE = 600
DOOR_LIMIT_MACHINE_SITE_PER_MINUTE = 4 * DOOR_LIMIT_MACHINE_PER_MINUTE
#: EA-7d: the three link routes of a connector, with a minute and no hour too. A
#: program must learn soon that an admin disconnected it.
DOOR_LIMIT_LINK_PER_MINUTE = 600
DOOR_LIMIT_LINK_SITE_PER_MINUTE = 4 * DOOR_LIMIT_LINK_PER_MINUTE
#: EA-7d: the pairing start. ``connector_pairing.START_LIMIT`` lets 10 starts of
#: one source pass in an hour, and its count is in the database. So this count
#: is wider, and it only keeps the refused starts away from the database.
DOOR_LIMIT_START_PER_MINUTE = 30
DOOR_LIMIT_START_PER_HOUR = 300
DOOR_LIMIT_START_SITE_PER_MINUTE = 4 * DOOR_LIMIT_START_PER_MINUTE
#: The count of all sources is for the operator: past this number in one
#: minute, the edge logs one line.
DOOR_ALARM_ALL_PER_MINUTE = 9_000


def door_limit_enabled() -> bool:
    """True when ``agent_door_limit_enabled`` is on (EA-7b and EA-7c, spec §15).

    The ONE reader of the setting. ``agent_edge.door_count`` calls it, and
    nothing else does.
    """
    return bool(get_settings().agent_door_limit_enabled)


def box_tokens_enabled() -> bool:
    """True when ``agent_box_tokens_enabled`` is on (EA-19b, spec §10.9).

    The ONE reader of the box-token flag, for both units. The edge bearer
    check and ``agent_tokens.read_live_connection`` (branch 0) refuse a
    connection of credential ``box`` while it is false, next to
    :func:`org_allowed`. ``agent_tokens.lookup_token`` does not read it,
    because ``/oauth/revoke`` must still find a box token (rule 8). It is a
    pause, not a kill.
    """
    return bool(get_settings().agent_box_tokens_enabled)


#: The ``detail`` of the 403 that branch 0 answers to a SIGNED write while the
#: writes flag is off (EA-6a fix round 1). The edge maps it to a tool error,
#: never to the MCP 401, so a client keeps its token and its reads.
WRITES_DISABLED_CODE = "agent_writes_disabled"


# ── The organization allowlist (EA-10p, spec §10.6, decision EA3-27) ────────

#: The entry of ``agent_access_orgs`` that allows each organization.
ALL_ORGS = "*"


def _canonical_org(value: object) -> str | None:
    """*value* as a canonical lower-case UUID string, else ``None``."""
    text = str(value or "").strip().lower()
    try:
        canonical = str(uuid.UUID(text))
    except ValueError:
        return None
    return canonical if canonical == text else None


@functools.lru_cache(maxsize=16)
def _parse_orgs(raw: str) -> frozenset[str]:
    """The entries of *raw*: canonical organization ids, and ``*``.

    The entries have a comma between them. Each entry loses its spaces and
    goes to lower case. An entry that is not ``*`` and not a canonical UUID
    is dropped, so it allows nothing. An empty *raw* gives an empty set.
    Cached on the raw value.
    """
    entries: set[str] = set()
    for part in raw.split(","):
        entry = part.strip().lower()
        if entry == ALL_ORGS:
            entries.add(ALL_ORGS)
        elif (org := _canonical_org(entry)) is not None:
            entries.add(org)
    return frozenset(entries)


def allowed_orgs() -> frozenset[str]:
    """The parsed ``agent_access_orgs``. Empty means no organization."""
    return _parse_orgs(str(get_settings().agent_access_orgs or ""))


def protocol_allowed(organization_id: object) -> bool:
    """True when ``agent_protocol_orgs`` allows *organization_id*.

    SW-56. The ONE reader of the flag. It keeps the ``protocol`` block of the
    ``claim_task`` and ``my_work`` results dark: an organization that it
    refuses gets results with no such key. The list has the shape of
    ``agent_access_orgs`` and the same parser, and the default is empty. It
    reads the settings at each call. The caller passes the organization of
    the token row, never request input.
    """
    org = _canonical_org(organization_id)
    if org is None:
        return False
    orgs = _parse_orgs(str(get_settings().agent_protocol_orgs or ""))
    return ALL_ORGS in orgs or org in orgs


def plan_order_allowed(organization_id: object) -> bool:
    """True when ``my_work_plan_order_orgs`` allows *organization_id* (SW-68a).

    The ONE reader of the flag. Off by default. The edge and the gateway route
    both ask it, and the organization comes from the token row or the session,
    never from request input. It reads the settings at each call.
    """
    org = _canonical_org(organization_id)
    if org is None:
        return False
    orgs = _parse_orgs(str(get_settings().my_work_plan_order_orgs or ""))
    return ALL_ORGS in orgs or org in orgs


#: SW-45. The modes of ``AGENT_CLAIM_SCOPE_MODES``, from the weakest.
CLAIM_SCOPE_MODES: tuple[str, ...] = ("off", "warn", "refuse")


def _parse_claim_scope(raw: str) -> dict[str, str]:
    """The ``org=mode`` pairs of *raw*. A pair with an organization that is
    not ``*`` and not a canonical UUID, or with an unknown mode, is dropped.
    The last pair of one organization wins."""
    found: dict[str, str] = {}
    for part in raw.split(","):
        key, sep, value = part.partition("=")
        entry, mode = key.strip().lower(), value.strip().lower()
        if not sep or mode not in CLAIM_SCOPE_MODES:
            continue
        org = ALL_ORGS if entry == ALL_ORGS else _canonical_org(entry)
        if org is not None:
            found[org] = mode
    return found


def claim_scope_mode(organization_id: object) -> str:
    """The claim scope of *organization_id*: ``off``, ``warn`` or ``refuse``.

    SW-45 (``agent_coordination.md`` §3.10.1). The ONE reader of
    ``agent_claim_scope_modes``. An exact id wins over ``*``. An organization
    that the value does not name reads as ``off``, and so does a value that is
    not an id. It reads the settings at each call, so a SIGHUP reload of the
    gateway applies a change. The caller passes the organization of the
    session, never request input.
    """
    org = _canonical_org(organization_id)
    if org is None:
        return "off"
    modes = _parse_claim_scope(str(get_settings().agent_claim_scope_modes or ""))
    return modes.get(org) or modes.get(ALL_ORGS) or "off"


def org_allowed(organization_id: object) -> bool:
    """True when ``agent_access_orgs`` allows *organization_id*.

    The ONE reader of the allowlist. It does not read the flag: agent access
    is live for an organization only when :func:`enabled` and this are both
    true. A value that is not a UUID is false, also with ``*``. The caller
    passes an organization from the session or from a token row, never from
    request input.
    """
    org = _canonical_org(organization_id)
    if org is None:
        return False
    orgs = allowed_orgs()
    return ALL_ORGS in orgs or org in orgs


def resources_allowed(organization_id: object) -> bool:
    """True when ``agent_resources_orgs`` allows *organization_id*.

    SW-34a. The ONE reader of the flag. It keeps the MCP resources dark: an
    organization that it refuses gets an empty list and a not-found read. The
    list has the shape of ``agent_access_orgs`` and the same parser, and the
    default is empty. It reads the settings at each call. The caller passes
    the organization of the token row, never request input.
    """
    org = _canonical_org(organization_id)
    if org is None:
        return False
    orgs = _parse_orgs(str(get_settings().agent_resources_orgs or ""))
    return ALL_ORGS in orgs or org in orgs


def change_access_allowed(organization_id: object) -> bool:
    """True when ``agent_change_access_orgs`` allows *organization_id*.

    EA-17c-1 (D-EA-13, spec §10.8). The ONE reader of the flag. It keeps
    ``PATCH /agent-access/connections/{id}`` dark: an organization that it
    refuses gets 404. The list has the shape of ``agent_access_orgs`` and
    the same parser, and the default is empty. It reads the settings at each
    call, so a flag reload applies a change. The caller passes the
    organization of the session, never request input.
    """
    org = _canonical_org(organization_id)
    if org is None:
        return False
    orgs = _parse_orgs(str(get_settings().agent_change_access_orgs or ""))
    return ALL_ORGS in orgs or org in orgs


def image_upload_allowed(organization_id: object) -> bool:
    """True when ``mcp_image_upload_orgs`` allows *organization_id*.

    CIV-14b (spec §12.9). The ONE reader of the flag. It keeps the images of
    an outside agent dark: for a signed agent of an organization that it
    refuses, the upload route answers 404 with :data:`IMAGE_UPLOAD_OFF`, and
    ``attachment_ids`` of an activity answers 422 with the same code. A person
    in the app is never refused by it. The list has the shape of
    ``agent_access_orgs`` and the same parser, and the default is empty.

    Two units read it. The gateway asks it at each call, so a flag reload
    applies a change there. The agent edge asks it too (CIV-14b fix rounds 1
    and 2): it hides the upload tool and the image inputs, checks a question
    before its run starts, and refuses a large body of an organization off
    the flag. The edge reads its settings at start. So a flip sets the same
    value in the env file of the gateway and of the edge, reloads the gateway
    and restarts the agent edge (``docs/flag_reload.md``). The caller passes
    the organization of the session or of the token row, never request input.
    """
    org = _canonical_org(organization_id)
    if org is None:
        return False
    orgs = _parse_orgs(str(get_settings().mcp_image_upload_orgs or ""))
    return ALL_ORGS in orgs or org in orgs


def file_upload_allowed(organization_id: object) -> bool:
    """True when ``mcp_file_upload_orgs`` allows *organization_id*.

    FORGE-W6 (``metorite_forge.md`` §11.7). The ONE reader of the flag. It
    keeps ``attach_task_file`` dark: the edge hides the tool for an
    organization that it refuses, the upload door refuses its links, and the
    upload route takes no file of a signed agent but the images of
    :func:`image_upload_allowed`. A person in the app is never refused by it.
    The shape and the parser are those of ``mcp_image_upload_orgs``, and the
    default is empty.

    The gateway and the agent edge both read it. The edge reads its settings
    at start, so a flip sets the same value in the env file of both units and
    restarts the agent edge (``docs/flag_reload.md``). The caller passes the
    organization of the session or of the token row, never request input.
    """
    org = _canonical_org(organization_id)
    if org is None:
        return False
    orgs = _parse_orgs(str(get_settings().mcp_file_upload_orgs or ""))
    return ALL_ORGS in orgs or org in orgs


def file_upload_any() -> bool:
    """True when ``mcp_file_upload_orgs`` names any organization (FORGE-W6).

    For the two places that act before an organization is known: the route of
    the upload door, and the body cap of the gateway wrapper
    ``AgentUploadBody``. :func:`file_upload_allowed` still decides."""
    return bool(_parse_orgs(str(get_settings().mcp_file_upload_orgs or "")))


def sequence_marks_allowed(organization_id: object) -> bool:
    """True when ``sequence_marks_orgs`` allows *organization_id* (SW-27c1).

    The ONE reader of the flag. It keeps ``mark_number`` dark: the edge hides
    the tool for an organization that it refuses, and the mark route answers
    404 with :data:`SEQUENCE_MARKS_OFF` for a signed agent of that
    organization. The shape and the parser are those of
    ``mcp_image_upload_orgs``, and the default is empty. The caller passes the
    organization of the session or of the token row, never request input.
    """
    org = _canonical_org(organization_id)
    if org is None:
        return False
    orgs = _parse_orgs(str(get_settings().sequence_marks_orgs or ""))
    return ALL_ORGS in orgs or org in orgs


def box_health_allowed(organization_id: object) -> bool:
    """True when ``agent_box_health_orgs`` allows *organization_id* (SW-77a).

    The ONE reader of ``AGENT_BOX_HEALTH_ORGS``, for both units. It keeps the
    box heartbeat dark: the edge hides ``report_box_health`` for an
    organization that it refuses, and the gateway route answers 404. The
    shape and the parser are those of ``sequence_marks_orgs``, and the
    default is empty. The caller passes the organization of the session or
    of the token row, never request input.
    """
    org = _canonical_org(organization_id)
    if org is None:
        return False
    orgs = _parse_orgs(str(get_settings().agent_box_health_orgs or ""))
    return ALL_ORGS in orgs or org in orgs


def foreman_map_allowed(organization_id: object) -> bool:
    """True when ``foreman_map_orgs`` allows *organization_id* (FORGE-W12a).

    The ONE reader of ``FOREMAN_MAP_ORGS``, for both units. It keeps the read
    of the Foreman screen (:data:`FOREMAN_MAP_ROUTE`) dark: the edge door and
    the gateway route answer 404 for an organization that it refuses. The
    shape and the parser are those of ``agent_box_health_orgs``, and the
    default is empty. The caller passes the organization of the session or
    of the token row, never request input.
    """
    org = _canonical_org(organization_id)
    if org is None:
        return False
    orgs = _parse_orgs(str(get_settings().foreman_map_orgs or ""))
    return ALL_ORGS in orgs or org in orgs


def forge_log_allowed(organization_id: object) -> bool:
    """True when ``forge_log_orgs`` allows *organization_id* (SRV-5a, task 7391,
    ``metorite_forge.md`` §23.5 F).

    The ONE reader of ``FORGE_LOG_ORGS``, for both units. It keeps the work log
    of an agent session dark: the edge door and the gateway routes answer 404
    for an organization that it refuses. The organization has a switch of its
    own (``org_settings`` key ``agent_work_log``), and text leaves a machine
    only when both say yes. The shape and the parser are those of
    ``agent_box_health_orgs``, and the default is empty. The caller passes the
    organization of the session or of the token row, never request input.
    """
    org = _canonical_org(organization_id)
    if org is None:
        return False
    orgs = _parse_orgs(str(get_settings().forge_log_orgs or ""))
    return ALL_ORGS in orgs or org in orgs


def limit_alerts_allowed(organization_id: object) -> bool:
    """True when ``agent_limit_alerts_orgs`` allows *organization_id*
    (LIMIT-1b, ``agent_coordination.md`` §3.12.20 rule 9).

    The ONE reader of ``AGENT_LIMIT_ALERTS_ORGS``. It gates the limit state
    of the machine record, the field ``paused_limit``, the sweep skip and
    the limit bell. ``AGENT_BOX_HEALTH_ORGS`` still gates the whole route.
    Only the gateway reads it, at each call, so a reload applies a change.
    The shape and the parser are those of ``agent_box_health_orgs``, and the
    default is empty. The caller passes the organization of the session,
    never request input.
    """
    org = _canonical_org(organization_id)
    if org is None:
        return False
    orgs = _parse_orgs(str(get_settings().agent_limit_alerts_orgs or ""))
    return ALL_ORGS in orgs or org in orgs


def machine_state_allowed(organization_id: object) -> bool:
    """True when ``agent_machine_state_orgs`` allows *organization_id*
    (MCAP-6a, ``agent_coordination.md`` §3.12.19).

    The ONE reader of ``AGENT_MACHINE_STATE_ORGS``. On, the map read and the
    machines read say which machine is down, resting or not in use, and a
    person may set a machine to "Not in use". ``AGENT_BOX_HEALTH_ORGS`` still
    gates the machines routes. Only the gateway reads it, at each call, so a
    reload applies a change. The shape and the parser are those of
    ``agent_limit_alerts_orgs``, and the default is empty. The caller passes
    the organization of the session, never request input.
    """
    org = _canonical_org(organization_id)
    if org is None:
        return False
    orgs = _parse_orgs(str(get_settings().agent_machine_state_orgs or ""))
    return ALL_ORGS in orgs or org in orgs


def account_privacy_allowed(organization_id: object) -> bool:
    """True when ``agent_account_privacy_orgs`` allows *organization_id*
    (FORGE-W10b, task 6154, ``metorite_forge.md`` §14.2).

    The ONE reader of ``AGENT_ACCOUNT_PRIVACY_ORGS``. On, the machines read
    gives ``accounts``, ``accounts_at`` and the account names of
    ``last_switch`` and ``limits`` only to the person of the machine. Each
    other caller, also a holder of ``data:org:read``, gets null for each, and
    keeps the stop state (owner, answer c6f2201f, 2026-12-13: "person_only").
    The ``initial`` of an account is person-only with no flag. Only the gateway
    reads it, at each call, so a reload applies a change. The shape and the
    parser are those of ``agent_limit_alerts_orgs``, and the default is
    empty. The caller passes the organization of the session, never request
    input.
    """
    org = _canonical_org(organization_id)
    if org is None:
        return False
    orgs = _parse_orgs(str(get_settings().agent_account_privacy_orgs or ""))
    return ALL_ORGS in orgs or org in orgs


def dispatch_record_allowed(organization_id: object) -> bool:
    """True when ``agent_dispatch_record_orgs`` allows *organization_id*
    (SW-108b-1).

    The ONE reader of ``AGENT_DISPATCH_RECORD_ORGS``, for both units. It keeps
    the dispatch record dark: the edge hides ``dispatch_task`` for an
    organization that it refuses, and the gateway route answers 404 before
    any read. The shape and the parser are those of ``agent_box_health_orgs``,
    and the default is empty. The caller passes the organization of the
    session or of the token row, never request input.
    """
    org = _canonical_org(organization_id)
    if org is None:
        return False
    orgs = _parse_orgs(str(get_settings().agent_dispatch_record_orgs or ""))
    return ALL_ORGS in orgs or org in orgs


def forge_steer_allowed(organization_id: object) -> bool:
    """True when ``forge_steer_orgs`` allows *organization_id* (FORGE-STEER).

    The ONE reader of ``FORGE_STEER_ORGS``, for both units. Off, the edge
    hides ``report_session_reach``, the gateway route answers 404, and no run
    read carries ``reach`` or ``steers``. The shape and the parser are those
    of ``agent_box_health_orgs``, and the default is empty. The caller passes
    the organization of the session or of the token row, never request input.
    """
    org = _canonical_org(organization_id)
    if org is None:
        return False
    orgs = _parse_orgs(str(get_settings().forge_steer_orgs or ""))
    return ALL_ORGS in orgs or org in orgs


def _studio_listed(raw: object, organization_id: object) -> bool:
    """True when the comma list *raw* holds ``*`` or *organization_id*. The
    grammar of the Studio flags (``gateway.routes.studio.flags``): each entry
    is trimmed and in lower case, and any text is an entry."""
    org = str(organization_id or "").strip().lower()
    if not org:
        return False
    listed = {p.strip().lower() for p in str(raw or "").split(",") if p.strip()}
    return ALL_ORGS in listed or org in listed


def studio_folder_on() -> bool:
    """True when ``STUDIO_FOLDER_ORGS`` names any organization. The metadata
    names ``studio:write`` only then (:func:`advertised_resource_scopes`)."""
    return bool(str(get_settings().studio_folder_orgs or "").strip(" ,"))


def studio_folder_allowed(organization_id: object) -> bool:
    """True when ``STUDIO_FOLDER_ORGS`` and ``STUDIO_ORGS`` both hold
    *organization_id* (ONE-3, STU-ONE-5, ``ai_studio.md`` §6.5 rule 6).

    The ONE reader of ``STUDIO_FOLDER_ORGS``, for both units. The edge hides
    ``studio_pull``, ``studio_check`` and ``studio_push`` for an organization
    that it refuses, and ``gateway.routes.studio.flags.folder_allowed`` calls
    it, so the four folder routes answer 404 before any read. The grammar is
    the grammar of the Studio flags, and the default is empty. The caller
    passes the organization of the session or of the token row, never
    request input (R5). Fence: ``tests/unit/test_flag_reload.py``.
    """
    settings = get_settings()
    return (_studio_listed(getattr(settings, "studio_orgs", ""), organization_id)
            and _studio_listed(getattr(settings, "studio_folder_orgs", ""), organization_id))


def studio_publish_on() -> bool:
    """True when ``STUDIO_MCP_PUBLISH_ORGS`` names any organization, and
    :func:`studio_folder_on`. The metadata names ``studio:release`` only then."""
    return studio_folder_on() and bool(
        str(getattr(get_settings(), "studio_mcp_publish_orgs", "") or "").strip(" ,"))


def studio_publish_allowed(organization_id: object) -> bool:
    """True when ``STUDIO_MCP_PUBLISH_ORGS`` holds *organization_id* and
    :func:`studio_folder_allowed` allows it (STU-MCP S1, ``ai_studio.md`` §6.9).

    The ONE reader of the flag, for both units. The edge hides
    ``studio_publish`` for an organization that it refuses, and
    ``gateway.routes.studio.flags.mcp_publish_allowed`` calls it, so the
    publish route answers 404 to an outside agent. A person never meets it.
    The caller passes the organization of the session or of the token row
    (R5). Fence: ``tests/unit/test_flag_reload.py``."""
    return (studio_folder_allowed(organization_id)
            and _studio_listed(getattr(get_settings(), "studio_mcp_publish_orgs", ""),
                               organization_id))


def studio_handover_allowed(organization_id: object) -> bool:
    """True when ``STUDIO_DATA_HANDOVER_ORGS`` holds *organization_id* and
    :func:`studio_publish_allowed` allows it (STU-MCP S3a, ``ai_studio.md``
    §6.9). It opens the backup of the data of an app, and the read of it.

    The ONE reader of the flag, for both units. The edge hides
    ``studio_export_data`` for an organization that it refuses, and
    ``gateway.routes.studio.flags.data_handover_allowed`` calls it, so each
    backup route answers 404. The caller passes the organization of the
    session or of the token row (R5). Fence:
    ``tests/unit/test_flag_reload.py``."""
    return (studio_publish_allowed(organization_id)
            and _studio_listed(getattr(get_settings(), "studio_data_handover_orgs", ""),
                               organization_id))


def studio_migrate_allowed(organization_id: object) -> bool:
    """True when ``STUDIO_DATA_MIGRATE_ORGS`` holds *organization_id* and
    :func:`studio_handover_allowed` allows it (STU-MCP S3b, ``ai_studio.md``
    §6.9). The ONE reader of the flag, for both units. The edge hides
    ``studio_import_data`` and ``studio_restore_data`` for an organization that it
    refuses, and ``gateway.routes.studio.flags.data_migrate_allowed`` calls it, so
    the import route and the restore route answer 404. Fence: ``tests/unit/test_flag_reload.py``."""
    return (studio_handover_allowed(organization_id)
            and _studio_listed(getattr(get_settings(), "studio_data_migrate_orgs", ""),
                               organization_id))


def studio_exports_allowed(organization_id: object) -> bool:
    """True when ``STUDIO_APP_EXPORTS_ORGS`` holds *organization_id* or ``*``
    (BRAIN-9a). For the edge, which names the exports of a publish only then
    (BRAIN-9d). The one reader of the setting is
    ``acb_common.studio_flags.app_exports_on``. Fence:
    ``tests/unit/test_flag_reload.py``."""
    return app_exports_on(organization_id)


def studio_handover_any() -> bool:
    """True when ``STUDIO_DATA_HANDOVER_ORGS`` names any organization. For the
    download door, which acts before an organization is known (S3a-2).
    :func:`studio_handover_allowed` still decides."""
    return bool(str(getattr(get_settings(), "studio_data_handover_orgs", "") or "").strip())


def studio_large_push_allowed(organization_id: object) -> bool:
    """True when ``STUDIO_LARGE_PUSH_ORGS`` holds *organization_id* and
    :func:`studio_publish_allowed` allows it (STU-CAP-2 slice B1,
    ``ai_studio.md`` §6.9). It opens the input ``zip`` of ``studio_push`` and
    ``studio_check``, and the input ``as_zip`` of ``studio_pull`` (slice B2). It
    opens the two doors ``POST`` and ``GET /files/studio-app`` too.

    The publish flag is needed, because a zip overwrites a whole app and that
    flag opens ``replace``. The ONE reader of the flag. The agent edge asks it,
    and the gateway asks it for the text of the app kit only. The caller passes
    the organization of the session, of the token row or of the signed link
    (R5). Fence: ``tests/unit/test_flag_reload.py``."""
    return (studio_publish_allowed(organization_id)
            and _studio_listed(getattr(get_settings(), "studio_large_push_orgs", ""),
                               organization_id))


def studio_large_push_any() -> bool:
    """True when ``STUDIO_LARGE_PUSH_ORGS`` names any organization. For the
    two doors of a zip, which act before an organization is known.
    :func:`studio_large_push_allowed` still decides."""
    return bool(str(getattr(get_settings(), "studio_large_push_orgs", "") or "").strip(" ,"))


# ── The box heartbeat (SW-77a, agent_coordination.md SW-77a) ────────────────
#
# ONE copy of each rule of the heartbeat body, for both units: the gateway
# route checks the body against them (422), and the edge offers them in the
# input schema of ``report_box_health``. The CHECKs of the migration hold the
# same ranges and lists. Each value is untrusted display data of the box.

#: The route of ``report_box_health``. A pair of :data:`MCP_WRITE_ROUTES` and
#: of :data:`BOX_WRITE_ROUTES`.
BOX_HEALTH_ROUTE = "/agent-box-health"
#: FORGE-4a (``metorite_forge.md`` §4.2). The route of the call of the
#: Foreman. A pair of :data:`MCP_WRITE_ROUTES` and of :data:`BOX_WRITE_ROUTES`,
#: with no MCP tool. The edge door of FORGE-4b sends it.
FOREMAN_SYNC_ROUTE = "/foreman/sync"
#: FORGE-W12a (task 6204, ``metorite_forge.md`` §4.2). The one read of the
#: Foreman screen: the agent map and the own machines of the member. A pair of
#: :data:`MCP_ROUTES` and of :data:`BOX_READ_ROUTES`, with no MCP tool. The
#: edge door ``agent_edge.foreman_map_door`` sends it.
FOREMAN_MAP_ROUTE = "/foreman/map"
#: SRV-5a (task 7391, ``metorite_forge.md`` §23.5 D). The call that brings the
#: work log of the sessions of a machine. A pair of :data:`MCP_WRITE_ROUTES` and
#: of :data:`BOX_WRITE_ROUTES`, with no MCP tool. The edge door
#: ``agent_edge.foreman_log_door`` sends it. It shares the write budget of the
#: connection (:data:`WRITE_CAP`) with :data:`FOREMAN_SYNC_ROUTE`.
FOREMAN_LOG_ROUTE = "/foreman/log"
#: The bounds of one call of the work log, one copy for the gateway and the
#: edge. The bytes are those of the compact JSON form, as UTF-8.
FOREMAN_LOG_BODY_BYTES = 96 * 1024
FOREMAN_LOG_BATCHES_MAX = 12
FOREMAN_LOG_BATCH_BYTES = 8 * 1024
FOREMAN_LOG_LINES_MAX = 50
FOREMAN_LOG_SAID_MAX = 1000
FOREMAN_LOG_COUNT_MAX = 9999
#: The seconds until the next call: with the log on, after a full call (more
#: can wait on the machine), and with the log off.
FOREMAN_LOG_WAIT_S = 60
FOREMAN_LOG_CATCH_UP_S = 20
FOREMAN_LOG_OFF_WAIT_S = 900
#: The bounds of the report of a Foreman, one copy for the gateway and the edge.
FOREMAN_INSTANCE_PATTERN = r"[0-9a-f]{16}"
FOREMAN_MACHINE_PATTERN = r"[0-9a-f]{32}"
FOREMAN_VERSION_MAX = 20
FOREMAN_AGENTS_MAX = 8
FOREMAN_FOLDERS_MAX = 32
FOREMAN_FOLDER_LABEL_MAX = 80
FOREMAN_JOBS_MAX = 64
#: The most orders of one answer, and the seconds until the next call.
FOREMAN_ORDERS_MAX = 16
FOREMAN_WAIT_S = 60

#: CLI-3b (``metorite_forge.md`` §20.6). The coding CLIs that an update order
#: may name. The Foreman holds its own copy, and CLI-3c pins the two.
UPDATE_CLI_KEYS: tuple[str, ...] = ("claude",)
#: The keys of one update order, and no other. The gateway makes the order,
#: and the edge door checks it.
UPDATE_ORDER_KEYS: tuple[str, ...] = ("order_id", "agent")
#: The ``detail`` of the 403 of a box pair from a caller that is not a box
#: with :data:`BOX_RUNNER`. Never a 401, so a client keeps its token.
BOX_ONLY_CODE = "box_only"
#: The ``detail`` of the 403 of any other pair from a connection that holds
#: :data:`BOX_RUNNER`. The runner scope covers its pairs and nothing else.
BOX_RUNNER_ONLY_CODE = "box_runner_only"
#: The closed lists of the three states. ``account_state`` is best effort.
BOX_SIGN_IN_STATES: tuple[str, ...] = ("signed_in", "signed_out", "unknown")
BOX_ACCOUNT_STATES: tuple[str, ...] = ("ok", "rate_limited", "unknown")
BOX_QUOTA_STATES: tuple[str, ...] = ("ok", "near_limit", "limited", "unknown")
#: The keys of ``idle_counts``: the states of ``scripts/idle_work.py``. Each
#: holds ``did`` and ``would`` only. Counts only: no item detail leaves a box.
BOX_IDLE_KEYS: tuple[str, ...] = ("S1", "S2", "S3", "S4", "S5", "S6", "S7", "UNKNOWN")
BOX_IDLE_LEAF_KEYS: tuple[str, ...] = ("did", "would")
#: The ranges. Memory and disk in MB, the load of one minute, the sessions.
BOX_MB_MAX = 10_000_000
BOX_LOAD_MAX = 1000
BOX_SESSIONS_MAX = 1000
#: The longest ``account_note``, in characters. No control character: a
#: character of :data:`BOX_NOTE_CONTROL` (the Unicode class Cc) is a 422.
BOX_NOTE_MAX = 200
BOX_NOTE_CONTROL = r"[\x00-\x1f\x7f-\x9f]"
#: ``leases``: at most this many kinds, each kind of this shape, and each
#: count from 0 to :data:`BOX_COUNT_MAX`. The idle counts share the cap.
BOX_LEASE_KINDS_MAX = 16
BOX_LEASE_KIND_PATTERN = r"[a-z][a-z0-9_]{0,31}"
BOX_COUNT_MAX = 1_000_000
#: MCAP-1 (``agent_coordination.md`` §3.12.19). The capacity fields. Memory
#: and disk totals share :data:`BOX_MB_MAX`. Each field may be null, because a
#: box sends null for a value that its OS cannot give.
BOX_CPU_COUNT_MIN = 1
BOX_CPU_COUNT_MAX = 1024
#: ``cpu_pct``, ``cpu_pct_peak_15m`` and ``disk_busy_pct``, from 0 to this.
BOX_PCT_MAX = 100
#: The closed list of ``os``.
BOX_OS_WORDS: tuple[str, ...] = ("linux", "windows", "macos")
#: ``host_label`` and ``reporter_version``: 1 to this many characters, and no
#: character of :data:`BOX_TEXT_REFUSED_CATEGORIES` (:func:`box_text_refused`).
BOX_HOST_LABEL_MAX = 60
BOX_REPORTER_VERSION_MAX = 20
#: The Unicode categories that the label and the version refuse: a control
#: character (Cc) and a format character (Cf). A format character, such as the
#: bidi override U+202E or the zero-width space U+200B, can make a label look
#: like another label on the map.
BOX_TEXT_REFUSED_CATEGORIES: tuple[str, ...] = ("Cc", "Cf")
#: The same rule as a character class of the Basic Multilingual Plane, for
#: the JSON-Schema pattern of the edge. A ``\u`` escape reads the same in a
#: Python and an ECMAScript pattern. The few Cf characters above U+FFFF stay
#: out of the class, and :func:`box_text_refused` refuses them. Fence:
#: ``tests/unit/test_agent_box_health_r8.py`` pins this class to the
#: categories of ``unicodedata``.
BOX_TEXT_REFUSED_BMP = (
    r"\u0000-\u001f\u007f-\u009f\u00ad\u0600-\u0605\u061c\u06dd\u070f"
    r"\u0890-\u0891\u08e2\u180e\u200b-\u200f\u202a-\u202e\u2060-\u2064"
    r"\u2066-\u206f\ufeff\ufff9-\ufffb")


def box_text_refused(value: str) -> bool:
    """True when *value* holds a character of
    :data:`BOX_TEXT_REFUSED_CATEGORIES`. The one rule of ``host_label`` and
    ``reporter_version``, for the route and the edge."""
    return any(unicodedata.category(c) in BOX_TEXT_REFUSED_CATEGORIES for c in value)


def clean_agent_name(value: str | None, cap: int) -> str | None:
    """The one clean of a name that an agent or a box sends (SW-7b, SW-104).

    It drops each NUL, each control and each format character. It keeps one
    space for each run of white space, trims both ends, and keeps at most
    *cap* characters. ``None`` when nothing is left. The gateway
    (``agent_runs._clean_name``) and the edge (``tools.box_connection_name``,
    BOX-ON-2) both call it, so the two cannot differ. Display data only.
    Fences: ``test_agent_label_fence.py`` and ``test_whoami_box_name.py``.
    """
    if value is None:
        return None
    kept = "".join(
        " " if ch.isspace() else ch for ch in value.replace("\x00", "")
        if ch.isspace() or not unicodedata.category(ch).startswith("C"))
    return " ".join(kept.split())[:cap].strip() or None


# ── A box name that holds a box token (BOX-ON-2, BOX-ON-3) ──────────────────

#: BOX-ON-2 fix round 1. The start of a box token: ``mbt_`` and 8 or more
#: token characters, in any case. A whole token (``BOX_TOKEN_RE``) holds it.
BOX_TOKEN_PART_RE = re.compile(r"mbt_[A-Za-z0-9_-]{8}", re.IGNORECASE)
#: BOX-ON-2 fix round 2. A run of 24 or more token characters can be the
#: body of a token with no ``mbt_`` before it. The longest run of a real
#: token is 43, so a token must break into runs of 23 or fewer to show, and
#: then no run is a token.
BOX_NAME_RUN_MAX = 23
BOX_TOKEN_RUN_RE = re.compile(rf"[A-Za-z0-9_-]{{{BOX_NAME_RUN_MAX + 1}}}")


#: BOX-ON-3 review P1. The letters that a browser draws as nothing, though
#: they are not of category C: the Hangul fillers. Each mark (category M,
#: such as a combining grapheme joiner or a variation selector) is dropped too.
_INVISIBLE_LETTERS = frozenset("\u115f\u1160\u3164\uffa0")
#: BOX-ON-3 review P0. A new box name may not hold a run of more token
#: characters than this: 43 is a whole token body with no ``mbt_``. A
#: shorter run stays, because a real host name such as
#: ``gke-prod-default-pool-1a2b3c4d-xyz9`` holds one. The stamp folds a run
#: to lower case and cuts it to 40, so it never shows a whole body.
BOX_NAME_MINT_RUN_MAX = 42
_BOX_MINT_RUN_RE = re.compile(rf"[A-Za-z0-9_-]{{{BOX_NAME_MINT_RUN_MAX + 1}}}")


def _token_probe(text: str, *, keep_spaces: bool) -> str:
    """*text* as a token check reads it (BOX-ON-3 review P1). NFKC folds a
    full-width letter to ASCII. Each control, format and mark character and
    each Hangul filler goes, because a browser draws them as nothing and the
    reader sees the token whole. With *keep_spaces*, each white space
    character becomes one space: a token that a visible space splits is two
    words (the BOX-ON-2 rule), else each white space character goes. Only the
    check reads the probe.
    The text that shows is never the probe."""
    out = []
    for ch in unicodedata.normalize("NFKC", text):
        if ch.isspace():
            if keep_spaces:
                out.append(" ")
            continue
        if unicodedata.category(ch)[0] in "CM" or ch in _INVISIBLE_LETTERS:
            continue
        out.append(ch)
    return "".join(out)


def holds_box_token(text: str) -> bool:
    """True when *text* holds a whole box token or the start of one
    (``mbt_`` and 8 or more token characters), in any case. The rule of the
    mint (``agent_access._box_name_ok``), the box stamp and the stored host
    (BOX-ON-3). The check reads :func:`_token_probe` of *text*, so a token
    that an invisible character, a mark or a full-width letter split is still
    a token. A token that a visible space splits is two words (BOX-ON-2)."""
    probe = _token_probe(text, keep_spaces=True)
    return bool(BOX_TOKEN_RE.search(probe) or BOX_TOKEN_PART_RE.search(probe))


def box_name_mint_refused(text: str) -> bool:
    """True when the mint refuses *text* as a box name (BOX-ON-3): it
    :func:`holds_box_token`, or it holds a run of 43 or more token
    characters (a whole token body with no ``mbt_``). The map and
    ``whoami`` hide a name with a run of 24 or more."""
    return holds_box_token(text) or bool(
        _BOX_MINT_RUN_RE.search(_token_probe(text, keep_spaces=True)))


def box_name_shown(value: str | None, cap: int) -> str | None:
    """The box name to show, or ``None`` when it must not show (BOX-ON-3).

    The one rule of every place that shows a box name: the edge
    (``tools.box_connection_name``) and the gateway (``agent_runs._box_place``,
    the ``box`` of a run on the Agents map). It cleans *value* with
    :func:`clean_agent_name` and NO cut. Then a name that
    :func:`holds_box_token`, or that holds a run of 24 or more token
    characters, gives ``None``. Only then does it cut to *cap*.

    ⚠️ The order is the point. The clean drops a zero-width or a bidi
    character, so a token that such a character split is whole again, and the
    check sees it. A cut before the check would shorten a token past its full
    shape, and the rest of it would show. Fences:
    ``tests/unit/test_box_name_token.py`` and ``test_whoami_box_name.py``.
    """
    if value is None:
        return None
    uncut = clean_agent_name(value, max(len(value), 1))
    if (uncut is None or holds_box_token(uncut)
            or BOX_TOKEN_RUN_RE.search(_token_probe(uncut, keep_spaces=True))):
        return None
    return clean_agent_name(uncut, cap)


def host_shown(value: str | None) -> str | None:
    """BOX-ON-3. The stored host of a run, as a read shows it.

    A host that holds a box token, or its start, reads ``None``. Before
    BOX-ON-3 a box claim stored its cut box name with no token check, so this
    read-time check covers those rows with no migration. The long-run rule of
    :func:`box_name_shown` does not apply, because an agent's own host name
    can be long and is not a box name. Fence: ``tests/unit/test_box_name_token.py``.
    """
    if value is None:
        return None
    uncut = clean_agent_name(value, max(len(value), 1))
    if uncut is not None and holds_box_token(uncut):
        return None
    return value


#: The keys that MCAP-1 adds to the body and to the read.
BOX_CAPACITY_KEYS: tuple[str, ...] = (
    "mem_total_mb", "mem_free_min_15m_mb", "cpu_count", "cpu_pct", "cpu_pct_peak_15m",
    "disk_total_mb", "disk_busy_pct", "os", "host_label", "reporter_version")

#: SW-77b. The read of the machine record, for ``list_agent_machines``. A
#: pair of :data:`MCP_ROUTES`, never of :data:`BOX_WRITE_ROUTES`, so a
#: runner token gets 403 :data:`BOX_RUNNER_ONLY_CODE` on it.
BOX_MACHINES_ROUTE = "/agent-machines"
#: SW-77b. A box whose last report is older than this many seconds reads
#: ``offline: true`` (3 minutes, three missed reports of one a minute).
BOX_OFFLINE_AFTER_S = 180
#: SW-77b. The most rows that one read returns. ``truncated`` says the rest.
BOX_MACHINES_MAX = 500

# ── The limit of a box (LIMIT-1b, agent_coordination.md §3.12.20) ───────────
#
# ``limits`` of a report: the Claude capacity that a machine ran out of. Each
# value is untrusted display data of the box. The route checks each rule
# (422), the edge offers them in the input schema of ``report_box_health``,
# and the CHECK of the LIMIT-1b migration holds the shape of the column.

#: The closed kinds of a limit. ``subscription`` is a usage or rate limit of
#: the coding subscription. ``api_credits`` is an empty API balance or a
#: reached API spend limit (rule 2). FLEET-3 (task 5083, D252) adds
#: ``signed_out``: the Claude login of the machine expired, or the Metorite
#: MCP sign-in of a lane broke. It has no reset time.
BOX_LIMIT_KINDS: tuple[str, ...] = ("subscription", "api_credits", "signed_out")
#: The wire word of a paused run for each kind (``paused_limit``, rule 4).
BOX_LIMIT_PAUSE_WORDS: Mapping[str, str] = MappingProxyType({
    "subscription": "usage_limit", "api_credits": "credits_out",
    "signed_out": "signed_out"})
#: FLEET-3. The order of the wire words when more than one kind matches one
#: run: the first word wins (``limit_pause.paused_limit_sql``).
BOX_LIMIT_PAUSE_ORDER: tuple[str, ...] = ("credits_out", "signed_out", "usage_limit")
#: FLEET-3. The closed sign-ins of a ``signed_out`` item (``sign_in``): the
#: Claude login of the machine, and the Metorite MCP sign-in of a lane.
BOX_LIMIT_SIGN_INS: tuple[str, ...] = ("claude", "metorite")
#: The kind that alone takes the optional key ``sign_in``.
BOX_LIMIT_SIGNED_OUT = "signed_out"
#: The keys of one limit item. ``kind``, ``since`` and ``lanes`` are needed.
#: ``sign_in`` (FLEET-3) is optional, and only a ``signed_out`` item holds
#: it: a sorted list of distinct values of :data:`BOX_LIMIT_SIGN_INS`.
BOX_LIMIT_KEYS: tuple[str, ...] = (
    "kind", "since", "resets_at", "account_masked", "lanes", "sign_in")
#: At most this many items, each with a distinct kind. FLEET-3 raised it
#: from 2 to 3 with the third kind (migration ``agent_box_health_limits``).
BOX_LIMITS_MAX = 3
#: At most this many lanes in one item, each of 1 to this many characters.
#: A lane takes the rule of ``host_label`` (:func:`box_text_refused`).
BOX_LIMIT_LANES_MAX = 32
BOX_LIMIT_LANE_MAX = 40
#: A lane name also refuses each of these characters. An ``@`` could carry
#: an address out of the machine (rule 3), so the route and the edge refuse
#: it, and the reporter drops such a lane.
BOX_LIMIT_LANE_REFUSED = "@"


def box_lane_refused(value: str) -> bool:
    """True when the lane name *value* breaks the rule of a lane: a control
    or format character (:func:`box_text_refused`), or a character of
    :data:`BOX_LIMIT_LANE_REFUSED`. The one rule for the route and the edge."""
    return box_text_refused(value) or any(c in value for c in BOX_LIMIT_LANE_REFUSED)

#: ``since`` and ``resets_at``: an ISO time with a zone. The route also
#: parses it, so a time that the pattern takes and the calendar refuses
#: (month 13) is a 422 too. The pattern reads the same in Python and in
#: ECMAScript.
BOX_LIMIT_TIME_PATTERN = (
    r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,6})?"
    r"(?:Z|[+-][0-9]{2}:[0-9]{2})")
_BOX_LIMIT_TIME = re.compile(BOX_LIMIT_TIME_PATTERN)


def box_limit_time(value: str) -> _dt.datetime:
    """LIMIT-1b. The limit time *value* in UTC, else ``ValueError``. The shape
    of :data:`BOX_LIMIT_TIME_PATTERN` and a real date. A time near the edge
    of the calendar (``0001-01-01T00:00:00+01:00``) has no UTC time, and it
    is a ``ValueError`` too, never an ``OverflowError``. The one rule for the
    route and the edge."""
    if not _BOX_LIMIT_TIME.fullmatch(value):
        raise ValueError("a limit time is not an ISO time with a zone")
    try:
        return _dt.datetime.fromisoformat(value).astimezone(_dt.UTC)
    except OverflowError as exc:
        raise ValueError("a limit time is outside the calendar") from exc
#: ``account_masked``: one character, then ``***@``, then a domain (rule 3).
#: ASCII only, so it reads the same in Python and in ECMAScript.
BOX_ACCOUNT_MASKED_PATTERN = (
    r"[A-Za-z0-9._%+-][*]{3}@[A-Za-z0-9](?:[A-Za-z0-9.-]{0,251}[A-Za-z0-9])?")
#: Rule 6. A stored limit counts only while ``limits_at`` is at most this
#: many seconds old (30 minutes). FLEET-8 reads the account list by the same
#: bound (``accounts_at``).
BOX_LIMIT_FRESH_S = 1800

# ── The accounts of a box (FLEET-8, agent_coordination.md §3.14 F2 to F4) ───
#
# ``accounts`` of a report: the provider logins on the machine, as the
# ``hub status --json`` of claude-hub gives them. An account is keyed by the
# 12-hex hub id, never by an address (owner, answer 79b874eb, 2026-12-06).
# Each value is untrusted display data of the box. The route (422) and the
# edge both call :func:`box_accounts_ok`, and the CHECK of the FLEET-8
# migration holds the shape of the column. No key holds a token or an address.

#: The keys of one account item, in the order of the read. Fence:
#: ``tests/unit/test_agent_box_health_no_secret.py``. FORGE-W10b adds
#: ``initial`` at the end (:data:`BOX_ACCOUNT_INITIAL_PATTERN`).
BOX_ACCOUNT_KEYS: tuple[str, ...] = (
    "id", "provider", "plan", "live", "session_pct", "session_resets_at",
    "weekly_pct", "weekly_resets_at", "usage_error", "initial")
#: The keys that each item must hold. Each other key takes null.
BOX_ACCOUNT_REQUIRED: tuple[str, ...] = ("id", "provider", "live")
#: At most this many items, each with a distinct id, and at most one live.
BOX_ACCOUNTS_MAX = 8
#: The hub id of an account: exactly 12 lower-case hex characters.
BOX_ACCOUNT_ID_PATTERN = r"[0-9a-f]{12}"
#: The closed providers of an account.
BOX_ACCOUNT_PROVIDERS: tuple[str, ...] = ("claude", "codex", "gemini")
#: The plan of an account: 1 to 40 of ``A-Z a-z 0-9``, space, ``.``, ``_``
#: and ``-``. No ``@``, so an address cannot ride in it.
BOX_ACCOUNT_PLAN_PATTERN = r"[A-Za-z0-9 ._-]{1,40}"
#: The two use percents (a JSON number from 0 to :data:`BOX_PCT_MAX`) and
#: the two reset times (:func:`box_limit_time`).
BOX_ACCOUNT_PCT_KEYS: tuple[str, ...] = ("session_pct", "weekly_pct")
BOX_ACCOUNT_TIME_KEYS: tuple[str, ...] = ("session_resets_at", "weekly_resets_at")
#: The closed words of ``usage_error``. The reporter maps each hub text to
#: one word, so no free text is stored.
BOX_ACCOUNT_USAGE_ERRORS: tuple[str, ...] = (
    "signed_out", "token_expired", "renewing", "unreachable", "unavailable")
#: FORGE-W10b (task 6154, ``metorite_forge.md`` §14.2). The optional key
#: ``initial``: ONE lower-case letter or digit, the first character of the
#: address of the account. It is not a name, and it holds no domain. The page
#: draws "v…@…" from it. Old reporters send no key, and the read gives null.
BOX_ACCOUNT_INITIAL_PATTERN = r"[a-z0-9]"
_BOX_ACCOUNT_ID = re.compile(BOX_ACCOUNT_ID_PATTERN)
_BOX_ACCOUNT_PLAN = re.compile(BOX_ACCOUNT_PLAN_PATTERN)
_BOX_ACCOUNT_INITIAL = re.compile(BOX_ACCOUNT_INITIAL_PATTERN)


def _box_account_ok(item: Any) -> bool:
    """FLEET-8. True when *item* is one good account item of the wire."""
    if not isinstance(item, dict) or not set(item) <= set(BOX_ACCOUNT_KEYS):
        return False
    if any(key not in item for key in BOX_ACCOUNT_REQUIRED):
        return False
    ident, plan, error = item["id"], item.get("plan"), item.get("usage_error")
    if not isinstance(ident, str) or not _BOX_ACCOUNT_ID.fullmatch(ident):
        return False
    if item["provider"] not in BOX_ACCOUNT_PROVIDERS or not isinstance(item["live"], bool):
        return False
    if plan is not None and not (isinstance(plan, str) and _BOX_ACCOUNT_PLAN.fullmatch(plan)):
        return False
    if error is not None and error not in BOX_ACCOUNT_USAGE_ERRORS:
        return False
    initial = item.get("initial")
    if initial is not None and not (
            isinstance(initial, str) and _BOX_ACCOUNT_INITIAL.fullmatch(initial)):
        return False
    for key in BOX_ACCOUNT_PCT_KEYS:
        pct = item.get(key)
        if pct is not None and (
                isinstance(pct, bool) or not isinstance(pct, int | float)
                or (isinstance(pct, float) and not math.isfinite(pct))
                or not 0 <= pct <= BOX_PCT_MAX):
            return False
    for key in BOX_ACCOUNT_TIME_KEYS:
        when = item.get(key)
        if when is None:
            continue
        if not isinstance(when, str):
            return False
        try:
            box_limit_time(when)
        except ValueError:
            return False
    return True


def box_accounts_ok(accounts: Any) -> bool:
    """FLEET-8. The ONE rule of ``accounts`` for the route and the edge.

    ``None`` is good: the report says nothing, and the stored list stays. A
    list is good when it holds at most :data:`BOX_ACCOUNTS_MAX` items, each
    item is good (the keys of :data:`BOX_ACCOUNT_KEYS` only), each id comes
    once and at most one item is live. Anything else is bad."""
    if accounts is None:
        return True
    if not isinstance(accounts, list) or len(accounts) > BOX_ACCOUNTS_MAX:
        return False
    if not all(_box_account_ok(item) for item in accounts):
        return False
    ids = [item["id"] for item in accounts]
    return len(set(ids)) == len(ids) and sum(item["live"] for item in accounts) <= 1


#: SW-27c1. The ``detail`` of the 404 of the mark route while
#: :func:`sequence_marks_allowed` is false. The edge maps it to a fixed text.
SEQUENCE_MARKS_OFF = "sequence_marks_off"

#: SW-27c1. The fixed ``detail`` of each refusal of the sequence routes that
#: the edge maps to its own text. ONE copy: the gateway sends it, and the edge
#: matches it, so a 403 or 409 of another cause keeps its own text.
SEQUENCE_NOT_YOUR_RUN = "This number is not a number of your run."
SEQUENCE_RUN_NOT_YOURS = "The run is not your own run on this task."
SEQUENCE_MARK_FINAL = "The number is already used or released. It cannot change."


#: CIV-14b. The code of the refusal while :func:`image_upload_allowed` is
#: false: the ``detail`` of the 404 of the upload, and the ``error`` of the
#: 422 of ``attachment_ids``. The edge maps it to a fixed tool text. ONE
#: copy: the edge may not import the gateway.
IMAGE_UPLOAD_OFF = "image_upload_off"

#: CIV-14b. The most images on one question or one activity
#: (``attachment_ids``). The gateway body model and the edge schema read it.
ACTIVITY_IMAGES_MAX = 4

#: CIV-14b fix round 1. The activity types that take ``attachment_ids``. The
#: card draws the images of a question (``elicitation``) and of the line of
#: the newest ``thought`` or ``action``. A ``response`` or an ``error``
#: becomes a comment, which draws no image, and a ``prompt`` is a person's.
#: The gateway refuses every other type with 422, and the edge refuses it
#: before it sends the call.
IMAGE_ACTIVITY_TYPES: tuple[str, ...] = ("thought", "action", "elicitation")

#: CIV-14b. The largest image that a signed agent uploads: 3.75 MiB, the cap
#: of the read of IMG-3 too. The edge refuses a larger file before it sends
#: one byte, and the upload route refuses it for a signed agent.
AGENT_IMAGE_MAX_BYTES = 3_932_160

#: CIV-14b fix round 1. The ``detail`` of the 413 of a signed agent upload
#: over :data:`AGENT_IMAGE_MAX_BYTES`: of the upload route, and of the body
#: wrapper of branch 0. The edge maps it to its own text, which is not the
#: text of the budget of 10 MB for each task.
AGENT_IMAGE_TOO_LARGE = "agent_image_too_large"

#: FORGE-W6. The largest file that a signed agent attaches: 10 MiB, what a
#: member may put on one task. A copy of the gateway caps, pinned equal by
#: ``test_mcp_edge_file_upload.py``, because the edge may not import the
#: gateway.
AGENT_FILE_MAX_BYTES = 10 * 1024 * 1024

#: FORGE-W6. The ``detail`` of the 413 of a signed agent upload over
#: :data:`AGENT_FILE_MAX_BYTES`. Any other 413 of the route is the budget of
#: each task.
AGENT_FILE_TOO_LARGE = "agent_file_too_large"

#: FORGE-W6. The ``detail`` of the 429 of a signed agent upload past the bytes
#: of a day of its organization (``agent_upload_link.AGENT_BYTES_PER_DAY``).
AGENT_UPLOAD_DAY_FULL = "agent_upload_day_full"


def playbook_allowed(organization_id: object) -> bool:
    """True when ``playbook_orgs`` allows *organization_id*.

    PB-2 (D186, ``orchestration_playbook.md`` §7). The ONE reader of the flag.
    It keeps the playbook prompts dark: an organization that it refuses sees
    only the prompts it saw before. The list has the shape of
    ``agent_access_orgs`` and the same parser, and the default is empty. It
    reads the settings at each call. The caller passes the organization of the
    token row, never request input.
    """
    org = _canonical_org(organization_id)
    if org is None:
        return False
    orgs = _parse_orgs(str(get_settings().playbook_orgs or ""))
    return ALL_ORGS in orgs or org in orgs


def fleet_playbook_allowed(organization_id: object) -> bool:
    """True when BOTH ``playbook_orgs`` and ``fleet_playbook_orgs`` allow
    *organization_id*.

    FLEET-10a (``orchestration_playbook.md`` §6f). The ONE reader of
    ``fleet_playbook_orgs``. It keeps the fleet page and the prompt
    ``run_my_fleet`` dark, also for an organization that has the playbook. The
    default is empty. It reads the settings at each call. The caller passes the
    organization of the token row, never request input.
    """
    org = _canonical_org(organization_id)
    if org is None or not playbook_allowed(org):
        return False
    orgs = _parse_orgs(str(get_settings().fleet_playbook_orgs or ""))
    return ALL_ORGS in orgs or org in orgs


def forge_playbook_allowed(organization_id: object) -> bool:
    """True when BOTH ``playbook_orgs`` and ``forge_playbook_orgs`` allow
    *organization_id*.

    FORGE-2 (``metorite_forge.md`` section 14.1). The ONE reader of
    ``forge_playbook_orgs``. It keeps the topic ``foreman`` and its text in the
    prompt ``set_up_agent_team`` dark, also for an organization that has the
    playbook. The default is empty. It reads the settings at each call. The
    caller passes the organization of the token row, never request input.
    """
    org = _canonical_org(organization_id)
    if org is None or not playbook_allowed(org):
        return False
    orgs = _parse_orgs(str(get_settings().forge_playbook_orgs or ""))
    return ALL_ORGS in orgs or org in orgs


def _branded_setting(name: str, host: str, path: str) -> str:
    """The setting *name*, or ``https://<host><path>`` while it holds its default.

    AROH-3e (task 4808). The defaults name the Metorite hosts. When the setting
    still holds its default and the brand has *host*, the value comes from the
    brand. A value that the operator sets always wins. With the default brand,
    the result is the default itself. The issuer, the resource and the token
    check all read through here, so the two sides of a check agree.
    """
    settings = get_settings()
    value = str(getattr(settings, name))
    field = getattr(type(settings), "model_fields", {}).get(name)
    if field is None or value != field.default or not host:
        return value
    return f"https://{host}{path}"


def issuer() -> str:
    """The issuer, ``https://mcp.metorite.com`` by default. No trailing slash."""
    return _branded_setting("agent_issuer", _brand.current_brand().mcp_host, "").rstrip("/")


def resource() -> str:
    """The canonical resource, ``https://mcp.metorite.com/mcp`` by default."""
    return _branded_setting("agent_resource", _brand.current_brand().mcp_host, "/mcp")


def authorize_url() -> str:
    """The consent page that EA-4 builds on the control plane."""
    return _branded_setting("agent_authorize_url", _brand.current_brand().app_host, "/connect/authorize")


def token_endpoint() -> str:
    return f"{issuer()}/oauth/token"


def revocation_endpoint() -> str:
    return f"{issuer()}/oauth/revoke"


# ── PKCE (RFC 7636, S256 only) ──────────────────────────────────────────────

#: An S256 challenge is the base64url SHA-256 of the verifier, with no padding.
#: That is always 43 characters.
_CHALLENGE = re.compile(r"^[A-Za-z0-9_-]{43}$")

#: A verifier per RFC 7636 §4.1.
_VERIFIER = re.compile(r"^[A-Za-z0-9._~-]{43,128}$")

#: The one challenge method. ``plain`` is refused (OAuth 2.1).
S256 = "S256"


def is_valid_challenge(challenge: str | None) -> bool:
    return bool(challenge) and bool(_CHALLENGE.fullmatch(challenge or ""))


def is_valid_verifier(verifier: str | None) -> bool:
    return bool(verifier) and bool(_VERIFIER.fullmatch(verifier or ""))


def s256(verifier: str) -> str:
    """The S256 challenge of *verifier*."""
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


def pkce_matches(verifier: str, challenge: str) -> bool:
    """True when *verifier* is well formed and its S256 equals *challenge*."""
    if not is_valid_verifier(verifier):
        return False
    return hmac.compare_digest(s256(verifier), challenge or "")


# ── Client ID Metadata Documents ────────────────────────────────────────────

#: The longest client id or redirect URI the server reads.
MAX_URL_CHARS = 2048


def is_cimd_client_id(client_id: str | None) -> bool:
    """True when *client_id* has the shape of a Client ID Metadata Document URL.

    The rules of the CIMD draft: an ``https`` URL with a host and a path, with
    no user name, no password, no fragment and no dot segment. This server
    also refuses a query and a backslash, so one URL has one spelling.

    ⚠️ ASCII only (fix round 1). A Unicode host such as a Cyrillic look-alike
    would show on the consent screen as the verified origin of a trusted
    name. An international domain name is fine in its punycode form
    (``xn--...``), which shows as itself.
    """
    if not client_id or len(client_id) > MAX_URL_CHARS or not client_id.isascii():
        return False
    if "\\" in client_id or any(ord(c) < 0x21 or ord(c) == 0x7F for c in client_id):
        return False
    try:
        parts = urlsplit(client_id)
        _ = parts.port  # a bad port raises here
    except ValueError:
        return False
    if parts.scheme != "https" or not parts.hostname:
        return False
    if parts.username is not None or parts.password is not None:
        return False
    if parts.query or parts.fragment or "#" in client_id or "?" in client_id:
        return False
    path = parts.path
    if not path or path == "/":
        return False
    return all(seg not in (".", "..") for seg in path.split("/"))


def client_origin(client_id: str) -> str:
    """The verified origin of a CIMD client: the scheme and host of its URL.

    The server fetched the document from this origin, so this origin is what
    the consent screen may show as verified (spec §7). A name inside the
    document is only a claim. The host is always shown in ASCII (punycode),
    so a look-alike letter of another script cannot pass for a trusted name.
    """
    parts = urlsplit(client_id)
    host = ascii_host(parts.hostname or "")
    port = f":{parts.port}" if parts.port else ""
    return f"{parts.scheme}://{host}{port}"


def ascii_host(host: str) -> str:
    """*host* in ASCII. A Unicode host becomes its punycode form (IDNA).

    The validators refuse a non-ASCII URL before this runs. This is the second
    line: a host that cannot be encoded shows as ``"(invalid host)"``.
    """
    if host.isascii():
        return host
    try:
        return host.encode("idna").decode("ascii")
    except UnicodeError:
        return "(invalid host)"


# ── Redirect URIs ───────────────────────────────────────────────────────────

_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "::1", "localhost"})

#: A private-use scheme of a native app (RFC 8252 §7.1): a reverse domain
#: name, so it holds a dot, in lower case. ``com.example.app`` passes.
#: ``cursor``, ``javascript`` and ``Com.Example`` do not.
_PRIVATE_SCHEME = re.compile(r"[a-z][a-z0-9+-]*(?:\.[a-z0-9+-]+)+")


def _is_private_use_redirect(uri: str) -> bool:
    """True when *uri* is ``scheme:/path`` with a reverse-DNS *scheme*.

    RFC 8252 §7.1 gives the form with ONE slash and no authority, such as
    ``com.example.app:/oauth/callback``. Read on the RAW string, because
    ``urlsplit`` lowers the case of the scheme.
    """
    scheme, colon, rest = uri.partition(":")
    if not colon or not _PRIVATE_SCHEME.fullmatch(scheme):
        return False
    # One slash, then a path. ``scheme://...`` names an authority.
    return rest.startswith("/") and not rest.startswith("//") and len(rest) > 1


def is_allowed_redirect_uri(uri: str | None) -> bool:
    """True when *uri* may carry an authorization response.

    An ALLOW list of the three forms of RFC 8252 (EA-4a, spec §10.5), and
    nothing else:

    1. ``https``, with a host.
    2. ``http`` to a loopback host (RFC 8252 §7.3).
    3. A private-use scheme that holds a dot, as ``scheme:/path`` (§7.1).

    Never a fragment, a user name or a password. The match against the
    client's own list is a separate check, :func:`redirect_uri_matches`.
    ASCII only, for the reason :func:`is_cimd_client_id` gives.
    """
    if not uri or len(uri) > MAX_URL_CHARS or not uri.isascii():
        return False
    if any(ord(c) < 0x21 or ord(c) == 0x7F for c in uri) or "\\" in uri:
        return False
    try:
        parts = urlsplit(uri)
        port = parts.port  # a bad port raises here
    except ValueError:
        return False
    # An explicit port must be 1 to 65535. ``urlsplit`` reads ``:0`` as the
    # port 0, and a later ``if port`` reads 0 as "no port" (fix round 1).
    if port is not None and not 1 <= port <= _MAX_PORT:
        return False
    if "#" in uri or parts.username is not None or parts.password is not None:
        return False
    # The raw scheme, because ``urlsplit`` lowers its case.
    raw_scheme = uri.partition(":")[0]
    if raw_scheme == "https":
        return bool(parts.hostname)
    if raw_scheme == "http":
        return (parts.hostname or "") in _LOOPBACK_HOSTS
    return _is_private_use_redirect(uri)


def redirect_display(uri: str) -> tuple[str, bool]:
    """What the consent screen shows of *uri*, and whether it is an app.

    EA-4a, spec §10.5. For ``http`` and ``https``: ``scheme://host:port``,
    with the port of the FULL redirect URI, so a loopback client on port
    53122 shows that port. No port in the URI shows ``scheme://host``. The
    host is ASCII (:func:`ascii_host`), and an IPv6 host keeps its brackets.

    For any other scheme: ``scheme://authority``, or ``scheme:`` with no
    authority, and the second value is True, so the page adds "an app on
    this computer". ``x-evil://claude.ai/cb`` shows as
    ``x-evil://claude.ai``, never as ``claude.ai``.
    """
    parts = urlsplit(uri)
    scheme = parts.scheme
    if scheme in ("http", "https") and parts.hostname:
        host = ascii_host(parts.hostname)
        if ":" in host:
            host = f"[{host}]"
        try:
            port = parts.port
        except ValueError:
            port = None
        shown = f"{scheme}://{host}" if port is None else f"{scheme}://{host}:{port}"
        return shown, False
    if parts.netloc:
        return f"{scheme}://{parts.netloc}", True
    return f"{scheme}:", True


# ── The redirect match (EA-2c, spec §10.4, decision EA3-23) ─────────────────

#: The registered loopback hosts that accept any port, as RAW netloc strings.
#: Case and form count: ``LOCALHOST``, ``localhost.``, ``127.0.0.2`` and
#: ``[0:0:0:0:0:0:0:1]`` are not in this set, so they keep the exact match.
_LOOPBACK_NETLOCS = frozenset({"localhost", "127.0.0.1", "[::1]"})

#: A port in its one spelling: no sign, no leading zero, not ``0``. The upper
#: bound 65535 is a separate check.
_PORT = re.compile(r"[1-9][0-9]{0,4}")
_MAX_PORT = 65535


class _RawParts(NamedTuple):
    """The parts of a URI, cut by hand and never normalised.

    ``query`` and ``fragment`` keep their mark (``?``, ``#``), so a URI that
    ends in a bare ``?`` or ``#`` differs from one with no mark.
    """

    scheme: str
    netloc: str
    path: str
    query: str
    fragment: str


def _raw_parts(uri: str) -> _RawParts | None:
    """*uri* cut into its parts as RAW strings, or ``None`` with no ``://``.

    ⚠️ Not ``urlsplit``. It lowers the case of the scheme and removes a tab
    or a line break from the URL, so two different strings could compare equal.
    """
    scheme, sep, after = uri.partition("://")
    if not sep:
        return None
    end = len(after)
    for mark in "/?#":
        found = after.find(mark)
        if found != -1:
            end = min(end, found)
    netloc, rest = after[:end], after[end:]
    cut = rest.find("#")
    rest, fragment = (rest, "") if cut == -1 else (rest[:cut], rest[cut:])
    cut = rest.find("?")
    path, query = (rest, "") if cut == -1 else (rest[:cut], rest[cut:])
    return _RawParts(scheme, netloc, path, query, fragment)


def _loopback_any_port(requested: str, registered: str) -> bool:
    """True when *requested* is the loopback *registered* URI on some port.

    The four rules of spec §10.4, each on RAW strings:

    1. *registered* has the scheme ``http``, the netloc ``localhost``,
       ``127.0.0.1`` or ``[::1]`` exactly, and so no port and no user name.
    2. *requested* has the same scheme and the same path.
    3. The netloc of *requested* is the registered netloc, a colon and a
       port from 1 to 65535 with no leading zero.
    4. The two queries are identical, and neither URI has a fragment.
    """
    reg = _raw_parts(registered)
    req = _raw_parts(requested)
    if reg is None or req is None:
        return False
    # Rule 1.
    if reg.scheme != "http" or reg.netloc not in _LOOPBACK_NETLOCS:
        return False
    # Rule 2.
    if req.scheme != reg.scheme or req.path != reg.path:
        return False
    # Rule 4.
    if req.query != reg.query:
        return False
    if req.fragment or reg.fragment:
        return False
    # Rule 3.
    host, colon, port = req.netloc.rpartition(":")
    if not colon or host != reg.netloc:
        return False
    return _PORT.fullmatch(port) is not None and int(port) <= _MAX_PORT


def redirect_uri_matches(requested: str | None, registered: Iterable[object]) -> bool:
    """True when *requested* matches one URI of the client's *registered* list.

    The ONE place that compares redirect URIs (spec §10.4). The exact string
    match runs first. Then a loopback ``http`` registration with no port
    accepts any port (RFC 8252 §7.3), by :func:`_loopback_any_port`. Every
    other registration needs the exact string.

    This widens the authorize check only. ``mint_code`` stores the requested
    URI with its port, and the code spend matches that string exactly. The
    caller still runs :func:`is_allowed_redirect_uri` on *requested*.
    """
    if not isinstance(requested, str) or not requested:
        return False
    for uri in registered:
        if not isinstance(uri, str):
            continue
        if requested == uri or _loopback_any_port(requested, uri):
            return True
    return False


def redirect_host(uri: str) -> str:
    """The host a member sees on the consent screen, or the scheme for an app."""
    parts = urlsplit(uri)
    return ascii_host(parts.hostname) if parts.hostname else f"{parts.scheme}:"


# ── First-party clients (D-EA-11, spec §10.7) ───────────────────────────────


@functools.lru_cache(maxsize=16)
def _parse_first_party(raw: str) -> frozenset[str]:
    """The client ids of *raw*, each one a CIMD client id URL.

    The entries have a comma between them, and each entry loses the spaces
    around it. Nothing else changes: the case stays, so the match is exact.
    An entry that :func:`is_cimd_client_id` refuses is dropped, and so is
    ``*``. So no entry can trust more than one client. Cached on the raw value.
    """
    return frozenset(
        entry for entry in (part.strip() for part in raw.split(","))
        if entry and is_cimd_client_id(entry)
    )


def first_party_client_ids() -> frozenset[str]:
    """The parsed ``agent_first_party_client_ids``. Empty, the default, trusts no client."""
    return _parse_first_party(str(get_settings().agent_first_party_client_ids or ""))


def is_first_party(client_id: object) -> bool:
    """True when *client_id* is, string for string, an entry of the list.

    The ONE reader of ``agent_first_party_client_ids``. A self-declared
    ``client_name`` never counts, and neither does the host alone: only the
    exact client id URL, which the server fetched the document from.
    """
    return isinstance(client_id, str) and client_id in first_party_client_ids()


def first_party_redirect_allowed(client_id: str, redirect_uri: str) -> bool:
    """True when the consent page may skip for a code to *redirect_uri*.

    A narrower rule than :func:`is_allowed_redirect_uri`, for the path with no
    click (D-EA-11). The redirect must be ``https``, with a host and no user
    name or password, and at the same origin as *client_id*: the same scheme,
    the same host and the same port. So no loopback URI, no private-use
    scheme and no other host ever gets a code without the screen. The caller
    still matches *redirect_uri* against the document's list, exactly.
    """
    if not is_allowed_redirect_uri(redirect_uri) or not is_cimd_client_id(client_id):
        return False
    try:
        parts = urlsplit(redirect_uri)
        _ = parts.port  # a bad port raises here
    except ValueError:
        return False
    if redirect_uri.partition(":")[0] != "https" or not parts.hostname:
        return False
    return client_origin(redirect_uri) == client_origin(client_id)


# ── The MCP read surface (EA-3a, spec §9.5 and §10.1) ──────────────────────

#: The shape of an ``X-Actor-Via`` value, the provenance stamp of a write
#: (D-PM-36). It lives here, and ``gateway/routes/projects/core.py`` imports
#: it, because ``acb_auth`` may not import the gateway and branch 0 of
#: ``deps.get_current_user`` checks the stamp too. ONE copy.
ACTOR_VIA_PATTERN = re.compile(r"^[a-z0-9][a-z0-9:_.-]{0,63}$")

#: MCP-P1b-2 (spec §19.5, path 2). The ask of ``app_write``: it opens one
#: request that waits for the member, and runs nothing.
REQUEST_ASK_ROUTE: tuple[str, str] = ("POST", "/agent-access/apps/{app}/requests")

#: MCP-P1b-2. The wait of ``app_write``: one request of the agent's own
#: connection, held for up to ``wait_s`` seconds (EA12-4).
REQUEST_READ_ROUTE: tuple[str, str] = ("GET", "/agent-access/requests/{request_id}")

#: STU-ONE-5 (``ai_studio.md`` §6.5, task 5277). The two reads of
#: ``studio_pull``: the drafts of the caller, and one draft as a folder.
STUDIO_READ_PAIRS: frozenset[tuple[str, str]] = frozenset({
    ("GET", "/studio/packages"),
    ("GET", "/studio/packages/{package_id}/tree"),
    # STU-MCP S3a (§6.9): the state of a backup, one page of its
    # records or files, and the bytes of one file (S3a-2).
    ("GET", "/studio/packages/{package_id}/backups/{backup_id}"),
    ("GET", "/studio/packages/{package_id}/backups/{backup_id}/records"),
    ("GET", "/studio/packages/{package_id}/backups/{backup_id}/files"),
    ("GET", "/studio/packages/{package_id}/backups/{backup_id}/files/{file_id}"),
})

#: STU-ONE-5. The four writes of ``studio_check`` and ``studio_push``. The two
#: check routes write nothing, and they are writes only because each is a
#: POST. ``PUT .../tree`` saves a draft, and ``POST /studio/packages/tree``
#: makes a new private draft. STU-MCP S1 (§6.9, the amendment of D255 point 5):
#: ``POST .../versions`` is the publish of the page. ⚠️ No route of an install,
#: a share, a keep, an approval or a restore is here, and ``PUT
#: /studio/packages/{package_id}/files`` stays out too (§6.5 rules 4 and 5).
STUDIO_WRITE_PAIRS: frozenset[tuple[str, str]] = frozenset({
    ("PUT", "/studio/packages/{package_id}/tree"),
    ("POST", "/studio/packages/tree"),
    ("POST", "/studio/packages/{package_id}/tree/check"),
    ("POST", "/studio/folder/check"),
    ("POST", "/studio/packages/{package_id}/versions"),
    # STU-MCP S3a (§6.9): it copies the data of the app, and changes none of it.
    ("POST", "/studio/packages/{package_id}/backups"),
    # STU-MCP S3b-1: it stages records for a migration, and changes no live one.
    ("POST", "/studio/packages/{package_id}/backups/{backup_id}/import"),
    # STU-MCP S3c: it puts the app back to a backup, after a backup of now.
    ("POST", "/studio/packages/{package_id}/backups/{backup_id}/restore"),
})

#: STU-ONE-5 (§6.5 rule 11). Every pair of the three Studio folder tools.
#: Branch 0 (``deps._claim_call``) refuses each pair here unless the scopes
#: of the connection row hold :data:`STUDIO_WRITE`, a read too. A write here
#: needs :data:`STUDIO_WRITE` IN PLACE of ``projects:write``. Fence:
#: ``tests/unit/test_mcp_edge_studio_folder.py``.
STUDIO_ROUTES: frozenset[tuple[str, str]] = STUDIO_READ_PAIRS | STUDIO_WRITE_PAIRS

#: STU-MCP S1. The pairs of :data:`STUDIO_ROUTES` that change the live version.
STUDIO_PUBLISH_PAIRS: frozenset[tuple[str, str]] = frozenset({
    ("POST", "/studio/packages/{package_id}/versions"),
})

#: STU-MCP S3a. The pairs of :data:`STUDIO_ROUTES` that give the records of an
#: app to the agent. A grant of :data:`STUDIO_WRITE` never named the data.
STUDIO_DATA_PAIRS: frozenset[tuple[str, str]] = frozenset({
    ("POST", "/studio/packages/{package_id}/backups"),
    ("GET", "/studio/packages/{package_id}/backups/{backup_id}"),
    ("GET", "/studio/packages/{package_id}/backups/{backup_id}/records"),
    ("GET", "/studio/packages/{package_id}/backups/{backup_id}/files"),
    ("GET", "/studio/packages/{package_id}/backups/{backup_id}/files/{file_id}"),
    ("POST", "/studio/packages/{package_id}/backups/{backup_id}/import"),
    ("POST", "/studio/packages/{package_id}/backups/{backup_id}/restore"),
})


def studio_scope_of(pair: tuple[str, str | None]) -> str | None:
    """The scope that branch 0 asks for on *pair*: :data:`STUDIO_RELEASE` for
    :data:`STUDIO_PUBLISH_PAIRS` and :data:`STUDIO_DATA_PAIRS`,
    :data:`STUDIO_WRITE` for each other pair of
    :data:`STUDIO_ROUTES`, and ``None`` for a pair of no Studio tool."""
    if pair in STUDIO_PUBLISH_PAIRS or pair in STUDIO_DATA_PAIRS:
        return STUDIO_RELEASE
    return STUDIO_WRITE if pair in STUDIO_ROUTES else None


#: The write pairs of the MCP edge (EA-6a, EA3-29). A subset of
#: :data:`MCP_ROUTES`, and no pair here is a GET. Branch 0 admits a method
#: other than GET only for one of these pairs, and only with the writes flag,
#: ``projects:write`` on the connection, a fresh nonce and room under the cap.
#: EA-6d adds the task create, the route of ``create_task``. The PATCH serves
#: ``set_task_status`` and ``update_task``.
#: EA-12a adds the three POST pairs of the agent runs (spec §12.1). They
#: share the cap of EA3-30 (EA12-13).
#: EA-6c adds the comment POST, the route of ``add_comment`` (EA3-35).
#: EA-6b adds the claim, the route of ``claim_task`` (EA3-34).
#: EA-6g adds the archive request, the route of ``request_task_archive``
#: (EA3-40). ⚠️ The approval route ``POST
#: /projects/agent-runs/{run_id}/archive-approval`` and ``POST
#: /projects/tasks/{task_id}/archive`` stay OUT of both sets: only the
#: member archives, and branch 0 refuses a signed request to either.
#: EA-6h adds the agent delete, the route of ``delete_task`` (EA3-51). It
#: is the ONE destructive pair. The route refuses it unless the member's
#: switch is on, and it checks the version and the exact title. ⚠️ The plain
#: ``DELETE /projects/tasks/{task_id}`` stays OUT of both sets.
#: WS-55 MCP-G2 adds two pairs. The ``PUT`` of the assignees is the route of
#: ``set_assignees``, the first ``PUT`` of the set. The task move is the route
#: of the ``parent_task_id`` of ``update_task``, and the route refuses a
#: signed move to another project.
#: WS-55 MCP-G1 adds four pairs. The node POST and PATCH are the routes of
#: ``create_project`` and ``update_project``, and the routes refuse a lead, a
#: kind and each setting of a signed agent. The move preview and the move are
#: the routes of ``preview_move_tasks`` and ``move_tasks``. The preview writes
#: nothing, and it is a write pair only because it is a POST. ⚠️ The grant
#: routes, the node move and the node archive stay OUT of both sets.
#: WS-55 MCP-G15 adds the outside decision, the route of
#: ``record_outside_decision``. An agent records a decision that its member
#: made outside Metorite, on its OWN awaiting run. It writes an agent
#: ``response`` and never a ``prompt``, and it refuses a typed request.
#: SW-25 adds no write route: `add_task_link` takes the types `relates_to`
#: and `affects` and a `note` over the SW-16a POST. The route checks both
#: ends. Its one read, ``GET /projects/affects-notes``, is in MCP_ROUTES.
#: SW-16a adds the link pair: the POST and the DELETE of a task link, the
#: routes of ``add_task_link`` and ``remove_task_link``. The route checks that
#: the member sees BOTH tasks. SW-16b owns the write fence for these routes.
#: SP-8a adds the ``PUT`` of the epic contract, the route of the
#: ``epic_contract`` block of ``update_task``. It replaces the whole contract,
#: and the route refuses a task that is not an epic.
#: WS-55 MCP-G9 adds the PATCH and the DELETE of one comment, the routes of
#: ``update_comment`` and ``delete_comment``. For a signed agent the route
#: changes only a comment that the member wrote AND whose ``meta.via`` is the
#: stamp of this client, on a task in the reach of the connection. Any other
#: comment gets 403 or 404 (``activities._load_agent_comment``).
#: ⚠️ WS-39 TPL-1a keeps the template save and the apply OFF this set. Both
#: are class C in the chat manifest, and rule 2 refuses a class C pair. An MCP
#: write of a template comes later, with a preview and a confirm step, as
#: ``move_tasks`` has (EA3-53).
#: Fence: ``tests/unit/test_mcp_edge_coverage.py`` (rules 1 and 2) and
#: ``tests/unit/test_mcp_edge_comment_edit_r8.py``.
#: WS-39 LP-1a adds the POST of a project update, the route of
#: ``post_project_update``. The route needs the right of a task write on the
#: project, so a pinned connection posts only inside its pin.
#: Fence: ``tests/unit/test_mcp_edge_coverage.py`` (rules 1 and 2).
#: WS-MCP SW-23 adds the report of a Check, the route of ``report_check``.
#: It records one run. A pass moves the task to done only under the rule of
#: a status move (the caller sees the task, the version holds, and no live
#: run of another session holds it). ``open`` and ``cannot_run`` never move
#: the task. It answers 404 while ``agent_task_checks_enabled`` is off. HIGH
#: tier from the start (identity of who may close a task).
#: Fence: ``tests/unit/test_task_check_r8.py`` and the coverage fence.
#: MCP-P1b-2 (spec §19.5) adds the ask of ``app_write``,
#: :data:`REQUEST_ASK_ROUTE`. It opens a request and runs nothing.
#: WS-MCP SW-114 adds the POST of the children of a run, the route of
#: ``report_subagent``. It writes or ends one child run under an open run of
#: the caller's member and connection, at most 20 open children for each run.
#: The GET of the children stays OFF both sets. Fence:
#: ``tests/unit/test_agent_child_runs_r8.py`` and the coverage fence.
#: WS-MCP SW-116 adds the POST of the jobs of a run, the route of
#: ``report_job``. It writes or moves one job, a child run with a job kind,
#: under an open run of the caller's member and connection, at most 20 open
#: jobs for each run. Fence: ``tests/unit/test_agent_run_jobs_r8.py`` and the
#: coverage fence.
#: CIV-14b (spec §12.9) adds the upload of a file to a task, the route of
#: ``upload_task_image``. For a signed agent the route takes only a png,
#: jpeg, gif or webp image of at most :data:`AGENT_IMAGE_MAX_BYTES`, and only
#: for an organization of :func:`image_upload_allowed`. FORGE-W6: for an
#: organization of :func:`file_upload_allowed` it also takes a file of the
#: closed list ``acb_common.file_probe``, of at most
#: :data:`AGENT_FILE_MAX_BYTES` (``attach_task_file``). The route keeps its
#: own visibility check, advisory lock and budget of 10 MB for each task. The
#: author takes the image off again in the Files tab of the task, through
#: ``DELETE /projects/tasks/{task_id}/attachments/{attachment_id}``. That
#: DELETE stays OFF both sets. Fences: ``test_mcp_upload_image_tenant_r8.py``
#: and the coverage fence.
MCP_WRITE_ROUTES: frozenset[tuple[str, str]] = frozenset({
    ("POST", "/projects/nodes"),
    ("PATCH", "/projects/nodes/{project_id}"),
    ("POST", "/projects/tasks/move/preview"),
    ("POST", "/projects/tasks/move"),
    # MCP-G28b (task 2541): `update_tasks` sends its whole call here as ONE
    # signed write. It costs N rows and ceil(N/50) calls (`rows_of_write`).
    ("POST", "/projects/tasks/batch"),
    ("PATCH", "/projects/tasks/{task_id}"),
    ("PUT", "/projects/tasks/{task_id}/assignees"),
    ("POST", "/projects/tasks/{task_id}/move"),
    ("POST", "/projects/tasks/{task_id}/refs"),
    # SW-16a: `add_task_link` and `remove_task_link`.
    ("POST", "/projects/tasks/{task_id}/links"),
    ("DELETE", "/projects/tasks/{task_id}/links/{link_id}"),
    # SP-8a: the `epic_contract` block of `update_task`. It replaces the
    # whole contract of an epic. The gateway refuses a task that is not an
    # epic (422), and a pinned connection reaches only the epics of its pin.
    ("PUT", "/projects/tasks/{task_id}/epic-contract"),
    ("POST", "/projects/tasks"),
    ("POST", "/projects/tasks/{task_id}/comments"),
    # MCP-G9: `update_comment` and `delete_comment`, own client only.
    ("PATCH", "/projects/comments/{activity_id}"),
    ("DELETE", "/projects/comments/{activity_id}"),
    ("POST", "/projects/tasks/{task_id}/claim"),
    ("POST", "/projects/tasks/{task_id}/agent-runs"),
    ("POST", "/projects/agent-runs/{run_id}/activities"),
    ("POST", "/projects/agent-runs/{run_id}/finish"),
    # EA-14a: the holder gives a task up. The route of ``release_task``.
    ("POST", "/projects/agent-runs/{run_id}/release"),
    # MCP-G15: the decision a member made outside Metorite.
    ("POST", "/projects/agent-runs/{run_id}/outside-decision"),
    # WS-MCP SW-114: `report_subagent`. A start or a stop of one sub-agent
    # under an open run of the same member and connection. Class X in the
    # chat manifest: only a signed agent sends it, and a person gets 422.
    ("POST", "/projects/agent-runs/{run_id}/children"),
    # WS-MCP SW-116: `report_job`. One report of an external job under an
    # open run of the same member and connection. Class X in the chat
    # manifest: only a signed agent sends it, and a person gets 422.
    ("POST", "/projects/agent-runs/{run_id}/jobs"),
    # WS-MCP SW-108b-1: `dispatch_task`. The orchestrator records a task that
    # it gives out from its own open run. Class X in the chat manifest: only
    # a signed agent sends it, and a person gets 403. Dark behind
    # AGENT_DISPATCH_RECORD_ORGS, which the gateway and the edge both read,
    # and AGENT_MAP_ORGS, which only the gateway reads.
    ("POST", "/projects/agent-runs/{run_id}/dispatches"),
    # FORGE-STEER: `report_session_reach`. The program that started a session
    # says how to reach it, for its own open run. Class X in the chat
    # manifest: only a signed agent sends it, and a person gets 403. Dark
    # behind FORGE_STEER_ORGS, which the gateway and the edge both read.
    ("POST", "/projects/agent-runs/{run_id}/reach"),
    # WS-MCP SW-32: `set_run_plan`. It replaces the plan of the agent's own
    # run, and it writes one `action` activity as a heartbeat.
    ("PUT", "/projects/agent-runs/{run_id}/plan"),
    ("POST", "/projects/tasks/{task_id}/archive-request"),
    ("POST", "/projects/tasks/{task_id}/agent-delete"),
    # WS-39 LP-1a: `post_project_update`. The route needs the right of a task
    # write on the project, and it answers 404 while PROJECTS_UPDATES_ORGS
    # does not hold the org.
    ("POST", "/projects/nodes/{project_id}/updates"),
    # WS-MCP SW-23: `report_check`. A pass closes the task only when the
    # caller may move it. It answers 404 while the Check flag is off.
    ("POST", "/projects/tasks/{task_id}/check-result"),
    # WS-MCP SW-27b: `reserve_number`. One atomic statement gives the next
    # number of a project sequence (SW-27a). The route reads the agent's
    # reach through `resolve_visibility`, so a pinned connection reserves only
    # in its pins. Each call burns a number, so the write cap counts it.
    ("POST", "/projects/nodes/{project_id}/sequences/{name}/reserve"),
    # WS-MCP SW-27c1: `mark_number`. The agent marks a number of its OWN run
    # `used` or `released` (`checks.own_run`). Dark behind
    # `sequence_marks_orgs` (`sequence_marks_allowed`).
    ("POST", "/projects/reservations/{reservation_id}/mark"),
    # MCP-P1b-2 (spec §19.5, AD-4): the ask of `app_write`. It opens one
    # request for the member and runs nothing. Branch 0 takes any `<app>:write`
    # here (`request_write_scope`), and the route checks the app of its path.
    REQUEST_ASK_ROUTE,
    # CIV-14b: `upload_task_image`. One image, multipart. The route checks
    # the first bytes against the type and refuses an SVG for every caller.
    ("POST", "/projects/tasks/{task_id}/attachments"),
    # WS-MCP SW-77a: `report_box_health`, the heartbeat of a box. It needs
    # `box:runner` on a box connection, in place of `projects:write`
    # (`BOX_WRITE_ROUTES`).
    ("POST", BOX_HEALTH_ROUTE),
    # FORGE-4a: the call of the Foreman. It needs `box:runner` on a box
    # connection too. No MCP tool sends it (`metorite_forge.md` §4.2).
    ("POST", FOREMAN_SYNC_ROUTE),
    # SRV-5a: the work log of the sessions of a machine. It needs `box:runner`
    # on a box connection too. No MCP tool sends it, and no pair of this set
    # reads the log (`metorite_forge.md` §23.5 E).
    ("POST", FOREMAN_LOG_ROUTE),
    # STU-ONE-5 (ai_studio.md §6.5): `studio_push` and `studio_check`. They
    # need `studio:write` in place of `projects:write` (`STUDIO_ROUTES`). The
    # two check routes write nothing. No route publishes, installs or shares.
    *STUDIO_WRITE_PAIRS,
})

#: SW-77a. The pairs of :data:`MCP_WRITE_ROUTES` that a box runner sends, each
#: with the box scope that it needs IN PLACE of ``projects:write``. Branch 0
#: (``deps._claim_call``) admits such a pair only for a connection of
#: credential ``box`` that holds the scope, else the coded 403
#: :data:`BOX_ONLY_CODE`. A connection that holds a box scope reaches no other
#: pair (:data:`BOX_RUNNER_ONLY_CODE`). The route checks the box stamp and the
#: scope again. Fence: ``tests/unit/test_agent_box_health_r8.py``.
BOX_WRITE_ROUTES: Mapping[tuple[str, str], str] = MappingProxyType({
    ("POST", BOX_HEALTH_ROUTE): BOX_RUNNER,
    ("POST", FOREMAN_SYNC_ROUTE): BOX_RUNNER,
    ("POST", FOREMAN_LOG_ROUTE): BOX_RUNNER,
})

#: FORGE-W12a. The GET pairs of :data:`MCP_ROUTES` that a box runner reads,
#: each with the box scope that it needs. Branch 0 (``deps._claim_call``)
#: admits such a pair only for a connection of credential ``box`` that holds
#: the scope, else the coded 403 :data:`BOX_ONLY_CODE`. A read takes no nonce
#: and no cap. The route checks the box stamp and the scope again. Fence:
#: ``tests/unit/test_foreman_map_door_r8.py``.
BOX_READ_ROUTES: Mapping[tuple[str, str], str] = MappingProxyType({
    ("GET", FOREMAN_MAP_ROUTE): BOX_RUNNER,
})

#: The ONE allowlist of the MCP edge (EA3-6). Each pair is a method and the
#: full FastAPI route template. Branch 0 of ``deps.get_current_user`` refuses
#: every other pair, and the edge client reads this set before it sends a
#: request. EA-3 listed the GET routes of the seven read tools (§9.1). EA-6a
#: adds the references read and the two write pairs of
#: :data:`MCP_WRITE_ROUTES` (§9.2). EA-12a adds the three GET pairs of the
#: agent runs (§12.1). EA-6h adds the read of the member's switch, which the
#: edge sends at ``tools/list``. ⚠️ Its ``PUT`` stays out: only the member
#: sets the switch. Fence: ``tests/unit/test_mcp_edge_coverage.py``.
MCP_ROUTES: frozenset[tuple[str, str]] = frozenset({
    ("GET", "/auth/me"),
    ("GET", "/auth/me/agent-access"),
    ("GET", "/projects/tree"),
    ("GET", "/projects/nodes/{project_id}"),
    ("GET", "/projects/nodes/{project_id}/statuses"),
    ("GET", "/projects/nodes/{project_id}/types"),
    ("GET", "/projects/nodes/{project_id}/fields"),
    ("GET", "/projects/nodes/{project_id}/tags"),
    ("GET", "/projects/tasks"),
    # MCP-G19a: the counts of `board_stats`, over the same scope as the list.
    ("GET", "/projects/tasks/stats"),
    # SW-68a: the plan order of `my_work`. The answer holds ids, counts and
    # `labels`: the number and title of the VISIBLE blockers, for the chat. The
    # edge ignores `labels`, and a hidden blocker is never named.
    ("GET", "/projects/plan/order"),
    # SW-45: the free tasks of the member's own apps, for `my_work`. A read. It
    # answers no rows while `AGENT_CLAIM_SCOPE_MODES` is off for the org.
    ("GET", "/projects/my/own-app-free"),
    # LBB-2 (engineering_practice.md §7b.2): the open PRs to land of the
    # caller, for the `land_your_pr` rows of `my_work`. A read. It answers no
    # rows while both claim gate flags are off for the org.
    ("GET", "/projects/agent-work/landing"),
    # MCP-G21: the members that `set_assignees` would accept, for `list_members`.
    ("GET", "/projects/assignable-members"),
    # SP-12: the order of work under one goal, epic or project, for `get_plan`.
    # A read. The route narrows by the pin, and counts a hidden slice without a name.
    ("GET", "/projects/plan/analysis"),
    ("GET", "/projects/tasks/{task_id}"),
    ("GET", "/projects/tasks/{task_id}/relations"),
    ("GET", "/projects/tasks/{task_id}/timeline"),
    ("GET", "/projects/tasks/{task_id}/refs"),
    # MCP-G18: the metadata of the files on a task, for `get_task_context`.
    # The row also holds a cookie URL, which the edge never returns.
    ("GET", "/projects/tasks/{task_id}/attachments"),
    # IMG-3 (projects_ai_chat.md §30.4, owner answer 2026-11-07): the bytes
    # of one file, for `get_attachment`. The route checks only that the file
    # hangs off SOME task that the member can see. So the tool first finds
    # the id in the list of THIS task, and sends no bytes call otherwise.
    ("GET", "/projects/attachments/{attachment_id}/{filename}"),
    ("GET", "/projects/search"),
    # WS-SF SF-2 (software_factory.md §3.2): `find_similar_tasks`. A read. For
    # an agent the route embeds nothing (AD-11): a text search runs the exact
    # and the lexical layers, and a search by a task reads its stored vector.
    # It answers 404 with SIMILAR_TASKS_OFF while SIMILAR_TASKS_ORGS leaves the
    # org out.
    ("GET", "/projects/search/similar"),
    ("GET", "/projects/tasks/{task_id}/agent-runs"),
    ("GET", "/projects/agent-runs"),
    ("GET", "/projects/agent-runs/{run_id}"),
    # WS-MCP SW-31a (agent_coordination.md SW-31): the org's guidance for a
    # task, and the refs for `my_work`. Both answer 404 while
    # `AGENT_GUIDANCE_ORGS` does not hold the org. The save and the history
    # stay OFF the edge: only a member writes guidance.
    ("GET", "/agent-guidance/tasks/{task_id}"),
    ("GET", "/agent-guidance/refs"),
    # MCP-P1a (spec §19.4 and §19.5): the two list routes of the app door,
    # for `list_apps` and `describe_app`. They hold no data of an app.
    ("GET", "/agent-access/apps"),
    ("GET", "/agent-access/apps/{app}"),
    # MCP-P1b-2 (spec §19.5, "The new pairs"): the wait of `app_write`. The
    # route gives an agent only a request of its own connection (AD-16). The
    # list `GET /agent-access/requests` and the decision stay OFF the edge.
    REQUEST_READ_ROUTE,
    # WS-39 LP-1a: `list_project_updates`, newest first. It answers 404 while
    # PROJECTS_UPDATES_ORGS does not hold the org.
    ("GET", "/projects/nodes/{project_id}/updates"),
    # WS-39 TPL-1a: `list_templates`. It answers 404 while
    # `PROJECTS_TEMPLATES_ORGS` does not hold the org.
    ("GET", "/projects/templates"),
    # WS-MCP SW-25: the unread affects notes of the tasks that `my_work`
    # holds. A read. BOTH ends pass the visibility clause of the member, and
    # the route never marks a note read.
    ("GET", "/projects/affects-notes"),
    # WS-MCP SW-113 (agent_coordination.md §3.12.7 rule 12): `get_agent_map`.
    # The edge sends `shape=map` only. The route answers 404 while
    # `AGENTS_VIEW_ORGS` or `AGENT_MAP_ORGS` does not hold the org, and for a
    # project that the member cannot see.
    ("GET", "/projects/agents/overview"),
    # WS-KG KG-8 (knowledge_graph.md §9, Q3): `search_company` and
    # `get_entity`, the card mode of `resolve_name` (D-FIND-3). Each source
    # runs as the member, so the member's visibility decides each record. The
    # edge keeps the records of the apps that the connection's scopes open
    # (`search_apps_open`, MCP-Q7). `/search/names` answers 404 while
    # `FIND_ORGS` leaves the org out, and gives no card while
    # `GRAPH_SEARCH_ORGS` does.
    ("GET", "/search/company"),
    ("GET", "/search/names"),
    # WS-MCP SW-77b (agent_coordination.md SW-77b): `list_agent_machines`. The
    # route answers 404 while `AGENT_BOX_HEALTH_ORGS` leaves the org out. A
    # member reads the boxes of the member's own connections, and a holder of
    # `data:org:read` reads every box of the org. A runner token gets 403.
    ("GET", BOX_MACHINES_ROUTE),
    # FORGE-W12a (metorite_forge.md §4.2): the read of the Foreman screen, for
    # a box token with box:runner only (`BOX_READ_ROUTES`). No MCP tool. The
    # route answers 404 while `AGENT_BOX_HEALTH_ORGS`, `AGENTS_VIEW_ORGS` or
    # `AGENT_MAP_ORGS` leaves the org out.
    ("GET", FOREMAN_MAP_ROUTE),
    # STU-ONE-5 (ai_studio.md §6.5): the two reads of `studio_pull`. Each
    # needs `studio:write` at branch 0 (`STUDIO_ROUTES`). Only the owner of a
    # draft reads its folder, and the route answers 404 while
    # `studio_folder_allowed` leaves the org out.
    *STUDIO_READ_PAIRS,
    *MCP_WRITE_ROUTES,
})

#: IMG-3. The file name in the path of the bytes route. The route ignores
#: it (the stored name wins), so the shape only keeps the path plain: the
#: characters of the upload rule (``_safe_name``), 1 to 120 of them, no
#: ``/``, no ``\\``, no ``..``, no control character, and no dot or space
#: first. The edge sends a stand-in name for a stored name of another shape.
ATTACHMENT_FILENAME_PATTERN = r"(?!.*\.\.)[A-Za-z0-9_-][A-Za-z0-9._ -]{0,119}"

#: SW-27b. The name of a project sequence in the reserve path. The same rule
#: as the CHECK of migration 477 and ``NAME_RE`` of the route: a lowercase
#: letter, then up to 39 lowercase letters, digits, ``_`` or ``-``.
SEQUENCE_NAME_PATTERN = r"[a-z][a-z0-9_-]{0,39}"

#: WS-MCP SW-114c. The run of the children path: a run id, or the word
#: ``session`` (``agent_runs.CHILD_SESSION_RUN``). The edge sends the word
#: when ``report_subagent`` names no run.
CHILD_RUN_PATH_PATTERN = rf"(?:{app_manifests.UUID_PATTERN}|session)"

#: The path parameters of a pair of :data:`MCP_ROUTES` that are not ids, each
#: with its pattern (MCP-P1a). The edge client refuses every other value.
MCP_PATH_SHAPES: Mapping[tuple[str, str], Mapping[str, str]] = MappingProxyType({
    ("GET", "/agent-access/apps/{app}"): MappingProxyType(
        {"app": app_manifests.APP_ID_PATTERN}),
    REQUEST_ASK_ROUTE: MappingProxyType({"app": app_manifests.APP_ID_PATTERN}),
    ("GET", "/projects/attachments/{attachment_id}/{filename}"): MappingProxyType(
        {"filename": ATTACHMENT_FILENAME_PATTERN}),
    ("POST", "/projects/nodes/{project_id}/sequences/{name}/reserve"): MappingProxyType(
        {"name": SEQUENCE_NAME_PATTERN}),
    # WS-MCP SW-114c: `report_subagent` with no run_id sends the word
    # `session`. The gateway then takes the newest open run of the caller's
    # member, connection and signed MCP session key, else the one 404.
    ("POST", "/projects/agent-runs/{run_id}/children"): MappingProxyType(
        {"run_id": CHILD_RUN_PATH_PATTERN}),
})

# ── The app door (MCP-P1a, spec §19.3 to §19.7) ─────────────────────────────

#: WS-39 LP-1a. The ``detail`` of the 404 of the two update routes while
#: ``PROJECTS_UPDATES_ORGS`` does not hold the org. The gateway sends it and
#: the edge maps it to a tool text that says the feature is off. ONE copy:
#: the gateway may not be imported by the edge.
PROJECT_UPDATES_OFF = "Project updates are off for this organization."

#: WS-SF SF-2. The ``detail`` of the 404 of ``GET /projects/search/similar``
#: while ``SIMILAR_TASKS_ORGS`` does not hold the org. The gateway sends it, and
#: the edge and the chat tool map it to a text that says the feature is off.
#: ONE copy: the gateway may not be imported by the edge.
SIMILAR_TASKS_OFF = "Similar tasks are off for this organization."

#: The ``detail`` of the 403 of a door call for an app that the door flag
#: does not name (§19.6). The edge maps it to a fixed tool error.
APP_OFF_CODE = "app_off"

#: AD-18. The ``detail`` of the 403 of a door write of class B or C that is
#: not a proposal and carries no approval that branch 0 can spend: no
#: ``X-Agent-Approval``, a request that the member has not decided, or a
#: request that this member and connection do not hold. Never a 401, so the
#: client keeps its token.
APPROVAL_REQUIRED_CODE = "approval_required"

#: MCP-P1b-2 (AD-6, §19.12). The ``detail`` of the 409 of a spend whose call
#: is not the approved call: another body, path, query or ``If-Match``. The
#: request stays approved, so the right call can still spend it.
APPROVAL_MISMATCH_CODE = "approval_mismatch"

#: MCP-P1b-2 (AD-6). The ``detail`` of the 409 of a spend of a request that
#: is spent, declined or expired. Nothing changes. The agent asks again.
APPROVAL_USED_CODE = "approval_used"

#: MCP-P1b-2 (§19.4). The code of a door write that waits for the member
#: while the approval path is off for the organization: the runs flag of
#: §12.1 is off, or ``APP_REQUESTS_ORGS`` does not hold the organization.
REQUESTS_OFF_CODE = "requests_off"

#: AD-19. The code of an op that can cause mail to leave Metorite. It waits
#: for ``AGENT_DOOR_SENDS`` of MCP-P2b, so it fails closed until then.
SENDS_OFF_CODE = "sends_off"

#: AD-13. A connection makes at most :data:`DOOR_READ_CAP` door reads in
#: :data:`DOOR_READ_WINDOW_S` seconds. Branch 0 counts in the tenant Redis
#: wrapper, under :data:`DOOR_READ_NAMESPACE`, and the next read gets 429.
DOOR_READ_CAP = 300
DOOR_READ_WINDOW_S = 600
DOOR_READ_NAMESPACE = "agent_door_reads"


#: The code of a door change that waits for the writes flag of EA3-29.
DOOR_WRITES_OFF_CODE = "writes_off"


def door_available(door: app_manifests.DoorOp) -> tuple[bool, str | None]:
    """``(available, code)`` of a door op, by the rules that the edge and the
    gateway share (MCP-P1a, MCP-P1b-2). The ONE copy: ``describe_app`` on
    both sides and the ask of the gateway read it.

    * A proposal or a write needs the writes flag, :data:`DOOR_WRITES_OFF_CODE`.
    * A write that waits for the member (``asks`` is ``each_call``) needs the
      approval path. An op that can send mail is off until MCP-P2b
      (:data:`SENDS_OFF_CODE`, AD-19). The runs flag of §12.1 must be on
      (:data:`REQUESTS_OFF_CODE`). The gateway also reads
      ``APP_REQUESTS_ORGS`` for the organization, with the same code.
    * A read is available.
    """
    if door.kind != "read" and not writes_enabled():
        return False, DOOR_WRITES_OFF_CODE
    if door.asks != "never":
        if door.route.sends:
            return False, SENDS_OFF_CODE
        if not runs_enabled():
            return False, REQUESTS_OFF_CODE
    return True, None


def request_write_scope(scopes: Iterable[str]) -> str | None:
    """The write scope that branch 0 checks for the ask of ``app_write``
    (:data:`REQUEST_ASK_ROUTE`, AD-4): the first ``<app>:write`` of a door
    app that the door flag serves and that *scopes* hold, or ``None``. The
    route then checks the app of its path."""
    held = frozenset(scopes)
    for app in app_manifests.APPS:
        if (app.write_scope in app.scopes and app.write_scope in held
                and door_serves(app.id)):
            return app.write_scope
    return None


def door_route(pair: tuple[str, str | None]) -> app_manifests.DoorOp | None:
    """The door op of one ``(method, template)``, or ``None`` (AD-3).

    The door pairs come from the manifests (``app_manifests.door_routes``),
    never from a hand list. No pair is a door pair and a pair of
    :data:`MCP_ROUTES` at once (``tests/unit/test_app_door_coverage.py``).
    """
    return app_manifests.door_route(pair)


def path_shapes(method: str, template: str) -> Mapping[str, str]:
    """The pattern of each path parameter of a pair that is not an id: the
    ``path_shapes`` of a door row, or :data:`MCP_PATH_SHAPES`. Empty when
    each parameter is an id."""
    door = door_route((method, template))
    if door is not None:
        return dict(door.route.path_shapes)
    return MCP_PATH_SHAPES.get((method, template), {})

#: The cap of EA3-30, MCP-G20 and MCP-G28a (D209). Branch 0 counts in the
#: tenant Redis wrapper, and a write past a counter gets 429. The constants
#: here are the DEFAULTS. The settings ``AGENT_WRITE_CAP``,
#: ``AGENT_WRITE_ROW_CAP`` and ``AGENT_WRITE_WINDOW_S`` set the live values,
#: and the readers below are the one source of them.
#:
#: The cap has two counters, per connection, both with the window of
#: :func:`write_window_s`, counted from the first count of each counter.
#: The CALL counter (:func:`write_cap`, under :data:`WRITE_CAP_NAMESPACE`)
#: counts one for a signed write with no batch key. The writes that carry
#: one batch key count one call for each :data:`WRITE_ROWS_PER_CALL` rows,
#: and not one call each. The ROW counter (:func:`write_row_cap`, under
#: :data:`WRITE_ROW_CAP_NAMESPACE`) counts one for each signed write. So a
#: batch of 50 rows costs 1 call and 50 rows, and a single write costs 1
#: call and 1 row.
WRITE_CAP = 120
WRITE_WINDOW_S = 600
WRITE_CAP_NAMESPACE = "agent_writes"
#: MCP-G28a. The default of ``AGENT_WRITE_ROW_CAP``.
WRITE_ROW_CAP = 5000
WRITE_ROW_CAP_NAMESPACE = "agent_write_rows"
#: MCP-G28a. The rows of one batch key, under this namespace and the
#: connection. Each :data:`WRITE_ROWS_PER_CALL` rows of one key cost one
#: more call, so a key that the edge used again never escapes the call
#: counter.
WRITE_BATCH_NAMESPACE = "agent_write_batch"
#: MCP-G28a. The most rows of one write call. The edge refuses a larger
#: ``update_tasks`` call before any request (``tools.MAX_BULK_UPDATES`` is
#: this value), and branch 0 counts one more call for each further
#: :data:`WRITE_ROWS_PER_CALL` rows of one batch key.
WRITE_ROWS_PER_CALL = 50
#: The details of the two 429 answers of the cap. The edge reads the detail
#: to name the counter that refused, and never sends the detail.
WRITE_CAP_DETAIL = "Too many write calls from this connection. Wait a few minutes."
WRITE_ROW_CAP_DETAIL = "Too many changed rows from this connection. Wait a few minutes."


def _positive(value: object, default: int) -> int:
    """*value* as a whole number of 1 or more, else *default* (MCP-G20)."""
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        return default
    return value


def write_cap() -> int:
    """The write calls that one connection makes in one window (MCP-G20,
    MCP-G28a).

    ``agent_write_cap``, or :data:`WRITE_CAP` for a value below 1. Branch 0
    reads it at each write, and the edge names it in each write tool. A
    bulk call counts as one call for each :data:`WRITE_ROWS_PER_CALL` rows.
    """
    return _positive(get_settings().agent_write_cap, WRITE_CAP)


def write_row_cap() -> int:
    """The rows that one connection changes in one window (MCP-G28a, D209).

    ``agent_write_row_cap``, or :data:`WRITE_ROW_CAP` for a value below 1.
    Each signed write is one row. Branch 0 reads it at each write, and the
    edge names it in each write tool.
    """
    return _positive(get_settings().agent_write_row_cap, WRITE_ROW_CAP)


#: MCP-G28e (task 4124). The bulk move and its preview. While
#: :func:`move_rows_enabled` is on, branch 0 counts the rows of a move from its
#: body (:func:`rows_of_write`).
MOVE_TASKS_PAIR = ("POST", "/projects/tasks/move")
MOVE_PREVIEW_PAIR = ("POST", "/projects/tasks/move/preview")
#: MCP-G28b (task 2541, owner 2026-12-09). The one batch path of a set of
#: tasks. Branch 0 always counts its rows from its body, with no flag
#: (:func:`rows_of_write`).
BATCH_TASKS_PAIR = ("POST", "/projects/tasks/batch")


def move_rows_enabled() -> bool:
    """True when ``agent_write_move_rows`` is on (MCP-G28e, task 4124). The
    one reader of the flag. It is off by default, because it tightens the
    live row cap of each connection."""
    return bool(get_settings().agent_write_move_rows)


def _distinct_ids(body: bytes, key: str, item_key: str | None = None) -> int:
    """The count of distinct, non-blank ids of the list *key* of the signed
    JSON *body*, at least 1. With *item_key* each entry is an object, and its
    id is that key. A body of another shape is 1."""
    try:
        parsed = json.loads(body)
    except (ValueError, UnicodeDecodeError):
        return 1
    entries = parsed.get(key) if isinstance(parsed, dict) else None
    if not isinstance(entries, list):
        return 1
    if item_key is not None:
        entries = [e.get(item_key) if isinstance(e, dict) else None for e in entries]
        distinct = {i.strip().lower() for i in entries if isinstance(i, str) and i.strip()}
    else:
        distinct = {i.strip() for i in entries if isinstance(i, str) and i.strip()}
    return max(len(distinct), 1)


def rows_of_write(pair: tuple[str, str | None], body: bytes) -> int:
    """The rows that one signed write costs on the row counter (MCP-G28e,
    MCP-G28b).

    :data:`BATCH_TASKS_PAIR` is always 1 row for each distinct, non-blank
    ``task_id`` of its ``items``, in lower case, as the route compares them
    (MCP-G28b, no flag). So the call costs N rows and ceil(N/50) calls. A
    body with no such id is 1 row, and the route refuses it later.

    For each other pair, while :func:`move_rows_enabled` is off, every write
    is 1 row, as before. While it is on:

    * :data:`MOVE_TASKS_PAIR` is 1 row for each distinct, non-blank id of
      ``task_ids`` in the body, the same ids that the route's ``dedupe_ids``
      keeps. The subtasks that a move carries are not counted, because branch
      0 cannot see them before the move. A body that is not a JSON object
      with a list ``task_ids``, or that names no id, is 1 row. The route
      refuses that body later.
    * :data:`MOVE_PREVIEW_PAIR` is 0 rows. It changes nothing, so it pays only
      its call.
    * Every other write is 1 row.

    The body is the signed body that branch 0 read, so a caller cannot send
    one count and another body.
    """
    if pair == BATCH_TASKS_PAIR:
        return _distinct_ids(body, "items", "task_id")
    if not move_rows_enabled():
        return 1
    if pair == MOVE_PREVIEW_PAIR:
        return 0
    if pair != MOVE_TASKS_PAIR:
        return 1
    return _distinct_ids(body, "task_ids")


def write_window_s() -> int:
    """The seconds of one window of the cap (MCP-G20).

    ``agent_write_window_s``, or :data:`WRITE_WINDOW_S` for a value below 1.
    """
    return _positive(get_settings().agent_write_window_s, WRITE_WINDOW_S)


#: MCP-G17f (spec §5.5, task 4032). The longest grace window of a refresh
#: token, in seconds. A longer window lets a stolen refresh token live too
#: long after its own client spent it. The recorded collisions were 2 s
#: apart, so 60 s covers them with room to spare.
REFRESH_REUSE_GRACE_MAX_S = 60


def refresh_reuse_grace_s() -> int:
    """The grace window of a spent refresh token, in seconds (MCP-G17f).

    The ONE reader of ``agent_refresh_reuse_grace_s``. A value that is not a
    whole number, or is below 1, gives 0, and 0 turns the window off. A value
    above :data:`REFRESH_REUSE_GRACE_MAX_S` gives that cap. The token store
    reads it at each rotation (``agent_tokens`` rule 5).
    """
    value = get_settings().agent_refresh_reuse_grace_s
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        return 0
    return min(value, REFRESH_REUSE_GRACE_MAX_S)


#: EA-13a (spec §12.2 item 1, EA3-47). The longest ``<slug>`` of a client
#: stamp, and the endings of a CIMD path segment that name no client.
CLIENT_SLUG_MAX = 24
_SLUG_ENDINGS = ("-client-metadata", "-metadata")
_SLUG_JUNK = re.compile(r"[^a-z0-9-]+")


def client_slug(client_id: str | None) -> str:
    """The ``<slug>`` of a CIMD client id, or ``""`` (EA3-47).

    The last path segment in lower case. A ``.json`` end goes first, then a
    ``-client-metadata`` or ``-metadata`` end. Each run of characters other
    than ``[a-z0-9-]`` becomes one ``-``, and the slug keeps at most
    :data:`CLIENT_SLUG_MAX` characters. A client id that is not a CIMD URL
    (a dynamic registration) gives ``""``.
    ``https://claude.ai/oauth/claude-code-client-metadata`` gives
    ``claude-code``.
    """
    if not client_id or not is_cimd_client_id(client_id):
        return ""
    segment = urlsplit(client_id).path.rstrip("/").rsplit("/", 1)[-1].lower()
    segment = segment.removesuffix(".json")
    for ending in _SLUG_ENDINGS:
        if segment.endswith(ending):
            segment = segment.removesuffix(ending)
            break
    segment = _SLUG_JUNK.sub("-", segment).strip("-")
    return segment[:CLIENT_SLUG_MAX].rstrip("-")


#: EA-19b (spec §10.9 question 6). The ``credential`` of a box connection,
#: its ``client_id``, and the longest ``<slug>`` of its stamp.
BOX_CREDENTIAL = "box"
BOX_CLIENT_ID = "urn:metorite:box"
BOX_SLUG_MAX = 40
#: The start of each box stamp. It keeps ``mcp:``, so a header from a person
#: that names a box stamp starts branch 0 and fails the HMAC (§10.9 q. 1).
BOX_STAMP_PREFIX = "mcp:box:"
_BOX_LABEL = re.compile(r"(?P<slug>.+)-[0-9a-f]{8}")
_BOX_HEX = re.compile(r"[0-9a-f]{8}")
#: BOX-ON-3 review P0. The start of a box token in a slug: ``mbt_`` folds to
#: ``mbt-``. The label of a stamp whose slug holds it reads ``Box``. The
#: frontend ``clientName`` holds the same rule, and the case file
#: ``tests/fixtures/agent_client_names.json`` fences both.
_BOX_SLUG_TOKEN = re.compile(r"mbt-[a-z0-9-]{8}")


def box_slug(name: str | None) -> str:
    """The ``<slug>`` of a box name (EA-19b, spec §10.9 question 1).

    The name in lower case. Each run of characters other than ``[a-z0-9-]``
    becomes one ``-``, a ``-`` at either end goes, and the slug keeps at most
    :data:`BOX_SLUG_MAX` characters. A name with no such character gives
    ``""``.
    """
    slug = _SLUG_JUNK.sub("-", (name or "").lower()).strip("-")
    return slug[:BOX_SLUG_MAX].rstrip("-")


def _box_stamp(connection_id: str | None, client_name: str | None) -> str:
    """``mcp:box:<slug>-<8 hex>``, else ``mcp:box:<8 hex>``, else ``""``.

    ``<8 hex>`` is the start of the canonical connection id, so two boxes of
    one name stay apart. A stamp that does not fully match
    :data:`ACTOR_VIA_PATTERN` falls back to the short form. A connection id
    that is not a UUID gives ``""``, which branch 0 refuses.
    """
    try:
        short = str(uuid.UUID(str(connection_id or "")))[:8]
    except ValueError:
        return ""
    # BOX-ON-3 review P0: a name that holds a box token, or its start, gives
    # no slug, so the stamp (and the label "Box <slug>") never shows a part of
    # it. No real box name holds ``mbt_`` and 8 token characters, so no other
    # box's stamp changes. A box whose name holds a token gets a new stamp:
    # its open runs keep the old one, so they stop matching it and wait for
    # the sweep. That cost falls only on a box that showed a secret.
    slug = "" if client_name and holds_box_token(client_name) else box_slug(client_name)
    if slug:
        stamp = f"{BOX_STAMP_PREFIX}{slug}-{short}"
        if ACTOR_VIA_PATTERN.fullmatch(stamp):
            return stamp
    return f"{BOX_STAMP_PREFIX}{short}"


def actor_via_for(
    client_origin: str | None,
    *,
    client_id: str | None,
    credential: str | None = None,
    connection_id: str | None = None,
    client_name: str | None = None,
) -> str:
    """The ``X-Actor-Via`` stamp of a connection (spec §10.1, §12.2 item 1).

    EA-19b (spec §10.9 question 1). For *credential* ``box`` the stamp is
    ``mcp:box:<slug>-<8 hex>`` (:func:`_box_stamp`), from *client_name* (the
    box name) and *connection_id*. The origin and the client id do not
    count then. Every other credential, and the defaults, give the stamp
    below, as before. An OAuth connection whose origin host is ``box`` gets
    the hash stamp, so it can never read as a box.

    EA-13a (EA3-47): ``mcp:<host>:<slug>``, where ``<host>`` is the
    lower-case ASCII host of *client_origin* and ``<slug>`` is
    :func:`client_slug` of *client_id*, the connection's own client id. The
    slug counts only when the client id is at that same host. Claude Code
    gives ``mcp:claude.ai:claude-code``.

    The fallbacks, in order. With no slug, or a stamp that does not match
    :data:`ACTOR_VIA_PATTERN`, the host stamp ``mcp:<host>`` (the stamp of
    every connection before EA-13a). When that does not match either, the
    first 16 hex characters of the SHA-256 of the origin. An empty origin
    gives ``""``, which matches no pattern, so branch 0 refuses it (step 7).

    *client_id* is keyword-only and has no default, so a caller names it.
    ``client_id=None`` gives the legacy host stamp. When the row's client id
    gives a slug, branch 0 and the open-run read of
    ``routes/projects/agent_runs.py`` refuse that host stamp (H-356). When it
    gives no slug (a DCR client, a client id that is not a URL, an IPv6 host,
    or a client id at another host), ``mcp:<host>`` IS the row's stamp, and
    both accept it. The label of an old row reads it, through
    :data:`CLIENT_LABELS`.
    """
    if credential == BOX_CREDENTIAL:
        return _box_stamp(connection_id, client_name)
    origin = (client_origin or "").strip()
    if not origin:
        return ""
    try:
        host = (urlsplit(origin).hostname or "").lower()
    except ValueError:
        host = ""
    # EA-19b: the host `box` is the namespace of the box stamps.
    host_ok = bool(host) and host.isascii() and host != "box"
    # An IPv6 host has colons of its own, so a slug after it could not be
    # read back. Such a host keeps the host stamp (EA-13a fix round 1).
    slug = client_slug(client_id) if host_ok and ":" not in host else ""
    if slug and ascii_host(urlsplit(client_id or "").hostname or "").lower() == host:
        stamp = f"mcp:{host}:{slug}"
        if ACTOR_VIA_PATTERN.fullmatch(stamp):
            return stamp
    stamp = f"mcp:{host}"
    if host_ok and ACTOR_VIA_PATTERN.fullmatch(stamp):
        return stamp
    return "mcp:" + hashlib.sha256(origin.encode("utf-8")).hexdigest()[:16]


#: EA-13a (spec §12.2 item 1, EA3-45). The ONE curated name of a client
#: stamp, keyed by the stamp without ``mcp:``. The map ``CLIENT_LABELS`` of
#: ``app/projects/lib/agentRuns.ts`` mirrors it, key for key, and
#: ``tests/fixtures/agent_client_names.json`` holds both. A pytest and a
#: vitest test read that file, so the two cannot drift.
#:
#: ⚠️ The self-declared ``client_name`` of a metadata document never names a
#: client alone. Any host can publish a document that says "Claude Code".
CLIENT_LABELS: Mapping[str, str] = MappingProxyType({
    "claude.ai:claude-code": "Claude Code",
    # The legacy host stamp. It is true for every client on that host.
    "claude.ai": "Claude",
})


def client_label(via: str | None) -> str:
    """The name of a client stamp, for a person to read (EA3-45).

    A known stamp reads its label. Else the label of its host, else the host
    itself, so ``mcp:evil.example:claude-code`` reads ``evil.example``. An
    empty value reads ``"Agent"``.

    A body with more than one colon is an IPv6 host stamp, because
    :func:`actor_via_for` adds no slug to an IPv6 host. It reads whole.

    EA-19b: a box stamp ``mcp:box:<slug>-<8 hex>`` reads ``Box <slug>``. The
    short form ``mcp:box:<8 hex>`` reads ``Box``.
    """
    raw = (via or "").strip().lower()
    if raw.startswith(BOX_STAMP_PREFIX):
        tail = raw.removeprefix(BOX_STAMP_PREFIX)
        named = _BOX_LABEL.fullmatch(tail)
        slug = named.group("slug") if named is not None else tail
        if _BOX_SLUG_TOKEN.search(slug):
            # BOX-ON-3 review P0: a stamp made before the fix from a name that
            # held a token. Its slug shows no part of it.
            return "Box"
        if named is not None:
            return f"Box {slug}"
        return "Box" if not tail or _BOX_HEX.fullmatch(tail) else f"Box {tail}"
    body = raw.removeprefix("mcp:")
    host = body if body.count(":") > 1 else body.split(":", 1)[0]
    return CLIENT_LABELS.get(body) or CLIENT_LABELS.get(host) or host or "Agent"


def client_host(via: str | None) -> str:
    """The host of a client stamp, for the run pill ``<client> · <host>``
    (EA-13d). ``mcp:claude.ai:claude-code`` gives ``claude.ai``. An empty
    value gives ``""``. An IPv6 host stamp reads whole, as in
    :func:`client_label`. The host is the part that the gateway verified when
    the member connected the client, so it is the part that no client names for
    itself. A box stamp (EA-19b) gives ``box``.
    """
    body = (via or "").strip().lower().removeprefix("mcp:")
    return body if body.count(":") > 1 else body.split(":", 1)[0]


def authorization_redirect(redirect_uri: str, params: Mapping[str, str | None]) -> str:
    """*redirect_uri* with *params* added to its query (RFC 6749 §4.1.2).

    A parameter with the value ``None`` is left out. The query that the
    redirect URI already holds stays, in front of the new parameters.
    """
    parts = urlsplit(redirect_uri)
    query = parse_qsl(parts.query, keep_blank_values=True)
    query += [(k, v) for k, v in params.items() if v is not None]
    return urlunsplit(
        (parts.scheme, parts.netloc, parts.path, urlencode(query), ""))


__all__ = [
    "ACTIVITY_IMAGES_MAX",
    "ACTOR_VIA_PATTERN",
    "AGENT_FILE_MAX_BYTES",
    "AGENT_FILE_TOO_LARGE",
    "AGENT_IMAGE_MAX_BYTES",
    "AGENT_IMAGE_TOO_LARGE",
    "AGENT_UPLOAD_DAY_FULL",
    "ALL_ORGS",
    "APPROVAL_MISMATCH_CODE",
    "APPROVAL_REQUIRED_CODE",
    "APPROVAL_USED_CODE",
    "APP_OFF_CODE",
    "APP_SCOPES",
    "ATTACHMENT_FILENAME_PATTERN",
    "BOX_ACCOUNT_STATES",
    "BOX_CLIENT_ID",
    "BOX_COUNT_MAX",
    "BOX_CREDENTIAL",
    "BOX_HEALTH_ROUTE",
    "BOX_IDLE_KEYS",
    "BOX_IDLE_LEAF_KEYS",
    "BOX_LEASE_KINDS_MAX",
    "BOX_LEASE_KIND_PATTERN",
    "BOX_LOAD_MAX",
    "BOX_MB_MAX",
    "BOX_NOTE_CONTROL",
    "BOX_NOTE_MAX",
    "BOX_ONLY_CODE",
    "BOX_QUOTA_STATES",
    "BOX_READ_ROUTES",
    "BOX_RUNNER",
    "BOX_RUNNER_ALONE",
    "BOX_RUNNER_ONLY_CODE",
    "BOX_SCOPES",
    "BOX_SESSIONS_MAX",
    "BOX_SIGN_IN_STATES",
    "BOX_SLUG_MAX",
    "BOX_STAMP_PREFIX",
    "BOX_WRITE_ROUTES",
    "CARD_KINDS",
    "CARD_KIND_APPS",
    "CLIENT_LABELS",
    "CLIENT_SLUG_MAX",
    "CONTEXT_READ",
    "DOOR_READ_CAP",
    "DOOR_READ_NAMESPACE",
    "DOOR_READ_WINDOW_S",
    "DOOR_WRITES_OFF_CODE",
    "FIXED_RESOURCE_SCOPES",
    "FOREMAN_AGENTS_MAX",
    "FOREMAN_FOLDERS_MAX",
    "FOREMAN_FOLDER_LABEL_MAX",
    "FOREMAN_INSTANCE_PATTERN",
    "FOREMAN_JOBS_MAX",
    "FOREMAN_LOG_BATCHES_MAX",
    "FOREMAN_LOG_BATCH_BYTES",
    "FOREMAN_LOG_BODY_BYTES",
    "FOREMAN_LOG_CATCH_UP_S",
    "FOREMAN_LOG_COUNT_MAX",
    "FOREMAN_LOG_LINES_MAX",
    "FOREMAN_LOG_OFF_WAIT_S",
    "FOREMAN_LOG_ROUTE",
    "FOREMAN_LOG_SAID_MAX",
    "FOREMAN_LOG_WAIT_S",
    "FOREMAN_MACHINE_PATTERN",
    "FOREMAN_MAP_ROUTE",
    "FOREMAN_ORDERS_MAX",
    "FOREMAN_SYNC_ROUTE",
    "FOREMAN_VERSION_MAX",
    "FOREMAN_WAIT_S",
    "IMAGE_ACTIVITY_TYPES",
    "IMAGE_UPLOAD_OFF",
    "MAX_SCOPE_CHARS",
    "MAX_URL_CHARS",
    "MCP_PATH_SHAPES",
    "MCP_ROUTES",
    "MCP_WRITE_ROUTES",
    "NAME_KIND_APPS",
    "OFFLINE_ACCESS",
    "OPT_IN_SCOPES",
    "PROJECTS_READ",
    "PROJECTS_WRITE",
    "PROJECT_UPDATES_OFF",
    "READ_SCOPES",
    "REQUESTS_OFF_CODE",
    "REQUEST_ASK_ROUTE",
    "REQUEST_READ_ROUTE",
    "RESOURCE_SCOPES",
    "S256",
    "SEARCH_APP_DOORS",
    "SEARCH_APP_KEYS",
    "SEARCH_TASKS_APP",
    "SENDS_OFF_CODE",
    "SEQUENCE_MARKS_OFF",
    "SEQUENCE_MARK_FINAL",
    "SEQUENCE_NOT_YOUR_RUN",
    "SEQUENCE_RUN_NOT_YOURS",
    "SIMILAR_TASKS_OFF",
    "STUDIO_DATA_PAIRS",
    "STUDIO_PUBLISH_PAIRS",
    "STUDIO_READ_PAIRS",
    "STUDIO_RELEASE",
    "STUDIO_ROUTES",
    "STUDIO_WRITE",
    "STUDIO_WRITE_PAIRS",
    "SUPPORTED_SCOPES",
    "UPDATE_CLI_KEYS",
    "UPDATE_ORDER_KEYS",
    "WRITES_DISABLED_CODE",
    "WRITE_BATCH_NAMESPACE",
    "WRITE_CAP",
    "WRITE_CAP_DETAIL",
    "WRITE_CAP_NAMESPACE",
    "WRITE_ROWS_PER_CALL",
    "WRITE_ROW_CAP",
    "WRITE_ROW_CAP_DETAIL",
    "WRITE_ROW_CAP_NAMESPACE",
    "WRITE_WINDOW_S",
    "actor_via_for",
    "advertised_resource_scopes",
    "advertised_scopes",
    "agent_review_enabled",
    "allowed_orgs",
    "ascii_host",
    "authorization_redirect",
    "authorize_url",
    "box_health_allowed",
    "box_scope_string",
    "box_scopes_in",
    "box_slug",
    "box_tokens_enabled",
    "client_host",
    "client_label",
    "client_origin",
    "client_slug",
    "covered_by",
    "covered_scopes",
    "default_resource_scopes",
    "door_apps",
    "door_available",
    "door_route",
    "door_serves",
    "effective_scopes",
    "enabled",
    "file_upload_allowed",
    "file_upload_any",
    "fleet_playbook_allowed",
    "foreman_map_allowed",
    "forge_log_allowed",
    "forge_playbook_allowed",
    "granted_scope",
    "image_upload_allowed",
    "is_allowed_redirect_uri",
    "is_cimd_client_id",
    "is_valid_challenge",
    "is_valid_verifier",
    "issuer",
    "mcp_2026_enabled",
    "mcp_sessions_enabled",
    "mcp_tools_hint_enabled",
    "mint_scope",
    "name_kinds_open",
    "org_allowed",
    "parse_box_scope",
    "parse_scope",
    "path_shapes",
    "pkce_matches",
    "playbook_allowed",
    "protocol_allowed",
    "read_only",
    "redirect_display",
    "redirect_host",
    "redirect_uri_matches",
    "request_write_scope",
    "resource",
    "resources_allowed",
    "revocation_endpoint",
    "runs_enabled",
    "s256",
    "scope_holds",
    "scope_string",
    "search_apps_open",
    "search_left_out",
    "sequence_marks_allowed",
    "studio_folder_allowed",
    "studio_folder_on",
    "studio_handover_allowed",
    "studio_handover_any",
    "studio_large_push_allowed",
    "studio_large_push_any",
    "studio_migrate_allowed",
    "studio_publish_allowed",
    "studio_publish_on",
    "studio_scope_of",
    "task_checks_enabled",
    "token_endpoint",
    "write_cap",
    "write_row_cap",
    "write_window_s",
    "writes_enabled",
]
