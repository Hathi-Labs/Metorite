#!/usr/bin/env python3
"""Seal the full URL of each MCP server of one org in its blob, then strip the meta (INT-SEC-1 release 2).

Spec: ``project-docs/specs/integrations_console.md`` §3.4, task 5356. Release 1
seals the URL of a server at its next save, for an org on
``MCP_URL_SEALED_ORGS``. A row that nobody saved since then holds its URL in
``provider_meta.url`` only. This script seals that URL in the blob of the
row, beside its headers or its OAuth tokens. It changes nothing else: not the
meta, the status, the consent or ``updated_at``.

The seal does NOT strip the meta. ``--strip`` does that, as a second step.
It needs the org on BOTH ``MCP_URL_SEALED_ORGS`` and
``MCP_URL_MASK_ONLY_ORGS``. For each row whose blob seals the URL, it writes
the meta of a mask-only writer: the mask, ``url_sealed`` and a ``url_ref``.
An OAuth row first seals its full ``resource`` in the blob, then keeps only
its mask. A row whose blob seals no URL stays, and counts as
``not_sealed``. The old ``mcp_servers`` row of each such server loses its URL.

The order for an org (docs/flag_reload.md):

1. Turn on ``MCP_URL_SEALED_ORGS``.
2. Run the seal with ``--apply``.
3. Turn on ``MCP_URL_MASK_ONLY_ORGS``.
4. Run the strip with ``--strip --apply``.

    uv run python scripts/mcp_seal_urls.py --org <uuid>                    # dry run
    uv run python scripts/mcp_seal_urls.py --org <uuid> --apply
    uv run python scripts/mcp_seal_urls.py --org <uuid> --strip            # dry run
    uv run python scripts/mcp_seal_urls.py --org <uuid> --strip --apply

One org a run. It refuses an org that ``MCP_URL_SEALED_ORGS`` does not list,
because a save with the flag off drops a sealed URL again. A second run
changes nothing. The work is ``gateway.connections.mcp.backfill_sealed_urls``
and ``strip_meta_urls``, inside the tenant session of the org. This file
opens no session of its own.

It prints counts only, never a server name or a URL. Report the counts in the
same message as the run (CLAUDE.md §3a rule 2). A run on production is an
owner-gated act, and this slice runs it nowhere.
"""
from __future__ import annotations

import argparse
import asyncio
import sys
import uuid


async def run(org: str, *, apply: bool, strip: bool = False) -> int:
    """Seal the URLs of *org*, or with *strip* make its rows mask-only, and
    print the counts. The exit code."""
    from gateway.connections import mcp

    if strip and not mcp.mcp_url_mask_only(org):
        print("mcp_seal_urls: --strip needs the org on MCP_URL_MASK_ONLY_ORGS and "
              "MCP_URL_SEALED_ORGS. Turn both flags on first.", file=sys.stderr)
        return 2
    if not mcp.mcp_url_sealed_allowed(org):
        print("mcp_seal_urls: MCP_URL_SEALED_ORGS does not list the org. "
              "Turn the flag on first.", file=sys.stderr)
        return 2
    if strip:
        counts = await mcp.strip_meta_urls(org, apply=apply)
        keys = mcp.STRIP_COUNTS
    else:
        counts = await mcp.backfill_sealed_urls(org, apply=apply)
        keys = mcp.BACKFILL_COUNTS
    mode = ("applied" if apply else "dry run") + (", strip" if strip else ", seal")
    line = " ".join(f"{key}={counts.get(key, 0)}" for key in keys)
    print(f"mcp_seal_urls ({mode}): {line}", flush=True)
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--org", required=True, help="the organization id (a UUID)")
    ap.add_argument("--apply", action="store_true",
                    help="write the rows. Without it, the run only counts.")
    ap.add_argument("--strip", action="store_true",
                    help="make the rows whose blob seals the URL mask-only. "
                         "It needs both URL flags.")
    args = ap.parse_args(argv)
    try:
        org = str(uuid.UUID(args.org))
    except ValueError:
        print("mcp_seal_urls: --org must be a UUID", file=sys.stderr)
        return 2
    return asyncio.run(run(org, apply=args.apply, strip=args.strip))


if __name__ == "__main__":
    sys.exit(main())
