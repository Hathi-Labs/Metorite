/**
 * From a path to a module key (USG-2, task 7035).
 *
 * Spec: `project-docs/specs/operator_usage_analytics.md` §4.1. The table there is
 * the contract, and each row of it is one row of `RULES` or an id of `OWN_PATH`.
 * The longest prefix wins, on a whole path part, as `featureForPath` does.
 *
 * 🔴 The answer holds a key of a closed list, and for a custom app its id. It
 * never holds the path, a query or a slug. A slug is the name of an app of a
 * customer (§3). A path that no row names gives null, and nothing is sent.
 *
 * The keys are `MODULE_KEYS` of `packages/acb_common/acb_common/usage_keys.py`.
 * Fence: `usageKey.test.ts` compares them with the shell manifests.
 */

export type UsageKey = { module: string; app_id?: string };

export const CUSTOM_APP = "custom-app";

/** The modules whose path is `/<id>`. */
const OWN_PATH = [
  "agents", "approvals", "artifacts", "calendar", "chat", "company-map", "crm",
  "dashboard", "email", "integrations", "knowledge", "memory", "notes",
  "observability", "people", "projects", "tasks", "team-chats", "waiting",
  "whatsapp",
] as const;

const RULES: ReadonlyArray<readonly [string, string]> = [
  ...OWN_PATH.map((id): [string, string] => [`/${id}`, id]),
  ["/workflows", "workflows"],
  ["/studio", "studio"],
  ["/studio/workflows", "workflows"],
  ["/studio/package-preview", CUSTOM_APP],
  ["/build", "studio"],
  ["/settings", "organization"],
  ["/settings/appearance", "appearance"],
];

/** Each key that a path can give, for the fence. */
export const USAGE_KEYS: ReadonlySet<string> = new Set(["home", ...RULES.map(([, key]) => key)]);

/** `/build/apps/<slug>` exactly. `/build/apps/<slug>/edit` is the Studio. */
const OPEN_APP = /^\/build\/apps\/[^/]+$/;
const UUID = /^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i;

export function usageKey(pathname: string, search = ""): UsageKey | null {
  const path = pathname.replace(/\/+$/, "") || "/";
  if (path === "/") return { module: "home" };
  if (OPEN_APP.test(path)) return { module: CUSTOM_APP };
  let best: string | null = null;
  let length = 0;
  for (const [prefix, key] of RULES) {
    if ((path === prefix || path.startsWith(`${prefix}/`)) && prefix.length > length) {
      best = key;
      length = prefix.length;
    }
  }
  if (best === null) return null;
  const pkg = best === CUSTOM_APP ? new URLSearchParams(search).get("pkg") : null;
  return pkg && UUID.test(pkg) ? { module: best, app_id: pkg } : { module: best };
}
