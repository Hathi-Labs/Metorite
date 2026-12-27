# SHARE-3b-2

Tier: HIGH

Gate: AGENT-SAFE. After SHARE-3b-1. UI gate, D145 preview on task 6530

## What

**The sidebar half (task 6703).** A `launcher` app shows in the sidebar only when the member put a star on it. `starredHrefs` in `presets.ts` shows an app that it does not know today, so that rule changes for a launcher app. `isStarred`, `toggleStar`, `starsToSave` and `AppLauncher.tsx` follow the one rule. The desktop sidebar, the phone drawer and the Aroh sidebar share the seam.

A member may hide an app that the admin put in the sidebar, as today.

Verify: `npx tsc --noEmit && npx vitest run src/lib/shell src/lib/nav.test.ts` in `workbench/control_plane`.

## Done when

A launcher app shows only with a star, also for a new app and for a member with no saved stars. An app with no value draws the sidebar of today. The owner approves the preview
