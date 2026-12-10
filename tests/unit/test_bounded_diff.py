"""Task 5988: a line diff of member text has a fixed ceiling of CPU.

``difflib`` took 21 s on a pair of 15 KB files in ``studio_file_save``. The cost is
the work of each ``find_longest_match`` step, not lines times lines. A bound on
cells let through 7.2 s. So ``acb_common.bounded_diff`` counts the real inner work in
one budget for a whole request. Three sites use it, and each site has its test.
"""

from __future__ import annotations

import difflib
import random
import time

import pytest
from acb_skills import studio_tools as st

BOUND = 0.5  # seconds of CPU for a whole save
rows20 = [
    {"path": f"src/f{i}.py", "op": "patch", "lines_before": 1, "lines_after": 1} for i in range(20)
]


def _unique(n: int, tag: str = "u") -> list[str]:
    return [f"{tag}{i}" for i in range(n)]


def _alternating(n_old: int, n_new: int) -> tuple[list[str], list[str]]:
    old: list[str] = []
    for i in range(n_old // 2):
        old += ["x", f"u{i}"]
    return old, ["x"] * n_new


def _shapes() -> dict[str, tuple[list[str], list[str]]]:
    """Pairs of line lists. Each is the worst kind that we know, near each size limit."""
    out: dict[str, tuple[list[str], list[str]]] = {}
    out["attack 1: 1256 alternating, 199 x"] = _alternating(1256, 199)
    r = random.Random(7)
    out["attack 2: 1256 x 199 over k=2"] = ([r.choice("xy") for _ in range(1256)], ["x"] * 199)
    for k in (2, 3, 5, 10, 20, 50, 100):
        for n, m in ((199, 1256), (500, 500), (1200, 1200), (7500, 7500), (30000, 30000)):
            rr = random.Random(k * n)
            out[f"random k={k} {n}x{m}"] = (
                [str(rr.randrange(k)) for _ in range(n)],
                [str(rr.randrange(k)) for _ in range(m)],
            )
    for n in (199, 200, 500, 2000, 7500, 60000):
        out[f"blocks {n}"] = ([str(i // 75) for i in range(n)], [str(i % 100) for i in range(n)])
        out[f"alternating {n}"] = (["a", "b"] * (n // 2), ["b", "a"] * (n // 2))
        out[f"no line in common {n}"] = (_unique(n, "l"), _unique(n, "r"))
        out[f"shift {n}"] = ([str(i % 97) for i in range(n)], [str((i + 1) % 97) for i in range(n)])
    out["one line"] = (["x" * 100_000], ["y" * 100_000])
    out["250000 one-char lines"] = (["a"] * 125_000, ["b"] * 125_000)
    return out


SHAPES = _shapes()
IDS = list(SHAPES)


def _cpu(fn) -> float:
    start = time.process_time()
    fn()
    return time.process_time() - start


def _text(lines: list[str], sep: str = "\n") -> str:
    return sep.join(lines)


@pytest.mark.parametrize("name", IDS)
def test_file_diff_of_one_hostile_pair(name: str) -> None:
    a, b = SHAPES[name]
    old, new = {"p": _text(a)}, {"p": _text(b)}
    spent = _cpu(lambda: st._file_diff(old, new, [{"path": "p", "op": "write"}]))
    assert spent <= BOUND, f"{name}: {spent:.2f} s"


@pytest.mark.parametrize("name", IDS)
def test_revision_diff_of_one_hostile_pair(name: str) -> None:
    store = pytest.importorskip("gateway.studio.packages_store")
    a, b = SHAPES[name]
    doc: dict = {}
    spent = _cpu(
        lambda: store.revision_diff(
            doc, doc, 1, before_files={"p": _text(a)}, after_files={"p": _text(b)}
        )
    )
    assert spent <= BOUND, f"{name}: {spent:.2f} s"


@pytest.mark.parametrize("name", IDS)
def test_card_code_of_one_hostile_pair(name: str) -> None:
    a, b = SHAPES[name]
    spent = _cpu(
        lambda: st._card_code(
            {"p": _text(a)},
            {"p": _text(b)},
            [{"path": "p", "op": "patch", "lines_before": 1, "lines_after": 1}],
        )
    )
    assert spent <= BOUND, f"{name}: {spent:.2f} s"


WORST = [
    "attack 1: 1256 alternating, 199 x",
    "attack 2: 1256 x 199 over k=2",
    "blocks 7500",
    "random k=50 1200x1200",
    "random k=100 7500x7500",
    "alternating 7500",
]


@pytest.mark.parametrize("name", WORST)
def test_twenty_hostile_files_in_one_save_share_one_ceiling(name: str) -> None:
    store = pytest.importorskip("gateway.studio.packages_store")
    a, b = SHAPES[name]
    # The size cap of a save is 256 KB in all, so 20 files of the pair share it.
    cut = max(2, min(len(a), len(b)) // 20 * 4)
    a, b = a[:cut], b[:cut]
    old = {f"src/f{i}.py": _text(a) for i in range(20)}
    new = {f"src/f{i}.py": _text(b) for i in range(20)}
    doc: dict = {}
    for label, fn in (
        ("_file_diff", lambda: st._file_diff(old, new, rows20)),
        ("_card_code", lambda: st._card_code(old, new, rows20)),
        (
            "revision_diff",
            lambda: store.revision_diff(doc, doc, 1, before_files=old, after_files=new),
        ),
    ):
        spent = _cpu(fn)
        assert spent <= BOUND, f"{label} {name}: {spent:.2f} s"


@pytest.mark.parametrize("sep", ["\r", "\x0b", "\u2028", "\x1c", "\r\n"])
def test_unusual_line_ends(sep: str) -> None:
    a, b = SHAPES["blocks 7500"]
    old, new = {"p": _text(a, sep)}, {"p": _text(b, sep)}
    assert _cpu(lambda: st._file_diff(old, new, [{"path": "p", "op": "write"}])) <= BOUND


def test_a_spent_budget_gives_a_count_to_each_later_changed_file() -> None:
    a, b = SHAPES["attack 1: 1256 alternating, 199 x"]
    old = {f"f{i}": _text(a) for i in range(5)}
    new = {f"f{i}": _text(b) for i in range(5)}
    new["f4"] = old["f4"]  # unchanged: no lines at all
    rows = [{"path": f"f{i}", "op": "write"} for i in range(5)]
    text = "\n".join(st._file_diff(old, new, rows))
    assert "too large to show line by line" in text
    assert text.count("--- a/f") <= 4


def test_count_words_are_plain() -> None:
    from acb_common import bounded_diff as bd

    a, b = SHAPES["no line in common 2000"]
    lines = bd.summary_lines(a, b, "a/p", "b/p")
    assert lines[-1] == (
        "The change is too large to show line by line. "
        "The changed part holds 2000 new lines and 2000 old lines."
    )


def _edit_pairs() -> list[tuple[list[str], list[str]]]:
    rnd = random.Random(5988)
    base = [x for i in range(300) for x in (f"def f{i}(x):", f"    return x + {i}", "")]
    out = [
        ([], ["a", "b"]),
        ([], ["a"]),
        (["a", "b"], []),
        ([], base),
        (["a"], []),
        (["a", "b", "c"], ["a", "B", "c"]),
        (["a", "b"], ["x", "a", "b"]),
        (base, [*base[:100], "n1", "n2", *base[103:]]),
        (base, base[10:]),
        (base, [*base, "tail"]),
        (base, base[:50] + base[60:200] + ["z"] + base[200:]),
    ]
    for _ in range(300):
        a = [f"line {rnd.randint(0, 30)}" for _ in range(rnd.randint(0, 60))]
        b = list(a)
        for _ in range(rnd.randint(0, 5)):
            op = rnd.choice("rid")
            pos = rnd.randint(0, max(0, len(b) - 1))
            if op == "r" and b:
                b[pos] = f"changed {rnd.randint(0, 99)}"
            elif op == "i":
                b.insert(pos, f"added {rnd.randint(0, 99)}")
            elif b:
                del b[pos]
        out.append((a, b))
    return out


@pytest.mark.parametrize("n", [0, 3])
def test_output_equals_difflib_for_ordinary_edits(n: int) -> None:
    from acb_common import bounded_diff as bd

    for a, b in _edit_pairs():
        want = list(difflib.unified_diff(a, b, "a/p", "b/p", lineterm="", n=n))
        assert bd.bounded_unified_diff(a, b, "a/p", "b/p", bd.Budget(), n) == want


def test_file_diff_text_for_an_ordinary_save_is_unchanged() -> None:
    for a, b in _edit_pairs():
        old, new = {"p": _text(a)}, {"p": _text(b)}
        want = list(
            difflib.unified_diff(
                old["p"].splitlines(), new["p"].splitlines(), "a/p", "b/p", lineterm="", n=0
            )
        )
        got = st._file_diff(old, new, [{"path": "p", "op": "write"}])
        if len(want) <= st.MAX_FILE_DIFF_LINES:
            assert got == [st._clip(d, st.MAX_FILE_DIFF_LINE_CHARS) for d in want]
        else:
            assert got[-1] == f"and {len(want) - (st.MAX_FILE_DIFF_LINES - 1)} more lines"
            assert got[:-1] == [
                st._clip(d, st.MAX_FILE_DIFF_LINE_CHARS) for d in want[: st.MAX_FILE_DIFF_LINES - 1]
            ]
