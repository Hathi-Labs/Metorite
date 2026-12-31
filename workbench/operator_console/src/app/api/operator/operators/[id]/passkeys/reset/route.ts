import { resetPasskeys } from "@/lib/console";
import { signinDoor } from "@/lib/passkeySignin";
import { proxyToConsole, readJsonBody } from "@/lib/route";

export const dynamic = "force-dynamic";

type Ctx = { params: Promise<{ id: string }> };

// POST → Console POST /operators/{id}/passkeys/reset, with a reason. It ends each
// way in of another person who lost the device. Nobody resets the own passkeys.
export async function POST(request: Request, ctx: Ctx): Promise<Response> {
  // The act exists only with this sign-in, so it has the door of it.
  const shut = signinDoor(request);
  if (shut) return shut;
  const { id } = await ctx.params;
  const body = await readJsonBody(request);
  return proxyToConsole((d) => resetPasskeys(id, body, d));
}
