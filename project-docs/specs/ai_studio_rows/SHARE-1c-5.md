# SHARE-1c-5

Tier: HIGH

Rung: 2 (demo task 2893)

Gate: AGENT-SAFE to build. No migration. The flip is OWNER-GATE (`enforcement-flip`)

## What

**A run that holds text of an app of another member shows a card before a Studio write (task 7316).**

The owner of a shared app writes its name, its skill, its rules and its records. A run that holds such text asks the member before a Studio write, as a chat that read mail does.

**The switch.** The slice is behind `STUDIO_SHARED_TEXT_ASK_ORGS`, a list of org ids. It is off by default. `acb_common.studio_flags.shared_text_ask_on` is its one reader.

- Off means that each tool acts as before. It shows no other card and sends no other request.
- Each decision asks the switch. A flip is complete for each run that starts after it.
- A fault of the read gives off.
- To turn it on is a later decision. The slice adds one exception to the rule of 2026-12-07 that a file save shows no card. Vijay decides it for Metorite, and Ishaan decides it for Aroh. Each sees pictures of the cards first.

**The mark.** `acb_skills/shared_app_text.py` holds one object for each run. It holds one boolean, which goes from False to True only.

- The run binding is immutable, and each tool call runs in its own task. So the executor binds the object once, and a tool changes the object.
- `run_binding` gives the object of the parent to a delegated run. A mark of one shows in the other. A run with no parent gets a new object.
- `mark_shared_app_text` is the one writer, and `holds_shared_app_text` is the one reader. A frame with no object reads False.
- The mark is no grant and no refusal. It only makes a card show.
- See task 7402 before a flip.

**Part 1: the words of the member.** `_apply_tool_packs` sets the mark when the words name an app that another member owns.

- The source is the list of the named apps, and not the scope of [SHARE-1c-2](SHARE-1c-2.md). So the mark does not need `STUDIO_APP_ROLES_ORGS`.
- An app past the cap of the packs sets it, and so does an app that loads no pack. An apply that gives None keeps it.
- `run_agent_stream` and `_run_agent_inner` bind the object before the pack step and again in the full bind.

**Part 1b: a shared plain skill.** A skill that another member shares with the organization ([J2c](J2c.md)) puts its text in the turn too. `_turn_with_skills` sets the mark when the turn names such a skill, by its name or by its description.

- The owner is `Skill.owner_email`, and the compare is in lower case. An unknown owner sets the mark. No new read runs.
- The mark comes before the build and before the connection gate. A skill that does not load can still give its name to a line of the turn.
- A skill test run holds each write already, so it sets no mark.

The description of a shared app never names the app ([F10](F10.md), F10b-3). So such words load no text of the app, and they set no mark.

**Part 2: the writes that ask.** `_must_ask` of `studio_tools.py` is true when the chat says so, or when the run holds the mark and the switch is on. So each tool that asks in a chat that read outside mail asks here too.

- `_why_ask` gives the reason, and each card says the true one. When both facts hold, the card names the outside mail. One read of the switch serves the card and its words.
- `_chat_must_ask` keeps the check of the chat alone. The plan card and the publish read it. A plan has a card, and a publish has a card or the approval of the exact draft. So the mark adds no second card there.
- In a marked run the plan card says that a save can show one more card. Its facts, its limits and its hash stay as they are.
- A write of a Custom App reads `_must_ask` too, so it follows the same rule.
- `GROUPS` in the test file is the closed list of the Studio tools that write. A new tool needs a group there.

**Part 3: the ask for an approval, the logo and the graphic.** `studio_request_approval`, `studio_logo` and `studio_image` show no card in a clear chat. `_ask_first` makes each one show one card before its request.

- The rule is the mark, or text from outside (`egress.run_holds_mail`). It is not `_must_ask`, which also asks in each run that cannot show a card.
- A delegated batch run has a session of its own. So it reads the fact of the chat of its parent, which the run boundary binds (`chat_marked`). Turn on `STUDIO_SHARED_TEXT_ASK_ORGS` only for an org that has `HELD_CARD_WRITES_ORGS` on.
- The card names the app and the act. It shows the version, the hint or the subject. For a picture it says that the picture costs credits.
- The tool checks its arguments first. Then it reads the package for the name, only when it asks. An app of another member gets the words of the route and no card.
- A run that cannot show a card gets a refusal in plain words, and it sends nothing. A clear run sends its one request as before.

**Part 4: a read of an app of another member.** A tool that gives the text of such an app or skill to the model sets the mark first.

- `_mark_other_app` takes the answer of the package read and runs right after it. `access` "owner" is own. No `access` and a `status` is own, because the draft of the owner has that shape. Each other good answer sets the mark. A failed read gives no text and sets none.
- It covers the package read, each read of records, the app read, each record write and the PDF. The list of apps sets the mark for an installed app and for a row of another owner.
- A resend with a request id alone reads no package. When its answer holds a value, one read finds the owner, and a failed read sets the mark. That read runs only with the switch on. With `STUDIO_APP_INDEX_ORGS` on, the read of the rules is that read.
- A refused resend can give the message of a rule, which the owner of the app wrote. So a refusal with a message sets the mark in the same way, with one read at most.
- A saved view of another member sets the mark when the list shows it, or when an answer of a write gives its name. The route says it with `mine`.
- The card of a delete names no owner. So one read finds the owner when the card ends with no approval. The card of the end date reads the package already.
- `_mark_other_member` compares the owner of a row with the member, in lower case. The list of the shared skills uses it. So does a card of an approval or of a share that ends with no approval, because the answer then holds rows of the card.
- The list of the approvals sets the mark with one row or more. An app that names the member to run as them sets it through its package read.
- A Custom App names its owner in its own read, and the owner decides. The role does not decide. An answer of another part, or of a write, can hold text of the app. So one more read finds the owner, only with the switch on. A failed read sets the mark.
- The list of the Custom Apps sets the mark for an app of another member. A row of the pins names no owner, so it sets the mark.
- The list of the actions sets the mark for an export of an app of another member. The gateway puts `other_member` on each export row, and a missing key sets the mark.
- A ready app has no owner in the organization, and the card of a share of an own app names people only. Neither sets the mark.

**Part 5: the tools of each app in the scope.** The scope of a turn maps each named app to its record tools ([SHARE-1c-2](SHARE-1c-2.md)). With the switch on, `tool_packs.app_scope_refusal` also needs the tool in the set of that app.

- The set holds what the role and the skill of the app allow. A write that the skill does not list is refused in a mixed turn, and the member makes it in the app itself.
- A turn reads the rights of the first named apps only, up to the cap of the packs. A later app keeps its read tool. A new message that names only that app reads its rights.
- A tool out of the set gets words of its own, which name both ways. A value of another shape gets the same words.
- A call with a request id passes, as before. It runs only the stored call that the member approved.

**A card shows each word.** A chat that read outside mail refuses a card that cuts a long text. It also refuses a text with hidden characters. With the switch on, a marked run does the same. `_why_whole` gives the one reason, and the mail words win when both hold.

- The words for a long text name Studio, the App Workshop for a Custom App, and a new message as the ways. The words for hidden characters say to remove them, or to make the change in Studio. Nothing was changed in each case.
- A holder can still reject a share. The card of a reject says that it is cut, or it gives the count of the hidden characters. In a chat that read outside mail a reject stays as before.
- An approve of a share that does not fit keeps its own words, because a new message does not make it fit.
- The publish by plan follows the chat alone, as in part 2.
- A write of a Custom App uses the same `_card`. So in a marked run a card that would be cut is refused there too.
- A rename of a saved view is refused in a marked run when a name holds hidden characters. The words name Studio as the way. A delete shows its card with the count of the hidden characters.

**The company search.** `search_company` and `resolve_name` can give records of a Studio app. The gateway puts `other_member` on each Studio hit. It is True when the member does not own the app, and False for an own app.

- The value comes from the check that opens the app for the member (`is_viewer`). It never comes from the text of a record, and no switch turns it off.
- Both tools set the mark for a Studio hit with True or with no key. A hit of another source and a hit of an own app set none. The trace of a search holds no record, so it sets none.
- The text of an answer does not hold the key. The agent edge picks the keys that it sends, so its answer does not change.

**Part 6: the workflows and the code modules (task 7410).** A read that gives the text of a workflow or of a code module of another member sets the same mark. There is no second mark and no second switch.

- A workflow sets the mark by its owner. A module is of the member when the member made it and saved it last. The compare is in lower case, and an unknown writer sets the mark.
- Each save of a module writes its member to `provenance.saved_by`, and the other keys stay. `core.module_of_other_member` is the one rule for the module, its list, the catalog, the search and the helper.
- Each `studio_workflow_*` tool is in `READS` of `test_studio_shared_text_workflows.py`. A new tool needs a case there.
- The rows of the shown page set the mark. So does a refusal that shows the problems of a draft.
- The read of a write tool sets the mark before its card.
- The publish card sets the mark for each workflow name of another member that it uses. So does a workflow title of `studio_list_actions`.
- A safe test sets the mark by the `other_member` of its answer. With "Run again", a run of another member as the source makes the new run one of another member too. Each later read of the new run says it.
- The helper of `studio_workflow_build` reads the modules of the organization. Its answer says whether one was of another member.
- The runs of a record name a workflow and no owner, so each shown row sets the mark. The same holds for each app, skill and workflow of the used-by list of a connection.
- An event of a workflow in the office activity of `agent_registry_office` holds the name of the workflow, so it sets the mark.
- `list_workflows`, `run_workflow` and `get_workflow_run` of `workflow_tools.py` set the mark by the same rule. An error of a start that names a workflow carries its owner to the tool, and the tool prints no address.

**The field `other_member`.** These routes say it for the session member, as the exports of an app do:

- the run list, one run, and the steps of a run
- the check of a draft, a safe test, and the refusal of a draft with its problems
- a module, the module list, the modules of the catalog, and the module rows of its search
- the workflow rows of `GET /studio/actions`

It is a boolean and never an address. No tool sends one more request for it, with the switch on or off.

A run is of the member when three facts hold. The member owns the workflow. The member or the schedule started the run. The input came from the member. A hook, an event and an agent are unknown starters, so their runs say True. The steps and the check say it by the owner of the workflow.

The stored input of a safe test holds the fact of its source in the key `_other_member_input`. `start_run` writes it, and `runs._stored_input` takes it off each answer. The engine gets the input with no such key.

**Part 7: the app index of a chat turn (task 7410).** The index ([BRAIN-1](BRAIN-1.md)) shows a short row for each installed app of another owner. An app of the member gets a short row when another member published its live version. Both need the switch on.

- The row has no purpose, and its name has at most 60 characters, with an ellipsis. The id and the objects stay.
- `published_by` of the live version decides for an app of the member. An unknown publisher gives the short row.
- One statement reads the publishers of the own apps (`packages_store.version_publishers`). It runs with the switch on. With the switch off, the text of the index is the text of before.
- Only the index sends `short_others`. The search, the exports and the list with `scope=seen` keep the whole name and the purpose.
- `studio_package_get` with no id gives the whole name and the purpose of an installed app, and it sets the mark.

**The id of an export.** With `own_names`, `studio_list_actions` shows the id of an export as its title. The id holds the name of the object, which has at most 48 characters of a to z, 0 to 9 and `_`.

## Paths

- `packages/acb_common/acb_common/studio_flags.py`, `flag_registry.py` and `env_guard.py` beside it
- `packages/acb_skills/acb_skills/shared_app_text.py`
- `packages/acb_skills/acb_skills/studio_tools.py` and `studio_plan_card.py` beside it
- `packages/acb_skills/acb_skills/tool_packs.py`
- `packages/acb_skills/acb_skills/company_search_tools.py`, and `custom_app_tools.py`, `integrations_admin_tools.py` and `agent_registry_tools.py` beside it
- `core.py`, `runs.py`, `safe_test.py`, `modules.py`, `crud.py`, `catalog.py`, `search.py`, `copilot.py` and `service.py` in `apps/services/gateway/gateway/routes/workflows/`
- `apps/services/gateway/gateway/routes/studio/actions.py`
- `app_index.py` and `packages_store.py` in `apps/services/gateway/gateway/studio/`
- `_app_index.py` and `workflow_tools.py` in `apps/services/orchestrator/orchestrator/`
- `apps/services/gateway/gateway/retrieval/sources.py`, and `search.py`, `search_meaning.py`, `graph_records.py` and `app_exports.py` in `apps/services/gateway/gateway/studio/`
- `apps/services/orchestrator/orchestrator/executor.py` and `apps/services/orchestrator/orchestrator/_tool_injection.py`

Verify: `uv run pytest tests/unit/test_studio_shared_text_card.py tests/unit/test_skill_packs.py tests/unit/test_chat_packs_batch.py tests/unit/test_h201_run_context.py tests/unit/test_studio_shared_text_workflows.py tests/unit/test_studio_app_index.py tests/unit/test_workflows_run_steps.py -q`.

Verify on a real database (R8): `test_studio_app_index_r8.py`, `test_studio_catalog_r8.py`, `test_workflows_run_steps_r8.py`, `test_workflows_safe_test_r8.py` and `test_workflows_tool_rls_r8.py`.

## Done when

The words of a turn name an app of another member, and the run holds the mark. Two runs never share a mark, and a delegated run shares the mark of its parent. In a marked run each write tool of the list shows one card before its request. With the switch off, each tool sends the requests of before. The three tools of part 3 show one card in a marked run and in a run that holds text from outside. A read of an app of another member sets the mark, and a read of an own app sets none. A search of own apps and then a save shows no card. A read of a workflow or a module of another member sets the mark, and a read of an own one sets none. With the switch off, the app index has the text of before.
