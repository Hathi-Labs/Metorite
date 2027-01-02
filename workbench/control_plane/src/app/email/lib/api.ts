import {
  Email, EmailAccount,
  AnalyticsOverview, SenderStat, NewsletterStatus, UnsubscribeResult,
  AutomationRule, RuleTestResult, ExecutedRule, AssistantSettings,
  AssistantSettingsSave, SignatureRemoved,
  RecentTestResult, ColdSender, KnowledgeEntry,
  LearnedPattern, RunMessageResult, LearnedRulePattern, LabelInfo,
  RuleGuidance, MessageTimeline,
  VoiceProfile, VoiceProfilePreview, VoiceProfileBuildStatus,
  ContactCard, SenderStatus, RuleCopyResult,
  OlderMailPreview, RemoveOlderResult,
  MailKind,
} from "./types";
import {
  isImportMonths,
  mapMailAppInfo,
  mapProviderAvailability,
  type ConnectProviderId,
  type MailAppInfo,
  type ProviderAvailability,
} from "./connect";
import type { ForwardBody } from "./forward";
import { HISTORY_PROBE_BODY, historyProbeOn, type ImportEstimate } from "./mailHistory";
import type { PreviousState } from "./markDone";
import type {
  SignatureFields, SignatureLayout, SignaturePreview, SignatureProfile, SignatureSettings,
  SignatureSettingsBody,
} from "./signatureForm";
import { announceDraftLeft } from "@/lib/draftLeftEvent";
import { DRAFT_HOLDS_REMOVED_FILE, draftIsUnsure, forgetUnsure } from "./draftAutosave";
import { announceRulesChanged } from "./rulesChanged";
import { detailText } from "@/lib/apiError";

/** The answer of `POST /email/forward`. */
export interface ForwardResult {
  id: string;
  ok: boolean;
  subject: string;
  attachments: string[];
  bytes: number;
}

// No NEXT_PUBLIC_GATEWAY_URL here on purpose: every call from this module goes
// through the Next BFF at /api/**, which is the only path that carries the
// caller's identity to the gateway. A browser-side gateway URL only ever
// produced unauthenticated requests.

/**
 * The words of a failed call whose answer holds no readable detail.
 *
 * A draft save and a send say what failed. Each other call keeps
 * "Gateway error N", which `forward.ts`, `connect.ts` and `storage.ts` read as
 * "no detail". A 5xx of a send can come after the mail left, so it says so.
 */
function noDetailText(path: string, method: string, status: number): string {
  if (path === "/email/drafts" && method === "PUT") {
    return `Couldn't save the draft (status ${status})`;
  }
  if (path === "/email/send" || path === "/email/drafts/send") {
    return status >= 500
      ? `Couldn't confirm the send (status ${status}). Check Sent before you send again`
      : `Couldn't send the email (status ${status})`;
  }
  return `Gateway error ${status}`;
}

async function gatewayFetch<T>(
  path: string,
  init?: RequestInit
): Promise<T> {
  // `path` already includes the gateway's `/email` router prefix (e.g.
  // "/email/accounts"), and the Next proxy lives at `/api/email/[...path]`.
  // Prefix with `/api` (NOT `/api/email`) so we hit `/api/email/accounts`,
  // not the doubled `/api/email/email/accounts` (which 404s).
  const res = await fetch(`/api${path}`, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...init?.headers,
    },
  });

  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    // A 422 detail is a list and a 409 or 412 detail can be an object, so the
    // message comes from `detailText`, never from the value itself.
    const err = new Error(
      detailText(body.detail) || noDetailText(path, init?.method ?? "GET", res.status),
    ) as Error & {
      status?: number;
      retryAfter?: number;
      detail?: unknown;
    };
    err.status = res.status;
    // The raw detail. `isHtmlUnavailable` (EM-G3a-f7) and `historyProbeOn`
    // read it, and the message above holds only the words.
    err.detail = body.detail;
    // The seconds of `Retry-After`, when the answer sends a number. The
    // prefetch of the pane waits that long after a 503 (WS-17 EM-S2).
    const wait = Number(res.headers?.get?.("Retry-After"));
    if (Number.isFinite(wait) && wait > 0) err.retryAfter = wait;
    throw err;
  }

  // Many endpoints (DELETE, some PATCH) return 204 / an empty body — calling
  // res.json() on those throws "Unexpected end of JSON input". Parse only when
  // there's actually a body.
  if (res.status === 204) return undefined as T;
  const text = await res.text();
  return (text ? JSON.parse(text) : undefined) as T;
}

// ── Snake → CamelCase mappers ────────────────────────────────────────────

function asProvider(v: unknown): "gmail" | "microsoft" | "imap" {
  const s = String(v ?? "");
  if (s === "gmail" || s === "microsoft" || s === "imap") return s;
  return "imap";
}

/** Map a backend EmailAccount (snake_case) to frontend EmailAccount (camelCase). */
function mapAccount(raw: Record<string, unknown>): EmailAccount {
  return {
    id: String(raw.id ?? ""),
    provider: asProvider(raw.provider),
    emailAddress: String(raw.email_address ?? ""),
    label: String(raw.label ?? ""),
    // EM-T8b. The chip draws these, never `avatar_color` (a hex value).
    displayLabel: typeof raw.display_label === "string" && raw.display_label
      ? raw.display_label : undefined,
    defaultLabel: typeof raw.default_label === "string" && raw.default_label
      ? raw.default_label : undefined,
    colorSlot: optionalSlot(raw.color_slot),
    workDomain: optionalString(raw.work_domain),
    needsReconnect: raw.needs_reconnect === true,
    unreadCount: Number(raw.unread_count ?? 0),
    syncEnabled: Boolean(raw.sync_enabled ?? true),
    lastSyncedAt: raw.last_synced_at ? String(raw.last_synced_at) : undefined,
    syncStatus: raw.sync_status ? String(raw.sync_status) : undefined,
    syncError: raw.sync_error ? String(raw.sync_error) : undefined,
    isDefault: Boolean(raw.is_default ?? false),
    initialSyncDone:
      typeof raw.initial_sync_done === "boolean" ? raw.initial_sync_done : undefined,
    // EM-T6a and EM-T6b. A field the gateway does not send stays absent.
    importSince: optionalString(raw.import_since),
    onboardingDone:
      typeof raw.onboarding_done === "boolean" ? raw.onboarding_done : undefined,
    importReachedAt: optionalString(raw.import_reached_at),
    importPhase: optionalString(raw.import_phase),
    importCount: optionalCount(raw.import_count),
    importEstimate: optionalCount(raw.import_estimate),
    // EM-S11. Absent with no run in flight.
    rulesJob: mapRulesJob(raw.rules_job),
    sweepJob: mapRulesJob(raw.sweep_job),
    // EM-T6c. Null before the first meter run. A limit the gateway does not
    // send stays absent, and then Email draws no storage UI (EM-T6e).
    storedBytes: optionalCount(raw.stored_bytes),
    storageLimitBytes: optionalCount(raw.storage_limit_bytes) ?? undefined,
    // EM-T8f-1. ISO text with microseconds. The disconnect dialog names the
    // next default from it (EM-T8f-2).
    createdAt: optionalString(raw.created_at),
    // EM-T8g-1. Only an explicit false keeps the mailbox separate. A gateway
    // before EM-T8g-1 sends no field, and each mailbox stays in All inboxes.
    inAllInboxes: raw.in_all_inboxes !== false,
  };
}

/** The run in flight of a mailbox (EM-S11), or undefined. */
function mapRulesJob(v: unknown): EmailAccount["rulesJob"] {
  if (!v || typeof v !== "object") return undefined;
  const job = v as Record<string, unknown>;
  return {
    phase: job.phase === "downloading" ? "downloading" : "processing",
    processed: optionalCount(job.processed) ?? 0,
    total: optionalCount(job.total) ?? 0,
  };
}

/** A slot of 1 to 12, or null when the gateway sent null, or absent. */
function optionalSlot(v: unknown): number | null | undefined {
  if (v === null) return null;
  return typeof v === "number" && Number.isInteger(v) && v >= 1 && v <= 12 ? v : undefined;
}

/** A non-empty string, or null when the gateway sent null, or absent. */
function optionalString(v: unknown): string | null | undefined {
  if (v === null) return null;
  return typeof v === "string" && v ? v : undefined;
}

/** A whole number of zero or more, or null when the gateway sent null, or absent. */
function optionalCount(v: unknown): number | null | undefined {
  if (v === null) return null;
  return typeof v === "number" && Number.isInteger(v) && v >= 0 ? v : undefined;
}

/** Map a backend Email message (snake_case) to frontend Email (camelCase). */
export function mapEmail(raw: Record<string, unknown>): Email {
  const fromRaw = (raw.from_address ?? raw.from ?? {}) as Record<string, unknown>;
  return {
    id: String(raw.id ?? ""),
    providerMessageId: String(raw.provider_message_id ?? ""),
    threadId: raw.thread_id ? String(raw.thread_id) : undefined,
    threadCount: Number(raw.thread_count ?? raw.threadCount ?? 1),
    accountId: String(raw.account_id ?? ""),
    from: {
      name: String(fromRaw.name ?? fromRaw.Name ?? ""),
      email: String(fromRaw.email ?? fromRaw.Email ?? ""),
    },
    to: ((raw.to_addresses ?? raw.to ?? []) as Array<Record<string, unknown>>).map(
      (a) => ({ name: String(a.name ?? a.Name ?? ""), email: String(a.email ?? a.Email ?? "") })
    ),
    cc: ((raw.cc_addresses ?? raw.cc ?? []) as Array<Record<string, unknown>>).map(
      (a) => ({ name: String(a.name ?? ""), email: String(a.email ?? "") })
    ),
    bcc: ((raw.bcc_addresses ?? raw.bcc ?? []) as Array<Record<string, unknown>>).map(
      (a) => ({ name: String(a.name ?? ""), email: String(a.email ?? "") })
    ),
    subject: String(raw.subject ?? ""),
    bodyText: String(raw.body_text ?? raw.bodyText ?? ""),
    bodyHtml: (raw.body_html as string) ?? (raw.bodyHtml as string) ?? undefined,
    // WS-17 EM-S2. Only an explicit true. A gateway with the flag off, or
    // before EM-S1, sends false or nothing, and the pane behaves as before.
    htmlRemote: raw.html_remote === true,
    bodyTruncated: Boolean(raw.body_truncated ?? raw.bodyTruncated ?? false),
    bodyNotice: raw.body_notice ? String(raw.body_notice) : undefined,
    bodyRetry: raw.body_retry === true,
    snippet: String(raw.snippet ?? ""),
    hasAttachments: Boolean(raw.has_attachments ?? raw.hasAttachments ?? false),
    attachments: ((raw.attachments as Array<Record<string, unknown>>) ?? []).map(
      (a) => ({
        id: String(a.id ?? ""),
        filename: String(a.filename ?? ""),
        mimeType: String(a.mime_type ?? a.mimeType ?? "application/octet-stream"),
        sizeBytes: Number(a.size_bytes ?? a.sizeBytes ?? 0),
        downloadUrl: (a.download_url as string) ?? (a.downloadUrl as string) ?? undefined,
      })
    ),
    attachmentsStatus: raw.attachments_status === "failed" ? "failed" : "ok",
    isRead: Boolean(raw.is_read ?? raw.isRead ?? false),
    isStarred: Boolean(raw.is_starred ?? raw.isStarred ?? false),
    isFlagged: Boolean(raw.is_flagged ?? raw.isFlagged ?? false),
    importance: ((): "high" | "normal" | "low" => {
      const v = String(raw.importance ?? "normal").toLowerCase();
      return v === "high" || v === "low" ? v : "normal";
    })(),
    labels: (raw.labels as string[]) ?? [],
    categories: Array.isArray(raw.categories)
      ? (raw.categories as string[]) // real provider categories (Outlook) — keep verbatim
      : ((raw.labels as string[]) ?? []).filter(
          // Falling back to Gmail labels: hide UPPERCASE system labels.
          (l) => !/^[A-Z_]+$/.test(l)
        ),
    folder: String(raw.folder ?? "INBOX"),
    // DIG-3 (task 5254): no date stays null, never "now" (incident 5248).
    receivedAt: raw.received_at ? String(raw.received_at) : null,
    syncedAt: raw.synced_at ? String(raw.synced_at) : new Date().toISOString(),
    snoozedUntil: raw.snoozed_until != null ? String(raw.snoozed_until) : null,
    // Present only on /email/search results.
    rank: raw.rank != null ? Number(raw.rank) : undefined,
    highlight: raw.highlight != null ? String(raw.highlight) : undefined,
    // MIQ-5a: only EMAIL_SEARCH_MEANING_ORGS sends it.
    // No key when the server sends none: the store spreads this over a list
    // row, and `related: undefined` would erase the row's `related: true`.
    ...(raw.related === true ? { related: true } : {}),
    // EM-T8g-3. A gateway before EM-T8g-3 sends no field, and the row then
    // names no other mailbox.
    alsoIn: idList(raw.also_in),
  };
}

/** The non-empty strings of a list, or an empty list for any other value. */
function idList(v: unknown): string[] {
  return Array.isArray(v) ? v.filter((x): x is string => typeof x === "string" && x !== "") : [];
}

// ── Email Accounts ───────────────────────────────────────────────────────

/** Capture an email into the My Tasks inbox (AI drafts the task title +
 *  context server-side; idempotent per email — re-capturing returns the
 *  existing open item). Goes through the tasks proxy, not /api/email. */
export async function captureEmailToTask(
  accountId: string,
  emailId: string
): Promise<{
  title: string;
  created: boolean;
  disposition: string;
  assigneeName: string | null;
  dueAt: string | null;
}> {
  const res = await gatewayFetch<Record<string, unknown>>(
    "/tasks/capture/from-email",
    {
      method: "POST",
      body: JSON.stringify({ account_id: accountId, email_id: emailId }),
    }
  );
  const item = (res.item ?? {}) as Record<string, unknown>;
  return {
    title: String(item.title ?? ""),
    created: Boolean(res.created),
    disposition: String(res.disposition ?? "INBOX"),
    assigneeName: res.assignee_name ? String(res.assignee_name) : null,
    dueAt: res.due_at ? String(res.due_at) : null,
  };
}

// ── Email → Task capture popup (preview → enhance → create) ────────────────
// The editable draft the popup renders. All fields are strings so the popup
// hands the same shape straight back on confirm (dates stay ISO strings, the
// backend parses them). `disposition` is the GTD routing bucket.
export interface TaskCaptureDraft {
  title: string;
  notes: string;
  disposition: string;
  nextAction: string;
  assigneeName: string;
  dueAt: string;
  deferUntil: string;
  context: string;
  /** Full-clarify fields the AI fills for an actionable (NEXT/CALENDAR) capture
   *  so a task filed outside the inbox lands complete. */
  energy: string;
  timeEstimateMins: number | null;
  subtasks: string[];
}

export interface SimilarTask {
  id: string;
  title: string;
  disposition: string;
  reason: "same-thread" | "similar-title";
  score: number;
}

export interface AlreadyCapturedTask {
  id: string;
  title: string;
  disposition: string;
}

export interface TaskCapturePreview {
  alreadyCaptured: AlreadyCapturedTask | null;
  draft: TaskCaptureDraft;
  similar: SimilarTask[];
  fromName: string;
  subject: string;
}

function mapDraft(raw: Record<string, unknown>): TaskCaptureDraft {
  return {
    title: String(raw.title ?? ""),
    notes: String(raw.notes ?? ""),
    disposition: String(raw.disposition ?? "INBOX"),
    nextAction: String(raw.next_action ?? ""),
    assigneeName: String(raw.assignee_name ?? ""),
    dueAt: String(raw.due_at ?? ""),
    deferUntil: String(raw.defer_until ?? ""),
    context: String(raw.context ?? ""),
    energy: String(raw.energy ?? ""),
    timeEstimateMins:
      raw.time_estimate_mins == null ? null : Number(raw.time_estimate_mins),
    subtasks: Array.isArray(raw.subtasks)
      ? raw.subtasks.map((s) => String(s))
      : [],
  };
}

function draftToWire(d: TaskCaptureDraft): Record<string, unknown> {
  return {
    title: d.title,
    notes: d.notes,
    disposition: d.disposition,
    next_action: d.nextAction,
    assignee_name: d.assigneeName,
    due_at: d.dueAt,
    defer_until: d.deferUntil,
    context: d.context,
    energy: d.energy,
    time_estimate_mins: d.timeEstimateMins,
    subtasks: d.subtasks,
  };
}

/** Step 1 — open the popup: subject-derived default title + "you may already
 *  have this" (same-thread / fuzzy-title) list. No LLM, no write. */
export async function previewEmailCapture(
  accountId: string,
  emailId: string
): Promise<TaskCapturePreview> {
  const res = await gatewayFetch<Record<string, unknown>>(
    "/tasks/capture/from-email/preview",
    {
      method: "POST",
      body: JSON.stringify({ account_id: accountId, email_id: emailId }),
    }
  );
  const ac = res.already_captured as Record<string, unknown> | null;
  return {
    alreadyCaptured: ac
      ? {
          id: String(ac.id ?? ""),
          title: String(ac.title ?? ""),
          disposition: String(ac.disposition ?? "INBOX"),
        }
      : null,
    draft: mapDraft((res.draft ?? {}) as Record<string, unknown>),
    similar: ((res.similar ?? []) as Record<string, unknown>[]).map((s) => ({
      id: String(s.id ?? ""),
      title: String(s.title ?? ""),
      disposition: String(s.disposition ?? "INBOX"),
      reason: (s.reason === "same-thread" ? "same-thread" : "similar-title"),
      score: Number(s.score ?? 0),
    })),
    fromName: String(res.from_name ?? ""),
    subject: String(res.subject ?? ""),
  };
}

/** Step 2 — "Enhance with AI": the LLM reads the whole email + thread and
 *  returns a routed draft. Still no write. */
export async function enhanceEmailCapture(
  accountId: string,
  emailId: string
): Promise<{ draft: TaskCaptureDraft; usedLlm: boolean; assigneeResolved: string | null }> {
  const res = await gatewayFetch<Record<string, unknown>>(
    "/tasks/capture/from-email/enhance",
    {
      method: "POST",
      body: JSON.stringify({ account_id: accountId, email_id: emailId }),
    }
  );
  return {
    draft: mapDraft((res.draft ?? {}) as Record<string, unknown>),
    usedLlm: Boolean(res.used_llm),
    assigneeResolved: res.assignee_resolved ? String(res.assignee_resolved) : null,
  };
}

/** Step 3 — confirm: write the (possibly edited) task. Idempotent per email. */
export async function createEmailCapture(
  accountId: string,
  emailId: string,
  draft: TaskCaptureDraft
): Promise<{
  title: string;
  created: boolean;
  disposition: string;
  assigneeName: string | null;
  dueAt: string | null;
}> {
  const res = await gatewayFetch<Record<string, unknown>>(
    "/tasks/capture/from-email/create",
    {
      method: "POST",
      body: JSON.stringify({
        account_id: accountId,
        email_id: emailId,
        draft: draftToWire(draft),
      }),
    }
  );
  const item = (res.item ?? {}) as Record<string, unknown>;
  return {
    title: String(item.title ?? ""),
    created: Boolean(res.created),
    disposition: String(res.disposition ?? "INBOX"),
    assigneeName: res.assignee_name ? String(res.assignee_name) : null,
    dueAt: res.due_at ? String(res.due_at) : null,
  };
}

// ── Commitment capture (a reply I SENT that promises a future action) ─────────
// Keyed on the reply's (thread_id, body, subject) rather than an email_id,
// because the just-sent message usually isn't mirrored locally yet. `detect`
// runs the commitment gate on send; `create` writes the confirmed task. Both
// feed the SAME TaskCaptureModal UI as an inbound capture.

export interface CommitmentDetection {
  isCommitment: boolean;
  draft: TaskCaptureDraft | null;
  similar: SimilarTask[];
  alreadyCaptured: AlreadyCapturedTask | null;
}

/** Detect on send: does the reply I just sent commit me to a task? Returns a
 *  routed draft for the popup when it does; isCommitment=false → no popup. */
export async function detectReplyCommitment(params: {
  accountId: string;
  threadId: string;
  body: string;
  subject?: string;
  replyToMessageId?: string | null;
  /** On send this stays false (fast: reply body only). "Enhance with AI" sets it
   *  true so the LLM reviews the whole conversation for a richer draft. */
  includeThread?: boolean;
}): Promise<CommitmentDetection> {
  const res = await gatewayFetch<Record<string, unknown>>(
    "/tasks/capture/from-reply/detect",
    {
      method: "POST",
      body: JSON.stringify({
        account_id: params.accountId,
        thread_id: params.threadId,
        body: params.body,
        subject: params.subject ?? "",
        reply_to_message_id: params.replyToMessageId ?? null,
        include_thread: params.includeThread ?? false,
      }),
    }
  );
  const ac = res.already_captured as Record<string, unknown> | null;
  return {
    isCommitment: Boolean(res.is_commitment),
    draft: res.draft
      ? mapDraft(res.draft as Record<string, unknown>)
      : null,
    similar: ((res.similar ?? []) as Record<string, unknown>[]).map((s) => ({
      id: String(s.id ?? ""),
      title: String(s.title ?? ""),
      disposition: String(s.disposition ?? "INBOX"),
      reason: s.reason === "same-thread" ? "same-thread" : "similar-title",
      score: Number(s.score ?? 0),
    })),
    alreadyCaptured: ac
      ? {
          id: String(ac.id ?? ""),
          title: String(ac.title ?? ""),
          disposition: String(ac.disposition ?? "INBOX"),
        }
      : null,
  };
}

/** Confirm the commitment popup: write the (edited) task, link it to the thread,
 *  and tag the thread "Task". Idempotent per thread. */
export async function createReplyCommitment(params: {
  accountId: string;
  threadId: string;
  subject?: string;
  body?: string;
  replyToMessageId?: string | null;
  draft: TaskCaptureDraft;
}): Promise<{
  title: string;
  created: boolean;
  disposition: string;
  assigneeName: string | null;
  dueAt: string | null;
}> {
  const res = await gatewayFetch<Record<string, unknown>>(
    "/tasks/capture/from-reply/create",
    {
      method: "POST",
      body: JSON.stringify({
        account_id: params.accountId,
        thread_id: params.threadId,
        subject: params.subject ?? "",
        body: params.body ?? "",
        reply_to_message_id: params.replyToMessageId ?? null,
        draft: draftToWire(params.draft),
      }),
    }
  );
  const item = (res.item ?? {}) as Record<string, unknown>;
  return {
    title: String(item.title ?? ""),
    created: Boolean(res.created),
    disposition: String(res.disposition ?? "INBOX"),
    assigneeName: res.assignee_name ? String(res.assignee_name) : null,
    dueAt: res.due_at ? String(res.due_at) : null,
  };
}

export async function listEmailAccounts(): Promise<EmailAccount[]> {
  const raw = await gatewayFetch<Record<string, unknown>[]>("/email/accounts");
  return (raw ?? []).map(mapAccount);
}

export interface CreateEmailAccountParams {
  // IMAP only: the gateway refuses gmail and microsoft here with a 403, and
  // an OAuth mailbox connects through /email/oauth (EM-G7 review round 1).
  provider: "imap";
  emailAddress: string;
  label?: string;
  credentials: Record<string, unknown>;
  /** The import range, 0 to 6 months (D-EM-10, task 5225). */
  importMonths?: number;
}

export async function createEmailAccount(
  params: CreateEmailAccountParams
): Promise<EmailAccount> {
  const body: Record<string, unknown> = {
    provider: params.provider,
    email_address: params.emailAddress,
    label: params.label ?? "",
    credentials: params.credentials,
  };
  if (isImportMonths(params.importMonths)) body.import_months = params.importMonths;
  const raw = await gatewayFetch<Record<string, unknown>>(
    "/email/accounts",
    { method: "POST", body: JSON.stringify(body) }
  );
  return mapAccount(raw);
}

/**
 * The public facts of a mail app (EM-T3b, EM-G8 item 6). Microsoft builds the
 * admin-consent link from them, and Google shows the client ID to a
 * Workspace admin. `null` when the deployment has no app or the read fails.
 * While `EMAIL_GMAIL_CONNECT` is off, Gmail answers 503, so `null` (D-EM-36).
 */
export async function getMailAppInfo(
  provider: ConnectProviderId = "microsoft",
): Promise<MailAppInfo | null> {
  try {
    const raw = await gatewayFetch<Record<string, unknown>>(`/email/oauth/${provider}/app`);
    return mapMailAppInfo(raw);
  } catch {
    return null;
  }
}

/**
 * The capability read of the connect flow (WS-17 EM-G8, D-EM-35, D-EM-36).
 *
 * `GET /email/oauth/providers` answers `{"microsoft": bool, "gmail": bool}`
 * (EM-G7 item 8). The email catch-all of the BFF proxies it. A failed read
 * is `null`: a network error, a 404 from a gateway without EM-G7, a 403, or
 * an answer of another shape. `liveProviders(null)` keeps Microsoft live and
 * Gmail "Coming soon", so the read fails closed for Gmail.
 */
export async function getConnectProviders(): Promise<ProviderAvailability | null> {
  try {
    return mapProviderAvailability(await gatewayFetch<unknown>("/email/oauth/providers"));
  } catch {
    return null;
  }
}

export async function deleteEmailAccount(id: string): Promise<void> {
  await gatewayFetch(`/email/accounts/${id}`, { method: "DELETE" });
}

/** Make this account the user's default mailbox (the inbox the UI opens on). */
export async function setDefaultEmailAccount(id: string): Promise<EmailAccount> {
  const raw = await gatewayFetch<Record<string, unknown>>(
    `/email/accounts/${id}/default`,
    { method: "POST" }
  );
  return mapAccount(raw);
}

/**
 * For each address, the mailbox of the member that last wrote to it (EM-T8c).
 * The From row warns "You usually write to this person from <label>". A
 * failure answers {}, because a warning never stops the composer.
 */
export async function getSentFrom(emails: string[]): Promise<Record<string, string>> {
  const wanted = Array.from(
    new Set(emails.map((e) => e.trim().toLowerCase()).filter((e) => e.includes("@"))),
  ).slice(0, 20);
  if (wanted.length === 0) return {};
  try {
    const raw = await gatewayFetch<Record<string, unknown>>(
      `/email/contacts/sent-from?${new URLSearchParams({ emails: wanted.join(",") }).toString()}`,
    );
    const out: Record<string, string> = {};
    for (const [k, v] of Object.entries(raw || {})) if (typeof v === "string") out[k] = v;
    return out;
  } catch {
    return {};
  }
}

export async function updateEmailAccount(
  id: string,
  updates: Partial<Pick<EmailAccount, "label" | "syncEnabled" | "onboardingDone" | "colorSlot" | "inAllInboxes">> & {
    /** IMAP only, 1 to 6: import older mail. It goes alone (task 5225). */
    importMonths?: number;
  }
): Promise<EmailAccount> {
  // Map camelCase → snake_case for the backend PATCH
  const body: Record<string, unknown> = {};
  if (updates.label !== undefined) body.label = updates.label;
  // EM-T8b: the slot of the mailbox chip, 1 to 12. A blank label above goes
  // back to the default label of the gateway.
  if (updates.colorSlot !== undefined && updates.colorSlot !== null) body.color_slot = updates.colorSlot;
  if (updates.syncEnabled !== undefined) body.sync_enabled = updates.syncEnabled;
  // EM-T6d item 11: true closes the guided setup for good (EM-T6a stores
  // `onboarding_done_at`). The handler keeps its owner predicate.
  if (updates.onboardingDone !== undefined) body.onboarding_done = updates.onboardingDone;
  // EM-T8g-2: false keeps the mailbox separate, and true puts it back in All
  // inboxes (D-EM-28). The gateway takes a strict boolean.
  if (updates.inAllInboxes !== undefined) body.in_all_inboxes = updates.inAllInboxes;
  if (updates.importMonths !== undefined) body.import_months = updates.importMonths;
  const raw = await gatewayFetch<Record<string, unknown>>(
    `/email/accounts/${id}`,
    { method: "PATCH", body: JSON.stringify(body) }
  );
  return mapAccount(raw);
}

/**
 * "Keep separate" (false) or "Show in All inboxes" (true), through
 * `PATCH /email/accounts/{id}` (EM-T8g-2, D-EM-28). The store calls this, so
 * no file outside `api.ts`, `mailbox.ts` and `types.ts` names the flag.
 */
export function setMailboxPooled(id: string, pooled: boolean): Promise<EmailAccount> {
  return updateEmailAccount(id, { inAllInboxes: pooled });
}

// ── Remove older mail from Metorite (EM-T6e, spec §10.4.7) ───────────────

/**
 * A count that the answer must carry: a finite number of 0 or more. Any
 * other value throws (EM-T6e review round 1). The proxy sends `{}` for a 200
 * body that it cannot read, and a missing count must never read as 0.
 * A thrown preview is a failed count. A thrown removal has no `status`, so
 * the dialog starts the D1 follow-up, and that finds the true count.
 */
function requiredCount(raw: Record<string, unknown> | undefined, field: string): number {
  const v = raw?.[field];
  if (typeof v !== "number" || !Number.isFinite(v) || v < 0) {
    throw new Error(`The answer has no count in "${field}".`);
  }
  return v;
}

/**
 * The count and the bytes of the mail of one mailbox received before
 * `before` (EM-T6c). It writes nothing. `before` is an ISO instant.
 *
 * ⚠️ The value is encoded. The gateway answers `before` as Python ISO text,
 * `2026-09-04T18:30:00+00:00`, and the D1 follow-up sends that text back.
 * A bare `+` in a query is a space, so the gateway would answer 400.
 */
export async function previewOlderMail(accountId: string, before: string): Promise<OlderMailPreview> {
  const raw = await gatewayFetch<Record<string, unknown>>(
    `/email/accounts/${encodeURIComponent(accountId)}/storage/older?before=${encodeURIComponent(before)}`,
  );
  return {
    before: String(raw?.before ?? before),
    messages: requiredCount(raw, "messages"),
    bytes: requiredCount(raw, "bytes"),
  };
}

/**
 * Remove the mail of one mailbox received before `before`, from Metorite
 * only (EM-T6c, D-EM-14). The mailbox at the provider does not change. A
 * thrown error keeps the `status` of `gatewayFetch`, so the dialog can tell a
 * 409 from a proxy timeout (D1).
 */
export async function removeOlderMail(accountId: string, before: string): Promise<RemoveOlderResult> {
  const raw = await gatewayFetch<Record<string, unknown>>(
    `/email/accounts/${encodeURIComponent(accountId)}/storage/remove-older`,
    { method: "POST", body: JSON.stringify({ before }) },
  );
  return {
    before: String(raw?.before ?? before),
    removed: requiredCount(raw, "removed"),
    storedBytes: optionalCount(raw?.stored_bytes) ?? null,
    storageLimitBytes: requiredCount(raw, "storage_limit_bytes"),
  };
}

// ── The mail history of a mailbox (HIST-3, task 5264, spec §14.4.5b) ──────

/**
 * True when the extend act is on for this mailbox and this member. It sends
 * `HISTORY_PROBE_BODY` (`{}`) to the extend route. That body names no start,
 * so the route never writes: it answers 404 while `EMAIL_HISTORY_EXTEND` is
 * off or for a mailbox that the member does not manage, else 422 with
 * `ONE_START_DETAIL`. `historyProbeOn` reads the answer. A failure reads as
 * off, so a dark feature stays dark.
 */
export async function probeMailHistory(accountId: string): Promise<boolean> {
  try {
    await gatewayFetch<unknown>(
      `/email/accounts/${encodeURIComponent(accountId)}/import/extend`,
      { method: "POST", body: JSON.stringify(HISTORY_PROBE_BODY) },
    );
  } catch (e) {
    const err = e as { status?: number; detail?: unknown };
    return historyProbeOn(err.status, err.detail);
  }
  return false;
}

/** Extend the window of a mailbox to an earlier start (HIST-2). A refusal
 *  throws with the `detail` of the route as its message. */
export async function extendMailHistory(
  accountId: string,
  body: { months: number } | { since: string },
): Promise<void> {
  await gatewayFetch<unknown>(
    `/email/accounts/${encodeURIComponent(accountId)}/import/extend`,
    { method: "POST", body: JSON.stringify(body) },
  );
}

/** Stop the run of older mail of a mailbox (HIST-2, end 2). */
export async function stopMailHistory(accountId: string): Promise<void> {
  await gatewayFetch<unknown>(
    `/email/accounts/${encodeURIComponent(accountId)}/import/stop`,
    { method: "POST" },
  );
}

/**
 * The estimate of each window (HIST-1, EM-S7), with `since` as the custom
 * choice. Null when the route answers 404, because its flag is off. Each
 * other failure throws. `signal` ends the request at the client timeout.
 */
export async function fetchImportEstimate(
  accountId: string,
  since: string,
  signal?: AbortSignal,
): Promise<ImportEstimate | null> {
  let raw: Record<string, unknown>;
  try {
    raw = await gatewayFetch<Record<string, unknown>>(
      `/email/accounts/${encodeURIComponent(accountId)}/import/estimate?since=${encodeURIComponent(since)}`,
      { signal },
    );
  } catch (e) {
    if ((e as { status?: number }).status === 404) return null;
    throw e;
  }
  const choices = Array.isArray(raw?.choices) ? (raw.choices as Array<Record<string, unknown>>) : [];
  return {
    maxDays: optionalCount(raw?.max_days) ?? 180,
    choices: choices.map((c) => ({
      months: typeof c.months === "number" ? c.months : null,
      since: String(c.since ?? ""),
      messages: optionalCount(c.messages) ?? null,
    })),
  };
}

// ── Folders ──────────────────────────────────────────────────────────────

export interface EmailFolderRaw {
  provider_folder_id: string;
  name: string;
  type: string; // 'system' | 'user'
  message_count: number;
  unread_count: number;
}

export async function listEmailFolders(
  accountId: string
): Promise<EmailFolderRaw[]> {
  return gatewayFetch<EmailFolderRaw[]>(
    `/email/accounts/${accountId}/folders`
  );
}

/** Create (or reuse) a folder/label on the account; returns the folder. */
export async function createEmailFolder(
  accountId: string,
  name: string
): Promise<EmailFolderRaw> {
  return gatewayFetch<EmailFolderRaw>(
    `/email/accounts/${accountId}/folders`,
    { method: "POST", body: JSON.stringify({ name }) }
  );
}

// ── Emails ───────────────────────────────────────────────────────────────

export interface ListEmailsParams {
  accountId?: string;
  folder?: string;
  /** Filter to messages carrying this label/category. */
  label?: string;
  /** Filter to messages whose SENDER has this category (email_senders) —
   *  the always-on categorizer that also powers the Email Cleaner. */
  senderCategory?: string;
  query?: string;
  /** Collapse to one row per conversation (default true for the mailbox browse —
   *  the human list reads at thread level). Pass false for a per-message list. */
  collapse?: boolean;
  page?: number;
  pageSize?: number;
}

export interface ListEmailsResponse {
  emails: Email[];
  total: number;
  page: number;
  pageSize: number;
}

export async function listEmails(
  params: ListEmailsParams = {}
): Promise<ListEmailsResponse> {
  const searchParams = new URLSearchParams();
  if (params.accountId) searchParams.set("account_id", params.accountId);
  if (params.folder) searchParams.set("folder", params.folder);
  if (params.label) searchParams.set("label", params.label);
  if (params.senderCategory) searchParams.set("sender_category", params.senderCategory);
  if (params.query) searchParams.set("query", params.query);
  // Default to conversation-collapsed rows for the browse; callers that need a
  // per-message list (none in the app today) can pass collapse:false.
  if (params.collapse !== false) searchParams.set("collapse", "true");
  if (params.page) searchParams.set("page", String(params.page));
  if (params.pageSize) searchParams.set("page_size", String(params.pageSize));

  const raw = await gatewayFetch<{
    emails: Record<string, unknown>[];
    total: number;
    page: number;
    page_size: number;
  }>(`/email/messages?${searchParams.toString()}`);

  return {
    emails: (raw.emails ?? []).map(mapEmail),
    total: raw.total ?? 0,
    page: raw.page ?? 1,
    pageSize: raw.page_size ?? 50,
  };
}

/** What the current folder actually contains, so the chip row can offer only
 *  the filters with mail behind them. */
export interface MessageFacets {
  folder: string;
  total: number;
  unread: number;
  uncategorized: number;
  /** Lowercased rule label → count. */
  labels: Record<string, number>;
  /** The mail of the marked Needs Reply threads of the view (APR-4). The
   *  server sends it only for an org of EMAIL_APPROVAL_ASK_ORGS. A top-level
   *  key, never a key of `labels`, so no rule label can take it. */
  approval_mark?: number;
}

export async function getMessageFacets(
  accountId: string | null,
  folder: string
): Promise<MessageFacets> {
  const sp = new URLSearchParams({ folder });
  if (accountId) sp.set("account_id", accountId);
  return gatewayFetch(`/email/messages/facets?${sp}`);
}

export interface ContactSuggestion {
  email: string;
  name: string;
}

/** Recipient autocomplete: known correspondents matching `q` (address or
 *  display name) — people you've sent to, the learned contacts directory, and
 *  known senders, strongest first. Best-effort ([] on failure). */
export async function suggestContacts(
  accountId: string | null | undefined,
  q: string,
  limit = 8
): Promise<ContactSuggestion[]> {
  const sp = new URLSearchParams({ q, limit: String(limit) });
  if (accountId) sp.set("account_id", accountId);
  return gatewayFetch(`/email/contacts/suggest?${sp}`);
}

export interface SearchEmailsParams {
  /** Search text (websearch syntax). Optional: a filters-only search (tag pills,
   *  from/to, unread/…) with no typed text is a first-class query. */
  q?: string;
  /** Omit to search across ALL of the user's accounts (default). */
  accountId?: string;
  /** Scope: a folder key, "all" (everything but junk/trash), or "starred".
   *  Omit to search across every folder. */
  folder?: string;
  label?: string;
  /** Tag pills. A message must carry ALL of them (each pill narrows). Matched
   *  against user labels OR rule-engine categories ("Reply", "Newsletter"). */
  labels?: string[];
  /** Only mail carrying NONE of the rule-engine labels — the complement of the
   *  tag pills, and the same definition the Email Cleaner uses. */
  uncategorized?: boolean;
  /** `from:` pill — substring match on the sender's address or display name. */
  fromAddr?: string;
  /** `to:` pill — substring match on any To/Cc recipient. */
  toAddr?: string;
  senderCategory?: string;
  isRead?: boolean;
  isStarred?: boolean;
  hasAttachments?: boolean;
  receivedAfter?: string;
  receivedBefore?: string;
  /** Provider importance: "high" | "normal" | "low". */
  importance?: string;
  /** `is:approval` pill: only the mail of marked Needs Reply threads. */
  approval?: boolean;
  /** Ask for semantic (vector) re-ranking. The server honours it only when
   *  semantic search is enabled + embeddings exist; otherwise it returns pure
   *  lexical results and `hybrid: false`. */
  hybrid?: boolean;
  /** Skip message bodies. For list rows that only render subject + snippet —
   *  a page of HTML-heavy mail is megabytes otherwise. */
  light?: boolean;
  page?: number;
  pageSize?: number;
}

export interface SearchEmailsResult extends ListEmailsResponse {
  /** True when the server actually applied semantic re-ranking. */
  hybrid: boolean;
  /** True when no mail held every word, so the server searched for ANY word. */
  broadened: boolean;
  /** MIQ-5a: the rows of page 1 that only their meaning found. `total` does
   *  not count them. 0 when the server added none. */
  relatedCount: number;
}

/** Ranked search over the user's email — the query surface behind the search bar.
 *  Distinct from listEmails (a plain folder list): results are relevance-ordered
 *  and each carries a highlighted `highlight` snippet. Accepts websearch syntax
 *  ("quoted phrase", OR, -exclude) plus the scope + pill filters the search bar
 *  composes. With no `q` it's a filters-only search, ordered newest-first. */
export async function searchEmails(
  params: SearchEmailsParams
): Promise<SearchEmailsResult> {
  const sp = new URLSearchParams();
  if (params.q?.trim()) sp.set("q", params.q.trim());
  if (params.accountId) sp.set("account_id", params.accountId);
  if (params.folder) sp.set("folder", params.folder);
  if (params.label) sp.set("label", params.label);
  // Repeated ?labels=…&labels=… — FastAPI reads it as a list.
  for (const t of params.labels ?? []) {
    if (t.trim()) sp.append("labels", t.trim());
  }
  if (params.fromAddr?.trim()) sp.set("from_addr", params.fromAddr.trim());
  if (params.toAddr?.trim()) sp.set("to_addr", params.toAddr.trim());
  if (params.senderCategory) sp.set("sender_category", params.senderCategory);
  if (params.isRead != null) sp.set("is_read", String(params.isRead));
  if (params.isStarred != null) sp.set("is_starred", String(params.isStarred));
  if (params.hasAttachments != null)
    sp.set("has_attachments", String(params.hasAttachments));
  if (params.uncategorized) sp.set("uncategorized", "true");
  if (params.receivedAfter) sp.set("received_after", params.receivedAfter);
  if (params.receivedBefore) sp.set("received_before", params.receivedBefore);
  if (params.importance) sp.set("importance", params.importance);
  if (params.approval) sp.set("approval", "true");
  if (params.hybrid) sp.set("hybrid", "true");
  if (params.light) sp.set("light", "true");
  if (params.page) sp.set("page", String(params.page));
  if (params.pageSize) sp.set("page_size", String(params.pageSize));

  const raw = await gatewayFetch<{
    emails: Record<string, unknown>[];
    total: number;
    page: number;
    page_size: number;
    hybrid?: boolean;
    broadened?: boolean;
    related_count?: number;
  }>(`/email/search?${sp.toString()}`);

  return {
    emails: (raw.emails ?? []).map(mapEmail),
    total: raw.total ?? 0,
    page: raw.page ?? 1,
    pageSize: raw.page_size ?? 50,
    hybrid: Boolean(raw.hybrid),
    broadened: Boolean(raw.broadened),
    relatedCount: Number(raw.related_count ?? 0),
  };
}

export async function getEmail(id: string): Promise<Email> {
  const raw = await gatewayFetch<Record<string, unknown>>(`/email/messages/${id}`);
  return mapEmail(raw);
}

/** All messages in a conversation (across folders), oldest-first. */
export async function listThread(
  accountId: string | undefined,
  threadId: string
): Promise<Email[]> {
  const sp = new URLSearchParams();
  if (accountId) sp.set("account_id", accountId);
  sp.set("thread_id", threadId);
  sp.set("page_size", "100");
  const raw = await gatewayFetch<{ emails: Record<string, unknown>[] }>(
    `/email/messages?${sp.toString()}`
  );
  return (raw.emails ?? []).map(mapEmail);
}

export interface BackfillResult {
  synced: number;
  next_page_token: string | null;
  exhausted: boolean;
}

/** Page further back through the provider's history for a folder. */
export async function backfillFolder(
  accountId: string,
  folder: string,
  pageToken?: string | null
): Promise<BackfillResult> {
  return gatewayFetch<BackfillResult>(
    `/email/accounts/${accountId}/backfill`,
    {
      method: "POST",
      body: JSON.stringify({
        folder,
        page_token: pageToken ?? null,
        max_pages: 3,
      }),
    }
  );
}

// ── Full-body fetch (for truncated messages) ────────────────────────────

export interface FullBodyResponse {
  message_id: string;
  body_text: string;
  body_html: string | null;
  subject: string;
  from: string;
}

export async function fetchFullBody(id: string): Promise<FullBodyResponse> {
  return gatewayFetch<FullBodyResponse>(`/email/messages/${id}/full-body`);
}

// ── The HTML that the provider holds (WS-17 EM-S2, §14.4.2) ───────────────

/** Where the HTML came from, as the gateway says it. */
export type MessageHtmlSource = "stored" | "cache" | "provider" | "none";

export interface MessageHtml {
  messageId: string;
  /** The raw HTML. Null for a plain-text message (`source: "none"`). */
  bodyHtml: string | null;
  source: MessageHtmlSource;
}

/**
 * The cache key of the HTML of one message in `dataCache`. The open of the
 * pane and the prefetch of the list both use it, so a row that the prefetch
 * holds paints its HTML at once. The key has no `prefetch` part on purpose:
 * one message has one HTML.
 */
export function messageHtmlKey(id: string): string {
  return `/email/messages/${encodeURIComponent(id)}/html`;
}

/**
 * The HTML of one message, from `GET /email/messages/{id}/html` (EM-S1). The
 * ONE fetch of that route in the app. The pane calls it with no option, and
 * the prefetch of the list calls it with `prefetch: true`, which the gateway
 * may refuse with a 503 and `Retry-After` under load. An error carries
 * `status`, and `retryAfter` in seconds when the gateway sent one. The caller
 * renders the HTML through `MessageContent`, never by itself.
 */
export async function fetchMessageHtml(
  id: string,
  opts: { prefetch?: boolean } = {}
): Promise<MessageHtml> {
  const path = messageHtmlKey(id) + (opts.prefetch ? "?prefetch=1" : "");
  const raw = await gatewayFetch<Record<string, unknown>>(path);
  const html = typeof raw?.body_html === "string" && raw.body_html ? raw.body_html : null;
  const source = raw?.source;
  return {
    messageId: String(raw?.message_id ?? id),
    bodyHtml: html,
    source:
      source === "stored" || source === "cache" || source === "provider"
        ? source
        : "none",
  };
}

export async function updateEmail(
  id: string,
  updates: Partial<Pick<Email, "isRead" | "isStarred" | "isFlagged" | "folder" | "labels">>
): Promise<Email> {
  // Map camelCase → snake_case for the backend PATCH
  const body: Record<string, unknown> = {};
  if (updates.isRead !== undefined) body.is_read = updates.isRead;
  if (updates.isStarred !== undefined) body.is_starred = updates.isStarred;
  if (updates.isFlagged !== undefined) body.is_flagged = updates.isFlagged;
  if (updates.folder !== undefined) body.folder = updates.folder;
  if (updates.labels !== undefined) body.labels = updates.labels;
  const raw = await gatewayFetch<Record<string, unknown>>(
    `/email/messages/${id}`,
    { method: "PATCH", body: JSON.stringify(body) }
  );
  return mapEmail(raw);
}

/** User-applicable labels/categories (name + colour) for an account. */
export async function listLabels(accountId: string): Promise<LabelInfo[]> {
  const raw = await gatewayFetch<{ name: string; color: string | null }[]>(
    `/email/accounts/${accountId}/labels`
  );
  return raw.map((l) => ({ name: l.name, color: l.color ?? null }));
}

/** Set a label/category's colour on the provider (syncs to the real mailbox).
 *  `color` is a canonical preset token ('preset0'..'preset24'). */
export async function setLabelColor(
  accountId: string,
  name: string,
  color: string
): Promise<LabelInfo> {
  return gatewayFetch<LabelInfo>(`/email/accounts/${accountId}/labels`, {
    method: "PATCH",
    body: JSON.stringify({ name, color }),
  });
}

/** Add/remove labels (by name) on a message; syncs to the provider. */
export async function updateEmailLabels(
  id: string,
  add: string[],
  remove: string[]
): Promise<Email> {
  const body: Record<string, unknown> = {};
  if (add.length) body.add_labels = add;
  if (remove.length) body.remove_labels = remove;
  const raw = await gatewayFetch<Record<string, unknown>>(
    `/email/messages/${id}`,
    { method: "PATCH", body: JSON.stringify(body) }
  );
  return mapEmail(raw);
}

export async function deleteEmail(id: string): Promise<void> {
  await gatewayFetch(`/email/messages/${id}`, { method: "DELETE" });
  forgetUnsure(id);
  // The message can be the draft of a chat reply card. The card reads its
  // state again at once (owner report, 2026-11-03).
  announceDraftLeft(id);
}

// ── Attachments ────────────────────────────────────────────────────────────

export function getAttachmentDownloadUrl(attachmentId: string): string {
  return `/api/email/attachments/${attachmentId}/download`;
}

// ── Send ─────────────────────────────────────────────────────────────────

export interface SendAttachment {
  filename: string;
  mimeType: string;
  /** base64-encoded file content (no data: prefix). */
  contentB64: string;
}

/** Attach a file from an agent workspace by path (no base64 round-trip) —
 *  e.g. an AI-generated artifact the email assistant (or a sub-agent) produced. */
export interface ArtifactAttachmentRef {
  path: string;
  name?: string;
  /** Source agent workspace (defaults to email-assistant on the backend). */
  agent?: string;
}

export interface SendEmailParams {
  accountId: string;
  to: string[];
  cc?: string[];
  bcc?: string[];
  subject: string;
  bodyText: string;
  bodyHtml?: string;
  replyToMessageId?: string;
  /** What the mail is, for its signature (WS-17 SG-5c). Absent, the gateway
   *  reads a mail with `replyToMessageId` as a reply, and any other as new. */
  kind?: MailKind;
  attachments?: SendAttachment[];
  /** Workspace artifacts to attach (resolved to bytes server-side). */
  artifacts?: ArtifactAttachmentRef[];
}

/**
 * The ONE mapper of a picked file to the wire shape of the gateway model
 * `SendAttachment`. `sendEmail` and `saveDraft` both use it. Task 4965: the
 * draft save sent the names of this app, so each file answered 422.
 */
function toWireAttachment(a: SendAttachment) {
  return {
    filename: a.filename,
    mime_type: a.mimeType || "application/octet-stream",
    content_b64: a.contentB64,
  };
}

export async function sendEmail(params: SendEmailParams): Promise<{ id: string }> {
  // Map camelCase → snake_case for the backend
  const body: Record<string, unknown> = {
    account_id: params.accountId,
    to: params.to,
    subject: params.subject,
    body_text: params.bodyText,
  };
  if (params.cc) body.cc = params.cc;
  if (params.bcc) body.bcc = params.bcc;
  if (params.bodyHtml) body.body_html = params.bodyHtml;
  if (params.replyToMessageId) body.reply_to_message_id = params.replyToMessageId;
  if (params.kind) body.kind = params.kind;
  if (params.attachments?.length) {
    body.attachments = params.attachments.map(toWireAttachment);
  }
  if (params.artifacts?.length) {
    body.artifacts = params.artifacts.map((a) => ({
      path: a.path,
      name: a.name,
      agent: a.agent,
    }));
  }
  return gatewayFetch<{ id: string }>("/email/send", {
    method: "POST",
    body: JSON.stringify(body),
  });
}

/** Read a File into a base64 string (no data: prefix) for sendEmail attachments. */
export function fileToSendAttachment(file: File): Promise<SendAttachment> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => {
      const result = String(reader.result || "");
      const comma = result.indexOf(",");
      resolve({
        filename: file.name,
        mimeType: file.type || "application/octet-stream",
        // An empty file can read as "data:" with no comma: it has no bytes.
        contentB64: comma >= 0 ? result.slice(comma + 1) : "",
      });
    };
    reader.onerror = () => reject(reader.error);
    reader.readAsDataURL(file);
  });
}

// ── Sync ─────────────────────────────────────────────────────────────────

export async function triggerSync(accountId: string): Promise<{ ok: boolean }> {
  return gatewayFetch<{ ok: boolean }>("/email/sync", {
    method: "POST",
    body: JSON.stringify({ account_id: accountId }),
  });
}

/** What a Hard resync of a mailbox does now. The gateway owns the words, so
 *  this dialog and the chat card say the same (EM-T6h). */
export interface HardResyncPlan {
  /** False when the mailbox cannot have one now. `reason` says why. */
  allowed: boolean;
  reason: string | null;
  /** The confirm, one paragraph for each item. */
  lines: string[];
}

export async function getHardResyncPlan(accountId: string): Promise<HardResyncPlan> {
  return gatewayFetch<HardResyncPlan>(`/email/accounts/${accountId}/hard-resync`);
}

/** Delete the stored mail and read it again (EM-T6h). It answers when the read
 *  starts. A refusal is a 409 with its reason, and it deleted nothing. */
export async function hardResyncAccount(accountId: string): Promise<{ started: boolean }> {
  return gatewayFetch(`/email/accounts/${accountId}/resync?purge=true`, { method: "POST" });
}

/** Force a COMPLETE re-sync from the provider. It deletes nothing first. */
export async function resyncAccount(
  accountId: string,
): Promise<{ resynced: boolean; purged: boolean; messages_synced: number | null }> {
  return gatewayFetch(
    `/email/accounts/${accountId}/resync?purge=false`,
    { method: "POST" },
  );
}

// ── Drafts ───────────────────────────────────────────────────────────────

/** Save an explicit (user-edited) reply body to the provider Drafts folder. */
export async function saveDraftText(
  accountId: string,
  messageId: string,
  body: string,
): Promise<{ created: boolean; id?: string }> {
  const out = await gatewayFetch<{ created: boolean; id?: string }>("/email/drafts/save", {
    method: "POST",
    body: JSON.stringify({
      account_id: accountId,
      message_id: messageId,
      body,
    }),
  });
  // A new text can take the row id of a stuck draft. It did not go yet, so the Email
  // app can send it. The chat card asks `replyWentOut` before it saves (task 6779).
  if (out?.id) {
    _answers.set(out.id, messageId);
    _sentStays.delete(out.id);
  }
  return out;
}

export interface SaveDraftParams {
  accountId: string;
  /** Local id of an existing draft to UPDATE in place (omit to create a new one). */
  draftId?: string;
  /** Local id of the message being replied to (creates a threaded reply draft). */
  replyToMessageId?: string;
  to?: string[];
  /** Carried ON the draft now, so a Cc'd reply saves as a draft instead of
   *  forcing a full send (the old three-way composer branch). */
  cc?: string[];
  bcc?: string[];
  subject?: string;
  body?: string;
  /** What the draft is, for its signature (WS-17 SG-5c). Absent, the gateway
   *  reads it from the reply target, and else from the row of the draft. */
  kind?: MailKind;
  /** Files to attach to the draft (base64 uploads + workspace artifact refs).
   *  Pass only on the explicit pre-send save; the debounced auto-save omits them
   *  so the provider adds each attachment exactly once. */
  attachments?: SendAttachment[];
  artifacts?: ArtifactAttachmentRef[];
  /** WS-17 EM-G3a-f7 (D-G3a-f7-2): the text is as the Gmail draft opened, so
   *  the gateway keeps the HTML of the draft. Only `draftSavePayload` in
   *  `./draftSave` sets it, and only for a Gmail draft. */
  keepHtml?: boolean;
}

/** The `html` answer of a Gmail save (EM-G3a-f7). `kept`: the save sent the
 *  HTML of the draft. `none`: the draft holds no HTML, or the save did not
 *  ask to keep it. `lost`: the read of the HTML failed, so the save sent the
 *  text only. An Outlook save answers no `html`. */
export type DraftHtmlState = "kept" | "lost" | "none";

/** The saved draft, and the `html` answer of a Gmail save. Not the
 *  `SavedDraft` of `./draftAutosave`, which records one save of a composer. */
export type DraftSaveResult = Email & { html?: DraftHtmlState };

function asHtmlState(v: unknown): DraftHtmlState | undefined {
  return v === "kept" || v === "lost" || v === "none" ? v : undefined;
}

/**
 * Create or update a draft on the provider AND mirror it locally (the reverse-
 * sync write path behind auto-save). Returns the persisted message so the caller
 * can show it in Drafts / in-thread and keep editing the same draft.
 */
export async function saveDraft(params: SaveDraftParams): Promise<DraftSaveResult> {
  const raw = await gatewayFetch<Record<string, unknown>>("/email/drafts", {
    method: "PUT",
    body: JSON.stringify({
      account_id: params.accountId,
      draft_id: params.draftId ?? null,
      reply_to_message_id: params.replyToMessageId ?? null,
      to: params.to ?? [],
      cc: params.cc ?? [],
      bcc: params.bcc ?? [],
      subject: params.subject ?? "",
      body: params.body ?? "",
      attachments: (params.attachments ?? []).map(toWireAttachment),
      artifacts: params.artifacts ?? [],
      // Only a Gmail save that keeps the HTML sends the key, so each other
      // save sends the body of main (D-G3a-f7-5).
      ...(params.keepHtml ? { keep_html: true } : {}),
      // Each save that names no kind sends the body of before, too.
      ...(params.kind ? { kind: params.kind } : {}),
    }),
  });
  if (!params.draftId) {
    _sentStays.delete(String(raw?.id));
    _answers.set(String(raw?.id), params.replyToMessageId ?? null);
  }
  // `mapEmail` drops a field that it does not know, so `html` is read here.
  const html = asHtmlState(raw?.html);
  return html ? { ...mapEmail(raw), html } : mapEmail(raw);
}

/** The answer of a draft send. `recorded` is false when the mail went and its
 *  row could not leave Drafts (task 6754). */
export interface DraftSent {
  sent: boolean;
  recorded?: boolean;
}

/** The words for a draft that went out and that Drafts still shows. */
export const SENT_DRAFT_STAYS =
  "Your email was sent, but it still shows in Drafts. Do not send it again.";

/** The drafts of this visit that went out and that Drafts still shows. A new draft
 *  leaves the set in `saveDraft` and `saveDraftText`: on IMAP it can take the row id
 *  of the old one. */
const _sentStays = new Set<string>();

/** The mail that each saved draft of this visit answers, by the row id of the draft. */
const _answers = new Map<string, string | null>();

/** The mails whose reply went out while its draft stays in Drafts. */
const _sentReplies = new Set<string>();

/** True when a reply to this mail went out in this visit and its draft stays. A chat
 *  that opens again shows Send again, so the card asks this first (task 6779). */
export function replyWentOut(messageId: string): boolean {
  return _sentReplies.has(messageId);
}

/**
 * Send an existing draft natively (Drafts → Sent, no duplicate).
 *
 * `allowTextOnly` (EM-G3a-f7, D-G3a-f7-11a): `false` asks the gateway to stop
 * a signed Gmail send whose HTML it cannot read, with a 409. `true` sends the
 * text only. With no value the body is as on main.
 */
export async function sendDraft(
  accountId: string,
  draftId: string,
  allowTextOnly?: boolean,
): Promise<DraftSent> {
  if (_sentStays.has(draftId)) throw new Error(SENT_DRAFT_STAYS);
  // Each send asks the record of the page first (task 7413).
  if (draftIsUnsure(accountId, draftId)) throw new Error(DRAFT_HOLDS_REMOVED_FILE);
  const out = await gatewayFetch<DraftSent>("/email/drafts/send", {
    method: "POST",
    body: JSON.stringify({
      account_id: accountId,
      draft_id: draftId,
      ...(allowTextOnly === undefined ? {} : { allow_text_only: allowTextOnly }),
    }),
  });
  if (out?.recorded === false) {
    // Each composer sends through here and then closes, so the banner says it.
    // The draft can still show with its Send button, so a next press stops.
    _sentStays.add(draftId);
    const answered = _answers.get(draftId);
    if (answered) _sentReplies.add(answered);
    const { useEmailStore } = await import("./emailStore");
    useEmailStore.setState({ sentDraftNotice: SENT_DRAFT_STAYS });
  }
  forgetUnsure(draftId, accountId);
  // A chat reply card that wrote this draft must stop its Send now, or the
  // reply goes out twice (owner report, 2026-11-03).
  announceDraftLeft(draftId);
  return out;
}

/**
 * Forward one email with its original files (`POST /email/forward`). The
 * body comes from `forwardRequest` in `./forward`. A refusal throws the
 * gateway's status and detail, and `forwardFailure` reads them.
 */
export async function forwardEmail(body: ForwardBody): Promise<ForwardResult> {
  return gatewayFetch<ForwardResult>("/email/forward", {
    method: "POST",
    body: JSON.stringify(body),
  });
}

// NOTE: The email AI chat runs through the shared chat pipeline
// (@/components/AgentChat → /api/agent/chat → the `email-assistant` agent).
// The old bespoke chat and quick-action clients were removed, and WS-17
// EM-G11f3 deleted their two gateway routes.

// ── OAuth ────────────────────────────────────────────────────────────────

const WORKBENCH_URL =
  (typeof window !== "undefined" ? window.location.origin : "") ||
  process.env.NEXT_PUBLIC_WORKBENCH_URL ||
  "http://localhost:3001";

// Both helpers return a BFF path, never a gateway URL. `/email/oauth/…` on the
// gateway is gated (deliberately — the handler binds the mailbox to the caller),
// and a top-level browser navigation cannot carry the Bearer or X-User-Email
// that gate needs. api/email/oauth/[provider]/authorize authenticates the
// caller server-side and re-issues the provider's 302.

export function getOAuthUrl(provider: "gmail" | "microsoft"): string {
  return `/api/email/oauth/${provider}/authorize`;
}

export function getOAuthAuthorizeUrl(
  provider: "gmail" | "microsoft",
  redirectAfter?: string
): string {
  const params = new URLSearchParams();
  if (redirectAfter) params.set("redirect_after", redirectAfter);
  const qs = params.toString();
  return `/api/email/oauth/${provider}/authorize${qs ? `?${qs}` : ""}`;
}

export function getOAuthCallbackUrl(): string {
  return `${WORKBENCH_URL}/email/oauth/callback`;
}

// ══════════════════════════════════════════════════════════════════════════
// Email Automation — Analytics, Senders/Bulk, Newsletters, Assistant rules
// ══════════════════════════════════════════════════════════════════════════

// ── Analytics ──────────────────────────────────────────────────────────────

export async function getAnalyticsOverview(
  accountId?: string,
  days = 30
): Promise<AnalyticsOverview> {
  const sp = new URLSearchParams({ days: String(days) });
  if (accountId) sp.set("account_id", accountId);
  return gatewayFetch<AnalyticsOverview>(`/email/analytics/overview?${sp}`);
}

// ── Contact card ────────────────────────────────────────────────────────────

/** Everything the mail app knows about one person — address, signature-derived
 *  contact details, correspondence stats, and their last few messages.
 *
 *  Backed by mail already in the user's own accounts; there is no directory
 *  lookup and nothing is fetched from the provider, so this is fast enough to
 *  fire on a click. Pass `accountId` to scope the card to one mailbox.
 *
 *  Reading a card also files what it learned into the server-side contacts
 *  directory, so `name` is worth sending: for someone you only ever write TO
 *  there is no from_address to read a display name out of. */
export async function getContactCard(
  email: string,
  accountId?: string,
  limit = 3,
  name?: string
): Promise<ContactCard> {
  const sp = new URLSearchParams({ email, limit: String(limit) });
  if (accountId) sp.set("account_id", accountId);
  if (name?.trim()) sp.set("name", name.trim());
  const raw = await gatewayFetch<Record<string, unknown>>(
    `/email/contacts/card?${sp}`
  );
  const stats = (raw.stats ?? {}) as Record<string, unknown>;
  const details = (raw.details ?? {}) as Record<string, unknown>;
  const recent = (raw.recent ?? []) as Record<string, unknown>[];
  return {
    email: String(raw.email ?? email),
    name: raw.name ? String(raw.name) : null,
    domain: raw.domain ? String(raw.domain) : null,
    category: raw.category ? String(raw.category) : null,
    status: (String(raw.status ?? "UNHANDLED") as SenderStatus),
    stats: {
      received: Number(stats.received ?? 0),
      sent: Number(stats.sent ?? 0),
      unread: Number(stats.unread ?? 0),
      threads: Number(stats.threads ?? 0),
      firstSeen: stats.first_seen ? String(stats.first_seen) : null,
      lastSeen: stats.last_seen ? String(stats.last_seen) : null,
    },
    details: {
      phones: ((details.phones ?? []) as unknown[]).map(String),
      links: ((details.links ?? []) as unknown[]).map(String),
      title: details.title ? String(details.title) : null,
      organization: details.organization ? String(details.organization) : null,
      sourceMessageId: details.source_message_id
        ? String(details.source_message_id)
        : null,
    },
    recent: recent.map((m) => ({
      id: String(m.id ?? ""),
      threadId: m.thread_id ? String(m.thread_id) : null,
      accountId: String(m.account_id ?? ""),
      subject: String(m.subject ?? "(no subject)"),
      preview: String(m.preview ?? ""),
      receivedAt: m.received_at ? String(m.received_at) : null,
      isRead: Boolean(m.is_read),
      hasAttachments: Boolean(m.has_attachments),
      folder: String(m.folder ?? ""),
    })),
  };
}

// ── Senders + bulk actions ──────────────────────────────────────────────────

/** Senders across the WHOLE mailbox (trash/junk/drafts excluded) unless a
 *  `folder` is given. `total` is the distinct sender count in scope, so the
 *  caller can tell the user when the list is capped instead of implying it
 *  covers everything. */
export async function listSenders(
  accountId?: string,
  folder?: string,
  limit = 200,
  offset = 0,
  /** Also count mail already archived. Off by default: the cleaner is about
   *  what still needs handling, so an archived sender leaves the list. */
  includeArchived = false
): Promise<{ senders: SenderStat[]; total: number }> {
  const sp = new URLSearchParams({ limit: String(limit) });
  if (offset) sp.set("offset", String(offset));
  if (accountId) sp.set("account_id", accountId);
  if (folder) sp.set("folder", folder);
  if (includeArchived) sp.set("include_archived", "true");
  const res = await gatewayFetch<{ senders: SenderStat[]; total?: number }>(
    `/email/senders?${sp}`
  );
  const senders = res.senders ?? [];
  return { senders, total: res.total ?? senders.length };
}

export interface BulkActionParams {
  action: "archive" | "trash" | "read" | "unread" | "star" | "unstar";
  accountId?: string;
  messageIds?: string[];
  senderEmail?: string;
  folder?: string;
  olderThanDays?: number;
  onlyRead?: boolean;
}

export async function bulkAction(
  params: BulkActionParams
): Promise<{ affected: number }> {
  const body: Record<string, unknown> = { action: params.action };
  if (params.accountId) body.account_id = params.accountId;
  if (params.messageIds) body.message_ids = params.messageIds;
  if (params.senderEmail) body.sender_email = params.senderEmail;
  if (params.folder) body.folder = params.folder;
  if (params.olderThanDays) body.older_than_days = params.olderThanDays;
  if (params.onlyRead) body.only_read = params.onlyRead;
  return gatewayFetch<{ affected: number }>("/email/messages/bulk", {
    method: "POST",
    body: JSON.stringify(body),
  });
}

// ── Newsletters (unsubscribe disposition) ───────────────────────────────────

export async function upsertNewsletter(params: {
  accountId: string;
  email: string;
  name?: string;
  status: NewsletterStatus;
  unsubscribeLink?: string | null;
}): Promise<{ ok: boolean; status: string; archived: number }> {
  return gatewayFetch("/email/newsletters", {
    method: "POST",
    body: JSON.stringify({
      account_id: params.accountId,
      email: params.email,
      name: params.name,
      status: params.status,
      unsubscribe_link: params.unsubscribeLink ?? null,
    }),
  });
}

/** Actually unsubscribe from a sender: a real server-side RFC 8058 one-click
 *  POST (https) or unsubscribe email (mailto). When there's no usable link or
 *  the attempt fails, the sender is blocked (auto-archive + provider filter).
 *  Existing inbox mail is archived either way. */
export async function unsubscribeSender(params: {
  accountId: string;
  email: string;
  name?: string;
  unsubscribeLink?: string | null;
}): Promise<UnsubscribeResult> {
  return gatewayFetch("/email/unsubscribe", {
    method: "POST",
    body: JSON.stringify({
      account_id: params.accountId,
      email: params.email,
      name: params.name,
      unsubscribe_link: params.unsubscribeLink ?? null,
    }),
  });
}

// ── Assistant: rules ────────────────────────────────────────────────────────

export async function listRules(accountId: string): Promise<AutomationRule[]> {
  const res = await gatewayFetch<{ rules: AutomationRule[] }>(
    `/email/rules?account_id=${encodeURIComponent(accountId)}`
  );
  return res.rules ?? [];
}

export async function createRule(rule: AutomationRule): Promise<AutomationRule> {
  const created = await gatewayFetch<AutomationRule>("/email/rules", {
    method: "POST",
    body: JSON.stringify(rule),
  });
  announceRulesChanged();
  return created;
}

export async function updateRule(
  id: string,
  rule: AutomationRule
): Promise<AutomationRule> {
  const updated = await gatewayFetch<AutomationRule>(`/email/rules/${id}`, {
    method: "PATCH",
    body: JSON.stringify(rule),
  });
  announceRulesChanged();
  return updated;
}

export async function deleteRule(id: string): Promise<void> {
  await gatewayFetch(`/email/rules/${id}`, { method: "DELETE" });
  announceRulesChanged();
}

/** Everything ELSE that acts on the mailbox, for the Rules screen's
 *  "Also acting on your mail" section: cold-email blocker mode, the Cleaner's
 *  sender-disposition counts, and the provider-native inbox rules (read-only;
 *  `managed` marks the ones the Cleaner created as block filters). */
export interface RulePolicies {
  cold_email_blocker: string; // OFF | LABEL | ARCHIVE
  dispositions: Record<string, number>; // APPROVED | UNSUBSCRIBED | AUTO_ARCHIVED
  filters_active: number;
  provider_rules: {
    id: string;
    name: string;
    enabled: boolean;
    from_addresses: string[];
    summary: string[];
    managed: boolean;
  }[];
  /** False when the provider has no readable rules (no scope / MSA / IMAP). */
  provider_rules_supported: boolean;
}

export async function getRulePolicies(accountId: string): Promise<RulePolicies> {
  return gatewayFetch(
    `/email/rules/policies?account_id=${encodeURIComponent(accountId)}`
  );
}

// ── Draft attachments (email-assistant workspace) ───────────────────────────

export interface EmailArtifact {
  agent_name: string;
  path: string;
  name: string;
  size: number;
  mime_type: string;
  category: string;
  is_dir: boolean;
}

/** List files in the email-assistant workspace (the attachment picker source). */
export async function listEmailArtifacts(): Promise<EmailArtifact[]> {
  const res = await gatewayFetch<{ artifacts: EmailArtifact[] }>(
    "/agent/artifacts?agent=email-assistant",
  );
  return (res.artifacts ?? []).filter((a) => !a.is_dir);
}

/** Upload file(s) into the email-assistant agent-data folder; returns the
 *  stored files (path + name) to attach to a rule's draft action. */
export async function uploadEmailArtifacts(
  files: File[],
): Promise<{ path: string; name: string }[]> {
  const fd = new FormData();
  for (const f of files) fd.append("files", f);
  const res = await fetch(
    "/api/agent/artifacts/upload?agent=email-assistant&category=agent-data",
    { method: "POST", body: fd },
  );
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(body.error || detailText(body.detail) || `Upload failed ${res.status}`);
  }
  const data = (await res.json()) as { path: string; name: string }[];
  return data.map((d) => ({ path: d.path, name: d.name }));
}

/** Create rule(s) from a plain-English description (inbox-zero's prompt flow).
 *  The text may describe several rules at once. */
export async function generateRules(
  accountId: string,
  prompt: string,
): Promise<{ created: AutomationRule[]; error?: string }> {
  const res = await gatewayFetch<{ created: AutomationRule[]; error?: string }>("/email/rules/generate", {
    method: "POST",
    body: JSON.stringify({ account_id: accountId, prompt }),
  });
  // The route saves the rules it makes (task 2451).
  announceRulesChanged();
  return res;
}

export async function installPresetRules(
  accountId: string
): Promise<{ installed: string[]; total_presets: number }> {
  const res = await gatewayFetch<{ installed: string[]; total_presets: number }>(
    `/email/rules/install-presets?account_id=${encodeURIComponent(accountId)}`,
    { method: "POST" }
  );
  announceRulesChanged();
  return res;
}

/**
 * Copy the enabled rules of one mailbox of the member to another (EM-T8f-1,
 * D-EM-24). The copy is one transaction on the gateway. A second call copies
 * each rule again as "(copy)", so the caller guards it (`ruleCopier` in
 * `lib/mailboxSettings.ts`).
 */
export async function copyRules(
  fromAccountId: string,
  toAccountId: string,
  skipNames: ReadonlyArray<string> = [],
): Promise<RuleCopyResult> {
  const raw = await gatewayFetch<Record<string, unknown>>("/email/rules/copy", {
    method: "POST",
    body: JSON.stringify({
      from_account_id: fromAccountId,
      to_account_id: toAccountId,
      // Rules the target holds already. The route leaves them out.
      ...(skipNames.length > 0 ? { skip_names: skipNames.slice(0, 200) } : {}),
    }),
  });
  announceRulesChanged();
  return mapRuleCopyResult(raw ?? {});
}

/** The answer of the copy, snake case to camel case. A field that is not a
 *  list gives an empty list, and an entry with no name is dropped. */
function mapRuleCopyResult(raw: Record<string, unknown>): RuleCopyResult {
  const list = (v: unknown): unknown[] => (Array.isArray(v) ? v : []);
  const text = (v: unknown): string => (typeof v === "string" ? v : "");
  const entries = (v: unknown) =>
    list(v).filter((e): e is Record<string, unknown> => !!e && typeof e === "object");
  return {
    copied: list(raw.copied).map(text).filter(Boolean),
    renamed: entries(raw.renamed)
      .map((e) => ({ name: text(e.name), copiedAs: text(e.copied_as) }))
      .filter((e) => e.name && e.copiedAs),
    leftOut: entries(raw.left_out)
      .map((e) => ({ name: text(e.name), reason: text(e.reason) }))
      .filter((e) => e.name),
    // EM-S10 (D-EM-60): each name that the provider makes on first use.
    willCreate: entries(raw.will_create)
      .map((e) => ({ rule: text(e.rule), action: text(e.action), name: text(e.name) }))
      .filter((e) => e.name),
  };
}

/**
 * Delete ALL of an account's rules and reinstall the default inbox-zero set
 * fresh (provider-aware: Outlook files cleanup categories into folders, Gmail
 * labels them). Destructive — the UI guards it behind a confirmation prompt.
 */
export async function resetRules(
  accountId: string
): Promise<{ installed: string[]; total_presets: number; reset: boolean }> {
  const res = await gatewayFetch<{ installed: string[]; total_presets: number; reset: boolean }>(
    `/email/rules/reset?account_id=${encodeURIComponent(accountId)}`,
    { method: "POST" }
  );
  announceRulesChanged();
  return res;
}

export async function undoExecution(
  execId: string
): Promise<{ status: string; reversed: string[] }> {
  return gatewayFetch(`/email/rules/history/${execId}/undo`, {
    method: "POST",
  });
}

/** Persist a Fix correction as a learned classification pattern (inbox-zero
 *  parity) so the same sender is matched/skipped for that rule next time. */
export async function submitRuleFeedback(params: {
  accountId: string;
  sender: string;
  expected: string; // rule id | "none" | "new"
  matchedRuleIds?: string[];
  explanation?: string;
  messageId?: string;
  threadId?: string;
  /** Optional subject keyword to learn alongside (or instead of) the sender. */
  subjectKeyword?: string;
  /** What the correction should TEACH the classifier — goes into the prompt, so
   *  it changes how the model reasons about every sender, not just this one. */
  guidance?: string;
  /** Also pin this sender to the rule, skipping the classifier for them. OFF by
   *  default: a correction should improve the AI, not carve one sender out of
   *  its reach and leave the same misunderstanding everywhere else. */
  pinSender?: boolean;
}): Promise<{
  created: boolean;
  action?: string;
  learned?: unknown[];
  sender?: string;
  /** Set when the correction was a conversation-status fix (thread status set
   *  directly, since learned patterns are overridden for those rules). */
  status_correction?: {
    ok: boolean;
    status?: string;
    label?: string;
    /** Only sent as `false`: the status was saved, and the thread still has
     *  its old label. */
    label_changed?: boolean;
    /** Why, when the gateway knows it: the provider refused the sign-in, or
     *  other work held the messages of the thread. */
    label_problem?: "sign_in" | "busy";
    /** Only sent as `true`, with `busy`: the gateway sets the label later. */
    label_later?: boolean;
  } | null;
  /** The label surgery done on the corrected message itself (H6): the wrong
   *  rules' labels stripped, and the corrected rule's label applied. */
  label_correction?: { removed: string[]; added: string[] } | null;
  /** Only sent as `false`: the thread status was saved, and the rest of the
   *  correction was not (the explanation, the patterns, the labels). */
  lesson_saved?: boolean;
}> {
  return gatewayFetch("/email/rules/feedback", {
    method: "POST",
    body: JSON.stringify({
      account_id: params.accountId,
      sender: params.sender,
      expected: params.expected,
      matched_rule_ids: params.matchedRuleIds ?? [],
      explanation: params.explanation ?? null,
      message_id: params.messageId ?? null,
      thread_id: params.threadId ?? null,
      subject_keyword: params.subjectKeyword || null,
      guidance: params.guidance || null,
      pin_sender: params.pinSender ?? false,
    }),
  });
}

/** Corrections that teach the classifier — the "improves the AI" half. */
export async function listRuleGuidance(
  accountId: string,
): Promise<RuleGuidance[]> {
  const res = await gatewayFetch<{ guidance: RuleGuidance[] }>(
    `/email/rules/guidance?account_id=${encodeURIComponent(accountId)}`,
  );
  return res.guidance ?? [];
}

export async function addRuleGuidance(params: {
  accountId: string;
  guidance: string;
  ruleId?: string | null;
}): Promise<{ ok: boolean }> {
  return gatewayFetch("/email/rules/guidance", {
    method: "POST",
    body: JSON.stringify({
      account_id: params.accountId,
      guidance: params.guidance,
      rule_id: params.ruleId ?? null,
    }),
  });
}

export async function deleteRuleGuidance(
  id: string,
  accountId: string,
): Promise<void> {
  await gatewayFetch(
    `/email/rules/guidance/${encodeURIComponent(id)}` +
      `?account_id=${encodeURIComponent(accountId)}`,
    { method: "DELETE" },
  );
}

/** List learned classification patterns (sender → rule include/exclude). */
export async function listRulePatterns(
  accountId: string,
): Promise<LearnedRulePattern[]> {
  const res = await gatewayFetch<{ patterns: LearnedRulePattern[] }>(
    `/email/rules/patterns?account_id=${encodeURIComponent(accountId)}`,
  );
  return res.patterns ?? [];
}

export async function deleteRulePattern(id: string): Promise<void> {
  await gatewayFetch(`/email/rules/patterns/${id}`, { method: "DELETE" });
}

/** Approve or reject learned patterns — the gate the Email Cleaner reads.
 *
 *  Omit `patternIds` to act on everything still awaiting review. Rejecting keeps
 *  the row (with `rejected_at` set) rather than deleting it, so the auto-learner
 *  cannot re-infer the same pattern from the same sender an hour later. */
export async function reviewRulePatterns(params: {
  accountId: string;
  patternIds?: string[];
  approve: boolean;
}): Promise<{ updated: number; approved: boolean }> {
  return gatewayFetch("/email/rules/patterns/review", {
    method: "POST",
    body: JSON.stringify({
      account_id: params.accountId,
      pattern_ids: params.patternIds ?? null,
      approve: params.approve,
    }),
  });
}

/** Process PAST inbox mail within a date range (inbox-zero "Process past
 *  emails"). Test = dry-run preview; Apply = execute. Results land in History. */
export async function processPastEmails(params: {
  accountId: string;
  startDate?: string; // YYYY-MM-DD, inclusive
  endDate?: string; // YYYY-MM-DD, inclusive
  isTest: boolean;
  includeRead?: boolean; // false = only process unread mail in the range
  /** Write drafts while backfilling. Defaults to FALSE — a backfill files old
   *  mail; drafting replies to months-old threads costs a model call each and
   *  is almost never wanted. Must be asked for explicitly. */
  draftReplies?: boolean;
  /** Skip mail the rules have already run over. Defaults to TRUE — the date
   *  picker is a range, not a cursor, so re-running or widening it otherwise
   *  re-covers everything already done at a classification call per message. */
  skipProcessed?: boolean;
}): Promise<{
  scheduled: boolean;
  /** True when a run is already going on this mailbox. Nothing new started. */
  already_running?: boolean;
  count?: number;
  dry_run?: boolean;
  draft_replies?: boolean;
  skip_processed?: boolean;
  /** Excluded up front as already-processed. Distinguishes "already done" from
   *  "no emails found in that range" when `count` is 0. */
  already_processed?: number;
}> {
  return gatewayFetch("/email/rules/process-past", {
    method: "POST",
    body: JSON.stringify({
      account_id: params.accountId,
      start_date: params.startDate ?? null,
      end_date: params.endDate ?? null,
      is_test: params.isTest,
      include_read: params.includeRead ?? true,
      draft_replies: params.draftReplies ?? false,
      skip_processed: params.skipProcessed ?? true,
    }),
  });
}

/** What a Process-past run over a range would cost, before running it. */
export type ProcessPastEstimate = {
  /** Everything in the range, whether or not the rules have seen it. */
  in_range: number;
  /** What this run would actually consider. */
  eligible: number;
  already_processed: number;
  /** Of `eligible`, mail "Clean older mail" fetched and deliberately kept away
   *  from the model. Still eligible here — a bounded, user-initiated run is the
   *  case the hold-back leaves room for — but worth saying out loud. */
  held_back: number;
  /** What the run will really send to the AI: `eligible` clamped to the row
   *  limit. Not the same number, which is the whole point of returning both. */
  will_process: number;
  /** True when `eligible` exceeds the limit, so the run covers only part of the
   *  range. Without this the tracker reports the truncated figure as the total
   *  and a partial run reads as a complete one. */
  capped: boolean;
  limit: number;
  max_span_days: number;
};

/** Re-apply rule runs the mail server refused.
 *
 *  A repair, not a re-run: it replays the rule already chosen, so it costs no
 *  model calls, cannot change a decision, and never drafts or sends. Rows that
 *  fail again stay FAILED — a message Outlook has since deleted is beyond
 *  repair and must not be quietly marked done. */
export async function retryFailedRuleActions(
  accountId: string,
  limit = 200
): Promise<{
  considered: number;
  repaired: number;
  still_failing: number;
  skipped_actions: string[];
}> {
  return gatewayFetch("/email/rules/history/retry-failed", {
    method: "POST",
    body: JSON.stringify({ account_id: accountId, limit }),
  });
}

/** Ask what a Process-past run would send to the AI, before starting it. */
export async function processPastEstimate(params: {
  accountId: string;
  startDate?: string;
  endDate?: string;
  includeRead?: boolean;
  skipProcessed?: boolean;
}): Promise<ProcessPastEstimate> {
  const q = new URLSearchParams({
    account_id: params.accountId,
    include_read: String(params.includeRead ?? true),
    skip_processed: String(params.skipProcessed ?? true),
  });
  if (params.startDate) q.set("start_date", params.startDate);
  if (params.endDate) q.set("end_date", params.endDate);
  return gatewayFetch<ProcessPastEstimate>(
    `/email/rules/process-past/estimate?${q.toString()}`
  );
}

/** Live progress for the most recent "Process past emails" run on an account.
 *  `idle` = nothing has run; `running` = job in flight; `done`/`error` = finished. */
export type ProcessPastStatus = {
  status: "idle" | "running" | "done" | "error";
  /** Which stage a running job is in: "downloading" the range from the provider,
   *  then "processing" (applying rules per email). */
  phase?: "downloading" | "processing";
  total?: number;
  processed?: number;
  applied?: number;
  skipped?: number;
  /** Excluded before the run as already-processed — NOT counted in `total`, and
   *  distinct from `skipped` (processed this run, matched no rule). */
  already_processed?: number;
  dry_run?: boolean;
  started_at?: string | null;
  finished_at?: string | null;
  error?: string | null;
  /** A plain sentence for a member, with an `error` status (EM-S11). */
  error_cause?: string | null;
  /** The code of that cause: `sign_in`, `download`, `busy` or `unknown`. */
  error_code?: string | null;
};

/** Poll the live progress of the background "Process past emails" job. */
export async function getProcessPastStatus(
  accountId: string
): Promise<ProcessPastStatus> {
  return gatewayFetch<ProcessPastStatus>(
    `/email/rules/process-past/status?account_id=${encodeURIComponent(accountId)}`
  );
}

/** On-demand "Find follow-ups" scan (inbox-zero parity): labels threads waiting
 *  too long for a reply and (if auto-draft is on) drafts nudges. */
export async function scanFollowUps(
  accountId: string
): Promise<{ configured: boolean; scanned: number; labeled: number; drafted: number }> {
  return gatewayFetch("/email/follow-ups/scan", {
    method: "POST",
    body: JSON.stringify({ account_id: accountId }),
  });
}

export async function testRules(params: {
  accountId: string;
  emailId?: string;
  subject?: string;
  fromEmail?: string;
  body?: string;
}): Promise<RuleTestResult> {
  return gatewayFetch<RuleTestResult>("/email/rules/test", {
    method: "POST",
    body: JSON.stringify({
      account_id: params.accountId,
      email_id: params.emailId,
      subject: params.subject,
      from_email: params.fromEmail,
      body: params.body,
    }),
  });
}

export async function getRulesHistory(
  accountId?: string,
  limit = 100,
  /** EM-S11b: the start time of a run, as the gateway gave it. The list then
   *  holds the rows written from that time, newest act first. */
  since?: string | null
): Promise<ExecutedRule[]> {
  const sp = new URLSearchParams({ limit: String(limit) });
  if (accountId) sp.set("account_id", accountId);
  if (since) sp.set("since", since);
  const res = await gatewayFetch<{ history: ExecutedRule[] }>(
    `/email/rules/history?${sp}`
  );
  return res.history ?? [];
}

/** Resolve a Reply-Zero thread from the dashboard. Default: mark done (labels
 *  collapse, captured tasks close). `done: false` reopens. `dismiss: true` is
 *  the honest third state — "never mind this thread": files it as FYI without
 *  claiming completion and WITHOUT closing captured tasks. */
export async function resolveThread(
  accountId: string,
  threadId: string,
  opts: { done?: boolean; dismiss?: boolean; restore?: PreviousState } = {}
): Promise<{ previous: PreviousState | null }> {
  const res = await gatewayFetch<{
    previous?: { status: PreviousState["status"]; follow_up: boolean } | null;
  }>(`/email/reply-zero/resolve`, {
    method: "POST",
    body: JSON.stringify({
      account_id: accountId,
      thread_id: threadId,
      done: opts.done ?? true,
      dismiss: opts.dismiss ?? false,
      // A move back after Mark done (§6.6). The gateway names the labels.
      ...(opts.restore
        ? { restore: { status: opts.restore.status, follow_up: opts.restore.followUp } }
        : {}),
    }),
  });
  // `previous` comes only from a Mark done with the flag on.
  const was = res?.previous;
  return { previous: was ? { status: was.status, followUp: was.follow_up } : null };
}

/** Whether this organization has "Mark done" (§6.6). */
export async function getMarkDoneEnabled(): Promise<boolean> {
  const res = await gatewayFetch<{ enabled?: boolean }>("/email/reply-zero/mark-done");
  return res?.enabled === true;
}

/** Snooze (or, with until=null, un-snooze) a conversation. Applies to the whole
 *  thread; it reappears in the inbox on its own once the time passes. */
export async function snoozeEmail(
  messageId: string,
  until: string | null
): Promise<{ ok: boolean; snoozed_until: string | null }> {
  return gatewayFetch(
    `/email/messages/${encodeURIComponent(messageId)}/snooze`,
    { method: "POST", body: JSON.stringify({ until }) }
  );
}

/** The audit timeline for one message — everything the automation did to it. */
export async function getMessageTimeline(
  messageId: string
): Promise<MessageTimeline> {
  return gatewayFetch<MessageTimeline>(
    `/email/messages/${encodeURIComponent(messageId)}/timeline`
  );
}

export async function approveExecution(
  execId: string
): Promise<{ ok: boolean; status: string; actions: string[] }> {
  return gatewayFetch(`/email/rules/history/${execId}/approve`, {
    method: "POST",
  });
}

export async function rejectExecution(
  execId: string
): Promise<{ ok: boolean; status: string }> {
  return gatewayFetch(`/email/rules/history/${execId}/reject`, {
    method: "POST",
  });
}

export async function testRulesRecent(
  accountId: string,
  limit = 8
): Promise<RecentTestResult[]> {
  const res = await gatewayFetch<{ results: RecentTestResult[] }>(
    "/email/rules/test/recent",
    { method: "POST", body: JSON.stringify({ account_id: accountId, limit }) }
  );
  return res.results ?? [];
}

export async function runRules(params: {
  accountId: string;
  limit?: number;
  dryRun?: boolean;
}): Promise<{ scheduled: boolean; dry_run: boolean }> {
  return gatewayFetch("/email/rules/run", {
    method: "POST",
    body: JSON.stringify({
      account_id: params.accountId,
      limit: params.limit ?? 20,
      dry_run: params.dryRun ?? true,
    }),
  });
}

/**
 * Run rules against a single message — the Test tab's per-row Test/Apply.
 * `isTest` true previews the match (nothing changes); false applies the matched
 * rule's actions and logs an APPLIED row to history.
 */
export async function runRuleOnMessage(params: {
  accountId: string;
  messageId: string;
  isTest: boolean;
}): Promise<RunMessageResult> {
  return gatewayFetch<RunMessageResult>("/email/rules/run-message", {
    method: "POST",
    body: JSON.stringify({
      account_id: params.accountId,
      message_id: params.messageId,
      is_test: params.isTest,
    }),
  });
}

// ── Assistant: settings ─────────────────────────────────────────────────────

export async function getAssistantSettings(
  accountId: string
): Promise<AssistantSettings> {
  return gatewayFetch<AssistantSettings>(
    `/email/assistant/settings?account_id=${encodeURIComponent(accountId)}`
  );
}

/** The settings PUT. Only the member's own Auto-run act sends the marker
 *  `auto_run_choice` (task 2305, `autoRunChoiceBody`). */
export async function saveAssistantSettings(
  settings: AssistantSettingsSave
): Promise<AssistantSettings> {
  return gatewayFetch<AssistantSettings>("/email/assistant/settings", {
    method: "PUT",
    body: JSON.stringify(settings),
  });
}

/** The answer of `POST /email/signature/images` (WS-17 SG-1). `url` is the
 *  public https address of the hosted image, and it never changes. */
export interface SignatureImage {
  id: string;
  url: string;
  kind: "logo" | "photo";
  content_type: string;
  width: number;
  height: number;
  dark_share: number;
  clear_share: number;
}

/** Upload one signature image for a mailbox. The server re-encodes it and
 *  hosts it, so the signature carries an https address and never a `data:`
 *  URI (D-EM-67). A refusal throws the server's sentence. The body is
 *  multipart, so this sets no Content-Type: `fetch` adds the boundary. */
export async function uploadSignatureImage(
  accountId: string,
  file: File,
  kind: "logo" | "photo" = "logo",
): Promise<SignatureImage> {
  const form = new FormData();
  form.append("account_id", accountId);
  form.append("kind", kind);
  form.append("file", file);
  const res = await fetch("/api/email/signature/images", {
    method: "POST",
    body: form,
  });
  const body = await res.json().catch(() => ({}));
  if (!res.ok) {
    const detail = typeof body.detail === "string" ? body.detail : "";
    throw new Error(detail || body.error || `The upload failed (${res.status}).`);
  }
  return body as SignatureImage;
}

/** The signature row of one mailbox (WS-17 SG-3b). A 404 means that the form is
 *  off for this company, and the window of before shows. */
export async function getSignatureSettings(accountId: string): Promise<SignatureSettings> {
  return gatewayFetch<SignatureSettings>(
    `/email/signature/settings?account_id=${encodeURIComponent(accountId)}`,
  );
}

export async function saveSignatureSettings(
  body: SignatureSettingsBody,
): Promise<SignatureSettings> {
  return gatewayFetch<SignatureSettings>("/email/signature/settings", {
    method: "PUT",
    body: JSON.stringify(body),
  });
}

/** The answer of `POST /email/signature/fix-images` (SG-3c). */
export interface SignatureFix {
  account_id: string;
  signature: string;
  signature_removed: SignatureRemoved[];
  /** The different pictures that the server hosted. */
  fixed: number;
}

/** Host each embedded picture of the stored signature. A 404 means that the
 *  form is off, or that the member may not change this mailbox. */
export async function fixSignatureImages(accountId: string): Promise<SignatureFix> {
  return gatewayFetch<SignatureFix>("/email/signature/fix-images", {
    method: "POST",
    body: JSON.stringify({ account_id: accountId }),
  });
}

/** Draw one layout with the renderer of each send. It writes nothing. */
export async function previewSignature(
  layout: SignatureLayout,
  fields: SignatureFields,
): Promise<SignaturePreview> {
  return gatewayFetch<SignaturePreview>("/email/signature/preview", {
    method: "POST",
    body: JSON.stringify({ layout, fields }),
  });
}

/** The member's own profile, which fills the signature form. `person` is null
 *  for a member with no row in the directory. */
export async function getMyProfile(): Promise<{ person?: SignatureProfile["person"] }> {
  return gatewayFetch<{ person?: SignatureProfile["person"] }>("/people/me");
}

/** One "always copy" rule of a mailbox (§21.16): a domain or an address,
 *  and the colleagues that go, ticked, on each matching reply or new mail. */
export interface AlwaysCopyRule {
  match: string;
  cc: string[];
}

/** The rules of a mailbox and their version. The PUT sends the version
 *  back, and the server refuses it when the list changed in between. */
export interface AlwaysCopyList {
  rules: AlwaysCopyRule[];
  version: string;
}

function alwaysCopyList(res: { rules?: unknown; version?: unknown } | undefined): AlwaysCopyList {
  if (!res || !Array.isArray(res.rules) || typeof res.version !== "string") {
    throw new Error("The always-copy rules could not be read.");
  }
  return { rules: res.rules as AlwaysCopyRule[], version: res.version };
}

export async function getAlwaysCopy(accountId: string): Promise<AlwaysCopyList> {
  return alwaysCopyList(
    await gatewayFetch<{ rules?: unknown; version?: unknown }>(
      `/email/assistant/always-copy?account_id=${encodeURIComponent(accountId)}`
    )
  );
}

/** Save the WHOLE list. The server takes only a colleague or a person you
 *  wrote to before, and its refusal names the person. */
export async function saveAlwaysCopy(
  accountId: string,
  rules: AlwaysCopyRule[],
  expected: string
): Promise<AlwaysCopyList> {
  return alwaysCopyList(
    await gatewayFetch<{ rules?: unknown; version?: unknown }>("/email/assistant/always-copy", {
      method: "PUT",
      body: JSON.stringify({ account_id: accountId, rules, expected }),
    })
  );
}

export async function generateWritingStyle(
  accountId: string
): Promise<{ writing_style: string }> {
  return gatewayFetch<{ writing_style: string }>(
    `/email/assistant/writing-style/generate?account_id=${encodeURIComponent(accountId)}`,
    { method: "POST" }
  );
}

// ── Assistant: knowledge base ───────────────────────────────────────────────

export async function listKnowledge(
  accountId: string
): Promise<KnowledgeEntry[]> {
  const res = await gatewayFetch<{ entries: KnowledgeEntry[] }>(
    `/email/knowledge?account_id=${encodeURIComponent(accountId)}`
  );
  return res.entries ?? [];
}

export async function createKnowledge(
  entry: KnowledgeEntry
): Promise<KnowledgeEntry> {
  return gatewayFetch<KnowledgeEntry>("/email/knowledge", {
    method: "POST",
    body: JSON.stringify(entry),
  });
}

export async function updateKnowledge(
  id: string,
  entry: KnowledgeEntry
): Promise<KnowledgeEntry> {
  return gatewayFetch<KnowledgeEntry>(`/email/knowledge/${id}`, {
    method: "PATCH",
    body: JSON.stringify(entry),
  });
}

export async function deleteKnowledge(id: string): Promise<void> {
  await gatewayFetch(`/email/knowledge/${id}`, { method: "DELETE" });
}

/** Approve a suggested knowledge entry so it starts feeding drafts. */
export async function approveKnowledge(id: string): Promise<void> {
  await gatewayFetch(`/email/knowledge/${id}/approve`, { method: "POST" });
}

// ── Assistant: voice profile ────────────────────────────────────────────────

export async function getVoiceProfile(
  accountId: string
): Promise<VoiceProfile> {
  return gatewayFetch<VoiceProfile>(
    `/email/voice-profile?account_id=${encodeURIComponent(accountId)}`
  );
}

export async function previewVoiceProfile(params: {
  accountId: string;
  startDate?: string; // YYYY-MM-DD, inclusive
  endDate?: string; // YYYY-MM-DD, inclusive
  sources: string[]; // 'sent' and/or 'drafts'
}): Promise<VoiceProfilePreview> {
  const q = new URLSearchParams({
    account_id: params.accountId,
    sources: params.sources.join(","),
  });
  if (params.startDate) q.set("start_date", params.startDate);
  if (params.endDate) q.set("end_date", params.endDate);
  return gatewayFetch<VoiceProfilePreview>(
    `/email/voice-profile/preview?${q.toString()}`
  );
}

export async function buildVoiceProfile(params: {
  accountId: string;
  startDate?: string;
  endDate?: string;
  sources: string[];
  extractKnowledge: boolean;
}): Promise<{ scheduled: boolean }> {
  return gatewayFetch("/email/voice-profile/build", {
    method: "POST",
    body: JSON.stringify({
      account_id: params.accountId,
      start_date: params.startDate,
      end_date: params.endDate,
      sources: params.sources,
      extract_knowledge: params.extractKnowledge,
    }),
  });
}

export async function getVoiceProfileStatus(
  accountId: string
): Promise<VoiceProfileBuildStatus> {
  return gatewayFetch<VoiceProfileBuildStatus>(
    `/email/voice-profile/status?account_id=${encodeURIComponent(accountId)}`
  );
}

export async function saveVoiceProfile(params: {
  accountId: string;
  enabled?: boolean;
  styleGuide?: string;
}): Promise<VoiceProfile> {
  return gatewayFetch<VoiceProfile>("/email/voice-profile", {
    method: "PUT",
    body: JSON.stringify({
      account_id: params.accountId,
      enabled: params.enabled,
      style_guide: params.styleGuide,
    }),
  });
}

export async function deleteVoiceProfile(accountId: string): Promise<void> {
  await gatewayFetch(
    `/email/voice-profile?account_id=${encodeURIComponent(accountId)}`,
    { method: "DELETE" }
  );
}

export async function sampleVoiceProfile(
  accountId: string,
  scenario: string
): Promise<{ sample: string; scenario: string }> {
  return gatewayFetch("/email/voice-profile/sample", {
    method: "POST",
    body: JSON.stringify({ account_id: accountId, scenario }),
  });
}

export async function listLearnedPatterns(
  accountId: string
): Promise<LearnedPattern[]> {
  const res = await gatewayFetch<{ patterns: LearnedPattern[] }>(
    `/email/learned-patterns?account_id=${encodeURIComponent(accountId)}`
  );
  return res.patterns ?? [];
}

export async function deleteLearnedPattern(id: string): Promise<void> {
  await gatewayFetch(`/email/learned-patterns/${id}`, { method: "DELETE" });
}

// ── Sender categorization ───────────────────────────────────────────────────

export async function categorizeSenders(
  accountId: string,
  limit = 60
): Promise<{ scheduled: boolean }> {
  return gatewayFetch("/email/senders/categorize", {
    method: "POST",
    body: JSON.stringify({ account_id: accountId, limit }),
  });
}

export async function getSenderCategories(
  accountId: string
): Promise<{ categories: string[]; counts: Record<string, number> }> {
  return gatewayFetch(
    `/email/senders/categories?account_id=${encodeURIComponent(accountId)}`
  );
}

// ── Uncategorized-inbox sweep (Email Cleaner) ───────────────────────────────

/** Result of projecting existing categorization onto uncategorized inbox mail.
 *  `no_evidence` is mail the sweep deliberately refused to guess at — it needs a
 *  real rules run, not a second classifier. */
export interface CleanupSweepResult {
  scanned: number;
  categorized: number;
  no_evidence: number;
  /** Rows the sweep decided but whose provider label write failed (e.g. Graph
   *  throttling) — counted so `categorized` and the decided total can't silently
   *  disagree. */
  failed?: number;
  by_category: Record<string, number>;
  by_reason: Record<string, number>;
  dry_run: boolean;
  /** The mailbox actually ran dry, rather than the run hitting its bound. */
  exhausted?: boolean;
  /** Preview only: it stopped at its sample bound, so these numbers describe
   *  part of the mailbox, not all of it. */
  sampled?: boolean;
  error?: string;
}

/** Preview the sweep. Bounded server-side to stay inside one request — the
 *  result carries `sampled: true` when it only saw part of the mailbox. */
export async function previewAutoCategorize(
  accountId: string,
  limit = 0
): Promise<CleanupSweepResult> {
  return gatewayFetch("/email/cleanup/auto-categorize", {
    method: "POST",
    body: JSON.stringify({ account_id: accountId, limit, dry_run: true }),
  });
}

/** Run the sweep for real over the WHOLE mailbox (`limit: 0`), in the
 *  background — poll `getCleanupStatus`. */
export async function runAutoCategorize(
  accountId: string,
  limit = 0
): Promise<{ scheduled: boolean }> {
  return gatewayFetch("/email/cleanup/auto-categorize", {
    method: "POST",
    body: JSON.stringify({ account_id: accountId, limit, dry_run: false }),
  });
}

export async function getCleanupStatus(
  accountId: string
): Promise<
  Partial<CleanupSweepResult> & {
    status: string;
    applied?: number;
    /** Which half of a backfill run is in flight. Absent for a plain sweep. */
    phase?: "downloading" | "cleaning" | "done" | "error";
    /** Messages newly fetched from the provider during the download phase. */
    synced?: number;
    /** History stamped rules-processed so it never reaches the model-driven
     *  rule run. This is what keeps a big backfill from costing anything. */
    held_back?: number;
    /** EM-S11b: the plain cause of a failed run, and its code. */
    error_cause?: string | null;
    error_code?: string | null;
  }
> {
  return gatewayFetch(
    `/email/cleanup/status?account_id=${encodeURIComponent(accountId)}`
  );
}

/** Fetch older mail from the provider, then categorize it with NO model calls.
 *
 *  The deterministic counterpart of "Process past emails". The Cleaner can only
 *  clean what has been synced, and the first import reaches back only as far as
 *  the range of the mailbox (EM-T6), so on a real mailbox most mail has never
 *  been seen locally. Runs in
 *  the background; poll `getCleanupStatus` for the two-phase progress.
 *
 *  `sinceDate` is YYYY-MM-DD, and it is required. After EM-T6a the gateway
 *  reads a null as "back to the member's import range", which can be only
 *  30 days, and it stops every download at 6 months. So the caller names the
 *  date (`lib/cleanOlderMail.ts`). */
export async function backfillAndClean(
  accountId: string,
  sinceDate: string
): Promise<{ scheduled: boolean; since?: string | null; reason?: string }> {
  return gatewayFetch("/email/cleanup/backfill", {
    method: "POST",
    body: JSON.stringify({
      account_id: accountId,
      since_date: sinceDate,
    }),
  });
}

/** Re-read every label from the provider back into `categories`.
 *  The repair path when labels were lost locally — the truth still lives
 *  upstream, so this restores in seconds without a deep re-sync. */
export async function restoreProviderLabels(
  accountId: string
): Promise<{
  messages: number;
  labels: number;
  updated: number;
  error?: string;
}> {
  return gatewayFetch("/email/cleanup/restore-labels", {
    method: "POST",
    body: JSON.stringify({ account_id: accountId }),
  });
}

export async function getUncategorizedOverview(
  accountId: string
): Promise<{
  uncategorized: number;
  /** Learned patterns the cleaner will NOT project until they are reviewed. */
  pending_patterns?: number;
  /** Uncategorized mail those pending patterns would reach if approved. */
  pending_pattern_reach?: number;
  top_senders: { email: string; name: string; count: number }[];
}> {
  return gatewayFetch(
    `/email/cleanup/uncategorized?account_id=${encodeURIComponent(accountId)}`
  );
}

// ── Cold-email blocker ──────────────────────────────────────────────────────

export async function listColdSenders(
  accountId: string
): Promise<ColdSender[]> {
  const res = await gatewayFetch<{ cold_senders: ColdSender[] }>(
    `/email/cold-senders?account_id=${encodeURIComponent(accountId)}`
  );
  return res.cold_senders ?? [];
}

export async function upsertColdSender(params: {
  accountId: string;
  fromEmail: string;
  status: "AI_LABELED_COLD" | "USER_REJECTED_COLD";
}): Promise<{ ok: boolean }> {
  return gatewayFetch("/email/cold-senders", {
    method: "POST",
    body: JSON.stringify({
      account_id: params.accountId,
      from_email: params.fromEmail,
      status: params.status,
    }),
  });
}

/**
 * Draft a context-aware reply using the orchestrating drafter (memory +
 * sales/task-manager agents). Optionally also saves it to the provider Drafts.
 */
export async function draftReplySmart(
  accountId: string,
  messageId: string,
  createDraft = false,
  followUp = false
): Promise<{ draft: string; created: boolean }> {
  return gatewayFetch("/email/draft-reply", {
    method: "POST",
    body: JSON.stringify({
      account_id: accountId,
      message_id: messageId,
      create_draft: createDraft,
      follow_up: followUp,
    }),
  });
}

/**
 * Draft or improve the body the user is composing. Pass ONLY the new text
 * (`body`) — the caller must strip the quoted trailing chain first so the AI
 * never rewrites the quote. Empty `body` ⇒ draft from scratch; non-empty ⇒
 * improve in place. For a reply/forward, pass `messageId` so the original thread
 * is loaded as context (never quoted back). Returns the drafted/improved body.
 */
export interface ComposeAssistArgs {
  accountId: string;
  body?: string;
  instruction?: string;
  mode?: MailKind;
  /** The signature of the result (WS-17 SG-5c). It is not `mode`: a reply from
   *  another mailbox is a reply to the drafter, and new mail to the server. */
  kind?: MailKind;
  messageId?: string;
  to?: string[];
  /** A forward: the people who are copied. A reply and a new mail send none. */
  cc?: string[];
  subject?: string;
}

/**
 * The JSON of one compose-assist request, for the stream and the plain route.
 * `cc` rides only when the caller gives it (a forward), so a reply and a new
 * mail send the same body as before (task 1817).
 */
export function composeAssistBody(args: ComposeAssistArgs): string {
  return JSON.stringify({
    account_id: args.accountId,
    body: args.body ?? "",
    instruction: args.instruction ?? "",
    mode: args.mode ?? "new",
    kind: args.kind,
    message_id: args.messageId,
    to: args.to,
    cc: args.cc,
    subject: args.subject ?? "",
  });
}

export async function composeAssist(
  args: ComposeAssistArgs,
  signal?: AbortSignal
): Promise<{ draft: string; skipped?: string }> {
  return gatewayFetch("/email/compose-assist", {
    method: "POST",
    signal,
    body: composeAssistBody(args),
  });
}

/** One structured step event from the drafting backend. */
export interface ComposeActivityEvent {
  /** "stage" (context/memory/draft), "qualify", or "consult". */
  kind?: string;
  id?: string;
  status?: "start" | "done" | "failed";
  detail?: string;
  /** qualify: what kind of email this is, and how many consults it needs. */
  emailKind?: string;
  consults?: number;
  /** consult: the specialist asked, the question put to it, and its answer. */
  agent?: string;
  question?: string;
  answer?: string;
}

/** Progress callbacks for the streaming "Draft with AI" (all optional). */
export interface ComposeAssistStreamHandlers {
  /** Structured backend steps, for the composer's activity panel. */
  onActivity?: (event: ComposeActivityEvent) => void;
  /** Live model output. kind "content" is draft text (append to the body);
   *  "reasoning" is the model thinking out loud (show, don't insert). */
  onDelta?: (kind: "reasoning" | "content", text: string) => void;
  /** The server stage now running (`{"type":"status","stage":...}`). The
   *  route sends it before it opens a session (EM-T17 §17.3.7). */
  onStatus?: (stage: string, detail?: string) => void;
  /** Stop and the client bound abort through this signal. An abort never
   *  falls back to the JSON route (EM-T17 A5). */
  signal?: AbortSignal;
}

/** The typed reasons of a server `error` event (EM-T17 §17.3.7). Each one
 *  means the model or the server ran out of time. */
export const DRAFT_ERROR_REASONS = [
  "model_slow",
  "model_stalled",
  "model_timeout",
  "server_timeout",
] as const;
export type DraftErrorReason = (typeof DRAFT_ERROR_REASONS)[number];

/** A stream that ended with an `error` event. `reason` is set when the
 *  server sent one of {@link DRAFT_ERROR_REASONS}. */
export class DraftStreamError extends Error {
  readonly reason: DraftErrorReason | null;
  constructor(message: string, reason: DraftErrorReason | null) {
    super(message);
    this.name = "DraftStreamError";
    this.reason = reason;
  }
}

function draftErrorReason(value: unknown): DraftErrorReason | null {
  return (DRAFT_ERROR_REASONS as readonly unknown[]).includes(value)
    ? (value as DraftErrorReason)
    : null;
}

/** True when the request stopped because its signal aborted. A browser fetch
 *  rejects with `signal.reason`, so the name alone does not tell. */
function wasAborted(err: unknown, signal?: AbortSignal): boolean {
  return Boolean(signal?.aborted) || (err as Error | null)?.name === "AbortError";
}

/**
 * Streaming variant of {@link composeAssist}: same request, but progress and
 * draft tokens arrive live over SSE so the composer can narrate what the
 * backend is doing instead of holding a bare spinner. Resolves with the FINAL
 * cleaned draft (always prefer it over concatenated deltas). Falls back to the
 * non-streaming endpoint if the stream can't be opened — but never after an
 * abort, which would start a second draft that nobody waits for (EM-T17 A5).
 *
 * An SSE comment line (`: keepalive`, sent while the server is quiet) changes
 * nothing. An `error` event rejects with a {@link DraftStreamError}.
 */
export async function composeAssistStream(
  args: ComposeAssistArgs,
  handlers: ComposeAssistStreamHandlers = {}
): Promise<{ draft: string; skipped?: string }> {
  const { signal } = handlers;
  let res: Response;
  try {
    res = await fetch("/api/email/compose-assist/stream", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      signal,
      body: composeAssistBody(args),
    });
    if (!res.ok || !res.body) throw new Error(`stream ${res.status}`);
  } catch (err) {
    if (wasAborted(err, signal)) throw err;
    // Older gateway / proxy without the stream route — degrade silently.
    return composeAssist(args, signal);
  }

  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  let streamError: DraftStreamError | null = null;
  for (;;) {
    const { value, done: eof } = await reader.read();
    if (eof) break;
    buffer += decoder.decode(value, { stream: true });
    const lines = buffer.split("\n");
    buffer = lines.pop() ?? ""; // keep the trailing partial line
    for (const raw of lines) {
      const line = raw.endsWith("\r") ? raw.slice(0, -1) : raw;
      // A line that starts with ":" is an SSE comment: the keepalive.
      if (line.startsWith(":") || !line.startsWith("data: ")) continue;
      let evt: ComposeActivityEvent & {
        type?: string;
        text?: string;
        draft?: string;
        skipped?: string;
        error?: string;
        reason?: string;
        stage?: string;
      };
      try {
        evt = JSON.parse(line.slice(6));
      } catch {
        continue;
      }
      if (evt.type === "activity") {
        const { type: _t, text: _x, draft: _d, ...event } = evt;
        handlers.onActivity?.(event);
      } else if (evt.type === "status" && evt.stage) {
        handlers.onStatus?.(evt.stage, evt.detail);
      } else if (evt.type === "delta" && evt.text) {
        handlers.onDelta?.(
          evt.kind === "reasoning" ? "reasoning" : "content",
          evt.text
        );
      } else if (evt.type === "done") {
        // Return at once. A Stop or a bound that lands before EOF must not
        // throw away a draft that already arrived.
        reader.cancel().catch(() => undefined);
        return { draft: evt.draft ?? "", skipped: evt.skipped };
      } else if (evt.type === "error") {
        streamError = new DraftStreamError(
          evt.error || "draft failed",
          draftErrorReason(evt.reason) ?? draftErrorReason(evt.error)
        );
      }
    }
  }
  throw streamError ?? new DraftStreamError("draft stream ended without a result", null);
}

// ── Digest ──────────────────────────────────────────────────────────────────

export async function getDigest(
  accountId: string,
  period: "day" | "week" = "day"
): Promise<import("./types").DigestData> {
  return gatewayFetch(
    `/email/digest?account_id=${encodeURIComponent(accountId)}&period=${period}`
  );
}

export async function sendDigest(
  accountId: string,
  period: "day" | "week" = "day"
): Promise<{ sent: boolean; to: string }> {
  return gatewayFetch("/email/digest/send", {
    method: "POST",
    body: JSON.stringify({ account_id: accountId, period }),
  });
}
