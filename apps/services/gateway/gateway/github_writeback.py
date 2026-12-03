"""The write-back to GitHub issues: the renderer, the ledger and the sender (SF-8a).

Spec: ``project-docs/specs/software_factory.md`` §4.3.1 to §4.3.3 (task 4315).
For a repo that opted in, Metorite posts one comment on the issue at each of
three steps: ``triaged``, ``in_progress`` and ``live``. At ``live`` the issue
closes too. The hooks of SF-8b (task 4391) are :func:`on_claim`,
:func:`on_triaged` and :func:`on_release`. Each asks the gate first, maps the
task through ``pm_github_issues`` (:func:`task_issues`) and enqueues in a
savepoint, so a failure never fails the change of the caller.

* **The renderer** (:func:`render`) is pure, and it takes no task text by
  construction. The words are fixed (§4.3.1 item 1). The release name comes
  from ``live_at``, rounded down to the D194 slot (:func:`release_slot`). The
  only link is the merged pull request of the same repo, on ``live``. Each
  body ends with the hidden marker ``<!-- metorite:sf8:<step> -->``.
* **The ledger** is ``pm_github_writeback`` (migration 557): one row for each
  step of one issue, ``posted`` or ``skipped``. This module is its ONE writer.
* **The sender** is the detached, idempotent job kind :data:`KIND`. It calls
  GitHub ONLY through ``github_app.installation_call``, with the installation
  of the org's ``app`` row (``github_sync.installation_of_org``). An org with
  no ``app`` row gets no write. A ledger row with a comment id is edited. With
  no row, the handler first reads the App's comments on the issue. A comment
  that holds the marker of the step is edited, so a crash between the POST
  and the ledger write never gives a second comment (§4.3.1 item 6). Only
  then does the handler POST. GitHub's 403, 404, 410 and 422 end the job with
  no retry, and the row reads ``skipped``. A rate limit, a 5xx or a failed
  call raises, and the queue retries with its backoff (§4.3.1 item 7).
* **The order** (§4.3.1 item 8). A ``triaged`` or ``in_progress`` step that
  comes after ``live`` posts nothing.

**The gate.** ``github_app.github_app_org_allowed(org)``, then
``GITHUB_WRITEBACK_ORGS`` (:func:`writeback_org_listed`, the one reader),
then the repo opt-in. SF-8b: the handler reads ``pm_github_repos`` again at
send time (:func:`_repo_on`), and the row wins over the payload.
The handler asks the gate again at send time, so a flag that went off after
the enqueue sends nothing.

**Tenancy (R5).** The org of a job comes from the worker, never from the
payload. Each statement runs in ``tenant_session(org)`` and names the bound
org. No session stays open across a GitHub call.

Fences: ``tests/unit/test_github_writeback.py`` (the renderer, a fake GitHub,
the gate, and a source fence that this module names neither legacy token
reader) and ``tests/unit/test_github_writeback_r8.py`` (FORCE RLS, the
unique key, two orgs).
"""

from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta
from typing import Any

from acb_common import get_logger, get_settings
from acb_common.brand import branded
from sqlalchemy import text

from gateway import github_sync
from gateway.connections import github_app
from gateway.db import tenant_session
from gateway.jobs import queue, worker

_log = get_logger("gateway.github_writeback")

#: The job kind of the sender.
KIND = "github.writeback"
#: What the kind may do (BR-7a). The owner flips the flag (CLAUDE.md §3a rule 3).
POLICY = (
    "SF-8: only an org that GITHUB_APP_ORGS and GITHUB_WRITEBACK_ORGS list, "
    "and only a repo that opted in to write-back; fixed words, never task text; "
    "one comment for each step, and a retry edits it"
)

#: The three steps, in the order of the work.
STEP_TRIAGED = "triaged"
STEP_IN_PROGRESS = "in_progress"
STEP_LIVE = "live"
STEPS: tuple[str, ...] = (STEP_TRIAGED, STEP_IN_PROGRESS, STEP_LIVE)

#: The verdicts of a triaged step. Only ``duplicate`` changes the words.
VERDICTS: tuple[str, ...] = ("duplicate", "related", "new")

#: The D194 release slots, in UTC.
SLOTS: tuple[tuple[int, int], ...] = ((5, 30), (13, 30), (21, 30))

#: GitHub answers that mean the issue cannot take the comment. No retry.
REFUSED: frozenset[int] = frozenset({403, 404, 410, 422})

#: The pages of 100 comments that the marker search reads, at most.
MARKER_PAGES = 10

#: The fixed words (§4.3.1 item 1).
WORDS_DUPLICATE_OF = branded("Triaged in Metorite: a duplicate of #{number}.")
WORDS_DUPLICATE_KNOWN = branded("Triaged in Metorite: a duplicate of a known issue.")
WORDS_PLANNED = branded("Triaged in Metorite: planned.")
WORDS_IN_PROGRESS = branded("In progress in Metorite.")
WORDS_LIVE = "Fixed. Live in the {time} UTC release of {date}."
WORDS_LINK = "The fix: {url}"

_REF_RE = re.compile(r"\A([A-Za-z0-9._-]{1,100}/[A-Za-z0-9._-]{1,100})#([1-9][0-9]{0,9})\Z")
_MAX_ID = 2**63 - 1
_MAX_NUMBER = 2**31 - 1


class WritebackRetry(Exception):
    """GitHub answered a rate limit, a 5xx or an odd status. The queue retries.
    The message is a short code, never a body or a token."""


class _Refused(Exception):
    """GitHub answered one of :data:`REFUSED`. The step is skipped."""

    def __init__(self, status: int) -> None:
        super().__init__(f"status_{status}")
        self.status = status


# ── The gate ────────────────────────────────────────────────────────────────


def writeback_org_listed(organization_id: str | None) -> bool:
    """True when ``GITHUB_WRITEBACK_ORGS`` names *organization_id*, or holds ``*``.

    The ONE reader of the flag. Empty, the default, means no org. It reads
    ``get_settings()`` on each call, so a flag reload applies with no restart.
    """
    org = str(organization_id or "").strip().lower()
    if not org:
        return False
    raw = str(getattr(get_settings(), "github_writeback_orgs", "") or "")
    listed = {p.strip().lower() for p in raw.split(",") if p.strip()}
    return "*" in listed or org in listed


def writeback_allowed(organization_id: str | None) -> bool:
    """The org gate of §4.3.2: the App is on for the org, then the flag."""
    return github_app.github_app_org_allowed(organization_id) and writeback_org_listed(
        organization_id)


# ── The renderer (pure) ─────────────────────────────────────────────────────


def release_slot(live_at: datetime) -> datetime:
    """The D194 slot that *live_at* falls in: the latest slot at or before it.

    A time before 05:30 UTC rounds down to the 21:30 slot of the day before.
    """
    if live_at.tzinfo is None:
        raise ValueError("live_at needs a UTC offset")
    at = live_at.astimezone(UTC)
    for hour, minute in reversed(SLOTS):
        slot = datetime(at.year, at.month, at.day, hour, minute, tzinfo=UTC)
        if at >= slot:
            return slot
    day = at - timedelta(days=1)
    hour, minute = SLOTS[-1]
    return datetime(day.year, day.month, day.day, hour, minute, tzinfo=UTC)


def marker(step: str) -> str:
    """The hidden marker that ends the body of *step*."""
    return f"<!-- metorite:sf8:{step} -->"


def _same_repo_number(ref: str | None, full_name: str) -> int | None:
    """The number of *ref* (``owner/repo#N``) when it is of *full_name*."""
    match = _REF_RE.match(ref or "")
    if match is None or match.group(1).lower() != full_name.lower():
        return None
    return int(match.group(2))


def render(step: str, *, full_name: str, verdict: str | None = None,
           duplicate_of: str | None = None, live_at: datetime | None = None,
           pr_ref: str | None = None) -> str:
    """The body of one comment. Pure. It takes no task text by construction.

    *duplicate_of* and *pr_ref* are ``owner/repo#N``. Each one shows only when
    it is of *full_name*. A link never points to a Metorite page.
    """
    if github_sync.split_repo(full_name) is None:
        raise ValueError("full_name must be owner/repo")
    if step == STEP_TRIAGED:
        if verdict == "duplicate":
            number = _same_repo_number(duplicate_of, full_name)
            words = (WORDS_DUPLICATE_OF.format(number=number) if number is not None
                     else WORDS_DUPLICATE_KNOWN)
        else:
            words = WORDS_PLANNED
    elif step == STEP_IN_PROGRESS:
        words = WORDS_IN_PROGRESS
    elif step == STEP_LIVE:
        if live_at is None:
            raise ValueError("a live step needs live_at")
        slot = release_slot(live_at)
        words = WORDS_LIVE.format(time=slot.strftime("%H:%M"), date=slot.strftime("%Y-%m-%d"))
        number = _same_repo_number(pr_ref, full_name)
        if number is not None:
            url = f"{github_app.WEB_BASE}/{full_name}/pull/{number}"
            words += "\n\n" + WORDS_LINK.format(url=url)
    else:
        raise ValueError(f"step must be one of {STEPS}")
    return f"{words}\n\n{marker(step)}"


# ── The payload ─────────────────────────────────────────────────────────────


def _positive(value: Any, ceiling: int) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value if 0 < value <= ceiling else None


def _parse_time(value: Any) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        at = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return at if at.tzinfo is not None else None


def build_payload(*, repo_id: int, full_name: str, writeback_enabled: bool,
                  issue_number: int, step: str, verdict: str | None = None,
                  duplicate_of: str | None = None, live_at: datetime | None = None,
                  pr_ref: str | None = None) -> dict[str, Any]:
    """The job payload of one step. It holds ids and fixed facts only, never
    task text. Raises :class:`ValueError` on a bad value."""
    payload: dict[str, Any] = {
        "repo_id": repo_id, "full_name": full_name,
        "writeback_enabled": writeback_enabled, "issue_number": issue_number,
        "step": step,
    }
    if verdict is not None:
        payload["verdict"] = verdict
    if duplicate_of is not None:
        payload["duplicate_of"] = duplicate_of
    if live_at is not None:
        payload["live_at"] = live_at.astimezone(UTC).isoformat()
    if pr_ref is not None:
        payload["pr_ref"] = pr_ref
    if parse_payload(payload) is None:
        raise ValueError("a bad write-back payload")
    return payload


def parse_payload(payload: dict[str, Any]) -> dict[str, Any] | None:
    """The checked facts of *payload*, or ``None``. Every other key is dropped,
    so no text that a caller adds can reach a body."""
    repo_id = _positive(payload.get("repo_id"), _MAX_ID)
    issue = _positive(payload.get("issue_number"), _MAX_NUMBER)
    full_name = payload.get("full_name")
    step = payload.get("step")
    enabled = payload.get("writeback_enabled")
    if (repo_id is None or issue is None or not isinstance(full_name, str)
            or github_sync.split_repo(full_name) is None or step not in STEPS
            or not isinstance(enabled, bool)):
        return None
    verdict = payload.get("verdict")
    if verdict is not None and verdict not in VERDICTS:
        return None
    facts: dict[str, Any] = {
        "repo_id": repo_id, "issue_number": issue, "full_name": full_name,
        "step": step, "writeback_enabled": enabled, "verdict": verdict,
        "duplicate_of": None, "live_at": None, "pr_ref": None,
    }
    for key in ("duplicate_of", "pr_ref"):
        value = payload.get(key)
        if value is not None:
            if not isinstance(value, str) or _REF_RE.match(value) is None:
                return None
            facts[key] = value
    if step == STEP_LIVE:
        facts["live_at"] = _parse_time(payload.get("live_at"))
        if facts["live_at"] is None:
            return None
    return facts


def dedupe_key(repo_id: int, issue_number: int, step: str) -> str:
    """One live job for each step of one issue."""
    return f"sf8:{int(repo_id)}:{int(issue_number)}:{step}"


async def enqueue_step(db: Any, org: str, *, repo_id: int, full_name: str,
                       writeback_enabled: bool, issue_number: int, step: str,
                       verdict: str | None = None, duplicate_of: str | None = None,
                       live_at: datetime | None = None, pr_ref: str | None = None,
                       now: datetime | None = None,
                       run_at: datetime | None = None) -> queue.Enqueued | None:
    """Queue the job of one step in the tenant transaction of *db*, or ``None``.

    *org* is the bound tenant of *db*, never request input. Nothing is queued
    when the gate is off or the repo did not opt in. SF-8b calls this.
    *run_at* is the earliest run, *now* when it is None.
    """
    if writeback_enabled is not True or not writeback_allowed(org):
        return None
    payload = build_payload(
        repo_id=repo_id, full_name=full_name, writeback_enabled=writeback_enabled,
        issue_number=issue_number, step=step, verdict=verdict,
        duplicate_of=duplicate_of, live_at=live_at, pr_ref=pr_ref)
    return await queue.enqueue(db, KIND, payload, run_at=run_at,
                               dedupe_key=dedupe_key(repo_id, issue_number, step), now=now)


# ── The ledger ──────────────────────────────────────────────────────────────

_LEDGER_SQL = (
    "SELECT step, comment_id, state FROM pm_github_writeback "
    "WHERE organization_id = CAST(NULLIF(current_setting('app.tenant_id', true), '') AS uuid) "
    "AND repo_id = CAST(:repo_id AS bigint) AND issue_number = CAST(:issue AS integer) "
    "AND step IN (:step, 'live')"
)

_RECORD_SQL = (
    "INSERT INTO pm_github_writeback (repo_id, issue_number, step, comment_id, state) "
    "VALUES (CAST(:repo_id AS bigint), CAST(:issue AS integer), :step, "
    "CAST(:comment_id AS bigint), :state) "
    "ON CONFLICT (organization_id, repo_id, issue_number, step) DO UPDATE SET "
    "comment_id = COALESCE(EXCLUDED.comment_id, pm_github_writeback.comment_id), "
    "state = EXCLUDED.state, posted_at = now()"
)


async def _ledger(org: str, facts: dict[str, Any]) -> dict[str, tuple[int | None, str]]:
    """``{step: (comment_id, state)}`` of this step and of ``live``."""
    async with tenant_session(org) as db:
        rows = (await db.execute(text(_LEDGER_SQL), {
            "repo_id": facts["repo_id"], "issue": facts["issue_number"],
            "step": facts["step"]})).fetchall()
    return {str(r.step): (int(r.comment_id) if r.comment_id is not None else None,
                          str(r.state)) for r in rows}


async def _record(org: str, claim: queue.Claim, facts: dict[str, Any],
                  comment_id: int | None, state: str) -> bool:
    """Write the ledger row of the step while the claim holds. False when
    another worker took the job."""
    async with tenant_session(org) as db:
        if not await queue.hold(db, claim):
            return False
        await db.execute(text(_RECORD_SQL), {
            "repo_id": facts["repo_id"], "issue": facts["issue_number"],
            "step": facts["step"], "comment_id": comment_id, "state": state})
    return True


async def _settle(org: str, claim: queue.Claim) -> None:
    async with tenant_session(org) as db:
        if await queue.hold(db, claim):
            await queue.complete(db, claim, now=datetime.now(UTC))


_REPO_ON_SQL = (
    "SELECT full_name FROM pm_github_repos "
    "WHERE organization_id = CAST(NULLIF(current_setting('app.tenant_id', true), '') AS uuid) "
    "AND repo_id = CAST(:repo_id AS bigint) AND issues_enabled "
    "AND coalesce(writeback_enabled, false)"
)


async def _repo_on(org: str, repo_id: int) -> str | None:
    """The ``full_name`` of the repo when it is on and opted in, else ``None``
    (§4.3.1 item 9). It fails closed: a missing row is ``None``."""
    async with tenant_session(org) as db:
        found = (await db.execute(text(_REPO_ON_SQL), {"repo_id": repo_id})).fetchone()
    return str(found.full_name) if found is not None else None


# ── The GitHub calls ────────────────────────────────────────────────────────


def _checked(answer: github_app.Answer) -> github_app.Answer:
    """*answer* when it is a success. Else raise :class:`_Refused` or
    :class:`WritebackRetry`. A rate limit comes before a 403 refusal."""
    if answer.rate_limited():
        raise WritebackRetry("rate_limited")
    if answer.ok:
        return answer
    if answer.status in REFUSED:
        raise _Refused(answer.status)
    raise WritebackRetry(f"status_{answer.status}")


def _comment_id(answer: github_app.Answer) -> int:
    body = answer.body if isinstance(answer.body, dict) else {}
    found = _positive(body.get("id"), _MAX_ID)
    if found is None:
        raise WritebackRetry("no_comment_id")
    return found


def _app_slug() -> str | None:
    try:
        return github_app.slug()
    except github_app.GitHubAppNotConfigured:
        return None


def _by_the_app(comment: dict[str, Any], slug: str | None) -> bool:
    """True when the App wrote *comment*."""
    user = comment.get("user") if isinstance(comment.get("user"), dict) else {}
    via = comment.get("performed_via_github_app")
    via_slug = via.get("slug") if isinstance(via, dict) else None
    if user.get("type") != "Bot":
        return False
    if slug is None:
        return via_slug is not None
    return via_slug == slug or user.get("login") == f"{slug}[bot]"


async def _find_marked(installation: int, repo: tuple[str, str], issue: int,
                       step: str) -> int | None:
    """The id of the App's comment on the issue that holds the marker of *step*."""
    slug = _app_slug()
    sign = marker(step)
    for page in range(1, MARKER_PAGES + 1):
        answer = _checked(await github_app.installation_call(
            installation, "GET",
            f"/repos/{repo[0]}/{repo[1]}/issues/{issue}/comments?per_page=100&page={page}"))
        items = answer.body if isinstance(answer.body, list) else []
        for item in items:
            if (isinstance(item, dict) and sign in str(item.get("body") or "")
                    and _by_the_app(item, slug)):
                found = _positive(item.get("id"), _MAX_ID)
                if found is not None:
                    return found
        if len(items) < 100:
            return None
    return None


async def _edit(installation: int, repo: tuple[str, str], comment_id: int, body: str) -> int:
    answer = _checked(await github_app.installation_call(
        installation, "PATCH", f"/repos/{repo[0]}/{repo[1]}/issues/comments/{comment_id}",
        json_body={"body": body}))
    return _comment_id(answer)


async def _post(installation: int, repo: tuple[str, str], issue: int, body: str) -> int:
    answer = _checked(await github_app.installation_call(
        installation, "POST", f"/repos/{repo[0]}/{repo[1]}/issues/{issue}/comments",
        json_body={"body": body}))
    return _comment_id(answer)


async def _close(installation: int, repo: tuple[str, str], issue: int) -> None:
    """Close the issue as completed (§4.3, Live). A refusal keeps the comment."""
    try:
        _checked(await github_app.installation_call(
            installation, "PATCH", f"/repos/{repo[0]}/{repo[1]}/issues/{issue}",
            json_body={"state": "closed", "state_reason": "completed"}))
    except _Refused as exc:
        _log.info("github_writeback.close_refused", status=exc.status)


# ── The handler ─────────────────────────────────────────────────────────────


async def send_step(org: str, payload: dict[str, Any], claim: queue.Claim) -> None:
    """The detached handler of :data:`KIND`. Idempotent: the ledger and the
    marker search make a second try edit, never post twice."""
    facts = parse_payload(payload)
    if facts is None:
        async with tenant_session(org) as db:
            await queue.give_up(db, claim, "bad_payload: the write-back payload is not valid",
                                now=datetime.now(UTC))
        return
    if not facts["writeback_enabled"] or not writeback_allowed(org):
        await _settle(org, claim)
        return
    # SF-8b (decision A): the repo row decides at send time, not the payload.
    # A repo that is gone, turned off or opted out sends nothing.
    full_name = await _repo_on(org, facts["repo_id"])
    if full_name is None or github_sync.split_repo(full_name) is None:
        _log.info("github_writeback.repo_not_on")
        await _settle(org, claim)
        return
    facts["full_name"] = full_name
    installation = await github_sync.installation_of_org(org)
    if installation is None:
        _log.info("github_writeback.no_app_installation")
        await _settle(org, claim)
        return
    step = facts["step"]
    ledger = await _ledger(org, facts)
    if step != STEP_LIVE and STEP_LIVE in ledger:
        await _settle(org, claim)
        return
    comment_id, state = ledger.get(step, (None, ""))
    if state == "skipped":
        await _settle(org, claim)
        return
    repo = github_sync.split_repo(facts["full_name"])
    assert repo is not None  # parse_payload checked it
    body = render(step, full_name=facts["full_name"], verdict=facts["verdict"],
                  duplicate_of=facts["duplicate_of"], live_at=facts["live_at"],
                  pr_ref=facts["pr_ref"])
    try:
        if comment_id is None:
            comment_id = await _find_marked(installation, repo, facts["issue_number"], step)
        if comment_id is not None:
            comment_id = await _edit(installation, repo, comment_id, body)
        else:
            comment_id = await _post(installation, repo, facts["issue_number"], body)
    except _Refused as exc:
        _log.info("github_writeback.refused", status=exc.status, step=step)
        if await _record(org, claim, facts, comment_id, "skipped"):
            await _settle(org, claim)
        return
    if not await _record(org, claim, facts, comment_id, "posted"):
        return
    if step == STEP_LIVE:
        await _close(installation, repo, facts["issue_number"])
    await _settle(org, claim)


# ── The hooks (SF-8b) ───────────────────────────────────────────────────────

#: The Live jobs of one release record that come due together (decision D).
MAX_LIVE_JOBS = 100
#: The wait between two such batches (SF-8d). One Live job writes twice (the
#: comment and the close), so 100 jobs each 30 minutes make 400 writes in an
#: hour for one record. GitHub's limit on new content is near 500.
LIVE_BATCH_GAP = timedelta(minutes=30)

#: The issue links of the tasks: the ``pm_github_issues`` join (SF-7), never
#: ``pm_intake.source``. ``enabled`` is the repo opt-in AND the issues switch.
_TASK_ISSUES_SQL = (
    "SELECT gi.task_id::text AS task_id, gi.repo_id, gi.issue_number, r.full_name, "
    "(r.issues_enabled AND coalesce(r.writeback_enabled, false)) AS enabled "
    "FROM pm_github_issues gi "
    "JOIN pm_github_repos r ON r.organization_id = gi.organization_id "
    "AND r.repo_id = gi.repo_id "
    "WHERE gi.task_id = ANY(CAST(:ids AS uuid[])) "
    "AND gi.organization_id = CAST(NULLIF(current_setting('app.tenant_id', true), '') AS uuid) "
    "ORDER BY gi.repo_id, gi.issue_number"
)

#: The tasks of the pull request references of a release record (as
#: ``work_stage._RELEASES_SQL`` joins them).
_REF_TASKS_SQL = (
    "SELECT DISTINCT task_id::text AS task_id, ref FROM pm_task_refs "
    "WHERE ref = ANY(CAST(:refs AS text[])) AND kind = 'pull_request' "
    "AND provider = 'github' "
    "AND organization_id = CAST(NULLIF(current_setting('app.tenant_id', true), '') AS uuid) "
    "ORDER BY task_id, ref"
)


async def task_issues(db: Any, task_ids: list[str]) -> list[dict[str, Any]]:
    """The GitHub issues of *task_ids*: ``task_id``, ``repo_id``,
    ``full_name``, ``writeback_enabled`` and ``issue_number``. The ONE
    task-to-issue map of the hooks. *db* is a tenant session."""
    if not task_ids:
        return []
    rows = (await db.execute(text(_TASK_ISSUES_SQL), {"ids": list(task_ids)})).fetchall()
    return [{"task_id": str(r.task_id), "repo_id": int(r.repo_id),
             "full_name": str(r.full_name), "writeback_enabled": bool(r.enabled),
             "issue_number": int(r.issue_number)} for r in rows]


async def _enqueue_safe(db: Any, org: str, link: dict[str, Any], step: str,
                        **facts: Any) -> bool:
    """:func:`enqueue_step` in a savepoint. A failure logs its class only and
    never fails the change of the caller."""
    try:
        async with db.begin_nested():
            got = await enqueue_step(
                db, org, repo_id=link["repo_id"], full_name=link["full_name"],
                writeback_enabled=link["writeback_enabled"],
                issue_number=link["issue_number"], step=step, **facts)
    except Exception as exc:
        _log.warning("github_writeback.enqueue_failed", step=step, error=type(exc).__name__)
        return False
    return got is not None


async def _links(db: Any, task_ids: list[str], step: str) -> list[dict[str, Any]]:
    """:func:`task_issues` in a savepoint. A failure answers no link."""
    try:
        async with db.begin_nested():
            return await task_issues(db, task_ids)
    except Exception as exc:
        _log.warning("github_writeback.map_failed", step=step, error=type(exc).__name__)
        return []


async def on_claim(db: Any, org: str | None, task_id: str) -> int:
    """The In progress hook of ``claim_task``. *org* is the bound tenant of
    *db*. The gate runs first, so with the flag off no SQL runs. Answers the
    count of queued jobs."""
    if not org or not writeback_allowed(org):
        return 0
    count = 0
    for link in await _links(db, [str(task_id)], STEP_IN_PROGRESS):
        count += await _enqueue_safe(db, org, link, STEP_IN_PROGRESS)
    return count


async def on_triaged(db: Any, org: str | None, task_id: str, *,
                     duplicate_of_task_id: str | None = None) -> int:
    """The Triaged hook of a person's ruling: accept (planned) or duplicate.
    With *duplicate_of_task_id*, the words name the issue of the original
    when it is of the same repo (the renderer checks that)."""
    if not org or not writeback_allowed(org):
        return 0
    ids = [str(task_id)]
    if duplicate_of_task_id is not None:
        ids.append(str(duplicate_of_task_id))
    links = await _links(db, ids, STEP_TRIAGED)
    facts: dict[str, Any] = {}
    if duplicate_of_task_id is not None:
        original = next((x for x in links if x["task_id"] == str(duplicate_of_task_id)), None)
        facts["verdict"] = "duplicate"
        ref = (f"{original['full_name']}#{original['issue_number']}"
               if original is not None else "")
        if _REF_RE.match(ref):
            facts["duplicate_of"] = ref
    count = 0
    for link in links:
        if link["task_id"] == str(task_id):
            count += await _enqueue_safe(db, org, link, STEP_TRIAGED, **facts)
    return count


async def on_release(db: Any, org: str | None, pr_refs: list[str],
                     live_at: datetime | None) -> int:
    """The Live hook of the release record: one job for each issue of the
    tasks of *pr_refs*, for repos that opted in. At most
    :data:`MAX_LIVE_JOBS` of them come due together. Each next batch waits
    :data:`LIVE_BATCH_GAP` more, so no issue loses its comment (SF-8d)."""
    if not org or not writeback_allowed(org) or live_at is None or not pr_refs:
        return 0
    try:
        async with db.begin_nested():
            refs = (await db.execute(text(_REF_TASKS_SQL),
                                     {"refs": list(pr_refs)})).fetchall()
    except Exception as exc:
        _log.warning("github_writeback.map_failed", step=STEP_LIVE, error=type(exc).__name__)
        return 0
    by_task: dict[str, list[str]] = {}
    for r in refs:
        by_task.setdefault(str(r.task_id), []).append(str(r.ref))
    links = [x for x in await _links(db, sorted(by_task), STEP_LIVE)
             if x["writeback_enabled"]]
    if len(links) > MAX_LIVE_JOBS:
        _log.info("github_writeback.live_spread", found=len(links), cap=MAX_LIVE_JOBS)
    start = datetime.now(UTC)
    count = 0
    for index, link in enumerate(links):
        batch = index // MAX_LIVE_JOBS
        task_refs = by_task.get(link["task_id"], [])
        prefix = link["full_name"].lower() + "#"
        pr_ref = next((x for x in task_refs if x.lower().startswith(prefix)
                       and _REF_RE.match(x)), None)
        count += await _enqueue_safe(
            db, org, link, STEP_LIVE, live_at=live_at, pr_ref=pr_ref,
            run_at=start + batch * LIVE_BATCH_GAP if batch else None)
    return count


def register_jobs(*, replace: bool = False) -> None:
    """Register the kind. Safe to call twice with *replace*."""
    worker.register(KIND, send_step, mode="detached", idempotent=True, replace=replace,
                    effect="send", policy=POLICY)


register_jobs()


__all__ = [
    "KIND",
    "POLICY",
    "STEPS",
    "WritebackRetry",
    "build_payload",
    "dedupe_key",
    "enqueue_step",
    "marker",
    "on_claim",
    "on_release",
    "on_triaged",
    "parse_payload",
    "register_jobs",
    "release_slot",
    "render",
    "send_step",
    "task_issues",
    "writeback_allowed",
    "writeback_org_listed",
]
