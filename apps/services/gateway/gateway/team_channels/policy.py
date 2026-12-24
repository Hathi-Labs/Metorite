"""The policy of a team channel: its checks and its store (FO-43b, task 5512).

Spec: ``project-docs/specs/whatsapp_assistant_channel.md`` §19.3 FO-43b, and
``project-docs/specs/front_office_apps.md`` §2.7 rules 1 and 2. Migration 649
(``team_channel_policies``).

This module is the ONE writer of ``team_channel_policies``. The admin routes
of ``routes/admin/team_channel_policy.py`` call it, and the gate of a group
write (``routes/admin/_common.assert_group_rule_gate``) reads it.

Rules that must stay true:

* Each read and write runs in the caller's tenant session. Each statement
  names the bound org beside RLS, not instead of it. No function takes an
  org from its arguments (R5, A10).
* A save checks the body first (:func:`check_group_subject`,
  :func:`check_scope`, :func:`check_actions`). Then :func:`save_policy`
  locks the ``org_group`` row ``FOR NO KEY UPDATE`` (A11), checks limit (a)
  through :func:`~gateway.team_channels.group_read.bound_group_read`, and
  writes one upsert. Each refusal is a :class:`PolicyError`, a 422.
* The closed list of actions holds ``create_task`` only (FO-43c-2a, Q-F).
  A save that names it needs ``projects`` in ``scope.apps``
  (:data:`ACTION_APPS`). A new name comes with no migration.
* A CRM field is a core field of the kind only (A9): a field of the record
  model, and not a field of ``MirrorFields`` or a projected field.
* A policy row does not turn the answers of Mira on. Only :func:`set_answers_on`
  does (FO-71b part 5, migration 838), and its caller has the confirmed notice.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from acb_auth.permissions import normalize_grant_subject
from sqlalchemy import text

from gateway.team_channels.group_read import GROUP_PREFIX, bound_group_read, group_slug
from gateway.team_channels.store import _BOUND_ORG, TeamChannelError, _channel_uuid

#: The apps that a policy may name (A1).
APPS: tuple[str, ...] = ("projects", "crm")

#: The CRM record kinds that a policy may name. They are the keys of
#: ``routes/crm/core.ENTITIES``, and the names that the ``entity`` argument of
#: ``crm_get_record`` takes. A mirrored module is not a kind in FO-43b.
CRM_KINDS: tuple[str, ...] = ("leads", "deals", "contacts", "organizations")

#: The title of each kind. ``Entity`` has no title field, so this map is the
#: one answer. CH-TEAM-1b reads it, and it keeps no copy.
TITLE_FIELDS: dict[str, tuple[str, ...]] = {
    "leads": ("lead_name",),
    "deals": ("name",),
    "contacts": ("first_name", "last_name"),
    "organizations": ("name",),
}

#: The action that makes a task in the personal project of the asker
#: (FO-43c-2a, rule 3a). The write parks for the asker in My Day.
CREATE_TASK = "create_task"

#: The actions that a policy may allow (A2, Q-F).
ACTIONS: tuple[str, ...] = (CREATE_TASK,)

#: The app that each action needs in ``scope.apps``. A save refuses an
#: action whose app the scope does not name, and the read rule
#: (``read_scope.channel_read_scope``) gives no such action to a run.
ACTION_APPS: dict[str, str] = {CREATE_TASK: "projects"}

#: The keys of ``scope`` (A1).
SCOPE_KEYS: tuple[str, ...] = ("apps", "projects", "crm_kinds", "fields")

#: The most items in one list of a policy.
MAX_ITEMS = 200

#: The row locks of the ``org_group`` row of a bound group (A5, A11).
#:
#: * ``save``: a policy save. ``FOR NO KEY UPDATE`` waits for each other lock
#:   here, so a member write or a delete cannot pass the gate while a save
#:   that binds the group is open.
#: * ``member``: a member add or remove. Many can run at once.
#: * ``delete``: a group delete.
#:
#: The gate takes its lock after the org row lock of ``ORG_RULE_LOCKS``. The
#: save takes no org row lock, so the two orders make no cycle.
GROUP_LOCKS: dict[str, str] = {
    "save": " FOR NO KEY UPDATE",
    "member": " FOR SHARE",
    "delete": " FOR UPDATE",
}


class PolicyError(TeamChannelError):
    """A save that the policy rules refuse. The route answers 422.

    ``code`` names the rule, and the message names the part.
    """


@dataclass(frozen=True)
class Policy:
    """One row of ``team_channel_policies``, as the bound session reads it."""

    channel_id: str
    group_subject: str
    scope: dict[str, Any]
    actions: tuple[str, ...]
    updated_by: str
    created_at: Any
    updated_at: Any

    def as_dict(self) -> dict[str, Any]:
        return {
            "channel_id": self.channel_id,
            "group_subject": self.group_subject,
            "scope": self.scope,
            "actions": list(self.actions),
            "updated_by": self.updated_by,
            "created_at": _iso(self.created_at),
            "updated_at": _iso(self.updated_at),
        }


def _iso(value: Any) -> Any:
    return value.isoformat() if hasattr(value, "isoformat") else value


# ── The checks of the body (pure) ───────────────────────────────────────────


def check_group_subject(raw: Any) -> str:
    """The folded ``group:<slug>`` of *raw*, or a :class:`PolicyError`.

    ``normalize_grant_subject`` runs first. Then only the group form passes:
    ``org``, an email address and ``group:`` with no slug are refused.
    """
    if not isinstance(raw, str):
        raise PolicyError("bad_group", "group_subject must be a 'group:<slug>' string.")
    try:
        subject = normalize_grant_subject(raw)
    except ValueError as exc:
        raise PolicyError("bad_group", str(exc)) from exc
    if not subject.startswith(GROUP_PREFIX) or not group_slug(subject):
        raise PolicyError("bad_group", f"'{raw}' is not a group. A channel binds 'group:<slug>'.")
    return subject


def crm_core_fields(kind: str) -> frozenset[str]:
    """The core fields of one CRM kind (A9).

    A field of the record model of the kind (``Entity.model``), less the
    fields of ``MirrorFields`` (``custom``, ``ext_*``) and less each projected
    field (``Entity.joined_columns``, such as ``organization_name`` of a deal).
    """
    from gateway.routes.crm.core import ENTITIES, MirrorFields

    entity = ENTITIES[kind]
    projected = {name for name, _expr in entity.joined_columns}
    return frozenset(
        set(entity.model.model_fields) - set(MirrorFields.model_fields) - projected
    )


def _string_list(scope: dict[str, Any], key: str) -> list[str]:
    """``scope[key]`` as a list of strings, unique, in the order given."""
    value = scope[key]
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise PolicyError("bad_scope", f"scope.{key} must be a list of strings.")
    if len(value) > MAX_ITEMS:
        raise PolicyError("bad_scope", f"scope.{key} holds more than {MAX_ITEMS} items.")
    out: list[str] = []
    for item in value:
        if item not in out:
            out.append(item)
    return out


def check_scope(raw: Any) -> dict[str, Any]:  # noqa: C901 - one branch per rule
    """The stored form of *raw*, or a :class:`PolicyError` (A1, A8, A9).

    The empty object passes, and it reads nothing.
    """
    if not isinstance(raw, dict):
        raise PolicyError("bad_scope", "scope must be a JSON object.")
    unknown = sorted(set(raw) - set(SCOPE_KEYS))
    if unknown:
        raise PolicyError("bad_scope", f"Unknown scope key(s): {unknown}.")
    out: dict[str, Any] = {}
    apps: list[str] = []
    if "apps" in raw:
        apps = _string_list(raw, "apps")
        bad = [a for a in apps if a not in APPS]
        if bad:
            raise PolicyError("bad_scope", f"Unknown app(s): {bad}.")
        out["apps"] = apps
    if "projects" in raw:
        if "projects" not in apps:
            raise PolicyError("bad_scope", "scope.projects needs 'projects' in scope.apps.")
        projects: list[str] = []
        for item in _string_list(raw, "projects"):
            pid = _channel_uuid(item)
            if pid is None:
                raise PolicyError("bad_scope", f"'{item}' is not a project id.")
            if pid not in projects:
                projects.append(pid)
        out["projects"] = projects
    kinds: list[str] = []
    if "crm_kinds" in raw:
        if "crm" not in apps:
            raise PolicyError("bad_scope", "scope.crm_kinds needs 'crm' in scope.apps.")
        kinds = _string_list(raw, "crm_kinds")
        bad = [k for k in kinds if k not in CRM_KINDS]
        if bad:
            raise PolicyError("bad_scope", f"Unknown record kind(s): {bad}.")
        out["crm_kinds"] = kinds
    if "fields" in raw:
        fields = raw["fields"]
        if not isinstance(fields, dict):
            raise PolicyError("bad_scope", "scope.fields must be an object.")
        clean: dict[str, list[str]] = {}
        for kind in fields:
            if kind not in CRM_KINDS:
                raise PolicyError("bad_scope", f"Unknown record kind '{kind}' in scope.fields.")
            if kind not in kinds:
                raise PolicyError(
                    "bad_scope", f"scope.fields names '{kind}', which scope.crm_kinds does not.")
            names = _string_list(fields, kind)
            core = crm_core_fields(kind)
            bad = [n for n in names if n not in core]
            if bad:
                raise PolicyError(
                    "bad_scope", f"Not a core field of {kind}: {bad}.")
            clean[kind] = names
        out["fields"] = clean
    return out


def action_allowed(action: str, scope: Any) -> bool:
    """True when *action* is on :data:`ACTIONS` and *scope* names its app.

    *scope* is the stored scope of a policy. A scope that is not an object
    names no app, so the action fails closed.
    """
    if action not in ACTIONS:
        return False
    apps = scope.get("apps") if isinstance(scope, dict) else None
    return isinstance(apps, list) and ACTION_APPS.get(action) in apps


def check_actions(raw: Any, scope: Any = None) -> list[str]:
    """The stored form of *raw*, or a :class:`PolicyError` (A2, Q-F).

    Each value must be on the closed list :data:`ACTIONS`. Each action also
    needs its app (:data:`ACTION_APPS`) in ``scope.apps`` of *scope*, the
    checked scope of the same save. No scope names no app, so a name fails.
    """
    if not isinstance(raw, list) or not all(isinstance(v, str) for v in raw):
        raise PolicyError("bad_actions", "actions must be a list of strings.")
    if len(raw) > MAX_ITEMS:
        raise PolicyError("bad_actions", f"actions holds more than {MAX_ITEMS} items.")
    bad = [a for a in raw if a not in ACTIONS]
    if bad:
        raise PolicyError("bad_actions", f"Unknown action(s): {bad}.")
    for action in dict.fromkeys(raw):
        if not action_allowed(action, scope):
            raise PolicyError(
                "bad_actions",
                f"The action '{action}' needs '{ACTION_APPS[action]}' in scope.apps.")
    return list(dict.fromkeys(raw))


# ── The store ───────────────────────────────────────────────────────────────

_GROUP_LOCK_SQL = f"""
SELECT id::text AS id
  FROM org_group
 WHERE organization_id = {_BOUND_ORG}
   AND slug = :slug
"""

_COLUMNS = """
channel_id::text AS channel_id, group_subject, scope, actions, updated_by,
created_at, updated_at
"""

_READ_SQL = f"""
SELECT {_COLUMNS}
  FROM team_channel_policies
 WHERE organization_id = {_BOUND_ORG}
   AND channel_id = CAST(:cid AS uuid)
"""

_UPSERT_SQL = f"""
INSERT INTO team_channel_policies
       (organization_id, channel_id, group_subject, scope, actions, updated_by)
VALUES ({_BOUND_ORG}, CAST(:cid AS uuid), :subject, CAST(:scope AS jsonb),
        CAST(:actions AS text[]), :by)
ON CONFLICT (organization_id, channel_id) DO UPDATE
   SET group_subject = EXCLUDED.group_subject,
       scope = EXCLUDED.scope,
       actions = EXCLUDED.actions,
       updated_by = EXCLUDED.updated_by,
       updated_at = now()
RETURNING {_COLUMNS}
"""

_DELETE_SQL = f"""
DELETE FROM team_channel_policies
 WHERE organization_id = {_BOUND_ORG}
   AND channel_id = CAST(:cid AS uuid)
RETURNING channel_id::text AS channel_id
"""

#: ``clock_timestamp()``: the time of the write itself. A time of the start of
#: the transaction could be older than a link that committed in between.
_ANSWERS_SQL = f"""
UPDATE team_channel_policies
   SET answers_on_at = clock_timestamp()
 WHERE organization_id = {_BOUND_ORG}
   AND channel_id = CAST(:cid AS uuid)
RETURNING channel_id
"""

#: The titles of the ACTIVE channels whose policy binds one group.
_BOUND_TITLES_SQL = f"""
SELECT c.title
  FROM team_channel_policies p
  JOIN team_channels c
    ON c.organization_id = p.organization_id
   AND c.id = p.channel_id
 WHERE p.organization_id = {_BOUND_ORG}
   AND p.group_subject = :subject
   AND c.state = 'active'
 ORDER BY c.title, c.id
"""

#: The projects among *ids* that the visibility of a group admits.
_VISIBLE_PROJECTS_SQL = """
SELECT p.id::text AS id
  FROM pm_projects p
 WHERE p.organization_id = CAST(:vis_org AS uuid)
   AND p.id = ANY(CAST(:ids AS uuid[]))
   AND {clause}
"""

#: A project that an admin can share: no archived one, and no personal one.
_LIVE = """
   AND p.archived_at IS NULL
   AND p.status <> 'archived'
   AND p.personal_owner IS NULL
"""


#: The live projects that the visibility of a group admits, by name.
_GROUP_PROJECTS_SQL = f"""
SELECT p.id::text AS id, p.name, up.name AS parent
  FROM pm_projects p
  LEFT JOIN pm_projects up
         ON up.id = p.parent_project_id
        AND up.organization_id = p.organization_id
 WHERE p.organization_id = CAST(:vis_org AS uuid)
   {_LIVE}
   AND {{clause}}
 ORDER BY lower(p.name), p.id
"""


def _policy(row: Any) -> Policy:
    m = row._mapping
    scope = m["scope"]
    if isinstance(scope, str | bytes):
        scope = json.loads(scope)
    return Policy(
        channel_id=m["channel_id"],
        group_subject=m["group_subject"],
        scope=dict(scope or {}),
        actions=tuple(m["actions"] or ()),
        updated_by=m["updated_by"],
        created_at=m["created_at"],
        updated_at=m["updated_at"],
    )


async def lock_group(db: Any, slug: str, *, lock: str) -> bool:
    """Lock the ``org_group`` row of *slug* in the bound org. False when the
    bound org holds no such group. *lock* is a key of :data:`GROUP_LOCKS`.
    The lock holds to the end of the caller's transaction."""
    sql = _GROUP_LOCK_SQL + GROUP_LOCKS[lock]
    return (await db.execute(text(sql), {"slug": slug})).first() is not None


async def bound_channel_titles(db: Any, group_subject: str) -> list[str]:
    """The titles of the active channels whose policy binds *group_subject*.

    The gate of a group write calls it after it locks the group row, so a
    save that committed while the gate waited is visible here.
    """
    rows = (await db.execute(
        text(_BOUND_TITLES_SQL), {"subject": group_subject})).mappings().all()
    return [str(r["title"]) for r in rows]


async def read_policy(db: Any, channel_id: Any) -> Policy | None:
    """The policy of *channel_id* in the bound org, or None."""
    cid = _channel_uuid(channel_id)
    if cid is None:
        return None
    row = (await db.execute(text(_READ_SQL), {"cid": cid})).first()
    return _policy(row) if row is not None else None


async def group_projects(db: Any, visibility: Any, ids: list[str], *,
                         live: bool = False) -> set[str]:
    """The projects among *ids* that *visibility* admits. With *live*, only the
    ones that :func:`group_project_names` lists too."""
    if not ids:
        return set()
    sql = _VISIBLE_PROJECTS_SQL.format(clause=visibility.project_clause("p.id"))
    if live:
        sql += _LIVE
    rows = (await db.execute(text(sql), {**visibility.params, "ids": ids})).all()
    return {str(r._mapping["id"]) for r in rows}


async def group_project_names(db: Any, visibility: Any) -> list[dict[str, Any]]:
    """Each live project that *visibility* admits, with its parent, by name."""
    sql = _GROUP_PROJECTS_SQL.format(clause=visibility.project_clause("p.id"))
    rows = (await db.execute(text(sql), dict(visibility.params))).all()
    return [dict(r._mapping) for r in rows]


async def _check_limit_a(db: Any, group_subject: str, scope: dict[str, Any]) -> None:
    """Limit (a): the policy names only what the bound group can read."""
    read = await bound_group_read(db, group_subject)
    if read is None:
        raise PolicyError("unknown_group", f"No group '{group_subject}' in this organization.")
    projects = list(scope.get("projects") or [])
    if projects:
        seen = await group_projects(db, read.visibility, projects)
        refused = [p for p in projects if p not in seen]
        if refused:
            raise PolicyError(
                "group_cannot_read",
                f"The group '{group_subject}' cannot read these projects: {refused}.",
            )
    wants_crm = "crm" in (scope.get("apps") or []) or bool(scope.get("crm_kinds"))
    if wants_crm and not read.crm:
        raise PolicyError(
            "group_cannot_read",
            f"The group '{group_subject}' cannot read the CRM. "
            "The CRM access setting of the organization does not admit it.",
        )


async def save_policy(
    db: Any,
    channel_id: Any,
    *,
    group_subject: str,
    scope: dict[str, Any],
    actions: list[str],
    updated_by: str,
) -> Policy:
    """Write the whole policy of *channel_id*, in the order of the spec.

    The caller has checked the body and resolved an ``active`` channel of
    the bound org. This locks the group row (A11), checks limit (a), and
    writes one upsert. A refusal raises :class:`PolicyError`, and the
    caller's transaction rolls back.
    """
    cid = _channel_uuid(channel_id)
    if cid is None:
        raise PolicyError("bad_channel", "Not a channel id.")
    if not await lock_group(db, group_slug(group_subject), lock="save"):
        raise PolicyError("unknown_group", f"No group '{group_subject}' in this organization.")
    await _check_limit_a(db, group_subject, scope)
    row = (await db.execute(text(_UPSERT_SQL), {
        "cid": cid,
        "subject": group_subject,
        "scope": json.dumps(scope, sort_keys=True),
        "actions": list(actions),
        "by": (updated_by or "").strip().lower(),
    })).first()
    return _policy(row)


async def set_answers_on(db: Any, channel_id: Any) -> bool:
    """Turn the answers of Mira on in *channel_id* (FO-71b part 5). True when the
    channel has a policy row. The caller holds the confirmed notice of an admin
    (TR7). :func:`delete_policy` turns them off."""
    cid = _channel_uuid(channel_id)
    if cid is None:
        return False
    return (await db.execute(text(_ANSWERS_SQL), {"cid": cid})).first() is not None


async def delete_policy(db: Any, channel_id: Any) -> bool:
    """Remove the policy of *channel_id* in the bound org. True when a row went."""
    cid = _channel_uuid(channel_id)
    if cid is None:
        return False
    return (await db.execute(text(_DELETE_SQL), {"cid": cid})).first() is not None
