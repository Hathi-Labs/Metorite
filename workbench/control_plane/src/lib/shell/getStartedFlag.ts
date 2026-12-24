/**
 * The flag for the Get started card on My Day (`onboarding.md` §6, OB-1b).
 * Off, My Day draws no card and makes no setup request. The card reads
 * `GET /api/shell/setup` and the `setup` key of the member's prefs.
 *
 * Turning it on in production is the `enforcement-flip` act.
 */

/** Whether My Day draws the Get started card in this browser. */
export function getStartedCardOn(): boolean {
  // The literal member expression, the one form Next inlines (publicFlags.test.ts).
  if (process.env.NEXT_PUBLIC_GET_STARTED_CARD === "1") return true;
  // ⚠️ Development and test builds ONLY: `localStorage["cc-get-started-card"] = "1"`.
  if (process.env.NODE_ENV !== "production") {
    try {
      return typeof localStorage !== "undefined" && localStorage.getItem("cc-get-started-card") === "1";
    } catch {
      return false;
    }
  }
  return false;
}

/** The flag as the SERVER render sees it: the build-time value only. */
export function getStartedCardOnServer(): boolean {
  return process.env.NEXT_PUBLIC_GET_STARTED_CARD === "1";
}
