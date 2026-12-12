/**
 * Is self-serve signup open here? The client side of `GET /api/signup/status`
 * (tasks 6206 and 6232).
 *
 * It fails closed: an error, a refusal or an odd answer reads as "not open".
 * The one caller hides an act on "not open", and a hidden act is the safe
 * side. An offered act that leads to a closed door makes a circle.
 *
 * Fence: `components/onboarding/noMembershipSignup.test.tsx`.
 */
import { useEffect, useState } from "react";

export const SIGNUP_STATUS_PATH = "/api/signup/status";

export async function readSignupOpen(fetcher: typeof fetch = fetch): Promise<boolean> {
  try {
    const res = await fetcher(SIGNUP_STATUS_PATH, { cache: "no-store" });
    if (!res.ok) return false;
    const body: unknown = await res.json();
    return typeof body === "object" && body !== null && (body as { open?: unknown }).open === true;
  } catch {
    return false;
  }
}

/**
 * Does the no-company screen offer "Create a new organization"? Only when the
 * answer is open: not while it waits (`null`), and not on "closed". The rule
 * is the same in both brands (task 6232).
 */
export function offersSignup(open: boolean | null): boolean {
  return open === true;
}

/** `null` until the answer comes, then the answer. */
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
