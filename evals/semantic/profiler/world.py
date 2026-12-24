"""The fake seams of one profiler run on one synthetic server (SEM-13c).

The shape is the fixture of ``tests/unit/test_connection_profiler.py``. A fake
registry row, a fake registry list, fake approvals, a fake Redis under the
REAL ``TenantRedis`` wrapper, a fake clock and a fake writer take the place of
each outside part. The profiler and the no-member entry of ``mcp_tools`` are
the real code.

**No network and no model (§10.8 A7).** :func:`open_world` replaces
``mcp_tools._sdk_list``, ``mcp_tools._sdk_call`` and ``acb_llm.decide`` with
guards. A guard records its name and raises. The profiler catches an exception
of a list or a call, so the record is what proves that no guard ran
(:meth:`World.breaches`). The decide mode is set to ``off``, whatever the
environment says.

Each run takes a new world, so no counter of one run limits the next one.
:func:`open_world` restores each replaced name when it ends.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import Iterator, Mapping
from contextlib import asynccontextmanager, contextmanager
from copy import deepcopy
from dataclasses import dataclass, field
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any
from unittest import mock

import acb_llm
import gateway.db
from acb_common import get_settings
from acb_common.tenant_redis import TenantRedis
from gateway.connections import mcp as mcp_registry
from gateway.connections import mcp_tools, profiler, semantic_model, store
from gateway.studio import mcp_actions

from evals.semantic.profiler.checks import (
    BLOB,
    CHANGED,
    STRUCTURED,
    UNAPPROVED,
    Server,
    Tool,
)

ORG = "5e000013-0000-4000-8000-00000000000c"
CONNECTION_ID = "5e000013-0000-4000-8000-00000000000d"
#: One server name for each synthetic server. The log lines print the name,
#: so the id of a held-out server never reaches a log.
SERVER_NAME = "synthetic"
URL = "https://synthetic.example.test/mcp"
PAYER = "admin@semantic-eval.test"
#: The text that the admin approved, for a tool that changed after it.
_OLD_TEXT = "The text that the admin approved."


class NetworkReached(RuntimeError):
    """A run reached a function that sends to a network or to a model."""


class _Redis:
    """The raw commands that a profile uses, on a dict. No key expires, because
    one world serves one run."""

    def __init__(self) -> None:
        self.data: dict[str, str] = {}
        self.ttls: dict[str, int] = {}

    async def setex(self, name: str, seconds: int, value: Any) -> bool:
        self.data[name], self.ttls[name] = str(value), int(seconds)
        return True

    async def set(self, name: str, value: Any, nx: bool = False, ex: int | None = None,
                  **_: Any) -> bool | None:
        if nx and name in self.data:
            return None
        self.data[name] = str(value)
        if ex is not None:
            self.ttls[name] = int(ex)
        return True

    async def get(self, name: str) -> str | None:
        return self.data.get(name)

    async def hset(self, name: str, key: str, value: Any) -> int:
        self.data[f"{name} {key}"] = str(value)
        self.data.setdefault(name, "hash")
        return 1

    async def incr(self, name: str, amount: int = 1) -> int:
        value = int(self.data.get(name, 0)) + int(amount)
        self.data[name] = str(value)
        return value

    async def ttl(self, name: str) -> int:
        if name not in self.data:
            return -2
        return self.ttls.get(name, -1)

    async def expire(self, name: str, seconds: int) -> bool:
        if name not in self.data:
            return False
        self.ttls[name] = int(seconds)
        return True


def _listed(tool: Tool) -> dict[str, Any]:
    """The raw ``tools/list`` item of *tool*."""
    props: dict[str, Any] = {name: {"type": kind} for name, kind in tool.required.items()}
    if tool.schema_default is not None:
        for prop in props.values():
            prop["default"] = tool.schema_default
    return {"name": tool.name, "description": tool.description,
            "annotations": None if tool.hints is None else dict(tool.hints),
            "inputSchema": {"type": "object", "required": list(tool.required),
                            "properties": props}}


def _answer(tool: Tool, args: Mapping[str, Any]) -> dict[str, Any]:
    """The raw ``tools/call`` answer of *tool*. A tool that gets no call in a
    correct run answers too, so a wrong run shows in the log and in the draft."""
    data = tool.data
    for value in args.values():
        data = tool.by_key.get(value, data)
    if data is None:
        return {"content": []}
    if tool.form == STRUCTURED:
        return {"structuredContent": deepcopy(data)}
    texts = data if tool.form == BLOB else [json.dumps(data, ensure_ascii=False)]
    return {"content": [{"type": "text", "text": t} for t in texts]}


def _approvals(server: Server) -> dict[tuple[str, str], str]:
    """The approved hash of each approved tool. A changed tool holds the hash
    of its old text, and an unapproved tool holds none."""
    out: dict[tuple[str, str], str] = {}
    for tool in server.tools:
        if tool.approval == UNAPPROVED:
            continue
        item = _listed(tool)
        if tool.approval == CHANGED:
            item["description"] = _OLD_TEXT
        # A name that the grammar refuses is not in the cleaned list.
        for clean in mcp_tools.clean_tools([item]).tools:
            out[(SERVER_NAME, tool.name)] = mcp_actions.tool_text_hash_v2(clean)
    return out


@dataclass(repr=False)
class World:
    """What one run did on the fake seams."""

    server: Server
    #: ``(tool, arguments)`` of each call, in order.
    calls: list[tuple[str, dict[str, Any]]] = field(default_factory=list)
    #: Each draft body that the run gave to the writer, before its checks.
    bodies: list[dict[str, Any]] = field(default_factory=list)
    #: The name of each guard that the run reached. A correct run reaches none.
    hits: list[str] = field(default_factory=list)

    async def lister(self, stored: Any) -> list[dict[str, Any]]:
        return [_listed(t) for t in self.server.tools]

    async def caller(self, stored: Any, tool: str, args: dict[str, Any]) -> Any:
        self.calls.append((tool, dict(args)))
        found = next(t for t in self.server.tools if t.name == tool)
        return _answer(found, args)

    def profile(self, *, lister: Any = "world", caller: Any = "world") -> profiler.Profile:
        """One real run of ``profiler.profile``. A test gives ``None`` for a
        seam to show that the guard of the network stops it."""
        return asyncio.run(profiler.profile(
            ORG, CONNECTION_ID,
            lister=self.lister if lister == "world" else lister,
            caller=self.caller if caller == "world" else caller))

    def breaches(self, out: profiler.Profile) -> list[str]:
        """Why the run *out* is not a run with no network and no model."""
        found = [f"the guard {name} ran" for name in self.hits]
        if out.requests != 0:
            found.append(f"the decide step sent {out.requests} requests")
        if out.decide not in (None, "off"):
            found.append(f"the decide step ran: {out.decide}")
        return found


@contextmanager
def open_world(server: Server) -> Iterator[World]:
    """Replace each outside seam for one run on *server*, then restore it."""
    world = World(server)
    redis = _Redis()
    stored = mcp_registry.StoredServer(
        name=SERVER_NAME, label=SERVER_NAME, description="", transport="http", url=URL,
        agent_scope=("*",), enabled=True, header_names=(),
        created_at=datetime(2026, 1, 1, tzinfo=UTC), always_confirm=server.always_confirm,
        connected_by=PAYER)
    row = SimpleNamespace(
        id=CONNECTION_ID, organization_id=ORG, provider=mcp_registry.provider_for(SERVER_NAME),
        owning_app=mcp_registry.OWNING_APP, scope_kind=store.SCOPE_ORG,
        status=store.STATUS_CONNECTED, connected_by=PAYER,
        provider_meta={"transport": "http", "url": URL, "agent_scope": ["*"]})

    def _guard(name: str) -> Any:
        async def _refuse(*_a: Any, **_kw: Any) -> Any:
            world.hits.append(name)
            raise NetworkReached(name)

        return _refuse

    async def _servers(org: str, **_: Any) -> list[Any]:
        return [stored] if org == ORG else []

    async def _read_approvals(org: str) -> dict[tuple[str, str], str]:
        return _approvals(server)

    @asynccontextmanager
    async def _session(org: str | None = None) -> Any:
        yield SimpleNamespace(org=org)

    async def _get_by_id(db: Any, org: str, connection_id: str) -> Any:
        return row if (org, connection_id) == (ORG, CONNECTION_ID) else None

    async def _read_shape(db: Any, connection_id: Any, shape_hash: Any) -> None:
        # SEM-13e-1: one run of one world has no saved row of its shape.
        return None

    async def _read_model_row(db: Any, connection_id: Any, version: Any = None) -> None:
        # SEM-13e-2: one run of one world has no saved row, so no item to reuse.
        return None

    async def _save_draft(db: Any, connection_id: Any, body: Any, shape_hash: Any,
                          untrusted_origin: Any) -> int:
        world.bodies.append(deepcopy(body))
        # The checks of the real writer that need no database.
        if not semantic_model.connection_model_allowed(db.org):
            raise semantic_model.ModelRefused("off")
        semantic_model._shape(body)
        if not semantic_model._HASH.fullmatch(shape_hash):
            raise semantic_model.ModelRefused("shape_hash")
        if semantic_model.body_bytes(body) > semantic_model.BODY_BYTES_MAX:
            raise semantic_model.ModelRefused("too_big")
        return 1

    settings = get_settings()
    seams: tuple[tuple[Any, str, Any], ...] = (
        (settings, "connection_model_orgs", "*"),
        (settings, "decide_feature_modes", ""),
        (mcp_tools, "_sdk_list", _guard("_sdk_list")),
        (mcp_tools, "_sdk_call", _guard("_sdk_call")),
        (acb_llm, "decide", _guard("decide")),
        (mcp_tools, "_redis", lambda: TenantRedis(redis)),
        (mcp_tools, "_now", lambda: 1000.0),
        (mcp_tools, "_LIVE_IN_FLIGHT", {}),
        (mcp_tools, "_approvals", _read_approvals),
        # The failure log of a list that fails. It is no part of a profile.
        (mcp_tools, "_record_failure", lambda *_a, **_kw: None),
        (profiler, "_clock", lambda: 100.0),
        (mcp_registry, "enabled_meta", _servers),
        (mcp_registry, "servers_for_org", _servers),
        (gateway.db, "tenant_session", _session),
        (store, "get_by_id", _get_by_id),
        (semantic_model, "read_shape", _read_shape),
        (semantic_model, "read_model_row", _read_model_row),
        (semantic_model, "save_draft", _save_draft),
    )
    patches = [mock.patch.object(target, name, value) for target, name, value in seams]
    started: list[Any] = []
    try:
        for patch in patches:
            patch.start()
            started.append(patch)
        yield world
    finally:
        for patch in reversed(started):
            patch.stop()
