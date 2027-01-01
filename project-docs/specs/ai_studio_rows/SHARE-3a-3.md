# SHARE-3a-3

Tier: HIGH

Gate: AGENT-SAFE. After SHARE-3a-1. SHARE-3a-3b goes after SHARE-3a-3a

## What

**The chat twin of the control (task 6701).** Mira shares or unshares an app on a class C card that names each person. This row takes over J2b-3b (task 3090), so one row owns the act. The audit of 2026-12-24 split it in two.

**Out of both parts:** the teams, Everyone, the roles, Keep and the transfer of an app.

🔨 **SHARE-3a-3a is BUILT, no flag (2026-12-24).** It is the server half. The chat tool of SHARE-3a-3b calls it, and no screen does.

Paths: `package_host/share_check.py`, and `check_share`, `share_package` and `unshare_package` of `routes/studio/packages.py`.

- `POST /studio/packages/{id}/share/check` takes `{"people": [name or address], "act": "share" or "unshare"}`, at most 10 people. With no `act` it is a share. It takes no lock and writes nothing.
- It runs the gates and the refusals of the act: the switches, the owner and `studio:publish`. A share also needs a kept install and the approval of a code app.
- **A match.** An address matches exactly. Each word of a name must equal a whole word of the display name. Case and accents do not count. `share_check` holds the rule. A typed `%` or `_` finds nothing special.
- `asked` holds one row for each entry, by `position`: `one`, `many` or `none`. A name shows at most 5 people, and `people_more` counts the rest.
- **Nobody.** A person who is suspended, invited, removed, unknown or of another company gets one text: "No active member of your organization matches." The status, the shape and the statements are the same too. The answer never repeats the entry.
- Each person has `email`, `name`, `has_studio` and `guest`. A person with no AI Studio can get a share. `guest` is a person who holds the guest role and no other role.
- **The role.** `roles` and `can_save` say what the person gets after the act. `resolve.member_roles` reads the role map of the install. `can_save` is true when `viewer.can_do` leaves a create or an update for some object. With `STUDIO_APP_ROLES_ORGS` off they are empty and false.
- **`can_save` can say yes when the door refuses.** `viewer.can_do` does not know each refusal, and its docstring owns the list. One example is a missing connection. Another is an action that sets a key that the role cannot write. A third is a required parent with a roll-up, when the role only reads that parent. A fourth is a required key that a rule of a parent object over unread data blocks. The checks of PR 4996 found no case where it says no and the door saves.
- A share also says `shared` and `opens` for each person. `shared` is a share that the owner gave before. `opens` says how the person gets the app now: `org`, `group`, `share`, `other` or null.
- **`other`** is a way that the owner did not give, such as a private copy of the person. A share can name each colleague, so `other` then has no version. A card says "gets the app in another way" and no more.
- ⚠️ **A paused app** shows to nobody, so no install wins. `opens`, `gets`, `keeps`, `roles`, `can_save`, `can_delete` and `roles_lost` are then null, which means "not known". The hash moves when the pause ends.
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
- ⚠️ A display name is text of another person. The answer does not remove a hidden character from it. The tool of SHARE-3a-3b does that.

🔨 **SHARE-3a-3b is BUILT, dark (2026-12-25).** It is one chat tool, its dark pack and its card.

Paths: `studio_tools.py::studio_app_people`, the pack `studio-people` in `tool_packs.py` and `skill_families.py`, and `studioSteps.ts`.

**What a member sees.** An owner asks Mira to share an app with a person. One card names the app, each person and what each person may do. After the approval, the person has the app. No screen is part of this slice.

- **The tool.** `studio_app_people(package_id, act, people)` has the acts `list`, `share` and `unshare`. It takes no org and no member (R5). It spends no `app_requests` row.
- **The pack.** `studio-people` is off by default through `TOOL_PACKS`. It has no surface, it is not in `FOLLOWS`, and it adds no flag. With the pack off, no run holds the tool.
- **The list.** It reads each page of the audience and gives the counts. The counts of people are of the shares alone. The frame also holds the `words` of the server, so the answer says when a team or everyone has the app. A long list says how many people it does not show. A name in `people` finds one of them.
- **A name.** A name that fits two people gives the choices and no card. Nobody gives the one text of the server.
- **The share card.** Each value is of the check of the same call. The card names the app and the live version. For each person, it says these facts in this order:
  1. The name and the address.
  2. No AI Studio, so the person cannot open the app.
  3. A guest.
  4. How the person has the app now.
  5. That the share changes nothing now, when another copy stays in front.
  6. The roles, and if the person may add, edit or delete records.
- The card also says "They also get each later version that you publish", the end date and "Metorite sends them no message". For a paused app it says "not known", and it names no role.
- **A later version with code.** Each share card adds "A later version with code must be approved first. Until then they may not be able to run it." `packages_store.runnable_tool_files` holds that rule. An app can get its first code later, so the card says it for each app.
- **One approval is one act.** The share sends the `version` and the `share_hash` of the check of the call. A 409 is never tried again. The member gets a new card on a new call.
- **Not kept.** The tool says "Keep the app first". It never keeps the app.
- **Untrusted text.** `hidden_text.py` is the one rule. A legal joiner of Persian, Hindi or an emoji passes, and the card shows it. A person name and a team name take the strict mode, which refuses a joiner beside a Latin letter. A share with a hidden character in the app name, a person name or a team name shows no card. A card that is too long is not shown.
- ⚠️ **The unshare shows a card for a hidden character too.** It gives a plain note in place of the name. Without this rule, a person could keep a share with a bad name.
- **The unshare card** says who loses the app, who keeps it and how, and which roles go. It says which of these roles a new share gives again, because the app gives them to everyone or to a team of the person. For an account that is not active, it says "This account is not active now. Your share goes." When the role map of the share names a person, the card says that this entry in the role list of the share goes. It leaves the sentence out when it names a lost role that a new share does not give again. It promises no role from a team or the company, because a team install in front can stop it. It says so for an account that is not active, for a person who keeps the app through a team, and in a pause. A role on the map of a team or of the company stays. After the approval, the tool checks again and compares the hash. Then it sends one `DELETE` for each person, and it reads the audience again.
- ⚠️ **The `DELETE` for each person is its own transaction.** When one fails, the tool stops. The answer counts the shares that came back.
- **No address in a log line.** The `DELETE` also takes the `user_id` of the check, because a server logs each path. An id that names no member of the org answers `removed: false`. An id that took nothing writes an audit row with no person. A share whose person has no member row goes by the address, as before.

**What the server half got in this slice.**

- `can_delete` stands beside `can_save`, from the same answer of `viewer.can_do`. It is null for a paused app, and the hash covers it. ⚠️ `can_save: false` does not mean read only.
- `gets` says how each person gets the app after the share. When its `through` is not `share`, another copy still wins.
- `user_id`, `active`, `roles_back` and `named_role` stand on each person of an unshare. The hash covers each one.

**The parity rows.** `chat_parity.py` holds four rows for `studio_app_people`: the audience, the share, the check and the unshare. SHARE-1g-2 and SHARE-3a-2a added them with their screens.

**What the owner of Metorite confirms before the flip.** The flip is one `TOOL_PACKS` line with `studio-people`.

⚠️ `TOOL_PACKS=*` turns this pack on too, with no line of its own. ⚠️ A run that holds `agent_registry_set_skills` sees the slug `studio-people` in the text of that tool, also when the pack is off. A test holds that text equal to `SKILL_FAMILIES`. The other dark packs are there too. To take a slug out needs a second list or a flag that hides the pack, so it stays.

1. "Metorite sends them no message" is right for a share and for an unshare.
2. A share to a person with no AI Studio is allowed, and the card says so.
3. An owner with `studio:publish` sees `has_studio` and `guest` of a colleague with no share.
4. An owner sees when a person already has the app in another way. The card never says whose copy it is.

Verify 3a-3a: `uv run pytest tests/unit/test_studio_share_check.py tests/unit/test_studio_share_check_r8.py tests/unit/test_studio_share_can_save_r8.py tests/unit/test_studio_package_share_routes_r8.py tests/unit/test_studio_package_audience_r8.py tests/unit/test_studio_route_gate.py tests/unit/test_mcp_edge_coverage.py -q` on a database.

Verify 3a-3b: `uv run pytest tests/unit/test_studio_people_tool.py tests/unit/test_studio_people_tool_r8.py tests/unit/test_studio_share_can_save_r8.py tests/unit/test_studio_share_check_r8.py tests/unit/test_chat_parity.py tests/unit/test_studio_split_matrix.py -q` on a database.

## Done when

An owner asks Mira to share an app with a person, approves the card, and the person opens the app. No name of another org ever shows
