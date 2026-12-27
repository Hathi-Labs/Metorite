/**
 * Build the three files of the Foreman installer (FORGE-8b, task 6829).
 *
 * ONE SOURCE: `apps/connectors/foreman` of the repo. The bundle holds the files
 * that `npm pack` ships, byte for byte. The two installers are
 * `install/install.sh` and `install/install.ps1`, with `install/boot.mjs` inline
 * and the sha256 of the bundle. This module adds only the wrapper that makes a
 * download that stops early do nothing.
 *
 * Plain `.mjs`, because `tests/unit/test_foreman_install_served.py` runs it with
 * node and then runs its text on a terminal.
 *
 * ⚠️ A member RUNS this text. Nothing here takes a request.
 *
 * Fences: `foremanInstallFiles.test.ts` and the Python file above.
 */
import { createHash } from "node:crypto";
import { readFileSync, readdirSync } from "node:fs";
import { join } from "node:path";

import { TARGET_SHAPES, dropCommentLines } from "./connectBoxBuild.mjs";

/**
 * @typedef {object} ForemanSources
 * @property {Record<string, string>} files The program: path and text.
 * @property {string} sh
 * @property {string} ps1
 * @property {string} boot
 */

/**
 * Read the program and the installers from the folder of the Foreman.
 * @param {string} root
 * @returns {ForemanSources}
 */
export function readForemanSources(root) {
  const text = (/** @type {string} */ name) => readFileSync(join(root, ...name.split("/")), "utf8");
  /** @type {(name: string) => string[]} */
  const walk = (name) =>
    readdirSync(join(root, ...name.split("/")), { withFileTypes: true }).flatMap((e) =>
      e.isDirectory() ? walk(`${name}/${e.name}`) : [`${name}/${e.name}`],
    );
  /** @type {string[]} */
  const listed = JSON.parse(text("package.json")).files;
  const names = ["package.json", ...listed.flatMap((n) => (n.includes(".") ? [n] : walk(n)))].sort();
  return {
    files: Object.fromEntries(names.map((n) => [n, text(n)])),
    sh: text("install/install.sh"),
    ps1: text("install/install.ps1"),
    boot: text("install/boot.mjs"),
  };
}

/** Put each value in its slots. A slot that is gone or left stops the build. @param {string} source @param {Record<string, string>} slots */
function fill(source, slots) {
  let out = source;
  for (const [name, value] of Object.entries(slots)) {
    if (!out.includes(`@@${name}@@`)) throw new Error(`foreman-install: the slot ${name} is not there`);
    out = out.split(`@@${name}@@`).join(value);
  }
  if (out.includes("@@")) throw new Error("foreman-install: a slot is left");
  if (/[^\n\x20-\x7e]/.test(out)) throw new Error("foreman-install: the script holds a character that is not plain ASCII");
  return out;
}

/**
 * The three served files, by name.
 * @param {ForemanSources & { appHost: string }} input
 * @returns {{ "install.sh": string, "install.ps1": string, "bundle.json": string }}
 */
export function buildForemanInstall({ files, sh, ps1, boot, appHost }) {
  if (!TARGET_SHAPES.appHost.test(appHost)) throw new Error("foreman-install: the host has the wrong shape");
  for (const name of Object.keys(files)) {
    if (!/^\w[\w.-]*(\/\w[\w.-]*)*$/.test(name)) throw new Error(`foreman-install: the file name ${name} is not plain`);
  }
  const node = /^>=(\d+)$/.exec(JSON.parse(files["package.json"]).engines.node)?.[1];
  if (!node) throw new Error("foreman-install: package.json must name the Node version as >=N");

  const code = boot
    .split("\n")
    .filter((line) => !/^\s*\/\//.test(line))
    .join("\n")
    .trim();
  if (/['"\\]/.test(code)) throw new Error("foreman-install: boot.mjs may hold no quote and no backslash");

  const bundle = `${JSON.stringify({ files })}\n`;
  const slots = {
    NODE: node,
    BOOT: code,
    URL: `https://${appHost}/foreman/bundle.json`,
    SHA256: createHash("sha256").update(bundle, "utf8").digest("hex"),
  };
  return {
    "install.sh": `${[
      "#!/usr/bin/env bash",
      `# bash <(curl --proto '=https' -fsSL https://${appHost}/foreman/install.sh)`,
      "foreman_install_main() {",
      fill(dropCommentLines(sh), slots),
      "}",
      // Trace off BEFORE the call, because an argument on that line can be a token.
      "{ set +x; } 2>/dev/null",
      '{ foreman_install_main "$@"; }',
    ].join("\n")}\n`,
    "install.ps1": `${[
      `# irm https://${appHost}/foreman/install.ps1 | iex`,
      "& {",
      fill(dropCommentLines(ps1), slots),
      "}",
    ].join("\n")}\n`,
    "bundle.json": bundle,
  };
}
