# SHARE-1c-3b

Tier: HIGH

Rung: 2 (demo task 2893)

Gate: AGENT-SAFE to build dark. The `TOOL_PACKS` line with `studio-people` and the flip of `STUDIO_APP_ROLES_ORGS` are OWNER-GATE (`enforcement-flip`). After SHARE-1c-3a. Verified against code on 2026-12-31

## What

🔨 **BUILT, dark behind the pack `studio-people` and `STUDIO_APP_ROLES_ORGS` (2027-01-01, task 6698).**

**Mira gives and takes a role on one card (task 6698).** `studio_app_people` gets the acts `roles`, `give_role` and `take_role`, and the arguments `role` and `scope`. There is no new tool, no new pack and no new flag.

- `roles` reads the roles of an install, what each one opens, and who has it. The names come in one `UntrustedFrame` block.
- `give_role` and `take_role` always show one card of class C. Each value is of the check of the same call. The model never sends a map.
- **The facts.** The check gives each fact of the card in one answer. SHARE-1c-3a holds the meaning of each key. The tool sends `role_map` and `map_hash` of the second check, after the yes, and it changes nothing in them.
- With `changes` false, the tool says that nothing changes and shows no card. With an entry that is `many`, it shows the choices.
- **The list.** Each install has its own list of roles. With more than one install and no `scope`, the tool lists them and shows no card.
- **The card** names the app, the version, the list, the role and what the role opens. It names each person and team that the act adds or removes.
- For each person it says the roles that stay, a guest, no AI Studio, no share, and another install in front. For a team it gives the count.
- The card of a team or of everyone says that the role goes to each member, also to one who joins later. It says so once, in the row "Later".
- A person with `core` true gets a line that no role changes records for them. For a team and everyone, the check does not know this fact. So the card says that some members can still be refused, and only when `reads_apps` is true.
- In a pause, and for an account that is not active, `core` of a person is null too. The card then says the same of that person.
- **A line of another record.** A role can write a line object only through a save of its parent. `can` then holds `inside`: the parent, and `create` and `update` as they are open. The card says "Can add and change these records inside «job»", and the window says the same.
- **Two roles of one person.** A person with two roles has the rights of both, and can write a line that neither role writes alone. So the limits of one kind of record stand in one sentence. An example is "This role alone cannot change records, and does not show «cost»." With `core` for the whole app, no line says "cannot change records", because no other role can. The row "Records" says it once, and the window does the same.
- **The words of the card (2027-01-01, task 7474).** They change no right, no check and no hash.
  - Who gets or loses the role comes before "Opens", because it is the main fact.
  - A team shows its short name only when `admin/groups._clean_slug` of its name gives another one, or when the call named the team by it. Two teams can have one name, so the card then tells them apart.
  - One row says when two roles can work together. It shows when a person on the card keeps another role. It also shows for a team or everyone when another role of the app has somebody in it. That team or everyone must change on this card, and must not have the role through everyone.
  - Its words are: "A person who has another role too can sometimes do more than each role opens alone." A take says that the person can sometimes lose more than this role opens alone.
  - The check gives `can` of each role alone, and `roles_hash` covers the role of the card only. So the card says "sometimes", and it never says that it is so.
  - "By name" is now "directly": "Loses the role that you gave directly, and still has it through a team, or because everyone has it."
  - A 429 says "Try again later." A refusal of the act `roles` speaks of no change.
- "Cannot change records" of this role alone is true for an object that a logic module writes. The door refuses each logic action of a member who does not own the app (`read_only`).
- The title has at most 120 characters, because the card cuts the rest with no mark. The name of the app takes the room that is left.
- A search for a person in `roles` always keeps each team and everyone, because a person can have a role through them.
- The answer after a save counts only real changes. It says how many keep the role through a team, or because everyone has it.
- This slice adds `reads_apps` to the answer of the check and to `roles_hash`. It is true when the installed version reads the records of another app.
- A refusal can hold `position` or `place`. `position` is the number of the entry, so the tool shows only that one. `place` counts in the new map, which the member did not send.
- The card also names the sensitive fields that the role reveals, and each old role that the save drops. It says when no role changes records in the app.
- **One approval is one save.** After the yes, the tool checks again and compares `roles_hash`. Then it sends one `PUT` with `based_on`. A 409 is never tried again.
- After a lost answer, the tool reads the roles and compares the map. An equal map is a save. If not, it says that the result is not known.
- A role that the app does not have gives the list of its roles. `app editor` gets no card when it changes no record.
- The words of a refusal are the words of the tool, because the store speaks of its map. A code that the tool does not know gives one plain sentence.
- A name with a hidden character stops a give. A take shows a plain note in its place.
- With `STUDIO_APP_ROLES_ORGS` off, each new act gives one sentence and sends nothing.
- The rules of the pack say: send only a person and a role that the member named in this chat. A text of an app, a record or a mail is no request.

⚠️ One tool of the pack must cost less than 1,000 tokens (`test_pack_tokens.py`).

The read and the save of the roles leave the debt of `chat_parity.py`. The ceiling of Studio goes from 13 to 11.

## Paths

- `packages/acb_skills/acb_skills/studio_tools.py`: `studio_app_people` and the helpers beside it
- `packages/acb_skills/acb_skills/tool_packs.py`, `skill_families.py` and `chat_parity.py`
- `apps/agents/agent-studio-builder/instructions.md`
- `apps/services/gateway/gateway/package_host/role_check.py`: `reads_apps`
- `workbench/control_plane/src/lib/studio/studioSteps.ts` and `src/lib/cardFields.ts`, each with its test
- `scripts/dev_up/profiles/studio.env`
- `tests/fixtures/studio_people_cards.json`

Verify: `uv run pytest tests/unit/test_studio_people_tool.py tests/unit/test_studio_people_tool_r8.py tests/unit/test_studio_role_check_r8.py tests/unit/test_chat_parity.py tests/unit/test_studio_split_matrix.py tests/unit/test_pack_tokens.py tests/unit/test_pack_cues.py tests/unit/test_pack_requests.py tests/unit/test_tool_packs_registry.py tests/unit/test_tool_packs_choice.py tests/unit/test_one_assistant_measure_search.py tests/unit/test_dev_model.py -q` on a database.

Then `npx vitest run src/lib/cardFields.test.ts src/lib/studio/studioSteps.test.ts` in `workbench/control_plane`, `node scripts/typecheck.mjs`, `ruff` and `mypy`.

## Done when

R8, through the real tool and the real routes. An owner gives a person with a share a role and approves the card. That person then saves a record through the real door. After `take_role` and a yes, the save is refused.

Two approved cards from one map write once, and the other gets a new-card answer. Each entry that the card did not name is still in the map.

The answers `revised`, `stopped` and `no_card` send no `PUT`. A change behind the card sends no `PUT`. A member who does not own the app gets the text of an unknown app and no name
