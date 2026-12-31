import { type NextRequest, NextResponse } from "next/server";

import { passkeyWord } from "./lib/passkeySignin";

// No page opens in a frame, on any site (operator_passkey_signin.md
// §9, done-when 114). The Console does not check if a passkey answer comes from
// a page inside a frame, so this header is the fence.
//
// It is here and not in `next.config.mjs`, because that file is read at build
// time and the setting is read when the app runs. With the setting off, the
// answer is the answer of before.
export function proxy(_request: NextRequest): NextResponse {
  const res = NextResponse.next();
  if (passkeyWord() !== "off") res.headers.set("Content-Security-Policy", "frame-ancestors 'none'");
  return res;
}

// Each page, because the own passkeys open on each one. A route and a file need none.
export const config = { matcher: ["/((?!api/|_next/).*)"] };
