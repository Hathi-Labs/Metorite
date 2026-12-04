"""AROH-1i (task 5058), fence 7: no R8 fixture builds a tenant schema around owner parity.

R7: this test fails when a new test file builds the tenant schema with
``apply_ladder`` or applies ``04_policies.sql`` and is covered by neither of the
two seams: the H3 template (``_clone_promoted_database`` or the ``promoted``
fixture, whose template build calls ``owner_parity`` once) or its own call to
``owner_parity``. No database is needed. The fence parses source files (``ast``), so a word in
a comment, a docstring or a string never counts as a build or as cover. An
import alias (``apply_ladder as apply_tenant_ladder``) still counts.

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

import ast
import functools
import re
from pathlib import Path

_HERE = Path(__file__).resolve().parent
_SELF = Path(__file__).name

_H3 = "tests.unit.test_h3_rls_promotion_rehearsal"
_LADDER = "tests.unit._tenant_ladder"
#: The names whose use builds the tenant schema, when they come from _tenant_ladder.
_BUILD_NAMES = frozenset({"apply_ladder", "ladder", "INIT_SCHEMA"})


@functools.cache
def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8-sig")  # a BOM is not code


@functools.cache
def _parse(path: Path) -> ast.AST:
    """Each file is parsed once per run: three tests read the same tree."""
    return ast.parse(_read(path), filename=str(path))


def _imports(tree: ast.AST, module: str) -> dict[str, str]:
    """{imported name: local name} for ``from module import a, b as c`` in *tree*."""
    out: dict[str, str] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module == module:
            out.update((a.name, a.asname or a.name) for a in node.names)
    return out


def _calls(tree: ast.AST) -> set[str]:
    """The plain or attribute names that *tree* calls (``f(...)`` or ``m.f(...)``)."""
    out: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            f = node.func
            if isinstance(f, ast.Name):
                out.add(f.id)
            elif isinstance(f, ast.Attribute):
                out.add(f.attr)
    return out


def _names(tree: ast.AST) -> set[str]:
    return {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}


def _builds_tenant_schema(text: str, tree: ast.AST) -> bool:
    """Code, not prose: a name from _tenant_ladder that builds the schema is used,
    or the code holds the path of ``04_policies.sql``. Comments and docstrings
    are not code, so they never count."""
    used = _names(tree) | _calls(tree)
    built = [n for n, local in _imports(tree, _LADDER).items()
             if n in _BUILD_NAMES and local in used]
    policies = any(
        isinstance(n, ast.Constant) and isinstance(n.value, str)
        and "04_policies" in n.value and n not in _docstrings(tree)
        for n in ast.walk(tree))
    return bool(built) or policies


def _docstrings(tree: ast.AST) -> set[ast.AST]:
    out: set[ast.AST] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            body = getattr(node, "body", [])
            if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant):
                out.add(body[0].value)
    return out


def _covered(tree: ast.AST) -> bool:
    """Covered by the template (the ``promoted`` fixture or a call to
    ``_clone_promoted_database``, both imported from the H3 module), or by a
    call to ``owner_parity``. A word in a comment or a string covers nothing."""
    from_h3 = _imports(tree, _H3)
    calls = _calls(tree)
    if "promoted" in from_h3:
        return True
    if from_h3.get("_clone_promoted_database", "") in calls:
        return True
    return "owner_parity" in calls


def _scan() -> tuple[set[str], set[str]]:
    """(the files that build a tenant schema, the ones of those that are not covered)."""
    builders: set[str] = set()
    uncovered: set[str] = set()
    for path in sorted(_HERE.glob("*.py")):
        if path.name in ("_tenant_ladder.py", _SELF, "test_r8_owner_parity.py"):
            continue
        text = _read(path)
        tree = _parse(path)
        if not _builds_tenant_schema(text, tree):
            continue
        builders.add(path.name)
        if not _covered(tree):
            uncovered.add(path.name)
    return builders, uncovered


#: Frozen. May only shrink.
_FROZEN = frozenset({
    "test_agent_box_token_routes.py",
    "test_agent_box_token_store.py",
    "test_agent_connection_tokens.py",
    "test_app_user_upserts.py",
    "test_auth_sql_asyncpg.py",
    "test_background_ai_member.py",
    "test_billing_purchase_capability.py",
    "test_console_bootstrap.py",
    "test_credential_tenant_threading.py",
    "test_crm_upsert_from_source.py",
    "test_deployment_resolve_cache.py",
    "test_dev_up.py",
    "test_dev_up_prod_r8.py",
    "test_email_auto_draft_defaults.py",
    "test_email_from_nul_r8.py",
    "test_email_otp_token.py",
    "test_email_upsert_guard.py",
    "test_every_app_by_default.py",
    "test_gtd_backfill.py",
    "test_gtd_rename_upgrade.py",
    "test_h6_identity_shadow.py",
    "test_integrations_env_hardening.py",
    "test_invited_member_promotion.py",
    "test_mcp_edge_attachment_r8.py",
    "test_mcp_edge_reserve_r8.py",
    "test_mcp_upload_image_budget_r8.py",
    "test_mcp_upload_image_tenant_r8.py",
    "test_memory_tenant_guard.py",
    "test_operator_door.py",
    "test_org_provisioning.py",
    "test_org_provisioning_rls.py",
    "test_org_provisioning_tenancy.py",
    "test_org_purge_tenant.py",
    "test_owner_bootstrap.py",
    "test_people_email_per_tenant.py",
    "test_people_from_membership.py",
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
    "test_projects_delta.py",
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
    "test_signup_provision_route.py",
    "test_signup_reconciler.py",
    "test_studio_autonumber.py",
    "test_task_fields_at_backfill_r8.py",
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


#: Files that read pg_policies or pg_policy but cannot count the harness
#: policy: the query names its policy, reads a table with no RLS, filters on a
#: qual the harness policy lacks, or drops parity first. Checked by hand in 2b.
_POLICY_READERS_EXEMPT = frozenset({
    "test_definer_lookups.py",
    "test_definer_lookups_r8.py",
    "test_dev_up_prod_r8.py",
    "test_h3_rls_promotion_rehearsal.py",
    "test_tenant_policy_empty_setting_r8.py",
})
_POLICY_CATALOG = re.compile(r"\bpg_polic(?:y|ies)\b")
_LEAVES_OUT = ("r8_owner_parity", "product_policies", "HARNESS_POLICY")


def test_each_policy_reader_leaves_out_the_harness_policy() -> None:
    """A test that reads the policy catalog leaves out the harness policy, by the
    literal name, by product_policies() or by HARNESS_POLICY. CI cannot see a
    miss (a superuser login makes no harness policy), so this fence does."""
    readers: set[str] = set()
    missing: list[str] = []
    for path in sorted(_HERE.glob("*.py")):
        if path.name in ("_tenant_ladder.py", _SELF, "test_r8_owner_parity.py"):
            continue
        tree = _parse(path)
        docs = _docstrings(tree)
        sql = [n.value for n in ast.walk(tree)
               if isinstance(n, ast.Constant) and isinstance(n.value, str)
               and n not in docs and _POLICY_CATALOG.search(n.value)]
        if not sql:
            continue
        readers.add(path.name)
        if path.name not in _POLICY_READERS_EXEMPT and not any(
                k in _read(path) for k in _LEAVES_OUT):
            missing.append(path.name)
    assert readers, "the scan found no policy reader: the fence reads nothing"
    assert missing == [], f"these files count the harness policy: {missing}"
    assert sorted(_POLICY_READERS_EXEMPT - readers) == [], "a stale exempt entry"


def test_the_literal_in_the_sweep_is_the_harness_policy() -> None:
    """The R5 sweep writes the literal ``'r8_owner_parity'``: it must stay the name."""
    from tests.unit._tenant_ladder import HARNESS_POLICY
    assert HARNESS_POLICY == "r8_owner_parity"
