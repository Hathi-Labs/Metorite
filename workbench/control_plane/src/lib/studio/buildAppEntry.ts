/**
 * The one "Build an app" entry (STORE-2, task 5573, `ai_studio.md` §6.8).
 *
 * The store head row and the Studio library each draw one "Build an app"
 * button. The store then draws `BuildAppPanel` in place of its sections, and
 * `/studio` opens it in `BuildAppDialog`. No dialog opens over another. The
 * panel offers three paths:
 *
 *   a. Describe it to Mira: the build bar of `/studio` (`AppsGallery`). The
 *      path goes to `buildBarHref()`, and the bar takes the focus. The path
 *      has no bar logic of its own.
 *   b. Build with your coding agent: the "Build outside Studio" kit
 *      (`outsideKit/download.ts`) and the Claude Code setup of Integrations.
 *   c. Upload an app folder (.zip): `folderUpload.ts`.
 *
 * Pure. It imports nothing, so the shell can read it on each page.
 * Fence: `buildAppRender.test.ts` ("the rights of each path").
 */

/** The words of the entry. */
export const BUILD_WORDS = {
  button: "Build an app",
  title: "Build an app",
  description: "Choose how you want to build it. Each way makes a private draft that only you see.",
  describeTitle: "Describe it to Mira",
  describeLine: "Say what the app is for. Mira builds a draft with you in the chat.",
  describeAction: "Describe it",
  agentTitle: "Build with your coding agent",
  agentLine: "Download the rules and types, then connect Claude Code to your workspace.",
  agentAction: "Set up",
  uploadTitle: "Upload an app folder (.zip)",
  uploadLine: "Upload an app folder from a coding agent or an export. Studio checks it before it saves.",
  uploadAction: "Choose a .zip",
  back: "Back",
  backToStore: "Back to the app store",
} as const;

/**
 * The query key that asks `/studio` to focus its build bar. `AppsGallery`
 * reads it. Its value changes on each ask, so a second ask on `/studio`
 * focuses the bar again.
 */
export const BUILD_BAR_PARAM = "build";

/** The address of path a. `nonce` makes each ask a new address. */
export function buildBarHref(nonce: number | string = Date.now()): string {
  return `/studio?${BUILD_BAR_PARAM}=${encodeURIComponent(String(nonce))}`;
}

/** What a member may do with the entry. Each path that would answer 403 stays hidden. */
export interface BuildPaths {
  /** The entry shows. */
  show: boolean;
  /** Path a. The bar lives in the Apps section of `/studio`, which needs `build.apps`. */
  describe: boolean;
  /** Path b. The kit download goes through the Studio gate. */
  agent: boolean;
  /** Path c. The two folder routes go through the Studio gate. A 404 hides it later. */
  upload: boolean;
}

/**
 * The paths of a member. `storeOn` is `appStoreOn()`. `features` are the
 * features of the session (`access.features`), read as `canUseFeature` reads them.
 */
export function buildPaths(storeOn: boolean, features: readonly string[]): BuildPaths {
  const has = (f: string) => features.includes(f);
  const studio = storeOn && has("studio");
  return { show: studio, describe: studio && has("build.apps"), agent: studio, upload: studio };
}

/** The names of the three MCP tools of an app folder (ONE-5). */
export const FOLDER_TOOLS = ["studio_pull", "studio_check", "studio_push"] as const;

/** The step after the connect: what to ask the coding agent. */
export const AGENT_TOOLS_LINE =
  "Then ask Claude Code to build. It reads an app with studio_pull, checks your folder with studio_check, and saves it as your private draft with studio_push.";
