"""WS-17 EM-T6g part B (task 6929): the pure rules of a share and of the end.

Spec: ``email_app_master_plan.md`` §10.4.7 (EM-T6g), D-EM-83. The SQL and the
whole run are in ``test_email_import_true_start_r8.py``.
"""
from __future__ import annotations

from datetime import UTC, datetime, timedelta, timezone
from types import SimpleNamespace

import email_ingestion.scheduler as sched
import pytest
from email_ingestion.import_window import share_moved

from tests.unit.test_email_imap_import import DatedImap
from tests.unit.test_email_imap_import import _provider as _imap

_AT = datetime(2026, 7, 1, 12, 0, 5, 400_000, tzinfo=UTC)


@pytest.mark.parametrize(("reached", "until", "moved"), [
    (_AT, None, True),
    (None, None, False),
    (None, _AT, False),
    (_AT, _AT, False),
    (_AT.replace(microsecond=1), _AT, False),  # the same second
    (_AT - timedelta(seconds=1), _AT, True),
    (_AT + timedelta(days=1), _AT, False),
    (_AT.astimezone(timezone(timedelta(hours=5, minutes=30))), _AT, False),
])
def test_a_share_moved_only_to_an_earlier_second(reached, until, moved) -> None:
    assert share_moved(reached, until) is moved


def test_the_later_floor_of_the_provider_counts() -> None:
    later = _AT + timedelta(days=60)
    assert sched._floor_read(SimpleNamespace(), _AT) == _AT
    assert sched._floor_read(SimpleNamespace(import_floor=None), _AT) == _AT
    assert sched._floor_read(SimpleNamespace(import_floor=later), _AT) == later
    assert sched._floor_read(SimpleNamespace(import_floor=_AT), later) == later


async def test_the_imap_import_reports_the_floor_that_it_read_to() -> None:
    p = _imap(DatedImap([]))
    assert p.import_floor is None
    now = datetime.now(UTC)
    assert [b async for b in p.import_batches(now - timedelta(days=240))] == []
    assert abs(p.import_floor - (now - timedelta(days=180))) < timedelta(minutes=1)
    inside = now - timedelta(days=30)
    assert [b async for b in p.import_batches(inside)] == []
    assert p.import_floor == inside
