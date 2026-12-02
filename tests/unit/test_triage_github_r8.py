"""R8: the triage verdict of a GitHub item, on a real Postgres (WS-SF SF-7b, task 4585).

Spec: ``project-docs/specs/software_factory.md`` §3.3c.
Code: ``gateway/align/triage.py`` and ``github_issues.payer_admins``.

The item comes in through the real ``/projects/intake`` route. The seed then
makes it a GitHub item as the webhook leaves it: ``created_by`` is
``system:github``, and a ``pm_github_issues`` row of an opted-in repo holds
it. The job runs in the real worker, as the NOBYPASSRLS app role. The facts:

1. One GitHub item gets one verdict row, paid by the admin who turned the
   repo on. The linked project is the suggested place when the model picks
   none and the admin can see it.
2. A departed admin: no model call and no row.
3. A repo that is off: no model call and no row.
4. A wrong installation (the kill switch): no model call and no row.
5. Two orgs: an admin of one org never pays for an item of the other.

Run (a PRIVATE ladder database)::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_triage_github_r8.py -v -rs

**The mutations (R7).** Each line below makes a named test go red.

* M1. ``triage.run_job``: pay a GitHub item with its ``created_by``.
  ``test_r8_one_github_item_gets_one_verdict_paid_by_the_admin`` goes red.
* M2. ``triage.active_admin``: drop the ``departed`` check.
  ``test_r8_a_departed_admin_spends_nothing`` and
  ``test_r8_an_admin_of_another_org_never_pays`` go red.
* M3. ``triage.github_admins``: drop the installation.
  ``test_r8_a_wrong_installation_spends_nothing`` goes red.
"""

# ruff: noqa: F811 - the fixtures come in by import and are used as arguments
from __future__ import annotations

import random
import uuid
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.projects", reason="gateway not installed")

from tests.unit._github_r8 import configure_app, make_private_key, seed_github_row
from tests.unit.test_alignment_findings_r8 import (  # noqa: F401
    _DB_GATE,
    DOMAIN,
    _capture,
    _drain,
    _exec,
    _member_of,
    _q,
    _rows,
    app_engine,
    promoted,
    w,
    world,
)

pytestmark = _DB_GATE

ADMIN = f"gh-admin@{DOMAIN}"
INSTALLATION = 9_001


@pytest.fixture
def gh(w: Any, monkeypatch: Any, tmp_path: Any) -> Any:
    """The App on for each org, one live installation in each org, and no
    repo, issue or connection left after the test."""
    p = w.p
    _member_of(p, ADMIN, p.org_a)
    _exec(p, "UPDATE app_user SET status = 'active' WHERE email = :e", e=ADMIN)
    configure_app(monkeypatch, make_private_key(tmp_path))

    def wipe() -> None:
        _exec(p, "DELETE FROM pm_github_repos")
        _exec(p, "DELETE FROM integration_connections WHERE provider = 'github'")

    wipe()
    for org in (p.org_a, p.org_b):
        seed_github_row(p, org, INSTALLATION + (0 if org == p.org_a else 1))
    yield w
    wipe()


def _github_item(w: Any, user: Any, proj: dict, *, org: str, admin: str | None,
                 installation: int, enabled: bool = True) -> str:
    """Capture one item, then make it the task of one GitHub issue, as
    ``github_issues._create`` leaves it: ``created_by`` is ``system:github``,
    and the ``pm_intake`` row has the source ``github`` and the reference
    ``<full name>#<number>``. The job takes the default place only for the
    source ``github`` (``triage.run_job``), as the issue pipeline writes it."""
    item = _capture(w, user, proj, f"Issue {uuid.uuid4().hex}")
    repo = random.randint(1, 2**40)
    full_name = f"acme/app-{repo}"
    _exec(w.p, "UPDATE pm_tasks SET created_by = 'system:github' "
               "WHERE id = CAST(:t AS uuid)", t=item)
    _exec(w.p, "UPDATE pm_intake SET source = 'github', source_ref = :ref "
               "WHERE task_id = CAST(:t AS uuid)", ref=f"{full_name}#7", t=item)
    _exec(w.p, "INSERT INTO pm_github_repos (organization_id, repo_id, installation_id, "
               "full_name, issues_enabled, enabled_at, enabled_by, linked_project_id) "
               "VALUES (CAST(:o AS uuid), :r, :i, :name, :on, now(), :admin, "
               "CAST(:proj AS uuid))",
          o=org, r=repo, i=installation, name=full_name, on=enabled, admin=admin,
          proj=proj["id"])
    _exec(w.p, "INSERT INTO pm_github_issues (organization_id, repo_id, issue_number, "
               "task_id, issue_updated_at, state, seen_hash, written_hash) VALUES "
               "(CAST(:o AS uuid), :r, 7, CAST(:t AS uuid), now(), 'open', 'h', 'h')",
          o=org, r=repo, t=item)
    return item


def _suggested(p: Any, item: str) -> list[Any]:
    return _q(p, "SELECT organization_id::text, suggested_project_id::text "
                 "FROM pm_alignment_findings WHERE subject_id = CAST(:t AS uuid)", t=item)


def test_r8_one_github_item_gets_one_verdict_paid_by_the_admin(gh: Any) -> None:
    p = gh.p
    gh.script.pick = "new"
    item = _github_item(gh, gh.a, gh.team_a, org=p.org_a, admin=ADMIN,
                        installation=INSTALLATION)
    _drain(p, p.org_a)
    assert gh.script.calls == 1
    assert _suggested(p, item) == [(p.org_a, gh.team_a["id"])]
    assert len(_rows(p, item)) == 1


def test_r8_a_departed_admin_spends_nothing(gh: Any) -> None:
    p = gh.p
    item = _github_item(gh, gh.a, gh.team_a, org=p.org_a, admin=ADMIN,
                        installation=INSTALLATION)
    _exec(p, "UPDATE app_user SET status = 'suspended' WHERE email = :e", e=ADMIN)
    _drain(p, p.org_a)
    assert gh.script.calls == 0 and _rows(p, item) == []


def test_r8_a_null_admin_spends_nothing(gh: Any) -> None:
    p = gh.p
    item = _github_item(gh, gh.a, gh.team_a, org=p.org_a, admin=None,
                        installation=INSTALLATION)
    _drain(p, p.org_a)
    assert gh.script.calls == 0 and _rows(p, item) == []


def test_r8_a_repo_that_is_off_spends_nothing(gh: Any) -> None:
    p = gh.p
    item = _github_item(gh, gh.a, gh.team_a, org=p.org_a, admin=ADMIN,
                        installation=INSTALLATION, enabled=False)
    _drain(p, p.org_a)
    assert gh.script.calls == 0 and _rows(p, item) == []


def test_r8_a_wrong_installation_spends_nothing(gh: Any) -> None:
    p = gh.p
    item = _github_item(gh, gh.a, gh.team_a, org=p.org_a, admin=ADMIN,
                        installation=INSTALLATION + 50)
    _drain(p, p.org_a)
    assert gh.script.calls == 0 and _rows(p, item) == []


def test_r8_an_admin_of_another_org_never_pays(gh: Any) -> None:
    """The repo of org B names an admin of org A. That admin is no member of
    B, so B's item gets no verdict. A's item gets its row in A only."""
    p = gh.p
    gh.script.pick = "new"
    in_b = _github_item(gh, gh.b, gh.team_b, org=p.org_b, admin=ADMIN,
                        installation=INSTALLATION + 1)
    in_a = _github_item(gh, gh.a, gh.team_a, org=p.org_a, admin=ADMIN,
                        installation=INSTALLATION)
    _drain(p, p.org_b)
    assert gh.script.calls == 0 and _rows(p, in_b) == []
    _drain(p, p.org_a)
    assert gh.script.calls == 1
    assert [r.organization_id for r in _rows(p, in_a)] == [p.org_a]
    assert _rows(p, in_b) == []
