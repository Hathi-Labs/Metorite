/**
 * The flag of the sharing in the window "Who can use this app" (WS-STU SHARE-3a-2a, task 6861).
 *
 * With `NEXT_PUBLIC_STUDIO_SHARE=1` at build time, the owner of an app shares it with people, and takes a share back,
 * in that window. The button of the window then shows also when the roles are off. Off, the window is as before.
 *
 * The routes of the gateway check each act, so this switch gates the screen only. Turning it on in production is the
 * `enforcement-flip` act, after the owner approves the captures. One build has one value for all organizations.
 *
 * This file imports nothing. Fence: `publicFlags.test.ts` and `AppShare.test.tsx`.
 */

/** True when the window "Who can use this app" shares the app. */
export const SHARE_ON = process.env.NEXT_PUBLIC_STUDIO_SHARE === "1";
