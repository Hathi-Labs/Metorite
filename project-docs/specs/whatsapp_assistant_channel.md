# WhatsApp assistant channel — a member chats with Metorite from their own WhatsApp

**A removal unlinks the phone, and a purge deletes it (2027-01-01, tasks 7246 and 7415).** §5.3 holds the rules. It has no flag.

**CH-TEAM-1a is built (2026-12-04, task 2442).** Migration 647 adds the team channel record and its participants. `gateway/team_channels/` maps each participant to a member. **FO-43b is built (2026-12-07, task 5512)**, and **CH-TEAM-1b is built (2026-12-10, task 5124)**, both dark behind `TEAM_CHANNELS_ORGS`. **FO-43c is built at the seam (2026-12-10, task 5513)**: rules 3b and 7, dark. The other CH-TEAM slices are not built.

**CH-TEAM-2a is built (2026-12-10, task 6007).** **CH-TEAM-2b is merged (PR 4475, `e1cf81028d`, task 6008)**: the workflow step `channel_post`, with migration 784, dark. **CH-TEAM-2c is merged (PR 4597, `ed283605b9`, task 6009)**: the climb to Act and report, with migration 785, dark and with no UI. **CH-TEAM-2d-1 is merged (PR 4658, `ae0b7c814d`, task 6314)**: the chat tool that moves the level, dark, with no migration. **CH-TEAM-2d-2 is merged (PR 4713, `10744128cd`, task 6327)**: Mira's offer of the next level, with migration 791, dark. **CH-TEAM-2e is merged (PR 4729, `6484a118e3`, task 6332)**: the report at Act and report runs after the node, dark.

**CH-TEAM-2f is merged (PR 4730, `7e936c3f31`, task 6333)**: a `reported_at` mark and a sweep, with migration 792, dark. **CH-TEAM-3 is audited (2026-12-22, task 2444)**: HIGH, split into 3a, 3b and 3c. The owner answered the two questions of 3b (answer 5bdbbf8a, 2026-12-22, `report_group`).

**CH-TEAM-3a is built on branch `ch-team-3a` (2026-12-22, task 6434)**: the body of a team digest, `team_channels/digest.py`, and the setting `team_digest_line_off`. It has no migration and no caller yet, so it is dark. CH-TEAM-3b wires it into `channel.post`.

**CH-TEAM-3b is built on branch `ch-team-3b` (2026-12-22, task 6435)**: the `channel_post` config takes `"digest": "standup"`, and the step computes the standup at each run, with the working-day gate. It has no migration and no new flag. It is dark behind the three lists of `channel_post.org_allowed`.

**CH-TEAM-3c-1 is built on branch `ch-team-3c1` (2026-12-23, task 6436)**: the switch "Leave my line out of team standups" on My Profile, and the same key from the chat. It has no migration and no new flag. It is dark behind the three lists of `channel_post.org_allowed`. Task 6495 parks **CH-TEAM-3c-2**, the template.

**The plain answer of FILES-5 is built (2026-12-24, PR 4974, task 6748)**: a linked member who sends a photo, a file or a voice note gets one plain answer (§5.4). It has no migration and no flag. D275 point 4 (2026-12-27) lifts D115 for the read of it: tasks 6803 and 6804.

**FO-71b part 1 is built (2026-12-24, task 6168)**: a tag of Mira in a linked WhatsApp group comes in as data, with migration 834. It is dark behind `TEAM_CHATS_REPLY_ORGS`, and nothing answers a tag yet. Parts 2 to 6 are specified in §19.3.

**FO-71b part 2 is built (2026-12-24, task 5110, FO-77)**: the people of a linked WhatsApp group, the match of an admin and the guest of one group, with migration 840. It has no screen, and it is dark behind the same flag.

**FO-71b part 3 is built (2026-12-24, task 6751)**: the one answer to a tag, from the send check to the link service, with migration 841. Nothing calls it before Part 4, and it is dark behind the same flag.

**FO-71b part 4 is built (2026-12-24, tasks 6752 and 6769)**: the run of a tag, and the rule for a verified phone that moved, with migration 878. It is dark behind the same flag. **The flag stays off until the owner turns it on for the first group.**

**FO-71b part 5 is built (2026-12-24, task 6753)**: the page where an admin turns the answers on and picks what Mira may share, with migration 909. It is dark behind the same flag.

**The FO-76 half of FO-71b part 6 is built (2026-12-24, task 5109)**: a request for a task waits on a card of the asker. It has no migration, and it is dark behind the same flag.

**§20 specifies FILES-5 (2026-12-25, task 6748)**: a member sends Mira a photo, a document or a voice note. FILES-5a is task 6803 and FILES-5b (WAC-5) is task 6804.

**FILES-5a is merged (2026-12-29, PR 5284, `f71d016024`, task 6803)**: Mira reads a photo or a document that a linked member sends (§20.2), with migration 875. It is dark behind `WHATSAPP_BOT_FILES_ORGS`, and only the owner flips it. Fences: `test_wac_files.py` and `test_wac_files_r8.py`.

**FILES-5b (WAC-5) is built on branch `mt-4e3f8ac0-wa-files-5b` (2026-12-29, task 6804)**: a voice note to Mira becomes text, and the answer starts with "Heard:" (§20.3). It has no migration and no new flag. It is dark behind `WHATSAPP_BOT_FILES_ORGS`. Fences: `test_wac_voice.py` and `test_wac_voice_r8.py`.

**§19 specifies CH-TEAM (2026-11-09, epic task 2431).** Mira in team channels: the audience check, a post step, the daily standup, a WhatsApp group, Mira's email address and Slack later. D115 still binds its WhatsApp parts.

**Status:** H-391 built on the branch `email-whatsapp-confirm`, not merged
(2026-10-24, owner directive). The email writes of the chat work from
WhatsApp: archive, label, move, reply, send a draft, schedule, forward and
new mail. Each one parks, and the member approves it with a reply code. It is
dark behind `WHATSAPP_ASSISTANT_WRITES`, which the owner turns on per org
(§18).

WAC-P2, WAC-P3 and WAC-P4 built (2026-10-19, owner directive).
A WhatsApp run now reads the member's memory and gets the org's MCP servers,
as a web run does. After an email assistant answer, an egress call asks for
the member's Confirm button, and it is not refused. WAC-P5, a file that is
not a PDF, is open (§17.3). The as-built record is §17.5.

WAC-P1 built (2026-10-19, owner directive): channel parity. A
WhatsApp run now gets each context block and each CRM line of a web run. A
DEWiN billing question had gone to document search, not to the CRM (§17).

WAC-10h built (2026-10-19, owner directive): charts and the AI's
words use lakh and crore by default. An org or a member may choose million and
billion (§13.10).

WAC-13 built (2026-10-15). When Metorite's AI path does not answer,
the bot says that Metorite is updating and holds the message. It answers the
message when Metorite is back (§16).

WAC-4b built (2026-10-15): the bot also blocks time on the
member's calendar, with `create_personal_task` and `set_my_overlay`, and a
reply sends each answer once (§14.9). `WHATSAPP_ASSISTANT_WRITES` is on for
the beta orgs (read on the box, 2026-10-15). WAC-4 built (2026-10-11): a
confirmed `create_task` from
WhatsApp behind `WHATSAPP_ASSISTANT_WRITES`, default OFF (§14, §14.8). The
switch-on for an org is the owner's (WAC-9).

WAC-10f built (2026-10-11): one
chart language for WhatsApp (§13.8). WAC-10e live (2026-10-11): quoted replies and reactions
(§13.7). WAC-10c built (2026-10-10): cards, views and quick commands
(§13), on top of WAC-10a, the run profile and its native UI (§12). WAC-3 (2026-10-10) is live on Meta's test number for
two beta orgs, after WAC-1 and WAC-2 on 2026-10-09. With the WAC-4 switch
off, the bot is read-only (§14.1). The board row is **WS-47**.

WAC-1 to WAC-5 are AGENT-SAFE, and they run on Meta's free test number. WAC-0
(the number) is the owner's, and it gates production only. HANDOFF **H-251**
carries it.

**WAC-1 as built (2026-10-09).** The table is `whatsapp_member_links`. The
routes are in `gateway/routes/whatsapp_channel/`, and the section is
`WhatsAppLinkSection` on My Profile. The flags have one reader,
`whatsapp_channel/flags.py`. Fences: `tests/unit/test_wac_link_code.py`,
`tests/unit/test_wac_link_table.py` (R8) and
`workbench/control_plane/src/app/people/lib/whatsappLink.test.ts`.

**WAC-2 as built (2026-10-09).** `receive_webhook` sends the group of
`WHATSAPP_ASSISTANT_PHONE_NUMBER_ID` to `whatsapp_channel/inbound.py`, and
the group never reaches the WS-20 path. The bot replies with
`WHATSAPP_ASSISTANT_ACCESS_TOKEN`, after the 200. `flags.py` reads both. A
redelivery record keeps the reply of each link message by `wamid`, so a
repeat gets the same reply and counts no second failure. It is in the process
and single-process.

**The WAC-3 record replaces it for a linked sender only.** A link message from an
unlinked phone has no org, so a tenant table cannot hold it. The in-process
record stays for that case.

The migration `whatsapp_member_link_lookups` adds the two SECURITY DEFINER reads
of §5.3: `whatsapp_member_links_for_phone` and
`whatsapp_member_link_for_code`. The code function also returns an active
row of the SAME phone, for the redelivery rule. A new code for a phone that
the member already linked in that org revokes the old row, so the unique
index holds. Fences: `tests/unit/test_wac_bot_inbound.py` and
`tests/unit/test_wac_bot_link_r8.py` (R8).

**WAC-3 as built (2026-10-10).** The run is `whatsapp_channel/bot_run.py`.
The migration `whatsapp_bot_messages` adds the table and `chat_session.channel`. Before
the 200, `inbound.py` binds the org of the phone's current link. It writes the
member's turn into the WhatsApp thread, and then a `received` row by `wamid`.
The turn has an id made from the `wamid`, so the sweep reads the text back from
the thread.

After the 200, the background task starts the run as a task of its own, so a
slow run never holds the response.

The run checks the switch, the link, the member, `feature:chat` and
`resolve_identity`, in that order. Then it calls the executor's `run_agent` in
the process. `acb_skills.ask_tools.refuse_cards` makes every card tool deny at
once. `chat_fold.persist_channel_reply` writes the reply row. Fences:
`tests/unit/test_wac_bot_run.py` and `tests/unit/test_wac_bot_run_r8.py` (R8).

*(Review round 1, 2026-10-10.)* One thread runs one message at a time, oldest
first, so a second text runs right after the first. A failure after the claim
gives the row back to the sweep, and the last try sends the general text once.
A thread that gets a participant on the web is a shared room. The bot leaves
it, and the next text opens a new thread. A redelivery writes nothing, and a
bot write keeps the agent that the member chose.

*(Review round 2, 2026-10-10.)* Each message gets one reply at most, and at
least one unless the channel fails. A row becomes `sending` in the database
just before its first part goes out, and nothing runs a `sending` row again. A
crash can lose the tail of a long reply, and it never sends a part twice. A
thread is a room only when its visibility is not `private` or it has a
participant who is not its member. The member's own `owner` row is no room.

*(Review round 3, 2026-10-10.)* The bot sends a stored reply again only when
the first part SURELY did not reach the member. That is a 4xx from Meta, or a
connection that never opened. A read timeout, a 5xx or a 200 with no message
id may have delivered the text. Then the row closes as `replied`, and nothing
goes again. The last word of a used-up message is its stored reply when the thread
holds one, and else the general text.

**The trade-off is at-most-once.** A restart, or an unclear error, during the
first send can lose the reply and still record the message as `replied`. A
reply that goes out twice is the worse failure, so the bot accepts the loss.

One more case falls on that side *(verifier F1, 2026-10-10)*. On the last try,
the stored reply's own send mark can commit and then raise. The row then
closes as `send_unconfirmed` with nothing sent. It needs a database fault after
the commit, and it never sends twice.

**Amended 2026-10-09 (owner, in chat: "can you see what we can start working on
and building").** Four changes, recorded in §11:

1. **No App Review gates the bot.** The bot number belongs to Hathi Labs, which
   owns the Metorite Meta app. Standard access covers a business's own assets.
   App Review (submitted 2026-10-08) matters only for the WS-20 inbox, where a
   customer connects their own number. Most of §6.2 is done already.
2. **The run uses the main Chat assistant**, not the Projects assistant (§5.5).
3. **One phone can link to every org its person belongs to**, with an org
   switcher. This replaces the one-org rule of D-WAC-2 (§5.2, §5.3).
4. **Native WhatsApp UI** (lists, link buttons, Flows) becomes two new slices,
   WAC-10 and WAC-11 (§5.11, §7).

**Verified against code on 2026-10-06** at `origin/main` `fb97075fe`. **§4.1, §5.4,
§5.9 and the WAC-2 row checked again on 2026-10-09** at `c9ea6c22b` (WAC-2 audit).
**Created:** 2026-10-06, by owner directive in chat. **Owner:** vjvarada.

**Single owner.** This spec owns WhatsApp as a way to TALK to Metorite.
Since 2026-11-09, §19 also owns team channels (CH-TEAM): a WhatsApp group, Mira's email address and, later, Slack.
`whatsapp_message_manager.md` (WS-20) owns the WhatsApp INBOX app: a member's
own business number, triage and drafts. The two share the transport code and
nothing else. `whatsapp_calls_note_taker.md` owns calls.

**Supersedes nothing.** It realises ADR-007 (`system_architecture.md`) and the
WhatsApp half of CH-4 (`competitive_hardening_2026-07.md`).

---

## 0. The answer in one paragraph

A member of a customer org chats with Metorite from **their own personal
WhatsApp**, the way an Instinct user texts Instinct. **Metorite owns one bot
number for all orgs.** The customer creates no number and configures nothing. A
member links their phone **once**, with one tap in Metorite and one message
sent. After that, every message from that phone runs the Metorite assistant **as
that member, inside that member's org**, and the reply comes back on WhatsApp.

The bot answers questions about Metorite work only, because Meta bans
general-purpose AI assistants on the WhatsApp Business Platform. About 80
percent of the plumbing exists. Three parts do not exist yet. They are the
phone link, the hand-off from the webhook into an agent run, and an org binding
that does not go through the email.

---

## 1. Scope and non-goals

### 1.1 In scope

1. One Metorite-owned WhatsApp number, on the official Meta Cloud API.
2. Linking a member's phone to that member and one org, without typing a phone
   number (§5.2).
3. An inbound text or voice note runs the assistant as the member, and the reply
   goes back as WhatsApp text.
4. A write that changes data asks for confirmation with WhatsApp reply buttons.
5. Metorite-initiated messages (a link invitation, a daily brief, a nudge)
   through Meta-approved templates, only to a member who opted in.
6. An org admin can turn the channel off for the org. A member can unlink.

### 1.2 Non-goals

- **No open-domain assistant.** The bot does not answer "write me a poem". This
  is Meta policy (§2.3), not a product preference.
- **No unofficial transport.** The whatsmeow library breaks WhatsApp's
  terms. A ban would remove the channel for every customer at once. This
  channel never uses it. FO-70d deleted the old bridge for personal numbers.
- **No number per customer org** in this workstream. It is an upgrade path
  (§10, Q2).
- **No iMessage, SMS or Telegram.** iMessage needs a third-party relay (Linq or
  Sendblue) and Apple's approval. WhatsApp is the channel that matters in India.
- **No voice calls to the bot.** The Business Calling API exists, and
  `whatsapp_calls_note_taker.md` already uses it. Calls are a later workstream.
- **No change to the WS-20 inbox app.** A message to the bot number never lands
  in anybody's WhatsApp inbox app.

---

## 2. Research record (2026-10-06)

### 2.1 What Instinct is

- **A consumer personal assistant**, from Spear Street Technology (San
  Francisco), founder Noah Shinn. It is invite-only, US-operated and 18+. It
  raised a Series B at a $2.5B valuation in August 2026.
- **The interface is a conversation.** A user texts it on iMessage or WhatsApp,
  or calls it. It also has a Mac app and a web workspace at `app.instinct.com`,
  where the user manages connections and settings.
- **A persistent cloud computer does the work.** It has a browser and stored
  credentials for the user's connected accounts (Gmail, Calendar, Drive). It
  keeps working between messages, so a job can take hours or days.
- **It messages first.** It "texts you first when something needs doing".
- **It publishes no architecture.** One review says: "Public architecture is
  thin. The company does not publish a runtime diagram." No source names its
  WhatsApp or iMessage provider.
- **Group chats.** A person with no account can join a group chat with the
  agent. That is an onboarding channel.

**The lesson for Metorite.** Instinct built no chat app of its own. The first
message IS the onboarding. That is the part worth copying.

### 2.2 How the category does the transport

- **Poke** (The Interaction Company) runs on iMessage, SMS and Telegram through
  **Linq**, a texting-API company. Poke has limited WhatsApp support because of
  Meta's ban (§2.3).
- **WhatsApp has one reliable route:** the Meta Cloud API, directly or through
  a Business Solution Provider (Twilio, Gupshup, Interakt and others). A funded
  company does not build on an unofficial client, because WhatsApp bans the
  number.
- **Inference.** Instinct's WhatsApp channel is almost certainly the Meta Cloud
  API on a business number that Instinct owns. This is an inference, not a
  published fact.

### 2.3 The constraint: Meta's 2026 policy

- **Since 15 January 2026, the WhatsApp Business Solution Terms ban "AI
  Providers" whose AI is the core product.** New accounts were bound from 15
  October 2025. ChatGPT, Copilot and Perplexity left WhatsApp because of it.
- **Allowed:** a bot that is "ancillary to a legitimate business service", for
  example bookings, order tracking, notifications and customer service.
- **Our reading.** A member who asks their own company's Metorite about tasks,
  projects and the calendar uses a business service. That reading holds only
  while the bot refuses open-domain questions. ⚠️ Meta has not ruled on our
  case. Meta enforces at its own discretion.
- **The antitrust case.** Italy's AGCM ordered interim measures in December
  2025. On 8 June 2026 it referred the case to the European Commission, which
  investigates across the EEA. Do not plan around the outcome.

### 2.4 What the channel costs

- **The number:** a prepaid SIM, a few hundred rupees. It must receive one OTP.
- **The Cloud API:** Meta charges nothing to connect or host.
- **Messages (per-message pricing since 1 July 2025):** a free-form reply
  inside the 24-hour customer-service window is free. A template that Metorite
  sends outside that window is charged by category (utility, marketing,
  authentication) and by the recipient's country. Read the live rate card at
  build time. Do not copy rates into this spec.

### 2.5 Sources

- Instinct: [instinct.com](https://instinct.com/) ·
  [Vellum breakdown](https://www.vellum.ai/blog/official-instinct-breakdown) ·
  [eesel review](https://www.eesel.ai/blog/instinct-ai-review) ·
  [rywalker research](https://rywalker.com/research/instinct) ·
  [TechBuzz, group chats](https://techbuzz.ai/articles/instinct-launches-ai-agent-group-chats-for-collaborative-tasks)
- Poke and Linq: [TechBuzz, Linq raise](https://www.techbuzz.ai/articles/linq-raises-20m-to-embed-ai-assistants-in-imessage-and-sms) ·
  [Linq texting API guide](https://linqapp.com/blog/texting-api)
- Meta policy: [respond.io explainer](https://respond.io/blog/whatsapp-general-purpose-chatbots-ban) ·
  [TechCrunch, Italy](https://techcrunch.com/2025/12/24/italy-tells-meta-to-suspend-its-policy-that-bans-rival-ai-chatbots-from-whatsapp/) ·
  [GBAF, referral to the EU](https://www.globalbankingandfinance.com/italy-regulator-drops-investigation-metas-whatsapp-ai-bot/)

---

## 3. The owner's questions, and the answers (2026-10-06)

These three questions shaped the design. They are recorded so nobody asks them
again.

**Q-A. "How does Instinct use WhatsApp, and can we do the same?"** Yes. See
§2. The difference is scope: Instinct is a general assistant, and Metorite must
stay a business service.

**Q-B. "I do not want my customer to create a WhatsApp number for the bot. The
phone number should be the customer's, and the bot chats with it."** That is
the design. Two numbers exist, and the customer owns neither one as a setup
task:

| Number | Who owns it | Who sets it up |
|---|---|---|
| The bot's number ("Metorite" on WhatsApp) | Metorite | The owner, once, through Meta (§6) |
| The member's number | The member's own personal WhatsApp | Nobody. It already exists |

The bot must have a number, because WhatsApp cannot deliver a message without a
sender. Instinct has one too. A user saves it as a contact.

**Q-C. "Do I need to buy a separate phone number?"** Yes. Buy one, keep it for
the life of the product, and keep it off every WhatsApp app. One number serves
every customer. Development does not wait for it, because Meta gives every new
app a free test number (§6.3).

---

## 4. Measured state (2026-10-06)

### 4.1 What exists and is reused

| Piece | Where | What it gives us |
|---|---|---|
| Meta webhook | `apps/services/gateway/gateway/routes/whatsapp/transport/webhook.py` (GET line 62, POST line 122) | Verify handshake, `X-Hub-Signature-256` HMAC check against `WHATSAPP_APP_SECRET`, and a parse to a sync result |
| Webhook parser | `apps/services/whatsapp_ingestion/whatsapp_ingestion/providers/webhook.py` | `parse_webhook(payload)`. It is total and never raises |
| Send seam | `whatsapp_ingestion/providers/base.py` (`BaseWhatsAppProvider` line 122, `send_text` line 133, `send_template` line 147) and `providers/cloud_api.py` | Free text and templates over the Cloud API |
| 24-hour window rule | `gateway/routes/whatsapp/transport/send.py` (route at line 62) | The template-or-text decision |
| Agent run | `gateway/routes/agent.py`: `POST /agent/run` (line 3065), `/agent/run/stream` (line 2192), `/agent/run/async` (line 3131). WAC-3 calls the executor's `run_agent` in the process instead, because these routes take the org from the email | A run as a named member, through `session_user` |
| Service identity | `packages/acb_auth/acb_auth/deps.py` `get_current_user` (line 410) | `Bearer GATEWAY_INTERNAL_TOKEN` + `X-User-Email` gives a member context |
| Projects, Tasks and Calendar tools | `apps/skills/skill-projects/skill_projects/` | Every tool calls the gateway as the member, through a per-run ContextVar |
| Chat history | `chat_session`, `chat_message` (`infra/postgres/02_chat_history.sql`), with tenant RLS | The store of the web chat. It has no channel marker, and a server-started run writes no `chat_message` rows (measured 2026-10-10). WAC-3 adds both (§5.5) |
| Speech to text | `packages/acb_stt/` | Voice notes |
| Approval of an outward act | Action Broker, as `gateway/routes/whatsapp/automation/outbound.py` uses it | The pattern for a confirm step |
| Calls | `whatsapp_calls_note_taker.md` Surface C | The later calls workstream |

### 4.2 The gaps

1. **No link from a phone to a member.** `people.phone`
   (`infra/postgres/172_people_profile.sql` line 97) is private, self-written,
   unverified and not unique. It must not identify anybody. No other member
   table holds a phone.
2. **The webhook knows only per-org numbers.** `_resolve_account` (line 93) looks
   up `phone_number_id` in `wa_accounts`, through the SECURITY DEFINER function of
   migration 230. Every row there belongs to one org and
   one owning member (`infra/postgres/102_whatsapp.sql` line 24). The bot
   number belongs to Metorite, not to an org. An unknown number is logged as
   `whatsapp.webhook.unknown_number` and dropped today.
3. **Nothing sends an inbound message into an agent run.** The post-sync hooks
   (`whatsapp_ingestion/post_sync.py`) classify and triage. They never start a
   chat turn.
4. 🔴 **The email route cannot carry a member of two orgs.**
   `acb_auth/access.py` `resolve_identity` (line 1247) has two branches.
   With the identity cutover on, it returns `(None, None)` for a person with
   more than one active membership, on purpose (P2a). With the cutover off, it
   reads one `app_user` row and binds the org of that row. In both cases,
   `X-User-Email` alone cannot pick the org that the member linked. The phone
   link already names the org. So the run must bind THAT org, and never
   re-derive it from the email (§5.5).
5. **A chat confirmation is a web card.** The Projects assistant asks for
   confirmation with a generative-UI card (`generative_ui_2.md`). WhatsApp has
   no cards. It has reply buttons (up to three) and list messages.

---

## 5. The design

### 5.1 The bot number is platform configuration, not tenant data

The bot number is not a row in `wa_accounts`. It is platform configuration on
the box:

| Variable | Holds |
|---|---|
| `WHATSAPP_ASSISTANT_PHONE_NUMBER_ID` | Meta's id for the bot number. The webhook matches it FIRST |
| `WHATSAPP_ASSISTANT_DISPLAY_NUMBER` | The bot's phone number, digits only with the country code and no "+" (for example `919800000000`). The `wa.me` link needs it, because the phone number id is not a phone number *(added 2026-10-09)* |
| `WHATSAPP_ASSISTANT_WABA_ID` | The WhatsApp Business Account id, for templates |
| `WHATSAPP_ASSISTANT_ACCESS_TOKEN` | The System User's permanent token |
| `WHATSAPP_APP_SECRET` | Exists already. The webhook HMAC key |
| `WHATSAPP_VERIFY_TOKEN` | Exists already. The GET handshake token |
| `WHATSAPP_ASSISTANT_ENABLED` | The kill switch, default OFF |
| `WHATSAPP_ASSISTANT_ORGS` | The list of org ids that may link, default empty |

**Why not a `wa_accounts` row.** That table is tenant data, owned by one member
of one org, under RLS. Putting a cross-tenant number in it would give one org a
row that routes every other org's traffic. (D-WAC-1, §10.)

### 5.2 Linking a phone, with nothing typed

**Flow A, member-initiated (the default).**

1. The member opens **My Profile** (`/people/me`) and selects **"Chat on
   WhatsApp"**. The section adds no nav entry *(host page named 2026-10-09)*.
2. Metorite issues a single-use code that expires in 15 minutes. It stores only
   a hash of the code, with the member and the org.
3. Metorite shows a `https://wa.me/<bot number>?text=Link%20me%3A%20<code>`
   link and a QR code of the same link for a desktop user.
4. The member taps it, and WhatsApp opens with the message ready. They send it.
5. The webhook sees the bot number and finds a link code in the text. It checks
   the hash and the expiry. Then it writes the link: the sender's WhatsApp id,
   the member and the org.
6. The bot replies: "Linked to <org name> as <member name>. Ask me about your
   tasks, projects or calendar."

The message proves the member holds the phone. The signed-in session proves who
the member is. No SMS OTP is needed.

**Flow B, Metorite-initiated.** The member, or an admin, enters the number once,
and the member ticks "Message me on WhatsApp" (the opt-in Meta requires).
Metorite sends an approved template: "Hi, this is Metorite. Reply YES to
connect." A YES within 24 hours writes the link. No link exists before the reply,
so a wrong number links nobody.

**One phone, one person, and every org of that person (D-WAC-2, amended
2026-10-09).** A phone links to one person. That person can link the phone in
each org where they are a member, one link per org. Exactly one of those links
is the **current** link, and every run uses it. The member changes it with the
org switcher (§5.11), and the last choice stays.

**A second person can never link the same phone.** The phone can already have an
active link to one member email. Then the bot refuses a link code from a
different member email, and tells the sender why.

**The routes (WAC-1).** A router of its own, never the `/whatsapp` router, because
`require_feature_router("whatsapp")` gates that router for the inbox app. `GET
/me/whatsapp-link` returns the channel state and the member's links. `POST
/me/whatsapp-link/code` issues a code. Both need a signed-in member with
`feature:chat`, because the run of WAC-3 is a Chat run. Both refuse when
`WHATSAPP_ASSISTANT_ENABLED` is off or the bound org is not in
`WHATSAPP_ASSISTANT_ORGS`. The org comes from the bound tenant, never from the
request. WN-10 opens both routes too for an org of `WHATSAPP_TEAM_NUMBER_ORGS`.
They then give the number of the company while it is healthy
(`team_chats.md` §7.12.8).

**A new code replaces the old one.** Issuing a code revokes the member's earlier
`pending` row in the same org, so one member has at most one live code per org.

**The QR code renders in the browser** with the `qrcode` npm package, from the
same `wa.me` link. The server sends no image.

### 5.3 The link table

A new table, name chosen at build time (proposed `whatsapp_member_links`).
Columns: `id`, `organization_id`, `member_email`, `wa_id` (the sender id Meta
sends, digits only), `status` (`pending`, `active`, `revoked`), `code_hash`,
`code_expires_at`, `opted_in_at`, `linked_at`, `last_inbound_at`, `revoked_at`.

- **R5.** The table is tenant-scoped, with RLS, and it passes
  `tests/unit/test_tenant_coverage.py`.
- **The cross-tenant reads** *(corrected 2026-10-09)*. The webhook knows no
  org when a message arrives. The table has FORCE RLS (R5), so each read is a
  SECURITY DEFINER function granted to `acb_app` only, in the shape of
  migration 230. It is not a new connection site (R5b). WAC-2 adds two
  functions:
  - **by `wa_id`**, for a message: the active links of that phone
  - **by `code_hash`**, for a redemption: the one `pending` row of that code,
    because the sender of a code does not say which org issued it
  *(Was: "the same mechanism as `resolve_identity`". That was wrong:
  `resolve_identity` reads tables that are exempt from RLS.)*
- **The code hash is SHA-256 of the code.** A code has 10 characters from a
  32-character alphabet, which is 50 bits. It expires in 15 minutes and works
  once, so a copy of the database cannot be used to redeem one later.
- **Uniqueness** *(amended 2026-10-09)*. A partial unique index on
  `(wa_id, organization_id)` where `status = 'active'`, and a second partial
  unique index on `wa_id` where `is_current` is true. From WN-10 (migration 925)
  the second index binds the links of the bot only. A column `is_current`
  (boolean, default false) joins the column list.
- **The cross-tenant read returns every active link of the phone**, each as
  `(organization_id, member_email, is_current)`. The org switcher needs the
  list. The run uses only the current row.
- **One person per phone.** The code redemption refuses a link when the phone
  already has an active link to a different `member_email`. This check runs in
  the same narrow read, so it needs no wider access.
- **A purge deletes the phone** *(task 7246, 2027-01-01)*. "Delete permanently"
  deletes each row of the member in that org from the three tables that hold the
  number: `whatsapp_member_links`, `whatsapp_bot_messages` and
  `whatsapp_pending_acts`. A link of the same phone in another org stays. Fence:
  `tests/unit/test_member_purge_whatsapp_r8.py`.
- **A removal unlinks the phone** *(task 7415, owner decision, 2027-01-01)*. Each
  link and each open code of the member in that org becomes `revoked`. A member who
  comes back links the phone again, and says yes to the nudges again. No stop is
  written, because the member said no to nothing. A suspension keeps the link.
  Fence: `tests/unit/test_member_remove_whatsapp_r8.py`.
- **A member who leaves acts as nobody else** *(tasks 7246 and 7415)*. The link is
  also the proof of who a person in a linked group is (§19.3). So a removal and a
  purge first end each match and each guest mark that the link outvotes. The group
  then pauses until an admin looks again. A person with no active member row gets no
  new code. Fence: `tests/unit/test_member_leaves_group_r8.py`.
- **A link that goes leaves no old match** *(task 7530, 2027-01-02)*. The same rule
  binds each door that ends a link of a member who stays. The doors are the removal
  in Settings, a new link with the bot, and a new link with the company number. Each
  door takes the turn of the org before it locks a link. Fence: the same file.
- **A group that goes leaves no old match** *(task 7555, 2027-01-02)*. WhatsApp can
  hide the phone in one group and show it in another. Then the other group is the
  proof of who the person is. So an unlink, a removal of that group and a new list
  without the person also end a match that a verified phone outvoted. An admin then
  matches the person again. Fence: the same file.
- **R6.** The migration only adds. The number is taken at build time (R1).

### 5.4 The inbound path

```
Meta ──POST /whatsapp/webhook──▶ verify HMAC ──▶ parse
        │
        ├─ phone_number_id ≠ bot number ──▶ today's path, unchanged (WS-20)
        │
        └─ phone_number_id = bot number
              ├─ status update only ──▶ log the status, ack 200 (no store before WAC-3)
              ├─ text holds a link code ──▶ §5.2 redemption, reply, ack 200
              ├─ wa_id has no active link ──▶ fixed reply with NO org data, ack 200
              └─ wa_id is linked ──▶ record the message by wamid (idempotent)
                                     ──▶ ack 200 at once
                                     ──▶ run the assistant in the background (§5.5)
                                     ──▶ send the reply (§5.6)
```

- **Ack fast.** Meta retries a slow webhook, and a retry is a duplicate. The
  route returns 200 before the agent runs.
- **Idempotent by `wamid`.** Meta can deliver one message twice. A second
  delivery of the same `wamid` starts no second run.
- **The reply to an unknown sender carries no org data.** It says how to link,
  and nothing else. It never names an org, a member or a task.
- **Durability.** A crash between the ack and the run must not lose the message
  in silence. The recorded message carries a state, and a sweep re-runs a
  message that stayed `received` too long. Use the BO-20 durable queue (WS-4)
  if it has landed by build time. Do not build a second queue.

**The bot message record, as WAC-3 builds it** *(set 2026-10-10 from the WAC-3
audit)*. BO-20 has not landed (WS-4 row). So WAC-3 adds the table
`whatsapp_bot_messages`, tenant-scoped with FORCE RLS. Its columns are `id`,
`organization_id`, `member_email`, `wa_id`, `wamid` (unique), `direction` (`in`
or `out`), `state`, `chat_session_id`, `tries`, `error_code`, `received_at`
and `updated_at`. The states are `received`, `running`, `sending`,
`replied`, `refused`, `failed` and `expired`. A row is `sending` from just
before the first part of its reply goes out, and nothing runs it again.

- **It holds no message text.** The text lives only in the chat thread (§5.9).
- **One `wamid`, one run.** A redelivery inserts nothing (`ON CONFLICT DO
  NOTHING`). Only the insert that wrote the row starts a run.
- **The sweep.** Every minute, a sweep binds each org of
  `WHATSAPP_ASSISTANT_ORGS` in turn, so it needs no new SECURITY DEFINER
  function. It runs a row again when the row stayed `received` or `running` for
  more than 5 minutes (`STALE_S`), for at most 3 tries. A row older than 24 hours becomes
  `expired` and gets no reply, because the reply window has closed.
- **The run's cap.** One run has 4 minutes at most (`RUN_TIMEOUT_S`). A
  long-read org gets 7 minutes (`LONG_RUN_TIMEOUT_S`), and its rows get a
  stale time of 8 minutes (`LONG_STALE_S`). That holds one long read of up to
  180 s and its model calls (HRD-6, 2026-11-13).
- **A long-read org.** `CHAT_PROGRESS_NOTICE_ORGS` or `CRM_LONG_READ_ORGS`
  names it, or holds `*` (`bot_run.long_reads_on`). With both lists empty,
  each cap is as it was before HRD-6.
- **The order of the caps.** For each org, the run's cap stays shorter than
  the stale time (`run_timeout_for`, `stale_for`). So the sweep never takes a
  run that still works. Each sweep pass binds one org, and FORCE RLS keeps
  each row of the pass in it, so the stale time of the org is the stale time
  of each row.

**Link redemption, as WAC-2 builds it** *(set 2026-10-09 from the WAC-2 audit)*:

- **Status updates.** WAC-2 acks a status update and writes a log line with the
  status and no message text. Nothing stores it. WAC-3 records the bot's own
  messages, and a delivery state can attach to that record then.
- **The fixed replies.** The bot sends exactly these texts. Only the success
  reply holds org data, and it goes only to the phone that just proved it holds
  the code.

  | Case | Reply |
  |---|---|
  | Unknown phone, no code | "Hi, this is Metorite. To chat with your workspace, open My Profile in Metorite and select Chat on WhatsApp." |
  | Wrong, used or expired code (one text for all three) | "That link code did not work. Open My Profile in Metorite and get a new link." |
  | The phone belongs to another person | "This phone is already linked to another Metorite account. Unlink it there first." |
  | Too many failed codes | The same text as a wrong code |
  | Linked phone, a photo, a video, a file or a voice note (FILES-5, task 6748) | "I cannot read photos, files or voice notes on WhatsApp yet. Type your question here, or add the photo or file to a chat in Metorite." At most one a minute for each phone. For an org on `WHATSAPP_BOT_FILES_ORGS`, a photo and a document go to §20.2, and a voice note goes to §20.3. A video and an audio file get the line of §20.3 |
  | Linked phone, the whole message START (WN-1, `proactive_reach.md` §20.3) | "Yes, saved. You agree that Metorite sends you messages here about work that needs you, a few a day at most. Send STOP at any time to end them." |
  | Linked phone, a START that did not turn the messages on (WN-1) | "The messages are not on for this phone. Send START again, or open My Profile in Metorite." |
  | Linked phone, the whole message STOP (WN-1) | "Stopped. Metorite does not start messages to you here now. You can still ask me questions. Send START to turn the messages on again." |
  | Success | "Linked to <org name> as <member name>. Ask me about your tasks, projects or calendar." |

  One text covers wrong, used and expired codes, so a reply never tells a
  guesser which case it hit.
- **A redelivered link message.** Meta can deliver the same message twice. When
  the code's row is already `active` with this sender's `wa_id`, the bot sends
  the success reply again and changes nothing. It never answers a redelivery
  with the failure reply.
- **The per-sender limit.** At most 5 failed redemptions for each `wa_id` in 15
  minutes. After that, the bot sends the failure reply and runs no lookup. The
  counter lives in the gateway process, so a restart resets it. The gateway
  runs one process (`deploy/hostinger/acb-gateway.service`). A move to several
  workers makes this limit advisory, and that move must replace it. A 50-bit
  code that expires in 15 minutes leaves little to guess, and every sender is a
  real WhatsApp phone behind Meta's HMAC.
- **The per-member issue limit.** At most 10 codes for each member in each org
  in one hour. The route counts them from `whatsapp_member_links.created_at`,
  under the advisory lock that it already takes. Beyond it, the route
  answers 429 with a plain sentence, and writes nothing.
- **The first link of a phone is current.** Redemption sets `is_current` only
  when the phone has no current link. A later org of the same person links
  with `is_current` false, and the org switcher (WAC-10) moves it.
- **The bot path fails closed.** With `WHATSAPP_APP_SECRET` unset, the bot path
  does nothing, in dev too. The WS-20 path keeps its own rule.

### 5.5 The run

- **The agent** *(amended 2026-10-09)*. The run uses the main Chat assistant,
  the default agent of `/chat`, with its specialist agents. The owner wants the
  bot to be an entry point to all of Metorite, not to Projects only. The
  channel adds no agent of its own. Tools that need a card on the web follow
  §5.6.
- **The identity.** The run is the linked member. ⚠️ **The org comes from the
  link row and is bound explicitly.** It is never re-derived from the email,
  because §4.2 gap 4 makes that fail for a member of two orgs. It is never read
  from the message text. (D-WAC-3.)
- **The tools find the org again** *(measured 2026-10-10)*. Each tool calls the
  gateway with `X-User-Email` (`skill_projects/client.py`). The gateway binds
  the org from `resolve_identity` (`acb_auth/deps.py`). So binding the org on
  the run does not reach the tools.
- **So the run checks the identity first.** Before each run, WAC-3 checks that
  `resolve_identity(member_email)` returns the org of the current link. When it
  does not, the run does not start. The bot sends this fixed text: "Metorite
  cannot open this workspace from WhatsApp yet. Use the web app." A run never
  answers from an org that the link does not name.
- **What this costs today.** Nothing yet: `app_user` is unique on the email
  across all orgs (migration 162), so every link that exists resolves to its
  own org. A full answer for a member of two orgs needs a per-request org claim
  on the tool loopback. WS-35 slice B owns that, and WAC-3 does not build it.
- **Still a member, and still allowed.** Before each run, check four things. The
  member is active in the link's org (a bound read of `app_user.status`). The
  member holds `feature:chat` there. The kill switch is on. The org allowlist
  still holds the org. Refuse a second live run on the same thread. WAC-3 refuses the
  run of a removed member. WAC-8 revokes the link. A message to the number of a
  company asks `WHATSAPP_TEAM_NUMBER_ORGS` and the switch of its admin, and not
  the two switches of the bot (WN-10, `team_chats.md` §7.12.8).
- **The scope rule.** The run carries a channel instruction: answer about this
  member's Metorite work only, and refuse other topics in one line. Keep replies
  short, and write plain text, because WhatsApp shows plain text and a little
  markup.
- **The thread** *(set 2026-10-10)*. The migration of WAC-3 also adds
  `chat_session.channel text` (nullable, no default, expand only). WAC-3 writes
  `whatsapp` there. The thread is the member's latest `whatsapp` session in the
  link's org. A message more than 24 hours after the last one starts a new
  session. WAC-3 writes the member's turn and the reply through `routes/chat.py`
  `_upsert_session` and `_upsert_messages`, with the link's org. A badge in the
  web sidebar is not part of WAC-3.
- **Metering.** The run goes through the Router like every other chat run, and
  it spends the org's AI credits by the same rules. WhatsApp adds no second
  meter.

### 5.6 The reply

- A reply inside the 24-hour window is free-form text through `send_text`.
- Split a long reply at paragraph breaks. WhatsApp's limit is 4096 characters.
- **WAC-3 is reads only** *(set 2026-10-10)*. A server-started run pushes a card
  that nobody sees, and the tool would wait up to an hour. So in a WhatsApp run,
  a tool that asks for a card gets a deny at once. It writes nothing, and the
  run does not wait. The reply says to make the change in the web app. Capture
  moves to WAC-4. *(Accepted 2026-10-10, WAC-3 review.)* The member's own
  memory tools (`remember`, `save_memory` and `save_episode`) ask for no card,
  so they still write the member's own memory from WhatsApp.
- **A rate limit per member is due before WAC-9** *(WAC-3 review)*. WAC-3 runs
  every text of a linked member, and only the org's AI credits cap the cost.
  WAC-9 must not switch on an org before a limit on bot runs per member exists.
- **A failed run gets one fixed reply**, chosen by `classify_run_error`. For the
  code `credits` the reply is: "Your organization is out of AI credits. An admin
  can add credits in Settings, Billing." Every other code gets: "Metorite could
  not answer just now. Try again in a few minutes."
- **A write asks first** (WAC-4, §14). An allowed tool parks its act and ends
  the run. The reply carries "Confirm" and "Cancel" buttons from code. The
  binding is server-side, and no code reads the button id. A tap from any
  other phone, or after 10 minutes, does nothing.
- **A destructive act never runs from WhatsApp.** A class C or class X act of
  the Projects manifest replies with a link to the web app (§14.4). A stolen
  phone must not be able to destroy data. (D-WAC-4, a rule of this spec.)
- Each reply can end with a deep link to the item in Metorite.

### 5.7 Voice notes

Meta sends an audio message as a media id. Download it with the bot's token,
transcribe it through `transcribe_on_console` (§20.3), and treat the text as the
member's message.
Echo the transcript in the reply ("Heard: …") so the member can catch a wrong
transcription. No audio stays.

### 5.8 Messages that Metorite starts

- **Only to a phone with an active link and `opted_in_at` set.**
- **Only through approved templates.** Each template is a utility template with
  a reply button, so the member's tap opens a free 24-hour window.
- **First templates:** the link invitation (flow B), and the daily brief (the
  "My day" report of `projects_reports.md`). The third is a nudge on a task that
  waits on the member.
- **The member stops them** by sending "STOP", or from Settings. "START"
  resumes.
- **Owner: `proactive_reach.md` (WS-59), since 2026-10-14.** That spec
  plans and sends each message that Metorite starts, through its outbox. Its
  RE-2 builds the template sends, the window check, opt-in, STOP and START.

### 5.9 Security and tenancy

| Risk | Control |
|---|---|
| A SIM swap gives the phone to someone else | Destructive acts go to the web app (D-WAC-4). An admin can revoke a link. A link expires after 90 days with no inbound message (the period is Q5) |
| A forged webhook | HMAC on every POST. A missing `WHATSAPP_APP_SECRET` must fail CLOSED for the bot path, in dev too. Today's route answers 403 with no secret outside dev, and accepts in dev |
| A message arrives from an unknown phone | §5.4. No org data in the reply |
| A link code is guessed | 8 characters or more, single use, 15-minute expiry, a hash at rest, and a rate limit per sender |
| A member leaves the org | The membership check in §5.5 revokes the link |
| The org turns the channel off | An org setting stops new links and stops every run for that org |
| Org data passes through Meta | State it in the trust record (WS-37) and the DPDP notice. Store no message text beyond the chat thread |

### 5.11 Native WhatsApp UI *(added 2026-10-09)*

WhatsApp offers native elements. The bot uses them where they help, and plain
text everywhere else.

| Element | Limit | Use |
|---|---|---|
| Reply buttons | 3 buttons | Confirm and Cancel (§5.6). Quick acts on one task: Done, Tomorrow, Snooze |
| List message | 10 rows in sections | Today's tasks, where a row opens the task. A project picker. **The org switcher** |
| Link button (`cta_url`) | 1 button | "Open in Metorite" for any item |
| Typing indicator | Shows up to 25 seconds | Sent when a run starts, so the member knows the bot works |
| WhatsApp Flows | Multi-screen forms | "New task" with a project dropdown, an assignee and a calendar picker. A Flow fetches the member's projects from a Flow endpoint (WAC-11) |
| Document and image | Files | A report as a PDF. A chart as an image |

**The org switcher.** "Switch org" (typed, or a list row) sends a list message
of the member's linked orgs. A tap sets that link as current. The reply names
the new org. A member with one org never sees the switcher.

**The tap is untrusted input.** A list row id or a button id from WhatsApp is
data the phone sent, and no code reads it (§12.4). A tap counts as its title.
A Confirm counts only when the server holds a live act for that phone, member,
org and thread (§14.3). A tap never carries an org id that the sender has no
link to.

**Flows need an endpoint key.** A Flow endpoint encrypts its payload with an RSA
key pair. The private key is platform configuration on the box, like §5.1. The
owner puts it there (WAC-11).

### 5.10 Shell manifest (R9)

This is a channel, not an app, so R9 does not bind it. It adds one entry in
member settings ("Chat on WhatsApp") and one org setting for admins. It adds no
pane, no palette, no bell and no ⌘K listener.

---

## 6. Owner setup — the Meta side (WAC-0, OWNER-GATE)

**Why it is the owner's.** It creates the company's identity at a third party.
It adds a payment method. It puts a long-lived secret on the box (`CLAUDE.md`
§3a rule 3). HANDOFF **H-251** carries it.

### 6.1 Get the number

1. Buy a new prepaid SIM, registered to the company. A landline or a virtual
   number also works, if it can receive a voice-call OTP.
2. Make sure the number is on NO WhatsApp app. If it is, delete that WhatsApp
   account first. Do not use a personal number.
3. Keep the SIM recharged. An Indian carrier recycles an inactive number, and a
   recycled number can cost us control of the bot.

### 6.2 Set up Meta

1. Create a **Meta Business Portfolio** at business.facebook.com for the legal
   entity.
2. **Verify the business:** incorporation or GST documents, and the
   `metorite.com` domain. Before verification, Meta limits how many chats the
   business can start each day.
3. At developers.facebook.com, create an app of type **Business** and add the
   **WhatsApp** product. Meta creates a WhatsApp Business Account and a free test
   number.
4. In WhatsApp Manager, add the real number and verify it by OTP. Set the
   display name to **"Metorite"**. Meta reviews the name against the website.
   Turn on the two-step PIN.
5. In Business Settings, create a **System User**. Give it a permanent token
   with `whatsapp_business_messaging` and `whatsapp_business_management`.
6. Set the webhook. The callback URL is
   **`https://api.metorite.com/whatsapp/webhook`**. Caddy already sends
   `api.metorite.com` to the gateway. Set the verify token, and subscribe to the
   **`messages`** field.
7. Add a **payment method** in WhatsApp Manager.
8. Submit the templates of §5.8 for approval.
9. Publish the app (Live mode). Meta requires a privacy-policy URL.

### 6.3 Develop before 6.1 and 6.2 finish

The test number from step 3 can message up to five recipient numbers that the
owner verifies in the app dashboard. That is enough to build and demo WAC-1 to
WAC-5. Put the test number's id and a temporary token in a local `.env` only.

### 6.4 What reaches the box

Five values: the phone number id, the display number, the WABA id, the app
secret and the access token (§5.1). The owner puts them in the box `.env`. They never go into chat, a
commit or a log line.

---

## 7. Tickets

Every ticket ships dark behind `WHATSAPP_ASSISTANT_ENABLED` (default OFF) and
`WHATSAPP_ASSISTANT_ORGS` (default empty). Each one is one PR.

| Id | What | Gate | Done when |
|---|---|---|---|
| **WAC-0** | The Meta setup of §6 | **OWNER-GATE** | The five values of §5.1 are on the box, and `GET /whatsapp/webhook` answers Meta's handshake |
| **WAC-1** ✅ built 2026-10-09 | The link table (§5.3), its migration, the code-issue route, and "Chat on WhatsApp" in member settings | AGENT-SAFE | A signed-in member gets a `wa.me` link and a QR. The code is stored as a hash and expires. The migration applies on a real database (R8). `test_tenant_coverage.py` passes |
| **WAC-2** ✅ built 2026-10-09, dark | The webhook branch for the bot number (§5.4): code redemption, the unknown-sender reply, status updates | AGENT-SAFE | A link message from the test phone writes an `active` row and gets the confirmation reply. A message from an unlinked phone gets the fixed reply, and the reply holds no org data. A wrong, used or expired code links nothing. The WS-20 path is unchanged for every other `phone_number_id`. *(Added 2026-10-09, WAC-1 review and WAC-2 audit.)* `POST /me/whatsapp-link/code` answers 429 after 10 codes for one member in one org in an hour. The sixth failed code from one `wa_id` in 15 minutes gets the failure reply with no lookup. A redelivered link message re-sends the success reply. With `WHATSAPP_APP_SECRET` unset, the bot path does nothing, in dev too. A second member email on a linked phone links nothing |
| **WAC-3** ✅ built 2026-10-10, dark | A linked text runs the main Chat assistant and the reply comes back (§5.4 bot message record, §5.5, §5.6). Read tools only: a card is denied at once (capture moves to WAC-4) | AGENT-SAFE | *(Made testable 2026-10-10.)* A1: a linked sender's message writes one `received` row, the route answers 200 before the run, and `run_agent` gets agent `orchestrator`, the link row's org, the link's email as the session user, and the scope rule in `system_context`. A2: one payload delivered twice, or twice at once, starts one run. A3: `resolve_identity` returning another org or none starts no run and sends the fixed refusal. A4: a member not active in the link's org gets no run and no reply. A5 (R8): a `chat_session` with channel `whatsapp` and its user and assistant rows exist in the link's org, `GET /chat/sessions` lists them for that member, and another org sees none. A6: a card tool in a WhatsApp run returns at once and writes nothing. A7: a `credits` failure sends the credits text, any other failure sends the general text, and the row ends `failed`. A8: the sweep runs a stale `received` row once, a row older than 24 hours ends `expired` with no send, and the tries stop at 3. A9: flag off or org off the allowlist starts no run. A10: the migration applies on a real database and `test_tenant_coverage.py` passes. Fences: `tests/unit/test_wac_bot_run.py`, `tests/unit/test_wac_bot_run_r8.py`. The live phone check stays the manual step of §8 |
| **WAC-4** ✅ built 2026-10-11, dark | A confirmed write from WhatsApp (§14, §14.8): an allowed Projects act parks, and a Confirm runs it once with no model call. Class C and X acts get a web link. Behind `WHATSAPP_ASSISTANT_WRITES` | AGENT-SAFE to build, **OWNER-GATE** to switch on for an org (WAC-9) | §14.7, W1 to W9. Fences: `tests/unit/test_wac_writes.py`, `tests/unit/test_wac_writes_r8.py` |
| **WAC-5** ✅ built 2026-12-29, dark | Voice notes (§5.7). FILES-5b, task 6804, §20.3, behind `WHATSAPP_BOT_FILES_ORGS` | AGENT-SAFE to build, **OWNER-GATE** to switch on for an org | §20.3, 1 to 21. Fences: `tests/unit/test_wac_voice.py`, `tests/unit/test_wac_voice_r8.py` |
| **FILES-5a** ✅ built 2026-12-28, dark | A photo or a document from a member (§20.2), task 6803, behind `WHATSAPP_BOT_FILES_ORGS` | AGENT-SAFE to build, **OWNER-GATE** to switch on for an org | §20.2, 1 to 16. Fences: `tests/unit/test_wac_files.py`, `tests/unit/test_wac_files_r8.py` |
| **WAC-6** | Flow B, the Metorite-initiated link (§5.2) | AGENT-SAFE to build, **OWNER-GATE** to send to a real person | With a test template, YES links the phone and no reply links nothing |
| **WAC-7** | Proactive messages: the daily brief and the nudge, STOP and START (§5.8) | AGENT-SAFE to build, **OWNER-GATE** to switch on | A brief goes only to an opted-in, linked phone. STOP ends every Metorite-initiated message to that phone |
| **WAC-8** | Org controls: the org setting, admin revoke, revoke on membership removal, link expiry | AGENT-SAFE | An org with the channel off gets no run and no new link. A removed member's link is `revoked` before their next message |
| **WAC-9** | Production switch-on for an org | **OWNER-GATE** | The owner names the org. The flag holds it, and a smoke message on production gets an answer. Report the box and the SHA (§3a rule 2) |
| **WAC-10a** ✅ live 2026-10-10 (Meta test number) | The WhatsApp run profile and the `whatsapp_ui` tool (§12): buttons, lists, the link button, chart and table images, the typing indicator, taps as text. The web-only tools leave the bot run | AGENT-SAFE | §12.5, N1 to N8. Fence: `tests/unit/test_wac_native_ui.py` |
| **WAC-10c** ✅ built 2026-10-10 | Cards, views and quick commands (§13): KPI tiles, board, timeline, agenda, gantt and donut images. Six views that code builds from the web's own reads. Quick commands answer with no AI call | AGENT-SAFE | §13.5, C1 to C8. Fences: `tests/unit/test_wac_views.py`, `tests/unit/test_wac_cards.py` |
| **WAC-10e** ✅ built 2026-10-11 | Reply and react like a person (§13.7): the first part of each answer quotes the member's message, the AI can react with an emoji, a long job says so first, and a plain thanks gets a 👍 with no AI call | AGENT-SAFE | §13.7, E1 to E7. Fence: `tests/unit/test_wac_react.py` |
| **WAC-10f** ✅ built 2026-10-11 | One chart language (§13.8): the web app's chart engine draws WhatsApp charts on the server, in the product's look. 13 kinds, from a short spec. Falls back to the old renderer | AGENT-SAFE | §13.8, F1 to F5. Fences: `src/lib/charts/charts.test.ts`, `tests/unit/test_wac_chart_engine.py` |
| **WAC-10g** ✅ built 2026-10-11 | The same charts live in the web chat (§13.9): a `chart` template with a tooltip and a legend, and `barChart` through the same engine | AGENT-SAFE | §13.9, G1 to G5. Fence: `src/components/LiveChart.test.ts` |
| **WAC-13** ✅ built 2026-10-15 | "Metorite is updating" (§16): a message that meets a restart or an outage of the AI path waits, the member hears so once, and the bot answers it when Metorite is back | AGENT-SAFE | §16.6, U1 to U7. Fences: `tests/unit/test_wac_updating.py`, `tests/unit/test_wac_bot_run_r8.py` |
| **WAC-12** ✅ live 2026-10-15 | A PDF document from WhatsApp (§15): a deck or a report, laid out from the org's own data, sent as a file that the member can forward | AGENT-SAFE. Ships dark behind `WHATSAPP_DOCUMENTS` | §15.6, D1 to D8. Fences: `tests/unit/test_wac_documents.py`, `tests/unit/test_pdf_render.py` |
| **WAC-P1** ✅ built 2026-10-19 | Channel parity (§17): the batch path gets the per-turn blocks of the web path, the CRM facts block routes business figures to the CRM, and `WHATSAPP_FORMS` maps each delivery tool | AGENT-SAFE | §17.4, P1 to P5. Fence: `tests/unit/test_wac_channel_parity.py` |
| **WAC-P2 to WAC-P5** | The open parity defects of §17.3: pre-read memory, MCP servers, the card after an untrusted answer, and a file that is not a PDF | AGENT-SAFE to build. WAC-P2 needs a tenancy review, and WAC-P4 a security review | §17.3 |
| **WAC-10b** (was WAC-10) | Native UI, part 1 (§5.11): the org switcher. §12 built the rest | AGENT-SAFE | "What is due today?" returns a list message, and a tap on a row returns that task. A member of two orgs switches orgs with the list, and the next answer comes from the new org. A row id for an org the sender has no link to changes nothing |
| **WAC-11** | Native UI, part 2: the "New task" Flow and its endpoint (§5.11) | AGENT-SAFE to build, **OWNER-GATE** for the endpoint key on the box | The Flow opens from a button, lists the member's own projects, and its submit writes exactly one task in the current org. A Flow token from another phone writes nothing |

**Order:** WAC-1 → WAC-2 → WAC-3 → WAC-10a → WAC-4 → WAC-10b → WAC-8 →
WAC-5 → WAC-11 → WAC-6 → WAC-7. *(WAC-10a moved ahead of WAC-4 on
2026-10-10, at the owner's ask.)*
WAC-8 comes before any production use. WAC-9 can follow WAC-8.

---

## 8. Verification commands

```bash
bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"   # R8: without it the DB tests SKIP
uv run pytest tests/unit/test_wac_*.py -q   # not test_whatsapp_assistant_*, which is WS-20's
uv run pytest tests/unit/test_tenant_coverage.py tests/unit/test_index_completeness.py tests/unit/test_handoff_queue.py -q
uv run pytest tests/unit/test_whatsapp_webhook*.py -q                 # the WS-20 path stays green
uv run pytest tests/unit/test_team_channel_*.py -q                    # CH-TEAM and FO-43 (§19.3)
uv run pytest tests/unit/test_wac_group_tag.py tests/unit/test_wa_trial_transport.py tests/unit/test_wa_trial_transport_scan.py tests/unit/test_wa_trial_isolation.py tests/unit/test_wa_contract_vectors.py -q -rs   # FO-71b, after dev_db.sh
(cd apps/services/wa_group_trial && go vet ./... && go test ./...)   # FO-71b, the link service
uv run pytest tests/unit/test_team_channel_*.py tests/unit/test_integration_access_rules.py tests/unit/test_integration_access_r8.py tests/unit/test_tenant_coverage.py tests/unit/test_org_purge_tenant.py tests/unit/test_flag_registry.py -q   # FO-43b, after dev_db.sh
uv run ruff check apps/services/gateway/gateway/team_channels apps/services/gateway/gateway/routes/admin/team_channel_policy.py apps/services/gateway/gateway/routes/admin/_common.py tests/unit/test_team_channel_*.py
uv run pytest tests/unit/test_team_channel_read_scope_r8.py tests/unit/test_crm_access.py tests/unit/test_crm_access_r8.py -q   # CH-TEAM-1b, after dev_db.sh
uv run ruff check packages/acb_skills/acb_skills/team_channel.py packages/acb_skills/acb_skills/crm_tools.py apps/skills/skill-projects/skill_projects/reads.py apps/services/gateway/gateway/routes/crm/access.py
uv run pytest tests/unit/test_team_channel_email_adapter_r8.py tests/unit/test_team_channel_*.py tests/unit/test_crm_thank_you_send.py tests/unit/test_crm_thank_you_send_r8.py -q   # CH-TEAM-2a, after dev_db.sh
uv run ruff check apps/services/gateway/gateway/team_channels apps/services/gateway/gateway/routes/email/transport/send.py tests/unit/test_team_channel_*.py   # CH-TEAM-2a
uv run pytest tests/unit/test_workflow_channel_post.py tests/unit/test_workflow_channel_post_r8.py tests/unit/test_team_channel_*.py tests/unit/test_workflows_tool_contract.py -q   # CH-TEAM-2b, after dev_db.sh
uv run ruff check apps/services/gateway/gateway/team_channels apps/services/gateway/gateway/routes/workflows   # CH-TEAM-2b
uv run pytest tests/unit/test_workflow_channel_post_ladder.py tests/unit/test_workflow_channel_post_ladder_r8.py tests/unit/test_workflow_channel_post.py tests/unit/test_workflow_channel_post_r8.py tests/unit/test_auto_park.py tests/unit/test_tenant_coverage.py tests/unit/test_workflows_tool_contract.py tests/unit/test_team_channel*.py tests/unit/test_late_approve_grant.py tests/unit/test_migration*.py tests/unit/test_flag_reload*.py -q   # CH-TEAM-2c, after dev_db.sh
uv run ruff check apps/services/gateway/gateway/team_channels apps/services/gateway/gateway/routes/workflows apps/services/gateway/gateway/routes/admin/team_channel_posts.py   # CH-TEAM-2c
uv run pytest tests/unit/test_studio_workflow_level_tool.py tests/unit/test_studio_workflow_level_tool_r8.py tests/unit/test_studio_workflow_write_tools.py tests/unit/test_tool_packs_registry.py tests/unit/test_pack_tokens.py tests/unit/test_one_assistant_measure_search.py tests/unit/test_chat_parity.py tests/unit/test_workflows_author_gate.py -q   # CH-TEAM-2d-1, after dev_db.sh
uv run ruff check packages/acb_skills/acb_skills/studio_tools.py apps/services/gateway/gateway/routes/workflows/channel_post_view.py tests/unit/test_studio_workflow_level_tool*.py   # CH-TEAM-2d-1
uv run pytest tests/unit/test_workflow_channel_post_offer.py tests/unit/test_workflow_channel_post_offer_r8.py tests/unit/test_workflow_channel_post*.py tests/unit/test_studio_workflow_level_tool*.py tests/unit/test_tenant_policy*.py tests/unit/test_migration*.py -q -rs   # CH-TEAM-2d-2, after dev_db.sh
uv run ruff check apps/services/gateway/gateway/team_channels/posts.py apps/services/gateway/gateway/routes/workflows tests/unit/test_workflow_channel_post_offer*.py   # CH-TEAM-2d-2
uv run pytest tests/unit/test_workflow_channel_post_ladder.py tests/unit/test_workflow_channel_post_ladder_r8.py tests/unit/test_workflow_channel_post_offer.py -q -rs   # CH-TEAM-2e, after dev_db.sh
uv run pytest tests/unit/test_workflow_channel_post_report_sweep.py tests/unit/test_workflow_channel_post_report_sweep_r8.py tests/unit/test_workflow_channel_post_ladder.py tests/unit/test_gateway_drain.py tests/unit/test_migration*.py tests/unit/test_tenant_coverage.py tests/unit/test_workflows_unattended_flag.py -q -rs   # CH-TEAM-2f, after dev_db.sh
uv run pytest tests/unit/test_my_day_prefs.py tests/unit/test_my_day_prefs_r8.py tests/unit/test_home_tools.py tests/unit/test_team_digest.py tests/unit/test_team_digest_r8.py -q -rs   # CH-TEAM-3c-1, after dev_db.sh
cd workbench/control_plane && npx vitest run src/app/people/components/profileDigestLine.test.ts   # CH-TEAM-3c-1
uv run ruff check apps/services/gateway/gateway/team_channels/posts.py apps/services/gateway/gateway/routes/workflows   # CH-TEAM-2f
uv run pytest tests/unit/test_team_digest.py tests/unit/test_team_digest_r8.py tests/unit/test_my_day_prefs.py -q   # CH-TEAM-3a, after dev_db.sh
uv run pytest tests/unit/test_workflow_channel_post_digest.py tests/unit/test_workflow_channel_post_digest_r8.py tests/unit/test_workflow_channel_post*.py tests/unit/test_team_digest*.py -q -rs   # CH-TEAM-3b, after dev_db.sh
uv run ruff check apps/services/gateway/gateway/team_channels/digest.py apps/services/gateway/gateway/routes/workflows tests/unit/test_workflow_channel_post_digest*.py   # CH-TEAM-3b
uv run pytest tests/unit/test_workflow_channel_post_report_sweep.py tests/unit/test_workflow_channel_post_report_sweep_r8.py tests/unit/test_workflow_channel_post_digest.py tests/unit/test_workflow_channel_post_digest_r8.py tests/unit/test_workflow_channel_post*.py tests/unit/test_order_nulls_last.py tests/unit/test_tenant_coverage.py tests/unit/test_migration*.py -q -rs   # CH-TEAM-3d, after dev_db.sh
uv run pytest tests/unit/test_team_channel_write_as_asker_r8.py tests/unit/test_team_channel_policy_r8.py tests/unit/test_team_channel_structure.py tests/unit/test_decisions.py tests/unit/test_auto_park.py tests/unit/test_person_asks_r8.py tests/unit/test_tenant_coverage.py tests/unit/test_flag_registry.py -q -rs   # FO-43c-2, after dev_db.sh
# FO-43c-2 migration note: it must not quote the text `('align', 'auto', 'person')`, because `test_person_asks_r8._migration()` finds migration 359 by that text.
uv run ruff check apps/services/gateway/gateway/team_channels apps/services/gateway/gateway/routes/projects/decisions.py
node .claude/hooks/ste-lint.mjs project-docs/specs/whatsapp_assistant_channel.md
cd workbench/control_plane && npx tsc --noEmit && npx vitest run   # the My Profile section
```

The end-to-end check uses Meta's test number and the owner's phone. It is a
manual step, and its evidence is the reply on the phone plus the run log line.

---

## 9. Fences (R7)

| Rule | Fence (written by the slice named) |
|---|---|
| The run's org comes from the link row, never from the email or the message, and a run whose email resolves to another org does not start | A test with `resolve_identity` patched to another org (WAC-3, A3) |
| A card tool in a WhatsApp run never waits. With writes off, it never writes. With writes on, only an allowed act writes, once, after a Confirm | A test that runs a class B tool in a WhatsApp run (WAC-3, A6), and W1 to W7 (WAC-4, §14.7) |
| An unknown sender gets no org data | A test that asserts the reply text is the fixed string (WAC-2) |
| One `wamid` starts one run | A test that delivers one payload twice (WAC-3) |
| A link code is single-use and expires | Tests for reuse and expiry (WAC-1, WAC-2) |
| The bot path fails closed with no app secret | A test with `WHATSAPP_APP_SECRET` unset (WAC-2) |
| No class C or class X act runs from WhatsApp | A structural test over every class C tool, with writes on (WAC-4, W5) |
| A WhatsApp run gets each tool, context block and prompt line of a web run, except the delivery tools of `WHATSAPP_FORMS` and the open gaps of §17.3 | `tests/unit/test_wac_channel_parity.py` (WAC-P1, §17.4) |
| A file of a member goes only in the folder of that member's chat. A caption confirms nothing, and no log line holds a name, a caption or a media id | `tests/unit/test_wac_files_r8.py` (FILES-5a, §20.2) |
| One voice note gives one paid call. Its words confirm nothing, and no table, no log and no file holds the audio | `tests/unit/test_wac_voice_r8.py` (FILES-5b, §20.3) |
| Only a run of an org on `WHATSAPP_BOT_FILES_ORGS` gets `read_attachment` and `analyze_image` | `tests/unit/test_wac_files.py` and `tests/unit/test_wac_channel_parity.py` (FILES-5a) |
| The bot refuses open-domain questions | **Advisory.** The instruction text carries the rule, and an eval case checks it. No unit test can prove a model's refusal |

---

## 10. Proposed decisions and open questions

### 10.1 Proposed decisions (the owner accepts them, or changes them)

- **D-WAC-1.** The bot number is platform configuration, not a `wa_accounts`
  row (§5.1).
- **D-WAC-2** *(amended 2026-10-09, §11)*. One phone belongs to one person. It
  can link to each org of that person, and one link is current. *Was:* one phone
  has at most one active link, to one member in one org
  (§5.2).
- **D-WAC-3.** The run binds the org from the link row (§5.5).
- **D-WAC-4.** A destructive or guarded act never runs from WhatsApp. It
  replies with a web-app link (§5.6).
- **D-WAC-5.** The bot answers about Metorite work only (§2.3).

### 10.2 Open questions for the owner, each with a default

| Q | Question | Default if unanswered |
|---|---|---|
| Q1 | Pricing: is the channel in the ₹500 seat, or a paid add-on? Who pays Meta's template charges? | In the seat. AI use spends credits as usual. Metorite absorbs template charges during the pilot |
| Q2 | One shared number, or one number per org? | One shared number. A per-org number is a later upgrade for a customer who wants its own brand |
| Q3 | Display name: "Metorite" or "Metorite Assistant"? | "Metorite" |
| Q4 | Which org goes first? | Fracktal (customer zero, D36) |
| Q5 | How long does a link live with no inbound message? | 90 days |
| Q6 | Flow B: may an admin enter a member's number, or only the member? | Only the member |

---

## 11. Amendments of 2026-10-09

The owner asked to start the build while they get the bot number. Four
changes follow from the research of that day. The owner may still reverse any
of them.

| # | Change | Why |
|---|---|---|
| A1 | No App Review gates the bot | The number belongs to the app's own business. Standard access covers it |
| A2 | The run uses the main Chat assistant | The owner wants one entry point to all of Metorite |
| A3 | One phone links to every org of its person, with a current link and an org switcher | A person can be a member of two orgs. One shared bot number serves every org |
| A4 | Native UI slices WAC-10 and WAC-11 | The owner asked for UI elements inside the chat. §5.11 lists what WhatsApp allows |

**Interpretation recorded.** "A bot that can chat with all the customers of all
the organizations" is read as: the members of every Metorite org. The end
customers of an org (for example, a café's clients) are a different product,
and this spec does not cover them. The owner has not confirmed this reading.

---

## 12. Amendment of 2026-10-10: WAC-10a, the WhatsApp run profile

**The owner's ask (2026-10-10).** "Start building the WhatsApp native cards and
generative UI elements for the WhatsApp bot. Strip the other generative UI
tools from the bot, because they are not useful there and they add context."

**What WAC-10a is.** It narrows WAC-10 to the parts that need no new table.
The org switcher stays in WAC-10, which this amendment renames WAC-10b.

### 12.1 What WhatsApp can show

| Element | Limit | Built in WAC-10a |
|---|---|---|
| Reply buttons | 3 buttons, 20 characters each | Yes |
| List message | 10 rows, title 24 and description 72 characters | Yes |
| Link button (`cta_url`) | 1 button | Yes, to `app.metorite.com` only |
| Image | 5 MB | Yes: charts and tables, drawn on the server |
| Typing indicator | Shown up to 25 seconds | Yes |
| Text marks | `*bold*`, `_italic_`, `~strike~`, lists, a ``` block | Yes, in the scope rule |
| Flows (forms) | 50 components a screen | No: WAC-11 |
| Slider, rating, chart, poll | WhatsApp has none | A chart is an image. The rest has no native form |

### 12.2 The profile

Since WN-10b, item 1 below and the web prompt blocks hold for each WhatsApp run, also
with the profile off. The channel of the run decides (`team_chats.md` §7.12.8).

`WHATSAPP_ASSISTANT_NATIVE_UI` (default OFF) switches the profile on. It adds
to `WHATSAPP_ASSISTANT_ENABLED` and never replaces it. With the profile on,
`bot_run` opens `acb_skills.whatsapp_ui.whatsapp_run` around the run, and the
injection seam (`orchestrator._tool_injection._inject_agent_tools`) does three
things for each agent of the run:

1. **It strips the web DELIVERY tools, and only those.** The tools of
   `whatsapp_ui.WITHHELD_TOOLS` leave the scope, the final list and each
   agent's own tools. Each one is about HOW an answer reaches the web chat.
   The list holds web cards, the todo panel, file cards, uploads and the web
   design kits. The
   web prompt blocks leave too: the generative UI directive and the output
   discipline block.
   ⚠️ **The rule (owner, 2026-10-10):** the channel changes delivery, never
   function. A tool that does something (search, diagnose, build, configure,
   delegate) stays on WhatsApp, because a member may need it there. The rule
   covers each context block and each line of guidance too (owner,
   2026-10-19, §17). `WHATSAPP_FORMS` gives each withheld tool its WhatsApp
   form. The
   fence asserts that `web_search`, `get_errors`, `app_builder` and
   `spawn_copilot_agent` stay. The D85 shell block still applies on top.
   We measured the real `orchestrator` on 2026-10-10. A web run sends 39
   tools and 52,073 characters of prompt and tool schemas. A WhatsApp run
   sends 31 tools (`whatsapp_ui` included) and 35,189 characters, which is
   32% less on each model request. **Known gap:** a Copilot-shaped agent's
   addendum keeps its fixed workspace section, which names `write_artifact`
   and `emit_generative_ui` whatever the scope. Every in-tree agent is native
   MAF, so no bot run carries that section today.
2. **It adds one tool.** `whatsapp_ui(kind, data)` goes to the run's own agent
   (`orchestrator`), and to no agent that it calls. A specialist answers in
   text, and the main agent decides what the member sees.
3. **It changes the scope rule.** `SCOPE_RULE_NATIVE` keeps the scope and the
   "no change from WhatsApp" rule of §5.5 and §5.6. It adds how to write for a
   phone, and when to call `whatsapp_ui`.

### 12.3 The tool and the send

- **The tool queues, and the run sends.** `whatsapp_ui` checks the element
  against the limits of §12.1, draws an image if it needs one, and adds it to
  the run's outbox. A broken element returns `{"ok": false, "error": ...}` and
  queues nothing. A title over its limit is cut with "…". A reply holds 3
  elements at most.
- **A link opens the Metorite app only.** A `link` element must be `https`
  with the host `app.metorite.com` exactly: no port, no user part, no
  backslash, no `@` and no space. The URL that goes out is built again from
  the checked parts. A phone browser and Python read a backslash or an `@`
  differently. Without these checks, Python can read a link as Metorite
  while the phone opens another site. *(WAC-10a review, 2026-10-10.)*
- **An image never holds the gateway.** The tool draws in a worker thread
  behind one lock, because `pymupdf` is not safe in two threads at once. Each
  label and cell is cut to 160 characters before the layout measures it.
- **The order.** The text reply goes first, then each element. All parts go
  under the one send mark of §5.4, so the at-most-once rules hold for each.
  An element that Meta refuses after the text went out closes the row as
  `replied` with `send_partial`, and nothing is sent again.
- **The thread** keeps the text, an invisible mark (U+2063), and a plain
  rendition of each element, so the next turn knows which buttons it offered.
  A resend of a stored reply cuts the record at the mark and sends the text
  only. An answer of elements only has no text, so its resend sends the
  renditions. The elements themselves are not stored.
- **Images** are SVG, drawn in the light colours of `globals.css`, and turned
  into a PNG by `pymupdf`, which the gateway already holds. No new dependency.
- **The typing indicator** goes before the run, bounded to 5 seconds. A
  failure never stops the run.

### 12.4 A tap

A tap on a reply button or a list row arrives as an `interactive` message.
`inbound.tap_text` turns it into the member's text turn: the title, and for a
row its description in brackets. It is untrusted input exactly like a typed
text. No code reads the button or row id (§5.11).

A tap never redeems a link code. A Flow reply (`nfm_reply`) still gets no
action (WAC-11). With `WHATSAPP_ASSISTANT_NATIVE_UI` off, a tap gets no
action, as in WAC-2.

**Reads only, as in WAC-3.** A button or a row asks or narrows a question. It
changes no data. WAC-4 brings the Confirm and Cancel buttons for writes.

### 12.5 Acceptance (WAC-10a)

| # | Done when |
|---|---|
| N1 | In a WhatsApp run, no agent holds a tool of `WITHHELD_TOOLS` and no web prompt block. A web run is unchanged |
| N2 | `whatsapp_ui` reaches the run's own agent only |
| N3 | An element over a limit, or a link that is not a page of `https://app.metorite.com`, is refused with a reason and queues nothing |
| N4 | The text goes first and each element after it. The thread keeps each rendition. An answer of elements only is sent |
| N5 | A chart or a table goes as an uploaded PNG with its caption |
| N6 | A button tap runs as its title, and a row tap as its title and description. A Flow reply gets no action |
| N7 | With the switch off, the run is the WAC-3 run: `SCOPE_RULE`, no profile, no typing indicator, and a tap gets no action |
| N8 | The live check on Meta's test number: a question about tasks returns a list, and a tap on a row returns that task |

Fence: `tests/unit/test_wac_native_ui.py`. N8 is the manual step of §8.

---

## 13. Amendment of 2026-10-10: WAC-10c, cards, views and quick commands

**The owner's ask (2026-10-10).** "Consider all the aspects of Metorite, and
the questions a user might ask about the different apps. Find the best way to
display them, in ASCII, images or whatever." And: "use generated code, so we
do not spend AI tokens on repetitive or general tasks."

### 13.1 Three ways to answer, cheapest first

| Tier | When | AI cost |
|---|---|---|
| **1. Quick command** | The whole message is a command ("today", "due today", "overdue", "calendar", "approvals", "menu", "hi"), or a tap on a row of the menu | **None.** Code reads the data and builds the answer (`whatsapp_channel/views.py`) |
| **2. View by name** | A free question that a view answers ("what's on my plate?") | One short tool call: `whatsapp_ui(kind="view", data={"name"})`. The model writes no rows |
| **3. Composed answer** | Everything else | The model reads with its tools and calls `whatsapp_ui` with the data |

A view can fail: a read, a render, or a timeout of 15 seconds. Then the
assistant gets the message, so a member always gets an answer.

### 13.2 The views

Each view reads the SAME data as the web page, through the route code
in-process, as the member (`acb_auth.deps.member_context`). A route function
called in-process skips its router's feature gate, so each view checks the
feature itself.

| View | Reads | Shows |
|---|---|---|
| `menu` | The member's permissions | A list: My day, Due today, Overdue, Calendar, and Approvals for an admin |
| `my_day` | The My Day feed (`shell_needs`) | A summary line, then a list in sections: Overdue, Approvals, Due today, From your projects, Needs your reply. A link when more than 10 rows wait |
| `due_today`, `overdue` | The member's due work (`my_due_tasks`), feature `projects` | A count by project, then a list of tasks with the due time or the days late |
| `calendar` | The day summary (`day_summary`), feature `tasks` | The One Thing, the overdue and unplanned counts, then an agenda image in the member's zone and a Calendar link |
| `approvals` | The My Day feed, admins only | A list of agent actions that wait |

### 13.3 What each app's questions look like on WhatsApp

| App | A typical question | Display |
|---|---|---|
| My Day | "What needs me?" | View `my_day` (a list in sections) |
| My Tasks | "What's due today?" "What's overdue?" | Views `due_today`, `overdue` |
| My Tasks | "Tell me about task X" | A text card (bold title, priority mark, status, due, project, owner), then a link to `/projects?task=<id>` |
| My Tasks | "How is my inbox?" | `stats` tiles: inbox, next, waiting, stale |
| Calendar | "What's my day?" | View `calendar` (an agenda image) |
| Calendar | "When am I free?" | Text with the free slots, or an `agenda` with `free` blocks |
| Projects | "How is project X doing?" | `stats` tiles (open, overdue, done, at risk), then buttons for the next question |
| Projects | "Show the board" | `board` image, 4 columns at most |
| Projects | "What's the plan or timeline?" | `gantt` image, or `timeline` for milestones |
| Projects | "Tasks by status" | `chart` donut |
| Projects | "Who is overloaded?" | `chart` progress (committed of capacity per person) |
| Projects | "Throughput this month" | `chart` line |
| Projects | Any list of tasks | `list` (10 rows), or a `table` image for 3 or more columns |
| People | "Who knows X?" "Who is free?" | `list` of people (name, role, free hours), then a link to `/people/<id>` |
| My Email | "What needs a reply?" | `list` of emails (sender, subject, age), then a link to the email |
| My Email | "Read the email from X" | Text: sender, subject, a short summary, then a link |
| My Email | "Inbox overview" | `stats` tiles: unread, needs reply, top sender |
| My WhatsApp | "Who is waiting on me?" | `list` of chats (name, intent, snippet) |
| Approvals | "What waits for me?" | View `approvals` |
| Anything rich | A form, a live chart, a long report | A link button to the page in Metorite |

**The text card for one item** is WhatsApp text, with no AI-built image:

```
*Fix the extruder nozzle*
🔥 Critical · ⏳ In progress · 📅 Fri 11 Oct
📁 Snowflake X1 · 👤 Vijay · ⏱ 3 h left
```

The priority marks are D78's: 🔥 Critical, 🚨 Urgent, 📈 High-Leverage, ❗
Important, 📤 Quick win, 🧪 Speculative, and none for Low.

### 13.4 The cards

`acb_skills/whatsapp_cards.py` draws six more images, beside the charts and
the table of §12. They are KPI tiles (`stats`), a board, a timeline, a
calendar day (`agenda`), a project schedule (`gantt`), and a breakdown
(`chart` type `donut`). A status takes the hue that
`statusAccent.ts` gives it (`whatsapp_cards.hue`).

**The table layout was fixed the same day.** The spare width went to the
first column. So in the owner's "Due today" image, the task titles sat far
to the right of a short id column. Now the spare width goes to the widest text
column, and only the wide columns shrink (`whatsapp_render.column_widths`).

### 13.5 Acceptance (WAC-10c)

| # | Done when |
|---|---|
| C1 | A quick command runs no agent, and its answer comes from the reads of §13.2 |
| C2 | A view that fails hands the message to the assistant |
| C3 | Each view checks its feature. A non-admin gets no approvals |
| C4 | `whatsapp_ui` kind `view` sends a view by name, and resolves the member once |
| C5 | Each card draws from valid data, and refuses bad data with a reason |
| C6 | A status takes the web hue. The table gives spare width to the widest text column |
| C7 | With `WHATSAPP_ASSISTANT_NATIVE_UI` off, a command goes to the assistant |
| C8 | The live check: "today", "calendar" and "menu" answer on the test number, and the log shows `whatsapp_channel.run.quick` |

Fences: `tests/unit/test_wac_views.py`, `tests/unit/test_wac_cards.py`.

### 13.6 The review round of 2026-10-10

An adversarial review, a verifier and the owner's own screenshots found
these. Each one is fixed, and each fix has a fence in
`tests/unit/test_wac_views_review.py`, `test_wac_cards.py` or
`test_wac_native_ui.py`.

| Found | Fix |
|---|---|
| A tap on a menu row arrives as "Title (description)", so it never matched a command, and the AI ran | `views.match` reads the title of a list tap |
| Two rows that cut to one title made the list refuse, and the whole view failed | `whatsapp_ui` adds " (2)" to a repeated row title |
| A source that timed out still gave "Nothing needs you ✅" | A failed source says the view may not be all. A failed approvals source hands the message to the AI |
| 50 overdue tasks hid every task due later today | The due read takes 200 rows. At the cap, "due today" hands over to the AI and "overdue" says "200+" |
| A full source showed its cap as the count | A source that gave its 15 rows shows "15+", with a link to the rest |
| `member_context` resolves the org from the email, not from the link row | `views.member_context` refuses a context whose org is not the link's (D-WAC-3) |
| A tap on the AI's own "Today" button opened the canned view | The quick path skips when the last reply offered the AI's own buttons or list. A view's reply carries an invisible mark (U+2064), so a menu tap still runs |
| The model typed "[Table: …]" and "[Chart …]" as text and sent no image (owner screenshots) | The model no longer reads element records in its history. The reply guard (`whatsapp_ui.polish`) draws a typed table or chart, or cuts it |
| The model said "tap any of these" and sent nothing to tap (owner screenshot) | The guard turns the reply's bullets into a list, or cuts the sentence |
| The table shrink could push a column off the image | `column_widths` caps the wide columns at one width, so the sum is the image width |
| `hue` claimed an exact match with the web and did not give one | `hue` applies the web's rules first. Its own health and priority words apply only where the web gives no hue |
| The menu showed rows that the member cannot open | The menu shows a row only when the member holds its feature |

**Each link names its org** (owner, 2026-10-10). A link button carries
`org=<the link row's org id>`, which the server sets and the model cannot
choose. The web app's switch to that org's account is WAC-10d.

### 13.7 WAC-10e: reply and react like a person (owner, 2026-10-11)

The owner asked for two things. The bot reacts to the member's message with
an emoji that fits. Each answer quotes the message that it answers, as a
swipe reply on WhatsApp does.

**The quote.** With the WhatsApp profile on, the first part of each answer
carries `context.message_id`, the member's message id. The text, the
element or the image that goes first shows the quote. The other parts do not
quote. Meta drops a quote that it cannot resolve and still delivers the part.
So a quote can never cost the member the answer.

**The reaction.** `whatsapp_ui` takes the kind `react`, with data
`{"emoji"}`. The tool accepts one emoji only, and refuses text. A reaction is
not an element. It never counts toward the cap of 3, and a later reaction
replaces the earlier one. `bot_run` sends it first, under the send mark, as a
best-effort call: a refused reaction is logged and never retried, and the
answer still goes. A reaction is never a part, so a resend of a stored reply
never sends it. `resend_text` also cuts the reaction record.

**A thanks costs no AI call.** A message that is only a thanks ("thanks",
"thank you", "🙏" and the forms in `views.THANKS`) gets a 👍 from code, with no
text. An "ok" or a 👍 is NOT a thanks, because it can answer a question that
the AI asked. A thanks after the AI's own buttons goes to the AI.

**The scope rule** tells the model which emoji fits which message, and to
react in the same step as its first other tool call, so a reaction adds no
model round.

**A long job says so first** (owner, 2026-10-11). A member who asks for an
image, a calculation, code or a page must know at once that it takes time.
The AI calls `whatsapp_ui` kind `working` FIRST, with one line: what it does
and about how long it takes. That line goes at once, quotes the member's
message, and shows "typing..." again. The answer follows in full.

If the AI sends no such line, code sends `REPLY_WORKING` after
`WORKING_AFTER_S` (20 seconds), with no AI call. Meta hides "typing..." after
25 seconds, so the member hears before the indicator goes. The member never
gets both lines, and a quick answer gets neither. The line is no part of the
answer and goes before the send mark. So a try that runs again can send it
again: that costs one short line, never a second answer.

**Acceptance (WAC-10e).**

| # | Check | Fence |
|---|---|---|
| E1 | With the profile on, only the first part quotes the member's message. With it off, no part quotes | `test_the_first_part_quotes_the_members_message_and_only_the_first`, `test_with_the_profile_off_no_part_quotes` |
| E2 | A reaction goes on the member's message and is not a part. A reaction-only answer sends no text and closes as `replied` | `test_a_reaction_goes_on_the_members_message_and_is_no_part`, `test_a_reaction_only_answer_sends_no_text_and_closes_replied` |
| E3 | A refused reaction never costs the answer | `test_a_refused_reaction_never_costs_the_answer` |
| E4 | The tool refuses text, takes one emoji (a skin tone, a family, a flag, a keycap), and the last one wins | `test_the_tool_takes_one_emoji_and_a_later_one_replaces_it` |
| E5 | A resend never sends a reaction as text | `test_a_resend_never_sends_a_reaction_as_text` |
| E6 | A plain thanks gets a 👍 with no AI call and no text. An "ok" goes to the AI | `test_a_thanks_gets_a_thumbs_up_with_no_ai_call_and_no_text`, `test_only_a_plain_thanks_is_a_thanks` |
| E7 | A long job tells the member first: the AI's line, or code's line past 20 s. Never both, and never on a quick run | `test_the_ai_says_first_that_a_long_job_takes_a_while`, `test_a_long_run_with_no_early_message_gets_one_from_code`, `test_the_timer_stays_quiet_after_the_ais_own_early_message`, `test_a_quick_run_sends_no_early_message` |

All seven fences are in `tests/unit/test_wac_react.py`.

### 13.8 WAC-10f: one chart language (owner, 2026-10-11)

The owner asked for charts with one design language, in the quality of the
Instinct examples, made in a way that spends few AI tokens. The owner also
asked for the same charts as live HTML and JavaScript in the web chat. The
owner approved the sampler on 2026-10-11 ("good work on the charts. I like
them.").

**One engine, two surfaces.** `workbench/control_plane/src/lib/charts/` holds
the chart language:

| File | Job |
|---|---|
| `theme.mjs` | The colours and the type, from the tokens of `lib/theme/themes.ts` |
| `kinds.mjs` | `chartOption`: each kind checks its data, then a short spec in, a full ECharts option out |
| `render.mjs` | The server half: ECharts SVG, then resvg with Geist, to a PNG |

The web chat imports `kinds.mjs` and draws the option live (WAC-10g). The
WhatsApp bot runs `render.mjs` as a child process and sends the PNG. So the
two surfaces show one chart, not two charts that look alike.

**Why a short spec.** The AI writes only the data. Code adds the grid, the
type, the colour and the labels. Measured on 2026-10-11, a 12-point line costs
about 54 tokens as a spec, 362 as an ECharts option, and 1665 as an SVG.

**Why a child process and not a route.** The gateway already runs on the box
that holds the web app's packages. A child process reads JSON on stdin and
writes JSON on stdout. It opens no port, so it adds no door to the box. Its
environment is the BH-1 allowlist of `acb_common.child_env`, not the
gateway's own, so a compromised chart package reads no secret. The files are plain JavaScript,
because the box runs Node 20, which cannot strip TypeScript types.

**The kinds.** bar, line, area, donut, progress, scatter, heatmap, radar,
box, waterfall, funnel, calendar and gantt. A bar takes series and stacking,
and turns sideways for long labels. A progress of 4 rows or fewer draws as
rings. `whatsapp_engine.KINDS` and `kinds.mjs` hold one list.

**It fails soft.** `WHATSAPP_CHART_ENGINE` turns the engine on (default off).
The engine can be off, or Node, the file or the packages can be missing. A
child can also time out, crash or answer in a wrong shape. In each case the
old SVG renderer draws bar, line, progress and donut. A new kind is then
refused, and the refusal names the four old kinds. A bad spec comes back with
the engine's reason, so the model fixes the data. A fault inside the engine is never a
spec error: it falls back like a missing engine. Each fallback logs
`whatsapp_engine.unavailable` with its reason, and each drawing logs
`whatsapp_engine.rendered`.

**One status vocabulary.** The engine knows the six hue names only. The
gateway turns each status word into a hue with `whatsapp_cards.hue`, the
fenced mirror of `statusAccent.ts`, before the spec reaches the engine. So
"On hold" is amber on a chart, as it is on a card.

**Bounded.** At most 2 children run at once, for at most 20 seconds each. One
call draws at most 6 charts, a drawing is at most 2400 pixels tall, and a
calendar spans at most 400 days.

**Acceptance (WAC-10f).**

| # | Check | Fence |
|---|---|---|
| F1 | Each chart colour is a token of `themes.ts`, or a `--cat-n` hue | `charts.test.ts` `wac10f-one-palette` |
| F2 | Each kind builds, and draws a PNG | `charts.test.ts` `wac10f-every-kind-draws`, `test_every_kind_draws_through_the_child_process` |
| F3 | A bad spec is refused with what to fix, and the model gets that reason | `charts.test.ts` `wac10f-spec-refusals`, `test_a_bad_spec_reaches_the_model_as_a_fix` |
| F4 | The tool offers exactly the kinds that the engine draws | `test_the_tool_offers_exactly_the_kinds_the_engine_draws` |
| F5 | An engine that is off or broken never costs a chart of the four old kinds | `test_a_broken_engine_falls_back_to_the_old_renderer`, `test_with_the_engine_off_the_old_kinds_still_draw_and_a_new_one_is_refused` |

The Python fences are in `tests/unit/test_wac_chart_engine.py`. The tests
that need Node and the packages skip where the packages are not installed.

**Next.** WAC-10g draws the same spec live in the web chat, as a `chart`
template, with tooltips and a legend. WAC-10h draws the KPI tiles, the board,
the timeline and the agenda in the same language.

### 13.9 WAC-10g: the same charts, live in the web chat (owner, 2026-10-11)

The owner asked for the charts as live HTML and JavaScript in Metorite's own
chat, not as static images.

**One template.** `emit_generative_ui` gets the template `chart`. Its data is
the spec of §13.8, word for word, so the AI writes one shape for both
surfaces. `LiveChart.tsx` builds the option with `kinds.mjs` and draws it in
the page with ECharts. It adds a tooltip on hover and a legend that hides a
series. The chart also follows the member's colour mode and the width of the
chat column.

**One bar chart.** The old `barChart` template now draws through the same
engine. Its data maps onto a bar spec (`barChartSpec`), so the chat holds no
second, hand-built bar chart.

**Small bundle.** `lib/charts/echarts.ts` imports only the series and the
components that the kinds use. `LiveChart` loads it on first use, so a chat
with no chart never downloads it.

**Text, never markup.** Each live tooltip uses ECharts' `richText` mode. A
label is the model's text, and the default HTML tooltip would put it into the
page as markup. Rich text draws it as text.

**Acceptance (WAC-10g).**

| # | Check | Fence |
|---|---|---|
| G1 | The chat offers `chart`, and `barChart` draws through the engine | `LiveChart.test.ts` `wac10g-one-chart` |
| G2 | A live chart has a tooltip, no footer and the page's font. A bad spec shows its reason | `LiveChart.test.ts` `wac10g-live` |
| G3 | The browser registry holds every series and component that a kind uses | `LiveChart.test.ts` `wac10g-every-kind-loads` |
| G4 | Every live tooltip is rich text | `charts.test.ts` "a live tooltip draws text, never HTML" |
| G5 | The template catalog, the registry, the shapes and the docstring name `chart` | `tests/unit/test_genui_catalog_lockstep.py` |

### 13.10 WAC-10h: Indian numbering by default (owner, 2026-10-19)

The owner wrote: "When I ask for graphs and numbers, you use the million
convention, which is not standard in India. Use the user's preferences, and
keep it in the organizational memory." The owner left the design to us. This
section is that design, and it is built.

**One preference, two values.** A number system is `indian` (thousand, lakh,
crore) or `international` (thousand, million, billion). The org's value is the
`org_settings` key `number_system`, and an admin sets it. A member's override
is `user_settings.number_system` (migration 284), and NULL means "use the
organization's setting". The default is `indian` for every org.
`acb_common.number_system.resolve` is the one rule: the member's override
wins, then the org's value, then the default.

**Routes.** `routes/settings.py` adds three. `GET /settings/number-system`
gives the org's value, the member's value and the resolved one, to any member.
`PUT /settings/number-system` sets the org's value and needs
`admin:settings:manage`. `PUT /settings/number-system/me` sets or clears the
member's own override. The tenant and the member come from the session (R5).

**Charts.** A chart spec takes an optional field `numbering`. The one
formatter is `src/lib/numberFormat.mjs`, and `kinds.mjs` writes every axis,
label, tooltip, caption and donut total through it. The Indian system writes
85K below a lakh, then 12.5 L from 1e5 and 1.35 Cr from 1e7. A value that
rounds up into the next band moves up to it, so 99,999 is 1 L and never 100K.
The CRM's short money (`compactMoney`) uses the same formatter. Each CRM
screen gets the member's system from `useCompactMoney`, which shares one read
of the setting for the whole page. The old SVG renderer
(`whatsapp_render.fmt`) is the fallback when the engine is off or fails. It
uses `acb_common.number_system.compact_number`, the Python twin of the
formatter, with the spec's stamped `numbering`. Both test suites read one
table of cases, `tests/fixtures/number_format_cases.json`.

**The server writes `numbering`.** `emit_generative_ui`, the WhatsApp chart
(`whatsapp_ui._chart`) and `make_report` stamp each chart with the run's
resolved system. The stamp replaces any value that the model wrote, so a
model cannot get it wrong. `executor.run_number_system` is the one reader of
the run's preference. A PNG draws with the spec's value. In the web chat
`LiveChart` passes the viewer's own resolved system, and that value wins.

**The chat's words.** The per-turn context of a run with an org ends with one
line from the resolved system. For `indian` it reads "Write amounts in lakh
and crore (₹45.3 lakh, ₹1.35 crore), never million or billion." The line
reaches the web chat and WhatsApp alike. The org-facts seam loads with the CRM
family only, so the preference is not an org fact.

**Settings.** Settings, Organisation, Branding gets "Number format" with two
choices. Appearance, Your appearance gets the same select and "Use the
organization's setting". Both use `SelectButton`.

**Acceptance (WAC-10h).**

| # | Check | Fence |
|---|---|---|
| N1 | The member's override wins, then the org's value, then `indian` | `tests/unit/test_number_system.py` `number-system-member-wins` |
| N2 | A chart that the server builds carries `numbering`, over the model's value | `tests/unit/test_number_system.py` `number-system-stamped-by-the-server` |
| N3 | The chat's context holds the one line of the resolved system | `tests/unit/test_number_system.py` `number-system-prompt-line` |
| N4 | The band edges at 1e5 and 1e7, negatives, decimals and the international path | `src/lib/numberFormat.test.ts` |
| N5 | Each kind of chart writes every number in the system that `numbering` names | `src/lib/charts/charts.test.ts` "numbering" |
| N6 | Migration 284, and the round trip: org default, org set, member override | `tests/unit/test_number_system_r8.py` |
| N7 | The two selects, and their saves | `src/lib/numberSystem.test.ts` |

## 14. Amendment of 2026-10-11: WAC-4, a confirmed write from WhatsApp

The audit of 2026-10-11 found WAC-4 not ready to build. §5.6 and §5.11 gave a
signed token in the button id. §12.4 then made the id unread. The spec also
said nothing about how a confirm resumes the write. This section is the design
of record for WAC-4. Where §5.6, §5.11 or §9 disagree with it, this section
wins.

### 14.1 What is true today (as built)

The bot is read-only. `bot_run._answer` opens `acb_skills.ask_tools.refuse_cards`
around every run, so a tool that asks for a card gets a deny and writes
nothing. The scope rules (`SCOPE_RULE`, `SCOPE_RULE_NATIVE`) tell the model to
send the member to the web app for a change. A tap arrives as its title only
(`inbound.tap_text`). Every button id is `b1`, `b2` or `b3`
(`whatsapp_ui._buttons`), and no code reads it.

### 14.2 Why the web card cannot be reused

The web card blocks the run on a future until the member answers
(`request_confirmation`, `wait_user_future`). A WhatsApp run sends its reply
only after the run ends, and it holds its thread's lock while it runs. So the
buttons would never go out, and the tap would wait behind the lock. WAC-4
therefore parks the act and ends the run. It does not wait.

### 14.3 The design: park, then run the stored act

1. **Ask.** With writes on (§14.6), an allowed Projects tool (§14.4) calls
   `_confirm`, as on the web. The WhatsApp profile
   answers that call. It does not wait. It stores a pending act and returns
   "not yet", so the tool writes nothing and says so to the model. The run
   ends. Its reply carries the act's summary and two buttons from code:
   "Confirm" and "Cancel".
2. **The record.** One row in `whatsapp_pending_acts`, tenant-scoped (R5). It
   holds the org, the member, the `wa_id` that got the buttons and the
   thread. It also holds the tool name, the exact arguments, the card's text,
   the state and the expiry. The migration number is taken at build
   time (R1). The table is expand-only (R6), and an R8 suite fences it.
3. **Confirm.** The next message from that `wa_id` in that thread is checked
   BEFORE any run. If its text is exactly "Confirm" (any case, trimmed), and an
   act is live, code runs the stored call once. No model runs.
   It runs the same tool with the same arguments, in a context that answers
   `_confirm` "yes" for that one act. So the write path stays the web's own
   path. The run's `_confirm` answers "yes" only when the card it builds
   (title, detail, context) equals the stored card text. A rename, a status
   edit or a "tomorrow" that crossed midnight gives another card. Then nothing
   is written, the act closes as `void`, and the reply asks the member to ask
   again. So the member confirms exactly what the card showed. The row moves
   from `pending` to `done` under a row lock. A second Confirm, or a
   redelivered message, then writes nothing.
4. **Cancel, or anything else.** "Cancel" closes the act as `cancelled`. Any
   other message closes it as `void` and then runs as a normal message. A
   tap on the AI's own buttons is any other message.
5. **The reply.** Code sends the tool's own result text, which quotes the
   member's message (§13.7). A failed write sends the tool's error text, and
   the act closes as `failed`.
6. **An act counts only once it is offered** (review, 2026-10-11). `_send`
   marks the act offered after Meta took the part that carries the Confirm
   and Cancel buttons. The mark is `offered_at`, and `offered_wamid` is the
   message id that Meta gave that part. The 10 minutes start then. Some sends leave the act unoffered. These are a part that Meta surely refused,
a send that stopped before the buttons, and an unclear send. A resend of a stored reply
   never offers it. The member's next message voids an unoffered act, and
   that message then runs as a normal message.
7. **A Confirm answers one card** (review, 2026-10-11). A tap carries the
   message that it answers (Meta's `context.id`), and the inbound row keeps
   it as `whatsapp_bot_messages.context_wamid`. A tapped Confirm or Cancel
   counts only when that id is the act's `offered_wamid`. A typed one counts
   only when its row arrived after `offered_at`. Any other Confirm or Cancel writes nothing and leaves the act as it is. Its
reply says that it does not match the latest request. So a tap on an older card never
   confirms a newer card.
8. **The card binds what it does not show.** Before its card, `create_task`
   binds the project that it resolved and the people that it assigns
   (`whatsapp_acts.card_facts`). The stored card text holds them. A card that
   names the project by name then fails at Confirm when another project took
   that name. The member's summary does not change.

**The id stays unread.** The binding is server-side. It holds the org, the
member, the `wa_id`, the thread and the expiry. It also holds the exact title
and the button message that a tap answers. The button id is never read.

A typed "Confirm" from the same phone counts when it arrives after the
buttons, as on any chat. `whatsapp_ui` refuses the titles "Confirm" and
"Cancel" on the model's own buttons, so only code can offer them. §5.11's
"checks it against pending acts" means this server-side check.

### 14.4 Which acts may go by button

- **Allowed:** the Projects tools `create_task`, `create_personal_task` and
  `set_my_overlay`. Each is class B, with one card and no rows. WAC-4b added
  the last two (§14.9). A later slice can add another class B tool that asks
  one card with no rows, by name (`update_task`, `edit_task`).
- **A web link, never a button:** every class C act (for example
  `archive_task`, `move_project`) and every class X act. A class X act has no
  chat tool at all (D-PM-35). The reply gives a deep link to the item.
- **Still refused:** a card with rows, a form, `ask_questions`,
  `move_task`, and every card tool outside Projects (email, CRM and any other
  caller of `request_confirmation`). Each one stays under `refuse_cards`,
  until a later slice names it. §18 names six email tools (H-391, 2026-10-24).

This is D-WAC-4 as a rule of this spec: no class C or class X act runs from
WhatsApp. A stolen phone can create or edit a task, which the web app can
undo. It cannot destroy data.

### 14.5 Expiry, phones and orgs

- **Expiry: 10 minutes** after the buttons go out. A later Confirm writes
  nothing, and the reply says the request expired. The act also dies with the
  24-hour reply window, which is longer.
- **Only the phone that got the buttons can confirm.** The member's second
  phone, linked to the same org, cannot confirm: it is a different `wa_id`.
- **An org switch, or a lost link, voids the act** (D-WAC-2 amended,
  D-WAC-3). At Confirm, the run checks the link again, as every run does. It
  also calls `resolve_identity` again for the act's org.

### 14.6 The switch

`WHATSAPP_ASSISTANT_WRITES` turns WAC-4 on, for the orgs of
`WHATSAPP_ASSISTANT_WRITES_ORGS` only. The switch is default OFF, and an empty
list allows no org. With either one off, every card stays refused, as today. **Turning it on for an org is the owner's
act** (WAC-9, OWNER-GATE). It writes a live org's data from a new surface. The
`enforcement-flip` grant does not cover it.

### 14.7 Acceptance (WAC-4)

| # | Check | Fence |
|---|---|---|
| W1 | "Add a task: call the vendor tomorrow" gets a summary and Confirm and Cancel buttons. It writes nothing until Confirm | A run test with the writes switch on |
| W2 | One Confirm makes exactly one create call. A second Confirm, or a redelivered message, writes nothing | A run test that counts the calls |
| W3 | A Confirm after 10 minutes, from another `wa_id`, or after an org switch writes nothing | Three run tests |
| W4 | Cancel, or any other message, voids the act, and the other message runs as normal | A run test |
| W5 | Every class C and class X tool, every rows card and every form stays refused in a WhatsApp run | A structural test over `manifest.tools_by_class("C")`, with the writes switch on |
| W6 | The model cannot offer "Confirm" or "Cancel" itself | A `whatsapp_ui` test |
| W7 | With the switch off, the run is today's read-only run | A run test |
| W8 | The pending-act table holds its tenancy under FORCE RLS | An R8 suite, and `test_tenant_coverage` |
| W9 | A Confirm whose rebuilt card differs from the stored card writes nothing, and asks again | A run test that renames the project between the ask and the Confirm |

### 14.8 WAC-4 as built (2026-10-11)

WAC-4 is built and dark. `WHATSAPP_ASSISTANT_WRITES` is OFF by default. It
works only for an org of `WHATSAPP_ASSISTANT_WRITES_ORGS`, and only with
`WHATSAPP_ASSISTANT_NATIVE_UI` on (`flags.writes_enabled(org)`).

| Part | Where |
|---|---|
| The table | Migration `242_whatsapp_pending_acts.sql`. It is tenant-scoped, with FORCE RLS, and expand-only. The generated phase files carry it too. The same file adds the nullable `whatsapp_bot_messages.context_wamid` |
| The offer | `bot_run._send` calls `acts.offered` after Meta took the buttons part |
| The name of the call | The injection seam wrapper (`_tool_injection._gate_injected_tool`) opens `whatsapp_acts.tool_call` around each tool call |
| The park and the "yes" | `acb_skills/whatsapp_acts.py`. `ask_tools.request_confirmation` asks `answer_card` first |
| The store and the Confirm | `gateway/routes/whatsapp_channel/acts.py`. `bot_run._answer` calls `acts.settle` before the quick path and the model |
| The scope rule | `bot_run.SCOPE_RULE_WRITES` allows the one act and sends every other change to the web app |

**Where the build differs from §14.3, and why.**

1. The profile answers in `ask_tools.request_confirmation`, which `_confirm`
   calls. `_confirm` itself is unchanged. Only the card gate sees the clipped
   title, detail and context. So one code path builds the stored card text
   and the rebuilt card text. The card text is the JSON of those values.
2. `create_task` tells the model that the act waits for Confirm. Before this
   change, it said "Cancelled". The model then told the member so.
3. The act stores the link row that was current. At Confirm, that row must
   still be the phone's current link. A revoked row never becomes current
   again, and a new link is a new row. So a lost link, a relink and an org
   switch each void the act. Known gap: WAC-10b may move `is_current` back
   to an old row. That switch must void the live acts of the org it leaves.
4. The state `running` is the claim. The UPDATE from `pending` to `running`
   takes the row lock, so the stored call runs once. A crash during the call
   leaves the row `running`, and nothing runs it again (at most once).
5. With `AGENT_PERMISSION_MODE=approve_all`, the seam wrapper is not applied.
   Then no call has a name, and every card stays refused. It fails closed.
6. A retry that sends a stored reply sends its text only (§12.3). The member then
gets no summary and no buttons. That act was never offered (§14.3
   item 6), so no Confirm can run it. The next message voids it.
7. At Confirm no agent runs. The tool's own name match can still ask the
   `decide` engine (`choices.resolve_name`), as it does on the web.

**Fences.** W1 to W7 and W9: `tests/unit/test_wac_writes.py`. W8:
`tests/unit/test_wac_writes_r8.py`, which also runs an ask, a stale tap, a
Confirm and a second Confirm end to end on the real tables. The review round
of 2026-10-11 added these fences:

| Found | Fence |
|---|---|
| A tap on an older card confirmed a newer card | `test_a_confirm_sent_before_the_new_card_was_shown_never_confirms_it`, `test_a_tap_on_another_message_leaves_the_act_and_writes_nothing` |
| A card that never reached the phone could be confirmed | `test_a_card_whose_first_send_failed_is_never_confirmed_after_the_resend`, `test_buttons_that_did_not_surely_reach_the_phone_offer_nothing` |
| The switch was not per org | `test_writes_are_switched_on_per_org` |
| A card by name did not bind the project | `test_a_confirm_after_another_project_took_the_name_writes_nothing` |

### 14.9 WAC-4b: a time block on the calendar, and one reply text (2026-10-15)

**The owner's report.** The owner asked the bot for two time blocks. The bot
said "I can't write calendar events", and its reply came twice, glued with no
space ("Sahakar NagarTwo blocks…"). This section records the two causes and
the fix. It amends §14.4.

**Cause 1: the gate and the rule allowed `create_task` only.** The channel did
not strip a tool. `set_my_overlay` was in the WhatsApp run. But
`whatsapp_acts.ALLOWED_ACTS` held `create_task` alone, so its card got a deny.
`SCOPE_RULE_WRITES` also said "add a task, and make no other change". So the
model said no, and it was correct by its rule.

**The web chat was never blocked.** The card gate of the web chat approves
`set_my_overlay`, and its `block_start` and `block_end` put a task on the
member's calendar. So the gap was WhatsApp only. The owner rule of 2026-10-10
says that a channel changes delivery, never function. A block is the scheduled
time of a task (D52 to D54), so the Calendar's write is a Projects write.

**The fix.**

1. `ALLOWED_ACTS` adds two class B tools that ask one card with no rows:
   `create_personal_task` and `set_my_overlay`. §14.4 allowed this kind of
   later slice by name.
2. `create_personal_task` takes `block_start` and `block_end`. "Block 8:30 to
   10:30 for Sharath" is then ONE card and ONE Confirm. It sends
   `POST /projects/my/tasks`, which now takes `scheduled_start` and
   `scheduled_end` and writes them to the member's overlay in the same
   transaction. A task with a block lands as NEXT and clarified, not in the
   inbox. A block that ends before it starts is a 422 before any row.
3. `set_my_overlay` binds the task id to its card (`card_facts`). Its card
   shows "now" for a since-when that the tool stamps, on the web card too. Before, the card held
   the stamped instant, so the card that Confirm builds again never matched.
4. `SCOPE_RULE_WRITES` allows two changes: add a task, and block time. It
   names the two tools, and it says that one change waits at a time.

**Cause 2: the framework joined the model's steps.** MAF's
`AgentResponse.text` joins the text of every response message with no
separator. The model wrote a line, called `whatsapp_ui` for a link button,
then wrote its answer. The box log shows `parts=2`, which is one text and one
button. So `split_reply`, the "still working" line and a resend did not join
the texts. The web chat streams each step as its own part, so it did not show
the defect.

**The fix.** `executor._run_with_maf_agent` adds `steps`, the text of each
assistant message that has any. `bot_run.final_text` sends every step, a
blank line apart, but it removes a copy:

- A step goes out when another step holds 60% or more of its words. That
  other step must have at least as many words, so the fuller copy stays. A
  step of fewer than 6 words is never a copy.
- In the owner's incident, the first step holds 83% of the words of the last
  step. So the first step goes alone.
- Take a text card, then a link button, then "Open it with the button
  below." Both steps go, because the line is too short to be a copy.

A result with no `steps` falls back to the joined text. Every other caller
keeps `result`, unchanged. `SCOPE_RULE_NATIVE` also tells the model to say
each thing once.

**Review round 1 (2026-10-15).**

1. The first fix sent the last step only. Then a text card, a link button
   and "Open it with the button below." lost the card. A second rule
   compared the last step with all earlier steps joined. Then a middle step
   with a new fact was lost (verifier round 1). The rule above replaced
   both, and a fence holds each case.
2. The tool refuses a block with an end and no start, because the
   Calendar reads a block by its start.
3. `set_my_overlay` is not only the member's own overlay. INBOX, NEXT or
   WAITING on a finished task reopens it for the board (D77), and its card
   says so. The web app undoes it, so it stays inside §14.4.
4. Known gap, from WAC-4: at Confirm no run is bound, so the `decide` engine
   does not run. The tool then refuses a name that `decide` resolved at the
   ask (an assignee of `create_task`, a `waiting_on` of `set_my_overlay`).
   The act closes `failed`, and the tool writes nothing. HANDOFF holds it.

**Known limit.** One act waits at a time (§14.3). For two blocks, the bot
prepares the first. The member asks for the next one after the Confirm.

**The switch.** No new flag. The two acts ride `WHATSAPP_ASSISTANT_WRITES` and
`WHATSAPP_ASSISTANT_WRITES_ORGS`, which are on for the beta orgs.

**Fences.**

| Check | Fence |
|---|---|
| A new block parks, one Confirm writes it once, a second Confirm writes nothing | `test_a_new_time_block_parks_then_one_confirm_writes_it_once` |
| A block on a task that exists parks and confirms, and the card binds the task id | `test_a_block_on_a_task_that_exists_parks_then_confirms` |
| A chase with no since-when confirms | `test_a_chase_with_no_since_when_still_confirms` |
| A backwards block gets no card | `test_a_block_that_ends_before_it_starts_is_refused_before_any_card` |
| The member gets the answer once, never two texts glued | `test_the_member_gets_the_answer_once_and_never_two_texts_glued`, `test_the_executor_carries_each_step_beside_the_joined_text` |
| An answer written before the tool call is never dropped | `test_an_answer_written_before_the_tool_call_is_never_dropped` |
| A step that adds something is never lost: a new fact between two copies, a detail and its summary in each order | `test_a_step_that_adds_something_is_never_lost` |
| A block with an end and no start gets no card | `test_a_block_with_an_end_and_no_start_is_refused_before_any_card` |
| The capture writes the block on a real Postgres under FORCE RLS, and the Calendar read answers it (R8) | `tests/unit/test_wac_calendar_block_r8.py` |

The events, meetings and reminders that are not task blocks are a separate
proposal: `specs/calendar_events_reminders.md`.

## 15. Amendment of 2026-10-15: WAC-12, a PDF document from WhatsApp

**Owner directive, 2026-10-15.** The bot makes a sales deck, a pitch deck, a
report or an analysis from the org's own data (CRM, email, projects). It sends
the result as a PDF file on WhatsApp, and the member can forward the file to
other people. A deck is a presentation, not a Markdown document.

§5.11 planned "a report as a PDF" for WhatsApp. This section is the design of
record for it.

### 15.1 What exists (measured 2026-10-15)

| Part | State |
|---|---|
| The PDF seam | `gateway/pdf_render.py`, the ONE document-to-PDF seam. It lays out Markdown or HTML on A4 in a child process, with a 13 s limit and a slot for each member and each org. Its sanitizer drops every image and every colour |
| The visuals | `whatsapp_cards` (tiles, board, timeline, agenda, gantt, donut) and `whatsapp_render` (charts, table) draw SVG in the product's light look. The chart engine (WAC-10f) draws 13 chart kinds with ECharts |
| The transport | `upload_media` takes any file type. There is no `send_document`, and `OutMessage` has no document kind |
| The data | The orchestrator holds the CRM reads. It reaches email and projects through `call_agent` |
| Decks | No deck kind, no slide layout, and no browser on the box |

### 15.2 The design

1. **One tool kind.** `whatsapp_ui` gets the kind `document`. The model
   collects the facts first. Then it sends ONE spec: the format (`deck` or
   `report`), a title, and the slides or the sections. Each slide or section
   holds text, bullets and at most one visual. A visual uses the data of a
   `whatsapp_ui` image kind: chart, stats, table, board, timeline, gantt or
   agenda.
2. **The visuals come from the existing renderers.** `acb_skills/documents.py`
   checks the spec and draws each visual. A card becomes SVG. A
   chart goes through the chart engine in its light mode, or the old
   renderer. So a deck has the look of a chart on WhatsApp and on the web.
   **A PDF cuts no text (task 7357).** A table is not an image: the layout
   holds its rows, and `pdf_render` writes them as text that wraps. A card
   wraps its text in print, and it grows. A chart with a long text uses the
   old renderer where one exists. Fence: `test_pdf_text_not_cut.py`.
3. **The layout goes through the one PDF seam.** `pdf_render` gets the source
   kind `document`: a JSON layout of text and drawn visuals. It lays out in
   the same child process, with the same limits. A deck is 16:9 slides. A
   report is A4 pages. The text is vector, in Geist, and a reader can select
   and search it.
4. **The send.** `bot_run` uploads the PDF to Meta's media store. Then it
   sends the PDF as a document, with its file name and a caption. The member can forward it
   like any file.

### 15.3 Security

- **The model gives text and numbers, never markup or bytes.** `documents.py`
  escapes every text value before it builds HTML. A spec key that holds an
  image, an SVG or a URL is refused.
- **Only code draws a visual.** The layout that reaches the child holds SVG
  from our own renderers and PNG from our own engine. A model value never
  reaches it as markup.
- **The renderer loads nothing.** The child gets an archive of the Geist font
  folder only. The HTML has no `img`, no `style` attribute and no link to a
  resource.
- **The bounds.** At most 20 slides or 30 sections, and 12 visuals. Each text
  value has a length limit. The source limit is `MAX_DOCUMENT_BYTES`, and a
  PDF over 10 MB is refused.
- **Tenancy.** The PDF holds only what the run read as the link's member, in
  the link's org (D-WAC-3). The render waits in the member's and the org's
  queue of `render_pdf`.

### 15.4 The channel rule

The channel changes delivery, never function (owner, 2026-10-10). On
WhatsApp a document goes as a file. In the web chat the same spec goes to the
tool `make_document` (`acb_skills.documents`, family `documents`). It lays out
the PDF through the same `render_pdf` kind `document`, and `write_artifact`
saves it, so the chat shows a PDF card with a download.

The main assistant
and the Projects assistant hold it by scope. WhatsApp withholds it, because
`whatsapp_ui` kind `document` sends the same PDF as a file. Fence:
`tests/unit/test_chat_documents.py` (owner, 2026-10-15: "live in the AI chat
too").

### 15.5 The switch

`WHATSAPP_DOCUMENTS` turns WAC-12 on. It is default OFF, and it works only with
`WHATSAPP_ASSISTANT_NATIVE_UI` on. With it off, the kind `document` answers
that documents are off, and the scope rule does not offer documents.

### 15.6 Acceptance (WAC-12)

| # | Check | Fence |
|---|---|---|
| D1 | A deck spec of a cover, three content slides with a chart, tiles and a table, and a closing slide gives one PDF with five 16:9 pages. The text is selectable | `test_wac_documents.py` |
| D2 | A report spec gives A4 pages, and a long report flows onto a second page | `test_wac_documents.py` |
| D3 | The member gets one WhatsApp document part with a `.pdf` file name and the caption. The thread keeps a rendition that names the file and each slide title | `test_wac_documents.py`, a run test |
| D4 | A model value with HTML or a script reaches the PDF as plain text, and a spec key that holds an image, an SVG or a URL is refused | `test_wac_documents.py` |
| D5 | Too many slides, too many visuals or a text past its limit is refused with what to fix, before any render | `test_wac_documents.py` |
| D6 | The layout runs in the `render_pdf` child, and a second render for the same member waits or is refused as before | `test_wac_documents.py` |
| D7 | With the switch off, the kind refuses, and the scope rule does not offer documents | `test_wac_documents.py` |
| D8 | An upload or a send that surely failed is a failed part. An unclear one is never sent again | `test_wac_documents.py` |

## 16. Amendment of 2026-10-15: WAC-13, "Metorite is updating"

**Owner directive, 2026-10-15, in two parts.** While Metorite updates, a
member's message can fail, and the member then reads a general error. The bot
must say that Metorite is updating. Then, better than asking the member to
send it again: keep the message, and answer it with its chat context when
Metorite is back.

### 16.1 What happens today (measured on the box, 2026-10-15)

| Event | What the member got |
|---|---|
| A gateway restart (about 40 a day, one for each merge) | `gateway-drain.sh` holds the stop for up to 60 s while runs end. A run that is still going is cancelled. The sweep runs its message again about 5 minutes later, or about 8 minutes later in a long-read org (§5.4, HRD-6, since 2026-11-13). The member gets the answer late, and no word in between |
| The AI Router was slow, then unavailable (05:36 to 06:04) | Some model calls took 37 s to 89 s, and three reached the 120 s limit (`v1.router_unavailable` at 05:58, 06:02 and 06:04). Three runs from one phone hit their 4-minute limit (`code=timeout`). Each time the member got `REPLY_FAILED`: "Metorite could not answer just now. Try again in a few minutes." |

The second row is the error that the owner saw. The Router was not
restarted: the customer console's LiteLLM logging worker backed up. To the
member, a restart and an outage look the same.

### 16.2 The design: hold, then answer

1. **Which failures.** Some codes mean that Metorite's AI path did not
   answer. One is `connection`: a 502 or 503 from the Router, or a refused
   connection. The other is `timeout` from a call: a 504, or a read timeout. The run's
   OWN limit (4 minutes, 7 in a long-read org) counts too, but only when the Router failed during that
   run: `v1_compat` stamps each `ConsoleRouterUnavailable`. A long job that
   meets the limit with the Router up keeps the general text.
2. **Hold.** The message goes back to wait (`received`), with the code
   `updating`. Its first hold gives back its try, so one outage never uses up
   a message. A later hold keeps the try. So a message that fails each time
   ends after 3 tries with the general text, once. The member hears
   `REPLY_UPDATING` once, on the first hold of that message.
3. **Back.** The sweep runs a held message again only when the AI path is
   back, and no sooner than its stale time after the hold: 5 minutes, or 8
   minutes in a long-read org (§5.4). Both of these must be true:
   - The Router's `/health` answers. The sweep reads it once.
   - Either a model run succeeded after the last failure, or 5 minutes passed
     with no new failure on any phone.
   A `/health` answer alone is not enough. On 2026-10-15 the Router answered
   its health check while its model calls were slow or failed.
4. **Answer.** The held message runs as any waiting message runs. It has the
   thread's history, and it runs oldest first. It runs as the link's member,
   after the run's own checks (§5.5). The first part quotes the member's
   message (§13.7), so a late answer shows which message it answers. A thread's newer message
   runs at once, as before. Only the sweep runs a held message again, and
   the sweep reads the Router's health first. No drain runs one.
5. **Every held message gets its answer.** A later answer never closes a held
   message. A code-only answer (a 👍 for "thanks", a view, a Confirm) did not
   read it. And the bot promised to answer it. A member who asked again can
   get two answers. Each one quotes its own message.
6. **A restart in the middle of a run.** At shutdown, each run that still
   waits on the model sends `REPLY_UPDATING_HOLD` first, best effort, bounded,
   with its org bound. The sweep then runs that message again, as before.

### 16.3 Limits

- **The reply window.** WhatsApp takes free text only for 24 hours after the
  member's message. A held message that is older expires, with no send
  (`_EXPIRE_SQL`, as for every waiting message).
- **An org that the sweep does not visit.** The sweep visits the orgs that
  `WHATSAPP_ASSISTANT_ORGS` names. It skips `*`. So an org that only `*`
  admits holds nothing: the row closes `failed` with the code
  `updating_plain`, and the member reads `REPLY_UPDATING_PLAIN`, which
  promises nothing.
- **No probe.** The bot does not test the model with a call. A probe would
  spend an org's AI credits that no member asked to spend.
- **One process.** The proof of "back" is this process's own record. After a
  restart it starts empty, and then 5 minutes with no failure count as back.

### 16.4 Words

- `REPLY_UPDATING`: "Metorite is updating right now. I have your message, and
  I will answer it here when Metorite is back online."
- `REPLY_UPDATING_PLAIN`: "Metorite is updating right now, so it could not
  answer. Send your message again in a few minutes."
- `REPLY_UPDATING_HOLD`: "Metorite is updating right now. Your answer comes
  here in a few minutes."

The web chat uses the same idea and the same words ("Metorite is updating",
the run error code `updating`).

### 16.5 Review round 1 (2026-10-15)

The first build sent "back online, send your message again" instead of an
answer. The reviewer and the verifier found these, and the build above fixes
each one:

| Found | Fix |
|---|---|
| The quiet time was each row's own age, so a member heard "back" during the outage | A new failure on any phone holds every message |
| An org that only `*` admits got a promise that no sweep kept | The plain text, and no hold |
| The run's own limit on a long job said "updating" | Only with a Router failure during the run |
| A shutdown note had no org bound, so its record failed | `_send_bound` |
| No test held the 24-hour window | An R8 test |

**Review round 2 (the hold design).**

| Found | Fix |
|---|---|
| A later code-only answer (a 👍 for "thanks") closed a held message unanswered | No later answer closes a held message |
| Each hold gave back the try, so a message that failed each time ran for 24 hours | Only the first hold gives back the try |
| A drain ran a held message with no health read | Only the sweep runs a held message |
| A shutdown just after a hold sent both notes | The run leaves the shutdown list before the hold |

### 16.6 Acceptance (WAC-13)

| # | Check | Fence |
|---|---|---|
| U1 | A run that fails with `connection`, or `timeout` from a call, holds the message and sends `REPLY_UPDATING` once. A second hold sends nothing | `test_wac_updating.py`, R8 |
| U2 | A run that fails with any other code keeps its text. The run's own limit with the Router up keeps the general text | `test_wac_updating.py`, `test_wac_bot_run.py` |
| U3 | No drain runs a held message. Once the AI path is back, the sweep runs each held message, oldest first, and each gets its answer | `test_wac_updating.py`, R8 |
| U4 | "Back" needs the Router's health AND a success or 5 quiet minutes | `test_wac_updating.py` |
| U5 | A later answer never closes a held message. Only the first hold gives back the try, so a message that fails each time ends after 3 tries with the general text once | `test_wac_updating.py`, R8 |
| U6 | A held message past 24 hours expires with no send. An org that the sweep skips gets the plain text and no hold | R8, `test_wac_updating.py` |
| U7 | At shutdown, a run that waits on the model sends `REPLY_UPDATING_HOLD` with its org bound, and the shutdown stays bounded | `test_wac_updating.py` |

---

## 17. Amendment of 2026-10-19: channel parity (WAC-P1)

**The owner's ask (2026-10-19).** Make the WhatsApp chat and the web chat
of Metorite the same in function. Respect what each one can show (AG-UI).

**The rule, restated.** A channel changes delivery, never function (owner,
2026-10-10). A WhatsApp run loses only the web DELIVERY tools and the web
prompt blocks that go with them. Each delivery tool has a WhatsApp form, or
"none" with a reason, in `whatsapp_ui.WHATSAPP_FORMS`. Everything else that
reaches a web run reaches a WhatsApp run: each tool, each context block and
each line of routing guidance.

### 17.1 The defect (production, 2026-10-18)

A DEWiN member asked on WhatsApp for the IP billing of the Mumbai circle for
September. Run `9a78eeab` held `crm_aggregate` (48 tools) and the CRM facts
block (26 facts). It called `search_company` twice and answered "the company
records hold nothing". The answer was a `crm_aggregate` on the Invoices
module.

Look at 4 days of logs for the orchestrator of this org. On the web
it made about 250 CRM calls and 8 `search_company` calls. On WhatsApp it made
6 CRM calls and 51 `search_company` calls.

**The CRM reads were in both tool sets.** The WhatsApp run logged the CRM
facts block, and only a run that holds a CRM tool gets it. A web run holds 58
tools and a WhatsApp run 48. The 10 withheld delivery tools are 10 of the 11
web-only tools, and `whatsapp_ui` is the one WhatsApp-only tool. The 11th is
most likely `crm_answer_question` (§17.2). The causes were in the prompt:

1. **The batch path dropped four context blocks.** `bot_run` runs the batch
   executor. Its `_run_with_maf_agent` built the system message from the
   scope rule and the integrations only. The web run got four more:
   the org name, the Knowledge index, the memory and the number-system line
   of §13.10. A WhatsApp run got none of them. The fix calls the one builder
   of the web path, `_context_preamble_parts`.
2. **No line sent business figures to the CRM.** The persona's rule 1 sends
   a company question to `search_company` first. That search finds
   documents. The WhatsApp scope rule named tasks, projects and the calendar
   only. The fix adds `CRM_ROUTING_LINE` as the second line of the CRM facts
   block. The scope rule now names email and the CRM too. Only an org whose
   CRM holds answered facts gets the block. So the line never sends an org
   with no CRM to the CRM.

### 17.2 The parity table

| Element | Web chat | WhatsApp | Status |
|---|---|---|---|
| CRM reads and `org_facts` | Held | Held | Parity. Fenced |
| `crm_answer_question`, the reply to a CRM question | Held, for the card | Held on `CRM_ANSWER_FIRST_ORGS` only, for the text follow-up | Delivery. The form ships dark with CRM-Q33 |
| Core tools, specialists, `search_company`, memory tools | Held | Held | Parity. Fenced |
| CRM facts block and its routing line | In the prompt | In the prompt | Parity. The routing line is new |
| Org name, Knowledge index, number-system line | Per-turn context | Per-turn context | Fixed 2026-10-19. Fenced |
| House voice | Yes | Yes | Parity |
| Answer check (CRM-Q29) | Yes | Yes | Parity. The mode reads the held tools, never the channel |
| Model tier (`ai_route`) | Yes | Yes | Parity |
| Business rules and member preferences (CRM-Q33) | Through the CRM tools and the facts | The same | Parity |
| CRM-Q33 note "How I got this" | A stream event | `bot_run` adds it to the reply | Parity, in each form |
| CRM-Q33 follow-up question | A question card | Numbered text that the gateway matches (`text_asks`) | Delivery |
| Date and time line | None | None | Parity. Neither run carries one |
| Pre-read memory (Mem0, room, preferences, agent, org) | The chat route adds it | `bot_run` adds it, as the link's member. A room reads none | Parity. Built (WAC-P2, §17.5) |
| The org's MCP servers | Added to the run | Added to the run. A tool that needs a card is refused | Parity. Built (WAC-P3, §17.5) |
| Generative UI card | `emit_generative_ui` | `whatsapp_ui` PNG kinds, buttons, list and link | Delivery. Built (§12, §13) |
| Question or choice card | `ask_questions` | Buttons or a list, and a tap returns as text | Delivery. Built (§12.4) |
| Confirm card for a WhatsApp act | A card | Confirm and Cancel buttons that code builds | Delivery. Built (WAC-4, §14) |
| Confirm card after an untrusted answer | A card | Confirm and Cancel buttons that code builds, as a WAC-4 act | Delivery. Built (WAC-P4, §17.5) |
| Chart | A live chart | A PNG from the chart engine | Delivery. Built (§13.8) |
| Table | A card | A PNG, or a monospace block for a few short rows | Delivery. Built |
| Stat dashboard | A card | Stats tiles as a PNG | Delivery. Built (§13) |
| Report or deck | A PDF card | A PDF document | Delivery. Built (WAC-12, §15) |
| Another file (CSV, image, zip) | A download card | None | Open: WAC-P5 |
| A page of the app | A link | A link button to `app.metorite.com` | Delivery. Built |
| Todo panel | A panel | None. A long job sends a "working" line first | Delivery |
| Background run | Posts into the thread | None. One reply a message | Delivery |
| An upload (image, document) | `read_attachment` and `analyze_image` | The same two tools, for a photo or a document that the member sends, in an org on `WHATSAPP_BOT_FILES_ORGS`. A voice note needs no tool, because its words are the message | Built dark (FILES-5a, §20.2, and FILES-5b, §20.3) |

### 17.3 The open defects

WAC-P2, WAC-P3 and WAC-P4 closed on 2026-10-19 (§17.5).

| Id | Defect | Size |
|---|---|---|
| WAC-P5 | A file that is not a PDF has no WhatsApp form | M, measured 2026-10-19. Four parts: a `whatsapp_ui` file kind that the model fills, a MIME map that holds to the document types of the Cloud API, a guard against a CSV formula, and a page on `app.metorite.com` for an HTML file. The HTML page needs a stored file and a viewer route |

### 17.4 Acceptance (WAC-P1) and the fence

| # | Done when |
|---|---|
| P1 | A WhatsApp run of a CRM member holds `crm_aggregate`, `org_facts` and the CRM facts block with its routing line |
| P2 | A member with no CRM fact holds no `org_facts` and no block on either channel. An org with the `crm` skill off holds no CRM read on either channel |
| P3 | The tools of a WhatsApp run differ from a web run only by `WITHHELD_TOOLS` and `whatsapp_ui`. Each withheld tool has its form in `WHATSAPP_FORMS` |
| P4 | The prompts differ only by the UI directive, the output discipline block and the attachment rule. Each one belongs to a withheld tool |
| P5 | A WhatsApp turn carries each per-turn block of a web turn: the org name, the Knowledge index, the integrations and the number-system line |

Fence (R7): `tests/unit/test_wac_channel_parity.py`, rule
`wac-channel-parity`. A tool, a context block or a prompt line that reaches
one channel and not the other fails it. The exceptions are the delivery tools
of `WHATSAPP_FORMS` and the open defects of `KNOWN_GAPS`. A ratchet test fails
when a gap closes, so its entry and its row in §17.3 leave in the same change.

### 17.5 WAC-P2, WAC-P3 and WAC-P4 as built (2026-10-19)

**Owner directive, 2026-10-19:** "As much parity as possible between WhatsApp
chat and native Metorite chat, given the AG-UI differences." The ratchet now
works in both directions. A gap that closes fails until its entry leaves
`KNOWN_GAPS`. A gap that opens again fails until a person lists it again.
`KNOWN_GAPS` is empty.

**WAC-P2, the member's memory.**

- `gateway/memory_preread.py` is the ONE builder of the memory block. The
  web route (`routes/agent.py`) moved its code there unchanged, and calls it.
- `bot_run._memory_preread` calls it as the link's member, in the org that
  `run_message` bound from the link row. No field of the message reaches it.
- A shared room reads no memory at all. A fault reads no memory, and the
  turn still runs.
- The comment in `executor._run_with_maf_agent` now says that the memory
  block comes from the caller's `memory_context`.

**WAC-P3, the org's MCP servers.**

- `executor._assemble_batch_agents` takes a `_BatchMcp`, and calls
  `_inject_mcp_servers` with the same org stamp, access lookup and card rule
  as `run_agent_stream`. The `finally` of `_run_agent_inner` closes each
  server.
- Only a top-level run of a chat thread opens servers. A delegated run and a
  run with no chat open none, as on the stream path. A `no_egress` run
  (H-236) and a self-anneal retry open none.
- On WhatsApp, a read tool of the server runs. A tool that needs a card is
  refused (`_maf_mcp._card_refusal`), as before.

**WAC-P4, the Confirm after an untrusted answer.** The call parks as a WAC-4
act, and the member's Confirm button answers it.

1. **Ask.** In a marked thread, `_tool_injection._gate_injected_tool` asks
   `whatsapp_acts.answer_egress` before it asks the web card. In a WhatsApp
   run with writes on, the call parks, one act a run. The tool returns
   `EGRESS_PARKED_TEXT`, and the call reaches nothing.
   The member's summary comes from `egress.egress_call_view` (review P1-1).
   It shows the tool name first. Then it shows each recipient field (`to`,
   `cc`, `bcc`, `reply_to`), the subject and each attachment name, in full.
   Then it shows the other arguments, whole. Code sets this order, and the
   order of the model's arguments changes nothing. The view sits in one
   monospace block, and the block holds at most 1024 characters. When the
   whole call does not fit, nothing parks. Task 2126 (owner decision,
   2026-11-30): the view never cuts. The tool then tells the model to make
   a shorter call (`egress.EGRESS_CALL_TOO_LONG_TEXT`).
2. **The record.** The act is a row of `whatsapp_pending_acts`. Its tool name
   is `egress__<tool>`, and its card text is the JSON of the tool and ALL its
   arguments. The change adds no migration.
3. **Confirm.** `acts.settle` runs every WAC-4 check: the phone, the thread,
   the link row, the button message and the 10 minutes. The claim moves the
   row to `running`. Then `settle` gives `Approved`, and it runs no tool.
4. **The one yes.** `bot_run` runs the model again, inside
   `whatsapp_acts.approving`. The turn names the call and its arguments. The
   first call whose tool and arguments equal the act runs. A call with other
   arguments parks again, so the member sees its own summary.
   **The same call a second time (task 6852).** The approved call can come
   again in one run, for example after a rate limit. It parks again, and it does
   not run. The model reads `EGRESS_REPEAT_PARKED_TEXT`, which says that the first
   run can have gone through. The summary starts its detail with
   `EGRESS_REPEAT_NOTE`, so the member knows that Confirm runs the call again.
   When another act waits already, nothing parks, and the model reads
   `EGRESS_REPEAT_TEXT`. The rule is the same for a read and for a send.
5. **The close.** `acts.finish` closes the act `done` when the call ran, and
   `void` with `unused` when it did not. The yes closes with the run.

A run with no WhatsApp profile cannot use a yes. A batch run, a scheduled
run and a WhatsApp run with writes off still refuse, as before. The switch
is `WHATSAPP_ASSISTANT_WRITES` for the org. This change adds no flag.

**The mark is sticky, as on the web (review P1-2).** A WhatsApp run reads
the untrusted-answer mark exactly as a web run does, and the mark ends only
with its TTL. The first build ended the mark when its turn left the 20-turn
replay. A later reply can repeat what the email assistant said, so that end
let a steered call run with no Confirm. The cost of a sticky mark is one tap
for each egress call, and the call still works through the Confirm above.

**The web card uses the same view.** `_tool_injection._untrusted_answer_card`
builds its context with `egress.egress_call_view`, with the card's limit of
4000 characters. A call that does not fit whole gets no card, and it does not
run (task 2126).

**The CRM routing line, and the number system.**

- `CRM_ROUTING_LINE` names no org's words. "Circles" and "sites" were
  DEWiN's. `crm_routing_line` adds each org's own module names from its
  purpose facts, on the same line, at most 8.
- A new `user_settings` row holds the member in lower case, as the run reads
  it. A save changes an existing row in place, in any case. `READ_SQL` matches
  any case, and a row with a value wins.
- The stat tile writes its number with `numberFormat.groupedNumber`, in the
  member's system. `toLocaleString(undefined)` grouped by the browser's locale.

| Check | Fence |
|---|---|
| An egress call parks and reaches nothing. One Confirm runs that call once | `tests/unit/test_wac_untrusted_confirm.py` |
| A typed Confirm with no act, other arguments, a second call, a closed yes and a yes outside a WhatsApp run approve nothing | the same file, `wacp4-forged` |
| Another phone, another org, a stale tap and an expired act approve nothing | the same file, `wacp4-bound` |
| A room settles no act | the same file, `wacp4-room` |
| A batch run and a run with writes off still refuse | the same file, `wacp4-batch-refuses` |
| Every recipient, the subject and each attachment show first, on WhatsApp and on the web card. Key fields that do not fit ask no yes | the same file, `wacp4-view` |
| A mark whose turn left the replay still parks the call | the same file, `wacp4-mark-sticky` |
| The act and its claim hold on the real table under FORCE RLS (R8) | `tests/unit/test_wac_writes_r8.py` |
| The memory and the MCP servers reach a WhatsApp run | `tests/unit/test_wac_channel_parity.py` |
| Each org reads its own module names | `tests/unit/test_org_facts.py` |
| A mixed-case settings row reads and saves in place (R8) | `tests/unit/test_number_system_r8.py` |
| The stat tile groups by the member's system | `numberFormat.test.ts`, `reportView.test.ts` |

## 18. Amendment of 2026-10-24: email writes from WhatsApp, approved with a reply code (H-391)

**The owner's rule.** A channel changes delivery, never function (2026-10-10).
Before this change, each email write on WhatsApp answered "ask in the app".
The cause was `_NO_CARD_CHANNEL` in `agent-email-assistant/agents.py`. The
owner wants every email job to work from the chat (HANDOFF H-391).

This section amends §14.4. §14.4 kept every email card refused. Now the email
acts of 18.1 park, and a reply code approves them. Every other card stays as
§14.4 says.

### 18.1 Which acts

The email assistant's card of one of six tools parks
(`whatsapp_acts.EMAIL_ACTS`):

| Tool | The act |
|---|---|
| `manage_inbox` | Archive, label, move, read, star, trash or spam |
| `compose_reply` | A reply, with its reply form (§18 of the email plan) |
| `send_draft` | A send of a draft |
| `schedule_send` | A send of a draft at a later time |
| `forward_email` | A forward, with its files |
| `send_email` | A new mail |

A card parks only when the email assistant itself calls the tool. The agent
name comes from the run binding, never from input. Reads stay as they are.
Every other email card keeps `_NO_CARD_CHANNEL`, and so does a WhatsApp run
with writes off. That run has no reply path.

### 18.2 The design: park, summary, code

1. **Ask.** With writes on (§14.6), the card parks as a WAC-4 act does. Unlike
   §14.4, a card with tick-box rows parks, and so does a reply form. The
   stored card text holds each row and each field that the send uses
   (`whatsapp_acts.email_card_text`).
2. **The record.** One row in `whatsapp_pending_acts`, as §14.3 item 2 says.
   Migration 298 adds `confirm_code_hash` and `wrong_codes`. The first holds
   an HMAC-SHA256 of the code, keyed with `gateway_session_secret`, and never
   the code. NULL is a Confirm-button act, so §14 does not change.
   An empty or public secret makes no code and matches no code (task 3854).
   The member then reads `REPLY_CODE_NOT_MADE` when no code is made, or
   `REPLY_CODE_KEY` when Metorite cannot check a reply code.
3. **The summary.** `bot_run` sends one text with no buttons. It holds all
   that the card shows: the act, the mailbox and each person with a number.
   Each person has its class mark and its look-alike warning, if any. It also
   holds the subject and the whole text.
4. **Never cut.** A text longer than 4096 characters goes over parts, and
   each part shows "(2/3)". The split drops no character
   (`whatsapp_acts.code_summary_parts`). The code is in the last part only.
   That part names the act, so the code counts once Meta took it.
5. **The code.** Four symbols from `ABCDEFGHJKMNPQRSTUVWXYZ23456789`, from
   `secrets`. It works once, for 15 minutes after the summary went out.

### 18.3 The member's reply

`whatsapp_acts.parse_code_answer` reads the reply, and `acts._settle_code`
settles it before any run:

| Reply | Result |
|---|---|
| `YES 7K3Q` | Metorite approves the act with the lines that start ticked |
| `YES 7K3Q WITHOUT 2` | Metorite leaves out line 2 |
| `YES 7K3Q WITH 3` | Metorite adds line 3. A new address starts unticked, so it needs this |
| `NO` | The act closes as `cancelled` |
| A wrong code | Nothing. The act stays, and the reply says why. The fifth wrong code closes the act as `void` |
| `YES` with no code | Nothing. The act stays, and the reply says why |
| A quoted reply | Nothing. The act stays, and the reply says why |
| Extra words after `YES` | Nothing. The act stays, and the reply says why |
| A text that holds the code, such as a pasted summary | Nothing. The act stays |
| A forwarded message with a code | `inbound` refuses it before any run |
| A code after the expiry | The act closes as `expired` |
| A code from another phone | Nothing. No act waits for that phone |
| A reused code | Nothing. The claim moved the act from `pending` |
| Any other message | The act closes as `void`, and the message runs as normal |

**Only the member's phone.** `_live_act` reads the act of the sender's
`wa_id`, which Meta's signed webhook names. The message body names no phone.
The link row must still be current, as §14.5 says.

**The numbers.** A number must name a line of the summary. No number may be
in both lists, and the act must keep one To line. A card with no list takes
no number. The reply then says to approve the card as shown, or to ask for
the change.

### 18.4 The approval

`settle` claims the act and gives `Approved` of kind `email`, with the
numbers. `bot_run` runs the model again inside `whatsapp_acts.approving_email`.
The turn names the tool and its stored arguments. The member's text is not in
it, because code already applied the numbers.

1. **One call gets the yes.** The FIRST email call that matches gets it.
   The email assistant must make it, with the stored tool and exactly the
   stored arguments. Its card text must also equal the stored text. The text
   alone does not bind the call, because a card shows 20 messages and a
   count (review P1). Any other call parks again, so the member sees its own
   summary and a new code.
2. **A plain card** gets True, and the tool acts as it does on the web.
3. **A held send card** (§21 of the email plan) gets a `RowsAnswer`. It holds
   the rows that start ticked, minus WITHOUT, plus WITH.
4. **A reply form** gets a `ReplyAnswer` with the people that the member kept.
5. **The record.** For items 3 and 4, the approval records the answer with
   `reply_card.record_reply_answer`, as respond-input does for a web card. The
   key holds the thread, the card id and the member of the link row. The act
   route then takes it once and sends exactly the recorded rows.
6. **A failed record is no approval.** Nothing is sent.

**The reply text stays the same.** Before its card, `compose_reply` pins its
text and its Reply or Reply all choice (`whatsapp_acts.pin_arguments`). The
approval run then sends that text, and the server writes no new one. A reply
with no text does not park.

**One act at a time.** A second email card in the same run gets
`EMAIL_WAITING_TEXT`, and the tool writes nothing.

**One yes, one run of the act (task 6849).** After the approval run used the yes, the
model can make the same call again, for example in the retry after a rate limit. That
call gets `EMAIL_REPEAT_TEXT` from the injection seam, before the tool starts. It does not
run, and it asks for no second code. The text
does not say if the mail went out, because the retry can lose the first result. A
different email in the same run still asks for its own code.

### 18.5 What did not change

- `WHATSAPP_ASSISTANT_WRITES` still turns this on, per org (§14.6). It is
  default OFF. Turning it on for an org is the owner's act (WAC-9).
- `EMAIL_HELD_CARD_SEND` still decides whether a held chat gets the held send
  card. The owner flips it (§21.8 of the email plan).
- §21 holds in a held chat. A new address starts unticked. The gateway refuses a Bcc to a new
  address when it builds the card, and it flags a look-alike.
- The Projects acts of §14 keep their Confirm and Cancel buttons.

### 18.6 Known limits

1. **A plain send card has no list.** In a chat that read no outside mail,
   `send_email`, `forward_email`, `send_draft` and `schedule_send` show a plain
   card. Its people are in the text, with no numbers. The member approves it
   as shown, or replies NO and asks for the change.
2. **The approval runs the model again.** The model can make another call, or
   none. Then no card gets the yes, and the act closes as `void` with `unused`.
   The WAC-P4 Confirm has the same limit.
3. **A card that changed asks again.** An approval run can build another
   card, for example when the draft changed. That card parks with a new code.
4. **The thread keeps the summary.** No model runs while the act waits,
   because any other message voids the act first.
5. **A card that the gate cuts does not park.** `request_confirmation` cuts
   a long title, detail or context. Such a card would show less than the act
   sends, so it does not park, and the tool answers `EMAIL_TOO_LONG_TEXT`.

### 18.7 Acceptance and fences (H-391)

| # | Check | Fence |
|---|---|---|
| E1 | An archive, a reply and a held send park, and write nothing | `tests/unit/test_wac_email_confirm.py` |
| E2 | The summary holds each person with a number and a mark, the subject and the whole text. A long text splits and is never cut. The code is in the last part only | the same file, `h391-summary-whole` |
| E3 | The right code from this phone approves. A wrong, expired or reused code, a quoted reply, a pasted summary and another phone do nothing | the same file, `h391-code-bound` |
| E4 | WITHOUT drops a line. A new address gets nothing unless WITH names it | the same file, `h391-drop-and-include` |
| E5 | An approval sends exactly the recorded rows, through the act route of the web card | the same file, `h391-sends-the-record` |
| E6 | The code record holds on the real table under FORCE RLS. The migration runs twice with no change (R8) | `tests/unit/test_wac_email_confirm_r8.py` |
| E7 | The recorded answer is the answer that the act route takes, once, on a real Redis (R8) | the same file |

---

## 19. Amendment of 2026-11-09: Mira in team channels (CH-TEAM)

> **Amended 2026-11-30 by D241.5, D241.6, D241.11, D241.13 and D241.15 (owner).** Teams is planned beside Slack, and that supersedes the answer to Q-CHT-6. The admin's channel policy decides what Mira posts in a group. Among mapped members, it replaces the participant test of CH-TEAM-1 for posts.

> - The policy names only what the bound `group:<slug>` can read. A part that goes 1:1 passes the asker's own read.
> - The named tool list of CH-TEAM-1 and its rule against aggregates, snippets and search stay.
> - A participant who maps to no member pauses the posts until an admin acts. So CH-TEAM-1 done-when 2 stays true.
> - A write still runs with the asker's own rights, and a restricted field never posts.

> - D241.11 amends CH-TEAM-4 items 4 and 5. The bot keeps the messages of a bound group as channel events, for a period that the admin sets.
> - D241.15 adds one internal trial of an unofficial client, as a transport into this seam, for the team of Hathi Labs only. It reuses nothing of the retired whatsmeow bridge.
> - D272 (2026-12-12) lets an admin of every org connect a number from the app, to keep the messages of picked groups (`team_chats.md` §7.12). In a group, that link only listens. A post and a tag answer on that transport stay for Hathi Labs only.
> - D286 (2026-12-29) lets that number also write to its own team: the nudges of Reach, and basic answers to a linked member (`team_chats.md` §7.12.8). It adds no post to a group.
> - An "Amended by D241" line under the done-whens of CH-TEAM-1, CH-TEAM-2, CH-TEAM-4 and CH-TEAM-6 names each change.

> `front_office_apps.md` §2.7 holds the rules and their tests. FO-43 rewrites this section, and it brings §19.2 fact 6 up to date.

**Status: CH-TEAM-1a BUILT (2026-12-04, task 2442). FO-43b BUILT (2026-12-07, task 5512). CH-TEAM-1b BUILT (2026-12-10, task 5124), dark behind `TEAM_CHANNELS_ORGS`.**

**Status of CH-TEAM-2: CH-TEAM-2b MERGED (PR 4475, `e1cf81028d`, task 6008, migration 784), dark. CH-TEAM-2c BUILT on branch `ch-team-2c` (2026-12-13, task 6009, migration 785), dark. CH-TEAM-2d-1 BUILT on branch `ch-team-2d` (2026-12-14, task 6314, no migration), dark. CH-TEAM-2d-2 BUILT on branch `ch-team-2d2` (2026-12-14, task 6327, migration 791), dark, and CH-TEAM-2e BUILT on branch `ch-team-2e` (task 6332). The rest is SPEC.**

Migration 647 holds `team_channels` and `team_channel_participants`. `gateway/team_channels/` resolves a channel and computes its audience. The fences are `tests/unit/test_team_channel_audience.py`, `tests/unit/test_team_channel_policy_r8.py` and `tests/unit/test_team_channel_read_scope_r8.py`.

The owner chose this theme on 2026-11-08 on task 2348: "Plan 4 and 2 first, then 6 and 8". It is theme 2 of the coverage check of the user stories under task 2258. Metorite: epic task 2431 in the WhatsApp project. Verified against code on 2026-11-09 at `main` `0c5118d4c`.

**Stories.** 1761 is a daily standup that Metorite posts to the team channel. 1749 is Metorite as a contributor in WhatsApp, email and Slack.

**The scope grows here.** This section widens this spec from one WhatsApp chat to team channels: a WhatsApp group, an email address and, later, Slack. The rest of the spec does not change.

⚠️ **D115 still binds.** The WhatsApp work stays frozen, except brief task 8 (D122.3). The owner lifted D115 for the build of CH-TEAM-4, dark (Q-CHT-2, 2026-11-08). CH-TEAM-1, CH-TEAM-2 with the email adapter, CH-TEAM-3 and CH-TEAM-5 need no WhatsApp change.

### 19.1 The answer

- A team channel is one record: a WhatsApp group, a list of member addresses or, later, a Slack channel. It belongs to one org (CH-TEAM-1).
- Before Mira posts to a team channel, one check reads the message. The admin's channel policy decides what she posts, inside the read of the bound `group:<slug>` (D241.6, FO-43). A write runs with the asker's own rights, and a restricted field (C9) never posts.
- A workflow step, `channel.post`, posts to a team channel after the workflow owner approves the exact post (CH-TEAM-2).
- The daily standup is a workflow template on that step (CH-TEAM-3).
- In a WhatsApp group, a linked member tags Mira, and she answers inside the audience check (CH-TEAM-4).
- Metorite's own number is the bot number of this spec (D-WAC-1). Its email address is a shared mailbox that the org names (CH-TEAM-5).
- Slack follows as a connector with the same rules (CH-TEAM-6).

### 19.1a Scope and non-goals (FO-43a, 2026-12-06)

FO-43a (task 4448) wrote the channel policy of D241.6 into this section. It is a spec change, and it builds nothing. Verified against code on 2026-12-06 at `main` `6bbaf543e5`. The parts of CH-TEAM-1a are on the branch `ch-team-1` (task 2442), not merged on that date.

**In scope.** The read rule of a channel run, the send check and the policy store. Also the run-time guards of `front_office_apps.md` §2.7 rules 1 to 4a and 7. The slices are CH-TEAM-1b, FO-43b and FO-43c (§19.3).

**Non-goals (D-CHT-6).**

- CH-TEAM-1b adds no route and no UI.
- FO-43b adds no UI. Its admin API is the one surface. FO-71b part 5 (task 6753) builds the page for a linked WhatsApp group. No slice owns the page of another channel yet.
- No slice of this section sends a live message to a real person. CH-TEAM-2 owns the first live send, and it is an OWNER-GATE.
- No slice flips a flag. `TEAM_CHANNELS_ORGS` stays off until the owner approves the flip (CLAUDE.md §4, D218).
- No slice starts a 1:1 turn by itself (D-CHT-5).
- No slice adds a third visibility axis. The policy is a ceiling inside the grant model of D12 (`front_office_apps.md` §2.7).
- No tool that gives an aggregate, a snippet or a search joins `CHANNEL_RUN_TOOLS` (limit (c) of §2.7).

### 19.1b The decisions of FO-43a (D-CHT-1 to D-CHT-6)

The Opus audit of task 4448 (2026-12-04, GO-NARROWED) proposed these decisions. The owner answered Q1 and Q2 of that task on 2026-12-04. These are decisions of this spec, as D-WAC-1 to D-WAC-5 are (§10).

- **D-CHT-1. No interim read rule.** CH-TEAM-1b does not dispatch before FO-43b merges. The order is CH-TEAM-1a, then FO-43b, then CH-TEAM-1b. One function, `channel_read_scope`, holds the read rule. No other code decides what a channel run may read.
- **D-CHT-2. A channel read runs as the asker** (owner, answer `7e05d5fd`). A tag run reads with the asker's own read, cut down to the policy and to the read of the bound group. A workflow post has no asker. It reads as the `run_as` member of the workflow, with the same two cuts. A channel read never calls `resolve_session_access` (`packages/acb_auth/acb_auth/access.py`). That function falls back to the actor's own access when a lookup fails. This amends `front_office_apps.md` §2.7 rule 3 for a tag run, where the rule names the `run_as` member of the bot.
- **D-CHT-3. The send check reads each typed reference again.** A typed reference is a record id that a channel tool returned in this run, with its kind. A Metorite record URL in the text is a typed reference too. A «name» pill holds no id today, so the check counts only these two kinds. At send time, `channel_read_scope` reads each reference again. A reference that fails comes out of the message.
- **D-CHT-4. A count in a list tool is an aggregate.** In a channel run, a listed tool removes its total, or counts again over the rows that pass the filter. Today `crm_list_records` prints "{total} match" (`packages/acb_skills/acb_skills/crm_tools.py`). The Projects `list_tasks` prints "{total} total" (`apps/skills/skill-projects/skill_projects/reads.py`).
- **D-CHT-5. The 1:1 hand-off sends a reference with no content.** A part outside the policy goes to the asker in the 1:1 chat as a link to the record, with no title and no field. The asker's own 1:1 turn then reads it with the asker's rights (`front_office_apps.md` §2.7 rule 3b). The system starts no 1:1 turn, because only the owner writes `HEADLESS_TURN_ORGS` (`packages/acb_common/acb_common/env_guard.py`).
- **D-CHT-6. The non-goals** of §19.1a.

**The rule of the bound group (owner, answer `d3653868`).** D271 replaced this answer for a READ on 2026-12-10: only the people that the admin names read the messages of a channel (`team_chats.md` §4). `data:org:read` does not widen that read. The bound group still decides a POST.

**The read of the bound group.** Rule 2 of `front_office_apps.md` §2.7 names "what the bound `group:<slug>` can read". This spec defines it in two parts:

- **Projects.** The rows that this `Visibility` admits: `unrestricted=False`, `email=""`, `groups=("group:<slug>",)` and the channel's org. `Visibility` is in `apps/services/gateway/gateway/routes/projects/core.py`. `unrestricted` is always false, so `data:org:read` of one member never widens the group.
- **CRM.** The group reads the CRM only when the CRM access setting of the org admits the group. That is `everyone`, or `groups` with the slug in `access_groups`. The rule is the one that `require_crm_access` applies (`apps/services/gateway/gateway/routes/crm/access.py`). The default, `admins`, admits no group.

**The helper.** One function gives this read: `bound_group_read` in `gateway/team_channels/group_read.py`. FO-43b builds it and uses it at save. CH-TEAM-1b reuses it in `channel_read_scope`. No second copy of the read exists.

### 19.2 What Meta allows in a group (read on 2026-11-09)

These facts come from Meta's Groups API pages. Each quote was read again on 2026-11-09 for the spec audit, and each one is confirmed. The sources are at the end of this section.

1. **Only an Official Business Account (OBA) can use the Groups API.** Quote: "The Groups API is now open to all businesses with an Official Business Account (OBA)." Also: "Groups are not available for WhatsApp Business app phone numbers and phone numbers onboarded to Multi-solution Conversations."
2. **The business number makes the group, and it is the admin. A person joins only through an invite link.** Quotes: "Groups are an invite-only experience where participants join using a group invite link you send them." "Since you cannot manually add participants to the group," the business sends the link. "The business phone number used to create the group is always added to the group as the creator and admin."
3. **A group holds 8 participants at most.** Quote: "Max group participants: 8". Also: "Max groups you can create: 10,000 per business number".
4. **A group message is text, media, or a text or media template.** The overview lists these "Non-supported message types": "Calling", "Disappearing messages", "View-once", "Auth", "Commerce messages" and "Interactive messages". On WhatsApp, buttons and lists are interactive messages.
5. **The `messages` webhook fires when "A WhatsApp user or a business sends a message to a group."** Quote: "The `message` object includes a `group_id` field to indicate this is a group message." `from` is "Omitted if the user has adopted a username and their phone number is unavailable." The page says: "Use `user_id` and `from_user_id` to identify the participant who sent the message."
6. **A group message has a price for each message.** Quote: "The Groups API uses per-message pricing."
7. **Joins and leaves send a webhook.** Quotes: "A `group_participants_update` webhook is triggered when a WhatsApp user joins a group with an invite link". "This webhook is sent when a group participant leaves the group." The fields include `added_participants` and `removed_participants`.

**Not confirmed.** The Meta pages do not say these things:

- Does the webhook carry every message of the group, or only some?
- Does a message carry data about an @-mention?
- Can the business join a group that a person made?
- Does the 24-hour window apply to a group?

**What follows from the facts.**

- Mira cannot join a team group that a person made. A team that wants Mira in a group uses a group that Metorite makes, with 8 people at most.
- A Confirm button cannot run in a group. Each approval goes to the asker in the 1:1 chat with the bot (§14, §18), or to a card in the web app.
- The link table keys a phone (§5.3). A sender with a username has no phone in the webhook. So a link must also keep the `from_user_id` of the phone.
- The AI-provider rule of Meta (§2.3) binds in a group too. Mira answers about the org's work only (D-WAC-5).
- D122.2 binds. Metorite uses no linked-device reader, so no unofficial path reads a group that a person made.

**Sources.**

- Groups API: https://developers.facebook.com/documentation/business-messaging/whatsapp/groups/
- Groups reference: https://developers.facebook.com/documentation/business-messaging/whatsapp/groups/reference
- Group messaging: https://developers.facebook.com/documentation/business-messaging/whatsapp/groups/groups-messaging
- Group webhooks: https://developers.facebook.com/documentation/business-messaging/whatsapp/groups/webhooks
- The group message webhook: https://developers.facebook.com/documentation/business-messaging/whatsapp/webhooks/reference/messages/group
- Slack `app_mention`: https://docs.slack.dev/reference/events/app_mention

### 19.3 The slices

Each slice ships dark behind `TEAM_CHANNELS_ORGS`, off by default. FO-71b has a flag of its own, `TEAM_CHATS_REPLY_ORGS`. The name of the flag is a working default. The verification commands of §8 bind each slice, with the fence that the slice names.

| Id | Task | What | Tier | Gate | Depends on | Fence |
|---|---|---|---|---|---|---|
| **CH-TEAM-1** | 2442 | The team channel and the audience check | HIGH | AGENT-SAFE. No overlap with `wa_chats`, the member links or the O6 point `channels` (see the row) | Nothing | `tests/unit/test_team_channel_audience.py` (CH-TEAM-1a built, 2026-12-04. CH-TEAM-1b built, 2026-12-10) |
| **CH-TEAM-2** | 2443 | Post to a team channel: the step `channel.post` | HIGH | AGENT-SAFE build. **OWNER-GATE** for the first live send of each adapter to real people (CLAUDE.md §3a rule 3) | CH-TEAM-1. The email adapter needs a sending mailbox (task 733 for a shared one) | Five slices, in the rows CH-TEAM-2a, CH-TEAM-2b, CH-TEAM-2c, CH-TEAM-2d-1 and CH-TEAM-2d-2 |
| **CH-TEAM-3** | 2444 (3a 6434, 3b 6435, 3c-1 6436, 3c-2 6495, 3d 6437) | The daily standup and other group digests | HIGH (audit 2026-12-22) | AGENT-SAFE. Q-CHT-5 answered (2026-11-08). The owner answered the two questions of 3b (answer 5bdbbf8a, 2026-12-22) | CH-TEAM-2 (merged) | `tests/unit/test_team_digest.py` (planned) |
| **CH-TEAM-4** | 2445 | Mira in a WhatsApp group | HIGH | Unblocked by the answers to Q-CHT-2 (both halves) and Q-CHT-1 (half B), 2026-11-08. AGENT-SAFE to build. **OWNER-GATE** for the OBA, the live number (WAC-0) and a live group | CH-TEAM-1, WAC-8. Half B: CH-TEAM-2 | `tests/unit/test_wac_group_tag.py` (planned) |
| **CH-TEAM-5** | 2446 | Metorite's own number and Mira's email address | HIGH | Unblocked by the answer to Q-CHT-4 (2026-11-08). AGENT-SAFE build. **Do not dispatch before PR 1999 merges.** **OWNER-GATE** for the OBA and a live address | CH-TEAM-1, task 733 (SM-3 to SM-9), `ai_studio.md` O17 (task 2421), Q-CHT-4 | `tests/unit/test_mira_inbound_address.py` (planned) |
| **CH-TEAM-6** | 2447 | Slack, later | HIGH | Unblocked by the answer to Q-CHT-6 (2026-11-08). AGENT-SAFE build. **OWNER-GATE** for the Slack app and its secrets | CH-TEAM-1, CH-TEAM-2, Q-CHT-6 | `tests/unit/test_slack_connector.py` (planned) |
| **CH-TEAM-1b** | 5124 | The read rule `channel_read_scope`, the named tool list and the send check. | HIGH. | AGENT-SAFE. Do not dispatch before FO-43b merges (D-CHT-1). | CH-TEAM-1a (task 2442, merged as 23e9c5e518), FO-43b. | `tests/unit/test_team_channel_audience.py` and `tests/unit/test_team_channel_read_scope_r8.py` (built 2026-12-10, dark). |
| **FO-43b** | 5512 | The policy store `team_channel_policies`, its admin API, the helper `bound_group_read` and the channel case of `assert_group_rule_gate`. Rules 1 and 2 of `front_office_apps.md` §2.7. | HIGH. | AGENT-SAFE. No UI. | CH-TEAM-1a (task 2442, merged as 23e9c5e518). | `tests/unit/test_team_channel_policy_r8.py` (built 2026-12-07, dark). |
| **CH-TEAM-2a** | 6007 | The email adapter at the seam: one mail from the reader's private mailbox to the member addresses. `deliver_checked` carries the sender. | HIGH. | AGENT-SAFE. No migration. A fake provider only. | CH-TEAM-1b. | `tests/unit/test_team_channel_email_adapter_r8.py` (planned). |
| **CH-TEAM-2b** | 6008 | The step `channel.post` at Ask each run: the owner park, the post ledger, the cap, the pause, the palette gate and the text rule. | HIGH. | AGENT-SAFE. A migration. | CH-TEAM-2a. | `tests/unit/test_workflow_channel_post.py` and `tests/unit/test_workflow_channel_post_r8.py` (merged in PR 4475, `e1cf81028d`, dark, migration 784). |
| **CH-TEAM-2c** | 6009 | The climb to Act and report: the stored level and a route to move it (D131.3, D131.6, D131.8). | HIGH. | AGENT-SAFE. A migration. The owner answered Q2 (answer 6f9fc986, 2026-12-13): the route only, with no UI now. | CH-TEAM-2b, Q2. | `tests/unit/test_workflow_channel_post_ladder.py` and `tests/unit/test_workflow_channel_post_ladder_r8.py` (built 2026-12-13 on branch `ch-team-2c`, dark, migration 785). |
| **CH-TEAM-2d-1** | 6314 | Rung 1 of 2d. The chat tool `studio_workflow_post_level` that moves the level, with one card for an up-move, and the read `GET /workflows/{id}/channel-posts/{step}` that the card shows. | HIGH. | AGENT-SAFE. No migration. | CH-TEAM-2c. | `tests/unit/test_studio_workflow_level_tool.py` and `tests/unit/test_studio_workflow_level_tool_r8.py` (built 2026-12-14 on branch `ch-team-2d`, dark). |
| **CH-TEAM-2d-2** | 6327 | Rung 2 of 2d. Mira's offer of the next level after five approved runs in a row with no edit. | HIGH. | AGENT-SAFE. A migration (`team_channel_posts.offered_at`). | CH-TEAM-2d-1. | `tests/unit/test_workflow_channel_post_offer.py` and `tests/unit/test_workflow_channel_post_offer_r8.py` (built 2026-12-14 on branch `ch-team-2d2`, dark, migration 791). |
| **CH-TEAM-3a** | 6434 | BUILT (2026-12-22, branch `ch-team-3a`), dark, no migration. The body of a team digest: `team_digest_body(db, scope, people, day)`, cut by `channel_read_scope`, and the key `team_digest_line_off` of `my_day_prefs`. | HIGH (visibility). | AGENT-SAFE. No caller. | CH-TEAM-1b, the team pulse T1. | `tests/unit/test_team_digest.py`, `tests/unit/test_team_digest_r8.py` and `tests/unit/test_my_day_prefs.py`. |
| **CH-TEAM-3b** | 6435 | BUILT (2026-12-22, branch `ch-team-3b`), dark, no migration. `channel_post` takes `"digest": "standup"`. The step computes the text at each run with `digest.standup_post`: the org's local date, the working-day gate, and one line for each active member of the bound group. The park binds the exact text, and Act and report reports it. | HIGH (a send to a group, member data). | AGENT-SAFE. The owner answered the two questions (answer 5bdbbf8a, 2026-12-22). | CH-TEAM-3a, CH-TEAM-2f. | `tests/unit/test_workflow_channel_post_digest.py`, `tests/unit/test_workflow_channel_post_digest_r8.py`. |
| **CH-TEAM-3d** | 6437 | BUILT (2026-12-22, branch `ch-team-3d`), dark, migration 795. The ledger keeps the text of a computed post, so the sweep of CH-TEAM-2f shows the exact text after a stop between the send and the report of CH-TEAM-2e. | HIGH. A migration. | AGENT-SAFE. | CH-TEAM-3b. | `tests/unit/test_workflow_channel_post_report_sweep.py`, `tests/unit/test_workflow_channel_post_report_sweep_r8.py`. |
| **CH-TEAM-3e** | 6450 | BUILT (2026-12-25, branch `ch-team-3e`), dark, no migration. The sweep of CH-TEAM-2f sets `digest_text` to NULL on each row older than its lookback (`posts.clear_stale_texts`). A follow-up of the review of PR 4741. | HIGH. Member data retention. | AGENT-SAFE. | CH-TEAM-3d. | `tests/unit/test_workflow_channel_post_report_sweep.py`, `tests/unit/test_workflow_channel_post_report_sweep_r8.py`. |
| **FO-43c** | 5513 | The run-time guards at the seam: rules 3b and 7 of `front_office_apps.md` §2.7, and the fence of the defaults. | HIGH. | AGENT-SAFE. No live send. | CH-TEAM-1b, FO-43b. | `tests/unit/test_team_channel_private_part_r8.py`, `tests/unit/test_team_channel_outsider_pause_r8.py` and `tests/unit/test_team_channel_write_as_asker_r8.py` (built 2026-12-10, dark). |
| **FO-43c-2** | 6067 | Rule 3a: a write that a tag asks for runs with the asker's own rights. The owner chose the park (answer 364a50ac, 2026-12-11). The slice splits into FO-43c-2a and FO-43c-2b. | HIGH. | AGENT-SAFE build, dark. HIGH. | FO-43c. | `tests/unit/test_team_channel_write_as_asker_r8.py` (the write half, planned). |
| **FO-43c-2a** | 6099 | BUILT (2026-12-11), dark, migration 725. The policy action `create_task`, the gated tool, the park as a My Day decision of the asker, and the act ledger. Done-whens 1, 2, 3, 6 and 7. | HIGH. A migration. | AGENT-SAFE build, dark. HIGH. The flip of `TEAM_CHANNELS_ORGS` and `DECISIONS_ORGS` stays owner-gated. | FO-43c. | `tests/unit/test_team_channel_write_as_asker_r8.py`, `tests/unit/test_team_channel_policy_r8.py`, `tests/unit/test_team_channel_structure.py`, `tests/unit/test_tenant_coverage.py` and `tests/unit/test_auto_park.py`. |
| **FO-43c-2b** | 6100 | BUILT (2026-12-11), dark, no migration. The settle as the asker: the one task, and the refusals. Done-whens 4 and 5. | HIGH. | AGENT-SAFE build, dark. HIGH. The flip stays owner-gated. | FO-43c-2a. | `tests/unit/test_team_channel_write_as_asker_r8.py`, `tests/unit/test_team_channel_structure.py` and `tests/unit/test_auto_park.py`. |
| **FO-43c-3** | 6068 | Rule 4: a restricted field never posts. | HIGH. | AGENT-SAFE. | FO-43c, C9 (FO-8, task 1417). | `tests/unit/test_team_channel_restricted_field.py` (planned). |

#### CH-TEAM-1. The team channel and the audience check (task 2442)

**Status: CH-TEAM-1a BUILT (2026-12-04). CH-TEAM-1b BUILT (2026-12-10, task 5124), dark.**

- Migration 647 adds `team_channels` and `team_channel_participants`. Each table has FORCE RLS. One provider id binds one org only.
- `gateway/team_channels/` resolves a channel in the bound org. It adds and removes participants, and each change raises `participants_version`.
- `channel_audience` maps each participant to an active member at read time. One outsider pauses the channel, and the allowed set is then empty.
- CH-TEAM-1a adds no route, no flag and no provider call. So nothing reaches it yet, and it needs no flag.
- The fence is `tests/unit/test_team_channel_audience.py` (R8 and hermetic).
- Two gaps stay open. A `wa_user_id` participant maps to no member, because `whatsapp_member_links` has no user id column. So that participant is an outsider, and the channel pauses. The kind CHECK also allows `teams`, for FO-71 and `front_office_apps.md` §2.7 rule 1.

**Gate.** AGENT-SAFE. **HIGH tier**: privacy, identity and a migration. R5 and R6 bind. The migration takes the next free number at build time (R1).

**The record.** One tenant-scoped table, named at build time, holds each team channel:

- The org, and the kind: `whatsapp_group`, `email` or `slack`.
- The provider id: a `group_id`, a Slack channel id, or none for email.
- A title, the member who made it, and its state.

**No overlap.** The table does not overlap the WhatsApp tables that exist, or a planned point:

- `wa_chats` (migration 102) holds the chats of a member's own business number (WS-20), and each row needs a `wa_accounts` row. The bot number is no `wa_accounts` row (D-WAC-1), so a bot group is never a `wa_chats` row.
- `whatsapp_member_links` (migration 235) holds the member links. The table reads them and copies none of them.
- The planned O6 point `channels` of WS-PKG lets a package claim an org number and a keyword for people outside the org. A team channel claims no number, and it serves members.

**The participants.**

- **WhatsApp.** The people who joined through the invite link. The group-info call and the join events give the list.
- **Email.** The member addresses that the channel names. An email channel never holds a list address, because Metorite cannot see who reads a list.
- **Slack.** The members of the Slack channel.

A participant maps to a member through the link table (a phone or a `from_user_id`), a member email, or the email of a Slack profile. A participant who maps to no member of the channel's org is an **outsider**.

**Fresh participants.**

- WhatsApp sends `group_participants_update` when a person joins through the link or leaves (§19.2, fact 7). Each event updates the list at once.
- Slack sends join and leave events of its own. Read their names at build time.
- An email channel changes only when its maker edits it.
- The send check reads the list at send time, not at the start of the run. When the list changed during the run, the run checks the whole reply again against the new list before it sends.

**The channel check (rewritten by FO-43a, 2026-12-06, D241.6).** The admin's channel policy decides what Mira posts (`front_office_apps.md` §2.7). The participant test of the first draft is gone. The check has two halves, and nothing can skip either one. One function, `channel_read_scope`, holds the read rule for both halves (D-CHT-1).

**The read rule.** `channel_read_scope` takes the channel and the reader, and it gives the records that a channel run may read. A record passes only when all four are true:

- The reader can open the record with the reader's own read. The reader is the asker of a tag run, or the `run_as` member of a workflow post (D-CHT-2).
- The bound `group:<slug>` can read the record (§19.1b, "The read of the bound group").
- The policy of the channel names the project, the app, the record kind and each field (FO-43b).
- The channel is not paused. `channel_audience` pauses it for an archived channel or for one outsider (CH-TEAM-1a).

A channel with no policy row reads nothing. No interim rule exists (D-CHT-1).

1. **On read: a named list of tools.** A run for a team channel may call only the tools in one named list in code, `CHANNEL_RUN_TOOLS`. Each listed tool returns rows, and each row is one record with its id. Each row passes `channel_read_scope`, and a row that fails comes out. Every other tool returns an error that names the channel rule, and no data. The run withholds and refuses the other tools through the one seam of `packages/acb_skills/acb_skills/tool_guard.py` (`WithholdTools` and `RefuseTools`).
   - **The first list:** `crm_get_record`, `crm_list_records`, `crm_deal_contacts`, the Projects `list_tasks`, and `read_earlier_group_messages` (D250, FO-74). The audit of a slice may add a tool only when its output is one record for each row.
   - **Counts (D-CHT-4).** A listed tool that prints a total removes it, or counts again over the rows that pass. This binds `crm_list_records` ("{total} match") and `list_tasks` ("{total} total").
   - **Never on the list:** a tool that gives an aggregate or a count, such as `crm_aggregate`, `crm_report` or `crm_stage_dwell`. A tool that gives a snippet or a retrieval passage, such as `crm_search_notes` or `search_company`. A tool that reads the text of a file. A context block, such as `crm_facts_block_for_run`. Mira could repeat their content in her own words, and no filter for each record can stop that.
   - So the model never sees a record outside the policy and the read of the bound group.
2. **On send (D-CHT-3).** Before a send, the check reads each typed reference of the message again through `channel_read_scope`. A typed reference is a record id that a channel tool returned in this run. A Metorite record URL in the text is one too. A reference that fails comes out of the message. The check also compares `participants_version` with its value at the start of the run. When the list changed, the check reads the audience again, and a new outsider pauses the post.
3. **The private part (FO-43c, rule 3b, D-CHT-5).** When the send check removes a part, the asker gets it in the 1:1 chat as a bare link. It goes only when the asker can open the record alone. Else the bot says that it cannot share it. The channel run never reads that part.

**The run.** A run for a team channel acts as the asker (D-CHT-2). It never gets these things of the asker:

- Personal memory and profile facts.
- Private mail.
- The history of the asker's 1:1 thread with the bot.

**The adapters.** One registry in `gateway/team_channels/` holds each channel adapter. Each send goes through the send check, and an adapter has no other path out. CH-TEAM-1b builds the registry with no real adapter. CH-TEAM-2 adds the email adapter, CH-TEAM-4 the WhatsApp adapter, and CH-TEAM-6 the Slack adapter.

**Done when.** FO-43a rewrote this list against the policy of D241.6. The column "Slice" names the slice that proves each item.

| # | Done when | Slice |
|---|---|---|
| 1 | A channel binds `group:sales`, and its policy leaves out the deal Atlas. Asha's run names Atlas, and the message goes out without it. The channel run never read Atlas. | CH-TEAM-1b. |
| 1h | Asha can open Atlas alone, so she gets a link to Atlas in her 1:1 chat, with no title and no field. When she cannot open it, the bot says that it cannot share it. No 1:1 turn starts. | FO-43c (rule 3b). |
| 2 | A channel with an outsider shares no record at all. `channel_audience` pauses it, and `channel_read_scope` then gives no record. | CH-TEAM-1a proved the pause (`test_a2_one_unlinked_phone_pauses_the_channel`). CH-TEAM-1b proves the empty read. |
| 3 | A thread from a private mailbox never reaches a channel. | CH-TEAM-1b. |
| 4 | A tool result in a channel run holds no record that `channel_read_scope` refuses. That covers a record outside the policy, a record that the bound group cannot read, and a record that the reader cannot open. | CH-TEAM-1b, R8. |
| 5 | A channel of another org never resolves (R5, R8). | CH-TEAM-1a proved it (`test_a1_a_channel_of_another_org_never_resolves`). |
| 6 | A structural test plants a fake adapter in the registry. The test fails when the fake sends without the send check. | CH-TEAM-1b. |
| 7 | In a channel run, `crm_aggregate` returns no data, and `crm_search_notes` returns no snippet. Each one returns the channel error. | CH-TEAM-1b. |
| 8 | A test fails when a tool joins `CHANNEL_RUN_TOOLS` without a test of its filter for each row. | CH-TEAM-1b. |
| 9 | A participant joins while a run works. The send check sees the new `participants_version`. A new participant who maps to no member pauses the post. | CH-TEAM-1a proved the version raise (`test_a4_each_add_and_remove_raises_the_version`). CH-TEAM-1b proves the send check. |
| 10 | A channel run holds no line of the asker's 1:1 thread with the bot. | CH-TEAM-1b. |
| 11 | In a channel run, `crm_list_records` and `list_tasks` print no total of rows that the filter removed (D-CHT-4). | CH-TEAM-1b. |
| 12 | A channel with no policy row reads no record (D-CHT-1). | CH-TEAM-1b. |
| 13 | A channel read never calls `resolve_session_access`. A structural test fails when `gateway/team_channels/` names it (D-CHT-2). | CH-TEAM-1b. |
| 14 | A member of the bound group who holds `data:org:read` does not widen the read of the group. | FO-43b (the save), CH-TEAM-1b (the read). |

The policy store and its save check (rules 1 and 2 of §2.7) move to FO-43b. The write guard, the restricted field and the tag rule (rules 3a, 4 and 7) move to FO-43c.

**Fence.** `tests/unit/test_team_channel_audience.py` (CH-TEAM-1a) and `tests/unit/test_team_channel_read_scope_r8.py` (CH-TEAM-1b, built 2026-12-10). The R8 file holds two members, an outsider, a second group and a second org. The structural tests of items 6, 8 and 13 are in the CH-TEAM-1b file.

#### CH-TEAM-1b. The read rule, the tool list and the send check (task 5124)

**Gate.** AGENT-SAFE. **HIGH tier**: privacy and identity. **Do not dispatch before FO-43b merges** (D-CHT-1). No migration.

**Status: BUILT (2026-12-10, task 5124), dark behind `TEAM_CHANNELS_ORGS`.** No route and no real adapter call it yet. The parts:

- `read_scope.py` holds `channel_read_scope` and `reads_record`. The reader's own read comes from `resolve_visibility_for` and a new helper, `crm_access_for` in `routes/crm/access.py`.
- `run_tools.py` holds `CHANNEL_RUN_TOOLS`, `ROW_FILTERS`, the guard pair and `open_channel_run`. A run opens only while the flag holds the org.
- `send_check.py` holds the send check. `adapters.py` holds the registry with no adapter.
- The tools live outside the gateway. So `acb_skills/team_channel.py` holds the pin that the gateway sets on a run, and it decides nothing. `crm_tools.py` and the Projects `list_tasks` ask the pin about each row.

**Choices of the build (the owner may change each one):**

- A CRM row keeps only its id, its title and the fields that the policy names. A task passes when its own project is a named project. A task in a child project does not pass.
- The send check stops the whole post when the scope has any reason. That covers a pause, no channel, no policy, no group, and a reader who is no longer an active member.
- The send check removes each LINE that holds a failed reference. A uuid that the check cannot type is a failed reference, so the id or the link of a mail thread never passes.
- Each listed tool asks the pin before its read. A kind that cannot pass is never read, and the tool gives the channel error. `list_tasks` gives no row.
- `crm_list_records` takes a filter only on a field that the policy names: `status` reads `status_id`, `owner` reads `owner_email`, `pipeline_id` reads `pipeline_id`, `created_*` reads `created_at` and `close_*` reads `expected_close_date`. Any other filter gets the channel error.
- `crm_list_records` always refuses `q`, `updated_*` and `custom`, also with an empty value. The route matches `q` on email, phone and related names, and it cannot narrow `q` to the title without a route change. So the build takes the stricter choice and refuses `q`. `updated_*` reads `ext_modified_at`, a mirror field. A channel list reads in title order, A to Z, so no hidden field sets the order.
- `list_tasks` refuses `query`, `watching` and `tags`, because the task line prints no description, no watcher and no tag. It refuses a `project_id` outside the scope.
- `list_tasks` reads each project of the scope alone, with no subtree, one after the other. So a member who sees many other tasks still gets the tasks of the channel. A full page ends with a line that names the next page and holds no number.
- `crm_deal_contacts` needs the deal to pass first. It prints no role on the deal, because the role is no field of a contact. It prints the contacts in title order, so the order does not show the primary contact.
- Done-when 10 is proven at the seam: a run opens with no history, and its thread comes from the channel only. No run engine exists yet, so CH-TEAM-4 proves it again on a live tag run.
- Done-when 3 has two halves. The guard withholds and refuses each tool of `SKILL_FAMILIES` that is not on the list, so no mail, memory or history tool runs. The send check removes the id or the link of a mail thread.

**Build.** In `apps/services/gateway/gateway/team_channels/`, beside the CH-TEAM-1a modules:

- `channel_read_scope`, the one read rule of this section. It reads the policy row of FO-43b and the read of the bound group (§19.1b). It gets that read from `bound_group_read` of FO-43b, and it keeps no copy. It never calls `resolve_session_access` (D-CHT-2).
- `CHANNEL_RUN_TOOLS` and the filter for each row of each listed tool, with the count rule of D-CHT-4.
- The send check of typed references (D-CHT-3), with the `participants_version` compare.
- The adapter registry, with no real adapter.

**Non-goals.** No route, no UI, no live send, no real adapter and no flag flip (D-CHT-6). The 1:1 link of item 1h is FO-43c.

**Done when.** Items 1, 2 (the empty read), 3, 4, 6 to 8, 9 (the send check) and 10 to 14 of the CH-TEAM-1 list.

**Fence.** `tests/unit/test_team_channel_read_scope_r8.py` (built 2026-12-10), R8. Its docstring maps each done-when to a test. `tests/unit/test_team_channel_audience.py` stays green.

**Verification.** §8, with `uv run pytest tests/unit/test_team_channel_*.py -q` and the `ruff` line.

#### FO-43b. The policy store and its admin API (task 5512)

**Gate.** AGENT-SAFE. **HIGH tier**: a migration, privacy and an admin write. R1, R5 and R6 bind. The migration takes the next free number at build time (R1).

**Status: BUILT (2026-12-07, task 5512, migration 649), dark behind TEAM_CHANNELS_ORGS.** An Opus audit gave FO-43b NO-GO on 2026-12-06. This block answers its eight findings. The second audit gave GO-NARROWED on 2026-12-06.

**Decided by the FO-43b audit (2026-12-06).** Each choice is the smallest one that fails closed. FO-43c and CH-TEAM-1b extend each one with no migration that renames a column (R6). The owner may change any line.

- **A1. `scope` is one jsonb object with four keys** (below). The empty object `{}` reads nothing.
- **A2. `actions` is a `text[]`, and its closed list in code is empty.** FO-43b refuses each value with a 422. FO-43c adds names to the list in code, with no migration.
- **A3. One helper gives the read of the bound group**: `bound_group_read` in `gateway/team_channels/group_read.py`. FO-43b uses it for limit (a) at save. CH-TEAM-1b reuses it in `channel_read_scope`.
- **A4. Read, save and unbind each need `admin:access:manage`.** The routes are dark behind `TEAM_CHANNELS_ORGS`, as the routes of `routes/admin/integration_access.py` are dark behind `INTEGRATION_ACCESS_ORGS`.
- **A5. A bound group gets the guard of a group that an integration rule names.** The one gate, `assert_group_rule_gate`, gets the channel case. A lock on the `org_group` row stops a race between a save and a delete or a member write.
- **A6. One owner of each rule.** FO-43b owns rules 1 and 2 of `front_office_apps.md` §2.7: limit (a) at save, and the store. CH-TEAM-1b owns rule 3 and `channel_read_scope`.
- **A7. A save that names a `group:<slug>` that is not in the org gets 422.**
- **A8. `fields` names CRM kinds only.** A task of a named project posts what `list_tasks` prints today. A later slice may add a Projects key to `fields`, with no migration.
- **A9. A CRM field name is a core field only.** A name is legal when it is a field of the record model of the kind (`Entity.model` in `apps/services/gateway/gateway/routes/crm/core.py`), and it is not a field of `MirrorFields` (`custom`, `ext_*`) or a projected field such as `organization_name`. A custom field stays out until a later slice adds it.
- **A10. The helper takes no org argument.** It reads the org from the bound session. Item 22j of `apps/services/gateway/AGENTS.md` (branch `ch-team-1`) says that the `team_channels` package takes no org from an argument (R5).
- **A11. The save locks the group row `FOR NO KEY UPDATE`, not `FOR SHARE`.** A member write takes `FOR SHARE`, and two `FOR SHARE` locks do not wait for each other. So a save with `FOR SHARE` cannot stop a member write that starts at the same time.

**The table.** `team_channel_policies`, one row for each channel.

| Column | Type | Rule |
|---|---|---|
| `organization_id` | `uuid NOT NULL`, default the bound tenant | `REFERENCES organization (id) ON DELETE CASCADE`, as in migration 647. |
| `channel_id` | `uuid NOT NULL` | `(organization_id, channel_id)` references `team_channels (organization_id, id)` `ON DELETE CASCADE`. The target is the unique index `team_channels_org_id_key` of migration 647. So a policy names a channel of its own org only. |
| `group_subject` | `text NOT NULL` | `CHECK (group_subject LIKE 'group:_%')`. The API stores the folded form that `normalize_grant_subject` gives. |
| `scope` | `jsonb NOT NULL DEFAULT '{}'` | `CHECK (jsonb_typeof(scope) = 'object')`. The API checks the keys. |
| `actions` | `text[] NOT NULL DEFAULT '{}'` | No CHECK of the values. The closed list is in code (A2). |
| `updated_by` | `text NOT NULL` | The email of the admin, from the session. |
| `created_at`, `updated_at` | `timestamptz NOT NULL DEFAULT now()` | |

- The primary key is `(organization_id, channel_id)`.
- FORCE ROW LEVEL SECURITY, on the pattern of migration 647.
- It passes `tests/unit/test_tenant_coverage.py` (R5) and `tests/unit/test_org_purge_tenant.py`, as migration 647 does.

**The `scope` keys (A1).** A save sends one JSON object with at most these four keys.

| Key | Value | Rule |
|---|---|---|
| `apps` | A list from the closed set `["projects", "crm"]`. | |
| `projects` | A list of project uuids. | Legal only when `apps` holds `projects`. An empty list means no project, never all projects. |
| `crm_kinds` | A list from the closed set `["leads", "deals", "contacts", "organizations"]`. | These are the keys of `ENTITIES` in `routes/crm/core.py`. They are also the names that the `entity` argument of `crm_get_record` takes. Legal only when `apps` holds `crm`. A mirrored module is not a kind in FO-43b. |
| `fields` | An object from a kind to a list of field names. | Each key is a kind in `crm_kinds`. Each name is a core field of the kind (A9). A kind that `fields` does not name posts only its id and its title. |

- **The title of a kind.** `Entity` has no title field, so FO-43b writes one map, `TITLE_FIELDS`, in `gateway/team_channels/policy.py`. A lead has `lead_name`. A deal and an organization have `name`. A contact has `first_name` and `last_name`. CH-TEAM-1b reads the map, and it keeps no copy.
- **A 422.** The API refuses each of these with a 422:
  - an unknown key, or a value of the wrong type
  - an unknown app, kind or field
  - a key that `apps` does not allow
  - a project uuid that is not in the org
  - a list of more than 200 items

**The read of the bound group (A3, A10).** `gateway/team_channels/group_read.py` holds the one helper:

```python
@dataclass(frozen=True)
class GroupRead:
    group_subject: str
    visibility: Visibility  # routes/projects/core.py
    crm: bool

async def bound_group_read(db, group_subject: str) -> GroupRead | None
```

- It reads the org from the bound session. It returns `None` when the org has no `org_group` row with the slug.
- `visibility` is `Visibility(unrestricted=False, email="", groups=(group_subject,), organization_id=<the bound org>)`. `visibility.project_clause()` gives the projects that the group can read.
- `crm` comes from `read_settings` of `routes/crm/access.py`. The mode `admins`, or no settings row, gives false. `everyone` gives true. `groups` gives true only when `access_groups` holds `group_subject`. `access_groups` holds whole `group:<slug>` subjects.
- It reads no member. So `data:org:read` of one member never widens the read of the group. It never calls `resolve_session_access` or `resolve_visibility` (D-CHT-2).
- **The import is legal.** A gateway module outside `routes/` imports from `routes/` today, for example `capacity.py`, `my_day_loop.py` and `github_sync.py`. `routes/crm/access.py` and `routes/projects/core.py` are leaves, so the import makes no cycle.

**The admin API (A4).** A new file, `apps/services/gateway/gateway/routes/admin/team_channel_policy.py`. Its routes go on the shared `router` of `routes/admin/_common.py`, with the prefix `/admin`. `routes/admin/__init__.py` imports the file.

| Route | What it does |
|---|---|
| `GET /admin/team-channels/{channel_id}/policy` | It returns the policy row. A channel with no row gets `{"policy": null}`. |
| `PUT /admin/team-channels/{channel_id}/policy` | It saves the whole policy: `group_subject`, `scope` and `actions`. An unknown key of the body gets 422. |
| `DELETE /admin/team-channels/{channel_id}/policy` | It removes the row (the unbind). The channel then reads nothing (D-CHT-1). |

- Each route needs `admin:access:manage` (`packages/acb_auth/acb_auth/permissions.py`).
- Each route first answers 404 while `TEAM_CHANNELS_ORGS` does not hold the org of the session. FO-43b adds the flag, default empty, so off. Its one reader is `team_channels_allowed` in `gateway/team_channels/flags.py`. It reads the flag as `integration_access_allowed` does, and a fault reads as off.
- The org comes from the session (`get_org_id`), never from the request (R5). Each route runs in `_tenant_session()`.
- A `channel_id` that is not a uuid gets 404. So does a channel of another org, and an `archived` channel.
- Each save and each unbind writes `record_admin_change`.

**The save, in order.**

1. Check the body. `normalize_grant_subject` runs, and then only the `group:<slug>` form passes. Then check the `scope` keys and `actions`. A failure gets 422.
2. Lock the `org_group` row of the slug in the session org, `FOR NO KEY UPDATE` (A11). No row gets 422 (A7).
3. Call `bound_group_read`. Each project of `scope.projects` must pass `visibility.project_clause()`. A project that is not in the org fails there too. `crm` in `apps`, or a kind in `crm_kinds`, needs `crm` true. A failure gets a 422 that names the part (limit (a)).
4. Write the row with one upsert on `(organization_id, channel_id)`.

**The gate (A5).** `assert_group_rule_gate` (`apps/services/gateway/gateway/routes/admin/_common.py`) has three callers in `routes/admin/groups.py`: the group delete, the member add and the member remove. Today it reads the integration rules with `FOR SHARE` on the org row. It gives 409 for a delete and 403 for a member write without `admin:access:manage`. FO-43b keeps that case first, with no change. Then it adds the channel case:

1. Lock the `org_group` row: `FOR UPDATE` for a delete, `FOR SHARE` for a member write.
2. After the lock, read whether a policy row binds `group:<slug>` on an `active` channel. A save that committed while the gate waited is then visible.
3. A delete gets 409, with the title of the channel. A member add or remove gets 403 unless the admin holds `admin:access:manage`. This is the rule of the integration case.
4. A failed read gets 503, as in the integration case.

The gate imports the read inside the function, as it imports `rules_name_group`. The org row lock stays first, as `ORG_RULE_LOCKS` asks. The save locks no org row, so the locks make no cycle. FO-43b adds no second gate.

**Non-goals.** No UI, no run-time read, no live send and no flag flip (D-CHT-6). No archive route for a channel.

**Done when.** The fence of items 1 to 14 is `tests/unit/test_team_channel_policy_r8.py`, R8, with a second org.

1. An admin saves a policy for an `active` channel of the admin's own org. One row holds it, keyed `(organization_id, channel_id)`. `GET` returns it, and `DELETE` removes it.
2. The API refuses a `group_subject` of `org`, of an email or of `group:` with no slug, with a 422.
3. The API refuses a save that names a `group:<slug>` that is not in the org, with a 422 (A7).
4. The API refuses with a 422 each case of the `scope` 422 list. The save of `{}` passes.
5. The API refuses a save with any value in `actions`, with a 422 (A2).
6. The API refuses a save that names a project that the bound group cannot read. A save that names a project that the group can read passes.
7. The API refuses a save that names a CRM record kind while the CRM access setting is `admins`. It passes when the setting is `groups` and lists the subject.
8. A member of the bound group who holds `data:org:read` does not change the answer of item 6.
9. A caller with no `admin:access:manage` gets a 403 on each of the three routes.
10. An admin of a second org reads, saves and removes no policy of the first org. A channel of the first org gets 404 for that admin (R8).
11. An `archived` channel gets 404. An org that `TEAM_CHANNELS_ORGS` does not hold gets 404 before any other check.
12. The delete of an empty group that an `active` channel binds gets a 409, and the detail names the channel. The group has no members, because `delete_group` refuses a group with members first. The test then sets `state = 'archived'` on the channel in SQL, because no archive route exists yet. After that, the delete passes.
13. A member add or remove on a bound group gets a 403 without `admin:access:manage`. With it, the write passes.
14. A save that holds the group lock makes a group delete wait. After the save commits, the delete gets a 409.
15. The 409 and the 403 of the integration-rule case do not change. Fence: `tests/unit/test_integration_access_r8.py` and `tests/unit/test_integration_access_rules.py` stay green.
16. `tests/unit/test_tenant_coverage.py` passes with the new table.
17. The API refuses `fields: {"deals": ["custom"]}` with a 422 (A9).
18. `team_channels_orgs` is in `flag_registry.py` at its sorted place. Fence: `tests/unit/test_flag_registry.py`.

**Fence.** `tests/unit/test_team_channel_policy_r8.py`, R8, with a second org. It is the file that rules 1 and 2 of `front_office_apps.md` §2.7 name.

**Verification.** §8, with the FO-43b line and the `ruff` line. Run `bash scripts/dev_db.sh` first, else the R8 tests SKIP.

#### FO-43c. The run-time guards (task 5513)

**Status: FO-43c BUILT (2026-12-10), dark, at the seam: rules 3b and 7.** FO-43c-2 (task 6067, rule 3a) splits into FO-43c-2a (task 6099) and FO-43c-2b (task 6100). FO-43c-2a is BUILT (2026-12-11), dark, with migration 725. FO-43c-2b is BUILT (2026-12-11), dark, with no migration. FO-43c-3 (task 6068, rule 4) waits on C9.

**Gate.** AGENT-SAFE. **HIGH tier**: identity and the write path. No live send.

**The audit of 2026-12-10 narrowed the slice.** FO-43c builds rules 3b and 7 at the seam, on the read rule of CH-TEAM-1b and the store of FO-43b. It adds no migration, no route, no UI, no send and no flag. Two rules split out:

- **FO-43c-2 (task 6067). Rule 3a.** A write that a tag asks for runs with the asker's own rights, inside the `actions` of the policy. FO-43c-2 owns the card, as a My Day decision of the asker. FO-76 owns only the push and the group link. The first draft said "it parks for the asker through the Action Broker". No code parks a channel write through the Action Broker. The owner chose the park path on 2026-12-11 (answer 364a50ac on task 5513). The write parks for the asker in My Day, and "make a task" is the only action at first. The asker approves the write in their own decision card. The write runs with the asker's own rights. `create_task` is the only action. The admin broker inbox is not used, so WS-14 C4 stays closed.
- **FO-43c-3 (task 6068). Rule 4.** A field that C9 marks restricted never posts, whatever the policy says. It comes after C9 (FO-8, task 1417).

**Build (as built).**

- **Rule 3b.** `read_scope.asker_opens_record` is the asker check. It reads only the asker's own read. A task needs `feature:projects` and a project that `resolve_visibility_for` admits. A CRM kind needs `crm_access_for`. It uses no policy cut and no group cut. It never calls `resolve_session_access` (D-CHT-2). `handoff.py` builds the hand-off from the run and `SendVerdict.removed`. Each removed record that the asker can open gets a bare link, with no title and no field value. Each other one gets a "cannot share" line that names no record. A reference of the `unknown` kind gets no line. A run with no asker and a paused run get an empty hand-off.
- Nothing delivers the hand-off, and nothing starts a 1:1 turn (D-CHT-5). A later slice delivers it.
- **Rule 7.** `run_tools.open_tag_run` opens the run of a tag. It maps the participant through `audience.channel_audience`, the one map of the package. A participant who maps to no active member of the channel's org gets no run. So does an address that is not a participant, a paused channel and an org that the flag does not hold. `ChannelRun.asker` holds the member who tagged. It is None for a workflow post.
- The tagger needs no `feature:chat` grant. The package has no seam for that read in the caller's session, and FO-43c adds none.

**The defaults (the audit of 2026-12-10).** The owner may change any line.

- **Q1.** No action. `policy.ACTIONS` stays empty, so each name in `actions` is a 422.
- **Q2.** DECIDED by the owner (answer 364a50ac, 2026-12-11). A write from a tag parks as a decision for the asker in My Day, not through the Action Broker. `create_task` is the only action. FO-43c-2 builds it.
- **Q3.** No Studio app joins `policy.APPS` before C9.
- **Q4.** A guest is an outsider until a guest store exists. So a guest pauses the channel. **Replaced by FO-77 (task 5110):** a guest that an admin approved for one channel pauses nothing (§19.3, FO-71b part 2).
- **Q5.** "Cannot share" goes only into the asker's hand-off, never into the group.
- **Q6.** No run in a paused channel.

**Non-goals.** No UI, no live send, no headless 1:1 turn and no flag flip (D-CHT-6). The notice to the admin in the app is FO-77.

**Done when** (the narrowed slice).

1. Item 1h of the CH-TEAM-1 list, in the seam form. When Asha can open Atlas, her hand-off holds the bare link of Atlas and no title or field value. When she cannot, it holds a "cannot share" line with no id and no title. A workflow post gets an empty hand-off. A record of org B never shows. The asker check runs with `resolve_session_access` broken.
2. A tag from a participant who maps to no member opens no run. This holds for an unlinked or revoked `wa_id`, a suspended member and a member of another org. It also holds for an address that is not a participant, a paused channel and the flag off. A linked, active participant gets a run as that member.
3. A paused channel sends nothing to the adapter, and the hand-off of a paused run is empty.
4. The guard half of done-when 2. A channel run withholds and refuses each write tool of `SKILL_FAMILIES`, also for an admin. `check_actions` refuses each name with a 422.
5. A structural test fails when the package names the headless turn, or when `handoff.py` calls a send. A test fails when `policy.APPS` gains a value other than `projects` and `crm`.

**Fence.** `tests/unit/test_team_channel_private_part_r8.py` (rule 3b), `tests/unit/test_team_channel_outsider_pause_r8.py` (rule 7), `tests/unit/test_team_channel_write_as_asker_r8.py` (the guard half of rule 3a) and two tests of `tests/unit/test_team_channel_structure.py`. The first draft named `test_team_channel_outsider_pause.py`. That file runs against a database, so it takes the `_r8` name. FO-43c-3 writes `tests/unit/test_team_channel_restricted_field.py`.

**Verification.** §8, with `uv run pytest tests/unit/test_team_channel_*.py -q` and the `ruff` line. Run `bash scripts/dev_db.sh` first, else the R8 tests SKIP.

#### FO-43c-2. A write from a tag runs as the asker (task 6067)

**Status: FO-43c-2a BUILT (2026-12-11), dark, migration 725. FO-43c-2b BUILT (2026-12-11), dark, no migration.** FO-43c-2a builds done-whens 1, 2, 3, 6 (the RLS read half) and 7. The write tool is `create_task_for_asker`. No runtime caller binds it to a model yet.

FO-43c-2b builds done-whens 4, 5, 6 (the settle half) and 7 (the settle lines). `team_channels/settle.py` settles each act. `scheduler.scan_channel_acts` calls it on the tick of the workflow scheduler.

The owner answered on 2026-12-11 (answer 364a50ac, task 5513). The write parks for the asker in My Day, and "make a task" is the only action at first. An Opus audit gave NO-GO because this block was missing. Verified against code at branch `fo-43c`, `45e7f9e4fa`.

**Gate.** AGENT-SAFE build, dark. **HIGH tier**: identity, a write path and a migration. R1, R5 and R6 bind. The migration takes the next free number at build time (R1). The flip of `TEAM_CHANNELS_ORGS` and `DECISIONS_ORGS` stays owner-gated.

**Split.** FO-43c-2a (task 6099) builds done-whens 1, 2, 3, 6 and 7. FO-43c-2b (task 6100) builds done-whens 4 and 5.

**Scope.**

- The policy action `create_task`.
- The gated tool of a tag run.
- The park as a My Day decision of the asker.
- The act ledger.
- The settle as the asker.

**Non-goals.** No send, no push, no group link and no 1:1 confirm. FO-76 owns the push and the group link.

**Not WAC-4.** FO-43c-2 does not reuse the WAC-4 park (`whatsapp_pending_acts`, `acb_skills/whatsapp_acts.py`), because the owner chose the My Day card.

**Why not `park.park_with_decision`.** It binds to a workflow run and a `workflow_run_pauses` row. A tag run has neither. The slice reuses the parts below it:

- `personal.ensure_personal_project`.
- `personal.create_personal_task(..., announce=False)` for the subject task of the card.
- `decisions.ask_decision`.
- A digest re-read on the pattern of `park.approved_write_digest`.

**The decisions of this block.** Each one is a fail-closed default. The owner may change any line.

- **Q-A.** The task goes only into the personal project of the asker, through `create_personal_task`. A project named in the message or in the policy scope comes in a later slice.
- **Q-B.** The settle runs outside `answer_decision`, on the pattern of `scheduler.scan_decided_pauses`. It has its own loop, gated by `TEAM_CHANNELS_ORGS` AND `DECISIONS_ORGS`, never by `WORKFLOW_UNATTENDED_ORGS`. It reads the decision row only. It writes only on `yes` from the decider, who must be the asker.
- **Q-C.** A new decision source `channel`. An expand migration widens the CHECK of migration 359 and adds `channel` to `decisions.SOURCES`. Do not reuse `auto`. `asked_by` is a system actor `system:team-channel:<channel_id>`, because `ask_decision` refuses a self decision.
- **Q-D.** A new tenant table with FORCE RLS, `team_channel_acts`. It holds the org, the channel, the asker, the decision id and the digest. It also holds the planned values `project_id`, `title` and `description`, and `task_id` (null until the settle). It holds the state (`parked`, `running`, `done`, `refused`, `expired`) and the times. All columns are in the 2a migration, so 2b needs no second migration. A compare-and-set `parked` to `running` makes one task for each decision. It is also the audit row of rule 9.
- **Q-E.** The digest is recomputed from the columns of Q-D. It binds the channel, the asker, the project id, the title and the description only. A changed digest voids the act.
- **Q-F.** `check_actions` accepts `create_task` only. A save refuses it when `scope.apps` does not name `projects`.
- **Q-G.** The subject task of the card is private, with `announce=False`, in the personal project of the asker. It is the card vehicle, not the act. So it does not count as a write before the confirm.
- **Q-H.** The `ChannelRunPin` contract (`packages/acb_skills/acb_skills/team_channel.py:61-66`) says each method is pure and makes no read. So the write does NOT go through the pin.
  - The tool is a gateway-side tool, bound at `open_tag_run`, on the pattern of `read_earlier_group_messages` in `routes/whatsapp_channel/readback.py`.
  - It gets the tenant session of the caller, the org and the asker from the run.
  - It commits the subject task, the decision and the act in one transaction.
  - The tool name joins a separate gated list, `CHANNEL_WRITE_TOOLS`, and not `CHANNEL_RUN_TOOLS`. So the fence "No tool of CHANNEL_RUN_TOOLS is a write" stays true.
  - The guard admits a name from `CHANNEL_WRITE_TOOLS` only when `run.asker` is set AND the policy names the action.
  - `ChannelReadScope` gains `actions`.
- **The decision shape.**
  - The options are YES and NO, the same keys as `park.OPTIONS`.
  - The decision lives 7 days.
  - The question is "Make this task in your personal project?" (140 characters at most, with no title in it).
  - The payload keys are `act_id`, `channel_id` and `write_digest`.
  - The private subject task shows the planned title and description, as `park_write_detail` does for the workflow park. So the asker sees the write before the YES.
  - "The one caller" in done-when 7 means the one caller inside `gateway/team_channels/`. Other code calls `create_personal_task` too. The structural test scans only that package.
- **The settle loop (2b).** It registers on the scheduler tick, beside `scan_decided_pauses`. It opens one tenant session for each org in `TEAM_CHANNELS_ORGS` ∩ `DECISIONS_ORGS`.
- **The mutations.** Mutation W1 lives in `test_team_channel_write_as_asker_r8.py`. Mutation M12 lives in `test_team_channel_policy_r8.py`.

**Done when.** All tests live in `tests/unit/test_team_channel_write_as_asker_r8.py`, unless the item names another file.

1. A save with `create_task` and `projects` in `apps` passes. Any other name is a 422. `create_task` without `projects` is a 422. The dw5 tests in `test_team_channel_policy_r8.py` change to match, and so does mutation M12.
2. A tag run whose policy names `create_task` gets the tool. Without the name, the run withholds the tool and refuses it. A workflow post (no asker) never gets it. An admin reader gets nothing more.
3. A tool call writes exactly one `pm_tasks` row, the private subject task of the card. Its `source` is automation, with no `pm.task.created` event. It makes one decision (decider is the asker, source `channel`, digest in the payload). It also makes one act in `parked` with no task id. With either flag off, it makes nothing.
4. (2b) A `yes` from the asker makes exactly one task, with `created_by` as the asker, in the personal project. A second settle and a redelivery make none.
5. (2b) These cases make no task: `no`, expiry, a changed digest and a suspended asker. A lost `feature:projects` (`read_scope._has_permission`) and a moved org make none. The settle must pass with `resolve_session_access` patched to raise.
6. Another member, an admin with `data:org:read` and a member of org B cannot answer the card (404). In 2a, "an act of org A never settles in org B" is an RLS read test of `team_channel_acts`. The settle half belongs to 2b. `test_decisions.py` stays green.
7. Structural, in `test_team_channel_structure.py`: the park module `team_channels/acts.py` (`park_act`) is the one caller of `create_personal_task(announce=False)`. The settle module `team_channels/settle.py` is the one caller with `announce=True`. The tool entry never calls `create_task_in`, `_broker_write`, `routes/actions` or `resolve_session_access`. `answer_decision` gains no channel import. The allowlist in `tests/unit/test_auto_park.py::test_only_the_parked_gate_sends_no_created_event` gains `team_channels/acts.py`.

**Anchors** (checked against `fo-43c` on 2026-12-11).

- `team_channels/run_tools.py` (`channel_tool_guard` at `:107`, `ChannelPin` at `:118`, `ChannelRun` at `:164`).
- `team_channels/policy.py:57` (`ACTIONS`) and `:227` (`check_actions`).
- `team_channels/read_scope.py:98` (`ChannelReadScope`), `:257` (`_has_permission`) and `:276` (`asker_opens_record`).
- `routes/workflows/park.py:338` (`park_with_decision`) and `:517` (`approved_write_digest`).
- `routes/workflows/scheduler.py:841` (`scan_decided_pauses`).
- `routes/projects/decisions.py:95` (`SOURCES`), `:215` (`ask_decision`) and `:608` (the answer route).
- `infra/postgres/359_pm_decisions_person_ask.sql:55` (the CHECK of `source`).
- `routes/projects/tasks.py:1508` (`create_task_in`).
- `routes/projects/personal.py:512` (`ensure_personal_project`) and `:700` (`create_personal_task`).
- `failures/sync.py:516` (`_create`, the precedent for a write as a named member, with `UserContext` at `:522`).

**Dependency.** The flip needs `DECISIONS_ORGS` as well, as decision 1 of CH-TEAM-2 says. The answer route and the lists of My Day read `decisions_allowed`. Without it, the asker cannot answer the card, and the settle does not run. So each parked act stays `parked`, and it does not expire.

The settle runs only on the tick of the workflow scheduler. So the flip also needs `WORKFLOW_SCHEDULER_ENABLED` on. It is off in `scripts/dev_up.sh`, in `scripts/dev_up/prod_flags.env` and in `deploy/gcp/env/app.env.template`. While it is off, a parked act does not settle, and it does not expire.

**Verification.** §8, with the FO-43c-2 lines. Run `bash scripts/dev_db.sh` first, else the R8 tests SKIP.

#### CH-TEAM-2. Post to a team channel (task 2443)

**Status: five slices. CH-TEAM-2a BUILT (2026-12-10). CH-TEAM-2b MERGED (PR 4475, `e1cf81028d`), dark, migration 784. CH-TEAM-2c BUILT on branch `ch-team-2c` (2026-12-13), dark, migration 785. CH-TEAM-2d-1 (task 6314) BUILT on branch `ch-team-2d` (2026-12-14), dark, with no migration. CH-TEAM-2d-2 (task 6327) BUILT on branch `ch-team-2d2` (2026-12-14), dark, migration 791, and its fix CH-TEAM-2e (task 6332) BUILT on branch `ch-team-2e`.**

An Opus audit gave the first draft NO-GO on 2026-12-10. This block answers its findings. It splits the work into CH-TEAM-2a (task 6007), CH-TEAM-2b (task 6008) and CH-TEAM-2c (task 6009). Verified against code on 2026-12-10 at branch `ch-team-1b` `db001d8a32`.

**Gate.** AGENT-SAFE build. **HIGH tier.** **OWNER-GATE:** the first live send of each adapter to real people waits on the owner's OK (CLAUDE.md §3a rule 3). The email adapter comes first, so its first live send is the first owner ask.

**Not Reach.** Reach sends only to the member (`proactive_reach.md` §2.2, D103). A post to a group is an outward act, with its own approval.

**The trust ladder is a decision only.** D131 and AUTO-3 record the ladder. No workflow ladder exists in code yet. `workflows` (`infra/postgres/132_workflows.sql`) has no level column, and no other table stores a level. So CH-TEAM-2b builds Ask each run only, and CH-TEAM-2c builds the stored level.

**What the code gives today (the audit facts).**

- `_broker_write` (`routes/workflows/tools.py:172-205`) does not pause the run. Its card goes to the admin inbox (`routes/actions.py:50-52`, `ADMIN_PERMISSION`). A change of that inbox is WS-14 C4, an OWNER-DECISION.
- The owner park path is `service._park_with_decision` (`service.py:1858`) and `park.park_with_decision` (`park.py:338`). Today it opens only for a run with no person present, behind `AUTO_PARK_ORGS` and `DECISIONS_ORGS` (`park.park_allowed`, `park.py:117`). This path serves a workflow run only. A tag run has no workflow run and no `workflow_run_pauses` row, so it cannot use it. FO-43c-2 parks a tag write another way.
- The Studio write node (STU-B2c-2d) already binds a write to a parked decision. The decision payload holds a digest, and `park.approved_write_digest` (`park.py:517`) reads it again before the write. `graph._validate_studio_writes` (`engine/graph.py:452`) and `runtime_gate_of` hold the shape.
- The check `write_without_approval` (`engine/graph.py:322-333`) reads tool nodes only.
- A tool handler gets only `(args, actor)` (`tools.py:98`). It gets no run id, no org of the run and no parked decision.
- A plain workflow has no `run_as`. `run_as` exists only on `package_install` (migration 439), and no column links a workflow to an install. `workflows.owner_email` exists.
- `ChannelAdapter.deliver_checked(channel, message)` (`team_channels/adapters.py:46`) carries no sender.
- The one plain send is `send_plain_as_owner(db, owner, account_id, to, subject, body_text)` (`routes/email/transport/send.py:483`). It sends to one address, from the owner's private mailbox. The shared-mailbox send (SM-4) is not built.
- No post record exists. `org_settings` (migrations 151 and 234) holds one value for each org and key.
- `routes/workflows/catalog.py:381-386` gives every node type and every tool to every org.

**The decisions of this block.** Each one is a fail-closed default. Where no decision record holds it, the owner may change it.

1. **The approval path.** The step does NOT use `_broker_write`, and it files no admin-inbox card. WS-14 C4 stays closed.
   - Each run parks for the workflow owner through the owner park path (`_park_with_decision`). This holds for every run, attended or not.
   - The park of a channel post does not read `AUTO_PARK_ORGS` or `no_person_present`. `TEAM_CHANNELS_ORGS` opens it.
   - The decision payload binds one digest of the channel id, the exact text, the refs and the reader. The step reads the decision again before the send, on the pattern of `approved_write_digest`. A changed digest voids the approval, and nothing goes out.
   - **One gap, fail closed.** The answer route (`routes/projects/decisions.py:150` and `:239`) and the lists of My Day (`shell/waiting.py`, `shell/needs.py`) read `decisions_allowed`. So the owner can answer only in an org that `DECISIONS_ORGS` holds. In another org, each parked post expires unsent. So the flip of `TEAM_CHANNELS_ORGS` for an org needs `DECISIONS_ORGS` for that org too. Default, the owner may change it.
2. **How the step meets the graph rule.** The step is a node type, `channel_post`, on the pattern of `studio_write`. The step needs a Human approval node directly above it, and one approval clears one post.
   - This is the smallest change that the code supports. The run facts and the parked decision reach a node only through a seam of `NodeServices` (`engine/handlers.py:86-92`), and `service._studio_writer` (`service.py:635`) shows the pattern.
   - A tool in `tools.py` would need a new path for run facts, and its upstream check does not bind the approval to one post.
   - `_validate_studio_writes` takes the `channel_post` case. `runtime_gate_of` checks the same shape again at run time.
   - The name of the step in this spec stays `channel.post`. The step is no tool, so it is not in `destructive_action_names()`.
3. **The reader.** The reader is `package_install.run_as` for a workflow of an installed package. Else it is `workflows.owner_email`. No column links a workflow to an install today, so each workflow reads as its owner until a link exists. The step refuses when the reader is not an active member of the org (`park._owner_in_org`). The reader feeds `open_channel_run` (D-CHT-2).
4. **The refs.** The argument `refs` is a list of `(kind, id)` pairs. The step puts each pair into `pin.returned` of the run. The step adds one line for each ref, with its Metorite record URL, below the text. So `send_check` types each ref, and it reads each one again under `channel_read_scope`. A ref that fails comes out of the post (D-CHT-3).
5. **The text.** The owner decided Q4 on task 2443 on 2026-12-10 (answer 4830ab69): literal text and typed refs only.
   - The step takes only the literal text of the author from the published version, plus the typed refs.
   - The channel id, the text and the refs are literal, as the config of `studio_write` is. The gateway refuses a `{{ref}}` in any of them, at publish and at run time. So no output of an agent node reaches the text.
   - An agent node read with the full rights of the reader. Its free text could hold a record outside the policy, and the send check filters only typed refs.
   - CH-TEAM-3 (the standup) needs a text from a step. It needs its own spec, with a digest that reads inside the channel scope.
6. **The stores.**
   - **The post ledger.** A new tenant-scoped table with FORCE RLS (R5). It holds one row for each post. A row holds the org, the channel, the workflow, the run, the node and the reader. It also holds the digest, the state and the time. It gives the daily count, the audit row of `front_office_apps.md` §2.7 rule 9, and one send for each `(run, node)` on resume. It is a migration. Book the number at build time (R1). This spec names no number.
   - **The states.** `sending`, `sent`, `refused` and `failed`. A parked post has no row until it resumes.
   - **A row with no decision** is a post at Act and report (CH-TEAM-2c, migration 785). Its `level` is `act_and_report`, and a CHECK refuses a row with no decision at another level.
   - **The pause.** One `org_settings` key, `team_channel_posts_paused` (a working name), with no migration. An admin route behind `admin:access:manage` writes it. A paused org sends nothing, and a parked post stays unsent.
   - **The day.** A day is the UTC day. W-CHT-3 sets 10 posts for each channel each day, a working default.
   - **The count.** A `sent` row counts toward the cap. A `sending` row counts too, because the mail may have gone (B8 of `send_plain_as_owner`). A parked, refused or failed post does not count.
7. **The palette gate.** An org that `TEAM_CHANNELS_ORGS` does not hold sees no `channel_post` entry in the catalog (`catalog.py:381`). The gateway refuses a publish of a graph with the step in that org, and it refuses a run.
8. **Non-goals.**
   - No live send to a real person. That is an OWNER-GATE.
   - No WhatsApp adapter (CH-TEAM-4) and no Slack adapter (CH-TEAM-6).
   - No UI.
   - No shared-mailbox send before SM-3 and SM-4 (`shared_mailbox.md`).
   - No flag flip.

**The old done-when list, mapped.** Nothing is lost. Each item goes to one slice.

| # | Done when (first draft) | Slice |
|---|---|---|
| 1 | With a fake mail transport, a workflow posts to an email channel of 3 members. The fake records one mail to those 3 addresses, and no real mail leaves. | CH-TEAM-2a proves the send through `send_to_channel`. CH-TEAM-2b proves it from a workflow. |
| 2 | A record outside the policy of the channel comes out of the post (amended by D241.6, `front_office_apps.md` §2.7). | CH-TEAM-2a. |
| 3 | At Ask each run, the run waits on the owner's decision (decision 1). | CH-TEAM-2b. |
| 4 | A post to a channel that the workflow does not name asks. | CH-TEAM-2c. |
| 5 | The 11th post of the day stops, and the run console says why. | CH-TEAM-2b. |
| 6 | A paused org sends nothing. | CH-TEAM-2b. |

**Amended by D241.6 (2026-11-30).** Done-when 2 reads: a record outside the policy of the channel comes out of the post (`front_office_apps.md` §2.7).

**Fence.** One set of files for each slice: `tests/unit/test_team_channel_email_adapter_r8.py` (CH-TEAM-2a, built), `tests/unit/test_workflow_channel_post.py` with `tests/unit/test_workflow_channel_post_r8.py` (CH-TEAM-2b, built), and `tests/unit/test_workflow_channel_post_ladder.py` with `tests/unit/test_workflow_channel_post_ladder_r8.py` (CH-TEAM-2c, built).

**Verification.** §8, with the CH-TEAM-2 lines.

#### CH-TEAM-2a. The email adapter at the seam (task 6007)

**Status.** BUILT on branch `ch-team-2a` (2026-12-10). It stays dark. Nothing registers the adapter at startup, and CH-TEAM-2b adds that step.

**Gate.** AGENT-SAFE. **HIGH tier**: a send, identity and privacy. No migration. A fake provider only. No live send.

**Build.**

- A sibling of `send_plain_as_owner` in `routes/email/transport/send.py` sends one plain mail to a list of addresses. It keeps each rule of its sibling: the owner session, no Cc, no attachment, no signature and no HTML. It does not try a send again after the send call starts (B8).
- The sender is the reader. The mail goes from the reader's own private mailbox. The adapter refuses when the reader has no connected private mailbox, or more than one. Default, the owner may change it.
- The addresses are the member addresses of the email channel, read at send time. `channel_audience` maps each one to an active member, and an outsider pauses the channel (CH-TEAM-1a).
- `ChannelAdapter.deliver_checked(channel, message, sender, *, db)` gets the sender and the caller's session. `send_to_channel` passes `run.reader` and its own session. The adapter makes each check and loads the mailbox on that session, and it opens no second one for them (R5). Then it returns a `ReadySend`. `adapters.finish_send` sends it after the session closes (EM-T4a-4 slice 4d). The registry keeps one path out, through the send check.
- Before the send, the adapter refuses with a typed `ChannelSendRefused(code)`. `send_to_channel` and `finish_send` turn it into `SendResult(False, code)`. Any other exception goes up unchanged (B8).
- The codes are `flag_off`, `wrong_channel`, `no_sender`, `no_channel`, `paused`, `audience_changed`, `no_audience`, `reader_not_in_org`, `no_mailbox`, `many_mailboxes` and `send_not_started:<code>`. `finish_send` adds `wrong_tenant`, for a send outside the org of the channel.
- `partial_refused:<n>` means that the server refused n addresses and took the others. The mail has left, so the adapter does not send again.
- The mailbox read names the bound org. `email_accounts` has no RLS on a migrated database, so this clause is the only tenant guard of the read.
- Just before the session of the checks closes, the adapter reads the audience again. After that come only the mailbox load, the sent-mail mark, the sign-in and the send. It refuses when the channel is paused or when `participants_version` changed. It also checks again that the reader is an active member of the org.
- The subject is the title of the channel. The body is the checked message.
- The email adapter registers for the kind `email`. It sends only while `TEAM_CHANNELS_ORGS` holds the org.

**Done when.**

1. DW1, through `send_to_channel` and then `finish_send`. A fake provider records one mail to the 3 member addresses of an email channel, from the reader's private mailbox. No real mail leaves. The fake follows `tests/unit/test_crm_thank_you_send_r8.py:70-85`.
2. DW2 as amended. A ref outside the policy of the channel comes out of the mail.
3. An org that `TEAM_CHANNELS_ORGS` does not hold sends nothing, and the fake records no call.
4. A reader who is not an active member sends nothing.
5. A reader with no private mailbox, or with two, sends nothing. A shared mailbox is never used, also with `EMAIL_SHARED_MAILBOX` on.
6. A mailbox of org B is never used, also on a connection that bypasses RLS. A channel of org B does not resolve from org A.
7. A change of the audience between the check and the send stops the post, and nothing is sent.
8. A raise after the send starts goes up once, with no second send. A refused address gives `partial_refused:<n>`, not a plain success.

**Fence.** `tests/unit/test_team_channel_email_adapter_r8.py`, R8, with a second org. `test_team_channel_read_scope_r8.py` stays green.

#### CH-TEAM-2b. The step `channel.post` at Ask each run (task 6008)

**Status.** MERGED (PR 4475, `e1cf81028d`), dark behind `TEAM_CHANNELS_ORGS`. Migration 784 adds `team_channel_posts`. The code is `routes/workflows/channel_post.py`, `team_channels/posts.py` and `routes/admin/team_channel_posts.py`. No flag is flipped, and no live mail goes.

**Build decisions.** Each one is a fail-closed default, and the owner may change it.

- **The resume needs a third list.** Only the decided scan resumes a parked run, and it runs only for an org of `WORKFLOW_UNATTENDED_ORGS`. So `channel_post.org_allowed` needs `TEAM_CHANNELS_ORGS`, `DECISIONS_ORGS` and `WORKFLOW_UNATTENDED_ORGS`. Without the third list, a parked post could never resume.
- **A Test of the draft does not post.** `start_run` and the gate refuse a Test run that holds the step, with the code `test_run`.
- **The run door.** `service.start_run` refuses a run with the step in an org that the step does not open, with `ChannelPostRefused` (a `RunRejected`). The manual door answers 409. Publish and rollback answer 422 `channel_post_off`. The catalog lists the entry for an open org only. The search and the Copilot never offer it.
- **The ledger has no foreign key to `team_channels`.** A post row is an audit row, so it stays when the channel goes.
- **The ledger row comes after the decision read.** A refusal before the decision read writes no row. Those codes are `no_org`, `test_run`, `no_decision`, `flag_off`, `bad_gate` and `bad_config`. Each later refusal writes a `refused` row. The codes are `reader_not_in_org`, `not_approved`, `digest_changed`, `no_channel`, `paused` and `daily_cap`.
- **The refusal fails the node.** The run ends `failed`, and its error names the code in plain words. So a later step never acts as if the post went.
- **The end of a send counts when mail may have left (B8).** `posts.settle_state` names the end state, and nothing tries a send again.
  - A partial send is `sent`, with the reason `partial_refused:<n>`, because the mail went to the others. The run fails, and its words say that the post went.
  - A raise after the claim is `unsure`, with `send_error:<class>`. A cancel at the node timeout is `unsure`, with `cancelled`.
  - Only a refusal before the send started is `failed`. A `failed` row does not count.
  - When the last write fails, the row stays `sending`. It counts, and the unique key stops a second send.
- **The cap is exact.** `claim_post` locks the channel row, so two claims at once take turns.
- **The adapter registers on first use.** The step calls `email_adapter.ensure_email_adapter` before the send. It registers the email adapter only when no adapter holds `email`, so a test fake stays.
- **The reader.** No column links a workflow to a `package_install` row, so the reader is `workflows.owner_email` in each case.
- **The ref line.** Each ref adds one line, `- <app_public_url><record link>`, below the text.
- **The limits.** A text is 1 to 2000 characters, and a step holds 20 refs at most.
- **The pause route.** `GET` and `PUT /admin/team-channel-posts/pause`, with the body `{"paused": true}`. The key is `team_channel_posts_paused`.

**Gate.** AGENT-SAFE. **HIGH tier**: a send, an approval and a migration. R1, R5 and R6 bind. The migration takes the next free number at build time (R1).

**Depends on.** CH-TEAM-2a.

**Build.**

- The node type `channel_post` (decision 2), with a seam of `NodeServices` that `service.py` binds to the run, its org and its parked decision.
- Its config holds three literal keys: `channel_id`, `text` and `refs` (decisions 4 and 5).
- The approval gate directly above the step parks for the owner on each run (decision 1). The question names the channel and the text. The payload binds the digest.
- On resume, the step does these steps in order:
  1. It reads the decision again, and it compares the digest.
  2. It resolves the reader (decision 3).
  3. It locks the channel row, reads the pause key and counts the day's rows of the ledger.
  4. It writes a `sending` row. A row that exists for the same `(run, node)` stops the step, and nothing goes out again.
  5. It calls `send_to_channel`, closes that session and calls `finish_send`. Then it sets the row to `sent`, `failed` or `unsure`.
- A refusal writes a `refused` row with its reason. The node output names the reason, so the run console says why.
- The post ledger, the pause key and its admin route (decision 6).
- The palette gate (decision 7).

**Done when.**

1. DW1 from a workflow. A run of a published workflow parks, and the owner says yes. The fake records one mail to the 3 addresses.
2. DW3. The mechanism is the owner park path (decision 1). An attended run and an unattended run each park for the owner. No card goes to the admin inbox, and the run files no broker proposal.
3. A change of the text, the refs or the channel after the park voids the approval, and nothing goes out.
4. DW5. The 11th post of the UTC day stops with a `refused` row. The run console names the cap.
5. DW6. A paused org sends nothing. A post that parked before the pause stays unsent when it resumes.
6. Each post leaves one ledger row, also a refused one (§2.7 rule 9). A resume of the same run sends no second mail.
7. An org that `TEAM_CHANNELS_ORGS` does not hold sees no `channel_post` entry. The gateway refuses a publish or a run with the step in that org.
8. The gateway refuses a `{{ref}}` in the text, the refs or the channel id, at publish and at run time.
9. A graph with the step and no approval node directly above it does not publish.

**Fence.** `tests/unit/test_workflow_channel_post.py` (hermetic) and `tests/unit/test_workflow_channel_post_r8.py` (R8). The step is no broker-write tool, so `test_workflows_tool_contract.py` stays unchanged, and its `checked == 0` stays true. If the build makes the step a broker-write tool, it updates that test (lines 163-197).

#### CH-TEAM-2c. The climb to Act and report (task 6009)

**Status.** BUILT on branch `ch-team-2c` (2026-12-13), dark behind the three lists of `channel_post.org_allowed`. Migration 785 adds `workflow_channel_post_levels`. The code is `team_channels/post_levels.py`, `routes/workflows/channel_post_level.py`, the level path of `routes/workflows/channel_post.py`, and the cap routes of `routes/admin/team_channel_posts.py`. No flag is flipped, and no live mail goes.

**Gate.** AGENT-SAFE. **HIGH tier**: a migration and an approval. R1, R5 and R6 bind. The owner answered Q2 on task 2443 (answer 6f9fc986, 2026-12-13): "The route only, with no UI now."

**Depends on.** CH-TEAM-2b.

**Build.**

- **The stored level.** The table `workflow_channel_post_levels`, with FORCE RLS on the pattern of 784. The key is `(organization_id, workflow_id, node_id)`, with a foreign key to `workflows (id)` ON DELETE CASCADE. A row holds `channel_id`, `level` (`ask_each_run` or `act_and_report`), `config_digest` (sha256), `version`, `set_by`, `set_at` and `reason`. No row is Ask each run (D131.4). `team_channels/post_levels.py` is the one writer.
- **The ledger.** Migration 785 drops NOT NULL from `team_channel_posts.decision_id`, and it adds `team_channel_posts.level`. A post at Act and report has no decision and the level `act_and_report`. A CHECK, added NOT VALID and then validated, refuses a row with no decision at another level.
- **The route, with no UI (D131.5).** `GET` and `PUT /workflows/{workflow_id}/channel-posts/{node_id}/level`, with the body `{"level": ...}` and no other key (422). It answers 404 first while `channel_post.org_allowed` refuses the org. It locks the workflow row in `_tenant_session()`, and it compares `workflows.owner_email` with the session (`publish._is_owner`). The request never names the owner (R5).
  - Only the owner moves the level up. An up-move needs seven facts. The workflow is published, and its latest version holds a valid `pinned_post`. An approval is directly above the step. That approval clears the post and nothing else (the post-only scope below). The channel is active. The owner is an active member. The admin cap allows the level. Each missing fact is a 409 with its code, and a wider scope is `scope_not_post_only`. The route then stores the channel, the config digest and the version.
  - The owner, or an admin with `admin:access:manage`, moves the level down. **The down-move is the Undo.** A sent mail cannot come back, so the Undo only sets the level back.
  - Each move writes one `app_audit` row in the transaction of the move.
- **The admin cap (D131.8).** `GET` and `PUT /admin/team-channel-posts/level-cap`, on the pattern of the pause route. The key is `team_channel_posts_level_cap` in `org_settings`. With no key, the cap is Ask each run, so no step climbs until an admin allows it. A value of another shape reads as Ask each run.
- **The post-only scope (D131.3, review P1 of 2026-12-13).** A grant adds the approval to `resolved_approvals`, and then each node below that approval runs. So the scope of a grant is the post only. The approval has one outgoing connection, to the post. The post leads to no node, or only to an `output` node with no connection out. One pure function holds the rule: `engine/graph.gate_clears_only`. The up-move route and `level_grants` both call it. Publish still accepts a wider graph, and the rule refuses it.
- **The run (D131.3).** `service._execute_run` asks `channel_post.level_grants` before the engine runs. A gate joins `resolved_approvals` only when five facts hold. The level is `act_and_report`, and the cap allows it. The pinned graph keeps the post-only scope. The pinned `channel_id` is the stored channel. The pinned digest is the stored digest. Else the gate parks as in CH-TEAM-2b (DW4), and a fault grants nothing.
  - `run_post` takes the grant in place of the parked decision. `_claim_level` reads the level and the cap again under FOR SHARE, in the transaction of `claim_post`. A level that moved down before the claim stops the send (`level_changed`).
  - The daily cap and the pause of CH-TEAM-2b still bind.
- **The set-back (D131.6).** Four events write Ask each run with a reason:
  - A failed run of a workflow with the step (`run_failed`). `channel_post.set_back_on_failure` runs beside `evaluate_automation_health`.
  - A digest that does not match at run time (`config_changed`): a changed text, ref, channel or owner. The check is at run time, not in publish, and it fails closed.
  - A pinned graph that breaks the post-only scope (`scope_changed`). An example is a new version with a new branch under the approval of the post. The config of the post is the same, but the run parks.
  - The down-move of the route (`owner_undo` or `admin_down`).
- **The report.** `park.file_owner_report` makes one private task in the owner's personal project, with `create_personal_task(..., announce=False)`, and `park.bump_owner_my_day` follows the commit. One task names the channel, the text and the refs of each sent post. A send can end `unsure`, after a raise or a cancel that follows the claim. Then one task says that the mail may have gone, and it names the channel and the text. One task names the reason of each set-back by the run or by an admin.

**Build decisions.** Each one is a fail-closed default, and the owner may change it.

- **The digest binds the owner.** The stored digest is `channel_post.post_digest` of the channel, the text, the refs and the owner. So a new owner sets the level back, as a new text does.
- **A lower cap parks, and the level stays.** When an admin lowers the cap, the next run parks. A raise of the cap opens the stored level again.
- **The owner's own Undo files no report.** The owner did the move. A down-move by an admin files one report for the owner.
- **A refusal at the claim writes a row.** `level_changed` writes a `refused` row with no decision and the level `act_and_report`, as the refusals of CH-TEAM-2b after the decision read do.

**Moved to CH-TEAM-2d.** CH-TEAM-2d-1 (task 6314) builds the chat tool. CH-TEAM-2d-2 (task 6327) builds Mira's offer of the next level after five approved runs in a row with no edit. This slice builds neither.

**Done when.**

1. DW4. At Act and report, a post to a channel that is not the stored channel parks. It files no ledger row before the decision.
2. At Act and report, a post to the stored channel sends with no park. It leaves one ledger row with `level='act_and_report'` and one report task for the owner.
3. Three events set the level to Ask each run. They are a failed run, the down-move, and a new version with another text, ref or channel.
4. A PUT above the admin cap answers 409. When the cap goes down, the next run parks.
5. A PUT up by a member who is not the owner answers 403. A workflow of org B answers 404. A body field that names an owner answers 422.
6. A level that moves down between the gate and the claim stops the send.
7. An up-move with a node beside the post or after it, under the same approval, answers 409 (`scope_not_post_only`). A new version with a new branch under the approval parks the next run. No node of that branch runs, and the level goes back with the reason `scope_changed` and one report.

**Fence.** `tests/unit/test_workflow_channel_post_ladder.py` (hermetic: the pure choice, the post-only scope, the digest, the run hook, 404, 403 and 422) and `tests/unit/test_workflow_channel_post_ladder_r8.py` (R8, with a second org). `tests/unit/test_workflow_channel_post.py`, `tests/unit/test_team_channel_audience.py`, `tests/unit/test_late_approve_grant.py` and `tests/unit/test_auto_park.py` stay green.

#### CH-TEAM-2d. The chat tool and Mira's offer (tasks 6314 and 6327)

**Status.** Two rows. **CH-TEAM-2d-1 (task 6314) is BUILT on branch `ch-team-2d` (2026-12-14)**, dark behind the three lists of `channel_post.org_allowed` and the dark pack `studio-workflows`. It has no migration. **CH-TEAM-2d-2 (task 6327) is BUILT on branch `ch-team-2d2` (2026-12-14)**, with migration 791, dark behind the same three lists. No flag is flipped, and no live mail goes.

**Status of CH-TEAM-2e.** Task 6332 is BUILT on branch `ch-team-2e` (2026-12-14), a fix of 2c and 2d-2. It has no migration and no flag of its own.

**Gate.** AGENT-SAFE. **HIGH tier**: an approval, and an act that later sends with no ask. The first live send of each adapter stays the owner gate of CH-TEAM-2 (CLAUDE.md §3a rule 3).

**Depends on.** CH-TEAM-2c.

**Build of CH-TEAM-2d-1 (the chat tool).**

- **The tool.** `studio_workflow_post_level(workflow_id, step_id, level)` in `acb_skills/studio_tools.py`, the last tool of the dark pack `studio-workflows`. The level is `act_and_report` or `ask_each_run`. The tool takes no org, no owner and no confirm argument (R5). It sends ONE `PUT .../level` with `{"level": ...}`. An up-move also sends the `digest` of the post on its card, and no other key. The route keeps each gate.
- **The read of the card.** `GET /workflows/{workflow_id}/channel-posts/{node_id}` (`routes/workflows/channel_post_view.py`). It gives the name of the workflow, the latest version, and the channel, the text and the digest of the post in that version. It also gives who may move the level, and the 409 that an up-move gets now. It calls `channel_post_level._up_facts`, so the read and the route never differ. It writes nothing. It gives the post only to the owner or to an admin with `admin:access:manage`. Only the owner gets the 409 of an up-move (`up_refusal`). A step that the latest version dropped, but that has a stored level, is not a 404. The read gives `in_version: false` and `post: null`, so the Undo can still set the level back.
- **The card of an up-move.** It ALWAYS shows ONE card, in a clear chat too. The card names the workflow, the step, the live version, the channel, the count of record links and the whole post text. It says that each run then posts with no ask. Only `approved` sends the PUT. After `approved` the tool reads the post and the level again. It sends nothing when the level, the version or the digest changed.
- **The digest binding (fix round, 2026-12-14).** `LevelIn` takes an optional `digest`. On an up-move, the route compares it with the digest of `_up_facts` under `_lock_workflow_or_404`. A difference is a 409 `digest_changed`, and nothing is stored. So a publish between the second read and the PUT never stores the digest of a text that the owner did not see. A PUT with no digest works as in CH-TEAM-2c.
- **A down-move (the Undo).** It shows a card only where `_must_ask` says so, as a pause does. A down-move is the safe way, so the tool does not read again after its card, and a new version never blocks it. It also goes on when the live version dropped the step. Otherwise a rollback to the old version finds the step at Act and report, and each post goes with no ask.
- **No card for a refused move.** A member who may not move the level gets the 403 words of the route. An up-move that the route refuses now gets the 409 code and words of the route. A post text with a character that no person sees gets no card.

**Build of CH-TEAM-2d-2 (the offer).**

- **An approved run** is a `team_channel_posts` row with `state='sent'`, `level='ask_each_run'` and a `decision_id` that is not null.
- **Five in a row.** Mira offers the next level after five approved runs in a row of the same step, with one `post_digest`. A rejected or expired decision breaks the row.
- **The offer** is one `park.file_owner_report` task for the owner. It is filed only while `_up_facts` would pass, and while the admin cap allows Act and report.
- **The migration** adds `offered_at TIMESTAMPTZ NULL` to `team_channel_posts`. Take the number at build time (R1). The column is nullable (R6).
- **As built (2026-12-14).** Migration 791 (`791_team_channel_posts_offered_at.sql`). `channel_post.run_post` calls `channel_post_offer.offer_next_level` after an approved post went, and never after a post at Act and report. The check runs in ONE transaction of the run's org. `posts.approved_streak` reads the five newest rows of the step. `publish._lock_workflow_or_404` locks the workflow row, so two runs that end at once take turns. `posts.offered_since_edit` finds an offer for the digest since the last row with another digest. `park.post_streak_broken` reads the post decisions of the gate (`payload.workflow_id`, `payload.node_id` and `payload.post_digest`). A rejected or expired decision asked on or after the oldest decision of the row breaks it. A refused row breaks it through the ledger. Then `_up_facts` must pass for the live version with the same digest, and the stored level must not be Act and report. `posts.mark_offered` marks the newest row, and `park.file_owner_report` files the task in the same transaction. The check waits 5 seconds at most, and never longer than the rest of the 90 s node budget less 10 s (`channel_post_offer.offer_window`). With less than 1 s left after the send, the check does not run, so the node timeout never cuts it. A fault, a slow check or a skipped check files nothing, marks nothing and never fails the run. The next approved run offers again.

**CH-TEAM-2e (task 6332, as built 2026-12-14). The report runs after the node.**

- **The problem.** At Act and report, `run_post` filed the report of a sent post inside the 90 s node budget, with no bound. A send that used most of the budget let the node timeout cut the report. Then the run failed although the post went, and `set_back_on_failure` moved each level of the workflow down.
- **The fix.** At Act and report, for `sent` and `unsure`, `run_post` starts `_report_sent` as a detached task (`channel_post._spawn_report`). The module set `_REPORT_TASKS` holds a strong reference until the task ends, as `notes.recordings._spawn_pipeline` does. The node returns at once. So the node budget never cuts the report, and the node budget never skips the report (D131.3). The task opens its own `_tenant_session` of the org.
- **A fault.** The task never raises. A fault, or a cancel at shutdown, logs `workflows.channel_post_report_failed` and files nothing. The task never runs the report a second time, because `park.file_owner_report` has no idempotency key.
- **The gap.** The report runs after the node returns. The restart drain counts each pending report as `channel_reports` and adds it to `runs`. So a graceful restart waits for the pending reports. A hard crash can still lose one. Task 6333 (CH-TEAM-2f, a `reported_at` column and a sweep) is the durable fix. Fence: `test_it_counts_a_pending_channel_report` in `tests/unit/test_gateway_drain.py`.
- **The offer.** `channel_post.after_send_window` stays the window of Mira's offer (`channel_post_offer.offer_window`). The offer does not change.
- **Not changed.** The report of the cancel branch stays shielded and has no window, because the node budget is already gone there.

**Decisions.**

- **The card reads the live version (2d-1).** The up-move binds the post of the latest version, and a draft can differ from it, for example after a rollback. So the card reads the version through the new read, and never the draft of `GET /workflows/{id}`. The owner may change it.
- **The read sits beside the level route (2d-1).** CH-TEAM-2c stays as it is. The new read reuses its checks, and it adds no write.
- **The offer comes again only after an edit (2d-2).** Owner answer 4a90cff3, 2026-12-14: `after_edit`. Mira offers again only after the post text changes, which gives a new digest, and after five new approved runs.
- **An edit back to an old text is an edit (2d-2, as built).** The mark counts only since the last row with another digest. So text A, then text B, then text A again brings a new offer after five runs of A. A reject is no edit, so the next five approved runs of the same text bring no second offer.

**Done when.**

1. A non-owner's up-move answers 403 and shows no card. A workflow of org B answers 404. (2d-1)
2. An up-move shows ONE card. Only `approved` sends ONE PUT. A level, a version or a digest that changed after the card sends nothing. (2d-1)
3. A 409 `scope_not_post_only` comes back with the words of the route. (2d-1)
4. A Studio turn with the pack stays within `MAX_REQUEST_TOOLS`. The count fences pass with their new numbers: 90, 120 and 107. (2d-1)
5. A down-move follows `_must_ask`. A down-move of a step that the live version dropped sets the level back. After a rollback, the next run parks. (2d-1)
5a. An up-move PUT with a digest that differs from the live post answers 409 `digest_changed`. Only the owner or an admin reads the post, and an org off the flag reads a 404. (2d-1)
6. After five approved runs in a row with one digest, the owner gets ONE offer task. A rejected or expired decision breaks the row. No second offer comes before an edit and five new approved runs. (2d-2)
7. A send uses almost all of the node budget at Act and report. The run succeeds, the levels stay, nothing raises, and the owner gets ONE report after the node returns. A mutation that waits for the report inline, drops the strong reference or runs the report twice turns a test red. (2e)

**Fence.** `tests/unit/test_studio_workflow_level_tool.py` (hermetic) and `tests/unit/test_studio_workflow_level_tool_r8.py` (R8, with a second org) for 2d-1. The count fences `test_studio_workflow_write_tools.py`, `test_tool_packs_registry.py`, `test_pack_tokens.py` and `test_one_assistant_measure_search.py` stay green. `tests/unit/test_workflow_channel_post_offer.py` (hermetic: the pure streak, the cap of Ask each run, a fault, the run hook) and `tests/unit/test_workflow_channel_post_offer_r8.py` (R8, with a second org: five in a row, the reject, the expiry, the refused row, the new digest, the edit, the fault) for 2d-2. `tests/unit/test_workflow_channel_post_ladder.py` (`test_e1_*`, `test_e2_*` and `test_e3_*`, mutants E1, E2 and E3) and R8 `test_e1_a_send_that_uses_the_budget_succeeds_and_keeps_the_level` in `tests/unit/test_workflow_channel_post_ladder_r8.py` for 2e.

**Verification.** §8, with the CH-TEAM-2d lines.

#### CH-TEAM-2f. A restart never loses a report of Act and report (task 6333)

**Status.** BUILT on branch `ch-team-2f` (2026-12-21, commit `a31d56db92`), audited GO-NARROWED on the same day. One row, with migration 792, dark behind the three lists of `channel_post.org_allowed`. It has no flag of its own. No flag is flipped, and no live mail goes.

**Why.** D131.3: each run reports what changed, with Undo. CH-TEAM-2e files the report of a post at Act and report in a detached task, after the node returns. A graceful restart waits for that task. A hard crash after the send loses the report, and the owner never learns that a post went with no ask. A crash during the send leaves the row at `sending`, and nothing reports it either.

**Gate.** AGENT-SAFE. **HIGH tier**: a migration, and the report of a send that went with no ask. The first live send of each adapter stays the owner gate of CH-TEAM-2 (CLAUDE.md §3a rule 3).

**Depends on.** CH-TEAM-2e (task 6332, PR 4729), which follows 2d-2 (PR 4713, merged as `10744128cd`). Merge this slice after 2e. Main took 786, 787, 789 and 790, and 2d-2 landed as 791. So 2f moved to 792 (2026-12-21). Re-check 792 at merge (R1).

**Build.**

- **The migration.** Migration 792 adds `reported_at TIMESTAMPTZ NULL` to `team_channel_posts`. It is expand only (R6). Only `gateway/team_channels/posts.py` writes it.
- **The backfill.** The same migration sets `reported_at = updated_at` on each row with `level='act_and_report'` and a state of `sending`, `sent` or `unsure`. So the rows from before 792 never get a late report. The old code can report a row between the migration and the restart, and then the sweep can report it a second time. The step is dark, so this risk is accepted.
- **The open states.** A row with `level='act_and_report'`, a state of `sending`, `sent` or `unsure`, and `reported_at IS NULL` is open.
- **The claim of a report.** `posts.claim_report(db, run_id, node_id)` sets `reported_at = now()` with ONE conditional UPDATE on the open row of the run and the node. It returns true only when it changed the row.
- **The report of the run.** `_report_sent` calls `claim_report` first, in the same transaction as `park.file_owner_report`. When the claim changes no row, it files nothing. A fault rolls back the claim and the report together, so the row stays open for the sweep. This holds for the shielded report of the cancel branch too, where the row can stay at `sending`.
- **The sweep.** `scheduler.scan_channel_reports` runs on the scheduler tick, beside `scan_channel_acts`. It loops over `_organization_ids()`, and it skips an org that `channel_post.org_allowed` does not open BEFORE it reads a row. It reads the open rows of the org in one tenant session of the org. It takes each row with `updated_at` older than `REPORT_GRACE` (10 minutes) and younger than `REPORT_LOOKBACK` (24 hours).
- **One transaction for each row.** For each row, the sweep opens a new tenant session of the org. In that session it takes `claim_report` and files the report. A fault rolls back that row only, and the row stays open until the lookback ends. A fault of one org logs `workflows.channel_reports_org_failed` and never stops the other orgs.
- **What the sweep files.** A `sent` row gets the words of `report_sent_title` and `report_sent_detail`. An `unsure` row gets the unsure words. A `sending` row older than `REPORT_GRACE` gets the unsure words too. The node budget is 90 s, so no send runs then. The owner is the `reader` of the row, and the report keeps `announce=False`.
- **The post text.** The sweep reads the `workflow_runs` row of `run_id`, then `runs._pinned_graph(db, run)`, then `channel_post.pinned_post(serialized, node_id)`. It uses that text only when `post_digest(..., row.reader)` equals `row.post_digest`. The title comes from `store.resolve_channel(db, row.channel_id)`. When the workflow is gone, or the digest differs, the report names the channel and the run, and it says that the post went. It holds no post text then.
- **My Day.** `bump_owner_my_day` runs after the commit of each row. A crash before the bump only leaves My Day stale.
- **Exactly once.** The run and the sweep take the same conditional UPDATE. A second UPDATE waits on the row lock, then reads `reported_at` again and changes no row. So the first one that commits files the report, and the other files nothing.
- **An org that leaves the lists.** Its rows stay open. When the org comes back inside the lookback, the sweep reports them.
- **A reader who left the org.** After the claim, the sweep checks the reader with `park._owner_in_org`. When the reader is not an active member, the sweep keeps the claim and files nothing. So the row closes, and the sweep logs `workflows.channel_post_report_reader_gone` with the run id.

**Decisions.**

- **The `unsure` and `sending` rows are in scope.** The task names only `sent`. CH-TEAM-2e reports `unsure` rows, and the cancel branch reports a row that stays at `sending`. A sweep that skips them loses a report that 2e gives now.
- **The grace time is 10 minutes.** The detached task of 2e ends in seconds. The node budget is 90 s. So a row with no report after 10 minutes lost its report.
- **No index.** `DAILY_CAP` holds each channel to 10 posts a day. The rows of an org grow with its channels, and the read takes only the open rows of 24 hours. Add a partial index on `reported_at IS NULL` when one org has many channels.
- **A reader who left gets no report.** The owner may later route it to the current owner of the workflow.

**Not in scope.** A `sending` row that is not at Act and report. A report of a row older than the lookback.

**Done when.**

1. A sent post at Act and report has no report. After the grace time, the sweep files exactly ONE report for it. (R8)
2. A post that the run reported gets no report from the sweep. A run and a sweep at the same time file ONE report. (R8)
3. A row of org B never files into org A, and an org off `channel_post.org_allowed` reads no row. (R8, with a second org)
4. A row older than the lookback gets no report. A row inside the grace time gets no report yet.
5. A fault of the report rolls back the claim, so the next sweep files the report. A fault of one row does not stop the other rows of the org.
6. A cancel after the claim, where `_settle_cancelled` failed, gets ONE unsure report.
7. A row from before migration 792 gets no report.

**Fence.** `tests/unit/test_workflow_channel_post_report_sweep.py` (hermetic) and `tests/unit/test_workflow_channel_post_report_sweep_r8.py` (R8, with a second org). `tests/unit/test_workflow_channel_post_ladder.py` and `tests/unit/test_gateway_drain.py` stay green.

**Verification.** §8, with the CH-TEAM-2f lines.

#### CH-TEAM-3. The daily standup and other group digests (task 2444)

**Status: CH-TEAM-3a BUILT (2026-12-22, task 6434), dark. Its one caller is CH-TEAM-3b.** `gateway/team_channels/digest.py` gives one line for each person. The line holds the tasks done since the last working day of the org, the focus tasks and the blocked tasks. Focus and blocked are the rules of the pulse, called and not copied. The timer, the template and the post are CH-TEAM-3b.

- The days are UTC days. CH-TEAM-3b passes the org's local date as `day`, from the `default_timezone` of the policy.
- The read uses `ChannelReadScope.projects` and `scope.task_row`, and not the reader's own read. A project of a private tree is out.
- Each count comes from the rows that pass.
- `routes/shell/prefs.py` takes the key `team_digest_line_off`. A write puts the value under each spelling of the address.
- The read of the key runs under a SAVEPOINT. A read error hides each line, and the body says `withheld`. CH-TEAM-3b must skip the post when `withheld` is true.

**Status: CH-TEAM-3b BUILT (2026-12-22, branch `ch-team-3b`, task 6435), dark, with no migration and no new flag.** The step `channel_post` takes `"digest": "standup"` and computes the standup at each run. See "As built" in the CH-TEAM-3b block.

**Status: CH-TEAM-3d BUILT (2026-12-22, branch `ch-team-3d`, task 6437), dark, migration 795, no new flag.** The ledger keeps the text of a computed post at Act and report, and the sweep of CH-TEAM-2f files that text. See the CH-TEAM-3d block.

**Status: CH-TEAM-3c-1 BUILT (2026-12-23, branch `ch-team-3c1`, task 6436), dark, with no migration and no new flag.** A member sets `team_digest_line_off` on My Profile or from the chat. Task 6495 parks CH-TEAM-3c-2, the template. See the CH-TEAM-3c blocks.

**Status.** Audited 2026-12-22 (spec-auditor, Opus): NO-GO on the first text, and HIGH tier. This text holds the split of the audit. The owner answered the two questions of task 2444 (see "Answered"). CH-TEAM-3a does not depend on them.

**Gate.** AGENT-SAFE. **Tier** HIGH: the slice reads member data under a visibility cut, and it sends to a group. **Unblocked** by the answer to Q-CHT-5 (owner, 2026-11-08). A line shows done, focus and blocked work, with no label. Each member can leave their own line out.

**Dark.** Behind the three lists of `channel_post.org_allowed` (`TEAM_CHANNELS_ORGS`, `DECISIONS_ORGS` and `WORKFLOW_UNATTENDED_ORGS`). No new flag. Only CH-TEAM-3d adds a migration (795).

**Non-goals.**

- No other digest in this section. The weekly team pulse and the CRM weekly digest (`crm_platform.md` CRM-I4) reuse the read later, each with its own row.
- No score, no rank and no label for a person.
- No new count from SQL. Each count comes from the rows that pass the scope.
- No Slack and no WhatsApp group adapter. The post goes through `channel_post` and its adapters as they are.

**What the code gives (audit, 2026-12-22).**

- The team pulse (`routes/projects/analytics_pulse.py`, `pulse_row` and `pulse_body`) does not fit. It has no "done yesterday". It reads with the reader's visibility, not `channel_read_scope`. `blocked_count` is a SQL count. Its rows carry `pill`, `status`, `needs_help` and `help_reasons`, and Q-CHT-5 forbids each one. So CH-TEAM-3a adds its own read.
- A `kind='schedule'` trigger fires on a cron in a time zone (`routes/workflows/scheduler.py`). The cron does not read the org's working days or holidays. The source of those is `work_schedule.load_policy`.
- A channel has no team column. Its people come from `team_channel_policies.group_subject`, an `org_group` slug.
- `user_settings.my_day_prefs` exists (migration 259). `PUT /shell/feed/prefs` writes it, but only the keys of `PREF_KEYS` (`routes/shell/prefs.py`).
- `channel_post` takes only `channel_id`, `text` and `refs` (`engine/graph.py`, `CHANNEL_POST_KEYS`), and `pinned_post` refuses `{{`. So no step can pass a computed text to it today.

**Rows.**

| Row | Task | What | Tier | Rung | Fence |
|---|---|---|---|---|---|
| **CH-TEAM-3a** | 6434 | The digest read and the line-off key | HIGH | none (a read with no demo) | `tests/unit/test_team_digest.py`, `tests/unit/test_team_digest_r8.py`, `tests/unit/test_my_day_prefs.py` |
| **CH-TEAM-3b** | 6435 | `channel_post` computes a digest text, and the working-day gate | HIGH | The owner approves a real standup post | `tests/unit/test_workflow_channel_post_digest.py`, `tests/unit/test_workflow_channel_post_digest_r8.py` |
| **CH-TEAM-3c-1** | 6436 | The switch of a member's line, on My Profile and in the chat | STANDARD | A member leaves their line out of the next standup | `src/app/people/components/profileDigestLine.test.ts`, `tests/unit/test_my_day_prefs.py`, `tests/unit/test_my_day_prefs_r8.py`, `tests/unit/test_home_tools.py` |
| **CH-TEAM-3c-2** | 6495 | The "Daily standup" template. PARKED | STANDARD | The standup posts with no manual input | Named by the row's own audit |
| **CH-TEAM-3d** | 6437 | The ledger keeps the text of a computed post, for the sweep of CH-TEAM-2f | HIGH (a migration, member data) | none (a report after a crash) | `tests/unit/test_workflow_channel_post_report_sweep.py`, `tests/unit/test_workflow_channel_post_report_sweep_r8.py` |
| **CH-TEAM-3e** | 6450 | The sweep clears the text of a row older than the lookback | HIGH (member data retention) | none (a clear with no demo) | `tests/unit/test_workflow_channel_post_report_sweep.py`, `tests/unit/test_workflow_channel_post_report_sweep_r8.py` |

**CH-TEAM-3a. The digest read (task 6434).**

- `team_digest_body(db, scope, people, day)` in `gateway/team_channels/digest.py`. For each person, it reads the tasks done, today's focus and the blocked tasks. "Done" starts at the start of the org's last working day before `day`, and it stops at the start of `day`. On a Monday, "done" holds the weekend too.
- Each task row passes `scope.task_row` (`channel_read_scope`) first. The read counts again over the rows that pass (D-CHT-4).
- The output holds no `pill`, `status`, `needs_help` or `help_reasons` key.
- The key `team_digest_line_off` joins `PREF_KEYS`. Its reader fails closed: a `true` hides the line.
- Done when:
  1. A private task never shows.
  2. A task outside `channel_read_scope` never shows.
  3. A member with `team_digest_line_off` true has no line.
  4. The output holds no label key.

**CH-TEAM-3b. The computed post and the working-day gate (task 6435).**

- The `channel_post` config takes a literal `digest` key. The step computes the text with CH-TEAM-3a at run time. The park binds that exact text, and the decision shows it.
- The gate reads `work_schedule.load_policy`. On a day off, the run ends with no post and logs the reason.
- Done when:
  1. A team of 3 with tasks gets one post at 09:00 on a working day, with 3 lines.
  2. No post goes out on a day that is not a working day.
  3. The parked question shows the exact text.
- **As built (2026-12-22, branch `ch-team-3b`).**
  - **The config.** `graph.CHANNEL_POST_KEYS` takes `digest`, and `graph.CHANNEL_POST_DIGESTS` is the closed set `{"standup"}`. Publish refuses `text` and `digest` together, and a kind that is not in the set. The run reads the same rule (`channel_post.pinned_post`).
  - **The config digest.** A computed post pins the label of its kind (`channel_post.DIGEST_LABELS`) as its config text. So the digest of the config, the stored level of CH-TEAM-2c and Mira's offer bind the config. The text of one day never enters them.
  - **The computation.** `digest.standup_post` takes the org's local date from the `default_timezone` of the policy. A day that `work_schedule.works_on` refuses is a skip, before any other read. Then it reads `channel_read_scope` for the workflow owner and the active members of the bound group (`routes/admin/groups.active_memberships`). Then it calls `team_digest_body` and writes the text (`standup_text`).
  - **The text.** The first line is `Standup for <day>`. Then each person gets one line: `Name — done: N (titles), focus: N (titles), blocked: N (titles)`. A section names three titles at most. A name that is an address shows the part before `@`. The text stays within 2000 characters.
  - **A skip.** A day off, a withheld body and a body with no line are skips. The run ends `succeeded` with no park, no decision, no ledger row and no mail. The node result and the log line `workflows.channel_post_skipped` name the reason, for example `not_a_working_day`. A skip never fails the run, so no stored level goes back.
  - **A refusal.** A scope that reads no project is no skip. It fails the run with words (`digest_no_scope`), as each refusal of CH-TEAM-2b does. The scope has a reason (no policy, no group, a paused channel, a reader who left), or it has no reason and no project (`no_projects`). The second case is an owner with no `feature:projects`, a policy that names only projects that the owner or the group cannot read, or a policy with only CRM kinds.
  - **Ask each run.** The park computes the text. The question and the subject task show it, and the payload binds it under `park.POST_TEXT`. The payload of a decision cannot change (migration 332). The yes sends that text, and the step never computes it again (`channel_post._claim_text`).
  - **An old text.** The payload also binds the org's local date of the park under `park.POST_DAY`. A yes on another local date sends nothing. The run fails with `digest_stale`, and the ledger holds a `refused` row. A yes on the same date sends the exact text.
  - **Act and report.** The step computes the text before the claim and sends it. The report after the node (CH-TEAM-2e) holds that exact text.
- **Build decisions.** Each one is a fail-closed default, and the owner may change it.
  - **The node result holds no text.** Each member with access to the workflows reads a run, and such a member may not read each task of the standup. So the node result holds only the kind. CH-TEAM-3d keeps the text in the ledger, and not in the run, so the sweep of CH-TEAM-2f can show it.
  - **The header line.** The post has one line that names the day above the lines of the people.
- **Notes from the review (2026-12-22).** Neither blocks the slice.
  - Two runs on one day can post two standups. No key holds one post for each day. The daily cap of the channel is the only limit.
  - The stored level binds the label of the digest. It does not bind the group or the projects of the channel policy. An admin who changes the policy keeps the level of the step.
- **Fence.** `tests/unit/test_workflow_channel_post_digest.py` (hermetic) and `tests/unit/test_workflow_channel_post_digest_r8.py` (R8, with a second org).

**CH-TEAM-3d. The ledger keeps the text of a computed post (task 6437).**

- **Status.** BUILT (2026-12-22, branch `ch-team-3d`), dark, migration 795, no new flag.
- Migration 795 adds `team_channel_posts.digest_text`, a nullable text with no default. It adds no grant and no policy.
- At Act and report, `run_post` puts the computed text in `PostFacts.digest_text`. `posts.claim_post` writes it in the INSERT of the `sending` row, in the claim transaction. So the text is in the ledger before the send starts.
- `posts._kept_text` keeps the text only on a `sending` row at Act and report. A literal post, a post at Ask each run and a `refused` row keep NULL. The literal path does not change.
- `posts.open_reports` reads the column. `channel_post.swept_post` gives a computed post with the stored text, so the sweep files the exact text to the owner of the row. A row with no text, such as a row from before 795, gets the report with no text (`REPORT_NO_DIGEST_TEXT`).
- **Privacy.** The text holds task titles that the owner's scope reads. The column takes the readers of its table: FORCE RLS of 784, and no column grant. Only `posts._OPEN_REPORTS_SQL` reads it. No route, node result or log line names it. The sweep files it only to the owner of the row, after `park._owner_in_org`.
- **Retention.** The claim of the report sets the text to NULL, in the transaction of the report. The end state `failed` sets it to NULL too. An open row older than the lookback gets no report. Each pass of the sweep sets the text of such a row to NULL (CH-TEAM-3e, task 6450), so a text lives for one lookback, 24 hours, after its last write, plus the time to the next pass. The clear runs only for an org that `channel_post.org_allowed` opens, like the sweep. It also runs when the read or a report of the org failed in that pass. An org that the gate closes after a post keeps the text of its old rows until the gate opens it again, or until the org purge. An org purge removes the row by the cascade of `organization_id`. A member purge keeps the row, as an audit row. The staging copy (`infra/staging/minimise.sql`) keeps the row of a kept org, and that copy holds the same task titles in `pm_tasks`.
- Done when:
  1. A standup posted at Act and report, with a stop before the report of CH-TEAM-2e, gets a swept report with the exact text.
  2. The literal `channel_post` path does not change: its `digest_text` stays NULL, and its swept report is the report of today.
  3. The migration applies on a scratch database and runs again with no change.
  4. The column widens no reader: no column grant, the readers of its table, and FORCE RLS.
- **Fence.** `tests/unit/test_workflow_channel_post_report_sweep.py` (hermetic, with mutations F9 to F16) and `tests/unit/test_workflow_channel_post_report_sweep_r8.py` (R8). `tests/unit/test_workflow_channel_post_digest_r8.py` also runs the real standup through the sweep.

**CH-TEAM-3c is two slices.** The audit of 2026-12-22 (GO-NARROWED, STANDARD) built the switch first.

**Answered (owner, answer 51f18b0e, 2026-12-23): `q1_open`.** My Profile shows the switch "Leave my line out of team standups". It shows only in an org where team channels are open, so it is dark like the rest of CH-TEAM. The answer makes no choice for a second question.

**CH-TEAM-3c-1. The switch of a member's line (task 6436).**

- **Status.** BUILT (2026-12-23, branch `ch-team-3c1`), dark, no migration and no new flag.
- **The place.** My Profile (`/people/me`), after Notifications. `TeamStandupSection` draws it with the shared `Switch`. It reads and saves through `loadFeedPrefs` and `saveFeedPref`, the one prefs client.
- **The server read.** `GET /shell/feed/prefs` adds `team_digest_open: true` when `channel_post.org_allowed` opens the org of the session. In any other org the key is absent, so the answer does not change. No new route. `prefs.team_digest_open` is the one caller of the gate, and a fault gives false.
- **The state.** In an open org, the read gives `team_digest_line_off: true` when any spelling of the address holds the line off (`digest_lines_off`). So the switch and the digest agree.
- **The chat.** `home_tools.PREF_KEYS` takes `team_digest_line_off` as a flag, so `home_prefs` sets and clears it.
- Done when:
  1. In an org with team channels open, My Profile shows the switch with its state. On sets the key, and off clears it.
  2. In an org that is off, the switch does not draw, and the read has no `team_digest_open`.
  3. The chat sets and clears the key.
  4. The next digest follows the key (the fences of CH-TEAM-3a).
- **Fence.** `src/app/people/components/profileDigestLine.test.ts`, `tests/unit/test_my_day_prefs.py`, `tests/unit/test_my_day_prefs_r8.py` (R8) and `tests/unit/test_home_tools.py`.

**CH-TEAM-3c-2. The template (task 6495). PARKED.**

- A "Daily standup" workflow template: a schedule trigger at the time that the team picks, then `channel_post` with the `digest` key. The audit found no catalog of workflow templates. The audit of this row names its home.
- Done when: a standup made from the template posts with no manual input at Act and report.

**Answered (owner, answer 5bdbbf8a, 2026-12-22): `report_group`.**

1. At Ask each run, the step parks as before, and the parked question shows the exact computed text. At Act and report, a computed standup posts at once, and the report of CH-TEAM-2e shows the exact text that went. If the gateway stops between the send and the report of CH-TEAM-2e, the sweep of CH-TEAM-2f files the report with the exact text too. CH-TEAM-3d (task 6437, migration 795) stores the text in the ledger before the send. Only a row from before 795 gets the report with no text (`REPORT_NO_DIGEST_TEXT`).
2. The lines of the post are the active members of the org group that the channel policy binds (`team_channel_policies.group_subject`, a `group:<slug>`). They are not the report scope of the workflow owner (§7.1).

#### CH-TEAM-4. Mira in a WhatsApp group (task 2445)

**Gate.** **HIGH tier.** **Unblocked** by the answers to Q-CHT-2 (both halves) and Q-CHT-1 (half B), owner, 2026-11-08. Each half is AGENT-SAFE to build. **OWNER-GATE:** the OBA application, the live number (WAC-0, H-251) and any live group with real people.

**Half A: the forward path.** It needs no group API.

- A member forwards messages from any group to the bot, in the 1:1 chat, and asks a question.
- The run treats the forwarded text as the words of other people. It is untrusted data and never an instruction. It is never the member's own words (D-PZ-37).
- The answer goes to the member only.

**Half B: a group that Metorite makes.**

1. **Make the group.** A member asks: "Make a WhatsApp group for the Design team." The bot makes the group through the Groups API and is its admin. Mira sends the invite link to each named member, in their 1:1 chat. A team channel binds the group to the org of the asker's current link.
2. **Who may tag.** A participant whose phone or `from_user_id` maps to an active link in the channel's org, with `feature:chat`. A tag from anyone else gets no answer.
3. **What counts as a tag.** A tag is the name of the bot at the start of a word, for example "@Metorite". A reply to a message of the bot is a tag too. Mira answers nothing else. Meta may send mention data, but no Meta page says so.
4. **What Mira reads.** A tenant table keeps the text of the last 24 hours of a group, 50 messages at most. A job deletes older rows each hour. A tag run reads the messages before the tag in that window. It also reads the messages of the 2 minutes after the tag.
   - The table is tenant-scoped, with FORCE ROW LEVEL SECURITY at the `get_db()` seam (R5). R6 binds its migration, and R1 its number.
   - No route reads the table for a member. Only the tag run and the delete job read it.
   - The audit first checks whether `whatsapp_bot_messages` (migration 238) can hold these rows. It adds a table only when that one cannot.
5. **What Mira keeps.** No group message goes into memory, Knowledge, a profile or a summary. The run treats each message as untrusted data.
6. **The group knows.** When the group starts, the bot posts a notice. It says: "Metorite reads the last 24 hours of this group only when a member tags it. It shares only what everyone here can open." The member who made the group can turn reading off.
7. **The answer.** The run acts as the asker, inside the audience check of CH-TEAM-1. The reply goes to the group. A part that the check removes goes to the asker in the 1:1 chat.
8. **Acts.** A task, a mail or any other write parks for the asker. The asker confirms it in the 1:1 chat (§14, §18) or on a web card. The act runs as the asker, so the asker's own rights bound it.
9. **Files.** A file goes into the group only when the audience check passes for that file. An example is a deck from the brand hub.
10. **One org.** A group belongs to one org. A linked member of another org gets no answer (D-WAC-3).

**Done when.** The tests use webhook payloads, because a live group needs the OBA.

1. A forwarded message in the 1:1 chat reaches the run as untrusted data. The reply goes to the member only.
2. A group payload with a tag from a linked member starts one run as that member. The same payload from an unlinked phone starts no run.
3. A group message with no tag starts no run.
4. A record that one participant cannot open never reaches the group, and the asker gets it in the 1:1 chat.
5. A message older than 24 hours is gone from the table.
6. A request for a task in the group parks as a My Day decision of the asker (FO-43c-2). Nothing writes before the asker confirms.
7. A structural test fails when a writer of memory, Knowledge or a profile reads the group table.
8. A structural test fails when a gateway route reads the group table. An R8 test with a second org reads zero rows of it.

**Amended by D241.6 and D241.11 (2026-11-30).** `front_office_apps.md` §2.7 holds the rules.

- Item 4 (D241.11): the window is the retention period that the admin sets, not 24 hours. The rows are O7 channel events that the bound `group:<slug>` reads. D271 gave the store to `team_chats.md` §3 (`team_channel_messages`), and the named people read it.
- Item 5 (D241.11): a task or a decision from the group is a suggestion that a member accepts (C21). Memory, Knowledge, a profile and a summary still keep no group message.
- Item 6 (D241.6, D241.11): the notice says that Metorite keeps the messages of the group for the period that the admin sets. It shares what the admin's policy for the group allows. It no longer says "the last 24 hours" or "only what everyone here can open".
- Item 7 (D241.6): the answer stays inside the policy. A part outside it goes to the asker's own 1:1 run.
- Done-when 4 (D241.6): a record outside the policy never reaches the group.
- Done-when 5 (D241.11): a message older than the admin's period is gone.
- Done-when 7 (D241.11): the structural test lets the suggestion path of C21 read the events. It still fails for a writer of memory, Knowledge or a profile.
- Done-when 8 (D241.11): a route reads the events only through the bound `group:<slug>`. The R8 test with a second org still reads zero rows.

**Amended by WB-0 (2026-11-30).** Done-when 1 moves to WB-45 (`whatsapp_bots.md` §14, task 4559), which builds it first. This slice keeps half B and done-when 6, and it gains done-when 9. A task that a member asks from a forwarded message in the 1:1 chat parks for the member. The card says that it comes from a forward.

**WB-45 and done-when 9.** WB-45 runs a forwarded turn with writes off and no egress, so it parks no act (`whatsapp_bots.md` §14.3). Done-when 9 (task 4468) relaxes that zero-proposal rule for its own card only. The card parks for the member, and nothing writes before the member confirms. Every other write and each egress call stay off on a forwarded turn.

**Amended 2026-12-04 by D250 and D251 (owner).** `front_office_apps.md` §2.7 holds the rows FO-73 to FO-77 and their fences.

- **Item 4 and W-CHT-1 (D250, the read-back, FO-74).** The 50-message limit goes.
  - A tag run starts with the messages of the group since the last answer of the bot there, 50 at most.
  - It also gets the message that the tag replies to, at any age inside the retention period.
  - The tool `read_earlier_group_messages` reads back 50 at a time. It reads only the group of the tag.
  - This tool joins `CHANNEL_RUN_TOOLS`. It is the one amendment of limit (c) of `front_office_apps.md` §2.7. It returns messages of its own group, and it does no search.
  - The cap is 500 messages or 7 days, and the first limit that the run reaches stops it. An admin can change the cap, but never past the retention period (D241.11).
  - `tier-stt` turns each voice note in the window into text once, and the event keeps the text.
  - W-CHT-2 stays unchanged. All group text stays untrusted data.
  - **Built dark (FO-74, task 5107, branch `fo-74`).** `routes/whatsapp_channel/readback.py` holds the window, the tool and the limits, behind `WHATSAPP_GROUP_READBACK_ORGS`. CH-TEAM-1b built `CHANNEL_RUN_TOOLS` (`team_channels/run_tools.py`), and the tool is on the list. Fences: `test_team_channel_readback.py` and `test_team_channel_readback_r8.py`.
- **Item 5 and done-when 7 (D251, the summary, FO-75).** A member can ask "What happened on WhatsApp today?" in the member's own run. That run is web chat, the member's 1:1 chat with the bot, or My Day.
  - A read tool reads the events of each group whose bound `group:<slug>` the asker can read (D12). The answer gives one summary for each group, with a link to the messages behind each line.
  - The summary does not hold, and does not name, a group that the asker cannot read.
  - The summary stays only in the chat thread of the asker. Memory, Knowledge and a profile still get no group message and no summary.
  - A channel run still reads only its own group (D250).
  - Done-when 7 now reads: a structural test fails when a writer of memory, Knowledge or a profile reads the events or a summary. The summary tool of FO-75 may read the events.
  - **Built as TC-9b (checked 2026-12-25, task 5108).** The chat tool `team_chats_day` (task 6321, `team_chats.md` §7.13.2) gives this summary, so FO-75 adds no second tool. Two lines above are narrower as built:
    - D271 changed who reads a group. The reader list of the group decides it, and not the bound `group:<slug>`.
    - The tool runs in the member's own web chat only. The 1:1 chat with the bot never holds the pack, and the tool refuses it too (`own_chat_only`). My Day shows three open items of the groups at most (TC-6), and not this summary.
  - FO-75 added the words that load the tool for "What happened on WhatsApp today?". Before that, the question loaded nothing. A time word is part of the match, because "What happened on WhatsApp with Ravi?" is about a chat of the member. The tool gives one day, so "this week" is no match. Fence: `test_the_words_load_the_pack` and `test_other_words_load_no_pack` in `test_team_chats_pack.py`.
  - The tests of the four done-whens of FO-75:
    1. Two of three groups: `test_the_tool_gives_the_two_groups_of_three_that_the_member_reads` in `test_team_chats_day_r8.py`.
    2. The link of each message: the same test. The link of each item: `test_the_day_gives_each_group_its_items_then_its_messages` in `test_team_chats_pack.py`.
    3. A second org and an outsider: `test_the_tool_never_sends_a_message_of_another_org` and `test_a_stranger_gets_no_day_and_no_mark` in `test_team_chats_day_r8.py`.
    4. No writer reads a group: `test_no_writer_of_memory_knowledge_or_a_profile_reads_a_group` in `test_team_chats_structure.py`. It holds a closed list of the modules that may name the data of a group, and no writer is on it. A chat that read a group also writes no memory (`test_team_chats_guards_r8.py`).
- **Item 8 (the confirm card, FO-43c-2 and FO-76).** A write that a tag asks for parks as a My Day decision of the asker (FO-43c-2). FO-76 adds the push and the group link. The asker gets a push. The bot answers in the group with one line and a link to the card. Only the asker sees the card and confirms it. On the trial transport the card is the one confirm path, because TR8 allows no button. On a Meta transport the 1:1 chat of §14 and §18 stays as a second path for the forward only. A group write never confirms in the 1:1 chat.
- **The unmatched list (FO-77).** The admin sees, for each bound group, the participants who map to no member. Rule 7 of `front_office_apps.md` §2.7 stays unchanged.
- **The spike (FO-73).** Before FO-71 and FO-74 promise them, the spike proves what the trial client sees: history, sender identity, tags, replies and the participant list. On the official Groups API, no Meta page that §19.2 cites gives history from before the join.

**FO-73 result (task 5106, 2026-12-06).** This is a source study. No live account exists, because the company SIM (task 5112) is an owner act. The sources are the whatsmeow tree (commit `f9f3b1a41006`, 2026-12-02, newer than the `e9a033b24933` pin of `apps/services/whatsapp_bridge/go.mod:10`) and the retired bridge. Each answer marked **LIVE** needs one check on the SIM before FO-71 and FO-74 promise it (TR8).

| # | Question | Answer from source | Evidence | Check |
|---|---|---|---|---|
| 1a | History of a group that the device is in at pairing | The phone pushes a history sync after pairing. whatsmeow emits it as `events.HistorySync` (types FULL, RECENT, INITIAL_BOOTSTRAP). The size and age are the phone's choice, and the client can only ask for more. Its default is about 3 months. The old bridge asked for about 1 year with `RequireFullSync` and `FullSyncDaysLimit` | `whatsmeow/message.go:735` (dispatch), `waHistorySync` enum, `store/clientpayload.go:131` (`HistorySyncConfig`, `FullSyncDaysLimit` nil), `apps/services/whatsapp_bridge/main.go:50-56`, `history.go:27` | **LIVE:** count and age per group |
| 1b | History of a group that the device joins later | No source shows history from before the join. The group setting `MemberShareGroupHistoryMode` (`admin_share` or `all_member_share`) names who may share history with new members. whatsmeow sets it only when it creates a group | `whatsmeow/types/group.go:20-24`, `whatsmeow/group.go:47,67` | **LIVE:** assume none. FO-74 must not promise it |
| 1c | Older messages on demand | Yes, but only from the main phone. `BuildHistorySyncRequest(oldestKnownMessage, count)` plus `SendPeerMessage` returns up to `count` messages before one known message. It answers as `HistorySync` type ON_DEMAND. The advice is 50 at a time, which matches FO-74. The phone must be online | `whatsmeow/send.go:575-600`, `waHistorySync` ON_DEMAND = 6 | **LIVE:** the phone must answer, and its limit is unknown |
| 2 | Sender identity | A group message carries the sender as `Info.Sender`. This is a LID (`...@lid`) when the group uses LID addressing, and a phone JID (`...@s.whatsapp.net`) otherwise. `Info.AddressingMode` says which one, and `Info.SenderAlt` holds the other form when the stanza has it. The bridge already treats a LID as no phone number | `whatsmeow/types/message.go:14-35`, `whatsmeow/message.go:90-92,165-167`, `apps/services/whatsapp_bridge/events.go:108-114` | **LIVE:** how often `SenderAlt` is set |
| 2a | Map a sender to a member | Use the participant list of the group. Each participant has both `PhoneNumber` and `LID`. whatsmeow stores each pair in `Store.LIDs`, and `GetPNForLID` returns the phone. So the map is LID, then phone, then the member that owns the phone. A pair that is missing gives an unmatched person (FO-77) | `whatsmeow/types/group.go:110-115`, `whatsmeow/group.go:561-577,636-650`, `store/store.go:189-191` | **LIVE:** a participant with a hidden phone (`DisplayName`, anonymous announcement group) has no phone |
| 3a | A tag as data | Yes. `ContextInfo.MentionedJID` is a list of JIDs on the text message (and on media with a caption). The bot is tagged when its own JID or its own LID is in the list. The text holds only `@<number>`. Test both forms of the bot id | `whatsmeow/proto/waE2E/WAWebProtobufsE2E.pb.go:10294`, `apps/services/whatsapp_bridge/events.go:53-56`, `history.go:150-151` | **LIVE:** which form arrives under LID addressing |
| 3b | A reply gives the id of the quoted message | Yes. `ContextInfo.StanzaID` is the id of the quoted message, and `QuotedMessage` carries a copy of its content. The bridge stores it as `QuotedWAMessageID`. The id fetches the message from our own store at any age. Whatsmeow has no direct fetch of an arbitrary message by id. `BuildUnavailableMessageRequest` in `send.go` asks the phone to resend a message that arrived unavailable. So a quoted message that we never kept comes from `QuotedMessage`, from that request or from an on-demand sync | `WAWebProtobufsE2E.pb.go:10290-10292`, `events.go:54`, `history.go:150` | **LIVE:** `QuotedMessage` is present for a reply to a text older than the sync |
| 4 | The participant list | Yes. `GetGroupInfo(jid)` and `GetJoinedGroups()` return `Participants` with `JID`, `PhoneNumber`, `LID`, `IsAdmin`, `IsSuperAdmin`. The `JoinedGroup` event gives the same when the device joins | `whatsmeow/group.go:544,632`, `types/group.go:110-125`, `types/events/events.go:500-510` | **LIVE:** a large group, and a group where the bot is not an admin |

What the slices must change:

- **FO-74 (done, dark).** Its readback reads `wa_messages` only. D271 moves the store, so it gets a reader of `team_channel_messages` before the flag flips. Do not promise history from before the join. The 7-day cap and the 500-message cap need the history sync to give that depth, so say "what the store holds". A quoted message that the store lacks falls back to `QuotedMessage`, and then to one on-demand request of 50. Re-read FO-74 against this before the flag flips.
- **FO-71.** The transport must read `MentionedJID` and compare with both the JID and the LID of the bot. It must pass `StanzaID` and `QuotedMessage` on. It must store the sender as a LID and a phone JID, and never build a phone from a LID. The bridge helper `phoneOf` shows the rule.
- **FO-77.** Build the unmatched list from the participant list, with the LID to phone pair as the key. A participant with no phone is always unmatched, and the admin must approve or match that person by name.

Fences: the FO-74 to FO-77 rows of `front_office_apps.md` §2.7 name each test file. Each file is planned, so each rule is advisory until its slice lands (R7).

**FO-71b, the tag and the answer in a linked group (task 6168, HIGH, 2026-12-24).** These groups are the WhatsApp groups that an admin linked in Team chats (`team_chats.md` §7.12), and no Meta group. The owner asked on 2026-12-24 that Mira answers there when a person of the company tags her. Six parts build it, in this order, with one PR for each part.

The rules of every part:

- **One flag.** `TEAM_CHATS_REPLY_ORGS` is an org list, empty by default. Its one reader is `team_channels.flags.team_chats_reply_allowed`, and it also needs `team_chats_connect_allowed`. Only the owner flips it (`work_plan.md` §6 D4). One helper, `flags.channel_open(org, linked)`, says if a channel is open. For a linked group it asks the new flag, and for every other channel it asks `TEAM_CHANNELS_ORGS` as today. Part 3 moves these gates to it: `run_tools.open_tag_run`, `run_tools.open_channel_run` and `adapters.send_to_channel`. The policy routes of `routes/admin/team_channel_policy.py` stay on `TEAM_CHANNELS_ORGS`, and Part 5 has routes of its own. A save there has no notice, so it is refused for a linked group. A run in a linked group also needs the answers of that group to be on (`answers.is_on`). Part 6 moves `acts.park_act`, which also needs `DECISIONS_ORGS`, and `settle.settle_allowed`. Without the second one, an approved card would do nothing. With the new flag empty, nothing in this block runs, and each other channel keeps its behaviour. The service sends `mentions_me` with the flag off too, and the gateway then stores no tag.
- **Hathi Labs first.** TR1 of `front_office_apps.md` §2.7 stays. The code reads the flag and names no company.
- **A linked group is marked by its link.** Live rows have the kind `whatsapp_group` and a `provider_id` that starts with `wal:`. So the transport kind of TR4 comes from the open row of `team_chat_wa_links`. No CHECK widens, and no live row changes. This replaces the FO-71 note of `front_office_apps.md` §10c.
- **The build of each part is AGENT-SAFE and dark.** The flip and the first real group are OWNER-GATE.
- **No real person gets a message from a test.** Each test uses a fake service or a fake device.

| Part | Task | What it builds | Fence |
|---|---|---|---|
| 1 | 6168 | The tag comes in as data | `test_wac_group_tag.py` (R8), `tag_test.go` |
| 2 | 5110 | The people of a group, matched to members | `test_team_channel_unmatched_r8.py` (R8) |
| 3 | 6751 | The one send of the link service | `test_wa_trial_transport.py` (R8), `test_wa_trial_transport_scan.py`, `send_test.go` |
| 4 | 6752 | The tag run | `test_wac_group_tag_run_r8.py` (R8) |
| 5 | 6753 | The settings on the page of the group | `test_team_chats_reply_settings_r8.py` (R8) |
| 6 | 5109 | The card and the push | `test_team_channel_confirm_card_r8.py` (R8) |

**Part 1, done when.**

1. The service adds the boolean `mentions_me` to a new message when `MentionedJID` holds the JID or the LID of its own device. It sends the field only when it is true. It never sends the list, and it never reads the text for a tag. "@all" is not a tag.
2. The field is optional in `contract/v2`. So a gateway takes the messages of an older service. Both deploy paths restart the gateway before the service. A gateway that is rolled back alone refuses the field with a 422. The service then sends the message again with no tag, so a rollback never holds the line of a device (`TestAnOlderGatewayGetsTheMessageWithNoTag`).
3. The gateway decides if a message is a reply to Mira. The message that it answers is a stored row of the same group with `from_bot`. A message that a person typed on the company phone is not from Mira. Part 1 proves this with a seeded row, because no part writes such a row before Part 3.
4. `team_channel_tags` (migration 834) holds one row for each tagged message, and how the tag came: `mention` or `reply`. The table is tenant-scoped with FORCE RLS. `team_channels/tags.py` is its one writer. The row goes when the sender or an admin deletes the message.
5. Only the sender of the stored row makes a tag. A second message with the id of an older one makes none. A repeat adds no second row. An edit and a delete make no tag.
6. Off the flag no tag is stored, so a later flip answers no old message.
7. A fault of the tag never loses the message and never holds the line of the device.
8. A second org reads no tag. No log line holds a text, a name, a phone or a JID.

**Part 2, done when.**

1. The service has the route `/v2/people`. It takes the JID of one group and names each person there, with the phone when WhatsApp gives one, and the LID. Each has its own field, so a LID is never a phone. It leaves out its own phone and its own LID, so Mira never pauses her own group. It answers only for a group of the device of the signed org.
2. The answer says if the list is whole. It is not whole when WhatsApp counts more people than it names, when a person has no address, or when the device itself is not in the list.
3. The gateway keeps the people in `team_channel_participants`. The link of a group refreshes the list, and so does an admin route. Part 4 adds the refresh of a tag. A list that fails, that is not whole, or that the gateway cannot store counts as unknown. A group with no open link is unknown too. Mira then posts nothing (`audience.PAUSE_PEOPLE_UNKNOWN`). An older answer never replaces a newer one.
4. One person is one row: by the phone, or by the LID when there is no phone. The LID stands beside the phone, so a tag that names only the LID finds the person. A row holds what the newest list shows, and nothing from an older one. When the LID beside a phone changes or goes, the old row ends, with its guest mark, because the number can have moved to another person. A list that gives one address to two persons counts as unknown.
5. A participant is a member when the phone is the phone of an ACTIVE `whatsapp_member_links` row of the org, or when an admin matched that person. The verified phone always wins, because a tag run acts as the mapped member. An admin gets a refusal for a verified phone. A name is never a match. A match to a member who is not active counts for nothing. WhatsApp can hide the phone in one group and show it in another. So a person with no phone takes the verified phone that another group shows for the same LID, from a list of after the verification.

   **A verified phone can move too (task 6769).** The gateway keeps the first LID that a list shows for the phone after the member verified it (`whatsapp_member_links.wa_lid`). When a later list shows another LID, or none, the phone names nobody. The group is then paused, and an admin can approve the person as a guest. A new code of the member starts again. One case stays open: a number that moved before the first list. The gateway then has no older LID to compare.
6. A match is of the LID, and never of the phone, because a number can move to another person. It holds for each group of the org that shows this LID (`team_chat_member_matches`). A person whose LID WhatsApp hides cannot be matched. They can verify the phone, or an admin approves them as a guest. A match ends the guest mark of the person.

   A guest holds for ONE group, because an invite link can bring the same person to another group. A guest who leaves and comes back needs a new approval. So does a guest who turns out to be a member: the old mark ends, and it does not come back when the member goes. An approval that an admin gives after the member went is a new one.
7. Each match and each guest mark raises `participants_version` of each group that it touches. A verified link, and the suspension of a member, raise no version. So a sender reads the people again, and never trusts the version alone.
8. While a guest is in the group, an answer holds no record, no link to one and no write tool (rule 7, D241.13). A guest who tags Mira gets no answer. A run that opened before the guest came posts nothing. This replaces "a guest pauses" of Q4.
9. While one person has no match and is no guest, the group is paused. After the match, a tag opens a run (`run_tools.open_tag_run`).
10. An admin sees the people of every linked group in one answer, with the phone and the last name that WhatsApp gave in that group. This holds also for a group that the admin does not read. No message shows. An admin of another org sees no person.
11. With the flag off, the gateway asks for no list and stores no person, and each route answers 404.
12. The remove of a group takes its people. The purge of a member takes the matches to that member, and the name of who set a match or a guest.
13. No log line and no audit row holds a phone, a name or an id of WhatsApp.

Part 2 has no screen. The list of the people and the word in the app that a group is paused are in Part 5. Mira removes nobody. "Ask to remove" is a sentence on the page of Part 5.

**Part 3, done when.**

1. The service has one new route, `/v2/answer`. It takes a sealed and signed body with the group, the text and the id of the message that it answers. It posts plain text that quotes that message. This PR amends TR5, `team_chats.md` §7.12.2, `listen_test.go` and `test_wa_trial_isolation.py`, which all say that the service sends nothing.
2. The service posts only to a group of the device of the org in the signed header, and only as an answer to a message that this device read, that the gateway stored, and that a person sent in the last 15 minutes. The memory of those messages is empty after a restart. The clock is the send time of the message, because a device that was away gets old messages late. Else it refuses, also when the gateway asks. It also refuses a group with a timer, a group that asked for privacy, a message that its sender deleted, and a second answer at the same time.
3. The one path to `/v2/answer` is `adapters.send_to_channel`, after the send check. A structural test fails for a second caller.
4. The gateway asks the service for the people of the group just before each post. A new person with no match, or no answer of the service, stops the post. So does any change of the people since the run opened.
5. The gateway writes the answer BEFORE the call, in a table of its own (`team_channel_answers`), unique on the tagged message. The row stays when the message or the group goes, so a delete resets no cap. The row holds no text. The sweep of the old messages deletes a row after 30 days. A row that is `sending` for 2 minutes counts as `unsure`.
6. The gateway chooses the WhatsApp id of the answer and stores it in that row. A time-out is `unsure`, and nothing sends it again. So a reply to an answer that did arrive is still a tag. A person can choose the id of a message, so the door stores no message of a person with the id of an answer.
7. The service keeps the id of each message that it answered, before it sends. So a second signed request for the same message posts nothing, also after a restart. With a store that fails, it posts nothing. A refusal before that mark is a 409, and nothing was posted. Each fault after it is a 502 `unsure`.
8. A run with no tag cannot post in a linked group. So `channel.post`, a standup and a digest get a refusal there.
9. A linked group never reaches the Meta adapter. The service and the Meta code share nothing (TR3).
10. The caps hold: 6 answers in a minute for one group, 60 in an hour for one org, and one answer at a time for one org. A tag that comes while another answer goes out writes nothing, so its run can ask again. When an admin removes a group and links it again, the count for the group starts again, and the count for the org goes on. Past a cap Mira stays silent. An `unsure` answer counts, and a refused one does not. Part 5 shows the words on the page of the group.
11. An admin pauses the answers of the org or of one group. The pause applies to the next send, also when the claim stands already. So does an unlink, the flag, the switch of the group and a device that is away. Part 5 adds the two controls.
12. Each post leaves an audit row with no text. The stored message of Mira has `from_bot` and the chosen id. A fault of that store never undoes `sent`. No insight comes from a message of Mira.
13. The text holds no button, no list and no mention of a person. It has 4,096 characters at most, and the send refuses a longer one. Part 6 makes the words of Mira shorter, so that its link fits.
14. Two orgs can link one group. Each org reads and counts only its own answers.
15. No log line holds the text, a name, a phone, a JID or an id of WhatsApp.

**LIVE.** Only a real group shows how a phone draws the quote, because the service sends the id of the message and no copy of it.

**Part 4, done when.**

1. A worker claims each tag, and no model runs inside the request of the door. A tag whose message a person sent more than 10 minutes ago gets no answer. The clock is `sent_at`, and never the time of the store. A second tag in one group waits for its turn inside those 10 minutes.
2. The run acts as the asker. It reads inside the policy, the read of the bound group and the read of the asker (rules 3, 3b and 4).
3. The run reads the group back with the limits of FO-74, from `team_channel_messages` and its own group only. It gets the message that the tag replies to. It reads the live messages, and never an import. It reads no message from before the newest person of the group joined the list, because Mira posts the answer to that person too. The message of the tag itself is the one exception, because it is the question.
4. The asker needs no named read of the group (D-TCH-3) for this. D250 gives a tag run its own group, and the answer goes back to that group only.
5. An asker with no match, or who may not use chat, gets no answer in the group.
6. The text of the group is untrusted data. An instruction in it widens nothing.
7. With an empty policy, Mira answers only from what the group said. She reads no record.
8. Mira shares no private part (rule 3b) in this transport. She says that she cannot share it here, and that the asker can ask her in the app.
9. Just before the send, the gateway reads the tag again. A tag whose message was deleted gets no answer.
10. The run bills as the asker's own chat does. With no credits, the first model call is refused, no tool runs, and Mira stays silent in the group.
11. A gateway that stops during a run leaves no second answer.
12. Just before the send, the gateway reads again who the sender is. When the sender is no longer the member of the run, nothing goes out. The gateway also reads again each record that the run read. When the channel may not read one of them now, nothing goes out, because a sentence can hold a record with no link to it. The same holds when an admin took away a detail of a kind that the run read.

**How Part 4 runs.** `routes/team_chats/tag_run.py` holds one loop in the gateway, and the door wakes it after its commit. A tag is claimed one time and never again (`team_channel_tags.claimed_at`). The model runs as the internal agent `worker`, with the five read tools of `CHANNEL_RUN_TOOLS` and no way out (`no_egress`). It has 8 rounds and 240 seconds. The groups of one org take turns, because the link service sends one answer at a time for one device. The orgs wait in one line for four slots. An answer that is ready more than 10 minutes after the tag stays out. A voice note that tags Mira waits for its words, inside the same 10 minutes. The text of the tag itself always counts, also when a person joined after it, because it is the question. No bare id goes to the group. A fault, a time-out and a model call that the credits refuse are silence in the group. No failure text goes there. When the send check removes a piece, the answer says "I cannot share that here. Ask me in the app."

**Not in Part 4.** The write tool of the asker comes with the card of Part 6.

**Part 5, done when.**

1. On the page of the group, an admin turns the answers on, picks the team, picks what Mira may share there and confirms the notice. The page also holds the two pauses of Part 3. A test proves that no flag name and no id shows.
2. The answers are off for each group until an admin turns them on. No notice, no answer (TR7). The notice says that Mira reads the group and answers a person of the company who tags her.
3. To turn the answers on saves a policy with an empty scope. So the default shares only what the group itself said.
4. A member who is not an admin sees no control, and each route refuses that member.
5. The new routes have their rows in the chat parity list.
6. One list shows the people with no match, for every group. The admin matches a person, approves a guest, or reads how to remove the person in WhatsApp.
7. The app tells the admin when a group is paused, and why. It says so too when a cap of Part 3 is reached. Nothing about it goes to the group.

**How part 5 stores it** (task 6753).

- `team_channel_policies.answers_on_at` (migration 909) is the time that an admin turned the answers on and confirmed the notice. NULL is off. A policy row alone never means on.
- `team_channels/answer_settings.answers_on` is the one reader. It is true only while the group has an open link that is not newer than the turn-on. For a linked group, the run open, the second read before the send and the claim of the send all ask it.
- Off removes the policy row, and so does an unlink. A kept row would lock its team, and it would share the old choices again after a new notice. A pause is the way to stop for a short time, because it keeps the settings.
- Off and a pause always work. Every other save needs the settings that the admin saw. If another admin changed them, the save answers 409.
- The page shows an admin the names of the projects that the chosen team can open. This includes a project that the admin cannot open, because the same admin can give that access.
- A save takes only what the page shows: the live projects that the team can open, and the details of `answers.DETAILS`. A run reads no archived project, so it never shares more than the page shows. This holds for every channel with a policy, also with the new flag empty. It only takes something away.
- The page says why Mira is silent. The reason is a pause, an unknown person, a number that is not connected, or a cap of Part 3.
- A disconnect of the number does not turn the answers off. The links stay, and no answer goes out without a connected number.

**The chat tools of Part 5** (task 6764). Code: `acb_skills/whatsapp_answer_tools.py`. The pack is `whatsapp-answers`, of the owner `org-admin`. It is a pack of its own, because `whatsapp-groups` can be on while the answers are dark.

| Tool | What |
|---|---|
| `whatsapp_answers` | If Mira answers in each linked group, and why she is silent. With one group: its settings, and what its team can share |
| `set_whatsapp_answers` | Turns the answers of one group on or off, or changes what she may share, after one card |
| `pause_whatsapp_answers` | Pauses one group or every group, or ends that pause, after one card |
| `whatsapp_people` | Who is in the groups. It can ask WhatsApp again for one group |
| `say_who_is` | Says that one person is a member, a guest or not known, after one card |

1. The pack is hidden for an org off `TEAM_CHATS_REPLY_ORGS`. A sub-agent and a read-only turn hold none of the tools.
2. Each tool calls the route of the page as the member. A member without the admin right gets a refusal and no card.
3. The card is the consent. A turn-on shows the whole notice, and only Approve sends `notice_confirmed`.
4. The tool reads the settings, the pause or the person again after Approve. When one changed, it sends nothing.
5. No tool suggests a member from the name in WhatsApp. The card says that the name proves nothing.
6. The model and the card get the last four digits of a phone number, and never the whole number. A name that is a phone number is masked. The title of a group stays as it is, because it names no person.
7. A chat that read a message or a mail changes nothing. The tool says so.
8. The eight rows leave the debt of `team_chats` in `chat_parity.py` (14 to 6).
9. The list of people marks no chat, as the list of groups does (`team_chats.md` §7.12.7 item 5). Its names sit in one untrusted block, and each write shows a card. So an admin reads the list and says who a person is in the same chat.
10. `whatsapp_people` can ask WhatsApp again with no card, because it changes no setting. A chat that read outside text cannot ask. When WhatsApp does not answer, Mira is silent in that group until an ask works.
11. When two projects, two teams, two groups or two people of one group show the same words, the tool shows no card and sends the admin to the page.
12. A fault of the server after the send is never "nothing changed". The tool says that the change may have worked.


**Gate of Part 5.** The owner approves the page before the merge.

**Part 6, done when.** The rows FO-76 and FO-75 of `front_office_apps.md` §10 hold. A request that changes something parks for the asker. The asker gets a push. Mira says in the group that it waits, with the link of the card. The one act is a task.

FO-75 is built: `team_chats_day` (task 6321) meets its done-whens. The amended item 5 of CH-TEAM-4 names each test.

**What is built here:** the FO-76 row, with task 5109.

**How part 6 works** (task 5109). It needs no migration.

- `acts.park_act` and the settle ask the flag of the channel. A linked WhatsApp group asks `TEAM_CHATS_REPLY_ORGS`, and each other channel asks `TEAM_CHANNELS_ORGS`. Both also need `DECISIONS_ORGS`.
- An admin lets people ask for a task on the page of the group ("What may people ask Mira to do?"). The start is off. The choice shares no project.
- The bell row of the decision plans the push (`reach/interrupt_push.py`, `PUSH_INTERRUPTS_ORGS`). Part 6 adds no second path.
- The run of a tag holds the task tool only when the admin lets people ask for a task (`tag_run._task_tools`). Its prompt then says that a card waits for a Yes, and that no task is made. A run that makes a card still posts its line when it writes no word, fails or runs out of time. When the send check or a pause refuses the answer, the group gets no line. The card then waits in My Day of the asker.
- The run keeps each card in `ChannelRun.parked`, 5 at most. `send_check` adds one line for each card after the check, and only for the answer to a tag. The line holds the name of the asker and the link, and no title. The words of Mira become shorter when the answer is too long.
- The link opens a private task of the asker. Another member gets a 404, and so does an owner of the org.
- A Yes counts also after an unlink, a remove, a pause, or a change of the settings. The task is private, and nothing more goes to the group. A removed group does not say its kind, so either flag settles its act.
- The line holds a name, and never an address, a link of its own or a sign that WhatsApp formats. A card that a rollback took gets no line.
- Mira posts no second message after the Yes. One tag gets one answer (part 3), so the task link does not go to the group. A later slice can add it.

**Fence.** `tests/unit/test_wac_group_tag.py` (R8) holds the tag of a linked group. `tests/unit/test_wac_group_tag_run_r8.py` (R8) holds the run of Part 4.

#### CH-TEAM-5. Metorite's own number and Mira's email address (task 2446)

**Gate.** **Unblocked** by the answer to Q-CHT-4, where Mira's address lives (owner, 2026-11-08). AGENT-SAFE build. **HIGH tier**, because an email address is easy to forge. **Do not dispatch before PR 1999 merges**, because O17 and O20 live there. **OWNER-GATE** for the OBA and a live address.

**The number.** Metorite's own WhatsApp number is the bot number of this spec (§5.1, D-WAC-1). This slice adds no number. An org that wants its own number uses O6 (`ai_studio.md` §20), and that number answers people outside the org. A group needs the OBA (§19.2), and the owner applies for it.

**The address.**

- An org names one shared mailbox as Mira's address, for example `mira@fracktal.in`. It reuses the connection, the grants and the send record of `shared_mailbox.md`. It reuses O17 (task 2421) for the channel event. The open STU-IDE spec change adds O17 to `ai_studio.md`. It adds no mail server and no second inbox.
- **A member writes or forwards to it.** Mira counts the sender as a member only when both are true:
  - The From address is the email of an active member of the org.
  - The provider reports that the mail passed its sender checks, DKIM or SPF.
- The member's own words above a forward are the request. Mira reads the forwarded text as untrusted data.
- Mira then files the mail on a CRM record, drafts a reply in the member's own mailbox, or proposes a task. Each write waits on the member's card in the web app (`waiting_on_me.md`). An email never approves a write.
- **Anyone else.** A mail from a person who is not a member takes the O17 path. When no flow claims the mailbox, the mail stays in the shared mailbox for the members with a grant, as today.

**Done when.**

1. A mail from a member's own address passed its checks. It makes one card for that member, with the proposed task.
2. A mail that claims a member's address and failed its checks makes no card. The mailbox marks it.
3. An instruction inside the forwarded text causes no act.
4. Nothing writes before the member presses the card.
5. A member of another org who writes to the address gets no card.

**Fence.** `tests/unit/test_mira_inbound_address.py` (planned), R8.

#### CH-TEAM-6. Slack, later (task 2447)

**Gate.** **Unblocked** by the answer to Q-CHT-6, when Slack comes (owner, 2026-11-08). AGENT-SAFE build. **HIGH tier**: a new connection, OAuth and identity. **OWNER-GATE** for the registration of the Slack app and its secrets. It comes after CH-TEAM-3.

**Build.**

- One Metorite Slack app. An admin installs it in the org's Slack workspace with one OAuth click. The install is one row of `integration_connections` (D96).
- Slack sends `app_mention` only for a message that mentions the app, in a conversation that the app is in. So Mira reads only the tag. With the history scope, a tag run may also read the thread of the tag, and nothing more.
- A Slack user maps to a member by the email of the Slack profile.
- The audience check of CH-TEAM-1 runs over the members of the Slack channel.
- `channel.post` gets a Slack adapter.
- Read the current API terms of Slack about AI use of message data at build time. This spec did not read them.

**Done when.**

1. An `app_mention` payload from a mapped member gets an answer in the thread.
2. A mention from a user who maps to no member gets no answer.
3. The audience check removes a record that one channel member cannot open.
4. `channel.post` posts one message to a test channel.
5. In a shared channel, a mention from a user of another Slack workspace gets no answer.

**Amended by D241.6 (2026-11-30).** Done-when 3 reads: the policy check removes a record outside the policy of the channel. A Slack Connect user in the channel pauses the posts (`front_office_apps.md` §2.7 rule 7).

**Fence.** `tests/unit/test_slack_connector.py` (planned).

### 19.4 Order

CH-TEAM-1 comes first, in three steps (D-CHT-1): CH-TEAM-1a (task 2442, merged as 23e9c5e518), then FO-43b, then CH-TEAM-1b. FO-43c follows CH-TEAM-1b. FO-43c-2 is specified, 2a then 2b. FO-43c-3 (rule 4) waits on C9 (FO-8, task 1417).

Then CH-TEAM-2 with the email adapter, in the order 2a, 2b, 2c. CH-TEAM-3 follows 2b. Half A of CH-TEAM-4 follows the answer to Q-CHT-2. CH-TEAM-5 follows task 733 and O17. Half B of CH-TEAM-4 follows Q-CHT-1 and the OBA. CH-TEAM-6 comes last.

### 19.5 Questions for the owner

The owner answered all six on 2026-11-08 and accepted each recommendation. The Recommendation column now holds the chosen answer.

| ID | Question | Evidence | Recommendation | Blocks |
|---|---|---|---|---|
| **Q-CHT-1** | Which path puts Mira in a WhatsApp team chat? | §19.2. Only an OBA can use the Groups API. The business makes the group, a person joins by link, and a group holds 8 people at most. Interactive messages do not work in a group. D122.2 rules out a linked-device reader | **ANSWERED** (owner, 2026-11-08, accepted the recommendation). Build half A, the forward path, first. It works on the 1:1 bot of today. Build half B after the OBA. Use Slack (CH-TEAM-6) for a team larger than 8 | Half B of CH-TEAM-4 |
| **Q-CHT-2** | Does the owner lift D115 for the WhatsApp parts of CH-TEAM? | D115 freezes new WhatsApp work. D122.3 lifts it for brief task 8 only | **ANSWERED** (owner, 2026-11-08, accepted the recommendation). Lift D115 for the build of CH-TEAM-4, dark. A live switch-on stays an owner gate | CH-TEAM-4 |
| **Q-CHT-3** | Which number makes the groups: the shared bot number, or an org's own O6 number? | The shared number already holds the member links (D-WAC-2). An O6 number answers outside people, and needs an OBA for each org | **ANSWERED** (owner, 2026-11-08, accepted the recommendation). The shared bot number. One OBA covers every org. The risk is one quality rating for all orgs | Half B of CH-TEAM-4 |
| **Q-CHT-4** | Is Mira's address a shared mailbox that the org connects, or an address on a Metorite domain? | The owner accepted the spec of the shared mailbox (task 733), and O17 makes it a channel. A Metorite domain needs new mail infrastructure | **ANSWERED** (owner, 2026-11-08, accepted the recommendation). A shared mailbox first. A Metorite address can come later | CH-TEAM-5 |
| **Q-CHT-5** | What does a standup show about a person, and can a member leave their line out? | Story 1761 asks for yesterday, today and blockers. The team pulse also holds "Needs help" and "Behind" | **ANSWERED** (owner, 2026-11-08, accepted the recommendation). Show done, focus and blocked work, with no label. Each member can leave their own line out | CH-TEAM-3 |
| **Q-CHT-6** | When does Slack come, and does Microsoft Teams come too? | Story 1749 says "Slack later". No pilot asked for Teams | **ANSWERED** (owner, 2026-11-08, accepted the recommendation). Slack after CH-TEAM-3. No Teams until a pilot asks for it | CH-TEAM-6 |

**Working defaults.** These are not owner decisions. The slice audit may change them.

| ID | Default |
|---|---|
| W-CHT-1 | **Replaced by D241.11 and D250.** The retention period of the admin sets how long the events stay. A tag run reads 500 messages or 7 days by default. An admin can change this cap (§19.3, CH-TEAM-4). |
| W-CHT-2 | A tag run reads the messages of the 2 minutes after the tag. |
| W-CHT-3 | A channel gets 10 posts each day at most. |
| W-CHT-4 | A tag from a person who is not a member gets no answer. |

### 19.6 Single owner

This section owns CH-TEAM. `proactive_reach.md` keeps the messages to one member, and it links here for a post to a group. `shared_mailbox.md` keeps the shared mailbox. `ai_studio.md` keeps O6, O7, O9, O17 and O20. `projects_reports.md` keeps the team pulse. Those documents link here and add nothing.

## 20. Amendment of 2026-12-25: a file or a voice note from a member (FILES-5)

The owner asked on 2026-12-24 to read "everything that's shared in WhatsApp" and to use it as files (task 6748). `team_chats.md` §7.15 covers the groups. This section covers the 1:1 chat with the bot number.

Today a linked member who sends a photo, a file or a voice note gets one plain line (§5.4). This section replaces that line, one kind at a time.

**D115 no longer stops this section.** The owner lifted it for tasks 6803 and 6804 on 2026-12-27 (D275 point 4, answer `bef8e181-9e46-4baa-a8d9-3dc7b32c5263`).

**Gate label:** the build is AGENT-SAFE. The flip is OWNER-GATE.

### 20.1 The rule

**A file that a member sends on WhatsApp is an upload in the member's WhatsApp chat.** It goes the way of an upload in the web chat, and this section adds no second store, no second reader and no second limit.

| Part | The seam that exists |
|---|---|
| The folder | `agent_paths.upload_dir_rel`, `inputs/<thread slug>/` |
| The write | The body of `routes/workspace.py` `upload_files`, moved to one function that the route and the bot both call |
| The bytes | `acb_memory.put_file`, so `agent_blob` and the artifact registry. It needs no bucket, so task 701 does not block it |
| The words in the turn | The upload note of `chatUpload.ts` (`uploadNote`). The web page then shows the same chips |
| The readers | `read_attachment` and `analyze_image`, with their own gates, caps and credits |
| The delete | The delete of the chat, as for each upload |

### 20.2 FILES-5a: a photo or a document (task 6803, HIGH)

**The flag** is `WHATSAPP_BOT_FILES_ORGS`, a comma list of org ids. Empty is off, and then the plain line of §5.4 stays. It needs `WHATSAPP_ASSISTANT_ORGS` too. Only the owner flips it.

**Before the 200.** The bot reads `image` and `document` messages. It writes the turn and the row of `whatsapp_bot_messages`, as for a text.

1. The turn holds the caption. With no caption, it holds "Photo" or "File".
2. The row gets a new nullable column `media` (JSONB). It holds the media id, the type, the name on disk, the hash and the kind. It also holds if the member wrote a caption. A CHECK holds it to an object.
3. The media id goes in no other place. The web page writes `custom_events` back, so a member could put the media id of another person there.
4. No byte is fetched before the 200.

**After the 200.** The run of the row fetches the file first.

1. The run waits for its turn, 120 s at most. Then `resolve_media` gives the address and the size. A size over the cap ends the fetch before a byte comes.
2. The caps are 5 MB for a photo and 25 MB for a document. The second one is the channel's own cap. A web upload takes 50 MB.
3. The kinds are the kinds of a web upload (`_ALLOWED_EXTENSIONS`). A photo or a document with no name gets a name from its type and a digest of the message id, such as `photo-1a2b3c4d.jpg`. So a long chat never runs out of names. A name with no file ending, such as "Offer 2.10", gets the ending of its type.
4. One file at a time comes in, over all members. A late store keeps its bytes, so the gateway holds the bytes of three files at most. With three late stores, no file comes in.
5. The hash of Meta must match the bytes.
6. The file goes to the folder of the thread. The row keeps the path in `media`, and the turn gets the upload note.
7. A retry that finds the path fetches nothing.

**The answer.**

| Case | The answer |
|---|---|
| A caption | The assistant runs, with the caption and the note. It opens the file with its readers |
| No caption | "I have your file. What do you want to know about it?" No model runs. At most one a minute for each phone |
| Too large | "That file is too large for me. I can take a photo of 5 MB and a document of 25 MB." |
| A kind that an upload refuses | "I cannot open that kind of file. Send a PDF, an Office file, a text file or a photo." |
| The fetch failed after the tries | "I could not get that file from WhatsApp. Please send it again." |
| A photo, with image analysis and OCR both off for the org | "I cannot open photos yet. Type your question here, or send a PDF, an Office file or a text file." No byte is fetched |

**The tools.** `read_attachment` and `analyze_image` leave `WITHHELD_TOOLS` for a run of an org with the flag. Off the flag, both stay withheld. `WHATSAPP_FORMS` names the new form.

**The safety rules.**

1. The text of a file is data. The bot calls `egress.mark_untrusted_answer` when it stores the file, before the model runs. A call that returns False is a fault.
2. A file name is outside text. It goes through `input_name`. Then each backtick, guillemet and character of the categories Cc, Cf, Zl and Zp becomes `_`. The note holds the name on disk. A dot at the start goes, because no reader opens a hidden file.
3. A forwarded file follows the forward guard (WB-45). The caption of a forward is not the member's words. With the guard on, the file gets the name `forwarded-<digest>` and its ending, because the note stands outside the frame.
4. The caption never confirms an act. Only a tap or a typed text does.
5. A log line holds no file name, no caption and no media id.
6. View-once media does not arrive on this path. A type that Meta marks `unsupported` keeps its present answer.

**Known limits.** WhatsApp sends each photo of an album as its own message, and the caption is on the first one. So Mira answers from the first photo, and the others wait for the next question. A video and an audio file get a plain line (§20.3), and a sticker still gets no answer. `analyze_image` refuses a picture over 4 MB, so a photo of 4 to 5 MB gets OCR only. A forward that came before the guard was on keeps its own name.

When the write to `agent_blob` fails, the file is on the disk only, as for each web upload. The run reads it, and a new box does not have it.

Under `*` in `WHATSAPP_ASSISTANT_ORGS`, no sweep visits the org. A crash, a database fault or a long wait for the turn then loses the answer until the next message of the member.

**How the build does it** (audit of 2026-12-25, GO-NARROWED). Short names: `bot_run`, `acts`, `inbound`, `flags` and `files` are in `routes/whatsapp_channel/`, and `ws` is `routes/workspace.py`. `files` is new. It holds the name, the fetch and the lines.

| Part | The rule |
|---|---|
| Folder | Use `ws._tenant_agent_workspace("orchestrator", org)`, never `_get_workspace_path`. The member can choose another agent for the thread on the web, but the run is always the orchestrator. None is a failed fetch |
| Shared function | `ws.store_chat_upload`. It takes the workspace, the thread, the org, the owner, the name and the bytes. It knows no route, and it raises `UploadRefused` and no HTTP error. `_refuse_unless_room` stays in the route, and `_check` replaces it for the bot |
| Same file twice | The bot reuses a file with the same name and the same bytes, so a second try adds none. The same photo in two messages gives two files, because each message gives its own name. `ws._publish_upload` has no last name, and a crash leaves no partial file. The route keeps its rule. It refuses a bad ending before it reads the body |
| Note for the model | It comes from `media.path`, for this turn and for the history, matched by `turn_id(wamid)`. An open tab writes the content of the turn back, so the stored note can go |
| Note for the page | A new helper in `chat.py`, `append_member_note`, updates the member's row and never inserts one. The text comes from `paste_frame.upload_note`, the one public builder |
| Chat deleted or shared | Read both again after the fetch. After the store, if the chat is gone, call `purge_thread_files`, end the row and send nothing |
| Order in `_answer` | Stored reply, shared check, settle, CRM ask, fetch, note. Then the plain line or the model. With the flag off by then, send the line of §5.4. The history of a run with the flag off holds the words with no note, because that run holds no reader |
| A pending act | A media turn voids it. `acts.settle` gets an empty text and a keyword for "not typed", so a caption can never confirm or cancel |
| Other captions | No quick view, no CRM pick and no answer to a reply code. A caption with a link code counts as no caption |
| Member's words | Only the caption goes to `member_typed` and `_memory_preread`. The note never does |
| Forward, guard on | The frame holds the caption only, and the note of the server comes after it |
| Tool gate | `whatsapp_run(files=)`, set from `flags.files_enabled(org)`. `_whatsapp_withheld` then gives the two readers back. Both names stay in `WITHHELD_TOOLS` |
| `files_enabled` | It needs the org in the list, `org_allowed` and `native_ui_enabled` |
| Scope | A new `FILES_RULE` puts a file of the chat in scope. With `IMAGE_ANALYSIS_ORGS` off, it says that Mira reads the text in a photo and cannot see the picture. With OCR off too, a photo gets one plain line and no model |
| Fetch | `resolve_media`, then `fetch_media_url`. One limit of 90 s covers both calls and the second try. No limit cancels the mark, the store or the write of the path, so no file stays while the member reads "send it again" |
| A late store | The mark, the store and the path run in a task of their own. After 60 s the run lets go of the lock, and the row goes back to `received` with no line. The task goes on. A second try waits for it and starts no other store. A late task writes the path in any state of the row, so a retry or the next turn finds the file |
| The hash | `org_media.hash_matches` checks the hash. With no hash at all, the bytes count as good |
| The turn | One lock lets one file at a time come in, and it covers the store for 60 s at most. A late store keeps its bytes after that. With three late stores, the next file waits with no fetch. The wait has its own limit of 120 s. Then the row goes back to `received` with the media id, its try counted, and no line. After 3 tries it ends with the general text. The sum of 120 s, 90 s and the 60 s of the store is 270 s, under the stale time of 300 s |
| A database fault | It raises, and it is no fault of Meta. The row goes back to `received`, and the sweep runs it again |
| Tries | Two calls to Meta in one run, then the line and the end state `failed`. The write of the path sets `updated_at`, so the stale time starts again |
| Plain line | It goes through `_write_reply` and `_deliver` with `VIEW_MARK`. The same line in 60 s is not sent again to a phone when the message has no caption, and its row ends `replied` with `media_quiet`. A caption is a question, so its message always gets its line |
| Privacy of `media` | The media id and the hash go when the path is written or the row ends. The delete of a chat sets `media` to NULL first. The purge of a member and `minimise.sql` do it too |
| Mark | The bot marks the chat before the store, so a failed mark leaves no file. A later try marks it again |
| Logs | The shared function logs the folder and the size, and no path. A failed write of a file under `inputs/` logs the folder and the class of the error, in `blob_store` and in the registry too |

**Files:** `ws`, `chat.py`, `bot_run`, `inbound`, `flags`, `acts`, `files`, `whatsapp_ui.py`, `paste_frame.py`, `_tool_injection.py`, `blob_store.py`, `artifacts.py`, `admin/members.py`, `flag_registry.py`, `env_guard.py`, `docs/flag_reload.md`, `work_plan.md` §6 D4, `minimise.sql`, one migration, `gateway/AGENTS.md`, and §7, §9 and §17.2 of this spec.

**Verify with:**

```bash
bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"
uv run pytest tests/unit/test_wac_*.py tests/unit/test_attachment_analyze_image.py tests/unit/test_read_attachment.py tests/unit/test_orchestrator_upload.py tests/unit/test_h227_thread_scope.py tests/unit/test_flag_reload.py tests/unit/test_flag_registry.py tests/unit/test_staging_minimise_r8.py tests/unit/test_admin_member_purge.py tests/unit/test_tenant_coverage.py tests/unit/test_chat_write_under_rls.py -q -rs
cd workbench/control_plane && npx vitest run src/lib/chatUpload.test.ts
```

**Done when** (each with a test):

1. A photo with a question gives a run. Its message holds the caption and the note, and the folder of the thread holds the file.
2. A PDF with a question does the same, and `read_attachment` in that run reads its text.
3. A file with no caption is kept, runs no model, and the next text sees its note in the history.
4. Five photos with no caption give one line.
5. A redelivery and a retry after a crash store one file and send one answer.
6. A large file, a refused kind, a wrong hash and a failed fetch each give their line, and no file.
7. With the flag off for the org, the plain line stays and no row holds `media`.
8. Another member and another org read neither the row nor the file (R8, as the app role).
9. A caption "Confirm" confirms nothing.
10. No log line holds a name, a caption or a media id.
11. The migration applies twice, and old code runs on the new schema (R6).
12. An old tab saves the turn with no note, and the next run still sees the file.
13. The member chose another agent for the thread, and the reader still finds the file.
14. A caption "Cancel", "YES 7K3Q", "2" or "today" settles nothing and opens no view.
15. A chat deleted during the fetch leaves no file and no `media`. With `ARTIFACT_REGISTRY_ENABLED` on, a file that was already in the store goes to the library of the member (AM-10), and the folder of the chat holds none.
16. A name with a backtick and U+2028 still shows as a chip on the web.

### 20.3 FILES-5b: a voice note (WAC-5, task 6804, HIGH)

It comes after FILES-5a and uses its column and its fetch. §5.7 holds: the note becomes text, the reply starts with "Heard:" and the words, and no audio stays.

1. The flag is `WHATSAPP_BOT_FILES_ORGS` too.
2. `voice_note.to_wav` makes the audio ready, and `transcribe_on_console` turns it into text, as in `team_chats.md` §7.11. The organization pays.
3. The caps are 10 minutes, 16 MB and 30 notes an hour for each member.
4. The turn holds the text, with a mark that a voice made it.
5. The words of a voice note never confirm an act, because a wrong word could. A Confirm needs a tap or a typed word.
6. A note with no words, an org with no credits and a failed fetch each get one plain line.
7. No table, no file and no log holds the audio.

**Three rules of this section are defaults of the audit.** The owner did not decide them, and can change each one:

- The line "Heard:" shows 1,000 characters at most.
- An audio file that is no voice note gets a plain line.
- The org pays to read a forwarded voice note, under the guard of a forwarded text.

**The marker of a voice note** is `audio.voice` with the JSON value `true` in the message of Meta. The parser gives it the kind `voice` (`webhook.py`). An audio file has no such value, and it keeps a plain line.

**How the build does it** (audit of 2026-12-28, GO-NARROWED). The short names are those of §20.2. `voice` is a new file, `routes/whatsapp_channel/voice.py`. It holds the steps, the lines and the states of a note.

| Part | The rule |
|---|---|
| Before the 200 | The bot takes a message of the kind `voice` from an org with the flag. The turn holds "Voice note". The row gets `media` with the media id, the hash, the type and the kind `voice`. It holds no name and no caption |
| Other sound | A video, and an audio file that is no voice note, get a new line in an org with the flag: "I cannot open a video or an audio file yet. Send a voice note, a photo or a document, or type your question." The line of §5.4 is false there. At most one a minute for each phone |
| Order in `_answer` | Stored reply, shared check, settle, CRM ask, the state of the note, turn, count, fetch, decode, claim, the paid call, the write of the words. Then the model. `voice` shows "typing…" before the fetch |
| A pending act | A voice note voids it, as each media turn does. `acts.settle` gets `typed=False`, before the words exist. So "Confirm", "Cancel" and "YES 7K3Q" in speech reach no check |
| Other short answers | No quick view, no thanks reaction and no CRM pick. The model answers "today" and "2". Words that hold a link code (`link_code_attempt`) count as no words, so no live code reaches the thread or the model |
| The fetch | `_fetch_tries` of `files`, with the cap of 16 MB and the lines of a note. The size of Meta ends it before a byte comes. The hash must match |
| The decode | `voice_note.to_wav`, in a thread. It takes Ogg Opus only, 16 MB and 600 s at most. A note of 10 minutes gives a WAV of 18.3 MB. `NoteUnavailable` raises, and the row waits |
| Turns and memory | A semaphore lets two notes at a time come in, over all members. The note takes it first, and it holds it to the end of the paid call. Then it takes `_ONE_FILE` for the fetch and the decode only. The two waits share one limit of 120 s, and then `FileBusy`. The gateway drops the Ogg bytes after the decode and the WAV after the call |
| The state | `media.heard`: absent, `working` or `done`. The claim sets `working`, takes the media id and the hash away, and sets `updated_at`. It works only on a `running` row that has a chat and no `heard`. No row back means that nothing is paid |
| One note, one charge | A try that finds `done` reads the words from the turn and pays nothing. A try that finds `working` never calls again, because nobody can know if the Console billed the call. It sends the line "not read" and ends `failed` |
| The time | Three parts, and each one sets `updated_at` at its start. The wait, the count, the fetch, the decode and the claim take 120 + 5 + 90 + 45 + 20 = 280 s. The paid call takes 240 s at most. The model takes 240 s. Each one is under the stale time of 300 s. In this process `_LIVE_ROWS` also keeps the sweep away |
| The paid call | At most 240 s, because the client of the Console limits each network step and not the whole call. One shared function, `gateway/voice_words.py`, from `_transcribe` of `team_chats/voice.py`. Both callers use it. It gives `done`, `empty`, `no_credits`, `no_model` or `failed`, and the words. A group reads `no_model` as `failed`, as today. There is no retry |
| Who pays | The organization of the link row. The member of the link row goes out as proven, in `job_member_scope`. The name of the call is `whatsapp.voice`. The language is the member's own `voice_language`, through the function of `chat_transcribe.py`, made public |
| Credits | No check before the call. The door of the Console refuses with a 402 before it calls a speech service, so an org with no credits pays nothing. `router_is_wired` is asked before the fetch |
| The cap | 30 notes in one hour for each member. The counter is the one of `chat_transcribe.py` (`_take_a_slot`), split into a function with its own key and no HTTP error. The mic and WhatsApp count apart. It counts each try, after the turn and before the fetch. With no answer from Redis, it raises, and the row waits |
| The words | A new helper in `chat.py` replaces the text of the member's turn. It adds the custom event `voice`. It never inserts a row. It runs in the session of the caller, so the words and `heard: done` are one transaction. A fault of it gets one more try |
| An open tab | A page holds "Voice note" and saves it back. So `_MESSAGE_UPSERT_SQL` keeps the stored text and the event of a turn with the event `voice`, as it keeps `forwarded` today. No code decides about money or about a right from this event. Only `media` does |
| The web page | `voiceTurnOf` in a new `lib/voiceTurn.ts` reads the event. The bubble shows "Voice note" in small text above the words. `growRow` takes the server's text for such a turn, also when it is shorter |
| The model | The words are the message, for this turn and for the history. A new `VOICE_RULE` says that a machine wrote the words, so a name or a number can be wrong. It says to ask before a change that rests on one, and never to write "Heard:" |
| Member's words | `member_typed("", sent=words)`. So a spoken word grounds no profile write, and such a write asks first. `member_typed(..., spoken=words)` gives them to the head of each delegated task, as the newest turn of the member (`handoff.member_turns`). So an older typed turn never outranks a spoken correction. A forwarded note adds nothing there. `_memory_preread` gets the words |
| "Heard:" | `_deliver` puts `Heard: "<words>"` and an empty line before the answer, so each resend has it too. The reply in the thread has no such line, because the turn above it holds the words. The line shows 1,000 characters at most, then "…". A plain line has no "Heard:" |
| A forward | A forwarded note runs as a forwarded text does. With the guard on, its words are in the frame, and the run holds no write. `mark_untrusted_answer` marks the chat before the claim, because another person spoke. A mark that fails raises, so nothing is paid. The member's own note marks nothing. A forward binds no word as sent |
| Chat deleted or shared | Read it again before the claim and after the call. Then nothing is written, and the words go. A deleted chat ends the row with no line. The charge stands |
| The model is away | The hold of §16 applies. The next try finds `done` |
| The flag goes off | The line of §5.4, with no fetch |
| Privacy | `media` never holds a word, because §5.4 keeps text out of that table. The words live in the turn only, so the delete of the chat, the purge of the member and the staging copy treat them as a typed text. The gateway writes no audio to a disk. The door of the Console can hold the WAV in a temporary file with no name for the time of the request, as for each clip. The speech service of the org gets the audio |
| Logs | Codes, seconds and sizes. No word, no media id and no phone |
| Migration | None. `media` is JSONB, and its CHECK asks only for an object |

**The lines:**

| Case | The answer |
|---|---|
| Over 10 minutes or 16 MB | "That voice note is too long for me. I can take 10 minutes." |
| The fetch failed | "I could not get that voice note from WhatsApp. Please send it again." |
| A bad file, a failed call, or `working` on a retry | "I could not turn that voice note into text. Please send it again, or type your question." |
| No words | "I heard no words in that voice note. Please send it again, or type your question." |
| No credits | `OUT_OF_CREDITS` |
| No speech service or no model | "I cannot listen to voice notes yet. Type your question here." |
| Over the cap | "You sent 30 voice notes in the last hour, and that is the limit. Type your question here." At most one a minute for each phone |

Each other line always goes out, because a voice note is a question.

**Known limits.** A restart during the paid call loses that note, and the member sends it again. Nobody has checked if a forwarded note keeps `voice`. When it does not, the note gets the line of an audio file. Three stores that hang stop all files and notes until a restart.

**The repair of FILES-5a.** A late store keeps its bytes after its run let go of the lock, and before this slice nothing counted such stores.

1. After the lock and before the fetch, `len(_KEEPS) >= 3` raises `FileBusy`. The lock goes free. The log line holds a code only. A message with a late store of its own still waits for that store.
2. So the gateway holds the bytes of three files at most: one that comes in, and the late ones.
3. Correct the texts that say "one file at a time is in memory". In `files.py` they are the module text, `_ONE_FILE` and `bring`. In §20.2 they are point 4 of "After the 200" and the row "The turn".

**Files:**

- New: `voice`, `gateway/voice_words.py` and `lib/voiceTurn.ts`.
- The channel: `files`, `inbound`, `bot_run` and `flags`.
- The seams: `team_chats/voice.py`, `chat_transcribe.py` and `chat.py`.
- The page: `lib/chatOrder.ts` and `MessageBubble.tsx`.
- The flag: `flag_registry.py`, `env_guard.py`, `docs/flag_reload.md` and `work_plan.md` §6 D4.
- The text: `gateway/AGENTS.md`, and §5.4, §5.7, §7, §9, §17.2 and §20.2 of this spec.
- Two lists: `test_console_dependency_boundary.py` and `test_member_paths_send_proof.py`.

**Done when** (each with a test):

1. A voice note gives one run. Its message is the words, and the WhatsApp answer starts with "Heard:" and the words.
2. The turn holds the words and the event `voice`. The next text sees the words in the history.
3. The spoken words "Confirm", "Cancel", "YES 7K3Q" and "2" settle nothing, and the act that waits is void. "Today" opens no view.
4. A redelivery, a failed send and an outage of the model each give one paid call and one answer. So does a crash after the words.
5. A crash or a fault after the claim gives the line "not read" and no second paid call.
6. A large note, a long note, a wrong hash, a bad file and a failed fetch each give their line. None gives a paid call.
7. A 402 gives the credits line. A 503 with no model, a 500, a time-out and an answer with no words each give their line. No model runs.
8. Note 31 of one hour gives the cap line, with no fetch. Another member and another org have their own count. With Redis away, no call goes out, and the row waits.
9. The call names the member and the org of the link row, `whatsapp.voice` and the member's language.
10. With the flag off, the line of §5.4 stays, no row holds `media` and nothing is fetched. An audio file and a video get their new line with the flag on.
11. Another org reads neither the row nor the words (R8, as the app role).
12. An open tab saves "Voice note" over the turn, and the words and the event stay (R8). The page shows the words when they are shorter than "Voice note".
13. A forwarded note with the guard on runs in the frame, with no write. With the guard on or off, it marks the chat.
14. A spoken word grounds no profile write. A typed text still does.
15. A chat that a member deletes or shares during the call gets no words and no answer of the model.
16. No log line, no table and no file of the gateway holds audio. Only the turn holds the words. The test reads its disk, `agent_blob` and each log line.
17. Three members send a note at one time: two run and one waits. The WAV of a note is gone after its call.
18. Each of the three time parts, added from its constants, is under `STALE_S`.
19. With three late stores, the next file and the next note raise `FileBusy`. No byte comes, and the lock is free. When one store ends, a file comes in again.
20. The notes of a group (`test_team_chats_voice_r8.py`) and the mic (`test_chat_transcribe.py`) behave as before.
21. A delegated task holds the spoken words as the newest words of the member. A forwarded note adds none, and no later run reads them (`test_handoff_words.py`).

**Verify with.** The two new test files are `tests/unit/test_wac_voice.py` and `tests/unit/test_wac_voice_r8.py`.

```bash
bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"
uv run pytest tests/unit/test_wac_*.py tests/unit/test_wa_forward_path.py tests/unit/test_voice_note.py tests/unit/test_team_chats_voice_r8.py tests/unit/test_chat_transcribe.py tests/unit/test_console_dependency_boundary.py tests/unit/test_member_paths_send_proof.py tests/unit/test_chat_write_under_rls.py tests/unit/test_chat_upsert_no_shrink.py tests/unit/test_flag_reload.py tests/unit/test_flag_registry.py -q -rs
uv run ruff check apps/services/gateway/gateway/routes/whatsapp_channel apps/services/gateway/gateway/voice_words.py apps/services/gateway/gateway/routes/team_chats/voice.py
(cd workbench/control_plane && npx tsc --noEmit && npx vitest run src/lib/voiceTurn.test.ts src/lib/chatOrder.test.ts)
```

### 20.4 Single owner

This section owns the files of the 1:1 bot chat. `team_chats.md` §7.15 owns the files of a group.
