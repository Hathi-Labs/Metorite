/**
 * The machine health files of this build (MCAP-5a, task 5122). Server only:
 * it reads files, the way `connectBoxScripts.ts` does.
 *
 * It reads one file of the fixed allow-list (`machineHealthNames.ts`) from the
 * checkout and keeps no copy. The route is `force-static`, so `next build`
 * bakes each text one time. A name that is not on the list gets `null`, and no
 * function here takes a request. Fence: `machineHealthFiles.test.ts`.
 */
import { readFileSync } from "node:fs";
import { join } from "node:path";

import { MACHINE_HEALTH_FILES, isMachineHealthName } from "./machineHealthNames";

/** The text of one allowed name, or `null` for any other name. */
export function machineHealthText(name: string): string | null {
  if (!isMachineHealthName(name)) return null;
  const { dir } = MACHINE_HEALTH_FILES[name];
  const parts = dir ? ["scripts", dir, name] : ["scripts", name];
  return readFileSync(join(/* turbopackIgnore: true */ process.cwd(), "..", "..", ...parts), "utf8");
}

/** The answer of the route: fixed text, or 404 for a name off the list. */
export function machineHealthResponse(name: string): Response {
  const text = machineHealthText(name);
  if (text === null || !isMachineHealthName(name)) {
    return new Response("Not found.\n", {
      status: 404,
      headers: { "Content-Type": "text/plain; charset=utf-8", "Cache-Control": "no-store" },
    });
  }
  return new Response(text, {
    headers: {
      "Content-Type": MACHINE_HEALTH_FILES[name].type,
      "X-Content-Type-Options": "nosniff",
      "Cache-Control": "no-store",
    },
  });
}
