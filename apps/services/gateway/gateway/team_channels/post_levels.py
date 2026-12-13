"""The level of a channel post step, and the admin cap (CH-TEAM-2c, task 6009).

Spec: ``project-docs/specs/whatsapp_assistant_channel.md`` §19.3 CH-TEAM-2c,
D131.3, D131.5, D131.6 and D131.8. Migration 785
(``workflow_channel_post_levels``).

A workflow step ``channel_post`` starts at Ask each run: each post parks for
the owner (CH-TEAM-2b). The owner may move one step up to Act and report.
Then a post to the stored channel, with the stored config, sends with no
park, and the owner gets a report. This module holds the store of that level:

* :func:`read_level` and :func:`read_levels` read the stored levels of a
  workflow in the bound org.
* :func:`raise_level` writes Act and report with the channel, the config
  digest and the version. Only ``routes/workflows/channel_post_level.py``
  calls it, after its checks.
* :func:`set_back` writes Ask each run with a reason. The route calls it for
  a down-move (the Undo), and the run calls it for a failed run or a changed
  config.
* :func:`read_cap` and :func:`set_cap` read and write the admin cap
  :data:`CAP_KEY` of ``org_settings``. With no key, the cap is Ask each run.
  Only ``routes/admin/team_channel_posts.py`` calls :func:`set_cap`.
* :func:`choose` is the pure choice of the run: grant the post, or park it,
  and whether to set the level back. A grant needs the post-only scope of
  ``graph.gate_clears_only``. A wider scope sets the level back
  (``scope_changed``).
* :func:`confirm_grant` reads the level and the cap again, inside the
  transaction of ``posts.claim_post``. A level that moved down between the
  gate and the claim stops the send.

Rules that must stay true:

* It is the ONE writer of ``workflow_channel_post_levels``, and the ONE
  module that names :data:`CAP_KEY` (fence:
  ``test_workflow_channel_post_ladder.py``).
* It runs in the caller's tenant session, and it opens no connection. Each
  statement names the bound org beside RLS (R5). The row takes the bound org.
* A fault of a read raises. A stored cap of another shape reads as Ask each
  run (fail closed).

Fences: ``tests/unit/test_workflow_channel_post_ladder.py`` and
``tests/unit/test_workflow_channel_post_ladder_r8.py`` (R8).
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from sqlalchemy import text

from gateway.team_channels.store import _BOUND_ORG

#: The levels, from low to high (the CHECK of migration 785).
ASK_EACH_RUN = "ask_each_run"
ACT_AND_REPORT = "act_and_report"
LEVELS: tuple[str, ...] = (ASK_EACH_RUN, ACT_AND_REPORT)

#: The key in ``org_settings``. ⚠️ The ONE place that names it.
CAP_KEY = "team_channel_posts_level_cap"

#: Why a level went back to Ask each run.
RUN_FAILED = "run_failed"
CONFIG_CHANGED = "config_changed"
#: The approval above the step clears another node too, or a node runs
#: after the step (``graph.gate_clears_only``).
SCOPE_CHANGED = "scope_changed"
OWNER_UNDO = "owner_undo"
ADMIN_DOWN = "admin_down"
#: The longest reason (the CHECK of migration 785).
REASON_MAX = 200

_COLUMNS = """node_id, channel_id::text AS channel_id, level, config_digest, version,
       set_by, set_at, reason"""

_READ_SQL = f"""
SELECT {_COLUMNS}
  FROM workflow_channel_post_levels
 WHERE organization_id = {_BOUND_ORG}
   AND workflow_id = CAST(:wid AS uuid)
   AND node_id = :node
"""

#: The claim reads the row under FOR SHARE. A down-move that comes first
#: wins, and a down-move that comes later waits for the claim to commit.
_READ_SHARED_SQL = _READ_SQL + " FOR SHARE"

_READ_ALL_SQL = f"""
SELECT {_COLUMNS}
  FROM workflow_channel_post_levels
 WHERE organization_id = {_BOUND_ORG}
   AND workflow_id = CAST(:wid AS uuid)
"""

_RAISE_SQL = f"""
INSERT INTO workflow_channel_post_levels
       (organization_id, workflow_id, node_id, channel_id, level, config_digest,
        version, set_by, set_at, reason)
VALUES ({_BOUND_ORG}, CAST(:wid AS uuid), :node, CAST(:cid AS uuid),
        '{ACT_AND_REPORT}', :digest, :version, :by, now(), '')
ON CONFLICT (organization_id, workflow_id, node_id) DO UPDATE
   SET channel_id = EXCLUDED.channel_id, level = EXCLUDED.level,
       config_digest = EXCLUDED.config_digest, version = EXCLUDED.version,
       set_by = EXCLUDED.set_by, set_at = now(), reason = ''
RETURNING {_COLUMNS}
"""

_SET_BACK_SQL = f"""
UPDATE workflow_channel_post_levels
   SET level = '{ASK_EACH_RUN}', set_by = :by, set_at = now(), reason = :reason
 WHERE organization_id = {_BOUND_ORG}
   AND workflow_id = CAST(:wid AS uuid)
   AND node_id = :node
   AND level = '{ACT_AND_REPORT}'
RETURNING {_COLUMNS}
"""

_CAP_READ_SQL = (
    "SELECT value, updated_by, updated_at FROM org_settings "
    f"WHERE organization_id = {_BOUND_ORG} AND key = :key"
)

_CAP_READ_SHARED_SQL = _CAP_READ_SQL + " FOR SHARE"

_CAP_ENSURE_SQL = (
    "INSERT INTO org_settings (organization_id, key, value, updated_by, updated_at) "
    f"VALUES ({_BOUND_ORG}, :key, CAST(:value AS JSONB), :by, now()) "
    "ON CONFLICT (organization_id, key) DO NOTHING"
)

_CAP_LOCK_SQL = _CAP_READ_SQL + " FOR UPDATE"

_CAP_UPDATE_SQL = (
    "UPDATE org_settings SET value = CAST(:value AS JSONB), updated_by = :by, "
    f"updated_at = now() WHERE organization_id = {_BOUND_ORG} AND key = :key "
    "RETURNING updated_by, updated_at"
)


@dataclass(frozen=True)
class Level:
    """One stored level of a ``channel_post`` node."""

    node_id: str
    channel_id: str
    level: str
    config_digest: str
    version: int
    set_by: str
    set_at: str | None
    reason: str

    def as_dict(self) -> dict[str, Any]:
        return {"node_id": self.node_id, "level": self.level, "channel_id": self.channel_id,
                "version": self.version, "set_by": self.set_by, "set_at": self.set_at,
                "reason": self.reason}


@dataclass(frozen=True)
class CapState:
    """The admin cap of the bound org."""

    level: str
    updated_by: str | None = None
    updated_at: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return {"level": self.level, "updated_by": self.updated_by,
                "updated_at": self.updated_at}


@dataclass(frozen=True)
class Choice:
    """What a run does with one post (:func:`choose`). ``grant`` is True when
    the gate clears with no park. ``set_back`` is the reason to move the
    level down, or None."""

    grant: bool
    set_back: str | None = None


def _iso(value: Any) -> str | None:
    return value.isoformat() if hasattr(value, "isoformat") else None


def _level(row: Any) -> Level:
    return Level(node_id=str(row.node_id), channel_id=str(row.channel_id).lower(),
                 level=str(row.level), config_digest=str(row.config_digest),
                 version=int(row.version), set_by=str(row.set_by),
                 set_at=_iso(row.set_at), reason=str(row.reason or ""))


def rank(level: str) -> int:
    """The place of *level* in :data:`LEVELS`. A value of another shape is
    below each level, so it allows nothing."""
    return LEVELS.index(level) if level in LEVELS else -1


def cap_allows(cap: str, level: str) -> bool:
    """True when the admin cap *cap* allows *level*. Pure."""
    return level in LEVELS and rank(level) <= rank(cap)


def _cap_value(value: Any) -> str:
    """The level of a stored cap value. A value of another shape reads as
    Ask each run (fail closed)."""
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            return ASK_EACH_RUN
    if not isinstance(value, dict):
        return ASK_EACH_RUN
    level = value.get("level")
    return level if level in LEVELS else ASK_EACH_RUN


def choose(
    stored: Level | None, cap: str, *, channel_id: str | None, digest: str | None,
    post_only: bool,
) -> Choice:
    """The choice of a run for one post. Pure.

    *channel_id* and *digest* come from the run's pinned graph and the
    stored owner. None means that the pinned config breaks the rule of
    publish. *post_only* is ``graph.gate_clears_only`` of the pinned graph:
    the approval above the step clears the post and nothing else (D131.3).
    The post sends with no park only when the stored level is Act and
    report, the scope is the post only, the cap allows it, the pinned
    channel is the stored channel, and the digest is the stored digest. A
    wider scope sets the level back (``scope_changed``). A changed channel
    or digest sets it back (``config_changed``). Each parks the post. A cap
    below the level parks the post, and the level stays.
    """
    if stored is None or stored.level != ACT_AND_REPORT:
        return Choice(False)
    if not post_only:
        return Choice(False, SCOPE_CHANGED)
    if channel_id is None or digest is None:
        return Choice(False, CONFIG_CHANGED)
    if str(channel_id).lower() != stored.channel_id or digest != stored.config_digest:
        return Choice(False, CONFIG_CHANGED)
    if not cap_allows(cap, ACT_AND_REPORT):
        return Choice(False)
    return Choice(True)


def _clip_reason(reason: str) -> str:
    return str(reason or "")[:REASON_MAX]


async def read_level(db: Any, workflow_id: str, node_id: str) -> Level | None:
    """The stored level of *node_id*, or None."""
    row = (await db.execute(text(_READ_SQL), {"wid": workflow_id, "node": node_id})).first()
    return _level(row) if row is not None else None


async def read_levels(db: Any, workflow_id: str) -> dict[str, Level]:
    """Each stored level of *workflow_id*, by node id."""
    rows = (await db.execute(text(_READ_ALL_SQL), {"wid": workflow_id})).fetchall()
    return {str(r.node_id): _level(r) for r in rows}


async def raise_level(
    db: Any, *, workflow_id: str, node_id: str, channel_id: str, digest: str,
    version: int, by: str,
) -> Level:
    """Write Act and report for *node_id*, with the channel, the digest and
    the version. The caller checked each rule first."""
    row = (await db.execute(text(_RAISE_SQL), {
        "wid": workflow_id, "node": node_id, "cid": channel_id, "digest": digest,
        "version": int(version), "by": str(by or "").strip().lower(),
    })).first()
    return _level(row)


async def set_back(
    db: Any, *, workflow_id: str, node_id: str, by: str, reason: str,
) -> Level | None:
    """Write Ask each run for *node_id* with *reason*. Returns the new row
    when the level moved, or None when it was not Act and report."""
    row = (await db.execute(text(_SET_BACK_SQL), {
        "wid": workflow_id, "node": node_id, "by": str(by or "").strip().lower(),
        "reason": _clip_reason(reason),
    })).first()
    return _level(row) if row is not None else None


async def read_cap(db: Any, *, shared: bool = False) -> CapState:
    """The admin cap of the bound org. No row is Ask each run. A fault
    raises. *shared* reads the row under FOR SHARE."""
    sql = _CAP_READ_SHARED_SQL if shared else _CAP_READ_SQL
    row = (await db.execute(text(sql), {"key": CAP_KEY})).first()
    if row is None:
        return CapState(ASK_EACH_RUN)
    return CapState(_cap_value(row.value), row.updated_by or None, _iso(row.updated_at))


async def set_cap(db: Any, *, level: str, by: str) -> tuple[CapState, CapState]:
    """Write the admin cap of the bound org. Returns the old and the new
    state. It makes sure the row exists, then locks it, then writes."""
    if level not in LEVELS:
        raise ValueError(f"the level is one of {LEVELS}")
    who = str(by or "").strip().lower()
    await db.execute(text(_CAP_ENSURE_SQL), {
        "key": CAP_KEY, "value": json.dumps({"level": ASK_EACH_RUN}), "by": who})
    row = (await db.execute(text(_CAP_LOCK_SQL), {"key": CAP_KEY})).first()
    if row is None:
        raise RuntimeError("The cap row did not read back.")
    old = CapState(_cap_value(row.value), row.updated_by or None, _iso(row.updated_at))
    done = (await db.execute(text(_CAP_UPDATE_SQL), {
        "key": CAP_KEY, "value": json.dumps({"level": level}), "by": who})).first()
    new = CapState(level, done.updated_by if done is not None else who,
                   _iso(done.updated_at) if done is not None else None)
    return old, new


async def confirm_grant(
    db: Any, *, workflow_id: str, node_id: str, channel_id: str, digest: str,
) -> bool:
    """True when the stored level and the cap still allow the post with no
    park. It reads both again under FOR SHARE, inside the caller's claim
    transaction. A changed config here gives False and writes nothing: the
    run hook sets the level back on the next run. The scope of the run's
    pinned graph cannot change inside the run, and ``level_grants`` checked
    it before the engine ran, so this read passes ``post_only=True``."""
    row = (await db.execute(text(_READ_SHARED_SQL),
                            {"wid": workflow_id, "node": node_id})).first()
    stored = _level(row) if row is not None else None
    cap = await read_cap(db, shared=True)
    return choose(stored, cap.level, channel_id=channel_id, digest=digest,
                  post_only=True).grant
