"""STU-MCP S1 (``ai_studio.md`` §6.9, task 6505): a publish by ``tree_sha`` on a real database (R8).

Without the database every test here SKIPS, and the run reads green. A skip
is not a pass.

**Acceptance.** A stale ``tree_sha`` writes no version, also when a save lands
between the checks and the lock. A match publishes the draft files. The same
draft never makes a second version. A screen with a known fault does not
publish. With ``STUDIO_MCP_PUBLISH_ORGS`` off, an agent gets 404 and a person
publishes as before.

**S2 (task 6506).** An overwrite makes one revision. The app keeps its id, its
logo, its graphics and its logic files, and a revert brings the old draft back. A member who
sees the app and does not own it reads the owner, and no other member does.
"""
from __future__ import annotations

import dataclasses
import json
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_auth.roles import AgentScope
from acb_common import get_settings
from acb_common.db import tenant_session
from acb_common.studio_manifest import manifest_hash
from fastapi import HTTPException
from gateway.routes.studio import packages
from gateway.studio import code_right, screen_checks
from gateway.studio import packages_store as store
from sqlalchemy import text

from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_studio_draft_files_r8 import (  # noqa: F401 - fixtures
    _assert_non_priv,
    _call,
    _create,
    _each,
    _Request,
    _run,
    _user,
    world,
)
from tests.unit.test_studio_folder_r8 import (
    MODULE,
    _folder,
    _get_tree,
    _is_http,
    _manifest_of,
    _put_tree,
    _revisions,
)

pytestmark = _DB_GATE

SCREEN = "export default function App() { return null }\n"
BAD = 'import pad from "left-pad";\nexport default () => pad;\n'
VIA = "mcp:claude.ai:claude-code"


@pytest.fixture(autouse=True)
def _flags(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("studio_folder_orgs", "studio_mcp_publish_orgs", "studio_code_open_orgs"):
        monkeypatch.setattr(get_settings(), name, "*")

    async def none(*_: Any, **__: Any) -> dict[str, Any]:
        return {}

    monkeypatch.setattr(screen_checks, "read_checks", none)


def _agent(key: str, org: str) -> Any:
    return dataclasses.replace(_user(key, org), agent=AgentScope(
        connection_id="c1", scopes=("studio:write", "studio:release"), actor_via=VIA))


async def _publish(user: Any, pid: str, body: dict[str, Any]) -> Any:
    return await _call(user, packages.publish, package_id=pid, request=_Request(body))


async def _draft(user: Any, files: dict[str, str]) -> tuple[str, str]:
    pid = await _create(user)
    base = (await _get_tree(user, pid))["tree_sha"]
    saved = await _put_tree(user, pid, base, files)
    assert not isinstance(saved, HTTPException), saved.detail
    return pid, saved["tree_sha"]


def _rows(w: Any, sql: str, pid: str) -> list[tuple[Any, ...]]:
    with w.p.admin_engine.connect() as c:
        return [tuple(r) for r in c.execute(text(sql), {"p": pid})]


def _versions(w: Any, pid: str) -> list[int]:
    return [r[0] for r in _rows(w, "SELECT version FROM app_versions WHERE app_id = "
                                   "CAST(:p AS uuid) ORDER BY version", pid)]


def _publish_audits(w: Any, pid: str) -> list[dict[str, Any]]:
    found = _rows(w, "SELECT detail FROM app_audit WHERE app_id = CAST(:p AS uuid) "
                     "AND kind = 'publish' ORDER BY id", pid)
    return [json.loads(r[0]) if isinstance(r[0], str) else dict(r[0]) for r in found]


def test_r8_an_agent_publishes_the_draft_that_it_names_once(world, app_engine) -> None:  # noqa: F811
    _assert_non_priv(app_engine)
    ana = _agent("ana", world.a)

    async def go() -> Any:
        pid, tree = await _draft(ana, {"pages/App.tsx": SCREEN})
        first = await _publish(ana, pid, {"tree_sha": tree, "notes": "One"})
        again = await _publish(ana, pid, {"tree_sha": tree})
        return pid, first, again

    pid, first, again = _run(world, go)
    for found in (first, again):
        assert not isinstance(found, HTTPException), found.detail
    assert first["created"] is True and first["version"]["version"] == 1
    assert first["unchecked_screens"] == ["pages/App.tsx"]
    assert first["installs_behind"] == [] and first["shared_people"] == 0
    # One draft, one version.
    assert again["created"] is False and again["version"]["version"] == 1
    assert _versions(world, pid) == [1]
    assert [d.get("via") for d in _publish_audits(world, pid)] == [VIA]


@pytest.mark.parametrize("key,value", [
    ("assets", {"hero": {"stamp": "c" * 64, "kind": "banner"}}), ("logo", "a" * 12)])
def test_r8_a_draft_with_a_new_picture_is_not_live_already(
        world, key: str, value: Any) -> None:  # noqa: F811
    """``tree_sha`` leaves the graphics and the logo out. So the same ``tree_sha``
    makes version 2 when only a picture changed, and a repeat makes no version 3."""
    ana = _agent("ana", world.a)

    async def go() -> Any:
        pid, tree = await _draft(ana, {"pages/App.tsx": SCREEN})
        first = await _publish(ana, pid, {"tree_sha": tree})
        with world.p.admin_engine.begin() as c:
            c.execute(text("UPDATE apps SET manifest = CAST(manifest AS jsonb) || "
                           "CAST(:m AS jsonb) WHERE id = CAST(:p AS uuid)"),
                      {"m": json.dumps({key: value}), "p": pid})
        assert (await _get_tree(ana, pid))["tree_sha"] == tree
        return pid, first, await _publish(ana, pid, {"tree_sha": tree}), await _publish(
            ana, pid, {"tree_sha": tree})

    pid, first, second, again = _run(world, go)
    for found in (first, second, again):
        assert not isinstance(found, HTTPException), found.detail
    assert [(f["created"], f["version"]["version"]) for f in (first, second, again)] == [
        (True, 1), (True, 2), (False, 2)]
    live = _rows(world, "SELECT manifest FROM app_versions WHERE app_id = CAST(:p AS uuid) "
                        "AND version = 2", pid)[0][0]
    assert (json.loads(live) if isinstance(live, str) else live)[key] == value


def test_r8_a_stale_tree_sha_writes_no_version(world, monkeypatch) -> None:  # noqa: F811
    """Done-when 2. The first call is stale before the checks. The second one
    goes stale after the checks, so only the compare under the row lock stops it."""
    ana = _agent("ana", world.a)
    checks = packages._tree_checks

    async def go() -> Any:
        pid, old = await _draft(ana, {"pages/App.tsx": SCREEN})
        new = (await _put_tree(ana, pid, old, {"AGENTS.md": "# Rules\n"}))["tree_sha"]
        early = await _publish(ana, pid, {"tree_sha": old})

        async def then_a_save(user: Any, p: str, tree: str) -> list[str]:
            found = await checks(user, p, tree)
            saved = await _put_tree(ana, pid, new, {"AGENTS.md": "# Other\n"})
            assert not isinstance(saved, HTTPException)
            return found

        monkeypatch.setattr(packages, "_tree_checks", then_a_save)
        late = await _publish(ana, pid, {"tree_sha": new})
        return pid, early, late

    pid, early, late = _run(world, go)
    for found in (early, late):
        assert _is_http(found, 409) and found.detail["code"] == "draft_changed"
    assert _versions(world, pid) == []


def test_r8_a_screen_with_a_known_fault_does_not_publish(world, monkeypatch) -> None:  # noqa: F811
    """Done-when 3. A refused import, and an error that a browser found."""
    ana = _agent("ana", world.a)

    async def go() -> Any:
        bad, bad_tree = await _draft(ana, {"pages/App.tsx": BAD})
        imports = await _publish(ana, bad, {"tree_sha": bad_tree})

        async def failed(_org: str, _who: str, _pid: str, _sha: str, screens: Any,
                         **_: Any) -> dict[str, Any]:
            return {s: {"ok": False, "errors": ["Line 1: no such name"]} for s in screens}

        pid, tree = await _draft(ana, {"pages/App.tsx": SCREEN})
        with monkeypatch.context() as m:
            m.setattr(screen_checks, "read_checks", failed)
            compiled = await _publish(ana, pid, {"tree_sha": tree})

        async def down(*_: Any, **__: Any) -> Any:
            raise screen_checks.CheckUnavailable("redis")

        with monkeypatch.context() as m:
            m.setattr(screen_checks, "read_checks", down)
            no_redis = await _publish(ana, pid, {"tree_sha": tree})
        return bad, imports, compiled, no_redis

    bad, imports, compiled, no_redis = _run(world, go)
    assert _is_http(imports, 422) and "left-pad" in imports.detail["errors"][0]["message"]
    assert imports.detail["errors"][0]["file"] == "pages/App.tsx"
    assert _versions(world, bad) == []
    assert _is_http(compiled, 422)
    assert compiled.detail["errors"][0]["message"] == "Line 1: no such name"
    # A Redis fault stops nothing. It names the screen as not compiled.
    assert not isinstance(no_redis, HTTPException), no_redis.detail
    assert no_redis["unchecked_screens"] == ["pages/App.tsx"]


def test_r8_the_flag_gates_an_agent_and_never_a_person(world, monkeypatch) -> None:  # noqa: F811
    """Done-when 4, and the two forms of the body."""
    ana, person = _agent("ana", world.a), _user("ana", world.a)
    bob, other_org = _agent("bob", world.a), _agent("ana", world.b)

    async def go() -> Any:
        pid, tree = await _draft(person, {"pages/App.tsx": SCREEN})
        out = {"no_tree": await _publish(ana, pid, {}),
               "both": await _publish(ana, pid, {"tree_sha": tree, "based_on": tree}),
               "bob": await _publish(bob, pid, {"tree_sha": tree}),
               "org_b": await _publish(other_org, pid, {"tree_sha": tree})}
        monkeypatch.setattr(get_settings(), "studio_mcp_publish_orgs", "")
        out["off"] = await _publish(ana, pid, {"tree_sha": tree})
        before = _versions(world, pid)
        return pid, out, before, await _publish(person, pid, {"tree_sha": tree})

    pid, out, before, by_person = _run(world, go)
    for name, status in (("no_tree", 422), ("both", 422), ("bob", 404), ("org_b", 404),
                         ("off", 404)):
        assert _is_http(out[name], status), name
    assert before == []
    assert not isinstance(by_person, HTTPException), by_person.detail
    assert _versions(world, pid) == [1]
    assert ["via" in d for d in _publish_audits(world, pid)] == [False]


# STU-MCP S2: the overwrite, and the refusal that names the owner

LOGO = "a" * 12
#: ART-1. The graphics map of the stored draft, and one of another app.
GRAPHICS = {"hero": {"stamp": "c" * 64, "kind": "icon"}}
OTHER_GRAPHICS = {"flag": {"stamp": "d" * 64, "kind": "icon"}}


async def _replace(user: Any, pid: str, base: str, files: dict[str, Any], **more: Any) -> Any:
    return await _call(user, packages.save_draft_tree, package_id=pid,
                       request=_Request({"base": base, "files": files, "replace": True, **more}))


async def _check(user: Any, pid: str, files: dict[str, Any]) -> Any:
    return await _call(user, packages.check_draft_tree, package_id=pid,
                       request=_Request({"files": files, "replace": True}))


def _other_app(name: str = "Other app") -> dict[str, str]:
    """The folder of another app: its own id, its own logo, its own graphics, and a screen."""
    return {"app.json": json.dumps({"id": "other-app", "name": name, "purpose": "Another app.",
                                    "studio": 1, "logo": "b" * 12,
                                    "assets": OTHER_GRAPHICS}),
            "pages/New.tsx": SCREEN}


def _seed(w: Any, pid: str) -> None:
    """A stored module, logo stamp and graphics map, as their own routes leave them."""
    with w.p.admin_engine.begin() as c:
        row = c.execute(text("SELECT draft_files FROM apps WHERE id = CAST(:p AS uuid)"),
                        {"p": pid}).scalar()
        files = json.loads(row) if isinstance(row, str) else dict(row or {})
        files |= {f"modules/count/{k}": v for k, v in MODULE.items()}
        encoded, sha = store.check_draft_files(files)
        c.execute(text("UPDATE apps SET draft_files = CAST(:f AS jsonb), draft_files_sha256 = :s, "
                       "manifest = CAST(manifest AS jsonb) || CAST(:l AS jsonb) "
                       "WHERE id = CAST(:p AS uuid)"),
                  {"f": encoded, "s": sha, "l": json.dumps({"logo": LOGO, "assets": GRAPHICS}),
                   "p": pid})


def test_r8_an_overwrite_keeps_the_id_the_logo_the_graphics_and_the_logic(
        world, monkeypatch) -> None:  # noqa: F811
    monkeypatch.setattr(get_settings(), "studio_revisions_orgs", "*")
    ana = _agent("ana", world.a)

    async def go() -> Any:
        pid, _ = await _draft(ana, {"pages/App.tsx": SCREEN, "AGENTS.md": "# Old\n"})
        _seed(world, pid)
        # The seed skipped the history, so one save brings the history up to date.
        seeded = (await _get_tree(ana, pid))["tree_sha"]
        assert "tree_sha" in await _put_tree(ana, pid, seeded, {"AGENTS.md": "# Rules\n"})
        old, was = await _get_tree(ana, pid), _manifest_of(world, pid)
        before = _revisions(world, pid)
        checked = await _check(ana, pid, _other_app())
        saved = await _replace(ana, pid, old["tree_sha"], _other_app())
        assert not isinstance(saved, HTTPException), saved.detail
        now, revisions = await _get_tree(ana, pid), _revisions(world, pid)
        stale = await _replace(ana, pid, old["tree_sha"], _other_app("Third"))
        changed = await _replace(ana, pid, now["tree_sha"], {
            **_other_app(), "logic/count/main.py": "print(2)\n"})
        back = await _call(ana, packages.revert_draft_revision, package_id=pid,
                           seq=str(before[-1][0]),
                           based_on=manifest_hash(_manifest_of(world, pid)))
        undone = await _get_tree(ana, pid)
        return pid, old, was, before, checked, saved, now, revisions, stale, changed, back, undone

    (pid, old, was, before, checked, saved, now, revisions, stale, changed,
     back, undone) = _run(world, go)
    assert not isinstance(checked, HTTPException) and checked["ok"] is True, checked
    folder, logic = _folder(now), {f"logic/count/{k}" for k in MODULE}
    assert set(folder) == {"app.json", "pages/New.tsx", *logic}
    assert saved["kept"] == sorted(logic) and now["tree_sha"] == saved["tree_sha"]
    assert len(revisions) == len(before) + 1
    assert json.loads(folder["app.json"])["id"] == was["id"] != "other-app"
    assert json.loads(folder["app.json"])["name"] == "Other app"
    assert json.loads(folder["app.json"])["logo"] == LOGO
    assert json.loads(folder["app.json"])["assets"] == GRAPHICS
    assert _is_http(stale, 409) and stale.detail["code"] == "draft_changed"
    assert _is_http(changed, 409) and changed.detail["code"] == "module_read_only"
    # Undo in Studio brings the old draft back, with each screen and each file.
    assert not isinstance(back, HTTPException), back.detail
    before_files, after_files = _folder(old), _folder(undone)
    assert before_files.pop("app.json") and after_files.pop("app.json")
    assert after_files == before_files and before_files["pages/App.tsx"] == SCREEN
    after = _manifest_of(world, pid)
    assert (after["name"], after["id"], after["logo"]) == (was["name"], was["id"], LOGO)


def test_r8_an_overwrite_that_drops_code_needs_the_code_right(world) -> None:  # noqa: F811
    """A revert asks the code right. So with code paused, an overwrite with the
    JSON files alone must not remove a screen that the owner cannot bring back.
    A push of the JSON files without ``replace`` still saves."""
    ana = _agent("ana", world.a)
    bare = {"app.json": _other_app()["app.json"]}

    async def go() -> Any:
        pid, tree = await _draft(ana, {"pages/App.tsx": SCREEN})
        async with tenant_session(world.a) as db:
            await code_right.pause_code(db, by=ana.email)
        checked = await _check(ana, pid, bare)
        dropped = await _replace(ana, pid, tree, bare)
        kept = await _get_tree(ana, pid)
        same = json.loads(_folder(kept)["app.json"])
        saved = await _put_tree(ana, pid, tree, {
            "app.json": json.dumps({**same, "name": "Renamed"})})
        async with tenant_session(world.a) as db:
            await code_right.resume_code(db, by=ana.email)
        gone = await _replace(ana, pid, saved["tree_sha"], bare)
        return tree, checked, dropped, kept, saved, gone

    tree, checked, dropped, kept, saved, gone = _run(world, go)
    assert checked["ok"] is False and checked["problems"][0]["code"] == "code_paused"
    assert _is_http(dropped, 403) and dropped.detail["code"] == "code_paused"
    assert kept["tree_sha"] == tree and "pages/App.tsx" in _folder(kept)
    assert not isinstance(saved, HTTPException), saved.detail
    assert not isinstance(gone, HTTPException), gone.detail


def test_r8_the_check_names_a_logic_file_that_the_push_refuses(world) -> None:  # noqa: F811
    ana = _agent("ana", world.a)

    async def go() -> Any:
        pid, _ = await _draft(ana, {"AGENTS.md": "# Rules\n"})
        _seed(world, pid)
        tree, out = (await _get_tree(ana, pid))["tree_sha"], []
        for path in ("logic/count/main.py", "logic/zed/main.py"):
            files = {**_other_app(), path: "print(2)\n"}
            out.append((path, await _check(ana, pid, files),
                        await _replace(ana, pid, tree, files)))
        return out

    for path, checked, pushed in _run(world, go):
        assert checked["ok"] is False, path
        assert [p["file"] for p in checked["problems"]] == [path]
        assert _is_http(pushed, 409) and pushed.detail["code"] == "module_read_only"


def test_r8_the_flag_gates_replace(world, monkeypatch) -> None:  # noqa: F811
    ana, person = _agent("ana", world.a), _user("ana", world.a)

    async def go() -> Any:
        pid, tree = await _draft(person, {"pages/App.tsx": SCREEN})
        null = await _replace(ana, pid, tree, {**_other_app(), "AGENTS.md": None})
        word = await _replace(ana, pid, tree, _other_app(), replace="yes")
        monkeypatch.setattr(get_settings(), "studio_mcp_publish_orgs", "")
        before = _revisions(world, pid)
        return (null, word, await _replace(ana, pid, tree, _other_app()),
                await _replace(person, pid, tree, _other_app()),
                before == _revisions(world, pid))

    null, word, agent, by_person, same = _run(world, go)
    assert _is_http(null, 422) and _is_http(word, 422)
    assert _is_http(agent, 404) and _is_http(by_person, 422)
    assert same


def test_r8_only_a_member_who_sees_the_app_reads_its_owner(world, monkeypatch) -> None:  # noqa: F811
    monkeypatch.setattr(get_settings(), "package_host_orgs", "*")
    ana, bob, other = _agent("ana", world.a), _agent("bob", world.a), _agent("bob", world.b)

    async def ask(who: Any, pid: str, tree: str) -> list[Any]:
        return [await _get_tree(who, pid), await _replace(who, pid, tree, _other_app()),
                await _check(who, pid, _other_app()),
                await _publish(who, pid, {"tree_sha": tree})]

    async def go() -> Any:
        pid, tree = await _draft(ana, {"AGENTS.md": "# Rules\n"})
        hidden = await ask(bob, pid, tree)
        live = await _publish(ana, pid, {"tree_sha": tree})
        assert not isinstance(live, HTTPException), live.detail
        with world.p.admin_engine.begin() as c:
            c.execute(text(
                "INSERT INTO package_install (organization_id, app_id, version, scope_kind, "
                "scope_subject, installed_by) SELECT organization_id, id, 1, 'org', "
                "'org', owner_email FROM apps WHERE id = CAST(:p AS uuid)"),
                {"p": pid})
        seen, person = await ask(bob, pid, tree), await _get_tree(_user("bob", world.a), pid)
        org_b = await ask(other, pid, tree)
        monkeypatch.setattr(get_settings(), "studio_mcp_publish_orgs", "")
        return hidden, seen, person, org_b, await _get_tree(bob, pid), _versions(world, pid)

    hidden, seen, person, org_b, off, versions = _run(world, go)
    assert all(_is_http(f, 404) for f in (*hidden, *org_b, person, off))
    for found in seen:
        assert _is_http(found, 403), found
        assert (found.detail["code"], found.detail["owner"]) == ("not_app_owner", ana.email)
    assert versions == [1]


def test_r8_the_answer_names_who_sees_the_new_version(world, monkeypatch) -> None:  # noqa: F811
    """§6.9 rule 8, with the package host on: the org and the group install that
    kept version 1, and the one person whom the owner shared with. A consent row
    of another member does not count."""
    monkeypatch.setattr(get_settings(), "package_host_orgs", "*")
    ana, bob = _agent("ana", world.a), _agent("bob", world.a)

    async def go() -> Any:
        pid, tree = await _draft(ana, {"AGENTS.md": "# One\n"})
        first = await _publish(ana, pid, {"tree_sha": tree})
        assert not isinstance(first, HTTPException), first.detail
        with world.p.admin_engine.begin() as c:
            for kind, subject in (("org", "org"), ("group", "group:ops")):
                c.execute(text(
                    "INSERT INTO package_install (organization_id, app_id, version, scope_kind, "
                    "scope_subject, installed_by) SELECT organization_id, id, 1, :k, :s, "
                    "owner_email FROM apps WHERE id = CAST(:p AS uuid)"),
                    {"p": pid, "k": kind, "s": subject})
            for subject, by in ((bob.email, ana.email), ("eve@x.test", "eve@x.test")):
                c.execute(text(
                    "INSERT INTO app_grants (organization_id, app_id, subject, role, granted_by) "
                    "SELECT organization_id, id, :s, 'use', :b FROM apps "
                    "WHERE id = CAST(:p AS uuid)"), {"p": pid, "s": subject, "b": by})
        saved = await _put_tree(ana, pid, tree, {"AGENTS.md": "# Two\n"})
        return first, await _publish(ana, pid, {"tree_sha": saved["tree_sha"]})

    first, second = _run(world, go)
    assert first["installs_behind"] == [] and first["shared_people"] == 0
    assert not isinstance(second, HTTPException), second.detail
    assert second["installs_behind"] == [
        {"scope": "org", "version": 1}, {"scope": "group:ops", "version": 1}]
    assert second["shared_people"] == 1


def test_r8_a_live_draft_with_a_later_fault_still_reads_as_live(world, monkeypatch) -> None:  # noqa: F811
    """Rule 5. A browser finds a fault after the publish. The same draft is
    live, so the call says so, and never "nothing went live"."""
    ana = _agent("ana", world.a)

    async def failed(_org: str, _who: str, _pid: str, _sha: str, screens: Any,
                     **_: Any) -> dict[str, Any]:
        return {s: {"ok": False, "errors": ["Line 1: no such name"]} for s in screens}

    async def go() -> Any:
        pid, tree = await _draft(ana, {"pages/App.tsx": SCREEN})
        await _publish(ana, pid, {"tree_sha": tree})
        monkeypatch.setattr(screen_checks, "read_checks", failed)
        return pid, await _publish(ana, pid, {"tree_sha": tree})

    pid, again = _run(world, go)
    assert not isinstance(again, HTTPException), again.detail
    assert again["created"] is False and _versions(world, pid) == [1]
