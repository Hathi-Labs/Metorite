#!/usr/bin/env python3
"""Seal the full URL of each MCP server of one org in its blob (INT-SEC-1 release 2).

Spec: ``project-docs/specs/integrations_console.md`` §3.4, task 5356. Release 1
seals the URL of a server at its next save, for an org on
``MCP_URL_SEALED_ORGS``. A row that nobody saved since then holds its URL in
``provider_meta.url`` only. This script seals that URL in the blob of the
row, beside its headers or its OAuth tokens. It changes nothing else: not the
meta, the status, the consent or ``updated_at``.

It does NOT strip the meta. Only a writer under both flags
(``MCP_URL_SEALED_ORGS`` and ``MCP_URL_MASK_ONLY_ORGS``) keeps the mask alone.
So the order for an org is: turn on ``MCP_URL_SEALED_ORGS``, run this script,
then turn on ``MCP_URL_MASK_ONLY_ORGS``.

    uv run python scripts/mcp_seal_urls.py --org <uuid>            # dry run
    uv run python scripts/mcp_seal_urls.py --org <uuid> --apply

One org a run. It refuses an org that ``MCP_URL_SEALED_ORGS`` does not list,
because a save with the flag off drops a sealed URL again. A second run
changes nothing. The work is ``gateway.connections.mcp.backfill_sealed_urls``,
inside the tenant session of the org. This file opens no session of its own.

It prints counts only, never a server name or a URL. Report the counts in the
same message as the run (CLAUDE.md §3a rule 2). A run on production is an
owner-gated act, and this slice runs it nowhere.
"""
from __future__ import annotations

import argparse
import asyncio
import sys
import uuid


async def run(org: str, *, apply: bool) -> int:
    """Seal the URLs of *org*, and print the counts. The exit code."""
    from gateway.connections import mcp

    if not mcp.mcp_url_sealed_allowed(org):
        print("mcp_seal_urls: MCP_URL_SEALED_ORGS does not list the org. "
              "Turn the flag on first.", file=sys.stderr)
        return 2
    counts = await mcp.backfill_sealed_urls(org, apply=apply)
    mode = "applied" if apply else "dry run"
    line = " ".join(f"{key}={counts.get(key, 0)}" for key in mcp.BACKFILL_COUNTS)
    print(f"mcp_seal_urls ({mode}): {line}", flush=True)
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--org", required=True, help="the organization id (a UUID)")
    ap.add_argument("--apply", action="store_true",
                    help="write the blobs. Without it, the run only counts.")
    args = ap.parse_args(argv)
    try:
        org = str(uuid.UUID(args.org))
    except ValueError:
        print("mcp_seal_urls: --org must be a UUID", file=sys.stderr)
        return 2
    return asyncio.run(run(org, apply=args.apply))


if __name__ == "__main__":
    sys.exit(main())
