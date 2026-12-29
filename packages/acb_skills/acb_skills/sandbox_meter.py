"""The meter of sandbox time: ``metered_step`` (SBX-7b, task 3806).

Spec: ``project-docs/specs/agent_sandbox.md`` §12.9. The Console half is
SBX-7a (``customer_console.md`` §6A.17c).

One sandbox step is one container lease, and one helper meters it. A step
is a tool build (``start_build``), a run of a stored tool (``start_run``) or
one ``compute_run`` call. Each call of ``acquire_tool`` and ``run_compute``
sits inside ``async with metered_step(...)``, and a source scan holds that
(``tests/unit/test_sandbox_metering.py``, SBX-F16).

Rules that bind:

1. **Admit first.** The step asks ``POST /sandbox/steps/admit`` before the
   lease. A refusal raises :class:`MeterRefused` with a fixed text, and the
   lease never starts (decision 7).
2. **Record always.** The ``finally`` posts ``POST /sandbox/steps/record``
   after the release, also on a cancel or a fault. A retry reuses the
   ``request_id``, so the Console draws once (decision 6). A record that
   fails after 3 tries leaves the hold, and the Console sweeper frees it.
3. **The org is compared by slug.** The Console ``organization_id`` is a UUID
   of the Console database, and the tenant database never stores it. So the
   step compares ``organization_slug`` with the slug of the bound org (CP-2b,
   tenant migration 177). A mismatch records 0 seconds and refuses.
4. **The queue limit.** :meth:`MeteredStep.lease` stops the wait for a
   container after :data:`SANDBOX_MAX_QUEUE_S` and records 0 seconds. The
   Console sweeper keeps the hold for that long (SBX-7a contract).
5. **The key stays here.** The ``sandbox_meter`` key goes only to
   ``acb_auth.console_resolve``. The broker and the container never see it.
6. **Dark.** ``sandbox_meter_mode`` is ``off`` by default. Off in dev, the
   step runs as before and calls no Console. Off outside dev, each step is
   refused (decision 9).
7. **Included** (task 5511, decision 9 as the owner amended it on
   2026-12-06). The sandbox is part of each subscription, and only the AI
   usage goes to the Console. With ``included``, the step calls no Console,
   needs no ``sandbox_meter`` key, and runs also outside dev. It writes one
   ``sandbox.meter.included`` line at its end, also on a fault or a cancel.
   The local caps of each caller still bind.
8. **Logs** (§9.1): ``sandbox.meter.admit``, ``sandbox.meter.record``,
   ``sandbox.meter.refused`` and ``sandbox.meter.included``, with the org,
   the kind, the seconds, the outcome and the reason. No code, no output and
   no token.
"""
from __future__ import annotations

import asyncio
import contextlib
import math
import re
import time
from collections.abc import AsyncIterator, Awaitable
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Any, Literal, TypeVar

import httpx
from acb_common import get_logger, get_settings

_log = get_logger("acb_skills.sandbox_meter")

T = TypeVar("T")

#: The kinds of step (decision 5). The Console takes these three only.
SandboxKind = Literal["build", "run", "compute"]
KINDS: frozenset[str] = frozenset({"build", "run", "compute"})

#: The longest lease the Console admits, in seconds
#: (``customer_console.main.SANDBOX_MAX_BUDGET_S``).
SANDBOX_MAX_BUDGET_S = 3600
#: The slack of the hold and of the record clamp
#: (``customer_console.credits.SANDBOX_RECORD_SLACK_S``).
SANDBOX_RECORD_SLACK_S = 60
#: The longest wait for a container after the admit
#: (``customer_console.main.SANDBOX_MAX_QUEUE_S``). 🔴 A contract with the
#: Console sweeper: past it, the step records 0 seconds.
SANDBOX_MAX_QUEUE_S = 1800
#: The tries of one record (decision 6). A retry reuses the request id.
RECORD_TRIES = 3
#: The pause before each retry of a record, in seconds.
RECORD_BACKOFF_S = (0.5, 2.0)
#: The pause before the one second try of a check that a short fault broke
#: (task 6028): the read of the slug, and an admit that never connected.
CHECK_RETRY_S = 0.5

#: The fixed chat texts (decision 7). They never come from the model.
CAP_TEXT = (
    "The sandbox did not start. Your organization has no AI credits left. "
    "Ask an admin of your organization to get more credits."
)
#: The credit limit of one run (``run_ceiling_exceeded``, task 6028). The next
#: message is a new run, so it passes.
RUN_LIMIT_TEXT = (
    "This run reached its AI credit limit, so the sandbox did not start. Another try "
    "in this run gives the same answer. Send a new message to go on."
)
UNPRICED_TEXT = "The sandbox is not priced yet, so nothing ran."
#: A short fault: the Console or the database gave no answer (task 6028).
UNAVAILABLE_TEXT = (
    "The sandbox could not check credits, so nothing ran. Try once more in a "
    "minute. If it fails again, an admin can contact support."
)
#: A fault that a second try cannot repair (task 6028): the meter is off or has
#: no key, or the Console refuses this member. It is not about the credits left.
BLOCKED_TEXT = (
    "The sandbox could not check credits, so nothing ran. Another try gives the "
    "same answer. An admin can contact support to repair this."
)
NO_MEMBER_TEXT = (
    "The sandbox runs only for a signed-in member, so nothing ran. Sign in, and "
    "ask again in a chat."
)
#: The text of a step that waited past the queue limit (SBX-7a contract).
QUEUE_TEXT = "The sandbox did not start in time, so nothing ran. Try again later."

#: The refusal reasons, for the log line and the tests.
REASON_OFF = "meter_off"
REASON_UNWIRED = "unwired"
REASON_NO_MEMBER = "no_member"
REASON_CAP = "insufficient_credits"
REASON_RUN_LIMIT = "run_ceiling_exceeded"
REASON_UNPRICED = "sandbox_unpriced"
REASON_UNAVAILABLE = "console_unavailable"
REASON_REFUSED = "console_refused"
REASON_MISMATCH = "org_mismatch"
REASON_QUEUE = "queue_timeout"

#: The shapes that the Console takes (``customer_console.main``). A run id
#: of another shape is not sent, so the admit never answers 422 for it.
_RUN_ID = re.compile(r"^[A-Za-z0-9._:-]{1,200}$")
_OUTCOME = re.compile(r"^[a-z][a-z_]{0,31}$")
_UUID4 = r"[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}"


class MeterRefused(Exception):
    """The meter refused the step before its lease. ``text`` is the fixed
    chat text, and ``reason`` is the word of the log line."""

    def __init__(self, reason: str, text: str) -> None:
        self.reason = reason
        self.text = text
        super().__init__(reason)


#: The values of ``sandbox_meter_mode``. Any other value reads as ``off``.
MODE_OFF = "off"
MODE_ON = "on"
MODE_INCLUDED = "included"
MODES: frozenset[str] = frozenset({MODE_OFF, MODE_ON, MODE_INCLUDED})


def meter_mode() -> str:
    """``on``, ``included`` or ``off``. Any other value of
    ``sandbox_meter_mode`` is ``off``, so a typo fails closed."""
    raw = str(getattr(get_settings(), "sandbox_meter_mode", MODE_OFF) or MODE_OFF)
    mode = raw.strip().lower()
    return mode if mode in MODES else MODE_OFF


def _production() -> bool:
    """True outside dev. The one rule is ``sandbox_broker.production_mode``.
    A fault reads as production, so the step fails closed."""
    try:
        from orchestrator.sandbox_broker import production_mode

        return bool(production_mode(get_settings()))
    except Exception:
        return True


def _member() -> str:
    """The PROVEN member of the run, or ``''`` (H-73, H-165).

    The one idiom: ``write_artifact._verified_member``, then the address test
    of ``memory_tools.run_member_address``. A claim never passes.
    """
    try:
        from acb_skills.memory_tools import run_member_address
        from acb_skills.write_artifact import _verified_member

        return run_member_address(_verified_member()) or ""
    except Exception:
        return ""


def _run_id() -> str | None:
    """The run id of the binding, when the Console takes its shape."""
    try:
        from acb_skills.write_artifact import artifact_context

        raw = str((artifact_context() or {}).get("run_id") or "").strip()
    except Exception:
        return None
    return raw if _RUN_ID.fullmatch(raw) else None


async def _bound_slug(org: str) -> str | None:
    """The slug of the bound tenant org, or ``None`` when it cannot be read.

    ``organization`` is the tenant registry and carries no RLS policy. The
    read still goes through the one seam, ``tenant_session``. Only a lost
    connection gets one more try (task 6028), because it ends in a moment.
    """
    from acb_common.db import tenant_session
    from sqlalchemy import text
    from sqlalchemy.exc import DBAPIError, InterfaceError, OperationalError

    for attempt in (1, 2):
        try:
            async with tenant_session(org) as db:
                row = (await db.execute(
                    text("SELECT slug FROM organization WHERE id = CAST(:o AS uuid)"),
                    {"o": org},
                )).first()
        except Exception as exc:
            _log.warning("sandbox.meter.slug_unreadable", error=type(exc).__name__,
                         attempt=attempt)
            lost = isinstance(exc, OperationalError | InterfaceError | ConnectionError) or (
                isinstance(exc, DBAPIError) and exc.connection_invalidated)
            if not lost:
                return None
            if attempt == 1:
                await asyncio.sleep(CHECK_RETRY_S)
            continue
        return None if row is None or not row[0] else str(row[0])
    return None


async def _ask_admit(step: MeteredStep) -> tuple[int, dict[str, Any]]:
    """The admit at the Console, with one more try when no connection opened.

    🔴 Only then. A request that the Console may have read can hold credits,
    and a second admit would hold them twice (the hard cap).
    """
    from acb_auth import console_resolve

    def ask() -> Awaitable[tuple[int, dict[str, Any]]]:
        return console_resolve.sandbox_admit_on_console(
            member=step.member, member_proven=True, kind=step.kind,
            budget_s=step.budget_s, run_id=_run_id(),
        )

    try:
        return await ask()
    except console_resolve.ConsoleSandboxUnavailable as exc:
        if not isinstance(exc.__cause__, httpx.ConnectError | httpx.ConnectTimeout):
            raise
    await asyncio.sleep(CHECK_RETRY_S)
    return await ask()


def _credits(raw: Any) -> Decimal | None:
    """``billed_credits`` as a Decimal of 0 or more, or ``None``."""
    try:
        value = Decimal(str(raw))
    except (InvalidOperation, ValueError, TypeError):
        return None
    return value if value.is_finite() and value >= 0 else None


def _refusal_reason(status: int, body: dict[str, Any]) -> tuple[str, str]:
    """The reason and the chat text of an admit verdict that is not 200."""
    detail = body.get("detail") if isinstance(body, dict) else None
    reason = detail.get("reason") if isinstance(detail, dict) else None
    if status == 409 and reason == REASON_UNPRICED:
        return REASON_UNPRICED, UNPRICED_TEXT
    if status == 402:
        return REASON_CAP, CAP_TEXT
    if status == 403 and reason == REASON_RUN_LIMIT:
        return REASON_RUN_LIMIT, RUN_LIMIT_TEXT
    return REASON_REFUSED, BLOCKED_TEXT


def _log_refused(org: str, kind: str, reason: str, **fields: Any) -> None:
    _log.warning("sandbox.meter.refused", org=org, kind=kind, reason=reason, **fields)


@dataclass
class MeteredStep:
    """One step under the meter. ``metered`` is False with the mode off or
    ``included``.

    ``billed`` is the figure that the Console answered at the record, or
    ``None``: the mode is off or ``included``, or the record failed. It goes into
    ``user_tool_runs.credits`` (decision 6).
    """

    kind: str
    budget_s: int
    org: str
    metered: bool
    member: str = ""
    request_id: str | None = None
    outcome: str | None = None
    billed: Decimal | None = None
    _lease_start: float | None = field(default=None, repr=False)
    _lease_end: float | None = field(default=None, repr=False)
    _void: bool = field(default=False, repr=False)

    async def lease(self, acquire: Awaitable[T]) -> T:
        """Await the acquire of a container, and start the clock when it ends.

        With the meter on, the wait stops after :data:`SANDBOX_MAX_QUEUE_S`.
        The step then records 0 seconds and raises :class:`MeterRefused`.
        With the mode off it only awaits, as before.
        """
        if not self.metered:
            result = await acquire
        else:
            try:
                result = await asyncio.wait_for(acquire, SANDBOX_MAX_QUEUE_S)
            except TimeoutError:
                self.outcome = REASON_QUEUE
                _log_refused(self.org, self.kind, REASON_QUEUE)
                raise MeterRefused(REASON_QUEUE, QUEUE_TEXT) from None
        self._lease_start = time.monotonic()
        return result

    async def run(self, call: Awaitable[T]) -> T:
        """Await *call* as the whole lease. ``compute_run`` uses it, because
        ``run_compute`` acquires, runs and removes its container in one call."""
        self._lease_start = time.monotonic()
        try:
            return await call
        finally:
            self.end_lease()

    def end_lease(self) -> None:
        """Stop the clock. Idempotent: the first call wins."""
        if self._lease_start is not None and self._lease_end is None:
            self._lease_end = time.monotonic()

    def void(self) -> None:
        """Mark that no code ran, so the step records 0 seconds."""
        self._void = True

    def seconds(self) -> int:
        """The wall seconds of the lease, rounded up (decision 4).

        0 when no lease started or the step is void. Never more than the
        budget plus the slack, and never more than the Console takes.
        """
        if self._void or self._lease_start is None:
            return 0
        end = self._lease_end if self._lease_end is not None else time.monotonic()
        raw = max(end - self._lease_start, 0.0)
        cap = min(self.budget_s + SANDBOX_RECORD_SLACK_S,
                  SANDBOX_MAX_BUDGET_S + SANDBOX_RECORD_SLACK_S)
        return min(math.ceil(raw), cap)


def _budget(kind: str, budget_s: int) -> int:
    if kind not in KINDS:
        raise ValueError("a sandbox step kind is build, run or compute")
    try:
        value = int(budget_s)
    except (TypeError, ValueError):
        raise ValueError("budget_s is an integer") from None
    return max(1, min(value, SANDBOX_MAX_BUDGET_S))


async def _admit(step: MeteredStep) -> None:
    """Admit *step* at the Console, or raise :class:`MeterRefused`."""
    from acb_auth import console_resolve

    if console_resolve.sandbox_meter_credential() is None:
        _log_refused(step.org, step.kind, REASON_UNWIRED)
        raise MeterRefused(REASON_UNWIRED, BLOCKED_TEXT)
    if not step.member:
        _log_refused(step.org, step.kind, REASON_NO_MEMBER)
        raise MeterRefused(REASON_NO_MEMBER, NO_MEMBER_TEXT)
    slug = await _bound_slug(step.org)
    if not slug:
        _log_refused(step.org, step.kind, REASON_UNAVAILABLE, why="slug")
        raise MeterRefused(REASON_UNAVAILABLE, UNAVAILABLE_TEXT)
    try:
        status, body = await _ask_admit(step)
    except console_resolve.ConsoleSandboxUnavailable as exc:
        _log_refused(step.org, step.kind, REASON_UNAVAILABLE, why=str(exc)[:80])
        raise MeterRefused(REASON_UNAVAILABLE, UNAVAILABLE_TEXT) from None
    if status != 200:
        reason, chat = _refusal_reason(status, body)
        _log_refused(step.org, step.kind, reason, status=status)
        raise MeterRefused(reason, chat)
    request_id = str(body.get("request_id") or "")
    if not re.fullmatch(rf"sbx-{step.kind}-{_UUID4}", request_id):
        # No id to record: the Console sweeper frees the hold.
        _log_refused(step.org, step.kind, REASON_UNAVAILABLE, why="request_id")
        raise MeterRefused(REASON_UNAVAILABLE, UNAVAILABLE_TEXT)
    step.request_id = request_id
    if str(body.get("organization_slug") or "") != slug:
        # 🔴 The Console would bill another org. Give the hold back with a
        # record of 0 seconds, then refuse (decision 2).
        step.outcome = REASON_MISMATCH
        step.void()
        _log_refused(step.org, step.kind, REASON_MISMATCH)
        await _record(step)
        raise MeterRefused(REASON_MISMATCH, BLOCKED_TEXT)
    _log.info("sandbox.meter.admit", org=step.org, kind=step.kind,
              budget_s=step.budget_s, hold=str(body.get("hold_credits") or ""))


async def _record(step: MeteredStep) -> None:
    """Post the record of *step*, with up to :data:`RECORD_TRIES` tries.

    Never raises. A transport fault or a 5xx tries again with the same
    ``request_id``. Any other answer stops: a 409 ``sandbox_no_admit`` or a
    422 is a fault that a retry cannot repair.
    """
    from acb_auth import console_resolve

    if step.request_id is None:
        return
    outcome = step.outcome if step.outcome and _OUTCOME.fullmatch(step.outcome) else "ended"
    seconds = step.seconds()
    status: int | str = "none"
    for attempt in range(RECORD_TRIES):
        if attempt:
            await asyncio.sleep(RECORD_BACKOFF_S[min(attempt - 1, len(RECORD_BACKOFF_S) - 1)])
        try:
            status, body = await console_resolve.sandbox_record_on_console(
                member=step.member, member_proven=True, request_id=step.request_id,
                kind=step.kind, seconds=seconds, outcome=outcome,
            )
        except console_resolve.ConsoleSandboxUnavailable as exc:
            status = f"unavailable:{str(exc)[:40]}"
            continue
        except Exception as exc:
            status = f"fault:{type(exc).__name__}"
            break
        if status == 200:
            step.billed = _credits(body.get("billed_credits"))
            _log.info("sandbox.meter.record", org=step.org, kind=step.kind,
                      seconds=seconds, outcome=outcome, billed=str(step.billed))
            return
        break
    _log.warning("sandbox.meter.record_failed", org=step.org, kind=step.kind,
                 seconds=seconds, outcome=outcome, status=str(status))


async def _record_shielded(step: MeteredStep) -> None:
    """Run the record so that a cancel of the step cannot stop it.

    A cancel during the wait still waits for the record, then goes on up.
    """
    task = asyncio.ensure_future(_record(step))
    try:
        await asyncio.shield(task)
    except asyncio.CancelledError:
        await asyncio.wait({task})
        raise


@contextlib.asynccontextmanager
async def metered_step(kind: SandboxKind, budget_s: int, *, org: str) -> AsyncIterator[MeteredStep]:
    """Meter one sandbox step: admit before the lease, record after it.

    *org* is the org of the run binding, which the caller read (R5). It is
    never a tool argument. *budget_s* is the longest lease of the step, 1 to
    :data:`SANDBOX_MAX_BUDGET_S`. The Console holds its price plus 60 s.

    Raises :class:`MeterRefused` before the block when the meter refuses.
    The block gets a :class:`MeteredStep`. Its lease starts at
    :meth:`MeteredStep.lease` or :meth:`MeteredStep.run`, and ends at
    :meth:`MeteredStep.end_lease` or at the end of the block. The record
    runs in the ``finally``, also on a cancel or a fault.
    """
    budget = _budget(kind, budget_s)
    bound = str(org or "").strip()
    mode = meter_mode()
    if mode == MODE_INCLUDED:
        # Task 5511: no Console call and no key. The step is not ``metered``,
        # so the callers write their rows as with the mode off in dev.
        included = MeteredStep(kind=kind, budget_s=budget, org=bound, metered=False)
        try:
            yield included
            if included.outcome is None:
                included.outcome = "ok"
        except asyncio.CancelledError:
            included.outcome = included.outcome or "cancelled"
            raise
        except BaseException:
            included.outcome = included.outcome or "fault"
            raise
        finally:
            included.end_lease()
            _log.info("sandbox.meter.included", org=bound, kind=kind,
                      seconds=included.seconds(), outcome=included.outcome)
        return
    if mode != MODE_ON:
        if _production():
            _log_refused(bound, kind, REASON_OFF)
            raise MeterRefused(REASON_OFF, BLOCKED_TEXT)
        yield MeteredStep(kind=kind, budget_s=budget, org=bound, metered=False)
        return
    step = MeteredStep(kind=kind, budget_s=budget, org=bound, metered=True, member=_member())
    if not bound:
        _log_refused(bound, kind, REASON_UNAVAILABLE, why="org")
        raise MeterRefused(REASON_UNAVAILABLE, UNAVAILABLE_TEXT)
    await _admit(step)
    try:
        yield step
        if step.outcome is None:
            step.outcome = "ok"
    except asyncio.CancelledError:
        step.outcome = step.outcome or "cancelled"
        raise
    except MeterRefused:
        step.outcome = step.outcome or "refused"
        raise
    except BaseException:
        step.outcome = step.outcome or "fault"
        raise
    finally:
        step.end_lease()
        await _record_shielded(step)


__all__ = [
    "BLOCKED_TEXT",
    "CAP_TEXT",
    "KINDS",
    "MODES",
    "MODE_INCLUDED",
    "MODE_OFF",
    "MODE_ON",
    "NO_MEMBER_TEXT",
    "QUEUE_TEXT",
    "RUN_LIMIT_TEXT",
    "SANDBOX_MAX_BUDGET_S",
    "SANDBOX_MAX_QUEUE_S",
    "SANDBOX_RECORD_SLACK_S",
    "UNAVAILABLE_TEXT",
    "UNPRICED_TEXT",
    "MeterRefused",
    "MeteredStep",
    "meter_mode",
    "metered_step",
]
