"""query_inbox answers a timed-out mail read with a plain next step (task 5808).

Production, 2026-12-09: a word search over a mailbox of 56k mails passed the
30 s limit of the tool. The generic failure line of the pack guard said the
step "may have changed part of it", so the model searched again, six times in
one run. The tool now says that nothing changed, and names the filters that
make the search fast.
"""
from __future__ import annotations

import asyncio
import importlib.util
from pathlib import Path

import httpx

_AGENT = (
    Path(__file__).resolve().parents[2] / "apps" / "agents" / "agent-email-assistant" / "agents.py"
)


def _load():
    spec = importlib.util.spec_from_file_location("ea_slow_search", _AGENT)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


agents = _load()


def _slow(*_a, **_k):
    raise httpx.ReadTimeout("timed out")


def test_a_timed_out_list_read_says_nothing_changed(monkeypatch) -> None:
    async def slow_get(path, params=None):
        _slow()

    monkeypatch.setattr(agents, "_get", slow_get)
    out = asyncio.run(agents.query_inbox(query="injector blades"))
    assert out == agents.SLOW_SEARCH_TEXT
    assert "Nothing changed" in out and "from_email" in out


def test_a_timed_out_everywhere_read_says_nothing_changed(monkeypatch) -> None:
    async def slow_get(path, params=None):
        _slow()

    monkeypatch.setattr(agents, "_get", slow_get)
    out = asyncio.run(agents.query_inbox(query="injector blades", everywhere=True))
    assert out == agents.SLOW_SEARCH_TEXT


def test_a_timed_out_count_says_nothing_changed(monkeypatch) -> None:
    async def slow_get(path, params=None):
        _slow()

    monkeypatch.setattr(agents, "_get", slow_get)
    out = asyncio.run(agents.query_inbox(counts=True))
    assert out == agents.SLOW_COUNTS_TEXT
    assert "Nothing changed" in out and "account_id" in out


def test_another_failure_still_raises(monkeypatch) -> None:
    async def broken_get(path, params=None):
        raise RuntimeError("boom")

    monkeypatch.setattr(agents, "_get", broken_get)
    try:
        asyncio.run(agents.query_inbox(query="x"))
    except RuntimeError:
        return
    raise AssertionError("a failure that is not a timeout keeps its old path")
