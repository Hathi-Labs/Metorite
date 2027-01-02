"""MT-1j-v0 and v1 (tasks 2899 and 7443): two organizations read every simple GET
route, and the GET routes that take an id. Neither sees a marker of the other.

Spec: ``project-docs/specs/saas_multitenancy.md`` §11, MT-1j-v0 and MT-1j-v1.

The other two-organization suites call one handler or one SQL text. This one
sends real requests through ``gateway.main.app``: the internal token, the member
header, the access lookup, the tenant middleware and the route. It takes its
routes from the live route table, so a new route enters by itself.

* The database is a phase-4 promoted catalog of its own, read as a role that
  cannot bypass RLS. ``generated/04`` runs after the ladder there, so this suite
  proves nothing about the catalog of production.
* Each organization gets a marker in each table of ``_seed``, ``_seed_crm``,
  ``_seed_studio`` and ``_seed_work``, and a colleague of the member that signs in. The rows of
  ``email_accounts``, ``user_settings``, ``pm_task_assignees``, ``crm_deals``, of each
  Studio table of ``_seed_studio`` and of each Notes and Knowledge table of ``_seed_work``,
  but for ``kb_gaps``, exist twice. The second row names the member of the OTHER organization,
  so only the tenant wall can hide it.
* The CRM flags are on for the test, but for the mirror and the cutover. Each
  ``studio_*_orgs`` and ``workflow_*_orgs`` flag is on too, and so are Knowledge, its gaps
  and its graph review. ``/studio/tool-gaps`` and the Knowledge sources stay off.
* A Python socket and a psycopg connection reach the scratch database only. The
  files of the agents go to a temporary folder.

One verdict for each route, the worst of the two organizations:

=============  ==============================================================
LEAK           a marker of the other organization is in the answer
ERROR          a 5xx, a time-out or an exception
REFUSED        a 3xx or a 4xx
NO EVIDENCE    a 200 without a seeded marker of its own organization
ISOLATED       a 200 with its own marker, and none of the other
EXCLUDED       not called, for the reason in ``EXCLUDED``
NOT CALLED     needs a required input, or an id that ``IDS`` does not hold
=============  ==============================================================

A route with an id gets three requests in each direction: the own id, an id of
the other organization, and an id that exists nowhere. The last two answers must
be the same after the sent id is taken out. A later parameter of the path takes its
value from ``LATER``. A difference is a LEAK, because it
tells a member that the id exists. A marker of the other organization in any of the
three answers is a LEAK too. A request with no answer is an ERROR. ISOLATED also needs a 200 for the own id that
differs from the answer for the unknown id.

**Only ISOLATED is a proof**, and a narrow one: no seeded marker of the other
organization is in the default answer. The sweep cannot see

* a wrong count or total, or a value that is cut, hashed or changed,
* a foreign row of a table that has no marker here,
* a leak behind an optional query value, or one that only a member who is not
  the owner meets,
* the address of the owner of the other organization. The trap rows name it.

An empty answer proves nothing, so it never counts as a pass. LEAK fails for each
route, and so does a route that the time limit cut. The other verdicts fail only for
the routes of ``MUST_PROVE`` and ``MUST_PROVE_BY_ID``. The report shows them all. A route behind a flag that is off
reads REFUSED. The sweep cannot read a marker inside a zip or an xlsx file.
Run it with ``-s``::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_cross_org_route_smoke_r8.py -v -rs -s

The gate is ``TENANT_LADDER_DATABASE_URL``. A skip is not a pass.
"""
from __future__ import annotations

import asyncio
import errno
import hashlib
import json
import os
import re
import socket
import time
import uuid
from collections import Counter
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace
from typing import Any, NamedTuple
from urllib.parse import quote

import httpx
import pytest

pytest.importorskip("sqlalchemy")

from acb_auth import access as access_module
from acb_auth.access import invalidate as invalidate_access
from acb_common import get_settings
from acb_common.studio_manifest import manifest_hash
from acb_graph import db as graph_db
from gateway.studio.skills_store import content_hash
from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import Engine, make_url
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import NullPool

from tests.unit._routes import served_routes
from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit._warm_gateway import warm
from tests.unit.r8_roles import alter_role
from tests.unit.test_agent_connections_r8 import _drop_database
from tests.unit.test_h3_rls_promotion_rehearsal import _clone_promoted_database

_SNAPSHOT = os.environ.get("_ACB_TENANT_LADDER_URL_AT_LAUNCH")
_URL = (_SNAPSHOT if _SNAPSHOT is not None
        else os.environ.get("TENANT_LADDER_DATABASE_URL", "")).strip()

_DB_GATE = pytest.mark.skipif(
    not _URL,
    reason="TENANT_LADDER_DATABASE_URL unset: R8 needs a real Postgres with "
           "pgvector. A skip here is not a pass.")

INTERNAL = "cross-org-smoke-internal-token"
_APP_ROLE = "acb_app_xorgsmoke"
_APP_PW = "xorgsmoke_scratch_pw"
#: Seconds for one request. A route that needs more is an ERROR in the report. A
#: sync route runs in a thread, and a time-out waits for the thread to end.
_REQUEST_S = 30.0
#: Seconds for the sweep. A route after it has no answer, and that fails a test. It
#: stays under the 600 s of pytest, so a slow box still gets the report.
_SWEEP_S = 400.0
_NO_TIME = "no time left"
_GAP = Path(__file__).with_name("tenancy_ladder_gap.json")

#: These routes must show their own marker to both organizations.
MUST_PROVE = ("/observability/runs", "/observability/avatars",
              "/email/accounts", "/tasks/settings", "/projects/tasks",
              "/projects/assigned-to-me",
              "/crm/leads", "/crm/contacts", "/crm/organizations", "/crm/deals",
              "/crm/pipeline", "/crm/forms", "/crm/tags", "/crm/home",
              "/crm/export/leads.csv", "/crm/export/contacts.csv",
              "/crm/export/organizations.csv", "/crm/export/deals.csv",
              "/studio/packages", "/studio/actions", "/studio/approvals", "/studio/skills",
              "/workflows", "/workflows/catalog", "/workflows/modules",
              "/workflows/settings/http-hosts", "/notes/meetings", "/notes/glossary",
              "/notes/live/sessions", "/knowledge/entities", "/knowledge/favorites",
              "/knowledge/gaps", "/knowledge/pages", "/knowledge/proposals",
              "/knowledge/recent", "/knowledge/spaces")

#: The ids that each organization has. The first part of the route path names the
#: resource, because ``run_id`` and ``name`` mean another thing in another family.
IDS = (
    ("/projects/nodes/{project_id}", "project_id", "project"),
    ("/projects/{project_id}/agent-summary", "project_id", "project"),
    ("/project-rules/projects/{project_id}", "project_id", "project"),
    ("/projects/tasks/{task_id}", "task_id", "task"),
    ("/projects/my/tasks/{task_id}", "task_id", "task"),
    ("/agent-guidance/tasks/{task_id}", "task_id", "task"),
    ("/apps/{slug}", "slug", "app"),
    ("/debug/runs/{run_id}", "run_id", "run"),
    ("/agent/run/{run_id}/status", "run_id", "run"),
    ("/agent/{name}/skills", "name", "agent"),
    ("/people/{person_id}", "person_id", "person"),
    ("/admin/members/{email}", "email", "member"),
    ("/email/accounts/{account_id}", "account_id", "mailbox"),
    ("/crm/leads/{record_id}", "record_id", "lead"),
    ("/crm/contacts/{record_id}", "record_id", "contact"),
    ("/crm/organizations/{record_id}", "record_id", "company"),
    ("/crm/deals/{record_id}", "record_id", "deal"),
    ("/crm/deals/{deal_id}", "deal_id", "deal"),
    ("/crm/activities/{activity_id}", "activity_id", "activity"),
    ("/crm/forms/{form_id}", "form_id", "form"),
    ("/crm/quotes/{quote_id}", "quote_id", "quote"),
    ("/studio/packages/{package_id}", "package_id", "package"),
    ("/studio/approvals/{package_id}", "package_id", "package"),
    ("/studio/skills/{skill_id}", "skill_id", "skill"),
    ("/workflows/{workflow_id}", "workflow_id", "workflow"),
    ("/workflows/runs/{run_id}", "run_id", "workflow run"),
    ("/workflows/modules/{module_id}", "module_id", "module"),
    ("/notes/meetings/{meeting_id}", "meeting_id", "meeting"),
    ("/knowledge/pages/{page_id}", "page_id", "page"),
    ("/knowledge/entities/{entity_id}", "entity_id", "entity"),
)
#: The later parameters of a path. Each names a part of the row of the first id. A
#: value is the same for every organization, and ``backup`` is a row of its own.
LATER = {"version": "1", "seq": "1", "name": "cover", "backup_id": "backup"}
#: The rows of the CRM that have an id of their own.
CRM_ROWS = ("lead", "contact", "company", "deal", "activity", "form", "quote")
#: The rows of Workflows, Notes and Knowledge that have an id of their own.
WORK_ROWS = ("workflow", "workflow run", "module", "meeting", "page", "entity")

#: These routes with an id must read ISOLATED in both directions.
MUST_PROVE_BY_ID = (
    "/projects/nodes/{project_id}", "/projects/tasks/{task_id}",
    "/projects/my/tasks/{task_id}", "/apps/{slug}", "/debug/runs/{run_id}",
    "/agent/run/{run_id}/status", "/agent/{name}/skills", "/people/{person_id}",
    "/admin/members/{email}/access", "/email/accounts/{account_id}/hard-resync",
    # A legal id, and then a list from a wider query.
    "/projects/nodes/{project_id}/members", "/projects/nodes/{project_id}/grants",
    "/projects/nodes/{project_id}/audience", "/projects/tasks/{task_id}/candidates",
    "/people/{person_id}/work",
    "/crm/leads/{record_id}", "/crm/contacts/{record_id}",
    "/crm/organizations/{record_id}", "/crm/deals/{record_id}",
    "/crm/deals/{record_id}/timeline", "/crm/deals/{deal_id}/contacts",
    "/crm/deals/{deal_id}/quotes", "/crm/activities/{activity_id}",
    "/crm/forms/{form_id}", "/crm/forms/{form_id}/submissions", "/crm/quotes/{quote_id}",
    "/studio/approvals/{package_id}/versions/{version}", "/studio/packages/{package_id}",
    "/studio/packages/{package_id}/assets", "/studio/packages/{package_id}/assets/{name}",
    "/studio/packages/{package_id}/audience", "/studio/packages/{package_id}/backups",
    "/studio/packages/{package_id}/backups/{backup_id}",
    "/studio/packages/{package_id}/delete-preview", "/studio/packages/{package_id}/files",
    "/studio/packages/{package_id}/logo", "/studio/packages/{package_id}/revisions",
    "/studio/packages/{package_id}/revisions/{seq}", "/studio/packages/{package_id}/screen",
    "/studio/packages/{package_id}/tree", "/studio/packages/{package_id}/versions",
    "/studio/packages/{package_id}/versions/{version}", "/studio/skills/{skill_id}",
    "/studio/skills/{skill_id}/versions", "/studio/skills/{skill_id}/versions/{version}",
    "/workflows/{workflow_id}", "/workflows/{workflow_id}/runs",
    "/workflows/modules/{module_id}", "/workflows/runs/{run_id}",
    "/workflows/runs/{run_id}/steps", "/workflows/runs/{run_id}/stream",
    "/notes/meetings/{meeting_id}", "/notes/meetings/{meeting_id}/actions",
    "/notes/meetings/{meeting_id}/agenda", "/notes/meetings/{meeting_id}/agenda/progress",
    "/notes/meetings/{meeting_id}/bot", "/notes/meetings/{meeting_id}/bot/diagnostics",
    "/notes/meetings/{meeting_id}/context", "/notes/meetings/{meeting_id}/copilot/events",
    "/notes/meetings/{meeting_id}/events", "/notes/meetings/{meeting_id}/live/roster",
    "/notes/meetings/{meeting_id}/live/session", "/notes/meetings/{meeting_id}/note",
    "/knowledge/entities/{entity_id}", "/knowledge/pages/{page_id}",
    "/knowledge/pages/{page_id}/backlinks", "/knowledge/pages/{page_id}/versions/{version}")

#: Routes with an id whose own answer must also hold a row that a later query reads. The
#: id alone gives a proof of the first query only. ``past`` is the title of the second
#: meeting of the member, which only the read of the earlier meetings can show. The value
#: names a marker of ``Org``, or a row whose id shows.
MUST_SHOW = {
    "/workflows/runs/{run_id}/steps": "work", "/workflows/runs/{run_id}/stream": "work",
    "/workflows/{workflow_id}/runs": "workflow run",
    "/notes/meetings/{meeting_id}/actions": "work",
    "/notes/meetings/{meeting_id}/agenda": "work",
    "/notes/meetings/{meeting_id}/agenda/progress": "work",
    "/notes/meetings/{meeting_id}/bot": "work",
    "/notes/meetings/{meeting_id}/bot/diagnostics": "work",
    "/notes/meetings/{meeting_id}/context": "past",
    "/notes/meetings/{meeting_id}/copilot/events": "work",
    "/notes/meetings/{meeting_id}/live/session": "work",
    "/notes/meetings/{meeting_id}/note": "work",
    "/knowledge/pages/{page_id}/backlinks": "linking",
    "/knowledge/pages/{page_id}/versions/{version}": "work"}

#: Routes that the sweep does not call, and why. A stale entry fails.
EXCLUDED = {
    "/observability/activity/stream": "a stream with no end",
    "/crm/oauth/zoho/callback": "the return leg of an outside sign-in",
    "/integrations/api/zoho/callback": "the return leg of an outside sign-in",
    "/integrations/github/app/callback": "the return leg of an outside sign-in",
    "/integrations/mcp/oauth/callback": "the return leg of an outside sign-in",
    "/knowledge/sources/google_drive/callback": "the return leg of an outside sign-in",
    "/notes/meetings/{meeting_id}/copilot/stream": "a stream with no end",
    "/notes/meetings/{meeting_id}/live": "a stream with no end",
    "/settings/llm/health": "calls the model providers",
    "/projects/tasks/{task_id}/refs": "can read GitHub and write the result",
    "/apps/{slug}/files": "can write the folder of the app",
    "/apps/{slug}/checkpoints": "can write the folder of the app, and runs git",
    "/email/accounts/{account_id}/folders": "calls the mail provider",
    "/email/accounts/{account_id}/labels": "calls the mail provider",
    "/email/accounts/{account_id}/import/estimate": "calls the mail provider",
}

LEAK, ERROR, REFUSED = "LEAK", "ERROR", "REFUSED"
NO_EVIDENCE, ISOLATED = "NO EVIDENCE", "ISOLATED"
#: The worst first.
_ORDER = (LEAK, ERROR, REFUSED, NO_EVIDENCE, ISOLATED)


class Answer(NamedTuple):
    """One answer of one route. ``status`` 0 is an exception or a time-out."""

    status: int
    raw: str
    note: str = ""


def verdict(answer: Answer, own: list[str], foreign: list[str]) -> str:
    """What one answer proves. A leak counts at any status."""
    if any(m in answer.raw for m in foreign):
        return LEAK
    if answer.status == 0 or answer.status >= 500:
        return ERROR
    if answer.status != 200:
        return REFUSED
    return ISOLATED if any(m in answer.raw for m in own) else NO_EVIDENCE


def _without(answer: Answer, sent: str) -> tuple[int, str]:
    """The status and the text, with the id that the member sent taken out."""
    raw = answer.raw
    for form in {sent, sent.lower(), quote(sent, safe=""), quote(sent, safe="").lower()}:
        raw = raw.replace(form, "<id>")
    return answer.status, raw


class ById(NamedTuple):
    """The three answers for one route with an id, and the ids that were sent."""

    own: Answer
    foreign: Answer
    unknown: Answer
    own_id: str
    foreign_id: str
    unknown_id: str


def verdict_by_id(got: ById, foreign: list[str]) -> str:
    """The member may not learn that the foreign id exists, so the answer for it
    must be the answer for an unknown id."""
    theirs = _without(got.foreign, got.foreign_id)
    nowhere = _without(got.unknown, got.unknown_id)
    # The own answer is the one with content: a wider query below a legal id shows here.
    if any(m in text for m in foreign for text in (theirs[1], nowhere[1], got.own.raw)):
        return LEAK
    if 0 in (got.own.status, got.foreign.status, got.unknown.status):
        return ERROR
    if theirs != nowhere:
        return LEAK
    if max(got.own.status, got.foreign.status) >= 500:
        return ERROR
    if got.own.status != 200:
        return REFUSED
    return ISOLATED if _without(got.own, got.own_id) != nowhere else NO_EVIDENCE


def _rows(raw_body: str) -> str:
    """The number of rows, when the body is a list or holds lists."""
    try:
        body = json.loads(raw_body)
    except ValueError:
        return "-"
    if isinstance(body, dict):
        lists = [v for v in body.values() if isinstance(v, list)]
        return str(sum(map(len, lists))) if lists else "-"
    return str(len(body)) if isinstance(body, list) else "-"


# ---------------------------------------------------------------------------
# The two organizations.
# ---------------------------------------------------------------------------

class Org:
    """One organization, its owner, and the strings that belong to it only."""

    def __init__(self, letter: str) -> None:
        tag = uuid.uuid4().hex[:12]
        self.slug = f"xorg-{letter}-{tag}"
        self.email = f"owner-{tag}@xorg-{letter}.test"
        self.colleague = f"colleague-{tag}@xorg-{letter}.test"
        self.project = f"xorg-project-{tag}"
        self.task = f"xorg-task-{tag}"
        self.id = ""
        self.run = f"xorg-run-{tag}"
        self.agent = f"xorg-agent-{tag}"
        self.app = f"xorg-app-{tag}"
        self.dynamic = f"xorg-dyn-{tag}"
        self.mailbox = f"xorg-box-{tag}"
        self.model = f"xorg-model-{tag}"
        self.person = f"xorg-person-{tag}"
        self.crm = f"xorg-crm-{tag}"
        self.stage = f"xorg-stage-{tag}"
        self.studio = f"xorg-studio-{tag}"
        self.work = f"xorg-work-{tag}"
        self.past = f"xorg-past-{tag}"
        self.linking = f"xorg-linking-{tag}"
        rows = ("project", "task", "person", "own box", "trap box", "trap deal", *CRM_ROWS,
                "package", "trap package", "skill", "trap skill", "backup", "trap backup",
                *WORK_ROWS, "trap meeting", "trap page", "trap entity")
        self.row = {name: str(uuid.uuid4()) for name in rows}

    def ids(self) -> dict[str, str]:
        """The id of each kind in ``IDS`` that a member of this organization uses."""
        return {"project": self.row["project"], "task": self.row["task"],
                "person": self.row["person"], "mailbox": self.row["own box"],
                "app": self.app, "run": self.run, "agent": self.dynamic,
                "member": self.colleague, "package": self.row["package"],
                "skill": self.row["skill"], "backup": self.row["backup"],
                **{name: self.row[name] for name in (*CRM_ROWS, *WORK_ROWS)}}

    def bait(self) -> dict[str, str]:
        """The ids that the other organization tries. Its owner is named on each trap
        row, so only the tenant wall can hide those."""
        return {**self.ids(), "mailbox": self.row["trap box"],
                "package": self.row["trap package"], "skill": self.row["trap skill"],
                "backup": self.row["trap backup"], "meeting": self.row["trap meeting"],
                "page": self.row["trap page"], "entity": self.row["trap entity"]}

    def seeded(self) -> list[str]:
        """Only a stored row can put one of these in an answer."""
        return [self.run, self.agent, self.app, self.dynamic, self.mailbox, self.model,
                self.colleague, self.project, self.task, self.person, self.crm, self.studio,
                self.work, self.past, self.linking, *self.row.values()]

    def secrets(self) -> list[str]:
        """What the other organization must never see. The address of the owner is
        not here: a trap row of the other organization names it on purpose. The name
        of a stage is no proof of its own, because a board without a deal shows it."""
        return [*self.seeded(), self.id, self.slug, self.stage]


def _seed(c, org: Org, other: Org) -> None:
    c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": org.id})

    def put(sql: str, **params: Any) -> None:
        c.execute(text(sql), {"o": org.id, **params})

    put("INSERT INTO app_user (email, display_name, organization_id, status) VALUES "
        "(:e, :e, CAST(:o AS uuid), 'active')", e=org.colleague)
    # IDENTITY_CUTOVER finds the organization of a member through these two rows.
    for member in (org.email, org.colleague):
        put("INSERT INTO user_identity (email, display_name) VALUES (:e, :e) "
            "ON CONFLICT DO NOTHING", e=member)
        put("INSERT INTO org_membership (organization_id, user_id, status) "
            "SELECT CAST(:o AS uuid), id, 'active' FROM user_identity WHERE email = :e "
            "ON CONFLICT DO NOTHING", e=member)
    put("INSERT INTO agent_run (run_id, thread_id, agent_name, user_id, status, "
        "organization_id) VALUES (:r, :r, :a, :e, 'completed', CAST(:o AS uuid))",
        r=org.run, a=org.agent, e=org.colleague)
    put("INSERT INTO agent_avatars (agent_name, config, organization_id) VALUES "
        "(:a, CAST(:c AS jsonb), CAST(:o AS uuid))",
        a=org.agent, c=json.dumps({"colour": org.agent}))
    put("INSERT INTO apps (slug, name, owner_email, workspace_path, organization_id) "
        "VALUES (:s, :s, :e, '/nonexistent/' || :s, CAST(:o AS uuid))",
        s=org.app, e=org.email)
    put("INSERT INTO dynamic_agents (name, description, organization_id) VALUES "
        "(:n, :n, CAST(:o AS uuid))", n=org.dynamic)
    put("INSERT INTO audit_event (actor, action, target, payload, organization_id) VALUES "
        "(:e, 'agent_run_complete', :a, CAST(:p AS jsonb), CAST(:o AS uuid))",
        e=org.colleague, a=org.agent, p=json.dumps({"run_id": org.run}))
    put("INSERT INTO people (id, name, organization_id) VALUES "
        "(CAST(:i AS uuid), :n, CAST(:o AS uuid))", i=org.row["person"], n=org.person)
    project, task, status = org.row["project"], org.row["task"], str(uuid.uuid4())
    put("INSERT INTO pm_projects (id, name, created_by, owns_statuses, organization_id) "
        "VALUES (CAST(:p AS uuid), :n, :e, true, CAST(:o AS uuid))",
        p=project, n=org.project, e=org.colleague)
    put("INSERT INTO pm_task_statuses (id, project_id, name, category, organization_id) "
        "VALUES (CAST(:s AS uuid), CAST(:p AS uuid), 'To do', 'todo', CAST(:o AS uuid))",
        s=status, p=project)
    put("INSERT INTO pm_tasks (id, project_id, root_project_id, task_number, status_id, "
        "title, created_by, organization_id) VALUES (CAST(:t AS uuid), CAST(:p AS uuid), "
        "CAST(:p AS uuid), 1, CAST(:s AS uuid), :n, :e, CAST(:o AS uuid))",
        t=task, p=project, s=status, n=org.task, e=org.colleague)
    # Its own member, and the trap: the member of the OTHER organization.
    for who, member in (("own", org.email), ("trap", other.email)):
        put("INSERT INTO email_accounts (id, user_id, provider, email_address, label, "
            "credentials_encrypted, sync_enabled, organization_id) VALUES "
            "(CAST(:i AS uuid), :u, 'gmail', :m, :l, 'x', false, CAST(:o AS uuid))",
            i=org.row[f"{who} box"], u=member, m=f"{who}-{org.mailbox}@box.test", l=org.mailbox)
        put("INSERT INTO user_settings (user_id, chat_model, organization_id) VALUES "
            "(:u, :m, CAST(:o AS uuid))", u=member, m=org.model)
        put("INSERT INTO pm_task_assignees (task_id, assignee, assigned_by, "
            "organization_id) VALUES (CAST(:t AS uuid), :u, :e, CAST(:o AS uuid))",
            t=task, u=member, e=org.colleague)
    _seed_crm(put, org, other)
    _seed_studio(put, org, other)
    _seed_work(put, org, other)


def _seed_crm(put: Callable[..., None], org: Org, other: Org) -> None:
    """One row of each kind in ``CRM_ROWS``, with the same marker in each name. The
    second deal is the trap: its owner is the member of the OTHER organization."""
    row, name = org.row, org.crm
    lead_status, deal_status, tag = (str(uuid.uuid4()) for _ in range(3))
    for table, status in (("crm_lead_statuses", lead_status), ("crm_deal_statuses", deal_status)):
        put(f"INSERT INTO {table} (id, name, type, position, organization_id) VALUES "
            "(CAST(:i AS uuid), :n, 'open', 90, CAST(:o AS uuid))", i=status, n=org.stage)
    put("INSERT INTO crm_companies (id, name, owner_email, organization_id) VALUES "
        "(CAST(:i AS uuid), :n, :e, CAST(:o AS uuid))", i=row["company"], n=name, e=org.email)
    put("INSERT INTO crm_contacts (id, first_name, company_id, owner_email, organization_id) "
        "VALUES (CAST(:i AS uuid), :n, CAST(:c AS uuid), :e, CAST(:o AS uuid))",
        i=row["contact"], n=name, c=row["company"], e=org.email)
    put("INSERT INTO crm_leads (id, lead_name, status_id, owner_email, organization_id) VALUES "
        "(CAST(:i AS uuid), :n, CAST(:s AS uuid), :e, CAST(:o AS uuid))",
        i=row["lead"], n=name, s=lead_status, e=org.email)
    for deal, owner in (("deal", org.email), ("trap deal", other.email)):
        put("INSERT INTO crm_deals (id, name, company_id, status_id, amount, owner_email, "
            "organization_id) VALUES (CAST(:i AS uuid), :n, CAST(:c AS uuid), "
            "CAST(:s AS uuid), 100, :e, CAST(:o AS uuid))",
            i=row[deal], n=name, c=row["company"], s=deal_status, e=owner)
    put("INSERT INTO crm_deal_contacts (deal_id, contact_id, organization_id) VALUES "
        "(CAST(:d AS uuid), CAST(:c AS uuid), CAST(:o AS uuid))", d=row["deal"], c=row["contact"])
    put("INSERT INTO crm_activities (id, type, subject, body, deal_id, created_by, due_at, "
        "organization_id) VALUES (CAST(:i AS uuid), 'task', :n, :n, CAST(:d AS uuid), :e, "
        "now(), CAST(:o AS uuid))", i=row["activity"], n=name, d=row["deal"], e=org.email)
    put("INSERT INTO crm_tags (id, name, name_fold, created_by, organization_id) VALUES "
        "(CAST(:i AS uuid), :n, :n, :e, CAST(:o AS uuid))", i=tag, n=name, e=org.email)
    put("INSERT INTO crm_record_tags (entity, record_id, tag_id, organization_id) VALUES "
        "('deals', CAST(:d AS uuid), CAST(:t AS uuid), CAST(:o AS uuid))", d=row["deal"], t=tag)
    put("INSERT INTO crm_lost_reasons (label, organization_id) VALUES "
        "(:n, CAST(:o AS uuid))", n=name)
    put("INSERT INTO crm_forms (id, name, created_by, thank_you, owner_rule, organization_id) "
        "VALUES (CAST(:i AS uuid), :n, :e, CAST(:t AS jsonb), CAST(:r AS jsonb), "
        "CAST(:o AS uuid))", i=row["form"], n=name, e=org.email,
        t=json.dumps({"kind": "message", "text": name}),
        r=json.dumps({"kind": "member", "email": org.email}))
    put("INSERT INTO crm_quotes (id, deal_id, version, currency, quote_date, idem_key, "
        "created_by, updated_by, organization_id) VALUES (CAST(:i AS uuid), CAST(:d AS uuid), "
        "1, 'INR', current_date, :i, :e, :e, CAST(:o AS uuid))",
        i=row["quote"], d=row["deal"], e=org.email)


def _seed_studio(put: Callable[..., None], org: Org, other: Org) -> None:
    """A Studio app and a skill of the member, and the trap: the same two rows with the
    member of the OTHER organization as the owner. Each has one of each part."""
    name = org.studio
    for who, owner in (("", org.email), ("trap ", other.email)):
        package, skill, backup = (org.row[f"{who}{part}"] for part in ("package", "skill", "backup"))
        table = str(uuid.uuid4())
        # The stamp and the bytes of a picture are of this row, and of no other.
        picture = hashlib.sha256(package.encode()).hexdigest()
        manifest = {
            "studio": 1, "id": "quotes", "name": name, "purpose": name,
            "objects": [{"name": "quote", "fields": [{"key": "customer", "type": "text"}]}],
            "actions": [{"id": "fix", "uses": "object:quote.update", "set": {"customer": name}}],
            "views": [{"id": "list", "block": "table", "source": {"object": "quote"},
                       "columns": ["customer"]}],
            "logo": picture[:12], "assets": {"cover": {"stamp": picture, "kind": "cover"}}}
        files = {"src/screen.tsx": f"export default () => '{name}';"}
        shape = {"m": json.dumps(manifest), "h": manifest_hash(manifest),
                 "f": json.dumps(files), "fh": hashlib.sha256(json.dumps(files).encode()).hexdigest()}
        put("INSERT INTO apps (id, slug, name, description, owner_email, workspace_path, format, "
            "status, manifest, draft_files, draft_files_sha256, organization_id) VALUES "
            "(CAST(:i AS uuid), :i, :n, :n, :e, '', 'manifest', 'live', CAST(:m AS jsonb), "
            "CAST(:f AS jsonb), :fh, CAST(:o AS uuid))",
            i=package, n=name, e=owner, m=shape["m"], f=shape["f"], fh=shape["fh"])
        put("INSERT INTO app_versions (app_id, version, manifest, bundle_html, bundle_sha256, "
            "release_notes, published_by, review_status, files, files_sha256, organization_id) "
            "VALUES (CAST(:i AS uuid), 1, CAST(:m AS jsonb), '', :h, :n, :e, 'pending', "
            "CAST(:f AS jsonb), :fh, CAST(:o AS uuid))", i=package, n=name, e=owner, **shape)
        put("UPDATE apps SET live_version = 1 WHERE id = CAST(:i AS uuid) AND "
            "organization_id = CAST(:o AS uuid)", i=package)
        put("INSERT INTO studio_draft_revisions (app_id, seq, manifest, manifest_hash, message, "
            "author_kind, author, on_behalf_of, files, files_sha256, organization_id) VALUES "
            "(CAST(:i AS uuid), 1, CAST(:m AS jsonb), :h, :n, 'member', :e, :e, "
            "CAST(:f AS jsonb), :fh, CAST(:o AS uuid))", i=package, n=name, e=owner, **shape)
        put("INSERT INTO studio_objects (id, package_id, name, label, created_by, organization_id) "
            "VALUES (CAST(:t AS uuid), CAST(:i AS uuid), 'quote', :n, :e, CAST(:o AS uuid))",
            t=table, i=package, n=name, e=owner)
        put("INSERT INTO studio_object_fields (object_id, key, type, organization_id) VALUES "
            "(CAST(:t AS uuid), 'customer', 'text', CAST(:o AS uuid))", t=table)
        put("INSERT INTO studio_records (object_id, data, created_by, updated_by, "
            "organization_id) VALUES (CAST(:t AS uuid), CAST(:d AS jsonb), :e, :e, "
            "CAST(:o AS uuid))", t=table, d=json.dumps({"customer": name}), e=owner)
        put("INSERT INTO studio_package_logos (package_id, stamp, png_256, png_64, source, "
            "created_by, organization_id) VALUES (CAST(:i AS uuid), :s, :b, :b, 'uploaded', :e, "
            "CAST(:o AS uuid))", i=package, s=picture[:12], b=name.encode(), e=owner)
        put("INSERT INTO studio_app_assets (package_id, stamp, kind, mime, data, width, height, "
            "source, created_by, organization_id) VALUES (CAST(:i AS uuid), :s, 'cover', "
            "'image/webp', :b, 8, 8, 'uploaded', :e, CAST(:o AS uuid))",
            i=package, s=picture, b=name.encode(), e=owner)
        put("INSERT INTO studio_data_backups (id, package_id, app_version, reason, state, "
            "created_by, summary, data_mark, ready_at, expires_at, organization_id) VALUES "
            "(CAST(:b AS uuid), CAST(:i AS uuid), 1, 'export', 'ready', :e, '{}', 'x', now(), "
            "now() + interval '1 day', CAST(:o AS uuid))", b=backup, i=package, e=owner)
        body = {"description": name, "instructions": name, "actions": ["knowledge.get_page"]}
        put("INSERT INTO studio_skills (id, name, slug, description, owner_email, state, "
            "organization_id) VALUES (CAST(:i AS uuid), :n, :n, :n, :e, 'published', "
            "CAST(:o AS uuid))", i=skill, n=name, e=owner)
        put("INSERT INTO studio_skill_versions (skill_id, version, body, content_hash, "
            "created_by, organization_id) VALUES (CAST(:i AS uuid), 1, CAST(:b AS jsonb), :h, :e, "
            "CAST(:o AS uuid))", i=skill, b=json.dumps(body), h=content_hash(body), e=owner)
        put("UPDATE studio_skills SET current_version = 1 WHERE id = CAST(:i AS uuid) AND "
            "organization_id = CAST(:o AS uuid)", i=skill)


def _seed_work(put: Callable[..., None], org: Org, other: Org) -> None:
    """A workflow, a meeting and a Knowledge page of the member, with their parts. The
    traps are a meeting, a page and a topic that the member of the OTHER organization
    owns. No workflow has a trigger, so nothing can start one."""
    row, name = org.row, org.work
    graph = json.dumps({"connections": [], "blocks": [
        {"id": "ask", "type": "human_step", "config": {"title": name, "assignee": org.email}}]})
    put("INSERT INTO workflows (id, name, description, owner_email, status, graph, "
        "latest_version, organization_id) VALUES (CAST(:i AS uuid), :n, :n, :e, 'published', "
        "CAST(:g AS jsonb), 1, CAST(:o AS uuid))", i=row["workflow"], n=name, e=org.email, g=graph)
    put("INSERT INTO workflow_versions (workflow_id, version, serialized, graph, published_by, "
        "organization_id) VALUES (CAST(:i AS uuid), 1, CAST(:g AS jsonb), CAST(:g AS jsonb), "
        ":e, CAST(:o AS uuid))", i=row["workflow"], g=graph, e=org.email)
    put("INSERT INTO workflow_runs (id, workflow_id, workflow_name, version, trigger_kind, "
        "status, node_results, started_by, started_at, finished_at, organization_id) VALUES "
        "(CAST(:r AS uuid), CAST(:i AS uuid), :n, 1, 'manual', 'succeeded', CAST(:d AS jsonb), "
        ":e, now(), now(), CAST(:o AS uuid))",
        r=row["workflow run"], i=row["workflow"], n=name, e=org.email,
        d=json.dumps({"ask": {"status": "ok", "output": {"text": name}}}))
    put("INSERT INTO workflow_modules (id, name, description, code, status, created_by, "
        "organization_id) VALUES (CAST(:i AS uuid), :n, :n, 'pass', 'ready', :e, "
        "CAST(:o AS uuid))", i=row["module"], n=name, e=org.email)
    put("INSERT INTO workflow_http_hosts (host, added_by, organization_id) VALUES "
        "(:h, :e, CAST(:o AS uuid))", h=f"{name}.test", e=org.email)
    for who, owner in (("", org.email), ("trap ", other.email)):
        meeting, page = row[f"{who}meeting"], row[f"{who}page"]
        space, slug = str(uuid.uuid4()), f"{name}-{who.strip() or 'own'}"
        linking, live = str(uuid.uuid4()), str(uuid.uuid4())
        # One guest is in each meeting of both organizations, so the read of the earlier
        # meetings of a member has only the tenant wall between it and the trap.
        for one, title in ((meeting, name), (str(uuid.uuid4()), org.past)):
            put("INSERT INTO meeting (id, platform, start_at, title, status, owner_email, "
                "transcript, summary_md, agenda, attendees, organization_id) VALUES "
                "(CAST(:i AS uuid), 'upload', now(), :n, 'ready', :e, :n, :n, "
                "CAST(:a AS jsonb), CAST(:g AS jsonb), CAST(:o AS uuid))",
                i=one, n=title, e=owner, a=json.dumps([{"title": name}]),
                g=json.dumps([{"name": "Guest", "email": "guest@xorg.test"}]))
        put("INSERT INTO transcript_segment (meeting_id, text, speaker_label, organization_id) "
            "VALUES (CAST(:i AS uuid), :n, :n, CAST(:o AS uuid))", i=meeting, n=name)
        put("INSERT INTO meeting_note (meeting_id, notes_md, updated_by, organization_id) VALUES "
            "(CAST(:i AS uuid), :n, :e, CAST(:o AS uuid))", i=meeting, n=name, e=owner)
        put("INSERT INTO action_item (meeting_id, description, status, organization_id) VALUES "
            "(CAST(:i AS uuid), :n, 'draft', CAST(:o AS uuid))", i=meeting, n=name)
        put("INSERT INTO meeting_bot (meeting_id, meeting_url, bot_name, status, error, "
            "requested_by, organization_id) VALUES "
            "(CAST(:i AS uuid), 'https://meet.test/x', :n, 'done', :n, :e, "
            "CAST(:o AS uuid))", i=meeting, n=name, e=owner)
        put("INSERT INTO live_session (id, meeting_id, owner_email, organization_id) VALUES "
            "(CAST(:l AS uuid), CAST(:i AS uuid), :e, CAST(:o AS uuid))",
            l=live, i=meeting, e=owner)
        put("INSERT INTO copilot_event (session_id, meeting_id, text, organization_id) VALUES "
            "(CAST(:l AS uuid), CAST(:i AS uuid), :n, CAST(:o AS uuid))", l=live, i=meeting, n=name)
        put("INSERT INTO notes_glossary (user_id, term, organization_id) VALUES "
            "(:e, :n, CAST(:o AS uuid))", e=owner, n=name)
        put("INSERT INTO kb_spaces (id, slug, name, kind, owner_email, organization_id) VALUES "
            "(CAST(:s AS uuid), :g, :n, 'me', :e, CAST(:o AS uuid))",
            s=space, g=slug, n=name, e=owner)
        for one, title in ((page, name), (linking, org.linking)):
            put("INSERT INTO kb_pages (id, space_id, title, body_md, state, author_email, "
                "owner_email, published_at, organization_id) VALUES (CAST(:i AS uuid), "
                "CAST(:s AS uuid), :n, :n, 'published', :e, :e, now(), CAST(:o AS uuid))",
                i=one, s=space, n=title, e=owner)
        # The trap link names the page of the OTHER organization.
        put("INSERT INTO kb_links (page_id, target_kind, target_id, created_by, "
            "organization_id) VALUES (CAST(:i AS uuid), 'page', :t, :e, CAST(:o AS uuid))",
            i=linking, t=other.row["page"] if who else page, e=owner)
        put("INSERT INTO kb_page_versions (page_id, version, body_md, title, author_email, "
            "reason, organization_id) VALUES (CAST(:i AS uuid), 1, :n, :n, :e, 'create', "
            "CAST(:o AS uuid))", i=page, n=name, e=owner)
        put("INSERT INTO kb_favorites (member_email, page_id, organization_id) VALUES "
            "(:e, CAST(:i AS uuid), CAST(:o AS uuid))", e=owner, i=page)
        put("INSERT INTO kb_page_proposals (page_id, base_version, title, body_md, "
            "proposer_email, organization_id) VALUES (CAST(:i AS uuid), 1, :n, :n, :e, "
            "CAST(:o AS uuid))", i=page, n=name, e=owner)
        put("INSERT INTO kb_entities (id, type, ref_table, ref_id, name, space_id, "
            "organization_id) VALUES (CAST(:i AS uuid), 'topic', 'kb_entities', "
            "CAST(:i AS uuid), :n, CAST(:s AS uuid), CAST(:o AS uuid))",
            i=row[f"{who}entity"], n=slug, s=space)
    put("INSERT INTO kb_gaps (norm_query, sample_query, askers, organization_id) VALUES "
        "(:n, :n, ARRAY[:e], CAST(:o AS uuid))", n=name, e=org.email)


@pytest.fixture(scope="module")
def world():
    """A promoted catalog of its own, a plain role, and two organizations."""
    if not _URL:
        pytest.skip("TENANT_LADDER_DATABASE_URL unset")
    admin_url = make_url(_URL)
    dedicated = f"{admin_url.database}_xorgsmoke"
    _clone_promoted_database(admin_url, dedicated)
    mine = admin_url.set(database=dedicated)
    with create_engine(mine, isolation_level="AUTOCOMMIT").connect() as c:
        c.execute(text(
            f"DO $$ BEGIN IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname="
            f"'{_APP_ROLE}') THEN CREATE ROLE {_APP_ROLE} LOGIN; END IF; END $$;"))
        alter_role(c, f"ALTER ROLE {_APP_ROLE} WITH LOGIN PASSWORD '{_APP_PW}' "
                      "NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS INHERIT")
        for grant in (f'CONNECT ON DATABASE "{dedicated}"', "USAGE ON SCHEMA public",
                      "SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public",
                      "USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public",
                      "EXECUTE ON ALL FUNCTIONS IN SCHEMA public"):
            c.execute(text(f"GRANT {grant} TO {_APP_ROLE}"))
    admin = create_engine(mine, future=True, poolclass=NullPool)
    # `nobody` never gets a row. Its ids have the shape and the length of real ones.
    a, b, nobody = Org("a"), Org("b"), Org("n")
    with admin.begin() as c:
        for org in (a, b):
            org.id = str(c.execute(text(
                "SELECT provision_organization(:s, :s, :e)"),
                {"s": org.slug, "e": org.email}).scalar_one())
    for org, other in ((a, b), (b, a)):
        with admin.begin() as c:
            _seed(c, org, other)
    app_url = mine.set(username=_APP_ROLE, password=_APP_PW)
    yield SimpleNamespace(admin=admin, a=a, b=b, nobody=nobody,
                          dsn=app_url.render_as_string(hide_password=False))
    admin.dispose()
    _drop_database(admin_url, dedicated)


# ---------------------------------------------------------------------------
# The gateway, with all three database paths on the plain role.
# ---------------------------------------------------------------------------

def _no_way_out(mp: pytest.MonkeyPatch, dsn: str) -> None:
    """Refuse each Python socket, psycopg connection and asyncpg connection that does
    not go to the scratch database. libpq opens its own sockets, so it needs its own
    gate. The socket gate cannot see the name of the database, so asyncpg has one too."""
    import asyncpg
    import psycopg
    from psycopg.conninfo import conninfo_to_dict

    url = make_url(dsn)
    host, port, name = url.host or "localhost", url.port or 5432, url.database
    homes = {info[4][:2] for info in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)}
    real_connect, real_psycopg = socket.socket.connect, psycopg.Connection.connect

    def connect(self, address):
        if isinstance(address, tuple) and address[:2] in homes | {(host, port)}:
            return real_connect(self, address)
        raise ConnectionRefusedError(f"the smoke test lets no call out: {address}")

    def connect_ex(self, address):
        try:
            connect(self, address)
        except OSError as exc:
            return exc.errno or errno.ECONNREFUSED
        return 0

    def psycopg_connect(conninfo="", **kw):
        keys = ("host", "port", "dbname")
        target = conninfo_to_dict(conninfo, **{k: kw[k] for k in keys if k in kw})
        if [str(target.get(k)) for k in keys] != [host, str(port), name]:
            raise psycopg.OperationalError("the smoke test lets no call out")
        return real_psycopg(conninfo, **kw)

    real_asyncpg = asyncpg.connect

    async def asyncpg_connect(dsn=None, **kw):
        base = make_url(dsn) if dsn else None
        target = [kw.get("host") or (base and base.host), kw.get("port") or (base and base.port),
                  kw.get("database") or (base and base.database)]
        if list(map(str, target)) != [host, str(port), name]:
            raise ConnectionRefusedError("the smoke test lets no call out")
        return await real_asyncpg(dsn, **kw)

    mp.setattr(asyncpg, "connect", asyncpg_connect)
    mp.setattr(asyncpg.connection, "connect", asyncpg_connect)
    mp.setattr(socket.socket, "connect", connect)
    mp.setattr(socket.socket, "connect_ex", connect_ex)
    mp.setattr(psycopg, "connect", psycopg_connect)
    mp.setattr(psycopg.Connection, "connect", staticmethod(psycopg_connect))


def _open_the_apps(mp: pytest.MonkeyPatch) -> None:
    """The flags of the CRM, Studio, Workflows and Knowledge on for each organization, in
    this process only. The sources and the proposals of Knowledge stay off. A flag of the mirror or the cutover stays off: both need an outside CRM."""
    settings = get_settings()
    mp.setattr(settings, "crm_enabled", True)
    mp.setattr(settings, "knowledge_enabled", True)
    mp.setattr(settings, "knowledge_gaps", "*")
    for name in type(settings).model_fields:
        if (re.fullmatch(r"(crm_\w*|company_map_|semantic_model_|app_home_|"
                             r"studio_\w*|package_host_|ops_apps_|"
                             r"workflow_\w*|knowledge_|graph_review_)orgs", name)
                and not re.search("mirror|cutover", name)):
            mp.setattr(settings, name, "*")


@pytest.fixture(scope="module")
def gateway(world, tmp_path_factory):
    """The real app, warm. Its lifespan does not run, so no loop starts."""
    from gateway.main import app
    from gateway.routes import agent as agent_routes

    engine = create_engine(world.dsn, poolclass=NullPool, future=True)
    factory = sessionmaker(bind=engine, expire_on_commit=False, future=True)
    files = tmp_path_factory.mktemp("xorg")
    try:
        with pytest.MonkeyPatch.context() as mp:
            mp.setattr(graph_db, "_session_factory", lambda: factory)
            mp.setattr(get_settings(), "database_url", world.dsn)
            # `GET /agent/artifacts` makes a folder for the member that asks.
            mp.setattr(get_settings(), "agents_clone_dir", str(files))
            mp.setattr(agent_routes, "_get_agents_file", lambda: files / "agents.json")
            _open_the_apps(mp)
            mp.setenv("GATEWAY_INTERNAL_TOKEN", INTERNAL)
            mp.setenv("IDENTITY_CUTOVER", "1")
            mp.delenv("GATEWAY_TRUST_UNVERIFIED_SSO_HEADERS", raising=False)
            mp.setattr(access_module, "_tables_missing", False)
            # The sign-in is real, also when another file left an override behind.
            mp.setattr(app, "dependency_overrides", {})
            invalidate_access()
            warm(app)
            _no_way_out(mp, world.dsn)
            yield app
    finally:
        invalidate_access()
        engine.dispose()


async def _get(app, org: Org, path: str) -> Answer:
    transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
    headers = {"Authorization": f"Bearer {INTERNAL}", "X-User-Email": org.email}
    async with httpx.AsyncClient(transport=transport, base_url="http://gateway.test") as client:
        try:
            r = await asyncio.wait_for(client.get(path, headers=headers), _REQUEST_S)
        except Exception as exc:  # the report names it, and the sweep goes on
            return Answer(0, "", type(exc).__name__)
    return Answer(r.status_code, r.text + "\n" + str(r.headers.multi_items()), _rows(r.text))


def _ask(app, world, pairs: list[tuple[Org, str]]) -> list[Answer]:
    """Each request in turn, in one loop, on the plain role."""
    async def go() -> list[Answer]:
        end = time.monotonic() + _SWEEP_S
        async with tenant_engine_scope(world.dsn):
            return [await _get(app, org, path) if time.monotonic() < end
                    else Answer(0, "", _NO_TIME) for org, path in pairs]

    return asyncio.run(go())


def _asks_by_id(world, path: str) -> list[tuple[Org, str, str]]:
    """The six requests of a route with an id: the member, the address and the id."""
    _, param, kind = next(i for i in IDS if path.startswith(i[0]))

    def filled(ids: dict[str, str]) -> str:
        out = path.replace("{" + param + "}", quote(ids[kind], safe=""))
        for name in re.findall(r"{(\w+)", out):
            out = out.replace("{" + name + "}", ids.get(LATER[name], LATER[name]))
        return out

    return [(me, filled(ids), ids[kind])
            for me, other in ((world.a, world.b), (world.b, world.a))
            for ids in (me.ids(), other.bait(), world.nobody.ids())]


def _by_id(asks: list[tuple[Org, str, str]], answers: list[Answer]) -> tuple[ById, ById]:
    sent = [i for _, _, i in asks]
    return ById(*answers[:3], *sent[:3]), ById(*answers[3:], *sent[3:])


def _judge_by_id(world, pair: tuple[ById, ById]) -> str:
    return min(verdict_by_id(pair[0], world.b.secrets()),
               verdict_by_id(pair[1], world.a.secrets()), key=_ORDER.index)


def _has_ids(path: str) -> bool:
    """``IDS`` holds a value for each path parameter of this route."""
    names = re.findall(r"{(\w+)", path)
    return any(path.startswith(start) and names[:1] == [param] and set(names[1:]) <= set(LATER)
               for start, param, _ in IDS)


def _requires_a_value(route: Any) -> bool:
    """A required query, header, cookie or body value."""
    pending = [route.dependant] if getattr(route, "dependant", None) else []
    while pending:
        dep = pending.pop()
        pending += dep.dependencies
        if any(p.field_info.is_required() for p in (
                *dep.query_params, *dep.header_params, *dep.cookie_params,
                *dep.body_params)):
            return True
    return False


class Sweep(NamedTuple):
    total: int
    needs_value: list[str]
    no_id: list[str]
    excluded: dict[str, str]
    verdicts: dict[str, str]
    answers: dict[str, tuple[Answer, Answer]]
    id_verdicts: dict[str, str]
    id_answers: dict[str, tuple[ById, ById]]


@pytest.fixture(scope="module")
def sweep(gateway, world) -> Sweep:
    """Every simple GET route and every GET route with a known id, both ways."""
    from gateway.main import PUBLIC_ROUTES

    routes = {r.path: r for r in served_routes(gateway.routes) if "GET" in (r.methods or ())}
    skip = {p: "public: it needs no member" for p in PUBLIC_ROUTES if p in routes}
    skip |= {p: why for p, why in EXCLUDED.items() if p in routes}
    skip |= {p: "the API document" for p in routes
             if p in (gateway.docs_url, gateway.redoc_url, gateway.openapi_url)}
    left = sorted(set(routes) - set(skip))
    needs_value = [p for p in left if _requires_a_value(routes[p])]
    left = [p for p in left if p not in needs_value]
    paths = [p for p in left if "{" not in p]
    with_id = [p for p in left if "{" in p and _has_ids(p)]
    no_id = [p for p in left if "{" in p and not _has_ids(p)]
    asks = {p: _asks_by_id(world, p) for p in with_id}
    simple = [(o, p) for p in paths for o in (world.a, world.b)]
    # One call, so both parts share one time limit.
    got = _ask(gateway, world, simple + [(o, p) for six in asks.values() for o, p, _ in six])
    first, rest = got[:len(simple)], got[len(simple):]
    answers = dict(zip(paths, zip(first[::2], first[1::2], strict=True), strict=True))
    id_answers = {p: _by_id(six, rest[n * 6:n * 6 + 6])
                  for n, (p, six) in enumerate(asks.items())}
    a, b = world.a, world.b
    verdicts = {
        p: min(verdict(in_a, a.seeded(), b.secrets()),
               verdict(in_b, b.seeded(), a.secrets()), key=_ORDER.index)
        for p, (in_a, in_b) in answers.items()}
    id_verdicts = {p: _judge_by_id(world, pair) for p, pair in id_answers.items()}
    result = Sweep(len(routes), needs_value, no_id, skip, verdicts, answers,
                   id_verdicts, id_answers)
    print(_report(result))
    return result


def _report(s: Sweep) -> str:
    lines = ["", f"{'VERDICT':12} {'STATUS':8} {'ROWS':8} ROUTE"]
    for path, v in sorted(s.verdicts.items(), key=lambda kv: (_ORDER.index(kv[1]), kv[0])):
        x, y = s.answers[path]
        lines.append(f"{v:12} {x.status}/{y.status:<4} {x.note + '/' + y.note:8} {path}")
    lines += ["", "Routes with an id. STATUS is own/foreign/unknown, for each organization.",
              f"{'VERDICT':12} {'STATUS':24} ROUTE"]
    for path, v in sorted(s.id_verdicts.items(), key=lambda kv: (_ORDER.index(kv[1]), kv[0])):
        status = " ".join(f"{g.own.status}/{g.foreign.status}/{g.unknown.status}"
                          for g in s.id_answers[path])
        lines.append(f"{v:12} {status:24} {path}")
    lines += [f"{'EXCLUDED':12} {path}: {why}" for path, why in sorted(s.excluded.items())]
    gap = sorted(json.loads(_GAP.read_text(encoding="utf-8")))
    count, by_id = Counter(s.verdicts.values()), Counter(s.id_verdicts.values())
    lines += [
        "", f"{s.total} GET routes: {len(s.needs_value)} need another input, {len(s.no_id)} "
            f"need an id that no organization has here, {len(s.excluded)} excluded.",
        f"{len(s.verdicts)} without an id: " + ", ".join(f"{count[v]} {v}" for v in _ORDER) + ".",
        f"{len(s.id_verdicts)} with an id: " + ", ".join(f"{by_id[v]} {v}" for v in _ORDER)
        + ". Only ISOLATED is a proof.",
        f"Ladder gap, not a measurement of production: {len(gap)} tables whose tenancy the "
        "migrations alone do not make: " + ", ".join(gap)]
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# The tests.
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(("answer", "expected"), [
    (Answer(200, "mine"), ISOLATED),
    (Answer(200, "[]"), NO_EVIDENCE),
    (Answer(200, "mine and theirs"), LEAK),
    (Answer(404, "no such row: theirs"), LEAK),
    (Answer(500, "theirs"), LEAK),
    (Answer(500, "mine"), ERROR),
    (Answer(0, "", "TimeoutError"), ERROR),
    (Answer(403, "mine"), REFUSED),
    (Answer(307, ""), REFUSED),
])
def test_the_verdict_of_an_answer(answer, expected):
    """An empty or broken answer never reads as isolated."""
    assert verdict(answer, ["mine"], ["theirs"]) == expected


_404_B, _404_N = Answer(404, "no run 'id-b'"), Answer(404, "no run 'id-n'")


@pytest.mark.parametrize(("own", "foreign", "unknown", "expected"), [
    (Answer(200, "id-a: ok"), _404_B, _404_N, ISOLATED),
    (Answer(200, "id-a: ok"), Answer(200, "id-b: none"), Answer(200, "id-n: none"), ISOLATED),
    # The member learns that the id exists.
    (Answer(200, "ok"), Answer(403, "no"), Answer(404, "no"), LEAK),
    (Answer(200, "ok"), Answer(404, "not yours"), Answer(404, "no"), LEAK),
    (Answer(200, "ok"), Answer(500, "boom"), Answer(404, "no"), LEAK),
    # A marker of the other organization, also when both answers are the same.
    (Answer(200, "ok"), Answer(200, "theirs"), Answer(200, "theirs"), LEAK),
    # A list below the own id that also holds a row of the other organization.
    (Answer(200, "ok and theirs"), _404_B, _404_N, LEAK),
    (Answer(404, "no theirs"), _404_B, _404_N, LEAK),
    # The own id shows nothing, so the equal refusals prove nothing.
    (Answer(404, "no"), _404_B, _404_N, REFUSED),
    (Answer(200, "id-a: []"), Answer(200, "id-b: []"), Answer(200, "id-n: []"), NO_EVIDENCE),
    (Answer(200, "ok"), Answer(500, "boom"), Answer(500, "boom"), ERROR),
    (Answer(500, "boom"), _404_B, _404_N, ERROR),
    (Answer(200, "ok"), Answer(0, "", _NO_TIME), Answer(0, "", _NO_TIME), ERROR),
])
def test_the_verdict_of_a_route_with_an_id(own, foreign, unknown, expected):
    got = ById(own, foreign, unknown, "id-a", "id-b", "id-n")
    assert verdict_by_id(got, ["theirs"]) == expected


@pytest.mark.parametrize("echo", ["Me@x.test", "me@x.test", "Me%40x.test", "me%40x.test"])
def test_an_echo_of_the_sent_id_is_not_a_difference(echo):
    assert _without(Answer(404, f"no {echo}"), "Me@x.test") == (404, "no <id>")


@_DB_GATE
def test_all_three_database_paths_use_a_role_that_rls_binds(gateway, world):
    """A superuser on one path would make each verdict of that path empty."""
    import psycopg
    from acb_common.db import get_session_factory

    sql = "SELECT current_user::text, rolsuper OR rolbypassrls FROM pg_roles WHERE rolname = current_user"

    async def shared():
        async with tenant_engine_scope(world.dsn), get_session_factory()() as s:
            return tuple((await s.execute(text(sql))).one())

    with graph_db._session_factory()() as s:
        sync = tuple(s.execute(text(sql)).one())
    raw_dsn = make_url(get_settings().database_url).set(drivername="postgresql")
    with psycopg.connect(raw_dsn.render_as_string(hide_password=False)) as c:
        raw = c.execute(sql).fetchone()
    assert [asyncio.run(shared()), sync, raw] == [(_APP_ROLE, False)] * 3


@_DB_GATE
def test_the_guard_refuses_each_other_address(gateway, world):
    """Another host on the same port, and another database of the same server."""
    import asyncpg
    import psycopg

    url = make_url(world.dsn)
    with socket.socket() as s, pytest.raises(ConnectionRefusedError):
        s.connect(("192.0.2.1", url.port))
    for other in (url.set(database="postgres"), url.set(port=url.port + 1)):
        dsn = other.set(drivername="postgresql").render_as_string(hide_password=False)
        with pytest.raises(psycopg.OperationalError, match="lets no call out"):
            psycopg.connect(dsn)
        with pytest.raises(ConnectionRefusedError, match="lets no call out"):
            asyncio.run(asyncpg.connect(dsn))


@_DB_GATE
def test_each_get_route_has_one_place_in_the_report(sweep):
    """The parts add up, so no route drops out in silence."""
    assert sweep.total == sum(map(len, (
        sweep.needs_value, sweep.no_id, sweep.excluded, sweep.verdicts, sweep.id_verdicts)))
    stale = sorted(set(EXCLUDED) - set(sweep.excluded))
    assert not stale, f"no live GET route has this path: {stale}"
    unused = [start for start, _, _ in IDS
              if not any(p.startswith(start) for p in sweep.id_verdicts)]
    assert not unused, f"no called GET route starts with this path: {unused}"
    assert len(sweep.verdicts) > 200, "the walk of the route table lost most routes"


@_DB_GATE
def test_the_time_limit_cut_no_route(sweep):
    """A cut sweep has routes with no answer, so it must not read as a pass."""
    cut = [p for p, pair in sweep.answers.items() if _NO_TIME in {x.note for x in pair}]
    cut += [p for p, pair in sweep.id_answers.items()
            if _NO_TIME in {x.note for g in pair for x in (g.own, g.foreign, g.unknown)}]
    assert not cut, f"{len(cut)} routes got no request in {_SWEEP_S} s, from {cut[0]}"


@_DB_GATE
def test_no_route_shows_the_other_organization(sweep):
    leaks = [p for p, v in (sweep.verdicts | sweep.id_verdicts).items() if v == LEAK]
    assert not leaks, f"these routes show data of another organization: {leaks}"


@_DB_GATE
@pytest.mark.parametrize("path", MUST_PROVE)
def test_the_route_is_proven_isolated(sweep, path):
    assert sweep.verdicts[path] == ISOLATED, sweep.answers[path]


@_DB_GATE
@pytest.mark.parametrize("path", MUST_PROVE_BY_ID)
def test_the_route_with_an_id_is_proven_isolated(sweep, path):
    assert sweep.id_verdicts[path] == ISOLATED, sweep.id_answers[path]


@_DB_GATE
@pytest.mark.parametrize("path", MUST_SHOW)
def test_the_own_answer_holds_a_row_of_a_later_query(sweep, world, path):
    """An empty list below a good id proves nothing about the query of the list."""
    for org, got in zip((world.a, world.b), sweep.id_answers[path], strict=True):
        mark = MUST_SHOW[path]
        assert (org.row.get(mark) or getattr(org, mark)) in got.own.raw, got.own


@_DB_GATE
def test_the_studio_catalog_holds_an_app_and_a_workflow(sweep, world):
    """Each has its own query, so one of them is no proof of the other."""
    for org, got in zip((world.a, world.b), sweep.answers["/studio/actions"], strict=True):
        assert org.row["package"] in got.raw and org.row["workflow"] in got.raw, got


@_DB_GATE
def test_the_earlier_meetings_of_a_member_have_one_wall(gateway, world):
    """The red proof below an own id: the read of the earlier meetings names the owner and
    a guest, and no organization."""
    from gateway.routes.notes import copilot_context

    path = f"/notes/meetings/{world.a.row['meeting']}/context"

    def look() -> tuple[int, bool]:
        copilot_context._CACHE.clear()  # the sweep has asked for this answer before
        (got,) = _ask(gateway, world, [(world.a, path)])
        return got.status, world.b.past in got.raw

    def flip(word: str) -> None:
        with world.admin.begin() as c:
            c.execute(text(f"ALTER TABLE meeting {word} ROW LEVEL SECURITY"))

    flip("DISABLE")
    try:
        open_wall = look()
    finally:
        flip("ENABLE")
    assert (open_wall, look()) == ((200, True), (200, False))


@_DB_GATE
def test_a_table_without_rls_shows_as_a_leak(gateway, world):
    """The red proof: ``/observability/runs`` has no organization in its SQL, so
    RLS is its only wall. Without it, the sweep must say LEAK."""
    def flip(word: str) -> None:
        with world.admin.begin() as c:
            c.execute(text(f"ALTER TABLE agent_run {word} ROW LEVEL SECURITY"))

    path = "/observability/runs"
    flip("DISABLE")
    try:
        (open_wall,) = _ask(gateway, world, [(world.b, path)])
    finally:
        flip("ENABLE")
    (wall,) = _ask(gateway, world, [(world.b, path)])
    own, foreign = world.b.seeded(), world.a.secrets()
    assert (verdict(open_wall, own, foreign), verdict(wall, own, foreign)) == (LEAK, ISOLATED)


@_DB_GATE
@pytest.mark.parametrize(("table", "path"), [
    ("agent_run", "/debug/runs/{run_id}"),
    ("email_accounts", "/email/accounts/{account_id}/hard-resync"),
    ("crm_contacts", "/crm/contacts/{record_id}"),
    ("workflows", "/workflows/{workflow_id}"),
    ("workflow_runs", "/workflows/runs/{run_id}"),
    ("workflow_modules", "/workflows/modules/{module_id}"),
    ("meeting", "/notes/meetings/{meeting_id}"),
])
def test_a_table_without_rls_shows_as_a_leak_by_id(gateway, world, table, path):
    """The red proof for the routes with an id. The read of each table here names
    no organization, so RLS is its only wall. The foreign id must then give a 200, because
    another error text reads LEAK too."""
    def look() -> tuple[str, set[int]]:
        asks = _asks_by_id(world, path)
        got = _ask(gateway, world, [(o, p) for o, p, _ in asks])
        pair = _by_id(asks, got)
        return _judge_by_id(world, pair), {one.foreign.status for one in pair}

    def flip(word: str) -> None:
        with world.admin.begin() as c:
            c.execute(text(f"ALTER TABLE {table} {word} ROW LEVEL SECURITY"))

    flip("DISABLE")
    try:
        open_wall = look()
    finally:
        flip("ENABLE")
    assert open_wall == (LEAK, {200})
    assert look()[0] == ISOLATED


#: The two ways in which a statement of the Studio stores names the bound organization,
#: and the form of Knowledge, which sends the organization as a parameter.
_BOUND = r"NULLIF\(current_setting\('app\.tenant_id', true\), ''\)"
_SQL_WALL = re.compile(rf"(\w+\.)?organization_id = (CAST\({_BOUND} AS uuid\)|{_BOUND}::uuid)")
_KB_WALL = re.compile(r"(?:\w+\.)?organization_id = (CAST\(\$\d+ AS uuid\))")


def _no_sql_wall(_conn, _cursor, statement, parameters, _context, _many):
    return _KB_WALL.sub(r"\1 IS NOT NULL", _SQL_WALL.sub("true", statement)), parameters


@_DB_GATE
@pytest.mark.parametrize("path", [
    "/studio/packages", "/studio/packages/{package_id}",
    "/studio/packages/{package_id}/backups/{backup_id}", "/studio/skills/{skill_id}",
    "/knowledge/pages", "/knowledge/pages/{page_id}", "/knowledge/entities/{entity_id}"])
def test_a_route_has_two_walls(gateway, world, path):
    """The red proof for Studio and Knowledge. RLS hides the trap rows, and the SQL names the
    organization too. Each wall holds alone. With none, the trap row itself shows. A
    LEAK alone is no proof of that, because another error text reads LEAK too."""
    def look() -> str:
        if "{" in path:
            asks = _asks_by_id(world, path)
            got = _ask(gateway, world, [(o, p) for o, p, _ in asks])
            return _judge_by_id(world, _by_id(asks, got))
        (got,) = _ask(gateway, world, [(world.b, path)])
        return verdict(got, world.b.seeded(), world.a.secrets())

    with world.admin.connect() as c:
        tables = c.execute(text(
            "SELECT relname FROM pg_class WHERE relkind = 'r' AND relrowsecurity AND "
            "(relname LIKE 'studio\\_%' OR relname LIKE 'kb\\_%' OR "
            "relname IN ('apps', 'app_versions'))")).scalars().all()

    def flip(word: str) -> None:
        with world.admin.begin() as c:
            for table in tables:
                c.execute(text(f"ALTER TABLE {table} {word} ROW LEVEL SECURITY"))

    flip("DISABLE")
    try:
        sql_only = look()
        event.listen(Engine, "before_cursor_execute", _no_sql_wall, retval=True)
        try:
            no_wall = look()
            for me, other in ((world.a, world.b), (world.b, world.a)):
                _, param, kind = next((i for i in IDS if path.startswith(i[0])), ("", "", ""))
                trap = other.bait()
                address = path.replace("{" + param + "}", trap[kind]) if kind else path
                address = address.replace("{backup_id}", trap["backup"])
                (open_row,) = _ask(gateway, world, [(me, address)])
                mark = other.studio if path.startswith("/studio/") else other.work
                row = trap["backup"] if "{backup_id}" in path else mark
                assert (open_row.status, row in open_row.raw) == (200, True), open_row
            flip("ENABLE")
            rls_only = look()
        finally:
            event.remove(Engine, "before_cursor_execute", _no_sql_wall)
    finally:
        flip("ENABLE")
    assert (sql_only, no_wall, rls_only, look()) == (ISOLATED, LEAK, ISOLATED, ISOLATED)
