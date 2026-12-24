/**
 * The flag for the back row of the phone sheet (ONE-1d, task 5273, owner
 * answer 6bdc3d11 of 2026-12-05). Off, the sheet header is as before. On, a
 * phone sheet in its full form shows "← <page name>" above the header, and a
 * tap drops the sheet to its strip (`sheetBack.ts`).
 *
 * A file of its own, with no imports, as `myDayPeekFlag.ts` is. Turning it
 * on in production is the `enforcement-flip` act.
 */

/** Whether the phone sheet shows its back row, in this browser. */
export function sheetBackOn(): boolean {
  // The literal member expression, the one form Next inlines (publicFlags.test.ts).
  if (process.env.NEXT_PUBLIC_SHELL_SHEET_BACK === "1") return true;
  // ⚠️ Development and test builds ONLY: `localStorage["cc-shell-sheet-back"] = "1"`.
  if (process.env.NODE_ENV !== "production") {
    try {
      return typeof localStorage !== "undefined" && localStorage.getItem("cc-shell-sheet-back") === "1";
    } catch {
      return false;
    }
  }
  return false;
}
