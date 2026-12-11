# CRM gaps, 2026-12-11

This file is a research record (see `../README.md`). It owns no work and no status. Metorite holds the state (D118). `specs/crm_complete.md` and `specs/crm_conversational.md` own the scope.

**The answer.** The three plans make 123 promises. 30 promises are live. 14 are built and switched off, 12 are in review, 59 are not started and 8 wait for the owner.

The CRM plan alone has 64 promises (4 needs the owner, 35 not started, 9 live, 9 in review, 7 built but switched off). The web forms plan has 47 (1 needs the owner, 21 live, 17 not started, 5 built but switched off, 3 in review). The brand plan has 12 (2 built but switched off, 7 not started, 3 needs the owner). The imported org has no true history. The funnel and the win rate stay wrong until the owner runs three acts.

Date and base: `origin/main` at `a7d4345dd6`, 2026-12-11 07:00 UTC. Production served `fa0e23298d` at that time (`/version`). A row marked "ships at the next release" is on main and not yet on production. A pull request can merge after this date. Read each row with its pull request page.

The word "live" means that a member can use it on main without a flag, or that the flag is on by a recorded decision. The word "switched off" means that the code is on main and a flag is off. I did not read the production flags today. See "Not checked".

## 1. The full CRM plan

Source: `../crm_full_plan_2026-12/index.html`. Rungs 2 to 4 are cut into slices. Rungs 5 to 10 are one line each in the plan, so each line here is one promise of that line.

| Promise (what a person gets) | State | Task or PR | Question for the owner |
|---|---|---|---|
| A true win rate, because imported deals get a close date | needs the owner | WS-26f f4, code on main | Apply the close-date fix for the imported org, after its dry run? |
| A funnel that narrows, built from Zoho stage history. A converted lead opens its deal | not started | task 5884 (no route on main) | Q10 is answered (the team works in Metorite). Give the date when the Zoho account ends, because the read must run before it |
| The imported CRM reads clean: no system fields, one name for a person, muted "No next step" | live | #4340 (task 6054) | |
| The Zoho switch for the mirror org that stays on Zoho | needs the owner | tasks 806, 803 | Run the switch for that org? |
| A website lead keeps its source at the top of its card, and the deal keeps it | in review | #4392 (task 6055), flag `CRM_TOUCH_ORGS`, migration 705 | |
| Source as a filter and a group, by meaning ("Website" and "WebSite Visit" count as one) | in review | #4360 (task 6056), flag `CRM_VALUE_GROUPS_ORGS`, migration 703 | |
| The Results tab counts answers by source tag | live | #4224 (task 5012) | |
| "Connect a website": install steps and a "Connected" mark | live | #4295 (task 5015) | |
| The bell names a form row and a waiting-mail row correctly | not started | task 5567 (labels still read "New from a form" in `feed.ts` and `myDay.ts`) | |
| The one-line script loads from the public forms address | live | #3739 (task 4938). `embed.js` answers 200 on 2026-12-11 | |
| A visitor post is accepted by the forms host | needs the owner | task 4938 | Is `GATEWAY_SESSION_SECRET` a real value on the box? With the default, no post is accepted. I did not post a form to test it |
| Web forms, the public door and the thank-you mail on for every org | live | D266. Not read on the box today | |
| An optional captcha on a form | not started | no task | |
| Captures of dark mode, compact density, a mirror org and the form screens | not started | slice 2e, no task | |
| Won and Lost stages at the end of the board, and a setup check for look-alike stages | live | #4348 (task 6057). The board option is off by default | Make "Won and Lost at the end" the default for every board? |
| Colour follows the kind of a stage (open, won, lost) | live | #4340 | |
| The chat edits the stages of one pipeline | not started | task 4102. `crm_edit_status` has no pipeline argument | |
| A stage editor for each pipeline | not started | task 2042. `PipelineSettings.tsx` still says "a later release" | |
| An admin creates a lead pipeline or a deal pipeline and points a form at it | live | #1934, #4224, flag `CRM_PIPELINES_ORGS` | |
| A lead pipeline feeds a deal pipeline, Convert uses it, the Leads board picks a pipeline | in review | #4382 (task 2045). It is visible with no new flag | Approve the captures before the merge (STATE.md, 07:32) |
| Move a deal to another pipeline | needs the owner | task 2043 | Which change-history rule applies to a move between pipelines? |
| Reports and forecast for each pipeline | in review | #4357 (task 2046). CI is green | |
| The CRM Home: forecast and overview as the first screen | built but switched off | #3698, #3758, flag `APP_HOME_ORGS` | Flip it for each org that has it off. The home box cannot reach production |
| The journey log: stage id, pipeline id, a row on create | built but switched off | #4354 (task 6058), flag `CRM_JOURNEY_LOG_ORGS`. Ships at the next release | |
| One entry row for each record that exists, dated by its true date | not started | slice 4a-b. No route on main | Say "Run the journey backfill for the imported org" after the dry run |
| Five CRM events for workflows: lead made, deal made, stage changed, won, lost | built but switched off | #4376 (task 6060), flag `CORE_EVENTS_ORGS`. Ships at the next release | Check `WORKFLOW_UNATTENDED_ORGS` first. D266.3 lists 16 ids, and `*` does not work for it |
| The funnel route: chains of pipelines, steps, drop-off records | in review | #4361 (task 6059), flag `CRM_FUNNEL_ORGS` | |
| The Funnel screen with the drop-off list | in review | #4386 (task 6059), stacked on #4361 | |
| The conversion strip between board lanes | in review | #4386 | |
| The chat answers "where do website leads drop off?" with the same numbers | in review | #4386 (tool `crm_funnel`) | |
| A journey strip on each record | not started | rung 5, no task | |
| A flow chart: source to lead outcome to deal outcome | not started | rung 5. No Sankey kind in the chart code | |
| Cumulative flow and cohorts | not started | rung 5 | |
| Source to revenue | not started | rung 5 | |
| Saved funnels pinned to the CRM Home | not started | rung 5 | |
| The chat's scripts read CRM rows | not started | rung 5. No CRM operation is on the door | |
| Import CSV and Excel with a field map and duplicates | not started | task 2735, CRX-2. The only CSV import on main is in Studio | |
| Find duplicates and merge them | not started | rung 6 | |
| Bulk edit: owner, stage, tag | not started | rung 6 | |
| A recycle bin | not started | rung 6 | |
| Tags and segments | not started | rung 6 | |
| Erase a person (DPDP) and delete one submission | in review | #4259 (task 5017) | |
| A first-run path for a new org: add a form, add a pipeline, import a file | not started | rung 6 | |
| Funnels and journey over a Zoho or Salesforce copy, with history | not started | rung 7 | |
| A mirror org gets forms: the lead is written to Zoho or Salesforce | not started | rung 7. The source seam has no write operation | |
| Reps see the Salesforce copy | not started | rung 7 (MIR-Q6) | |
| The Salesforce copy, admin only | built but switched off | flag `SALESFORCE_MIRROR_ORGS` | |
| HubSpot and Pipedrive adapters | not started | rung 7 and later | |
| A workflow step that creates a lead, moves a stage or adds a follow-up | not started | rung 8 (CRM-M14) | |
| The CRM through the MCP door and Studio charts over CRM data | not started | rung 8 | |
| A Studio app adds a tab to a deal | not started | rung 8 | |
| Follow-ups in Tasks and meetings from Calendar | not started | task 663 | |
| A workflow step "send to a web address" on a CRM event | not started | rung 8 | |
| A company makes its own CRM module, with list, record and settings screens | built but switched off | #4329, #4352, flag `CRM_MODULES_ORGS` | Look at it, then flip |
| The Explore builder, dashboard tiles, targets, forecast categories, stage-exit rules | not started | rung 9, task 2593. Nothing of these on main | |
| Scheduled reports | not started | rung 9 | |
| Campaigns, lead score, assignment rules | not started | rung 10 (M8) | |
| Stuck-deal cards and sales nudges | not started | rung 10 (M7) | |
| Products on a catalog | built but switched off | flag `CRM_PRODUCTS_ORGS` | |
| Quotes with an accept link, GST invoice, payment link | not started | rung 10. No quote table on main | |
| A lead from a new mail sender | built but switched off | flag `CRM_AUTO_LEAD` | |
| Scopes: mine, my team, everyone | not started | rung 10 (M6) | |
| WhatsApp, email templates, calls and renewal quotes on the record | not started | rung 10 | |
| The three CRM forecasts, the leaderboard and the win/loss report on each screen | live | built before 2026-12-09 | |

## 2. The web forms plan

Source: `../web_forms_2026-12/index.html`, and `specs/crm_conversational.md` CRM-M10.

| Promise (what a person gets) | State | Task or PR | Question for the owner |
|---|---|---|---|
| Step 0: a form opens on its public address and sends a lead | needs the owner | #3739, task 4938 | See the question on `GATEWAY_SESSION_SECRET` in section 1 |
| Make a form in the CRM: pick questions, set the owner, publish | live | #3571 and later | |
| Your colours, logo, headline and button words, with five looks and two columns | live | #4238 (task 5891) | |
| The builder no longer says "Only you see this name" when the headline shows | live | `FormEditor.tsx` (`NAME_HIDDEN`) | |
| A lead pipeline picker in the builder | live | #4224 | |
| Website steps for WordPress, Wix, Shopify and more, with "Connected" turning green | live | #4224, #4295 | |
| A list of answers, with counts for each source tag | live | #4224 | |
| The thank-you mail screen | live | #4234 (task 5351). A mail needs the mailbox owner for each form | |
| Build a form by talking to Mira. A draft needs no approval, going live asks | live | #4256 (task 5905) | |
| A test answer shows where it would go, and keeps nothing | live | #4056 | |
| Read the logo, colours and font from your website once, and keep them as the brand | not started | task 3043 (brand kit, spec only) | |
| Any pipeline for a lead or deal form, by product | live | #4272 (tasks 5894, 5895) | |
| One form feeds several pipelines, by the answer to one question | live | #4272 (`form_routing.py`) | |
| Your own module is a destination for a form | built but switched off | #4336 (task 5896), flag `CRM_MODULES_ORGS` | |
| "New module" made from the questions of a form | built but switched off | #4365 (task 5897), flag `CRM_MODULES_ORGS`. Ships at the next release | |
| A live form can send new answers to a new place, old answers stay | live | #4272 (`TARGET_KEYS` takes the change) | |
| A deleted pipeline: the answer lands in the default place, marked "Needs a fix", with a task | live | #4272, `form_lead.py` | |
| A person is one person: the same contact for the event, the quote and the sale | live | dedupe by email, then phone | |
| The start box: one sentence or a template, and four steps | in review | #4393 (task 6089), flag `CRM_FORM_STUDIO_ORGS` | |
| Duplicate a form, and "closes on" a date | in review | #4393 (the `closes_at` column is on main) | |
| Click a part of the real page to edit it | not started | WF-3b, task 5899 | |
| A sixth look (picture) and the layouts: one line, one question at a time | not started | WF-3e, task 5899 | |
| Popup button and side tab | not started | WF-3e, second pull request | |
| More questions: choose many, rating, a hidden value from the link | not started | WF-3d, task 5899 | |
| "Show a question only if ..." | not started | WF-3d | |
| A question that takes a file from the visitor | not started | WF-3f, task 5899 | Which file types, which size, how long to keep, who reads them? |
| Edits of a live form wait as a draft until "Update" | not started | WF-3c, tasks 5899, 5671 | May the chat save to the draft with no card? Default: yes for free keys |
| A history with "Go back to this version" | not started | WF-3c. The server writes history rows (#4231). The History tab is task 5671 | |
| A second editor is told before anything is overwritten | live | `NewerVersionNotice.tsx` | |
| Pause, resume and close a form | live | `forms.py` | |
| A form made in the chat draws as a picture in the chat | not started | WF-6b, task 5906. A builder works on it, nothing is pushed | |
| A landing page made from the chat | built but switched off | #4327 (task 5900), flag `CRM_FORM_LANDING_ORGS` | |
| Edit a landing page by hand | built but switched off | #4338 | |
| Pictures on a landing page | built but switched off | #4353 (migration 702). Ships at the next release | |
| An operator takes one public form down | live | #4363 | |
| A first landing page from a brochure or a web page, by AI | not started | task 5900, later part. I found no code for it | |
| A readable address for a landing page, and an address of your own | not started | "Later" in the plan | |
| Results: sent, for each source | live | #4224 | |
| Results: how many answers became deals | in review | #4394 (task 6091), flag `CRM_FORM_RESULTS_ORGS` | |
| Results: saw the page, started the form | not started | WF-5b, task 5901 | Is a count with no person allowed? May the page send "started"? If not, ship "saw" only |
| "118 people stopped at the phone number. Make it optional?" | not started | not in a slice | |
| One view from the first visit to the paid invoice | not started | joins rung 4 and the funnel | |
| Script, iframe, link and QR code | live | #3776 | |
| Spam dropped, one record for a double send, a retry that never sends twice | live | #4013, #4019, #4161 | |
| A public post waits at most 1 second for a row lock | live | #4387. Ships at the next release | |
| Keep your own form, one line sends a copy | not started | "Later" in the plan | |
| A tablet mode that clears after each visitor, booking, tickets, more languages | not started | "Later" in the plan | |

## 3. The brand and proposals plan

Source: `../brand_and_proposals_2026-12/index.html`. A plan only. I checked the code for each step, and the board was not read.

| Promise (what a person gets) | State | Task or PR | Question for the owner |
|---|---|---|---|
| A deleted chat keeps its files | built but switched off | #4331 (task 6041), flag `ARTIFACT_REGISTRY_ENABLED`, migration 694 | The handover says this flag stays off for now |
| The Artifacts list shows documents, with search and filing | not started | tasks 206, 5762 | |
| One document editor beside the chat | not started | step 2 | |
| A Brand page, filled in from your website and a few files | not started | tasks 3041, 3043, 3044 | |
| Prices and pictures on products | built but switched off | flag `CRM_PRODUCTS_ORGS` | |
| A quote on a deal with GST, a number and versions, sent from your mailbox | not started | step 4. No quote table on main | |
| A proposal written from the mail and notes of one deal | not started | tasks 3042, 2725 | |
| A real PowerPoint or Word file in your own template | not started | task 3045 | |
| A customer page with an Accept button | not started | step 7 | Approve a new public page first |
| Keep older versions of a document (storage cost) | needs the owner | `artifact_management.md` section 13 Q6 | Keep the last five of each, and every version that was sent? |
| Rename Artifacts to Documents | needs the owner | plan page | Rename it? |
| Where the prices, brochures and old quotations are today | needs the owner | plan page | Is it a books system, a spreadsheet, a drive or sent mail? |

## What the owner decides

Each flag ships OFF. A flip needs a dated line in `.claude/OWNER_GRANTS.md`. That window runs to 2026-12-30. Name the flag and the box in the same message (`CLAUDE.md` section 3a). A flag that reaches a real person or moves money stays with the owner.

| Switch | What it shows | What it needs first |
|---|---|---|
| `CRM_TOUCH_ORGS` | Source and first touch at the top of a lead and a deal | #4392 merged, migration 705 applied, #4382 merged (it is stacked) |
| `CRM_VALUE_GROUPS_ORGS` | Groups of look-alike lead sources, in filters, reports and the chat | #4360 merged, migration 703 applied, an admin to approve the groups. It spends decide-tier credits |
| `CRM_JOURNEY_LOG_ORGS` | Nothing to see. It writes the entry and move rows | The release serves everywhere (spec rule), so an old gateway never meets the new rows |
| `CRM_FUNNEL_ORGS` | The Funnel screen, the board strip and the chat tool | #4361 and #4386 merged. The journey log on. The backfill run (owner act). The Zoho history read (task 5884) for a true funnel in the imported org |
| `CORE_EVENTS_ORGS` and `WORKFLOW_UNATTENDED_ORGS` | Workflows that start on a CRM event | #4376 on production. `STATE.md` says no stored workflow listens to the five events yet |
| `CRM_FORM_STUDIO_ORGS` | The start box, templates, duplicate and "closes on" | #4393 merged. The owner sees the captures first (D218) |
| `CRM_FORM_RESULTS_ORGS` | Answers that became deals, for each source | #4394 merged |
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

1. The imported org has no true history. The close-date fix is an owner act. The Zoho history read and the backfill are not built.
2. No lead has a source on its card, and the chat cannot count website leads. #4392 and #4360 fix this, and both are still in review.
3. The funnel and the drop-off list are not on main. #4361 and #4386 are in review, and the journey log is dark.
4. A converted lead does not land in the deal pipeline it feeds. #4382 is in review, and the owner must approve the captures.
5. Forms are on for every org, but a person cannot make one in two minutes. #4393 (start box) is in review. Edits that wait for "Update" are not started.
6. No way to bring data in or clean it: no import, merge, bulk edit, recycle bin or tags.
7. No view of what works for a form beyond "sent". "Became deals" is in review, and "saw" and "started" wait for the owner.
8. A mirror org gets none of this. No history read, no push of a form lead, and the Salesforce copy is admin only.
9. No quote. Products are dark, and no quote table exists.
10. No campaign, score, assignment rule, target or stuck-deal nudge, and a workflow cannot write a CRM record.

## Where the spec and the code disagree

- `crm_complete.md` says 1c, 3a, 3b and 4b are "BUILT, awaiting merge". All four are merged (#4340, #4348, #4376). The spec text is stale.
- `crm_complete.md` section 5, point 2c, says tasks 5012 and 5015 are "in review". Both are merged (#4224, #4295).
- `crm_complete.md` 4b lists the five events as workflow triggers. `STATE.md` (05:50) says no stored workflow can listen to them yet. `workflows/catalog.py` and `triggers.py` do list the topics. I did not run a workflow to settle it.
- `crm_complete.md` 4a-b names a "backfill route". `pipeline.py` has the origin `backfill_current`, and no route writes it.
- The plan page says the forms flags are off. D266 says `*`. The spec section 10 already notes this.
- `evals/one_assistant_measure/prod_flags.json` is dated 2026-11-17, and holds no forms, journey or Home flag. It is no source for today.
- The CRM flags live in `routes/crm/flags.py`. `acb_common/flag_registry.py` lists only `CORE_EVENTS_ORGS` and `WORKFLOW_UNATTENDED_ORGS` of the names above. I did not check the rule that asks each new flag to be there.

## Not checked

- The production flag values. No machine here reaches the box. D266 and the plan are my only sources for the forms flags.
- A real form post on production. The brief bans a real lead.
- Rung 0 (tasks 1827, 2313, 1444, 1570) and the board state of every task. I did not call the board.
- The task numbers of rungs 5 to 10. The plan gives few.
- Whether `CORE_EVENTS_ORGS` holds an org today.
- Tasks 206 and 5762 of the brand plan (the Artifacts list).
- Any screen in a browser. I read code and the pull request list only.
