"""A test that leaves a fake in a product module fails by name (task 6648).

The check is ``tests/_kept_fakes.py``, and ``tests/conftest.py`` runs it at the
end of each test file. These tests make one small module that counts as product
code, and they import it inside and before a patch.
"""

from __future__ import annotations

import sys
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
    assert check.end_of_file() == [], "one file reports a module once"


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
