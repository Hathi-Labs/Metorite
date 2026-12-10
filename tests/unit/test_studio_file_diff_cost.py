"""Task 5988: ``_file_diff`` costs a fixed amount of CPU for any pair of files.

The old code ran ``difflib`` on whole files. A pair of 15 KB files took 21 s, and
the gateway loop stood still. Two checks: hostile pairs at the size cap stay under
a CPU bound, and the text after an ordinary edit equals the old text.
"""

from __future__ import annotations

import difflib
import random
import time

import pytest
from acb_skills import studio_tools as st

CAP = 262144  # acb_common.studio_paths.MAX_FILES_BYTES
BOUND = 0.5


def _old(before: dict[str, str], after: dict[str, str], rows: list[dict]) -> list[str]:
    """The function as it was before task 5988."""
    lines: list[str] = []
    for row in rows:
        path = row["path"]
        lines.extend(
            difflib.unified_diff(
                before.get(path, "").splitlines(),
                after.get(path, "").splitlines(),
                fromfile=f"a/{path}",
                tofile=f"b/{path}",
                lineterm="",
                n=0,
            )
        )
    if len(lines) <= st.MAX_FILE_DIFF_LINES:
        return [st._clip(d, st.MAX_FILE_DIFF_LINE_CHARS) for d in lines]
    shown = [st._clip(d, st.MAX_FILE_DIFF_LINE_CHARS) for d in lines[: st.MAX_FILE_DIFF_LINES - 1]]
    shown.append(f"and {len(lines) - len(shown)} more lines")
    return shown


def _code(n: int) -> str:
    return "\n".join(f"def f{i}(x):\n    return x + {i}\n" for i in range(n))


def _edits() -> list[tuple[str, str]]:
    base = _code(300)
    lines = base.splitlines()
    rnd = random.Random(5988)
    out = [
        ("", "print('a')\nprint('b')\n"),
        ("print('a')\n", ""),
        ("a\nb\nc\n", "a\nB\nc\n"),
        ("a\nb\nc\n", "a\nb\nc\nd\n"),
        ("a\nb\nc\n", "x\na\nb\nc\n"),
        ("a\nb\nc\n", "a\nb\nc"),
        ("a\r\nb\r\n", "a\nb\n"),
        (base, base.replace("return x + 7\n", "return x * 7\n")),
        (base, "\n".join([*lines[:100], "new1", "new2", *lines[103:]])),
        (base, "\n".join(lines[10:])),
        (base, base + "\ntail\n"),
        ("\n".join(lines), "\n".join(lines[:50] + lines[60:200] + ["z"] + lines[200:])),
    ]
    for _ in range(25):
        a = [f"line {rnd.randint(0, 30)}" for _ in range(rnd.randint(0, 40))]
        b = list(a)
        for _ in range(rnd.randint(0, 4)):
            op = rnd.choice("rid")
            pos = rnd.randint(0, max(0, len(b) - 1))
            if op == "r" and b:
                b[pos] = f"changed {rnd.randint(0, 99)}"
            elif op == "i":
                b.insert(pos, f"added {rnd.randint(0, 99)}")
            elif b:
                del b[pos]
        out.append(("\n".join(a) + "\n", "\n".join(b) + "\n"))
    return out


@pytest.mark.parametrize(
    "a,b", [pytest.param(a, b, id=f"edit{i}") for i, (a, b) in enumerate(_edits())]
)
def test_ordinary_edit_text_is_unchanged(a: str, b: str) -> None:
    rows = [{"path": "src/x.py", "op": "write"}]
    assert st._file_diff({"src/x.py": a}, {"src/x.py": b}, rows) == _old(
        {"src/x.py": a}, {"src/x.py": b}, rows
    )


def _hostile() -> dict[str, tuple[str, str]]:
    half = CAP // 2
    many_a = "a\n" * (half // 2)
    return {
        "equal short lines, one edit apart": (many_a, "a\n" * (half // 2 - 3) + "b\n" * 3),
        "equal short lines, interleaved": ("a\nb\n" * (half // 4), "b\na\n" * (half // 4)),
        "one line, no newline": ("x" * half, "y" * half),
        "no line in common": (
            "\n".join(f"left {i}" for i in range(half // 10)),
            "\n".join(f"right {i}" for i in range(half // 10)),
        ),
        "250000 one-char lines": ("a\n" * 125_000, "b\n" * 125_000),
        "250000 one-char lines, mixed": (
            "\n".join("ab"[i % 2] for i in range(131_000)),
            "\n".join("ba"[i % 3 % 2] for i in range(131_000)),
        ),
        "carriage returns": ("a\rb\r" * 30_000, "b\ra\r" * 30_000),
        "vertical tab": ("a\x0bb\x0b" * 30_000, "b\x0ba\x0b" * 30_000),
        "line separator": ("a\u2028b\u2028" * 30_000, "b\u2028a\u2028" * 30_000),
        "just under the cell bound, blocks": (
            "\n".join(str(i // 5) for i in range(499)) + "\nQ",
            "\n".join(str((i // 5) % 50) for i in range(499)) + "\nR",
        ),
        "15 KB pair, 7500 lines in blocks": (
            "\n".join(str(i // 75) for i in range(7500)),
            "\n".join(str(i % 100) for i in range(7500)),
        ),
        "15 KB pair that took 21 s": (
            "\n".join(random.Random(1).choice("ab") for _ in range(7500)),
            "\n".join(random.Random(2).choice("ab") for _ in range(7500)),
        ),
    }


@pytest.mark.parametrize("name", list(_hostile()))
def test_hostile_pair_costs_under_half_a_second(name: str) -> None:
    a, b = _hostile()[name]
    rows = [{"path": "src/x.py", "op": "write"}]
    start = time.process_time()
    out = st._file_diff({"src/x.py": a}, {"src/x.py": b}, rows)
    spent = time.process_time() - start
    print(f"CPU {name}: {spent:.3f} s")
    assert spent <= BOUND, f"{name}: {spent:.2f} s"
    assert len(out) <= st.MAX_FILE_DIFF_LINES


def test_twenty_hostile_files_in_one_save_stay_bounded() -> None:
    a, b = _hostile()["no line in common"]
    rows = [{"path": f"src/f{i}.py", "op": "write"} for i in range(20)]
    start = time.process_time()
    st._file_diff({r["path"]: a[:12000] for r in rows}, {r["path"]: b[:12000] for r in rows}, rows)
    assert time.process_time() - start <= BOUND


def test_big_change_gives_a_count_line() -> None:
    a = "\n".join(f"left {i}" for i in range(1000))
    b = "\n".join(f"right {i}" for i in range(600))
    out = st._file_diff({"p": a}, {"p": b}, [{"path": "p", "op": "write"}])
    assert "600 lines added, 1000 lines removed" in "\n".join(out)
