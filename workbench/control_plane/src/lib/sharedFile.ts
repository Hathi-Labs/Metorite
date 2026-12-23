/**
 * A chat file that the Android share sheet gave (TC-L7, task 6170).
 *
 * Spec: `project-docs/specs/team_chats.md` §7.14. `public/share-worker.js`
 * keeps the file in the browser, and `takeSharedFile` gives it to the dialog
 * once. The page takes no file that waited longer than `KEEP_MS`. A file that
 * nobody took goes when Team chats opens again, at a sign-out and at a switch of
 * the account (`clearOutbox` calls `dropSharedFile`).
 *
 * Dark. `NEXT_PUBLIC_TEAM_CHATS_SHARE=1` at build puts the app in the share
 * sheet (`app/manifest.ts`) and lets the page register the worker. It is a
 * build flag, because a browser reads the manifest with no cookie, so the
 * manifest cannot follow the company of a member.
 *
 * Fence: `sharedFile.test.ts`.
 */

export const SHARE_PATH = "/team-chats/share";
export const SHARE_WORKER_URL = "/share-worker.js";
/** Copied in `public/share-worker.js`, which has no build step. */
export const SHARE_STORE = "shared-file";
export const SHARE_KEY = "/shared-file";
/** How long a shared file waits, for a sign-in between the share and the page. */
export const KEEP_MS = 10 * 60 * 1000;

export function shareTargetOn(): boolean {
  return process.env.NEXT_PUBLIC_TEAM_CHATS_SHARE === "1";
}

/**
 * Let this installed app take a file from the share sheet. With the flag off, a
 * phone that has the worker from before loses it. It never throws.
 */
export async function readyForShare(): Promise<void> {
  if (typeof navigator === "undefined" || !("serviceWorker" in navigator)) return;
  try {
    if (shareTargetOn()) {
      await navigator.serviceWorker.register(SHARE_WORKER_URL, { scope: SHARE_PATH });
      return;
    }
    // With no worker of its own, this path gives the push worker of the scope `/`.
    const found = await navigator.serviceWorker.getRegistration(SHARE_PATH);
    if (found && new URL(found.scope).pathname === SHARE_PATH) await found.unregister();
  } catch {
    // The admin picks the file in the dialog then, as before.
  }
}

const NAMES: Readonly<Record<string, string>> = {
  "text/plain": ".txt",
  "application/zip": ".zip",
  "application/x-zip-compressed": ".zip",
};

/** Some phones share a file with no ending, and the dialog asks for one. */
export function sharedName(name: string, type: string): string {
  if (/\.(?:txt|zip)$/i.test(name)) return name;
  const ending = NAMES[type.split(";")[0].trim().toLowerCase()];
  return ending ? `${name || "chat"}${ending}` : name;
}

/** The shared file, once: the read deletes it. Null when none waits, or it is old. */
export async function takeSharedFile(now: number = Date.now()): Promise<File | null> {
  if (typeof caches === "undefined") return null;
  try {
    const store = await caches.open(SHARE_STORE);
    const kept = await store.match(SHARE_KEY);
    if (!kept) return null;
    const blob = await kept.blob();
    await store.delete(SHARE_KEY);
    const age = now - Number(kept.headers.get("X-Shared-At") ?? NaN);
    if (!(age >= 0 && age <= KEEP_MS)) return null;
    const type = kept.headers.get("Content-Type") ?? "";
    const name = decodeURIComponent(kept.headers.get("X-Shared-Name") ?? "");
    return new File([blob], sharedName(name, type), { type });
  } catch {
    return null;
  }
}

/** Forget a file that waits. It never throws, so it cannot stop a sign-out. */
export function dropSharedFile(): void {
  if (typeof caches === "undefined") return;
  try {
    void caches.delete(SHARE_STORE).catch(() => false);
  } catch {
    // A browser that blocks the storage kept no file.
  }
}
