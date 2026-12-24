# AF-5c

Tier: LOW

Gate: AGENT-SAFE. After AF-5b. No server change, no migration and no flag. It is dark behind `NEXT_PUBLIC_STUDIO_APP_FRAME`. **Status: BUILT 2026-12-01 (STU-AF5c, task 3257).** Fence: `realDoor.test.ts` (AF-5c).

## What

**The frame reads the `record` of the manifest** (task 3257). The object rows of `GET /api/studio/packages/{id}` have no `record`. `getPackage` in `lib/studio/realDoor.ts` copies `manifest.objects[].record` onto the row with the same name. `recordTabs` then sees a declared tab list. A `record` that is not an object is ignored.

## Done when

A declared `record.tabs` reaches the record page through `getPackage`. A row with no `record`, or with a bad one, keeps the default tabs.
