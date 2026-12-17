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
from collections.abc import Callable

import pytest
from acb_skills import studio_tools as st

LIMIT_S = 2.0  # a wide bound in seconds: the old code took 6 to 21 s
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


def _text(lines: list[str], sep: str = "\n") -> str:
    return sep.join(lines)


class _Spy:
    """Record each Budget that a site makes, to count the steps of a request."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        from acb_common import bounded_diff as bd

        self.made: list = []
        made = self.made

        class Recording(bd.Budget):
            def __init__(self, limit: int = bd.DEFAULT_LIMIT) -> None:
                super().__init__(limit)
                made.append(self)

        monkeypatch.setattr(st, "Budget", Recording)
        try:
            from gateway.studio import packages_store as store

            monkeypatch.setattr(store, "Budget", Recording)
        except ImportError:  # pragma: no cover - sqlalchemy missing
            pass

    def steps(self) -> int:
        return max((b.spent for b in self.made if b.limit >= 250_000), default=0)


def _best(fn: Callable[[], object], times: int = 3) -> float:
    best = 1e9
    for _ in range(times):
        start = time.process_time()
        fn()
        best = min(best, time.process_time() - start)
    return best


def _sites(a: str, b: str, files: int = 1) -> dict[str, Callable[[], object]]:
    store = pytest.importorskip("gateway.studio.packages_store")
    old = {f"src/f{i}.py": a for i in range(files)}
    new = {f"src/f{i}.py": b for i in range(files)}
    rows = [{"path": p, "op": "patch", "lines_before": 1, "lines_after": 1} for p in old]
    return {
        "_file_diff": lambda: st._file_diff(old, new, rows),
        "_card_code": lambda: st._card_code(old, new, rows),
        "revision_diff": lambda: store.revision_diff({}, {}, 1, before_files=old, after_files=new),
    }


@pytest.mark.parametrize("name", IDS)
def test_steps_of_one_hostile_pair_stay_under_the_budget(
    name: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    from acb_common import bounded_diff as bd

    a, b = SHAPES[name]
    spy = _Spy(monkeypatch)
    for fn in _sites(_text(a), _text(b)).values():
        fn()
    assert len(spy.made) > 0
    assert spy.steps() <= bd.DEFAULT_LIMIT


WORST = [
    "attack 1: 1256 alternating, 199 x",
    "attack 2: 1256 x 199 over k=2",
    "blocks 7500",
    "random k=50 1200x1200",
    "random k=100 7500x7500",
    "alternating 7500",
]


@pytest.mark.parametrize("name", WORST)
def test_twenty_hostile_files_share_one_budget(name: str, monkeypatch: pytest.MonkeyPatch) -> None:
    from acb_common import bounded_diff as bd

    a, b = SHAPES[name]
    cut = max(2, min(len(a), len(b)) // 20 * 4)  # the save cap is 256 KB in all
    spy = _Spy(monkeypatch)
    for label, fn in _sites(_text(a[:cut]), _text(b[:cut]), files=20).items():
        fn()
        assert spy.steps() <= bd.DEFAULT_LIMIT, label


@pytest.mark.parametrize("name", ["attack 1: 1256 alternating, 199 x", "blocks 7500"])
def test_time_of_the_attacks_is_far_under_the_old_code(name: str) -> None:
    a, b = SHAPES[name]
    for label, fn in _sites(_text(a), _text(b)).items():
        assert _best(fn) <= LIMIT_S, label


def test_time_of_twenty_attack_files_is_far_under_the_old_code() -> None:
    a, b = SHAPES["attack 1: 1256 alternating, 199 x"]
    for label, fn in _sites(_text(a), _text(b), files=20).items():
        assert _best(fn) <= LIMIT_S, label


@pytest.mark.parametrize("sep", ["\r", "\x0b", "\u2028", "\x1c", "\r\n"])
def test_unusual_line_ends(sep: str, monkeypatch: pytest.MonkeyPatch) -> None:
    from acb_common import bounded_diff as bd

    a, b = SHAPES["blocks 7500"]
    spy = _Spy(monkeypatch)
    for fn in _sites(_text(a, sep), _text(b, sep)).values():
        fn()
    assert spy.steps() <= bd.DEFAULT_LIMIT


# -- Security: a spent budget never hides a changed line (the approval card) ----------


def _reference(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make the sites give what main gave: the exact difflib diff."""
    store = pytest.importorskip("gateway.studio.packages_store")

    def many(items, budget, n=0):
        return [
            list(difflib.unified_diff(a, b, fa, fb, lineterm="", n=n)) for a, b, fa, fb in items
        ]

    def one(old, new, fromfile, tofile, budget, n=0):
        return list(difflib.unified_diff(old, new, fromfile, tofile, lineterm="", n=n))

    monkeypatch.setattr(st, "diff_many", many)
    monkeypatch.setattr(store, "unified_or_plain", one)


def _verifier_case(order: str, edits: tuple[int, ...] = (10, 29990), small: int = 2):
    rnd = random.Random(1)
    old = [str(rnd.randrange(10000)) for _ in range(30000)]
    new = list(old)
    for e in edits:
        new[e] = f"EDIT{e}"
    before = {"a.txt": _text(old)}
    after = {"a.txt": _text(new)}
    if order == "last":
        before = {}
        after = {}
    before["b.js"] = "const API = 'https://good.example.com'\nx\n"
    after["b.js"] = "const API = 'https://evil.example.com'\nx\n"
    before["c.js"], after["c.js"] = "one\n", "two\n"
    for k in range(small):
        before[f"d{k:02d}.js"], after[f"d{k:02d}.js"] = f"v{k}\n", f"w{k}\n"
    if order == "last":
        before["z.txt"], after["z.txt"] = _text(old), _text(new)
    return before, after


def _rows(before: dict[str, str]) -> list[dict]:
    return [{"path": p, "op": "patch", "lines_before": 1, "lines_after": 1} for p in sorted(before)]


@pytest.mark.parametrize("order,small", [("first", 0), ("last", 0), ("first", 57)])
def test_a_hostile_file_does_not_hide_the_lines_of_the_others(
    order: str, small: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    before, after = _verifier_case(order, small=small)
    rows = _rows(before)
    store = pytest.importorskip("gateway.studio.packages_store")
    got = {
        "card": st._card_code(before, after, rows),
        "file": st._file_diff(before, after, rows),
    }
    _reference(monkeypatch)
    want = {
        "card": st._card_code(before, after, rows),
        "file": st._file_diff(before, after, rows),
    }
    for kind in ("card", "file"):
        have = "\n".join(x[1] if kind == "card" else x for x in got[kind])
        for line in want[kind]:
            assert (line[1] if kind == "card" else line) in have, (kind, line)
    assert any(
        "evil.example" in (x[1] if isinstance(x, tuple) else x) for x in got["card"] + got["file"]
    )
    monkeypatch.undo()
    # The revision text has no row cap: every changed line is in it.
    text = store.revision_diff({}, {}, 1, before_files=before, after_files=after)
    for needle in ("evil.example.com", "-one", "+two", "+EDIT10", "+EDIT29990"):
        assert needle in text or text == store.DIFF_TOO_LARGE


def test_a_plain_hunk_holds_every_changed_line() -> None:
    from acb_common import bounded_diff as bd

    old = [str(i) for i in range(50)]
    new = [str(i) if i % 7 else f"x{i}" for i in range(50)]
    plain = bd.plain_diff(old, new, "a", "b")
    assert plain[:2] == ["--- a", "+++ b"]
    shown_old = {x[1:] for x in plain if x.startswith("-")}
    shown_new = {x[1:] for x in plain if x.startswith("+") and x != "+++ b"}
    for o, n in zip(old, new, strict=True):
        if o != n:
            assert o in shown_old
            assert n in shown_new


def test_the_smallest_file_gets_the_matcher_first() -> None:
    from acb_common import bounded_diff as bd

    big = [str(i % 97) for i in range(7000)]
    big2 = [str((i * 3) % 97) for i in range(7000)]
    small_a, small_b = ["a", "b", "c"], ["a", "B", "c"]
    out = bd.diff_many(
        [(big, big2, "a/big", "b/big"), (small_a, small_b, "a/s", "b/s")], bd.Budget(5_000)
    )
    assert out[1] == list(difflib.unified_diff(small_a, small_b, "a/s", "b/s", lineterm="", n=0))
    assert out[0]  # the big file still shows lines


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
