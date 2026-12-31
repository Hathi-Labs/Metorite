"""STU-CE-3b-1: the Studio form of ``build_tool`` (Metorite task 4958).

Spec: ``project-docs/specs/ai_studio_rows/CE-3.md``, the section "CE-3b-1
decisions (audit of 2026-12-04)". Code: ``acb_skills/user_tool_build.py``
(``build_tool`` and the ``_studio_*`` helpers). The R8 half, with the real
store merge, is ``tests/unit/test_user_tool_build_studio_r8.py``.

What this proves, on the fake broker and the fake model of
``test_user_tool_build.py``:

* A Studio build shows its own card first, then starts the engine, then
  runs no first run, then merges the checked copy of the round that passed
  into the draft of the package (decisions a and b).
* A failed smoke run, a refused package check (decision c), a lost refusal
  count and a stale ``based_on`` write nothing.
* Before the card: the four switches of ``build_tool_open`` (decision d),
  exactly one of ``gap_id`` and ``package_id``, the member of the binding,
  the package of the member in the bound org, and the code right (R5, J7).
* Each answer of the store merge maps to one fixed model text.
"""
from __future__ import annotations

import ast
import asyncio
import inspect
import json
import textwrap
from pathlib import Path
from types import SimpleNamespace
from typing import Any, ClassVar

import pytest
from acb_skills import user_tool_build as _UTE

from tests.unit.test_user_tool_build import (
    BRIEF,
    ENGINE_MEMBER,
    ENGINE_ORG,
    GAP,
    _acquired,
    chat,  # noqa: F401  (a fixture)
    engine,  # noqa: F401  (a fixture)
    package_files,
    passing,
    write_package,
)

#: The package of the member, in the bound org.
PKG = "00000000-0000-4000-8000-00000000ce3b"
#: A package of another member of the bound org, and one of another org.
OTHER_PKG = "00000000-0000-4000-8000-00000000ce3c"
OTHER_ORG = "bbbbbbbb-0000-4000-8000-0000000004b1"
OTHER_MEMBER = "other@example.com"
MODULE = "count"
APP = {"screens/App.tsx": "export default function App() { return null }\n"}
SHA0 = "0" * 64
SHA1 = "1" * 64


def _files() -> dict[str, str]:
    return {k: v.decode("utf-8") for k, v in package_files().items()}


@pytest.fixture
def studio(chat: Any, monkeypatch: pytest.MonkeyPatch) -> Any:  # noqa: F811
    """``chat`` with the store reads of a Studio build as fakes.

    ``w.drafts`` maps ``(org, owner, package)`` to ``(files, sha256)``.
    ``w.held`` is the answer of ``members_holding_studio``, and ``w.code``
    the answer of the code-right gate for a member who holds Studio. The
    fake merge refuses a stale ``based_on`` as the store does, and
    ``w.merge_error`` makes it raise. ``w.events`` holds the order of the
    card, the acquire and the merge."""
    from acb_skills import ask_tools
    from gateway.studio import access, packages_store

    w = chat
    w.drafts = {(ENGINE_ORG, ENGINE_MEMBER, PKG): (dict(APP), SHA0),
                (ENGINE_ORG, OTHER_MEMBER, OTHER_PKG): (dict(APP), SHA0),
                (OTHER_ORG, ENGINE_MEMBER, OTHER_PKG): (dict(APP), SHA0)}
    w.held, w.code = True, None
    w.held_calls, w.draft_reads, w.merges = [], [], []
    w.merge_error = None
    w.merge_none = False
    #: The live files of a package whose live version is a stored tool.
    w.live_tool, w.live_reads = {}, []

    async def members_holding_studio(members: Any, org: str) -> dict[str, bool]:
        w.held_calls.append((list(members), org))
        return {str(m): bool(w.held) for m in members}

    async def get_draft_files(db: Any, member: str, package_id: str, *,
                              studio_held: Any) -> Any:
        w.draft_reads.append((db.org, member, package_id, studio_held))
        found = w.drafts.get((db.org, member, package_id))
        if found is None:
            return None
        refusal = w.code if studio_held is True else "code_off"
        return packages_store.DraftFiles(files=dict(found[0]), sha256=found[1], refusal=refusal)

    async def runnable_tool_files(db: Any, member: str, package_id: str) -> Any:
        w.live_reads.append((db.org, member, package_id))
        files = w.live_tool.get((db.org, member, package_id))
        return SimpleNamespace(files=files)

    async def merge_module_files(db: Any, member: str, package_id: str, module: str,
                                 files: Any, *, based_on: Any, studio_held: Any) -> Any:
        w.events.append(("merge", package_id))
        w.merges.append({"org": db.org, "member": member, "package": package_id,
                         "module": module, "files": dict(files), "based_on": based_on,
                         "held": studio_held})
        if w.merge_error is not None:
            raise w.merge_error
        found = w.drafts.get((db.org, member, package_id))
        if found is None or w.merge_none:
            return None
        if based_on != found[1]:
            raise packages_store.DraftChanged(packages_store.DRAFT_CHANGED_TEXT)
        merged = {**found[0], **{f"modules/{module}/{k}": v for k, v in files.items()}}
        w.drafts[(db.org, member, package_id)] = (merged, SHA1)
        return packages_store.DraftFiles(files=merged, sha256=SHA1, refusal=None)

    real_card = ask_tools.request_confirmation

    async def card(*a: Any, **kw: Any) -> Any:
        w.events.append(("card",))
        return await real_card(*a, **kw)

    real_acquire = w.broker.acquire_tool

    async def acquire() -> Any:
        w.events.append(("acquire",))
        return await real_acquire()

    monkeypatch.setattr(access, "members_holding_studio", members_holding_studio)
    monkeypatch.setattr(packages_store, "get_draft_files", get_draft_files)
    monkeypatch.setattr(packages_store, "merge_module_files", merge_module_files)
    monkeypatch.setattr(packages_store, "runnable_tool_files", runnable_tool_files)
    monkeypatch.setattr(ask_tools, "request_confirmation", card)
    monkeypatch.setattr(w.broker, "acquire_tool", acquire)
    return w


async def _studio_call(w: Any, **over: Any) -> str:
    kw: dict[str, Any] = {"read_scopes": ["crm:read"], "brief": BRIEF, "package_id": PKG,
                          "based_on": SHA0, "module": MODULE}
    kw.update(over)
    return await w.ute.build_tool(**kw)


def _nothing_started(w: Any) -> None:
    assert _acquired(w) == 0 and w.sessions == [] and w.merges == []


# ── decisions a and b: the card, the build, the merge ──────────────────────


async def test_a_studio_build_shows_the_card_then_builds_and_merges(studio: Any) -> None:
    """Decisions a and b. The card comes first, with the Studio title, the
    package, the module, the scopes and the PyPI line, each value fenced.
    Then the engine starts with ``app_id``, one smoke round passes, and no
    first run follows. After the build ends, the merge gets the five files
    of the checked copy and ``based_on`` of the call. No gap row is read
    and no tool is persisted.

    Mutations: start before the card, run the first run, or merge before
    the build ends -> red."""
    from acb_common.tool_refusals import data

    w = studio
    ute = w.ute
    told = await _studio_call(w)
    assert told == ute.STUDIO_SAVED.format(module=MODULE, rounds=1, package=PKG,
                                           based_on=SHA1), told
    [card] = w.cards
    assert card["title"] == ute.STUDIO_CARD_TITLE
    assert data(PKG) in card["context"] and data(MODULE) in card["context"]
    assert data("crm:read") in card["context"] and ute.CARD_PYPI in card["context"]
    assert ute.CARD_MARKED not in card["context"]
    assert card["fenced"] is True and card["responder"] == ENGINE_MEMBER
    assert card["non_interactive_default"] == "deny"
    for part in ("title", "detail", "context"):
        assert "BRIEF-WORDS" not in card[part]
    kinds = [e[0] for e in w.events]
    assert kinds.index("card") < kinds.index("acquire") < kinds.index("merge")
    # The merge comes after the engine released the tool (the build ended).
    assert w.broker.calls[-1] == ("release",)
    assert [m["phase"] for m in w.engine.stores.mints] == ["smoke"], "no first run"
    rows = w.engine.stores.rows
    assert {r["phase"] for r in rows} == {"smoke", "build"}
    assert all(r["app_id"] == PKG and r["gap_id"] is None for r in rows)
    [merge] = w.merges
    assert merge == {"org": ENGINE_ORG, "member": ENGINE_MEMBER, "package": PKG,
                     "module": MODULE, "files": _files(), "based_on": SHA0, "held": True}
    assert set(merge["files"]) == set(ute.PACKAGE_FILES)
    assert w.reads == 0 and w.persisted == [] and w.moves == []
    assert [s[0] for s in w.sessions] == [ute._studio_need(MODULE)]
    assert w.locks, "the host package check ran (decision c)"


async def test_an_empty_draft_sends_based_on_none(studio: Any) -> None:
    """``studio_files`` answers ``"empty"`` for a draft with no files. The
    build reads it as None, the check before the card matches the stored
    None, and the merge gets None. A marked session shows the marked line."""
    w = studio
    w.drafts[(ENGINE_ORG, ENGINE_MEMBER, PKG)] = ({}, None)
    w.marked = True
    told = await _studio_call(w, based_on="empty")
    assert told.startswith(f"The module {MODULE} passed"), told
    assert w.merges[0]["based_on"] is None
    assert w.ute.CARD_MARKED in w.cards[0]["context"]


async def test_a_declined_card_starts_nothing(studio: Any) -> None:
    w = studio
    w.answers = [False]
    told = await _studio_call(w)
    assert told.startswith("The member did not approve the build of the module"), told
    _nothing_started(w)


# ── a failed smoke run, and the gates of the write ─────────────────────────


async def test_a_failed_smoke_run_writes_nothing(studio: Any) -> None:
    """D245.8. A smoke round that fails, or a session that runs no round,
    merges nothing. The answer names the code of the round."""
    from orchestrator import sandbox_broker as sb

    w = studio
    ute = w.ute

    async def failing(build: Any) -> None:
        def run(command: str, env_file: Any) -> Any:
            return sb.ExecResult(1, "boom", 2, False, 0.1) if command == ute.SMOKE_COMMAND \
                else None
        w.broker.on_exec = run
        write_package(build.tool_data / "pkg", package_files())
        await build.run_smoke()

    w.script = failing
    told = await _studio_call(w)
    assert told.startswith(f"The build of the module {MODULE} failed after 1 smoke round"), told
    assert ute.EXIT_CODE in told and w.merges == []
    # Task 5563: the plain reason of the code, and no output of the sandbox.
    assert told == ute.STUDIO_FAILED.format(module=MODULE, rounds=1, why=ute.EXIT_CODE,
                                            reason=ute.plain_reason(ute.EXIT_CODE)), told
    assert "boom" not in told

    async def silent(build: Any) -> None:
        write_package(build.tool_data / "pkg", package_files())

    w.script = silent
    w.answers = [True]
    told = await _studio_call(w)
    assert ute.NO_PASS in told and w.merges == []
    assert ute.plain_reason(ute.NO_PASS) in told


@pytest.mark.parametrize("gate", ["pkgcheck", "marked", "mark_error", "member"])
async def test_each_gate_of_the_write_writes_nothing(
        studio: Any, gate: str, monkeypatch: pytest.MonkeyPatch) -> None:
    """Decisions b and c. The host package check, the mark of a lost
    refusal count, a mark that cannot be read, and a build of another
    member each stop the write after a good smoke run."""
    from acb_skills import user_tool_pkgcheck

    w = studio
    ute = w.ute
    if gate == "pkgcheck":
        w.verdict = user_tool_pkgcheck.Verdict(False, "licence")
    elif gate == "marked":
        w.marked_run = True
    elif gate == "mark_error":
        w.mark_error = True
    else:
        real = ute._studio_write_refusal

        async def other(build: Any, member: str) -> Any:
            return await real(build, OTHER_MEMBER)

        monkeypatch.setattr(ute, "_studio_write_refusal", other)
    told = await _studio_call(w)
    want = {"pkgcheck": "pkgcheck_licence", "marked": ute.DOOR_MARKED,
            "mark_error": ute.DOOR_COUNTS_UNREADABLE, "member": ute.MEMBER_MISMATCH}[gate]
    assert told.startswith(f"The build of the module {MODULE} failed"), told
    assert f"({want})" in told and w.merges == []


# ── a stale based_on, and a race ───────────────────────────────────────────


async def test_a_stale_based_on_is_refused_before_the_card(studio: Any) -> None:
    w = studio
    ute = w.ute
    assert await _studio_call(w, based_on=SHA1) == ute.STUDIO_STALE
    assert await _studio_call(w, based_on="empty") == ute.STUDIO_STALE
    assert w.cards == []
    _nothing_started(w)


async def test_a_draft_that_changes_while_the_card_waits_starts_nothing(studio: Any) -> None:
    w = studio
    key = (ENGINE_ORG, ENGINE_MEMBER, PKG)
    w.on_card = lambda: w.drafts.__setitem__(key, (dict(APP), SHA1))
    assert await _studio_call(w) == w.ute.STUDIO_STALE
    assert len(w.cards) == 1
    _nothing_started(w)


async def test_a_draft_that_changes_during_the_build_writes_nothing(studio: Any) -> None:
    """The race. The draft moves while the session runs, so the merge
    under ``based_on`` raises ``DraftChanged``, and the tool answers the
    fixed text. The draft keeps the other write."""
    w = studio
    key = (ENGINE_ORG, ENGINE_MEMBER, PKG)

    async def racing(build: Any) -> None:
        passing(w.broker)
        write_package(build.tool_data / "pkg", package_files())
        await build.run_smoke()
        w.drafts[key] = ({"screens/Other.tsx": "x"}, SHA1)

    w.script = racing
    told = await _studio_call(w)
    assert told == w.ute.STUDIO_DRAFT_CHANGED
    assert len(w.merges) == 1 and w.drafts[key] == ({"screens/Other.tsx": "x"}, SHA1)


# ── R5: the package of the member, in the bound org ────────────────────────


@pytest.mark.parametrize("case", ["other_member", "other_org", "missing"])
async def test_a_package_that_is_not_the_members_is_refused_before_the_card(
        studio: Any, case: str) -> None:
    """R5. The org and the member come from the run binding, never from an
    argument. A package of another member, a package of another org and an
    unknown id all read as None, so no card shows and nothing starts."""
    w = studio
    pid = PKG if case == "missing" else OTHER_PKG
    if case == "missing":
        del w.drafts[(ENGINE_ORG, ENGINE_MEMBER, PKG)]
    if case == "other_org":
        del w.drafts[(ENGINE_ORG, OTHER_MEMBER, OTHER_PKG)]
    told = await _studio_call(w, package_id=pid)
    assert told == w.ute.STUDIO_NOT_YOURS
    assert w.cards == []
    _nothing_started(w)
    assert {(r[0], r[1]) for r in w.draft_reads} == {(ENGINE_ORG, ENGINE_MEMBER)}
    assert w.held_calls == [([ENGINE_MEMBER], ENGINE_ORG)]


def test_no_argument_names_an_org_or_a_member() -> None:
    from acb_skills import user_tool_build as ute

    params = set(inspect.signature(ute.build_tool).parameters)
    # Task 5530: pypi only sends a build to the card. It names no org.
    # SBX-5c2b: write_scopes are door scope names, which the card shows. They
    # name no org and no member, and a Studio build refuses them.
    assert params == {"gap_id", "read_scopes", "brief", "inputs", "package_id", "based_on",
                      "module", "pypi", "write_scopes"}


async def test_another_member_in_the_binding_is_refused_before_the_card(
        studio: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    w = studio
    monkeypatch.setattr(w.ute, "_binding_member", lambda: OTHER_MEMBER)
    told = await _studio_call(w)
    # Task 6028: a member mismatch comes back each time, so no retry.
    assert told == w.ute.STUDIO_NOT_STARTED_FINAL.format(
        module=MODULE, why=w.ute.MEMBER_MISMATCH)
    assert "Do not call build_tool again" in told
    assert w.cards == [] and w.draft_reads == []
    _nothing_started(w)


@pytest.mark.parametrize(("name", "retry"), [
    ("SandboxBusy", True), ("SandboxUnavailable", True),
    ("SandboxRefused", False), ("ValueError", False),
])
async def test_t6028_a_studio_start_retries_only_a_busy_or_unsettled_box(
        studio: Any, monkeypatch: pytest.MonkeyPatch, name: str, retry: bool) -> None:
    """Task 6028 (review P2). A busy box and a container that did not
    settle answer "try once more". A refusal and a bad value come back each
    time, so they answer "do not call build_tool again". Mutation: answer
    the retry text for each class -> red."""
    from orchestrator import sandbox_broker as sb

    w = studio
    error = ValueError if name == "ValueError" else getattr(sb, name)

    async def refuse() -> Any:
        raise error("no start")

    monkeypatch.setattr(w.broker, "acquire_tool", refuse)
    told = await _studio_call(w)
    want = w.ute.STUDIO_NOT_STARTED if retry else w.ute.STUDIO_NOT_STARTED_FINAL
    assert told == want.format(module=MODULE, why=name), told
    assert ("Try build_tool once more" in told) is retry
    assert ("Do not call build_tool again" in told) is not retry


# ── J7: the code right ─────────────────────────────────────────────────────


@pytest.mark.parametrize("case", ["code_off", "code_paused", "no_studio"])
async def test_no_code_right_is_refused_before_the_card(studio: Any, case: str) -> None:
    """Decision d, the fifth check. The gate of the store answers through
    ``get_draft_files``, with ``studio_held`` asked first."""
    from acb_common.studio_limits import ERROR_CODES

    w = studio
    if case == "no_studio":
        w.held = False
    else:
        w.code = case
    told = await _studio_call(w)
    code = "code_off" if case == "no_studio" else case
    assert told == w.ute.STUDIO_CODE.format(why=ERROR_CODES[code])
    assert w.cards == []
    _nothing_started(w)


# ── the arguments ──────────────────────────────────────────────────────────


@pytest.mark.parametrize("case", ["both", "neither", "gap_with_module", "bad_pkg",
                                  "bad_module", "slash_module", "bad_based_on", "no_scopes",
                                  "no_brief"])
async def test_a_bad_studio_call_is_refused_before_any_read(studio: Any, case: str) -> None:
    """Exactly one of ``gap_id`` and ``package_id``. A bad package id, a bad
    module name and a bad ``based_on`` refuse with no read and no card."""
    w = studio
    over: dict[str, Any] = {
        "both": {"gap_id": GAP},
        "neither": {"package_id": None, "based_on": None, "module": None},
        "gap_with_module": {"gap_id": GAP, "package_id": None, "based_on": None},
        "bad_pkg": {"package_id": "not-a-uuid"},
        "bad_module": {"module": "Count"},
        "slash_module": {"module": "a/b"},
        "bad_based_on": {"based_on": "abc"},
        # Task 6028: [] is a module that reads no data. A value that is not
        # a list still refuses.
        "no_scopes": {"read_scopes": "crm:read"},
        "no_brief": {"brief": " "},
    }[case]
    told = await _studio_call(w, **over)
    assert told.startswith("build_tool refused:"), told
    if case in ("both", "neither", "gap_with_module"):
        assert "exactly one of gap_id and package_id" in told
    assert w.cards == [] and w.draft_reads == [] and w.reads == 0
    _nothing_started(w)


async def test_a_tool_build_still_works_with_the_new_arguments(studio: Any) -> None:
    """The tool form is unchanged: a gap id and no Studio argument."""
    told = await studio.ute.build_tool(GAP, ["crm:read"], BRIEF, {"n": 3})
    assert told.startswith("The tool of the gap"), told
    assert studio.merges == [] and studio.draft_reads == []


def test_the_schema_holds_the_studio_arguments() -> None:
    """The risk of the slice: the new arguments change the schema of
    ``build_tool`` in each chat turn. Each is optional, and none is a
    member or an org."""
    from acb_skills import user_tool_build as ute
    from agent_framework import FunctionTool

    schema = FunctionTool(func=ute.build_tool, name="build_tool").parameters()
    props = schema["properties"]
    for name in ("gap_id", "package_id", "based_on", "module", "inputs"):
        assert name in props, name
    assert not set(schema.get("required", [])) & {"gap_id", "package_id", "based_on",
                                                   "module", "inputs"}


# ── the answers of the store merge ─────────────────────────────────────────


@pytest.mark.parametrize("case", ["tool_version", "code_off", "code_paused", "too_large",
                                  "bad_files", "gone", "fault"])
async def test_each_merge_answer_maps_to_one_text(studio: Any, case: str) -> None:
    from acb_common.studio_limits import ERROR_CODES, LIMIT_EXCEEDED
    from gateway.studio import packages_store as store

    w = studio
    ute = w.ute
    w.merge_error = {
        "tool_version": store.ToolPublishRefused(store.TOOL_MODULE_REFUSED_TEXT),
        "code_off": store.CodeRefused("code_off"),
        "code_paused": store.CodeRefused("code_paused"),
        "too_large": store.FilesLimitExceeded(LIMIT_EXCEEDED),
        "bad_files": store.PackageStoreError("bad"),
        "gone": None,
        "fault": RuntimeError("db down"),
    }[case]
    w.merge_none = case == "gone"
    told = await _studio_call(w)
    want = {
        "tool_version": f"{store.TOOL_MODULE_REFUSED_TEXT} {ute.STUDIO_TOOL_PACKAGE_NEXT}",
        "code_off": ute.STUDIO_WRITE_CODE.format(why=ERROR_CODES["code_off"]),
        "code_paused": ute.STUDIO_WRITE_CODE.format(why=ERROR_CODES["code_paused"]),
        "too_large": ute.STUDIO_CAP,
        "bad_files": ute.STUDIO_CAP,
        "gone": ute.STUDIO_GONE,
        "fault": ute.STUDIO_WRITE_FAILED,
    }[case]
    assert told == want and "db down" not in told


# ── decision d: the four switches ──────────────────────────────────────────


@pytest.mark.parametrize("off", ["scope", "disabled", "door", "find", "egress"])
async def test_each_switch_off_means_no_studio_build(
        studio: Any, off: str, monkeypatch: pytest.MonkeyPatch) -> None:
    """Decision d. Each of the four switches of ``build_tool_open`` (the
    scope ``tools:<org>`` through ``tools_enabled``, with
    ``user_tool_disabled_orgs``, the door orgs, ``user_tool_find_enabled``
    and egress) off means the fixed refusal, with no read and no card."""
    w = studio
    s = w.engine.settings
    setting = {"scope": ("maf_coding_scope", ""),
               "disabled": ("user_tool_disabled_orgs", ENGINE_ORG),
               "door": ("sandbox_door_orgs", ""),
               "find": ("user_tool_find_enabled", False),
               "egress": ("sandbox_egress_enabled", False)}[off]
    monkeypatch.setattr(s, *setting)
    told = await _studio_call(w)
    assert told == w.ute.REFUSED_OFF
    assert w.cards == [] and w.draft_reads == [] and w.held_calls == []
    assert not w.broker.calls


def test_the_studio_texts_hold_no_semicolon() -> None:
    from acb_skills import user_tool_build as ute

    texts = [v for k, v in vars(ute).items() if k.startswith("STUDIO_") and isinstance(v, str)]
    assert texts and all(";" not in t for t in texts)


async def test_a_stored_tool_package_is_refused_before_the_card(studio: Any) -> None:
    """Review of CE-3b-1. A package whose live version is a stored tool
    refuses before the card, with the text of the store. No card shows and
    nothing starts. The merge keeps its own refusal as the backstop."""
    from gateway.studio import packages_store as store

    w = studio
    w.live_tool[(ENGINE_ORG, ENGINE_MEMBER, PKG)] = _files()
    told = await _studio_call(w)
    from acb_skills import user_tool_build as ute

    assert told == f"{store.TOOL_MODULE_REFUSED_TEXT} {ute.STUDIO_TOOL_PACKAGE_NEXT}"
    assert w.cards == [] and w.live_reads == [(ENGINE_ORG, ENGINE_MEMBER, PKG)]
    _nothing_started(w)


async def test_a_screen_version_is_not_a_stored_tool(studio: Any) -> None:
    """A live version of TS files is no tool version, so the build goes on."""
    w = studio
    w.live_tool[(ENGINE_ORG, ENGINE_MEMBER, PKG)] = dict(APP)
    told = await _studio_call(w)
    assert told.startswith(f"The module {MODULE} passed"), told


def test_the_empty_draft_value_is_the_studio_files_value() -> None:
    from acb_skills import studio_tools
    from acb_skills import user_tool_build as ute

    assert ute.STUDIO_EMPTY_DRAFT == studio_tools.EMPTY_DRAFT


# ── CE-3b-2: the read-only catalog tools of the build session (task 5020) ──
#
# Spec: CE-3.md, the section "CE-3b-2 decisions". The build session of a
# Studio build gets ``studio_describe`` and ``studio_list_actions``. They wrap
# the chat tools of ``studio_tools``, run as the member of the build (R5),
# frame each answer as data, and reach no write path.

#: The real session of the engine. The ``chat`` fixture replaces it with a
#: fake, and the session tests here put it back, to drive the real
#: ``_session_agent`` and ``_session_tools``.
_REAL_BUILD_SESSION = _UTE._build_session
_REPO = Path(__file__).resolve().parents[2]
_STUDIO_TOOLS_PY = _REPO / "packages/acb_skills/acb_skills/studio_tools.py"
_UTE_PY = _REPO / "packages/acb_skills/acb_skills/user_tool_build.py"
#: The rows of the catalog, and the package rows of each member.
_BASE_ROWS = [{"id": "tasks.list", "title": "List tasks", "class": "A", "source": "manifest",
               "connection": None},
              {"id": "tool:create_lead", "title": "Create lead", "class": "C",
               "source": "tool", "connection": None}]
_OWN_ROW = {"id": "object:mine.list", "title": "Mine", "class": "A", "source": "package",
            "connection": None, "app": PKG}
_OTHER_ROW = {"id": "object:theirs.list", "title": "Theirs", "class": "A", "source": "package",
              "connection": None, "app": OTHER_PKG}
_OWNERS = {PKG: ENGINE_MEMBER, OTHER_PKG: OTHER_MEMBER}


class _Gateway:
    """A fake ``httpx.AsyncClient`` of ``studio_tools``: ``GET /studio/actions``
    as the route answers it. The member is the ``X-User-Email`` header, and
    each member sees only the rows of their own packages. Any method but GET
    records a write and fails."""

    calls: ClassVar[list[tuple[str, str, dict[str, str]]]] = []

    def __init__(self, **_kw: Any) -> None:
        pass

    async def __aenter__(self) -> Any:
        return self

    async def __aexit__(self, *a: Any) -> bool:
        return False

    async def get(self, url: str, headers: Any = None) -> Any:
        import httpx

        head = dict(headers or {})
        _Gateway.calls.append(("GET", url, head))
        from urllib.parse import parse_qs, urlsplit

        member = head.get("X-User-Email", "")
        app = parse_qs(urlsplit(url).query).get("app", [None])[0]
        mine = [r for r in (_OWN_ROW, _OTHER_ROW) if _OWNERS[r["app"]] == member
                and (app is None or r["app"] == app)]
        rows = mine if app is not None else [*_BASE_ROWS, *mine]
        return httpx.Response(200, json={"actions": rows}, request=httpx.Request("GET", url))

    async def _write(self, method: str, url: str, *a: Any, **kw: Any) -> Any:
        _Gateway.calls.append((method.upper(), url, dict(kw.get("headers") or {})))
        raise AssertionError(f"a catalog read sent {method} {url}")

    async def request(self, method: str, url: str, **kw: Any) -> Any:
        return await self._write(method, url, **kw)

    async def post(self, url: str, **kw: Any) -> Any:
        return await self._write("POST", url, **kw)

    async def put(self, url: str, **kw: Any) -> Any:
        return await self._write("PUT", url, **kw)

    async def patch(self, url: str, **kw: Any) -> Any:
        return await self._write("PATCH", url, **kw)

    async def delete(self, url: str, **kw: Any) -> Any:
        return await self._write("DELETE", url, **kw)


@pytest.fixture
def gateway(monkeypatch: pytest.MonkeyPatch) -> type[_Gateway]:
    from acb_skills import studio_tools as st

    _Gateway.calls = []
    monkeypatch.setattr(st.httpx, "AsyncClient", _Gateway)
    return _Gateway


class _as_member:
    """Bind the member of the chat tools (``memory_tools._memory_user_id``),
    as the executor does for a web chat turn."""

    def __init__(self, member: str) -> None:
        self.member = member

    def __enter__(self) -> None:
        from acb_skills import memory_tools

        self.token = memory_tools._memory_user_id.set(self.member)

    def __exit__(self, *a: Any) -> None:
        from acb_skills import memory_tools

        memory_tools._memory_user_id.reset(self.token)


def _decode(answer: str, tool: str) -> Any:
    """The JSON inside the frame of one catalog read."""
    from acb_common.tool_refusals import data

    head = _UTE.STUDIO_READ_DATA.format(tool=tool, result="")
    assert answer.startswith(head), answer
    framed = answer[len(head):]
    assert framed.startswith("«") and framed.endswith("»"), framed
    body = framed[1:-1]
    assert data(body) == framed, "the frame is the one frame of _result_text"
    return json.loads(body)


async def _invoke(tools: dict[str, Any], name: str, **arguments: Any) -> str:
    """Call one session tool as the model does: by the arguments of a call."""
    return await tools[name].invoke(arguments=arguments, skip_parsing=True)


async def test_a_studio_build_session_reads_the_catalog_as_the_member(
        studio: Any, gateway: type[_Gateway], monkeypatch: pytest.MonkeyPatch) -> None:
    """CE-3b-2 done-when. A Studio build runs the REAL session on a fake
    model. The model calls ``studio_describe`` and ``studio_list_actions``,
    then writes the package and passes the smoke test. Each read answers in
    the frame of ``_result_text``, as the member of the build. The member's
    own package shows, and another member's package does not, also by
    ``app``. ``gaps``, ``for_skill``, an org and a member from the model are
    dropped. Every gateway call is a GET as the member.

    Mutations: send ``gaps=True`` or ``for_skill=True`` from the wrapper,
    drop the frame, or give a plain build the tools -> red."""
    from orchestrator import code_session

    w = studio
    ute = w.ute
    seen: dict[str, Any] = {}

    class _Model:
        def __init__(self, **kw: Any) -> None:
            self.tools = {t.name: t for t in kw["tools"]}
            self.store = kw["store"]

        def create_session(self) -> None:
            return None

        async def run(self, task: str, session: Any = None) -> None:
            t = self.tools
            seen["names"] = set(t)
            seen["fields"] = await _invoke(t, "studio_describe", part="fields",
                                           org=OTHER_ORG, member=OTHER_MEMBER)
            seen["all"] = await _invoke(t, "studio_list_actions", gaps=True, for_skill=True,
                                        member=OTHER_MEMBER, org=OTHER_ORG)
            seen["own"] = await _invoke(t, "studio_list_actions", app=PKG)
            seen["other"] = await _invoke(t, "studio_list_actions", app=OTHER_PKG)
            seen["query"] = await _invoke(t, "studio_list_actions", query="theirs")
            for name, raw in package_files().items():
                await self.store.write(name, raw.decode("utf-8"))
            passing(w.broker)
            seen["smoke"] = await t["smoke_test"].func()

    monkeypatch.setattr(ute, "_build_session", _REAL_BUILD_SESSION)
    monkeypatch.setattr(code_session, "harness_client", lambda model, **kw: object())
    monkeypatch.setattr(code_session, "coding_harness_agent",
                        lambda client, **kw: _Model(**kw))
    with _as_member(ENGINE_MEMBER):
        told = await _studio_call(w)
    assert told == ute.STUDIO_SAVED.format(module=MODULE, rounds=1, package=PKG,
                                           based_on=SHA1), (told, seen)
    assert seen["smoke"].startswith("smoke_test passed")
    assert {"studio_describe", "studio_list_actions"} <= seen["names"] <= ute.SESSION_TOOLS
    fields = _decode(seen["fields"], "studio_describe")
    assert fields["ok"] is True and fields["part"] == "fields" and fields["fields"]["types"]
    listed = _decode(seen["all"], "studio_list_actions")
    assert [r["id"] for r in listed["actions"]] == ["tasks.list", "object:mine.list"]
    assert "gaps" not in listed, "gaps stays off"
    assert [r["id"] for r in _decode(seen["own"], "studio_list_actions")["actions"]] == [
        "object:mine.list"]
    assert _decode(seen["other"], "studio_list_actions")["actions"] == []
    assert _decode(seen["query"], "studio_list_actions")["actions"] == []
    assert gateway.calls, "non-vacuity: the reads reached the gateway"
    for method, url, head in gateway.calls:
        assert method == "GET" and "/studio/actions" in url, (method, url)
        assert head["X-User-Email"] == ENGINE_MEMBER
        assert "tool-gaps" not in url
        # CE-4c-1: each read of the build session asks for own names only.
        assert "names=own" in url and "modules=" not in url, url


async def test_only_a_studio_build_gets_the_catalog_tools(engine: Any) -> None:  # noqa: F811
    """A plain tool build keeps ``run_command`` and ``smoke_test`` only. A
    build with an ``app_id`` adds the two catalog tools. Neither schema names
    an org, a member, ``gaps`` or ``for_skill``.

    Mutation: add the tools for every build -> red."""
    ute = engine.ute
    async with ute.start_build({"crm:read"}) as build:
        plain = {t.name for t in ute._session_tools(build, asyncio.Event())}
    async with ute.start_build({"crm:read"}, app_id=PKG) as build:
        tools = {t.name: t for t in ute._session_tools(build, asyncio.Event())}
    assert plain == {"run_command", "smoke_test"}
    assert set(tools) == {"run_command", "smoke_test", *ute.SESSION_STUDIO_TOOLS}
    assert ute.SESSION_STUDIO_TOOLS <= ute.SESSION_TOOLS
    assert set(tools["studio_describe"].parameters()["properties"]) == {"part", "need"}
    assert set(tools["studio_list_actions"].parameters()["properties"]) == {
        "query", "offset", "limit", "app"}


@pytest.mark.parametrize("case", ["no_member", "other_member", "build_member",
                                  "build_org", "no_app"])
async def test_a_read_outside_the_binding_refuses_and_reads_nothing(
        studio: Any, gateway: type[_Gateway], case: str) -> None:
    """R5. The member of the chat tools, the member and the org of the build
    and the chat turn must agree. Each other case refuses with a fixed text,
    and the gateway gets no call. The good case reads.

    Mutation: drop any one check of ``_studio_read_refused`` -> red."""
    from dataclasses import replace

    ute = studio.ute
    member = {"no_member": "", "other_member": OTHER_MEMBER}.get(case, ENGINE_MEMBER)
    change = {"build_member": {"member": OTHER_MEMBER}, "build_org": {"org": OTHER_ORG},
              "no_app": {"app_id": None}}.get(case, {})
    async with ute.start_build({"crm:read"}, app_id=PKG) as build:
        good_tools = {t.name: t for t in ute._studio_session_tools(build)}
        with _as_member(ENGINE_MEMBER):
            good = await _invoke(good_tools, "studio_list_actions")
        assert _decode(good, "studio_list_actions")["ok"] is True, "the good case reads"
        assert len(gateway.calls) == 1
        tools = {t.name: t for t in ute._studio_session_tools(replace(build, **change))}
        with _as_member(member):
            told = await _invoke(tools, "studio_list_actions")
            described = await _invoke(tools, "studio_describe", part="pieces", need="tasks")
    assert told == ute.STUDIO_READ_REFUSED.format(tool="studio_list_actions")
    assert described == ute.STUDIO_READ_REFUSED.format(tool="studio_describe")
    assert len(gateway.calls) == 1, "a refused read sends nothing"


async def test_a_read_with_no_chat_turn_refuses(
        engine: Any, gateway: type[_Gateway]) -> None:  # noqa: F811
    """With no pack turn of the web chat (``_chat_turn`` is None), a read
    refuses, also when the member of the chat tools is the member."""
    ute = engine.ute
    async with ute.start_build({"crm:read"}, app_id=PKG) as build:
        tools = {t.name: t for t in ute._session_tools(build, asyncio.Event())}
        with _as_member(ENGINE_MEMBER):
            told = await _invoke(tools, "studio_describe")
    assert told == ute.STUDIO_READ_REFUSED.format(tool="studio_describe")
    assert gateway.calls == []


async def test_a_fault_of_the_read_answers_a_fixed_text(
        studio: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    """A fault of the chat tool gives one fixed text, never the error text."""
    from acb_skills import studio_tools as st

    async def broken(**kw: Any) -> Any:
        raise RuntimeError("SECRET-DETAIL")

    monkeypatch.setattr(st, "studio_list_actions", broken)
    ute = studio.ute
    async with ute.start_build({"crm:read"}, app_id=PKG) as build:
        tools = {t.name: t for t in ute._session_tools(build, asyncio.Event())}
        with _as_member(ENGINE_MEMBER):
            told = await _invoke(tools, "studio_list_actions")
    assert told == ute.STUDIO_READ_FAILED.format(tool="studio_list_actions")


async def test_each_describe_part_fits_the_frame_uncut(gateway: type[_Gateway]) -> None:
    """``STUDIO_READ_MAX`` holds each part of ``studio_describe`` whole, so
    the frame never cuts a part into broken JSON."""
    from acb_skills import studio_tools as st

    with _as_member(ENGINE_MEMBER):
        for part in st.DESCRIBE_PARTS:
            out = await st.studio_describe(part=part, need="tasks list")
            assert out["ok"] is True, (part, out)
            # The text exactly as ``_result_text`` frames it, with its own
            # separators: the cap must not cut it.
            framed = _UTE._result_text(out, _UTE.STUDIO_READ_MAX)
            assert framed == _UTE._result_text(out, 10**9), (part, len(framed))
            assert json.loads(framed[1:-1]) == out, part


async def test_the_reads_of_one_build_stop_at_the_cap(
        studio: Any, gateway: type[_Gateway]) -> None:
    """Review of CE-3b-2. The 12 reads of one build count across both tools.
    The 13th read refuses with a fixed text and sends nothing. A second build
    has its own count. Mutation: keep the count in a module global, or drop
    the cap -> red."""
    ute = studio.ute
    async with ute.start_build({"crm:read"}, app_id=PKG) as build:
        tools = {t.name: t for t in ute._studio_session_tools(build)}
        with _as_member(ENGINE_MEMBER):
            for i in range(ute.STUDIO_READS_MAX):
                name = "studio_describe" if i % 2 else "studio_list_actions"
                answer = await _invoke(tools, name, part="fields")
                assert _decode(answer, name)["ok"] is True, (i, answer)
            sent = len(gateway.calls)
            late = await _invoke(tools, "studio_list_actions")
            late_d = await _invoke(tools, "studio_describe", part="fields")
    assert late == ute.STUDIO_READS_USED.format(tool="studio_list_actions",
                                                cap=ute.STUDIO_READS_MAX)
    assert late_d == ute.STUDIO_READS_USED.format(tool="studio_describe",
                                                  cap=ute.STUDIO_READS_MAX)
    assert len(gateway.calls) == sent, "a read past the cap sends nothing"
    assert build.studio_reads == ute.STUDIO_READS_MAX
    async with ute.start_build({"crm:read"}, app_id=PKG) as second:
        tools = {t.name: t for t in ute._studio_session_tools(second)}
        with _as_member(ENGINE_MEMBER):
            fresh = await _invoke(tools, "studio_list_actions")
    assert _decode(fresh, "studio_list_actions")["ok"] is True
    assert second.studio_reads == 1 and len(gateway.calls) == sent + 1


def test_the_catalog_texts_hold_no_semicolon() -> None:
    for text in (_UTE.STUDIO_READ_REFUSED, _UTE.STUDIO_READ_FAILED, _UTE.STUDIO_READ_DATA,
                 _UTE.STUDIO_READS_USED):
        assert ";" not in text


# ── the read-only fence (R7) ───────────────────────────────────────────────
#
# Two scans. (1) Each wrapper body calls ``_studio_read`` and its own read of
# ``studio_tools``, and nothing else. ``studio_list_actions`` sends the
# constant ``gaps=False`` and ``for_skill=False``, and no ``**kwargs``. (2)
# From the two chat tools, each function of ``studio_tools`` that they reach,
# by a call or by a name, reaches no write helper and no write call. The scan
# skips the branch ``if gaps is True:`` only, because scan (1) holds
# ``gaps=False``. The non-vacuity twins run the same scans on the real code
# without that skip, and on two small sources with a write, and must fail.

#: The helpers of ``studio_tools`` that can send a write, or that write.
_WRITE_HELPERS = frozenset({"_send", "_get", "_post", "_patch", "_tool_gaps", "_record_plan",
                            "_withdraw_plan", "_must_ask", "_chat_must_ask", "_why_ask",
                            "_ask_first", "_first_card"})
#: The functions that write, or that open a write, by any name.
_WRITE_NAMES = frozenset({"merge_module_files", "save_draft_files", "mark_untrusted_answer",
                          "request_confirmation", "tenant_session", "get_db",
                          "set_tool_binding"})
#: The last part of a method call that writes, or that sends a write. A bare
#: name such as the local ``add`` of ``_describe_pieces`` is not a method.
_WRITE_CALLS = frozenset({"post", "put", "patch", "delete", "request", "execute", "commit",
                          "flush", "add", *_WRITE_NAMES})


def _dotted(node: ast.AST) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return f"{_dotted(node.value)}.{node.attr}"
    if isinstance(node, ast.Call):
        return f"{_dotted(node.func)}()"
    return "?"


def _gaps_branch(node: ast.AST) -> bool:
    """True for the ``if gaps is True:`` of ``studio_list_actions``."""
    t = getattr(node, "test", None)
    return (isinstance(node, ast.If) and isinstance(t, ast.Compare)
            and isinstance(t.left, ast.Name) and t.left.id == "gaps"
            and isinstance(t.ops[0], ast.Is) and isinstance(t.comparators[0], ast.Constant)
            and t.comparators[0].value is True)


def _walk(node: ast.AST, prune: bool) -> Any:
    """Each node under *node*. With *prune*, the gaps branch is skipped."""
    for child in ast.iter_child_nodes(node):
        if prune and _gaps_branch(child):
            continue
        yield child
        yield from _walk(child, prune)


def _reach(source: str, roots: tuple[str, ...], *, prune: bool) -> tuple[set[str], set[str]]:
    """The top-level functions of *source* that *roots* reach, and each call
    in them, as dotted names."""
    tree = ast.parse(source)
    funcs = {n.name: n for n in tree.body
             if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
    todo, reached, calls = list(roots), set(), set()
    while todo:
        name = todo.pop()
        if name in reached or name not in funcs:
            continue
        reached.add(name)
        for node in _walk(funcs[name], prune):
            if isinstance(node, ast.Call):
                calls.add(_dotted(node.func))
            if isinstance(node, ast.Name) and node.id in funcs:
                todo.append(node.id)
    return reached, calls


def _write_findings(reached: set[str], calls: set[str]) -> set[str]:
    found = {f"helper {n}" for n in reached & _WRITE_HELPERS}
    found |= {f"call {c}" for c in calls
              if c.rsplit(".", 1)[-1] in _WRITE_CALLS and ("." in c or c in _WRITE_NAMES)}
    found |= {f"client {c}" for c in calls
              if c.startswith("client.") and c != "client.get"}
    return found


def _wrapper_findings(source: str) -> set[str]:
    """The faults of the two wrapper bodies in ``_studio_session_tools``."""
    tree = ast.parse(source)
    [outer] = [n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)
               and n.name == "_studio_session_tools"]
    inner = {n.name: n for n in outer.body if isinstance(n, ast.AsyncFunctionDef)}
    found: set[str] = set()
    if set(inner) != {"studio_describe", "studio_list_actions"}:
        found.add(f"wrappers {sorted(inner)}")
    for name, fn in inner.items():
        calls = [n for n in ast.walk(fn) if isinstance(n, ast.Call)]
        names = {_dotted(c.func) for c in calls}
        if names != {"_studio_read", f"st.{name}"}:
            found.add(f"{name} calls {sorted(names)}")
        for call in calls:
            if _dotted(call.func) != f"st.{name}":
                continue
            kw = {k.arg: k.value for k in call.keywords}
            if None in kw or call.args:
                found.add(f"{name} passes ** or a positional argument")
            if name == "studio_list_actions":
                for key in ("gaps", "for_skill"):
                    value = kw.get(key)
                    if not (isinstance(value, ast.Constant) and value.value is False):
                        found.add(f"{name} does not send {key}=False")
                # CE-4c-1: the build session reads own names only.
                own = kw.get("own_names")
                if not (isinstance(own, ast.Constant) and own.value is True):
                    found.add(f"{name} does not send own_names=True")
    return found


def test_the_wrappers_call_only_their_read() -> None:
    """Scan (1). Mutation: send ``gaps=True``, drop ``for_skill=False``, or
    call another ``studio_tools`` function in a wrapper -> red."""
    assert _wrapper_findings(_UTE_PY.read_text(encoding="utf-8")) == set()


def test_the_two_chat_reads_reach_no_write() -> None:
    """Scan (2). Mutation: let ``studio_describe`` or ``_read_catalog`` call
    ``_send``, ``client.post`` or ``tenant_session`` -> red."""
    reached, calls = _reach(_STUDIO_TOOLS_PY.read_text(encoding="utf-8"),
                            ("studio_describe", "studio_list_actions"), prune=True)
    assert {"studio_describe", "studio_list_actions", "_read_catalog",
            "_describe_pieces"} <= reached, "non-vacuity: the scan walks the reads"
    assert "client.get" in calls, "non-vacuity: the scan sees the GET"
    assert _write_findings(reached, calls) == set()


def test_the_read_only_scans_can_fail() -> None:
    """The non-vacuity twins. The same scans flag: the real
    ``studio_list_actions`` with its gaps branch, a source whose read calls
    ``client.post``, and a wrapper that sends ``gaps=True``."""
    real = _STUDIO_TOOLS_PY.read_text(encoding="utf-8")
    reached, calls = _reach(real, ("studio_list_actions",), prune=False)
    assert {"helper _tool_gaps", "helper _send"} <= _write_findings(reached, calls)
    bad = textwrap.dedent("""
        async def studio_describe(part=""):
            return await _read()

        async def _read():
            async with httpx.AsyncClient() as client:
                return await client.post("/x")
        """)
    reached, calls = _reach(bad, ("studio_describe",), prune=True)
    assert _write_findings(reached, calls) == {"call client.post", "client client.post"}
    wrapper = _UTE_PY.read_text(encoding="utf-8").replace(
        "for_skill=False, gaps=False", "for_skill=False, gaps=True")
    assert wrapper != _UTE_PY.read_text(encoding="utf-8")
    assert _wrapper_findings(wrapper) == {"studio_list_actions does not send gaps=False"}


# ── CE-4c-1: the injection guard (task 5141) ───────────────────────────────


def test_the_build_session_asks_for_own_names() -> None:
    """CE-4c-1 done-when. The build session's call of ``studio_list_actions``
    sends the constant ``own_names=True``. Mutation: send False, or drop it
    -> red. The twin below shows that the scan can fail."""
    source = _UTE_PY.read_text(encoding="utf-8")
    assert "own_names=True" in source, "non-vacuity: the scan reads the call"
    assert _wrapper_findings(source) == set()
    for bad in (source.replace("own_names=True", "own_names=False"),
                source.replace(", own_names=True", "")):
        assert bad != source
        assert _wrapper_findings(bad) == {
            "studio_list_actions does not send own_names=True"}


def _module_query_texts(source: str) -> list[str]:
    """Each text constant of *source* that names ``modules=``, with no
    docstring. An f-string part counts too."""
    tree = ast.parse(source)
    docs = {id(n.body[0].value) for n in ast.walk(tree)
            if isinstance(n, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
            and n.body and isinstance(n.body[0], ast.Expr)
            and isinstance(n.body[0].value, ast.Constant)}
    return [n.value for n in ast.walk(tree)
            if isinstance(n, ast.Constant) and isinstance(n.value, str)
            and id(n) not in docs and "modules=" in n.value.lower()]


def test_no_call_in_studio_tools_sends_modules_true() -> None:
    """CE-4c-1 rule 4. No text of ``studio_tools`` builds ``modules=``, so no
    chat read asks for the module rows. Mutation: let ``_read_catalog`` add
    ``&modules=true`` -> red (the twin)."""
    source = _STUDIO_TOOLS_PY.read_text(encoding="utf-8")
    assert _module_query_texts(source) == []
    bad = source.replace('params.append("names=own")', 'params.append("modules=true")')
    assert bad != source, "non-vacuity: the twin edits the real query"
    assert _module_query_texts(bad) == ["modules=true"]


@pytest.mark.parametrize(("own", "app", "query"), [
    (False, "", ""),
    (True, "", "?names=own"),
    (False, PKG, f"?app={PKG}"),
    (True, PKG, f"?app={PKG}&names=own"),
])
async def test_read_catalog_sends_names_own_only_when_asked(
        gateway: type[_Gateway], own: bool, app: str, query: str) -> None:
    """CE-4c-1 rule 3. ``_read_catalog`` sends ``names=own`` only with
    ``own_names`` true, and never ``modules=``. The default query does not
    change. ``studio_list_actions`` passes the switch through."""
    from acb_skills import studio_tools as st

    with _as_member(ENGINE_MEMBER):
        await st._read_catalog(app=app, own_names=own)
    [(method, url, _head)] = gateway.calls
    assert method == "GET" and url.endswith(f"/studio/actions{query}"), url
    gateway.calls = []
    with _as_member(ENGINE_MEMBER):
        listed = await st.studio_list_actions(app=app, own_names=own)
    assert listed["ok"] is True, listed
    [(_m, url, _h)] = gateway.calls
    assert url.endswith(f"/studio/actions{query}") and "modules=" not in url, url
