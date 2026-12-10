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
* The new reach is never cut: ``test_the_new_access_is_never_cut``. Mutation: empty ``NEVER_CUT`` -> red.
"""

from __future__ import annotations

import copy
import json
import re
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
        # Stopped and revised withdraw each earlier approval of the member.
        assert any(k.endswith(":withdrawn") for k in redis.data), redis.data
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
    again = await st.studio_plan({**m, "purpose": "A new purpose."}, package_id=pid)
    assert again["ok"] and "decision" not in again and again["note"] == st._PLAN_HELD_ALREADY, again
    assert (await st.studio_publish(pid))["version"] == 1
    assert [c["title"] for c in card.shown] == ["Build «Install visits»?", "Publish Install visits?"]
    # The update. Mira saves the manifest and the files, and asks for a plan out of habit.
    m2 = _visit(fields=[*base.FIELDS, {"key": "crew", "type": "text"}])
    out = await st.studio_save(m2, pid, saved["based_on"])
    assert out["ok"], out
    gw.packages[pid]["files"]["screens/visits/index.tsx"] += "// more\n"
    for kw in ({"package_id": pid}, {}):
        plan = await st.studio_plan(m2, **kw)
        assert plan["ok"] and "decision" not in plan and plan["note"] == st._PLAN_APP_LIVE, plan
    assert (await st.studio_publish(pid))["version"] == 2
    assert [c["title"] for c in card.shown][2:] == ["Publish version 2 of Install visits?"]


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


def test_each_line_of_new_reach_is_a_row() -> None:
    """Each line of ``studio_consent.widens`` is a row of "New access", or another row says it. Mutation:
    add a prefix to ``_SAID_ELSEWHERE`` -> red."""
    bare = {k: FULL[k] for k in ("studio", "id", "name", "purpose", "kind", "team")}
    names = pc._Names(FULL)
    lines = widens(bare, FULL)
    assert len(lines) > 15, lines
    groups = {g["id"]: [r["text"] for r in g["rows"]] for g in pc.groups_of(bare, FULL, {}, {}, first=False)}
    for line in lines:
        said = pc.access_line(line, names)
        if said is not None:
            assert said in groups["access"], (line, said)
            assert "`" not in said and "«" not in said
        elif line.startswith("Adds or changes the field `"):
            table = line.split("`")[1].split(".")[0]
            assert any(names.of("table", table) in row for row in groups["data"]), line
        elif line.startswith("Adds or changes the app workflow"):
            assert "New workflow: Remind" in groups["other"], line
        else:
            assert line.startswith("Changes the app `logo`") and "The logo" in groups["other"], line
    for needle in ("Adds Estimates", "Connects to Gmail with one shared account. It asks for: send",
                   "Reads Estimates", "Sends through Gmail (send)"):
        assert needle in groups["access"], (needle, groups["access"])


def test_a_line_of_an_unknown_shape_keeps_its_words() -> None:
    assert pc.access_line("Opens the pod bay of `estimate` to all.", pc._Names(FULL)) == (
        "Opens the pod bay of Estimates to all")
    assert "this card" in (pc.access_line("Has an item that the consent cannot read: `x`.", pc._Names()) or "")


def test_the_new_access_is_never_cut() -> None:
    doc = copy.deepcopy(FULL)
    doc["connections"] = [{"name": f"service_{n}", "as": "org"} for n in range(40)]
    doc["objects"] = [{"name": f"t{n}", "fields": [{"key": f"f{k}", "type": "text"} for k in range(15)]}
                      for n in range(40)]
    data = pc.publish_card_data(None, doc, {}, {}, version=1, replaces=None)
    fit = pc.fit_card(data, 4_000, manifest_hash="a" * 64, files_hash=None)
    assert fit is not None
    shown, text = fit
    by = {g["id"]: g for g in shown["groups"]}
    assert len(text) <= 4_000 and by["data"]["more"] > 0 and "more" in text
    assert by["access"]["more"] == 0
    assert all(f"service {n} with" in text for n in range(40))
    # A reach that does not fit refuses the card. The tool then publishes nothing.
    doc["connections"] = [{"name": f"service_{n}", "as": "org"} for n in range(400)]
    data = pc.publish_card_data(None, doc, {}, {}, version=1, replaces=None)
    assert pc.fit_card(data, 4_000, manifest_hash="a" * 64, files_hash=None) is None


async def test_a_held_chat_never_gets_a_cut_publish_card(gw, card, mark) -> None:  # noqa: F811
    """D169 item 9. In a clear chat a long list ends with a count. In a chat that read outside mail, no
    change hides in a count: the card shows each one, or no card shows. Mutation: drop ``whole=held`` -> red."""
    pid = await _live(gw, card)
    p = gw.packages[pid]
    p["files"] = {f"screens/s{n}/index.tsx": SCREEN for n in range(60)}
    mark.held = True
    card.answer = False
    out = await st.studio_publish(pid)
    assert out["decision"] == "stopped", out
    [shown] = card.shown
    code = shown["plan"]["groups"][0]
    assert code["more"] == 0 and len(code["rows"]) == 61, "60 new screens, and the one that went"
    p["files"] = {f"screens/screen_with_a_long_name_{n}/index.tsx": SCREEN for n in range(120)}
    out = await st.studio_publish(pid)
    assert out["ok"] is False and _msg(out) == st._PUBLISH_HELD_WONT_FIT and len(card.shown) == 1, out
    mark.held = False
    out = await st.studio_publish(pid)
    assert out["decision"] == "stopped" and card.shown[1]["plan"]["groups"][0]["more"] > 0, out
    assert gw.versions[pid] == [1]


async def test_a_card_that_does_not_fit_publishes_nothing(gw, card, monkeypatch) -> None:  # noqa: F811
    pid = _app(gw)
    monkeypatch.setattr(pc, "fit_card", lambda *a, **k: None)
    out = await st.studio_publish(pid)
    assert out["ok"] is False and _msg(out) == st._PKG_WONT_FIT and card.shown == [] and gw.posts() == []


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


def test_a_long_file_is_counted_in_a_bound() -> None:
    old = "\n".join(f"line {n}" for n in range(9_000))
    new = "\n".join(f"row {n}" for n in range(9_000))
    assert pc._line_counts(old, new) == (9_000, 9_000)
    assert pc._line_counts("a\nb", "a\nb") == (0, 0)


@pytest.mark.parametrize("value", [None, 3, "x", [], {"objects": 3, "views": {"a": 1}, "actions": [1, None, {}]}])
def test_no_shape_makes_the_builder_fail(value: Any) -> None:
    data = pc.publish_card_data(value, value, {}, {}, version=2, replaces=1)
    assert data["kind"] == "publish" and data["app"] == "Your app"
    assert pc.since_lines({}, value, {})


def test_the_payload_of_the_shared_case() -> None:
    """One case, both sides: this builds the card, and ``publishCard.test.ts`` and
    ``StudioPublishBody.test.tsx`` of the control plane read it."""
    doc = json.loads((Path(__file__).resolve().parents[1] / "fixtures" / "studio_publish_card.json")
                     .read_text(encoding="utf-8"))
    built = pc.fitted(pc.publish_card_data(
        doc["old"], doc["new"], doc["old_files"], doc["new_files"], version=doc["version"],
        replaces=doc["replaces"], notes=doc["notes"], since=doc["since"]))
    assert built == doc["card"]
