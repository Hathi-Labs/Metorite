import { listMyPasskeys } from "@/lib/console";
import { passkeyWord, say } from "@/lib/passkeySignin";
import { proxyToConsole } from "@/lib/route";

export const dynamic = "force-dynamic";

// GET → Console GET /operators/me/passkeys: always the passkeys of the caller.
// With the setting off the route does not exist, as each other route of a passkey.
export async function GET(): Promise<Response> {
  if (passkeyWord() === "off") return say(404, { error: "not found" });
  return proxyToConsole((d) => listMyPasskeys(d));
}
