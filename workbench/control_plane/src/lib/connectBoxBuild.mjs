/**
 * Build the text of `/connect-box.sh` (BOX-ON-0, task 4779).
 *
 * ONE SOURCE. The served script is `scripts/box_connect.sh` with the header
 * helper `scripts/metorite_box_headers.sh` inline. This module makes it, and it
 * changes only these things:
 *
 * 1. It fills the build slots of the two files for the brand of the build.
 * 2. It drops each comment line. A comment names our brand and our repo.
 * 3. It puts the body in one function, and calls it on the last line in braces.
 *    So a download that stops early runs nothing.
 *
 * It writes no command of its own. So the served script and the repo script
 * cannot drift. Plain `.mjs`, because `tests/unit/test_box_connect_served.py`
 * runs it with node and then runs its text on a terminal.
 *
 * ⚠️ A member RUNS this text. Nothing here takes a request. Each value comes
 * from the build brand, and it must match a strict shape with no quote.
 *
 * Fences: `connectBoxScripts.test.ts` and the Python file above.
 */

/**
 * @typedef {object} ConnectTarget
 * @property {string} product The product name that a customer reads.
 * @property {string} key The brand key: the MCP entry and the config folder.
 * @property {string} appHost The host that serves the script.
 * @property {string} mcpUrl The MCP address that the script writes.
 */

/** The shape of each value. */
export const TARGET_SHAPES = Object.freeze({
  product: /^[A-Za-z][A-Za-z0-9 ]{0,39}$/,
  key: /^[a-z][a-z0-9]{0,19}$/,
  appHost: /^[a-z0-9-]+(\.[a-z0-9-]+)+$/,
  mcpUrl: /^https:\/\/[a-z0-9-]+(\.[a-z0-9-]+)+\/[a-z0-9/_-]*$/,
});

/** Our own brand key. Its box keeps the old helper name too. */
const FIRST_KEY = "metorite";

const HEREDOC = "BOX_HEADERS_EOF";

/**
 * Replace one slot line. The line `NAME=<was>` must be there one time.
 * @param {string} source
 * @param {string} name
 * @param {string} was The value in the repo file, as it is written there.
 * @param {string} value
 */
function fill(source, name, was, value) {
  const parts = source.split(`\n${name}=${was}\n`);
  if (parts.length !== 2) throw new Error(`connect-box: the source must hold the slot ${name} one time`);
  return parts.join(`\n${name}=${value}\n`);
}

/** Drop each line that holds only a comment. @param {string} source */
export function dropCommentLines(source) {
  return source
    .split("\n")
    .filter((line) => !/^\s*#/.test(line))
    .join("\n")
    .replace(/\n{3,}/g, "\n\n")
    .replace(/^\n+|\n+$/g, "");
}

/**
 * The served script.
 * @param {{ connectSource: string, helperSource: string, target: ConnectTarget }} input
 * @returns {string}
 */
export function buildConnectScript({ connectSource, helperSource, target }) {
  for (const [name, shape] of Object.entries(TARGET_SHAPES)) {
    const value = target[/** @type {keyof ConnectTarget} */ (name)];
    if (!shape.test(value)) throw new Error(`connect-box: the value ${name} has the wrong shape`);
  }
  const { product, key, appHost, mcpUrl } = target;

  let connect = connectSource;
  connect = fill(connect, "BOX_INLINE", "0", "1");
  connect = fill(connect, "BOX_HELPER_FILE", "'metorite_box_headers.sh'", "''");
  connect = fill(connect, "BOX_NAME", "'metorite'", `'${key}'`);
  connect = fill(connect, "BOX_MCP_URL", "'https://mcp.metorite.com/mcp'", `'${mcpUrl}'`);
  connect = fill(connect, "BOX_TOKEN_VAR", "'METORITE_BOX_TOKEN'", `'${key.toUpperCase()}_BOX_TOKEN'`);
  connect = fill(
    connect,
    "BOX_LEGACY_HELPER",
    "'metorite-box-headers'",
    key === FIRST_KEY ? "'metorite-box-headers'" : "''",
  );

  // The helper runs as a file, so it keeps its first line.
  const [shebang, ...rest] = fill(helperSource, "BOX_DEFAULT_DIR", "'metorite'", `'${key}'`).split("\n");
  const helper = `${shebang}\n${dropCommentLines(rest.join("\n"))}`;
  if (helper.split("\n").includes(HEREDOC)) throw new Error("connect-box: the helper ends the here document");

  return `${[
    "#!/usr/bin/env bash",
    `# Connect this box to ${product} with a box token.`,
    "#",
    `#   bash <(curl -fsSL https://${appHost}/connect-box.sh) [--replace] [--project DIR]`,
    "#",
    "# Add --replace if this box signed in before. The script asks for the token at",
    "# a hidden prompt. Never give the token as an argument.",
    "connect_box_main() {",
    "box_helper_source() {",
    `cat <<'${HEREDOC}'`,
    helper,
    HEREDOC,
    "}",
    dropCommentLines(connect),
    "}",
    // Trace off BEFORE the call. With `bash -x`, bash prints the call line, and
    // an argument on it can be a token. The function turns trace off too late.
    "{ set +x; } 2>/dev/null",
    '{ connect_box_main "$@"; }',
  ].join("\n")}\n`;
}
