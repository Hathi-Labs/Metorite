"""STU-CF-R3 D on a real database: ``cc.files.upload`` of a custom screen (task 5549, R8).

Spec: ``project-docs/specs/ai_studio.md`` §14 Group R3, row R3-D. Code:
``gateway/routes/studio/screen_files.py`` over ``studio/files_store.py`` and
``invoke._do_object_write``. The hermetic half is
``test_studio_screen_files.py``.

The real route and the real serve route run on a phase-4 promoted scratch
database, as the non-privileged app role, so FORCE RLS binds. Each call binds
its org as the auth layer does. The world is the world of
``test_studio_record_files_r8.py``: Owen owns the app in org A and installs it
for ``ops`` (Ana and Ben). Zed is in org B. This file adds one plain
``object:invoice.update`` to the manifest of that world, because an upload
needs a declared update of its object.

Run (one R8 suite at a time, because the ``promoted`` fixture drops
``<db>_h3rls``)::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_studio_screen_files_r8.py -v -rs

Without the database every test here SKIPS, and the run reads green. A skip
is not a pass.

**Acceptance (R3-D).**

a. Owen uploads a PNG into the ``pdf`` field of an invoice. The file row and
   the field commit together. The row holds the live version, so the serve
   route gives the file to Ana, a viewer of the install.
b. A second upload replaces the first: ``drop_replaced`` deletes the older
   row of the field, and the serve route answers 404 for it.
c. A member of org B gets 404 for a record of org A, on the app of org A and
   on an app of org B. No file row is written in either org.
d. A refused update rolls the file back: no file row stays, and the field
   keeps its old file.
e. An install viewer gets 403 ``read_only``, and nothing is written.
f. With ``STUDIO_SCREEN_SDK_ORGS`` off the route is 404, and with no proof it
   is 403. Nothing is written, and no audit row is written.
g. The ``app_audit`` row holds ``surface: screen``, the file id, the size and
   the type, and no byte and no name of the file.
"""

from __future__ import annotations

import json
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_auth import direct_proof
from acb_common import get_settings
from acb_common.db import bind_tenant, release_tenant
from fastapi import HTTPException
from gateway.routes.studio import screen_files
from gateway.studio import objects_store
from sqlalchemy import text

from tests.unit import test_studio_record_files_r8 as rf
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

DIRECT_KEY = "r8-screen-files-key-" + "k" * 30
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00\xff\x80" * 40 + b"SECRET-R8-BYTES"
JPEG = b"\xff\xd8\xff\xe0" + bytes(range(256)) * 4
EXE = b"MZ\x90\x00" + b"\x00" * 64

_base_manifest = rf._manifest


def _with_update(mid: str, with_v2: bool = False) -> dict[str, Any]:
    """The manifest of the world, with one plain update of ``invoice``."""
    out = _base_manifest(mid, with_v2)
    out["actions"] = [*out["actions"], {"id": "edit_invoice", "uses": "object:invoice.update"}]
    return out


@pytest.fixture(autouse=True)
def _update_declared(monkeypatch):
    """Runs before the world, so the world creates the app with the update."""
    monkeypatch.setattr(rf, "_manifest", _with_update)


#: The world of D13b. The autouse fixture above runs first, so it holds the update.
world = rf.world


@pytest.fixture
def fworld(world, monkeypatch):
    monkeypatch.setattr(get_settings(), "studio_direct_key", DIRECT_KEY)
    monkeypatch.setattr(get_settings(), "studio_screen_sdk_orgs", "*")
    return world


def _path(pid: str) -> str:
    return f"/studio/apps/{pid}/screen/files"


class _Request:
    """The part of a request that the route reads: the proof, the query and
    the stream of the body."""

    def __init__(self, pid: str, email: str, query: dict[str, str], content: bytes,
                 signed: bool = True) -> None:
        self.method = "POST"
        self.url = SimpleNamespace(path=_path(pid))
        self.headers = {direct_proof.HEADER: direct_proof.sign(
            DIRECT_KEY, email, "POST", _path(pid))} if signed else {}
        self.query_params = dict(query)
        self._content = content

    async def stream(self) -> Any:
        yield self._content


async def _upload(org: str, email: str, pid: str, rid: str, content: bytes, *,
                  field: str = "pdf", name: str = "Scan.png",
                  signed: bool = True) -> tuple[int, Any]:
    """The real route, with *org* bound."""
    query = {"object": "invoice", "id": rid, "field": field, "name": name}
    request = _Request(pid, email, query, content, signed)
    token = bind_tenant(org)
    try:
        return 200, await screen_files.screen_files(pid, request=request,
                                                    user=rf._user(org, email))
    except HTTPException as exc:
        return exc.status_code, exc.detail
    finally:
        release_tenant(token)


def _files_of(w: Any, rid: str) -> list[tuple[str, int | None, str]]:
    rows = rf._admin(w, "SELECT id::text, app_version, mime FROM studio_record_files "
                        "WHERE record_id = CAST(:r AS uuid) ORDER BY created_at", r=rid)
    return [(str(r[0]), r[1], str(r[2])) for r in rows]


def _field(w: Any, rid: str) -> Any:
    row = rf._admin(w, "SELECT data FROM studio_records WHERE id = CAST(:r AS uuid)", r=rid)
    data = row[0][0]
    return (data if isinstance(data, dict) else json.loads(data)).get("pdf")


def _live(w: Any) -> int:
    row = rf._admin(w, "SELECT live_version FROM apps WHERE id = CAST(:p AS uuid)", p=w.pid)
    return int(row[0][0])


def _audits(w: Any) -> list[dict[str, Any]]:
    rows = rf._admin(w, "SELECT detail FROM app_audit WHERE app_id = CAST(:p AS uuid) "
                        "AND detail->>'op' = 'file' ORDER BY id", p=w.pid)
    return [r[0] if isinstance(r[0], dict) else json.loads(r[0]) for r in rows]


def test_r8_an_upload_commits_the_file_and_the_field_and_a_viewer_reads_it(fworld) -> None:
    w = fworld
    status, got = rf._run(w, lambda: _upload(w.a, rf.OWEN, w.pid, w.inv_rid, PNG))
    assert status == 200, got
    fid = got["file"]["id"]
    assert got == {"file": {"id": fid, "name": "Scan.png", "mime": "image/png",
                            "size_bytes": len(PNG)}}
    # The file row and the field, together. The older row of the field went.
    assert _files_of(w, w.inv_rid) == [(fid, _live(w), "image/png")]
    assert _field(w, w.inv_rid) == {"id": fid}
    # The row holds the live version, so a viewer of the install reads it.
    rf._ok(rf._run(w, lambda: rf._get(w.a, rf.ANA, w.pid, "invoice", w.inv_rid, fid)),
           PNG, "image/png")
    rf._ok(rf._run(w, lambda: rf._get(w.a, rf.OWEN, w.pid, "invoice", w.inv_rid, fid)),
           PNG, "image/png")
    row = _audits(w)[-1]
    assert (row["surface"], row["outcome"], row["file_id"], row["size_bytes"], row["mime"]) == (
        "screen", "ran", fid, len(PNG), "image/png")
    assert (row["record_id"], row["field"], row["action"], row["replaced"]) == (
        w.inv_rid, "pdf", "edit_invoice", 1)
    text = json.dumps(_audits(w))
    assert "SECRET-R8-BYTES" not in text and "Scan.png" not in text


def test_r8_a_second_upload_replaces_the_first(fworld) -> None:
    w = fworld
    first = rf._run(w, lambda: _upload(w.a, rf.OWEN, w.pid, w.inv_rid, PNG))
    assert first[0] == 200, first
    second = rf._run(w, lambda: _upload(w.a, rf.OWEN, w.pid, w.inv_rid, JPEG, name="b.jpg"))
    assert second[0] == 200, second
    one, two = first[1]["file"]["id"], second[1]["file"]["id"]
    assert _files_of(w, w.inv_rid) == [(two, _live(w), "image/jpeg")]
    assert _field(w, w.inv_rid) == {"id": two}
    status, _ = rf._run(w, lambda: rf._get(w.a, rf.ANA, w.pid, "invoice", w.inv_rid, one))
    assert status == 404
    rf._ok(rf._run(w, lambda: rf._get(w.a, rf.ANA, w.pid, "invoice", w.inv_rid, two)),
           JPEG, "image/jpeg")
    # A file of another record stays.
    assert len(_files_of(w, w.inv2_rid)) == 1


def test_r8_a_member_of_org_b_gets_404_for_a_record_of_org_a(fworld) -> None:
    w = fworld
    before = (_files_of(w, w.inv_rid), _field(w, w.inv_rid), rf._count_files(w))
    # The app of org A, called by a member of org B.
    status, got = rf._run(w, lambda: _upload(w.b, rf.ZED, w.pid, w.inv_rid, PNG))
    assert (status, got) == (404, "Not found")

    # An app of Zed in org B, with the record id of org A: FORCE RLS hides it.
    async def own_app() -> str:
        status, got = await rf._call("create_package", w.b, rf.ZED,
                                     payload=_with_update(f"d13b{rf.TAG}-zed"))
        assert status == 200, got
        return str(got["package"]["id"])

    zed_pid = rf._run(w, own_app)
    status, got = rf._run(w, lambda: _upload(w.b, rf.ZED, zed_pid, w.inv_rid, PNG))
    assert status == 404, got
    assert (_files_of(w, w.inv_rid), _field(w, w.inv_rid), rf._count_files(w)) == before
    rows = rf._admin(w, "SELECT count(*) FROM studio_record_files "
                        "WHERE organization_id = CAST(:o AS uuid)", o=w.b)
    assert rows[0][0] == 0


def test_r8_a_refused_update_leaves_no_file_row(fworld, monkeypatch) -> None:
    """The write of the field runs on the real database and then the store
    refuses the batch. The SAVEPOINT takes the file row with it."""
    w = fworld
    real = objects_store.apply_writes
    seen: list[int] = []

    async def _refused(db, actor, **kw):
        await real(db, actor, **kw)
        count = await db.execute(text(
            "SELECT count(*) FROM studio_record_files WHERE record_id = CAST(:r AS uuid)"),
            {"r": w.inv_rid})
        seen.append(int(count.scalar_one()))
        raise objects_store.BatchError(0, objects_store.AccessDenied("A rule refused it."))

    monkeypatch.setattr(objects_store, "apply_writes", _refused)
    before = (_files_of(w, w.inv_rid), _field(w, w.inv_rid))
    status, got = rf._run(w, lambda: _upload(w.a, rf.OWEN, w.pid, w.inv_rid, PNG))
    assert status == 422 and got["code"] == "access_denied", got
    # Inside the SAVEPOINT the new row was there, next to the old one.
    assert seen == [2]
    assert (_files_of(w, w.inv_rid), _field(w, w.inv_rid)) == before
    assert [r["outcome"] for r in _audits(w)] == ["refused"]
    assert "file_id" not in _audits(w)[0]


def test_r8_an_install_viewer_is_read_only(fworld) -> None:
    w = fworld
    before = (_files_of(w, w.inv_rid), _field(w, w.inv_rid))
    status, got = rf._run(w, lambda: _upload(w.a, rf.ANA, w.pid, w.inv_rid, PNG))
    assert status == 403 and got["code"] == "read_only", got
    assert (_files_of(w, w.inv_rid), _field(w, w.inv_rid)) == before
    assert [(r["reason"], r["viewer"], r["surface"]) for r in _audits(w)] == [
        ("read_only", True, "screen")]


def test_r8_the_flag_off_and_no_proof_write_nothing(fworld, monkeypatch) -> None:
    w = fworld
    before = rf._count_files(w)
    status, got = rf._run(w, lambda: _upload(w.a, rf.OWEN, w.pid, w.inv_rid, PNG,
                                             signed=False))
    assert status == 403 and got["code"] == "approval_required"
    monkeypatch.setattr(get_settings(), "studio_screen_sdk_orgs", "")
    status, got = rf._run(w, lambda: _upload(w.a, rf.OWEN, w.pid, w.inv_rid, PNG))
    assert (status, got) == (404, "Not found")
    assert rf._count_files(w) == before and _audits(w) == []


def test_r8_an_exe_named_png_writes_nothing(fworld) -> None:
    w = fworld
    before = (_files_of(w, w.inv_rid), _field(w, w.inv_rid))
    status, got = rf._run(w, lambda: _upload(w.a, rf.OWEN, w.pid, w.inv_rid, EXE,
                                             name="photo.png"))
    assert status == 422 and got["code"] == "file_type", got
    assert (_files_of(w, w.inv_rid), _field(w, w.inv_rid)) == before
