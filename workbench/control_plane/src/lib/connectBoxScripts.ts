/**
 * The "Connect a box" script of this build (BOX-ON-0, task 4779). Server only:
 * it reads files.
 *
 * It reads `scripts/box_connect.sh` and `scripts/metorite_box_headers.sh` from
 * the checkout, and `connectBoxBuild.mjs` makes the served text. It keeps no
 * copy. The route is `force-static`, so `next build` makes the text one time.
 * A build that cannot find a script fails, and the deploy then keeps the
 * running build. The deploy builds the workbench in a full checkout.
 *
 * ⚠️ A member RUNS this text. No function here takes a request. The host and
 * the product name come from the BUILD brand (`lib/brand.ts`).
 *
 * Fence: `connectBoxScripts.test.ts`.
 */
import { readFileSync } from "node:fs";
import { join } from "node:path";

import { boxMcpUrl } from "@/app/integrations/lib/box";
import { brand, type Brand } from "@/lib/brand";

import { buildConnectScript, type ConnectTarget } from "./connectBoxBuild.mjs";

/**
 * One file of the repo's `scripts/` folder. `next build` and `next dev` run in
 * `workbench/control_plane` of a full checkout.
 */
export function readRepoScript(name: "box_connect.sh" | "metorite_box_headers.sh"): string {
  return readFileSync(join(/* turbopackIgnore: true */ process.cwd(), "..", "..", "scripts", name), "utf8");
}

/** What the script of brand `b` names, or `null` when the brand cannot have one. */
export function connectBoxTarget(b: Brand = brand()): ConnectTarget | null {
  const mcpUrl = boxMcpUrl(b);
  return mcpUrl ? { product: b.product_name, key: b.key, appHost: b.app_host, mcpUrl } : null;
}

/** The served script of brand `b`, or `null` when the brand cannot have one. */
export function connectBoxScript(b: Brand = brand()): string | null {
  const target = connectBoxTarget(b);
  if (!target) return null;
  return buildConnectScript({
    connectSource: readRepoScript("box_connect.sh"),
    helperSource: readRepoScript("metorite_box_headers.sh"),
    target,
  });
}

/** The answer of the route. */
export function scriptResponse(body: string | null): Response {
  if (body === null) {
    return new Response("This build has no connect script yet.\n", {
      status: 404,
      headers: { "Content-Type": "text/plain; charset=utf-8", "Cache-Control": "no-store" },
    });
  }
  return new Response(body, {
    headers: {
      "Content-Type": "text/x-shellscript; charset=utf-8",
      "X-Content-Type-Options": "nosniff",
      "Cache-Control": "no-store",
    },
  });
}
