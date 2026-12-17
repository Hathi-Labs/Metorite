/**
 * Is self-serve signup open here? The client side of `GET /api/signup/status`
 * (tasks 6206 and 6232).
 *
 * It fails closed: an error, a refusal or an odd answer reads as "not open".
 * The one caller hides an act on "not open", and a hidden act is the safe
 * side. An offered act that leads to a closed door makes a circle.
 *
 * The Aroh chooser (task 6341) reads a second answer, below: it fails OPEN.
 * Only an explicit "off" hides "Start my company" there. On 2026-12-15 a
 * hidden way to start a company stranded a real Aroh prospect, and the
 * `/signup` page itself says so when signup is off. The default brand keeps
 * the fail-closed rule of task 6232, and the functions above, unchanged.
 *
 * Fence: `components/onboarding/noMembershipSignup.test.tsx`, and
 * `noMembershipChooserSignup.aroh.test.tsx` for the Aroh answer.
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

/**
 * The Aroh chooser's read (task 6341). Three answers: `true` (open), `false`
 * (the server said it is off) and `null` (no answer: an error, a refusal or
 * an odd body). The default brand never reads it.
 */
export async function readSignupAnswer(fetcher: typeof fetch = fetch): Promise<boolean | null> {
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
 * The state of {@link useSignupAnswer} before the answer comes. It is not
 * `null`, because `null` means "no answer" and shows the act. While it waits,
 * the chooser keeps the place of the Start card with a placeholder of the
 * same size, so the layout does not move under the cursor.
 */
export const SIGNUP_PENDING = "pending";

/** The answer of {@link readSignupAnswer}, or {@link SIGNUP_PENDING} while it waits. */
export type SignupAnswer = boolean | null | typeof SIGNUP_PENDING;

/**
 * What the Aroh chooser does with "Start my company" (task 6341):
 * - `"show"`: the live card. The server said open, or gave no answer.
 * - `"hide"`: no card. The server said that signup is off.
 * - `"pending"`: a placeholder of the same size, with no link, while the
 *   answer waits.
 */
export type SignupOffer = "show" | "hide" | "pending";

export function signupOffer(open: SignupAnswer): SignupOffer {
  if (open === SIGNUP_PENDING) return "pending";
  return open === false ? "hide" : "show";
}

/** {@link SIGNUP_PENDING} until the answer comes, then the answer (`null` when there is none). */
export function useSignupAnswer(): SignupAnswer {
  const [open, setOpen] = useState<SignupAnswer>(SIGNUP_PENDING);
  useEffect(() => {
    let live = true;
    void readSignupAnswer().then((value) => {
      if (live) setOpen(value);
    });
    return () => {
      live = false;
    };
  }, []);
  return open;
}
