"""Task 6728 (STU-EVAL-R5-F14b): an update that resends a blank that its field cannot hold, on a real database (R8).

Code: ``gateway/studio/objects_store.py`` ``_apply_write``. Its update branch calls
``acb_common.studio_fields.drop_unsaveable_blanks`` after ``_refuse_hidden_write`` and
``refuse_mark`` (task 6685, PR 4929). The hermetic twins are in ``test_studio_fields.py``:
``test_an_update_drops_a_resent_blank_that_the_field_cannot_hold`` (the helper and the order of
the calls) and ``test_the_ask_card_names_no_file_removal_for_a_resent_blank_on_an_update`` (the
approval card). A hidden key and a sensitive field keep the refusal of main. The hermetic tests
pin both, because this suite has no role map and no sensitivity flag.

**Why.** Round 5 of the Studio eval (task 6522): a Mira edit screen resends every field. A quote
with no email sent ``email: ""`` on each edit, and the store refused the edit after the member
approved the card.

**The rules.**

* An update that resends ``""`` for an optional email, phone or number field saves. The store
  keeps the value that it held: no value stays no value, and a stored email stays.
* The history row of that update names only the fields that changed.
* A text field takes ``""`` as a value, so an update can still clear a text.
* A required email keeps its refusal.

The store runs on a phase-4 promoted scratch database, as the non-privileged app role, so FORCE
RLS binds.

Run (a PRIVATE ladder database, one R8 suite at a time, because the ``promoted`` fixture drops
``<db>_h3rls``)::

    export TENANT_LADDER_DATABASE_URL=postgresql+psycopg://acb:acb@127.0.0.1:<port>/<private db>
    uv run pytest tests/unit/test_studio_update_blank_r8.py -v -rs

Without the database every test here SKIPS, and the run reads green. A skip is not a pass.

**The mutation (R7).** It ran on 2026-12-24 on a private database. The clean tree passes all 4
tests with 0 skips. M1: the update branch of ``_apply_write`` stops calling
``drop_unsaveable_blanks``. Three go red with a refused batch:
``test_r8_an_update_that_resends_blanks_saves_and_stores_no_value``,
``test_r8_a_resent_blank_keeps_a_stored_email`` and ``test_r8_an_update_can_still_clear_a_text``
(it also resends a blank email). ``test_r8_a_required_email_keeps_its_refusal`` stays green, as it
must.
"""

from __future__ import annotations

import asyncio
import json
import uuid
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common.db import tenant_session
from acb_common.studio_access import Viewer
from acb_common.studio_fields import FieldError
from gateway.studio import objects_store as store
from gateway.studio.objects_store import BatchError, Write
from sqlalchemy import text

from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

TAG = uuid.uuid4().hex[:8]
ANA = f"ana.{TAG}@stu6728.test"
_VIEWER = Viewer(ANA)

_QUOTE: list[dict[str, Any]] = [
    {"key": "title", "type": "text"},
    {"key": "email", "type": "email"},
    {"key": "phone", "type": "phone"},
    {"key": "amount", "type": "number"},
    {"key": "notes", "type": "text"},
]
_STRICT: list[dict[str, Any]] = [
    {"key": "title", "type": "text"},
    {"key": "email", "type": "email", "required": True},
]

_PACKAGE_INSERT = (
    "INSERT INTO apps (slug, name, owner_email, workspace_path, organization_id, "
    "format, manifest) VALUES (:s, 'stu6728', :oe, '', CAST(:org AS uuid), 'manifest', "
    "CAST(:manifest AS jsonb)) RETURNING id"
)
_PACKAGE_MANIFEST = json.dumps(
    {"studio": 1, "id": "stu6728", "name": "stu6728", "purpose": "The task 6728 R8 suite."})


@pytest.fixture
def world(promoted):  # noqa: F811
    p = promoted
    slug = f"stu6728-{TAG}-{uuid.uuid4().hex[:6]}"
    with p.admin_engine.begin() as c:
        pkg = str(c.execute(text(_PACKAGE_INSERT), {
            "s": slug, "oe": ANA, "org": p.org_a, "manifest": _PACKAGE_MANIFEST}).scalar_one())
    yield SimpleNamespace(p=p, a=p.org_a, pkg=pkg)
    with p.admin_engine.begin() as c:
        c.execute(text("DELETE FROM studio_objects WHERE package_id = CAST(:p AS uuid)"), {"p": pkg})
        c.execute(text("DELETE FROM apps WHERE id = CAST(:p AS uuid)"), {"p": pkg})


def _go(world: Any, fn: Any) -> Any:
    async def go() -> Any:
        async with tenant_engine_scope(world.p.app_url.render_as_string(hide_password=False)):
            return await fn()
    return asyncio.run(go())


async def _define(world: Any, name: str, fields: list[dict[str, Any]]) -> store.StudioObject:
    async with tenant_session(world.a) as db:
        made = await store.define_object(db, ANA, package_id=world.pkg, name=name, fields=fields)
    assert made is not None
    return made


async def _batch(world: Any, obj: store.StudioObject, writes: list[Write]) -> list[Any]:
    async with tenant_session(world.a) as db:
        return await store.apply_writes(db, ANA, package_id=obj.package_id, writes=writes, viewer=_VIEWER)


def _stored(world: Any, record_id: str) -> dict[str, Any]:
    """The data of the record as the database holds it, read as the owner role."""
    with world.p.admin_engine.connect() as c:
        return dict(c.execute(text("SELECT data FROM studio_records WHERE id = CAST(:r AS uuid)"),
                              {"r": record_id}).scalar_one())


def _changes(world: Any, record_id: str) -> list[tuple[str, list[str]]]:
    """Each history row of the record: its op and the keys that it names, oldest first."""
    with world.p.admin_engine.connect() as c:
        rows = c.execute(text("SELECT op, changes FROM studio_record_changes "
                              "WHERE record_id = CAST(:r AS uuid) ORDER BY id"), {"r": record_id}).all()
    return [(op, sorted(changes)) for op, changes in rows]


def test_r8_an_update_that_resends_blanks_saves_and_stores_no_value(world) -> None:
    """The round 5 case: a quote with no email, no phone and no amount. The edit screen sends all three as ``""``."""
    async def go() -> tuple[Any, Any]:
        obj = await _define(world, "quote", _QUOTE)
        made = (await _batch(world, obj, [Write("create", obj.id, data={"title": "Walk-in"})]))[0]
        moved = (await _batch(world, obj, [Write("update", obj.id, record_id=made.id, data={
            "title": "Walk-in, two lines", "email": "", "phone": "", "amount": ""})]))[0]
        return made, moved

    made, moved = _go(world, go)
    stored = _stored(world, str(made.id))
    assert stored.get("title") == "Walk-in, two lines"
    assert not {"email", "phone", "amount"} & set(stored), stored
    assert moved.data.get("title") == "Walk-in, two lines"
    assert _changes(world, str(made.id)) == [("create", ["title"]), ("update", ["title"])]


def test_r8_a_resent_blank_keeps_a_stored_email(world) -> None:
    """``""`` on an update is no change, never a clear: clearing a blanked email is task 6708."""
    async def go() -> Any:
        obj = await _define(world, "quote", _QUOTE)
        made = (await _batch(world, obj, [Write("create", obj.id, data={
            "title": "Kite", "email": "buyer@kite.test", "phone": "+919845012345"})]))[0]
        await _batch(world, obj, [Write("update", obj.id, record_id=made.id, data={
            "title": "Kite, revised", "email": "", "phone": ""})])
        return made

    made = _go(world, go)
    stored = _stored(world, str(made.id))
    assert stored.get("title") == "Kite, revised"
    assert stored.get("email") == "buyer@kite.test"
    assert stored.get("phone") == "+919845012345"
    assert _changes(world, str(made.id))[-1] == ("update", ["title"])


def test_r8_an_update_can_still_clear_a_text(world) -> None:
    """A text field holds ``""``, so the drop leaves it, and the update clears the notes."""
    async def go() -> Any:
        obj = await _define(world, "quote", _QUOTE)
        made = (await _batch(world, obj, [Write("create", obj.id, data={"title": "Kite", "notes": "call first"})]))[0]
        await _batch(world, obj, [Write("update", obj.id, record_id=made.id, data={"notes": "", "email": ""})])
        return made

    made = _go(world, go)
    assert _stored(world, str(made.id)).get("notes") == ""
    assert _changes(world, str(made.id))[-1] == ("update", ["notes"])


def test_r8_a_required_email_keeps_its_refusal(world) -> None:
    async def go() -> tuple[Any, Any]:
        obj = await _define(world, "contact", _STRICT)
        made = (await _batch(world, obj, [Write("create", obj.id, data={
            "title": "Kite", "email": "buyer@kite.test"})]))[0]
        with pytest.raises(BatchError) as exc:
            await _batch(world, obj, [Write("update", obj.id, record_id=made.id, data={"email": ""})])
        return made, exc.value.cause

    made, cause = _go(world, go)
    assert isinstance(cause, FieldError) and cause.field == "email"
    assert _stored(world, str(made.id)).get("email") == "buyer@kite.test"
