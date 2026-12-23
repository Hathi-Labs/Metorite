# BRAIN-1

Tier: HIGH

Gate: AGENT-SAFE

Task: 6533

## What

**Mira knows the apps.** Each turn of the main assistant holds one index line for each live app that the member can open: its name, its purpose, its package id and its object names. So Mira finds an app when the member does not name it.

**This amends F10b.** F10b loads the skill of an app when the words name the app. That match stays. The index adds the apps to the context. It loads no pack and no tool.

1. **One reader.** `gateway/studio/app_index.py` holds `list_apps(db, member)`. The chat turn and the package list both call it. It reads two things in the tenant session of the caller:
   - The apps that the member owns, with a live version, not paused and not archived. The filter is the one of `packages_store._APP_SKILLS_SQL`, with no need for a skill.
   - The installs that the sidebar shows the member (`resolve.visible_installs`), without the apps that the member owns and without a draft install.
2. **The manifest is of the live or installed version, never of the draft.**
3. **The caps.** At most 20 apps, owned first. At most 6 object names for each app, and at most 140 characters of purpose. The whole block is at most 3,000 characters. When apps are left out, one line gives the count and says to list the packages.
4. **The text is data.** The name and the purpose of an app can come from another member. The rows sit in one `UntrustedFrame`. A name must pass `skill_packs.check_viewer_name`, or the app gives no line. A purpose with a control or a hidden character is left out, and the line stays. An object name must have the name grammar.
5. **The rule beside the block** is our own text, outside the frame. It says: when a question can be about the data of one of these apps, read that app before you say that you do not know. Load the pack `studio-more` when the turn does not hold the record tools. Use the package id and an object name of the block.
6. **Where it goes.** Beside the skills read of `_tool_injection`, in the same tenant session and in a SAVEPOINT. The block goes in the run binding, as `SKILL_RECONNECT_KEY` does, and the context adds it after the cache break. A delegated or spawned run drops the key.
7. **The package list.** `GET /studio/packages?scope=seen` gives the rows of the same reader. `studio_package_get` with no id then also gives the installed apps in a frame, each with `access: viewer`.
8. **The flag.** `STUDIO_APP_INDEX_ORGS`, empty by default. It also needs `STUDIO_ORGS`, the pack `studio-more` in the allow list of the org, and a member with `feature:studio`. The installed half also needs `PACKAGE_HOST_ORGS`. Its flip is OWNER-GATE.
9. **A fault** of the read gives no block, and one log line with the class of the error only. The turn goes on.

## Done when

1. A turn that names no app holds the line of an app that the member owns, and of an app installed for them. On a real database, a second org and a member with no install get no line.
2. A draft, a paused app and an archived app give no line. A change of the draft changes no line.
3. A purpose that holds an order, a marker or a hidden character stays data or is left out.
4. With the flag off, no new statement runs, and the context keeps its bytes.
5. The caps hold for 60 apps.

Fences: `tests/unit/test_studio_app_index.py` and `tests/unit/test_studio_app_index_r8.py` (R8, two orgs)
