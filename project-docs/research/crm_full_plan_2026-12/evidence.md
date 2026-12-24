# Evidence for the full CRM plan (task 2733, 2026-12-09)

Three read-only explorers read a worktree of `origin/main` at `717e2735`
(`C:/wt-crm-full-plan`). Their reports follow as they returned them. Gateway
paths are under `apps/services/gateway/gateway/` unless a report says
otherwise. The orchestrator checked these points after the reports:

- `crm_status_changes` has one writer, `routes/crm/pipeline.py:176`.
  `cutover.py` and `import_zoho.py` write no row to it.
- The Fracktal cutover (task 806) and the attachment copy (task 803) are
  To do, due 2026-12-15.
- D175.4 (`work_plan.md:5496`): a lawyer reads consent wording v1 before the
  first real outside person submits a form.
- `origin/main:.claude/OWNER_GRANTS.md:83`:
  `ALLOW-UNTIL 2026-12-30 enforcement-flip`.
- `crm_conversational.md` holds 88 distinct `FX-` edge-case ids.

---

## Report 1: capture, funnels, analytics

**Flag rule.** Every flag defaults to OFF in code, the CRM included
(`CRM_ENABLED=False`, `settings.py:317`; `CRM_ORGS=""`,
`flag_registry.py:1182`). MERGED-ON = works wherever the CRM is on.
MERGED-DARK = also needs its own `*_ORGS` list.

### 1. Web forms (CRM-FORMS / CRM-M10)

| Capability | State | Flag | Evidence | Note |
|---|---|---|---|---|
| Forms builder, list, routes | MERGED-DARK | `CRM_FORMS_ORGS=""` (`flag_registry.py:1101`) | `routes/crm/flags.py:313,689`; `forms.py:8-20`; `FormEditor.tsx` | 404 for an org off the list |
| Public page and submit | MERGED-DARK | also `PUBLIC_DOOR_ORGS=""` (`flag_registry.py:1971`) | `routes/public_door.py:41-43`; `public_form.py:909` | |
| What a submit stores | MERGED | — | `infra/postgres/612_crm_forms.sql:176-193`; `public_form.py:646` | form_id, outcome, tag, utm, page_url, referrer, answers, record kind and id, address_hash, idem_key |
| Source data | PARTIAL | — | `public_form.py:238,586-603` | 5 `utm_*` keys, page URL, referrer, hashed IP. No user agent or country. Not copied to the lead. Only `GET /crm/forms/{id}/submissions` returns it (`forms.py:1229,1247`) |
| Campaign | SPECIFIED-ONLY | — | `612_crm_forms.sql:105` | `campaign_id` column, no FK |
| Spam protection | PARTIAL | — | honeypot `public_form.py:925`; fill time `:315`; daily cap and 60 a minute `:1102-1107`; `public_door.py:614` | No captcha |
| Dedupe on submit | MERGED | — | `form_lead.py:157,336`; `form_deal.py:418` | Email, then last 10 phone digits; advisory lock; same answers in 10 min = duplicate |
| Owner assignment | MERGED | — | `public_form.py:801-857`; `612_crm_forms.sql:93` | One member or round robin; fallback creator, then first admin |
| Lead or Deal target | MERGED | — | `form_lead.py:227-241`; `form_deal.py:1-40` | |
| Consent records | MERGED | forms flag | `622_crm_consents.sql:73`; `public_form.py:964` | `enquiry_notice`, `marketing_email`; no double opt-in |
| Thank-you mail | MERGED-DARK | `CRM_FORMS_MAIL_ORGS` (`flag_registry.py:1089`), owner-only | `flags.py:342`; `form_mail.py:332` | |
| "Form submitted" trigger | MERGED-DARK | `CORE_EVENTS_ORGS` (`flag_registry.py:988`) | `core_events.py:47,121`; `routes/workflows/catalog.py:178` | The only CRM event |
| Embed kinds | MERGED | forms flags | `form_embed.py:24-30,96` | Hosted page, script, iframe, links per tag, QR |
| Failed write retry | MERGED | job queue | `public_form.py:1129,1175`; `form_retry.py` | |
| Form analytics | PARTIAL | — | `FormsList.tsx:156` | 7-day count per form only |
| Zoho Mirror org | Refused | — | `public_form.py:752-756,921` (404); `forms.py:361-365` (409) | Nothing stored, nothing pushed |
| Salesforce-mirrored org | Not refused | — | `routes/crm/connection.py:37,196` | Only the Zoho callback sets Mirror mode |

### 2. Lead source and attribution

| Capability | State | Evidence | Note |
|---|---|---|---|
| `lead_source` on leads | MERGED-ON | `144_crm.sql:242`; `core.py:741` | Free text. Form field can map to it. Zoho `Lead_Source` maps in |
| `lead_source` on deals or contacts | ABSENT | `144_crm.sql:~311-331` | Deal has `lead_id` only |
| Provenance `source` | MERGED-ON | `144_crm.sql:254` | manual, import, email, agent, form. Group-by in `aggregate.py:310` |
| UTM on records | ABSENT | — | Submission only |
| Campaigns (CRM-M8) | SPECIFIED-ONLY | `crm_conversational.md:594-622` | No table |
| First, last, multi-touch | ABSENT | spec `:93` "No multi-touch attribution" | |
| Website tracking, page views | ABSENT | — | |

### 3. Transition history

| Capability | State | Evidence | Note |
|---|---|---|---|
| `crm_status_changes` (lead and deal) | MERGED-ON (Native) | `144_crm.sql:461-474`; `pipeline.py:123-208` | from, to, changed_by, changed_at, `dwell_seconds`. Called from PATCH (`records.py:547`) and convert (`pipeline.py:993`). Since migration 144 |
| Limits | — | `reports.py:29-53` | No row at creation. Names, not ids. No `pipeline_id`. No FK. Zoho imports have zero rows, and imported closed deals have `closed_at` NULL |
| Lead conversion | MERGED-ON | `144_crm.sql:248-253`; `pipeline.py:975-998` | `converted_at`, contact, organization, deal ids |
| Field-level record history | ABSENT | — | |
| `crm_change_log` | MERGED-ON, settings only | `change_log.py:1-45`; `341_crm_change_log.sql` | Not record history |
| Record timeline | MERGED-ON | `activities.py:5,269` | Activities, status changes, email |
| Zoho stage history | ABSENT | `zoho/mapping.py:497-503`; `aggregate.py:123-125`; `home.py:36-39` | Only `Stage_Modified_Time` |
| Salesforce stage history | ABSENT | `salesforce/objects.py:35-36` | Skips every `*History` object. Data goes to `crm_module_records`, never `crm_deals` |

Verdict: conversion and time in stage work today for Native deals and leads
moved after creation. The funnel counts "reached any later stage"
(`reports.py:443-586`). Not computable: per pipeline, by date range, a lead
funnel, imported records, Mirror orgs, history before a stage rename.

### 4. Pipelines

| Slice | State | Flag | Evidence |
|---|---|---|---|
| Read, board, switcher | MERGED-ON | — | `pipelines.py:446` |
| M3a create | MERGED-DARK | `CRM_PIPELINES_ORGS` (`flag_registry.py:1192`) | `pipelines.py:816-843` |
| Rename, add or remove a stage | MERGED-ON (admin, Native) | — | `pipelines.py:1096,1133,1232` |
| M4a lead pipelines | MERGED | M3a flag for create | `386_crm_lead_pipelines.sql`; `pipelines.py:83-99` |
| M3b win chance per membership | MERGED-DARK, backend only | `CRM_PIPELINES_ORGS` | `513_crm_pipeline_stage_values.sql`; `pipelines.py:1390` |
| M3c stage editor | NOT MERGED | — | `PipelineSettings.tsx:546-552`; waits on CRM-M2j |
| M5 phases | SPECIFIED-ONLY | — | `crm_conversational.md:500-529` |

### 5. Analytics and reports

| Report | Computes | State | Evidence |
|---|---|---|---|
| Forecast | Count, amount, weighted per open stage | MERGED-ON | `reports.py:424`; `Reports.tsx` |
| Funnel | Entered, advanced, % forward, median dwell. No pipeline or date filter | MERGED-ON | `reports.py:443`; `Reports.tsx:241` |
| Win/loss | 90 days: win rate, cycle, lost reasons | MERGED-ON | `reports.py:617` |
| Owner leaderboard | Open, weighted, won in 90 days | MERGED-ON | `reports.py:784` |
| Typed aggregate | count, sum, avg, min, max, weighted; any group field | MERGED-ON | `aggregate.py:1968,293-355` |
| Stage dwell | P50, P90 per stage; overdue | MERGED-ON | `aggregate.py:2755` |
| CRM Home | Open pipeline, closing, won, leads, Needs me, tiles | MERGED-DARK `APP_HOME_ORGS` | `home.py:1-49,572` |
| Weekly digest | 8 fixed queries | MERGED-DARK `CRM_DIGEST_ORGS` | `crm_sync/digest.py:233-252` |
| Verified queries | Saved questions | MERGED-DARK `SEMANTIC_MODEL_ORGS` | `verified_queries.py:990` |

Absent: report builder UI, cohort, cumulative flow, quota or targets, source to
revenue, lead funnel. Reusable: `src/lib/charts/kinds.mjs` (13 ECharts kinds,
`funnel` included, no Sankey), `LiveChart.tsx`, `StudioChart.tsx`, Projects
analytics (`routes/projects/analytics.py:1689,1744`).

Misleading names: `suggestions.py` = Zoho mapping suggestions. `analysis.py` =
AI mapping re-run. `rules.py` = AI preferences. `spreadsheet.py` = Excel export.

### 6. Other pieces

| Capability | State | Evidence |
|---|---|---|
| Products | MERGED-DARK `CRM_PRODUCTS_ORGS` | `products.py:1-16` |
| Quotes, invoices, payment links | ABSENT (Native) | Zoho read-only modules only |
| Lead scoring, assignment rules, sequences, email templates and tracking | ABSENT | — |
| Activities | MERGED-ON | `activities.py:1-16` |
| WhatsApp on the record | ABSENT | — |
| Import | PARTIAL: Zoho only, no CSV | `import_zoho.py:6` |
| Dedupe and merge, bulk edit, recycle bin, field-level security | ABSENT | hard delete `records.py:621`; access `access.py:1-17` |
| Tags, lists, segments | PARTIAL: saved views | `views.py` |
| Auto-lead from email | MERGED-DARK `CRM_AUTO_LEAD=False` | `settings.py:295` |

---

## Report 2: integration with Metorite and AI Studio

- **Blocks.** `building_blocks.md:43-78` lists 30 blocks. No event-bus block.
- **Event bus.** One in-process list of sinks
  (`apps/services/ingestion/ingestion/event_hooks.py:29-81`), registered at
  `main.py:2671-2680,2701`. No outbox, no event table. An event persists only
  as a workflow run's `trigger_payload`.
- **Emit sites.** `pm.*` (on), `people.person.updated` and `crm.form.submitted`
  (dark, `CORE_EVENTS_ORGS`), `studio.record.*` (dark). `email.rule.matched` is
  spec only.
- **CRM events.** Only `crm.form.submitted` (`core_events.py:47`, emitted at
  `public_form.py:1235`). Created, stage-changed, won: absent (CRM-M14 spec).
- **Workflow actions that write CRM records:** none. Registry holds
  `http.request`, `notify.activity`, `notify.whatsapp` (`tools.py:252-340`).
- **CRM and Studio.** Core CRM records are not Studio objects. Package `crm`
  holds `product` only (`crm_objects.py:28,62-84`). Studio relations to
  `crm.lead/contact/company/deal` exist (dark, `studio_fields.py:105,114`).
  Extension fields: backend only (`package_fields.py:54-59`). Card slots
  PKG-14b and PKG-14d: spec only. Studio charts over CRM data: absent (CRM not
  in `APPS`, no door op).
- **Other apps.** Email on the timeline: on (join by address). Meetings and
  follow-ups: CRM copies (`activities.py:61`); `calendar_entries` has
  `crm_deal_id` (dark) and the CRM does not read it. WhatsApp, files: absent.
- **Chat.** About 80 tools in `apps/agents/agent-crm/agents.py`. Pack
  `crm-records` 13 tools (dark, `TOOL_PACKS`). Manifest
  `app_manifests/crm.py`: 181 route rows, 138 name a chat tool, 13 planned
  (`PLANNED_CEILING = 13`), 151 `off_door`, no door op.
  `DEBT_CEILING["crm"] = 0` (`chat_parity.py:1823`): each UI action has a chat
  twin or an exemption.
- **Outside agents.** Absent: `APPS = (KNOWLEDGE,)`, no `crm:read` scope.
- **Proactive.** My Day kinds `crm_followup_due`, `deal_quiet`,
  `deal_close_passed` built (`feed.py:683-710`). Digest and open questions
  dark. No "untouched lead". Stuck deals (M7) and WS-CH: spec only.
- **Growth (D241).** A preset of four Studio packages over core blocks, rung 9
  of WS-FO. Forms, campaigns, consent and thank-you mail belong to CRM-M10 to
  M12. Inbound only (D241.9). No sequence engine, no multi-touch attribution.
- **Data layer.** WS-SEM: measures and joins are items of the mapping plan, no
  stored totals. WS-ONT: nothing built. D263 not found in the checkout.
- **Rules a new plan must obey.** Extend a seam. Emit `crm.*` on the one bus
  (`core_events.EMIT_SITES`, `catalog.EVENT_TOPICS`). One workflow engine.
  New record kinds are Studio objects of package `crm` (D205.5). Extensions
  show through card slots. Parity ceiling 0. Outside agents use the four door
  tools (D136.2). Nudges are My Day kinds. Follow-ups go to `pm_tasks`. One
  price catalog, one contact store, one public door. Measures live in the
  meaning model (D226). Inbound only (D241.9). Plan as a D211 ladder.

---

## Report 3: outside CRMs

- **Seam.** `crm_sources/base.py:216-300`: consent, refresh, revoke,
  `list_field_defs`, `list_pipelines`, `discover`, `list_changed`,
  `list_deleted`, `list_users`, `deep_link`, budget, `count_records`,
  `list_deal_contact_roles`, `list_by_ids`. **No write, no subscribe.**
  Registered: `zoho`, `salesforce` (`registry.py:16-21`). `MAPPINGS` is Zoho
  only.
- **Zoho.** Read, incremental, schema and Field map. No write on the seam
  (`zoho/client.py:16`). Legacy writer
  `apps/services/ingestion/ingestion/sources/zoho/writer.py` uses global
  credentials and nothing reaches it (`sync_zoho.py:6-12`). CRM-Z9 and C5:
  spec only. `ZOHO_READ_SCOPES` read only (`connection.py:146`).
- **Salesforce.** Read, keyset incremental, describe. No canonical mapping, no
  write (`salesforce/client.py:19`). Admin-only (MIR-Q6). Fenced out of every
  CRM screen, report, aggregate and export.
- **HubSpot, Pipedrive.** Absent, except a generic MCP catalog row for HubSpot
  and Close (`connector_list.json`, dark behind `MCP_OAUTH_ENABLED` and
  `MCP_OAUTH_OWN_CLIENT_ORGS`).
- **Mirror refusals.** `assert_writable` (`core.py:2949-3019`) refuses creates
  (409 `mirror_mode_create`), edits of mirrored records and settings writes.
  Activities pass. Messages hard-code Zoho (`:2901`, `:3008`).
- **Forms and auto-lead in Mirror.** Form page and submit: flat 404
  (`public_form.py:752-756`). Retry job stops `org_closed`. Auto-lead skips
  ("Zoho owns new leads", `auto_lead.py:349-362`).
- **Switch.** CRM-Z10 merged dark (`CRM_CUTOVER_ORGS`, `cutover.py`), states
  idle, running, ready, failed, done; it revokes the Zoho token. No Salesforce
  switch (MIR-3 planned, no code). No CSV import, no merge.
- **Outbound.** No public REST API, no API keys, no outbound webhooks, no CRM
  door ops. One hook: `crm.form.submitted` (ids only) through a workflow, then
  `http.request` (on, public hosts, no per-org allow list; FO-62 planned).
- **WS-MIR.** MIR-0 done; MIR-1a, 1b, 1c, 2a-2d, 4, 12a built and dark; MIR-3
  planned with no code; MIR-13 owner act; MIR-5 to 11 and 14 to 16 have no row
  in the repo.
- **Stale specs.** `crm_platform.md:381` says Z10b not merged (it is).
  `external_agent_access.md` §19.9 cites `core.py:1907` for `assert_writable`
  (it is `:2949`). `navigation_shell.md:3034` says AH-5 not merged (it is).
  `front_office_apps.md:491` says forms are specified (they are built).

## Report 4: live walk on production, 2026-12-10

Owner opened their browser (Brave, CDP) to me. URL `app.metorite.com/crm`, org "Metorite",
light mode, 2122 px wide, plus 390 px phone width by CDP emulation (cleared after).
Read-only: no record saved, no setting changed, "Connect Zoho" and "Start over" NOT clicked.
One chat question asked (read-only). The captures stay on the owner's PC, because they show
customer data.

**Org state.** Settings, Setup and sync: Mode "Metorite is your CRM". 6,990 records: 2,046
leads, 1,220 contacts, 763 companies, 575 deals, 2,352 activities, 34 other Zoho records.
Every lead reads "Imported from Zoho on 12 Oct 2026". Pipelines are ON ("New pipeline" on
Deal stages and Lead statuses). CRM Home is ON (Dashboard). No Forms entry anywhere.

**Data truth (live).**
- Funnel report: "575 deals · 18 recorded moves. A deal that has never moved is counted
  through the stage it is in." Re-Evaluate (a Lost stage) is the first row. Counts are not
  a funnel: Awaiting PO 1, PO Received 7, Delivered 15, Payment Complete 151, Closed Lost 326.
  12 of 14 rows read "Median time in stage: no departures yet".
- Win / loss: "Win rate 100%, Won 12, Lost 0" and "513 closed deals are outside every
  window: no close date was ever recorded for them. Imported deals carry none until the
  pipeline repair stamps one." The pipeline repair is WS-26f f4
  (`routes/crm/stage_metadata.py`, `POST /crm/import/zoho/stages`, built 2026-08-07, "not
  run"): it stamps `closed_at` from Zoho `Closing_Date` as a labelled proxy. Owner gate.
- Deal record timeline: "Stage changes 0", "Nothing logged yet". Notes say "We have sent
  budgetary quote", stage is New Lead at 0%.
- Chat answer (12 tools, 1 failed, 23 s): no lead created since 11 Sep. All 1,519 leads
  bulk-imported on 11 Oct. "I couldn't count it, because the lead source can't be grouped
  in the CRM." "None of the 1,519 imported leads is marked converted or linked to a deal."
  575 deals: 561 from the import, 11 by hand, 3 by the agent, none tied to a lead.
- Lead source is free text: "Website", "WebSite Visit", "Chat". The Filter menu offers
  Created, Updated, Salutation, Rating, Unsubscribed Mode, Enrich Status, Record Status,
  Visitor Score (45% filled). No Source, no Owner beyond "Anyone".
- Lead statuses: 16, with "New Lead" and "New Leads", "Unknown", "Marketing engaged".
  "Rejected" holds 602 leads (largest column) and is NOT marked Lost. Junk Lead and Not
  Qualified are Lost. Lead Won is Won.
- Deal stages: Re-Evaluate (Lost) is column 1, two Won stages (Delivered & Installed,
  Payment Complete), PO Received 100% but not Won, Meeting Scheduled (10%) after Closed Lost.

**UI (live).**
- Stage dots take their colour from words: "Discovery Meeting Done" and "Demo / Samples
  Done" are green, "Awaiting PO" orange. Report bars are all primary red.
- Red on nearly every card: "No next step" (deals and leads), "needs reason".
- New lead form shows imported Zoho system fields as inputs: Created By (lookup reads "This
  lookup has no target"), Created Time, Full Name, Last Activity Time, Salutation. Lead
  overview order: Name, Last name, Created By, Created Time, Full Name, Last Activity
  Time, Email, Phone, Source, First name, ..., Locked.
- Lists: Lead + Full Name duplicate. Last touched + Last Activity Time + Most Recent...
  The owner shows as "&lt;rep&gt; (Zoho only)" (list), "First.last" (board),
  "first.last@company" (record, By owner report).
- Dashboard: tiles 78.8 L of 4.46 Cr, then 0, 0, 0. Needs me "All clear", Recent "Nothing
  changed in the last 7 days". Deals stage bar has no labels.
- Setup and sync: "Connect Zoho" (every record goes) and "Start over" are plain grey
  buttons beside the record count.
- The floating Ask bar covers the last row of Reports.
- Phone 390: board opens on lane 1 = Re-Evaluate (the Lost pile). "Move to..." per card is
  good. Dashboard tiles clip the third tile. Lists stack well. Record is full screen.
- Works well: one shell and look, record prev/next ("16 of 22"), copy link, quick log
  (Note, Task, Call, Meeting) with chips incl. "Stage changes", "% filled" in the Filter
  menu, honest report footnotes, stage editor with Won/Lost marks and win %, the chat in a
  side panel that says what it cannot count.
