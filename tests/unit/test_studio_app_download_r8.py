"""STU-CAP-2 slice B2 — a whole app pulled as one zip, on a real database (R8).

Spec: ``project-docs/specs/ai_studio.md`` §6.9, "B2, the pull" (task 7360). The
database-free half is ``test_mcp_edge_studio_app_download.py``.

**R8.** The world is that of ``test_studio_app_upload_r8``: the real edge app, real
tokens, branch 0 of the REAL gateway app and the Studio routes, as a
NON-privileged role under FORCE RLS.

**Done when (the spec).**

1. A full-size app is pulled, then pushed with no change, and the ``tree_sha`` is
   the same. The draft holds ``types/visit.ts``.
2. A draft that moved gives 409 and no bytes, and a new pull then works.
3. Another member, another organization, a revoked connection and a lost scope
   each get nothing.

The gate is ``TENANT_LADDER_DATABASE_URL``. A skip is not a pass. Run::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_studio_app_download_r8.py -v -rs

**The mutations (R7).** ``T`` is ``agent_edge/tools.py`` and ``D`` is
``agent_edge/studio_app_download.py``.

* P1. ``T`` ``studio_tree_zip``: leave out each file that ``zip_takes`` refuses.
  ``test_r8_a_full_app_*``.
* P2. ``D`` ``_serve``: drop the compare of ``tree_sha``. ``test_r8_a_draft_that_moved_*``.
* P3. The gateway ``_DRAFT_TREE_SQL``: drop the owner. ``test_r8_nobody_else_*``
  for the colleague. RLS still stops the other organization.
* P4. ``agent_tokens._CONNECTION_LIVE_SQL``: drop ``revoked_at``.
  ``test_r8_a_revoke_*``.
* P5. ``deps._claim_call``: drop the Studio scope check. ``test_r8_a_revoke_*``.
"""
from __future__ import annotations

import re
import time
from typing import Any

import httpx
import pytest

pytest.importorskip("sqlalchemy")

from acb_auth import studio_download_link as links
from acb_auth.access import invalidate as invalidate_access
from acb_common.app_release import read_zip
from acb_common.studio_limits import LIMITS
from acb_playbook.kit_zip import zip_takes
from agent_edge import app as edge_app_module
from agent_edge import studio_app_download, tools
from sqlalchemy import text

from tests.unit import test_mcp_edge_task_writes as tw
from tests.unit import test_mcp_edge_writes as w
from tests.unit import test_studio_app_upload_r8 as up
from tests.unit.test_mcp_edge_studio_app_upload import _named

pytestmark = w._DB_GATE

# The world, the gateway and the flags are those of the push.
live_app, redis_fake, world, live = up.live_app, up.redis_fake, up.world, up.live

LINK_RE = re.compile(r"mzl_[A-Za-z0-9_-]{136}")
KIT_FILE = "types/visit.ts"


async def _pull(world: Any, pid: str, who: str = "write") -> tuple[dict[str, Any], str]:
    out = await tw._mcp(world, who, "studio_pull", {"package_id": pid, "as_zip": True})
    assert out["isError"] is False, out
    found = LINK_RE.search(out["structuredContent"]["download"]["curl"])
    assert found
    return out["structuredContent"], found.group(0)


async def _open(world: Any, link: str) -> httpx.Response:
    async def go() -> httpx.Response:
        async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=edge_app_module.create_app()),
                base_url=w.ISSUER, timeout=120) as client:
            return await client.get(studio_app_download.PATH,
                                    headers={"authorization": f"Bearer {link}"})
    return await tw._in_scope(world, go)


def _forged(world: Any, who: str, pid: str, sha: str) -> str:
    """A link that the server would sign for *who*, for a draft of another."""
    org = world.org_b if who == "b" else world.org
    return links.new_link(w.KEY, links.AppLink(org, world.c[who], pid, sha), int(time.time()) + 60)


def _args(pid: str, base: str) -> dict[str, Any]:
    return {"package_id": pid, "base": base, "replace": True, "idempotency_key": up._key()}


async def test_r8_a_full_app_is_pulled_then_pushed_with_no_change(live):
    mid = up._id()
    first = await up._new(live, up._files(mid))
    pid = first["package_id"]
    whole = up._full(mid)
    # The cap counts the code, so the kit file takes its bytes from the large file.
    kit = "export type Visit = 1\n"
    whole["lib/big.ts"] = whole["lib/big.ts"][:-200]
    whole[KIT_FILE] = kit
    assert sum(len(t.encode()) for t in whole.values()) > LIMITS["browser"]["source_bytes"]
    saved = await up._run(live, "write", "studio_push", _args(pid, first["tree_sha"]), whole)
    assert saved.status_code == 200, saved.text

    made, link = await _pull(live, pid)
    assert made["tree_sha"] == saved.json()["tree_sha"] and made["package_id"] == pid
    assert made["zip_leaves_out"]["files"] == [KIT_FILE] and not zip_takes(KIT_FILE)
    got = await _open(live, link)
    assert got.status_code == 200, got.text[:500]
    pulled = {p: b.decode("utf-8") for p, b in read_zip(got.content).items()}
    assert pulled == {
        p: t["untrusted_text"] for p, t in (await up._pulled(live, pid))["files"].items()}
    assert pulled[KIT_FILE] == kit

    # The very bytes of the pull go back through the upload door.
    args = {**_args(pid, made["tree_sha"]), "zip": _named(got.content)}
    back = await up._send(live, await up._link(live, "write", "studio_push", args), got.content)
    assert back.status_code == 200, back.text
    assert back.json()["tree_sha"] == made["tree_sha"] and back.json()["removed"] == []


async def test_r8_a_draft_that_moved_gives_no_bytes(live):
    mid = up._id()
    first = await up._new(live, up._files(mid))
    pid = first["package_id"]
    _, link = await _pull(live, pid)
    assert (await _open(live, link)).status_code == 200
    moved = await up._run(live, "write", "studio_push", _args(pid, first["tree_sha"]),
                          up._files(mid, words="two"))
    assert moved.status_code == 200, moved.text
    stale = await _open(live, link)
    assert (stale.status_code, stale.json()) == (409, {"error": studio_app_download.TEXT_MOVED})
    made, again = await _pull(live, pid)
    assert made["tree_sha"] == moved.json()["tree_sha"]
    assert read_zip((await _open(live, again)).content)["AGENTS.md"] == b"# two\n"


@pytest.mark.parametrize("who", ["b", "colleague"])
async def test_r8_nobody_else_gets_a_link_or_a_byte(live, who):
    first = await up._new(live, up._files(up._id()))
    pid, sha = first["package_id"], first["tree_sha"]
    out = await tw._mcp(live, who, "studio_pull", {"package_id": pid, "as_zip": True})
    assert out["isError"] is True and w._text(out) == tools.TEXT_STUDIO_NOT_FOUND
    # A link that names the draft of another gives nothing either.
    r = await _open(live, _forged(live, who, pid, sha))
    assert (r.status_code, r.json()) == (404, {"error": tools.TEXT_STUDIO_NOT_FOUND})
    assert (await _open(live, _forged(live, "write", pid, sha))).status_code == 200


@pytest.mark.parametrize(("who", "sql"), [
    ("gone", "UPDATE agent_connection SET revoked_at = now() WHERE id = CAST(:c AS uuid)"),
    ("narrow", "UPDATE agent_connection SET scopes = ARRAY['projects:read']"
               " WHERE id = CAST(:c AS uuid)")])
async def test_r8_a_revoke_or_a_lost_scope_stops_the_link(live, who, sql):
    """Each one takes effect on a link that is out already."""
    first = await up._new(live, up._files(up._id()), who=who)
    _, link = await _pull(live, first["package_id"], who)
    assert (await _open(live, link)).status_code == 200
    with live.admin.begin() as c:
        c.execute(text("SELECT set_config('app.tenant_id', :t, true)"), {"t": live.org})
        assert c.execute(text(sql), {"c": live.c[who]}).rowcount == 1
    invalidate_access()
    r = await _open(live, link)
    assert r.status_code == 403 and set(r.json()) == {"error"}, r.text
