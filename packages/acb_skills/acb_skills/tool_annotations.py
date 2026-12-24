"""MCP-style risk annotations for platform tools (HH-2).

Four hints per tool, mirroring the MCP tool-annotation vocabulary:

    read_only    the tool observes only — no state mutation anywhere
    destructive  the effect is outward-facing or irreversible (send, delete)
    idempotent   repeating the call with the same args changes nothing more
    open_world   the tool reaches outside Metorite (web, packages, email)

The registry is the single source of truth: the executor renders it into the
injected-tools addendum so agents can reason about risk, and permission /
confirmation layers consult it to decide what may proceed without a human.

Agents' own tools can register too via :func:`annotate`.

``open_world`` is also the egress annotation (H-236), and the rule that reads
it fails closed (``acb_skills.egress``). A covered Projects run, and each run
under it, keeps only the tools that say ``open_world=False`` (and the
delegation and sandbox tools). A tool with no ``open_world`` counts as able to
send data off the platform. So every tool states it: ``True`` for a send, a
fetch, a push to an outside system or a rule that forwards, ``False`` for a
read or a write that stays inside Metorite. :func:`annotate` has no default
for it. Fence: ``tests/unit/test_delegation_no_egress.py``.
"""
from __future__ import annotations

import inspect
from collections.abc import Iterable
from typing import Any, Callable

from acb_common.brand import product_name

# name → {read_only, destructive, idempotent, open_world}
TOOL_ANNOTATIONS: dict[str, dict[str, bool]] = {
    # Inter-agent delegation — the sub-agent may act, and acts beyond our view.
    "call_agent":            {"read_only": False, "destructive": False, "idempotent": False, "open_world": True},
    "call_agents_parallel":  {"read_only": False, "destructive": False, "idempotent": False, "open_world": True},
    "call_agent_background": {"read_only": False, "destructive": False, "idempotent": False, "open_world": True},
    # WS-67 OA-9b: children that only read, started by the main assistant.
    "spawn_subagents":       {"read_only": False, "destructive": False, "idempotent": False, "open_world": True},
    # Web access
    "web_search":            {"read_only": True,  "destructive": False, "idempotent": True,  "open_world": True},
    "fetch_page":            {"read_only": True,  "destructive": False, "idempotent": True,  "open_world": True},
    # Artifacts
    "write_artifact":        {"read_only": False, "destructive": False, "idempotent": False, "open_world": False},
    "share_artifact":        {"read_only": True,  "destructive": False, "idempotent": True,  "open_world": False},
    # One zip of this chat's files, in this chat's own folder. No code runs,
    # and nothing leaves the working dir, so it is no egress tool (H-236).
    "package_artifacts":     {"read_only": False, "destructive": False, "idempotent": False, "open_world": False},
    # H-315: lays out a PDF in the gateway's own child and writes it to the
    # chat's outputs. No network, no egress. DOC-6: its "spreadsheet" format
    # reads a query through the gateway as the member, and writes an .xlsx.
    "make_document":         {"read_only": False, "destructive": False, "idempotent": False, "open_world": False},
    # projects_ai_chat.md §14.10: the same PDF seam, a report file in the
    # chat's outputs and one card. No network, no egress.
    "make_report":           {"read_only": False, "destructive": False, "idempotent": False, "open_world": False},
    # SBX-19: Python over the tool results of this chat, in the `compute` target of
    # the sandbox broker. No network, no secret, no door. It writes files into
    # this chat only, so it is no egress tool and it reaches nothing outside.
    "compute_run":           {"read_only": False, "destructive": False, "idempotent": False, "open_world": False},
    # H-229: the text of a file attached in this chat. Pure parsing, no code.
    "read_attachment":       {"read_only": True,  "destructive": False, "idempotent": True,  "open_world": False},
    # WS-VOX VOX-3: an attached image to tier-vision through the Console. It
    # changes no record, and it reaches only the metered model, so it is no
    # egress tool. Each call counts against a cap and draws credits, so it is
    # not idempotent.
    "analyze_image":         {"read_only": True,  "destructive": False, "idempotent": False, "open_world": False},
    # Memory
    "remember":              {"read_only": True,  "destructive": False, "idempotent": True,  "open_world": False},
    "recall_timeline":       {"read_only": True,  "destructive": False, "idempotent": True,  "open_world": False},
    "save_memory":           {"read_only": False, "destructive": False, "idempotent": False, "open_world": False},
    "save_episode":          {"read_only": False, "destructive": False, "idempotent": False, "open_world": False},
    # Todos / HITL
    "manage_todo_list":      {"read_only": False, "destructive": False, "idempotent": True,  "open_world": False},
    "ask_questions":         {"read_only": True,  "destructive": False, "idempotent": False, "open_world": False},
    "ask_user":              {"read_only": True,  "destructive": False, "idempotent": False, "open_world": False},
    "request_confirmation":  {"read_only": True,  "destructive": False, "idempotent": False, "open_world": False},
    # Code / runtime
    "get_errors":            {"read_only": True,  "destructive": False, "idempotent": True,  "open_world": False},
    "run_diagnostics":       {"read_only": True,  "destructive": False, "idempotent": True,  "open_world": False},
    # destructive: installs into the SHARED gateway venv (not per-agent-
    # isolated) — a malicious/typosquatted package can affect every agent in
    # the process, not just the caller. Note (BO-7 cheap win 2/3): flagging
    # here changes decide()'s reason code (tool_destructive_defer) and the
    # agent-facing risk_summary_block text, but no tool in this codebase yet
    # calls request_confirmation on its own behalf before running — that live
    # HITL wiring is BO-14's job, not this flag. Don't read "destructive here"
    # as "a confirmation card already exists."
    "install_dependency":    {"read_only": False, "destructive": True,  "idempotent": True,  "open_world": True},
    # Coding skill — run_script executes arbitrary saved code; code_task runs a
    # bounded Copilot coding session. Both mutate the workspace and can reach
    # out (a script may hit the network), hence open_world. NOT flagged
    # destructive despite executing code: both are explicitly documented (see
    # the injected-tools addendum) as fast, non-interactive re-runs of
    # already-reviewed workspace scripts — confirming every call would
    # contradict that intentional design, not hardener it. The real gate on
    # what they can execute is decide()'s shell-denylist/workspace-
    # containment checks (BO-7 cheap win 1/3), which now see run_script's
    # actual path/args, not this annotation.
    "run_script":            {"read_only": False, "destructive": False, "idempotent": False, "open_world": True},
    "code_task":             {"read_only": False, "destructive": False, "idempotent": False, "open_world": True},
    "list_integrations":     {"read_only": True,  "destructive": False, "idempotent": True,  "open_world": False},
    "load_design_system":    {"read_only": True,  "destructive": False, "idempotent": True,  "open_world": False},
    # Notes / history / code search
    "save_note":             {"read_only": False, "destructive": False, "idempotent": False, "open_world": False},
    "recall_notes":          {"read_only": True,  "destructive": False, "idempotent": True,  "open_world": False},
    "query_history":         {"read_only": True,  "destructive": False, "idempotent": True,  "open_world": False},
    "github_search":         {"read_only": True,  "destructive": False, "idempotent": True,  "open_world": True},
    "github_repo_search":    {"read_only": True,  "destructive": False, "idempotent": True,  "open_world": True},
    # WS-31 CP-13d: a typed decision from a third-party model through the
    # Console Router. It changes nothing, and it reaches outside Metorite.
    "decide":                {"read_only": True,  "destructive": False, "idempotent": True,  "open_world": True},
    # WS-43d (maf_coding_engine.md §7.4): the sandbox tools. run_command runs
    # code, so it is a shell tool (manifest.SHELL_TOOLS), and it runs only in
    # the container, which has no network: open_world is False until a grant
    # (WS-43g). request_network_access asks the member for that grant on a
    # card (WS-43g2b). Neither is ever injected, so the risk block below never
    # names them.
    "run_command":           {"read_only": False, "destructive": False, "idempotent": False, "open_world": False},
    "request_network_access": {"read_only": False, "destructive": False, "idempotent": False, "open_world": True},
    # H-236: the other sandbox tools. MAF's eight file tools over the run's
    # TenantFileStore and the three tools of its SkillsProvider. They touch
    # only the run's own files, and a skill script runs in the container,
    # which has no network. So each one says open_world=False explicitly.
    "file_access_read":       {"read_only": True,  "destructive": False, "idempotent": True,  "open_world": False},
    "file_access_read_lines": {"read_only": True,  "destructive": False, "idempotent": True,  "open_world": False},
    "file_access_ls":         {"read_only": True,  "destructive": False, "idempotent": True,  "open_world": False},
    "file_access_grep":       {"read_only": True,  "destructive": False, "idempotent": True,  "open_world": False},
    "file_access_write":      {"read_only": False, "destructive": False, "idempotent": False, "open_world": False},
    "file_access_delete":     {"read_only": False, "destructive": True,  "idempotent": True,  "open_world": False},
    "file_access_replace":    {"read_only": False, "destructive": False, "idempotent": False, "open_world": False},
    "file_access_replace_lines": {"read_only": False, "destructive": False, "idempotent": False, "open_world": False},
    "load_skill":             {"read_only": True,  "destructive": False, "idempotent": True,  "open_world": False},
    "read_skill_resource":    {"read_only": True,  "destructive": False, "idempotent": True,  "open_world": False},
    "run_skill_script":       {"read_only": False, "destructive": False, "idempotent": False, "open_world": False},
    # H-236: chain tools that had no entry. emit_generative_ui renders in the
    # member's own sandboxed iframe, load_artifact_kit reads a bundled file,
    # and the four agent and org memory tools read and write the platform's
    # own store. None of them reaches outside Metorite.
    "emit_generative_ui":    {"read_only": False, "destructive": False, "idempotent": False, "open_world": False},
    "load_artifact_kit":     {"read_only": True,  "destructive": False, "idempotent": True,  "open_world": False},
    "recall_agent":          {"read_only": True,  "destructive": False, "idempotent": True,  "open_world": False},
    "recall_org":            {"read_only": True,  "destructive": False, "idempotent": True,  "open_world": False},
    "save_agent_memory":     {"read_only": False, "destructive": False, "idempotent": False, "open_world": False},
    "save_org_memory":       {"read_only": False, "destructive": False, "idempotent": False, "open_world": False},
    # WS-53 CRM-C7: the CRM read tools (`crm_tools.py`). Each one reads a
    # `/crm` route as the member, and nothing leaves the platform.
    "crm_list_records":      {"read_only": True,  "destructive": False, "idempotent": True,  "open_world": False},
    "crm_get_record":        {"read_only": True,  "destructive": False, "idempotent": True,  "open_world": False},
    "crm_list_fields":       {"read_only": True,  "destructive": False, "idempotent": True,  "open_world": False},
    "crm_list_pipelines":    {"read_only": True,  "destructive": False, "idempotent": True,  "open_world": False},
    "crm_deal_contacts":     {"read_only": True,  "destructive": False, "idempotent": True,  "open_world": False},
    "crm_list_owners":       {"read_only": True,  "destructive": False, "idempotent": True,  "open_world": False},
    # projects_ai_chat.md §14.10.9: with make_report=true it writes two files
    # and draws a card, so an edited turn must not run it again unseen. It
    # still sends only GET to the CRM.
    "crm_report":            {"read_only": False, "destructive": False, "idempotent": False, "open_world": False},
    "crm_aggregate":         {"read_only": True,  "destructive": False, "idempotent": True,  "open_world": False},
    "crm_stage_dwell":       {"read_only": True,  "destructive": False, "idempotent": True,  "open_world": False},
    "crm_list_modules":      {"read_only": True,  "destructive": False, "idempotent": True,  "open_world": False},
    "crm_list_module_records": {"read_only": True,  "destructive": False, "idempotent": True,  "open_world": False},
    "crm_get_module_record": {"read_only": True,  "destructive": False, "idempotent": True,  "open_world": False},
    # WS-53 CRM-Q27: search of note text by meaning. It reads
    # `GET /crm/notes/search` as the member. The query goes to the platform's
    # own embed door, as for `search_company`.
    "crm_search_notes":      {"read_only": True,  "destructive": False, "idempotent": True,  "open_world": False},
    # WS-CRM CRM-M1: the Change history of the CRM set-up. It reads
    # `GET /crm/change-history` as the member, and nothing leaves the platform.
    "crm_change_history":    {"read_only": True,  "destructive": False, "idempotent": True,  "open_world": False},
    # WS-53 CRM-Q32-5: the org-facts read (`org_facts_tools.py`). It reads
    # `GET /org/facts` as the member, and nothing leaves the platform.
    "org_facts":             {"read_only": True,  "destructive": False, "idempotent": True,  "open_world": False},
    # WS-53 CRM-Q32-8: the reply of a CRM question card. It posts the key that
    # the member picked to `/crm/questions/{id}/reply`, as the member. The
    # server decides: an admin's answer (Undo in CRM settings), or a proposal.
    "crm_answer_question":   {"read_only": False, "destructive": False, "idempotent": False, "open_world": False},
    # WS-53 CRM-Q33: a business rule that the member said, held in tenant
    # Redis for the member's confirm. It saves nothing by itself.
    "crm_propose_rule":      {"read_only": False, "destructive": False, "idempotent": False, "open_world": False},
    # WS-61 KR-2: company retrieval (`company_search_tools.py`). It reads
    # `GET /search/company` as the member, and nothing leaves the platform.
    "search_company":        {"read_only": True,  "destructive": False, "idempotent": True,  "open_world": False},
    # WS-FIND FIND-5: one name in every app (`company_search_tools.py`). It
    # reads `GET /search/names` as the member, and nothing leaves the platform.
    "resolve_name":          {"read_only": True,  "destructive": False, "idempotent": True,  "open_world": False},
    # WS-63 PZ-5: a name to one colleague (`profile_tools.py`). It reads
    # `GET /auth/me/assistant-profile/resolve-person` as the member, and
    # nothing leaves the platform.
    "resolve_person":        {"read_only": True,  "destructive": False, "idempotent": True,  "open_world": False},
    # WS-63 PZ-6a: the five profile writes (`profile_tools.py`). Each changes
    # the member's own profile through `/auth/me/assistant-profile` as the
    # member, offers Undo, and sends nothing outside the platform. Each
    # refuses outside the member's own chat (`WRITES_OPEN`).
    "profile_remember":      {"read_only": False, "destructive": False, "idempotent": False, "open_world": False},
    "profile_forget":        {"read_only": False, "destructive": False, "idempotent": True,  "open_world": False},
    "profile_set":           {"read_only": False, "destructive": False, "idempotent": True,  "open_world": False},
    "profile_alias":         {"read_only": False, "destructive": False, "idempotent": True,  "open_world": False},
    # PZ-6a fix round 1: the spoken Undo of the last chat change.
    "profile_undo":          {"read_only": False, "destructive": False, "idempotent": False, "open_world": False},
    # WS-63 PZ-26: the interview. It reads the open areas and marks one. A
    # mark changes the member's own interview state and sends nothing out.
    "profile_interview":     {"read_only": False, "destructive": False, "idempotent": False, "open_world": False},
    # WS-61 KB-4a: the two Knowledge reads (`knowledge_tools.py`). Each reads
    # a `/knowledge` route as the member, and nothing leaves the platform.
    "read_page":             {"read_only": True,  "destructive": False, "idempotent": True,  "open_world": False},
    "list_spaces":           {"read_only": True,  "destructive": False, "idempotent": True,  "open_world": False},
    # WS-61 KB-5a: the two Knowledge proposals. Each files a draft or a
    # proposal row behind one card, as the member, and publishes nothing.
    # A person accepts in the app. Nothing leaves the platform.
    "propose_page":          {"read_only": False, "destructive": False, "idempotent": False, "open_world": False},
    "propose_edit":          {"read_only": False, "destructive": False, "idempotent": False, "open_world": False},
    # PAR-3 (task 3105): the four Knowledge writes. Each shows the full text
    # on one card, and writes as the member. A new page is a draft. An edit
    # keeps each old version, so none is destructive. Nothing leaves the platform.
    "create_page":           {"read_only": False, "destructive": False, "idempotent": False, "open_world": False},
    "edit_page":             {"read_only": False, "destructive": False, "idempotent": False, "open_world": False},
    "create_space":          {"read_only": False, "destructive": False, "idempotent": False, "open_world": False},
    "edit_space":            {"read_only": False, "destructive": False, "idempotent": False, "open_world": False},
    # PAR-3b (task 3901): the move and the revert of a draft, behind one card.
    # Each keeps the old versions, so none is destructive. The eight more
    # Knowledge reads only read, as the member. Nothing leaves the platform.
    "move_page":             {"read_only": False, "destructive": False, "idempotent": False, "open_world": False},
    "revert_page":           {"read_only": False, "destructive": False, "idempotent": False, "open_world": False},
    "list_pages":            {"read_only": True,  "destructive": False, "idempotent": True,  "open_world": False},
    "list_recent":           {"read_only": True,  "destructive": False, "idempotent": True,  "open_world": False},
    "read_page_version":     {"read_only": True,  "destructive": False, "idempotent": True,  "open_world": False},
    "list_backlinks":        {"read_only": True,  "destructive": False, "idempotent": True,  "open_world": False},
    "list_proposals":        {"read_only": True,  "destructive": False, "idempotent": True,  "open_world": False},
    "list_sources":          {"read_only": True,  "destructive": False, "idempotent": True,  "open_world": False},
    "list_gaps":             {"read_only": True,  "destructive": False, "idempotent": True,  "open_world": False},
    "list_maintenance":      {"read_only": True,  "destructive": False, "idempotent": True,  "open_world": False},
    # WS-47 WAC-10a: queues an element for the member's own WhatsApp chat.
    # `bot_run` sends it to the member who asked, so it reaches no third party.
    "whatsapp_ui":           {"read_only": False, "destructive": False, "idempotent": False, "open_world": False},
    # WS-67 OA-4: the member's corrections and limits of one chat
    # (`chat_constraints.py`). Each writes a short list of the member's own
    # words in tenant Redis, and nothing leaves the platform.
    "keep_correction":       {"read_only": False, "destructive": False, "idempotent": True,  "open_world": False},
    "drop_correction":       {"read_only": False, "destructive": False, "idempotent": True,  "open_world": False},
    # WS-CO CO-11b: the pin of this chat (`chat_pin_tools.py`). It sends the
    # pin route of the gateway as the member, and changes only the member's
    # own row. A second pin keeps the first. Nothing leaves the platform.
    "pin_chat":              {"read_only": False, "destructive": False, "idempotent": True,  "open_world": False},
    # CTX-1 (#825): pages of a stored tool result. It reads an in-process
    # store of this chat and nothing leaves the platform.
    "read_tool_result":      {"read_only": True,  "destructive": False, "idempotent": True,  "open_world": False},
    # API-4 and API-10c-P (task 5396): the shared API tools of the chat
    # (`orchestrator/api_tools.py`). Find and describe read our own template
    # and send nothing. `api_read` runs a class A op only: the read route
    # refuses each class B or C op, and a hidden op is the one 404. It reaches
    # the API, so it says `open_world`. `api_tools` reads these hints from
    # here, so the hints have one source. API-10c-S (task 5435): a spawn job
    # may name them, so `subagent_contract.parse_jobs` accepts the names and the
    # worker run attaches them with the parent's member (`api_connections.md`
    # §4.0). A write tool of a later slice gets its own name and entry, so it
    # never passes as read-only by accident.
    "api_find_operations":   {"read_only": True,  "destructive": False, "idempotent": True,  "open_world": False},
    "api_describe_operation": {"read_only": True,  "destructive": False, "idempotent": True,  "open_world": False},
    "api_read":              {"read_only": True,  "destructive": False, "idempotent": True,  "open_world": True},
    # DATA-3b-1 (task 5416, `datasets.md` §9): `data_query`
    # (`orchestrator/data_tools.py`) reads a dataset that Metorite keeps, and
    # sends nothing off the platform. The values are its risk note. So a spawn
    # job may name it when the parent holds it. `data_fetch` has no entry: it
    # reaches outside and writes a set, so a child never holds it.
    "data_query":            {"read_only": True,  "destructive": False, "idempotent": True,  "open_world": False},
}

#: Tools that only a sandboxed run holds (WS-43d). ``_inject_agent_tools`` never
#: adds them, and only a factory that the broker covers attaches them, to ONE
#: run. :func:`risk_summary_block` leaves them out, so the addendum of every
#: other agent stays byte-identical (``tests/unit/test_run_command_tool.py``).
SANDBOX_TOOL_NAMES: frozenset[str] = frozenset({
    "run_command", "request_network_access",
    "file_access_read", "file_access_read_lines", "file_access_ls", "file_access_grep",
    "file_access_write", "file_access_delete", "file_access_replace",
    "file_access_replace_lines", "load_skill", "read_skill_resource", "run_skill_script",
})

#: Names that H-236 registered only so that each one carries an explicit
#: ``open_world``. The risk block leaves them out, so it stays the text it
#: was before H-236.
_H236_UNLISTED: frozenset[str] = frozenset({
    "emit_generative_ui", "load_artifact_kit", "recall_agent", "recall_org",
    "save_agent_memory", "save_org_memory",
    # Not H-236's, and left out for the same reason: only a WhatsApp run holds
    # it, so the block of every other agent stays byte-identical.
    "whatsapp_ui",
    # SBX-19: dark by org (`COMPUTE_RUN_ORGS`), so the risk block of every agent
    # stays byte-identical.
    "compute_run",
    # API-10c-P: the shared API tools attach only to a run of an org of
    # API_CHAT_ORGS. So the risk block of every agent stays byte-identical.
    "api_find_operations",
    "api_describe_operation",
    "api_read",
    # WS-67 OA-9b: only the orchestrator holds it, and only for an org on
    # SPAWN_SUBAGENTS_ORGS. No other agent's block names it, so every block
    # stays byte-identical.
    "spawn_subagents",
    # WS-53 CRM-C7: the twelve CRM reads. They only read, so the risk block
    # gains nothing from them, and it stays byte-identical for every agent.
    "crm_list_records",
    "crm_get_record",
    "crm_list_fields",
    "crm_list_pipelines",
    "crm_deal_contacts",
    "crm_list_owners",
    "crm_report",
    "crm_aggregate",
    "crm_stage_dwell",
    "crm_list_modules",
    "crm_list_module_records",
    "crm_get_module_record",
    # WS-53 CRM-Q27: the search of notes reads only, on the same terms.
    "crm_search_notes",
    # WS-CRM CRM-M1: the read of the Change history, on the same terms.
    "crm_change_history",
    # WS-53 CRM-Q32-5: the org-facts read, on the same terms.
    "org_facts",
    # WS-53 CRM-Q32-8: the reply of a card that the member picked. It is no
    # destructive act, and it goes with `org_facts`, so the block stays the same.
    "crm_answer_question",
    # WS-53 CRM-Q33: the hold of a rule for the member's confirm, on the same
    # terms. It saves nothing by itself.
    "crm_propose_rule",
    # WS-61 KR-2: company retrieval only reads, and only the orchestrator
    # holds it, behind COMPANY_SEARCH_ENABLED. So every risk block stays
    # byte-identical.
    "search_company",
    # WS-FIND FIND-5: the name lookup only reads, and only the orchestrator
    # holds it, for an org of FIND_ORGS. So every risk block stays the same.
    "resolve_name",
    # WS-61 KB-4a: the two Knowledge reads, on the same terms.
    "read_page",
    "list_spaces",
    # WS-61 KB-5a: the two proposals. Only the orchestrator holds them,
    # behind COMPANY_SEARCH_ENABLED, and each asks with a card first. So
    # every risk block stays byte-identical.
    "propose_page",
    "propose_edit",
    # PAR-3 (task 3105): the four Knowledge writes, on the same terms. Only
    # the orchestrator holds them, behind KNOWLEDGE_CHAT_WRITES.
    "create_page",
    "edit_page",
    "create_space",
    "edit_space",
    # PAR-3b (task 3901): the move, the revert and the eight reads, on the
    # same terms. Only the orchestrator holds them, behind KNOWLEDGE_CHAT_WRITES.
    "move_page",
    "revert_page",
    "list_pages",
    "list_recent",
    "read_page_version",
    "list_backlinks",
    "list_proposals",
    "list_sources",
    "list_gaps",
    "list_maintenance",
    # WS-63 PZ-5: the colleague lookup only reads, and only the orchestrator
    # holds it, behind ASSISTANT_PROFILE_ENABLED. So every risk block stays
    # byte-identical.
    "resolve_person",
    # WS-63 PZ-6a: the five profile writes, on the same terms. Only the
    # orchestrator holds them, behind ASSISTANT_PROFILE_ENABLED.
    "profile_remember",
    "profile_forget",
    "profile_set",
    "profile_alias",
    "profile_undo",
    "profile_interview",
    # WS-67 OA-4: the two correction tools, on the same terms. Only the
    # orchestrator holds them, behind CHAT_CONSTRAINTS. So every risk block
    # stays byte-identical.
    "keep_correction",
    "drop_correction",
    # WS-CO CO-11b: the pin of this chat, on the same terms. Only the
    # orchestrator holds it, behind CHAT_PIN_TOOL_ORGS. So every risk block stays
    # byte-identical.
    "pin_chat",
    # CTX-1 (#825): the page reader of a stored result. It only reads, and
    # only the orchestrator holds it, behind TOOL_RESULT_SPILL `on`.
    "read_tool_result",
    # API-10c-S (task 5435): the three API tools. Only a run of an org of
    # API_CHAT_ORGS with a verified member holds them, so every risk block
    # stays byte-identical.
    "api_find_operations",
    "api_describe_operation",
    "api_read",
    # DATA-3b-1 (task 5416): only a run of an org of DATASETS_ORGS with a
    # verified member holds `data_query`, so every risk block stays
    # byte-identical.
    "data_query",
})

#: Every name that :func:`annotate` registered: an agent's OWN tool. They
#: used to join the risk block whenever their module was imported, so the
#: block changed with the import order of one process. Now each agent's block
#: names its own risky tools only (:func:`risk_summary_block`, ``own=``).
_AGENT_OWN: set[str] = set()

#: The platform's own names: the entries this module defines, captured before
#: any :func:`annotate` call or runtime registration. The risk block lists
#: these, so it no longer depends on what one process imported.
_PLATFORM_STATIC: frozenset[str] = frozenset(TOOL_ANNOTATIONS)

#: RX-1: the parameters of each tool that says ``card_write``, read when the
#: tool registers. A caller with only a NAME cannot read a signature, so
#: ``egress.is_held_card_write`` holds a bare name to this record.
CARD_WRITE_PARAMS: dict[str, frozenset[str]] = {}


def annotate(
    *,
    read_only: bool = False,
    destructive: bool = False,
    idempotent: bool = False,
    open_world: bool | None = None,
    card_bound: bool = False,
    card_write: bool = False,
) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """Decorator registering risk annotations for an agent-defined tool.

    ``open_world`` has no default (H-236). A tool that omits it carries no
    ``open_world`` key, and ``acb_skills.egress`` then counts it as able to
    send data off the platform. So every tool states it.

    ``card_bound`` (EM-CR and H-374, ``email_app_master_plan.md`` §18) marks
    a send that the member confirms on its card. The mark alone keeps
    nothing in a held run: ``egress.is_card_bound_send`` also needs the
    tool's name on its list and its pinned parameters. The key is set only
    when it is true, so every other tool's hints stay as they were.

    ``card_write`` (RX-1, D169) marks a first-party write that always shows
    its exact change on one card. The mark alone keeps nothing in a held
    chat: ``egress.is_held_card_write`` also needs the tool's name on its
    list and its pinned parameters.

    Example::

        @annotate(destructive=True, open_world=True)
        async def send_email(...): ...
    """
    hints: dict[str, bool] = {
        "read_only": read_only,
        "destructive": destructive,
        "idempotent": idempotent,
    }
    if open_world is not None:
        hints["open_world"] = bool(open_world)
    if card_bound:
        hints["card_bound"] = True
    if card_write:
        hints["card_write"] = True

    def _wrap(fn: Callable[..., Any]) -> Callable[..., Any]:
        TOOL_ANNOTATIONS[fn.__name__] = hints
        _AGENT_OWN.add(fn.__name__)
        fn.__tool_risk__ = hints  # type: ignore[attr-defined]
        if card_write:
            CARD_WRITE_PARAMS[fn.__name__] = frozenset(inspect.signature(fn).parameters)
        return fn

    return _wrap


def get_annotations(tool: str | Callable[..., Any]) -> dict[str, bool] | None:
    """Annotations for a tool (by name or callable), or None if unregistered."""
    name = tool if isinstance(tool, str) else getattr(tool, "__name__", "")
    return TOOL_ANNOTATIONS.get(name)


def is_destructive(tool: str | Callable[..., Any]) -> bool:
    """True when the tool is registered as destructive.

    Unregistered tools return False — callers gating destructive actions must
    require an explicit human approval path regardless (fail closed lives in
    ``request_confirmation``, not here).
    """
    hints = get_annotations(tool)
    return bool(hints and hints["destructive"])


def risk_summary_block(own: Iterable[tuple[str, bool, bool, bool]] = ()) -> str:
    """Byte-stable addendum block summarising tool risk classes.

    Rendered into the injected-tools system-prompt addendum so the agent can
    reason about which calls are safe to make freely vs. which reach outside
    the platform or mutate state.

    It is PER AGENT and deterministic (H-236). It lists the platform's own
    names (:data:`_PLATFORM_STATIC`, without the sandbox tools), plus every
    annotated tool of THIS agent in *own*: ``(name, read_only, destructive,
    open_world)``, on the same four lines as a platform name. The caller
    builds *own* from the agent's own tool list, the app and workflow tools
    it was given included, never from the process-wide registry. So no tool
    of another agent joins the block, and the text does not depend on what
    one process imported.
    """
    unlisted = SANDBOX_TOOL_NAMES | _H236_UNLISTED
    listed: dict[str, dict[str, bool]] = {
        n: dict(TOOL_ANNOTATIONS.get(n, {})) for n in _PLATFORM_STATIC if n not in unlisted
    }
    for name, ro, de, ow in own:
        listed.setdefault(name, {"read_only": ro, "destructive": de, "open_world": ow})
    read_only = sorted(n for n, h in listed.items() if h.get("read_only"))
    writes = sorted(
        n for n, h in listed.items()
        if not h.get("read_only") and not h.get("destructive")
    )
    destructive = sorted(n for n, h in listed.items() if h.get("destructive"))
    open_world = sorted(n for n, h in listed.items() if h.get("open_world"))

    lines = [
        "### Tool risk annotations",
        f"- Read-only (call freely): {', '.join(read_only)}",
        f"- State-writing (reversible): {', '.join(writes)}",
    ]
    if destructive:
        lines.append(
            "- DESTRUCTIVE (irreversible/outward — always confirm with the "
            f"user first): {', '.join(destructive)}"
        )
    lines.append(
        f"- Open-world (reaches outside {product_name()}): {', '.join(open_world)}"
    )
    return "\n".join(lines)
