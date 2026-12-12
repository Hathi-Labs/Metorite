/**
 * GET /api/signup/status — is self-serve signup open on this deployment
 * (tasks 6206 and 6232)?
 *
 * The no-company screen asks, in both brands, so it offers "Create a new
 * organization" only where the act works. With signup off that act led to the
 * signup-off page, whose only way on led back: a circle.
 *
 * The flag is a server variable (`SELF_SERVE_SIGNUP_ENABLED`), and the root
 * layout is static, so the screen cannot read it at render. It reads the same
 * `=== "true"` idiom as `app/signup/page.tsx` and `auth.ts`.
 *
 * ⚠️ A signed-out visitor gets 401 and learns nothing about the surface: the
 * same rule as the signup page, which redirects them before it reads the flag.
 *
 * Fence: `route.test.ts` beside this file.
 */
import { NextResponse } from "next/server";
import { currentIdentity } from "@/lib/gateway";

export const dynamic = "force-dynamic";

export async function GET() {
  if (!(await currentIdentity())) {
    return NextResponse.json({ error: "unauthenticated" }, { status: 401, headers: { "Cache-Control": "no-store" } });
  }
  return NextResponse.json(
    { open: process.env.SELF_SERVE_SIGNUP_ENABLED === "true" },
    { headers: { "Cache-Control": "no-store" } },
  );
}
