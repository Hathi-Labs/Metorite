# Mail intelligence: find anything in a large mailbox, and know each customer from mail

> **Product:** Metorite · **Workstream:** WS-MIQ · **Updated:** 2026-12-25 · **Owner:** vjvarada

> **Status: ACTIVE, 2026-12-08.** Each slice builds dark. The owner asked for this spec and its tasks in chat: "yes write the spec and tasks for steps 2-4". The steps come from the agent's answer to an owner question. The owner asked for the best way to query a large inbox for insights, and whether we have it.

> **Owner questions.** §10 holds five. The flips of MIQ-2, MIQ-8 and MIQ-10 wait on the first four. Q-MIQ-5 has a default, so it stops no build. The flip of MIQ-2 waits for its answer too.

> **Built:** MIQ-0 (task 5651, PR 4068) wrote this spec. MIQ-0b (task 5729) moved its ladder to the owner's order of 2026-12-08. MIQ-5a (task 5690) is built dark on 2026-12-21, behind `EMAIL_SEARCH_MEANING_ORGS`. Its flip waits for the MIQ-1 gain (R-MIQ-1). MIQ-2 (task 5656) is built dark on 2026-12-22, behind `EMAIL_ATTACHMENT_TEXT_ORGS` (migration 796). Its flip waits for Q-MIQ-1, the MIQ-1 gain, Q-MIQ-5 and the RELEASE of tasks 6500 and 6595. MIQ-3 (task 5657) is built dark on 2026-12-22, behind the same flag. Its run on production waits for that flip.

> **Built dark, MIQ-9a** (task 5663, 2026-12-22): the customer of each thread, behind `EMAIL_THREAD_COUNTERPARTS_ORGS` (migration 797). The flip waits for the linked share of production on the task. **Built dark, MIQ-9b** (task 6456, 2026-12-22): the facts of a customer in `GET /email/insights` and `query_insights`, behind the same flag, with no migration. **Built dark, MIQ-9c** (task 6479, 2026-12-23): `since` and `until` on the same route and tool, a filter by the date of the mail (§6.2). It has no flag of its own and no migration. A real model that picks the dates is not proven yet, and the walk of demo task 5652 proves it. **Merged, MIQ-9e** (task 6500, PR 4866, 2026-12-23): two equal orders with no number, more than 21 days apart, are two facts, and a fact with a number and an equal one with none count once in one mail and in one thread (§6.2, D-EM-77). It has no flag of its own and no migration, so it is live where `EMAIL_INSIGHTS` is on.

> **Built dark, MIQ-9f** (task 6481, 2026-12-23): the facts job reads the stored text of a file first (§5.1), behind `EMAIL_ATTACHMENT_TEXT_ORGS`, with no migration. Its flip is the one of MIQ-2. It waits for Q-MIQ-1, the MIQ-1 gain, Q-MIQ-5 and the RELEASE of tasks 6500 and 6595.

> **Merged, MIQ-9d** (task 6517, PR 4925, 2026-12-23): the answer of a period gives the number of mails that Insights has not read yet (§6.2). It has no flag of its own and no migration, so it is live where `EMAIL_INSIGHTS` is on.

> **Merged, MIQ-9h** (task 6692, PR 4936, 2026-12-23): the facts job waits for the text of a mail, and it marks no mail that it did not read (§5.1a). After 14 days a file alone is enough. It has no flag of its own and no migration, so it is live where `EMAIL_INSIGHTS` is on. The reset of mail that is marked already is an owner step. Files that come late are MIQ-9i (task 6695).

> **Merged, MIQ-9j** (task 6631, PR 4943, 2026-12-24): an order that comes again in a new thread, with its number and its amount in the text, counts once (§6.2, D-EM-77). It has no flag of its own and no migration, so it is live where `EMAIL_INSIGHTS` is on.

> **Merged, MIQ-9l** (task 6717, PR 4985, 2026-12-24): all the facts of one mail and its mark come in one transaction, with a savepoint for each source (§5.1). A fault or a restart in the middle loses no order. It has no flag of its own and no migration, so it is live where `EMAIL_INSIGHTS` is on.

> **Merged, MIQ-9i** (task 6695, PR 4991, 2026-12-24): the text fill stores the row of each file, and the facts job reads a file that came after it read the mail, alone (§5.1a). It has no flag of its own and no migration, so it is live where `EMAIL_INSIGHTS` is on. A text that the drafter fetched with no file rows is task 6724.

> **Merged, MIQ-9m** (task 6731, PR 5027, 2026-12-24): when the sync puts another mail on the row during a model call, the facts job writes nothing on it, and the next batch reads the new mail (§5.1). It has no flag of its own and no migration, so it is live where `EMAIL_INSIGHTS` is on.

> **Merged, MIQ-9k** (task 6595, PR 5033, 2026-12-25): a scan that reads another amount or another number than the text of its mail stays outside the total, and the answer names it (§5.1, D-EM-78). It is dark behind `EMAIL_ATTACHMENT_TEXT_ORGS`, with no migration. One part is live where `EMAIL_INSIGHTS` is on: a total says how many of its facts need a check.

> **Merged, MIQ-9o** (task 6790, PR 5039, 2026-12-25): two forms of one number, such as "PO 77" and "PO-77", are one order (§6.2, D-EM-79). It has no flag of its own and no migration, so it is live where `EMAIL_INSIGHTS` is on. A second part is dark behind `EMAIL_ATTACHMENT_TEXT_ORGS`: a scan with the number of a good scan and another amount is in doubt (§5.1). The doubles that are stored today stay.

> **Merged, MIQ-9p** (tasks 6793 and 6571, PR 5064, 2026-12-26): the sender of a forward is not the vendor (§6.2, D-EM-80). Two vendors that one colleague forwards are two orders. An invoice that the vendor sends and a colleague forwards is one. It has no flag of its own and no migration, so it is live where `EMAIL_INSIGHTS` is on. The orders that are lost today stay lost, and the doubles that are stored today stay.

> **Merged, MIQ-9q** (task 6740, PR 5179, 2026-12-27): the answer names the mails that have more than 3 files (§6.2). An order in another file can be missing from the total. It has no flag of its own and no migration, so it is live where `EMAIL_INSIGHTS` is on. The job still reads at most 3 files at one time. The read of every file waits for an owner decision (task 6899), because it costs credits.

> **Merged, MIQ-9s** (task 6572, PR 5208, 2026-12-27): the answer of a period names each mailbox whose import starts later (§6.2, D-EM-82). It has no flag of its own and no migration, so it is live where `EMAIL_INSIGHTS` is on.

> **Verified against code on 2026-12-08** at `origin/main` `2b8084f173`, for each path of §12. Re-verify each anchor at dispatch, because the code is the fact.

> **Merged, MIQ-9r** (task 6910, PR 5188, 2026-12-27): a file that the reader could not finish makes the mail wait. After 24 hours it costs only its own facts (§5.1a, D-EM-81). It has no flag of its own and no migration, so it is live where `EMAIL_INSIGHTS` is on. The mails that the job read before this slice stay as they are.

> **Built, MIQ-9t** (task 6916, 2026-12-27, in review): a new mail whose wait of 24 hours is over gets 2 of the 10 places of a batch (§5.1a). So a large backlog does not hold it back for weeks. It has no flag of its own and no migration, so it is live where `EMAIL_INSIGHTS` is on. `WAITED_PLACES = 0` turns it off.

> **Board:** project "My Email". Epic task 5650 holds the ladder table. MIQ-0 is task 5651, and MIQ-0b is task 5729. Demo tasks 5691, 5652 and 5653. Slice tasks 5654 to 5665 and 5690. §9 gives the task of each row.

> **Ladder, owner 2026-12-08:** "yes, reorder the board that way". The facts system and the company memory come before more vector work. §0 and §9 follow that order.

> **Names.** These names did not occur on `main` before this spec (R2): WS-MIQ, the slice prefix MIQ-n and the flags of §8. The same is true of the tables `email_attachment_texts`, `email_part_vectors`, `email_thread_counterparts`, `email_thread_digests` and `email_counterpart_rollups`.

---

## 0. The answer in one screen

A large mailbox holds two years of mail and tens of thousands of files. A member asks for a quote inside a PDF, for the orders of a customer, or for the state of a customer. Today the assistant reads mails one at a time, and it cannot read inside a file that it did not open. So its answers are slow and approximate.

The good practice of 2026 is a stack of layers. Each layer answers one kind of question.

| Layer | It answers | State on 2026-12-08 | Owner | Rung |
|---|---|---|---|---|
| 1. Clean structure | Everything below | Senders, folders and dates are good. IMAP threads are broken. No file text is stored | 5648 (threads), **MIQ-2, MIQ-3** (file text) | 0 (threads), 2 (file text) |
| 2. Hybrid search | "Find the mail or the quote about X" | Keyword search over all mail. One vector for each mail, turned on today. The vectors only re-order keyword hits. No parts and no re-rank | 5643 (vectors on), **MIQ-5a** (find by meaning), **MIQ-4 to MIQ-7** (parts, re-rank, index job) | 1 (MIQ-5a), Later (MIQ-4 to MIQ-7) |
| 3. Facts at arrival | "How many, how much, what is overdue" | The job is in build. Finance first | 5644 (EM-T14b-2), `email_app_master_plan.md` §13 | 1 |
| 4. Entities and rollups | "What is going on with this customer?" | Mail links to people. No link to customers, no thread digest and no rollup | **MIQ-9** (customers), **MIQ-8, MIQ-10, MIQ-11** (memory), KG-20, KG-30 | 2 (MIQ-9), 3 (MIQ-8, MIQ-10, MIQ-11) |
| 5. The agent | Any mix | Live: `query_inbox`, `read_thread`, `search_company`, `query_insights` and sub-agents | No change, only new reads | — |
| 6. The measurement | "Is it right?" | A search eval and a facts eval exist. No mail question set | **MIQ-1**, **MIQ-1b** | 1 (MIQ-1), 2 (MIQ-1b) |

This spec owns the bold rows. The owner set the order of the rungs on 2026-12-08:

- **Rung 0:** conversations are right, so a reply joins its thread (5648).
- **Rung 1:** facts, and search by meaning: the facts job (5644), MIQ-5a and the measurement MIQ-1. Demo MIQ-D1 (5691).
- **Rung 2:** facts linked to customers, and the facts inside PDFs: MIQ-9, MIQ-2, MIQ-3 and MIQ-1b. Demo MIQ-D2 (5652).
- **Rung 3:** the memory of each customer: MIQ-8, MIQ-10 and MIQ-11. Demo MIQ-D3 (5653).
- **Later:** more search tuning, MIQ-4 to MIQ-7. They wait until MIQ-1 shows that search is the weak point.

Rung 0 and the facts job are in flight under other tasks, and this spec builds on them.

The spec adds no second search index, no second re-ranker and no second customer registry. Each store and each index ships dark, and it stays on only when MIQ-1 shows a gain (D247).

---

## 1. The evidence

### 1.1 One live mailbox, 2026-12-08

The first customer with a large mailbox connected an IMAP mailbox on 2026-12-05. The mail history import (HIST-2) took its mail back to December 2024. The counts are metadata only. This spec names no customer and quotes no mail.

| Fact | Value |
|---|---|
| Mails | 56,300 (INBOX 53,862, sent 2,371) |
| Mails with a file | 27,383 (49 %) |
| Files by kind | 25,112 PDF (7.7 GB), 10,192 generic `application/*` (3.5 GB), 5,019 images, 2,347 sheets, 211 Word files |
| File bytes in our store | none. `email_attachments` holds metadata, and the download route fetches the bytes from the provider, with a cache of one hour (EM-T2b) |
| File text in our store | none |
| Vectors | 0 at 11:50 UTC. The backfill of task 5643 started at 11:54 UTC |
| Facts (`email_insights`) | 0. The job is task 5644 |
| Mails for each thread | 1.00 for IMAP, 1.62 for Outlook and 1.30 for Gmail. `providers/imap.py:1749` sets the thread id to the mail's own Message-ID (task 5648) |
| Graph links of this org | 55,681 `email → person` (participant). 0 `email → company` and 0 `email → contact`. The org keeps its customers in Zoho Books, not in the CRM |

### 1.2 What the member asked, 2026-12-05 to 2026-12-07

The member asked 35 questions in 17 chats. The kinds, without their names:

- Find: "the mail about a quality complaint", "orders that a customer sent this month".
- Count: "how many orders since the 1st".
- Money: "unpaid invoices over 90 days".
- Follow-up: "which of my sent mails need a follow-up".
- A part code: "the stock of two part codes".

The answers came from keyword search and from one mail at a time. One answer said "about 16 orders, from a keyword search, and I have not opened each one". No layer of this spec existed to do better.

---

## 2. Scope and non-goals

**In scope.**

1. Rung 1, MIQ-1 and MIQ-5a: a mail question set and its baseline. Also email search that finds a mail by meaning.
2. Rung 2, MIQ-9, MIQ-2, MIQ-3 and MIQ-1b: the customer of each thread, and the text of each file. Then the check with the member.
3. Rung 3, MIQ-8, MIQ-10 and MIQ-11: a digest of each thread and a monthly rollup of each customer. Then the chat read.
4. Later, MIQ-4 to MIQ-7: parts of long mails and files with vectors. One hybrid read returns the file, the page and the quote. Then the re-rank of mail hits, and an index job after an import. Each one starts only when MIQ-1 shows that search is the weak point.

**Non-goals.**

- Mail as a dataset. `datasets.md` §4.4 stays: mail never becomes a dataset.
- A second search index. Mail parts live behind the email source of `gateway/retrieval/` (D105, `building_blocks.md` §10.1 "Finding things").
- A second re-ranker. Mail hits use SEM-V7 (task 4987).
- A second customer registry. The counterpart is a CRM company, the graph node `company:<id>` (D128).
- An org view that pools the mail of several members. A member reads only the mailboxes that the member owns or holds by a shared-mailbox grant.
- Rules, cleanup, follow-ups or sends on history mail. HIST-2b and task 5400 keep those off.
- WhatsApp. It is frozen (D115).
- The facts job. `email_app_master_plan.md` §13 and task 5644 own it. This spec only reads its facts.

---

## 3. The layers and their homes

| Thing | Its one home | This spec adds | Never kept in |
|---|---|---|---|
| The text of a mail file | `email_attachment_texts` (MIQ-2), one row for each file | The table, its writer and its read | Knowledge `kb_chunks`, the Redis file cache |
| The parts of a long mail or file, with vectors | `email_part_vectors` (MIQ-4) | The table, the part writer in the embed sweep | `kb_chunks`, a second index |
| One vector for each mail | `email_embeddings` (migration 73, KG-2) | No change. MIQ-4 adds an HNSW index | — |
| Finding things | `search_company` and `gateway/retrieval/` | Mail parts in the email source (MIQ-5) | A second index |
| The re-rank of hits | SEM-V7 (`semantic_model.md` §15) | Mail hits as a second caller (MIQ-6) | A second re-ranker |
| Facts of a mail | `email_insights` (§13 of the email spec) | Nothing. MIQ-10 reads the facts | — |
| What a thread says, in short | `email_thread_digests` (MIQ-8) | The table and its job. TS (task 924, board only) reads it on screen | Knowledge, org memory, the graph |
| Which customer a thread is about | The graph: `kb_links` and the node `company:<id>` (WS-KG) | The resolve of a thread's counterpart, and `email_thread_counterparts`: one pointer from each thread to its `crm_companies` row (MIQ-9a) | A mail-side customer list |
| A month of one customer in one mailbox | `email_counterpart_rollups` (MIQ-10) | The table and its job | Org memory, the graph |
| A typed event on the company timeline | `kb_facts` signals (KG-30, not built. KC-9 adds the table) | Typed signals from a rollup, with no free text | — |

---

## 4. The rules

| Id | Rule | Fence (R7) |
|---|---|---|
| R-MIQ-1 | **Measured first (D247).** Each store and each index ships dark behind its flag. It stays on only when MIQ-1 shows a gain on its named metric. The slice writes the result on its task. A gain is a positive change of the named metric over the last recorded baseline. MIQ-1 measures it on its fixture with the same seed. With no gain, the flag stays off | `test_mail_intel_eval.py` (MIQ-1) proves that the scorer is deterministic. The gain itself is advisory: the reviewer reads the task |
| R-MIQ-2 | **A mailbox is private to its member.** Each derived row holds `organization_id` and `account_id` and has FORCE ROW LEVEL SECURITY. Each read goes through the Email app's own read with the member's `UserContext`, through `mailbox_predicate` (`routes/email/mailbox_access.py`, imported by `account_ref.py`). A shared mailbox follows its grant. The graph and the customer card never show the mail of another member (D128.3, D236.2) | `test_mail_intel_privacy_r8.py` (new in MIQ-2, each slice adds its table), `test_tenant_coverage.py` |
| R-MIQ-3 | **Derived rows follow the mail.** A disconnect, a member purge, a mailbox purge and a removal of older mail remove the rows. A history Stop ends the pass of MIQ-3 and keeps the rows. Each new table joins the purge list of `routes/admin/members.py` (`_CREDENTIAL_CASCADES`, about line 716). Each new table has a foreign key to `email_accounts` or `email_messages` with ON DELETE CASCADE. So the email-child-fence of `test_email_mailbox_purge_durable.py` covers it. `stored_bytes` counts the stored text | `test_admin_member_purge.py`, `test_email_mailbox_purge_durable.py`, `test_email_storage_limit.py` |
| R-MIQ-4 | **One seam each.** Vectors go through the embed door (`kb_index/embed.py`). Background work goes through `jobs/queue.py`. Model calls count in `llm_cap`. Search goes through `gateway/retrieval/`. The re-rank is SEM-V7. Links are `kb_links` | `test_company_search_sources.py` for the registry. The rest is advisory: the reviewer checks each new import |
| R-MIQ-5 | **Bounded background work.** A job holds no database session across a model call or a provider fetch. It keeps the session budget of task 5595 and a fetch budget for each provider. It stops and resumes with no loss | `test_email_attachment_backfill_r8.py` (MIQ-3), `test_email_index_job_r8.py` (MIQ-7) |
| R-MIQ-6 | **Mail and file text is untrusted.** It reaches a model only inside the frame of `acb_skills.untrusted` (EM-G11d). A digest or a rollup holds no instruction text. A digest follows `company_context.md` §5 (D106). The job skips password-reset and 2FA mail, and it masks secrets before the model call | `test_email_attachment_text.py` (the frame exists). Each slice that sends text adds an injection case to `evals/email_injection/` |
| R-MIQ-7 | **No customer data in the repo or the logs.** Fixtures are made up. Log lines and job output hold counts and ids only | advisory |

---

## 5. Find anything, files included (MIQ-2 and MIQ-3 in rung 2, MIQ-4 to MIQ-7 Later)

### 5.1 The text of each file (MIQ-2)

**Table `email_attachment_texts`.** One row for each `email_attachments` row:

- `organization_id`, `account_id`, `message_id`, `attachment_id`
- `text`, `chars`, `pages`, `page_offsets` (the character offset of each page)
- `ocr` (bool), `extractor_version`, `extracted_at`
- `status`: `done`, `skipped` (with `reason`) or `failed` (with `error_class` and `tries`)
- `kind` (the kind of the reader), `truncated`, `size_bytes` and `created_at`.

Each of the three ids has a foreign key with ON DELETE CASCADE. `attachment_id` is unique, so a file has one row.

The migration takes the next free number at build time (R1). It is expand-only (R6).

**The writer.** The job `email.attachment_text` on `jobs/queue.py` runs for each new mail with a file (`routes/email/transport/attachment_texts.py`). The hook of each sync cycle queues it, and it needs `JOB_QUEUE`.

- **New mail** has a `received_at` in the last 24 hours, and `history_sql` does not match it. Junk, Trash and Drafts are not new mail. The job asks the folder again, so a mail that moves to Trash after the enqueue is not read. All other mail is MIQ-3.
- The bytes come from `attachments.fetch_file_for_account`, with no session open across the provider call (R-MIQ-5).
- The text comes from `acb_skills.attachment_tools.parse_bounded`, the confined reader. It sends a scanned PDF to `acb_skills.attachment_ocr` under its existing slot, only while `ATTACHMENT_OCR` is on. With it off, the row is `skipped` with the reason `scan_ocr_off`. That row is final. A later pass can find it by its reason, but the writer replaces a `failed` row only. A second read of these files needs a slice of its own.
- The job keeps no bytes. It writes the text and drops the file.
- A busy reader, a rate limit, a sign-in fault and an outage wait, with no row and no try. A file that fails gets three tries.
- A file that the provider does not find gets three tries too, because a mail that moves gets a new provider id. Each try before the last writes `failed` with the class `gone`. The last try writes `skipped` with the reason `gone`.
- A mailbox at its storage limit gets no row.
- ⚠️ **Before a flip to `*`:** add a limit for this kind, in jobs or in seconds, for each org and tick. The job worker is serial. It takes up to 20 jobs of one org in a tick, and one job of this kind can take 200 seconds. So one busy mailbox can hold back the other kinds and the other orgs. A flip for one org needs a watch on the age of the queue.

**Caps.** At most 25 MB for each file, 300 pages and 400,000 characters of text. A file over a cap gets `skipped` with its reason. Images are `skipped` with the reason `image`, and they get OCR only when Q-MIQ-3 says yes. A zip, a video or an audio file is `skipped`.

**The read.** The text route reads the stored text first, after the ownership check, so `read_email_attachment` needs no change. Only a whole `done` row answers. A file with a `truncated` row, a `skipped` row, a `failed` row or no row reads from the provider, as before. A `truncated` row holds the text before the reader stopped, and it stays for the search. So a file of 401,000 characters that is readable today stays readable. The reply drafter asks for no OCR, so a text that OCR read does not answer it. The download of the original file does not change.

**The facts job reads the stored text first (MIQ-9f, task 6481).** The facts job (`insights_job.py`) reads a file with no OCR, so a scan gave no facts. For an org on `EMAIL_ATTACHMENT_TEXT_ORGS`, the job now asks `read_stored` before it asks the provider.

| `EMAIL_INSIGHTS` | `EMAIL_ATTACHMENT_TEXT_ORGS` | The facts job |
|---|---|---|
| off | any | It does not run |
| on | off | The answer of before, also when rows exist. It sends no SQL to the table |
| on | on, a `done` row | It uses the stored text. It fetches nothing and it parses nothing |
| on | on, no `done` row | The answer of before, from the provider |

- A `truncated` row and an `ocr` row count as a cut text. Each fact from one has a confidence of 0.3, and `query_insights` says "check this". OCR can read a wrong digit.
- The text goes through the same frame, the same caps and the same quote check as a live text.
- A fault of the stored read leaves the mail unread, with its tries.
- The log line holds the count `stored_files`, and no text.
- **The order of the writes.** The files with real words go first, then the body, then the files that OCR read. The first write of a dedupe key keeps it. So when the two facts have the same key, the fact of the body wins over a scan in the same mail, with its due date and its confidence. ⚠️ The keys differ when the scan has a number and the body has none. The scan then takes the equal fact of the body (§6.2). Each model call ends before the first write.
- **The cost of one mail.** A mail with one PDF of words makes the same model calls, and 0 provider reads in place of 1. A mail with one scan makes 0 provider reads in place of 1, and up to 2 more model calls. The screen now sees the text of the scan. So a body such as "Please see attached" can pass, and 1 call becomes 3. A mail that passed before makes 1 more call for each scan. At most 3 files of a mail count, so a mail with 3 scans makes up to 4 more model calls.
- **Files of 15 to 25 MB.** The live read refuses a file over 15 MB. The stored text gives its facts for the first time, with 1 or 2 more model calls.
- **A scan in doubt** stays outside the total (MIQ-9k, below). ⚠️ The flip of `EMAIL_ATTACHMENT_TEXT_ORGS` waits for Q-MIQ-1, the MIQ-1 gain, Q-MIQ-5 and the RELEASE of tasks 6500 and 6595 (§8).
- ⚠️ A scan gives facts only when its text is stored BEFORE the facts job reads the mail. The job reads a mail one time, and it waits for the text of the mail only (§5.1a). A second read for a late text of a scan is task 6570. A late file ROW is §5.1a.

**A scan in doubt (MIQ-9k, task 6595, D-EM-78).** OCR reads INR 6,000, and the mail says INR 5,000. The two facts have two keys, so the total was INR 11,000. Now the job compares a scan with the text of its OWN mail. The text is the body and each file with real words. A scan that looks like a wrong read stays outside the total, and the answer names it.

Each row needs an amount, the same type and the same currency. "Agree" means that the amounts are equal and the numbers are not two different ones. `insights_store.doubt_scans` is the one rule.

| Case | Result | Total |
|---|---|---|
| The scan agrees with the text, with the same number, or neither has one | One row, the fact of the text | Counts once |
| The scan agrees, and only the scan has a number | The scan takes the open fact of the text (§6.2) | Counts once |
| The number is the same, and the amount differs by any size. Also when another source of the mail repeats the fact of the text. Not for a `payment_confirmation` or a `credit_note`, because one invoice can have two payments | **In doubt** | The text only |
| Only the amount differs, by exactly one digit (one length with two decimals). The numbers are equal, or one is missing | **In doubt** | The text only |
| Only the number differs, by exactly one character. The two have one length, and 2 or more letters and digits after the prefix | **In doubt** | Counts once |
| The amount and the number both differ | Two orders | Counts two |
| The text gives both orders | Two orders | Counts two |
| Another source of the mail repeats the fact of the text, and the scan has no number or another number. For a payment or a credit, also with the same number | Two orders | Counts two |
| No text gives the number. ANOTHER file agrees with a fact of the text, and it gives the number of the scan with another amount (MIQ-9o). Not for a payment or a credit | **In doubt** | The text only |
| The scan has another number, and another source gives the number of the text with a wrong amount. That source is the document of the text. Not for a payment or a credit | Two orders | Counts two |
| No fact of the text to compare with, such as "see attached" | As before, with "check this" | Counts |
| A late scan (§5.1a) | The same rules, against the stored rows of the mail, in each `state`. A row of another scan is no text | The same |
| A scan whose number and amount have a clear row from another mail of the same company, or of the same address at a free-mail host | No doubt. It is a repeat | No change |

- Two numbers are the same when their forms are equal (MIQ-9o, §6.2). "PO 77" in the text and "PO-77" in the scan are one number. "One character" counts on the number as the mail wrote it, or on its form. So PO-077 and PO-177 stay in doubt.
- The prefix is each character before the first digit. PO-7 and PO-8 are two orders of a new customer more often than one wrong read, so they are never in doubt. A wrong read of such a short number counts twice.
- A file with real words is never in doubt. A text whose write failed on the last try is no partner, because its figure is not in the total.
- The job never compares a scan with ANOTHER mail. A PO that comes again with a new amount can be a real change.
- **The mark** is a confidence of 0.1. No other fact has it, so there is no column and no migration. The column is REAL, so each reader compares with `< 0.2`.
- **The key** ends with `|doubt`, and with the mail when the scan has no number. So a scan in doubt never holds the key of a clear order. It joins no row and removes no row, and no other fact joins or removes it. A later clear order of INR 6,000 counts by itself.
- **The answer.** The route gives `doubtful: {count, rows}`, with at most 5 scans, for the filters of the request. It comes only when one exists. `query_insights` says "Not in the totals: 1 fact from a scan: INR 6000.00 (email_id ...)". A total with facts under 0.5 says how many, such as "8000.00 (2 facts, 1 to check)". This holds for a cut file too, also with the text flag off. The number of a scan is text of a sender, so it stands inside the frame of the rows only.
- **There is no act that puts a scan back into the total.** The member reads the mail, and the answer gives both figures. A later mail or file with the right figure in real words counts by itself. A button needs a write route of its own.

⚠️ **The limits of a scan.** Each one can give a wrong or a missing answer:

- ⚠️ Too low, and the most likely way to lose a real order: **quoted history**. A customer replies in an old thread with "next PO attached". The quoted text says PO-1041 for INR 50,000, and the scan is the real PO-1042 for INR 50,000. The scan is in doubt, so the real order leaves the total. The answer names it.
- Too low: each other real second order that looks like a wrong read. Its number differs by one character, or its amount by one digit. The answer names the scan.
- Too low: one fact of the text can put more than one scan in doubt. The body says INR 5,000, and two scans say INR 6,000 and INR 7,000. The answer names both.
- Too low: a late scan of a second order, when the body and its file joined into one row. That row does not show that the order had its document. The answer names the scan.
- Too low: two requests for parts of one invoice, one in the text and one in a scan. They have one number and two amounts. The answer names the scan.
- A scan is judged one time. When its true document comes later, it stays in doubt. A late file with real words that says INR 6,000 gets its own clear row, and the row in doubt stays beside it. The total is then right for that order, and the answer still names the scan.
- Not named: two people at one free-mail host each send a scan in doubt with one number and one amount. The two have one key, so the answer names the first one only.
- Too high: the body gives INR 5,000 with no number, and a good scan gives PO-77 for 5,000. A LATE second copy reads PO-77 for 6,000. The good scan took the row of the body, so no text is stored, and the second copy counts. In one read of the mail, the second copy is in doubt (MIQ-9o).
- Too low: the body asks for INR 5,000 with no number. One scan asks for INR 5,000 for INV-9, and another scan asks for a second part of INR 6,000 for INV-9. The second part is in doubt, and the answer names it.
- With a body such as "see attached", only the wrong figure exists. The total holds it, and the total line says that a fact needs a check.
- Too high: the scan and the text have two different types, or they are in two mails.
- Too high: the amount has two wrong digits or a lost digit, and one of the two facts has no number.
- Too high: a late scan, when the fact of the body joined the row of another mail. This mail then has no row to compare with.
- Too high: the scan came first, and a file with real words comes later. The scan keeps its count.
- A PDF of a scanner with a hidden text layer reads as real words.
- A scan in an EARLIER mail keeps its key against a later mail with real words.
- A due date that only the scan has is lost when the text wins.
- A scan with a number takes the equal, open fact of the text that has none. The order counts once, but the number can be a wrong read. The quote and the due date of the text are lost.
- A second read of one mail by a new version can leave a row in doubt beside a row that a member marked. Task 6718 must hold this.

**The acceptance of MIQ-9k:**

1. A body of INR 5,000 and a scan of INR 6,000 give a total of 5,000. The answer names INR 6,000 with its mail, also when the row is not in the page.
2. One number with 5,000 and 50,000 gives 5,000. Two payments of one invoice, 2,000 and 35,000, count two.
3. PO-77 in the text and PO-71 in the scan, with one amount, count once.
4. Two real orders count two: both in the text, a fact of the text with its own file, or both values different. One number with two amounts is one document, also when the fact of the text has its own file.
5. A file with real words is never in doubt.
6. A late scan follows the same rules, with no new read of the body.
7. When the write of the text fails on the last try, the scan counts as before. The same is true for a failed read of the stored rows, and a late file with real words keeps its facts.
8. A scan in doubt removes no row and holds no key of a clear order. It joins no reminder.
9. A marked fact keeps its row and its `state`.
10. One mail in two pooled mailboxes shows the scan once.
11. The period, the counterpart and the `state` filter hold for the scans in doubt too.
12. With no scan in doubt and no fact under 0.5, the answer is the one of before. With the text flag off, the job sends no new statement.

**One mail, one transaction (MIQ-9l, task 6717).** `insights_job._write_mail` writes all the facts of a mail, and the mark that the mail is read, in one commit. This holds for each mail, with stored text or not:

1. Each model call and each provider read ends before the write session opens.
2. The session takes its locks first, in one order, also for a mail with no amount: the lock of the mailbox, the organization, the account and the mail. The purge of a member or of an organization and the disconnect lock the parent before the mail too. So a write and a delete never stop each other. When the account or the mail is gone, the write stores nothing.
3. Each source writes in its own savepoint. The numbers of a source go to the next one only after its savepoint ended well (§6.2).
4. An error on try 1 or 2 rolls back each source, and the mail gets a try. A later batch reads the whole mail again.
5. An error on try 3 costs its own source only. The other sources stay, and the try goes into the same commit. The mail counts in `gave_up`.
6. A restart leaves no fact and no try. An opt-out during the writes stores nothing and uses no try.
7. Two runners can read one mail: the job after a sync and the backfill script. The first complete read wins. A screen that finds no finance is a complete read too. The second one stores nothing and adds no try, because another answer of the model can name one order in two ways. When the first runner gave up a new mail, the second one stores its facts. A batch takes mail with no mark, or with a late file (§5.1a). So a second read of a body by a new version starts after the mark is empty.
8. The sync can put ANOTHER mail on the row during a model call (MIQ-9m, task 6731). An IMAP server that builds a folder again gives a UID to another mail. The sync then empties the row, with its mark and its tries, and writes the new mail. So each write of the job after a call asks if the row still holds the mail that the batch read: the facts, the mark, the try and the clock of a wait. When it does not, the job writes nothing and uses no try. The next batch reads the new mail.

⚠️ **This reverses a reviewed choice of MIQ-9f** (task 6481). There, each write had its own session, so an error of one scan kept the facts of the others. But the first write marked the mail as read, and nothing read it again. So a fault or a restart in the middle lost each order after it, and no count said so. The savepoint keeps the good part of the old choice, on the last try.

- **The cost of an error.** A write that fails now costs up to 3 full reads of the mail, at most 15 model calls. Before, it cost 1 read and the facts.
- ⚠️ **A lost connection on try 3.** No savepoint helps, and the same is true for a commit that fails. The mail then keeps no fact, and it counts in `gave_up`. When the server applied the commit and only its answer is lost, the facts and the mark stay, and the mail gets no try. The other mails of the batch go on. When the database does not take the try either, the next batch reads the mail again.
- **The time of the lock.** Measured on 2026-12-24 on the scratch database, with no fence. A mail with one fact held it for 16 ms. A mail with 40 facts, the most that a mail can give, held it for 104 to 136 ms. With 5,000 facts in the mailbox, that took 421 to 488 ms, and 739 ms in an earlier run. Only another writer of facts in the same mailbox waits for it. A sync of the same mail waits too, because the row is locked. The delete of the mailbox, the two purges and the one-time read of old invitations wait too. An update of the account by the sync does not wait.

**The acceptance of MIQ-9l:**

1. An error of the second source, or of the last statement, leaves the mail unread, with one try and no fact. The next batch gives each order once.
2. A scan that fails 3 times loses its own facts only. The mail is marked, and it counts in `gave_up`. The same is true for a body that fails 3 times.
3. A restart between two sources leaves no fact and no try, on each try.
4. An opt-out during the writes stores nothing, on each try, and the mail stays unread.
5. A number whose savepoint failed takes nothing.
6. No session is open during a model call. The locks are the first statements of the write, in the order of the rule.
7. Two runners on one mail, and on two mails with one number, do not stop each other. Each order is one row, also when the two answers of the model differ. After the first runner gave up, two different answers can make two rows. A complete mail gets no try from the second runner.
8. The batch and the log count a fact only after the commit.
9. A lost connection on try 3 loses no other mail of the batch.
10. A write and the delete of its mailbox or of its organization both end, with no deadlock. The sync of the account does not wait for the write.

**What names a mail (MIQ-9m).** The Message-ID names it. The sync and the job use one rule, `persist.OTHER_MAIL_SQL`: the row holds another mail when the two ids both have the form `<...>` and differ. An id that is empty, that comes later, or that has another form proves nothing, so the mail stays the same mail.

- ⚠️ A mail with no usable Message-ID gets no protection. The sync does not empty such a row either (task 6029). When another mail takes its UID during a model call, the facts of the old mail land, and the orders of the new one are lost.
- A mail that the check stopped costs one more read. The mail comes back only when the id changes during a model call, and a change between two batches costs nothing. The daily limit of the calls holds a server that changes an id all the time.
- When the server gives the UID to another mail and then back to the first one, both during one model call, the row holds the right mail and the job marks it. Its files have new rows by then, so the job refuses the facts of the old file rows and reads the new rows as late files (§5.1a).
- ⚠️ **One mail on two rows** (task 6765). After an IMAP server builds a folder again, a mail can have two rows: one with the old UID and one with the new UID. The fact of its order is on the old row. The job read the second row too, and it kept no second fact. When a new mail later takes the old UID, the sync deletes the fact with the old mail. The second row has its mark already, so no batch reads it again. The order then leaves the total, and no count says so.

**The acceptance of MIQ-9m:**

1. The real sync puts another mail on the row during a model call. No fact, no mark, no try and no clock of the old mail lands. This holds for a mail with facts, a mail with no finance, a screen with no decision, a bad answer, a wait, an empty mail, a last try and a late file.
2. The next batch reads the new mail once, and it gives its order with its own quote.
3. The same mail, written again during the call, keeps its facts with one read. This holds when its id comes later, is left out, or has a form that names no mail.

**The acceptance of MIQ-9f:**

1. With the flag on and a `done` row, the job does not call the provider. The fact holds the `attachment_id` and a quote of the stored text.
2. With the flag off and the same row, the job sends no SQL to `email_attachment_texts`. The provider call and the facts are the ones of before.
3. No row, a `failed` row and a `skipped` row each read from the provider, one time.
4. A `truncated` row and an `ocr` row give facts with confidence 0.3. `query_insights` shows "check this".
5. A stored text with an order to the model, or with a closing marker, stays inside the frame. No fact has a quote that is not in the text.
6. No session is open during a model call.
7. A fault of `read_stored` leaves the mail unread and with its tries.
8. The log line holds a count, and no text.

**The measurement.** The MIQ-1 gain gates the flip, not the merge. The baseline reader names no file, so its class "find in a file" scores 0 by construction. The new reader of `test_mail_intel_file_text_r8.py` reads the stored text of the top 5 mails, and it scores 0.375 (3 of 8). The mail search is the limit: it does not read the stored text before MIQ-4 and MIQ-5.

FILES-1 (task 5624, board only) keeps the original bytes in the chat folder.

### 5.1a When the facts job reads a mail (MIQ-9h)

**As built (task 6692, 2026-12-23).** An Outlook mail arrives with no text, and the sync fetches it later. An HTML mail of Gmail or IMAP arrives with its HTML and no text. Before this slice, the job marked such a mail as read, and its facts were lost. It did the same to a mail that a free filter skipped, so a mail out of Junk gave no fact.

**The rule of the text.** The clock is `synced_at`. The sync writes it one time, when it makes the row, so a new sync never starts the wait again.

| Text | HTML | A file that the job reads | Age | What happens | Count of §6.2 |
|---|---|---|---|---|---|
| Words | Any | Any | Any | The job reads the text and the files now | None after the read |
| None, or no words | Words | Any | Any | The job reads the words of the HTML and the files now | None after the read |
| One space, or no words | No words | None | Any | The job marks the mail as empty | None |
| One space, or no words | No words | Yes | Any | The job reads the file now. When the file has no words, the screen sees the subject alone, and the job marks the mail | None |
| `''` or NULL | None | Any | 14 days or less | The mail waits, with no mark, no call and no try | `waiting` |
| `''` or NULL | None | With words | More than 14 days | The job reads the file alone and marks the mail | None after the read |
| `''` or NULL | None | With no words, or gone | More than 14 days | Each batch adds a try, with no model call. The third try marks the mail | `waiting`, then `gave_up` |
| `''` or NULL | None | None | More than 14 days | Nothing. The mail stays out of the batch, with no mark | `gave_up` |

- Nothing in the last row is final. When a text or a file comes, the next batch reads the mail. No writer had to change.
- `''` and NULL say "not fetched". The text fill writes one space when it finds no words. ⚠️ For Gmail, one space does not prove an empty mail. When Google refuses a large body part, the mail gets one space too, and the job marks it as empty.
- Gmail and IMAP store the HTML and the rows of the files in one transaction. So a read with no wait loses no file that the sync knows.
- A mail that waits takes no place in the batch.
- 14 days is an engineering default. The fill reads 25 mails each 5 minutes, so 56,000 mails take about 8 days.

**A text with no files.** The reply drafter and the draft of a rule fetch the body alone (`hydrate_message_body`, `BodyFetch`). They store the text or the HTML of an Outlook mail, and no row for its files. A mail with a text then leaves the text fill, and the job reads it without its PDF.

⚠️ MIQ-9i does not repair this. Such a PDF gets a row only when a member opens the mail, and the job then reads it as a late file. Task 6724 owns the repair, and it waits for a count on production.

When the stored part is HTML alone, the mail stays in the text fill, but the job does not wait. The fill brings the row of each file later, and the job reads the file then.

**A file that comes late (MIQ-9i, task 6695).** The list of Outlook gives no files. Before this slice, a normal PDF got its row only when a member opened the mail. The facts job had read the mail by then, so an order in that PDF never counted.

1. **The fill stores the row of each file** of a mail, with its text, in one transaction. The provider sends the files in the same answer, so this adds no provider call. The job then reads a new Outlook mail with all its files.
2. **The mark is the start of the read.** `insights_at` holds the start of the session that read the batch, and it never moves back. A file row that is newer than the mark is late. So a row that lands during a model call is late too, and it is not lost.
3. **The job reads a late file alone.** The screen sees the subject, the body and the late files. The extraction sees the late files only. A marked fact stays, and an equal open fact gives its place to a number (§6.2).
4. **The write is the one of §5.1**, with one change. The mark must still be the one that this batch read. Else another runner read the late file, and this runner stores nothing and adds no try. This holds also when the other runner gave up.
5. **2 of the 10 places of a batch are for late mail.** A place that one kind does not use goes to the other kind. The skip filter, the 3 tries, the clock of a wait and the 50 % rule of the daily calls are the ones of new mail.

| The late file | What happens | Count of §6.2 |
|---|---|---|
| With an order | One screen and one extraction. The fact holds the file | None after the read |
| With no finance | One screen. The mail gets the new mark, so the next batch makes no call | None after the read |
| A scan with no stored text, or a file that is gone | No model call and no try. The mail gets the new mark. Task 6570 reads the stored text of a scan later | None after the read |
| It fails 3 times | The mail leaves the batch. The facts that it has stay in each answer | `waiting`, then `gave_up` |
| More than 3 late files at one time | The job reads 3 and moves the mark past the others. No later batch reads those | None after the read |

**At most 3 files of a mail.** The first read and the read of a late file have the same rule. The job reads each PDF first, and then the other files by name. The job never reads a picture or a sheet (D-EM-40), so they take no place. The log line `email.insights.batch` counts the files that stay out as `drop_files_left_out`.

No row of the database says which files stayed out. So the answer names each mail with more than 3 files that gave a fact (MIQ-9q, §6.2). `query_insights` also says in each answer that Insights reads at most 3 files of a mail at one time. The read of every file is not built. It needs more model calls and a progress column on the files, so it waits for the owner (task 6899).

**Two files of one name** go by their place in the mail (`provider_part_id`), and then by id. The order can change a total, so each read has the same order. Gmail and IMAP store the place. Outlook stores its own id of the file. That gives a stable order and no place. Fence: `test_the_order_of_the_files_gives_one_total`.

The limits of a late file:

- `created_at` is the time at which the transaction of the row STARTED. When that transaction starts before the batch read and commits after it, the file is lost. No writer waits for a provider inside that transaction, so the gap is the time of the write and of its wait for a lock.
- The counter of the tries is one for each mail. A mail that failed twice at its first read has one try for its late file.
- A mail that failed 3 times is in `gave_up`, and the job does not read its late files.
- One fault of the PROVIDER stops the read of the whole mail. A stop of the reader does not (MIQ-9r, below). A provider error that is not 404, 410 or 413 holds the text back too, for 24 hours for each try. After 3 tries the mail is in `gave_up` with no fact of its text. Gmail and IMAP had this rule before. It is new for an Outlook mail that nobody opened, because its files now have rows.
- Three runs at the same time can store one order twice. Run A reads the mail as new, and run B finishes it during the model calls of A. Then a file lands, and a third run gives it up. A sees 3 tries and stores its own facts of the text. The model can name one order in two ways, so two facts can stay. This is very rare.
- ⚠️ A read by a new version must read each file that holds a fact of the mail, or remove the facts of that file first. The order of the files, or a new file, can put such a file out of the 3. Its old number then stays with no new read, and a new answer from another file can make a second row.
- A late file with NO number makes a second row, when the number of its mail keeps its row in another mail.
- Before this slice, the mark was the time of the write. A file that landed during that read stays lost.
- The fill reads only mail with no text. An Outlook mail that got its text before this slice has a row for its files only after a member opens it. Task 6724 holds the count.

⚠️ **At the release** the job reads each file that is late on that day, one time. `late_files` of SQL 1 is the upper bound of those mails, and `--estimate` gives them as `late`. They run under the 50 % rule of the daily calls, 2 or more in each batch.

⚠️ **A new cost for Outlook.** A newsletter with an unsubscribe link and a normal attachment had no file row, so the job skipped it with no call. The fill now stores that row, also for a picture that is not inline. So each such new mail costs one screen. Gmail and IMAP do this already.

**The acceptance of MIQ-9i:**

1. The fill stores the row of a normal PDF, with one provider call for the mail. An Outlook mail that nobody opened gives the fact of its PDF.
2. A late file gives its fact with one screen and one extraction. No call reads the body for facts again, and a marked fact keeps its mark. The next batch makes no call.
3. A file that lands during a model call is read by the next batch, one time. This holds for the first read and for a late read.
4. A late file with no finance makes one screen, and the next batch makes no call.
5. A late scan with the flag of the text off makes no model call and uses no try.
6. A late file that fails 3 times leaves the batch. The mail counts in `gave_up`, and its other facts stay.
7. A late file that waits for its provider has the clock of 24 hours.
8. Late mail that a free filter skips is not read and not counted. Over 50 % of the daily calls, only late mail of the last 24 hours is read.
9. 12 new mails do not block 2 late ones, and late mail does not block new mail.
10. Two runners on one late file give one row, also when their answers differ.
11. The count of a period, `read` and `--estimate` hold late mail. No mail is in two numbers.
12. The late files of one mailbox do not count in another mailbox of the organization. The fence proves which rows come out of the read. Advisory: the read also costs little when the other mailboxes hold many files. Only the table below shows that.
13. A mail with 5 files gives 3 files, a PDF first and then by name, at the first read and at a late read. The log line gives 2 files that stay out. The mail is in no number, and no later batch reads it.
14. **Advisory: measured on 2026-12-24, with no fence.** The scratch database, with JIT off. The first time of each cell is the first read after a change of the data. Each mail has one PDF, and the job had read 80 % of the mails.

    | The mailbox | The late query | The count of §6.2 |
    |---|---|---|
    | One mailbox of 56,000 mails, no late file, no statistics | 149 ms, then 129 to 133 ms | 194 ms, then 164 to 172 ms |
    | The same, with statistics | 159 ms, then 136 ms | 189 ms, then 185 to 186 ms |
    | The same, 44,800 late mails, no statistics | 219 ms, then 189 to 201 ms | 181 ms, then 160 to 161 ms |
    | The same, 44,800 late mails, with statistics | 244 ms, then 221 to 233 ms | 185 ms, then 162 to 175 ms |
    | A NEW organization with this mailbox, and statistics from before it came. No late file | 143 ms, then 109 to 116 ms | 171 ms, then 139 to 140 ms |
    | The same, 44,800 late mails | 186 ms, then 162 to 174 ms | 160 ms, then 144 to 145 ms |
    | One mailbox of 2,000 mails, in an organization of 20, with statistics | 39 ms, then 19 to 20 ms | Two mailboxes: 56 ms, then 41 to 52 ms |
    | The same in a NEW organization, with statistics from before it came | 41 ms, then 20 to 23 ms | Two mailboxes: 90 ms, then 71 to 73 ms |
    | All 20 such mailboxes, together, with statistics | 411 ms, then 402 ms | Not measured |
    | All 20, each file late, no statistics | 440 ms, then 416 ms | Not measured |

**A file that the reader could not finish (MIQ-9r, task 6910, D-EM-81).** The reader stops a file after 20 seconds of wall clock. A busy server is slow, so the same file can be readable an hour later. Before this slice, the job took such a stop as a refusal of the file. It marked the mail as read, and the order in the file was in no total and in no count.

1. A stop of the reader makes the mail wait. The wait is counted, and it uses no try. The job stores nothing and makes no model call.
2. The job reads the same file again only after 1 hour. Until then it fetches no file of that mail. A small dict of the process holds the time of each stop, for at most 1,000 files.
3. When the mail has waited 24 hours (`BUSY_LIMIT_HOURS`), the next batch that can read the file reads it one more time. It leaves out a file that stops again. It reads the body and the other files, and it stores their facts.
4. The same commit closes the mail: the mark is set and the tries go to 3. So `gave_up` counts the mail.

The pause of point 2 also holds at the end. So the body and the other files usually wait 24 to 25 hours, plus one cycle and the time of a batch. ⚠️ That is no upper limit. A mail that waits goes after each other mail of its group until its 24 hours are over. Then it gets one of 2 places of a batch (MIQ-9t, below), so a long backlog does not come first. Many such mails share the 2 places. A busy server makes the wait longer too (the limits, below). The mail is in `waiting` until the job closes it.

| What the reader says | Why | The job |
|---|---|---|
| It stopped at the time limit: in the child, by the kill, or at the end of the await | The file or the server is slow | **Waits** (`ReaderGaveUp`) |
| The reader ended with no answer | The kernel or a release ended it, or the file did | **Waits** (`ReaderStopped`) |
| A fault of our own process | The file is not the cause | **Waits** (`ReaderGaveUp`) |
| No slot is free, or no reader started | The server | Waits with no clock, as before |
| A password, a crash of the parser, a bad answer, too much memory, too many fonts, too large | The file | Skips the file, as before. `drop_files_refused` of the log line counts it |

`ReaderGaveUp` is a sentence, as each refusal is, and it is no `ReaderBusy`. So the chat, the viewer, the text route, the reply drafter and the stored text say and store what they did before. Only the facts job reads the new kind.

- **The clock never costs a try for a stop.** It can pass 24 hours during the read. The job then only waits for the next batch.
- **Each way out closes the mail as `gave_up`** when a file was left out. The ways are the write, a screen with no finance, a late file with no words, and a mail with no text. The unread file can still hold an order.
- **The guards of §5.1 hold.** The close checks the mark and the mail on the row. An opt-out stores nothing and closes nothing.
- **A late file has the same rule.** The stored facts stay, and only the other late files wait. After the close, no batch reads a later file of that mail.
- `drop_files_slow` of the log line counts the files that a closed mail left out.

The limits of a slow file:

- ⚠️ **A part of a PDF.** A PDF that stops after 200 characters or more gives its first pages, with the confidence 0.3. An order on a later page is lost, and no number says so.
- ⚠️ The end can move by 1 hour, again and again. The wait is over, and file A stops again. Then file B finds no free reader, or the screen makes no call. The job cannot close the mail then, and file A has a new pause of 1 hour. On a server that stays busy, this repeats each hour. It is a delay and no loss, and the mail stays in `waiting`.
- One clock serves each wait of a mail. A model that did not answer for a day, or a day in Junk, can use the clock up. The file then gets one read before the job leaves it out.
- At the end, a screen or a model that fails adds a try and clears the clock, as before. The body then waits about 24 hours more. After 3 such tries the mail has no fact.
- A provider fault keeps the old rule: 72 hours, and then the body is lost.
- A restart forgets the dict. That costs one more read of each file. The backfill script has its own dict.
- ⚠️ Two runners can read one mail at one time, the hook and the backfill script. When one closes the mail with a slow file, the other one still stores its own facts, as in MIQ-9l. Two answers of the model can differ, so one order can then have two rows. When the second runner has a newer version of the extractor, its write also deletes each older fact of the same source that its answer does not name (`_DELETE_OLDER_SQL`). An order that the first runner stored can then be lost. `gave_up` counts the mail in both cases.
- A stored text that comes after the close is not read. No batch takes a mail with 3 tries.
- The job reads no backlog above 50 % of the daily calls. So a mail that is more than 24 hours old gets no place then, also when its wait is over (MIQ-9t, below).
- The batch reads the mail of the last 24 hours first. So 10 mails of today that wait can hold the backlog back until they are a day old. This order is the one of before.
- The mails that the job marked before this slice stay marked. No row names them. A second read of old mail is OWNER-GATE, because it costs credits.
- The Knowledge index has the same defect in its own reader. It is not in this slice.

**The acceptance of MIQ-9r:**

1. The refusal of the child, the kill and the end of the await give `ReaderGaveUp`. A fault in our process gives it too. The words are the ones of before, and the kind is no `ReaderBusy`.
2. A password, a crash, a bad answer, a flood, too much memory and too many fonts are no `ReaderGaveUp`, and they make no wait.
3. The route, the drafter, the viewer and the stored text give the kind, the status and the class of before.
4. A stop makes no call, no fact, no mark and no try. The clock starts, and the mail is in `waiting`. When the reader has time, the next read gives the order of the file and the order of the body, one time each.
5. A file that always stops: after 24 hours the facts of the body and of the other file are there, with the mark and 3 tries, in one commit. The mail moves from `waiting` to `gave_up`, and `query_insights` says it. The next batch reads nothing.
6. The clock passes 24 hours during the parse: no try, and the clock stays. A next batch ends the wait. This also holds for a mail with 2 tries.
7. At the end of the wait, a screen with no finance, a mail with no text and a late file with no words each close as `gave_up`.
8. A late file that always stops: the stored facts stay, another late file gives its fact, and the mail goes to `gave_up`.
9. Inside 1 hour the job makes no fetch and no parse for the mail, and the clock runs. After 1 hour it reads the file one time. A new `done` row of the stored text ends the wait inside the hour. The dict holds at most 1,000 files.
10. An error of a write at the end of the wait stores nothing and closes nothing. An opt-out stores nothing. Another mail on the row gets no mark and no try.
11. A reader with no slot, or one that did not start, still waits with no clock. A provider fault keeps its rule.
12. The log line counts the files that were left out and the files that the reader refused. It holds no name and no text.

**A mail that waits behind a large backlog (MIQ-9t, task 6916, D-EM-81).** The clock of 24 hours is a test and not a timer. The job looks at it only when a batch takes the mail. A mail that waits goes last in its group, and the backlog goes oldest first. So on a mailbox of 56,000 mails nobody took the mail for weeks. The facts of its body were away for that time, and the total of a period was too low.

1. **2 of the 10 places of a batch are for a new mail whose clock is over** (`WAITED_PLACES`). A third read next to the two of `_plan` takes them. The mail with the oldest clock goes first, then the id decides.
2. A mail whose clock still runs gets no place. The job has no memory of the last read. So the same 2 mails would hold the places for 24 hours, and each cycle could pay for a screen.
3. The third read has the rules of new mail: the skip filter, the mailbox, `skip_ids`, the 3 tries and the 50 % rule of the daily calls.
4. A place that no such mail uses goes back to new mail. New mail always has 1 place, so a batch of 1 place reads new mail first. The late mail (MIQ-9i) keeps its 2 places.
5. The order in the batch is new mail, then the mail whose clock is over, then the late mail. When the member turns Insights off during the batch, the job stops before the next mail. That mail keeps its clock and its tries.

6. **A mail whose turn ended in a fault that adds no try leaves its place for 1 hour.** Such a fault is a 401, 403 or 429 of a file, or a 402, 403 or 429 of the extraction. The mail keeps its clock and its tries, and it stays out of the third read only. The order of new mail and of late mail does not change.
7. **The memory of point 6** is a small dict of the process, with the mailbox and the id of the mail, for at most 1,000 mails. When a read of the mail ends well, its entry goes. A refusal of the screen, a cool-down and a reader with no free slot make no entry. Such a fault comes before the work of the mail, and it can hit each mail of the organization.

One read ends most of these waits. A slow file closes the mail (MIQ-9r). Each other counted fault adds a try and clears the clock.

**The cost.** For most mails the slice makes no new model call, because the mail only gets its read earlier. A mail whose extraction is refused is the exception. Each round then pays for a screen, and for the extractions before the refusal. While other new mail fills the other places, the bound is 24 rounds a day for each such mail and each process. ⚠️ With less new mail, the normal read takes the mail in each cycle, as before this slice. At one cycle each 300 s, that is up to 288 rounds a day. The daily calls stay the limit. The gateway runs as one process, and the backfill script is a second one. A restart costs one more round.

The limits of MIQ-9t:

- A late file whose clock is over still waits in the queue of the late files. The stored facts stay, so the harm is smaller.
- After a try, the clock is empty. The mail then goes back to its place by date, and the second try can come weeks later.
- ⚠️ A mail of yesterday that no batch reached is last too, because the backlog goes oldest first. This happens when the calls of a day were not enough. MIQ-9t does not change it.
- A slow file that is in its pause can hold a place for 1 hour at a time.
- A fault that does not run the clock, such as the status 403 for one file, adds no try. So the mail never leaves the queue by itself. Its place of the third read comes 1 time in each hour. The normal read can still take it in each cycle, when new mail does not fill the other places.
- ⚠️ The bound is for one mail. The next mail takes the free place. When a refusal of the extraction hits more than 24 such mails of a mailbox, the third read alone can pay for 2 screens in each cycle, or 576 a day. The normal read can add up to 10 in all for each cycle. The daily calls stay the limit. With `email_llm_daily_calls` under 1, no such limit exists.
- ⚠️ A provider can refuse each file of a mailbox, such as after a lost sign-in. Each mail that had its turn then waits up to 1 hour more after the repair. That is at most 24 mails of a mailbox, because each cycle takes 2.
- When new mail with no clock does not fill the places of the normal read, the job reads such a mail in each cycle, as before this slice.
- A refusal of the screen can also hit one mail only. That mail then keeps its place in each cycle, because it makes no entry. The refused call costs no paid screen.
- ⚠️ The mail that the job reads first gives the date of an order. A waited mail can repeat an order of an older mail that is not read yet. The order then counts in the month of the waited mail. It still counts once.
- A batch that stops early, at the daily cap or at `max_calls`, can stop before these mails.
- 10 mails of today that wait still hold the backlog back, for at most 24 hours.

**The acceptance of MIQ-9t:**

1. A mail of 3 days ago has a clock of 25 hours, and 12 older mails are not read. The next batch of 10 reads the mail that waits and 9 others.
2. 12 mails with a clock that is over, and 20 mails that nobody read: a batch reads 2 and 8. The next batch reads 2 other mails that wait. Neither side stops the other. When less new mail is left, the mails that wait take the free places.
3. A clock of 23 hours gives no place. The mail stays behind, as before.
4. A mail with a slow file and a backlog in front of it is closed by the batch. The facts of the body are there, with the mark and 3 tries. `gave_up` counts the mail, and `waiting` goes down by 1.
5. With no such mail, the batch is the one of before, in the same order.
6. New mail, 2 mails that wait and 2 late mails share one batch of 10: 6, 2 and 2. No mail is in a batch two times.
7. A batch of 1 place reads new mail first.
8. Above 50 % of the daily calls, a mail that waits and is older than 24 hours is not read.
9. A mail that waits in Junk, a mail of another mailbox and a mail in `skip_ids` get no place.
10. The third read takes less than 100 ms on 56,000 mails, with and without statistics. **Advisory: measured on 2026-12-28, with no fence.** One mailbox of 56,000 unread mails with short texts, on the scratch database, with JIT off. The reads ran as the app role of the tests, which is no owner and cannot bypass row level security. FORCE ROW LEVEL SECURITY was on for each table of the read. A filter skips 60 % of the mails. The first time is the first read after a change of the data, and the range is the next 4 reads. The last column is `EXPLAIN ANALYZE`.

    | Mails with a clock that is over | Statistics | The third read | Execution time |
    |---|---|---|---|
    | 0 | No | 747 ms, then 17 to 18 ms | 14 ms |
    | 0 | Yes | 33 ms, then 10 to 14 ms | 9 ms |
    | 2 | No | 39 ms, then 20 to 24 ms | 18 ms |
    | 2 | Yes | 32 ms, then 14 to 15 ms | 14 ms |
    | 3,000 | No | 41 ms, then 20 to 24 ms | 22 ms |
    | 3,000 | Yes | 38 ms, then 14 to 18 ms | 13 ms |
    | All 56,000 | No | 96 ms, then 69 to 78 ms | 100 ms |
    | All 56,000 | Yes | 87 ms, then 69 to 74 ms | 67 ms |

    The 747 ms is the first read of the whole test, right after the import of the rows. The read of new mail took 64 to 136 ms on the same data. So the third read adds about 10 to 25 ms to a batch. When a batch holds each pending mail, the job does not send it.
11. The log line `email.insights.batch` gives `waited`, the number of the read mails whose clock is over. It is a count only.
12. The choice "off" stops a mail that waits, before the batch and during it (task 6933). The mail keeps its clock and its tries, and a later "on" reads it.
13. 3 mails wait with a backlog behind them, and the provider refuses a file of 2 of them with 401, 403 or 429. The next batch reads the third. After 1 hour the 2 come back, with their clocks and with no try. After a good read their entries are gone.
14. The same for a 402, 403 or 429 of the extraction. While the backlog fills the other places, each such mail costs 1 screen and 1 refused call in the hour, and not in each cycle.
15. A refusal of the screen, a cool-down and a busy reader make no entry. The next batch reads the same mails.
16. The normal read keeps such a mail. A mail whose clock still runs makes no entry. The memory holds at most 1,000 mails, and one mailbox does not see the entries of another.

**The form of the late query.** Each of its two lists of mails is a hash, so no plan compares each file with each mail. These other forms were slow in one case each:

- A join of the mails with their files, an EXISTS or an IN alone: 13 to 34 s with old statistics.
- An array of the late mails: 4.3 s, when each mail was late with old statistics.
- An array of the read mails: 4.0 to 4.4 s for the new organization of the table. Postgres then read the files by organization and compared each one with the array.

The limits of the form:

- **The files of the organization.** The query looks at each file row of the organization one time, for each mailbox. 40,000 rows took 7 to 9 ms in the plan. So 500,000 rows take about 0.1 s for each mailbox. This is an estimate, and it was not measured. A member with about 16 small mailboxes in such an organization then gets no count: the count has 2 seconds for all the mailboxes (§6.2), and `query_insights` gives the fixed warning. The log line is `email.insights.unread_timeout`. An organization with many mailboxes and many files pays this for each mailbox in each cycle. Task 6707 holds the index.
- **The size of the hash.** Postgres makes a hash only when it expects the list to fit in `work_mem` × `hash_mem_multiplier`. With 4 MB × 2, that is about 210,000 mails. Above it, the slow compare comes back. A test with a small `work_mem` ran for over 60 s. The lists use DISTINCT and GROUP BY, so Postgres 16 expects a few hundred rows and always makes the hash. The same test then took 195 ms. ⚠️ The hash can use more memory than `work_mem`. Measure this again before a new major version of Postgres, because its estimate can be better.

**A mailbox at its storage limit.** The sync still stores new mail, but the text fill does not run. An HTML mail of Gmail or IMAP is read at once, from its HTML. An Outlook mail waits 14 days, and the answer names it as mail that Insights has not read yet. After that, the answer names it as mail that Insights could not read. When the member makes room, the fill gets the text, and the job reads the mail.

⚠️ One case loses the text for good. When a member opens an Outlook mail at the storage limit, the open stores the rows of its files and no body. After 14 days, the job reads the files alone and marks the mail. A text that comes later is lost. When the files have no words, the mail goes to `gave_up`, and only SQL 3 brings it back.

**A text of line breaks only.** Some mails have a text part with no words, and the real mail is in the HTML. The fill never takes such a mail, because its text is not empty. So the job reads the words of the stored HTML. A mail whose HTML has no words is empty.

**The rule of the skip.** The batch leaves out each mail that a free filter skips (`_SKIP_CASE`), and it marks none. So a mail that leaves Junk, or that loses its label, is read by a later batch. No writer of a folder or a label had to change.

- A sender who is still in `email_newsletters` keeps the skip, also after the member removed the label.
- A mail that the job marked BEFORE this slice stays marked. The reset below is the only way back.
- The model cost does not change. A skip made no call before, and it makes none now. A mail that loses its skip costs one screen, and its extraction when it passes.
- The log line holds no `skip_folder`, `skip_label`, `skip_self`, `skip_cold`, `skip_newsletter` or `skip_unsubscribe` any more. It keeps `skip_empty`. The count of the skipped mail comes from `--estimate`.
- The skipped mail stays in the partial index `idx_email_messages_insights_pending`, so each batch reads it again. The measurement is below.

**A mail that the provider lost.** The text fill takes the 25 newest mails with no text. A 404 or a 410 now takes the mail out of the list, by its provider id. Before, 25 deleted mails stopped the fill of the mailbox. A mail that moved in Outlook gets a new id, and the fill asks for it again. The list is in the memory of the process, so a restart asks one more time.

**The script `backfill_email_insights.py`** does not fetch text. `--estimate` and the run print `waiting_text`, the mail that waits for its text. They print `no_text`, the mail with nothing to read after 14 days. The cost of the estimate leaves both out. When some mail waits, the last line says to run the script again.

A run counts only the mailboxes with Insights on. The estimate counts each mailbox, because the owner reads the cost before the opt-in. The keys `off_*` and one line name the part with Insights off. The last lines leave that part out.

**The acceptance of MIQ-9h:**

1. A mail with `''` or NULL text and no stored HTML stays unmarked, with no call and no try. When the text arrives through the real fill, its order gives a fact. A mail with stored HTML is read at once, and its files have their rows by then.
2. The same mail with a file waits too. Then the body and the file both give facts.
3. One space and no file: the job marks the mail as empty.
4. After 14 days, a file is read. A mail with nothing to read gets no mark, and it counts in `gave_up` and not in `waiting`. When its text or its file comes, the job reads it. A mail whose file gives no words makes no model call, and it counts in `gave_up` after 3 tries.
5. Ten waiting mails do not block the eleventh. Eleven skipped mails do not block one either.
6. A Junk mail that moves to the inbox gives a fact. So does a mail that loses its label, when no row of its sender remains.
7. `--estimate` and the run report the waiting mail. The mail with no text after 14 days has its own number. The script ends. A mailbox with Insights off adds nothing to the numbers of a run.
8. 25 mails with a 404 or a 410 do not stop the text fill.
9. **Advisory: measured on 2026-12-23, with no fence.** Each test was one mailbox of 56,000 mails on the scratch database. The times are the whole read step of a batch.

   | The mailbox | Batch | Batch with no statistics |
   |---|---|---|
   | A filter skips 99.9 % of the mail | 60 to 105 ms | 49 to 188 ms |
   | Half of the mail has nothing to read after 14 days, and a filter skips the rest | 46 to 92 ms | 42 to 144 ms |

   In the second mailbox, the count of §6.2 took 121 ms, and 171 ms with no statistics. The estimate took 285 ms. With JIT on, the same read took 2.2 seconds, so the batch sets `jit` off for its transaction.

   ⚠️ One slow case stays: 28,000 mails with an unsubscribe link and a picture each, and no statistics yet. The first batch took 8 seconds, and the next ones took 164 ms or less.

   Each batch reads the rows of all the mail that it leaves out again, one time in each cycle of 5 minutes. That is about 90 MB in memory for the first mailbox. If that shows in the disk reads of production, an index needs a migration.

**Runbook: the reset of mail that is marked already (OWNER-GATE).** Nobody ran this. It is a write on the mail of a live organization, and the new read costs credits. Do it after the release of MIQ-9h, for one account at a time. For `psql`, pass the account with `-v aid=<uuid>`.

1. Wait until the text fill of the account is done. SQL 1 then shows `unfetched` 0, or only mail that the provider lost. The wait of an old mail is over already. So the job reads a reset mail with no text from its file at once, and loses the body again.
2. Run SQL 1. It only reads. Use a role that passes row level security, or bind each tenant.
3. Post the counts on the task, and get the yes of the owner. `reset_upper_bound` × about USD 0.00025 is the cost.
4. Run SQL 2 for one account, and compare the count of rows with `reset_upper_bound`. Run SQL 3 for the mail that was given up.
5. Run `backfill_email_insights.py` with `--max-calls`, or let the sync loop read the mail.

```sql
-- SQL 1, read only.
SELECT a.provider, em.account_id,
 count(*) FILTER (WHERE em.insights_at IS NOT NULL) AS marked,
 count(*) FILTER (WHERE COALESCE(em.body_text,'')=''
   AND lower(COALESCE(em.folder,'')) IN ('inbox','archive')) AS unfetched,
 count(*) FILTER (WHERE em.insights_at IS NOT NULL
   AND COALESCE(em.body_text,'')='') AS marked_no_text,
 count(*) FILTER (WHERE em.has_attachments AND f.n=0) AS no_file_rows,
 count(*) FILTER (WHERE em.insights_at IS NOT NULL
   AND em.has_attachments AND f.n=0) AS marked_no_file_rows,
 count(*) FILTER (WHERE f.late>0) AS late_files,
 count(*) FILTER (WHERE em.insights_at IS NOT NULL AND em.insights_tries=0
   AND em.updated_at>em.insights_at
   AND lower(COALESCE(em.folder,'')) IN ('inbox','archive')
   AND NOT EXISTS (SELECT 1 FROM email_insights i
                   WHERE i.message_id=em.id)) AS reset_upper_bound
FROM email_messages em
JOIN email_accounts a ON a.id=em.account_id
CROSS JOIN LATERAL (SELECT count(*) AS n,
   count(*) FILTER (WHERE ea.created_at>em.insights_at) AS late
   FROM email_attachments ea WHERE ea.message_id=em.id) f
GROUP BY 1,2 ORDER BY 1,2;

-- SQL 2, the reset of ONE account.
UPDATE email_messages em SET insights_at=NULL, insights_busy_since=NULL
WHERE em.account_id=:'aid' AND em.insights_at IS NOT NULL
 AND em.insights_tries=0 AND em.updated_at>em.insights_at
 AND lower(COALESCE(em.folder,'')) IN ('inbox','archive')
 AND NOT EXISTS (SELECT 1 FROM email_insights i WHERE i.message_id=em.id);

-- SQL 3, the mail of ONE account that was given up and has something to read now.
-- First run it as SELECT count(*) with the same FROM and WHERE.
UPDATE email_messages em SET insights_at=NULL, insights_tries=0, insights_busy_since=NULL
WHERE em.account_id=:'aid' AND em.insights_tries>=3
 AND em.updated_at>COALESCE(em.insights_at, '-infinity')
 AND (COALESCE(btrim(em.body_text),'')<>'' OR COALESCE(em.body_html,'')<>'')
 AND lower(COALESCE(em.folder,'')) IN ('inbox','archive')
 AND NOT EXISTS (SELECT 1 FROM email_insights i WHERE i.message_id=em.id);
```

The limits of the reset:

- `updated_at` moves on a read flag too, so the set is too large. That costs calls. It makes no copy of a fact under that mail, because the mail has none.
- A mail whose fact joined the row of another mail has no row. A new answer of the model can then count that order twice. The risk is small.
- It misses a mail that has a fact of its file and a lost body. Count those, and do not reset them. A new read can give the fact of the file another key.
- It misses a mail that nobody changed after the mark, such as one whose sender left `email_newsletters`.
- SQL 2 misses a mail that used its 3 tries. SQL 3 takes it. No column says why a mail failed, so SQL 3 also takes mail that failed with its text there. Such a mail can use 3 tries again, and each try can cost a call.
- SQL 3 misses a mail that lost one source on its last try and kept the facts of the others (MIQ-9l, §5.1). It has a fact, and `gave_up` counts it.
- `late_files` counts mail with a late file, pictures too, so it is an upper bound.

### 5.2 Files of history mail (MIQ-3)

The live mailbox of §1.1 holds about 25,000 PDF files, or 7.7 GB on the mail server. A one-time pass reads them.

**As built (task 5657, 2026-12-22).** The pass is the operator script `scripts/backfill_email_attachment_texts.py`, and not a job. The job worker is serial, so a pass of 14 hours would hold back the other kinds. It writes through the one writer of §5.1, so the caps and the tries are the same. There is no migration.

**What it reads.** It reads all mail that MIQ-2 does not own: history, mail of more than 24 hours, and mail with no date. The newest mail comes first. Sent mail is in.

- It leaves out Junk, Trash, Drafts and a mailbox with the sync off.
- It never reads a `done` or a `skipped` row again. A `failed` row gets one try in a run, and three in all.
- An image is `skipped` with no fetch (Q-MIQ-3).
- A scan gets OCR while `ATTACHMENT_OCR` is on. The run refuses while it is off, unless the operator passes `--without-ocr`.
- Fetching a file is a read of the member's mail, not an automatic act on it.

**The fetch budget.** The pass starts at most 30 fetches a minute, 2 seconds or more apart, and it reads one mailbox at a time. A lock on the box refuses a second run. The limit for a later slice stays at 2 mailboxes at a time for each org. `--max-files` caps the fetches of a run, and a run needs it.

**The sessions.** The pass holds one database session at a time, and none across a fetch or a parse. It waits, with no session open, while the database refuses a connect. ⚠️ It cannot see the pool of the gateway.

**The faults.** A sign-in fault, a rate limit or a busy reader waits 30, 60 and 120 seconds, and the next one ends the mailbox. It writes no row and counts no try.

Any other fault can come from the file or from the mailbox: a 5xx, a timeout or a 403. A file that never reads must not block the older mail, so a proof decides:

- After the fault, the pass leaves that mail for this run and goes on. The file writes no row yet.
- The next file that the provider gives, and no cache, proves that the mailbox answers. So the file that waited is the fault. It gets a `failed` row with one try, and it is final after three runs. When the read of a whole IMAP mail failed, each due file of that mail gets the try.
- After five mails with a fault in a row, and at the end, the pass asks for the proof itself. It reads at most 3 files that it read before, and it writes nothing for them. Then it reads at most 3 due files from any place in the mailbox. These reads use the fetch budget and `--max-files`, so the script refuses a cap below 20.
- With no proof it is an outage. No file gets a row or a try, and the mailbox ends with `faults` and exit 1.

A fault of our database counts no try of a file. A run that met a fault says so in its last line. The operator waits some hours and runs it again, because three runs in one fault of the provider can make a good file final.

**The other ends.** A member who pauses the mailbox ends the pass with `paused` and exit 1. The storage limit ends it, and the pass measures the mailbox at its start and after each 100 stored texts.

**The resume.** Each file has its own commit, so the rows are the state. The next run reads the files that have no final row.

**The Stop of the mail history.** The pass asks before each fetch if the history of the mailbox is cut (`import_window.history_cut_sql`). A cut ends the pass for that mailbox, and at most the file in flight lands. The stored rows stay.

- A cut is a mailbox with history, in the phase `done`, whose `import_since` is not before its `import_reached_at`. The storage limit writes the same columns as a Stop, so it counts as a cut too. Both write one equal value to the two columns (`import_window.cut_start_sql`).
- A removal of older mail after a Stop moves `import_since` up, and the mailbox stays cut. ⚠️ A history that ended at its date, with a removal past `import_reached_at` after it, has the same columns. The pass then leaves the mailbox out, and the operator passes `--after-stop` after a check with the member.
- A history that ended at its date is not a cut, and the pass reads it.
- An extend can end above its date when `EMAIL_SYNC_WINDOW_CHOICE` goes off during the run (EM-T6g, D-EM-83 in `email_app_master_plan.md`). When it read nothing after that, its `import_since` is its `import_reached_at`, so it counts as a cut too.
- A mailbox that was cut before the run is left out, unless the operator passes `--after-stop`.

**The estimate.** `--estimate` gives the files, the bytes, the files with no stored size and the shortest hours. It fetches nothing, and it needs no flag. The 14 hours of §5.7 count the PDF files only. The other files that the reader takes can move the pass to about 21 hours.

**The rate.** Each run prints the files, the bytes and the files a minute of each provider. Nobody measured a live provider yet. The production run does it, in this order:

1. The owner flips `EMAIL_ATTACHMENT_TEXT_ORGS`. The flip has four conditions: the answer to Q-MIQ-1, the MIQ-1 gain, task 6595, and the RELEASE of task 6500.
2. The operator posts the `--estimate` on the task.
3. The operator runs `--max-files 100` for one mailbox of each provider, and posts the rate.
4. The full pass runs between two releases, because a release changes the code under it.

### 5.3 Parts and their vectors (MIQ-4)

One vector for each mail covers the subject and the first 8,000 characters (`email_embeddings.py`). A long mail and a file need parts.

**Table `email_part_vectors`.** One row for each part:

- `organization_id`, `account_id`, `message_id`, and `attachment_id` (null for a part of the body)
- `part_no`, `page_from`, `page_to`, `char_from`, `char_to`
- `content_hash`, `embedding` (1,536 dimensions, the model of the embed door), `embedded_at`.

The row holds no copy of the text. The read cuts the quote from `email_messages.body_text` or from `email_attachment_texts.text`.

**Parts.** About 3,000 characters, with 300 characters of overlap. A part never crosses a page break of a file. MIQ-1 tunes the size. A mail of 8,000 characters or fewer gets no part, because its mail vector covers it.

**The writer.** Phase (f) of the scheduler sweep in `email_embeddings.py` gains a second step for parts. It uses the same three-step shape: read, then the model call with no session, then the write. `scripts/backfill_email_embeddings.py` gains `--parts`.

**The index.** HNSW (`vector_cosine_ops`) on `email_part_vectors.embedding`. A second HNSW index on `email_embeddings.embedding` replaces the ivfflat index of migration 73. The old index drops one release later (R6). Each index is built `CONCURRENTLY` in its migration, as migrations 433 and 635 do. The file has no BEGIN, it drops an INVALID leftover first, and it sets `lock_timeout = '10min'`.

### 5.4 One hybrid read (MIQ-5)

The email search of `routes/email/transport/search.py` and the email source of `gateway/retrieval/sources.py` get one change. They blend three ranks:

1. the full-text rank of `email_messages.fts`
2. the mail vector of `email_embeddings`
3. the best part vector of `email_part_vectors`.

The blend reuses the fusion of `search_company`: `retrieval/company.py` (`by_fusion`) and `kb_index/query.py` (`rrf_scores`), fenced by `test_company_search_fusion_r8.py`. A hit names the mail, the file and the page, and it carries a quote of 300 characters or fewer from the part. `query_inbox` with `everywhere=true` returns the same hits. MIQ-5 closes the mail-file half of KG-12 (task 796), through the existing email source. KG-12 keeps meetings, calendar events and non-mail attachments.

**MIQ-5a comes first (rung 1).** It does the mail-vector half of this read now, with no parts. Today `hybrid` only re-orders the keyword hits, so a mail that does not match all the words is never found. MIQ-5a adds the top vector hits of the member's mailbox to the keyword hits, fused by rank with the same fusion. `query_inbox` and the Email search bar send `hybrid`. A hit that only the meaning found says so.

As built (task 5690): with `EMAIL_SEARCH_MEANING_ORGS` on, `hybrid` stops the 0.5 blend. So the keyword half keeps the windows of FS-2 and the index of FS-5b. Page 1 adds at most 10 hits of the same scope. `total` stays the count of the keyword hits, and `related_count` counts the added hits. A hit that does not match all the words carries `related: true`. A search with a leading `-` gets no hit by meaning, because the hit could hold the word that the member keeps out. A quote and `or` keep the hits by meaning.

`query_inbox` sends `hybrid` only when the flag holds the org and `EMAIL_SEMANTIC_SEARCH_ENABLED` is on. NARROW keeps each keyword hit at its cut, and a related hit takes a free place only. With the flag off, the answer is the one of before.

MIQ-5 later adds the part vectors to the same read.

### 5.5 The re-rank (MIQ-6)

SEM-V7 (task 4987, not built on 2026-12-08) will re-rank the hits of company search with a small model, behind `COMPANY_RERANK_ORGS`. Hits that reach `search_company` get SEM-V7 with no MIQ work. MIQ-6 adds only the call from the Email app search and `query_inbox`. The step reads only hits that the member may open. MIQ-6 builds no model call of its own.

### 5.6 The index job after an import (MIQ-7)

Today a person runs `backfill_email_embeddings.py` by hand after a large import. MIQ-7 replaces that:

- The end of a first sync, and the end of each history extend (HIST-2), puts one job of kind `email.index_mailbox` on `jobs/queue.py`.
- The job runs, in order: the mail vectors, the file text (MIQ-2, MIQ-3) and the parts (MIQ-4). Each step keeps the budgets of R-MIQ-5.
- The "Mail history" banner row of HIST-3 shows the progress: "Indexing older mail: 12,400 of 56,300".
- The scripts stay for a repair.

### 5.7 Cost of §5 for the mailbox of §1.1

Each number is an estimate that its slice measures and writes on its task.

| Item | Estimate |
|---|---|
| File fetch | 7.7 GB from the mail server, about 14 hours at 30 files a minute (the PDF files only) |
| Stored text | about 150 MB, which counts toward the mailbox cap of 2 GB (EM-T6f) |
| Part vectors | about 50 million tokens on the embed door, under USD 2. The embed door draws no customer credit (D19.2) |
| Re-rank | SEM-V7 states its own cost |

---

## 6. Know each customer from mail (MIQ-9 in rung 2, MIQ-8, MIQ-10 and MIQ-11 in rung 3)

### 6.1 A digest of each thread (MIQ-8)

**Table `email_thread_digests`.** One row for each thread of a mailbox:

- `organization_id`, `account_id`, `thread_key`, `last_message_id`, `last_message_at`
- `counterpart_company_id` and `counterpart_key`, copied from `email_thread_counterparts` (MIQ-9, §6.2) when the digest is built
- `gist` (300 characters or fewer)
- `state`: `open`, `waiting_on_us`, `waiting_on_them` or `closed`
- `asks` and `promises` (3 lines or fewer each, each with the id of its mail)
- `fact_ids` (the ids of the facts of the thread, from `email_insights`)
- `model`, `version`, `built_at`.

**The job.** A thread that changes puts one job on the queue. The job waits 10 minutes, so a burst of replies makes one call. It reads the thread with its file text, inside the untrusted frame. It makes one call on the cheap tier, and `llm_cap` counts the call. Code checks that each ask and each promise quotes its mail, as the facts check does (D-EM-41).

**History.** History threads get a digest only when Q-MIQ-2 says yes. Then a one-time pass runs under the same budget throttle as the facts backlog.

**The one store.** TS reads this table when it builds (task 924, the thread summary on screen, board only). It makes no second summary.

**The consumer in search.** CX-7 (`company_context.md` §5.3, slice row in §12) shows the digest as the snippet of the email source.

**Needs.** IMAP threads (task 5648). Without them each IMAP thread is one mail.

### 6.2 The customer of a thread (MIQ-9)

**The counterpart.** It is the outside party of a thread. It is the sender of the first mail, or the first `To` recipient when the member's side wrote first. A mail of colleagues with no outside party does not count, so the next mail of the thread decides.

A Cc or Bcc recipient is never the counterpart. Drafts, junk and trash do not count. A thread whose `From` and `To` name only the member's side is `internal`.

A mail in Sent is always from the member's side, whatever its `From` says. The `From` address of a Sent mail is an alias of the member in THAT thread, and in no other thread. A Sent mail with the member in `To` proves no alias, because it can be a received mail that somebody moved. When two mails have the same time, the Sent row goes first.

The member's side is also each mailbox of the member, the domain of the mailbox and `org_domains`. A free-mail domain is never a part of it. Without that rule, a member on gmail.com loses each customer on gmail.com.

**The row.** Table `email_thread_counterparts` (migration 797) holds one row for each thread of a mailbox:

- `organization_id`, `account_id` and `thread_key`, which is `thread_id`, or the id of a mail with no thread
- `basis_message_id`, the mail that named the counterpart. The row goes with that mail (R-MIQ-3)
- `counterpart_company_id` (nullable), the `crm_companies` row. It is the graph node `company:<id>`, a pointer (D128)
- `counterpart_key`, the domain of the counterpart. For a domain of `CONSUMER_DOMAINS` it is the full address, so two strangers on one free-mail host stay two parties. It is NULL for an internal thread
- `outcome`: `contact`, `domain`, `connection`, `ambiguous`, `none` or `internal`
- `resolved_at`, the time of the last change.

⚠️ **MIQ-9 makes no entity.** It never calls `ensure_entity`. A `kb_entities` row that only mail made tells other members that private mail exists (KG-31b, D236.2). A read joins `kb_entities` on (`ref_table`, `ref_id`) when a row exists. MIQ-9 writes no `kb_links` row.

**The resolve.** The SQL is in `kb_entities/graph.py`. It reads live EXTRACTED edges only, and it stops at the first step that answers:

1. **`contact`.** A CRM contact holds the counterpart address, and the `participant` edge of the basis mail names it. Its `contact_company` edge names the company that `crm_contacts.company_id` holds today. When the contact exists and an edge does not, the resolve stops with `none`. That covers an edge that a manager removed, and mail that the sweep has not read yet.
2. **`domain`.** Exactly one CRM company has a website on the domain of the counterpart, by the one-company host rule of KG-5. For a mail from outside, the `domain_company` edge must hold too. For a mail of the member's side, the rule reads the domain of the recipient. It then never names a company whose `domain_company` edge a manager removed in this mailbox.
3. **`connection`.** The contact has no company. A Zoho Books customer (KG-20) names both the contact and one company with a `books_customer` edge.

**AMBIGUOUS stops the resolve.** Two or more `people` or `crm_contacts` rows with one address give `ambiguous`, with no company. It never falls through to the domain. A pick of the name match (KG-22a) stays AMBIGUOUS, so it never links. A confirm of KG-23a makes the edge EXTRACTED, so the thread links on the next pass (D128.5).

**The job.** `email.thread_counterparts` on `jobs/queue.py`, one job for each mailbox and night, from 22:00 UTC. The sweep of the graph runs at 20:00 and KG-20 at 21:00. The job resolves the whole mailbox in one statement. It writes only the rows that change, and it deletes the row of a thread that is gone.

So a new edge, a removed edge, a CRM merge and a re-thread need no event. A new mail links the next night.

The Recycle bin of the CRM never holds a thread, because an admin reads the bin. After a restore of a company, the next sweep and the next job link its threads again (`REBUILT_LINKS` in `routes/crm/recycle.py`).

**The share.** The linked threads divided by the threads that are not `internal`. `scripts/mail_counterpart_share.py` prints it, and it writes nothing. It also prints the count of `internal` threads, so a jump in that count is visible. ⚠️ The production number comes from that script BEFORE the flip, because the dark job writes no row.

**What v1 does not link.** A customer that exists only in Zoho Books has no CRM company, so its threads do not link. A WS-CT contact (`email_contacts`) names no company, so it is not a step.

A colleague on free mail, with no connected mailbox, who writes first becomes the outside party of that thread.

Two limits come from the rule for one thread. A received mail that somebody filed in Sent, under an alias or a list, can leave that one thread with no customer, or with another outside party of that thread. A meeting invite that the member forwards can do the same. An alias that only the Sent mail of another thread shows is not known here, so it can be the outside party.

When the member sends from such an alias with the own mailbox in To, and the inbox copy has an earlier time than the Sent row, the alias can be the outside party of that thread. Put a second domain of the company in `org_domains`.

MIQ-9 is rung 2, so it does not wait for the digests of MIQ-8. MIQ-8, MIQ-9b and MIQ-10 read this table.

**Needs.** The sweep writes the edges, so `GRAPH_SWEEP_ORGS` and `JOB_QUEUE` must be on. Only step 3 needs `GRAPH_CONNECTION_ORGS`. With it off, steps 1 and 2 work.

**The facts (MIQ-9b).** The read of the facts joins `email_insights.message_id` to its mail and its thread row. No column goes on `email_insights`.

With the flag on for the org, `GET /email/insights` changes in two ways:

- The filter `counterpart` also matches the name of the CRM company of the thread. So the totals of a customer hold each fact of its threads.
- Each row gains `customer`, as `{id, name}`, or null.

⚠️ **Two checks bind this read.** Row level security on `email_thread_counterparts` binds the organization only. So the join also binds the mailbox of the fact, which the owner scope let in. A company counts only when `visibility.open_refs` opens it for the member. A member with no CRM access gets no name and no match by the name, because a match alone shows that the link exists.

**A check that failed is not a refusal.** The filter calls `open_refs` with `strict=True`, so a database fault raises. The route then answers 503 for a busy database, and never a total that is too low. Only the `customer` of a row reads null after a fault, because no total reads it.

**A filter that is too wide.** Only a company with a fact in the request goes to the CRM check. A name that matches more than 500 of them gets a 422 that asks for a longer name. The list is never cut, because a cut gives a wrong total. A member with no CRM access never sees that refusal.

**What the totals hold today.** The extractor writes finance facts only, and it skips the Sent folder (`insights_job.py`). So it writes no quote and no order now. The read includes them, the member's own sent quotes too, when the extractor writes them.

**The period (MIQ-9c).** `since` and `until` filter by the date of the mail that holds the fact, `email_messages.received_at`. They have the form `YYYY-MM-DD`, and `until` includes its day. One of them alone leaves the other end open. A fact has no document date of its own. The due date and the time of the import never stand in for the mail date.

The days are days of the member. The zone is the one of the "Now" line of the chat: `resolve_zone` of `user_settings.timezone` and then `people.timezone`. A member with no zone reads Asia/Kolkata. The route and the line use the same two columns and the same rule, for a member with an `app_user` row. Without that row, the line skips `people.timezone`, and the route still reads it.

A failed read of the zone is an error, and never a total in a default zone. The answer names the period and the zone. `window` still filters by the due date, in UTC.

⚠️ **Fold first, then filter.** The read folds the mailboxes as it does with no dates. Then it keeps the surviving row when the date of its own mail is in the period. The search for the customers never reads the dates. So a fact counts in one period at most.

A mail with no date is in no period. The answer gives the count of those facts as `undated`. The count follows the rule of the rows and of `total_count`, not the rule of the totals. So a dismissed fact counts in it, and it adds to no total. The facts of the periods and the undated facts add up to the facts of all dates.

**Ordered again, or sent again (MIQ-9e, D-EM-77).** This rule is for a fact with an amount and no number. Two such facts are EQUAL when they have the same type, amount, currency and sender in one mailbox. Each stored row is one group, and the first mail of the group owns it. An equal fact joins the first group that matches, in this order:

1. The same mail. So a second read makes no second row.
2. The same thread.
3. The two mails are at most 21 days apart, with the nearest first. Exactly 21 days is one fact.
4. One of the two mails has no date.

With no match, the fact is a new order, and it opens a new group. The key of that group ends with a hash of the Message-ID. With no Message-ID it ends with the UTC date of the mail, and with no date with the id of the mail. A row of before keeps its key, and it still takes its reminders.

**A number and the fact with none.** An order with its number in a PDF, and a chase that repeats the amount alone, is one order. So a fact with a number and an equal fact with none are one row in these two cases:

- **One mail (F1).** The two facts come from two sources: the body and a file, or two files.
- **One real thread.** The two facts come from two mails. The source does not matter, so a body and a body join, because a chase is body text. An empty thread id is no thread.

**The number can keep its row in another mail (MIQ-9j, task 6631).** Somebody sends PO-77 again in a new thread, with "PO for INR 5,000" in the text. PO-77 has its row in the first mail, so the second mail gets no row for it. The equal text of the second mail then gets no row either, because the two are one order. This is a rule for one mail only, and only while the number has its row in ANOTHER mail. A number with its row in this mail follows the rule of MIQ-9e above, with no change:

- **The number came first.** The job tells each later write of the mail which numbers the earlier writes stored. An equal fact with no number from another source gets no row.
- **The number comes later.** It removes the equal, open facts with no number of the other sources of its mail. A file that comes in a later run does the same.
- **Nothing goes without its number.** The two are in one transaction (MIQ-9l, §5.1). When the write of the number fails on the last try, the fact of the text stays. This holds also when the number has its row in an earlier mail. That order then counts twice.
- **The stored row must hold the order.** At a free-mail host it must come from the same address, because the key of a number holds the domain only. PO-1 of two people there is one key, and the text of the second one is the only trace of that order.
- **Money that moved is another case.** The number of a `payment_confirmation` or a `credit_note` can name the invoice, not the payment or the credit. So a number whose row is in another mail does not take the text of a payment or a credit. A customer pays INV-9 in three equal parts, in three threads and more than 21 days apart, and each mail has an advice with the number and a text with none. The three parts count as three, and three equal refunds do too. In one mail, the advice still takes the text. A `payment_request` asks for one debt, so it follows the rule of the orders. An invoice, a PO and a quote follow it too. ⚠️ An invoice can give the number of the PO and not its own. The limits below hold that case.
- A row that the member marked stays. The order counts in the period of the mail that the job read first. When the member dismissed the row of the first mail, the second mail adds nothing.

These steps go before steps 1 to 4 above. **The fact with the number always stays**, at each confidence and in each order of the writes. "We order for INR 5,000" and then the PO in the same thread is one row, with the number of the PO.

A clearer fact never takes the place of a number, because the number is the only proof that two equal orders are two. Two monthly mails in one thread, each with a body and a badly read scan, are two rows.

⚠️ **The cost.** A fact of confidence 0.3 can show a wrong due date, and the clear date of the body is lost. A bad scan (OCR) gets 0.3, and so does a digital file over 20,000 characters today. The row says "check this", and the total says how many facts need a check. A scan that reads ANOTHER figure than the text of its mail is in doubt, and none of these rules touches it (MIQ-9k, §5.1).

These cases stay apart:

- Two facts with two different numbers, after the form (MIQ-9o, below), also in one thread. A reminder with no number then joins one of the two, and makes no third row.
- One source of one mail that gives the fact with and without a number, in the first mail of the number. They stay two when another source repeats that number later, because the row names the first source.
- Two mails in two threads, also inside 21 days.
- A fact with no number that the member marked as done or dismissed, and then a number. No later mail removes a row with a mark.

**Two forms of one number (MIQ-9o, task 6790, D-EM-79).** A mail says "PO 77", and its PDF says "PO-77". The prompt asks for the number as the mail wrote it. So the two facts had two keys, and INR 5,000 counted as INR 10,000. Now the write compares the FORM of the two numbers. `insights_store.number_form` is the one rule.

1. Write each digit as 0 to 9, and each letter in lower case.
2. Split the number into runs of digits and runs of letters. Each other character goes, and it stays a border. A letter beside a digit is a border too.
3. Remove the zeros at the start of each run of digits. ⚠️ Only in one mail or in one real thread. In two mails of two threads the zeros stay. An empty thread id is no thread.
4. Remove a label at the start, only while a digit is behind it. Each type loses "no", "nr", "num", "number" and "ref". A PO also loses "po", "p.o.", "pono", "purchase order" and "order". An invoice, a request and a payment also lose "inv", "invno", "invoice", "tax invoice" and "bill". A credit note also loses "cn", "credit note" and "credit memo".
5. Join the runs with one space.

A number with no digit, such as "verbal", has no form. The code compares its text, as before. The code stores no form, and the answer shows the number as the mail wrote it.

This table is for a PO:

| Number | Form | Against PO-77 |
|---|---|---|
| PO77, PO 77, PO/77, P.O. 77, PO No. 77, #77, 77, № 77 | `77` | One order |
| 0077, PO-0077 | `77` in one mail or one thread, and `0077` in two threads | One order in one mail or one thread. Two in two threads |
| ٧٧, ７７ | `77` | One order |
| INV-77, SO-77, WO-77 | `inv 77`, `so 77`, `wo 77` | Two. The label is not the one of the type |
| PO-77A, PO-77/1, PO-77 Rev 1 | `77 a`, `77 1`, `77 rev 1` | Two. A part can be a real order |
| PO-77 dt 12.12.2026 | `77 dt 12 12 2026` | Two. The date can be the only proof of a second order |
| SRT/PO/77, РО-77 (Cyrillic) | `srt po 77`, `ро 77` | Two |
| PO/2026/7, PO/2026-7 | `2026 7` | One order between the two. PO/2026/07 joins them in one mail or one thread only |
| PO/20267, PO-77² | `20267`, `77 2` | Two. A border never goes |

- ⚠️ **A form alone never joins two orders.** The type, the amount, the currency and the mailbox must be equal too. The sender must be of the same company, or the same address at a free-mail host.
- ⚠️ **Two vendors behind one sender.** A colleague forwards INV-001 of vendor A, and later INV-1 of vendor B, with one amount. The sender has one domain. In two threads the zeros prove the second order, so the two stay two. MIQ-9p, below, gives another proof.
- **Two forms in one source** are one fact. The one with a due date stays. Then the one with more of the direction and the counterpart stays, and else the first. It stays as one whole fact with its own quote. The other one gets no write, because a write of the same source replaces each field of the row.
- ⚠️ **Money that moved.** Another form of the number joins a `payment_confirmation` or a `credit_note` only inside ONE mail. Two mails with "INV-9" and "INV 9" can be two equal parts of one invoice. The same spelling in two mails counts once, as before.
- **The key does not change.** The write looks for a stored row of the same order, under the lock of the mailbox. A match keeps its row, its key, its quote and its mark. With no match, the new row gets the key of before. So a row of before takes a new form. A row with a number alone never adds to the fold of All inboxes, compared with the exact keys. A chase with no number can ("Wrong counts that stay").
- **Which row.** First a row of the same company. In these, first the row of this source, so a new read keeps it. A row that the member dismissed goes last. Then the oldest. A row of ANOTHER person at a free-mail host is used only when the spelling is equal, as before.
- The other rules of this section use the row that the write found. So "PO-77" in a second mail also takes the equal text of that mail.
- **The cost** is one read for each fact with a number and an amount. SQL first compares the digits 1 to 9 of the two numbers. So one amount that comes 10,000 times does not make the read slow.

**The vendor of a forward (MIQ-9p, tasks 6793 and 6571, D-EM-80).** The rules above read the sender as the vendor. For a mail that a colleague forwards, that is wrong in two ways. A colleague forwards two vendors with one amount, and the second order gets no row, with no trace. A vendor sends INV-1, and a colleague forwards it too, and the total counts it twice.

**Who is the vendor.** The code calls no model for this. A person at an OWN domain is a colleague. The own domains are the domain of the mailbox and `org_domains`, with no free-mail host. For each other sender, the vendor is the sender. For a colleague, the code reads the headers in the first 8,000 characters of the stored text (`quoting.quoted_senders`):

- A "From:" line counts when "Sent", "Date", "To", "Subject" or "Cc" starts one of the next 4 lines. ">", "*" and spaces can stand before each one.
- A line that ends with "wrote:" counts too, also when the mail client broke it into two or three lines.
- The code leaves out the own domains and the address of the mailbox. With exactly ONE outside party left, that party is the vendor.
- With none, or with two, the vendor is NOT KNOWN. One header that names a person and no address makes it not known too, because that person can be the second vendor.

A party is a domain, or the address at a free-mail host. "Vendor" is a short word here. For an order that a customer sent, the party is the customer.

**The rule.** Two mails are compared, never two sources of one mail.

1. **Two orders need TWO proofs.** The two parties are known and they differ. The two facts also name a counterpart, and the names do not agree. Then the two facts never join. This holds with a number and with none, and for each type.
2. **One order needs an equal party.** The type, the form of the number, the amount and the currency are equal, and the two parties are known and equal. Then the two facts join, whatever the two senders are. Two facts that name two different companies do not join. Two facts with another direction do not join, because our PO-77 to a company and the PO-77 of that company to us are two orders.
3. ⚠️ **Rule 2 is never for a `payment_confirmation` or a `credit_note`.** A second equal part must not go.
4. **Each other case** is as before. With one proof missing, nothing changes.

**Two names agree** when all the words of one are in the other. The code first removes the legal words, such as "Pvt", "Ltd", "LLP", "Inc", "GmbH" and "M/s". With no word left, a name is missing.

| One name | The other name | Agree |
|---|---|---|
| Acme | Acme Pvt Ltd | Yes |
| Tata | Tata Steel | Yes. A short name of one company is much more usual than two vendors with one number and one amount. So nothing changes for such a pair |
| Sharma Traders | Sharma Steel | No. One common word is no proof |
| Pvt Ltd | Acme | One name is missing, so there is no proof |

| Case | Before | Now |
|---|---|---|
| Vendor A and vendor B, INV-1, one amount, forwarded by one or two colleagues | 1 | 2 |
| The same with "INV-1" and "1" in two threads | 1 | 2 |
| Two vendors, one colleague, one amount and no number, at most 21 days apart | 1 | 2 |
| One invoice that two colleagues forward | 1 | 1 |
| Vendor A sends INV-1, and a colleague forwards it, in each order | 2 | 1 |
| A payment that the vendor sends and a colleague forwards | 2 | 2 |
| A forward with no header that the code can read | As before | As before |

- **The key.** A new key comes only on a proven collision. When rule 1 proves that the row of the exact key is of another party, the new row gets the exact key, "|" and a hash of its party. The hash needs only the party, so a new version and a second mailbox make the same one. No old key changes. A fact with no number has the key of its new group. Two mails of one day with no Message-ID have one such key, so the same rule holds there.
- ⚠️ **What a number removes.** A new number takes the equal facts with no number of its thread, as in MIQ-9e. For a mail of a colleague, it never takes a fact that is proven to be of another vendor. When two of those facts are proven to be of two vendors, it takes only the ones of its own known vendor. It takes no fact above the limit of 20 texts. A number that had its row before this write takes no fact of another mail, when a colleague sent one of the two mails. That row took each such fact when it came, and each later one joined it. So a fact that is still there is an order of another vendor, and this mail can have no header that says so. One source that gives a number two times gives one fact, so its second fact does not count as a row from before.
- ⚠️ **The party is private and it is no proof of identity.** A sender can write any text. So the code only compares two rows with it. It is in no log, in no answer, not in `counterpart_email` and in no CRM link. The key holds a hash of it and not the address. The colleague stays the sender of the row.
- **The cost.** A mail of an outside sender sends the same number of statements as before. It reads one text more only when a colleague has a row of the same order. A mail of a colleague reads its own text, and the texts of at most 20 rows that match. All the reads are bound to the mailbox. On the scratch database, with 10,000 rows of one amount, one fact of a colleague takes 35 to 42 ms, and 25 ms before. One fact of an outside sender takes 21 to 30 ms, and 22 to 25 ms before.

⚠️ **A new version can remove a mark.** A new version of the extractor can read the same source in another way. It can read a number that the old version missed, read another amount, or give no fact at all. `_DELETE_OLDER_SQL` then removes the old row of that source, also when the member marked it. The mark goes with it.

The code did this before MIQ-9e too, and only one version exists today. Task 6718 owns the repair, before the first version bump and before the first code that writes `state`. No product code writes it today.

**Which replies join.** Take a fact with a number and one with none. The sender rule between them is the domain of the sender, as in the key of a fact with a number. So a reply of a colleague at the same company joins. At a free-mail host only the same address joins.

A free-mail host that `CONSUMER_DOMAINS` gets later changes only the facts written after it. Facts that joined before stay joined until a new read of the mail.

Between two facts with no number, only the same address joins, also in one thread. So a colleague who chases an order with no number makes a second row. A reply from the other side has another domain, so it does not join. Mail that the member sent is not read at all.

The row that stays is one whole fact: its quote, title, direction, due date and confidence. No field of the other fact moves over, because the quote of the row does not hold it (D-EM-41). So a due date that only the body gives is lost when the PDF gives the number. The counts `kept` and `deleted` of the write log show the join.

⚠️ The date moves too. When the PO of January takes the fact of December, the order counts in January. A period of December then no longer holds it.

**The window does not slide.** A fact that joins a group leaves no trace. So the code can compare a mail only with the mail of the stored row. Take three equal facts on day 0, 15 and 30, each in its own thread:

| Order of the writes | Rows | Why |
|---|---|---|
| 0, 15, 30 | 2 | Day 15 joins day 0. Day 30 is 30 days from day 0 |
| 0, 30, 15 | 2 | Day 15 joins one of the two |
| 30, 0, 15 | 2 | The same |
| 30, 15, 0 | 2 | Day 15 joins day 30. Day 0 is 30 days from day 30 |
| 15, 0, 30 | 1 | Both join day 15 |
| 15, 30, 0 | 1 | Both join day 15 |

With no trace, no rule gives one number for all six orders. A window that slides joins each weekly order of a year into one, so the fixed window is the choice.

Four facts limit the effect of the order, for mails in separate threads:

- Two facts give one answer in each order.
- Facts that are each more than 21 days apart always count one by one.
- The order by date gives the highest count. No other order counts an order twice for this reason.
- The backlog runs with the oldest first, after the mail of the last 24 hours. One full run then gives the count of the order by date.

A mailbox that starts on day 15 reads day 15 first, then day 0, then day 30 when it arrives. It gives 1 row, so its count can be one too low.

**Acceptance of MIQ-9e.**

1. Two equal orders with no number, in two threads and 30 days apart, are 2 rows. Each period counts its own.
2. A reminder in a new thread after 10 days joins. A reply in the thread after 60 days joins.
3. A gap of 21 days is one fact, and 21 days and 1 second is two.
4. A second read, and a read with a newer version that gives the same facts, make no new row. Each row keeps its `state`.
5. The two orders in two pooled mailboxes, with the same Message-IDs, count as 2 in All inboxes.
6. The order of the writes does not change points 1 and 5. The table above holds for three facts.
7. A row with an old key takes its reminder and keeps its key. An order after 30 days gets its own row.
8. A body with no number and a file with a number are 1 row in one mail. The same holds for two mails of one thread, in each order. The row with the number stays. In two threads they are 2 rows.
9. Two equal facts of one source of one mail, with and without a number, stay 2 rows.
10. A mail with no date gives 1 row.
11. A fact of another mailbox, or of another organization, never matches.
12. Each fact with a number has the key of before.

**Acceptance of MIQ-9j.**

1. PO-77 as a PDF, and then again in a new thread with "PO for INR 5,000", is 1 row. This holds for a file with words, for a scan, and for the number in the body.
2. Two different amounts are 2 rows. Another type, currency, mail or mailbox never matches.
3. One source that gives the order with and without a number keeps both, when no other source of the mail gives an equal number. In the first mail of the number it also keeps both when a later write of the mail repeats the number.
4. A stored fact of the body, and a later write of the file alone, give 1 row.
5. When the write of the number fails on the last try, the fact of the text stays. This holds up to the end of its savepoint (MIQ-9l).
6. A second read, also with a newer version, makes no new row. A mark of the member stays.
7. Two people at a free-mail host with one number and one amount keep 2 rows.
8. One mailbox has one writer at a time. A write waits for the lock before it looks for a number or removes a fact.
9. Three equal parts of one invoice, in three threads and 30 days apart, are 3 payments. Three equal credits of one invoice are 3 credits. This holds with the advice first, with the text first, and with a file that comes late.
10. `query_insights` says that a number that comes again counts once, and what differs for a payment or a credit.
11. Random mails, some of them sent again, give the rows of a simple model. No order with a number is lost, and no order of another amount is lost.

**Acceptance of MIQ-9o.**

1. "PO 77" in the text and "PO-77" in the PDF of one mail, both INR 5,000, give 5,000. The same holds for "77", in each order of the writes.
2. The text of one mail gives a number. The PDF of a later mail in a new thread gives it too. The order has 1 row. The equal text of the later mail gets no row.
3. Each row of the table gives its form. The form of a form is the same form, and no text raises.
4. Another amount, type, currency, company or mailbox makes a second row.
5. "PO 1" and "PO-1" of two people at a free-mail host keep 2 rows. The next "PO-1" of the second person joins the second row.
6. "INV-9" and "INV 9" in two mails are 2 payments, and in one mail 1. The same holds for a credit.
7. A row of before keeps its key, its `state`, its quote and its mail. A new row has the key of before.
8. Two pooled mailboxes, one read before and one after, count an equal number once.
9. A second read, also with a newer version and another form, makes no new row. A marked row of the source stays, and an open row never gives its place to a dismissed one.
10. Two writers with two forms at one time make 1 row.
11. "PO 77" for 5,000 in the text and "PO-77" for 6,000 in a scan is in doubt. With 5,000 it is not. A scan with another form of a clear order of another mail is a repeat.
12. A body gives 5,000 with no number. One scan gives PO-77 for 5,000, and one gives "PO 77" for 6,000. The total is 5,000, and the answer names the 6,000. Two payments are not in doubt. With no text, no scan is.
13. "0077" and "77" are two orders in two threads, and INV-001 and "1" too. An empty thread id is no thread. In one mail and in one thread they are 1 row.
14. One body gives "INV-77" with a due date, and "77" with none. The row keeps the due date and the direction.

**Acceptance of MIQ-9p.**

1. Two vendors with one number and one amount, forwarded by one or two colleagues, are 2 rows. This holds in each order, with a PDF or a body, and for "INV-1" and "1". The key of the first row does not change.
2. The text of vendor B with no number adds no third row.
3. One invoice that two colleagues forward is 1 row. "Acme" and "Acme Pvt Ltd" are 1 row too, also when the headers differ.
4. The vendor sends INV-1 and a colleague forwards it, in each order, with a body that has the amount alone. That is 1 row.
5. One proof alone changes nothing: no header, two vendors in the headers, a header with no address, no name, or equal names.
6. Two vendors with no number, at most 21 days apart or in one thread, are 2 rows in each order. One vendor is 1 row.
7. A payment or a credit that the vendor sends and a colleague forwards stays 2 rows.
8. A second read, a third forward of vendor B, and a new version with a mark keep the 2 rows and the mark.
9. A sender outside the own domains with the same header changes nothing. A mailbox at a free-mail host with no `org_domains` changes nothing too.
10. The table of the headers holds. Random text never raises, and 500,000 characters read in time.
11. The table of the names holds.
12. Two vendors through the real job give both amounts in the total. `counterpart_email` is still the colleague.
13. One forward in two pooled mailboxes counts once, also when one row is of before the release.
14. Random mails with headers and two vendors lose no order.
15. Our PO-77 to a company and the PO-77 of that company to us are 2 rows. Two facts that name two companies never join by rule 2.
16. No log, no answer and no key holds the party. No read of a text leaves the mailbox.
17. INV-1 of vendor A and a plain bill of vendor B are in one thread. The number comes again: from vendor A itself, from a colleague with no header or with both headers, or in a second read with no name. The 2 rows stay.
18. Two plain bills of two vendors are in one thread, and a number comes with no known vendor. It removes none of them.
19. A plain bill of a colleague is stored, and then one mail in that thread gives INV-1 two times: in one source, with two spellings, or in the text and in the PDF. One row stays.

**Wrong counts that stay.**

- Too high: a reminder with no number in a new thread, more than 21 days after the first mail of its group.
- Too high: a reminder with no number in ANOTHER thread than the fact with the number, also inside 21 days.
- Too high: a reply from the other side of the thread that repeats the amount alone, when the job reads it. Its domain is another one.
- Too high: a colleague of the sender chases an order with no number. The two addresses differ, so the order has 2 rows.
- Too high: the member marked a fact with no number as done, and then its PO comes in the thread. The mark stays, so the order has 2 rows.
- Too high: a chase with no number in the thread of a PO that came AGAIN. The number keeps its row in the first thread, so the chase finds no number there and makes a second row.
- Too high: the text of a mail gives another amount or type than its file, such as the amount before tax. The two facts are not equal, so the order has 2 rows. The same is true for the first mail of the order. When the file is a scan, §5.1 can put it in doubt.
- Too high: one person at a free-mail host sends a PO again from another address, with its amount in the text.
- Too high: a receipt or a credit note that comes again in a new thread, with its number in a file and its amount in the text. It looks like a second equal part, so it counts twice, as before.
- Too high: the number has its row in an earlier mail, and the write of the number in the second mail fails 3 times. The equal text of the second mail keeps its row, because a failed write proves nothing. The order counts twice, and the second mail is in `gave_up`.
- Too high: a second row that the job stored before MIQ-9j. It stays until a new read of its mail.
- Too high: two pooled mailboxes that hold one order and its reminder, when each mailbox read another of the two mails first. The two groups then have two keys. The same is true for a row with an old key in one mailbox and a new key in the other.
- Too high or right, by the order of the writes. A reminder in another thread joined a fact with no number, and later a number took that fact. A second read of the reminder then makes its own row, as if the number had come first.
- Too high: a clear body joined an equal fact of another thread, so it has no row. The PDF with the number of the same mail then makes its own row.
- Too low: one order with no number and another order with a number, in one thread and with the same amount. They are 1 row in each order of the mails.
- ⚠️ Too low (MIQ-9j): one mail sends PO-77 again and also places a NEW order with no number and the same amount. The number and the new order come from two sources, so the new order gets no row. With the number in one source and the new order in the other, the first mail of PO-77 had this limit before.
- ⚠️ Too low (MIQ-9j): one PDF gives PO-77 and a second order with no number and the same amount, and the body says "PO-77, INR 5,000". When PO-77 has its row in an EARLIER mail, the number of the body takes the second order of the PDF. So a really new second order is lost there. The first mail of PO-77 keeps both.
- Too low: the same two facts in a scan, after a body that gives the number. The number of the body comes first, so it takes the second fact of the scan, as before MIQ-9j.
- ⚠️ Too low (MIQ-9j): a standing PO. The customer orders each month with the same number and the same amount. Each month is the same fact, so all the months count once, in the period of the mail that the job read first. Each other month or year shows zero. The job reads the mail of the last 24 hours before the backlog, so on a new mailbox the earlier months can show zero. Before, the text of a month in a new thread made its own row, when the last such row was more than 21 days old.
- ⚠️ Too low (MIQ-9j): the job read a wrong number, such as a customer code, a quote number, or the PO number on an invoice, that two orders share. With the same amount, the two count once. So equal monthly invoices on one PO count once, when the text of each mail has no number.
- ⚠️ Too low (MIQ-9j): an invoicing service sends INV-000001 for many vendors from one address. Two vendors with the same number and the same amount count once, because the key does not hold the vendor. MIQ-9p does not help, because that sender is no colleague.
- Too low (MIQ-9j): a request for each equal part of one invoice, with the number of the invoice in each mail. The requests count once.
- Too low: equal payments or credits of one invoice, when each mail gives only the number, or when the mails are in one thread. They count once, as before. When the texts are at most 21 days apart, they join too.
- Too low (MIQ-9j): the first mail of PO-77 loses its row, and the second mail left no trace. The removal of older mail by date does this. So does a new version that no longer reads the number in the first mail. Only a new read of the second mail brings the order back.
- Too low: the removal of older mail from Metorite by date takes the mail of the PO, after its number took the fact with none. The PO is before the cut, so its row goes with it. A later chase is still there, but its fact left no trace. A normal delete does not do this. It moves the mail to the trash, and the fact still counts.
- Too low: equal orders at most 21 days apart, or in one thread. A weekly order with no number counts about once in four weeks.
- Too low: equal facts that the job read before MIQ-9e. They left no trace, so only a new read of the mail finds them.
- Too high (MIQ-9o): each "Two" of the table of forms that is really one order. A short year, a date, a revision and a prefix of the buyer are examples.
- Too high (MIQ-9o): a double that the job stored before. No read repairs it. Two pooled mailboxes that each hold another form count two as well.
- Too high (MIQ-9o): a receipt that comes again in a new mail with another form of its number.
- ⚠️ Too low (MIQ-9o): one company has two series, such as INV-7 and BILL-7, or PO-77 and Order 77. With one amount, the two orders count once.
- Too low (MIQ-9o): two orders in one mail or one thread that differ only in their zeros, such as A00B1 and A0B1.
- ⚠️ Too low (MIQ-9o): two vendors in ONE mail, with one amount and one form. "INV-001" of one vendor and "1" of the other count once. In two mails of one thread they count once when a proof of MIQ-9p is missing.
- ⚠️ Too low (MIQ-9p): two vendors behind a colleague with one amount, when one of the two proofs is missing. Examples are a new mail with only the PDF, a header with no address, and a header in another language. A mail stored as HTML only and a header after 8,000 characters are two more. A fact with no name, two facts that name our own company, and names such as "Tata" and "Tata Steel" are more. A fact with no name stays one also when only a repeat of the fact gives the name. Task 6718 holds the repair.
- ⚠️ Too low (MIQ-9p): a shared address of our own company, such as a group "accounts@", that sends the mail of a vendor on with the own domain as its sender. The text then holds no header, so two vendors behind it with one amount count once, as before.
- ⚠️ Too low (MIQ-9p): two vendors in one mail, or in the headers of one mail. The vendor is then not known.
- ⚠️ Too low (MIQ-9p, task 6718): a new version of the extractor reads a plain bill again and gives no name. The bill can then join the number of another vendor in its thread, and its own row goes. **Check this before the next version bump.** Only one version exists today.
- ⚠️ Too low (MIQ-9p): more than 20 stored facts match a new fact. The code reads 20 texts, so the new fact can join a row whose text it did not read, and it gets no row.
- ⚠️ Too low (MIQ-9p): a colleague quotes an old mail of vendor A and attaches a new bill of vendor B with no header of B. The headers then name A only. When the bill also gives no name, and vendor A sent the same number, amount and direction, the bill of B gets no row.
- Too low (MIQ-9p): one company with one domain and two units that each send INV-1 for one amount. One unit sends it to the member, and a colleague forwards the other one. The two now count once. Two such mails from the company itself did before too.
- Too low (MIQ-9p): the member dismissed the invoice of the vendor, and a colleague forwards it. It joins the dismissed row, as an equal mail of the vendor did before. The same is true when the member dismissed the forward, and the vendor then sends the invoice.
- ⚠️ Too low (MIQ-9p): an invoicing service sends INV-1 of vendor A to the member, and a colleague forwards INV-1 of vendor B from the same service. With one amount and with no name in one of the two bills, the two count once. Before, they counted as two.
- ⚠️ Too low (MIQ-9p): the outer header is one that the code cannot read, such as "Von: B", and an inner one is "From: A". The code then reads vendor A. With no name in the bill of B, the bill joins an equal invoice of A.
- Too low (MIQ-9p): a standing PO that comes from the customer and also through a colleague. Its months now join across the two senders too.
- Too low (MIQ-9p): the orders that were lost before stay lost. Only a second read of the mail brings them back. That reset is OWNER-GATE, and it costs credits.
- ⚠️ Too high (MIQ-9p, task 6571): a forward by a person OUTSIDE the own domains, such as an accountant or a second company. The code reads no header of such a mail, so the invoice counts twice. Put a second company domain in `org_domains`.
- Too high (MIQ-9p): the vendor sends an invoice with no number, and a colleague forwards it.
- Too high (MIQ-9p): the vendor sends an invoice and a colleague forwards it, but the forward has no readable header, names another company, or has another direction. When the code is not sure, it shows the double.
- Too high (MIQ-9p): one invoice with two outside parties in its two headers, and two names that share too few words.
- Too high (MIQ-9p): the two names of one company that share too few words, such as "A.B. Traders" and "AB Traders", or "L&T" and "Larsen & Toubro". A split still needs two known vendors that differ.
- Too high (MIQ-9p): two plain bills of two vendors in one thread, and then the number of one of them in a mail with no known vendor. The number removes none of them, also when the number comes again.
- Too high (MIQ-9p): a fact with no number of a colleague that was stored before MIQ-9e beside its number. A second read of the number no longer removes it.
- Too high (MIQ-9p): the doubles that are stored today. A merge of rows is a production data write.
- Too high (MIQ-9p): the mail of the vendor in one pooled mailbox, and the forward in another one. As before.
- Too high (MIQ-9p): two pooled mailboxes that each read the forwards of two vendors in another order. The fold gives 3 for 2 orders. Both mailboxes must hold both forwards, so this is very rare.
- Too high (MIQ-9p): one invoice in two mailboxes of one owner. One mailbox read the mail of the vendor first, and the other one read the forward first. The two rows have two keys, so the invoice counts twice.
- Too high (MIQ-9p): a chase of a colleague with the amount alone, in the thread of a forward that joined the row of the vendor. The forward left no trace in its thread.
- Too high (MIQ-9p): a colleague writes the amount alone after the direct invoice of the vendor came. The fact of the colleague makes a second row.
- Dark (MIQ-9p): two scans in doubt of two vendors, with one number and one amount. They make one key, so the answer names one of them.
- Dark (MIQ-9o): a mail gives INV-001 for 5,000, and a scan in it gives INV-1 for 6,000. The scan is in doubt. When it is a real second order, it is outside the total, and the answer names it.
- Too low (MIQ-9o): two orders that differ only in a symbol, such as "PO-77*" and "PO-77", with one company and one amount.
- Too low (MIQ-9o): a company that starts its numbers again each year. "INV-1" of one year and "INV 1" of the next, with one amount, count once.
- ⚠️ Too low (MIQ-9o): colleagues who forward the invoices of many vendors. "INV-1" of one vendor and "1" of another, with equal zeros and one amount, count once when a proof of MIQ-9p is missing.
- Too high (MIQ-9o): one order in two threads that writes the zeros in two ways. A PDF with "PO-0077" and a body with "PO-77" that somebody sends again in a new thread gives a second row for the body.
- Too high: two scans of one mail that give one payment, when one of them also gives it with no number. The scan that goes first owns the number. When that is the scan with both facts, the fact with no number stays as a second row. The order of the files is stable, so the total is too, but no order is right for each mail.
- Too high (MIQ-9o): a chase with the amount alone, in a thread whose mail gave another form of the number. That mail joined the row of another thread and left no trace, so nothing in this thread takes the chase. Two colleagues who chase there make two more rows. Two pooled mailboxes can count one more too, when only one of them holds the first mail. An equal spelling had this limit before.
- Too low (MIQ-9o): a mail repeats PO-77 in another form and also places a new order with no number and the same amount. The new order gets no row, as with an equal spelling (MIQ-9j).
- Not named (MIQ-9o): a scan whose number has another form of a clear order of another mail is a repeat. When it is a wrong read of a new order, the answer does not name it.
- ⚠️ Too low (MIQ-9o): the standing PO, the shared number, the equal requests for parts and the invoicing service above now join across forms too. "INV-1" of one vendor and "1" of another, from one address and with one amount, count once.
- ⚠️ Too low (MIQ-9o): two people at one host that `CONSUMER_DOMAINS` does not hold, such as a small mail provider. Their numbers "PO 1" and "1" with one amount count once. An equal spelling had this limit before.
- Too low (MIQ-9o): the member dismissed "PO 77", and "PO-77" comes later with the same amount. It joins the dismissed row, as an equal spelling did before.
- Too low (MIQ-9o): the job reads the mail with both spellings of INV-9 first, and a second equal payment of INV-9 later. The first mail now has one row, and the second mail joins it when the spelling is equal. Equal payments with one spelling had this limit before.
- Too low (MIQ-9o): the first mail goes, and a later mail with another form left no trace. An equal spelling had this limit before.
- Too low (MIQ-9o): a new version makes a fact join the row of ANOTHER source, and that source then loses its row. Task 6718 holds this case.
- A fact with a number and no amount can still show two times in the list. No total holds it.

**Limits of a period.**

- A fact that comes again in a later mail keeps the mail that the job read first, so that mail gives its year.
- ⚠️ Two equal facts with no number are ONE fact when they come in one mail, in one thread, or at most 21 days apart. The rule above gives the cases and the wrong counts that stay. The answer of `query_insights` says the limit, and it says that a number that comes again counts once.
- ⚠️ A total covers only mail that the job read. The job reads the mail of the last 24 hours first, with the newest first. Then it reads the backlog, with the OLDEST first. So on a large mailbox the mail of this year can wait the longest. With dates, the answer gives the number of the mail that waits (MIQ-9d, below). With no dates, the route does not count it, and `query_insights` says that mail can still wait.
- A mailbox that somebody copied to another server can hold the date of the copy.

With no dates, the route gives the rows and the totals of before, byte for byte. It runs none of the statements of a period. Since MIQ-9q it also reads the mails with more files, in its own time limit (below).

**The mails with more files (MIQ-9q, task 6740).** A customer sends 5 orders in 5 PDFs of one mail. The job reads at most 3 files of a mail at one time (§5.1a), so the total holds 3 of the 5 orders. The route now names such a mail, with or without dates:

`more_files: {count, rows: [{message_id, files}]}`

- `count` is the number of all such mails. `rows` holds the 5 newest, and a mail with no date goes last. The page of the rows changes neither.
- `files` is the number of the files that the job can read by their name: the file rule of the batch, `insights_job._READ_FILE`. A picture, a sheet, a zip and an attached mail are not in it.
- A mail is in it when it gave a fact of this answer and has more than `insights_screen.FILE_LIMIT` files. A file that is newer than the last read of the mail does not count. A mail with a newer file is in `waiting`, and the answer names it after that read.
- With no such mail the key is absent. With no fact the read does not run.
- ⚠️ The read starts from the finished fold of the facts. So it has the owner scope and each filter of the request, the period too. Another member, another organization and an admin with no grant get no key.
- ⚠️ The answer holds the id of the mail and the number. It holds no subject, no sender and no file name.
- It runs after the totals. A mail that the job finishes between the two is then named with no fact in the total. The other order can hide a mail.
- ⚠️ The read has the time limit of `unread`: 2 seconds, in one shared function (`insights._in_budget`). After that time `count` is null, and the facts and the totals still come. The tool then says that Insights could not check in time. Null never reads as "no such mail". With the read of the start of the import (MIQ-9s, below), the three side reads together take 6 seconds at most.
- Each other fault of the read is an error, as for `unread`. The member gets no total then, and the assistant says that the read failed. "No such mail" is never the answer to a fault.
- It changes no row, no sum and no number of `unread`. It makes no model call.

`query_insights` gives one line after the totals, outside the frame. It holds fixed words, the numbers and the links:

> 1 mail of these facts has more files than Insights reads at one time: [mail with 5 files](/email?email=...). An order or invoice in its other files can be missing, so a total can be too low. Open the mail to check. Say so, with the link.

The words say "can be missing", because no row says which files the job read. The general sentence about 3 files stays in each answer, for a mail that gave no fact.

**The limits of the names:**

- ⚠️ A mail whose text and first 3 files gave no fact is not named. A mail with 3 scans and 2 good PDFs is an example, because a file with no words also takes one of the 3 places.
- A mail is not named when all its facts joined rows of other mails. The rows then belong to those mails.
- In All inboxes, one fact in two mailboxes has one row, and only the mail of that row is named. When that copy has no file rows, no mail is named.
- With a filter, only the mails of the facts in the answer are named. A mail with 3 invoices and an order in its fourth file is not named for `fact_type=purchase_order`.
- A mail can be named when each of its files was read. It got 3 files, and 2 more came after the first read.
- A mail can be named for files that hold no order. The name also stays after the member checked the mail. Task 6899 decides on a mark for that.
- A mail that failed 3 times and then got more files is not named for the new files. It is in `gave_up`.
- A sheet or a picture gives no fact, and no name says so.

**Acceptance of MIQ-9q.**

1. A read mail with 5 PDFs and one fact gives `count` 1, its id and `files` 5.
2. 3 readable files, 40 pictures, sheets, a zip and an attached mail give no key. A suffix in capitals counts.
3. A mail with 3 files and one late file is in `waiting` and not named. After the late read it is named with 4. A mail with no mark is not named.
4. The rows, the totals, `total_count`, `doubtful`, `undated` and `unread` are equal with and without the more files.
5. `since`, `until`, `counterpart`, `fact_type`, `state`, `window` and `account_id` each bind the names. A mail whose only fact is dismissed is not named.
6. Two facts of one mail name it one time. One key in two pooled mailboxes names the mail of the row that stays.
7. Another member, a member of another organization and an admin with no grant get no key. A separate mailbox gives its key by its name only. A reader of a shared mailbox gets the key while the grant stands.
8. 7 such mails give `count` 7 and the 5 newest.
9. A fault raises. With no fact the read does not run. A read of more than 2 seconds gives `count` null, and the tool says that it could not check. The totals still come, and the next statement of the session runs with its old time limit.
10. The line of the tool holds the count, the links and "and N more". It stands before the frame, also with no total. An old gateway, a bad key, a bad id or a bad number breaks nothing.
11. One mail with 5 orders in 5 PDFs goes through the real job, the route and the tool. The total holds 3 orders, and the answer names the mail with 5 files.
12. **Advisory: measured on 2026-12-25, with no fence.** The test data was one mailbox of 56,000 mails, with 10,000 facts on 10,000 mails.

| The files of a mail | The read takes | Of that, the fold alone |
|---|---|---|
| About 1 on average, and more than 3 on 1 of 25 mails | 42 to 60 ms with no dates, 63 to 71 ms for a year | 14 ms, and 44 ms for a year |
| The same, with 1,000 facts | 8 to 14 ms | 1 to 3 ms |
| 5 on average | 100 to 141 ms | 14 to 37 ms |

The time grows with the mails of the facts and with their files. It does not grow with the files of the organization. The read takes the index of one mail also when Postgres has no statistics. The first form of the SQL did not, and it ran for up to 30 seconds then.

**The mail that waits (MIQ-9d, task 6517).** With `since` or `until`, the route also gives `unread: {waiting, more, gave_up, off}` for the same days in the same zone:

| Key | What it counts |
|---|---|
| `waiting` | The mail that the job has not finished and that no free filter skips. A mail with a late file is in it too (MIQ-9i, §5.1a). It stops at 1,000, and `more` is then true |
| `gave_up` | The mail that failed 3 times, and the mail with nothing to read after 14 days (§5.1a). Some or all of its facts can be missing, or can count twice (§6.2). The job does not read a failed mail again. It reads the other mail when its text comes. The number holds failed mail that is in the trash or from a newsletter now, too |
| `off` | The mailboxes with Insights off. Their mail is in no other number |

- The rule for "not finished" is one SQL text, `insights_job._NOT_READ`. The batch adds the grace time of the rules and the wait for the text (§5.1a) to it. The count adds none of them to `waiting`, but a mail with nothing to read after 14 days moves to `gave_up`. A mail of the last hour, and a mail with no text yet, can hold a fact too.
- ⚠️ The count reads only the mailboxes that the total reads. A mailbox of another member gives no number, and no sign that it exists.
- No filter changes the number. A mail that nobody read has no customer, no type and no amount yet. So the text says that the mail can be from any sender or customer.
- The count runs before the totals, so a mail that the job finishes between the two still counts.
- The facts of a mail and its mark come in one commit (MIQ-9l, §5.1). So no mail is out of the count while the total lacks a part of its facts. When a source fails on the last try, the mail is in `gave_up`, and its other facts stay in the total.
- The count gets 2 seconds for all the mailboxes together. After that time `unread` is null, and the facts and the totals still come. `query_insights` then gives the fixed warning. The time limit of the session comes back after the count.
- Each other fault of the count gives an error. A count that is not known is never 0.
- When all three numbers are 0, `query_insights` says that no mail waits. It never says that Insights read each mail, because the list below holds mail that a total can still miss.

**What the number does not hold:**

- Mail that was never imported (`import_start` names the start, MIQ-9s), and mail with no date.
- A mail that the job marked before MIQ-9h (§5.1a). Its text came later, or it left Junk, or the member removed its Newsletter or Cold Email label. The reset of §5.1a finds most of it.
- A mail that a free filter skips now. A sender who is still in `email_newsletters` keeps the skip, also after the member removed the label.
- A mail with a file, whose text did not come in 14 days. The job read the file alone, and a text that comes later is lost.
- A mail that fails 3 times stays in `gave_up`, also when its text comes later. SQL 3 of §5.1a brings it back, when it has no fact.
- A Gmail mail whose large body part Google refused. It has one space for a text, and the job marks it as empty.
- A mail whose files have no row. An Outlook mail that got its text before MIQ-9i has none until a member opens it. The same is true after the reply drafter fetched the text alone (§5.1a). Task 6724 owns the repair. When the row comes, the mail is in `waiting`.
- The end of a long mail. The job reads the first 8,000 characters of a text, and the first 20,000 of a file.
- ⚠️ The files of a mail above the third one. The job reads at most 3 files in one read, a PDF first and then by name (§5.1a). An order that is only in another file is not in the total. The total is then too low, and none of the three numbers shows it. The answer names the mail when it gave a fact (MIQ-9q, above). For the other mails, the fixed text of the tool names the limit of 3 files.
- A page of a PDF after the place where the reader stopped, when the first pages gave words (MIQ-9r, §5.1a).
- A mail that the job marked as read while one of its files gave no words.
- A mail that the job marked before MIQ-9l, when the write of another part of it failed. No count shows it.

**Acceptance of MIQ-9d.**

1. One unread mail for each skip reason and one real unread mail give `waiting` 1.
2. After the job reads that mail, `waiting` is 0, and the tool says that no mail waits. A mail with no text yet is in `waiting`. A mail whose file came after the job is in `waiting` too, until the job reads the file (MIQ-9i). The tool does not claim a complete read.
3. A mail of 5 minutes ago with no rules stamp counts.
4. A mail with 3 failed tries is in `gave_up` and not in `waiting`. The warning stays.
5. Two pooled mailboxes with one off: `off` is 1, and its mail is not in `waiting`.
6. A separate mailbox counts by its name only. Another member and another organization never change a number. A read grant of a shared mailbox gives its number. An org admin with no grant gets no number.
7. The bounds and the zone are the ones of the facts. A mail in the last hour of the year counts in the year of the member's zone.
8. 1,001 mails give `waiting` 1,000 and `more` true.
9. **Advisory: measured on 2026-12-23, with no fence.** The test data was one mailbox of 56,000 mails in a table of three, with JIT off. The count took 34 to 51 ms when each mail waits. It took 95 to 169 ms when a filter skips each mail. It took 26 to 60 ms when the job had read each mail. A count on rows with no statistics took 0.4 seconds.

   The plan had no sequential scan of `email_messages`. It can use another index than `idx_email_messages_insights_pending`. When one mailbox is the whole table, Postgres can read the table in sequence.
10. With no dates, the statements, the binds and the keys are the ones of before. MIQ-9q adds one read, the three statements of its time limit, and its key.
11. A count of more than 2 seconds gives `unread: null` and the fixed warning. The facts and the totals still come. The old time limit of the session is back after it, also when the statement that puts it back runs out of time. Each other fault of the count raises.
12. MIQ-9d did not change the SQL text of the batch or of the estimate. MIQ-9h did (§5.1a), and `_NOT_READ` stayed. The count got the rule of the 14 days. The two sender filters have a new form with the same answer.

**The start of the imported mail (MIQ-9s, task 6572, D-EM-82).** A member asks for the orders of last year, and the import of the mailbox starts in July. The total holds six months. `unread` cannot show it, because nobody imported that mail. With `since` or `until`, the route now names such a mailbox:

`import_start: [{account_id, address, complete_from, state}]`

- The start is the point down to which the import read with no gap. It is not the date that the member asked for, and not the date of the oldest mail.
- The rule is one pure function, `import_window.held_from`. ⚠️ `import_since` alone is only what was asked for, so it hides the missing months while an import runs.

| The import | The start | `state` |
|---|---|---|
| Ended | `import_since` | `done` |
| Ended, on a mailbox from before `import_since` existed | The oldest inbox or archive mail in the database | `done` |
| The first import or an extend is not finished | `import_reached_at`, or `import_since` when a removal moved it later. Before the first batch, an extend has its old start. A first import has no known start, and neither has an extend of a mailbox with no `import_since` | `running` |
| Stopped at the storage limit | The same | `limit` |

- Each phase that the code does not know counts as not finished.
- `complete_from` is the first day, in the zone of the member, that the import holds from its first minute. It is null when no start is known. For the second row of the table, it is the day of the oldest mail.
- A mailbox is in the list when `since` is before `complete_from`, when there is no `since`, or when `complete_from` is null.
- With no such mailbox the key is absent. With no dates the read does not run.
- The list holds the mailboxes of the facts, through the same owner scope. A mailbox with Insights off is not in it, because `unread.off` counts it.
- The read runs before the count and the totals. It has a time limit of 2 seconds of its own. After that time the key is null, and the tool says that it could not check. The three side reads take 6 seconds at most. Each other fault is an error.
- It changes no row, no sum and no number of `unread`.

The tool gives one line, after the lines of `unread` and outside the frame. It says "can be missing", because no column says if the provider holds older mail:

> The imported mail starts later than this period: ann@x.com (complete from 2026-07-04), shop@x.com (complete from 2026-09-01, and the import is not finished). Mail before these days can be missing, so a total can be too low, and an empty answer does not prove none. A mailbox can also have no older mail. Say so, with the days.

A period that ends before the day gets "after this whole period" beside the day. The line names at most 10 mailboxes, and then "and N more". It holds the address and never the label, because another member can choose the label of a shared mailbox.

**The limits of the start:**

- A mailbox whose first mail ever came after the start of the import gets the line for a period before that start.
- Process past emails can bring mail from before the start. The line then still comes.
- The day covers the old end of the mail only. ⚠️ A gap at the new end gives no line. Examples are a mailbox with a lost sign-in, and a catch-up that the sync loop gave up.
- ⚠️ **A pause of more than 180 days (task 6937).** Before EM-T6i, the first months of such a pause never came in, and no line said so. Since EM-T6i the sweep goes back to the last good sync, 730 days at most, and Insights reads that mail. A gap from before EM-T6i stays, and no column proves it. The same is true for the mail of a pause before the 730 days, and for an Outlook folder with more than 20,000 mails of the pause (`email_app_master_plan.md` §10.4.7).
- ⚠️ An import that ended before EM-T6g (2026-12-27) after a long pause keeps its wrong start, and no line comes. A later import reads down to the chosen start, whatever time it stood still (`email_app_master_plan.md` §10.4.7).
- ⚠️ A Resync that deletes the mail first (task 6919). It writes no progress, so the columns still say `done` while it reads. It can also fail, stop at the storage limit, or end by a restart. The mailbox can then hold much less mail, also inside its window, and no line comes. A Resync that ends well reads back 180 days at most, or the chosen window, and `import_since` does not move.
- A provider that stopped at its page cap gives no line.
- On a mailbox from before `import_since` existed, one old mail alone gives an early day, and it can hide a gap after it. A mail with a date before 1990 does not count, because that date is an error of its sender.
- IMAP imports INBOX and Sent only. Outlook can skip Archive or a user folder. No date says so.

**Acceptance of MIQ-9s.** The fence is `email-insights-import-start` in `test_email_insights_route.py` (R8). The pure rule is in `test_email_import_floor.py`.

1. An import that ended in July: a period from January names the mailbox with its day. A period from that day gives no key. This is equal for Gmail, Outlook and IMAP.
2. A mailbox with its first mail in July and an import from January gives no key for the year.
3. All inboxes names two late mailboxes of three, by address. `account_id` gives its own only.
4. With no dates, the statements, the binds and the keys are the ones of before.
5. An extend that runs gives the point it reached and `running`. After its end no key comes. After a Stop the point it reached stays.
6. A first import has a null day before its first batch, and then the point it reached. The storage limit gives `limit`. An unknown phase is not `done`.
7. A removal of older mail moves the start, also in the phase `limit`.
8. With `import_since` NULL, the oldest inbox or archive mail gives the day, also when it is older than 180 days. A sent or trash mail does not count.
9. A start at 00:00 UTC is 05:30 in Kolkata, so the next day is the complete one. A start at the first instant of a local day gives that day. A day with a clock change is right. Only `until`, and an `until` before the start, give the key.
10. Another member, another organization, an admin with no grant and a member after the grant ended get no key. A read grant gives it. A separate mailbox gives it by its id only. A mailbox with Insights off gives none.
11. The rows, the totals, `total_count`, `undated` and `unread` are equal with and without a late start.
12. A slow read gives null, the totals come, and the old time limit is back. Each other fault is an error.
13. The tool gives one line with each address, its day and its state. It also covers a period that ended before the day, a null, and "and N more". It comes with rows and with none. A strange address or value breaks nothing, and an old gateway gives no line.
14. The question of the task goes through the real route and the real tool, and the answer names the day.
15. **Advisory: measured on 2026-12-27, with no fence.** The test data was two mailboxes of 56,000 mails each. The read took 4 to 6 ms for a mailbox with `import_since`. For a mailbox with `import_since` NULL it took 33 to 129 ms, or 4 ms when the oldest mail is in the inbox and Postgres has statistics. One read right after the load of the data ran into the limit of 2 seconds, and the key was null.

Null covers each case with no name to show, so it does not say which one. A thread that is ambiguous or not linked, and a company that the member cannot open, look the same.

With the flag off, the answer is the one of before, byte for byte, and no other statement runs. `query_insights` shows the customer of a fact inside the untrusted frame, because a CRM name is text too.

### 6.3 A rollup of each customer for each month (MIQ-10)

**Table `email_counterpart_rollups`.** One row for each mailbox, counterpart and month:

- `organization_id`, `account_id`, `counterpart_company_id` (or `counterpart_key`), `month`
- `mails_in`, `mails_out`, `threads_open`, `threads_waiting_on_us`
- `money`: the sum of the facts of the month by type and currency, read from `email_insights`
- `summary` (1,200 characters or fewer), made from the thread digests of the month
- `thread_keys` (the threads behind it), `model`, `built_at`.

**The job.** It runs nightly for each month that changed, and the current month gets one more run each hour. The counts and the money come from SQL. Only the summary calls a model, on the cheap tier, and the call draws org credits (D19.2).

**The timeline.** A rollup writes typed signals to `kb_facts` through KG-30: "first mail", "an overdue invoice", "no mail for 60 days". A signal holds a type, a date, a state and an amount where a rule needs it. It holds no free text (D235, D236.1). The summary stays in the mail table. The new event types join the closed list of KG-30, and KG-30 owns that list.

The source record of each signal is its `email_counterpart_rollups` row. The timeline shows a signal only through the mailbox read (`mailbox_predicate`). So another member never sees it (D236.2, R-MIQ-2).

### 6.4 The chat read (MIQ-11)

- **A new tool, `mail_counterpart`.** It joins the email pack. Its input is a name, an address, a domain or an entity id, and a period. It returns the months, the open threads with their state, the money facts, and the source links. It reads only the asking member's mailboxes and the shared mailboxes that the member holds. It resolves a name through `resolve_person` and `find_contact` (CT-1, CT-5), and it adds no lookup of its own.
- **The customer card** (task 2920, board only) gets a "Mail" part. The part shows the asking member's own rollup only.
- The tool needs the fences of a new chat tool: `chatPlacement.ts`, the pack size pins of `test_tool_packs_registry.py` and `test_no_egress_tool_audit.py`.

### 6.5 Cost of §6 for the mailbox of §1.1

| Item | Estimate |
|---|---|
| Thread digests | about 35,000 threads after the threading fix (task 5648), about 1,500 tokens in and 150 out each, on the cheap tier, which draws org credits (D19.2). MIQ-8 measures the real count and the price, and it writes the estimate on its task before any history pass |
| Rollups | at most one call for each linked counterpart and month with mail |

---

## 7. The measurement (MIQ-1)

**The fixture.** A made-up mailbox of about 400 mails over 2 years, with 20 counterparts and 120 generated PDF files. The files hold quotes, orders, invoices and one complaint. Some PDFs are scans. Some threads hold a reply with no In-Reply-To header. No text comes from a real mailbox.

**The questions.** About 40, in six classes:

| Class | Example | Metric |
|---|---|---|
| Find by meaning | "the mail where the customer complained about blade edges" | recall at 5 |
| Find in a file | "the quote where we offered part X at a price" | the file and the page are right |
| Count and sum | "orders from customer Y since 1 March" | the exact number |
| Follow-up | "which of my sent mails still wait for a reply" | precision and recall |
| A customer | "what is going on with customer Z this year" | the checklist of facts in the answer |
| An honest zero | "the mail about a part that we never sold" | says "no such mail" |

**Where it lives.** It extends `evals/search_company/` (KG-1) and `evals/email_insights/` (EM-T14b-1). It adds no new eval directory. A run reports recall, exactness, citation, the tokens of each turn and the time.

**The baseline.** MIQ-1 runs it on today's read: keyword search, plus mail vectors when 5643 is live. Each later slice runs it again and writes the change on its task (R-MIQ-1).

**Cost.** A run that calls a model stays under USD 0.50. A run that costs more waits for the owner first.

**On production (MIQ-1b).** The owner and the member of §1.1 ask 10 real questions together, and the owner scores the answers on the task. That slice is OWNER-GATE, because it reads a live customer's mailbox with the customer.

---

## 8. Flags

| Flag | Default | Reload | It turns on | The flip |
|---|---|---|---|---|
| `EMAIL_ATTACHMENT_TEXT_ORGS` | empty | yes (`*_ORGS`) | MIQ-2, MIQ-3, MIQ-9f and MIQ-9k | owner, after Q-MIQ-1, the MIQ-1 gain, Q-MIQ-5 (a scan in doubt, §5.1) and the RELEASE of tasks 6500 and 6595. Task 6717 (one transaction for all the writes of a mail) is done |
| `EMAIL_PART_VECTORS_ORGS` | empty | yes | MIQ-4 and MIQ-5 | owner (D218.4, D247.3), after the MIQ-1 gain |
| `COMPANY_RERANK_ORGS` | empty | yes | SEM-V7, and MIQ-6 for mail | owner (SEM-V7) |
| `EMAIL_INDEX_JOB_ORGS` | empty | yes | MIQ-7 | owner (D218.4, D247.3), after the MIQ-1 gain |
| `EMAIL_THREAD_COUNTERPARTS_ORGS` | empty | yes | MIQ-9a and MIQ-9b | owner (D218.4), after the linked share is on the task. The re-thread of old IMAP mail (task 5648) runs first |
| `EMAIL_THREAD_DIGESTS_ORGS` | empty | yes | MIQ-8 | owner, after Q-MIQ-2 |
| `EMAIL_COUNTERPART_ROLLUPS_ORGS` | empty | yes | MIQ-10 and MIQ-11 | owner, after Q-MIQ-2 |
| `GRAPH_CONNECTION_ORGS` | empty | yes | KG-20, which only step 3 of MIQ-9a reads | owner (KG-20) |
| `EMAIL_SEMANTIC_SEARCH_ENABLED` | false | no (restart) | the mail vectors of KG-2 | done 2026-12-08 (task 5643) |
| `EMAIL_SEARCH_MEANING_ORGS` | empty | yes | MIQ-5a: the hits by meaning of email search and of `query_inbox` with `everywhere` | owner (D218.4, D247.3), after the MIQ-1 gain |

Each new flag gets its line in `flag_registry.py` and `docs/flag_reload.md` at its sorted place (`test_flag_doc_sorted.py`, `test_flag_registry.py`, `test_sort_fence_lists.py`, `test_flag_reload.py`).

---

## 9. The ladder of slices (D211)

### 9.1 The demos

| Rung | Demo id | Demo task | The demo on production | Slices |
|---|---|---|---|---|
| 1 | MIQ-D1 | 5691 | In the chat: a reply joins its conversation, and "awaiting reply" clears when the customer answers. "Orders and invoices from customer Z in 2025, with totals" comes from stored facts with a quote for each. "The mail where they complained about blade edges" is found by meaning | 5648, 5644, MIQ-5a, MIQ-1 |
| 2 | MIQ-D2 | 5652 | "What did customer Z order from us this year?" answers from facts linked to the customer in the accounting app, the orders and invoices that sit only in PDF files included, with the file and a quote for each | MIQ-9, MIQ-2, MIQ-3, MIQ-1b |
| 3 | MIQ-D3 | 5653 | "What is going on with customer Z this year" returns the months, the open threads, the money facts and links, from the member's own mail only | MIQ-8, MIQ-10, MIQ-11 |

The Later rows (MIQ-4 to MIQ-7) have no demo. Each one starts only when MIQ-1 shows that search is the weak point.

### 9.2 The slices

| Id | Rung | Scope | Tier | Gate | Flag | Fence (R7) | Done when | Depends on | Task |
|---|---|---|---|---|---|---|---|---|---|
| MIQ-0 | — | This spec, its INDEX row, the `work_plan.md` §2 row, the cohesion map row and the pointers in KG-12 and `find_engine.md` | LOW | AGENT-SAFE | none | `test_index_completeness.py`, `test_doc_names_resolve.py`, `test_cohesion_map.py` | The three fences pass, and the spec-auditor says GO | — | 5651 |
| MIQ-0b | — | The ladder of §0 and §9 follows the owner's order of 2026-12-08 | LOW | AGENT-SAFE | none | `test_index_completeness.py`, `test_doc_names_resolve.py`, `test_cohesion_map.py` | The three fences pass, and STE lint gives 0 errors | MIQ-0 | 5729 |
| MIQ-1 | 1 | The fixture mailbox, the question set and the scorer of §7, and the baseline | STANDARD | AGENT-SAFE (a run under USD 0.50) | none | `test_mail_intel_eval.py` (new) | The scorer is deterministic, and the baseline is on the task | — | 5654 |
| MIQ-1b | 2 | The production check of §7 with the member | LOW | OWNER-GATE: a live customer's mailbox, with the customer | none | advisory | 10 real questions are scored on the task | MIQ-2, MIQ-9b | 5655 |
| MIQ-2 | 2 | `email_attachment_texts`, its writer job for new mail, its caps, its purge and its count in `stored_bytes`. `read_email_attachment` reads it first | HIGH (migration, stored member data) | **Built dark 2026-12-22 (migration 796).** The flip is OWNER-GATE. It waits for Q-MIQ-1, the MIQ-1 gain (the class "find in a file"), Q-MIQ-5 and the RELEASE of tasks 6500 and 6595 | `EMAIL_ATTACHMENT_TEXT_ORGS` | `test_email_attachment_texts_r8.py`, `test_mail_intel_privacy_r8.py`, `test_mail_intel_file_text_r8.py`, `test_job_effects_fence.py`, `test_admin_member_purge.py`, `test_email_mailbox_purge_durable.py`, `test_email_storage_limit.py`, `test_tenant_coverage.py` | A new mail with a PDF gets its text once. A second org and a second member read 0 rows. A purge removes the rows. The new reader reports its number for the MIQ-1 class "find in a file" | MIQ-1 | 5656 |
| MIQ-3 | 2 | The one-time pass over the files of history mail, with the fetch budget, resume, Stop and `--estimate` | HIGH (provider load, sessions) | **Built dark 2026-12-22.** The production run waits for the owner flip of `EMAIL_ATTACHMENT_TEXT_ORGS`. That flip waits for Q-MIQ-1, the MIQ-1 gain, Q-MIQ-5 and the RELEASE of tasks 6500 and 6595. Run `--estimate` first and post the result on the task. The rate of each live provider is part of that run | `EMAIL_ATTACHMENT_TEXT_ORGS` | `test_email_attachment_backfill_r8.py` | A stopped pass resumes with no file twice. The budget holds in a test. No session is open across a fetch | MIQ-2 | 5657 |
| MIQ-4 | Later | `email_part_vectors`, the part writer in the embed sweep, `--parts` in the backfill script, and the HNSW indexes | HIGH (migration, index) | AGENT-SAFE dark | `EMAIL_PART_VECTORS_ORGS` | `test_email_part_vectors_r8.py` (new), `test_email_embeddings_backfill_r8.py` | A long mail and a file get parts with page numbers. A second run writes 0 rows. The MIQ-1 recall gains | MIQ-2 | 5658 |
| MIQ-5 | Later | The one hybrid read of §5.4 in email search and in the email source. `query_inbox` returns the file, the page and the quote | HIGH (visibility) | AGENT-SAFE dark | `EMAIL_PART_VECTORS_ORGS` | `test_company_search_sources.py`, `test_company_search_fusion_r8.py`, `test_mail_intel_privacy_r8.py` | A question that only a PDF part answers ("the quote where we offered part X") returns the file, the page and the quote on the local stack. A hit never shows a mail of another member | MIQ-4 | 5659 |
| MIQ-5a | 1 | Email search finds by meaning (§5.4). With `hybrid`, the search adds the top vector hits of the member's mailbox, with the same folder and filters, to the keyword hits, fused by rank. `query_inbox` and the Email search bar send `hybrid`. A hit found only by meaning says so | HIGH (visibility) | AGENT-SAFE dark. The flip is the owner's, after the MIQ-1 gain | `EMAIL_SEARCH_MEANING_ORGS`, and `EMAIL_SEMANTIC_SEARCH_ENABLED` (on since 2026-12-08) | `test_company_search_fusion_r8.py`, `test_email_search_meaning_r8.py`, `test_email_search_meaning.py` | A mail that does not match all the words, but is near in meaning, is returned. `invoice -acme` returns no mail that holds "acme". A second member's mail never is. The filters still bind. MIQ-1 records the recall gain | 5643 | 5690 |
| MIQ-6 | Later | Mail hits pass through the SEM-V7 re-rank | STANDARD | AGENT-SAFE dark. The flip follows SEM-V7 | `COMPANY_RERANK_ORGS` | `test_company_rerank.py` (new in SEM-V7), and a case for mail hits in it | The MIQ-1 recall at 5 gains over MIQ-5 | MIQ-5, SEM-V7 (4987) | 5660 |
| MIQ-7 | Later | The job `email.index_mailbox` after a first sync and after each history extend, and its progress in the Mail history banner | HIGH (job queue, sessions) | AGENT-SAFE dark | `EMAIL_INDEX_JOB_ORGS` | `test_email_index_job_r8.py` (new), `test_job_effects_fence.py` | A fixture import is indexed with no script. The banner counts it. The session budget of 5595 holds | MIQ-3, MIQ-4 | 5661 |
| MIQ-8 | 3 | `email_thread_digests`, its job and the quote check | HIGH (mail text to a model, privacy) | AGENT-SAFE dark. The flip is OWNER-GATE (Q-MIQ-2) | `EMAIL_THREAD_DIGESTS_ORGS` | `test_email_thread_digests_r8.py` (new), `test_mail_intel_privacy_r8.py`, `test_job_effects_fence.py`, the purge fences | A changed thread gets one digest after 10 minutes. An ask with no quote is dropped. A purge removes the rows | 5648, 5644 (board only) | 5662 |
| MIQ-9a | 2 | The counterpart of a thread through the graph (§6.2): the table, the resolver, the nightly job, and the linked share | HIGH (identity, migration) | **Built dark 2026-12-22 (migration 797).** The flip is OWNER-GATE, after the linked share is on the task | `EMAIL_THREAD_COUNTERPARTS_ORGS` | `test_mail_counterpart_link_r8.py`, `test_mail_intel_privacy_r8.py`, `test_job_effects_fence.py`, `test_admin_member_purge.py`, `test_email_mailbox_purge_durable.py`, `test_tenant_coverage.py` | Each fixture thread with a known customer links to it. A known customer is a CRM company that the edges reach. An AMBIGUOUS match never links. The share is on the task | 5648, KG-20 (4175) | 5663 |
| MIQ-9b | 2 | The facts of a customer: `GET /email/insights` and `query_insights` read them through the thread row (§6.2) | HIGH (visibility) | **Built dark 2026-12-22.** The flip is the one of MIQ-9a, OWNER-GATE | `EMAIL_THREAD_COUNTERPARTS_ORGS` | `test_mail_counterpart_link_r8.py`, `test_email_insights_route.py` | The total of a customer equals the sum of its facts, by currency. A member with no CRM access sees no company name. The same member gets no match by that name. A second member of the org gets nothing of the link. With the flag off, the answer is the one of today | MIQ-9a, 5644 | 6456 |
| MIQ-9c | 2 | `since` and `until` on `GET /email/insights` and `query_insights`: the facts of a period, by the date of the mail (§6.2) | HIGH (a money total over private mail) | **Built dark 2026-12-23.** AGENT-SAFE. No flip of its own | the flags of the route: `EMAIL_INSIGHTS`, `EMAIL_INSIGHTS_ORGS` | `test_email_insights_route.py`, `test_mail_counterpart_link_r8.py` | The total of one year holds that year only, by currency. The last hour of the year counts in the zone of the member. A fact counts in one period at most. With no dates, the route answer is the one of today | MIQ-9b | 6479 |
| MIQ-9d | 2 | The mail of a period that the facts job has not read: `GET /email/insights` and `query_insights` give the number (§6.2) | HIGH (a money total over private mail) | **Merged 2026-12-23 (PR 4925).** AGENT-SAFE. No flip of its own | the flags of the route: `EMAIL_INSIGHTS`, `EMAIL_INSIGHTS_ORGS` | `test_email_insights_route.py` | The number counts only mail that can hold a fact, in the scope and the days of the total. At 0 the text says that no mail waits, and claims no complete read. A slow count keeps the facts. A mail that failed for good, and a mailbox with Insights off, are named. With no dates, the route answer is the one of today | MIQ-9c | 6517 |
| MIQ-9e | 2 | Two equal facts with no number: ordered again, or sent again (§6.2, D-EM-77). One group for one mail, one thread, or 21 days | HIGH (a money total, the write path) | **Merged 2026-12-23 (PR 4866).** AGENT-SAFE. No flip of its own | the flags of the route: `EMAIL_INSIGHTS`, `EMAIL_INSIGHTS_ORGS` | `test_email_insights_store.py`, `test_email_insights_route.py` | Equal orders 30 days apart are two facts, and a reminder counts once. A second read makes no second row. Two mailboxes with the same two mails count two. A body and a file of one mail count once. A chase with no number joins the number of its thread | MIQ-9c | 6500 |
| MIQ-9f | 2 | The facts job reads the stored text of a file first (§5.1). A text from OCR or a cut text says "check this" | HIGH (a money total over private file text) | **Built dark 2026-12-23.** The flip is the one of MIQ-2, OWNER-GATE. It waits for Q-MIQ-1, the MIQ-1 gain, Q-MIQ-5 and the RELEASE of tasks 6500 and 6595 | `EMAIL_ATTACHMENT_TEXT_ORGS` | `test_email_insights_job.py` | A file with a `done` row costs no fetch. With the flag off, the job sends no new SQL and gives the facts of today. A fact from OCR shows "check this" | MIQ-2 | 6481 |
| MIQ-9h | 2 | The facts job waits for the text of a mail, and it marks no mail that it did not read (§5.1a). After 14 days a file alone is enough | HIGH (a money total over private mail) | **Merged 2026-12-23 (PR 4936).** AGENT-SAFE. No flip of its own. The reset of marked mail is OWNER-GATE | the flags of the job: `EMAIL_INSIGHTS`, `EMAIL_INSIGHTS_ORGS` | `test_email_insights_job.py`, `test_email_insights_backfill_r8.py`, `test_email_insights_route.py` | A late text gives its fact. A mail out of Junk is read. A mail with no text after 14 days is named as one that Insights could not read, and a later text is still read. The mail that waits stays in the number of MIQ-9d. Deleted mail does not stop the text fill | MIQ-9d, MIQ-9e | 6692 |
| MIQ-9i | 2 | The text fill stores each file row, and the job reads a late file alone (§5.1a) | HIGH (a money total over private mail) | **Merged 2026-12-24 (PR 4991).** AGENT-SAFE. No flip of its own. The pass over the Outlook files of history is OWNER-GATE, and task 6724 holds its count. ⚠️ At the release, the job reads each file that is late on that day, and that costs credits | the flags of the job: `EMAIL_INSIGHTS`, `EMAIL_INSIGHTS_ORGS` | `test_email_insights_job.py`, `test_email_insights_route.py`, `test_email_insights_backfill_r8.py`, `test_email_upsert_guard.py` | The fill stores the row of a PDF with no added provider call. A PDF on an Outlook mail that nobody opened gives one fact. The body is not read again. A marked fact stays, and an equal open fact gives its place to the number. A row that lands during the read is not lost, because `insights_at` holds the start time of the batch read. A second cycle makes no call. A late file that fails stops after 3 tries. The number of MIQ-9d holds the late files | MIQ-9h, MIQ-9d, MIQ-9j, MIQ-9l | 6695 |
| MIQ-9j | 2 | An order that comes again in a new thread, with its number and its amount in the text, counts once (§6.2, D-EM-77) | HIGH (a money total, the write path) | **Merged 2026-12-24 (PR 4943).** AGENT-SAFE. No flip of its own | the flags of the job: `EMAIL_INSIGHTS`, `EMAIL_INSIGHTS_ORGS` | `test_email_insights_store.py`, `test_email_insights_job.py`, `test_email_insights_route.py` | PO-77 in a PDF, and again in a new thread with "PO for INR 5,000", is one fact. Another amount is a second order. Nothing goes without its number. Equal payments and credits of one invoice stay apart. No mark of the member is lost. A second read makes no new row | MIQ-9e | 6631 |
| MIQ-9k | 2 | A scan that reads another amount or another number than the text of its mail (§5.1) stays outside the total, and the answer names it (D-EM-78) | HIGH (a money total over private file text) | **Merged 2026-12-25 (PR 5033).** Dark, with no migration. The flip is the one of MIQ-2, OWNER-GATE | `EMAIL_ATTACHMENT_TEXT_ORGS` | `test_email_insights_store.py`, `test_email_insights_job.py`, `test_email_insights_route.py` | A body of INR 5,000 and a scan of INR 6,000 give a total of 5,000, and the answer names the INR 6,000. Two real orders count two. A file with real words is never in doubt | MIQ-9f, MIQ-9j, 6717 | 6595 |
| MIQ-9l | 2 | All the facts of one mail in one transaction, with a savepoint for each source (§5.1) | HIGH (a money total, the write path) | **Merged 2026-12-24 (PR 4985).** AGENT-SAFE. No flip of its own | the flags of the job: `EMAIL_INSIGHTS`, `EMAIL_INSIGHTS_ORGS` | `test_email_insights_job.py` | A failed second write leaves the mail unread, and the next batch gives each order once. A scan that fails 3 times keeps the facts of the text, and the mail counts in `gave_up`. A restart between two sources leaves no fact. Two runners on one mail do not stop each other | MIQ-9j | 6717 |
| MIQ-9m | 2 | No write of the facts job lands on another mail that the sync put on the row (§5.1) | HIGH (private mail and a money total) | **Merged 2026-12-24 (PR 5027).** AGENT-SAFE. No flip of its own | the flags of the job: `EMAIL_INSIGHTS`, `EMAIL_INSIGHTS_ORGS` | `test_email_insights_job.py`, `test_email_row_of_another_mail_r8.py` | The real sync puts another mail on the row during a model call. No fact, no mark, no try and no clock of the old mail lands. The next batch gives the order of the new mail. The same holds for a mail with no finance and for a late file. The same mail with an id that comes later keeps its facts | MIQ-9l, MIQ-9i | 6731 |
| MIQ-9o | 2 | Two forms of one number, such as "PO 77" and "PO-77", are one order (§6.2, D-EM-79). A scan with the number of a good scan and another amount is in doubt (§5.1) | HIGH (a money total over private mail, the write path) | **Merged 2026-12-25 (PR 5039).** AGENT-SAFE, with no migration. No flip of its own. The scan part is dark behind `EMAIL_ATTACHMENT_TEXT_ORGS`. A repair of the stored doubles is OWNER-GATE | the flags of the job: `EMAIL_INSIGHTS`, `EMAIL_INSIGHTS_ORGS` | `test_email_insights_store.py`, `test_email_insights_job.py`, `test_email_insights_route.py` | "PO 77" in the text and "PO-77" in the PDF of one mail count once. The number in a later mail joins too, and it takes the equal text of that mail. Each row of the table of forms holds. Another amount, type, currency, company or mailbox makes a second row | MIQ-9k | 6790 |
| MIQ-9p | 2 | The sender of a forward is not the vendor (§6.2, D-EM-80). Two vendors behind one colleague are two orders, and an invoice that the vendor sends and a colleague forwards is one | HIGH (a money total over private mail, the write path) | **Merged 2026-12-26 (PR 5064).** AGENT-SAFE, with no migration. No flip of its own. A second read of the lost orders, and a repair of the stored doubles, are OWNER-GATE | the flags of the job: `EMAIL_INSIGHTS`, `EMAIL_INSIGHTS_ORGS` | `test_email_insights_store.py`, `test_email_insights_job.py`, `test_email_insights_route.py`, `test_mail_text_linear.py` | A colleague forwards INV-1 of two vendors for one amount, and the total holds both. The vendor sends INV-1 and a colleague forwards it, and the total holds it once. With one proof missing, the count is the one of before. No old key changes. No log and no answer holds the vendor of a header | MIQ-9o | 6793, 6571 |
| MIQ-9q | 2 | The answer names the mails that have more files than the job reads at one time (§6.2). The read of every file is not in this slice | HIGH (a money total over private mail) | **Merged 2026-12-27 (PR 5179).** AGENT-SAFE, with no migration. No flip of its own. The read of more files waits for the owner (task 6899) | the flags of the route: `EMAIL_INSIGHTS`, `EMAIL_INSIGHTS_ORGS` | `test_email_insights_route.py`, `test_email_insights_job.py` | A mail with 5 orders in 5 PDFs gives a total of 3 orders, and the answer names the mail with 5 files. No row and no sum changes. The names follow the owner scope and each filter. No subject, sender or file name is in the answer. A fault gives an error, never "no such mail" | MIQ-9i, MIQ-9p | 6740 |
| MIQ-9r | 2 | A file that the reader could not finish makes the mail wait, and after 24 hours it costs only its own facts (§5.1a, D-EM-81) | HIGH (a money total over private mail, the write path) | **Merged 2026-12-27 (PR 5188).** AGENT-SAFE, with no migration. No flip of its own. A second read of the old mails is OWNER-GATE | the flags of the job: `EMAIL_INSIGHTS`, `EMAIL_INSIGHTS_ORGS` | `test_email_insights_job.py`, `test_attachment_child.py` | An order in a PDF that is too slow on a busy server is in the total after the server has time. A PDF that is always too slow costs its own order only. The answer names the mail while it waits and after the job gave up. The words of the chat and the viewer do not change | MIQ-9i, MIQ-9l, MIQ-9q | 6910 |
| MIQ-9s | 2 | The answer of a period names each mailbox whose imported mail starts later (§6.2, D-EM-82) | HIGH (a money total over private mail) | **Merged 2026-12-27 (PR 5208).** AGENT-SAFE, with no migration. No flip of its own | the flags of the route: `EMAIL_INSIGHTS`, `EMAIL_INSIGHTS_ORGS` | `test_email_insights_route.py`, `test_email_import_floor.py` | A period before the start gives one line with the day, and a period inside gives none. All inboxes names each mailbox that starts later. An open import never counts as complete. The names follow the owner scope. With no dates the answer is the one of before | MIQ-9c, MIQ-9d | 6572 |
| MIQ-9t | 2 | A new mail whose wait of 24 hours is over gets 2 of the 10 places of a batch, so a large backlog does not hold it back for weeks (§5.1a) | HIGH (the order decides which mail makes a fact first, so it can change a total of money) | **Built 2026-12-27, in review.** AGENT-SAFE, with no migration. No flip of its own | the flags of the job: `EMAIL_INSIGHTS`, `EMAIL_INSIGHTS_ORGS` | `test_email_insights_job.py` | The 16 points of MIQ-9t in §5.1a. A mail with a slow file and a backlog in front of it is closed by the next batch after its 24 hours. New mail, late mail and the mail that waits each get a part of a batch | MIQ-9i, MIQ-9r | 6916 |
| MIQ-10 | 3 | `email_counterpart_rollups`, its job, and the typed signals to `kb_facts` | HIGH (privacy) | AGENT-SAFE dark. The flip is OWNER-GATE (Q-MIQ-2) | `EMAIL_COUNTERPART_ROLLUPS_ORGS` | `test_email_counterpart_rollups_r8.py` (new), `test_mail_intel_privacy_r8.py`, `test_job_effects_fence.py` | The money of a month equals the sum of its facts. A signal holds no free text. A second member reads 0 rows. A second member of the org sees no signal of the first member's rollup on the timeline | MIQ-8, MIQ-9a, KG-30 (4214) | 5664 |
| MIQ-11 | 3 | The chat tool `mail_counterpart` and the "Mail" part of the customer card | HIGH (visibility) | AGENT-SAFE dark | `EMAIL_COUNTERPART_ROLLUPS_ORGS` | `test_mail_intel_privacy_r8.py`, `chatPlacement.test.ts`, `test_no_egress_tool_audit.py`, `test_tool_packs_registry.py` | The demo question of MIQ-D3 passes on the local stack. The card shows only the asking member's mail | MIQ-10, 2920 (board only) | 5665 |

---

## 10. Questions for the owner

On 2026-12-08 the owner answered two questions for the facts job (task 5644): facts read history mail, and facts are on by default. Those answers cover facts only. These five need their own answers. Open note: the history answer goes past the 90 days of D-EM-38, which D-EM-50 already amended.

| Id | Question | Recommended default | Why |
|---|---|---|---|
| Q-MIQ-1 | May the Email app store the text of each mail file, history included, counted toward the 2 GB mailbox cap? | Yes, on by default | Half of the mail of §1.1 has a file, and the quotes, orders and invoices live in the files. The text is the member's own data in the Email app's own table |
| Q-MIQ-2 | May a background job send thread text to a model for digests and rollups, on by default, history included? | Yes, the same as facts | The customer question needs it. The cost is small (§6.5). A member can turn it off for each mailbox. This also reverses MCP-Q8 (`external_agent_access.md` §19.14, 2026-10-30: no stored thread summary in v1). §1.2 is the evidence that the signals are not enough |
| Q-MIQ-3 | OCR in the history pass: scans only, or images too? | Scanned PDFs only, and images in new mail only | Most images are logos and photos. Scans hold orders |
| Q-MIQ-4 | Does a shared mailbox give its digests and rollups to each member with the grant? | Yes, the same as its mail | A digest says no more than the mail that the member can read |
| Q-MIQ-5 | A scan reads INR 6,000 and its mail says INR 5,000. Leave the scan out of the total, and name it in the answer (D-EM-78, §5.1)? | Yes | Without the rule the total is too high, and nothing says so. ⚠️ The price: a customer replies in an old thread with "next PO attached". The quoted text says PO-1041 for INR 50,000, and the scan is the real PO-1042 for INR 50,000. The real order then leaves the total, and only the answer names it |

---

## 11. Verification commands

```
uv run pytest tests/unit/test_index_completeness.py tests/unit/test_doc_names_resolve.py tests/unit/test_cohesion_map.py -q
uv run pytest tests/unit/test_mail_intel_eval.py -q
uv run pytest tests/unit/test_email_attachment_texts_r8.py tests/unit/test_mail_intel_privacy_r8.py -p no:xdist -rs -q
uv run pytest tests/unit/test_email_insights_job.py -p no:xdist -rs -q
uv run pytest tests/unit/test_attachment_child.py tests/unit/test_attachment_refusals.py -p no:xdist -rs -q
uv run pytest tests/unit/test_email_attachment_backfill_r8.py tests/unit/test_email_part_vectors_r8.py tests/unit/test_email_index_job_r8.py -p no:xdist -rs -q
uv run pytest tests/unit/test_company_search_sources.py tests/unit/test_company_search_fusion_r8.py -p no:xdist -rs -q
uv run pytest tests/unit/test_email_search_meaning.py tests/unit/test_email_search_meaning_r8.py -p no:xdist -rs -q
uv run pytest tests/unit/test_email_thread_digests_r8.py tests/unit/test_mail_counterpart_link_r8.py tests/unit/test_email_counterpart_rollups_r8.py -p no:xdist -rs -q
uv run pytest tests/unit/test_admin_member_purge.py tests/unit/test_email_mailbox_purge_durable.py tests/unit/test_email_storage_limit.py tests/unit/test_tenant_coverage.py -q
uv run pytest tests/unit/test_company_rerank.py -q
uv run pytest tests/unit/test_email_insights_route.py tests/unit/test_email_import_floor.py -p no:xdist -rs -q
uv run pytest tests/unit/test_kg_links_r8.py tests/unit/test_email_embeddings_backfill_r8.py -p no:xdist -rs -q
uv run pytest tests/unit/test_no_egress_tool_audit.py tests/unit/test_tool_packs_registry.py tests/unit/test_email_attachment_text.py tests/unit/test_job_effects_fence.py -q
cd workbench/control_plane && npx vitest run src/lib/chatPlacement.test.ts
```

`test_company_rerank.py` exists only after SEM-V7, and MIQ-6 runs it then. MIQ-1 names its eval command for the baseline on its task, because the scorer does not exist yet. The R8 files need a database: run `bash scripts/dev_db.sh`, then `eval "$(bash scripts/dev_db.sh --export)"`. Without it they skip.

---

## 12. Files

| What | Path |
|---|---|
| Mail vectors, the sweep step and the embed call | `apps/services/email_ingestion/email_ingestion/email_embeddings.py`, `scheduler.py` (phase f) |
| The IMAP provider, its thread id and its file fetch | `apps/services/email_ingestion/email_ingestion/providers/imap.py` |
| History mail | `apps/services/email_ingestion/email_ingestion/import_window.py` (`history_sql`, `history_cut_sql`) |
| The mailbox size | `apps/services/email_ingestion/email_ingestion/storage.py` |
| The model budget | `apps/services/email_ingestion/email_ingestion/llm_cap.py` |
| The file download, its cache and its text | `apps/services/gateway/gateway/routes/email/transport/attachments.py` |
| The stored text of a file (MIQ-2) | `apps/services/gateway/gateway/routes/email/transport/attachment_texts.py`, `infra/postgres/796_email_attachment_texts.sql` |
| The pass over the files of older mail (MIQ-3) | `scripts/backfill_email_attachment_texts.py` |
| Text and OCR of a file | `packages/acb_skills/acb_skills/attachment_text.py`, `attachment_ocr.py`, `attachment_tools.py` (`parse_bounded`) |
| The child of each reader, its limits and its faults | `packages/acb_skills/acb_skills/attachment_child.py` |
| Email search | `apps/services/gateway/gateway/routes/email/transport/search.py` |
| The embed door | `apps/services/gateway/gateway/kb_index/embed.py` |
| The retrieval registry and the email source | `apps/services/gateway/gateway/retrieval/sources.py` |
| The job queue | `apps/services/gateway/gateway/jobs/queue.py` |
| The chat tools of mail | `apps/agents/agent-email-assistant/agents.py` (`query_inbox`, `read_email_attachment`, `query_insights`) |
| Facts | `apps/services/gateway/gateway/routes/email/automation/insights_store.py` |
| The job that reads mail for facts | `apps/services/gateway/gateway/routes/email/automation/insights_job.py` |
| Connection entities (KG-20) | `apps/services/gateway/gateway/kb_entities/graph_connections.py` |
| The member purge list | `apps/services/gateway/gateway/routes/admin/members.py` (`_CREDENTIAL_CASCADES`, about line 716) |
| The backfill script | `scripts/backfill_email_embeddings.py` |
| The evals | `evals/search_company/`, `evals/email_insights/`, `evals/email_injection/` |
| Tables | `infra/postgres/17_email_accounts.sql`, `73_email_embeddings.sql`, `119_email_contacts.sql` |

**Shell manifest.** This spec adds no app. The Email app keeps its manifest. `mail_counterpart` joins the email pack, and the customer card stays in Knowledge.
