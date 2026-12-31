import { removeMyPasskey } from "@/lib/console";
import { signinDoor } from "@/lib/passkeySignin";
import { proxyToConsole } from "@/lib/route";

export const dynamic = "force-dynamic";

type Ctx = { params: Promise<{ id: string }> };

// DELETE → Console DELETE /operators/me/passkeys/{id}. The Console asks for a
// session of at most 10 minutes, and it keeps the last passkey.
export async function DELETE(request: Request, ctx: Ctx): Promise<Response> {
  const shut = signinDoor(request);
  if (shut) return shut;
  const { id } = await ctx.params;
  return proxyToConsole((d) => removeMyPasskey(id, d));
}
