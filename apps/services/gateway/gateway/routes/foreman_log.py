"""The work log of an agent session: the door of a machine and the read of the
task card (SRV-5a, task 7391).

Spec: ``project-docs/specs/metorite_forge.md`` §23.5 (the six rules, C to F).

* ``POST /foreman/log``: a Foreman sends what its agents said, and their steps.
* ``GET /projects/agent-runs/{run_id}/log``: a person who can open the task now
  reads the log.

**The one module of the log.** It holds each statement over
``pm_agent_run_log`` and the one name of the ``org_settings`` key
:data:`SETTING_KEY`. The admin route (``routes/admin/agent_work_log.py``) and
the daily delete (``gateway/agent_log_prune.py``) call the functions here.

⚠️ **The log is display data.** An agent wrote it, so no MCP tool, chat tool,
prompt, search, knowledge or notification reads it. Fence:
``tests/unit/test_foreman_log_wire.py``.

**Two switches.** ``FORGE_LOG_ORGS`` (``agent_oauth.forge_log_allowed``) and the
setting of the organization. Both are off by default. With the flag off, each
route answers 404. With the setting off, the door stores nothing and says
``on: false``, and the read gives no row.

**No log without its delete.** The daily delete runs in the job worker. So the
setting counts as on only while :func:`delete_can_run`. :attr:`WorkLogSetting.works`
is the one decision, for the door, the read and the admin route.

**Who writes.** The seat and the member come from the signed connection
(``box_health._box_caller``), and the organization is the bound tenant (R5). An
order must match the seat and the member, and a Foreman must have taken it
(``taken_by_instance`` is not null). ``instance`` in the body is not compared: a
Foreman makes a new one at each start, and the log of an adopted job goes on.
Any other order goes to ``gone``, and one answer hides if it exists.

**The mask.** :func:`_clean` masks each text again before the transaction opens,
so no lock waits for it, and only when a first read says that the log is on. The body
never comes back: ``NoEchoRoute`` drops it from a 422, each message of a
validator is a fixed text, and a failed statement logs its class only, because
the message of the driver holds the parameters.

**No lock on the run.** The door reads the order and inserts. The foreign key
takes a key share lock on the order row only, which an update of the state of
the order does not wait for. It never writes ``pm_agent_runs``.
"""

from __future__ import annotations

import asyncio
import json
import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any, Literal, get_args

from acb_auth import UserContext, agent_oauth, get_current_user, require_feature_router
from acb_common import get_logger
from acb_common.tool_refusals import scrub_text
from acb_skills.reply_card import is_invisible_char
from fastapi import APIRouter, Depends, HTTPException, Query
from gateway.agent_place_ready import CLI_KEYS
from gateway.db import tenant_session as _tenant_session
from gateway.jobs import worker
from gateway.no_echo import NoEchoRoute
from gateway.routes.box_health import _box_caller, is_person, require_box_health
from gateway.routes.projects.agent_run_starts import _MINE_SQL
from gateway.routes.projects.agent_runs import (
    _load_visible_run,
    _parse_uuid,
    require_agent_runs,
)
from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    StrictInt,
    StrictStr,
    model_validator,
)
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

_log = get_logger("gateway.foreman_log")

#: The key in ``org_settings``. ⚠️ The ONE place that names it.
SETTING_KEY = "agent_work_log"
#: The days that an admin may choose, and the default (rule 5).
DAYS_CHOICES: tuple[int, ...] = (1, 3, 7, 14, 30)
DAYS_DEFAULT = 30
#: The most rows of one order. The newest ones stay.
ROWS_PER_START = 60
#: What an admin reads while the daily delete cannot run.
NO_DELETE = ("The work log cannot be on now. Old lines are deleted by a daily job, and that "
             "job does not run on this server. Ask the person who runs the server to start the "
             "background jobs. Then turn the work log on.")
#: The module that adds the daily delete to ``worker.prune_hooks``.
_DELETE_MODULE = "gateway.agent_log_prune"
#: The rows of one read.
READ_ROWS = 20
#: The words of a step (§23.5 B). The machine sends the word, and never a text.
StepKind = Literal[
    "read", "change", "search", "test", "git", "command", "web", "metorite", "agent", "other"]
STEP_KINDS: tuple[str, ...] = get_args(StepKind)

_UUID = r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}"
#: The place after which a read goes on: the order and the number of a batch.
_AFTER = re.compile(rf"({_UUID}):([0-9]{{1,7}})")
#: The org of the session, as the policy of the table reads it.
_BOUND_ORG = "CAST(NULLIF(current_setting('app.tenant_id', true), '') AS uuid)"


# ── The switches ────────────────────────────────────────────────────────────


async def require_forge_log(user: UserContext = Depends(get_current_user)) -> None:
    """404 while ``FORGE_LOG_ORGS`` does not hold the caller's org. The org is
    the one of the session, never request input (R5)."""
    if not agent_oauth.forge_log_allowed(getattr(user, "organization_id", None)):
        raise HTTPException(status_code=404, detail="Not Found")


def delete_can_run() -> bool:
    """True while the job worker is on and holds the daily delete of the log.

    The gateway is one process: its lifespan imports ``agent_log_prune`` and
    starts the worker, and the same process serves the door. So the hook list of
    this process is the one that the worker runs. The hook is found by its
    module: an import here would add the hook, and hide a start that failed."""
    return worker.worker_enabled() and any(
        getattr(hook, "__module__", "") == _DELETE_MODULE for hook in worker.prune_hooks)


@dataclass(frozen=True)
class WorkLogSetting:
    """The setting of one org. The default is off, with 30 days. ``on`` is the
    choice of the admin, and :attr:`works` says if the log is on."""

    on: bool = False
    days: int = DAYS_DEFAULT
    updated_by: str | None = None
    updated_at: str | None = None

    @property
    def works(self) -> bool:
        """⚠️ THE one decision that the log is on: the choice of the admin, and
        a delete that can run. Without it, a text would stay for ever."""
        return self.on and delete_can_run()

    def as_dict(self) -> dict[str, Any]:
        return {"on": self.on, "works": self.works,
                "why": None if delete_can_run() else NO_DELETE, "days": self.days,
                "updated_by": self.updated_by, "updated_at": self.updated_at}


_SETTING_SQL = (
    "SELECT value, updated_by, updated_at FROM org_settings "
    f"WHERE organization_id = {_BOUND_ORG} AND key = :key"
)
#: The read of the door. The share lock stays until the commit of the batches, so
#: an admin gets the answer of Off only after the last text is stored. Two
#: machines do not wait for each other.
_SETTING_SHARE_SQL = f"{_SETTING_SQL} FOR SHARE"
#: A write first makes sure that the row exists, so ``FOR UPDATE`` has a row to
#: lock, and two first writes wait on one row.
_SETTING_ENSURE_SQL = (
    "INSERT INTO org_settings (organization_id, key, value, updated_by, updated_at) "
    f"VALUES ({_BOUND_ORG}, :key, CAST(:value AS JSONB), :by, now()) "
    "ON CONFLICT (organization_id, key) DO NOTHING"
)
_SETTING_LOCK_SQL = f"{_SETTING_SQL} FOR UPDATE"
_SETTING_UPDATE_SQL = (
    "UPDATE org_settings SET value = CAST(:value AS JSONB), updated_by = :by, "
    f"updated_at = now() WHERE organization_id = {_BOUND_ORG} AND key = :key "
    "RETURNING value, updated_by, updated_at"
)


def days_ok(days: Any) -> bool:
    """True for a whole number of :data:`DAYS_CHOICES`. ``True`` is no number."""
    return isinstance(days, int) and not isinstance(days, bool) and days in DAYS_CHOICES


def _json(value: Any) -> Any:
    return json.loads(value) if isinstance(value, str | bytes) else value


def _setting(row: Any) -> WorkLogSetting:
    """The setting of a stored row. A value of another shape reads as off, with
    the default days, so a bad value never opens the log."""
    if row is None:
        return WorkLogSetting()
    try:
        raw = _json(row.value)
    except ValueError:
        raw = None
    raw = raw if isinstance(raw, dict) else {}
    days = raw.get("days")
    good = days_ok(days)
    at = row.updated_at
    return WorkLogSetting(
        on=raw.get("on") is True and good, days=days if good else DAYS_DEFAULT,
        updated_by=row.updated_by or None, updated_at=at.isoformat() if at else None)


async def read_setting(db: Any, *, hold: bool = False) -> WorkLogSetting:
    """The setting of the bound org. With *hold* nobody changes it before the
    end of the transaction."""
    sql = _SETTING_SHARE_SQL if hold else _SETTING_SQL
    return _setting((await db.execute(text(sql), {"key": SETTING_KEY})).first())


async def save_setting(
    db: Any, *, on: bool, days: int, by: str,
) -> tuple[WorkLogSetting, WorkLogSetting]:
    """Store the setting of the bound org. ``(old, new)``. A save with no change
    writes nothing."""
    if not days_ok(days):
        raise ValueError("days is not in the list")
    keys = {"key": SETTING_KEY, "by": by}
    first = {"on": False, "days": DAYS_DEFAULT}
    await db.execute(text(_SETTING_ENSURE_SQL), {**keys, "value": json.dumps(first)})
    old = _setting((await db.execute(text(_SETTING_LOCK_SQL), {"key": SETTING_KEY})).first())
    if (old.on, old.days) == (on, days):
        return old, old
    row = (await db.execute(text(_SETTING_UPDATE_SQL), {
        **keys, "value": json.dumps({"on": on, "days": days})})).first()
    return old, _setting(row)


# ── The wire (§23.5 D) ──────────────────────────────────────────────────────


def _utc(value: str) -> str:
    """The time *value* in UTC. ⚠️ The message is fixed: the one of
    ``fromisoformat`` holds the value."""
    try:
        return agent_oauth.box_limit_time(value).isoformat()
    except ValueError:
        raise ValueError("at is not an ISO time with a zone") from None


def _size(value: Any) -> int:
    """The bytes of *value* as compact JSON, the form of ``JSON.stringify``. It
    reads the value as the machine sent it, so a lone surrogate must not
    raise: its error text holds the character."""
    return len(json.dumps(value, ensure_ascii=False, separators=(",", ":"))
               .encode("utf-8", errors="surrogatepass"))


_At = Annotated[StrictStr, Field(max_length=40), AfterValidator(_utc)]


class _Closed(BaseModel):
    """⚠️ ``extra="forbid"``: a body names no seat, no member and no org."""

    model_config = ConfigDict(extra="forbid")


class SaidIn(_Closed):
    """One text that the agent said."""

    at: _At
    said: StrictStr = Field(min_length=1, max_length=agent_oauth.FOREMAN_LOG_SAID_MAX)


class StepIn(_Closed):
    """One step: a closed word and two counts, and no text."""

    at: _At
    k: StepKind
    n: StrictInt = Field(ge=1, le=agent_oauth.FOREMAN_LOG_COUNT_MAX)
    failed: StrictInt = Field(default=0, ge=0, le=agent_oauth.FOREMAN_LOG_COUNT_MAX)


class BatchIn(_Closed):
    """One batch of one start order. The machine sends the same batch again
    until it gets an answer."""

    start_id: StrictStr = Field(pattern=rf"^{_UUID}$")
    seq: StrictInt = Field(ge=0, le=agent_oauth.BOX_COUNT_MAX)
    lines: list[SaidIn | StepIn] = Field(
        min_length=1, max_length=agent_oauth.FOREMAN_LOG_LINES_MAX)

    @model_validator(mode="before")
    @classmethod
    def _bytes(cls, sent: Any) -> Any:
        if _size(sent) > agent_oauth.FOREMAN_LOG_BATCH_BYTES:
            raise ValueError("a batch is too large")
        return sent


class ForemanLogIn(_Closed):
    """The body of one call. No batch asks for the switch only."""

    instance: StrictStr = Field(pattern=rf"^{agent_oauth.FOREMAN_INSTANCE_PATTERN}$")
    batches: list[BatchIn] = Field(max_length=agent_oauth.FOREMAN_LOG_BATCHES_MAX)

    @model_validator(mode="before")
    @classmethod
    def _bytes(cls, sent: Any) -> Any:
        if _size(sent) > agent_oauth.FOREMAN_LOG_BODY_BYTES:
            raise ValueError("the body is too large")
        return sent


# ── The store ───────────────────────────────────────────────────────────────

#: The orders of the calling machine among the named ones. A plain read, so it
#: takes no lock. A Foreman took each one. Its ``instance`` is not compared, because
#: a restart makes a new one and the job goes on.
_OWN_ORDERS_SQL = (
    "SELECT s.id, s.made_at, now() AS read_at FROM pm_agent_run_starts s"
    f" WHERE s.id = ANY(CAST(:ids AS uuid[])) AND {_MINE_SQL}"
    "   AND s.taken_by_instance IS NOT NULL"
)

#: The batches of one call. A batch that comes again changes nothing.
_INSERT_SQL = (
    "INSERT INTO pm_agent_run_log (start_id, seq, lines)"
    " SELECT b.start_id, b.seq, b.lines"
    "   FROM jsonb_to_recordset(CAST(:rows AS jsonb))"
    "     AS b(start_id uuid, seq integer, lines jsonb)"
    " ON CONFLICT (organization_id, start_id, seq) DO NOTHING"
)

#: Only the newest rows of each order of the call stay.
_TRIM_SQL = (
    "DELETE FROM pm_agent_run_log l USING ("
    "  SELECT o.id, row_number() OVER (PARTITION BY o.start_id ORDER BY o.seq DESC) AS place"
    "    FROM pm_agent_run_log o"
    f"   WHERE o.organization_id = {_BOUND_ORG}"
    "     AND o.start_id = ANY(CAST(:ids AS uuid[]))) n"
    f" WHERE l.id = n.id AND n.place > {ROWS_PER_START}"
)

#: The rows of one run that are not older than the days of the org. The orders
#: of the run in the order of their time, and the batches of each by number.
_READ_SQL = (
    "SELECT l.start_id, l.seq, l.lines, l.created_at"
    "  FROM pm_agent_run_starts s JOIN pm_agent_run_log l ON l.start_id = s.id"
    " WHERE s.run_id = CAST(:rid AS uuid)"
    f"  AND l.organization_id = {_BOUND_ORG}"
    "   AND l.created_at > now() - make_interval(days => :days)"
    "   AND (CAST(:sid AS uuid) IS NULL OR (s.made_at, s.id, l.seq) >"
    "        (SELECT a.made_at, a.id, CAST(:seq AS integer) FROM pm_agent_run_starts a"
    "          WHERE a.id = CAST(:sid AS uuid) AND a.run_id = CAST(:rid AS uuid)))"
    f" ORDER BY s.made_at, s.id, l.seq LIMIT {READ_ROWS + 1}"
)

#: The coding tool of the newest start order of the run. The take writes it.
_TOOL_SQL = (
    "SELECT s.agent FROM pm_agent_run_starts s"
    " WHERE s.run_id = CAST(:rid AS uuid)"
    f"  AND s.organization_id = {_BOUND_ORG}"
    " ORDER BY s.made_at DESC, s.id DESC LIMIT 1"
)

_PRUNE_SQL = (
    f"DELETE FROM pm_agent_run_log WHERE organization_id = {_BOUND_ORG}"
    "   AND created_at <= now() - make_interval(days => :days)"
)


def _clean(said: str) -> str:
    """The text of the agent, masked again (§23.5 C).

    A character that nobody sees, inside a key, would keep the key out of the
    shapes. So ``reply_card.is_invisible_char`` takes each control character and
    each default-ignorable mark first. Only a tab, CR and LF stay, and a line or
    paragraph separator reads as LF. Postgres also refuses a NUL in JSON.
    ``scrub_text`` gets no member, so each address goes, and its cut is last.
    The samples: ``tests/fixtures/work_log_mask_cases.json``."""
    seen = "".join("\n" if c in "\u2028\u2029" else c for c in said
                   if c == "\r" or not is_invisible_char(c))
    return scrub_text(seen, limit=agent_oauth.FOREMAN_LOG_SAID_MAX, strict=True)


def _held(at: str, first: datetime, last: datetime) -> str:
    """The time of a line, held between the order and now. It is display data."""
    return min(max(datetime.fromisoformat(at), first), last).astimezone(UTC).isoformat()


def _masked(batch: BatchIn) -> list[dict[str, Any]]:
    """The lines as the table holds them, but for the time. A text with nothing
    left goes."""
    out: list[dict[str, Any]] = []
    for line in batch.lines:
        if isinstance(line, StepIn):
            out.append({"at": line.at, "k": line.k, "n": line.n, "failed": line.failed})
        elif said := _clean(line.said):
            out.append({"at": line.at, "said": said})
    return out


@dataclass(frozen=True)
class MaskedBatch:
    """A batch that holds no text of the machine that is not masked."""

    start_id: str
    seq: int
    newest: str
    lines: list[dict[str, Any]]


def mask_batches(batches: list[BatchIn]) -> list[MaskedBatch]:
    """Mask the batches of one call. It needs no database."""
    return [MaskedBatch(b.start_id.lower(), b.seq, max(
        (line.at for line in b.lines), key=datetime.fromisoformat), _masked(b)) for b in batches]


async def store_batches(
    db: Any, batches: list[MaskedBatch], *, seat: str, me: str, days: int,
) -> list[str]:
    """Store the batches of the orders of this machine. The ids that are no
    order of this machine, each one time. *seat* and *me* are the signed
    connection and its member.

    A batch whose newest line is older than *days* is dropped in silence. The
    delete counts from the time of the insert, so such a text would live past
    its time. Its order is not in the answer: ``gone`` ends the log of the order
    on the machine, and a laptop can sleep longer than the days while its job
    lives. The time of the line is held between the order and now first."""
    named = list(dict.fromkeys(b.start_id for b in batches))
    if not named:
        return []
    rows = (await db.execute(text(_OWN_ORDERS_SQL), {
        "ids": named, "seat": seat, "me": me})).fetchall()
    own = {str(r.id): r for r in rows}
    good: list[dict[str, Any]] = []
    for batch in batches:
        order = own.get(batch.start_id)
        if order is None:
            continue
        first, now = order.made_at, order.read_at
        if datetime.fromisoformat(_held(batch.newest, first, now)) < now - timedelta(days=days):
            continue
        good.append({"start_id": batch.start_id, "seq": batch.seq, "lines": [
            {**line, "at": _held(line["at"], first, now)} for line in batch.lines]})
    if good:
        await db.execute(text(_INSERT_SQL), {"rows": json.dumps(good)})
        await db.execute(text(_TRIM_SQL), {
            "ids": list(dict.fromkeys(row["start_id"] for row in good))})
    return [sid for sid in named if sid not in own]


async def prune(db: Any) -> int:
    """Delete the rows of the bound org that are older than its days, also
    while a switch is off. The count of the rows that went."""
    setting = await read_setting(db)
    return int((await db.execute(text(_PRUNE_SQL), {"days": setting.days})).rowcount or 0)


# ── The door of the machine ─────────────────────────────────────────────────

router = APIRouter(
    prefix=agent_oauth.FOREMAN_LOG_ROUTE, tags=["foreman"],
    dependencies=[Depends(require_box_health), Depends(require_forge_log),
                  require_feature_router("projects")],
    route_class=NoEchoRoute,
)


def _wait_s(payload: ForemanLogIn) -> int:
    """The seconds until the next call. After a full call, more can wait."""
    full = (len(payload.batches) == agent_oauth.FOREMAN_LOG_BATCHES_MAX
            or _size(payload.model_dump()) > agent_oauth.FOREMAN_LOG_BODY_BYTES
            - agent_oauth.FOREMAN_LOG_BATCH_BYTES)
    return agent_oauth.FOREMAN_LOG_CATCH_UP_S if full else agent_oauth.FOREMAN_LOG_WAIT_S


@router.post("", status_code=200)
async def foreman_log(
    payload: ForemanLogIn, user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Store the log of the calling machine. ``{on, wait_s, gone}``. 403
    ``box_only`` for any other caller. A 422 and a 503 repeat no body."""
    seat, member = _box_caller(user)
    failed: str | None = None
    off = {"on": False, "wait_s": agent_oauth.FOREMAN_LOG_OFF_WAIT_S, "gone": []}
    try:
        # A short read with no lock, so an org that is off costs no mask.
        async with _tenant_session() as db:
            if not (await read_setting(db)).works:
                return off
        if not payload.batches:
            return {"on": True, "wait_s": _wait_s(payload), "gone": []}
        # Before the lock on the setting, and off the event loop.
        batches = await asyncio.to_thread(mask_batches, payload.batches)
        async with _tenant_session() as db:
            setting = await read_setting(db, hold=True)
            if not setting.works:
                return off
            gone = await store_batches(db, batches, seat=seat, me=member, days=setting.days)
    except SQLAlchemyError as exc:  # its message holds the parameters
        failed = type(exc).__name__
    if failed is not None:
        # Outside the `except`, so the new error carries no context.
        _log.warning("foreman_log.store_failed", error=failed)
        raise HTTPException(status_code=503, detail="The log could not be stored now.",
                            headers={"Retry-After": "3"})
    return {"on": True, "wait_s": _wait_s(payload), "gone": gone}


# ── The read of the card ────────────────────────────────────────────────────


async def _person_only(user: UserContext = Depends(get_current_user)) -> None:
    """404 for each caller that is no person: a signed agent, a dispatched run,
    a sandbox and a service. Branch 0 already refuses a signed agent, because
    ``agent_oauth.MCP_ROUTES`` does not hold the pair."""
    if not is_person(user):
        raise HTTPException(status_code=404, detail="Not Found")


read_router = APIRouter(
    prefix="/projects/agent-runs", tags=["projects"],
    dependencies=[Depends(require_forge_log), Depends(require_agent_runs),
                  Depends(_person_only), require_feature_router("projects")],
)


def _tool(key: str | None) -> str | None:
    """The word of a coding tool that the read may give: a key of
    :data:`CLI_KEYS`, or ``custom`` for a tool of the settings file of a person.
    A name that a person chose never leaves. None before the take."""
    if key in CLI_KEYS:
        return key
    return "custom" if str(key or "").startswith("custom:") else None


def _after(value: str | None) -> tuple[str | None, int]:
    if value is None:
        return None, 0
    found = _AFTER.fullmatch(value)
    if found is None:
        raise HTTPException(status_code=422, detail="after is not a value of next.")
    return found.group(1).lower(), int(found.group(2))


@read_router.get("/{run_id}/log")
async def read_agent_run_log(
    run_id: str, after: str | None = Query(default=None, max_length=64),
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """The log of one run, oldest first: ``{on, rows, next, more, tool}``.
    ``tool`` is :func:`_tool` of the newest start order, so the card can say
    that a coding tool sends no steps.

    ⚠️ :func:`_load_visible_run` runs first, on each call. So the rule is "who
    can open the task now", and a run of another org is the same 404. A row is
    ``{start_id, seq, created_at, lines}``. *after* takes ``next`` of the last
    answer. While the log is off (:attr:`WorkLogSetting.works`), ``on`` is false and no row
    comes.

    ⚠️ **``after`` can miss a late batch.** The order of the rows is the order of
    the starts, then ``seq``, and not the time of arrival. So a batch that comes
    late, below the place of ``after``, is not in a later answer. When a run
    ends, a reader waits one ``FOREMAN_LOG_WAIT_S`` for the last batch. Then it
    reads the whole log again, with no *after* (SRV-5d)."""
    run_id = _parse_uuid(run_id, "Agent run")
    start_id, seq = _after(after)
    async with _tenant_session() as db:
        await _load_visible_run(db, user, run_id)
        setting = await read_setting(db)
        if not setting.works:
            return {"on": False, "rows": [], "next": None, "more": False, "tool": None}
        tool = (await db.execute(text(_TOOL_SQL), {"rid": run_id})).first()
        found = (await db.execute(text(_READ_SQL), {
            "rid": run_id, "days": setting.days, "sid": start_id, "seq": seq})).fetchall()
    rows = [{"start_id": str(r.start_id), "seq": r.seq, "created_at": r.created_at.isoformat(),
             "lines": _json(r.lines)} for r in found[:READ_ROWS]]
    last = f"{rows[-1]['start_id']}:{rows[-1]['seq']}" if rows else after
    return {"on": True, "rows": rows, "next": last, "more": len(found) > READ_ROWS,
            "tool": _tool(tool.agent if tool else None)}


__all__ = [
    "DAYS_CHOICES", "SETTING_KEY", "STEP_KINDS", "ForemanLogIn", "WorkLogSetting", "days_ok",
    "delete_can_run", "mask_batches", "prune", "read_router", "read_setting", "require_forge_log", "router", "save_setting",
    "store_batches",
]
