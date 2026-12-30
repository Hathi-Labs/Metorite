/**
 * fileHeaders: the ONE guard on file bytes that a proxy route sends (task 7262).
 *
 * A file that a member, a sender or a model wrote reaches the browser from our
 * own origin. HTML, SVG and XML run as a page when a member opens the address
 * in a tab, and a script in that page has the session of the member. So each
 * route that passes a body on puts its headers through this function:
 *
 * - `nosniff` goes on every answer, so the browser keeps the type we send.
 * - A type that a browser runs gets the `sandbox` policy. The page still
 *   shows, and it has no access to our origin: no cookie and no `/api` call.
 * - A type that is not ONE clean type counts as a type that runs. A browser
 *   takes the last type of `image/png, text/html`.
 *
 * A policy of the gateway stays as it is. A policy with no `sandbox` gets ours
 * beside it, and a browser obeys both. A PDF gets no sandbox, because the PDF
 * viewer of Chrome does not open in one.
 *
 * Never add `allow-same-origin`: with `allow-scripts` it ends the sandbox.
 *
 * Fence: `fileHeaders.test.ts`. It reads each `route.ts` of `src/app`, so a
 * new route that passes a body on fails until it uses this guard.
 */

/** The policy of the gateway's app bundle too (`routes/apps/publish.py`). */
export const FILE_SANDBOX = "sandbox allow-scripts allow-forms";

const ONE_TYPE = /^\s*([a-z0-9!#$&^_.+-]+\/[a-z0-9!#$&^_.+-]+)\s*(?:;[^,]*)?$/i;
const RUNS = /^(?:text\/(?:html|xml|xsl)|application\/(?:xml|xslt|xhtml)|multipart\/.*|.*\+xml|.*svg.*|.*html.*)$/;

/** True when a browser can run a body of *type* as a page, or when *type* is
 *  not one clean type. */
export function mayRun(type: string | null | undefined): boolean {
  const base = ONE_TYPE.exec(type ?? "")?.[1]?.toLowerCase();
  return base === undefined || RUNS.test(base);
}

/** *init* with the guard on it. See the top of this file. */
export function fileHeaders(init: HeadersInit): Headers {
  const headers = new Headers(init);
  headers.set("X-Content-Type-Options", "nosniff");
  const policy = headers.get("Content-Security-Policy") ?? "";
  if (mayRun(headers.get("Content-Type")) && !/(?:^|[;,])\s*sandbox\b/i.test(policy)) {
    headers.append("Content-Security-Policy", FILE_SANDBOX);
  }
  return headers;
}
