"""The reset of the job stop flags (task 4982)."""
from __future__ import annotations

import re
from pathlib import Path

from gateway.routes.email.automation import send_later as sl

from tests.unit import _stop_flags

_GATEWAY = Path(__file__).resolve().parents[2] / "apps/services/gateway/gateway"
_FLAG = re.compile(r"^_stopping = asyncio\.Event\(\)", re.MULTILINE)


def test_the_list_names_each_job_with_a_module_stop_flag() -> None:
    found = {
        "gateway." + ".".join(path.relative_to(_GATEWAY).with_suffix("").parts)
        for path in _GATEWAY.rglob("*.py")
        if _FLAG.search(path.read_text(encoding="utf-8"))
    }
    assert found == set(_stop_flags.MODULES)


async def test_a_stop_of_an_earlier_test_does_not_stay() -> None:
    await sl.stop_send_later_loop()
    assert sl._stopping.is_set()
    _stop_flags.reset()
    assert not sl._stopping.is_set()
