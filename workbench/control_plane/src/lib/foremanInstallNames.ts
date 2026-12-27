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

export function isForemanInstallName(name: string): name is ForemanInstallName {
  return Object.prototype.hasOwnProperty.call(FOREMAN_INSTALL_TYPES, name);
}
