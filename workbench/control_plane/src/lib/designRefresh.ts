/**
 * The design refresh flag (AROH-8, Metorite task 4947).
 *
 * One refresh for both products, built in stages. Stage 8a is onboarding:
 * sign-in, the email code, the "no organization" page and the form that
 * creates an organization. The base is the Aroh design (Dewin-Solutions/
 * aroh-web, DESIGN.md): light, bright surfaces, bold type and one accent.
 * Per brand, only the mark, the name and the colours differ.
 *
 * `NEXT_PUBLIC_DESIGN_REFRESH=1` at `next build` turns it on. Unset, every
 * screen renders as before. The flag flip waits for the owner's answer on
 * epic 4236 (question c4c928c4).
 *
 * ⚠️ Read the literal `process.env.NEXT_PUBLIC_DESIGN_REFRESH`. Next inlines
 * only that form into the browser bundle (`publicFlags.test.ts`).
 */
import { arohLook } from "@/lib/brand";

export const DESIGN_REFRESH = process.env.NEXT_PUBLIC_DESIGN_REFRESH === "1";

/**
 * True when My Day draws the refreshed layout: the head band, the tiles, the
 * Overdue group and the calm empty states (task 7137). The Aroh flag turns it
 * on. `NEXT_PUBLIC_MY_DAY_REFRESH=1` turns on only this layout, so Metorite
 * gets it and keeps its own shell, colours and theme default.
 *
 * ⚠️ Only My Day reads it (`designRefresh.test.ts`). The literal read is the
 * one form that Next inlines.
 */
export const MY_DAY_REFRESH = DESIGN_REFRESH || process.env.NEXT_PUBLIC_MY_DAY_REFRESH === "1";

/**
 * True when onboarding draws in `OnboardingFrame`, and not in the classic
 * card. The refresh flag alone decides it, for both brands (AROH-11d, task
 * 6222): an Aroh build runs the Metorite flow, and the brand changes only the
 * skin of the frame.
 */
export function onboardingFrameOn(): boolean {
  return DESIGN_REFRESH;
}

/** The signed-out onboarding routes, which the refresh shows in light mode. */
const LIGHT_PATHS = ["/signin", "/signup"];

/**
 * True when the refresh shows `pathname` in light mode. The Aroh look has a
 * light and a dark form of onboarding, so an Aroh build forces nothing.
 */
export function refreshForcesLight(
  pathname: string | null,
  refresh: boolean = DESIGN_REFRESH && !arohLook(),
): boolean {
  if (!refresh || !pathname) return false;
  return LIGHT_PATHS.some((p) => pathname === p || pathname.startsWith(`${p}/`));
}
