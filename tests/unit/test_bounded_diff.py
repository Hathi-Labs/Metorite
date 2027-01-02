"""Task 5988: a diff of member text never stops the event loop, and it never changes.

Three checks. (1) Under the budget the output is exactly what ``difflib`` gives, on
main. (2) A file past the budget gets a warning in words, and it hides no other
file. (3) A hostile save and a hostile revision run in a thread, so a task that ticks
every 10 ms keeps ticking. There is no test of CPU time: the gap between ticks is the
fence.
"""
from __future__ import annotations

import asyncio
import difflib
import json
import random
import time
import types
from datetime import UTC, datetime

import pytest
from acb_common import bounded_diff as bd
from acb_skills import studio_checks
from acb_skills import studio_tools as st


def _text(lines: list[str]) -> str:
    return "\n".join(lines)


def _attack() -> tuple[list[str], list[str]]:
    """1,256 lines that alternate "x" and a unique line, against 199 lines of "x".
    It costs difflib 7.2 s."""
    old: list[str] = []
    for i in range(628):
        old += ["x", f"u{i}"]
    return old, ["x"] * 199


def _edit_pairs(count: int = 300) -> list[tuple[list[str], list[str]]]:
    rnd = random.Random(5988)
    pairs = [([], ["a", "b"]), (["a"], []), (["a", "b", "c"], ["a", "B", "c"])]
    for _ in range(count):
        k = rnd.choice([2, 5, 50])
        a = [f"line {rnd.randrange(k)}" for _ in range(rnd.randint(0, 90))]
        b = list(a)
        for _ in range(rnd.randint(0, 6)):
            op = rnd.choice("rid")
            at = rnd.randint(0, max(0, len(b) - 1))
            if op == "r" and b:
                b[at] = f"changed {rnd.randrange(99)}"
            elif op == "i":
                b.insert(at, f"added {rnd.randrange(99)}")
            elif b:
                del b[at]
        pairs.append((a, b))
    return pairs


@pytest.mark.parametrize("n", [0, 3])
def test_under_the_budget_the_lines_are_those_of_difflib(n: int) -> None:
    for a, b in _edit_pairs():
        want = list(difflib.unified_diff(a, b, "a/p", "b/p", lineterm="", n=n))
        assert bd.unified_diff(a, b, "a/p", "b/p", bd.Budget(), n) == want


@pytest.mark.parametrize("n", [6_000, 12_000, 24_000])
def test_a_change_in_a_long_run_of_repeated_lines_is_main_s_exact_diff(n: int) -> None:
    rnd = random.Random(2)
    run = [str(rnd.randrange(120)) for _ in range(n)]
    old = ["head", "c1-old", *run, "tail-old", "end"]
    new = ["head", "c1-NEW", *run, "EVIL tail", "end"]
    want = list(difflib.unified_diff(old, new, "a", "b", lineterm="", n=0))
    assert bd.unified_diff(old, new, "a", "b", bd.Budget()) == want
    assert "+EVIL tail" in want


def test_201_changes_in_4000_unique_lines_are_main_s_exact_diff() -> None:
    old = [f"line {i}" for i in range(4000)]
    new = list(old)
    for k in range(201):
        new[10 + 19 * k] = "EVIL" if k == 4 else f"new {k}"
    want = list(difflib.unified_diff(old, new, "a", "b", lineterm="", n=0))
    assert bd.unified_diff(old, new, "a", "b", bd.Budget()) == want


def test_the_save_text_for_ordinary_edits_is_that_of_main() -> None:
    for a, b in _edit_pairs(100):
        old, new = {"p": _text(a)}, {"p": _text(b)}
        want = list(difflib.unified_diff(
            old["p"].splitlines(), new["p"].splitlines(), "a/p", "b/p", lineterm="", n=0))
        got = st._file_diff(old, new, [{"path": "p", "op": "write"}])
        if len(want) <= st.MAX_FILE_DIFF_LINES:
            assert got == [st._clip(d, st.MAX_FILE_DIFF_LINE_CHARS) for d in want]
        else:
            assert got[:-1] == [st._clip(d, st.MAX_FILE_DIFF_LINE_CHARS)
                                for d in want[: st.MAX_FILE_DIFF_LINES - 1]]
            assert got[-1] == f"and {len(want) - (st.MAX_FILE_DIFF_LINES - 1)} more lines"


def test_the_budget_stops_a_hostile_pair_and_leaves_steps_for_the_next_file() -> None:
    a, b = _attack()
    budget = bd.Budget(200_000)
    with pytest.raises(bd.TooFar):
        bd.unified_diff(a, b, "a", "b", budget)
    assert budget.spent <= 190_000  # the file left a twentieth
    small = bd.unified_diff(["a", "b"], ["a", "c"], "a", "b", budget)
    assert small[-2:] == ["-b", "+c"]  # the files after it still get their lines


def _rows(*paths: str) -> list[dict]:
    return [{"path": p, "op": "patch", "lines_before": 1, "lines_after": 1} for p in paths]


def _hostile_budget(monkeypatch: pytest.MonkeyPatch) -> None:
    """A small request budget, so the test does not need the 6,000,000 steps."""
    monkeypatch.setattr(st, "Budget", lambda: bd.Budget(150_000))


def test_the_hostile_file_first_hides_no_other_file_and_the_warning_is_last(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _hostile_budget(monkeypatch)
    a, b = _attack()
    before = {"a.txt": _text(a), "b.js": "const API = 'https://good.example.com'\nx\n",
              "c.js": "one\n"}
    after = {"a.txt": _text(b), "b.js": "const API = 'https://evil.example.com'\nx\n",
             "c.js": "two\n"}
    card = st._card_code(before, after, _rows("a.txt", "b.js", "c.js"))
    texts = [t for _, t in card]
    assert any("evil.example.com" in t for t in texts)
    assert any("«one»" in t for t in texts) and any("«two»" in t for t in texts)
    assert card[-1][0].startswith("toolarge")
    assert card[-1][1] == (
        "  a.txt: this change is too large to list here. Read the file before you approve.")
    names = [k for k, _ in card if k in ("file1", "file2", "file3")]
    assert names == ["file1", "file2", "file3"]  # the name rows stay in their place
    saved = st._file_diff(before, after, _rows("a.txt", "b.js", "c.js"))
    assert any("evil.example.com" in line for line in saved)
    assert saved[-1].startswith("a.txt: this change is too large to list here.")


def test_a_revision_names_a_file_that_is_too_large_in_words(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = pytest.importorskip("gateway.studio.packages_store")
    monkeypatch.setattr(studio_checks, "Budget", lambda: bd.Budget(150_000))
    a, b = _attack()
    out = store.revision_diff({}, {}, 1, before_files={"a.txt": _text(a), "z.js": "1\n"},
                              after_files={"a.txt": _text(b), "z.js": "2\n"})
    assert store.DIFF_FILE_TOO_LARGE in out
    assert "-1" in out and "+2" in out


# -- The freeze: the event loop keeps ticking while a hostile diff runs ----------------


async def _longest_gap(work) -> float:
    gaps: list[float] = []
    stop = False

    async def tick() -> None:
        last = time.perf_counter()
        while not stop:
            await asyncio.sleep(0.01)
            now = time.perf_counter()
            gaps.append(now - last)
            last = now

    task = asyncio.create_task(tick())
    await asyncio.sleep(0.05)
    await work()
    stop = True
    await task
    return max(gaps)


async def test_a_hostile_revision_does_not_freeze_the_event_loop() -> None:
    store = pytest.importorskip("gateway.studio.packages_store")
    a, b = _attack()
    old_doc, new_doc = {"a.txt": _text(a)}, {"a.txt": _text(b)}
    sha = "a" * 64
    before = store._Latest(
        seq=1, manifest={}, manifest_hash="h",
        files=store._Files(old_doc, json.dumps(old_doc), sha), files_sha=sha)
    row = ("pid", 2, None, "h2", None, "m", "system", "me", "me", None,
           datetime.now(UTC), None, sha)

    class Db:
        async def execute(self, stmt, params):
            return types.SimpleNamespace(first=lambda: row)

    async def work() -> None:
        await store._insert_revision(
            Db(), "m", "pid", {}, "{}", store._SYSTEM, "msg",
            files=store._Files(new_doc, json.dumps(new_doc), sha), before=before)

    best = 9.0
    for _ in range(3):  # the best of three
        best = min(best, await _longest_gap(work))
    assert best < 0.5
