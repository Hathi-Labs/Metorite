"""WS-STU CE-4a — approve a version of modules with its files hash, on a real database (R8).

Spec: ``project-docs/specs/ai_studio_rows/CE-4.md``, section "CE-4a
decisions" (task 5044). Code: ``gateway/studio/packages_store.py``
(``only_module_files``, ``request_org_approval``, ``approve_version``) and
the routes ``request_approval``, ``read_approval`` and ``approve_approval``
of ``gateway/routes/studio/packages.py``. The flag is
``STUDIO_CODE_APPROVAL_ORGS`` (``routes/studio/flags.code_approval_allowed``).
No migration.

The world, the people and the route helpers come from
``test_studio_publish_files_r8.py`` (G8b). Each statement runs on a phase-4
promoted scratch database as the non-privileged app role, so FORCE RLS binds.

Run (a PRIVATE ladder database)::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_studio_code_approval_r8.py -v -rs

Without the database every test here SKIPS, and the run reads green. A skip
is not a pass. ``tests/fences.json`` names this file in ``must_run``.

**Done when (CE-4a).**

a. With the flag on, a request and an approve of a version of modules move it
   to ``pending``, then to ``approved``. ``runnable_tool_files`` gives no files.
b. A version with a screen file, alone or beside modules, keeps 409
   ``SCREEN_REVIEW_WAITS`` while ``STUDIO_CODE_SCREENS_ORGS`` is off.
c. With the flag off, a version of modules keeps the 409.
d. A missing or wrong ``files_sha256`` gives 409, and nothing changes.
e. A tool version still approves with no hash.
f. A self-approval gives 403. Another org gives 404.
g. Task 5540 (D258). An org on ``STUDIO_CODE_OPEN_ORGS`` with no
   restriction keeps each of these rules for a member on no list.

**L1b-2 D9 (task 5543).** With both code flags, a version of the Mira shape
(``screens/App.tsx``, a helper file and ``AGENTS.md``) approves with its hash.
A file that no screen compiles keeps the 409.
"""

from __future__ import annotations

from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import get_settings
from acb_common.db import tenant_session
from fastapi import HTTPException
from gateway.routes.studio import packages
from gateway.studio import packages_store as store
from sqlalchemy import text

from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_studio_publish_files_r8 import (  # noqa: F401 - fixtures
    APP,
    TOOL,
    _assert_non_priv,
    _call,
    _counts,
    _create,
    _each,
    _is_http,
    _publish,
    _put,
    _Request,
    _run,
    _sha,
    _store_publish,
    _user,
    _versions,
    world,
)

pytestmark = _DB_GATE

MODULE = {"SKILL.md": "# Count\n", "tool.json": "{\"name\": \"count\"}",
          "main.py": "print(1)\n", "requirements.lock": "", "smoke.json": "{}"}


def _under(name: str, files: dict[str, str]) -> dict[str, str]:
    return {f"modules/{name}/{k}": v for k, v in files.items()}


MODULES = _under("count", MODULE)


@pytest.fixture
def flag_on(world: Any, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    """``STUDIO_CODE_APPROVAL_ORGS`` holds org A, and no other org."""
    monkeypatch.setattr(get_settings(), "studio_code_approval_orgs", world.a)


@pytest.fixture
def flag_off(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "studio_code_approval_orgs", "")


async def _modules_package(w: Any, owner: Any, extra: dict[str, str] | None = None) -> str:
    """A package of *owner* whose version 1 holds the module ``count``, and
    *extra* beside it. The merge is the one writer of a module (CE-3a)."""
    pid = await _create(owner)
    based_on = None
    if extra:
        saved = await _put(owner, pid, extra)
        based_on = saved["draft_files_sha256"]
    async with tenant_session(w.a) as db:
        merged = await store.merge_module_files(db, owner.email, pid, "count", MODULE,
                                                based_on=based_on, studio_held=True)
    published = await _publish(owner, pid, files_based_on=merged.sha256)
    assert not isinstance(published, HTTPException), published.detail
    return pid


def _pend(w: Any, pid: str) -> None:
    """Make version 1 ``pending`` by hand, as a row from before a rule would be."""
    with w.p.admin_engine.begin() as c:
        c.execute(text("UPDATE app_versions SET review_status = 'pending' "
                       "WHERE app_id = CAST(:p AS uuid) AND version = 1"), {"p": pid})


async def _ask(user: Any, pid: str) -> Any:
    return await _call(user, packages.request_approval, package_id=pid, version="1")


async def _approve(user: Any, pid: str, body: Any = None) -> Any:
    return await _call(user, packages.approve_approval, request=_Request(body),
                       package_id=pid, version="1")


# ── a. The flag on: request, read, approve ─────────────────────────────────


def test_r8_a_version_of_modules_is_asked_read_and_approved(
        world, app_engine, flag_on) -> None:  # noqa: F811
    _assert_non_priv(app_engine)
    ana = _user("ana", world.a)
    admin = _user("admin", world.a, publish_right=True)

    async def go() -> Any:
        pid = await _modules_package(world, ana)
        before = _counts(world, pid)
        asked = await _ask(ana, pid)
        read = await _call(admin, packages.read_approval, package_id=pid, version="1")
        approved = await _approve(admin, pid, {"files_sha256": read["files_sha256"]})
        after = _counts(world, pid)
        async with tenant_session(world.a) as db:
            live = await store.runnable_tool_files(db, ana.email, pid)
        return pid, before, asked, read, approved, after, live

    pid, before, asked, read, approved, after, live = _run(world, go)
    assert not isinstance(asked, HTTPException), asked.detail
    assert asked["review_status"] == "pending"
    assert not isinstance(read, HTTPException), read.detail
    assert read["files"] == MODULES and read["files_sha256"] == _sha(MODULES)
    assert not isinstance(approved, HTTPException), approved.detail
    assert approved["review_status"] == "approved"
    assert _versions(world, pid) == [(1, MODULES, _sha(MODULES), "approved")]
    assert after[0] == before[0] + 2, "one audit row for the request, one for the approve"
    # Decision 4: a module runs nowhere, after the approval too.
    assert live is not None and live.version == 1
    assert live.files is None and live.files_sha256 is None


# ── b. A screen file keeps the 409 ─────────────────────────────────────────


def test_r8_a_screen_file_alone_or_beside_modules_keeps_the_409(world, flag_on) -> None:  # noqa: F811
    ana = _user("ana", world.a)
    admin = _user("admin", world.a, publish_right=True)

    async def go() -> Any:
        screen = await _create(ana)
        saved = await _put(ana, screen, APP)
        await _publish(ana, screen, files_based_on=saved["draft_files_sha256"])
        mixed = await _modules_package(world, ana, APP)
        got: dict[str, Any] = {}
        for key, pid in (("screen", screen), ("mixed", mixed)):
            got[f"{key}_ask"] = await _ask(ana, pid)
            _pend(world, pid)
            sha = _versions(world, pid)[0][2]
            got[f"{key}_approve"] = await _approve(admin, pid, {"files_sha256": sha})
        return screen, mixed, got

    screen, mixed, got = _run(world, go)
    for key, answer in got.items():
        assert _is_http(answer, 409, "review_conflict"), (key, answer)
        assert answer.detail["message"] == store.SCREEN_REVIEW_WAITS, key
    assert _versions(world, screen)[0][3] == "pending"
    held = {**APP, **MODULES}
    assert _versions(world, mixed) == [(1, held, _sha(held), "pending")]


# ── c. The flag off keeps the 409 ──────────────────────────────────────────


def test_r8_with_the_flag_off_a_version_of_modules_keeps_the_409(world, flag_off) -> None:  # noqa: F811
    ana = _user("ana", world.a)
    admin = _user("admin", world.a, publish_right=True)

    async def go() -> Any:
        pid = await _modules_package(world, ana)
        before = _counts(world, pid)
        asked = await _ask(ana, pid)
        _pend(world, pid)
        approve = await _approve(admin, pid, {"files_sha256": _sha(MODULES)})
        return pid, before, asked, approve, _counts(world, pid)

    pid, before, asked, approve, after = _run(world, go)
    for answer in (asked, approve):
        assert _is_http(answer, 409, "review_conflict"), answer
        assert answer.detail["message"] == store.SCREEN_REVIEW_WAITS
    assert after == before
    assert _versions(world, pid)[0][3] == "pending"


def test_r8_the_flag_of_another_org_does_not_open_org_a(world, monkeypatch) -> None:  # noqa: F811
    monkeypatch.setattr(get_settings(), "studio_code_approval_orgs", world.b)
    ana = _user("ana", world.a)

    async def go() -> Any:
        pid = await _modules_package(world, ana)
        return pid, await _ask(ana, pid)

    pid, asked = _run(world, go)
    assert _is_http(asked, 409, "review_conflict"), asked
    assert _versions(world, pid)[0][3] == "auto"


def test_r8_the_org_install_asks_for_the_approval_with_the_flag_on(
        world, monkeypatch) -> None:  # noqa: F811
    """The org install (``_org_gate``) passes the flag too. With the flag on
    it asks for the approval of a version of modules and installs nothing.
    With the flag off it keeps the 409."""
    from fastapi import Response
    owner = _user("ana", world.a, publish_right=True)

    async def install(pid: str) -> Any:
        consent = await _call(owner, packages.install_consent, package_id=pid, scope="org")
        assert not isinstance(consent, HTTPException), consent.detail
        body = {"scope": "org", "consent_hash": consent["consent_hash"]}
        return await _call(owner, packages.install_package, package_id=pid,
                           request=_Request(body), response=Response())

    async def go() -> Any:
        monkeypatch.setattr(get_settings(), "studio_code_approval_orgs", "")
        off = await _modules_package(world, owner)
        refused = await install(off)
        monkeypatch.setattr(get_settings(), "studio_code_approval_orgs", world.a)
        on = await _modules_package(world, owner)
        asked = await install(on)
        return off, refused, on, asked

    off, refused, on, asked = _run(world, go)
    assert _is_http(refused, 409, "review_conflict"), refused
    assert refused.detail["message"] == store.SCREEN_REVIEW_WAITS
    assert _versions(world, off)[0][3] == "auto"
    assert not isinstance(asked, HTTPException), asked.detail
    assert asked["install"] is None and asked["review_status"] == "pending", asked
    assert _versions(world, on)[0][3] == "pending"


# ── d. A missing or wrong hash writes nothing ──────────────────────────────


def test_r8_a_missing_or_wrong_files_sha256_is_409_and_writes_nothing(
        world, flag_on) -> None:  # noqa: F811
    ana = _user("ana", world.a)
    admin = _user("admin", world.a, publish_right=True)

    async def go() -> Any:
        pid = await _modules_package(world, ana)
        asked = await _ask(ana, pid)
        before = _counts(world, pid)
        got = {
            "none": await _approve(admin, pid),
            "empty": await _approve(admin, pid, {}),
            "null": await _approve(admin, pid, {"files_sha256": None}),
            "wrong": await _approve(admin, pid, {"files_sha256": "0" * 64}),
            "other": await _approve(admin, pid, {"files_sha256": _sha(APP)}),
        }
        after = _counts(world, pid)
        bad = await _approve(admin, pid, {"files_sha256": "not-a-hash"})
        right = await _approve(admin, pid, {"files_sha256": _sha(MODULES).upper()})
        return pid, asked, before, got, after, bad, right

    pid, asked, before, got, after, bad, right = _run(world, go)
    assert not isinstance(asked, HTTPException), asked.detail
    for key, answer in got.items():
        assert _is_http(answer, 409, "review_conflict"), (key, answer)
        assert answer.detail["message"] == store.FILES_NOT_READ, key
        assert answer.detail["review_status"] == "pending", key
    assert after == before, "no audit row and no version"
    assert isinstance(bad, HTTPException) and bad.status_code == 422, bad
    assert bad.detail["message"] == packages.BAD_FILES_SHA
    assert not isinstance(right, HTTPException), right.detail
    assert _versions(world, pid)[0][3] == "approved"


def test_r8_no_approved_row_appears_after_a_wrong_hash(world, flag_on) -> None:  # noqa: F811
    ana = _user("ana", world.a)
    admin = _user("admin", world.a, publish_right=True)

    async def go() -> Any:
        pid = await _modules_package(world, ana)
        await _ask(ana, pid)
        wrong = await _approve(admin, pid, {"files_sha256": "f" * 64})
        return pid, wrong

    pid, wrong = _run(world, go)
    assert _is_http(wrong, 409, "review_conflict"), wrong
    assert _versions(world, pid) == [(1, MODULES, _sha(MODULES), "pending")]
    with world.p.admin_engine.connect() as c:
        approved = c.execute(text(
            "SELECT count(*) FROM app_audit WHERE app_id = CAST(:p AS uuid) "
            "AND detail->>'review' = 'approved'"), {"p": pid}).scalar()
    assert approved == 0


# ── e. A tool version approves with no hash ────────────────────────────────


def test_r8_a_tool_version_still_approves_with_no_hash(world, flag_on) -> None:  # noqa: F811
    ana = _user("ana", world.a)
    admin = _user("admin", world.a, publish_right=True)

    async def go() -> Any:
        tool = await _create(ana)
        await _store_publish(world.a, ana.email, tool, TOOL)
        asked = await _ask(ana, tool)
        approved = await _approve(admin, tool)
        plain = await _create(ana)
        await _publish(ana, plain)
        await _ask(ana, plain)
        plain_approved = await _approve(admin, plain)
        return tool, asked, approved, plain, plain_approved

    tool, asked, approved, plain, plain_approved = _run(world, go)
    for answer in (asked, approved, plain_approved):
        assert not isinstance(answer, HTTPException), answer.detail
    assert _versions(world, tool)[0][3] == "approved"
    assert _versions(world, plain) == [(1, None, None, "approved")]


# ── f. A self-approval and another org ─────────────────────────────────────


def test_r8_a_self_approval_is_403_and_another_org_is_404(world, flag_on) -> None:  # noqa: F811
    ana = _user("ana", world.a, publish_right=True)
    outsider = _user("admin", world.b, publish_right=True)

    async def go() -> Any:
        pid = await _modules_package(world, ana)
        await _ask(ana, pid)
        before = _counts(world, pid)
        mine = await _approve(ana, pid, {"files_sha256": _sha(MODULES)})
        other = await _approve(outsider, pid, {"files_sha256": _sha(MODULES)})
        return pid, before, mine, other, _counts(world, pid)

    pid, before, mine, other, after = _run(world, go)
    assert _is_http(mine, 403, "forbidden"), mine
    assert mine.detail["message"] == store.SELF_APPROVAL
    assert isinstance(other, HTTPException) and other.status_code == 404, other
    assert after == before
    assert _versions(world, pid)[0][3] == "pending"


# ── Task 5540, D258: an open org keeps the approval ────────────────────────


def test_r8_an_open_org_still_needs_a_second_holder_to_approve(
        world, app_engine, flag_on, monkeypatch) -> None:  # noqa: F811
    """``STUDIO_CODE_OPEN_ORGS`` on for org A, and no code setting, so the org
    is not restricted. ``out`` is on no list and writes code. Another member
    still never writes the package, the owner never approves the version,
    and another member runs nothing before an approval. Non-vacuity: with the
    flag off, ``out`` writes no code at all."""
    from fastapi import Response

    _assert_non_priv(app_engine)
    out = _user("out", world.a, publish_right=True)
    bob = _user("bob", world.a, publish_right=True)
    with world.p.admin_engine.begin() as c:
        c.execute(text("DELETE FROM org_settings WHERE key = 'studio_code' "
                       "AND organization_id = CAST(:o AS uuid)"), {"o": world.a})

    async def go() -> Any:
        got: dict[str, Any] = {}
        monkeypatch.setattr(get_settings(), "studio_code_open_orgs", "")
        closed = await _create(out)
        got["closed"] = await _put(out, closed, APP)
        monkeypatch.setattr(get_settings(), "studio_code_open_orgs", world.a)
        pid = await _modules_package(world, out)
        got["pid"] = pid
        got["bob_put"] = await _put(bob, pid, APP)
        got["asked"] = await _ask(out, pid)
        got["self"] = await _approve(out, pid, {"files_sha256": _sha(MODULES)})
        consent = await _call(out, packages.install_consent, package_id=pid, scope="org")
        got["install"] = await _call(
            out, packages.install_package, package_id=pid, response=Response(),
            request=_Request({"scope": "org", "consent_hash": consent["consent_hash"]}))
        async with tenant_session(world.a) as db:
            got["bob_runs"] = await store.runnable_tool_files(db, bob.email, pid)
        return got

    got = _run(world, go)
    assert _is_http(got["closed"], 403, "code_off"), got["closed"]
    pid = got["pid"]
    assert isinstance(got["bob_put"], HTTPException) and got["bob_put"].status_code == 404
    assert not isinstance(got["asked"], HTTPException), got["asked"].detail
    assert got["asked"]["review_status"] == "pending"
    assert _is_http(got["self"], 403, "forbidden"), got["self"]
    assert got["self"].detail["message"] == store.SELF_APPROVAL
    assert not isinstance(got["install"], HTTPException), got["install"].detail
    assert got["install"]["install"] is None
    assert got["bob_runs"] is None or got["bob_runs"].files is None
    assert _versions(world, pid)[0][3] == "pending"
    assert [r for r in _counts(world, pid)[2] if r[0] != "private"] == []


# ── L1b D3. A version of screen and module files (task 4877) ───────────────

SCREEN = {"screens/kiosk/index.tsx": "export default function Kiosk() { return null }\n",
          "screens/kiosk/parts/Tile.tsx": "export const Tile = () => null\n"}


def _screen_flags(monkeypatch: pytest.MonkeyPatch, approval: str, screens: str) -> None:
    monkeypatch.setattr(get_settings(), "studio_code_approval_orgs", approval)
    monkeypatch.setattr(get_settings(), "studio_code_screens_orgs", screens)


async def _files_package(owner: Any, files: dict[str, str]) -> str:
    pid = await _create(owner)
    saved = await _put(owner, pid, files)
    assert not isinstance(saved, HTTPException), saved.detail
    published = await _publish(owner, pid, files_based_on=saved["draft_files_sha256"])
    assert not isinstance(published, HTTPException), published.detail
    return pid


def test_r8_l1b_a_version_of_screen_and_module_files_approves_with_both_flags(
        world, app_engine, monkeypatch) -> None:  # noqa: F811
    _assert_non_priv(app_engine)
    _screen_flags(monkeypatch, world.a, world.a)
    ana = _user("ana", world.a)
    admin = _user("admin", world.a, publish_right=True)

    async def go() -> Any:
        mixed = await _modules_package(world, ana, SCREEN)
        alone = await _files_package(ana, SCREEN)
        got: dict[str, Any] = {}
        for key, pid in (("mixed", mixed), ("alone", alone)):
            got[f"{key}_ask"] = await _ask(ana, pid)
            read = await _call(admin, packages.read_approval, package_id=pid, version="1")
            got[f"{key}_approve"] = await _approve(admin, pid, {"files_sha256": read["files_sha256"]})
        return mixed, alone, got

    mixed, alone, got = _run(world, go)
    for key, answer in got.items():
        assert not isinstance(answer, HTTPException), (key, answer.detail)
    held = {**SCREEN, **MODULES}
    assert _versions(world, mixed) == [(1, held, _sha(held), "approved")]
    assert _versions(world, alone) == [(1, SCREEN, _sha(SCREEN), "approved")]


def test_r8_l1b_no_hash_or_another_hash_is_409_and_writes_nothing(world, monkeypatch) -> None:  # noqa: F811
    _screen_flags(monkeypatch, world.a, world.a)
    ana = _user("ana", world.a)
    admin = _user("admin", world.a, publish_right=True)

    async def go() -> Any:
        pid = await _files_package(ana, SCREEN)
        asked = await _ask(ana, pid)
        before = _counts(world, pid)
        got = {
            "none": await _approve(admin, pid),
            "null": await _approve(admin, pid, {"files_sha256": None}),
            "other": await _approve(admin, pid, {"files_sha256": _sha(MODULES)}),
        }
        return pid, asked, before, got, _counts(world, pid)

    pid, asked, before, got, after = _run(world, go)
    assert not isinstance(asked, HTTPException), asked.detail
    for key, answer in got.items():
        assert _is_http(answer, 409, "review_conflict"), (key, answer)
        assert answer.detail["message"] == store.FILES_NOT_READ, key
    assert after == before, "no audit row and no version"
    assert _versions(world, pid)[0][3] == "pending"


@pytest.mark.parametrize("which", ["approval_off", "screens_off", "screens_of_org_b"])
def test_r8_l1b_with_one_flag_off_a_screen_version_keeps_the_409(
        world, monkeypatch, which) -> None:  # noqa: F811
    flags = {"approval_off": ("", world.a), "screens_off": (world.a, ""),
             "screens_of_org_b": (world.a, world.b)}[which]
    _screen_flags(monkeypatch, *flags)
    ana = _user("ana", world.a)
    admin = _user("admin", world.a, publish_right=True)

    async def go() -> Any:
        pid = await _modules_package(world, ana, SCREEN)
        asked = await _ask(ana, pid)
        _pend(world, pid)
        before = _counts(world, pid)
        approve = await _approve(admin, pid, {"files_sha256": _versions(world, pid)[0][2]})
        return pid, asked, before, approve, _counts(world, pid)

    pid, asked, before, approve, after = _run(world, go)
    for answer in (asked, approve):
        assert _is_http(answer, 409, "review_conflict"), answer
        assert answer.detail["message"] == store.SCREEN_REVIEW_WAITS
    assert after == before
    assert _versions(world, pid)[0][3] == "pending"


# ── L1b-2 D9. The Mira shape approves (task 5543) ──────────────────────────
#
# Mutation: put back the ``screens/<name>/`` rule of L1b D3 in
# ``packages_store.is_screen_source`` -> the first case gets the 409.

#: The shape that Mira and the IDE write (G16 B): ``screens/<Name>.tsx`` and
#: helper files beside it, outside ``modules/``, and ``AGENTS.md`` of the folder.
MIRA = {"screens/App.tsx": "import { two } from \"../lib/helpers\";\n"
                           "export default function App() { return two }\n",
        "lib/helpers.ts": "export const two = 2\n",
        "AGENTS.md": "# Rules for a coding agent\n"}


@pytest.mark.parametrize("extra", [{}, {"screens/kiosk/index.tsx": "export default () => null\n"}])
def test_r8_l1b2_a_version_of_the_mira_shape_approves_with_both_flags(
        world, app_engine, monkeypatch, extra) -> None:  # noqa: F811
    """D9: each file is a module file, ``AGENTS.md`` or a ``.ts`` or ``.tsx``
    file outside ``modules/``. The old shape beside it still approves."""
    _assert_non_priv(app_engine)
    _screen_flags(monkeypatch, world.a, world.a)
    ana = _user("ana", world.a)
    admin = _user("admin", world.a, publish_right=True)
    files = {**MIRA, **extra}

    async def go() -> Any:
        pid = await _modules_package(world, ana, files)
        asked = await _ask(ana, pid)
        read = await _call(admin, packages.read_approval, package_id=pid, version="1")
        approved = await _approve(admin, pid, {"files_sha256": read["files_sha256"]})
        return pid, asked, read, approved

    pid, asked, read, approved = _run(world, go)
    for answer in (asked, read, approved):
        assert not isinstance(answer, HTTPException), answer.detail
    held = {**files, **MODULES}
    assert read["files"] == held, "the approver reads each file of the version"
    assert _versions(world, pid) == [(1, held, _sha(held), "approved")]


@pytest.mark.parametrize("which", ["approval_off", "screens_off"])
def test_r8_l1b2_the_mira_shape_keeps_the_409_with_one_flag_off(
        world, monkeypatch, which) -> None:  # noqa: F811
    _screen_flags(monkeypatch, *{"approval_off": ("", world.a),
                                 "screens_off": (world.a, "")}[which])
    ana = _user("ana", world.a)
    admin = _user("admin", world.a, publish_right=True)

    async def go() -> Any:
        pid = await _files_package(ana, MIRA)
        asked = await _ask(ana, pid)
        _pend(world, pid)
        approve = await _approve(admin, pid, {"files_sha256": _versions(world, pid)[0][2]})
        return pid, asked, approve

    pid, asked, approve = _run(world, go)
    for answer in (asked, approve):
        assert _is_http(answer, 409, "review_conflict"), answer
        assert answer.detail["message"] == store.SCREEN_REVIEW_WAITS
    assert _versions(world, pid)[0][3] == "pending"


def test_r8_l1b2_a_version_with_a_file_that_no_screen_compiles_keeps_the_409(
        world, monkeypatch) -> None:  # noqa: F811
    """A draft save refuses such a file (G8a), so only a version with
    explicit files can hold one. ``screens/App.js`` is not a ``.ts`` or a
    ``.tsx`` file, so the version keeps ``SCREEN_REVIEW_WAITS``, both flags on."""
    _screen_flags(monkeypatch, world.a, world.a)
    ana = _user("ana", world.a)
    admin = _user("admin", world.a, publish_right=True)

    async def go() -> Any:
        pid = await _create(ana)
        await _store_publish(world.a, ana.email, pid, {**MIRA, "screens/App.js": "var a = 1;\n"})
        asked = await _ask(ana, pid)
        _pend(world, pid)
        approve = await _approve(admin, pid, {"files_sha256": _versions(world, pid)[0][2]})
        return pid, asked, approve

    pid, asked, approve = _run(world, go)
    for answer in (asked, approve):
        assert _is_http(answer, 409, "review_conflict"), answer
        assert answer.detail["message"] == store.SCREEN_REVIEW_WAITS
    assert _versions(world, pid)[0][3] == "pending"
