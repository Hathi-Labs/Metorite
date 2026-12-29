import { cookies } from "next/headers";

import { broken, callSignin, readAnswer, refusal, say, setupTicket, signinDoor, startAgain, WORDS } from "@/lib/passkeySignin";

export const dynamic = "force-dynamic";

// ⚠️ This route is deliberately ungated: it is a part of the door, so nobody has
// a session yet. The Console decides (`lib/passkeySignin.ts`).
//
// 🔴 With no ticket it stops here. An empty credential would fall back to the
// shared key (`lib/console.ts`).
export async function POST(request: Request): Promise<Response> {
  const shut = signinDoor(request);
  if (shut) return shut;
  const jar = await cookies();
  const ticket = setupTicket(jar);
  if (!ticket) return startAgain(jar);
  const res = await callSignin(request, "passkey/register/options", undefined, ticket);
  // A 401 here means that the ticket is dead: old, used, or the window closed.
  if (res.status === 401) return startAgain(jar);
  if (res.status !== 200) return refusal(res, WORDS.setup);
  const options = readAnswer<object>(res, (x) => typeof x.challenge === "string");
  return options ? say(200, { options }) : broken();
}
