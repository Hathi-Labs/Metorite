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
