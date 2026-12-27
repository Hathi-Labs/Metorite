"""A product module does not keep a fake after its test file (task 6648).

The check is ``tests/_kept_fakes.py``, and ``tests/conftest.py`` runs it at the
end of each test file. It puts the real object back. A fake that it cannot take
back fails the file by name. These tests make small modules that count as
product code, and import them inside and before a patch.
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

#: ``kf_a`` has the real object. Each other module takes it in one way.
_MODULES = {
    "kf_a.py": "def f():\n    return 'real'\n",
    "kf_b.py": "from kf_a import f\n",
    "kf_renamed.py": "try:\n    from kf_a import f as g\nexcept ImportError:\n    g = None\n",
    "kf_assigned.py": "import kf_a\n_g = kf_a.f\n",
    "kf_chain.py": "from kf_b import f\n",
    "kf_stuck.py": "from kf_a import f\ntable = [f]\ng = table[0]\n",
    "kf_pkg/__init__.py": "from .inner import f\n",
    "kf_pkg/inner.py": "from kf_a import f\n",
    "kf_copies/__init__.py": "from . import inner\nglobals().update(f=vars(inner)['f'])\n",
    "kf_copies/inner.py": "from kf_a import f\n",
    "kf_bom.py": "\ufefffrom kf_a import f\n",
    "kf_own/__init__.py": "from . import inner\ndef f():\n    return 'own'\n",
    "kf_own/inner.py": "from kf_a import f\n",
    "kf_only_a_fake.py": "def f():\n    return 'real'\n",
    "kf_takes_it.py": "from kf_only_a_fake import f\n",
}


def _write(folder: Path) -> None:
    for name, body in _MODULES.items():
        (folder / name).parent.mkdir(exist_ok=True)
        (folder / name).write_text(body, encoding="utf-8")


@pytest.fixture
def product(tmp_path, monkeypatch):
    _write(tmp_path)
    monkeypatch.syspath_prepend(str(tmp_path))
    monkeypatch.setattr(_kept_fakes, "_PRODUCT", (str(tmp_path),))
    yield
    for name in [n for n in sys.modules if n.startswith("kf_")]:
        del sys.modules[name]


def _late_import(name: str, fake) -> None:
    import kf_a

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(kf_a, "f", fake)
        importlib.import_module(name)


@pytest.mark.parametrize("fake", [lambda: "fake", mock.Mock()], ids=["function", "mock"])
@pytest.mark.parametrize(
    ("name", "attribute"),
    [("kf_b", "f"), ("kf_renamed", "g"), ("kf_assigned", "_g"), ("kf_chain", "f"),
     ("kf_pkg", "f"), ("kf_pkg.inner", "f"), ("kf_copies", "f"), ("kf_bom", "f")],
)
def test_the_real_object_comes_back(product, name, attribute, fake):
    import kf_a

    check = _kept_fakes.KeptFakes()
    _late_import(name, fake)
    assert getattr(sys.modules[name], attribute) is fake, "the import kept the fake"
    check.after_test("tests/unit/test_x.py::test_y")

    assert check.end_of_file() == []
    assert getattr(sys.modules[name], attribute) is kf_a.f


def test_a_source_module_that_was_only_a_fake_is_loaded(product):
    check = _kept_fakes.KeptFakes()
    with pytest.MonkeyPatch.context() as patch:
        patch.setitem(sys.modules, "kf_only_a_fake", SimpleNamespace(f=lambda: "fake"))
        import kf_takes_it
    check.after_test("tests/unit/test_x.py::test_y")
    assert check.end_of_file() == []
    assert kf_takes_it.f() == "real"


def test_a_fake_with_no_import_line_is_named(product):
    check = _kept_fakes.KeptFakes()
    _late_import("kf_stuck", lambda: "fake")
    check.after_test("tests/unit/test_x.py::test_the_first_import")

    (line,) = check.end_of_file()
    assert line.startswith("kf_stuck.g is a fake of ")
    assert line.endswith("First import: tests/unit/test_x.py::test_the_first_import")
    assert check.end_of_file() == [line], "a rerun of the last test fails again"

    check.after_test("tests/unit/test_z.py::test_other")
    assert check.end_of_file() == [], "the next file does not get the blame"


def test_a_patch_with_no_undo_is_taken_back(product):
    import kf_a

    check = _kept_fakes.KeptFakes()
    import kf_b

    kf_b.f = lambda: "fake"
    check.after_test("tests/unit/test_x.py::test_y")
    assert check.end_of_file() == []
    assert kf_b.f is kf_a.f


def test_a_submodule_does_not_replace_what_the_package_defines(product):
    """The two objects share a name only. A wrong real object is worse than an error."""
    check = _kept_fakes.KeptFakes()
    import kf_own

    kf_own.f = lambda: "fake"
    check.after_test("tests/unit/test_x.py::test_y")
    (line,) = check.end_of_file()
    assert line.startswith("kf_own.f is a fake of ")


def test_a_private_copy_of_a_product_file_is_left_alone(product, tmp_path):
    """A test may load a product file under its own name, with a stub inside."""
    import kf_a

    check = _kept_fakes.KeptFakes()
    spec = importlib.util.spec_from_file_location("kf_copy", tmp_path / "kf_b.py")
    copy = importlib.util.module_from_spec(spec)
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(kf_a, "f", lambda: "fake")
        spec.loader.exec_module(copy)
    sys.modules["kf_copy"] = copy
    check.after_test("tests/unit/test_x.py::test_y")
    assert check.end_of_file() == []
    assert copy.f() == "fake"


def _run(tmp_path: Path, files: dict[str, str], *options: str) -> subprocess.CompletedProcess:
    """A real pytest run with the two hooks, and ``product`` as product code."""
    root = Path(__file__).resolve().parents[2]
    (tmp_path / "product").mkdir()
    _write(tmp_path / "product")
    files = {
        "pytest.ini": "[pytest]\npythonpath = product .\n",
        "conftest.py": f"""
            from tests import _kept_fakes
            from tests.conftest import pytest_runtest_teardown, pytest_runtestloop
            _kept_fakes._PRODUCT = ({str(tmp_path / "product")!r},)
        """,
        **files,
    }
    for name, body in files.items():
        (tmp_path / name).write_text(textwrap.dedent(body), encoding="utf-8")
    env = {**os.environ, "PYTHONPATH": str(root), "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1"}
    # No database: a nested worker would make its own pair, and nothing drops it.
    for name in ("PYTEST_XDIST_WORKER", "TENANT_LADDER_DATABASE_URL", "CUSTOMER_CONSOLE_DATABASE_URL"):
        env.pop(name, None)
    return subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", *options],
        cwd=tmp_path, env=env, capture_output=True, text=True, encoding="utf-8", timeout=180,
    )


def _late(name: str) -> str:
    return f"""
        import pytest

        @pytest.fixture
        def broken():
            yield
            raise RuntimeError("the real error")

        def test_late(monkeypatch):
            import kf_a
            monkeypatch.setattr(kf_a, "f", lambda: "fake")
            import {name}
    """


_NEXT = """
    def test_the_next_file_meets_the_real_one():
        import kf_b
        assert kf_b.f() == "real"
"""
_RERUNS = ("-p", "pytest_rerunfailures", "--reruns", "1")
_WORKERS = (*_RERUNS, "-p", "xdist.plugin", "-n", "2", "--dist", "loadfile")


def test_a_real_run_repairs_the_next_file(tmp_path):
    out = _run(tmp_path, {"test_a.py": _late("kf_b"), "test_b.py": _NEXT})
    assert out.returncode == 0, out.stdout + out.stderr


def test_a_teardown_error_does_not_stop_the_repair(tmp_path):
    broken = _late("kf_b").replace("(monkeypatch)", "(monkeypatch, broken)")
    out = _run(tmp_path, {"test_a.py": broken, "test_b.py": _NEXT})
    text = out.stdout + out.stderr
    assert "2 passed, 1 error" in text, text
    assert "the real error" in text


@pytest.mark.parametrize("options", [(), _RERUNS, _WORKERS], ids=["plain", "reruns", "workers"])
def test_a_fake_that_stays_fails_the_run_and_a_rerun_does_not_hide_it(tmp_path, options):
    """CI runs with ``--reruns 1``. The second try must fail too."""
    out = _run(tmp_path, {"test_a.py": _late("kf_stuck"), "test_b.py": _NEXT}, *options)
    text = out.stdout + out.stderr
    assert out.returncode == 1, text
    assert ", 1 error" in text, text
    assert "kf_stuck.g is a fake of test_a" in text, text
