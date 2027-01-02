# SHARE-3a-2e

Tier: STANDARD

Rung: 2 (demo task 2893)

Gate: AGENT-SAFE. After SHARE-3a-2b. It merges dark. Verified against code on 2026-12-31

## What

🔨 **BUILT, dark behind `NEXT_PUBLIC_STUDIO_SHARE` and the pack `studio-people` (2026-12-31, task 7211).** It changes words only. It opens no right, and it adds no flag, no route and no migration.

**1. The version of a team.** The card of a team said that the team stays on its version until the owner presses Update. That is true for a plain publish only.

- A plain publish moves the private install of the owner, and the people of a share with it. An install of a team or of the company stays.
- A publish that also moves the data runs `packages.py::_migrate`. When a team or the company has another version, the version waits as a prepared version. No install moves yet.
- The press of the owner on that version moves each of these installs, in the same transaction (`_land`, `_open_installs`, `_move_installs`). It leaves out an archived install. An install that is paused moves, and it stays paused.
- When one install has no right, no consent or no approval, the whole publish stops. No install moves.
- A restore of a backup does the same when it makes an older version live again (`backups.py::_restore_installs`). A restore of the version that is live moves no install.

The card now says all three: a plain publish, a publish that also moves the data, and the restore. `appPlaceModel.ts::laterWords` holds the words.

The share card of the chat had the same fault in its line "Later versions". It now says the same, when a team or the company comes before the share. A copy of another member does not move, so the line of that copy stays as it was.

**2. Who can change records.** `core` of `share/check` is a fact about ONE person (`viewer.core_app`). With an older version of another app, one person is closed while the next one can write. So "Nobody but you can change records in this app" was false on the card of a person.

- The card of a person now speaks of that person only: `appShareModel.ts::CORE_PERSON_LINE`, and `_ppl_rights` in the chat.
- The card of a team or of everyone keeps the sentence about all people (`CORE_CARD_LINE`). Its `core` comes from the roles route. That is `viewer.copy_rule(...).closed`, which is the same for all people. The roles tab (`CORE_LINE`) reads the same fact.

**Not changed.** The audience says "The team Sales stays on version 2. The newest version is 3." That names the state of now, and it promises nothing about the next publish.

**Repaired on 2027-01-01 (task 7406).** A member whom `core` closes read "You can read this app. Only its owner can change it." in the app itself. That sentence can be false in the same way. The member now reads `doorWords.ts::CORE_CLOSED_SENTENCE`, which speaks of that member only.

**The reason (task 7474).** Each sentence of `core` said "CRM records, tasks or the records of another app". An app that reads a connected service can close too (CONN-1). Each one now says "because it reads, or has read, records from outside the app". An older version that a person uses can read them too, so the words hold for it.

## Paths

- `workbench/control_plane/src/lib/studio/appPlaceModel.ts` and `appShareModel.ts`, each with its test
- `packages/acb_skills/acb_skills/studio_tools.py`: `_ppl_rights`, `_ppl_share_rows` and `_PPL_DATA_MOVE`
- `tests/unit/test_studio_people_tool.py` and `tests/fixtures/studio_people_cards.json`
- `apps/services/gateway/gateway/package_host/share_check.py`: the docstring only

Verify: `npx vitest run src/lib/studio/appPlaceModel.test.ts src/lib/studio/appShareModel.test.ts src/lib/cardFields.test.ts` in `workbench/control_plane`. Then `uv run pytest tests/unit/test_studio_people_tool.py -q`.

## Done when

The card of a share with a team says what a publish that moves the data does to the version of the team. The card of a person says only what is true for that person, in the window and in the chat, with one meaning. A test covers each of the two cases
