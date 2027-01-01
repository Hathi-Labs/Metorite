// A write of this console comes from a page of this console.
//
// `proxy.ts` asks this for each request, before a route runs. So a new route needs
// no line of its own. Fence: `ownPages.test.ts`.

import { consoleOrigin } from "./passkeySignin";

const READS = new Set(["GET", "HEAD", "OPTIONS"]);

type Asked = { method: string; headers: Pick<Headers, "get"> };

/** The two headers come from the browser. */
export function fromOwnPages({ method, headers }: Asked): boolean {
  if (READS.has(method)) return true;
  // The browser compares the full origin here, so its word is enough.
  const site = headers.get("sec-fetch-site");
  if (site !== null) return site === "same-origin";
  // Without that header, the origin decides.
  const origin = headers.get("origin");
  if (origin !== null) {
    // The set origin decides alone. With no valid one set, the host is the address.
    const ours = consoleOrigin();
    if (ours !== null) return origin === ours;
    const host = headers.get("host");
    return host !== null && URL.canParse(origin) && new URL(origin).host === host.toLowerCase();
  }
  // With neither header, the gate of the route decides.
  return true;
}
