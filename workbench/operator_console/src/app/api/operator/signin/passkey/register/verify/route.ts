import { cookies } from "next/headers";

import {
  broken,
  callSignin,
  isSession,
  newPasskey,
  openSession,
  readAnswer,
  readSmall,
  refusal,
  say,
  setupTicket,
  signinDoor,
  startAgain,
  WORDS,
} from "@/lib/passkeySignin";
import type { IssuedSession } from "@/lib/sessionCookie";

export const dynamic = "force-dynamic";

// ⚠️ This route is deliberately ungated: it is a part of the door, so nobody has
// a session yet. The Console decides (`lib/passkeySignin.ts`).
//
// The first passkey and the session come in one step. A 401 can leave the
// ticket good, so the ticket stays.
export async function POST(request: Request): Promise<Response> {
  const shut = signinDoor(request);
  if (shut) return shut;
  const jar = await cookies();
  const ticket = setupTicket(jar);
  if (!ticket) return startAgain(jar);
  const body = await readSmall(request);
  const res = await callSignin(request, "passkey/register/verify", newPasskey(body), ticket);
  if (res.status !== 200) return refusal(res, WORDS.setup);
  const issued = readAnswer<IssuedSession>(res, isSession);
  if (!issued) return broken();
  await openSession(jar, issued);
  return say(200, { ok: true });
}
