// ── The services that take a key (INT-SHAPE rung 2, §3.12) ─────────────────
//
// One read for each surface that shows them: the cards of Browse, the key
// panel, and the old API keys view while the catalog is off.

import type { IntegrationStatus } from "@/app/api/integrations/status/route";

import { appConnection, orgKeyConfigured, rowsForTile, tileDrawn, type Connection } from "./connections";
import { needsNoKey } from "./honest";

/** Under `integrations:`, so a write that wakes the connections list wakes it too. */
export const KEY_SERVICES_KEY = "integrations:key-services";

export type KeyService = IntegrationStatus & {
  category: string;
  domain?: string;
  /** The app's registry row of an app-owned tile (`APP_OWNED_TILES`), or null. */
  appConnection?: Connection | null;
};

/** `prospecting` is "Prospecting", and `crm` is "CRM". */
const GROUP_LABEL: Record<string, string> = { crm: "CRM" };

export function groupLabel(category: string): string {
  return GROUP_LABEL[category] ?? category.charAt(0).toUpperCase() + category.slice(1);
}

/**
 * True when the server's own answer stands for a custom API. A public API
 * needs no key. A custom key has no row in the connections list, so the answer
 * also stands while this company's own store holds the key. A key of the
 * deployment (`env-file`) never counts.
 */
export function serverAnswers(api: Pick<KeyService, "is_custom" | "env_vars" | "storage">): boolean {
  return needsNoKey(api) || (api.is_custom === true && api.storage === "encrypted-db");
}

/**
 * True for a service whose every setting belongs to the operator, such as
 * Google Sheets. The company has no field to fill, so no screen offers "Add a
 * key" or "Save" for it.
 */
export function operatorOnly(api: Pick<KeyService, "is_custom" | "env_vars" | "operator_env_vars">): boolean {
  return !api.is_custom && (api.env_vars?.length ?? 0) === 0 && (api.operator_env_vars?.length ?? 0) > 0;
}

/** Every service, with the state of this company. It throws when the list does not load. */
export async function getKeyServices(): Promise<KeyService[]> {
  // WhatsApp holds many numbers. Its state comes from `wa_accounts`, not from a key.
  const [sRes, waRes, cRes] = await Promise.all([
    fetch("/api/integrations/status"),
    fetch("/api/whatsapp/accounts").catch(() => null),
    fetch("/api/integrations/connections").catch(() => null),
  ]);
  const list: unknown = await sRes.json().catch(() => null);
  if (!sRes.ok || !Array.isArray(list)) throw new Error("The services did not load.");
  const numbers: unknown = waRes?.ok ? await waRes.json().catch(() => []) : [];
  const whatsappCount = Array.isArray(numbers) ? numbers.length : 0;
  // The state reads the company's own rows. With no rows, the server's answer stands.
  let orgRows: Connection[] | null = null;
  let unavailable: string[] = [];
  if (cRes?.ok) {
    const body = await cRes.json().catch(() => ({}));
    orgRows = Array.isArray(body?.connections) ? body.connections : [];
    unavailable = Array.isArray(body?.unavailable) ? body.unavailable : [];
  }
  return (list as KeyService[])
    .map((a): KeyService => {
      const base = { ...a, category: a.category ?? "custom" };
      if (a.service === "whatsapp") return { ...base, configured: whatsappCount > 0 };
      const rows = rowsForTile(orgRows, unavailable, a.service);
      return {
        ...base,
        configured: serverAnswers(a) ? a.configured : orgKeyConfigured(rows, a.service, a.configured),
        appConnection: appConnection(rows, a.service),
      };
    })
    .filter((a) => tileDrawn(a.service, a.configured));
}
