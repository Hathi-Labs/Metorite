import { cookies } from "next/headers";

import { callSignin, codeFlow, readSmall, refusal, refuseForm, say, signinDoor, WORDS } from "@/lib/passkeySignin";

export const dynamic = "force-dynamic";

// ⚠️ This route is deliberately ungated: it is a part of the door, so nobody has
// a session yet. The Console decides (`lib/passkeySignin.ts`).
//
// 🔴 One answer for each address, staff or not. Add no branch, no wait and no
// log line that knows the address.
export async function POST(request: Request): Promise<Response> {
  const shut = signinDoor(request);
  if (shut) return shut;
  const { email } = await readSmall(request);
  if (typeof email !== "string" || !email.includes("@")) return refuseForm(WORDS.form);
  const flow = codeFlow(await cookies());
  const res = await callSignin(request, "code", { email: email.trim(), flow });
  return res.status === 202 ? say(202, { ok: true }) : refusal(res, WORDS.form);
}
