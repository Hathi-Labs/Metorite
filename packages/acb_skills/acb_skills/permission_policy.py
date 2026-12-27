"""Risk-aware permission handler for agent runs (B6 / HH-6).

Replaces the blanket ``PermissionHandler.approve_all`` — which auto-approved
EVERY shell command, file write, and network fetch an agent decided to run —
with a policy that gates on the request's own classification plus our
``tool_annotations`` risk vocabulary. The single biggest safety lever in the
core: it turns "the model can do anything in-process, silently" into "dangerous
shell + out-of-workspace writes are blocked, and every privileged op is logged
and attributable" (via the E2 run-correlation contextvars).

Decision policy (see specs/permissions_sandbox_b6.md for the table):
  * read-only requests / read-only tools      → APPROVE (observe only)
  * annotated non-destructive named tools      → APPROVE (reversible writes)
  * annotated destructive named tools          → APPROVE, deferring to the
                                                 tool's own request_confirmation
                                                 fail-closed gate (HH-2) — must
                                                 NOT double-gate or it deadlocks
  * shell commands                             → APPROVE unless they match the
                                                 dangerous-command denylist
  * shell commands of a SHARED agent (D85)     → DENY in every mode, until the
                                                 sandbox covers it
                                                 (:func:`guard_shared_agent_shell`)
  * any request but a read, a write or a       → DENY in every mode
    non-egress tool, in a run that a covered     (:func:`guard_shared_agent_shell`,
    run delegated to (H-236)                     ``acb_skills.egress``)
  * file writes outside the agent workspace    → DENY (out of bounds)
  * a read of a BINARY file in the workspace   → DENY in enforce AND audit,
                                                 with a sentence that names
                                                 ``read_attachment`` (incident
                                                 2026-10-09, :func:`binary_file_note`)
  * a tool of an MCP server (WS-8c, H-299,     → APPROVE with ``mcp_member_run``
    MCP-NC1)                                     (no card) in a run that a member
                                                 started, or ``mcp_read_only`` (no
                                                 card) when it says read-only and
                                                 not destructive
                                                 (:func:`mcp_needs_confirmation`).
                                                 ``mcp_confirm`` (the caller
                                                 refuses it) only in a run with
                                                 no member. ``mcp_always_confirm``
                                                 (a card) for EVERY tool of a
                                                 server that an admin set so
                                                 (H-300), and ``mcp_read_only_key``
                                                 (no card) for every tool of a
                                                 server whose key an admin says
                                                 can only read (MCP-C2)
  * a READ of a granted MCP server or API      → APPROVE with ``mcp_read_granted``
    connection, after an untrusted answer, in    (no card). PERM-1, task 5527,
    a member's run                               dark behind ``PERM_READ_GRANT_ORGS``
                                                 (:func:`_granted_read`). Task 6229:
                                                 a call of a generic tool counts as a
                                                 read when the server says so for THIS
                                                 operation (fact ``mcp_op_class``)
  * a platform READ (its annotation says read  → APPROVE with ``tool_read_granted``
    only), after an untrusted answer, in a       (no card). PERM-1b, the same flag
    member's run                                 (:func:`_granted_platform_read`)
  * network                                   → APPROVE (open_world is normal),
                                                 logged for exfil visibility
  * unknown / unclassifiable                   → APPROVE + WARN (fail-open-loud;
                                                 tighten from observed data)

Mode via ``AGENT_PERMISSION_MODE``:
  enforce (default) apply the policy · audit log the would-be decision but
  always approve (safe rollout) · approve_all keep the old behaviour (handled
  by the executor: it uses the SDK's approve_all directly in that mode).

The handler is SDK-shape-agnostic: it reads request fields defensively (dict or
attribute access) and returns whatever ``PermissionRequestResult`` /
``PermissionDecision`` the installed ``copilot`` package expects, so it works
across SDK versions.
"""
from __future__ import annotations

import functools
import os
import re
import threading
from typing import Any

from acb_common import get_logger
from acb_common.brand import branded

_log = get_logger("acb_skills.permission_policy")

# Dangerous shell patterns → fail-closed DENY even in enforce mode. Conservative
# (matches the unambiguously destructive), overridable via
# AGENT_PERMISSION_DENY_PATTERNS (newline- or ';;'-separated regexes).
_DEFAULT_DENY_PATTERNS = [
    r"\brm\s+(-[a-zA-Z]*\s+)*(-[a-zA-Z]*r[a-zA-Z]*f|-[a-zA-Z]*f[a-zA-Z]*r)\b.*\s(/|~|\$HOME|\.\.)",
    r"\bmkfs\b",
    r"\bdd\b.+\bof=/dev/",
    r">\s*/dev/sd[a-z]",
    r":\(\)\s*\{\s*:\|:&\s*\}\s*;",          # fork bomb
    r"\b(shutdown|reboot|halt|poweroff)\b",
    r"\b(curl|wget)\b.+\|\s*(sudo\s+)?(sh|bash|zsh)\b",  # curl … | sh
    r"\bchmod\s+-R\s+777\s+/",
    r"\b(userdel|deluser|passwd)\b",
    r"\bgit\s+push\b.+--force\b.+\b(origin\s+)?(main|master)\b",
]


def _mode() -> str:
    m = os.environ.get("AGENT_PERMISSION_MODE", "enforce").strip().lower()
    return m if m in ("enforce", "audit", "approve_all") else "enforce"


def _deny_patterns() -> list[re.Pattern[str]]:
    raw = os.environ.get("AGENT_PERMISSION_DENY_PATTERNS", "")
    pats = (
        [p for chunk in raw.replace(";;", "\n").splitlines()
         if (p := chunk.strip())]
        if raw.strip() else list(_DEFAULT_DENY_PATTERNS)
    )
    out: list[re.Pattern[str]] = []
    for p in pats:
        try:
            out.append(re.compile(p, re.IGNORECASE))
        except re.error:
            continue
    return out


def _field(request: Any, name: str) -> Any:
    """Read a PermissionRequest field whether it's a dict or a dataclass/obj."""
    if isinstance(request, dict):
        return request.get(name)
    return getattr(request, name, None)


def _workspace_root() -> str | None:
    try:
        from acb_skills.write_artifact import artifact_context
        # BO-7 phase 2: a sandboxed Copilot session (copilot_sandbox.py) reports
        # PermissionRequest paths relative to the CONTAINER's fixed mount point
        # (/workspace/repo), not the host workspace_root — the call site sets
        # permission_check_root for the duration of that call so this containment
        # check compares against the right root. Unset everywhere else, so this
        # is a no-op for every non-sandboxed call.
        ctx = artifact_context()
        return (
            ctx.get("permission_check_root")
            or ctx.get("workspace_root")
            or None
        )
    except Exception:
        return None


def _is_within(path: str, root: str) -> bool:
    """True if *path* resolves inside *root* (blocks ../ traversal)."""
    try:
        from pathlib import Path
        rp = Path(root).resolve()
        target = Path(path)
        target = target if target.is_absolute() else rp / target
        target.resolve().relative_to(rp)
        return True
    except Exception:
        return False


# ── A tool of an MCP server (WS-8c, H-299, MCP-NC1) ──────────────────────────
# A native MAF agent calls the tools of an org's MCP servers. The server sends
# its own hints in ``tools/list`` (``annotations``, MCP 2025-03-26).
#
# MCP-NC1 (owner directive, 2026-11-16, task 3603) amends H-299: in a run that
# a verified member started in Metorite, an MCP tool runs with no card,
# whatever its hints say. The gate passes the fact ``mcp_member_present``, and
# only a real ``True`` counts. The fact is false with no verified member, in a
# WhatsApp run, and in a run that no person watches. So there the H-299 rule
# stays: a tool that does not say read-only AND not
# destructive gets ``mcp_confirm``, and the gate refuses it. A missing hint, a
# hint that is not a JSON boolean, and no annotations at all each count as not
# read-only, so that rule fails closed. The hints are the server's own claim,
# and a hostile server can lie (``agent_architecture.md`` §12.2 WS-8c, known
# limit). The admin's "always confirm" (H-300) and step 3a still ask the card.
# Fence: tests/unit/test_maf_mcp_confirm.py.

#: The code of an MCP tool that needs the member's confirmation card. After
#: MCP-NC1, :func:`decide` gives it only when no member started the run (or
#: the caller does not say), and the gate then refuses the tool.
MCP_CONFIRM = "mcp_confirm"
#: The code of an MCP tool that runs at once. This code,
#: :data:`MCP_MEMBER_RUN` and :data:`MCP_READ_ONLY_KEY` skip the card.
MCP_READ_ONLY = "mcp_read_only"
#: The code of an MCP tool that does not say read-only, in a run that a member
#: started (MCP-NC1, task 3603). The tool runs at once, with no card.
MCP_MEMBER_RUN = "mcp_member_run"
#: The code of an egress call in a run that read an answer of an agent that
#: reads stranger text (WS-17 EM-G11d round 2, ``acb_skills.egress``). It needs
#: the member's card, and with no card channel it is refused. The caller sets
#: the fact ``after_untrusted_answer``, never a tool argument.
UNTRUSTED_ANSWER_CONFIRM = "untrusted_answer_confirm"
#: The code of a tool of a server that an admin set to "always confirm"
#: (H-300). Every tool of that server needs the card, whatever its hints say,
#: because the server writes its own hints and a hostile server can lie.
MCP_ALWAYS_CONFIRM = "mcp_always_confirm"
#: The code of a tool of a server whose key an admin says can only read
#: (MCP-C2, ``agent_architecture.md`` §12.2 WS-8c item 32). The tool runs at
#: once, as for :data:`MCP_READ_ONLY`, whatever its hints say. The admin's
#: statement about the key, not the server's hints, is the ground.
#: :data:`MCP_ALWAYS_CONFIRM` wins over it, and an untrusted answer (step 3a)
#: still asks the card.
MCP_READ_ONLY_KEY = "mcp_read_only_key"
#: PERM-1 (task 5527, dark behind ``PERM_READ_GRANT_ORGS``): the code of a READ
#: of a granted server or API connection, after an untrusted answer, in a
#: member's run. Step 3a of :func:`decide` gives it in place of
#: :data:`UNTRUSTED_ANSWER_CONFIRM`, and the tool runs with no card
#: (:func:`_granted_read`).
MCP_READ_GRANTED = "mcp_read_granted"
#: Task 6229: the one value of the fact ``mcp_op_class`` that counts. The gate
#: sets it when the server described the operation of a generic tool as a read.
MCP_OP_CLASS_READ = "read"
#: The codes of an MCP or API call that runs with no card. The gate of
#: ``orchestrator._maf_mcp`` reads this ONE set.
MCP_NO_CARD_CODES = frozenset({MCP_READ_ONLY, MCP_READ_ONLY_KEY, MCP_MEMBER_RUN,
                               MCP_READ_GRANTED})
#: PERM-1b (task 5527, dark behind ``PERM_READ_GRANT_ORGS``): the code of a
#: PLATFORM read after an untrusted answer, in a member's run. Step 3a of
#: :func:`decide` gives it in place of :data:`UNTRUSTED_ANSWER_CONFIRM`, and
#: the tool runs with no card (:func:`_granted_platform_read`).
TOOL_READ_GRANTED = "tool_read_granted"
#: The MCP hint names of the ``annotations`` of one tool (MCP 2025-03-26).
#: The ONE copy (STU-B1b-1). ``orchestrator._maf_mcp`` reads it for the gate,
#: and ``gateway/studio/mcp_actions.py`` reads it for the action catalog.
MCP_HINT_NAMES = ("readOnlyHint", "destructiveHint", "idempotentHint", "openWorldHint")


def mcp_needs_confirmation(annotations: Any) -> bool:
    """True unless *annotations* say read-only and do not say destructive.

    *annotations* is the ``annotations`` object of one MCP tool as a mapping,
    with the MCP names (``readOnlyHint``, ``destructiveHint``). Only a real
    ``True`` counts as read-only, and anything but a real ``True`` counts as
    not destructive.

    MCP-NC1: the name is older than the rule. The test now means "the hints
    do not show a read". A run that a member started shows no card for such a
    tool (:data:`MCP_MEMBER_RUN`). The test still decides a run with no
    member, the Studio class of an action (``gateway/studio/mcp_actions.py``),
    the ``read_only`` field of the MCP index, and which later ``tools/list``
    may not relax a tool (``orchestrator._maf_mcp``).
    """
    if not isinstance(annotations, dict):
        return True
    read_only = annotations.get("readOnlyHint") is True
    destructive = annotations.get("destructiveHint") is True
    return not (read_only and not destructive)


# ── PERM-1: one grant at connection, and reads with no card (task 5527) ─────
# Owner, 2026-12-07: "I think we need to ease off on the number of permission
# grants that are needed and possibly do only a one-time permission grant at
# the beginning of the connection. For read-only access, I don't think we
# need to ask for that many permissions, and we can directly do the reads."
#
# A server or an API connection is GRANTED for reads when it is connected and
# enabled for the org, the member's grant lets the member use it, and its
# admin switch "always confirm" (H-300) is off. The gate knows the first two
# from the attach, and passes the fact ``mcp_granted``. The switch is the
# revoke. No column holds the grant. Spec: ``agent_architecture.md`` §12.2
# WS-8c item 34. D-number: requested in the PR. The work is dark behind
# ``PERM_READ_GRANT_ORGS``. Fence: tests/unit/test_perm_read_grant.py.


def read_grant_on(org: object = None) -> bool:
    """True when ``PERM_READ_GRANT_ORGS`` names organization *org*, or is ``*``.

    THE reader of the flag (PERM-1, task 5527). A comma list of organization
    ids, or ``*`` for each one. Empty, the default, is off. *org* None reads
    the bound tenant of the run, and no request field reaches this function
    (R5). It reads the settings at each call, so a reload applies a change
    with no restart (``docs/flag_reload.md``). A fault, or a frame with no
    tenant under a list of ids, reads as off."""
    try:
        from acb_common import get_settings

        raw = str(getattr(get_settings(), "perm_read_grant_orgs", "") or "")
    except Exception:
        return False
    entries = {part.strip().lower() for part in raw.split(",") if part.strip()}
    if not entries:
        return False
    if "*" in entries:
        return True
    if org is None:
        try:
            from acb_common.db import current_tenant

            org = current_tenant()
        except Exception:
            return False
    return str(org or "").strip().lower() in entries


def _granted_read(request: Any, url: Any) -> bool:
    """True when step 3a lets this call through as :data:`MCP_READ_GRANTED`.

    Each of these must hold, and only a real ``True`` counts for a fact:

    * ``perm_read_grant``: the flag names the run's org. ``_permission_gate``
      sets it last, from the bound tenant, so no tool argument writes it;
    * ``mcp_tool``: a tool of an MCP server or an API tool. A non-MCP egress
      tool and a request with a URL keep step 3a;
    * ``mcp_member_present``: a member started and watches the run. With no
      member (a headless run) step 3a stays as it was. Task 6815: the fact
      ``mcp_own_whatsapp`` counts here too, for the member's own WhatsApp turn
      (``egress.own_whatsapp_reads``). It is a fact of its own, because step
      3b runs a WRITE with no card for ``mcp_member_present``. It opens the
      reads that step 3b runs on WhatsApp before a mail, and no other call:
      the class of a generic operation does not count for it;
    * ``mcp_granted``: the gate found the server of the tool in this run, or
      the API connection and the op of the call are in the run's grant;
    * no ``mcp_always_confirm``: "always confirm" revokes the grant, so it
      still asks the card;
    * a READ: the admin's read-only key, hints that say read-only and not
      destructive (:func:`mcp_needs_confirmation`), or the fact
      ``mcp_op_class`` (task 6229). The gate sets it to the exact string
      ``"read"`` when the same server described THIS operation of a generic
      tool as a read (``orchestrator.mcp_op_class``). Any other value counts
      as no class. A write, a send and a tool with no hints still ask
      :data:`UNTRUSTED_ANSWER_CONFIRM`.

    The hints are the server's own claim, and a hostile server can lie. That
    is the accepted risk of PERM-1, and "always confirm" stays the switch that
    takes it back."""
    if _field(request, "perm_read_grant") is not True or url:
        return False
    if not _field(request, "mcp_tool"):
        return False
    member = _field(request, "mcp_member_present") is True
    if not (member or _field(request, "mcp_own_whatsapp") is True):
        return False
    if _field(request, "mcp_granted") is not True:
        return False
    if _field(request, "mcp_always_confirm"):
        return False
    if _field(request, "mcp_read_only_key") is True:
        return True
    if member and _field(request, "mcp_op_class") == MCP_OP_CLASS_READ:
        return True
    return not mcp_needs_confirmation(_field(request, "mcp_annotations"))


def _granted_platform_read(request: Any, tool_name: str, url: Any) -> bool:
    """True when step 3a lets a platform tool through as :data:`TOOL_READ_GRANTED`.

    PERM-1b (task 5527). The owner, 2026-12-07: "Those kinds of restrictions
    should not be there across the app." Each of these must hold, and only a
    real ``True`` counts for a fact:

    * ``perm_read_grant``: the flag names the run's org. ``_permission_gate``
      sets it last, from the bound tenant, so no tool argument writes it;
    * ``perm_member_present``: a verified member started the run, a person
      watches it, and it is no WhatsApp run (``egress.member_watches_run``).
      The gate sets it last too;
    * ``perm_platform_read``: the gate read the tool OBJECT with
      ``egress.is_platform_read``. The object is the platform's own, and its
      annotation says ``read_only`` and not ``destructive``. The gate sets it
      last too. A bare name never decides, so a tool of an agent's repo that
      borrows a platform name still asks the card;
    * no ``mcp_tool`` and no URL: an MCP read has its own rule
      (:func:`_granted_read`), and a request with a URL keeps the card.

    A write, a send, a store write and a tool with no annotation still ask
    the card. The accepted risk: outside text can steer the arguments of a
    read, such as the query of ``web_search`` or the address of ``fetch_page``."""
    if _field(request, "perm_read_grant") is not True or url or not tool_name:
        return False
    if _field(request, "mcp_tool") or _field(request, "perm_member_present") is not True:
        return False
    return _field(request, "perm_platform_read") is True


# ── Pure decision function (unit-testable, no SDK types) ─────────────────────


def decide(request: Any) -> tuple[bool, str, str]:
    """Return ``(approved, reason_code, detail)`` for a permission request.

    Pure over the request fields — no SDK result objects, no I/O beyond reading
    env policy + the workspace-root context. The executor's handler wraps this
    and maps ``approved`` to the SDK's result type.

    Ordering (BO-7 cheap win 1/3): the dangerous-shell and out-of-workspace
    hard vetoes run BEFORE the named-tool annotation lookup, not after. They
    used to run only when a request carried no recognised ``tool_name`` — so
    a call that was BOTH a named platform tool AND, per its real arguments,
    a denylisted shell command or an out-of-workspace write, was waved
    through purely on the tool's "reversible"/"destructive-defer"
    classification without ever being checked against what it actually asked
    to do. The annotation lookup itself is unchanged; only its position moved,
    and it still runs — and still short-circuits to approve — once neither
    veto applies. Every existing single-field test call (no request combines
    ``tool_name`` with shell/write fields) is unaffected by the reorder.

    The SDK 1.0 request shapes (fix round 1 of PR #598, 2026-10-03):
    ``PermissionRequestWrite`` names its target ``file_name``, not ``path``,
    so a Copilot CLI write used to skip both write vetoes and read as
    ``write_in_workspace`` wherever it went. ``PermissionRequestRead`` has a
    ``path`` and no ``read_only``, so a read used to take the write branch.
    A read now has its own rule: inside the workspace it is approved, and
    outside it, or with no workspace, it is refused. That is the outcome the
    write branch gave a read before, under its own reason code. Fence:
    tests/unit/test_shared_agent_shell_tools.py (WS43-F23).
    """
    kind = str(_field(request, "kind") or "").strip().lower()
    read_only = bool(_field(request, "read_only"))
    tool_name = str(_field(request, "tool_name") or "")
    commands = _field(request, "commands")
    full_cmd = str(_field(request, "full_command_text") or "")
    has_write_redir = bool(_field(request, "has_write_file_redirection"))
    new_file = _field(request, "new_file_contents")
    path = str(_field(request, "path") or "")
    url = _field(request, "url") or _field(request, "possible_urls")
    # The target of a write: ``file_name`` (SDK 1.0), else ``path`` (the
    # older shape, and the run_script context). A read's path is not a write.
    target = str(_field(request, "file_name") or "") or (
        "" if kind == "read" else path
    )

    # 1. Read-only → always safe.
    if read_only:
        return True, "read_only", "observation only"

    # 1b. A file read → inside the workspace only, and never a write.
    if kind == "read":
        return _decide_read(path)

    # 2. Dangerous shell command → hard veto (fail-closed), regardless of
    #    what tool is asking for it.
    cmd_text = full_cmd
    if not cmd_text and commands:
        cmd_text = " ".join(
            commands if isinstance(commands, list) else [str(commands)]
        )
    if cmd_text:
        for pat in _deny_patterns():
            if pat.search(cmd_text):
                return False, "shell_denied", cmd_text[:200]

    # 3. File write outside the agent workspace → hard veto (fail-closed),
    #    same reasoning: a tool's own annotation cannot waive this.
    if has_write_redir or new_file is not None or target:
        root = _workspace_root()
        # H-201 (§21.16): a write to a path with NO run context has no
        # workspace to be inside, so it is refused. The old global dict hid
        # this case, because it always held the workspace of SOME run.
        if target and not root:
            return False, "write_without_workspace", target[:200]
        if root and target and not _is_within(target, root):
            return False, "write_out_of_workspace", target[:200]

    # 3a. WS-17 EM-G11d round 2: the run read an answer of an agent that reads
    #     stranger text (``acb_skills.egress.mark_untrusted_answer``). Each
    #     call that can reach outside now needs the member's card: an egress
    #     tool, an MCP tool, or a request with a URL.
    #     PERM-1 (task 5527, dark behind PERM_READ_GRANT_ORGS): a READ of a
    #     granted server or API connection, in a member's run, runs with no
    #     card (MCP_READ_GRANTED). The order inside this step is the rule:
    #     "always confirm" first (it asks the card), then a write, a send or
    #     a tool with no hints (each asks the card), then the read. A non-MCP
    #     egress tool and a run with no member keep this step as it was
    #     (:func:`_granted_read`). With the flag off, nothing changes.
    #     PERM-1b (task 5527, the same flag): a platform tool whose own
    #     annotation says it only reads runs with no card (TOOL_READ_GRANTED),
    #     in a member's run (:func:`_granted_platform_read`).
    if _field(request, "after_untrusted_answer") and _reaches_out(request, tool_name, url):
        if _granted_read(request, url):
            return True, MCP_READ_GRANTED, tool_name or "(mcp tool)"
        if _granted_platform_read(request, tool_name, url):
            return True, TOOL_READ_GRANTED, tool_name
        return True, UNTRUSTED_ANSWER_CONFIRM, tool_name or str(url or "")[:200]

    # 3b. A tool of an MCP server (WS-8c, H-299) → its own rule, BEFORE the
    #     platform annotations, so a server tool never borrows the hints of a
    #     platform tool of the same name. Approved, and the caller shows a
    #     confirmation card for MCP_CONFIRM (orchestrator._maf_mcp).
    #     H-300: a server that an admin set to "always confirm" needs the card
    #     for EVERY tool, so the read-only shortcut never applies to it. The
    #     MCP gate passes the flag as the fact ``mcp_always_confirm``.
    #     MCP-C2: a server whose key an admin says can only read needs no
    #     card, whatever its hints say (fact ``mcp_read_only_key``).
    #     MCP-NC1 (task 3603): in a run that a member started (fact
    #     ``mcp_member_present``), a tool that does not say read-only runs
    #     with no card (MCP_MEMBER_RUN). With no member it keeps MCP_CONFIRM,
    #     and the gate refuses it. The order is the rule: step 3a first, then
    #     always confirm, then the read-only key, then the hints, then the
    #     member. Only a real ``True`` counts.
    if _field(request, "mcp_tool"):
        if _field(request, "mcp_always_confirm"):
            return True, MCP_ALWAYS_CONFIRM, tool_name or "(mcp tool)"
        if _field(request, "mcp_read_only_key") is True:
            return True, MCP_READ_ONLY_KEY, tool_name or "(mcp tool)"
        if not mcp_needs_confirmation(_field(request, "mcp_annotations")):
            return True, MCP_READ_ONLY, tool_name or "(mcp tool)"
        if _field(request, "mcp_member_present") is True:
            return True, MCP_MEMBER_RUN, tool_name or "(mcp tool)"
        return True, MCP_CONFIRM, tool_name or "(mcp tool)"

    # 4. Named platform tool → consult risk annotations. Reached once the
    #    hard vetoes above have cleared (or didn't apply), so the common case
    #    — an annotated tool with no separately-supplied command/path context
    #    — still gets its fast, no-extra-context approval.
    if tool_name:
        try:
            from acb_skills.tool_annotations import (
                get_annotations,
            )
            hints = get_annotations(tool_name)
        except Exception:
            hints = None
        if hints:
            if hints.get("read_only"):
                return True, "tool_read_only", tool_name
            if hints.get("destructive"):
                # The destructive tool self-gates via request_confirmation
                # (fail-closed, HH-2). Approving here lets that card fire;
                # denying would deadlock it. Do NOT double-gate.
                return True, "tool_destructive_defer", tool_name
            return True, "tool_reversible", tool_name
        # Unknown named tool → fall through to fail-open-loud below.

    # 5. Shell command that cleared the denylist → approve.
    if cmd_text:
        return True, "shell_ok", cmd_text[:200]

    # 6. File write that cleared containment (or no workspace configured) →
    #    approve.
    if has_write_redir or new_file is not None or target:
        return True, "write_in_workspace", target[:200] or "(workspace)"

    # 7. Network → open_world is expected; approve but surface for audit.
    if url:
        return True, "network", str(url)[:200]

    # 8. Unknown / unclassifiable → fail OPEN but LOUD (near-term slice).
    return True, "unknown_allowed", tool_name or "(unclassified request)"


def _reaches_out(request: Any, tool_name: str, url: Any) -> bool:
    """True when the call can send data off the platform (H-236's own test)."""
    if _field(request, "mcp_tool") or url:
        return True
    if not tool_name:
        return False
    try:
        from acb_skills.egress import is_egress_tool

        return bool(is_egress_tool(tool_name))
    except Exception:  # fail closed: an unreadable rule reaches out
        return True


def _decide_read(path: str) -> tuple[bool, str, str]:
    """The decision for a ``read`` request (SDK ``PermissionRequestRead``).

    Inside the run's workspace it is approved. Outside it, or with no run
    context, it is refused, so the CLI cannot read the gateway's ``.env`` or
    another tenant's dir. A read with no path names nothing, and it is
    approved as an observation.

    A read of a BINARY file inside the workspace is refused with the reason
    :data:`BINARY_READ_REASON`, and the detail is the sentence that the model
    reads (:func:`binary_file_note`). Containment runs first, so the check
    never opens a path outside the workspace.
    """
    if not path:
        return True, "read_only", "observation only"
    root = _workspace_root()
    if not root:
        return False, "read_without_workspace", path[:200]
    if not _is_within(path, root):
        return False, "read_out_of_workspace", path[:200]
    note = binary_file_note(path, root)
    if note:
        return False, BINARY_READ_REASON, note
    return True, "read_in_workspace", path[:200]


# ── A binary file is not text (incident 2026-10-09) ──────────────────────────
# The Copilot CLI's built-in ``view`` tool reads any file as text. On an Excel
# file it returned the raw bytes of the ZIP container, ``PK\x03\x04\x14\x00``.
# That tool result failed every save of the chat with a 500, because Postgres
# refuses a NUL. The CLI is a vendor binary, so the read request that reaches
# ``decide()`` is the one place this repo can stop it. The persistence seam
# (``acb_common.pg_text.storable``) still guards the save on its own.
# Fence: tests/unit/test_chat_nul_persist.py.

#: The reason code of a refused read of a binary file.
BINARY_READ_REASON = "read_binary_file"

#: How much of a file the check reads.
_SNIFF_BYTES = 8192

#: The start of each binary format that a text read can meet, and the kind
#: that the sentence names when the file name has no suffix.
_MAGIC: tuple[tuple[bytes, str], ...] = (
    (b"PK\x03\x04", "zip"),
    (b"PK\x05\x06", "zip"),
    (b"%PDF-", "pdf"),
    (b"\x89PNG\r\n\x1a\n", "png"),
    (b"\xff\xd8\xff", "jpeg"),
    (b"GIF87a", "gif"),
    (b"GIF89a", "gif"),
    (b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1", "ole"),
    (b"\x1f\x8b", "gzip"),
    (b"7z\xbc\xaf\x27\x1c", "7z"),
    (b"Rar!\x1a\x07", "rar"),
)

#: The kinds that ``acb_skills.attachment_tools.read_attachment`` reads.
_ATTACHMENT_KINDS = frozenset({"docx", "xlsx", "pdf"})

#: The suffixes that the Copilot CLI's ``view`` tool sends to the model as an
#: IMAGE, not as text. ``view`` asks the native
#: ``imageHelpersIsBinaryImageFile`` (``function Lk`` in CLI 1.0.66
#: ``app.js``), which answers by the suffix alone, in any case. Its text
#: result is "Viewed image file successfully.", with no NUL. So a read of such
#: a name is always approved, whatever the bytes are, or a screenshot that a
#: member attaches cannot be seen (fix rounds 1 and 2).
#:
#: ⚠️ This list follows CLI 1.0.66. Production fetches the CLI runtime of its
#: SDK pin (``scripts/vps_apply.sh``, the H-181 fetch). A CLI upgrade must
#: check this list again against ``imageHelpersIsBinaryImageFile``.
_CLI_IMAGE_SUFFIXES = frozenset({
    "png", "jpg", "jpeg", "gif", "webp",
    "bmp", "ico", "tif", "tiff", "heic", "avif",
})

#: The byte order marks of UTF-32 and UTF-16 text. Such a file holds NULs and
#: is still text. ``acb_common.pg_text.storable`` guards the save of a NUL
#: that comes through.
_TEXT_BOMS = (b"\xff\xfe\x00\x00", b"\x00\x00\xfe\xff", b"\xff\xfe", b"\xfe\xff")


def _bomless_utf16(head: bytes) -> bool:
    """True when *head* looks like UTF-16 text with no byte order mark.

    In UTF-16 text that is mostly Latin, every second byte is zero. LE puts
    the zero byte after the letter, and BE puts it before. Nine in ten byte
    pairs must show the pattern, and the other byte must not be zero.
    """
    pairs = len(head) // 2
    if pairs < 2:
        return False
    for zero_at in (1, 0):
        hits = sum(
            1 for i in range(pairs)
            if head[2 * i + zero_at] == 0 and head[2 * i + 1 - zero_at] != 0
        )
        if hits * 10 >= pairs * 9:
            return True
    return False


def _size_text(size: int) -> str:
    if size < 1024:
        return f"{size} bytes"
    if size < 1024 * 1024:
        return f"{round(size / 1024)} KB"
    return f"{size / (1024 * 1024):.1f} MB"


def binary_file_note(path: str, root: str) -> str | None:
    """A sentence for the model when *path* is a binary file, else ``None``.

    A file is binary when its first 8 KB hold a NUL, or when it starts with a
    known magic number (ZIP, which holds .xlsx and .docx, PDF, PNG and more).
    The sentence names the file, its kind and its size, and it points a
    .docx, .xlsx or .pdf file at ``read_attachment``.

    Two kinds of file are never binary here. A name with an image suffix of
    :data:`_CLI_IMAGE_SUFFIXES` is an image to the CLI, so the file is not
    opened at all. A file that starts with a UTF-16 or UTF-32 byte order mark
    is text. UTF-16 text with no mark stays refused, with a sentence that
    asks for a UTF-8 copy (:func:`_bomless_utf16`).

    It opens the file through :mod:`acb_skills.safe_open` (a link at any depth
    fails), so call it only after the containment check. Any failure, a
    missing file and a folder return ``None``, and the read goes on as before.
    """
    from pathlib import Path, PurePosixPath

    from acb_skills import safe_open

    try:
        base = os.path.normpath(os.path.abspath(root))
        target = os.path.normpath(os.path.join(base, path))
        rel = os.path.relpath(target, base).replace(os.sep, "/")
        if rel == "." or rel.startswith("../") or rel == "..":
            return None
        if PurePosixPath(rel).suffix.lower().lstrip(".") in _CLI_IMAGE_SUFFIXES:
            return None
        fh = safe_open.open_read(Path(base), rel)
        if fh is None:
            return None
        with fh:
            size = os.fstat(fh.fileno()).st_size
            head = fh.read(_SNIFF_BYTES)
    except (safe_open.UnsafePath, OSError, ValueError):
        return None
    if head.startswith(_TEXT_BOMS):
        return None
    magic = next((kind for sig, kind in _MAGIC if head.startswith(sig)), None)
    if magic is None and b"\x00" not in head:
        return None
    name = PurePosixPath(rel).name
    kind = PurePosixPath(rel).suffix.lower().lstrip(".") or magic or "binary"
    if magic is None and _bomless_utf16(head):
        # Still refused: a text read gives a NUL after each letter. But the
        # agent gets a way on (fix round 2).
        return (
            f"{name} ({kind}, {_size_text(size)}) looks like UTF-16 text with "
            "no byte order mark, so a text read returns it with a NUL in each "
            "letter. It was not read. Ask the member to save it again as UTF-8."
        )
    note = (
        f"{name} is a binary file ({kind}, {_size_text(size)}), so a text "
        "read returns only raw bytes. It was not read."
    )
    if kind in _ATTACHMENT_KINDS:
        note += (
            " If the member attached it in this chat, use read_attachment to "
            "read its text."
        )
    else:
        note += " Do not read it as text."
    return note


def _binary_read_result(note: str) -> Any:
    """The SDK refusal for a read of a binary file. No person approves it."""
    from copilot.generated.rpc import PermissionDecisionReject
    return PermissionDecisionReject(feedback=branded("Blocked by Metorite: ") + note)


# ── Per-tool call-context builders (BO-7 cheap win 1/3) ──────────────────────
# The Copilot SDK's own built-in shell/file/fetch hook already gives decide()
# full context (PermissionRequest carries full_command_text/path/etc. — see
# copilot.generated.session_events.PermissionRequest). Every gate wrapper for
# OUR OWN platform tools, though, called decide({"tool_name": tool_name}) —
# name only, no args — so run_script (which builds and executes a literal
# shell command from its own arguments) was gated purely on its "reversible"
# annotation, never on what it was actually about to run.
#
# Deliberately narrow: only run_script is mapped. code_task's `task` is a
# free-text prompt describing INTENT, not the shell command that will run —
# mapping it into full_command_text would false-positive the denylist on
# ordinary prose ("clean up with rm -rf tmp/ if needed" is a reasonable task
# description), and its real shell commands are already separately gated
# inside its own bounded Copilot session (code_session.py sets its own
# _permission_handler). install_dependency's `packages` string is pre-
# validated against a name[==version]-only regex before it ever reaches a
# subprocess, so it isn't exposed to the same class of shell-injection risk.
def _run_script_context(kwargs: dict) -> dict:
    path = str(kwargs.get("path") or "")
    script_args = str(kwargs.get("args") or "")
    return {
        "path": path,
        "full_command_text": f"{path} {script_args}".strip(),
    }


def _run_command_context(kwargs: dict) -> dict:
    """``run_command`` (WS-43d, ``maf_coding_engine.md`` §7.4): the command IS
    the text that runs, so the denylist reads it whole. It runs in the
    container, never on the host, so no ``path`` is mapped."""
    return {"full_command_text": str(kwargs.get("command") or "")}


_TOOL_CONTEXT_BUILDERS: dict[str, Any] = {
    "run_script": _run_script_context,
    "run_command": _run_command_context,
}


def build_tool_call_context(tool_name: str, kwargs: dict) -> dict:
    """Build the request :func:`decide` sees for a gated platform-tool call.

    Always includes ``tool_name``; additionally maps a tool's real call
    keyword-arguments onto :func:`decide`'s recognised fields for the tools in
    :data:`_TOOL_CONTEXT_BUILDERS`. A builder failure (unexpected arg shape)
    falls back to name-only context rather than raising — never brick a tool
    call over a permission-context mapping bug.
    """
    ctx: dict[str, Any] = {"tool_name": tool_name}
    builder = _TOOL_CONTEXT_BUILDERS.get(tool_name)
    if builder is not None:
        try:
            ctx.update(builder(kwargs or {}))
        except Exception:
            pass
    return ctx


def _approved_result() -> Any:
    """The installed SDK's one-shot approval.

    SDK 1.0 (H-181) replaced the ``PermissionRequestResult(kind=...)`` record
    with one class per decision, and removed ``copilot.types``.
    """
    from copilot.generated.rpc import PermissionDecisionApproveOnce
    return PermissionDecisionApproveOnce()


def _denied_result(reason: str) -> Any:
    """The installed SDK's refusal, carrying agent-visible feedback.

    ``Reject`` is the SDK 1.0 decision that carries ``feedback``, so the model
    still reads WHY it was blocked. ``DeniedByRules`` takes a rule list and no
    text, which would lose that sentence.
    """
    from copilot.generated.rpc import PermissionDecisionReject
    return PermissionDecisionReject(
        feedback=(
            branded("Blocked by Metorite's permission policy: ") + reason +
            ". If you need this, ask the user to approve it explicitly."
        ),
    )


# ── D85: no shell for a shared agent until the sandbox covers it ─────────────
# Owner decision, 2026-10-03 (work_plan.md D85, maf_coding_engine.md §7.9).
# D129 (2026-10-27) puts a personal agent in scope too. Only the root dev
# agent stays out. The injection seam withholds the shell TOOLS (a cover may
# lift that). This half refuses the Copilot CLI's OWN shell, which
# task-manager and app-builder hold. That shell runs on the HOST, so a cover
# never lifts it. The run decides it once, at its boundary: the executor binds
# ``host_shell_refused`` into the artifact context from
# ``orchestrator._tool_injection._host_shell_refused``.
# Fence: tests/unit/test_shared_agent_shell_tools.py (WS43-F23).

#: The text the model reads when D85 refuses its shell.
SHELL_WITHHELD_REASON = (
    "Shell is disabled for this agent until the sandbox covers it, D85"
)

#: Request kinds that run a shell command. The SDK sends every shell, bash and
#: PowerShell command as ``shell``; the other names cover a future SDK.
_SHELL_KINDS = frozenset({"shell", "bash", "powershell", "pwsh"})


def is_shell_request(request: Any) -> bool:
    """True when *request* asks to run a shell command (D85).

    A ``shell`` kind is one. So is any request that carries command text, so a
    shell request with an unknown kind does not slip through.
    """
    kind = str(_field(request, "kind") or "").strip().lower()
    if kind in _SHELL_KINDS:
        return True
    return bool(
        _field(request, "full_command_text")
        or _field(request, "commands")
        or _field(request, "command_segments")
    )


def host_shell_refused_for_this_run() -> bool:
    """True unless the run on this frame says its host shell may run (D85).

    Only an explicit ``host_shell_refused=False`` in the artifact context
    allows the Copilot CLI's shell. A frame with no run context, or a context
    with no such key, reads as refused. That fails closed, as every H-201
    reader does.
    """
    try:
        from acb_skills.write_artifact import artifact_context
        return artifact_context().get("host_shell_refused", True) is not False
    except Exception:
        return True


def _shell_withheld_result() -> Any:
    """The SDK refusal for a D85 shell request.

    It does not tell the model to ask the user, because no person can approve
    this one. Only a Copilot CLI that runs inside a broker sandbox lifts it,
    and none does yet.
    """
    from copilot.generated.rpc import PermissionDecisionReject
    return PermissionDecisionReject(
        feedback=(
            branded("Blocked by Metorite: ") + SHELL_WITHHELD_REASON + ". Do not try "
            "the shell again in this chat. Use your own tools."
        ),
    )


# ── A push of agent code needs the operator's reviewer (2026-10-19) ──────────
# A push of agent code uses the operator's GITHUB_TOKEN. A push
# from a chat run used to need only the member's words "commit and push": the
# addendum told the model to run ``git push --no-verify``, and the executor
# then recorded the commit as approved by ``chat:autopush``. So the push
# skipped the reviewer of the self-mutation queue.
#
# Now the run decides once, at its boundary, from the member and the org of
# the run binding (never the request): the executor binds ``agent_push_allowed``
# from ``acb_auth.agent_operator.may_review_agent_commits``, the rule of the
# queue. This guard refuses a git push of every other run, in every mode. A
# context with no key refuses, so it fails closed. The commit stays local, and
# ``_detect_agent_commits`` queues it for a reviewer.
#
# The command match is a regex, so a hidden push (a script, an alias) can pass
# it. ``run_script`` checks the script text too, and ``_detect_agent_commits``
# records a push that got past both as pending, never as approved.
# Fence: tests/unit/test_chat_autopush_reviewer_gate.py.
#
# H-363: the clone and the shell hold NO credential now, so a push that the
# shell runs fails, also for a reviewer. For a reviewer the guard still lets
# the command run (the commit in it must happen), and it notes a push
# request for the run (:func:`note_agent_push_request`). When the run ends,
# ``orchestrator.executor._detect_agent_commits`` asks the reviewer rule
# again and, on a yes, the GATEWAY pushes through
# ``acb_common.git_credentials.push``. A request is only a wish: a run whose
# member is not a reviewer gets no push, whatever it noted.
# Fence: tests/unit/test_clone_token_h363.py.

#: The text the model reads when the push gate refuses a push.
AGENT_PUSH_WITHHELD_REASON = (
    "Only an admin of the first-party organization or of a platform "
    "operator organization may push agent "
    "code. Do not push, and do not try another way. Your commit stays local, "
    "and it is queued for a reviewer on the Agents page. Tell the member this "
    "in plain words"
)

#: ``git ... push`` or ``git ... send-pack``, with any global options between
#: (``-C <dir>``, ``-c <key=value>``, ``--no-pager``). A word such as "push"
#: inside a commit message does not match, because only options may come
#: between ``git`` and the verb. A path to the binary (``/usr/bin/git``,
#: ``./git``, ``C:\...\git.exe``) and a shell escape (``\git``) count as git
#: too (review of #1168), so ``/`` and ``\`` may come before it, and ``.exe``
#: may follow it.
_GIT_PUSH_RE = re.compile(
    r"(?:^|[\s;&|(`'\"$/\\])git(?:\.exe)?"
    r"(?:\s+(?:-[Cc]\s+(?:\"[^\"]*\"|'[^']*'|\S+)|--?[\w-]+(?:=\S+)?))*"
    r"\s+(?:push|send-pack)\b",
    re.IGNORECASE,
)


def is_git_push_text(text: str) -> bool:
    """True when *text* (a command, or a script) runs ``git push``."""
    return bool(text) and _GIT_PUSH_RE.search(str(text)) is not None


def _command_texts(request: Any) -> list[str]:
    """Every command text that a shell request carries."""
    out: list[str] = []
    for name in ("full_command_text", "commands", "command_segments"):
        value = _field(request, name)
        if not value:
            continue
        if isinstance(value, (list, tuple)):
            out.extend(str(v) for v in value if v)
        else:
            out.append(str(value))
    return out


def is_git_push_request(request: Any) -> bool:
    """True when *request* is a shell request that runs ``git push``."""
    if not is_shell_request(request):
        return False
    return any(is_git_push_text(t) for t in _command_texts(request))


def agent_push_allowed_for_this_run() -> bool:
    """True only when the run on this frame bound ``agent_push_allowed=True``.

    The executor binds it from the member and the org of the run binding. A
    frame with no run context, or a context with no such key, reads as not
    allowed.
    """
    try:
        from acb_skills.write_artifact import artifact_context
        return artifact_context().get("agent_push_allowed") is True
    except Exception:
        return False


#: The run ids whose shell asked for a push, in arrival order. Only the
#: guard and ``run_script`` add one, and only for a run that bound
#: ``agent_push_allowed=True``. The executor takes it at the end of the run.
_PUSH_REQUESTS: dict[str, None] = {}
_PUSH_REQUESTS_LOCK = threading.Lock()
#: A run that never reaches its commit scan must not grow the map forever.
_PUSH_REQUESTS_MAX = 1024


def note_agent_push_request() -> bool:
    """Note that the run on this frame asked for a push (H-363).

    It notes nothing for a run that did not bind ``agent_push_allowed=True``,
    or that has no run id. True when it noted the request.
    """
    if not agent_push_allowed_for_this_run():
        return False
    try:
        from acb_skills.write_artifact import artifact_context
        run_id = str(artifact_context().get("run_id") or "").strip()
    except Exception:
        return False
    if not run_id:
        return False
    with _PUSH_REQUESTS_LOCK:
        _PUSH_REQUESTS.pop(run_id, None)
        _PUSH_REQUESTS[run_id] = None
        while len(_PUSH_REQUESTS) > _PUSH_REQUESTS_MAX:
            _PUSH_REQUESTS.pop(next(iter(_PUSH_REQUESTS)))
    return True


def take_agent_push_request(run_id: str | None) -> bool:
    """True once, when the run *run_id* noted a push request. It clears it."""
    if not run_id:
        return False
    with _PUSH_REQUESTS_LOCK:
        return _PUSH_REQUESTS.pop(str(run_id), False) is None


def _agent_push_withheld_result() -> Any:
    """The SDK refusal for a push that the member may not make."""
    from copilot.generated.rpc import PermissionDecisionReject
    return PermissionDecisionReject(
        feedback=branded("Blocked by Metorite: ") + AGENT_PUSH_WITHHELD_REASON + ".",
    )


# ── H-236: no egress in a run that a covered run delegated to ────────────────
# The executor binds ``no_egress`` into the artifact context of every run that
# a covered run delegates to (``acb_skills.egress``). A Copilot sub-agent then
# keeps only the requests that cannot reach the network: a file read, a file
# write (which ``decide()`` contains) and a call to one of its own tools that
# is not an egress tool. Everything else is refused, an unknown kind included:
# the CLI's URL fetch, an MCP call, the shell, memory, hooks and extensions.
# Fence: tests/unit/test_delegation_no_egress.py (WS43-F24).

#: The text the model reads when the H-236 control refuses a request.
EGRESS_WITHHELD_REASON = (
    "A run that another agent called during a sandboxed turn may not send "
    "data off the platform, H-236"
)
#: The same, when the run works for a conversation that read email from
#: outside senders (EM-G11d). It names no other app, because a run cannot
#: tell what another app may do (security review of #1173, P2).
EGRESS_WITHHELD_MAIL_REASON = (
    "This run works for a conversation that read email from outside "
    "senders, so it may not send data off the platform, EM-G11d"
)
#: :data:`EGRESS_WITHHELD_MAIL_REASON` for a conversation whose mark came from
#: a connected program only (LNK-OPEN-m2, ``egress.mark_is_program``).
EGRESS_WITHHELD_PROGRAM_REASON = (
    "This run works for a conversation that read text from a connected "
    "program, so it may not send data off the platform, EM-G11d"
)

#: The request kinds that a ``no_egress`` run may still make.
_NO_EGRESS_KINDS = frozenset({"read", "write", "custom-tool"})


def is_egress_request(request: Any, tools: Any = None) -> bool:
    """True when *request* could carry data off the platform (H-236).

    Only a read, a write, and a call to a tool that is not an egress tool
    pass. A request of any other kind, or with no kind, is an egress request,
    so a new kind of a later SDK fails closed.

    A custom-tool request carries a NAME only. *tools* is a zero-argument
    callable that returns the session's own tool list. The name passes only
    when that list holds a tool of that name and the tool OBJECT is not an
    egress tool, so a tool of another repo that borrows a platform name fails
    (fix round 2). A delegation name is no exception: the session must hold
    the platform's own delegation tool under it (follow-up). With no *tools*,
    or no such tool, it fails closed.
    """
    kind = str(_field(request, "kind") or "").strip().lower()
    if kind not in _NO_EGRESS_KINDS or is_shell_request(request):
        return True
    if kind == "custom-tool":
        from acb_skills.egress import is_egress_tool, tool_name

        name = str(_field(request, "tool_name") or "")
        try:
            held = list(tools() if callable(tools) else [])
        except Exception:
            return True
        match = [t for t in held if tool_name(t) == name]
        return not match or any(is_egress_tool(t) for t in match)
    return False


def _egress_withheld_result() -> Any:
    """The SDK refusal for an H-236 request. No person can approve it."""
    from copilot.generated.rpc import PermissionDecisionReject

    from acb_skills.egress import hold_is_for_mail, in_words_of_mark, mark_is_program

    if not hold_is_for_mail():
        reason = EGRESS_WITHHELD_REASON
    else:
        # LNK-OPEN-m2 and TC-3a: the source of the mark picks the words only.
        reason = (EGRESS_WITHHELD_PROGRAM_REASON if mark_is_program()
                  else in_words_of_mark(EGRESS_WITHHELD_MAIL_REASON))
    return PermissionDecisionReject(
        feedback=(
            branded("Blocked by Metorite: ") + reason + ". Read and "
            "compute with your own tools, and give the answer back."
        ),
    )


def _copilot_read_passes(request: Any, tools: Any, held: bool) -> bool:
    """PERM-1b (task 5527): True when the Copilot guard lets a READ through.

    Only a ``custom-tool`` request names a tool that the guard can resolve
    in the session's own list, so only it can prove a read. Each tool of that
    name must be a platform read (``egress.is_platform_read``, which reads the
    tool object, so a borrowed name fails). Then the flag decides:

    * in a ``no_egress`` run (*held*), ``egress.held_reads_open``: outside
      content holds the run, no covered run holds it, and a member watches;
    * after an untrusted answer only, ``read_grant_on`` and
      ``egress.member_watches_run``.

    Each other kind (a URL fetch, an MCP call, a shell) cannot prove a read,
    so it keeps its refusal. A fault reads False."""
    try:
        if str(_field(request, "kind") or "").strip().lower() != "custom-tool":
            return False
        from acb_skills.egress import (
            held_reads_open,
            is_platform_read,
            member_watches_run,
            tool_name,
        )

        name = str(_field(request, "tool_name") or "")
        held_tools = list(tools() if callable(tools) else [])
        match = [t for t in held_tools if tool_name(t) == name]
        if not match or not all(is_platform_read(t) for t in match):
            return False
        if held:
            return held_reads_open() is True
        return read_grant_on() is True and member_watches_run() is True
    except Exception:  # fail closed: the refusal of before
        return False


def guard_shared_agent_shell(handler: Any, *, tools: Any = None) -> Any:
    """*handler*, with the D85 shell refusal and the H-236 egress refusal in front.

    *tools* returns the session's own tool list, for the H-236 check of a
    custom-tool request (:func:`is_egress_request`). The one install function
    (``_copilot_session._install_copilot_permission_handler``) passes it.

    It refuses every shell request of a run whose host shell is refused, and
    every egress request (:func:`is_egress_request`) of a ``no_egress`` run.
    It passes every other request to *handler* unchanged. It holds in EVERY
    ``AGENT_PERMISSION_MODE``, and whatever handler the agent's factory set.
    Production runs ``enforce`` (the box's ``.env`` sets no mode, read on
    2026-10-03). The guard still ignores the mode, so a later switch to
    ``audit`` or ``approve_all`` cannot waive an owner decision. Wrapping
    twice is a no-op. PERM-1b (task 5527): with ``PERM_READ_GRANT_ORGS`` on, a
    platform read of the session's own list passes (:func:`_copilot_read_passes`).
    """
    if getattr(handler, "__cc_d85_guard__", False):
        return handler

    @functools.wraps(handler)
    def _guarded(request: Any, invocation: Any) -> Any:
        from acb_skills.egress import no_egress_for_this_run, read_untrusted_answer

        # WS-17 EM-G11d round 2: a run that read an untrusted agent's answer
        # cannot show a card from this sync handler, so its egress is refused.
        held = no_egress_for_this_run()
        if ((held or read_untrusted_answer()) and is_egress_request(request, tools)
                and not _copilot_read_passes(request, tools, held)):
            _log.info(
                "permission.decision",
                mode=_mode(),
                approved=False,
                would_deny=True,
                reason="no_egress" if held else UNTRUSTED_ANSWER_CONFIRM,
                detail=str(_field(request, "kind") or "")[:40],
                surface="copilot_no_egress",
            )
            return _egress_withheld_result()
        if is_shell_request(request) and host_shell_refused_for_this_run():
            command = str(_field(request, "full_command_text") or "")
            _log.info(
                "permission.decision",
                mode=_mode(),
                approved=False,
                would_deny=True,
                reason="host_shell_refused",
                detail=command[:200],
                surface="copilot_shell",
            )
            return _shell_withheld_result()
        if is_git_push_request(request) and not agent_push_allowed_for_this_run():
            command = " ".join(_command_texts(request))
            _log.warning(
                "permission.decision",
                mode=_mode(),
                approved=False,
                would_deny=True,
                reason="agent_push_needs_reviewer",
                detail=command[:200],
                surface="copilot_shell",
            )
            return _agent_push_withheld_result()
        if is_git_push_request(request):
            # A reviewer's push (H-363): the shell holds no credential, so
            # the gateway pushes when the run ends.
            note_agent_push_request()
        return handler(request, invocation)

    _guarded.__cc_d85_guard__ = True  # type: ignore[attr-defined]
    return _guarded


def risk_aware_permission_handler(request: Any, invocation: dict[str, str]) -> Any:
    """Drop-in replacement for ``PermissionHandler.approve_all`` (B6/HH-6).

    Same ``(request, invocation) -> PermissionRequestResult`` signature. Applies
    :func:`decide`; in ``audit`` mode it logs the would-be decision but always
    approves; ``enforce`` (default) applies it. Every decision is logged (with
    the E2 run-correlation contextvars already bound on the run) so privileged
    operations are observable and attributable.
    """
    mode = _mode()
    try:
        approved, code, detail = decide(request)
    except Exception as exc:
        _log.warning("permission.decide_failed", error=str(exc))
        return _approved_result()

    # A binary read is not a permission refusal, so audit mode does not waive
    # it. An approval would only hand the model the raw bytes again.
    redirect = (not approved) and code == BINARY_READ_REASON
    denied_would = (not approved) and mode == "enforce"
    _log.info(
        "permission.decision",
        mode=mode,
        approved=(approved or mode == "audit") and not redirect,
        would_deny=not approved,
        reason=code,
        detail=detail,
    )
    if redirect:
        return _binary_read_result(detail)
    if denied_would:
        return _denied_result(f"{code}: {detail}")
    return _approved_result()
