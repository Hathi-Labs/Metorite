/**
 * The five files that `/machine-health/<name>` serves (MCAP-5a, task 5122).
 * Pure: no file read, so the proxy and the box dialog may import it.
 *
 * ONE fixed allow-list. No path of a request ever reaches a file read. Each
 * name maps to the repo file that the build bakes (`machineHealthFiles.ts`).
 */
export const MACHINE_HEALTH_FILES = Object.freeze({
  "machine_health_report.py": { dir: "", type: "text/x-python; charset=utf-8" },
  "metorite-machine-health.service": { dir: "machine_health", type: "text/plain; charset=utf-8" },
  "metorite-machine-health.timer": { dir: "machine_health", type: "text/plain; charset=utf-8" },
  "com.metorite.machine-health.plist": { dir: "machine_health", type: "application/xml; charset=utf-8" },
  "metorite-machine-health.xml": { dir: "machine_health", type: "application/xml; charset=utf-8" },
} as const);

export type MachineHealthName = keyof typeof MACHINE_HEALTH_FILES;

export const MACHINE_HEALTH_NAMES = Object.keys(MACHINE_HEALTH_FILES) as MachineHealthName[];

export const MACHINE_HEALTH_ROUTE = "/machine-health";

/** The exact public paths, one for each name. */
export const MACHINE_HEALTH_PATHS: readonly string[] = MACHINE_HEALTH_NAMES.map(
  (n) => `${MACHINE_HEALTH_ROUTE}/${n}`,
);

export function isMachineHealthName(name: string): name is MachineHealthName {
  return Object.prototype.hasOwnProperty.call(MACHINE_HEALTH_FILES, name);
}

/**
 * The fixed install names that scripts/machine_health_report.py and its unit
 * files use on every brand. They are folder and task names on the machine,
 * not product text, so they stay the same under BRAND=aroh. The brand fence
 * keeps this file by name (tests/unit/test_brand_in_app.py _TREE_KEPT).
 */
export const MACHINE_HEALTH_WIN_DIR = "Metorite";
export const MACHINE_HEALTH_WIN_TASK = "Metorite machine health";
export const MACHINE_HEALTH_MAC_LOGS = "Library/Logs/Metorite";
