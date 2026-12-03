# CE-8

Tier: STD

Gate: AGENT-SAFE, with the UI gate. Task 4798. After CE-3, G5, G10 and G12. Task 4795 (STU-IDE-UX) sets its look

## What

**The layman review card** (§6.6.4, D245.5). One card shows each change in plain words, the manifest diff and the file diff, folded behind "Show code". The tests of G10 run before the card shows. One step undoes the last publish (G5)

## Done when

A member with no code skill reads a change that adds a module in plain words, sees that the tests passed, publishes and undoes. A version with code asks a holder of `studio:publish`. Fence: `src/lib/studio/reviewCard.test.ts`
