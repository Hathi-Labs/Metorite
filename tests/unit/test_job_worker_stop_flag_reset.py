"""Fence (R7): no test leaves the job worker's stop flag set for the next one.

``gateway.jobs.worker._stopping`` is module state. ``stop_job_worker`` sets it
and ``run_org`` stops claiming while it is set. The autouse fixture
``_reset_job_worker_stop_flag`` in ``tests/conftest.py`` clears it after each
test. Test A sets the flag and leaves it. Test B runs after A in file order and
needs it clear. Without the fixture, B fails.
"""

from __future__ import annotations

from gateway.jobs import worker


def test_a_leaves_the_stop_flag_set() -> None:
    worker._stopping.set()
    assert worker._stopping.is_set()


def test_b_the_stop_flag_is_clear_again() -> None:
    assert not worker._stopping.is_set()
