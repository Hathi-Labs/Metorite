"use client";

/**
 * The ONE Download button of the program on the customer's computer (LNK-5,
 * CONN-10b task 6330).
 *
 * The pairing dialog, the Connect guide and the app bar of Integrations draw
 * this button, so one action has one label (DESIGN_SYSTEM.md §10). The page
 * reads `getLinkDownloadFlag` once and passes the address. The address comes
 * from `downloadUrl()`, the one place that builds it. Null draws nothing.
 *
 * Only a Windows installer exists: the edge serves `tally-bridge-setup.exe`
 * and no other build (`agent_edge/connector_download.py`). So the label names
 * Windows, and no macOS button shows.
 */

import Button from "@/components/ui/Button";

export const DOWNLOAD_LABEL = "Download for Windows";

export default function ConnectorDownloadButton({ href }: { href: string | null }) {
  if (!href) return null;
  return (
    <Button variant="secondary" size="sm" icon="Download" href={href} target="_blank" rel="noopener noreferrer">
      {DOWNLOAD_LABEL}
    </Button>
  );
}
