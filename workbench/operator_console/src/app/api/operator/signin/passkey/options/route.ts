import { cookies } from "next/headers";

import { broken, callSignin, keepPasskeyFlow, readAnswer, refusal, say, signinDoor, WORDS } from "@/lib/passkeySignin";

export const dynamic = "force-dynamic";

// ⚠️ This route is deliberately ungated: it is a part of the door, so nobody has
// a session yet. The Console decides (`lib/passkeySignin.ts`).
export async function POST(request: Request): Promise<Response> {
  const shut = signinDoor(request);
  if (shut) return shut;
  const res = await callSignin(request, "passkey/options", undefined);
  if (res.status !== 200) return refusal(res, WORDS.signin);
  const got = readAnswer<{ flow: string; options: object }>(
    res,
    (x) => typeof x.flow === "string" && typeof x.options === "object" && x.options !== null,
  );
  if (!got) return broken();
  keepPasskeyFlow(await cookies(), got.flow);
  return say(200, { options: got.options });
}
