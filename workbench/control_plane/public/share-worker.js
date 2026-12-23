/*
 * The worker of the Android share sheet (TC-L7, task 6170).
 *
 * Spec: project-docs/specs/team_chats.md §7.14. The manifest names the address
 * `/team-chats/share`, and Android sends the shared file there as a POST. This
 * worker answers that POST on the phone. It keeps the file in the browser and
 * opens Team chats, which reads the file once and deletes it.
 *
 * - Its scope is `/team-chats/share`, and `src/lib/sharedFile.ts` registers it.
 *   So no other request of the app starts it. `sw.js` keeps its scope `/`, and
 *   it still has no fetch handler.
 * - The file does not leave the phone here. The admin sends it from the dialog.
 * - It answers one method and one path. Each other request goes to the server.
 *
 * `STORE`, `KEY` and the two header names are copied from `sharedFile.ts`.
 * Fence: `src/lib/sharedFile.test.ts` runs this file with that module.
 */

const SHARE_PATH = "/team-chats/share";
const STORE = "shared-file";
const KEY = "/shared-file";

self.addEventListener("install", () => {
  self.skipWaiting();
});

function openTeamChats(how) {
  return Response.redirect(new URL("/team-chats?shared=" + how, self.location.origin).href, 303);
}

/** Keep the chat file of one share, and open Team chats. It never throws. */
async function keepShare(request) {
  try {
    const form = await request.formData();
    const files = form.getAll("file").filter((f) => typeof f !== "string");
    const file = files.find((f) => /\.(txt|zip)$/i.test(f.name)) || files[0];
    if (!file) return openTeamChats("lost");
    const kept = new Response(file, {
      headers: {
        "Content-Type": file.type || "application/octet-stream",
        "X-Shared-Name": encodeURIComponent(file.name || ""),
        "X-Shared-At": String(Date.now()),
      },
    });
    const store = await self.caches.open(STORE);
    await store.put(KEY, kept);
    return openTeamChats("file");
  } catch {
    return openTeamChats("lost");
  }
}

self.addEventListener("fetch", (event) => {
  if (event.request.method !== "POST") return;
  if (new URL(event.request.url).pathname !== SHARE_PATH) return;
  event.respondWith(keepShare(event.request));
});
