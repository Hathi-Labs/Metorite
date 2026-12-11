"""Task 6040 — ``scripts/ocr_confine_probe.py``, the check of the OCR lock on a box.

The person who flips ``ATTACHMENT_OCR`` reads its last line. So each fault must
end in ``FAIL`` and the exit code 1, and never in a traceback.

Run::

    uv run pytest tests/unit/test_ocr_confine_probe.py -q -p no:cacheprovider
"""
from __future__ import annotations

import importlib.util
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("PIL", reason="Pillow builds the made-up pages")

ROOT = Path(__file__).resolve().parents[2]
pytestmark = pytest.mark.skipif(
    sys.platform != "linux", reason="the probe checks Linux features, and it runs on Linux only")

GOOD = {"threads": 1, "filters": 2, "oom": 1000, "peak_kb": 300 * 1024}
LINES: list[dict[str, Any]] = [{"total": 1}, {"page": "ORDER 4471"}, {"end": None}]


@pytest.fixture
def probe(monkeypatch: pytest.MonkeyPatch) -> Any:
    """The probe, with a good answer for each step."""
    spec = importlib.util.spec_from_file_location(
        "ocr_confine_probe", ROOT / "scripts" / "ocr_confine_probe.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(sys, "argv", ["ocr_confine_probe.py"])
    monkeypatch.setattr(module, "pages", lambda: {"a .png": ("image", b"x")})
    monkeypatch.setattr(module, "read", lambda *_a: (LINES, GOOD, 0, 3.0))
    module.real_refusals = module.refusals
    monkeypatch.setattr(module, "refusals", lambda _w: {})
    monkeypatch.setattr(module, "trace", lambda *_a: {})
    monkeypatch.setattr(module, "oom_policy", lambda: "continue")
    monkeypatch.setattr(module.shutil, "which", lambda name: f"/usr/bin/{name}")
    return module


def _last(probe: Any, capsys: pytest.CaptureFixture[str]) -> tuple[int, str, str]:
    code = probe.main()
    out = capsys.readouterr().out
    return code, out.splitlines()[-1], out


def test_a_good_box_passes_and_says_the_memory_and_the_score(probe, capsys) -> None:
    code, last, out = _last(probe, capsys)
    assert (code, last) == (0, "PASS")
    assert "memory peak 300 MB" in out and "oom_score_adj 1000" in out
    assert "OOMPolicy of acb-gateway: continue" in out


@pytest.mark.parametrize(("seconds", "verdict", "code"), [
    (19.9, "ok  ", 0), (20.1, "SLOW", 0), (27.9, "SLOW", 0), (28.1, "BAD ", 1),
])
def test_a_slow_read_says_so_and_a_killed_one_fails(
    probe, capsys, monkeypatch, seconds, verdict, code,
) -> None:
    """Production starts no new page after 20 s, and kills the child at 28 s."""
    from acb_skills import attachment_ocr

    assert (attachment_ocr.OCR_SOFT_SECONDS, attachment_ocr.OCR_TIMEOUT_S) == (
        probe.SLOW_S, probe.KILL_S)
    monkeypatch.setattr(probe, "read", lambda *_a: (LINES, GOOD, 0, seconds))
    got, _last_line, out = _last(probe, capsys)
    assert got == code and f"{verdict} a .png: " in out


@pytest.mark.parametrize("change", [
    {"oom": 0}, {"threads": 2}, {"filters": 1}, {"filters": None},
])
def test_a_child_with_no_lock_fails(probe, capsys, monkeypatch, change) -> None:
    seen = {k: v for k, v in {**GOOD, **change}.items() if v is not None}
    monkeypatch.setattr(probe, "read", lambda *_a: (LINES, seen, 0, 3.0))
    code, last, _out = _last(probe, capsys)
    assert code == 1 and last == "FAIL: a .png"


@pytest.mark.parametrize("step", ["trace", "refusals", "oom_policy"])
def test_a_step_that_does_not_end_is_a_fail(probe, capsys, monkeypatch, step) -> None:
    def _late(*_a: Any) -> Any:
        raise subprocess.TimeoutExpired(["/usr/bin/strace", "-f"], 180)

    monkeypatch.setattr(probe, step, _late)
    code, last, out = _last(probe, capsys)
    assert code == 1 and last == "FAIL: a step that did not end"
    assert "strace took more than 180 s" in out


def test_a_late_child_is_killed_and_raises(probe) -> None:
    with pytest.raises(subprocess.TimeoutExpired):
        probe.run([sys.executable, "-c", "import time; time.sleep(60)"], b"", 0.5)


@pytest.mark.parametrize(("policy", "code"), [("stop", 1), ("", 0)])
def test_the_oom_policy_counts_where_the_unit_is(probe, capsys, monkeypatch, policy, code) -> None:
    """A dev box has no ``acb-gateway`` unit. It can still pass, and it says
    that nobody checked."""
    monkeypatch.setattr(probe, "oom_policy", lambda: policy)
    got, _last_line, out = _last(probe, capsys)
    assert got == code and ("not checked" in out) is (policy == "")


def test_a_call_that_passes_fails(probe, capsys, monkeypatch) -> None:
    monkeypatch.setattr(probe, "refusals", lambda _w: {"execve": "passed"})
    code, last, _out = _last(probe, capsys)
    assert code == 1 and last == "FAIL: the refusals"


def test_the_real_refusals_pass_here_and_leave_no_file(probe, tmp_path) -> None:
    """The worker runs from a copy, as before a release. The driver imports it,
    and an import writes a ``.pyc`` beside the file unless it is told not to."""
    pytest.importorskip("rapidocr")
    here = ROOT / "packages" / "acb_skills" / "acb_skills"
    for name in ("attachment_ocr_worker.py", "child_confine.py"):
        (tmp_path / name).write_bytes((here / name).read_bytes())
    worker = tmp_path / "attachment_ocr_worker.py"
    got = probe.real_refusals(worker)
    if set(got.values()) == {None}:
        pytest.skip("this kernel has no Landlock ABI 4, so the child fails closed")
    assert got == {}
    assert sorted(p.name for p in tmp_path.iterdir()) == [
        "attachment_ocr_worker.py", "child_confine.py"]
