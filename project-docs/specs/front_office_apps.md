# Front office apps: the App Store's first apps for a clinic and for growth, and workflow parity with n8n (WS-FO)

**Status: PROPOSED, 2026-11-30 (D241, task 4414).** This is a plan. It orders the work and points to the owning specs. It copies no fact that another spec owns. The open questions of §8 wait on the owner. Nothing of WS-FO is built.

**What it is.** The umbrella plan of workstream WS-FO. It joins seven apps, the core blocks under them, the workflow engine that runs them, and one ladder of rungs (D211).

**Anchor.** `origin/main` at `76d209444f`, read on 2026-11-30. **V** = verified on `main`, with a path. **P** = planned, with a row or a task. A row state in this spec is a pointer. The owning spec holds the state of record.

**D-number.** `main` holds D238. The branch `ea18e-mt-fddfa15d` holds D239, and the branch `ppl-spec-mt-8fb5c672` holds D240. This spec takes D241. Re-check the number at merge, because the first merge wins.

**The source.** The pilot clinic use case (task 4414) is a single-doctor dermatology clinic in India with many patients abroad. This spec cites its sections as "UC §n" (§1 to §15). The repo holds no copy of it, and no detail that names the clinic or a person.

---

## 0. The owner's words (2026-11-30, in chat)

```text
1. "in the clinic setting, medical records will be stored inside metorite as well. so need to plan for that"

2. "will get the legal clearances after the features are built"

3. "For this particular use case, can you also plan whatever is needed for our AI studio so that we are able to cater to these kinds of use cases as well (from lead capturing, lead generation, meeting bookings, and the marketing perspective as well)?"

4. "What I'm thinking is we should have an app store for apps created by the AI Studio that customers can browse and install onto their organization, which will then enable various flows like this, like the patient management and the online booking use case that automates WhatsApp and Razorpay with Calender. The doctor actually should be able to see what patients are registered on their calendar as well, so that tight integration with Metorite should be there."

5. "Plan this all out. the n8n parity part that enables these apps and workflows as well"

6. "Can we also message this for internal communications, say, for example, if we add this phone number to our internal communications group within WhatsApp, could it understand the happenings of the group and be able to ingest that information? Take actions on the information that has been given. Be able to take requests from the other users on that group. Basically, act like a productive team member within that group itself. ... connecting Metorite within company orchestration groups. This can be from finance to accounting to manufacturing to operations, etc. But smartly, we need to ensure that information doesn't leak into these groups, where it shouldn't. ... An admin would need to approve what information could be shared with what groups on the Metorite platform in some way. So the same mechanism by which we are using to set up WhatsApp bots for external customers be used for internal communications as well."

7. "1 plan Slack and Teams too, 2 admin policy decides"
```

Quotes 6 and 7 came through metorite-78 on the same day. The two `...` marks of quote 6 are in the text as relayed. Quote 7 answers the questions Q-group-1 and Q-group-2 of this plan (§8.1).

### 0.1 The answer in one screen

- **The App Store is the marketplace of D207.** Stage 1 lists first-party apps that Metorite reviews. An org browses them and installs one in one step.
- **Seven apps, one set of blocks.** Online consultations, Patient records, Lead capture, Meeting booking, Campaigns, Lead follow-up and Internal team bots. Each app is a Studio package over the core blocks (§1, §2).
- **The patient record lives in Metorite (D241).** It uses restricted fields, restricted files, row rules, a read audit and signed notes. Real patient data waits on WS-37 and a lawyer (§7).
- **The doctor's own Calendar shows each booked patient.** A tap opens the patient card, and My Day lists the day (§3).
- **The workflow engine runs every app.** §5 maps it against n8n and names the gaps.
- **Team bots on WhatsApp, Slack and Teams.** An admin's channel policy alone decides what a bot posts in a group (quote 7, §2.7).
- **Nine rungs.** Each rung ends in a demo on production with sample data (§6). No rung 0 exists today.

---

## 1. The product shape

1. The App Store is the marketplace of D207 (D207.1). `app_marketplace.md` owns it (MKT-0, task 2820).
2. Stage 1 lists first-party apps that Metorite reviews. Stage 2 adds an org's private catalog (D207.1).
3. Each install runs inside its own org, so D187 holds.
4. An app is a Studio package over the core blocks of `building_blocks.md` §2.
5. A store app and a standard app use one manifest and one capability set (D207.8).
6. An app builds no inbox, calendar or payment system of its own (D202, `ai_studio.md` §20.1).
7. A preset installs packages and fills settings. It never adds a table (`building_blocks.md` §4.2).
8. One booking engine serves a clinic appointment and a sales meeting (D205.2, WS-BK).
9. The Studio Bookings block (O11) uses the booking API of the Calendar app. It builds no second one.
10. An installed app is a versioned base plus a customer overlay. An upgrade is a three-way merge (D207.4).
11. First-party apps are free inside the seat, and they spend AI credits (D207.2).

**Two presets use these apps.**

| Preset | The apps it installs | Its settings |
|---|---|---|
| **Clinic** (D241 amends `building_blocks.md` §4.2) | Online consultations, Patient records, the front-desk bot, Lead capture | Contacts read "Patients" (D238.6). Consulting hours, fees per currency, refund rules, consent text versions, retention, access roles |
| **Growth** (any org) | Lead capture, Meeting booking, Campaigns, Lead follow-up | Source tags, meeting types, consent text versions, the follow-up owner rule |

Internal team bots need no preset. An admin turns them on for a group (§2.7).

---

## 2. The apps

Each table gives what the app does, the core blocks that it uses, its install settings and the use-case sections that it meets. §4 holds the state of each block.

### 2.1 (a) Online consultations: the clinic front office

| Part | Content |
|---|---|
| **What it does** | A patient books and pays for a video consultation with no hand work at the clinic. The app collects the history and photos, offers only free slots, takes the fee in the patient's currency, confirms on the payment event only, sends reminders, and tells the doctor who comes and why. Staff see each conversation and booking, and take over at any step |
| **Core blocks** | Bookings (WS-BK), time (`calendar_entries`), the public door (O1), signed links (O4), payments (O10), provider events (O13), the org number and the conversation run (O6, O7, O8), sends (O9), automatic replies (O18), outside people (O5), consent (CRM-M11, O16), the task store (hand-overs, refund cards), My Day and Reach |
| **Install settings** | Consulting days and hours, slot length, buffer, minimum notice, booking horizon, hold minutes, screening before payment (on or off), reminder times, the video method, languages, the fee table for each currency and region, the refund rules, the alert channel of the doctor, the message templates |
| **Use-case sections** | UC §1, §2, §3, §5 (the journey and the booking states), §6.1 and §6.3 to §6.8, §7, §8, §9, §10, §12, §13, §15 |

### 2.2 (b) Patient records

| Part | Content |
|---|---|
| **What it does** | It keeps the history answers, the photos, earlier reports and the doctor's notes of each patient. Only the doctor and named staff open them. Each read leaves an audit row. A signed note takes addenda only. A patient copy goes out within 72 hours of a request, as a PDF and a FHIR bundle |
| **Core blocks** | Outside people (`crm_contacts`, O5) with the label "Patients" (D238.6). Studio objects for the intake, the consultation note, the photo set and the outcome, each linked to the contact (D238.3 rule 3). Field sensitivity (C9), row rules (C8b), restricted files (new, FO-G1), record history (C4a-1, C4a-2, C4b), the version lock (C17), e-signatures (J8), the FHIR map (I6), the residency flag (J10), retention (C10b, C25) |
| **Install settings** | The roles (doctor, front desk) and the people or groups of each role, the consent text version, the retention period, the fields that an admin opens to the AI (all closed by default, D174.6) |
| **Use-case sections** | UC §6.2, §6.7, §11, §12 (a chargeback needs the consent, the slot, the outcome and the notes), §14 (retention, staff access) |

**Why the patient data is a Studio object and not an extension field.** An uninstall deletes the extension values of the install by cascade (`package_host.md` §5.3, PKG-8e). A Studio record stays, because the purge and the uninstall keep the `apps` row (`test_the_records_of_studio_objects_stay`, V). So clinical data never goes in `package_field_value`.

### 2.3 (c) Lead capture

| Part | Content |
|---|---|
| **What it does** | A person fills a form from a link, a QR code, an embed or a kiosk. A person clicks a website button that opens WhatsApp with a typed message. Each path makes or finds one contact, records consent, tags the source and gives the lead an owner |
| **Core blocks** | CRM forms (CRM-M10, task 1438) on the public door (O1, task 1506), surfaces and kiosks (O2, O3), outside people and the person merge (O5, O15), consent (CRM-M11), the org number (O6), the typed-message parser (new, FO-G10) |
| **Install settings** | The forms, the source tag of each link, the owner rule, the consent text version, the pipeline |
| **Use-case sections** | UC §2 ("How patients arrive from the website"), §6.1 (read the typed message), §7 (the "fee shown" line wins), §15 (the typed message carries through) |

### 2.4 (d) Meeting booking

| Part | Content |
|---|---|
| **What it does** | A lead books a sales meeting with a member from a public link or from the bot. It uses the same booking engine as the clinic. The invite goes from the host's own connected calendar, so Metorite's own sender stays off (D205.2) |
| **Core blocks** | Bookings (WS-BK), the public door (O1), signed links (O4), the external calendar write (CE-11), outside people (O5), the CRM deal and its activity tasks |
| **Install settings** | Meeting types, hosts, hours, buffer, notice, the questions before a meeting, the pipeline stage that a booked meeting sets |
| **Use-case sections** | None. The owner asked for it (quote 3) |

### 2.5 (e) Campaigns

| Part | Content |
|---|---|
| **What it does** | A member groups leads into a campaign, sends consented messages by mail or WhatsApp template, honours unsubscribe and sees the results of the campaign |
| **Core blocks** | CRM campaigns (CRM-M8, task 1436), sends to outside people (O9, task 1514), mail merge (I3), the thank-you mail (CRM-M12, task 1440), consent and suppression (CRM-M11, task 1439), the purposes of O16 (task 2420) |
| **Install settings** | The sender (the org's own domain first, D174.5), the templates, the quiet hours, the consent purpose of each campaign |
| **Use-case sections** | UC §4 puts marketing out of scope for the clinic. For a clinic, UC §6.1 and §13 add the medical advertising rule: no cure claim, no guarantee, no superlative, and the clinic approves each text |

**Later, one line each.** Saved segments, A/B tests, and open and click tracking have no row in any spec. Each one waits for a campaign that is live.

### 2.6 (f) Lead scoring and follow-up, for inbound leads only

| Part | Content |
|---|---|
| **What it does** | A score from the fields and the activity of each inbound lead, a follow-up task for its owner, and a follow-up draft that a member approves. It sends nothing on its own |
| **Core blocks** | CRM leads, the task store, the workflow engine, sends (O9: an undeclared send asks each time), consent (CRM-M11) |
| **Install settings** | The score rules, the follow-up delay, the owner rule |
| **Use-case sections** | None. The owner asked for lead generation (quote 3) |

**Inbound only (Q3).** The "follow-up" of this app is for a lead who contacted the org and consented. Outbound sequences are a non-goal on record (`crm_conversational.md` "Non-goals", `crm_platform.md` "Marketing automation, sequences"). Cold outbound lists risk DPDP and break the WhatsApp Business policy. A lift of that non-goal for cold outreach is an owner question (§8 Q3), not a plan item.

**The score has no slice today.** `crm_platform.md` lists lead scoring as a gap ("CRM-X14 scores deals only"). FO-G12 names the row.

### 2.7 (g) Internal team bots

**The ask (quote 6).** The bot joins the internal groups of a company, understands what happens there, takes requests and acts as a team member. An admin approves what each group may see.

**CH-TEAM specifies most of it already.** `whatsapp_assistant_channel.md` §19 (CH-TEAM, epic task 2431, tasks 2442 to 2447) owns Mira in team channels. This spec adds three gap rows (FO-G13 to FO-G15) and two open owner questions (Q-group-3, Q-group-4). It does not copy CH-TEAM.

| Part | Content |
|---|---|
| **The seam** | The same bot seam as the customer bot: a bot is an install that acts as a `run_as` member, cut down to its allow list (D205.6). WS-WB is the product layer (D205.8). Group grants use the one grammar, `group:<slug>` (D12). WhatsApp is bots, and the inbox stays on hold (D205.3) |
| **Shape 1: 1:1** | Each member chats with the bot alone. The member channel of `whatsapp_assistant_channel.md` exists today. Its status line holds its live state |
| **Shape 2: a bot-owned group** | The bot makes the group, and people join by an invite link (`whatsapp_assistant_channel.md` §19.2 facts 1 to 3, read from Meta on 2026-11-09). A group holds 8 participants at most, and it needs an Official Business Account (OBA). The shared bot number makes the groups (Q-CHT-3, owner, 2026-11-08) |
| **Shape 3: a larger team** | 1:1 fan-out on the bot, or a channel bot on Slack (CH-TEAM-6) or Microsoft Teams (new, FO-55, FO-56). Quote 7 decides Teams, and it supersedes the answer to Q-CHT-6. Google Chat is later, and not planned |
| **Ruled out** | An unofficial WhatsApp Web reader. It can join any group, and it breaks the WhatsApp terms and risks a ban (D122.2, D206.1) |

**The message cost.** A member who talks to the bot costs nothing. A reply that is not a template is free, and a utility template inside an open 24-hour window is free. Only a message that the bot starts outside a 24-hour window costs money. In a group, each message that is not a template is free, and Meta charges a template for each recipient that gets it. The group pricing page also states the cap of 8 participants. metorite-78 checked both pages on 2026-11-30:

- 1:1 pricing: https://developers.facebook.com/documentation/business-messaging/whatsapp/pricing
- Group pricing: https://developers.facebook.com/documentation/business-messaging/whatsapp/groups/pricing

**The information boundary (decided by quote 7).** The admin's channel policy alone decides what a bot may post in a group. This replaces the participant test of CH-TEAM-1 for posts. Rule 5, marked NEW, waits on Q-group-3.

| # | Rule | Owner |
|---|---|---|
| 1 | An admin binds each team channel (a WhatsApp group, a Slack channel or a Teams channel) to one Metorite group (`group:<slug>`) | FO-G13 |
| 2 | The admin sets the policy of the channel: the projects, apps, record kinds and fields that the bot may post there, and the actions that its members may ask for | FO-G13 |
| 3 | The policy alone decides what the bot posts (quote 7). Proposed for FO-43: the bot reads as its `run_as` member (D205.6), cut down to the policy. A part outside the policy goes to the asker in the 1:1 chat, or the bot says that it cannot share it here | FO-G13, quote 7 |
| 3b | **The effect, so that the owner can correct it.** A participant outside the bound Metorite group, or a participant who is not a member, sees what the policy allows | FO-G13 |
| 3a | **Guard kept: a write runs with the asker's own rights**, inside the actions that the policy allows. So a member cannot do through the bot what the member cannot do alone. The owner may correct this line | FO-G13, CH-TEAM-4 item 8 |
| 4 | **Guard kept: a restricted field (C9) never posts, whatever the policy says (D174.6).** Pay, health, bank and ID numbers are off by default. The owner may correct this line | C9, FO-G13 |
| 5 | NEW. The messages of a bound channel become channel events with the visibility of that channel, never of the whole org. A task or a decision from them is a suggestion that a member accepts (C21) | FO-G14, Q-group-3 |
| 6 | Group text is untrusted data. It never widens the rights of the bot (`building_blocks.md` §6.4) | CH-TEAM-4 |
| 7 | Only a participant who maps to an active member may ask the bot. A tag from anyone else gets no answer (CH-TEAM-4 item 2). The admin decides who gets the invite link, so the policy covers who reads the group | CH-TEAM-4, FO-G13 |
| 8 | The bot posts a notice when the group starts. It tells the participants that a bot reads the group | CH-TEAM-4 item 6 |
| 9 | Each post and each act leaves an audit row. A write parks for the asker, and money or a send to an outside person always asks (D131.7) | CH-TEAM-2, CH-TEAM-4 item 8 |

**What quote 7 changes in CH-TEAM.** The participant test of CH-TEAM-1 and CH-TEAM-4 item 7 no longer bounds a post. Proposed for FO-43: the tool list of CH-TEAM-1 (the read half) becomes the policy of the channel. FO-43 writes the change into `whatsapp_assistant_channel.md` §19.

**Two numbers for a clinic.** A coexistence number cannot hold a group, because Meta offers groups only to API numbers with an OBA (§19.2 fact 1). So the clinic keeps its customer number on coexistence (R6) and uses the shared bot number for its team (R7).

---

## 3. The tight integration with Metorite

| The need (quote 4) | How it works | The seam | State today | Row |
|---|---|---|---|---|
| A booking is an event in the doctor's own Calendar | The booking engine writes the booking, and the booking shows as an event on the host's calendar with the patient's contact link and the video link | `calendar_entries` has `crm_contact_id` and `conference_url` (`calendar_events_reminders.md` §3.3) | CE-4 built dark behind `CALENDAR_EVENTS`. No box has it on | FO-1, FO-2 |
| The booking stays when a member leaves | The member purge deletes the owner's own `calendar_entries` (`routes/admin/members.py`, the `calendar_entries` row of `_PURGE_DELETES`). So the record of a booking cannot live only in that row | The booking store of BK-0 | Not specified | FO-1 decides, FO-11 fences it |
| My Day lists today's patients | A card kind for today's appointments, through the one feed registry | `routes/shell/feed.py` | My Day reads no `calendar_entries` today (`feed.py:182`) | FO-3 |
| A tap opens the patient summary | The event opens the one record card of the contact, and the record panel of the package shows on it (D238.7) | `one_record_card.md`, `package_host.md` §8.5 | Specified | FO-4 |
| Patients are contacts | Contacts read "Patients" in the clinic (D238.6). The ids, the slugs and the tools stay | `PUT /crm/settings/labels` (CRM-Z10g, V `routes/crm/settings.py`) | The seam is built. PRN-1 to PRN-3 are open (tasks 4358 to 4360) | FO-5 |
| Hand-overs and refund approvals are tasks for staff | A hand-over is a task (WB-5, task 2656). A refund is a class C action and always a card (O10) | The task store and "Needs you" (`building_blocks.md` §3.3) | Specified | FO-34, FO-29 |
| Mira answers "who is coming today" | The chat reads the events of the day and shows booking cards | CE-15 `my_tasks_list_events` (V, built dark) | It shows events only where `CALENDAR_EVENTS` is on | FO-6 |
| Mira never reads a restricted value | A tool result holds `[restricted]`, and the card takes the value straight to the viewer (`ai_studio.md` §19.7) | C9 | Open (task 1417) | FO-8 |
| The doctor gets alerts with no message cost | Reach tells the member in the app and by push. A WhatsApp template to the doctor costs money (UC §9) | Reach (`proactive_reach.md`) | Live for reminders (RE-9b) | FO-3 |

---

## 4. The core blocks the apps need

### 4.1 Blocks with an owner

**State words.** "Live" means on in production. "Built dark" means merged behind a flag that is off. "Specified" means a row with no build. "Absent" means no row in any spec.

| Block | Owning spec | Row or task | State on `main` | Apps |
|---|---|---|---|---|
| Booking engine | The booking section of `calendar_events_reminders.md` (BK-0) | Epic 2675, BK-0 task 2676 | Specified in the epic text only. The Calendar spec says "build no booking slice" until BK-0 merges | a, d |
| Calendar events | `calendar_events_reminders.md` §3 | CE-4 (migration 331), CE-5a, CE-15 | Built dark (`CALENDAR_EVENTS`, `NEXT_PUBLIC_CALENDAR_EVENTS`). The Event kind is task 2616 | a, d |
| External calendar read and write | `calendar_events_reminders.md` §8 | CE-10a, CE-11 | CE-10a built dark (`gateway/calendar_sync/`, `CALENDAR_SYNC_READ`). CE-11 specified | a, d |
| Bookings block | `ai_studio.md` §20.5 item 11 | O11 | Specified | a |
| Outside people | `ai_studio.md` O5 | Task 1510 | Specified | all |
| Person match and merge | `ai_studio.md` O15 | Task 2419 | Specified | a, c |
| Org number | `ai_studio.md` O6 | Task 1511 | Specified. A live number is an owner act | a, c |
| Channel events and conversation runs | `ai_studio.md` O7 | O7 | Specified. After O6, H-328 and B6 | a, c, g |
| Conversation steps | `ai_studio.md` O8 | O8 | Specified | a |
| Sends to outside people | `ai_studio.md` O9 | Task 1514 | Specified. A live send is an owner act | a, e, f |
| Payments | `ai_studio.md` O10 | Task 1515 | Specified. Test mode is agent-safe, a live account is an owner act | a |
| Provider events | `ai_studio.md` O13 | O13 | Specified | a |
| The public door | `ai_studio.md` O1 | Task 1506 | Specified | a, c, d |
| Surfaces and kiosks | `ai_studio.md` O2, O3 | Task 1507 (O2) | Specified | c |
| Signed record links | `ai_studio.md` O4 | Task 1509 | Specified | a, d |
| Automatic replies | `ai_studio.md` O18 | Task 2422 | Specified. Rule 4 is the fixed emergency reply | a |
| Consent and suppression | `crm_conversational.md` CRM-M11 | Task 1439 | Specified. A lawyer reads the wording (D175.4) | all |
| Consent for each purpose | `ai_studio.md` O16 | Task 2420 | Specified | a, b, e |
| Field sensitivity | `ai_studio.md` C9 | Task 1417 | Specified | b |
| Row rules | `ai_studio.md` C8a to C8e | C8a task 1416 | C8a built dark. C8b (the role map, after J2 task 1200) to C8e specified | b |
| Org caps and retention | `ai_studio.md` C10a, C10b, C25 | Tasks 3092, 3093, 2356 | C10a built dark. C10b waits on four owner decisions. C25 specified | b |
| Suggest and confirm | `ai_studio.md` C21 | Task 2352 | Specified | b, f, g |
| The consultation scribe | `ai_studio.md` B17 | Task 2341 | Specified. Later, outside the rungs | b |
| Lookup lists | `ai_studio.md` C19 | Task 2350 | Specified. The drug list of K9 | b |
| Record history | `ai_studio.md` C4a-1, C4a-2, C4b | Tasks 3084, 3085, 3086 | Built dark | b |
| Version lock and e-signatures | `ai_studio.md` C17, J8 | Tasks 2347, 2406 | Specified. No row names an addendum | b |
| FHIR map | `ai_studio.md` I6 | Task 2403 | Built (`acb_common/studio_fhir.py`, fence `test_studio_fhir.py`). No caller yet | b |
| Residency flag | `ai_studio.md` J10 | Task 2408 | Built (`acb_common/studio_residency.py`). No call site yet | b |
| Clinic template | `ai_studio.md` K9 | Task 2412 (the row cites it, a board search found no task) | Specified | a, b |
| Install consent screen | `ai_studio.md` J6 | J6a task 1426 | The model is built (`acb_common/studio_consent.py`). The screen is open | all |
| Uninstall | `package_host.md` PKG-8e | Task 2222 (Done) | Built dark. It cascades away `package_field_value` and keeps no snapshot (`package_host.md` §5.3) | all |
| Record files | `ai_studio.md` (migration 523) | none | Built: `studio_record_files.content` is BYTEA, with no encryption, a 10 MB cap and PDF, PNG and JPEG only | b |
| Photo re-encode | `ai_studio.md` D24a | Task 3343 | Built dark. A capture keeps 2048 px on its long side | b |
| Products and prices | `crm_complete.md` (planned), CRX-3a | Task 2736 | Specified. The catalog owns price (D205.7) | a |
| Campaigns, forms, thank-you mail | `crm_conversational.md` CRM-M8, CRM-M10, CRM-M12 | Tasks 1436, 1438, 1440 | Specified | c, e |
| Mail merge | `ai_studio.md` I3 | I3 | Specified | e |
| Customer bots | `whatsapp_bots.md` (planned, WB-0) | Epic 2650, tasks 2651 to 2656, 2658, 2663, 2667, 2693, 2700 | Specified in the epic text | a, g |
| Coexistence on a member number | `whatsapp_message_manager.md` §12 | WA-C2, WA-C3 | Built for a member number (migration 232). Not for an org number | a |
| Team channels | `whatsapp_assistant_channel.md` §19 | CH-TEAM-1 to CH-TEAM-6, tasks 2442 to 2447 | Specified | g |
| A run with no viewer | `ai_studio.md` B6 | B6a task 1413 | B6a reads built dark. Writes open | a, g |
| App setup items | `personalization.md` §18 (D196) | Task 1341 | Specified | all |
| The marketplace | `app_marketplace.md` (planned, MKT-0) | Epic 2818, task 2820 | Decided (D207). The spec is not written | all |

### 4.2 Gaps that no spec covers yet

Each gap gets one FO row in §10. The slice that builds it writes the row into the owning spec, with an id of that spec (R2). §7 holds the source links of FO-G2, FO-G3 and FO-G5 to FO-G8.

| Gap | The need | The proposed design | Owning spec |
|---|---|---|---|
| **FO-G1 Restricted files** | Clinical photos and reports (UC §6.2, §11) | A file of a restricted field is encrypted with the per-org key of C9. The original stays at full resolution, and a preview copy serves the card. It is never embedded and never sent to a model. Each read writes an audit row with no content | `ai_studio.md`, beside C9 |
| **FO-G2 Addenda** | A signed note never changes (EHR Standards 2016) | A signed note locks (C17, J8). A later change is an addendum record that links to the note, with its own author, time and signature. The note and each addendum carry a SHA-256 hash | `ai_studio.md`, beside J8 |
| **FO-G3 Patient copy in 72 hours** | IMC Regulations 2002, 1.3.2 | A copy request makes a task for named staff, due 72 hours later. The export is a PDF (D13) and a FHIR bundle (I6). C9 leaves restricted fields out of each export, so this export is the one named exception: a named staff member approves it, and the audit records it | `ai_studio.md` |
| **FO-G4 Records survive a member purge** | A doctor or a staff member leaves | Studio records stay today (V, pinned). The fence adds `studio_record_files` and the booking store. The booking of record lives outside `calendar_entries` | `ai_studio.md`, the BK section |
| **FO-G5 A hold across a payment** | No double booking, no charge with no slot (UC §6.3, §12) | The hold expires with its payment link. A payment after the expiry confirms only when the slot is still free. Else the patient gets another slot, or staff get a refund card | The BK section |
| **FO-G6 Prices in many currencies** | Five currencies (UC §7) | A catalog product holds a price for each currency and region, with a valid-from date. The price on the link that the patient saw wins | `crm_complete.md`, CRX-3a |
| **FO-G7 Refund rules as data** | The published policy (UC §8) | The org setting of D206.2 holds the windows and their outcomes. Before a change, the patient sees what the rule means for this booking. Each refund is a class C card (O10) | The BK section |
| **FO-G8 Coexistence on an org number, and the bot pause** | Staff keep the Business app on the same number (UC §10, §13) | Embedded Signup with coexistence for an org number (O6). An echo of a staff reply from the Business app pauses the bot for that contact. "Hand back" resumes it | `whatsapp_bots.md` |
| **FO-G9 Form-style intake** | History answers are health data (UC §6.2, §11) | A WhatsApp Flow form or a signed-link form writes each answer straight into a restricted field through the door. No model reads an answer. An AI step only routes the conversation | `ai_studio.md`, beside O8 |
| **FO-G10 The typed-message parser** | A website button opens WhatsApp with a typed message (UC §2, §6.1) | A parser with no model reads the page intent and the "fee shown" line into fields and a source tag. A text that it cannot read goes to staff | `crm_conversational.md`, beside CRM-M10 |
| **FO-G11 Appointments on My Day** | The doctor's day (UC §6.7) | A card kind that lists today's bookings of the member, in the one feed registry, inside the Reach budget | `my_day_feed.md` |
| **FO-G12 Inbound lead score** | Lead generation (quote 3) | Points from fields and activity, with the reason of each point. No score for a person who is a member | `crm_complete.md` |
| **FO-G13 Team channel policy** | Quotes 6 and 7: an admin approves what each group sees, and the policy decides | §2.7 rules 1 to 4, for WhatsApp, Slack and Teams | `whatsapp_assistant_channel.md` §19 |
| **FO-G14 Team channel ingestion** | Quote 6: understand the group and act | §2.7 rule 5, after Q-group-3 | `whatsapp_assistant_channel.md` §19 |
| **FO-G15 Microsoft Teams** | Quote 7: plan Teams too | A Teams app and bot that an admin installs for the org with one consent, kept as a row of `integration_connections`. Events in when a member mentions the bot, posts out through `channel.post`, and the channel policy of FO-G13 | `whatsapp_assistant_channel.md` §19, beside CH-TEAM-6 |

---

## 5. Workflow parity with n8n: the engine that the apps run on

**The rule stays.** The graph compiles to MAF. No n8n and no second runtime (`workflows_app.md` §1.4, ADR-028). R1 of `workflows_app.md` §11 still binds the node catalog, and loops are approved (§8.3c). Parity means the same capabilities, not the same product.

**App codes.** a = Online consultations, b = Patient records, c = Lead capture, d = Meeting booking, e = Campaigns, f = Lead follow-up, g = Internal team bots.

| Capability | n8n has | Metorite today | Row | Apps |
|---|---|---|---|---|
| Inbound webhook trigger | The Webhook node | Built. `POST /workflows/hooks/{token}`, bound to the org (H-328 part (c), `workflows_app.md` header). It runs only for an org on `WORKFLOW_UNATTENDED_ORGS` | O13 adds one route for each connection, with the provider signature | a, c |
| Schedule trigger | The Schedule node | Built. A cron row, IANA zones, one fire after downtime (`workflows_app.md` §3.3a). `WORKFLOW_SCHEDULER_ENABLED` gates the loop (`gateway/main.py`) | none | a, e, f |
| Channel message trigger | A WhatsApp trigger | Specified. `channel.message` (O7). Mail: `email.rule.matched` (ERW-1, task 4352) | O7, ERW-1 | a, c, g |
| Form submit trigger | The Form trigger | Specified. The form trigger of E3 and the surfaces of O2. The record trigger E3-1 is built dark | E3, O2 | c |
| Payment event trigger | A Stripe trigger, or a webhook | Specified. `payment.paid` and `payment.failed` (O10, O13) | O10, O13 | a |
| Booking or calendar event trigger | Google Calendar and Cal.com triggers | `calendar.*` events: E12a built dark, the rest open (task 2379) | E12 | a, d |
| CRM change trigger | A HubSpot trigger | Specified. `crm.*` events (CRM-M14, task 1442) | CRM-M14 | c, e, f |
| Wait until a time | The Wait node | Built. Up to 60 s inline, longer as a durable pause that survives a restart (`workflows_app.md` F3, §3.3a) | none | a, f |
| Wait for an event, with a timeout | Wait "on webhook call" with a limit | In part. A human step waits for a task (E4, built dark). A one-time trigger has `expires_at` (OTW-1, task 3012). No node waits for event X with key K until time T and then takes a timeout branch | FO-W1 (new) | a (the slot hold, the unpaid reminder), g |
| Branch on a condition | The IF node | Built. `BRANCHING_TYPES = {"condition"}` (`engine/graph.py:82`) | none | all |
| Switch | The Switch node | Specified. U2 (`workflows_app.md` §13.3) | Task 4404 | a, c |
| Loop over items | Loop Over Items | Approved and specified (§8.3c). E8b loops inside one node | Task 4404 | e |
| Merge | The Merge node | Specified. Fan-in (§8.3b). Fan-out is built | Task 4404 | a |
| Sub-workflow | Execute Workflow | Absent as a node. F13 lets an agent run a workflow | Task 4404 | a, d |
| Error path | The Error Trigger, an error output | Absent. A failed node skips the rest, and 5 failed unattended runs disable the workflow (R2) | Task 4404 | all |
| Retries with backoff | Retry on fail for each node | Absent. The event dispatch retry waits on BO-20b slice 2 (`workflows_app.md` §8.4) | FO-W2 (new), after task 4405 | a |
| Timeout for each step | A timeout for each node | Built for each node type (`engine/handlers.py` `NODE_TIMEOUTS`, 60 s default) and 15 min for a run (`runner.py`). No setting for one node | FO-W3 (new) | a |
| Idempotency and exactly-once webhooks | Manual dedupe | Built for the hook: a replayed delivery starts no run (`workflow_runs.delivery_key`, migration 420). O13: "A replay starts none". E8a keys each batch item | O13 | a |
| Durable runs across a restart | Queue mode with workers | In part. A run in flight fails at restart. A long wait and an approval survive (§3.3a) | Task 4405 (§8.4 Slice 4, blocked on BO-20b and the owner flip of `INGESTION_CONSUMER`) | a |
| A step that calls any connected MCP server or connector tool | MCP Client and 400 integration nodes | In part. The `tool` node calls the Integration Registry. Studio reads MCP servers (B1b-1 to B1b-3 built). No node calls an MCP tool. The publish gate holds each write (`write_without_approval`) | Task 4403 | c, e, f |
| A generic HTTP request | The HTTP Request node | Refused on purpose: no `call_api` node (`workflows_app.md` §13.4). An API connection holds a reviewed list of operations (`api_connections.md`, D228, API-1 to API-3 built dark) | Task 4403 adds the API connection operation as a node. A raw HTTP node is Q4 | c |
| A code step | The Code node | The module node: a pure transform, run in the gateway (§3.4). Member code waits on the sandbox (`agent_sandbox.md`, SBX-9, B5) | B5, SBX-9 | f |
| Credentials for each org | The credential store | Built. `integration_connections` (V). A node never holds a secret (D4) | none | all |
| Run log, replay and test mode | Executions, pinned data, retry | In part. Run history with the output of each node (F9) and a test run with a sample payload (F5) are built. The input of each node is U3 (open). No pinned sample data and no "run again from this input" | U3, FO-W4 (new) | all |
| Versions and rollback | Workflow history | Built. Immutable versions and rollback (F6) | none | all |
| A template gallery | Templates | Specified. E6 (§8.3a). The row cites task 1178, and a board search found no task | E6 | all |
| Human approval | Wait for approval | Built. The approval node (F11). The human step (E4) is built dark | none | a, f, g |
| Unattended runs as a named member | A credential owner | B6a reads built dark. B6 writes open. A task node is refused in an unattended run (`workflows_app.md` header). `WORKFLOW_UNATTENDED_ORGS` is owner-only | B6 | a, g |
| Rate limits and credit caps | Concurrency settings | In part. 8 runs at once, 2 for each workflow (`service.py`). Credit caps and the kill switch are J3 (J3a built dark) | J3 | all |

**The new parity rows.** FO-W1 to FO-W4 land as a new section of `workflows_app.md` (FO-25). That section also records the scope of tasks 4403, 4404 and 4405, because no spec names them today.

| Row | What | Tier |
|---|---|---|
| FO-W1 | A wait node for one event that matches a key, with a deadline and a timeout branch. It reuses the match and the claim of OTW-1 | HIGH |
| FO-W2 | A retry policy for each node: a count and a backoff, for a node that its catalog marks safe to repeat. Never for a write with no idempotency key | HIGH |
| FO-W3 | A timeout for one node, below the ceiling of its type | STANDARD |
| FO-W4 | Pinned sample data for each node, and "run again from the stored trigger input" in test mode | STANDARD |

---

## 6. The ladder (D211)

**Rung 0: none.** The read found no leak, no data loss and no broken live feature in this area. Each block is dark or specified. A slice that finds a leak puts it first.

**Each demo runs on production with sample data,** in a pilot org with its flags on. Real patient data waits on §7.

| Rung | The demo: what the owner does | Why this order | Slices |
|---|---|---|---|
| **R1 The doctor's day** | Staff book a sample patient for the doctor in Metorite. The doctor sees the booking on his Calendar and in My Day. A tap opens the patient card. "Who is coming today?" in chat gives booking cards | It starts from the Calendar, which is built dark. It is the thinnest path through the booking store, the Calendar, My Day, the CRM and the chat (D211 rules 2 and 3) | FO-0 to FO-6 |
| **R2 The restricted patient record** | The doctor and one named staff member open a sample patient's history and photos. A third member cannot. Each read shows in the audit. Mira shows `[restricted]` and the card shows the value | The owner's first ask (quote 1). C9 and C8b are the hard unknown, so they come early (rule 4) | FO-7 to FO-12 |
| **R3 Signed notes and the patient copy** | The doctor signs a note. A later change shows as an addendum. Staff answer a copy request in one step, and the PDF and the FHIR bundle download | R2 was too large for one or two weeks, so the sign and the copy form their own rung (rule 7) | FO-13 to FO-16 |
| **R4 App Store, stage 1** | A fresh sample org opens the App Store, installs "Online consultations" and "Patient records" in one step, and a setup wizard asks for the settings. An uninstall keeps the data and offers an export | It turns R1 to R3 into store apps. It needs the marketplace spec (MKT-0) | FO-17 to FO-21 |
| **R5 Book and pay from a public link** | A test patient opens a link, sees slots in local time with IST beside it, holds one and pays in Razorpay test mode in one of five currencies. The booking confirms once on the signed event. Reminders arrive. A change follows the refund rules | It adds the public door and money, in test mode only | FO-22 to FO-32, FO-57 |
| **R6 The WhatsApp front desk, on a test number** | A test patient books on WhatsApp: consent, intake form, photos, slot, payment link, templates, hand-over, the emergency reply. A staff reply in the Business app pauses the bot | It moves R5 onto the channel that patients use | FO-33 to FO-41 |
| **R7 Internal team bots on WhatsApp** | An admin binds a bot-owned group of up to 8 people to a Metorite group and sets its policy. The bot answers a tagged request inside the policy, posts no restricted field, and parks each write for the asker | It reuses the bot seam of R6 at once | FO-42 to FO-46 |
| **R8 Team bots on Slack and Teams** | An admin installs the Slack app and the Teams app for a test org, binds one channel of each to a Metorite group, and the bot answers a mention inside the same policy | Quote 7. It reuses the policy of R7 for a team larger than 8 | FO-54 to FO-56 |
| **R9 The growth pack** | A test org captures a lead from a form and from a WhatsApp click, books a sales meeting, sends a consented campaign with unsubscribe, and sees the inbound score and a follow-up draft | It needs the most new CRM rows, so it comes last | FO-47 to FO-53 |

**Plan depth (rule 8).** §10 cuts R1 to R3 into build slices. R4 to R9 hold one slice for each existing row, and the owning-spec slice of each rung plans the rest after the demo before it.

**R1 needs flags and one task.** `CALENDAR_EVENTS` and `NEXT_PUBLIC_CALENDAR_EVENTS` for the pilot org, and the Event kind (task 2616). A flip is the `enforcement-flip` act.

**R5 and R6 need two more flags.** An unattended run starts only for an org on `WORKFLOW_UNATTENDED_ORGS`, and only the owner flips it. The scan loop needs `WORKFLOW_SCHEDULER_ENABLED`. Each slice also names its own dark flag.

---

## 7. The gates after the build

**The owner's line (quote 2) is sequencing, not a lift.** D174.6 (STU-Q21) holds. Real patient data waits on WS-37 (DPDP) and a lawyer (STU-Q11). Every demo uses sample data.

**The law changes data, not code.** The legal review sets values, and the code reads them as settings:

- Consent text versions: CRM-M11 keeps the wording as a version (D175.4).
- The retention period: C10b and C25.
- The access roles: the role map of C8b.
- The topics that may get an automatic reply: O18 rule 1.

**The rules that the settings must meet.** metorite-78 checked these facts on the web on 2026-11-30.

| Source | What it says | Where the plan meets it |
|---|---|---|
| Telemedicine Practice Guidelines 2020 (MoHFW), https://covid19dashboard.mohfw.gov.in/pdf/Telemedicine.pdf | Consent is implied when the patient starts the consultation. It must be explicit when the doctor starts it, and the doctor keeps a copy. Keep the chat, call and video logs | Consent with a time before intake (O16, UC §11). The conversation thread stays on the record timeline (O19) |
| IMC (Code of Medical Ethics) Regulations 2002, 1.3.1 and 1.3.2, https://nmc.org.in/?p=153 | Keep inpatient records for 3 years. Issue a copy within 72 hours of a request | FO-G3. The retention setting of C10b and C25 |
| DPDP Rules 2025, notified on 13 Nov 2025, https://static.pib.gov.in/WriteReadData/specificdocs/documents/2025/nov/doc20251117695301.pdf | The substantive duties apply from 13 May 2027 | WS-37 has no spec yet (`INDEX.md`). Real data waits on it |
| EHR Standards 2016 (MoHFW), https://vikaspedia.in/health/nrhm/national-health-policies/electronic-health-record-standards-for-india/ | Access by role, audit trails (ISO 27789), SHA-256 hashing | C8b, the read audit of C9, FO-G2 |
| WhatsApp coexistence, https://developers.facebook.com/documentation/business-messaging/whatsapp/embedded-signup/onboarding-business-app-users , https://www.infobip.com/docs/whatsapp/manage-integration/coexistence , https://www.wati.io/coexistence/ | The Business app and the Cloud API share one number. Onboarding is by a QR code in the app. 20 messages a second. Linked devices unlink. App messages are free and API messages are paid. A number that is already on the API cannot convert | FO-G8. `whatsapp_message_manager.md` §12.2 adds that the link drops after about 14 days with no phone activity |
| Razorpay payment links, https://razorpay.com/docs/payments/payment-links.md , and refunds, https://razorpay.com/docs/payments/refunds?preferred-country=IN | A payment link takes international currencies through the API and settles in INR. A refund is full or partial by API, to the source method only | FO-G5, FO-G6, FO-G7, O10 |
| Medical advertising rules (UC §6.1, §13) | No cure claim, no guarantee and no superlative | The clinic approves every message text before launch (UC §9) |

**The owner acts.** Each one binds Metorite to a third party or reaches a real person (`CLAUDE.md` §3a rule 3):

- A live Razorpay account of an org, with international cards on (STU-Q18, D202.8).
- A live WhatsApp number of an org. The owner also approves the first live send to a real person.
- An OBA for the groups of R7.
- The registration of the Slack app and of the Teams app, with their secrets, for R8 (CH-TEAM-6).
- The DPDP lawyer (D174).
- Each flag flip on production.

**Meta App Review is not an owner act.** metorite-78 checked it in the browser on 2026-11-30. Meta approved the App Review of the Metorite app on 2026-10-22, and the business is verified. This spec did not check it again, and task 666 still reads To do. What remains for R6:

1. Change the Embedded Signup configuration to one that never expires, with the coexistence onboarding.
2. Onboard a test clinic number by Embedded Signup with coexistence.
3. Get each message template approved, one for each text.

---

## 8. Open questions

Each question has a recommendation. The owner answers on task 4414 or in chat.

| # | Question | Recommendation | Why |
|---|---|---|---|
| **Q1** | Where does WS-FO sit against the software factory (D237, epic 4305) and M2? | Write the spec slices now (FO-0, FO-1, FO-7, FO-17, FO-25, FO-33). Build R1 to R3 on one lane after the software factory demo task 4312 | The specs cost little and unblock every rung. One lane keeps the lane cap |
| **Q2** | MKT-Q1 to MKT-Q4 of task 2852 | Not open. D207 records the owner's approval of all seven points of task 2852 on 2026-11-11. Close task 2852 on the board | The record decides (`work_plan.md` §3 D207). The task still reads Backlog |
| **Q3** | Is lead generation inbound only? | Yes. A lift of the non-goal on outbound sequences for cold outreach stays a later owner decision | Cold outbound lists risk DPDP and break the WhatsApp Business policy |
| **Q4** | Does the workflow engine get a raw HTTP node to any host? | No. An API connection operation (D228) serves the need | `workflows_app.md` §13.4 refuses a `call_api` node, and D130.2 keeps hosts out of member steps |
| **Q-group-3** | May the bot keep the messages of a bound group and act on them? CH-TEAM-4 item 5 keeps no group message, and it reads only on a tag | Yes, as channel events with the visibility of the channel, for a period that the admin sets. Each task or decision is a suggestion that a member accepts (C21) | Quote 6 asks for it. It amends CH-TEAM-4 item 5, so it needs the owner's yes |
| **Q-group-4** | Which number runs the team bot? | The shared bot number (Q-CHT-3 stands). An org's own API number can make groups later, with its own OBA. The clinic keeps its customer number on coexistence apart | A coexistence number cannot hold a group (`whatsapp_assistant_channel.md` §19.2 fact 1) |

### 8.1 Decided on 2026-11-30 (quote 7, D241.5 and D241.6)

| # | Question | The owner's answer | What the plan does |
|---|---|---|---|
| **Q-group-1** | Cap and OBA: small bot-owned groups plus 1:1 fan-out, or also plan Slack, Teams or Google Chat? | "plan Slack and Teams too" | R8 plans Slack (CH-TEAM-6) and Microsoft Teams on the same bot seam and the same channel policy. Google Chat is later, and not planned |
| **Q-group-2** | The ceiling of a post: "every current participant may open it", or the admin's channel policy alone? | "admin policy decides" | The policy alone decides what the bot posts (§2.7 rule 3). Two guards stay: a write runs with the asker's own rights (rule 3a), and a restricted field never posts (rule 4) |

**Clinic decisions are settings, not owner questions.** UC §14 lists 15 open decisions of the clinic, such as screening, the video method, reminder times and languages. Each one is an install setting of §2.1 or §2.2. Metorite fixes one answer: each refund asks on a card, because money always asks (`building_blocks.md` §4.9).

**An input to BK-0, not an owner question.** BK-0 decides where the booking of record lives. This spec recommends a booking table that owns the record, with the calendar entry as its projection, because the purge deletes the owner's entries (§3).

---

## 9. Fences (R7)

| Rung | The rule | The test that fails when it breaks |
|---|---|---|
| R1 | A staff booking shows on the host's calendar and My Day only | A new R8 test of the booking store, named by FO-2. `tests/unit/test_shell_feed.py` (V) for the new kind |
| R1 | The plan names resolve, and D241 is defined once | `tests/unit/test_doc_names_resolve.py`, `tests/unit/test_decision_ids.py` (V) |
| R2 | No restricted value reaches a model | The C9 fence: a test runs each chat path over a restricted field (planned with C9) |
| R2 | A member reads no record past a row rule | `tests/unit/test_studio_row_rules_r8.py` (V), with the C8b cases |
| R2 | A restricted file is never stored in clear | A new test of FO-10 |
| R2 | The purge keeps clinical records and their files | `tests/unit/test_admin_member_purge.py` (V), widened by FO-11 |
| R3 | A signed note never changes, and an addendum links to it | A new R8 test of FO-15 |
| R3 | An export of restricted values happens only through the copy path, with an audit row | A new R8 test of FO-16 |
| R4 | A store app uses no capability outside its manifest | `tests/unit/test_app_capability_parity.py` (planned by D207.8) |
| R4 | An uninstall keeps the data and makes its snapshot first | `tests/unit/test_studio_package_uninstall_r8.py` (V), widened by FO-20 |
| R5 | Two guests on one slot give one booking, and a replayed payment event confirms nothing | The O11 and O13 tests named in their rows |
| R5 | A slot shows the right local time across a daylight-saving change | A new test of FO-24 |
| R6 | The emergency word gets the fixed reply, and a clinical question gets a staff draft | `tests/unit/test_auto_reply_policy.py` (planned with O18) |
| R6 | A suppressed contact gets no send | `tests/unit/test_crm_suppression.py` (planned with CRM-M11) |
| R6 | A staff echo pauses the bot for that contact | A new test of FO-37 |
| R7 | A post holds only what the channel policy allows, and never a restricted field | `tests/unit/test_team_channel_audience.py` (planned with CH-TEAM-1), changed by FO-43 |
| R7 | A write through the bot runs with the asker's own rights | A new R8 test of FO-43 |
| R8 | A Slack or Teams mention from a mapped member gets an answer inside the policy, and any other mention gets none | `tests/unit/test_slack_connector.py` (planned with CH-TEAM-6), a new test of FO-56 |
| R9 | A campaign send honours the suppression list, and a form makes one lead | `tests/unit/test_crm_campaigns.py`, `tests/unit/test_crm_public_form.py` (planned) |
| All | One booking engine, one inbox, one calendar | Advisory. The reviewer of each slice checks it against §1 |

---

## 10. The slices

**Tier.** HIGH covers health data, money, identity, RLS and migrations (`next-ticket.md` step 1b). **Task.** "reuse" names a task on the board. "new" means the orchestrator makes the task. "cited" means a row names the task and a board search found none on 2026-11-30.

| Id | Rung | Tier | What | Owning spec | Depends on | Task |
|---|---|---|---|---|---|---|
| FO-0 | 1 | LOW | This spec, D241, the §2 row, the INDEX line and the Clinic row of `building_blocks.md` §4.2 | `front_office_apps.md` | none | 4414 (reuse) |
| FO-1 | 1 | STANDARD | BK-0: the booking section. It decides the booking of record against its calendar projection, a booking by staff for a host, the hold, the refund rules setting, and O11 as a block over the BK API | `calendar_events_reminders.md` | FO-0 | 2676 (reuse) |
| FO-2 | 1 | HIGH | The booking store and the staff booking form: an appointment type, a booking for a host and a contact, and its event on the host's calendar (a migration) | `calendar_events_reminders.md` (a BK row) | FO-1, task 2616 | new |
| FO-3 | 1 | STANDARD | My Day: today's appointments, in the one feed registry (FO-G11) | `my_day_feed.md` | FO-2 | new |
| FO-4 | 1 | STANDARD | A tap on a booking opens the patient card | `one_record_card.md` | FO-2, FO-5 | new |
| FO-5 | 1 | STANDARD | Contacts read "Patients" in the clinic (PRN-1 to PRN-3) | `crm_platform.md` §3.4 | none | 4358, 4359, 4360 (reuse) |
| FO-6 | 1 | STANDARD | "Who is coming today?" gives booking cards in chat | `calendar_events_reminders.md` (CE-15) | FO-2 | new |
| FO-7 | 2 | LOW | The K9 record section: the intake, note, photo set and outcome objects, linked to the contact, and the K9 row amended by D241 | `ai_studio.md` K9 | FO-0 | 2412 (cited) |
| FO-8 | 2 | HIGH | C9: field sensitivity, encryption, the read audit and `[restricted]` in each tool result | `ai_studio.md` C9 | none | 1417 (reuse) |
| FO-9 | 2 | HIGH | C8b: the role map at install, for the doctor and named staff | `ai_studio.md` C8b | J2 (task 1200) | new (the row names no task) |
| FO-10 | 2 | HIGH | Restricted record files (FO-G1) | `ai_studio.md`, beside C9 | FO-8 | new |
| FO-11 | 2 | HIGH | The purge keeps clinical records, their files and the booking store (FO-G4) | `ai_studio.md`, `package_host.md` | FO-2, FO-10 | new |
| FO-12 | 2 | HIGH | J10: the residency guard on each outbound path of the record app | `ai_studio.md` J10 | FO-8 | 2408 (reuse) |
| FO-13 | 3 | HIGH | C17: the version lock | `ai_studio.md` C17 | C4a-1 | 2347 (reuse) |
| FO-14 | 3 | HIGH | J8: e-signatures | `ai_studio.md` J8 | FO-13 | 2406 (reuse) |
| FO-15 | 3 | HIGH | Addenda of a signed note, with a SHA-256 hash (FO-G2) | `ai_studio.md`, beside J8 | FO-14 | new |
| FO-16 | 3 | HIGH | The patient copy in 72 hours: a request task, a PDF and a FHIR bundle, through the one audited export path (FO-G3) | `ai_studio.md` | FO-8, D13, I6 | new |
| FO-17 | 4 | LOW | MKT-0: `app_marketplace.md`, with D207 as its base | `app_marketplace.md` | FO-0 | 2820 (reuse) |
| FO-18 | 4 | HIGH | The store listing and the one-step install of a first-party app, with the setup wizard of its setup items (D196) | `app_marketplace.md`, `package_host.md` | FO-17, PKG-8b, task 1341 | new |
| FO-19 | 4 | STANDARD | J6b: the install consent screen | `ai_studio.md` J6 | PKG-8 | new (J6a is task 1426) |
| FO-20 | 4 | HIGH | An uninstall keeps the data and offers an export: the snapshot of MKT-7 before `remove_install` | `package_host.md` PKG-8e, `app_marketplace.md` | FO-18 | new (base: 2222, Done) |
| FO-21 | 4 | STANDARD | "Online consultations" and "Patient records" as listed first-party apps | `ai_studio.md` K9 | FO-7 to FO-16, FO-18 | new |
| FO-22 | 5 | HIGH | O1: the public door | `ai_studio.md` O1 | none | 1506 (reuse) |
| FO-23 | 5 | HIGH | O4: signed links to see, change or cancel a booking | `ai_studio.md` O4 | FO-22 | 1509 (reuse) |
| FO-24 | 5 | HIGH | The slot engine and the public booking page: local time with IST beside it, correct across daylight saving | `calendar_events_reminders.md` (a BK row) | FO-2, FO-22 | new |
| FO-25 | 5 | LOW | The workflow parity section of `workflows_app.md`: FO-W1 to FO-W4 and the scope of tasks 4403 to 4405 | `workflows_app.md` | FO-0 | new |
| FO-26 | 5 | HIGH | O10: payments in Razorpay test mode | `ai_studio.md` O10 | none | 1515 (reuse) |
| FO-27 | 5 | HIGH | O13: confirm on the signed provider event, exactly once | `ai_studio.md` O13 | `WORKFLOW_UNATTENDED_ORGS` (H-328 part (c) is built) | new (the row names no task) |
| FO-28 | 5 | HIGH | A hold across a payment, and a payment after the hold (FO-G5), on the wait node of FO-W1 | `calendar_events_reminders.md` (a BK row), `workflows_app.md` | FO-24, FO-26, FO-25 | new |
| FO-29 | 5 | HIGH | Refund rules as data, and the refund card (FO-G7) | `calendar_events_reminders.md` (a BK row) | FO-26 | new |
| FO-30 | 5 | HIGH | Prices for each currency and region on a catalog product (FO-G6) | `crm_complete.md` CRX-3a | none | new (extends 2736) |
| FO-31 | 5 | HIGH | O9: reminders and confirmations to the contact, in test only | `ai_studio.md` O9 | FO-57 | 1514 (reuse) |
| FO-32 | 5 | HIGH | Durable queued runs, so no booking is lost at a restart | `workflows_app.md` §8.4 | BO-20b, the owner flip of `INGESTION_CONSUMER` | 4405 (reuse) |
| FO-33 | 6 | LOW | WB-0: `whatsapp_bots.md`, with coexistence on an org number and the bot pause | `whatsapp_bots.md` | FO-0 | 2651 (reuse) |
| FO-34 | 6 | HIGH | WB-1 to WB-5: the driver, the bot registry, the number setup, the customer bot runtime and the hand-over | `whatsapp_bots.md` | FO-33 | 2652, 2653, 2654, 2655, 2656 (reuse) |
| FO-35 | 6 | HIGH | O6, O7 and O8: the org number, channel events and conversation steps | `ai_studio.md` | FO-57, `WORKFLOW_UNATTENDED_ORGS` | 1511 (reuse), O7 and O8 new |
| FO-36 | 6 | HIGH | CRM-M11 and O16: consent and its purposes, before the intake | `crm_conversational.md`, `ai_studio.md` | FO-35 | 1439, 2420 (reuse) |
| FO-37 | 6 | HIGH | Coexistence on an org number, and the bot pause on a staff echo (FO-G8) | `whatsapp_bots.md` | FO-34 | new |
| FO-38 | 6 | HIGH | Form-style intake: no model reads a restricted answer (FO-G9) | `ai_studio.md`, beside O8 | FO-8, FO-35 | new |
| FO-39 | 6 | HIGH | O18: automatic replies, the fixed emergency reply and no clinical answer | `ai_studio.md` O18 | FO-35 | 2422 (reuse) |
| FO-40 | 6 | HIGH | Workflow logic nodes: switch, loop, merge, sub-workflow and the error path | `workflows_app.md` | FO-25 | 4404 (reuse) |
| FO-41 | 6 | HIGH | A workflow step that calls a connected MCP or connector tool, with the write gate | `workflows_app.md` | FO-25 | 4403 (reuse) |
| FO-42 | 7 | HIGH | CH-TEAM-1: the team channel record and its check, with the policy rule of quote 7 | `whatsapp_assistant_channel.md` §19 | none | 2442 (reuse) |
| FO-43 | 7 | HIGH | The channel policy: bind a channel to a `group:<slug>`, set what the bot posts, keep the two guards, and write the change into §19 (FO-G13) | `whatsapp_assistant_channel.md` §19 | FO-42 | new |
| FO-44 | 7 | HIGH | CH-TEAM-2: the post step | `whatsapp_assistant_channel.md` §19 | FO-42 | 2443 (reuse) |
| FO-45 | 7 | HIGH | CH-TEAM-4: the forward path and the bot-owned group | `whatsapp_assistant_channel.md` §19 | FO-42, the OBA | 2445 (reuse) |
| FO-46 | 7 | HIGH | Channel ingestion as events with the channel's visibility (FO-G14) | `whatsapp_assistant_channel.md` §19 | Q-group-3, FO-35 | new |
| FO-47 | 9 | HIGH | CRM-M8: campaigns | `crm_conversational.md` | none | 1436 (reuse) |
| FO-48 | 9 | HIGH | CRM-M10: forms with a source tag for each link | `crm_conversational.md` | FO-22, FO-47 | 1438 (reuse) |
| FO-49 | 9 | STANDARD | The typed-message parser (FO-G10) | `crm_conversational.md` | FO-35 | new |
| FO-50 | 9 | HIGH | CRM-M12: the thank-you mail | `crm_conversational.md` | FO-48, FO-36 | 1440 (reuse) |
| FO-51 | 9 | STANDARD | Meeting booking for sales, on the same engine, with the invite from the host's calendar (CE-11) | `calendar_events_reminders.md` (a BK row) | FO-24 | new |
| FO-52 | 9 | STANDARD | The inbound lead score (FO-G12) | `crm_complete.md` | none | new |
| FO-53 | 9 | STANDARD | Follow-up drafts that a member approves, for inbound leads | `crm_complete.md` | FO-52, FO-31 | new |
| FO-54 | 8 | HIGH | CH-TEAM-6: the Slack app, installed for an org by OAuth, mentions in, posts out, and the channel policy | `whatsapp_assistant_channel.md` §19 | FO-43, FO-44 | 2447 (reuse) |
| FO-55 | 8 | HIGH | The Teams app: the bot registration, and an install for an org with one admin consent, kept in `integration_connections` (FO-G15) | `whatsapp_assistant_channel.md` §19 | FO-43 | new |
| FO-56 | 8 | HIGH | Teams: mentions in, posts out through `channel.post`, and the channel policy | `whatsapp_assistant_channel.md` §19 | FO-55, FO-44 | new |
| FO-57 | 5 | HIGH | B6: the writes of a run with no viewer, as the `run_as` member of the install, cut down to its `uses` | `ai_studio.md` B6 | B6a (built dark) | new (B6a was task 1413) |

**Ids and rungs.** FO-54 to FO-57 joined late. Their ids are not in rung order.

**The demo tasks.** The orchestrator makes one demo task for each rung, with the title `Front office · Rung N demo · <what the owner can do>` and the tag `Demo` (`orchestration_playbook.md` §6d).

**Later, outside the rungs.**

- B17, the scribe (task 2341).
- C10b, retention (task 3093), after its four owner decisions.
- C25, the legal hold (task 2356).
- E6, the template gallery (task 1178, cited).
- O14, insights, such as the monthly view of UC §10.
- O20, the team inbox (task 2424).
- Segments, A/B tests, and open and click tracking.

---

## 11. Spec defects found

This PR fixes item 1 with D241, and the board text of items 7 and 9. The others stay as findings for the board.

| # | Defect | Evidence | The fix it needs |
|---|---|---|---|
| 1 | The Clinic row said "Not an EMR", against the clinic record of K9 (D202.8). No decision gave a reason | `building_blocks.md` §4.2. D205 does not say it | Fixed here by D241 |
| 2 | `ai_studio.md` §15 and §19.9 cite C8, C10 and C23. Only the split rows have files: C8a to C8e, C10a to C10c and C23a to C23d | `ai_studio.md` §14 Group C, `ai_studio_rows/` | Cite the split ids |
| 3 | K9 reads OWNER-GATE in the index line and AGENT-SAFE in its row | `ai_studio.md` §14, `ai_studio_rows/K9.md` | Make them agree. The row names the owner gate of the first live payment link |
| 4 | O11 defines resources and its own slot engine, but D205.2 keeps rooms out and lets O11 build no second booking API | `ai_studio_rows/O11.md`, D205.2 | BK-0 (FO-1) makes O11 a block over the BK API, with hosts and no rooms |
| 5 | O21 gives a Metorite sender subdomain for notices, against "Metorite's own mail sender stays off" | `ai_studio_rows/O21.md`, D202.7 point C, D205.2 | An owner decision on which one binds booking notices |
| 6 | `ai_studio.md` §20.1 says the hook fails for a tenant and that no Google sync exists. H-328 part (c) is built, and CE-10a is built dark | `workflows_app.md` header, `gateway/calendar_sync/` | Refresh §20.1 |
| 7 | The §2 row of WS-BK and `building_blocks.md` cite tasks 2677 to 2690, 2754, 2669, 2684, 2683 and 2682. Only task 2676 exists under epic 2675 | Board search on 2026-11-30 | BK-0 makes the slice tasks. This PR corrects the §2 row and the Clinic row |
| 8 | The E4 index line reads "open", and its row says built dark on 2026-11-13 | `ai_studio.md` §14 Group E, `ai_studio_rows/E4.md` | Correct the index line |
| 9 | Task 2852 reads Backlog, but D207 records the owner's approval of all its points. The §2 rows of WS-MKT and WS-OPS named the task as open decisions | `work_plan.md` §3 D207 | This PR corrects the two rows. Close the task |
| 10 | Tasks 1178 (E6) and 2412 (K9) give no hit in a board search | Board search on 2026-11-30 | The orchestrator confirms or makes them |
| 11 | G17 is the save history of a draft app, not the history of a record | `ai_studio_rows/G17.md` | Cite C4a-1, C4a-2 and C4b for record history |
| 12 | D24a keeps 2048 px on the long side of a capture, and a clinical photo needs its full resolution | `ai_studio_rows/D24a.md`, UC §6.2 | FO-G1 keeps the original |
| 13 | `workflows_app.md` §1.4 still says that Metorite is an internal tool with no marketplace | `workflows_app.md` §1.4, D15, D207 | Refresh §1.4 in FO-25 |
| 14 | Tasks 4403, 4404 and 4405 have no spec that names them | `workflows_app.md` | FO-25 |

---

## Changelog

- 2026-11-30: written (task 4414, D241). Facts read on `origin/main` at `76d209444f`.
- 2026-11-30: the owner answered Q-group-1 and Q-group-2 (quote 7, D241.5, D241.6). R8 adds Slack and Teams, and the growth pack moves to R9. `whatsapp_assistant_channel.md` §19 gets a banner that points here.
