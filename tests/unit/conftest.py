"""Shared unit-test fixtures."""
from __future__ import annotations

import sys

import pytest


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
def _fresh_pack_costs():
    """Drop the pack costs that a test measured (STL-2b, task 4906).

    ``tool_packs.PACK_TOKENS`` keeps a measured row for the process. A test
    that registers a fake pack would leave its row for the next test, which
    could register the same slug with other tools. Only a test that loaded
    ``tool_packs`` pays the clear."""
    yield
    tool_packs = sys.modules.get("acb_skills.tool_packs")
    if tool_packs is not None:
        tool_packs.PACK_TOKENS.clear()
