/**
 * Makes `public/embed/form.js`, which the gateway serves as `/f/embed.js`, from
 * `embed/form.js`. Run `node scripts/build-embed.mjs` after each edit of the
 * source. `embedScript.test.ts` fails when the two files differ.
 */
import { readFileSync, writeFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

import { transformSync } from "esbuild";

const at = (p) => fileURLToPath(new URL(p, import.meta.url));

export const small = (source) => transformSync(source, { minify: true, target: "es2017", charset: "ascii", legalComments: "none" }).code;

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  const code = small(readFileSync(at("../embed/form.js"), "utf-8"));
  writeFileSync(at("../public/embed/form.js"), code);
  console.log(`public/embed/form.js: ${Buffer.byteLength(code)} bytes (the cap is 3071)`);
}
