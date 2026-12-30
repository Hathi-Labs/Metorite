"""WS-39 LOG-1 — the history of a project (R8).

Spec: ``project-docs/specs/project_management_app.md`` §3.8a.9 and §3.8a.10.
Code: ``gateway/routes/projects/project_history.py`` and the chat tool
``skill_projects.inbox.project_history``.

Two halves.

**Database-free (always runs).** The flag has one reader and is off by
default. Each body that a writer puts on a project has its own words. The
labels equal the ones of the web app. The pair is on no agent list. The chat
tool says that the feature is off.

**R8 (a real database, as a NON-privileged role, on a promoted catalog of its
own).** The real gateway app. Org A: a member who leads a project, a member
who sees less and an admin who sees the whole org. Org B: a member.

Run, on a PRIVATE database (one R8 suite at a time)::

    export TENANT_LADDER_DATABASE_URL=postgresql+psycopg://acb:acb@127.0.0.1:5434/<private db>
    uv run pytest tests/unit/test_project_history_r8.py -v -rs

Without the database the R8 half SKIPS, and the run reads green. A skip is
not a pass.

**The mutations (R7).** ``H`` is ``routes/projects/project_history.py``.

* M1. ``H``: drop ``dependencies=[Depends(require_history)]``.
  ``test_with_the_flag_off_nothing_shows`` goes red.
* M2. ``H``: add ``parent_project_id`` to ``FIELDS``.
  ``test_a_move_names_no_parent`` goes red.
* M3. ``H`` ``_sentence``: return ``row.body``.
  ``test_the_words_show_names_and_no_raw_subject`` goes red.
* M4. ``H``: order and page by ``created_at`` alone.
  ``test_pages_neither_repeat_nor_skip_rows_of_one_moment`` goes red.
* M5. ``H``: read the project without ``load_visible_project``.
  ``test_each_refusal_is_the_same_404`` goes red.
"""

from __future__ import annotations

import ast
import json
import re
import uuid
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import pytest

from tests.unit.r8_roles import alter_role

pytest.importorskip("sqlalchemy")
pytest.importorskip("skill_projects", reason="skill-projects not installed")

from acb_auth import agent_oauth
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from tests.unit import _r8_lists as r8_lists
from tests.unit import test_mcp_edge_delete as d
from tests.unit import test_mcp_edge_task_writes as tw
from tests.unit import test_mcp_edge_writes as w

_DB_GATE = w._DB_GATE

_ROOT = Path(__file__).resolve().parents[2]
_PROJECTS = _ROOT / "apps" / "services" / "gateway" / "gateway" / "routes" / "projects"
_WEB = _ROOT / "workbench" / "control_plane" / "src"

#: The members. The domain is the one ``live_app`` allows. No real person.
LEAD = "lead@mcpwrites.test"
VIEWER = "viewer@mcpwrites.test"
ADMIN = "admin@mcpwrites.test"
GONE = "gone@mcpwrites.test"
BOB = "bob@mcpwrites.test"

_APP_ROLE = "acb_app_log1hist"
_APP_PW = "log1hist_scratch_pw"

#: The names that no answer may carry.
OLD_PARENT = "Secret Merger Space"
NEW_PARENT = "Quiet Layoffs Folder"

PAIR = ("GET", "/projects/nodes/{project_id}/history")


@pytest.fixture(autouse=True)
def _history_on(monkeypatch):
    from acb_common import get_settings

    monkeypatch.setattr(get_settings(), "projects_history_orgs", "*", raising=False)


def _h():
    from gateway.routes.projects import project_history

    return project_history


def _say(body: str, noun: str = "project", names: dict[str, str] | None = None) -> str:
    row = SimpleNamespace(type="system", body=body)
    return _h()._sentence(row, {}, noun, lambda s: (names or {}).get(s, s))


# ═══════════════════════════════════════════════════════════════════════════
# Database-free
# ═══════════════════════════════════════════════════════════════════════════


@pytest.mark.parametrize(("value", "org", "on"), [
    ("", "11111111-2222-4333-8444-555555555555", False),
    ("*", "11111111-2222-4333-8444-555555555555", True),
    ("11111111-2222-4333-8444-555555555555", "11111111-2222-4333-8444-555555555555", True),
    ("aaaaaaaa-2222-4333-8444-555555555555", "11111111-2222-4333-8444-555555555555", False),
    ("*", None, False),
])
def test_the_flag_is_off_by_default_and_reads_a_list(monkeypatch, value, org, on) -> None:
    from acb_common import get_settings
    from acb_common.env_guard import is_platform_env
    from acb_common.settings import Settings
    from gateway.flag_reload import reloadable

    assert Settings.model_fields["projects_history_orgs"].default == ""
    assert is_platform_env("PROJECTS_HISTORY_ORGS") and reloadable("PROJECTS_HISTORY_ORGS")
    env = (_ROOT / ".env.example").read_text(encoding="utf-8")
    assert re.search(r"^PROJECTS_HISTORY_ORGS=$", env, re.MULTILINE)
    monkeypatch.setattr(get_settings(), "projects_history_orgs", value, raising=False)
    assert _h().history_allowed(org) is on


def test_the_flag_has_one_reader_in_the_tree() -> None:
    readers = []
    for base in (_ROOT / "apps", _ROOT / "packages"):
        for path in base.rglob("*.py"):
            if ".venv" in path.parts or "node_modules" in path.parts:
                continue
            if "projects_history_orgs" in path.read_text(encoding="utf-8", errors="replace"):
                readers.append(path.relative_to(_ROOT).as_posix())
    assert sorted(readers) == [
        "apps/services/gateway/gateway/routes/projects/project_history.py",
        "packages/acb_common/acb_common/flag_registry.py",
    ], readers


def test_no_outside_agent_and_no_dispatched_run_reaches_the_route() -> None:
    from gateway.routes.projects.run_gate import RUN_ALLOWED_ROUTES

    assert PAIR not in agent_oauth.MCP_ROUTES
    assert PAIR not in RUN_ALLOWED_ROUTES


def _sample(node: ast.expr) -> list[str]:
    """Each text that a ``body=`` expression can give, with a sample in the
    place of each value."""
    if isinstance(node, ast.Constant):
        return [str(node.value)]
    if isinstance(node, ast.IfExp):
        return _sample(node.body) + _sample(node.orelse)
    if isinstance(node, ast.BinOp):
        return [a + b for a in _sample(node.left) for b in _sample(node.right)]
    if isinstance(node, ast.Name):
        assert node.id == "CONVERTED_BODY", node.id
        from gateway.routes.projects.tree import CONVERTED_BODY

        return [CONVERTED_BODY]
    assert isinstance(node, ast.JoinedStr), ast.dump(node)
    said = [""]
    for part in node.values:
        if isinstance(part, ast.Constant):
            values = [str(part.value)]
        else:
            source = ast.unparse(part)
            values = (
                ["On track", "At risk", "Off track"] if "HEALTH_LABELS" in source
                else ["archived", "deleted"] if "outcome" in source
                else ["3"] if "remapped" in source or "written" in source
                else ["someone@x.test"] if "subject" in source
                else ["A 'quoted' name"])
        said = [a + b for a in said for b in values]
    return said


def test_each_body_that_a_writer_puts_on_a_project_has_its_own_words() -> None:
    """A new writer of a project row adds its words to ``_BODIES``. Without
    them the row says "Changed the project", which tells a member nothing."""
    bodies: list[tuple[str, str]] = []
    for path in sorted(_PROJECTS.rglob("*.py")):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not (isinstance(node, ast.Call)
                    and getattr(node.func, "id", "") == "record_activity"):
                continue
            named = {k.arg: k.value for k in node.keywords}
            if "project_id" in named and "task_id" not in named and "body" in named:
                bodies += [(path.name, b) for b in _sample(named["body"])]
    assert len(bodies) >= 20, "the scan lost the writers"
    plain = [b for b in bodies if _say(b[1]) == "Changed the project"]
    assert plain == [], plain
    for name, body in bodies:
        said = _say(body)
        assert "A 'quoted' name" not in said or "area" in said, (name, said)


def test_the_words_name_the_kind_of_the_node() -> None:
    assert _say("Project 'X' created", "space") == "Created the space"
    assert _say("Project moved", "folder") == "Moved the folder"
    assert _say("Project moved; 4 task(s) changed status") == "Moved the project"
    assert _say("Something nobody wrote yet, with a@b.test") == "Changed the project"


def test_the_labels_equal_the_ones_of_the_web_app() -> None:
    states = (_WEB / "lib" / "statusAccent.ts").read_text(encoding="utf-8")
    for key, label in _h().STATE_LABELS.items():
        assert re.search(rf'^  {key}: {{ label: "{label}"', states, re.MULTILINE), key
    styles = (_WEB / "app/projects/lib/workStyle.ts").read_text(encoding="utf-8")
    for key, label in _h().STYLE_LABELS.items():
        assert re.search(rf'key: "{key}",\s+label: "{label}"', styles), key


def test_the_fields_are_the_tracked_ones_without_the_parent() -> None:
    from gateway.routes.projects.tree import _TRACKED_PROJECT_FIELDS

    assert set(_h().FIELDS) == set(_TRACKED_PROJECT_FIELDS) - {"parent_project_id"}


@pytest.mark.parametrize(("actor", "meta", "via"), [
    ("a@x.test", {}, None),
    ("a@x.test", {"via": "chat:projects-assistant"}, "chat"),
    ("a@x.test", {"via": "mcp:some-client"}, "agent"),
    ("agent:coder", {"via": "dispatch:coder", "on_behalf_of": "a@x.test"}, "agent"),
    ("a@x.test", {"import": {"run_id": "r", "source": "clickup"}}, "import"),
    ("a@x.test", {"automation": True}, "automation"),
    ("system:workflow:9f", {}, "automation"),
    ("a@x.test", {"via": "a-new-door"}, None),
])
def test_the_channel_is_one_of_four_words(actor, meta, via) -> None:
    assert _h()._via(actor, meta) == via


def test_an_old_or_new_value_is_cut_and_empty_reads_as_null() -> None:
    h = _h()
    got = h._changes({"changes": [
        {"field": "description", "old": "", "new": "x" * 5000},
        {"field": "archive_after_months", "old": None, "new": 1},
        {"field": "status", "old": "active", "new": "on_hold"},
        "not a change", {"field": "unknown", "old": "secret", "new": "secret"},
    ]}, str)
    assert [c["label"] for c in got] == ["Description", "Archive after", "State"]
    assert got[0]["old"] is None and len(got[0]["new"]) == h.MAX_VALUE_CHARS
    assert got[1] == {"label": "Archive after", "old": None, "new": "1 month"}
    assert got[2] == {"label": "State", "old": "Ongoing", "new": "Paused"}


def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    assert "tests/unit/test_project_history_r8.py" in r8_lists.must_run()


async def test_the_chat_tool_says_off_and_reads_the_history(monkeypatch) -> None:
    import skill_projects
    from skill_projects import inbox

    from tests.unit._projects_agent_fakes import FakeResponse, fake_gateway, writes

    pid = str(uuid.uuid4())
    answer: Any = FakeResponse({"detail": _h().HISTORY_OFF}, status_code=404)

    def responder(call: dict) -> Any:
        if call["path"] == f"/projects/nodes/{pid}":
            return {"id": pid, "name": "Launch", "kind": "project"}
        return answer

    calls = fake_gateway(monkeypatch, responder)
    assert await skill_projects.project_history(pid) == inbox.HISTORY_OFF
    answer = {
        "created_by": {"address": LEAD, "name": "Priya Rao"},
        "created_at": "2026-11-03T09:00:00+00:00", "lead": None,
        "rows": [{"id": "r1", "at": "2026-11-04T09:00:00+00:00",
                  "by": {"address": GONE, "name": None}, "via": "chat",
                  "text": "Renamed the project",
                  "changes": [{"label": "Name", "old": "Launch", "new": None}]}],
        "next": "abc",
    }
    out = await skill_projects.project_history(pid, limit=1)
    assert "Priya Rao" in out and "no lead" in out and GONE in out
    assert "in chat" in out and "→ empty" in out and "before=abc" in out
    assert writes(calls) == []
    assert inbox.HISTORY_PAGE_MAX == _h().MAX_PAGE
    # The words of a person go to the model inside the data fence.
    assert inbox.data("Launch") in out and inbox.data("Renamed the project") in out


# ═══════════════════════════════════════════════════════════════════════════
# R8
# ═══════════════════════════════════════════════════════════════════════════


def _project(seeder: Any, name: str, *, grants: tuple[str, ...] = (), parent: str | None = None,
             lead: str | None = None, personal: str | None = None, kind: str = "project",
             archived: bool = False) -> str:
    pid = str(seeder.one(
        "INSERT INTO pm_projects (name, status, source, created_by, organization_id, timezone,"
        " parent_project_id, owns_statuses, lead, personal_owner, kind, archived_at) VALUES"
        " (:n, 'active', 'manual', :m, CAST(:o AS uuid), 'Asia/Kolkata', CAST(:p AS uuid),"
        " CAST(:own AS boolean), :lead, :po, :kind,"
        " CASE WHEN CAST(:arch AS boolean) THEN now() END) RETURNING id",
        n=name, m=personal or LEAD, o=seeder.org, p=parent, own=parent is None, lead=lead,
        po=personal, kind=kind, arch=archived))
    for subject in grants:
        seeder.one("INSERT INTO pm_project_grants (project_id, subject, created_by,"
                   " organization_id) VALUES (CAST(:p AS uuid), :s, :a, CAST(:o AS uuid))"
                   " RETURNING project_id", p=pid, s=subject, a=w.OWNER, o=seeder.org)
    return pid


def _row(seeder: Any, project: str, body: str | None = None, *, by: str = LEAD,
         kind: str = "system", meta: dict[str, Any] | None = None,
         at: str = "2026-11-10T10:00:00+00:00", deleted: bool = False,
         task: str | None = None) -> str:
    return str(seeder.one(
        "INSERT INTO pm_activities (project_id, task_id, type, body, meta, created_by,"
        " created_at, organization_id, deleted_at) VALUES (CAST(:p AS uuid),"
        " CAST(:t AS uuid), :k, :b, CAST(:m AS jsonb), :by, CAST(:at AS timestamptz),"
        " CAST(:o AS uuid), CASE WHEN CAST(:del AS boolean) THEN now() END) RETURNING id",
        p=project, t=task, k=kind, b=body, m=json.dumps(meta or {}), by=by, at=at,
        o=seeder.org, **{"del": deleted}))


@pytest.fixture(scope="module")
def world():
    """A private promoted catalog: three members in org A, one in org B."""
    if not w._URL:
        pytest.skip("TENANT_LADDER_DATABASE_URL unset")
    admin_url = make_url(w._URL)
    dedicated = f"{admin_url.database}_log1hist"
    w._clone_promoted_database(admin_url, dedicated)
    ded_admin_url = admin_url.set(database=dedicated)
    eng = create_engine(ded_admin_url, future=True)
    with create_engine(ded_admin_url, isolation_level="AUTOCOMMIT").connect() as c:
        c.execute(text(
            f"DO $$ BEGIN IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname='{_APP_ROLE}')"
            f" THEN CREATE ROLE {_APP_ROLE} LOGIN; END IF; END $$;"))
        alter_role(c, f"ALTER ROLE {_APP_ROLE} WITH LOGIN PASSWORD '{_APP_PW}' "
                       "NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS INHERIT")
        c.execute(text(f'GRANT CONNECT ON DATABASE "{dedicated}" TO {_APP_ROLE}'))
        c.execute(text(f"GRANT USAGE ON SCHEMA public TO {_APP_ROLE}"))
        c.execute(text("GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES "
                       f"IN SCHEMA public TO {_APP_ROLE}"))
        c.execute(text(f"GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO {_APP_ROLE}"))

    org_a, org_b = str(uuid.uuid4()), str(uuid.uuid4())
    with eng.begin() as c:
        for oid, slug in ((org_a, "log1a"), (org_b, "log1b")):
            c.execute(text("INSERT INTO organization (id, slug, display_name) "
                           "VALUES (:id, :s, :s)"), {"id": oid, "s": slug})
    a = w._Seeder(eng, org_a)
    a.member(LEAD, ["feature:projects"])
    a.member(VIEWER, ["feature:projects"])
    a.member(ADMIN, ["feature:projects", "data:org:read", "projects:settings:write"])
    for email, name in ((LEAD, "Priya Rao"), (VIEWER, "Sam Lee")):
        # A trigger made each row with the address as the name. ADMIN keeps it.
        a.one("UPDATE people SET name = :n WHERE lower(email) = :e RETURNING id",
              n=name, e=email)
    a.one("INSERT INTO org_group (organization_id, slug, display_name) VALUES"
          " (CAST(:o AS uuid), 'ops', 'Operations') RETURNING id", o=org_a)
    b = w._Seeder(eng, org_b)
    b.member(BOB, ["feature:projects"])

    world_ = SimpleNamespace(
        admin=eng, org=org_a, seeder=a, c={}, tok={},
        app_dsn=admin_url.set(
            database=dedicated, username=_APP_ROLE, password=_APP_PW,
        ).render_as_string(hide_password=False))
    # VIEWER sees `team` by its own grant, and not the space above it.
    world_.space = _project(a, NEW_PARENT, grants=(LEAD,))
    world_.team = _project(a, "Launch", parent=world_.space, grants=(VIEWER,), lead=LEAD)
    world_.pages = _project(a, "Pages", parent=world_.space)
    world_.words = _project(a, "Words", parent=world_.space, grants=(VIEWER,))
    world_.filed = _project(a, "Filed", parent=world_.space, archived=True)
    world_.empty = _project(a, "Empty", parent=world_.space, lead=GONE)
    world_.mine = _project(a, "Lead's own", personal=LEAD, grants=(LEAD,))
    world_.space_b = _project(b, "Bob space", grants=(BOB,))
    yield world_

    eng.dispose()
    w._drop_database(admin_url, dedicated)


redis_fake = tw.redis_fake
live_app = tw.live_app


@pytest.fixture
def live(live_app):
    """No agent signs here, so the warm-up request of ``tw.live`` has no use."""
    return live_app


async def _as(world, who: str, method: str, path: str,
              body: dict[str, Any] | None = None) -> httpx.Response:
    return await d._person(world, who, method, path, body)


async def _read(world, who: str, project: str, query: str = "") -> dict[str, Any]:
    r = await _as(world, who, "GET", f"/projects/nodes/{project}/history{query}")
    assert r.status_code == 200, r.text
    return r.json()


class TestTheRoute:
    pytestmark = _DB_GATE

    async def test_the_answer_has_the_keys_of_the_spec_and_no_other(self, live):
        """Criteria 1 and 4. The real PATCH writes the first two rows."""
        path = f"/projects/nodes/{live.team}"
        for change in ({"name": "Launch 2027"}, {"lead": VIEWER}):
            r = await _as(live, ADMIN, "PATCH", path, change)
            assert r.status_code == 200, r.text
        got = await _read(live, VIEWER, live.team)
        assert set(got) == {"created_by", "created_at", "lead", "rows", "next"}
        assert got["created_by"] == {"address": LEAD, "name": "Priya Rao"}
        assert got["lead"] == {"address": VIEWER, "name": "Sam Lee"}
        assert got["next"] is None
        for row in got["rows"]:
            assert set(row) == {"id", "at", "by", "via", "text", "changes"}
            assert set(row["by"]) == {"address", "name"}
            assert all(set(c) == {"label", "old", "new"} for c in row["changes"])
        assert [r["at"] for r in got["rows"]] == sorted(
            (r["at"] for r in got["rows"]), reverse=True), "newest first"
        said = [(r["text"], r["changes"]) for r in got["rows"][:2]]
        assert said == [
            ("Changed the lead", [{"label": "Lead", "old": "Priya Rao", "new": "Sam Lee"}]),
            ("Renamed the project", [{"label": "Name", "old": "Launch", "new": "Launch 2027"}]),
        ]
        # The directory row of ADMIN holds the address as the name: no name.
        assert got["rows"][0]["by"] == {"address": ADMIN, "name": None}

    async def test_no_other_key_of_meta_leaves(self, live):
        """Criterion 4. Each odd key and each odd field stays in the store."""
        _row(live.seeder, live.words, kind="field_change", by="agent:coder", meta={
            "changes": [{"field": "name", "old": "A", "new": "B", "old_label": "leak-1",
                         "note": "leak-2"},
                        {"field": "sealed_reason", "old": "leak-3", "new": "leak-4"}],
            "via": "dispatch:coder", "on_behalf_of": "leak-5@x.test",
            "reverted_activity_id": "leak-6", "secret": "leak-7"})
        _row(live.seeder, live.words, "A deleted note leak-8", deleted=True)
        r = await _as(live, LEAD, "GET", f"/projects/nodes/{live.words}/history")
        assert r.status_code == 200 and "leak-" not in r.text, r.text
        row = next(x for x in r.json()["rows"] if x["via"] == "agent")
        assert row["by"] == {"address": "agent:coder", "name": "coder"}
        assert row["changes"] == [{"label": "Name", "old": "A", "new": "B"}]

    async def test_each_refusal_is_the_same_404(self, live):
        """Criterion 2, and criterion 7: another member's personal project,
        also to an admin."""
        async def ask(who: str, project: str) -> httpx.Response:
            return await _as(live, who, "GET", f"/projects/nodes/{project}/history")

        unknown = await ask(VIEWER, str(uuid.uuid4()))
        assert unknown.status_code == 404
        for who, project in (
                (VIEWER, live.pages), (VIEWER, "not-an-id"), (BOB, live.team),
                (LEAD, live.space_b), (VIEWER, live.mine), (ADMIN, live.mine)):
            r = await ask(who, project)
            assert (r.status_code, r.json()) == (404, unknown.json()), (who, project)
        assert (await ask(LEAD, live.mine)).status_code == 200, "the owner sees their own"

    async def test_with_the_flag_off_nothing_shows(self, live, monkeypatch):
        """Criteria 2 and 8. The tree of a dark org holds no key, so the app
        draws no line and no menu entry."""
        from acb_common import get_settings

        r = await _as(live, LEAD, "GET", "/projects/tree")
        assert r.json()["history"] is True
        monkeypatch.setattr(get_settings(), "projects_history_orgs", "", raising=False)
        r = await _as(live, LEAD, "GET", f"/projects/nodes/{live.team}/history")
        assert r.status_code == 404 and r.json()["detail"] == _h().HISTORY_OFF
        r = await _as(live, LEAD, "GET", "/projects/tree")
        assert r.status_code == 200 and "history" not in r.json()

    async def test_a_move_names_no_parent(self, live):
        """Criterion 3. An old row holds the parent with its id and labels."""
        project = _project(live.seeder, "Moved", parent=live.space, grants=(VIEWER,))
        old, new = str(uuid.uuid4()), live.space
        _row(live.seeder, project, kind="field_change", meta={"changes": [
            {"field": "parent_project_id", "old": old, "new": new,
             "old_label": OLD_PARENT, "new_label": NEW_PARENT}]})
        _row(live.seeder, project, "Project moved; 2 task(s) changed status")
        for who in (VIEWER, LEAD):
            r = await _as(live, who, "GET", f"/projects/nodes/{project}/history")
            assert r.status_code == 200, r.text
            for leak in (old, new, OLD_PARENT, NEW_PARENT):
                assert leak not in r.text, (who, leak)
            assert [(x["text"], x["changes"]) for x in r.json()["rows"]] == [
                ("Moved the project", []), ("Moved the project", [])]

    async def test_the_words_show_names_and_no_raw_subject(self, live):
        project = _project(live.seeder, "Shared", parent=live.space)
        for body in (f"Granted to {VIEWER} as a project admin", "Granted to group:ops",
                     "Granted to org", f"Revoked {GONE}",
                     "Made from the template 'Hidden deal template'"):
            _row(live.seeder, project, body)
        r = await _as(live, LEAD, "GET", f"/projects/nodes/{project}/history")
        assert [x["text"] for x in r.json()["rows"]] == [
            "Made the project from a template",
            "Stopped sharing the project with gone",
            "Shared the project with everyone in the company",
            "Shared the project with Operations",
            "Shared the project with Sam Lee as a project admin",
        ]
        for leak in ("group:ops", VIEWER, GONE, "Hidden deal"):
            assert leak not in r.text, leak

    async def test_pages_neither_repeat_nor_skip_rows_of_one_moment(self, live):
        """Criteria 5 and 6. 120 rows of one time, as one transaction gives."""
        made = [_row(live.seeder, live.pages, f"Granted to p{n}@x.test") for n in range(120)]
        first = await _read(live, LEAD, live.pages)
        assert len(first["rows"]) == 50, "the default page"
        assert len((await _read(live, LEAD, live.pages, "?limit=100"))["rows"]) == 100
        r = await _as(live, LEAD, "GET", f"/projects/nodes/{live.pages}/history?limit=101")
        assert r.status_code == 422
        seen: list[str] = []
        query = "?limit=7"
        for _ in range(40):
            page = await _read(live, LEAD, live.pages, query)
            seen += [x["id"] for x in page["rows"]]
            if page["next"] is None:
                break
            query = f"?limit=7&before={page['next']}"
        assert seen == made[::-1]
        for bad in ("nope", "%00", "W10", "WyJ4IiwgMV0"):
            r = await _as(live, LEAD, "GET",
                          f"/projects/nodes/{live.pages}/history?before={bad}")
            assert r.status_code == 422, (bad, r.text)

    async def test_an_archived_and_an_empty_project_answer(self, live):
        """Criterion 6."""
        _row(live.seeder, live.filed, "Project 'Filed' archived")
        got = await _read(live, LEAD, live.filed)
        assert [x["text"] for x in got["rows"]] == ["Archived the project"]
        got = await _read(live, LEAD, live.empty)
        assert got["rows"] == [] and got["next"] is None
        # A lead who left the directory: the address, and no name.
        assert got["lead"] == {"address": GONE, "name": None}

    async def test_a_row_of_a_task_never_shows(self, live):
        """The task timeline owns the rows of a task, also one that names its
        project too."""
        seeder = live.seeder
        status = seeder.status(live.empty, "To do", "todo", 1)
        task = seeder.task(live.empty, status, "One task")
        _row(seeder, live.empty, "Captured", task=str(task))
        assert (await _read(live, LEAD, live.empty))["rows"] == []
