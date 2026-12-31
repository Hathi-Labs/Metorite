import { callAsPerson, newPasskey, readSmall, refusal, say, WORDS } from "@/lib/passkeySignin";
import { gate } from "@/lib/route";

export const dynamic = "force-dynamic";

// The Console adds the passkey and gives no session, so no cookie changes here.
export async function POST(request: Request): Promise<Response> {
  const me = await gate();
  const body = me.ok ? await readSmall(request) : {};
  const res = await callAsPerson(request, me, "passkey/register/verify", newPasskey(body));
  if (res instanceof Response) return res;
  return res.status === 200 ? say(200, { ok: true }) : refusal(res, WORDS.setup);
}
