"""A pasted reference to a mail attachment, on a real database (task 5785, R8).

The composer copies an attachment as a reference (its id) and pastes it into a
draft. The gateway reads the bytes with ``owned_attachment_files``, which calls
``_fetch_owned_attachment``, the ONE owned fetch of the download route. So the
ownership SQL runs for real here, as the non-privileged role with FORCE RLS.

R7, each with the mutation that turns it red:

* ``test_the_members_own_attachment_is_attached`` — break the owner join.
* ``test_an_attachment_of_another_member_is_refused`` — drop the mailbox
  predicate of the ownership query.
* ``test_an_attachment_of_another_tenant_is_refused`` — the role bypasses no
  RLS, so only the policy and the owner join stand between the tenants.
* ``test_the_bytes_cap_of_the_attach_button_applies`` — drop the total check.

Run (real Postgres)::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_email_attachment_refs_r8.py -v -rs
"""
from __future__ import annotations

import contextlib
import types

import pytest

pytest.importorskip("sqlalchemy")

from acb_common.db import bind_tenant, release_tenant
from fastapi import HTTPException
from gateway.routes.email.automation import held_card as hc
from gateway.routes.email.transport import attachments as att

from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_held_send_files_r8 import _World  # noqa: F401
from tests.unit.test_held_send_files_r8 import world  # noqa: F401  (fixture)
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE


class _Provider:
    def __init__(self, size: int) -> None:
        self.size = size

    async def get_attachment(self, message_id: str, attachment_id: str) -> bytes:
        return b"x" * self.size


@pytest.fixture()
def provider(monkeypatch):
    state = {"size": 10}

    @contextlib.asynccontextmanager
    async def fake_session(db, owner, account_id=None, **kw):
        yield types.SimpleNamespace(provider=_Provider(state["size"]))

    monkeypatch.setattr(att, "provider_session", fake_session)
    return state


async def _files(w, ids: list[str], *, who: str | None = None, org: str | None = None):
    p = w.p
    org = org or p.org_b
    user = types.SimpleNamespace(email=who or w.a, organization_id=org)
    token = bind_tenant(org)
    try:
        async with (tenant_engine_scope(p.app_url.render_as_string(hide_password=False)),
                    hc._tenant_session() as db):
            return await att.owned_attachment_files(db, user, ids)
    finally:
        release_tenant(token)


async def test_the_members_own_attachment_is_attached(world, provider) -> None:
    got = await _files(world, [world.file["a"], world.file["a"]])
    assert [(f["filename"], f["mime_type"], len(f["content"])) for f in got] == [
        ("a.pdf", "application/pdf", 10)]


async def test_an_attachment_of_another_member_is_refused(world, provider) -> None:
    with pytest.raises(HTTPException) as e:
        await _files(world, [world.file["a"], world.file["b"]])
    assert e.value.status_code == 404


async def test_an_attachment_of_another_tenant_is_refused(world, provider) -> None:
    with pytest.raises(HTTPException) as e:
        await _files(world, [world.file["c"]])
    assert e.value.status_code == 404
    with pytest.raises(HTTPException) as e2:
        await _files(world, [world.file["c"]], who=world.c)
    assert e2.value.status_code == 404


async def test_the_bytes_cap_of_the_attach_button_applies(world, provider) -> None:
    provider["size"] = att.MAX_REFERENCED_BYTES - 1
    one = await _files(world, [world.file["a"]])
    assert len(one) == 1
    # Two files of 7.5 MB less one byte each pass the stored size (2048) and
    # meet the total cap.
    with pytest.raises(HTTPException) as e:
        await _files(world, [world.file["a"], world.file["a2"]])
    assert e.value.status_code == 413


async def test_no_ids_read_nothing(world, provider) -> None:
    assert await _files(world, []) == []
    assert await _files(world, None) == []
