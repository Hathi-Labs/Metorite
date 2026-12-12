/**
 * Is self-serve signup open here? The client side of `GET /api/signup/status`
 * (task 6206).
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

/** `null` until the answer comes, then the answer. With `ask` false it never asks. */
export function useSignupOpen(ask: boolean): boolean | null {
  const [open, setOpen] = useState<boolean | null>(null);
  useEffect(() => {
    if (!ask) return;
    let live = true;
    void readSignupOpen().then((value) => {
      if (live) setOpen(value);
    });
    return () => {
      live = false;
    };
  }, [ask]);
  return open;
}
