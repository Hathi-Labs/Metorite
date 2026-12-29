/**
 * The three files that `/foreman/<name>` serves (FORGE-8b, task 6829). Pure: no
 * file read, so the proxy may import it.
 *
 * ONE fixed allow-list. No path of a request ever reaches a file read.
 */
export const FOREMAN_INSTALL_TYPES = Object.freeze({
  "install.sh": "text/x-shellscript; charset=utf-8",
  "install.ps1": "text/plain; charset=utf-8",
  "bundle.json": "application/json; charset=utf-8",
} as const);

export type ForemanInstallName = keyof typeof FOREMAN_INSTALL_TYPES;

export const FOREMAN_INSTALL_NAMES = Object.keys(FOREMAN_INSTALL_TYPES) as ForemanInstallName[];

/** The exact public paths, one for each name. */
export const FOREMAN_INSTALL_PATHS: readonly string[] = FOREMAN_INSTALL_NAMES.map((n) => `/foreman/${n}`);

/**
 * The switch of the three paths, OFF by default: FORGE_INSTALL_ENABLED=true opens
 * them. `next build` bakes the files, so the proxy asks this at each request. A
 * flip needs a restart of the workbench and no rebuild.
 */
export function foremanInstallEnabled(): boolean {
  return process.env.FORGE_INSTALL_ENABLED === "true";
}

/**
 * True for `/foreman` and each path below it, in any percent-encoding. Next
 * decodes a path before it picks a route, so an exact match alone would let
 * `/foreman/install%2Esh` pass with the switch off. Use it to refuse, never to open.
 */
export function isForemanInstallArea(pathname: string): boolean {
  let path = pathname;
  try {
    path = decodeURIComponent(pathname);
  } catch {
    /* a bad encoding: compare it as it is */
  }
  return /^\/+foreman(\/|$)/.test(path);
}

export function isForemanInstallName(name: string): name is ForemanInstallName {
  return Object.prototype.hasOwnProperty.call(FOREMAN_INSTALL_TYPES, name);
}
