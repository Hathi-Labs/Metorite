"""The routes of the save history of a Studio draft — the hermetic half.

Spec: ``project-docs/specs/ai_studio_rows/G17.md``, section "Routes (task
5293)". Code: three handlers of ``gateway/routes/studio/packages.py``
(``list_draft_revisions``, ``get_draft_revision`` and
``revert_draft_revision``), the flag reader ``flags.revisions_allowed``, and
the rule of the G5 undo in ``packages_store._check_keeps_live``. The R8 half,
on a real Postgres, is ``test_studio_revision_routes_r8.py``.

Here the handlers run with a fake session and fake store calls. This file
proves:

- the order of the checks: ``STUDIO_ORGS`` first, then
  ``STUDIO_REVISIONS_ORGS``, each 404 with no session and no store call;
- the cursor, the ``seq`` and ``based_on`` are 422 before any session, and a
  revert with no ``based_on`` is 422 ``based_on_required``;
- the revert passes the author of ``_draft_author``, the hash and
  ``studio_held`` to the store, and writes one audit row after the session;
- each store refusal maps to its answer, and a refusal writes no audit row;
- the rule of the G5 undo: only a NEW removal of a published part refuses.

**The mutations (R7), run on 2026-12-05.**

* M1. Drop the ``revisions_allowed`` check from ``revert_draft_revision``.
  ``test_the_flag_is_the_second_check_of_each_handler`` and
  ``test_the_revisions_flag_off_is_404_with_no_session`` go red.
* M2. Make ``based_on`` optional on a revert.
  ``test_a_revert_with_no_based_on_is_422`` goes red.
* M3. Drop the ``(p.object, None) not in had`` term of ``_check_keeps_live``.
  ``test_a_field_of_an_object_that_the_draft_lacks_does_not_block`` goes red.
* M4. Drop the ``files_expected_hash`` check of ``revert_to_revision``
  (task 5361). ``test_a_stale_files_based_on_is_draft_changed_before_any_write``
  goes red.
"""

from __future__ import annotations

import ast
import asyncio
import uuid
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from acb_auth import UserContext, UserRole, build_access
from acb_common import get_settings
from fastapi import HTTPException
from gateway.routes.projects.core import ACTOR_VIA
from gateway.routes.studio import flags, packages
from gateway.studio import objects_store
from gateway.studio import packages_store as store

ORG = str(uuid.uuid4())
ANA = "ana@example.test"
PID = str(uuid.uuid4())
HASH = "a" * 64
_ROOT = Path(__file__).resolve().parents[2]
_PACKAGES_PY = _ROOT / "apps/services/gateway/gateway/routes/studio/packages.py"
_HANDLERS = ("list_draft_revisions", "get_draft_revision", "revert_draft_revision")


def _user() -> UserContext:
    return UserContext(email=ANA, role=UserRole.EMPLOYEE,
                       access=build_access(["feature:studio"]), organization_id=ORG)


def _revision(seq: int, **kw: Any) -> store.DraftRevision:
    base: dict[str, Any] = {
        "package_id": PID, "seq": seq, "manifest": None, "manifest_hash": "h" * 64,
        "diff": None, "message": "Saved the draft.", "author_kind": "member", "author": ANA,
        "on_behalf_of": ANA, "restores": None, "created_at": datetime(2026, 12, 5, tzinfo=UTC),
        "files": None, "files_sha256": None}
    base.update(kw)
    return store.DraftRevision(**base)


def _package() -> store.Package:
    manifest = {"studio": 1, "id": "visits", "name": "Visits", "purpose": "Track visits."}
    now = datetime(2026, 12, 5, tzinfo=UTC)
    return store.Package(id=PID, slug="visits", name="Visits", description="Track visits.",
                         owner_email=ANA, visibility="private", status="draft",
                         manifest=manifest, live_version=None, created_at=now, updated_at=now)


@pytest.fixture
def w(monkeypatch: pytest.MonkeyPatch) -> SimpleNamespace:
    """A fake world. Each session, store call and audit row is logged."""
    world = SimpleNamespace(log=[], revert=None, revert_error=None, held=True,
                            revisions=[_revision(2), _revision(1)])
    monkeypatch.setattr(get_settings(), "studio_orgs", "*")
    monkeypatch.setattr(get_settings(), "studio_revisions_orgs", "*")

    @asynccontextmanager
    async def _session(*_a: Any):
        world.log.append("session")
        yield object()
        world.log.append("session-end")

    async def _get_package(_db: Any, member: str, pid: str, **_k: Any) -> Any:
        world.log.append(("get_package", member, pid))
        return _package()

    async def _list(_db: Any, member: str, pid: str, *, limit: int, before: Any) -> Any:
        world.log.append(("list", member, pid, limit, before))
        return world.revisions

    async def _get(_db: Any, member: str, pid: str, seq: int) -> Any:
        world.log.append(("get", member, pid, seq))
        return _revision(seq, manifest={"id": "visits"}, diff="--- a", files={})

    async def _revert(_db: Any, member: str, pid: str, seq: int, **kw: Any) -> Any:
        world.log.append(("revert", member, pid, seq, kw))
        if world.revert_error is not None:
            raise world.revert_error
        return world.revert

    async def _held(_user: Any) -> Any:
        world.log.append("held")
        return world.held

    async def _audit(**kw: Any) -> None:
        world.log.append(("audit", kw))

    async def _no_bounds(_db: Any) -> None:
        """STU-ISO-1. The fake session takes no statement."""

    monkeypatch.setattr(packages, "_tenant_session", _session)
    monkeypatch.setattr(store, "bound_writes", _no_bounds)
    monkeypatch.setattr(store, "get_package", _get_package)
    monkeypatch.setattr(store, "list_revisions", _list)
    monkeypatch.setattr(store, "get_revision", _get)
    monkeypatch.setattr(store, "revert_to_revision", _revert)
    monkeypatch.setattr(packages, "_studio_held", _held)
    monkeypatch.setattr(packages, "record_app_audit_bound", _audit)
    return world


def _call(fn: Any, **kw: Any) -> Any:
    async def go() -> Any:
        try:
            return await fn(user=_user(), **kw)
        except HTTPException as exc:
            return exc
    return asyncio.run(go())


def _three() -> list[Any]:
    return [
        _call(packages.list_draft_revisions, package_id=PID, before=None),
        _call(packages.get_draft_revision, package_id=PID, seq="1"),
        _call(packages.revert_draft_revision, package_id=PID, seq="1", based_on=HASH),
    ]


# ── The flag ───────────────────────────────────────────────────────────────


def test_the_reader_needs_both_flags(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "studio_orgs", "*")
    monkeypatch.setattr(get_settings(), "studio_revisions_orgs", "")
    assert flags.revisions_allowed(ORG) is False
    monkeypatch.setattr(get_settings(), "studio_revisions_orgs", f"x, {ORG.upper()} ")
    assert flags.revisions_allowed(ORG) is True
    monkeypatch.setattr(get_settings(), "studio_orgs", "")
    assert flags.revisions_allowed(ORG) is False
    monkeypatch.setattr(get_settings(), "studio_orgs", "*")
    monkeypatch.setattr(get_settings(), "studio_revisions_orgs", "*")
    assert flags.revisions_allowed(ORG) is True
    assert flags.revisions_allowed(None) is False


def test_the_studio_switch_off_is_404_with_no_session(w, monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "studio_orgs", "")
    answers = _three()
    assert all(isinstance(a, HTTPException) and a.status_code == 404 for a in answers)
    assert all(a.detail == packages.NOT_FOUND for a in answers)
    assert w.log == []


def test_the_revisions_flag_off_is_404_with_no_session(w, monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "studio_revisions_orgs", "")
    answers = _three()
    assert all(isinstance(a, HTTPException) and a.status_code == 404 for a in answers)
    assert all(a.detail == packages.NOT_FOUND for a in answers)
    assert w.log == []


def test_the_flag_is_the_second_check_of_each_handler() -> None:
    """The first statement of each G17 handler is the ``STUDIO_ORGS`` check
    (the fence of ``test_studio_package_routes.py``). The second is the
    ``STUDIO_REVISIONS_ORGS`` check, and it raises a 404."""
    tree = ast.parse(_PACKAGES_PY.read_text(encoding="utf-8"))
    found = {n.name: n for n in tree.body if isinstance(n, ast.AsyncFunctionDef)}
    for name in _HANDLERS:
        body = list(found[name].body)[1:]  # the docstring
        assert ast.unparse(body[0].test) == "not flags.studio_allowed(user.organization_id)"
        second = body[1]
        assert isinstance(second, ast.If), name
        assert ast.unparse(second.test) == "not flags.revisions_allowed(user.organization_id)"
        assert isinstance(second.body[0], ast.Raise), name


# ── The checks before any session ─────────────────────────────────────────


@pytest.mark.parametrize("bad", ["0", "x", "-1", "1.5", str(2**31), ""])
def test_a_bad_cursor_is_422_with_no_session(w, bad: str) -> None:
    got = _call(packages.list_draft_revisions, package_id=PID, before=bad)
    assert isinstance(got, HTTPException) and got.status_code == 422
    assert got.detail["message"] == packages.BAD_REVISION_CURSOR
    assert w.log == []


@pytest.mark.parametrize("bad", ["0", "x", str(2**31)])
def test_a_bad_seq_is_422_with_no_session(w, bad: str) -> None:
    for got in (_call(packages.get_draft_revision, package_id=PID, seq=bad),
                _call(packages.revert_draft_revision, package_id=PID, seq=bad, based_on=HASH)):
        assert isinstance(got, HTTPException) and got.status_code == 422
        assert got.detail["message"] == packages.BAD_REVISION
    assert w.log == []


def test_a_bad_id_is_404_with_no_session(w) -> None:
    got = _call(packages.revert_draft_revision, package_id="nope", seq="1", based_on=HASH)
    assert isinstance(got, HTTPException) and got.status_code == 404
    assert w.log == []


def test_a_revert_with_no_based_on_is_422(w) -> None:
    got = _call(packages.revert_draft_revision, package_id=PID, seq="1", based_on=None)
    assert isinstance(got, HTTPException) and got.status_code == 422
    assert got.detail["code"] == packages.BASED_ON_REQUIRED == "based_on_required"
    assert got.detail["errors"][0]["path"] == "?based_on"
    assert w.log == []


def test_a_bad_based_on_is_422(w) -> None:
    got = _call(packages.revert_draft_revision, package_id=PID, seq="1", based_on="abc")
    assert isinstance(got, HTTPException) and got.status_code == 422
    assert w.log == []


# ── The reads ─────────────────────────────────────────────────────────────


def test_the_list_holds_no_manifest_and_names_the_next_page(w, monkeypatch) -> None:
    got = _call(packages.list_draft_revisions, package_id=PID, before="9")
    assert [r["seq"] for r in got["revisions"]] == [2, 1]
    assert "manifest" not in got["revisions"][0] and "diff" not in got["revisions"][0]
    assert got["next_before"] is None
    assert ("list", ANA, PID, packages.REVISIONS_PAGE, 9) in w.log
    # A full page that does not end at revision 1 names the cursor.
    w.revisions = [_revision(n) for n in range(150, 150 - packages.REVISIONS_PAGE, -1)]
    got = _call(packages.list_draft_revisions, package_id=PID, before=None)
    assert got["next_before"] == w.revisions[-1].seq


def test_a_read_of_one_revision_holds_its_manifest_and_diff(w) -> None:
    got = _call(packages.get_draft_revision, package_id=PID, seq="2")
    assert got["revision"]["seq"] == 2
    assert got["revision"]["manifest"] == {"id": "visits"}
    assert got["revision"]["diff"] == "--- a"


def test_a_package_that_is_not_the_callers_is_404(w, monkeypatch) -> None:
    async def none(*_a: Any, **_k: Any) -> None:
        return None

    monkeypatch.setattr(store, "get_package", none)
    for got in (_call(packages.list_draft_revisions, package_id=PID, before=None),
                _call(packages.get_draft_revision, package_id=PID, seq="1")):
        assert isinstance(got, HTTPException) and got.status_code == 404
        assert got.detail == packages.NOT_FOUND
    assert not any(isinstance(e, tuple) and e[0] in ("list", "get") for e in w.log)


# ── The revert ────────────────────────────────────────────────────────────


def test_a_revert_passes_the_author_the_hash_and_the_code_answer(w) -> None:
    w.revert = (_package(), _revision(3, restores=1))
    token = ACTOR_VIA.set("chat:studio")
    try:
        got = _call(packages.revert_draft_revision, package_id=PID, seq="1",
                    based_on=HASH.upper())
    finally:
        ACTOR_VIA.reset(token)
    assert got["revision"]["restores"] == 1 and got["revision"]["seq"] == 3
    assert got["package"]["manifest_hash"]
    call = next(e for e in w.log if isinstance(e, tuple) and e[0] == "revert")
    assert call[1:4] == (ANA, PID, 1)
    assert call[4] == {"author": store.MIRA_AUTHOR, "expected_hash": HASH, "studio_held": True,
                       "files_expected_hash": None}
    # The code answer comes before the session, and the audit row after it.
    assert w.log.index("held") < w.log.index("session")
    audit = next(e for e in w.log if isinstance(e, tuple) and e[0] == "audit")
    assert w.log.index(audit) > w.log.index("session-end")
    assert audit[1]["kind"] == "action" and audit[1]["user_email"] == ANA
    assert audit[1]["detail"]["op"] == "package.revert"
    assert audit[1]["detail"]["restores"] == 1 and audit[1]["detail"]["revision"] == 3


def test_a_revert_with_no_stamp_names_the_member(w) -> None:
    w.revert = (_package(), _revision(3, restores=1))
    _call(packages.revert_draft_revision, package_id=PID, seq="1", based_on=HASH)
    call = next(e for e in w.log if isinstance(e, tuple) and e[0] == "revert")
    assert call[4]["author"] == store.member_author(ANA)


def test_a_revert_that_finds_nothing_is_404_and_writes_no_audit(w) -> None:
    w.revert = None
    got = _call(packages.revert_draft_revision, package_id=PID, seq="1", based_on=HASH)
    assert isinstance(got, HTTPException) and got.status_code == 404
    assert got.detail == packages.NOT_FOUND
    assert not any(isinstance(e, tuple) and e[0] == "audit" for e in w.log)


_PROBLEM = objects_store.SyncProblem(objects_store.OBJECT_REMOVED, "trip", message="gone")


@pytest.mark.parametrize("error,status,code", [
    (store.DraftChanged("The draft changed."), 409, "draft_changed"),
    (store.RevertDropsLive([_PROBLEM]), 409, "revert_drops_live"),
    (store.CodeRefused("code_off"), 403, "code_off"),
    (store.PackageStoreError(store.REVERT_SAME), 422, None),
])
def test_each_store_refusal_has_its_answer_and_no_audit(w, error, status, code) -> None:
    w.revert_error = error
    got = _call(packages.revert_draft_revision, package_id=PID, seq="1", based_on=HASH)
    assert isinstance(got, HTTPException) and got.status_code == status
    if code is not None:
        assert got.detail["code"] == code
    else:
        assert got.detail["message"] == store.REVERT_SAME
    if code == "revert_drops_live":
        assert got.detail["problems"] == [
            {"kind": "object_removed", "object": "trip", "field": None, "message": "gone"}]
    assert not any(isinstance(e, tuple) and e[0] == "audit" for e in w.log)


# ── files_based_on (task 5361) ────────────────────────────────────────────

FILES_HASH = "b" * 64


def test_a_revert_passes_files_based_on_to_the_store(w) -> None:
    w.revert = (_package(), _revision(3, restores=1))
    _call(packages.revert_draft_revision, package_id=PID, seq="1", based_on=HASH,
          files_based_on=FILES_HASH.upper())
    call = next(e for e in w.log if isinstance(e, tuple) and e[0] == "revert")
    assert call[4]["files_expected_hash"] == FILES_HASH


def test_a_bad_files_based_on_is_422_with_no_session(w) -> None:
    got = _call(packages.revert_draft_revision, package_id=PID, seq="1", based_on=HASH,
                files_based_on="abc")
    assert isinstance(got, HTTPException) and got.status_code == 422
    assert got.detail["errors"][0]["path"] == "?files_based_on"
    assert "session" not in w.log and "held" not in w.log


class _Db:
    """A fake session that logs each statement. The store must write none."""

    def __init__(self) -> None:
        self.sql: list[str] = []

    async def execute(self, statement: Any, *_a: Any) -> Any:
        self.sql.append(str(statement))
        raise AssertionError(f"a statement ran: {statement}")


def _store_revert(monkeypatch: pytest.MonkeyPatch, now_sha: str | None,
                  files_expected: str | None) -> Any:
    """Run the real ``revert_to_revision`` with the reads faked. The draft and
    revision 1 hold one manifest and the files of *now_sha*."""
    manifest = {"studio": 1, "id": "visits", "name": "Visits", "purpose": "Track visits."}
    files = ({} if now_sha is None else {"screens/App.tsx": "x"})
    snap = (store._NO_FILES if now_sha is None
            else store._Files(files, '{"screens/App.tsx": "x"}', now_sha))

    async def _get_package(*_a: Any, **_k: Any) -> Any:
        return _package()

    async def _get_revision(*_a: Any, **_k: Any) -> Any:
        return _revision(1, manifest=manifest, files=files or None, files_sha256=now_sha)

    async def _files_now(*_a: Any) -> Any:
        return snap

    monkeypatch.setattr(store, "get_package", _get_package)
    monkeypatch.setattr(store, "get_revision", _get_revision)
    monkeypatch.setattr(store, "_draft_files_now", _files_now)
    db = _Db()

    async def go() -> Any:
        try:
            return await store.revert_to_revision(
                db, ANA, PID, 1, author=store.member_author(ANA), expected_hash=None,
                files_expected_hash=files_expected)
        except (store.DraftChanged, store.PackageStoreError) as exc:
            return exc
    return asyncio.run(go()), db


def test_a_stale_files_based_on_is_draft_changed_before_any_write(monkeypatch) -> None:
    got, db = _store_revert(monkeypatch, FILES_HASH, "c" * 64)
    assert type(got) is store.DraftChanged
    assert db.sql == []


def test_a_files_based_on_for_a_draft_with_no_files_is_stale(monkeypatch) -> None:
    got, db = _store_revert(monkeypatch, None, FILES_HASH)
    assert type(got) is store.DraftChanged
    assert db.sql == []


def _store_revert_empty(monkeypatch: pytest.MonkeyPatch, now: Any, back_sha: str | None) -> Any:
    """The real ``revert_to_revision`` with ``files_based_on`` =
    ``EMPTY_FILES_SHA``: the client read a draft with no files (task 5361)."""
    manifest = {"studio": 1, "id": "visits", "name": "Visits", "purpose": "Track visits."}

    async def _get_package(*_a: Any, **_k: Any) -> Any:
        return _package()

    async def _get_revision(*_a: Any, **_k: Any) -> Any:
        return _revision(1, manifest=manifest, files=None, files_sha256=back_sha)

    async def _files_now(*_a: Any) -> Any:
        return now

    monkeypatch.setattr(store, "get_package", _get_package)
    monkeypatch.setattr(store, "get_revision", _get_revision)
    monkeypatch.setattr(store, "_draft_files_now", _files_now)
    db = _Db()

    async def go() -> Any:
        try:
            return await store.revert_to_revision(
                db, ANA, PID, 1, author=store.member_author(ANA), expected_hash=None,
                files_expected_hash=store.EMPTY_FILES_SHA)
        except (store.DraftChanged, store.PackageStoreError) as exc:
            return exc
    return asyncio.run(go()), db


def test_empty_files_sha_passes_on_a_draft_with_no_files(monkeypatch) -> None:
    """A draft with no files reads as ``EMPTY_FILES_SHA`` (``_draft_snap``), so
    the check passes and the revert stops at ``REVERT_SAME``."""
    got, db = _store_revert_empty(monkeypatch, store._NO_FILES, None)
    assert isinstance(got, store.PackageStoreError) and str(got) == store.REVERT_SAME
    assert db.sql == []


def test_empty_files_sha_after_a_files_save_is_draft_changed(monkeypatch) -> None:
    """Tab A read no files. Tab B saved files. Tab A's revert to a revision
    with no files must not clear them."""
    now = store._Files({"screens/App.tsx": "x"}, '{"screens/App.tsx": "x"}', FILES_HASH)
    got, db = _store_revert_empty(monkeypatch, now, store.EMPTY_FILES_SHA)
    assert type(got) is store.DraftChanged
    assert db.sql == []


def test_empty_files_sha_is_the_hash_of_an_empty_map() -> None:
    assert store.EMPTY_FILES_SHA == (
        "44136fa355b3678a1146ad16f7e8649e94fb4fc21fe77e8310c060f61caaff8a")


@pytest.mark.parametrize("files_expected", [FILES_HASH, None])
def test_a_fresh_or_absent_files_based_on_passes_the_check(monkeypatch, files_expected) -> None:
    """The draft equals revision 1, so a revert that passes the files check
    stops at ``REVERT_SAME``, before any write."""
    got, db = _store_revert(monkeypatch, FILES_HASH, files_expected)
    assert isinstance(got, store.PackageStoreError) and str(got) == store.REVERT_SAME
    assert db.sql == []


# ── The rule of the G5 undo ───────────────────────────────────────────────


def _removals(table: dict[str, list[tuple[str, str | None]]]) -> Any:
    """A fake ``removed_parts``: the removals of a draft, by its name."""
    async def fake(_db: Any, _pid: str, objects: Any) -> list[objects_store.SyncProblem]:
        name = objects[0]["name"] if objects else "none"
        kinds = {None: objects_store.OBJECT_REMOVED}
        return [objects_store.SyncProblem(kinds.get(f, objects_store.FIELD_REMOVED), o, field=f)
                for o, f in table[name]]
    return fake


def _check(now: str, back: str) -> Any:
    async def go() -> Any:
        try:
            await store._check_keeps_live(object(), PID, {"objects": [{"name": now}]},
                                          {"objects": [{"name": back}]})
        except store.RevertDropsLive as exc:
            return exc
        return None
    return asyncio.run(go())


def test_a_new_removal_of_a_published_part_refuses(monkeypatch) -> None:
    monkeypatch.setattr(objects_store, "removed_parts", _removals(
        {"now": [], "back": [("trip", None)]}))
    got = _check("now", "back")
    assert isinstance(got, store.RevertDropsLive)
    assert [(p.object, p.field) for p in got.problems] == [("trip", None)]


def test_a_removal_that_the_draft_already_has_does_not_block(monkeypatch) -> None:
    monkeypatch.setattr(objects_store, "removed_parts", _removals(
        {"now": [("trip", None), ("visit", "site")],
         "back": [("trip", None), ("visit", "site")]}))
    assert _check("now", "back") is None


def test_a_field_of_an_object_that_the_draft_lacks_does_not_block(monkeypatch) -> None:
    """The draft lacks ``trip`` now, so a revert that brings ``trip`` back
    without one field removes nothing that the draft holds (G5)."""
    monkeypatch.setattr(objects_store, "removed_parts", _removals(
        {"now": [("trip", None)], "back": [("trip", "when")]}))
    assert _check("now", "back") is None


def test_a_new_field_removal_refuses(monkeypatch) -> None:
    monkeypatch.setattr(objects_store, "removed_parts", _removals(
        {"now": [], "back": [("visit", "site")]}))
    got = _check("now", "back")
    assert isinstance(got, store.RevertDropsLive)
    assert [(p.object, p.field) for p in got.problems] == [("visit", "site")]
