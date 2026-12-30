"""STU-MCP S5 (task 6734): ``studio_backups`` over the REAL routes on a real database (R8).

Spec: ``project-docs/specs/ai_studio.md`` section 6.9, "The chat". The hermetic twin is
``test_studio_backup_tool.py``. The REAL tool runs. Its HTTP client calls the REAL handlers of
``routes/studio/backups.py`` as a person with the org bound, as the app role, so FORCE RLS binds
each statement. The world is the one of the restore and of the prepared version.

Without the database every test here SKIPS, and the run reads green. A skip is not a pass.

**The mutations (R7).**

* M1. ``studio_tools._bkp_restore``: drop ``tree_sha`` of the body.
  ``test_r8_a_save_or_a_publish_behind_the_card_restores_nothing`` goes red.
* M2. ``backups._restore_opens``: read the reach at the live version, not at 0.
  ``test_r8_the_card_names_the_installs_that_move`` goes red.
* M4. ``data_backups.next_ends``: answer ``frozenset()``.
  ``test_r8_the_sixth_backup_asks_before_it_ends_the_oldest`` goes red.
* M3. ``studio_tools._bkp_card``: send for any decision.
  ``test_r8_a_card_that_is_not_approved_changes_nothing`` goes red.
* M5. ``deps._bind_request_actor``: drop the stamp.
  ``test_r8_a_restore_of_mira_names_mira_as_the_author`` goes red.
"""
from __future__ import annotations

import json
import re
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from fastapi.encoders import jsonable_encoder

pytest.importorskip("sqlalchemy")

from acb_auth import get_current_user
from acb_skills import ask_tools, egress
from acb_skills import studio_tools as st
from acb_skills.write_artifact import artifact_context_scope, bind_artifact_context
from fastapi import HTTPException, Request
from fastapi.responses import Response
from gateway.routes.studio import backups as routes
from gateway.routes.studio import packages
from gateway.studio import data_backups

from tests.unit import test_studio_data_backup_r8 as backup
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_studio_data_backup_r8 import _export, _update
from tests.unit.test_studio_data_backup_r8 import world as _backup_world  # noqa: F401
from tests.unit.test_studio_data_import_r8 import (  # noqa: F401
    _Body,
    _draft,
    _object,
    _total,
    world,
)
from tests.unit.test_studio_data_migrate_r8 import _ok, _publish, _state, connection  # noqa: F401
from tests.unit.test_studio_data_prepared_r8 import (  # noqa: F401
    _install,
    _installs,
    _live,
    _prepare,
    self_on,
)
from tests.unit.test_studio_data_restore_r8 import _DATA, _overwrite, _parts
from tests.unit.test_studio_file_upload_r8 import ANA, OWEN, ZED, _run
from tests.unit.test_studio_file_upload_r8 import world as _upload_world  # noqa: F401

pytestmark = _DB_GATE

GETS = {None: routes.get_backup, "prepared": routes.read_prepared}


def _signed_in(fn: Any, headers: dict[str, str]) -> Any:
    """*fn* after the REAL auth dependency, with the headers that the tool sent."""
    raw = [(k.lower().encode(), v.encode()) for k, v in headers.items()]

    async def call(**kw: Any) -> Any:
        found = await get_current_user(
            headers["X-User-Email"], None, headers["Authorization"],
            Request({"type": "http", "method": "POST", "path": "/", "query_string": b"",
                     "headers": raw}))
        assert found.email == headers["X-User-Email"]
        return await fn(**kw)
    return call


class _Dispatch:
    """An ``httpx.AsyncClient`` that calls the real handlers as a person."""

    def __init__(self, org: str) -> None:
        self.org, self.writes, self.signs_in = org, [], False

    async def __aenter__(self) -> _Dispatch:
        return self

    async def __aexit__(self, *a: Any) -> bool:
        return False

    async def request(self, method: str, url: str, headers: Any = None, json: Any = None):
        path = "/" + url.split("//", 1)[1].split("/", 1)[1]
        found = re.fullmatch(r"/studio/packages/([0-9a-f-]{36})(?:(/backups)(?:/([0-9a-f-]{36})(?:/(\w+))?)?)?", path)
        assert found, path
        pid, tail, bid, act = found.groups()
        kw: dict[str, Any] = {"package_id": pid, **({"backup_id": bid} if bid else {})}
        if method == "GET":
            fn = packages.get_package if tail is None else GETS[act] if bid else routes.list_backups
        else:
            self.writes.append((method, act))
            fn = ({"restore": routes.restore_backup, None: routes.delete_backup}[act] if bid
                  else routes.start_backup)
            if act:
                kw["request"] = _Body(json)
        if self.signs_in:
            fn = _signed_in(fn, headers)
        got = await backup._call(self.org, headers["X-User-Email"], fn, **kw)
        if isinstance(got, HTTPException):
            status, body = got.status_code, {"detail": got.detail}
        elif isinstance(got, Response):
            status, body = got.status_code, None
        else:
            status, body = 200, got
        return httpx.Response(status, json=jsonable_encoder(body), request=httpx.Request(method, "http://x"))


class _Card:
    """The one card. ``then`` runs while the card is open."""

    def __init__(self) -> None:
        self.answer: Any = True
        self.shown: list[str] = []
        self.then: Any = None

    async def __call__(self, title, detail="", context="", *rest, **kw):
        self.shown.append(str(context))
        if self.then is not None:
            await self.then()
        return self.answer


@pytest.fixture
def tool(world, monkeypatch):  # noqa: F811
    dispatch, card, me = _Dispatch(world.a), _Card(), {"email": OWEN}

    async def clear(ctx=None) -> bool:
        return False

    monkeypatch.setattr(egress, "write_must_show_card", clear)
    monkeypatch.setattr(egress, "chat_is_held", clear)
    monkeypatch.setattr(ask_tools, "request_confirmation", card)
    monkeypatch.setattr(ask_tools, "confirmation_channel_open", lambda: True)
    monkeypatch.setattr(st, "_current_user_email", lambda: me["email"])
    monkeypatch.setattr(st.httpx, "AsyncClient", lambda **_kw: dispatch)
    monkeypatch.setattr(st, "RESTORE_POLL_SECONDS", 0.2)
    with artifact_context_scope():
        bind_artifact_context(no_egress=False)
        yield SimpleNamespace(w=world, me=me, card=card, dispatch=dispatch)


def _call(tool: Any, act: str = "list", bid: str = "") -> Any:
    return st.studio_backups(package_id=tool.w.pid, act=act, backup_id=bid)


def _rows(out: dict[str, Any]) -> list[dict[str, Any]]:
    return json.loads("\n".join(out["backups"].split("\n")[1:-1]))


def test_r8_mira_lists_restores_undoes_and_deletes(tool) -> None:
    """The overwrite dropped a table and changed records. One card gives each row back."""
    async def go() -> Any:
        bid, before = await _overwrite(tool.w)
        after = _state(tool.w)
        listed = await _call(tool)
        done = await _call(tool, "restore", bid)
        back = _state(tool.w)
        undo = await _call(tool, "restore", done["undo_backup_id"])
        again = _state(tool.w)
        gone = await _call(tool, "delete", undo["undo_backup_id"])
        return bid, before, after, listed, done, back, undo, again, gone, await _call(tool)

    bid, before, after, listed, done, back, undo, again, gone, last = _run(tool.w, go)
    assert bid in [r["backup_id"] for r in _rows(listed)]
    assert done["ok"] is True and done["state"] == "done", done
    assert _parts(back, "records", "history") == _parts(before, "records", "history")
    assert undo["ok"] is True and _parts(again, "records") == _parts(after, "records")
    assert gone["ok"] is True, gone
    assert undo["undo_backup_id"] not in [r["backup_id"] for r in _rows(last)]
    assert len(tool.card.shown) == 3 and st._BKP_DRAFT in tool.card.shown[0]
    assert st._BKP_ENDS_UNDO in tool.card.shown[2]


def test_r8_a_restore_of_mira_names_mira_as_the_author(tool, monkeypatch) -> None:
    """LOG-2 (task 7214): the auth dependency binds the stamp for each route, so the
    draft revision of a restore names Mira, on behalf of the member. The page of the
    member sends no stamp, and then the member is the author."""
    monkeypatch.setenv("GATEWAY_INTERNAL_TOKEN", "log2-token")
    tool.dispatch.signs_in = True

    async def go() -> None:
        bid, _before = await _overwrite(tool.w)
        done = await _call(tool, "restore", bid)
        assert done["ok"] is True, done
        monkeypatch.setattr(st, "ACTOR_VIA", "")
        undo = await _call(tool, "restore", done["undo_backup_id"])
        assert undo["ok"] is True, undo

    _run(tool.w, go)
    rows = backup._admin(tool.w, "SELECT author_kind, author, on_behalf_of FROM "
                         "studio_draft_revisions WHERE app_id = CAST(:p AS uuid) "
                         "ORDER BY seq DESC LIMIT 2", p=tool.w.pid)
    assert [tuple(r) for r in rows] == [("member", OWEN, OWEN), ("mira", "mira", OWEN)]


def test_r8_mira_makes_a_backup_that_a_restore_can_use(tool) -> None:
    """S5b. The copy changes no app and no record, and it brings a changed record back."""
    async def go() -> Any:
        mark = _state(tool.w)
        made = await _call(tool, "make")
        now = _state(tool.w)
        await _update(tool.w, tool.w.r2, {"title": "Changed since"})
        changed = _state(tool.w)
        back = await _call(tool, "restore", made["backup_id"])
        return mark, made, now, changed, back, _state(tool.w), await _call(tool)

    mark, made, now, changed, back, end, listed = _run(tool.w, go)
    assert made["ok"] is True and made["state"] == "ready" and "decision" not in made, made
    assert _parts(now, *_DATA) == _parts(mark, *_DATA)
    assert made["backup_id"] in [r["backup_id"] for r in _rows(listed)]
    assert back["ok"] is True, back
    assert _parts(changed, "records") != _parts(mark, "records") == _parts(end, "records")
    assert len(tool.card.shown) == 1


def test_r8_the_sixth_backup_asks_before_it_ends_the_oldest(tool) -> None:
    async def go() -> Any:
        made = [await _call(tool, "make") for _ in range(data_backups.KEEP_UNUSED)]
        assert tool.card.shown == [] and all("replaced" not in m for m in made), made
        full = [r["backup_id"] for r in _rows(await _call(tool))]
        tool.card.answer = False
        no = await _call(tool, "make")
        kept = [r["backup_id"] for r in _rows(await _call(tool))]
        tool.card.answer = True
        yes = await _call(tool, "make")
        return made, full, no, kept, yes, [r["backup_id"] for r in _rows(await _call(tool))]

    made, full, no, kept, yes, left = _run(tool.w, go)
    assert no["ok"] is False and no["decision"] == "stopped" and kept == full
    assert yes["ok"] is True and yes["decision"] == "approved" and len(yes["replaced"]) == 1, yes
    assert set(left) == {yes["backup_id"], *full} - {made[0]["backup_id"]}
    assert len(tool.card.shown) == 2 and st._BKP_WHY_OLD in tool.card.shown[0]


def test_r8_a_kept_backup_does_not_count(tool) -> None:
    """A backup with a prepared version stays, also when a later publish hides that version from the
    list. Mutation: count the rows of the list in place of ``next_ends`` -> red."""
    async def go() -> Any:
        await _install(tool.w, "org")
        old: dict[str, Any] = {}
        await _draft(tool.w, old.update)
        kept, _sha, got = await _prepare(tool.w)
        assert _ok(got)["state"] == "prepared"

        def again(doc: dict[str, Any]) -> None:
            """The draft of before the migration, with a new label. Its publish needs no migration."""
            doc.clear()
            doc.update(old)
            _object(doc, "invoice").update(label="Invoices of now")

        sha = await _draft(tool.w, again)
        _ok(await _publish(tool.w, sha, None, agent=False))
        for _ in range(data_backups.KEEP_UNUSED):
            assert (await _call(tool, "make"))["ok"] is True
        return kept, _rows(await _call(tool))

    kept, rows = _run(tool.w, go)
    row = next(r for r in rows if r["backup_id"] == kept)
    assert "prepared_version" not in row and tool.card.shown == []
    assert len(rows) == data_backups.KEEP_UNUSED + 1


@pytest.mark.parametrize("act", ["restore", "delete"])
def test_r8_a_card_that_is_not_approved_changes_nothing(tool, act) -> None:
    async def go() -> Any:
        bid, _ = await _overwrite(tool.w)
        tool.card.answer = False
        mark = _state(tool.w)
        out = await _call(tool, act, bid)
        return bid, mark, out, _state(tool.w), await _call(tool)

    bid, mark, out, now, listed = _run(tool.w, go)
    assert out["ok"] is False and out["decision"] == "stopped" and now == mark
    assert bid in [r["backup_id"] for r in _rows(listed)] and tool.dispatch.writes == []


@pytest.mark.parametrize("what", ["save", "publish"])
def test_r8_a_save_or_a_publish_behind_the_card_restores_nothing(tool, what) -> None:
    async def go() -> Any:
        bid, _ = await _overwrite(tool.w)

        async def behind() -> None:
            sha = await _draft(tool.w, lambda d: _object(d, "invoice").update(label="Bills"))
            if what == "publish":
                _ok(await _publish(tool.w, sha, None))
        tool.card.then = behind
        mark = _parts(_state(tool.w), "records", "history")
        return mark, await _call(tool, "restore", bid), _parts(_state(tool.w), "records", "history")

    mark, out, now = _run(tool.w, go)
    assert out["ok"] is False and out["code"] == ("draft_changed" if what == "save" else "app_changed"), out
    assert now == mark


def test_r8_the_card_names_the_installs_that_move(tool) -> None:
    async def go() -> Any:
        await _install(tool.w, "org")
        bid = (await _export(tool.w))["backup_id"]
        # The version of the backup is still live, so no install moves.
        tool.card.answer = False
        await _call(tool, "restore", bid)
        sha = await _draft(tool.w, lambda d: _object(d, "invoice").update(label="Bills"))
        _ok(await _publish(tool.w, sha, None, agent=False))
        await _install(tool.w, "org")
        tool.card.answer = True
        return await _call(tool, "restore", bid), _installs(tool.w), _live(tool.w)

    done, installs, now = _run(tool.w, go)
    first, second = tool.card.shown
    line = "The app of the whole organization goes back to this version too."
    assert line not in first and st._BKP_DRAFT not in first
    assert line in second and st._BKP_DRAFT in second
    assert done["ok"] is True, done
    assert installs == {"org": now} and done["live_version"] == now


def test_r8_mira_reads_a_prepared_version_and_publishes_nothing(tool) -> None:
    async def go() -> Any:
        await _install(tool.w, "org")
        bid, _sha, got = await _prepare(tool.w)
        mark = _state(tool.w)
        return _ok(got), await _call(tool, "prepared", bid), await _call(tool), mark, _state(tool.w)

    waits, out, listed, mark, now = _run(tool.w, go)
    assert out["can_publish"] is True
    assert waits["state"] == "prepared" and out["ok"] is True, out
    assert out["version"] > out["live_version"] == _live(tool.w) and now == mark
    assert [r["prepared_version"] for r in _rows(listed) if "prepared_version" in r] == [out["version"]]
    assert tool.card.shown == [] and tool.dispatch.writes == []


def test_r8_a_restore_to_the_live_version_gives_the_waiting_version_its_data_back(tool) -> None:
    """Mutation: drop ``if made`` of ``ends_prepared`` -> red, because the card then says that the
    version ends."""
    async def go() -> Any:
        await _install(tool.w, "org")
        bid, _sha, got = await _prepare(tool.w)
        assert _ok(got)["state"] == "prepared"
        await _update(tool.w, tool.w.r2, {"title": "Changed since"})
        stale = await _call(tool, "prepared", bid)
        done = await _call(tool, "restore", bid)
        return stale, done, await _call(tool, "prepared", bid)

    stale, done, fresh = _run(tool.w, go)
    assert stale["data_changed"] is True and stale["can_publish"] is False
    assert done["ok"] is True, done
    assert "waits for your Publish" not in tool.card.shown[0]
    assert fresh["data_changed"] is False and fresh["can_publish"] is True


def test_r8_a_restore_says_that_it_ends_a_version_that_waits(tool) -> None:
    """Mutation: answer ``ends_prepared`` as ``[]`` -> red. The backup is of an older version, so the
    restore makes a version above the one that waits."""
    async def go() -> Any:
        await _install(tool.w, "org")
        older = (await _export(tool.w))["backup_id"]
        sha = await _draft(tool.w, lambda d: _object(d, "invoice").update(label="Invoices of now"))
        _ok(await _publish(tool.w, sha, None, agent=False))
        await _install(tool.w, "org")
        bid, _sha, got = await _prepare(tool.w)
        assert _ok(got)["state"] == "prepared"
        waits = got["version"]["version"]
        done = await _call(tool, "restore", older)
        assert done["ok"] is True, done
        await _call(tool, "restore", done["undo_backup_id"])
        gone = await _call(tool, "prepared", bid)
        await _call(tool, "delete", bid)
        return waits, done, gone

    waits, done, gone = _run(tool.w, go)
    first, undo, delete = tool.card.shown
    assert done["ok"] is True, done
    assert st._BKP_RESTORE_ENDS.format(n=waits) in first and "waits for your Publish" not in undo
    assert gone["ok"] is False and gone["errors"][0]["message"] == st._BKP_OLD_WAIT, gone
    assert "waits on this backup" not in delete


def test_r8_another_member_and_another_org_read_the_same_nothing(tool) -> None:
    async def go() -> Any:
        bid = (await _export(tool.w))["backup_id"]
        mark, out = _state(tool.w), []
        for email, org in ((ANA, tool.w.a), (ZED, tool.w.b)):
            tool.me["email"], tool.dispatch.org = email, org
            out += [await _call(tool, act, "" if act in ("list", "make") else bid) for act in st.BACKUP_ACTS]
        return mark, out, _state(tool.w)

    mark, out, now = _run(tool.w, go)
    assert {o["status"] for o in out} == {404} and tool.card.shown == [] and now == mark
    assert len({o["errors"][0]["message"] for o in out[:4] + out[5:9]}) == 1


def test_the_parts_that_a_restore_makes_equal_are_known() -> None:
    assert {"records", "history"} <= set(_DATA)
