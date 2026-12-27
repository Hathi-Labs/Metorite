"""The Python memory of a load in the data engine, measured with ``tracemalloc``.

The tracer makes a load much slower, so these cases have their own
file (task 5747). One file runs in one worker. The rest of the engine is in
``test_data_engine.py``.
"""
from __future__ import annotations

import tracemalloc
from typing import Any

from tests.unit import _xlsx_build as xb
from tests.unit._xlsx_build import inline, num
from tests.unit._xlsx_build import row as xrow
from tests.unit.test_data_engine import E, dirs  # noqa: F401 — dirs is a fixture


def test_a_load_holds_one_row_at_a_time(dirs: Any) -> None:  # noqa: F811
    """P1-D: the load streams. An 8 MB file costs Python less than half of it.

    The test calls the verb in this process, so ``tracemalloc`` sees it. The
    memory of the image is the Docker half below.

    A small load runs first. The first bound parameter of DuckDB imports numpy
    and pandas when they are installed, and the image installs both. That
    import is about 30 MB of Python, once for each process, whatever the size
    of the file. Without the warm-up, the test passed only when an earlier test
    in the same process had imported pandas (task 4663).
    """
    text = "id,amount,flag,who\n" + "".join(
        f"{i},{i % 997}.5,yes,C{i % 50}\n" for i in range(400_000)
    )
    (dirs.run / "src").mkdir(parents=True)
    (dirs.run / "src" / "warm.csv").write_text("id,who\n1,C1\n", encoding="utf-8")
    E._load(dirs, {"source": "src/warm.csv"}, "warm")
    (dirs.run / "src" / "big.csv").write_text(text, encoding="utf-8")
    tracemalloc.start()
    try:
        answer = E._load(dirs, {"source": "src/big.csv"}, "rid")
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    assert answer["tables"][0]["rows"] == 400_000
    assert peak < 2**20 * 4, f"{peak / 2**20:.1f} MB for a {len(text) / 2**20:.1f} MB file"


def _python_peak(dirs: Any, rows: int) -> int:  # noqa: F811
    """The Python peak (``tracemalloc``) of a load of *rows* rows, each with its own shared string."""
    parts = xb.parts([("Big", b"")], shared=b"")
    strings = "".join(f"<si><t>Customer {i:06d}</t></si>" for i in range(rows))
    parts["xl/sharedStrings.xml"] = f'<sst xmlns="{xb.MAIN}">{strings}</sst>'.encode()
    body = "".join(
        xrow(i, num(f"A{i}", i) + f'<c r="B{i}" t="s"><v>{i - 2}</v></c>' + num(f"C{i}", f"{i}.5"))
        for i in range(2, rows + 2)
    )
    head = xrow(1, inline("A1", "id") + inline("B1", "who") + inline("C1", "amount"))
    parts["xl/worksheets/sheet1.xml"] = xb.sheet(head + body)
    (dirs.run / "src").mkdir(parents=True, exist_ok=True)
    (dirs.run / "src" / f"big{rows}.xlsx").write_bytes(xb.package(parts))
    del parts, body, strings
    tracemalloc.start()
    try:
        answer = E._load(dirs, {"source": f"src/big{rows}.xlsx"}, f"rid{rows}")
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    assert answer["tables"][0]["rows"] == rows
    return int(peak)


def test_a_workbook_load_streams(dirs: Any, monkeypatch: Any) -> None:  # noqa: F811
    """The load holds one row at a time, and the shared strings are packed.

    A chunk of 64 KB keeps the buffers of the parse small, so the peak shows
    what grows with the file. 60,000 more rows, each with its own shared
    string, cost Python less than 2 MB more: about 17 bytes a string. A list
    of the strings would cost about 4 MB, and a list of the rows far more.
    The memory of the image is the Docker half below.
    """
    monkeypatch.setattr(E, "_XML_CHUNK", 2**16)
    small, large = _python_peak(dirs, 20_000), _python_peak(dirs, 80_000)
    assert small < 4 * 2**20, f"{small / 2**20:.1f} MB"
    assert large - small < 2 * 2**20, f"{small / 2**20:.1f} MB, then {large / 2**20:.1f} MB"
