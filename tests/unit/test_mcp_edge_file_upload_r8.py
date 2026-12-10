"""FORGE-W6 — ``attach_task_file`` on a real database, through branch 0 (R8).

Spec: ``project-docs/specs/metorite_forge.md`` §11.7.

**R8.** The real edge app takes a real token from the real store. The tool
gives a link, the upload door spends it, and the door signs ONE write. Branch 0
of the REAL gateway app admits it as the member, and the route runs as a
NON-privileged role on a promoted catalog of its own, so FORCE RLS binds every
read and write.

Organization A holds MEMBER, two connections of ``projects:write`` and two
projects. Organization B holds MEMBER_B, a connection and a task.

``test_mcp_edge_file_upload.py`` holds the door itself, with a fake gateway.
The gate is ``TENANT_LADDER_DATABASE_URL``. A skip is not a pass. Run::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_mcp_edge_file_upload_r8.py -v -rs

**The mutations (R7).**

* G1. ``attachments._agent_type``: return *mime* for an agent.
  ``test_g1_the_gateway_refuses_a_file_outside_the_list``.
* G2. ``agent_upload_link.take``: ``get`` in place of ``getdel``, and
  ``tools.attach_sent_file`` with no claim.
  ``test_g2_two_uploads_of_one_link_make_one_row``.
* G3. ``file_upload._serve``: no ``read_live_connection``, and a stale caller.
  ``test_g3_a_revoke_after_the_link_stops_the_upload`` stays green, because
  branch 0 refuses too. That is the point: the edge check is the first wall.
"""
from __future__ import annotations

import asyncio
import contextlib
import os
import shutil
import tempfile
import uuid
from types import SimpleNamespace
from typing import Any

import httpx
import pytest

from tests.unit.r8_roles import alter_role

pytest.importorskip("sqlalchemy")

from acb_auth import agent_oauth, agent_signing, agent_tokens
from acb_auth.access import invalidate as invalidate_access
from acb_common import get_settings
from agent_edge import app as edge_app_module
from agent_edge import file_upload, gateway_client, tools
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from tests.unit import test_mcp_edge_task_writes as tw
from tests.unit import test_mcp_edge_writes as w
from tests.unit import test_mcp_upload_image_tenant_r8 as tenant
from tests.unit.test_h3_rls_promotion_rehearsal import _clone_promoted_database
from tests.unit.test_mcp_edge_file_upload import LINK_RE, PDF, _Redis, _zip

pytestmark = w._DB_GATE

_APP_ROLE = "acb_app_forgew6"
_APP_PW = "forgew6_scratch_pw"
BUDGET = 10 * 1024 * 1024


@pytest.fixture
def redis_fake(monkeypatch) -> _Redis:
    from acb_common import tenant_redis
    from acb_common.tenant_redis import TenantRedis

    fake = _Redis()
    monkeypatch.setattr(tenant_redis, "get_tenant_redis", lambda **_: TenantRedis(fake))
    return fake


@pytest.fixture(scope="module")
def world():
    """A private promoted catalog and two tenants."""
    if not w._URL:
        pytest.skip("TENANT_LADDER_DATABASE_URL unset")
    admin_url = make_url(w._URL)
    dedicated = f"{admin_url.database}_forgew6"
    _clone_promoted_database(admin_url, dedicated)
    eng = create_engine(admin_url.set(database=dedicated), future=True)
    with create_engine(admin_url.set(database=dedicated),
                       isolation_level="AUTOCOMMIT").connect() as c:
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

    org, org_b = str(uuid.uuid4()), str(uuid.uuid4())
    with eng.begin() as c:
        for oid, slug in ((org, "forgew6"), (org_b, "forgew6-other")):
            c.execute(text("INSERT INTO organization (id, slug, display_name) "
                           "VALUES (:id, :s, :s)"), {"id": oid, "s": slug})
    store = tempfile.mkdtemp(prefix="forgew6-store-")
    a = w._Seeder(eng, org)
    a.number = 700_000
    a.member(w.MEMBER, ["feature:projects"])
    team, other = a.project("Team", in_space=True), a.project("Other", in_space=True)
    todo, other_todo = a.status(team, "To do", "todo", 0), a.status(other, "To do", "todo", 0)
    t = {key: a.task(team, todo, key)
         for key in ("mine", "twice", "race", "keys", "full", "gone", "narrow", "plain",
                     "flag", "direct", "day", "image")}
    t["other"] = a.task(other, other_todo, "other")
    b = w._Seeder(eng, org_b)
    b.number = 800_000
    b.member(tenant.MEMBER_B, ["feature:projects"])
    theirs = b.project("Theirs", in_space=True)
    b.one("INSERT INTO pm_project_grants (project_id, subject, created_by, organization_id)"
          " VALUES (CAST(:p AS uuid), :s, :a, CAST(:o AS uuid)) RETURNING project_id",
          p=theirs, s=tenant.MEMBER_B, a=w.OWNER, o=org_b)
    theirs_todo = b.status(theirs, "To do", "todo", 0)
    t["theirs"] = b.task(theirs, theirs_todo, "theirs")
    t["theirs_day"] = b.task(theirs, theirs_todo, "theirs_day")

    made = SimpleNamespace(admin=eng, org=org, org_b=org_b, seeder=a, c={}, tok={}, t=t,
                           store=store, team=team, other=other)
    for name in ("write", "spare"):
        made.c[name], made.tok[name] = a.connection(
            scopes=("projects:read", "projects:write"))
    made.c["b"], made.tok["b"] = tenant._connection_b(b)
    made.app_dsn = admin_url.set(
        database=dedicated, username=_APP_ROLE, password=_APP_PW,
    ).render_as_string(hide_password=False)
    yield made

    eng.dispose()
    w._drop_database(admin_url, dedicated)
    shutil.rmtree(store, ignore_errors=True)


live_app = tenant.live_app


@pytest.fixture
async def live(live_app, monkeypatch):
    """The real gateway, the files flag on and the images flag off."""
    monkeypatch.setattr(get_settings(), "mcp_image_upload_orgs", "")
    monkeypatch.setattr(get_settings(), "mcp_file_upload_orgs", "*")
    if not getattr(live_app, "warmed", False):
        r = await tw._send(live_app, "GET", "/projects/tree")
        assert r.status_code == 200, r.text
        live_app.warmed = True
    return live_app


def _args(world, task: str, data: bytes = PDF, *, name: str = "report.pdf",
          key: str | None = None) -> dict[str, Any]:
    return {"task_id": world.t[task], "filename": name, "size_bytes": len(data),
            "idempotency_key": key or f"w6-{uuid.uuid4().hex[:16]}"}


async def _ask(world, task: str, data: bytes = PDF, *, who: str = "write",
               **kw: Any) -> dict[str, Any]:
    return await tw._mcp(world, who, "attach_task_file", _args(world, task, data, **kw))


async def _link(world, task: str, data: bytes = PDF, **kw: Any) -> str:
    made = await _ask(world, task, data, **kw)
    assert made["isError"] is False, made
    found = LINK_RE.search(made["structuredContent"]["upload"]["curl"])
    assert found
    return found.group(0)


async def _post(link: str, data: bytes) -> httpx.Response:
    async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=edge_app_module.create_app()),
            base_url=w.ISSUER) as client:
        return await client.post(file_upload.PATH, content=data,
                                 headers={"authorization": f"Bearer {link}"})


async def _send(world, link: str, data: bytes = PDF) -> httpx.Response:
    return await tw._in_scope(world, lambda: _post(link, data))


def _error(r: httpx.Response) -> tuple[int, str]:
    return r.status_code, r.json().get("error")


def _files(world, task: str) -> list[Any]:
    with world.admin.begin() as c:
        return c.execute(text(
            "SELECT a.id, a.name, a.mime, a.size_bytes, a.path, a.user_id, a.organization_id"
            "  FROM pm_task_attachments ta JOIN attachments a ON a.id = ta.attachment_id"
            " WHERE ta.task_id = CAST(:t AS uuid) ORDER BY ta.created_at"),
            {"t": world.t[task]}).fetchall()


@contextlib.contextmanager
def _changed(world, sql: str, undo: str, **params: Any):
    """One admin change for a block, and its undo."""
    with world.admin.begin() as c:
        assert c.execute(text(sql), params).rowcount, sql
    invalidate_access()
    try:
        yield
    finally:
        with world.admin.begin() as c:
            c.execute(text(undo), params)
        invalidate_access()


class TestAFileLands:

    async def test_a_pdf_lands_as_a_normal_attachment(self, live):
        link = await _link(live, "mine")
        r = await _send(live, link)
        assert r.status_code == 200, r.text
        (row,) = _files(live, "mine")
        assert (str(row.id), row.name, row.mime, row.size_bytes, row.user_id,
                str(row.organization_id)) == (
            r.json()["attachment_id"], "report.pdf", "application/pdf", len(PDF), w.MEMBER,
            live.org)
        with open(row.path, "rb") as fh:
            assert fh.read() == PDF
        assert os.path.dirname(row.path) == live.store

    async def test_the_timeline_shows_the_member_through_the_agent(self, live):
        r = await _send(live, await _link(live, "plain"))
        assert r.status_code == 200, r.text
        with live.admin.begin() as c:
            rows = c.execute(text(
                "SELECT body, created_by, meta FROM pm_activities"
                " WHERE task_id = CAST(:t AS uuid) AND type = 'attachment'"),
                {"t": live.t["plain"]}).fetchall()
        (row,) = rows
        assert (row.body, row.created_by) == ("Attached report.pdf", w.MEMBER)
        assert row.meta["via"] == w.R8_VIA
        assert row.meta["attachment_id"] == r.json()["attachment_id"]
        assert "mul_" not in str(row.meta)

    async def test_a_person_reads_it_and_the_server_serves_it_safely(self, live):
        zipped = _zip()
        r = await _send(live, await _link(live, "gone", zipped, name="notes.docx"), zipped)
        assert r.status_code == 200, r.text
        aid = r.json()["attachment_id"]
        served = await tenant._person(live, "GET", f"/projects/attachments/{aid}/notes.docx")
        assert served.status_code == 200 and served.content == zipped
        assert served.headers["x-content-type-options"] == "nosniff"
        assert served.headers["content-disposition"].startswith("attachment")

    async def test_the_same_key_gives_the_first_file(self, live):
        key = f"w6-{uuid.uuid4().hex[:16]}"
        r = await _send(live, await _link(live, "keys", key=key))
        assert r.status_code == 200, r.text
        again = (await _ask(live, "keys", key=key))["structuredContent"]
        assert again["created"] is False and again["upload"] is None
        assert again["attachment"]["attachment_id"] == r.json()["attachment_id"]
        assert len(_files(live, "keys")) == 1


class TestOneUse:

    async def test_g2_two_uploads_of_one_link_make_one_row(self, live, monkeypatch):
        """Two slots, so the spend alone decides."""
        monkeypatch.setattr(file_upload, "UPLOADS_PER_CONNECTION", 2)
        link = await _link(live, "race")

        async def both() -> list[httpx.Response]:
            return list(await asyncio.gather(_post(link, PDF), _post(link, PDF)))
        answers = await tw._in_scope(live, both)
        assert sorted(r.status_code for r in answers) == [200, 404], [r.text for r in answers]
        assert len(_files(live, "race")) == 1

    async def test_a_second_use_makes_no_row(self, live):
        link = await _link(live, "twice")
        assert (await _send(live, link)).status_code == 200
        assert _error(await _send(live, link)) == (404, file_upload.TEXT_LINK_BAD)
        assert len(_files(live, "twice")) == 1


class TestTheRightsAtTheUpload:
    """Each change comes AFTER the link. The link carries no right."""

    async def test_g3_a_revoke_after_the_link_stops_the_upload(self, live):
        cid, raw = live.seeder.connection(scopes=("projects:read", "projects:write"))
        live.c["revoked"], live.tok["revoked"] = cid, raw
        link = await _link(live, "narrow", who="revoked")
        with live.admin.begin() as c:
            c.execute(text("UPDATE agent_connection SET revoked_at = now()"
                           " WHERE id = CAST(:c AS uuid)"), {"c": cid})
        assert _error(await _send(live, link)) == (403, file_upload.TEXT_CONNECTION_OFF)
        assert _files(live, "narrow") == []

    async def test_branch_0_refuses_a_revoked_connection_when_the_edge_does_not(
            self, live, monkeypatch):
        """The second wall: the edge believes a stale row."""
        cid, raw = live.seeder.connection(scopes=("projects:read", "projects:write"))
        live.c["stale"], live.tok["stale"] = cid, raw
        link = await _link(live, "narrow", who="stale")
        stale = await tw._in_scope(
            live, lambda: agent_tokens.read_live_connection(live.org, cid))
        with live.admin.begin() as c:
            c.execute(text("UPDATE agent_connection SET revoked_at = now()"
                           " WHERE id = CAST(:c AS uuid)"), {"c": cid})

        async def believe(organization_id: str, connection_id: str):
            return stale
        # The gateway runs in this process too, so only the edge may believe it.
        monkeypatch.setattr(file_upload, "agent_tokens", SimpleNamespace(
            read_live_connection=believe, TokenLookup=agent_tokens.TokenLookup,
            ACCESS=agent_tokens.ACCESS))
        assert _error(await _send(live, link)) == (403, file_upload.TEXT_CONNECTION_OFF)
        assert _files(live, "narrow") == []

    async def test_a_connection_that_lost_its_write_scope_is_refused(self, live):
        link = await _link(live, "narrow")
        with _changed(live, "UPDATE agent_connection SET scopes = ARRAY['projects:read']"
                            " WHERE id = CAST(:c AS uuid)",
                      "UPDATE agent_connection SET scopes ="
                      " ARRAY['projects:read','projects:write'] WHERE id = CAST(:c AS uuid)",
                      c=live.c["write"]):
            assert _error(await _send(live, link)) == (403, file_upload.TEXT_CONNECTION_OFF)
        assert _files(live, "narrow") == []

    async def test_a_pin_that_leaves_the_task_out_is_refused(self, live):
        link = await _link(live, "narrow")
        with _changed(live, "UPDATE agent_connection SET pinned_projects ="
                            " ARRAY[CAST(:p AS uuid)] WHERE id = CAST(:c AS uuid)",
                      "UPDATE agent_connection SET pinned_projects = '{}'"
                      " WHERE id = CAST(:c AS uuid)",
                      c=live.c["write"], p=live.other):
            assert _error(await _send(live, link)) == (400, tools.TEXT_TASK_NOT_FOUND)
        assert _files(live, "narrow") == []

    async def test_a_left_out_project_is_refused(self, live):
        link = await _link(live, "narrow")
        with _changed(live, "UPDATE agent_connection SET left_out_projects ="
                            " ARRAY[CAST(:p AS uuid)] WHERE id = CAST(:c AS uuid)",
                      "UPDATE agent_connection SET left_out_projects = '{}'"
                      " WHERE id = CAST(:c AS uuid)",
                      c=live.c["write"], p=live.team):
            assert _error(await _send(live, link)) == (400, tools.TEXT_TASK_NOT_FOUND)
        assert _files(live, "narrow") == []

    async def test_a_member_that_lost_the_project_is_refused(self, live):
        link = await _link(live, "narrow")
        with _changed(live, "UPDATE pm_project_grants SET subject = 'nobody@x.test'"
                            " WHERE project_id = CAST(:p AS uuid) AND subject = :m",
                      "UPDATE pm_project_grants SET subject = :m"
                      " WHERE project_id = CAST(:p AS uuid) AND subject = 'nobody@x.test'",
                      p=live.team, m=w.MEMBER), _changed(
                live, "UPDATE pm_project_grants SET subject = 'nobody@x.test'"
                      " WHERE project_id = CAST(:p AS uuid) AND subject = :m",
                "UPDATE pm_project_grants SET subject = :m"
                " WHERE project_id = CAST(:p AS uuid) AND subject = 'nobody@x.test'",
                p=live.seeder.root(live.team), m=w.MEMBER):
            assert _error(await _send(live, link)) == (400, tools.TEXT_TASK_NOT_FOUND)
        assert _files(live, "narrow") == []

    async def test_an_archived_project_is_refused(self, live):
        link = await _link(live, "narrow")
        with _changed(live, "UPDATE pm_projects SET archived_at = now()"
                            " WHERE id = CAST(:p AS uuid)",
                      "UPDATE pm_projects SET archived_at = NULL WHERE id = CAST(:p AS uuid)",
                      p=live.team):
            assert _error(await _send(live, link)) == (400, tools.TEXT_PROJECT_ARCHIVED)
        assert _files(live, "narrow") == []

    async def test_the_member_whose_seat_ended_is_refused(self, live):
        link = await _link(live, "narrow")
        with _changed(live, "UPDATE org_membership SET status = 'suspended'"
                            " WHERE organization_id = CAST(:o AS uuid) AND user_id ="
                            " (SELECT id FROM user_identity WHERE email = :m)",
                      "UPDATE org_membership SET status = 'active'"
                      " WHERE organization_id = CAST(:o AS uuid) AND user_id ="
                      " (SELECT id FROM user_identity WHERE email = :m)",
                      o=live.org, m=w.MEMBER):
            assert _error(await _send(live, link)) == (403, file_upload.TEXT_CONNECTION_OFF)
        assert _files(live, "narrow") == []


class TestTheOtherOrganization:

    async def test_org_b_gets_no_link_to_a_task_of_org_a(self, live):
        result = await _ask(live, "mine", who="b")
        assert result["isError"] is True
        assert result["content"][0]["text"] == tools.TEXT_TASK_NOT_FOUND

    async def test_a_link_to_a_task_of_org_a_never_lands_for_org_b(self, live):
        """The edge gives B a link to a task of A, as if its early read failed
        open. Branch 0 and FORCE RLS still refuse the file."""
        from acb_auth import agent_upload_link as links

        before = len(_files(live, "mine"))
        ticket = links.Ticket(
            connection_id=live.c["b"], session=None, task_id=live.t["mine"],
            filename="report.pdf", size_bytes=len(PDF), sha256=None, key_digest="0" * 64,
            fingerprint="1" * 64)
        link = links.new_link(tw.KEY, live.org_b, live.c["b"])
        assert await links.keep(live.org_b, link, ticket)
        assert _error(await _send(live, link)) == (400, tools.TEXT_TASK_NOT_FOUND)
        assert len(_files(live, "mine")) == before

    async def test_a_connection_of_org_a_under_org_b_is_no_connection(self, live):
        from acb_auth import agent_upload_link as links

        ticket = links.Ticket(
            connection_id=live.c["write"], session=None, task_id=live.t["theirs"],
            filename="report.pdf", size_bytes=len(PDF), sha256=None, key_digest="2" * 64,
            fingerprint="3" * 64)
        link = links.new_link(tw.KEY, live.org_b, live.c["write"])
        assert await links.keep(live.org_b, link, ticket)
        assert _error(await _send(live, link)) == (403, file_upload.TEXT_CONNECTION_OFF)
        assert _files(live, "theirs") == []

    async def test_org_b_attaches_to_its_own_task(self, live):
        r = await _send(live, await _link(live, "theirs", who="b"))
        assert r.status_code == 200, r.text
        (row,) = _files(live, "theirs")
        assert str(row.organization_id) == live.org_b


class TestTheBudgetAndTheFlag:

    async def test_the_budget_of_a_task_holds_to_the_byte(self, live):
        big = b"%PDF-" + b"x" * (BUDGET - 5 - 100)
        assert (await _send(live, await _link(live, "full", big), big)).status_code == 200
        over = b"%PDF-" + b"x" * 96
        assert _error(await _send(live, await _link(live, "full", over), over)) == (
            400, tools.TEXT_FILE_BUDGET)
        fits = b"%PDF-" + b"x" * 95
        assert (await _send(live, await _link(live, "full", fits), fits)).status_code == 200
        assert sum(r.size_bytes for r in _files(live, "full")) == BUDGET

    async def test_p3_the_day_of_an_organization_bounds_its_agents_only(
            self, live, monkeypatch):
        """Mutation: drop the ``_agent_day_refusal`` call of ``attach_file``."""
        from acb_auth import agent_upload_link as links

        from gateway.routes.projects import attachments

        folder, writes = attachments._storage_dir, []
        monkeypatch.setattr(attachments, "_storage_dir",
                            lambda: (writes.append(1), folder())[1])
        monkeypatch.setattr(links, "AGENT_BYTES_PER_DAY", len(PDF))
        assert (await _send(live, await _link(live, "day"))).status_code == 200
        assert len(writes) == 1
        assert _error(await _send(live, await _link(live, "day"))) == (
            429, tools.TEXT_FILE_DAY)
        # No row, and the route never asked for the folder of the files.
        assert len(_files(live, "day")) == 1 and len(writes) == 1
        # Another organization has its own day, and a person has none.
        assert (await _send(live, await _link(live, "theirs_day", who="b"))).status_code == 200
        r = await tenant._person(
            live, "POST", f"/projects/tasks/{live.t['day']}/attachments",
            files={"file": ("spec.pdf", PDF, "application/pdf")})
        assert r.status_code == 201, r.text

    async def test_p3_no_count_means_no_file(self, live, monkeypatch):
        from acb_auth import agent_upload_link as links

        link = await _link(live, "flag")

        async def down(*_a: Any) -> bool:
            raise links.StoreUnavailable()
        monkeypatch.setattr(links, "spend_bytes", down)
        assert _error(await _send(live, link)) == (503, tools.TEXT_BUSY)
        assert _files(live, "flag") == []

    async def test_p3_the_image_flag_alone_meets_no_daily_limit(self, live, monkeypatch):
        """The image flag on, the file flag off and no store for the count:
        the image lands as before FORGE-W6."""
        from acb_auth import agent_upload_link as links

        async def down(*_a: Any) -> bool:
            raise links.StoreUnavailable()
        monkeypatch.setattr(links, "spend_bytes", down)
        monkeypatch.setattr(get_settings(), "mcp_image_upload_orgs", "*")
        monkeypatch.setattr(get_settings(), "mcp_file_upload_orgs", "")
        result = await tenant._upload(live, "image", tenant.TINY_PNG)
        assert result["isError"] is False, result
        assert len(_files(live, "image")) == 1

    async def test_the_gateway_reads_the_flag_itself(self, live, monkeypatch):
        """The edge believes that the flag is on, and the gateway does not."""
        link = await _link(live, "flag")
        monkeypatch.setattr(get_settings(), "mcp_file_upload_orgs", live.org_b)
        monkeypatch.setattr(file_upload, "agent_oauth", SimpleNamespace(
            file_upload_any=lambda: True, file_upload_allowed=lambda _o: True,
            writes_enabled=lambda: True,
            AGENT_FILE_MAX_BYTES=agent_oauth.AGENT_FILE_MAX_BYTES))
        assert _error(await _send(live, link)) == (400, tools.TEXT_FILES_OFF)
        assert _files(live, "flag") == []

    @pytest.mark.parametrize("name,mime,data,status", [
        ("x.html", "text/html", b"<html><script>1</script>", 415),
        ("x.svg", "image/svg+xml", tenant.SVG, 415),
        ("x.exe", "application/pdf", PDF, 400),
        ("x.pdf", "application/pdf", b"<html>", 415),
        ("x.js", "text/plain", b"alert(1)", 415),
    ])
    async def test_g1_the_gateway_refuses_a_file_outside_the_list(
            self, live, name, mime, data, status):
        """A signed write with no edge rule before it."""
        from gateway.main import app as gateway_app

        path = f"/projects/tasks/{live.t['direct']}/attachments"
        body, kind = gateway_client._form(name, data, mime)
        headers = agent_signing.signed_headers(
            tw.KEY, organization_id=live.org, connection_id=live.c["write"],
            actor_via=tw.R8_VIA, method="POST", path=path, query="", body=body)

        async def go() -> httpx.Response:
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=gateway_app),
                                         base_url="http://gateway.test") as client:
                return await client.post(path, content=body,
                                         headers={**headers, "Content-Type": kind})
        r = await tw._in_scope(live, go)
        assert r.status_code == status, r.text
        assert _files(live, "direct") == []
