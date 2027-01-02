"""The tenant boundary, as a ratchet (WS-29).

⚠️ **113 of Metorite's 148 tables still carry no tenant key.** That is not
a bug list — it is the honest state of a system built for one organisation. The
bug would be adding the 147th.

**137 → 123 → 113 → 114.** (+1 2026-08-10: `crm_auto_lead_cursors`, mig 163 —
per-mailbox cursor, tenant derived through `email_accounts`; see its baseline
entry.) WS-29a keyed all 17 `pm_*` tables of the day (migration 161) — and the
two that arrived after it, `pm_intake` (164) and `pm_task_watchers` (165), were
keyed at CREATE time, so the Projects app is **19 of 19** scoped — while
they were still empty enough to make it a one-line default rather than a
backfill. Then `main`'s MT-0d keyed `provider_keys`, `model_config`,
`mcp_servers` and `plugins`, and MT-1a introduced a control plane that is
cross-tenant on purpose. The ratchet is what turns each of those into a
*required* edit: the "gained a key, leave the baseline" rule below goes red the
moment a migration lands, and stays red until this file and the schema agree.

## Why this file exists ALONGSIDE `test_tenant_coverage.py`

They are not duplicates, and the difference is the whole reason this one
survived the merge with `main`.

`test_tenant_coverage.py` (MT-1b) asks whether the **generator** covers every
table — it reads `gen_tenant_migration.discover_tables()` and the `EXEMPT` map.
It never looks at what an existing `organization_id` actually *references*.

This file matches the **foreign key's target**, and that distinction is not
hypothetical:

    crm_contacts.organization_id  REFERENCES crm_companies   -- a CUSTOMER
    pm_tasks.organization_id      REFERENCES organization        -- the TENANT

Three CRM tables carried the first kind until WS-53 CRM-T1 (2026-10-11, D95.2).
Now 144_crm.sql calls the customer company `company_id`, and migration 241
gives all 13 `crm_*` tables the tenant key. A name-based check read them as
scoped while they were not scoped at all. That mistake was in the first version of THIS file
too — it published "6 tables scoped" when the answer was 3 — and matching the FK
target is what corrected it. The same blind spot then turned out to be live in
MT-1b's generator, which would have emitted `UPDATE crm_contacts SET
organization_id = <tenant>` into a column whose FK points at `crm_companies`
and aborted phase 2 in the maintenance window. `HOMONYM_BLOCKED` is the fix;
the assertions below are what stop it coming back.

## The rules

  * a table **not** in the baseline, not exempt and not blocked must carry a
    real tenant FK — this is the case that matters, because it is every table
    nobody has written yet;
  * a baselined table may stay as it is;
  * a baselined table that **gained** a tenant key fails until it is removed
    from the baseline, so the debt figure above is always the real one;
  * every discovered table lands in exactly one of the four buckets — the
    partition `test_tenant_coverage.py`'s docstring promises and its assertions
    do not actually check.

That third rule is what makes the others credible. A baseline only ever edited
downward when somebody happens to notice is a baseline that quietly becomes
fiction.

**Scope note.** `organization_id` on the table is the *shape*, not the
enforcement. D-MT-2 — open when this file was written — was **answered on `main`
as D15: pooled, enforced by RLS** against the `app.tenant_id` GUC that
`acb_common.db.tenant_session()` binds. `specs/saas_multitenancy.md` is
canonical for that. The column is what every one of those designs wanted, so
nothing here changes because of it.
"""

from __future__ import annotations

import glob
import importlib.util
import os
import re
import sys
from pathlib import Path

_REPO = Path(__file__).resolve().parents[2]

#: `LiteLLM_*` is a vendored product with its own tenancy model; it is not ours
#: to scope and its tables never reach our code.
FOREIGN_PREFIX = "LiteLLM"


def _generator():
    """Import ``scripts/gen_tenant_migration.py`` (not an installed package).

    Read rather than copied: `EXEMPT` and `HOMONYM_BLOCKED` are decisions, and a
    second hand-maintained copy of a decision is a copy that will disagree.
    """
    path = _REPO / "scripts" / "gen_tenant_migration.py"
    spec = importlib.util.spec_from_file_location("gen_tenant_migration", path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules["gen_tenant_migration"] = mod
    spec.loader.exec_module(mod)
    return mod


#: Tables that carry a tenant key today. Not a baseline — the goal state.
EXPECTED_SCOPED = {
    "app_user",
    # Migration 234: the logo and the default look, keyed per organization
    # after two uploads failed on an unbound connection (2026-10-08).
    "org_settings",
    # Migration 239 (H-256): one settings row for each organization of a
    # member, keyed `(organization_id, user_id)`.
    "user_settings",
    "org_group",
    "org_role",
    # WS-29a — the whole Projects app, keyed while it was empty (17 tables,
    # migration 161) — plus the two WS-27u/v tables that arrived after it and
    # were keyed at CREATE time (164 `pm_intake`, 165 `pm_task_watchers`).
    # ⚠️ Listing them here is bookkeeping, not enforcement: this set is only
    # asserted to be a SUBSET of what `_scan()` finds, so an omission is silent.
    # The enforcement is `test_a_new_table_must_carry_a_tenant_key`.
    "pm_activities", "pm_custom_fields", "pm_intake", "pm_notifications",
    "pm_project_grants", "pm_projects", "pm_recurrences", "pm_tags",
    "pm_task_assignees", "pm_task_attachments", "pm_task_counters",
    "pm_task_links", "pm_task_personal", "pm_task_statuses",
    "pm_task_types", "pm_task_watchers",
    "pm_tasks", "pm_view_task_positions", "pm_views",
    # WS-53 CRM-T1 (2026-10-11): migration 241 gives every `crm_*` table the
    # tenant key, FORCE row level security and per-tenant unique keys.
    "crm_activities", "crm_auto_lead_cursors", "crm_companies",
    "crm_contacts", "crm_deal_contacts", "crm_deal_statuses", "crm_deals",
    "crm_field_defs",
    "crm_lead_statuses", "crm_leads", "crm_lost_reasons",
    "crm_status_changes", "crm_sync_cursors", "crm_zoho_tombstones",
    # WS-53 CRM-T5 (2026-10-11): migration 243, one settings row for each
    # organization, keyed on the tenant `organization_id`, FORCE RLS.
    "crm_settings",
    # WS-53 CRM-Z2 (2026-10-11): the registry of external connections.
    "integration_connections",
    # WS-53 CRM-Z4/Z5 (2026-10-11): one row for each run of the mirror sync.
    "crm_sync_runs",
    # WS-53 CRM-Q1/Q2 (2026-10-12): the source profile and the deal pipelines.
    "crm_source_profiles",
    "crm_pipelines",
    "crm_pipeline_stages",
    # WS-CRM CRM-M4a (2026-11-08): migration 386, the lead statuses of each
    # lead pipeline.
    "crm_lead_pipeline_stages",
    # WS-53 CRM-Q8 (2026-10-12): the saved views of the lists and boards.
    "crm_views",
    # WS-53 CRM-Q6a (2026-10-12): the generic record store of the mirror.
    "crm_module_records",
    # WS-53 CRM-Q7a (2026-10-12): the field rules of the Field map.
    "crm_field_rules",
    # WS-53 CRM-C4a (2026-10-13): the sections of the field studio.
    "crm_field_sections",
    # WS-53 CRM-C6a (2026-10-14): the lead-conversion mapping.
    "crm_convert_mappings",
    # WS-57 TR-1 (2026-10-13): the URL references of a task.
    "pm_task_refs",
    # WS-55 EA-12a (2026-10-14): agent runs on a task and their activities.
    "pm_agent_runs", "pm_agent_run_activities",
    # WS-55 SW-10a (2026-10-25): the strands of agent runs (the fingerprint
    # of a nudge, and the recovery record).
    "pm_agent_run_strands",
    # SW-27a (2026-11-22, task 861): the named number sequences of a project
    # and the reservations that hand each number out once.
    "pm_project_sequences", "pm_sequence_reservations",
    # WS-STU C1 (2026-11-01): migration 323 puts `apps.organization_id` on
    # the numbered ladder, because an object's foreign key names
    # `apps (organization_id, id)`. Production has the column already. The
    # migration 324 (WS-PKG PKG-4, 321 at build) holds the same block.
    "apps",
    # H-201d (2026-11-07, task 1719): migration 354 puts
    # `agent_avatars.organization_id` on the numbered ladder, because the
    # per-tenant unique index needs it, as 223 did for `email_accounts`.
    "agent_avatars",
    # WS-39 SP-1 (2026-11-08): the cycle store, keyed at CREATE time.
    "pm_cycles", "pm_cycle_tasks", "pm_cycle_committed", "pm_cycle_capacity",
    # WS-39 LP-1a (2026-11-08): the updates of a project, keyed at CREATE time.
    "pm_project_updates",
    # WS-39 TPL-1a (2026-11-08): the template store, keyed at CREATE time.
    "pm_templates", "pm_template_applies",
    # WS-39 EM-2 (2026-12-30, task 7174): migration 899, the calls of the plan
    # door, keyed at CREATE time, FORCE RLS.
    "pm_plan_applies",
    # WS-39 LOG-3 (2026-12-31, task 7215): migration 915, the change log of the
    # projects and their grants, keyed at CREATE time, FORCE RLS.
    "pm_change_log",
    # WS-STU D13b (2026-11-14): migration 523 (442 at build), the bytes of a file of a
    # record of a Studio app, keyed at CREATE time, FORCE RLS.
    "studio_record_files",
    # Task 3844 (2026-11-22): migration 487 puts `organization_id` on the
    # numbered ladder for `copilot_config` and `notes_glossary`, because the
    # per-org unique keys need it, as 354 did for `agent_avatars`.
    "copilot_config", "notes_glossary",
    # INT-FIX-1 (2026-11-30, task 4623): migration 563 puts `organization_id`
    # on the numbered ladder for `custom_api_definitions`, because the
    # per-org unique key of a custom API needs it.
    "custom_api_definitions",
    # H-312b (2026-11-22, task 1646): migration 515 puts `organization_id` on
    # the numbered ladder for three member tables of the task routes, so each
    # statement there can name the bound org.
    "calendar_day_state", "calendar_rollover_log", "task_accounts",
    # WS-MCP SW-72 (2026-11-29, task 4251): migration 538, the release record,
    # keyed at CREATE time, FORCE RLS.
    "pm_release_events",
    # WS-SF SF-7 (task 4314): migration 560, the GitHub issues of a repo,
    # keyed at CREATE time, FORCE RLS.
    "pm_github_repos", "pm_github_issues",
    # WS-SF SF-8a (2026-11-30, task 4315): migration 557, the write-back
    # ledger of GitHub issues, keyed at CREATE time, FORCE RLS.
    "pm_github_writeback",
    # WS-MCP SW-108b-1 (2026-11-30, task 4152): migration 559, the dispatch
    # record of an orchestrator, keyed at CREATE time, FORCE RLS.
    "pm_agent_dispatches",
    # H-444 gap 1 (2026-12-01, task 4693): migration 575, the ledger of the
    # cap on dispatched agent runs, keyed at CREATE time, FORCE RLS.
    "pm_agent_dispatch_runs",
    # API-8a S3b (2026-12-02, task 4833): migration 591, the API templates
    # that an org approved, keyed at CREATE time, FORCE RLS.
    "api_org_templates",
    # WS-STU C23b-1 (2026-12-04, task 3348): migration 616, the code lists of
    # an org and their codes, keyed at CREATE time, FORCE RLS.
    "studio_code_lists", "studio_codes",
    # WS-STU C23c (2026-12-04, task 3349): migration 619, the favourite codes
    # of each member for a code list, keyed at CREATE time, FORCE RLS.
    "studio_code_favourites",
    # WS-STU STU-CAP-3 (2027-01-01, task 7361): `*_studio_draft_blobs.sql`, the file texts of
    # the draft history of a Studio app, keyed at CREATE time, FORCE RLS.
    "studio_draft_blobs",
    # WS-DATA DATA-2a (2026-12-06, task 5408): migration 646, the dataset
    # store, keyed at CREATE time, FORCE RLS. A row of a set keys its set by
    # `(organization_id, data_set_id)`.
    "data_sets",
    "data_set_rows",
    # WS-MCP SW-121a (2026-12-06, task 5037): migration 653, the stand-in
    # record of an addressed agent question, keyed at CREATE time, FORCE RLS.
    "pm_answer_stand_ins",
    # WS-MCP SW-64 (2026-12-08, task 5462): migration 655, the notices to a
    # running agent, keyed at CREATE time, FORCE RLS.
    "pm_agent_run_notices",
    # FORGE-3 (2026-12-10, task 5956): migration 705, the start orders of
    # Metorite Forge, keyed at CREATE time, FORCE RLS.
    "pm_agent_run_starts",
    # SRV-5a (2026-12-31, task 7391): migration 926, the work log of an agent
    # session, keyed at CREATE time, FORCE RLS.
    "pm_agent_run_log",
    # FORGE-W8 (2026-12-12, task 6065): migration 763, the marks of a member
    # who saw an ended agent run, keyed at CREATE time, FORCE RLS.
    "pm_agent_run_seen",
}

#: ⚠️ FROZEN at 113 — it was 114 until 2026-09-21, when `people`
#: EARNED its way out: migration 209 gave it `organization_id` on the
#: numbered ladder (H-125). A baseline that only ever grows is a debt
#: register; this is the first row to leave it, and the count moves
#: DOWN with it or the register stops meaning anything.
#: (Previously 114 = 113 + the mig-163 mailbox cursor.) Every table predating the multi-tenant decision that is
#: neither exempt (a deliberate cross-tenant table — see the generator's
#: `EXEMPT`) nor blocked (a name collision — see `HOMONYM_BLOCKED`).
#:
#: Adding a name here is allowed and must come with a reason in the PR; adding
#: one *silently* is how a 113 becomes a 140 without anybody choosing it.
#:
#: Nothing that appears in the generator's `EXEMPT` or `HOMONYM_BLOCKED` belongs
#: here — one table, one bucket, asserted below.
BASELINE_UNSCOPED = {
# access_*
    "access_request",
# action_*
    "action_item",
# agent_*
    # ⚠️ `agent_avatars` LEFT this list on 2026-11-07. Migration 354 (H-201d)
    # put `organization_id` on the numbered ladder for the per-tenant key.
    "agent_blob", "agent_file_history", "agent_run",
    "agent_skill_setting",
# app_*
    "app_audit", "app_data", "app_files", "app_grants", "app_pins",
    "app_tool_grants",
# audit_*
    "audit_event",
# chat_*
    "chat_message", "chat_session", "chat_session_agent",
    "chat_session_participant",
# copilot_*
    # ⚠️ `copilot_config` LEFT this list on 2026-11-22. Migration 487 (task
    # 3844) put `organization_id` on the numbered ladder for the per-org key.
    "copilot_event",
# crm_*
#   — all 13 left this baseline in WS-53 CRM-T1 (migration 241). They are
#     asserted as scoped by `EXPECTED_SCOPED` above.
# custom_*
    # ⚠️ `custom_api_definitions` LEFT this list on 2026-11-30. Migration 563
    # (INT-FIX-1, task 4623) put `organization_id` on the numbered ladder for
    # the per-org unique key of a custom API.
# customer_*
    "customer",
# deal_*
    "deal",
# dynamic_*
    "dynamic_agents",
# email_*
    # ⚠️ `email_accounts` LEFT this list on 2026-10-02. Migration 223 (WS-17
    # EM-T2a) put `organization_id` on the NUMBERED ladder for that one table,
    # because the per-tenant unique index needs it, as 209 did for `people`.
    "email_actions", "email_ai_drafts",
    "email_assistant_settings", "email_attachments", "email_cold_senders",
    "email_contacts", "email_embeddings", "email_executed_rules",
    "email_folders", "email_knowledge", "email_learned_patterns",
    "email_messages", "email_newsletters", "email_rule_guidance",
    "email_rule_patterns", "email_rules", "email_senders", "email_sync_log",
    "email_thread_status", "email_voice_profiles",
# gtd_*
    "attachments",
    # ⚠️ `calendar_day_state`, `calendar_rollover_log` and `task_accounts`
    # LEFT this list on 2026-11-22. Migration 515 (H-312b) put
    # `organization_id` on the numbered ladder for the three tables.
    # ⚠️ `people` LEFT this list on 2026-09-21. Migration 209 put
    # `organization_id` on the NUMBERED ladder for that one table, because
    # H-125 needed a per-tenant unique index and could not wait for the
    # whole generated phase (H-104). The other 142 tables still wait.
    # ⚠️ Six more LEFT on 2026-09-23. Migration 217 (WS-39 S8) dropped the
    # `gtd_*` task store: gtd_items, gtd_waiting, gtd_projects, gtd_spaces,
    # gtd_folders and gtd_contexts. The three survivors carry their new names.
    "my_tasks_horizons", "people_resumes",
    # ⚠️ `user_settings` LEFT this list on 2026-10-10. Migration 239 (H-256)
    # put `organization_id` on the numbered ladder and keyed the table on
    # `(organization_id, user_id)`.
    "my_tasks_reviews",
# live_*
    "live_session",
# meeting_*
    "meeting", "meeting_bot", "meeting_note", "meeting_recording",
# message_*
    "message",
# notes_*
    # ⚠️ `notes_glossary` LEFT this list on 2026-11-22. Migration 487 (task
    # 3844) put `organization_id` on the numbered ladder for the per-org key.
# org_*
    "org_group_member", "org_role_permission",
# pending_*
    "pending_actions", "pending_commit",
# person_*
    "person",
# pm_*
#   — all 17 left this baseline in WS-29a (migration 161). They are asserted
#     as scoped by `EXPECTED_SCOPED` above, so their absence here is checked
#     rather than merely assumed.
# project_*
    "project",
# summary_*
    "summary_run",
# task_*
    "task",
# transcript_*
    "transcript_segment",
# user_*
    "user_permission_override", "user_role",
# wa_*
    "wa_accounts", "wa_ai_drafts", "wa_categories", "wa_chat_avatars",
    "wa_chat_labels", "wa_chat_status", "wa_chats", "wa_commitments",
    "wa_contacts", "wa_group_summaries", "wa_labels", "wa_media",
    "wa_message_embeddings", "wa_messages", "wa_saved_replies",
    "wa_sync_log", "wa_templates",
# workflow_*
    "workflow_modules", "workflow_run_pauses", "workflow_runs",
    "workflow_triggers", "workflow_versions",
# workflows_*
    "workflows",}


#: ``organization_id … REFERENCES organization`` — the TENANT, on the same line
#: or the next one. Whitespace-tolerant because the migrations column-align.
_TENANT_FK = re.compile(
    r"\borganization_id\b[^,]*?REFERENCES\s+organization\s*\(", re.I | re.S
)


def _references_the_tenant(body: str) -> bool:
    """Does this table body carry a tenant key — as opposed to a HOMONYM?

    ⚠️ **This function exists because the first version of this file was wrong,
    and wrong in the direction that flatters.** It matched the column NAME, so
    it counted `crm_activities`, `crm_contacts` and `crm_deals` as tenant-scoped
    on the strength of an `organization_id` that `REFERENCES crm_companies`
    — a CUSTOMER COMPANY, not the tenant root. The published figure was six
    scoped tables; it was three.

    A guard that can be satisfied by a coincidence of naming is not a guard: any
    future table with an `organization_id` pointing anywhere at all would have
    passed silently, which is precisely the failure this ratchet exists to
    prevent. The foreign key's TARGET is the claim, so the target is what is
    matched.
    """
    return bool(_TENANT_FK.search(body))


def _scan() -> tuple[set[str], set[str]]:
    """Every table the migrations define, and which of them are tenant-scoped.

    Read from the migrations rather than from `schema.generated.sql`, which is
    stale (it predates migration 146 and knows about none of the `pm_*`
    tables), and rather than from a live connection, which this suite does not
    have.

    **`ALTER TABLE … ADD COLUMN organization_id` counts.** That is how
    `app_user` got its tenant key in migration 130, so a `CREATE TABLE`-only
    scan reports the one table that matters most as unscoped — it did, in the
    first version of this file, and the answer was checked against a real
    Postgres before this was written.
    """
    tables: set[str] = set()
    scoped: set[str] = set()
    dropped: set[str] = set()
    for path in sorted(glob.glob("infra/postgres/*.sql")):
        if os.path.basename(path) == "schema.generated.sql":
            continue
        with open(path, encoding="utf-8") as handle:
            src = handle.read()
        for match in re.finditer(
            r"CREATE TABLE (?:IF NOT EXISTS )?([a-z_][a-z0-9_]*)\s*\((.*?)\n\);",
            src,
            re.S,
        ):
            tables.add(match.group(1))
            if _references_the_tenant(match.group(2)):
                scoped.add(match.group(1))
        for match in re.finditer(r"ALTER TABLE\s+([a-z_][a-z0-9_]*)(.*?);", src, re.S):
            body = match.group(2)
            if re.search(r"ADD COLUMN[^;]*\borganization_id\b", body) and (
                _references_the_tenant(body)
            ):
                scoped.add(match.group(1))
        # A table a later migration drops is not a table. `--` comments are
        # stripped first, because these files describe their drops in prose.
        code = re.sub(r"--[^\n]*", "", src)
        dropped |= set(re.findall(
            r"DROP TABLE\s+(?:IF EXISTS\s+)?([a-z_][a-z0-9_]*)", code, re.I))
    return tables - dropped, scoped - dropped


def test_the_scan_finds_the_migrations_at_all() -> None:
    """The failure that would make every other assertion here vacuous: a glob
    matching nothing gives an empty set, which satisfies every `not new` below."""
    tables, scoped = _scan()
    assert len(tables) > 100, f"only found {len(tables)} tables — the glob is wrong"
    assert scoped <= tables


def test_the_baseline_names_no_table_that_no_longer_exists() -> None:
    """A baseline naming a dropped table overstates the debt, and the count in
    the docstring stops meaning anything."""
    tables, _ = _scan()
    stale = sorted(BASELINE_UNSCOPED - tables)
    assert not stale, f"BASELINE_UNSCOPED names tables that do not exist: {stale}"


def test_a_new_table_must_carry_a_tenant_key() -> None:
    """⚠️ THE rule. Everything else here is bookkeeping.

    A table added from now on is a table added while the system is knowingly
    becoming multi-tenant, and backfilling a tenant key onto live rows costs
    orders of magnitude more than declaring one on an empty table.
    """
    gen = _generator()
    tables, scoped = _scan()
    unscoped = tables - scoped - {t for t in tables if t.startswith(FOREIGN_PREFIX)}
    new = sorted(unscoped - BASELINE_UNSCOPED - set(gen.EXEMPT)
                 - set(gen.HOMONYM_BLOCKED))
    assert not new, (
        f"{new} has no `organization_id` REFERENCING `organization`. "
        f"Metorite is multi-tenant (specs/saas_multitenancy.md): give it "
        f"one, or add it to BASELINE_UNSCOPED with the reason in your PR."
    )


def test_a_table_that_gained_a_tenant_key_leaves_the_baseline() -> None:
    """⚠️ The rule that keeps the debt figure honest.

    Without it the baseline only shrinks when somebody remembers, and the
    number in this file drifts from the truth in the direction that flatters.
    """
    _, scoped = _scan()
    fixed = sorted(scoped & BASELINE_UNSCOPED)
    assert not fixed, (
        f"{fixed} now carries `organization_id` — remove it from "
        f"BASELINE_UNSCOPED and lower the count in this file's docstring."
    )


def test_every_table_lands_in_exactly_one_bucket() -> None:
    """The partition, which is what makes the count above mean anything.

    ⚠️ This is the assertion `test_tenant_coverage.py`'s own docstring promises
    ("every table is either in EXEMPT or will be scoped") and does not make —
    its source-level test checks that exempt entries have *reasons* and that
    discovery found more than 100 tables, neither of which fails when a table
    silently belongs to no bucket at all.
    """
    gen = _generator()
    tables, scoped = _scan()
    buckets = {
        "scoped": scoped,
        "baseline": BASELINE_UNSCOPED,
        "exempt": set(gen.EXEMPT),
        "blocked": set(gen.HOMONYM_BLOCKED),
    }
    known = {t for t in tables if not t.startswith(FOREIGN_PREFIX)}
    homeless = sorted(known - set().union(*buckets.values()))
    assert not homeless, f"{homeless} belongs to no bucket"
    for a, b in (("baseline", "exempt"), ("baseline", "blocked"),
                 ("exempt", "blocked"), ("scoped", "blocked")):
        both = sorted(buckets[a] & buckets[b] & known)
        assert not both, f"{both} is in both {a} and {b} — one table, one bucket"


def test_the_blocked_list_is_derived_not_asserted() -> None:
    """⚠️ The homonym gate, checked in CI without running the generator.

    `discover_homonyms()` reads the migrations; `HOMONYM_BLOCKED` is the human
    sign-off. The generator refuses to emit when they disagree — this asserts
    the same thing at test time, so a fourth homonym table added next month is
    caught by a red build rather than by a failed apply in a window.
    """
    gen = _generator()
    found = gen.discover_homonyms()
    assert set(found) == set(gen.HOMONYM_BLOCKED), (
        f"detected {sorted(found)} but HOMONYM_BLOCKED declares "
        f"{sorted(gen.HOMONYM_BLOCKED)}. A table whose `organization_id` points "
        f"somewhere other than `organization` cannot be scoped by that name."
    )
    for name in found:
        assert gen.HOMONYM_BLOCKED[name].strip(), (
            f"{name} is blocked with no reason given. The reason is the whole "
            f"artefact: it is what tells the next reader this is an unclosed "
            f"hole rather than a decision somebody already made."
        )


def test_an_exemption_cannot_launder_a_homonym() -> None:
    """`EXEMPT` means "cross-tenant by design". `HOMONYM_BLOCKED` means "we
    cannot scope this yet and it is a hole". Filing the second as the first
    would make a real gap read as a resolved decision — and `EXEMPT` is the map
    a reviewer is told to challenge, so it is exactly where it would hide."""
    gen = _generator()
    overlap = sorted(set(gen.EXEMPT) & set(gen.discover_homonyms()))
    assert not overlap, (
        f"{overlap} is exempt AND has a conflicting `organization_id`. Exempt "
        f"says the table needs no isolation; the homonym says it cannot get "
        f"any. Those are different problems and must not share an entry."
    )


def test_the_expected_scoped_set_is_real_not_aspirational() -> None:
    """A name in `EXPECTED_SCOPED` that is not actually scoped would make this
    file claim coverage it does not have."""
    _, scoped = _scan()
    missing = sorted(EXPECTED_SCOPED - scoped)
    assert not missing, f"{missing} is listed as scoped but carries no key"


def test_the_frozen_count_matches_the_baseline() -> None:
    """The docstring quotes 114. A baseline whose stated size and real size
    disagree is a baseline nobody trusts.

    ⚠️ It stayed 114 when migration 189 added `gtd_retirement_arm`, and that is
    the point of the four-bucket partition below: the arm table is cross-tenant
    BY DESIGN, so it belongs in the generator's EXEMPT (where the reason gets a
    security review) and NOT in this list of pre-tenancy debt awaiting a scope.
    Putting it here as well was the first attempt, and
    `test_every_table_lands_in_exactly_one_bucket` rejected it — correctly.
    """
    # 85 since 2026-12-04: `app_versions` left with migration 620 (WS-STU
    # I9b-2). It adds the cascading tenant key where a fresh ladder lacks it,
    # the target of the version key of `studio_org_account_approvals`.
    # 86 since 2026-11-30: `custom_api_definitions` left with migration 563
    # (INT-FIX-1, the per-org key of a custom API).
    # 87 since 2026-11-23: `calendar_day_state`, `calendar_rollover_log` and
    # `task_accounts` left with migration 515 (H-312b, the task routes name
    # the bound org).
    # 90 since 2026-11-22: `copilot_config` and `notes_glossary` left with
    # migration 487 (task 3844, the per-org keys of the notes settings and the
    # glossary).
    # 92 since 2026-11-07: `agent_avatars` left with migration 354 (H-201d,
    # the per-tenant key of an avatar override).
    # 93 since 2026-11-01: `apps` left with migrations 324 (WS-PKG PKG-4) and
    # 323 (WS-STU C1), the target of the composite foreign keys of
    # `package_install` and `studio_objects`.
    # 94 since 2026-10-11: ten `crm_*` tables left with migration 241 (WS-53
    # CRM-T1). The other three were blocked as homonyms, never in this list.
    # 104 since 2026-10-10: `user_settings` left with migration 239 (H-256,
    # one settings row for each organization of a member).
    # 105 since 2026-10-09: `org_settings` left with migration 234 (the logo
    # and the default look, keyed per organization).
    assert len(BASELINE_UNSCOPED) == 85
