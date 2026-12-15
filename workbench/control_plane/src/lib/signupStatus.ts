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
 * Before the answer comes, the hook gives `SIGNUP_PENDING`, a fourth state.
 * It is not `null`, because `null` means "no answer" and shows the act. While
 * it waits, the screen keeps the place of the Start card with a placeholder of
 * the same size, so the layout does not move under the cursor (review, task
 * 6341).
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

/** The state of the hook before the answer comes. */
export const SIGNUP_PENDING = "pending";

/** The answer of {@link readSignupOpen}, or {@link SIGNUP_PENDING} while it waits. */
export type SignupAnswer = boolean | null | typeof SIGNUP_PENDING;

/**
 * What the no-company screen does with "Start my company":
 * - `"show"`: the live card. The server said open, or gave no answer (task 6341).
 * - `"hide"`: no card. The server said that signup is off.
 * - `"pending"`: a placeholder of the same size, with no link, while the
 *   answer waits. Then the layout does not move when the answer comes.
 * The rule is the same in both brands.
 */
export type SignupOffer = "show" | "hide" | "pending";

export function offersSignup(open: SignupAnswer): SignupOffer {
  if (open === SIGNUP_PENDING) return "pending";
  return open === false ? "hide" : "show";
}

/** {@link SIGNUP_PENDING} until the answer comes, then the answer (`null` when there is none). */
export function useSignupOpen(): SignupAnswer {
  const [open, setOpen] = useState<SignupAnswer>(SIGNUP_PENDING);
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
