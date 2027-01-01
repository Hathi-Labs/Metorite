import { type NextRequest, NextResponse } from "next/server";

import { fromOwnPages } from "./lib/ownPages";
import { passkeyWord, WORDS } from "./lib/passkeySignin";

// Two rules for each request.
//
// 1. A write comes from a page of this console (`lib/ownPages.ts`).
// 2. No page opens in a frame, on any site (operator_passkey_signin.md §9,
//    done-when 114). The Console does not check if a passkey answer comes from
//    a page inside a frame, so this header is the fence.
//
// The header is here and not in `next.config.mjs`, because that file is read at
// build time and the setting is read when the app runs. With the setting off, the
// page is the page of before.
export function proxy(request: NextRequest): NextResponse {
  if (!fromOwnPages(request)) {
    return NextResponse.json({ error: WORDS.elsewhere }, { status: 403, headers: { "cache-control": "no-store" } });
  }
  const res = NextResponse.next();
  if (passkeyWord() !== "off" && !request.nextUrl.pathname.startsWith("/api/")) {
    res.headers.set("Content-Security-Policy", "frame-ancestors 'none'");
  }
  return res;
}

// Each address, and no list of them. The files of the build take no write.
export const config = { matcher: ["/((?!_next/).*)"] };
