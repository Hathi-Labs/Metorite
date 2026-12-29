"""Shared unit-test fixtures."""
from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime

import pytest

from tests.unit import _pending_input, _stop_flags


@pytest.fixture
def no_copilot_cli_download(monkeypatch):
    """Keep a Copilot SDK unit test off the network (task 2472).

    ``CopilotClient()`` resolves the CLI in ``__init__`` and, with no
    ``COPILOT_CLI_PATH``, downloads it from GitHub releases. A 504 there failed
    the 2026-11-09 release. The resolve returns a stub path, and any direct
    call to the SDK's download functions raises.
    """
    import copilot._cli_download as dl
    import copilot.client as cc

    def _refuse(*_a, **_kw):
        raise AssertionError("unit test tried to download the Copilot CLI")

    monkeypatch.setattr(cc, "_get_or_download_cli",
                        lambda **_kw: "copilot-cli-not-downloaded")
    monkeypatch.setattr(dl, "get_or_download_cli", _refuse)
    monkeypatch.setattr(dl, "download_cli", _refuse)


@pytest.fixture
def no_blob_rows(monkeypatch):
    """Stub the blob restore of a workspace with no rows (task 4640).

    ``rehydrate_workspace`` calls ``blob_store.list_files``, which opens a real
    DB connection. On a loaded box the connect can last past the 60 s health
    cache of the sandbox broker. A test that runs the real executor and does
    not assert the blob restore uses this fixture.
    """
    from acb_memory import blob_store

    async def _no_blob_rows(*_a, **_k):
        return []

    monkeypatch.setattr(blob_store, "list_files", _no_blob_rows)


@pytest.fixture
def no_org_display_name(monkeypatch):
    """Make the run's org-name read answer "" with no DB connect (task 4640).

    ``executor._run_org_display_name`` reads ``organization.display_name``
    through a real session. On a loaded box the connect waits a long time. The
    executor leaves the name out of the turn context for "". A test that
    asserts the org name does not use this fixture.
    """
    from orchestrator import executor

    monkeypatch.setattr(executor, "_run_org_display_name", lambda: "")


@pytest.fixture
def no_granted_live_apps(monkeypatch):
    """Make the grant lookup of Custom App tools answer no apps (task 4640).

    ``app_tools._granted_live_apps`` joins three tables through a real
    session on each tool injection. The tool load then adds no app tool. A
    test that asserts an app tool does not use this fixture.
    """
    from orchestrator import app_tools

    monkeypatch.setattr(app_tools, "_granted_live_apps", lambda agent_name: [])


@pytest.fixture(autouse=True)
def _clear_the_job_stop_flags():
    """No test inherits a stopped job from the test before it (task 4982)."""
    _stop_flags.reset()
    yield


@pytest.fixture(autouse=True)
def _no_parked_cards_between_tests():
    """No test inherits a parked HITL card from the test before it (task 5866).

    A card that a fake ``wait`` never resolves stays in the module-level
    ``executor._pending_user_input``. The next test in the worker that takes
    ``next(iter(...))`` gets that id, and ``resolve_user_input`` answers False
    (``test_ask_user_hitl``, ``test_progress_notice``). Fence:
    ``test_pending_input_isolation.py``.
    """
    _pending_input.drop_all()
    yield
    _pending_input.drop_all()


@pytest.fixture(autouse=True)
def _hold_the_prompt_clock() -> Iterator[None]:
    """The clock line of a prompt stands still inside one test (task 6782).

    Each chat turn carries the member's clock to the minute
    (``acb_common.today``). A test that builds two prompts and compares their
    bytes went red when a minute ended between the two builds: 18 tests in 7
    files. That cost a merge test of 47 minutes on 2026-12-24. The clock holds
    the real time at which the test starts. A test that passes its own ``now``,
    or that patches the module itself, sees no change. Fence:
    ``test_chat_now_line.py::test_the_clock_stands_still_inside_one_test``.

    The Windows jobs of the Tally bridge install the bridge only. They have no
    server package, so they have no prompt clock to hold.
    """
    try:
        from acb_common import today
    except ModuleNotFoundError as exc:
        if exc.name != "acb_common":
            raise
        yield
        return

    start = datetime.now(UTC)

    class _Held(datetime):
        @classmethod
        def now(cls, tz=None):
            return start.astimezone(tz) if tz else start.astimezone().replace(tzinfo=None)

    today.datetime = _Held
    yield
    today.datetime = datetime
