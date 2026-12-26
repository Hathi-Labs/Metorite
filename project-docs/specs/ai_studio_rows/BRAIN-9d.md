# BRAIN-9d

Tier: STANDARD

Gate: AGENT-SAFE. After BRAIN-9a, and before the flip of `STUDIO_APP_EXPORTS_ORGS`

Task: 6777

## What

**The owner reads what an app gives to other apps at each publish.** BRAIN-9a names an export on the chat card and on the install card. This slice adds the two other ways to publish.

- **The publish dialog of the page.** `diffExports` of `manifestDiff.ts` gives one line for each record type: "lets other apps read «Bank account» in «Pay»". A field that goes gives "stops other apps from reading". The cut of 12 lines never hides a line of `OPENS`: a role that reads a sensitive field, more than one role together, a lower level, a change of who can see a record type, or an export. A first version shows them too. A label that shows nothing gives the key, and a label that two fields or two record types share gives both.
- **The answer of an outside publish.** The gateway adds `sync.exported`: each object and field that the new version gives and the live version did not (`app_exports.newly_given`). `studio_publish` of the agent edge passes it on as `exported`. With nothing new, the key is absent. The edge names it only for an organization of `STUDIO_APP_EXPORTS_ORGS`, so set that flag for both units.
- **The press on a prepared version (STU-MCP S3d).** The card of the owner says "Other apps can read «title» in «Invoice»", under "What this version opens" before the press. The outside agent gets `exported` with state `prepared` too.

## Limits

The outside agent gets the names in the answer, so after the publish. A repeat of a publish (`created` false) names nothing, and the schema says so. A prepared version has `created` false too, and it does name them.

⚠️ **Before the flip.** An outside publish that adds an export while the flag is off gives no name in its answer, and the flip then opens that export. So list the live versions with `exports` for the owner before the flip.

The levels that go down in that answer are SHARE-2c-2d (lane `stu-share`).

## Done when

1. The dialog names each field of a new export, for a first version too, and says when one goes.
2. The answer of an outside publish names each new field, and only the new ones.
3. A test for each is red without its line.
4. The captures show the dialog in light and dark, at 1440 and 390.

## Verify with

`npx vitest run src/lib/studio/manifestDiff.test.ts`, `uv run pytest tests/unit/test_mcp_edge_studio_publish.py tests/unit/test_studio_exports_r8.py`.
