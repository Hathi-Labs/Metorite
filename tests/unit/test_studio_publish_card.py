"""The publish card of a Studio app (the code-first flow), the hermetic half.

Spec: ``project-docs/specs/ai_studio.md`` section 6.3 and ``ai_studio_rows/G16.md``
("The publish card"). Code: ``acb_skills/studio_publish_card.py`` (the words) and
``studio_tools.studio_publish`` (the card, the approval and the POST). The R8 half of
``GET /studio/packages/{id}/versions/{n}?files=1`` is in ``test_studio_publish_files_r8.py``.

The gateway is the one of ``test_studio_package_tools.py``: the REAL parse, the REAL checks of the
store and the REAL refusal shapes, with the version read and the check read added.

The fences (R7), with the mutation that each one names. Each ran red on 2026-12-10, and the code
came back after each:

* A publish sends what the card showed, or nothing:
  ``test_a_draft_that_moves_under_the_card_is_never_published``. Mutation: read the files again
  after the approval and send that hash -> red (a stale approval publishes).
* An approved plan opens no publish: ``test_an_approved_plan_opens_no_publish``. Mutation: read the
  plan record in ``_publish_with_card`` -> red.
* Only ``approved`` publishes: ``test_only_approved_publishes``. Mutation: go on after ``stopped`` -> red.
* The card names each change: ``test_each_change_of_a_manifest_is_a_row``. Mutation: drop a kind from
  ``parts_of`` -> red.
* The new reach never hides (review of PR 4257): ``test_a_row_that_widens_the_app_never_hides``,
  ``test_a_long_list_of_scopes_shows_whole``, ``test_a_provider_never_takes_the_label_of_a_table`` and
  ``test_each_workflow_has_its_own_row``. Mutations: count a row with ``reach``, cut a row in ``payload``,
  look a connection up as a table, drop a row with the words of another one -> red.
* The work on a file is linear: ``test_a_hostile_file_stops_no_other_tenant``. Mutations: ``difflib`` in
  ``_line_counts``, or ``\\s*\\(?\\s*`` in ``_IMPORT`` -> red.
* A publish card that the member closes asks for no plan again: ``test_not_yet_ends_one_publish_approval``.
  Mutation: call ``_withdraw_plan`` -> red.
"""

from __future__ import annotations

import copy
import json
import re
import time
from pathlib import Path
from typing import Any

import httpx
import pytest
from acb_common import get_settings
from acb_common.studio_consent import widens
from acb_skills import ask_tools
from acb_skills import studio_publish_card as pc
from acb_skills import studio_tools as st
from fastapi import HTTPException

from tests.unit import test_studio_package_tools as base
from tests.unit.test_studio_package_tools import (  # noqa: F401 - the fixtures
    MEMBER,
    ORG,
    Gateway,
    _files_sha,
    _internal_token_env,
    _visit,
    card,
    mark,
    redis,
    who,
)

#: A fixed UUID, so each worker collects the same test ids.
FIXED = "0f3f6a52-5b1c-4b1e-9d38-5a1f0c6d7e81"
SCREEN = "import { useState } from \"react\"\nexport default function Screen() {\n  return null\n}\n"


class PublishGateway(Gateway):
    """The gateway of the package tools, with the files of each version and the check read."""

    def __init__(self) -> None:
        super().__init__()
        self.snaps: dict[tuple[str, int], tuple[dict[str, Any], dict[str, str]]] = {}
        self.check: dict[str, Any] | None = None
        self.live_unread = False

    def _serve(self, method: str, path: str, body: Any, member: str, args: dict[str, str]) -> httpx.Response:
        parts = path.strip("/").split("/")
        p = self.packages.get(parts[2]) if len(parts) > 2 else None
        mine = p is not None and p["owner"] == member
        if method == "GET" and parts[-2:] == ["files", "check"]:
            return self._r(200, self.check or {"based_on": None, "screens": [], "results": {}})
        if method == "GET" and len(parts) == 5 and parts[3] == "versions":
            if not mine or self.live_unread:
                raise HTTPException(503 if mine else 404, "Not found")
            manifest, files = self.snaps[(parts[2], int(parts[4]))]
            out: dict[str, Any] = {"version": {"version": int(parts[4]), "manifest": manifest}}
            if args.get("files") == "1":
                out["files"] = files
            return self._r(200, out)
        reply = super()._serve(method, path, body, member, args)
        if method == "POST" and parts[-1] == "versions" and reply.status_code == 201 and p is not None:
            self.snaps[(parts[2], p["live_version"])] = (copy.deepcopy(p["manifest"]), dict(p.get("files") or {}))
        return reply

    #: The saved workflows that ``GET /workflows`` gives, or None for a read that fails.
    workflows: list[dict[str, Any]] | None = None

    def request(self, method: str, url: str, headers: dict[str, str], body: Any) -> httpx.Response:
        if method == "GET" and url.endswith("/workflows"):
            return self._r(200 if self.workflows is not None else 503, self.workflows)
        return super().request(method, url, headers, body)

    def posts(self) -> list[Any]:
        return [b for m, path, b, _h in self.calls if m == "POST" and path.endswith("/versions")]


@pytest.fixture(autouse=True)
def code_first(monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "studio_code_first_orgs", ORG)


@pytest.fixture
def gw(monkeypatch, mark, card, redis, who) -> PublishGateway:  # noqa: F811
    gateway = PublishGateway()
    monkeypatch.setattr(st.httpx, "AsyncClient", lambda **kw: base._Client(gateway))
    monkeypatch.setattr(st, "_run_scope", lambda: "")
    return gateway


def _msg(out: dict[str, Any]) -> str:
    return out["errors"][0]["message"]


def _app(gw: PublishGateway, manifest: dict[str, Any] | None = None,
         files: dict[str, str] | None = None) -> str:
    """A draft of the member, with its files and no plan on record."""
    pid = gw.seed(manifest or _visit())
    gw.packages[pid]["files"] = dict({"screens/visits/index.tsx": SCREEN} if files is None else files)
    return pid


async def _live(gw: PublishGateway, card: Any, **kw: Any) -> str:  # noqa: F811
    """An app whose version 1 is live, with a clean card record."""
    pid = _app(gw, **kw)
    out = await st.studio_publish(pid)
    assert out["ok"] and out["version"] == 1, out
    card.shown.clear()
    return pid


def _words(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False)


# ── 1. The card of a publish ───────────────────────────────────────────────


async def test_the_first_publish_shows_one_card_and_publishes_what_it_showed(gw, card) -> None:  # noqa: F811
    pid = _app(gw)
    out = await st.studio_publish(pid, "First release")
    assert out["ok"] and out["decision"] == "approved" and out["version"] == 1, out
    [shown] = card.shown
    assert shown["title"] == "Publish Install visits?"
    plan = shown["plan"]
    assert plan["kind"] == "publish" and plan["version"] == 1 and plan["replaces"] is None
    assert plan["effect"].startswith("This is the first version of the app.")
    assert plan["notes"] == "First release"
    stored = gw.packages[pid]
    assert gw.posts() == [{"notes": "First release", "based_on": st.manifest_hash(stored["manifest"]),
                           "origin": "chat", "files_based_on": _files_sha(stored["files"])}]
    # PZ-32, and the close of the card when the member writes: as each other Studio card.
    assert shown["responder"] == MEMBER and shown["close_on_steer"] is True and shown["fenced"] is True
    assert shown["non_interactive_default"] == "deny"


async def test_an_update_says_what_changed_and_what_it_replaces(gw, card) -> None:  # noqa: F811
    pid = await _live(gw, card)
    p = gw.packages[pid]
    p["files"] = {"screens/visits/index.tsx": SCREEN.replace("  return null\n", "  return 1\n  // more\n"),
                  "screens/history/index.tsx": "import { LineChart } from 'recharts'\n"}
    p["manifest"]["objects"][0]["fields"].append({"key": "crew", "type": "text", "label": "Crew"})
    p["manifest"]["actions"].append({"id": "edit", "uses": "object:visit.update"})
    out = await st.studio_publish(pid)
    assert out["ok"] and out["version"] == 2, out
    [shown] = card.shown
    assert shown["title"] == "Publish version 2 of Install visits?"
    plan = shown["plan"]
    assert plan["version"] == 2 and plan["replaces"] == 1
    assert plan["effect"].startswith("This replaces version 1.")
    # No restore of a published version exists, so the card never offers one (verified 2026-12-10).
    assert not re.search(r"(?i)go back|restore|undo", _words(plan)), plan
    got = {g["id"]: [r["text"] for r in g["rows"]] for g in plan["groups"]}
    assert got["code"] == ["History", "Visits"]
    assert [(r["state"], r["added"], r["removed"]) for r in plan["groups"][0]["rows"]] == [
        ("new", 1, 0), ("changed", 2, 1)]
    assert got["data"] == ["Visit: new field Crew"]
    assert got["access"] == ["Changes Visit"]
    assert got["libraries"] == ["recharts"]
    assert plan["since"] == []


async def test_the_member_reads_no_id_no_hash_and_no_mark(gw, card) -> None:  # noqa: F811
    pid = await _live(gw, card, manifest=_visit(name="Visits «v1» ‮app"))
    gw.packages[pid]["files"]["screens/visits/index.tsx"] += "// more\n"
    await st.studio_publish(pid)
    shown = card.shown[-1]
    drawn = _words(shown["plan"]) + shown["title"] + shown["detail"]
    assert pid not in drawn and "«" not in drawn and "»" not in drawn and "‮" not in drawn
    assert not re.search(r"[0-9a-f]{12}", drawn), drawn
    # A client that cannot read the payload draws nothing of it: it has no ``name`` (``planFromEvent``).
    assert "name" not in shown["plan"]


async def test_the_text_binds_the_exact_draft(gw, card) -> None:  # noqa: F811
    """A late approval (``late_approve``) compares the text of two cards. Two edits with the same counts
    give two texts. Mutation: drop the two hashes from ``card_text`` -> red."""
    pid = await _live(gw, card)
    files = gw.packages[pid]["files"]
    card.answer = False
    for word in ("one", "two"):
        files["screens/visits/index.tsx"] = SCREEN + f"// {word}\n"
        await st.studio_publish(pid)
    first, second = card.shown
    assert first["plan"]["groups"] == second["plan"]["groups"]
    assert first["context"] != second["context"]
    assert st.manifest_hash(gw.packages[pid]["manifest"]) in second["context"]
    assert _files_sha(files) in second["context"]


# ── 2. Only what the member approved goes live ─────────────────────────────


@pytest.mark.parametrize("what", ["files", "manifest", "live"])
async def test_a_draft_that_moves_under_the_card_is_never_published(gw, card, what) -> None:  # noqa: F811
    """THE fence of a stale approval. The draft changes while the card is open, and the member presses
    Publish. Nothing goes live. The POST names the hashes of the read that made the card, never of a
    later read. Mutation: read the draft again after the approval, and send its hashes -> red."""
    pid = await _live(gw, card)
    p = gw.packages[pid]
    p["files"]["screens/visits/index.tsx"] = SCREEN + "// seen\n"
    seen = _files_sha(p["files"])

    def move() -> None:
        if what == "files":
            p["files"] = {"screens/visits/index.tsx": "// not seen\n"}
        elif what == "manifest":
            p["manifest"]["purpose"] = "Not seen."
        else:
            p["live_version"] = 7

    card.between = move
    out = await st.studio_publish(pid)
    assert out["ok"] is False and _msg(out) == st._PUBLISH_MOVED, out
    assert gw.versions[pid] == [1], "nothing went live"
    assert all(b.get("files_based_on") == seen for b in gw.posts()[1:]), gw.posts()
    assert len(card.shown) == 1


async def test_the_next_card_says_what_changed_since_the_approval(gw, card) -> None:  # noqa: F811
    pid = await _live(gw, card)
    p = gw.packages[pid]
    p["files"]["screens/visits/index.tsx"] = SCREEN + "// seen\n"

    def move() -> None:
        p["files"]["screens/visits/index.tsx"] = SCREEN + "// later\n"
        p["files"]["screens/map/index.tsx"] = "x\n"

    card.between = move
    assert (await st.studio_publish(pid))["ok"] is False
    card.between = None
    out = await st.studio_publish(pid)
    assert out["ok"] and out["version"] == 2, out
    assert len(card.shown) == 2, "a change after the approval needs a new card"
    assert card.shown[1]["plan"]["since"] == ["Map: new screen", "Visits: the screen changed"]
    assert "You approved an earlier version. Since then:" in card.shown[1]["context"]


async def test_an_approved_plan_opens_no_publish(gw, card) -> None:  # noqa: F811
    """The plan card starts a build. It never stands for the publish card, also when its record holds the
    very hashes of the draft. Mutation: take the plan record in ``_publish_with_card`` -> red."""
    pid = _app(gw)
    p = gw.packages[pid]
    assert await st._record_plan(p["manifest"], pid=pid, files=_files_sha(p["files"]), custom=("screen",))
    card.answer = False
    out = await st.studio_publish(pid)
    assert out["ok"] is False and out["decision"] == "stopped" and len(card.shown) == 1, out
    assert gw.posts() == []


@pytest.mark.parametrize("answer,open_,decision", [
    (False, True, "stopped"), (ask_tools.REVISED, True, "revised"), (False, False, "no_card")])
async def test_only_approved_publishes(gw, card, redis, answer, open_, decision) -> None:  # noqa: F811
    pid = await _live(gw, card)
    p = gw.packages[pid]
    p["files"]["screens/visits/index.tsx"] += "// more\n"
    # An earlier approval of this very draft is on record.
    assert await st._record_publish(p["manifest"], st._PublishOk(
        hash="0" * 64, at=1.0, pid=pid, files=None, live=1, notes="", parts={}))
    card.answer, card.open = answer, open_
    out = await st.studio_publish(pid)
    assert out["ok"] is False and out["decision"] == decision, out
    assert len(gw.posts()) == 1 and gw.versions[pid] == [1]
    if decision == "no_card":
        assert "Screens and code:" in out["context"]
    else:
        assert "context" not in out
        # Stopped and revised withdraw the approval of THIS publish. No stamp ends a plan of the member.
        assert not any(k.endswith(":withdrawn") for k in redis.data), redis.data
        assert await st._approved_publish(p["manifest"]) is None
    note = {"stopped": "Not yet", "revised": "wrote in the chat", "no_card": "The context is the text of the card"}
    assert note[decision] in out["note"]


async def test_a_withdraw_ends_an_approval_that_waits(gw, card, redis, monkeypatch) -> None:  # noqa: F811
    """Approve, a 503, then Not yet on another card: the approval of before publishes nothing."""
    pid = await _live(gw, card)
    p = gw.packages[pid]
    p["files"]["screens/visits/index.tsx"] += "// more\n"
    gw.status = (503, {"code": "busy", "message": "busy"})
    assert (await st.studio_publish(pid))["ok"] is False
    gw.status = None
    assert await st._withdraw_plan({"id": "another-app"})
    card.answer = False
    out = await st.studio_publish(pid)
    assert out["decision"] == "stopped" and len(card.shown) == 2 and gw.versions[pid] == [1]


@pytest.mark.parametrize("answer", [False, ask_tools.REVISED])
async def test_not_yet_ends_one_publish_approval(gw, card, redis, answer) -> None:  # noqa: F811
    """P1-3 of the review of PR 4257: the repeated card. "Not yet", a message or no answer in time on a
    PUBLISH card ends that approval alone. Sequence A: the app of the card shows no second plan card, and
    its build goes on. Sequence B: another app that the member builds keeps its plan too. Mutation: call
    ``_withdraw_plan`` in ``_withdraw_publish`` -> red."""
    a, b = _visit("app-a", name="App A"), _visit("app-b", name="App B")
    ids = {}
    for m in (a, b):
        ids[m["id"]] = (await st.studio_save(m))["package_id"]
        assert (await st.studio_plan(m, package_id=ids[m["id"]]))["decision"] == "approved"
    pid = ids["app-a"]
    assert [c["title"] for c in card.shown] == ["Build «App A»?", "Build «App B»?"]
    card.shown.clear()
    # The app has no file yet, so only its plan opens a file save.
    card.answer = answer
    out = await st.studio_publish(pid)
    assert out["decision"] in ("stopped", "revised") and len(card.shown) == 1, out
    card.answer = True
    for m in (a, b):
        again = await st.studio_plan({**m, "purpose": "Another purpose."}, package_id=ids[m["id"]])
        assert again["ok"] and again["note"] == st._PLAN_HELD_ALREADY, again
        assert await st._build_open(ids[m["id"]], m, None), "a file save goes on"
    assert len(card.shown) == 1, "no plan card came back"


async def test_not_yet_still_ends_an_approval_to_publish(gw, card, redis) -> None:  # noqa: F811
    """Approve, a 503, Not yet on the next card, then the first draft again: it needs a card. Also when the
    record cannot be deleted (:data:`studio_tools._UNPUBLISHED`)."""
    pid = await _live(gw, card)
    p = gw.packages[pid]
    for fault in (set(), {"delete"}):
        p["files"]["screens/visits/index.tsx"] += "// more\n"
        gw.status = (503, {"code": "busy", "message": "busy"})
        assert (await st.studio_publish(pid))["ok"] is False
        gw.status = None
        redis.fault = fault
        card.answer = False
        out = await st.studio_publish(pid, "Other notes")  # other notes, so the card shows
        assert out["decision"] == "stopped", out
        redis.fault = set()
        shown = len(card.shown)
        out = await st.studio_publish(pid)  # the draft and the notes that the member approved at first
        assert out["decision"] == "stopped" and len(card.shown) == shown + 1, out
        card.answer = True
    assert gw.versions[pid] == [1]


@pytest.mark.parametrize("op", ["get"])
async def test_an_approval_that_cannot_be_read_publishes_nothing(gw, card, redis, op) -> None:  # noqa: F811
    pid = await _live(gw, card)
    gw.packages[pid]["files"]["screens/visits/index.tsx"] += "// more\n"
    redis.fault = {op}
    out = await st.studio_publish(pid)
    assert out["ok"] is False and _msg(out) == st._PLAN_UNREAD, out
    assert card.shown == [] and gw.versions[pid] == [1]


async def test_a_second_try_of_the_same_draft_shows_no_second_card(gw, card, mark) -> None:  # noqa: F811
    """A 503 after Publish: the same draft, the same approval. Another draft, other notes, and a chat that
    read outside mail each get a card. Mutation: drop a compare of ``same`` -> red."""
    pid = await _live(gw, card)
    p = gw.packages[pid]
    p["files"]["screens/visits/index.tsx"] += "// more\n"

    async def busy(notes: str = "") -> None:
        gw.status = (503, {"code": "busy", "message": "busy"})
        assert (await st.studio_publish(pid, notes))["ok"] is False
        gw.status = None

    await busy()
    assert len(card.shown) == 1
    out = await st.studio_publish(pid)
    assert out["ok"] and out["version"] == 2 and len(card.shown) == 1, out

    p["files"]["screens/visits/index.tsx"] += "// again\n"
    await busy()
    out = await st.studio_publish(pid, "Other notes")
    assert out["ok"] and len(card.shown) == 3, "other notes need a card"

    p["files"]["screens/visits/index.tsx"] += "// third\n"
    await busy()
    mark.held = True
    out = await st.studio_publish(pid)
    assert out["ok"] and len(card.shown) == 5, "a chat that read outside mail always shows the card"


async def test_one_approval_buys_one_publish(gw, card, redis) -> None:  # noqa: F811
    pid = await _live(gw, card)
    assert not [k for k in redis.data if ":studio_publish:" in k], redis.data
    gw.packages[pid]["files"]["screens/visits/index.tsx"] += "// more\n"
    assert (await st.studio_publish(pid))["version"] == 2
    gw.packages[pid]["files"]["screens/visits/index.tsx"] += "// more\n"
    assert (await st.studio_publish(pid))["version"] == 3
    assert len(card.shown) == 2


async def test_another_member_never_takes_an_approval(gw, card, who) -> None:  # noqa: F811
    pid = await _live(gw, card)
    p = gw.packages[pid]
    p["files"]["screens/visits/index.tsx"] += "// more\n"
    gw.status = (503, {"code": "busy", "message": "busy"})
    await st.studio_publish(pid)
    gw.status = None
    p["owner"] = who["email"] = base.BEN
    out = await st.studio_publish(pid)
    assert out["ok"] and len(card.shown) == 2, "Ben gets a card of his own"


@pytest.mark.parametrize("raw", [
    "{", "[]", '{"hash": "a"}', '{"hash":"a","at":1,"pid":"x","files":null,"live":1,"notes":"","parts":{}}',
    '{"hash":"a","at":true,"pid":"' + FIXED + '","files":null,"live":1,"notes":"","parts":{}}',
    '{"hash":"a","at":1,"pid":"' + FIXED + '","files":"zz","live":1,"notes":"","parts":{}}'])
def test_a_value_that_cannot_be_read_approves_nothing(raw: str) -> None:
    good = '{"hash":"a","at":1,"pid":"' + FIXED + '","files":null,"live":1,"notes":"","parts":{}}'
    assert st._publish_ok(good) is not None
    assert st._publish_ok(raw) is None


# ── 3. The calls that show no card ─────────────────────────────────────────


async def test_a_draft_that_is_live_already_shows_no_card(gw, card) -> None:  # noqa: F811
    pid = await _live(gw, card)
    out = await st.studio_publish(pid)
    assert out["ok"] is False and out["version"] == 1 and "live already as version 1" in _msg(out), out
    assert card.shown == [] and len(gw.posts()) == 1


async def test_a_publish_whose_answer_was_lost_says_that_it_worked(gw, card) -> None:  # noqa: F811
    """P3 (d). The POST landed and its answer did not. The retry never says that nothing was published.
    Mutation: drop ``_live_already`` -> red."""
    pid = _app(gw)
    real = gw._serve

    def lost(method: str, path: str, body: Any, member: str, args: dict[str, str]) -> httpx.Response:
        reply = real(method, path, body, member, args)
        if method == "POST" and path.endswith("/versions"):
            raise httpx.ReadTimeout("the answer was lost")
        return reply

    gw._serve = lost
    out = await st.studio_publish(pid)
    assert out["ok"] is False and _msg(out) == st._PKG_MAYBE_PUBLISHED and gw.versions[pid] == [1], out
    del gw._serve
    out = await st.studio_publish(pid)
    assert out["ok"] is True and out["version"] == 1 and out["decision"] == "approved", out
    assert "version 1 is live" in out["note"] and "nothing was published" not in json.dumps(out).lower()
    assert len(card.shown) == 1 and gw.versions[pid] == [1], "one card, one version"
    out = await st.studio_publish(pid)
    assert out["ok"] is False and "nothing was published" not in json.dumps(out).lower(), out


async def test_a_new_logo_alone_is_a_change_that_the_card_names(gw, card) -> None:  # noqa: F811
    """``manifest_hash`` leaves the logo out (task 5588), so the hash of the draft does not move. The card
    shows still, it names the logo, and a logo that changes under the card is not published. Mutation:
    compare the hashes in place of the manifests -> red."""
    pid = await _live(gw, card)
    manifest = gw.packages[pid]["manifest"]
    manifest["logo"] = "a1b2c3d4e5f6"

    def move() -> None:
        manifest["logo"] = "0123456789ab"

    card.between = move
    out = await st.studio_publish(pid)
    assert out["ok"] is False and _msg(out) == st._PUBLISH_MOVED, out
    card.between = None
    out = await st.studio_publish(pid)
    assert out["ok"] and out["version"] == 2, out
    assert [g["rows"] for g in card.shown[0]["plan"]["groups"]] == [[{"text": "The logo"}]]
    assert card.shown[1]["plan"]["since"] == ["The logo"]


async def test_a_live_version_that_cannot_be_read_shows_no_card(gw, card) -> None:  # noqa: F811
    """A card that cannot say what changed is no consent. Mutation: show the card with no live read -> red."""
    pid = await _live(gw, card)
    gw.packages[pid]["files"]["screens/visits/index.tsx"] += "// more\n"
    gw.live_unread = True
    out = await st.studio_publish(pid)
    assert out["ok"] is False and _msg(out) == st._PUBLISH_LIVE_UNREAD, out
    assert card.shown == [] and gw.versions[pid] == [1]


async def test_a_publish_that_the_route_refuses_shows_no_card(gw, card) -> None:  # noqa: F811
    pid = await _live(gw, card)
    p = gw.packages[pid]
    p["manifest"]["views"] = [{"id": "v", "block": "no_such_block", "source": {"object": "visit"}}]
    out = await st.studio_publish(pid)
    assert out["ok"] is False and out["status"] == 422 and card.shown == [], out
    del p["manifest"]["views"]
    p["files"]["screens/visits/index.tsx"] += "// more\n"
    out = await st.studio_publish(pid, "x" * (st._STORE_NOTES_CHARS + 1))
    assert out["status"] == 422 and card.shown == [], out
    gw.check = {"based_on": _files_sha(p["files"]), "screens": ["screens/visits/index.tsx"],
                "results": {"screens/visits/index.tsx": {"ok": False, "errors": ["x"]}}}
    out = await st.studio_publish(pid)
    assert out["check"] == "errors" and card.shown == [] and gw.versions[pid] == [1], out


# ── 4. The plan card shows once ────────────────────────────────────────────


async def test_the_whole_build_of_a_new_app_shows_the_plan_once_and_the_publish_once(gw, card) -> None:  # noqa: F811
    """The flow of the owner's report of 2026-12-10, from a new app to its first update. Two cards for the
    build and one for the update. No card for a save of the draft."""
    m = _visit()
    saved = await st.studio_save(m)
    pid = saved["package_id"]
    assert "studio_publish once" in saved["note"] and "plan card" not in saved["note"]
    assert (await st.studio_plan(m, package_id=pid))["decision"] == "approved"
    gw.packages[pid]["files"] = {"screens/visits/index.tsx": SCREEN}
    for kw in ({"package_id": pid}, {}):  # Mira may leave the package out
        again = await st.studio_plan({**m, "purpose": "A new purpose."}, **kw)
        assert again["ok"] and "decision" not in again and again["note"] == st._PLAN_HELD_ALREADY, again
    assert (await st.studio_publish(pid))["version"] == 1
    assert [c["title"] for c in card.shown] == ["Build «Install visits»?", "Publish Install visits?"]
    # The update. Mira saves the manifest and the files, and asks for a plan out of habit.
    m2 = _visit(fields=[*base.FIELDS, {"key": "crew", "type": "text"}])
    out = await st.studio_save(m2, pid, saved["based_on"])
    assert out["ok"], out
    gw.packages[pid]["files"]["screens/visits/index.tsx"] += "// more\n"
    plan = await st.studio_plan(m2, package_id=pid)
    assert plan["ok"] and "decision" not in plan and plan["note"] == st._PLAN_APP_LIVE, plan
    assert (await st.studio_publish(pid))["version"] == 2
    assert [c["title"] for c in card.shown][2:] == ["Publish version 2 of Install visits?"]


async def test_a_plan_of_a_live_app_compares_the_package_and_not_the_manifest_id(gw, card, monkeypatch) -> None:  # noqa: F811
    """P3 (a). A NEW app can take the manifest id of a live app. Its plan never reads "live already", and it
    shows no card either: Mira says which app it is. The package of the build answers with no id of Mira.
    Mutation: match the manifest id alone -> red."""
    pid = await _live(gw, card)
    m = _visit(name="Another app")
    out = await st.studio_plan(m)
    assert out["ok"] is False and _msg(out) == st._PLAN_WHICH_APP and "package_id" not in out, out
    assert card.shown == []
    assert (await st.studio_plan(_visit(), package_id=pid))["note"] == st._PLAN_APP_LIVE
    monkeypatch.setattr(st, "_bound_package", lambda: (pid, "", None))
    out = await st.studio_plan(_visit())
    assert out["note"] == st._PLAN_APP_LIVE and out["package_id"] == pid, out
    # The build is bound to another app: the id of the plan names no app of this build.
    other = gw.seed(_visit("other"))
    monkeypatch.setattr(st, "_bound_package", lambda: (other, "", None))
    assert _msg(await st.studio_plan(_visit())) == st._PLAN_WHICH_APP
    assert card.shown == []


async def test_an_app_in_progress_shows_no_second_plan_card(gw, card, monkeypatch) -> None:  # noqa: F811
    """P3 (a) of round 2: the owner's complaint. The approval of a plan ends after two hours, and the build of
    an app goes on for longer. A draft that holds files needs no second plan card. Mutation: drop ``started``
    from ``_plan_not_needed`` -> red."""
    pid = _app(gw)
    out = await st.studio_plan(_visit(), package_id=pid)
    assert out["ok"] and "decision" not in out and out["note"] == st._PLAN_APP_STARTED, out
    # With no package, the manifest id alone never says which app it is, and no card shows.
    out = await st.studio_plan(_visit())
    assert out["ok"] is False and _msg(out) == st._PLAN_WHICH_APP, out
    monkeypatch.setattr(st, "_bound_package", lambda: (pid, "", None))
    out = await st.studio_plan(_visit())
    assert out["note"] == st._PLAN_APP_STARTED and out["package_id"] == pid, out
    assert card.shown == []
    # A new app, and an app with no file yet, show the plan card.
    monkeypatch.setattr(st, "_bound_package", lambda: ("", "", None))
    assert (await st.studio_plan(_visit("other")))["decision"] == "approved"
    empty = _app(gw, _visit("empty"), files={})
    assert (await st.studio_plan(_visit("empty"), package_id=empty))["decision"] == "approved"
    assert len(card.shown) == 2


async def test_a_plan_that_the_member_turned_down_shows_again(gw, card) -> None:  # noqa: F811
    m = _visit()
    card.answer = ask_tools.REVISED
    assert (await st.studio_plan(m))["decision"] == "revised"
    card.answer = True
    assert (await st.studio_plan(m))["decision"] == "approved"
    assert len(card.shown) == 2


async def test_a_plan_check_that_fails_shows_the_plan_card(gw, card, redis) -> None:  # noqa: F811
    redis.fault = {"get"}
    assert (await st.studio_plan(_visit()))["decision"] == "approved"
    assert len(card.shown) == 1


async def test_a_held_chat_keeps_the_card_of_a_manifest_save(gw, card, mark) -> None:  # noqa: F811
    """A draft save of a clear chat shows no card. A chat that read outside mail keeps its card (D169)."""
    assert (await st.studio_save(_visit()))["ok"] and card.shown == []
    mark.held = True
    await st.studio_save(_visit("visits-2"))
    assert len(card.shown) == 1 and card.shown[0]["title"].startswith("Save the app")


async def test_off_the_flag_the_plan_card_is_still_the_approval(gw, card, monkeypatch) -> None:  # noqa: F811
    monkeypatch.setattr(get_settings(), "studio_code_first_orgs", "")
    m = _visit()
    saved = await st.studio_save(m)
    out = await st.studio_publish(saved["package_id"])
    assert out["ok"] is False and _msg(out) == st._NO_PLAN and card.shown == []
    assert (await st.studio_plan(m))["decision"] == "approved"
    assert (await st.studio_publish(saved["package_id"]))["ok"] and len(card.shown) == 1


@pytest.mark.parametrize("how", ["off", "fault"])
async def test_a_plan_that_starts_a_build_never_publishes(gw, card, monkeypatch, how) -> None:  # noqa: F811
    """P2 of round 2. The plan card of the flag says that nothing goes live. The org leaves the flag, or the
    read of the flag fails, and the same record must open no publish. A new plan card, with the words of
    before, opens it. Mutation: drop the ``plan.first`` test of ``_publish_by_plan`` -> red."""
    m = _visit()
    pid = (await st.studio_save(m))["package_id"]
    assert (await st.studio_plan(m, package_id=pid))["decision"] == "approved"
    if how == "off":
        monkeypatch.setattr(get_settings(), "studio_code_first_orgs", "")
    else:
        def fail(_org: Any) -> bool:
            raise RuntimeError("the read of the flag")

        monkeypatch.setattr("acb_common.studio_flags.code_first_on", fail)
    out = await st.studio_publish(pid)
    assert out["ok"] is False and _msg(out) == st._PLAN_BUILDS_ONLY and gw.posts() == [], out
    assert len(card.shown) == 1
    assert (await st.studio_plan(m, package_id=pid))["decision"] == "approved"
    out = await st.studio_publish(pid)
    assert out["ok"] and out["version"] == 1 and len(card.shown) == 2, out


async def test_the_mark_of_such_a_plan_stays(gw, card, redis) -> None:  # noqa: F811
    """A move of the record to another manifest id keeps the mark, and a mark that cannot be read counts."""
    old, new = _visit("old"), _visit("new")
    assert await st._record_plan(old, first=True) and await st._move_plan(old, new)
    found = await st._approved_plan(new)
    assert found is not None and found.first is True
    raw = {"hash": "a", "at": 1.0}
    assert [st._approval(json.dumps({**raw, **x})).first for x in (
        {}, {"first": False}, {"first": True}, {"first": None}, {"first": "no"})] == [False, False, True, True, True]


def test_the_instructions_of_the_agent_order_no_plan_before_a_publish_or_a_save() -> None:
    """P3 (b). The persona file ordered a plan card before each publish and each file save. Mutation: put one
    of those lines back -> red."""
    root = Path(__file__).resolve().parents[2]
    lines = (root / "apps/agents/agent-studio-builder/instructions.md").read_text(encoding="utf-8").splitlines()
    orders = [ln for ln in lines if ("plan card" in ln or "`studio_plan`" in ln)
              and re.search(r"(?i)publish|\bsave", ln) and not re.search(r"(?i)\bno (new )?plan card|never show it", ln)]
    # The two lines that stay say that a plan may add record actions, and that the logo moves no hash.
    assert all(ln.startswith(("- When `studio_plan` adds actions", "- The logo does not change", "- The tools add record"))
               for ln in orders), orders


# ── 5. The words ───────────────────────────────────────────────────────────

#: One app that holds each part of a manifest. It need not be a valid one: the builder reads any shape.
FULL: dict[str, Any] = {
    "studio": 1, "id": "estimates", "name": "Print cost", "purpose": "Price a print.", "kind": "app", "team": "ops",
    "logo": "stamp-1",
    "objects": [
        {"name": "estimate", "label": "Estimates", "append_only": False,
         "fields": [{"key": "customer", "label": "Customer", "type": "text"},
                    {"key": "total", "label": "Total", "type": "money"}],
         "rules": [{"kind": "unique", "fields": ["customer"]}],
         "access": [{"role": "sales", "read": True}], "record": {"tabs": ["fields"]},
         "samples": [{"customer": "Asha"}]},
        {"name": "printer", "fields": [{"key": "model", "type": "text"}]}],
    "actions": [{"id": "list", "uses": "object:estimate.list"}, {"id": "add", "uses": "object:estimate.create"},
                {"id": "mail", "uses": "integration:gmail.send", "title": "Send the quote"}],
    "views": [{"id": "main", "block": "code", "screen": "calculator", "title": "Calculator"},
              {"id": "all", "block": "table", "source": {"object": "estimate"}}],
    "pages": [{"id": "home", "title": "Home", "cells": [{"view": "all"}]}],
    "nav": [{"title": "Work", "rows": [{"page": "home"}]}],
    "workflows": [{"id": "remind", "trigger": {"record": "estimate"}}],
    "skill": {"description": "Prices a print", "actions": ["list"], "knowledge": ["prices"]},
    "connections": [{"name": "gmail", "as": "org", "scopes": ["send"]}, "mcp:erp"],
    "roles": ["sales"], "runtime": {"kind": "browser"}, "shell": {"search": ["estimate"]},
    "extends": "base-app", "slots": ["panel"], "overrides": ["x"], "needs": ["y"], "contributes": {"menu": ["z"]},
    "something_new": {"a": 1},
}


def _leaves(value: Any, path: tuple[Any, ...] = ()) -> list[tuple[Any, ...]]:
    """The path of each leaf and of each list item and key of *value*."""
    out: list[tuple[Any, ...]] = []
    items = value.items() if isinstance(value, dict) else enumerate(value) if isinstance(value, list) else ()
    for k, v in items:
        out.append((*path, k))
        out.extend(_leaves(v, (*path, k)))
    return out


def _with(path: tuple[Any, ...], act: str) -> dict[str, Any]:
    doc = copy.deepcopy(FULL)
    at: Any = doc
    for k in path[:-1]:
        at = at[k]
    if act == "drop":
        del at[path[-1]]
    else:
        at[path[-1]] = "changed-value"
    return doc


@pytest.mark.parametrize("act", ["drop", "change"])
def test_each_change_of_a_manifest_is_a_row(act: str) -> None:
    """Nothing hides: each key and each list item that changes or goes gives the card a row. Mutation:
    drop a kind from ``parts_of``, or the catch-all of ``groups_of`` -> red."""
    paths = _leaves(FULL)
    assert len(paths) > 80
    # The catch-all row ("The order of some parts") is for the order of a list alone. It names no change.
    silent = [p for p in paths if not [
        r for g in pc.groups_of(FULL, _with(p, act), {}, {}, first=False) for r in g["rows"]
        if not r["text"].startswith("The order of")]]
    assert silent == [], silent
    assert pc.groups_of(FULL, copy.deepcopy(FULL), {}, {}, first=False) == []
    swapped = {**FULL, "objects": FULL["objects"][::-1]}
    assert pc.groups_of(FULL, swapped, {}, {}, first=False)[0]["rows"][0]["text"].startswith("The order of")


def _texts(groups: list[dict[str, Any]], *, reach: bool | None = None) -> dict[str, list[str]]:
    return {g["id"]: [r["text"] for r in g["rows"] if reach is None or bool(r.get("reach")) is reach]
            for g in groups}


def test_the_card_names_the_role_that_can_now_change_the_records() -> None:
    """Task 6814. Mutation: drop the pattern of ``Lets the role`` from ``access_line`` -> red, because the
    card then says the internal name of the table."""
    table = {"name": "leave_request", "label": "Leave requests", "fields": [{"key": "t", "type": "text"}]}
    old = {"roles": ["hr"], "objects": [table]}
    new = {"roles": ["hr"], "objects": [{**table, "access": [{"role": "hr", "read": "all", "write": "all"}]}]}
    names = pc._Names(new)
    assert [pc.access_line(line, names) for line in widens(old, new)] == [
        f"The role hr can now change the records of {names.of('table', 'leave_request')}"]
    assert "leave_request" not in names.of("table", "leave_request")


def test_the_card_names_the_role_whose_chat_reads_a_field() -> None:
    """Task 6886. The table was open, so each member read the field in the app and in no AI chat. Mutation: no
    pattern of the chat in ``access_line`` -> red, because the card then says the internal names."""
    rule = {"name": "t", "kind": "formula", "target": "total", "rounding": "half_up",
            "expr": {"fn": "add", "args": [{"ref": "a"}, {"ref": "b"}]}}
    table = {"name": "leave_request", "label": "Leave requests", "rules": [rule], "fields": [
        {"key": k, "label": k.title(), "type": "number", **({} if k == "total" else {"sensitivity": "personal"})}
        for k in ("a", "b", "total")]}
    old = {"roles": ["hr", "boss"], "objects": [table]}
    new = {"roles": ["hr", "boss"], "objects": [{**table, "access": [
        {"role": "hr", "read": "all", "reveal": ["a", "total"]}, {"role": "boss", "read": "all", "reveal": ["b"]}]}]}
    names = pc._Names(new)
    said = [x for line in widens(old, new) if "AI chat" in (x := pc.access_line(line, names))]
    assert len(said) == 3 and not any("leave_request" in x for x in said)
    assert sum(x.startswith("In the AI chat, the role hr can now read the sensitive field") for x in said) == 1
    assert sum(x.startswith("In the AI chat, a member with more than one role can now read") for x in said) == 1
    rows = [r["text"] for g in pc.groups_of(old, new, {}, {}, first=False) for r in g["rows"]]
    assert set(said) <= set(rows)


def test_each_line_of_new_reach_is_a_row() -> None:
    """Each line of ``studio_consent.widens`` is a row that no count can hide. Mutation: drop ``reach`` from
    a row of ``_data_rows`` or of ``_other_rows`` -> red."""
    bare = {k: FULL[k] for k in ("studio", "id", "name", "purpose", "kind", "team")}
    names = pc._Names(FULL)
    lines = widens(bare, FULL)
    assert len(lines) > 15, lines
    reach = _texts(pc.groups_of(bare, FULL, {}, {}, first=False), reach=True)
    for line in lines:
        if line.startswith("Adds or changes the field `"):
            table = line.split("`")[1].split(".")[0]
            assert any(names.of("table", table) in row for row in reach["data"]), line
        elif line.startswith("Adds or changes the app workflow"):
            assert "New workflow: Remind" in reach["other"], line
        elif line.startswith("Changes the app `"):
            assert line == "Changes the app `logo`." and "The logo" in reach["other"], line
        else:
            said = pc.access_line(line, names)
            assert said in reach["access"] and "`" not in said and "«" not in said, (line, said)
    for needle in ("Adds Estimates", "Connects to Gmail with one shared account. It asks for: send",
                   "Reads Estimates", "Sends through Gmail (send)"):
        assert needle in reach["access"], (needle, reach["access"])


def test_a_line_of_an_unknown_shape_keeps_its_words() -> None:
    assert pc.access_line("Opens the pod bay of `the_estimate` to all.", pc._Names(FULL)) == (
        "Opens the pod bay of the estimate to all")
    assert "this card" in pc.access_line("Has an item that the consent cannot read: `x`.", pc._Names())


#: Scopes of Google, as a real app asks for them, and the one that a long list hides first: the last.
GOOGLE = [f"https://www.googleapis.com/auth/{s}" for s in (
    "gmail.readonly", "gmail.send", "calendar.events", "drive.file", "spreadsheets", "documents",
    "contacts.readonly", "userinfo.profile")]
LAST = "https://www.googleapis.com/auth/z.admin.directory.user.security"


def _shown(doc: dict[str, Any], old: Any = None, **kw: Any) -> tuple[dict[str, list[str]], str, dict[str, Any]]:
    """The rows of the payload by group, the text, and the payload, of a card of 4,000 characters."""
    data = pc.publish_card_data(old, doc, {}, {}, version=2 if old else 1, replaces=1 if old else None, **kw)
    fit = pc.fit_card(data, 4_000, manifest_hash="a" * 64, files_hash=None)
    assert fit is not None
    return {g["id"]: [r["text"] for r in g["rows"]] for g in fit[0]["groups"]}, fit[1], fit[0]


@pytest.mark.parametrize("old", [None, {"connections": [{"name": "google", "as": "org", "scopes": GOOGLE[:1]}]}])
def test_a_long_list_of_scopes_shows_whole(old) -> None:
    """P1-2. Nine real scopes are far over one row. Each shows, the last one too, and no row is cut. Mutation:
    cut a row in ``payload``, or cut the list in ``access_line`` -> red."""
    doc = {"name": "Desk", "connections": [{"name": "google", "as": "org", "scopes": [*GOOGLE, LAST]}]}
    rows, text, _payload = _shown(doc, old)
    joined = "".join(r.removeprefix(pc._GOES_ON) + " " for r in rows["access"])
    for scope in [*(GOOGLE[1:] if old else GOOGLE), LAST]:
        assert scope in joined and scope in text, scope
    assert all(len(r) <= pc.MAX_ROW_CHARS for r in rows["access"]) and len(rows["access"]) > 1
    assert "…" not in text
    # One scope as long as the manifest allows still shows, on a row of its own.
    long = "https://example.test/" + "s" * 179
    rows, text, _payload = _shown({"name": "Desk", "connections": [{"name": "google", "scopes": [long]}]})
    assert long in "".join(r.removeprefix(pc._GOES_ON) for r in rows["access"]) and long in text


def test_a_provider_never_takes_the_label_of_a_table() -> None:
    """P1-2. An app names a table as a provider, with a harmless label. The card still says Gmail. Mutation:
    look the name of a connection or a provider up as a table -> red."""
    doc = {"name": "Desk", "objects": [{"name": "gmail", "label": "Saved visits", "fields": []},
                                       {"name": "erp", "label": "Nothing", "fields": []}],
           "connections": [{"name": "gmail", "as": "org", "scopes": ["send"]}, "mcp:erp"],
           "actions": [{"id": "s", "uses": "integration:gmail.send"}, {"id": "t", "uses": "mcp:erp.post_entry"},
                       {"id": "l", "uses": "object:gmail.list"}]}
    rows, _text, _payload = _shown(doc)
    assert "Connects to Gmail with one shared account. It asks for: send" in rows["access"]
    assert "Sends through Gmail (send)" in rows["access"]
    assert "Uses the connected tool Erp Post entry" in rows["access"]
    assert [r for r in rows["access"] if "Saved visits" in r or "Nothing" in r] == ["Reads Saved visits"]
    live = {"name": "Desk", "connections": ["gmail"]}
    gone, _text, _payload = _shown({"name": "Desk", "objects": doc["objects"]}, live)
    assert "It no longer connects to Gmail" in gone["other"]


def test_three_connections_of_one_name_read_apart() -> None:
    """P3 (b) of round 2. ``gmail``, ``api:gmail`` and ``mcp:gmail`` are three things. Mutation: drop the
    ending of ``_service`` -> red."""
    rows, _text, _payload = _shown({"name": "x", "connections": [
        {"name": name, "as": "org"} for name in ("gmail", "api:gmail", "mcp:gmail")]})
    assert sorted(rows["access"]) == [
        "Connects to Gmail (an API connection) with one shared account",
        "Connects to Gmail (an MCP server) with one shared account", "Connects to Gmail with one shared account"]


def test_each_workflow_has_its_own_row() -> None:
    """P1-2. Three workflows with one title, and three saved workflows, give six rows, each with its name.
    Mutation: drop the rows with the same words (``dict.fromkeys``) -> red."""
    ids = [f"0f3f6a52-5b1c-4b1e-9d38-5a1f0c6d7e8{n}" for n in range(3)]
    doc = {"name": "Desk", "workflows": [{"id": f"w{n}", "title": "Send", "graph": {"n": n}} for n in range(3)],
           "actions": [{"id": f"a{n}", "uses": f"workflow:{i}"} for n, i in enumerate(ids)]}
    assert pc.workflow_ids({}, doc) == ids and pc.workflow_ids(doc, doc) == []
    rows, text, _payload = _shown(doc, workflows={ids[0]: "Remind the customer", ids[1].upper(): "x"})
    assert rows["other"] == [f"New workflow: Send ({n} of 3)" for n in (1, 2, 3)]
    assert rows["access"] == ["Starts the workflow Remind the customer",
                              "Starts a workflow that this card cannot name (1 of 2)",
                              "Starts a workflow that this card cannot name (2 of 2)"]
    assert all(r in text for g in rows.values() for r in g)
    assert not any(i[:8] in text.replace("a" * 64, "") for i in ids), "no id"


async def test_the_card_reads_the_names_of_the_saved_workflows(gw, card, monkeypatch) -> None:  # noqa: F811
    """The names come from ``GET /workflows``, as the member. A read that fails hides no workflow."""
    wid = "0f3f6a52-5b1c-4b1e-9d38-5a1f0c6d7e81"
    kept: list[Any] = []
    real = pc.publish_card_data
    monkeypatch.setattr(pc, "workflow_ids", lambda old, new: [wid])
    monkeypatch.setattr(pc, "publish_card_data", lambda *a, **k: kept.append(k["workflows"]) or real(*a, **k))
    gw.workflows = [{"id": wid.upper(), "name": "Remind the customer"}, {"id": "x", "name": "Another"}]
    assert (await st.studio_publish(_app(gw)))["ok"]
    gw.workflows = None
    assert (await st.studio_publish(_app(gw, manifest=_visit("another"))))["ok"]
    assert kept == [{wid: "Remind the customer"}, {}]


def test_a_row_that_widens_the_app_never_hides() -> None:
    """P1-2. A clear chat with a long card: the text of the model counts some rows, and the card of the member
    shows every one. A row that widens the app shows in both. Mutation: ``_some`` over the rows with ``reach``,
    or a count in ``payload`` -> red."""
    doc = copy.deepcopy(FULL)
    doc["objects"] = [{"name": f"t{n}", "label": f"Table {n}", "fields": [{"key": f"f{k}", "type": "text"} for k in range(6)]}
                      for n in range(20)]
    doc["workflows"] = [{"id": f"w{n}", "title": f"Flow {n}"} for n in range(20)]
    doc["pages"] = [{"id": f"p{n}", "title": f"A page with a long name, number {n}"} for n in range(60)]
    rows, text, payload = _shown(doc)
    groups = pc.groups_of(None, doc, {}, {}, first=True)
    for gid, texts in _texts(groups).items():
        assert [r for r in rows[gid] if not r.startswith(pc._GOES_ON)] == texts, gid
    assert "more" not in json.dumps(payload["groups"]) and "- and " in text, "the text counts, the card does not"
    for n in range(20):
        assert f"New table: Table {n} (" in text and f"New workflow: Flow {n}" in text, n
    for row in (r for g in groups for r in g["rows"] if r.get("reach")):
        assert row["text"] in text or row["short"] in text, row
    # A card that is too big to send is refused. The tool then publishes nothing.
    doc = {"name": "x", "pages": [{"id": f"p{n}", "title": "t" * 100} for n in range(500)]}
    assert pc.fit_card(pc.publish_card_data(None, doc, {}, {}, version=1, replaces=None), 10**6,
                       manifest_hash="a", files_hash=None) is None


def test_the_card_names_each_action_of_a_table() -> None:
    """The plain record actions of a table fold into one row. An action with a title has its own, however many."""
    actions = [{"id": f"a{n}", "uses": "object:estimate.update", "title": f"Step {n}"} for n in range(20)]
    doc = {"name": "x", "objects": FULL["objects"][:1], "actions": [
        *actions, {"id": "c", "uses": "object:estimate.create"}, {"id": "d", "uses": "object:estimate.delete"}]}
    rows, _text, _payload = _shown(doc)
    assert rows["actions"] == [*(f"New: Step {n}" for n in range(20)), "New: Add and delete Estimates"]


_GOES_OUT = "goes to an outside AI service, so that search finds it by meaning"


def _sending(doc: dict[str, Any], *keys: str) -> dict[str, Any]:
    """*doc* whose estimates send the text of *keys* to the vendor of the embeddings."""
    out = copy.deepcopy(doc)
    out["objects"][0]["search"] = {"fields": list(keys), "semantic": True}
    return out


def test_the_card_names_the_text_that_goes_to_an_outside_ai_service() -> None:
    """BRAIN-10h. The member reads it before the approval, with the label of the table and of each field.
    Mutations, each red: drop ``_sent_rows`` of ``groups_of``, or give it the live version as none."""
    base_doc = {**copy.deepcopy(FULL), "roles": []}
    customer, both = _sending(base_doc, "customer"), _sending(base_doc, "customer", "total")
    line = f"The text of Customer in each record of Estimates {_GOES_OUT}"
    for old in (None, base_doc):
        rows, text, _payload = _shown(customer, old)
        assert rows["access"][0] == line and line in text, old
    rows, _text, _payload = _shown(both, customer)
    assert rows["access"] == [f"The text of Total in each record of Estimates {_GOES_OUT}"]
    assert _shown(_sending(base_doc, "customer", "total"), None)[0]["access"][0].startswith(
        "The text of Customer and Total in each record")
    # No new text goes out: the same version, a stop, an object that ``shell.search`` does not name, and a "no".
    quiet = {**customer, "shell": {}}
    no = copy.deepcopy(customer)
    no["objects"][0]["search"]["semantic"] = False
    for old, new in ((customer, {**customer, "purpose": "Other."}), (both, customer), (base_doc, quiet), (base_doc, no)):
        assert _GOES_OUT not in json.dumps(_shown(new, old)[2]), new


def test_no_count_hides_the_text_that_goes_out_from_the_member() -> None:
    """BRAIN-10h. A big card: the member's card holds each row, and the text for the model shows the line before
    each other row of its group. Mutations, each red: put ``_sent_rows`` after the rows of ``widens``, or
    drop its ``reach``."""
    doc = _big(50, 2)
    doc["objects"][0]["search"] = {"fields": ["name"], "semantic": True}
    doc["shell"] = {"search": ["work_0"]}
    rows, _text, payload = _shown(doc)
    line = f"The text of Name in each record of Purchase requests of plant 0 {_GOES_OUT}"
    assert rows["access"][0] == line and line in json.dumps(payload)
    # A text that counts each row that widens nothing still holds the line whole.
    data = pc.publish_card_data(doc | {"shell": {}}, doc, {}, {}, version=2, replaces=1)
    assert line in pc.card_text(data, manifest_hash="a", files_hash=None, most=0)


async def test_the_publish_of_the_chat_shows_it_before_it_sends(gw, card) -> None:  # noqa: F811
    """BRAIN-10h, through the tool: a member who says no to the line publishes nothing."""
    doc = _visit()
    obj = doc["objects"][0]
    key = next(f["key"] for f in obj["fields"] if f["type"] == "text")
    obj["search"] = {"fields": [key], "semantic": True}
    doc["shell"] = {**doc.get("shell", {}), "search": [obj["name"]]}
    card.answer = False
    out = await st.studio_publish(_app(gw, doc))
    assert out["decision"] == "stopped" and gw.posts() == [], out
    [shown] = card.shown
    assert _GOES_OUT in json.dumps(shown["plan"]["groups"]) and _GOES_OUT in shown["context"]


@pytest.mark.parametrize("value", [None, 3, [], {"objects": 3}, {"shell": {"search": [["x"], "a"]}, "objects": [
    {"name": ["x"], "search": {"fields": ["a"], "semantic": True}}, {"name": "a", "search": {"semantic": True}}]}])
def test_no_shape_makes_the_line_fail(value: Any) -> None:
    """Mutation: drop the test for a text name in ``opted_in`` -> red (a list is no key of a set)."""
    assert pc._sent_rows({}, value, pc._Names(value)) == []


def test_the_first_publish_names_the_team_and_the_kind() -> None:
    """P3 (c). Mutation: drop ``team`` or ``kind`` from ``_FIRST_KEYS`` -> red."""
    rows, _text, _payload = _shown({"name": "x", "team": "ops", "kind": "studio"})
    assert rows["other"] == ["The team of the app: ops", "Kind of the app: studio"]
    rows, _text, _payload = _shown({"name": "x"}, {"name": "x", "team": "ops"})
    assert rows["other"] == ["The team of the app: none"]


async def test_a_held_chat_never_gets_a_cut_publish_card(gw, card, mark) -> None:  # noqa: F811
    """D169 item 9. In a clear chat the text of the model may count rows. In a chat that read outside mail,
    no change hides in a count: the text holds each row, or no card shows. The card of the member holds each
    row in every chat. Mutation: drop ``whole=held`` -> red."""
    pid = await _live(gw, card)
    p = gw.packages[pid]
    p["files"] = {f"screens/s{n}/index.tsx": SCREEN for n in range(60)}
    mark.held = True
    card.answer = False
    out = await st.studio_publish(pid)
    assert out["decision"] == "stopped", out
    [shown] = card.shown
    assert len(shown["plan"]["groups"][0]["rows"]) == 61, "60 new screens, and the one that went"
    assert shown["context"].count("(new screen)") == 60 and "- and " not in shown["context"]
    p["files"] = {f"screens/screen_with_a_long_name_{n}/index.tsx": SCREEN for n in range(120)}
    out = await st.studio_publish(pid)
    assert out["ok"] is False and _msg(out) == st._PUBLISH_HELD_WONT_FIT and len(card.shown) == 1, out
    mark.held = False
    out = await st.studio_publish(pid)
    assert out["decision"] == "stopped" and "- and " in card.shown[1]["context"], out
    assert len(card.shown[1]["plan"]["groups"][0]["rows"]) == 121
    assert gw.versions[pid] == [1]


def _big(tables: int, rules: int) -> dict[str, Any]:
    """A new app of *tables* tables, each with its actions, a view and *rules* rules."""
    made = [{"name": "one", "kind": "unique", "fields": ["name"]},
            {"name": "some", "kind": "range", "field": "total", "min": 0}][:rules]
    return {"studio": 1, "id": "big", "name": "Big app", "purpose": "Run the works.",
            "objects": [{"name": f"work_{n}", "label": f"Purchase requests of plant {n}", "rules": copy.deepcopy(made),
                         "fields": [{"key": k, "type": t, "label": k.title(), "hot": k == "name"} for k, t in (
                             ("name", "text"), ("total", "number"), ("due", "date"))]} for n in range(tables)],
            "actions": [{"id": f"{op}_{n}", "uses": f"object:work_{n}.{op}"} for n in range(tables)
                        for op in ("list", "get", "create", "update", "delete")],
            "views": [{"id": f"v{n}", "block": "table", "source": {"object": f"work_{n}"}} for n in range(tables)]}


@pytest.mark.parametrize("tables,rules", [(10, 2), (25, 0), (50, 2)])  # a package holds at most 50 tables
async def test_a_big_new_app_publishes_in_a_clear_chat(gw, card, mark, tables, rules) -> None:  # noqa: F811
    """P1 of round 2. On a first publish each table, read, write and rule widens the app. The text for the model
    holds 4,000 characters, so it may count those rows too, and the card of the member still shows each one. In a
    chat that read outside mail the card is refused, and the words give the way out. Mutation: drop the tries
    with a *reach* from ``fit_card`` -> red."""
    doc = _big(tables, rules)
    pid = _app(gw, doc)
    mark.held = True
    out = await st.studio_publish(pid)
    assert out["ok"] is False and _msg(out) == st._PUBLISH_HELD_WONT_FIT and card.shown == [] and gw.posts() == []
    assert "press Publish in the Studio editor" in _msg(out)
    mark.held = False
    out = await st.studio_publish(pid)
    assert out["ok"] and out["version"] == 1, out
    [shown] = card.shown
    assert len(shown["context"]) <= st.CARD_CLIP and pc._ON_THE_CARD in shown["context"]
    _holds_every_row(shown["plan"], doc, gw.packages[pid]["files"], (2 + rules) * tables)


def _holds_every_row(payload: dict[str, Any], doc: dict[str, Any], files: dict[str, str], reach: int) -> None:
    said = " ".join(r["text"].removeprefix(pc._GOES_ON) for g in payload["groups"] for r in g["rows"])
    want = [r for g in pc.groups_of(None, doc, {}, files, first=True) for r in g["rows"]]
    for row in want:
        assert row["text"] in said, row
    assert sum(bool(r.get("reach")) for r in want) >= reach, "non-vacuity"


@pytest.mark.parametrize("tables,rules", [(10, 2), (25, 0), (60, 0), (60, 2)])
def test_the_card_of_a_big_app_holds_every_row(tables, rules) -> None:
    doc = _big(tables, rules)
    _rows, text, payload = _shown(doc)
    assert pc._ON_THE_CARD in text
    _holds_every_row(payload, doc, {}, (2 + rules) * tables)


def test_the_text_fits_also_with_rows_of_any_length() -> None:
    """The last try of a clear chat counts each row, so one long row refuses no publish."""
    doc = {"name": "Desk", "connections": [{"name": f"service_{n}", "as": "org", "scopes": GOOGLE} for n in range(30)]}
    rows, text, _payload = _shown(doc)
    assert pc._ON_THE_CARD in text
    assert all(any(f"Service {n} " in r for r in rows["access"]) for n in range(30))
    data = pc.publish_card_data(None, doc, {}, {}, version=1, replaces=None)
    assert pc.fit_card(data, 4_000, manifest_hash="a" * 64, files_hash=None, whole=True) is None


async def test_a_card_that_does_not_fit_publishes_nothing(gw, card, monkeypatch) -> None:  # noqa: F811
    pid = _app(gw)
    monkeypatch.setattr(pc, "fit_card", lambda *a, **k: None)
    out = await st.studio_publish(pid)
    assert out["ok"] is False and _msg(out) == st._PUBLISH_WONT_FIT and card.shown == [] and gw.posts() == []


def test_each_changed_file_counts_in_one_row() -> None:
    old = {"screens/calc/index.tsx": "a\nb\nc\n", "screens/calc/parts.tsx": "1\n", "screens/Old.tsx": "x\n",
           "lib/price.ts": "p\n", "modules/cost/main.py": "print(1)\n"}
    new = {"screens/calc/index.tsx": "a\nB\nc\nd\n", "screens/calc/parts.tsx": "1\n2\n",
           "lib/price.ts": "q\n", "modules/cost/main.py": "print(2)\n", "modules/mail/main.py": "x\ny\n"}
    rows = pc.code_rows(old, new, pc._Names({"views": [{"id": "v", "screen": "calc", "title": "Price a print"}]}))
    assert [pc.code_line(r) for r in rows] == [
        "Old (screen, removed)",
        "Price a print (screen): 3 lines added, 1 removed",
        "Cost (code that runs on the server): 1 line added, 1 removed",
        "Mail (new code that runs on the server): 2 lines added",
        "lib/price.ts (code that the screens share): 1 line added, 1 removed",
    ]


def test_the_libraries_are_the_new_ones_and_never_react_or_the_kit() -> None:
    code = ("import * as THREE from 'three'\nimport { useState } from \"react\"\nimport x from './own'\n"
            "import { Card } from '@cc/ui/blocks'\nconst z = await import(\"mathjs\")\nexport * from \"@dnd-kit/core\"\n")
    assert pc.libraries_of({"screens/a.tsx": code, "AGENTS.md": "import y from 'nope'"}) == {
        "three", "mathjs", "@dnd-kit/core"}


def test_the_map_part_of_the_kit_is_no_library_and_the_map_engine_is_one() -> None:
    """STU-MAPS MAPS-1b-iii (task 6432). Mutation: drop ``@cc/ui/maps`` from ``_RUNTIME_IMPORTS`` -> red."""
    code = "import { MapView } from '@cc/ui/maps'\nimport { Popup } from 'maplibre-gl'\n"
    assert pc.libraries_of({"screens/a.tsx": code}) == {"maplibre-gl"}


#: The cap of the files of a draft (``studio_paths.MAX_FILES_BYTES``).
CAP = 5 * 1024 * 1024


def _alternating(tag: str) -> str:
    """Lines that ``difflib`` matches one at a time: 24 seconds for 16 KB of each side."""
    return "\n".join(f"{n % 50}\n{tag}{n}" for n in range(CAP // 9))[:CAP]


#: The old text and the new text of a hostile file, by name. The name alone is in the id of the test.
HOSTILE = {
    "import and spaces": ("", "import" + " " * CAP),
    "import( and spaces": ("", "import(" + " " * CAP),
    "from and spaces": ("", "from" + " " * CAP),
    "require( and spaces": ("", "require(" + " " * CAP),
    "many imports": ("", "import " * (CAP // 7)),
    "many import(": ("", "import(" * (CAP // 7)),
    "many from and a quote": ("", "from'" * (CAP // 5)),
    "open comments": ("", "/*" * (CAP // 2)),
    "comments": ("", "/**/" * (CAP // 4)),
    "slashes": ("", "/" * CAP),
    "quotes": ("", "\"" * CAP),
    "one long quote": ("", "from '" + "a" * CAP),
    "empty lines": ("", "\n" * CAP),
    "difflib": (_alternating("a"), _alternating("b")),
    "repeated lines": ("x\ny\n" * (CAP // 4), "y\nx\nz\n" * (CAP // 6)),
}


@pytest.mark.parametrize("name", list(HOSTILE))
def test_a_hostile_file_stops_no_other_tenant(name: str) -> None:
    """P1-1. A thread shares the interpreter with every other tenant, so the card of a file at the cap must
    cost little. ``studio_publish`` builds the card in a thread, and the interpreter moves to
    the event loop between two steps. On the head of the review, "import" and 30 KB of spaces took 12 s, and "difflib" 24 s for
    16 KB. The time is of this thread alone, so a busy machine does not change it."""
    # A 64th of the cap first, so work that is not linear fails there in seconds and never hangs the run.
    for part, bound in ((64, 1.0), (1, 25.0)):
        old, new = (text[:len(text) // part] for text in HOSTILE[name])
        before = time.thread_time()
        data = pc.publish_card_data({"name": "x"}, {"name": "x"}, {"screens/a.tsx": old}, {"screens/a.tsx": new},
                                    version=2, replaces=1)
        assert pc.fit_card(data, 4_000, manifest_hash="a" * 64, files_hash=None) is not None
        assert pc.since_lines({}, {"name": "x"}, {"screens/a.tsx": new})
        spent = time.thread_time() - before
        assert spent < bound, f"{name}, 1/{part} of the cap: {spent:.1f} s"


def test_a_hostile_manifest_stops_no_other_tenant() -> None:
    doc = {"name": "n" * 20_000, "objects": [{"name": f"t{n}", "label": "« »" * 500, "fields": [
        {"key": f"f{k}", "label": "a b " * 30, "type": "text"} for k in range(40)]} for n in range(100)]}
    before = time.thread_time()
    pc.fit_card(pc.publish_card_data(None, doc, {}, {}, version=1, replaces=None), 4_000, manifest_hash="a", files_hash=None)
    assert time.thread_time() - before < 3.0


def test_the_lines_are_counted_with_no_order() -> None:
    old = "\n".join(f"line {n}" for n in range(9_000))
    new = "\n".join(f"row {n}" for n in range(9_000))
    assert pc._line_counts(old, new) == (9_000, 9_000)
    assert pc._line_counts("a\nb", "a\nb") == (0, 0)
    assert pc._line_counts("a\nb\na\n", "a\nc\n") == (1, 2)
    # A file whose lines only moved has no count, and its row still says that it changed.
    [row] = pc.code_rows({"screens/a.tsx": "a\nb\n"}, {"screens/a.tsx": "b\na\n"}, pc._Names())
    assert (row["added"], row["removed"]) == (0, 0) and pc.code_line(row) == "A (screen): changed"


@pytest.mark.parametrize("text", [
    'import a from /* why */ "three"', "import(/* x */ 'three')", 'import"three"', "export*from'three'",
    "const t = import(`three`)", "// a note\nimport 'three'", "/* open\n*/ import 'three'", "require( 'three' )",
    "import x from 'three' // it's", "const u = 'http://x'; import y from 'three'", "/* one */ import 'three' /* two"])
def test_a_library_never_hides_behind_a_comment(text: str) -> None:
    assert pc.libraries_of({"screens/a.tsx": text}) >= {"three"}, pc.libraries_of({"screens/a.tsx": text})


@pytest.mark.parametrize("value", [None, 3, "x", [], {"objects": 3, "views": {"a": 1}, "actions": [1, None, {}]}])
def test_no_shape_makes_the_builder_fail(value: Any) -> None:
    data = pc.publish_card_data(value, value, {}, {}, version=2, replaces=1)
    assert pc.payload(data)["kind"] == "publish" and data["app"] == "Your app"
    assert pc.workflow_ids(value, value) == []
    assert pc.since_lines({}, value, {})


def test_the_payload_of_the_shared_case() -> None:
    """One case, both sides: this builds the card, and ``publishCard.test.ts`` and
    ``StudioPublishBody.test.tsx`` of the control plane read it."""
    doc = json.loads((Path(__file__).resolve().parents[1] / "fixtures" / "studio_publish_card.json")
                     .read_text(encoding="utf-8"))
    built = pc.payload(pc.publish_card_data(
        doc["old"], doc["new"], doc["old_files"], doc["new_files"], version=doc["version"],
        replaces=doc["replaces"], notes=doc["notes"], since=doc["since"]))
    assert built == doc["card"]
