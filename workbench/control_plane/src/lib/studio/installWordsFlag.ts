/**
 * The flag of the plain-words install dialog (STU-UX-1, task 5592, dark by STU-LAND, task 5554).
 *
 * With `NEXT_PUBLIC_STUDIO_INSTALL_WORDS=1` at build time, the owner of an app installs it from
 * one button in the app bar ("Install for the team"). The button opens a dialog of six plain rows
 * (`InstallWords.tsx`), and the end date is one line in the "⋯" menu (`PackageLifetimeMenu.tsx`).
 * Off, the app page draws the install panel (`InstallConsent.tsx`) and the end-date bar
 * (`PackageLifetimeBar.tsx`) in the page, as before.
 *
 * This file imports nothing, so each caller can read it at no cost. Turning the flag on in
 * production is the `enforcement-flip` act, after the owner approves the captures.
 * Fence: the literal check in `InstallWords.test.tsx` and `publicFlags.test.ts`.
 */

/** True when the app page draws the plain-words install dialog. */
export const INSTALL_WORDS_ON = process.env.NEXT_PUBLIC_STUDIO_INSTALL_WORDS === "1";
