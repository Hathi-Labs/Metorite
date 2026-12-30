# WhatsApp Message Manager — plan & feature brainstorm

> **Dated 2026-11-11, ON HOLD (D205.3).** The inbox and ingest direction waits. The transport, the webhook and Embedded Signup are the base of WS-WB. WB-0 (task 2651) writes the bots spec.

> **Amended 2026-11-30 by D241.14 and D241.15 (owner).** No "My WhatsApp" connects the WhatsApp of a person, and the inbox of a person stays on hold. WhatsApp in Metorite is the channel of the organization, on org numbers. D241.15 amends the founder decision below ("official WhatsApp Business Platform only", "unofficial linked-device routes dropped") for one bounded internal trial only.

> **One item is open, 2026-12-23.** The owner cleared WA-C4a and WA-C4b on task 664 (answer `5e26970f`): "Yes, build it switched off". §12.4.2 owns the scope. WA-C4a and WA-C4b are BUILT DARK (2026-12-24) behind `WHATSAPP_REAUTH_ORGS`. The flip is next (task 6694). The rest of this spec stays on hold.

> **The trial (D241.15).** The trial is for the team of Hathi Labs, on a company SIM, in a separate service. It reuses nothing of the retired bridge of §12 ("One official way in"): not its env file, its secret, its ingest or the `wa_*` tables. `front_office_apps.md` §2.7 holds its rules. The owner decided QW-4 (D241.18, 2026-11-30, `front_office_apps.md` §8.2). The "My WhatsApp" pane of WA-C6 is now `preview`.

> **Product:** Metorite · **Feature:** WhatsApp channel vertical (channel #2, after email)
> **Created:** 2026-07-23 · **Revised:** 2026-07-23 (v3 — calm-UI pass grounded in a prior-art
> study; v2 — official WhatsApp Business Platform only, per founder decision; unofficial
> linked-device routes dropped)
> **Status:** ✅ **BUILT W0–W14 per §11** (2026-07-24) — routes in
> `apps/services/gateway/gateway/routes/whatsapp/`, migrations 102–111, 227 backend unit
> tests; activation gated on env config (`WHATSAPP_ENRICHMENT`, `WHATSAPP_APP_SECRET`,
> `WHATSAPP_PUBLIC_URL`, …) and Meta app review (Embedded Signup). §1–§10 are the design
> record. §11 is the build log and current state. · sibling surface: `whatsapp_calls_note_taker.md` Surface C (calls + recording) shipped on 2026-08-02, and FO-70d deleted it on 2026-12-23
> *(Update 2026-08-01, doc-truth pass: header previously said "PLANNING — no code yet",
> contradicting §11's own build log; verified against the repo.)*
> 🆕 **2026-10-06: §12 is the self-serve connect (owner directive).** A member connects their own WhatsApp Business account through Embedded Signup with coexistence. 🔴 §12.3 F1: on production the webhook drops every inbound batch, because it binds no tenant under FORCE RLS. WA-C1 fixes it (BUILT 2026-10-07). WA-C2 adds coexistence to Embedded Signup (BUILT 2026-10-07). WA-C3 adds the history import, the contacts and the echoes (BUILT 2026-10-07, migration 232). Its sync call stays dark behind `WHATSAPP_HISTORY_SYNC`, and the flip waits on WA-C0 only. The owner answered Q1 on 2026-10-07: triage normally.
> **Mockups:** `mockups/whatsapp_message_manager.html` (7 screens + build notes, control-plane shell,
> rebuilt around a single organizing spine — see §7)
> **Anchors:** ADR-007 (WhatsApp via Meta Cloud API), `email_app_master_plan.md` (the vertical
> to mirror), `agent_registry.json` → `agent-triage` ("email / WhatsApp / meeting triage").

This doc is the "what and why" for managing WhatsApp the way the email app manages
mail: see what needs a reply, auto-handle the routine, digest the rest, categorize
senders — plus the things WhatsApp uniquely needs (groups, labels, voice notes,
multilingual threads) and an AI companion to run it hands-free. The audience is a
founder-CEO whose *actual* inbox is WhatsApp: in this business, customers, dealers,
vendors, service escalations, payments, the team, investors and family all arrive
on the same thread list, with no Cc, no folders and no off switch.

---

## 1. The problem, stated honestly

Email got fixed: the email vertical ships a ranked reply queue, sender categories,
learned rules, drafts in the user's voice, a daily digest-dashboard and an
assistant agent with 42 tools. WhatsApp — the channel where an Indian hardware
company actually transacts — still runs raw on a phone:

1. **It's an interrupt stream, not an inbox.** 200+ messages/day across 200+
   chats; the one ₹11 L purchase order sits between a dealer-group meme and a
   school parents' group. There is no triage surface at all.
2. **Groups bury the signal.** 18 dealer/team groups × dozens of messages; the
   one @mention that needed the founder dies above the fold.
3. **Promises evaporate.** "Installation by month-end" typed at a red light never
   becomes a task. Nobody chases what the *other* side promised either.
4. **Everything needs the founder because nothing carries context.** Only the
   founder knows this sender owes ₹3.2 L — the phone can't say so. So the phone
   *is* the CRM, and the CRM is a human.
5. **The routine eats the day.** Order-status asks, price-list requests,
   "location?" — identical answers, typed by hand, 40× a day.
6. **It never closes.** Family and VIP customers share one notification channel;
   the only options are "always on" or "missing things".

### The high-level value we sell (to ourselves)

| # | Value | One-line proof |
|---|---|---|
| V1 | **An obligation queue, not a chat list** | Open to 7 ranked "needs reply" items, not 200 unreads |
| V2 | **Hours back daily** | Routine asks answered from Odoo/price-list automatically, with an audit log |
| V3 | **No dropped promises — either direction** | Commitments extracted from both sides' messages, tracked into tasks, nudged |
| V4 | **Groups become one paragraph** | Per-group daily summaries; @mentions surface instantly |
| V5 | **The whole company standing behind every reply** | Zoho deal, Odoo ledger, ClickUp tasks, email history beside the thread |
| V6 | **Your voice at scale** | Drafts in the founder's WhatsApp register (short, warm, emoji-tolerant, Hinglish-aware) — never auto-sent to people who matter |
| V7 | **Calm by policy** | Per-category notification/escalation policy; digest catches the rest; Focus Shield holds pings |
| V8 | **Trust through visibility** | Every automated action listed, reviewable, revocable — same doctrine as email rules |

---

## 2. What already exists to build on (ecosystem fit)

The email vertical is the template; almost every hard part has a proven home.
This is the single strongest argument for building WhatsApp *inside*
Metorite rather than buying a WhatsApp inbox SaaS.

| WhatsApp need | Existing machinery to mirror/reuse | Where |
|---|---|---|
| Channel connector abstraction | `BaseEmailProvider` ABC + normalized message dataclasses + `factory.build_provider` | `apps/services/email_ingestion/email_ingestion/providers/` |
| Continuous sync per account | Per-account asyncio scheduler, incremental cursor, backoff, hot add/remove | `email_ingestion/scheduler.py` |
| One write path | Shared `upsert_message()` ON CONFLICT upsert | `email_ingestion/persist.py` |
| New-message pipeline | Post-sync hook registry (classify → thread status → digest → follow-ups), layering-inverted | `email_ingestion/post_sync.py` + `gateway/routes/email/scheduler_hooks.py` |
| Classifier | Deterministic learned patterns first, then tier-fast LLM rule pick with guidance/hints | `gateway/routes/email/automation/engine.py` |
| Needs-reply model | Reply Zero thread status (NEEDS_REPLY / AWAITING / FYI / DONE) | `automation/replyzero.py`, `email_thread_status` |
| Drafts in the user's voice | 5-layer voice priority (explicit style > voice profile > learned style), sender examples, quote-stripped learning | `automation/drafting.py`, `voice_profile.py` |
| Digest + dashboard | One `_generate_digest()` computation, two projections (mail + in-app dashboard) | `routes/email/digest.py` |
| Rules with nested learnings | `email_rules` + `_actions` + `_executed_rules` + `_rule_patterns` + `_rule_guidance`, one Rules screen | migrations 19/21/31/85/87 + `RulesTab.tsx` |
| Sender rollups | `email_senders` category projection + auto-learn with consent | `automation/senders.py` |
| Message → task | `TaskCaptureModal` + `routes/tasks/capture_email.py` (`origin.emailId` → `origin.waMessageId`) | tasks routes |
| Assistant with tools + HITL | `agent-email-assistant` (42 tools, `request_confirmation` fail-closed) | `apps/agents/agent-email-assistant/agents.py` |
| Outward-write approval | Action Broker approval queue — a WhatsApp broadcast to 18 groups is exactly what it exists for | `apps/services/action_broker/` |
| Entity linking phone ↔ CRM | graphiti/mem0 + `skills/triage/entity_link` | `packages/acb_memory/`, skills |
| Credentials | Integration Registry + BYOK encrypted key store (ADR-022) | `packages/acb_llm/key_store` |
| Model tiering | `rule_model` tier-fast / `draft_model` tier-powerful / `chat_model` tier-balanced per account | `email_assistant_settings` pattern |

**What does *not* exist:** any messaging transport. The Slack/Telegram "coming
soon" UI in `RulesTab.tsx` is flagged dead code in the email master plan. WhatsApp
is greenfield channel #2 — we mirror the email vertical's *shape*, not its code
paths, and we resist inventing a premature generic "channels framework" until the
second messenger proves the abstraction (same doctrine the email app used:
single-provider first, generalize later).

---

## 3. Integration — the official WhatsApp Business Platform, only

**Decision (2026-07-23):** build exclusively on Meta's **WhatsApp Business Cloud
API** — the only supported path for new integrations since Oct 2025 — using
**coexistence** so the founder's existing WhatsApp Business app keeps working on
the phone. This confirms and extends ADR-007. Unofficial protocol bridges
(wacli / whatsmeow / Baileys / whatsapp-web.js) are **rejected**: they violate
WhatsApp's ToS and risk a permanent ban of the number — unacceptable for the
company line, and not worth maintaining a second transport for. Should Meta ever
open an official path for personal numbers, that becomes a new decision.

### 3a. What the official platform gives us

| Capability | How |
|---|---|
| Connect without losing the phone app | **Embedded Signup + coexistence**: scan a QR from the WhatsApp Business app; the number becomes API-enabled while the app keeps working |
| History | ~6 months of chat history synced at onboarding (delivered in phases — the Connect screen shows progress honestly) |
| Real-time, both directions | Webhooks mirror inbound *and* outbound — including messages the founder types on the phone — so the store is complete from day one |
| Labels | Business-app labels import at onboarding; mirrored two-way where the API exposes label events, `sync_state` per label keeps the UI honest (🏷 synced vs local) |
| Sends | Free-form replies inside each chat's **24 h customer-service window**; outside it, pre-approved **template messages** (per-message pricing) |
| Media | Documents, images, voice notes in and out via the media API |
| Trust | ToS-compliant, no ban risk, quality rating visible; business verification badge |

### 3b. Constraints we design around (not against)

| Constraint | Design response |
|---|---|
| 24 h service window | Window state is ambient UI: a header pill on every thread ("session open · replies free · 21 h left") and the composer switches to template mode automatically. Nudges/chases outside the window use an approved template set, with cost shown before send |
| Template approval latency | The standing-rules that need templates (payment chase, follow-up nudge) ship with a small pre-approved template library created at onboarding |
| Business numbers only — no personal SIMs | Personal WhatsApp is **out of scope for v1**. The business line is where the business runs; family/personal contacts who message it get a hands-off category (surfaced, never AI-touched) |
| Label API coverage is partial/evolving | Import-once is the floor; two-way sync where events exist; per-label `sync_state` so the UI never lies about what's mirrored |
| Webhook delivery is at-least-once and can burst | Ingestion lands webhooks on a queue → the shared upsert path (idempotent on `wa_message_id`); a periodic reconcile job backfills gaps |
| Meta platform churn (coexistence is new) | All Meta specifics live behind the provider seam; worst case we degrade to standard Cloud API behavior (no history import) without touching triage/AI layers |

### 3c. Rejected alternatives (for the record)

wacli's architecture (QR-paired linked device via whatsmeow, local SQLite+FTS
mirror, webhook fan-out) remains a useful *design reference* for the sync/store
shape — but as a transport it is third-party protocol emulation: WhatsApp
actively bans numbers using it, bans are permanent, and no triage feature is
worth the founder's number. Baileys and whatsapp-web.js share the same
disqualifier. WhatsApp MCP bridges validate the "agent runs your WhatsApp" UX we
want, but with none of the store, triage or HITL discipline this plan requires.

---

## 4. Feature set (ranked brainstorm)

### 4.1 The Reply Queue — WhatsApp Reply Zero ⭐ the core

- Every chat carries a status: **NEEDS_REPLY / AWAITING / FYI / DONE**
  (replyzero ported; clamps to AWAITING when we spoke last). Groups get a
  variant: **needs-you** only when @mentioned, directly addressed, or a
  question lands in a group where the founder is the obvious answerer.
- Dashboard ranks by `sender importance × intent × age × deadline language`
  ("by today", "client demo tomorrow") — same priority spirit as the email
  reply queue. Every row carries its prepared next action: ✍️ draft ready,
  → task hand-off, or open-thread.
- The five dashboard numbers: needs reply · commitments due · waiting on them ·
  auto-handled · muted. Unread count is deliberately absent (V1).

### 4.2 Categories = WhatsApp Business labels, upgraded to policy carriers ⭐

- **Label import + mirror.** Business-app labels import at onboarding and
  mirror two-way where the coexistence API exposes label events; `sync_state`
  per label (🏷 synced vs local) keeps the UI honest, and field staff using
  the phone's Business app keep seeing the same labels either way.
- A category answers four questions (this is the upgrade — labels become
  behavior): **notify** (instant / digest / @mention-only / never),
  **auto-reply** (never / holding reply / answer-from-system), **AI drafts**
  (always-ready / on-intent / never), **escalate if unanswered** (2 h → push…).
- Ships with defaults mapping the Business app's stock labels (New customer,
  Order, Pending payment, Paid) + ours (★ VIP, Team, Vendors, Dealer groups,
  Family & personal, 🔇 Noise). `Uncategorized` is a state, not a label
  (email doctrine).
- **Auto-learn with consent:** classifier proposes homes for new senders
  (message content + phone-number ↔ Zoho/Odoo contact match); acceptances
  become visible learned patterns under the Rules screen.
- **AI stays out of Family & personal by default.** Surfaced, never drafted,
  never auto-handled. This line buys more founder trust than any feature.

### 4.3 Drafts in your WhatsApp voice ⭐

- Reuses the 5-layer voice stack, but learns a **separate register per
  channel and per relationship**: WhatsApp ≠ email (shorter, warmer, emoji,
  "🙏", Hinglish code-switching); dealer ≠ investor ≠ service engineer.
- **Reply in the sender's language.** Detect Hindi/Kannada/Tamil/English (or
  mixed), draft in kind, one-tap switch. This is table stakes for the dealer
  network and something no US-built inbox tool does well.
- Variant chips on every draft: shorter · warmer · drop-the-ask · translate.
- Never auto-sent on VIP/Family; elsewhere per the category's autonomy setting.

### 4.4 Standing rules + the autonomy ladder

- Office-hours autoresponder with an URGENT escape hatch that pages the founder.
- **Answer-from-system rules:** order status from Odoo (live status + AWB),
  price-list PDF on request, catalog/spec-sheet sends. Read-only answers may
  fully automate; anything committing money/dates/reputation is drafts-only.
  The ladder is per-rule and visible.
- **Payment-chase cadence** on 🏷 Pending payment: 7d polite → 14d firmer +
  accounts CC'd via email (cross-channel!) → 21d escalation pack to founder.
  Outside the 24 h window the cadence uses the approved `payment_reminder`
  template — cost surfaced at the rule level.
- **Plain-language rule compiler** ("when a dealer asks for the edu deck, send
  the latest PDF and label them Edu-pipeline") → compiled rule shown for
  approval — same `email_rules.instructions` pattern.
- **Hard guardrails (not AI-editable):** never auto-send to ★ VIP or Family;
  no prices outside the published list; never promise delivery dates; ≤20
  auto-replies/hour; templates only from the approved set; every send
  audit-logged. Rules show honest stats ("41 handled, 0 corrections") —
  trust is earned.

### 4.5 Digest + dashboard (projection pattern)

- WhatsApp section joins the existing morning digest email and in-app
  dashboard: ≤3 "needs you first" items with prepared actions, commitment
  watch, group roll-up, the trust ledger (handled + muted, sample-checked).
- Same `_generate_digest`-style single computation, two projections.

### 4.6 Commitment & waiting-on tracking (both directions) ⭐

- Extract commitments from **our outbound** ("installation by month-end") →
  reconcile against `gtd_items`/calendar → digest flags the promise that never
  became work → one tap creates the task (`origin.waMessageId`).
- Extract **their** promises ("will send AWB tomorrow") → waiting-on strip with
  aging + one-tap ✍️ nudge drafts (email's per-thread Nudge, ported).
- Silence triggers: "remind me if no reply in 2 days" armed from any thread.

### 4.7 Group intelligence

- Per-group daily/weekly AI summaries (dealer sentiment, questions asked,
  decisions made); quiet groups report as "nothing for you".
- @mention/direct-address detection promotes a group into the reply queue.
- **Broadcast composer:** summarize-then-respond ("draft a monsoon delay update
  to all dealer groups") — always through the Action Broker approval gate.

### 4.8 The person, cross-channel ⭐ the moat

- Context rail beside every thread: Zoho deal stage & lifetime value, Odoo
  invoices (overdue!), ClickUp open loops, recent email, past commitments.
  Phone-number ↔ contact entity linking via graphiti + `entity_link` skill.
- The killer save: AI reads the incoming PO (4.10), sees the overdue invoice,
  and the draft confirms specs *and* nudges payment — before the founder
  extended more credit by reflex.
- One-tap: chat → ClickUp task, → CRM note, → email thread continuation.

### 4.9 AI companion — run WhatsApp by talking ⭐

- Not a new app: the existing Control-Plane chat (and its mobile PWA) gains a
  `wa_*` toolset on `agent-triage` / a new `agent-whatsapp-assistant`,
  mirroring the email agent's tool families: read/triage (`wa_find_needs_reply`,
  `wa_summarize_group`, `wa_query`), actions (`wa_draft_reply`, `wa_send` —
  HITL-gated), categories (`wa_categorize`), rules, digest.
- The scenarios that matter: *"What did I miss during the board meeting?"* ·
  *"Reply to Rajesh — confirm specs, keep the payment ask warm"* · *"What is
  the dealer network saying about monsoon delays? Draft a broadcast."* ·
  *"Who am I ignoring?"* · *"Mute Dealer North till Monday."*
- Voice-first works because the agent holds the queue + drafts + context; the
  founder supplies one sentence of judgment from a cab.

### 4.10 Media understanding

- POs/invoices/screenshots → OCR + structured extraction (amount, items,
  delivery terms) feeding drafts and CRM notes.
- Voice notes → transcription (acb_stt exists for the Note Taker) → searchable,
  summarized, triaged like text. Dealer voice notes are a way of life.

### 4.11 Search & memory

- FTS + semantic search across the synced WhatsApp history, landing in
  Postgres + pgvector exactly like email.
- "What did we quote Meher in March?" answers across WhatsApp *and* email.

### 4.12 Focus integration

- WhatsApp joins the Focus Shield: pings held during focus blocks, released at
  breaks. **WhatsApp windows** (like Email windows) become schedulable calendar
  blocks — the digest's "clear in 10 min ▸" deep-links into one.

---

## 5. AI implementation notes

| Concern | Approach |
|---|---|
| Intent classification | Mirror `engine.py`: learned deterministic patterns short-circuit → tier-fast LLM picks rule/intent with guidance + history hints. Intent taxonomy: `order_status · quote_request · payment · service_issue · scheduling · social · spam/promo` |
| Chat status | replyzero port; per-chat not per-thread (WhatsApp has no threads); group needs-you detection adds @mention/direct-address/answerable-question signals |
| Drafting | `drafting.py` pattern: thread history + sender examples + semantically-near past sends + system context (Odoo/Zoho blocks when intent warrants) on `draft_model` (tier-powerful); LLM failure returns sentinel, never a fake draft |
| Voice | `voice_profile.py` extended with `channel` + `audience` dimensions; learned from the founder's own past WhatsApp sends (quote-stripped, their side only) — the coexistence history import is what makes this possible on day one |
| Language | Detect per-message; draft in the thread's language; translation layer for the founder's reading pane (auto-translate toggle) |
| Commitments | Extraction prompt over outbound+inbound at classify time; writes candidate commitments; reconciler-style nightly diff against tasks/calendar |
| Cost control | Groups classified as digest-tier by default (batch summarization, not per-message LLM); Noise category exits the pipeline after cheap pattern checks; per-role model overrides as in `email_assistant_settings` |
| Send regimes | Every outbound decorated with its regime: `session` (free, inside 24 h window) vs `template` (₹, approved set only). Rules and the composer both surface this; templates are never improvised by the LLM |
| HITL | All sends via `request_confirmation` fail-closed; broadcast + bulk actions via Action Broker queue; autonomy ladder only ever widened by the human |
| Auditability | `wa_executed_rules` mirror + the dashboard trust ledger; every auto-send links to the rule that caused it |

---

## 6. Data model (mirrors email migrations 17→94)

```
wa_accounts        id, user_id, phone_number, display_name, waba_id, phone_number_id,
                   credentials via Integration Registry (BYOK), webhook_verify_token,
                   sync_status, history_import_phase, initial_sync_done, quality_rating
wa_chats           id, account_id, wa_chat_id (JID), kind('dm'|'group'|'broadcast'),
                   name, participants jsonb, category_id, service_window_expires_at,
                   UNIQUE(account_id, wa_chat_id)
wa_messages        id, account_id, chat_id, wa_message_id, direction, sender jsonb, kind
                   ('text'|'image'|'video'|'audio'|'voice'|'document'|'sticker'|'location'|
                    'contact'|'reaction'|'system'), body_text, transcript_text, media_ref,
                   quoted_wa_message_id, mentions text[], categories text[], intent,
                   template_name nullable (outbound template sends), send_regime,
                   sent_at, synced_at, rules_processed_at, UNIQUE(account_id, wa_message_id)
                   + FTS index + embeddings (pgvector)
wa_media           message_id, mime_type, size_bytes, storage_path, ocr_text, transcription_status
wa_contacts        account_id, phone_number, display_name, category_id, category_source,
                   entity_ref (graphiti/Zoho link), UNIQUE(account_id, phone_number)
wa_labels          account_id, wa_label_id, name, color, sync_state('synced'|'local'|'import_only')
wa_templates       account_id, name, language, body, meta_status('approved'|'pending'|'rejected'),
                   cost_hint — the approved template library rules draw from
wa_chat_status     PK(account_id, chat_id), status(NEEDS_REPLY|AWAITING|FYI|DONE),
                   reason, last_message_at, follow_up_reminded_at
wa_commitments     id, account_id, chat_id, message_id, direction('ours'|'theirs'), text,
                   due_hint, status(open|done|dismissed), gtd_item_id nullable
wa_rules / wa_actions / wa_executed_rules / wa_rule_patterns / wa_rule_guidance
                   — structural mirrors of the email quintet
wa_ai_drafts       (account_id, chat_id), draft_text, language, register
wa_assistant_settings
                   per-account: autonomy defaults, office_hours, guardrails, digest config,
                   rule_model/draft_model/chat_model, family_hands_off bool (default true)
```

Categories live as first-class rows (not just `text[]`) because they carry
policy: `wa_categories(id, account_id, name, icon, wa_label_id nullable,
notify_policy, auto_reply_policy, draft_policy, escalate_after_mins)`.

---

## 7. UI/UX — the calm design (see mockups v3)

### 7a. Prior-art study (what the mockups are grounded in)

Before v3 the mockups were feature-complete but cluttered — five stat cards, a
dense chip row, 3–4 pills + two buttons on every queue row, an always-on
multi-card context rail. A prior-art pass across paid and open-source WhatsApp
inboxes and the "calm/fast inbox" tradition showed that clutter is not a polish
problem, it's an information-architecture one, and that the fix is well-trodden.

**The tools reviewers call "clean, near-zero training":** Cooby (tabs +
inbox-zero over WhatsApp Web), Rasayel and WATI (clean three-pane), SleekFlow and
Kommo ("clutter-free", single spine), plus the calm-inbox canon — Superhuman
(one accent, keyboard-first, almost no visible buttons), HEY (Imbox/Feed/Paper
Trail — categories are *destinations*, not filters), Missive/Front/Shortwave
(context and AI summoned, not resident), and Chatwoot (the OSS reference: a
four-zone shell, Copilot-as-a-thread).

**The tools reviewers call "cluttered / steep learning curve":** Periskope,
Interakt, Gallabox, Trengo, Respond.io — and the specific complaints (too many
pills per row, a busy always-on rail, a KPI dashboard bolted onto the workspace,
multiple organizers stacked on one screen) were an exact description of our v2.

The convergent lesson — **one organizing spine, not five** — drove the rebuild.

### 7b. The six calm principles (now the house rules for this vertical)

1. **One spine.** Triage streams live in the nav; there is no stat wall and no
   chip cloud. The five numbers that were stat cards became stream counts —
   same data, clickable, one active at a time (HEY / Cooby / Rasayel).
2. **One triage number.** It's just the active stream's count. Volume, response
   time and other metrics live in a separate analytics view you visit on purpose.
3. **Quiet rows, revealed actions.** A row is avatar · name · one line · time ·
   at most one red dot ("needs you"); hover or keys surface reply/snooze/done.
   Inside a stream, rows don't re-state the category (Superhuman / WATI / Cooby).
4. **Two panes by default; context on demand.** List → thread; the CRM/ERP
   context is a "Details ▸" drawer (accordion'd, one section open), not a
   permanent rail (Missive / Front / Chatwoot).
5. **AI at the point of writing.** One "✦ Suggested reply" chip above the
   composer, expandable to a copilot thread — never a standing AI column
   (SleekFlow / Shortwave / WATI).
6. **One accent, greyscale rest.** Cyan = active/primary/AI; WhatsApp green =
   send & outbound only; a single red dot = needs you; gold ★ = VIP (a glyph,
   not a fill); amber only for real payment aging, in context. Everything else
   stays grey until it earns attention (Superhuman).

**The governing constraint for every future feature:** it lands as a new stream
in the nav, on a settings surface, or as a hover/drawer affordance — *never* as
another always-on element on the queue or the thread. That single rule is what
the cluttered tools violated, per their own reviews.

### 7c. The screens

Every screen renders inside the real control-plane shell (icon rail → streams nav
→ main) so layout, tokens and components translate 1:1 into
`workbench/control_plane/src/app/whatsapp/`. Screen 8 is a build-notes sheet:
the principle→screen→prior-art map, color-as-signal legend, and a component map
(mockup element → existing email/control-plane component to reuse → net-new).

| # | Screen | What it proves |
|---|---|---|
| 1 | **Connect** | Embedded Signup + coexistence stepper; observable phased import; one quiet capability card stating the 24 h window, template pricing and label caveats up front |
| 2 | **The queue** | The whole home is two panes: triage-streams nav (the single spine, replacing v2's stat cards + chip row) and quiet near-textual rows with a single "needs you" dot and hover-revealed actions |
| 3 | **Conversation** | List + thread; 24 h window as a quiet header chip + `/` template picker; AI as one "Suggested reply" chip in the composer; the CRM/ERP moat in an on-demand accordion drawer (the overdue-invoice interception) |
| 4 | **Categories** | A settings surface (depth allowed): labels as policy rows (notify / auto-reply / drafts / escalation), only the meaningful cell bright, Family "AI hands off", uncategorized drained by evidence-backed suggestions |
| 5 | **Rules** | Rule cards with honest stats + nested learnings, the autonomy ladder visible per rule, template costs surfaced, an un-editable hard-guardrails card, plain-language compiler |
| 6 | **Digest** | ≤3 "needs you first" with prepared actions; commitment watch both ways; sections divided by whitespace + one label color, not six filled cards |
| 7 | **Companion** | Mobile PWA chat with quiet genUI queue/draft cards; approve-&-send as the only send |
| 8 | **Build notes** | Principles→screens→prior-art map, color-as-signal legend, component reuse map — the implementation checklist |

---

## 8. Competitive positioning (why not buy?)

| Tool | What it is | Why it doesn't solve this |
|---|---|---|
| Periskope, TimelinesAI, Cooby | WhatsApp shared inboxes / CRM syncers for teams | Team-inbox economics, generic AI, no founder-personal triage, and none can see your ERP ledger, tasks, calendar or email while drafting |
| WATI / Interakt / BSP suites | Cloud-API marketing + support bots | Campaign/bot-first, not inbox-management; nothing for the founder's own thread list |
| WhatsApp MCP bridges | Agent access to WhatsApp | Right instinct, wrong transport (unofficial) and no store, no triage discipline, no HITL, no trust ledger |
| **Us** | The founder's whole company (CRM/ERP/tasks/email/calendar/memory) standing behind every WhatsApp reply, with email-grade triage doctrine, on the official API | The moat is the context graph + the already-earned trust patterns, not any single feature |

---

## 9. Risks & open questions

| # | Risk / question | Position |
|---|---|---|
| R1 | **Label API coverage** in coexistence is partial/evolving | Import-once + local ownership is the floor; two-way sync where the API allows; `sync_state` per label keeps the UI honest |
| R2 | **24 h window + template pricing** | Auto-replies are session messages (free, inside window); proactive nudges outside the window use the approved template library; regime + cost are ambient UI (thread pill, rule cards, draft cards) |
| R3 | **Privacy: business chats pipe through LLMs** | Family & personal category is hands-off by default (surface, never draft, never auto-handle); per-category AI opt-out; all processing through the gateway's existing BYOK/routing; audit log |
| R4 | **India DPDP / consent** for storing counterparty messages | Same posture as email (we store our own correspondence); document retention policy; deletion honored via reconcile pass |
| R5 | **Group consent optics** (summarizing groups) | Summaries are private to the founder — no content leaves; broadcast sends always human-approved |
| R6 | **Meta platform churn** (coexistence is new; history/label sync phases may change) | All Meta specifics behind the provider seam; worst case degrade to standard Cloud API (no history import) without touching triage/AI layers |
| R7 | **The personal SIM stays unmanaged in v1** | Accepted consequence of official-only. Practical mitigation: business traffic migrates to the business number over time (the Business app makes this natural); revisit only if Meta opens an official personal-number path |
| R8 | **Coexistence availability** (region/tier gating by Meta/BSP) | Verify eligibility for our WABA early in W0 — it's the plan's only hard external dependency; fallback is standard Cloud API onboarding with forward-only history |

---

## 10. Suggested phasing

> **Update 2026-08-01 (doc-truth pass):** this W0–W4 phasing is the original proposal and
> is superseded by §11, which records what was actually built as W0–W14 (the build split
> the work into finer slices and went well past W4). Read §11 for current state.

- **W0 — Pipe + store (no AI):** Cloud API onboarding via Embedded Signup +
  coexistence; webhook ingestion → queue → idempotent upsert into
  `wa_accounts/chats/messages/media`; history + label import with observable
  progress; FTS; read-only chat UI + Connect screen. *Exit: the founder reads
  and searches the company number's WhatsApp in the control plane.*
- **W1 — Send + hand-offs:** session-window-aware sends with HITL; template
  library bootstrap + approval tracking; message → task capture; contact ↔
  Zoho/Odoo entity linking. *Exit: replies sent from the dashboard; every chat
  shows its CRM context.*
- **W2 — Triage brain:** classifier + chat status + categories-as-policy +
  reply queue dashboard + digest section + auto-handled ledger. *Exit: the
  founder stops opening the phone app to find out what matters.*
- **W3 — Voice + automation:** drafting with WhatsApp voice profile +
  multilingual replies; standing rules (office hours, order-status
  answer-from-Odoo, payment cadence via templates); commitment/waiting-on
  extraction + nudges. *Exit: ≥50% of routine asks auto-handled with 0
  corrections/wk.*
- **W4 — Companion + groups:** `wa_*` agent tools in control-plane chat + mobile
  PWA; group summaries + broadcast-with-approval; media OCR + voice-note
  transcription; Focus Shield / WhatsApp windows. *Exit: a full day managed
  from the companion without opening WhatsApp.*

Each phase lands behind the existing patterns (provider seam, hook registry,
rules quintet, HITL) so nothing here forks the architecture — WhatsApp is the
proof that the email vertical's shape was a *channel* shape all along.

---

## 11. Build status (2026-07-23)

**W0 — pipe + store — BUILT.**
- `infra/postgres/102_whatsapp.sql`: `wa_accounts / wa_chats / wa_messages /
  wa_media / wa_contacts / wa_labels / wa_chat_status / wa_sync_log` + FTS.
- `apps/services/whatsapp_ingestion/`: provider seam (normalized dataclasses,
  `WhatsAppCloudProvider`, `parse_webhook` total parser, factory), the
  idempotent `persist` path, and the `post_sync` hook registry.
- `apps/services/gateway/gateway/routes/whatsapp/`: accounts, chats + `/streams`
  counts, messages + FTS search, window-aware send, and the public webhook
  (verify + receive → persist → hooks); registered in `main.py`.
- `workbench/control_plane/src/app/whatsapp/`: the calm read surface (streams
  nav, quiet queue, conversation) + the `/api/whatsapp` proxy + nav entry.

**W1 — send + hand-offs — BUILT (send/templates/capture/context).**
- `infra/postgres/103_whatsapp_templates.sql` + `transport/templates.py`: the
  approved template library (list / upsert / bootstrap default set).
- `transport/capture.py`: `/whatsapp/capture-task` — message → GTD inbox item,
  idempotent on `origin.wa_message_id`.
- `transport/context.py`: `/whatsapp/chats/{id}/context` — contact + entity ref
  + open loops + stats (live Zoho/Odoo fields deferred, degrades honestly).
- Frontend: window-aware composer (text / template picker), Details drawer,
  per-message capture affordance.

**W2 — triage brain — BUILT (backend, wired end-to-end).**
- `automation/replyzero.py`: the Reply Zero chat-status classifier
  (NEEDS_REPLY/AWAITING/FYI/DONE, DM vs group @mention) + `classify_chats` hook.
- `automation/intent.py`: a deterministic Hinglish-aware intent classifier
  (order_status/quote/payment/service/scheduling/social/spam) + the
  `on_new_messages` hook (idempotent via the `rules_processed_at` watermark).
- `104_whatsapp_categories.sql` + `automation/categories.py`: categories as
  policy carriers (notify/auto-reply/draft/escalate) with the default set
  (Family hands-off, Noise silent) + list/bootstrap/patch route.
- `digest.py`: the `/whatsapp/digest` projection (≤3 needs-you + calm counts).
- `scheduler_hooks.py` + `main.py`: the hooks are registered at startup and the
  webhook fires them, so an inbound message now flows webhook → persist → intent
  → chat-status → surfaces in `/streams`, the queue and the digest. The frontend
  stream counts light up from this automatically (no UI change needed).

**W3 — automation engine — BUILT (deterministic core, backend).**
- `automation/rules.py`: `decide_action` — the pure auto-reply autonomy ladder
  (answer_from_system / holding_reply / draft / none) with `requires_approval` +
  `via_template`, enforcing the hard guardrails first (VIP + Family never
  auto-send; Family hands off; social/spam muted). `/whatsapp/rules/preview`
  dry-runs it over needs-reply chats — what WOULD happen, no sends.
- `105_whatsapp_commitments.sql` + `automation/commitments.py`: promises tracked
  both ways. `extract_commitment` is pure + conservative (a promise verb is
  required), Hinglish/curly-quote tolerant, with a verbatim due hint;
  `apply_commitments` runs in the on_new_messages pipeline (watermarked on
  `commitment_checked_at`), tagging ours (digest watch) vs theirs (chase).
  `/whatsapp/commitments` lists them.
- `digest.py`: the brief now carries the commitment watch (our open promises,
  with a "never became a task" flag) + a waiting-on count.
- `106_whatsapp_ai_drafts.sql` + `automation/drafting.py`: AI drafting in the
  founder's WhatsApp voice (short/warm/emoji-tolerant, reply in the thread's own
  language via a pure Devanagari-vs-Latin detector), with the email drafter's
  two doctrines — conversation-as-DATA and sentinel-on-failure (NO_DRAFT / LLM
  error → no fabricated draft). Cached in wa_ai_drafts; generate/get routes. The
  composer gains a "✦ Suggest reply" chip (AI at the point of writing).
- `automation/outbound.py`: the approval-gated broadcast composer.
  `/whatsapp/broadcast` never sends directly — it routes ONE Action Broker
  proposal at SUGGEST authority (→ NEEDS_APPROVAL) and asserts the gating held;
  the real sends live only in the registered `whatsapp.broadcast` handler
  (broker non-negotiable #4). The founder's own explicit reply stays direct
  (that tap is the human in the loop); automation and one-to-many go through
  approval.

**W4 — companion + groups — BUILT (group intelligence + waiting-on nudge).**
- `108_whatsapp_group_summaries.sql` + `automation/groups.py`: "groups become one
  paragraph" (value V4). One cached AI summary per group chat — what was
  discussed, sentiment, whether the founder was addressed, and the ≤5 points
  worth their eye. Pure builder + parser (validates the sentiment enum, clamps
  key-points, rejects an empty summary); `summarize_group` OR-s the model's
  `mentions_you` with a deterministic @mention check so a direct address is never
  missed, and carries the drafting doctrines (transcript-as-DATA,
  sentinel-on-failure). `summarize_stale_groups` is a bounded (20/pass),
  watermarked (`covered_through`) schedule/digest trigger, never the hot webhook
  path. Routes: `POST /groups/{id}/summarize`, `GET /groups/summaries`.
- **Waiting-on nudge drafts (W4.2) — completes the "no dropped promises" loop.**
  The theirs-direction commitments (what they owe us) become one-tap chases.
  `commitments.py` gains a pure `build_nudge_messages` (gentle/warm register,
  conversation-as-DATA, NO_DRAFT sentinel) and `draft_nudge` (loads the 'theirs'
  commitment + a short thread excerpt, reuses the Devanagari language detector,
  sentinel-on-failure); `POST /commitments/{id}/nudge` returns a DRAFT the
  founder reviews and sends through the existing composer (which owns the 24h
  window / template logic — the nudge seam never sends). The `digest` now
  surfaces the waiting-on *list* (each with its nudge id), and the per-chat
  `context` rail carries the chat's open waiting-on commitments. The Details
  drawer renders a "Waiting on them" section with a "✦ Nudge" chip that drafts
  and drops the text into the composer.
- **Voice-note transcription (W4.3) — voice notes join the brain.** Dealers live
  on voice notes; they used to land as a bare `[voice]` with empty `body_text`,
  invisible to triage/intent/commitments/search. `persist.py` now marks
  voice/audio media `transcription_status='pending'` at ingest (canonical
  `is_transcribable` predicate lives in the lower layer). `automation/
  transcription.py` downloads the audio via the account's Cloud API provider,
  transcribes it through the platform STT tier (`acb_stt` → LiteLLM), writes
  `wa_messages.transcript_text`, and RESETS the intent/commitment watermarks so
  the transcript flows through the SAME deterministic classifiers — a spoken
  "kal AWB bhej dunga" becomes a real waiting-on commitment. The classifiers now
  read an effective-text (`COALESCE(NULLIF(body_text,''), transcript_text)`).
  STT is a network call, so it runs on demand (`POST /messages/{id}/transcribe`)
  or on a bounded schedule (`transcribe_pending`, 25/pass), never the hot webhook
  path; download/STT failure marks the media `failed` and returns a sentinel,
  never a fabricated transcript. The transcript feeds the existing FTS index
  (already covers `transcript_text`) and shows in the thread bubble, with a
  one-tap "Transcribe" chip on untranscribed inbound voice notes.

**W5 — companion agent — BUILT (the "companion AI" headline).**
`apps/agents/agent-whatsapp-assistant` is a MAF agent (structure mirrors
agent-email-assistant: `agents.py` `build_agents()` + `config.json`
`runtime: "maf"`, registered in the gateway allowlist + `_AGENT_REGISTRY`). It
gives the founder conversational command of the vertical — every tool is a thin,
user-scoped wrapper over the `/whatsapp/*` routes, so it inherits their
guarantees. 13 tools: read/triage (`list_whatsapp_accounts`, `whatsapp_brief`,
`list_whatsapp_chats`, `read_whatsapp_chat`, `search_whatsapp`,
`whatsapp_waiting_on`, `whatsapp_my_commitments`, `whatsapp_chat_context`),
understanding (`summarize_whatsapp_group`, `list_whatsapp_group_summaries`,
`transcribe_whatsapp_voice_note`), and drafting
(`draft_whatsapp_reply`, `draft_waiting_on_nudge`). **DOCTRINE: the companion
DRAFTS, the founder SENDS** — there is deliberately NO send tool, so the worst it
can do is prepare words the founder reviews (a free-form reply is the founder's
own tap; one-to-many goes through the broker). Tools carry `chat_id` /
`message_id` / `commitment_id` forward so a `commitment_id` from `whatsapp_brief`
feeds `draft_waiting_on_nudge` in one flow. Runs on the BYOK LiteLLM tier
(`tier-balanced`), never native Copilot.

**W6 — chat snooze / remind-me — BUILT (an inbox staple).** Defer a conversation
out of the triage queue until a chosen time, then let it resurface on its own.
`109_whatsapp_chat_snooze.sql` adds `wa_chat_status.snoozed_until` (a partial
index for the handful of snoozed chats). Snooze is an ORTHOGONAL overlay on Reply
Zero — the chat keeps its real status; the queue reads just filter
`snoozed_until IS NULL OR snoozed_until <= now()`, so a snooze **auto-expires with
no batch**. `transport/snooze.py` exposes `POST /chats/{id}/snooze` (pure
`parse_snooze_until` validates the client-supplied ISO instant — future, sane
horizon; the browser computes the absolute time in the founder's own tz) and
`POST /chats/{id}/unsnooze`. A **new inbound message wakes a snoozed chat**: the
`recompute_chat_status` upsert clears `snoozed_until` via a CASE that fires ONLY
when *that* chat's last message actually changed and the new one is inbound (a
blanket clear would defeat snooze, since `classify_chats` sweeps every chat). The
streams/list/digest all hide snoozed chats and a new **"Snoozed" nav stream**
surfaces them; the conversation header gains a Snooze menu (Later today / This
evening / Tomorrow 9am / Next week) and a one-tap "wake". An OUTBOUND reply never
wakes a snooze.
*(Fix, task 4011: a snooze keeps a group @mention in Needs reply.
`recompute_chat_status` reads the account phone when the caller gives none.
Fence: `tests/unit/test_whatsapp_snooze_mention_r8.py`.)*

**W7 — Pulse (analytics / insights) — BUILT (the founder-CEO's "am I keeping
up?").** A read-only projection (`pulse.py`, alongside `digest.py`) over the
classified store: `GET /whatsapp/pulse?days=` returns the typical reply time
(median + p90 minutes from each answered inbound to the founder's next outbound),
how many they replied to, in/out volume + active chats, **who has waited longest**
(open NEEDS_REPLY, not snoozed, oldest first), inbound load **by intent**, and the
**busiest chats** over the window. The aggregation maths (`median`, `percentile`
nearest-rank, `summarize_response_times` — drops negatives/None, robust to
outliers) is pure and unit-tested; the reply-latency pull is a bounded LATERAL
next-outbound join, all validated on real Postgres 16. A calm `/whatsapp/insights`
screen (headline tiles + waited-longest list + intent bars + busiest list, with a
7/30-day toggle) hangs off a new "Pulse" nav entry. No migration, no LLM — honest
projection of what the pipeline already wrote.

**W8 — saved replies / quick snippets — BUILT (an inbox staple).** The answers a
founder types ten times a day (price list, address, GST number, catalogue link).
`110_whatsapp_saved_replies.sql` adds `wa_saved_replies` (title, body, optional
`/shortcut` with a partial unique index per account). `transport/saved_replies.py`
is plain account-scoped CRUD (`GET/POST/PATCH/DELETE /whatsapp/saved-replies`);
`normalize_shortcut` is pure (lowercased, single leading `/`, `[a-z0-9_]`, empty →
None) and the shortcut-collision surfaces as a 409. **Distinct from templates** —
a saved reply is a free-form snippet dropped into the composer INSIDE the 24h
window, where a template is the Meta-approved message required once it closes. A
`/whatsapp/settings/replies` CRUD screen manages them; the composer gains a
"⚡ Saved" picker (appends the snippet to the draft) beside "Suggest reply". The
partial unique index (NULLs coexist, duplicate shortcut rejected) was verified on
real Postgres 16.

**W9 — background enrichment scheduler — BUILT (makes W4.1 + W4.3 autonomous).**
Group summaries and voice transcription were built as bounded, watermarked batch
passes but only ran on-demand — WhatsApp had no background loop (it's
webhook-driven). `whatsapp/scheduler.py` adds ONE lightweight loop that
periodically sweeps every live account through `summarize_stale_groups` +
`transcribe_pending`, wired into the gateway lifespan (start on boot, cancel on
shutdown) alongside the email/tasks schedulers. **Cost-gated OFF unless
`WHATSAPP_ENRICHMENT=1`** (each cycle can call the LLM and STT); interval via
`WHATSAPP_ENRICHMENT_INTERVAL_SECS` (default 900s, min 120s). Both passes are
per-pass bounded and only touch stale/pending rows, so a caught-up account does
no work, and a per-account failure is logged, never fatal to the sweep. Since task
566 S3 the sweep binds each organization in turn. Before, it read no row under
FORCE RLS, so **turning the flag on now starts paid model calls for every live
member account**. The limits of one cycle are per account: 20 group summaries, 25
voice notes and 32 embeddings. No limit covers all organizations together. An
account whose owner is not an active member of its organization gets no work
(`my_day_loop.departed`), because the Console bills the organization of the owner.
A person with an active membership in two organizations gets no work in either one.
A group whose call gave no summary, also after an outage, waits 6 hours.
**A closed organization pays for no voice note (task 6836 slice 1b).** The loop asks the
Console before each note, as the voice-note button does (`customer_console.md` §6A.10d).
With no clear yes, the note stays `pending` for a later cycle. Slice 1b must be on
production before the flip. Fence: `test_wa_enrichment_bound_r8.py`. The pure
gate (`enrichment_enabled`) + interval clamp (`resolve_interval`) + the
single-cycle sweep (`run_enrichment_cycle`, with per-account error resilience)
are unit-tested; the on-demand routes keep working regardless of the flag.

**W10 — semantic search over history — BUILT (reuses the proven email/mem0
embedder).** Find a chat by MEANING, not just keywords — and because the embedded
text is the message body PLUS its voice-note transcript, a spoken "kal AWB bhej
dunga" is findable too. Faithfully mirrors the email vertical's Phase-2 embeddings
(migration 73): `111_whatsapp_embeddings.sql` adds `wa_message_embeddings`
(pgvector `vector(1536)`, ivfflat cosine, per-row model + content_hash);
`whatsapp_ingestion/wa_embeddings.py` embeds a bounded batch through the LiteLLM
gateway's `/v1/embeddings` (the SAME path mem0 + email use — **no new infra**, the
concern that deferred OCR does not apply here), gated by
`whatsapp_semantic_search_enabled` (reusing `email_embedding_model`). `/whatsapp/
search?hybrid=true` keeps recall LEXICAL (every FTS match returned) and only
RE-ORDERS by `0.5·ts_rank + 0.5·cosine`, so a keyword hit is never dropped and an
unembedded message still ranks on its lexical score. The enrichment sweep (W9)
also backfills embeddings per account (no-op when the flag is off), and the
companion agent's `search_whatsapp` passes `hybrid=true` so it benefits
automatically. The Python `content_hash` was verified byte-for-byte against the
SQL predicate on real Postgres 16 — including the trailing-newline case that once
thrashed the email version — so the sweep never re-embeds a settled message.
(pgvector isn't installed on the sandbox cluster, so the vector DDL itself rides
on migration 73's prod-proven equivalence.)

**W11 — Connect-a-number onboarding wizard — BUILT (the app becomes usable).**
Everything above assumes a connected WhatsApp Business number; the connect flow
was a DISABLED "Embedded Signup" button, so registration meant a hand-rolled API
call. W11 replaces it with a guided, VERIFIABLE wizard at `/whatsapp/connect`:
(1) prerequisites with links to the exact Meta pages, (2) the webhook Callback URL
+ Verify token to paste into Meta → Configuration (copy buttons; the URL from
`WHATSAPP_PUBLIC_URL` or a domain field), (3) a credentials form with a **"Test
connection"** that calls Meta's Graph API for real — a new provider
`get_phone_number_profile()` GETs the phone-number id, so a 200 proves the token
works and shows the verified name / number / quality rating, and **Connect is
gated on a successful test** so a broken token is never saved — and (4) a done
screen. `POST /whatsapp/accounts/verify` (never writes; returns Meta's own error
cleaned up via the pure `friendly_meta_error`) and `GET /whatsapp/connection/info`
back it. Honest by design: it names what Meta actually requires rather than faking
a one-click flow the platform can't deliver without app review. **To go live in
production, set three env vars:** `WHATSAPP_APP_SECRET` (webhook HMAC),
`WHATSAPP_VERIFY_TOKEN` (or use the wizard's per-account token), and
`WHATSAPP_PUBLIC_URL` (so the wizard shows the real Callback URL). Historical
backfill still awaits coexistence/Embedded-Signup; the inbox starts fresh from
connection.

**W12 — Embedded Signup one-click connect — BUILT (the top-tier UX).** The
genuine best onboarding: **"Continue with Facebook"** → pick your number in
Meta's popup → done, with **zero copy-pasting**. The connect page now fetches
`connection/info` and, when the Meta app is Embedded-Signup-configured
(`WHATSAPP_APP_ID` + `WHATSAPP_ES_CONFIG_ID`), leads with the one-click card and
offers the W11 manual wizard as a secondary path; otherwise it goes straight to
the wizard (which hints how to unlock one-click). The button loads the Facebook
JS SDK, calls `FB.login` with the ES `config_id` (`response_type: code`), and a
`message`-event listener captures the `phone_number_id`/`waba_id` the user picks;
those go to `POST /whatsapp/connect/embedded`, which **exchanges the code for a
token server-side** (the App Secret never touches the browser), verifies the
number, **subscribes the app to the WABA so webhooks flow**, and stores the
account via a `persist_account` helper shared with the manual path. Graceful
degradation is the design: it's honest one-click when Meta allows it, honest
guided-manual when it doesn't. This does need the Meta app to have Embedded
Signup access (Tech-Provider / app review) to actually run — so it's wired
correctly and unit-tested, but its live end-to-end path can only be exercised
against a configured app.

**W13 — multi-number management — BUILT (parity with the email app).** The queue
was hardwired to the first account; now an **account switcher** in the nav footer
lists every connected number (avatar + name + count), switches the active one,
and links to "Connect another number". The active number scopes the streams,
chat list, and conversation (`account_id` threaded through
`fetchStreams`/`fetchChats`/`Conversation`); switching resets the open chat +
stream and reloads. The default number is selected on load.

**W14 — WhatsApp in the Integrations settings page — BUILT (managed centrally).**
The integration now appears on `/integrations` as a first-class card, faithfully
mirroring the **ClickUp** multi-account precedent (both are `wa_accounts`/
`task_accounts` per-account tokens, not process-wide env keys). Backend: a
`whatsapp` entry in `_SETUP_GUIDES` (label, docs, no env_vars) + the
`communication` category + `_is_configured → False` (its connected state is the
number count). Frontend: `/integrations` overrides `configured` from the real
`/api/whatsapp/accounts` count (like ClickUp), and a dedicated `WhatsAppConnector`
side-panel LISTS the connected numbers, DISCONNECTS them
(`DELETE /whatsapp/accounts/{id}`, which already existed), and links out to the
in-app connect wizard — so the integration is managed centrally while initiating
a connection stays in the app (as requested). No new backend lint/test debt (the
integrations.py registry edit adds zero ruff errors); frontend `next build`
compiles.

**Tests:** 227 backend unit tests (`pytest -k whatsapp`) — webhook parser,
persist (incl. voice→pending), post-sync registry, route helpers (signature/
window/regime), templates, capture, context, Reply Zero, intent (20 cases),
categories, digest + hook wiring, the auto-reply ladder (12), commitment
extraction + nudge drafting (24), voice-note transcription (11 — predicate,
status lifecycle, watermark reset, sentinel-on-failure), group intelligence
(13 — builder/parser/summarize orchestration), the companion agent (9 — tool
surface, drafts-only doctrine, config/tool drift guard, mocked-gateway
formatting; `build_agents()` constructs the MAF agent with all 13 tools), chat
snooze (12 — the pure wake-time validator + route registration), Pulse
(8 — median/percentile/response-time folds + route registration), saved
replies (15 — the pure shortcut normalizer + route registration), the
enrichment scheduler (6 — the pure gate/interval helpers + cycle sweep with
per-account error resilience), semantic search (7 — the pure embed-text /
content_hash helpers + the disabled-by-default query gate), and the connect
wizard (10 — the pure Meta-error extractor, the verify route with a mocked
provider, and the connection-info route). All new code `ruff`-clean; the frontend
`next build` compiles the snooze + Pulse + saved-reply + connect surfaces, the
gateway app imports cleanly with the scheduler wired into the lifespan, and
`uv sync` installs the new agent workspace member cleanly. The connect wizard
count grows to 24 with W12's Embedded Signup (the ES config flags on
`connection/info`, the "not configured" guard, and a fully-mocked happy path
through code-exchange → verify → subscribe → persist).

**Deploy validation (2026-07-24, this sandbox).** The production deploy runs on
the Hostinger VPS via `deploy/hostinger/deploy.sh` (`git pull → docker compose →
apply_migrations.sh → smoke`); the sandbox can't reach that VPS, so the branch is
the deployable artifact. What WAS validated here:
- **Migrations 102–110 against a real Postgres 16** (initdb'd local cluster, not
  Docker — the daemon is unavailable here). Fresh apply is clean; re-apply is
  fully idempotent (all `IF NOT EXISTS`, zero errors) — safe for
  `apply_migrations.sh` on every deploy. A functional smoke test seeded a full
  object graph and ran the actual route SQL (the FTS search, the LATERAL
  last-message join, the digest aggregation, the commitment partial-index query);
  `EXPLAIN` confirms the FTS query uses `idx_wa_messages_fts` (Bitmap Index Scan,
  not a seq scan) — the tsvector expression matches the index byte-for-byte. The
  `credentials_encrypted` NOT NULL fired as designed. The **W6 snooze SQL** was
  functionally verified on the same cluster: the queue filter hides a snoozed chat
  and the "Snoozed" stream surfaces it; a new INBOUND message clears the snooze
  via the `recompute_chat_status` CASE while an OUTBOUND reply does not. The **W8
  saved-replies** partial unique index was verified too: two NULL shortcuts
  coexist on one account while a duplicate `/shortcut` is rejected. For **W10**,
  the Python `content_hash` was proven byte-for-byte equal to the SQL predicate
  (`encode(sha256(convert_to(...)))`) on the same cluster, including a body with a
  trailing newline — the exact case that once thrashed the email embedder. The
  vector DDL (migration 111) could not run locally (pgvector isn't installed on
  the sandbox cluster) and rides on migration 73's prod-proven equivalence — the
  one open item. **Caveat closed** (bar the pgvector DDL, noted).
- **Frontend `next build` PASSES.** `npm ci` FAILS on a PRE-EXISTING lockfile
  drift (package-lock is missing `@emnapi/*` platform deps — unrelated to
  WhatsApp; nothing here touches package.json/lock), so I validated via
  `npm install` + `npm run build`: the production build compiles the whole app
  including `/whatsapp` (prerendered static) and `/api/whatsapp/[...path]`
  (dynamic) — my TSX/TS typechecks and builds under real Next 16. **Caveat
  closed.** The lockfile drift is a separate deploy blocker worth fixing on its
  own (it would break CI's `npm ci`), but it is out of scope for this branch.

**Frontend settings screens — BUILT (build-validated).** `/whatsapp/settings/
categories` (the policy table — editable notify/auto-reply/draft dropdowns that
PATCH optimistically, seed-defaults fallback, guardrail note) and
`/whatsapp/settings/rules` (the dry-run of the auto-reply engine over the
needs-reply queue — summary tiles + per-chat "would do / why", no sends). Both
reachable from an AUTOMATION nav section and confirmed by a real `next build`.
A PATCH verb was added to the `/api/whatsapp` proxy.

**Deferred — CRM/ERP integrations (Zoho CRM + Odoo), noted for later.**
Neither is a first-class platform integration yet (no Odoo client exists; the
`odoo_id`/`zoho_id` columns in `acb_graph` are reserved slots, not live sync).
The WhatsApp seams that would consume them are already in place and degrade
honestly without them:
- **Chat context rail** (`transport/context.py`) resolves the contact's CRM/ERP
  entity via a stable `<system>:<kind>:<id>` `entity_ref`; the live deal/invoice
  fetch is the deferred half.
- **`answer_from_system`** (the auto-reply ladder in `automation/rules.py`)
  already *decides* to answer order-status from Odoo (`system_source=
  "odoo_order_status"`); only the fetch is stubbed.
The correct sequencing is **platform Zoho/Odoo integration first** (an ingestion
source/agent alongside the existing ClickUp/Zoho references), *then* WhatsApp
consumes it through the shared layer — never a bespoke WhatsApp-only client.
Until then the vertical is fully functional; these rules simply fall through to a
normal draft.

**Next (buildable now, no CRM/ERP dep):** document/image OCR — the media-
understanding sibling of voice transcription (`wa_media.ocr_text` is already
provisioned) — deferred pending a vision-model tier, since the codebase has no
LLM-vision precedent yet; semantic search over history (pgvector embeddings on
`wa_messages`, already indexed for FTS); scheduler wiring for the bounded batch
~~group intelligence~~, ~~waiting-on nudge drafts~~, ~~voice-note transcription~~,
the ~~`wa_*` AI companion toolset~~, ~~chat snooze~~, ~~Pulse analytics~~,
~~saved replies~~, the ~~batch-trigger scheduler wiring~~, and ~~semantic search~~
are now BUILT (W4.1–W10). To activate in production, first check that production
serves slice 1b of task 6836 (see W9). Then the owner flips: `WHATSAPP_ENRICHMENT=1`
turns on the autonomous group/voice/embedding sweep, and
`whatsapp_semantic_search_enabled=true` turns on hybrid semantic ranking — both
cost-gated off by default. A frontend WhatsApp search UI (the hybrid route is
consumed by the companion agent today) is the remaining surface.

**Next (integration-bound, later):** wire `answer_from_system` to live Odoo
order-status; the Embedded Signup onboarding flow + real coexistence history
import; an LLM refinement layered onto the deterministic intent/status
classifiers for the ambiguous tail; the single-reply auto-send executor
(reusing the broker handler seam). These need the Zoho/Odoo/Meta integrations or
a running stack to validate end-to-end.

---

## 12. Self-serve connect for a WhatsApp Business account (2026-10-06)

**Owner directive, 2026-10-06.** A member connects their own WhatsApp Business
account the way they connect a mailbox. The agent then reads the messages,
triages them and gives insights, and the member can chat over them. It is
official only: a business number on the Cloud API, never the whatsmeow bridge.

**Verified against code and production on 2026-10-06** at `origin/main`
`e32bb2425`. This section wins over §3, §9 and §11 where they disagree. It does
not change the WS-47 assistant channel (`whatsapp_assistant_channel.md`), which
shares the same Meta app.

### 12.1 The shape of the connect

1. The member opens `/whatsapp/connect` and selects **Connect WhatsApp
   Business**.
2. Meta's Embedded Signup popup opens. The member signs in to Facebook, picks
   their business portfolio, and picks their WhatsApp Business app number.
3. They scan a QR code with the WhatsApp Business app on their phone. This is
   Meta's **coexistence** mode. The number stays on the phone app, and messages
   go to both places.
4. Metorite receives the code and swaps it for a token on the server. It
   subscribes its app to the member's WhatsApp Business Account (WABA), and it
   starts the history sync.
5. The last six months of 1:1 chats arrive, and new messages flow from then on.
   Messages that the member sends from the phone arrive as echoes.

The customer creates no Meta app, pastes no token and sets no webhook. Metorite
owns one Meta app as a **Meta Tech Provider**. The customer pays Meta for any
paid message through their own WABA payment method. Metorite does not resell
messages.

### 12.2 What coexistence does not carry

Meta's coexistence mode does not deliver group chats, broadcast lists,
disappearing or view-once messages, live location, or calls. Throughput is 20
messages a second. The connection drops if the phone app is inactive for about
14 days. So the group features of §4 (W4.1, "groups become one paragraph") get
no data from a coexistence number. The connect screen says so.

### 12.3 Measured state (2026-10-06)

| # | Finding | Where | Severity |
|---|---|---|---|
| F1 | **The webhook binds no tenant.** It reads `wa_accounts` on an unbound session. Production has FORCE RLS and a NOT NULL `organization_id` on every `wa_*` table (read on the box, 2026-10-06). The account lookup returns no row, and the route logs `whatsapp.webhook.unknown_number` and answers 200. **Every inbound batch is dropped in silence.** The comment at `transport/webhook.py:118` says the tenant comes from the account row, and the code does not do it | `transport/webhook.py:80-132`, `whatsapp_ingestion/persist.py:244` | 🔴 P0 |
| F2 | The same unbound session runs the post-sync hooks, the scheduler, the bridge push routes and the verify fallback | `automation/replyzero.py:142`, `intent.py:120`, `groups.py:201`, `transcription.py:153`, `outbound.py:72`, `scheduler.py:60,77`, `transport/bridge.py:315-470`, `transport/webhook.py:64` | 🔴 P0 |
| F3 | Embedded Signup asks for no coexistence. `featureType` is `""`. The listener never reads `data.event`, so CANCEL and ERROR look like FINISH. WA-C2 fixes it | `connect/page.tsx:497-570` | 🟠 |
| F4 | The parser never reads `change.field`. `history`, `smb_message_echoes` and `smb_app_state_sync` save nothing. Every message is `direction="in"`, and statuses are dropped | `providers/webhook.py:117-199`, `persist.py:244-270`. WA-C3 fixes it (BUILT 2026-10-07) | 🟠 |
| F5 | No `smb_app_data` sync call exists. Meta allows 24 hours, and after that the member must connect again. WA-C3 adds the call and a retry route (BUILT 2026-10-07, dark behind `WHATSAPP_HISTORY_SYNC`) | — | 🟠 |
| F6 | A Cloud account stays `sync_status='importing'` forever. A failed WABA subscribe is logged and swallowed, and the UI says done. Since WA-C2 the Embedded Signup path writes `live`, and a failed subscribe saves no row. The manual path still writes `importing` (open) | `transport/accounts.py:230`, `connect.py:403-418`, `page.tsx:504` | 🟠 |
| F7 | A number is unique per member, not per platform. The webhook picks one row with `fetchone()`, so two connections of one number collide, possibly across orgs | `102_whatsapp.sql:43`, `webhook.py:80-87` | 🟠 |
| F8 | `verify_signature` accepts an unsigned POST when `WHATSAPP_APP_SECRET` is unset | `webhook.py:37-39` | 🟠 |
| F9 | Graph `v21.0` is pinned in four places, and the provider ignores `WHATSAPP_GRAPH_VERSION` | `connect.py:32`, `providers/cloud_api.py:24,37`, `app/whatsapp/lib/api.ts:112` | 🟡 |
| F10 | The token's `expires_in` is dropped, and nothing detects a revoked token | `connect.py:141-158` | 🟡 |
| F11 | No chat panel inside `/whatsapp`. The assistant is reachable only at `/chat?agent=whatsapp-assistant`, and no frontend file names it | `app/whatsapp/`, `app/chat/page.tsx:734` (the generic `agent` parameter) | 🟡 |
| F12 | All 27 `test_whatsapp_*.py` files are hermetic. No test runs `wa_*` SQL against a real database, so F1 shipped green (R8) | `tests/unit/` | 🟠 |
| F13 | A plain FINISH connect never calls `/register`, so a new Cloud number from it cannot send. Open, and no slice owns it yet (found 2026-10-07 in WA-C2) | `transport/connect.py` `embedded_signup` | 🟡 |

### 12.4 Slices

Each slice is one PR. Each one ships dark where it changes behaviour.

| Id | What | Gate | Done when |
|---|---|---|---|
| **WA-C1** | **Bind the tenant on the webhook POST path.** Migration (next free number at build time, R1): a partial unique index on `wa_accounts(phone_number_id) WHERE provider = 'cloud_api'`, with a DO-block pre-check that raises with the duplicate count. One SECURITY DEFINER function in the shape of `222_chat_session_exists.sql` returns `(account_id, organization_id)` for a `cloud_api` `phone_number_id`. Only `acb_app` may execute it. It returns an org id, which goes past the one-bit rule of 222, and the reason is that the gateway can already bind any tenant. The POST reads through it, binds the org, runs `persist_sync_result` in `_tenant_session()`, fires the hooks, and releases the tenant in `finally` (the pattern of `routes/email/transport/sync.py:328-352`). The two hooks on that path (`replyzero.py:142`, `intent.py:120`) take `_tenant_session()`. F8: with `WHATSAPP_APP_SECRET` unset and `ACB_ENV` not `dev`, the POST answers 403, and `verify_signature` stays pure. A second connect of a connected number answers 409, not 500. `H2_WHATSAPP_EXEMPT_SITES` in `test_db_engine_seam.py` shrinks to the sites that remain | AGENT-SAFE | An R8 test on the `promoted` fixture, as a NOBYPASSRLS non-owner role. A signed webhook for a connected number writes its message, chat status and intent rows under that org, and a member of another org sees none. An unknown number answers 200 and writes nothing. With no app secret outside dev, the POST answers 403. It is red before the fix. **BUILT 2026-10-07** (migration 230). Each number in a batch binds its own tenant. Meta confirms a number at the server's Graph version before a manual connect inserts it. R8 `test_whatsapp_webhook_under_rls.py` is 14 passed, red first. The review rounds found a batch of two orgs (P0) and an unproven connect (P1), and both are fixed |
| **WA-C1b** | **Bind the tenant on the other service paths.** ✅ The enrichment scheduler loops per org since task 566 S3 (2026-12-25). It takes the org list of `org_events._organization_ids`, binds each org, and each group and each voice note has its own session. Fence: `test_wa_enrichment_bound_r8.py`. The GET verify fallback (`webhook.py:64`) is removed, because a Tech Provider app has one verify token, `WHATSAPP_VERIFY_TOKEN`. **Task 6760 did the broadcast handler:** it runs in the bound company of the approver, because `_tenant_session` raises with none, and row security hides the number of another company. Fence: `test_wa_broadcast_r8.py` | AGENT-SAFE | With live accounts in two orgs, one enrichment cycle reads and writes each account's rows under its own org (R8). The GET answers 403 for any token but the env token. A broadcast writes under its account's org (R8) |
| **WA-C2** | **Coexistence in Embedded Signup.** `featureType: "whatsapp_business_app_onboarding"`. A listener that reads `event` (FINISH, FINISH_WHATSAPP_BUSINESS_APP_ONBOARDING, CANCEL, ERROR). No phone `/register` for a coexistence number. The WABA subscribe is a hard step. `sync_status` moves to `live`, and an error shows as an error. **P1:** the coexistence event returns no `phone_number_id`, so the backend reads the WABA numbers (`list_waba_phone_numbers`) and selects one. Coexistence picks the number with `is_on_biz_app`. `verify_cloud_number` then confirms it. **P2:** no migration. `onboarding` (`cloud` or `coexistence`) goes in the encrypted credentials, and `provider` stays `cloud_api`. **P3:** the order is exchange, find and confirm, subscribe, then save. A failed subscribe answers 400 and saves no row | AGENT-SAFE | A hermetic test per event type. A subscribe failure shows an error and saves no live account. The connect screen names the limits of §12.2. **BUILT 2026-10-07** |
| **WA-C3** | **History and contacts.** Call `smb_app_data` for `smb_app_state_sync` and `history` right after connect, and record the phase. Parse the `history`, `smb_app_state_sync` and `smb_message_echoes` fields. An echo is `direction="out"`, and its chat is the `to` number. Save statuses. The picks P1 to P12 bind the build, and §12.4.1 holds them with the out-of-scope list | AGENT-SAFE. The production flip of `WHATSAPP_HISTORY_SYNC` waits on WA-C0 only (Q1 answered 2026-10-07: triage normally) | Meta's sample payload for each field persists the right rows (R8). A history batch is idempotent on `wa_message_id`. An echo threads into the right chat. The nine acceptance tests of §12.4.1 pass. **BUILT 2026-10-07** (migration 232). The R8 suite `test_whatsapp_history_under_rls.py` is 14 passed, and eight mutations of the persist rules each turn it red |
| **WA-C4a** | Rung 1. Error 190 marks the number, stops its calls and lets its owner connect it again in place. Dark behind `WHATSAPP_REAUTH_ORGS`. No migration. Demo: a fake Meta refuses the token, the number stops, and a new token brings it back (§12.4.2) | AGENT-SAFE on fakes | A1 to A13 of §12.4.2. Task 664. **BUILT DARK 2026-12-24**, no migration |
| **WA-C4b** | **BUILT DARK 2026-12-24.** Rung 1. The bell row, the state on two screens and the company dialog. Demo: the bell and the Numbers page ask to connect again (§12.4.2) | AGENT-SAFE. The flip is OWNER-GATE (`enforcement-flip`, task 6694) | B1 to B6 of §12.4.2. Task 6693 |
| **WA-C4c** | No rung yet. One setting for the Graph version. The version number is open, because "the current version" names none | Not dispatchable | An owner or a reader of Meta's page names the version |
| `expires_in` | Moved to WB-3 as `token_expires_at` (`whatsapp_bots.md` §6.2, task 2654) | WB-3 | T9 of `whatsapp_bots.md` |
| **WA-C5** | **Chat over the messages** inside `/whatsapp`, through the one shared chat rail that Projects uses. No second chat seam | AGENT-SAFE | A member asks "who is waiting on me" in the rail, and the WhatsApp assistant answers from their own chats only |
| **WA-C0** | **Meta Tech Provider setup** (§12.5) | **OWNER-GATE** | The app ID, the app secret, the Embedded Signup configuration ID and the verify token are on the box. The owner's own number connects through the popup |
| **WA-C6** | Promote WhatsApp from `preview` to `live` (`launch_surface.md` §2 and `nav.ts`) | **OWNER-GATE** (H-21) | **DONE 2026-10-08, by owner decision.** The owner promoted it before the one-week soak. The pane is "My WhatsApp", and Email is "My Email", so a later shared team inbox gets its own name. **Reversed on 2026-11-30 (D241.18, QW-4, task 4535):** the pane is `preview` again (`launch_surface.md` §2) |

**One official way in (owner decision, 2026-10-08).** The connect screen no longer offers the personal-number QR route. It breaks WhatsApp's terms and can get a number banned. A member on plain WhatsApp moves the number to the free WhatsApp Business app first, which keeps the chats, and then connects it here. FO-70d (task 6492, 2026-12-23) deleted the bridge code, its routes and its systemd unit. `front_office_apps.md` §2.7 TR9 owns that rule, and it says what an old personal number does now.

**The bridge routes are gone.** FO-70d deleted them on 2026-12-23, so no slice of §12 works on them. F2 above names a path of the deleted file, and it is history.

**Order.** WA-C1 comes first, because nothing else can work on production
without it. WA-C1b comes before `WHATSAPP_ENRICHMENT` is turned on. Then WA-C2 and WA-C3, which the Meta App Review needs for its
videos. Then WA-C4a, WA-C4b and WA-C5. WA-C0 runs beside them.

### 12.4.1 WA-C3 picks (spec-auditor, 2026-10-07)

The spec-auditor cleared WA-C3 as GO-NARROWED on 2026-10-07. These picks bind
the build. Do not choose them again.

- **P1 Flag.** The gateway reads `WHATSAPP_HISTORY_SYNC` from the environment,
  and it is OFF by default. It gates only the outbound `smb_app_data` calls. The
  parser and the persist step go live, and they stay idle until Meta sends
  the fields.
- **P2 Migration** (the next free number at build time, R1). It adds only
  nullable columns with `ADD COLUMN IF NOT EXISTS`, so a replay is safe (R6). It
  adds no backfill and no constraint.
  - `wa_accounts` gets `history_sync_state`, `history_sync_error` and
    `history_import_progress`.
  - `wa_messages` gets `delivery_status` and `from_history` (default false).
  - `wa_contacts` gets `in_address_book`.
  - `history_sync_state` NULL means "not coexistence, or an older row". Its
    other values are `pending`, `requested`, `failed`, `declined` and
    `complete`.
- **P3 The sync call.** After the save of `embedded_signup`, a coexistence
  connect calls `POST /<VER>/<PHONE_NUMBER_ID>/smb_app_data` two times. The
  first call sends `smb_app_state_sync`, and the second call sends `history`.
  Each call uses the server's Graph version and the token in the Authorization
  header.
  - Two `request_id` answers set the state to `requested`. A failure sets
    `failed`, and `history_sync_error` gets the `friendly_meta_error` text. The
    log carries `meta_error_fields` only, which is the WA-C2 rule.
  - The connect never fails on this step. `persist_account` saves `pending` for
    a coexistence row. The response gains `history_sync`, which is
    `requested`, `failed`, `pending` or null.
- **P4 Retry.** `POST /whatsapp/accounts/{account_id}/history-sync` checks the
  owner with `assert_account_owned` and runs P3 again.
  - It answers 409 when the state is not `pending` or `failed`.
  - It answers 409 after `created_at` plus 24 hours. The text tells the member
    to disconnect and connect again.
  - It answers 400 when the flag is off.
- **P5 Parser.** `parse_webhook` dispatches on `change.field`. A missing field
  is `messages`. The parser ignores an unknown field with no error.
  - `history`: each message gets `from_history`, and its chat is `thread.id`. A
    message is `out` when the digits of `from` equal the business number, or
    when it has `to`. All other messages are `in`.
  - `smb_message_echoes`: the message is `out`, and its chat is `to`. Its
    sender is the business number, with no name.
  - `smb_app_state_sync`: one contact add or remove for each item.
  - The `metadata` of each history item gives the phase and the progress.
  - Error code 2593109 is a decline. The parser reads it from `value.errors[]`
    and from `value.history[].errors[]`, because Meta does not say where it
    goes.
  - The parser reduces every phone number to digits, to match `wa_id`.
- **P6 Statuses.** `history_context.status` and the live `statuses[]` set
  `delivery_status`. SENT is `sent`, DELIVERED is `delivered`, READ is `read`,
  PLAYED is `played`, PENDING is `pending` and ERROR is `failed`.
  - A live status updates only a row that has its `wa_message_id`. It never
    creates a row.
  - A status only moves forward, in the order pending, sent, delivered, read,
    played. `failed` applies unless the row is `read` or `played`.
- **P7 Window.** A message from the history import never sets
  `wa_chats.service_window_expires_at`, at any age. An echo is `out`, so it
  sets no window either. `last_message_at` keeps its GREATEST rule.
- **P8 Hooks.** A history row lands with `rules_processed_at` and
  `commitment_checked_at` set to the time of the insert. History media lands
  with `transcription_status='skipped'`, never `pending`.
  - `persist_sync_result` counts history in its own `history_messages` key. So
    a batch of history alone does not fire `on_new_messages`.
  - An echo counts as a live message, so a promise in an echo still becomes a
    commitment.
- **P9 Send regime.** An echo or an outbound history row stores `send_regime`
  NULL, not `session`.
- **P10 Contacts.** An add upserts `display_name` (`full_name`, else
  `first_name`) and sets `in_address_book` true.
  - A remove sets `in_address_book` false. It keeps the name, the category and
    `entity_ref`, and it never deletes the row.
  - A later live `contacts[]` profile name does not replace the name of a row
    with `in_address_book` true.
- **P11 Progress.** Each progress write runs inside `persist_sync_result`, in
  the same bound session.
  - `history_import_phase` is the highest Meta phase seen, plus 1 (1 to 3). The
    value 0 means that no phase came.
  - A higher phase replaces the progress. The same phase keeps the GREATEST
    progress. The parser ignores a lower phase.
  - Progress 100 sets the state to `complete`. Code 2593109 sets `declined`,
    with a fixed sentence in `history_sync_error`.
  - `WhatsAppAccountModel` and the frontend `WaAccount` gain
    `history_sync_state`, `history_sync_error`, `history_import_progress` and
    `history_sync_deadline`. The deadline is `created_at` plus 24 hours when
    the state is not NULL.
- **P12 UI.** The connect `StepDone` takes `history_sync` and states the true
  copy for each value.
  - `/whatsapp/numbers` shows one history line on each coexistence account:
    progress, complete, declined or failed.
  - It shows a "Start history import" button while the state is `pending` or
    `failed` and the deadline has not passed.
  - It uses the `Button` primitive and tokens only, and it adds no colour.

**Out of scope for WA-C3.**

- A Reply Zero policy of its own for history chats. The owner answered Q1:
  triage normally, so `classify_chat_status` does not change.
- Transcription and embeddings of history.
- Groups.
- The bridge routes.
- F13, the `/register` call after a plain FINISH.
- The `importing` status of the manual path (F6).

**Acceptance.** Each item is a test, and it is red before the fix where that
is practical.

1. Hermetic, with the flag on: the two calls run in order. Contacts go first,
   then history. A failed call keeps the account saved with `failed`. The
   retry route answers 409 after the deadline and 409 in a wrong state. It
   answers 400 with the flag off. With the flag off, no `smb_app_data` call
   runs.
2. R8, Meta's history sample. It writes `in` and `out` rows in a chat keyed on
   `thread.id`. Each row has `delivery_status`, `from_history` and both
   watermarks set. It sets no service window and writes no `wa_commitments`
   row. It writes the progress onto the account.
3. The same history batch, sent two times, adds no row.
4. R8: an echo to a number lands `out` in the `wa_chats` row of a live
   message from that number. Then `wa_chat_status` reads AWAITING.
5. R8: a contact add and then a remove leave one `wa_contacts` row, with
   `in_address_book` false and the name still set.
6. A live `read` and then a live `delivered` leave `read`. An unknown
   `wa_message_id` creates no row.
7. A 2593109 payload sets the state to `declined`.
8. R8: a member of another org sees none of these rows. Each R8 test runs on
   `promoted`, as the NOBYPASSRLS role that is not the owner.
9. Frontend: vitest for each new pure helper, plus `tsc` and the conformance
   suite.

**Owner question Q1, ANSWERED 2026-10-07.** The question was whether a chat
whose newest message came from the history import reads FYI until a live
message arrives. The owner chose "triage normally". An imported chat goes
through Reply Zero like a live one. So `classify_chat_status` does not change,
and that is the design, not a gap. The production flip of
`WHATSAPP_HISTORY_SYNC` now waits on WA-C0 only.

**Build notes (2026-10-07).** WA-C3 took migration 232.

- Migration 232 writes the comment of `history_import_phase`, with
  `COMMENT ON COLUMN`.
- It does not edit `102_whatsapp.sql`. The deploy runs a changed migration
  file again, and it takes a backup before it does.
- The media insert is now idempotent. Before WA-C3 a redelivered batch added a
  second `wa_media` row, because each row got a new id.
- A live inbound chat id is now digits only, so it matches the chat of an
  echo. Meta writes `from` as digits, so no stored chat changes.
- The fences: `test_whatsapp_history_under_rls.py` (R8), and the WA-C3 tests
  in `test_whatsapp_webhook_parser.py`, `test_whatsapp_persist.py`,
  `test_whatsapp_connect.py` and `historySync.test.ts`.
- Fix round (2026-10-07). The account model carries
  `history_sync_available`, the value of `WHATSAPP_HISTORY_SYNC`. While it is
  false, Numbers shows "History import is not on yet." and no button. The
  connect answers `pending` only in that state, so its last step gives no
  retry advice either.
- Fix round. A batch with history and no live message runs no post-sync hook
  while the import is open. The batch that completes the import, and any
  history batch after it, runs `classify_chats` once. This is the backfill
  rule of `bridge.py`, and it keeps a large import inside Meta's timeout.
- Fix round. A history copy of a live message keeps the live sender. The
  parser reads a `state_sync[]` item with a `contact` and no `type`, and the
  decline code as an int or a string.
- Still open: the embedding pass reads history rows when `WHATSAPP_ENRICHMENT`
  is on. Transcription skips them.

### 12.4.2 WA-C4a and WA-C4b: a number whose token Meta refuses

Verified against code, 2026-12-24. The spec audit of task 664 returned GO-NARROWED: two slices, dark, with no migration. The owner decided it on 2026-12-23 (task 664, answer `5e26970f`): "Yes, build it switched off", for company numbers and for the numbers of members.

**What it is.** Meta can refuse the stored token of a number at any time. Today each call then fails in its own way, and a member has no way back without a loss of each chat. WA-C4a marks the number, stops its calls and lets its owner connect it again in place. WA-C4b tells the owner.

**The signal.** "Token refused" means one thing: a 4xx answer of Graph with `error.code` 190, for any subcode or none.

- `whatsapp_ingestion.providers.failure.token_refusal` is the ONE classifier. No other module compares the code.
- HTTP 401 alone is no proof. `type` `OAuthException` alone is no proof, because Meta puts it on many other errors.
- [GAP] No one read the meaning of the subcodes (458, 460, 463 and 467) in Meta's documentation. The code logs the number and decides nothing on it.

**The state.** `wa_accounts.sync_status` takes the value `reauth_needed`, and `sync_error` takes the fixed code `token_refused`. The column has no CHECK, so no migration is needed. `account_state` keeps the account events of Meta, and this item never writes it.

**The mark.** `gateway.routes.whatsapp.reauth.note_refusal` is the one writer.

- It writes in its own `tenant_session` of the org of the row, after the session of the caller closes. So a rollback of the request keeps the mark.
- The UPDATE matches the row id, `provider` `cloud_api` and the exact ciphertext that the call used. Each save gives a new ciphertext. So a late failure of an old token matches no row.
- Only a driver from `core._provider_for_account` carries the row and its ciphertext (`account_ref`). A token that is not stored can never mark a number.
- `updated_at` moves on the first mark only.
- It returns `not_refused`, `marked`, `stale` or `mark_failed`, and it raises only a cancel. `mark_failed` means that the database refused the write. The caller acts as for `marked`, and the next call tries again.

**The stop.** With the flag on, `core._provider_for_account` answers 409 for a marked number, before it decrypts. `org_send` refuses with `number_reauth`. The media sweep leaves out the rows of a marked number, and a 190 adds no try. A voice note stays `pending`. A broadcast that sent nothing answers `ok: False` with the fixed words, so its approval row ends `failed`.

**The way back.** Neither path needs the flag, so a flip back leaves no number stuck.

- **Member.** Both member connect routes find the member's own marked row first, after Meta confirms the new token. They save the token in that row and set `live`. The chats and the history state stay. The history sync never starts, and the embedded answer says `reconnected: true`. A `history_sync_error` with the fixed words goes to NULL, and another text stays. A number that is not marked still answers 409.
- **Company.** `POST /whatsapp/org/numbers/{account_id}/reconnect` takes only `{access_token}`. It reads both ids from the row. Then it uses the steps, the lock, the right and the flag `WHATSAPP_BOTS_ORGS` of the first connect (`whatsapp_bots.md` §14.3 WB-1b). The state goes to `importing`, and `account_state` keeps a ban.

**The flag.** `WHATSAPP_REAUTH_ORGS` holds org ids, or `*` for each org. It is empty by default. `reauth.reauth_enabled` is its one reader. Only the gateway reads it, so the env file of the edge does not need it. It gates the mark, the refusal before a call, the media hold, the bell and the fixed words for a new token in the older connect routes. It does not gate the display of a marked row or the clear on a connect.

⚠️ If the flag goes off while a company number is marked, the sweep spends its three tries and the open media ends `failed`. Connect the number again first.

**The security rules.** No 422 of a `/whatsapp` route sends a refused value back (`gateway/no_echo.py`). No log line, response, `sync_error` or audit row holds a token, a ciphertext or the text of Meta. A log line holds the account id, the numeric code, the numeric subcode and the outcome.

**Acceptance of WA-C4a.**

- A1. A 4xx with code 190 on a stored token sets `sync_status='reauth_needed'` and `sync_error='token_refused'` on that row only. Any subcode, or none, gives the same result.
- A2. Codes 10, 200, 4, 80007, 100 and 131047, a 401 with no JSON body, 429, 5xx and a timeout mark nothing.
- A3. After the mark, a member send, a company send, a transcription, a broadcast and a history retry make zero Graph calls.
- A4. A member send that meets a 190 answers 409 with the fixed words, never 500. The mark survives the rollback of the request.
- A5. A company send answers `number_reauth`, and it calls no driver after the mark. A hand-over row ends `failed` with that code. Nothing sends again.
- A6. A 190 in the media sweep adds no try and ends no row. The rest of that number waits. After a new token, the next pass fetches the same row.
- A7. A 190 leaves a voice note `pending`, not `failed`.
- A8. A call that started with the old token and fails after a new token was saved marks nothing.
- A9. A member connects a marked number again. The row id, the chats and the messages stay, and the state is `live`. A number that is not marked still answers 409.
- A10. An admin connects a marked company number again. The state is `importing`, and `account_state` keeps a ban. A caller without `integrations:manage` gets 403. A row of another org gets 404.
- A11. A check of a new token in any connect path never marks a row.
- A12. With the flag empty, each path answers as before and no row is marked.
- A13. No log line, response, `sync_error` or audit row holds a token, Meta's text or the ciphertext.

**Acceptance of WA-C4b.**

- B1. A marked number gives one bell row with the id `whatsapp:reauth:<account id>`. A second read gives the same id. A new token removes the row.
- B2. The owner of a member number sees its row. An admin does not. A person who holds both `integrations:manage` and `feature:whatsapp` sees a company row, and other members do not.
- B3. The kind is `connection_attention`, its Reach class is `none`, and nothing is pushed or mailed.
- B4. With the flag off, the source reads `absent` and runs no SQL.
- B5. The Numbers page and the Connections view show the words below. No raw state word shows in the UI or in the answer of the assistant.
- B6. The dialog clears the token field after a save and when it closes. The token is in no URL and in no browser storage.

**The words.** The product shows this text and no other.

| Place | Text |
|---|---|
| Send refused, member | "WhatsApp no longer accepts the sign-in for this number, so nothing was sent. Connect it again in WhatsApp, Numbers. Your chats stay." |
| Send during a change of token | "This number was just connected again. Send your message again." |
| Other call, member | "WhatsApp no longer accepts the sign-in for this number. Connect it again in WhatsApp, Numbers." |
| A new token that Meta refuses | "Meta did not accept this token. Make a new one and try again." |
| Numbers page, badge | "Needs reconnect" |
| Numbers page, line | "WhatsApp no longer accepts the sign-in for this number. New messages may not arrive and you can't send. Connect it again to continue. Your chats stay." |
| Button | "Connect again" |
| Connect page, last step of a number that came back | "This number is connected again. Your chats stay." |
| Bell, title | "Reconnect your WhatsApp number" (member) or "Reconnect the company WhatsApp number" (company) |
| Bell, detail | "{name or number}: WhatsApp no longer accepts the sign-in." |
| Bell, link | `/whatsapp/numbers` (member) or `/integrations?view=connections` (company) |
| Company dialog | Title "Connect {name} again". Text "Paste a new access token from Meta for this number. Chats and settings stay." Field "Access token". Buttons "Cancel" and "Connect again" |
| Connections panel, the owner of a member number | "You manage this connection. Connect it again in WhatsApp, Numbers. Your chats stay." |
| Connections panel, another viewer of a member number | "{owner} connects it again in WhatsApp, Numbers." |
| Connections panel, a company number with no button for the viewer | "An admin with the WhatsApp app can connect this number again." |
| Dialog, success | "{name} is connected again." |
| Assistant tool | "not connected: WhatsApp needs a new sign-in" |

**Files of WA-C4a.** `whatsapp_ingestion/providers/base.py`, `cloud_api.py` and `failure.py`. Under `gateway/routes/whatsapp/`: `reauth.py` (new), `core.py`, `org_send.py`, `org_media.py`, `org_numbers.py`, `transport/accounts.py`, `transport/connect.py`, `transport/send.py`, `automation/transcription.py` and `automation/outbound.py`. Also `routes/whatsapp_channel/readback.py` and the flag in `acb_common/flag_registry.py`.

**Files of WA-C4b.** `routes/shell/needs.py`, `routes/integrations_connections.py`, the Numbers page, the Connections panel with a new dialog, `acb_skills/chat_parity.py` and the WhatsApp assistant. WA-C4b also owns the read of the bell.

**What WA-C4b built.**

- **The bell.** `reauth.marked_numbers` is the one read, under `tenant_session`. The needs source `whatsapp_numbers` turns it into rows. It needs `feature:whatsapp`, as each connect route does. `countsByApp` in the client leaves its rows out of the count of Integrations.
- **One rule of a marked number.** `reauth.needs_reconnect` reads the row and not the flag. A retired number wins over the mark. The Numbers page, the Connections view and the assistant all use it.
- **The company button.** It shows only to a person who holds both `integrations:manage` and `feature:whatsapp`, because the route asks for both. A member row in the Connections view has no such button. Its owner uses the Numbers page. A row with no button for the viewer says the way back in one line (`numberAgainNote`).
- **The bell after a save.** The dialog, the connect page and the Numbers page drop the bell key, so the row goes at once.
- **The last step of a connect.** Both member connect routes answer `reconnected`. For true, the page never says that older chats are not imported.
- **The other state words.** The Numbers page shows words for each stored state. A state with no words shows "State not known".

**Not in scope.** The inbox banner, the shared bot number, the unbound loops (WA-C1b), the Graph version (WA-C4c), `expires_in` (WB-3), and any mail, push or real send.

**Commands.** A SKIP is not a pass.

```bash
bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"
uv run pytest -q -rs tests/unit/test_wa_reauth.py tests/unit/test_wa_reauth_r8.py tests/unit/test_wa_reauth_bell.py
uv run pytest -q -rs tests/unit/test_wa_send_function.py tests/unit/test_wa_send_function_r8.py tests/unit/test_wa_media_fetch.py tests/unit/test_wa_media_fetch_r8.py tests/unit/test_wa_account_events_r8.py tests/unit/test_wa_handover_r8.py
uv run pytest -q tests/unit/test_whatsapp_connect.py tests/unit/test_whatsapp_transcription.py tests/unit/test_whatsapp_outbound.py tests/unit/test_whatsapp_routes.py tests/unit/test_flag_reload.py tests/unit/test_flag_flip.py
uv run pytest -q -rs tests/unit/test_shell_needs.py tests/unit/test_shell_feed.py tests/unit/test_shell_feed_r8.py tests/unit/test_my_day_cache_r8.py tests/unit/test_integrations_connections.py
cd workbench/control_plane && npx tsc --noEmit && npx vitest run src/app/whatsapp src/app/integrations src/lib/shell
```

**Fences (R7).**

- `tests/unit/test_wa_reauth.py` holds the table of the classifier, the words, the log scan and the structural rules.
  - Each module that builds a stored driver is on a fixed list and calls `reauth.note_refusal`.
  - Only `reauth.py` writes the state, and only the two connect statements clear it.
  - Only `failure.py` compares the code 190.
  - Two encrypts of one text by the real key store give two ciphertexts. The race guard depends on it.
- `tests/unit/test_wa_reauth_r8.py` runs as a role that is not a superuser. It holds the mark, the two orgs, the race, both connects, the sweep, the company send and the flag off. It also holds the bell of WA-C4b: the owner, another member, an admin, the other org and the flag off.
- `tests/unit/test_wa_reauth_bell.py` holds the WA-C4b rules on the server: the one bell seam, the words of the bell, the class `none`, and the plain words of the assistant.
- `src/app/whatsapp/lib/numberState.test.ts` holds the words of the Numbers page and of the last step of the connect.
- `src/app/integrations/components/whatsappReconnect.test.tsx` holds the company button and the token field.
- `src/lib/shell/needs.test.ts` holds the count of the Integrations app.

### 12.5 The Meta side (WA-C0, OWNER-GATE)

One Meta app serves this inbox and the WS-47 bot number. HANDOFF **H-251**
carries the shared steps. This slice adds these steps to them:

1. Add **Facebook Login for Business** to the app, and create an **Embedded
   Signup configuration** for WhatsApp. Its configuration ID is
   `WHATSAPP_ES_CONFIG_ID`.
2. In the WhatsApp webhook settings of the app, subscribe the fields
   `messages`, `history`, `smb_app_state_sync` and `smb_message_echoes`.
3. Become a **Tech Provider**. That is business verification, then App Review
   with Advanced Access to `whatsapp_business_messaging` and
   `whatsapp_business_management`. Meta asks for two videos: a message sent
   from Metorite and received in WhatsApp, and a template created in Metorite.
4. Before the review, the app works in development mode for people with a role
   on the app. So the owner connects their own number first, and records the
   videos from that.
5. Put `WHATSAPP_APP_ID`, `WHATSAPP_APP_SECRET`, `WHATSAPP_ES_CONFIG_ID`,
   `WHATSAPP_VERIFY_TOKEN` and `WHATSAPP_PUBLIC_URL=https://api.metorite.com`
   in the box `.env`. Never paste a value in chat.

### 12.6 Verification commands

```bash
bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"   # R8. Without it the DB tests SKIP
uv run pytest tests/unit/test_whatsapp_webhook_parser.py tests/unit/test_whatsapp_persist.py tests/unit/test_whatsapp_connect.py -q
uv run pytest tests/unit/test_whatsapp_routes.py tests/unit/test_whatsapp_replyzero.py tests/unit/test_whatsapp_intent.py -q
uv run pytest tests/unit/test_tenant_coverage.py tests/unit/test_tenancy_insert_fence.py tests/unit/test_db_engine_seam.py -q
uv run pytest tests/unit/test_whatsapp_webhook_under_rls.py tests/unit/test_whatsapp_history_under_rls.py -q -rs   # a SKIP is not a pass
uv run ruff check apps/services/gateway/gateway/routes/whatsapp apps/services/whatsapp_ingestion
cd workbench/control_plane && npx tsc --noEmit && npx vitest run src/app/whatsapp
```

### 12.7 Sources

[Meta: onboarding WhatsApp Business app users](https://developers.facebook.com/documentation/business-messaging/whatsapp/embedded-signup/onboarding-business-app-users) ·
[Meta: become a Tech Provider](https://developers.facebook.com/documentation/business-messaging/whatsapp/solution-providers/get-started-for-tech-providers) ·
[Meta: Embedded Signup](https://developers.facebook.com/documentation/business-messaging/whatsapp/embedded-signup/overview/)
