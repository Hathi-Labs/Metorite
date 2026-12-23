"""A test that leaves a fake in a product module fails by name (task 6648).

The check is ``tests/_kept_fakes.py``, and ``tests/conftest.py`` runs it at the
end of each test file. These tests make one small module that counts as product
code, and they import it inside and before a patch.
"""

from __future__ import annotations

import importlib.util
import os
import subprocess
import sys
import textwrap
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import pytest

from tests import _kept_fakes
from tests import conftest as root_conftest


@pytest.fixture
def product(tmp_path, monkeypatch):
    """Two product modules: ``b`` takes ``f`` from ``a`` by name."""
    (tmp_path / "kf_a.py").write_text("def f():\n    return 'real'\n", encoding="utf-8")
    (tmp_path / "kf_b.py").write_text("from kf_a import f\n", encoding="utf-8")
    monkeypatch.syspath_prepend(str(tmp_path))
    monkeypatch.setattr(_kept_fakes, "_PRODUCT", (str(tmp_path),))
    yield
    for name in ("kf_a", "kf_b"):
        sys.modules.pop(name, None)


def _patched_import(fake) -> None:
    import kf_a

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(kf_a, "f", fake)
        import kf_b  # noqa: F401


@pytest.mark.parametrize("fake", [lambda: "fake", mock.Mock()], ids=["function", "mock"])
def test_a_late_import_that_keeps_a_fake_is_named(product, fake):
    check = _kept_fakes.KeptFakes()
    _patched_import(fake)
    check.after_test("tests/unit/test_x.py::test_the_first_import")

    (line,) = check.end_of_file()
    assert line.startswith("kf_b.f is a fake of ")
    assert line.endswith("First import: tests/unit/test_x.py::test_the_first_import")
    assert check.end_of_file() == [line], "a rerun of the last test fails again"

    check.after_test("tests/unit/test_z.py::test_other")
    assert check.end_of_file() == [], "the next file does not get the blame"


def test_an_early_import_leaves_nothing(product):
    import kf_b

    check = _kept_fakes.KeptFakes()
    _patched_import(lambda: "fake")
    check.after_test("tests/unit/test_x.py::test_y")

    assert check.end_of_file() == []
    assert kf_b.f() == "real"


def test_a_patch_that_lasts_for_the_file_is_no_fault(product):
    """The check waits for the end of the file, when a module fixture is undone."""
    import kf_a

    check = _kept_fakes.KeptFakes()
    with pytest.MonkeyPatch.context() as patch:
        import kf_b

        patch.setattr(kf_b, "f", lambda: "fake")
        check.after_test("tests/unit/test_x.py::test_y")
    assert kf_b.f is kf_a.f
    assert check.end_of_file() == []


@pytest.mark.parametrize("last", [True, False], ids=["last-of-the-file", "not-the-last"])
def test_the_hook_fails_the_last_test_of_the_file(product, monkeypatch, last):
    monkeypatch.setattr(root_conftest, "_kept_fakes", _kept_fakes.KeptFakes())
    item = SimpleNamespace(nodeid="tests/unit/test_x.py::test_y", path="test_x.py")
    following = None if last else SimpleNamespace(path="test_x.py")
    hook = root_conftest.pytest_runtest_teardown(item, following)
    next(hook)
    _patched_import(lambda: "fake")

    if last:
        with pytest.raises(pytest.fail.Exception, match=r"kf_b\.f is a fake of"):
            hook.send(None)
    else:
        with pytest.raises(StopIteration):
            hook.send(None)


def test_a_private_copy_of_a_product_file_is_no_fault(product, tmp_path):
    """A test may load a product file under its own name, with a stub inside."""
    import kf_a

    check = _kept_fakes.KeptFakes()
    spec = importlib.util.spec_from_file_location("kf_copy", tmp_path / "kf_b.py")
    copy = importlib.util.module_from_spec(spec)
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(kf_a, "f", lambda: "fake")
        spec.loader.exec_module(copy)
    sys.modules["kf_copy"] = copy
    try:
        check.after_test("tests/unit/test_x.py::test_y")
        assert copy.f() == "fake"
        assert check.end_of_file() == []
    finally:
        del sys.modules["kf_copy"]


def _run(tmp_path: Path, files: dict[str, str], *options: str) -> subprocess.CompletedProcess:
    """A real pytest run with the two hooks, and ``product`` as product code."""
    root = Path(__file__).resolve().parents[2]
    (tmp_path / "product").mkdir()
    files = {
        "pytest.ini": "[pytest]\npythonpath = product .\n",
        "conftest.py": f"""
            from tests import _kept_fakes
            from tests.conftest import pytest_runtest_teardown, pytest_runtestloop
            _kept_fakes._PRODUCT = ({str(tmp_path / "product")!r},)
        """,
        "product/kf_a.py": "def f():\n    return 'real'\n",
        "product/kf_b.py": "from kf_a import f\n",
        **files,
    }
    for name, body in files.items():
        (tmp_path / name).write_text(textwrap.dedent(body), encoding="utf-8")
    env = {**os.environ, "PYTHONPATH": str(root), "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1"}
    env.pop("PYTEST_XDIST_WORKER", None)
    return subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", *options],
        cwd=tmp_path, env=env, capture_output=True, text=True, encoding="utf-8", timeout=180,
    )


_LEAK = """
    def test_leak(monkeypatch):
        import kf_a
        monkeypatch.setattr(kf_a, "f", lambda: "fake")
        import kf_b
"""
_CLEAN = "def test_clean():\n    pass\n"


@pytest.mark.parametrize(
    "options",
    [
        (),
        ("-p", "pytest_rerunfailures", "--reruns", "1"),
        ("-p", "pytest_rerunfailures", "-p", "xdist.plugin", "--reruns", "1",
         "-n", "2", "--dist", "loadfile"),
    ],
    ids=["plain", "reruns", "reruns-and-workers"],
)
def test_a_real_run_fails_and_a_rerun_does_not_hide_it(tmp_path, options):
    """CI runs with ``--reruns 1``. The second try must fail too."""
    out = _run(tmp_path, {"test_a_leak.py": _LEAK, "test_b_clean.py": _CLEAN}, *options)
    text = out.stdout + out.stderr
    assert out.returncode == 1, text
    assert ", 1 error" in text, text
    assert "kf_b.f is a fake of test_a_leak" in text, text


def test_a_teardown_error_does_not_move_the_blame(tmp_path):
    """The next file is clean, so only the real teardown error shows."""
    leak = """
        import pytest

        @pytest.fixture
        def broken():
            yield
            raise RuntimeError("the real error")

        def test_leak(monkeypatch, broken):
            import kf_a
            monkeypatch.setattr(kf_a, "f", lambda: "fake")
            import kf_b
    """
    out = _run(tmp_path, {"test_a_leak.py": leak, "test_b_clean.py": _CLEAN})
    text = out.stdout + out.stderr
    assert "2 passed, 1 error" in text, text
    assert "the real error" in text
    assert "is a fake of" not in text
