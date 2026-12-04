"""AROH-1i (task 5058), fence 7: no R8 fixture builds a tenant schema around owner parity.

R7: this test fails when a new test file builds the tenant schema with
``apply_ladder`` or applies ``04_policies.sql`` and is covered by neither of the
two seams: the H3 template (``_clone_promoted_database`` or the ``promoted``
fixture, whose template build calls ``owner_parity`` once) or its own call to
``owner_parity``. No database is needed. The fence reads source files only.

``_FROZEN`` lists the files that are not covered today. They build the ladder
in the shared ladder database or in a database of their own, and on a login that
RLS binds (Cloud SQL) they are a separate class of failure (slice 2c of task
5058). The list may only SHRINK: a covered file left on it fails the "stale"
test, so the author removes it in the same change. A new uncovered file fails
the "uncovered" test. Do not add a name to make this pass. Call
``owner_parity`` (after ``mark_scratch`` on a dedicated database), or use the
template.
"""
from __future__ import annotations

import re
from pathlib import Path

_HERE = Path(__file__).resolve().parent
_SELF = Path(__file__).name

_TEMPLATE = re.compile(
    r"_clone_promoted_database|test_h3_rls_promotion_rehearsal import|\bpromoted\b")
_BUILDS = re.compile(r"\bapply_ladder\b")


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _builds_tenant_schema(text: str) -> bool:
    return "04_policies" in text or (
        _BUILDS.search(text) is not None and "_tenant_ladder" in text)


def _covered(text: str) -> bool:
    return _TEMPLATE.search(text) is not None or "owner_parity(" in text


def _scan() -> tuple[set[str], set[str]]:
    """(the files that build a tenant schema, the ones of those that are not covered)."""
    builders: set[str] = set()
    uncovered: set[str] = set()
    for path in sorted(_HERE.glob("*.py")):
        if path.name in ("_tenant_ladder.py", _SELF, "test_r8_owner_parity.py"):
            continue
        text = _read(path)
        if not _builds_tenant_schema(text):
            continue
        builders.add(path.name)
        if not _covered(text):
            uncovered.add(path.name)
    return builders, uncovered


#: Frozen. May only shrink.
_FROZEN = frozenset({
    "test_agent_guidance.py",
    "test_app_user_upserts.py",
    "test_auth_sql_asyncpg.py",
    "test_background_ai_member.py",
    "test_billing_purchase_capability.py",
    "test_console_bootstrap.py",
    "test_credential_tenant_threading.py",
    "test_crm_upsert_from_source.py",
    "test_dev_up.py",
    "test_email_from_nul_r8.py",
    "test_email_otp_token.py",
    "test_email_upsert_guard.py",
    "test_every_app_by_default.py",
    "test_gtd_backfill.py",
    "test_gtd_rename_upgrade.py",
    "test_integrations_env_hardening.py",
    "test_memory_tenant_guard.py",
    "test_operator_door.py",
    "test_org_provisioning.py",
    "test_org_provisioning_rls.py",
    "test_org_provisioning_tenancy.py",
    "test_org_purge_tenant.py",
    "test_owner_bootstrap.py",
    "test_people_email_per_tenant.py",
    "test_people_status_follows_member.py",
    "test_people_tenant_fences.py",
    "test_project_watchers.py",
    "test_projects_analytics_capacity.py",
    "test_projects_analytics_conflicts.py",
    "test_projects_analytics_dataset.py",
    "test_projects_analytics_finished.py",
    "test_projects_analytics_load.py",
    "test_projects_analytics_outlook.py",
    "test_projects_analytics_rebalance.py",
    "test_projects_analytics_scope.py",
    "test_projects_analytics_throughput.py",
    "test_projects_archived_filters_r8.py",
    "test_projects_board_order.py",
    "test_projects_calendar_subtree.py",
    "test_projects_candidates.py",
    "test_projects_create_custom_values.py",
    "test_projects_create_tasks.py",
    "test_projects_create_vocab.py",
    "test_projects_done_guard.py",
    "test_projects_move_sql_asyncpg.py",
    "test_projects_node_summary.py",
    "test_projects_plan_preview.py",
    "test_projects_report_builder.py",
    "test_projects_report_recipients.py",
    "test_projects_report_schedule.py",
    "test_projects_report_scope_r5.py",
    "test_projects_report_sections_r3.py",
    "test_projects_report_sections_r3b.py",
    "test_projects_report_sections_r3c.py",
    "test_projects_report_sections_r3d.py",
    "test_projects_report_templates.py",
    "test_projects_report_visuals.py",
    "test_projects_reportable_reports.py",
    "test_projects_reports.py",
    "test_projects_search_r8.py",
    "test_projects_space_holds_no_tasks_r8.py",
    "test_projects_sql_asyncpg.py",
    "test_projects_status_order_r8.py",
    "test_projects_status_sets.py",
    "test_projects_task_fields.py",
    "test_projects_tree_progress.py",
    "test_provider_key_r8.py",
    "test_r8_files_build_their_schema.py",
    "test_signup_provision_route.py",
    "test_signup_reconciler.py",
    "test_tenant_coverage.py",
    "test_tenant_ladder_ledger_r8.py",
    "test_tenant_policy_nullif.py",
})


def test_each_file_that_builds_the_tenant_schema_is_covered_or_frozen() -> None:
    builders, uncovered = _scan()
    assert builders, "the scan found no file: the fence reads nothing"
    new = sorted(uncovered - _FROZEN)
    assert new == [], (
        "these files build the tenant schema with no owner parity: use the H3 "
        f"template, or call owner_parity (after mark_scratch): {new}")


def test_the_frozen_list_has_no_stale_entry() -> None:
    _, uncovered = _scan()
    stale = sorted(_FROZEN - uncovered)
    assert stale == [], f"remove these from _FROZEN, they are covered or gone: {stale}"


def test_the_template_build_calls_owner_parity() -> None:
    """The template path covers a file only while ``_build_template`` calls the seam."""
    text = _read(_HERE / "test_h3_rls_promotion_rehearsal.py")
    build = text.split("def _build_template", 1)[1].split("\n@pytest.fixture", 1)[0]
    assert "owner_parity(" in build
