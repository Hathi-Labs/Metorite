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
        failed = await build._install(checked, PIN_LOCK)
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
    (None, "read_scopes is missing or empty"),
    ([], "read_scopes is missing or empty"),
    (["artifacts:read"], "read_scopes names a scope that is not a read scope of the door"),
    (["crm:read"] * 9, "read_scopes names more than 8 scopes"),
])
async def test_a_bad_read_scopes_says_what_is_missing_and_what_to_send(
        chat: Any, scopes: Any, fault: str) -> None:  # noqa: F811
    """Proof 3: the first call sent no read scope and got a short refusal.
    Now the refusal names the fault and the scopes to send, and it starts
    nothing. Mutation: answer the old text -> red."""
    from acb_auth.sandbox_capabilities import SANDBOX_READ_SCOPES

    w = chat
    told = await w.ute.build_tool(GAP, scopes, BRIEF, INPUTS)
    assert told.startswith("build_tool refused: " + fault), told
    assert ", ".join(sorted(SANDBOX_READ_SCOPES)) in told
    assert "still sends one scope" in told and told.endswith("Nothing started.")
    assert w.cards == [] and w.sessions == []


# ── the card of a marked chat (criterion 4) ────────────────────────────────


async def test_a_marked_chat_card_names_the_pypi_install(monkeypatch: pytest.MonkeyPatch) -> None:
    """In a marked chat, the card of a ``build_tool`` call says that the
    call installs from PyPI (pypi.org and files.pythonhosted.org). A tool
    with no reach keeps the old text. The hold itself does not change: a no
    still refuses the call.

    Mutation: drop the ``__egress_reach__`` pass of the gate -> red."""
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
    build_tool.__egress_reach__ = ute.PYPI_REACH  # type: ignore[attr-defined]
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
    assert detail.startswith(ute.PYPI_REACH)
    assert "pypi.org and files.pythonhosted.org" in detail
    assert "PyPI" not in plain and "A mail could ask for this call." in plain
    assert "pypi.org and files.pythonhosted.org" in ute.CARD_PYPI
    assert getattr(ute.run_tool, "__egress_reach__", None) == ute.PYPI_REACH


# ── no route to another agent (criterion 5) ────────────────────────────────


def test_each_answer_that_ends_a_build_sends_the_member_nowhere() -> None:
    """The answers that end a build say not to send the member to another
    agent, as the no-match sentences of ``tool_gap_path`` do. Mutation: drop
    the sentence from FAILED -> red."""
    from acb_skills import user_tool_build as ute

    for text in (ute.FAILED, ute.NOT_STARTED, ute.DECLINED):
        assert text.endswith(ute.NO_OTHER_AGENT), text
    assert "another agent" in ute.NO_OTHER_AGENT
