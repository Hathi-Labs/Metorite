import { broken, callAsPerson, readAnswer, refusal, say, WORDS } from "@/lib/passkeySignin";
import { gate } from "@/lib/route";

export const dynamic = "force-dynamic";

// One more passkey for a person who is signed in. The first one is at `signin/`.
export async function POST(request: Request): Promise<Response> {
  const res = await callAsPerson(request, await gate(), "passkey/register/options");
  if (res instanceof Response) return res;
  if (res.status !== 200) return refusal(res, WORDS.setup);
  const options = readAnswer<object>(res, (x) => typeof x.challenge === "string");
  return options ? say(200, { options }) : broken();
}
