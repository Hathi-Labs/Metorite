import { cookies } from "next/headers";

import {
  broken,
  callSignin,
  isSession,
  openSession,
  readAnswer,
  readSmall,
  refusal,
  say,
  signinDoor,
  takePasskeyFlow,
  tooSlow,
  WORDS,
} from "@/lib/passkeySignin";
import type { IssuedSession } from "@/lib/sessionCookie";

export const dynamic = "force-dynamic";

// ⚠️ This route is deliberately ungated: it is a part of the door, so nobody has
// a session yet. The Console decides (`lib/passkeySignin.ts`).
export async function POST(request: Request): Promise<Response> {
  const shut = signinDoor(request);
  if (shut) return shut;
  const jar = await cookies();
  const flow = takePasskeyFlow(jar);
  if (!flow) return tooSlow();
  const { credential } = await readSmall(request);
  const res = await callSignin(request, "passkey/verify", { flow, credential });
  if (res.status !== 200) return refusal(res, WORDS.signin);
  const issued = readAnswer<IssuedSession>(res, isSession);
  if (!issued) return broken();
  await openSession(jar, issued);
  return say(200, { ok: true });
}
