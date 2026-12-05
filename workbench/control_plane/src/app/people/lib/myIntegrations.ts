/**
 * The integrations of "My access": may I use each one, and why (ACC-3b).
 *
 * Spec: `project-docs/specs/integrations_console.md` §3.9.4 and §3.9.5.
 *
 * The section reads `GET /api/me/integrations`, the relay of the gateway's
 * `GET /auth/me/integrations`. The decisions are pure and live here, where
 * vitest can reach them. `IntegrationsSection.tsx` only draws what
 * `integrationsView` returns.
 *
 * - A 404 means `INTEGRATION_ACCESS_ORGS` does not hold the org. A 403 means
 *   the gateway found no active member for the session. Both draw nothing.
 * - Any other failure, and a body of the wrong shape, is one error line.
 * - An empty list draws one short line and no names. A guest gets an empty
 *   list from the gateway, so a guest learns no server names.
 */

/** The reasons that the gateway sends (`my_integrations.REASONS`). */
export const REASON_WORDS: Record<string, string> = {
  admin: "You manage integrations, so a rule does not stop you.",
  "on-rule": "A rule for this integration names you or your team.",
  role: "Your role gives it to you.",
  "allowed-for-you": "An admin turned it on for you.",
  inactive: "Your account is not active.",
  rule: "A rule for this integration does not name you or your team.",
  "rules-unreadable": "The rules cannot be read now, so only admins can use it.",
  "denied-for-you": "An admin turned it off for you.",
  "no-role": "Your role does not give it to you.",
  "admin-only": "Only members who manage integrations can use it.",
  "operations-changed": "Its operations changed, and an admin has not approved them yet.",
  updating: "Your access changed in the last minute. This answer updates soon.",
};

/** The fixed line under the list. The answer is the member's own access. */
export const SHARED_CHAT_LINE =
  "This is your own access. A shared chat can still refuse an integration that shows Yes here.";

export const LOAD_FAILED = "Could not load your integrations.";

export const EMPTY_LINE = "No integration is open to you.";

export interface IntegrationRow {
  service: string;
  kind: "mcp" | "api";
  name: string;
  allowed: boolean;
  /** The member words of the reason. */
  reason: string;
}

export type IntegrationsView =
  | { kind: "loading" }
  | { kind: "hidden" }
  | { kind: "error" }
  | { kind: "empty" }
  | { kind: "ready"; rows: IntegrationRow[] };

function row(value: unknown): IntegrationRow | null {
  if (!value || typeof value !== "object") return null;
  const v = value as Record<string, unknown>;
  if (typeof v.service !== "string" || typeof v.name !== "string") return null;
  if (v.kind !== "mcp" && v.kind !== "api") return null;
  if (typeof v.allowed !== "boolean") return null;
  const reason = typeof v.reason === "string" ? REASON_WORDS[v.reason] ?? "" : "";
  return { service: v.service, kind: v.kind, name: v.name, allowed: v.allowed, reason };
}

/** What the section draws for one answer of the relay. `null` is a network failure. */
export function integrationsView(
  res: { status: number; body: unknown } | null,
): IntegrationsView {
  if (!res) return { kind: "error" };
  if (res.status === 404 || res.status === 403) return { kind: "hidden" };
  if (res.status !== 200) return { kind: "error" };
  const body = res.body as { services?: unknown } | null;
  if (!body || typeof body !== "object" || !Array.isArray(body.services)) {
    return { kind: "error" };
  }
  const rows: IntegrationRow[] = [];
  for (const item of body.services) {
    const r = row(item);
    if (!r) return { kind: "error" };
    rows.push(r);
  }
  if (!rows.length) return { kind: "empty" };
  return { kind: "ready", rows };
}

export async function fetchMyIntegrations(): Promise<{ status: number; body: unknown } | null> {
  try {
    const res = await fetch("/api/me/integrations", { cache: "no-store" });
    let body: unknown = null;
    try {
      body = await res.json();
    } catch {
      body = null;
    }
    return { status: res.status, body };
  } catch {
    return null;
  }
}
