"""Hold the clock of the door limiter still inside one test (task 6871).

``acb_common.door_limiter`` counts per clock minute. A test that sends posts
until the cap refuses one went red when a minute ended between two posts,
because the count then starts again. Three tests had this fault. It cost a
merge test on 2026-12-26.

The clock stands at the START of the next minute. The real Redis drops a count
some seconds after its minute, so each test has at least one minute of real
time before that.
"""

from __future__ import annotations

import time
from types import SimpleNamespace

import pytest
from acb_common import door_limiter


def hold_door_clock(monkeypatch: pytest.MonkeyPatch) -> None:
    """Each count of this test falls in one minute."""
    at = (time.time() // 60 + 1) * 60
    monkeypatch.setattr(door_limiter, "time", SimpleNamespace(time=lambda: at))
