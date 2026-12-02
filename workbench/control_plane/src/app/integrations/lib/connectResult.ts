/**
 * The result card after a connect, for the connects of the console (WS-54
 * IN-9b, `integrations_console.md` §3.7 rule 1, D220.4).
 *
 * The model is `acb_common/connector_result_card.py`. This file makes the
 * same card in the browser from the same connector list, for a connect that
 * the gateway does not answer with a card (an MCP server). The view is
 * `ConnectResultCardView` of `ApiConnect.tsx`. The words are
 * `resultCardView` of `apiConnect.ts`.
 *
 * A mailbox, a calendar or a CRM row says a built-in app shows its data, so
 * it gets no build offer. An MCP server with no row gets the offer when no
 * app uses it. The caller that passes the apps is IN-10, which is not built.
 * Until then the apps list is empty, and "What works now" comes from the
 * owning app and the unlocks sentence of the row.
 *
 * Ship dark: `NEXT_PUBLIC_INTEGRATIONS_RESULT_CARD`. Fence:
 * `connectResult.test.ts`.
 */
import { chatReads, connector } from "@/lib/connectors";

import type { ResultCard } from "./apiConnect";

const MCP_ID = /^mcp:[a-z0-9][a-z0-9_.-]{0,62}$/;
const MAX_TEMPLATES = 3;
const MAX_APPS = 5;

/**
 * The flag. Only the LITERAL `process.env.NEXT_PUBLIC_INTEGRATIONS_RESULT_CARD`
 * is inlined into the browser bundle, so the default reads it literally and a
 * test passes an explicit `env`. `publicFlags.test.ts` fences the shape.
 */
export function resultCardEnabled(env?: Record<string, string | undefined>): boolean {
  const raw = env
    ? env.NEXT_PUBLIC_INTEGRATIONS_RESULT_CARD
    : process.env.NEXT_PUBLIC_INTEGRATIONS_RESULT_CARD;
  return ["1", "true", "on", "yes"].includes(String(raw ?? "").trim().toLowerCase());
}

function clean(names: readonly string[], cap: number): string[] {
  const out: string[] = [];
  for (const n of names) {
    const t = typeof n === "string" ? n.trim() : "";
    if (t && !out.includes(t)) out.push(t);
    if (out.length === cap) break;
  }
  return out;
}

/**
 * The card of `providerId`, or null for an id that is neither a row of the
 * connector list nor an MCP server id (`mcp:<name>`).
 */
export function connectResultCard(
  providerId: string,
  opts: { apps?: readonly string[]; templates?: readonly string[] } = {},
): ResultCard | null {
  let apps = clean(opts.apps ?? [], MAX_APPS);
  const templates = clean(opts.templates ?? [], MAX_TEMPLATES);
  const row = connector(providerId);
  if (row) {
    // P2 of the review: a row that a built-in app shows is used by that app.
    // IN-10 will pass the real list, and then this default does not apply.
    if (apps.length === 0 && row.built_in_app_shows_data && row.owning_app) {
      apps = [row.owning_app.charAt(0).toUpperCase() + row.owning_app.slice(1)];
    }
    const reads = chatReads(row);
    return {
      provider: providerId,
      label: row.label,
      works_now: {
        unlocks: row.unlocks,
        owning_app: row.owning_app,
        apps,
        mira: reads
          ? `Mira can now use ${row.label} when you ask.`
          : `The chat cannot read ${row.label} yet. That comes in a later release.`,
      },
      templates,
      build_offer: reads && !row.built_in_app_shows_data,
      chat_reads: reads,
    };
  }
  if (!MCP_ID.test(providerId)) return null;
  return {
    provider: providerId,
    label: providerId.slice("mcp:".length),
    works_now: {
      unlocks: "",
      owning_app: "",
      apps,
      mira: "Mira can now call the tools of this server when you ask.",
    },
    templates,
    build_offer: apps.length === 0,
    chat_reads: true,
  };
}

/** The id that the card of an MCP connect reads: the row of its provider, else `mcp:<name>`. */
export function mcpCardProvider(connectorId: string, serverName: string): string {
  return connectorId && connector(connectorId) ? connectorId : `mcp:${serverName}`;
}
