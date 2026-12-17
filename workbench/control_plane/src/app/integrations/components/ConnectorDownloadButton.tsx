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
 * The edge serves two builds (`agent_edge/connector_download.py`): the Windows
 * installer on `/installer` and the macOS package on `/installer-macos`
 * (CONN-11f, task 6377). Each build has its own button. The macOS address
 * comes from the Windows address through `macosDownloadUrl()`.
 */

import Button from "@/components/ui/Button";
import { macosDownloadUrl } from "../lib/connectorPairing";

export const DOWNLOAD_LABEL = "Download for Windows";
export const DOWNLOAD_MACOS_LABEL = "Download for macOS";

export default function ConnectorDownloadButton({ href }: { href: string | null }) {
  if (!href) return null;
  const macHref = macosDownloadUrl(href);
  return (
    <>
      <Button variant="secondary" size="sm" icon="Download" href={href} target="_blank" rel="noopener noreferrer">
        {DOWNLOAD_LABEL}
      </Button>
      <Button variant="secondary" size="sm" icon="Download" href={macHref} target="_blank" rel="noopener noreferrer">
        {DOWNLOAD_MACOS_LABEL}
      </Button>
    </>
  );
}
