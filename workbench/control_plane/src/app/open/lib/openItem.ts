/**
 * The rules of `/open`, the page behind the link of a WhatsApp message (WN-4,
 * `proactive_reach.md` §9.4). Pure, so node-env vitest holds them.
 */
import { ORG_PARAM, safeLocalPath } from "@/lib/orgLink";

const KEY_RE = /^[0-9a-f]{32}$/;

export type LinkRead =
  /** `org` is still in the address: `OrgLinkGate` picks the account first. */
  | { kind: "wait" }
  /** The link is damaged, so there is nothing to ask for. */
  | { kind: "bad" }
  | { kind: "item"; item: string };

/** What the address of the page names. */
export function readLink(params: Pick<URLSearchParams, "get" | "has">): LinkRead {
  if (params.has(ORG_PARAM)) return { kind: "wait" };
  const item = params.get("item") ?? "";
  return KEY_RE.test(item) ? { kind: "item", item } : { kind: "bad" };
}

export type Opened =
  | { kind: "go"; href: string }
  /** Closed, or not this member's any more. The server says no more than that. */
  | { kind: "gone" }
  | { kind: "retry" };

/** Ask where the item is. It never throws. */
export async function openItem(item: string, ask: typeof fetch = fetch): Promise<Opened> {
  try {
    const res = await ask("/api/shell/feed/open-item", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ item }),
    });
    if (res.status === 404) return { kind: "gone" };
    if (!res.ok) return { kind: "retry" };
    const href = safeLocalPath(((await res.json()) as { href?: unknown }).href);
    return href ? { kind: "go", href } : { kind: "retry" };
  } catch {
    return { kind: "retry" };
  }
}
