"""WS-60 AM-10 — a chat's files outlive the chat (D162.8, task 6041).

Spec: ``project-docs/specs/artifact_management.md`` §7.3 and §11 AM-10.
Owner, 2026-11-02: "we should be able to delete a session chat without
deleting its generated files".

With the artifact registry on, a chat delete moves the chat's files to the
kept folder of the store, ``outputs/.kept/<uuid>/``, and keeps their registry
rows. The one reader of a kept file is ``GET /artifacts/{id}/content``. With the
registry off, the delete purges as before (H-227).

**The failure table.** Never lose a byte: after each row, the owner reads every
file from the chat or from the kept folder.

== =========================================== =================================
#  What fails, and when                        Test
== =========================================== =================================
1  The store step, at any statement            ``test_a_failure_in_the_store_...``
2  The retry after row 1                       the same test
3  The disk step, after the store committed    ``test_a_failure_on_the_disk_...``
4  The request stops after the commit          the same test (``stopped``)
5  Two deletes at once                         ``test_two_deletes_at_once_...``
6  A run writes between the commit and clear   ``test_a_file_that_a_run_writes_...``
7  A run's mirror lands after the delete       ``test_a_file_after_the_delete_...``
8  Only the disk holds the bytes               ``test_bytes_that_only_the_disk_...``
9  The store holds the bytes with no row       the same test
10 A new chat takes the id at once             ``test_a_new_chat_that_takes_...``
== =========================================== =================================

**Never leak a byte.** A new chat with the id, another member and another
company get 404: ``test_a_deleted_chat_keeps_...``. A loose file whose newest
bytes another session wrote goes to nobody: ``test_a_loose_file_...``. A member
who left a live room reads nothing new: ``test_the_content_route_...``.

Mutations this suite catches (R7). Each one was run, and each turned a test red:

* ``is_other_thread_rel`` drops the kept rule;
* the purge's session clause, or the rehydrate's list, drops ``_NOT_KEPT``;
* ``purge_in_session`` drops its kept guard, for a prefix or for a path;
* ``list_artifacts`` drops ``source_deleted_at IS NULL``;
* ``_sync_purge`` drops ``purge_in_session``;
* ``_free_kept_path`` always answers the first name: a late file replaces one;
* ``chat_keep.clear`` removes a file that is not in ``safe``, or one that changed
  since the scan, or prunes nothing;
* ``_register`` does not run, or leaves a row with other bytes or in the trash;
* ``unstored`` finds nothing, the move stores nothing, or the size cap goes;
* ``chat_keep.prepare`` has no batches, or registers nothing;
* a hash runs inside a transaction, or a connection waits for the lock;
* a secret name, or a shadowed older row, is kept, or a member's upload goes;
* the late pass does not run, or ignores a new chat with the id;
* the delete drops the lock, or deletes the chat row in its own transaction;
* the new-chat door drops ``chat_keep.rescue``;
* ``_began_loose`` calls another session's bytes its own;
* a kept row keeps its old owner, or no row names the deleted chat;
* a new file on a trashed row keeps the deleted chat of it;
* the flag is off and the delete still keeps;
* the content route drops ``can_read``, the room check or the loose rule, or
  trusts an older key, or runs a page, or drops ``nosniff``.

Run::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_am10_kept_chat_files.py -v -rs
"""
from __future__ import annotations

import asyncio
import hashlib
import importlib
import os
import re
import threading
import uuid
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from sqlalchemy import text

_REPO = Path(__file__).resolve().parents[2]
_MIGRATIONS = _REPO / "infra" / "postgres"

wa = importlib.import_module("acb_skills.write_artifact")


# ═════════════════════════ hermetic ═════════════════════════════════════════


def test_no_thread_slug_can_name_the_kept_folder() -> None:
    """``instance_slug`` strips a leading dot, and the slug grammar needs a
    letter or a digit first. So no chat id gives the kept folder's name."""
    from acb_skills.agent_paths import KEPT_DIR, instance_slug, is_thread_slug, thread_slug

    assert KEPT_DIR == ".kept"
    assert not is_thread_slug(KEPT_DIR)
    assert not is_thread_slug(KEPT_DIR.upper())
    ids = [".kept", "..kept", ".kept-0000abcd", "kept", ".KEPT", "-.kept", "_.kept",
           " .kept", ".kept.", str(uuid.uuid4())]
    for raw in ids:
        assert not instance_slug(raw).startswith("."), raw
        try:
            slug = thread_slug(raw)
        except ValueError:
            continue
        assert slug.lower() != KEPT_DIR and not slug.startswith("."), raw


def test_the_two_copies_of_the_kept_prefix_agree() -> None:
    from acb_memory import blob_store
    from acb_skills import agent_paths

    assert blob_store.KEPT_PREFIX == agent_paths.KEPT_PREFIX == "outputs/.kept/"


def test_every_path_rule_refuses_a_kept_path() -> None:
    from acb_skills.agent_paths import (
        is_blocked_rel,
        is_kept_rel,
        is_other_thread_rel,
        kept_rel,
        refused_write,
        thread_slug,
    )
    from gateway.routes.workspace import _is_other_thread_path

    kid, sid = str(uuid.uuid4()), str(uuid.uuid4())
    own = thread_slug(sid)
    rel = kept_rel(kid, f"outputs/{own}/plan.md", own)
    # The one layout: the slug drops out, and a loose file keeps its head.
    assert rel == f"outputs/.kept/{kid}/outputs/plan.md"
    assert kept_rel(kid, f"inputs/{own}/a/b.pdf", own) == f"outputs/.kept/{kid}/inputs/a/b.pdf"
    assert kept_rel(kid, "outputs/plan.md", own) == f"outputs/.kept/{kid}/loose/outputs/plan.md"
    assert kept_rel(kid) == f"outputs/.kept/{kid}"
    other = thread_slug(str(uuid.uuid4()))
    assert kept_rel(kid, f"outputs/{other}/x", own) == f"outputs/.kept/{kid}/loose/outputs/{other}/x"
    assert is_kept_rel(rel) and is_kept_rel("OUTPUTS/.KEPT/x")
    assert not is_kept_rel("outputs/kept/x") and not is_kept_rel("inputs/.kept/x")
    assert is_blocked_rel(rel), "a dot dir is refused by every reader"
    for slug in (own, None):
        assert is_other_thread_rel(rel, slug), slug
        # A personal dir has no thread slug, and the kept rule still holds.
        assert _is_other_thread_path(rel, slug), slug
    assert not _is_other_thread_path("outputs/x.zip", None)
    assert refused_write(Path("."), rel, member="a@x.test", thread_id=sid)
    for bad in ("", "x", kid.upper(), "../" + kid, kid + "/x"):
        with pytest.raises(ValueError):
            kept_rel(bad, "outputs/a.md")
    with pytest.raises(ValueError):
        kept_rel(kid, rel)


def test_the_safe_prune_removes_links_and_empty_dirs_and_never_a_file(tmp_path: Path) -> None:
    from acb_skills import safe_open

    root = tmp_path / "ws"
    (root / "outputs/s/empty/deep").mkdir(parents=True)
    (root / "outputs/s/full").mkdir()
    (root / "outputs/s/full/new.md").write_bytes(b"NEW")
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "s.txt").write_bytes(b"HOST")
    linked = True
    try:
        os.symlink(outside, root / "outputs/s/link", target_is_directory=True)
    except (OSError, NotImplementedError):
        linked = False  # this box cannot make a link (a Windows dev box)
    assert safe_open.remove_empty_tree(root, "outputs/s") is False
    assert (root / "outputs/s/full/new.md").read_bytes() == b"NEW"
    assert not (root / "outputs/s/empty").exists()
    assert not linked or not os.path.lexists(root / "outputs/s/link")
    assert (outside / "s.txt").read_bytes() == b"HOST", "a link was followed"
    (root / "outputs/s/full/new.md").unlink()
    assert safe_open.remove_empty_tree(root, "outputs/s") is True
    assert not (root / "outputs/s").exists() and (root / "outputs").is_dir()
    assert safe_open.remove_empty_tree(root, "outputs/s") is True, "absent is gone"
    with pytest.raises(safe_open.UnsafePath):
        safe_open.remove_empty_tree(root, "../x")


def _migration() -> Path:
    found = [p for p in _MIGRATIONS.glob("[0-9]*_*.sql")
             if "ADD COLUMN IF NOT EXISTS source_deleted_at" in p.read_text(encoding="utf-8")]
    assert len(found) == 1, found
    return found[0]


def test_the_migration_is_found_by_content_and_is_expand_only() -> None:
    body = _migration().read_text(encoding="utf-8")
    sql = "\n".join(line for line in body.splitlines() if not line.lstrip().startswith("--"))
    assert re.search(r"ALTER TABLE artifacts ADD COLUMN IF NOT EXISTS source_title TEXT NULL;", sql)
    assert re.search(
        r"ALTER TABLE artifacts ADD COLUMN IF NOT EXISTS source_deleted_at TIMESTAMPTZ NULL;", sql)
    for word in ("DEFAULT", "DROP", "RENAME", "NOT NULL", "UPDATE ", "CREATE TABLE"):
        assert word not in sql.upper(), word
    assert "lock_timeout" in sql


async def test_the_content_route_is_dark_with_the_flag_off(monkeypatch: pytest.MonkeyPatch) -> None:
    from acb_auth import UserContext
    from acb_auth.roles import UserRole
    from acb_common import get_settings
    from fastapi import HTTPException
    from gateway.routes import artifacts as routes

    user = UserContext(email="a@x.test", role=UserRole.EMPLOYEE, organization_id=str(uuid.uuid4()))
    for flag, asked in ((False, str(uuid.uuid4())), (True, "not-a-uuid")):
        monkeypatch.setattr(get_settings(), "artifact_registry_enabled", flag)
        with pytest.raises(HTTPException) as off:
            await routes.get_artifact_content(asked, _user=user)
        assert off.value.status_code == 404


def test_a_batch_is_small_in_files_and_in_bytes() -> None:
    """A batch is one transaction, and the sync pool has three connections."""
    from acb_memory import DiskFile
    from gateway.chat_keep import _BATCH, _BATCH_BYTES, _batches

    def _sized(*sizes: int) -> list[int]:
        files = [DiskFile("a", f"outputs/{n}", "s", size, lambda: b"")
                 for n, size in enumerate(sizes)]
        batches = list(_batches(files))
        assert [f for b in batches for f in b] == files, "a file is lost or out of order"
        return [len(b) for b in batches]

    assert _sized() == []
    assert _sized(*[1] * (2 * _BATCH + 1)) == [_BATCH, _BATCH, 1]
    big = _BATCH_BYTES // 2 + 1
    assert _sized(big, big, 1, 1) == [1, 3]
    assert _sized(3 * _BATCH_BYTES, 1) == [1, 1], "one large file goes alone"


def test_the_content_route_needs_the_feature_of_the_app(monkeypatch: pytest.MonkeyPatch) -> None:
    """Through HTTP. The router's own gate stands before the route. A member
    with no ``feature:artifacts`` gets 403 for any id, so it tells nothing."""
    from acb_auth import UserContext, get_current_user
    from acb_auth.permissions import EffectiveAccess
    from acb_auth.roles import UserRole
    from acb_common import get_settings
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from gateway.routes import artifacts as routes

    monkeypatch.setattr(get_settings(), "artifact_registry_enabled", False)
    for held, status in ((frozenset(), 403), (frozenset({"feature:artifacts"}), 404)):
        app = FastAPI()
        app.include_router(routes.router)
        user = UserContext(email="a@x.test", role=UserRole.EMPLOYEE,
                           organization_id=str(uuid.uuid4()),
                           access=EffectiveAccess(is_active=True, role_granted=held))
        app.dependency_overrides[get_current_user] = lambda u=user: u
        got = TestClient(app).get(f"/artifacts/{uuid.uuid4()}/content")
        assert got.status_code == status, (held, got.text)


def test_the_header_name_holds_no_quote_line_break_or_wide_character() -> None:
    from gateway.chat_keep import stays
    from gateway.routes.artifacts import _header_name, _served

    assert _header_name('a"b\r\nc\\.md') == "abc.md"
    assert _header_name('"') == "file"
    _header_name("ಯೋಜನೆ.pdf").encode("latin-1")
    kid = str(uuid.uuid4())
    # One rule says what stays, from a path before the move or after it.
    for tail, kept in (("outputs/plan.md", True), ("outputs/.env", False),
                       ("outputs/client_secret.json", False),
                       ("inputs/Doctor credentials.pdf", True), ("inputs/.notes", True),
                       ("outputs/bad\udcff.md", False)):
        head, _, rest = tail.partition("/")
        assert stays(f"{head}/s-0000abcd/{rest}") is kept, tail
        assert stays(f"outputs/.kept/{kid}/{tail}") is kept, tail
        assert stays(f"outputs/.kept/{kid}/loose/{tail}") is kept, tail
        assert _served(f"outputs/.kept/{kid}/{tail}") is kept, tail
    # A live file keeps the rule of the chat's own file route.
    assert _served("inputs/s-0000abcd/a.pdf")
    assert not _served("inputs/s-0000abcd/Doctor credentials.pdf")


# ═════════════════════════ R8 ═══════════════════════════════════════════════

from tests.unit.test_chat_deploy_recovery import fake_redis  # noqa: E402,F401
from tests.unit.test_chat_write_under_rls import (  # noqa: E402,F401 — fixtures by name
    _ALICE,
    _BOB,
    _CAROL,
    _user,
    graph_as_app,
    members,
)
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: E402,F401
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_h201_tenant_workdirs import (  # noqa: E402
    _P,
    _S,
    _cfg,
    _Disk,
    _rows,
    _tenant_dir,
)
from tests.unit.test_h227_thread_scope import (  # noqa: E402
    _absent_for,
    _chat_and_files,
    _files,
    _history_rows,
    _make_chat,
    _seed_blob,
)


@pytest.fixture
def disk(monkeypatch: pytest.MonkeyPatch) -> Any:
    """The scratch clone root of ``test_h201_tenant_workdirs.disk``, on a SHORT
    path: a Windows dev box refuses a path of 260 characters."""
    import shutil
    import tempfile

    from acb_common import get_settings
    from gateway.routes import agent as agent_routes

    base = Path(tempfile.mkdtemp(prefix="am10")).resolve()
    settings = get_settings()
    monkeypatch.setattr(settings, "agents_clone_dir", str(base / "agents"))
    monkeypatch.setattr(settings, "custom_apps_root", str(base / "agents" / "custom_apps"))
    monkeypatch.setattr(agent_routes, "_AGENT_REGISTRY", [{"name": n} for n in (_S, _P)])
    monkeypatch.setattr(agent_routes, "_load_dynamic_agents", lambda: [])
    try:
        yield _Disk(base)
    finally:
        shutil.rmtree(base, ignore_errors=True)


@pytest.fixture
def registry_on(monkeypatch: pytest.MonkeyPatch) -> None:
    from acb_common import get_settings

    monkeypatch.setattr(get_settings(), "artifact_registry_enabled", True)


def _sid() -> str:
    return f"c-{uuid.uuid4().hex[:10]}"


def _run(disk_: Any, org: str, sid: str, member: str, call: Any, *, verified: bool = True) -> Any:
    """Await *call()* in a run of the shared agent, bound as the executor and
    the chat route bind it: the tenant dir, the run's tenant, and the run's
    VERIFIED member (H-73), so the write registers its row."""
    from acb_common import bind_run_context
    from acb_common.db import bind_tenant, release_tenant
    from orchestrator.executor import _resolve_run_workspace

    ws, key = _resolve_run_workspace(disk_.shared, _cfg(None), organization_id=org)
    run_id = f"r-{uuid.uuid4().hex[:6]}"

    async def _go() -> Any:
        token = bind_tenant(org)
        bind_run_context(run_id=run_id, thread_id=sid, agent=_S, user=member,
                         member_verified=verified)
        wa.bind_artifact_context(
            session_id=sid, agent_name=_S, run_id=run_id, workspace_root=ws,
            instance=key, member=member, gateway_url="http://127.0.0.1:9",
            gateway_token="x",
        )
        try:
            out = await call()
            rest = [t for t in asyncio.all_tasks() if t is not asyncio.current_task()]
            await asyncio.gather(*rest, return_exceptions=True)
            return out
        finally:
            release_tenant(token)

    return asyncio.run(_go())


def _scoped(promoted_: Any, org: str, call: Any) -> Any:
    """Await *call()* with the async seam on the R8 catalog and *org* bound."""
    from acb_common.db import bind_tenant, release_tenant

    from tests.unit._tenant_ladder import tenant_engine_scope

    async def _go() -> Any:
        token = bind_tenant(org)
        try:
            async with tenant_engine_scope(promoted_.app_url.render_as_string(hide_password=False)):
                return await call()
        finally:
            release_tenant(token)

    return asyncio.run(_go())


def _content(promoted_: Any, user: Any, artifact_id: str, fmt: str | None = None) -> tuple[int, bytes]:
    """``GET /artifacts/{id}/content`` as *user*: the status and the bytes."""
    from fastapi import HTTPException
    from gateway.routes import artifacts as routes

    async def _call() -> tuple[int, bytes]:
        try:
            resp = await routes.get_artifact_content(artifact_id, format_=fmt, _user=user)
        except HTTPException as exc:
            return exc.status_code, b""
        return resp.status_code, bytes(resp.body)

    return _scoped(promoted_, user.organization_id, _call)


def _listed(promoted_: Any, member: str, org: str, **kw: Any) -> set[str]:
    from acb_memory import artifacts as reg

    rows = _scoped(promoted_, org, lambda: reg.list_artifacts(member, limit=200, **kw))
    return {r["id"] for r in rows}


def _registry(promoted_: Any, org: str, session_id: str) -> list[dict]:
    with promoted_.admin_engine.connect() as c:
        rows = c.execute(text(
            "SELECT id::text AS id, path, session_id, owner_email, source_title, "
            "source_deleted_at, sha256, instance, status FROM artifacts "
            "WHERE organization_id = CAST(:o AS uuid) AND session_id = :s ORDER BY path"),
            {"o": org, "s": session_id}).fetchall()
    return [dict(r._mapping) for r in rows]


def _chat_exists(promoted_: Any, sid: str) -> bool:
    with promoted_.admin_engine.connect() as c:
        return c.execute(
            text("SELECT 1 FROM chat_session WHERE id = :s"), {"s": sid}).first() is not None


def _orphans(promoted_: Any, org: str, sid: str) -> int:
    """The active registry rows of *sid* with no bytes in the store."""
    with promoted_.admin_engine.connect() as c:
        return int(c.execute(text(
            "SELECT count(*) FROM artifacts r WHERE r.organization_id = CAST(:o AS uuid) "
            "AND r.session_id = :s AND r.status = 'active' AND NOT EXISTS ("
            "SELECT 1 FROM agent_blob b WHERE b.agent_name = r.agent_name "
            "AND b.instance = r.instance AND b.path = r.path)"),
            {"o": org, "s": sid}).scalar())


def _tail(path: str) -> str:
    """The name of a kept file below ``outputs/.kept/<uuid>/``."""
    assert path.startswith("outputs/.kept/"), path
    return "/".join(path.split("/")[3:])


def _read_all(promoted_: Any, member: str, org: str, sid: str) -> dict[str, bytes]:
    """``{tail: bytes}`` of every kept file of *sid*, through the content route."""
    out: dict[str, bytes] = {}
    for row in _registry(promoted_, org, sid):
        if not row["path"].startswith("outputs/.kept/") or row["status"] != "active":
            continue
        status, body = _content(promoted_, _user(member, org), row["id"])
        assert status == 200, row
        assert hashlib.sha256(body).hexdigest() == row["sha256"], row
        out[_tail(row["path"])] = body
    return out


def _chat_with_files(promoted_: Any, disk_: Any, client: Any, org: str, member: str,
                     sid: str, title: str) -> dict[str, tuple[str, bytes]]:
    """A chat of the shared agent with two outputs, one upload and one zip.

    Returns ``{label: (path, bytes)}``, the bytes read from the disk."""
    from acb_skills.package_artifacts import package_artifacts

    made = _make_chat(client, sid, title)
    assert made.status_code == 200, made.text
    up = client.post(f"/agent/workspace/{sid}/upload",
                     files={"files": ("brief.txt", b"THE UPLOAD")})
    assert up.status_code == 200, up.text
    files = {"upload": up.json()[0]["path"]}
    files["plan"] = _run(disk_, org, sid, member, lambda: wa.write_artifact(
        "plan.md", "# Q3 plan" + chr(10) + "the pelican flew"))["path"]
    files["data"] = _run(disk_, org, sid, member, lambda: wa.write_artifact(
        "rows.csv", "a,b" + chr(10) + "1,2"))["path"]
    zipped = _run(disk_, org, sid, member, lambda: package_artifacts(name="bundle"))
    assert "error" not in zipped, zipped
    files["zip"] = zipped["path"]
    ws = _tenant_dir(org)
    return {k: (p, (ws / p).read_bytes()) for k, p in files.items()}


#: Where the four files of :func:`_chat_with_files` lie after the delete.
def _tails(files: dict[str, tuple[str, bytes]]) -> dict[str, bytes]:
    return {f"{p.split('/')[0]}/{p.split('/', 2)[2]}": data for p, data in files.values()}


@_DB_GATE
def test_a_deleted_chat_keeps_its_files_for_its_owner_and_for_nobody_else(
    graph_as_app, disk, registry_on, fake_redis,  # noqa: F811
) -> None:
    """The done-when of AM-10: two outputs, one upload and one zip."""
    from gateway.routes.agent import _guard_run_thread

    a, b = graph_as_app.org_a, graph_as_app.org_b
    sid = _sid()
    alice = _chat_and_files(_user(_ALICE, a))
    files = _chat_with_files(graph_as_app, disk, alice, a, _ALICE, sid, "Q3 plan")
    before = {r["path"]: r["id"] for r in _registry(graph_as_app, a, sid)}
    for label in ("upload", "plan", "data"):
        assert files[label][0] in before, (label, before)
    assert files["zip"][0] not in before, "a zip is on disk only before the delete"

    gone = alice.delete(f"/chat/sessions/{sid}")
    assert gone.status_code == 204, gone.text
    assert not _chat_exists(graph_as_app, sid)
    ws = _tenant_dir(a)
    kept = _registry(graph_as_app, a, sid)
    assert len(kept) == 4, kept
    assert len({r["path"].split("/")[2] for r in kept}) == 1, "one kept folder"
    for row in kept:
        assert row["session_id"] == sid and row["owner_email"] == _ALICE, row
        assert row["source_title"] == "Q3 plan" and row["source_deleted_at"] is not None, row
        assert row["status"] == "active"
    # The same bytes and the same SHA-256, through the content route.
    assert _read_all(graph_as_app, _ALICE, a, sid) == _tails(files)
    moved = {r["id"] for r in kept}
    from acb_memory import artifacts as reg

    one = _scoped(graph_as_app, a, lambda: reg.get_artifact(kept[0]["id"], _ALICE))
    assert one["source_deleted"] is True and one["source_title"] == "Q3 plan"
    assert set(before.values()) <= moved, "a moved row keeps its id"
    for path, _data in files.values():
        assert not (ws / path).exists(), path
        assert _rows(graph_as_app, path) == [] and _history_rows(graph_as_app, path) == [], path
    assert not (ws / "outputs" / ".kept").exists(), "a kept file has no disk copy"
    for row in kept:
        # Another member, and a member of another organization, read nothing.
        assert _content(graph_as_app, _user(_BOB, a), row["id"]) == (404, b"")
        assert _content(graph_as_app, _user(_CAROL, b), row["id"]) == (404, b"")
        # The same address in another organization is another member.
        assert _content(graph_as_app, _user(_ALICE, b), row["id"]) == (404, b"")
        assert _history_rows(graph_as_app, row["path"]), row["path"]
    assert moved <= _listed(graph_as_app, _ALICE, a), "the library lists the kept files"
    assert not moved & _listed(graph_as_app, _ALICE, a, session_id=sid)

    # The run door prepares the id of a chat with no row. It deletes nothing kept.
    asyncio.run(_guard_run_thread(_user(_BOB, a), sid))
    with graph_as_app.admin_engine.begin() as c:
        c.execute(text("DELETE FROM chat_session WHERE id = :s"), {"s": sid})
    # Bob, and then Alice, make a new chat with the same id.
    for member in (_BOB, _ALICE):
        client = _chat_and_files(_user(member, a))
        assert _make_chat(client, sid, "Again").status_code == 200
        listed = _files(client, sid)
        assert not any(p.startswith("outputs/.kept") for p in listed), listed
        for row in kept:
            _absent_for(client, sid, row["path"])
        for path, _data in files.values():
            assert path not in listed, path
            got = client.get(f"/agent/workspace/{sid}/file", params={"path": path})
            assert got.status_code in (404, 410), (path, got.status_code)
        hist = client.get(f"/agent/workspace/{sid}/history").json()["history"]
        assert not any(".kept" in h["path"] for h in hist), hist
        assert not moved & _listed(graph_as_app, member, a, session_id=sid), member
        assert member == _ALICE or not moved & _listed(graph_as_app, member, a)
        # The new chat goes too. Nothing of the old one moves or changes.
        assert client.delete(f"/chat/sessions/{sid}").status_code == 204
    assert all(r["source_title"] == "Q3 plan" for r in _registry(graph_as_app, a, sid))
    assert _read_all(graph_as_app, _ALICE, a, sid) == _tails(files)
    for row in kept:
        assert _content(graph_as_app, _user(_BOB, a), row["id"]) == (404, b"")


@_DB_GATE
@pytest.mark.parametrize("at", ["move", "register", "source", "row", "commit"])
def test_a_failure_in_the_store_keeps_the_chat_and_a_second_delete_finishes_it(
    graph_as_app, disk, registry_on, monkeypatch, at,  # noqa: F811
) -> None:
    """Rows 1 and 2. The files and the chat row move in ONE transaction. So a
    failure at any statement, the commit too, changes nothing: 503, the chat
    stays, and it still reads each file. A second delete does all of it."""
    from acb_graph import db as graph_db
    from acb_memory import artifacts as reg
    from acb_memory import blob_store as bs
    from gateway.routes import chat

    a = graph_as_app.org_a
    sid = _sid()
    alice = _chat_and_files(_user(_ALICE, a))
    files = _chat_with_files(graph_as_app, disk, alice, a, _ALICE, sid, "Board pack")
    before = {r["path"]: (r["id"], r["sha256"]) for r in _registry(graph_as_app, a, sid)}

    def _fails(*_a: Any, **_k: Any) -> None:
        raise RuntimeError("the database is gone")

    with monkeypatch.context() as m:
        if at == "commit":
            real = graph_db._session_factory()

            def _bad() -> Any:
                s = real()
                commit = s.commit

                def _commit() -> None:
                    # The transaction that moved the files, and no other one.
                    if s.execute(text("SELECT count(*) FROM artifacts WHERE session_id = :s "
                                      "AND source_deleted_at IS NOT NULL"), {"s": sid}).scalar():
                        raise RuntimeError("the commit failed")
                    commit()

                s.commit = _commit
                return s

            m.setattr(graph_db, "_session_factory", lambda: _bad)
        else:
            target, name = {
                "move": (bs, "_move_files"), "register": (bs, "_register"),
                "source": (reg, "close_source_in_session"), "row": (chat, "_delete_session_row"),
            }[at]
            m.setattr(target, name, _fails)
        failed = alice.delete(f"/chat/sessions/{sid}")
    assert failed.status_code == 503, (at, failed.text)
    assert "kept" in failed.json()["detail"]
    assert _chat_exists(graph_as_app, sid)
    after = _registry(graph_as_app, a, sid)
    now = {r["path"]: (r["id"], r["sha256"]) for r in after}
    # The steps before the move may register the zip, at its own path.
    assert {p: v for p, v in now.items() if p in before} == before, "a row changed"
    assert set(now) <= {p for p, _d in files.values()}
    assert all(r["source_deleted_at"] is None for r in after)
    for path, data in files.values():
        got = alice.get(f"/agent/workspace/{sid}/file", params={"path": path})
        assert got.status_code == 200 and got.content == data, (at, path)

    assert alice.delete(f"/chat/sessions/{sid}").status_code == 204
    assert len(_registry(graph_as_app, a, sid)) == 4
    assert _read_all(graph_as_app, _ALICE, a, sid) == _tails(files)
    assert _orphans(graph_as_app, a, sid) == 0


@_DB_GATE
@pytest.mark.parametrize("how", ["unlink", "stopped"])
def test_a_failure_on_the_disk_after_the_commit_loses_and_leaks_nothing(
    graph_as_app, disk, registry_on, monkeypatch, how,  # noqa: F811
) -> None:
    """Rows 3 and 4. The store holds every file, so the delete stands (204).
    What is left on the disk reaches no new chat with the id: its door clears
    the thread folders first."""
    from acb_skills import safe_open
    from gateway import chat_keep
    from gateway.routes import chat

    a = graph_as_app.org_a
    sid = _sid()
    alice = _chat_and_files(_user(_ALICE, a))
    files = _chat_with_files(graph_as_app, disk, alice, a, _ALICE, sid, "Board pack")

    def _fails(*_a: Any, **_k: Any) -> bool:
        raise OSError("the disk is read-only")

    with monkeypatch.context() as m:
        if how == "unlink":
            m.setattr(safe_open, "unlink", _fails)
        else:
            m.setattr(chat, "_keep_late", _fails)  # the process stops here
        assert chat_keep is not None
        assert alice.delete(f"/chat/sessions/{sid}").status_code == 204
    ws = _tenant_dir(a)
    assert all((ws / p).exists() for p, _d in files.values()), "the disk step ran"
    assert _read_all(graph_as_app, _ALICE, a, sid) == _tails(files)

    bob = _chat_and_files(_user(_BOB, a))
    assert _make_chat(bob, sid, "Bob").status_code == 200
    assert _files(bob, sid) == set()
    for path, _data in files.values():
        assert not (ws / path).exists(), path
        got = bob.get(f"/agent/workspace/{sid}/file", params={"path": path})
        assert got.status_code in (404, 410), (path, got.status_code)
    assert _read_all(graph_as_app, _ALICE, a, sid) == _tails(files)


@_DB_GATE
def test_two_deletes_at_once_keep_each_file_once(
    graph_as_app, disk, registry_on, monkeypatch,  # noqa: F811
) -> None:
    """Row 5. Both requests pass the first check. The lock of the id lets one
    move the files. The second then finds no chat: 404, and it moves nothing."""
    from gateway import chat_keep

    a = graph_as_app.org_a
    sid = _sid()
    alice = _chat_and_files(_user(_ALICE, a))
    files = _chat_with_files(graph_as_app, disk, alice, a, _ALICE, sid, "Twice")
    both = threading.Barrier(2, timeout=30)
    real_locate, real_move = chat_keep.locate, chat_keep.move
    inside, most = [0], [0]

    def _locate(*args: Any, **kw: Any) -> Any:
        out = real_locate(*args, **kw)
        both.wait()  # both are past the first check, and neither holds the lock
        return out

    def _move(*args: Any, **kw: Any) -> Any:
        inside[0] += 1
        most[0] = max(most[0], inside[0])
        try:
            threading.Event().wait(0.3)
            return real_move(*args, **kw)
        finally:
            inside[0] -= 1

    monkeypatch.setattr(chat_keep, "locate", _locate)
    monkeypatch.setattr(chat_keep, "move", _move)
    codes: list[int] = []

    def _delete() -> None:
        client = _chat_and_files(_user(_ALICE, a))
        codes.append(client.delete(f"/chat/sessions/{sid}").status_code)

    threads = [threading.Thread(target=_delete) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(60)
    assert sorted(codes) == [204, 404], codes
    assert most == [1], "two moves ran at once"
    assert len(_registry(graph_as_app, a, sid)) == 4
    assert _read_all(graph_as_app, _ALICE, a, sid) == _tails(files)


@_DB_GATE
@pytest.mark.parametrize("mirror", [True, False], ids=["mirrored", "disk-only"])
def test_a_file_that_a_run_writes_during_the_delete_is_kept_too(
    graph_as_app, disk, registry_on, monkeypatch, mirror,  # noqa: F811
) -> None:
    """Row 6. A run still works while its chat goes. After the commit and
    before the disk clears, it writes a new file, and a DIFFERENT file with
    the name of a kept one. The late pass keeps both, and replaces nothing."""
    from acb_skills.agent_paths import thread_slug
    from gateway import chat_keep

    a = graph_as_app.org_a
    sid = _sid()
    alice = _chat_and_files(_user(_ALICE, a))
    files = _chat_with_files(graph_as_app, disk, alice, a, _ALICE, sid, "Plans")
    ws, slug = _tenant_dir(a), thread_slug(sid)
    late, plan = f"outputs/{slug}/late.md", files["plan"][0]
    real, wrote = chat_keep.clear, []

    def _clear(*args: Any, **kw: Any) -> bool:
        if not wrote:
            wrote.append(1)
            if mirror:
                _run(disk, a, sid, _ALICE, lambda: wa.write_artifact("late.md", "LATE"))
                _run(disk, a, sid, _ALICE, lambda: wa.write_artifact(
                    "plan.md", "# LATE PLAN", overwrite=True))
            else:
                (ws / late).write_bytes(b"LATE")
                (ws / plan).write_bytes(b"# LATE PLAN")
        return real(*args, **kw)

    monkeypatch.setattr(chat_keep, "clear", _clear)
    assert alice.delete(f"/chat/sessions/{sid}").status_code == 204
    assert wrote == [1]
    assert _read_all(graph_as_app, _ALICE, a, sid) == {
        **_tails(files), "outputs/late.md": b"LATE", "outputs/plan (1).md": b"# LATE PLAN",
    }
    assert len({r["path"].split("/")[2] for r in _registry(graph_as_app, a, sid)}) == 1
    assert not (ws / f"outputs/{slug}").exists() and not (ws / f"inputs/{slug}").exists()
    assert all(r["source_title"] == "Plans" for r in _registry(graph_as_app, a, sid))
    assert _orphans(graph_as_app, a, sid) == 0


@_DB_GATE
@pytest.mark.parametrize("door", ["chat-create", "run"])
def test_a_file_after_the_delete_stays_its_owners_when_the_id_comes_back(
    graph_as_app, disk, registry_on, door, fake_redis,  # noqa: F811
) -> None:
    """Row 7. The run's write lands after the delete ended. Its owner reads it.
    Then Bob makes a chat with the same id: he gets nothing, and the owner
    still reads it."""
    from gateway.routes.agent import _guard_run_thread

    a = graph_as_app.org_a
    sid = _sid()
    alice = _chat_and_files(_user(_ALICE, a))
    files = _chat_with_files(graph_as_app, disk, alice, a, _ALICE, sid, "Plans")
    assert alice.delete(f"/chat/sessions/{sid}").status_code == 204
    first = _registry(graph_as_app, a, sid)
    stray = _run(disk, a, sid, _ALICE, lambda: wa.write_artifact("plan.md", "STRAY"))["path"]
    row = next(r for r in _registry(graph_as_app, a, sid) if r["path"] == stray)
    assert _content(graph_as_app, _user(_ALICE, a), row["id"]) == (200, b"STRAY")

    bob = _chat_and_files(_user(_BOB, a))
    if door == "chat-create":
        assert _make_chat(bob, sid, "Bob").status_code == 200
    else:
        asyncio.run(_guard_run_thread(_user(_BOB, a), sid))
    assert _files(bob, sid) == set()
    assert bob.get(f"/agent/workspace/{sid}/file", params={"path": stray}).status_code == 404
    assert _rows(graph_as_app, stray) == [], "the new chat's folder holds the old file"
    again = next(r for r in _registry(graph_as_app, a, sid) if r["id"] == row["id"])
    assert again["path"].startswith("outputs/.kept/") and again["owner_email"] == _ALICE
    assert again["source_deleted_at"] is not None
    assert _content(graph_as_app, _user(_ALICE, a), row["id"]) == (200, b"STRAY")
    assert _content(graph_as_app, _user(_BOB, a), row["id"]) == (404, b"")
    for old in first:  # the files of the delete itself did not move again
        status, body = _content(graph_as_app, _user(_ALICE, a), old["id"])
        assert (status, body) == (200, _tails(files)[_tail(old["path"])]), old


@_DB_GATE
def test_bytes_that_only_the_disk_or_only_the_store_holds_are_kept(
    graph_as_app, disk, registry_on,  # noqa: F811
) -> None:
    """Rows 8 and 9. A sandbox file over the sweep's size is on disk only. A
    run with no verified member stores a file and registers none. A command
    rewrote a stored file on disk. Each one is the member's after the delete.
    A secret name opens for nobody, as today."""
    from acb_skills.agent_paths import thread_slug

    a = graph_as_app.org_a
    sid = _sid()
    alice = _chat_and_files(_user(_ALICE, a))
    assert _make_chat(alice, sid, "Disk").status_code == 200
    ws, slug = _tenant_dir(a), thread_slug(sid)
    doc = _run(disk, a, sid, _ALICE, lambda: wa.write_artifact("doc.md", "V1"))["path"]
    unowned = _run(disk, a, sid, _ALICE, lambda: wa.write_artifact("bg.md", "NO MEMBER"),
                   verified=False)["path"]
    assert unowned not in {r["path"] for r in _registry(graph_as_app, a, sid)}
    (ws / doc).write_bytes(b"V2 ON DISK")
    (ws / f"outputs/{slug}/deep").mkdir()
    (ws / f"outputs/{slug}/deep/chart.bin").write_bytes(b"\x00BIG")
    (ws / f"outputs/{slug}/client_secret.json").write_bytes(b"SECRET")
    _seed_blob(a, f"outputs/{slug}/client_secret.json", b"SECRET", session_id=sid, actor="agent")
    # An older row of the same file, from before the tenant dir. The newer
    # row shadows it, so no chat reads it.
    _seed_blob(a, doc, b"V0", session_id=sid, actor="agent", instance="")
    assert alice.delete(f"/chat/sessions/{sid}").status_code == 204
    assert _read_all(graph_as_app, _ALICE, a, sid) == {
        "outputs/doc.md": b"V2 ON DISK", "outputs/bg.md": b"NO MEMBER",
        "outputs/deep/chart.bin": b"\x00BIG",
    }
    assert not (ws / f"outputs/{slug}").exists()
    with graph_as_app.admin_engine.connect() as c:
        left = c.execute(text("SELECT path FROM agent_blob WHERE content IN (:a, :b) "
                              "AND organization_id = CAST(:o AS uuid)"),
                         {"a": b"SECRET", "b": b"V0", "o": a}).fetchall()
    assert left == [], "bytes that nobody can read or remove"


@_DB_GATE
def test_a_members_upload_stays_whatever_its_name_is(
    graph_as_app, disk, registry_on,  # noqa: F811
) -> None:
    """A file name can read as a secret ("Secretary minutes"). The chat's file
    route refuses it, but the member uploaded it, so the delete keeps it, and
    its owner opens it. The list says of each file whether it stays, and the
    delete does exactly that: the count in the dialog is true."""
    from acb_skills.agent_paths import thread_slug
    from gateway.routes import artifacts as routes

    a = graph_as_app.org_a
    sid = _sid()
    alice = _chat_and_files(_user(_ALICE, a))
    assert _make_chat(alice, sid, "Names").status_code == 200
    names = {"Secretary minutes.docx": b"MINUTES", "Doctor credentials.pdf": b"DOCTOR"}
    for name, data in names.items():
        up = alice.post(f"/agent/workspace/{sid}/upload", files={"files": (name, data)})
        assert up.status_code == 200, up.text
    _run(disk, a, sid, _ALICE, lambda: wa.write_artifact("client_secret.json", "{}"))
    _run(disk, a, sid, _ALICE, lambda: wa.write_artifact("plan.md", "PLAN"))

    async def _rows_of_the_dialog() -> dict[str, Any]:
        return await routes.list_artifacts(
            q=None, kind=None, made_by=None, via=None, session_id=sid, scope=None,
            status="active", sort="recent", limit=200, offset=0, _user=_user(_ALICE, a))

    said = _scoped(graph_as_app, a, _rows_of_the_dialog)["rows"]
    assert {r["path"].rsplit("/", 1)[-1]: r["stays"] for r in said} == {
        **dict.fromkeys(names, True), "plan.md": True, "client_secret.json": False}
    # An upload whose mirror failed is on the disk alone.
    lost = _tenant_dir(a) / f"inputs/{thread_slug(sid)}/my secrets.txt"
    lost.write_bytes(b"DIARY")
    assert alice.delete(f"/chat/sessions/{sid}").status_code == 204
    assert _read_all(graph_as_app, _ALICE, a, sid) == {
        **{f"inputs/{n}": d for n, d in names.items()},
        "inputs/my secrets.txt": b"DIARY", "outputs/plan.md": b"PLAN",
    }
    assert len(_registry(graph_as_app, a, sid)) == sum(r["stays"] for r in said) + 1


class _Transactions:
    """The statements of each transaction of the sync engine, and which are open.

    It counts the work and reads no clock (``test_no_new_clock_flakes.py``)."""

    def __init__(self) -> None:
        from acb_graph import db as graph_db
        from sqlalchemy import event

        self.engine = graph_db._session_factory().kw["bind"]
        self.done: list[list[str]] = []
        self.open: dict[int, list[str]] = {}
        self._on = {"begin": self._begin, "before_cursor_execute": self._statement,
                    "commit": self._end, "rollback": self._end}
        self._event = event

    def __enter__(self) -> _Transactions:
        for name, fn in self._on.items():
            self._event.listen(self.engine, name, fn)
        return self

    def __exit__(self, *_exc: Any) -> None:
        for name, fn in self._on.items():
            self._event.remove(self.engine, name, fn)

    def _begin(self, conn: Any) -> None:
        self.open[id(conn)] = []

    def _statement(self, conn: Any, _cur: Any, sql: str, *_rest: Any) -> None:
        if id(conn) in self.open:
            self.open[id(conn)].append(sql)

    def _end(self, conn: Any) -> None:
        if id(conn) in self.open:
            self.done.append(self.open.pop(id(conn)))


@_DB_GATE
def test_a_chat_of_a_thousand_files_never_holds_a_connection_for_long(
    graph_as_app, disk, registry_on, monkeypatch,  # noqa: F811
) -> None:
    """The sync pool has three connections for every company. So the move runs
    the SAME number of statements for a thousand files as for twenty, and
    everything else comes in short batches. Of each chat, 70 % of the files are
    in the store and the registry, 15 % in the store alone, and 15 % on the
    disk alone. No hash runs while a connection is open."""
    from acb_common.db import bind_tenant, release_tenant
    from acb_memory.artifacts import Provenance
    from acb_memory.blob_store import _sync_put
    from acb_skills.agent_paths import tenant_instance, thread_slug
    from gateway import chat_keep

    a = graph_as_app.org_a
    alice = _chat_and_files(_user(_ALICE, a))
    real_scan = chat_keep.scan
    moves: dict[int, int] = {}
    for count in (20, 1000):
        sid = _sid()
        assert _make_chat(alice, sid, "Many").status_code == 200
        slug = thread_slug(sid)
        folder = _tenant_dir(a) / f"outputs/{slug}"
        folder.mkdir(parents=True)
        prov = Provenance(owner_email=_ALICE, made_by=_S, session_id=sid)
        token = bind_tenant(a)
        try:
            for n in range(count):
                rel, data = f"outputs/{slug}/f{n:04}.md", f"FILE {n}".encode()
                (folder / f"f{n:04}.md").write_bytes(data)
                if n < count * 0.85:
                    _sync_put(
                        _S, rel, data, "text/markdown", action="create", run_id=None,
                        session_id=sid, actor="agent", instance=tenant_instance(a),
                        organization_id=a, provenance=prov if n < count * 0.7 else None,
                    )
        finally:
            release_tenant(token)
        hashed_inside: list[bool] = []
        with _Transactions() as ran, monkeypatch.context() as m:
            m.setattr(chat_keep, "scan", lambda files, ran=ran, seen=hashed_inside: (
                seen.append(bool(ran.open)), real_scan(files))[1])
            gone = alice.delete(f"/chat/sessions/{sid}")
        assert gone.status_code == 204, gone.text
        assert hashed_inside and not any(hashed_inside), "the hashes hold a connection"
        [move] = [said for said in ran.done if any("DELETE FROM chat_session" in q for q in said)]
        moves[count] = len(move)
        # A batch is 50 files, with three statements each, and six around them.
        assert max(len(said) for said in ran.done) <= 200
        assert not folder.exists()
        kept = _registry(graph_as_app, a, sid)
        assert len(kept) == count and _orphans(graph_as_app, a, sid) == 0
        assert all(r["path"].startswith("outputs/.kept/") for r in kept)
        for row in (kept[0], kept[count // 2], kept[-1]):
            n = int(row["path"].rsplit("/f", 1)[1][:4])
            assert row["owner_email"] == _ALICE
            assert _content(graph_as_app, _user(_ALICE, a), row["id"]) == (
                200, f"FILE {n}".encode())
    assert moves[1000] == moves[20], f"the move grows with the files: {moves}"


@_DB_GATE
def test_no_connection_waits_for_the_lock_of_a_chat(
    graph_as_app, disk, registry_on, monkeypatch,  # noqa: F811
) -> None:
    """Another step holds the lock of the id. The delete asks for it and never
    waits on it: each try ends its transaction, and the pause between two tries
    holds no connection. It answers 503 while the lock is still held, and the
    chat stays."""
    import time

    from gateway.routes import chat

    a = graph_as_app.org_a
    sid = _sid()
    alice = _chat_and_files(_user(_ALICE, a))
    files = _chat_with_files(graph_as_app, disk, alice, a, _ALICE, sid, "Busy")
    pauses: list[bool] = []
    with (graph_as_app.admin_engine.connect() as c, c.begin(), _Transactions() as ran,
          monkeypatch.context() as m):
        m.setattr(time, "sleep", lambda _s: pauses.append(bool(ran.open)))
        c.execute(text("SELECT pg_advisory_xact_lock("
                       "hashtextextended('chat_new:' || :id, 0))"), {"id": sid})
        busy = alice.delete(f"/chat/sessions/{sid}")
        assert busy.status_code == 503, busy.text  # the lock is still held here
    asked = [q for said in ran.done for q in said if "advisory" in q]
    assert len(asked) == chat._LOCK_TRIES
    assert all("pg_try_advisory_xact_lock" in q for q in asked), "a connection waits for the lock"
    assert pauses == [False] * (chat._LOCK_TRIES - 1), "a pause holds a connection"
    assert _chat_exists(graph_as_app, sid)
    assert alice.delete(f"/chat/sessions/{sid}").status_code == 204
    assert _read_all(graph_as_app, _ALICE, a, sid) == _tails(files)


@_DB_GATE
def test_a_file_that_the_store_cannot_hold_stays_on_the_disk(
    graph_as_app, disk, registry_on, monkeypatch,  # noqa: F811
) -> None:
    """No route opens a file over the cap today, and no text column holds a
    name that is not text. The delete still works. It removes neither file,
    and the door of a new chat clears them."""
    from acb_skills.agent_paths import thread_slug
    from gateway.routes import workspace

    a = graph_as_app.org_a
    sid = _sid()
    alice = _chat_and_files(_user(_ALICE, a))
    assert _make_chat(alice, sid, "Big").status_code == 200
    doc = _run(disk, a, sid, _ALICE, lambda: wa.write_artifact("doc.md", "SMALL"))["path"]
    big = _tenant_dir(a) / f"outputs/{thread_slug(sid)}/big.bin"
    big.write_bytes(b"x" * 64)
    odd = os.fsencode(str(big.parent)) + b"/bad\xff.bin"
    if os.name == "posix":
        Path(os.fsdecode(odd)).write_bytes(b"ODD")
    monkeypatch.setattr(workspace, "_MAX_FILE_BYTES", 32)
    assert alice.delete(f"/chat/sessions/{sid}").status_code == 204
    assert big.read_bytes() == b"x" * 64
    assert os.name != "posix" or Path(os.fsdecode(odd)).read_bytes() == b"ODD"
    assert not (_tenant_dir(a) / doc).exists()
    assert _read_all(graph_as_app, _ALICE, a, sid) == {"outputs/doc.md": b"SMALL"}


@_DB_GATE
def test_a_personal_chat_keeps_its_zip_and_its_dir_is_untouched(
    graph_as_app, disk, registry_on,  # noqa: F811
) -> None:
    """A personal agent's dir is its member's own, so the delete leaves its
    files, as today. Only the chat's zip lies in a thread folder there. It is
    kept, under the tenant's store key, and its disk copy goes."""
    from acb_skills.agent_paths import agent_state_dir, thread_slug
    from gateway.routes import workspace

    a = graph_as_app.org_a
    sid = _sid()
    alice = _chat_and_files(_user(_ALICE, a))
    made = alice.post("/chat/sessions", json={
        "id": sid, "agent_name": _P, "title": "Mine", "last_preview": None, "message_count": 0})
    assert made.status_code == 200, made.text
    ws = agent_state_dir(_P, f"u:{_ALICE}")
    folder = ws / "outputs" / thread_slug(sid)
    folder.mkdir(parents=True)
    (ws / "outputs" / "doc.md").write_bytes(b"MY DOC")
    (folder / "bundle.zip").write_bytes(b"PK ZIP")
    assert workspace._get_workspace_path(sid, _ALICE, a).resolve() == ws.resolve()
    assert alice.delete(f"/chat/sessions/{sid}").status_code == 204
    assert _read_all(graph_as_app, _ALICE, a, sid) == {"outputs/bundle.zip": b"PK ZIP"}
    [row] = _registry(graph_as_app, a, sid)
    assert row["instance"] == f"o:{a}" and row["owner_email"] == _ALICE
    assert (ws / "outputs" / "doc.md").read_bytes() == b"MY DOC"
    assert not folder.exists()


@_DB_GATE
def test_a_new_chat_that_takes_the_id_at_once_keeps_its_own_files(
    graph_as_app, disk, registry_on, monkeypatch,  # noqa: F811
) -> None:
    """Row 10. Bob makes a chat with the id between the commit of the delete
    and its late pass, and writes a file. The late pass must not hand Bob's
    file to Alice, and must not remove it."""
    from gateway.routes import chat

    a = graph_as_app.org_a
    sid = _sid()
    alice = _chat_and_files(_user(_ALICE, a))
    files = _chat_with_files(graph_as_app, disk, alice, a, _ALICE, sid, "Plans")
    bob = _chat_and_files(_user(_BOB, a))
    real, made = chat._keep_late, []

    def _late(*args: Any, **kw: Any) -> None:
        assert _make_chat(bob, sid, "Bob").status_code == 200
        made.append(_run(disk, a, sid, _BOB, lambda: wa.write_artifact("plan.md", "BOB"))["path"])
        real(*args, **kw)

    monkeypatch.setattr(chat, "_keep_late", _late)
    assert alice.delete(f"/chat/sessions/{sid}").status_code == 204
    assert bob.get(f"/agent/workspace/{sid}/file", params={"path": made[0]}).content == b"BOB"
    assert [r[2] for r in _rows(graph_as_app, made[0])] == ["BOB"]
    mine = next(r for r in _registry(graph_as_app, a, sid) if r["path"] == made[0])
    assert mine["owner_email"] == _BOB and mine["source_deleted_at"] is None
    assert b"BOB" not in _read_all(graph_as_app, _ALICE, a, sid).values()
    assert _read_all(graph_as_app, _ALICE, a, sid) == _tails(files)


@_DB_GATE
def test_a_loose_file_goes_with_the_chat_that_wrote_it_and_leaks_to_nobody(
    graph_as_app, disk, registry_on,  # noqa: F811
) -> None:
    """A loose file (from before the thread folders) that the chat began and
    last wrote is kept. One whose newest bytes Bob's session wrote opens for
    no session today, so the member who deletes does not get it. A file that
    another chat began stays where it is."""
    a = graph_as_app.org_a
    sid = _sid()
    alice = _chat_and_files(_user(_ALICE, a))
    assert _make_chat(alice, sid, "Loose").status_code == 200
    ws = _tenant_dir(a)
    (ws / "outputs").mkdir(parents=True, exist_ok=True)
    tag = uuid.uuid4().hex[:6]
    mine, theirs, carols = (f"outputs/{n}-{tag}.md" for n in ("mine", "theirs", "carols"))
    for path, writes in ((mine, [(sid, b"MINE")]),
                         (theirs, [(sid, b"FIRST"), ("s-bob", tag.encode())]),
                         (carols, [("s-carol", b"CAROL"), (sid, b"ALICE ADDS")])):
        for who, data in writes:
            _seed_blob(a, path, data, session_id=who, actor="agent")
            (ws / path).write_bytes(data)
    assert alice.delete(f"/chat/sessions/{sid}").status_code == 204
    assert _read_all(graph_as_app, _ALICE, a, sid) == {f"loose/{mine}": b"MINE"}
    for path in (mine, theirs):
        assert not (ws / path).exists() and _rows(graph_as_app, path) == [], path
    assert _history_rows(graph_as_app, theirs) == []
    assert (ws / carols).read_bytes() == b"ALICE ADDS"
    with graph_as_app.admin_engine.connect() as c:
        kept = c.execute(text(
            "SELECT count(*) FROM agent_blob WHERE content = :b"), {"b": tag.encode()}).scalar()
    assert kept == 0, "another session's bytes are in a kept folder"


@_DB_GATE
def test_the_owner_of_a_room_keeps_every_file_of_it(
    graph_as_app, disk, registry_on,  # noqa: F811
) -> None:
    """§7.3, "A room". Alice deletes her room. Bob's file in it is hers."""
    a = graph_as_app.org_a
    sid = _sid()
    alice = _chat_and_files(_user(_ALICE, a))
    assert _make_chat(alice, sid, "Room").status_code == 200
    _run(disk, a, sid, _BOB, lambda: wa.write_artifact("bob.md", "FROM BOB"))
    assert [r["owner_email"] for r in _registry(graph_as_app, a, sid)] == [_BOB]
    assert _chat_and_files(_user(_BOB, a)).delete(f"/chat/sessions/{sid}").status_code == 404
    assert alice.delete(f"/chat/sessions/{sid}").status_code == 204
    rows = _registry(graph_as_app, a, sid)
    assert [r["owner_email"] for r in rows] == [_ALICE]
    assert _content(graph_as_app, _user(_ALICE, a), rows[0]["id"]) == (200, b"FROM BOB")
    assert _content(graph_as_app, _user(_BOB, a), rows[0]["id"]) == (404, b"")


@_DB_GATE
def test_the_content_route_never_widens_what_the_room_narrowed(
    graph_as_app, disk, registry_on,  # noqa: F811
) -> None:
    """Bob's run made a file in Alice's chat, so the row is his. He is not in
    the room now, and a later run of Alice wrote new bytes there. The chat's
    own routes refuse him, so the content route does too."""
    a = graph_as_app.org_a
    sid = _sid()
    alice = _chat_and_files(_user(_ALICE, a))
    assert _make_chat(alice, sid, "Room").status_code == 200
    _run(disk, a, sid, _BOB, lambda: wa.write_artifact("shared.md", "V1"))
    _run(disk, a, sid, _ALICE, lambda: wa.write_artifact("shared.md", "ALICE V2", overwrite=True))
    row = _registry(graph_as_app, a, sid)[0]
    assert row["owner_email"] == _BOB
    assert _content(graph_as_app, _user(_BOB, a), row["id"]) == (404, b"")
    doc = _run(disk, a, sid, _ALICE, lambda: wa.write_artifact("mine.md", "MINE"))["path"]
    own = next(r for r in _registry(graph_as_app, a, sid) if r["path"] == doc)
    assert _content(graph_as_app, _user(_ALICE, a), own["id"]) == (200, b"MINE")
    # A loose file that Alice's chat began, with Bob's bytes in it now. The
    # backfill gives its row to Alice. Her chat does not open it, nor does this.
    from acb_memory.artifacts import Provenance
    from acb_memory.blob_store import _sync_put
    from acb_skills.agent_paths import tenant_instance

    loose = f"outputs/loose-{uuid.uuid4().hex[:6]}.md"
    _seed_blob(a, loose, b"ALICE BEGAN", session_id=sid, actor="agent")
    meta = _sync_put(
        _S, loose, b"BOB WROTE", "text/markdown", action="modify", run_id=None,
        session_id="s-bob", actor="agent", instance=tenant_instance(a), organization_id=a,
        provenance=Provenance(owner_email=_ALICE, made_by=_S, session_id=sid),
    )
    assert meta is not None and meta.artifact_id
    assert _content(graph_as_app, _user(_ALICE, a), meta.artifact_id) == (404, b"")
    # An older row (the '' key) at a thread path of Bob's private chat. Its
    # owner wrote it once, and Bob's chat wrote the newer bytes.
    from acb_skills.agent_paths import thread_slug

    sbob = _sid()
    assert _make_chat(_chat_and_files(_user(_BOB, a)), sbob, "Bob").status_code == 200
    for rel in (f"outputs/{thread_slug(sbob)}/old.md", f"outputs/old-{uuid.uuid4().hex[:6]}.md"):
        old = _sync_put(
            _S, rel, b"BOB NEWER", "text/markdown", action="modify", run_id=None,
            session_id=sbob, actor="agent", instance="", organization_id=a,
            provenance=Provenance(owner_email=_ALICE, made_by=_S, session_id=sid),
        )
        assert old is not None and old.artifact_id, rel
        assert _content(graph_as_app, _user(_ALICE, a), old.artifact_id) == (404, b""), rel


@_DB_GATE
def test_a_page_or_a_drawing_is_a_download_and_no_type_is_guessed(
    graph_as_app, disk, registry_on,  # noqa: F811
) -> None:
    """The bytes come from a model. They must not run on our own origin."""
    from gateway.routes import artifacts as routes

    a = graph_as_app.org_a
    sid = _sid()
    alice = _chat_and_files(_user(_ALICE, a))
    assert _make_chat(alice, sid, "Page").status_code == 200
    for name in ("page.html", "art.svg", "feed.xml", "plan.md", "odd"):
        _run(disk, a, sid, _ALICE, lambda n=name: wa.write_artifact(n, "<svg onload=x>"))
    assert alice.delete(f"/chat/sessions/{sid}").status_code == 204
    how = {}
    for row in _registry(graph_as_app, a, sid):
        got = _scoped(graph_as_app, a, lambda i=row["id"]: routes.get_artifact_content(
            i, _user=_user(_ALICE, a)))
        assert got.headers["x-content-type-options"] == "nosniff", row
        how[_tail(row["path"])] = got.headers["content-disposition"].split(";")[0]
    assert how == {"outputs/page.html": "attachment", "outputs/art.svg": "attachment",
                   "outputs/feed.xml": "attachment", "outputs/plan.md": "inline",
                   "outputs/odd": "inline"}


@_DB_GATE
def test_a_new_file_on_the_name_of_a_trashed_one_names_no_deleted_chat(
    graph_as_app, disk, registry_on,  # noqa: F811
) -> None:
    """A row in the trash can name a deleted chat. A write makes a NEW file of
    it, so it names its own chat, and the list of that chat holds it."""
    a = graph_as_app.org_a
    sid = _sid()
    alice = _chat_and_files(_user(_ALICE, a))
    assert _make_chat(alice, sid, "Two lives").status_code == 200
    doc = _run(disk, a, sid, _ALICE, lambda: wa.write_artifact("plan.md", "ONE"))["path"]
    with graph_as_app.admin_engine.begin() as c:
        c.execute(text("UPDATE artifacts SET status = 'trashed', source_title = 'Old chat', "
                       "source_deleted_at = now() WHERE path = :p"), {"p": doc})
    _run(disk, a, sid, _ALICE, lambda: wa.write_artifact("plan.md", "TWO", overwrite=True))
    [row] = _registry(graph_as_app, a, sid)
    assert (row["status"], row["source_title"], row["source_deleted_at"]) == ("active", None, None)
    assert row["id"] in _listed(graph_as_app, _ALICE, a, session_id=sid)


@_DB_GATE
def test_a_kept_file_never_comes_back_to_a_working_dir(
    graph_as_app, disk, registry_on,  # noqa: F811
) -> None:
    """The rehydrate restores an agent's files to its dir on each run. A kept
    file is the library's, so it does not come back, and no fault-in reads it."""
    from acb_memory import rehydrate_workspace
    from acb_skills.agent_paths import tenant_instance
    from gateway.routes import workspace

    a = graph_as_app.org_a
    sid = _sid()
    alice = _chat_and_files(_user(_ALICE, a))
    _chat_with_files(graph_as_app, disk, alice, a, _ALICE, sid, "Plans")
    assert alice.delete(f"/chat/sessions/{sid}").status_code == 204
    ws = _tenant_dir(a)
    asyncio.run(rehydrate_workspace(
        _S, str(ws), instance=tenant_instance(a), organization_id=a, legacy_instance="",
    ))
    assert not (ws / "outputs" / ".kept").exists()
    for row in _registry(graph_as_app, a, sid):
        assert not asyncio.run(workspace._faultin_from_store(ws, row["path"], a)), row


@_DB_GATE
@pytest.mark.parametrize("by", ["prefix", "path"])
def test_no_purge_reaches_a_kept_file_by_any_path(
    graph_as_app, disk, registry_on, by,  # noqa: F811
) -> None:
    """The guard in the purge itself: its blob, its history and its registry
    row. A purge whose scope holds the kept folder, by a prefix or by the very
    path of a kept file, removes nothing of it."""
    from acb_memory import purge_files
    from acb_skills.agent_paths import tenant_instance

    a = graph_as_app.org_a
    sid = _sid()
    alice = _chat_and_files(_user(_ALICE, a))
    files = _chat_with_files(graph_as_app, disk, alice, a, _ALICE, sid, "Guard")
    assert alice.delete(f"/chat/sessions/{sid}").status_code == 204
    kept = _registry(graph_as_app, a, sid)
    scope: dict[str, Any] = (
        {"prefixes": (kept[0]["path"].rsplit("/", 2)[0] + "/",)} if by == "prefix"
        else {"paths": tuple((_S, r["path"]) for r in kept)}
    )
    gone = asyncio.run(purge_files(
        instance=tenant_instance(a), organization_id=a, session_id=sid, **scope))
    assert gone == 0, "the purge removed a kept row"
    assert _registry(graph_as_app, a, sid) == kept
    assert all(_history_rows(graph_as_app, r["path"]) for r in kept)
    assert _read_all(graph_as_app, _ALICE, a, sid) == _tails(files)


@_DB_GATE
def test_with_the_registry_off_the_delete_purges_and_leaves_no_row_with_no_bytes(
    graph_as_app, disk, registry_on, monkeypatch,  # noqa: F811
) -> None:
    """The files were registered while the flag was on. With it off the
    delete purges as today, and the purge takes their registry rows with
    their bytes (AM-10 item 5)."""
    from acb_common import get_settings

    a = graph_as_app.org_a
    sid = _sid()
    alice = _chat_and_files(_user(_ALICE, a))
    files = _chat_with_files(graph_as_app, disk, alice, a, _ALICE, sid, "Old way")
    assert len(_registry(graph_as_app, a, sid)) == 3
    kept = "SELECT count(*) FROM agent_blob WHERE left(path, 14) = 'outputs/.kept/'"
    with graph_as_app.admin_engine.connect() as c:
        before = c.execute(text(kept)).scalar()
    monkeypatch.setattr(get_settings(), "artifact_registry_enabled", False)
    assert alice.delete(f"/chat/sessions/{sid}").status_code == 204
    ws = _tenant_dir(a)
    for path, _data in files.values():
        assert not (ws / path).exists(), path
        assert _rows(graph_as_app, path) == [], path
    assert _registry(graph_as_app, a, sid) == [], "a purge left a row with no bytes"
    with graph_as_app.admin_engine.connect() as c:
        assert c.execute(text(kept)).scalar() == before, "the flag off kept a file"


@_DB_GATE
@pytest.mark.parametrize("again", ["NEW", "GONE"], ids=["other-bytes", "same-bytes"])
def test_a_deleted_file_of_the_chat_gives_no_file_and_no_collision(
    graph_as_app, disk, registry_on, again,  # noqa: F811
) -> None:
    """A member deleted plan.md in the chat, so its row is trashed and its
    bytes are gone. The chat delete moves that row too, and a late plan.md of
    a run takes the name. The kept row is then active, with its bytes."""
    from gateway import chat_keep

    a = graph_as_app.org_a
    sid = _sid()
    alice = _chat_and_files(_user(_ALICE, a))
    assert _make_chat(alice, sid, "Trash").status_code == 200
    doc = _run(disk, a, sid, _ALICE, lambda: wa.write_artifact("plan.md", "GONE"))["path"]
    got = alice.delete(f"/agent/workspace/{sid}/file", params={"path": doc})
    assert got.status_code == 200, got.text
    assert [r["status"] for r in _registry(graph_as_app, a, sid)] == ["trashed"]
    real, wrote = chat_keep.clear, []

    def _clear(*args: Any, **kw: Any) -> bool:
        if not wrote:
            wrote.append(_run(disk, a, sid, _ALICE, lambda: wa.write_artifact("plan.md", again)))
        return real(*args, **kw)

    with pytest.MonkeyPatch.context() as m:
        m.setattr(chat_keep, "clear", _clear)
        assert alice.delete(f"/chat/sessions/{sid}").status_code == 204
    assert _read_all(graph_as_app, _ALICE, a, sid) == {"outputs/plan.md": again.encode()}
    assert _orphans(graph_as_app, a, sid) == 0


def _kept_office_files() -> dict[str, tuple[bytes, str]]:
    """A CSV, a workbook and a deck, as ``{name: (bytes, kind)}``."""
    import io

    import openpyxl
    import pptx

    book = openpyxl.Workbook()
    book.active.append(["item", "cost"])
    book.active.append(["rent", 1200])
    xbuf = io.BytesIO()
    book.save(xbuf)
    deck = pptx.Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[5])
    slide.shapes.title.text = "Launch plan"
    pbuf = io.BytesIO()
    deck.save(pbuf)
    return {
        "budget.csv": (b"item,cost\nrent,1200\n", "table"),
        "budget.xlsx": (xbuf.getvalue(), "table"),
        "plan.pptx": (pbuf.getvalue(), "slides"),
    }


@_DB_GATE
def test_a_kept_csv_xlsx_and_pptx_open_as_a_table_and_slides(
    graph_as_app, registry_on,  # noqa: F811
) -> None:
    """AM-2a: the viewer asks the content route for ``?format=table|slides``.

    Another member of the organization, and a member of another one, get a 404
    with a format too. A format outside the three is a 422 and no bytes.
    """
    import json

    a, b = graph_as_app.org_a, graph_as_app.org_b
    tag = uuid.uuid4().hex[:8]
    ids: dict[str, tuple[str, str]] = {}
    with graph_as_app.admin_engine.begin() as c:
        for name, (data, kind) in _kept_office_files().items():
            path = f"outputs/.kept/{uuid.uuid4()}/{name}"
            sha = hashlib.sha256(data).hexdigest()
            c.execute(text(
                "INSERT INTO agent_blob (organization_id, agent_name, instance, path, folder, "
                "content, sha256, size) VALUES (CAST(:o AS uuid), 'assistant', :i, :p, 'outputs', "
                ":d, :h, :n)"),
                {"o": a, "i": f"u:{_ALICE}", "p": path, "d": data, "h": sha, "n": len(data)})
            row = c.execute(text(
                "INSERT INTO artifacts (organization_id, owner_email, agent_name, instance, path, "
                "sha256, size, kind, title, made_by, session_id, source_title, source_deleted_at) "
                "VALUES (CAST(:o AS uuid), :m, 'assistant', :i, :p, :h, :n, 'data', :t, 'writer', "
                ":s, 'Gone chat', now()) RETURNING id::text"),
                {"o": a, "m": _ALICE, "i": f"u:{_ALICE}", "p": path, "h": sha, "n": len(data),
                 "t": name, "s": f"gone-{tag}"}).scalar()
            ids[name] = (row, kind)
    for name, (art_id, kind) in ids.items():
        status, body = _content(graph_as_app, _user(_ALICE, a), art_id, kind)
        assert status == 200, (name, body)
        got = json.loads(body)
        assert ("sheets" in got) if kind == "table" else ("slides" in got), (name, got)
        # Raw bytes still come with no format.
        assert _content(graph_as_app, _user(_ALICE, a), art_id)[0] == 200
        assert _content(graph_as_app, _user(_BOB, a), art_id, kind) == (404, b"")
        assert _content(graph_as_app, _user(_CAROL, b), art_id, kind) == (404, b"")
    # Any other value is a 422 at the route: the parameter is a Literal of the three.
    import typing

    from gateway.routes import artifacts as routes

    hint = typing.get_type_hints(routes.get_artifact_content)["format_"]
    assert set(typing.get_args(typing.get_args(hint)[0])) == {"table", "slides", "text"}
