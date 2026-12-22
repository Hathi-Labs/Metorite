"""The profile of an API connection, from its template alone (WS-SEM SEM-18b-1,
task 6384).

Spec: ``project-docs/specs/semantic_model.md`` §10.15 (D-18b-1 to D-18b-7)
and ``datasets.md`` §6.1. Dark behind ``CONNECTION_MODEL_ORGS``.

``profiler.profile`` calls :func:`profile_api` for a row that is not a cloud
MCP row, after its flag check. This module builds the draft of the model
from the projections of the template. **No request leaves the box.** It
runs no decide step and no map step, so the ``ai`` section stays ``{}``
and the run spends no credit (D-18b-1).

**The body (§10.15.2).** One ``code`` entity for each class A op with a
projection, with ``key`` equal to ``Projection.items``. Two ops with the
same ``items`` give one entity. One ``code`` field for each projected field
of that op, in the order of ``Projection.fields``. A later op of the same
entity adds only the names that are new. The type of a field is the column
type of ``datasets/fetch.columns_of`` (D-18b-3), never a word of
``profiler.TYPE_WORDS``. The body holds no figure and no join.

**The keys are verbatim (D-18b-2).** ``datasets/fetch.with_refs`` compares
the two strings exactly, so the body never calls ``profiler.normalise_key``.
An item whose key fails ``catalogue.connection_key_problem`` stays out. When
an entity key fails, each field of that entity stays out too. The run logs
the count of the items that stay out, and never a name.

**The entry (D-18b-4).** In ONE ``tenant_session(org)``: the row of
``integrations`` by its id, with the provider ``api:<template id>``, the org
scope and a status of ``SERVED_STATUSES`` (equal to
``api_org_read.SERVED_STATUSES``). Then the template,
through ``api_org_templates.load``. Then ``connect.ops_approved``. Each
other case is ``refused:connection``, and no row is written. A template
with no projected class A op ends ``empty``.

**The hash (D-18b-5).** ``profiler.shape_hash`` over the template id, the
``ops_hash`` and the entities with their field keys and types. A saved row
of the hash, in any state, ends the run ``same`` (``read_shape``), and the
run writes no row.

**The trust mark (D-18b-7).** The draft of a T1 template saves with
``untrusted_origin`` False. The draft of an org template saves with True
(``api.is_first_party``).

**Tenancy (R5).** *org* comes from the job, never from request input. The
module reads no credential and sends nothing. It imports no egress module
and not ``api_org_read``: the fence ``test_api_org_read.py::
test_nothing_calls_org_read_yet`` counts any import of that module as a
caller.

Fence: ``tests/unit/test_connection_api_profile.py``. R8:
``tests/unit/test_data_fetch_r8.py`` case 5.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from acb_common import get_logger

from gateway.connections import api as api_templates
from gateway.connections import api_org_templates, profiler, semantic_model, store
from gateway.connections.api import connect
from gateway.connections.api.template import Template
from gateway.crm_sync.catalogue import connection_key_problem
from gateway.datasets.fetch import columns_of

_log = get_logger("connections.profiler_api")

__all__ = ["OWNING_APP", "PREFIX", "SERVED_STATUSES", "api_body", "api_shape_hash", "profile_api"]

#: The prefix of the provider of an API connection row (``Template.provider``).
PREFIX = "api:"
#: The owning app of an API connection row. It equals
#: ``api_egress.OWNING_APP``, and ``test_connection_api_profile.py`` checks
#: it. This module imports no egress module, so it holds its own copy.
OWNING_APP = "integrations"
#: The statuses of a row that the profile serves. They equal
#: ``api_org_read.SERVED_STATUSES``, and ``test_connection_api_profile.py``
#: checks it. This module may not import ``api_org_read`` (its one-caller
#: fence), so it holds its own copy.
SERVED_STATUSES: tuple[str, ...] = (store.STATUS_CONNECTED, store.STATUS_NEEDS_RECONNECT)


def _projected(template: Template) -> Iterable[Any]:
    """The class A ops of *template* that have a projection, in template order."""
    return (op for op in template.operations
            if op.cls == "A" and op.projection is not None)


def api_body(template: Template) -> tuple[dict[str, Any], int]:
    """The draft body of *template* and the count of the items that stay out
    (§10.15.2). Pure: it reads the template only.

    The body has the shape of §10.4: ``v``, ``code`` with ``entities`` and
    ``fields``, ``ai: {}`` and ``admin: {}``. A key stays verbatim. An item
    whose key fails ``connection_key_problem`` stays out and counts once."""
    entities: list[dict[str, Any]] = []
    fields: list[dict[str, Any]] = []
    seen: dict[str, set[str]] = {}
    refused: set[str] = set()
    left_out = 0
    for op in _projected(template):
        items = op.projection.items
        columns = columns_of(op)
        if connection_key_problem(items) is not None:
            # The entity stays out, and so does each field of it.
            if items not in refused:
                refused.add(items)
                left_out += 1
            left_out += len(columns)
            continue
        if items not in seen:
            seen[items] = set()
            entities.append({"key": items})
        for column in columns:
            name = column["name"]
            if name in seen[items]:
                continue
            seen[items].add(name)
            if connection_key_problem(name) is not None:
                left_out += 1
                continue
            fields.append({"entity": items, "key": name, "type": column["type"]})
    return {"v": 1, "code": {"entities": entities, "fields": fields},
            "ai": {}, "admin": {}}, left_out


def api_shape_hash(template: Template, body: dict[str, Any]) -> str:
    """The ``shape_hash`` of the draft of *template* (D-18b-5): the template
    id, ``connect.ops_hash`` and each entity key with its field keys and
    types, in body order. A change of a projection keeps the ``ops_hash``,
    so the entities must be in the hash."""
    code = body.get("code") or {}
    by_entity: dict[str, list[list[str]]] = {e["key"]: [] for e in code.get("entities", [])}
    for item in code.get("fields", []):
        by_entity[item["entity"]].append([item["key"], item["type"]])
    return profiler.shape_hash({
        "template": template.id,
        "ops": connect.ops_hash(template),
        "entities": [{"key": key, "fields": pairs} for key, pairs in by_entity.items()],
    })


async def _template_of(db: Any, org: str, connection_id: Any) -> Template | None:
    """The template of the API connection *connection_id* of *org*, or None
    (D-18b-4 steps 2 to 4). It reads the row and the template in the session
    *db*, and sends nothing."""
    conn = await store.get_by_id(db, org, str(connection_id))
    if (conn is None or not conn.provider.startswith(PREFIX)
            or conn.owning_app != OWNING_APP
            or conn.scope_kind != store.SCOPE_ORG
            or conn.status not in SERVED_STATUSES):
        return None
    template = await api_org_templates.load(db, org, conn.provider[len(PREFIX):])
    if template is None or template.provider != conn.provider:
        return None
    if not connect.ops_approved(template, conn.provider_meta or {}):
        return None
    return template


async def profile_api(org: str, connection_id: Any) -> profiler.Profile:
    """Profile the API connection *connection_id* of *org* from its template,
    and write a draft of its model (§10.15). The caller checked the flag.

    One ``tenant_session(org)``: the entry of D-18b-4, the body, the compare
    of ``read_shape``, then ``semantic_model.save_draft``. No request leaves
    the box, so no session stays open over a network step."""
    from gateway.db import tenant_session

    done: dict[str, Any] = {}
    try:
        async with tenant_session(org) as db:
            template = await _template_of(db, org, connection_id)
            if template is None:
                return profiler.Profile("refused:connection")
            body, left_out = api_body(template)
            done["left_out"] = left_out
            if left_out:
                # A count only, never a name (D-18b-2).
                _log.info("connections.profiler_api.left_out", count=left_out)
            if not body["code"]["entities"]:
                return profiler.Profile(profiler.EMPTY, **done)
            done["shape_hash"] = digest = api_shape_hash(template, body)
            if await semantic_model.read_shape(db, connection_id, digest) is not None:
                return profiler.Profile(profiler.SAME, **done)
            version = await semantic_model.save_draft(
                db, connection_id, body, digest,
                untrusted_origin=not api_templates.is_first_party(template))
    except ValueError:
        return profiler.Profile("refused:connection")
    except semantic_model.ModelRefused as no:
        return profiler.Profile(f"refused:model:{no.code}", **done)
    return profiler.Profile(profiler.SAVED, version=version, **done)
