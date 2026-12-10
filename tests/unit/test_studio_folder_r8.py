"""The draft of a Studio app as a folder, on a real database (WS-STU ONE-3, R8).

Spec: ``project-docs/specs/ai_studio.md`` §6.5, "The format rules of the join"
(task 5275). Code: ``acb_common/studio_folder.py`` (the one join and split),
``gateway/studio/packages_store.py`` (``get_draft_tree`` and
``save_draft_tree``) and the two routes ``GET`` and ``PUT
/studio/packages/{id}/tree`` of ``gateway/routes/studio/packages.py``. The pure
half is ``test_studio_folder.py``.

The world is the world of ``test_studio_draft_files_r8.py``: each member holds
a REAL system role of org A, ana and bob may write code, and out may not. Each
statement runs on a phase-4 promoted scratch database as the non-privileged
app role, so FORCE RLS binds.

Run (a PRIVATE ladder database, one R8 suite at a time)::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_studio_folder_r8.py -v -rs

Without the database every test here SKIPS, and the run reads green. A skip
is not a pass. ``tests/fences.json`` names this file in ``must_run``.

**Acceptance (ONE-3).**

1. One folder save writes ONE revision, in the org of the member, with the
   manifest and the files.
2. A stale base writes nothing and gets 409 ``draft_changed``.
3. Org B, another member and an unknown id get the one 404 body.
4. A changed ``logic/*`` file gets 409 ``module_read_only``.
5. With ``STUDIO_FOLDER_ORGS`` off, both routes answer 404.
6. A folder that the validator refuses gets 422 with ``{file, line, path,
   message}``, and nothing is written.
7. A member without the code right saves ``app.json``, and a file change of
   that member gets 403 ``code_off``.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import get_settings
from acb_common.db import tenant_session
from acb_common.studio_folder import tree_sha
from acb_common.studio_manifest import manifest_hash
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
    _assert_non_priv,
    _call,
    _create,
    _each,
    _Request,
    _run,
    _stored,
    _user,
    world,
)

pytestmark = _DB_GATE

MODULE = {"SKILL.md": "# Count\n", "tool.json": "{\"name\": \"count\"}",
          "main.py": "print(1)\n", "requirements.lock": "", "smoke.json": "{}"}
SCREEN = "export default function App() { return null }\n"
CREW = {"name": "crew", "fields": [{"key": "who", "type": "text"}]}


@pytest.fixture(autouse=True)
def _folder_on(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "studio_folder_orgs", "*")


async def _get_tree(user: Any, pid: str) -> Any:
    return await _call(user, packages.get_draft_tree, package_id=pid)


async def _put_tree(user: Any, pid: str, base: str, files: dict[str, Any]) -> Any:
    return await _call(user, packages.save_draft_tree, package_id=pid,
                       request=_Request({"base": base, "files": files}))


def _folder(answer: dict[str, Any]) -> dict[str, str]:
    return {f["path"]: f["text"] for f in answer["files"]}


def _revisions(w: Any, pid: str) -> list[tuple[Any, ...]]:
    """Each revision of a package as the superuser, oldest first: its seq, its
    org, its author and its file hash."""
    with w.p.admin_engine.connect() as c:
        return [tuple(r) for r in c.execute(text(
            "SELECT seq, organization_id::text, author, files_sha256, manifest_hash "
            "FROM studio_draft_revisions WHERE app_id = CAST(:p AS uuid) ORDER BY seq"),
            {"p": pid}).all()]


def _manifest_of(w: Any, pid: str) -> dict[str, Any]:
    with w.p.admin_engine.connect() as c:
        doc = c.execute(text("SELECT manifest FROM apps WHERE id = CAST(:p AS uuid)"),
                        {"p": pid}).scalar()
    return json.loads(doc) if isinstance(doc, str) else dict(doc)


def _is_http(found: Any, status: int) -> bool:
    return isinstance(found, HTTPException) and found.status_code == status


# ── 1. One save, one revision, in the org of the member ────────────────────


def test_r8_a_folder_save_writes_one_revision_in_the_org_of_the_member(
        world, app_engine) -> None:  # noqa: F811
    _assert_non_priv(app_engine)
    ana = _user("ana", world.a)

    async def go() -> Any:
        pid = await _create(ana)
        read = await _get_tree(ana, pid)
        before = _revisions(world, pid)
        saved = await _put_tree(ana, pid, read["tree_sha"], {
            "data/crew.json": json.dumps(CREW, indent=2),
            "pages/App.tsx": SCREEN,
            "AGENTS.md": "# Rules\n",
        })
        again = await _get_tree(ana, pid)
        return pid, read, before, saved, again

    pid, read, before, saved, again = _run(world, go)
    assert not isinstance(saved, HTTPException), saved.detail
    assert sorted(_folder(read)) == ["app.json", "data/visit.json"]
    after = _revisions(world, pid)
    assert len(after) == len(before) + 1
    _seq, org, author, files_sha, m_hash = after[-1]
    assert org == world.a and author == ana.email
    manifest = _manifest_of(world, pid)
    assert [o["name"] for o in manifest["objects"]] == ["visit", "crew"]
    # The record actions of the new object, as PUT /draft adds them.
    assert "crew_list" in saved["record_actions"]["added"]
    assert {"id": "crew_list", "uses": "object:crew.list"} in manifest["actions"]
    files = {"screens/App.tsx": SCREEN, "AGENTS.md": "# Rules\n"}
    stored_files, stored_sha = _stored(world, pid)
    assert stored_files == files and stored_sha == files_sha
    assert m_hash == manifest_hash(manifest)
    assert saved["tree_sha"] == again["tree_sha"] == tree_sha(manifest_hash(manifest), stored_sha)
    assert _folder(again)["pages/App.tsx"] == SCREEN
    assert {f["path"]: f["sha"] for f in again["files"]}["AGENTS.md"] == (
        hashlib.sha256(b"# Rules\n").hexdigest())


def test_r8_a_save_that_changes_nothing_writes_no_revision(world) -> None:  # noqa: F811
    ana = _user("ana", world.a)

    async def go() -> Any:
        pid = await _create(ana)
        read = await _get_tree(ana, pid)
        before = _revisions(world, pid)
        saved = await _put_tree(ana, pid, read["tree_sha"], {})
        return pid, read, before, saved

    pid, read, before, saved = _run(world, go)
    assert not isinstance(saved, HTTPException), saved.detail
    assert saved["tree_sha"] == read["tree_sha"]
    assert _revisions(world, pid) == before


# ── 2. A stale base ────────────────────────────────────────────────────────


def test_r8_a_stale_base_writes_nothing_and_gets_409(world) -> None:  # noqa: F811
    ana = _user("ana", world.a)

    async def go() -> Any:
        pid = await _create(ana)
        read = await _get_tree(ana, pid)
        first = await _put_tree(ana, pid, read["tree_sha"], {"AGENTS.md": "one\n"})
        before = _revisions(world, pid)
        stale = await _put_tree(ana, pid, read["tree_sha"], {"AGENTS.md": "two\n"})
        # The store checks the base again under its row lock.
        async with tenant_session(world.a) as db:
            try:
                await store.save_draft_tree(
                    db, ana.email, pid, _manifest_of(world, pid), {"AGENTS.md": "three\n"},
                    base=read["tree_sha"], author=store.member_author(ana.email),
                    studio_held=True)
                locked: Any = None
            except store.DraftChanged as exc:
                locked = exc
        return pid, first, before, stale, locked

    pid, first, before, stale, locked = _run(world, go)
    assert not isinstance(first, HTTPException), first.detail
    assert _is_http(stale, 409) and stale.detail["code"] == "draft_changed"
    assert isinstance(locked, store.DraftChanged)
    assert _revisions(world, pid) == before
    assert _stored(world, pid)[0] == {"AGENTS.md": "one\n"}


# ── 3. Only the owner, only the org ────────────────────────────────────────


def test_r8_org_b_another_member_and_an_unknown_id_get_404(world, app_engine) -> None:  # noqa: F811
    _assert_non_priv(app_engine)
    ana, bob = _user("ana", world.a), _user("bob", world.a)
    ana_in_b = _user("ana", world.b)

    async def go() -> Any:
        pid = await _create(ana)
        read = await _get_tree(ana, pid)
        base = read["tree_sha"]
        unknown = str(uuid.uuid4())
        out = {
            "bob_get": await _get_tree(bob, pid),
            "bob_put": await _put_tree(bob, pid, base, {"AGENTS.md": "bob\n"}),
            "b_get": await _get_tree(ana_in_b, pid),
            "b_put": await _put_tree(ana_in_b, pid, base, {"AGENTS.md": "b\n"}),
            "unknown_get": await _get_tree(ana, unknown),
            "unknown_put": await _put_tree(ana, unknown, base, {"AGENTS.md": "x\n"}),
        }
        async with tenant_session(world.b) as db:
            out["b_store"] = await store.get_draft_tree(db, ana.email, pid)
        return pid, out

    pid, out = _run(world, go)
    for name in ("bob_get", "bob_put", "b_get", "b_put", "unknown_get", "unknown_put"):
        assert _is_http(out[name], 404) and out[name].detail == NOT_FOUND, name
    assert out["b_store"] is None
    assert _stored(world, pid) == (None, None)


# ── 4. A module stays as it is ─────────────────────────────────────────────


def test_r8_a_changed_logic_file_gets_409_module_read_only(world) -> None:  # noqa: F811
    ana = _user("ana", world.a)

    async def go() -> Any:
        pid = await _create(ana)
        async with tenant_session(world.a) as db:
            await store.merge_module_files(db, ana.email, pid, "count", MODULE, based_on=None,
                                           studio_held=True)
        read = await _get_tree(ana, pid)
        before = _revisions(world, pid)
        changed = await _put_tree(ana, pid, read["tree_sha"],
                                  {"logic/count/main.py": "print(2)\n"})
        dropped = await _put_tree(ana, pid, read["tree_sha"], {"logic/count/main.py": None})
        return pid, read, before, changed, dropped

    pid, read, before, changed, dropped = _run(world, go)
    assert _folder(read)["logic/count/main.py"] == "print(1)\n"
    for found in (changed, dropped):
        assert _is_http(found, 409) and found.detail["code"] == "module_read_only"
    assert _revisions(world, pid) == before
    assert _stored(world, pid)[0]["modules/count/main.py"] == "print(1)\n"


# ── 5. The flag ────────────────────────────────────────────────────────────


@pytest.mark.parametrize("folder_orgs,studio_orgs", [("", "*"), ("*", "")])
def test_r8_the_flag_off_gives_404(world, monkeypatch, folder_orgs, studio_orgs) -> None:  # noqa: F811
    ana = _user("ana", world.a)

    async def make() -> Any:
        pid = await _create(ana)
        return pid, (await _get_tree(ana, pid))["tree_sha"]

    pid, base = _run(world, make)
    monkeypatch.setattr(get_settings(), "studio_folder_orgs", folder_orgs)
    monkeypatch.setattr(get_settings(), "studio_orgs", studio_orgs)

    async def go() -> Any:
        return (await _get_tree(ana, pid),
                await _put_tree(ana, pid, base, {"AGENTS.md": "x\n"}))

    for found in _run(world, go):
        assert _is_http(found, 404) and found.detail == NOT_FOUND
    assert _stored(world, pid) == (None, None)


# ── 6. The problems of a folder ────────────────────────────────────────────


def test_r8_a_refused_folder_is_422_with_its_file_and_line(world) -> None:  # noqa: F811
    ana = _user("ana", world.a)

    async def go() -> Any:
        pid = await _create(ana)
        read = await _get_tree(ana, pid)
        visit = _folder(read)["data/visit.json"].replace('"type": "text"', '"type": "nope"', 1)
        before = _revisions(world, pid)
        refused = await _put_tree(ana, pid, read["tree_sha"], {"data/visit.json": visit})
        broken = await _put_tree(ana, pid, read["tree_sha"], {"app.json": "{\n  \"id\": \n"})
        bad_path = await _put_tree(ana, pid, read["tree_sha"], {"README.md": "x"})
        collision = await _put_tree(ana, pid, read["tree_sha"], {"screens/App.tsx": SCREEN})
        return pid, visit, before, refused, broken, bad_path, collision

    pid, visit, before, refused, broken, bad_path, collision = _run(world, go)
    assert _is_http(refused, 422)
    problem = refused.detail["errors"][0]
    assert problem["file"] == "data/visit.json"
    assert problem["path"] == "$.objects[0].fields[0].type"
    assert problem["line"] == visit[: visit.index('"nope"')].count("\n") + 1
    assert _is_http(broken, 422) and broken.detail["errors"][0]["file"] == "app.json"
    assert broken.detail["errors"][0]["line"] == 3
    assert _is_http(bad_path, 422)
    assert bad_path.detail["errors"][0] == {
        "file": None, "line": None, "path": "$.files",
        "message": "Each file is a .ts or a .tsx file with a name."}
    assert _is_http(collision, 409) and collision.detail["code"] == "path_collision"
    assert _revisions(world, pid) == before
    assert _stored(world, pid) == (None, None)


# ── 7. The code right ──────────────────────────────────────────────────────


def test_r8_a_member_without_the_code_right_saves_app_json_but_no_file(world) -> None:  # noqa: F811
    out = _user("out", world.a)

    async def go() -> Any:
        pid = await _create(out)
        read = await _get_tree(out, pid)
        app = json.loads(_folder(read)["app.json"])
        app["name"] = "Visits two"
        named = await _put_tree(out, pid, read["tree_sha"], {"app.json": json.dumps(app)})
        filed = await _put_tree(out, pid, named["tree_sha"], {"AGENTS.md": "x\n"})
        return pid, named, filed

    pid, named, filed = _run(world, go)
    assert not isinstance(named, HTTPException), named.detail
    assert _manifest_of(world, pid)["name"] == "Visits two"
    assert _is_http(filed, 403) and filed.detail["code"] == "code_off"
    assert _stored(world, pid) == (None, None)


# ── 8. Member input that crashed the join is 422 (review round 1) ──────────


def test_r8_an_odd_order_and_a_long_number_are_422_through_put_tree(world) -> None:  # noqa: F811
    ana = _user("ana", world.a)

    async def go() -> Any:
        pid = await _create(ana)
        read = await _get_tree(ana, pid)
        app = json.loads(_folder(read)["app.json"])
        app["order"]["views"] = [{}]
        before = _revisions(world, pid)
        odd_order = await _put_tree(ana, pid, read["tree_sha"], {"app.json": json.dumps(app)})
        app["order"]["views"] = ["a"]
        app["views"] = [{"id": ["a"], "block": "markdown", "text": "x"}]
        odd_id = await _put_tree(ana, pid, read["tree_sha"], {"app.json": json.dumps(app)})
        long_number = await _put_tree(ana, pid, read["tree_sha"], {
            "data/visit.json": '{"name": "visit", "n": ' + "1" * 5000 + "}"})
        return pid, before, odd_order, odd_id, long_number

    pid, before, odd_order, odd_id, long_number = _run(world, go)
    assert _is_http(odd_order, 422)
    assert odd_order.detail["errors"][0]["path"] == "$.order.views[0]"
    assert _is_http(odd_id, 422)
    assert {e["file"] for e in odd_id.detail["errors"]} == {"app.json"}
    assert _is_http(long_number, 422)
    assert long_number.detail["errors"] == [{
        "file": "data/visit.json", "line": 1, "path": "$",
        "message": "This file holds a number that is too long. Shorten it."}]
    assert _revisions(world, pid) == before
    assert _stored(world, pid) == (None, None)


# ── 9. A lone surrogate never gives a 500 (review round 2) ─────────────────


def test_r8_a_lone_surrogate_is_422_and_the_answer_encodes(world) -> None:  # noqa: F811
    ana = _user("ana", world.a)
    lone = "\ud800"

    async def go() -> Any:
        pid = await _create(ana)
        read = await _get_tree(ana, pid)
        app = json.loads(_folder(read)["app.json"])
        app["order"]["views"] = [lone]
        before = _revisions(world, pid)
        # json.dumps escapes the surrogate, so the file text itself is valid UTF-8.
        in_order = await _put_tree(ana, pid, read["tree_sha"], {"app.json": json.dumps(app)})
        in_key = await _put_tree(ana, pid, read["tree_sha"], {f"screens/{lone}.tsx": "x"})
        in_page = await _put_tree(ana, pid, read["tree_sha"], {f"pages/{lone}.tsx": "x"})
        in_text = await _put_tree(ana, pid, read["tree_sha"], {"AGENTS.md": lone})
        return pid, before, [in_order, in_key, in_page, in_text]

    pid, before, answers = _run(world, go)
    for found in answers:
        assert isinstance(found, HTTPException) and found.status_code in (409, 422), found
        body = json.dumps(found.detail, ensure_ascii=False)
        body.encode("utf-8")  # the default JSONResponse encodes the same way
        assert lone not in body
    assert answers[0].status_code == 422
    for found in answers[1:]:
        assert found.status_code == 422
        assert found.detail["errors"][0]["message"] == packages.NOT_UTF8
    assert _revisions(world, pid) == before
    assert _stored(world, pid) == (None, None)


# ── 10. The keys that an org off its flag may not add (STU-LAND review P1) ─


def test_r8_off_code_first_a_folder_save_may_not_add_samples(world, monkeypatch) -> None:  # noqa: F811
    """STU-LAND review P1 (task 5554), on the real store. The folder save of the IDE and of an MCP push runs
    the key gate of a manifest save. Off STUDIO_CODE_FIRST_ORGS a folder that adds ``samples`` to an object
    gets main's refusal (422) and writes nothing. On the flag the same save passes, so a publish copies
    only samples that the flag let in. Mutation: drop ``**_dark_keys_open(user)`` from the route -> red."""
    ana = _user("ana", world.a)

    async def go() -> Any:
        monkeypatch.setattr(get_settings(), "studio_code_first_orgs", "")
        pid = await _create(ana)
        read = await _get_tree(ana, pid)
        plain = await _put_tree(ana, pid, read["tree_sha"], {"data/crew.json": json.dumps(CREW, indent=2)})
        read = await _get_tree(ana, pid)
        # The crew file as the folder holds it now, with one sample row: the join keeps the rest of it.
        crew = {**json.loads(_folder(read)["data/crew.json"]), "samples": [{"who": "Ana"}]}
        before = _revisions(world, pid)
        off = await _put_tree(ana, pid, read["tree_sha"], {"data/crew.json": json.dumps(crew, indent=2)})
        kept, revs = _manifest_of(world, pid), _revisions(world, pid)
        monkeypatch.setattr(get_settings(), "studio_code_first_orgs", world.a)
        on = await _put_tree(ana, pid, read["tree_sha"], {"data/crew.json": json.dumps(crew, indent=2)})
        return pid, plain, before, off, kept, revs, on

    pid, plain, before, off, kept, revs, on = _run(world, go)
    assert not isinstance(plain, HTTPException), plain.detail
    assert _is_http(off, 422), off
    [error] = off.detail["errors"]
    assert error["path"].startswith("$.objects[") and error["path"].endswith("].samples"), error
    assert error["message"] == "`samples` is not a v1 manifest key. Remove it."
    assert revs == before
    assert [o for o in kept["objects"] if "samples" in o] == []
    assert not isinstance(on, HTTPException), on.detail
    [crew] = [o for o in _manifest_of(world, pid)["objects"] if o["name"] == "crew"]
    assert crew["samples"] == [{"who": "Ana"}]
