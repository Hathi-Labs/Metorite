import { cookies } from "next/headers";

import {
  broken,
  callSignin,
  CODE_FLOW_COOKIE,
  keepTicket,
  readAnswer,
  readSmall,
  refusal,
  refuseForm,
  say,
  signinDoor,
  WORDS,
} from "@/lib/passkeySignin";

export const dynamic = "force-dynamic";

// ⚠️ This route is deliberately ungated: it is a part of the door, so nobody has
// a session yet. The Console decides (`lib/passkeySignin.ts`).
//
// A correct code gives a set-up ticket, and no session.
export async function POST(request: Request): Promise<Response> {
  const shut = signinDoor(request);
  if (shut) return shut;
  const { email, code } = await readSmall(request);
  if (typeof email !== "string" || !email.includes("@")) return refuseForm(WORDS.form);
  // A bad form spends a try at the Console, so it stops here.
  const digits = typeof code === "string" ? code.replace(/\s/g, "") : "";
  if (!/^\d{6}$/.test(digits)) return refuseForm(WORDS.digits);
  const jar = await cookies();
  const flow = jar.get(CODE_FLOW_COOKIE)?.value ?? "";
  const res = await callSignin(request, "code/verify", { email: email.trim(), code: digits, flow });
  if (res.status !== 200) return refusal(res, WORDS.code);
  const won = readAnswer<{ setup_token: string; expires_at: string }>(
    res,
    (x) => typeof x.setup_token === "string" && x.setup_token.startsWith("cc_setup_") && !Number.isNaN(Date.parse(String(x.expires_at))),
  );
  if (!won) return broken();
  await keepTicket(jar, won.setup_token, won.expires_at, email.trim());
  return say(200, { ok: true });
}
