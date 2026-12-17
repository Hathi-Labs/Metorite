# CRM gaps, 2026-12-11 (refreshed at 2026-12-12 03:18 IST)

This file is a research record (see `../README.md`). It owns no work and no status. Metorite holds the state (D118). `specs/crm_complete.md` and `specs/crm_conversational.md` own the scope.

**The answer.** The three plans now hold 127 promises. Of these, 32 are live on main and 43 are on main and dark. 1 is in an open pull request and 3 are in build. 39 are still open and 9 wait for the owner.

The first version counted 123 promises. The split of rungs 5 to 10 into slices added four rows.

The CRM plan has 68 promises (11 live, 29 dark, 1 in an open PR, 3 in build, 19 open, 5 owner). The web forms plan has 47 (21 live, 11 dark, 14 open, 1 owner). The brand plan has 12 (3 dark, 6 open, 3 owner). 

The imported org has no true history yet. The funnel and the win rate stay wrong until the owner runs three acts.

Base: `origin/main` at `fa568efab5`.

The first version of this page read `a7d4345dd6` at 07:00 UTC on 2026-12-11. Since then, main took #4386 (batch 4), #4444 (batch 5), #4451 (batch 6) and #4480 (batch 7, squash `7f8e157633`, 01:49 UTC on 2026-12-12). #4488, #4494 and #4496 are joined into batch 8 and are merging. #4466, #4470 and #4483 merged after the first refresh.

This refresh read the code paths and the log of main. It did not read the board.

The state words are these.

"Live" means a member can use it on main with no flag, or the flag is on by a recorded decision. "Dark" means the code is on main and a flag is off. "Open PR" means a pull request holds it and it is not merged. "In build" means a branch exists and no pull request is open. "Open" means no code and no pull request. "Owner" means the owner must decide or act first.

I did not read the production flags. See "Not checked".

## Production

Production serves `606b698590`. The release run applied it at 12:33 UTC on 2026-12-11. The 13:30 and 21:30 UTC release runs did not start. Nothing that merged after `606b698590` is live. That covers #4386, #4444 and #4451 if they merged after it. I did not find the cause, and I do not guess one.

A "live" row below means live on main. Read it as "ships at the next release that runs", unless the row says that production has it.

## 1. The full CRM plan

Source: `../crm_full_plan_2026-12/index.html`. Rungs 2 to 4 are cut into slices. Rungs 5 to 10 now have slices in `specs/crm_complete.md` (#4455).

| Promise (what a person gets) | State | Task or PR | Next slice and question for the owner |
|---|---|---|---|
| A true win rate, because imported deals get a close date | owner | WS-26f f4, code on main | Apply the close-date fix for the imported org, after its dry run? |
| A funnel that narrows, built from Zoho stage history. A converted lead opens its deal | dark | #4386 (task 5884, `zoho_history.py`) | Give the date when the Zoho account ends. The read must run before it. The run is an owner act |
| The imported CRM reads clean | live | #4340 (task 6054) | |
| The Zoho switch for the mirror org that stays on Zoho | owner | tasks 806, 803 | Run the switch for that org? |
| A website lead keeps its source at the top of its card | dark | #4386 (task 6055), `CRM_TOUCH_ORGS`, migration 714 | Flip after the owner looks |
| Source as a filter and a group, by meaning | dark | #4386 and #4444 (task 6056), `CRM_VALUE_GROUPS_ORGS`, migration 713 | An admin approves the groups. It spends decide-tier credits |
| The Results tab counts answers by source tag | live | #4224 (task 5012) | |
| "Connect a website": install steps and a "Connected" mark | live | #4295 (task 5015) | |
| The bell names a form row and a waiting-mail row correctly | open | task 5567. `feed.ts` and `myDay.ts` still hold "New from a form" | Slice 2d |
| The one-line script loads from the public forms address | live | #3739 (task 4938) | |
| A visitor post is accepted by the forms host | owner | task 4938 | Is `GATEWAY_SESSION_SECRET` a real value on the box? I did not post a form |
| Web forms, the public door and the thank-you mail on for every org | live | D266. Not read on the box | |
| An optional captcha on a form | open | no task | |
| Captures of dark mode, compact density, a mirror org and the form screens | open | slice 2e, no task | |
| Won and Lost stages at the end of the board, and a setup check for look-alike stages | live | #4348 (task 6057). The board option is off by default | Make "Won and Lost at the end" the default for every board? |
| Colour follows the kind of a stage | live | #4340 | |
| The chat edits the stages of one pipeline | open | task 4102. I found no pipeline argument on `crm_edit_status` | Slice 3c |
| A stage editor for each pipeline | dark | #4386 (task 2042), `CRM_STAGE_EDIT_ORGS` | `PipelineSettings.tsx` still shows "later release" text when the flag is off |
| An admin creates a lead pipeline or a deal pipeline and points a form at it | live | #1934, #4224, `CRM_PIPELINES_ORGS` | |
| A lead pipeline feeds a deal pipeline, Convert uses it, the Leads board picks a pipeline | live | #4382 (task 2045). Visible with no new flag | |
| Move a deal to another pipeline | owner | task 2043 | Which change-history rule applies to a move between pipelines? |
| Reports and forecast for each pipeline | live | #4386 (task 2046). The reports are not dark | |
| The CRM Home: forecast and overview as the first screen | dark | #3698, #3758, `APP_HOME_ORGS` | Flip for each org that has it off. The home box cannot reach production |
| The journey log: stage id, pipeline id, a row on create | dark | #4354 (task 6058), `CRM_JOURNEY_LOG_ORGS`, migration 701 | |
| One entry row for each record that exists, dated by its true date | dark | #4386 (`journey_backfill.py`) | The run on the imported org is an owner act, after the dry run |
| Five CRM events for workflows | dark | #4376 (task 6060), `CORE_EVENTS_ORGS` | Check `WORKFLOW_UNATTENDED_ORGS` first. D266.3 lists 16 ids, and `*` does not work for it |
| The funnel route: chains of pipelines, steps, drop-off records | dark | #4386 (task 6059), `CRM_FUNNEL_ORGS` | |
| The Funnel screen with the drop-off list | dark | #4386 and #4451 (slice 4d) | |
| The conversion strip between board lanes | dark | #4451 (slice 4e) | |
| The chat answers "where do website leads drop off?" | dark | #4451 (slice 4f, tool `crm_funnel`) | |
| A journey strip on each record | dark | #4386 (task 6105), `CRM_JOURNEY_STRIP_ORGS` | |
| Time in stage | dark | #4444 (task 6112), `CRM_STAGE_TIME_ORGS` | |
| A flow chart: source to lead outcome to deal outcome, and cumulative flow | dark | #4444 (task 6113), `CRM_FLOW_ORGS` | |
| Cohorts and source to revenue | dark | #4444 (task 6126), `CRM_COHORTS_ORGS` | Money care: a reviewer reads the revenue sums |
| Saved funnels pinned to the CRM Home | dark | #4444 (slice 5e), `CRM_SAVED_FUNNELS_ORGS`, migration 717 | |
| The chat's scripts read CRM rows | dark | #4444 (slice 5f), `metorite_door.py` reads | |
| Import CSV and Excel with a field map and duplicates | dark | #4444 (task 6107), `CRM_IMPORT_ORGS`, migration 716 | |
| Find duplicates and merge them | dark | #4480 (slice 6b), `CRM_MERGE_ORGS`, migration 741, flip task 6192 | |
| Bulk edit: owner, stage, tag | dark | #4451 (task 6130), `CRM_BULK_EDIT_ORGS`, migration 726 | Tags are on main in #4480, dark |
| A recycle bin | dark | #4451 (task 6114), `CRM_RECYCLE_BIN_ORGS`, migration 727 | |
| Tags and segments | dark | #4480 (slice 6e), `CRM_TAGS_ORGS`, migration 740, flip task 6193 | |
| Erase a person (DPDP) and delete one submission | open | task 5017. #4259 is not in the log of main | Find why #4259 is not on main |
| A first-run path for a new org | open | rung 6 | |
| Funnels and journey over a Zoho or Salesforce copy, with history | dark | #4483 (slice 7a, task 6145), `CRM_MIRROR_JOURNEY_ORGS`, owner-only `CRM_MIRROR_HISTORY_ORGS`, flip task 6182 | 7b (#4496) is approved and verified, joined into batch 8, merging |
| A mirror org gets forms: the lead is written to Zoho or Salesforce | open | slice 7c | Consent and the first real write are owner acts |
| Reps see the Salesforce copy | owner | slice 7e (MIR-Q6) | The rule is an owner decision |
| The Salesforce copy on the CRM boards | open | slice 7d (task 4711) | |
| The Salesforce copy, admin only | dark | `SALESFORCE_MIRROR_ORGS` | |
| HubSpot and Pipedrive adapters | open | later than rung 7 | |
| A task names its customer | dark | #4466 (slice 8a, task 6141), `CRM_TASK_LINKS_ORGS`, migration 730, flip task 6185 | |
| Follow-ups in Tasks | open | slice 8b (task 663). It waits for 8a | |
| Meetings from Calendar on the record | open PR | #4488 (slice 8c), `CRM_MEETINGS_ORGS`. Approved and verified, joined into batch 8 (`crm-batch8`), merging | |
| A workflow step that creates a lead, moves a stage or adds a follow-up | open | slice 8d (CRM-M14) | |
| Studio charts over CRM data, and a Studio app tab on a deal | open | slice 8e, 8f, 8g | |
| A workflow step "send to a web address" on a CRM event | open | rung 8 | |
| A company makes its own CRM module, with list, record and settings screens | dark | #4329, #4352, `CRM_MODULES_ORGS` | Look at it, then flip |
| The Explore builder | in build | slice 9a, a session on the owner's laptop | |
| Targets | in build | slice 9c (task 2593), same session | |
| Stage-exit rules on the screen | in build | slice 9d, same session | |
| Your number on the CRM Home | open | slice 9b. It waits for 9a | |
| Forecast categories and a report each Monday | open | slice 9e and later | |
| Campaigns, scopes | open | slice 10i (M8, M6) | |
| Stuck-deal cards, assignment rules, and the "Best first" lead order | open | slices 10a, 10b. 10c "Best first" (#4494, `CRM_LEAD_POINTS_ORGS`) is approved and verified, joined into batch 8, merging | |
| Products on a catalog | dark | `CRM_PRODUCTS_ORGS` | A decision on price books and quotes |
| Prices on products, quotes with an accept link, GST invoice, payment link | open | slices 10f, 10g, 10h. No quote table on main | 10h is an owner slice |
| A lead from a new mail sender | dark | `CRM_AUTO_LEAD` | |
| The customer card, WhatsApp, email templates, calls and renewal quotes on the record | open | slices 10d, 10e | |
| The three CRM forecasts, the leaderboard and the win/loss report on each screen | live | built before 2026-12-09 | |

## 2. The web forms plan

Source: `../web_forms_2026-12/index.html`, and `specs/crm_conversational.md` CRM-M10.

| Promise (what a person gets) | State | Task or PR | Next slice and question for the owner |
|---|---|---|---|
| Step 0: a form opens on its public address and sends a lead | owner | #3739, task 4938 | See `GATEWAY_SESSION_SECRET` in section 1 |
| Make a form in the CRM: pick questions, set the owner, publish | live | #3571 and later | |
| Your colours, logo, headline and button words, five looks, two columns | live | #4238 (task 5891) | |
| The builder no longer says "Only you see this name" when the headline shows | live | `FormEditor.tsx` | |
| A lead pipeline picker in the builder | live | #4224 | |
| Website steps for WordPress, Wix, Shopify and more | live | #4224, #4295 | |
| A list of answers, with counts for each source tag | live | #4224 | |
| The thank-you mail screen | live | #4234 (task 5351) | A mail needs the mailbox owner for each form |
| Build a form by talking to Mira | live | #4256 (task 5905) | |
| A test answer shows where it would go, and keeps nothing | live | #4056 | |
| Read the logo, colours and font from your website once | open | task 3043 (brand kit, spec only) | |
| Any pipeline for a lead or deal form, by product | live | #4272 (tasks 5894, 5895) | |
| One form feeds several pipelines, by the answer to one question | live | #4272 | |
| Your own module is a destination for a form | dark | #4336 (task 5896), `CRM_MODULES_ORGS` | |
| "New module" made from the questions of a form | dark | #4365 (task 5897), `CRM_MODULES_ORGS` | |
| A live form can send new answers to a new place, old answers stay | live | #4272 | |
| A deleted pipeline: the answer lands in the default place, marked "Needs a fix" | live | #4272 | |
| A person is one person across forms | live | dedupe by email, then phone | |
| The start box: one sentence or a template, and four steps | dark | #4386 (task 6089), `CRM_FORM_STUDIO_ORGS` | The owner sees the captures first (D218) |
| Duplicate a form, and "closes on" a date | dark | #4386 (task 6089) | |
| Click a part of the real page to edit it | open | WF-3b, task 5899 | |
| A sixth look (picture) and the layouts: one line, one question at a time | open | WF-3e, task 5899. I did not verify branch `crm-form-layouts` | |
| Popup button and side tab | dark | #4480 (WF-3e), `CRM_FORM_KIT_ORGS`, flip task 6124 | |
| More questions: choose many, rating, a hidden value from the link | open | WF-3d, task 5899 | |
| "Show a question only if ..." | open | WF-3d | |
| A question that takes a file from the visitor | open | WF-3f, task 5899 | Which file types, which size, how long to keep, who reads them? |
| Edits of a live form wait as a draft until "Update" | dark | #4386 (WF-3c), `CRM_FORM_DRAFT_ORGS` | May the chat save to the draft with no card? Default: yes for free keys |
| A history with "Go back to this version" | dark | #4386 (`form_versions.py`) and #4451 (History panel) | |
| A second editor is told before anything is overwritten | live | `NewerVersionNotice.tsx` | |
| Pause, resume and close a form | live | `forms.py` | |
| A form made in the chat draws as a picture in the chat | open | WF-6b, task 5906 | |
| A landing page made from the chat | dark | #4327 (task 5900), `CRM_FORM_LANDING_ORGS` | |
| Edit a landing page by hand | dark | #4338 | |
| Pictures on a landing page | dark | #4353 (migration 702) | |
| An operator takes one public form down | live | #4363 | |
| A first landing page from a brochure or a web page, by AI | open | task 5900, later part. No code found | |
| A readable address for a landing page, and an address of your own | open | "Later" in the plan | |
| Results: sent, for each source | live | #4224 | |
| Results: how many answers became deals | dark | #4386 (task 6091), `CRM_FORM_RESULTS_ORGS` | |
| Results: saw the page, started the form | open | WF-5b, task 5901 | Is a count with no person allowed? May the page send "started"? If not, ship "saw" only |
| "118 people stopped at the phone number. Make it optional?" | open | not in a slice | |
| One view from the first visit to the paid invoice | open | joins rung 4 and the funnel | |
| Script, iframe, link and QR code | live | #3776 | |
| Spam dropped, one record for a double send, a retry that never sends twice | live | #4013, #4019, #4161 | |
| A public post waits at most 1 second for a row lock | live | #4387 | |
| Keep your own form, one line sends a copy | open | "Later" in the plan | |
| A tablet mode, booking, tickets, more languages | open | "Later" in the plan | |

## 3. The brand and proposals plan

Source: `../brand_and_proposals_2026-12/index.html`. A plan only. I checked the code for each step, and I did not read the board. The 2026-12-11 state holds, except that the library page AM-2a (task 6146) merged as #4470, dark.

| Promise (what a person gets) | State | Task or PR | Next slice and question for the owner |
|---|---|---|---|
| A deleted chat keeps its files | dark | #4331 (task 6041), `ARTIFACT_REGISTRY_ENABLED`, migration 694 | The handover says this flag stays off for now |
| The Artifacts list shows documents, with search and filing | dark | #4470 (AM-2a, task 6146), library page, merged. Tasks 206, 5762 stay open | |
| One document editor beside the chat | open | step 2 | |
| A Brand page, filled in from your website and a few files | open | tasks 3041, 3043, 3044 | |
| Prices and pictures on products | dark | `CRM_PRODUCTS_ORGS` | |
| A quote on a deal with GST, a number and versions | open | step 4. No quote table on main | |
| A proposal written from the mail and notes of one deal | open | tasks 3042, 2725 | |
| A real PowerPoint or Word file in your own template | open | task 3045 | |
| A customer page with an Accept button | open | step 7 | Approve a new public page first |
| Keep older versions of a document (storage cost) | owner | `artifact_management.md` section 13 Q6 | Keep the last five of each, and every version that was sent? |
| Rename Artifacts to Documents | owner | plan page | Rename it? |
| Where the prices, brochures and old quotations are today | owner | plan page | Is it a books system, a spreadsheet, a drive or sent mail? |

## What the owner decides

Each flag ships OFF. A flip needs a dated line in `.claude/OWNER_GRANTS.md`. That window runs to 2026-12-30. Name the flag and the box in the same message (`CLAUDE.md` section 3a). A flag that reaches a real person or moves money stays with the owner.

| Switch | What it shows | What it needs first |
|---|---|---|
| `CRM_TOUCH_ORGS` | Source and first touch at the top of a lead and a deal | #4386 on production, migration 714 applied |
| `CRM_VALUE_GROUPS_ORGS` | Groups of look-alike lead sources, in filters, reports and the chat | #4386 on production, migration 713 applied, an admin to approve the groups. It spends decide-tier credits |
| `CRM_JOURNEY_LOG_ORGS` | Nothing to see. It writes the entry and move rows | The release serves everywhere (spec rule), so an old gateway never meets the new rows |
| `CRM_FUNNEL_ORGS` | The Funnel screen, the board strip and the chat tool | #4386 and #4451 on production. The journey log on. The backfill run (owner act). The Zoho history read (task 5884) for a true funnel in the imported org |
| `CORE_EVENTS_ORGS` and `WORKFLOW_UNATTENDED_ORGS` | Workflows that start on a CRM event | #4376 on production (it is on main, and production serves `606b698590`). `STATE.md` says no stored workflow listens to the five events yet |
| `CRM_FORM_STUDIO_ORGS` | The start box, templates, duplicate and "closes on" | #4386 on production. The owner sees the captures first (D218) |
| `CRM_FORM_RESULTS_ORGS` | Answers that became deals, for each source | #4386 on production |
| `CRM_FORM_LANDING_ORGS` | Landing pages made in the chat, edited by hand, with pictures | The release with migration 702 served. The owner looks at a page first |
| `CRM_MODULES_ORGS` | Your own CRM modules, and "New module" from a form | #4365 on production. The owner looks first (HANDOVER.md) |
| `APP_HOME_ORGS` | The CRM Home as the first screen | A session on a machine that reaches production |
| `CRM_PRODUCTS_ORGS` | The product catalog | A decision on price books and quotes |
| `SALESFORCE_MIRROR_ORGS` | The admin-only Salesforce copy | A Salesforce account for a test |
| `CRM_AUTO_LEAD` | A lead from a new mail sender | A decision, because it can make a record from a stranger's mail |
| `ARTIFACT_REGISTRY_ENABLED` | A deleted chat keeps its files | The handover keeps it off |
| Board option "Won and Lost at the end" | A default of the board for every org | The owner decides the default (`crm_complete.md` 3a) |

Owner acts that are not flags:

- The close-date fix, the Zoho history read (with the end date of the Zoho account), the journey backfill, the Zoho switch for the mirror org.
- The change-history rule for moving a deal between pipelines (task 2043).
- A real `GATEWAY_SESSION_SECRET` on the box.
- The answers on WF-5b (a count with no person), WF-3f (a file from a visitor) and WF-3c (the chat saves to the draft).
- The three open questions of the brand plan.

## The ten biggest gaps, in order of value to a sales team

1. The imported org has no true history. The close-date fix is an owner act. The Zoho history read and the backfill are on main and dark. The owner runs them.
2. Production does not serve main. The release runs of 13:30 and 21:30 UTC did not start. Every row marked "dark" or "live" above waits for a release.
3. The funnel, the drop-off list, the journey strip, the flow chart and the cohorts are on main and dark. Each needs a flag flip and the owner's look at the captures.
4. A person can import a file, bulk edit and use a recycle bin on main, dark. Merge of duplicates and tags are on main in #4480, dark.
5. Forms: the start box, the draft until "Update" and the history are on main and dark. Click-to-edit, more questions, the file question and "saw and started" are open.
6. A mirror org gets none of this. #4483 (7a) keeps the moves, dark. Funnel for a mirror (7b), the form lead write (7c) and the Salesforce boards (7d) are open.
7. A task names its customer on main, dark (#4466, 8a). Follow-ups (8b) and workflow steps (8d) are open. Meetings (8c) are in batch 8, merging.
8. Numbers you shape: Explore, targets and stage rules are in build on the owner's laptop. The CRM Home tile (9b) and the Monday report (9e) are open.
9. No quote. Products are dark, and no quote table exists.
10. No campaign, score, assignment rule or stuck-deal nudge, and a workflow cannot write a CRM record.

## Where the spec and the code disagree

- The slice headers of `crm_complete.md` on main are stale. Slices 5b to 5f, 6a, 6c and 6d still say "BUILT, awaiting merge". #4444 and #4451 merged them. Slice 3a says "BUILT" and #4348 merged it. Slices 3d, 3g, 4a and 4a-b need a "MERGED" line too.
- `crm_complete.md` 4b lists the five events as workflow triggers. `STATE.md` (05:50 on 2026-12-11) said no stored workflow can listen to them yet. I did not run a workflow to settle it.
- `crm_complete.md` 4a-b names a "backfill route". `journey_backfill.py` is on main now. I did not run it.
- `PipelineSettings.tsx` keeps the "later release" text for an org off `CRM_STAGE_EDIT_ORGS`. The text is right for that case.
- #4259 (erase a person) is not in the log of main. The earlier page called it "in review". It may be closed or still open. I did not read it.
- The plan page says the forms flags are off. D266 says `*`. The spec section 10 already notes this.
- `evals/one_assistant_measure/prod_flags.json` is dated 2026-11-17 and holds no forms, journey or Home flag. It is no source for today.

## Not checked

- The production flag values. No machine here reaches the box.
- The cause of the missed release runs.
- A real form post on production.
- Rung 0 (tasks 1827, 2313, 1444, 1570) and the board state of every task.
- Whether `CORE_EVENTS_ORGS` holds an org today.
- The content of the three open pull requests beyond their titles, and the branches `crm-meetings` and `crm-form-layouts`.
- Any screen in a browser. I read code, the log of main and the pull request list only.
