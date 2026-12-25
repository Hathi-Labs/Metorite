# SHARE-3a-3

Tier: HIGH

Gate: AGENT-SAFE. After SHARE-3a-1. SHARE-3a-3b goes after SHARE-3a-3a

## What

**The chat twin of the control (task 6701).** Mira shares or unshares an app on a class C card that names each person. This row takes over J2b-3b (task 3090), so one row owns the act. The audit of 2026-12-24 split it in two.

**Out of both parts:** the teams, Everyone, the roles, Keep and the transfer of an app.

🔨 **SHARE-3a-3a is BUILT, no flag (2026-12-24).** It is the server half. No screen and no chat tool calls it yet.

Paths: `package_host/share_check.py`, and `check_share`, `share_package` and `unshare_package` of `routes/studio/packages.py`.

- `POST /studio/packages/{id}/share/check` takes `{"people": [name or address], "act": "share" or "unshare"}`, at most 10 people. With no `act` it is a share. It takes no lock and writes nothing.
- It runs the gates and the refusals of the act: the switches, the owner and `studio:publish`. A share also needs a kept install and the approval of a code app.
- **A match.** An address matches exactly. Each word of a name must equal a whole word of the display name. Case and accents do not count. `share_check` holds the rule. A typed `%` or `_` finds nothing special.
- `asked` holds one row for each entry, by `position`: `one`, `many` or `none`. A name shows at most 5 people, and `people_more` counts the rest.
- **Nobody.** A person who is suspended, invited, removed, unknown or of another company gets one text: "No active member of your organization matches." The status, the shape and the statements are the same too. The answer never repeats the entry.
- Each person has `email`, `name`, `has_studio` and `guest`. A person with no AI Studio can get a share. `guest` is a person who holds the guest role and no other role.
- **The role.** `roles` and `can_save` say what the person gets after the act. `resolve.member_roles` reads the role map of the install. `can_save` is true when `viewer.can_do` leaves a create or an update for some object. With `STUDIO_APP_ROLES_ORGS` off they are empty and false.
- **`can_save` can say yes when the door refuses.** `viewer.can_do` does not know each refusal, and its docstring owns the list. One example is a missing connection. Another is an action that sets a key that the role cannot write. A third is a required parent with a roll-up, when the role only reads that parent. A fourth is a required key that a rule over unread data blocks. The checks of PR 4996 found no case where it says no and the door saves.
- A share also says `shared` and `opens` for each person. `shared` is a share that the owner gave before. `opens` says how the person gets the app now: `org`, `group`, `share`, `other` or null.
- **`other`** is a way that the owner did not give, such as a private copy of the person. A share can name each colleague, so `other` then has no version. A card says "gets the app in another way" and no more.
- ⚠️ **A paused app** shows to nobody, so no install wins. `opens`, `keeps`, `roles`, `can_save` and `roles_lost` are then null, which means "not known". The hash moves when the pause ends.
- **The time.** The share holds the org lock while it builds the card. With 5,000 shares and 500,000 team memberships it holds the lock for about 0.1 s for 10 people, and up to 0.16 s for 50. The numbers come from a busy box, with and without table statistics. Each part reads the named people alone.
- A 422 for one entry has its `position` in the list, from 1, and never the text. The share itself sends no `position`.
- **The hash.** `share_hash` covers the app, the act, both versions, the app name, `kept`, `ends_at`, `paused` and each person. It is null unless each entry names one person.
- The share takes `version` and `share_hash` as optional keys, both or neither. It builds the same card again under its locks. A difference is 409 `version_changed` or `consent_changed`, and nothing is written. With no key it works as before.
- ⚠️ **The hash is no one-time approval.** After a share and an unshare the facts are the same again, so the old body works again.
- **The unshare.** Only a person with a share from the owner matches. An address with no share gets one text, and it never says if the person exists. A person whose account is not active matches by address only, with no name.
- `keeps` says how the person still gets the app after the unshare: `org`, `group` with the team, `other`, or null. `roles_lost` names the roles that the act takes. Read `paused` first.
- **An archived private install.** The check of a share and the share answer 409 `not_active`. An unshare works in each state, and `keeps` still names the org install or the team.
- ⚠️ The `DELETE` of a share takes no hash, because it only takes a right away. The tool sends the check again after the approval, and compares the hash.
- An outside agent and a sandbox get 401 at the door of the gateway. A dispatched run gets 404 on the check, the share and the unshare. The check is in `NEVER_ON_THE_EDGE`.
- ⚠️ A display name is text of another person. The answer does not remove a hidden character from it, so SHARE-3a-3b must refuse one.

**SHARE-3a-3b is open.** It is one chat tool, its dark pack and its card.

- The tool is `studio_app_people(package_id, act, people)` in `studio_tools.py`. The act is `list`, `share` or `unshare`. It takes no org and no member (R5). The hash does the work of a second approval, so it spends no `app_requests` row.
- The dark pack `studio-people` is off by default through `TOOL_PACKS`. It adds no flag.
- The card of a share names the app, its version, and each person with the address. It says who has no AI Studio, and that each later version comes too.
- After a 409 the tool shows a new card. It never tries again alone. For an app that is not kept, it says "Keep the app first".
- The unshare needs a card too. It says who keeps the app through a team or the company. After the act, the tool reads the audience again.
- ⚠️ Read `has_studio` first. `opens`, `keeps` and `can_save` do not look at it, so a person with no AI Studio cannot open the app or save in it.
- The card says each role that a person gets now, and if the person can save. It says who has the app already.
- The hash is no one-time approval. The tool uses one approval for one act, and never sends an old hash again.
- ⚠️ An owner with `studio:publish` sees `has_studio` and `guest` of a colleague with no share. The owner of Metorite confirms this before the flip.
- Before the flip, the owner also confirms "Metorite sends them no message", and the share to a person with no AI Studio.

Verify 3a-3a: `uv run pytest tests/unit/test_studio_share_check.py tests/unit/test_studio_share_check_r8.py tests/unit/test_studio_share_can_save_r8.py tests/unit/test_studio_package_share_routes_r8.py tests/unit/test_studio_package_audience_r8.py tests/unit/test_studio_route_gate.py tests/unit/test_mcp_edge_coverage.py -q` on a database.

Verify 3a-3b: `uv run pytest tests/unit/test_chat_parity.py tests/unit/test_studio_share_check_r8.py tests/unit/test_studio_split_matrix.py -q` on a database.

## Done when

An owner asks Mira to share an app with a person, approves the card, and the person opens the app. No name of another org ever shows
