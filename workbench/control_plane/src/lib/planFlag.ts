/**
 * What the browser knows about `PROJECTS_PLAN_VIEW_ORGS` (WS-39 EM-3).
 *
 * The flag holds a whole org, and no flag list reaches the browser. So a page
 * probes a plan read, which answers 404 while the flag is off (the same way as
 * `probeSprints`). This store keeps that one answer for each part of the app
 * that writes a word, and each part that is not under the Projects page, such
 * as a chat card. It starts off, so a member sees the old word until a probe
 * says more.
 *
 * Server code reaches this file through `toolSteps` and `cardFields`, so it
 * holds no React hook. A hook here fails `next build`. The hook is in
 * `useMilestoneFlag.ts`.
 */
import { onClear } from "./dataCache";

let on = false;
const listeners = new Set<() => void>();

export function milestoneFlagOn(): boolean {
  return on;
}

export function setMilestoneFlag(next: boolean): void {
  if (next === on) return;
  on = next;
  for (const listener of listeners) listener();
}

// The answer is one org's. A sign-out or a change of member or org clears it,
// at the same moment as the read cache (`bindIdentity`).
onClear(() => setMilestoneFlag(false));

export function subscribeMilestoneFlag(listener: () => void): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}
