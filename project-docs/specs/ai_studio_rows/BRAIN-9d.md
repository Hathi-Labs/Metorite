# BRAIN-9d

Tier: STANDARD

Gate: AGENT-SAFE. After BRAIN-9a, and before the flip of `STUDIO_APP_EXPORTS_ORGS`

Task: 6777

## What

**The owner reads what an app gives to other apps at each publish.** BRAIN-9a names an export on the chat card and on the install card. This slice adds the two other ways to publish.

- **The publish dialog of the page.** `diffExports` of `manifestDiff.ts` gives one line for each record type: "lets other apps read «Bank account» in «Pay»". A field that goes gives "stops other apps from reading". The lines stand before the rest, so no cut hides one. A first version shows them too.
- **The answer of an outside publish.** The gateway adds `sync.exported`: each object and field that the new version gives and the live version did not (`app_exports.newly_given`). `studio_publish` of the agent edge passes it on as `exported`. With nothing new, the key is absent.

## Limits

The outside agent gets the names in the answer, so after the publish. The levels that go down in that answer are SHARE-2c-2d (lane `stu-share`).

## Done when

1. The dialog names each field of a new export, for a first version too, and says when one goes.
2. The answer of an outside publish names each new field, and only the new ones.
3. A test for each is red without its line.
4. The captures show the dialog in light and dark, at 1440 and 390.

## Verify with

`npx vitest run src/lib/studio/manifestDiff.test.ts`, `uv run pytest tests/unit/test_mcp_edge_studio_publish.py tests/unit/test_studio_exports_r8.py`.
