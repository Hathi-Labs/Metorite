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
 * The names a member SEES on the machine (AROH-11, task 6277). They follow the
 * brand key: Metorite keeps today's names, Aroh gets its own. ONE copy of each
 * served file exists, with the Metorite name. An Aroh command downloads that
 * file and rewrites the visible names on install (`rewrite`).
 *
 * KEPT on every brand, because `scripts/machine_health_report.py` reads them:
 * `~/.config/metorite/machine-health.env` and `%APPDATA%\Metorite` (the env
 * file), the state file under `metorite` / `Metorite`, and the env keys
 * `METORITE_MCP_URL` and `METORITE_BOX_TOKEN`. The rewrite never touches an
 * upper-case name. The brand fence keeps this file by name
 * (tests/unit/test_brand_in_app.py _TREE_KEPT).
 */
export const MACHINE_HEALTH_WIN_DIR = "Metorite";

export interface MachineHealthBrandNames {
  /** The folder of the script on Linux and macOS, under `$HOME`. */
  libDir: string;
  /** The here-document marker of the env file. */
  heredoc: string;
  /** The base of the unit, timer and Windows task file names. */
  unit: string;
  /** The launchd label, and the base of the plist file name. */
  plist: string;
  /** The folder of the script on Windows, under `%LOCALAPPDATA%`. */
  winLibDir: string;
  /** The scheduled task name on Windows. */
  winTask: string;
  /** The log folder on macOS, under `$HOME`. */
  macLogs: string;
  /** Sed expressions that rename the visible names of a served file, or `null`. */
  rewrite: string | null;
  /** The PowerShell call that renames the capital name in the task XML, or "". */
  winRewrite: string;
}

/**
 * The visible names for a brand key and product name. No test of a brand key:
 * the names are built from the two values, and for Metorite they equal the
 * names of the served files. The rewrite runs only when they differ.
 */
export function machineHealthNames(key: string, product: string): MachineHealthBrandNames {
  const served = product === MACHINE_HEALTH_WIN_DIR;
  return {
    libDir: `.local/lib/${key}`,
    heredoc: `${key.toUpperCase()}_ENV`,
    unit: `${key}-machine-health`,
    plist: `com.${key}.machine-health`,
    winLibDir: product,
    winTask: `${product} machine health`,
    macLogs: `Library/Logs/${product}`,
    // Lower case `metorite` only in these three shapes, and the capital name.
    // Upper-case env keys and placeholders never match (sed is case-sensitive).
    rewrite: served
      ? null
      : `s/metorite-machine-health/${key}-machine-health/g; ` +
        `s#com\\.metorite\\.machine-health#com.${key}.machine-health#g; ` +
        `s#\\.local/lib/metorite#.local/lib/${key}#g; s/Metorite/${product}/g`,
    winRewrite: served ? "" : `.Replace('Metorite','${product}')`,
  };
}
