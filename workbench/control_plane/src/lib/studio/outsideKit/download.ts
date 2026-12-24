/**
 * The "Build outside Studio" download of the Studio IDE (ONE-6, task 5278, `ai_studio.md` §6.5).
 *
 * The button downloads the outside kit of a Studio app: `AGENTS.md`, `CLAUDE.md`, `GEMINI.md`,
 * the schemas, the types and the mock door. The proxy `/api/agent-kit/[file]` relays
 * `GET /agent-kit/studio/app.zip` of the gateway, which holds the gate of Studio. The kit is the
 * same for each app and each organization, so the address names no app.
 * Fence: `download.test.ts` beside it.
 */
import { brand } from "@/lib/brand";

/** The same-origin address of the zip. The session cookie rides along. */
export const OUTSIDE_KIT_HREF = "/api/agent-kit/studio-app.zip";

/** The words of the button. */
export const OUTSIDE_KIT_LABEL = "Build outside Studio";

/** The words of the tooltip of the button. */
export const OUTSIDE_KIT_TITLE = "Download the rules, schemas and types for a coding agent, such as Claude Code";

/** The zip name. It starts with the brand key, as the gateway's name does. */
export function outsideKitFileName(): string {
  return `${brand().key}-studio-app-kit.zip`;
}
