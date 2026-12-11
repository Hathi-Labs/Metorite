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
 * True when onboarding draws in `OnboardingFrame`, and not in the classic
 * card: with the refresh flag on, or in a build with the Aroh look (AROH-10f,
 * task 6050, `aroh_look.md` §8.3). The look comes from `arohLook()`, the one
 * helper. This module makes no check of the brand of its own.
 */
export function onboardingFrameOn(): boolean {
  return DESIGN_REFRESH || arohLook();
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
