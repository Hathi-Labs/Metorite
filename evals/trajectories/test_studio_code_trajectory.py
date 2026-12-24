"""Golden trajectory: the screen builder of Mira (task 4903, G16.md).

The turns are HAND-WRITTEN, not recorded. No recorded turn exists while the
pack ``studio-code`` is dark, and recorded turns stay with WEB-12. Each test
plays the tool calls of one turn in a fixed order, with no model and no
network. A later call takes ``based_on`` from the answer of an earlier one.

The tools are real. The package and file routes are the in-memory gateway of
``tests/unit/test_studio_code_tools.py``. The check routes are the REAL Studio
router and the real result store, over the fakes of
``tests/unit/test_studio_screen_check.py``. The test sends each compile result
as the browser of the author does. Nothing here compiles.

The cards, as the code asks them:

* ``studio_plan`` shows one card.
* ``studio_file_save`` shows no card (STU-CF-R2, owner decision Q5) for an org on
  ``STUDIO_CODE_FIRST_ORGS`` (STU-LAND, task 5554), which this eval runs. The plan card is the one
  approval of the build. A publish shows its own card (``test_studio_publish_card.py``).
* ``studio_save`` (the manifest) shows a card only in a chat that read outside
  mail. No turn here calls it. ``test_studio_build_trajectory.py`` holds a
  clear-chat build with a manifest save.

Fences (R7). Each mutation of the product code makes its test red:

* The chain: put a card back in ``_save_files`` -> the card counts below turn red.
* The stale save: drop ``want != draft.based_on`` in ``_save_files``.
* The loop: drop the ``_rounds_spent`` refusal of ``studio_file_save``.
* No result: drop the ``if missing`` answer of ``studio_check_screen``.
"""
from __future__ import annotations

import socket
import threading
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from acb_skills import studio_tools as st
from acb_skills.write_artifact import artifact_context_scope, bind_artifact_context
from gateway.studio import packages_store as store

from tests.unit import test_studio_screen_check as check_fakes
from tests.unit.test_studio_code_tools import (  # noqa: F401 - pytest fixtures
    CODE_NAMES,
    MEMBER,
    MID,
    PID,
    Card,
    Gateway,
    _block,
    _Client,
    _names,
    _sha,
    builder,
    card,
    code_first,  # STU-LAND: autouse, the org of the run is on STUDIO_CODE_FIRST_ORGS
    gw,
    mark,
)
from tests.unit.test_studio_package_tools import ROWS, _visit
from tests.unit.test_studio_screen_check import api  # noqa: F401 - pytest fixture

LIST = "screens/List.tsx"
SCAN = "screens/Scan.tsx"
LIST_TEXT = "export default function List() {\n  return null\n}\n"
BROKEN = "export default function Scan() {\n  const code = (\n  return null\n}\n"
ERROR = f"{SCAN}:3:2 Expected \")\" but found \"return\""
GAP = {"need": "scan a part code", "source": "custom", "kind": "screen",
       "gap": "No ready-made piece reads a part code."}


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    """No socket opens in a turn, so no tool reaches a gateway or a model. An
    attempt is recorded too, because a tool can swallow the error. On Windows,
    ``socketpair`` connects over loopback, so it stays open. The first import
    of LiteLLM fetches a price list, so the setting below makes it read the
    local copy."""
    monkeypatch.setenv("LITELLM_LOCAL_MODEL_COST_MAP", "True")
    tried: list[Any] = []
    inside = threading.local()
    real_connect, real_pair = socket.socket.connect, socket.socketpair

    def _pair(*a: Any, **k: Any):
        inside.pair = True
        try:
            return real_pair(*a, **k)
        finally:
            inside.pair = False

    def _connect(sock: socket.socket, address: Any):
        if getattr(inside, "pair", False):
            return real_connect(sock, address)
        tried.append(address)
        raise OSError("this eval opens no network connection")

    def _lookup(host: Any, *a: Any, **k: Any):
        tried.append(host)
        raise OSError("this eval looks up no host")

    monkeypatch.setattr(socket, "socketpair", _pair)
    monkeypatch.setattr(socket.socket, "connect", _connect)
    monkeypatch.setattr(socket.socket, "connect_ex", _connect)
    monkeypatch.setattr(socket, "getaddrinfo", _lookup)
    yield
    assert tried == [], tried


class _CatalogClient(_Client):
    """The client of the code gateway, with the catalog read of a plan."""

    async def get(self, url: str, headers: Any = None) -> httpx.Response:
        return httpx.Response(200, json={"actions": ROWS}, request=httpx.Request("GET", url))


@pytest.fixture
def studio(gw: Gateway, card: Card, api: SimpleNamespace,  # noqa: F811
           monkeypatch) -> SimpleNamespace:
    """The two fakes as one gateway, for one package with one good screen.

    It clears the plan record that ``gw`` seeds, so a save passes only after
    ``studio_plan`` of the turn."""
    monkeypatch.setattr(st, "CHECK_WAIT_SECONDS", 0.0)  # STU-CF-R2: the wait has its own test
    app = _visit(MID, name="Site visits")
    monkeypatch.setattr(Gateway, "manifest", property(lambda _self: app))
    monkeypatch.setattr(st.httpx, "AsyncClient", lambda **_kw: _CatalogClient(gw))
    monkeypatch.setattr(check_fakes, "PID", PID)
    monkeypatch.setattr(st, "_CHECK_ROUNDS", {})
    gw.redis.data.clear()  # type: ignore[attr-defined]
    gw.files = {LIST: LIST_TEXT}
    url = f"/studio/packages/{PID}/files/check"

    def _draft() -> None:
        api.state["draft"][MEMBER] = store.DraftFiles(
            files=dict(gw.files), sha256=gw.sha, refusal=None)

    served = gw.request

    def _request(method: str, address: str, headers: dict[str, str], body: Any):
        if not address.endswith(url):
            return served(method, address, headers, body)
        assert method == "GET", "the tool only reads the check"
        gw.calls.append({"method": method, "path": url, "body": None, "headers": dict(headers)})
        _draft()
        got = api.client().get(url)
        return gw._r(got.status_code, got.json())

    monkeypatch.setattr(gw, "request", _request)

    def browser(entry: str, *errors: str) -> None:
        """The browser of the author sends the result of one screen. A clean screen also
        drew (STU-CF-R3: an ok with no render verdict is never ok), as the IDE reports it."""
        _draft()
        sent = api.client().put(url, json={
            "based_on": gw.sha, "entry": entry, "compiler": "esbuild-wasm@0.28.1",
            "runtime": "r1", "ok": not errors, "errors": list(errors), "rendered": not errors})
        assert sent.status_code == 200, sent.text

    return SimpleNamespace(gw=gw, card=card, app=app, browser=browser)


async def _approved_plan(studio: SimpleNamespace) -> None:
    """The plan of a NEW app. A draft that holds files shows no plan card."""
    files, studio.gw.files = studio.gw.files, {}
    out = await st.studio_plan(studio.app, [GAP], PID)
    studio.gw.files = files
    assert out["ok"] and out["decision"] == "approved", out


def _write(text: str) -> list[dict[str, str]]:
    return [{"path": SCAN, "op": "write", "text": text}]


def _patch(find: str, replace: str) -> list[dict[str, str]]:
    return [{"path": SCAN, "op": "patch", "find": find, "replace": replace}]


async def test_a_plan_a_screen_an_error_a_patch_then_ok(
    studio: SimpleNamespace, builder: SimpleNamespace,  # noqa: F811
) -> None:
    fake, shown = studio.gw, studio.card.shown
    assert await _names(builder) == CODE_NAMES, "the pack gives the three tools of this turn"

    # A new app with no file yet takes no file before its plan. A draft that holds files does.
    fake.files = {}
    early = await st.studio_file_save(PID, st.EMPTY_DRAFT, _write(BROKEN))
    assert not early["ok"] and fake.puts() == [] and shown == [], "no save before a plan"
    fake.files = {LIST: LIST_TEXT}
    read = await st.studio_files(PID)

    await _approved_plan(studio)
    assert len(shown) == 1 and GAP["gap"] in shown[0]["context"], shown
    again = await st.studio_plan(studio.app, [GAP], PID)
    assert again["ok"] and "decision" not in again and len(shown) == 1, "one plan card for an app in progress"

    first = await st.studio_file_save(PID, read["based_on"], _write(BROKEN))
    assert first["ok"] and "decision" not in first, first
    assert len(shown) == 1, "no card for the first save"

    studio.browser(LIST)
    studio.browser(SCAN, ERROR)
    with artifact_context_scope():
        bind_artifact_context(no_egress=False, run_id="run-4903-chain")
        bad = await st.studio_check_screen(PID)
    assert not bad["ok"] and bad["check"] == "errors" and bad["failed"] == [SCAN], bad
    assert _block(bad["lines"]) == ERROR, "the file and the line"
    assert bad["rounds_left"] == st.MAX_CHECK_ROUNDS - 1, "one round of the loop is used"

    fixed = await st.studio_file_save(PID, first["based_on"], _patch("= (", "= 1"))
    assert fixed["ok"], fixed
    assert len(shown) == 1, "no card for the patch save either"
    assert fake.files[SCAN] == BROKEN.replace("= (", "= 1")

    stale = await st.studio_check_screen(PID)
    assert stale["check"] == "unchecked" and not stale["ok"], "no result of the old draft counts"
    studio.browser(LIST)
    studio.browser(SCAN)
    good = await st.studio_check_screen(PID)
    assert good["ok"] and good["check"] == "ok" and good["based_on"] == _sha(fake.files), good
    assert len(fake.puts()) == 2 and len(shown) == 1, "a check writes nothing and shows no card"


async def test_a_save_with_a_stale_based_on_writes_nothing(studio: SimpleNamespace) -> None:
    fake = studio.gw
    await _approved_plan(studio)
    read = await st.studio_files(PID)
    fake.files = {LIST: LIST_TEXT + "// another tab\n"}
    before = dict(fake.files)

    out = await st.studio_file_save(PID, read["based_on"], _write(BROKEN))

    assert not out["ok"] and out["code"] == "draft_changed", out
    assert fake.puts() == [] and fake.files == before
    assert len(studio.card.shown) == 1, "the plan card only: no card asks for a stale save"


async def test_six_error_answers_end_the_loop_of_the_run(studio: SimpleNamespace) -> None:
    fake = studio.gw
    await _approved_plan(studio)
    with artifact_context_scope():
        bind_artifact_context(no_egress=False, run_id="run-4903")
        saved = await st.studio_file_save(PID, fake.sha, _write(BROKEN))
        assert saved["ok"], saved
        left = []
        for turn in range(1, st.MAX_CHECK_ROUNDS + 1):
            studio.browser(SCAN, ERROR)
            answer = await st.studio_check_screen(PID)
            assert answer["check"] == "errors", answer
            left.append(answer["rounds_left"])
            if turn == st.MAX_CHECK_ROUNDS:
                break
            saved = await st.studio_file_save(
                PID, saved["based_on"], [{"path": SCAN, "op": "write",
                                          "text": f"{BROKEN}// try {turn}\n"}])
            assert saved["ok"], saved
        assert left == [5, 4, 3, 2, 1, 0]
        puts, cards, files = len(fake.puts()), len(studio.card.shown), dict(fake.files)

        refused = await st.studio_file_save(PID, saved["based_on"], _write(LIST_TEXT))

    assert not refused["ok"] and refused["rounds_left"] == 0, refused
    assert refused["errors"][0]["message"] == st._CHECK_NO_ROUNDS
    assert (len(fake.puts()), len(studio.card.shown), fake.files) == (puts, cards, files)
    assert puts == 6 and cards == 1, "the plan card only: no card for a save"


async def test_a_screen_with_no_result_is_unchecked_never_ok(studio: SimpleNamespace) -> None:
    await _approved_plan(studio)
    saved = await st.studio_file_save(PID, studio.gw.sha, _write(LIST_TEXT))
    assert saved["ok"], saved

    none = await st.studio_check_screen(PID)
    studio.browser(LIST)
    one = await st.studio_check_screen(PID)

    for answer, missing in ((none, [LIST, SCAN]), (one, [SCAN])):
        assert answer["ok"] is False and answer["check"] == "unchecked", answer
        assert answer["unchecked"] == missing
        assert st.CHECK_UNCHECKED in answer["note"]
