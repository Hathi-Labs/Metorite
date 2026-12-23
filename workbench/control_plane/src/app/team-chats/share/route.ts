/**
 * The address of the Android share sheet, when the phone has no worker yet
 * (TC-L7, `team_chats.md` §7.14).
 *
 * `public/share-worker.js` answers this POST on the phone. Before an admin
 * opens Team chats in the installed app for the first time, no worker is there,
 * and the POST arrives here. This route reads no body and stores nothing. It
 * opens Team chats, which registers the worker and asks for the share again.
 *
 * `proxy.ts` lets it pass signed out: a redirect of the proxy keeps the method,
 * and it would send the file to `/signin`. The page behind it asks for a session.
 */

function open(where: string): Response {
  return new Response(null, { status: 303, headers: { Location: where, "Cache-Control": "no-store" } });
}

export function POST(): Response {
  return open("/team-chats?shared=lost");
}

export function GET(): Response {
  return open("/team-chats");
}
