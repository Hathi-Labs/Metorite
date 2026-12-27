/**
 * The Foreman installer of this build (FORGE-8b, task 6829). Server only: it
 * reads files, the way `connectBoxScripts.ts` does.
 *
 * It reads `apps/connectors/foreman` from the checkout and keeps no copy. The
 * route is `force-static`, so `next build` bakes each text one time. A build that
 * cannot find a file fails, and the deploy then keeps the running build. No
 * function here takes a request.
 *
 * Fence: `foremanInstallFiles.test.ts`.
 */
import { join } from "node:path";

import { brand, mcpUrl, type Brand } from "@/lib/brand";

import { buildForemanInstall, readForemanSources } from "./foremanInstallBuild.mjs";
import { FOREMAN_INSTALL_TYPES, isForemanInstallName } from "./foremanInstallNames";

const root = () => join(/* turbopackIgnore: true */ process.cwd(), "..", "..", "apps", "connectors", "foreman");

/**
 * The text of one name for brand `b`, or `null`.
 *
 * The program holds ONE fixed address of the server (`METORITE_URL` of
 * `connection.mjs`) and one product name. A brand with another MCP address gets
 * nothing, because its member would sign in to a server of another brand. The
 * name of the program for Aroh is an open owner decision (Q1 of the spec).
 */
export function foremanInstallText(name: string, b: Brand = brand()): string | null {
  if (!isForemanInstallName(name) || !b.app_host || !mcpUrl(b)) return null;
  const sources = readForemanSources(root());
  if (!sources.files["src/connection.mjs"].includes(`\nconst METORITE_URL = '${mcpUrl(b)}';\n`)) return null;
  return buildForemanInstall({ ...sources, appHost: b.app_host })[name];
}

/** The answer of the route: fixed text, or 404. */
export function foremanInstallResponse(name: string, b: Brand = brand()): Response {
  const text = foremanInstallText(name, b);
  if (text === null || !isForemanInstallName(name)) {
    return new Response("Not found.\n", {
      status: 404,
      headers: { "Content-Type": "text/plain; charset=utf-8", "Cache-Control": "no-store" },
    });
  }
  return new Response(text, {
    headers: {
      "Content-Type": FOREMAN_INSTALL_TYPES[name],
      "X-Content-Type-Options": "nosniff",
      "Cache-Control": "no-store",
    },
  });
}
