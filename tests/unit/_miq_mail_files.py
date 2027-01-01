"""Shared parts of the R8 tests of the stored file text (WS-MIQ MIQ-2 and
MIQ-3).

The rows go in through the admin engine of ``test_h3_rls_promotion_rehearsal``,
and the code under test runs as its role with no BYPASSRLS. The mail provider
is a fake. Every name and address is made up (R-MIQ-7).
"""
from __future__ import annotations

import json
import uuid
from contextlib import asynccontextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

import pymupdf
from acb_auth import UserContext, UserRole, build_access
from acb_common import get_settings
from acb_common.db import bind_tenant, release_tenant
from email_ingestion.providers.base import file_too_large
from gateway.jobs import worker
from gateway.routes.email.transport import attachment_texts as job
from gateway.routes.email.transport import attachments as att_mod
from sqlalchemy import text

from tests.unit._tenant_ladder import tenant_engine_scope

SUFFIX = "@miq2.test"


def pdf(pages: list[str]) -> bytes:
    """A PDF with one line of text on each page. An empty string is a page with
    no words, as a scan has."""
    doc = pymupdf.open()
    for line in pages:
        page = doc.new_page()
        if line:
            page.insert_text((72, 72), line)
    return doc.tobytes()


def seed(p: Any, sql: str, /, **params: Any) -> Any:
    with p.admin_engine.begin() as c:
        got = c.execute(text(sql), params)
        return got.scalar() if got.returns_rows else None


def account(p: Any, org: str, owner: str, *, provider: str = "microsoft",
            history: bool = False) -> str:
    now = datetime.now(UTC)
    return str(seed(
        p, "INSERT INTO email_accounts (user_id, provider, email_address, "
        "credentials_encrypted, organization_id, history_before, history_set_at) "
        "VALUES (:u, :p, :u, 'x', CAST(:o AS uuid), :hb, :hs) RETURNING id",
        u=owner, p=provider, o=org,
        hb=now - timedelta(hours=3) if history else None,
        hs=now - timedelta(days=1) if history else None))


def mail(p: Any, org: str, aid: str, *, age: timedelta | None = timedelta(hours=1),
         folder: str = "inbox") -> str:
    who = json.dumps({"name": "Acme", "email": "orders@acme.example"})
    return str(seed(
        p, "INSERT INTO email_messages (account_id, provider_message_id, thread_id, "
        "folder, from_address, to_addresses, subject, body_text, received_at, "
        "has_attachments, organization_id) VALUES (CAST(:a AS uuid), :p, :p, :f, "
        "CAST(:frm AS jsonb), '[]'::jsonb, 'Our order', 'See the file.', :r, true, "
        "CAST(:o AS uuid)) RETURNING id",
        a=aid, p=f"pm-{uuid.uuid4().hex[:12]}", f=folder, frm=who,
        r=None if age is None else datetime.now(UTC) - age, o=org))


def attach(p: Any, org: str, mid: str, name: str, *, mime: str = "application/pdf",
           size: int | None = 1000, pid: str | None = None) -> str:
    return str(seed(
        p, "INSERT INTO email_attachments (message_id, filename, mime_type, size_bytes, "
        "provider_attachment_id, organization_id) VALUES (CAST(:m AS uuid), :f, :t, :s, "
        ":p, CAST(:o AS uuid)) RETURNING id",
        m=mid, f=name, t=mime, s=size, p=pid or f"att-{uuid.uuid4().hex[:8]}", o=org))


def rows(p: Any, sql: str, /, **params: Any) -> list[Any]:
    with p.admin_engine.connect() as c:
        return list(c.execute(text(sql), params).fetchall())


def text_row(p: Any, attachment_id: str) -> Any:
    found = rows(p, "SELECT * FROM email_attachment_texts WHERE attachment_id = "
                 "CAST(:a AS uuid)", a=attachment_id)
    assert len(found) <= 1
    return found[0] if found else None


def live_jobs(p: Any, mid: str) -> list[Any]:
    return rows(p, "SELECT * FROM jobs WHERE kind = :k AND dedupe_key = :m "
                "AND state IN ('queued', 'running')", k=job.KIND, m=mid)


def user(owner: str, org: str) -> UserContext:
    return UserContext(email=owner, role=UserRole.EMPLOYEE, organization_id=org,
                       access=build_access(["feature:email"]))


@asynccontextmanager
async def as_app(p: Any, org: str):
    token = bind_tenant(org)
    try:
        async with tenant_engine_scope(p.app_url.render_as_string(hide_password=False)):
            yield
    finally:
        release_tenant(token)


def switches(monkeypatch: Any, *, orgs: str = "*", queue_on: bool = True) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "email_attachment_text_orgs", orgs, raising=False)
    monkeypatch.setattr(settings, "job_queue", queue_on, raising=False)


@dataclass
class Mailbox:
    """The fake provider: the bytes of each file by its name, or an error. It
    fails when a session is open across a call (R-MIQ-5)."""

    files: dict[str, Any] = field(default_factory=dict)
    calls: list[str] = field(default_factory=list)
    signed_in: bool = True
    dirty: bool = False
    #: True in a test that runs two writers at one time. Each check then reads the
    #: sessions of its own task, because a session of the other writer is no fault.
    together: bool = False
    _all: int = 0
    _own: ContextVar[int] = field(
        default_factory=lambda: ContextVar("own_sessions", default=0))

    @property
    def open_sessions(self) -> int:
        """The sessions of the counted modules that are open now, in all tasks.
        With ``together``, only the ones of THIS task and of the task that
        started it."""
        return self._own.get() if self.together else self._all

    @open_sessions.setter
    def open_sessions(self, count: int) -> None:
        step = count - self.open_sessions
        self._all += step
        self._own.set(self._own.get() + step)

    async def authenticate(self) -> bool:
        assert self.open_sessions == 0, "a session is open across the sign-in"
        return self.signed_in

    async def save_attachment(self, _mail: str, pid: str, out: Any, *, max_bytes: int) -> int:
        assert self.open_sessions == 0, "a session is open across the fetch"
        self.calls.append(pid)
        got = self.files[pid]
        if isinstance(got, BaseException):
            raise got
        if len(got) > max_bytes:
            raise file_too_large()
        return out.write(got)

    async def get_attachment(self, _mail: str, pid: str) -> bytes:
        assert self.open_sessions == 0, "a session is open across the fetch"
        self.calls.append(pid)
        got = self.files[pid]
        if isinstance(got, BaseException):
            raise got
        return got

    def credentials_dirty(self) -> bool:
        return self.dirty

    def export_credentials(self) -> dict[str, str]:
        self.dirty = False
        return {"refresh_token": "rotated"}


class Store:
    def encrypt(self, value: str) -> str:
        return "sealed:" + value


def mailbox(monkeypatch: Any, *, also: tuple[Any, ...] = (), **files: Any) -> Mailbox:
    """Put a fake provider behind the two loaders, and count each open session
    of the job, of the fetch and of the modules *also*."""
    box = Mailbox(files=files)

    async def _loader(_db: Any, _account: str, *_user: str) -> tuple[Any, Any, str]:
        return box, Store(), "x"

    monkeypatch.setattr(att_mod, "_provider_for_account_any", _loader)
    monkeypatch.setattr(att_mod, "_provider_for_account", _loader)
    for module in (job, att_mod, *also):
        real = module._tenant_session

        @asynccontextmanager
        async def _counted(*a: Any, _real: Any = real, **kw: Any):
            async with _real(*a, **kw) as db:
                box.open_sessions += 1
                try:
                    yield db
                finally:
                    box.open_sessions -= 1

        monkeypatch.setattr(module, "_tenant_session", _counted)
    return box


async def run_due(org: str, *, now: datetime | None = None) -> str | None:
    """Claim and run one due job of *org* through the real worker."""
    at = now or datetime.now(UTC) + timedelta(seconds=1)
    saved = dict(worker._HANDLERS)
    worker._HANDLERS.clear()
    job.register_jobs(replace=True)
    try:
        return await worker.run_one(org, at)
    finally:
        worker._HANDLERS.clear()
        worker._HANDLERS.update(saved)


def wipe(p: Any) -> None:
    with p.admin_engine.begin() as c:
        c.execute(text("DELETE FROM jobs WHERE kind = :k"), {"k": job.KIND})
        c.execute(text("DELETE FROM email_accounts WHERE user_id LIKE :s"),
                  {"s": f"%{SUFFIX}"})
