"""Seed a made-up Salesforce copy into ONE tenant of the LOCAL dev stack.

WS-MIR MIR-4, ``project-docs/specs/crm_connectors.md`` §7.4 MR18. No network:
it writes what a mirror run writes, with no Salesforce call.

* an ``api:salesforce`` row (``integrations``), sealed with a made-up client
  and the org id :data:`SF_ORG_ID`. The token is not a token. Nothing sends it;
* the field definitions of three objects, ``Account``, ``Contact`` and
  ``Opportunity``, with ``source = 'salesforce'``;
* their records in ``crm_module_records``, ``ext_source = 'salesforce'``,
  through the one door ``core.upsert_module_records_from_source``;
* ``salesforce:run`` and one ``salesforce:obj:<Object>`` cursor for each
  object, with ``source_host`` and ``source_org_id``.

It deletes the Salesforce copy of the org first (``salesforce_mirror.delete_copy``),
so a second run gives the same data. :data:`OPEN_BY_STAGE` is the answer of
the demo question "How many open opportunities do we have in Salesforce, by
stage?".

Run it with the stack up. The gateway of the stack and this script must hold
the same ``ACB_MASTER_KEY``:

    eval "$(bash scripts/dev_up.sh --env)"
    ACB_MASTER_KEY=<the key of the stack> uv run python scripts/dev_seed_salesforce_mirror.py --org <uuid>

With no ``--org``, it takes the organization with the slug ``default``. It
refuses a database that is not on 127.0.0.1 or localhost. It prints counts
only, never a key. ``tests/unit/test_mirror_chat_r8.py`` calls :func:`seed`.
"""

from __future__ import annotations

import argparse
import asyncio
import os
import sys
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlparse

#: The made-up My Domain host and Salesforce org id of the seed.
SF_ORIGIN = "https://kiteandco-dev-ed.develop.my.salesforce.com"
SF_ORG_ID = "00D5g00000SEED1"
CLIENT_ID = "3MVG9-DEV-SEED-CLIENT-0001"
NOT_A_TOKEN = "dev-seed-not-a-token"
NOT_A_SECRET = "dev-seed-not-a-secret"

STAGES = ("Prospecting", "Qualification", "Proposal", "Closed Won", "Closed Lost")
#: The stage of each opportunity, in order. Five open, two of each closed kind.
_OPPORTUNITY_STAGES = ("Prospecting", "Prospecting", "Prospecting", "Qualification",
                       "Qualification", "Proposal", "Proposal", "Closed Won", "Closed Won",
                       "Closed Won", "Closed Lost", "Closed Lost")
OPEN_BY_STAGE = {"Prospecting": 3, "Qualification": 2, "Proposal": 2}

_BASE_TIME = datetime(2026, 11, 20, 9, 0, tzinfo=UTC)


def _fdef(name: str, kind: str = "string", label: str | None = None, **extra: Any) -> dict[str, Any]:
    return {"name": name, "label": label or name, "type": kind, **extra}


def _picklist(values: tuple[str, ...]) -> list[dict[str, Any]]:
    return [{"value": v, "label": v, "active": True} for v in values]


#: The field definitions of each object, in describe order.
FIELDS: dict[str, list[dict[str, Any]]] = {
    "Account": [
        _fdef("Id", "id", "Account ID"), _fdef("Name", label="Account Name"),
        _fdef("Industry", "picklist", picklistValues=_picklist(("Retail", "Hospitality", "Health"))),
        _fdef("BillingCity", label="Billing City"), _fdef("AnnualRevenue", "currency"),
        _fdef("Description", "textarea"), _fdef("LastModifiedDate", "datetime"),
    ],
    "Contact": [
        _fdef("Id", "id", "Contact ID"), _fdef("Name", label="Full Name"),
        _fdef("Email", "email"), _fdef("Phone", "phone"), _fdef("AccountId", "reference"),
        _fdef("LastModifiedDate", "datetime"),
    ],
    "Opportunity": [
        _fdef("Id", "id", "Opportunity ID"), _fdef("Name", label="Opportunity Name"),
        _fdef("StageName", "picklist", "Stage", picklistValues=_picklist(STAGES)),
        _fdef("IsClosed", "boolean", "Closed"), _fdef("Amount", "currency"),
        _fdef("CloseDate", "date", "Close Date"), _fdef("AccountId", "reference"),
        _fdef("LastModifiedDate", "datetime"),
    ],
}

_ACCOUNTS = (("Kite Retail Pvt Ltd", "Retail", "Bengaluru"), ("Lotus Hotels", "Hospitality", "Pune"),
             ("Neem Clinics", "Health", "Mysuru"), ("Banyan Stores", "Retail", "Chennai"),
             ("Peacock Suites", "Hospitality", "Goa"))


def _sid(prefix: str, n: int) -> str:
    """A made-up 18 character Salesforce id."""
    return f"{prefix}5g00000SEED{n:04d}"


def records() -> dict[str, list[dict[str, Any]]]:
    """The field values of each record of each object."""
    out: dict[str, list[dict[str, Any]]] = {"Account": [], "Contact": [], "Opportunity": []}
    for i, (name, industry, city) in enumerate(_ACCOUNTS):
        out["Account"].append({
            "Id": _sid("001", i), "Name": name, "Industry": industry, "BillingCity": city,
            "AnnualRevenue": 2500000 + 500000 * i,
            "Description": f"{name} buys furniture for its sites in {city}.",
            "LastModifiedDate": (_BASE_TIME + timedelta(hours=i)).isoformat()})
    for i in range(6):
        account = out["Account"][i % len(_ACCOUNTS)]
        out["Contact"].append({
            "Id": _sid("003", i), "Name": f"Contact {i + 1}", "Email": f"contact{i + 1}@example.test",
            "Phone": f"+91 98000 001{i:02d}", "AccountId": account["Id"],
            "LastModifiedDate": (_BASE_TIME + timedelta(hours=10 + i)).isoformat()})
    for i, stage in enumerate(_OPPORTUNITY_STAGES):
        account = out["Account"][i % len(_ACCOUNTS)]
        out["Opportunity"].append({
            "Id": _sid("006", i), "Name": f"{account['Name']} fit-out {i + 1}",
            "StageName": stage, "IsClosed": stage.startswith("Closed"),
            "Amount": 150000 + 25000 * i, "CloseDate": f"2026-12-{(i % 27) + 1:02d}",
            "AccountId": account["Id"],
            "LastModifiedDate": (_BASE_TIME + timedelta(hours=20 + i)).isoformat()})
    return out


async def _seal_connection(org: str, member: str) -> None:
    from acb_common.db import tenant_session
    from gateway.connections import store
    from gateway.connections.api import connect
    from gateway.connections.api.salesforce import SALESFORCE
    from gateway.crm_sources.base import SourceCredential

    meta = {**connect.client_meta(SALESFORCE, SF_ORIGIN, CLIENT_ID),
            connect.META_SOURCE_ORG_ID: SF_ORG_ID}
    credential = SourceCredential(
        access_token=NOT_A_TOKEN, refresh_token="", provider_meta=meta,
        client_secret=NOT_A_SECRET, expires_at=datetime.now(UTC) + timedelta(days=3650))
    async with tenant_session(org) as db:
        await store.save_credential(db, org, "api:salesforce", "integrations", credential,
                                    connected_by=member, scopes=())


async def seed(org: str, *, member: str = "dev@fracktal.in") -> dict[str, int]:
    """Write the copy of :data:`FIELDS` and :func:`records` into *org*, and
    the sealed row. Returns the records of each object."""
    from acb_common.db import tenant_session
    from gateway.connections.api import connect
    from gateway.connections.api.salesforce import SALESFORCE
    from gateway.crm_sync import runs, salesforce_mirror
    from gateway.crm_sync.runs import CursorRow
    from gateway.routes.crm.core import upsert_module_records_from_source
    from sqlalchemy import text

    await salesforce_mirror.delete_copy(org)
    await _seal_connection(org, member)
    host = connect.client_meta(SALESFORCE, SF_ORIGIN, CLIENT_ID)["api_domain"]
    source = {"source_host": host, "source_org_id": SF_ORG_ID}
    counts: dict[str, int] = {}
    async with tenant_session(org) as db:
        now = (await db.execute(text("SELECT now() AS n"))).scalar()
        for sobject, defs in FIELDS.items():
            for position, definition in enumerate(defs):
                params = salesforce_mirror._field_def_params(sobject, definition, position)
                if params is not None:
                    await db.execute(text(salesforce_mirror._FIELD_DEF_SQL), params)
        for sobject, rows in records().items():
            module = salesforce_mirror.module_of(sobject)
            for row in rows:
                stamp = datetime.fromisoformat(row["LastModifiedDate"])
                await upsert_module_records_from_source(db, "salesforce", module, row["Id"], {
                    "name": row["Name"], "owner_email": None, "fields": row, "ext_url": None,
                    "ext_created_at": stamp, "ext_modified_at": stamp})
            counts[sobject] = len(rows)
            await runs.write_cursor(db, org, CursorRow(
                f"{salesforce_mirror.OBJECT_KEY_PREFIX}{sobject}", now, {
                    "since": now.isoformat(), "after": None, "done": True,
                    "keyset": "SystemModstamp", "read_at": now.isoformat(),
                    "secret_fields": 0, "secret_field_names": [], **source},
                now, None), "ok")
        await salesforce_mirror._set_state(db, org, salesforce_mirror.RUN_KEY, {
            "run_id": "dev-seed", "status": "ok", "code": None, "started_at": now.isoformat(),
            "finished_at": now.isoformat(), "objects": len(FIELDS),
            "written": sum(counts.values()), "failed": 0, "rows_partial": 0, "calls": 0,
            "skipped": {}, **source}, "ok")
    return counts


def _local(url: str) -> bool:
    return urlparse(url.replace("postgresql+psycopg", "postgresql")).hostname in (
        "127.0.0.1", "localhost")


def _default_org(admin_url: str) -> str:
    import psycopg

    with psycopg.connect(admin_url.replace("postgresql+psycopg://", "postgresql://")) as conn:
        row = conn.execute("SELECT id::text FROM organization WHERE slug = 'default'").fetchone()
    if not row:
        sys.exit("no 'default' organization: start the stack once first")
    return str(row[0])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--org", help="the organization id (default: the slug 'default')")
    args = parser.parse_args()
    app_url = os.environ.get("DEV_UP_APP_DB_URL", "")
    admin_url = os.environ.get("DEV_UP_DB_URL", "")
    if not app_url or not admin_url:
        sys.exit('run eval "$(bash scripts/dev_up.sh --env)" first')
    if not _local(app_url) or not _local(admin_url):
        sys.exit("refusing: the database is not local")
    if not os.environ.get("ACB_MASTER_KEY"):
        sys.exit("set ACB_MASTER_KEY to the key of the stack's gateway")
    os.environ["DATABASE_URL"] = app_url.replace("postgresql://", "postgresql+psycopg://", 1)
    org = args.org or _default_org(admin_url)
    counts = asyncio.run(seed(org))
    print("seeded the Salesforce copy:", ", ".join(f"{k} {v}" for k, v in counts.items()))
    print("open opportunities by stage:", OPEN_BY_STAGE)


if __name__ == "__main__":
    main()
