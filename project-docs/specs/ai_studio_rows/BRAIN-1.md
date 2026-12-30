# BRAIN-1

Tier: HIGH

Gate: AGENT-SAFE. The flip is OWNER-GATE. Decide task 4399 before the flip: a reminder, a draft form and a new app draft still act with no card after a record read.

Task: 6533

Rung: 1 of the group. It ends in the demo of the group.

## What

**Mira knows the apps.** A chat turn holds one index line for each live app that the member can open. The line has the name, the purpose, the package id and the object names. So Mira finds an app when the member does not name it.

**Which turns.** A turn with words, in the member's own solo web chat, with a pack on. A room, a WhatsApp turn, a batch run, a delegated run and a skill test hold no block.

**This amends F10b.** F10b loads the skill of an app when the words name the app, and that match stays. The index adds text only. It loads no pack and no tool.

1. **One reader.** `gateway/studio/app_index.py` takes the merge of `studio/search.py::_candidates` out of that file. `search.py` calls it too, and its tests stay green. The merge gives two kinds of app:
   - The apps that the member owns, with a live version and no pause.
   - The installs that `resolve.visible_installs` gives the member. It leaves out an app that the member owns, and a draft install.
2. **The manifest is of the live or installed version, never of the draft.** The exposure is the one of the door: `viewer.installed_app` reads the same installs.
3. **The caps bind the chat block only.**
   - At most 20 apps. One of each 4 places goes to an install, so installs keep 5 of the 20 places.
   - At most 6 object names for each app, and 80 characters of purpose. The package list gives 140.
   - Each app gets its id and its name first. The free space then takes the objects, and last the purposes.
   - At most 3,000 characters for the block.
   - When apps are left out, one line gives the count.
4. **The text is data.** The rows sit in one `UntrustedFrame`.
   - A name must pass `skill_packs.check_viewer_name`, or the app gives no line.
   - The purpose shows for an owned app, and for an install that passes `resolve.org_install_approved`. Each other install gives its name, its id and its objects. This amends F10b-3 too, which reads approved installs only.
   - A purpose with a control or a hidden character is left out, and the line stays.
   - An object name must have the name grammar, and a declared list action must read the object.
5. **The rule beside the block** is our own text, outside the frame. When a question can be about the data of one of these apps, Mira reads that app first. She loads `studio-more` when the turn does not hold the record tools.
6. **Where it goes.** `_turn_with_skills` reads it in the tenant session of the turn, in a SAVEPOINT. The block goes in the run binding, as `SKILL_RECONNECT_KEY` does. The context adds it after the cache break. A delegated or spawned run drops the key.
7. **The cost.** One turn calls `visible_installs` once, shared with F10b-3. The index has its own `try`, so a fault of the skills read does not drop the block. Before the flip, measure a member with 200 installs (item 11 of F10b), and a member with 100 owned apps. Each statement of the read has 800 ms.
8. **The package list.** `GET /studio/packages?scope=seen` adds a second key, `installed`, to the list of today. The owned rows do not change, and they keep the drafts. `studio_package_get` with no id then also gives the installed apps, paged and in a frame. With the flag off, the answer is the one of today.
9. **The flag.** `STUDIO_APP_INDEX_ORGS`, empty by default. The read also needs `STUDIO_ORGS`, the pack `studio-more` in the allow list, and a member with `feature:studio`. `_apply_tool_packs` passes the allow list. The installed half also needs `PACKAGE_HOST_ORGS`.
10. **A fault** of the read gives no block, and one log line with the class of the error only.
11. **The writes of `studio-more`.** A record can hold text that another person wrote. So with the flag on, three writes always show their card. They are a skill save, a skill pause, and a keep or restore of an app. The chat is not marked, so its memory and its delegated runs do not change. Task 4399 holds the full mark, which also covers `STUDIO_APP_SKILLS_ORGS`.

12. **The rules of an app (task 6645).** The index loads no skill, so a rule of the app did not reach the chat. The Hiring app says: never tell an interview score, an offer amount or a rejection reason. With the flag on, `studio_record_list` repairs it, for an app that is installed already too:
    - Each read gives the rules of the app as `app_rules`, in a frame. Our note lets Mira use them for one thing: which values of THIS app stay out of the chat.
    - A read of an object that the skill does not read (`studio_manifest.skill_reads`) gives the rules first and no record. Mira then calls again with `rules_read`, when the rules let her. This binds each read mode. A skill that reads no object stops no read.
    - The records card of the web chat draws nothing for a call with `rules_read`, because its table shows each field.
    - The index keeps the name of each object. A skill lists what it does, not what is private. A shorter index hides the stock balances of the Operations app.

    ⚠️ The model says `rules_read`, so this is no access rule. The member can open each of these records. The rules also bind when the member asks for the notes: Mira then says that the values are in the app. The records card still shows each field of an object that the skill reads. A value that must reach no model takes a `sensitivity` (SHARE-2).

13. **The rules in each other answer (task 6984).** The same flag, `STUDIO_APP_INDEX_ORGS`, opens these three parts:
    - **The company search.** Each hit of an app with rules, found by its words or by meaning, carries them (`rules`), from the version that the member runs. Mira's answer shows the rules of each app one time, before the records. The line of each such record ends with `[app rules N]`. All rules together hold at most 24,000 characters. A record whose rules find no room shows no title and no passage.
    - **The answer of a record write.** The answer of an approved create, update or PDF carries `app_rules`, as a read does. When the rules cannot be read, the answer leaves the record out and still says `saved: true`.
    - **The step details of a chat.** Each reader of a shared chat can open a step. For an app with rules, the step ends after the rules (`acb_skills/ruled_steps.py`), and a marked hit shows no title and no passage. A page of a stored result (`read_tool_result`) and the output of `compute_run` hide their values too, when they come from such an answer. The step of a first read says "Read the rules of the app", and not that it failed.

    The name of a PDF holds the title of its record. So for an app with rules, the file card says "PDF" and not the name.

    Limits. A search hit gives the rules and the values together, so Mira reads both at once. An answer of `search_company` through the MCP carries no rules, because an outside agent has no index. The step still shows the words that a call sent, such as the values of a write or the code of a run. It also shows the output of a code run that holds the values in its own code. A file that Mira makes from the records holds their values. The output of a workflow run carries no rules. A chat of before this change keeps its old steps. The fence is `tests/unit/test_studio_ruled_answers.py`.

## Not in scope

The search of records (BRAIN-6), a new tool, a new pack, and a change of the F10b name match.

## Done when

1. A turn that names no app holds the line of an owned app and the line of an installed app.
2. On a real database, a second org and a member with no install get no line.
3. A draft, a paused app and an archived app give no line. A change of the draft changes no line.
4. A purpose that holds an order, a marker or a hidden character stays data or is left out.
5. With the flag off, no new statement runs, and the context keeps its bytes.
6. The caps hold for 60 apps, and 25 owned apps leave room for the installs.
7. The first read of `candidate_note` of the Hiring app gives the rules and no record.

## Verify with

```text
export METORITE_SCRATCH_SLOT=<slot>
eval "$(bash scripts/dev_db.sh --export)"
timeout 900 uv run pytest -q tests/unit/test_studio_app_rules.py tests/unit/test_studio_app_index.py tests/unit/test_studio_app_index_r8.py tests/unit/test_skill_packs.py tests/unit/test_package_skill_packs_r8.py tests/unit/test_flag_reload.py
```

Fences (R7): `tests/unit/test_studio_app_rules.py`, `tests/unit/test_studio_app_index.py` and `tests/unit/test_studio_app_index_r8.py` (R8, two orgs).
