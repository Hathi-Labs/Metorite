"""The routes of the Studio folder tools, on a real database (STU-ONE-5, R8).

Spec: ``project-docs/specs/ai_studio.md`` §6.5, "The tool contract (ONE-5,
task 5277)". The tools ``studio_check`` and ``studio_push`` of the MCP edge
call the four gateway routes that this file runs: ``PUT`` and ``POST
/studio/packages/{id}/tree/check``, ``POST /studio/folder/check`` and ``POST
/studio/packages/tree``. The database-free half is
``test_mcp_edge_studio_folder.py``. The ONE-3 suite of the folder read and
save is ``test_studio_folder_r8.py``.

The world is the world of ``test_studio_draft_files_r8.py``. Each statement
runs on a phase-4 promoted scratch database as the non-privileged app role,
so FORCE RLS binds.

Run (a PRIVATE ladder database, one R8 suite at a time)::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_mcp_edge_studio_folder_r8.py -v -rs

Without the database every test here SKIPS, and the run reads green. A skip
is not a pass.

**Acceptance (ONE-5).**

1. A push makes ONE revision and no version, and the app stays a draft.
2. Org A cannot push to org B, and a member who is not the owner gets 404.
3. A new name makes a private draft of the caller, with the folder.
4. A repeat app id gets 409 ``package_exists`` with the existing id, and
   nothing is written.
5. A check writes nothing.
6. With the flag off for the org, each of the four routes answers 404.
7. Fix round 1: a check and a push agree on the code right, and a stored
   file that a newer rule refuses does not block a save of ``app.json``.
8. STU-CAP-4 (task 7368): a check and a push over the size limit name the
   size, the limit and the largest file, and write nothing. A hidden
   character names its file and line.
"""

from __future__ import annotations

import json
import uuid
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import get_settings
from acb_common.studio_folder import split_folder
from fastapi import HTTPException
from gateway.routes.studio import packages
from gateway.routes.studio.actions import NOT_FOUND
from gateway.studio import packages_store as store
from sqlalchemy import text

from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_studio_draft_files_r8 import (  # noqa: F401 - fixtures
    TAG,
    _assert_non_priv,
    _call,
    _create,
    _each,
    _manifest,
    _Request,
    _run,
    _stored,
    _user,
    world,
)
from tests.unit.test_studio_folder_r8 import (
    _folder,
    _get_tree,
    _is_http,
    _manifest_of,
    _put_tree,
    _revisions,
)

pytestmark = _DB_GATE

SCREEN = "export default function App() { return null }\n"


@pytest.fixture(autouse=True)
def _folder_on(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "studio_folder_orgs", "*")


def _app(mid: str) -> dict[str, str]:
    """The folder of a small app, as the one split makes it: ``app.json`` and
    ``data/visit.json``."""
    return split_folder(_manifest(mid), {})


def _new_id() -> str:
    return f"one5{TAG}-{uuid.uuid4().hex[:6]}"


async def _check(user: Any, pid: str, files: dict[str, Any]) -> Any:
    return await _call(user, packages.check_draft_tree, package_id=pid,
                       request=_Request({"files": files}))


async def _check_folder(user: Any, files: dict[str, Any]) -> Any:
    return await _call(user, packages.check_folder, request=_Request({"files": files}))


async def _make(user: Any, name: str, files: dict[str, Any]) -> Any:
    return await _call(user, packages.create_package_from_folder,
                       request=_Request({"name": name, "files": files}))


def _versions(w: Any, pid: str) -> int:
    with w.p.admin_engine.connect() as c:
        return int(c.execute(text(
            "SELECT count(*) FROM app_versions WHERE app_id = CAST(:p AS uuid)"),
            {"p": pid}).scalar())


def _row(w: Any, pid: str) -> tuple[Any, ...]:
    with w.p.admin_engine.connect() as c:
        return tuple(c.execute(text(
            "SELECT organization_id::text, owner_email, name, live_version, status "
            "FROM apps WHERE id = CAST(:p AS uuid)"), {"p": pid}).one())


def _apps_of(w: Any, email: str) -> int:
    with w.p.admin_engine.connect() as c:
        return int(c.execute(text("SELECT count(*) FROM apps WHERE owner_email = :e"),
                             {"e": email}).scalar())


# ── 1. A push makes one revision and no version ────────────────────────────


def test_r8_a_push_makes_one_revision_and_no_version(world, app_engine) -> None:  # noqa: F811
    _assert_non_priv(app_engine)
    ana = _user("ana", world.a)

    async def go() -> Any:
        pid = await _create(ana)
        read = await _get_tree(ana, pid)
        before = _revisions(world, pid)
        saved = await _put_tree(ana, pid, read["tree_sha"],
                                {"pages/App.tsx": SCREEN, "AGENTS.md": "# Rules\n"})
        return pid, before, saved

    pid, before, saved = _run(world, go)
    assert not isinstance(saved, HTTPException), saved.detail
    after = _revisions(world, pid)
    assert len(after) == len(before) + 1
    assert after[-1][1] == world.a and after[-1][2] == ana.email
    assert _versions(world, pid) == 0
    org, owner, _name, live, _status = _row(world, pid)
    assert (org, owner, live) == (world.a, ana.email, None)
    assert _stored(world, pid)[0] == {"screens/App.tsx": SCREEN, "AGENTS.md": "# Rules\n"}


# ── 2. Org A cannot push to org B, and only the owner pushes ───────────────


def test_r8_org_a_cannot_push_to_org_b_and_a_non_owner_gets_404(world, app_engine) -> None:  # noqa: F811
    _assert_non_priv(app_engine)
    ana, bob = _user("ana", world.a), _user("bob", world.a)
    ana_in_b = _user("ana", world.b)

    async def go() -> Any:
        pid = await _create(ana)
        base = (await _get_tree(ana, pid))["tree_sha"]
        before = _revisions(world, pid)
        files = {"AGENTS.md": "x\n"}
        out = {
            "b_put": await _put_tree(ana_in_b, pid, base, files),
            "b_check": await _check(ana_in_b, pid, files),
            "bob_put": await _put_tree(bob, pid, base, files),
            "bob_check": await _check(bob, pid, files),
            "unknown_check": await _check(ana, str(uuid.uuid4()), files),
        }
        return pid, before, out

    pid, before, out = _run(world, go)
    for name, found in out.items():
        assert _is_http(found, 404) and found.detail == NOT_FOUND, name
    assert _revisions(world, pid) == before
    assert _stored(world, pid) == (None, None)


# ── 3. A new name makes a private draft ────────────────────────────────────


def test_r8_a_new_name_makes_a_private_draft(world, app_engine) -> None:  # noqa: F811
    _assert_non_priv(app_engine)
    ana = _user("ana", world.a)
    mid = _new_id()
    folder = {**_app(mid), "pages/App.tsx": SCREEN, "AGENTS.md": "# Rules\n"}

    async def go() -> Any:
        made = await _make(ana, "Site visits", folder)
        if isinstance(made, HTTPException):
            return made, None
        return made, await _get_tree(ana, made["package_id"])

    made, read = _run(world, go)
    assert not isinstance(made, HTTPException), made.detail
    pid = made["package_id"]
    org, owner, name, live, _status = _row(world, pid)
    assert (org, owner, name, live) == (world.a, ana.email, "Site visits", None)
    assert _versions(world, pid) == 0
    manifest = _manifest_of(world, pid)
    assert manifest["id"] == mid and manifest["name"] == "Site visits"
    assert _stored(world, pid)[0] == {"screens/App.tsx": SCREEN, "AGENTS.md": "# Rules\n"}
    assert made["tree_sha"] == read["tree_sha"]
    assert _folder(read)["pages/App.tsx"] == SCREEN
    # Private: no install and no share row names the draft.
    with world.p.admin_engine.connect() as c:
        for table in ("app_installs", "app_shares"):
            exists = c.execute(text("SELECT to_regclass(:t)"), {"t": table}).scalar()
            if exists is None:
                continue
            count = c.execute(text(
                f"SELECT count(*) FROM {table} WHERE app_id = CAST(:p AS uuid)"),
                {"p": pid}).scalar()
            assert count == 0, table


# ── 4. A repeat id gets 409 with the existing id ───────────────────────────


def test_r8_a_repeat_id_gets_409_with_the_existing_id(world) -> None:  # noqa: F811
    ana = _user("ana", world.a)
    mid = _new_id()

    async def go() -> Any:
        first = await _make(ana, "One", _app(mid))
        before = _apps_of(world, ana.email)
        again = await _make(ana, "Two", {**_app(mid), "AGENTS.md": "x\n"})
        return first, before, again

    first, before, again = _run(world, go)
    assert not isinstance(first, HTTPException), first.detail
    assert _is_http(again, 409) and again.detail["code"] == "package_exists"
    assert again.detail["package_id"] == first["package_id"]
    assert _apps_of(world, ana.email) == before
    assert _stored(world, first["package_id"]) == (None, None)


# ── 5. A check writes nothing ──────────────────────────────────────────────


def test_r8_a_check_writes_nothing(world) -> None:  # noqa: F811
    ana = _user("ana", world.a)

    async def go() -> Any:
        pid = await _create(ana)
        before = _revisions(world, pid)
        good = await _check(ana, pid, {"AGENTS.md": "x\n"})
        other = await _check(ana, pid, {"notes/a.md": "y\n"})
        bad = await _check(ana, pid, {"data/visit.json": "{\n  \"fields\": [\n"})
        apps = _apps_of(world, ana.email)
        whole = await _check_folder(ana, _app(_new_id()))
        return pid, before, good, other, bad, apps, whole

    pid, before, good, other, bad, apps, whole = _run(world, go)
    for found in (good, other, bad, whole):
        assert not isinstance(found, HTTPException), found.detail
    assert good["ok"] is True and good["other_paths"] == []
    # The store keeps no new file outside the table, so the check names it twice.
    assert other["ok"] is False and other["other_paths"] == ["notes/a.md"]
    assert bad["ok"] is False and bad["problems"]
    assert {"file", "line", "path", "message"} <= set(bad["problems"][0])
    assert bad["problems"][0]["file"] == "data/visit.json"
    assert whole["ok"] is True, whole
    assert _revisions(world, pid) == before
    assert _stored(world, pid) == (None, None)
    assert _apps_of(world, ana.email) == apps


# ── 6. The flag ────────────────────────────────────────────────────────────


@pytest.mark.parametrize("folder_orgs,studio_orgs", [("", "*"), ("*", "")])
def test_r8_a_flag_off_org_gets_404(world, monkeypatch, folder_orgs, studio_orgs) -> None:  # noqa: F811
    ana = _user("ana", world.a)

    async def make() -> Any:
        pid = await _create(ana)
        return pid, (await _get_tree(ana, pid))["tree_sha"]

    pid, base = _run(world, make)
    apps = _apps_of(world, ana.email)
    monkeypatch.setattr(get_settings(), "studio_folder_orgs", folder_orgs)
    monkeypatch.setattr(get_settings(), "studio_orgs", studio_orgs)
    files = {"AGENTS.md": "x\n"}

    async def go() -> Any:
        return (await _put_tree(ana, pid, base, files),
                await _check(ana, pid, files),
                await _check_folder(ana, _app(_new_id())),
                await _make(ana, "Off", _app(_new_id())))

    for found in _run(world, go):
        assert _is_http(found, 404) and found.detail == NOT_FOUND
    assert _stored(world, pid) == (None, None)
    assert _apps_of(world, ana.email) == apps


# ── 7. The review fixes (STU-ONE-5 fix round 1) ────────────────────────────


def test_r8_a_check_and_a_push_agree_on_the_code_right(world) -> None:  # noqa: F811
    """Review P2b. A member without the code right checks a folder with
    ``AGENTS.md`` (the ONE-6 kit holds one). The check answers ``ok: false``
    with a ``code_off`` problem, and the push answers 403 ``code_off``. Both
    write nothing. Mutation: drop ``_code_problems`` from a check route and
    this test fails."""
    out = _user("out", world.a)
    mid = _new_id()

    async def go() -> Any:
        pid = await _create(out)
        base = (await _get_tree(out, pid))["tree_sha"]
        before = _revisions(world, pid)
        files = {"AGENTS.md": "# Rules\n"}
        checked = await _check(out, pid, files)
        pushed = await _put_tree(out, pid, base, files)
        apps = _apps_of(world, out.email)
        whole = await _check_folder(out, {**_app(mid), "AGENTS.md": "# Rules\n"})
        made = await _make(out, "Kit", {**_app(mid), "AGENTS.md": "# Rules\n"})
        bare = await _check_folder(out, _app(_new_id()))
        return pid, before, checked, pushed, apps, whole, made, bare

    pid, before, checked, pushed, apps, whole, made, bare = _run(world, go)
    for found in (checked, whole, bare):
        assert not isinstance(found, HTTPException), found.detail
    for found in (checked, whole):
        assert found["ok"] is False
        assert found["problems"][0]["code"] == "code_off"
        assert found["problems"][0]["file"] == "AGENTS.md"
    assert _is_http(pushed, 403) and pushed.detail["code"] == "code_off"
    assert _is_http(made, 403) and made.detail["code"] == "code_off"
    # A folder with no file needs no code right, as the create.
    assert bare["ok"] is True
    assert _revisions(world, pid) == before
    assert _stored(world, pid) == (None, None)
    assert _apps_of(world, out.email) == apps


def test_r8_a_stored_file_that_a_newer_rule_refuses_does_not_block_a_manifest_save(
        world) -> None:  # noqa: F811
    """Review note 5. ``check_draft_files`` runs only when a save changes the
    file map, as in ``store.save_draft_tree``. A draft whose stored files a
    newer rule refuses still saves ``app.json``, and a check of the same
    change is ``ok``. A save that changes a file still runs the rule.
    Mutation: drop *stored* from the ``studio_child.join`` call of ``PUT /tree``
    and this test fails."""
    ana = _user("ana", world.a)
    old = {"AGENTS.md": "# Rules\n", "notes/a.md": "kept\n"}
    encoded, sha = store.check_files(old)

    async def go() -> Any:
        pid = await _create(ana)
        with world.p.admin_engine.begin() as c:
            c.execute(text(
                "UPDATE apps SET draft_files = CAST(:f AS jsonb), draft_files_sha256 = :s "
                "WHERE id = CAST(:p AS uuid)"), {"f": encoded, "s": sha, "p": pid})
        read = await _get_tree(ana, pid)
        app = json.loads(_folder(read)["app.json"])
        app["name"] = "Visits renamed"
        change = {"app.json": json.dumps(app)}
        checked = await _check(ana, pid, change)
        named = await _put_tree(ana, pid, read["tree_sha"], change)
        filed = await _put_tree(ana, pid, named["tree_sha"], {"AGENTS.md": "two\n"}) \
            if not isinstance(named, HTTPException) else None
        return pid, checked, named, filed

    pid, checked, named, filed = _run(world, go)
    assert not isinstance(named, HTTPException), named.detail
    assert checked["ok"] is True, checked
    assert _manifest_of(world, pid)["name"] == "Visits renamed"
    assert _is_http(filed, 422)
    assert _stored(world, pid)[0] == old


# ── 8. A refusal says why (STU-CAP-4, task 7368) ───────────────────────────


def test_r8_a_folder_over_the_limit_says_why_and_writes_nothing(world) -> None:  # noqa: F811
    """Mutation: let ``FilesLimitExceeded`` escape ``studio_checks.join_checked`` -> the check is a 422."""
    ana = _user("ana", world.a)
    big = {"pages/map/index.tsx": SCREEN, "pages/map/data.ts": "\n" * (store.MAX_FILES_BYTES // 2)}
    bom = {"pages/map/index.tsx": SCREEN, "pages/map/csv.ts": "const a = 1\n// \ufeff\n"}

    async def go() -> Any:
        pid = await _create(ana)
        base = (await _get_tree(ana, pid))["tree_sha"]
        before = _revisions(world, pid)
        apps = _apps_of(world, ana.email)
        return (pid, before, apps, await _check(ana, pid, big),
                await _check_folder(ana, {**_app(_new_id()), **big}),
                await _put_tree(ana, pid, base, big),
                await _make(ana, "Too big", {**_app(_new_id()), **big}),
                await _check(ana, pid, bom))

    pid, before, apps, checked, whole, pushed, made, hidden = _run(world, go)
    for found in (checked, whole):
        assert not isinstance(found, HTTPException), found.detail
        assert found["ok"] is False and len(found["problems"]) == 1
        assert found["problems"][0]["code"] == "limit_exceeded"
    for refused in (pushed, made):
        assert _is_http(refused, 422) and refused.detail["code"] == "limit_exceeded"
        assert refused.detail["limit"] == checked["problems"][0]["limit"]
        assert refused.detail["limit"]["bytes"] > store.MAX_FILES_BYTES
        assert refused.detail["limit"]["largest"][0]["file"] == "pages/map/data.ts"
    [problem] = hidden["problems"]
    assert (problem["file"], problem["line"]) == ("pages/map/csv.ts", 2)
    assert _revisions(world, pid) == before
    assert _stored(world, pid) == (None, None)
    assert _apps_of(world, ana.email) == apps
