"""Task 5539 (SBX-6f-P3): the host fills the hashes of the lock of a user tool.

Spec: ``project-docs/specs/agent_sandbox.md`` §12.4 decision 6. The model of
the build writes ``name==version`` lines. Before the install, the host asks
PyPI for the wheels of each release (``user_tool_pkgcheck.resolve_lock``)
and writes the lock that pip reads (``user_tool_build.INSTALL_LOCK``) in
``<tool-data>``, outside ``pkg/``. The persist stores that lock, so a later
run installs the same hashed set.

This file also holds the other parts of the task: the plain reason of a
failed round, the refusal of a bad ``read_scopes``, the reach on the card
of a marked chat, and the last sentence of each answer that ends a build.

Each test is database-free. PyPI is the stub of the package check tests
(``_PkgWorld``, through ``stub_pypi`` of the ``engine`` fixture), so no test
reaches the network.
"""
from __future__ import annotations

import asyncio
from typing import Any

import pytest

from tests.unit.test_user_tool_build import (
    _PKG_NOW,
    _PKG_OLD,
    BRIEF,
    GAP,
    GOOD_HASH,
    INPUTS,
    _pkg_pypi,
    _pkg_vuln,
    _PkgWorld,
    _texts,
    chat,  # noqa: F401  (a fixture)
    engine,  # noqa: F401  (a fixture)
    package_files,
    passing,
    stored_tool,  # noqa: F401  (a fixture)
    write_package,
)

#: Two wheels and one sdist of one release on the stub of PyPI.
WHEEL_A = "1" * 64
WHEEL_B = "2" * 64
SDIST = "3" * 64
YANKED_WHEEL = "4" * 64
RELEASE = "/pypi/mtrfixture/1.0.0/json"
PIN_LOCK = "mtrfixture==1.0.0\n"


def _release(*, wheels: tuple[str, ...] = (WHEEL_B, WHEEL_A), sdist: bool = True,
             yanked_wheel: bool = True, yanked: bool = False) -> dict[str, Any]:
    """A release of PyPI: *wheels*, an sdist and a yanked wheel."""
    body = _pkg_pypi()
    files = [{"upload_time_iso_8601": _PKG_OLD, "packagetype": "bdist_wheel",
              "digests": {"sha256": sha}} for sha in wheels]
    if sdist:
        files.append({"upload_time_iso_8601": _PKG_OLD, "packagetype": "sdist",
                      "digests": {"sha256": SDIST}})
    if yanked_wheel:
        files.append({"upload_time_iso_8601": _PKG_OLD, "packagetype": "bdist_wheel",
                      "yanked": True, "digests": {"sha256": YANKED_WHEEL}})
    body["urls"] = files
    body["info"]["yanked"] = yanked
    return body


def _hashed(*hashes: str) -> str:
    return "mtrfixture==1.0.0" + "".join(f" --hash=sha256:{h}" for h in hashes) + "\n"


def _grants(engine: Any) -> list[tuple[str, ...]]:  # noqa: F811
    return [c[1] for c in engine.broker.calls if c[0] == "grant"]


def _pip_execs(engine: Any) -> list[tuple[Any, ...]]:  # noqa: F811
    return [c for c in engine.broker.execs() if "pip install" in c[1]]


def _seen_lock(engine: Any) -> list[str]:  # noqa: F811
    """Keep the text of ``install.lock`` at each pip exec of the round."""
    seen: list[str] = []
    passing(engine.broker)
    plain = engine.broker.on_exec

    def run(command: str, env_file: Any) -> Any:
        if "pip install" in command:
            seen.append((engine.tool_data / engine.ute.INSTALL_LOCK).read_text("utf-8"))
        return plain(command, env_file)

    engine.broker.on_exec = run
    return seen


async def _one_round(engine: Any, lock: str) -> tuple[Any, Any]:  # noqa: F811
    async with engine.ute.start_build({"crm:read"}) as build:
        write_package(engine.tool_data / "pkg", package_files(lock=lock))
        result = await build.run_smoke()
    return build, result


# ── the resolve on the engine (criterion 1) ────────────────────────────────


async def test_a_pin_lock_resolves_to_a_hashed_lock_and_asks_the_grant(engine: Any) -> None:  # noqa: F811
    """A ``name==version`` lock gets the hash of each wheel of that release
    that is not yanked, in hash order, before the install. The grant of the
    PyPI hosts follows, and pip reads ``install.lock``, never
    ``pkg/requirements.lock``. The copy keeps the model's file and the lock
    that pip read.

    Mutation: keep the sdist or the yanked wheel, or skip the write of
    ``install.lock`` -> red."""
    ute = engine.ute
    engine.pypi.pypi[RELEASE] = _release()
    seen = _seen_lock(engine)
    build, result = await _one_round(engine, PIN_LOCK)
    assert result.passed, result
    want = _hashed(WHEEL_A, WHEEL_B)
    assert seen == [want]
    assert ute.INSTALL_HOSTS in _grants(engine)
    [pip] = _pip_execs(engine)
    assert pip[1].endswith(f"-r /workspace/.run/{ute.INSTALL_LOCK}")
    assert pip[3] == ute.INSTALL_HOSTS, "pip runs with the PyPI grant"
    assert [[tuple(line) for line in lines] for lines in engine.pypi.resolves] == [
        [("mtrfixture", "1.0.0", ())]]
    assert build.checked is not None
    assert build.checked.files["requirements.lock"] == PIN_LOCK
    assert build.checked.installed_lock == want
    assert build.checked.files_to_keep()["requirements.lock"] == want
    assert sorted(p.name for p in (engine.tool_data / "pkg").iterdir()) == sorted(
        ute.PACKAGE_FILES), "pkg/ keeps its five files"


async def test_an_empty_lock_skips_the_resolve_and_the_grant(engine: Any) -> None:  # noqa: F811
    """An empty lock asks no PyPI, grants no PyPI host and runs no pip.
    Mutation: resolve an empty lock, or grant before the lock check -> red."""
    ute = engine.ute
    passing(engine.broker)
    build, result = await _one_round(engine, "")
    assert result.passed, result
    assert engine.pypi.resolves == [] and engine.pypi.seen == []
    assert ute.INSTALL_HOSTS not in _grants(engine)
    assert _pip_execs(engine) == []
    assert build.checked is not None and build.checked.installed_lock is None
    assert build.checked.files_to_keep()["requirements.lock"] == ""


@pytest.mark.parametrize(("case", "reason", "outcome"), [
    ("status", "http_status", "failed"),
    ("fault", "http_error", "failed"),
    ("json", "bad_json", "failed"),
    ("yanked", "yanked", "refused"),
    ("sdist_only", "no_wheel", "refused"),
    ("all_yanked", "no_wheel", "refused"),
])
async def test_a_pypi_fault_or_a_bad_release_fails_closed(
        engine: Any, case: str, reason: str, outcome: str) -> None:  # noqa: F811
    """Fail closed: a PyPI fault, a yanked release and a release with no
    wheel each fail the round with ``lock_resolve_<reason>``, before any
    grant and any pip. The build model reads a plain hint, and the chat reads
    a plain reason.

    Mutation: let a fault through to the install, or grant first -> red."""
    import httpx

    ute = engine.ute
    world = engine.pypi
    if case == "status":
        world.status[RELEASE] = 503
    elif case == "fault":
        world.fault = httpx.ConnectError("no route")
    elif case == "json":
        world.raw[RELEASE] = b"{not json"
    elif case == "yanked":
        world.pypi[RELEASE] = _release(yanked=True)
    elif case == "sdist_only":
        world.pypi[RELEASE] = _release(wheels=(), yanked_wheel=False)
    else:
        world.pypi[RELEASE] = _release(wheels=())
    passing(engine.broker)
    async with ute.start_build({"crm:read"}) as build:
        write_package(engine.tool_data / "pkg", package_files(lock=PIN_LOCK))
        told = await ute._session_smoke(build, asyncio.Event())
    [result] = build.results
    assert (result.passed, result.outcome, result.error_class) == (
        False, outcome, ute.LOCK_RESOLVE + reason)
    assert ute.INSTALL_HOSTS not in _grants(engine)
    assert _pip_execs(engine) == []
    assert not (engine.tool_data / ute.INSTALL_LOCK).exists()
    hint = ute._session_hint(result.error_class)
    assert hint and told.startswith(f"smoke_test failed: {result.error_class} (round 1 of 3). "
                                    f"{hint}\n"), told
    assert ute.plain_reason(result.error_class) == ute._PLAIN_RESOLVE
    assert [r["error_class"] for r in engine.stores.rows if r["phase"] == "smoke"] == [
        ute.LOCK_RESOLVE + reason]


async def test_a_model_hash_must_be_a_wheel_that_pypi_lists(engine: Any) -> None:  # noqa: F811
    """The old form stays valid: a line with a hash that PyPI lists as a
    wheel of the release keeps that hash only. A made-up hash, or the hash of
    the sdist, refuses ``lock_resolve_hash_unknown`` with no grant.

    Mutation: keep a hash that PyPI does not list, or widen a given hash to
    every wheel -> red."""
    ute = engine.ute
    engine.pypi.pypi[RELEASE] = _release()
    seen = _seen_lock(engine)
    _build, result = await _one_round(engine, _hashed(WHEEL_B))
    assert result.passed, result
    assert seen == [_hashed(WHEEL_B)]
    for bad in ("c" * 64, SDIST, YANKED_WHEEL):
        engine.broker.calls.clear()
        _build, refused = await _one_round(engine, _hashed(WHEEL_A, bad))
        assert (refused.outcome, refused.error_class) == (
            "refused", ute.LOCK_RESOLVE + "hash_unknown"), bad
        assert ute.INSTALL_HOSTS not in _grants(engine), bad


async def test_a_resolved_lock_over_its_cap_refuses(
        engine: Any, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    """The resolved lock goes into the stored files, so it has a cap.
    Mutation: drop the cap -> red."""
    ute = engine.ute
    engine.pypi.pypi[RELEASE] = _release()
    monkeypatch.setattr(ute, "INSTALL_LOCK_MAX_BYTES", 40)
    _build, result = await _one_round(engine, PIN_LOCK)
    assert (result.outcome, result.error_class) == ("refused", ute.LOCK_RESOLVE_TOO_LARGE)
    assert ute.INSTALL_HOSTS not in _grants(engine)


def test_the_inline_build_still_refuses_a_pin_line(tmp_path: Any) -> None:
    """An inline build uses the image only (SBX-20b decision 4). A lock with
    a pin and no hash refuses too, so it never gets the PyPI grant.
    Mutation: let the image_only check skip a line with no hash -> red."""
    from acb_skills import user_tool_build as ute

    pkg = write_package(tmp_path / "pkg", package_files(lock=PIN_LOCK))
    with pytest.raises(ute.PackageRefused) as exc:
        ute.check_package(pkg, {"crm:read"}, image_only=True)
    assert exc.value.code == ute.LOCK_NOT_EMPTY
    assert ute.check_package(pkg, {"crm:read"}).lock_lines == 1


async def test_the_inline_install_never_resolves(engine: Any) -> None:  # noqa: F811
    """The second stop of an inline build answers before the resolve, so
    PyPI never hears of the lock. Mutation: resolve first -> red."""
    ute = engine.ute
    async with ute.start_build({"crm:read"}, image_only=True) as build:
        write_package(engine.tool_data / "pkg", package_files(lock=PIN_LOCK))
        checked = ute.check_package(engine.tool_data / "pkg", {"crm:read"})
        failed = await build._install(checked, PIN_LOCK, build=True)
        await build._revoke(False)
    assert failed is not None and failed.error_class == ute.LOCK_NOT_EMPTY
    assert engine.pypi.resolves == []


# ── the stored tool keeps the hashed set (criterion 1) ─────────────────────


async def test_the_stored_tool_keeps_the_hashed_set(chat: Any) -> None:  # noqa: F811
    """The persist stores the lock that pip read, and the host package check
    gets each hash of it. The manifest names the pin. A stored run of those
    files installs the same lock again.

    Mutation: persist ``copy.files`` (the pins of the model) -> red."""
    from acb_skills import user_tool_pkgcheck as pc

    w = chat
    ute = w.ute
    w.engine.pypi.pypi[RELEASE] = _release()

    async def script(build: Any) -> None:
        passing(w.broker)
        write_package(build.tool_data / "pkg", package_files(lock=PIN_LOCK))
        await build.run_smoke()

    w.script = script
    told = await ute.build_tool(GAP, ["crm:read"], BRIEF, INPUTS)
    assert told.startswith("The tool of the gap"), told
    want = _hashed(WHEEL_A, WHEEL_B)
    [call] = w.persisted
    assert call["files"]["requirements.lock"] == want
    assert {k: v for k, v in call["files"].items() if k != "requirements.lock"} == {
        k: v for k, v in _texts(package_files()).items() if k != "requirements.lock"}
    assert call["manifest"]["runtime"] == {"kind": "packages",
                                           "packages": {"mtrfixture": "1.0.0"}}
    assert w.locks == [{"mtrfixture": pc.Pin("1.0.0", WHEEL_A, (WHEEL_B,))}]


async def test_a_stored_run_installs_the_stored_hashes(
        stored_tool: Any, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    """A stored run of a hashed lock asks PyPI to confirm each hash, and pip
    reads the same hashed lock. Mutation: let the stored run widen the line
    to every wheel of the release -> red."""
    from tests.unit.test_user_tool_build import _store_fake

    w = stored_tool
    w.engine.pypi.pypi[RELEASE] = _release(wheels=(WHEEL_A, WHEEL_B, "5" * 64))
    stored = dict(_texts(package_files()), **{"requirements.lock": _hashed(WHEEL_A, WHEEL_B)})
    _store_fake(monkeypatch, w, stored)
    seen = _seen_lock(w.engine)
    told = await w.ute.run_tool(f"pkg:{w.stored.package_id}", INPUTS)
    assert told.startswith("Version 1 of the package"), told
    assert seen == [_hashed(WHEEL_A, WHEEL_B)]


# ── the plain reason of a failed round (criterion 2) ───────────────────────


_MEMBER_DATA = "Lead: Asha Rao, asha@example.com, +91 98450 00000"


@pytest.mark.parametrize(("output", "code"), [
    ("Traceback\nModuleNotFoundError: No module named 'qrcode'\n" + _MEMBER_DATA,
     "smoke_missing_module"),
    ("Traceback\nValueError: bad row\n" + _MEMBER_DATA, "smoke_exit_code"),
])
async def test_a_failed_round_names_its_reason_and_no_output(
        chat: Any, output: str, code: str) -> None:  # noqa: F811
    """A smoke command that fails on a missing module gets its own code.
    The build model reads a hint that says what to write. The chat reads a
    short plain reason, and never the output, which can hold data of the
    member. Mutation: put the output into the chat text -> red."""
    from orchestrator import sandbox_broker as sb

    w = chat
    ute = w.ute
    replies: list[str] = []

    async def script(build: Any) -> None:
        passing(w.broker)
        plain = w.broker.on_exec

        def run(command: str, env_file: Any) -> Any:
            if command == ute.SMOKE_COMMAND:
                return sb.ExecResult(1, output, len(output), False, 0.1)
            return plain(command, env_file)

        w.broker.on_exec = run
        write_package(build.tool_data / "pkg", package_files(lock=""))
        replies.append(await ute._session_smoke(build, asyncio.Event()))

    w.script = script
    told = await ute.build_tool(GAP, ["crm:read"], BRIEF, INPUTS)
    assert code == (ute.MISSING_MODULE if "ModuleNotFound" in output else ute.EXIT_CODE)
    assert told == ute.FAILED.format(gap=GAP, rounds=1, why=code,
                                     reason=ute.plain_reason(code)), told
    assert "Asha" not in told and "qrcode" not in told and "Traceback" not in told
    assert told.endswith(ute.NO_OTHER_AGENT)
    assert len(ute.plain_reason(code)) <= ute.REASON_MAX
    if code == ute.MISSING_MODULE:
        assert "not installed" in ute.plain_reason(code)
        assert ute._session_hint(code) in replies[0]
        assert "`name==version`" in replies[0]
    else:
        assert ute._session_hint(code) is None


async def test_a_failed_install_names_its_reason(chat: Any) -> None:  # noqa: F811
    """A failed pip run gives the plain reason of the install, and its
    output stays out of the chat. Mutation: drop the reason -> red."""
    from orchestrator import sandbox_broker as sb

    w = chat
    ute = w.ute
    w.engine.pypi.pypi[RELEASE] = _release()

    async def script(build: Any) -> None:
        def run(command: str, env_file: Any) -> Any:
            if "pip install" in command:
                text = "ERROR: THESE PACKAGES DO NOT MATCH THE HASHES " + _MEMBER_DATA
                return sb.ExecResult(1, text, 60, False, 0.1)
            return None

        w.broker.on_exec = run
        write_package(build.tool_data / "pkg", package_files(lock=PIN_LOCK))
        await build.run_smoke()

    w.script = script
    told = await ute.build_tool(GAP, ["crm:read"], BRIEF, INPUTS)
    assert ute.plain_reason(ute.INSTALL_FAILED) in told
    assert "Asha" not in told and "HASHES" not in told


def test_each_code_has_a_plain_reason_and_each_hint_is_a_reason_code() -> None:
    """Each plain reason is fixed text inside the cap. A ``run_`` code reads
    as its ``smoke_`` code. Each key of the resolve hints is a reason code of
    the resolve. Mutation: rename a reason code of the resolve -> red."""
    from acb_skills import user_tool_build as ute
    from acb_skills import user_tool_pkgcheck as pc

    assert ute.plain_reason("run_missing_module") == ute.plain_reason(ute.MISSING_MODULE)
    assert ute.plain_reason("pkgcheck_young") == ute._PLAIN_PKGCHECK
    assert ute.plain_reason("package_lock_line") == ute.plain_reason(ute.LOCK_LINE)
    assert ute.plain_reason("anything_else") == ute._PLAIN_DEFAULT
    assert ute.plain_reason(None) == ute._PLAIN_DEFAULT
    for text in (*ute._PLAIN_REASONS.values(), ute._PLAIN_RESOLVE, ute._PLAIN_PACKAGE,
                 ute._PLAIN_PKGCHECK, ute._PLAIN_DEFAULT):
        assert 0 < len(text) <= ute.REASON_MAX and "{" not in text, text
    codes = {getattr(pc, n) for n in dir(pc) if n.isupper() and isinstance(getattr(pc, n), str)}
    assert set(ute._RESOLVE_HINTS) <= codes, set(ute._RESOLVE_HINTS) - codes
    for reason in ute._RESOLVE_HINTS:
        assert len(ute.LOCK_RESOLVE + reason) <= 64


def test_the_lock_rule_says_pins_and_that_the_host_adds_hashes() -> None:
    """The build model is told to write pins and each indirect package, and
    that the host adds the hashes. The inline rule stays as it was.
    Mutation: ask the model for a hash again -> red."""
    from acb_skills import user_tool_build as ute

    text = ute._session_instructions()
    assert "`<name>==<version>`" in text and "Write no hash" in text
    assert "the host adds the hash of each wheel" in text
    assert "each package that those packages need" in text
    assert "--hash" not in text
    inline = ute._session_instructions(image_only=True)
    assert ute._LOCK_RULE_IMAGE_ONLY in inline and ute._LOCK_RULE not in inline


def test_the_lock_line_rule_and_the_stored_lock_parse() -> None:
    """A pin with none, one or many hashes passes the check. A stored lock
    must hold a hash on each line, and ``lock_hashes`` gives each one.
    Mutation: let ``lock_pins`` read a pin with no hash -> red."""
    from acb_skills import user_tool_build as ute

    many = _hashed(WHEEL_A, WHEEL_B)
    assert ute._lock_entries(PIN_LOCK + many.replace("mtrfixture", "other")) == [
        ("mtrfixture", "1.0.0", ()), ("other", "1.0.0", (WHEEL_A, WHEEL_B))]
    assert ute.lock_hashes(many) == {"mtrfixture": ("1.0.0", (WHEEL_A, WHEEL_B))}
    assert ute.lock_pins(many) == {"mtrfixture": ("1.0.0", WHEEL_A)}
    assert ute.lock_hashes(PIN_LOCK) is None and ute.lock_pins(PIN_LOCK) is None
    assert ute._lock_entries("mtrfixture==1.0.0 --index-url https://x\n") is None
    assert ute._lock_entries(f"mtrfixture==1.0.0 --hash=sha256:{GOOD_HASH} junk\n") is None


# ── the package check module: resolve_lock (criterion 1) ───────────────────


async def _resolve(world: _PkgWorld, lines: list[tuple[str, str, tuple[str, ...]]]) -> Any:
    from acb_skills import user_tool_pkgcheck as pc

    async with world.client() as client:
        return await pc.resolve_lock([pc.LockLine(*line) for line in lines], client=client)


async def test_resolve_lock_keeps_the_order_and_the_name() -> None:
    """The lines keep the order of the lock and the name as written. The
    text has one ``--hash`` option for each hash. Mutation: sort the lines
    -> red."""
    world = _PkgWorld()
    world.pypi["/pypi/zz/2.0/json"] = _release(wheels=(WHEEL_B,))
    world.pypi["/pypi/Aa_b/1.0/json"] = _release(wheels=(WHEEL_A,))
    got = await _resolve(world, [("zz", "2.0", ()), ("Aa_b", "1.0", ())])
    assert got.ok and got.text() == (f"zz==2.0 --hash=sha256:{WHEEL_B}\n"
                                     f"Aa_b==1.0 --hash=sha256:{WHEEL_A}\n")
    assert sorted(r.url.path for r in world.seen) == ["/pypi/Aa_b/1.0/json", "/pypi/zz/2.0/json"]


@pytest.mark.parametrize(("lines", "reason"), [
    ([("-bad", "1.0", ())], "bad_name"),
    ([("ok", "v1", ())], "bad_version"),
    ([("ok", "1.0", ("X" * 64,))], "bad_hash"),
    ([("Same.Name", "1.0", ()), ("same_name", "2.0", ())], "duplicate_name"),
])
async def test_resolve_lock_refuses_a_bad_line_before_any_call(
        lines: list[tuple[str, str, tuple[str, ...]]], reason: str) -> None:
    """A bad name, version or hash, and a name twice (after PEP 503), refuse
    with no call. Mutation: drop a check -> red."""
    world = _PkgWorld()
    got = await _resolve(world, lines)
    assert (got.ok, got.reason) == (False, reason)
    assert world.seen == []


async def test_resolve_lock_refuses_too_many_wheels_and_a_slow_answer(
        monkeypatch: pytest.MonkeyPatch) -> None:
    """A release with more than ``MAX_WHEELS`` wheels refuses, and so does
    a PyPI that answers after the deadline. Mutation: drop the cap or the
    deadline -> red."""
    from acb_skills import user_tool_pkgcheck as pc

    world = _PkgWorld()
    world.pypi["/pypi/big/1.0/json"] = _release(wheels=tuple(f"{i:064x}" for i in range(5)))
    monkeypatch.setattr(pc, "MAX_WHEELS", 4)
    got = await _resolve(world, [("big", "1.0", ())])
    assert (got.ok, got.reason, got.package) == (False, pc.TOO_MANY_WHEELS, "big")
    monkeypatch.setattr(pc, "CHECK_TIMEOUT_S", 0.05)
    world.delay = 1.0
    got = await _resolve(world, [("slow", "1.0", ())])
    assert (got.ok, got.reason) == (False, pc.DEADLINE)


async def test_resolve_lock_of_no_line_calls_nothing() -> None:
    world = _PkgWorld()
    got = await _resolve(world, [])
    assert got.ok and got.lines == () and got.text() == "" and world.seen == []


async def test_the_age_rule_reads_each_hash_of_a_line() -> None:
    """A resolved line holds each wheel, and pip can take any of them. So a
    young second wheel refuses the persist. Mutation: check the first hash
    only -> red."""
    from acb_skills import user_tool_pkgcheck as pc

    world = _PkgWorld()
    young = "2026-11-28T00:00:00.000000Z"
    body = _pkg_pypi(uploads=[_PKG_OLD, young])
    world.pypi["/pypi/pkg/1.0/json"] = body
    second = body["urls"][1]["digests"]["sha256"]
    async with world.client() as client:
        old_only = await pc.check_lock({"pkg": ("1.0", GOOD_HASH)}, client=client, now=_PKG_NOW)
        both = await pc.check_lock({"pkg": ("1.0", GOOD_HASH, (second,))}, client=client,
                                   now=_PKG_NOW)
        bad = await pc.check_lock({"pkg": ("1.0", GOOD_HASH, ("Z",))}, client=client,
                                  now=_PKG_NOW)
    assert old_only.ok
    assert (both.ok, both.reason) == (False, pc.YOUNG)
    assert (bad.ok, bad.reason) == (False, pc.BAD_HASH)


# ── the first build_tool answer (criterion 3) ──────────────────────────────


@pytest.mark.parametrize(("scopes", "fault"), [
    # Task 6028: [] is a tool that reads no data, not a fault. No value
    # still refuses.
    (None, "read_scopes is missing"),
    ("crm:read", "read_scopes is not a list"),
    (["artifacts:read"], "read_scopes names a scope that is not a read scope of the door"),
    (["crm:read"] * 9, "read_scopes names more than 8 scopes"),
])
async def test_a_bad_read_scopes_says_what_is_missing_and_what_to_send(
        chat: Any, scopes: Any, fault: str) -> None:  # noqa: F811
    """Proof 3: the first call sent no read scope and got a short refusal.
    Now the refusal names the fault and the scopes to send, and it starts
    nothing. Mutation: answer the old text -> red."""
    # The build vocabulary leaves out the POST-read scope until the client
    # slice (SBX-2d decision 6), so the refusal names SANDBOX_BUILD_READ_SCOPES.
    from acb_common.app_manifests import SANDBOX_BUILD_READ_SCOPES

    w = chat
    told = await w.ute.build_tool(GAP, scopes, BRIEF, INPUTS)
    assert told.startswith("build_tool refused: " + fault), told
    assert ", ".join(sorted(SANDBOX_BUILD_READ_SCOPES)) in told
    assert "Send [] for a tool that reads no data" in told and told.endswith("Nothing started.")
    assert w.cards == [] and w.sessions == []


# ── the card of a marked chat (criterion 4) ────────────────────────────────


async def test_a_marked_chat_card_names_the_pypi_install(monkeypatch: pytest.MonkeyPatch) -> None:
    """In a marked chat, the card of a ``build_tool`` call says that the
    call may install from PyPI (pypi.org and files.pythonhosted.org), and
    it keeps the warning that a mail could ask for this call. A tool with
    no reach keeps the old text. The hold itself does not change: a no
    still refuses the call.

    Mutations: drop the ``__egress_reach__`` pass of the gate, or drop the
    mail warning from a card with a reach -> red."""
    from acb_skills import ask_tools
    from acb_skills import user_tool_build as ute
    from acb_skills.permission_policy import UNTRUSTED_ANSWER_CONFIRM
    from orchestrator import _tool_injection as ti

    ran: list[str] = []

    async def build_tool(gap_id: str = "") -> str:
        ran.append(gap_id)
        return "built"

    async def fetch_page(url: str = "") -> str:
        ran.append(url)
        return "fetched"

    for fn in (build_tool, fetch_page):
        fn.__tool_risk__ = ute._risk()  # type: ignore[attr-defined]
    build_tool.__egress_reach__ = ute.BUILD_REACH  # type: ignore[attr-defined]
    cards: list[tuple[str, str]] = []

    async def confirm(title: str, detail: str = "", context: str = "", **_kw: Any) -> bool:
        cards.append((title, detail))
        return False

    async def marked(*_a: Any, **_k: Any) -> str:
        return ti.MARK_MARKED

    async def no_refusal(_tool: str) -> None:
        return None

    monkeypatch.setattr(ask_tools, "request_confirmation", confirm)
    monkeypatch.setattr(ti, "_untrusted_answer_card_refusal", lambda: None)
    monkeypatch.setattr(ti, "_permission_gate",
                        lambda *_a, **_k: (True, UNTRUSTED_ANSWER_CONFIRM))
    monkeypatch.setattr(ti, "session_mark_state", marked)
    monkeypatch.setattr(ti, "_store_write_refusal", no_refusal)
    told = await ti._gate_injected_tool(build_tool)(gap_id="g")
    other = await ti._gate_injected_tool(fetch_page)(url="https://example.com")
    assert told == ti.UNTRUSTED_ANSWER_REFUSED.format(tool="build_tool")
    assert other == ti.UNTRUSTED_ANSWER_REFUSED.format(tool="fetch_page")
    assert ran == []
    (_t1, detail), (_t2, plain) = cards
    assert detail.startswith(ute.BUILD_REACH)
    assert "pypi.org and files.pythonhosted.org" in detail
    assert detail.endswith(plain), (detail, plain)
    assert "PyPI" not in plain and "A mail could ask for this call." in plain
    assert "pypi.org and files.pythonhosted.org" in ute.CARD_PYPI
    assert getattr(ute.build_tool, "__egress_reach__", None) == ute.BUILD_REACH
    assert getattr(ute.run_tool, "__egress_reach__", None) is ute._run_tool_reach


# ── no route to another agent (criterion 5) ────────────────────────────────


def test_each_answer_that_ends_a_build_sends_the_member_nowhere() -> None:
    """The answers that end a build say not to send the member to another
    agent, as the no-match sentences of ``tool_gap_path`` do. Mutation: drop
    the sentence from FAILED -> red."""
    from acb_skills import user_tool_build as ute

    for text in (ute.FAILED, ute.NOT_STARTED, ute.DECLINED):
        assert text.endswith(ute.NO_OTHER_AGENT), text
    assert "another agent" in ute.NO_OTHER_AGENT


# ── fix round 2: the reach of run_tool (criterion 4) ───────────────────────


def _stored_copy(lock: str) -> Any:
    from acb_skills import user_tool_build as ute

    raw = package_files(lock=lock)
    return ute.CheckedCopy(package=ute._check_files(raw, {"crm:read"}), files=_texts(raw),
                           sha256="")


@pytest.mark.parametrize(("lock", "found", "want"), [
    ("", None, None),
    (PIN_LOCK, None, "pypi"),
    (PIN_LOCK, "pkg_not_found", None),
    (PIN_LOCK, "boom", None),
])
async def test_the_reach_of_run_tool_follows_the_stored_lock(
        monkeypatch: pytest.MonkeyPatch, lock: str, found: str | None, want: str | None) -> None:
    """``run_tool`` names the install from PyPI only when the stored lock of
    the package has a line. An empty lock, a refusal and a fault give no
    reach, so the card keeps its plain warning.

    Mutation: give PYPI_REACH for each stored tool -> red."""
    from acb_skills import user_tool_build as ute

    async def stored(org: str, member: str, pid: str) -> Any:
        if found == "boom":
            raise RuntimeError("db down")
        if found is not None:
            return None, None, found
        return _stored_copy(lock), 1, None

    monkeypatch.setattr(ute, "_chat_turn", lambda: ("org-a", "ana@example.com", "t", "r"))
    monkeypatch.setattr(ute, "_stored_tool", stored)
    got = await ute._run_tool_reach({"package_id": "pkg:" + "1" * 32, "inputs": {}})
    assert got == (ute.PYPI_REACH if want == "pypi" else None)
    assert await ute._run_tool_reach({"package_id": "not a pkg id"}) is None
    monkeypatch.setattr(ute, "_chat_turn", lambda: None)
    assert await ute._run_tool_reach({"package_id": "pkg:" + "1" * 32}) is None


async def test_a_marked_chat_card_of_an_empty_lock_run_says_no_pypi(
        monkeypatch: pytest.MonkeyPatch) -> None:
    """In a marked chat, the card of ``run_tool`` for a stored tool with an
    empty lock does not say that the call installs from PyPI. With a lock it
    does, and both keep the mail warning. A reach function that raises gives
    the plain card.

    Mutation: read ``__egress_reach__`` as a text only -> red."""
    from acb_skills import ask_tools
    from acb_skills import user_tool_build as ute
    from acb_skills.permission_policy import UNTRUSTED_ANSWER_CONFIRM
    from orchestrator import _tool_injection as ti

    locks = ["", PIN_LOCK]

    async def stored(org: str, member: str, pid: str) -> Any:
        return _stored_copy(locks.pop(0)), 1, None

    async def run_tool(package_id: str = "", inputs: Any = None) -> str:
        return "ran"

    async def broken(_kwargs: Any) -> str:
        raise RuntimeError("no store")

    async def other_tool(package_id: str = "") -> str:
        return "ran"

    run_tool.__tool_risk__ = ute._risk()  # type: ignore[attr-defined]
    run_tool.__egress_reach__ = ute._run_tool_reach  # type: ignore[attr-defined]
    other_tool.__tool_risk__ = ute._risk()  # type: ignore[attr-defined]
    other_tool.__egress_reach__ = broken  # type: ignore[attr-defined]
    cards: list[str] = []

    async def confirm(title: str, detail: str = "", context: str = "", **_kw: Any) -> bool:
        cards.append(detail)
        return False

    async def marked(*_a: Any, **_k: Any) -> str:
        return ti.MARK_MARKED

    async def no_refusal(_tool: str) -> None:
        return None

    monkeypatch.setattr(ute, "_chat_turn", lambda: ("org-a", "ana@example.com", "t", "r"))
    monkeypatch.setattr(ute, "_stored_tool", stored)
    monkeypatch.setattr(ask_tools, "request_confirmation", confirm)
    monkeypatch.setattr(ti, "_untrusted_answer_card_refusal", lambda: None)
    monkeypatch.setattr(ti, "_permission_gate",
                        lambda *_a, **_k: (True, UNTRUSTED_ANSWER_CONFIRM))
    monkeypatch.setattr(ti, "session_mark_state", marked)
    monkeypatch.setattr(ti, "_store_write_refusal", no_refusal)
    gated = ti._gate_injected_tool(run_tool)
    pid = "pkg:" + "1" * 32
    for _ in range(2):
        told = await gated(package_id=pid, inputs={})
        assert told == ti.UNTRUSTED_ANSWER_REFUSED.format(tool="run_tool")
    await ti._gate_injected_tool(other_tool)(package_id=pid)
    empty, locked, faulted = cards
    assert "PyPI" not in empty and "A mail could ask for this call." in empty
    assert locked.startswith(ute.PYPI_REACH) and locked.endswith(empty)
    assert faulted == empty


# ── fix round 2: the licence and the age rules of a build round ────────────


def _old_and_young(old: tuple[str, ...], young: tuple[str, ...]) -> dict[str, Any]:
    """A release with *old* wheels and *young* wheels of one day ago."""
    from datetime import UTC, datetime, timedelta

    body = _release(wheels=old, sdist=False, yanked_wheel=False)
    stamp = (datetime.now(UTC) - timedelta(days=1)).isoformat()
    body["urls"] += [{"upload_time_iso_8601": stamp, "packagetype": "bdist_wheel",
                      "digests": {"sha256": sha}} for sha in young]
    return body


@pytest.mark.parametrize(("info", "reason"), [
    ({"license_expression": "GPL-3.0-only"}, "licence_outside"),
    # The qrcode case: no expression, and a classifier outside the list.
    ({"license_expression": None,
      "classifiers": ["License :: Other/Proprietary License"]}, "licence_outside"),
    # An SPDX id that is not on the list. HPND is the parent of MIT-CMU.
    ({"license_expression": "HPND"}, "licence_outside"),
    ({"license_expression": None, "classifiers": []}, "licence_missing"),
])
async def test_a_build_round_refuses_a_licence_before_the_grant(
        chat: Any, info: dict[str, Any], reason: str) -> None:  # noqa: F811
    """A build round applies the licence rule of the persist check at the
    resolve, on the same JSON of PyPI, before the grant. No pip runs. The
    build model reads the package name and the allowed licences. The chat
    reads a fixed reason with no package name and no output.

    Mutation: skip ``_check_licence`` when ``rules`` is true -> red."""
    from acb_skills import user_tool_pkgcheck as pc

    w = chat
    ute = w.ute
    body = _release()
    body["info"].update(info)
    if info.get("license_expression") is None:
        body["info"].pop("license_expression", None)
    w.engine.pypi.pypi["/pypi/qrcodefix/7.4.2/json"] = body
    replies: list[str] = []

    async def script(build: Any) -> None:
        passing(w.broker)
        write_package(build.tool_data / "pkg", package_files(lock="qrcodefix==7.4.2\n"))
        replies.append(await ute._session_smoke(build, asyncio.Event()))

    w.script = script
    told = await ute.build_tool(GAP, ["crm:read"], BRIEF, INPUTS)
    assert _grants(w.engine) == [] and _pip_execs(w.engine) == []
    assert w.engine.pypi.kwargs[-1].get("rules") is True
    [reply] = replies
    assert f"smoke_test failed: lock_resolve_{reason}" in reply
    assert "qrcodefix" in reply
    assert pc.ALLOWED_LICENCES_TEXT in reply
    plain = ute.plain_reason(ute.LOCK_RESOLVE + reason)
    assert plain in told and "qrcodefix" not in told
    assert "licence" in plain


def test_the_lock_rule_names_the_licences_and_prefers_pure_python() -> None:
    """The build model reads the allowed licences, the age rule and the
    advice to prefer a pure-Python package with few dependencies. The list
    of the text is the one of ``user_tool_pkgcheck``.

    Mutation: drop the licences from ``_LOCK_RULE`` -> red."""
    from acb_skills import user_tool_build as ute
    from acb_skills import user_tool_pkgcheck as pc

    text = ute._session_instructions()
    assert pc.ALLOWED_LICENCES_TEXT in text
    for name in ("MIT", "MIT-CMU", "BSD-2-Clause", "BSD-3-Clause", "Apache-2.0", "ISC", "MPL-2.0"):
        assert name in pc.ALLOWED_LICENCES_TEXT
        low = name.lower()
        assert low in pc._ALLOWED_SPDX or pc._BSD_SPDX.fullmatch(low)
    assert "pure-Python package with few dependencies" in text
    assert "at least 14 days old" in text


async def test_a_build_round_keeps_only_the_old_wheels(engine: Any) -> None:  # noqa: F811
    """A build round keeps only the wheels that pass the age rule, so the
    stored set passes the persist check. Mutation: keep each wheel -> red."""
    engine.pypi.pypi[RELEASE] = _old_and_young((WHEEL_A,), (WHEEL_B,))
    seen = _seen_lock(engine)
    build, result = await _one_round(engine, PIN_LOCK)
    assert result.passed, result
    assert seen == [_hashed(WHEEL_A)]
    assert build._installed == _hashed(WHEEL_A)


async def test_a_build_round_refuses_a_release_with_no_old_wheel(engine: Any) -> None:  # noqa: F811
    """A release with only young wheels refuses before the grant, so a new
    package never runs in the smoke step. Mutation: let an empty set pass
    -> red."""
    ute = engine.ute
    engine.pypi.pypi[RELEASE] = _old_and_young((), (WHEEL_A, WHEEL_B))
    seen = _seen_lock(engine)
    _build, result = await _one_round(engine, PIN_LOCK)
    assert (result.outcome, result.error_class) == ("refused", ute.LOCK_RESOLVE + "young")
    assert seen == [] and _grants(engine) == []
    assert "14 days" in ute.plain_reason(result.error_class)
    assert "older version" in ute._session_hint(result.error_class)


async def test_a_stored_run_keeps_its_hashes_with_no_build_rules(
        stored_tool: Any, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    """A stored run keeps the rules of today: no licence rule and no age
    rule at the resolve, so a wheel or a licence text that PyPI changes
    later does not break it. It installs the stored hashes only.

    Mutation: pass ``rules=True`` from a stored run -> red."""
    from tests.unit.test_user_tool_build import _store_fake

    w = stored_tool
    body = _old_and_young((WHEEL_A,), ("5" * 64,))
    body["info"]["license_expression"] = "GPL-3.0-only"
    w.engine.pypi.pypi[RELEASE] = body
    w.engine.pypi.osv["osv:mtrfixture:"] = _pkg_vuln(database_specific={"severity": "HIGH"})
    stored = dict(_texts(package_files()), **{"requirements.lock": _hashed(WHEEL_A)})
    _store_fake(monkeypatch, w, stored)
    seen = _seen_lock(w.engine)
    told = await w.ute.run_tool(f"pkg:{w.stored.package_id}", INPUTS)
    assert told.startswith("Version 1 of the package"), told
    assert seen == [_hashed(WHEEL_A)]
    assert w.engine.pypi.kwargs[-1].get("rules") is False
    # Task 5563: a stored run asks no OSV, so a later advisory changes nothing.
    assert [r.url.host for r in w.engine.pypi.seen] == ["pypi.org"]


async def test_resolve_lock_rules_on_a_given_hash() -> None:
    """With the rules on, a given hash of a young wheel refuses ``young``,
    and a hash that is not a wheel still refuses ``hash_unknown``. With the
    rules off, the young hash passes. Mutation: check the age of the kept
    hashes only when the line has no hash -> red."""
    from acb_skills import user_tool_pkgcheck as pc

    world = _PkgWorld()
    world.pypi[RELEASE] = _old_and_young((WHEEL_A,), (WHEEL_B,))

    async def go(hashes: tuple[str, ...], rules: bool) -> Any:
        async with world.client() as client:
            return await pc.resolve_lock([pc.LockLine("mtrfixture", "1.0.0", hashes)],
                                         client=client, rules=rules)

    assert (await go((WHEEL_B,), True)).reason == pc.YOUNG
    assert (await go((SDIST,), True)).reason == pc.HASH_UNKNOWN
    assert (await go((WHEEL_B,), False)).ok
    got = await go((WHEEL_A, WHEEL_B), True)
    assert got.ok and got.lines[0].hashes == (WHEEL_A,)
    with pytest.raises(ValueError):
        await pc.resolve_lock([], rules=True, now=_PKG_NOW.replace(tzinfo=None))


# ── fix round 2: the files cap at the resolve (item 5) ─────────────────────


async def test_a_build_round_refuses_files_that_the_store_cannot_keep(
        engine: Any, monkeypatch: Any) -> None:  # noqa: F811
    """A package that fits the store with the model's pins, and not with the
    resolved hashes, refuses at the resolve, before the grant. So no full
    install and smoke run ends in a refused persist.

    The store takes 5 MiB since STU-CAP-1, and a tool of a chat holds 256 KiB
    (``PACKAGE_MAX_BYTES``). So the test lowers the cap of the store to reach
    the check.

    Mutation: drop the files check of ``_resolve`` -> red."""
    import json

    from acb_common import studio_paths

    MAX_FILES_BYTES = 262_144
    monkeypatch.setattr(studio_paths, "MAX_FILES_BYTES", MAX_FILES_BYTES)
    ute = engine.ute
    engine.pypi.pypi[RELEASE] = _release()
    hashed = _hashed(WHEEL_A, WHEEL_B)
    base = _texts(package_files(lock=PIN_LOCK))

    def size(files: dict[str, str]) -> int:
        return len(json.dumps(files, ensure_ascii=False).encode("utf-8"))

    room = MAX_FILES_BYTES - size({**base, "requirements.lock": hashed})
    main = base["main.py"] + "#" + "x" * (room + 4) + "\n"
    assert size({**base, "main.py": main}) <= MAX_FILES_BYTES
    assert size({**base, "main.py": main, "requirements.lock": hashed}) > MAX_FILES_BYTES
    seen = _seen_lock(engine)
    async with ute.start_build({"crm:read"}) as build:
        write_package(engine.tool_data / "pkg", package_files(lock=PIN_LOCK, main_py=main))
        result = await build.run_smoke()
    assert (result.outcome, result.error_class) == ("refused", ute.LOCK_RESOLVE_FILES_TOO_LARGE)
    assert seen == [] and _grants(engine) == []
    assert "5 MiB" in ute._session_hint(result.error_class)


# ── task 5563 (SBX-6f-P4): the OSV rule of a build round ───────────────────

#: A lock line with a name that PEP 503 changes, so OSV must get the
#: normalised name, as in the persist check.
_OSV_RELEASE = "/pypi/Qr_Code.Fix/7.4.2/json"
_OSV_KEY = "osv:qr-code-fix:"


@pytest.mark.parametrize(("case", "reason", "outcome"), [
    ("high", "advisory_high", "refused"),
    ("no_severity", "advisory_no_severity", "refused"),
    ("unscored", "advisory_unscored", "refused"),
    ("status", "osv_fault", "failed"),
    ("json", "osv_fault", "failed"),
])
async def test_a_build_round_asks_osv_before_the_grant(
        chat: Any, case: str, reason: str, outcome: str) -> None:  # noqa: F811
    """A build round applies the OSV rule of the persist check at the
    resolve, before the grant, with the normalised name. An advisory
    refuses, and an OSV fault fails, each with no grant and no pip. The
    build model reads the package name and a fixed hint. The chat reads a
    fixed reason with no package name and no output.

    Mutation: skip ``_check_osv`` when ``rules`` is true, or let an OSV
    fault pass -> red."""
    w = chat
    ute = w.ute
    world = w.engine.pypi
    world.pypi[_OSV_RELEASE] = _release()
    if case == "high":
        world.osv[_OSV_KEY] = _pkg_vuln(database_specific={"severity": "HIGH"})
    elif case == "no_severity":
        world.osv[_OSV_KEY] = _pkg_vuln()
    elif case == "unscored":
        world.osv[_OSV_KEY] = _pkg_vuln(severity=[{"type": "CVSS_V4",
                                                   "score": "CVSS:4.0/AV:N"}])
    elif case == "status":
        world.status[_OSV_KEY] = 503
    else:
        world.raw[_OSV_KEY] = b"{not json " + _MEMBER_DATA.encode()
    replies: list[str] = []
    results: list[Any] = []

    async def script(build: Any) -> None:
        passing(w.broker)
        write_package(build.tool_data / "pkg", package_files(lock="Qr_Code.Fix==7.4.2\n"))
        replies.append(await ute._session_smoke(build, asyncio.Event()))
        results.extend(build.results)

    w.script = script
    told = await ute.build_tool(GAP, ["crm:read"], BRIEF, INPUTS)
    assert _grants(w.engine) == [] and _pip_execs(w.engine) == []
    assert w.engine.pypi.kwargs[-1].get("rules") is True
    [result] = results
    assert (result.outcome, result.error_class) == (outcome, ute.LOCK_RESOLVE + reason)
    assert [r.url.host for r in world.seen] == ["pypi.org", "api.osv.dev"]
    [reply] = replies
    assert f"smoke_test failed: lock_resolve_{reason}" in reply
    assert ute._RESOLVE_HINTS[reason] in reply
    assert "Qr_Code.Fix" in reply
    plain = ute.plain_reason(ute.LOCK_RESOLVE + reason)
    assert plain == ute._PLAIN_RESOLVE_RULES[reason]
    assert told == ute.FAILED.format(gap=GAP, rounds=1, why=ute.LOCK_RESOLVE + reason,
                                     reason=plain), told
    assert "Qr_Code" not in told and "Asha" not in told


async def test_resolve_lock_asks_osv_only_with_the_rules() -> None:
    """With the rules on, each line asks OSV once, after PyPI, with the
    normalised name. With the rules off, no line asks OSV. An advisory and a
    fault each refuse the line by name. Mutation: ask OSV in a stored run, or
    with the name as written -> red."""
    from acb_skills import user_tool_pkgcheck as pc

    world = _PkgWorld()
    world.pypi[_OSV_RELEASE] = _release()

    async def go(rules: bool) -> Any:
        world.seen.clear()
        async with world.client() as client:
            return await pc.resolve_lock([pc.LockLine("Qr_Code.Fix", "7.4.2", ())],
                                         client=client, rules=rules, now=_PKG_NOW)

    got = await go(True)
    assert got.ok and got.lines[0].hashes == (WHEEL_A, WHEEL_B)
    import json

    [osv] = [r for r in world.seen if r.url.host == pc.OSV_HOST]
    assert json.loads(osv.content)["package"]["name"] == "qr-code-fix"
    world.osv[_OSV_KEY] = _pkg_vuln(database_specific={"severity": "CRITICAL"})
    got = await go(True)
    assert (got.ok, got.reason, got.package) == (False, pc.ADVISORY_HIGH, "Qr_Code.Fix")
    world.osv.clear()
    world.status[_OSV_KEY] = 500
    assert (await go(True)).reason == pc.OSV_FAULT
    got = await go(False)
    assert got.ok and [r.url.host for r in world.seen] == [pc.PYPI_HOST]


def test_the_two_failed_texts_carry_a_plain_reason() -> None:
    """``STUDIO_FAILED`` and ``RUN_FAILED`` carry the plain reason of the
    code, as ``FAILED`` does. Mutation: drop ``{reason}`` from a text -> red."""
    from acb_skills import user_tool_build as ute

    for text in (ute.FAILED, ute.STUDIO_FAILED, ute.RUN_FAILED):
        assert "The reason: {reason} " in text
        assert text.endswith("give this reason in plain words.") or text.endswith(
            ute.NO_OTHER_AGENT)


def test_a_stored_run_reason_says_run_and_the_build_text_stays() -> None:
    """A stored run reads "run", never "build" or "test run". The build
    texts stay byte-equal. Mutation: pass no ``run=True`` -> red."""
    from acb_skills import user_tool_build as ute

    codes = [*ute._PLAIN_REASONS, ute.RUN_FAULT, "run_exit_code", "run_timeout", None,
             "anything_else", ute.LOCK_RESOLVE + "young", "pkgcheck_young"]
    for code in codes:
        text = ute.plain_reason(code, run=True)
        assert 0 < len(text) <= ute.REASON_MAX, code
        assert "build" not in text.lower() and "test run" not in text, (code, text)
    assert ute.plain_reason(ute.EXIT_CODE) == "The tool stopped with an error in its test run."
    assert ute.plain_reason(ute.SANDBOX_FAILED) == "The build could not run in its sandbox."
    assert ute.plain_reason(None) == ute._PLAIN_DEFAULT
