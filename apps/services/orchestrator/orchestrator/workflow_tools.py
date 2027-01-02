"""Published workflows → orchestrator tools (spec workflows_app.md F13).

The sibling of ``app_tools.py``: agents get three plain async tools —
``list_workflows`` / ``run_workflow`` / ``get_workflow_run`` — so a
conversational request ("run the lead-intake flow on this") reuses a
GOVERNED automation instead of the agent improvising the steps. Three
generic tools rather than one tool per workflow: the catalog can grow to
dozens of workflows without bloating every agent's tool schema, and the
list→run pair is exactly how the LLM discovers what exists.

Calls go in-process to ``gateway.routes.workflows.service`` — the SAME
entrypoints the manual Run button and the API use, so concurrency caps,
run history, activity events, and the approval gates inside the workflow
behave identically no matter who triggered it. A run that pauses at a
Human-approval node reports itself as ``paused`` and tells the agent it
is waiting in the approvals inbox — the agent cannot bypass the gate.

Injected through ``_tool_injection``'s SAFE pipeline (same block as app
tools) so every call passes the risk-aware permission gate.

**The tenant (2026-10-15).** ``workflows`` and ``workflow_runs`` have FORCE
RLS. Each tool takes the org of the agent run from the run binding
(``executor._current_run_org()``) and passes it to the service, which reads
inside ``tenant_session(org)``. No tool takes an org argument, so tool input
never chooses the tenant (R5, R11). With no bound org, a tool refuses and
reads nothing. Fence: ``tests/unit/test_workflows_tool_rls_r8.py``.

**One yes before each run of a member's chat (task 6820).** ``run_workflow``
checks the workflow first, so a refusal shows no card. Then the member of the
run says yes to ONE card that names the workflow, its version and the whole
input. On WhatsApp the call parks for the Confirm button. Only then does the
run start, by id and in that version. A chat with no verified member starts
nothing. A run with no person (:func:`_no_person_reason`) has nobody to ask,
so it starts as before, with one log line. Everything that is not known reads
as a member's chat, so it asks or refuses. Fence:
``tests/unit/test_run_workflow_card.py``.
"""

from __future__ import annotations

import asyncio
import json
from typing import TYPE_CHECKING, Any

from acb_common import get_logger
from acb_common.paging import paged

if TYPE_CHECKING:
    from acb_skills.whatsapp_acts import CallCard

_log = get_logger("orchestrator.workflow_tools")

#: run_workflow's optional wait is capped so a tool call can never hang an
#: agent turn on a long-running workflow — poll get_workflow_run instead.
MAX_WAIT_SECONDS = 120
_POLL_INTERVAL_SECONDS = 2.0
_TERMINAL = {"succeeded", "failed", "cancelled", "paused"}
#: Workflows in one page of ``list_workflows`` (2026-10-15, agent reads page
#: part 2). Each carries its description, so a large catalog floods the
#: context. ``offset`` reads the next page.
WORKFLOWS_PAGE = 25

#: What a tool says when the run has no org. It reads nothing first.
NO_ORG = (
    "Workflows are not available here: this run has no organization bound, "
    "so no workflow can be listed or run."
)


#: SHARE-1e: what the tool adds when the cut hid a part of the output. It names
#: no person, no app and no record.
HIDDEN_NOTE = (
    "Some details of the record are hidden here. The owner of the app can see "
    "them in a private chat with me."
)


def _run_org() -> str | None:
    """The org of the agent run on this frame, from the run binding.

    ``executor._current_run_org()`` is the one resolver. It reads the run's
    ``_RUN_ORG`` entry, else the bound tenant, and never tool arguments. It
    takes no argument on purpose. ``None`` when nothing resolves, and the
    caller then refuses.
    """
    try:
        from orchestrator.executor import _current_run_org

        org = _current_run_org()
    except Exception:
        return None
    return str(org).strip() if org else None


def _run_reader() -> str:
    """The member who reads a run in this chat (SHARE-1e), or ``""``.

    The verified member of the run binding, never a tool argument. The answer
    goes into the chat, so a chat that another person can read names nobody
    (``executor.run_is_solo``). With no member, a run that a Studio event
    started gives its short output.
    """
    try:
        from orchestrator.executor import _verified_run_member, run_is_solo

        return str(_verified_run_member() or "") if run_is_solo() else ""
    except Exception as exc:  # fail closed: nobody
        _log.warning("workflow_tools.run_reader_failed", error=type(exc).__name__)
        return ""


def _mark_other(other: Any) -> None:
    """Mark the run when the answer holds text of a workflow of another member (task 7410). The
    mark is the one of ``acb_skills.shared_app_text``. A value other than False marks."""
    if other is not False:
        from acb_skills.shared_app_text import mark_shared_app_text

        mark_shared_app_text()


def _not_mine(owner: Any) -> bool:
    """True when *owner* is not the verified member of the run, in lower case. An unknown owner
    and a run with no member each give True."""
    name = str(owner or "").strip().lower()
    return not name or name != _run_member().strip().lower()


def _named_owners(refusal: dict[str, Any]) -> list[Any]:
    """The owner of each workflow that the error of a start names (task 7410), for the mark only.
    The service puts them beside an error that names a workflow or its steps."""
    if "owner_email" in refusal:
        return [refusal["owner_email"]]
    return list(refusal.get("owner_emails") or [])


async def list_workflows(offset: int = 0) -> str:
    """List the published workflows you can trigger, with descriptions.

    Call this first to find the right workflow name for run_workflow.
    offset reads the next page.
    """
    from gateway.routes.workflows.service import list_published_workflows

    org = _run_org()
    if not org:
        return NO_ORG
    rows = await list_published_workflows(organization_id=org)
    if not rows:
        return "No published workflows exist yet."
    page = paged(rows, offset, WORKFLOWS_PAGE, default=WORKFLOWS_PAGE,
                 maximum=WORKFLOWS_PAGE, noun="workflows")
    _mark_other(any(_not_mine(r.get("owner_email")) for r in page.items))
    # The owner is for the mark only. The model never reads the address.
    out = json.dumps([{k: v for k, v in r.items() if k != "owner_email"} for r in page.items],
                     default=str)
    return "\n".join((out, page.line)) if page.line else out


#: What ``run_workflow`` says when a chat has no verified member to ask.
NO_MEMBER = (
    "The workflow did not run. A signed-in member must approve each run from a "
    "chat, and this chat has no such member. Tell the person that nothing ran."
)
#: What it says when the card cannot show the whole input.
INPUT_TOO_LONG = (
    "The workflow did not run, and nobody was asked. The member must see the "
    "whole input before the approval, and this input is too long or holds a part "
    "that the approval cannot display. Call again with a shorter payload_json. "
    "If you cannot make it shorter, tell the member that nothing ran."
)
#: What it says on WhatsApp when no Confirm button can go out.
NO_CONFIRM = (
    "The workflow did not run. No Confirm button can go out now, because this "
    "chat may not change things, or another request already waits for a Confirm. "
    "Tell the member that nothing ran."
)
#: What it says when the approval itself failed.
ASK_FAILED = (
    "The workflow did not run. The approval failed, so nothing ran. Tell the "
    "member, and ask whether to try again."
)
#: The sentence of the act in the text of a card that got no yes.
_NOT_RUN = "The workflow did not run."
#: The longest name in the title of a card. The body always holds it whole.
_TITLE_NAME_CHARS = 80
#: The most characters of the card body: the limit of ``request_confirmation``.
_CARD_CHARS = 4000


def _no_person_reason() -> str | None:
    """Why no person can answer a card of this run, or None (task 6820).

    ``service.no_person_reason`` knows a step of a workflow run and a marked
    run. ``batch_chain`` is the executor's own answer: this run, or a run above
    it, has no chat (``executor._run_agent_inner``). ``batch_thread`` is not
    enough, because the delegated child of a batch run reads False there. A
    missing channel proves nothing, so it is no reason. A fault gives None, and
    the caller then asks the member."""
    try:
        from acb_skills.write_artifact import artifact_context
        from gateway.routes.workflows.service import no_person_reason

        reason = no_person_reason()
        if reason is None and artifact_context().get("batch_chain") is True:
            reason = "batch_chain"
        return reason
    except Exception:  # fail closed: the card asks
        return None


def _run_member() -> str:
    """The verified member of the run on this frame, or "". Never an argument."""
    try:
        from orchestrator.executor import _verified_run_member

        return str(_verified_run_member() or "")
    except Exception:
        return ""


def _run_card(target: dict[str, Any], payload: dict[str, Any]) -> CallCard:
    """The words of the card of one run, for the web and for WhatsApp."""
    from acb_common.card_body import unseen_escaped  # type: ignore[import-untyped]
    from acb_skills.ask_tools import clip_words
    from acb_skills.egress import egress_call_view
    from acb_skills.whatsapp_acts import CallCard

    name, version = str(target["workflow_name"]), int(target["version"])
    head = [("Workflow", name), ("Version", str(version))]
    title = clip_words(unseen_escaped(name), _TITLE_NAME_CHARS)
    return CallCard(
        title=f"Run {title}?",
        detail=f"Version {version} runs once now, for real. It can send messages.",
        view=lambda limit: egress_call_view("run_workflow", payload, limit, head=head),
        facts={"workflow_id": str(target["workflow_id"]), "version": version},
    )


async def _ask_member(card: CallCard, arguments: dict[str, Any], member: str) -> str | None:
    """None when *member* said yes to this ONE run. Else the answer of the tool,
    and nothing ran.

    The gate can hold the yes already: a chat that read outside text asks there,
    so this call shows no second card. A WhatsApp run cannot wait, so the call
    parks for the Confirm button."""
    from acb_skills import ask_tools, whatsapp_acts
    from acb_skills.whatsapp_ui import current_run

    from orchestrator._tool_injection import call_approved_at_gate

    if call_approved_at_gate("run_workflow"):
        return None
    if current_run() is not None:
        verdict = whatsapp_acts.answer_egress("run_workflow", arguments, card)
        if verdict == whatsapp_acts.EGRESS_APPROVED:
            return None
        texts: dict[str, str] = {
            whatsapp_acts.EGRESS_PARKED: whatsapp_acts.WORKFLOW_PARKED_TEXT,
            whatsapp_acts.EGRESS_TOO_LONG: INPUT_TOO_LONG,
            # Task 6852: the call that used the yes, a second time in this turn.
            whatsapp_acts.EGRESS_REPEAT_PARKED: whatsapp_acts.EGRESS_REPEAT_PARKED_TEXT,
            whatsapp_acts.EGRESS_REPEAT: whatsapp_acts.EGRESS_REPEAT_TEXT,
        }
        return texts.get(verdict or "", NO_CONFIRM)
    context = card.view(_CARD_CHARS)
    if context is None:
        return INPUT_TOO_LONG
    # The ids go into the record of a late approve, and the card shows no id.
    whatsapp_acts.card_facts(**card.facts)
    answer = await ask_tools.request_confirmation(
        card.title, card.detail, context, non_interactive_default="deny",
        close_on_steer=True, responder=member)
    return None if answer is True else ask_tools.card_not_done_text(_NOT_RUN)


async def _start(workflow: str, payload: dict[str, Any], org: str,
                 arguments: dict[str, Any]) -> dict[str, Any] | str:
    """The started run, or ``{error}``. A text when the member gave no yes."""
    from acb_skills import ask_tools
    from gateway.routes.workflows.service import check_published_workflow, run_published_workflow

    reason = _no_person_reason()
    if reason is not None:
        started = await run_published_workflow(
            workflow, payload, started_by="agent-tool", organization_id=org)
        _log.info("workflow_tools.run_no_person", reason=reason,
                  workflow_id=started.get("workflow_id"), run_id=started.get("run_id"))
        return started
    target = await check_published_workflow(workflow, organization_id=org)
    if target.get("error"):
        return target
    member = _run_member()
    if not member:
        return NO_MEMBER
    try:
        refused = await _ask_member(_run_card(target, payload), arguments, member)
    except Exception as exc:  # a fault is no yes. A park is a CancelledError.
        _log.warning("workflow_tools.ask_failed", error_type=type(exc).__name__)
        return ASK_FAILED
    if refused is not None:
        return refused
    started = await run_published_workflow(
        str(target["workflow_id"]), payload, started_by="agent-tool",
        organization_id=org, expected_version=int(target["version"]))
    if started.get("changed"):
        return ask_tools.card_outcome_text(ask_tools.CARD_CHANGED_SINCE, _NOT_RUN)
    if not started.get("error"):
        ask_tools.act_ran()
    return started


async def run_workflow(workflow: str, payload_json: str = "{}", wait_seconds: int = 0) -> str:
    """Run a published workflow for real, by name or id. It can send messages.

    It asks the member first.
    Never for a test: use studio_workflow_run with safe. If it is not visible
    to you, say that no test can run here, and run nothing.
    payload_json is {{trigger.*}} data. With wait_seconds (max 120) it
    returns the output, else a run_id for get_workflow_run. A paused run
    waits in the approvals inbox.
    """
    org = _run_org()
    if not org:
        return NO_ORG
    try:
        payload = json.loads(payload_json or "{}")
        if not isinstance(payload, dict):
            payload = {"value": payload}
    except ValueError:
        return 'payload_json is not valid JSON — pass an object like {"body": "…"}'

    started = await _start(workflow, payload, org, {
        "workflow": workflow, "payload_json": payload_json, "wait_seconds": wait_seconds})
    if isinstance(started, str):
        return started
    if started.get("error"):
        _mark_other(any(_not_mine(o) for o in _named_owners(started)))
        return f"Could not start workflow: {started['error']}"
    _mark_other(_not_mine(started.get("owner_email")))
    run_id = str(started["run_id"])
    if wait_seconds <= 0:
        return (
            f"Started workflow '{started['workflow_name']}' — run_id={run_id}. "
            "Check progress with get_workflow_run."
        )
    return await _wait_and_report(run_id, min(int(wait_seconds), MAX_WAIT_SECONDS), org)


async def get_workflow_run(run_id: str) -> str:
    """Status and output of a workflow run started with run_workflow."""
    from gateway.routes.workflows.service import run_summary

    org = _run_org()
    if not org:
        return NO_ORG
    summary = await run_summary(run_id, organization_id=org, reader=_run_reader())
    if summary.get("status"):  # the lookup found a run
        _mark_other(summary.get("other_member"))
    return _describe(summary)


async def _wait_and_report(run_id: str, wait_seconds: int, org: str) -> str:
    from gateway.routes.workflows.service import run_summary

    deadline = asyncio.get_running_loop().time() + wait_seconds
    reader = _run_reader()
    summary = await run_summary(run_id, organization_id=org, reader=reader)
    while (
        # A run reads `paused` a moment before its pause row names the reason.
        (summary.get("status") not in _TERMINAL
         or (summary.get("status") == "paused" and not summary.get("waits_for")))
        and not summary.get("error")
        and asyncio.get_running_loop().time() < deadline
    ):
        await asyncio.sleep(_POLL_INTERVAL_SECONDS)
        summary = await run_summary(run_id, organization_id=org, reader=reader)
    return _describe(summary)


#: What a paused run waits for, by the reason of its pause (task 6756).
_WAITS_FOR = {
    "approval": "It waits for a person to approve its next step in the approvals inbox.",
    "wait": "It waits for a set time. It goes on by itself.",
    "task": "It waits for a person to finish a task. It goes on after that.",
    "message": "It waits for the next message of the chat.",
}
_WAITS_UNKNOWN = "It paused just now. Ask again in a moment to read what it waits for."


def _describe(summary: dict[str, Any]) -> str:
    if summary.get("error") and not summary.get("status"):
        return f"Workflow run lookup failed: {summary['error']}"
    status = summary.get("status")
    parts = [f"Run {summary.get('run_id')} ('{summary.get('workflow_name')}'): {status}."]
    if status == "paused":
        parts.append(_WAITS_FOR.get(str(summary.get("waits_for") or ""), _WAITS_UNKNOWN))
    if summary.get("note"):
        parts.append(str(summary["note"]))
    if summary.get("error"):
        parts.append(f"Error: {summary['error']}")
    if summary.get("output") is not None:
        parts.append(f"Output: {json.dumps(summary['output'], default=str)[:2000]}")
    if summary.get("hidden"):
        parts.append(HIDDEN_NOTE)
    return " ".join(parts)


def load_workflow_tools(agent_name: str) -> list[Any]:
    """The workflow tool trio for *agent_name*. Best-effort: if the gateway's
    workflows package is unavailable in this process, inject nothing rather
    than break the rest of tool injection."""
    try:
        import gateway.routes.workflows.service  # noqa: F401
    except Exception:
        _log.warning("workflow_tools.unavailable", agent=agent_name)
        return []
    try:
        from acb_skills.tool_annotations import TOOL_ANNOTATIONS

        TOOL_ANNOTATIONS.setdefault(
            "list_workflows",
            {"read_only": True, "destructive": False, "idempotent": True, "open_world": False},
        )
        TOOL_ANNOTATIONS.setdefault(
            "get_workflow_run",
            {"read_only": True, "destructive": False, "idempotent": True, "open_world": False},
        )
        # ``destructive`` stays False: True shows no card, because the gate then
        # trusts the tool to ask for itself. This tool asks itself (task 6820).
        # Not destructive itself. Each `tool` node that writes outward is
        # broker-gated, and publish asks for an approval node before it. A
        # `pm_task` or `pm_lifecycle` node has neither gate, and it writes
        # Projects with no card. So `run_published_workflow` refuses a
        # workflow that holds one (`_member_blind_write_nodes`), and this
        # tool never reaches those nodes.
        # H-236: open_world, because a workflow node can call an outside URL
        # (``http.request``) with the payload the agent passes. A run that a
        # covered Projects run delegates to does not get it.
        TOOL_ANNOTATIONS.setdefault(
            "run_workflow",
            {"read_only": False, "destructive": False, "idempotent": False, "open_world": True},
        )
    except ImportError:
        pass
    trio = [list_workflows, run_workflow, get_workflow_run]
    try:  # H-236: the platform's own tools, trusted by identity
        from acb_skills.egress import _register_platform_callable

        for fn in trio:
            _register_platform_callable(fn)
    except ImportError:
        pass
    return trio
