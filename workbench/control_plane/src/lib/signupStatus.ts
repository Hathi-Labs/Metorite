/**
 * Is self-serve signup open here? The client side of `GET /api/signup/status`
 * (tasks 6206 and 6232).
 *
 * Three answers (task 6341): `true` (open), `false` (the server said it is
 * off) and `null` (no answer: an error, a refusal or an odd body). Only an
 * explicit "off" hides "Start my company". An error shows it, because the
 * `/signup` page itself says so when signup is off, and a hidden way to start
 * a company stranded a real prospect (2026-12-15). This replaces the
 * fail-closed rule of task 6232.
 *
 * Fence: `components/onboarding/noMembershipSignup.test.tsx`.
 */
import { useEffect, useState } from "react";

export const SIGNUP_STATUS_PATH = "/api/signup/status";

export async function readSignupOpen(fetcher: typeof fetch = fetch): Promise<boolean | null> {
  try {
    const res = await fetcher(SIGNUP_STATUS_PATH, { cache: "no-store" });
    if (!res.ok) return null;
    const body: unknown = await res.json();
    const open = typeof body === "object" && body !== null ? (body as { open?: unknown }).open : undefined;
    return open === true ? true : open === false ? false : null;
  } catch {
    return null;
  }
}

/**
 * Does the no-company screen offer "Start my company"? Yes, unless the server
 * said that signup is off: while the answer waits (`null`), and on an error,
 * it offers it (task 6341). The rule is the same in both brands.
 */
export function offersSignup(open: boolean | null): boolean {
  return open !== false;
}

/** `null` until the answer comes, then the answer (`null` again when there is none). */
export function useSignupOpen(): boolean | null {
  const [open, setOpen] = useState<boolean | null>(null);
  useEffect(() => {
    let live = true;
    void readSignupOpen().then((value) => {
      if (live) setOpen(value);
    });
    return () => {
      live = false;
    };
  }, []);
  return open;
}
