"""CIV-4e-2 (task 4499): no structlog logger is cached under test.

``acb_common.configure_logging`` caches each logger on its first use. A cached
logger keeps the processor list of that moment, and ``capture_logs`` edits
only the list of its own moment. pr-check run 46452458615 failed 21 capture
tests on one xdist worker that way. ``tests/conftest.py`` turns the cache off
for every configure. This file proves it with no xdist.
"""
from __future__ import annotations

import structlog
from acb_common import configure_logging


def _restore(saved: dict) -> None:
    structlog.configure(**saved)


def test_configure_logging_caches_nothing_under_test() -> None:
    saved = structlog.get_config()
    try:
        configure_logging("INFO", json_logs=True)
        assert structlog.get_config()["cache_logger_on_first_use"] is False
        structlog.configure_once(cache_logger_on_first_use=True)
        assert structlog.get_config()["cache_logger_on_first_use"] is False
    finally:
        _restore(saved)


def test_a_logger_used_before_a_second_configure_still_reaches_the_capture() -> None:
    """The order of shard 5: configure, first use, configure again, capture."""
    saved = structlog.get_config()
    log = structlog.get_logger("civ4e2.probe")
    try:
        configure_logging("INFO", json_logs=True)
        log.info("civ4e2.first_use")
        configure_logging("INFO", json_logs=True)
        with structlog.testing.capture_logs() as logs:
            log.warning("civ4e2.seen", name="x")
        assert [e["event"] for e in logs] == ["civ4e2.seen"]
    finally:
        _restore(saved)


_IMPORT_WITHOUT = r"""
import importlib.abc, importlib.util, sys
BLOCKED = ("structlog", "sqlalchemy")
class _Block(importlib.abc.MetaPathFinder):
    def find_spec(self, name, path=None, target=None):
        if name.split(".")[0] in BLOCKED:
            raise ImportError(f"{name} is blocked: a minimal env has no such package")
        return None
for name in [m for m in sys.modules if m.split(".")[0] in BLOCKED]:
    del sys.modules[name]
sys.meta_path.insert(0, _Block())
spec = importlib.util.spec_from_file_location("conftest_minimal_env", sys.argv[1])
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
print("imported")
"""


def test_the_conftest_imports_in_an_env_with_no_structlog_and_no_sqlalchemy() -> None:
    """The Windows job of the Tally bridge installs the bridge and pytest only,
    and it loads tests/conftest.py. The structlog patch, the id check and the
    worker databases must need neither package at import (CIV-4e-2)."""
    import os
    import subprocess
    import sys
    from pathlib import Path

    conftest = Path(__file__).resolve().parents[1] / "conftest.py"
    env = {k: v for k, v in os.environ.items() if k != "PYTEST_XDIST_WORKER"}
    out = subprocess.run([sys.executable, "-c", _IMPORT_WITHOUT, str(conftest)],
                         env=env, capture_output=True, text=True, encoding="utf-8",
                         timeout=120)
    assert out.returncode == 0, out.stderr[-2000:]
    assert out.stdout.strip().endswith("imported"), out.stdout
