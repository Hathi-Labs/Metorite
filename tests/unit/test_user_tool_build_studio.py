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

import inspect
from types import SimpleNamespace
from typing import Any

import pytest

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

    async def silent(build: Any) -> None:
        write_package(build.tool_data / "pkg", package_files())

    w.script = silent
    w.answers = [True]
    told = await _studio_call(w)
    assert ute.NO_PASS in told and w.merges == []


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
    assert params == {"gap_id", "read_scopes", "brief", "inputs", "package_id", "based_on",
                      "module"}


async def test_another_member_in_the_binding_is_refused_before_the_card(
        studio: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    w = studio
    monkeypatch.setattr(w.ute, "_binding_member", lambda: OTHER_MEMBER)
    told = await _studio_call(w)
    assert told == w.ute.STUDIO_NOT_STARTED.format(module=MODULE, why=w.ute.MEMBER_MISMATCH)
    assert w.cards == [] and w.draft_reads == []
    _nothing_started(w)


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
        "no_scopes": {"read_scopes": []},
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
        "tool_version": store.TOOL_MODULE_REFUSED_TEXT,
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
    assert told == store.TOOL_MODULE_REFUSED_TEXT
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
