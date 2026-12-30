# Front office apps: the App Store's first apps for a clinic and for growth, and workflow parity with n8n (WS-FO)

**Status: PROPOSED, 2026-11-30 (D241, task 4414, epic task 4425).** This is a plan. It orders the work and points to the owning specs, and it copies no fact that another spec owns. The owner answered the questions of §8.1 (D241.5, D241.6, D241.8 to D241.13, D241.17). The owner decided QW-4 (D241.18, §8.2).

Three slices of Rung 7 are on `main`, dark: FO-74 (task 5107), FO-43b (task 5512) and CH-TEAM-1b (task 5124). `team_chats.md` (D271) owns the store and the read of a group message. FO-70a (task 4484), the listen-only trial service, is **built on 2026-12-11** on the branch `wa-group-trial`, not merged. No number is paired, and the service runs nowhere. FO-70d (task 6492) is **built on 2026-12-23** on the branch `mt-fc689c8f-bridge-delete`, not merged. It deletes the retired WhatsApp bridge and the WhatsApp Calls feature (§2.7 TR9). FO-60 (task 4474), FO-61a (task 4475) and FO-77 (task 5110) are on `main`. FO-62a (task 4476) is built, dark: the server part of the host allow list (`workflows_app.md` §16.6). §10 holds the other rows.

**What it is.** The umbrella plan of workstream WS-FO. It joins seven apps, the core blocks under them, the workflow engine that runs them, and one ladder of rungs (`orchestration_playbook.md` §6d, D211).

**Board.** Epic task 4425 in the AI Studio project holds the WS-FO slice tasks and the rung demo tasks (§6, §10). A task of another ladder (WS-BK, WS-MKT, WS-WB, CH-TEAM, CRM or STU) stays with that ladder. Its row here reads "hand-off (D204.10)", and WS-FO does not own it.

**Anchor.** `origin/main` at `a14a2b5be2`, read on 2026-11-30. **V** = verified on `main`, with a path. **P** = planned, with a row or a task. A row state in this spec is a pointer. The owning spec holds the state of record.

**D-number.** `main` holds D239 (merged on 2026-11-30), and the branch `ppl-spec-mt-8fb5c672` holds D240. This spec takes D241. Re-check the number at merge, because the first merge wins.

**The source.** The pilot clinic use case (task 4414) is a clinic in India with one doctor and many patients abroad. This spec cites its sections as "UC §n" (§1 to §15). The repo holds no copy of it, and no detail that names the clinic or a person. §2.1a holds the facts of the use case that the acceptance needs, and none of them names anybody.

**Names.** "Rung 1" to "Rung 9" are the rungs of this ladder. "R1" to "R10" are the standing rules of `work_plan.md` §1.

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

8. "give better photo and video resolution. Orgs should be allowed to purchase storage plans with larger storage."

9. "use industry standard prices for such storage products"

10. "this is fine"

11. "I still stand by my decision that there will be no my WhatsApp connection for individuals' WhatsApp, but the organization itself will have the WhatsApp to orchestrate organizational activities like sales, marketing, customer support, internal chats, and coordination, etc."

12. "done" (the answer to "Say 'add the whatsmeow trial'")

13. "If you're setting up WhatsApp numbers, we should be able to use, say, the same WhatsApp number across different use cases (like sales, marketing, or customer support), or also have the option to have different phone numbers for those different actions. We need to be allowed to set those up accordingly."

14. "all recommended" (the answer to QW-1 to QW-3)
```

Quotes 6 to 14 came through metorite-78 on the same day. The comments of task 4414 hold them:

| Quote | Comment on task 4414 |
|---|---|
| 6, the ask for team bots | `964baf0e-907c-4dd5-a547-88e5fa49330e` |
| 7, the answer to Q-group-1 and Q-group-2 (D241.5, D241.6) | `7fba47a6-34a5-45e9-9c1e-1d636555bc44` |
| 8, the ask for media and storage (D241.7) | `a4da4f1d-98ea-4255-834f-a190a449fb2e` |
| 9, the storage prices (D241.7) | `d2f9a2b0-b9dd-45bd-a805-b2f03911443f` |
| 10, the prices accepted (D241.7) | `3174ed1f-61b4-4111-b101-99c65ddb90cf` |
| "all recommended", the answers to §8 (D241.8 to D241.13) | `e1ad21db-b705-411a-8782-a74c2565b56f` |
| "yes that's right", the Q3 reading confirmed at about 09:55 UTC (D241.9) | `c9b2a87a-d0af-40c4-9c9c-00721640c044` |
| 11 and 12, WhatsApp as the org's channel and the internal trial (D241.14, D241.15) | `e6d3cb92-1f8e-422a-a926-6ed370646ba8` |
| 13, the numbers and purposes of an org (D241.16) | `045bdeb5-148e-4f29-ad6d-f35ebbf87c51` |
| 14, the answer to QW-1 to QW-3 at about 10:25 UTC (D241.17) | `610fe17a-2f24-4acb-8402-7160014a1527` |

The two `...` marks of quote 6 are in the text as relayed. Quote 7 answers the questions Q-group-1 and Q-group-2 of this plan (§8.1). Quote 10 accepts the prices of §2.8.

### 0.1 The answer in one screen

- **The App Store is the marketplace of D207.** Stage 1 lists first-party apps that Metorite reviews. An org browses them and installs one in one step.
- **Seven apps, one set of blocks.** Online consultations, Patient records, Lead capture, Meeting booking, Campaigns, Lead follow-up and Internal team bots. Each app is a Studio package over the core blocks (§1, §2).
- **The patient record lives in Metorite (D241).** It uses restricted fields, restricted files, row rules, a read audit and signed notes. Real patient data waits on WS-37 and a lawyer (§7).
- **The doctor's own Calendar shows each booked patient.** A tap opens the patient card, and My Day lists the day (§3).
- **The workflow engine runs every app.** §5 maps it against n8n and names the gaps.
- **Team bots on WhatsApp, Slack and Teams.** An admin's channel policy decides what a bot posts in a group (quote 7, §2.7). The policy names only what the bound group can read, and a participant who is not a member pauses the posts.
- **WhatsApp is the channel of the org (D241.14, D241.16).** An org sets up one number for several purposes, or one number for each purpose (§2.9). One internal trial of an unofficial client serves the team of Hathi Labs only (D241.15). It reuses nothing of the retired whatsmeow bridge, which FO-70d deleted. D241.18 takes the "My WhatsApp" pane off the navigation.
- **Media at full resolution, and storage packs (D241.7).** The original photo and video stay at full resolution, and an org can buy storage packs on top of its tier (§2.8).
- **Nine rungs.** Each rung ends in a demo on production with sample data, in a Hathi Labs demo org (§6). Making that org on production is an owner act (`calendar_events_reminders.md` §13.9), and its org id goes in the flag lists. No rung 0 exists today.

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
12. WhatsApp in Metorite is the channel of the ORGANIZATION, on org numbers. It serves sales, marketing, customer support, internal chats and coordination. No "My WhatsApp" connects the WhatsApp of a person (D241.14). The WS-FO apps and team bots are that channel. The "My WhatsApp" pane of WA-C6 is `preview` (D241.18, `nav.ts`, `launch_surface.md` §2).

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

### 2.1a The facts of the use case that the acceptance uses

These facts come from the use case of task 4414. They are the journey (UC §5), the hold (UC §6.3), the prices (UC §7) and the refund policy (UC §8). None of them names the clinic or a person. A demo and a test use these values, so the acceptance does not need the outside file.

| Fact | The value |
|---|---|
| Currencies | INR, GBP, EUR, AED and USD. A patient pays in one of the five |
| The amount | It always comes from the catalog product and the signed link (FO-G6). A typed message never sets it (§2.3) |
| The slot hold | A slot is held while the patient pays. The hold expires, and then the slot is free again (FO-G5) |
| Confirmation | A booking confirms only on the payment event of the provider. A message of the patient never confirms it |
| Reminders | One reminder the day before, and one before the call |
| A change 24 hours or more before the slot | A full refund, or a free move to another slot |
| A change less than 24 hours before the slot | No refund. One free reschedule |
| A no-show | One free reschedule |
| The clinic cancels, or the call fails | A refund, or a new slot |
| The consultation took place | No refund (use case §8) |
| The doctor asks for an in-person visit | The patient pays only the difference between the in-person fee and the online fee. The online fee is not refunded (use case §8). In-person visits themselves stay out of scope for the pilot (use case §4) |

The refund rows are the default values of the refund setting (FO-G7, D206.2). Each refund still asks on a card (O10).

### 2.2 (b) Patient records

| Part | Content |
|---|---|
| **What it does** | It keeps the history answers, the photos, earlier reports and the doctor's notes of each patient. Only the doctor and named staff open them. Each read leaves an audit row. A signed note takes addenda only. A patient copy goes out within 72 hours of a request, as a PDF and a FHIR bundle |
| **Core blocks** | Outside people (`crm_contacts`, O5) with the label "Patients" (D238.6). Studio objects for the intake, the consultation note, the photo set and the outcome, each linked to the contact (D238.3). Field sensitivity (C9), row rules (C8b), restricted files (new, FO-G1), record history (C4a-1, C4a-2, C4b), the version lock (C17), e-signatures (J8), the FHIR map (I6), the residency flag (J10), retention (C10b, C25) |
| **Install settings** | The roles (doctor, front desk) and the people or groups of each role, the consent text version, the retention period, the fields that an admin opens to the AI (all closed by default, D174.6) |
| **Use-case sections** | UC §6.2, §6.7, §11, §12 (a chargeback needs the consent, the slot, the outcome and the notes), §14 (retention, staff access) |

**Why the patient data is a Studio object and not an extension field.** An uninstall deletes the extension values of the install by cascade (`package_host.md` §5.3, PKG-8e). A Studio record stays, because the purge and the uninstall keep the `apps` row (`test_the_records_of_studio_objects_stay`, V). So clinical data never goes in `package_field_value`.

### 2.3 (c) Lead capture

| Part | Content |
|---|---|
| **What it does** | A person fills a form from a link, a QR code, an embed or a kiosk. A person clicks a website button that opens WhatsApp with a typed message. Each path makes or finds one contact, records consent, tags the source and gives the lead an owner |
| **Core blocks** | CRM forms (CRM-M10, task 1438) on the public door (O1, task 1506), surfaces and kiosks (O2, O3), outside people and the person merge (O5, O15), consent (CRM-M11), the org number (O6), the typed-message parser (new, FO-G10) |
| **Install settings** | The forms, the source tag of each link, the owner rule, the consent text version, the pipeline |
| **Use-case sections** | UC §2 ("How patients arrive from the website"), §6.1 (read the typed message), §7 (the "fee shown" line), §15 (the typed message carries through) |

**The amount never comes from a message.** A "fee shown" line in a typed WhatsApp message is a hint for staff only. The amount of a payment always comes from the catalog product (CRX-3a, D205.7) and the signed link (O4) that carries it. When the hint and the catalog differ, staff see both on the conversation, and the patient pays the catalog amount.

- **The Rung 5 fence.** `tests/unit/test_payment_amount_source.py` (planned, FO-26) holds a case where a message with an edited fee line changes no amount. It needs no parser, so Rung 5 does not wait on Rung 9.
- **The Rung 9 fence.** `tests/unit/test_typed_message_parser.py` (planned, FO-49) adds the parser case later.
- **The owner of the rule.** FO-26 is a hand-off to task 1515, so the O10 row carries the rule and its fence (`ai_studio_rows/O10.md`, amended by D241).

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
| **Core blocks** | CRM campaigns (CRM-M8, task 4470), sends to outside people (O9, task 1514), mail merge (I3), the thank-you mail (CRM-M12, merged into task 1438), consent and suppression (CRM-M11, task 1439), the purposes of O16 (task 2420) |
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

**Inbound only (Q3, D241.9).** The "follow-up" of this app is for a lead who contacted the org and consented. Outbound sequences are a non-goal on record (`crm_conversational.md` "Non-goals", `crm_platform.md` "Marketing automation, sequences"). Cold outbound lists risk DPDP and break the WhatsApp Business policy. The owner decided that the non-goal stays (D241.9, §10b).

**The score has no slice today.** `crm_platform.md` lists lead scoring as a gap ("CRM-X14 scores deals only"). FO-G12 names the row.

### 2.7 (g) Internal team bots

**The ask (quote 6).** The bot joins the internal groups of a company, understands what happens there, takes requests and acts as a team member. An admin approves what each group may see.

**CH-TEAM specifies most of it already.** `whatsapp_assistant_channel.md` §19 (CH-TEAM, epic task 2431, tasks 2442 to 2447) owns Mira in team channels. This spec adds three gap rows (FO-G13 to FO-G15). The owner decided its questions Q-group-1 to Q-group-5 (§8.1, D241.5, D241.6, D241.11 to D241.13). It does not copy CH-TEAM.

| Part | Content |
|---|---|
| **The seam** | The same bot seam as the customer bot: a bot is an install that acts as a `run_as` member, cut down to its allow list (D205.6). WS-WB is the product layer (D205.8). Group grants use the one grammar, `group:<slug>` (D12). WhatsApp is bots, and the inbox stays on hold (D205.3) |
| **Shape 1: 1:1** | Each member chats with the bot alone. The member channel of `whatsapp_assistant_channel.md` exists today. Its status line holds its live state |
| **Shape 2: a bot-owned group** | The bot makes the group, and people join by an invite link (`whatsapp_assistant_channel.md` §19.2 facts 1 to 3, read from Meta on 2026-11-09). A group holds 8 participants at most, and it needs an Official Business Account (OBA). The shared bot number makes the groups (Q-CHT-3, owner, 2026-11-08). D206.1 holds for the Groups API: a group bot there runs only on a number whose business holds an OBA. The shared number needs the OBA of Hathi Labs, which owns it. An org's own API number needs the org's own OBA, later (D241.12) |
| **Shape 3: a larger team** | 1:1 fan-out on the bot, or a channel bot on Slack (CH-TEAM-6) or Microsoft Teams (new, FO-55, FO-56). Quote 7 decides Teams, and it supersedes the answer to Q-CHT-6. Google Chat is a non-goal (§10b) |
| **An unofficial client** | Never for a customer. It breaks the WhatsApp terms and risks a ban (D122.2, D206.1). One bounded internal trial for the team of Hathi Labs is allowed (D241.15, below) |

**The message cost.** A member who talks to the bot costs nothing. A reply that is not a template is free, and a utility template inside an open 24-hour window is free. Only a message that the bot starts outside a 24-hour window costs money. In a group, each message that is not a template is free, and Meta charges a template for each recipient that gets it. The group pricing page also states the cap of 8 participants. metorite-78 checked both pages on 2026-11-30:

- 1:1 pricing: https://developers.facebook.com/documentation/business-messaging/whatsapp/pricing
- Group pricing: https://developers.facebook.com/documentation/business-messaging/whatsapp/groups/pricing

`whatsapp_assistant_channel.md` §19.2 fact 6 reads only "The Groups API uses per-message pricing" (read on 2026-11-09). The read of 2026-11-30 adds the detail above: a group message that is not a template costs nothing. FO-43 brings fact 6 up to date, with the source link.

**The information boundary (decided by quote 7, with limits).** The admin's channel policy decides what a bot may post in a group (D241.6). The policy is a ceiling inside the grant model of D12, and not a third axis (`building_blocks.md` §4.9, "No company adds a third axis"). Limits (a) to (e) bind it. Rule 5 is new, and the owner accepted it (D241.11).

| # | Rule | Owner | Fence |
|---|---|---|---|
| 1 | An admin binds each team channel (a WhatsApp group, a Slack channel or a Teams channel) to one Metorite group (`group:<slug>`) | FO-G13 | `tests/unit/test_team_channel_policy_r8.py` (FO-43b, built 2026-12-07, dark) |
| 2 | The admin sets the policy of the channel: the projects, apps, record kinds and fields that the bot may post there, and the actions that its members may ask for. **Limit (a): the policy may name only what the bound `group:<slug>` can read** (D12). The API refuses a save that names more. At post time, a part that the group can no longer read comes out | FO-G13 | `tests/unit/test_team_channel_policy_r8.py` (FO-43b, built 2026-12-07, dark) |
| 3 | Decided (D241.6). The policy decides what the bot posts (quote 7). A tag run reads as the asker, and a workflow post reads as the `run_as` member of the workflow (D205.6, D-CHT-2 of `whatsapp_assistant_channel.md` §19). Each read is cut down to the policy and to the read of the bound group | FO-G13, D241.6 | `tests/unit/test_team_channel_read_scope_r8.py` (CH-TEAM-1b, built 2026-12-10, dark) |
| 3a | **Guard kept: a write runs with the asker's own rights**, inside the actions that the policy allows. So a member cannot do through the bot what the member cannot do alone. The owner may correct this line | FO-G13, CH-TEAM-4 item 8 | `tests/unit/test_team_channel_write_as_asker_r8.py` (FO-43c built the guard half on 2026-12-10, dark. FO-43c-2, task 6067, builds the write half, split into FO-43c-2a, task 6099, and FO-43c-2b, task 6100) |
| 3b | **Limit (b): a private part passes the asker's own read.** A part outside the policy goes to the asker in the 1:1 chat only when the asker may open it alone. The asker's own 1:1 run reads that part, with the asker's rights. The channel run never reads it, so the channel model never sees it. Else the bot says that it cannot share it | FO-G13 | `tests/unit/test_team_channel_private_part_r8.py` (FO-43c, built 2026-12-10 at the seam, dark. No code delivers the hand-off yet) |
| 3c | **The effect, so that the owner can correct it.** Every participant is a mapped member, or the bot posts nothing (rule 7). So a member in the channel but outside the bound group sees what the policy allows. That is never more than the bound group can read | FO-G13 | Rules 2 and 7 |
| 4 | **Guard kept: a restricted field (C9) never posts, whatever the policy says (D174.6).** Pay, health, bank and ID numbers are off by default. The owner may correct this line | C9, FO-G13 | `tests/unit/test_team_channel_restricted_field.py` (planned, FO-43c-3, task 6068) |
| 4a | **Limit (c): the tool rule of CH-TEAM-1 stays.** A channel run calls only the named list (`CHANNEL_RUN_TOOLS`). No tool that gives an aggregate or a count, a snippet or a retrieval passage, or a search joins it (`whatsapp_assistant_channel.md` §19.3, CH-TEAM-1). The policy narrows the list, and it never adds a tool. **One amendment (D250):** `read_earlier_group_messages` joins the list. It returns only messages of the channel's own group, and it does no search. Its one parameter is the run (FO-74) | CH-TEAM-1 | `tests/unit/test_team_channel_read_scope_r8.py` (CH-TEAM-1b, done-when 7 and 8, built 2026-12-10, dark) |
| 5 | Decided (D241.11). The bot keeps the messages of a bound channel as channel events with the visibility of that channel, never of the whole org, for a retention period that the admin sets. That visibility is the bound `group:<slug>` (D12). A task or a decision from them is a suggestion that a member accepts (C21). **The store (D271):** `team_channel_messages`, which `team_chats.md` §3 owns. FO-46 merges into TC-2a. The people that the admin names read a group (D-TCH-3). The bound group decides a post only. This amends CH-TEAM-4 items 4 and 5 and its done-whens 5, 7 and 8 | FO-G14, D241.11 | `tests/unit/test_team_channel_events_r8.py` (planned, FO-46) |
| 6 | Group text is untrusted data. It never widens the rights of the bot (`building_blocks.md` §6.4) | CH-TEAM-4 | `tests/unit/test_wac_group_tag.py` (planned, CH-TEAM-4) |
| 7 | Only a participant who maps to an active member may ask the bot. A tag from anyone else gets no answer (CH-TEAM-4 item 2). **Limit (d): a participant who maps to no member PAUSES the bot's posts in that channel.** Any participant can forward a WhatsApp invite link, so the list of people who got the link proves nothing. The same holds for a Slack Connect user of another workspace and for a Teams guest or external user. The bot posts nothing there until an admin maps the participant to a member, approves the participant as a guest, or removes the participant. While a guest is in the channel, a post holds no record (D241.13: the policy never shows a record to a participant who maps to no member). The bot tells the admin in the app, never in the group | CH-TEAM-4, FO-G13 | `tests/unit/test_team_channel_outsider_pause_r8.py` (FO-43c, built 2026-12-10 at the seam, dark. The notice to the admin is FO-77) |
| 8 | The bot posts a notice when the group starts. It tells the participants that a bot reads the group | CH-TEAM-4 item 6 | `tests/unit/test_wac_group_tag.py` (planned, CH-TEAM-4) |
| 9 | Each post and each act leaves an audit row. A write parks for the asker, and money or a send to an outside person always asks (D131.7) | CH-TEAM-2, CH-TEAM-4 item 8 | `tests/unit/test_workflow_channel_post.py` (planned, CH-TEAM-2) |

**Limit (e): the fences.** The last column names the test file of each rule. Each file is planned, and the slice in its brackets writes it. A rule with no file is advisory (R7).

**CH-TEAM-1 done-when 2 stays true.** It reads: "A channel with an outsider shares no record at all." Rule 7 pauses every post while an unmapped participant is in the channel, and a post holds no record while a guest is there. So FO-43 keeps that done-when and its test unchanged.

**What quote 7 changes in CH-TEAM.** Among mapped members, the participant test of CH-TEAM-1 and CH-TEAM-4 item 7 no longer bounds a post. The policy bounds it, inside the read of the bound group (limit (a)). The rest of CH-TEAM-1 stays. That is the named tool list and its rule for the tools that never join it (limit (c)). It is also the check on send of each record in a message, now against the policy, and done-when 2.

**The done-whens that D241.6 and D241.11 amend.** Each one keeps its test. It reads "the policy" where it read "one participant cannot open". `whatsapp_assistant_channel.md` §19 holds an "Amended by D241" line under each block:

| Slice | What changes | Decision |
|---|---|---|
| CH-TEAM-1 | Done-whens 1, 4 and 9 | D241.6 |
| CH-TEAM-2 | Done-when 2 | D241.6 |
| CH-TEAM-4 | Done-when 4, and the group notice of item 6 ("It shares only what everyone here can open") | D241.6 |
| CH-TEAM-4 | Item 4 (the window), item 5 (what Mira keeps), the "last 24 hours" of the notice of item 6, done-whens 5, 7 and 8 | D241.11 |
| CH-TEAM-6 | Done-when 3 | D241.6 |

FO-43 writes the change into the body of `whatsapp_assistant_channel.md` §19.

**The internal trial of an unofficial client (D241.15).** The owner allows one bounded trial, so that a team bot can sit in the existing WhatsApp groups of Hathi Labs, of any size. **D272 (2026-12-12)** opens the listen-only link to every org, from the app (`team_chats.md` §7.12). The tag and the answer stay for Hathi Labs only.

**FO-70d deleted the retired bridge (task 6492, 2026-12-23).** The owner retired it on 2026-10-08 ("One official way in", `whatsapp_message_manager.md` §12). It was a second whatsmeow service. It read the shared `.env` of the Meta token, and it wrote the `wa_*` tables. These parts stay:

- Migrations 112, 117 and 128 (R6). A row of `wa_accounts` can still say `provider = 'whatsmeow'`, and the call tables keep their rows.
- Such an old row still lists, as "disconnected", and its messages still read. A send, a transcription and an approved broadcast answer 409 in plain words. The enrichment sweep skips the row. Fence: `tests/unit/test_wa_retired_personal_number.py`.
- The line `WHATSAPP_BRIDGE_ENABLED=0` in the `.env` of the Metorite box, as a guard. `scripts/vps_apply.sh` writes it at each deploy, stops the unit and removes its files. An older script starts the bridge again when the line is absent. Fence: `tests/unit/test_vps_retires_wa_bridge.py`.
- The folder `/opt/acb/data/whatsapp_bridge` on the box. It can hold a session store and recordings, so the owner decides its end.

So the trial is NOT a switch-on of that bridge. These rules bind it:

| # | Rule | Fence |
|---|---|---|
| TR1 | **Every org, one device each (D272, 2026-12-12).** It replaces "Hathi Labs only" of D241.15. An admin of any org connects its number in Team chats (`team_chats.md` §7.12). The flag `TEAM_CHATS_CONNECT_ORGS` and the flag `TEAM_CHATS_ORGS` must both hold the org. Each device belongs to one org, and its messages reach that org only. The tag and the answer in a group (FO-71b) stay for Hathi Labs only | `tests/unit/test_wa_connect_r8.py` and `tests/unit/test_wa_trial_ingest_r8.py` (TC-WA-1) |
| TR2 | **A company number.** Use a company number that has been in normal use for one to two weeks, never the number of a person. The page says so before the first scan (`team_chats.md` §7.12) | Advisory. The page shows the words |
| TR3 | **A separate small service.** It shares no code path, token or secret with the Meta app (1026010120498250) or with its Tech Provider standing | `tests/unit/test_wa_trial_isolation.py` (built, FO-70a). It asserts four things. The service never names `/opt/acb/app/.env`. It imports nothing of `routes/whatsapp/transport`. It writes no `wa_*` table. Its secret check fails closed when the secret is not set |
| TR4 | **A transport only, with its own kind.** Its messages enter the same channel seam, the same policy (§2.7), the same audit and the same approvals as Rung 7. So a ban or a stop changes nothing else. A trial group has its own transport kind, so `channel.post` never routes it through Meta | `tests/unit/test_wa_trial_transport.py` (R8, FO-71b): a post to a trial group never reaches the Meta adapter |
| TR5 | **One flag stops it.** An org off `TEAM_CHATS_CONNECT_ORGS` gets a signed 404 from the door, and the service then drops each message of that org. **Disconnect** in the app logs one device out. The service sends nothing to WhatsApp but the pairing, the logout, the one answer to a tag (FO-71b, `TEAM_CHATS_REPLY_ORGS`) and the direct message to a linked member (D286, `WHATSAPP_TEAM_NUMBER_ORGS`, `team_chats.md` §7.12.8). Its own rules allow that answer only to a message that it read in the last 15 minutes | `tests/unit/test_wa_trial_isolation.py`, `listen_test.go` and `control_test.go` of the service |
| TR6 | **Keys at rest, in its own store.** The service encrypts the session keys of the linked device at rest. The session store lives in the trial service. It may also hold a message that the gateway has not taken yet. This is an R5 exception: the store holds the keys of one company device, and no tenant row. A copy of the file alone is useless. A copy of the whole disk is not, so the owner then unlinks the device | `store_test.go` and `config_test.go` of the service, and `tests/unit/test_wa_trial_isolation.py` (built, FO-70a) |
| TR7 | **A notice** in each group says that a bot reads the group. A person posts it, pins it and puts it in the group description, because a pin ends. No group is linked before an admin confirms the notice | `tests/unit/test_wa_trial_ingest_r8.py` (planned, FO-71a) |
| TR8 | **Limits against a ban.** Age the number for 1 to 2 weeks first. Join only by the invite of a member. Answer in a group only when a member tags or asks the bot. Write a direct message only to a linked member, inside the limits of `team_chats.md` §7.12.8. Send no broadcast. Keep a rate cap. Send plain text and images only, with no buttons and no lists | `tests/unit/test_wa_trial_transport.py` (R8) and `send_test.go` for the tag rule, the rate cap and the message kinds. The age of the number is advisory |
| TR9 | **The old bridge goes first (D241.15).** FO-70d deletes it with the Calls code (the owner, 2026-12-23, task 4854). That decision narrows D115 point 2 ("Do not delete WhatsApp code"). The point no longer covers the personal-number bridge and its calls. It still covers all other WhatsApp code. The trial never reuses the shared env file, the shared secret, the `routes/whatsapp/transport` ingest or the `wa_*` tables | The four assertions of TR3. `tests/unit/test_wa_retired_personal_number.py`: no route of the bridge or of the calls exists |
| TR10 | **The admin of an org pairs in the app (D272).** The flip of `TEAM_CHATS_CONNECT_ORGS` on a box, the first start of the unit and the move of the device that the owner paired on 2026-12-12 stay owner acts. The unit under `deploy/` is the `deploy-write` act. **On Aroh** the TR10 acts are `AROH_WA_LINK=on` in `gcp.prod.conf` with `infra.sh configure`, and the flag `*` of the parity overlay (Ishaan 2026-12-17, tasks 6398 and 6346) | Advisory. Aroh: `tests/unit/test_wa_trial_isolation.py` |

**Q-FO-CALLS (closed, 2026-12-23).** The question was whether the WhatsApp Calls code stays when its bridge goes. The owner answered on task 4854: "Delete the Calls code with the bridge". So FO-70d deletes both, and the broken audio socket of task 4854 goes with them.

The trial amends the founder decision of July 2026 in `whatsapp_message_manager.md` ("official WhatsApp Business Platform only", "unofficial linked-device routes dropped"), for this trial only. It also amends D122.2 and D206.1 for this trial only. D206.1 reads "No unofficial driver for existing office groups. Group bots only for an organization with an Official Business Account." The OBA rule of D241.12 binds the Groups API, and the trial does not use that API.

**Rung 7 builds now (owner, 2026-12-04).** One lane builds FO Rung 7 now, for Hathi Labs only, on the trial. This changes the order of D241.8 for Rung 7 only. A customer keeps the official paths: a bot-made group of up to 8, the forward path, Slack and Teams.

**Five rows that the owner added on 2026-12-04.** D250 holds the read-back, and D251 holds the summary. `whatsapp_assistant_channel.md` §19.3 (CH-TEAM-4) holds the amended items.

| Row | Rule | Fence |
|---|---|---|
| FO-73 | **The spike.** On a test number and a test group, never a real group, it proves five facts: the history sync, the sender identity, the tag data, the quoted-message id and the participant list. The task holds each answer with masked evidence | Advisory (R7). The spike ships no production code |
| FO-74 | **The read-back (D250).** A tag run reads since the last answer of the bot, 50 at most, and the message that the tag replies to. It pages back 50 at a time, to 500 messages or 7 days by default. An admin can change the cap, never past the retention period. It reads only its own group. Built dark, see the note below the table | `tests/unit/test_team_channel_readback_r8.py` (R8) and `tests/unit/test_team_channel_readback.py` |
| FO-75 | **The summary (D251).** In the asker's own run, only the groups that the asker can read, one summary for each group, with links to the messages. It never names another group. **Built as TC-9b** (task 6321), the chat tool `team_chats_day` | `tests/unit/test_team_chats_day_r8.py` and `tests/unit/test_team_chats_structure.py`, with a second org and a member outside the group |
| FO-76 | **The confirm card.** FO-43c-2 owns the card: a write from a group parks as a My Day decision of the asker. FO-76 adds the push to the asker and the link in the group. Only the asker sees and confirms the card. The act runs with the rights of the asker (rule 3a) | `tests/unit/test_team_channel_confirm_card_r8.py` (planned, FO-76) |
| FO-77 | **The unmatched list.** The admin sees the unmatched participants of each group. The admin matches one to a member, approves a guest, or marks "ask to remove". The bot removes nobody and tells the admin only in the app | `tests/unit/test_team_channel_unmatched_r8.py` (planned, FO-77), with an admin of another org |

**FO-74 as built (task 5107, dark).** The flag is `WHATSAPP_GROUP_READBACK_ORGS`, owner-only.

- `routes/whatsapp_channel/readback.py` reads `wa_messages` of one `wa_chats` row of kind `group`. D271 moves the store to `team_channel_messages`. So FO-74 gets a second `GroupHistoryReader` before its flag flips, and its `chat_id` becomes the channel.
- An admin can lower or raise the cap. The retention period clamps the days, and 500 clamps the messages. This is a decision of the build, and the owner may change it.
- Only an integer counts, and a bool is not an integer. A cap or a retention period of 0 or less reads nothing, and so does a value of any other type. A value that is not set gives the default.
- No database session is open while `tier-stt` runs. A second short session writes the text once.
- Until FO-46 sets a retention period, the default is 7 days.
- Three protocols hold the parts that FO-46, FO-71 and FO-73 decide: `GroupHistoryReader`, `ReadbackPolicySource` and `VoiceTranscriber`.
- The R8 file tests a second org and a second group.

**FO-46 and the org number.** The trial does not need STU-O6 (task 1511) to give FO-46 a number. A trial group is not an org number, and FO-46 claims none. So the board link from task 1511 to FO-46 (task 4449) goes. So the FO-46 row depends on WB-46 (task 4560) and no longer on FO-35. One chain stays: WB-46 as specified comes after O6. The audit of WB-46 decides whether the channel-event part can go before O6. FO-46 also depends on FO-45, whose group path waits for the OBA. The audit of FO-46 confirms that the trial needs neither the OBA nor a live Meta group.

**Two numbers for a clinic.** A coexistence number cannot hold a group, because Meta offers groups only to API numbers with an OBA (§19.2 fact 1). So the clinic keeps its customer number on coexistence (Rung 6) and uses the shared bot number for its team (Rung 7).

### 2.8 Media at full resolution, and storage packs (D241.7)

**The ask (quotes 8 to 10).** Photos and videos keep a better resolution, and an org can buy more storage at the prices of the industry. This serves every app, and the clinic photos of §2.2 first.

| Part | Content |
|---|---|
| **The original** | The ORIGINAL photo or video stays at full resolution in the one object store (`acb_common/object_store.py`, `OBJECT_STORE_ENABLED`, D108). It goes through the one Files seam (`artifacts` and its one writer, `building_blocks.md` §2). No app adds a byte store. This rule is advisory (R7): the Files row of `building_blocks.md` §2 names no fence, so the reviewer of each slice checks it |
| **The display copy** | The D24a re-encode (`gateway/signature_image.py`, `encode_capture`, `MAX_CAPTURE_SIDE = 2048`) becomes the display copy. It is no longer the only copy |
| **Location** | GPS and the other location tags come out of the original with no loss of image data. This is a change of the metadata only, not a new encode |
| **Video** | A video gets a copy that a browser plays, and a poster frame. The gateway serves both with HTTP range requests |
| **Restricted files** | A clinical file is encrypted, with its original and its copies (FO-G1) |
| **Prerequisite** | Task 701 (MT-1g) moves the files off the disk of the box and out of the BYTEA column of `studio_record_files` (10 MB cap, `infra/postgres/523_studio_record_files.sql`) |
| **Upload size** | The largest file follows the plan of the seat (the Limit row of `seat_plans.md` §6, PLN-14) |

**Storage packs.** Each tier keeps its allowance: 30 GB, 250 GB or 1 TB per seat, pooled per org (`seat_plans.md` §3.1, PLN-15 of epic 1273). Its task 1326 is not verified on the board.

An org may BUY packs on top of it. The sale goes through the one billing seam (PLN-1) and the entitlement intersect. A pack raises the storage Limit of the org (`seat_plans.md` §6), so it adds no fourth mechanism. `seat_plans.md` PLN-51 (task 4483) holds the row. It amends `seat_plans.md` §6, where each mechanism reads the tier row, because a pack is per org.

| Pack, per org | A month | A year |
|---|---|---|
| 100 GB | $3 (₹249) | $30 (₹2,490) |
| 1 TB | $30 (₹2,499) | $300 (₹24,990) |
| 10 TB | $300 (₹24,999) | $3,000 (₹2,49,990) |

- **The owner accepted this table on 2026-11-30.** A year costs 10 times the month (two months free), so each rupee price follows its own row. The same dollar amount can map to two rupee prices, for example $30 is ₹2,490 a year for 100 GB and ₹2,499 a month for 1 TB.
- **Tax.** GST comes on top of each price.
- **The anchor.** Google Workspace sells more storage at $300 for 10 TB a month (https://support.google.com/a/answer/12284220?hl=en). metorite-78 gave the anchor on 2026-11-30. This spec did not read the page again.
- **The cost check.** D108 storage costs $0.02 per GB, about $20 per TB a month. So a full pack keeps about a third of its price as margin.
- **At 100%.** New uploads stop with a "buy more storage" step: a 413 with a reason and the next step (the Limit row of `seat_plans.md` §6). Nothing is deleted.
- **The first live charge is an owner act** (§7, `CLAUDE.md` §3a rule 3).
- **The owners of storage.** WS-PLN (epic 1273) owns PLN-15 and the packs. D108 owns the object store, and AROH-6 (task 4243) merged it with its setting off. Task 701 moves the bytes. D24a and D24d own the copies and the video cap, and C10a owns the org caps.

### 2.9 Org WhatsApp numbers, routes and purposes (D241.16, input to WB-0)

**INPUT TO WB-0 (task 2651).** `whatsapp_bots.md` (WB-0) owns the design. This section is the input that the owner gave on 2026-11-30 (quote 13). FO-72 builds it on Rung 6.

**An extension of O6 and WB-3, not a second store.** O6 owns the org number: a package claims a number and a keyword through the WS-PKG point `channels`, over the lookup of migration 230. WB-3 is the number setup. The purposes and routes of this section sit on the O6 claim. They add no second number store and no second router beside O6.

**The model: Number, then Route, then Destination.**

- An org connects any count of numbers by Embedded Signup. The mode of each number is the phone app plus the API (coexistence), or the API only.
- Each number carries one or more PURPOSES: sales, support, marketing, bookings, notices and internal.
- A purpose binds to a destination that exists. It never adds a store:

| Purpose | Destination |
|---|---|
| Support | A ticket queue of WS-TKT: a project, a group and round robin |
| Sales | A CRM pipeline |
| Bookings | The booking calendar (WS-BK) |
| Marketing | Campaigns (CRM-M8) |
| Internal | A team channel (CH-TEAM) |
| Notices | The sends of O9, with templates |

Each purpose has a bot with its allowed actions, a team (`group:<slug>`), hours and away text, an assignment rule, templates and a consent kind.

**The route on a shared number.** The router tries these steps in order, and the first match wins:

1. The entry link or the ad: the text tag of a `wa.me` link, or the referral of a click-to-WhatsApp ad.
2. The open items of the contact. An open ticket goes to support. An open deal goes to its owner. A next booking goes to bookings.
3. The intent that the AI reads.
4. A menu, when the router is not sure.

**The setups.**

- One number for all purposes. This is the default.
- One number, plus a separate number for marketing. Spam reports on broadcasts lower the quality rating of a number, so keep them away from support and notices. The setup wizard suggests a marketing number when an org turns broadcasts on.
- One number for each purpose.
- One number for each branch, each country or each brand.

**The rules.**

- One CRM contact covers all the numbers of the org.
- A conversation has one owning purpose at a time. It moves only by a hand-off.
- Consent is per PURPOSE, not per number. STOP stops marketing on every number of the org, and service messages go on (D241.17). O16 is the one consent store, and it extends the one consent record of CRM-M11.
- The 24-hour window and the templates are per number.
- The quality rating and the send limits are watched per number. Marketing pauses when the rating drops.
- The cost is booked to each purpose.

**The edge cases.** WB-0 gives each one a rule:

- The same contact writes on two numbers at once.
- A reply to a campaign is a support issue.
- A support contact wants to buy.
- Staff reply in the phone app in the middle of a flow. The bot pauses, and "Hand back" resumes it.
- Two staff members reply at once.
- Free text after the window is blocked, and a template picker opens.
- Meta rejects or pauses a template.
- The quality drops, or a send limit is hit, in the middle of a campaign.
- The 60-day signup token expires, or a number is registered again and disconnects. A warning goes out 7 days before.
- A contact blocks or reports the number.
- STOP comes in Hindi, Telugu or Hinglish.
- A family shares one phone, or a contact changes the number.
- International numbers and quiet hours.
- Media limits, voice notes, a location and documents.
- Webhooks that come twice or out of order.
- A desk is removed, or an employee leaves, and the work moves to another person.
- A number moves to Metorite from another provider.
- Data residency in India.

**The test cases.** They are the acceptance of WB-0:

| # | The test |
|---|---|
| T1 | One number with three purposes sends "buy" to sales, "late order" to support and a campaign reply to sales. It shows a menu when it is not sure |
| T2 | With separate numbers, the sales team cannot open a support chat with no grant |
| T3 | One contact on two numbers is one CRM contact with two linked threads |
| T4 | STOP on any number stops marketing on all of them, and notices still go |
| T5 | A drop in quality pauses marketing only |
| T6 | Free text after 24 hours is refused, with a template picker |
| T7 | A reply from the phone app pauses the bot, and "Hand back" resumes it |
| T8 | A webhook that comes twice makes one message |
| T9 | A token warning goes out 7 days before the expiry |
| T10 | Each purpose has its own reply after hours |
| T11 | A support queue assigns by round robin and escalates on its SLA |
| T12 | A restricted field never shows to the team (`group:<slug>`) of a purpose that has no grant for it |
| T13 | The spend of each purpose matches the billing of Meta |
| T14 | A disconnected number keeps its history and refuses a send, with a clear reason |
| T15 | Two brands reply from the right number with the right display name |

**The owner's defaults.** The owner decided QW-1 to QW-3 (D241.17, §8.1). One number is the default. A purpose sees a summary and the open items of the history of another purpose, and the full history needs a grant. Consent is per purpose.

---

## 3. The tight integration with Metorite

| The need (quote 4) | How it works | The seam | State today | Row |
|---|---|---|---|---|
| A booking is an event in the doctor's own Calendar | The booking engine writes the booking, and the booking shows as an event on the host's calendar with the patient's contact link and the video link | `calendar_entries` has `crm_contact_id` and `conference_url` (`calendar_events_reminders.md` §3.3) | CE-4 built dark behind `CALENDAR_EVENTS`. No box has it on | FO-1, FO-2 |
| The booking stays when a member leaves | The member purge deletes the owner's own `calendar_entries` (`routes/admin/members.py`, the `calendar_entries` row of `_PURGE_DELETES`). So the record of a booking cannot live only in that row | The booking store of BK-0 | Decided: a `bookings` table is the record, and the entry is its projection (`calendar_events_reminders.md` §13.2) | FO-1 decided it, FO-11 fences it |
| My Day lists today's patients | A card kind for today's appointments, through the one feed registry | `routes/shell/feed.py` | My Day reads no `calendar_entries` today (`feed.py:182`) | FO-3 |
| A tap opens the patient summary | The event opens the one record card of the contact, and the record panel of the package shows on it (D238.7) | `one_record_card.md`, `package_host.md` §8.5 | No row. `one_record_card.md` names no tap from a calendar event, so FO-4 writes the row | FO-4 |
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
| Booking engine | The booking section of `calendar_events_reminders.md` (BK-0) | Epic 2675, BK-0 task 2676 | Specified in `calendar_events_reminders.md` §13, rows BK-1 to BK-8 and BK-1a | a, d |
| Calendar events | `calendar_events_reminders.md` §3 | CE-4 (migration 331), CE-5a, CE-15 | Built dark (`CALENDAR_EVENTS`, `NEXT_PUBLIC_CALENDAR_EVENTS`). The Event kind is task 2616 | a, d |
| External calendar read and write | `calendar_events_reminders.md` §8 | CE-10a, CE-11 | CE-10a built dark (`gateway/calendar_sync/`, `CALENDAR_SYNC_READ`). CE-13, the task blocks out, built dark (`calendar_sync/task_out.py`, `CALENDAR_SYNC_WRITE`). CE-11, an event out, specified | a, d |
| Bookings block | `ai_studio.md` §20.5 item 11 | O11 | Specified | a |
| Outside people | `ai_studio.md` O5 | Task 1510 | Specified | all |
| Person match and merge | `ai_studio.md` O15 | Epic 2732 (task 2419 merged into it) | Specified | a, c |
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
| Consent for each purpose | `ai_studio.md` O16 | Task 1439 (task 2420 merged into it) | Specified | a, b, e |
| Field sensitivity | `ai_studio.md` C9 | Task 1417 | Specified | b |
| Row rules | `ai_studio.md` C8a to C8e | C8a task 1416 | C8a built dark. C8b (the role map, after J2 task 1200) to C8e open. C8c binds search, C8d workflows (after B6), C8e the MCP door (after MCP-P2) | b |
| Org caps and retention | `ai_studio.md` C10a, C10b, C25 | Tasks 3092, 3093. C25: no task, a line of epic 1138 (was 2356) | C10a built dark. C10b waits on four owner decisions. C25 specified | b |
| Suggest and confirm | `ai_studio.md` C21 | No task, a line of epic 1138 (was 2352) | Specified | b, f, g |
| The consultation scribe | `ai_studio.md` B17 | No task, a line of epic 1137 (was 2341) | Specified. Later, outside the rungs | b |
| Lookup lists | `ai_studio.md` C19 | Task 2350 | Specified. The drug list of K9 | b |
| Record history | `ai_studio.md` C4a-1, C4a-2, C4b | Tasks 3084, 3085, 3086 | Built dark | b |
| Version lock and e-signatures | `ai_studio.md` C17, J8 | Tasks 4466 (C17, was 2347) and 4467 (the sign-off, was 2406). The board audit dropped J8 under D206.4 | Specified. No row names an addendum | b |
| FHIR map | `ai_studio.md` I6 | Task 2403 | Built (`acb_common/studio_fhir.py`, fence `test_studio_fhir.py`). No caller yet | b |
| Residency flag | `ai_studio.md` J10 | Task 2408 | Built (`acb_common/studio_residency.py`). No call site yet | b |
| Clinic template | `ai_studio.md` K9 | Task 4465 (was 2412) | Specified | a, b |
| Install consent screen | `ai_studio.md` J6 | J6a task 1426 | The model is built (`acb_common/studio_consent.py`). The screen is open | all |
| Uninstall | `package_host.md` PKG-8e | Task 2222 (Done) | Built dark. It cascades away `package_field_value` and keeps no snapshot (`package_host.md` §5.3) | all |
| Record files | `ai_studio.md` (migration 523) | none | Built: `studio_record_files.content` is BYTEA, with no encryption, a 10 MB cap and PDF, PNG and JPEG only. Task 701 (MT-1g) moves the bytes to the object store (§2.8) | b |
| Photo re-encode | `ai_studio.md` D24a | Task 3343 | Built dark. A capture keeps 2048 px on its long side. D241.7 makes it the display copy beside the original (§2.8) | b |
| Products and prices | `crm_complete.md` (planned), CRX-3a | No task, a line of epic 2732 (was 2736) | Specified. The catalog owns price (D205.7) | a |
| Campaigns, forms, thank-you mail | `crm_conversational.md` CRM-M8, CRM-M10, CRM-M12 | Tasks 4470 (CRM-M8, was 1436) and 1438 (CRM-M10, with the thank-you mail of CRM-M12 merged in, was 1440) | Specified | c, e |
| Mail merge | `ai_studio.md` I3 | I3 | Specified | e |
| Customer bots | `whatsapp_bots.md` (WB-0) | Epic 2650, tasks 2651 to 2656, 2658, 2663, 2667, 2693, 2700 | Specified in the epic text | a, g |
| Coexistence on a member number | `whatsapp_message_manager.md` §12 | WA-C2, WA-C3 | Built for a member number (migration 232). Not for an org number. D205.3 holds the inbox ingest on hold (FO-G8). The "My WhatsApp" pane is `preview` (D241.18) | a |
| The personal-number bridge (whatsmeow) | `whatsapp_message_manager.md` §12, "One official way in" | none | Retired on 2026-10-08. FO-70d deleted it on 2026-12-23, with the WhatsApp Calls feature (§2.7 TR9) | g |
| Team channels | `whatsapp_assistant_channel.md` §19 | CH-TEAM-1 to CH-TEAM-6, tasks 2442 to 2447. CH-TEAM-4 is now task 4468 (was 2445), and CH-TEAM-6 is task 4469 (was 2447) | Specified | g |
| A run with no viewer | `ai_studio.md` B6 | B6a task 1413 | B6a reads built dark. Writes open | a, g |
| App setup items | `personalization.md` §18 (D196) | Task 1341 | Specified | all |
| The marketplace | `app_marketplace.md` (MKT-0) | Epic 2818, task 2820 | Specified (D207, MKT-0). Nothing is built | all |

### 4.2 Gaps that no spec covers yet

Each gap gets one FO row in §10. The slice that builds it writes the row into the owning spec, with an id of that spec (R2). §7 holds the source links of FO-G2, FO-G3 and FO-G5 to FO-G8. §2.8 holds the anchor of FO-G17.

| Gap | The need | The proposed design | Owning spec |
|---|---|---|---|
| **FO-G1 Restricted files** | Clinical photos and reports (UC §6.2, §11) | A file of a restricted field is encrypted with the per-org key of C9. The original stays at full resolution, and a preview copy serves the card. It is never embedded and never sent to a model. Each read writes an audit row with no content | `ai_studio.md`, beside C9 |
| **FO-G2 Addenda** | A signed note never changes (EHR Standards 2016) | A signed note locks (C17, J8). A later change is an addendum record that links to the note, with its own author, time and signature. The note and each addendum carry a SHA-256 hash | `ai_studio.md`, beside J8 |
| **FO-G3 Patient copy in 72 hours** | IMC Regulations 2002, 1.3.2 | A copy request makes a task for named staff, due 72 hours later. The export is a PDF (the Studio row D13a) and a FHIR bundle (I6). C9 leaves restricted fields out of each export, so this export is the one named exception: a named staff member approves it, and the audit records it | `ai_studio.md` |
| **FO-G4 Records survive a member purge** | A doctor or a staff member leaves | Studio records stay today (V, pinned). The fence adds `studio_record_files` and the booking store. The booking of record lives outside `calendar_entries` | `ai_studio.md`, the BK section |
| **FO-G5 A hold across a payment** | No double booking, no charge with no slot (UC §6.3, §12) | The hold expires with its payment link. A payment after the expiry confirms only when the slot is still free. Else the patient gets another slot, or staff get a refund card | The BK section |
| **FO-G6 Prices in many currencies** | Five currencies (UC §7) | A catalog product holds a price for each currency and region, with a valid-from date. The signed link carries the catalog price of the moment that it was made, and the payment takes that amount. A typed message never sets an amount (§2.3) | `crm_complete.md`, CRX-3a |
| **FO-G7 Refund rules as data** | The published policy (UC §8) | The org setting of D206.2 holds the windows and their outcomes. Before a change, the patient sees what the rule means for this booking. Each refund is a class C card (O10) | The BK section |
| **FO-G8 Coexistence on an org number, and the bot pause** | Staff keep the Business app on the same number (UC §10, §13) | Embedded Signup with coexistence for an org number (O6). An echo of a staff reply from the Business app pauses the bot for that contact. "Hand back" resumes it. The bot reads `smb_message_echoes` only to pause itself when staff reply, a function of the bot. It never builds an inbox from the echoes, because D205.3 holds the inbox ingest on hold | `whatsapp_bots.md` |
| **FO-G9 Form-style intake** | History answers are health data (UC §6.2, §11) | A WhatsApp Flow form or a signed-link form writes each answer straight into a restricted field through the door. No model reads an answer. An AI step only routes the conversation | `ai_studio.md`, beside O8 |
| **FO-G10 The typed-message parser** | A website button opens WhatsApp with a typed message (UC §2, §6.1) | A parser with no model reads the page intent and the source tag into fields. It keeps the "fee shown" line as a hint for staff only, and the hint never sets an amount (§2.3). A text that it cannot read goes to staff | `crm_conversational.md`, beside CRM-M10 |
| **FO-G11 Appointments on My Day** | The doctor's day (UC §6.7) | A card kind that lists today's bookings of the member, in the one feed registry, inside the Reach budget | `my_day_feed.md` |
| **FO-G12 Inbound lead score** | Lead generation (quote 3) | Points from fields and activity, with the reason of each point. No score for a person who is a member | `crm_complete.md` |
| **FO-G13 Team channel policy** | Quotes 6 and 7: an admin approves what each group sees, and the policy decides | §2.7 rules 1 to 4 and 7, with limits (a) to (e), for WhatsApp, Slack and Teams | `whatsapp_assistant_channel.md` §19 |
| **FO-G14 Team channel ingestion** | Quote 6: understand the group and act | §2.7 rule 5 (D241.11) | `whatsapp_assistant_channel.md` §19 |
| **FO-G15 Microsoft Teams** | Quote 7: plan Teams too | A Teams app and bot that an admin installs for the org with one consent, kept as a row of `integration_connections`. Events in when a member mentions the bot, posts out through `channel.post`, and the channel policy of FO-G13. **Identity, as CH-TEAM-6 does for Slack:** each Teams user maps to a member. The tenant id of each activity must equal the tenant of the connection, or the bot drops the activity. A guest or an external user gets no answer, and in a channel the guest pauses the posts (§2.7 rule 7). Fence: `tests/unit/test_teams_connector.py` (planned, FO-56) | `whatsapp_assistant_channel.md` §19, beside CH-TEAM-6 |
| **FO-G16 Media at full resolution** | Quote 8: better photo and video resolution | §2.8: the original in the object store, the D24a copy for display, GPS out with no loss, a video copy and a poster frame served by range requests | `artifact_management.md`, `ai_studio.md` D24a |
| **FO-G17 Storage packs** | Quotes 8 to 10: an org buys more storage | §2.8: packs on top of the tier allowance, through PLN-1 and the entitlement intersect, with a 413 and a "buy more storage" step at 100% | `seat_plans.md` PLN-51 |
| **FO-G18 A host allow list for `http.request`** | Q4 (D241.10) | An admin keeps a list of hosts for each org. `http.request` calls only a host on the list, still with no stored credential. An authenticated call goes through an API connection (D228) | `workflows_app.md` |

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
| Booking or calendar event trigger | Google Calendar and Cal.com triggers | Open. E12a is built dark, and it emits only `people.person.updated` (`gateway/core_events.py`, task 2379). No `calendar.*` event exists yet | E12 | a, d |
| CRM change trigger | A HubSpot trigger | Specified. `crm.*` events (CRM-M14). Task 1442 was deleted on 2026-11-10, and its automation half is CRX-7 | CRM-M14 | c, e, f |
| Wait until a time | The Wait node | Built. Up to 60 s inline, longer as a durable pause that survives a restart (`workflows_app.md` F3, §3.3a) | none | a, f |
| Wait for an event, with a timeout | Wait "on webhook call" with a limit | In part. A human step waits for a task (E4, built dark). A one-time trigger has `expires_at` (OTW-1, task 3012). No node waits for event X with key K until time T and then takes a timeout branch | FO-W1 (new) | a (the slot hold, the unpaid reminder), g |
| Branch on a condition | The IF node | Built. `BRANCHING_TYPES = {"condition"}` (`engine/graph.py:82`) | none | all |
| Switch | The Switch node | Specified. U2 (`workflows_app.md` §13.3) | Task 4404 | a, c |
| Loop over items | Loop Over Items | Approved and specified (§8.3c). E8b loops inside one node | Task 4404 | e |
| Merge | The Merge node | Specified. Fan-in (§8.3b). Fan-out is built | Task 4404 | a |
| Sub-workflow | Execute Workflow | Absent as a node. F13 lets an agent run a workflow | Task 4404 | a, d |
| Error path | The Error Trigger, an error output | Absent. A failed node skips the rest, and 5 failed unattended runs disable the workflow (the risk R2 of `workflows_app.md`, not the rule R2 of `work_plan.md` §1) | Task 4404 | all |
| Retries with backoff | Retry on fail for each node | Absent. The event dispatch retry waits on BO-20b slice 2 (`workflows_app.md` §8.4) | FO-W2 (new, `workflows_app.md` §16.3) | a |
| Timeout for each step | A timeout for each node | Built for each node type (`engine/handlers.py` `NODE_TIMEOUTS`, 60 s default) and 15 min for a run (`runner.py`). A setting for one node: built 2026-12-24 (FO-60) | FO-W3 | a |
| Idempotency and exactly-once webhooks | Manual dedupe | Built for the hook: a replayed delivery starts no run (`workflow_runs.delivery_key`, migration 420). O13: "A replay starts none". E8a keys each batch item | O13 | a |
| Durable runs across a restart | Queue mode with workers | In part. A run in flight fails at restart. A long wait and an approval survive (§3.3a) | Task 4405 (§8.4 Slice 4, blocked on BO-20b and the owner flip of `INGESTION_CONSUMER`) | a |
| A step that calls any connected MCP server or connector tool | MCP Client and 400 integration nodes | In part. The `tool` node calls the Integration Registry. Studio reads MCP servers (B1b-1 to B1b-3 built). No node calls an MCP tool. The publish gate holds each write (`write_without_approval`) | Task 4403 | c, e, f |
| A generic HTTP request | The HTTP Request node | Built. The tool `http.request` (`routes/workflows/tools.py`, the guard near line 101 and the registration near line 252) calls a public host only (`_assert_public_host`) and holds no stored credential. Any public host is allowed today. `workflows_app.md` §13.4 refuses a `call_api` node with stored headers. An API connection holds a reviewed list of operations (`api_connections.md`, D228, API-1 to API-3 built dark) | D241.10 (Q4): keep `http.request`, and restrict it to an allow list of hosts for each org (FO-G18, FO-62). Task 4403 adds the API connection operation as a node | c |
| A code step | The Code node | The module node: a pure transform, run in the gateway (§3.4). Member code waits on the sandbox (`agent_sandbox.md`, SBX-9, B5) | B5, SBX-9 | f |
| Credentials for each org | The credential store | Built. `integration_connections` (V). A node never holds a secret (D4) | none | all |
| Run log, replay and test mode | Executions, pinned data, retry | In part. Run history with the output of each node (F9) and a test run with a sample payload (F5) are built. The input of each node is U3 (open). No pinned sample data and no "run again from this input" | U3, FO-W4 (new) | all |
| Versions and rollback | Workflow history | Built. Immutable versions and rollback (F6) | none | all |
| A template gallery | Templates | Specified. E6 (§8.3a). Task 1178 is gone, and E6 is a line of epic 1140 | E6 | all |
| Human approval | Wait for approval | Built. The approval node (F11). The human step (E4) is built dark | none | a, f, g |
| Unattended runs as a named member | A credential owner | B6a reads built dark. B6 writes open. A task node is refused in an unattended run (`workflows_app.md` header). `WORKFLOW_UNATTENDED_ORGS` is owner-only | B6 | a, g |
| Rate limits and credit caps | Concurrency settings | In part. 8 runs at once, 2 for each workflow (`service.py`). Credit caps and the kill switch are J3 (J3a built dark) | J3 | all |

**The new parity rows.** FO-W1 to FO-W4 land as a new section of `workflows_app.md` (FO-25). That section also records the scope of tasks 4403, 4404 and 4405, because no spec names them today. Each row has its own build slice in §10, on Rung 5.

| Row | What | Tier | Build slice |
|---|---|---|---|
| FO-W1 | A wait node for one event that matches a key, with a deadline and a timeout branch. OTW-1 (task 3012) has no code on `main`, so FO-58 depends on task 3012, or it builds the match and the claim itself | HIGH | FO-58 |
| FO-W2 | A retry policy for each node: a count and a backoff, for a node that its catalog marks safe to repeat. Never for a write with no idempotency key | HIGH | FO-59 |
| FO-W3 | A timeout for one node, below the ceiling of its type | STANDARD | FO-60 |
| FO-W4 | Pinned sample data for each node, and "run again from the stored trigger input" in test mode | STANDARD | FO-61 |

---

## 6. The ladder (`orchestration_playbook.md` §6d, D211)

**Rung 0: none.** The read found no leak, no data loss and no broken live feature in this area. Each block is dark or specified. A slice that finds a leak puts it first.

**Each demo runs on production with sample data, in a Hathi Labs demo org** with its flags on. Making that org on production is an owner act (`calendar_events_reminders.md` §13.9), and its org id goes in the flag lists. The live org of the pilot clinic stays off every WS-FO flag until the gates of §7 clear. Real patient data waits on §7.

**The rule numbers** in the column "Why this order" are the rules of `orchestration_playbook.md` §6d.

| Rung | The demo: what the owner does | Why this order | Slices | Demo task |
|---|---|---|---|---|
| **Rung 1 The doctor's day** | Staff book a sample patient for the doctor in Metorite. The doctor sees the booking on the doctor's own Calendar and in My Day. A tap opens the patient card. "Who is coming today?" in chat gives booking cards | It starts from the Calendar, which is built dark. It is the thinnest path through the booking store, the Calendar, My Day, the CRM and the chat (rules 2 and 3) | FO-0 to FO-6 | 4456 |
| **Rung 2 The restricted patient record** | The doctor and one named staff member open a sample patient's history and photos. A third member cannot. **The third member finds nothing in search or in chat.** Each read shows in the audit. Mira shows `[restricted]` and the card shows the value | The owner's first ask (quote 1). C9 and C8b are the hard unknown, so they come early (rule 4). The hold-out of FO-63 keeps the clinic objects off each path that C8c to C8e do not bind yet | FO-7 to FO-12, FO-63 | 4457 |
| **Rung 3 Signed notes and the patient copy** | The doctor signs a note. A later change shows as an addendum. Staff answer a copy request in one step, and the PDF and the FHIR bundle download. A photo in the copy is the original at full resolution, with no GPS | Rung 2 was too large for one or two weeks, so the sign and the copy form their own rung (rule 7). The copy needs the original photo, so FO-67 rides here (rule 5) | FO-13 to FO-16, FO-67 | 4458 |
| **Rung 4 App Store, stage 1** | A fresh sample org opens the App Store, installs "Online consultations" and "Patient records" in one step, and a setup wizard asks for the settings. An uninstall keeps the data and offers an export | It turns Rungs 1 to 3 into store apps. It needs the marketplace spec (MKT-0). Search and the MCP door bind the row rules here, so the hold-out lifts path by path | FO-17 to FO-21, FO-64, FO-66 | 4459 |
| **Rung 5 Book and pay from a public link** | A test patient opens a link, sees slots in local time with IST beside it, holds one and pays in Razorpay test mode in one of the five currencies of §2.1a. The booking confirms once on the signed event. Reminders arrive. A change follows the refund rules of §2.1a | It adds the public door and money, in test mode only. The engine rows FO-W1 to FO-W4 ride here, because the hold needs a wait with a deadline, and the clinic needs a full test in a sandbox before it goes live | FO-22 to FO-32, FO-57 to FO-61, FO-65 | 4460 |
| **Rung 6 The WhatsApp front desk, on a test number** | A test patient books on WhatsApp: consent, intake form, photos, a short video, slot, payment link, templates, hand-over, the emergency reply. A staff reply in the Business app pauses the bot | It moves Rung 5 onto the channel that patients use. The numbers and purposes of the org ride here, because the front desk needs its first number | FO-33 to FO-41, FO-68, FO-72 | 4461 |
| **Rung 7 Internal team bots on WhatsApp** | An admin binds a bot-owned group of up to 8 people to a Metorite group and sets its policy. The bot answers a tagged request inside the policy, posts no restricted field, and parks each write for the asker. A test participant who maps to no member joins by a forwarded link, and the bot stops posting until the admin acts. On the trial transport, the bot answers a tag in an existing team group of Hathi Labs, inside the same policy. It reads back what it needs, parks a task on a card for the asker, and answers "What happened on WhatsApp today?" with a summary | It reuses the bot seam of Rung 6 at once. The trial is only a transport into the same seam | FO-42 to FO-46, FO-70, FO-71, FO-73 to FO-77. Builds now, for Hathi Labs, on the trial (owner, 2026-12-04) | 4462 |
| **Rung 8 Team bots on Slack and Teams** | An admin installs the Slack app and the Teams app for a test org, binds one channel of each to a Metorite group, and the bot answers a mention inside the same policy. A mention from a guest gets no answer | Quote 7. It reuses the policy of Rung 7 for a team larger than 8 | FO-54 to FO-56 | 4463 |
| **Rung 9 The growth pack** | A test org captures a lead from a form and from a WhatsApp click, books a sales meeting, sends a consented campaign with unsubscribe, and sees the inbound score and a follow-up draft | It needs the most new CRM rows, so it comes last. Lead capture is the first app that calls an outside host, so the host allow list rides here | FO-47 to FO-53, FO-62 | 4464 |

**The other ladders.** The ladders that own these items place them later:

- Booking: rung 5 of the Calendar ladder.
- The marketplace: rung 6 of the Package Host ladder.
- The outside-world apps: rung 9 of the Studio ladder.
- The clinic pack: rung 8 of the WhatsApp ladder.

WS-FO pulls the spec slices forward by the owner's answer to Q1 (D241.8, 2026-11-30). Each build slice stays a hand-off to its owning ladder (D204.10).

**Storage packs ride on the WS-PLN ladder.** FO-69 (PLN-51) needs the catalog of PLN-1, the pack prices of PLN-1b, the quota of PLN-15 and task 701. So it is a hand-off (D204.10) and not a WS-FO rung.

**Plan depth (rule 8).** §10 cuts Rungs 1 to 3 into build slices. Rungs 4 to 9 hold one slice for each existing row. The owning-spec slice of each rung plans the rest after the demo before it.

**Rung 1 needs flags and one task.** `CALENDAR_EVENTS` and `NEXT_PUBLIC_CALENDAR_EVENTS` for the demo org, and the Event kind (task 2616). A flip is the `enforcement-flip` act.

**Rungs 5 and 6 need two more flags.** An unattended run starts only for an org on `WORKFLOW_UNATTENDED_ORGS`, and only the owner flips it. The scan loop needs `WORKFLOW_SCHEDULER_ENABLED`. Each slice also names its own dark flag.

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

- The Razorpay TEST account, and test keys in the env of any deployment, for Rung 5 (`work_plan.md` §6 (b)). An agent builds against a fake provider with a real HMAC signer.
- A live Razorpay account of an org, with international cards on (STU-Q18, D202.8).
- A live WhatsApp number of an org. The owner also approves the first live send to a real person.
- Task 666, the Meta Tech Provider steps (below), for Rung 6.
- An OBA for the groups of Rung 7. The shared bot number needs the OBA of Hathi Labs (D241.12).
- The dedicated company SIM of the internal trial, its pairing, and the first flip of its flag on a box (D241.15).
- The `deploy-write` act (the unit of the trial service) and the `deploy` act (its start on a box), §2.7 TR10.
- The registration of the Slack app and of the Teams app, with their secrets, for Rung 8 (CH-TEAM-6).
- The first live charge of a storage pack (FO-69, PLN-51).
- The DPDP lawyer (D174).
- Each flag flip on production, and any flag for the live org of the pilot clinic.

**Meta: App Review is done, and task 666 is still the gate.** These are two separate things.

- **The fact.** Meta approved the App Review of the Metorite app on 2026-10-22, for three permissions. The business is verified. metorite-78 checked it in the browser on 2026-11-30. This spec did not check it again.
- **The gate.** App Review is not Tech Provider enrollment. Task 666 ("Finish Meta Tech Provider review, importing and /register") stays the owner gate of Rung 6. It is also the gate in the WS-WB row of `work_plan.md` §2. It stays until the owner closes it with evidence.

The steps that remain on task 666:

1. Finish the Meta Tech Provider enrollment.
2. Import the number, and call `/register` for it.
3. Change the Embedded Signup configuration to one that never expires, with the coexistence onboarding.
4. Run a connect test: onboard a test clinic number by Embedded Signup with coexistence.

After task 666, each message template gets its approval, one for each text.

---

## 8. Questions

### 8.1 Decided on 2026-11-30

The owner answered Q-group-1 and Q-group-2 with quote 7 (comment `7fba47a6-34a5-45e9-9c1e-1d636555bc44` on task 4414). At about 09:20 UTC, the owner answered the other questions in chat: "all recommended". metorite-78 relayed it in comment `e1ad21db-b705-411a-8782-a74c2565b56f` on task 4414. D241 records each answer.

| # | Question | The owner's answer | What the plan does |
|---|---|---|---|
| **Q-group-1** (D241.5) | Cap and OBA: small bot-owned groups plus 1:1 fan-out, or also plan Slack, Teams or Google Chat? | "plan Slack and Teams too" | Rung 8 plans Slack (CH-TEAM-6) and Microsoft Teams on the same bot seam and the same channel policy. Google Chat is a non-goal (§10b) |
| **Q-group-2** (D241.6) | The ceiling of a post: "every current participant may open it", or the admin's channel policy? | "admin policy decides" | The policy decides what the bot posts (§2.7 rule 3), inside limits (a) to (e). Two guards stay: a write runs with the asker's own rights (rule 3a), and a restricted field never posts (rule 4) |
| **Q1** (D241.8) | Where does WS-FO sit against the software factory (D237, epic 4305) and M2? | "all recommended" | Write the owning-spec slices now: FO-1 (BK-0), FO-7 (the K9 record section), FO-17 (MKT-0), FO-25 (the workflow parity section) and FO-33 (WB-0). Build Rungs 1 to 3 on one lane after the software factory demo, task 4312. **Amended 2026-12-04 (owner, D250):** FO Rung 7 builds now, for Hathi Labs, on the trial (§2.7) |
| **Q2** | MKT-Q1 to MKT-Q4 of task 2852 | Not open | D207 records the owner's approval of all seven points of task 2852 on 2026-11-11. Close task 2852 on the board |
| **Q3** (D241.9) | Is lead generation inbound only? | "all recommended" | Yes. The non-goal on outbound sequences for cold outreach stays (§10b). The owner confirmed at about 09:55 UTC: the enrichment of an inbound lead stays (CRX-10d), and a prospect search in Apollo for cold outreach is out (the brief of 2026-11-02 on epic 477, §11 item 20) |
| **Q4** (D241.10) | Keep `http.request`, restrict it to an allow list of hosts for each org, or retire it? | "all recommended" | Restrict. An admin sets a list of hosts for each org, and `http.request` calls only a host on it, with no stored credential. An authenticated call goes through an API connection (D228). FO-62 builds it (FO-G18) |
| **Q-group-3** (D241.11) | May the bot keep the messages of a bound group and act on them? CH-TEAM-4 item 5 keeps no group message, and it reads only on a tag | "all recommended" | Yes. The bot keeps them as channel events with the visibility of that channel, for a retention period that the admin sets. Each task or decision that it finds is a suggestion that a member accepts (C21). This amends CH-TEAM-4 item 5 (§2.7 rule 5, FO-46) |
| **Q-group-4** (D241.12) | Which number runs the team bot? | "all recommended" | Metorite's shared bot number, for now (Q-CHT-3 stands). D206.1 holds for the Groups API: a group bot there runs only on a number whose business holds an OBA. So the shared number needs the OBA of Hathi Labs, which owns it. An org's own API number, with the org's own OBA, can come later. The clinic keeps its customer number on coexistence, apart |
| **Q-group-5** (D241.13) | May the policy of a bound group show records to a participant who maps to no member? | "all recommended" | No. Such a join pauses the posts until an admin maps, approves or removes the participant, and a post holds no record while a guest is in the channel (§2.7 rule 7) |

**Decided later on 2026-11-30.** At about 09:35 UTC, the owner decided two more points in chat (D241.14, D241.15). §1 item 12 and §2.7 hold them. At about 09:40 UTC, the owner gave the direction of D241.16 (§2.9). At about 10:25 UTC, the owner answered QW-1 to QW-3 in chat: "all recommended" (comment `610fe17a-2f24-4acb-8402-7160014a1527` on task 4414, D241.17). WB-0 (FO-33) takes these defaults.

| # | Question | The owner's answer | What the plan does |
|---|---|---|---|
| **QW-1** (D241.17) | The default setup of the numbers of an org | "all recommended" | One number. The setup wizard suggests a marketing number when the org turns broadcasts on. Spam reports on broadcasts lower the quality of a number (§2.9) |
| **QW-2** (D241.17) | May a purpose see the history of another purpose with the same contact? | "all recommended" | A summary and the open items only. The full history needs a grant. A purpose binds to its team, and D12 binds who sees a row |
| **QW-3** (D241.17) | Consent per purpose, with STOP across all numbers of the org? | "all recommended" | Yes. Consent is per purpose (O16). STOP stops marketing on all the numbers of the org, and service messages go on |

### 8.2 Decided: QW-4

No question of WS-FO is open. metorite-78 asked QW-4 on 2026-11-30, and the owner answered in chat the same day.

| # | Question | The owner's answer | What the plan does |
|---|---|---|---|
| **QW-4** (D241.18) | What happens to the "My WhatsApp" pane, live since 2026-10-08 (WA-C6)? | "Yes to the WhatsApp as well, to take it out of the integration navigation" (task 4535) | The pane is `preview`: its routes, API and tests stay. The stop of the ingest of a person's connection waits on a count and a notice (task 4535). The transport for org numbers stays |

**Clinic decisions are settings, not owner questions.** UC §14 lists 15 open decisions of the clinic, such as screening, the video method, reminder times and languages. Each one is an install setting of §2.1 or §2.2. Metorite fixes one answer: each refund asks on a card, because money always asks (`building_blocks.md` §4.9).

**An input to BK-0, not a decision.** BK-0 decides where the booking of record lives, and this spec does not decide it. The input: the purge deletes the owner's entries (§3). So one option is a booking table that owns the record, with the calendar entry as its projection. That option needs BK-0 to amend the Time row of `building_blocks.md` §2 (FO-1).

---

## 9. Fences (R7)

Each rule names its test file now. "(V)" means the file exists on `main`. "(planned)" means the slice in brackets writes it. A rule with no file is advisory.

| Rung | The rule | The test that fails when it breaks |
|---|---|---|
| Rung 1 | A staff booking shows on the host's calendar and My Day only | `tests/unit/test_booking_store_r8.py` (planned, FO-2). `tests/unit/test_shell_feed.py` (V) gains the new kind (FO-3) |
| Rung 1 | A tap on a booking opens the card of its contact | `BookingEvent.test.tsx` (planned, FO-4, vitest in `workbench/control_plane`) |
| Rung 1 | The chat gives one card for each booking of today, and only the host's | `tests/unit/test_my_tasks_list_events_bookings.py` (planned, FO-6) |
| Rung 1 | The plan names resolve, and D241 is defined once | `tests/unit/test_doc_names_resolve.py`, `tests/unit/test_decision_ids.py` (V) |
| Rung 2 | No restricted value reaches a model | `tests/unit/test_restricted_fields_chat.py` (planned, FO-8) |
| Rung 2 | A member reads no record past a row rule | `tests/unit/test_studio_row_rules_r8.py` (V), with the C8b cases (FO-9) |
| Rung 2 | A restricted file is never stored in clear | `tests/unit/test_restricted_record_files_r8.py` (planned, FO-10) |
| Rung 2 | The purge keeps clinical records and their files | `tests/unit/test_admin_member_purge.py` (V), widened by FO-11 |
| Rung 2 | An outbound path of the record app calls the residency guard | `tests/unit/test_studio_residency.py` (V), widened by FO-12 |
| Rung 2 | A clinic object gives no hit in search, chat retrieval, the MCP door, a workflow step, a record trigger or a timer, until C8c, C8d and C8e bind that path | `tests/unit/test_clinic_objects_held_out_r8.py` (planned, FO-63) |
| Rung 3 | A locked record refuses an edit | `tests/unit/test_studio_version_lock_r8.py` (planned, FO-13) |
| Rung 3 | A sign-off binds the signer, the time and the hash of the note | `tests/unit/test_studio_signoff_r8.py` (planned, FO-14) |
| Rung 3 | A signed note never changes, and an addendum links to it | `tests/unit/test_studio_addenda_r8.py` (planned, FO-15) |
| Rung 3 | An export of restricted values happens only through the copy path, with an audit row | `tests/unit/test_patient_copy_export_r8.py` (planned, FO-16) |
| Rung 3 | The original stays at full resolution with no GPS, and the card shows the display copy | `tests/unit/test_media_originals.py` (planned, FO-67), beside `tests/unit/test_object_store.py` (V) |
| Rung 4 | A store app uses no capability outside its manifest | `tests/unit/test_app_capability_parity.py` (planned by D207.8) |
| Rung 4 | An uninstall keeps the data and makes its snapshot first | `tests/unit/test_studio_package_uninstall_r8.py` (V), widened by FO-20 |
| Rung 4 | Search and the MCP door bind the row rules | `tests/unit/test_studio_row_rules_r8.py` (V) with the C8c cases (FO-64). `tests/unit/test_mcp_edge_app_door_r8.py` (V) with the C8e case (FO-66) |
| Rung 5 | Two guests on one slot give one booking, and a slot shows the right local time across a daylight-saving change | `tests/unit/test_booking_slots_r8.py` (planned, FO-24) |
| Rung 5 | A replayed or unsigned payment event confirms nothing | `tests/unit/test_payment_events_r8.py` (planned, FO-27) |
| Rung 5 | The amount comes from the catalog product and the signed link only, and a message with an edited fee line changes no amount | `tests/unit/test_payment_amount_source.py` (planned, FO-26, on the O10 row). It needs no parser |
| Rung 5 | A hold expires with its link, and a late payment confirms only a free slot | `tests/unit/test_booking_hold_payment_r8.py` (planned, FO-28) |
| Rung 5 | Each row of the refund table gives its outcome, and each refund asks | `tests/unit/test_booking_refund_rules.py` (planned, FO-29) |
| Rung 5 | A price for each currency, and the link keeps the price of its moment | `tests/unit/test_catalog_prices_currency_r8.py` (planned, FO-30) |
| Rung 5 | The engine rows FO-W1 to FO-W4 | `tests/unit/test_workflows_wait_event_r8.py` (planned, FO-58), `tests/unit/test_workflows_node_retry.py` (planned, FO-59), `tests/unit/test_workflows_node_timeout.py` (planned, FO-60), `tests/unit/test_workflows_pinned_data.py` (FO-61b) |
| Rung 5 | A workflow step reads no record past a row rule | `tests/unit/test_studio_row_rules_r8.py` (V) with the C8d cases (FO-65) |
| Rung 6 | The emergency word gets the fixed reply, and a clinical question gets a staff draft | `tests/unit/test_auto_reply_policy.py` (planned with O18) |
| Rung 6 | A suppressed contact gets no send | `tests/unit/test_crm_suppression.py` (planned with CRM-M11) |
| Rung 6 | A staff echo pauses the bot for that contact, and no echo writes an inbox row | `tests/unit/test_bot_pause_on_echo.py` (planned, FO-37) |
| Rung 6 | No model reads an intake answer | `tests/unit/test_form_intake_restricted.py` (planned, FO-38) |
| Rung 6 | A video gets a copy that a browser plays and a poster, served by range | `tests/unit/test_media_video_copy.py` (planned, FO-68) |
| Rung 6 | One contact across numbers, STOP across numbers, and the route of a shared number, on the O6 claim (§2.9, the tests that `whatsapp_bots.md` §13 files under FO-72) | `tests/unit/test_wa_number_routes_r8.py` (planned, FO-72) |
| Rung 7 | The rules and limits of §2.7 | The files in the last column of the §2.7 table |
| Rung 7 | The trial serves one configured org id only. It never names `/opt/acb/app/.env`, imports nothing of `routes/whatsapp/transport` and writes no `wa_*` table. Its secret check fails closed, and the flag off stops all sends | `tests/unit/test_wa_trial_isolation.py` (built, FO-70a). `tests/unit/test_wa_trial_ingest_r8.py` (planned, FO-71a) holds the org id and the flag |
| Rung 7 | The trial answers only a tag, inside the policy, under the rate cap, with plain text and images only. A trial group has its own transport kind, so `channel.post` never sends it through Meta | `tests/unit/test_wa_trial_transport.py` (planned, FO-71) |
| Rung 7 | The read-back, the summary, the confirm card and the unmatched list (D250, D251). Advisory until each slice lands | The files in the FO-74 to FO-77 rows of the §2.7 table |
| Rung 8 | A Slack mention from a mapped member gets an answer inside the policy, and any other mention gets none | `tests/unit/test_slack_connector.py` (planned with CH-TEAM-6) |
| Rung 8 | A Teams activity of another tenant is dropped, and a guest gets no answer | `tests/unit/test_teams_connector.py` (planned, FO-56) |
| Rung 9 | A campaign send honours the suppression list, and a form makes one lead | `tests/unit/test_crm_campaigns.py`, `tests/unit/test_crm_public_form.py` (planned) |
| Rung 9 | The parser keeps the fee line as a hint, and an edited fee line changes no amount | `tests/unit/test_typed_message_parser.py` (planned, FO-49) |
| Rung 9 | Each point of a score has a reason, and a member gets no score | `tests/unit/test_inbound_lead_score.py` (planned, FO-52) |
| Rung 9 | `http.request` calls only a host on the org's list | `tests/unit/test_workflows_http_allow_list_r8.py` (built, FO-62a) |
| WS-PLN | A full org gets a 413 with the buy step, and a pack raises the limit of that org only | `tests/unit/test_storage_packs_r8.py` (planned, FO-69), beside `tests/unit/test_storage_quota_r8.py` (planned, PLN-15) |
| All | One booking engine, one inbox, one calendar | Advisory. The reviewer of each slice checks it against §1 |
| All | No app adds a byte store (§2.8) | Advisory. The reviewer of each slice checks it |

---

## 10. The slices

**Tier.** HIGH covers health data, money, identity, RLS and migrations (`next-ticket.md` step 1b). **Gate.** AGENT-SAFE means an agent builds and merges it. OWNER-GATE names the act that waits on the owner. A flag flip on a box is the `enforcement-flip` act, except `WORKFLOW_UNATTENDED_ORGS`, which only the owner flips.

**Task.** A number alone is a task of epic 4425. "Hand-off (D204.10)" marks a task of another ladder, which that ladder owns. "Was n" names an old id that the board audit removed (task 3030, lookup in task 3378). metorite-78 made tasks 4472 to 4486 on 2026-11-30. "No task" names a half that another row owns.

**Tags.** The board tags each FO task `FO Rung n`. The tag `Rung n` belongs to the AI Studio ladder.

| Id | Rung | Tier | What | Owning spec | Depends on | Gate | Done when | Task |
|---|---|---|---|---|---|---|---|---|
| FO-0 | 1 | LOW | This spec, D241, the §2 row, the INDEX line and the Clinic row of `building_blocks.md` §4.2 | `front_office_apps.md` | none | AGENT-SAFE | The doc fences pass | 4414 |
| FO-1 | 1 | STANDARD | BK-0: the booking section. It decides the booking of record against its calendar projection, a booking by staff for a host, the hold, the refund rules setting, and O11 as a block over the BK API. The brief below binds it | `calendar_events_reminders.md` | FO-0 | AGENT-SAFE | The section is merged and in `INDEX.md`. It names the store of record. If it picks a booking table, it amends the Time row of `building_blocks.md` §2 | 2676 (hand-off, D204.10) |
| FO-2 | 1 | HIGH | The booking store and the staff booking form: an appointment type, a booking for a host and a contact, and its event on the host's calendar (a migration) | `calendar_events_reminders.md` (a BK row) | FO-1, task 2616 | AGENT-SAFE. `CALENDAR_EVENTS` for the demo org is `enforcement-flip` | Staff book a sample contact for a host. The event shows on the host's calendar only. A second org reads no row (R8) | 4426 |
| FO-3 | 1 | STANDARD | My Day: today's appointments, in the one feed registry (FO-G11) | `my_day_feed.md` | FO-2 | AGENT-SAFE | The host's My Day lists today's bookings in time order. Another member sees none | 4427 |
| FO-4 | 1 | STANDARD | A tap on a booking opens the patient card. FO-4 writes its row into `one_record_card.md` | `one_record_card.md` | FO-2, FO-5 | AGENT-SAFE | A tap on a booking event opens the one record card of its contact, with four captures | 4428 |
| FO-5 | 1 | STANDARD | Contacts read "Patients" in the clinic (PRN-1 to PRN-3) | `crm_platform.md` §3.4 | none | AGENT-SAFE | The done-when of PRN-1 to PRN-3 | 4358, 4359, 4360 (hand-off, D204.10) |
| FO-6 | 1 | STANDARD | "Who is coming today?" gives booking cards in chat | `calendar_events_reminders.md` (CE-15) | FO-2 | AGENT-SAFE | The question gives one card for each booking of today, and no booking of another host | 4429 |
| FO-7 | 2 | LOW | The K9 record section: the intake, note, photo set and outcome objects, linked to the contact, and the K9 row amended by D241 | `ai_studio.md` K9 | FO-0 | AGENT-SAFE | The section is merged, and K9 reads one gate in the index and in its row (§11 item 3). It holds a "Shell manifest" section for each app that it adds (R9, D89, `navigation_shell.md` §5) | 4465 (was 2412) |
| FO-8 | 2 | HIGH | C9: field sensitivity, encryption, the read audit and `[restricted]` in each tool result | `ai_studio.md` C9 | none | AGENT-SAFE | Each chat path over a restricted field holds `[restricted]`. Each read writes an audit row with no content | 1417 (hand-off, D204.10) |
| FO-9 | 2 | HIGH | C8b: the role map at install, for the doctor and named staff | `ai_studio.md` C8b | J2 (task 1200) | AGENT-SAFE | The done-when of the C8b row: a member in no mapped subject reads nothing | 1416 (hand-off, D204.10) |
| FO-10 | 2 | HIGH | Restricted record files (FO-G1) | `ai_studio.md`, beside C9 | FO-8 | AGENT-SAFE | A restricted file is never stored in clear. Each read writes an audit row. No file reaches a model | 4431 |
| FO-11 | 2 | HIGH | The purge keeps clinical records, their files and the booking store (FO-G4) | `ai_studio.md`, `package_host.md` | FO-2, FO-10 | AGENT-SAFE | A purge of a member leaves the clinical records, their files and the bookings | 4432 |
| FO-12 | 2 | HIGH | J10: the residency guard on each outbound path of the record app | `ai_studio.md` J10 | FO-8 | AGENT-SAFE | Each outbound path of the record app calls the guard, and a refused region gets nothing | 2408 (hand-off, D204.10) |
| FO-63 | 2 | HIGH | The hold-out: a clinic object gives no hit in `/shell/search`, `search_company` and chat retrieval, the MCP door, a workflow step, a record trigger or a timer (`due_timer_records` in `gateway/studio/objects_store.py`). `ai_studio.md` §19.11.8 holds each path. FO-64, FO-65 and FO-66 each lift it for one path | `ai_studio.md`, beside C8c | FO-7 | AGENT-SAFE | A third member finds nothing in search or in chat. An MCP agent and a workflow step read no clinic object. A record trigger and a timer fire on no clinic object | 4477 |
| FO-13 | 3 | HIGH | C17: the version lock | `ai_studio.md` C17 | C4a-1 | AGENT-SAFE | A locked record refuses an edit, and the refusal names the lock | 4466 (was 2347) |
| FO-14 | 3 | HIGH | The sign-off of a note. The board audit dropped J8 under D206.4 (e-sign starts as an accept link), so the sign-off stays OPEN | `ai_studio.md` J8 | FO-13 | AGENT-SAFE | A sign-off binds the signer, the time and the hash of the note | 4467 (was 2406) |
| FO-15 | 3 | HIGH | Addenda of a signed note, with a SHA-256 hash (FO-G2) | `ai_studio.md`, beside J8 | FO-14 | AGENT-SAFE | A signed note never changes. An addendum links to it, with its own author, time, signature and hash | 4433 |
| FO-16 | 3 | HIGH | The patient copy in 72 hours: a request task, a PDF and a FHIR bundle, through the one audited export path (FO-G3) | `ai_studio.md` | FO-8, the Studio row D13a (the record layout of `render_pdf`, built dark), I6 | AGENT-SAFE | A request makes a task due in 72 hours. A named staff member approves the export. The PDF and the bundle download, and the audit holds the export | 4434 |
| FO-67 | 3 | HIGH | Media originals (FO-G16, D241.7): the original in the object store, the D24a copy for display, GPS out with no loss. A restricted original stays encrypted (FO-10) | `artifact_management.md`, `ai_studio.md` D24a | Task 701 (MT-1g, Backlog on 2026-11-30), FO-10. If task 701 has not landed when Rung 3 starts, FO-67 waits, and the Rung 3 demo leaves out its last sentence | AGENT-SAFE. `OBJECT_STORE_ENABLED` on a box is `enforcement-flip` | An upload keeps the original bytes at full resolution, with no GPS tag. The card shows the display copy. The patient copy holds the original | 4481 |
| FO-17 | 4 | LOW | MKT-0: `app_marketplace.md`, with D207 as its base | `app_marketplace.md` | FO-0 | AGENT-SAFE | The spec is merged and in `INDEX.md`. It holds a "Shell manifest" section for the store (R9, D89, `navigation_shell.md` §5) | 2820 (hand-off, D204.10) |
| FO-18 | 4 | HIGH | The store listing and the one-step install of a first-party app, with the setup wizard of its setup items (D196) | `app_marketplace.md`, `package_host.md` | FO-17, PKG-8b, task 1341 | AGENT-SAFE | A fresh org installs a listed app in one step, and the wizard asks for each setup item | 4435 |
| FO-19 | 4 | STANDARD | J6b: the install consent screen | `ai_studio.md` J6 | PKG-8 | AGENT-SAFE | The screen lists each capability of the manifest before the install, with four captures | 1426 (hand-off, D204.10) |
| FO-20 | 4 | HIGH | An uninstall keeps the data and offers an export: the snapshot of MKT-7 before `remove_install` | `package_host.md` PKG-8e, `app_marketplace.md` | FO-18 | AGENT-SAFE | An uninstall makes the snapshot first, keeps the Studio records and offers an export | 4437 (base: 2222, Done) |
| FO-21 | 4 | STANDARD | "Online consultations" and "Patient records" as listed first-party apps | `ai_studio.md` K9 | FO-7 to FO-16, FO-18 | AGENT-SAFE | Both apps show in the store of a demo org and install in one step. Each app has a "Shell manifest" section and joins the one shell through it (R9, D89, `navigation_shell.md` §5) | 4438 |
| FO-64 | 4 | HIGH | C8c: search binds the row rules. It lifts the hold-out of FO-63 for search and chat retrieval. C8c may be partly built: `studio/search.py` reads through `query_records` with a `Viewer`. So FO-64 reads its scope again first | `ai_studio.md` C8c | C5, FO-9, FO-63 | AGENT-SAFE | The done-when of the C8c row. A member finds only the records that the member can open | 4478 |
| FO-66 | 4 | HIGH | C8e: the MCP door binds the row rules. It lifts the hold-out for the MCP door | `ai_studio.md` C8e | FO-9, MCP-P2, FO-63 | AGENT-SAFE. If MCP-P2 has not landed, FO-66 waits, and the hold-out stays | The done-when of the C8e row | 4480 |
| FO-22 | 5 | HIGH | O1: the public door | `ai_studio.md` O1 | none | AGENT-SAFE | The done-when of the O1 row | 1506 (hand-off, D204.10) |
| FO-23 | 5 | HIGH | O4: signed links to see, change or cancel a booking | `ai_studio.md` O4 | FO-22 | AGENT-SAFE | A signed link opens its one booking. An edited link opens nothing | 1509 (hand-off, D204.10) |
| FO-24 | 5 | HIGH | The slot engine and the public booking page: local time with IST beside it, correct across daylight saving | `calendar_events_reminders.md` (a BK row) | FO-2, FO-22 | AGENT-SAFE | A guest sees only free slots, in local time with IST beside it, right across a daylight-saving change. Two guests on one slot give one booking | 4439 |
| FO-25 | 5 | LOW | The workflow parity section of `workflows_app.md`: FO-W1 to FO-W4 and the scope of tasks 4403 to 4405 | `workflows_app.md` | FO-0 | AGENT-SAFE | The section is merged, and it refreshes `workflows_app.md` §1.4 (§11 item 13) | 4440 |
| FO-26 | 5 | HIGH | O10: payments in Razorpay test mode | `ai_studio.md` O10 | none | AGENT-SAFE build, against a fake provider with a real HMAC signer. OWNER-GATE: the Razorpay TEST account and its test keys in the env of any deployment (`work_plan.md` §6 (b)), and a live account | A test payment in each of the five currencies takes its amount from the catalog product and the signed link. A message with an edited fee line changes no amount (`test_payment_amount_source.py`, on the O10 row) | 1515 (hand-off, D204.10) |
| FO-27 | 5 | HIGH | O13: confirm on the signed provider event, exactly once | `ai_studio.md` O13 | `WORKFLOW_UNATTENDED_ORGS` (H-328 part (c) is built) | AGENT-SAFE build. OWNER-GATE: the flip of `WORKFLOW_UNATTENDED_ORGS` | A signed event confirms once. A replay and an unsigned event confirm nothing | 4441 |
| FO-28 | 5 | HIGH | A hold across a payment, and a payment after the hold (FO-G5), on the wait node of FO-W1 | `calendar_events_reminders.md` (a BK row), `workflows_app.md` | FO-24, FO-26, FO-58 | AGENT-SAFE | A hold expires with its link. A late payment confirms only a slot that is still free. Else staff get a refund card | 4442 |
| FO-29 | 5 | HIGH | Refund rules as data, and the refund card (FO-G7) | `calendar_events_reminders.md` (a BK row) | FO-26 | AGENT-SAFE | Each row of the refund table of §2.1a gives its outcome. Each refund is a card, and nothing refunds with no yes | 4443 |
| FO-30 | 5 | HIGH | Prices for each currency and region on a catalog product (FO-G6) | `crm_complete.md` CRX-3a | none | AGENT-SAFE | A product holds a price for each of the five currencies, with a valid-from date. A link keeps the price of the moment that it was made | 4444 (CRX-3a is a line of epic 2732, was 2736) |
| FO-31 | 5 | HIGH | O9: reminders and confirmations to the contact, in test only | `ai_studio.md` O9 | FO-57 | AGENT-SAFE in test. OWNER-GATE: the first live send to a real person | The two reminders of §2.1a reach a test contact. A suppressed contact gets none | 1514 (hand-off, D204.10) |
| FO-32 | 5 | HIGH | Durable queued runs, so no booking is lost at a restart | `workflows_app.md` §8.4 | BO-20b, the owner flip of `INGESTION_CONSUMER` | AGENT-SAFE build. OWNER-GATE: the flip of `INGESTION_CONSUMER` | A run in flight survives a restart, and no booking is lost | 4405 (hand-off, D204.10) |
| FO-57 | 5 | HIGH | B6: the writes of a run with no viewer, as the `run_as` member of the install, cut down to its `uses` | `ai_studio.md` B6 | B6a (built dark) | AGENT-SAFE build. OWNER-GATE: the flip of `WORKFLOW_UNATTENDED_ORGS` | A run with no viewer writes as its `run_as` member, inside its `uses`, and nothing more | 1413 (hand-off, D204.10) |
| FO-58 | 5 | HIGH | FO-W1: a wait for one event that matches a key, with a deadline and a timeout branch | `workflows_app.md` (FO-25) | FO-25, task 3012 (OTW-1, no code on `main`), or its own match and claim | AGENT-SAFE | The event takes the main branch once. At the deadline the run takes the timeout branch, and a late event does nothing | 4472 |
| FO-59 | 5 | HIGH | FO-W2: a retry policy for each node | `workflows_app.md` (FO-25) | FO-25 | AGENT-SAFE | A read-only tool retries with backoff, up to its count. Publish refuses a `retry` on a write | 4473 |
| FO-60 | 5 | STANDARD | FO-W3: a timeout for one node | `workflows_app.md` (FO-25) | FO-25 | AGENT-SAFE | A node stops at its own timeout. A save with a setting above the ceiling of its type fails | 4474 |
| FO-61 | 5 | HIGH | FO-W4: pinned sample data, and a run again from the stored trigger input, in test mode. Three slices: FO-61a (4475, HIGH), FO-61b (6791) and FO-61c (6792). The clinic tests the whole flow in a sandbox before it goes live | `workflows_app.md` (FO-25) | FO-25 | AGENT-SAFE | A builder pins sample data on a node and runs again from the stored input. A test run sends nothing outside | 4475 |
| FO-65 | 5 | HIGH | C8d: workflows bind the row rules. It lifts the hold-out of FO-63 for workflows | `ai_studio.md` C8d | FO-57, FO-9, FO-63 | AGENT-SAFE | The done-when of the C8d row | 4479 |
| FO-33 | 6 | LOW | WB-0: `whatsapp_bots.md`, with coexistence on an org number and the bot pause | `whatsapp_bots.md` | FO-0 | AGENT-SAFE | The spec is merged and in `INDEX.md`. It holds FO-G8 with its echo rule | 2651 (hand-off, D204.10) |
| FO-34 | 6 | HIGH | WB-1 to WB-5: the driver, the bot registry, the number setup, the customer bot runtime and the hand-over | `whatsapp_bots.md` | FO-33 | AGENT-SAFE build. OWNER-GATE: task 666 and a live number | The done-when of WB-1 to WB-5, on a test number. `whatsapp_bots.md` §14.2 gives their order with FO-35 | 2652, 2653, 2654, 2655, 2656 (hand-off, D204.10) |
| FO-36 | 6 | HIGH | CRM-M11 and O16: consent and its purposes, before the intake. O16 is the one consent store | `crm_conversational.md`, `ai_studio.md` | none. On the board, task 1439 blocks task 1511 (FO-35) | AGENT-SAFE. A lawyer reads the wording (D175.4) | A test contact gives consent, with its time, before the intake. The send path refuses a send with no consent for its purpose | 1439 (hand-off, D204.10), with task 2420 merged into it |
| FO-35 | 6 | HIGH | O6, O7 and O8: the org number, channel events and conversation steps | `ai_studio.md` | FO-36, FO-57, `WORKFLOW_UNATTENDED_ORGS` | AGENT-SAFE build. OWNER-GATE: a live number | The done-when of the O6, O7 and O8 rows | 1511 (hand-off, D204.10). O7: task 4560 (WB-46). O8: task 4561 (WB-47) |
| FO-37 | 6 | HIGH | Coexistence on an org number, and the bot pause on a staff echo (FO-G8) | `whatsapp_bots.md` | FO-34 | AGENT-SAFE build. OWNER-GATE: task 666 and a live coexistence number | An echo of a staff reply pauses the bot for that contact, and "Hand back" resumes it. No echo writes an inbox row | 4446 |
| FO-38 | 6 | HIGH | Form-style intake: no model reads a restricted answer (FO-G9) | `ai_studio.md`, beside O8 | FO-8, FO-35 | AGENT-SAFE | Each intake answer lands in a restricted field, and no model reads it | 4447 |
| FO-39 | 6 | HIGH | O18: automatic replies, the fixed emergency reply and no clinical answer | `ai_studio.md` O18 | FO-35 | AGENT-SAFE | The emergency word gets the fixed reply. A clinical question gets a staff draft, never an answer | 2422 (hand-off, D204.10) |
| FO-40 | 6 | STANDARD | Workflow logic nodes: switch, loop, merge, sub-workflow and the error path | `workflows_app.md` | FO-25 | AGENT-SAFE | The done-when of task 4404 | 4404 (hand-off, D204.10) |
| FO-41 | 6 | HIGH | A workflow step that calls a connected MCP or connector tool, with the write gate. HIGH, because it writes through connectors | `workflows_app.md` | FO-25 | AGENT-SAFE | The done-when of task 4403. A write waits for the publish gate | 4403 (hand-off, D204.10) |
| FO-68 | 6 | HIGH | Video (FO-G16): a copy that a browser plays and a poster frame, served by range requests. The shared job queue (BR-1a) runs the encode | `artifact_management.md` | FO-67, BR-1a | AGENT-SAFE | A video upload gets a playable copy and a poster. The player seeks by range requests. A restricted video stays encrypted | 4482 |
| FO-72 | 6 | HIGH | Numbers, purposes and routes (D241.16, §2.9), as an extension of O6 and WB-3: any count of org numbers on the O6 claim, the purposes of each number, the router on that claim, and the consent per purpose in O16. It adds no second number store and no second router | `whatsapp_bots.md` (WB-0), `ai_studio.md` O6 | FO-33, FO-34 (WB-3), FO-35 (O6), D241.17 | AGENT-SAFE build. OWNER-GATE: task 666 and each live number | T1 to T4, T10, T12 and T13 of §2.9 pass on test numbers. `whatsapp_bots.md` §13 names the slice of each other test. A purpose and a route are rows on the O6 claim | 4486 |
| FO-42 | 7 | HIGH | CH-TEAM-1: the team channel record and its check | `whatsapp_assistant_channel.md` §19 | none | AGENT-SAFE | The done-when of CH-TEAM-1, as amended by D241.6 (done-whens 1, 4 and 9). Done-when 2 stays unchanged | 2442 (hand-off, D204.10) |
| FO-43 | 7 | HIGH | The channel policy with limits (a) to (e) of §2.7. It writes the change into §19 and brings §19.2 fact 6 up to date (FO-G13) | `whatsapp_assistant_channel.md` §19 | FO-42 | AGENT-SAFE | Each rule of §2.7 has its test file, and each one passes | 4448 |
| FO-44 | 7 | HIGH | CH-TEAM-2: the post step | `whatsapp_assistant_channel.md` §19 | FO-42 | AGENT-SAFE build. OWNER-GATE: the first live send of each adapter | The done-when of CH-TEAM-2, as amended by D241.6 (done-when 2) | 2443 (hand-off, D204.10) |
| FO-45 | 7 | HIGH | CH-TEAM-4: the forward path and the bot-owned group | `whatsapp_assistant_channel.md` §19 | FO-42, the OBA | AGENT-SAFE build. OWNER-GATE: the OBA and a live group | The done-when of CH-TEAM-4, as amended by D241.6 (done-when 4 and the notice of item 6) and D241.11 (items 4 and 5, done-whens 5, 7 and 8). Done-when 1 moves to WB-45 (`whatsapp_bots.md` §14). Done-when 9 is new | 4468 (was 2445) |
| FO-46 | 7 | HIGH | Channel ingestion as O7 channel events that the bound `group:<slug>` reads (FO-G14, D241.11). It reuses the O7 store and the check of CH-TEAM-4 item 4 (`whatsapp_bot_messages`, migration 238), and it adds no table. It amends CH-TEAM-4 items 4 and 5 | `whatsapp_assistant_channel.md` §19 | WB-46 (O7), FO-45 | AGENT-SAFE | Group messages become channel events that only the bound group reads. A job deletes them after the admin's period. A task from them waits as a suggestion | 4449 |
| FO-70a | 7 | HIGH | The listen-only service (D241.15): a new `apps/services/wa_group_trial/` on whatsmeow. It reads the groups of its number, gives their messages to the gateway and sends NOTHING (§2.7 TR1 to TR6). The gateway keeps only a linked group. **Built on 2026-12-11, not merged.** Its README holds the wire contract for FO-71a and the points that only a real SIM can prove. The contract has two bodies: a batch of messages, and a gap (a hole). The gateway signs its answer. `deploy/hostinger/wa_group_trial.sh` holds the owner's commands, and it starts nothing by itself | This section | none | AGENT-SAFE build. OWNER-GATE: the SIM, the pairing, the flip and the first start (TR10) | The four assertions of TR3 pass: no `/opt/acb/app/.env`, no import of `routes/whatsapp/transport`, no write to a `wa_*` table, and a secret check that fails closed. The source holds no call that sends a message, a read receipt or a presence, or that joins a group. Only group messages leave the process. A failed delivery is not acknowledged. The session store does not open without its key. `go test` runs in pr-check | 4484 |
| FO-70d | 7 | HIGH | Delete the retired bridge and the WhatsApp Calls feature (TR9, Q-FO-CALLS): the Go service, its unit, its provider and its routes. Those are six push routes and the two member routes `/whatsapp/bridge/connect` and `/whatsapp/bridge/status`. The call routes, the Calls page and the three call tools of the chat go too. Migrations 112, 117 and 128 stay (R6). **Built on 2026-12-23, not merged** | This section | none | AGENT-SAFE build. The deploy turns the unit off | No route under `/whatsapp/bridge` or `/whatsapp/calls` exists, and an old call gets 401 or 404. An old whatsmeow row lists, reads and never sends. The deploy block sets the guard line, stops the unit, and never touches the data folder | 6492 |
| FO-71a | 7 | HIGH | **Widened by D272 to every org: `team_chats.md` §7.12.** The door: one signed, loopback-only route, `POST /internal/team-chats/ingest`, gives the messages to `ingest_messages` (`team_chats.md` §5). With it: the link of a group (TR7), an edit, a delete, and the record of a hole (`team_channel_gaps`) | `team_chats.md` §5 | TC-2a, FO-70a | AGENT-SAFE build. OWNER-GATE: the first group with real people | With the setting empty the route answers 404, and a bad signature answers 401. A group that is not linked, removed or of another org stores nothing. A repeat adds nothing. An edit and a delete apply. A LID is never stored as a phone. No notice, no link. A lost connection leaves a hole on the record. The route signs each 2xx and each 404 (`X-Metorite-Answer`, the service README). A gap body of the contract records a hole, and a message with the same id later closes it | 4485 |
| FO-71b | 7 | HIGH | The tag and the answer: The trial as a transport into the channel seam, with its own transport kind: the policy of FO-43, the audit, the approvals, the pinned notice and the limits of §2.7 TR4, TR7 and TR8 | `whatsapp_assistant_channel.md` §19 | FO-71a, FO-43c | AGENT-SAFE build. OWNER-GATE: the first group with real people | A tag in an existing team group gets an answer inside the policy. A message with no tag gets none. The rate cap holds, and no button or list goes out. A post to a trial group never reaches the Meta adapter. The done-whens of its six parts are in `whatsapp_assistant_channel.md` §19.3 (CH-TEAM-4, FO-71b) | 6168 |
| FO-73 | 7 | LOW | The spike of the trial client (§2.7) | `whatsapp_assistant_channel.md` §19 | none | AGENT-SAFE, on a test number and a test group | The task holds each of the five answers with masked evidence, and a note on what FO-71, FO-74 and FO-77 must change | 5106 |
| FO-74 | 7 | HIGH | The read-back (D250) | `whatsapp_assistant_channel.md` §19 | FO-46, FO-71, FO-73 | AGENT-SAFE | A tag with 30 messages since the last answer gets all 30. A reply to a message 3 days old gets that message. Paging stops at 500 messages or 7 days. The tool reads no other group and no other org. Built dark on the branch `fo-74`, not merged (§2.7 row FO-74) | 5107 |
| FO-75 | 7 | HIGH | The company summary in the asker's own run (D251). **Built as TC-9b** (task 6321). FO-75 adds the words that load the tool | `whatsapp_assistant_channel.md` §19 | FO-43, FO-46 | AGENT-SAFE | A member who can read two of three groups gets two summaries, and the third is not named. Each line links to its messages. A second org reads zero events. No writer of memory, Knowledge or a profile reads them | 5108 |
| FO-76 | 7 | HIGH | The confirm card for a request from a group | `whatsapp_assistant_channel.md` §19 | FO-71 | AGENT-SAFE | FO-43c-2 owns the card. FO-76 adds the push and the group link. Nothing writes before the confirm. The link shows another member nothing. The confirm of FO-43c-2 makes the task as the asker | 5109 |
| FO-77 | 7 | HIGH | The unmatched list of each group | `whatsapp_assistant_channel.md` §19 | FO-43, FO-71, FO-73 | AGENT-SAFE | A group with one unmatched person shows that person, and the bot posts nothing there. After the match, the bot answers the next tag. A guest approval lets it answer with no record. An admin of another org sees no participant | 5110 |
| FO-54 | 8 | HIGH | CH-TEAM-6: the Slack app, installed for an org by OAuth, mentions in, posts out, and the channel policy | `whatsapp_assistant_channel.md` §19 | FO-43, FO-44 | AGENT-SAFE build. OWNER-GATE: the Slack app and its secrets | The done-when of CH-TEAM-6, as amended by D241.6 (done-when 3). A Slack Connect user in a channel pauses the posts | 4469 (was 2447) |
| FO-55 | 8 | HIGH | The Teams app: the bot registration, and an install for an org with one admin consent, kept in `integration_connections` (FO-G15) | `whatsapp_assistant_channel.md` §19 | FO-43 | AGENT-SAFE build. OWNER-GATE: the Teams app registration and its secrets | An admin installs the app for a test tenant. `integration_connections` holds one row with the tenant id | 4450 |
| FO-56 | 8 | HIGH | Teams: mentions in, posts out through `channel.post`, the channel policy, and the identity rules of FO-G15 | `whatsapp_assistant_channel.md` §19 | FO-55, FO-44 | AGENT-SAFE | A mapped member gets an answer inside the policy. An activity of another tenant is dropped. A guest gets no answer, and pauses the posts | 4451 |
| FO-47 | 9 | HIGH | CRM-M8: campaigns | `crm_conversational.md` | none | AGENT-SAFE build. OWNER-GATE: the first live send to a real person | The done-when of CRM-M8 | 4470 (was 1436) |
| FO-48 | 9 | HIGH | CRM-M10: forms with a source tag for each link | `crm_conversational.md` | FO-22, FO-47 | AGENT-SAFE | A form from a link makes or finds one contact, with its source tag | 1438 (hand-off, D204.10) |
| FO-49 | 9 | STANDARD | The typed-message parser (FO-G10) | `crm_conversational.md` | FO-35 | AGENT-SAFE | The parser reads the page intent and the source tag. An edited fee line changes no amount | 4452 |
| FO-50 | 9 | HIGH | CRM-M12: the thank-you mail | `crm_conversational.md` | FO-48, FO-36 | AGENT-SAFE build. OWNER-GATE: the first live send to a real person | The done-when of CRM-M12 | 1438 (hand-off, D204.10). The thank-you mail is an acceptance line of CRX-6, merged into 1438 |
| FO-51 | 9 | STANDARD | Meeting booking for sales, on the same engine, with the invite from the host's calendar (CE-11) | `calendar_events_reminders.md` (a BK row) | FO-24 | AGENT-SAFE. The CE-11 write flag on a box is `enforcement-flip` | A lead books a sales meeting from a link. The invite goes from the host's own calendar | 4453 |
| FO-52 | 9 | STANDARD | The inbound lead score (FO-G12) | `crm_complete.md` | none | AGENT-SAFE | Each inbound lead gets a score with the reason of each point. A member gets no score | 4454 |
| FO-53 | 9 | STANDARD | Follow-up drafts that a member approves, for inbound leads | `crm_complete.md` | FO-52, FO-31 | AGENT-SAFE | A draft waits for a member's yes, and nothing sends on its own | 4455 |
| FO-62 | 9 | HIGH | The host allow list of `http.request` (FO-G18, D241.10). FO-62a, the server part, is built 2026-12-25, dark. FO-62b (task 6819), the settings screen, is open | `workflows_app.md` | FO-25 | AGENT-SAFE. The flag that turns the list on for an org is `enforcement-flip` | A call to a host off the org's list fails with a reason. A host on the list works, with no stored credential. Only an admin edits the list | 4476 |
| FO-69 | WS-PLN | HIGH | Storage packs (FO-G17, D241.7), as `seat_plans.md` PLN-51 | `seat_plans.md` | PLN-1, PLN-1b, PLN-15, task 701 | AGENT-SAFE build with a test charge. OWNER-GATE: the first live charge | A full org gets a 413 with the "buy more storage" step. A test sale of a pack raises the limit of that org only, and nothing is deleted | 4483 (PLN-51). Hand-off (D204.10) to WS-PLN |

**Ids and rungs.** FO-54 to FO-72 joined late. Their ids are not in rung order.

**The brief of FO-1 (BK-0).** Three facts on `main` bind the choice of the booking of record. BK-0 decides it, and this spec does not.

1. `building_blocks.md` §2, the Time row, says: "A booking event is a calendar entry".
2. `calendar_events_reminders.md` §3 (near lines 271 and 272) says that no lens other than the Calendar reads `calendar_entries` by SQL.
3. `routes/admin/members.py` (near line 986) says that only the owner changes an entry, and the purge deletes the owner's entries.

So a separate booking table needs BK-0 to amend the Time row of `building_blocks.md` §2 in the same pull request.

**The demo tasks.** §6 names the demo task of each rung (tasks 4456 to 4464), each a child of epic 4425.

**Later, outside the rungs.**

- B17, the scribe (no task, a line of epic 1137, was 2341).
- C10b, retention (task 3093), after its four owner decisions.
- C25, the legal hold (no task, a line of epic 1138, was 2356).
- E6, the template gallery (no task, a line of epic 1140, was 1178).
- O14, insights, such as the monthly view of UC §10.
- O20, the team inbox (task 2424 merged into task 2442).
- Segments, A/B tests, and open and click tracking.

### 10a. Verification commands, Rungs 1 to 3

Run the R8 database first: `bash scripts/dev_db.sh`, then `eval "$(bash scripts/dev_db.sh --export)"`. Each slice also runs `timeout 900 uv run python scripts/affected_tests.py --run`.

| Id | Commands |
|---|---|
| FO-0, FO-1, FO-7 | `timeout 300 uv run pytest tests/unit/test_doc_names_resolve.py tests/unit/test_decision_ids.py tests/unit/test_board_index.py tests/unit/test_index_completeness.py -q` and `node .claude/hooks/ste-lint.mjs <the changed .md files>` |
| FO-2 | `timeout 600 uv run pytest tests/unit/test_booking_store_r8.py tests/unit/test_calendar_entries_r8.py -q` |
| FO-3 | `timeout 600 uv run pytest tests/unit/test_shell_feed.py -q` |
| FO-4 | `cd workbench/control_plane && npx tsc --noEmit && npx vitest run BookingEvent` |
| FO-5 | With the R8 database up: `timeout 600 uv run pytest tests/unit/test_crm_labels_r8.py -q`. Then `cd workbench/control_plane && npx vitest related <the changed files> --run` for the vitests of PRN-2 and PRN-3. PRN-1 names its own test file at build time |
| FO-6 | `timeout 600 uv run pytest tests/unit/test_my_tasks_list_events_bookings.py -q` |
| FO-8 | `timeout 600 uv run pytest tests/unit/test_restricted_fields_chat.py -q` |
| FO-9 | `timeout 600 uv run pytest tests/unit/test_studio_row_rules_r8.py tests/unit/test_studio_package_install_r8.py -q` |
| FO-10 | `timeout 600 uv run pytest tests/unit/test_restricted_record_files_r8.py tests/unit/test_studio_record_files_r8.py -q` |
| FO-11 | `timeout 600 uv run pytest tests/unit/test_admin_member_purge.py tests/unit/test_booking_store_r8.py -q` |
| FO-12 | `timeout 600 uv run pytest tests/unit/test_studio_residency.py -q` |
| FO-63 | `timeout 600 uv run pytest tests/unit/test_clinic_objects_held_out_r8.py tests/unit/test_shell_search.py tests/unit/test_mcp_edge_app_door_r8.py tests/unit/test_workflows_timer_r8.py tests/unit/test_studio_record_trigger_filter.py -q` |
| FO-13 | `timeout 600 uv run pytest tests/unit/test_studio_version_lock_r8.py -q` |
| FO-14 | `timeout 600 uv run pytest tests/unit/test_studio_signoff_r8.py -q` |
| FO-15 | `timeout 600 uv run pytest tests/unit/test_studio_addenda_r8.py -q` |
| FO-16 | `timeout 600 uv run pytest tests/unit/test_patient_copy_export_r8.py tests/unit/test_studio_fhir.py -q` |
| FO-67 | `timeout 600 uv run pytest tests/unit/test_media_originals.py tests/unit/test_object_store.py tests/unit/test_studio_capture_image.py -q` |

### 10b. Non-goals

- **Outbound cold outreach.** Lead generation is inbound only (D241.9, `crm_conversational.md` "Non-goals").
- **Raw HTTP to any host.** `http.request` stays, and only for the hosts on the org's allow list (D241.10, FO-62).
- **Google Chat** (D241.5).
- **Rooms and resources.** A booking has a host, and no room (D205.2).
- **AI diagnosis.** No AI step gives a patient a diagnosis, a dose or a clinical answer (O18, FO-G9). The scribe (B17) drafts for the doctor only, and it is later.
- **An unofficial WhatsApp client for customers** (D122.2, D206.1). There is one bounded internal trial for the team of Hathi Labs (D241.15, §2.7).
- **"My WhatsApp" for the WhatsApp of a person** (D241.14). The inbox of a person stays on hold (D205.3).

### 10c. Migrations (R6, R1)

Each slice below adds a migration. It takes its number at build time and re-checks it at merge (R1). Each step is expand first: a new table or a nullable column with a default, so the code of the release before still runs. A contract step comes in a later release. Each new table is tenant-scoped with FORCE ROW LEVEL SECURITY (R5).

A hand-off slice with a migration (FO-8, FO-9 and the other hand-offs) follows the R6 note of its owning row. FO-13 and FO-16 are tasks of epic 4425 (4466 and 4434), so their notes are below.

| Slice | Expand | Contract, in a later release |
|---|---|---|
| FO-2 | The booking tables, with a nullable link to `calendar_entries` | None planned |
| FO-10 | Nullable key-id and nonce columns for a restricted file, beside the clear column | A backfill encrypts the old rows, then a CHECK forbids clear bytes for a restricted field |
| FO-13 | Nullable lock columns on the Studio record, default null, so an old record reads as unlocked | A CHECK, after every writer sets the lock |
| FO-14 | The sign-off rows (the signer, the time and the hash of the note), as a new table or a Studio object kind (D238.3 decides) | None planned |
| FO-16 | None, if the request is a task and the export uses the audit table of C9. A new column is nullable | None planned |
| FO-20 | The snapshot store of MKT-7 (`app_marketplace.md` decides), new or a nullable column | None planned |
| FO-11 | None, if it changes only the purge list. A foreign key change is a new column, never an edit in place | None planned |
| FO-15 | The addendum store, or a Studio object kind with no table (D238.3 decides) | None planned |
| FO-24, FO-28, FO-29 | The slot, hold and refund-setting rows, all nullable or new | None planned |
| FO-30 | A price table for each currency and region, beside the one price of today | The single price is read from the new table, then it goes |
| FO-43 | The channel policy table | None planned |
| FO-46 | None. It reuses the O7 store and the check of CH-TEAM-4 item 4. A column that it needs is nullable | None planned |
| FO-52 | A nullable score and its reasons on the lead, or a new score table. A lead with no score reads as unscored | None planned |
| FO-55 | A new `integration_connections` kind. A provider CHECK widens, and no name changes | None planned |
| FO-58 | The wait registrations of FO-W1 | None planned |
| FO-61 | A nullable `run_mode` column of `workflow_runs`. A pin lives in the draft graph, so it needs no column (`workflows_app.md` §16.5) | None planned |
| FO-72 | The purposes and route rules on the O6 claim. WB-0 decides their shape. No second number store | None planned |
| FO-70 | None in the shared database. The trial keeps its encrypted session store in its own service. This is the R5 exception of TR6: the store holds one company device, and no tenant row | None planned |
| FO-71 | FO-71b adds the table `team_channel_tags`. The answers get a table of their own, `team_channel_answers`, because a tag goes with its message. The transport kind comes from the open row of `team_chat_wa_links`, so no kind CHECK widens (`whatsapp_assistant_channel.md` §19.3) | None planned |
| FO-62 | The allow list table for each org. An org off the flag keeps the behaviour of today. For an org on the flag, an empty list refuses each host (`workflows_app.md` §16.6) | The flag goes when it is on for every org |
| FO-67, FO-68 | Nullable references from an artifact to its original, its display copy, its video copy and its poster | None planned |
| FO-69 | The pack rows of the PLN-1b catalog (task 6768) | None planned |

---

## 11. Spec defects found

This PR fixes item 1 with D241 and the board text of item 9. It keeps the ids of item 7, marked not verified, and it maps the ids of item 10. It deletes no id. The others stay as findings for the board.

| # | Defect | Evidence | The fix it needs |
|---|---|---|---|
| 1 | The Clinic row said "Not an EMR", against the clinic record of K9 (D202.8). No decision gave a reason | `building_blocks.md` §4.2. D205 does not say it | Fixed here by D241 |
| 2 | `ai_studio.md` §15 and §19.9 cite C8, C10 and C23. Only the split rows have files: C8a to C8e, C10a to C10c and C23a to C23d | `ai_studio.md` §14 Group C, `ai_studio_rows/` | Cite the split ids |
| 3 | K9 reads OWNER-GATE in the index line and AGENT-SAFE in its row | `ai_studio.md` §14, `ai_studio_rows/K9.md` | Make them agree. The row names the owner gate of the first live payment link |
| 4 | O11 defines resources and its own slot engine, but D205.2 keeps rooms out and lets O11 build no second booking API | `ai_studio_rows/O11.md`, D205.2 | BK-0 (FO-1) makes O11 a block over the BK API, with hosts and no rooms |
| 5 | O21 gives a Metorite sender subdomain for notices, against "Metorite's own mail sender stays off" | `ai_studio_rows/O21.md`, D202.7 point C, D205.2 | An owner decision on which one binds booking notices |
| 6 | `ai_studio.md` §20.1 says the hook fails for a tenant and that no Google sync exists. H-328 part (c) is built, and CE-10a is built dark | `workflows_app.md` header, `gateway/calendar_sync/` | Refresh §20.1 |
| 7 | The §2 row of WS-BK and `building_blocks.md` cite tasks 2677 to 2690, 2754, 2669, 2684, 2683 and 2682. Only task 2676 exists under epic 2675 | Board search on 2026-11-30 | BK-0 confirms or makes the slice tasks. This PR keeps the ids in the §2 row and the Clinic row, and marks them "not verified" |
| 8 | The E4 index line reads "open", and its row says built dark on 2026-11-13 | `ai_studio.md` §14 Group E, `ai_studio_rows/E4.md` | Correct the index line |
| 9 | Task 2852 reads Backlog, but D207 records the owner's approval of all its points. The §2 rows of WS-MKT and WS-OPS named the task as open decisions | `work_plan.md` §3 D207 | This PR corrects the two rows. Close the task |
| 10 | Tasks 1178 (E6), 2412 (K9), 2347 (C17), 2406 (J8), 2420 (O16), 2445 (CH-TEAM-4), 2447 (CH-TEAM-6), 1436 (CRM-M8) and 1440 (CRM-M12) give no hit in a board search | The board audit removed them (task 3030, lookup in task 3378) | §4.1 and §10 give each replacement or merge, with the old id as "was n" |
| 11 | G17 is the save history of a draft app, not the history of a record | `ai_studio_rows/G17.md` | Cite C4a-1, C4a-2 and C4b for record history |
| 12 | D24a keeps 2048 px on the long side of a capture, and a clinical photo needs its full resolution | `ai_studio_rows/D24a.md`, UC §6.2 | D241.7: FO-G16 keeps the original, and D24a makes the display copy (FO-67) |
| 13 | `workflows_app.md` §1.4 still says that Metorite is an internal tool with no marketplace | `workflows_app.md` §1.4, D15, D207 | Refresh §1.4 in FO-25 |
| 14 | Tasks 4403, 4404 and 4405 have no spec that names them | `workflows_app.md` | FO-25 |
| 15 | `workflows_app.md` §13.4 refuses a `call_api` node, but `http.request` is built and calls any public host | `routes/workflows/tools.py` near lines 101 and 252 | D241.10: FO-62 restricts it to an allow list for each org |
| 16 | `whatsapp_assistant_channel.md` §19.2 fact 6 gives only "per-message pricing" for a group | Meta's group pricing page, read on 2026-11-30 | FO-43 brings fact 6 up to date (§2.7) |
| 17 | Task 2442 and story 8 of epic 2650 keep the participant test for a post | The board, 2026-11-30 | D241.6 amends both, with limits (a) to (e) of §2.7. FO-43 brings the task text up to date |
| 18 | Rule 7 of epic 2732 reads "It is not an EMR" | The board, 2026-11-30 | D241.1 amends it. The CRM keeps the contact, and K9 keeps the record |
| 19 | D24a keeps 2048 px only, and D24d (task 3347) caps a video at 100 MiB | `ai_studio_rows/D24a.md`, `ai_studio_rows/D24d.md` | D241.7 amends both. The original stays at full resolution, and the re-encode is the display copy. The largest file follows the plan: 100 MB, 1 GB or 5 GB (`seat_plans.md` §3.1, PLN-14) |
| 20 | The brief of 2026-11-02 on epic 477 asked for Apollo search, and CRX-10d restored enrichment | The board, 2026-11-30 | Under Q3 (D241.9), the enrichment of an INBOUND lead stays. A prospect SEARCH in Apollo for cold outreach is out. The owner confirmed this reading on 2026-11-30 at about 09:55 UTC |
| 21 | A retired whatsmeow bridge was in the tree. Its unit read the env file of the Meta token, and its ingest wrote the `wa_*` tables | Migrations 112, 117 and 128, `whatsapp_message_manager.md` §12 | **Closed on 2026-12-23.** FO-70d deleted it (§2.7 TR9) |
| 22 | The "My WhatsApp" pane was live from 2026-10-08 (WA-C6) to D241.18, and D241.14 says that no "My WhatsApp" connects the WhatsApp of a person | `workbench/control_plane/src/lib/nav.ts` near lines 305 to 316, `launch_surface.md` §2 | D241.18 (§8.2) decides it, and task 4535 changes the nav entry |

---

## Changelog

- 2026-11-30: written (task 4414, D241). Facts read on `origin/main` at `76d209444f`.
- 2026-11-30: the owner answered Q-group-1 and Q-group-2 (quote 7, D241.5, D241.6). Rung 8 adds Slack and Teams, and the growth pack moves to Rung 9. `whatsapp_assistant_channel.md` §19 gets a banner that points here.
- 2026-11-30: fixes after the spec audit (verdict GO-NARROWED), on `origin/main` at `a14a2b5be2` after the merge of main. The team-bot policy gets limits (a) to (e). Teams gets its identity rules. The amount comes only from the catalog. Every §10 row gets a gate and a done-when. The rungs read "Rung n". The owner answered Q1, Q3, Q4 and Q-group-3 to Q-group-5 ("all recommended", D241.8 to D241.13). D241.7 adds media at full resolution and storage packs. Epic task 4425 and its tasks fill §6 and §10. D241.14 makes WhatsApp the channel of the org, and D241.15 adds the internal trial (FO-70, FO-71). D241.16 adds §2.9, the numbers and purposes of an org, as input to WB-0 (FO-72), with QW-1 to QW-3 open.
- 2026-11-30: fixes after the delta audit, on `origin/main` at `a14a2b5be2`. The trial names the retired whatsmeow bridge, and it binds to one org id. It has its own transport kind, and its deploy acts stay OWNER-GATE (TR1 to TR10). QW-4 asks about the live "My WhatsApp" pane. The owner decided QW-1 to QW-3 (D241.17).
- 2026-11-30: the delta audit, continued. The CH-TEAM done-whens carry D241.6 and D241.11. FO-72 extends O6 and WB-3. FO-36 comes before FO-35. Tasks 4472 to 4486 fill §10. The storage prices stay as the owner accepted them (metorite-78 restored the 100 GB year at ₹2,490 and the 10 TB month at ₹24,999).
- 2026-12-23: FO-70d built (task 6492). The owner closed Q-FO-CALLS on task 4854. The retired bridge and the WhatsApp Calls feature go (§2.7 TR9).
